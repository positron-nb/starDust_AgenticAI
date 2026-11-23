"""Behavioural features computed from one session's ordered event log.

Only interaction *timing and geometry* are used - never typed values.  Missing
signals are NaN (gradient-boosted trees handle NaN natively; linear baselines
impute).  The feature set follows signals reported in the agent-detection
literature (inter-event timing, pointer/wheel stream presence, teleport
clicks, typing cadence, navigation entropy) plus our own LLM "think-time"
statistics.  Nothing here reads labels, generator ids or declared identity.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Sequence

import numpy as np

from ..schemas.events import Event

NAN = float("nan")
MACRO_TYPES = {"page_view", "click", "form_submit", "api_call", "transaction"}
ENTRY_PAGES = {"/login", "/", "/home"}

_UA_AUTOMATION = re.compile(r"headless|phantomjs|selenium|webdriver|playwright|puppeteer|electron", re.I)
_UA_HTTPLIB = re.compile(r"python-requests|httpx|aiohttp|curl/|wget|go-http-client|okhttp|java/|node-fetch|axios|libwww", re.I)
_UA_AGENT = re.compile(r"agent|gpt|claude|gemini|llm|langchain|autogen|crewai|browser-use|operator", re.I)
_UA_MOBILE = re.compile(r"android|iphone|ipad|mobile", re.I)
_UA_BROWSER = re.compile(r"mozilla/5\.0", re.I)


def ua_category(ua: str | None) -> str:
    if not ua:
        return "missing"
    if _UA_AUTOMATION.search(ua):
        return "automation"
    if _UA_HTTPLIB.search(ua):
        return "http_lib"
    if _UA_AGENT.search(ua):
        return "agent_sdk"
    if _UA_MOBILE.search(ua):
        return "mobile_browser"
    if _UA_BROWSER.search(ua):
        return "desktop_browser"
    return "other"


UA_CATEGORIES = ("missing", "automation", "http_lib", "agent_sdk", "mobile_browser", "desktop_browser", "other")
IP_TYPES = ("residential", "mobile", "datacenter", "corporate", "unknown")


def _stats(prefix: str, xs: Sequence[float], out: dict[str, float]) -> None:
    if len(xs) == 0:
        for k in ("mean", "median", "std", "cv", "p10", "p90", "logstd", "burst"):
            out[f"{prefix}_{k}"] = NAN
        return
    a = np.asarray(xs, dtype=float)
    mean = float(a.mean())
    std = float(a.std())
    out[f"{prefix}_mean"] = mean
    out[f"{prefix}_median"] = float(np.median(a))
    out[f"{prefix}_std"] = std
    out[f"{prefix}_cv"] = std / mean if mean > 0 else NAN
    out[f"{prefix}_p10"] = float(np.percentile(a, 10))
    out[f"{prefix}_p90"] = float(np.percentile(a, 90))
    out[f"{prefix}_logstd"] = float(np.log1p(a).std())
    out[f"{prefix}_burst"] = (std - mean) / (std + mean) if (std + mean) > 0 else NAN


def _entropy(counter: Counter) -> float:
    n = sum(counter.values())
    if n <= 1:
        return 0.0
    h = -sum((c / n) * math.log2(c / n) for c in counter.values())
    return h / math.log2(n) if n > 1 else 0.0


def behavioural_features(events: Sequence[Event]) -> dict[str, float]:
    f: dict[str, float] = {}
    n = len(events)
    ts = [e.timestamp for e in events]
    duration_s = max((ts[-1] - ts[0]) / 1000.0, 1e-3) if n > 1 else 1e-3
    f["n_events"] = float(n)
    f["log_duration_s"] = math.log1p(duration_s)
    f["events_per_s"] = n / duration_s

    types = Counter(e.event_type for e in events)
    macro_n = sum(types[t] for t in MACRO_TYPES) or 1
    for t in ("page_view", "click", "keystroke", "form_submit", "api_call", "transaction", "pointer_move", "scroll"):
        f[f"ratio_{t}"] = types[t] / n

    # ---- macro-step timing (LLM think-time / bot cadence / human dwell)
    macro = [e for e in events if e.event_type in MACRO_TYPES]
    # collapse browser-generated api calls that accompany a UI action (<250 ms)
    steps: list[int] = []
    last_ui = -10**12
    for e in macro:
        if e.event_type == "api_call" and e.timestamp - last_ui < 250:
            continue
        if e.event_type != "api_call":
            last_ui = e.timestamp
        steps.append(e.timestamp)
    gaps = [(b - a) / 1000.0 for a, b in zip(steps, steps[1:]) if b >= a]
    _stats("step_gap", gaps, f)
    if gaps:
        g = np.asarray(gaps)
        f["step_frac_fast"] = float((g < 0.3).mean())
        f["step_frac_think"] = float(((g >= 1.0) & (g < 12.0)).mean())
        f["step_frac_long"] = float((g >= 12.0).mean())
        # regularity of consecutive gaps: bots ~ metronomic, LLM loops ~ similar scale
        if len(g) > 2:
            f["step_gap_lag1_absdiff"] = float(np.median(np.abs(np.diff(np.log(g + 1e-3)))))
        else:
            f["step_gap_lag1_absdiff"] = NAN
    else:
        f["step_frac_fast"] = f["step_frac_think"] = f["step_frac_long"] = NAN
        f["step_gap_lag1_absdiff"] = NAN

    # ---- typing cadence (timing only)
    ks = [e for e in events if e.event_type == "keystroke"]
    f["n_keystrokes"] = float(len(ks))
    kgaps = []
    for a, b in zip(ks, ks[1:]):
        d = b.timestamp - a.timestamp
        if a.field == b.field and 0 <= d < 3000:
            kgaps.append(d)
    _stats("key_gap", kgaps, f)
    holds = [e.hold_ms for e in ks if e.hold_ms is not None]
    f["key_hold_mean"] = float(np.mean(holds)) if holds else NAN
    f["key_hold_std"] = float(np.std(holds)) if holds else NAN
    f["key_hold_missing"] = 1.0 - (len(holds) / len(ks)) if ks else NAN
    kc = Counter(e.key_class for e in ks)
    f["key_backspace_ratio"] = kc["backspace"] / len(ks) if ks else NAN
    f["key_nav_ratio"] = kc["nav"] / len(ks) if ks else NAN
    f["key_paste_count"] = float(kc["paste"])
    typed_fields = {e.field for e in ks if e.field and e.key_class in ("char", "backspace", "paste")}
    filled = sum(e.fields_filled or 0 for e in events if e.event_type == "form_submit")
    f["fields_filled"] = float(filled)
    f["autofill_ratio"] = (1.0 - min(len(typed_fields), filled) / filled) if filled else NAN

    # ---- pointer stream
    pm = [e for e in events if e.event_type == "pointer_move" and e.x is not None and e.y is not None]
    clicks = [e for e in events if e.event_type == "click"]
    f["n_pointer"] = float(len(pm))
    f["mouse_event_rate"] = len(pm) / duration_s
    f["pointer_per_click"] = len(pm) / len(clicks) if clicks else NAN
    # teleport clicks: no pointer movement in the preceding 1 s, or click far from last pointer
    teleports = 0
    pi = 0
    last_pm = None
    for c in clicks:
        while pi < len(pm) and pm[pi].timestamp <= c.timestamp:
            last_pm = pm[pi]
            pi += 1
        if last_pm is None or c.timestamp - last_pm.timestamp > 1000:
            teleports += 1
        elif c.x is not None and c.y is not None and math.hypot(c.x - last_pm.x, c.y - last_pm.y) > 40:
            teleports += 1
    f["teleport_click_ratio"] = teleports / len(clicks) if clicks else NAN
    _pointer_paths(pm, clicks, f)

    offs = [math.hypot(c.dx_center, c.dy_center) for c in clicks if c.dx_center is not None and c.dy_center is not None]
    f["click_offset_mean"] = float(np.mean(offs)) if offs else NAN
    f["click_offset_std"] = float(np.std(offs)) if offs else NAN
    f["click_exact_center_ratio"] = float(np.mean([o < 1.0 for o in offs])) if offs else NAN

    # ---- scroll
    sc = [e for e in events if e.event_type == "scroll" and e.scroll_dy is not None]
    f["n_scroll"] = float(len(sc))
    f["scroll_rate"] = len(sc) / duration_s
    if sc:
        dys = np.abs(np.asarray([e.scroll_dy for e in sc], dtype=float))
        f["scroll_dy_mean"] = float(dys.mean())
        f["scroll_dy_cv"] = float(dys.std() / dys.mean()) if dys.mean() > 0 else NAN
        f["scroll_distinct_dy"] = float(len(set(np.round(dys).tolist())) / len(dys))
    else:
        f["scroll_dy_mean"] = f["scroll_dy_cv"] = f["scroll_distinct_dy"] = NAN

    # ---- navigation
    pages = [e.page for e in events if e.event_type == "page_view" and e.page]
    f["n_pages"] = float(len(pages))
    f["n_unique_pages"] = float(len(set(pages)))
    f["page_revisit_ratio"] = 1.0 - len(set(pages)) / len(pages) if pages else NAN
    f["nav_bigram_entropy"] = _entropy(Counter(zip(pages, pages[1:]))) if len(pages) > 2 else NAN
    f["deep_link_entry"] = float(bool(pages) and pages[0] not in ENTRY_PAGES)
    pv = [e for e in events if e.event_type == "page_view"]
    dwell = [(b.timestamp - a.timestamp) / 1000.0 for a, b in zip(pv, pv[1:])]
    _stats("dwell", dwell, f)
    first_inter = next((e.timestamp for e in events if e.event_type in ("click", "keystroke", "pointer_move", "scroll")), None)
    f["time_to_first_interaction_s"] = (first_inter - ts[0]) / 1000.0 if first_inter is not None else NAN

    # ---- API usage
    api = [e for e in events if e.event_type == "api_call"]
    f["n_api"] = float(len(api))
    f["api_ratio"] = len(api) / macro_n
    ui_times = [e.timestamp for e in events if e.event_type in ("page_view", "click", "form_submit", "keystroke")]
    direct = 0
    j = 0
    last_ui_t = None
    for a in api:
        while j < len(ui_times) and ui_times[j] <= a.timestamp:
            last_ui_t = ui_times[j]
            j += 1
        if last_ui_t is None or a.timestamp - last_ui_t > 1500:
            direct += 1
    f["direct_api_ratio"] = direct / len(api) if api else 0.0
    f["n_distinct_endpoints"] = float(len({(a.method, a.endpoint) for a in api}))
    f["api_error_rate"] = float(np.mean([(a.status or 200) >= 400 for a in api])) if api else 0.0
    f["failed_logins"] = float(sum(1 for e in events if e.auth_result == "failure"))
    f["login_attempts"] = float(sum(1 for e in events if e.auth_result is not None))

    # ---- device / client attributes (deliberately a minority of the signal)
    dev = next((e.device for e in events if e.device is not None), None)
    devices = {e.device.device_id for e in events if e.device is not None and e.device.device_id}
    f["device_changes"] = float(max(0, len(devices) - 1))
    uac = ua_category(dev.user_agent if dev else None)
    for c in UA_CATEGORIES:
        f[f"ua_{c}"] = float(uac == c)
    f["webdriver_flag"] = NAN if dev is None or dev.webdriver is None else float(dev.webdriver)
    f["touch_device"] = NAN if dev is None or dev.touch is None else float(dev.touch)
    sw = dev.screen_w if dev else None
    sh = dev.screen_h if dev else None
    f["screen_missing"] = float(not sw or not sh)
    f["screen_headless_default"] = float((sw, sh) in {(800, 600), (1280, 720), (1024, 768)}) if sw and sh else NAN
    ipt = (dev.ip_type if dev and dev.ip_type else "unknown")
    for c in IP_TYPES:
        f[f"ip_{c}"] = float(ipt == c)
    return f


def _pointer_paths(pm: list[Event], clicks: list[Event], f: dict[str, float]) -> None:
    """Segment the pointer stream into strokes (gap > 300 ms) and measure
    straightness, speed variability, curvature and sampling regularity."""
    if len(pm) < 3:
        for k in ("straightness", "speed_cv", "angle_std", "sample_dt_cv", "pause_moves"):
            f[f"ptr_{k}"] = NAN
        return
    strokes: list[list[Event]] = [[pm[0]]]
    for a, b in zip(pm, pm[1:]):
        if b.timestamp - a.timestamp > 300:
            strokes.append([b])
        else:
            strokes[-1].append(b)
    straight, speed_cv, angle_std, dts = [], [], [], []
    for s in strokes:
        if len(s) < 3:
            continue
        xs = np.asarray([e.x for e in s], dtype=float)
        ys = np.asarray([e.y for e in s], dtype=float)
        tt = np.asarray([e.timestamp for e in s], dtype=float)
        dx, dy, dt = np.diff(xs), np.diff(ys), np.diff(tt)
        seg = np.hypot(dx, dy)
        path = seg.sum()
        if path < 5:
            continue
        straight.append(math.hypot(xs[-1] - xs[0], ys[-1] - ys[0]) / path)
        v = seg / np.maximum(dt, 1.0)
        if v.mean() > 0:
            speed_cv.append(float(v.std() / v.mean()))
        ang = np.arctan2(dy, dx)
        dang = np.abs(np.angle(np.exp(1j * np.diff(ang))))
        if len(dang):
            angle_std.append(float(dang.std()))
        dts.extend(dt.tolist())
    f["ptr_straightness"] = float(np.mean(straight)) if straight else NAN
    f["ptr_speed_cv"] = float(np.mean(speed_cv)) if speed_cv else NAN
    f["ptr_angle_std"] = float(np.mean(angle_std)) if angle_std else NAN
    d = np.asarray(dts, dtype=float)
    f["ptr_sample_dt_cv"] = float(d.std() / d.mean()) if len(d) and d.mean() > 0 else NAN
    # pointer activity not leading to a click (reading / idle movement)
    f["ptr_pause_moves"] = float(max(0, len(strokes) - len(clicks)) / max(1, len(strokes)))
