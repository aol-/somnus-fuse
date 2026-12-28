"""Android zero-touch setup templates, QR SVG generator, and PWA manifest builder."""

from __future__ import annotations

import html
import json
import subprocess
from typing import Any


def generate_qr_svg(url: str) -> str:
    """Generate an inline SVG QR code using qrencode if installed, with clean fallback."""
    try:
        proc = subprocess.run(
            ["qrencode", "-t", "SVG", "-m", "1", "--svg-path", "-o", "-", url],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if proc.returncode == 0 and "<svg" in proc.stdout:
            svg = proc.stdout
            start = svg.find("<svg")
            return svg[start:]
    except (OSError, subprocess.SubprocessError):
        pass

    escaped = html.escape(url)
    return (
        '<svg viewBox="0 0 220 80" xmlns="http://www.w3.org/2000/svg" role="img">'
        '<rect width="220" height="80" rx="8" fill="#0b1320" stroke="#1e3a5f"/>'
        '<text x="110" y="34" fill="#38bdf8" font-family="monospace" font-size="11" text-anchor="middle">'
        "OPEN ON ANDROID WI-FI:</text>"
        f'<text x="110" y="54" fill="#e2e8f0" font-family="monospace" font-size="9" text-anchor="middle">{escaped[:34]}</text>'
        "</svg>"
    )


def build_android_endpoints(base_url: str, api_token: str) -> dict[str, str]:
    base = base_url.rstrip("/")
    return {
        "base_url": base,
        "event_post_url": f"{base}/api/v1/phone/event",
        "sleep_as_android_url": f"{base}/api/v1/phone/event?token={api_token}",
        "unlock_ping_url": f"{base}/api/v1/phone/ping?token={api_token}&e=screen_unlock&bat={{battery}}",
        "screen_off_ping_url": f"{base}/api/v1/phone/ping?token={api_token}&e=screen_off&bat={{battery}}",
        "charge_on_ping_url": f"{base}/api/v1/phone/ping?token={api_token}&e=charging_on&bat={{battery}}",
        "charge_off_ping_url": f"{base}/api/v1/phone/ping?token={api_token}&e=charging_off&bat={{battery}}",
        "test_ping_url": f"{base}/api/v1/phone/ping?token={api_token}&e=pair_test&bat=100",
        "mobile_pwa_url": f"{base}/?token={api_token}",
    }


def build_tasker_profile_xml(base_url: str, api_token: str) -> str:
    """Generate an importable Tasker .prf.xml profile for passive screen/power telemetry."""
    base = html.escape(base_url.rstrip("/"))
    tok = html.escape(api_token)
    return f"""<TaskerData sr="" dvi="1" tv="6.3.13">
  <Profile sr="prof9101" ve="2">
    <cdate>1735340000000</cdate>
    <edate>1735340000000</edate>
    <id>9101</id>
    <mid0>9201</mid0>
    <nme>Somnus Fuse - Screen Unlocked</nme>
    <Event sr="con0" ve="2">
      <code>300</code>
    </Event>
  </Profile>
  <Profile sr="prof9102" ve="2">
    <cdate>1735340000000</cdate>
    <edate>1735340000000</edate>
    <id>9102</id>
    <mid0>9202</mid0>
    <nme>Somnus Fuse - Display Off</nme>
    <Event sr="con0" ve="2">
      <code>210</code>
    </Event>
  </Profile>
  <Profile sr="prof9103" ve="2">
    <cdate>1735340000000</cdate>
    <edate>1735340000000</edate>
    <id>9103</id>
    <mid0>9203</mid0>
    <mid1>9204</mid1>
    <nme>Somnus Fuse - Power State</nme>
    <State sr="con0" ve="2">
      <code>10</code>
      <Int sr="arg0" val="0"/>
    </State>
  </Profile>
  <Task sr="task9201">
    <id>9201</id>
    <nme>Somnus Unlock Ping</nme>
    <Action sr="act0" ve="7">
      <code>339</code>
      <Bundle sr="arg0"/>
      <Int sr="arg1" val="0"/>
      <Str sr="arg2" ve="3">{base}/api/v1/phone/ping?token={tok}&amp;e=screen_unlock&amp;bat=%BATT</Str>
      <Int sr="arg6" val="10"/>
      <Int sr="arg12" val="1"/>
    </Action>
  </Task>
  <Task sr="task9202">
    <id>9202</id>
    <nme>Somnus ScreenOff Ping</nme>
    <Action sr="act0" ve="7">
      <code>339</code>
      <Bundle sr="arg0"/>
      <Int sr="arg1" val="0"/>
      <Str sr="arg2" ve="3">{base}/api/v1/phone/ping?token={tok}&amp;e=screen_off&amp;bat=%BATT</Str>
      <Int sr="arg6" val="10"/>
      <Int sr="arg12" val="1"/>
    </Action>
  </Task>
  <Task sr="task9203">
    <id>9203</id>
    <nme>Somnus Charging On</nme>
    <Action sr="act0" ve="7">
      <code>339</code>
      <Bundle sr="arg0"/>
      <Int sr="arg1" val="0"/>
      <Str sr="arg2" ve="3">{base}/api/v1/phone/ping?token={tok}&amp;e=charging_on&amp;bat=%BATT</Str>
      <Int sr="arg6" val="10"/>
      <Int sr="arg12" val="1"/>
    </Action>
  </Task>
  <Task sr="task9204">
    <id>9204</id>
    <nme>Somnus Charging Off</nme>
    <Action sr="act0" ve="7">
      <code>339</code>
      <Bundle sr="arg0"/>
      <Int sr="arg1" val="0"/>
      <Str sr="arg2" ve="3">{base}/api/v1/phone/ping?token={tok}&amp;e=charging_off&amp;bat=%BATT</Str>
      <Int sr="arg6" val="10"/>
      <Int sr="arg12" val="1"/>
    </Action>
  </Task>
</TaskerData>
"""


def build_termux_agent_script(base_url: str, api_token: str) -> str:
    """Generate a lightweight zero-root Termux:API background sleep sensor script."""
    base = base_url.rstrip("/")
    return f"""#!/data/data/com.termux/files/usr/bin/bash
# Somnus Fuse — Optional Termux:API Passive Battery & Interactive State Sensor
set -u
ENDPOINT="{base}/api/v1/phone/event"
TOKEN="{api_token}"
LAST_PLUG=""

while true; do
  STATUS="$(termux-battery-status 2>/dev/null || true)"
  if [ -n "$STATUS" ]; then
    PCT="$(printf '%s' "$STATUS" | grep -o '"percentage":[[:space:]]*[0-9]*' | grep -o '[0-9]*')"
    PLUG="$(printf '%s' "$STATUS" | grep -o '"plugged":[[:space:]]*"[^"]*"' | cut -d'"' -f4)"
    if [ -n "$PLUG" ] && [ "$PLUG" != "$LAST_PLUG" ]; then
      if [ "$PLUG" = "UNPLUGGED" ]; then
        EV="charging_off"
      else
        EV="charging_on"
      fi
      curl -fsS -m 5 -X POST "$ENDPOINT" \\
        -H "Authorization: Bearer $TOKEN" \\
        -H "Content-Type: application/json" \\
        -d "{{\\"event\\":\\"$EV\\",\\"battery\\":${{PCT:-0}},\\"device\\":\\"Android-Termux\\"}}" >/dev/null 2>&1 || true
      LAST_PLUG="$PLUG"
    fi
  fi
  sleep 60
done
"""


def build_pwa_manifest(token: str = "") -> str:
    start_url = f"/?token={token}" if token else "/"
    manifest: dict[str, Any] = {
        "name": "Somnus Fuse Sleep Observatory",
        "short_name": "Somnus Fuse",
        "description": "Passive PC + Android circadian sleep habit monitor and report generator",
        "start_url": start_url,
        "display": "standalone",
        "background_color": "#060b14",
        "theme_color": "#060b14",
        "icons": [
            {
                "src": "/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any maskable",
            }
        ],
    }
    return json.dumps(manifest, indent=2)
