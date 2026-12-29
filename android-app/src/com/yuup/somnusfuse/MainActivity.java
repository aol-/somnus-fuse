package com.yuup.somnusfuse;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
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
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;

/**
 * Somnus Fuse v1.2.0 Android app:
 * - Auto-discovers PC daemon on Wi-Fi
 * - Arms 1-minute Accelerometer Actigraphy, Ambient Lux, and local-RAM Acoustic Cough-Burst DSP
 * - Embeds live Granular Sleep Observatory WebView
 */
public final class MainActivity extends Activity {
    private static final int REQ_PERMS = 101;
    private static final int REQ_MIC_ONLY = 102;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView statusDot;
    private TextView statusLabel;
    private TextView btnNap;
    private TextView btnCoughMic;
    private TextView btnBattery;
    private WebView webView;
    private volatile boolean scanning = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(Color.parseColor("#060B14"));
        getWindow().setNavigationBarColor(Color.parseColor("#060B14"));
        setContentView(buildContentView());

        requestInitialPermissions();
        handleDeepLink(getIntent());
        bootstrapConnection();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (handleDeepLink(intent)) {
            bootstrapConnection();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshActionChips();
        refreshHeaderState();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        refreshActionChips();
        if (SomnusStore.isPaired(this)) {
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

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(12), dp(9), dp(12), dp(9));
        bar.setBackgroundColor(Color.parseColor("#0B1322"));

        statusDot = new TextView(this);
        statusDot.setText("● ");
        statusDot.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        statusDot.setTextColor(Color.parseColor("#FBBF24"));
        bar.addView(statusDot);

        statusLabel = new TextView(this);
        statusLabel.setText("Linking Somnus Fuse v1.2...");
        statusLabel.setTextColor(Color.parseColor("#E6EEFC"));
        statusLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        statusLabel.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        LinearLayout.LayoutParams lblLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        bar.addView(statusLabel, lblLp);

        btnNap = makeChip("Nap 2h", "#818CF8", "#131836");
        btnNap.setOnClickListener(v -> toggleTwoHourNap());
        LinearLayout.LayoutParams napLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        napLp.rightMargin = dp(6);
        bar.addView(btnNap, napLp);

        btnCoughMic = makeChip("Cough DSP: ON", "#34D399", "#0B2620");
        btnCoughMic.setOnClickListener(v -> toggleOrGrantCoughMic());
        LinearLayout.LayoutParams micLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        micLp.rightMargin = dp(6);
        bar.addView(btnCoughMic, micLp);

        btnBattery = makeChip("Battery", "#FBBF24", "#292110");
        btnBattery.setOnClickListener(v -> requestUnrestrictedBattery());
        LinearLayout.LayoutParams batLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        batLp.rightMargin = dp(6);
        bar.addView(btnBattery, batLp);

        TextView btnSync = makeChip("Sync", "#38BDF8", "#0E223B");
        btnSync.setOnClickListener(v -> {
            if (!SomnusStore.isPaired(this)) {
                runAutoDiscovery();
            } else {
                SomnusSensorService.startSafe(this, true);
                SomnusStore.recordAndSendAsync(this, "heartbeat", () -> ui.post(() -> {
                    refreshHeaderState();
                    loadObservatoryWebView();
                }));
            }
        });
        bar.addView(btnSync);

        root.addView(bar, new LinearLayout.LayoutParams(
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

    private void toggleTwoHourNap() {
        long nowSec = System.currentTimeMillis() / 1000L;
        if (SomnusStore.isNapOverrideActive(this)) {
            SomnusStore.setNapUntilSec(this, 0L);
        } else {
            SomnusStore.setNapUntilSec(this, nowSec + 2 * 3600L);
        }
        refreshActionChips();
        SomnusSensorService.startSafe(this, true);
        refreshHeaderState();
    }

    private void toggleOrGrantCoughMic() {
        if (SomnusStore.isNapOverrideActive(this)) {
            btnNap.setText("Nap: ON");
            styleChip(btnNap, "#34D399", "#0B2620");
        } else {
            btnNap.setText("Nap 2h");
            styleChip(btnNap, "#818CF8", "#131836");
        }

        if (!BedsideEpochSampler.hasMicPermission(this)) {
            SomnusStore.setCoughMicEnabled(this, true);
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC_ONLY);
            return;
        }
        boolean next = !SomnusStore.isCoughMicEnabled(this);
        SomnusStore.setCoughMicEnabled(this, next);
        refreshActionChips();
        SomnusSensorService.startSafe(this, true);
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

    private void bootstrapConnection() {
        refreshActionChips();
        if (SomnusStore.isPaired(this)) {
            activateSensorsAndDashboard();
        } else {
            showWelcomeScanningScreen("Scanning home Wi-Fi for your Somnus Fuse PC...");
            runAutoDiscovery();
        }
    }

    private void activateSensorsAndDashboard() {
        SomnusSensorService.startSafe(this, true);
        refreshHeaderState();
        loadObservatoryWebView();
        SomnusStore.recordAndSendAsync(this, "heartbeat", () -> ui.post(this::refreshHeaderState));
    }

    private void runAutoDiscovery() {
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
                    activateSensorsAndDashboard();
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
            + "<h2 style='color:#38bdf8;margin-top:40px;'>Somnus Fuse v1.2 Bedside Sensor</h2>"
            + "<p style='color:#8ca4c8;font-size:15px;line-height:1.6;'>" + message + "</p>"
            + "</body></html>";
        webView.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null);
    }

    private void refreshHeaderState() {
        if (SomnusStore.isPaired(this)) {
            statusDot.setTextColor(Color.parseColor("#34D399"));
            boolean micOk = BedsideEpochSampler.hasMicPermission(this) && SomnusStore.isCoughMicEnabled(this);
            String mode = micOk ? "ACTIGRAPHY+COUGH" : "ACTIGRAPHY";
            statusLabel.setText(mode + " • " + SomnusStore.getEpochSentCount(this) + "m / "
                + SomnusStore.getCoughTotal(this) + " coughs");
        }
    }

    private void refreshActionChips() {
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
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
