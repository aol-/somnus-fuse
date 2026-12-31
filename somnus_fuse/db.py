"""Thread-safe SQLite WAL telemetry & metadata store for Somnus Fuse."""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ensure_private_dir, get_data_dir

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    iso_ts TEXT NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    fingerprint TEXT UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_source_ts ON events(source, ts);

CREATE TABLE IF NOT EXISTS night_notes (
    night_date TEXT PRIMARY KEY,
    quality_rating INTEGER,
    manual_sleep_minutes INTEGER,
    tags_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS minute_epochs (
    minute_ts INTEGER PRIMARY KEY,
    source TEXT NOT NULL DEFAULT 'phone',
    motion_mg REAL NOT NULL DEFAULT 0.0,
    motion_peaks INTEGER NOT NULL DEFAULT 0,
    cough_count INTEGER NOT NULL DEFAULT 0,
    quiet_db REAL NOT NULL DEFAULT -65.0,
    peak_db REAL NOT NULL DEFAULT -60.0,
    disturbed_sec INTEGER NOT NULL DEFAULT 0,
    ambient_lux REAL NOT NULL DEFAULT -1.0,
    screen_on INTEGER NOT NULL DEFAULT 0,
    charging INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_minute_epochs_ts ON minute_epochs(minute_ts);

CREATE TABLE IF NOT EXISTS env_readings (
    minute_ts INTEGER NOT NULL,
    ts INTEGER NOT NULL,
    device_name TEXT NOT NULL DEFAULT 'Aranet4',
    co2_ppm INTEGER NOT NULL,
    temp_c REAL NOT NULL,
    temp_f REAL NOT NULL,
    humidity_pct INTEGER NOT NULL,
    pressure_hpa REAL NOT NULL DEFAULT 0.0,
    battery_pct INTEGER NOT NULL DEFAULT -1,
    source TEXT NOT NULL DEFAULT 'ble_adv',
    PRIMARY KEY (minute_ts, device_name)
);

CREATE INDEX IF NOT EXISTS idx_env_readings_ts ON env_readings(minute_ts);
CREATE INDEX IF NOT EXISTS idx_env_readings_dev_ts ON env_readings(device_name, minute_ts);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _safe_float(val: Any, default: float) -> float:
    if isinstance(val, bool) or val is None:
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def _safe_int(val: Any, default: int) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f):
        return default
    return int(round(f))


def local_iso(ts: int | float | None = None) -> str:
    dt = datetime.fromtimestamp(ts).astimezone() if ts is not None else datetime.now().astimezone()
    return dt.isoformat(timespec="seconds")


def make_fingerprint(ts: int, source: str, kind: str, detail: str = "", bucket_sec: int = 1) -> str:
    bucket = ts // max(1, bucket_sec)
    raw = f"{bucket}|{source}|{kind}|{detail}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class SomnusDB:
    def __init__(self, db_path: Path | None = None) -> None:
        if db_path is None:
            data_dir = ensure_private_dir(get_data_dir())
            db_path = data_dir / "somnus.db"
        else:
            ensure_private_dir(db_path.parent)
        self.db_path = db_path
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
        except sqlite3.OperationalError:
            pass
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(SCHEMA_SQL)
                try:
                    conn.execute("ALTER TABLE night_notes ADD COLUMN manual_sleep_minutes INTEGER;")
                except sqlite3.OperationalError:
                    pass
                # Upgrade legacy single-column PK env_readings(minute_ts) -> composite PK (minute_ts, device_name)
                # so multiple in-range Aranet4 BLE sensors never overwrite each other's 1-minute samples.
                info = conn.execute("PRAGMA table_info(env_readings);").fetchall()
                max_pk = max((int(r["pk"]) for r in info), default=0)
                if max_pk == 1:
                    conn.executescript(
                        """
                        CREATE TABLE IF NOT EXISTS env_readings_v2 (
                            minute_ts INTEGER NOT NULL,
                            ts INTEGER NOT NULL,
                            device_name TEXT NOT NULL DEFAULT 'Aranet4',
                            co2_ppm INTEGER NOT NULL,
                            temp_c REAL NOT NULL,
                            temp_f REAL NOT NULL,
                            humidity_pct INTEGER NOT NULL,
                            pressure_hpa REAL NOT NULL DEFAULT 0.0,
                            battery_pct INTEGER NOT NULL DEFAULT -1,
                            source TEXT NOT NULL DEFAULT 'ble_adv',
                            PRIMARY KEY (minute_ts, device_name)
                        );
                        INSERT OR IGNORE INTO env_readings_v2 (
                            minute_ts, ts, device_name, co2_ppm, temp_c, temp_f,
                            humidity_pct, pressure_hpa, battery_pct, source
                        )
                        SELECT minute_ts, ts, device_name, co2_ppm, temp_c, temp_f,
                               humidity_pct, pressure_hpa, battery_pct, source
                        FROM env_readings;
                        DROP TABLE env_readings;
                        ALTER TABLE env_readings_v2 RENAME TO env_readings;
                        CREATE INDEX IF NOT EXISTS idx_env_readings_ts ON env_readings(minute_ts);
                        CREATE INDEX IF NOT EXISTS idx_env_readings_dev_ts ON env_readings(device_name, minute_ts);
                        """
                    )
                conn.commit()
            except sqlite3.OperationalError:
                # Gracefully allow opening read-only database snapshots for analysis/verification
                pass
            finally:
                conn.close()
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass

    def insert_event(
        self,
        *,
        ts: int | float | None = None,
        source: str,
        kind: str,
        detail: str = "",
        payload: dict[str, Any] | None = None,
        fingerprint: str | None = None,
        dedup_window_sec: int = 2,
    ) -> bool:
        if ts is None:
            ts_int = int(round(datetime.now().timestamp()))
        else:
            ts_f = _safe_float(ts, float("nan"))
            if not math.isfinite(ts_f) or ts_f <= 0:
                return False
            ts_int = int(round(ts_f))
        iso = local_iso(ts_int)
        fp = fingerprint or make_fingerprint(ts_int, source, kind, detail, bucket_sec=max(1, dedup_window_sec))
        payload_dict = payload or {}
        payload_str = json.dumps(payload_dict, separators=(",", ":"), sort_keys=True)
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO events (ts, iso_ts, source, kind, detail, payload_json, fingerprint)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (ts_int, iso, source, kind, detail[:240], payload_str, fp),
                )
                if kind == "pc_sleep":
                    off_ts = int(payload_dict.get("display_off_ts") or 0)
                    if off_ts > ts_int:
                        conn.execute(
                            "DELETE FROM events WHERE source = 'pc' AND kind IN ('pc_active', 'pc_media') AND ts > ? AND ts <= ?",
                            (ts_int, off_ts),
                        )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def insert_events_bulk(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        inserted = 0
        with self._lock:
            conn = self._connect()
            try:
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    ts_f = _safe_float(r.get("ts"), float("nan"))
                    if not math.isfinite(ts_f) or ts_f <= 0:
                        continue
                    ts_int = int(round(ts_f))
                    iso = r.get("iso_ts") or local_iso(ts_int)
                    source = str(r["source"])
                    kind = str(r["kind"])
                    detail = str(r.get("detail", ""))[:240]
                    payload_dict = r.get("payload") or {}
                    payload_str = json.dumps(payload_dict, separators=(",", ":"), sort_keys=True)
                    fp = r.get("fingerprint") or make_fingerprint(ts_int, source, kind, detail, bucket_sec=2)
                    cur = conn.execute(
                        """
                        INSERT OR IGNORE INTO events (ts, iso_ts, source, kind, detail, payload_json, fingerprint)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (ts_int, iso, source, kind, detail, payload_str, fp),
                    )
                    if cur.rowcount > 0:
                        inserted += 1
                    if kind == "pc_sleep":
                        off_ts = int(payload_dict.get("display_off_ts") or 0)
                        if off_ts > ts_int:
                            conn.execute(
                                "DELETE FROM events WHERE source = 'pc' AND kind IN ('pc_active', 'pc_media') AND ts > ? AND ts <= ?",
                                (ts_int, off_ts),
                            )
                conn.commit()
            finally:
                conn.close()
        return inserted

    def query_events(
        self,
        start_ts: int | None = None,
        end_ts: int | None = None,
        source: str | None = None,
        limit: int | None = None,
        descending: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if start_ts is not None:
            clauses.append("ts >= ?")
            params.append(int(start_ts))
        if end_ts is not None:
            clauses.append("ts <= ?")
            params.append(int(end_ts))
        if source is not None:
            clauses.append("source = ?")
            params.append(source)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        order = "DESC" if descending else "ASC"
        lim = f"LIMIT {int(limit)}" if limit is not None else ""
        sql = f"SELECT id, ts, iso_ts, source, kind, detail, payload_json FROM events {where} ORDER BY ts {order}, id {order} {lim}"
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(sql, params)
                out: list[dict[str, Any]] = []
                for row in cur.fetchall():
                    try:
                        payload = json.loads(row["payload_json"] or "{}")
                    except json.JSONDecodeError:
                        payload = {}
                    out.append(
                        {
                            "id": row["id"],
                            "ts": row["ts"],
                            "iso_ts": row["iso_ts"],
                            "source": row["source"],
                            "kind": row["kind"],
                            "detail": row["detail"],
                            "payload": payload,
                        }
                    )
                return out
            finally:
                conn.close()

    def get_last_event_before(self, ts: int, source: str | None = None) -> dict[str, Any] | None:
        clauses = ["ts < ?"]
        params: list[Any] = [int(ts)]
        if source:
            clauses.append("source = ?")
            params.append(source)
        sql = (
            "SELECT id, ts, iso_ts, source, kind, detail, payload_json "
            f"FROM events WHERE {' AND '.join(clauses)} ORDER BY ts DESC, id DESC LIMIT 1"
        )
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(sql, params).fetchone()
                if not row:
                    return None
                try:
                    payload = json.loads(row["payload_json"] or "{}")
                    if not isinstance(payload, dict):
                        payload = {}
                except json.JSONDecodeError:
                    payload = {}
                return {
                    "id": row["id"],
                    "ts": row["ts"],
                    "iso_ts": row["iso_ts"],
                    "source": row["source"],
                    "kind": row["kind"],
                    "detail": row["detail"],
                    "payload": payload,
                }
            finally:
                conn.close()

    def event_counts(self) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                total = conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"]
                pc = conn.execute("SELECT COUNT(*) AS c FROM events WHERE source = 'pc'").fetchone()["c"]
                phone = conn.execute("SELECT COUNT(*) AS c FROM events WHERE source = 'phone'").fetchone()["c"]
                bounds = conn.execute("SELECT MIN(ts) AS min_ts, MAX(ts) AS max_ts FROM events").fetchone()
                return {
                    "total": total,
                    "pc": pc,
                    "phone": phone,
                    "min_ts": bounds["min_ts"],
                    "max_ts": bounds["max_ts"],
                }
            finally:
                conn.close()

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str(value)),
                )
                conn.commit()
            finally:
                conn.close()

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
                return row["value"] if row else default
            finally:
                conn.close()

    def get_all_meta(self) -> dict[str, str]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute("SELECT key, value FROM meta").fetchall()
                return {r["key"]: r["value"] for r in rows}
            finally:
                conn.close()

    def upsert_minute_epochs(self, epochs: list[dict[str, Any]]) -> int:
        if not epochs:
            return 0
        count = 0
        with self._lock:
            conn = self._connect()
            try:
                for ep in epochs:
                    if not isinstance(ep, dict):
                        continue
                    ts_val = ep.get("minute_ts") if ep.get("minute_ts") is not None else ep.get("ts")
                    if ts_val is None:
                        raw_ts = int(datetime.now().timestamp())
                    else:
                        ts_f = _safe_float(ts_val, float("nan"))
                        if not math.isfinite(ts_f) or ts_f <= 0:
                            continue
                        raw_ts = int(ts_f)
                    m_ts = (raw_ts // 60) * 60
                    source = str(ep.get("source") or "phone")[:24]
                    motion_mg = max(0.0, min(10_000.0, _safe_float(ep.get("motion_mg"), 0.0)))
                    motion_peaks = max(0, min(600, _safe_int(ep.get("motion_peaks"), 0)))
                    cough_count = max(0, min(300, _safe_int(ep.get("cough_count"), 0)))
                    quiet_db = max(-120.0, min(0.0, _safe_float(ep.get("quiet_db"), -65.0)))
                    peak_db = max(-120.0, min(0.0, _safe_float(ep.get("peak_db"), quiet_db)))
                    disturbed_sec = max(0, min(60, _safe_int(ep.get("disturbed_sec"), 0)))
                    ambient_lux_raw = _safe_float(ep.get("ambient_lux"), -1.0)
                    ambient_lux = -1.0 if ambient_lux_raw < 0 else min(200_000.0, ambient_lux_raw)
                    screen_on = 1 if ep.get("screen_on") else 0
                    charging = 1 if ep.get("charging") else 0
                    conn.execute(
                        """
                        INSERT INTO minute_epochs (
                            minute_ts, source, motion_mg, motion_peaks, cough_count,
                            quiet_db, peak_db, disturbed_sec, ambient_lux, screen_on, charging
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(minute_ts) DO UPDATE SET
                            motion_mg = MAX(minute_epochs.motion_mg, excluded.motion_mg),
                            motion_peaks = MAX(minute_epochs.motion_peaks, excluded.motion_peaks),
                            cough_count = MAX(minute_epochs.cough_count, excluded.cough_count),
                            quiet_db = excluded.quiet_db,
                            peak_db = MAX(minute_epochs.peak_db, excluded.peak_db),
                            disturbed_sec = MAX(minute_epochs.disturbed_sec, excluded.disturbed_sec),
                            ambient_lux = CASE WHEN excluded.ambient_lux >= 0 THEN excluded.ambient_lux ELSE minute_epochs.ambient_lux END,
                            screen_on = MAX(minute_epochs.screen_on, excluded.screen_on),
                            charging = MAX(minute_epochs.charging, excluded.charging)
                        """,
                        (
                            m_ts,
                            source,
                            round(motion_mg, 2),
                            motion_peaks,
                            cough_count,
                            round(quiet_db, 1),
                            round(peak_db, 1),
                            disturbed_sec,
                            round(ambient_lux, 2),
                            screen_on,
                            charging,
                        ),
                    )
                    count += 1
                conn.commit()
            finally:
                conn.close()
        return count

    def query_minute_epochs(self, start_ts: int, end_ts: int) -> dict[int, dict[str, Any]]:
        s_m = (int(start_ts) // 60) * 60
        e_m = ((int(end_ts) + 59) // 60) * 60
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT minute_ts, source, motion_mg, motion_peaks, cough_count,
                           quiet_db, peak_db, disturbed_sec, ambient_lux, screen_on, charging
                    FROM minute_epochs
                    WHERE minute_ts >= ? AND minute_ts <= ?
                    ORDER BY minute_ts ASC
                    """,
                    (s_m, e_m),
                ).fetchall()
                return {int(r["minute_ts"]): dict(r) for r in rows}
            finally:
                conn.close()

    def epoch_count(self) -> int:
        with self._lock:
            conn = self._connect()
            try:
                return int(conn.execute("SELECT COUNT(*) AS c FROM minute_epochs").fetchone()["c"])
            finally:
                conn.close()

    def upsert_env_readings(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        count = 0
        with self._lock:
            conn = self._connect()
            try:
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    ts_src = r.get("ts") if r.get("ts") is not None else r.get("minute_ts")
                    if ts_src is None:
                        raw_ts = int(datetime.now().timestamp())
                    else:
                        ts_f = _safe_float(ts_src, float("nan"))
                        if not math.isfinite(ts_f) or ts_f <= 0:
                            continue
                        raw_ts = int(ts_f)
                    m_src = r.get("minute_ts")
                    m_f = _safe_float(m_src, float("nan")) if m_src is not None else float("nan")
                    m_ts = (int(m_f) // 60) * 60 if (math.isfinite(m_f) and m_f > 0) else ((raw_ts // 60) * 60)
                    co2_f = _safe_float(r.get("co2_ppm"), float("nan"))
                    if not math.isfinite(co2_f):
                        continue
                    co2 = int(round(co2_f))
                    if co2 <= 0 or co2 > 15000:
                        continue
                    if "temp_c" in r and r["temp_c"] is not None:
                        tc = _safe_float(r["temp_c"], float("nan"))
                        if not math.isfinite(tc) or tc < -50.0 or tc > 90.0:
                            continue
                        tf = _safe_float(r.get("temp_f"), tc * 9.0 / 5.0 + 32.0)
                    elif "temp_f" in r and r["temp_f"] is not None:
                        tf = _safe_float(r["temp_f"], float("nan"))
                        if not math.isfinite(tf) or tf < -58.0 or tf > 194.0:
                            continue
                        tc = (tf - 32.0) * 5.0 / 9.0
                    else:
                        continue
                    hum_f = _safe_float(r.get("humidity_pct"), float("nan"))
                    if not math.isfinite(hum_f):
                        continue
                    hum = max(0, min(100, int(round(hum_f))))
                    press = max(0.0, min(1500.0, _safe_float(r.get("pressure_hpa"), 0.0)))
                    bat = max(-1, min(100, _safe_int(r.get("battery_pct"), -1)))
                    dev = str(r.get("device_name") or "Aranet4")[:48]
                    src = str(r.get("source") or "ble_adv")[:24]
                    conn.execute(
                        """
                        INSERT INTO env_readings (
                            minute_ts, ts, device_name, co2_ppm, temp_c, temp_f,
                            humidity_pct, pressure_hpa, battery_pct, source
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(minute_ts, device_name) DO UPDATE SET
                            ts = excluded.ts,
                            co2_ppm = excluded.co2_ppm,
                            temp_c = excluded.temp_c,
                            temp_f = excluded.temp_f,
                            humidity_pct = excluded.humidity_pct,
                            pressure_hpa = CASE WHEN excluded.pressure_hpa > 0 THEN excluded.pressure_hpa ELSE env_readings.pressure_hpa END,
                            battery_pct = CASE WHEN excluded.battery_pct >= 0 THEN excluded.battery_pct ELSE env_readings.battery_pct END,
                            source = excluded.source
                        """,
                        (m_ts, raw_ts, dev, co2, round(tc, 2), round(tf, 2), hum, round(press, 1), bat, src),
                    )
                    count += 1
                conn.commit()
            finally:
                conn.close()
        return count

    def list_env_devices(self) -> list[dict[str, Any]]:
        """Return distinct Aranet4/environmental sensors with sample counts, bounds, and mean temperature."""
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT device_name,
                           COUNT(*) AS count,
                           MIN(minute_ts) AS first_ts,
                           MAX(minute_ts) AS last_ts,
                           ROUND(AVG(temp_f), 2) AS avg_temp_f,
                           ROUND(AVG(temp_c), 2) AS avg_temp_c
                    FROM env_readings
                    GROUP BY device_name
                    ORDER BY count DESC, device_name ASC
                    """
                ).fetchall()
                return [
                    {
                        "device_name": str(r["device_name"]),
                        "count": int(r["count"]),
                        "first_ts": int(r["first_ts"]),
                        "last_ts": int(r["last_ts"]),
                        "avg_temp_f": float(r["avg_temp_f"]),
                        "avg_temp_c": float(r["avg_temp_c"]),
                    }
                    for r in rows
                ]
            finally:
                conn.close()

    @staticmethod
    def _bedroom_sensor_fitness(dev: dict[str, Any], max_count: int, max_last_ts: int) -> tuple[float, int, int, str]:
        """Score candidate sensor for occupied bedroom suitability (thermal comfort zone + continuity)."""
        tf = float(dev.get("avg_temp_f", 68.0))
        if 63.0 <= tf <= 72.0:
            thermal_pts = 40.0 - abs(tf - 67.5) * 1.2
        elif tf < 63.0:
            # Penalize cold unheated spaces / garages / basements (<63°F, especially <58°F)
            thermal_pts = max(0.0, 34.0 - (63.0 - tf) * 4.0)
        else:
            thermal_pts = max(0.0, 34.0 - (tf - 72.0) * 3.0)
        cnt = int(dev.get("count", 0))
        continuity_pts = 25.0 * (cnt / max(1, max_count))
        last_ts = int(dev.get("last_ts", 0))
        recency_pts = 2.0 if (max_last_ts > 0 and last_ts >= max_last_ts - 3600) else 0.0
        return (round(thermal_pts + continuity_pts + recency_pts, 4), cnt, last_ts, str(dev.get("device_name", "")))

    def resolve_primary_env_device(self, preferred: str | None = None, *, persist_auto: bool = True) -> str | None:
        """Resolve configured or deterministic primary bedroom environmental sensor."""
        clean_pref = (preferred or "").strip()
        if clean_pref:
            return clean_pref
        devices = self.list_env_devices()
        if not devices:
            return None
        if len(devices) == 1:
            return str(devices[0]["device_name"])
        known = {str(d["device_name"]) for d in devices}
        pinned = (self.get_meta("aranet4_primary_device") or "").strip()
        if pinned and pinned in known:
            return pinned
        max_cnt = max(int(d["count"]) for d in devices)
        max_last = max(int(d["last_ts"]) for d in devices)
        best = max(devices, key=lambda d: self._bedroom_sensor_fitness(d, max_cnt, max_last))
        best_name = str(best["device_name"])
        if persist_auto:
            try:
                self.set_meta("aranet4_primary_device", best_name)
            except sqlite3.OperationalError:
                pass
        return best_name

    def query_env_readings(
        self,
        start_ts: int,
        end_ts: int,
        device_name: str | None = None,
    ) -> list[dict[str, Any]]:
        s_m = (int(start_ts) // 60) * 60
        e_m = ((int(end_ts) + 59) // 60) * 60
        clean_dev = (device_name or "").strip()
        with self._lock:
            conn = self._connect()
            try:
                if clean_dev:
                    rows = conn.execute(
                        """
                        SELECT minute_ts, ts, device_name, co2_ppm, temp_c, temp_f,
                               humidity_pct, pressure_hpa, battery_pct, source
                        FROM env_readings
                        WHERE minute_ts >= ? AND minute_ts <= ? AND device_name = ?
                        ORDER BY minute_ts ASC
                        """,
                        (s_m, e_m, clean_dev),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT minute_ts, ts, device_name, co2_ppm, temp_c, temp_f,
                               humidity_pct, pressure_hpa, battery_pct, source
                        FROM env_readings
                        WHERE minute_ts >= ? AND minute_ts <= ?
                        ORDER BY minute_ts ASC, device_name ASC
                        """,
                        (s_m, e_m),
                    ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def get_latest_env_reading(self, device_name: str | None = None) -> dict[str, Any] | None:
        clean_dev = (device_name or "").strip()
        if not clean_dev:
            clean_dev = self.resolve_primary_env_device(persist_auto=False) or ""
        with self._lock:
            conn = self._connect()
            try:
                if clean_dev:
                    row = conn.execute(
                        """
                        SELECT minute_ts, ts, device_name, co2_ppm, temp_c, temp_f,
                               humidity_pct, pressure_hpa, battery_pct, source
                        FROM env_readings
                        WHERE device_name = ?
                        ORDER BY minute_ts DESC, ts DESC LIMIT 1
                        """,
                        (clean_dev,),
                    ).fetchone()
                else:
                    row = conn.execute(
                        """
                        SELECT minute_ts, ts, device_name, co2_ppm, temp_c, temp_f,
                               humidity_pct, pressure_hpa, battery_pct, source
                        FROM env_readings
                        ORDER BY minute_ts DESC, ts DESC LIMIT 1
                        """
                    ).fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

    def env_count(self, device_name: str | None = None) -> int:
        clean_dev = (device_name or "").strip()
        with self._lock:
            conn = self._connect()
            try:
                if clean_dev:
                    return int(
                        conn.execute(
                            "SELECT COUNT(*) AS c FROM env_readings WHERE device_name = ?",
                            (clean_dev,),
                        ).fetchone()["c"]
                    )
                return int(conn.execute("SELECT COUNT(*) AS c FROM env_readings").fetchone()["c"])
            finally:
                conn.close()

    def upsert_night_note(
        self,
        night_date: str,
        quality_rating: int | None = None,
        manual_sleep_minutes: int | None = -1,
        tags: list[str] | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        now_ts = int(datetime.now().timestamp())
        existing = self.get_night_notes().get(night_date, {})
        q = quality_rating if quality_rating is not None else existing.get("quality_rating")
        if q is not None:
            q = max(1, min(5, int(q)))
        if manual_sleep_minutes == -1:
            m_sleep = existing.get("manual_sleep_minutes")
        elif manual_sleep_minutes is None:
            m_sleep = None
        else:
            m_sleep = max(0, min(1440, int(manual_sleep_minutes)))
        t = tags if tags is not None else existing.get("tags", [])
        n = (notes if notes is not None else existing.get("notes", ""))[:1000]
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO night_notes (night_date, quality_rating, manual_sleep_minutes, tags_json, notes, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(night_date) DO UPDATE SET
                        quality_rating = excluded.quality_rating,
                        manual_sleep_minutes = excluded.manual_sleep_minutes,
                        tags_json = excluded.tags_json,
                        notes = excluded.notes,
                        updated_at = excluded.updated_at
                    """,
                    (night_date, q, m_sleep, json.dumps(t), n, now_ts),
                )
                conn.commit()
            finally:
                conn.close()
        return {
            "night_date": night_date,
            "quality_rating": q,
            "manual_sleep_minutes": m_sleep,
            "tags": t,
            "notes": n,
            "updated_at": now_ts,
        }

    def get_night_notes(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT night_date, quality_rating, manual_sleep_minutes, tags_json, notes, updated_at FROM night_notes"
                ).fetchall()
                out: dict[str, dict[str, Any]] = {}
                for r in rows:
                    try:
                        tags = json.loads(r["tags_json"] or "[]")
                    except json.JSONDecodeError:
                        tags = []
                    out[r["night_date"]] = {
                        "night_date": r["night_date"],
                        "quality_rating": r["quality_rating"],
                        "manual_sleep_minutes": r["manual_sleep_minutes"],
                        "tags": tags,
                        "notes": r["notes"],
                        "updated_at": r["updated_at"],
                    }
                return out
            finally:
                conn.close()
