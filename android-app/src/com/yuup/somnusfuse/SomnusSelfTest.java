package com.yuup.somnusfuse;

import java.util.List;

/**
 * Pure-JVM self-test executed during build_apk.sh before packaging DEX.
 */
public final class SomnusSelfTest {
    public static void main(String[] args) {
        String json = SomnusCore.buildEventJson("screen_unlock", 1798560000L, 87, Boolean.TRUE, "Pixel 9");
        assertTrue(json.contains("\"event\":\"screen_unlock\""), "event field");
        assertTrue(json.contains("\"battery\":87"), "battery field");
        assertTrue(json.contains("\"charging\":true"), "charging field");

        String sampleResp = "{\"ok\":true,\"server_url\":\"http://192.168.1.10:8940\",\"api_token\":\"tok_abc_123\"}";
        assertEquals("http://192.168.1.10:8940", SomnusCore.extractJsonString(sampleResp, "server_url"), "extract url");
        assertEquals("tok_abc_123", SomnusCore.extractJsonString(sampleResp, "api_token"), "extract token");

        String q = "";
        for (int i = 0; i < 250; i++) {
            q = SomnusCore.appendQueueLine(q, "{\"event\":\"ping\",\"ts\":" + i + "}");
        }
        List<String> lines = SomnusCore.splitQueueLines(q);
        assertEquals(String.valueOf(SomnusCore.MAX_QUEUE), String.valueOf(lines.size()), "ring buffer cap");
        assertTrue(lines.get(0).contains("\"ts\":10"), "oldest dropped");
        System.out.println("SomnusSelfTest: ALL CHECKS PASSED");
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
