package com.yuup.somnusfuse;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.TimePickerDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;

/**
 * Somnus Fuse v1.4.0 Android companion app:
 * - Night-Only lifecycle by default (0% daytime mic / 0% daytime background service; auto-closes on morning phone unlock)
 * - Built-in Evening Bedtime Schedule (configurable HH:MM reminder notification OR automatic evening app launch)
 * - Embeds live Sleep + Aranet4 Microclimate Observatory WebView
 */
public final class MainActivity extends Activity {
    public static final String EXTRA_AUTO_ARM_TONIGHT = "auto_arm_tonight";

    private static final int REQ_PERMS = 101;
    private static final int REQ_MIC_ONLY = 102;
    private static volatile WeakReference<MainActivity> activeInstanceRef;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView statusDot;
    private TextView statusLabel;
    private TextView btnArmToggle;
    private TextView btnBedtime;
    private TextView btnAutoOpen;
    private TextView btnNap;
    private TextView btnCoughMic;
    private TextView btnBattery;
    private WebView webView;
    private volatile boolean scanning = false;
    private boolean pendingOverlayAutoOpen = false;

    public static void finishActiveInstance() {
        WeakReference<MainActivity> ref = activeInstanceRef;
        if (ref == null) return;
        MainActivity act = ref.get();
        if (act != null) {
            act.ui.post(() -> {
                try {
                    act.finishAndRemoveTask();
                } catch (Throwable ignored) {
                    act.finish();
                }
            });
        }
    }

    public static void refreshActiveInstance() {
        WeakReference<MainActivity> ref = activeInstanceRef;
        if (ref == null) return;
        MainActivity act = ref.get();
        if (act != null) {
            act.ui.post(() -> {
                act.refreshActionChips();
                act.refreshHeaderState();
            });
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        activeInstanceRef = new WeakReference<>(this);

        boolean autoArmIntent = getIntent() != null
            && getIntent().getBooleanExtra(EXTRA_AUTO_ARM_TONIGHT, false);
        if (autoArmIntent) {
            setShowWhenLocked(true);
            setTurnScreenOn(true);
        }

        getWindow().setStatusBarColor(Color.parseColor("#060B14"));
        getWindow().setNavigationBarColor(Color.parseColor("#060B14"));
        setContentView(buildContentView());

        BedtimeScheduler.dismissReminderNotification(this);
        BedtimeScheduler.scheduleNextBedtime(this);

        requestInitialPermissions();
        handleDeepLink(getIntent());
        bootstrapConnection(autoArmIntent);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        BedtimeScheduler.dismissReminderNotification(this);
        boolean autoArm = intent != null && intent.getBooleanExtra(EXTRA_AUTO_ARM_TONIGHT, false);
        if (autoArm) {
            setShowWhenLocked(true);
            setTurnScreenOn(true);
        }
        boolean pairedChanged = handleDeepLink(intent);
        if (pairedChanged || autoArm) {
            bootstrapConnection(autoArm);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        activeInstanceRef = new WeakReference<>(this);
        if (pendingOverlayAutoOpen) {
            pendingOverlayAutoOpen = false;
            if (Settings.canDrawOverlays(this)) {
                SomnusStore.setBedtimeAutoOpenEnabled(this, true);
                BedtimeScheduler.scheduleNextBedtime(this);
                Toast.makeText(
                    this,
                    "Scheduled Auto-Open enabled for " + SomnusStore.getBedtimeFormatted(this),
                    Toast.LENGTH_SHORT
                ).show();
            }
        }
        refreshActionChips();
        refreshHeaderState();
    }

    @Override
    protected void onDestroy() {
        WeakReference<MainActivity> ref = activeInstanceRef;
        if (ref != null && ref.get() == this) {
            activeInstanceRef = null;
        }
        super.onDestroy();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        refreshActionChips();
        if (SomnusSensorService.isServiceRunning() && SomnusStore.isPaired(this)) {
            SomnusSensorService.startSafe(this, true);
        }
        refreshHeaderState();
    }

    private void requestInitialPermissions() {
        List<String> needed = new ArrayList<>();
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (SomnusStore.isCoughMicEnabled(this)
                && checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.RECORD_AUDIO);
        }
        if (!needed.isEmpty()) {
            requestPermissions(needed.toArray(new String[0]), REQ_PERMS);
        }
    }

    private View buildContentView() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#060B14"));
        root.setLayoutParams(new ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.MATCH_PARENT
        ));

        // Row 1: Live Daytime-Off / Armed Status + Primary Arm/Stop & Sync Buttons
        LinearLayout row1 = new LinearLayout(this);
        row1.setOrientation(LinearLayout.HORIZONTAL);
        row1.setGravity(Gravity.CENTER_VERTICAL);
        row1.setPadding(dp(12), dp(8), dp(12), dp(5));
        row1.setBackgroundColor(Color.parseColor("#0B1322"));

        statusDot = new TextView(this);
        statusDot.setText("○ ");
        statusDot.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        statusDot.setTextColor(Color.parseColor("#38BDF8"));
        row1.addView(statusDot);

        statusLabel = new TextView(this);
        statusLabel.setText("Somnus Fuse v1.4 • Daytime Off");
        statusLabel.setTextColor(Color.parseColor("#E6EEFC"));
        statusLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        statusLabel.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        LinearLayout.LayoutParams lblLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        row1.addView(statusLabel, lblLp);

        btnArmToggle = makeChip("Arm Tonight", "#34D399", "#0B2620");
        btnArmToggle.setOnClickListener(v -> toggleNightSession());
        LinearLayout.LayoutParams armLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        armLp.rightMargin = dp(6);
        row1.addView(btnArmToggle, armLp);

        TextView btnSync = makeChip("Sync", "#38BDF8", "#0E223B");
        btnSync.setOnClickListener(v -> {
            if (!SomnusStore.isPaired(this)) {
                runAutoDiscovery(false);
            } else {
                SomnusStore.recordAndSendAsync(this, "heartbeat", () -> ui.post(() -> {
                    refreshHeaderState();
                    loadObservatoryWebView();
                }));
            }
        });
        row1.addView(btnSync);

        root.addView(row1, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        // Row 2: Bedtime Schedule TimePicker + Evening Auto-Open Toggle + Nap 2h + Cough Mic + Battery
        HorizontalScrollView scrollRow2 = new HorizontalScrollView(this);
        scrollRow2.setHorizontalScrollBarEnabled(false);
        scrollRow2.setBackgroundColor(Color.parseColor("#0B1322"));
        scrollRow2.setPadding(dp(12), dp(2), dp(12), dp(8));

        LinearLayout row2 = new LinearLayout(this);
        row2.setOrientation(LinearLayout.HORIZONTAL);
        row2.setGravity(Gravity.CENTER_VERTICAL);

        btnBedtime = makeChip("Bedtime: 22:15", "#38BDF8", "#0E223B");
        btnBedtime.setOnClickListener(v -> openBedtimeScheduleDialog());
        addSpacedChip(row2, btnBedtime);

        btnAutoOpen = makeChip("Auto-Open: OFF", "#88A0C4", "#101A2D");
        btnAutoOpen.setOnClickListener(v -> toggleBedtimeAutoOpen());
        addSpacedChip(row2, btnAutoOpen);

        btnNap = makeChip("Nap 2h", "#818CF8", "#131836");
        btnNap.setOnClickListener(v -> toggleTwoHourNap());
        addSpacedChip(row2, btnNap);

        btnCoughMic = makeChip("Cough Mic: ON", "#34D399", "#0B2620");
        btnCoughMic.setOnClickListener(v -> toggleOrGrantCoughMic());
        addSpacedChip(row2, btnCoughMic);

        btnBattery = makeChip("Unrestricted Bat", "#FBBF24", "#292110");
        btnBattery.setOnClickListener(v -> requestUnrestrictedBattery());
        row2.addView(btnBattery);

        scrollRow2.addView(row2);
        root.addView(scrollRow2, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        View divider = new View(this);
        divider.setBackgroundColor(Color.parseColor("#1D3152"));
        root.addView(divider, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)));

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#060B14"));
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setLoadWithOverviewMode(true);
        ws.setUseWideViewPort(true);
        webView.setWebViewClient(new WebViewClient());
        root.addView(webView, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            0,
            1f
        ));

        return root;
    }

    private void addSpacedChip(LinearLayout parent, View chip) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.rightMargin = dp(6);
        parent.addView(chip, lp);
    }

    private void toggleNightSession() {
        if (SomnusSensorService.isServiceRunning()) {
            // Stop service completely, extinguish any mic FGS, and close app until tonight's bedtime
            SomnusSensorService.stopSafe(this);
            Toast.makeText(
                this,
                SomnusStore.isBedtimeReminderEnabled(this)
                    ? ("Sensor OFF for day • Next bedtime: " + SomnusStore.getBedtimeFormatted(this))
                    : "Sensor OFF",
                Toast.LENGTH_SHORT
            ).show();
            try {
                finishAndRemoveTask();
            } catch (Throwable ignored) {
                finish();
            }
        } else {
            SomnusStore.setArmedAtSec(this, System.currentTimeMillis() / 1000L);
            SomnusSensorService.startSafe(this, true);
            Toast.makeText(
                this,
                "Armed for tonight • Lock screen on nightstand when ready to sleep",
                Toast.LENGTH_SHORT
            ).show();
            refreshActionChips();
            refreshHeaderState();
        }
    }

    private void openBedtimeScheduleDialog() {
        int curHr = SomnusStore.getBedtimeHour(this);
        int curMin = SomnusStore.getBedtimeMinute(this);
        TimePickerDialog picker = new TimePickerDialog(
            this,
            (view, hourOfDay, minute) -> {
                SomnusStore.setBedtimeHhMm(MainActivity.this, hourOfDay, minute);
                BedtimeScheduler.scheduleNextBedtime(MainActivity.this);
                refreshActionChips();
                refreshHeaderState();
                String mode = (SomnusStore.isBedtimeAutoOpenEnabled(MainActivity.this) && Settings.canDrawOverlays(MainActivity.this))
                    ? "auto-open"
                    : "bedtime reminder";
                Toast.makeText(
                    MainActivity.this,
                    "Scheduled daily " + mode + " at " + SomnusCore.formatHhMm(hourOfDay, minute),
                    Toast.LENGTH_SHORT
                ).show();
            },
            curHr,
            curMin,
            true
        );
        picker.setTitle("Evening Bedtime Schedule");
        if (SomnusStore.isBedtimeReminderEnabled(this)) {
            picker.setButton(
                AlertDialog.BUTTON_NEUTRAL,
                "Turn Off Schedule",
                (d, w) -> {
                    SomnusStore.setBedtimeReminderEnabled(MainActivity.this, false);
                    BedtimeScheduler.cancelBedtime(MainActivity.this);
                    refreshActionChips();
                    refreshHeaderState();
                }
            );
        }
        picker.show();
    }

    private void toggleBedtimeAutoOpen() {
        boolean currentlyOn = SomnusStore.isBedtimeAutoOpenEnabled(this) && Settings.canDrawOverlays(this);
        if (currentlyOn) {
            SomnusStore.setBedtimeAutoOpenEnabled(this, false);
            BedtimeScheduler.scheduleNextBedtime(this);
            refreshActionChips();
            Toast.makeText(
                this,
                "Switched to 1-tap Bedtime Reminder notification at " + SomnusStore.getBedtimeFormatted(this),
                Toast.LENGTH_SHORT
            ).show();
            return;
        }

        if (Settings.canDrawOverlays(this)) {
            SomnusStore.setBedtimeReminderEnabled(this, true);
            SomnusStore.setBedtimeAutoOpenEnabled(this, true);
            BedtimeScheduler.scheduleNextBedtime(this);
            refreshActionChips();
            Toast.makeText(
                this,
                "Auto-Open enabled: Somnus Fuse will open & arm automatically at " + SomnusStore.getBedtimeFormatted(this),
                Toast.LENGTH_LONG
            ).show();
            return;
        }

        new AlertDialog.Builder(this)
            .setTitle("Scheduled Evening Auto-Open")
            .setMessage(
                "To let Somnus Fuse automatically open and arm itself every evening at "
                    + SomnusStore.getBedtimeFormatted(this)
                    + " without tapping a notification, Android requires 'Display over other apps' permission.\n\n"
                    + "Prefer a simple evening notification reminder instead? Tap 'Reminder Only'."
            )
            .setPositiveButton("Enable Auto-Open", (d, w) -> {
                pendingOverlayAutoOpen = true;
                try {
                    Intent i = new Intent(
                        Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:" + getPackageName())
                    );
                    startActivity(i);
                } catch (Throwable ignored) {
                }
            })
            .setNegativeButton("Reminder Only", (d, w) -> {
                SomnusStore.setBedtimeReminderEnabled(MainActivity.this, true);
                SomnusStore.setBedtimeAutoOpenEnabled(MainActivity.this, false);
                BedtimeScheduler.scheduleNextBedtime(MainActivity.this);
                refreshActionChips();
            })
            .show();
    }

    private void toggleTwoHourNap() {
        long nowSec = System.currentTimeMillis() / 1000L;
        if (SomnusStore.isNapOverrideActive(this)) {
            SomnusStore.setNapUntilSec(this, 0L);
            Calendar cal = Calendar.getInstance();
            boolean daytime = SomnusCore.isDaytimeIdleHours(
                cal.get(Calendar.HOUR_OF_DAY),
                cal.get(Calendar.MINUTE),
                SomnusStore.getBedtimeHour(this),
                SomnusStore.getBedtimeMinute(this)
            );
            if (daytime && SomnusStore.isNightOnlyMode(this)) {
                SomnusSensorService.stopSafe(this);
            }
        } else {
            SomnusStore.setNapUntilSec(this, nowSec + 2 * 3600L);
            SomnusStore.setArmedAtSec(this, nowSec);
            SomnusSensorService.startSafe(this, true);
        }
        refreshActionChips();
        refreshHeaderState();
    }

    private void toggleOrGrantCoughMic() {
        if (!BedsideEpochSampler.hasMicPermission(this)) {
            SomnusStore.setCoughMicEnabled(this, true);
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC_ONLY);
            return;
        }
        boolean next = !SomnusStore.isCoughMicEnabled(this);
        SomnusStore.setCoughMicEnabled(this, next);
        refreshActionChips();
        if (SomnusSensorService.isServiceRunning()) {
            SomnusSensorService.startSafe(this, true);
        }
        refreshHeaderState();
    }

    private TextView makeChip(String label, String fgHex, String bgHex) {
        TextView tv = new TextView(this);
        tv.setText(label);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10.5f);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setPadding(dp(8), dp(5), dp(8), dp(5));
        styleChip(tv, fgHex, bgHex);
        return tv;
    }

    private void styleChip(TextView tv, String fgHex, String bgHex) {
        tv.setTextColor(Color.parseColor(fgHex));
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(Color.parseColor(bgHex));
        gd.setCornerRadius(dp(6));
        gd.setStroke(dp(1), Color.parseColor(fgHex));
        tv.setBackground(gd);
    }

    private boolean handleDeepLink(Intent intent) {
        if (intent == null || !Intent.ACTION_VIEW.equals(intent.getAction())) return false;
        Uri data = intent.getData();
        if (data == null || !"somnusfuse".equals(data.getScheme())) return false;
        String srv = data.getQueryParameter("server");
        String tok = data.getQueryParameter("token");
        if (srv != null && !srv.isEmpty() && tok != null && !tok.isEmpty()) {
            SomnusStore.savePairing(this, srv, tok);
            return true;
        }
        return false;
    }

    private void bootstrapConnection(boolean forceArmTonight) {
        refreshActionChips();
        if (SomnusStore.isPaired(this)) {
            activateSensorsAndDashboard(forceArmTonight);
        } else {
            showWelcomeScanningScreen("Scanning home Wi-Fi for your Somnus Fuse PC...");
            runAutoDiscovery(forceArmTonight);
        }
    }

    private void activateSensorsAndDashboard(boolean forceArmTonight) {
        Calendar cal = Calendar.getInstance();
        boolean daytimeIdle = SomnusCore.isDaytimeIdleHours(
            cal.get(Calendar.HOUR_OF_DAY),
            cal.get(Calendar.MINUTE),
            SomnusStore.getBedtimeHour(this),
            SomnusStore.getBedtimeMinute(this)
        ) && !SomnusStore.isNapOverrideActive(this);

        if (forceArmTonight || !SomnusStore.isNightOnlyMode(this) || !daytimeIdle) {
            SomnusStore.setArmedAtSec(this, System.currentTimeMillis() / 1000L);
            SomnusSensorService.startSafe(this, true);
            if (forceArmTonight) {
                Toast.makeText(
                    this,
                    "Overnight Sleep & Cough Sensor armed • Auto-closes in the morning",
                    Toast.LENGTH_LONG
                ).show();
            }
        } else {
            // Opened during daytime hours: extinguish any lingering service so mic & notification stay 100% OFF!
            if (SomnusSensorService.isServiceRunning()) {
                SomnusSensorService.stopSafe(this);
            }
        }
        refreshActionChips();
        refreshHeaderState();
        loadObservatoryWebView();
        SomnusStore.recordAndSendAsync(this, "heartbeat", () -> ui.post(this::refreshHeaderState));
    }

    private void runAutoDiscovery(final boolean forceArmTonight) {
        if (scanning) return;
        scanning = true;
        statusDot.setTextColor(Color.parseColor("#FBBF24"));
        statusLabel.setText("Scanning Wi-Fi (:8940)...");
        new Thread(() -> {
            SomnusCore.PairResult found = SomnusCore.discoverOnLocalSubnet(SomnusCore.DEFAULT_PORT);
            scanning = false;
            ui.post(() -> {
                if (found != null && found.isValid()) {
                    SomnusStore.savePairing(MainActivity.this, found.serverUrl, found.apiToken);
                    activateSensorsAndDashboard(forceArmTonight);
                } else {
                    statusDot.setTextColor(Color.parseColor("#FB7185"));
                    statusLabel.setText("PC not found • Tap Sync on home Wi-Fi");
                    showWelcomeScanningScreen("Connect to home Wi-Fi (192.168.x.x) and tap Sync in the top bar.");
                }
            });
        }, "somnus-lan-scan").start();
    }

    private void loadObservatoryWebView() {
        String srv = SomnusStore.getServerUrl(this);
        String tok = SomnusStore.getApiToken(this);
        if (!srv.isEmpty() && !tok.isEmpty()) {
            webView.loadUrl(srv + "/?token=" + Uri.encode(tok));
        }
    }

    private void showWelcomeScanningScreen(String message) {
        String html = "<html><body style='background:#060b14;color:#e6eefc;font-family:sans-serif;padding:32px;text-align:center;'>"
            + "<h2 style='color:#38bdf8;margin-top:40px;'>Somnus Fuse v1.4 Night-Only Sensor</h2>"
            + "<p style='color:#8ca4c8;font-size:15px;line-height:1.6;'>" + message + "</p>"
            + "</body></html>";
        webView.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null);
    }

    private void refreshHeaderState() {
        if (!SomnusStore.isPaired(this)) {
            return;
        }
        if (SomnusSensorService.isServiceRunning()) {
            statusDot.setText("● ");
            statusDot.setTextColor(Color.parseColor("#34D399"));
            statusLabel.setText(
                "ARMED • " + SomnusStore.getEpochSentCount(this) + "m / "
                    + SomnusStore.getCoughTotal(this) + " coughs"
            );
        } else {
            statusDot.setText("○ ");
            statusDot.setTextColor(Color.parseColor("#38BDF8"));
            String sched = SomnusStore.isBedtimeReminderEnabled(this)
                ? ("Tonight " + SomnusStore.getBedtimeFormatted(this))
                : "Schedule OFF";
            statusLabel.setText("DAYTIME OFF (0% Mic) • " + sched);
        }
    }

    private void refreshActionChips() {
        boolean armed = SomnusSensorService.isServiceRunning();
        if (armed) {
            btnArmToggle.setText("Stop & Close");
            styleChip(btnArmToggle, "#FB7185", "#2A121B");
        } else {
            btnArmToggle.setText("Arm Tonight");
            styleChip(btnArmToggle, "#34D399", "#0B2620");
        }

        if (SomnusStore.isBedtimeReminderEnabled(this)) {
            btnBedtime.setText("Bedtime: " + SomnusStore.getBedtimeFormatted(this));
            styleChip(btnBedtime, "#38BDF8", "#0E223B");
        } else {
            btnBedtime.setText("Bedtime: OFF");
            styleChip(btnBedtime, "#88A0C4", "#101A2D");
        }

        boolean autoOpen = SomnusStore.isBedtimeAutoOpenEnabled(this) && Settings.canDrawOverlays(this);
        if (autoOpen) {
            btnAutoOpen.setText("Auto-Open: ON");
            styleChip(btnAutoOpen, "#34D399", "#0B2620");
        } else {
            btnAutoOpen.setText("Auto-Open: OFF");
            styleChip(btnAutoOpen, "#88A0C4", "#101A2D");
        }

        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        boolean ignoring = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
        btnBattery.setVisibility(ignoring ? View.GONE : View.VISIBLE);

        if (SomnusStore.isNapOverrideActive(this)) {
            btnNap.setText("Nap: ON");
            styleChip(btnNap, "#34D399", "#0B2620");
        } else {
            btnNap.setText("Nap 2h");
            styleChip(btnNap, "#818CF8", "#131836");
        }

        if (!BedsideEpochSampler.hasMicPermission(this)) {
            btnCoughMic.setText("Enable Cough Mic");
            styleChip(btnCoughMic, "#FBBF24", "#292110");
        } else if (SomnusStore.isCoughMicEnabled(this)) {
            btnCoughMic.setText("Cough Mic: ON");
            styleChip(btnCoughMic, "#34D399", "#0B2620");
        } else {
            btnCoughMic.setText("Cough Mic: OFF");
            styleChip(btnCoughMic, "#88A0C4", "#101A2D");
        }
    }

    private void requestUnrestrictedBattery() {
        try {
            Intent i = new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS);
            i.setData(Uri.parse("package:" + getPackageName()));
            startActivity(i);
        } catch (Throwable ignored) {
        }
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            v,
            getResources().getDisplayMetrics()
        ));
    }
}
