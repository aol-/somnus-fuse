"""Unit and integration tests for Somnus Fuse."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from somnus_fuse.analyzer import (
    analyze_sleep_history,
    circular_diff_minutes,
    circular_stats_minutes,
    render_markdown_report,
)
from somnus_fuse.android_templates import build_android_endpoints, build_tasker_profile_xml
from somnus_fuse.collectors import normalize_phone_webhook, parse_journal_lines
from somnus_fuse.config import DEFAULT_CONFIG
from somnus_fuse.db import SomnusDB
from somnus_fuse.notifier import PairingNotifier
from somnus_fuse.server import SomnusDaemon, make_handler


class TestSomnusFuse(unittest.TestCase):
    def test_circular_midnight_wraparound(self) -> None:
        # 23:30 (1410) and 00:30 (30) must average to 00:00 (0 / 1440), never 12:00 (720)
        mean_min, sd_min = circular_stats_minutes([1410.0, 30.0])
        self.assertIsNotNone(mean_min)
        assert mean_min is not None and sd_min is not None
        dist_from_midnight = abs(circular_diff_minutes(mean_min, 0.0))
        self.assertLess(dist_from_midnight, 1.0)
        self.assertAlmostEqual(sd_min, 30.0, delta=2.0)

    def test_parse_journal_lines_filters_spurious_and_backdates_idle(self) -> None:
        sample = [
            "2026-12-26T20:22:29-05:00 host gnome-idle-watcher.sh[100]: [display-wake] Waking displays due to physical key/button press on Keychron Q5 Pro.",
            "2026-12-26T21:43:27-05:00 host gnome-idle-watcher.sh[100]: [display-sleep] Idle sleep deferred by active media (PipeWire audio stream (Plex)).",
            "2026-12-26T22:55:00-05:00 host gnome-idle-watcher.sh[100]: [display-sleep] Physical idle timeout reached (300s); entering deep sleep (PowerSaveMode=3).",
            "2026-12-26T22:55:01-05:00 host gnome-idle-watcher.sh[100]: [display-sleep] Locked displays in deep sleep (PowerSaveMode=3); physical mouse/keyboard wake armed (4 device(s)).",
            "2026-12-27T03:15:10-05:00 host gnome-idle-watcher.sh[100]: [display-sleep] Blocked spurious non-physical wake (no physical mouse/keyboard input); re-asserting PowerSaveMode=3.",
            "2026-12-27T03:15:11-05:00 host gnome-idle-watcher.sh[100]: [display-sleep] Locked displays in deep sleep (PowerSaveMode=3); physical mouse/keyboard wake armed (4 device(s)).",
            "2026-12-27T08:15:12-05:00 host gnome-idle-watcher.sh[100]: [display-wake] Waking displays due to physical key/button press on Keychron Q5 Pro.",
        ]
        events = parse_journal_lines(sample)
        kinds = [(e["kind"], e["detail"]) for e in events]
        self.assertEqual(
            kinds,
            [
                ("pc_wake", "keyboard"),
                ("pc_media", "Plex"),
                ("pc_sleep", "idle_timeout"),
                ("pc_wake", "keyboard"),
            ],
        )
        # Verify 300s idle backdating on 22:55:00 -> 22:50:00
        expected_ts = int(datetime.fromisoformat("2026-12-26T22:50:00-05:00").timestamp())
        self.assertEqual(events[2]["ts"], expected_ts)

    def test_pc_plus_phone_sensor_fusion_and_post_pc_scroll(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "test.db")
            local_tz = datetime.now().astimezone().tzinfo or timezone.utc
            base_day = datetime(2026, 12, 20, 0, 0, tzinfo=local_tz)

            def ts_at(day_offset: int, hh: int, mm: int, ss: int = 0) -> int:
                dt = base_day + timedelta(days=day_offset, hours=hh, minutes=mm, seconds=ss)
                return int(dt.timestamp())

            # PC active 19:00 -> sleeps at 22:30 after Plex media
            db.insert_event(ts=ts_at(0, 19, 0), source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=ts_at(0, 21, 50), source="pc", kind="pc_media", detail="Plex")
            db.insert_event(ts=ts_at(0, 22, 30), source="pc", kind="pc_sleep", detail="manual_sleep")

            # Android phone keeps scrolling in bed from 22:35 until 01:00!
            db.insert_event(ts=ts_at(0, 22, 35), source="phone", kind="phone_unlock", detail="bat=74%")
            db.insert_event(ts=ts_at(0, 23, 15), source="phone", kind="phone_unlock", detail="bat=69%")
            db.insert_event(ts=ts_at(0, 23, 55), source="phone", kind="phone_unlock", detail="bat=64%")
            db.insert_event(ts=ts_at(1, 0, 30), source="phone", kind="phone_unlock", detail="bat=60%")
            db.insert_event(ts=ts_at(1, 0, 58), source="phone", kind="phone_charging_on", detail="bat=58%")
            db.insert_event(ts=ts_at(1, 1, 0), source="phone", kind="phone_screen_off", detail="bat=58%")

            # Brief 45s lockscreen clock glance at 04:10 AM (must NOT break sleep or add WASO)
            db.insert_event(ts=ts_at(1, 4, 10, 0), source="phone", kind="phone_screen_on", detail="bat=92%")
            db.insert_event(ts=ts_at(1, 4, 10, 45), source="phone", kind="phone_screen_off", detail="bat=92%")

            # Morning wake on Android phone at 08:30, then PC desk wake 30m later at 09:00
            db.insert_event(ts=ts_at(1, 8, 30), source="phone", kind="phone_unlock", detail="bat=100%")
            db.insert_event(ts=ts_at(1, 9, 0), source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=ts_at(1, 12, 0), source="pc", kind="pc_active", detail="heartbeat")

            cfg = dict(DEFAULT_CONFIG)
            analysis = analyze_sleep_history(db, cfg, days=3, now_ts=ts_at(1, 18, 0))
            nights = [n for n in analysis["nights"] if n["night_date"] == "2026-12-20"]
            self.assertEqual(len(nights), 1)
            night = nights[0]

            self.assertEqual(night["status"], "complete")
            self.assertEqual(night["sleep_start_hhmm"], "01:00")
            self.assertEqual(night["wake_hhmm"], "08:30")
            self.assertEqual(night["net_sleep_minutes"], 450)
            self.assertEqual(night["waso_minutes"], 0)
            self.assertGreaterEqual(night["glances"], 1)
            self.assertEqual(night["bedtime_trigger"], "phone")
            self.assertAlmostEqual(night["post_pc_phone_minutes"], 150, delta=3)
            self.assertAlmostEqual(night["morning_phone_linger_minutes"], 30, delta=2)

            md = render_markdown_report(analysis)
            self.assertIn("Somnus Fuse", md)
            self.assertIn("2026-12-20", md)

    def test_waso_mid_sleep_awakening_stitching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "waso.db")
            local_tz = datetime.now().astimezone().tzinfo or timezone.utc
            base_day = datetime(2026, 12, 22, 0, 0, tzinfo=local_tz)

            def ts_at(day_offset: int, hh: int, mm: int) -> int:
                return int((base_day + timedelta(days=day_offset, hours=hh, minutes=mm)).timestamp())

            db.insert_event(ts=ts_at(0, 20, 0), source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=ts_at(1, 0, 30), source="pc", kind="pc_sleep", detail="manual_sleep")
            # 25-minute mid-night phone awakening 03:30 -> 03:55
            db.insert_event(ts=ts_at(1, 3, 30), source="phone", kind="phone_unlock", detail="bat=85%")
            db.insert_event(ts=ts_at(1, 3, 55), source="phone", kind="phone_screen_off", detail="bat=83%")
            # Final wake at 08:30
            db.insert_event(ts=ts_at(1, 8, 30), source="pc", kind="pc_wake", detail="keyboard")

            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=2, now_ts=ts_at(1, 17, 0))
            night = [n for n in analysis["nights"] if n["night_date"] == "2026-12-22"][0]
            self.assertEqual(night["sleep_start_hhmm"], "00:30")
            self.assertEqual(night["wake_hhmm"], "08:30")
            self.assertEqual(night["awakenings"], 1)
            self.assertAlmostEqual(night["waso_minutes"], 25, delta=2)
            self.assertAlmostEqual(night["net_sleep_minutes"], 455, delta=2)

    def test_attached_deep_sleep_and_morning_errand_cutoff(self) -> None:
        sample = [
            "2026-12-12T23:57:51-05:00 host gnome-idle-watcher.sh[10]: [display-wake] Physical wake confirmed via extension wake stamp; unlocking.",
            "2026-12-13T00:07:41-05:00 host gnome-idle-watcher.sh[10]: [display-sleep] Physical idle timeout reached (900s); entering deep sleep (PowerSaveMode=3).",
            "2026-12-13T00:09:14-05:00 host systemd[1]: Started GNOME Hardware Idle Watcher.",
            "2026-12-13T00:09:14-05:00 host gnome-idle-watcher.sh[11]: [display-sleep] Attached to active deep sleep (PowerSaveMode=3); watching 4 physical mouse/keyboard device(s).",
            "2026-12-13T06:32:05-05:00 host gnome-idle-watcher.sh[11]: [display-wake] Waking displays due to physical key/button press on Keychron Q5 Pro.",
            "2026-12-13T07:45:37-05:00 host gnome-idle-watcher.sh[11]: [display-sleep] Locked displays in deep sleep (PowerSaveMode=3); physical mouse/keyboard wake armed (4 device(s)).",
            "2026-12-13T09:43:10-05:00 host gnome-idle-watcher.sh[11]: [display-wake] Waking displays due to physical key/button press on Keychron Q5 Pro.",
        ]
        parsed = parse_journal_lines(sample)
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "dec12.db")
            db.insert_events_bulk(parsed)
            end_ts = int(datetime.fromisoformat("2026-12-13T17:00:00-05:00").timestamp())
            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=2, now_ts=end_ts)
            night = [n for n in analysis["nights"] if n["night_date"] == "2026-12-12"][0]
            self.assertEqual(night["status"], "complete")
            self.assertEqual(night["sleep_start_hhmm"], "00:08")
            self.assertEqual(night["wake_hhmm"], "06:32")
            self.assertAlmostEqual(night["net_sleep_minutes"], 384, delta=3)

    def test_backdated_idle_sleep_supersedes_countdown_heartbeat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "countdown.db")
            t_wake = int(datetime.fromisoformat("2026-12-28T22:12:17-05:00").timestamp())
            t_brave = int(datetime.fromisoformat("2026-12-28T22:19:34-05:00").timestamp())
            t_poll_mid = int(datetime.fromisoformat("2026-12-28T23:06:03-05:00").timestamp())
            t_sleep_eff = int(datetime.fromisoformat("2026-12-28T23:04:02-05:00").timestamp())
            t_sleep_off = int(datetime.fromisoformat("2026-12-28T23:09:03-05:00").timestamp())
            t_morning = int(datetime.fromisoformat("2026-12-29T07:06:17-05:00").timestamp())
            t_now = int(datetime.fromisoformat("2026-12-29T10:44:00-05:00").timestamp())

            db.insert_event(ts=t_wake, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t_brave, source="pc", kind="pc_media", detail="Brave")
            # Live poll happened during 5m countdown at 23:06:03 before displays slept at 23:09:03
            db.insert_event(ts=t_poll_mid, source="pc", kind="pc_media", detail="Chrome")
            db.insert_event(
                ts=t_sleep_eff,
                source="pc",
                kind="pc_sleep",
                detail="idle_timeout",
                payload={"display_off_ts": t_sleep_off, "idle_timeout_sec": 301},
            )
            db.insert_event(ts=t_morning, source="pc", kind="pc_wake", detail="keyboard")

            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=2, now_ts=t_now)
            night = [n for n in analysis["nights"] if n["night_date"] == "2026-12-28"][0]
            self.assertEqual(night["status"], "complete")
            self.assertEqual(night["sleep_start_hhmm"], "23:05")
            self.assertEqual(night["wake_hhmm"], "07:06")
            self.assertAlmostEqual(night["net_sleep_minutes"], 481, delta=3)

    def test_http_api_and_pairing_notifier(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "srv.db")
            cfg = dict(DEFAULT_CONFIG)
            cfg["api_token"] = "secret_test_token_123"
            cfg["pairing_key"] = "pair_key_456"
            cfg["desktop_notifications"] = False

            daemon = SomnusDaemon(db, cfg)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(daemon))
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                # 1. Health endpoint
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=3) as r:
                    health = json.loads(r.read().decode())
                    self.assertTrue(health["ok"])

                # 2. Post phone event -> marks phone paired automatically
                self.assertIsNone(db.get_meta("phone_paired_at"))
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/phone/event",
                    data=json.dumps({"event": "screen_unlock", "battery": 88, "charging": True}).encode(),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": "Bearer secret_test_token_123",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as r:
                    res = json.loads(r.read().decode())
                    self.assertTrue(res["ok"])
                    self.assertEqual(res["kind"], "phone_unlock")

                self.assertIsNotNone(db.get_meta("phone_paired_at"))
                notifier = PairingNotifier(db, cfg, "http://127.0.0.1/setup")
                self.assertFalse(notifier.check_daily_unpaired_reminder())

                # 3. Verify Tasker XML & endpoint builders
                ep = build_android_endpoints(f"http://127.0.0.1:{port}", cfg["api_token"])
                self.assertIn("secret_test_token_123", ep["unlock_ping_url"])
                xml = build_tasker_profile_xml(f"http://127.0.0.1:{port}", cfg["api_token"])
                self.assertIn("<TaskerData", xml)

                # 4. Sleep as Android webhook normalization
                norm = normalize_phone_webhook({"event": "sleep_tracking_started", "bat": "91%"})
                self.assertEqual(norm["kind"], "phone_sleep_start")
                self.assertEqual(norm["payload"]["battery"], 91)

                # 5. Ambiguous mobile pairing key normalization (l/I/1 and O/0) + dynamic Host base URL
                daemon.cfg["pairing_key"] = "NlOL1Vsy"
                self.assertTrue(daemon.check_pairing_key("N10L1Vsy"))
                self.assertTrue(daemon.check_pairing_key("nIoL1vsy"))
                self.assertEqual(daemon.resolve_base_url("192.168.1.10:8940"), "http://192.168.1.10:8940")

                # 6. Auto-pair endpoint for native Android companion app
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/auto-pair", timeout=3) as r:
                    ap = json.loads(r.read().decode())
                    self.assertTrue(ap["ok"])
                    self.assertEqual(ap["api_token"], "secret_test_token_123")
            finally:
                daemon.stop()
                httpd.shutdown()
                httpd.server_close()

    def test_granular_biometric_cough_and_actigraphy_stages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "flu.db")
            t_wake_eve = int(datetime.fromisoformat("2026-12-28T20:00:00-05:00").timestamp())
            t_bed = int(datetime.fromisoformat("2026-12-28T23:00:00-05:00").timestamp())
            t_morn = int(datetime.fromisoformat("2026-12-29T07:00:00-05:00").timestamp())
            t_now = int(datetime.fromisoformat("2026-12-29T11:00:00-05:00").timestamp())

            db.insert_event(ts=t_wake_eve, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t_bed, source="pc", kind="pc_sleep", detail="manual_sleep")
            db.insert_event(ts=t_morn, source="pc", kind="pc_wake", detail="keyboard")

            # Feed 480 1-minute bedside epochs: 180m coughing fit + 60m restless + 240m deep stillness
            epochs = []
            for i in range(480):
                mts = t_bed + i * 60
                if i < 180:
                    epochs.append({"minute_ts": mts, "cough_count": 3, "motion_mg": 38.0, "motion_peaks": 2, "disturbed_sec": 18, "ambient_lux": 0.5})
                elif i < 240:
                    epochs.append({"minute_ts": mts, "cough_count": 0, "motion_mg": 32.0, "motion_peaks": 2, "disturbed_sec": 4, "ambient_lux": 0.5})
                else:
                    epochs.append({"minute_ts": mts, "cough_count": 0, "motion_mg": 4.0, "motion_peaks": 0, "disturbed_sec": 0, "ambient_lux": 0.2})
            db.upsert_minute_epochs(epochs)

            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=2, now_ts=t_now)
            night = [n for n in analysis["nights"] if n["night_date"] == "2026-12-28"][0]
            g = night["granular"]
            self.assertTrue(g["has_biometrics"])
            self.assertEqual(g["cough_total"], 540)
            self.assertEqual(g["stage_minutes"]["awake_cough"], 180)
            self.assertGreaterEqual(g["stage_minutes"]["deep_stillness"], 220)
            # Net sleep must subtract the 180m coughing disruption (480 - 180 = 300m = 5h 00m, NOT 8h 00m!)
            self.assertAlmostEqual(night["net_sleep_minutes"], 300, delta=5)
            self.assertAlmostEqual(night["sleep_efficiency_pct"], 62.5, delta=2.0)


if __name__ == "__main__":
    unittest.main()
