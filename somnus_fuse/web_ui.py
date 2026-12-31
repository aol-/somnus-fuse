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
      padding: 20px 16px 56px;
    }}
    .container {{ max-width: 1220px; margin: 0 auto; }}
    header.topbar {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 14px; padding: 14px 18px; background: rgba(14, 24, 42, 0.88);
      border: 1px solid var(--border); border-radius: 12px; margin-bottom: 16px;
      backdrop-filter: blur(10px);
    }}
    .brand {{ display: flex; align-items: center; gap: 12px; }}
    .brand img {{ width: 38px; height: 38px; border-radius: 9px; }}
    .brand h1 {{ font-size: 1.15rem; font-weight: 700; letter-spacing: -0.01em; }}
    .brand .sub {{ font-size: 0.76rem; color: var(--muted); font-family: var(--mono); }}
    .toolbar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
    .pill {{
      display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px;
      border-radius: 999px; font-size: 0.73rem; font-family: var(--mono); font-weight: 600;
      border: 1px solid var(--border); background: var(--bg-elev); color: var(--muted);
    }}
    .pill.ok {{ border-color: rgba(52, 211, 153, 0.45); color: var(--emerald); background: rgba(52, 211, 153, 0.09); }}
    .pill.warn {{ border-color: rgba(251, 191, 36, 0.45); color: var(--amber); background: rgba(251, 191, 36, 0.09); }}
    .dot {{ width: 7px; height: 7px; border-radius: 50%; background: currentColor; display: inline-block; }}
    button, select, a.btn {{
      background: var(--card-hi); color: var(--text); border: 1px solid var(--border-hi);
      padding: 7px 12px; border-radius: 8px; font-size: 0.78rem; font-weight: 600;
      cursor: pointer; text-decoration: none; font-family: inherit; transition: all 0.16s;
      display: inline-flex; align-items: center; gap: 6px;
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

    .studio-tabs {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .studio-tab {{
      padding: 6px 11px; border-radius: 8px; font-size: 0.76rem; font-weight: 700;
      border: 1px solid var(--border-hi); background: var(--bg-elev); color: var(--muted);
      cursor: pointer; font-family: var(--mono); transition: all 0.15s;
    }}
    .studio-tab:hover {{ border-color: var(--cyan); color: var(--text); }}
    .studio-tab.active {{
      background: linear-gradient(135deg, rgba(56, 189, 248, 0.22), rgba(52, 211, 153, 0.18));
      border-color: var(--cyan); color: #fff; box-shadow: 0 0 16px rgba(56, 189, 248, 0.14);
    }}
    .mp-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(520px, 1fr)); gap: 16px; margin-bottom: 18px; }}
    .mp-grid.single-mode {{ grid-template-columns: 1fr; }}
    @media (max-width: 640px) {{ .mp-grid {{ grid-template-columns: 1fr; }} }}
    .mp-card {{
      background: linear-gradient(180deg, rgba(19, 32, 56, 0.72), rgba(11, 19, 34, 0.95));
      border: 1px solid var(--border-hi); border-radius: 14px; padding: 16px 18px;
      display: flex; flex-direction: column; gap: 12px; position: relative; overflow: hidden;
    }}
    .mp-card.pinned {{ border-color: rgba(52, 211, 153, 0.7); box-shadow: 0 0 26px rgba(52, 211, 153, 0.09); }}
    .mp-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; flex-wrap: wrap; }}
    .mp-ver {{ font-family: var(--mono); font-size: 0.7rem; color: var(--cyan); letter-spacing: 0.06em; text-transform: uppercase; }}
    .mp-name {{ font-size: 1.02rem; font-weight: 800; color: #fff; margin-top: 1px; }}
    .mp-parts {{ display: flex; flex-wrap: wrap; gap: 5px; margin-top: 4px; }}
    .part-pill {{
      font-family: var(--mono); font-size: 0.67rem; padding: 2px 7px; border-radius: 5px;
      background: rgba(14, 24, 42, 0.9); border: 1px solid rgba(45, 76, 124, 0.65); color: var(--muted);
    }}
    .part-pill b {{ color: var(--cyan); }}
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

    <section class="panel" style="margin-bottom:16px;padding:14px 16px;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:10px;">
        <div>
          <div style="font-size:0.95rem;font-weight:800;color:#fff;">✨ Unified Masterpiece Graph Studio <span style="font-family:var(--mono);font-size:0.73rem;color:var(--cyan);font-weight:600;">(6 All-In-One Designs &bull; Pick Parts or Set Favorite)</span></div>
          <div style="font-size:0.75rem;color:var(--muted);">Each version fuses every available signal (Sleep Architecture, Cough/Motion, and Aranet4 CO₂ + Temp + Humidity) into one simplified display.</div>
        </div>
        <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
          <select id="studioNightSelect" aria-label="Studio night selector"></select>
          <button type="button" id="btnStudioUnit">°F / °C</button>
          <button type="button" id="btnStudioAnnotate">✎ Note / Override</button>
        </div>
      </div>
      <div class="studio-tabs" id="studioTabs">
        <button type="button" class="studio-tab active" data-mp="all">✦ All 6 Gallery</button>
        <button type="button" class="studio-tab" data-mp="v1">V1 · Comfort Horizon</button>
        <button type="button" class="studio-tab" data-mp="v2">V2 · Clinical PSG</button>
        <button type="button" class="studio-tab" data-mp="v3">V3 · 24h Chrono-Dial</button>
        <button type="button" class="studio-tab" data-mp="v4">V4 · Night Tapestry</button>
        <button type="button" class="studio-tab" data-mp="v5">V5 · Zen Breath Wave</button>
        <button type="button" class="studio-tab" data-mp="v6">V6 · Diagnostic Cockpit</button>
      </div>
    </section>

    <section class="mp-grid" id="masterpieceGrid"></section>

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
    let useCelsius = safeGetStorage('somnus_use_celsius') === '1';
    let studioMode = safeGetStorage('somnus_studio_mode') || 'all';

    async function fetchStatusFast() {{
      try {{
        const stRes = await fetch(withTokenUrl('/api/v1/status'), {{ headers: apiHeaders() }});
        if (stRes.ok) {{
          const st = await stRes.json();
          currentStatus = st;
          renderStatus(st);
          renderRecentEvents(st);
        }}
      }} catch (e) {{}}
    }}

    async function loadDashboard() {{
      fetchStatusFast();
      const days = document.getElementById('daysSelect').value || 14;
      const envHours = document.getElementById('envHoursSelect').value || 72;
      const [repRes, envRes] = await Promise.all([
        fetch(withTokenUrl(`/api/v1/report?days=${{days}}`), {{ headers: apiHeaders() }}),
        fetch(withTokenUrl(`/api/v1/aranet/history?hours=${{envHours}}`), {{ headers: apiHeaders() }})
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
      const validNights = (rep.nights || []).filter(n => n.sleep_start_mod != null);
      if (!selectedNightDate || !validNights.some(n => n.night_date === selectedNightDate)) {{
        selectedNightDate = validNights.length ? validNights[validNights.length - 1].night_date : null;
      }}
      renderKpis(rep);
      renderMasterpieceStudio(rep, envHist, currentStatus || {{}});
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
          return {{ co2: b.co2_ppm, tf: Number(b.temp_f), tc: Number(b.temp_c), rh: b.humidity_pct, hhmm: b.hhmm }};
        }}
        if (rawSeries.length) {{
          const sIdx = Math.min(rawSeries.length - 1, Math.floor((idx / Math.max(1, bins.length - 1)) * rawSeries.length));
          const p = rawSeries[sIdx];
          return {{ co2: p.co2_ppm, tf: Number(p.temp_f), tc: Number(p.temp_c), rh: p.humidity_pct, hhmm: p.hhmm || b.hhmm }};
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
      if (st === 'deep_stillness') return {{ yNorm: 0.88, col: '#34d399', lbl: 'Deep' }};
      if (st === 'light_sleep') return {{ yNorm: 0.64, col: '#60a5fa', lbl: 'Light' }};
      if (st === 'restless') return {{ yNorm: 0.38, col: '#fbbf24', lbl: 'Restless' }};
      if (st === 'awake_cough') return {{ yNorm: 0.16, col: '#fb7185', lbl: 'Cough' }};
      if (st === 'awake_device') return {{ yNorm: 0.10, col: '#c084fc', lbl: 'Awake' }};
      return hasOverride
        ? {{ yNorm: 0.44, col: '#fb7185', lbl: 'Flu/Disrupted' }}
        : {{ yNorm: 0.62, col: '#38bdf8', lbl: 'Quiet Sleep' }};
    }}

    function renderMpV1(vm) {{
      // V1: Unified Comfort Horizon — Capsule swimlanes + single normalized comfort-zone ribbon
      const W = 760, H = vm.hasAir ? 236 : 148, padL = 58, padR = 18;
      const plotW = W - padL - padR;
      const bins = vm.bins.length ? vm.bins : [{{ hhmm: '23:00', stage: 'unverified_quiet', coughs: 0 }}];
      const step = plotW / bins.length;

      let pills = `<div style="display:flex;flex-wrap:wrap;gap:8px;font-family:var(--mono);font-size:0.75rem;">` +
        `<span class="pill ok">🌙 ${{fmtDur(vm.night.net_sleep_minutes)}} (${{Math.round(vm.night.sleep_efficiency_pct || 100)}}% eff)</span>` +
        `<span class="pill">${{vm.night.sleep_start_hhmm || '--:--'}} &rarr; ${{vm.night.wake_hhmm || '--:--'}}</span>`;
      if (vm.hasCough) pills += `<span class="pill warn">🫁 ${{vm.g.cough_total || 0}} coughs (${{vm.g.coughs_per_hour || 0}}/h)</span>`;
      else if (vm.hasOverride) pills += `<span class="pill warn">🦠 Illness Override (WASO ${{fmtDur(vm.night.waso_minutes)}})</span>`;
      if (vm.hasAir) {{
        const airOk = vm.curCo2 < 1000 && vm.curRh >= 40;
        pills += `<span class="pill ${{airOk ? 'ok' : 'warn'}}">🌿 ${{vm.curCo2}} ppm &bull; ${{vm.tempTxt}} &bull; ${{vm.curRh}}% RH</span>`;
      }}
      if (vm.sleepScore != null) pills += `<span class="pill ok">★ Score ${{vm.sleepScore}}${{vm.airScore ? ' / Air ' + vm.airScore : ''}}</span>`;
      pills += `</div>`;

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;background:#07101f;border-radius:10px;border:1px solid rgba(45,76,124,0.45);">`;
      const laneLabels = [['Wake', 24, '#c084fc'], ['Restless', 46, '#fbbf24'], ['Light', 68, '#60a5fa'], ['Deep', 90, '#34d399']];
      laneLabels.forEach(([t, y, c]) => {{
        svg += `<line x1="${{padL}}" y1="${{y}}" x2="${{W - padR}}" y2="${{y}}" stroke="#13233d" stroke-width="1"/>`;
        svg += `<text x="${{padL - 8}}" y="${{y + 3.5}}" fill="${{c}}" font-size="9.5" font-family="monospace" text-anchor="end">${{t}}</text>`;
      }});

      bins.forEach((b, i) => {{
        const sm = stageMeta(b.stage, vm.hasOverride);
        const y = 12 + sm.yNorm * 82;
        const x = padL + i * step;
        svg += `<rect x="${{x.toFixed(1)}}" y="${{(y - 4.5).toFixed(1)}}" width="${{Math.max(2.2, step + 0.4).toFixed(1)}}" height="9" rx="4" fill="${{sm.col}}" opacity="0.9"/>`;
        if ((b.coughs || 0) > 0) {{
          const ph = Math.min(28, 8 + b.coughs * 5);
          svg += `<line x1="${{(x + step / 2).toFixed(1)}}" y1="${{y - 5}}" x2="${{(x + step / 2).toFixed(1)}}" y2="${{y - 5 - ph}}" stroke="#fb7185" stroke-width="1.6"/>`;
          svg += `<circle cx="${{(x + step / 2).toFixed(1)}}" cy="${{(y - 5 - ph).toFixed(1)}}" r="2.8" fill="#fb7185"/>`;
        }}
        if (i % Math.max(1, Math.floor(bins.length / 7)) === 0) {{
          svg += `<text x="${{x.toFixed(1)}}" y="${{H - 7}}" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="middle">${{b.hhmm}}</text>`;
        }}
      }});

      if (vm.hasAir) {{
        // Single Normalized Comfort Zone Band: y in [122..208], sweet spot = [148..182]
        const cTop = 146, cBot = 182;
        svg += `<rect x="${{padL}}" y="${{cTop}}" width="${{plotW}}" height="${{cBot - cTop}}" rx="4" fill="#34d399" opacity="0.13"/>`;
        svg += `<line x1="${{padL}}" y1="${{cTop}}" x2="${{W - padR}}" y2="${{cTop}}" stroke="#34d399" stroke-dasharray="3 3" stroke-width="1" opacity="0.6"/>`;
        svg += `<line x1="${{padL}}" y1="${{cBot}}" x2="${{W - padR}}" y2="${{cBot}}" stroke="#34d399" stroke-dasharray="3 3" stroke-width="1" opacity="0.6"/>`;
        svg += `<text x="${{padL - 8}}" y="167" fill="#34d399" font-size="9" font-family="monospace" text-anchor="end">IDEAL</text>`;
        svg += `<text x="${{padL - 8}}" y="133" fill="#fbbf24" font-size="8.5" font-family="monospace" text-anchor="end">HIGH</text>`;
        svg += `<text x="${{padL - 8}}" y="202" fill="#fb7185" font-size="8.5" font-family="monospace" text-anchor="end">DRY/LOW</text>`;

        const mapBand = (val, optLo, optHi, spanOut) => {{
          if (val >= optLo && val <= optHi) {{
            const t = (val - optLo) / Math.max(1e-3, optHi - optLo);
            return cBot - t * (cBot - cTop);
          }}
          if (val > optHi) return Math.max(120, cTop - ((val - optHi) / spanOut) * 26);
          return Math.min(210, cBot + ((optLo - val) / spanOut) * 26);
        }};

        let pCo2 = [], pTmp = [], pRh = [];
        vm.alignedEnv.forEach((e, i) => {{
          if (!e) return;
          const xm = (padL + (i + 0.5) * step).toFixed(1);
          pCo2.push(`${{xm}},${{mapBand(e.co2, 420, 850, 550).toFixed(1)}}`);
          pTmp.push(`${{xm}},${{mapBand(e.tf, 63.0, 68.5, 7.0).toFixed(1)}}`);
          pRh.push(`${{xm}},${{mapBand(e.rh, 40, 55, 20).toFixed(1)}}`);
        }});
        if (pCo2.length > 1) svg += `<polyline fill="none" stroke="#34d399" stroke-width="2" points="${{pCo2.join(' ')}}"/>`;
        if (pTmp.length > 1) svg += `<polyline fill="none" stroke="#fbbf24" stroke-width="1.9" points="${{pTmp.join(' ')}}"/>`;
        if (pRh.length > 1) svg += `<polyline fill="none" stroke="#38bdf8" stroke-width="2" stroke-dasharray="5 3" points="${{pRh.join(' ')}}"/>`;
        svg += `<text x="${{W - padR - 4}}" y="131" fill="#88a0c4" font-size="9" font-family="monospace" text-anchor="end">● CO₂ (green)  ● Temp (amber)  -- RH% (cyan) vs Ideal Band</text>`;
      }}
      svg += `</svg>`;
      return pills + svg;
    }}

    function renderMpV2(vm) {{
      // V2: Clinical Bathymetric Polysomnogram — Ocean-depth gradient silhouette + direct CO2/RH overlay + right stage bars
      const W = 760, H = 232, padL = 52, padR = 122, topY = 26, botY = 196;
      const plotW = W - padL - padR, plotH = botY - topY;
      const bins = vm.bins.length ? vm.bins : [{{ hhmm: '23:00', stage: 'unverified_quiet', coughs: 0 }}];
      const step = plotW / bins.length;

      const ledger = `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:6px;padding:7px 10px;background:#070d18;border:1px solid var(--border);border-radius:8px;font-family:var(--mono);font-size:0.72rem;">` +
        `<div><span style="color:var(--muted)">WINDOW</span><br><strong style="color:#fff">${{vm.night.sleep_start_hhmm}}&rarr;${{vm.night.wake_hhmm}}</strong></div>` +
        `<div><span style="color:var(--muted)">NET / EFF</span><br><strong style="color:var(--emerald)">${{fmtDur(vm.night.net_sleep_minutes)}} (${{Math.round(vm.night.sleep_efficiency_pct || 100)}}%)</strong></div>` +
        (vm.hasAir ? `<div><span style="color:var(--muted)">CO₂ MEAN/PK</span><br><strong style="color:var(--cyan)">${{vm.curCo2}} / ${{vm.peakCo2}} ppm</strong></div>` +
          `<div><span style="color:var(--muted)">CLIMATE</span><br><strong style="color:var(--amber)">${{vm.tempTxt}} &bull; ${{vm.curRh}}%</strong></div>` : '') +
        `</div>`;

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;background:#060c17;border-radius:10px;border:1px solid rgba(45,76,124,0.45);">` +
        `<defs><linearGradient id="psgDepth" x1="0" y1="0" x2="0" y2="1">` +
        `<stop offset="0%" stop-color="#fb7185" stop-opacity="0.42"/>` +
        `<stop offset="45%" stop-color="#60a5fa" stop-opacity="0.32"/>` +
        `<stop offset="100%" stop-color="#34d399" stop-opacity="0.58"/>` +
        `</linearGradient></defs>`;

      for (let k = 0; k <= 4; k++) {{
        const gy = topY + (plotH * k) / 4;
        svg += `<line x1="${{padL}}" y1="${{gy.toFixed(1)}}" x2="${{padL + plotW}}" y2="${{gy.toFixed(1)}}" stroke="#13223a" stroke-width="1"/>`;
      }}
      [['WAKE', topY + 8, '#c084fc'], ['REM/REST', topY + plotH * 0.36, '#fbbf24'], ['LIGHT', topY + plotH * 0.66, '#60a5fa'], ['DEEP', botY - 4, '#34d399']].forEach(([l, y, c]) => {{
        svg += `<text x="${{padL - 7}}" y="${{y.toFixed(1)}}" fill="${{c}}" font-size="9" font-family="monospace" text-anchor="end">${{l}}</text>`;
      }});

      let areaPts = [`${{padL}},${{topY}}`];
      let linePts = [];
      const counts = {{ Deep: 0, Light: 0, Restless: 0, Disrupted: 0 }};
      bins.forEach((b, i) => {{
        const sm = stageMeta(b.stage, vm.hasOverride);
        if (sm.lbl === 'Deep') counts.Deep++;
        else if (sm.lbl === 'Restless') counts.Restless++;
        else if (sm.lbl === 'Cough' || sm.lbl === 'Awake' || sm.lbl === 'Flu/Disrupted') counts.Disrupted++;
        else counts.Light++;
        const x0 = padL + i * step, x1 = x0 + step;
        const y = topY + sm.yNorm * plotH;
        areaPts.push(`${{x0.toFixed(1)}},${{y.toFixed(1)}}`, `${{x1.toFixed(1)}},${{y.toFixed(1)}}`);
        linePts.push(`${{x0.toFixed(1)}},${{y.toFixed(1)}}`, `${{x1.toFixed(1)}},${{y.toFixed(1)}}`);
        if ((b.coughs || 0) > 0) {{
          svg += `<line x1="${{(x0 + step / 2).toFixed(1)}}" y1="${{topY - 12}}" x2="${{(x0 + step / 2).toFixed(1)}}" y2="${{topY - 3}}" stroke="#fb7185" stroke-width="2"/>`;
        }}
        if (i % Math.max(1, Math.floor(bins.length / 6)) === 0) {{
          svg += `<text x="${{x0.toFixed(1)}}" y="${{H - 10}}" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="middle">${{b.hhmm}}</text>`;
        }}
      }});
      areaPts.push(`${{(padL + plotW).toFixed(1)}},${{topY}}`);
      svg += `<polygon points="${{areaPts.join(' ')}}" fill="url(#psgDepth)"/>`;
      svg += `<polyline fill="none" stroke="#60a5fa" stroke-width="1.8" points="${{linePts.join(' ')}}"/>`;

      if (vm.hasAir) {{
        const co2Vals = vm.alignedEnv.filter(Boolean).map(x => x.co2);
        const loC = Math.min(450, ...co2Vals), hiC = Math.max(1150, ...co2Vals);
        let cPts = [], rPts = [];
        vm.alignedEnv.forEach((e, i) => {{
          if (!e) return;
          const xm = (padL + (i + 0.5) * step).toFixed(1);
          const cy = botY - ((e.co2 - loC) / Math.max(100, hiC - loC)) * plotH;
          const ry = botY - (Math.min(80, Math.max(20, e.rh)) - 20) / 60 * plotH;
          cPts.push(`${{xm}},${{cy.toFixed(1)}}`);
          rPts.push(`${{xm}},${{ry.toFixed(1)}}`);
        }});
        if (cPts.length > 1) svg += `<polyline fill="none" stroke="#34d399" stroke-width="2.1" points="${{cPts.join(' ')}}"/>`;
        if (rPts.length > 1) svg += `<polyline fill="none" stroke="#38bdf8" stroke-width="1.6" stroke-dasharray="4 3" points="${{rPts.join(' ')}}"/>`;
      }}

      // Right-margin architecture distribution sparkbars [V2-C]
      const rx = padL + plotW + 14;
      const totB = Math.max(1, bins.length);
      [['Deep', counts.Deep, '#34d399'], ['Light', counts.Light, '#60a5fa'], ['Rest', counts.Restless, '#fbbf24'], ['Wake', counts.Disrupted, '#fb7185']].forEach(([lbl, cnt, col], idx) => {{
        const by = topY + 14 + idx * 42;
        const pct = Math.round((cnt / totB) * 100);
        svg += `<text x="${{rx}}" y="${{by}}" fill="${{col}}" font-size="9.5" font-family="monospace">${{lbl}} ${{pct}}%</text>`;
        svg += `<rect x="${{rx}}" y="${{by + 5}}" width="92" height="8" rx="4" fill="#111d33"/>`;
        svg += `<rect x="${{rx}}" y="${{by + 5}}" width="${{Math.max(2, (pct / 100) * 92).toFixed(1)}}" height="8" rx="4" fill="${{col}}"/>`;
      }});
      svg += `</svg>`;
      return ledger + svg;
    }}

    function renderMpV3(vm) {{
      // V3: 24-Hour Circadian Chrono-Dial — Polar radial clock + inner Aranet4 microclimate halo + center score core
      const W = 760, H = 264, cx = 205, cy = 132, rOut = 104, rIn = 84, rAirOut = 76, rAirIn = 63;
      const ribbon = vm.night.ribbon_48 || new Array(48).fill('quiet');
      const bHour = (vm.rep.config && vm.rep.config.day_boundary_hour) || 16;

      const ribCol = c => ({{
        deep_stillness: '#34d399', light_sleep: '#60a5fa', restless: '#fbbf24',
        awake_cough: '#fb7185', symptom_disrupted: '#fb7185', unverified_quiet: '#38bdf8',
        pc_input: '#334155', pc_media: '#a855f7', phone_active: '#c084fc', both_active: '#818cf8',
        quiet: '#1e293b', future: '#0f172a'
      }}[c] || '#1e293b');

      const polar = (r, deg) => {{
        const rad = (deg - 90) * Math.PI / 180;
        return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
      }};
      const arcSeg = (r1, r2, a0, a1) => {{
        const [x1, y1] = polar(r2, a0), [x2, y2] = polar(r2, a1);
        const [x3, y3] = polar(r1, a1), [x4, y4] = polar(r1, a0);
        return `M ${{x1.toFixed(1)}} ${{y1.toFixed(1)}} A ${{r2}} ${{r2}} 0 0 1 ${{x2.toFixed(1)}} ${{y2.toFixed(1)}} L ${{x3.toFixed(1)}} ${{y3.toFixed(1)}} A ${{r1}} ${{r1}} 0 0 0 ${{x4.toFixed(1)}} ${{y4.toFixed(1)}} Z`;
      }};

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;background:#07101f;border-radius:10px;border:1px solid rgba(45,76,124,0.45);">`;
      for (let i = 0; i < 48; i++) {{
        const hourOfDay = (bHour + i * 0.5) % 24;
        const a0 = (hourOfDay / 24) * 360;
        const a1 = a0 + 6.7;
        svg += `<path d="${{arcSeg(rIn, rOut, a0, a1)}}" fill="${{ribCol(ribbon[i])}}" opacity="0.92"/>`;
        if (vm.hasAir) {{
          const sIdx = vm.rawSeries.length ? Math.min(vm.rawSeries.length - 1, Math.floor((i / 48) * vm.rawSeries.length)) : -1;
          const co2 = sIdx >= 0 ? vm.rawSeries[sIdx].co2_ppm : vm.curCo2;
          const rh = sIdx >= 0 ? vm.rawSeries[sIdx].humidity_pct : vm.curRh;
          const acol = (co2 < 900 && rh >= 40) ? '#34d399' : (co2 >= 1100 ? '#fbbf24' : '#38bdf8');
          svg += `<path d="${{arcSeg(rAirIn, rAirOut, a0, a1)}}" fill="${{acol}}" opacity="0.65"/>`;
        }}
      }}

      [['00:00', 0], ['06:00', 90], ['12:00', 180], ['18:00', 270]].forEach(([lbl, deg]) => {{
        const [tx, ty] = polar(rOut + 14, deg);
        svg += `<text x="${{tx.toFixed(1)}}" y="${{(ty + 3.5).toFixed(1)}}" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="middle">${{lbl}}</text>`;
      }});

      svg += `<text x="${{cx}}" y="${{cy - 14}}" fill="#88a0c4" font-size="9" font-family="monospace" text-anchor="middle">NET SLEEP</text>`;
      svg += `<text x="${{cx}}" y="${{cy + 7}}" fill="#ffffff" font-size="18" font-weight="800" font-family="monospace" text-anchor="middle">${{fmtDur(vm.night.net_sleep_minutes)}}</text>`;
      svg += `<text x="${{cx}}" y="${{cy + 24}}" fill="#34d399" font-size="10" font-family="monospace" text-anchor="middle">Score ${{vm.sleepScore || '--'}} ${{vm.airScore ? '• Air ' + vm.airScore : ''}}</text>`;

      // Right side unified radial-companion readout cards
      const rx = 380;
      const cards = [
        ['SLEEP WINDOW', `${{vm.night.sleep_start_hhmm}} → ${{vm.night.wake_hhmm}}`, `Efficiency ${{Math.round(vm.night.sleep_efficiency_pct || 100)}}% • WASO ${{vm.night.waso_minutes || 0}}m`, '#60a5fa'],
        vm.hasAir
          ? ['ARANET4 AIR QUALITY', `${{vm.curCo2}} ppm CO₂`, `Peak ${{vm.peakCo2}} ppm • ${{vm.curHpa ? vm.curHpa.toFixed(1) + ' hPa' : 'BLE Active'}}`, vm.curCo2 < 1000 ? '#34d399' : '#fbbf24']
          : ['SENSOR TIER', vm.night.sensor_tier || 'Passive Fusion', 'PC + Android circadian link', '#38bdf8'],
        vm.hasAir
          ? ['THERMAL & AIRWAY RH', `${{vm.tempTxt}} • ${{vm.curRh}}% RH`, vm.curRh < 40 ? 'Dry (<40% irritates flu airways)' : 'Within 40–55% mucosal comfort zone', vm.curRh < 40 ? '#fb7185' : '#34d399']
          : ['CIRCADIAN CONSISTENCY', `${{(vm.rep.summary && vm.rep.summary.consistency_index) || '--'}} / 100`, `7d Debt ${{(vm.rep.summary && vm.rep.summary.sleep_debt_7d_hours) || 0}}h`, '#34d399']
      ];
      cards.forEach(([k, v, sub, col], idx) => {{
        const cyBox = 22 + idx * 76;
        svg += `<rect x="${{rx}}" y="${{cyBox}}" width="356" height="64" rx="9" fill="#0c172a" stroke="#1d3152"/>`;
        svg += `<rect x="${{rx}}" y="${{cyBox}}" width="4" height="64" rx="2" fill="${{col}}"/>`;
        svg += `<text x="${{rx + 14}}" y="${{cyBox + 18}}" fill="#88a0c4" font-size="9.5" font-family="monospace">${{k}}</text>`;
        svg += `<text x="${{rx + 14}}" y="${{cyBox + 38}}" fill="#ffffff" font-size="14" font-weight="700" font-family="monospace">${{v}}</text>`;
        svg += `<text x="${{rx + 14}}" y="${{cyBox + 54}}" fill="${{col}}" font-size="9.5" font-family="monospace">${{sub}}</text>`;
      }});
      svg += `</svg>`;
      return svg;
    }}

    function renderMpV4(vm) {{
      // V4: Multi-Night Tufte Horizon Tapestry — 8 recent nights + inline 3-gem air triad + bottom air horizon strip
      const recent = [...vm.valid].slice(-8).reverse();
      const W = 760, rowH = 22, topPad = 24;
      const airH = vm.hasAir ? 48 : 0;
      const H = topPad + Math.max(1, recent.length) * rowH + 22 + airH;
      const xStart = 90, barW = 470, xStats = xStart + barW + 14;
      const bHour = (vm.rep.config && vm.rep.config.day_boundary_hour) || 16;

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;background:#07101f;border-radius:10px;border:1px solid rgba(45,76,124,0.45);">`;
      ['16:00', '20:00', '00:00', '04:00', '08:00', '12:00', '16:00'].forEach((t, idx) => {{
        const tx = xStart + (idx / 6) * barW;
        svg += `<text x="${{tx.toFixed(1)}}" y="15" fill="#88a0c4" font-size="9" font-family="monospace" text-anchor="middle">${{t}}</text>`;
      }});
      svg += `<text x="${{xStats}}" y="15" fill="#88a0c4" font-size="9" font-family="monospace">SLEEP  SCORE  AIR</text>`;

      recent.forEach((n, rIdx) => {{
        const y = topPad + rIdx * rowH;
        const isSel = n.night_date === vm.night.night_date;
        if (isSel) svg += `<rect x="6" y="${{y - 2}}" width="${{W - 12}}" height="${{rowH - 2}}" rx="5" fill="#38bdf8" opacity="0.11"/>`;
        svg += `<text x="12" y="${{y + 12}}" fill="${{isSel ? '#ffffff' : '#cbd5e1'}}" font-size="10" font-family="monospace" font-weight="${{isSel ? '700' : '400'}}">${{n.night_date.slice(5)}} ${{n.weekday}}</text>`;
        svg += `<rect x="${{xStart}}" y="${{y + 2}}" width="${{barW}}" height="13" rx="4" fill="#0b1528"/>`;

        const cellW = barW / 48;
        (n.ribbon_48 || []).forEach((c, ci) => {{
          if (c === 'quiet' || c === 'future') return;
          const col = ({{
            deep_stillness: '#34d399', light_sleep: '#60a5fa', restless: '#fbbf24',
            awake_cough: '#fb7185', symptom_disrupted: '#fb7185', unverified_quiet: '#38bdf8',
            pc_input: '#334155', pc_media: '#a855f7', phone_active: '#c084fc', both_active: '#818cf8'
          }})[c] || '#334155';
          svg += `<rect x="${{(xStart + ci * cellW).toFixed(1)}}" y="${{y + 2}}" width="${{(cellW + 0.3).toFixed(1)}}" height="13" fill="${{col}}" opacity="${{c === 'unverified_quiet' ? 0.45 : 0.9}}"/>`;
        }});

        const sc = n.score ? n.score.total : '--';
        const scCol = sc >= 78 ? '#34d399' : (sc >= 60 ? '#fbbf24' : '#fb7185');
        svg += `<text x="${{xStats}}" y="${{y + 12}}" fill="#e6eefc" font-size="10" font-family="monospace">${{fmtDur(n.net_sleep_minutes)}}</text>`;
        svg += `<text x="${{xStats + 66}}" y="${{y + 12}}" fill="${{scCol}}" font-size="10" font-weight="700" font-family="monospace">${{sc}}</text>`;

        const ne = n.environment || {{}};
        const g1 = ne.has_env ? (ne.co2_peak_ppm < 1000 ? '#34d399' : '#fbbf24') : '#1e293b';
        const g2 = ne.has_env ? (ne.temp_mean_f <= 69.0 ? '#34d399' : '#fbbf24') : '#1e293b';
        const g3 = ne.has_env ? (ne.humidity_mean_pct >= 40 ? '#34d399' : '#fb7185') : '#1e293b';
        svg += `<circle cx="${{xStats + 114}}" cy="${{y + 8.5}}" r="4" fill="${{g1}}"/>`;
        svg += `<circle cx="${{xStats + 126}}" cy="${{y + 8.5}}" r="4" fill="${{g2}}"/>`;
        svg += `<circle cx="${{xStats + 138}}" cy="${{y + 8.5}}" r="4" fill="${{g3}}"/>`;
      }});
      void bHour;

      if (vm.hasAir && vm.rawSeries.length) {{
        const ay = topPad + recent.length * rowH + 14;
        svg += `<text x="12" y="${{ay + 11}}" fill="#34d399" font-size="9.5" font-family="monospace">72H AIR</text>`;
        svg += `<text x="12" y="${{ay + 25}}" fill="#88a0c4" font-size="8.5" font-family="monospace">CO₂/RH</text>`;
        const nPts = vm.rawSeries.length;
        const sliceW = barW / nPts;
        vm.rawSeries.forEach((p, idx) => {{
          const cCol = p.co2_ppm < 800 ? '#34d399' : (p.co2_ppm < 1000 ? '#38bdf8' : '#fbbf24');
          const rCol = p.humidity_pct >= 40 ? '#34d399' : '#fb7185';
          svg += `<rect x="${{(xStart + idx * sliceW).toFixed(1)}}" y="${{ay + 2}}" width="${{Math.max(1.2, sliceW + 0.3).toFixed(1)}}" height="10" fill="${{cCol}}" opacity="0.85"/>`;
          svg += `<rect x="${{(xStart + idx * sliceW).toFixed(1)}}" y="${{ay + 15}}" width="${{Math.max(1.2, sliceW + 0.3).toFixed(1)}}" height="10" fill="${{rCol}}" opacity="0.8"/>`;
        }});
        svg += `<text x="${{xStats}}" y="${{ay + 11}}" fill="#34d399" font-size="9.5" font-family="monospace">CO₂ ${{vm.curCo2}} ppm</text>`;
        svg += `<text x="${{xStats}}" y="${{ay + 24}}" fill="${{vm.curRh < 40 ? '#fb7185' : '#38bdf8'}}" font-size="9.5" font-family="monospace">RH ${{vm.curRh}}% • ${{vm.tempTxt}}</text>`;
      }}
      svg += `</svg>`;
      return svg;
    }}

    function renderMpV5(vm) {{
      // V5: Zen Breath Wave & Sweet-Spot Bullets — Giant dual typography + 1 Bezier night wave + 3 linear sweet-spot bullets
      const verdictParts = [];
      if (vm.hasOverride || vm.hasCough) verdictParts.push('respiratory/cough disruption fragmented sleep continuity');
      else verdictParts.push(`restful ${{Math.round(vm.night.sleep_efficiency_pct || 100)}}% efficiency sleep window`);
      if (vm.hasAir) {{
        if (vm.curRh < 40) verdictParts.push(`dry ${{vm.curRh}}% air (<40% target)`);
        if (vm.curCo2 < 850) verdictParts.push(`clean ${{vm.curCo2}} ppm CO₂ ventilation`);
        else if (vm.curCo2 >= 1000) verdictParts.push(`elevated ${{vm.curCo2}} ppm CO₂`);
      }}
      const verdict = verdictParts.join(' • ');

      const hero = `<div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:12px;padding:2px 4px;">` +
        `<div><span style="font-family:var(--mono);font-size:0.7rem;color:var(--muted);text-transform:uppercase;">Restful Net Sleep</span>` +
        `<div style="font-size:1.85rem;font-weight:900;font-family:var(--mono);color:#fff;line-height:1.1;">${{fmtDur(vm.night.net_sleep_minutes)}}</div></div>` +
        (vm.hasAir ? `<div style="text-align:right;"><span style="font-family:var(--mono);font-size:0.7rem;color:var(--muted);text-transform:uppercase;">Room Microclimate</span>` +
          `<div style="font-size:1.85rem;font-weight:900;font-family:var(--mono);color:var(--emerald);line-height:1.1;">${{vm.airScore || '--'}}<span style="font-size:0.95rem;color:var(--muted);">/100</span></div></div>` : '') +
        `</div><div style="font-size:0.8rem;color:var(--cyan);margin-bottom:4px;">${{verdict}}</div>`;

      const W = 760, H = vm.hasAir ? 196 : 124, padL = 26, padR = 26;
      const plotW = W - padL - padR;
      const bins = vm.bins.length ? vm.bins : [{{ hhmm: '23:00', stage: 'unverified_quiet', coughs: 0 }}];

      // Smooth downsample into ~22 control points for silky cubic-Bezier wave
      const nCtrl = Math.min(24, Math.max(4, bins.length));
      const ctrl = [];
      for (let k = 0; k < nCtrl; k++) {{
        const idx = Math.min(bins.length - 1, Math.floor((k / (nCtrl - 1)) * bins.length));
        const b = bins[idx];
        const sm = stageMeta(b.stage, vm.hasOverride);
        const x = padL + (k / (nCtrl - 1)) * plotW;
        const y = 18 + sm.yNorm * 74;
        ctrl.push({{ x, y, b, col: sm.col }});
      }}
      let dPath = `M ${{ctrl[0].x.toFixed(1)}} ${{ctrl[0].y.toFixed(1)}}`;
      for (let k = 0; k < ctrl.length - 1; k++) {{
        const p0 = ctrl[k], p1 = ctrl[k + 1];
        const mx = ((p0.x + p1.x) / 2).toFixed(1);
        dPath += ` C ${{mx}} ${{p0.y.toFixed(1)}}, ${{mx}} ${{p1.y.toFixed(1)}}, ${{p1.x.toFixed(1)}} ${{p1.y.toFixed(1)}}`;
      }}
      const areaD = dPath + ` L ${{ctrl[ctrl.length - 1].x.toFixed(1)}} 102 L ${{ctrl[0].x.toFixed(1)}} 102 Z`;

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;background:#07101f;border-radius:10px;border:1px solid rgba(45,76,124,0.45);">` +
        `<defs><linearGradient id="zenGrad" x1="0" y1="0" x2="1" y2="0">` +
        `<stop offset="0%" stop-color="#38bdf8"/><stop offset="50%" stop-color="#34d399"/><stop offset="100%" stop-color="#818cf8"/>` +
        `</linearGradient></defs>`;
      svg += `<path d="${{areaD}}" fill="url(#zenGrad)" opacity="0.14"/>`;
      svg += `<path d="${{dPath}}" fill="none" stroke="url(#zenGrad)" stroke-width="3"/>`;
      ctrl.forEach((p, idx) => {{
        if ((p.b.coughs || 0) > 0) {{
          svg += `<circle cx="${{p.x.toFixed(1)}}" cy="${{p.y.toFixed(1)}}" r="5" fill="#fb7185" opacity="0.9"/>`;
        }}
        if (idx === 0 || idx === Math.floor(ctrl.length / 2) || idx === ctrl.length - 1) {{
          svg += `<text x="${{p.x.toFixed(1)}}" y="115" fill="#88a0c4" font-size="9.5" font-family="monospace" text-anchor="middle">${{p.b.hhmm}}</text>`;
        }}
      }});

      if (vm.hasAir) {{
        // 3 minimalist horizontal sweet-spot bullets [V5-C]
        const bullets = [
          ['CO₂', `${{vm.curCo2}} ppm`, vm.curCo2, 400, 1500, 400, 800, vm.curCo2 < 850 ? '#34d399' : '#fbbf24'],
          ['TEMP', vm.tempTxt, vm.curTf, 58, 78, 63, 68.5, (vm.curTf >= 63 && vm.curTf <= 68.5) ? '#34d399' : '#fbbf24'],
          ['HUMID', `${{vm.curRh}}%`, vm.curRh, 20, 70, 40, 55, (vm.curRh >= 40 && vm.curRh <= 55) ? '#34d399' : '#fb7185']
        ];
        bullets.forEach(([lbl, valTxt, val, lo, hi, oLo, oHi, col], bi) => {{
          const bx = padL + bi * 242, bw = 222, by = 154;
          const pos = x => bx + Math.max(0, Math.min(1, (x - lo) / (hi - lo))) * bw;
          svg += `<text x="${{bx}}" y="${{by - 8}}" fill="#88a0c4" font-size="9.5" font-family="monospace">${{lbl}}</text>`;
          svg += `<text x="${{bx + bw}}" y="${{by - 8}}" fill="${{col}}" font-size="10" font-weight="700" font-family="monospace" text-anchor="end">${{valTxt}}</text>`;
          svg += `<rect x="${{bx}}" y="${{by}}" width="${{bw}}" height="10" rx="5" fill="#111e34"/>`;
          svg += `<rect x="${{pos(oLo).toFixed(1)}}" y="${{by}}" width="${{Math.max(4, pos(oHi) - pos(oLo)).toFixed(1)}}" height="10" rx="4" fill="#34d399" opacity="0.32"/>`;
          svg += `<circle cx="${{pos(val).toFixed(1)}}" cy="${{by + 5}}" r="6" fill="${{col}}" stroke="#060b14" stroke-width="1.5"/>`;
        }});
      }}
      svg += `</svg>`;
      return hero + svg;
    }}

    function renderMpV6(vm) {{
      // V6: Diagnostic Correlation & Bottleneck Cockpit — Anomaly-pinned fused timeline + 6-factor bottleneck bars
      const W = 760, H = 244, padL = 46, splitX = 468;
      const plotW = splitX - padL - 16, topY = 26, botY = 208, plotH = botY - topY;
      const bins = vm.bins.length ? vm.bins : [{{ hhmm: '23:00', stage: 'unverified_quiet', coughs: 0 }}];
      const step = plotW / bins.length;

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;background:#07101f;border-radius:10px;border:1px solid rgba(45,76,124,0.45);">`;
      svg += `<text x="${{padL}}" y="16" fill="#88a0c4" font-size="9.5" font-family="monospace">FUSED SLEEP + MICROCLIMATE ANOMALY TIMELINE</text>`;
      svg += `<text x="${{splitX + 12}}" y="16" fill="#88a0c4" font-size="9.5" font-family="monospace">SLEEP BOTTLENECK DIAGNOSTICS</text>`;

      // Background sleep quality columns
      bins.forEach((b, i) => {{
        const sm = stageMeta(b.stage, vm.hasOverride);
        const x = padL + i * step;
        const bh = sm.yNorm * plotH * 0.72;
        svg += `<rect x="${{x.toFixed(1)}}" y="${{(botY - bh).toFixed(1)}}" width="${{Math.max(1.5, step - 0.3).toFixed(1)}}" height="${{bh.toFixed(1)}}" fill="${{sm.col}}" opacity="0.22"/>`;
        if (i % Math.max(1, Math.floor(bins.length / 5)) === 0) {{
          svg += `<text x="${{x.toFixed(1)}}" y="${{H - 10}}" fill="#88a0c4" font-size="9" font-family="monospace" text-anchor="middle">${{b.hhmm}}</text>`;
        }}
      }});

      if (vm.hasAir) {{
        let cPts = [], rPts = [];
        vm.alignedEnv.forEach((e, i) => {{
          if (!e) return;
          const xm = (padL + (i + 0.5) * step).toFixed(1);
          const cy = botY - ((Math.min(1500, Math.max(400, e.co2)) - 400) / 1100) * plotH;
          const ry = botY - ((Math.min(75, Math.max(20, e.rh)) - 20) / 55) * plotH;
          cPts.push(`${{xm}},${{cy.toFixed(1)}}`);
          rPts.push(`${{xm}},${{ry.toFixed(1)}}`);
        }});
        if (cPts.length > 1) svg += `<polyline fill="none" stroke="#34d399" stroke-width="2.2" points="${{cPts.join(' ')}}"/>`;
        if (rPts.length > 1) svg += `<polyline fill="none" stroke="#38bdf8" stroke-width="2" stroke-dasharray="4 3" points="${{rPts.join(' ')}}"/>`;

        // Pinned anomaly callout pills
        const badges = [];
        if (vm.curRh < 40) badges.push([`⚠ DRY ${{vm.curRh}}% RH (<40% target)`, '#fb7185']);
        if (vm.curTf > 68.5) badges.push([`🌡 WARM ${{vm.tempTxt}} (>68.5°F)`, '#fbbf24']);
        badges.push([vm.curCo2 < 900 ? `✓ CLEAN ${{vm.curCo2}} PPM CO₂` : `⚠ CO₂ PEAK ${{vm.peakCo2}} PPM`, vm.curCo2 < 900 ? '#34d399' : '#fbbf24']);
        badges.forEach(([txt, col], idx) => {{
          const by = 30 + idx * 22;
          svg += `<rect x="${{padL + 8}}" y="${{by}}" width="184" height="17" rx="4" fill="#091324" stroke="${{col}}" stroke-width="1"/>`;
          svg += `<text x="${{padL + 15}}" y="${{by + 12}}" fill="${{col}}" font-size="9.5" font-family="monospace" font-weight="700">${{txt}}</text>`;
        }});
      }}

      // Right pane: 6-factor 0..100% diagnostic bars [V6-B]
      const scObj = vm.night.score || {{}};
      const durPct = scObj.duration_pts != null ? Math.round((scObj.duration_pts / 35) * 100) : Math.min(100, Math.round(((vm.night.net_sleep_minutes || 0) / 480) * 100));
      const contPct = scObj.continuity_pts != null ? Math.round((scObj.continuity_pts / 20) * 100) : Math.round(vm.night.sleep_efficiency_pct || 80);
      const hygPct = scObj.hygiene_pts != null ? Math.round((scObj.hygiene_pts / 20) * 100) : 85;
      const mc = (vm.ne && vm.ne.microclimate_score) || (vm.latestEnv && vm.latestEnv.microclimate_score) || null;
      const factors = [
        ['Sleep Duration', durPct],
        ['Continuity / Low Cough', contPct],
        ['Screen Hygiene', hygPct]
      ];
      if (mc) {{
        factors.push(
          ['CO₂ Ventilation', Math.round((mc.co2_pts / 40) * 100)],
          ['Thermal Sleep Zone', Math.round((mc.temp_pts / 30) * 100)],
          ['Airway Humidity', Math.round((mc.humidity_pts / 30) * 100)]
        );
      }}
      factors.sort((a, b) => a[1] - b[1]); // Bottlenecks (lowest %) at top!
      factors.forEach(([name, pct], idx) => {{
        const fy = 32 + idx * 33;
        const col = pct >= 80 ? '#34d399' : (pct >= 62 ? '#fbbf24' : '#fb7185');
        svg += `<text x="${{splitX + 12}}" y="${{fy}}" fill="#cbd5e1" font-size="9.5" font-family="monospace">${{name}}</text>`;
        svg += `<text x="${{W - 16}}" y="${{fy}}" fill="${{col}}" font-size="9.5" font-weight="700" font-family="monospace" text-anchor="end">${{pct}}%</text>`;
        svg += `<rect x="${{splitX + 12}}" y="${{fy + 5}}" width="${{W - splitX - 28}}" height="8" rx="4" fill="#111d33"/>`;
        svg += `<rect x="${{splitX + 12}}" y="${{fy + 5}}" width="${{Math.max(4, ((W - splitX - 28) * pct) / 100).toFixed(1)}}" height="8" rx="4" fill="${{col}}"/>`;
      }});
      svg += `</svg>`;
      return svg;
    }}

    function renderMasterpieceStudio(rep, envHist, st) {{
      const grid = document.getElementById('masterpieceGrid');
      const sel = document.getElementById('studioNightSelect');
      if (!grid || !sel) return;

      const valid = [...(rep.nights || [])].filter(n => n.sleep_start_mod != null).reverse();
      sel.innerHTML = valid.map(n =>
        `<option value="${{n.night_date}}" ${{n.night_date === selectedNightDate ? 'selected' : ''}}>${{n.night_date}} (${{n.weekday}}) — ${{fmtDur(n.net_sleep_minutes)}}</option>`
      ).join('');

      document.querySelectorAll('#studioTabs .studio-tab').forEach(btn => {{
        btn.classList.toggle('active', btn.dataset.mp === studioMode);
      }});
      grid.classList.toggle('single-mode', studioMode !== 'all');

      const vm = buildStudioViewModel(rep, envHist, st);
      document.getElementById('btnStudioAnnotate').onclick = () => {{
        if (vm.night && vm.night.night_date) openNoteModal(vm.night);
      }};

      const specs = [
        {{ id: 'v1', code: 'VERSION 1', title: 'Unified Comfort Horizon', parts: [['V1-A', 'Hero Vitals Pills'], ['V1-B', 'Capsule Stage Swimlanes + Cough Pins'], ['V1-C', 'Single Normalized Ideal-Band Ribbon']], fn: renderMpV1 }},
        {{ id: 'v2', code: 'VERSION 2', title: 'Clinical Bathymetric Polysomnogram', parts: [['V2-A', 'Monospace Instrument Ledger'], ['V2-B', 'Ocean-Depth Hypnogram Silhouette'], ['V2-C', 'Direct CO₂/RH Overlay + Stage Sparkbars']], fn: renderMpV2 }},
        {{ id: 'v3', code: 'VERSION 3', title: '24-Hour Circadian Chrono-Dial', parts: [['V3-A', 'Polar 24h Sleep & Activity Ring'], ['V3-B', 'Concentric Aranet4 Climate Halo'], ['V3-C', 'Center Dual-Score Core + Vitals Stack']], fn: renderMpV3 }},
        {{ id: 'v4', code: 'VERSION 4', title: 'Multi-Night Tufte Horizon Tapestry', parts: [['V4-A', '8-Night Comparative Capsule Matrix'], ['V4-B', 'Inline 3-Gem Air Triad'], ['V4-C', '72h CO₂ & Humidity Horizon Heatmap']], fn: renderMpV4 }},
        {{ id: 'v5', code: 'VERSION 5', title: 'Zen Breath Wave & Sweet-Spot Bullets', parts: [['V5-A', 'Plain-English Morning Verdict + Hero Numbers'], ['V5-B', 'Smooth Cubic-Bezier Night Wave'], ['V5-C', '3 Minimalist Sweet-Spot Bullet Gauges']], fn: renderMpV5 }},
        {{ id: 'v6', code: 'VERSION 6', title: 'Diagnostic Correlation & Bottleneck Cockpit', parts: [['V6-A', 'Anomaly-Pinned Fused Timeline'], ['V6-B', 'Sorted Bottleneck Contribution Bars'], ['V6-C', 'Live Microclimate Threshold Badges']], fn: renderMpV6 }}
      ];

      const shown = studioMode === 'all' ? specs : specs.filter(s => s.id === studioMode);
      grid.innerHTML = shown.map(sp => {{
        const isFocused = studioMode === sp.id;
        const partHtml = sp.parts.map(([pId, pDesc]) => `<span class="part-pill"><b>[${{pId}}]</b> ${{pDesc}}</span>`).join('');
        const btnTxt = isFocused ? '✦ Back to All 6' : `★ Focus ${{sp.id.toUpperCase()}}`;
        const nextMode = isFocused ? 'all' : sp.id;
        return `<article class="mp-card ${{isFocused ? 'pinned' : ''}}">
          <div class="mp-head">
            <div>
              <div class="mp-ver">${{sp.code}} &bull; ${{vm.envSourceLabel}}</div>
              <div class="mp-name">${{sp.title}}</div>
              <div class="mp-parts">${{partHtml}}</div>
            </div>
            <button type="button" class="btn-accent" onclick="setStudioMode('${{nextMode}}')">${{btnTxt}}</button>
          </div>
          ${{sp.fn(vm)}}
        </article>`;
      }}).join('');
    }}

    function setStudioMode(mode) {{
      studioMode = mode;
      safeSetStorage('somnus_studio_mode', mode);
      if (currentReport) {{
        renderMasterpieceStudio(currentReport, currentEnvHistory, currentStatus || {{}});
      }}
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

    document.querySelectorAll('#studioTabs .studio-tab').forEach(btn => {{
      btn.addEventListener('click', () => setStudioMode(btn.dataset.mp));
    }});

    document.getElementById('studioNightSelect').addEventListener('change', (e) => {{
      selectedNightDate = e.target.value;
      if (currentReport) {{
        renderMasterpieceStudio(currentReport, currentEnvHistory, currentStatus || {{}});
        renderHypnogram(currentReport);
        renderGranularInspector(currentReport);
      }}
    }});

    function toggleTempUnit() {{
      useCelsius = !useCelsius;
      safeSetStorage('somnus_use_celsius', useCelsius ? '1' : '0');
      if (currentReport) {{
        renderMasterpieceStudio(currentReport, currentEnvHistory, currentStatus || {{}});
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
