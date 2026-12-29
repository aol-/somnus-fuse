package com.yuup.somnusfuse;

import java.util.List;
import java.util.Random;

/**
 * Pure-JVM self-test verifying JSON builders, offline queue caps, and in-RAM acoustic cough-burst DSP.
 */
public final class SomnusSelfTest {
    public static void main(String[] args) {
        String json = SomnusCore.buildEventJson("screen_unlock", 1798560000L, 87, Boolean.TRUE, "Pixel 11 Pro XL");
        assertTrue(json.contains("\"event\":\"screen_unlock\""), "event field");
        assertTrue(json.contains("\"battery\":87"), "battery field");
        assertTrue(json.contains("\"charging\":true"), "charging field");

        String epJson = SomnusCore.buildEpochJson(1798560033L, 14.25, 2, 4, -56.2, -22.5, 9, 0.4, false, true);
        assertTrue(epJson.contains("\"minute_ts\":1798560000"), "minute aligned");
        assertTrue(epJson.contains("\"cough_count\":4"), "cough_count");

        String sampleResp = "{\"ok\":true,\"server_url\":\"http://192.168.1.10:8940\",\"api_token\":\"tok_abc_123\"}";
        assertEquals("http://192.168.1.10:8940", SomnusCore.extractJsonString(sampleResp, "server_url"), "extract url");
        assertEquals("tok_abc_123", SomnusCore.extractJsonString(sampleResp, "api_token"), "extract token");

        // Test CoughBurstTracker: steady 100 Hz fan hum must register 0 coughs; 3 broadband cough bursts must register 3
        SomnusCore.CoughBurstTracker dsp = new SomnusCore.CoughBurstTracker();
        short[] humFrame = new short[1024];
        for (int i = 0; i < 1024; i++) {
            humFrame[i] = (short) (Math.sin(2.0 * Math.PI * 100.0 * i / 16000.0) * 180); // ~ -48 dBFS low-freq hum
        }
        for (int f = 0; f < 40; f++) {
            dsp.processFrame(humFrame, 1024);
        }
        SomnusCore.AcousticSnapshot quietSnap = dsp.drainMinute();
        assertEquals("0", String.valueOf(quietSnap.coughCount), "steady fan hum = 0 coughs");

        Random rng = new Random(42);
        short[] coughFrame = new short[1024];
        for (int i = 0; i < 1024; i++) {
            coughFrame[i] = (short) ((rng.nextDouble() * 2.0 - 1.0) * 9500); // ~ -15 dBFS broadband turbulent burst
        }
        for (int bout = 0; bout < 3; bout++) {
            dsp.processFrame(coughFrame, 1024);
            dsp.processFrame(coughFrame, 1024);
            dsp.processFrame(coughFrame, 1024); // ~192 ms explosive cough
            for (int rest = 0; rest < 8; rest++) {
                dsp.processFrame(humFrame, 1024); // ~512 ms gap (> 320 ms refractory)
            }
        }
        SomnusCore.AcousticSnapshot coughSnap = dsp.drainMinute();
        assertEquals("3", String.valueOf(coughSnap.coughCount), "3 explosive broadband coughs detected");

        String q = "";
        for (int i = 0; i < 250; i++) {
            q = SomnusCore.appendQueueLine(q, "{\"event\":\"ping\",\"ts\":" + i + "}");
        }
        List<String> lines = SomnusCore.splitQueueLines(q);
        assertEquals(String.valueOf(SomnusCore.MAX_QUEUE), String.valueOf(lines.size()), "ring buffer cap");
        System.out.println("SomnusSelfTest: ALL DSP & PROTOCOL CHECKS PASSED");
    }

    private static void assertTrue(boolean cond, String label) {
        if (!cond) throw new AssertionError("Failed: " + label);
    }

    private static void assertEquals(String expected, String actual, String label) {
        if (!expected.equals(actual)) {
            throw new AssertionError("Failed " + label + ": expected=" + expected + " actual=" + actual);
        }
    }
}
