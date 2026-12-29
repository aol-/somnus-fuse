"""Configuration and secret token management for Somnus Fuse."""

from __future__ import annotations

import json
import os
import secrets
import socket
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "host": "0.0.0.0",
    "port": 8940,
    "poll_seconds": 30,
    "target_sleep_hours": 8.0,
    "target_bedtime": "00:30",
    "target_wake": "08:30",
    "day_boundary_hour": 16,
    "min_sleep_gap_minutes": 180,
    "max_untracked_gap_hours": 14.5,
    "desktop_notifications": True,
    "discord_webhook_url": "",
    "phone_lan_ip": "",
    "privacy_strip_titles": True,
    "lan_trust_setup": True,
    "aranet4_ble_enabled": True,
    "api_token": "",
    "pairing_key": "",
}

UNAMBIGUOUS_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_pairing_code(length: int = 8) -> str:
    return "".join(secrets.choice(UNAMBIGUOUS_ALPHABET) for _ in range(length))


def get_config_dir() -> Path:
    override = os.environ.get("SOMNUS_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".config")
    return base / "somnus-fuse"


def get_data_dir() -> Path:
    override = os.environ.get("SOMNUS_DATA_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".local" / "share")
    return base / "somnus-fuse"


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    cfg_dir = ensure_private_dir(get_config_dir())
    path = config_path or (cfg_dir / "config.json")
    cfg = dict(DEFAULT_CONFIG)

    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except (OSError, json.JSONDecodeError):
            pass

    changed = False
    if not cfg.get("api_token"):
        cfg["api_token"] = secrets.token_urlsafe(32)
        changed = True
    if not cfg.get("pairing_key"):
        cfg["pairing_key"] = generate_pairing_code(8)
        changed = True

    # Environment variable overrides (never written back to disk automatically)
    if changed or not path.exists():
        save_config(cfg, path)

    runtime_cfg = dict(cfg)
    if os.environ.get("SOMNUS_HOST"):
        runtime_cfg["host"] = os.environ["SOMNUS_HOST"]
    if os.environ.get("SOMNUS_PORT"):
        try:
            runtime_cfg["port"] = int(os.environ["SOMNUS_PORT"])
        except ValueError:
            pass
    if os.environ.get("SOMNUS_DISCORD_WEBHOOK"):
        runtime_cfg["discord_webhook_url"] = os.environ["SOMNUS_DISCORD_WEBHOOK"]
    if os.environ.get("SOMNUS_API_TOKEN"):
        runtime_cfg["api_token"] = os.environ["SOMNUS_API_TOKEN"]

    return runtime_cfg


def save_config(cfg: dict[str, Any], config_path: Path | None = None) -> Path:
    cfg_dir = ensure_private_dir(get_config_dir())
    path = config_path or (cfg_dir / "config.json")
    ensure_private_dir(path.parent)
    tmp = path.with_suffix(".json.tmp")
    persisted = {k: cfg[k] for k in DEFAULT_CONFIG if k in cfg}
    tmp.write_text(json.dumps(persisted, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    return path


def detect_lan_ip() -> str:
    override = os.environ.get("SOMNUS_PUBLIC_HOST")
    if override:
        return override.strip()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    return "127.0.0.1"
