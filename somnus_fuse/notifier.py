"""Proactive pairing status notifications and confirmation alerts for Somnus Fuse."""

from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from . import __version__
from .collectors import probe_pc_live_state
from .db import SomnusDB


def send_desktop_notification(title: str, body: str) -> bool:
    try:
        proc = subprocess.run(
            ["notify-send", "-a", "Somnus Fuse", "-i", "appointment-soon", title, body],
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def send_discord_webhook(webhook_url: str, content: str) -> bool:
    if not webhook_url or not webhook_url.startswith("https://"):
        return False
    payload = json.dumps({"content": content}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": f"SomnusFuse/{__version__}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError):
        return False


class PairingNotifier:
    """Manages once-daily reminders while Android pairing is uninitiated, and confirmation once paired."""

    def __init__(self, db: SomnusDB, cfg: dict[str, Any], setup_url: str) -> None:
        self.db = db
        self.cfg = cfg
        self.setup_url = setup_url

    def on_phone_event_received(self, event: dict[str, Any]) -> None:
        now = int(time.time())
        was_paired = bool(self.db.get_meta("phone_paired_at"))
        if not was_paired:
            self.db.set_meta("phone_paired_at", str(now))
        self.db.set_meta("last_phone_event_at", str(now))
        self.db.set_meta(
            "last_phone_summary_json",
            json.dumps(
                {
                    "ts": event["ts"],
                    "kind": event["kind"],
                    "detail": event.get("detail", ""),
                    "payload": event.get("payload", {}),
                }
            ),
        )

        # Fire one-time confirmation alert when Android phone pairs for the first time
        if not was_paired and self.db.get_meta("paired_confirm_sent") != "1":
            self.db.set_meta("paired_confirm_sent", "1")
            msg = (
                "Android phone paired! Passive phone + PC circadian sleep fusion is now active "
                f"(first signal: {event['kind']}). Unpaired reminders are now suppressed."
            )
            if self.cfg.get("desktop_notifications", True):
                send_desktop_notification("Somnus Fuse — Android Phone Connected", msg)
            webhook = str(self.cfg.get("discord_webhook_url") or "")
            if webhook:
                send_discord_webhook(webhook, f"✅ **Somnus Fuse:** {msg}")

    def check_daily_unpaired_reminder(self) -> bool:
        """Send at most one reminder per calendar day while Android phone has not yet paired."""
        if self.db.get_meta("phone_paired_at"):
            return False

        now_dt = datetime.now().astimezone()
        today_str = now_dt.date().isoformat()
        if self.db.get_meta("last_reminder_date") == today_str:
            return False

        # Only fire desktop reminder during daytime/evening waking hours when PC displays are awake
        if not (10 <= now_dt.hour <= 22):
            return False
        pc_probe = probe_pc_live_state()
        if pc_probe.get("display_asleep"):
            return False

        msg = (
            f"Android telemetry is not yet linked (PC tracking is active). "
            f"Open {self.setup_url} on your phone Wi-Fi to finish 1-tap webhook pairing."
        )
        sent = False
        if self.cfg.get("desktop_notifications", True):
            sent = send_desktop_notification("Somnus Fuse — Complete Android Phone Link", msg) or sent
        webhook = str(self.cfg.get("discord_webhook_url") or "")
        if webhook:
            sent = send_discord_webhook(webhook, f"⏰ **Somnus Fuse Reminder:** {msg}") or sent

        if sent:
            self.db.set_meta("last_reminder_date", today_str)
        return sent
