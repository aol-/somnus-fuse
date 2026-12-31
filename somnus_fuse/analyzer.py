"""Circadian PC + Android sensor-fusion engine, sleep habit metrics, and report builder."""

from __future__ import annotations

import math
import statistics
from datetime import date, datetime, time as dtime, timedelta
from typing import Any

from .aranet4 import compute_microclimate_score
from .db import SomnusDB

# Per-minute slot bitflags
PC_INPUT = 1
PC_MEDIA = 2
PHONE_ACTIVE = 4
PHONE_GLANCE = 8
PHONE_EXPLICIT_SLEEP = 16


def parse_hhmm_to_minutes(hhmm: str, default: int = 30) -> int:
    try:
        parts = hhmm.strip().split(":")
        return (int(parts[0]) % 24) * 60 + (int(parts[1]) % 60)
    except (ValueError, IndexError, AttributeError):
        return default


def minutes_to_hhmm(minute_of_day: float | int | None) -> str:
    if minute_of_day is None:
        return "--:--"
    m = int(round(minute_of_day)) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def format_duration(minutes: float | int | None) -> str:
    if minutes is None:
        return "--"
    m = max(0, int(round(minutes)))
    return f"{m // 60}h {m % 60:02d}m"


def circular_stats_minutes(minutes_list: list[float]) -> tuple[float | None, float | None]:
    """Compute circular mean (0..1440) and circular standard deviation in minutes."""
    if not minutes_list:
        return None, None
    sin_sum = 0.0
    cos_sum = 0.0
    for m in minutes_list:
        theta = (float(m) % 1440.0) * (2.0 * math.pi / 1440.0)
        sin_sum += math.sin(theta)
        cos_sum += math.cos(theta)
    n = len(minutes_list)
    mean_angle = math.atan2(sin_sum / n, cos_sum / n)
    if mean_angle < 0:
        mean_angle += 2.0 * math.pi
    mean_min = mean_angle * (1440.0 / (2.0 * math.pi))

    if n < 2:
        return round(mean_min, 1), 0.0
    r = math.hypot(cos_sum, sin_sum) / n
    r = min(1.0, max(1e-9, r))
    circ_sd_rad = math.sqrt(max(0.0, -2.0 * math.log(r)))
    circ_sd_min = circ_sd_rad * (1440.0 / (2.0 * math.pi))
    return round(mean_min, 1), round(circ_sd_min, 1)


def circular_diff_minutes(a_min: float, b_min: float) -> float:
    """Signed shortest difference (a - b) on a 24h circle in [-720, +720] minutes."""
    diff = (a_min - b_min) % 1440.0
    if diff > 720.0:
        diff -= 1440.0
    return diff


def epoch_to_minute_of_day(ts: int) -> float:
    dt = datetime.fromtimestamp(ts).astimezone()
    return dt.hour * 60.0 + dt.minute + dt.second / 60.0


def _local_window_bounds(nd: date, boundary_hour: int) -> tuple[int, int]:
    """Compute DST-aware local epoch bounds [nd boundary_hour:00, nd+1 boundary_hour:00)."""
    start_dt = datetime.combine(nd, dtime(boundary_hour, 0)).astimezone()
    end_dt = datetime.combine(nd + timedelta(days=1), dtime(boundary_hour, 0)).astimezone()
    return int(start_dt.timestamp()), int(end_dt.timestamp())


def _slot_for_local_wall(w_start: int, n_slots: int, target_date: date, hour: int, minute: int = 0) -> int:
    """Resolve a local wall-clock timestamp to a clamped slot offset inside [w_start, w_start + n_slots*60)."""
    wall_ts = int(datetime.combine(target_date, dtime(hour, minute)).astimezone().timestamp())
    return max(0, min(n_slots, (wall_ts - w_start) // 60))


def _find_first_sustained_biometric_sleep_ts(
    start_ts: int,
    end_ts: int,
    epoch_map: dict[int, dict[str, Any]] | None,
    min_run_min: int = 10,
) -> int | None:
    """Locate the first sustained bedside screen-off biometric run inside (start_ts, end_ts)."""
    if not epoch_map or end_ts <= start_ts:
        return None
    m_start = ((start_ts + 59) // 60) * 60
    m_end = (end_ts // 60) * 60
    run_first: int | None = None
    run_count = 0
    gap = 0
    for mts in range(m_start, m_end, 60):
        ep = epoch_map.get(mts)
        if ep is not None and int(ep.get("screen_on") or 0) == 0:
            if run_first is None:
                run_first = mts
            run_count += 1
            gap = 0
            if run_count >= min_run_min:
                return run_first
        elif run_first is not None:
            gap += 1
            if gap > 2:
                run_first = None
                run_count = 0
                gap = 0
    return None


def _project_window_timeline(
    win_start: int,
    win_end: int,
    events: list[dict[str, Any]],
    prior_pc: dict[str, Any] | None,
    prior_phone: dict[str, Any] | None,
    epoch_map: dict[int, dict[str, Any]] | None = None,
    diagnostics: dict[str, Any] | None = None,
) -> tuple[list[int], list[str]]:
    """Project PC and Phone discrete events onto 1-minute slots across [win_start, win_end)."""
    n_slots = max(1, (win_end - win_start) // 60)
    slots = [0] * n_slots
    media_labels = [""] * n_slots
    pc_dropout_recovered = False

    pc_events = sorted(
        (e for e in events if e["source"] == "pc"),
        key=lambda e: (int(e["ts"]), int(e.get("id") or 0)),
    )
    phone_events = sorted(
        (e for e in events if e["source"] == "phone" and e["kind"] != "phone_pair_test"),
        key=lambda e: (int(e["ts"]), int(e.get("id") or 0)),
    )

    # --- 1. Project PC intervals ---
    raw_pc_seq: list[dict[str, Any]] = []
    if prior_pc is not None:
        raw_pc_seq.append(prior_pc)
    raw_pc_seq.extend(pc_events)

    # Drop any live poll heartbeats (pc_active/pc_media) caught inside an idle-timeout countdown
    # window (sleep_ts < heartbeat_ts <= display_off_ts) before a backdated pc_sleep event.
    sleep_countdown_windows: list[tuple[int, int]] = []
    for ev in raw_pc_seq:
        if ev["kind"] == "pc_sleep":
            off_ts = int((ev.get("payload") or {}).get("display_off_ts") or 0)
            s_ts = int(ev["ts"])
            if off_ts > s_ts:
                sleep_countdown_windows.append((s_ts, off_ts))
            else:
                # Even without explicit display_off_ts on legacy rows, idle_timeout backdates ~300s
                if ev.get("detail") == "idle_timeout":
                    sleep_countdown_windows.append((s_ts, s_ts + 330))

    pc_seq = [
        ev
        for ev in raw_pc_seq
        if not (
            ev["kind"] in ("pc_active", "pc_media")
            and any(ws < int(ev["ts"]) <= we for ws, we in sleep_countdown_windows)
        )
    ]

    for idx, ev in enumerate(pc_seq):
        kind = ev["kind"]
        if kind in ("pc_sleep", "pc_shutdown"):
            continue
        ev_ts = int(ev["ts"])
        if kind == "pc_boot" and idx + 1 < len(pc_seq):
            nxt_imm = pc_seq[idx + 1]
            if nxt_imm["kind"] == "pc_sleep" and (int(nxt_imm["ts"]) - ev_ts) <= 15:
                continue
        seg_start = max(win_start, ev_ts)
        next_ts = win_end
        if idx + 1 < len(pc_seq):
            nxt = pc_seq[idx + 1]
            nxt_ts = int(nxt["ts"])
            # If the next logged event is a physical display wake/boot >20m after a periodic heartbeat,
            # the displays must have slept shortly after the heartbeat rather than staying awake for hours.
            if kind in ("pc_active", "pc_media") and nxt["kind"] in ("pc_wake", "pc_boot") and (nxt_ts - ev_ts) > 1200:
                next_ts = min(win_end, ev_ts + 600)
                pc_dropout_recovered = True
            elif kind in ("pc_wake", "pc_boot") and nxt["kind"] in ("pc_wake", "pc_boot") and (nxt_ts - ev_ts) > 1800:
                # Two consecutive wake/boot events with no intervening pc_sleep indicates missed sleep / daemon dropout.
                bio_start = _find_first_sustained_biometric_sleep_ts(ev_ts + 60, min(win_end, nxt_ts), epoch_map)
                if bio_start is not None:
                    next_ts = min(win_end, bio_start)
                else:
                    next_ts = min(win_end, ev_ts + 45 * 60)
                pc_dropout_recovered = True
            else:
                next_ts = min(win_end, nxt_ts)
        else:
            # Cap open-ended wake interval without subsequent sleep/heartbeat at 4 hours,
            # or earlier if verified bedside phone biometrics clearly began sleeping.
            next_ts = min(win_end, ev_ts + 4 * 3600)
            bio_start = _find_first_sustained_biometric_sleep_ts(ev_ts + 60, next_ts, epoch_map)
            if bio_start is not None and bio_start < next_ts:
                next_ts = bio_start
                pc_dropout_recovered = True
        if next_ts <= seg_start:
            continue
        flag = PC_MEDIA if kind == "pc_media" else PC_INPUT
        app = str(ev.get("detail", "")) if kind == "pc_media" else ""
        s_i = max(0, (seg_start - win_start) // 60)
        e_i = min(n_slots, (next_ts - win_start + 59) // 60)
        for m in range(s_i, e_i):
            slots[m] |= flag
            if app:
                media_labels[m] = app

    # --- 2. Project Phone intervals ---
    ph_seq: list[dict[str, Any]] = []
    if prior_phone is not None:
        ph_seq.append(prior_phone)
    ph_seq.extend(phone_events)

    i = 0
    while i < len(ph_seq):
        ev = ph_seq[i]
        kind = ev["kind"]
        ev_ts = int(ev["ts"])

        if kind in ("phone_unlock", "phone_screen_on"):
            # Find matching screen_off or sleep_start, capped at 45m if screen_off packet missed
            end_ts = min(win_end, ev_ts + 45 * 60)
            matched_off = False
            for j in range(i + 1, len(ph_seq)):
                nxt = ph_seq[j]
                nxt_ts = int(nxt["ts"])
                if nxt["kind"] in ("phone_screen_off", "phone_sleep_start"):
                    end_ts = min(win_end, nxt_ts)
                    matched_off = True
                    break
                if nxt["kind"] in ("phone_unlock", "phone_screen_on") and nxt_ts - ev_ts > 45 * 60:
                    break
            dur_sec = max(30, end_ts - ev_ts)
            # Brief lock-screen check (< 90s screen_on without unlock) = glance
            is_glance = (kind == "phone_screen_on" and matched_off and dur_sec <= 90)
            seg_s = max(win_start, ev_ts)
            seg_e = min(win_end, max(ev_ts + 60, end_ts))
            if seg_e > seg_s:
                s_i = max(0, (seg_s - win_start) // 60)
                e_i = min(n_slots, (seg_e - win_start + 59) // 60)
                flag = PHONE_GLANCE if is_glance else PHONE_ACTIVE
                for m in range(s_i, e_i):
                    slots[m] |= flag
        elif kind in ("phone_alarm", "phone_ping", "phone_charging_on", "phone_charging_off", "phone_dnd_on", "phone_dnd_off"):
            if win_start <= ev_ts < win_end:
                idx_m = (ev_ts - win_start) // 60
                flag = PHONE_ACTIVE if kind in ("phone_alarm", "phone_ping") else PHONE_GLANCE
                slots[idx_m] |= flag
        elif kind == "phone_sleep_start":
            end_ts = min(win_end, ev_ts + 12 * 3600)
            for j in range(i + 1, len(ph_seq)):
                if ph_seq[j]["kind"] in ("phone_sleep_end", "phone_alarm"):
                    end_ts = min(win_end, int(ph_seq[j]["ts"]))
                    break
            seg_s = max(win_start, ev_ts)
            seg_e = min(win_end, end_ts)
            if seg_e > seg_s:
                s_i = max(0, (seg_s - win_start) // 60)
                e_i = min(n_slots, (seg_e - win_start + 59) // 60)
                for m in range(s_i, e_i):
                    slots[m] |= PHONE_EXPLICIT_SLEEP
        i += 1

    if diagnostics is not None:
        diagnostics["pc_dropout_recovered"] = pc_dropout_recovered

    return slots, media_labels


def _compute_sleep_score(
    *,
    net_sleep_min: int,
    target_sleep_min: float,
    waso_min: int,
    awakenings: int,
    sleep_start_mod: float,
    target_bedtime_mod: float,
    post_pc_phone_min: int,
    midpoint_deviation_min: float | None,
) -> dict[str, int]:
    # 1. Duration adequacy (35 pts)
    deficit = abs(net_sleep_min - target_sleep_min)
    if net_sleep_min >= target_sleep_min:
        # Mild penalty only for extreme oversleep (> +2.5h)
        over = max(0.0, net_sleep_min - target_sleep_min - 90.0)
        dur_pts = round(max(20.0, 35.0 - over * 0.1))
    else:
        dur_pts = round(max(0.0, 35.0 * (1.0 - (deficit / max(180.0, target_sleep_min * 0.65)))))

    # 2. Schedule alignment & circadian consistency (25 pts)
    bed_lag = max(0.0, circular_diff_minutes(sleep_start_mod, target_bedtime_mod))
    align_pen = min(15.0, (bed_lag / 180.0) * 12.0)
    reg_pen = min(10.0, ((midpoint_deviation_min or 0.0) / 120.0) * 10.0)
    cons_pts = round(max(0.0, 25.0 - align_pen - reg_pen))

    # 3. Continuity / Low WASO (20 pts)
    waso_pen = min(20.0, waso_min * 0.25 + awakenings * 2.5)
    cont_pts = round(max(0.0, 20.0 - waso_pen))

    # 4. Pre-sleep screen hygiene (20 pts)
    late_bed_pen = min(12.0, max(0.0, bed_lag - 30.0) * 0.08)
    phone_scroll_pen = min(10.0, max(0.0, post_pc_phone_min - 15.0) * 0.12)
    hyg_pts = round(max(0.0, 20.0 - late_bed_pen - phone_scroll_pen))

    total = max(0, min(100, dur_pts + cons_pts + cont_pts + hyg_pts))
    return {
        "total": total,
        "duration_pts": dur_pts,
        "consistency_pts": cons_pts,
        "continuity_pts": cont_pts,
        "hygiene_pts": hyg_pts,
    }


def _lookup_env_near(env_map: dict[int, dict[str, Any]], minute_ts: int, max_gap_min: int = 5) -> dict[str, Any] | None:
    if not env_map:
        return None
    if minute_ts in env_map:
        return env_map[minute_ts]
    for delta in range(1, max_gap_min + 1):
        if (minute_ts - delta * 60) in env_map:
            return env_map[minute_ts - delta * 60]
        if (minute_ts + delta * 60) in env_map:
            return env_map[minute_ts + delta * 60]
    return None


def _summarize_night_environment(
    *,
    w_start: int,
    s_slot: int,
    e_slot: int,
    env_map: dict[int, dict[str, Any]],
    hypno_bins: list[dict[str, Any]],
    h_start: int,
    n_slots: int,
) -> dict[str, Any]:
    """Compute overnight bedroom CO2 (ppm), temperature (°F/°C), humidity (%), and 5m series."""
    co2_vals: list[int] = []
    tf_vals: list[float] = []
    tc_vals: list[float] = []
    hum_vals: list[int] = []
    press_vals: list[float] = []
    over_1000 = 0
    over_1400 = 0
    under_40_rh = 0

    for m in range(s_slot, e_slot):
        row = _lookup_env_near(env_map, w_start + m * 60, max_gap_min=6)
        if row is None:
            continue
        c = int(row["co2_ppm"])
        tf = float(row["temp_f"])
        tc = float(row["temp_c"])
        rh = int(row["humidity_pct"])
        pr = float(row.get("pressure_hpa") or 0.0)
        co2_vals.append(c)
        tf_vals.append(tf)
        tc_vals.append(tc)
        hum_vals.append(rh)
        if pr > 0:
            press_vals.append(pr)
        if c >= 1000:
            over_1000 += 1
        if c >= 1400:
            over_1400 += 1
        if rh < 40:
            under_40_rh += 1

    # Enrich 5-minute hypnogram bins with synchronized CO2, Temp, and Humidity
    for idx, b in enumerate(hypno_bins):
        b0 = h_start + idx * 5
        b1 = min(n_slots, b0 + 5)
        sub_env = [
            _lookup_env_near(env_map, w_start + k * 60, max_gap_min=6)
            for k in range(b0, b1)
        ]
        valid_env = [e for e in sub_env if e is not None]
        if valid_env:
            b["co2_ppm"] = round(sum(int(e["co2_ppm"]) for e in valid_env) / len(valid_env))
            b["temp_f"] = round(sum(float(e["temp_f"]) for e in valid_env) / len(valid_env), 2)
            b["temp_c"] = round(sum(float(e["temp_c"]) for e in valid_env) / len(valid_env), 2)
            b["humidity_pct"] = round(sum(int(e["humidity_pct"]) for e in valid_env) / len(valid_env))
            p_sub = [float(e.get("pressure_hpa") or 0.0) for e in valid_env if float(e.get("pressure_hpa") or 0.0) > 0]
            b["pressure_hpa"] = round(sum(p_sub) / len(p_sub), 1) if p_sub else None
        else:
            b["co2_ppm"] = None
            b["temp_f"] = None
            b["temp_c"] = None
            b["humidity_pct"] = None
            b["pressure_hpa"] = None

    if not co2_vals:
        return {"has_env": False, "samples": 0, "env_coverage_pct": 0.0}

    env_coverage_pct = round(100.0 * len(co2_vals) / max(1, e_slot - s_slot), 1)
    co2_mean = round(statistics.mean(co2_vals))
    co2_peak = max(co2_vals)
    tf_mean = round(statistics.mean(tf_vals), 1)
    tc_mean = round(statistics.mean(tc_vals), 1)
    rh_mean = round(statistics.mean(hum_vals))

    if co2_peak < 800:
        vent_grade = "Optimal (<800 ppm)"
    elif co2_peak < 1000:
        vent_grade = "Good (800-1000 ppm)"
    elif co2_peak < 1400:
        vent_grade = "Stuffy (1000-1400 ppm)"
    else:
        vent_grade = "Poor (>1400 ppm)"

    if 63.0 <= tf_mean <= 69.0:
        therm_grade = "Optimal (63-69°F)"
    elif tf_mean < 63.0:
        therm_grade = "Cool (<63°F)"
    else:
        therm_grade = "Warm (>69°F)"

    if 40 <= rh_mean <= 55:
        hum_grade = "Optimal (40-55%)"
    elif rh_mean < 40:
        hum_grade = "Dry (<40% RH)"
    else:
        hum_grade = "Humid (>55% RH)"

    mc_score = compute_microclimate_score(co2_mean, tf_mean, rh_mean)
    first_dev = next((str(r.get("device_name", "")) for r in env_map.values() if r.get("device_name")), "")

    return {
        "has_env": True,
        "device_name": first_dev,
        "samples": len(co2_vals),
        "env_coverage_pct": env_coverage_pct,
        "microclimate_score": mc_score,
        "co2_mean_ppm": co2_mean,
        "co2_min_ppm": min(co2_vals),
        "co2_peak_ppm": co2_peak,
        "minutes_co2_over_1000": over_1000,
        "minutes_co2_over_1400": over_1400,
        "ventilation_grade": vent_grade,
        "temp_mean_f": tf_mean,
        "temp_mean_c": tc_mean,
        "temp_min_f": round(min(tf_vals), 1),
        "temp_max_f": round(max(tf_vals), 1),
        "thermal_grade": therm_grade,
        "humidity_mean_pct": rh_mean,
        "humidity_min_pct": min(hum_vals),
        "humidity_max_pct": max(hum_vals),
        "minutes_humidity_under_40": under_40_rh,
        "humidity_grade": hum_grade,
        "pressure_mean_hpa": round(statistics.mean(press_vals), 1) if press_vals else None,
    }


def downsample_env_series(raw_rows: list[dict[str, Any]], max_points: int = 288) -> list[dict[str, Any]]:
    """Downsample 1-minute Aranet4 rows into <= max_points buckets for responsive SVG charting."""
    if not raw_rows:
        return []
    stride = max(1, len(raw_rows) // max(20, int(max_points)))
    series: list[dict[str, Any]] = []
    for i in range(0, len(raw_rows), stride):
        chunk = raw_rows[i : i + stride]
        mid = chunk[-1]
        dt = datetime.fromtimestamp(int(mid["minute_ts"])).astimezone()
        c_avg = round(sum(int(x["co2_ppm"]) for x in chunk) / len(chunk))
        tf_avg = round(sum(float(x["temp_f"]) for x in chunk) / len(chunk), 2)
        tc_avg = round(sum(float(x["temp_c"]) for x in chunk) / len(chunk), 2)
        rh_avg = round(sum(int(x["humidity_pct"]) for x in chunk) / len(chunk))
        pr_avg = round(sum(float(x.get("pressure_hpa") or 0.0) for x in chunk) / len(chunk), 1)
        series.append(
            {
                "ts": int(mid["minute_ts"]),
                "label": dt.strftime("%m-%d %H:%M"),
                "hhmm": dt.strftime("%H:%M"),
                "co2_ppm": c_avg,
                "co2_max_ppm": max(int(x["co2_ppm"]) for x in chunk),
                "temp_f": tf_avg,
                "temp_c": tc_avg,
                "humidity_pct": rh_avg,
                "pressure_hpa": pr_avg,
            }
        )
    return series


def _build_environment_overview(
    db: SomnusDB,
    now_epoch: int,
    complete_nights: list[dict[str, Any]],
    selected_device: str | None = None,
) -> dict[str, Any]:
    """Build live Aranet4 snapshot, recent 72h continuous series, and sleep-quality correlations."""
    devices = db.list_env_devices()
    eff_dev = selected_device if selected_device is not None else db.resolve_primary_env_device()
    latest = db.get_latest_env_reading(device_name=eff_dev)
    if latest is not None:
        latest = dict(latest)
        latest["microclimate_score"] = compute_microclimate_score(
            int(latest["co2_ppm"]),
            float(latest["temp_f"]),
            int(latest["humidity_pct"]),
        )
    raw_recent = db.query_env_readings(now_epoch - 72 * 3600, now_epoch + 60, device_name=eff_dev)
    series = downsample_env_series(raw_recent, max_points=288)

    env_nights = [n for n in complete_nights if (n.get("environment") or {}).get("has_env")]
    low_co2 = [n for n in env_nights if int(n["environment"]["co2_peak_ppm"]) < 1000]
    hi_co2 = [n for n in env_nights if int(n["environment"]["co2_peak_ppm"]) >= 1000]
    opt_rh = [n for n in env_nights if int(n["environment"]["humidity_mean_pct"]) >= 40]
    dry_rh = [n for n in env_nights if int(n["environment"]["humidity_mean_pct"]) < 40]

    def _grp_avg_eff(grp: list[dict[str, Any]]) -> float | None:
        vals = [float(x["sleep_efficiency_pct"]) for x in grp if x.get("sleep_efficiency_pct") is not None]
        return round(statistics.mean(vals), 1) if vals else None

    def _grp_avg_score(grp: list[dict[str, Any]]) -> int | None:
        vals = [int(x["score"]["total"]) for x in grp if x.get("score")]
        return round(statistics.mean(vals)) if vals else None

    return {
        "total_readings": db.env_count(device_name=eff_dev) if eff_dev else db.env_count(),
        "total_readings_all": db.env_count(),
        "selected_device": eff_dev or "",
        "devices": devices,
        "latest": latest,
        "env_fused_nights": len(env_nights),
        "series_72h": series,
        "correlations": {
            "co2_under_1000": {"nights": len(low_co2), "avg_efficiency_pct": _grp_avg_eff(low_co2), "avg_score": _grp_avg_score(low_co2)},
            "co2_over_1000": {"nights": len(hi_co2), "avg_efficiency_pct": _grp_avg_eff(hi_co2), "avg_score": _grp_avg_score(hi_co2)},
            "humidity_40_plus": {"nights": len(opt_rh), "avg_efficiency_pct": _grp_avg_eff(opt_rh), "avg_score": _grp_avg_score(opt_rh)},
            "humidity_under_40": {"nights": len(dry_rh), "avg_efficiency_pct": _grp_avg_eff(dry_rh), "avg_score": _grp_avg_score(dry_rh)},
        },
    }


def _classify_night_granular(
    *,
    w_start: int,
    n_slots: int,
    s_slot: int,
    e_slot: int,
    slots: list[int],
    epoch_map: dict[int, dict[str, Any]],
    note_entry: dict[str, Any],
) -> dict[str, Any]:
    """Classify 1-minute epochs into 6 granular sleep/respiratory/actigraphy stages."""
    active_mask = PC_INPUT | PC_MEDIA | PHONE_ACTIVE
    slot_ep: list[dict[str, Any] | None] = [epoch_map.get(w_start + m * 60) for m in range(n_slots)]

    raw_stage = ["unverified_quiet"] * n_slots
    for m in range(n_slots):
        ep = slot_ep[m]
        in_sleep_win = s_slot <= m < e_slot
        phone_active = bool(slots[m] & PHONE_ACTIVE) or (ep is not None and int(ep.get("screen_on") or 0) >= 1)
        pc_active = bool(slots[m] & (PC_INPUT | PC_MEDIA))

        if ep is None:
            raw_stage[m] = "awake_device" if (phone_active or pc_active) else "unverified_quiet"
            continue

        coughs = int(ep.get("cough_count") or 0)
        motion = float(ep.get("motion_mg") or 0.0)
        peaks = int(ep.get("motion_peaks") or 0)
        dist_sec = int(ep.get("disturbed_sec") or 0)
        lux = float(ep.get("ambient_lux") if ep.get("ambient_lux") is not None else -1.0)
        prev_cough = int((slot_ep[m - 1] or {}).get("cough_count") or 0) if m > 0 else 0
        next_cough = int((slot_ep[m + 1] or {}).get("cough_count") or 0) if m + 1 < n_slots else 0

        is_cough_fit = coughs >= 2 or (
            coughs == 1 and (motion >= 16.0 or dist_sec >= 6 or prev_cough >= 1 or next_cough >= 1)
        )
        # Prioritize bedside cough disruption over concurrent screen-on or stale PC latch
        if is_cough_fit or (coughs >= 1 and (phone_active or pc_active)):
            raw_stage[m] = "awake_cough"
            continue

        if phone_active:
            raw_stage[m] = "awake_device"
            continue

        if pc_active:
            # Inside [s_slot, e_slot), do NOT misclassify bedside sleep stillness as awake_device
            # when a stale desktop PC_MEDIA / PC_INPUT slot remained latched while phone is idle in bed.
            bedside_still = in_sleep_win and motion < 45.0 and (lux < 0.0 or lux < 15.0)
            if not bedside_still:
                raw_stage[m] = "awake_device"
                continue

        if peaks >= 2 or motion >= 28.0 or coughs == 1 or dist_sec >= 12 or lux >= 8.0 or (slots[m] & PHONE_GLANCE):
            raw_stage[m] = "restless"
        else:
            raw_stage[m] = "light_sleep"

    # Promote sustained >= 12-minute ultra-still dark quiet stretches to 'deep_stillness'
    run_start: int | None = None
    for m in range(n_slots + 1):
        ep = slot_ep[m] if m < n_slots else None
        is_ultra_still = (
            m < n_slots
            and raw_stage[m] == "light_sleep"
            and ep is not None
            and float(ep.get("motion_mg") or 0.0) < 12.0
            and int(ep.get("motion_peaks") or 0) == 0
            and int(ep.get("disturbed_sec") or 0) <= 3
            and float(ep.get("ambient_lux") if ep.get("ambient_lux") is not None else -1.0) < 3.0
        )
        if is_ultra_still and run_start is None:
            run_start = m
        elif not is_ultra_still and run_start is not None:
            if m - run_start >= 12:
                for k in range(run_start, m):
                    raw_stage[k] = "deep_stillness"
            run_start = None

    win_len = max(1, e_slot - s_slot)
    covered_slots = sum(1 for m in range(s_slot, e_slot) if slot_ep[m] is not None)
    coverage_pct = round(100.0 * covered_slots / win_len, 1)
    has_biometrics = covered_slots >= 5

    # Detect biometric sensor-dropout gaps (missing 1m epochs during non-active quiet sleep slots)
    dropout_minutes = 0
    dropout_gaps: list[dict[str, Any]] = []
    if has_biometrics:
        gap_s: int | None = None
        for m in range(s_slot, e_slot + 1):
            is_missing_quiet = (
                m < e_slot
                and slot_ep[m] is None
                and (slots[m] & active_mask) == 0
            )
            if is_missing_quiet:
                dropout_minutes += 1
                if gap_s is None:
                    gap_s = m
            elif gap_s is not None:
                gap_len = m - gap_s
                if gap_len >= 3:
                    dropout_gaps.append(
                        {
                            "start_hhmm": minutes_to_hhmm(epoch_to_minute_of_day(w_start + gap_s * 60)),
                            "end_hhmm": minutes_to_hhmm(epoch_to_minute_of_day(w_start + m * 60)),
                            "duration_min": gap_len,
                        }
                    )
                gap_s = None
    max_dropout_gap_min = max((g["duration_min"] for g in dropout_gaps), default=0)

    stage_counts = {
        "deep_stillness": 0,
        "light_sleep": 0,
        "restless": 0,
        "awake_cough": 0,
        "awake_device": 0,
        "unverified_quiet": 0,
    }
    cough_total = 0
    motion_vals: list[float] = []
    quiet_dbs: list[float] = []
    dark_slots = 0
    lux_slots = 0
    high_motion_awake_min = 0

    for m in range(s_slot, e_slot):
        st = raw_stage[m]
        stage_counts[st] = stage_counts.get(st, 0) + 1
        ep = slot_ep[m]
        if ep is not None:
            cough_total += int(ep.get("cough_count") or 0)
            mot = float(ep.get("motion_mg") or 0.0)
            motion_vals.append(mot)
            if st == "restless" and mot >= 45.0:
                high_motion_awake_min += 1
            qdb = float(ep.get("quiet_db") if ep.get("quiet_db") is not None else -65.0)
            if qdb > -95.0:
                quiet_dbs.append(qdb)
            lux = float(ep.get("ambient_lux") if ep.get("ambient_lux") is not None else -1.0)
            if lux >= 0.0:
                lux_slots += 1
                if lux < 3.0:
                    dark_slots += 1

    # Cluster coughing fits across [s_slot, e_slot) separated by <= 10 min
    cough_episodes: list[dict[str, Any]] = []
    for m in range(s_slot, e_slot):
        ep = slot_ep[m]
        c = int((ep or {}).get("cough_count") or 0)
        if c <= 0:
            continue
        if cough_episodes and (m - cough_episodes[-1]["_end_m"]) <= 10:
            cough_episodes[-1]["_end_m"] = m
            cough_episodes[-1]["coughs"] += c
        else:
            cough_episodes.append({"_start_m": m, "_end_m": m, "coughs": c})

    formatted_bouts: list[dict[str, Any]] = []
    for b in cough_episodes:
        st_ts = w_start + b["_start_m"] * 60
        en_ts = w_start + (b["_end_m"] + 1) * 60
        formatted_bouts.append(
            {
                "start_hhmm": minutes_to_hhmm(epoch_to_minute_of_day(st_ts)),
                "end_hhmm": minutes_to_hhmm(epoch_to_minute_of_day(en_ts)),
                "duration_min": (b["_end_m"] - b["_start_m"]) + 1,
                "coughs": b["coughs"],
            }
        )

    # Build 5-minute hypnogram bins across [max(0, s_slot - 30) .. min(n_slots, e_slot + 30)]
    h_start = max(0, (max(0, s_slot - 30) // 5) * 5)
    h_end = min(n_slots, ((min(n_slots, e_slot + 30) + 4) // 5) * 5)
    hypno_bins: list[dict[str, Any]] = []
    stage_priority = ["awake_cough", "awake_device", "restless", "deep_stillness", "light_sleep", "unverified_quiet"]
    for b0 in range(h_start, h_end, 5):
        b1 = min(n_slots, b0 + 5)
        sub_st = raw_stage[b0:b1]
        sub_ep = [slot_ep[k] for k in range(b0, b1) if slot_ep[k] is not None]
        c_sum = sum(int(e.get("cough_count") or 0) for e in sub_ep)
        # Pick representative stage: cough disruption wins over awake_device whenever c_sum > 0 or awake_cough occurs
        if "awake_cough" in sub_st or c_sum > 0:
            dom = "awake_cough"
        elif sub_st.count("awake_device") >= 2:
            dom = "awake_device"
        elif sub_st.count("restless") >= 2:
            dom = "restless"
        else:
            dom = max(set(sub_st), key=lambda x: (sub_st.count(x), -stage_priority.index(x)))
        m_avg = round(sum(float(e.get("motion_mg") or 0.0) for e in sub_ep) / len(sub_ep), 1) if sub_ep else 0.0
        d_sum = sum(int(e.get("disturbed_sec") or 0) for e in sub_ep)
        p_db = round(max((float(e.get("peak_db") or -65.0) for e in sub_ep), default=-65.0), 1)
        lux_v = round(max((float(e.get("ambient_lux") or -1.0) for e in sub_ep), default=-1.0), 1)
        hypno_bins.append(
            {
                "hhmm": minutes_to_hhmm(epoch_to_minute_of_day(w_start + b0 * 60)),
                "end_hhmm": minutes_to_hhmm(epoch_to_minute_of_day(w_start + b1 * 60)),
                "in_window": bool(b0 >= s_slot and b1 <= e_slot),
                "has_ep": bool(sub_ep),
                "stage": dom,
                "coughs": c_sum,
                "motion_mg": m_avg,
                "disturbed_sec": d_sum,
                "peak_db": p_db,
                "lux": lux_v,
            }
        )

    coughs_per_hr = round(cough_total / max(0.5, win_len / 60.0), 1)
    disrupted_min = stage_counts["awake_cough"] + stage_counts["awake_device"] + high_motion_awake_min
    restless_pct = round(
        100.0 * (stage_counts["awake_cough"] + stage_counts["restless"] + stage_counts["awake_device"]) / win_len,
        1,
    )

    has_symptom_override = (
        note_entry.get("manual_sleep_minutes") is not None
        or any(t in ("influenza", "flu", "illness", "coughing", "coughing-insomnia", "insomnia") for t in (note_entry.get("tags") or []))
    )

    return {
        "has_biometrics": has_biometrics,
        "epoch_coverage_pct": coverage_pct,
        "dropout_minutes": dropout_minutes,
        "dropout_gap_count": len(dropout_gaps),
        "max_dropout_gap_min": max_dropout_gap_min,
        "dropout_gaps": dropout_gaps,
        "has_symptom_override": has_symptom_override,
        "stage_minutes": stage_counts,
        "in_window_stage_minutes": dict(stage_counts),
        "biometric_disrupted_minutes": disrupted_min,
        "cough_total": cough_total,
        "coughs_per_hour": coughs_per_hr,
        "cough_bouts": formatted_bouts,
        "avg_motion_mg": round(statistics.mean(motion_vals), 1) if motion_vals else None,
        "noise_floor_db": round(statistics.median(quiet_dbs), 1) if quiet_dbs else None,
        "dark_room_pct": round(100.0 * dark_slots / lux_slots, 1) if lux_slots > 0 else None,
        "restless_index_pct": restless_pct if has_biometrics else None,
        "raw_stage_by_slot": raw_stage,
        "hypno_start_slot": h_start,
        "hypnogram_5m": hypno_bins,
    }


def compute_sleep_regularity_index(
    night_masks: list[tuple[date, list[int]]],
) -> dict[str, Any]:
    """Compute Phillips et al. (2017) Sleep Regularity Index (0..100) over consecutive 24h circadian windows."""
    if len(night_masks) < 2:
        return {
            "sri": None,
            "sri_7d": None,
            "pairs_count": 0,
            "pairs_7d_count": 0,
            "grade": "Insufficient Data",
        }
    ordered = sorted(night_masks, key=lambda item: item[0])
    pair_scores: list[tuple[date, float]] = []
    for idx in range(len(ordered) - 1):
        d0, m0 = ordered[idx]
        d1, m1 = ordered[idx + 1]
        if (d1 - d0).days != 1:
            continue
        if len(m0) != 1440 or len(m1) != 1440:
            continue
        matches = sum(1 for a, b in zip(m0, m1) if a == b)
        p_match = matches / 1440.0
        sri_pair = max(0.0, min(100.0, 200.0 * (p_match - 0.5)))
        pair_scores.append((d1, sri_pair))

    if not pair_scores:
        return {
            "sri": None,
            "sri_7d": None,
            "pairs_count": 0,
            "pairs_7d_count": 0,
            "grade": "Insufficient Data",
        }

    sri_all = round(statistics.mean(sc for _, sc in pair_scores), 1)
    latest_d = ordered[-1][0]
    recent_pairs = [sc for d, sc in pair_scores if (latest_d - d).days < 7]
    sri_7d = round(statistics.mean(recent_pairs), 1) if recent_pairs else None

    if sri_all >= 85.0:
        grade = "Optimal"
    elif sri_all >= 75.0:
        grade = "Strong"
    elif sri_all >= 60.0:
        grade = "Moderate"
    else:
        grade = "Irregular"

    return {
        "sri": sri_all,
        "sri_7d": sri_7d,
        "pairs_count": len(pair_scores),
        "pairs_7d_count": len(recent_pairs),
        "grade": grade,
    }


def _ols_slope(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2 or len(xs) != len(ys):
        return None
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    if denom <= 1e-9:
        return None
    numer = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return numer / denom


def compute_midpoint_drift(complete_nights: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute circular-unwrapped chronological circadian midpoint drift (min/night) and phase direction."""
    pts: list[tuple[date, float]] = []
    for n in complete_nights:
        mid = n.get("midpoint_mod")
        nd_str = n.get("night_date")
        if mid is None or not nd_str:
            continue
        try:
            nd = date.fromisoformat(str(nd_str))
        except ValueError:
            continue
        pts.append((nd, float(mid)))
    pts.sort(key=lambda item: item[0])

    if len(pts) < 3:
        return {
            "slope_min_per_night": None,
            "slope_7d_min_per_night": None,
            "total_shift_min": None,
            "recent_vs_prior_min": None,
            "direction": "INSUFFICIENT_DATA",
            "nights_analyzed": len(pts),
        }

    d0 = pts[0][0]
    xs = [float((d - d0).days) for d, _ in pts]
    unwrapped: list[float] = [0.0]
    for idx in range(1, len(pts)):
        step = circular_diff_minutes(pts[idx][1], pts[idx - 1][1])
        unwrapped.append(unwrapped[-1] + step)

    slope_all = _ols_slope(xs, unwrapped)
    span_days = max(0.0, xs[-1] - xs[0])
    total_shift = round(slope_all * span_days, 1) if slope_all is not None else None
    slope_all_r = round(slope_all, 1) if slope_all is not None else None

    recent_7_pts = list(zip(xs, unwrapped))[-7:]
    slope_7d: float | None = None
    if len(recent_7_pts) >= 3:
        s7 = _ols_slope([p[0] for p in recent_7_pts], [p[1] for p in recent_7_pts])
        slope_7d = round(s7, 1) if s7 is not None else None

    recent_vs_prior: float | None = None
    if len(pts) >= 4:
        split_k = min(7, len(pts) // 2)
        prior_mids = [m for _, m in pts[:-split_k]]
        recent_mids = [m for _, m in pts[-split_k:]]
        m_prior, _ = circular_stats_minutes(prior_mids)
        m_recent, _ = circular_stats_minutes(recent_mids)
        if m_prior is not None and m_recent is not None:
            recent_vs_prior = round(circular_diff_minutes(m_recent, m_prior), 1)

    if (slope_all_r is not None and slope_all_r >= 5.0) or (recent_vs_prior is not None and recent_vs_prior >= 20.0):
        direction = "DELAYING"
    elif (slope_all_r is not None and slope_all_r <= -5.0) or (recent_vs_prior is not None and recent_vs_prior <= -20.0):
        direction = "ADVANCING"
    else:
        direction = "STABLE"

    return {
        "slope_min_per_night": slope_all_r,
        "slope_7d_min_per_night": slope_7d,
        "total_shift_min": total_shift,
        "recent_vs_prior_min": recent_vs_prior,
        "direction": direction,
        "nights_analyzed": len(pts),
    }


def _compute_confidence_score(
    *,
    sensor_tier: str,
    has_pc_data: bool,
    has_env: bool,
    epoch_coverage_pct: float,
    dropout_minutes: int,
    dropout_gap_count: int,
    pc_dropout_recovered: bool,
) -> int:
    """Compute numeric 0..100 night telemetry confidence score accounting for fusion tier and sensor dropouts."""
    if sensor_tier == "biometric_acoustic_actigraphy":
        base = 70.0 + 0.25 * max(0.0, min(100.0, epoch_coverage_pct))
        if has_pc_data:
            base += 3.0
        if has_env:
            base += 2.0
        dropout_pen = min(25.0, dropout_gap_count * 3.0 + dropout_minutes * 0.15)
        if pc_dropout_recovered:
            dropout_pen += 4.0
        return max(40, min(100, int(round(base - dropout_pen))))
    if sensor_tier == "symptom_override":
        return 75
    if sensor_tier == "screen_fusion":
        base = 70.0 + (5.0 if has_env else 0.0) - (10.0 if pc_dropout_recovered else 0.0)
        return max(35, min(85, int(round(base))))
    if sensor_tier == "pc_only_unverified":
        base = 42.0 + (5.0 if has_env else 0.0) - (12.0 if pc_dropout_recovered else 0.0)
        return max(20, min(60, int(round(base))))
    return 0


def analyze_sleep_history(
    db: SomnusDB,
    cfg: dict[str, Any],
    days: int = 30,
    now_ts: int | None = None,
) -> dict[str, Any]:
    """Analyze circadian windows across the last `days` nights and build full habit telemetry."""
    now_epoch = int(now_ts if now_ts is not None else datetime.now().timestamp())
    now_dt = datetime.fromtimestamp(now_epoch).astimezone()

    boundary_hour = max(0, min(23, int(cfg.get("day_boundary_hour", 16))))
    min_sleep_min = int(cfg.get("min_sleep_gap_minutes", 180))
    max_untracked_min = int(float(cfg.get("max_untracked_gap_hours", 14.5)) * 60)
    target_sleep_min = float(cfg.get("target_sleep_hours", 8.0)) * 60.0
    target_bed_mod = float(parse_hhmm_to_minutes(str(cfg.get("target_bedtime", "00:30")), 30))
    target_wake_mod = float(parse_hhmm_to_minutes(str(cfg.get("target_wake", "08:30")), 510))

    # Determine current circadian night anchor date
    anchor_today = now_dt.date() if now_dt.hour >= boundary_hour else (now_dt.date() - timedelta(days=1))
    start_date = anchor_today - timedelta(days=max(1, days - 1))

    first_win_ts, _ = _local_window_bounds(start_date, boundary_hour)
    pref_env_dev = str(cfg.get("aranet4_device") or "").strip() or None
    selected_env_device = db.resolve_primary_env_device(pref_env_dev)

    all_events = db.query_events(start_ts=first_win_ts, end_ts=now_epoch + 60)
    if not all_events:
        empty = _empty_analysis(cfg, now_epoch)
        empty["environment"] = _build_environment_overview(db, now_epoch, [], selected_device=selected_env_device)
        return empty

    earliest_event_ts = min(int(e["ts"]) for e in all_events)
    prior_pc_seed = db.get_last_event_before(first_win_ts, source="pc")
    prior_phone_seed = db.get_last_event_before(first_win_ts, source="phone")
    notes_map = db.get_night_notes()
    epoch_map = db.query_minute_epochs(first_win_ts, now_epoch + 60)
    env_rows_all = db.query_env_readings(first_win_ts - 3600, now_epoch + 60)
    env_maps_by_device: dict[str, dict[int, dict[str, Any]]] = {}
    for r in env_rows_all:
        d_name = str(r.get("device_name") or "Aranet4")
        env_maps_by_device.setdefault(d_name, {})[int(r["minute_ts"])] = r
    primary_env_map: dict[int, dict[str, Any]] = (
        env_maps_by_device.get(selected_env_device, {}) if selected_env_device else {}
    )
    ordered_env_devices = [str(d["device_name"]) for d in db.list_env_devices()]

    nights: list[dict[str, Any]] = []
    night_sleep_masks: list[tuple[date, list[int]]] = []

    for offset in range(days):
        nd = start_date + timedelta(days=offset)
        nd_str = nd.isoformat()
        w_start, w_end = _local_window_bounds(nd, boundary_hour)

        if w_end <= earliest_event_ts:
            continue

        in_progress = now_epoch < w_end
        eff_end = min(w_end, now_epoch)
        if eff_end - w_start < 120 * 60:
            continue

        win_events = [e for e in all_events if w_start <= int(e["ts"]) < eff_end]
        prior_pc = db.get_last_event_before(w_start, source="pc") or prior_pc_seed
        prior_phone = db.get_last_event_before(w_start, source="phone") or prior_phone_seed

        tl_diag: dict[str, Any] = {}
        slots, media_labels = _project_window_timeline(
            w_start, eff_end, win_events, prior_pc, prior_phone, epoch_map=epoch_map, diagnostics=tl_diag
        )
        pc_dropout_recovered = bool(tl_diag.get("pc_dropout_recovered", False))
        n_slots = len(slots)

        has_phone_data = any(e["source"] == "phone" and e["kind"] != "phone_pair_test" for e in win_events)
        has_pc_data = any(e["source"] == "pc" for e in win_events)

        # Build 48 half-hour compact ribbon buckets for visual actogram rendering
        ribbon_48: list[str] = []
        for b in range(48):
            m0 = b * 30
            m1 = min(n_slots, m0 + 30)
            if m0 >= n_slots:
                ribbon_48.append("future")
                continue
            chunk = slots[m0:m1]
            ph_cnt = sum(1 for v in chunk if v & PHONE_ACTIVE)
            med_cnt = sum(1 for v in chunk if (v & PC_MEDIA) and not (v & PC_INPUT))
            inp_cnt = sum(1 for v in chunk if v & PC_INPUT)
            if ph_cnt >= 3 and (inp_cnt + med_cnt) >= 3:
                ribbon_48.append("both_active")
            elif ph_cnt >= 2:
                ribbon_48.append("phone_active")
            elif inp_cnt >= 3:
                ribbon_48.append("pc_input")
            elif med_cnt >= 3:
                ribbon_48.append("pc_media")
            else:
                ribbon_48.append("quiet")

        # Identify quiet runs (neither PC input/media nor sustained phone active), starting no earlier than first ever telemetry
        obs_start_slot = 0
        if prior_pc is None and prior_phone is None and earliest_event_ts > w_start:
            obs_start_slot = min(n_slots, max(0, (earliest_event_ts - w_start) // 60))

        active_mask = PC_INPUT | PC_MEDIA | PHONE_ACTIVE
        quiet_runs: list[tuple[int, int]] = []
        run_s: int | None = None
        for m in range(obs_start_slot, n_slots):
            is_quiet = (slots[m] & active_mask) == 0
            if is_quiet and run_s is None:
                run_s = m
            elif not is_quiet and run_s is not None:
                quiet_runs.append((run_s, m))
                run_s = None
        if run_s is not None:
            quiet_runs.append((run_s, n_slots))

        # DST-aware local wall-clock anchor slots
        next_nd = nd + timedelta(days=1)
        morning_bio_end_slot = _slot_for_local_wall(w_start, n_slots, next_nd, 5, 30)
        nocturnal_start_slot = _slot_for_local_wall(w_start, n_slots, nd, 20, 0) if boundary_hour <= 20 else 0
        nocturnal_end_slot = _slot_for_local_wall(w_start, n_slots, next_nd, 12, 30)
        deep_night_start = _slot_for_local_wall(w_start, n_slots, next_nd, 0, 30)
        deep_night_end = _slot_for_local_wall(w_start, n_slots, next_nd, 6, 30)
        morning_cutoff_slot = _slot_for_local_wall(w_start, n_slots, next_nd, 6, 0)
        late_night_slot = _slot_for_local_wall(w_start, n_slots, nd, 22, 30) if boundary_hour <= 22 else 0
        midnight_slot = _slot_for_local_wall(w_start, n_slots, next_nd, 0, 0)

        wake_event_kinds = {"phone_unlock", "phone_alarm", "phone_sleep_end", "pc_wake"}

        def _has_wakeup_event_in_gap(g_start_slot: int, g_end_slot: int) -> bool:
            t0 = w_start + g_start_slot * 60 - 60
            t1 = w_start + g_end_slot * 60 + 60
            return any(e["kind"] in wake_event_kinds and t0 <= int(e["ts"]) <= t1 for e in win_events)

        # Merge micro-interruptions <= 2 min, EXCEPT when a genuine morning unlock/wake (>= 05:30)
        # terminated Night-Only bedside biometric epoch sampling without biometrics resuming later.
        merged_runs: list[tuple[int, int]] = []
        for rs, re_m in quiet_runs:
            if merged_runs and (rs - merged_runs[-1][1]) <= 2:
                prev_rs, prev_re = merged_runs[-1]
                prev_end_had_bio = any((w_start + k * 60) in epoch_map for k in range(max(prev_rs, prev_re - 10), prev_re))
                next_has_any_bio = any((w_start + k * 60) in epoch_map for k in range(rs, re_m))
                morning_sensor_stopped = (
                    prev_end_had_bio
                    and (not next_has_any_bio)
                    and prev_re >= morning_bio_end_slot
                    and _has_wakeup_event_in_gap(prev_re, rs)
                )
                if not morning_sensor_stopped:
                    merged_runs[-1] = (prev_rs, re_m)
                    continue
            merged_runs.append((rs, re_m))

        def _range_has_biometrics(s0: int, s1: int) -> bool:
            return sum(1 for k in range(s0, s1) if (w_start + k * 60) in epoch_map) >= 5

        core_blocks: list[tuple[int, int]] = []
        for rs, re_m in merged_runs:
            dur = re_m - rs
            overlap = min(re_m, nocturnal_end_slot) - max(rs, nocturnal_start_slot)
            min_dur = 45 if (rs >= late_night_slot or _range_has_biometrics(rs, re_m)) else 75
            if dur >= min_dur and overlap >= 40:
                core_blocks.append((rs, re_m))

        # Stitch adjacent overnight sleep blocks separated by mid-sleep WASO <= 75 min,
        # without stitching post-wake morning away-from-desk errands once >=6h sleep has completed past 06:00
        # or once Night-Only bedside phone biometrics permanently shut off on a morning wakeup (>= 05:30).
        # Temporary mid-night biometric dropouts (where biometrics resume in a later block or no wakeup occurred)
        # remain cleanly stitched.
        episodes: list[dict[str, Any]] = []
        for blk_idx, (bs, be) in enumerate(core_blocks):
            if episodes:
                prev = episodes[-1]
                gap = bs - prev["end_slot"]
                accum_net = (prev["end_slot"] - prev["start_slot"]) - prev["waso_min"]
                prev_had_bio = _range_has_biometrics(prev["start_slot"], prev["end_slot"])
                next_has_bio = _range_has_biometrics(bs, be)
                later_block_has_bio = any(
                    _range_has_biometrics(lbs, lbe) for lbs, lbe in core_blocks[blk_idx + 1 :]
                )
                biometric_morning_shutoff = (
                    prev_had_bio
                    and (not next_has_bio)
                    and (not later_block_has_bio)
                    and prev["end_slot"] >= morning_bio_end_slot
                    and _has_wakeup_event_in_gap(prev["end_slot"], bs)
                )
                already_woke_for_day = (
                    (prev["end_slot"] >= morning_cutoff_slot and accum_net >= 360 and gap >= 12)
                    or biometric_morning_shutoff
                )
                if gap <= 75 and not already_woke_for_day:
                    prev["end_slot"] = be
                    prev["waso_min"] += gap
                    prev["awakenings"] += 1
                    prev["segments"].append((bs, be))
                    continue
            episodes.append(
                {
                    "start_slot": bs,
                    "end_slot": be,
                    "waso_min": 0,
                    "awakenings": 0,
                    "segments": [(bs, be)],
                }
            )

        # Pick primary overnight sleep episode: require deep-night overlap (00:30..06:30) when available
        def _deep_overlap(ep: dict[str, Any]) -> int:
            return max(0, min(ep["end_slot"], deep_night_end) - max(ep["start_slot"], deep_night_start))

        valid_eps = [
            ep
            for ep in episodes
            if ((ep["end_slot"] - ep["start_slot"]) - ep["waso_min"]) >= min_sleep_min
            and (_deep_overlap(ep) >= 45 or (in_progress and ep["end_slot"] >= n_slots - 2))
        ]
        primary = max(
            valid_eps,
            key=lambda ep: (_deep_overlap(ep) >= 90, (ep["end_slot"] - ep["start_slot"]) - ep["waso_min"]),
            default=None,
        )

        # Secondary daytime naps (45..210 min outside primary episode, bounded by activity on both sides)
        naps: list[dict[str, Any]] = []
        for rs, re_m in merged_runs:
            dur = re_m - rs
            if not (45 <= dur <= 210):
                continue
            if rs == 0 or re_m >= n_slots:
                continue
            if primary and not (re_m <= primary["start_slot"] - 30 or rs >= primary["end_slot"] + 30):
                continue
            naps.append(
                {
                    "start_ts": w_start + rs * 60,
                    "end_ts": w_start + re_m * 60,
                    "duration_min": dur,
                    "start_hhmm": minutes_to_hhmm(epoch_to_minute_of_day(w_start + rs * 60)),
                    "end_hhmm": minutes_to_hhmm(epoch_to_minute_of_day(w_start + re_m * 60)),
                }
            )

        note_entry = notes_map.get(nd_str, {"quality_rating": None, "manual_sleep_minutes": None, "tags": [], "notes": ""})

        # Determine night status
        if primary is None:
            nights.append(
                {
                    "night_date": nd_str,
                    "weekday": nd.strftime("%a"),
                    "is_weekend": nd.weekday() in (4, 5),  # Fri night & Sat night
                    "status": "in_progress" if in_progress else "no_sleep_detected",
                    "confidence": "pending" if in_progress else "low",
                    "confidence_score": 0,
                    "sensor_tier": "pending",
                    "sensor_health": {
                        "confidence_score": 0,
                        "epoch_coverage_pct": 0.0,
                        "dropout_minutes": 0,
                        "dropout_gap_count": 0,
                        "max_dropout_gap_min": 0,
                        "env_coverage_pct": 0.0,
                        "pc_dropout_recovered": pc_dropout_recovered,
                    },
                    "sources_used": (["pc"] if has_pc_data else []) + (["phone"] if has_phone_data else []),
                    "sleep_start_ts": None,
                    "wake_ts": None,
                    "sleep_start_hhmm": "--:--",
                    "wake_hhmm": "--:--",
                    "sleep_start_mod": None,
                    "wake_mod": None,
                    "midpoint_mod": None,
                    "midpoint_hhmm": "--:--",
                    "midpoint_deviation_min": None,
                    "window_minutes": None,
                    "net_sleep_minutes": None,
                    "sleep_efficiency_pct": None,
                    "waso_minutes": 0,
                    "awakenings": 0,
                    "glances": 0,
                    "post_pc_phone_minutes": 0,
                    "morning_phone_linger_minutes": 0,
                    "bedtime_trigger": "none",
                    "last_media_app": "",
                    "late_pc_minutes": 0,
                    "naps": naps,
                    "score": None,
                    "ribbon_48": ribbon_48,
                    "granular": None,
                    "environment": {"has_env": False, "samples": 0},
                    "note": note_entry,
                }
            )
            continue

        s_slot = primary["start_slot"]
        e_slot = primary["end_slot"]
        window_min = e_slot - s_slot
        waso_min = primary["waso_min"]
        awk_count = primary["awakenings"]

        gran = _classify_night_granular(
            w_start=w_start,
            n_slots=n_slots,
            s_slot=s_slot,
            e_slot=e_slot,
            slots=slots,
            epoch_map=epoch_map,
            note_entry=note_entry,
        )
        raw_stage_by_slot = gran.pop("raw_stage_by_slot")
        h_start_slot = int(gran.pop("hypno_start_slot", 0))
        # Isolate each night strictly to a single Aranet4 sensor (never interleave two rooms).
        night_env_map = primary_env_map
        if pref_env_dev is None:
            win_t0 = w_start + s_slot * 60 - 360
            win_t1 = w_start + e_slot * 60 + 360
            has_primary_in_win = any(win_t0 <= mts <= win_t1 for mts in night_env_map)
            if not has_primary_in_win:
                for cand_dev in ordered_env_devices:
                    cand_map = env_maps_by_device.get(cand_dev, {})
                    if any(win_t0 <= mts <= win_t1 for mts in cand_map):
                        night_env_map = cand_map
                        break
        night_env = _summarize_night_environment(
            w_start=w_start,
            s_slot=s_slot,
            e_slot=e_slot,
            env_map=night_env_map,
            hypno_bins=gran["hypnogram_5m"],
            h_start=h_start_slot,
            n_slots=n_slots,
        )

        if gran["has_biometrics"]:
            # Incorporate real bedside cough & high-motion disruptions into WASO
            waso_min = max(waso_min, int(gran["biometric_disrupted_minutes"]))
            awk_count = max(awk_count, len(gran["cough_bouts"]))

        net_sleep_min = max(0, window_min - waso_min)

        # Apply explicit user ground-truth sleep duration override (e.g. flu/coughing night before sensor install)
        manual_override_min = note_entry.get("manual_sleep_minutes")
        if manual_override_min is not None:
            net_sleep_min = max(0, min(window_min, int(manual_override_min)))
            waso_min = max(waso_min, window_min - net_sleep_min)

        efficiency_pct = round(100.0 * net_sleep_min / max(1, window_min), 1)

        # Upgrade 48-slot ribbon inside [s_slot, e_slot) with granular biometric/cough/unverified stages
        for b in range(48):
            m0 = b * 30
            m1 = min(n_slots, m0 + 30)
            if m0 >= n_slots or m1 <= s_slot or m0 >= e_slot:
                continue
            ov_s = max(m0, s_slot)
            ov_e = min(m1, e_slot)
            if ov_e - ov_s < 10:
                continue
            chunk_st = raw_stage_by_slot[ov_s:ov_e]
            if chunk_st.count("awake_cough") >= 2:
                ribbon_48[b] = "awake_cough"
            elif chunk_st.count("awake_device") >= 5:
                ribbon_48[b] = "phone_active" if has_phone_data else "pc_input"
            elif chunk_st.count("restless") >= 5:
                ribbon_48[b] = "restless"
            elif chunk_st.count("deep_stillness") >= 10:
                ribbon_48[b] = "deep_stillness"
            elif chunk_st.count("light_sleep") >= 8:
                ribbon_48[b] = "light_sleep"
            elif gran["has_symptom_override"]:
                ribbon_48[b] = "symptom_disrupted"
            else:
                ribbon_48[b] = "unverified_quiet"

        # If night is still currently asleep right up to `now_epoch`, keep status = in_progress
        currently_sleeping = in_progress and (e_slot >= n_slots - 2)
        untracked_away = (not has_phone_data) and (net_sleep_min > max_untracked_min or s_slot == 0)

        if currently_sleeping:
            status = "sleeping_now"
        elif untracked_away:
            status = "away_untracked"
        else:
            status = "complete"

        sleep_start_ts = w_start + s_slot * 60
        wake_ts = w_start + e_slot * 60
        sleep_mod = epoch_to_minute_of_day(sleep_start_ts)
        wake_mod = epoch_to_minute_of_day(wake_ts)
        mid_ts = sleep_start_ts + (window_min * 30)
        mid_mod = epoch_to_minute_of_day(mid_ts)

        # Pre-sleep attribution: look back from s_slot
        last_pc_slot: int | None = None
        last_pc_was_media = False
        last_media_app = ""
        last_phone_slot: int | None = None
        for m in range(s_slot - 1, -1, -1):
            if last_pc_slot is None and (slots[m] & (PC_INPUT | PC_MEDIA)):
                last_pc_slot = m
                if (slots[m] & PC_MEDIA) and not (slots[m] & PC_INPUT):
                    last_pc_was_media = True
                if media_labels[m]:
                    last_media_app = media_labels[m]
            if last_phone_slot is None and (slots[m] & PHONE_ACTIVE):
                last_phone_slot = m
            if last_pc_slot is not None and last_phone_slot is not None:
                break

        # Look slightly earlier (within 30m before PC sleep) for media app attribution
        if not last_media_app and last_pc_slot is not None:
            for m in range(last_pc_slot, max(-1, last_pc_slot - 30), -1):
                if media_labels[m]:
                    last_media_app = media_labels[m]
                    break

        post_pc_phone_min = 0
        if last_phone_slot is not None and last_pc_slot is not None and last_phone_slot > last_pc_slot:
            post_pc_phone_min = last_phone_slot - last_pc_slot

        if last_phone_slot is not None and (last_pc_slot is None or last_phone_slot > last_pc_slot + 3):
            bedtime_trigger = "phone"
        elif last_pc_was_media or last_media_app:
            bedtime_trigger = f"pc_media:{last_media_app or 'Media'}"
        else:
            bedtime_trigger = "pc_input"

        # Morning phone linger before first PC wake
        first_phone_wake_slot: int | None = None
        first_pc_wake_slot: int | None = None
        for m in range(e_slot, min(n_slots, e_slot + 240)):
            if first_phone_wake_slot is None and (slots[m] & PHONE_ACTIVE):
                first_phone_wake_slot = m
            if first_pc_wake_slot is None and (slots[m] & (PC_INPUT | PC_MEDIA)):
                first_pc_wake_slot = m
            if first_phone_wake_slot is not None and first_pc_wake_slot is not None:
                break

        morning_linger_min = 0
        if (
            first_phone_wake_slot is not None
            and first_pc_wake_slot is not None
            and first_pc_wake_slot > first_phone_wake_slot
        ):
            morning_linger_min = first_pc_wake_slot - first_phone_wake_slot

        # Count nocturnal micro-glances inside [s_slot, e_slot)
        glances = sum(1 for m in range(s_slot, e_slot) if (slots[m] & PHONE_GLANCE) and not (slots[m] & active_mask))

        # Late-night screen minutes between 00:00 and sleep_start (if sleep_start > midnight)
        late_screen_min = 0
        if s_slot > midnight_slot:
            late_screen_min = sum(
                1 for m in range(midnight_slot, s_slot) if (slots[m] & (PC_INPUT | PC_MEDIA | PHONE_ACTIVE))
            )

        if gran["has_biometrics"]:
            sensor_tier = "biometric_acoustic_actigraphy"
            confidence = "high"
        elif gran["has_symptom_override"]:
            sensor_tier = "symptom_override"
            confidence = "manual_override"
        elif has_pc_data and has_phone_data:
            sensor_tier = "screen_fusion"
            confidence = "medium"
        else:
            sensor_tier = "pc_only_unverified"
            confidence = "low_pc_only"

        conf_score = _compute_confidence_score(
            sensor_tier=sensor_tier,
            has_pc_data=has_pc_data,
            has_env=bool(night_env.get("has_env")),
            epoch_coverage_pct=float(gran.get("epoch_coverage_pct", 0.0)),
            dropout_minutes=int(gran.get("dropout_minutes", 0)),
            dropout_gap_count=int(gran.get("dropout_gap_count", 0)),
            pc_dropout_recovered=pc_dropout_recovered,
        )
        sensor_health = {
            "confidence_score": conf_score,
            "epoch_coverage_pct": float(gran.get("epoch_coverage_pct", 0.0)),
            "dropout_minutes": int(gran.get("dropout_minutes", 0)),
            "dropout_gap_count": int(gran.get("dropout_gap_count", 0)),
            "max_dropout_gap_min": int(gran.get("max_dropout_gap_min", 0)),
            "env_coverage_pct": float(night_env.get("env_coverage_pct", 0.0)),
            "pc_dropout_recovered": pc_dropout_recovered,
        }

        if status == "complete":
            mask_1440 = [0] * 1440
            for m in range(s_slot, e_slot):
                if raw_stage_by_slot[m] not in ("awake_device", "awake_cough"):
                    mod_m = int(round(epoch_to_minute_of_day(w_start + m * 60))) % 1440
                    circ_idx = (mod_m - boundary_hour * 60) % 1440
                    mask_1440[circ_idx] = 1
            night_sleep_masks.append((nd, mask_1440))

        sources_list = (["pc"] if has_pc_data else []) + (["phone"] if has_phone_data else [])
        if gran["has_biometrics"]:
            sources_list.append("actigraphy+cough")
        if night_env.get("has_env"):
            sources_list.append("aranet4")

        nights.append(
            {
                "night_date": nd_str,
                "weekday": nd.strftime("%a"),
                "is_weekend": nd.weekday() in (4, 5),
                "status": status,
                "confidence": confidence,
                "confidence_score": conf_score,
                "sensor_tier": sensor_tier,
                "sensor_health": sensor_health,
                "sources_used": sources_list,
                "sleep_start_ts": sleep_start_ts,
                "wake_ts": wake_ts,
                "sleep_start_hhmm": minutes_to_hhmm(sleep_mod),
                "wake_hhmm": minutes_to_hhmm(wake_mod),
                "sleep_start_mod": round(sleep_mod, 1),
                "wake_mod": round(wake_mod, 1),
                "midpoint_mod": round(mid_mod, 1),
                "midpoint_hhmm": minutes_to_hhmm(mid_mod),
                "midpoint_deviation_min": None,
                "window_minutes": window_min,
                "net_sleep_minutes": net_sleep_min,
                "sleep_efficiency_pct": efficiency_pct,
                "waso_minutes": waso_min,
                "awakenings": awk_count,
                "glances": glances,
                "post_pc_phone_minutes": post_pc_phone_min,
                "morning_phone_linger_minutes": morning_linger_min,
                "bedtime_trigger": bedtime_trigger,
                "last_media_app": last_media_app,
                "late_pc_minutes": late_screen_min,
                "naps": naps,
                "score": None,  # Populated once circular mean midpoint is computed
                "ribbon_48": ribbon_48,
                "granular": gran,
                "environment": night_env,
                "note": note_entry,
            }
        )

    complete_nights = [n for n in nights if n["status"] == "complete" and n["net_sleep_minutes"] is not None]

    # Compute overall midpoint circular mean so individual nights get midpoint regularity deviation
    midpoints = [float(n["midpoint_mod"]) for n in complete_nights if n["midpoint_mod"] is not None]
    mean_mid_mod, sd_mid_mod = circular_stats_minutes(midpoints)

    for n in complete_nights:
        signed_mid_dev = circular_diff_minutes(float(n["midpoint_mod"]), mean_mid_mod) if mean_mid_mod is not None else 0.0
        n["midpoint_deviation_min"] = round(signed_mid_dev, 1)
        mid_dev = abs(signed_mid_dev)
        n["score"] = _compute_sleep_score(
            net_sleep_min=int(n["net_sleep_minutes"]),
            target_sleep_min=target_sleep_min,
            waso_min=int(n["waso_minutes"]),
            awakenings=int(n["awakenings"]),
            sleep_start_mod=float(n["sleep_start_mod"]),
            target_bedtime_mod=target_bed_mod,
            post_pc_phone_min=int(n["post_pc_phone_minutes"]),
            midpoint_deviation_min=mid_dev,
        )

    sri_metrics = compute_sleep_regularity_index(night_sleep_masks)
    summary = _build_summary_metrics(
        complete_nights, nights, target_sleep_min, target_bed_mod, target_wake_mod, sri_metrics=sri_metrics
    )
    env_overview = _build_environment_overview(db, now_epoch, complete_nights, selected_device=selected_env_device)
    insights = _generate_habit_insights(summary, complete_nights, nights, db, env_overview)

    return {
        "generated_at": now_epoch,
        "generated_iso": now_dt.isoformat(timespec="seconds"),
        "config": {
            "target_sleep_hours": cfg.get("target_sleep_hours", 8.0),
            "target_bedtime": cfg.get("target_bedtime", "00:30"),
            "target_wake": cfg.get("target_wake", "08:30"),
            "day_boundary_hour": boundary_hour,
            "aranet4_device": cfg.get("aranet4_device", ""),
        },
        "summary": summary,
        "environment": env_overview,
        "insights": insights,
        "nights": nights,
    }


def _empty_analysis(cfg: dict[str, Any], now_epoch: int) -> dict[str, Any]:
    return {
        "generated_at": now_epoch,
        "generated_iso": datetime.fromtimestamp(now_epoch).astimezone().isoformat(timespec="seconds"),
        "config": {
            "target_sleep_hours": cfg.get("target_sleep_hours", 8.0),
            "target_bedtime": cfg.get("target_bedtime", "00:30"),
            "target_wake": cfg.get("target_wake", "08:30"),
            "day_boundary_hour": int(cfg.get("day_boundary_hour", 16)),
        },
        "summary": {
            "completed_nights_count": 0,
            "avg_sleep_minutes": None,
            "avg_sleep_hhmm": "--",
            "avg_sleep_7d_minutes": None,
            "avg_bedtime_hhmm": "--:--",
            "bedtime_sd_minutes": None,
            "avg_wake_hhmm": "--:--",
            "wake_sd_minutes": None,
            "avg_midpoint_hhmm": "--:--",
            "social_jetlag_minutes": None,
            "sleep_debt_7d_hours": 0.0,
            "sleep_debt_14d_hours": 0.0,
            "avg_score": None,
            "avg_score_7d": None,
            "consistency_index": None,
            "sleep_regularity_index": None,
            "sleep_regularity_index_7d": None,
            "sri_pairs_count": 0,
            "sri_grade": "Insufficient Data",
            "midpoint_drift_min_per_night": None,
            "midpoint_drift_direction": "INSUFFICIENT_DATA",
            "midpoint_drift": {
                "slope_min_per_night": None,
                "slope_7d_min_per_night": None,
                "total_shift_min": None,
                "recent_vs_prior_min": None,
                "direction": "INSUFFICIENT_DATA",
                "nights_analyzed": 0,
            },
            "confidence_analytics": {
                "avg_confidence_score": None,
                "avg_confidence_score_7d": None,
                "tier_counts": {"high": 0, "manual_override": 0, "medium": 0, "low_pc_only": 0},
                "biometric_nights_count": 0,
                "avg_biometric_coverage_pct": None,
                "total_dropout_minutes": 0,
                "dropout_affected_nights": 0,
                "pc_dropout_recovered_nights": 0,
                "env_fused_nights": 0,
            },
            "late_media_nights_pct": 0,
            "post_midnight_bed_pct": 0,
            "avg_post_pc_phone_minutes": 0,
            "phone_fused_nights": 0,
            "weekday_breakdown": [],
        },
        "environment": {"total_readings": 0, "latest": None, "env_fused_nights": 0, "series_72h": [], "correlations": {}},
        "insights": ["No telemetry events recorded yet. Run `somnus-fuse backfill` or pair your Android phone."],
        "nights": [],
    }


def _build_summary_metrics(
    complete: list[dict[str, Any]],
    all_nights: list[dict[str, Any]],
    target_sleep_min: float,
    target_bed_mod: float,
    target_wake_mod: float,
    sri_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not complete:
        return _empty_analysis({}, int(datetime.now().timestamp()))["summary"]

    recent_7 = complete[-7:]
    recent_14 = complete[-14:]

    durations = [int(n["net_sleep_minutes"]) for n in complete]
    dur_7 = [int(n["net_sleep_minutes"]) for n in recent_7]
    avg_dur = round(statistics.mean(durations), 1)
    avg_dur_7 = round(statistics.mean(dur_7), 1) if dur_7 else None

    bed_mods = [float(n["sleep_start_mod"]) for n in complete if n["sleep_start_mod"] is not None]
    wake_mods = [float(n["wake_mod"]) for n in complete if n["wake_mod"] is not None]
    mid_mods = [float(n["midpoint_mod"]) for n in complete if n["midpoint_mod"] is not None]

    mean_bed, sd_bed = circular_stats_minutes(bed_mods)
    mean_wake, sd_wake = circular_stats_minutes(wake_mods)
    mean_mid, sd_mid = circular_stats_minutes(mid_mods)

    # Social jetlag: difference between weekend (Fri/Sat night) and weekday sleep midpoint
    wkend_mids = [float(n["midpoint_mod"]) for n in complete if n["is_weekend"] and n["midpoint_mod"] is not None]
    wkday_mids = [float(n["midpoint_mod"]) for n in complete if not n["is_weekend"] and n["midpoint_mod"] is not None]
    social_jetlag: float | None = None
    if wkend_mids and wkday_mids:
        m_we, _ = circular_stats_minutes(wkend_mids)
        m_wd, _ = circular_stats_minutes(wkday_mids)
        if m_we is not None and m_wd is not None:
            social_jetlag = round(circular_diff_minutes(m_we, m_wd), 1)

    # Rolling sleep debt (positive = deficit hours owed; 0.0 floor if net surplus)
    debt_7_min = sum(target_sleep_min - int(n["net_sleep_minutes"]) for n in recent_7)
    debt_14_min = sum(target_sleep_min - int(n["net_sleep_minutes"]) for n in recent_14)

    scores = [int(n["score"]["total"]) for n in complete if n.get("score")]
    scores_7 = [int(n["score"]["total"]) for n in recent_7 if n.get("score")]

    # Consistency index (0..100 from midpoint circular SD; 0m SD = 100, >=150m SD = 25)
    consistency_idx = round(max(15.0, min(100.0, 100.0 - (sd_mid or 0.0) * 0.45)))

    sri_info = sri_metrics or {
        "sri": None,
        "sri_7d": None,
        "pairs_count": 0,
        "pairs_7d_count": 0,
        "grade": "Insufficient Data",
    }
    drift_info = compute_midpoint_drift(complete)

    # Multi-night telemetry confidence & sensor-dropout analytics
    conf_scores = [int(n.get("confidence_score") or 0) for n in complete]
    conf_scores_7 = [int(n.get("confidence_score") or 0) for n in recent_7]
    tier_counts = {"high": 0, "manual_override": 0, "medium": 0, "low_pc_only": 0}
    bio_covs: list[float] = []
    total_dropout_min = 0
    dropout_affected = 0
    pc_dropout_recovered_cnt = 0
    env_fused_cnt = 0
    for n in complete:
        c_key = str(n.get("confidence") or "low_pc_only")
        if c_key in tier_counts:
            tier_counts[c_key] += 1
        sh = n.get("sensor_health") or {}
        gr = n.get("granular") or {}
        if gr.get("has_biometrics"):
            bio_covs.append(float(gr.get("epoch_coverage_pct") or 0.0))
        dm = int(sh.get("dropout_minutes") or 0)
        if dm > 0:
            total_dropout_min += dm
        if int(sh.get("dropout_gap_count") or 0) > 0:
            dropout_affected += 1
        if sh.get("pc_dropout_recovered"):
            pc_dropout_recovered_cnt += 1
        if (n.get("environment") or {}).get("has_env"):
            env_fused_cnt += 1

    confidence_analytics = {
        "avg_confidence_score": round(statistics.mean(conf_scores), 1) if conf_scores else None,
        "avg_confidence_score_7d": round(statistics.mean(conf_scores_7), 1) if conf_scores_7 else None,
        "tier_counts": tier_counts,
        "biometric_nights_count": len(bio_covs),
        "avg_biometric_coverage_pct": round(statistics.mean(bio_covs), 1) if bio_covs else None,
        "total_dropout_minutes": total_dropout_min,
        "dropout_affected_nights": dropout_affected,
        "pc_dropout_recovered_nights": pc_dropout_recovered_cnt,
        "env_fused_nights": env_fused_cnt,
    }

    late_media_cnt = sum(1 for n in complete if str(n.get("bedtime_trigger", "")).startswith("pc_media:"))
    # Post-midnight bedtime: sleep_start_mod in [00:15 .. 11:00) -> [15 .. 660)
    post_mid_cnt = sum(1 for n in complete if n["sleep_start_mod"] is not None and 15 <= float(n["sleep_start_mod"]) < 660)

    phone_nights = [n for n in complete if "phone" in n.get("sources_used", [])]
    avg_post_pc_phone = (
        round(statistics.mean(int(n["post_pc_phone_minutes"]) for n in phone_nights), 1) if phone_nights else 0.0
    )

    best_night = max(complete, key=lambda n: int(n["score"]["total"]) if n.get("score") else 0)
    worst_night = min(complete, key=lambda n: int(n["score"]["total"]) if n.get("score") else 100)

    # Weekday breakdown (Mon..Sun)
    wd_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    wd_rows: list[dict[str, Any]] = []
    for wd in wd_order:
        bucket = [n for n in complete if n["weekday"] == wd]
        if not bucket:
            wd_rows.append({"weekday": wd, "count": 0, "avg_sleep_minutes": None, "avg_bedtime_hhmm": "--:--", "avg_score": None})
            continue
        b_bed, _ = circular_stats_minutes([float(x["sleep_start_mod"]) for x in bucket])
        wd_rows.append(
            {
                "weekday": wd,
                "count": len(bucket),
                "avg_sleep_minutes": round(statistics.mean(int(x["net_sleep_minutes"]) for x in bucket), 1),
                "avg_bedtime_hhmm": minutes_to_hhmm(b_bed),
                "avg_score": round(statistics.mean(int(x["score"]["total"]) for x in bucket if x.get("score"))),
            }
        )

    return {
        "completed_nights_count": len(complete),
        "total_windows_count": len(all_nights),
        "avg_sleep_minutes": avg_dur,
        "avg_sleep_hhmm": format_duration(avg_dur),
        "avg_sleep_7d_minutes": avg_dur_7,
        "avg_sleep_7d_hhmm": format_duration(avg_dur_7),
        "avg_bedtime_mod": mean_bed,
        "avg_bedtime_hhmm": minutes_to_hhmm(mean_bed),
        "bedtime_sd_minutes": sd_bed,
        "avg_wake_mod": mean_wake,
        "avg_wake_hhmm": minutes_to_hhmm(mean_wake),
        "wake_sd_minutes": sd_wake,
        "avg_midpoint_mod": mean_mid,
        "avg_midpoint_hhmm": minutes_to_hhmm(mean_mid),
        "midpoint_sd_minutes": sd_mid,
        "social_jetlag_minutes": social_jetlag,
        "sleep_debt_7d_hours": round(max(0.0, debt_7_min / 60.0), 2),
        "net_balance_7d_hours": round(-debt_7_min / 60.0, 2),
        "sleep_debt_14d_hours": round(max(0.0, debt_14_min / 60.0), 2),
        "avg_score": round(statistics.mean(scores)) if scores else None,
        "avg_score_7d": round(statistics.mean(scores_7)) if scores_7 else None,
        "consistency_index": consistency_idx,
        "sleep_regularity_index": sri_info["sri"],
        "sleep_regularity_index_7d": sri_info["sri_7d"],
        "sri_pairs_count": sri_info["pairs_count"],
        "sri_grade": sri_info["grade"],
        "midpoint_drift_min_per_night": drift_info["slope_min_per_night"],
        "midpoint_drift_direction": drift_info["direction"],
        "midpoint_drift": drift_info,
        "confidence_analytics": confidence_analytics,
        "late_media_nights_pct": round(100.0 * late_media_cnt / len(complete)),
        "post_midnight_bed_pct": round(100.0 * post_mid_cnt / len(complete)),
        "avg_post_pc_phone_minutes": avg_post_pc_phone,
        "phone_fused_nights": len(phone_nights),
        "best_night": {"date": best_night["night_date"], "score": best_night["score"]["total"], "sleep": format_duration(best_night["net_sleep_minutes"])},
        "worst_night": {"date": worst_night["night_date"], "score": worst_night["score"]["total"], "sleep": format_duration(worst_night["net_sleep_minutes"])},
        "weekday_breakdown": wd_rows,
    }


def _generate_habit_insights(
    summary: dict[str, Any],
    complete: list[dict[str, Any]],
    all_nights: list[dict[str, Any]],
    db: SomnusDB,
    env_overview: dict[str, Any] | None = None,
) -> list[str]:
    insights: list[str] = []
    if not complete:
        return ["Collecting initial telemetry — complete at least one overnight cycle to unlock circadian habit insights."]

    avg_7 = summary.get("avg_sleep_7d_minutes") or summary.get("avg_sleep_minutes") or 0
    debt_7 = summary.get("sleep_debt_7d_hours", 0.0)
    if debt_7 >= 3.5:
        insights.append(
            f"Rolling 7-night sleep debt is {debt_7:.1f}h (7-day average {format_duration(avg_7)} vs target). "
            "Advancing lights-out by 35–45 minutes over the next 4 nights clears most of this deficit without oversleeping wake anchors."
        )
    elif debt_7 <= 0.8:
        insights.append(
            f"Duration target is well met: 7-night average is {format_duration(avg_7)} with minimal sleep debt ({debt_7:.1f}h)."
        )

    bed_sd = summary.get("bedtime_sd_minutes") or 0.0
    wake_sd = summary.get("wake_sd_minutes") or 0.0
    if bed_sd >= 75:
        insights.append(
            f"High bedtime variability (±{int(round(bed_sd))}m circular SD around {summary['avg_bedtime_hhmm']}). "
            "Locking morning wake within a ±30m window stabilizes circadian phase faster than forcing early bedtimes."
        )
    elif bed_sd <= 40:
        insights.append(
            f"Strong bedtime regularity: sleep onset clusters tightly around {summary['avg_bedtime_hhmm']} (±{int(round(bed_sd))}m)."
        )

    jetlag = summary.get("social_jetlag_minutes")
    if jetlag is not None and abs(jetlag) >= 60:
        direction = "later" if jetlag > 0 else "earlier"
        insights.append(
            f"Social jetlag detected: weekend sleep midpoint shifts {abs(int(round(jetlag)))}m {direction} than weeknights, "
            "creating Monday circadian drag."
        )

    sri_val = summary.get("sleep_regularity_index")
    if sri_val is not None:
        if sri_val >= 82.0:
            insights.append(
                f"High Sleep Regularity Index (SRI {sri_val:.1f}/100, {summary.get('sri_grade')}) across "
                f"{summary.get('sri_pairs_count', 0)} consecutive night pairs — strong day-to-day circadian phase locking."
            )
        elif sri_val < 65.0:
            insights.append(
                f"Low Sleep Regularity Index (SRI {sri_val:.1f}/100, {summary.get('sri_grade')}) across "
                f"{summary.get('sri_pairs_count', 0)} consecutive night pairs — sleep/wake epochs vary substantially from one 24h cycle to the next."
            )

    drift_info = summary.get("midpoint_drift") or {}
    drift_slope = drift_info.get("slope_min_per_night")
    drift_dir = drift_info.get("direction")
    if drift_slope is not None and drift_dir in ("DELAYING", "ADVANCING") and abs(drift_slope) >= 6.0:
        verb = "drifting later" if drift_dir == "DELAYING" else "advancing earlier"
        total_sh = drift_info.get("total_shift_min")
        shift_note = f" ({total_sh:+.0f}m cumulative)" if total_sh is not None else ""
        insights.append(
            f"Circadian phase drift: sleep midpoint is {verb} at {drift_slope:+.1f}m/night{shift_note} over "
            f"{drift_info.get('nights_analyzed', 0)} nights."
        )

    conf_an = summary.get("confidence_analytics") or {}
    if conf_an.get("dropout_affected_nights", 0) > 0:
        insights.append(
            f"Sensor dropout telemetry: {conf_an['dropout_affected_nights']} biometric night(s) had temporary epoch gaps "
            f"({conf_an['total_dropout_minutes']}m total, avg coverage {conf_an.get('avg_biometric_coverage_pct', '--')}%) — "
            "verify Unrestricted Battery is enabled for Somnus Fuse on Android."
        )

    media_pct = summary.get("late_media_nights_pct", 0)
    if media_pct >= 25:
        # Find top late-night media app
        apps: dict[str, int] = {}
        for n in complete:
            app = n.get("last_media_app") or ""
            if app:
                apps[app] = apps.get(app, 0) + 1
        top_app = max(apps, key=apps.get) if apps else "media playback"
        insights.append(
            f"{media_pct}% of tracked nights had active PC media ({top_app}) right before sleep onset. "
            "Enabling a scheduled playback cutoff or sleep timer prevents passive late-night drift."
        )

    phone_paired = bool(db.get_meta("phone_paired_at"))
    if not phone_paired:
        # Highlight tonight's exact example if PC displays are currently asleep!
        insights.append(
            "PC telemetry is backfilled & live, while Android phone telemetry is not yet paired — post-PC in-bed phone scrolling "
            "and pre-desk morning phone wakeups will fuse automatically once you complete the 60-second /setup Android webhook link."
        )
    elif summary.get("avg_post_pc_phone_minutes", 0) >= 25:
        insights.append(
            f"In-bed phone hand-off gap averages +{int(round(summary['avg_post_pc_phone_minutes']))}m of phone screen activity "
            "after your PC displays enter deep sleep."
        )

    if env_overview:
        latest = env_overview.get("latest")
        if latest:
            co2 = int(latest["co2_ppm"])
            tf = float(latest["temp_f"])
            tc = float(latest["temp_c"])
            rh = int(latest["humidity_pct"])
            env_notes: list[str] = []
            if rh < 40:
                env_notes.append(
                    f"relative humidity is dry at {rh}% (target 40–55% RH — dry winter air irritates inflamed airways and worsens nocturnal coughing)"
                )
            if tf > 69.5:
                env_notes.append(f"room temp is {tf:.1f}°F/{tc:.1f}°C (optimal deep-sleep thermal zone is 63–68.5°F / 17.5–20°C)")
            if co2 >= 1000:
                env_notes.append(f"CO2 is elevated at {co2} ppm (cracking a bedroom door/window keeps overnight CO2 under 800–1000 ppm)")
            if env_notes:
                insights.append(f"Aranet4 microclimate ({latest.get('device_name', 'Aranet4')}): " + "; ".join(env_notes) + ".")
            else:
                insights.append(
                    f"Aranet4 microclimate is right in the sleep sweet spot: {co2} ppm CO2, {tf:.1f}°F ({tc:.1f}°C), and {rh}% RH."
                )

    return insights


def render_markdown_report(analysis: dict[str, Any]) -> str:
    """Render a clean, portable Markdown sleep habits report."""
    s = analysis["summary"]
    cfg = analysis["config"]
    lines: list[str] = [
        "# Somnus Fuse — Sleep Habits & Circadian Telemetry Report",
        "",
        f"- **Generated:** `{analysis['generated_iso']}`",
        f"- **Tracked Completed Nights:** `{s['completed_nights_count']}` (Phone-fused: `{s['phone_fused_nights']}`)",
        f"- **Target Schedule:** `{cfg['target_sleep_hours']}h` (`{cfg['target_bedtime']}` → `{cfg['target_wake']}`)",
        "",
        "## Executive KPI Summary",
        "",
        "| Metric | All Tracked | Last 7 Nights | Notes |",
        "| :--- | :--- | :--- | :--- |",
        f"| **Average Net Sleep** | **{s.get('avg_sleep_hhmm', '--')}** | **{s.get('avg_sleep_7d_hhmm', '--')}** | Target `{cfg['target_sleep_hours']}h` |",
        f"| **Sleep Habit Score** | **{s.get('avg_score', '--')}/100** | **{s.get('avg_score_7d', '--')}/100** | Duration + Regularity + Continuity + Hygiene |",
        f"| **Mean Bedtime** | `{s.get('avg_bedtime_hhmm', '--:--')}` | — | Circular SD `±{int(round(s['bedtime_sd_minutes'])) if s.get('bedtime_sd_minutes') is not None else '--'}m` |",
        f"| **Mean Wake Time** | `{s.get('avg_wake_hhmm', '--:--')}` | — | Circular SD `±{int(round(s['wake_sd_minutes'])) if s.get('wake_sd_minutes') is not None else '--'}m` |",
        f"| **Circadian Midpoint** | `{s.get('avg_midpoint_hhmm', '--:--')}` | — | Consistency Index `{s.get('consistency_index', '--')}/100` |",
        f"| **Sleep Regularity (SRI)** | `{s['sleep_regularity_index']:.1f}/100` ({s.get('sri_grade', '--')}) | `{s['sleep_regularity_index_7d']:.1f}/100` | 24h epoch-match regularity (`{s.get('sri_pairs_count', 0)}` consecutive pairs) |"
        if s.get("sleep_regularity_index") is not None and s.get("sleep_regularity_index_7d") is not None
        else (
            f"| **Sleep Regularity (SRI)** | `{s['sleep_regularity_index']:.1f}/100` ({s.get('sri_grade', '--')}) | — | 24h epoch-match regularity (`{s.get('sri_pairs_count', 0)}` consecutive pairs) |"
            if s.get("sleep_regularity_index") is not None
            else "| **Sleep Regularity (SRI)** | `--` | — | Requires >=2 consecutive completed nights |"
        ),
        f"| **Midpoint Phase Drift** | `{(s.get('midpoint_drift') or {}).get('slope_min_per_night'):+.1f}m/night` ({s.get('midpoint_drift_direction', '--')}) | `{(s.get('midpoint_drift') or {}).get('slope_7d_min_per_night'):+.1f}m/night` | Circular-unwrapped trajectory |"
        if (s.get("midpoint_drift") or {}).get("slope_min_per_night") is not None and (s.get("midpoint_drift") or {}).get("slope_7d_min_per_night") is not None
        else (
            f"| **Midpoint Phase Drift** | `{(s.get('midpoint_drift') or {}).get('slope_min_per_night'):+.1f}m/night` ({s.get('midpoint_drift_direction', '--')}) | — | Circular-unwrapped trajectory |"
            if (s.get("midpoint_drift") or {}).get("slope_min_per_night") is not None
            else "| **Midpoint Phase Drift** | `--` | — | Requires >=3 completed nights |"
        ),
        f"| **Telemetry Confidence** | `{(s.get('confidence_analytics') or {}).get('avg_confidence_score', '--')}/100` | `{(s.get('confidence_analytics') or {}).get('avg_confidence_score_7d', '--')}/100` | Biometric: `{(s.get('confidence_analytics') or {}).get('biometric_nights_count', 0)}` nights, dropouts: `{(s.get('confidence_analytics') or {}).get('dropout_affected_nights', 0)}` |",
        f"| **Rolling Sleep Debt** | `{s.get('sleep_debt_14d_hours', 0):.1f}h` (14d) | `{s.get('sleep_debt_7d_hours', 0):.1f}h` (7d) | Cumulative deficit vs target |",
        f"| **Social Jetlag** | `{int(round(s['social_jetlag_minutes'])) if s.get('social_jetlag_minutes') is not None else 0:+d}m` | — | Weekend vs Weekday midpoint shift |",
        f"| **Late-Night PC Media** | `{s.get('late_media_nights_pct', 0)}%` of nights | — | Active video/audio immediately pre-sleep |",
        "",
        "## Personalized Circadian & Habit Diagnostics",
        "",
    ]
    for item in analysis.get("insights", []):
        lines.append(f"- {item}")

    env_ov = analysis.get("environment") or {}
    latest_env = env_ov.get("latest")
    if latest_env:
        lines.extend(
            [
                "",
                "## Aranet4 Bedroom Microclimate & Air Quality",
                "",
                f"- **Sensor:** `{latest_env.get('device_name', 'Aranet4')}` (`{env_ov.get('total_readings', 0)}` 1-minute readings stored; Battery `{latest_env.get('battery_pct', '--')}%`)",
                f"- **Latest Reading:** **`{latest_env['co2_ppm']} ppm` CO2** • **`{latest_env['temp_f']:.1f}°F` (`{latest_env['temp_c']:.1f}°C`)** • **`{latest_env['humidity_pct']}%` RH** • `{latest_env.get('pressure_hpa', 0):.1f} hPa`",
            ]
        )

    lines.extend(
        [
            "",
            "## Night-by-Night Sleep Log (Most Recent 14 Nights)",
            "",
            "| Night | Day | Bed Window | Net Sleep (Eff%) | WASO / Coughs | Stage Split / Sensor Tier | Score |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    complete_recent = [n for n in analysis.get("nights", []) if n["status"] in ("complete", "sleeping_now")][-14:]
    for n in reversed(complete_recent):
        sc = f"{n['score']['total']}" if n.get("score") else ("LIVE" if n["status"] == "sleeping_now" else "--")
        eff = f" ({int(round(n['sleep_efficiency_pct']))}%)" if n.get("sleep_efficiency_pct") is not None else ""
        g = n.get("granular") or {}
        cough_str = f" • {g.get('cough_total', 0)} coughs ({g.get('coughs_per_hour', 0)}/h)" if g.get("has_biometrics") else ""
        if g.get("has_biometrics"):
            sm = g["stage_minutes"]
            tier_str = (
                f"Deep {format_duration(sm['deep_stillness'])} / Light {format_duration(sm['light_sleep'])} / "
                f"Restless {sm['restless']}m / Cough {sm['awake_cough']}m"
            )
        elif g.get("has_symptom_override"):
            tags_txt = ", ".join((n.get("note") or {}).get("tags") or ["illness"])
            tier_str = f"⚠️ Symptom Override ({tags_txt}) — pre-sensor night"
        else:
            tier_str = f"PC-Only Unverified ({n['bedtime_trigger'].replace('pc_media:', 'Media: ').replace('pc_input', 'PC Input')})"
        n_env = n.get("environment") or {}
        if n_env.get("has_env"):
            tier_str += f" • CO2 {n_env['co2_mean_ppm']}/{n_env['co2_peak_ppm']}ppm, {n_env['temp_mean_f']}°F, {n_env['humidity_mean_pct']}%RH"
        lines.append(
            f"| `{n['night_date']}` | {n['weekday']} | `{n['sleep_start_hhmm']} → {n['wake_hhmm']}` | "
            f"**{format_duration(n['net_sleep_minutes'])}**{eff} | `{n['waso_minutes']}m`{cough_str} | {tier_str} | **{sc}** |"
        )

    lines.append("")
    return "\n".join(lines)
