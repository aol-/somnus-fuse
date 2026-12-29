package com.yuup.somnusfuse;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import java.util.Calendar;

/**
 * Re-arms the daily evening bedtime schedule after phone reboot, app upgrade, or timezone change
 * WITHOUT starting any daytime background/microphone service.
 */
public final class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action)
                || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)
                || Intent.ACTION_TIME_CHANGED.equals(action)
                || Intent.ACTION_TIMEZONE_CHANGED.equals(action)) {
            BedtimeScheduler.scheduleNextBedtime(context);

            // Only resume background actigraphy immediately if reboot occurred mid-night (or Night-Only mode is disabled)
            if (SomnusStore.isPaired(context)) {
                Calendar cal = Calendar.getInstance();
                boolean inDaytime = SomnusCore.isDaytimeIdleHours(
                    cal.get(Calendar.HOUR_OF_DAY),
                    cal.get(Calendar.MINUTE),
                    SomnusStore.getBedtimeHour(context),
                    SomnusStore.getBedtimeMinute(context)
                );
                if (!SomnusStore.isNightOnlyMode(context) || !inDaytime) {
                    SomnusSensorService.startSafe(context, false);
                }
            }
        }
    }
}
