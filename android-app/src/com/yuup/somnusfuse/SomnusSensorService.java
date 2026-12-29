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
 * Persistent zero-touch foreground sensor watching screen unlock/on/off and charger transitions.
 */
public final class SomnusSensorService extends Service {
    public static final String CHANNEL_ID = "somnus_passive_sensor";
    public static final int NOTIF_ID = 8940;

    private BroadcastReceiver stateReceiver;

    public static void startSafe(Context ctx) {
        try {
            Intent svc = new Intent(ctx.getApplicationContext(), SomnusSensorService.class);
            ctx.getApplicationContext().startForegroundService(svc);
        } catch (Throwable ignored) {
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        ensureChannel();
        promoteForeground("All 5 passive sleep & power sensors armed");
        registerPassiveReceivers();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        promoteForeground(SomnusStore.getLastStatus(this));
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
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

    private void ensureChannel() {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(
            CHANNEL_ID,
            "Somnus Passive Sleep Sensor",
            NotificationManager.IMPORTANCE_LOW
        );
        ch.setDescription("Silent background listener for screen unlock, screen off, and bedtime charging");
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
            .setContentTitle("Somnus Fuse • Passive Sleep Sensor")
            .setContentText(subtitle)
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentIntent(pi)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build();
    }

    private void promoteForeground(String subtitle) {
        Notification n = buildNotification(subtitle);
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else {
                startForeground(NOTIF_ID, n);
            }
        } catch (Throwable ignored) {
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
                        break;
                    case Intent.ACTION_SCREEN_ON:
                        ev = "screen_on";
                        break;
                    case Intent.ACTION_SCREEN_OFF:
                        ev = "screen_off";
                        break;
                    case Intent.ACTION_POWER_CONNECTED:
                        ev = "charging_on";
                        break;
                    case Intent.ACTION_POWER_DISCONNECTED:
                        ev = "charging_off";
                        break;
                }
                if (ev != null) {
                    SomnusStore.recordAndSendAsync(context, ev, () ->
                        updateNotificationText(SomnusStore.getLastStatus(context))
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
