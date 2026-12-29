package com.yuup.somnusfuse;

import android.app.AlarmManager;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/**
 * Schedules the daily evening bedtime reminder / auto-open trigger via AlarmManager (0% daytime battery/mic presence).
 */
public final class BedtimeScheduler {
    public static final int ALARM_REQ_CODE = 8942;
    public static final int NOTIF_REMINDER_ID = 8941;
    public static final String REMINDER_CHANNEL_ID = "somnus_bedtime_reminder";

    private BedtimeScheduler() {}

    public static long scheduleNextBedtime(Context ctx) {
        Context appCtx = ctx.getApplicationContext();
        AlarmManager am = (AlarmManager) appCtx.getSystemService(Context.ALARM_SERVICE);
        if (am == null) return 0L;

        PendingIntent pi = buildAlarmPendingIntent(appCtx);
        try {
            am.cancel(pi);
        } catch (Throwable ignored) {
        }

        if (!SomnusStore.isBedtimeReminderEnabled(appCtx)) {
            return 0L;
        }

        int hr = SomnusStore.getBedtimeHour(appCtx);
        int min = SomnusStore.getBedtimeMinute(appCtx);
        long triggerMs = SomnusCore.computeNextBedtimeEpochMs(System.currentTimeMillis(), hr, min);

        try {
            boolean canExact = Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms();
            if (canExact) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerMs, pi);
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerMs, pi);
            }
        } catch (SecurityException se) {
            try {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerMs, pi);
            } catch (Throwable ignored) {
            }
        } catch (Throwable ignored) {
        }
        return triggerMs;
    }

    public static void cancelBedtime(Context ctx) {
        Context appCtx = ctx.getApplicationContext();
        AlarmManager am = (AlarmManager) appCtx.getSystemService(Context.ALARM_SERVICE);
        if (am != null) {
            try {
                am.cancel(buildAlarmPendingIntent(appCtx));
            } catch (Throwable ignored) {
            }
        }
    }

    public static void dismissReminderNotification(Context ctx) {
        NotificationManager nm = (NotificationManager) ctx.getApplicationContext()
            .getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) {
            try {
                nm.cancel(NOTIF_REMINDER_ID);
            } catch (Throwable ignored) {
            }
        }
    }

    private static PendingIntent buildAlarmPendingIntent(Context appCtx) {
        Intent i = new Intent(appCtx, BedtimeAlarmReceiver.class);
        i.setAction(BedtimeAlarmReceiver.ACTION_BEDTIME_ALARM);
        return PendingIntent.getBroadcast(
            appCtx,
            ALARM_REQ_CODE,
            i,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
    }
}
