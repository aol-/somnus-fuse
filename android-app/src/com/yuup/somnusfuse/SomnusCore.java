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
import java.util.Enumeration;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

/**
 * Pure-Java protocol helpers, JSON builder/parser, offline queue ring-buffer, and fast LAN auto-pair scanner.
 */
public final class SomnusCore {
    public static final int DEFAULT_PORT = 8940;
    public static final int MAX_QUEUE = 240;

    private SomnusCore() {}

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
        List<String> items = splitQueueLines(existingRaw);
        items.add(jsonLine);
        while (items.size() > MAX_QUEUE) {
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

    public static boolean postEventPayload(String serverUrl, String apiToken, String payloadJson) {
        String base = normalizeServerUrl(serverUrl);
        if (base.isEmpty() || apiToken == null || apiToken.isEmpty()) return false;
        HttpURLConnection conn = null;
        try {
            URL url = new URL(base + "/api/v1/phone/event");
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(3500);
            conn.setReadTimeout(4000);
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
