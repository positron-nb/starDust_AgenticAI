"""The mandatory scoring API."""
from __future__ import annotations

from typing import Union

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import ValidationError

from ..schemas.events import Event, SessionLog
from ..schemas.responses import ScoreResponse
from .state import AppState, get_state

router = APIRouter(prefix="/api/v1", tags=["scoring"])

EXAMPLE = {
    "session_id": "demo-session-001",
    "events": [
        {"session_id": "demo-session-001", "timestamp": 1764000000000, "event_type": "api_call", "method": "POST",
         "endpoint": "/api/v1/bank/agent-session", "status": 200, "auth_result": "success", "principal_id": "cust_demo_asha",
         "device": {"device_id": "dev_x", "user_agent": "ShopAssist-Agent/1.4", "ip_type": "datacenter"},
         "client": {"channel": "api", "declared_agent_id": "agt_shopassist"}},
        {"session_id": "demo-session-001", "timestamp": 1764000004200, "event_type": "transaction",
         "transaction": {"txn_id": "txn_1", "txn_type": "merchant_payment", "amount": 4999, "payee_id": "m_shopnova",
                         "merchant_category": "marketplace", "new_payee": False}},
    ],
}


@router.post("/score-session", response_model=ScoreResponse, summary="Score one session's event log",
             description="Accepts either `{session_id, events: [...]}` or a bare time-ordered list of events. Returns actor class, "
                         "Agent Trust Score (0-100, higher is safer), action (allow / step_up / hold / block), ranked reason codes "
                         "and the measured scoring latency (ms, server-side, excluding network).")
def score_session(request: Request, payload: Union[SessionLog, list[Event]] = Body(..., examples=[EXAMPLE]),
                  st: AppState = Depends(get_state)) -> ScoreResponse:
    client = request.client.host if request.client else "unknown"
    if not st.limiter.allow(client, "score", st.settings.score_rate_per_min):
        raise HTTPException(status_code=429, detail="rate limit exceeded")
    try:
        session = payload if isinstance(payload, SessionLog) else SessionLog.from_payload([e.model_dump() for e in payload])
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"invalid session: {str(exc)[:300]}")
    resp = st.engine.score(session)
    st.record_decision("score_api", resp, principal_id=session.principal_id)
    return resp


@router.get("/health", tags=["ops"])
def health(st: AppState = Depends(get_state)) -> dict:
    return {"status": "ok", "model_version": st.engine.bundle.version, "trusted_issuers": len(st.registry.trusted_issuers),
            "registered_agents": len(st.registry.agents)}


@router.get("/model-info", tags=["ops"])
def model_info(st: AppState = Depends(get_state)) -> dict:
    b = st.engine.bundle
    return {"version": b.version, "actor_model": b.actor.name, "risk_model": b.risk_full.name,
            "n_features": {"actor": len(b.actor.features), "risk_full": len(b.risk_full.features)},
            "policy_bias": b.policy_bias, "meta": b.meta}
