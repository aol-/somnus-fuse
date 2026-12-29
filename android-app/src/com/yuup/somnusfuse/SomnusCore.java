package com.yuup.somnusfuse;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Enumeration;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

/**
 * Pure-Java protocol helpers, on-device acoustic cough-burst DSP, offline ring-buffers, and LAN auto-pair scanner.
 */
public final class SomnusCore {
    public static final int DEFAULT_PORT = 8940;
    public static final int MAX_QUEUE = 240;
    public static final int MAX_EPOCH_QUEUE = 720; // 12 hours of 1-minute biometric epochs
    public static final int NOCTURNAL_START_MOD = 20 * 60 + 30; // 20:30
    public static final int NOCTURNAL_END_MOD = 10 * 60;        // 10:00
    public static final int DEFAULT_BEDTIME_HOUR = 22;
    public static final int DEFAULT_BEDTIME_MINUTE = 15;

    private SomnusCore() {}

    /**
     * Determines whether active bedside sensors (16 kHz cough DSP + accelerometer + lux + 60s timer)
     * should run right now or stay 100% dormant to preserve daytime battery.
     */
    public static boolean shouldRunBedsideSampler(
        int localHour,
        int localMinute,
        boolean screenUnlockedOrInteractive,
        boolean isCharging,
        boolean continuingOvernightSleep,
        long forceNapUntilSec,
        long nowSec
    ) {
        if (screenUnlockedOrInteractive) {
            return false;
        }
        if (forceNapUntilSec > nowSec) {
            return true;
        }
        int mod = (localHour % 24) * 60 + (localMinute % 60);
        boolean inNightWindow = (mod >= NOCTURNAL_START_MOD) || (mod < NOCTURNAL_END_MOD);
        if (inNightWindow || continuingOvernightSleep) {
            return true;
        }
        // Daytime (10:00..20:30): NEVER activate microphone/sensors automatically (even on desk/car charger)
        return false;
    }

    /**
     * Returns true during daytime hours (10:00 AM until 60 minutes before scheduled bedtime),
     * when opening the app should keep sensors & microphone OFF unless explicitly armed.
     */
    public static boolean isDaytimeIdleHours(int localHour, int localMinute, int bedtimeHour, int bedtimeMinute) {
        int mod = ((localHour % 24) * 60) + (localMinute % 60);
        if (mod < NOCTURNAL_END_MOD) {
            return false; // 00:00 .. 09:59
        }
        int bedMod = ((bedtimeHour % 24) * 60) + (bedtimeMinute % 60);
        int preBedMod = (bedMod - 60 + 1440) % 1440;
        if (preBedMod <= NOCTURNAL_END_MOD) {
            preBedMod = 20 * 60 + 30;
        }
        return mod < preBedMod;
    }

    /**
     * Determines whether unlocking the phone in the morning/daytime should automatically stop the overnight service
     * and close the app completely for the day.
     */
    public static boolean shouldAutoStopOnMorningUnlock(
        int localHour,
        int localMinute,
        long armedAtSec,
        long nowSec,
        long forceNapUntilSec
    ) {
        if (forceNapUntilSec > nowSec) {
            return false;
        }
        int mod = ((localHour % 24) * 60) + (localMinute % 60);
        // Any unlock between 10:00 AM and 19:30 PM stops any lingering night session
        if (mod >= 10 * 60 && mod < (19 * 60 + 30)) {
            return true;
        }
        // Morning wake window (05:30 AM .. 09:59 AM): auto-stop once session was armed >= 2 hours ago
        if (mod >= (5 * 60 + 30) && mod < 10 * 60) {
            return armedAtSec > 0L && (nowSec - armedAtSec) >= 2 * 3600L;
        }
        return false;
    }

    /**
     * Computes the next future epoch millisecond timestamp for the daily evening bedtime trigger.
     */
    public static long computeNextBedtimeEpochMs(long nowEpochMs, int bedtimeHour, int bedtimeMinute) {
        Calendar cal = Calendar.getInstance();
        cal.setTimeInMillis(nowEpochMs);
        cal.set(Calendar.HOUR_OF_DAY, ((bedtimeHour % 24) + 24) % 24);
        cal.set(Calendar.MINUTE, ((bedtimeMinute % 60) + 60) % 60);
        cal.set(Calendar.SECOND, 0);
        cal.set(Calendar.MILLISECOND, 0);
        if (cal.getTimeInMillis() <= nowEpochMs + 15_000L) {
            cal.add(Calendar.DAY_OF_MONTH, 1);
        }
        return cal.getTimeInMillis();
    }

    public static String formatHhMm(int hour, int minute) {
        int h = ((hour % 24) + 24) % 24;
        int m = ((minute % 60) + 60) % 60;
        return String.format(Locale.US, "%02d:%02d", h, m);
    }

    public static long millisUntilNextNocturnalStart(int localHour, int localMinute, int localSecond) {
        int nowSecOfDay = ((localHour % 24) * 3600) + ((localMinute % 60) * 60) + (localSecond % 60);
        int targetSecOfDay = NOCTURNAL_START_MOD * 60;
        int deltaSec = targetSecOfDay - nowSecOfDay;
        if (deltaSec <= 0) {
            deltaSec += 86400;
        }
        return (deltaSec + 2L) * 1000L;
    }

    /**
     * Privacy-preserving in-RAM acoustic transient & cough-burst tracker (16 kHz, 1024-sample / 64 ms frames).
     * Never stores or transmits audio; extracts only cough burst count, noise floor dBFS, peak dBFS, and disturbed seconds.
     */
    public static final class CoughBurstTracker {
        private double baselineDb = -58.0;
        private boolean initialized = false;
        private int activeBurstFrames = 0;
        private double burstMaxZcr = 0.0;
        private double burstMaxRiseDb = 0.0;
        private int refractoryFrames = 0;

        private int minuteCoughs = 0;
        private double minutePeakDb = -90.0;
        private int disturbedFrames = 0;

        public synchronized void processFrame(short[] pcm, int length) {
            if (pcm == null || length <= 16) return;
            double sumSq = 0.0;
            int crossings = 0;
            short prev = pcm[0];
            for (int i = 0; i < length; i++) {
                short s = pcm[i];
                double norm = s / 32768.0;
                sumSq += norm * norm;
                if (i > 0 && ((s >= 0 && prev < 0) || (s < 0 && prev >= 0))) {
                    crossings++;
                }
                prev = s;
            }
            double rms = Math.sqrt(sumSq / length);
            double db = 20.0 * Math.log10(Math.max(1e-5, rms));
            double zcr = crossings / (double) (length - 1);

            if (!initialized) {
                baselineDb = Math.max(-75.0, Math.min(-35.0, db));
                initialized = true;
            }

            if (db > minutePeakDb) {
                minutePeakDb = db;
            }

            double riseDb = db - baselineDb;
            if (riseDb >= 8.0 && db >= -48.0) {
                disturbedFrames++;
            }

            // Update adaptive noise floor slowly during non-burst intervals so coughing fits don't mask themselves
            if (riseDb < 6.0) {
                double alpha = (db < baselineDb) ? 0.12 : 0.015;
                baselineDb = (1.0 - alpha) * baselineDb + alpha * db;
            }

            if (refractoryFrames > 0) {
                refractoryFrames--;
            }

            boolean isLoudTransient = (riseDb >= 12.5 && db >= -43.0);
            if (isLoudTransient) {
                activeBurstFrames++;
                if (zcr > burstMaxZcr) burstMaxZcr = zcr;
                if (riseDb > burstMaxRiseDb) burstMaxRiseDb = riseDb;
            } else {
                // Explosive cough / throat-clear signature: 1..12 frames (64..768 ms) with broadband ZCR >= 0.075
                if (activeBurstFrames >= 1 && activeBurstFrames <= 12
                        && burstMaxZcr >= 0.075 && burstMaxRiseDb >= 12.5 && refractoryFrames == 0) {
                    minuteCoughs++;
                    refractoryFrames = 5; // ~320 ms refractory window between distinct coughs
                }
                activeBurstFrames = 0;
                burstMaxZcr = 0.0;
                burstMaxRiseDb = 0.0;
            }
        }

        public synchronized AcousticSnapshot drainMinute() {
            // Flush trailing short burst right at minute boundary
            if (activeBurstFrames >= 1 && activeBurstFrames <= 12
                    && burstMaxZcr >= 0.075 && burstMaxRiseDb >= 12.5 && refractoryFrames == 0) {
                minuteCoughs++;
            }
            activeBurstFrames = 0;
            burstMaxZcr = 0.0;
            burstMaxRiseDb = 0.0;

            int distSec = Math.min(60, (int) Math.round(disturbedFrames * 0.064));
            double peak = minutePeakDb < -89.0 ? baselineDb : minutePeakDb;
            AcousticSnapshot snap = new AcousticSnapshot(minuteCoughs, baselineDb, peak, distSec);
            minuteCoughs = 0;
            minutePeakDb = -90.0;
            disturbedFrames = 0;
            return snap;
        }
    }

    public static final class AcousticSnapshot {
        public final int coughCount;
        public final double quietDb;
        public final double peakDb;
        public final int disturbedSec;

        public AcousticSnapshot(int coughCount, double quietDb, double peakDb, int disturbedSec) {
            this.coughCount = coughCount;
            this.quietDb = quietDb;
            this.peakDb = peakDb;
            this.disturbedSec = disturbedSec;
        }
    }

    public static final class PairResult {
        public final String serverUrl;
        public final String apiToken;

        public PairResult(String serverUrl, String apiToken) {
            this.serverUrl = normalizeServerUrl(serverUrl);
            this.apiToken = apiToken == null ? "" : apiToken.trim();
        }

        public boolean isValid() {
            return !serverUrl.isEmpty() && !apiToken.isEmpty();
        }
    }

    public static String normalizeServerUrl(String url) {
        if (url == null) return "";
        String s = url.trim();
        while (s.endsWith("/")) {
            s = s.substring(0, s.length() - 1);
        }
        return s;
    }

    public static String escapeJson(String raw) {
        if (raw == null) return "";
        StringBuilder sb = new StringBuilder(raw.length() + 8);
        for (int i = 0; i < raw.length(); i++) {
            char c = raw.charAt(i);
            if (c == '"' || c == '\\') {
                sb.append('\\').append(c);
            } else if (c >= 0x20) {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    public static String buildEventJson(String event, long tsSec, int batteryPct, Boolean charging, String deviceModel) {
        StringBuilder sb = new StringBuilder(128);
        sb.append("{\"event\":\"").append(escapeJson(event)).append("\"");
        sb.append(",\"ts\":").append(tsSec);
        if (batteryPct >= 0 && batteryPct <= 100) {
            sb.append(",\"battery\":").append(batteryPct);
        }
        if (charging != null) {
            sb.append(",\"charging\":").append(charging.booleanValue() ? "true" : "false");
        }
        if (deviceModel != null && !deviceModel.isEmpty()) {
            sb.append(",\"device\":\"").append(escapeJson(deviceModel)).append("\"");
        }
        sb.append("}");
        return sb.toString();
    }

    public static String buildEpochJson(
        long minuteTs,
        double motionMg,
        int motionPeaks,
        int coughCount,
        double quietDb,
        double peakDb,
        int disturbedSec,
        double ambientLux,
        boolean screenOn,
        boolean charging
    ) {
        return String.format(
            Locale.US,
            "{\"minute_ts\":%d,\"motion_mg\":%.2f,\"motion_peaks\":%d,\"cough_count\":%d,"
                + "\"quiet_db\":%.1f,\"peak_db\":%.1f,\"disturbed_sec\":%d,\"ambient_lux\":%.2f,"
                + "\"screen_on\":%d,\"charging\":%d}",
            (minuteTs / 60L) * 60L,
            Math.max(0.0, motionMg),
            Math.max(0, motionPeaks),
            Math.max(0, coughCount),
            quietDb,
            peakDb,
            Math.max(0, Math.min(60, disturbedSec)),
            ambientLux,
            screenOn ? 1 : 0,
            charging ? 1 : 0
        );
    }

    public static String extractJsonString(String json, String key) {
        if (json == null || key == null) return "";
        String pattern = "\"" + key + "\"";
        int idx = json.indexOf(pattern);
        if (idx < 0) return "";
        int colon = json.indexOf(':', idx + pattern.length());
        if (colon < 0) return "";
        int q1 = json.indexOf('"', colon + 1);
        if (q1 < 0) return "";
        StringBuilder out = new StringBuilder();
        boolean esc = false;
        for (int i = q1 + 1; i < json.length(); i++) {
            char c = json.charAt(i);
            if (esc) {
                out.append(c);
                esc = false;
            } else if (c == '\\') {
                esc = true;
            } else if (c == '"') {
                return out.toString();
            } else {
                out.append(c);
            }
        }
        return "";
    }

    public static List<String> splitQueueLines(String raw) {
        List<String> list = new ArrayList<>();
        if (raw == null || raw.isEmpty()) return list;
        String[] parts = raw.split("\n");
        for (String p : parts) {
            String t = p.trim();
            if (!t.isEmpty() && t.startsWith("{")) {
                list.add(t);
            }
        }
        return list;
    }

    public static String appendQueueLine(String existingRaw, String jsonLine) {
        return appendQueueLineCapped(existingRaw, jsonLine, MAX_QUEUE);
    }

    public static String appendQueueLineCapped(String existingRaw, String jsonLine, int maxItems) {
        List<String> items = splitQueueLines(existingRaw);
        items.add(jsonLine);
        while (items.size() > maxItems) {
            items.remove(0);
        }
        return joinLines(items);
    }

    public static String joinLines(List<String> items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) sb.append('\n');
            sb.append(items.get(i));
        }
        return sb.toString();
    }

    public static boolean postJsonToPath(String serverUrl, String apiToken, String path, String payloadJson) {
        String base = normalizeServerUrl(serverUrl);
        if (base.isEmpty() || apiToken == null || apiToken.isEmpty()) return false;
        HttpURLConnection conn = null;
        try {
            URL url = new URL(base + path);
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(3500);
            conn.setReadTimeout(4500);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            conn.setRequestProperty("Authorization", "Bearer " + apiToken.trim());
            byte[] body = payloadJson.getBytes(StandardCharsets.UTF_8);
            conn.setFixedLengthStreamingMode(body.length);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(body);
            }
            int code = conn.getResponseCode();
            return code >= 200 && code < 300;
        } catch (Exception e) {
            return false;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    public static boolean postEventPayload(String serverUrl, String apiToken, String payloadJson) {
        return postJsonToPath(serverUrl, apiToken, "/api/v1/phone/event", payloadJson);
    }

    public static boolean postEpochsBatch(String serverUrl, String apiToken, List<String> epochJsonItems) {
        if (epochJsonItems == null || epochJsonItems.isEmpty()) return true;
        StringBuilder sb = new StringBuilder(epochJsonItems.size() * 140 + 32);
        sb.append("{\"epochs\":[");
        for (int i = 0; i < epochJsonItems.size(); i++) {
            if (i > 0) sb.append(',');
            sb.append(epochJsonItems.get(i));
        }
        sb.append("]}");
        return postJsonToPath(serverUrl, apiToken, "/api/v1/phone/epochs", sb.toString());
    }

    public static PairResult tryAutoPairHost(String hostIp, int port) {
        HttpURLConnection conn = null;
        try {
            try (Socket s = new Socket()) {
                s.connect(new InetSocketAddress(hostIp, port), 350);
            }
            URL url = new URL("http://" + hostIp + ":" + port + "/api/v1/auto-pair");
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(800);
            conn.setReadTimeout(1200);
            if (conn.getResponseCode() != 200) return null;
            StringBuilder sb = new StringBuilder();
            try (InputStream is = conn.getInputStream();
                 BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    sb.append(line);
                }
            }
            String json = sb.toString();
            String token = extractJsonString(json, "api_token");
            String srv = extractJsonString(json, "server_url");
            if (srv.isEmpty()) {
                srv = "http://" + hostIp + ":" + port;
            }
            PairResult pr = new PairResult(srv, token);
            return pr.isValid() ? pr : null;
        } catch (Exception e) {
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    public static PairResult discoverOnLocalSubnet(int port) {
        List<String> prefixes = findPrivateIpv4Prefixes();
        if (prefixes.isEmpty()) return null;
        ExecutorService pool = Executors.newFixedThreadPool(32);
        try {
            for (String prefix : prefixes) {
                List<Callable<PairResult>> tasks = new ArrayList<>(254);
                for (int host = 1; host <= 254; host++) {
                    final String candidate = prefix + host;
                    tasks.add(() -> tryAutoPairHost(candidate, port));
                }
                List<Future<PairResult>> futures = pool.invokeAll(tasks, 4, TimeUnit.SECONDS);
                for (Future<PairResult> f : futures) {
                    if (f.isDone() && !f.isCancelled()) {
                        try {
                            PairResult pr = f.get();
                            if (pr != null && pr.isValid()) {
                                return pr;
                            }
                        } catch (Exception ignored) {
                        }
                    }
                }
            }
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        } finally {
            pool.shutdownNow();
        }
        return null;
    }

    public static List<String> findPrivateIpv4Prefixes() {
        List<String> prefixes = new ArrayList<>();
        try {
            Enumeration<NetworkInterface> ifaces = NetworkInterface.getNetworkInterfaces();
            if (ifaces == null) return prefixes;
            while (ifaces.hasMoreElements()) {
                NetworkInterface nif = ifaces.nextElement();
                if (!nif.isUp() || nif.isLoopback()) continue;
                Enumeration<InetAddress> addrs = nif.getInetAddresses();
                while (addrs.hasMoreElements()) {
                    InetAddress addr = addrs.nextElement();
                    if (addr instanceof Inet4Address && addr.isSiteLocalAddress()) {
                        String ip = addr.getHostAddress();
                        int lastDot = ip.lastIndexOf('.');
                        if (lastDot > 0) {
                            String p = ip.substring(0, lastDot + 1);
                            if (!prefixes.contains(p)) {
                                prefixes.add(p);
                            }
                        }
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return prefixes;
    }
}
