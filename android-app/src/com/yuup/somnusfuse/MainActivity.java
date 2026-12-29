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

/**
 * Single-screen Somnus Fuse Android app:
 * - Zero-tap auto-discovers PC daemon on home Wi-Fi (or accepts somnusfuse://pair deep-link)
 * - Starts persistent 5-event passive sleep sensor service automatically
 * - Embeds live Sleep Observatory WebView right inside the app
 */
public final class MainActivity extends Activity {
    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView statusDot;
    private TextView statusLabel;
    private TextView btnBattery;
    private WebView webView;
    private volatile boolean scanning = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 101);
            }
        }
        getWindow().setStatusBarColor(Color.parseColor("#060B14"));
        getWindow().setNavigationBarColor(Color.parseColor("#060B14"));
        setContentView(buildContentView());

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
        refreshBatteryChip();
        refreshHeaderState();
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
        bar.setPadding(dp(14), dp(10), dp(14), dp(10));
        bar.setBackgroundColor(Color.parseColor("#0B1322"));

        statusDot = new TextView(this);
        statusDot.setText("● ");
        statusDot.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        statusDot.setTextColor(Color.parseColor("#FBBF24"));
        bar.addView(statusDot);

        statusLabel = new TextView(this);
        statusLabel.setText("Auto-linking Somnus Fuse on Wi-Fi...");
        statusLabel.setTextColor(Color.parseColor("#E6EEFC"));
        statusLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        statusLabel.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        LinearLayout.LayoutParams lblLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        bar.addView(statusLabel, lblLp);

        btnBattery = makeChip("Unrestrict Battery", "#FBBF24", "#292110");
        btnBattery.setOnClickListener(v -> requestUnrestrictedBattery());
        LinearLayout.LayoutParams batLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        batLp.rightMargin = dp(8);
        bar.addView(btnBattery, batLp);

        TextView btnSync = makeChip("Sync", "#38BDF8", "#0E223B");
        btnSync.setOnClickListener(v -> {
            if (!SomnusStore.isPaired(this)) {
                runAutoDiscovery();
            } else {
                SomnusSensorService.startSafe(this);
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

    private TextView makeChip(String label, String fgHex, String bgHex) {
        TextView tv = new TextView(this);
        tv.setText(label);
        tv.setTextColor(Color.parseColor(fgHex));
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setPadding(dp(10), dp(5), dp(10), dp(5));
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(Color.parseColor(bgHex));
        gd.setCornerRadius(dp(6));
        gd.setStroke(dp(1), Color.parseColor(fgHex));
        tv.setBackground(gd);
        return tv;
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
        refreshBatteryChip();
        if (SomnusStore.isPaired(this)) {
            activateSensorsAndDashboard();
        } else {
            showWelcomeScanningScreen("Scanning home Wi-Fi for your Somnus Fuse PC...");
            runAutoDiscovery();
        }
    }

    private void activateSensorsAndDashboard() {
        SomnusSensorService.startSafe(this);
        refreshHeaderState();
        loadObservatoryWebView();
        SomnusStore.recordAndSendAsync(this, "heartbeat", () -> ui.post(this::refreshHeaderState));
    }

    private void runAutoDiscovery() {
        if (scanning) return;
        scanning = true;
        statusDot.setTextColor(Color.parseColor("#FBBF24"));
        statusLabel.setText("Scanning Wi-Fi for PC (:8940)...");
        new Thread(() -> {
            SomnusCore.PairResult found = SomnusCore.discoverOnLocalSubnet(SomnusCore.DEFAULT_PORT);
            scanning = false;
            ui.post(() -> {
                if (found != null && found.isValid()) {
                    SomnusStore.savePairing(MainActivity.this, found.serverUrl, found.apiToken);
                    activateSensorsAndDashboard();
                } else {
                    statusDot.setTextColor(Color.parseColor("#FB7185"));
                    statusLabel.setText("PC not found on Wi-Fi • Tap Sync on home Wi-Fi");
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
            + "<h2 style='color:#38bdf8;margin-top:40px;'>Somnus Fuse Passive Sensor</h2>"
            + "<p style='color:#8ca4c8;font-size:15px;line-height:1.6;'>" + message + "</p>"
            + "</body></html>";
        webView.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null);
    }

    private void refreshHeaderState() {
        if (SomnusStore.isPaired(this)) {
            statusDot.setTextColor(Color.parseColor("#34D399"));
            String host = SomnusStore.getServerUrl(this).replace("http://", "").replace("https://", "");
            statusLabel.setText("5 SENSORS LIVE • " + host + " (" + SomnusStore.getSentCount(this) + " sent)");
        }
    }

    private void refreshBatteryChip() {
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        boolean ignoring = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
        btnBattery.setVisibility(ignoring ? View.GONE : View.VISIBLE);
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
