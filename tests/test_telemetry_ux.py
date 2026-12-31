"""Unit tests for multi-Aranet4 room sensor isolation, sleep-window stage accounting, and cough stage priority."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from somnus_fuse.analyzer import (
    PC_INPUT,
    PC_MEDIA,
    PHONE_ACTIVE,
    _classify_night_granular,
    analyze_sleep_history,
)
from somnus_fuse.aranet4 import Aranet4Monitor
from somnus_fuse.config import DEFAULT_CONFIG, load_config
from somnus_fuse.db import SomnusDB
from somnus_fuse.server import SomnusDaemon, make_handler


class TestTelemetryUXAccuracy(unittest.TestCase):
    def test_multi_aranet4_isolation_eliminates_sawtooth_and_preserves_both_sensors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SomnusDB(Path(tmp) / "multi_aranet.db")
            local_tz = datetime.now().astimezone().tzinfo or timezone.utc
            t_eve = int(datetime(2026, 12, 29, 20, 0, tzinfo=local_tz).timestamp())
            t_bed = int(datetime(2026, 12, 29, 23, 0, tzinfo=local_tz).timestamp())
            t_wake = int(datetime(2026, 12, 30, 7, 0, tzinfo=local_tz).timestamp())
            t_now = int(datetime(2026, 12, 30, 10, 0, tzinfo=local_tz).timestamp())

            db.insert_event(ts=t_eve, source="pc", kind="pc_wake", detail="keyboard")
            db.insert_event(ts=t_bed, source="pc", kind="pc_sleep", detail="manual_sleep")
            db.insert_event(ts=t_wake, source="pc", kind="pc_wake", detail="keyboard")

            # Insert simultaneous AND alternating 1-minute readings from a warm bedroom sensor (~68°F, 42% RH)
            # and a cold secondary room sensor (~55°F, 63% RH).
            rows = []
            for m in range(-30, 510):
                mts = ((t_bed // 60) + m) * 60
                if m % 2 == 0 or m % 3 == 0:
                    rows.append(
                        {
                            "minute_ts": mts,
                            "ts": mts,
                            "device_name": "Aranet4 Bedroom",
                            "co2_ppm": 715,
                            "temp_f": 68.0,
                            "humidity_pct": 42,
                            "pressure_hpa": 1012.5,
                        }
                    )
                if m % 2 == 1 or m % 3 == 0:
                    rows.append(
                        {
                            "minute_ts": mts,
                            "ts": mts + 5,
                            "device_name": "Aranet4 Secondary",
                            "co2_ppm": 520,
                            "temp_f": 55.0,
                            "humidity_pct": 63,
                            "pressure_hpa": 1012.5,
                        }
                    )
            db.upsert_env_readings(rows)

            # Both sensors must coexist in env_readings without overwriting same-minute samples
            devices = db.list_env_devices()
            self.assertEqual(len(devices), 2)
            by_name = {d["device_name"]: d for d in devices}
            self.assertIn("Aranet4 Bedroom", by_name)
            self.assertIn("Aranet4 Secondary", by_name)
            self.assertAlmostEqual(by_name["Aranet4 Bedroom"]["avg_temp_f"], 68.0, delta=0.2)
            self.assertAlmostEqual(by_name["Aranet4 Secondary"]["avg_temp_f"], 55.0, delta=0.2)

            # Unset config ("") must deterministically auto-select the 68°F bedroom sensor over the 55°F sensor
            cfg = dict(DEFAULT_CONFIG)
            self.assertEqual(cfg["aranet4_device"], "")
            self.assertEqual(db.resolve_primary_env_device(), "Aranet4 Bedroom")

            report = analyze_sleep_history(db, cfg, days=2, now_ts=t_now)
            self.assertEqual(report["environment"]["selected_device"], "Aranet4 Bedroom")
            night = [n for n in report["nights"] if n["night_date"] == "2026-12-29"][0]
            self.assertTrue(night["environment"]["has_env"])
            self.assertEqual(night["environment"]["device_name"], "Aranet4 Bedroom")
            self.assertAlmostEqual(night["environment"]["temp_mean_f"], 68.0, delta=0.2)

            # Verify zero sawtooth mixing across every 5-minute hypnogram bin
            bin_temps = [b["temp_f"] for b in night["granular"]["hypnogram_5m"] if b["temp_f"] is not None]
            self.assertGreater(len(bin_temps), 90)
            for tf in bin_temps:
                self.assertAlmostEqual(tf, 68.0, delta=0.2)

            # Explicit override to secondary sensor must isolate strictly to the 55°F sensor
            cfg_sec = dict(cfg, aranet4_device="Aranet4 Secondary")
            rep_sec = analyze_sleep_history(db, cfg_sec, days=2, now_ts=t_now)
            night_sec = [n for n in rep_sec["nights"] if n["night_date"] == "2026-12-29"][0]
            self.assertEqual(night_sec["environment"]["device_name"], "Aranet4 Secondary")
            for tf in [b["temp_f"] for b in night_sec["granular"]["hypnogram_5m"] if b["temp_f"] is not None]:
                self.assertAlmostEqual(tf, 55.0, delta=0.2)

    def test_legacy_single_pk_migration_and_monitor_device_pinning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy.db"
            conn = sqlite3.connect(str(db_path))
            conn.executescript(
                """
                CREATE TABLE env_readings (
                    minute_ts INTEGER PRIMARY KEY,
                    ts INTEGER NOT NULL,
                    device_name TEXT NOT NULL DEFAULT 'Aranet4',
                    co2_ppm INTEGER NOT NULL,
                    temp_c REAL NOT NULL,
                    temp_f REAL NOT NULL,
                    humidity_pct INTEGER NOT NULL,
                    pressure_hpa REAL NOT NULL DEFAULT 0.0,
                    battery_pct INTEGER NOT NULL DEFAULT -1,
                    source TEXT NOT NULL DEFAULT 'ble_adv'
                );
                INSERT INTO env_readings VALUES (1767000000, 1767000005, 'Aranet4 Bedroom', 710, 20.0, 68.0, 44, 1011.0, 95, 'ble_adv');
                """
            )
            conn.commit()
            conn.close()

            # Opening via SomnusDB must migrate PK to (minute_ts, device_name) while preserving existing data
            db = SomnusDB(db_path)
            fake_ble = [
                {
                    "minute_ts": 1767000060,
                    "ts": 1767000061,
                    "device_name": "Aranet4 Bedroom",
                    "co2_ppm": 720,
                    "temp_c": 20.0,
                    "temp_f": 68.0,
                    "humidity_pct": 44,
                    "pressure_hpa": 1011.0,
                    "battery_pct": 95,
                    "source": "ble_adv",
                },
                {
                    "minute_ts": 1767000060,
                    "ts": 1767000062,
                    "device_name": "Aranet4 ColdRoom",
                    "co2_ppm": 500,
                    "temp_c": 12.5,
                    "temp_f": 54.5,
                    "humidity_pct": 62,
                    "pressure_hpa": 1011.0,
                    "battery_pct": 88,
                    "source": "ble_adv",
                },
            ]
            mon = Aranet4Monitor(db)
            with patch("somnus_fuse.aranet4.scan_aranet4_ble_once", return_value=fake_ble):
                mon.step(force=True)

            self.assertEqual(db.env_count(), 3)
            self.assertEqual(db.env_count("Aranet4 Bedroom"), 2)
            self.assertEqual(db.env_count("Aranet4 ColdRoom"), 1)
            assert mon.last_reading is not None
            self.assertEqual(mon.last_reading["device_name"], "Aranet4 Bedroom")
            self.assertEqual(db.get_meta("aranet4_device_name"), "Aranet4 Bedroom")

    def test_device_selection_http_api_and_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.dict(
                os.environ,
                {"SOMNUS_CONFIG_DIR": tmp, "SOMNUS_ARANET4_DEVICE": "Aranet4 EnvOverride"},
                clear=False,
            ):
                loaded = load_config(cfg_path)
                self.assertEqual(loaded["aranet4_device"], "Aranet4 EnvOverride")

            db = SomnusDB(Path(tmp) / "api_aranet.db")
            now_m = (int(datetime.now().timestamp()) // 60) * 60
            db.upsert_env_readings(
                [
                    {
                        "minute_ts": now_m - 120,
                        "ts": now_m - 120,
                        "device_name": "Aranet4 Bedroom",
                        "co2_ppm": 700,
                        "temp_f": 67.8,
                        "humidity_pct": 43,
                    },
                    {
                        "minute_ts": now_m - 60,
                        "ts": now_m - 60,
                        "device_name": "Aranet4 Bedroom",
                        "co2_ppm": 710,
                        "temp_f": 68.1,
                        "humidity_pct": 43,
                    },
                    {
                        "minute_ts": now_m - 60,
                        "ts": now_m - 58,
                        "device_name": "Aranet4 ColdRoom",
                        "co2_ppm": 490,
                        "temp_f": 54.0,
                        "humidity_pct": 64,
                    },
                ]
            )
            cfg = dict(DEFAULT_CONFIG)
            cfg["aranet4_ble_enabled"] = False
            daemon = SomnusDaemon(db, cfg)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(daemon))
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                with patch.dict(os.environ, {"SOMNUS_CONFIG_DIR": tmp}, clear=False):
                    # 1. /api/v1/status exposes aranet4.devices and auto-selected bedroom sensor
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/status", timeout=3) as r:
                        st = json.loads(r.read().decode())
                    self.assertEqual(st["aranet4"]["selected_device"], "Aranet4 Bedroom")
                    self.assertEqual(len(st["aranet4"]["devices"]), 2)
                    self.assertAlmostEqual(st["aranet4"]["latest"]["temp_f"], 68.1, delta=0.2)

                    # 2. /api/v1/aranet/history?device=... filters series cleanly
                    q_url = f"http://127.0.0.1:{port}/api/v1/aranet/history?hours=24&device=Aranet4%20ColdRoom"
                    with urllib.request.urlopen(q_url, timeout=3) as r:
                        hist_cold = json.loads(r.read().decode())
                    self.assertEqual(hist_cold["selected_device"], "Aranet4 ColdRoom")
                    self.assertEqual(hist_cold["aranet4"]["selected_device"], "Aranet4 ColdRoom")
                    self.assertEqual(len(hist_cold["series"]), 1)
                    self.assertAlmostEqual(hist_cold["series"][0]["temp_f"], 54.0, delta=0.2)

                    # 3. POST /api/v1/settings switches active Aranet4 sensor persistently
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/v1/settings",
                        data=json.dumps({"aranet4_device": "Aranet4 ColdRoom"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=3) as r:
                        res_set = json.loads(r.read().decode())
                    self.assertTrue(res_set["ok"])
                    self.assertEqual(res_set["config"]["aranet4_device"], "Aranet4 ColdRoom")

                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/aranet/history?hours=24", timeout=3) as r:
                        hist_switched = json.loads(r.read().decode())
                    self.assertEqual(hist_switched["selected_device"], "Aranet4 ColdRoom")
                    self.assertAlmostEqual(hist_switched["latest"]["temp_f"], 54.0, delta=0.2)

                    # 4. Non-string aranet4_device returns HTTP 400
                    bad_req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/v1/settings",
                        data=json.dumps({"aranet4_device": 12345}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(bad_req, timeout=3)
                    self.assertEqual(ctx.exception.code, 400)
                    ctx.exception.close()
            finally:
                daemon.stop()
                httpd.shutdown()
                httpd.server_close()

    def test_in_window_stage_accounting_and_cough_vs_device_priority(self) -> None:
        # Simulate a circadian window starting at 16:00 with sleep onset 22:29 (slot 389) and wake 06:04 (slot 844)
        local_tz = datetime.now().astimezone().tzinfo or timezone.utc
        w_start = int(datetime(2026, 12, 30, 16, 0, tzinfo=local_tz).timestamp())
        n_slots = 1440
        s_slot = 6 * 60 + 29  # 22:29 (not divisible by 5!)
        e_slot = 14 * 60 + 4  # 06:04 (not divisible by 5!)
        win_len = e_slot - s_slot  # 455 minutes

        slots = [0] * n_slots
        # Pre-bed PC activity (16:00..22:29) and post-wake PC/phone activity (06:04..10:00)
        for m in range(0, s_slot):
            slots[m] = PC_INPUT
        for m in range(e_slot, e_slot + 240):
            slots[m] = PC_INPUT | PHONE_ACTIVE

        # Inside sleep window:
        # 1) Stale desktop PC_MEDIA / PC_INPUT latched across [s_slot + 30 .. s_slot + 90) while user sleeps still in bed
        for m in range(s_slot + 30, s_slot + 90):
            slots[m] = PC_MEDIA | PC_INPUT
        # 2) Coughing fit at 01:20..01:25 (slots 560..565) where phone screen turns on (PHONE_ACTIVE) at 01:21..01:25
        cough_bin_start = 9 * 60 + 20  # 01:20
        for m in range(cough_bin_start + 1, cough_bin_start + 5):
            slots[m] = PHONE_ACTIVE
        # 3) Genuine non-coughing phone awake usage at 01:25..01:40 (15 minutes)
        for m in range(cough_bin_start + 5, cough_bin_start + 20):
            slots[m] = PHONE_ACTIVE

        epoch_map: dict[int, dict[str, object]] = {}
        for m in range(s_slot, e_slot):
            mts = w_start + m * 60
            if m == cough_bin_start + 1:
                epoch_map[mts] = {
                    "minute_ts": mts,
                    "cough_count": 1,
                    "motion_mg": 4.1,
                    "motion_peaks": 0,
                    "disturbed_sec": 4,
                    "ambient_lux": 0.0,
                    "screen_on": 1,
                }
            elif m == cough_bin_start + 2:
                epoch_map[mts] = {
                    "minute_ts": mts,
                    "cough_count": 13,
                    "motion_mg": 85.4,
                    "motion_peaks": 10,
                    "disturbed_sec": 17,
                    "ambient_lux": 0.0,
                    "screen_on": 1,
                }
            elif cough_bin_start + 5 <= m < cough_bin_start + 20:
                # Night-Only sensor paused or screen_on=1 during awake phone usage (zero coughs)
                epoch_map[mts] = {
                    "minute_ts": mts,
                    "cough_count": 0,
                    "motion_mg": 18.0,
                    "motion_peaks": 2,
                    "disturbed_sec": 0,
                    "ambient_lux": 5.0,
                    "screen_on": 1,
                }
            elif m == s_slot + 45:
                # Single cough during stale PC_MEDIA latch (no PHONE_ACTIVE)
                epoch_map[mts] = {
                    "minute_ts": mts,
                    "cough_count": 1,
                    "motion_mg": 8.0,
                    "motion_peaks": 0,
                    "disturbed_sec": 2,
                    "ambient_lux": 0.1,
                    "screen_on": 0,
                }
            else:
                epoch_map[mts] = {
                    "minute_ts": mts,
                    "cough_count": 0,
                    "motion_mg": 1.2,
                    "motion_peaks": 0,
                    "disturbed_sec": 0,
                    "ambient_lux": 0.1,
                    "screen_on": 0,
                }

        gran = _classify_night_granular(
            w_start=w_start,
            n_slots=n_slots,
            s_slot=s_slot,
            e_slot=e_slot,
            slots=slots,
            epoch_map=epoch_map,
            note_entry={},
        )

        # 1. stage_minutes & in_window_stage_minutes must strictly count [s_slot, e_slot) (455m), never pre/post padding
        sm = gran["stage_minutes"]
        self.assertEqual(sm, gran["in_window_stage_minutes"])
        self.assertEqual(sum(sm.values()), win_len)

        # Stale PC_MEDIA / PC_INPUT during bedside stillness must NOT inflate awake_device!
        # Only 01:23, 01:24 (2m) + 01:25..01:40 (15m) = 17m of PHONE_ACTIVE without coughs should be awake_device.
        self.assertEqual(sm["awake_device"], 17)
        self.assertEqual(sm["awake_cough"], 3)
        self.assertGreater(sm["deep_stillness"], 400)

        # 2. Every bin in hypnogram_5m must have accurate strict in_window bool
        bins = gran["hypnogram_5m"]
        by_hhmm = {b["hhmm"]: b for b in bins}
        # Straddling pre-bed bin 22:25->22:30 (onset 22:29) and post-wake bin 06:00->06:05 (wake 06:04) must be False
        self.assertFalse(by_hhmm["21:55"]["in_window"])
        self.assertFalse(by_hhmm["22:25"]["in_window"])
        self.assertTrue(by_hhmm["22:30"]["in_window"])
        self.assertTrue(by_hhmm["05:55"]["in_window"])
        self.assertFalse(by_hhmm["06:00"]["in_window"])
        self.assertFalse(by_hhmm["06:30"]["in_window"])

        # 3. 01:20->01:25 (14 coughs while PHONE_ACTIVE) and stale-PC cough bin must be awake_cough, NEVER awake_device!
        self.assertEqual(by_hhmm["01:20"]["coughs"], 14)
        self.assertEqual(by_hhmm["01:20"]["stage"], "awake_cough")
        for b in bins:
            if b["coughs"] > 0:
                self.assertEqual(b["stage"], "awake_cough", f"Bin {b['hhmm']} with {b['coughs']} coughs was {b['stage']}")

        # 4. Stale PC_MEDIA stillness bins without coughs must classify as deep_stillness, not awake_device
        self.assertEqual(by_hhmm["23:05"]["stage"], "deep_stillness")
        self.assertEqual(by_hhmm["01:30"]["stage"], "awake_device")


if __name__ == "__main__":
    unittest.main()
