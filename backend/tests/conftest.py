import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("AEGIS_RUNTIME_DIR", tempfile.mkdtemp(prefix="aegis_test_rt_"))
os.environ.setdefault("AEGIS_SECRETS_DIR", tempfile.mkdtemp(prefix="aegis_test_secrets_"))
os.environ.setdefault("AEGIS_AGENT_KEY_DIR", tempfile.mkdtemp(prefix="aegis_test_keys_"))

from app.mandates import crypto  # noqa: E402
from app.mandates.issuer import issue_mandate, sign_agent_proof  # noqa: E402
from app.mandates.registry import AgentRecord, MandateRegistry  # noqa: E402
from app.schemas.events import MandateConstraints  # noqa: E402

T0 = 1_790_000_000_000


@pytest.fixture()
def keys():
    return {"issuer": crypto.key_from_seed("test-issuer"), "agent": crypto.key_from_seed("test-agent"),
            "rogue": crypto.key_from_seed("test-rogue"), "attacker_issuer": crypto.key_from_seed("test-attacker-issuer")}


@pytest.fixture()
def registry(keys):
    reg = MandateRegistry()
    reg.trust_issuer(crypto.public_key_b64(keys["issuer"]))
    reg.register_agent(AgentRecord("agt_test", crypto.public_key_b64(keys["agent"]), "p", "active", 0.9))
    return reg


def make_mandate(keys, *, amount_max=80_000.0, payees=("m_shopnova",), budget=160_000.0, occ=3, window=86400, issued=T0 - 3_600_000,
                 ttl=86_400_000, principal="cust_1", agent="agt_test", issuer_key=None):
    cons = MandateConstraints(allowed_actions=["merchant_payment"], allowed_payees=list(payees), amount_max=amount_max,
                              budget_total=budget, max_occurrences=occ, frequency_window_s=window)
    return issue_mandate(issuer_key or keys["issuer"], mandate_id="mdt_test", principal_id=principal, agent_id=agent,
                         agent_public_key=crypto.public_key_b64(keys["agent"]), constraints=cons, issued_at=issued, ttl_ms=ttl,
                         intent="buy headphones", nonce="n1").model_dump(mode="json")


def txn_event(keys, sm, *, amount=24_999.0, payee="m_shopnova", t=T0, txn_id="txn_1", nonce="pn1", signer="agent",
              declared="agt_test", proof_amount=None, sid="s_test"):
    proof = sign_agent_proof(keys[signer], mandate_id=sm["mandate"]["mandate_id"], txn_id=txn_id, payee_id=payee,
                             amount=proof_amount if proof_amount is not None else amount, currency="INR",
                             action="merchant_payment", created_at=t, nonce=nonce).model_dump(mode="json")
    return {"session_id": sid, "timestamp": t, "event_type": "transaction", "principal_id": "cust_1",
            "client": {"channel": "api", "declared_agent_id": declared},
            "transaction": {"txn_id": txn_id, "txn_type": "merchant_payment", "amount": amount, "payee_id": payee,
                            "merchant_category": "marketplace", "mandate": sm, "agent_proof": proof}}


def session(*events, sid="s_test"):
    base = [{"session_id": sid, "timestamp": T0 - 5000, "event_type": "api_call", "method": "POST",
             "endpoint": "/api/v1/bank/agent-session", "status": 200, "auth_result": "success", "principal_id": "cust_1",
             "device": {"device_id": "d1", "user_agent": "ShopAssist-Agent/1.4", "ip_type": "datacenter"},
             "client": {"channel": "api", "declared_agent_id": "agt_test"}}]
    return {"session_id": sid, "principal_id": "cust_1", "events": base + list(events)}
