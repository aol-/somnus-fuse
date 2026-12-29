"""Thread-safe SQLite WAL telemetry & metadata store for Somnus Fuse."""

from __future__ import annotations

import hashlib
import json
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
    tags_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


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
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(SCHEMA_SQL)
                conn.commit()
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
        ts_int = int(round(ts if ts is not None else datetime.now().timestamp()))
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
                    ts_int = int(r["ts"])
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
                return {
                    "id": row["id"],
                    "ts": row["ts"],
                    "iso_ts": row["iso_ts"],
                    "source": row["source"],
                    "kind": row["kind"],
                    "detail": row["detail"],
                    "payload": json.loads(row["payload_json"] or "{}"),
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

    def upsert_night_note(
        self,
        night_date: str,
        quality_rating: int | None = None,
        tags: list[str] | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        now_ts = int(datetime.now().timestamp())
        existing = self.get_night_notes().get(night_date, {})
        q = quality_rating if quality_rating is not None else existing.get("quality_rating")
        if q is not None:
            q = max(1, min(5, int(q)))
        t = tags if tags is not None else existing.get("tags", [])
        n = (notes if notes is not None else existing.get("notes", ""))[:1000]
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO night_notes (night_date, quality_rating, tags_json, notes, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(night_date) DO UPDATE SET
                        quality_rating = excluded.quality_rating,
                        tags_json = excluded.tags_json,
                        notes = excluded.notes,
                        updated_at = excluded.updated_at
                    """,
                    (night_date, q, json.dumps(t), n, now_ts),
                )
                conn.commit()
            finally:
                conn.close()
        return {"night_date": night_date, "quality_rating": q, "tags": t, "notes": n, "updated_at": now_ts}

    def get_night_notes(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute("SELECT night_date, quality_rating, tags_json, notes, updated_at FROM night_notes").fetchall()
                out: dict[str, dict[str, Any]] = {}
                for r in rows:
                    try:
                        tags = json.loads(r["tags_json"] or "[]")
                    except json.JSONDecodeError:
                        tags = []
                    out[r["night_date"]] = {
                        "night_date": r["night_date"],
                        "quality_rating": r["quality_rating"],
                        "tags": tags,
                        "notes": r["notes"],
                        "updated_at": r["updated_at"],
                    }
                return out
            finally:
                conn.close()
