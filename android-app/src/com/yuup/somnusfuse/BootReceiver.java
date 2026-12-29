package com.yuup.somnusfuse;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * Automatically resumes passive sleep & charging telemetry after an Android reboot or app upgrade.
 */
public final class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            if (SomnusStore.isPaired(context)) {
                SomnusSensorService.startSafe(context);
            }
        }
    }
}
