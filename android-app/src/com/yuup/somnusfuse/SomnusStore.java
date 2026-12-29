package com.yuup.somnusfuse;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.os.BatteryManager;
import android.os.Build;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Thread-safe Android SharedPreferences store & background event dispatcher with offline retry queue.
 */
public final class SomnusStore {
    private static final String PREFS_NAME = "somnus_fuse_prefs";
    private static final String KEY_SERVER = "server_url";
    private static final String KEY_TOKEN = "api_token";
    private static final String KEY_QUEUE = "offline_queue";
    private static final String KEY_SENT_COUNT = "sent_count";
    private static final String KEY_LAST_STATUS = "last_status";

    private static final ExecutorService WORKER = Executors.newSingleThreadExecutor();
    private static final Object QUEUE_LOCK = new Object();

    private SomnusStore() {}

    public static SharedPreferences prefs(Context ctx) {
        return ctx.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public static String getServerUrl(Context ctx) {
        return prefs(ctx).getString(KEY_SERVER, "");
    }

    public static String getApiToken(Context ctx) {
        return prefs(ctx).getString(KEY_TOKEN, "");
    }

    public static boolean isPaired(Context ctx) {
        return !getServerUrl(ctx).isEmpty() && !getApiToken(ctx).isEmpty();
    }

    public static void savePairing(Context ctx, String serverUrl, String apiToken) {
        prefs(ctx).edit()
            .putString(KEY_SERVER, SomnusCore.normalizeServerUrl(serverUrl))
            .putString(KEY_TOKEN, apiToken == null ? "" : apiToken.trim())
            .apply();
    }

    public static int getSentCount(Context ctx) {
        return prefs(ctx).getInt(KEY_SENT_COUNT, 0);
    }

    public static String getLastStatus(Context ctx) {
        return prefs(ctx).getString(KEY_LAST_STATUS, "Awaiting link");
    }

    public static void recordAndSendAsync(final Context ctx, final String eventName, final Runnable onDone) {
        final Context appCtx = ctx.getApplicationContext();
        final long nowSec = System.currentTimeMillis() / 1000L;

        int pct = -1;
        Boolean charging = null;
        try {
            Intent bat = appCtx.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (bat != null) {
                int level = bat.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
                int scale = bat.getIntExtra(BatteryManager.EXTRA_SCALE, -1);
                if (level >= 0 && scale > 0) {
                    pct = Math.round((level * 100f) / scale);
                }
                int status = bat.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
                charging = (status == BatteryManager.BATTERY_STATUS_CHARGING
                    || status == BatteryManager.BATTERY_STATUS_FULL);
            }
        } catch (Throwable ignored) {
        }

        final String json = SomnusCore.buildEventJson(eventName, nowSec, pct, charging, Build.MODEL);
        final int finalPct = pct;

        WORKER.execute(() -> {
            synchronized (QUEUE_LOCK) {
                SharedPreferences sp = prefs(appCtx);
                String server = sp.getString(KEY_SERVER, "");
                String token = sp.getString(KEY_TOKEN, "");
                String updatedQueue = SomnusCore.appendQueueLine(sp.getString(KEY_QUEUE, ""), json);

                if (server.isEmpty() || token.isEmpty()) {
                    sp.edit()
                        .putString(KEY_QUEUE, updatedQueue)
                        .putString(KEY_LAST_STATUS, "Queued " + eventName + " (unpaired)")
                        .apply();
                } else {
                    List<String> pending = SomnusCore.splitQueueLines(updatedQueue);
                    List<String> remaining = new ArrayList<>();
                    int delivered = 0;
                    boolean broken = false;
                    for (String item : pending) {
                        if (!broken && SomnusCore.postEventPayload(server, token, item)) {
                            delivered++;
                        } else {
                            broken = true;
                            remaining.add(item);
                        }
                    }
                    int totalSent = sp.getInt(KEY_SENT_COUNT, 0) + delivered;
                    String batInfo = finalPct >= 0 ? (" • " + finalPct + "%") : "";
                    String status = remaining.isEmpty()
                        ? ("Synced " + eventName + batInfo)
                        : ("Queued " + remaining.size() + " offline (" + eventName + ")");
                    sp.edit()
                        .putString(KEY_QUEUE, SomnusCore.joinLines(remaining))
                        .putInt(KEY_SENT_COUNT, totalSent)
                        .putString(KEY_LAST_STATUS, status)
                        .apply();
                }
            }
            if (onDone != null) {
                onDone.run();
            }
        });
    }
}
