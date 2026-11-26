"""Process-wide application state (engine, bank, registry, stores)."""
from __future__ import annotations

import os
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..audit.logger import AuditLog
from ..config import AUDIT_LOG_PATH, BANK_DB_PATH, DATA_DIR, METADATA_DIR, MODELS_DIR, RUNTIME_DIR, SECRETS_DIR
from ..features.profiles import ProfileStore
from ..ingestion.session_store import SessionStore
from ..mandates import crypto
from ..mandates.registry import AgentRecord, MandateRegistry
from ..models.bundle import ModelBundle
from ..scoring.engine import ScoringEngine
from ..simulation.bank import Bank


@dataclass
class Settings:
    admin_token: str = field(default_factory=lambda: os.environ.get("AEGIS_ADMIN_TOKEN", "aegis-demo-admin"))
    demo_mode: bool = field(default_factory=lambda: os.environ.get("AEGIS_DEMO_MODE", "1") == "1")
    public_base_url: str = field(default_factory=lambda: os.environ.get("AEGIS_PUBLIC_BASE_URL", "http://127.0.0.1:8000"))
    score_rate_per_min: int = int(os.environ.get("AEGIS_SCORE_RATE_PER_MIN", "1200"))
    login_rate_per_min: int = int(os.environ.get("AEGIS_LOGIN_RATE_PER_MIN", "60"))


class RateLimiter:
    """In-memory sliding-window limiter keyed by (client, bucket)."""

    def __init__(self):
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client: str, bucket: str, limit: int, window_s: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[(client, bucket)]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


class AppState:
    def __init__(self, bundle_path: Optional[Path] = None, runtime_dir: Optional[Path] = None):
        self.settings = Settings()
        self.runtime_dir = runtime_dir or RUNTIME_DIR
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.registry_path = self.runtime_dir / "registry.json"
        self.lock = threading.RLock()

        # mandate registry: runtime copy (dataset registry is the read-only seed)
        if self.registry_path.exists():
            self.registry = MandateRegistry.load(self.registry_path)
        elif (METADATA_DIR / "mandate_registry.json").exists():
            self.registry = MandateRegistry.load(METADATA_DIR / "mandate_registry.json")
        else:
            self.registry = MandateRegistry()
        self.issuer_key = crypto.load_or_create_private_key(SECRETS_DIR / "issuer_ed25519.pem")
        self.issuer_kid = self.registry.trust_issuer(crypto.public_key_b64(self.issuer_key))

        self.profiles = ProfileStore.load(METADATA_DIR / "principal_profiles.json")
        self.bank = Bank(BANK_DB_PATH if runtime_dir is None else self.runtime_dir / "bank.sqlite3")
        for pid in ("cust_demo_asha", "cust_demo_rohan"):
            prof = self.bank.profile_for(pid)
            if prof:
                self.profiles.upsert(prof)
        for a in self.bank.agents():
            self.registry.register_agent(AgentRecord(a["agent_id"], a["public_key"], a["provider"], a["status"], a["reputation"]))
        from ..simulation.bank import Bank as _Bank
        from ..simulation.merchants import merchant_public_key
        for m in _Bank.merchants():  # simulated merchants' checkout-signing keys (merchant onboarding)
            self.registry.register_merchant_key(m["merchant_id"], merchant_public_key(m["merchant_id"]))
        demo = DATA_DIR / "demo" / "scenarios.json"
        if demo.exists():  # agents referenced by the deterministic replay scenarios
            import json
            for a in json.loads(demo.read_text(encoding="utf-8")).get("agents", []):
                if a["agent_id"] not in self.registry.agents:
                    self.registry.register_agent(AgentRecord(a["agent_id"], a["public_key"], a["provider"], "active", a["reputation"]))

        self.audit = AuditLog(AUDIT_LOG_PATH if runtime_dir is None else self.runtime_dir / "audit_log.jsonl")
        bundle = ModelBundle.load(bundle_path or (MODELS_DIR / "aegis_bundle.joblib"))
        self.engine = ScoringEngine(bundle, self.profiles, self.registry, self.audit)
        self.store = SessionStore()
        self.tokens: dict[str, str] = {}  # bearer token -> session id
        self.decisions: deque = deque(maxlen=1000)
        self.limiter = RateLimiter()
        self.started_ms = int(time.time() * 1000)

    def save_registry(self) -> None:
        with self.lock:
            self.registry.save(self.registry_path)

    def new_token(self, session_id: str) -> str:
        tok = secrets.token_urlsafe(32)
        self.tokens[tok] = session_id
        return tok

    def record_decision(self, source: str, resp, session_kind: str = "", label_hint: Optional[str] = None,
                        principal_id: Optional[str] = None, extra: Optional[dict] = None) -> dict:
        rec = {"ts_ms": int(time.time() * 1000), "source": source, "session_kind": session_kind, "label_hint": label_hint,
               "principal_id": principal_id, "response": resp.model_dump(mode="json"), **(extra or {})}
        self.decisions.append(rec)
        return rec


_STATE: Optional[AppState] = None


def get_state() -> AppState:
    global _STATE
    if _STATE is None:
        _STATE = AppState()
    return _STATE


def set_state(st: AppState) -> None:
    global _STATE
    _STATE = st
