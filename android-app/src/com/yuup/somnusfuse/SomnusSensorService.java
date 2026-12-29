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
import android.os.IBinder;

/**
 * Persistent bedside foreground sensor watching screen/power broadcasts PLUS 1-minute actigraphy, lux, & cough DSP.
 */
public final class SomnusSensorService extends Service {
    public static final String CHANNEL_ID = "somnus_passive_sensor";
    public static final int NOTIF_ID = 8940;
    public static final String EXTRA_FROM_UI = "from_ui";

    private BroadcastReceiver stateReceiver;
    private BedsideEpochSampler epochSampler;
    private boolean microphoneTypePromoted = false;

    public static void startSafe(Context ctx, boolean fromVisibleUi) {
        try {
            Intent svc = new Intent(ctx.getApplicationContext(), SomnusSensorService.class);
            svc.putExtra(EXTRA_FROM_UI, fromVisibleUi);
            ctx.getApplicationContext().startForegroundService(svc);
        } catch (Throwable ignored) {
        }
    }

    public static void startSafe(Context ctx) {
        startSafe(ctx, false);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        ensureChannel();
        promoteForeground("Actigraphy + sleep sensors armed", false);
        registerPassiveReceivers();
        epochSampler = new BedsideEpochSampler(this, () ->
            updateNotificationText(buildLiveSubtitle())
        );
        epochSampler.start();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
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

    private String buildLiveSubtitle() {
        if (epochSampler != null && !epochSampler.isHardwareSampling()) {
            return "Daytime Dormant (0% drain • wakes 20:30 or on charger)";
        }
        String mic = (epochSampler != null && epochSampler.isMicRunning()) ? "Sampling Cough+Motion" : "Sampling Motion+Lux";
        return mic + " • " + SomnusStore.getLastStatus(this);
    }

    private void ensureChannel() {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(
            CHANNEL_ID,
            "Somnus Passive Sleep & Cough Sensor",
            NotificationManager.IMPORTANCE_LOW
        );
        ch.setDescription("Silent bedside actigraphy, lux, and local in-RAM cough-burst telemetry");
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
        return new Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("Somnus Fuse • Bedside Sleep & Cough Sensor")
            .setContentText(subtitle)
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentIntent(pi)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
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
            // Fallback to SPECIAL_USE only if OS declines MICROPHONE promotion from background
            if (Build.VERSION.SDK_INT >= 34) {
                try {
                    startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
                } catch (Throwable ignored) {
                }
            }
        }
    }

    private void updateNotificationText(String subtitle) {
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
                switch (intent.getAction()) {
                    case Intent.ACTION_USER_PRESENT:
                        ev = "screen_unlock";
                        if (epochSampler != null) epochSampler.onUserUnlockedScreen();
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
                    SomnusStore.recordAndSendAsync(context, ev, () ->
                        updateNotificationText(buildLiveSubtitle())
                    );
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
