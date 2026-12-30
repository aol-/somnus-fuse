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
 * Thread-safe SharedPreferences store & background dispatcher for discrete events and 1-minute biometric epochs.
 */
public final class SomnusStore {
    private static final String PREFS_NAME = "somnus_fuse_prefs";
    private static final String KEY_SERVER = "server_url";
    private static final String KEY_TOKEN = "api_token";
    private static final String KEY_QUEUE = "offline_queue";
    private static final String KEY_EPOCH_QUEUE = "offline_epoch_queue";
    private static final String KEY_SENT_COUNT = "sent_count";
    private static final String KEY_EPOCH_COUNT = "epoch_sent_count";
    private static final String KEY_COUGH_TOTAL = "session_cough_total";
    private static final String KEY_COUGH_MIC_ENABLED = "cough_mic_enabled";
    private static final String KEY_NAP_UNTIL_SEC = "force_nap_until_sec";
    private static final String KEY_LAST_STATUS = "last_status";
    private static final String KEY_NIGHT_ONLY_MODE = "night_only_mode";
    private static final String KEY_BEDTIME_REMINDER_ENABLED = "bedtime_reminder_enabled";
    private static final String KEY_BEDTIME_HOUR = "bedtime_hour";
    private static final String KEY_BEDTIME_MINUTE = "bedtime_minute";
    private static final String KEY_BEDTIME_AUTO_OPEN = "bedtime_auto_open";
    private static final String KEY_ARMED_AT_SEC = "session_armed_at_sec";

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

    public static boolean isCoughMicEnabled(Context ctx) {
        return prefs(ctx).getBoolean(KEY_COUGH_MIC_ENABLED, true);
    }

    public static void setCoughMicEnabled(Context ctx, boolean enabled) {
        prefs(ctx).edit().putBoolean(KEY_COUGH_MIC_ENABLED, enabled).apply();
    }

    public static long getNapUntilSec(Context ctx) {
        return prefs(ctx).getLong(KEY_NAP_UNTIL_SEC, 0L);
    }

    public static void setNapUntilSec(Context ctx, long untilEpochSec) {
        prefs(ctx).edit().putLong(KEY_NAP_UNTIL_SEC, Math.max(0L, untilEpochSec)).apply();
    }

    public static boolean isNapOverrideActive(Context ctx) {
        return getNapUntilSec(ctx) > (System.currentTimeMillis() / 1000L);
    }

    public static boolean isNightOnlyMode(Context ctx) {
        return prefs(ctx).getBoolean(KEY_NIGHT_ONLY_MODE, true);
    }

    public static void setNightOnlyMode(Context ctx, boolean enabled) {
        prefs(ctx).edit().putBoolean(KEY_NIGHT_ONLY_MODE, enabled).apply();
    }

    public static boolean isBedtimeReminderEnabled(Context ctx) {
        return prefs(ctx).getBoolean(KEY_BEDTIME_REMINDER_ENABLED, true);
    }

    public static void setBedtimeReminderEnabled(Context ctx, boolean enabled) {
        prefs(ctx).edit().putBoolean(KEY_BEDTIME_REMINDER_ENABLED, enabled).apply();
    }

    public static int getBedtimeHour(Context ctx) {
        return prefs(ctx).getInt(KEY_BEDTIME_HOUR, SomnusCore.DEFAULT_BEDTIME_HOUR);
    }

    public static int getBedtimeMinute(Context ctx) {
        return prefs(ctx).getInt(KEY_BEDTIME_MINUTE, SomnusCore.DEFAULT_BEDTIME_MINUTE);
    }

    public static void setBedtimeHhMm(Context ctx, int hour, int minute) {
        prefs(ctx).edit()
            .putInt(KEY_BEDTIME_HOUR, ((hour % 24) + 24) % 24)
            .putInt(KEY_BEDTIME_MINUTE, ((minute % 60) + 60) % 60)
            .putBoolean(KEY_BEDTIME_REMINDER_ENABLED, true)
            .apply();
    }

    public static String getBedtimeFormatted(Context ctx) {
        return SomnusCore.formatHhMm(getBedtimeHour(ctx), getBedtimeMinute(ctx));
    }

    public static boolean isBedtimeAutoOpenEnabled(Context ctx) {
        return prefs(ctx).getBoolean(KEY_BEDTIME_AUTO_OPEN, false);
    }

    public static void setBedtimeAutoOpenEnabled(Context ctx, boolean enabled) {
        prefs(ctx).edit().putBoolean(KEY_BEDTIME_AUTO_OPEN, enabled).apply();
    }

    public static long getArmedAtSec(Context ctx) {
        return prefs(ctx).getLong(KEY_ARMED_AT_SEC, 0L);
    }

    public static void setArmedAtSec(Context ctx, long epochSec) {
        prefs(ctx).edit().putLong(KEY_ARMED_AT_SEC, Math.max(0L, epochSec)).apply();
    }

    public static int getSentCount(Context ctx) {
        return prefs(ctx).getInt(KEY_SENT_COUNT, 0);
    }

    public static int getEpochSentCount(Context ctx) {
        return prefs(ctx).getInt(KEY_EPOCH_COUNT, 0);
    }

    public static int getCoughTotal(Context ctx) {
        return prefs(ctx).getInt(KEY_COUGH_TOTAL, 0);
    }

    public static String getLastStatus(Context ctx) {
        return prefs(ctx).getString(KEY_LAST_STATUS, "Awaiting link");
    }

    public static boolean isDeviceCharging(Context ctx) {
        try {
            Intent bat = ctx.getApplicationContext().registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (bat != null) {
                int status = bat.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
                return status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    public static void enqueueEpochAsync(final Context ctx, final String epochJson, final int coughsInMinute, final Runnable onDone) {
        final Context appCtx = ctx.getApplicationContext();
        WORKER.execute(() -> {
            synchronized (QUEUE_LOCK) {
                SharedPreferences sp = prefs(appCtx);
                String server = sp.getString(KEY_SERVER, "");
                String token = sp.getString(KEY_TOKEN, "");
                int totalCoughs = sp.getInt(KEY_COUGH_TOTAL, 0) + Math.max(0, coughsInMinute);
                String updated = SomnusCore.appendOrMergeEpochLineCapped(
                    sp.getString(KEY_EPOCH_QUEUE, ""),
                    epochJson,
                    SomnusCore.MAX_EPOCH_QUEUE
                );

                if (server.isEmpty() || token.isEmpty()) {
                    sp.edit()
                        .putString(KEY_EPOCH_QUEUE, updated)
                        .putInt(KEY_COUGH_TOTAL, totalCoughs)
                        .apply();
                } else {
                    List<String> pending = SomnusCore.splitQueueLines(updated);
                    List<String> remaining = SomnusCore.flushEpochsChunked(server, token, pending, 120);
                    int deliveredCount = pending.size() - remaining.size();
                    int epSent = sp.getInt(KEY_EPOCH_COUNT, 0) + Math.max(0, deliveredCount);
                    if (remaining.isEmpty()) {
                        sp.edit()
                            .putString(KEY_EPOCH_QUEUE, "")
                            .putInt(KEY_EPOCH_COUNT, epSent)
                            .putInt(KEY_COUGH_TOTAL, totalCoughs)
                            .putString(KEY_LAST_STATUS, "1m epoch synced • " + totalCoughs + " coughs logged")
                            .apply();
                    } else {
                        sp.edit()
                            .putString(KEY_EPOCH_QUEUE, SomnusCore.joinLines(remaining))
                            .putInt(KEY_EPOCH_COUNT, epSent)
                            .putInt(KEY_COUGH_TOTAL, totalCoughs)
                            .putString(KEY_LAST_STATUS, "Queued " + remaining.size() + "m epochs offline")
                            .apply();
                    }
                }
            }
            if (onDone != null) {
                onDone.run();
            }
        });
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
                    // Also opportunistically flush any pending 1m epochs in bounded chunks
                    List<String> epPending = SomnusCore.splitQueueLines(sp.getString(KEY_EPOCH_QUEUE, ""));
                    List<String> epRemaining = epPending.isEmpty()
                        ? new ArrayList<>()
                        : SomnusCore.flushEpochsChunked(server, token, epPending, 120);
                    int epDelivered = epPending.size() - epRemaining.size();

                    int totalSent = sp.getInt(KEY_SENT_COUNT, 0) + delivered;
                    String batInfo = finalPct >= 0 ? (" • " + finalPct + "%") : "";
                    String status = remaining.isEmpty()
                        ? ("Synced " + eventName + batInfo)
                        : ("Queued " + remaining.size() + " offline (" + eventName + ")");
                    SharedPreferences.Editor ed = sp.edit()
                        .putString(KEY_QUEUE, SomnusCore.joinLines(remaining))
                        .putInt(KEY_SENT_COUNT, totalSent)
                        .putString(KEY_LAST_STATUS, status);
                    if (epDelivered > 0) {
                        ed.putString(KEY_EPOCH_QUEUE, SomnusCore.joinLines(epRemaining));
                        ed.putInt(KEY_EPOCH_COUNT, sp.getInt(KEY_EPOCH_COUNT, 0) + epDelivered);
                    }
                    ed.apply();
                }
            }
            if (onDone != null) {
                onDone.run();
            }
        });
    }
}
