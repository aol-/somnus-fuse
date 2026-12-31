"""Passive zero-pairing Aranet4 BLE advertisement collector & CSV history importer."""

from __future__ import annotations

import csv
from datetime import datetime
import io
import math
import re
import struct
import time
from typing import Any

from .db import SomnusDB

ARANET_MANUFACTURER_ID = 0x0702


def compute_microclimate_score(co2_ppm: int, temp_f: float, humidity_pct: int) -> dict[str, int]:
    """Score bedroom sleep microclimate (0..100): CO2 ventilation (40) + thermal (30) + airway RH (30)."""
    # 1. CO2 ventilation (40 pts)
    if co2_ppm <= 750:
        co2_pts = 40.0
    elif co2_ppm <= 1000:
        co2_pts = 40.0 - ((co2_ppm - 750.0) / 250.0) * 10.0
    elif co2_ppm <= 1400:
        co2_pts = 30.0 - ((co2_ppm - 1000.0) / 400.0) * 16.0
    else:
        co2_pts = max(0.0, 14.0 - ((co2_ppm - 1400.0) / 800.0) * 14.0)

    # 2. Thermal sleep zone: 63.0..68.5°F (17.2..20.3°C) optimal (30 pts)
    if 63.0 <= temp_f <= 68.5:
        temp_pts = 30.0
    elif temp_f > 68.5:
        temp_pts = max(0.0, 30.0 - (temp_f - 68.5) * 4.0)
    else:
        temp_pts = max(0.0, 30.0 - (63.0 - temp_f) * 3.0)

    # 3. Respiratory & mucosal humidity: 40..55% RH optimal (30 pts)
    if 40 <= humidity_pct <= 55:
        hum_pts = 30.0
    elif humidity_pct < 40:
        hum_pts = max(0.0, 30.0 - (40 - humidity_pct) * 1.5)
    else:
        hum_pts = max(0.0, 30.0 - (humidity_pct - 55) * 1.2)

    c_i = round(co2_pts)
    t_i = round(temp_pts)
    h_i = round(hum_pts)
    return {
        "total": max(0, min(100, c_i + t_i + h_i)),
        "co2_pts": c_i,
        "temp_pts": t_i,
        "humidity_pts": h_i,
    }


def decode_aranet4_manufacturer_data(
    raw: bytes,
    *,
    now_ts: int | None = None,
    device_name: str = "Aranet4",
) -> dict[str, Any] | None:
    """Decode SAF Tehnika (0x0702) 22-byte Aranet4 Smart Home BLE advertisement payload."""
    if not raw or len(raw) < 21:
        return None
    flags = raw[0]
    # Bit 5 (0x20) indicates Smart Home integrations broadcast active on Aranet4
    if (flags & 0x20) == 0:
        return None

    co2_ppm, temp_raw, press_raw, humidity_pct, battery_pct, status_color, interval_sec, age_sec = (
        struct.unpack_from("<HHHBBBHH", raw, 8)
    )
    if co2_ppm <= 0 or co2_ppm > 10000 or humidity_pct > 100:
        return None

    temp_c = round(temp_raw / 20.0, 2)
    if temp_c < -40.0 or temp_c > 85.0:
        return None
    temp_f = round(temp_c * 9.0 / 5.0 + 32.0, 2)
    pressure_hpa = round(press_raw / 10.0, 1)

    now_epoch = int(now_ts if now_ts is not None else time.time())
    sample_ts = max(0, now_epoch - min(3600, max(0, int(age_sec))))
    minute_ts = (sample_ts // 60) * 60

    status_map = {1: "green", 2: "amber", 3: "red"}
    return {
        "minute_ts": minute_ts,
        "ts": sample_ts,
        "device_name": device_name[:48] or "Aranet4",
        "co2_ppm": int(co2_ppm),
        "temp_c": temp_c,
        "temp_f": temp_f,
        "humidity_pct": int(humidity_pct),
        "pressure_hpa": pressure_hpa,
        "battery_pct": int(battery_pct),
        "status_color": status_map.get(int(status_color), "unknown"),
        "interval_sec": int(interval_sec),
        "age_sec": int(age_sec),
        "source": "ble_adv",
    }


def scan_aranet4_ble_once(scan_seconds: float = 3.2) -> list[dict[str, Any]]:
    """Perform a brief LE-only passive BlueZ D-Bus scan for Aranet4 0x0702 broadcasts.

    Strictly uses Transport='le' so classic BR/EDR Bluetooth audio (e.g. A2DP headphones) is untouched.
    """
    try:
        import dbus  # type: ignore
    except ImportError:
        return []

    try:
        bus = dbus.SystemBus()
        om = dbus.Interface(bus.get_object("org.bluez", "/"), "org.freedesktop.DBus.ObjectManager")
    except Exception:
        return []

    # Discover BlueZ adapter path (typically /org/bluez/hci0) and snapshot pre-scan cached payloads
    try:
        initial_objs = om.GetManagedObjects()
    except Exception:
        return []

    pre_scan_raw: dict[str, bytes] = {}
    adapter_path: str | None = None
    for path, ifaces in initial_objs.items():
        if adapter_path is None and "org.bluez.Adapter1" in ifaces:
            adapter_path = str(path)
        dev = ifaces.get("org.bluez.Device1")
        if dev:
            mdata = dev.get("ManufacturerData")
            if mdata and ARANET_MANUFACTURER_ID in mdata:
                pre_scan_raw[str(path)] = bytes(int(b) for b in mdata[ARANET_MANUFACTURER_ID])

    if not adapter_path:
        return []

    def _extract_live_from_managed(objs: Any, now_epoch: int, *, require_changed: bool) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for path, ifaces in objs.items():
            dev = ifaces.get("org.bluez.Device1")
            if not dev:
                continue
            # BlueZ clears RSSI to None when discovery stops or device is out of range;
            # require live RSSI so stale cached ManufacturerData is never re-logged.
            if dev.get("RSSI") is None:
                continue
            mdata = dev.get("ManufacturerData")
            if not mdata or ARANET_MANUFACTURER_ID not in mdata:
                continue
            raw_bytes = bytes(int(b) for b in mdata[ARANET_MANUFACTURER_ID])
            if require_changed and pre_scan_raw.get(str(path)) == raw_bytes:
                continue
            name = str(dev.get("Name") or dev.get("Alias") or "Aranet4")
            decoded = decode_aranet4_manufacturer_data(raw_bytes, now_ts=now_epoch, device_name=name)
            if decoded is not None:
                found.append(decoded)
        return found

    adapter = dbus.Interface(bus.get_object("org.bluez", adapter_path), "org.bluez.Adapter1")
    adapter_props = dbus.Interface(bus.get_object("org.bluez", adapter_path), "org.freedesktop.DBus.Properties")

    started_by_us = False
    try:
        already_discovering = bool(adapter_props.Get("org.bluez.Adapter1", "Discovering"))
        if not already_discovering:
            try:
                adapter.SetDiscoveryFilter(
                    {
                        "Transport": dbus.String("le"),
                        "DuplicateData": dbus.Boolean(True),
                    }
                )
            except Exception:
                adapter.SetDiscoveryFilter({"Transport": dbus.String("le")})
            adapter.StartDiscovery()
            started_by_us = True

        deadline = time.monotonic() + max(1.2, float(scan_seconds))
        results: list[dict[str, Any]] = []
        while time.monotonic() < deadline:
            time.sleep(0.3)
            now_epoch = int(time.time())
            objs = om.GetManagedObjects()
            results = _extract_live_from_managed(objs, now_epoch, require_changed=True)
            if results:
                return results
        # Final fallback at deadline: accept if live RSSI is present even if payload bytes matched
        objs = om.GetManagedObjects()
        return _extract_live_from_managed(objs, int(time.time()), require_changed=False)
    except Exception:
        return []
    finally:
        if started_by_us:
            try:
                adapter.StopDiscovery()
            except Exception:
                pass


class Aranet4Monitor:
    """Periodic passive BLE poller saving Aranet4 1-minute environmental telemetry into SQLite."""

    def __init__(
        self,
        db: SomnusDB,
        min_poll_interval_sec: int = 55,
        preferred_device: str | None = None,
    ) -> None:
        self.db = db
        self.min_poll_interval_sec = max(20, int(min_poll_interval_sec))
        self.preferred_device = (preferred_device or "").strip()
        self.last_scan_ts = 0
        sel = self.selected_device()
        self.last_reading: dict[str, Any] | None = db.get_latest_env_reading(device_name=sel)

    def selected_device(self, override: str | None = None) -> str | None:
        pref = (override if override is not None else self.preferred_device) or ""
        return self.db.resolve_primary_env_device(pref.strip() or None)

    def step(self, force: bool = False) -> list[dict[str, Any]]:
        now = int(time.time())
        if not force and (now - self.last_scan_ts) < self.min_poll_interval_sec:
            return []
        self.last_scan_ts = now
        readings = scan_aranet4_ble_once(scan_seconds=3.2)
        if readings:
            self.db.upsert_env_readings(readings)
            sel = self.selected_device()
            matched = [r for r in readings if sel and r.get("device_name") == sel]
            chosen = matched[-1] if matched else (self.db.get_latest_env_reading(device_name=sel) or readings[-1])
            self.last_reading = chosen
            self.db.set_meta("aranet4_last_seen_at", str(now))
            self.db.set_meta("aranet4_device_name", str(chosen.get("device_name", "Aranet4")))
        return readings


_TIMESTAMP_FORMATS_DMY = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %I:%M:%S %p",
    "%d/%m/%Y %I:%M %p",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %I:%M %p",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)

_TIMESTAMP_FORMATS_MDY = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %I:%M %p",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %I:%M:%S %p",
    "%d/%m/%Y %I:%M %p",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)


def _parse_flexible_ts(raw: str, *, prefer_mdy: bool = False) -> int | None:
    s = raw.strip().strip('"')
    if not s:
        return None
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except ValueError:
        pass
    fmts = _TIMESTAMP_FORMATS_MDY if prefer_mdy else _TIMESTAMP_FORMATS_DMY
    for fmt in fmts:
        try:
            dt = datetime.strptime(s, fmt).astimezone()
            return int(dt.timestamp())
        except ValueError:
            continue
    return None


def parse_aranet4_csv(csv_text: str, device_name: str = "Aranet4") -> list[dict[str, Any]]:
    """Parse exported Aranet4 Android/iOS app CSV files (supports °C or °F, comma or semicolon)."""
    text = csv_text.lstrip("\ufeff").strip()
    if not text:
        return []
    first_line = text.splitlines()[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return []

    ts_col: str | None = None
    co2_col: str | None = None
    temp_col: str | None = None
    temp_is_fahrenheit = False
    hum_col: str | None = None
    press_col: str | None = None

    for col in reader.fieldnames:
        low = col.lower().strip()
        if ts_col is None and ("time" in low or "date" in low):
            ts_col = col
        elif co2_col is None and ("carbon" in low or "co2" in low or "ppm" in low):
            co2_col = col
        elif temp_col is None and "temp" in low:
            temp_col = col
            if "°f" in low or "(f)" in low or "fahrenheit" in low:
                temp_is_fahrenheit = True
        elif hum_col is None and ("humid" in low or "rh" in low):
            hum_col = col
        elif press_col is None and "press" in low:
            press_col = col

    if not (ts_col and co2_col and temp_col and hum_col):
        return []

    prefer_mdy = "mm/dd/" in ts_col.lower()
    rows: list[dict[str, Any]] = []
    for rec in reader:
        ts_val = _parse_flexible_ts(str(rec.get(ts_col) or ""), prefer_mdy=prefer_mdy)
        if ts_val is None:
            continue
        try:
            co2_s = re.sub(r"[^0-9.]", "", str(rec.get(co2_col) or ""))
            t_s = re.sub(r"[^0-9.-]", "", str(rec.get(temp_col) or ""))
            h_s = re.sub(r"[^0-9.]", "", str(rec.get(hum_col) or ""))
            if not (co2_s and t_s and h_s):
                continue
            co2_f = float(co2_s)
            t_v = float(t_s)
            h_f = float(h_s)
            if not (math.isfinite(co2_f) and math.isfinite(t_v) and math.isfinite(h_f)):
                continue
            co2_v = int(round(co2_f))
            h_v = int(round(h_f))
            if co2_v <= 0 or co2_v > 15000 or h_v < 0 or h_v > 100:
                continue
            p_v = 0.0
            if press_col and rec.get(press_col):
                p_s = re.sub(r"[^0-9.]", "", str(rec.get(press_col) or ""))
                if p_s:
                    p_v = float(p_s)
                    if not math.isfinite(p_v) or p_v < 0:
                        p_v = 0.0
                    # Convert atm / psi / inHg if needed, keep hPa (~850..1100) as-is
                    elif 10.0 <= p_v <= 20.0:  # psi -> hPa
                        p_v = round(p_v * 68.9476, 1)
                    elif 25.0 <= p_v <= 35.0:  # inHg -> hPa
                        p_v = round(p_v * 33.8639, 1)
        except ValueError:
            continue

        if temp_is_fahrenheit:
            temp_f = round(t_v, 2)
            temp_c = round((t_v - 32.0) * 5.0 / 9.0, 2)
        else:
            temp_c = round(t_v, 2)
            temp_f = round(t_v * 9.0 / 5.0 + 32.0, 2)
        if temp_c < -50.0 or temp_c > 90.0:
            continue

        rows.append(
            {
                "minute_ts": (ts_val // 60) * 60,
                "ts": ts_val,
                "device_name": device_name,
                "co2_ppm": co2_v,
                "temp_c": temp_c,
                "temp_f": temp_f,
                "humidity_pct": h_v,
                "pressure_hpa": p_v,
                "battery_pct": -1,
                "source": "csv_import",
            }
        )
    return rows
