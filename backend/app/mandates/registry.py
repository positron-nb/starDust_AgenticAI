"""Authoritative mandate state: issuer trust store, agent registry,
revocations and the usage ledger (budget / frequency / replay).

This state is *server-side only*.  Nothing an agent sends (page content, tool
output, request bodies) can write to it; only the bank's consent surface
(issue / revoke) and the transaction executor (commit usage after an
``allow``) mutate it.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from . import crypto


@dataclass
class AgentRecord:
    agent_id: str
    public_key: str
    provider: str = "unknown"
    status: str = "active"  # active | revoked | suspended
    reputation: float = 0.5  # 0..1, provider/agent track record
    registered_at: int = 0


@dataclass
class UsageEntry:
    timestamp: int
    amount: float
    txn_id: str
    nonce: str


@dataclass
class MandateRegistry:
    trusted_issuers: dict[str, str] = field(default_factory=dict)  # kid -> public key b64
    agents: dict[str, AgentRecord] = field(default_factory=dict)
    revoked_mandates: set[str] = field(default_factory=set)
    usage: dict[str, list[UsageEntry]] = field(default_factory=dict)  # mandate_id -> entries
    consumed_nonces: set[str] = field(default_factory=set)
    consumed_txn_ids: set[str] = field(default_factory=set)
    merchant_keys: dict[str, str] = field(default_factory=dict)  # merchant_id -> public key b64 (checkout signing)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)

    # ------------------------------------------------------------------ issuers
    def trust_issuer(self, public_b64: str) -> str:
        kid = crypto.key_id(public_b64)
        with self._lock:
            self.trusted_issuers[kid] = public_b64
        return kid

    def issuer_key(self, kid: str) -> Optional[str]:
        return self.trusted_issuers.get(kid)

    # ------------------------------------------------------------------- agents
    def register_agent(self, record: AgentRecord) -> None:
        with self._lock:
            self.agents[record.agent_id] = record

    def revoke_agent(self, agent_id: str) -> bool:
        with self._lock:
            rec = self.agents.get(agent_id)
            if rec is None:
                return False
            rec.status = "revoked"
            return True

    # --------------------------------------------------------------- merchants
    def register_merchant_key(self, merchant_id: str, public_b64: str) -> None:
        with self._lock:
            self.merchant_keys[merchant_id] = public_b64

    # ---------------------------------------------------------------- mandates
    def revoke_mandate(self, mandate_id: str) -> None:
        with self._lock:
            self.revoked_mandates.add(mandate_id)

    def prior_usage(self, mandate_id: str) -> list[UsageEntry]:
        return list(self.usage.get(mandate_id, ()))

    def commit_usage(self, mandate_id: str, entry: UsageEntry) -> None:
        """Called only by the transaction executor after an ``allow``."""
        with self._lock:
            self.usage.setdefault(mandate_id, []).append(entry)
            self.consumed_nonces.add(entry.nonce)
            self.consumed_txn_ids.add(entry.txn_id)

    # ------------------------------------------------------------ persistence
    def to_json(self) -> dict:
        with self._lock:
            return {
                "trusted_issuers": dict(self.trusted_issuers),
                "agents": {k: vars(v) for k, v in self.agents.items()},
                "revoked_mandates": sorted(self.revoked_mandates),
                "usage": {
                    k: [vars(u) for u in v] for k, v in sorted(self.usage.items())
                },
                "consumed_nonces": sorted(self.consumed_nonces),
                "consumed_txn_ids": sorted(self.consumed_txn_ids),
                "merchant_keys": dict(sorted(self.merchant_keys.items())),
            }

    @classmethod
    def from_json(cls, data: dict) -> "MandateRegistry":
        reg = cls()
        reg.trusted_issuers = dict(data.get("trusted_issuers", {}))
        reg.agents = {k: AgentRecord(**v) for k, v in data.get("agents", {}).items()}
        reg.revoked_mandates = set(data.get("revoked_mandates", []))
        reg.usage = {k: [UsageEntry(**u) for u in v] for k, v in data.get("usage", {}).items()}
        reg.consumed_nonces = set(data.get("consumed_nonces", []))
        reg.consumed_txn_ids = set(data.get("consumed_txn_ids", []))
        reg.merchant_keys = dict(data.get("merchant_keys", {}))
        return reg

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_json(), indent=1), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> "MandateRegistry":
        return cls.from_json(json.loads(path.read_text(encoding="utf-8")))

    def merge(self, other: "MandateRegistry") -> None:
        with self._lock:
            self.trusted_issuers.update(other.trusted_issuers)
            for k, v in other.agents.items():
                self.agents.setdefault(k, v)
            self.revoked_mandates |= other.revoked_mandates
            for k, v in other.usage.items():
                self.usage.setdefault(k, []).extend(v)
            self.consumed_nonces |= other.consumed_nonces
            self.consumed_txn_ids |= other.consumed_txn_ids
            self.merchant_keys.update(other.merchant_keys)

    def seen_nonce(self, nonce: str) -> bool:
        return nonce in self.consumed_nonces

    def seen_txn(self, txn_id: str) -> bool:
        return txn_id in self.consumed_txn_ids


def merge_all(registries: Iterable[MandateRegistry]) -> MandateRegistry:
    out = MandateRegistry()
    for r in registries:
        out.merge(r)
    return out
