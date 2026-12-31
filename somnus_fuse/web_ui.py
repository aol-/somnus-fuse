"""Self-contained interactive HTML/SVG Sleep Observatory Dashboard & Android Setup UI."""

from __future__ import annotations

import html
import json
from typing import Any
from urllib.parse import quote

from . import __version__
from .android_templates import build_android_endpoints, generate_qr_svg

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="55%" stop-color="#818cf8"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="28" fill="#070d19"/>
  <rect x="6" y="6" width="116" height="116" rx="23" fill="none" stroke="url(#g)" stroke-width="3" opacity="0.5"/>
  <path d="M78 26c-21 3-36 21-36 42 0 23 19 42 42 42 7 0 14-2 20-5-7 8-18 13-30 13-23 0-42-19-42-42 0-22 17-40 39-42 3 0 5-4 7-8z" fill="url(#g)"/>
  <circle cx="88" cy="44" r="5" fill="#34d399"/>
  <circle cx="72" cy="58" r="3.2" fill="#38bdf8"/>
</svg>"""


def render_dashboard_html(
    *,
    api_token_hint: str = "",
    lan_setup_url: str = "",
    phone_paired: bool = False,
    api_base: str = "",
    remote_totp_gate: bool = False,
    remote_public_portal: bool = False,
    portal_return_url: str = "",
) -> str:
    """Render the interactive local, mobile PWA, open public portal, or remote TOTP-gated sleep observatory."""
    safe_setup = html.escape(lan_setup_url)
    token_hint_js = json.dumps(api_token_hint or "")
    api_base_js = json.dumps((api_base or "").rstrip("/"))
    is_remote_portal = bool(remote_totp_gate or remote_public_portal or api_base)
    remote_portal_js = "true" if is_remote_portal else "false"
    remote_gate_js = "true" if remote_totp_gate else "false"
    init_phone_cls = "pill ok" if phone_paired else "pill warn"
    init_phone_txt = "ANDROID: LINKED" if phone_paired else "ANDROID: PROBING"
    icon_data_uri = "data:image/svg+xml;utf8," + quote(ICON_SVG)
    head_links = (
        f'<meta name="robots" content="noindex, nofollow, noarchive">\n  <link rel="icon" type="image/svg+xml" href="{icon_data_uri}">'
        if is_remote_portal
        else '<link rel="manifest" href="/manifest.webmanifest">\n  <link rel="icon" type="image/svg+xml" href="/icon.svg">'
    )
    brand_img_src = icon_data_uri if is_remote_portal else "/icon.svg"
    if remote_totp_gate:
        pair_or_return_btn = (
            f'<a class="btn" href="{html.escape(portal_return_url or "https://yuup.com/")}">&larr; YUUP.COM</a>'
            '<button type="button" id="btnLockPortal">🔒 Lock</button>'
        )
    elif is_remote_portal:
        pair_or_return_btn = (
            f'<a class="btn" href="{html.escape(portal_return_url or "https://yuup.com/")}">&larr; YUUP.COM</a>'
        )
    else:
        pair_or_return_btn = f'<a class="btn btn-accent" href="{safe_setup or "/setup"}">📱 Pair Android</a>'
    totp_overlay_html = (
        """
  <div id="totpOverlay" style="position:fixed;inset:0;z-index:2000;background:rgba(5,9,18,0.95);backdrop-filter:blur(16px);display:flex;align-items:center;justify-content:center;padding:20px;">
    <div style="width:100%;max-width:420px;padding:34px 28px;text-align:center;background:linear-gradient(180deg,#111d34,#09101f);border:1px solid rgba(56,189,248,0.38);border-radius:14px;box-shadow:0 28px 80px rgba(0,0,0,0.75);">
      <div style="display:inline-block;font-family:var(--mono);font-size:0.68rem;letter-spacing:0.12em;color:var(--amber);background:rgba(251,191,36,0.12);border:1px solid rgba(251,191,36,0.4);padding:4px 11px;border-radius:999px;margin-bottom:14px;">256-BIT TOTP PROTOCOL</div>
      <div style="font-family:var(--mono);font-size:1.15rem;font-weight:800;letter-spacing:0.06em;color:#fff;margin-bottom:8px;">SLEEP // YUUP.COM</div>
      <p style="font-size:0.82rem;color:var(--muted);line-height:1.5;margin-bottom:22px;">Enter the 6-digit verification code from your Authenticator app to access your live Somnus Fuse sleep, cough &amp; Aranet4 telemetry.</p>
      <div id="totpDigits" style="display:flex;justify-content:center;gap:8px;margin-bottom:16px;">
        <input class="totp-box" type="text" inputmode="numeric" maxlength="1" autocomplete="one-time-code" aria-label="Digit 1">
        <input class="totp-box" type="text" inputmode="numeric" maxlength="1" aria-label="Digit 2">
        <input class="totp-box" type="text" inputmode="numeric" maxlength="1" aria-label="Digit 3">
        <input class="totp-box" type="text" inputmode="numeric" maxlength="1" aria-label="Digit 4">
        <input class="totp-box" type="text" inputmode="numeric" maxlength="1" aria-label="Digit 5">
        <input class="totp-box" type="text" inputmode="numeric" maxlength="1" aria-label="Digit 6">
      </div>
      <div id="totpStatus" style="font-family:var(--mono);font-size:0.76rem;min-height:18px;color:var(--muted);margin-bottom:14px;">Checking active 30-day session...</div>
      <a href="https://yuup.com/" style="font-family:var(--mono);font-size:0.74rem;color:var(--muted);text-decoration:none;">&larr; RETURN TO YUUP.COM</a>
    </div>
  </div>"""
        if remote_totp_gate
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Somnus Fuse // Passive PC + Android + Aranet4 Sleep Observatory</title>
  <meta name="theme-color" content="#060b14">
  {head_links}
  <style>
    :root {{
      --bg: #060b14;
      --bg-elev: #0b1322;
      --card: #0e182a;
      --card-hi: #132038;
      --border: #1d3152;
      --border-hi: #2d4c7c;
      --text: #e6eefc;
      --muted: #88a0c4;
      --cyan: #38bdf8;
      --indigo: #818cf8;
      --violet: #c084fc;
      --emerald: #34d399;
      --amber: #fbbf24;
      --coral: #fb7185;
      --mono: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      --sans: Inter, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: radial-gradient(circle at 15% 0%, rgba(56, 189, 248, 0.08), transparent 42%),
                  radial-gradient(circle at 85% 5%, rgba(129, 140, 248, 0.09), transparent 40%),
                  var(--bg);
      color: var(--text);
      font-family: var(--sans);
      line-height: 1.5;
      min-height: 100vh;
      padding: 14px 16px 48px;
    }}
    .container {{ max-width: 1296px; margin: 0 auto; }}
    header.topbar {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 10px; padding: 11px 16px; background: rgba(14, 24, 42, 0.88);
      border: 1px solid var(--border); border-radius: 12px; margin-bottom: 13px;
      backdrop-filter: blur(10px);
    }}
    .brand {{ display: flex; align-items: center; gap: 11px; }}
    .brand img {{ width: 36px; height: 36px; border-radius: 9px; }}
    .brand h1 {{ font-size: 1.12rem; font-weight: 700; letter-spacing: -0.01em; }}
    .brand .sub {{ font-size: 0.72rem; color: var(--muted); font-family: var(--mono); }}
    .toolbar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }}
    .pill {{
      display: inline-flex; align-items: center; gap: 5px; padding: 4px 9px;
      border-radius: 999px; font-size: 0.71rem; font-family: var(--mono); font-weight: 600;
      border: 1px solid var(--border); background: var(--bg-elev); color: var(--muted);
    }}
    .pill.ok {{ border-color: rgba(52, 211, 153, 0.45); color: var(--emerald); background: rgba(52, 211, 153, 0.09); }}
    .pill.warn {{ border-color: rgba(251, 191, 36, 0.45); color: var(--amber); background: rgba(251, 191, 36, 0.09); }}
    .dot {{ width: 7px; height: 7px; border-radius: 50%; background: currentColor; display: inline-block; }}
    button, select, a.btn {{
      background: var(--card-hi); color: var(--text); border: 1px solid var(--border-hi);
      padding: 6px 10px; border-radius: 8px; font-size: 0.76rem; font-weight: 600;
      cursor: pointer; text-decoration: none; font-family: inherit; transition: all 0.16s;
      display: inline-flex; align-items: center; gap: 5px;
    }}
    button:hover, select:hover, a.btn:hover {{ border-color: var(--cyan); color: var(--cyan); }}
    .btn-accent {{
      background: linear-gradient(135deg, rgba(56, 189, 248, 0.18), rgba(129, 140, 248, 0.18));
      border-color: rgba(56, 189, 248, 0.55); color: var(--cyan);
    }}
    .banner-pair {{
      display: none; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
      padding: 13px 18px; border-radius: 11px; margin-bottom: 16px;
      background: linear-gradient(90deg, rgba(251, 191, 36, 0.12), rgba(56, 189, 248, 0.08));
      border: 1px solid rgba(251, 191, 36, 0.45);
    }}
    .banner-pair.visible {{ display: flex; }}
    .banner-pair strong {{ color: var(--amber); }}
    .banner-pair p {{ font-size: 0.84rem; color: var(--text); }}

    .kpi-grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
      gap: 12px; margin-bottom: 16px;
    }}
    .kpi {{
      background: var(--card); border: 1px solid var(--border); border-radius: 11px;
      padding: 14px 16px; display: flex; flex-direction: column; justify-content: space-between;
    }}
    .kpi-lbl {{ font-size: 0.71rem; text-transform: uppercase; letter-spacing: 0.07em; color: var(--muted); font-family: var(--mono); }}
    .kpi-val {{ font-size: 1.55rem; font-weight: 800; font-family: var(--mono); margin: 5px 0 3px; color: #fff; }}
    .kpi-sub {{ font-size: 0.74rem; color: var(--muted); }}

    .grid-main {{ display: grid; grid-template-columns: 1fr; gap: 16px; margin-bottom: 16px; }}
    .grid-split {{ display: grid; grid-template-columns: 1.35fr 1fr; gap: 16px; margin-bottom: 16px; }}
    @media (max-width: 920px) {{ .grid-split {{ grid-template-columns: 1fr; }} }}

    .panel {{
      background: var(--card); border: 1px solid var(--border); border-radius: 12px;
      padding: 18px; overflow: hidden;
    }}
    .panel-hdr {{
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap;
      gap: 10px; margin-bottom: 14px;
    }}
    .panel-title {{ font-size: 0.94rem; font-weight: 700; color: #fff; display: flex; align-items: center; gap: 8px; }}
    .legend {{ display: flex; flex-wrap: wrap; gap: 12px; font-size: 0.73rem; color: var(--muted); font-family: var(--mono); }}
    .leg-item {{ display: inline-flex; align-items: center; gap: 5px; }}
    .swatch {{ width: 10px; height: 10px; border-radius: 3px; display: inline-block; }}

    .hypno-wrap {{ overflow-x: auto; }}
    .hypno-row {{
      display: grid; grid-template-columns: 108px 1fr 78px 54px; gap: 10px;
      align-items: center; padding: 5px 6px; border-radius: 7px; font-size: 0.76rem;
      font-family: var(--mono); cursor: pointer; transition: background 0.12s;
    }}
    .hypno-row:hover {{ background: rgba(56, 189, 248, 0.08); }}
    .hypno-hdr {{
      color: var(--muted); font-size: 0.69rem; border-bottom: 1px solid var(--border);
      padding-bottom: 7px; margin-bottom: 6px; cursor: default;
    }}
    .hypno-hdr:hover {{ background: transparent; }}
    .track {{
      position: relative; height: 20px; background: #070d18; border-radius: 5px;
      border: 1px solid rgba(45, 76, 124, 0.4); overflow: hidden;
      display: grid; grid-template-columns: repeat(48, 1fr);
    }}
    .cell-quiet {{ background: rgba(15, 23, 42, 0.45); }}
    .cell-unverified_quiet {{ background: rgba(56, 189, 248, 0.14); }}
    .cell-deep_stillness {{ background: rgba(52, 211, 153, 0.90); }}
    .cell-light_sleep {{ background: rgba(96, 165, 250, 0.72); }}
    .cell-restless {{ background: rgba(251, 191, 36, 0.85); }}
    .cell-awake_cough {{ background: rgba(251, 113, 133, 0.95); }}
    .cell-symptom_disrupted {{ background: repeating-linear-gradient(135deg, rgba(251, 113, 133, 0.45), rgba(251, 113, 133, 0.45) 4px, rgba(251, 191, 36, 0.25) 4px, rgba(251, 191, 36, 0.25) 8px); }}
    .cell-pc_input {{ background: rgba(56, 189, 248, 0.62); }}
    .cell-pc_media {{ background: rgba(251, 191, 36, 0.55); }}
    .cell-phone_active {{ background: rgba(192, 132, 252, 0.82); }}
    .cell-both_active {{ background: linear-gradient(180deg, #38bdf8 50%, #c084fc 50%); }}
    .cell-future {{ background: repeating-linear-gradient(45deg, #070d18, #070d18 3px, #0c1526 3px, #0c1526 6px); }}
    .sleep-bar-verified {{
      position: absolute; top: 1px; bottom: 1px;
      border: 1.5px solid rgba(52, 211, 153, 0.75); border-radius: 4px;
      pointer-events: none;
    }}
    .sleep-bar-unverified {{
      position: absolute; top: 2px; bottom: 2px;
      border: 1px dashed rgba(136, 160, 196, 0.55); border-radius: 4px;
      background: rgba(56, 189, 248, 0.08);
      pointer-events: none;
    }}
    .sleep-bar-disrupted {{
      position: absolute; top: 2px; bottom: 2px;
      border: 1.5px dashed rgba(251, 113, 133, 0.85); border-radius: 4px;
      pointer-events: none;
    }}
    .hypno-row.selected-row {{ background: rgba(56, 189, 248, 0.13); outline: 1px solid rgba(56, 189, 248, 0.4); }}
    .target-guide {{
      position: absolute; top: 0; bottom: 0; width: 1px;
      background: rgba(255, 255, 255, 0.28); pointer-events: none;
    }}
    .axis-ticks {{
      display: flex; justify-content: space-between; font-size: 0.67rem; color: var(--muted);
    }}

    .insights-list {{ list-style: none; display: flex; flex-direction: column; gap: 10px; }}
    .insights-list li {{
      padding: 11px 13px; background: var(--bg-elev); border-left: 3px solid var(--cyan);
      border-radius: 0 8px 8px 0; font-size: 0.84rem; color: var(--text);
    }}

    table.log-table {{ width: 100%; border-collapse: collapse; font-size: 0.79rem; }}
    table.log-table th, table.log-table td {{
      padding: 9px 10px; text-align: left; border-bottom: 1px solid rgba(29, 49, 82, 0.65);
    }}
    table.log-table th {{ color: var(--muted); font-family: var(--mono); font-size: 0.7rem; text-transform: uppercase; }}
    table.log-table tr:hover td {{ background: rgba(56, 189, 248, 0.05); }}
    .score-badge {{
      display: inline-block; min-width: 34px; text-align: center; padding: 2px 7px;
      border-radius: 6px; font-family: var(--mono); font-weight: 700; font-size: 0.75rem;
    }}
    .sc-hi {{ background: rgba(52, 211, 153, 0.16); color: var(--emerald); border: 1px solid rgba(52, 211, 153, 0.4); }}
    .sc-mid {{ background: rgba(251, 191, 36, 0.15); color: var(--amber); border: 1px solid rgba(251, 191, 36, 0.4); }}
    .sc-low {{ background: rgba(251, 113, 133, 0.15); color: var(--coral); border: 1px solid rgba(251, 113, 133, 0.4); }}

    dialog {{
      background: var(--card); color: var(--text); border: 1px solid var(--border-hi);
      border-radius: 13px; padding: 22px; max-width: 460px; width: calc(100% - 28px);
      margin: auto; box-shadow: 0 24px 60px rgba(0,0,0,0.75);
    }}
    dialog::backdrop {{ background: rgba(3, 6, 14, 0.75); backdrop-filter: blur(4px); }}
    .field {{ margin-bottom: 12px; display: flex; flex-direction: column; gap: 5px; font-size: 0.82rem; }}
    .field input, .field textarea {{
      background: var(--bg-elev); color: var(--text); border: 1px solid var(--border);
      border-radius: 7px; padding: 8px 10px; font-family: inherit; font-size: 0.85rem;
    }}
    .tag-row {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .tag-chip {{
      padding: 4px 9px; border-radius: 999px; font-size: 0.74rem; border: 1px solid var(--border);
      background: var(--bg-elev); cursor: pointer; user-select: none;
    }}
    .tag-chip.active {{ border-color: var(--cyan); color: var(--cyan); background: rgba(56, 189, 248, 0.14); }}

    .mp-card {{
      background: linear-gradient(180deg, rgba(19, 32, 56, 0.76), rgba(11, 19, 34, 0.96));
      border: 1px solid rgba(52, 211, 153, 0.52); border-radius: 14px; padding: 15px 18px;
      box-shadow: 0 0 28px rgba(52, 211, 153, 0.07);
      display: flex; flex-direction: column; gap: 9px; position: relative; overflow: hidden; margin-bottom: 16px;
    }}
    .mp-head {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; min-height: 36px; }}
    .mp-ver {{ font-family: var(--mono); font-size: 0.7rem; color: var(--cyan); letter-spacing: 0.06em; text-transform: uppercase; }}
    .mp-name {{ font-size: 0.95rem; font-weight: 800; color: #fff; margin-top: 2px; }}
    .mp-head button, .mp-head select {{ padding: 5px 9px; font-size: 0.74rem; }}
    .psg-ledger-grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(132px, 1fr)); gap: 8px;
      font-family: var(--mono); font-size: 0.73rem; font-variant-numeric: tabular-nums;
    }}
    .psg-ledger-card {{
      height: 50px; min-height: 50px; max-height: 50px; padding: 6px 10px;
      background: #070d18; border: 1px solid var(--border); border-radius: 8px;
      cursor: pointer; overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
      display: flex; flex-direction: column; justify-content: center; gap: 2px;
      transition: border-color 0.14s, background 0.14s, box-shadow 0.14s;
    }}
    .psg-ledger-card:hover, .psg-ledger-card.active {{
      border-color: var(--cyan); background: #0b1629; box-shadow: 0 0 14px rgba(56, 189, 248, 0.18);
    }}
    .psg-layer-bar {{
      display: flex; justify-content: space-between; align-items: center; flex-wrap: nowrap;
      gap: 10px; height: 30px; min-height: 30px; max-height: 30px; overflow: hidden;
    }}
    .psg-chip-group {{
      display: flex; flex-wrap: nowrap; gap: 6px; align-items: center;
      overflow-x: auto; overflow-y: hidden; scrollbar-width: none; flex-shrink: 0;
    }}
    .psg-chip-group::-webkit-scrollbar {{ display: none; }}
    .psg-chip {{
      height: 26px; display: inline-flex; align-items: center; gap: 6px; padding: 0 10px; border-radius: 999px;
      font-family: var(--mono); font-size: 0.71rem; font-weight: 600; cursor: pointer; user-select: none;
      white-space: nowrap; flex-shrink: 0;
      background: #081120; border: 1px solid rgba(45, 76, 124, 0.65); color: var(--muted);
      transition: border-color 0.14s ease, background 0.14s ease, color 0.14s ease;
    }}
    .psg-chip:hover {{ border-color: var(--cyan); color: #fff; }}
    .psg-chip.on {{
      background: rgba(19, 36, 64, 0.95); border-color: var(--chip-col, var(--cyan)); color: #fff;
      box-shadow: 0 0 12px rgba(56, 189, 248, 0.13);
    }}
    .psg-chip .sw {{ width: 8px; height: 8px; border-radius: 50%; background: var(--chip-col, var(--cyan)); flex-shrink: 0; }}
    .psg-filter-hint {{
      font-family: var(--mono); font-size: 0.68rem; color: var(--muted);
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
      font-variant-numeric: tabular-nums; text-align: right; min-width: 0; flex: 1 1 auto;
    }}
    .psg-docked-hud {{
      display: grid;
      grid-template-columns: 1.20fr 1.33fr 1.15fr 1.16fr 1.10fr 1.14fr 1.04fr 0.88fr;
      gap: 6px; height: 52px; min-height: 52px; max-height: 52px; padding: 5px 6px;
      background: linear-gradient(180deg, rgba(8, 15, 28, 0.97), rgba(6, 11, 21, 0.99));
      border: 1px solid rgba(45, 76, 124, 0.72); border-radius: 9px;
      font-family: var(--mono); font-variant-numeric: tabular-nums; overflow: hidden;
    }}
    @media (max-width: 980px) {{
      .psg-docked-hud {{
        grid-template-columns: repeat(4, minmax(0, 1fr));
        height: 98px; min-height: 98px; max-height: 98px;
      }}
    }}
    .psg-hud-cell {{
      display: flex; flex-direction: column; justify-content: center; gap: 1px;
      padding: 3px 7px; border-radius: 6px; border: 1px solid rgba(29, 49, 82, 0.5);
      background: rgba(11, 20, 36, 0.68); min-width: 0; height: 40px; overflow: hidden;
      transition: border-color 0.12s, background 0.12s, opacity 0.12s;
    }}
    .psg-hud-cell.spotlight {{
      background: rgba(56, 189, 248, 0.15);
      border-color: var(--cell-accent, var(--cyan));
      box-shadow: inset 0 0 10px rgba(56, 189, 248, 0.13);
    }}
    .psg-hud-cell.pinned {{
      background: rgba(56, 189, 248, 0.16); border-color: var(--cyan); cursor: pointer;
    }}
    .psg-hud-cell.dimmed {{ opacity: 0.38; }}
    .psg-hud-lbl {{
      font-size: 0.6rem; line-height: 1.15; letter-spacing: 0.04em; text-transform: uppercase;
      color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .psg-hud-val {{
      font-size: 0.72rem; line-height: 1.25; font-weight: 700; color: #fff;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .psg-plot-wrap {{ position: relative; width: 100%; user-select: none; }}
    details.classic-drawer > summary {{
      cursor: pointer; list-style: none; padding: 11px 16px; border-radius: 10px;
      background: var(--card); border: 1px solid var(--border); font-family: var(--mono);
      font-size: 0.78rem; color: var(--muted); margin-bottom: 14px; font-weight: 600;
    }}
    details.classic-drawer > summary:hover {{ border-color: var(--cyan); color: var(--text); }}
    .totp-box {{
      width: 45px; height: 54px; text-align: center; font-family: var(--mono); font-size: 1.35rem; font-weight: 800;
      color: var(--emerald); background: #060b14; border: 1px solid var(--border-hi); border-radius: 9px; outline: none;
    }}
    .totp-box:focus {{ border-color: var(--cyan); box-shadow: 0 0 14px rgba(56, 189, 248, 0.28); }}

    @media print {{
      body {{ background: #fff; color: #0f172a; padding: 0; }}
      header.topbar .toolbar, .banner-pair, button, select, a.btn {{ display: none !important; }}
      .panel, .kpi, header.topbar {{ background: #fff; border-color: #cbd5e1; color: #0f172a; box-shadow: none; }}
      .kpi-val, .panel-title {{ color: #0f172a; }}
    }}
  </style>
</head>
<body>
  {totp_overlay_html}
  <div class="container" id="appContainer" style="{'display:none;' if remote_totp_gate else ''}">
    <header class="topbar">
      <div class="brand">
        <img src="{brand_img_src}" alt="Somnus Fuse icon">
        <div>
          <h1>Somnus Fuse <span style="color:var(--cyan);font-family:var(--mono);font-size:0.8rem;">v{__version__}</span></h1>
          <div class="sub" id="statusSub">PASSIVE PC + ANDROID + ARANET4 SLEEP OBSERVATORY</div>
        </div>
      </div>
      <div class="toolbar">
        <span class="pill ok" id="pcPill"><span class="dot"></span> PC: PROBING</span>
        <span class="{init_phone_cls}" id="phonePill"><span class="dot"></span> {init_phone_txt}</span>
        <span class="pill" id="aranetPill"><span class="dot"></span> ARANET4: SCANNING</span>
        <select id="daysSelect" aria-label="Analysis range">
          <option value="7">Last 7 Nights</option>
          <option value="14" selected>Last 14 Nights</option>
          <option value="30">Last 30 Nights</option>
          <option value="60">Last 60 Nights</option>
        </select>
        {pair_or_return_btn}
        <button type="button" id="btnSettings">⚙ Targets</button>
        <button type="button" id="btnExportMd">⬇ Report (.md)</button>
        <button type="button" onclick="window.print()">🖨 Print / PDF</button>
      </div>
    </header>

    <div class="banner-pair" id="pairBanner">
      <div>
        <strong>Android Phone Telemetry Not Yet Linked</strong>
        <p>Desktop PC display-sleep, physical input &amp; late-night media history are live. Link your Android phone once (60s) to fuse in-bed phone scrolling, charger bedtime cues &amp; morning wake unlocks.</p>
      </div>
      <a class="btn btn-accent" href="{safe_setup or '/setup'}">Open 1-Tap Android Setup &rarr;</a>
    </div>

    <div class="banner-pair" id="upgradeApkBanner" style="display:none;"></div>

    <section class="mp-card" id="primaryPsgCard">
      <div class="mp-head">
        <div>
          <div class="mp-ver" id="psgSourceBadge">CLINICAL BATHYMETRIC POLYSOMNOGRAM &bull; LOADING TELEMETRY</div>
          <div class="mp-name">Nightly Sleep Architecture, Cough Disruption &amp; Bedroom Microclimate</div>
        </div>
        <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
          <select id="aranetDeviceSelect" aria-label="Aranet4 room sensor" title="Active Aranet4 room sensor" style="display:none;max-width:248px;font-family:var(--mono);font-size:0.73rem;"></select>
          <button type="button" id="btnPrevNight" title="Older night" aria-label="Older night" style="padding:5px 9px;font-family:var(--mono);">&lsaquo;</button>
          <select id="studioNightSelect" aria-label="Night selector"></select>
          <button type="button" id="btnNextNight" title="Newer night" aria-label="Newer night" style="padding:5px 9px;font-family:var(--mono);">&rsaquo;</button>
          <button type="button" id="btnStudioUnit">°F / °C</button>
          <button type="button" id="btnStudioAnnotate">✎ Note / Override</button>
        </div>
      </div>
      <div id="primaryPsgBody" style="display:flex;flex-direction:column;gap:8px;"></div>
    </section>

    <details class="classic-drawer" id="classicDrawer">
      <summary>&#9662; Detailed Nightly Tables, CSV Backfill &amp; Raw Multi-Panel Inspector</summary>

    <section class="kpi-grid" id="kpiGrid">
      <div class="kpi"><span class="kpi-lbl">Sleep Habit Score</span><div class="kpi-val" id="kScore">--</div><span class="kpi-sub" id="kScoreSub">Loading...</span></div>
      <div class="kpi"><span class="kpi-lbl">Avg Net Sleep</span><div class="kpi-val" id="kDur">--</div><span class="kpi-sub" id="kDurSub">7-night avg: --</span></div>
      <div class="kpi"><span class="kpi-lbl">Sleep Window</span><div class="kpi-val" id="kWin" style="font-size:1.22rem;">--:-- &rarr; --:--</div><span class="kpi-sub" id="kWinSub">Circular vector mean</span></div>
      <div class="kpi"><span class="kpi-lbl">Circadian Midpoint</span><div class="kpi-val" id="kMid">--:--</div><span class="kpi-sub" id="kMidSub">Consistency: --/100</span></div>
      <div class="kpi"><span class="kpi-lbl">7-Night Sleep Debt</span><div class="kpi-val" id="kDebt">--</div><span class="kpi-sub" id="kDebtSub">14-night: --</span></div>
      <div class="kpi"><span class="kpi-lbl">Late Screen Hygiene</span><div class="kpi-val" id="kMedia">--%</div><span class="kpi-sub" id="kMediaSub">Pre-sleep media nights</span></div>
    </section>

    <section class="grid-main">
      <div class="panel">
        <div class="panel-hdr">
          <div class="panel-title">24h Circadian Actogram &amp; Granular Stage Architecture (16:00 &rarr; 16:00)</div>
          <div class="legend">
            <span class="leg-item"><span class="swatch" style="background:#34d399"></span>Deep Stillness</span>
            <span class="leg-item"><span class="swatch" style="background:#60a5fa"></span>Light Sleep</span>
            <span class="leg-item"><span class="swatch" style="background:#fbbf24"></span>Restless / Toss</span>
            <span class="leg-item"><span class="swatch" style="background:#fb7185"></span>Cough / Disrupted</span>
            <span class="leg-item"><span class="swatch" style="background:rgba(56,189,248,0.22);border:1px dashed #88a0c4"></span>PC-Off (Unverified)</span>
            <span class="leg-item"><span class="swatch" style="background:#c084fc"></span>Phone Screen</span>
          </div>
        </div>
        <div class="hypno-wrap">
          <div class="hypno-row hypno-hdr">
            <div>NIGHT</div>
            <div class="axis-ticks">
              <span>16:00</span><span>20:00</span><span>00:00</span><span>04:00</span><span>08:00</span><span>12:00</span><span>16:00</span>
            </div>
            <div style="text-align:right">EST SLEEP</div>
            <div style="text-align:right">SCORE</div>
          </div>
          <div id="hypnoRows"></div>
        </div>
      </div>

      <div class="panel" id="granularPanel">
        <div class="panel-hdr">
          <div class="panel-title">🔬 Granular Nightly Hypnogram, Cough/Respiratory Spikes &amp; Actigraphy Inspector</div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <select id="inspectNightSelect" aria-label="Inspect night"></select>
            <button type="button" id="btnEditSelectedNight" class="btn-accent">✎ Annotate / Illness Override</button>
          </div>
        </div>
        <div id="granularSummaryStrip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;margin-bottom:14px;"></div>
        <div id="granularNotice" style="margin-bottom:12px;"></div>
        <div id="granularSvgWrap" style="width:100%;overflow-x:auto;"></div>
      </div>

      <div class="panel" id="aranetPanel">
        <div class="panel-hdr">
          <div class="panel-title">🌿 Aranet4 Bedroom Microclimate &amp; Air Quality Graphs (CO₂ • Temp • Humidity)</div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <select id="envHoursSelect" aria-label="Environment history window">
              <option value="24">Last 24 Hours</option>
              <option value="72" selected>Last 72 Hours</option>
              <option value="168">Last 7 Days</option>
              <option value="336">Last 14 Days</option>
            </select>
            <button type="button" id="btnTempUnit">°F / °C</button>
            <button type="button" id="btnAranetScan">🔄 Scan BLE Now</button>
            <button type="button" id="btnAranetImport" class="btn-accent">📥 Import Aranet4 CSV</button>
            <input type="file" id="aranetCsvInput" accept=".csv,text/csv" style="display:none">
          </div>
        </div>
        <div id="aranetStatusMsg" style="font-size:0.78rem;font-family:var(--mono);color:var(--emerald);margin-bottom:10px;display:none;"></div>
        <div id="aranetKpiStrip" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:10px;margin-bottom:14px;"></div>
        <div id="aranetChartsWrap" style="width:100%;overflow-x:auto;"></div>
      </div>
    </section>

    <section class="grid-split">
      <div class="panel">
        <div class="panel-hdr">
          <div class="panel-title">Nightly Net Sleep Duration vs Target &amp; 7-Day Trend</div>
          <span style="font-size:0.74rem;color:var(--muted);font-family:var(--mono);" id="targetBadge">Target: 8.0h</span>
        </div>
        <div id="durationChart" style="width:100%;min-height:220px;"></div>
      </div>
      <div class="panel">
        <div class="panel-hdr">
          <div class="panel-title">Weekday Circadian Profile (Mon &ndash; Sun)</div>
        </div>
        <div id="weekdayChart" style="width:100%;min-height:220px;"></div>
      </div>
    </section>

    <section class="grid-split">
      <div class="panel">
        <div class="panel-hdr">
          <div class="panel-title">Personalized Sleep Habit Report &amp; Diagnostics</div>
        </div>
        <ul class="insights-list" id="insightsList"></ul>
      </div>
      <div class="panel">
        <div class="panel-hdr">
          <div class="panel-title">Recent Device Telemetry Stream</div>
          <span style="font-size:0.72rem;color:var(--muted);font-family:var(--mono);" id="eventCountLbl">0 events</span>
        </div>
        <div id="recentEvents" style="font-family:var(--mono);font-size:0.74rem;display:flex;flex-direction:column;gap:6px;max-height:250px;overflow-y:auto;"></div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-hdr">
        <div class="panel-title">Night-by-Night Fused Sleep Log <span style="font-size:0.75rem;color:var(--muted);font-weight:400;">(click any night to add optional rating/tags)</span></div>
      </div>
      <div style="overflow-x:auto;">
        <table class="log-table">
          <thead>
            <tr>
              <th>Night</th>
              <th>Sleep Onset</th>
              <th>Wake Time</th>
              <th>Net Sleep</th>
              <th>WASO / Awakenings</th>
              <th>Pre-Sleep Trigger</th>
              <th>Tags / Notes</th>
              <th>Confidence</th>
              <th>Score</th>
            </tr>
          </thead>
          <tbody id="nightTableBody"></tbody>
        </table>
      </div>
    </section>
    </details>
  </div>

  <dialog id="settingsModal">
    <h3 style="margin-bottom:12px;">Target Circadian Schedule</h3>
    <form id="settingsForm">
      <div class="field">
        <label>Target Nightly Sleep (hours)</label>
        <input type="number" step="0.25" min="4" max="12" id="inTargetHours" required>
      </div>
      <div class="field">
        <label>Target Bedtime (HH:MM)</label>
        <input type="time" id="inTargetBed" required>
      </div>
      <div class="field">
        <label>Target Wake Time (HH:MM)</label>
        <input type="time" id="inTargetWake" required>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:16px;">
        <button type="button" onclick="document.getElementById('settingsModal').close()">Cancel</button>
        <button type="submit" class="btn-accent">Save Targets</button>
      </div>
    </form>
  </dialog>

  <dialog id="noteModal">
    <h3 style="margin-bottom:6px;" id="noteModalTitle">Night Check-In</h3>
    <p style="font-size:0.78rem;color:var(--muted);margin-bottom:12px;">Optional context tags to correlate habits with sleep score.</p>
    <form id="noteForm">
      <input type="hidden" id="noteDate">
      <div class="field">
        <label>Subjective Feel (1 = Exhausted / Sick, 5 = Peak Rested)</label>
        <input type="number" min="1" max="5" id="noteRating" placeholder="1 - 5">
      </div>
      <div class="field">
        <label>Actual Sleep Override (hours — optional, for pre-sensor coughing/insomnia nights)</label>
        <input type="number" step="0.25" min="0" max="14" id="noteManualHours" placeholder="Leave blank for automatic sensor calculation">
      </div>
      <div class="field">
        <label>Illness &amp; Habit Tags</label>
        <div class="tag-row" id="tagChips">
          <span class="tag-chip" data-tag="influenza">🦠 Influenza / Fever</span>
          <span class="tag-chip" data-tag="coughing-insomnia">🫁 Up Coughing</span>
          <span class="tag-chip" data-tag="insomnia">🌙 Restless / Insomnia</span>
          <span class="tag-chip" data-tag="late-caffeine">☕ Late Caffeine</span>
          <span class="tag-chip" data-tag="workout">🏋️ Workout</span>
          <span class="tag-chip" data-tag="groggy">😴 Groggy</span>
          <span class="tag-chip" data-tag="rested">⚡ Rested</span>
        </div>
      </div>
      <div class="field">
        <label>Notes</label>
        <textarea rows="2" id="noteText" placeholder="Optional note..."></textarea>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
        <button type="button" onclick="document.getElementById('noteModal').close()">Close</button>
        <button type="submit" class="btn-accent">Save Note</button>
      </div>
    </form>
  </dialog>

  <script>
    const SERVER_TOKEN_HINT = {token_hint_js};
    const API_BASE = {api_base_js};
    const REMOTE_PORTAL = {remote_portal_js};
    const REMOTE_TOTP_GATE = {remote_gate_js};
    const urlParams = new URLSearchParams(window.location.search);
    function safeGetStorage(k) {{
      try {{ return localStorage.getItem(k); }} catch (e) {{ return null; }}
    }}
    function safeSetStorage(k, v) {{
      try {{ localStorage.setItem(k, v); }} catch (e) {{}}
    }}
    function safeRemoveStorage(k) {{
      try {{ localStorage.removeItem(k); }} catch (e) {{}}
    }}
    const incomingTok = urlParams.get('token') || SERVER_TOKEN_HINT || '';
    if (incomingTok) {{
      safeSetStorage('somnus_api_token', incomingTok);
    }}
    let API_TOKEN = REMOTE_PORTAL
      ? (safeGetStorage('somnus_web_session') || incomingTok || '')
      : (incomingTok || safeGetStorage('somnus_api_token') || '');

    function apiHeaders() {{
      const h = {{ 'Content-Type': 'application/json' }};
      if (API_TOKEN) h['Authorization'] = 'Bearer ' + API_TOKEN;
      return h;
    }}

    function withTokenUrl(path) {{
      const fullPath = (API_BASE && path.startsWith('/api/')) ? (API_BASE + path) : path;
      if (!API_TOKEN) return fullPath;
      const sep = fullPath.includes('?') ? '&' : '?';
      return fullPath + sep + 'token=' + encodeURIComponent(API_TOKEN);
    }}

    async function authedPost(path, payload) {{
      let res = await fetch(withTokenUrl(path), {{
        method: 'POST',
        headers: apiHeaders(),
        body: payload !== undefined ? JSON.stringify(payload) : undefined
      }});
      if (res.status === 401 && REMOTE_PORTAL) {{
        const pin = (window.prompt('Admin write protection — enter 6-digit Authenticator code to save changes:') || '').replace(/[^0-9]/g, '');
        if (pin.length === 6) {{
          const authRes = await fetch((API_BASE || '') + '/api/v1/web-auth', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{ code: pin }})
          }});
          const aj = await authRes.json().catch(() => ({{}}));
          if (authRes.ok && aj.ok && aj.session_token) {{
            API_TOKEN = aj.session_token;
            safeSetStorage('somnus_web_session', aj.session_token);
            res = await fetch(withTokenUrl(path), {{
              method: 'POST',
              headers: apiHeaders(),
              body: payload !== undefined ? JSON.stringify(payload) : undefined
            }});
          }}
        }}
      }}
      return res;
    }}

    function fmtDur(min) {{
      if (min == null) return '--';
      const m = Math.max(0, Math.round(min));
      return Math.floor(m / 60) + 'h ' + String(m % 60).padStart(2, '0') + 'm';
    }}

    function scoreClass(sc) {{
      if (sc == null) return '';
      return sc >= 78 ? 'sc-hi' : (sc >= 60 ? 'sc-mid' : 'sc-low');
    }}

    function modToWindowPct(mod, boundaryHour) {{
      if (mod == null) return 0;
      const bMin = boundaryHour * 60;
      let rel = mod - bMin;
      if (rel < 0) rel += 1440;
      return Math.max(0, Math.min(100, (rel / 1440) * 100));
    }}

    let currentReport = null;
    let currentStatus = null;
    let currentEnvHistory = null;
    let selectedNightDate = null;
    let selectedAranetDevice = '';
    let useCelsius = safeGetStorage('somnus_use_celsius') === '1';

    function syncAranetDeviceSelector(st, rep, envHist) {{
      const sel = document.getElementById('aranetDeviceSelect');
      if (!sel) return;
      const rawDevs = (st && st.aranet4 && Array.isArray(st.aranet4.devices))
        ? st.aranet4.devices
        : ((envHist && Array.isArray(envHist.devices))
          ? envHist.devices
          : ((rep && rep.environment && Array.isArray(rep.environment.devices)) ? rep.environment.devices : []));
      if (!rawDevs || rawDevs.length <= 1) {{
        sel.style.display = 'none';
        return;
      }}
      const activeDev = selectedAranetDevice
        || (st && st.aranet4 && st.aranet4.selected_device)
        || (envHist && envHist.selected_device)
        || (rep && rep.environment && rep.environment.selected_device)
        || (rep && rep.config && rep.config.aranet4_device)
        || '';
      sel.style.display = 'inline-flex';
      sel.innerHTML = rawDevs.map(d => {{
        const name = typeof d === 'string' ? d : String(d.device_name || d.name || '');
        if (!name) return '';
        let meta = '';
        if (d && typeof d === 'object' && d.avg_temp_f != null && Number.isFinite(Number(d.avg_temp_f))) {{
          const tf = Number(d.avg_temp_f);
          meta = useCelsius ? ` (${{((tf - 32) * 5 / 9).toFixed(1)}}°C)` : ` (${{tf.toFixed(1)}}°F)`;
        }} else if (d && typeof d === 'object' && d.count != null) {{
          meta = ` (${{d.count}})`;
        }}
        const isSel = name === activeDev;
        const safeVal = name.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
        const safeTxt = (`🌿 ${{name}}${{meta}}`).replace(/&/g, '&amp;').replace(/</g, '&lt;');
        return `<option value="${{safeVal}}" ${{isSel ? 'selected' : ''}}>${{safeTxt}}</option>`;
      }}).join('');
    }}

    async function fetchStatusFast() {{
      try {{
        const devQ = selectedAranetDevice ? `?device=${{encodeURIComponent(selectedAranetDevice)}}` : '';
        const stRes = await fetch(withTokenUrl(`/api/v1/status${{devQ}}`), {{ headers: apiHeaders() }});
        if (stRes.ok) {{
          const st = await stRes.json();
          currentStatus = st;
          renderStatus(st);
          renderRecentEvents(st);
          syncAranetDeviceSelector(st, currentReport, currentEnvHistory);
        }}
      }} catch (e) {{}}
    }}

    async function loadDashboard() {{
      fetchStatusFast();
      const days = document.getElementById('daysSelect').value || 14;
      const envHours = document.getElementById('envHoursSelect').value || 72;
      const devParam = selectedAranetDevice ? `&device=${{encodeURIComponent(selectedAranetDevice)}}` : '';
      const [repRes, envRes] = await Promise.all([
        fetch(withTokenUrl(`/api/v1/report?days=${{days}}${{devParam}}`), {{ headers: apiHeaders() }}),
        fetch(withTokenUrl(`/api/v1/aranet/history?hours=${{envHours}}${{devParam}}`), {{ headers: apiHeaders() }})
      ]);
      if (repRes.status === 401 && REMOTE_TOTP_GATE) {{
        lockRemotePortal('Session expired — enter 6-digit code to unlock.');
        return;
      }}
      if (!repRes.ok) return;
      const rep = await repRes.json();
      const envHist = envRes.ok ? await envRes.json() : null;
      currentReport = rep;
      currentEnvHistory = envHist;
      syncAranetDeviceSelector(currentStatus, rep, envHist);
      const validNights = (rep.nights || []).filter(n => n.sleep_start_mod != null);
      if (!selectedNightDate || !validNights.some(n => n.night_date === selectedNightDate)) {{
        selectedNightDate = validNights.length ? validNights[validNights.length - 1].night_date : null;
      }}
      renderKpis(rep);
      renderPrimaryPolysomnogram(rep, envHist, currentStatus || {{}});
      renderHypnogram(rep);
      renderGranularInspector(rep);
      renderAranetPanel(rep, envHist);
      renderDurationChart(rep);
      renderWeekdayChart(rep);
      renderInsights(rep);
      renderTable(rep);
    }}

    function renderStatus(st) {{
      const pcPill = document.getElementById('pcPill');
      const phPill = document.getElementById('phonePill');
      const banner = document.getElementById('pairBanner');
      const upgBanner = document.getElementById('upgradeApkBanner');
      if (st.pc_live) {{
        const stLbl = st.pc_live.display_asleep ? 'DISPLAYS ASLEEP' :
          (st.pc_live.media_apps && st.pc_live.media_apps.length ? 'MEDIA: ' + st.pc_live.media_apps[0] : 'AWAKE');
        pcPill.innerHTML = `<span class="dot"></span> PC: ${{stLbl}}`;
        pcPill.className = 'pill ok';
      }}
      if (st.phone && st.phone.paired) {{
        const epCnt = st.phone.biometric_epochs || 0;
        const last = st.phone.last_summary || {{}};
        const bat = (last.payload && last.payload.battery != null) ? ` &bull; ${{last.payload.battery}}%` : '';
        const modeTxt = epCnt > 0 ? `COUGH+ACTIGRAPHY (${{epCnt}}m)` : `LINKED${{bat}}`;
        phPill.innerHTML = `<span class="dot"></span> ANDROID: ${{modeTxt}}`;
        phPill.className = 'pill ok';
        banner.classList.remove('visible');
        if (upgBanner) upgBanner.classList.toggle('visible', !REMOTE_PORTAL && epCnt === 0);
      }} else {{
        phPill.innerHTML = '<span class="dot"></span> ANDROID: UNPAIRED';
        phPill.className = 'pill warn';
        banner.classList.toggle('visible', !REMOTE_PORTAL);
        if (upgBanner) upgBanner.classList.remove('visible');
      }}
      const arPill = document.getElementById('aranetPill');
      if (arPill) {{
        const ar = st.aranet4 && st.aranet4.latest ? st.aranet4.latest : null;
        if (ar) {{
          const tStr = useCelsius ? `${{Number(ar.temp_c).toFixed(1)}}°C` : `${{Number(ar.temp_f).toFixed(1)}}°F`;
          arPill.innerHTML = `<span class="dot"></span> 🌿 ${{ar.co2_ppm}} ppm &bull; ${{tStr}} &bull; ${{ar.humidity_pct}}% RH`;
          arPill.className = (ar.co2_ppm < 1000 && ar.humidity_pct >= 38) ? 'pill ok' : 'pill warn';
        }} else {{
          arPill.innerHTML = '<span class="dot"></span> ARANET4: NO BLE DATA';
          arPill.className = 'pill';
        }}
      }}
      if (st.counts) {{
        document.getElementById('eventCountLbl').textContent =
          `${{st.counts.total}} events &bull; ${{st.counts.epochs || 0}} 1m epochs &bull; ${{st.counts.env_readings || 0}} Aranet4`;
      }}
    }}

    function renderKpis(rep) {{
      const s = rep.summary;
      document.getElementById('kScore').textContent = s.avg_score != null ? `${{s.avg_score}}/100` : '--';
      document.getElementById('kScoreSub').textContent = s.avg_score_7d != null ? `7-night score: ${{s.avg_score_7d}}/100` : 'Awaiting completed nights';
      document.getElementById('kDur').textContent = s.avg_sleep_hhmm || '--';
      document.getElementById('kDurSub').textContent = `7-night avg: ${{s.avg_sleep_7d_hhmm || '--'}} (target ${{rep.config.target_sleep_hours}}h)`;
      document.getElementById('kWin').innerHTML = `${{s.avg_bedtime_hhmm || '--:--'}} &rarr; ${{s.avg_wake_hhmm || '--:--'}}`;
      document.getElementById('kWinSub').textContent = s.bedtime_sd_minutes != null ? `Bed ±${{Math.round(s.bedtime_sd_minutes)}}m &bull; Wake ±${{Math.round(s.wake_sd_minutes || 0)}}m` : 'Circular vector mean';
      document.getElementById('kMid').textContent = s.avg_midpoint_hhmm || '--:--';
      const jl = s.social_jetlag_minutes != null ? ` &bull; Jetlag ${{s.social_jetlag_minutes >= 0 ? '+' : ''}}${{Math.round(s.social_jetlag_minutes)}}m` : '';
      document.getElementById('kMidSub').textContent = `Consistency ${{s.consistency_index || '--'}}/100${{jl}}`;
      document.getElementById('kDebt').textContent = `${{(s.sleep_debt_7d_hours || 0).toFixed(1)}}h`;
      document.getElementById('kDebtSub').textContent = `14-night deficit: ${{(s.sleep_debt_14d_hours || 0).toFixed(1)}}h`;
      document.getElementById('kMedia').textContent = `${{s.late_media_nights_pct || 0}}%`;
      document.getElementById('kMediaSub').textContent = s.phone_fused_nights > 0
        ? `Avg post-PC phone: +${{Math.round(s.avg_post_pc_phone_minutes)}}m`
        : `${{s.post_midnight_bed_pct || 0}}% post-midnight onsets`;
      document.getElementById('targetBadge').textContent = `Target: ${{rep.config.target_sleep_hours}}h (${{rep.config.target_bedtime}}-${{rep.config.target_wake}})`;
    }}

    function renderHypnogram(rep) {{
      const wrap = document.getElementById('hypnoRows');
      wrap.innerHTML = '';
      const bHour = rep.config.day_boundary_hour || 16;
      const [tbH, tbM] = (rep.config.target_bedtime || '00:30').split(':').map(Number);
      const [twH, twM] = (rep.config.target_wake || '08:30').split(':').map(Number);
      const tbPct = modToWindowPct(tbH * 60 + tbM, bHour);
      const twPct = modToWindowPct(twH * 60 + twM, bHour);

      const nights = [...(rep.nights || [])].reverse();
      for (const n of nights) {{
        const row = document.createElement('div');
        row.className = 'hypno-row' + (n.night_date === selectedNightDate ? ' selected-row' : '');
        row.onclick = () => {{
          selectedNightDate = n.night_date;
          renderPrimaryPolysomnogram(rep, currentEnvHistory, currentStatus || {{}});
          renderHypnogram(rep);
          renderGranularInspector(rep);
        }};
        const cells = (n.ribbon_48 || []).map(c => `<div class="cell-${{c}}"></div>`).join('');
        let overlay = `<div class="target-guide" style="left:${{tbPct}}%" title="Target Bedtime"></div>` +
                      `<div class="target-guide" style="left:${{twPct}}%" title="Target Wake"></div>`;
        const g = n.granular || {{}};
        if (n.sleep_start_mod != null && n.window_minutes != null && n.status !== 'away_untracked') {{
          const left = modToWindowPct(n.sleep_start_mod, bHour);
          const width = Math.min(100 - left, (n.window_minutes / 1440) * 100);
          const barCls = g.has_biometrics ? 'sleep-bar-verified' :
            (g.has_symptom_override ? 'sleep-bar-disrupted' : 'sleep-bar-unverified');
          overlay += `<div class="${{barCls}}" style="left:${{left}}%;width:${{Math.max(1, width)}}%"></div>`;
        }}
        const durTxt = n.status === 'sleeping_now' ? 'SLEEPING' :
          (n.status === 'away_untracked' ? 'AWAY' : fmtDur(n.net_sleep_minutes));
        const sc = n.score ? n.score.total : null;
        const scHtml = sc != null ? `<span class="score-badge ${{scoreClass(sc)}}">${{sc}}</span>` :
          `<span style="color:var(--muted);font-size:0.7rem;">${{n.status === 'in_progress' || n.status === 'sleeping_now' ? 'LIVE' : '--'}}</span>`;
        const tierHint = g.has_biometrics ? `Coughs: ${{g.cough_total}} (${{g.coughs_per_hour}}/h)` :
          (g.has_symptom_override ? 'Illness/Manual Override' : 'PC-Only Unverified');
        row.title = `${{n.night_date}} (${{n.weekday}}): ${{n.sleep_start_hhmm}} -> ${{n.wake_hhmm}} | Est Sleep ${{durTxt}} (${{n.sleep_efficiency_pct || '--'}}% eff) | ${{tierHint}}`;
        row.innerHTML = `
          <div><strong style="color:#fff">${{n.night_date.slice(5)}}</strong> <span style="color:var(--muted)">${{n.weekday}}</span></div>
          <div class="track">${{cells}}${{overlay}}</div>
          <div style="text-align:right;color:var(--text)">${{durTxt}}</div>
          <div style="text-align:right">${{scHtml}}</div>
        `;
        wrap.appendChild(row);
      }}
    }}

    function renderGranularInspector(rep) {{
      const sel = document.getElementById('inspectNightSelect');
      const strip = document.getElementById('granularSummaryStrip');
      const notice = document.getElementById('granularNotice');
      const svgWrap = document.getElementById('granularSvgWrap');
      const valid = [...(rep.nights || [])].filter(n => n.sleep_start_mod != null).reverse();
      if (!valid.length) {{
        sel.innerHTML = '';
        strip.innerHTML = '';
        notice.innerHTML = '<span style="color:var(--muted);font-size:0.82rem;">No overnight windows available yet.</span>';
        svgWrap.innerHTML = '';
        return;
      }}
      sel.innerHTML = valid.map(n =>
        `<option value="${{n.night_date}}" ${{n.night_date === selectedNightDate ? 'selected' : ''}}>${{n.night_date}} (${{n.weekday}}) — ${{fmtDur(n.net_sleep_minutes)}}</option>`
      ).join('');
      const n = valid.find(x => x.night_date === selectedNightDate) || valid[0];
      const g = n.granular || {{}};
      const sm = g.stage_minutes || {{}};
      document.getElementById('btnEditSelectedNight').onclick = () => openNoteModal(n);

      const ne = n.environment || {{}};
      const envCardVal = ne.has_env
        ? `${{ne.co2_mean_ppm}} ppm &bull; ${{useCelsius ? Number(ne.temp_mean_c).toFixed(1) + '°C' : Number(ne.temp_mean_f).toFixed(1) + '°F'}}`
        : 'Pre-Aranet4';
      const envCardSub = ne.has_env
        ? `Peak ${{ne.co2_peak_ppm}} ppm &bull; ${{ne.humidity_mean_pct}}% RH (Score ${{ne.microclimate_score ? ne.microclimate_score.total : '--'}})`
        : 'Import CSV to backfill past nights';

      strip.innerHTML = `
        <div class="kpi" style="padding:10px 12px;"><span class="kpi-lbl">Sleep Efficiency</span><div class="kpi-val" style="font-size:1.2rem;">${{n.sleep_efficiency_pct != null ? Math.round(n.sleep_efficiency_pct) + '%' : '--'}}</div><span class="kpi-sub">${{fmtDur(n.net_sleep_minutes)}} of ${{fmtDur(n.window_minutes)}} in bed</span></div>
        <div class="kpi" style="padding:10px 12px;"><span class="kpi-lbl">Deep Stillness</span><div class="kpi-val" style="font-size:1.2rem;color:var(--emerald);">${{g.has_biometrics ? fmtDur(sm.deep_stillness) : '--'}}</div><span class="kpi-sub">Light sleep: ${{g.has_biometrics ? fmtDur(sm.light_sleep) : '--'}}</span></div>
        <div class="kpi" style="padding:10px 12px;"><span class="kpi-lbl">Restless / Toss-Turn</span><div class="kpi-val" style="font-size:1.2rem;color:var(--amber);">${{g.has_biometrics ? (sm.restless || 0) + 'm' : '--'}}</div><span class="kpi-sub">Motion avg: ${{g.avg_motion_mg != null ? g.avg_motion_mg + ' mg' : 'No accel'}}</span></div>
        <div class="kpi" style="padding:10px 12px;"><span class="kpi-lbl">Cough / Respiratory</span><div class="kpi-val" style="font-size:1.2rem;color:var(--coral);">${{g.has_biometrics ? g.cough_total + ' bursts' : (g.has_symptom_override ? 'Flu Override' : 'Unmonitored')}}</div><span class="kpi-sub">${{g.has_biometrics ? g.coughs_per_hour + ' coughs/hr &bull; ' + (sm.awake_cough || 0) + 'm awake' : 'Dormant daytime / awaits night'}}</span></div>
        <div class="kpi" style="padding:10px 12px;"><span class="kpi-lbl">Bedroom Air (Aranet4)</span><div class="kpi-val" style="font-size:1.12rem;color:var(--cyan);">${{envCardVal}}</div><span class="kpi-sub">${{envCardSub}}</span></div>
      `;

      const note = n.note || {{}};
      if (g.has_biometrics) {{
        const bouts = (g.cough_bouts || []).map(b => `${{b.start_hhmm}}&ndash;${{b.end_hhmm}} (${{b.coughs}} coughs)`).join(', ');
        notice.innerHTML = `<div style="padding:10px 13px;border-radius:8px;background:rgba(52,211,153,0.09);border:1px solid rgba(52,211,153,0.35);font-size:0.8rem;">
          <strong style="color:var(--emerald)">✓ Bedside Biometric Sensor Verified (${{g.epoch_coverage_pct}}% 1m coverage)</strong>
          ${{bouts ? '<br><span style="color:var(--coral)">Detected coughing bouts: ' + bouts + '</span>' : '<br><span style="color:var(--muted)">Zero multi-cough bouts detected during this sleep window.</span>'}}
        </div>`;
      }} else if (g.has_symptom_override) {{
        notice.innerHTML = `<div style="padding:10px 13px;border-radius:8px;background:rgba(251,113,133,0.11);border:1px solid rgba(251,113,133,0.45);font-size:0.8rem;">
          <strong style="color:var(--coral)">⚠️ Pre-Sensor Disrupted Night (${{(note.tags || []).join(', ') || 'symptom override'}})</strong> —
          PC monitors were off <code>${{n.sleep_start_hhmm}} &rarr; ${{n.wake_hhmm}}</code> (${{fmtDur(n.window_minutes)}}), adjusted to <strong>${{fmtDur(n.net_sleep_minutes)}}</strong> actual sleep (${{Math.round(n.sleep_efficiency_pct || 0)}}% efficiency, WASO ${{fmtDur(n.waso_minutes)}}). ${{note.notes ? '<em>' + note.notes + '</em>' : ''}}
        </div>`;
      }} else {{
        notice.innerHTML = `<div style="padding:10px 13px;border-radius:8px;background:var(--bg-elev);border:1px solid var(--border);font-size:0.8rem;color:var(--muted);">
          <strong>PC-Only Unverified Window:</strong> Only desktop DPMS display-off state was available on ${{n.night_date}}. Keep the Somnus Fuse v1.2 app open/running beside your bed tonight for 1-minute cough, lux &amp; mattress actigraphy stages.
        </div>`;
      }}

      const bins = g.hypnogram_5m || [];
      if (!bins.length) {{ svgWrap.innerHTML = ''; return; }}
      const hasBinEnv = bins.some(b => b.co2_ppm != null);
      const W = 820, H = hasBinEnv ? 292 : 215, padL = 78, padR = 16, topT = 14, hypH = 96, gapY = 20, spkH = 52;
      const plotW = W - padL - padR;
      const stepX = plotW / bins.length;
      const stageY = {{
        'awake_device': topT + 8,
        'awake_cough': topT + 26,
        'restless': topT + 48,
        'light_sleep': topT + 70,
        'unverified_quiet': topT + 70,
        'deep_stillness': topT + 90
      }};
      const stageColor = {{
        'awake_device': '#c084fc',
        'awake_cough': '#fb7185',
        'restless': '#fbbf24',
        'light_sleep': '#60a5fa',
        'unverified_quiet': '#64748b',
        'deep_stillness': '#34d399'
      }};

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;min-width:560px;height:auto;">`;
      const labels = [
        ['Awake', stageY.awake_device, '#c084fc'],
        ['Cough', stageY.awake_cough, '#fb7185'],
        ['Restless', stageY.restless, '#fbbf24'],
        ['Light', stageY.light_sleep, '#60a5fa'],
        ['Deep', stageY.deep_stillness, '#34d399']
      ];
      for (const [txt, y, col] of labels) {{
        svg += `<line x1="${{padL}}" y1="${{y}}" x2="${{W - padR}}" y2="${{y}}" stroke="#162642" stroke-width="1"/>`;
        svg += `<text x="${{padL - 8}}" y="${{y + 4}}" fill="${{col}}" font-size="10" font-family="monospace" text-anchor="end">${{txt}}</text>`;
      }}

      // Staircase hypnogram path + colored stage segments
      let prevY = null;
      const spkBaseY = topT + hypH + gapY + spkH;
      svg += `<line x1="${{padL}}" y1="${{spkBaseY}}" x2="${{W - padR}}" y2="${{spkBaseY}}" stroke="#1d3152" stroke-width="1"/>`;
      svg += `<text x="${{padL - 8}}" y="${{spkBaseY - spkH / 2 + 4}}" fill="#fb7185" font-size="10" font-family="monospace" text-anchor="end">Coughs</text>`;

      const envTopY = spkBaseY + 16;
      const envH = 54;
      const envBaseY = envTopY + envH;
      const envCo2Vals = bins.filter(b => b.co2_ppm != null).map(b => b.co2_ppm);
      const minBinCo2 = envCo2Vals.length ? Math.min(400, ...envCo2Vals) : 400;
      const maxBinCo2 = envCo2Vals.length ? Math.max(1100, ...envCo2Vals) : 1200;
      if (hasBinEnv) {{
        svg += `<line x1="${{padL}}" y1="${{envBaseY}}" x2="${{W - padR}}" y2="${{envBaseY}}" stroke="#1d3152" stroke-width="1"/>`;
        svg += `<text x="${{padL - 8}}" y="${{envTopY + 16}}" fill="#34d399" font-size="9.5" font-family="monospace" text-anchor="end">CO2 ppm</text>`;
        svg += `<text x="${{padL - 8}}" y="${{envTopY + 34}}" fill="#38bdf8" font-size="9.5" font-family="monospace" text-anchor="end">RH %</text>`;
      }}

      const maxCoughBin = Math.max(4, ...bins.map(b => b.coughs || 0));
      const maxMotBin = Math.max(40, ...bins.map(b => b.motion_mg || 0));
      let motPts = [];
      let co2Pts = [];
      let rhPts = [];

      bins.forEach((b, i) => {{
        const x0 = padL + i * stepX;
        const x1 = x0 + stepX;
        const xm = x0 + stepX / 2;
        const y = stageY[b.stage] || stageY.light_sleep;
        const col = stageColor[b.stage] || '#60a5fa';
        if (prevY !== null && prevY !== y) {{
          svg += `<line x1="${{x0.toFixed(1)}}" y1="${{prevY}}" x2="${{x0.toFixed(1)}}" y2="${{y}}" stroke="#475569" stroke-width="1.4"/>`;
        }}
        svg += `<line x1="${{x0.toFixed(1)}}" y1="${{y}}" x2="${{x1.toFixed(1)}}" y2="${{y}}" stroke="${{col}}" stroke-width="3.4"/>`;
        prevY = y;

        if ((b.coughs || 0) > 0) {{
          const bh = Math.min(spkH, (b.coughs / maxCoughBin) * spkH);
          svg += `<rect x="${{(x0 + 0.5).toFixed(1)}}" y="${{(spkBaseY - bh).toFixed(1)}}" width="${{Math.max(2, stepX - 1).toFixed(1)}}" height="${{bh.toFixed(1)}}" fill="#fb7185" rx="1.5"><title>${{b.hhmm}}: ${{b.coughs}} coughs</title></rect>`;
        }}
        const my = spkBaseY - Math.min(spkH, ((b.motion_mg || 0) / maxMotBin) * spkH);
        motPts.push(`${{xm.toFixed(1)}},${{my.toFixed(1)}}`);

        if (b.co2_ppm != null) {{
          const cy = envBaseY - ((b.co2_ppm - minBinCo2) / Math.max(100, maxBinCo2 - minBinCo2)) * envH;
          co2Pts.push(`${{xm.toFixed(1)}},${{cy.toFixed(1)}}`);
        }}
        if (b.humidity_pct != null) {{
          const hy = envBaseY - (Math.min(100, Math.max(0, b.humidity_pct)) / 100) * envH;
          rhPts.push(`${{xm.toFixed(1)}},${{hy.toFixed(1)}}`);
        }}

        if (i % Math.max(1, Math.floor(bins.length / 8)) === 0) {{
          svg += `<text x="${{x0.toFixed(1)}}" y="${{H - 6}}" fill="#88a0c4" font-size="10" font-family="monospace" text-anchor="middle">${{b.hhmm}}</text>`;
        }}
      }});
      if (motPts.length > 1 && g.has_biometrics) {{
        svg += `<polyline fill="none" stroke="#818cf8" stroke-width="1.5" opacity="0.85" points="${{motPts.join(' ')}}"/>`;
      }}
      if (co2Pts.length > 1) {{
        svg += `<polyline fill="none" stroke="#34d399" stroke-width="1.9" points="${{co2Pts.join(' ')}}"/>`;
      }}
      if (rhPts.length > 1) {{
        svg += `<polyline fill="none" stroke="#38bdf8" stroke-width="1.6" stroke-dasharray="4 3" points="${{rhPts.join(' ')}}"/>`;
      }}
      svg += `</svg>`;
      svgWrap.innerHTML = svg;
    }}

    function renderAranetPanel(rep, envHist) {{
      const kpiEl = document.getElementById('aranetKpiStrip');
      const chartEl = document.getElementById('aranetChartsWrap');
      const envOv = (rep && rep.environment) || {{}};
      const latest = (envHist && envHist.latest) || envOv.latest || null;
      const series = (envHist && envHist.series && envHist.series.length ? envHist.series : (envOv.series_72h || []));
      const totalStored = (envHist && envHist.total_stored != null) ? envHist.total_stored : (envOv.total_readings || 0);

      if (!latest && !series.length) {{
        kpiEl.innerHTML = '';
        chartEl.innerHTML = `<div style="padding:18px;background:var(--bg-elev);border:1px dashed var(--border-hi);border-radius:10px;font-size:0.83rem;color:var(--muted);">
          <strong style="color:var(--text)">Waiting for Aranet4 BLE Broadcast or CSV History Import</strong><br>
          Ensure <em>Smart Home Integration</em> is enabled in your Aranet4 app settings, then click <strong>🔄 Scan BLE Now</strong> above (zero PIN pairing required) — or click <strong>📥 Import Aranet4 CSV</strong> to load up to 10+ days of historical temperature, humidity &amp; CO₂ curves immediately.
        </div>`;
        return;
      }}

      const co2List = series.map(p => p.co2_ppm);
      const tfList = series.map(p => p.temp_f);
      const tcList = series.map(p => p.temp_c);
      const rhList = series.map(p => p.humidity_pct);

      const curCo2 = latest ? latest.co2_ppm : series[series.length - 1].co2_ppm;
      const curTf = latest ? Number(latest.temp_f) : Number(series[series.length - 1].temp_f);
      const curTc = latest ? Number(latest.temp_c) : Number(series[series.length - 1].temp_c);
      const curRh = latest ? latest.humidity_pct : series[series.length - 1].humidity_pct;
      const curPr = latest ? Number(latest.pressure_hpa || 0) : Number(series[series.length - 1].pressure_hpa || 0);
      const mc = (latest && latest.microclimate_score) ? latest.microclimate_score : null;

      const co2Col = curCo2 < 800 ? 'var(--emerald)' : (curCo2 < 1000 ? 'var(--cyan)' : (curCo2 < 1400 ? 'var(--amber)' : 'var(--coral)'));
      const tempOk = curTf >= 63.0 && curTf <= 68.5;
      const tempCol = tempOk ? 'var(--emerald)' : (curTf <= 72.0 ? 'var(--amber)' : 'var(--coral)');
      const rhOk = curRh >= 40 && curRh <= 55;
      const rhCol = rhOk ? 'var(--emerald)' : (curRh >= 34 ? 'var(--amber)' : 'var(--coral)');

      const tDisplay = useCelsius ? `${{curTc.toFixed(1)}}°C` : `${{curTf.toFixed(1)}}°F`;
      const tAlt = useCelsius ? `${{curTf.toFixed(1)}}°F` : `${{curTc.toFixed(1)}}°C`;
      const tRange = series.length
        ? (useCelsius
            ? `Range ${{Math.min(...tcList).toFixed(1)}}&ndash;${{Math.max(...tcList).toFixed(1)}}°C (ideal 17.2&ndash;20.3°C)`
            : `Range ${{Math.min(...tfList).toFixed(1)}}&ndash;${{Math.max(...tfList).toFixed(1)}}°F (ideal 63&ndash;68.5°F)`)
        : 'Sleep zone: 63&ndash;68.5°F';

      kpiEl.innerHTML = `
        <div class="kpi" style="padding:11px 14px;">
          <span class="kpi-lbl">CO₂ Concentration</span>
          <div class="kpi-val" style="font-size:1.4rem;color:${{co2Col}};">${{curCo2}} <span style="font-size:0.82rem;font-weight:600;">ppm</span></div>
          <span class="kpi-sub">${{co2List.length ? 'Window ' + Math.min(...co2List) + '&ndash;' + Math.max(...co2List) + ' ppm' : 'Target &lt;800&ndash;1000 ppm'}}</span>
        </div>
        <div class="kpi" style="padding:11px 14px;">
          <span class="kpi-lbl">Bedroom Temperature</span>
          <div class="kpi-val" style="font-size:1.4rem;color:${{tempCol}};">${{tDisplay}} <span style="font-size:0.8rem;color:var(--muted);font-weight:500;">(${{tAlt}})</span></div>
          <span class="kpi-sub">${{tRange}}</span>
        </div>
        <div class="kpi" style="padding:11px 14px;">
          <span class="kpi-lbl">Relative Humidity</span>
          <div class="kpi-val" style="font-size:1.4rem;color:${{rhCol}};">${{curRh}}% <span style="font-size:0.82rem;font-weight:600;">RH</span></div>
          <span class="kpi-sub">${{curRh < 40 ? 'Dry (&lt;40% irritates flu airways)' : 'Airway target 40&ndash;55% RH'}} &bull; ${{rhList.length ? Math.min(...rhList) + '&ndash;' + Math.max(...rhList) + '%' : ''}}</span>
        </div>
        <div class="kpi" style="padding:11px 14px;">
          <span class="kpi-lbl">Sleep Microclimate Score</span>
          <div class="kpi-val" style="font-size:1.4rem;color:#fff;">${{mc ? mc.total + '/100' : '--'}}</div>
          <span class="kpi-sub">${{curPr > 0 ? curPr.toFixed(1) + ' hPa &bull; ' : ''}}${{latest && latest.battery_pct >= 0 ? 'Bat ' + latest.battery_pct + '% &bull; ' : ''}}${{totalStored}} 1m samples</span>
        </div>
      `;

      function buildMetricSvg(opts) {{
        const W = 860, H = 152, padL = 58, padR = 18, padT = 18, padB = 26;
        const plotW = W - padL - padR, plotH = H - padT - padB;
        const pts = series.length ? series : [{{
          label: 'Live',
          hhmm: new Date().toTimeString().slice(0, 5),
          val: opts.liveVal
        }}];
        const vals = series.length ? series.map(opts.getVal) : [opts.liveVal];
        const minV = Math.min(opts.minFloor, ...vals);
        const maxV = Math.max(opts.maxCeil, ...vals);
        const span = Math.max(1e-3, maxV - minV);
        const yOf = v => padT + plotH - ((v - minV) / span) * plotH;
        const xOf = idx => pts.length === 1 ? (padL + plotW / 2) : (padL + (idx / (pts.length - 1)) * plotW);

        let s = `<div style="margin-bottom:12px;">` +
          `<div style="display:flex;justify-content:space-between;align-items:center;font-size:0.74rem;font-family:var(--mono);margin-bottom:3px;">` +
          `<strong style="color:${{opts.stroke}}">${{opts.title}}</strong>` +
          `<span style="color:var(--muted)">${{opts.bandLabel}}</span></div>` +
          `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;min-width:560px;height:auto;background:#08101e;border:1px solid rgba(29,49,82,0.7);border-radius:8px;">`;

        // Optimal sleep zone shaded band
        if (opts.bandLow != null && opts.bandHigh != null) {{
          const byTop = yOf(Math.min(maxV, opts.bandHigh));
          const byBot = yOf(Math.max(minV, opts.bandLow));
          if (byBot > byTop) {{
            s += `<rect x="${{padL}}" y="${{byTop.toFixed(1)}}" width="${{plotW}}" height="${{(byBot - byTop).toFixed(1)}}" fill="${{opts.bandFill}}" opacity="0.11"/>`;
          }}
        }}

        // Horizontal gridlines (4 ticks)
        for (let k = 0; k <= 3; k++) {{
          const gv = minV + (span * k) / 3;
          const gy = yOf(gv);
          s += `<line x1="${{padL}}" y1="${{gy.toFixed(1)}}" x2="${{W - padR}}" y2="${{gy.toFixed(1)}}" stroke="#15243d" stroke-width="1"/>`;
          s += `<text x="${{padL - 7}}" y="${{(gy + 3.5).toFixed(1)}}" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="end">${{opts.fmtTick(gv)}}</text>`;
        }}

        // Reference threshold lines
        for (const th of (opts.thresholds || [])) {{
          if (th.v >= minV && th.v <= maxV) {{
            const ty = yOf(th.v);
            s += `<line x1="${{padL}}" y1="${{ty.toFixed(1)}}" x2="${{W - padR}}" y2="${{ty.toFixed(1)}}" stroke="${{th.color}}" stroke-dasharray="4 4" stroke-width="1.2"/>`;
            s += `<text x="${{W - padR - 4}}" y="${{(ty - 4).toFixed(1)}}" fill="${{th.color}}" font-size="9" font-family="monospace" text-anchor="end">${{th.label}}</text>`;
          }}
        }}

        if (pts.length === 1) {{
          const vy = yOf(vals[0]);
          const cx = padL + plotW / 2;
          s += `<line x1="${{padL}}" y1="${{vy.toFixed(1)}}" x2="${{W - padR}}" y2="${{vy.toFixed(1)}}" stroke="${{opts.stroke}}" stroke-width="1.8" stroke-dasharray="6 4" opacity="0.7"/>`;
          s += `<circle cx="${{cx.toFixed(1)}}" cy="${{vy.toFixed(1)}}" r="5.5" fill="${{opts.stroke}}" stroke="#060b14" stroke-width="1.5"><title>${{pts[0].label}}: ${{opts.fmtTick(vals[0])}}</title></circle>`;
          s += `<text x="${{cx.toFixed(1)}}" y="${{H - 7}}" fill="#88a0c4" font-size="10" font-family="monospace" text-anchor="middle">${{pts[0].label || pts[0].hhmm}} (live BLE capture started — 1m curve builds automatically)</text>`;
        }} else {{
          const coords = vals.map((v, i) => [xOf(i), yOf(v)]);
          const poly = coords.map(c => `${{c[0].toFixed(1)}},${{c[1].toFixed(1)}}`).join(' ');
          const area = `${{coords[0][0].toFixed(1)}},${{(padT + plotH).toFixed(1)}} ` + poly + ` ${{coords[coords.length - 1][0].toFixed(1)}},${{(padT + plotH).toFixed(1)}}`;
          s += `<polygon points="${{area}}" fill="${{opts.stroke}}" opacity="0.13"/>`;
          s += `<polyline fill="none" stroke="${{opts.stroke}}" stroke-width="2.2" points="${{poly}}"/>`;
          const dotStride = Math.max(1, Math.floor(pts.length / 48));
          const lblStep = Math.max(1, Math.floor(pts.length / 7));
          coords.forEach((c, i) => {{
            const p = pts[i];
            if (i % dotStride === 0 || i === pts.length - 1) {{
              const tip = `${{p.label}}: ${{p.co2_ppm}} ppm CO2 | ${{useCelsius ? Number(p.temp_c).toFixed(1) + '°C' : Number(p.temp_f).toFixed(1) + '°F'}} | ${{p.humidity_pct}}% RH`;
              s += `<circle cx="${{c[0].toFixed(1)}}" cy="${{c[1].toFixed(1)}}" r="${{i === pts.length - 1 ? 4.2 : 2.6}}" fill="${{opts.stroke}}"><title>${{tip}}</title></circle>`;
            }}
            if (i % lblStep === 0 || i === pts.length - 1) {{
              s += `<text x="${{c[0].toFixed(1)}}" y="${{H - 7}}" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="middle">${{p.label}}</text>`;
            }}
          }});
        }}
        s += `</svg></div>`;
        return s;
      }}

      const co2Svg = buildMetricSvg({{
        title: 'CO₂ Concentration (ppm)',
        bandLabel: 'Optimal Sleep Ventilation < 800 ppm (Stuffy > 1000 ppm)',
        stroke: '#34d399',
        bandLow: 400,
        bandHigh: 800,
        bandFill: '#34d399',
        minFloor: 400,
        maxCeil: 1200,
        liveVal: curCo2,
        getVal: p => p.co2_ppm,
        fmtTick: v => Math.round(v) + '',
        thresholds: [
          {{ v: 1000, color: '#fbbf24', label: '1000 ppm ventilation threshold' }},
          {{ v: 1400, color: '#fb7185', label: '1400 ppm poor air' }}
        ]
      }});

      const tempSvg = buildMetricSvg(useCelsius ? {{
        title: 'Bedroom Temperature (°C)',
        bandLabel: 'Optimal Core-Cooling Sleep Zone: 17.2°C – 20.3°C',
        stroke: '#fbbf24',
        bandLow: 17.2,
        bandHigh: 20.3,
        bandFill: '#34d399',
        minFloor: 15.5,
        maxCeil: 24.5,
        liveVal: curTc,
        getVal: p => Number(p.temp_c),
        fmtTick: v => v.toFixed(1) + '°',
        thresholds: [{{ v: 20.3, color: '#34d399', label: '20.3°C upper sleep target' }}]
      }} : {{
        title: 'Bedroom Temperature (°F)',
        bandLabel: 'Optimal Core-Cooling Sleep Zone: 63.0°F – 68.5°F',
        stroke: '#fbbf24',
        bandLow: 63.0,
        bandHigh: 68.5,
        bandFill: '#34d399',
        minFloor: 60.0,
        maxCeil: 76.0,
        liveVal: curTf,
        getVal: p => Number(p.temp_f),
        fmtTick: v => v.toFixed(1) + '°',
        thresholds: [{{ v: 68.5, color: '#34d399', label: '68.5°F upper sleep target' }}]
      }});

      const rhSvg = buildMetricSvg({{
        title: 'Relative Humidity (% RH)',
        bandLabel: 'Optimal Airway & Mucosal Comfort Zone: 40% – 55% RH',
        stroke: '#38bdf8',
        bandLow: 40,
        bandHigh: 55,
        bandFill: '#38bdf8',
        minFloor: 20,
        maxCeil: 65,
        liveVal: curRh,
        getVal: p => p.humidity_pct,
        fmtTick: v => Math.round(v) + '%',
        thresholds: [{{ v: 40, color: '#fb7185', label: '40% dry-air cough threshold' }}]
      }});

      chartEl.innerHTML = co2Svg + tempSvg + rhSvg;
    }}

    function buildStudioViewModel(rep, envHist, st) {{
      const allNights = rep.nights || [];
      const valid = allNights.filter(n => n.sleep_start_mod != null);
      const night = valid.find(x => x.night_date === selectedNightDate)
        || (valid.length ? valid[valid.length - 1] : (allNights[allNights.length - 1] || {{}}));
      const g = night.granular || {{}};
      const bins = g.hypnogram_5m || [];
      const ne = night.environment || {{}};
      const envOv = rep.environment || {{}};
      const latestEnv = (envHist && envHist.latest) || envOv.latest || (st.aranet4 && st.aranet4.latest) || null;
      const rawSeries = (envHist && envHist.series && envHist.series.length) ? envHist.series : (envOv.series_72h || []);

      // Align environmental points onto bins: prefer exact per-bin overnight data, fallback to recent live Aranet4 stream
      const hasExactBinEnv = bins.some(b => b.co2_ppm != null);
      const envSourceLabel = hasExactBinEnv ? 'Synchronized Overnight Air' : (rawSeries.length ? 'Live Bedroom Air Stream' : 'No Air Data');
      const alignedEnv = bins.map((b, idx) => {{
        if (b.co2_ppm != null) {{
          return {{
            co2: b.co2_ppm,
            tf: Number(b.temp_f),
            tc: Number(b.temp_c),
            rh: b.humidity_pct,
            hpa: b.pressure_hpa != null ? Number(b.pressure_hpa) : null,
            hhmm: b.hhmm
          }};
        }}
        if (rawSeries.length) {{
          const sIdx = Math.min(rawSeries.length - 1, Math.floor((idx / Math.max(1, bins.length - 1)) * rawSeries.length));
          const p = rawSeries[sIdx];
          return {{
            co2: p.co2_ppm,
            tf: Number(p.temp_f),
            tc: Number(p.temp_c),
            rh: p.humidity_pct,
            hpa: p.pressure_hpa != null ? Number(p.pressure_hpa) : null,
            hhmm: p.hhmm || b.hhmm
          }};
        }}
        return null;
      }});

      const curCo2 = ne.has_env ? ne.co2_mean_ppm : (latestEnv ? latestEnv.co2_ppm : null);
      const peakCo2 = ne.has_env ? ne.co2_peak_ppm : (rawSeries.length ? Math.max(...rawSeries.map(x => x.co2_ppm)) : curCo2);
      const curTf = ne.has_env ? Number(ne.temp_mean_f) : (latestEnv ? Number(latestEnv.temp_f) : null);
      const curTc = ne.has_env ? Number(ne.temp_mean_c) : (latestEnv ? Number(latestEnv.temp_c) : null);
      const curRh = ne.has_env ? ne.humidity_mean_pct : (latestEnv ? latestEnv.humidity_pct : null);
      const curHpa = ne.has_env && ne.pressure_mean_hpa ? Number(ne.pressure_mean_hpa) : (latestEnv ? Number(latestEnv.pressure_hpa || 0) : null);
      const airScore = (ne.microclimate_score && ne.microclimate_score.total)
        || (latestEnv && latestEnv.microclimate_score && latestEnv.microclimate_score.total) || null;
      const sleepScore = (night.score && night.score.total) != null ? night.score.total : (rep.summary && rep.summary.avg_score_7d);

      const fmtTempVal = (tf, tc) => {{
        if (tf == null && tc == null) return '--';
        if (useCelsius) return `${{(tc != null ? tc : ((tf - 32) * 5 / 9)).toFixed(1)}}°C`;
        return `${{(tf != null ? tf : (tc * 9 / 5 + 32)).toFixed(1)}}°F`;
      }};

      return {{
        rep, valid, night, g, bins, ne, latestEnv, rawSeries, alignedEnv,
        hasAir: curCo2 != null,
        hasCough: Boolean(g.has_biometrics) || (g.cough_total || 0) > 0,
        hasOverride: Boolean(g.has_symptom_override),
        envSourceLabel,
        curCo2, peakCo2, curTf, curTc, curRh, curHpa, airScore, sleepScore,
        tempTxt: fmtTempVal(curTf, curTc),
        fmtTempVal
      }};
    }}

    function stageMeta(st, hasOverride) {{
      if (st === 'deep_stillness') return {{ yNorm: 0.91, col: '#34d399', lbl: 'Deep', full: 'Deep Stillness', bucket: 'Deep' }};
      if (st === 'light_sleep') return {{ yNorm: 0.64, col: '#60a5fa', lbl: 'Light', full: 'Light Sleep', bucket: 'Light' }};
      if (st === 'restless') return {{ yNorm: 0.36, col: '#fbbf24', lbl: 'Restless', full: 'Restless / Toss-Turn', bucket: 'Restless' }};
      if (st === 'awake_cough') return {{ yNorm: 0.13, col: '#fb7185', lbl: 'Cough', full: 'Awake — Cough / Resp', bucket: 'Disrupted' }};
      if (st === 'awake_device') return {{ yNorm: 0.07, col: '#c084fc', lbl: 'Awake', full: 'Awake — Device Active', bucket: 'Disrupted' }};
      return hasOverride
        ? {{ yNorm: 0.42, col: '#fb7185', lbl: 'Flu/Disrupted', full: 'Symptom / Illness Override', bucket: 'Disrupted' }}
        : {{ yNorm: 0.64, col: '#38bdf8', lbl: 'Quiet Sleep', full: 'Quiet Sleep (PC+Phone Idle)', bucket: 'Light' }};
    }}

    function smoothSeries3(arr) {{
      return arr.map((v, idx) => {{
        if (v == null || !Number.isFinite(v)) return null;
        let sum = 0, wSum = 0;
        const weights = [0.25, 0.50, 0.25];
        for (let d = -1; d <= 1; d++) {{
          const nv = arr[idx + d];
          if (nv != null && Number.isFinite(nv)) {{
            const w = weights[d + 1];
            sum += nv * w;
            wSum += w;
          }}
        }}
        return wSum > 0 ? (sum / wSum) : v;
      }});
    }}

    // Interactive layer selection ('all' shows every value; or Set of specific layer keys to inspect certain values)
    let psgSelectedLayers = new Set(['all']);
    let psgHoverSpotlight = null; // temporary hover spotlight: 'sleep' | 'cough' | 'motion' | 'co2' | 'temp' | 'rh' | 'stage:Deep' ...
    let psgPinnedBinIdx = null;

    function isLayerActive(key) {{
      return psgSelectedLayers.has('all') || psgSelectedLayers.has(key);
    }}

    function togglePsgLayer(key) {{
      psgPinnedBinIdx = null;
      if (key === 'all') {{
        psgSelectedLayers = new Set(['all']);
      }} else {{
        if (psgSelectedLayers.has('all')) {{
          psgSelectedLayers = new Set([key]);
        }} else if (psgSelectedLayers.has(key)) {{
          psgSelectedLayers.delete(key);
          if (psgSelectedLayers.size === 0) psgSelectedLayers.add('all');
        }} else {{
          psgSelectedLayers.add(key);
        }}
      }}
      if (currentReport) {{
        renderPrimaryPolysomnogram(currentReport, currentEnvHistory, currentStatus || {{}});
      }}
    }}

    function renderPrimaryPolysomnogram(rep, envHist, st) {{
      const bodyEl = document.getElementById('primaryPsgBody');
      const sel = document.getElementById('studioNightSelect');
      const badgeEl = document.getElementById('psgSourceBadge');
      if (!bodyEl || !sel) return;

      syncAranetDeviceSelector(st, rep, envHist);

      const valid = [...(rep.nights || [])].filter(n => n.sleep_start_mod != null).reverse();
      sel.innerHTML = valid.map(n =>
        `<option value="${{n.night_date}}" ${{n.night_date === selectedNightDate ? 'selected' : ''}}>${{n.night_date}} (${{n.weekday}}) — ${{fmtDur(n.net_sleep_minutes)}}</option>`
      ).join('');

      const vm = buildStudioViewModel(rep, envHist, st);
      if (badgeEl) {{
        const nightTag = vm.night && vm.night.night_date ? `${{vm.night.night_date}} (${{vm.night.weekday || ''}})` : 'LIVE';
        const activeSensor = (st && st.aranet4 && st.aranet4.selected_device)
          || (envHist && envHist.selected_device)
          || (rep && rep.environment && rep.environment.selected_device)
          || '';
        const sensorSuffix = activeSensor ? ` • ${{activeSensor.toUpperCase()}}` : ` • ${{vm.envSourceLabel.toUpperCase()}}`;
        badgeEl.textContent = `CLINICAL BATHYMETRIC POLYSOMNOGRAM • ${{nightTag}}${{sensorSuffix}}`;
      }}

      const prevBtn = document.getElementById('btnPrevNight');
      const nextBtn = document.getElementById('btnNextNight');
      const curIdx = valid.findIndex(n => n.night_date === (vm.night && vm.night.night_date));
      if (prevBtn) prevBtn.disabled = curIdx < 0 || curIdx >= valid.length - 1;
      if (nextBtn) nextBtn.disabled = curIdx <= 0;

      document.getElementById('btnStudioAnnotate').onclick = () => {{
        if (vm.night && vm.night.night_date) openNoteModal(vm.night);
      }};

      // 2-Lane Stratified Polysomnogram Geometry (locked aspect ratio, zero waveform collision)
      const W = 960, H = 324, padL = 68, padR = 156;
      const plotW = W - padL - padR;
      const crownTop = 26, crownBase = 45;
      const lane1Top = 48, lane1Bot = 156, lane1H = lane1Bot - lane1Top;
      const divY = 170;
      const lane2Top = 184, lane2Bot = 292, lane2H = lane2Bot - lane2Top;

      const bins = vm.bins.length ? vm.bins : [{{ hhmm: '23:00', end_hhmm: '23:05', in_window: true, stage: 'unverified_quiet', coughs: 0 }}];
      const step = plotW / bins.length;
      const hasBio = Boolean(vm.g && vm.g.has_biometrics) || bins.some(b => b.has_ep);

      const sriVal = rep.summary && rep.summary.sleep_regularity_index != null
        ? ` &bull; SRI ${{Math.round(rep.summary.sleep_regularity_index)}}`
        : '';
      const respTxt = vm.hasCough
        ? `${{vm.g.cough_total || 0}} coughs (${{vm.g.coughs_per_hour || 0}}/h)`
        : (vm.hasOverride ? `Illness Override (${{vm.night.waso_minutes || 0}}m)` : `${{vm.night.waso_minutes || 0}}m WASO (${{vm.night.awakenings || 0}}x)`);
      const respCol = (vm.hasCough && (vm.g.cough_total || 0) > 0) || vm.hasOverride ? 'var(--coral)' : 'var(--text)';

      // 1. Locked-height Top Instrument Ledger cards
      const ledger = `<div id="psgLedgerGrid" class="psg-ledger-grid">` +
        `<div class="psg-ledger-card" data-ledger="window" data-spot="sleep"><span style="color:var(--muted);font-size:0.65rem;">SLEEP WINDOW</span><strong style="color:#fff">${{vm.night.sleep_start_hhmm || '--:--'}} &rarr; ${{vm.night.wake_hhmm || '--:--'}}</strong></div>` +
        `<div class="psg-ledger-card" data-ledger="net" data-spot="sleep"><span style="color:var(--muted);font-size:0.65rem;">NET SLEEP / EFF</span><strong style="color:var(--emerald)">${{fmtDur(vm.night.net_sleep_minutes)}} (${{Math.round(vm.night.sleep_efficiency_pct || 100)}}%)</strong></div>` +
        `<div class="psg-ledger-card" data-ledger="resp" data-spot="cough"><span style="color:var(--muted);font-size:0.65rem;">RESP / CONTINUITY</span><strong style="color:${{respCol}}">${{respTxt}}</strong></div>` +
        (vm.hasAir ? `<div class="psg-ledger-card" data-ledger="co2" data-spot="co2"><span style="color:var(--muted);font-size:0.65rem;">CO₂ MEAN / PEAK</span><strong style="color:var(--cyan)">${{vm.curCo2}} / ${{vm.peakCo2}} ppm</strong></div>` +
          `<div class="psg-ledger-card" data-ledger="climate" data-spot="climate"><span style="color:var(--muted);font-size:0.65rem;">MICROCLIMATE</span><strong style="color:var(--amber)">${{vm.tempTxt}} &bull; ${{vm.curRh}}% RH</strong></div>` : '') +
        `<div class="psg-ledger-card" data-ledger="score" data-spot="all"><span style="color:var(--muted);font-size:0.65rem;">HABIT SCORE</span><strong style="color:var(--emerald)">${{vm.sleepScore != null ? vm.sleepScore + '/100' : '--'}}${{sriVal}}</strong></div>` +
        `</div>`;

      // 2. Locked-height single-line Signal Filter Chips Row (flex-wrap: nowrap — NEVER wraps or bounces!)
      const chipDefs = [
        ['all', '✦ All Values', '#38bdf8', true],
        ['sleep', 'Sleep Stage', '#60a5fa', true],
        ['cough', 'Coughs & dB', '#fb7185', vm.hasCough || vm.hasOverride],
        ['motion', 'Motion & Lux', '#c084fc', hasBio],
        ['co2', 'CO₂ ppm', '#34d399', vm.hasAir],
        ['temp', `Temp (${{useCelsius ? '°C' : '°F'}})`, '#fbbf24', vm.hasAir],
        ['rh', 'Humidity %', '#38bdf8', vm.hasAir]
      ].filter(x => x[3]);

      const chipsHtml = chipDefs.map(([k, lbl, col]) => {{
        const isOn = k === 'all' ? psgSelectedLayers.has('all') : (!psgSelectedLayers.has('all') && psgSelectedLayers.has(k));
        return `<button type="button" class="psg-chip ${{isOn ? 'on' : ''}}" data-layer="${{k}}" style="--chip-col:${{col}}"><span class="sw"></span>${{lbl}}</button>`;
      }}).join('');

      const defaultHint = psgSelectedLayers.has('all')
        ? 'Scrub graph • Click bin to pin • Click pill or bar to solo'
        : `Soloing ${{psgSelectedLayers.size}} layer(s) • Click "All Values" for full stack`;
      const layerBar = `<div class="psg-layer-bar">` +
        `<div class="psg-chip-group" id="psgChipGroup">${{chipsHtml}}</div>` +
        `<div class="psg-filter-hint" id="psgFilterHint">${{defaultHint}}</div>` +
        `</div>`;

      // 3. Locked-height Docked Telemetry Inspector Strip (8 tabular cells, zero occlusion, 0.0px layout shift!)
      const hudCellSpecs = [
        ['time', 'NIGHT SUMMARY', '#38bdf8'],
        ['sleep', 'SLEEP STAGE', '#60a5fa'],
        ['cough', 'COUGHS / PEAK dB', '#fb7185'],
        ['motion', 'MOTION / LUX', '#c084fc'],
        ['co2', 'CO₂ AIR', '#34d399'],
        ['temp', 'TEMP (°F / °C)', '#fbbf24'],
        ['rh', 'HUMIDITY %', '#38bdf8'],
        ['hpa', 'BAROMETER', '#cbd5e1']
      ];
      const dockedHudHtml = `<div class="psg-docked-hud" id="psgDockedHud">` +
        hudCellSpecs.map(([k, lbl, col], idx) =>
          `<div class="psg-hud-cell" id="psgHudCell${{idx}}" data-hud-key="${{k}}" style="--cell-accent:${{col}}">` +
            `<span class="psg-hud-lbl" id="psgHudLbl${{idx}}">${{lbl}}</span>` +
            `<span class="psg-hud-val" id="psgHudVal${{idx}}">--</span>` +
          `</div>`
        ).join('') +
        `</div>`;

      // Precompute coordinates, 3-bin visual smoothing & ranges for Lower Lane traces
      const envValid = vm.alignedEnv.filter(Boolean);
      const co2Vals = envValid.map(x => x.co2).filter(v => Number.isFinite(v));
      const loC = co2Vals.length ? Math.min(440, Math.min(...co2Vals) - 30) : 420;
      const hiC = co2Vals.length ? Math.max(1050, Math.max(...co2Vals) + 40) : 1100;

      const tfVals = envValid.map(x => x.tf).filter(v => Number.isFinite(v));
      const loTf = tfVals.length ? Math.min(58.0, Math.min(...tfVals) - 1.2) : 58.0;
      const hiTf = tfVals.length ? Math.max(72.0, Math.max(...tfVals) + 1.2) : 74.0;

      const rhVals = envValid.map(x => x.rh).filter(v => Number.isFinite(v));
      const loRh = rhVals.length ? Math.min(25, Math.min(...rhVals) - 4) : 25;
      const hiRh = rhVals.length ? Math.max(62, Math.max(...rhVals) + 4) : 65;

      const motVals = bins.map(b => Number(b.motion_mg || 0));
      const hiMot = Math.max(25.0, ...motVals);

      // Gentle 3-bin centered smoothing for visual trajectories (HUD always displays exact raw bin values!)
      const smCo2Arr = smoothSeries3(vm.alignedEnv.map(e => (e && Number.isFinite(e.co2)) ? e.co2 : null));
      const smTfArr = smoothSeries3(vm.alignedEnv.map(e => (e && Number.isFinite(e.tf)) ? e.tf : null));
      const smRhArr = smoothSeries3(vm.alignedEnv.map(e => (e && Number.isFinite(e.rh)) ? e.rh : null));
      const smMotArr = smoothSeries3(bins.map(b => hasBio ? Number(b.motion_mg || 0) : null));

      // Determine in-window bins for coherent stage sparkbar accounting (exclude pre-onset/post-wake padding!)
      const hasTaggedWindow = bins.some(b => b.in_window === true);
      const isBinInWin = b => hasTaggedWindow ? (b.in_window !== false) : true;
      let firstInIdx = -1, lastInIdx = -1;
      bins.forEach((b, idx) => {{
        if (isBinInWin(b)) {{
          if (firstInIdx < 0) firstInIdx = idx;
          lastInIdx = idx;
        }}
      }});

      let svg = `<svg id="psgMainSvg" viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;background:#060c17;border-radius:10px;border:1px solid rgba(45,76,124,0.48);display:block;touch-action:pan-y;">` +
        `<defs>` +
        `<linearGradient id="psgDepth" x1="0" y1="0" x2="0" y2="1">` +
          `<stop offset="0%" stop-color="#fb7185" stop-opacity="0.38"/>` +
          `<stop offset="46%" stop-color="#60a5fa" stop-opacity="0.30"/>` +
          `<stop offset="100%" stop-color="#34d399" stop-opacity="0.56"/>` +
        `</linearGradient>` +
        `<linearGradient id="psgCo2Fill" x1="0" y1="0" x2="0" y2="1">` +
          `<stop offset="0%" stop-color="#34d399" stop-opacity="0.16"/>` +
          `<stop offset="100%" stop-color="#34d399" stop-opacity="0.01"/>` +
        `</linearGradient>` +
        `<pattern id="psgOutWinHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">` +
          `<rect width="8" height="8" fill="rgba(4, 9, 18, 0.58)"/>` +
          `<line x1="0" y1="0" x2="0" y2="8" stroke="rgba(136, 160, 196, 0.14)" stroke-width="2"/>` +
        `</pattern>` +
        `</defs>`;

      // Upper Lane background & stage gridlines
      svg += `<rect x="${{padL}}" y="${{lane1Top}}" width="${{plotW}}" height="${{lane1H}}" fill="rgba(10, 19, 35, 0.42)" rx="3"/>`;
      svg += `<text x="${{padL - 8}}" y="${{(crownTop + 12).toFixed(1)}}" fill="#fb7185" opacity="0.82" font-size="8" font-family="monospace" text-anchor="end">COUGHS</text>`;
      [
        ['WAKE', lane1Top + 0.09 * lane1H, '#c084fc'],
        ['REM/REST', lane1Top + 0.36 * lane1H, '#fbbf24'],
        ['LIGHT', lane1Top + 0.64 * lane1H, '#60a5fa'],
        ['DEEP', lane1Top + 0.91 * lane1H, '#34d399']
      ].forEach(([l, gy, c]) => {{
        svg += `<line x1="${{padL}}" y1="${{gy.toFixed(1)}}" x2="${{padL + plotW}}" y2="${{gy.toFixed(1)}}" stroke="#13223a" stroke-width="1"/>`;
        svg += `<text x="${{padL - 8}}" y="${{(gy + 3).toFixed(1)}}" fill="${{c}}" font-size="9" font-family="monospace" text-anchor="end">${{l}}</text>`;
      }});

      // Stratified Lane Divider Band ("MICROCLIMATE & ACTIGRAPHY")
      const rx = padL + plotW + 14;
      const barMaxW = W - rx - 14;
      svg += `<line x1="12" y1="${{divY}}" x2="${{W - 12}}" y2="${{divY}}" stroke="#1a2f4e" stroke-width="1"/>` +
             `<rect x="${{padL}}" y="${{divY - 7}}" width="148" height="14" rx="4" fill="#081222" stroke="#1e365a" stroke-width="0.8"/>` +
             `<text x="${{padL + 74}}" y="${{divY + 2.8}}" fill="#7dd3fc" font-size="7.8" font-weight="700" font-family="monospace" letter-spacing="0.4" text-anchor="middle">MICROCLIMATE &amp; ACTIGRAPHY</text>` +
             `<rect x="${{rx}}" y="${{divY - 7}}" width="${{barMaxW}}" height="14" rx="4" fill="#081222" stroke="#1e365a" stroke-width="0.8"/>` +
             `<text x="${{(rx + barMaxW / 2).toFixed(1)}}" y="${{divY + 2.8}}" fill="#88a0c4" font-size="7.8" font-weight="700" font-family="monospace" letter-spacing="0.4" text-anchor="middle">OVERNIGHT RANGES</text>`;

      // Lower Lane background, optimal comfort band & reference guides
      svg += `<rect x="${{padL}}" y="${{lane2Top}}" width="${{plotW}}" height="${{lane2H}}" fill="rgba(9, 17, 31, 0.55)" rx="3"/>`;
      const optBandTop = lane2Top + lane2H * 0.30;
      const optBandH = lane2H * 0.42;
      svg += `<rect x="${{padL}}" y="${{optBandTop.toFixed(1)}}" width="${{plotW}}" height="${{optBandH.toFixed(1)}}" fill="#34d399" opacity="0.04"/>`;
      for (let k = 0; k <= 3; k++) {{
        const gy = lane2Top + (lane2H * k) / 3;
        svg += `<line x1="${{padL}}" y1="${{gy.toFixed(1)}}" x2="${{padL + plotW}}" y2="${{gy.toFixed(1)}}" stroke="#122038" stroke-width="1"/>`;
      }}
      if (vm.hasAir) {{
        const y800 = lane2Bot - ((Math.min(hiC, Math.max(loC, 800)) - loC) / Math.max(100, hiC - loC)) * lane2H;
        svg += `<line x1="${{padL}}" y1="${{y800.toFixed(1)}}" x2="${{padL + plotW}}" y2="${{y800.toFixed(1)}}" stroke="#34d399" stroke-opacity="0.22" stroke-dasharray="3 4" stroke-width="1"/>`;
        svg += `<text x="${{padL - 8}}" y="${{(lane2Top + 8).toFixed(1)}}" fill="#34d399" opacity="0.85" font-size="8.5" font-family="monospace" text-anchor="end">${{Math.round(hiC)}}p</text>`;
        svg += `<text x="${{padL - 8}}" y="${{(lane2Top + lane2H * 0.5 + 3).toFixed(1)}}" fill="#fbbf24" opacity="0.85" font-size="8.5" font-family="monospace" text-anchor="end">${{vm.fmtTempVal(66.0, 18.9)}}</text>`;
        svg += `<text x="${{padL - 8}}" y="${{(lane2Bot - 2).toFixed(1)}}" fill="#38bdf8" opacity="0.85" font-size="8.5" font-family="monospace" text-anchor="end">${{Math.round(loRh)}}%RH</text>`;
      }} else {{
        svg += `<text x="${{padL - 8}}" y="${{(lane2Top + lane2H * 0.5 + 3).toFixed(1)}}" fill="#c084fc" font-size="8.5" font-family="monospace" text-anchor="end">MOTION</text>`;
      }}

      let areaPts = [`${{padL}},${{lane1Top}}`];
      let linePts = [];
      let stageCapsHtml = '';
      let coughTicks = '';
      let stageColsHtml = '';
      let outWinRectsHtml = '';
      let motBarsHtml = '';
      let motPts = [];
      const counts = {{ Deep: 0, Light: 0, Restless: 0, Disrupted: 0 }};
      const stageEnvAcc = {{
        Deep: {{ min: 0, coughs: 0, mot: [], co2: [], tf: [], tc: [], rh: [], hpa: [] }},
        Light: {{ min: 0, coughs: 0, mot: [], co2: [], tf: [], tc: [], rh: [], hpa: [] }},
        Restless: {{ min: 0, coughs: 0, mot: [], co2: [], tf: [], tc: [], rh: [], hpa: [] }},
        Disrupted: {{ min: 0, coughs: 0, mot: [], co2: [], tf: [], tc: [], rh: [], hpa: [] }}
      }};
      const binGeom = [];
      let inWinCount = 0;

      bins.forEach((b, i) => {{
        const sm = stageMeta(b.stage, vm.hasOverride);
        const inWin = isBinInWin(b);
        const e = vm.alignedEnv[i];
        if (inWin) {{
          inWinCount++;
          counts[sm.bucket]++;
          const acc = stageEnvAcc[sm.bucket];
          acc.min += 5;
          acc.coughs += (b.coughs || 0);
          if (b.has_ep && b.motion_mg != null) acc.mot.push(Number(b.motion_mg));
          if (e) {{
            acc.co2.push(e.co2);
            acc.tf.push(e.tf);
            acc.tc.push(e.tc);
            acc.rh.push(e.rh);
            if (e.hpa) acc.hpa.push(e.hpa);
          }}
        }}

        const x0 = padL + i * step, x1 = x0 + step, xm = x0 + step / 2;
        const ySleep = lane1Top + sm.yNorm * lane1H;
        areaPts.push(`${{x0.toFixed(1)}},${{ySleep.toFixed(1)}}`, `${{x1.toFixed(1)}},${{ySleep.toFixed(1)}}`);
        linePts.push(`${{x0.toFixed(1)}},${{ySleep.toFixed(1)}}`, `${{x1.toFixed(1)}},${{ySleep.toFixed(1)}}`);
        stageCapsHtml += `<line x1="${{x0.toFixed(1)}}" y1="${{ySleep.toFixed(1)}}" x2="${{x1.toFixed(1)}}" y2="${{ySleep.toFixed(1)}}" stroke="${{sm.col}}" stroke-width="2.5"/>`;

        if (!inWin) {{
          outWinRectsHtml += `<rect x="${{x0.toFixed(1)}}" y="${{lane1Top}}" width="${{Math.max(1, step + 0.3).toFixed(1)}}" height="${{lane1H}}" fill="url(#psgOutWinHatch)"/>` +
                             `<rect x="${{x0.toFixed(1)}}" y="${{lane2Top}}" width="${{Math.max(1, step + 0.3).toFixed(1)}}" height="${{lane2H}}" fill="rgba(4, 9, 18, 0.34)"/>`;
        }}

        let yCough = null;
        if ((b.coughs || 0) > 0) {{
          const cH = Math.min(crownBase - crownTop, 5 + b.coughs * 1.45);
          yCough = crownBase - cH;
          coughTicks += `<line x1="${{xm.toFixed(1)}}" y1="${{yCough.toFixed(1)}}" x2="${{xm.toFixed(1)}}" y2="${{crownBase}}" stroke="#fb7185" stroke-width="2.1"/>` +
                        `<circle cx="${{xm.toFixed(1)}}" cy="${{yCough.toFixed(1)}}" r="2.3" fill="#fb7185"/>`;
        }}

        let yMot = null;
        if (hasBio) {{
          const rawMot = Math.min(1, Math.max(0, Number(b.motion_mg || 0) / hiMot));
          const smMot = Math.min(1, Math.max(0, Number(smMotArr[i] != null ? smMotArr[i] : (b.motion_mg || 0)) / hiMot));
          const barH = rawMot * (lane2H * 0.50);
          yMot = lane2Bot - smMot * (lane2H * 0.50);
          if (barH > 0.6) {{
            motBarsHtml += `<rect x="${{(x0 + 0.6).toFixed(1)}}" y="${{(lane2Bot - barH).toFixed(1)}}" width="${{Math.max(1.2, step - 1.2).toFixed(1)}}" height="${{barH.toFixed(1)}}" fill="#c084fc" opacity="0.24" rx="1"/>`;
          }}
          motPts.push(`${{xm.toFixed(1)}},${{yMot.toFixed(1)}}`);
        }}

        let yCo2 = null, yTemp = null, yRh = null;
        if (e) {{
          const cVal = smCo2Arr[i] != null ? smCo2Arr[i] : e.co2;
          const tVal = smTfArr[i] != null ? smTfArr[i] : e.tf;
          const rVal = smRhArr[i] != null ? smRhArr[i] : e.rh;
          yCo2 = lane2Bot - ((cVal - loC) / Math.max(80, hiC - loC)) * (lane2H - 8) - 4;
          yTemp = lane2Bot - ((tVal - loTf) / Math.max(4, hiTf - loTf)) * (lane2H - 8) - 4;
          yRh = lane2Bot - ((Math.min(hiRh, Math.max(loRh, rVal)) - loRh) / Math.max(12, hiRh - loRh)) * (lane2H - 8) - 4;
        }}

        binGeom.push({{ i, b, sm, e, inWin, x0, x1, xm, ySleep, yCough, yMot, yCo2, yTemp, yRh }});

        const tickStride = Math.max(1, Math.floor(bins.length / 8));
        if (i % tickStride === 0) {{
          svg += `<line x1="${{x0.toFixed(1)}}" y1="${{lane2Bot}}" x2="${{x0.toFixed(1)}}" y2="${{lane2Bot + 4}}" stroke="#2d4c7c" stroke-width="1"/>`;
          svg += `<text x="${{x0.toFixed(1)}}" y="${{H - 12}}" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="middle">${{b.hhmm}}</text>`;
        }}
      }});
      areaPts.push(`${{(padL + plotW).toFixed(1)}},${{lane1Top}}`);

      // Build seamless contiguous value-contoured stage highlight blocks ([lane1Top .. ySleep], zero full-lane overflow)
      const stageRuns = [];
      binGeom.forEach(g => {{
        if (!g.inWin) return;
        const prev = stageRuns.length ? stageRuns[stageRuns.length - 1] : null;
        if (prev && prev.endIdx === g.i - 1 && prev.bucket === g.sm.bucket && Math.abs(prev.ySleep - g.ySleep) < 0.05) {{
          prev.x1 = g.x1;
          prev.endIdx = g.i;
        }} else {{
          stageRuns.push({{
            startIdx: g.i,
            endIdx: g.i,
            bucket: g.sm.bucket,
            col: g.sm.col,
            x0: g.x0,
            x1: g.x1,
            ySleep: g.ySleep
          }});
        }}
      }});
      stageRuns.forEach((r, ri) => {{
        const ySleep = r.ySleep;
        const valH = Math.max(2, ySleep - lane1Top);
        const prevSame = ri > 0 && stageRuns[ri - 1].endIdx === r.startIdx - 1 && stageRuns[ri - 1].bucket === r.bucket;
        const nextSame = ri < stageRuns.length - 1 && stageRuns[ri + 1].startIdx === r.endIdx + 1 && stageRuns[ri + 1].bucket === r.bucket;
        stageColsHtml += `<rect class="psg-stage-col" data-bucket="${{r.bucket}}" x="${{r.x0.toFixed(2)}}" y="${{lane1Top}}" width="${{Math.max(1, r.x1 - r.x0).toFixed(2)}}" height="${{valH.toFixed(1)}}" fill="${{r.col}}" opacity="0"/>` +
                         `<line class="psg-stage-cap" data-bucket="${{r.bucket}}" x1="${{r.x0.toFixed(2)}}" y1="${{ySleep.toFixed(1)}}" x2="${{r.x1.toFixed(2)}}" y2="${{ySleep.toFixed(1)}}" stroke="${{r.col}}" stroke-width="2.6" opacity="0"/>`;
        if (!prevSame) {{
          stageColsHtml += `<line class="psg-stage-edge" data-bucket="${{r.bucket}}" x1="${{r.x0.toFixed(2)}}" y1="${{lane1Top}}" x2="${{r.x0.toFixed(2)}}" y2="${{ySleep.toFixed(1)}}" stroke="${{r.col}}" stroke-width="1.2" opacity="0"/>`;
        }} else {{
          stageColsHtml += `<line class="psg-stage-edge" data-bucket="${{r.bucket}}" x1="${{r.x0.toFixed(2)}}" y1="${{stageRuns[ri - 1].ySleep.toFixed(1)}}" x2="${{r.x0.toFixed(2)}}" y2="${{ySleep.toFixed(1)}}" stroke="${{r.col}}" stroke-width="1.5" opacity="0"/>`;
        }}
        if (!nextSame) {{
          stageColsHtml += `<line class="psg-stage-edge" data-bucket="${{r.bucket}}" x1="${{r.x1.toFixed(2)}}" y1="${{lane1Top}}" x2="${{r.x1.toFixed(2)}}" y2="${{ySleep.toFixed(1)}}" stroke="${{r.col}}" stroke-width="1.2" opacity="0"/>`;
        }}
      }});

      const showSleep = isLayerActive('sleep');
      const showCough = isLayerActive('cough');
      const showMotion = hasBio && isLayerActive('motion');
      const showCo2 = vm.hasAir && isLayerActive('co2');
      const showTemp = vm.hasAir && isLayerActive('temp');
      const showRh = vm.hasAir && isLayerActive('rh');

      svg += `<g class="psg-trace-grp" data-tkey="sleep" style="opacity:${{showSleep ? 1 : 0.08}};transition:opacity 0.16s;">` +
             `<polygon points="${{areaPts.join(' ')}}" fill="url(#psgDepth)"/>` +
             `<polyline fill="none" stroke="#60a5fa" stroke-width="1.6" opacity="0.85" points="${{linePts.join(' ')}}"/>` +
             stageCapsHtml +
             `</g>`;
      svg += `<g id="layerStageCols" style="pointer-events:none;">${{stageColsHtml}}</g>`;
      if (outWinRectsHtml) {{
        svg += `<g id="layerOutWinContext" style="pointer-events:none;">${{outWinRectsHtml}}</g>`;
      }}

      // Subtle vertical ONSET & WAKE window boundary markers
      if (firstInIdx > 0) {{
        const ox = (padL + firstInIdx * step).toFixed(1);
        svg += `<line x1="${{ox}}" y1="22" x2="${{ox}}" y2="${{lane2Bot}}" stroke="#38bdf8" stroke-width="1.1" stroke-dasharray="3 3" opacity="0.65"/>` +
               `<text x="${{(Number(ox) + 4).toFixed(1)}}" y="15" fill="#38bdf8" font-size="8" font-weight="700" font-family="monospace">ONSET ${{vm.night.sleep_start_hhmm || ''}}</text>`;
      }}
      if (lastInIdx >= 0 && lastInIdx < bins.length - 1) {{
        const wx = (padL + (lastInIdx + 1) * step).toFixed(1);
        svg += `<line x1="${{wx}}" y1="22" x2="${{wx}}" y2="${{lane2Bot}}" stroke="#34d399" stroke-width="1.1" stroke-dasharray="3 3" opacity="0.65"/>` +
               `<text x="${{(Number(wx) - 4).toFixed(1)}}" y="15" fill="#34d399" font-size="8" font-weight="700" font-family="monospace" text-anchor="end">WAKE ${{vm.night.wake_hhmm || ''}}</text>`;
      }}

      svg += `<g class="psg-trace-grp" data-tkey="cough" style="opacity:${{showCough ? 1 : 0.08}};transition:opacity 0.16s;">${{coughTicks}}</g>`;

      // Lower Lane Traces: Actigraphy Baseline Bars + Smoothed CO2 / Temp / Humidity
      if (hasBio && motPts.length > 1) {{
        const baseMotOp = psgSelectedLayers.has('motion') ? 1.0 : (showMotion ? 0.75 : 0.06);
        svg += `<g class="psg-trace-grp" data-tkey="motion" data-base-op="${{baseMotOp}}" style="opacity:${{baseMotOp}};transition:opacity 0.16s;">` +
               motBarsHtml +
               `<polyline fill="none" stroke="#c084fc" stroke-width="1.35" opacity="0.85" points="${{motPts.join(' ')}}"/>` +
               `</g>`;
      }}

      if (vm.hasAir) {{
        const cGeom = binGeom.filter(g => g.yCo2 != null);
        const tPts = binGeom.filter(g => g.yTemp != null).map(g => `${{g.xm.toFixed(1)}},${{g.yTemp.toFixed(1)}}`);
        const rPts = binGeom.filter(g => g.yRh != null).map(g => `${{g.xm.toFixed(1)}},${{g.yRh.toFixed(1)}}`);
        if (cGeom.length > 1) {{
          const cPts = cGeom.map(g => `${{g.xm.toFixed(1)}},${{g.yCo2.toFixed(1)}}`);
          const cArea = `${{cGeom[0].xm.toFixed(1)}},${{lane2Bot}} ` + cPts.join(' ') + ` ${{cGeom[cGeom.length - 1].xm.toFixed(1)}},${{lane2Bot}}`;
          svg += `<g class="psg-trace-grp" data-tkey="co2" style="opacity:${{showCo2 ? 1 : 0.08}};transition:opacity 0.16s;">` +
                 `<polygon points="${{cArea}}" fill="url(#psgCo2Fill)"/>` +
                 `<polyline fill="none" stroke="#34d399" stroke-width="2.15" points="${{cPts.join(' ')}}"/>` +
                 `</g>`;
        }}
        if (tPts.length > 1) {{
          const baseTmpOp = psgSelectedLayers.has('temp') ? 1.0 : (showTemp ? 0.90 : 0.08);
          svg += `<g class="psg-trace-grp" data-tkey="temp" data-base-op="${{baseTmpOp}}" style="opacity:${{baseTmpOp}};transition:opacity 0.16s;">` +
                 `<polyline fill="none" stroke="#fbbf24" stroke-width="1.85" points="${{tPts.join(' ')}}"/>` +
                 `</g>`;
        }}
        if (rPts.length > 1) {{
          svg += `<g class="psg-trace-grp" data-tkey="rh" style="opacity:${{showRh ? 1 : 0.08}};transition:opacity 0.16s;">` +
                 `<polyline fill="none" stroke="#38bdf8" stroke-width="1.65" stroke-dasharray="4 2.5" points="${{rPts.join(' ')}}"/>` +
                 `</g>`;
        }}
      }}

      // Dynamic spotlight right-axis numeric scale overlay
      svg += `<g id="psgScaleOverlay" style="pointer-events:none;"></g>`;

      // Continuous 2-lane vertical crosshair + glowing beacons + non-occluding 20px top header timestamp pill
      svg += `<g id="psgCrosshair" style="display:none;pointer-events:none;">` +
             `<rect id="psgCrossBand1" x="0" y="${{lane1Top}}" width="${{Math.max(2, step).toFixed(1)}}" height="${{lane1H}}" fill="#38bdf8" opacity="0.10"/>` +
             `<rect id="psgCrossBand2" x="0" y="${{lane2Top}}" width="${{Math.max(2, step).toFixed(1)}}" height="${{lane2H}}" fill="#38bdf8" opacity="0.10"/>` +
             `<line id="psgCrossLine" x1="0" y1="22" x2="0" y2="${{lane2Bot + 2}}" stroke="#7dd3fc" stroke-width="1.25" stroke-dasharray="3 2"/>` +
             `<g id="psgCrossDots"></g>` +
             `<rect id="psgCrossPillBg" x="0" y="2" width="92" height="20" rx="5" fill="#0b192e" stroke="#38bdf8" stroke-width="1.1"/>` +
             `<text id="psgCrossPillTxt" x="0" y="15.3" fill="#ffffff" font-size="9" font-weight="700" font-family="monospace" text-anchor="middle"></text>` +
             `</g>`;

      // Transparent plot hit surface spanning both lanes for smooth 60fps scrubbing
      svg += `<rect id="psgPlotHit" x="${{padL}}" y="4" width="${{plotW}}" height="${{lane2Bot + 8}}" fill="transparent" style="cursor:crosshair;"/>`;

      // Upper-Right Margin: In-Window Stage Architecture Sparkbars (exact 1m in-window accounting with 5m in-window fallback!)
      const sm1m = (vm.g && (vm.g.in_window_stage_minutes || vm.g.stage_minutes)) || null;
      const sm1mTotal = sm1m
        ? ((sm1m.deep_stillness || 0) + (sm1m.light_sleep || 0) + (sm1m.unverified_quiet || 0) +
           (sm1m.restless || 0) + (sm1m.awake_cough || 0) + (sm1m.awake_device || 0))
        : 0;
      const totInWin = Math.max(1, inWinCount || bins.length);
      const stageMins = (sm1m && sm1mTotal > 0 && !vm.hasOverride)
        ? {{
            Deep: Number(sm1m.deep_stillness || 0),
            Light: Number((sm1m.light_sleep || 0) + (sm1m.unverified_quiet || 0)),
            Restless: Number(sm1m.restless || 0),
            Disrupted: Number((sm1m.awake_cough || 0) + (sm1m.awake_device || 0))
          }}
        : {{
            Deep: counts.Deep * 5,
            Light: counts.Light * 5,
            Restless: counts.Restless * 5,
            Disrupted: counts.Disrupted * 5
          }};
      const totStageMin = Math.max(1, stageMins.Deep + stageMins.Light + stageMins.Restless + stageMins.Disrupted);
      const rawStagePcts = ['Deep', 'Light', 'Restless', 'Disrupted'].map(k => (stageMins[k] / totStageMin) * 100);
      const flrStagePcts = rawStagePcts.map(v => Math.floor(v));
      let remPct = 100 - flrStagePcts.reduce((a, b) => a + b, 0);
      rawStagePcts
        .map((v, i) => [v - flrStagePcts[i], i])
        .sort((a, b) => b[0] - a[0])
        .forEach(([, i]) => {{ if (remPct > 0) {{ flrStagePcts[i]++; remPct--; }} }});
      const stagePctMap = {{
        Deep: flrStagePcts[0],
        Light: flrStagePcts[1],
        Restless: flrStagePcts[2],
        Disrupted: flrStagePcts[3]
      }};

      [['Deep', 'Deep', stageMins.Deep, '#34d399'], ['Light', 'Light', stageMins.Light, '#60a5fa'], ['Rest', 'Restless', stageMins.Restless, '#fbbf24'], ['Wake', 'Disrupted', stageMins.Disrupted, '#fb7185']].forEach(([lbl, bucket, minsVal, col], idx) => {{
        const by = 38 + idx * 31;
        const pct = stagePctMap[bucket];
        svg += `<g class="psg-spark-hit" data-bucket="${{bucket}}" data-label="${{lbl}}" data-color="${{col}}" style="cursor:pointer;">` +
               `<rect x="${{rx - 5}}" y="${{by - 11}}" width="${{barMaxW + 10}}" height="28" rx="5" fill="transparent" class="psg-spark-bg"/>` +
               `<text x="${{rx}}" y="${{by}}" fill="${{col}}" font-size="9" font-weight="700" font-family="monospace">${{lbl}} (${{fmtDur(minsVal)}})</text>` +
               `<text x="${{rx + barMaxW}}" y="${{by}}" fill="${{col}}" font-size="9" font-family="monospace" text-anchor="end">${{pct}}%</text>` +
               `<rect x="${{rx}}" y="${{by + 5}}" width="${{barMaxW}}" height="7" rx="3.5" fill="#111d33"/>` +
               `<rect x="${{rx}}" y="${{by + 5}}" width="${{Math.max(minsVal > 0 ? 2.5 : 0, (pct / 100) * barMaxW).toFixed(1)}}" height="7" rx="3.5" fill="${{col}}"/>` +
               `</g>`;
      }});

      // Lower-Right Margin: Interactive Microclimate & Actigraphy Overnight Range Guides
      const fmtRngT = tf => useCelsius ? `${{((tf - 32) * 5 / 9).toFixed(1)}}°` : `${{tf.toFixed(1)}}°`;
      const lane2Guides = [
        ['co2', 'CO₂', '#34d399', co2Vals.length ? `${{Math.min(...co2Vals)}}–${{Math.max(...co2Vals)}}p` : '--', 'solid'],
        ['temp', 'Temp', '#fbbf24', tfVals.length ? `${{fmtRngT(Math.min(...tfVals))}}–${{fmtRngT(Math.max(...tfVals))}}` : '--', 'solid'],
        ['rh', 'RH %', '#38bdf8', rhVals.length ? `${{Math.min(...rhVals)}}–${{Math.max(...rhVals)}}%` : '--', 'dash'],
        ['motion', 'Mot', '#c084fc', hasBio ? `avg ${{vm.g.avg_motion_mg != null ? vm.g.avg_motion_mg : '0'}}mG` : 'idle', 'bar']
      ];
      lane2Guides.forEach(([lKey, lbl, col, rngTxt, styleKind], idx) => {{
        const gy = lane2Top + 15 + idx * 26;
        const swSvg = styleKind === 'dash'
          ? `<line x1="${{rx}}" y1="${{gy - 3}}" x2="${{rx + 12}}" y2="${{gy - 3}}" stroke="${{col}}" stroke-width="2" stroke-dasharray="3 2"/>`
          : (styleKind === 'bar'
            ? `<rect x="${{rx + 2}}" y="${{gy - 8}}" width="8" height="8" rx="1.5" fill="${{col}}" opacity="0.65"/>`
            : `<line x1="${{rx}}" y1="${{gy - 3}}" x2="${{rx + 12}}" y2="${{gy - 3}}" stroke="${{col}}" stroke-width="2.2"/>`);
        svg += `<g class="psg-lane2-leg" data-layer="${{lKey}}" style="cursor:pointer;">` +
               `<rect x="${{rx - 5}}" y="${{gy - 13}}" width="${{barMaxW + 10}}" height="22" rx="5" fill="transparent" class="psg-l2-bg"/>` +
               swSvg +
               `<text x="${{rx + 16}}" y="${{gy}}" fill="${{col}}" font-size="8.8" font-weight="700" font-family="monospace">${{lbl}}</text>` +
               `<text x="${{rx + barMaxW}}" y="${{gy}}" fill="#cbd5e1" font-size="8.5" font-family="monospace" text-anchor="end">${{rngTxt}}</text>` +
               `</g>`;
      }});

      svg += `</svg>`;

      const plotWrap = `<div class="psg-plot-wrap" id="primaryPsgPlotWrap">${{svg}}</div>`;
      bodyEl.innerHTML = ledger + layerBar + dockedHudHtml + plotWrap;

      // Wire fast 60fps zero-shift HUD scrubbing & spotlight handlers
      const svgEl = document.getElementById('psgMainSvg');
      const crossEl = document.getElementById('psgCrosshair');
      const crossBand1 = document.getElementById('psgCrossBand1');
      const crossBand2 = document.getElementById('psgCrossBand2');
      const crossLine = document.getElementById('psgCrossLine');
      const crossDots = document.getElementById('psgCrossDots');
      const crossPillBg = document.getElementById('psgCrossPillBg');
      const crossPillTxt = document.getElementById('psgCrossPillTxt');
      const hintEl = document.getElementById('psgFilterHint');
      const scaleOv = document.getElementById('psgScaleOverlay');
      const hitEl = document.getElementById('psgPlotHit');

      const hudRefs = hudCellSpecs.map(([k], idx) => ({{
        key: k,
        cell: document.getElementById(`psgHudCell${{idx}}`),
        lbl: document.getElementById(`psgHudLbl${{idx}}`),
        val: document.getElementById(`psgHudVal${{idx}}`)
      }}));

      const avgArr = arr => arr.length ? (arr.reduce((a, b) => a + b, 0) / arr.length) : null;

      function updateHudStrip(items, spotlightKeys, isPinned) {{
        const spotSet = new Set(Array.isArray(spotlightKeys) ? spotlightKeys : (spotlightKeys ? [spotlightKeys] : []));
        items.forEach((it, idx) => {{
          const ref = hudRefs[idx];
          if (!ref || !ref.cell) return;
          ref.lbl.textContent = it.lbl;
          ref.lbl.style.color = it.lblCol || 'var(--muted)';
          ref.val.textContent = it.val;
          ref.val.style.color = it.col || '#ffffff';
          const activeLayer = ref.key === 'time' || ref.key === 'hpa' || isLayerActive(ref.key);
          ref.cell.classList.toggle('spotlight', spotSet.has(ref.key));
          ref.cell.classList.toggle('pinned', Boolean(isPinned && idx === 0));
          ref.cell.classList.toggle('dimmed', !activeLayer && !spotSet.has(ref.key));
        }});
      }}

      function renderDefaultSummaryHud(spotKey) {{
        const n = vm.night || {{}};
        const rhGrade = vm.curRh == null ? '' : (vm.curRh < 40 ? 'Dry' : (vm.curRh <= 55 ? 'Ideal' : 'Humid'));
        const soloKey = (!psgSelectedLayers.has('all') && psgSelectedLayers.size === 1) ? Array.from(psgSelectedLayers)[0] : null;
        const effSpot = spotKey || soloKey;
        updateHudStrip([
          {{ lbl: 'NIGHT SUMMARY', val: `${{n.sleep_start_hhmm || '--:--'}} → ${{n.wake_hhmm || '--:--'}}`, col: '#ffffff' }},
          {{ lbl: 'SLEEP STAGE', val: `${{fmtDur(n.net_sleep_minutes)}} (${{Math.round(n.sleep_efficiency_pct || 100)}}% eff)`, col: '#34d399' }},
          {{ lbl: 'COUGHS / NOISE', val: vm.hasCough ? `${{vm.g.cough_total || 0}} (${{vm.g.coughs_per_hour || 0}}/h)` : `${{n.waso_minutes || 0}}m WASO`, col: (vm.g.cough_total || 0) > 0 ? '#fb7185' : '#94a3b8' }},
          {{ lbl: 'MOTION / LUX', val: hasBio ? `${{vm.g.avg_motion_mg != null ? vm.g.avg_motion_mg : '0'}} mG${{vm.g.dark_room_pct != null ? ' • ' + Math.round(vm.g.dark_room_pct) + '% dark' : ''}}` : 'PC+Phone Idle', col: '#c084fc' }},
          {{ lbl: 'CO₂ AIR', val: vm.hasAir ? `${{vm.curCo2}} avg / ${{vm.peakCo2}} pk` : '--', col: (vm.curCo2 != null && vm.curCo2 < 1000) ? '#34d399' : '#fbbf24' }},
          {{ lbl: 'TEMP (°F / °C)', val: vm.curTf != null ? `${{vm.curTf.toFixed(1)}}°F / ${{vm.curTc.toFixed(1)}}°C` : '--', col: (vm.curTf != null && vm.curTf >= 63.0 && vm.curTf <= 68.5) ? '#34d399' : '#fbbf24' }},
          {{ lbl: 'HUMIDITY %', val: vm.curRh != null ? `${{vm.curRh}}% RH (${{rhGrade}})` : '--', col: (vm.curRh != null && vm.curRh >= 40 && vm.curRh <= 55) ? '#38bdf8' : '#fb7185' }},
          {{ lbl: 'BAROMETER', val: vm.curHpa ? `${{vm.curHpa.toFixed(1)}} hPa` : '--', col: '#cbd5e1' }}
        ], effSpot === 'climate' ? ['temp', 'rh'] : effSpot, false);
        hintEl.textContent = defaultHint;
        hintEl.style.color = 'var(--muted)';
      }}

      // Click on Cell 0 when pinned to unpin quickly
      if (hudRefs[0] && hudRefs[0].cell) {{
        hudRefs[0].cell.addEventListener('click', () => {{
          if (psgPinnedBinIdx != null) {{
            psgPinnedBinIdx = null;
            crossEl.style.display = 'none';
            renderDefaultSummaryHud(null);
          }}
        }});
      }}

      function applySpotlight(spotKey) {{
        psgHoverSpotlight = spotKey;
        const grps = svgEl.querySelectorAll('.psg-trace-grp');
        const stageCols = svgEl.querySelectorAll('.psg-stage-col');
        const stageCaps = svgEl.querySelectorAll('.psg-stage-cap');
        const stageEdges = svgEl.querySelectorAll('.psg-stage-edge');
        const clearStageOverlay = () => {{
          stageCols.forEach(r => r.setAttribute('opacity', '0'));
          stageCaps.forEach(l => l.setAttribute('opacity', '0'));
          stageEdges.forEach(l => l.setAttribute('opacity', '0'));
        }};
        scaleOv.innerHTML = '';

        const effectiveKey = (!spotKey && !psgSelectedLayers.has('all') && psgSelectedLayers.size === 1)
          ? Array.from(psgSelectedLayers)[0]
          : spotKey;

        if (!effectiveKey || effectiveKey === 'all') {{
          clearStageOverlay();
          grps.forEach(g => {{
            const k = g.dataset.tkey;
            const baseOp = g.dataset.baseOp != null ? Number(g.dataset.baseOp) : (isLayerActive(k) ? 1 : 0.08);
            g.style.opacity = String(baseOp);
          }});
          return;
        }}

        if (effectiveKey.startsWith('stage:')) {{
          const targetBucket = effectiveKey.slice(6);
          grps.forEach(g => {{
            if (g.dataset.tkey === 'sleep') g.style.opacity = '0.24';
            else if (g.dataset.tkey === 'cough' && targetBucket === 'Disrupted') g.style.opacity = '0.85';
            else g.style.opacity = '0.16';
          }});
          stageCols.forEach(r => {{
            r.setAttribute('opacity', r.dataset.bucket === targetBucket ? '0.46' : '0');
          }});
          stageCaps.forEach(l => {{
            l.setAttribute('opacity', l.dataset.bucket === targetBucket ? '1' : '0');
          }});
          stageEdges.forEach(l => {{
            l.setAttribute('opacity', l.dataset.bucket === targetBucket ? '0.72' : '0');
          }});
          return;
        }}

        clearStageOverlay();
        const matchSet = effectiveKey === 'climate' ? new Set(['temp', 'rh']) : new Set([effectiveKey]);
        grps.forEach(g => {{
          g.style.opacity = matchSet.has(g.dataset.tkey) ? '1' : '0.10';
        }});

        // Render dedicated Y-axis numeric scale ticks inside the active lane for the spotlighted metric
        const rxAxis = padL + plotW - 4;
        let ticks = [];
        if (effectiveKey === 'co2' && vm.hasAir) {{
          const yOfC = v => lane2Bot - ((v - loC) / Math.max(80, hiC - loC)) * (lane2H - 8) - 4;
          ticks = [
            [yOfC(loC), `${{Math.round(loC)}} ppm`, '#34d399'],
            [yOfC(Math.min(hiC, Math.max(loC, 800))), '800 ideal', '#34d399'],
            [yOfC(hiC), `${{Math.round(hiC)}} ppm`, '#fbbf24']
          ];
        }} else if ((effectiveKey === 'temp' || effectiveKey === 'climate') && vm.hasAir) {{
          const fmtAxisT = tf => useCelsius ? `${{((tf - 32) * 5 / 9).toFixed(1)}}°C` : `${{tf.toFixed(1)}}°F`;
          const yOfT = v => lane2Bot - ((v - loTf) / Math.max(4, hiTf - loTf)) * (lane2H - 8) - 4;
          ticks = [
            [yOfT(loTf), fmtAxisT(loTf), '#fbbf24'],
            [yOfT(Math.min(hiTf, Math.max(loTf, 66.0))), `${{fmtAxisT(66.0)}} ideal`, '#34d399'],
            [yOfT(hiTf), fmtAxisT(hiTf), '#fbbf24']
          ];
        }} else if (effectiveKey === 'rh' && vm.hasAir) {{
          const yOfR = v => lane2Bot - ((v - loRh) / Math.max(12, hiRh - loRh)) * (lane2H - 8) - 4;
          ticks = [
            [yOfR(loRh), `${{Math.round(loRh)}}% RH`, '#fb7185'],
            [yOfR(Math.min(hiRh, Math.max(loRh, 45))), '45% ideal', '#34d399'],
            [yOfR(hiRh), `${{Math.round(hiRh)}}% RH`, '#38bdf8']
          ];
        }} else if (effectiveKey === 'motion' && hasBio) {{
          ticks = [
            [lane2Bot - 4, '0 mG still', '#34d399'],
            [lane2Bot - lane2H * 0.25, `${{(hiMot * 0.5).toFixed(0)}} mG`, '#c084fc'],
            [lane2Bot - lane2H * 0.50, `${{hiMot.toFixed(0)}} mG`, '#c084fc']
          ];
        }} else if (effectiveKey === 'cough') {{
          const maxC = Math.max(1, ...bins.map(b => b.coughs || 0));
          ticks = [
            [crownTop + 4, `Peak ${{maxC}}/5m`, '#fb7185'],
            [lane1Top + 0.13 * lane1H, 'Cough wake', '#fb7185']
          ];
        }}
        scaleOv.innerHTML = ticks.map(([y, txt, col]) =>
          `<line x1="${{padL}}" y1="${{y.toFixed(1)}}" x2="${{rxAxis - 72}}" y2="${{y.toFixed(1)}}" stroke="${{col}}" stroke-opacity="0.22" stroke-dasharray="3 3" stroke-width="0.9"/>` +
          `<rect x="${{rxAxis - 70}}" y="${{(y - 8.5).toFixed(1)}}" width="72" height="13" rx="3" fill="rgba(6,12,23,0.92)" stroke="${{col}}" stroke-width="0.75"/>` +
          `<text x="${{rxAxis - 3}}" y="${{(y + 0.5).toFixed(1)}}" fill="${{col}}" font-size="8.3" font-family="monospace" text-anchor="end">${{txt}}</text>`
        ).join('');
      }}

      function showBinHover(idx, svgY) {{
        const g = binGeom[Math.max(0, Math.min(binGeom.length - 1, idx))];
        if (!g) return;
        crossEl.style.display = 'block';
        crossBand1.setAttribute('x', g.x0.toFixed(1));
        crossBand1.setAttribute('height', Math.max(2, g.ySleep - lane1Top).toFixed(1));
        crossBand2.setAttribute('x', g.x0.toFixed(1));
        crossLine.setAttribute('x1', g.xm.toFixed(1));
        crossLine.setAttribute('x2', g.xm.toFixed(1));

        const endHhmm = g.b.end_hhmm || '';
        const pillSpan = endHhmm ? `${{g.b.hhmm}}→${{endHhmm}}` : g.b.hhmm;
        const isPinned = psgPinnedBinIdx != null;
        const pillLabel = (isPinned ? '📌 ' : '') + pillSpan;
        const pillW = isPinned ? 104 : 88;
        const pillX = Math.max(padL, Math.min(padL + plotW - pillW, g.xm - pillW / 2));
        crossPillBg.setAttribute('x', pillX.toFixed(1));
        crossPillBg.setAttribute('width', String(pillW));
        crossPillBg.setAttribute('stroke', isPinned ? '#34d399' : '#38bdf8');
        crossPillTxt.setAttribute('x', (pillX + pillW / 2).toFixed(1));
        crossPillTxt.textContent = pillLabel;

        // Collect all active curve beacons across both lanes; match nearest curve within the cursor's lane!
        const allDots = [];
        if (showSleep) allDots.push(['sleep', g.ySleep, g.sm.col, 1]);
        if (showCough && g.yCough != null) allDots.push(['cough', g.yCough, '#fb7185', 1]);
        if (showMotion && g.yMot != null) allDots.push(['motion', g.yMot, '#c084fc', 2]);
        if (showCo2 && g.yCo2 != null) allDots.push(['co2', g.yCo2, '#34d399', 2]);
        if (showTemp && g.yTemp != null) allDots.push(['temp', g.yTemp, '#fbbf24', 2]);
        if (showRh && g.yRh != null) allDots.push(['rh', g.yRh, '#38bdf8', 2]);

        const cursorLane = svgY <= divY ? 1 : 2;
        let nearestKey = (!psgSelectedLayers.has('all') && psgSelectedLayers.size === 1)
          ? Array.from(psgSelectedLayers)[0]
          : null;
        if (!nearestKey) {{
          let bestDist = 34;
          allDots.forEach(([k, cy, , ln]) => {{
            if (ln !== cursorLane) return;
            const d = Math.abs(svgY - cy);
            if (d < bestDist) {{ bestDist = d; nearestKey = k; }}
          }});
        }}

        crossDots.innerHTML = allDots.map(([k, cy, col]) => {{
          const isNear = k === nearestKey;
          return (isNear ? `<circle cx="${{g.xm.toFixed(1)}}" cy="${{cy.toFixed(1)}}" r="7.5" fill="none" stroke="${{col}}" stroke-width="1.6" opacity="0.9"/>` : '') +
                 `<circle cx="${{g.xm.toFixed(1)}}" cy="${{cy.toFixed(1)}}" r="${{isNear ? 4.4 : 3.3}}" fill="${{col}}" stroke="#060c17" stroke-width="1.25"/>`;
        }}).join('');

        // Populate locked-height 8-cell Docked Telemetry Inspector Strip with exact raw bin values
        const timeSpan = endHhmm ? `${{g.b.hhmm}} → ${{endHhmm}}` : g.b.hhmm;
        const relBins = firstInIdx >= 0 ? (g.i - firstInIdx) : g.i;
        const sliceLbl = isPinned
          ? '📌 PINNED (UNPIN)'
          : (g.inWin ? `TIME SLICE (+${{fmtDur(Math.max(0, relBins * 5))}})` : (g.i < firstInIdx ? 'PRE-ONSET CONTEXT' : 'POST-WAKE CONTEXT'));

        const stageVal = g.inWin ? g.sm.full : (g.i < firstInIdx ? `Pre-Bed (${{g.sm.lbl}})` : `Post-Wake (${{g.sm.lbl}})`);
        const stageCol = g.inWin ? g.sm.col : '#94a3b8';

        const cCnt = g.b.coughs || 0;
        const dbPart = (g.b.has_ep && g.b.peak_db != null && g.b.peak_db > -64) ? ` • ${{g.b.peak_db.toFixed(1)}} dB` : '';
        const coughVal = `${{cCnt}} in 5m${{dbPart}}`;
        const coughCol = cCnt > 0 ? '#fb7185' : '#94a3b8';

        const motVal = g.b.has_ep
          ? `${{Number(g.b.motion_mg || 0).toFixed(1)}} mG${{(g.b.lux != null && g.b.lux >= 0) ? ' • ' + Number(g.b.lux).toFixed(1) + ' lx' : ''}}`
          : 'No bedside epoch';
        const motCol = g.b.has_ep ? '#c084fc' : '#64748b';

        let co2Val = '--', co2Col = '#64748b', tempVal = '--', tempCol = '#64748b', rhVal = '--', rhCol = '#64748b', hpaVal = '--';
        if (g.e) {{
          const cTag = g.e.co2 < 800 ? 'Optimal' : (g.e.co2 < 1000 ? 'Good' : 'Elevated');
          co2Val = `${{g.e.co2}} ppm (${{cTag}})`;
          co2Col = g.e.co2 < 1000 ? '#34d399' : '#fbbf24';
          tempVal = `${{g.e.tf.toFixed(1)}}°F / ${{g.e.tc.toFixed(1)}}°C`;
          tempCol = (g.e.tf >= 63.0 && g.e.tf <= 68.5) ? '#34d399' : '#fbbf24';
          const rTag = g.e.rh < 40 ? 'Dry' : (g.e.rh <= 55 ? 'Ideal' : 'Humid');
          rhVal = `${{g.e.rh}}% RH (${{rTag}})`;
          rhCol = (g.e.rh >= 40 && g.e.rh <= 55) ? '#38bdf8' : (g.e.rh < 40 ? '#fb7185' : '#fbbf24');
          hpaVal = g.e.hpa ? `${{g.e.hpa.toFixed(1)}} hPa` : '--';
        }}

        updateHudStrip([
          {{ lbl: sliceLbl, lblCol: isPinned ? 'var(--cyan)' : 'var(--muted)', val: timeSpan, col: isPinned ? '#38bdf8' : '#ffffff' }},
          {{ lbl: 'SLEEP STAGE', val: stageVal, col: stageCol }},
          {{ lbl: 'COUGHS / PEAK dB', val: coughVal, col: coughCol }},
          {{ lbl: 'MOTION / LUX', val: motVal, col: motCol }},
          {{ lbl: 'CO₂ AIR', val: co2Val, col: co2Col }},
          {{ lbl: 'TEMP (°F / °C)', val: tempVal, col: tempCol }},
          {{ lbl: 'HUMIDITY %', val: rhVal, col: rhCol }},
          {{ lbl: 'BAROMETER', val: hpaVal, col: '#cbd5e1' }}
        ], nearestKey, isPinned);

        if (isPinned) {{
          hintEl.textContent = `📌 Pinned ${{timeSpan}} — click chart or pinned cell to unpin`;
          hintEl.style.color = 'var(--cyan)';
        }} else {{
          hintEl.textContent = defaultHint;
          hintEl.style.color = 'var(--muted)';
        }}
      }}

      // Initialize HUD strip & scale overlay cleanly on render
      applySpotlight(null);
      if (psgPinnedBinIdx != null && psgPinnedBinIdx < binGeom.length) {{
        showBinHover(psgPinnedBinIdx, lane1Top + lane1H * 0.5);
      }} else {{
        psgPinnedBinIdx = null;
        renderDefaultSummaryHud(null);
      }}

      function eventToBinAndY(ev) {{
        const pt = ev.touches && ev.touches[0] ? ev.touches[0] : ev;
        const rect = svgEl.getBoundingClientRect();
        const scaleX = W / Math.max(1, rect.width);
        const scaleY = H / Math.max(1, rect.height);
        const sx = (pt.clientX - rect.left) * scaleX;
        const sy = (pt.clientY - rect.top) * scaleY;
        const idx = Math.max(0, Math.min(bins.length - 1, Math.floor((sx - padL) / step)));
        return {{ idx, sy }};
      }}

      hitEl.addEventListener('mousemove', (ev) => {{
        if (psgPinnedBinIdx != null) return;
        const {{ idx, sy }} = eventToBinAndY(ev);
        showBinHover(idx, sy);
      }});
      hitEl.addEventListener('touchstart', (ev) => {{
        psgPinnedBinIdx = null;
        const {{ idx, sy }} = eventToBinAndY(ev);
        showBinHover(idx, sy);
      }}, {{ passive: true }});
      hitEl.addEventListener('touchmove', (ev) => {{
        const {{ idx, sy }} = eventToBinAndY(ev);
        showBinHover(idx, sy);
      }}, {{ passive: true }});
      hitEl.addEventListener('click', (ev) => {{
        const {{ idx, sy }} = eventToBinAndY(ev);
        if (psgPinnedBinIdx === idx) {{
          psgPinnedBinIdx = null;
          showBinHover(idx, sy);
        }} else {{
          psgPinnedBinIdx = idx;
          showBinHover(idx, sy);
        }}
      }});
      hitEl.addEventListener('mouseleave', () => {{
        if (psgPinnedBinIdx != null) return;
        crossEl.style.display = 'none';
        renderDefaultSummaryHud(null);
      }});

      function previewLayerInHud(lKey) {{
        applySpotlight(lKey);
        if (psgPinnedBinIdx == null) {{
          renderDefaultSummaryHud(lKey === 'all' ? null : lKey);
        }}
      }}

      // Signal layer chips: hover spotlights that signal + right-axis scale ticks; click solos/toggles
      document.querySelectorAll('#psgChipGroup .psg-chip').forEach(btn => {{
        const lKey = btn.dataset.layer;
        btn.addEventListener('mouseenter', () => previewLayerInHud(lKey));
        btn.addEventListener('mouseleave', () => {{
          applySpotlight(null);
          if (psgPinnedBinIdx == null) renderDefaultSummaryHud(null);
        }});
        btn.addEventListener('click', () => togglePsgLayer(lKey));
      }});

      // Lower-right microclimate range rows: hover spotlights trace + scale ticks; click solos/toggles
      svgEl.querySelectorAll('.psg-lane2-leg').forEach(grp => {{
        const lKey = grp.dataset.layer;
        grp.addEventListener('mouseenter', () => {{
          const bg = grp.querySelector('.psg-l2-bg');
          if (bg) bg.setAttribute('fill', 'rgba(56, 189, 248, 0.09)');
          previewLayerInHud(lKey);
        }});
        grp.addEventListener('mouseleave', () => {{
          const bg = grp.querySelector('.psg-l2-bg');
          if (bg) bg.setAttribute('fill', 'transparent');
          applySpotlight(null);
          if (psgPinnedBinIdx == null) renderDefaultSummaryHud(null);
        }});
        grp.addEventListener('click', () => togglePsgLayer(lKey));
      }});

      // Upper-right stage sparkbars: hover highlights in-window stage intervals & displays stage metrics in Docked HUD!
      svgEl.querySelectorAll('.psg-spark-hit').forEach(grp => {{
        const bucket = grp.dataset.bucket;
        const lbl = grp.dataset.label;
        const col = grp.dataset.color;
        grp.addEventListener('mouseenter', () => {{
          applySpotlight('stage:' + bucket);
          const bgRect = grp.querySelector('.psg-spark-bg');
          if (bgRect) bgRect.setAttribute('fill', 'rgba(56, 189, 248, 0.09)');
          const acc = stageEnvAcc[bucket];
          const sMin = stageMins[bucket];
          const pct = ((sMin / totStageMin) * 100).toFixed(1);
          const mMot = avgArr(acc.mot);
          const mCo2 = avgArr(acc.co2);
          const mTf = avgArr(acc.tf);
          const mTc = avgArr(acc.tc);
          const mRh = avgArr(acc.rh);
          const mHpa = avgArr(acc.hpa);
          updateHudStrip([
            {{ lbl: 'STAGE BREAKDOWN', lblCol: col, val: `■ ${{lbl}} Stage`, col }},
            {{ lbl: 'IN-WINDOW TIME', val: `${{fmtDur(sMin)}} (${{pct}}%)`, col }},
            {{ lbl: 'COUGHS IN STAGE', val: `${{acc.coughs}} bursts`, col: acc.coughs > 0 ? '#fb7185' : '#94a3b8' }},
            {{ lbl: 'MEAN MOTION', val: mMot != null ? `${{mMot.toFixed(1)}} mG` : `${{counts[bucket]}} × 5m bins`, col: '#c084fc' }},
            {{ lbl: 'MEAN CO₂', val: mCo2 != null ? `${{Math.round(mCo2)}} ppm` : '--', col: '#34d399' }},
            {{ lbl: 'MEAN TEMP', val: mTf != null ? `${{mTf.toFixed(1)}}°F / ${{mTc.toFixed(1)}}°C` : '--', col: '#fbbf24' }},
            {{ lbl: 'MEAN HUMIDITY', val: mRh != null ? `${{Math.round(mRh)}}% RH` : '--', col: '#38bdf8' }},
            {{ lbl: 'MEAN BAROMETER', val: mHpa != null ? `${{mHpa.toFixed(1)}} hPa` : `${{counts[bucket]}} bins`, col: '#cbd5e1' }}
          ], 'sleep', false);
        }});
        grp.addEventListener('mouseleave', () => {{
          applySpotlight(null);
          const bgRect = grp.querySelector('.psg-spark-bg');
          if (bgRect) bgRect.setAttribute('fill', 'transparent');
          if (psgPinnedBinIdx != null) {{
            showBinHover(psgPinnedBinIdx, lane1Top + lane1H * 0.5);
          }} else {{
            renderDefaultSummaryHud(null);
          }}
        }});
      }});

      // Top Instrument Ledger cards: hover spotlights matching trace & renders breakdown in Docked HUD (zero popover!)
      document.querySelectorAll('#psgLedgerGrid .psg-ledger-card').forEach(card => {{
        const lType = card.dataset.ledger;
        const spot = card.dataset.spot;
        card.addEventListener('mouseenter', () => {{
          card.classList.add('active');
          if (spot && spot !== 'all') applySpotlight(spot);
          const n = vm.night || {{}};
          const sc = n.score || {{}};
          const ne = vm.ne || {{}};
          const drift = (rep.summary && rep.summary.midpoint_drift) || {{}};
          if (lType === 'window') {{
            updateHudStrip([
              {{ lbl: 'SLEEP WINDOW', lblCol: 'var(--cyan)', val: `${{n.sleep_start_hhmm || '--'}} → ${{n.wake_hhmm || '--'}}`, col: '#fff' }},
              {{ lbl: 'TOTAL IN BED', val: fmtDur(n.window_minutes), col: '#60a5fa' }},
              {{ lbl: 'MIDPOINT', val: n.midpoint_hhmm || '--:--', col: '#38bdf8' }},
              {{ lbl: 'PRE-SLEEP CUE', val: (n.bedtime_trigger || '--').replace('pc_media:', 'Media: '), col: '#c084fc' }},
              {{ lbl: 'POST-PC PHONE', val: n.post_pc_phone_minutes > 0 ? `+${{n.post_pc_phone_minutes}}m` : '0m', col: '#c084fc' }},
              {{ lbl: 'TARGET WINDOW', val: `${{rep.config.target_bedtime}}→${{rep.config.target_wake}}`, col: '#94a3b8' }},
              {{ lbl: 'CONFIDENCE', val: n.confidence_score != null ? `${{n.confidence_score}}/100` : (n.confidence || '--'), col: '#34d399' }},
              {{ lbl: 'IN-WIN EPOCHS', val: `${{totInWin}} × 5m`, col: '#cbd5e1' }}
            ], 'sleep', false);
          }} else if (lType === 'net') {{
            updateHudStrip([
              {{ lbl: 'NET SLEEP', lblCol: 'var(--emerald)', val: fmtDur(n.net_sleep_minutes), col: '#34d399' }},
              {{ lbl: 'EFFICIENCY', val: `${{n.sleep_efficiency_pct != null ? Math.round(n.sleep_efficiency_pct) : 100}}%`, col: '#34d399' }},
              {{ lbl: 'DEEP STILLNESS', val: fmtDur(stageMins.Deep), col: '#34d399' }},
              {{ lbl: 'LIGHT SLEEP', val: fmtDur(stageMins.Light), col: '#60a5fa' }},
              {{ lbl: 'RESTLESS', val: fmtDur(stageMins.Restless), col: '#fbbf24' }},
              {{ lbl: 'IN-WIN WAKE', val: fmtDur(stageMins.Disrupted), col: '#fb7185' }},
              {{ lbl: 'TARGET GOAL', val: `${{(rep.config && rep.config.target_sleep_hours) || 8}}h`, col: '#cbd5e1' }},
              {{ lbl: '7D SLEEP DEBT', val: `${{((rep.summary && rep.summary.sleep_debt_7d_hours) || 0).toFixed(1)}}h`, col: '#fbbf24' }}
            ], 'sleep', false);
          }} else if (lType === 'resp') {{
            updateHudStrip([
              {{ lbl: 'RESPIRATORY', lblCol: 'var(--coral)', val: `${{vm.g.cough_total || 0}} coughs`, col: '#fb7185' }},
              {{ lbl: 'HOURLY RATE', val: `${{vm.g.coughs_per_hour || 0}} / hr`, col: '#fb7185' }},
              {{ lbl: 'COUGH BOUTS', val: `${{(vm.g.cough_bouts || []).length}} bout(s)`, col: '#fbbf24' }},
              {{ lbl: 'WASO AWAKE', val: `${{n.waso_minutes || 0}}m (${{n.awakenings || 0}}x)`, col: '#c084fc' }},
              {{ lbl: 'NOISE FLOOR', val: vm.g.noise_floor_db != null ? `${{vm.g.noise_floor_db}} dB` : '--', col: '#94a3b8' }},
              {{ lbl: '1M COVERAGE', val: vm.g.epoch_coverage_pct != null ? `${{vm.g.epoch_coverage_pct}}%` : '--', col: '#34d399' }},
              {{ lbl: 'MEAN RH %', val: vm.curRh != null ? `${{vm.curRh}}% RH` : '--', col: '#38bdf8' }},
              {{ lbl: 'MEAN CO₂', val: vm.curCo2 != null ? `${{vm.curCo2}} ppm` : '--', col: '#34d399' }}
            ], 'cough', false);
          }} else if (lType === 'co2') {{
            updateHudStrip([
              {{ lbl: 'ARANET4 CO₂', lblCol: 'var(--emerald)', val: `${{vm.curCo2}} ppm avg`, col: '#34d399' }},
              {{ lbl: 'OVERNIGHT PEAK', val: `${{vm.peakCo2}} ppm`, col: (vm.peakCo2 || 0) < 1000 ? '#34d399' : '#fbbf24' }},
              {{ lbl: 'OVERNIGHT MIN', val: co2Vals.length ? `${{Math.min(...co2Vals)}} ppm` : '--', col: '#34d399' }},
              {{ lbl: 'TIME ≥1000 PPM', val: `${{ne.minutes_over_1000_ppm != null ? ne.minutes_over_1000_ppm : 0}}m`, col: '#fbbf24' }},
              {{ lbl: 'VENT GRADE', val: ne.ventilation_grade || 'Optimal', col: '#38bdf8' }},
              {{ lbl: 'AIR SCORE', val: vm.airScore != null ? `${{vm.airScore}}/100` : '--', col: '#34d399' }},
              {{ lbl: 'MEAN TEMP', val: vm.tempTxt, col: '#fbbf24' }},
              {{ lbl: 'BAROMETER', val: vm.curHpa ? `${{vm.curHpa.toFixed(1)}} hPa` : '--', col: '#cbd5e1' }}
            ], 'co2', false);
          }} else if (lType === 'climate') {{
            updateHudStrip([
              {{ lbl: 'MICROCLIMATE', lblCol: 'var(--amber)', val: vm.tempTxt, col: '#fbbf24' }},
              {{ lbl: 'TEMP (°F / °C)', val: vm.curTf != null ? `${{vm.curTf.toFixed(1)}}°F / ${{vm.curTc.toFixed(1)}}°C` : '--', col: '#fbbf24' }},
              {{ lbl: 'TEMP RANGE', val: tfVals.length ? `${{fmtRngT(Math.min(...tfVals))}}–${{fmtRngT(Math.max(...tfVals))}}` : '--', col: '#34d399' }},
              {{ lbl: 'HUMIDITY MEAN', val: `${{vm.curRh}}% RH`, col: '#38bdf8' }},
              {{ lbl: 'RH RANGE', val: rhVals.length ? `${{Math.min(...rhVals)}}–${{Math.max(...rhVals)}}%` : '--', col: '#38bdf8' }},
              {{ lbl: 'TIME <40% RH', val: `${{ne.minutes_under_40_rh != null ? ne.minutes_under_40_rh : 0}}m`, col: '#fb7185' }},
              {{ lbl: 'AIR SCORE', val: vm.airScore != null ? `${{vm.airScore}}/100` : '--', col: '#34d399' }},
              {{ lbl: 'BAROMETER', val: vm.curHpa ? `${{vm.curHpa.toFixed(1)}} hPa` : '--', col: '#cbd5e1' }}
            ], ['temp', 'rh'], false);
          }} else {{
            updateHudStrip([
              {{ lbl: 'HABIT SCORE', lblCol: 'var(--emerald)', val: vm.sleepScore != null ? `${{vm.sleepScore}}/100` : '--', col: '#34d399' }},
              {{ lbl: 'DURATION PTS', val: sc.duration_pts != null ? `${{sc.duration_pts}}/35` : '--', col: '#34d399' }},
              {{ lbl: 'CONSISTENCY', val: sc.consistency_pts != null ? `${{sc.consistency_pts}}/25` : '--', col: '#60a5fa' }},
              {{ lbl: 'CONTINUITY', val: sc.continuity_pts != null ? `${{sc.continuity_pts}}/20` : '--', col: '#38bdf8' }},
              {{ lbl: 'HYGIENE PTS', val: sc.hygiene_pts != null ? `${{sc.hygiene_pts}}/20` : '--', col: '#c084fc' }},
              {{ lbl: 'REGULARITY SRI', val: rep.summary && rep.summary.sleep_regularity_index != null ? `${{rep.summary.sleep_regularity_index}}/100` : '--', col: '#34d399' }},
              {{ lbl: 'PHASE DRIFT', val: drift.slope_min_per_night != null ? `${{drift.slope_min_per_night >= 0 ? '+' : ''}}${{drift.slope_min_per_night}}m/nt` : '--', col: '#fbbf24' }},
              {{ lbl: 'CONFIDENCE', val: n.confidence_score != null ? `${{n.confidence_score}}/100` : '--', col: '#cbd5e1' }}
            ], null, false);
          }}
        }});
        card.addEventListener('mouseleave', () => {{
          card.classList.remove('active');
          applySpotlight(null);
          if (psgPinnedBinIdx != null) {{
            showBinHover(psgPinnedBinIdx, lane1Top + lane1H * 0.5);
          }} else {{
            renderDefaultSummaryHud(null);
          }}
        }});
      }});
    }}

    function renderDurationChart(rep) {{
      const el = document.getElementById('durationChart');
      const complete = (rep.nights || []).filter(n => n.status === 'complete' && n.net_sleep_minutes != null);
      if (!complete.length) {{
        el.innerHTML = '<div style="color:var(--muted);font-size:0.82rem;padding:24px 0;">No completed overnight episodes in selected window.</div>';
        return;
      }}
      const W = 620, H = 210, padL = 36, padR = 14, padT = 16, padB = 34;
      const maxH = Math.max(11, rep.config.target_sleep_hours + 2.5, ...complete.map(n => n.net_sleep_minutes / 60));
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const yOf = h => padT + plotH - (Math.min(maxH, h) / maxH) * plotH;
      const barW = Math.max(6, Math.min(26, (plotW / complete.length) * 0.68));
      const step = plotW / complete.length;

      let grid = '';
      for (let h = 0; h <= Math.floor(maxH); h += 2) {{
        const y = yOf(h);
        grid += `<line x1="${{padL}}" y1="${{y}}" x2="${{W - padR}}" y2="${{y}}" stroke="#1d3152" stroke-width="1"/>`;
        grid += `<text x="${{padL - 6}}" y="${{y + 4}}" fill="#88a0c4" font-size="10" font-family="monospace" text-anchor="end">${{h}}h</text>`;
      }}
      const ty = yOf(rep.config.target_sleep_hours);
      grid += `<line x1="${{padL}}" y1="${{ty}}" x2="${{W - padR}}" y2="${{ty}}" stroke="#38bdf8" stroke-dasharray="4 4" stroke-width="1.4"/>`;

      let bars = '';
      let pts = [];
      complete.forEach((n, idx) => {{
        const hrs = n.net_sleep_minutes / 60;
        const cx = padL + idx * step + step / 2;
        const y = yOf(hrs);
        const color = hrs >= rep.config.target_sleep_hours - 0.5 ? '#34d399' : (hrs >= 6.0 ? '#fbbf24' : '#fb7185');
        bars += `<rect x="${{cx - barW / 2}}" y="${{y}}" width="${{barW}}" height="${{padT + plotH - y}}" rx="3" fill="${{color}}" opacity="0.86">` +
                `<title>${{n.night_date}} (${{n.weekday}}): ${{fmtDur(n.net_sleep_minutes)}}</title></rect>`;
        if (complete.length <= 16 || idx % Math.ceil(complete.length / 10) === 0) {{
          bars += `<text x="${{cx}}" y="${{H - 10}}" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="middle">${{n.night_date.slice(5)}}</text>`;
        }}
        const slice = complete.slice(Math.max(0, idx - 6), idx + 1);
        const avg7 = slice.reduce((a, b) => a + b.net_sleep_minutes / 60, 0) / slice.length;
        pts.push(`${{cx.toFixed(1)}},${{yOf(avg7).toFixed(1)}}`);
      }});
      const line = pts.length > 1 ? `<polyline fill="none" stroke="#818cf8" stroke-width="2.4" points="${{pts.join(' ')}}"/>` : '';
      el.innerHTML = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;">${{grid}}${{bars}}${{line}}</svg>`;
    }}

    function renderWeekdayChart(rep) {{
      const el = document.getElementById('weekdayChart');
      const rows = (rep.summary && rep.summary.weekday_breakdown) || [];
      if (!rows.length) {{ el.innerHTML = ''; return; }}
      el.innerHTML = rows.map(r => {{
        const hrs = r.avg_sleep_minutes ? (r.avg_sleep_minutes / 60) : 0;
        const pct = Math.min(100, (hrs / 10.5) * 100);
        const col = hrs >= (rep.config.target_sleep_hours - 0.5) ? 'var(--emerald)' : (hrs >= 6 ? 'var(--amber)' : 'var(--coral)');
        return `
          <div style="display:grid;grid-template-columns:42px 1fr 118px;gap:10px;align-items:center;margin-bottom:8px;font-family:var(--mono);font-size:0.75rem;">
            <strong style="color:#fff">${{r.weekday}}</strong>
            <div style="height:12px;background:#070d18;border-radius:999px;overflow:hidden;border:1px solid var(--border);">
              <div style="width:${{pct}}%;height:100%;background:${{col}};border-radius:999px;"></div>
            </div>
            <span style="text-align:right;color:var(--muted)">${{r.avg_sleep_minutes ? fmtDur(r.avg_sleep_minutes) + ' @ ' + r.avg_bedtime_hhmm : '--'}}</span>
          </div>`;
      }}).join('');
    }}

    function renderInsights(rep) {{
      const ul = document.getElementById('insightsList');
      ul.innerHTML = (rep.insights || []).map(txt => `<li>${{txt}}</li>`).join('');
    }}

    function renderRecentEvents(st) {{
      const box = document.getElementById('recentEvents');
      const evs = st.recent_events || [];
      if (!evs.length) {{
        box.innerHTML = '<div style="color:var(--muted)">No events yet.</div>';
        return;
      }}
      box.innerHTML = evs.map(e => {{
        const badgeCol = e.source === 'phone' ? '#c084fc' : '#38bdf8';
        const t = (e.iso_ts || '').replace('T', ' ').slice(5, 19);
        return `<div style="display:flex;justify-content:space-between;gap:8px;padding:4px 6px;background:var(--bg-elev);border-radius:5px;">
          <span><strong style="color:${{badgeCol}}">[${{e.source.toUpperCase()}}]</strong> ${{e.kind}} <span style="color:var(--muted)">${{e.detail || ''}}</span></span>
          <span style="color:var(--muted)">${{t}}</span>
        </div>`;
      }}).join('');
    }}

    function renderTable(rep) {{
      const tb = document.getElementById('nightTableBody');
      const rows = [...(rep.nights || [])].reverse();
      tb.innerHTML = rows.map(n => {{
        const sc = n.score ? n.score.total : null;
        const scHtml = sc != null ? `<span class="score-badge ${{scoreClass(sc)}}">${{sc}}</span>` : '--';
        const trig = (n.bedtime_trigger || '--')
          .replace('pc_media:', '🎬 Media: ')
          .replace('pc_input', '⌨️ PC Input')
          .replace('phone', '📱 Android Phone');
        const extraPhone = n.post_pc_phone_minutes > 0 ? ` <span style="color:var(--violet)">(+${{n.post_pc_phone_minutes}}m phone)</span>` : '';
        const note = n.note || {{}};
        const tags = (note.tags || []).map(t => `<span style="color:var(--cyan);font-size:0.71rem;margin-right:4px;">#${{t}}</span>`).join('');
        const stars = note.quality_rating ? `★${{note.quality_rating}}/5 ` : '';
        const g = n.granular || {{}};
        const effTxt = n.sleep_efficiency_pct != null ? ` <span style="color:var(--muted);font-size:0.72rem;">(${{Math.round(n.sleep_efficiency_pct)}}%)</span>` : '';
        const coughBadge = g.has_biometrics && g.cough_total > 0 ? ` <span style="color:var(--coral)">&bull; ${{g.cough_total}} coughs</span>` : '';
        const ne = n.environment || {{}};
        const envBadge = ne.has_env
          ? `<div style="color:var(--cyan);font-size:0.7rem;">🌿 ${{ne.co2_mean_ppm}}ppm &bull; ${{useCelsius ? ne.temp_mean_c + '°C' : ne.temp_mean_f + '°F'}} &bull; ${{ne.humidity_mean_pct}}%</div>`
          : '';
        const tierLbl = (g.has_biometrics ? '<span style="color:var(--emerald)">Actigraphy+Cough</span>' :
          (g.has_symptom_override ? '<span style="color:var(--coral)">Flu/Manual Override</span>' : '<span style="color:var(--muted)">PC-Only Unverified</span>')) + envBadge;
        return `<tr style="cursor:pointer" onclick='openNoteModal(${{JSON.stringify(n).replace(/'/g, "&#39;")}})'>
          <td style="font-family:var(--mono)"><strong>${{n.night_date}}</strong> <span style="color:var(--muted)">${{n.weekday}}</span></td>
          <td style="font-family:var(--mono)">${{n.sleep_start_hhmm}}</td>
          <td style="font-family:var(--mono)">${{n.wake_hhmm}}</td>
          <td style="font-family:var(--mono)"><strong>${{n.status === 'away_untracked' ? 'Away / Untracked' : fmtDur(n.net_sleep_minutes)}}</strong>${{effTxt}}</td>
          <td style="font-family:var(--mono)">${{n.waso_minutes}}m (${{n.awakenings}})${{coughBadge}}</td>
          <td>${{trig}}${{extraPhone}}</td>
          <td>${{stars}}${{tags}}${{note.notes ? '<span style="color:var(--muted)">' + note.notes.slice(0, 28) + '</span>' : ''}}</td>
          <td style="font-family:var(--mono)">${{tierLbl}}</td>
          <td>${{scHtml}}</td>
        </tr>`;
      }}).join('');
    }}

    function openNoteModal(n) {{
      document.getElementById('noteDate').value = n.night_date;
      document.getElementById('noteModalTitle').textContent = `Sleep & Symptom Check-In — ${{n.night_date}} (${{n.weekday}})`;
      const note = n.note || {{}};
      document.getElementById('noteRating').value = note.quality_rating || '';
      document.getElementById('noteManualHours').value = note.manual_sleep_minutes != null ? (note.manual_sleep_minutes / 60).toFixed(2).replace(/\\.00$/, '') : '';
      document.getElementById('noteText').value = note.notes || '';
      const active = new Set(note.tags || []);
      document.querySelectorAll('#tagChips .tag-chip').forEach(ch => {{
        ch.classList.toggle('active', active.has(ch.dataset.tag));
      }});
      document.getElementById('noteModal').showModal();
    }}

    document.getElementById('inspectNightSelect').addEventListener('change', (e) => {{
      selectedNightDate = e.target.value;
      if (currentReport) {{
        renderPrimaryPolysomnogram(currentReport, currentEnvHistory, currentStatus || {{}});
        renderHypnogram(currentReport);
        renderGranularInspector(currentReport);
      }}
    }});

    document.querySelectorAll('#tagChips .tag-chip').forEach(ch => {{
      ch.addEventListener('click', () => ch.classList.toggle('active'));
    }});

    document.getElementById('noteForm').addEventListener('submit', async (e) => {{
      e.preventDefault();
      const night_date = document.getElementById('noteDate').value;
      const rVal = document.getElementById('noteRating').value;
      const mhVal = document.getElementById('noteManualHours').value;
      const tags = Array.from(document.querySelectorAll('#tagChips .tag-chip.active')).map(c => c.dataset.tag);
      const notes = document.getElementById('noteText').value;
      await authedPost('/api/v1/notes', {{
        night_date,
        quality_rating: rVal ? Number(rVal) : null,
        manual_sleep_hours: mhVal !== '' ? Number(mhVal) : null,
        tags,
        notes
      }});
      document.getElementById('noteModal').close();
      loadDashboard();
    }});

    document.getElementById('btnSettings').addEventListener('click', () => {{
      if (currentReport) {{
        document.getElementById('inTargetHours').value = currentReport.config.target_sleep_hours;
        document.getElementById('inTargetBed').value = currentReport.config.target_bedtime;
        document.getElementById('inTargetWake').value = currentReport.config.target_wake;
      }}
      document.getElementById('settingsModal').showModal();
    }});

    document.getElementById('settingsForm').addEventListener('submit', async (e) => {{
      e.preventDefault();
      await authedPost('/api/v1/settings', {{
        target_sleep_hours: Number(document.getElementById('inTargetHours').value),
        target_bedtime: document.getElementById('inTargetBed').value,
        target_wake: document.getElementById('inTargetWake').value
      }});
      document.getElementById('settingsModal').close();
      loadDashboard();
    }});

    document.getElementById('btnExportMd').addEventListener('click', () => {{
      const days = document.getElementById('daysSelect').value || 30;
      window.open(withTokenUrl(`/api/v1/report.md?days=${{days}}`), '_blank');
    }});

    document.getElementById('daysSelect').addEventListener('change', loadDashboard);
    document.getElementById('envHoursSelect').addEventListener('change', loadDashboard);

    function stepSelectedNight(delta) {{
      if (!currentReport) return;
      psgPinnedBinIdx = null;
      const valid = [...(currentReport.nights || [])].filter(n => n.sleep_start_mod != null).reverse();
      if (!valid.length) return;
      const idx = valid.findIndex(n => n.night_date === selectedNightDate);
      const nextIdx = Math.max(0, Math.min(valid.length - 1, (idx < 0 ? 0 : idx) + delta));
      selectedNightDate = valid[nextIdx].night_date;
      renderPrimaryPolysomnogram(currentReport, currentEnvHistory, currentStatus || {{}});
      renderHypnogram(currentReport);
      renderGranularInspector(currentReport);
    }}

    document.getElementById('btnPrevNight').addEventListener('click', () => stepSelectedNight(1));
    document.getElementById('btnNextNight').addEventListener('click', () => stepSelectedNight(-1));

    document.getElementById('studioNightSelect').addEventListener('change', (e) => {{
      selectedNightDate = e.target.value;
      psgPinnedBinIdx = null;
      if (currentReport) {{
        renderPrimaryPolysomnogram(currentReport, currentEnvHistory, currentStatus || {{}});
        renderHypnogram(currentReport);
        renderGranularInspector(currentReport);
      }}
    }});

    const aranetDevSelEl = document.getElementById('aranetDeviceSelect');
    if (aranetDevSelEl) {{
      aranetDevSelEl.addEventListener('change', async (e) => {{
        const val = e.target.value || '';
        selectedAranetDevice = val;
        psgPinnedBinIdx = null;
        if (!REMOTE_PORTAL || API_TOKEN) {{
          try {{
            await authedPost('/api/v1/settings', {{ aranet4_device: val }});
          }} catch (err) {{}}
        }}
        await loadDashboard();
      }});
    }}

    function toggleTempUnit() {{
      useCelsius = !useCelsius;
      safeSetStorage('somnus_use_celsius', useCelsius ? '1' : '0');
      if (currentReport) {{
        renderPrimaryPolysomnogram(currentReport, currentEnvHistory, currentStatus || {{}});
        renderGranularInspector(currentReport);
        renderAranetPanel(currentReport, currentEnvHistory);
        renderTable(currentReport);
      }}
      fetchStatusFast();
    }}

    document.getElementById('btnTempUnit').addEventListener('click', toggleTempUnit);
    document.getElementById('btnStudioUnit').addEventListener('click', toggleTempUnit);

    document.getElementById('btnAranetScan').addEventListener('click', async () => {{
      const msg = document.getElementById('aranetStatusMsg');
      msg.style.display = 'block';
      msg.style.color = 'var(--cyan)';
      msg.textContent = 'Scanning passive BLE (0x0702) for nearby Aranet4...';
      try {{
        const res = await authedPost('/api/v1/aranet/scan');
        const j = await res.json();
        if (res.ok && j.latest) {{
          msg.style.color = 'var(--emerald)';
          msg.textContent = `✓ Live BLE captured from ${{j.latest.device_name}}: ${{j.latest.co2_ppm}} ppm CO2, ${{Number(j.latest.temp_f).toFixed(1)}}°F (${{Number(j.latest.temp_c).toFixed(1)}}°C), ${{j.latest.humidity_pct}}% RH`;
        }} else if (res.status === 401) {{
          msg.style.color = 'var(--amber)';
          msg.textContent = 'Admin 6-digit code required to trigger active BLE scan remotely.';
        }} else {{
          msg.style.color = 'var(--amber)';
          msg.textContent = 'No new BLE advertisement caught in 3.2s window — verify Aranet4 is nearby with Smart Home Integration enabled.';
        }}
      }} catch (err) {{
        msg.style.color = 'var(--coral)';
        msg.textContent = 'BLE scan request failed.';
      }}
      loadDashboard();
    }});

    document.getElementById('btnAranetImport').addEventListener('click', () => {{
      document.getElementById('aranetCsvInput').click();
    }});

    document.getElementById('aranetCsvInput').addEventListener('change', async (e) => {{
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const msg = document.getElementById('aranetStatusMsg');
      msg.style.display = 'block';
      msg.style.color = 'var(--cyan)';
      msg.textContent = `Importing ${{file.name}}...`;
      try {{
        const csvText = await file.text();
        const res = await authedPost('/api/v1/aranet/import', {{ csv: csvText }});
        const j = await res.json();
        if (res.ok && j.ok) {{
          msg.style.color = 'var(--emerald)';
          msg.textContent = `✓ Imported ${{j.imported}} historical Aranet4 readings (${{j.total_stored}} total samples stored) — charts & nightly sleep logs updated!`;
        }} else if (res.status === 401) {{
          msg.style.color = 'var(--amber)';
          msg.textContent = 'Admin 6-digit code required to import CSV files remotely.';
        }} else {{
          msg.style.color = 'var(--coral)';
          msg.textContent = 'Could not parse CSV — export directly from the Aranet4 app history menu.';
        }}
      }} catch (err) {{
        msg.style.color = 'var(--coral)';
        msg.textContent = 'CSV upload failed.';
      }}
      e.target.value = '';
      loadDashboard();
    }});

    // Passive mobile PWA visibility check-in when opened on an Android device on local LAN
    if (!REMOTE_PORTAL && /Android/i.test(navigator.userAgent || '') && API_TOKEN) {{
      fetch(withTokenUrl('/api/v1/phone/ping?e=pwa_open'), {{ method: 'POST' }}).catch(() => {{}});
    }}

    let pollIntervalId = null;
    function startDashboardPolling() {{
      loadDashboard();
      if (!pollIntervalId) {{
        pollIntervalId = setInterval(() => {{ if (!document.hidden) loadDashboard(); }}, 30000);
      }}
    }}

    function unlockRemotePortal() {{
      const ov = document.getElementById('totpOverlay');
      const app = document.getElementById('appContainer');
      if (ov) ov.style.display = 'none';
      if (app) app.style.display = 'block';
      startDashboardPolling();
    }}

    function lockRemotePortal(msg) {{
      if (pollIntervalId) {{ clearInterval(pollIntervalId); pollIntervalId = null; }}
      API_TOKEN = '';
      safeRemoveStorage('somnus_web_session');
      const ov = document.getElementById('totpOverlay');
      const app = document.getElementById('appContainer');
      const st = document.getElementById('totpStatus');
      if (app) app.style.display = 'none';
      if (ov) ov.style.display = 'flex';
      if (st) {{ st.style.color = 'var(--muted)'; st.textContent = msg || 'Awaiting 6-digit Authenticator code...'; }}
      const boxes = document.querySelectorAll('.totp-box');
      boxes.forEach(b => {{ b.value = ''; }});
      if (boxes[0]) boxes[0].focus();
    }}

    async function initRemoteGate() {{
      const lockBtn = document.getElementById('btnLockPortal');
      if (lockBtn) lockBtn.addEventListener('click', () => lockRemotePortal('Locked. Enter 6-digit code to unlock.'));

      const boxes = Array.from(document.querySelectorAll('.totp-box'));
      const stEl = document.getElementById('totpStatus');

      async function submitTotpCode() {{
        const code = boxes.map(b => b.value.trim()).join('');
        if (code.length !== 6) return;
        stEl.style.color = 'var(--cyan)';
        stEl.textContent = 'Verifying cryptographic TOTP signature...';
        try {{
          const res = await fetch((API_BASE || '') + '/api/v1/web-auth', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify({{ code }})
          }});
          const j = await res.json().catch(() => ({{}}));
          if (res.ok && j.ok && j.session_token) {{
            API_TOKEN = j.session_token;
            safeSetStorage('somnus_web_session', j.session_token);
            stEl.style.color = 'var(--emerald)';
            stEl.textContent = 'Authorized (30-day session). Loading live telemetry...';
            setTimeout(unlockRemotePortal, 180);
          }} else {{
            stEl.style.color = 'var(--coral)';
            stEl.textContent = res.status === 429 ? 'Too many attempts — wait 60s.' : 'Invalid 6-digit code.';
            boxes.forEach(b => {{ b.value = ''; }});
            if (boxes[0]) boxes[0].focus();
          }}
        }} catch (err) {{
          stEl.style.color = 'var(--coral)';
          stEl.textContent = 'Home Somnus Fuse relay offline or unreachable.';
        }}
      }}

      boxes.forEach((inp, idx) => {{
        inp.addEventListener('input', () => {{
          inp.value = inp.value.replace(/[^0-9]/g, '').slice(0, 1);
          if (inp.value && idx < boxes.length - 1) boxes[idx + 1].focus();
          submitTotpCode();
        }});
        inp.addEventListener('keydown', (e) => {{
          if (e.key === 'Backspace' && !inp.value && idx > 0) boxes[idx - 1].focus();
        }});
        inp.addEventListener('paste', (e) => {{
          e.preventDefault();
          const pasted = (e.clipboardData.getData('text') || '').replace(/[^0-9]/g, '').slice(0, 6);
          if (pasted.length === 6) {{
            boxes.forEach((el, i) => {{ el.value = pasted[i] || ''; }});
            submitTotpCode();
          }}
        }});
      }});

      if (API_TOKEN) {{
        try {{
          const r = await fetch(withTokenUrl('/api/v1/auth-check'), {{ headers: apiHeaders(), cache: 'no-store' }});
          const j = await r.json();
          if (r.ok && j.authenticated) {{
            unlockRemotePortal();
            return;
          }}
        }} catch (err) {{
          if (stEl) {{
            stEl.style.color = 'var(--coral)';
            stEl.textContent = 'Home Somnus Fuse relay unreachable — check PC / tunnel.';
          }}
          return;
        }}
      }}
      lockRemotePortal('Awaiting 6-digit Authenticator code...');
    }}

    if (REMOTE_TOTP_GATE) {{
      initRemoteGate();
    }} else {{
      startDashboardPolling();
    }}
  </script>
</body>
</html>
"""


def render_setup_html(*, lan_base_url: str, setup_url_with_key: str, api_token: str, phone_paired: bool) -> str:
    """Render the unified 1-link Android app + auto-pairing onboarding page."""
    ep = build_android_endpoints(lan_base_url, api_token)
    apk_url = f"{lan_base_url.rstrip('/')}/apk"
    deep_link = f"somnusfuse://pair?server={quote(lan_base_url.rstrip('/'), safe='')}&token={quote(api_token, safe='')}"
    qr_svg = generate_qr_svg(apk_url)
    paired_badge = (
        '<span class="badge ok">✅ ANDROID PHONE CONNECTED & STREAMING</span>'
        if phone_paired
        else '<span class="badge warn">⏳ WAITING FOR FIRST ANDROID SIGNAL</span>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Somnus Fuse // 1-Tap Android App &amp; Sensor Bundle</title>
  <link rel="icon" type="image/svg+xml" href="/icon.svg">
  <style>
    :root {{
      --bg: #060b14; --card: #0e182a; --elev: #09111f; --border: #1e3558;
      --text: #e6eefc; --muted: #8ca4c8; --cyan: #38bdf8; --emerald: #34d399; --amber: #fbbf24;
      --mono: 'JetBrains Mono', ui-monospace, monospace;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ background: var(--bg); color: var(--text); font-family: system-ui, sans-serif; padding: 22px 16px 60px; line-height: 1.55; }}
    .wrap {{ max-width: 860px; margin: 0 auto; }}
    .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 13px; padding: 20px; margin-bottom: 16px; }}
    .card-hero {{ border-color: rgba(52, 211, 153, 0.55); box-shadow: 0 0 28px rgba(52, 211, 153, 0.08); }}
    h1 {{ font-size: 1.35rem; margin-bottom: 6px; }}
    h2 {{ font-size: 1.05rem; margin-bottom: 8px; color: var(--cyan); }}
    p {{ font-size: 0.88rem; color: var(--muted); margin-bottom: 10px; }}
    .badge {{ display: inline-block; padding: 5px 11px; border-radius: 999px; font-family: var(--mono); font-size: 0.74rem; font-weight: 700; }}
    .badge.ok {{ background: rgba(52,211,153,0.14); color: var(--emerald); border: 1px solid rgba(52,211,153,0.45); }}
    .badge.warn {{ background: rgba(251,191,36,0.14); color: var(--amber); border: 1px solid rgba(251,191,36,0.45); }}
    .qr-grid {{ display: grid; grid-template-columns: 200px 1fr; gap: 22px; align-items: center; }}
    @media (max-width: 640px) {{ .qr-grid {{ grid-template-columns: 1fr; }} }}
    .qr-box {{ background: #fff; padding: 12px; border-radius: 12px; width: 188px; height: 188px; display: flex; align-items: center; justify-content: center; margin: 0 auto; }}
    .qr-box svg {{ width: 100%; height: 100%; }}
    .url-row {{ display: flex; gap: 8px; align-items: center; margin: 7px 0 12px; flex-wrap: wrap; }}
    code.url {{
      flex: 1; min-width: 220px; background: var(--elev); border: 1px solid var(--border);
      padding: 8px 10px; border-radius: 7px; font-family: var(--mono); font-size: 0.74rem;
      color: #cfe4ff; overflow-x: auto; white-space: nowrap;
    }}
    button, a.btn {{
      background: rgba(56,189,248,0.15); color: var(--cyan); border: 1px solid rgba(56,189,248,0.5);
      padding: 10px 16px; border-radius: 9px; font-weight: 700; font-size: 0.84rem; cursor: pointer;
      text-decoration: none; display: inline-flex; align-items: center; gap: 7px;
    }}
    button:hover, a.btn:hover {{ background: var(--cyan); color: #050a12; }}
    .btn-hero {{
      background: linear-gradient(135deg, rgba(52,211,153,0.24), rgba(56,189,248,0.22));
      color: var(--emerald); border: 1px solid rgba(52,211,153,0.7);
      font-size: 0.96rem; padding: 13px 20px;
    }}
    .btn-hero:hover {{ background: var(--emerald); color: #050a12; }}
    details summary {{ cursor: pointer; color: var(--muted); font-size: 0.84rem; font-weight: 600; padding: 4px 0; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:16px;">
      <div>
        <h1>📱 Somnus Fuse — 1-Tap Android Sensor App</h1>
        <div id="pairBadgeWrap">{paired_badge}</div>
      </div>
      <a class="btn" href="{html.escape(ep['mobile_pwa_url'])}">&larr; Open Sleep Dashboard</a>
    </div>

    <div class="card card-hero">
      <div class="qr-grid">
        <div class="qr-box">{qr_svg}</div>
        <div>
          <h2 style="color:var(--emerald);">All-in-One Night-Only Android App (Zero Daytime Mic • Evening Reminder or Auto-Open)</h2>
          <p>Tap once below (or scan the QR code) to install the lightweight <strong>Somnus Fuse v{__version__} Android App</strong> (~65 KB). Stays <strong>100% closed &amp; off all day long</strong> (zero daytime microphone indicator or notification), wakes you at your scheduled evening bedtime (default <code>22:15</code>) via a <strong>1-tap Bedtime Reminder</strong> or optional <strong>Scheduled Auto-Open</strong>, tracks overnight sleep &amp; coughs, and <strong>auto-closes itself every morning</strong> when you unlock your phone:</p>
          <div style="display:flex;flex-wrap:wrap;gap:10px;margin:14px 0 10px;">
            <a class="btn btn-hero" href="/apk">&#11015; Download &amp; Install Android App (.apk)</a>
            <a class="btn" href="{html.escape(deep_link)}">&#9889; Already Installed? 1-Tap Instant Link</a>
          </div>
          <div class="url-row">
            <code class="url" id="uApk">{html.escape(apk_url)}</code>
            <button type="button" onclick="copyEl('uApk', this)">Copy Single APK Link</button>
          </div>
          <div id="verifyMsg" style="font-family:var(--mono);font-size:0.78rem;margin-top:6px;color:var(--emerald);"></div>
        </div>
      </div>
    </div>

    <div class="card">
      <details>
        <summary>&#9662; Optional Alternatives: External Tasker / MacroDroid / Sleep as Android Webhooks</summary>
        <div style="margin-top:14px;">
          <p>Prefer using an existing automation app instead of the native Somnus Fuse APK?</p>
          <div style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
            <a class="btn" href="/setup/somnus-fuse.prf.xml?token={html.escape(api_token)}" download="somnus-fuse.prf.xml">&#11015; Tasker All-in-One Profile (.prf.xml)</a>
            <a class="btn" href="/setup/somnus-termux.sh?token={html.escape(api_token)}" download="somnus-termux.sh">&#11015; Termux Script (.sh)</a>
            <a class="btn" href="{html.escape(ep['mobile_pwa_url'])}">&#128242; Browser-Only PWA</a>
          </div>
          <div style="font-size:0.78rem;font-weight:700;">Sleep as Android Webhook URL (Settings &rarr; Services &rarr; Webhooks):</div>
          <div class="url-row">
            <code class="url" id="uSaa">{html.escape(ep['sleep_as_android_url'])}</code>
            <button type="button" onclick="copyEl('uSaa', this)">Copy</button>
          </div>
          <div style="font-size:0.78rem;font-weight:700;">MacroDroid GET URLs (Unlock / Screen Off / Power):</div>
          <div class="url-row">
            <code class="url" id="uUnlock">{html.escape(ep['unlock_ping_url'])}</code>
            <button type="button" onclick="copyEl('uUnlock', this)">Copy Unlock</button>
          </div>
          <div class="url-row">
            <code class="url" id="uOff">{html.escape(ep['screen_off_ping_url'])}</code>
            <button type="button" onclick="copyEl('uOff', this)">Copy Off</button>
          </div>
        </div>
      </details>
    </div>
  </div>

  <script>
    localStorage.setItem('somnus_api_token', {json.dumps(api_token)});
    function copyEl(id, btn) {{
      const txt = document.getElementById(id).textContent;
      navigator.clipboard.writeText(txt).then(() => {{
        const old = btn.textContent;
        btn.textContent = '✓ Copied!';
        setTimeout(() => btn.textContent = old, 1600);
      }});
    }}
    async function sendTestPing() {{
      const msg = document.getElementById('verifyMsg');
      try {{
        const r = await fetch({json.dumps(ep['test_ping_url'])}, {{ method: 'POST' }});
        const j = await r.json();
        if (r.ok && j.ok) {{
          msg.textContent = '✅ Phone Wi-Fi link verified (' + new Date().toLocaleTimeString() + ') — install the APK above for background lock/power tracking.';
          document.getElementById('pairBadgeWrap').innerHTML = '<span class="badge ok">✅ ANDROID PHONE CONNECTED & STREAMING</span>';
        }}
      }} catch (err) {{}}
    }}
    if (/Android/i.test(navigator.userAgent || '')) {{
      sendTestPing();
    }}
  </script>
</body>
</html>
"""
