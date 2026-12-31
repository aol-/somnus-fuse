"""Configuration and secret token management for Somnus Fuse."""

from __future__ import annotations

import json
import math
import os
import re
import secrets
import socket
import tempfile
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
    "aranet4_device": "",
    "public_read_portal": False,
    "totp_secret_hex": "",
    "api_token": "",
    "pairing_key": "",
}

UNAMBIGUOUS_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _coerce_int_range(val: Any, default: int, lo: int, hi: int) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        iv = int(val) if isinstance(val, int) else int(str(val).strip())
    except (TypeError, ValueError):
        return default
    return iv if lo <= iv <= hi else default


def _coerce_float_range(val: Any, default: float, lo: float, hi: float) -> float:
    if isinstance(val, bool) or val is None:
        return default
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(fv) or not (lo <= fv <= hi):
        return default
    return fv


def _sanitize_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Validate and sanitize numeric/schedule/boolean fields against corrupt config.json entries."""
    out = dict(cfg)
    out["port"] = _coerce_int_range(out.get("port"), int(DEFAULT_CONFIG["port"]), 1, 65535)
    out["poll_seconds"] = _coerce_int_range(out.get("poll_seconds"), int(DEFAULT_CONFIG["poll_seconds"]), 5, 3600)
    out["day_boundary_hour"] = _coerce_int_range(
        out.get("day_boundary_hour"), int(DEFAULT_CONFIG["day_boundary_hour"]), 0, 23
    )
    out["min_sleep_gap_minutes"] = _coerce_int_range(
        out.get("min_sleep_gap_minutes"), int(DEFAULT_CONFIG["min_sleep_gap_minutes"]), 30, 720
    )
    out["target_sleep_hours"] = _coerce_float_range(
        out.get("target_sleep_hours"), float(DEFAULT_CONFIG["target_sleep_hours"]), 4.0, 12.0
    )
    out["max_untracked_gap_hours"] = _coerce_float_range(
        out.get("max_untracked_gap_hours"), float(DEFAULT_CONFIG["max_untracked_gap_hours"]), 6.0, 24.0
    )
    for k in ("target_bedtime", "target_wake"):
        v = out.get(k)
        if not isinstance(v, str) or not _HHMM_RE.fullmatch(v.strip()):
            out[k] = DEFAULT_CONFIG[k]
        else:
            out[k] = v.strip()
    for bk in (
        "desktop_notifications",
        "privacy_strip_titles",
        "lan_trust_setup",
        "aranet4_ble_enabled",
        "public_read_portal",
    ):
        if not isinstance(out.get(bk), bool):
            out[bk] = bool(DEFAULT_CONFIG[bk])
    if not isinstance(out.get("host"), str) or not out["host"].strip():
        out["host"] = str(DEFAULT_CONFIG["host"])
    raw_aranet_dev = out.get("aranet4_device")
    out["aranet4_device"] = raw_aranet_dev.strip()[:48] if isinstance(raw_aranet_dev, str) else ""
    return out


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

    cfg = _sanitize_config(cfg)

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
            env_port = int(os.environ["SOMNUS_PORT"])
            if 1 <= env_port <= 65535:
                runtime_cfg["port"] = env_port
        except ValueError:
            pass
    if os.environ.get("SOMNUS_DISCORD_WEBHOOK"):
        runtime_cfg["discord_webhook_url"] = os.environ["SOMNUS_DISCORD_WEBHOOK"]
    if os.environ.get("SOMNUS_API_TOKEN"):
        runtime_cfg["api_token"] = os.environ["SOMNUS_API_TOKEN"]
    if os.environ.get("SOMNUS_TOTP_HEX"):
        runtime_cfg["totp_secret_hex"] = os.environ["SOMNUS_TOTP_HEX"].strip()
    if os.environ.get("SOMNUS_ARANET4_DEVICE"):
        runtime_cfg["aranet4_device"] = os.environ["SOMNUS_ARANET4_DEVICE"].strip()[:48]
    if os.environ.get("SOMNUS_PUBLIC_READ"):
        runtime_cfg["public_read_portal"] = os.environ["SOMNUS_PUBLIC_READ"].strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )

    return runtime_cfg


def save_config(cfg: dict[str, Any], config_path: Path | None = None) -> Path:
    cfg_dir = ensure_private_dir(get_config_dir())
    path = config_path or (cfg_dir / "config.json")
    ensure_private_dir(path.parent)
    persisted = {k: cfg[k] for k in DEFAULT_CONFIG if k in cfg}
    data = json.dumps(persisted, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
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
