"""Interaction "motors": generative models of how each kind of actor turns an
intended UI/API action into a timed stream of events.

Each motor is parameterised per session (a persona), so classes overlap in
feature space: mobile and keyboard-only humans have no pointer stream; stealth
bots fake mouse paths; computer-use agents emit pointer moves; human-mimicking
agents replay human trajectories.  Design references: minimum-jerk / Fitts'
law pointing models for humans; Playwright/Selenium/xdotool behaviour for
automation; LLM inference latency for agent think-time.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .catalogue import LAYOUT


class SessionBuilder:
    def __init__(self, session_id: str, t0: int, screen: tuple[int, int] | None):
        self.sid = session_id
        self.t = float(t0)
        self.events: list[dict] = []
        self.screen = screen or (1440, 900)
        self.pos = (self.screen[0] * 0.5, self.screen[1] * 0.6)
        self.page: Optional[str] = None

    def wait(self, ms: float) -> None:
        self.t += max(0.0, float(ms))

    def emit(self, etype: str, **kw) -> dict:
        d = {"session_id": self.sid, "timestamp": int(self.t), "event_type": etype}
        for k, v in kw.items():
            if v is not None:
                d[k] = v
        self.events.append(d)
        return d

    def box(self, page: str, el: str) -> tuple[float, float, float, float]:
        cx, cy, w, h = LAYOUT[page][el]
        sx = self.screen[0] / 1440.0
        sy = self.screen[1] / 900.0
        if self.screen[0] < 600:  # mobile: single column layout
            return (self.screen[0] * 0.5, cy * sy * 1.4, self.screen[0] * 0.85, max(h, 44))
        return (cx * sx, cy * sy, w * sx, h)


def _lognormal(rng: np.random.Generator, median: float, sigma: float, lo: float, hi: float) -> float:
    return float(np.clip(rng.lognormal(math.log(median), sigma), lo, hi))


class Motor:
    """Base motor.  ``ui`` motors drive the web UI; others drive the API."""

    ui = True
    pointer = False

    def __init__(self, rng: np.random.Generator):
        self.rng = rng

    # timing --------------------------------------------------------------
    def think(self, kind: str) -> float:  # ms before a macro action
        raise NotImplementedError

    def api_gap(self) -> float:
        return self.think("api")

    # primitives ----------------------------------------------------------
    def click(self, b: SessionBuilder, page: str, el: str) -> None:
        cx, cy, w, h = b.box(page, el)
        dx, dy = self.click_offset(w, h)
        self.move_to(b, cx + dx, cy + dy, w)
        b.emit("click", page=page, target=el, x=round(cx + dx, 1), y=round(cy + dy, 1),
               dx_center=round(dx, 2), dy_center=round(dy, 2))
        b.pos = (cx + dx, cy + dy)

    def click_offset(self, w: float, h: float) -> tuple[float, float]:
        return (0.0, 0.0)

    def move_to(self, b: SessionBuilder, x: float, y: float, w: float) -> None:
        return None

    def type_field(self, b: SessionBuilder, page: str, field: str, n_chars: int, sensitive: bool = False) -> int:
        """Returns 1 if the field counts as filled."""
        return 1

    def scroll(self, b: SessionBuilder, page: str, total: float) -> None:
        return None

    def idle(self, b: SessionBuilder, ms: float) -> None:
        b.wait(ms)


# --------------------------------------------------------------------- humans
class HumanDesktop(Motor):
    pointer = True

    def __init__(self, rng, slow: bool = False, power: bool = False):
        super().__init__(rng)
        r = rng
        self.think_med = r.uniform(0.9, 2.2) * (1.6 if slow else 1.0) * (0.7 if power else 1.0)
        self.think_sig = r.uniform(0.55, 1.0)
        self.read_med = r.uniform(2.0, 6.0) * (1.8 if slow else 1.0)
        self.key_med = r.uniform(250, 450) if slow else r.uniform(105, 240)
        self.key_sig = r.uniform(0.35, 0.6)
        self.hold_mu = r.uniform(70, 135)
        self.hold_sd = r.uniform(12, 32)
        self.bksp = r.uniform(0.04, 0.11) if slow else r.uniform(0.01, 0.07)
        self.fitts_a = r.uniform(0.08, 0.22) * (1.4 if slow else 1.0)
        self.fitts_b = r.uniform(0.08, 0.17) * (1.3 if slow else 1.0)
        self.sample_dt = r.uniform(45, 70)
        self.curv = r.uniform(0.03, 0.14)
        self.tremor = r.uniform(0.4, 1.8)
        self.overshoot = r.uniform(0.1, 0.35)
        self.trackpad = r.random() < 0.4
        self.autofill_user = r.random() < (0.9 if power else 0.35)
        self.idle_moves = r.uniform(0.2, 0.8)

    def think(self, kind: str) -> float:
        if kind == "read":
            return _lognormal(self.rng, self.read_med, 0.7, 0.6, 90) * 1000
        if kind == "api":
            return _lognormal(self.rng, 0.08, 0.3, 0.02, 0.5) * 1000
        if kind == "field":
            return _lognormal(self.rng, 0.6, 0.6, 0.15, 8) * 1000
        return _lognormal(self.rng, self.think_med, self.think_sig, 0.25, 60) * 1000

    def click_offset(self, w, h):
        return (float(self.rng.normal(0, w / 7)), float(self.rng.normal(0, h / 6)))

    def move_to(self, b, x, y, w):
        human_trajectory(self.rng, b, x, y, w, self.fitts_a, self.fitts_b, self.sample_dt, self.curv, self.tremor, self.overshoot)

    def type_field(self, b, page, field, n_chars, sensitive=False):
        if sensitive:
            # privacy: keystroke timing is never collected on credential fields
            b.wait(_lognormal(self.rng, 2.5, 0.5, 0.6, 15) * 1000)
            return 1
        if field == "username" and self.autofill_user:
            b.wait(_lognormal(self.rng, 0.7, 0.4, 0.2, 3) * 1000)
            return 1
        human_typing(self.rng, b, page, field, n_chars, self.key_med, self.key_sig, self.hold_mu, self.hold_sd, self.bksp)
        return 1

    def scroll(self, b, page, total):
        human_scroll(self.rng, b, page, total, self.trackpad)

    def idle(self, b, ms):
        if self.rng.random() < self.idle_moves and ms > 1500:
            b.wait(ms * self.rng.uniform(0.2, 0.6))
            x, y = b.pos
            human_trajectory(self.rng, b, x + self.rng.normal(0, 120), y + self.rng.normal(0, 80), 60,
                             self.fitts_a, self.fitts_b, self.sample_dt, self.curv, self.tremor, 0.0)
            b.wait(ms * self.rng.uniform(0.1, 0.4))
        else:
            b.wait(ms)


class HumanMobile(HumanDesktop):
    pointer = False

    def __init__(self, rng):
        super().__init__(rng)
        self.key_med = rng.uniform(170, 330)
        self.no_hold = rng.random() < 0.7
        self.think_med *= 1.15

    def click_offset(self, w, h):
        return (float(self.rng.normal(0, w / 5)), float(self.rng.normal(0, h / 4)))

    def move_to(self, b, x, y, w):
        b.wait(_lognormal(self.rng, 0.35, 0.4, 0.1, 2) * 1000)  # finger travel, no pointer stream

    def type_field(self, b, page, field, n_chars, sensitive=False):
        if sensitive or (field == "username" and self.autofill_user):
            b.wait(_lognormal(self.rng, 2.0, 0.5, 0.5, 12) * 1000)
            return 1
        human_typing(self.rng, b, page, field, n_chars, self.key_med, self.key_sig,
                     None if self.no_hold else self.hold_mu * 0.7, self.hold_sd, self.bksp * 1.3)
        return 1

    def scroll(self, b, page, total):
        done = 0.0
        while done < total:
            dy = float(self.rng.uniform(60, 650))
            b.wait(self.rng.uniform(250, 1800))
            b.emit("scroll", page=page, scroll_dy=round(dy, 1))
            done += dy

    def idle(self, b, ms):
        b.wait(ms)


class HumanKeyboard(HumanDesktop):
    """Keyboard-only / screen-reader user (assistive technology)."""

    pointer = False

    def __init__(self, rng):
        super().__init__(rng, slow=True)
        self.read_med *= 1.8

    def click(self, b, page, el):
        # tabs to the control, activates it with Enter -> click event without geometry
        for _ in range(int(self.rng.integers(1, 6))):
            b.wait(self.rng.uniform(250, 900))
            b.emit("keystroke", page=page, field="_nav", key_class="nav", hold_ms=round(float(self.rng.normal(95, 20)), 1))
        b.wait(self.rng.uniform(200, 700))
        b.emit("keystroke", page=page, field="_nav", key_class="enter", hold_ms=round(float(self.rng.normal(100, 20)), 1))
        b.emit("click", page=page, target=el)

    def scroll(self, b, page, total):
        for _ in range(int(total // 300) + 1):
            b.wait(self.rng.uniform(800, 3000))
            b.emit("keystroke", page=page, field="_nav", key_class="nav", hold_ms=round(float(self.rng.normal(95, 20)), 1))

    def idle(self, b, ms):
        b.wait(ms)


# ----------------------------------------------------------------- automation
class BotHTTP(Motor):
    ui = False

    def __init__(self, rng):
        super().__init__(rng)
        self.sleep = float(rng.choice([0.0, 0.1, 0.25, 0.5, 1.0, 2.0]))
        self.jitter = float(rng.choice([0.0, 0.05, 0.3, 1.0]))  # some bots randomise sleeps
        self.net = rng.uniform(40, 160)

    def think(self, kind):
        base = self.sleep * 1000 + abs(self.rng.normal(self.net, self.net * 0.15))
        if self.jitter:
            base *= self.rng.uniform(1 - min(self.jitter, 0.9), 1 + self.jitter)
        return base


class BotBrowser(Motor):
    """Selenium / Playwright scripted browser."""

    def __init__(self, rng, stealth: bool):
        super().__init__(rng)
        self.stealth = stealth
        self.pointer = stealth and rng.random() < 0.6
        self.fill = rng.random() < 0.55
        self.key_delay = float(rng.choice([10, 20, 50, 100]))
        self.wait_base = rng.uniform(60, 700)

    def think(self, kind):
        if kind == "read":
            return self.rng.uniform(200, 1500)  # waitForSelector / page load
        if kind == "api":
            return self.rng.uniform(20, 90)
        return abs(self.rng.normal(self.wait_base, self.wait_base * 0.1))

    def click_offset(self, w, h):
        if self.stealth:
            return (float(self.rng.uniform(-w / 6, w / 6)), float(self.rng.uniform(-h / 5, h / 5)))
        return (0.0, 0.0)

    def move_to(self, b, x, y, w):
        if not self.pointer:
            return
        linear_trajectory(self.rng, b, x, y, steps=int(self.rng.integers(5, 25)), dt=self.rng.uniform(2, 12))

    def type_field(self, b, page, field, n_chars, sensitive=False):
        if sensitive or self.fill:
            b.wait(self.rng.uniform(5, 40))
            return 1
        for _ in range(n_chars):
            b.wait(self.key_delay + self.rng.uniform(0, 2))
            b.emit("keystroke", page=page, field=field, key_class="char", hold_ms=round(float(self.rng.uniform(0, 3)), 1))
        return 1

    def scroll(self, b, page, total):
        if self.rng.random() < 0.5:
            return
        b.wait(self.rng.uniform(50, 300))
        b.emit("scroll", page=page, scroll_dy=float(total))


# ------------------------------------------------------------------ LLM agents
class AgentAPI(Motor):
    """Tool-calling LLM agent hitting the bank API (no browser)."""

    ui = False

    def __init__(self, rng):
        super().__init__(rng)
        self.llm_med = rng.uniform(1.4, 4.5)
        self.llm_sig = rng.uniform(0.25, 0.6)
        self.parallel = rng.uniform(0.0, 0.4)

    def think(self, kind):
        if kind == "api" and self.rng.random() < self.parallel:
            return self.rng.uniform(5, 90)  # parallel tool calls in one LLM turn
        return _lognormal(self.rng, self.llm_med, self.llm_sig, 0.4, 40) * 1000 + self.rng.uniform(40, 300)


class AgentBrowserDOM(Motor):
    """Browser agent acting through the DOM/accessibility tree (browser-use style)."""

    def __init__(self, rng):
        super().__init__(rng)
        self.llm_med = rng.uniform(2.2, 6.5)
        self.llm_sig = rng.uniform(0.25, 0.55)
        self.fill = rng.random() < 0.6
        self.key_delay = float(rng.choice([0, 5, 10, 20]))
        self.page_scroll = float(rng.choice([600, 720, 800, 900]))

    def think(self, kind):
        if kind == "api":
            return self.rng.uniform(20, 120)
        if kind == "field":
            return _lognormal(self.rng, self.llm_med * 0.6, self.llm_sig, 0.3, 30) * 1000
        return _lognormal(self.rng, self.llm_med, self.llm_sig, 0.6, 45) * 1000

    def click_offset(self, w, h):
        return (float(self.rng.normal(0, 0.3)), float(self.rng.normal(0, 0.3)))

    def type_field(self, b, page, field, n_chars, sensitive=False):
        if sensitive or self.fill:
            b.wait(self.rng.uniform(10, 60))
            return 1
        for _ in range(n_chars):
            b.wait(self.key_delay + self.rng.uniform(0, 3))
            b.emit("keystroke", page=page, field=field, key_class="char")
        return 1

    def scroll(self, b, page, total):
        done = 0.0
        while done < total:
            b.wait(_lognormal(self.rng, self.llm_med, self.llm_sig, 0.5, 30) * 1000)
            b.emit("scroll", page=page, scroll_dy=self.page_scroll)
            done += self.page_scroll


class AgentVisionCUA(Motor):
    """Screenshot-driven computer-use agent (xdotool-style input).  Held out of
    training to test generalisation to an unseen agent framework."""

    pointer = True

    def __init__(self, rng):
        super().__init__(rng)
        self.llm_med = rng.uniform(3.5, 9.0)
        self.llm_sig = rng.uniform(0.25, 0.5)
        self.teleport = rng.random() < 0.45
        self.key_delay = float(rng.choice([8, 12, 25]))
        self.notch = float(rng.choice([100, 120]))

    def think(self, kind):
        if kind == "api":
            return self.rng.uniform(30, 150)
        return _lognormal(self.rng, self.llm_med, self.llm_sig, 1.0, 60) * 1000

    def click_offset(self, w, h):
        return (float(self.rng.normal(0, 4)), float(self.rng.normal(0, 3)))

    def move_to(self, b, x, y, w):
        if self.teleport:
            b.emit("pointer_move", page=b.page, x=round(x, 1), y=round(y, 1))
            b.wait(self.rng.uniform(20, 80))
            return
        linear_trajectory(self.rng, b, x, y, steps=int(self.rng.integers(10, 30)), dt=self.rng.uniform(8, 20))

    def type_field(self, b, page, field, n_chars, sensitive=False):
        for _ in range(n_chars if not sensitive else 0):
            b.wait(self.key_delay + self.rng.uniform(0, 1.5))
            b.emit("keystroke", page=page, field=field, key_class="char", hold_ms=round(float(self.rng.uniform(4, 9)), 1))
        if sensitive:
            b.wait(self.rng.uniform(100, 400))
        return 1

    def scroll(self, b, page, total):
        done = 0.0
        while done < total:
            n = int(self.rng.integers(3, 6))
            for _ in range(n):
                b.wait(self.rng.uniform(15, 40))
                b.emit("scroll", page=page, scroll_dy=self.notch)
                done += self.notch
            b.wait(_lognormal(self.rng, self.llm_med, self.llm_sig, 1.0, 40) * 1000)


class AgentHumanlike(HumanDesktop):
    """Hard mode: an agent that deliberately imitates human timing/navigation.

    level 1: Bezier pointer paths at a fixed sampling rate, narrow typing
             distribution, LLM-latency think times.
    level 2: replays human-model pointer trajectories, human-like typing with
             corrections, think time = LLM latency with human-like jitter.
    level 3: human motor model throughout; think time floored by LLM latency
             (no sub-second decisions); only residual tells remain.
    """

    def __init__(self, rng, level: int):
        super().__init__(rng)
        self.level = level
        self.llm_med = rng.uniform(1.8, 4.0)
        if level == 1:
            self.key_sig = 0.18
            self.hold_sd = 4.0
            self.bksp = 0.0
        self.autofill_user = rng.random() < 0.5

    def think(self, kind):
        if kind == "api":
            return _lognormal(self.rng, 0.08, 0.3, 0.02, 0.5) * 1000
        if self.level == 1:
            return _lognormal(self.rng, self.llm_med, 0.35, 0.8, 30) * 1000
        if self.level == 2:
            return _lognormal(self.rng, self.llm_med, 0.6, 0.6, 40) * 1000
        human = super().think(kind)
        return max(human, _lognormal(self.rng, 1.2, 0.25, 0.7, 5) * 1000)

    def move_to(self, b, x, y, w):
        if self.level == 1:
            bezier_trajectory(self.rng, b, x, y, dt=50.0)
        else:
            super().move_to(b, x, y, w)

    def idle(self, b, ms):
        if self.level == 1:
            b.wait(ms)
        else:
            super().idle(b, ms)


# ------------------------------------------------------------ trajectory models
def human_trajectory(rng, b: SessionBuilder, x1, y1, target_w, a, bb, sample_dt, curv, tremor, overshoot_p):
    x0, y0 = b.pos
    d = math.hypot(x1 - x0, y1 - y0)
    if d < 3:
        return
    mt = (a + bb * math.log2(d / max(target_w, 8) + 1)) * rng.lognormal(0, 0.15) * 1000.0
    # curved path: perpendicular control offset
    nx, ny = -(y1 - y0) / d, (x1 - x0) / d
    off = rng.normal(0, curv) * d
    over = rng.random() < overshoot_p
    tx, ty = (x1 + (x1 - x0) / d * rng.uniform(4, 14), y1 + (y1 - y0) / d * rng.uniform(2, 8)) if over else (x1, y1)
    t = 0.0
    while t < mt:
        t += rng.uniform(sample_dt * 0.8, sample_dt * 1.25)
        tau = min(t / mt, 1.0)
        s = 10 * tau**3 - 15 * tau**4 + 6 * tau**5  # minimum-jerk
        bump = math.sin(math.pi * s) * off
        px = x0 + (tx - x0) * s + nx * bump + rng.normal(0, tremor)
        py = y0 + (ty - y0) * s + ny * bump + rng.normal(0, tremor)
        b.wait(sample_dt * rng.uniform(0.8, 1.25))
        b.emit("pointer_move", page=b.page, x=round(px, 1), y=round(py, 1))
    if over:  # corrective sub-movement
        for k in range(int(rng.integers(2, 4))):
            b.wait(sample_dt * rng.uniform(0.9, 1.4))
            fr = (k + 1) / 3
            b.emit("pointer_move", page=b.page, x=round(tx + (x1 - tx) * fr + rng.normal(0, tremor), 1),
                   y=round(ty + (y1 - ty) * fr + rng.normal(0, tremor), 1))
    b.wait(rng.uniform(40, 220))  # pre-click dwell
    b.pos = (x1, y1)


def linear_trajectory(rng, b: SessionBuilder, x1, y1, steps: int, dt: float):
    x0, y0 = b.pos
    for i in range(1, steps + 1):
        b.wait(dt)
        b.emit("pointer_move", page=b.page, x=round(x0 + (x1 - x0) * i / steps, 1), y=round(y0 + (y1 - y0) * i / steps, 1))
    b.pos = (x1, y1)


def bezier_trajectory(rng, b: SessionBuilder, x1, y1, dt: float):
    x0, y0 = b.pos
    d = math.hypot(x1 - x0, y1 - y0)
    if d < 3:
        return
    c1 = (x0 + (x1 - x0) * 0.3 + rng.normal(0, d * 0.15), y0 + (y1 - y0) * 0.3 + rng.normal(0, d * 0.15))
    c2 = (x0 + (x1 - x0) * 0.7 + rng.normal(0, d * 0.1), y0 + (y1 - y0) * 0.7 + rng.normal(0, d * 0.1))
    n = max(4, int(d / 40))
    for i in range(1, n + 1):
        t = i / n
        u = 1 - t
        px = u**3 * x0 + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t**3 * x1
        py = u**3 * y0 + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t**3 * y1
        b.wait(dt)
        b.emit("pointer_move", page=b.page, x=round(px + rng.normal(0, 0.8), 1), y=round(py + rng.normal(0, 0.8), 1))
    b.wait(rng.uniform(60, 180))
    b.pos = (x1, y1)


def human_typing(rng, b: SessionBuilder, page, field, n_chars, key_med, key_sig, hold_mu, hold_sd, bksp_p):
    typed = 0
    while typed < n_chars:
        gap = _lognormal(rng, key_med, key_sig, 30, 2500)
        if rng.random() < 0.12:
            gap += _lognormal(rng, 350, 0.5, 80, 3000)  # word / chunk pause
        b.wait(gap)
        hold = None if hold_mu is None else round(float(max(15.0, rng.normal(hold_mu, hold_sd))), 1)
        if typed > 0 and rng.random() < bksp_p:
            b.emit("keystroke", page=page, field=field, key_class="backspace", hold_ms=hold)
            typed -= 1
            continue
        b.emit("keystroke", page=page, field=field, key_class="char", hold_ms=hold)
        typed += 1


def human_scroll(rng, b: SessionBuilder, page, total, trackpad: bool):
    done = 0.0
    while done < total:
        if trackpad:
            for _ in range(int(rng.integers(3, 12))):
                dy = float(rng.uniform(4, 70))
                b.wait(rng.uniform(45, 80))
                b.emit("scroll", page=page, scroll_dy=round(dy, 1))
                done += dy
        else:
            for _ in range(int(rng.integers(1, 4))):
                dy = float(rng.choice([100, 100, 120, 200, 240]))
                b.wait(rng.uniform(40, 220))
                b.emit("scroll", page=page, scroll_dy=dy)
                done += dy
        b.wait(_lognormal(rng, 1.2, 0.7, 0.2, 10) * 1000)
