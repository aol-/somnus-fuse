package com.yuup.somnusfuse;

import android.Manifest;
import android.app.KeyguardManager;
import android.content.Context;
import android.content.pm.PackageManager;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import java.util.Calendar;

/**
 * Smart-dormancy bedside sampler:
 * - Runs 1-minute Accelerometer Actigraphy, Ambient Lux, and in-RAM Cough DSP ONLY when asleep/resting:
 *   * Nocturnal window (20:30 -> 10:00) while screen is locked/off (continuing seamlessly past 10:00 if sleeping in!)
 *   * Daytime naps while plugged into charger with screen off, OR during an explicit 2h Nap override
 * - Enters 100% DAYTIME DORMANCY (releases AudioRecord, unregisters SensorManager, stops 60s timer = 0% daytime drain)
 *   whenever screen is unlocked or during normal unplugged daytime use (10:00 -> 20:30).
 */
public final class BedsideEpochSampler implements SensorEventListener {
    private static final int SAMPLE_RATE = 16000;
    private static final int FRAME_SAMPLES = 1024; // 64 ms

    private final Context appCtx;
    private final Runnable onStateOrEpochChanged;
    private final SensorManager sensorManager;
    private final SomnusCore.CoughBurstTracker coughTracker = new SomnusCore.CoughBurstTracker();
    private final Handler timerHandler = new Handler(Looper.getMainLooper());

    private boolean serviceStarted = false;
    private boolean hardwareSampling = false;
    private boolean overnightSessionLatched = false;
    private volatile boolean micLoopActive = false;
    private Thread micThread;

    // Gravity high-pass filter state
    private final float[] gravity = new float[]{0f, 0f, 9.81f};
    private boolean gravityInit = false;
    private double motionSumSqMg = 0.0;
    private int motionSamples = 0;
    private int motionPeaks = 0;
    private long lastPeakMs = 0L;

    private double luxSum = 0.0;
    private int luxSamples = 0;
    private double lastKnownLux = -1.0;

    private final Runnable minuteTick = new Runnable() {
        @Override
        public void run() {
            if (!serviceStarted || !hardwareSampling) return;
            flushOneMinuteEpoch();
            evaluateDormancyState(false);
            if (hardwareSampling) {
                long nowMs = System.currentTimeMillis();
                long delayMs = 60_000L - (nowMs % 60_000L) + 150L;
                timerHandler.postDelayed(this, Math.max(5_000L, delayMs));
            }
        }
    };

    private final Runnable nocturnalWakeupCheck = new Runnable() {
        @Override
        public void run() {
            if (!serviceStarted) return;
            evaluateDormancyState(false);
        }
    };

    public BedsideEpochSampler(Context ctx, Runnable onStateOrEpochChanged) {
        this.appCtx = ctx.getApplicationContext();
        this.onStateOrEpochChanged = onStateOrEpochChanged;
        this.sensorManager = (SensorManager) appCtx.getSystemService(Context.SENSOR_SERVICE);
    }

    public synchronized void start() {
        serviceStarted = true;
        evaluateDormancyState(false);
    }

    public synchronized void onUserUnlockedScreen() {
        // User woke up and unlocked phone: clear overnight sleep-in latch
        overnightSessionLatched = false;
        evaluateDormancyState(true);
    }

    public synchronized void onEnvironmentChanged() {
        evaluateDormancyState(false);
    }

    public synchronized void evaluateDormancyState(boolean forceUnlocked) {
        if (!serviceStarted) return;
        Calendar cal = Calendar.getInstance();
        int hr = cal.get(Calendar.HOUR_OF_DAY);
        int min = cal.get(Calendar.MINUTE);
        int sec = cal.get(Calendar.SECOND);
        long nowSec = System.currentTimeMillis() / 1000L;

        PowerManager pm = (PowerManager) appCtx.getSystemService(Context.POWER_SERVICE);
        KeyguardManager km = (KeyguardManager) appCtx.getSystemService(Context.KEYGUARD_SERVICE);
        boolean interactive = pm != null && pm.isInteractive();
        boolean locked = km != null && km.isKeyguardLocked();
        // Consider user actively using phone if screen is interactive AND unlocked
        boolean activelyUsingPhone = forceUnlocked || (interactive && !locked);
        boolean charging = SomnusStore.isDeviceCharging(appCtx);
        long napUntil = SomnusStore.getNapUntilSec(appCtx);

        int mod = hr * 60 + min;
        if (!activelyUsingPhone && ((mod >= SomnusCore.NOCTURNAL_START_MOD) || (mod < SomnusCore.NOCTURNAL_END_MOD))) {
            overnightSessionLatched = true;
        }

        boolean shouldSample = SomnusCore.shouldRunBedsideSampler(
            hr,
            min,
            activelyUsingPhone,
            charging,
            overnightSessionLatched,
            napUntil,
            nowSec
        );

        timerHandler.removeCallbacks(nocturnalWakeupCheck);

        if (shouldSample) {
            if (!hardwareSampling) {
                engageHardwareSensors();
            } else {
                syncMicState();
            }
        } else {
            if (hardwareSampling) {
                enterDormancy();
            }
            // In Night-Only Mode, if daytime has arrived (10:00..pre-bedtime) after an overnight session or expired nap,
            // shut down the foreground service completely so zero notification or mic FGS remains during the day.
            long armedAt = SomnusStore.getArmedAtSec(appCtx);
            boolean daytimeIdle = SomnusCore.isDaytimeIdleHours(
                hr,
                min,
                SomnusStore.getBedtimeHour(appCtx),
                SomnusStore.getBedtimeMinute(appCtx)
            );
            if (SomnusStore.isNightOnlyMode(appCtx)
                    && daytimeIdle
                    && !overnightSessionLatched
                    && armedAt > 0L
                    && (nowSec - armedAt) >= 3600L) {
                SomnusSensorService.stopSafe(appCtx);
                return;
            }
            // Schedule a single zero-polling wakeup at 20:30 if armed early in the evening before bedtime
            long delayToNightMs = SomnusCore.millisUntilNextNocturnalStart(hr, min, sec);
            timerHandler.postDelayed(nocturnalWakeupCheck, delayToNightMs);
        }
    }

    private void engageHardwareSensors() {
        hardwareSampling = true;
        gravityInit = false;
        motionSumSqMg = 0.0;
        motionSamples = 0;
        motionPeaks = 0;
        luxSum = 0.0;
        luxSamples = 0;
        if (sensorManager != null) {
            Sensor accel = sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
            if (accel != null) {
                sensorManager.registerListener(this, accel, SensorManager.SENSOR_DELAY_NORMAL);
            }
            Sensor light = sensorManager.getDefaultSensor(Sensor.TYPE_LIGHT);
            if (light != null) {
                sensorManager.registerListener(this, light, SensorManager.SENSOR_DELAY_NORMAL);
            }
        }
        syncMicState();
        timerHandler.removeCallbacks(minuteTick);
        long nowMs = System.currentTimeMillis();
        long delayMs = 60_000L - (nowMs % 60_000L) + 150L;
        timerHandler.postDelayed(minuteTick, Math.max(10_000L, delayMs));
        if (onStateOrEpochChanged != null) onStateOrEpochChanged.run();
    }

    private void enterDormancy() {
        hardwareSampling = false;
        timerHandler.removeCallbacks(minuteTick);
        stopMicLoop();
        if (sensorManager != null) {
            try {
                sensorManager.unregisterListener(this);
            } catch (Throwable ignored) {
            }
        }
        if (onStateOrEpochChanged != null) onStateOrEpochChanged.run();
    }

    public synchronized void syncMicState() {
        boolean wantMic = serviceStarted && hardwareSampling
            && hasMicPermission(appCtx) && SomnusStore.isCoughMicEnabled(appCtx);
        if (wantMic && !micLoopActive) {
            micLoopActive = true;
            micThread = new Thread(this::runMicLoop, "somnus-cough-dsp");
            micThread.setDaemon(true);
            micThread.start();
        } else if (!wantMic && micLoopActive) {
            stopMicLoop();
        }
    }

    private void stopMicLoop() {
        micLoopActive = false;
        if (micThread != null) {
            micThread.interrupt();
            micThread = null;
        }
    }

    public synchronized void stop() {
        serviceStarted = false;
        overnightSessionLatched = false;
        timerHandler.removeCallbacks(nocturnalWakeupCheck);
        enterDormancy();
    }

    public boolean isHardwareSampling() {
        return hardwareSampling;
    }

    public boolean isMicRunning() {
        return micLoopActive;
    }

    public static boolean hasMicPermission(Context ctx) {
        return ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    private void runMicLoop() {
        int minBuf = AudioRecord.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        );
        if (minBuf <= 0) {
            micLoopActive = false;
            return;
        }
        int bufBytes = Math.max(minBuf, FRAME_SAMPLES * 4);
        AudioRecord rec = null;
        try {
            rec = new AudioRecord(
                MediaRecorder.AudioSource.MIC,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                bufBytes
            );
            if (rec.getState() != AudioRecord.STATE_INITIALIZED) {
                micLoopActive = false;
                return;
            }
            rec.startRecording();
            short[] frame = new short[FRAME_SAMPLES];
            while (micLoopActive && !Thread.currentThread().isInterrupted()) {
                int read = rec.read(frame, 0, FRAME_SAMPLES);
                if (read > 16) {
                    coughTracker.processFrame(frame, read);
                } else {
                    Thread.sleep(50L);
                }
            }
        } catch (Throwable ignored) {
        } finally {
            micLoopActive = false;
            if (rec != null) {
                try {
                    rec.stop();
                } catch (Throwable ignored) {
                }
                try {
                    rec.release();
                } catch (Throwable ignored) {
                }
            }
        }
    }

    @Override
    public synchronized void onSensorChanged(SensorEvent event) {
        if (!hardwareSampling || event == null || event.sensor == null) return;
        int type = event.sensor.getType();
        if (type == Sensor.TYPE_ACCELEROMETER && event.values.length >= 3) {
            float x = event.values[0];
            float y = event.values[1];
            float z = event.values[2];
            if (!Float.isFinite(x) || !Float.isFinite(y) || !Float.isFinite(z)) {
                return;
            }
            if (!gravityInit) {
                gravity[0] = x;
                gravity[1] = y;
                gravity[2] = z;
                gravityInit = true;
                return;
            }
            gravity[0] = 0.90f * gravity[0] + 0.10f * x;
            gravity[1] = 0.90f * gravity[1] + 0.10f * y;
            gravity[2] = 0.90f * gravity[2] + 0.10f * z;
            double dx = x - gravity[0];
            double dy = y - gravity[1];
            double dz = z - gravity[2];
            double linMs2 = Math.sqrt(dx * dx + dy * dy + dz * dz);
            double mg = linMs2 * 101.9716;
            motionSumSqMg += mg * mg;
            motionSamples++;
            long nowMs = System.currentTimeMillis();
            if (mg >= 35.0 && (nowMs - lastPeakMs) >= 1500L) {
                motionPeaks++;
                lastPeakMs = nowMs;
            }
        } else if (type == Sensor.TYPE_LIGHT && event.values.length >= 1) {
            float rawLux = event.values[0];
            if (!Float.isFinite(rawLux)) {
                return;
            }
            double lux = Math.max(0.0, rawLux);
            lastKnownLux = lux;
            luxSum += lux;
            luxSamples++;
        }
    }

    @Override
    public void onAccuracyChanged(Sensor sensor, int accuracy) {}

    private void flushOneMinuteEpoch() {
        double motionRms;
        int peaks;
        double lux;
        synchronized (this) {
            motionRms = motionSamples > 0 ? Math.sqrt(motionSumSqMg / motionSamples) : 0.0;
            peaks = motionPeaks;
            lux = luxSamples > 0 ? (luxSum / luxSamples) : lastKnownLux;
            motionSumSqMg = 0.0;
            motionSamples = 0;
            motionPeaks = 0;
            luxSum = 0.0;
            luxSamples = 0;
        }
        SomnusCore.AcousticSnapshot ac = coughTracker.drainMinute();
        boolean charging = SomnusStore.isDeviceCharging(appCtx);
        long minuteTs = ((System.currentTimeMillis() / 1000L) / 60L) * 60L;

        String epochJson = SomnusCore.buildEpochJson(
            minuteTs,
            motionRms,
            peaks,
            ac.coughCount,
            ac.quietDb,
            ac.peakDb,
            ac.disturbedSec,
            lux,
            false,
            charging
        );
        SomnusStore.enqueueEpochAsync(appCtx, epochJson, ac.coughCount, onStateOrEpochChanged);
    }
}
