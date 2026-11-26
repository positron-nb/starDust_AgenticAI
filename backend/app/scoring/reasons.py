"""Reason-code catalogue and ranking.

Ranking order: (1) deterministic security-gate failures, (2) prompt-injection
provenance, (3) actor/provenance findings, (4) model-driven factors ranked by
TreeSHAP log-odds contribution, (5) trust evidence.  Every decision is
guaranteed at least one reason.
"""
from __future__ import annotations

from ..schemas.responses import ReasonCode

CATALOGUE: dict[str, tuple[str, str, str]] = {
    # code: (severity, direction, plain-language message)
    "FORGED_OR_TAMPERED_MANDATE": ("critical", "risk", "The mandate's signature does not verify: it was altered after issue or forged."),
    "UNTRUSTED_MANDATE_ISSUER": ("critical", "risk", "The mandate was signed by a key the bank does not trust."),
    "INVALID_DELEGATION": ("critical", "risk", "The mandate was granted by a different customer than the account being debited."),
    "AGENT_REVOKED": ("critical", "risk", "The agent's registration has been revoked."),
    "AGENT_IDENTITY_MISMATCH": ("critical", "risk", "The presenting agent cannot prove it holds the key the customer delegated to."),
    "AGENT_PROOF_INVALID": ("critical", "risk", "The agent's transaction proof is missing or does not match this transaction."),
    "MANDATE_NOT_YET_VALID": ("high", "risk", "The mandate was used before its start time."),
    "MANDATE_EXPIRED": ("high", "risk", "The mandate had expired when the transaction was attempted."),
    "MANDATE_REVOKED": ("critical", "risk", "The customer revoked this mandate."),
    "ACTION_OUTSIDE_MANDATE": ("high", "risk", "The transaction type is not one the customer authorised."),
    "PAYEE_SCOPE_VIOLATION": ("critical", "risk", "The payee is not among the payees the customer authorised."),
    "CURRENCY_MISMATCH": ("high", "risk", "The transaction currency differs from the mandate currency."),
    "AMOUNT_LIMIT_EXCEEDED": ("critical", "risk", "The amount exceeds the customer's per-transaction limit."),
    "CUMULATIVE_BUDGET_EXCEEDED": ("high", "risk", "Cumulative spend under this mandate would exceed the authorised budget."),
    "FREQUENCY_LIMIT_EXCEEDED": ("high", "risk", "More transactions than the mandate allows in its time window."),
    "REPLAYED_MANDATE": ("critical", "risk", "A previously used authorisation (nonce or transaction id) was re-submitted."),
    "MERCHANT_CHECKOUT_MISSING": ("high", "risk", "The mandate requires a merchant-signed checkout, but none was attached."),
    "CHECKOUT_SIGNATURE_INVALID": ("critical", "risk", "The checkout is not signed by the merchant's registered key, or has expired."),
    "CHECKOUT_MISMATCH": ("critical", "risk", "The payment does not match the merchant-signed checkout (amount or payee was changed)."),
    "POSSIBLE_PROMPT_INJECTION": ("high", "risk", "The agent consumed untrusted content with injection markers and then deviated from its mandate."),
    "AUTOMATED_SCRIPT_DETECTED": ("medium", "risk", "Interaction timing and input patterns match scripted automation."),
    "LLM_AGENT_DETECTED": ("info", "risk", "Interaction pattern matches an LLM-driven agent (not malicious by itself)."),
    "UNDECLARED_AUTOMATION": ("high", "risk", "Automation detected, but no agent identity or mandate was presented."),
    "UNKNOWN_AGENT_PROVENANCE": ("medium", "risk", "The agent is not in the bank's agent registry."),
    "UNUSUAL_AMOUNT": ("medium", "risk", "Amount is unusual for this customer's history."),
    "UNUSUAL_NEW_PAYEE": ("medium", "risk", "Payment to a new or never-before-used payee."),
    "MULE_PAYEE_INDICATORS": ("high", "risk", "Payee account is young and receiving funds from many senders (mule pattern)."),
    "HIGH_TRANSACTION_VELOCITY": ("medium", "risk", "Many transactions in a short time."),
    "STRUCTURING_PATTERN": ("high", "risk", "Amounts sit just below common reporting/review thresholds."),
    "HIGH_RISK_MERCHANT_CATEGORY": ("medium", "risk", "Destination merchant category carries elevated fraud risk."),
    "NEW_DEVICE_OR_CHANNEL": ("medium", "risk", "Device, channel or time of day is new for this customer."),
    "CREDENTIAL_ATTACK_PATTERN": ("high", "risk", "Repeated failed logins / API errors typical of credential attacks."),
    "BEHAVIOUR_ANOMALY": ("medium", "risk", "Interaction timing / input dynamics deviate from legitimate sessions."),
    "NAVIGATION_ANOMALY": ("low", "risk", "Navigation path is unusually direct or repetitive."),
    "DIRECT_API_ACCESS": ("low", "risk", "Banking API called directly without a user interface."),
    "CLIENT_FINGERPRINT_ANOMALY": ("low", "risk", "Client/device attributes are atypical (automation flags, data-centre IP)."),
    "ELEVATED_MODEL_RISK": ("medium", "risk", "Combined model risk is elevated."),
    # trust evidence
    "VALID_SIGNED_MANDATE": ("info", "trust", "Transaction matches a valid, signed customer mandate (payee, amount, budget, frequency, expiry)."),
    "REGISTERED_AGENT": ("info", "trust", "Agent is registered, active and proved possession of its delegated key."),
    "KNOWN_PAYEE": ("info", "trust", "Payee is known from this customer's history."),
    "AMOUNT_CONSISTENT_WITH_HISTORY": ("info", "trust", "Amount is consistent with this customer's history."),
    "KNOWN_DEVICE_AND_CHANNEL": ("info", "trust", "Familiar device and channel for this customer."),
    "CONSISTENT_INTERACTION_PATTERN": ("info", "trust", "Interaction dynamics are consistent with legitimate sessions."),
    "LOW_RISK_PROFILE": ("info", "trust", "No material risk factors found."),
}

GATE_TO_CODE = {
    "signature_invalid": "FORGED_OR_TAMPERED_MANDATE",
    "issuer_untrusted": "UNTRUSTED_MANDATE_ISSUER",
    "delegation_invalid": "INVALID_DELEGATION",
    "agent_revoked": "AGENT_REVOKED",
    "agent_identity_mismatch": "AGENT_IDENTITY_MISMATCH",
    "agent_proof_invalid": "AGENT_PROOF_INVALID",
    "not_yet_valid": "MANDATE_NOT_YET_VALID",
    "expired": "MANDATE_EXPIRED",
    "revoked": "MANDATE_REVOKED",
    "action_not_permitted": "ACTION_OUTSIDE_MANDATE",
    "payee_scope_violation": "PAYEE_SCOPE_VIOLATION",
    "currency_mismatch": "CURRENCY_MISMATCH",
    "amount_limit_exceeded": "AMOUNT_LIMIT_EXCEEDED",
    "budget_exceeded": "CUMULATIVE_BUDGET_EXCEEDED",
    "frequency_exceeded": "FREQUENCY_LIMIT_EXCEEDED",
    "replayed": "REPLAYED_MANDATE",
    "checkout_missing": "MERCHANT_CHECKOUT_MISSING",
    "checkout_invalid": "CHECKOUT_SIGNATURE_INVALID",
    "checkout_mismatch": "CHECKOUT_MISMATCH",
}
SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

# feature -> (risk code, trust code)
_GROUPS: list[tuple[tuple[str, ...], str, str | None]] = [
    (("amount_z", "amount_vs_p95", "log_max_amount", "log_total_amount", "amount_vs_balance"), "UNUSUAL_AMOUNT", "AMOUNT_CONSISTENT_WITH_HISTORY"),
    (("any_new_payee", "frac_new_payee", "payee_unknown_to_history", "n_payees_added", "secs_payee_add_to_txn", "n_distinct_payees"), "UNUSUAL_NEW_PAYEE", "KNOWN_PAYEE"),
    (("payee_age_min_days", "payee_fan_in_max"), "MULE_PAYEE_INDICATORS", None),
    (("n_txn", "txn_per_min", "min_txn_gap_s", "same_payee_repeat", "recent_txn_24h", "has_txn"), "HIGH_TRANSACTION_VELOCITY", None),
    (("structuring_hits",), "STRUCTURING_PATTERN", None),
    (("mcc_risk_max", "mcc_novel"), "HIGH_RISK_MERCHANT_CATEGORY", None),
    (("device_known", "channel_novel", "device_changes", "off_hours"), "NEW_DEVICE_OR_CHANNEL", "KNOWN_DEVICE_AND_CHANNEL"),
    (("failed_logins", "login_attempts", "api_error_rate"), "CREDENTIAL_ATTACK_PATTERN", None),
    (("inj_", "ctx_"), "POSSIBLE_PROMPT_INJECTION", None),
    (("n_api", "api_ratio", "direct_api_ratio", "n_distinct_endpoints"), "DIRECT_API_ACCESS", None),
    (("ua_", "webdriver_flag", "touch_device", "screen_", "ip_"), "CLIENT_FINGERPRINT_ANOMALY", None),
    (("n_pages", "n_unique_pages", "page_revisit_ratio", "nav_bigram_entropy", "deep_link_entry", "dwell_",
      "time_to_first_interaction_s", "first_txn_offset_s"), "NAVIGATION_ANOMALY", None),
    (("mv_",), "ELEVATED_MODEL_RISK", None),
    (("profile_missing", "principal_uses_agents"), "ELEVATED_MODEL_RISK", None),
]


def _v(row: dict, k: str, default: float = 0.0) -> float:
    x = row.get(k)
    return default if x is None or x != x else float(x)


# A model-ranked reason is only emitted when the plain-language fact it states
# is actually true for this session; the evidence carries the values.
FACTS: dict[str, tuple] = {
    "UNUSUAL_AMOUNT": (lambda r: _v(r, "has_txn") == 1 and (_v(r, "amount_z") > 1.0 or _v(r, "amount_vs_p95") > 1.0 or _v(r, "amount_vs_balance") > 0.3),
                       ("amount_z", "amount_vs_p95", "amount_vs_balance")),
    "UNUSUAL_NEW_PAYEE": (lambda r: _v(r, "any_new_payee") == 1 or _v(r, "payee_unknown_to_history") > 0 or _v(r, "n_payees_added") > 0,
                          ("any_new_payee", "payee_unknown_to_history", "n_payees_added", "secs_payee_add_to_txn")),
    "MULE_PAYEE_INDICATORS": (lambda r: (_v(r, "payee_age_min_days", 1e9) < 120 and r.get("payee_age_min_days") is not None)
                              or _v(r, "payee_fan_in_max") >= 10 and _v(r, "payee_age_min_days", 1e9) < 400,
                              ("payee_age_min_days", "payee_fan_in_max")),
    "HIGH_TRANSACTION_VELOCITY": (lambda r: _v(r, "n_txn") >= 3 or _v(r, "txn_per_min") > 1.0, ("n_txn", "txn_per_min", "min_txn_gap_s")),
    "STRUCTURING_PATTERN": (lambda r: _v(r, "structuring_hits") > 0, ("structuring_hits",)),
    "HIGH_RISK_MERCHANT_CATEGORY": (lambda r: _v(r, "mcc_risk_max") >= 0.5, ("mcc_risk_max",)),
    "NEW_DEVICE_OR_CHANNEL": (lambda r: r.get("device_known") == 0.0 or _v(r, "channel_novel") == 1 or _v(r, "off_hours") == 1,
                              ("device_known", "channel_novel", "off_hours")),
    "CREDENTIAL_ATTACK_PATTERN": (lambda r: _v(r, "failed_logins") >= 1 or _v(r, "api_error_rate") > 0.2, ("failed_logins", "api_error_rate")),
    "DIRECT_API_ACCESS": (lambda r: _v(r, "direct_api_ratio") >= 0.5, ("direct_api_ratio", "n_api")),
    "CLIENT_FINGERPRINT_ANOMALY": (lambda r: _v(r, "webdriver_flag") == 1 or _v(r, "ua_automation") == 1 or _v(r, "ua_http_lib") == 1
                                   or _v(r, "ip_datacenter") == 1 or _v(r, "screen_headless_default") == 1,
                                   ("webdriver_flag", "ua_automation", "ua_http_lib", "ip_datacenter", "screen_headless_default")),
    "POSSIBLE_PROMPT_INJECTION": (lambda r: False, ()),  # emitted only by the dedicated provenance rule
    "KNOWN_PAYEE": (lambda r: _v(r, "has_txn") == 1 and _v(r, "any_new_payee") == 0 and _v(r, "payee_unknown_to_history") == 0, ()),
    "AMOUNT_CONSISTENT_WITH_HISTORY": (lambda r: _v(r, "has_txn") == 1 and r.get("amount_z") is not None and _v(r, "amount_z") < 1.5, ("amount_z",)),
    "KNOWN_DEVICE_AND_CHANNEL": (lambda r: r.get("device_known") == 1.0 and _v(r, "channel_novel") == 0, ()),
}


def fact_holds(code: str, row: dict) -> tuple[bool, dict]:
    if code not in FACTS:
        return True, {}
    pred, keys = FACTS[code]
    ev = {k: (round(float(row[k]), 3) if row.get(k) is not None and row[k] == row[k] else None) for k in keys}
    return bool(pred(row)), ev


def feature_group(name: str) -> tuple[str, str | None]:
    for keys, risk, trust in _GROUPS:
        for k in keys:
            if (k.endswith("_") and name.startswith(k)) or name == k:
                return risk, trust
    return "BEHAVIOUR_ANOMALY", "CONSISTENT_INTERACTION_PATTERN"


def make(code: str, evidence: dict | None = None, message: str | None = None) -> ReasonCode:
    sev, direction, msg = CATALOGUE[code]
    return ReasonCode(code=code, severity=sev, direction=direction, message=message or msg, evidence=evidence or {})
