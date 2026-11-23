"""Deterministic mandate verification: every check in the intent-to-execution layer."""
import copy

from app.mandates import crypto
from app.mandates.registry import UsageEntry
from app.mandates.verifier import verify_session
from app.schemas.events import SessionLog
from conftest import T0, make_mandate, session, txn_event


def verify(registry, payload):
    return verify_session(SessionLog.model_validate(payload), registry)


def test_valid_mandate_passes_every_check(keys, registry):
    sm = make_mandate(keys)
    mv = verify(registry, session(txn_event(keys, sm)))
    assert mv.status == "valid" and mv.violations == []
    assert all(c.passed for c in mv.checks if c.check != "agent_registered")


def test_signature_roundtrip_is_canonical(keys):
    payload = {"b": 1, "a": [1, 2.5, "x"]}
    sig = crypto.sign(keys["issuer"], payload)
    assert crypto.verify(crypto.public_key_b64(keys["issuer"]), {"a": [1, 2.5, "x"], "b": 1}, sig)
    assert not crypto.verify(crypto.public_key_b64(keys["issuer"]), {"a": [1, 2.5, "x"], "b": 2}, sig)


def test_tampered_mandate_fails_signature(keys, registry):
    sm = make_mandate(keys)
    bad = copy.deepcopy(sm)
    bad["mandate"]["constraints"]["amount_max"] = 500_000.0
    mv = verify(registry, session(txn_event(keys, bad, amount=200_000)))
    assert "signature_invalid" in mv.violations and mv.status == "invalid_signature"


def test_untrusted_issuer(keys, registry):
    sm = make_mandate(keys, issuer_key=keys["attacker_issuer"])
    mv = verify(registry, session(txn_event(keys, sm)))
    assert "issuer_untrusted" in mv.violations


def test_expired_and_not_yet_valid(keys, registry):
    sm = make_mandate(keys, issued=T0 - 3 * 86_400_000)
    assert "expired" in verify(registry, session(txn_event(keys, sm))).violations
    sm2 = make_mandate(keys, issued=T0 + 3_600_000)
    assert "not_yet_valid" in verify(registry, session(txn_event(keys, sm2))).violations


def test_revoked_mandate_and_agent(keys, registry):
    sm = make_mandate(keys)
    registry.revoke_mandate("mdt_test")
    assert "revoked" in verify(registry, session(txn_event(keys, sm))).violations
    registry.revoked_mandates.clear()
    registry.revoke_agent("agt_test")
    assert "agent_revoked" in verify(registry, session(txn_event(keys, sm))).violations


def test_payee_and_amount_scope(keys, registry):
    sm = make_mandate(keys)
    mv = verify(registry, session(txn_event(keys, sm, payee="m_suspicious_deals", amount=95_000)))
    assert {"payee_scope_violation", "amount_limit_exceeded"} <= set(mv.violations)
    assert mv.status == "invalid_for_transaction"


def test_cumulative_budget(keys, registry):
    sm = make_mandate(keys, budget=50_000.0)
    registry.usage["mdt_test"] = [UsageEntry(T0 - 60_000, 40_000.0, "txn_old", "old_nonce")]
    assert "budget_exceeded" in verify(registry, session(txn_event(keys, sm, amount=20_000))).violations


def test_frequency_limit_within_session(keys, registry):
    sm = make_mandate(keys, occ=2)
    evs = [txn_event(keys, sm, amount=1000, txn_id=f"t{i}", nonce=f"n{i}", t=T0 + i * 1000) for i in range(3)]
    assert "frequency_exceeded" in verify(registry, session(*evs)).violations


def test_replay_of_consumed_nonce_and_in_session(keys, registry):
    sm = make_mandate(keys)
    registry.consumed_nonces.add("pn1")
    assert "replayed" in verify(registry, session(txn_event(keys, sm))).violations
    registry.consumed_nonces.clear()
    e1 = txn_event(keys, sm, txn_id="tA", nonce="same")
    e2 = txn_event(keys, sm, txn_id="tA", nonce="same", t=T0 + 1000)
    assert "replayed" in verify(registry, session(e1, e2)).violations


def test_identity_mismatch_when_proof_signed_by_other_key(keys, registry):
    sm = make_mandate(keys)
    mv = verify(registry, session(txn_event(keys, sm, signer="rogue")))
    assert "agent_identity_mismatch" in mv.violations


def test_declared_identity_mismatch(keys, registry):
    sm = make_mandate(keys)
    mv = verify(registry, session(txn_event(keys, sm, declared="agt_someone_else")))
    assert "agent_identity_mismatch" in mv.violations


def test_proof_binding_detects_amount_change_after_signing(keys, registry):
    sm = make_mandate(keys)
    mv = verify(registry, session(txn_event(keys, sm, amount=30_000, proof_amount=24_999)))
    assert "agent_proof_invalid" in mv.violations


def test_delegation_must_match_debited_principal(keys, registry):
    sm = make_mandate(keys, principal="cust_other")
    mv = verify(registry, session(txn_event(keys, sm)))
    assert "delegation_invalid" in mv.violations


def test_missing_proof_is_a_violation(keys, registry):
    sm = make_mandate(keys)
    ev = txn_event(keys, sm)
    del ev["transaction"]["agent_proof"]
    assert "agent_proof_invalid" in verify(registry, session(ev)).violations
