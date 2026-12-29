package com.yuup.somnusfuse;

import android.app.ActivityOptions;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;

/**
 * Fires every evening at the user's scheduled bedtime:
 * - Either posts a 1-tap Bedtime Reminder notification (default), OR
 * - Automatically opens MainActivity to arm overnight sleep & cough tracking (when Auto-Open + Overlay permission is ON).
 */
public final class BedtimeAlarmReceiver extends BroadcastReceiver {
    public static final String ACTION_BEDTIME_ALARM = "com.yuup.somnusfuse.ACTION_BEDTIME_ALARM";
    public static final String ACTION_DISMISS_REMINDER = "com.yuup.somnusfuse.ACTION_DISMISS_REMINDER";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        String action = intent.getAction();

        if (ACTION_DISMISS_REMINDER.equals(action)) {
            BedtimeScheduler.dismissReminderNotification(context);
            return;
        }

        if (!ACTION_BEDTIME_ALARM.equals(action)) {
            return;
        }

        // Always re-arm tomorrow evening's alarm immediately
        BedtimeScheduler.scheduleNextBedtime(context);

        if (!SomnusStore.isBedtimeReminderEnabled(context)) {
            return;
        }

        // If user already manually armed tonight's session early, don't interrupt
        if (SomnusSensorService.isServiceRunning()) {
            return;
        }

        boolean autoOpenAllowed = SomnusStore.isBedtimeAutoOpenEnabled(context)
            && Settings.canDrawOverlays(context);

        Intent armActivityIntent = new Intent(context, MainActivity.class);
        armActivityIntent.setFlags(
            Intent.FLAG_ACTIVITY_NEW_TASK
                | Intent.FLAG_ACTIVITY_CLEAR_TOP
                | Intent.FLAG_ACTIVITY_SINGLE_TOP
        );
        armActivityIntent.putExtra(MainActivity.EXTRA_AUTO_ARM_TONIGHT, true);

        if (autoOpenAllowed) {
            try {
                if (Build.VERSION.SDK_INT >= 34) {
                    ActivityOptions opts = ActivityOptions.makeBasic();
                    opts.setPendingIntentBackgroundActivityStartMode(
                        ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED
                    );
                    Bundle b = opts.toBundle();
                    context.startActivity(armActivityIntent, b);
                } else {
                    context.startActivity(armActivityIntent);
                }
                return;
            } catch (Throwable ignored) {
                // Fallback cleanly to high-priority bedtime reminder notification below
            }
        }

        postBedtimeReminderNotification(context, armActivityIntent);
    }

    private static void postBedtimeReminderNotification(Context ctx, Intent armActivityIntent) {
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;

        NotificationChannel ch = new NotificationChannel(
            BedtimeScheduler.REMINDER_CHANNEL_ID,
            "Somnus Bedtime Reminder",
            NotificationManager.IMPORTANCE_HIGH
        );
        ch.setDescription("Evening reminder to open and arm Somnus Fuse overnight sleep & cough tracking");
        ch.enableVibration(true);
        nm.createNotificationChannel(ch);

        PendingIntent armPi = createArmPendingIntent(ctx, armActivityIntent);

        Intent skipIntent = new Intent(ctx, BedtimeAlarmReceiver.class);
        skipIntent.setAction(ACTION_DISMISS_REMINDER);
        PendingIntent skipPi = PendingIntent.getBroadcast(
            ctx,
            8944,
            skipIntent,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        String bedStr = SomnusStore.getBedtimeFormatted(ctx);
        Notification.Builder nb = new Notification.Builder(ctx, BedtimeScheduler.REMINDER_CHANNEL_ID)
            .setContentTitle("Somnus Fuse • Bedtime (" + bedStr + ")")
            .setContentText("Tap once to arm overnight sleep & cough tracking (auto-closes in the morning).")
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentIntent(armPi)
            .setAutoCancel(true)
            .setCategory(Notification.CATEGORY_REMINDER)
            .setFullScreenIntent(armPi, false)
            .addAction(new Notification.Action.Builder(
                null,
                "Open & Arm Tonight",
                armPi
            ).build())
            .addAction(new Notification.Action.Builder(
                null,
                "Skip Tonight",
                skipPi
            ).build());

        nm.notify(BedtimeScheduler.NOTIF_REMINDER_ID, nb.build());
    }

    private static PendingIntent createArmPendingIntent(Context ctx, Intent armActivityIntent) {
        if (Build.VERSION.SDK_INT >= 34) {
            try {
                ActivityOptions opts = ActivityOptions.makeBasic();
                opts.setPendingIntentBackgroundActivityStartMode(
                    ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED
                );
                return PendingIntent.getActivity(
                    ctx,
                    8943,
                    armActivityIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE,
                    opts.toBundle()
                );
            } catch (Throwable ignored) {
            }
        }
        return PendingIntent.getActivity(
            ctx,
            8943,
            armActivityIntent,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
    }
}
