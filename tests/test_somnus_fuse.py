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

from somnus_fuse import __version__
from somnus_fuse.analyzer import (
    analyze_sleep_history,
    circular_diff_minutes,
    circular_stats_minutes,
    compute_midpoint_drift,
    compute_sleep_regularity_index,
    render_markdown_report,
)
from somnus_fuse.cli import main as cli_main
from somnus_fuse.android_templates import build_android_endpoints, build_tasker_profile_xml
from somnus_fuse.aranet4 import (
    compute_microclimate_score,
    decode_aranet4_manufacturer_data,
    parse_aranet4_csv,
)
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

    def test_aranet4_ble_decoder_csv_importer_and_sleep_fusion(self) -> None:
        import struct

        # 1. Decode synthetic 22-byte SAF Tehnika (0x0702) BLE Smart Home advertisement payload
        # flags=0x21 (Smart Home bit 0x20 set), v1.5.18, co2=684 ppm, temp=21.90°C (438/20),
        # pressure=1001.5 hPa (10015/10), humidity=36%, battery=99%, status=1 (green), interval=60s, age=25s
        header = bytes([0x21, 18, 5, 1, 0, 0, 0, 0])
        metrics = struct.pack("<HHHBBBHH", 684, 438, 10015, 36, 99, 1, 60, 25)
        raw_adv = header + metrics + b"\x04"

        decoded = decode_aranet4_manufacturer_data(raw_adv, now_ts=1767039625, device_name="Aranet4 Bedroom")
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertEqual(decoded["co2_ppm"], 684)
        self.assertAlmostEqual(decoded["temp_c"], 21.90, places=2)
        self.assertAlmostEqual(decoded["temp_f"], 71.42, places=2)
        self.assertEqual(decoded["humidity_pct"], 36)
        self.assertAlmostEqual(decoded["pressure_hpa"], 1001.5, places=1)
        self.assertEqual(decoded["battery_pct"], 99)
        self.assertEqual(decoded["interval_sec"], 60)
        self.assertEqual(decoded["ts"], 1767039600)

        mc = compute_microclimate_score(684, 71.42, 36)
        self.assertEqual(mc["co2_pts"], 40)
        self.assertLess(mc["humidity_pts"], 30)
        self.assertGreater(mc["total"], 70)

        # 2. Parse Aranet4 CSV exports (both °C dd/mm/yyyy and °F mm/dd/yyyy)
        csv_c = (
            'Time(dd/mm/yyyy),"Carbon dioxide(ppm)","Temperature(°C)","Relative humidity(%)","Atmospheric pressure(hPa)"\n'
            '28/12/2026 23:30:00,"720","19.5","44","1002.1"\n'
            '29/12/2026 02:00:00,"1080","19.2","43","1001.8"\n'
            '29/12/2026 06:30:00,"940","18.9","42","1001.4"\n'
        )
        rows_c = parse_aranet4_csv(csv_c, device_name="Aranet4 Bedroom")
        self.assertEqual(len(rows_c), 3)
        self.assertEqual(rows_c[1]["co2_ppm"], 1080)
        self.assertAlmostEqual(rows_c[0]["temp_f"], 67.1, places=1)

        csv_f = (
            'Time(MM/DD/YYYY h:mm:ss A);Carbon dioxide(ppm);Temperature(°F);Relative humidity(%);Atmospheric pressure(psi)\n'
            '12/28/2026 11:45:00 PM;810;66.5;45;14.52\n'
        )
        rows_f = parse_aranet4_csv(csv_f)
        self.assertEqual(len(rows_f), 1)
        self.assertEqual(rows_f[0]["co2_ppm"], 810)
        self.assertAlmostEqual(rows_f[0]["temp_c"], 19.17, places=1)
        self.assertGreater(rows_f[0]["pressure_hpa"], 990.0)

        # 3. End-to-end HTTP CSV import + Nightly Sleep Environment Fusion
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "env.db")
            local_tz = datetime.now().astimezone().tzinfo or timezone.utc
            t_eve = int(datetime(2026, 12, 28, 20, 0, tzinfo=local_tz).timestamp())
            t_bed = int(datetime(2026, 12, 28, 23, 0, tzinfo=local_tz).timestamp())
            t_wake = int(datetime(2026, 12, 29, 7, 0, tzinfo=local_tz).timestamp())
            t_now = int(datetime(2026, 12, 29, 12, 0, tzinfo=local_tz).timestamp())

            db.insert_event(ts=t_eve, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t_bed, source="pc", kind="pc_sleep", detail="manual_sleep")
            db.insert_event(ts=t_wake, source="pc", kind="pc_wake", detail="keyboard")

            cfg = dict(DEFAULT_CONFIG)
            cfg["aranet4_ble_enabled"] = False
            daemon = SomnusDaemon(db, cfg)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(daemon))
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/aranet/import",
                    data=json.dumps({"csv": csv_c, "device_name": "Aranet4 Bedroom"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as r:
                    imp_res = json.loads(r.read().decode())
                    self.assertTrue(imp_res["ok"])
                    self.assertEqual(imp_res["imported"], 3)

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/aranet/history?hours=72", timeout=3) as r:
                    hist = json.loads(r.read().decode())
                    self.assertTrue(hist["ok"])
                    self.assertGreaterEqual(hist["total_stored"], 3)
            finally:
                daemon.stop()
                httpd.shutdown()
                httpd.server_close()

            analysis = analyze_sleep_history(db, cfg, days=2, now_ts=t_now)
            night = [n for n in analysis["nights"] if n["night_date"] == "2026-12-28"][0]
            self.assertTrue(night["environment"]["has_env"])
            self.assertEqual(night["environment"]["co2_peak_ppm"], 1080)
            self.assertIn("aranet4", night["sources_used"])
            bins_with_co2 = [b for b in night["granular"]["hypnogram_5m"] if b.get("co2_ppm") is not None]
            self.assertGreaterEqual(len(bins_with_co2), 3)

    def test_fragmented_coughing_first_sleep_cycle_stitches_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "frag.db")
            t_eve = int(datetime.fromisoformat("2026-12-29T22:30:00-05:00").timestamp())
            t_pc_off = int(datetime.fromisoformat("2026-12-29T23:30:00-05:00").timestamp())
            t_ph_on_bed = int(datetime.fromisoformat("2026-12-29T23:35:00-05:00").timestamp())
            t_sleep_1 = int(datetime.fromisoformat("2026-12-30T00:18:00-05:00").timestamp())
            t_cough_wake = int(datetime.fromisoformat("2026-12-30T01:27:00-05:00").timestamp())
            t_sleep_2 = int(datetime.fromisoformat("2026-12-30T02:28:00-05:00").timestamp())
            t_morn_ph = int(datetime.fromisoformat("2026-12-30T05:42:00-05:00").timestamp())
            t_morn_pc = int(datetime.fromisoformat("2026-12-30T06:56:00-05:00").timestamp())
            t_now = int(datetime.fromisoformat("2026-12-30T08:00:00-05:00").timestamp())

            db.insert_event(ts=t_eve, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t_pc_off, source="pc", kind="pc_sleep", detail="display_sleep")
            db.insert_event(ts=t_ph_on_bed, source="phone", kind="phone_screen_on", detail="bat=84%")
            db.insert_event(ts=t_sleep_1, source="phone", kind="phone_screen_off", detail="bat=79%")
            # 69m first sleep cycle (00:18 -> 01:27), then 61m coughing phone awakening (01:27 -> 02:28)
            db.insert_event(ts=t_cough_wake, source="phone", kind="phone_unlock", detail="bat=77%")
            db.insert_event(ts=t_cough_wake + 25 * 60, source="phone", kind="phone_unlock", detail="bat=75%")
            db.insert_event(ts=t_sleep_2, source="phone", kind="phone_screen_off", detail="bat=70%")
            # Second sleep block (02:28 -> 05:42), morning phone unlock shuts off Night-Only sensor, PC wakes at 06:56
            db.insert_event(ts=t_morn_ph, source="phone", kind="phone_unlock", detail="bat=61%")
            db.insert_event(ts=t_morn_ph + 60, source="phone", kind="phone_screen_off", detail="bat=60%")
            db.insert_event(ts=t_morn_pc, source="pc", kind="pc_wake", detail="keyboard")

            epochs = []
            for m in range((t_sleep_1 // 60) * 60, (t_cough_wake // 60) * 60, 60):
                epochs.append({"minute_ts": m, "cough_count": 0, "motion_mg": 1.0, "motion_peaks": 0, "disturbed_sec": 0, "ambient_lux": 0.0})
            for m in range((t_sleep_2 // 60) * 60, (t_morn_ph // 60) * 60, 60):
                epochs.append({"minute_ts": m, "cough_count": 0, "motion_mg": 1.0, "motion_peaks": 0, "disturbed_sec": 0, "ambient_lux": 0.0})
            db.upsert_minute_epochs(epochs)

            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=2, now_ts=t_now)
            night = [n for n in analysis["nights"] if n["night_date"] == "2026-12-29"][0]
            self.assertEqual(night["sleep_start_hhmm"], "00:18")
            self.assertEqual(night["wake_hhmm"], "05:42")
            self.assertAlmostEqual(night["net_sleep_minutes"], 263, delta=5)

    def test_multi_night_sri_midpoint_drift_and_confidence_analytics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "sri_drift.db")
            local_tz = datetime.now().astimezone().tzinfo or timezone.utc
            # 6 consecutive nights with 20-minute nightly delaying drift crossing midnight:
            # Sleep windows: 23:00-07:00, 23:20-07:20, 23:40-07:40, 00:00-08:00, 00:20-08:20, 00:40-08:40
            base = datetime(2026, 12, 10, 0, 0, tzinfo=local_tz)
            for d in range(6):
                shift_min = d * 20
                eve_wake = base + timedelta(days=d, hours=19, minutes=0)
                bed = base + timedelta(days=d, hours=23, minutes=shift_min)
                wake = bed + timedelta(hours=8)
                db.insert_event(ts=int(eve_wake.timestamp()), source="pc", kind="pc_wake", detail="keyboard")
                db.insert_event(ts=int(bed.timestamp()), source="pc", kind="pc_sleep", detail="manual_sleep")
                db.insert_event(ts=int(wake.timestamp()), source="pc", kind="pc_wake", detail="keyboard")
                # Add biometric epochs on the first 3 nights to test mixed confidence tiers
                if d < 3:
                    eps = [
                        {
                            "minute_ts": (int(bed.timestamp()) // 60) * 60 + m * 60,
                            "motion_mg": 3.0,
                            "motion_peaks": 0,
                            "cough_count": 0,
                            "ambient_lux": 0.2,
                        }
                        for m in range(480)
                    ]
                    db.upsert_minute_epochs(eps)

            now_ts = int((base + timedelta(days=6, hours=18)).timestamp())
            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=10, now_ts=now_ts)
            s = analysis["summary"]
            self.assertEqual(s["completed_nights_count"], 6)
            # SRI should be high (~94.4 for 20m daily shift across 1440m window)
            self.assertIsNotNone(s["sleep_regularity_index"])
            self.assertEqual(s["sri_pairs_count"], 5)
            self.assertGreater(s["sleep_regularity_index"], 85.0)
            self.assertEqual(s["sri_grade"], "Optimal")

            # Midpoint drift must detect +20m/night DELAYING cleanly across midnight wraparound
            drift = s["midpoint_drift"]
            self.assertEqual(drift["direction"], "DELAYING")
            self.assertAlmostEqual(drift["slope_min_per_night"], 20.0, delta=1.5)
            self.assertGreater(drift["recent_vs_prior_min"], 45.0)
            self.assertEqual(drift["nights_analyzed"], 6)

            # Confidence analytics: 3 high biometric nights + 3 low_pc_only nights
            ca = s["confidence_analytics"]
            self.assertEqual(ca["biometric_nights_count"], 3)
            self.assertEqual(ca["tier_counts"]["high"], 3)
            self.assertEqual(ca["tier_counts"]["low_pc_only"], 3)
            self.assertGreater(ca["avg_confidence_score"], 60.0)
            self.assertEqual(ca["dropout_affected_nights"], 0)

            md = render_markdown_report(analysis)
            self.assertIn("Sleep Regularity (SRI)", md)
            self.assertIn("Midpoint Phase Drift", md)
            self.assertIn("Telemetry Confidence", md)

            # Direct helper check: identical consecutive masks yield SRI == 100.0
            from datetime import date as _date

            m_same = [1 if 480 <= i < 960 else 0 for i in range(1440)]
            sri_perfect = compute_sleep_regularity_index([(_date(2026, 12, 1), m_same), (_date(2026, 12, 2), m_same)])
            self.assertEqual(sri_perfect["sri"], 100.0)

    def test_sensor_dropout_stitching_and_pc_dropout_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "dropout.db")
            # Night 1: Biometric sensor drops out mid-night (02:00..02:45) and briefly around 05:35..05:55
            # before resuming 05:55..07:00 without a morning unlock -> must stay stitched & log dropout telemetry
            t_eve = int(datetime.fromisoformat("2026-12-20T20:00:00-05:00").timestamp())
            t_bed = int(datetime.fromisoformat("2026-12-20T23:00:00-05:00").timestamp())
            t_ping = int(datetime.fromisoformat("2026-12-21T05:36:00-05:00").timestamp())
            t_wake = int(datetime.fromisoformat("2026-12-21T07:00:00-05:00").timestamp())

            db.insert_event(ts=t_eve, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t_bed, source="pc", kind="pc_sleep", detail="manual_sleep")
            # Passive phone ping during temporary biometric dropout after 05:30 (NOT an unlock!)
            db.insert_event(ts=t_ping, source="phone", kind="phone_ping", detail="heartbeat")
            db.insert_event(ts=t_wake, source="pc", kind="pc_wake", detail="keyboard")

            eps = []
            for m in range(480):
                # Dropout gaps: [180..225) = 45m, and [395..415) = 20m
                if (180 <= m < 225) or (395 <= m < 415):
                    continue
                eps.append(
                    {
                        "minute_ts": t_bed + m * 60,
                        "motion_mg": 3.5,
                        "motion_peaks": 0,
                        "cough_count": 0,
                        "ambient_lux": 0.1,
                    }
                )
            db.upsert_minute_epochs(eps)

            # Night 2: PC daemon crashed/missed pc_sleep (evening pc_wake 21:00 -> morning pc_wake 07:30)
            # while phone bedside biometrics recorded 23:30..07:00 -> must recover cleanly!
            t2_eve = int(datetime.fromisoformat("2026-12-21T21:00:00-05:00").timestamp())
            t2_bed = int(datetime.fromisoformat("2026-12-21T23:30:00-05:00").timestamp())
            t2_wake = int(datetime.fromisoformat("2026-12-22T07:30:00-05:00").timestamp())
            db.insert_event(ts=t2_eve, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t2_wake, source="pc", kind="pc_wake", detail="keyboard")
            eps2 = [
                {
                    "minute_ts": t2_bed + m * 60,
                    "motion_mg": 2.5,
                    "motion_peaks": 0,
                    "cough_count": 0,
                    "ambient_lux": 0.1,
                }
                for m in range(450)
            ]
            db.upsert_minute_epochs(eps2)

            t_now = int(datetime.fromisoformat("2026-12-22T18:00:00-05:00").timestamp())
            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=4, now_ts=t_now)

            n1 = [n for n in analysis["nights"] if n["night_date"] == "2026-12-20"][0]
            self.assertEqual(n1["status"], "complete")
            self.assertEqual(n1["sleep_start_hhmm"], "23:00")
            self.assertEqual(n1["wake_hhmm"], "07:00")
            self.assertEqual(n1["sensor_health"]["dropout_gap_count"], 2)
            self.assertGreaterEqual(n1["sensor_health"]["dropout_minutes"], 60)
            self.assertEqual(n1["sensor_health"]["max_dropout_gap_min"], 45)
            self.assertLess(n1["confidence_score"], 95)

            n2 = [n for n in analysis["nights"] if n["night_date"] == "2026-12-21"][0]
            self.assertEqual(n2["status"], "complete")
            self.assertTrue(n2["sensor_health"]["pc_dropout_recovered"])
            self.assertEqual(n2["sleep_start_hhmm"], "23:30")
            self.assertEqual(n2["wake_hhmm"], "07:30")
            self.assertGreaterEqual(n2["net_sleep_minutes"], 460)
            self.assertGreaterEqual(analysis["summary"]["confidence_analytics"]["pc_dropout_recovered_nights"], 1)

    def test_dst_spring_forward_and_fall_back_window_resilience(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "dst.db")
            # 2026 US Spring-Forward (2026-03-08 02:00 -> 03:00): 23:00 -> 07:00 local is 7h (420m) elapsed
            t_eve = int(datetime(2026, 3, 7, 20, 0).astimezone().timestamp())
            t_bed = int(datetime(2026, 3, 7, 23, 0).astimezone().timestamp())
            t_wake = int(datetime(2026, 3, 8, 7, 0).astimezone().timestamp())
            t_now = int(datetime(2026, 3, 8, 18, 0).astimezone().timestamp())

            db.insert_event(ts=t_eve, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t_bed, source="pc", kind="pc_sleep", detail="manual_sleep")
            db.insert_event(ts=t_wake, source="pc", kind="pc_wake", detail="keyboard")

            analysis = analyze_sleep_history(db, dict(DEFAULT_CONFIG), days=2, now_ts=t_now)
            n = [x for x in analysis["nights"] if x["night_date"] == "2026-03-07"][0]
            self.assertEqual(n["status"], "complete")
            self.assertEqual(n["sleep_start_hhmm"], "23:00")
            self.assertEqual(n["wake_hhmm"], "07:00")
            expected_min = (t_wake - t_bed) // 60
            self.assertAlmostEqual(n["net_sleep_minutes"], expected_min, delta=2)

    def test_api_and_db_reject_malformed_and_non_finite_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "val.db")
            # DB must skip non-finite / malformed epoch, event, and env rows without crashing
            self.assertFalse(db.insert_event(ts=float("nan"), source="pc", kind="pc_wake", detail="bad"))
            self.assertEqual(db.insert_events_bulk([{"ts": float("inf"), "source": "pc", "kind": "pc_wake"}]), 0)
            up_ep = db.upsert_minute_epochs(
                [
                    {"minute_ts": float("nan"), "motion_mg": 1.0},
                    {"minute_ts": 1767000000, "motion_mg": float("nan"), "quiet_db": float("inf"), "cough_count": "bad"},
                ]
            )
            self.assertEqual(up_ep, 1)
            up_env = db.upsert_env_readings(
                [
                    {"minute_ts": 1767000000, "co2_ppm": float("nan"), "temp_c": 20.0, "humidity_pct": 45},
                    {"ts": 1767000060, "minute_ts": -600, "co2_ppm": 700, "temp_c": 20.0, "humidity_pct": 45},
                ]
            )
            self.assertEqual(up_env, 1)
            latest_env = db.get_latest_env_reading()
            self.assertIsNotNone(latest_env)
            assert latest_env is not None
            self.assertEqual(latest_env["minute_ts"], 1767000060)

            # Out-of-range temperature in CSV must be filtered out
            bad_csv = (
                'Time(dd/mm/yyyy),"Carbon dioxide(ppm)","Temperature(°C)","Relative humidity(%)"\n'
                '28/12/2026 23:30:00,"720","999.0","44"\n'
            )
            self.assertEqual(parse_aranet4_csv(bad_csv), [])

            # Corrupt config.json must sanitize numeric/port/schedule fields safely
            from somnus_fuse.config import load_config

            bad_cfg_path = Path(tmp) / "bad_config.json"
            bad_cfg_path.write_text(
                json.dumps({"port": "badport", "target_sleep_hours": "nan", "target_bedtime": "xx:yy"}),
                encoding="utf-8",
            )
            sanitized = load_config(bad_cfg_path)
            self.assertEqual(sanitized["port"], 8940)
            self.assertEqual(sanitized["target_sleep_hours"], 8.0)
            self.assertEqual(sanitized["target_bedtime"], "00:30")

            cfg = dict(DEFAULT_CONFIG)
            cfg["api_token"] = "tok_val_test"
            cfg["pairing_key"] = "PAIR1234"
            cfg["desktop_notifications"] = False
            daemon = SomnusDaemon(db, cfg)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(daemon))
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                # Non-integer ?days=abc & ?hours=xyz must fall back safely (HTTP 200, not 500)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/report?days=abc", timeout=3) as r:
                    self.assertEqual(r.status, 200)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/aranet/history?hours=xyz", timeout=3) as r:
                    self.assertEqual(r.status, 200)

                # Non-finite target_sleep_hours -> HTTP 400
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/settings",
                    data=json.dumps({"target_sleep_hours": "nan"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=3)
                self.assertEqual(ctx.exception.code, 400)
                ctx.exception.close()

                # Invalid quality_rating -> HTTP 400
                req_note = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/notes",
                    data=json.dumps({"night_date": "2026-12-28", "quality_rating": "bad"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx2:
                    urllib.request.urlopen(req_note, timeout=3)
                self.assertEqual(ctx2.exception.code, 400)
                ctx2.exception.close()

                # Invalid calendar date "not-a-date" (len==10) -> HTTP 400
                req_bad_date = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/notes",
                    data=json.dumps({"night_date": "not-a-date"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx3:
                    urllib.request.urlopen(req_bad_date, timeout=3)
                self.assertEqual(ctx3.exception.code, 400)
                ctx3.exception.close()

                # Invalid HH:MM bedtime -> HTTP 400
                req_bad_bed = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/settings",
                    data=json.dumps({"target_bedtime": "xx:yy"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx4:
                    urllib.request.urlopen(req_bad_bed, timeout=3)
                self.assertEqual(ctx4.exception.code, 400)
                ctx4.exception.close()

                # Non-dict JSON list on /api/v1/aranet/import -> HTTP 400 (no crash)
                req_imp_list = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/aranet/import",
                    data=b"[1, 2, 3]",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx5:
                    urllib.request.urlopen(req_imp_list, timeout=3)
                self.assertEqual(ctx5.exception.code, 400)
                ctx5.exception.close()

                # Corrupt JSON on /api/v1/phone/epochs -> HTTP 400 (never 200 ok)
                req_corrupt = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/phone/epochs",
                    data=b"{corrupt!",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx6:
                    urllib.request.urlopen(req_corrupt, timeout=3)
                self.assertEqual(ctx6.exception.code, 400)
                ctx6.exception.close()
            finally:
                daemon.stop()
                httpd.shutdown()
                httpd.server_close()

    def test_cli_status_json_and_validation_isolated_in_tmp(self) -> None:
        import contextlib
        import io
        import os
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "cfg"
            data_dir = Path(tmp) / "data"
            env_patch = {"SOMNUS_CONFIG_DIR": str(cfg_dir), "SOMNUS_DATA_DIR": str(data_dir)}
            with patch.dict(os.environ, env_patch, clear=False), patch(
                "somnus_fuse.cli.probe_pc_live_state",
                return_value={"ts": 1767000000, "display_asleep": False, "idle_ms": 1000, "media_apps": [], "source": "mock"},
            ):
                # Populate 2 nights inside isolated data_dir/somnus.db
                db = SomnusDB(data_dir / "somnus.db")
                base = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=3)
                for d in range(3):
                    db.insert_event(ts=int((base + timedelta(days=d, hours=20)).timestamp()), source="pc", kind="pc_wake", detail="keyboard")
                    db.insert_event(ts=int((base + timedelta(days=d, hours=23)).timestamp()), source="pc", kind="pc_sleep", detail="manual_sleep")
                    db.insert_event(ts=int((base + timedelta(days=d + 1, hours=7)).timestamp()), source="pc", kind="pc_wake", detail="keyboard")

                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli_main(["status", "--json", "--days", "7"])
                self.assertEqual(rc, 0)
                st = json.loads(buf.getvalue())
                self.assertEqual(st["version"], __version__)
                self.assertIsNotNone(st["sleep_analytics"])
                self.assertGreaterEqual(st["sleep_analytics"]["completed_nights"], 2)
                self.assertIsNotNone(st["sleep_analytics"]["sleep_regularity_index"])

                # Invalid --days must return exit code 2 cleanly
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc_bad = cli_main(["report", "--days", "0", "--no-backfill"])
                self.assertEqual(rc_bad, 2)

                # Export remote TOTP-gated portal HTML
                portal_out = Path(tmp) / "portal" / "index.html"
                rc_exp = cli_main(["export-portal-html", "--out", str(portal_out), "--api-base", "/sleep"])
                self.assertEqual(rc_exp, 0)
                portal_html = portal_out.read_text(encoding="utf-8")
                self.assertIn("256-BIT TOTP PROTOCOL", portal_html)
                self.assertIn("const REMOTE_TOTP_GATE = true;", portal_html)

                # Export open public remote portal HTML (--public)
                pub_out = Path(tmp) / "portal_public" / "index.html"
                rc_pub = cli_main(["export-portal-html", "--public", "--out", str(pub_out), "--api-base", "/sleep"])
                self.assertEqual(rc_pub, 0)
                pub_html = pub_out.read_text(encoding="utf-8")
                self.assertNotIn("256-BIT TOTP PROTOCOL", pub_html)
                self.assertIn("const REMOTE_PORTAL = true;", pub_html)
                self.assertIn("const REMOTE_TOTP_GATE = false;", pub_html)
                self.assertIn("CLINICAL BATHYMETRIC POLYSOMNOGRAM", pub_html)
                self.assertIn("psgDockedHud", pub_html)
                self.assertNotIn("psgTooltip", pub_html)
                self.assertIn("MICROCLIMATE &amp; ACTIGRAPHY", pub_html)
                self.assertIn("aranetDeviceSelect", pub_html)
                self.assertIn("psgChipGroup", pub_html)
                self.assertIn("togglePsgLayer", pub_html)
                self.assertNotIn("Comfort Horizon", pub_html)
                self.assertNotIn("Chrono-Dial", pub_html)
                self.assertNotIn("studioTabs", pub_html)

    def test_remote_proxy_totp_auth_blocks_unauthenticated_tunnel_traffic(self) -> None:
        import time as _time
        from somnus_fuse.server import compute_totp_code, verify_totp_code, verify_web_session_token

        # Use standard RFC-6238 test secret ("12345678901234567890" -> hex)
        rfc_secret = b"12345678901234567890"
        rfc_hex = rfc_secret.hex()
        now_ts = int(_time.time())
        valid_code = compute_totp_code(rfc_secret, now_ts // 30)
        self.assertTrue(verify_totp_code(rfc_hex, valid_code, now_ts=now_ts))
        self.assertFalse(verify_totp_code(rfc_hex, "000000" if valid_code != "000000" else "999999", now_ts=now_ts))

        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "proxy.db")
            cfg = dict(DEFAULT_CONFIG)
            cfg["api_token"] = "api_tok_remote_test_999"
            cfg["totp_secret_hex"] = rfc_hex
            cfg["aranet4_ble_enabled"] = False
            daemon = SomnusDaemon(db, cfg)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(daemon))
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                # 1. Direct local loopback (no CF-Connecting-IP) remains seamless
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/status", timeout=3) as r:
                    self.assertEqual(r.status, 200)

                # 2. Proxied remote request (CF-Connecting-IP present) MUST reject unauthenticated access (401)
                proxied_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/status",
                    headers={"CF-Connecting-IP": "203.0.113.42"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(proxied_req, timeout=3)
                self.assertEqual(ctx.exception.code, 401)
                ctx.exception.close()

                # 3. Proxied /api/v1/auto-pair MUST also reject unauthenticated remote callers (401)
                proxied_pair = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/auto-pair",
                    headers={"CF-Connecting-IP": "203.0.113.42"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_p:
                    urllib.request.urlopen(proxied_pair, timeout=3)
                self.assertEqual(ctx_p.exception.code, 401)
                ctx_p.exception.close()

                # 4. Exchange 6-digit TOTP code via /api/v1/web-auth -> receive 30-day session token
                code_now = compute_totp_code(rfc_secret, int(_time.time()) // 30)
                auth_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/web-auth",
                    data=json.dumps({"code": code_now}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "CF-Connecting-IP": "203.0.113.42"},
                    method="POST",
                )
                with urllib.request.urlopen(auth_req, timeout=3) as r:
                    auth_body = json.loads(r.read().decode())
                    self.assertTrue(auth_body["ok"])
                    sess_tok = auth_body["session_token"]
                    self.assertTrue(verify_web_session_token(cfg["api_token"], sess_tok))

                # 5. Proxied request WITH Bearer session_token succeeds (200) and redacts lan_base_url
                authed_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/status",
                    headers={"CF-Connecting-IP": "203.0.113.42", "Authorization": f"Bearer {sess_tok}"},
                )
                with urllib.request.urlopen(authed_req, timeout=3) as r:
                    st_data = json.loads(r.read().decode())
                    self.assertTrue(st_data["ok"])
                    self.assertEqual(st_data["lan_base_url"], "")

                # 6. Public read mode (`public_read_portal=True`) allows unauthenticated GET reads
                #    while STILL blocking unauthenticated POST writes and `/api/v1/auto-pair`!
                cfg["public_read_portal"] = True
                db.insert_event(
                    ts=now_ts,
                    source="phone",
                    kind="phone_ping",
                    detail="hb",
                    payload={"client_ip": "192.168.1.99", "battery": 88},
                )
                pub_status_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/status",
                    headers={"CF-Connecting-IP": "203.0.113.77"},
                )
                with urllib.request.urlopen(pub_status_req, timeout=3) as r:
                    pub_st = json.loads(r.read().decode())
                    self.assertTrue(pub_st["ok"])
                    self.assertEqual(pub_st["lan_base_url"], "")
                    self.assertEqual(pub_st["setup_url"], "")
                    self.assertNotIn("192.168.1.99", json.dumps(pub_st))

                # Unauthenticated remote POST write (/api/v1/notes) must STILL return 401
                pub_write_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/v1/notes",
                    data=json.dumps({"night_date": "2026-12-30", "notes": "bot spam"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "CF-Connecting-IP": "203.0.113.77"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_w:
                    urllib.request.urlopen(pub_write_req, timeout=3)
                self.assertEqual(ctx_w.exception.code, 401)
                ctx_w.exception.close()

                # Unauthenticated remote /api/v1/auto-pair must STILL return 401
                with self.assertRaises(urllib.error.HTTPError) as ctx_p2:
                    urllib.request.urlopen(proxied_pair, timeout=3)
                self.assertEqual(ctx_p2.exception.code, 401)
                ctx_p2.exception.close()
            finally:
                daemon.stop()
                httpd.shutdown()
                httpd.server_close()

    def test_dashboard_zero_shift_two_lane_polysomnogram_and_gjs_syntax(self) -> None:
        import re
        import shutil
        import subprocess
        from somnus_fuse.web_ui import render_dashboard_html

        gjs_bin = shutil.which("gjs") or ("/usr/bin/gjs" if Path("/usr/bin/gjs").exists() else None)
        variants = [
            ("local", render_dashboard_html(phone_paired=True)),
            ("remote_public", render_dashboard_html(remote_public_portal=True, api_base="/sleep")),
            ("remote_totp", render_dashboard_html(remote_totp_gate=True, api_base="/sleep")),
        ]
        for label, html_doc in variants:
            # Verify floating occluding popover is completely removed and replaced by docked HUD + 2-lane PSG
            self.assertNotIn("psgTooltip", html_doc, label)
            self.assertIn("psgDockedHud", html_doc, label)
            self.assertIn("psg-docked-hud", html_doc, label)
            self.assertIn("flex-wrap: nowrap", html_doc, label)
            self.assertIn("font-variant-numeric: tabular-nums", html_doc, label)
            self.assertIn("MICROCLIMATE &amp; ACTIGRAPHY", html_doc, label)
            self.assertIn("aranetDeviceSelect", html_doc, label)
            self.assertIn("smoothSeries3", html_doc, label)
            self.assertIn("in_window_stage_minutes", html_doc, label)
            # Stage sparkbar hover must fill ONLY the bathymetric value silhouette [lane1Top..ySleep], never full lane1H
            self.assertIn("const valH = Math.max(2, ySleep - lane1Top);", html_doc, label)
            self.assertIn('class="psg-stage-cap"', html_doc, label)
            self.assertNotIn('class="psg-stage-col" data-bucket="${sm.bucket}" x="${x0.toFixed(1)}" y="${lane1Top}" width="${Math.max(1, step).toFixed(1)}" height="${lane1H}"', html_doc, label)
            self.assertGreater(
                html_doc.index('id="layerStageCols"'),
                html_doc.index('data-tkey="sleep"'),
                f"layerStageCols must layer above base sleep trace in {label}",
            )

            scripts = re.findall(r"<script[^>]*>(.*?)</script>", html_doc, flags=re.S)
            self.assertEqual(len(scripts), 1, label)
            if gjs_bin:
                with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8") as js_file:
                    js_file.write(f"new Function({scripts[0]!r});\n")
                    js_file.flush()
                    proc = subprocess.run([gjs_bin, js_file.name], capture_output=True, text=True, check=False)
                    self.assertEqual(proc.returncode, 0, f"GJS syntax error in {label}: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()
