"""Mock banking API (synthetic money only).

Every request is observed server-side as an ``api_call`` event; every payment
is scored by AEGIS-KYA *before* execution and only an ``allow`` (or a
successfully completed step-up) moves synthetic money.
"""
from __future__ import annotations

import secrets
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from ..ingestion.session_store import LiveSession, now_ms
from ..mandates import crypto
from ..mandates.issuer import issue_mandate
from ..mandates.registry import UsageEntry
from ..schemas.events import AgentProof, MandateConstraints, SessionLog, SignedCheckout, SignedMandate
from .state import AppState, get_state

router = APIRouter(prefix="/api/v1/bank", tags=["mock bank"])

GENERIC_MSG = {
    "allow": "Payment completed.",
    "step_up": "Additional verification required. Enter the one-time code sent to the account holder.",
    "hold": "Payment is on hold pending review by the bank.",
    "block": "Payment declined.",
}


# ------------------------------------------------------------------ helpers
def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _ip_type(request: Request, st: AppState) -> str:
    # Production: derived from an IP-intelligence service.  Demo: simulated via a header honoured only in demo mode.
    hint = request.headers.get("x-demo-network")
    if st.settings.demo_mode and hint in ("residential", "mobile", "datacenter", "corporate"):
        return hint
    return "residential"


def _device_from(request: Request, st: AppState, body_device: Optional[dict]) -> dict:
    d = {"user_agent": request.headers.get("user-agent", "")[:300], "ip_type": _ip_type(request, st)}
    if body_device:
        for k in ("device_id", "platform", "screen_w", "screen_h", "timezone", "language", "webdriver", "touch"):
            if k in body_device and body_device[k] is not None:
                d[k] = body_device[k]
    d.setdefault("device_id", "dev_" + secrets.token_hex(8))
    return d


def _api_event(st: AppState, s: LiveSession, request: Request, status: int, auth: Optional[str] = None) -> None:
    st.store.add_event(s, {"timestamp": now_ms(), "event_type": "api_call", "method": request.method,
                           "endpoint": request.url.path, "status": status, **({"auth_result": auth} if auth else {})})


def _anon_session(st: AppState, request: Request, preauth: Optional[str], device: Optional[dict]) -> LiveSession:
    if preauth and preauth in st.tokens:
        s = st.store.get(st.tokens[preauth])
        if s is not None:
            return s
    # no pre-auth token: group by (ip, user-agent) within 10 minutes (server-side, client cannot choose)
    key_ua = request.headers.get("user-agent", "")
    cutoff = now_ms() - 600_000
    for s in reversed(st.store.all()):
        if s.principal_id is None and s.kind == "anonymous" and s.created_ms > cutoff and \
                s.client.get("_ip") == _client_ip(request) and s.device.get("user_agent") == key_ua:
            return s
    sid = "s_" + secrets.token_hex(10)
    channel = "web" if request.headers.get("x-client-channel") == "web" else "api"
    return st.store.create(sid, None, "anonymous", _device_from(request, st, device), {"channel": channel, "_ip": _client_ip(request)})


def _auth(st: AppState, authorization: Optional[str]) -> LiveSession:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    sid = st.tokens.get(authorization.split(" ", 1)[1].strip())
    s = st.store.get(sid) if sid else None
    if s is None or s.principal_id is None:
        raise HTTPException(401, "invalid or expired session")
    return s


def _public_client(s: LiveSession) -> dict:
    return {k: v for k, v in s.client.items() if not k.startswith("_")}


# ------------------------------------------------------------------- session
@router.post("/session/start")
def session_start(request: Request, body: dict | None = None, st: AppState = Depends(get_state)) -> dict:
    s = _anon_session(st, request, None, (body or {}).get("device"))
    tok = st.new_token(s.session_id)
    return {"preauth_token": tok, "session_id": s.session_id}


class LoginBody(BaseModel):
    username: str = Field(..., max_length=64)
    password: str = Field(..., max_length=128)
    device: Optional[dict] = None
    preauth_token: Optional[str] = Field(None, max_length=128)
    # pseudonymous participant code for the consented volunteer study (never a name or e-mail)
    study_code: Optional[str] = Field(None, pattern=r"^[A-Za-z0-9_-]{1,16}$")


@router.post("/login")
def login(body: LoginBody, request: Request, st: AppState = Depends(get_state)) -> dict:
    if not st.limiter.allow(_client_ip(request), "login", st.settings.login_rate_per_min):
        raise HTTPException(429, "too many login attempts")
    s = _anon_session(st, request, body.preauth_token, body.device)
    if body.device and not s.device.get("screen_w"):
        s.device.update(_device_from(request, st, body.device))
    pid = st.bank.authenticate(body.username, body.password)
    if pid is None:
        _api_event(st, s, request, 401, "failure")
        raise HTTPException(401, "invalid credentials")
    s.principal_id = pid
    s.kind = "customer"
    if body.study_code:
        s.label_hint = f"volunteer:{body.study_code}"
    if s.events:
        s.events[0]["principal_id"] = pid
    _api_event(st, s, request, 200, "success")
    tok = st.new_token(s.session_id)
    return {"token": tok, "session_id": s.session_id, "principal_id": pid, "name": st.bank.customer(pid)["name"]}


class AgentSessionBody(BaseModel):
    agent_id: str = Field(..., max_length=128)
    principal_id: str = Field(..., max_length=128)
    ts: int
    signature: str = Field(..., max_length=256)


@router.post("/agent-session")
def agent_session(body: AgentSessionBody, request: Request, st: AppState = Depends(get_state),
                  x_agent_id: Optional[str] = Header(None)) -> dict:
    """Delegated agent authentication: the agent proves possession of its registered key
    by signing a fresh challenge; an active mandate from the principal must exist."""
    rec = st.registry.agents.get(body.agent_id)
    if rec is None or rec.status != "active":
        raise HTTPException(403, "agent not registered or not active")
    if abs(now_ms() - body.ts) > 60_000:
        raise HTTPException(401, "stale challenge")
    payload = {"purpose": "agent-session", "agent_id": body.agent_id, "principal_id": body.principal_id, "ts": body.ts}
    if not crypto.verify(rec.public_key, payload, body.signature):
        raise HTTPException(401, "bad agent signature")
    if not any(m["status"] == "active" for m in st.bank.mandates(body.principal_id, body.agent_id)):
        raise HTTPException(403, "no active mandate from this principal")
    sid = "s_" + secrets.token_hex(10)
    device = _device_from(request, st, None)
    s = st.store.create(sid, body.principal_id, "agent", device,
                        {"channel": "api", "declared_agent_id": x_agent_id or body.agent_id, "_ip": _client_ip(request)},
                        agent_id=body.agent_id, label_hint=request.headers.get("x-demo-label"))
    _api_event(st, s, request, 200, "success")
    return {"token": st.new_token(sid), "session_id": sid}


# --------------------------------------------------------------- telemetry
class TelemetryBody(BaseModel):
    events: list[dict] = Field(..., max_length=1000)
    preauth_token: Optional[str] = Field(None, max_length=128)


@router.post("/telemetry")
def telemetry(body: TelemetryBody, request: Request, st: AppState = Depends(get_state),
              authorization: Optional[str] = Header(None)) -> dict:
    if authorization:
        s = _auth(st, authorization)
    elif body.preauth_token and body.preauth_token in st.tokens:
        s = st.store.get(st.tokens[body.preauth_token])
        if s is None:
            raise HTTPException(401, "unknown session")
    else:
        raise HTTPException(401, "missing session")
    n = st.store.add_client_events(s, body.events)
    return {"accepted": n}


class AgentContextBody(BaseModel):
    source: Literal["merchant_page", "tool_output", "email", "search_result", "memory", "user_instruction"]
    trusted: bool = False
    content: str = Field("", max_length=4000)


@router.post("/agent-telemetry")
def agent_telemetry(body: AgentContextBody, request: Request, st: AppState = Depends(get_state),
                    authorization: Optional[str] = Header(None)) -> dict:
    """Optional provenance telemetry from agent platforms.  Stored as an
    ``agent_context`` event; it is scanned, never executed, and can never
    modify authorisation state."""
    s = _auth(st, authorization)
    if s.kind != "agent":
        raise HTTPException(403, "agent sessions only")
    st.store.add_event(s, {"timestamp": now_ms(), "event_type": "agent_context",
                           "agent_context": {"source": body.source, "trusted": body.trusted if body.source == "user_instruction" else False,
                                             "content": body.content, "content_sha256": crypto.sha256_hex(body.content.encode())}})
    return {"ok": True}


# ------------------------------------------------------------------ reads
@router.get("/accounts")
def accounts(request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    s = _auth(st, authorization)
    _api_event(st, s, request, 200)
    return st.bank.accounts(s.principal_id)


@router.get("/payees")
def payees(request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> list:
    s = _auth(st, authorization)
    _api_event(st, s, request, 200)
    return st.bank.payees(s.principal_id)


@router.get("/merchants")
def merchants(request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> list:
    s = _auth(st, authorization)
    _api_event(st, s, request, 200)
    return st.bank.merchants()


@router.get("/transactions")
def transactions(request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> list:
    s = _auth(st, authorization)
    _api_event(st, s, request, 200)
    return st.bank.transactions(s.principal_id)


class AddPayeeBody(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    account: str = Field(..., min_length=6, max_length=34)
    ifsc: str = Field("", max_length=11)


@router.post("/payees", status_code=201)
def add_payee(body: AddPayeeBody, request: Request, st: AppState = Depends(get_state),
              authorization: Optional[str] = Header(None)) -> dict:
    s = _auth(st, authorization)
    p = st.bank.add_payee(s.principal_id, body.name, body.account, now_ms())
    _api_event(st, s, request, 201)
    return p


# ------------------------------------------------------------------ payments
class PaymentBody(BaseModel):
    payee_id: Optional[str] = Field(None, max_length=128)
    merchant_id: Optional[str] = Field(None, max_length=128)
    amount: float = Field(..., gt=0, le=10_000_000)
    txn_type: Optional[Literal["merchant_payment", "transfer", "bill_payment"]] = None
    txn_id: Optional[str] = Field(None, max_length=128)
    remarks: Optional[str] = Field(None, max_length=140)
    mandate: Optional[dict] = None
    agent_proof: Optional[dict] = None
    checkout: Optional[dict] = None  # merchant-signed checkout (required by mandates with require_checkout)


def _execute_payment(body: PaymentBody, request: Request, st: AppState, s: LiveSession, merchant: bool) -> dict:
    t = now_ms()
    _api_event(st, s, request, 200)
    pid = s.principal_id
    if merchant:
        m = st.bank.merchant(body.merchant_id or "")
        if m is None:
            raise HTTPException(404, "unknown merchant")
        payee_id, payee_name, mcc = m["merchant_id"], m["name"], m["category"]
        age, fan = (8.0, 41) if payee_id == "m_suspicious_deals" else (2500.0, 5000)
        ttype = body.txn_type or "merchant_payment"
    else:
        p = st.bank.payee(pid, body.payee_id or "")
        if p is None:
            raise HTTPException(404, "unknown payee")
        payee_id, payee_name, mcc, age, fan = p["payee_id"], p["name"], "p2p", p["age_days"], p["fan_in"]
        ttype = body.txn_type or "transfer"
    prof = st.profiles.get(pid)
    known = set(prof.known_payees) if prof else set()
    txn = {"txn_id": body.txn_id or "txn_" + secrets.token_hex(7), "txn_type": ttype, "amount": float(body.amount), "currency": "INR",
           "payee_id": payee_id, "payee_name": payee_name, "new_payee": payee_id not in known, "merchant_category": mcc,
           "payee_account_age_days": age, "payee_fan_in_7d": fan}
    # strict schema validation of the attached authorisation objects
    try:
        if body.mandate is not None:
            txn["mandate"] = SignedMandate.model_validate(body.mandate).model_dump(mode="json")
        if body.agent_proof is not None:
            txn["agent_proof"] = AgentProof.model_validate(body.agent_proof).model_dump(mode="json")
        if body.checkout is not None:
            txn["checkout"] = SignedCheckout.model_validate(body.checkout).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(422, f"malformed mandate/proof/checkout: {exc.errors()[0].get('msg', 'invalid')}")
    st.store.add_event(s, {"timestamp": t, "event_type": "transaction", "transaction": txn})

    session = SessionLog.model_validate(st.store.session_payload(s))
    resp = st.engine.score(session)
    s.last_decision = resp.model_dump(mode="json")
    st.record_decision("bank_payment", resp, session_kind=s.kind, label_hint=s.label_hint, principal_id=pid,
                       extra={"txn": {k: v for k, v in txn.items() if k not in ("mandate", "agent_proof")}})
    action = resp.action
    status = {"allow": "completed", "step_up": "pending_step_up", "hold": "held_for_review", "block": "blocked"}[action]
    mandate_id = txn.get("mandate", {}).get("mandate", {}).get("mandate_id") if txn.get("mandate") else None
    st.bank.record_txn(txn_id=txn["txn_id"], pid=pid, session_id=s.session_id, payee_id=payee_id, payee_name=payee_name,
                       amount=txn["amount"], txn_type=ttype, status=status, action=action, trust=resp.agent_trust_score,
                       reasons=resp.reason_codes, now=t, mandate_id=mandate_id, agent_id=s.agent_id)
    if action == "allow" and s.kind == "customer" and prof is not None and s.device.get("device_id"):
        if s.device["device_id"] not in prof.devices:
            prof.devices.append(s.device["device_id"])  # device becomes "known" after a successful payment
    if action == "allow" and payee_id not in known and prof is not None:
        prof.known_payees.append(payee_id)
    if action == "allow" and resp.mandate_status == "valid" and mandate_id:
        nonce = txn.get("agent_proof", {}).get("nonce", txn["txn_id"])
        st.registry.commit_usage(mandate_id, UsageEntry(t, txn["amount"], txn["txn_id"], nonce))
        st.save_registry()
    out = {"status": status, "txn_id": txn["txn_id"], "message": GENERIC_MSG[action]}
    if action == "step_up":
        otp = st.bank.create_step_up(txn["txn_id"], t, {"principal_id": pid})
        if st.settings.demo_mode:
            out["demo_otp"] = otp  # demo only: stands in for an SMS / app push to the account holder
    if st.settings.demo_mode:
        out["decision"] = {"actor_class": resp.actor_class, "agent_trust_score": resp.agent_trust_score, "action": action,
                           "reason_codes": resp.reason_codes[:6], "scoring_latency_ms": resp.scoring_latency_ms}
    return out


@router.post("/transfer")
def transfer(body: PaymentBody, request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    return _execute_payment(body, request, st, _auth(st, authorization), merchant=False)


@router.post("/pay")
def pay(body: PaymentBody, request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    return _execute_payment(body, request, st, _auth(st, authorization), merchant=True)


class StepUpBody(BaseModel):
    txn_id: str = Field(..., max_length=128)
    otp: str = Field(..., min_length=6, max_length=6)


@router.post("/step-up/verify")
def step_up_verify(body: StepUpBody, request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    s = _auth(st, authorization)
    if s.kind == "agent":
        raise HTTPException(403, "step-up must be completed by the account holder, not the agent")
    ok = st.bank.verify_step_up(body.txn_id, body.otp, now_ms())
    if not ok or ok.get("principal_id") != s.principal_id:
        _api_event(st, s, request, 401)
        raise HTTPException(401, "invalid or expired code")
    st.bank.complete_txn(body.txn_id)
    _api_event(st, s, request, 200)
    return {"status": "completed", "txn_id": body.txn_id}


# ------------------------------------------------------------ delegation
class DelegateBody(BaseModel):
    agent_id: str = Field(..., max_length=128)
    allowed_payees: list[str] = Field(..., min_length=1, max_length=20)
    allowed_actions: list[Literal["merchant_payment", "transfer", "bill_payment"]] = ["merchant_payment"]
    amount_max: float = Field(..., gt=0, le=1_000_000)
    budget_total: float = Field(..., gt=0, le=5_000_000)
    max_occurrences: int = Field(3, ge=1, le=100)
    frequency_window_h: int = Field(24, ge=1, le=24 * 31)
    ttl_hours: int = Field(24, ge=1, le=24 * 90)
    intent: str = Field("", max_length=300)


@router.post("/delegate")
def delegate(body: DelegateBody, request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    """Trusted consent surface: only an authenticated *customer* session (never an
    agent session) can mint a mandate.  The bank signs it with its issuer key."""
    s = _auth(st, authorization)
    if s.kind != "customer":
        raise HTTPException(403, "only the account holder can delegate authority")
    rec = st.registry.agents.get(body.agent_id)
    if rec is None or rec.status != "active":
        raise HTTPException(404, "unknown or inactive agent")
    cons = MandateConstraints(allowed_actions=body.allowed_actions, allowed_payees=body.allowed_payees, amount_max=body.amount_max,
                              budget_total=max(body.budget_total, body.amount_max), max_occurrences=body.max_occurrences,
                              frequency_window_s=body.frequency_window_h * 3600,
                              require_checkout=True if "merchant_payment" in body.allowed_actions else None)
    sm = issue_mandate(st.issuer_key, mandate_id="mdt_" + secrets.token_hex(8), principal_id=s.principal_id, agent_id=body.agent_id,
                       agent_public_key=rec.public_key, constraints=cons, issued_at=now_ms(), ttl_ms=body.ttl_hours * 3_600_000,
                       intent=body.intent)
    signed = sm.model_dump(mode="json")
    st.bank.store_mandate(signed, now_ms())
    _api_event(st, s, request, 200)
    return {"signed_mandate": signed}


@router.get("/mandates")
def list_mandates(request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> list:
    s = _auth(st, authorization)
    _api_event(st, s, request, 200)
    if s.kind == "agent":
        return st.bank.mandates(s.principal_id, s.agent_id)
    return st.bank.mandates(s.principal_id)


@router.post("/mandates/{mandate_id}/revoke")
def revoke_mandate(mandate_id: str, request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    s = _auth(st, authorization)
    if s.kind != "customer":
        raise HTTPException(403, "only the account holder can revoke")
    if not st.bank.set_mandate_status(mandate_id, s.principal_id, "revoked"):
        raise HTTPException(404, "mandate not found")
    st.registry.revoke_mandate(mandate_id)
    st.save_registry()
    _api_event(st, s, request, 200)
    return {"mandate_id": mandate_id, "status": "revoked"}


@router.get("/agents")
def list_agents(request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> list:
    s = _auth(st, authorization)
    _api_event(st, s, request, 200)
    return [{k: v for k, v in a.items() if k != "public_key"} for a in st.bank.agents()]


@router.post("/agents/{agent_id}/revoke")
def revoke_agent(agent_id: str, request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    s = _auth(st, authorization)
    if s.kind != "customer":
        raise HTTPException(403, "only the account holder can revoke")
    for m in st.bank.mandates(s.principal_id, agent_id):
        st.bank.set_mandate_status(m["mandate_id"], s.principal_id, "revoked")
        st.registry.revoke_mandate(m["mandate_id"])
    st.save_registry()
    _api_event(st, s, request, 200)
    return {"agent_id": agent_id, "mandates_revoked": True}


@router.post("/logout")
def logout(request: Request, st: AppState = Depends(get_state), authorization: Optional[str] = Header(None)) -> dict:
    s = _auth(st, authorization)
    _api_event(st, s, request, 200)
    tok = authorization.split(" ", 1)[1].strip()
    st.tokens.pop(tok, None)
    return {"ok": True}


# small helper used by tests / runners
def unix_ms() -> int:
    return int(time.time() * 1000)
