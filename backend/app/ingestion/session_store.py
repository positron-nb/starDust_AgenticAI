"""Server-side session event store for the live mock bank.

Events come from two sources and are merged per session:
  * server-observed API calls and transactions (authoritative timestamps);
  * client-side behavioural telemetry posted by the web UI collector.

Client telemetry is *untrusted*: its session id is overwritten with the
server's, its timestamps are clamped to the session window, credential-field
keystrokes are dropped, and per-session volume is capped.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional

from ..schemas.events import MAX_EVENTS_PER_SESSION

CLIENT_EVENT_TYPES = {"page_view", "click", "keystroke", "form_submit", "pointer_move", "scroll"}
SENSITIVE_FIELDS = {"password", "otp", "pin", "cvv"}


def _public(client: dict) -> dict:
    return {k: v for k, v in client.items() if not k.startswith("_")}


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class LiveSession:
    session_id: str
    principal_id: Optional[str]
    kind: str  # customer | agent
    created_ms: int
    device: dict = field(default_factory=dict)
    client: dict = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    agent_id: Optional[str] = None
    last_decision: Optional[dict] = None
    label_hint: Optional[str] = None  # demo runner annotation (never a model input)


class SessionStore:
    def __init__(self, max_sessions: int = 500):
        self._lock = threading.RLock()
        self._s: "OrderedDict[str, LiveSession]" = OrderedDict()
        self.max_sessions = max_sessions

    def create(self, session_id: str, principal_id: Optional[str], kind: str, device: dict, client: dict,
               agent_id: Optional[str] = None, label_hint: Optional[str] = None) -> LiveSession:
        with self._lock:
            s = LiveSession(session_id, principal_id, kind, now_ms(), device, client, agent_id=agent_id, label_hint=label_hint)
            self._s[session_id] = s
            while len(self._s) > self.max_sessions:
                self._s.popitem(last=False)
            return s

    def get(self, session_id: str) -> Optional[LiveSession]:
        return self._s.get(session_id)

    def all(self) -> list[LiveSession]:
        with self._lock:
            return list(self._s.values())

    def add_event(self, s: LiveSession, event: dict) -> None:
        with self._lock:
            if len(s.events) >= MAX_EVENTS_PER_SESSION - 1:
                return
            event["session_id"] = s.session_id
            if not s.events:
                event.setdefault("device", s.device)
                event.setdefault("client", _public(s.client))
                if s.principal_id:
                    event.setdefault("principal_id", s.principal_id)
            s.events.append(event)

    def add_client_events(self, s: LiveSession, events: list[dict]) -> int:
        lo, hi = s.created_ms - 1000, now_ms() + 2000
        n = 0
        for e in events[:1000]:
            if not isinstance(e, dict) or e.get("event_type") not in CLIENT_EVENT_TYPES:
                continue
            if (e.get("field") or "").lower() in SENSITIVE_FIELDS:
                continue  # never keep credential keystroke timing
            clean = {k: e[k] for k in ("event_type", "timestamp", "page", "target", "x", "y", "dx_center", "dy_center",
                                       "scroll_dy", "key_class", "hold_ms", "field", "fields_filled") if k in e and e[k] is not None}
            try:
                clean["timestamp"] = int(min(max(int(clean.get("timestamp", now_ms())), lo), hi))
            except (TypeError, ValueError):
                continue
            self.add_event(s, clean)
            n += 1
        return n

    def session_payload(self, s: LiveSession) -> dict:
        with self._lock:
            evs = sorted((dict(e) for e in s.events), key=lambda e: e["timestamp"])
        if evs:
            evs[0]["device"] = s.device
            evs[0]["client"] = _public(s.client)
            if s.principal_id:
                evs[0].setdefault("principal_id", s.principal_id)
        return {"session_id": s.session_id, "principal_id": s.principal_id, "events": evs}
