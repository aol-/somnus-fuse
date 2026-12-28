"""Threaded HTTP server & background passive telemetry loop for Somnus Fuse."""

from __future__ import annotations

import hmac
import json
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import __version__
from .analyzer import analyze_sleep_history, render_markdown_report
from .android_templates import build_pwa_manifest, build_tasker_profile_xml, build_termux_agent_script
from .collectors import LivePCMonitor, normalize_phone_webhook, probe_pc_live_state
from .config import detect_lan_ip, save_config
from .db import SomnusDB
from .notifier import PairingNotifier
from .web_ui import ICON_SVG, render_dashboard_html, render_setup_html


def _is_loopback(ip: str) -> bool:
    return ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


class SomnusDaemon:
    def __init__(self, db: SomnusDB, cfg: dict[str, Any]) -> None:
        self.db = db
        self.cfg = cfg
        self.lan_ip = detect_lan_ip()
        port = int(cfg.get("port", 8940))
        self.lan_base_url = f"http://{self.lan_ip}:{port}"
        self.setup_url_with_key = f"{self.lan_base_url}/setup?k={cfg['pairing_key']}"
        self.pc_monitor = LivePCMonitor(db)
        self.notifier = PairingNotifier(db, cfg, self.setup_url_with_key)
        self._stop_event = threading.Event()
        self.last_pc_probe: dict[str, Any] = {}

    def check_token(self, provided: str | None) -> bool:
        expected = str(self.cfg.get("api_token") or "")
        if not expected or not provided:
            return False
        return hmac.compare_digest(expected, provided.strip())

    def check_pairing_key(self, provided: str | None) -> bool:
        expected = str(self.cfg.get("pairing_key") or "")
        if not expected or not provided:
            return False
        return hmac.compare_digest(expected, provided.strip())

    def start_background_loop(self) -> threading.Thread:
        def _loop() -> None:
            poll_sec = max(5, int(self.cfg.get("poll_seconds", 30)))
            while not self._stop_event.is_set():
                try:
                    self.last_pc_probe = self.pc_monitor.step()
                    self.notifier.check_daily_unpaired_reminder()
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

        def _extract_token(self, query: dict[str, list[str]]) -> str:
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                return auth[7:].strip()
            if self.headers.get("X-Somnus-Token"):
                return str(self.headers["X-Somnus-Token"]).strip()
            if "token" in query and query["token"]:
                return query["token"][0].strip()
            return ""

        def _is_authorized_read(self, query: dict[str, list[str]]) -> bool:
            if _is_loopback(self._client_ip()):
                return True
            tok = self._extract_token(query)
            return daemon.check_token(tok)

        def _is_authorized_setup(self, query: dict[str, list[str]]) -> bool:
            if _is_loopback(self._client_ip()):
                return True
            if self._is_authorized_read(query):
                return True
            k = query.get("k", [""])[0]
            return daemon.check_pairing_key(k)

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

        def do_HEAD(self) -> None:
            self.do_GET()

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 262_144:
                return {}
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
                return parsed if isinstance(parsed, dict) else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                return {}

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)

            if path == "/api/v1/health":
                self._send_json(HTTPStatus.OK, {"ok": True, "version": __version__, "ts": int(time.time())})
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

            if path == "/setup":
                if not self._is_authorized_setup(query):
                    self._send_json(
                        HTTPStatus.UNAUTHORIZED,
                        {"ok": False, "error": "unauthorized_setup_scan_qr_from_desktop"},
                    )
                    return
                paired = bool(daemon.db.get_meta("phone_paired_at"))
                body = render_setup_html(
                    lan_base_url=daemon.lan_base_url,
                    setup_url_with_key=daemon.setup_url_with_key,
                    api_token=str(daemon.cfg["api_token"]),
                    phone_paired=paired,
                )
                self._send_text(HTTPStatus.OK, body, "text/html; charset=utf-8")
                return

            if path == "/setup/somnus-fuse.prf.xml":
                if not self._is_authorized_setup(query):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                    return
                xml_body = build_tasker_profile_xml(daemon.lan_base_url, str(daemon.cfg["api_token"]))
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
                sh_body = build_termux_agent_script(daemon.lan_base_url, str(daemon.cfg["api_token"]))
                self._send_text(
                    HTTPStatus.OK,
                    sh_body,
                    "text/x-shellscript; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="somnus-termux.sh"'},
                )
                return

            if not self._is_authorized_read(query):
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"ok": False, "error": "unauthorized_open_via_qr_setup_link"},
                )
                return

            if path == "/":
                setup_href = "/setup" if _is_loopback(self._client_ip()) else f"/setup?token={daemon.cfg['api_token']}"
                html_doc = render_dashboard_html(lan_setup_url=setup_href)
                self._send_text(HTTPStatus.OK, html_doc, "text/html; charset=utf-8")
                return

            if path == "/api/v1/status":
                paired_at = daemon.db.get_meta("phone_paired_at")
                last_ph_at = daemon.db.get_meta("last_phone_event_at")
                last_summary_raw = daemon.db.get_meta("last_phone_summary_json")
                last_summary = json.loads(last_summary_raw) if last_summary_raw else None
                pc_live = daemon.last_pc_probe or probe_pc_live_state()
                recent = daemon.db.query_events(limit=20, descending=True)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "version": __version__,
                        "lan_base_url": daemon.lan_base_url,
                        "setup_url": daemon.setup_url_with_key if _is_loopback(self._client_ip()) else "/setup",
                        "pc_live": pc_live,
                        "phone": {
                            "paired": bool(paired_at),
                            "paired_at": int(paired_at) if paired_at else None,
                            "last_event_at": int(last_ph_at) if last_ph_at else None,
                            "last_summary": last_summary,
                        },
                        "counts": daemon.db.event_counts(),
                        "recent_events": recent,
                    },
                )
                return

            if path == "/api/v1/report":
                days = max(1, min(180, int(query.get("days", ["30"])[0] or 30)))
                report = analyze_sleep_history(daemon.db, daemon.cfg, days=days)
                self._send_json(HTTPStatus.OK, report)
                return

            if path == "/api/v1/report.md":
                days = max(1, min(180, int(query.get("days", ["30"])[0] or 30)))
                report = analyze_sleep_history(daemon.db, daemon.cfg, days=days)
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
            body = self._read_json_body()

            if path in ("/api/v1/phone/event", "/api/v1/phone/ping", "/api/v1/phone/webhook"):
                self._handle_phone_ingest(query, body)
                return

            if not self._is_authorized_read(query):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
                return

            if path == "/api/v1/notes":
                night_date = str(body.get("night_date") or "").strip()
                if len(night_date) != 10:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_night_date"})
                    return
                q_rating = body.get("quality_rating")
                tags = body.get("tags") if isinstance(body.get("tags"), list) else None
                notes = str(body.get("notes") or "")
                saved = daemon.db.upsert_night_note(
                    night_date=night_date,
                    quality_rating=int(q_rating) if q_rating is not None else None,
                    tags=[str(t)[:32] for t in tags] if tags is not None else None,
                    notes=notes,
                )
                self._send_json(HTTPStatus.OK, {"ok": True, "note": saved})
                return

            if path == "/api/v1/settings":
                if "target_sleep_hours" in body:
                    daemon.cfg["target_sleep_hours"] = max(4.0, min(12.0, float(body["target_sleep_hours"])))
                if "target_bedtime" in body:
                    daemon.cfg["target_bedtime"] = str(body["target_bedtime"])[:5]
                if "target_wake" in body:
                    daemon.cfg["target_wake"] = str(body["target_wake"])[:5]
                save_config(daemon.cfg)
                self._send_json(HTTPStatus.OK, {"ok": True, "config": {
                    "target_sleep_hours": daemon.cfg["target_sleep_hours"],
                    "target_bedtime": daemon.cfg["target_bedtime"],
                    "target_wake": daemon.cfg["target_wake"],
                }})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})

        def _handle_phone_ingest(self, query: dict[str, list[str]], body: dict[str, Any]) -> None:
            tok = self._extract_token(query) or str(body.get("token") or "")
            if not (_is_loopback(self._client_ip()) or daemon.check_token(tok)):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "invalid_token"})
                return

            flat_q = {k: v[0] for k, v in query.items() if v and k != "token"}
            norm = normalize_phone_webhook(body, flat_q, client_ip=self._client_ip())
            inserted = daemon.db.insert_event(
                ts=norm["ts"],
                source="phone",
                kind=norm["kind"],
                detail=norm["detail"],
                payload=norm["payload"],
                dedup_window_sec=2,
            )
            daemon.notifier.on_phone_event_received(norm)

            if self._client_ip() and not _is_loopback(self._client_ip()) and not daemon.cfg.get("phone_lan_ip"):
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
