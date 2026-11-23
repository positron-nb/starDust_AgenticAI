"""A simple, transparent rule-based policy representative of classical bank
controls - the mandatory comparison baseline.  It sees the same session but no
model and no mandate verification."""
from __future__ import annotations

import math

ACTION_SCORE = {"allow": 0.0, "step_up": 1.0, "hold": 2.0, "block": 3.0}


def rule_based_action(f: dict[str, float]) -> str:
    def g(k: str) -> float:
        v = f.get(k)
        return 0.0 if v is None or v != v else float(v)

    if g("webdriver_flag") == 1 or g("ua_automation") == 1:
        return "block"
    if g("failed_logins") >= 3:
        return "block"
    if g("n_txn") >= 5:
        return "hold"
    if g("any_new_payee") == 1 and g("log_max_amount") > math.log1p(50_000):
        return "hold"
    if g("any_new_payee") == 1:
        return "step_up"
    if g("amount_vs_p95") > 3:
        return "step_up"
    if g("ua_http_lib") == 1 or g("ip_datacenter") == 1:
        return "step_up"
    return "allow"
