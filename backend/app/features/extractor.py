"""Single entry point that turns a validated session into every feature group
used by the models, plus the deterministic mandate verification result."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..mandates.registry import MandateRegistry
from ..mandates.verifier import MandateVerification, verify_session
from ..schemas.events import SessionLog
from ..scoring.injection import InjectionScan, injection_features
from .behavioural import behavioural_features
from .profiles import PrincipalProfile, ProfileStore
from .transaction import transaction_features


@dataclass
class Extracted:
    behaviour: dict[str, float]
    transaction: dict[str, float]
    injection: dict[str, float]
    mandate: dict[str, float]
    verification: MandateVerification
    scan: InjectionScan
    profile: Optional[PrincipalProfile]

    def row(self, groups: tuple[str, ...] = ("behaviour", "transaction", "injection", "mandate")) -> dict[str, float]:
        out: dict[str, float] = {}
        for g in groups:
            out.update(getattr(self, g))
        return out


def mandate_payees(session: SessionLog) -> set[str]:
    out: set[str] = set()
    for e in session.events:
        if e.transaction is not None and e.transaction.mandate is not None:
            out.update(e.transaction.mandate.mandate.constraints.allowed_payees)
    return out


def extract(session: SessionLog, profiles: ProfileStore, registry: MandateRegistry) -> Extracted:
    ev = session.events
    profile = profiles.get(session.principal_id)
    beh = behavioural_features(ev)
    txn = transaction_features(ev, profile)
    mv = verify_session(session, registry)
    inj, scan = injection_features(ev, mandate_payees(session))
    return Extracted(beh, txn, inj, mv.features(), mv, scan, profile)


# Feature groups used by the models and ablations.
GROUPS = {
    "actor": ("behaviour",),
    "behaviour": ("behaviour",),
    "transaction": ("transaction",),
    "combined_no_mandate": ("behaviour", "transaction", "injection"),
    "full": ("behaviour", "transaction", "injection", "mandate"),
}
