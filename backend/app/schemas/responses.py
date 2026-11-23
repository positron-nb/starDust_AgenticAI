"""Output schema of ``POST /api/v1/score-session``."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ReasonCode(BaseModel):
    code: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    direction: Literal["risk", "trust"]
    message: str
    evidence: dict = Field(default_factory=dict)


class MandateCheck(BaseModel):
    check: str
    passed: bool
    detail: str


class TrustComponents(BaseModel):
    """0-100 sub-scores shown as evidence (higher = safer)."""

    delegation_validity: Optional[float] = None  # None when no agent / no mandate
    mandate_scope: Optional[float] = None
    behavioural_consistency: float
    transaction_risk: float
    provenance: float


class ExpectedCosts(BaseModel):
    allow: float
    step_up: float
    hold: float
    block: float


class ScoreResponse(BaseModel):
    session_id: str
    actor_class: Literal["human", "scripted_bot", "llm_agent"]
    actor_probabilities: dict[str, float]
    declared_agent: bool
    agent_trust_score: int = Field(..., ge=0, le=100)
    fraud_probability: float
    model_fraud_probability: float
    action: Literal["allow", "step_up", "hold", "block"]
    decision_basis: Literal["security_gate", "expected_cost", "policy_floor"]
    reason_codes: list[str]
    reasons: list[ReasonCode]
    mandate_status: Literal[
        "not_presented", "valid", "invalid_signature", "invalid_for_transaction", "expired_or_revoked"
    ]
    mandate_checks: list[MandateCheck]
    trust_components: TrustComponents
    exposure_amount: float
    expected_costs: ExpectedCosts
    counterfactual_without_mandate: Optional[dict] = None
    scoring_latency_ms: float
    model_version: str
