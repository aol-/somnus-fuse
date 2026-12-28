"""Command-line interface for Somnus Fuse."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path

from . import __version__
from .analyzer import analyze_sleep_history, render_markdown_report
from .android_templates import build_android_endpoints
from .collectors import backfill_from_journal, normalize_phone_webhook, probe_pc_live_state
from .config import detect_lan_ip, get_data_dir, load_config, save_config
from .db import SomnusDB
from .server import run_server


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="somnus-fuse",
        description="Passive Linux PC + Android Phone sleep habit telemetry daemon and report generator.",
    )
    p.add_argument("--version", action="version", version=f"somnus-fuse {__version__}")
    sub = p.add_subparsers(dest="cmd")

    p_daemon = sub.add_parser("daemon", help="Run the passive PC poller, Android webhook receiver & web observatory")
    p_daemon.add_argument("--host", help="Bind host (default from config: 0.0.0.0)")
    p_daemon.add_argument("--port", type=int, help="Bind port (default from config: 8940)")
    p_daemon.add_argument("--no-auto-backfill", action="store_true", help="Skip automatic initial journalctl backfill")

    p_bf = sub.add_parser("backfill", help="Backfill historical PC sleep/wake/media logs from systemd journal")
    p_bf.add_argument("--days", type=int, default=45, help="Days of journal history to scan (default: 45)")

    p_rep = sub.add_parser("report", help="Generate a Markdown or JSON sleep habits report")
    p_rep.add_argument("--days", type=int, default=30, help="Number of circadian nights to analyze (default: 30)")
    p_rep.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format")
    p_rep.add_argument("--out", help="Optional output file path")

    p_st = sub.add_parser("status", help="Show live PC state, Android pairing status, and event counts")
    p_st.add_argument("--json", action="store_true", help="Emit JSON output")

    sub.add_parser("pair-url", help="Print the LAN Android 1-tap setup QR link and webhook endpoints")

    p_open = sub.add_parser("open", help="Open the local Sleep Observatory dashboard in default browser")
    p_open.add_argument("--setup", action="store_true", help="Open the Android QR pairing page instead")

    p_ing = sub.add_parser("record-phone", help="Manually record a phone event from CLI/SSH")
    p_ing.add_argument("event", help="Event type (unlock, screen_off, charging_on, charging_off, alarm)")
    p_ing.add_argument("--battery", type=int, help="Battery percentage")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config()
    db = SomnusDB()

    cmd = args.cmd or "report"

    if cmd == "daemon":
        if args.host:
            cfg["host"] = args.host
        if args.port:
            cfg["port"] = args.port
        if not args.no_auto_backfill and not db.get_meta("last_backfill_at"):
            backfill_from_journal(db, since_days=45)
        lan_ip = detect_lan_ip()
        port = int(cfg["port"])
        print(
            f"[somnus-fuse] Listening on http://127.0.0.1:{port} "
            f"(Android LAN setup: http://{lan_ip}:{port}/setup?k={cfg['pairing_key']})",
            flush=True,
        )
        run_server(db, cfg)
        return 0

    if cmd == "backfill":
        stats = backfill_from_journal(db, since_days=args.days)
        print(
            f"[somnus-fuse] Scanned {stats['lines_scanned']} journal lines -> "
            f"parsed {stats['events_parsed']} events ({stats['events_inserted']} newly inserted)."
        )
        return 0

    if cmd == "report":
        if db.event_counts()["total"] == 0:
            backfill_from_journal(db, since_days=45)
        analysis = analyze_sleep_history(db, cfg, days=args.days)
        output = (
            json.dumps(analysis, indent=2)
            if args.format == "json"
            else render_markdown_report(analysis)
        )
        if args.out:
            out_path = Path(args.out).expanduser()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output, encoding="utf-8")
            print(f"[somnus-fuse] Wrote report to {out_path}")
        else:
            # Also save latest snapshot in data_dir/reports/latest-sleep-report.md
            rep_dir = get_data_dir() / "reports"
            rep_dir.mkdir(parents=True, exist_ok=True)
            ext = "json" if args.format == "json" else "md"
            (rep_dir / f"latest-sleep-report.{ext}").write_text(output, encoding="utf-8")
            sys.stdout.write(output + ("\n" if not output.endswith("\n") else ""))
        return 0

    if cmd == "status":
        pc = probe_pc_live_state()
        counts = db.event_counts()
        lan_ip = detect_lan_ip()
        port = int(cfg["port"])
        paired_at = db.get_meta("phone_paired_at")
        last_ph = db.get_meta("last_phone_event_at")
        payload = {
            "version": __version__,
            "dashboard_url": f"http://127.0.0.1:{port}/",
            "android_setup_url": f"http://{lan_ip}:{port}/setup?k={cfg['pairing_key']}",
            "pc_live": pc,
            "phone_paired": bool(paired_at),
            "phone_paired_at": int(paired_at) if paired_at else None,
            "last_phone_event_at": int(last_ph) if last_ph else None,
            "counts": counts,
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            pc_lbl = "DISPLAYS ASLEEP" if pc["display_asleep"] else f"AWAKE (idle={pc['idle_ms']}ms, media={pc['media_apps']})"
            ph_lbl = "CONNECTED" if paired_at else "UNPAIRED (awaiting 1-tap Android setup)"
            print(f"Somnus Fuse v{__version__}")
            print(f"  Desktop Dashboard : {payload['dashboard_url']}")
            print(f"  Android Setup URL : {payload['android_setup_url']}")
            print(f"  PC Live State     : {pc_lbl}")
            print(f"  Android Phone     : {ph_lbl}")
            print(f"  Stored Events     : {counts['total']} total ({counts['pc']} PC, {counts['phone']} Phone)")
        return 0

    if cmd == "pair-url":
        lan_ip = detect_lan_ip()
        port = int(cfg["port"])
        base = f"http://{lan_ip}:{port}"
        ep = build_android_endpoints(base, str(cfg["api_token"]))
        print(f"Android 1-Tap Setup Page : {base}/setup?k={cfg['pairing_key']}")
        print(f"Mobile Observatory PWA   : {ep['mobile_pwa_url']}")
        print(f"Sleep as Android Webhook : {ep['sleep_as_android_url']}")
        print(f"MacroDroid Unlock GET    : {ep['unlock_ping_url']}")
        print(f"MacroDroid ScreenOff GET : {ep['screen_off_ping_url']}")
        return 0

    if cmd == "open":
        port = int(cfg["port"])
        target = f"http://127.0.0.1:{port}/setup" if args.setup else f"http://127.0.0.1:{port}/"
        webbrowser.open(target)
        print(f"Opened {target}")
        return 0

    if cmd == "record-phone":
        norm = normalize_phone_webhook({"event": args.event, "battery": args.battery})
        db.insert_event(
            ts=norm["ts"],
            source="phone",
            kind=norm["kind"],
            detail=norm["detail"],
            payload=norm["payload"],
        )
        if not db.get_meta("phone_paired_at"):
            db.set_meta("phone_paired_at", str(norm["ts"]))
        db.set_meta("last_phone_event_at", str(norm["ts"]))
        print(f"Recorded phone event: {norm['kind']} ({norm['detail']})")
        return 0

    save_config(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
