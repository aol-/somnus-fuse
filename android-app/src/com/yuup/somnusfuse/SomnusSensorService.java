package com.yuup.somnusfuse;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import java.util.Calendar;

/**
 * Night-Only bedside foreground sensor:
 * - Runs overnight (armed at bedtime via reminder/auto-open, automatically shuts down & closes on morning phone unlock).
 * - Completely stopped all day long (zero foreground service, zero notification, zero microphone indicator during the day).
 */
public final class SomnusSensorService extends Service {
    public static final String CHANNEL_ID = "somnus_passive_sensor";
    public static final int NOTIF_ID = 8940;
    public static final String EXTRA_FROM_UI = "from_ui";
    public static final String ACTION_STOP_NIGHT_SESSION = "com.yuup.somnusfuse.ACTION_STOP_NIGHT_SESSION";

    private static volatile boolean running = false;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private BroadcastReceiver stateReceiver;
    private BedsideEpochSampler epochSampler;
    private boolean microphoneTypePromoted = false;

    public static boolean isServiceRunning() {
        return running;
    }

    public static void startSafe(Context ctx, boolean fromVisibleUi) {
        try {
            Context appCtx = ctx.getApplicationContext();
            if (SomnusStore.getArmedAtSec(appCtx) <= 0L) {
                SomnusStore.setArmedAtSec(appCtx, System.currentTimeMillis() / 1000L);
            }
            Intent svc = new Intent(appCtx, SomnusSensorService.class);
            svc.putExtra(EXTRA_FROM_UI, fromVisibleUi);
            appCtx.startForegroundService(svc);
        } catch (Throwable ignored) {
        }
    }

    public static void startSafe(Context ctx) {
        startSafe(ctx, false);
    }

    public static void stopSafe(Context ctx) {
        try {
            Context appCtx = ctx.getApplicationContext();
            SomnusStore.setArmedAtSec(appCtx, 0L);
            SomnusStore.setNapUntilSec(appCtx, 0L);
            BedtimeScheduler.scheduleNextBedtime(appCtx);
            appCtx.stopService(new Intent(appCtx, SomnusSensorService.class));
        } catch (Throwable ignored) {
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        running = true;
        ensureChannel();
        promoteForeground("Armed for tonight (Mic OFF until screen locks)", false);
        registerPassiveReceivers();
        epochSampler = new BedsideEpochSampler(this, () ->
            updateNotificationText(buildLiveSubtitle())
        );
        epochSampler.start();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP_NIGHT_SESSION.equals(intent.getAction())) {
            shutdownForDaytime(true);
            return START_NOT_STICKY;
        }
        running = true;
        boolean fromUi = intent != null && intent.getBooleanExtra(EXTRA_FROM_UI, false);
        boolean canPromoteMic = (fromUi || microphoneTypePromoted)
            && BedsideEpochSampler.hasMicPermission(this)
            && SomnusStore.isCoughMicEnabled(this);
        promoteForeground(buildLiveSubtitle(), canPromoteMic);
        if (epochSampler != null) {
            epochSampler.onEnvironmentChanged();
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        microphoneTypePromoted = false;
        if (epochSampler != null) {
            epochSampler.stop();
            epochSampler = null;
        }
        if (stateReceiver != null) {
            try {
                unregisterReceiver(stateReceiver);
            } catch (Throwable ignored) {
            }
            stateReceiver = null;
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void shutdownForDaytime(boolean closeVisibleActivity) {
        running = false;
        SomnusStore.setArmedAtSec(this, 0L);
        SomnusStore.setNapUntilSec(this, 0L);
        BedtimeScheduler.scheduleNextBedtime(this);
        if (epochSampler != null) {
            epochSampler.stop();
        }
        try {
            stopForeground(Service.STOP_FOREGROUND_REMOVE);
        } catch (Throwable ignored) {
        }
        stopSelf();
        if (closeVisibleActivity) {
            MainActivity.finishActiveInstance();
        } else {
            MainActivity.refreshActiveInstance();
        }
    }

    private String buildLiveSubtitle() {
        if (epochSampler != null && !epochSampler.isHardwareSampling()) {
            return "Armed for tonight • Mic OFF while screen unlocked";
        }
        String mic = (epochSampler != null && epochSampler.isMicRunning()) ? "Overnight Cough+Motion" : "Overnight Motion+Lux";
        return mic + " • Auto-closes on morning unlock";
    }

    private void ensureChannel() {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(
            CHANNEL_ID,
            "Somnus Overnight Sleep Sensor",
            NotificationManager.IMPORTANCE_LOW
        );
        ch.setDescription("Active only overnight while armed; automatically stops and closes in the morning");
        ch.setShowBadge(false);
        nm.createNotificationChannel(ch);
    }

    private Notification buildNotification(String subtitle) {
        Intent openIntent = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(
            this,
            0,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Intent stopIntent = new Intent(this, SomnusSensorService.class);
        stopIntent.setAction(ACTION_STOP_NIGHT_SESSION);
        PendingIntent stopPi = PendingIntent.getService(
            this,
            8945,
            stopIntent,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        return new Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("Somnus Fuse • Overnight Sensor Armed")
            .setContentText(subtitle)
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentIntent(pi)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(new Notification.Action.Builder(
                null,
                "Stop & Close Until Tonight",
                stopPi
            ).build())
            .build();
    }

    private void promoteForeground(String subtitle, boolean withMicType) {
        Notification n = buildNotification(subtitle);
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                int fgsType = ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE;
                if (withMicType) {
                    fgsType |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
                }
                startForeground(NOTIF_ID, n, fgsType);
                if (withMicType) {
                    microphoneTypePromoted = true;
                }
            } else {
                startForeground(NOTIF_ID, n);
                microphoneTypePromoted = withMicType;
            }
        } catch (Throwable t) {
            if (Build.VERSION.SDK_INT >= 34) {
                try {
                    startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
                } catch (Throwable ignored) {
                }
            }
        }
    }

    private void updateNotificationText(String subtitle) {
        if (!running) return;
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) {
            try {
                nm.notify(NOTIF_ID, buildNotification(subtitle));
            } catch (Throwable ignored) {
            }
        }
    }

    private void registerPassiveReceivers() {
        if (stateReceiver != null) return;
        IntentFilter filter = new IntentFilter();
        filter.addAction(Intent.ACTION_USER_PRESENT);
        filter.addAction(Intent.ACTION_SCREEN_ON);
        filter.addAction(Intent.ACTION_SCREEN_OFF);
        filter.addAction(Intent.ACTION_POWER_CONNECTED);
        filter.addAction(Intent.ACTION_POWER_DISCONNECTED);

        stateReceiver = new BroadcastReceiver() {
            @Override
            public void onReceive(Context context, Intent intent) {
                if (intent == null || intent.getAction() == null) return;
                String ev = null;
                boolean stopAfterFlush = false;

                switch (intent.getAction()) {
                    case Intent.ACTION_USER_PRESENT:
                        ev = "screen_unlock";
                        if (epochSampler != null) epochSampler.onUserUnlockedScreen();
                        Calendar cal = Calendar.getInstance();
                        long nowSec = System.currentTimeMillis() / 1000L;
                        stopAfterFlush = SomnusStore.isNightOnlyMode(context)
                            && SomnusCore.shouldAutoStopOnMorningUnlock(
                                cal.get(Calendar.HOUR_OF_DAY),
                                cal.get(Calendar.MINUTE),
                                SomnusStore.getArmedAtSec(context),
                                nowSec,
                                SomnusStore.getNapUntilSec(context)
                            );
                        break;
                    case Intent.ACTION_SCREEN_ON:
                        ev = "screen_on";
                        break;
                    case Intent.ACTION_SCREEN_OFF:
                        ev = "screen_off";
                        if (epochSampler != null) epochSampler.onEnvironmentChanged();
                        break;
                    case Intent.ACTION_POWER_CONNECTED:
                        ev = "charging_on";
                        if (epochSampler != null) epochSampler.onEnvironmentChanged();
                        break;
                    case Intent.ACTION_POWER_DISCONNECTED:
                        ev = "charging_off";
                        if (epochSampler != null) epochSampler.onEnvironmentChanged();
                        break;
                }

                if (ev != null) {
                    final boolean shouldShutdown = stopAfterFlush;
                    SomnusStore.recordAndSendAsync(context, ev, () -> {
                        if (shouldShutdown) {
                            mainHandler.postDelayed(() -> shutdownForDaytime(true), 350L);
                        } else {
                            updateNotificationText(buildLiveSubtitle());
                        }
                    });
                }
            }
        };

        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(stateReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(stateReceiver, filter);
        }
    }
}
