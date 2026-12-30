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

        // Test Night-Only & Daytime Off rules
        // 1) Daytime 14:00 unplugged on battery -> DORMANT (false)
        assertTrue(!SomnusCore.shouldRunBedsideSampler(14, 0, false, false, false, 0L, 1000L), "daytime battery dormant");
        // 2) Daytime 14:00 plugged into desk/car charger with screen off -> MUST STAY OFF (false - no daytime mic!)
        assertTrue(!SomnusCore.shouldRunBedsideSampler(14, 0, false, true, false, 0L, 1000L), "daytime charger stays off");
        // 3) Daytime 14:00 unplugged with explicit 2h Nap button active -> ACTIVE (true)
        assertTrue(SomnusCore.shouldRunBedsideSampler(14, 0, false, false, false, 2000L, 1000L), "daytime 2h nap button active");
        // 4) Night 23:15 while actively scrolling unlocked screen -> PAUSED (false)
        assertTrue(!SomnusCore.shouldRunBedsideSampler(23, 15, true, true, true, 0L, 1000L), "paused while screen unlocked");
        // 5) Night 23:15 with screen locked (even on battery) -> ACTIVE (true)
        assertTrue(SomnusCore.shouldRunBedsideSampler(23, 15, false, false, true, 0L, 1000L), "night locked active");
        // 6) Sleeping in at 11:15 AM (screen still locked from overnight latch) -> CONTINUES seamlessly (true)
        assertTrue(SomnusCore.shouldRunBedsideSampler(11, 15, false, false, true, 0L, 1000L), "flu sleep-in past 10am continues");

        // Test Night-Only daytime idle hours & morning unlock auto-close
        assertTrue(SomnusCore.isDaytimeIdleHours(15, 30, 22, 15), "15:30 is daytime idle for 22:15 bedtime");
        assertTrue(!SomnusCore.isDaytimeIdleHours(21, 30, 22, 15), "21:30 is pre-bed evening window for 22:15 bedtime");
        assertTrue(SomnusCore.isDaytimeIdleHours(16, 0, 0, 30), "16:00 is daytime idle for 00:30 post-midnight bedtime");
        assertTrue(!SomnusCore.shouldAutoStopOnMorningUnlock(2, 30, 10_000L, 25_000L, 0L), "02:30 mid-night wakeup does not stop sensor");
        assertTrue(SomnusCore.shouldAutoStopOnMorningUnlock(7, 30, 10_000L, 10_000L + 8 * 3600L, 0L), "07:30 morning wakeup auto-stops & closes app");
        assertTrue(SomnusCore.shouldAutoStopOnMorningUnlock(11, 5, 0L, 50_000L, 0L), "11:05 daytime unlock auto-stops lingering session");

        long nowSampleMs = 1798576800_000L;
        long nextBedMs = SomnusCore.computeNextBedtimeEpochMs(nowSampleMs, 22, 15);
        assertTrue(nextBedMs > nowSampleMs, "next bedtime strictly in future");
        assertTrue((nextBedMs - nowSampleMs) <= 86400_000L + 3600_000L, "next bedtime within ~24h");
        assertEquals("22:15", SomnusCore.formatHhMm(22, 15), "formatHhMm");

        String q = "";
        for (int i = 0; i < 250; i++) {
            q = SomnusCore.appendQueueLine(q, "{\"event\":\"ping\",\"ts\":" + i + "}");
        }
        List<String> lines = SomnusCore.splitQueueLines(q);
        assertEquals(String.valueOf(SomnusCore.MAX_QUEUE), String.valueOf(lines.size()), "ring buffer cap");

        // v1.6.0 tests: NaN/Infinity epoch sanitization, epoch queue deduplication, chunking, negative-mod safety, DSP edge safety
        String nanEpoch = SomnusCore.buildEpochJson(
            1798560065L, Double.NaN, -3, -2, Double.NEGATIVE_INFINITY, Double.POSITIVE_INFINITY, 999, Double.NaN, true, false
        );
        assertTrue(!nanEpoch.contains("NaN") && !nanEpoch.contains("Infinity"), "non-finite epoch floats sanitized");
        assertTrue(nanEpoch.contains("\"minute_ts\":1798560060"), "minute aligned on sanitized epoch");
        assertTrue(nanEpoch.contains("\"motion_mg\":0.00"), "NaN motion -> 0.00");
        assertTrue(nanEpoch.contains("\"disturbed_sec\":60"), "disturbed_sec clamped to 60");
        assertTrue(nanEpoch.contains("\"ambient_lux\":-1.00"), "NaN lux -> -1.00");

        assertEquals("1798560060", String.valueOf(SomnusCore.extractJsonLong(nanEpoch, "minute_ts", -1L)), "extractJsonLong");
        assertEquals("42", String.valueOf(SomnusCore.extractJsonLong("{\"minute_ts\":\"bad\",\"minute_ts\":42}", "minute_ts", -1L)), "extractJsonLong skips non-numeric");
        assertEquals("a\\nb\\tc\\rd", SomnusCore.escapeJson("a\nb\tc\rd\u007f"), "escapeJson escapes whitespace & strips 0x7F");
        assertEquals("hello \"world\"\nline2", SomnusCore.extractJsonString("{\"msg\":\"hello \\\"world\\\"\\nline2\"}", "msg"), "extractJsonString escapes");
        assertEquals("real", SomnusCore.extractJsonString("{\"note\":\"fake \\\"key\\\" val\",\"key\":\"real\"}", "key"), "extractJsonString skips value match");

        // Offline epoch queue deduplicates matching minute_ts while honoring cap
        String epQ = "";
        epQ = SomnusCore.appendOrMergeEpochLineCapped(epQ, SomnusCore.buildEpochJson(1798560000L, 1.0, 0, 0, -60, -55, 0, 0.2, false, true), 5);
        epQ = SomnusCore.appendOrMergeEpochLineCapped(epQ, SomnusCore.buildEpochJson(1798560060L, 2.0, 0, 1, -60, -40, 2, 0.2, false, true), 5);
        epQ = SomnusCore.appendOrMergeEpochLineCapped(epQ, SomnusCore.buildEpochJson(1798560000L, 8.5, 2, 3, -58, -30, 5, 0.3, false, true), 5);
        List<String> mergedEps = SomnusCore.splitQueueLines(epQ);
        assertEquals("2", String.valueOf(mergedEps.size()), "duplicate minute_ts merged in queue");
        assertTrue(mergedEps.get(0).contains("\"cough_count\":3"), "merged epoch carries updated values");

        // Chunk splitting for large offline recovery backlogs
        List<List<String>> chunks = SomnusCore.chunkList(lines, 100);
        assertEquals("3", String.valueOf(chunks.size()), "240 items in chunks of 100 -> 3 chunks");
        assertEquals("40", String.valueOf(chunks.get(2).size()), "final chunk size");

        // Negative hour/minute normalization never fails
        assertTrue(!SomnusCore.isDaytimeIdleHours(-1, 30, 22, 15), "negative hour wraps to 23:30 (night)");
        assertTrue(SomnusCore.shouldRunBedsideSampler(-1, 0, false, false, false, 0L, 1000L), "negative hour -1 wraps to 23:00 nocturnal");

        // CoughBurstTracker bounds and silence/saturation safety
        short[] shortBuf = new short[32];
        dsp.processFrame(shortBuf, 9999); // length > pcm.length must not throw
        short[] silentBuf = new short[1024];
        dsp.processFrame(silentBuf, 1024);
        SomnusCore.AcousticSnapshot edgeSnap = dsp.drainMinute();
        assertTrue(Double.isFinite(edgeSnap.quietDb) && Double.isFinite(edgeSnap.peakDb), "DSP stays finite on silence/clamped frame");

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
