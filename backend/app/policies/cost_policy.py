"""Cost-aware action selection using the official Perfios cost matrix.

    E[cost | a] = (1 - p) * C_legit[a] + p * f_fraud[a] * exposure

The action with the minimum expected cost is chosen, subject to deterministic
security gates (a hard mandate failure always blocks).  A single log-odds
bias ``b`` is tuned on the *validation* split to correct residual
mis-calibration of p; it is never tuned on test data.
"""
from __future__ import annotations

import math

from ..config import ACTIONS, COST_FRAUD_FRACTION, COST_LEGIT, NOTIONAL_ACCESS_EXPOSURE_INR

FRICTION_ORDER = {a: i for i, a in enumerate(ACTIONS)}


def exposure_amount(total_txn_amount: float, has_txn: bool) -> float:
    return float(total_txn_amount) if has_txn else NOTIONAL_ACCESS_EXPOSURE_INR


def expected_costs(p_fraud: float, exposure: float) -> dict[str, float]:
    p = min(max(p_fraud, 0.0), 1.0)
    return {a: (1 - p) * COST_LEGIT[a] + p * COST_FRAUD_FRACTION[a] * exposure for a in ACTIONS}


def shift_probability(p: float, bias: float) -> float:
    if bias == 0.0:
        return p
    p = min(max(p, 1e-6), 1 - 1e-6)
    z = math.log(p / (1 - p)) + bias
    return 1.0 / (1.0 + math.exp(-z))


def choose_action(p_fraud: float, exposure: float, bias: float = 0.0) -> tuple[str, dict[str, float]]:
    costs = expected_costs(shift_probability(p_fraud, bias), exposure)
    action = min(ACTIONS, key=lambda a: (round(costs[a], 6), FRICTION_ORDER[a]))
    return action, costs


def realised_cost(action: str, malicious: bool, exposure: float) -> float:
    return COST_FRAUD_FRACTION[action] * exposure if malicious else COST_LEGIT[action]
