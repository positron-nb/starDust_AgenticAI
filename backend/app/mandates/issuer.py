"""Mandate issuance (bank consent surface), merchant checkout signing and
agent-side proof signing."""
from __future__ import annotations

import secrets
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..schemas.events import AgentProof, Checkout, CheckoutItem, Mandate, MandateConstraints, SignedCheckout, SignedMandate
from . import crypto


def mandate_signing_payload(m: Mandate) -> dict:
    d = m.model_dump(mode="json")
    # Optional fields added after v1 are signed only when set, so mandates issued
    # before they existed keep verifying byte-for-byte.
    if d["constraints"].get("require_checkout") is None:
        d["constraints"].pop("require_checkout", None)
    return d


def proof_signing_payload(p: AgentProof | dict) -> dict:
    d = p.model_dump(mode="json") if isinstance(p, AgentProof) else dict(p)
    d.pop("signature", None)
    if d.get("checkout_hash") is None:
        d.pop("checkout_hash", None)
    return d


def checkout_signing_payload(c: Checkout) -> dict:
    return c.model_dump(mode="json")


def checkout_hash(sc: SignedCheckout | dict) -> str:
    """Binds an agent proof to one exact merchant-signed checkout."""
    d = sc.model_dump(mode="json") if isinstance(sc, SignedCheckout) else SignedCheckout.model_validate(sc).model_dump(mode="json")
    return crypto.sha256_hex(crypto.canonical_json(d))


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


def sign_checkout(
    merchant_key: Ed25519PrivateKey,
    *,
    merchant_id: str,
    items: list[dict],
    created_at: int,
    ttl_ms: int = 30 * 60_000,
    currency: str = "INR",
    checkout_id: Optional[str] = None,
    nonce: Optional[str] = None,
) -> SignedCheckout:
    its = [CheckoutItem(**i) for i in items]
    total = round(sum(i.unit_price * i.quantity for i in its), 2)
    co = Checkout(checkout_id=checkout_id or "co_" + secrets.token_hex(8), merchant_id=merchant_id, items=its, total=total,
                  currency=currency, created_at=int(created_at), expires_at=int(created_at + ttl_ms),
                  nonce=nonce or secrets.token_urlsafe(12))
    pub = crypto.public_key_b64(merchant_key)
    return SignedCheckout(checkout=co, kid=crypto.key_id(pub), signature=crypto.sign(merchant_key, checkout_signing_payload(co)))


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
    checkout: Optional[SignedCheckout | dict] = None,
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
    if checkout is not None:
        body["checkout_hash"] = checkout_hash(checkout)
    # validate through the model so canonical form matches verification
    unsigned = AgentProof(**body, signature="x")
    sig = crypto.sign(agent_key, proof_signing_payload(unsigned))
    return AgentProof(**body, signature=sig)
