# Somnus Fuse (`somnus-fuse`)

Zero-touch passive **Linux Desktop (Wayland / X11) + Android Phone + Aranet4 Air Quality** circadian sleep habit monitor, sensor-fusion analyzer, and interactive local HTML/PWA observatory (`GPL-3.0-or-later`).

## Why Multi-Device Sensor Fusion?

Desktop-only idle trackers overestimate sleep whenever you put your PC monitors to sleep at `22:00` and continue scrolling on your phone in bed until `01:45` — or wake up on your phone 40 minutes before walking to your desk. Phone-only passive trackers miss late-night passive media sessions (watching `Plex`, `mpv`, or browser video on desktop speakers after your phone is already on the nightstand).

**Somnus Fuse** fuses both streams locally with zero cloud dependency and zero daily manual start/stop taps:

- **Linux Desktop Passive Collector (`30s` low-overhead probe + `journalctl` historical backfill):**
  - Reads hardware DPMS display-sleep state (`$XDG_RUNTIME_DIR/yuup-display-sleep-state`, `org.gnome.Mutter.DisplayConfig.PowerSaveMode`), physical idle milliseconds (`org.gnome.Mutter.IdleMonitor.GetIdletime`), and `loginctl` fallback.
  - Attributes late-night passive playback via **PipeWire** (`pw-dump` active audio output streams) and **MPRIS** (`org.mpris.MediaPlayer2.*` `PlaybackStatus == 'Playing'`) — stripping media titles/URLs so only clean app names (`Plex`, `Brave`, `Firefox`, `Spotify`, `mpv`, `VLC`) are recorded.
  - **Instant 30–45 Day Historical Backfill:** Parses `gnome-idle-watcher.service` systemd user logs on first launch (backdating idle-timeout sleep cutoffs by exact timeout seconds and filtering out blocked spurious non-physical DPMS wakes).
- **Android Phone Zero-Touch Bedside Actigraphy & Acoustic Cough DSP App (`/apk` & `/setup`):**
  - **All-in-One ~65 KB Night-Only Android APK (`android-app/`, Android 11–16+):** Single link `http://<PC_IP>:8940/apk` installs the zero-dependency Java companion app (`com.yuup.somnusfuse`). Stays **100% stopped during the day** (zero daytime microphone indicator, zero daytime charger mic triggers, zero daytime notification), fires a configurable **Evening Bedtime Reminder (`AlarmManager`, default `22:15`)** or optional **Scheduled Evening Auto-Open**, tracks **1-minute Accelerometer Actigraphy**, **Ambient Bedroom Illumination (`lux`)**, and **Privacy-Safe In-RAM Acoustic Cough-Burst DSP** overnight while locked, and **automatically stops & closes itself in the morning** the moment you unlock your phone.
  - **6-Stage Granular Hypnogram & Honest Confidence Tiers:** Classifies every overnight minute into `Deep Stillness`, `Light Sleep`, `Restless / Toss-Turn`, `Awake — Coughing / Respiratory Disruption`, `Awake — Device Active`, or `PC-Only Unverified` (never disguising unverified PC display-off windows as solid verified sleep), with symptom/duration overrides for pre-sensor illness nights.
- **Aranet4 Bedroom Microclimate & Air Quality Fusion (`CO₂ ppm`, `Temperature °F/°C`, `Relative Humidity %`, `Pressure hPa`):**
  - **Zero-Touch Multi-Aranet4 Room Sensor Isolation (`0x0702`):** Automatically decodes 1-minute SAF Tehnika Smart Home BLE advertisements over BlueZ D-Bus (`Transport='le'`, zero PIN pairing, zero GATT connection battery drain, and zero A2DP Bluetooth headphone interference), stores per-sensor history under composite `(minute_ts, device_name)` keys, and auto-isolates the primary bedroom sensor (`aranet4.selected_device` / `aranet4.devices` selector + `SOMNUS_ARANET4_DEVICE` override) so multi-room deployments never interleave adjacent rooms into sawtooth temperature/CO₂ spikes.
  - **1-Click Historical CSV Backfill & JSON Webhook:** Import 10+ days of exported Aranet4 Android/iOS `.csv` logs directly in the web UI (`POST /api/v1/aranet/import` or `somnus-fuse aranet-import <file.csv>`) or push readings via `POST /api/v1/aranet/reading`.
  - **2-Lane Zero-Shift Stratified Clinical Bathymetric Polysomnogram & Docked Scrubbing HUD (v2.0.1):** Stratifies the hero sleep canvas into two synchronized horizontal lanes with `0.0px` vertical layout shift and zero floating-tooltip occlusion:
    - **Upper Lane (Bathymetric Sleep Architecture & Cough Crown):** Ocean-depth sleep-stage silhouette, coral respiratory/cough burst crown (prioritizing bedside cough bursts over device activity and stale PC media latches), hatched pre-onset/post-wake context dimming (`in_window`) with `ONSET`/`WAKE` markers, and coherent in-window right-margin stage distribution sparkbars (`Deep`, `Light`, `Rest`, `Wake`) with value-contoured hover highlighting (`[lane1Top .. ySleep]` silhouette fills and contour caps without full-height Y-axis bleed).
    - **Lower Lane (Bedroom Microclimate & Bedside Actigraphy):** Synchronized 3-bin smoothed `CO₂ ppm`, `Temperature °F/°C`, `Relative Humidity %`, and baseline `Motion mG` envelope with dynamic right-axis spotlight scale ticks, paired with a locked-height 8-cell **Docked Telemetry Inspector Strip** (`TIME SLICE` / `NIGHT SUMMARY`, `SLEEP STAGE`, `COUGHS / PEAK dB`, `MOTION / LUX`, `CO₂ AIR`, `TEMP`, `HUMIDITY %`, `BAROMETER`), 60fps top-to-bottom crosshair + click-to-pin, and multi-window (`24h / 72h / 7d / 14d`) microclimate graphs.
- **Circadian Sleep Inference, Regularity & Dropout Resilience (v1.6.0):**
  - **DST-Aware 16:00 → 16:00 Circadian Windowing & Vector Circular Statistics:** Resolves local timezone transitions per night (handling 23h spring-forward and 25h fall-back windows cleanly) and averages midnight-crossing bedtimes (`23:30` + `00:30` → `00:00 ± 30m` via unit-circle vector mean & angular SD).
  - **Multi-Night Sleep Regularity Index (SRI), Midpoint Phase Drift & Confidence Analytics:** Computes the Phillips et al. (2017) 24-hour epoch-by-epoch **Sleep Regularity Index (0–100, overall & 7-day)**, circular-unwrapped **Midpoint Phase Drift** (`min/night` OLS slope, 7d slope, cumulative shift, `DELAYING`/`ADVANCING`/`STABLE` classification), and numeric `0–100` per-night & multi-night **Telemetry Confidence Analytics** tracking sensor tiers, biometric coverage, and dropout gaps.
  - **Sensor-Dropout & Daemon-Restart Stitching Resilience:** Separates brief `<90s` lock-screen clock checks from sustained mid-sleep awakenings (`WASO`), preserves continuity across temporary mid-night Android biometric dropouts (requiring an explicit morning wakeup event rather than a passive ping or gap before terminating overnight stitching), heals missing `pc_sleep` gaps when bedside biometrics confirm sleep, and flushes Android offline epoch backlogs in deduplicated 120-minute chunks (`SomnusCore.java` v1.6.0).
  - **Habit Attribution Metrics:** Measures **In-Bed Phone Scroll After PC Off** (`+Xm`), **Morning Phone Linger Before Desk**, **Social Jetlag** (weekend vs weeknight sleep midpoint shift), **Rolling 7d & 14d Sleep Debt**, **0–100 Sleep Habit Score** (Duration + Consistency + Continuity + Screen Hygiene), and exports portable **Markdown / JSON / Print-PDF reports**.

## Quick Start

```bash
git clone https://github.com/aol-/somnus-fuse.git
cd somnus-fuse
./install.sh
```

`install.sh` installs `~/.local/bin/somnus-fuse`, enables the `somnus-fuse.service` user daemon (`127.0.0.1:8940` + authenticated LAN webhook receiver), backfills historical PC sleep/wake logs, and prints your LAN Android QR setup link.

### CLI Commands

```bash
somnus-fuse status [--json] [--days 14] # Show live PC state, Android link, Aranet4 BLE, event counts & SRI/drift snapshot
somnus-fuse aranet-scan                 # Immediate passive BLE scan for nearby Aranet4 (0x0702)
somnus-fuse aranet-import history.csv   # Backfill exported Aranet4 app CSV history into SQLite
somnus-fuse export-portal-html [--public] --out ./portal/index.html --api-base /sleep  # Export open or TOTP-gated remote web observatory
somnus-fuse backfill --days 45          # Backfill historical systemd idle-watcher logs
somnus-fuse report --days 30            # Print Markdown sleep habits report (saves to ~/.local/share/somnus-fuse/reports/)
somnus-fuse report --format json        # Emit full structured JSON telemetry & nightly arrays
somnus-fuse pair-url                    # Print LAN 1-tap Android QR setup & webhook URLs
somnus-fuse open                        # Open http://127.0.0.1:8940/ Sleep Observatory in browser
```

### Opening LAN Firewall Port (Optional, `firewalld`)

To allow your Android phone on your local subnet (e.g. `192.168.1.0/24`) to reach the webhook receiver on TCP `8940` while keeping non-LAN interfaces closed:

```bash
sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="192.168.1.0/24" port port="8940" protocol="tcp" accept'
sudo firewall-cmd --reload
```

### Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Privacy & Security

- **100% Local SQLite WAL Storage:** Stored in `~/.local/share/somnus-fuse/somnus.db` (`0600`) with a generated 256-bit Bearer token in `~/.config/somnus-fuse/config.json` (`0600`).
- **Title-Free App Attribution:** Only normalized player names (never browser URLs, window titles, or filenames) are stored.
- **LAN-Authenticated API:** Loopback (`127.0.0.1`) serves the desktop dashboard directly; non-loopback LAN clients require the pairing key (`?k=...` from the desktop QR code) or 256-bit Bearer API token.

## License

GPL-3.0-or-later — [labs.yuup.com](https://labs.yuup.com)
