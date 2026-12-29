package com.yuup.somnusfuse;

import android.Manifest;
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

/**
 * Continuous 1-minute bedside actigraphy (Accelerometer), ambient room illumination (Lux),
 * and privacy-preserving in-RAM cough-burst DSP sampler.
 */
public final class BedsideEpochSampler implements SensorEventListener {
    private static final int SAMPLE_RATE = 16000;
    private static final int FRAME_SAMPLES = 1024; // 64 ms

    private final Context appCtx;
    private final Runnable onEpochFlushed;
    private final SensorManager sensorManager;
    private final SomnusCore.CoughBurstTracker coughTracker = new SomnusCore.CoughBurstTracker();
    private final Handler timerHandler = new Handler(Looper.getMainLooper());

    private boolean running = false;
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
            if (!running) return;
            flushOneMinuteEpoch();
            long nowMs = System.currentTimeMillis();
            long delayMs = 60_000L - (nowMs % 60_000L) + 150L;
            timerHandler.postDelayed(this, Math.max(5_000L, delayMs));
        }
    };

    public BedsideEpochSampler(Context ctx, Runnable onEpochFlushed) {
        this.appCtx = ctx.getApplicationContext();
        this.onEpochFlushed = onEpochFlushed;
        this.sensorManager = (SensorManager) appCtx.getSystemService(Context.SENSOR_SERVICE);
    }

    public synchronized void start() {
        if (!running) {
            running = true;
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
            long nowMs = System.currentTimeMillis();
            long delayMs = 60_000L - (nowMs % 60_000L) + 150L;
            timerHandler.postDelayed(minuteTick, Math.max(10_000L, delayMs));
        }
        syncMicState();
    }

    public synchronized void syncMicState() {
        boolean wantMic = running && hasMicPermission(appCtx) && SomnusStore.isCoughMicEnabled(appCtx);
        if (wantMic && !micLoopActive) {
            micLoopActive = true;
            micThread = new Thread(this::runMicLoop, "somnus-cough-dsp");
            micThread.setDaemon(true);
            micThread.start();
        } else if (!wantMic && micLoopActive) {
            micLoopActive = false;
            if (micThread != null) {
                micThread.interrupt();
                micThread = null;
            }
        }
    }

    public synchronized void stop() {
        running = false;
        micLoopActive = false;
        timerHandler.removeCallbacks(minuteTick);
        if (sensorManager != null) {
            try {
                sensorManager.unregisterListener(this);
            } catch (Throwable ignored) {
            }
        }
        if (micThread != null) {
            micThread.interrupt();
            micThread = null;
        }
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
        if (event == null || event.sensor == null) return;
        int type = event.sensor.getType();
        if (type == Sensor.TYPE_ACCELEROMETER && event.values.length >= 3) {
            float x = event.values[0];
            float y = event.values[1];
            float z = event.values[2];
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
            double lux = Math.max(0.0, event.values[0]);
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
        PowerManager pm = (PowerManager) appCtx.getSystemService(Context.POWER_SERVICE);
        boolean interactive = pm != null && pm.isInteractive();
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
            interactive,
            charging
        );
        SomnusStore.enqueueEpochAsync(appCtx, epochJson, ac.coughCount, onEpochFlushed);
    }
}
