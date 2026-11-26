"""Deterministic mandate verification - the "intent-to-execution integrity" layer.

For every transaction that carries a mandate, we answer: *is this exact
transaction what the principal authorised this agent to do?*  Every check is
deterministic and auditable; ML never overrides a failed check.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..schemas.events import Event, SessionLog, TransactionInfo
from . import crypto
from .issuer import checkout_hash, checkout_signing_payload, mandate_signing_payload, proof_signing_payload
from .registry import MandateRegistry, UsageEntry

# Violations exposed to the ML model as features (fixed so trained models stay valid).
FEATURE_VIOLATIONS = (
    "issuer_untrusted",
    "signature_invalid",
    "delegation_invalid",
    "agent_revoked",
    "agent_identity_mismatch",
    "agent_proof_invalid",
    "not_yet_valid",
    "expired",
    "revoked",
    "action_not_permitted",
    "payee_scope_violation",
    "currency_mismatch",
    "amount_limit_exceeded",
    "budget_exceeded",
    "frequency_exceeded",
    "replayed",
)
# Merchant-signed checkout binding (AP2 Checkout Mandate analogue).  Deterministic gates only.
CHECKOUT_VIOLATIONS = ("checkout_missing", "checkout_invalid", "checkout_mismatch")
HARD_VIOLATIONS = FEATURE_VIOLATIONS + CHECKOUT_VIOLATIONS


@dataclass
class Check:
    check: str
    passed: bool
    detail: str
    txn_id: str = ""


@dataclass
class MandateVerification:
    present: bool = False
    n_txn: int = 0
    n_txn_with_mandate: int = 0
    checks: list[Check] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    status: str = "not_presented"
    agent_id: Optional[str] = None
    agent_registered: bool = False
    agent_reputation: Optional[float] = None
    principal_intent: str = ""
    mandate_summary: Optional[dict] = None
    amount_utilisation_max: float = 0.0
    budget_utilisation: float = 0.0
    ttl_remaining_frac: float = 0.0
    pending_usage: list[tuple[str, UsageEntry]] = field(default_factory=list)
    violating_txn: Optional[dict] = None

    @property
    def hard_violation(self) -> bool:
        return any(v in HARD_VIOLATIONS for v in self.violations)

    def features(self) -> dict[str, float]:
        v = set(self.violations)
        f = {
            "mv_present": float(self.present),
            "mv_frac_txn_with_mandate": (self.n_txn_with_mandate / self.n_txn) if self.n_txn else 0.0,
            "mv_n_violations": float(len(self.violations)),
            "mv_amount_util_max": float(min(self.amount_utilisation_max, 5.0)),
            "mv_budget_util": float(min(self.budget_utilisation, 5.0)),
            "mv_ttl_remaining_frac": float(self.ttl_remaining_frac),
            "mv_agent_registered": float(self.agent_registered),
            "mv_agent_reputation": float(self.agent_reputation if self.agent_reputation is not None else 0.5),
        }
        for code in FEATURE_VIOLATIONS:
            f[f"mv_{code}"] = float(code in v)
        return f


def _fmt_inr(x: float) -> str:
    return f"INR {x:,.0f}"


def _declared_agents(session: SessionLog) -> set[str]:
    """Every agent identity declared anywhere in the session (a mid-session switch is itself a red flag)."""
    return {e.client.declared_agent_id for e in session.events if e.client and e.client.declared_agent_id}


def verify_session(session: SessionLog, registry: MandateRegistry) -> MandateVerification:
    out = MandateVerification()
    declared = _declared_agents(session)
    session_nonces: set[str] = set()
    session_txns: set[str] = set()
    pending: dict[str, list[UsageEntry]] = {}

    for ev in session.events:
        if ev.event_type != "transaction" or ev.transaction is None:
            continue
        out.n_txn += 1
        txn = ev.transaction
        if txn.mandate is None:
            # an un-mandated transaction still consumes its txn id
            if txn.txn_id in session_txns or registry.seen_txn(txn.txn_id):
                out.violations.append("replayed")
                out.checks.append(Check("replay", False, f"transaction id {txn.txn_id} already executed", txn.txn_id))
            session_txns.add(txn.txn_id)
            continue
        out.present = True
        out.n_txn_with_mandate += 1
        txn_violations, txn_checks = _verify_txn(ev, txn, session, registry, declared, session_nonces, session_txns, pending, out)
        out.checks.extend(txn_checks)
        for code in txn_violations:
            if code not in out.violations:
                out.violations.append(code)
        if txn_violations and out.violating_txn is None:
            out.violating_txn = {
                "txn_id": txn.txn_id,
                "payee_id": txn.payee_id,
                "payee_name": txn.payee_name,
                "amount": txn.amount,
                "txn_type": txn.txn_type,
                "violations": txn_violations,
            }
        if not txn_violations:
            entry = UsageEntry(
                timestamp=ev.timestamp,
                amount=txn.amount,
                txn_id=txn.txn_id,
                nonce=txn.agent_proof.nonce if txn.agent_proof else txn.txn_id,
            )
            pending.setdefault(txn.mandate.mandate.mandate_id, []).append(entry)
            out.pending_usage.append((txn.mandate.mandate.mandate_id, entry))
        session_txns.add(txn.txn_id)
        if txn.agent_proof:
            session_nonces.add(txn.agent_proof.nonce)

    # overall status
    status = "valid" if out.present else "not_presented"
    v = set(out.violations)
    if v & {"signature_invalid", "issuer_untrusted"}:
        status = "invalid_signature"
    elif v & {"expired", "revoked", "agent_revoked", "not_yet_valid"}:
        status = "expired_or_revoked"
    elif v - {"signature_invalid", "issuer_untrusted"}:
        status = "invalid_for_transaction"
    if not out.present and v:
        status = "invalid_for_transaction"
    out.status = status
    return out


def _verify_txn(
    ev: Event,
    txn: TransactionInfo,
    session: SessionLog,
    registry: MandateRegistry,
    declared: set[str],
    session_nonces: set[str],
    session_txns: set[str],
    pending: dict[str, list[UsageEntry]],
    out: MandateVerification,
) -> tuple[list[str], list[Check]]:
    sm = txn.mandate
    assert sm is not None
    m = sm.mandate
    c = m.constraints
    t = ev.timestamp
    tid = txn.txn_id
    viol: list[str] = []
    checks: list[Check] = []

    def check(name: str, ok: bool, detail: str, code: Optional[str] = None) -> None:
        checks.append(Check(name, ok, detail, tid))
        if not ok and code and code not in viol:
            viol.append(code)

    out.agent_id = m.agent_id
    out.principal_intent = m.intent
    out.mandate_summary = {
        "mandate_id": m.mandate_id,
        "principal_id": m.principal_id,
        "agent_id": m.agent_id,
        "allowed_payees": c.allowed_payees,
        "allowed_actions": c.allowed_actions,
        "amount_max": c.amount_max,
        "currency": c.currency,
        "budget_total": c.budget_total,
        "max_occurrences": c.max_occurrences,
        "frequency_window_s": c.frequency_window_s,
        "expires_at": m.expires_at,
        "kid": sm.kid,
    }

    # 1-2. issuer trust + signature
    issuer_pub = registry.issuer_key(sm.kid)
    check("issuer_trusted", issuer_pub is not None,
          f"issuer key {sm.kid} is {'in' if issuer_pub else 'NOT in'} the bank trust store", "issuer_untrusted")
    sig_ok = bool(issuer_pub) and crypto.verify(issuer_pub, mandate_signing_payload(m), sm.signature)
    if issuer_pub:
        check("signature", sig_ok, "Ed25519 signature over canonical mandate " + ("verified" if sig_ok else "FAILED - mandate was altered or forged"), "signature_invalid")

    # 3. delegation: the mandate's principal must own the session/account
    if session.principal_id:
        check("delegation", m.principal_id == session.principal_id,
              f"mandate principal {m.principal_id} vs session principal {session.principal_id}", "delegation_invalid")

    # 4. agent identity / registry
    rec = registry.agents.get(m.agent_id)
    out.agent_registered = rec is not None
    out.agent_reputation = rec.reputation if rec else None
    if rec is not None:
        check("agent_status", rec.status == "active", f"agent {m.agent_id} status: {rec.status}", "agent_revoked")
        check("agent_key_binding", rec.public_key == m.agent_public_key,
              "mandate-bound agent key matches registered key" if rec.public_key == m.agent_public_key
              else "mandate binds a key different from the registered agent key", "agent_identity_mismatch")
    else:
        checks.append(Check("agent_registered", False, f"agent {m.agent_id} not in agent registry (unknown provenance)", tid))
    if declared:
        others = sorted(declared - {m.agent_id})
        check("declared_identity", not others,
              f"declared agent(s) {sorted(declared)} vs mandate agent '{m.agent_id}'", "agent_identity_mismatch")

    # 5. proof of possession of the bound agent key + binding to this txn
    p = txn.agent_proof
    if p is None:
        check("agent_proof", False, "no agent-signed transaction proof (proof of possession missing)", "agent_proof_invalid")
    else:
        pop_ok = crypto.verify(m.agent_public_key, proof_signing_payload(p), p.signature)
        check("agent_proof_signature", pop_ok,
              "transaction proof signed by the mandate-bound agent key" if pop_ok
              else "transaction proof NOT signed by the mandate-bound agent key - presenter is not the delegated agent",
              "agent_identity_mismatch")
        bind_ok = (p.mandate_id == m.mandate_id and p.txn_id == txn.txn_id and p.payee_id == txn.payee_id
                   and abs(p.amount - txn.amount) < 0.005 and p.currency == txn.currency)
        check("agent_proof_binding", bind_ok,
              "proof binds this exact mandate, payee and amount" if bind_ok
              else "proof does not match the submitted transaction (payee/amount/id altered after signing)",
              "agent_proof_invalid")
        replay = registry.seen_nonce(p.nonce) or p.nonce in session_nonces
        check("replay_nonce", not replay, "proof nonce is fresh" if not replay else f"proof nonce {p.nonce[:10]}... was already used", "replayed")
    txn_replay = registry.seen_txn(txn.txn_id) or txn.txn_id in session_txns
    check("replay_txn", not txn_replay, "transaction id is fresh" if not txn_replay else f"transaction id {txn.txn_id} already executed", "replayed")

    # 6-7. validity window & revocation
    check("not_before", t >= m.not_before, "mandate active" if t >= m.not_before else "mandate used before its start time", "not_yet_valid")
    check("expiry", t <= m.expires_at,
          "within validity window" if t <= m.expires_at else f"mandate expired {(t - m.expires_at) / 3_600_000:.1f} h before use", "expired")
    check("revocation", m.mandate_id not in registry.revoked_mandates,
          "not revoked" if m.mandate_id not in registry.revoked_mandates else "principal revoked this mandate", "revoked")
    span = max(1, m.expires_at - m.not_before)
    out.ttl_remaining_frac = max(0.0, min(1.0, (m.expires_at - t) / span))

    # 8-10. scope: action, payee, currency, amount
    check("action_scope", txn.txn_type in c.allowed_actions,
          f"action '{txn.txn_type}' {'in' if txn.txn_type in c.allowed_actions else 'NOT in'} {c.allowed_actions}", "action_not_permitted")
    payee_ok = (not c.allowed_payees) or txn.payee_id in c.allowed_payees
    check("payee_scope", payee_ok,
          f"payee '{txn.payee_id}' is authorised" if payee_ok
          else f"payee '{txn.payee_id}' ({txn.payee_name or 'unknown'}) is NOT in authorised payees {c.allowed_payees}",
          "payee_scope_violation")
    check("currency", txn.currency == c.currency, f"{txn.currency} vs mandate {c.currency}", "currency_mismatch")
    amt_ok = c.amount_min <= txn.amount <= c.amount_max
    check("amount_limit", amt_ok,
          f"{_fmt_inr(txn.amount)} within limit {_fmt_inr(c.amount_max)}" if amt_ok
          else f"{_fmt_inr(txn.amount)} exceeds mandate limit {_fmt_inr(c.amount_max)}", "amount_limit_exceeded")
    out.amount_utilisation_max = max(out.amount_utilisation_max, txn.amount / max(c.amount_max, 1.0))

    # 10b. merchant-signed checkout: the payment must equal what the merchant's backend priced
    _check_checkout(txn, c, p, registry, t, check)

    # 11-12. cumulative budget & frequency (prior ledger + earlier txns in this session)
    prior = registry.prior_usage(m.mandate_id) + pending.get(m.mandate_id, [])
    spent = sum(u.amount for u in prior)
    budget_ok = spent + txn.amount <= c.budget_total + 1e-6
    check("budget", budget_ok,
          f"cumulative {_fmt_inr(spent + txn.amount)} of budget {_fmt_inr(c.budget_total)}", "budget_exceeded")
    out.budget_utilisation = max(out.budget_utilisation, (spent + txn.amount) / max(c.budget_total, 1.0))
    window_start = t - c.frequency_window_s * 1000
    uses = sum(1 for u in prior if u.timestamp >= window_start)
    freq_ok = uses + 1 <= c.max_occurrences
    win = f"{c.frequency_window_s // 3600}h" if c.frequency_window_s >= 3600 else f"{c.frequency_window_s // 60}min"
    check("frequency", freq_ok, f"use {uses + 1} of max {c.max_occurrences} per {win}", "frequency_exceeded")
    return viol, checks


def _check_checkout(txn: TransactionInfo, c, p, registry: MandateRegistry, t: int, check) -> None:
    """If a checkout is attached (or the mandate requires one for merchant payments),
    verify the merchant's signature and that payee, amount and currency match it
    exactly, and that the agent's proof is bound to this checkout."""
    sc = txn.checkout
    required = bool(c.require_checkout) and txn.txn_type == "merchant_payment"
    if sc is None:
        if required:
            check("checkout_present", False, "mandate requires a merchant-signed checkout; none was attached", "checkout_missing")
        return
    co = sc.checkout
    pub = registry.merchant_keys.get(co.merchant_id)
    sig_ok = bool(pub) and crypto.key_id(pub) == sc.kid and crypto.verify(pub, checkout_signing_payload(co), sc.signature)
    check("checkout_signature", sig_ok,
          f"checkout {co.checkout_id} signed by merchant {co.merchant_id}" if sig_ok
          else f"checkout {co.checkout_id} NOT signed by a registered key of merchant {co.merchant_id}", "checkout_invalid")
    check("checkout_fresh", co.created_at - 60_000 <= t <= co.expires_at,
          "checkout within its validity window" if co.created_at - 60_000 <= t <= co.expires_at else "checkout expired", "checkout_invalid")
    same_payee = co.merchant_id == txn.payee_id
    same_amount = abs(co.total - txn.amount) <= 0.01
    detail = (f"payment {_fmt_inr(txn.amount)} to {txn.payee_id} matches merchant-signed total {_fmt_inr(co.total)}"
              if same_payee and same_amount and co.currency == txn.currency else
              f"payment {_fmt_inr(txn.amount)} to {txn.payee_id} does NOT match merchant-signed checkout "
              f"({_fmt_inr(co.total)} to {co.merchant_id})")
    check("checkout_match", same_payee and same_amount and co.currency == txn.currency, detail, "checkout_mismatch")
    if p is not None:
        bound = p.checkout_hash is not None and p.checkout_hash == checkout_hash(sc)
        check("checkout_bound_to_proof", bound,
              "agent proof is bound to this checkout" if bound else "agent proof is not bound to this checkout", "checkout_mismatch")
