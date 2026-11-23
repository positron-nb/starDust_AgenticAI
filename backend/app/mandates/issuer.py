"""Mandate issuance (bank consent surface) and agent-side proof signing."""
from __future__ import annotations

import secrets
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..schemas.events import AgentProof, Mandate, MandateConstraints, SignedMandate
from . import crypto


def mandate_signing_payload(m: Mandate) -> dict:
    return m.model_dump(mode="json")


def proof_signing_payload(p: AgentProof | dict) -> dict:
    d = p.model_dump(mode="json") if isinstance(p, AgentProof) else dict(p)
    d.pop("signature", None)
    return d


def issue_mandate(
    issuer_key: Ed25519PrivateKey,
    *,
    mandate_id: str,
    principal_id: str,
    agent_id: str,
    agent_public_key: str,
    constraints: MandateConstraints,
    issued_at: int,
    ttl_ms: int,
    intent: str = "",
    issuer: str = "aegis-bank-consent",
    nonce: Optional[str] = None,
) -> SignedMandate:
    mandate = Mandate(
        mandate_id=mandate_id,
        principal_id=principal_id,
        agent_id=agent_id,
        agent_public_key=agent_public_key,
        issuer=issuer,
        issued_at=issued_at,
        not_before=issued_at,
        expires_at=issued_at + ttl_ms,
        nonce=nonce or secrets.token_urlsafe(12),
        intent=intent,
        constraints=constraints,
    )
    pub = crypto.public_key_b64(issuer_key)
    return SignedMandate(
        mandate=mandate,
        kid=crypto.key_id(pub),
        signature=crypto.sign(issuer_key, mandate_signing_payload(mandate)),
    )


def sign_agent_proof(
    agent_key: Ed25519PrivateKey,
    *,
    mandate_id: str,
    txn_id: str,
    payee_id: str,
    amount: float,
    currency: str,
    action: str,
    created_at: int,
    nonce: Optional[str] = None,
) -> AgentProof:
    body = {
        "mandate_id": mandate_id,
        "txn_id": txn_id,
        "payee_id": payee_id,
        "amount": float(amount),
        "currency": currency,
        "action": action,
        "nonce": nonce or secrets.token_urlsafe(12),
        "created_at": int(created_at),
    }
    # validate through the model so canonical form matches verification
    unsigned = AgentProof(**body, signature="x")
    sig = crypto.sign(agent_key, proof_signing_payload(unsigned))
    return AgentProof(**body, signature=sig)
