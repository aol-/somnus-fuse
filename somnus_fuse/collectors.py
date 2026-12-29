"""Passive Linux PC & Android telemetry collectors and journalctl backfill parser."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .db import SomnusDB, make_fingerprint

KNOWN_MEDIA_APPS = (
    ("plex", "Plex"),
    ("brave", "Brave"),
    ("firefox", "Firefox"),
    ("chromium", "Chromium"),
    ("chrome", "Chrome"),
    ("spotify", "Spotify"),
    ("vlc", "VLC"),
    ("mpv", "mpv"),
    ("kodi", "Kodi"),
    ("steam", "Steam"),
    ("quake", "Quake Live"),
    ("celluloid", "Celluloid"),
    ("rhythmbox", "Rhythmbox"),
    ("amberol", "Amberol"),
)

JOURNAL_LINE_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}(?::?\d{2})?))\s+\S+\s+([^:]+):\s*(.*)$"
)
IDLE_TIMEOUT_RE = re.compile(r"Physical idle timeout reached \((\d+)s\)")
DETECTED_ASLEEP_RE = re.compile(r"Detected displays asleep \(PowerSaveMode=\d+,\s*idle=(\d+)ms\)")
DEFERRED_MEDIA_RE = re.compile(r"Idle sleep deferred by active media \((.+)\)\.?$")


def sanitize_media_app(raw: str) -> str:
    low = raw.lower()
    for needle, label in KNOWN_MEDIA_APPS:
        if needle in low:
            return label
    # Strip MPRIS prefix / instance suffix
    m = re.search(r"mpris\s+([a-zA-Z0-9_-]+)", raw, re.IGNORECASE)
    if m:
        return m.group(1).split(".")[0].capitalize()
    m2 = re.search(r"stream\s*\(([^)]+)\)", raw, re.IGNORECASE)
    if m2:
        token = m2.group(1).strip().split()[0]
        return token[:24]
    return "Media"


def parse_iso_to_epoch(iso_str: str) -> int | None:
    s = iso_str.strip()
    # Handle short timezone offset like -05 -> -05:00 if needed
    if re.search(r"[+-]\d{2}$", s):
        s = s + ":00"
    elif re.search(r"[+-]\d{4}$", s):
        s = s[:-2] + ":" + s[-2:]
    try:
        dt = datetime.fromisoformat(s)
        return int(dt.timestamp())
    except ValueError:
        return None


def parse_journal_lines(lines: list[str]) -> list[dict[str, Any]]:
    """Parse gnome-idle-watcher systemd journal lines into normalized PC events."""
    events: list[dict[str, Any]] = []
    last_spurious_ts = -10_000
    last_idle_timeout_ts = -10_000
    last_wake_ts = 0

    for line in lines:
        line = line.strip()
        if not line or line.startswith("-- "):
            continue
        m = JOURNAL_LINE_RE.match(line)
        if not m:
            continue
        iso_raw, unit_proc, msg = m.group(1), m.group(2), m.group(3).strip()
        ts = parse_iso_to_epoch(iso_raw)
        if ts is None:
            continue

        # 1. Ignore spurious non-physical wakes blocked by gnome-idle-watcher
        if "Blocked spurious non-physical wake" in msg:
            last_spurious_ts = ts
            continue

        # 2. Service start / stop boundaries
        if "Started GNOME" in msg and "Idle" in msg:
            events.append(
                {
                    "ts": ts,
                    "source": "pc",
                    "kind": "pc_boot",
                    "detail": "session_start",
                    "fingerprint": make_fingerprint(ts, "pc", "pc_boot", "session_start", 1),
                }
            )
            continue

        if ("Stopping GNOME" in msg or "Stopped GNOME" in msg) and "Idle" in msg:
            if "Stopping GNOME" in msg:
                events.append(
                    {
                        "ts": ts,
                        "source": "pc",
                        "kind": "pc_shutdown",
                        "detail": "session_stop",
                        "fingerprint": make_fingerprint(ts, "pc", "pc_shutdown", "session_stop", 1),
                    }
                )
            continue

        # 3. Physical wake (mouse / keyboard / user activity / wake stamp)
        if (
            "Waking displays due to physical" in msg
            or "Physical wake confirmed" in msg
            or "waking displays" in msg.lower()
        ):
            device_kind = "keyboard" if "key" in msg.lower() else ("mouse" if "mouse" in msg.lower() else "input")
            last_wake_ts = ts
            events.append(
                {
                    "ts": ts,
                    "source": "pc",
                    "kind": "pc_wake",
                    "detail": device_kind,
                    "fingerprint": make_fingerprint(ts, "pc", "pc_wake", device_kind, 2),
                }
            )
            continue

        # 3b. Service restarted while displays were already in deep sleep
        if "Attached to active deep sleep" in msg:
            events.append(
                {
                    "ts": ts + 1,
                    "source": "pc",
                    "kind": "pc_sleep",
                    "detail": "attached_sleep",
                    "fingerprint": make_fingerprint(ts + 1, "pc", "pc_sleep", "attached_sleep", 2),
                }
            )
            continue

        # 4. Active media deferring idle sleep
        m_media = DEFERRED_MEDIA_RE.search(msg)
        if m_media:
            app = sanitize_media_app(m_media.group(1))
            events.append(
                {
                    "ts": ts,
                    "source": "pc",
                    "kind": "pc_media",
                    "detail": app,
                    "payload": {"app": app},
                    "fingerprint": make_fingerprint(ts, "pc", "pc_media", app, 5),
                }
            )
            continue

        if "Active media playback ended" in msg:
            events.append(
                {
                    "ts": ts,
                    "source": "pc",
                    "kind": "pc_active",
                    "detail": "media_ended",
                    "fingerprint": make_fingerprint(ts, "pc", "pc_active", "media_ended", 2),
                }
            )
            continue

        # 5. Idle timeout sleep (backdate actual human cutoff by timeout seconds, unless a wake occurred inside that window)
        m_idle = IDLE_TIMEOUT_RE.search(msg)
        if m_idle:
            timeout_sec = int(m_idle.group(1))
            effective_sleep_ts = max(0, ts - timeout_sec)
            if last_wake_ts and effective_sleep_ts <= last_wake_ts:
                effective_sleep_ts = ts
            last_idle_timeout_ts = ts
            events.append(
                {
                    "ts": effective_sleep_ts,
                    "source": "pc",
                    "kind": "pc_sleep",
                    "detail": "idle_timeout",
                    "payload": {"display_off_ts": ts, "idle_timeout_sec": timeout_sec},
                    "fingerprint": make_fingerprint(effective_sleep_ts, "pc", "pc_sleep", "idle_timeout", 5),
                }
            )
            continue

        # 6. Direct/manual deep sleep lock (skip if part of spurious wake re-lock or idle timeout)
        if "Locked displays in deep sleep" in msg:
            if abs(ts - last_spurious_ts) <= 8 or abs(ts - last_idle_timeout_ts) <= 8:
                continue
            events.append(
                {
                    "ts": ts,
                    "source": "pc",
                    "kind": "pc_sleep",
                    "detail": "manual_sleep",
                    "fingerprint": make_fingerprint(ts, "pc", "pc_sleep", "manual_sleep", 5),
                }
            )
            continue

        # 7. Legacy v1.0 "Detected displays asleep (PowerSaveMode=..., idle=...ms)"
        m_det = DETECTED_ASLEEP_RE.search(msg)
        if m_det:
            idle_ms = int(m_det.group(1))
            offset_sec = (idle_ms // 1000) if idle_ms >= 60_000 else 0
            eff_ts = max(0, ts - offset_sec)
            detail = "idle_timeout" if offset_sec >= 60 else "manual_sleep"
            events.append(
                {
                    "ts": eff_ts,
                    "source": "pc",
                    "kind": "pc_sleep",
                    "detail": detail,
                    "payload": {"display_off_ts": ts, "idle_ms": idle_ms},
                    "fingerprint": make_fingerprint(eff_ts, "pc", "pc_sleep", detail, 10),
                }
            )
            continue

    events.sort(key=lambda e: e["ts"])
    return events


def backfill_from_journal(db: SomnusDB, since_days: int = 45) -> dict[str, int]:
    """Backfill historical PC activity/sleep events from user systemd journal."""
    cmd = [
        "journalctl",
        "--user",
        "-u",
        "gnome-idle-watcher.service",
        "--since",
        f"{int(since_days)} days ago",
        "-o",
        "short-iso",
        "--no-pager",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
        lines = proc.stdout.splitlines() if proc.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        lines = []

    parsed = parse_journal_lines(lines)
    inserted = db.insert_events_bulk(parsed)
    db.set_meta("last_backfill_at", str(int(time.time())))
    return {"lines_scanned": len(lines), "events_parsed": len(parsed), "events_inserted": inserted}


def _run_quick(cmd: list[str], timeout: float = 2.0) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


BROWSER_MEDIA_LABELS = {"Brave", "Chrome", "Chromium", "Firefox"}


def detect_active_media_apps() -> list[str]:
    """Detect active media playback apps via session MPRIS and non-browser PipeWire streams."""
    apps: list[str] = []

    # 1. MPRIS Playing check via gdbus (authoritative for browsers and desktop players)
    names_out = _run_quick(
        [
            "gdbus",
            "call",
            "--session",
            "--dest",
            "org.freedesktop.DBus",
            "--object-path",
            "/org/freedesktop/DBus",
            "--method",
            "org.freedesktop.DBus.ListNames",
        ],
        timeout=1.5,
    )
    if "org.mpris.MediaPlayer2." in names_out:
        for m in re.finditer(r"'(org\.mpris\.MediaPlayer2\.[^']+)'", names_out):
            bus = m.group(1)
            status = _run_quick(
                [
                    "gdbus",
                    "call",
                    "--session",
                    "--dest",
                    bus,
                    "--object-path",
                    "/org/mpris/MediaPlayer2",
                    "--method",
                    "org.freedesktop.DBus.Properties.Get",
                    "org.mpris.MediaPlayer2.Player",
                    "PlaybackStatus",
                ],
                timeout=1.0,
            )
            if "'Playing'" in status:
                label = sanitize_media_app("MPRIS " + bus.replace("org.mpris.MediaPlayer2.", ""))
                if label not in apps:
                    apps.append(label)

    # 2. PipeWire running audio output streams for native players/games (skip silent browser WebAudio nodes)
    pw_out = _run_quick(["pw-dump"], timeout=2.0)
    if pw_out:
        try:
            nodes = json.loads(pw_out)
            if isinstance(nodes, list):
                for obj in nodes:
                    info = obj.get("info") if isinstance(obj, dict) else None
                    if not isinstance(info, dict):
                        continue
                    props = info.get("props") if isinstance(info.get("props"), dict) else {}
                    media_class = str(props.get("media.class", ""))
                    state = str(info.get("state", "")).lower()
                    if "Stream/Output/Audio" in media_class and state == "running":
                        raw_name = (
                            str(props.get("application.name", ""))
                            or str(props.get("node.name", ""))
                            or str(props.get("application.process.binary", ""))
                        )
                        if raw_name:
                            label = sanitize_media_app(raw_name)
                            if label not in BROWSER_MEDIA_LABELS and label not in apps:
                                apps.append(label)
        except json.JSONDecodeError:
            pass

    return apps


def probe_pc_live_state() -> dict[str, Any]:
    """Probe current Linux desktop display-sleep, idle milliseconds, and active media."""
    runtime_dir = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    sleep_state_file = runtime_dir / "yuup-display-sleep-state"

    display_asleep: bool | None = None
    state_source = "fallback"

    if sleep_state_file.exists():
        try:
            raw = sleep_state_file.read_text(encoding="utf-8").strip()
            if raw.startswith("sleeping"):
                display_asleep = True
                state_source = "yuup-display-sleep-state"
            elif raw.startswith("awake"):
                display_asleep = False
                state_source = "yuup-display-sleep-state"
        except OSError:
            pass

    # Query GNOME Mutter IdleMonitor if available
    idle_ms: int | None = None
    idle_out = _run_quick(
        [
            "gdbus",
            "call",
            "--session",
            "--dest",
            "org.gnome.Mutter.IdleMonitor",
            "--object-path",
            "/org/gnome/Mutter/IdleMonitor/Core",
            "--method",
            "org.gnome.Mutter.IdleMonitor.GetIdletime",
        ],
        timeout=1.5,
    )
    m_idle = re.search(r"uint64\s+(\d+)", idle_out)
    if m_idle:
        idle_ms = int(m_idle.group(1))
        if state_source == "fallback":
            state_source = "mutter-idle-monitor"

    # Query Mutter PowerSaveMode if display_asleep still unknown
    if display_asleep is None:
        psm_out = _run_quick(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.gnome.Mutter.DisplayConfig",
                "--object-path",
                "/org/gnome/Mutter/DisplayConfig",
                "--method",
                "org.freedesktop.DBus.Properties.Get",
                "org.gnome.Mutter.DisplayConfig",
                "PowerSaveMode",
            ],
            timeout=1.5,
        )
        m_psm = re.search(r"int32\s+(\d+)", psm_out)
        if m_psm:
            display_asleep = int(m_psm.group(1)) > 0
            state_source = "mutter-dpms"

    # Fallback to loginctl IdleHint
    if display_asleep is None and idle_ms is None:
        login_out = _run_quick(["loginctl", "show-user", str(os.getuid()), "-p", "IdleHint"], timeout=1.5)
        if "IdleHint=yes" in login_out:
            display_asleep = True
            idle_ms = 300_000
            state_source = "loginctl"
        elif "IdleHint=no" in login_out:
            display_asleep = False
            idle_ms = 0
            state_source = "loginctl"

    media_apps = [] if display_asleep else detect_active_media_apps()
    return {
        "ts": int(time.time()),
        "display_asleep": bool(display_asleep) if display_asleep is not None else False,
        "idle_ms": idle_ms,
        "media_apps": media_apps,
        "source": state_source,
    }


class LivePCMonitor:
    """Stateful poller converting live PC probes + optional KDE Connect into DB events."""

    def __init__(self, db: SomnusDB) -> None:
        self.db = db
        self.last_state: str | None = None  # 'asleep' | 'input' | 'media'
        self.last_heartbeat_ts: int = 0
        self.kde_last_state: dict[str, tuple[bool, bool | None]] = {}

    def step(self) -> dict[str, Any]:
        probe = probe_pc_live_state()
        now = probe["ts"]
        asleep = probe["display_asleep"]
        idle_ms = probe["idle_ms"]
        media_apps = probe["media_apps"]

        has_hw_sleep_stamp = probe["source"] == "yuup-display-sleep-state"
        if asleep or (not has_hw_sleep_stamp and idle_ms is not None and idle_ms >= 300_000 and not media_apps):
            curr = "asleep"
        elif media_apps and (idle_ms is not None and idle_ms >= 120_000):
            curr = "media"
        else:
            curr = "input"

        if curr == "asleep" and self.last_state != "asleep":
            offset = min(600, (idle_ms // 1000)) if (idle_ms and idle_ms >= 180_000) else 0
            detail = "idle_timeout" if offset >= 180 else "display_sleep"
            self.db.insert_event(
                ts=now - offset,
                source="pc",
                kind="pc_sleep",
                detail=detail,
                payload={"probe_source": probe["source"], "idle_ms": idle_ms, "display_off_ts": now},
                dedup_window_sec=15,
            )
            self.last_heartbeat_ts = now
        elif curr == "input":
            if self.last_state in ("asleep", None):
                self.db.insert_event(
                    ts=now,
                    source="pc",
                    kind="pc_wake",
                    detail="physical_input",
                    payload={"probe_source": probe["source"], "idle_ms": idle_ms},
                    dedup_window_sec=10,
                )
                self.last_heartbeat_ts = now
            elif now - self.last_heartbeat_ts >= 300:
                self.db.insert_event(
                    ts=now,
                    source="pc",
                    kind="pc_active",
                    detail="active_heartbeat",
                    payload={"idle_ms": idle_ms},
                    dedup_window_sec=60,
                )
                self.last_heartbeat_ts = now
        elif curr == "media":
            app = media_apps[0] if media_apps else "Media"
            if self.last_state != "media" or (now - self.last_heartbeat_ts >= 300):
                self.db.insert_event(
                    ts=now,
                    source="pc",
                    kind="pc_media",
                    detail=app,
                    payload={"apps": media_apps, "idle_ms": idle_ms},
                    dedup_window_sec=60,
                )
                self.last_heartbeat_ts = now

        self.last_state = curr
        self._poll_kdeconnect(now)
        probe["classified_state"] = curr
        return probe

    def _poll_kdeconnect(self, now: int) -> None:
        """Passively harvest Android battery/charging/reachability if KDE Connect/GSConnect is on D-Bus."""
        out = _run_quick(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.kde.kdeconnect",
                "--object-path",
                "/modules/kdeconnect",
                "--method",
                "org.kde.kdeconnect.daemon.devices",
                "true",
                "true",
            ],
            timeout=1.0,
        )
        if not out:
            return
        dev_ids = re.findall(r"'([a-zA-Z0-9_]+)'", out)
        for dev_id in dev_ids:
            bat_out = _run_quick(
                [
                    "gdbus",
                    "call",
                    "--session",
                    "--dest",
                    "org.kde.kdeconnect",
                    "--object-path",
                    f"/modules/kdeconnect/devices/{dev_id}/battery",
                    "--method",
                    "org.freedesktop.DBus.Properties.GetAll",
                    "org.kde.kdeconnect.device.battery",
                ],
                timeout=1.0,
            )
            charging: bool | None = None
            charge: int | None = None
            m_chg = re.search(r"'isCharging':\s*<(true|false)>", bat_out)
            if m_chg:
                charging = m_chg.group(1) == "true"
            m_pct = re.search(r"'charge':\s*<(?:\w+\s+)?(-?\d+)>", bat_out)
            if m_pct and int(m_pct.group(1)) >= 0:
                charge = int(m_pct.group(1))

            prev = self.kde_last_state.get(dev_id)
            curr_tuple = (True, charging)
            if prev is None or prev != curr_tuple:
                self.kde_last_state[dev_id] = curr_tuple
                if charging is not None and (prev is None or prev[1] != charging):
                    kind = "phone_charging_on" if charging else "phone_charging_off"
                    detail = f"kdeconnect_bat={charge}%" if charge is not None else "kdeconnect"
                    self.db.insert_event(
                        ts=now,
                        source="phone",
                        kind=kind,
                        detail=detail,
                        payload={"via": "kdeconnect", "battery": charge, "charging": charging},
                        dedup_window_sec=10,
                    )
                    self.db.set_meta("last_phone_event_at", str(now))
                    if not self.db.get_meta("phone_paired_at"):
                        self.db.set_meta("phone_paired_at", str(now))


EVENT_KIND_MAP: dict[str, str] = {
    "unlock": "phone_unlock",
    "screen_unlock": "phone_unlock",
    "user_present": "phone_unlock",
    "unlocked": "phone_unlock",
    "screen_on": "phone_screen_on",
    "display_on": "phone_screen_on",
    "interactive_on": "phone_screen_on",
    "screen_off": "phone_screen_off",
    "display_off": "phone_screen_off",
    "lock": "phone_screen_off",
    "locked": "phone_screen_off",
    "charging_on": "phone_charging_on",
    "power_connected": "phone_charging_on",
    "charger_connected": "phone_charging_on",
    "plugged": "phone_charging_on",
    "charging_off": "phone_charging_off",
    "power_disconnected": "phone_charging_off",
    "charger_disconnected": "phone_charging_off",
    "unplugged": "phone_charging_off",
    "alarm": "phone_alarm",
    "alarm_dismissed": "phone_alarm",
    "alarm_alert_dismiss": "phone_alarm",
    "time_to_bed_alarm_alert": "phone_dnd_on",
    "dnd_on": "phone_dnd_on",
    "bedtime_on": "phone_dnd_on",
    "dnd_off": "phone_dnd_off",
    "bedtime_off": "phone_dnd_off",
    "sleep_tracking_started": "phone_sleep_start",
    "sleep_start": "phone_sleep_start",
    "bedtime": "phone_sleep_start",
    "sleep_tracking_stopped": "phone_sleep_end",
    "sleep_end": "phone_sleep_end",
    "wakeup": "phone_sleep_end",
    "deep_sleep": "phone_stage",
    "light_sleep": "phone_stage",
    "rem": "phone_stage",
    "awake": "phone_stage",
    "pwa_open": "phone_ping",
    "heartbeat": "phone_ping",
    "ping": "phone_ping",
    "pair_test": "phone_pair_test",
    "test": "phone_pair_test",
}


def normalize_phone_webhook(
    body: dict[str, Any] | None,
    query: dict[str, str] | None = None,
    client_ip: str = "",
) -> dict[str, Any]:
    """Normalize MacroDroid, Tasker, Sleep as Android, or PWA payloads into a DB event."""
    data: dict[str, Any] = {}
    if query:
        data.update(query)
    if body and isinstance(body, dict):
        data.update(body)

    raw_event = str(data.get("event") or data.get("e") or data.get("kind") or "ping").strip().lower()
    raw_event_clean = re.sub(r"[^a-z0-9_]+", "_", raw_event).strip("_")
    kind = EVENT_KIND_MAP.get(raw_event_clean, "phone_ping")

    ts_raw = data.get("ts") or data.get("timestamp")
    now_ts = int(time.time())
    ts = now_ts
    if ts_raw is not None:
        try:
            cand = float(ts_raw)
            if cand > 1e12:
                cand /= 1000.0
            if abs(cand - now_ts) < 86400 * 365:
                ts = int(round(cand))
        except (TypeError, ValueError):
            parsed = parse_iso_to_epoch(str(ts_raw))
            if parsed is not None:
                ts = parsed

    battery: int | None = None
    bat_raw = data.get("battery") if data.get("battery") is not None else data.get("bat")
    if bat_raw is not None:
        m_bat = re.search(r"(\d+)", str(bat_raw))
        if m_bat:
            battery = max(0, min(100, int(m_bat.group(1))))

    charging: bool | None = None
    chg_raw = data.get("charging") if data.get("charging") is not None else data.get("chg")
    if chg_raw is not None:
        s_chg = str(chg_raw).strip().lower()
        if s_chg in ("1", "true", "yes", "on", "charging", "ac", "usb", "wireless"):
            charging = True
        elif s_chg in ("0", "false", "no", "off", "discharging", "unplugged"):
            charging = False
    elif kind == "phone_charging_on":
        charging = True
    elif kind == "phone_charging_off":
        charging = False

    detail_parts: list[str] = []
    if kind == "phone_stage":
        detail_parts.append(raw_event_clean)
    elif raw_event_clean and kind == "phone_ping":
        detail_parts.append(raw_event_clean[:32])
    if battery is not None:
        detail_parts.append(f"bat={battery}%")
    if charging is not None:
        detail_parts.append("chg=on" if charging else "chg=off")

    device_model = str(data.get("device") or data.get("model") or "Android")[:48]
    payload: dict[str, Any] = {
        "raw_event": raw_event_clean[:48],
        "device": device_model,
    }
    if battery is not None:
        payload["battery"] = battery
    if charging is not None:
        payload["charging"] = charging
    if client_ip and not client_ip.startswith("127."):
        payload["client_ip"] = client_ip

    return {
        "ts": ts,
        "source": "phone",
        "kind": kind,
        "detail": " ".join(detail_parts)[:120],
        "payload": payload,
    }
