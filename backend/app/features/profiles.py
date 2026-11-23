"""Principal (customer) history profiles used for behavioural-consistency and
transaction-deviation features.  In production this is the bank's customer
feature store; here it is produced by the synthetic generator and by the mock
bank, in the same JSON format."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class PrincipalProfile:
    principal_id: str
    amount_log_mu: float  # log(1+INR) of historical transaction amounts
    amount_log_sigma: float
    amount_p95: float
    known_payees: list[str] = field(default_factory=list)
    known_mcc: list[str] = field(default_factory=list)
    devices: list[str] = field(default_factory=list)
    typical_channel: str = "web"
    recent_txn_24h: int = 0
    active_hour_start: int = 8
    active_hour_end: int = 22
    uses_agents: bool = False
    balance: float = 100000.0


class ProfileStore:
    def __init__(self, profiles: Optional[dict[str, PrincipalProfile]] = None):
        self.profiles: dict[str, PrincipalProfile] = profiles or {}

    def get(self, principal_id: Optional[str]) -> Optional[PrincipalProfile]:
        if not principal_id:
            return None
        return self.profiles.get(principal_id)

    def upsert(self, p: PrincipalProfile) -> None:
        self.profiles[p.principal_id] = p

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({k: asdict(v) for k, v in sorted(self.profiles.items())}, indent=0), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "ProfileStore":
        if not path.exists():
            return cls()
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls({k: PrincipalProfile(**v) for k, v in raw.items()})

    def merge(self, other: "ProfileStore") -> None:
        self.profiles.update(other.profiles)
