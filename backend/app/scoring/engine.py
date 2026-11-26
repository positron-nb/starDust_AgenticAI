"""AEGIS-KYA scoring engine: one session event log in, one decision out.

Pipeline (all local, CPU):
  validate -> features -> mandate verification (deterministic)
  -> actor model (3-class) -> calibrated risk models -> security gates
  -> expected-cost policy -> ranked reason codes -> audit record

Invariants enforced here (and tested in backend/tests):
  * a hard mandate failure always yields ``block`` - no model output can
    override it;
  * every response has at least one reason code;
  * an LLM is never consulted for the decision.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

import numpy as np

from ..audit.logger import AuditLog
from ..config import ACTOR_CLASSES, GATE_FRAUD_FLOOR
from ..features.extractor import Extracted, extract
from ..features.profiles import ProfileStore
from ..mandates.registry import MandateRegistry
from ..mandates.verifier import HARD_VIOLATIONS
from ..models.bundle import ModelBundle, to_matrix
from ..policies.cost_policy import choose_action, exposure_amount
from ..schemas.events import SessionLog
from ..schemas.responses import ExpectedCosts, MandateCheck, ReasonCode, ScoreResponse, TrustComponents
from . import reasons as R

DELEGATION_CODES = {"issuer_untrusted", "signature_invalid", "delegation_invalid", "agent_revoked", "agent_identity_mismatch",
                    "agent_proof_invalid", "not_yet_valid", "expired", "revoked", "replayed"}
SCOPE_CODES = {"action_not_permitted", "payee_scope_violation", "currency_mismatch", "amount_limit_exceeded",
               "budget_exceeded", "frequency_exceeded", "checkout_missing", "checkout_invalid", "checkout_mismatch"}


class ScoringEngine:
    def __init__(self, bundle: ModelBundle, profiles: ProfileStore, registry: MandateRegistry, audit: Optional[AuditLog] = None):
        self.bundle = bundle
        self.profiles = profiles
        self.registry = registry
        self.audit = audit

    @classmethod
    def from_paths(cls, bundle_path: Path, profiles_path: Path, registry_path: Path, audit: Optional[AuditLog] = None) -> "ScoringEngine":
        reg = MandateRegistry.load(registry_path) if registry_path.exists() else MandateRegistry()
        return cls(ModelBundle.load(bundle_path), ProfileStore.load(profiles_path), reg, audit)

    # ------------------------------------------------------------------ main
    def score(self, payload: Any, *, counterfactual: bool = True, audit: bool = True) -> ScoreResponse:
        t0 = time.perf_counter()
        session = payload if isinstance(payload, SessionLog) else SessionLog.from_payload(payload)
        resp, ex = self._score_validated(session, counterfactual)
        resp.scoring_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        if audit and self.audit is not None:
            self.audit.append({
                "ts_ms": int(time.time() * 1000), "session_id": resp.session_id, "principal_id": session.principal_id,
                "actor_class": resp.actor_class, "trust": resp.agent_trust_score, "p_fraud": resp.fraud_probability,
                "action": resp.action, "basis": resp.decision_basis, "reason_codes": resp.reason_codes,
                "mandate_status": resp.mandate_status, "model_version": resp.model_version,
                "latency_ms": resp.scoring_latency_ms,
                "input_sha256": R_digest(session),
            })
        return resp

    def extract(self, session: SessionLog) -> Extracted:
        return extract(session, self.profiles, self.registry)

    def _score_validated(self, session: SessionLog, counterfactual: bool) -> tuple[ScoreResponse, Extracted]:
        b = self.bundle
        ex = self.extract(session)
        mv = ex.verification
        row = ex.row()

        # --- actor classification (behaviour only; declared identity excluded)
        Xa = to_matrix([row], b.actor.features)
        pa = b.actor.raw_proba(Xa)[0]
        classes = b.actor.classes or list(ACTOR_CLASSES)
        actor_probs = {c: float(round(pa[i], 4)) for i, c in enumerate(classes)}
        actor = max(actor_probs, key=actor_probs.get)

        # --- calibrated risk models
        Xf = to_matrix([row], b.risk_full.features)
        p_model = float(b.risk_full.proba_pos(Xf)[0])
        p_beh = float(b.risk_behaviour.proba_pos(to_matrix([row], b.risk_behaviour.features))[0])
        p_txn = float(b.risk_transaction.proba_pos(to_matrix([row], b.risk_transaction.features))[0])

        # --- deterministic gates
        gate_codes = [v for v in mv.violations if v in HARD_VIOLATIONS]
        floor = max((GATE_FRAUD_FLOOR.get(v, 0.95) for v in gate_codes), default=0.0)
        p_final = max(p_model, floor)

        has_txn = row.get("has_txn", 0.0) == 1.0
        total_amt = sum(e.transaction.amount for e in session.events if e.transaction is not None)
        exposure = exposure_amount(total_amt, has_txn)
        if gate_codes:
            action = "block"
            _, costs = choose_action(p_final, exposure, 0.0)
            basis = "security_gate"
        else:
            action, costs = choose_action(p_model, exposure, b.policy_bias)
            basis = "expected_cost"

        trust = int(round(100.0 * (1.0 - p_final)))
        declared = any(e.client is not None and e.client.declared_agent_id for e in session.events)

        # --- explanation
        reasons = self._reasons(ex, row, actor, actor_probs, declared, gate_codes, Xf, p_model, action)
        comps = self._components(ex, actor_probs, declared, p_beh, p_txn)

        cf = None
        if counterfactual:
            p_nm = float(b.risk_no_mandate.proba_pos(to_matrix([row], b.risk_no_mandate.features))[0])
            a_nm, _ = choose_action(p_nm, exposure, b.policy_bias_no_mandate)
            cf = {"description": "Decision an ML-only system (same features, no mandate verification or security gates) would make",
                  "action": a_nm, "fraud_probability": round(p_nm, 4), "agent_trust_score": int(round(100 * (1 - p_nm)))}

        status = mv.status if mv.status in ("not_presented", "valid", "invalid_signature", "invalid_for_transaction",
                                            "expired_or_revoked") else "invalid_for_transaction"
        resp = ScoreResponse(
            session_id=session.session_id, actor_class=actor, actor_probabilities=actor_probs, declared_agent=declared,
            agent_trust_score=max(0, min(100, trust)), fraud_probability=round(p_final, 4),
            model_fraud_probability=round(p_model, 4), action=action, decision_basis=basis,
            reason_codes=[r.code for r in reasons], reasons=reasons, mandate_status=status,
            mandate_checks=[MandateCheck(check=(f"{c.check}") , passed=c.passed, detail=c.detail) for c in mv.checks][:40],
            trust_components=comps, exposure_amount=round(exposure, 2),
            expected_costs=ExpectedCosts(**{k: round(v, 2) for k, v in costs.items()}),
            counterfactual_without_mandate=cf, scoring_latency_ms=0.0, model_version=b.version,
        )
        return resp, ex

    # ------------------------------------------------------------- reasons
    def _reasons(self, ex: Extracted, row: dict, actor: str, actor_probs: dict, declared: bool, gate_codes: list[str],
                 Xf: np.ndarray, p_model: float, action: str) -> list[ReasonCode]:
        mv = ex.verification
        out: list[ReasonCode] = []
        seen: set[str] = set()

        def add(code: str, evidence: dict | None = None, message: str | None = None) -> None:
            if code not in seen:
                seen.add(code)
                out.append(R.make(code, evidence, message))

        # 1. gates, most severe first; evidence = the failing check's detail
        details = {c.check: c.detail for c in mv.checks if not c.passed}
        check_for = {"payee_scope_violation": "payee_scope", "amount_limit_exceeded": "amount_limit", "expired": "expiry",
                     "signature_invalid": "signature", "issuer_untrusted": "issuer_trusted", "budget_exceeded": "budget",
                     "frequency_exceeded": "frequency", "replayed": "replay_nonce", "agent_identity_mismatch": "agent_proof_signature",
                     "agent_proof_invalid": "agent_proof_binding", "revoked": "revocation", "action_not_permitted": "action_scope",
                     "delegation_invalid": "delegation", "agent_revoked": "agent_status", "currency_mismatch": "currency",
                     "not_yet_valid": "not_before", "checkout_missing": "checkout_present",
                     "checkout_invalid": "checkout_signature", "checkout_mismatch": "checkout_match"}
        for g in sorted(gate_codes, key=lambda v: R.SEVERITY_RANK[R.CATALOGUE[R.GATE_TO_CODE[v]][0]]):
            det = details.get(check_for.get(g, ""), "") or details.get("replay_txn", "") or details.get("declared_identity", "")
            add(R.GATE_TO_CODE[g], {"check": g, "detail": det})

        # 2. prompt-injection provenance
        inj_score = row.get("inj_max_score")
        markers = inj_score is not None and inj_score == inj_score and inj_score >= 0.5
        # deviation = a payee-level departure from the mandate after reading untrusted content
        deviated = row.get("inj_deviation_after_untrusted") == 1.0 or (
            mv.present and bool(set(gate_codes) & {"payee_scope_violation", "action_not_permitted", "checkout_mismatch"})
            and row.get("ctx_n_untrusted", 0) > 0)
        if markers or deviated:
            ev = {"injection_score": round(float(inj_score), 3) if markers else None, "categories": ex.scan.categories,
                  "snippet": ex.scan.snippet, "deviation_after_untrusted_content": bool(deviated)}
            if markers and (deviated or gate_codes):
                msg = "Untrusted content the agent read contained injection markers (" + ", ".join(ex.scan.categories) + \
                      ") and the agent then departed from its mandate."
            elif markers:
                msg = "Untrusted content the agent read contained injection markers (" + ", ".join(ex.scan.categories) + ")."
            else:
                msg = "After reading untrusted content the agent switched to a payee outside its mandate (no explicit injection markers found)."
            add("POSSIBLE_PROMPT_INJECTION", ev, msg)

        # 3. actor / provenance
        p_nonhuman = 1.0 - actor_probs.get("human", 0.0)
        if actor == "scripted_bot":
            add("AUTOMATED_SCRIPT_DETECTED", {"p_scripted_bot": actor_probs.get("scripted_bot")})
        elif actor == "llm_agent":
            add("LLM_AGENT_DETECTED", {"p_llm_agent": actor_probs.get("llm_agent")})
        if p_nonhuman >= 0.5 and not declared and not mv.present:
            add("UNDECLARED_AUTOMATION", {"p_non_human": round(p_nonhuman, 3)})
        if mv.present and not mv.agent_registered:
            add("UNKNOWN_AGENT_PROVENANCE", {"agent_id": mv.agent_id})

        # 4. model factors by TreeSHAP contribution (log-odds)
        contrib = self.bundle.risk_full.contributions(Xf)
        if contrib is not None:
            c = contrib[0][:-1]
            groups: dict[tuple[str, str | None], float] = {}
            for name, val in zip(self.bundle.risk_full.features, c):
                key = R.feature_group(name)
                groups[key] = groups.get(key, 0.0) + float(val)
            ranked = sorted(groups.items(), key=lambda kv: -abs(kv[1]))
            n_risk = 0
            for (risk_code, trust_code), val in ranked:
                if risk_code == "ELEVATED_MODEL_RISK" and gate_codes:
                    continue  # mandate-feature contributions are already explained by the gate reasons
                if val > 0.25 and n_risk < 4 and p_model >= 0.15:
                    ok, ev = R.fact_holds(risk_code, row)
                    if ok:
                        add(risk_code, {"log_odds_contribution": round(val, 3), **ev})
                        n_risk += 1
                elif val < -0.25 and trust_code and action == "allow" and p_model < 0.5:
                    ok, ev = R.fact_holds(trust_code, row)
                    if ok:
                        add(trust_code, {"log_odds_contribution": round(val, 3), **ev})

        # 5. trust evidence
        if mv.present and not mv.violations:
            add("VALID_SIGNED_MANDATE", {"mandate_id": (mv.mandate_summary or {}).get("mandate_id")})
            if mv.agent_registered:
                add("REGISTERED_AGENT", {"agent_id": mv.agent_id, "reputation": mv.agent_reputation})
        if not any(r.direction == "risk" and r.severity != "info" for r in out) and action != "allow":
            add("ELEVATED_MODEL_RISK", {"model_fraud_probability": round(p_model, 3)})
        if not out or (action == "allow" and not any(r.direction == "trust" for r in out)):
            add("LOW_RISK_PROFILE", {"model_fraud_probability": round(p_model, 3)})
        # risk reasons first, then trust evidence
        out.sort(key=lambda r: (r.direction != "risk", R.SEVERITY_RANK[r.severity] if r.direction == "risk" else 0))
        return out

    # ---------------------------------------------------------- components
    def _components(self, ex: Extracted, actor_probs: dict, declared: bool, p_beh: float, p_txn: float) -> TrustComponents:
        mv = ex.verification
        v = set(mv.violations)
        deleg = scope = None
        if mv.present:
            deleg = 0.0 if v & DELEGATION_CODES else (100.0 if mv.agent_registered else 75.0)
            scope = 0.0 if v & SCOPE_CODES else float(np.clip(100 - 20 * mv.amount_utilisation_max, 60, 100))
        if mv.present and mv.agent_registered and not (v & DELEGATION_CODES):
            prov = 50.0 + 50.0 * float(mv.agent_reputation or 0.5)
        elif mv.present:
            prov = 5.0 if v & DELEGATION_CODES else 35.0
        else:
            prov = 100.0 * actor_probs.get("human", 0.0)
            if ex.transaction.get("device_known") == 0.0:
                prov *= 0.7
        return TrustComponents(delegation_validity=deleg, mandate_scope=scope,
                               behavioural_consistency=round(100 * (1 - p_beh), 1), transaction_risk=round(100 * (1 - p_txn), 1),
                               provenance=round(prov, 1))


def R_digest(session: SessionLog) -> str:
    from ..mandates.crypto import canonical_json, sha256_hex
    return sha256_hex(canonical_json(session.model_dump(mode="json", exclude_none=True)))
