"""Threaded HTTP server & background passive telemetry loop for Somnus Fuse."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import hmac
import html
import ipaddress
import json
import math
from pathlib import Path
import re
import struct
import threading
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from . import __version__
from .analyzer import analyze_sleep_history, downsample_env_series, render_markdown_report
from .android_templates import build_pwa_manifest, build_tasker_profile_xml, build_termux_agent_script
from .aranet4 import Aranet4Monitor, compute_microclimate_score, parse_aranet4_csv
from .collectors import LivePCMonitor, normalize_phone_webhook, probe_pc_live_state
from .config import detect_lan_ip, save_config
from .db import SomnusDB
from .notifier import PairingNotifier
from .web_ui import ICON_SVG, render_dashboard_html, render_setup_html


_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _is_valid_hhmm(val: Any) -> bool:
    return isinstance(val, str) and bool(_HHMM_RE.fullmatch(val.strip()))


def _parse_int_param(query: dict[str, list[str]], key: str, default: int, lo: int, hi: int) -> int:
    raw = (query.get(key) or [None])[0]
    if raw is None or str(raw).strip() == "":
        return default
    try:
        val = int(str(raw).strip())
    except ValueError:
        return default
    return max(lo, min(hi, val))


def _parse_finite_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _parse_int_value(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return int(round(f))


def _is_loopback(ip: str) -> bool:
    if ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        return True
    try:
        addr = ipaddress.ip_address(ip)
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        return addr.is_loopback
    except ValueError:
        return False


def _is_private_lan(ip: str) -> bool:
    if _is_loopback(ip):
        return True
    try:
        addr = ipaddress.ip_address(ip)
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        return bool(addr.is_private or addr.is_link_local)
    except ValueError:
        return False


def _normalize_ambiguous_key(s: str) -> str:
    """Fold easily confused characters (l/I/1 and o/O/0) so manual mobile typing still matches."""
    return (
        s.strip()
        .replace("l", "1")
        .upper()
        .replace("I", "1")
        .replace("O", "0")
    )


def compute_totp_code(secret_bytes: bytes, step: int) -> str:
    """Compute a 6-digit RFC-6238 HMAC-SHA1 TOTP code for a 30-second counter step."""
    msg = struct.pack(">Q", int(step))
    digest = hmac.new(secret_bytes, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{binary % 1_000_000:06d}"


def verify_totp_code(secret_hex: str, provided_code: str, now_ts: int | None = None) -> bool:
    """Verify a 6-digit TOTP code across [-1, 0, +1] 30-second drift windows."""
    clean_hex = (secret_hex or "").strip()
    clean_code = (provided_code or "").strip().replace(" ", "")
    if not clean_hex or len(clean_code) != 6 or not clean_code.isdigit():
        return False
    try:
        key_bytes = bytes.fromhex(clean_hex)
    except ValueError:
        return False
    if not key_bytes:
        return False
    ts = int(now_ts if now_ts is not None else time.time())
    cur_step = ts // 30
    for offset in (0, -1, 1):
        expected = compute_totp_code(key_bytes, cur_step + offset)
        if hmac.compare_digest(expected, clean_code):
            return True
    return False


def mint_web_session_token(api_token: str, ttl_sec: int = 30 * 86400, now_ts: int | None = None) -> str:
    """Create a stateless HMAC-SHA256 signed web session token (`ws1.<exp>.<sig>`)."""
    exp = int(now_ts if now_ts is not None else time.time()) + max(60, int(ttl_sec))
    payload = f"ws1.{exp}"
    key = f"somnus-web-session:{api_token}".encode("utf-8")
    sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_web_session_token(api_token: str, session_token: str, now_ts: int | None = None) -> bool:
    """Validate an HMAC-SHA256 web session token and check expiration."""
    if not api_token or not session_token:
        return False
    parts = session_token.strip().split(".")
    if len(parts) != 3 or parts[0] != "ws1":
        return False
    try:
        exp = int(parts[1])
    except ValueError:
        return False
    now_epoch = int(now_ts if now_ts is not None else time.time())
    if exp < now_epoch:
        return False
    payload = f"ws1.{exp}"
    key = f"somnus-web-session:{api_token}".encode("utf-8")
    expected_sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_sig, parts[2])


class SomnusDaemon:
    def __init__(self, db: SomnusDB, cfg: dict[str, Any]) -> None:
        self.db = db
        self.cfg = cfg
        self.pc_monitor = LivePCMonitor(db)
        self.aranet_monitor = Aranet4Monitor(db, preferred_device=str(cfg.get("aranet4_device") or ""))
        self._stop_event = threading.Event()
        self.last_pc_probe: dict[str, Any] = {}
        self.notifier = PairingNotifier(db, cfg, self.setup_url_with_key)
        self._auth_lock = threading.Lock()
        self._failed_auth_by_ip: dict[str, list[float]] = {}

    def resolve_aranet_device(self, query: dict[str, list[str]] | None = None) -> str | None:
        q_dev = ((query or {}).get("device") or [""])[0].strip()[:48]
        pref = q_dev or str(self.cfg.get("aranet4_device") or "").strip()[:48]
        return self.db.resolve_primary_env_device(pref or None)

    @property
    def lan_ip(self) -> str:
        return detect_lan_ip()

    @property
    def lan_base_url(self) -> str:
        port = int(self.cfg.get("port", 8940))
        return f"http://{self.lan_ip}:{port}"

    @property
    def setup_url_with_key(self) -> str:
        return f"{self.lan_base_url}/setup?k={self.cfg['pairing_key']}"

    def resolve_base_url(self, host_header: str | None = None) -> str:
        if host_header:
            h = host_header.strip()
            if h and not h.startswith("127.") and not h.startswith("localhost") and not h.startswith("[::1]"):
                return f"http://{h}"
        return self.lan_base_url

    def check_token(self, provided: str | None) -> bool:
        expected = str(self.cfg.get("api_token") or "")
        if not expected or not provided:
            return False
        clean = provided.strip()
        if clean.startswith("ws1."):
            return verify_web_session_token(expected, clean)
        return hmac.compare_digest(expected, clean)

    def check_totp_or_token(self, code_or_token: str | None, client_key: str = "") -> tuple[bool, str]:
        """Verify 6-digit TOTP code (or full API token) with per-IP brute-force rate limiting."""
        now_m = time.monotonic()
        with self._auth_lock:
            recent = [t for t in self._failed_auth_by_ip.get(client_key, []) if (now_m - t) < 60.0]
            self._failed_auth_by_ip[client_key] = recent
            if len(recent) >= 6:
                return False, "rate_limited_wait_60s"

        raw = (code_or_token or "").strip()
        totp_hex = str(self.cfg.get("totp_secret_hex") or "").strip()
        ok = False
        if totp_hex and verify_totp_code(totp_hex, raw):
            ok = True
        elif self.check_token(raw):
            ok = True

        if ok:
            with self._auth_lock:
                self._failed_auth_by_ip.pop(client_key, None)
            return True, ""

        with self._auth_lock:
            self._failed_auth_by_ip.setdefault(client_key, []).append(now_m)
        return False, "invalid_code"

    def check_pairing_key(self, provided: str | None) -> bool:
        expected = str(self.cfg.get("pairing_key") or "")
        if not expected or not provided:
            return False
        if hmac.compare_digest(expected, provided.strip()):
            return True
        return hmac.compare_digest(_normalize_ambiguous_key(expected), _normalize_ambiguous_key(provided))

    def start_background_loop(self) -> threading.Thread:
        def _loop() -> None:
            poll_sec = max(5, int(self.cfg.get("poll_seconds", 30)))
            while not self._stop_event.is_set():
                try:
                    self.last_pc_probe = self.pc_monitor.step()
                    self.notifier.check_daily_unpaired_reminder()
                except Exception:
                    pass
                if bool(self.cfg.get("aranet4_ble_enabled", True)):
                    try:
                        self.aranet_monitor.step()
                    except Exception:
                        pass
                self._stop_event.wait(poll_sec)

        t = threading.Thread(target=_loop, name="somnus-pc-poller", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self._stop_event.set()


def make_handler(daemon: SomnusDaemon) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"SomnusFuse/{__version__}"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _client_ip(self) -> str:
            return str(self.client_address[0]) if self.client_address else ""

        def _is_proxied_remote(self) -> bool:
            return bool(
                self.headers.get("CF-Connecting-IP")
                or self.headers.get("Cf-Ray")
                or self.headers.get("X-Forwarded-For")
                or self.headers.get("X-Forwarded-Host")
                or self.headers.get("X-Forwarded-Proto")
            )

        def _effective_client_ip(self) -> str:
            cf_ip = (self.headers.get("CF-Connecting-IP") or "").strip()
            if cf_ip:
                return cf_ip
            xff = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if xff:
                return xff
            return self._client_ip()

        def _is_direct_loopback(self) -> bool:
            return (not self._is_proxied_remote()) and _is_loopback(self._client_ip())

        def _is_direct_private_lan(self) -> bool:
            return (not self._is_proxied_remote()) and _is_private_lan(self._client_ip())

        def _extract_token(self, query: dict[str, list[str]]) -> str:
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                return auth[7:].strip()
            if self.headers.get("X-Somnus-Token"):
                return str(self.headers["X-Somnus-Token"]).strip()
            if "token" in query and query["token"]:
                return query["token"][0].strip()
            return ""

        def _is_authorized_write(self, query: dict[str, list[str]]) -> bool:
            if self._is_direct_loopback():
                return True
            tok = self._extract_token(query)
            return daemon.check_token(tok)

        def _is_authorized_read(self, query: dict[str, list[str]]) -> bool:
            if self._is_authorized_write(query):
                return True
            return bool(daemon.cfg.get("public_read_portal", False))

        def _is_authorized_setup(self, query: dict[str, list[str]]) -> bool:
            if self._is_direct_loopback():
                return True
            if self._is_authorized_write(query):
                return True
            if bool(daemon.cfg.get("lan_trust_setup", True)) and self._is_direct_private_lan():
                return True
            k = query.get("k", [""])[0]
            return daemon.check_pairing_key(k)

        def _render_pairing_prompt_html(self) -> str:
            return (
                "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1.0'>"
                "<title>Somnus Fuse — Enter Pairing Key</title></head>"
                "<body style='background:#060b14;color:#e6eefc;font-family:system-ui,sans-serif;padding:28px;'>"
                "<div style='max-width:420px;margin:40px auto;background:#0e182a;border:1px solid #1e3558;border-radius:12px;padding:22px;'>"
                "<h2 style='margin:0 0 10px;color:#38bdf8;'>Somnus Fuse — Android Pairing</h2>"
                "<p style='font-size:0.9rem;color:#8ca4c8;margin:0 0 14px;'>Enter the pairing key shown on your desktop (<code>somnus-fuse pair-url</code> or <code>http://127.0.0.1:8940/setup</code>):</p>"
                "<form method='GET' action='/setup' style='display:flex;gap:8px;'>"
                "<input name='k' placeholder='Pairing key' required style='flex:1;padding:9px 11px;border-radius:8px;border:1px solid #2d4c7c;background:#09111f;color:#fff;font-family:monospace;'>"
                "<button type='submit' style='padding:9px 15px;border-radius:8px;border:1px solid #38bdf8;background:#132a46;color:#38bdf8;font-weight:700;cursor:pointer;'>Unlock</button>"
                "</form></div></body></html>"
            )

        def _send_json(self, code: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if getattr(self, "command", "GET") != "HEAD":
                self.wfile.write(raw)

        def _send_text(self, code: int, body: str, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
            raw = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for hk, hv in extra_headers.items():
                    self.send_header(hk, hv)
            self.end_headers()
            if getattr(self, "command", "GET") != "HEAD":
                self.wfile.write(raw)

        def _send_bytes(self, code: int, raw: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for hk, hv in extra_headers.items():
                    self.send_header(hk, hv)
            self.end_headers()
            if getattr(self, "command", "GET") != "HEAD":
                self.wfile.write(raw)

        def do_HEAD(self) -> None:
            self.do_GET()

        def _read_raw_body(self, max_bytes: int = 8_388_608) -> bytes:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return b""
            if length <= 0 or length > max_bytes:
                return b""
            return self.rfile.read(length)

        def _read_json_body(self) -> tuple[dict[str, Any], bool]:
            """Return (parsed_dict, ok). Empty body yields ({}, True); invalid/non-object JSON yields ({}, False)."""
            raw_len_hdr = self.headers.get("Content-Length")
            if raw_len_hdr is not None and raw_len_hdr.strip() != "":
                try:
                    decl_len = int(raw_len_hdr)
                except ValueError:
                    return {}, False
                if decl_len < 0 or decl_len > 524_288:
                    return {}, False
                if decl_len == 0:
                    return {}, True
                raw = self.rfile.read(decl_len)
            else:
                return {}, True
            if not raw or not raw.strip():
                return {}, True
            try:
                parsed = json.loads(raw.decode("utf-8"))
                if isinstance(parsed, dict):
                    return parsed, True
                return {}, False
            except (UnicodeDecodeError, json.JSONDecodeError):
                return {}, False

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)

            if path == "/api/v1/health":
                self._send_json(HTTPStatus.OK, {"ok": True, "version": __version__, "ts": int(time.time())})
                return

            if path == "/api/v1/auth-check":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "authenticated": self._is_authorized_read(query),
                        "write_authorized": self._is_authorized_write(query),
                        "public_read": bool(daemon.cfg.get("public_read_portal", False)),
                        "totp_enabled": bool(str(daemon.cfg.get("totp_secret_hex") or "").strip()),
                        "remote": self._is_proxied_remote(),
                    },
                )
                return

            if path == "/icon.svg":
                self._send_text(HTTPStatus.OK, ICON_SVG, "image/svg+xml")
                return

            if path == "/manifest.webmanifest":
                tok = self._extract_token(query)
                manifest = build_pwa_manifest(tok if daemon.check_token(tok) else "")
                self._send_text(HTTPStatus.OK, manifest, "application/manifest+json")
                return

            # Allow GET webhook pings for MacroDroid / Tasker / HTTP Shortcuts convenience
            if path == "/api/v1/phone/ping":
                self._handle_phone_ingest(query, {})
                return

            if path == "/api/v1/auto-pair":
                if not self._is_authorized_setup(query):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                    return
                req_base = daemon.resolve_base_url(self.headers.get("Host"))
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "version": __version__,
                        "server_url": req_base,
                        "api_token": str(daemon.cfg["api_token"]),
                    },
                )
                return

            if path == "/pair":
                if not self._is_authorized_setup(query):
                    self._send_text(HTTPStatus.UNAUTHORIZED, self._render_pairing_prompt_html(), "text/html; charset=utf-8")
                    return
                req_base = daemon.resolve_base_url(self.headers.get("Host"))
                deep = f"somnusfuse://pair?server={quote(req_base, safe='')}&token={quote(str(daemon.cfg['api_token']), safe='')}"
                self.send_response(HTTPStatus.FOUND)
                self.send_header("Location", deep)
                self.end_headers()
                return

            if path in ("/apk", "/setup/somnus-fuse.apk"):
                if not self._is_authorized_setup(query):
                    self._send_text(HTTPStatus.UNAUTHORIZED, self._render_pairing_prompt_html(), "text/html; charset=utf-8")
                    return
                apk_candidates = [
                    Path(__file__).resolve().parent.parent / "somnus-fuse.apk",
                    Path(__file__).resolve().parent.parent / "dist" / f"somnus-fuse-v{__version__}.apk",
                    Path.home() / ".local" / "share" / "somnus-fuse-app" / "somnus-fuse.apk",
                ]
                apk_file = next((p for p in apk_candidates if p.is_file()), None)
                if apk_file is not None:
                    self._send_bytes(
                        HTTPStatus.OK,
                        apk_file.read_bytes(),
                        "application/vnd.android.package-archive",
                        {"Content-Disposition": f'attachment; filename="somnus-fuse-v{__version__}.apk"'},
                    )
                    return
                gh_release_apk = f"https://github.com/aol-/somnus-fuse/releases/download/v{__version__}/somnus-fuse-v{__version__}.apk"
                self.send_response(HTTPStatus.FOUND)
                self.send_header("Location", gh_release_apk)
                self.end_headers()
                return

            if path == "/setup":
                if not self._is_authorized_setup(query):
                    self._send_text(HTTPStatus.UNAUTHORIZED, self._render_pairing_prompt_html(), "text/html; charset=utf-8")
                    return
                paired = bool(daemon.db.get_meta("phone_paired_at"))
                req_base = daemon.resolve_base_url(self.headers.get("Host"))
                setup_link = f"{req_base}/setup?k={daemon.cfg['pairing_key']}"
                body = render_setup_html(
                    lan_base_url=req_base,
                    setup_url_with_key=setup_link,
                    api_token=str(daemon.cfg["api_token"]),
                    phone_paired=paired,
                )
                self._send_text(HTTPStatus.OK, body, "text/html; charset=utf-8")
                return

            if path == "/setup/somnus-fuse.prf.xml":
                if not self._is_authorized_setup(query):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                    return
                req_base = daemon.resolve_base_url(self.headers.get("Host"))
                xml_body = build_tasker_profile_xml(req_base, str(daemon.cfg["api_token"]))
                self._send_text(
                    HTTPStatus.OK,
                    xml_body,
                    "application/xml; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="somnus-fuse.prf.xml"'},
                )
                return

            if path == "/setup/somnus-termux.sh":
                if not self._is_authorized_setup(query):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                    return
                req_base = daemon.resolve_base_url(self.headers.get("Host"))
                sh_body = build_termux_agent_script(req_base, str(daemon.cfg["api_token"]))
                self._send_text(
                    HTTPStatus.OK,
                    sh_body,
                    "text/x-shellscript; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="somnus-termux.sh"'},
                )
                return

            if not self._is_authorized_read(query):
                # Redirect private LAN browser visits on "/" directly to "/setup" instead of raw JSON 401
                accept = (self.headers.get("Accept") or "").lower()
                if path == "/" and ("text/html" in accept or "*/*" in accept):
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/setup")
                    self.end_headers()
                    return
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"ok": False, "error": "unauthorized_open_via_qr_setup_link"},
                )
                return

            if path == "/":
                setup_href = "/setup" if self._is_direct_loopback() else f"/setup?token={daemon.cfg['api_token']}"
                tok_hint = "" if self._is_direct_loopback() else self._extract_token(query)
                paired_now = bool(daemon.db.get_meta("phone_paired_at"))
                html_doc = render_dashboard_html(
                    api_token_hint=tok_hint,
                    lan_setup_url=setup_href,
                    phone_paired=paired_now,
                )
                self._send_text(HTTPStatus.OK, html_doc, "text/html; charset=utf-8")
                return

            if path == "/api/v1/status":
                paired_at = daemon.db.get_meta("phone_paired_at")
                last_ph_at = daemon.db.get_meta("last_phone_event_at")
                last_summary_raw = daemon.db.get_meta("last_phone_summary_json")
                try:
                    last_summary = json.loads(last_summary_raw) if last_summary_raw else None
                except json.JSONDecodeError:
                    last_summary = None
                pc_live = daemon.last_pc_probe or probe_pc_live_state()
                recent = daemon.db.query_events(limit=20, descending=True)
                counts = daemon.db.event_counts()
                counts["epochs"] = daemon.db.epoch_count()
                counts["env_readings"] = daemon.db.env_count()
                env_devices = daemon.db.list_env_devices()
                selected_dev = daemon.resolve_aranet_device(query)
                latest_env = daemon.db.get_latest_env_reading(device_name=selected_dev)
                if latest_env is not None:
                    latest_env = dict(latest_env)
                    latest_env["microclimate_score"] = compute_microclimate_score(
                        int(latest_env["co2_ppm"]),
                        float(latest_env["temp_f"]),
                        int(latest_env["humidity_pct"]),
                    )
                aranet_seen = daemon.db.get_meta("aranet4_last_seen_at")
                is_remote = self._is_proxied_remote()
                if is_remote:
                    if isinstance(last_summary, dict) and isinstance(last_summary.get("payload"), dict):
                        last_summary = dict(last_summary)
                        last_summary["payload"] = {
                            k: v for k, v in last_summary["payload"].items() if k != "client_ip"
                        }
                    clean_recent = []
                    for ev in recent:
                        ev_copy = dict(ev)
                        if isinstance(ev_copy.get("payload"), dict) and "client_ip" in ev_copy["payload"]:
                            ev_copy["payload"] = {
                                k: v for k, v in ev_copy["payload"].items() if k != "client_ip"
                            }
                        clean_recent.append(ev_copy)
                    recent = clean_recent
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "version": __version__,
                        "lan_base_url": "" if is_remote else daemon.lan_base_url,
                        "setup_url": "" if is_remote else (daemon.setup_url_with_key if self._is_direct_loopback() else "/setup"),
                        "pc_live": pc_live,
                        "phone": {
                            "paired": bool(paired_at),
                            "paired_at": int(paired_at) if paired_at else None,
                            "last_event_at": int(last_ph_at) if last_ph_at else None,
                            "last_summary": last_summary,
                            "biometric_epochs": counts["epochs"],
                        },
                        "aranet4": {
                            "connected": latest_env is not None,
                            "last_seen_at": int(aranet_seen) if aranet_seen else None,
                            "total_readings": daemon.db.env_count(device_name=selected_dev) if selected_dev else counts["env_readings"],
                            "total_readings_all": counts["env_readings"],
                            "selected_device": selected_dev or "",
                            "configured_device": str(daemon.cfg.get("aranet4_device") or ""),
                            "devices": env_devices,
                            "latest": latest_env,
                        },
                        "counts": counts,
                        "recent_events": recent,
                    },
                )
                return

            if path == "/api/v1/aranet/history":
                hours = _parse_int_param(query, "hours", 72, 1, 720)
                now_ts = int(time.time())
                env_devices = daemon.db.list_env_devices()
                selected_dev = daemon.resolve_aranet_device(query)
                raw_rows = daemon.db.query_env_readings(now_ts - hours * 3600, now_ts + 60, device_name=selected_dev)
                latest_env = daemon.db.get_latest_env_reading(device_name=selected_dev)
                if latest_env is not None:
                    latest_env = dict(latest_env)
                    latest_env["microclimate_score"] = compute_microclimate_score(
                        int(latest_env["co2_ppm"]),
                        float(latest_env["temp_f"]),
                        int(latest_env["humidity_pct"]),
                    )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "hours": hours,
                        "selected_device": selected_dev or "",
                        "configured_device": str(daemon.cfg.get("aranet4_device") or ""),
                        "devices": env_devices,
                        "aranet4": {
                            "selected_device": selected_dev or "",
                            "devices": env_devices,
                        },
                        "total_in_window": len(raw_rows),
                        "total_stored": daemon.db.env_count(device_name=selected_dev) if selected_dev else daemon.db.env_count(),
                        "total_stored_all": daemon.db.env_count(),
                        "latest": latest_env,
                        "series": downsample_env_series(raw_rows, max_points=320),
                    },
                )
                return

            if path == "/api/v1/aranet/scan":
                if not self._is_authorized_write(query):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                    return
                found = daemon.aranet_monitor.step(force=True)
                selected_dev = daemon.resolve_aranet_device(query)
                latest_env = daemon.db.get_latest_env_reading(device_name=selected_dev)
                if latest_env is not None:
                    latest_env = dict(latest_env)
                    latest_env["microclimate_score"] = compute_microclimate_score(
                        int(latest_env["co2_ppm"]),
                        float(latest_env["temp_f"]),
                        int(latest_env["humidity_pct"]),
                    )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "found": len(found),
                        "selected_device": selected_dev or "",
                        "devices": daemon.db.list_env_devices(),
                        "latest": latest_env,
                    },
                )
                return

            if path == "/api/v1/report":
                days = _parse_int_param(query, "days", 30, 1, 180)
                q_dev = (query.get("device") or [""])[0].strip()[:48]
                rep_cfg = dict(daemon.cfg, aranet4_device=q_dev) if q_dev else daemon.cfg
                report = analyze_sleep_history(daemon.db, rep_cfg, days=days)
                self._send_json(HTTPStatus.OK, report)
                return

            if path == "/api/v1/report.md":
                days = _parse_int_param(query, "days", 30, 1, 180)
                q_dev = (query.get("device") or [""])[0].strip()[:48]
                rep_cfg = dict(daemon.cfg, aranet4_device=q_dev) if q_dev else daemon.cfg
                report = analyze_sleep_history(daemon.db, rep_cfg, days=days)
                md = render_markdown_report(report)
                self._send_text(
                    HTTPStatus.OK,
                    md,
                    "text/markdown; charset=utf-8",
                    {"Content-Disposition": 'inline; filename="somnus-sleep-report.md"'},
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)

            if path == "/api/v1/aranet/import":
                if not self._is_authorized_write(query):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                    return
                raw_body = self._read_raw_body(max_bytes=8_388_608)
                if not raw_body:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "empty_or_oversized_body"})
                    return
                text = raw_body.decode("utf-8", errors="replace")
                dev_name = str(daemon.db.get_meta("aranet4_device_name") or "Aranet4")
                ctype = (self.headers.get("Content-Type") or "").lower()
                stripped = text.lstrip()
                if "application/json" in ctype or stripped.startswith("{") or stripped.startswith("["):
                    try:
                        j = json.loads(text)
                    except json.JSONDecodeError:
                        if "application/json" in ctype:
                            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_json"})
                            return
                        j = None
                    if j is not None:
                        if not isinstance(j, dict):
                            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_json"})
                            return
                        csv_text = str(j.get("csv") or "")
                        if j.get("device_name"):
                            dev_name = str(j["device_name"])[:48]
                    else:
                        csv_text = text
                else:
                    csv_text = text
                rows = parse_aranet4_csv(csv_text, device_name=dev_name)
                imported = daemon.db.upsert_env_readings(rows)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "parsed": len(rows),
                        "imported": imported,
                        "total_stored": daemon.db.env_count(),
                    },
                )
                return

            body, json_ok = self._read_json_body()
            if not json_ok:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_json"})
                return

            if path == "/api/v1/web-auth":
                code = str(body.get("code") or body.get("token") or "").strip()
                ok, err = daemon.check_totp_or_token(code, client_key=self._effective_client_ip())
                if not ok:
                    status = HTTPStatus.TOO_MANY_REQUESTS if "rate_limited" in err else HTTPStatus.UNAUTHORIZED
                    self._send_json(status, {"ok": False, "error": err})
                    return
                sess = mint_web_session_token(str(daemon.cfg["api_token"]), ttl_sec=30 * 86400)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "session_token": sess,
                        "expires_in": 30 * 86400,
                    },
                )
                return

            if path in ("/api/v1/phone/event", "/api/v1/phone/ping", "/api/v1/phone/webhook"):
                self._handle_phone_ingest(query, body)
                return

            if path == "/api/v1/phone/epochs":
                self._handle_phone_epochs(query, body)
                return

            if path == "/api/v1/aranet/reading":
                self._handle_aranet_reading(query, body)
                return

            if not self._is_authorized_write(query):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                return

            if path == "/api/v1/aranet/scan":
                if not self._is_authorized_write(query):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                    return
                found = daemon.aranet_monitor.step(force=True)
                selected_dev = daemon.resolve_aranet_device(query)
                latest_env = daemon.db.get_latest_env_reading(device_name=selected_dev)
                if latest_env is not None:
                    latest_env = dict(latest_env)
                    latest_env["microclimate_score"] = compute_microclimate_score(
                        int(latest_env["co2_ppm"]),
                        float(latest_env["temp_f"]),
                        int(latest_env["humidity_pct"]),
                    )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "found": len(found),
                        "selected_device": selected_dev or "",
                        "devices": daemon.db.list_env_devices(),
                        "latest": latest_env,
                    },
                )
                return

            if path == "/api/v1/notes":
                night_date = str(body.get("night_date") or "").strip()
                if len(night_date) != 10:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_night_date"})
                    return
                try:
                    date.fromisoformat(night_date)
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_night_date"})
                    return
                q_rating_raw = body.get("quality_rating")
                q_rating_val: int | None = None
                if q_rating_raw is not None and q_rating_raw != "":
                    q_rating_val = _parse_int_value(q_rating_raw)
                    if q_rating_val is None:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_quality_rating"})
                        return
                m_sleep_arg: int | None = -1
                if "manual_sleep_minutes" in body:
                    ms_val = body.get("manual_sleep_minutes")
                    if ms_val is None or ms_val == "":
                        m_sleep_arg = None
                    else:
                        parsed_ms = _parse_int_value(ms_val)
                        if parsed_ms is None:
                            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_manual_sleep_minutes"})
                            return
                        m_sleep_arg = parsed_ms
                elif "manual_sleep_hours" in body:
                    mh_val = body.get("manual_sleep_hours")
                    if mh_val is None or mh_val == "":
                        m_sleep_arg = None
                    else:
                        parsed_mh = _parse_finite_float(mh_val)
                        if parsed_mh is None:
                            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_manual_sleep_hours"})
                            return
                        m_sleep_arg = int(round(parsed_mh * 60.0))
                tags = body.get("tags") if isinstance(body.get("tags"), list) else None
                notes = str(body.get("notes") or "")
                saved = daemon.db.upsert_night_note(
                    night_date=night_date,
                    quality_rating=q_rating_val,
                    manual_sleep_minutes=m_sleep_arg,
                    tags=[str(t)[:32] for t in tags] if tags is not None else None,
                    notes=notes,
                )
                self._send_json(HTTPStatus.OK, {"ok": True, "note": saved})
                return

            if path == "/api/v1/settings":
                if "target_sleep_hours" in body:
                    tsh = _parse_finite_float(body["target_sleep_hours"])
                    if tsh is None:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_target_sleep_hours"})
                        return
                    daemon.cfg["target_sleep_hours"] = max(4.0, min(12.0, tsh))
                if "target_bedtime" in body:
                    if not _is_valid_hhmm(body["target_bedtime"]):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_target_bedtime"})
                        return
                    daemon.cfg["target_bedtime"] = str(body["target_bedtime"]).strip()
                if "target_wake" in body:
                    if not _is_valid_hhmm(body["target_wake"]):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_target_wake"})
                        return
                    daemon.cfg["target_wake"] = str(body["target_wake"]).strip()
                if "aranet4_device" in body:
                    raw_ar_dev = body["aranet4_device"]
                    if raw_ar_dev is not None and not isinstance(raw_ar_dev, str):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_aranet4_device"})
                        return
                    clean_ar_dev = (raw_ar_dev or "").strip()[:48]
                    daemon.cfg["aranet4_device"] = clean_ar_dev
                    daemon.aranet_monitor.preferred_device = clean_ar_dev
                    if clean_ar_dev:
                        daemon.db.set_meta("aranet4_primary_device", clean_ar_dev)
                    else:
                        daemon.db.set_meta("aranet4_primary_device", "")
                save_config(daemon.cfg)
                self._send_json(HTTPStatus.OK, {"ok": True, "config": {
                    "target_sleep_hours": daemon.cfg["target_sleep_hours"],
                    "target_bedtime": daemon.cfg["target_bedtime"],
                    "target_wake": daemon.cfg["target_wake"],
                    "aranet4_device": daemon.cfg.get("aranet4_device", ""),
                    "selected_aranet4_device": daemon.resolve_aranet_device() or "",
                }})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})

        def _handle_phone_ingest(self, query: dict[str, list[str]], body: dict[str, Any]) -> None:
            tok = self._extract_token(query) or str(body.get("token") or "")
            if not (self._is_direct_loopback() or daemon.check_token(tok)):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "invalid_token"})
                return

            flat_q = {k: v[0] for k, v in query.items() if v and k != "token"}
            norm = normalize_phone_webhook(body, flat_q, client_ip=self._effective_client_ip())
            inserted = daemon.db.insert_event(
                ts=norm["ts"],
                source="phone",
                kind=norm["kind"],
                detail=norm["detail"],
                payload=norm["payload"],
                dedup_window_sec=2,
            )
            daemon.notifier.on_phone_event_received(norm)

            if self._is_direct_private_lan() and not self._is_direct_loopback() and not daemon.cfg.get("phone_lan_ip"):
                daemon.cfg["phone_lan_ip"] = self._client_ip()
                save_config(daemon.cfg)

            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "inserted": inserted,
                    "kind": norm["kind"],
                    "ts": norm["ts"],
                },
            )

        def _handle_phone_epochs(self, query: dict[str, list[str]], body: dict[str, Any]) -> None:
            tok = self._extract_token(query) or str(body.get("token") or "")
            if not (self._is_direct_loopback() or daemon.check_token(tok)):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "invalid_token"})
                return
            raw_epochs = body.get("epochs")
            if isinstance(raw_epochs, list):
                items = [x for x in raw_epochs if isinstance(x, dict)]
            elif isinstance(body, dict) and ("minute_ts" in body or "ts" in body):
                items = [body]
            else:
                items = []
            capped_items = items[:1440]
            upserted = daemon.db.upsert_minute_epochs(capped_items)
            now_ts = int(time.time())
            total_coughs = 0
            for x in capped_items:
                c_val = _parse_int_value(x.get("cough_count"))
                if c_val is not None and c_val > 0:
                    total_coughs += min(300, c_val)
            daemon.notifier.on_phone_event_received(
                {
                    "ts": now_ts,
                    "kind": "phone_biometric_epoch",
                    "detail": f"{upserted}m epochs • {total_coughs} coughs",
                    "payload": {"epochs": upserted, "coughs": total_coughs},
                }
            )
            self._send_json(HTTPStatus.OK, {"ok": True, "upserted": upserted})

        def _handle_aranet_reading(self, query: dict[str, list[str]], body: dict[str, Any]) -> None:
            tok = self._extract_token(query) or str(body.get("token") or "")
            if not (self._is_direct_loopback() or daemon.check_token(tok)):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "invalid_token"})
                return
            raw_list = body.get("readings")
            if isinstance(raw_list, list):
                items = [x for x in raw_list if isinstance(x, dict)]
            elif isinstance(body, dict) and "co2_ppm" in body:
                items = [body]
            else:
                items = []
            upserted = daemon.db.upsert_env_readings(items[:2880])
            if upserted > 0:
                daemon.db.set_meta("aranet4_last_seen_at", str(int(time.time())))
            self._send_json(HTTPStatus.OK, {"ok": True, "upserted": upserted})

    return Handler


def run_server(db: SomnusDB, cfg: dict[str, Any]) -> None:
    daemon = SomnusDaemon(db, cfg)
    daemon.start_background_loop()
    host = str(cfg.get("host", "0.0.0.0"))
    port = int(cfg.get("port", 8940))
    httpd = ThreadingHTTPServer((host, port), make_handler(daemon))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        daemon.stop()
        httpd.server_close()
