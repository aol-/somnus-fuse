"""Command-line interface for Somnus Fuse."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import webbrowser
from pathlib import Path

from . import __version__
from .analyzer import analyze_sleep_history, render_markdown_report
from .android_templates import build_android_endpoints
from .aranet4 import Aranet4Monitor, compute_microclimate_score, parse_aranet4_csv
from .collectors import backfill_from_journal, normalize_phone_webhook, probe_pc_live_state
from .config import detect_lan_ip, get_data_dir, load_config, save_config
from .db import SomnusDB
from .server import run_server
from .web_ui import render_dashboard_html


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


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
    p_rep.add_argument("--no-backfill", action="store_true", help="Do not invoke journalctl backfill if DB is empty")

    p_st = sub.add_parser("status", help="Show live PC state, Android pairing status, and event counts")
    p_st.add_argument("--json", action="store_true", help="Emit JSON output")
    p_st.add_argument("--days", type=int, default=14, help="Nights window for circadian analytics snapshot (default: 14)")

    sub.add_parser("pair-url", help="Print the LAN Android 1-tap setup QR link and webhook endpoints")

    p_open = sub.add_parser("open", help="Open the local Sleep Observatory dashboard in default browser")
    p_open.add_argument("--setup", action="store_true", help="Open the Android QR pairing page instead")

    p_ing = sub.add_parser("record-phone", help="Manually record a phone event from CLI/SSH")
    p_ing.add_argument("event", help="Event type (unlock, screen_off, charging_on, charging_off, alarm)")
    p_ing.add_argument("--battery", type=int, help="Battery percentage")

    p_ascan = sub.add_parser("aranet-scan", help="Scan passive BLE for nearby Aranet4 (0x0702) and store reading")
    p_ascan.add_argument("--json", action="store_true", help="Emit JSON output")

    p_aimp = sub.add_parser("aranet-import", help="Import historical Aranet4 app CSV export into SQLite")
    p_aimp.add_argument("csv_file", help="Path to exported Aranet4 .csv file")
    p_aimp.add_argument("--device-name", default="Aranet4", help="Device label (default: Aranet4)")

    p_portal = sub.add_parser("export-portal-html", help="Export remote web observatory HTML (open public or TOTP-gated)")
    p_portal.add_argument("--out", required=True, help="Destination HTML file path")
    p_portal.add_argument("--api-base", default="/sleep", help="Remote Worker API prefix (default: /sleep)")
    p_portal.add_argument("--return-url", default="https://yuup.com/", help="Return portal link URL")
    p_portal.add_argument("--public", action="store_true", help="Export open public observatory without upfront TOTP lock overlay")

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
        if args.port is not None:
            if not (1 <= args.port <= 65535):
                print(f"[somnus-fuse] Invalid port: {args.port} (must be 1..65535)", file=sys.stderr)
                return 2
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
        if not (1 <= args.days <= 365):
            print(f"[somnus-fuse] Invalid --days: {args.days} (must be 1..365)", file=sys.stderr)
            return 2
        stats = backfill_from_journal(db, since_days=args.days)
        print(
            f"[somnus-fuse] Scanned {stats['lines_scanned']} journal lines -> "
            f"parsed {stats['events_parsed']} events ({stats['events_inserted']} newly inserted)."
        )
        return 0

    if cmd == "report":
        days_arg = getattr(args, "days", 30)
        fmt_arg = getattr(args, "format", "markdown")
        out_arg = getattr(args, "out", None)
        no_bf = bool(getattr(args, "no_backfill", False))
        if not (1 <= days_arg <= 365):
            print(f"[somnus-fuse] Invalid --days: {days_arg} (must be 1..365)", file=sys.stderr)
            return 2
        if not no_bf and db.event_counts()["total"] == 0:
            backfill_from_journal(db, since_days=45)
        analysis = analyze_sleep_history(db, cfg, days=days_arg)
        output = (
            json.dumps(analysis, indent=2)
            if fmt_arg == "json"
            else render_markdown_report(analysis)
        )
        if out_arg:
            out_path = Path(out_arg).expanduser()
            _atomic_write_text(out_path, output)
            print(f"[somnus-fuse] Wrote report to {out_path}")
        else:
            # Also save latest snapshot in data_dir/reports/latest-sleep-report.md
            rep_dir = get_data_dir() / "reports"
            ext = "json" if fmt_arg == "json" else "md"
            _atomic_write_text(rep_dir / f"latest-sleep-report.{ext}", output)
            sys.stdout.write(output + ("\n" if not output.endswith("\n") else ""))
        return 0

    if cmd == "status":
        if not (1 <= args.days <= 365):
            print(f"[somnus-fuse] Invalid --days: {args.days} (must be 1..365)", file=sys.stderr)
            return 2
        pc = probe_pc_live_state()
        counts = db.event_counts()
        lan_ip = detect_lan_ip()
        port = int(cfg["port"])
        paired_at = db.get_meta("phone_paired_at")
        last_ph = db.get_meta("last_phone_event_at")
        latest_env = db.get_latest_env_reading()
        counts["epochs"] = db.epoch_count()
        counts["env_readings"] = db.env_count()
        sleep_analytics: dict[str, object] | None = None
        if counts["total"] > 0:
            snap = analyze_sleep_history(db, cfg, days=args.days)
            sm = snap.get("summary") or {}
            ca = sm.get("confidence_analytics") or {}
            md_info = sm.get("midpoint_drift") or {}
            sleep_analytics = {
                "window_days": args.days,
                "completed_nights": sm.get("completed_nights_count", 0),
                "avg_sleep_minutes": sm.get("avg_sleep_minutes"),
                "sleep_regularity_index": sm.get("sleep_regularity_index"),
                "sri_grade": sm.get("sri_grade"),
                "midpoint_drift_min_per_night": md_info.get("slope_min_per_night"),
                "midpoint_drift_direction": md_info.get("direction"),
                "avg_confidence_score": ca.get("avg_confidence_score"),
                "dropout_affected_nights": ca.get("dropout_affected_nights", 0),
                "pc_dropout_recovered_nights": ca.get("pc_dropout_recovered_nights", 0),
            }
        payload = {
            "version": __version__,
            "dashboard_url": f"http://127.0.0.1:{port}/",
            "android_setup_url": f"http://{lan_ip}:{port}/setup?k={cfg['pairing_key']}",
            "pc_live": pc,
            "phone_paired": bool(paired_at),
            "phone_paired_at": int(paired_at) if paired_at else None,
            "last_phone_event_at": int(last_ph) if last_ph else None,
            "aranet4_latest": latest_env,
            "counts": counts,
            "sleep_analytics": sleep_analytics,
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            pc_lbl = "DISPLAYS ASLEEP" if pc["display_asleep"] else f"AWAKE (idle={pc['idle_ms']}ms, media={pc['media_apps']})"
            ph_lbl = "CONNECTED" if paired_at else "UNPAIRED (awaiting 1-tap Android setup)"
            if latest_env:
                ar_lbl = (
                    f"{latest_env['device_name']} — {latest_env['co2_ppm']} ppm CO2, "
                    f"{latest_env['temp_f']:.1f}°F ({latest_env['temp_c']:.1f}°C), "
                    f"{latest_env['humidity_pct']}% RH, {latest_env['pressure_hpa']:.1f} hPa "
                    f"({counts['env_readings']} readings)"
                )
            else:
                ar_lbl = "NO SAMPLES YET (run `somnus-fuse aranet-scan` or enable Smart Home Integration)"
            print(f"Somnus Fuse v{__version__}")
            print(f"  Desktop Dashboard : {payload['dashboard_url']}")
            print(f"  Android Setup URL : {payload['android_setup_url']}")
            print(f"  PC Live State     : {pc_lbl}")
            print(f"  Android Phone     : {ph_lbl}")
            print(f"  Aranet4 Sensor    : {ar_lbl}")
            print(
                f"  Stored Events     : {counts['total']} total ({counts['pc']} PC, {counts['phone']} Phone, "
                f"{counts['epochs']} 1m epochs, {counts['env_readings']} Aranet4)"
            )
            if sleep_analytics and sleep_analytics["completed_nights"]:
                sri_val = sleep_analytics["sleep_regularity_index"]
                sri_txt = f"{sri_val:.1f}/100 ({sleep_analytics['sri_grade']})" if sri_val is not None else "--"
                drift_val = sleep_analytics["midpoint_drift_min_per_night"]
                drift_txt = f"{drift_val:+.1f}m/night ({sleep_analytics['midpoint_drift_direction']})" if drift_val is not None else str(sleep_analytics["midpoint_drift_direction"] or "--")
                conf_val = sleep_analytics["avg_confidence_score"]
                conf_txt = f"{conf_val:.1f}/100" if conf_val is not None else "--"
                print(
                    f"  Circadian ({args.days}d)  : {sleep_analytics['completed_nights']} nights | "
                    f"SRI {sri_txt} | Midpoint Drift {drift_txt} | Confidence {conf_txt}"
                )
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

    if cmd == "aranet-scan":
        mon = Aranet4Monitor(db)
        readings = mon.step(force=True)
        latest = db.get_latest_env_reading()
        if args.json:
            print(json.dumps({"found": len(readings), "readings": readings, "latest": latest}, indent=2))
            return 0 if readings else 1
        if not readings:
            print("[somnus-fuse] No Aranet4 BLE 0x0702 broadcast detected (ensure Smart Home Integration is ON and in BLE range).")
            return 1
        for r in readings:
            mc = compute_microclimate_score(int(r["co2_ppm"]), float(r["temp_f"]), int(r["humidity_pct"]))
            print(
                f"[somnus-fuse] {r['device_name']}: {r['co2_ppm']} ppm CO2 | "
                f"{r['temp_f']:.2f}°F ({r['temp_c']:.2f}°C) | {r['humidity_pct']}% RH | "
                f"{r['pressure_hpa']:.1f} hPa | Battery {r['battery_pct']}% | "
                f"Microclimate Score {mc['total']}/100"
            )
        return 0

    if cmd == "aranet-import":
        csv_path = Path(args.csv_file).expanduser()
        if not csv_path.is_file():
            print(f"[somnus-fuse] CSV file not found: {csv_path}", file=sys.stderr)
            return 1
        dev_name = db.get_meta("aranet4_device_name") or args.device_name
        rows = parse_aranet4_csv(csv_path.read_text(encoding="utf-8", errors="replace"), device_name=dev_name)
        imported = db.upsert_env_readings(rows)
        print(f"[somnus-fuse] Imported {imported} Aranet4 1-minute readings from {csv_path} (total stored: {db.env_count()}).")
        return 0

    if cmd == "export-portal-html":
        is_pub = bool(getattr(args, "public", False))
        html_doc = render_dashboard_html(
            phone_paired=True,
            api_base=args.api_base,
            remote_totp_gate=not is_pub,
            remote_public_portal=is_pub,
            portal_return_url=args.return_url,
        )
        out_path = Path(args.out).expanduser()
        _atomic_write_text(out_path, html_doc)
        os.chmod(out_path, 0o644)
        mode_lbl = "open public" if is_pub else "TOTP-gated"
        print(f"[somnus-fuse] Exported remote {mode_lbl} observatory HTML to {out_path}")
        return 0

    save_config(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
