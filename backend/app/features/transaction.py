"""Transaction-risk features: amount deviation from the principal's history,
payee novelty, mule indicators, velocity, structuring and channel/device
consistency.  Labels and generator metadata are never read here."""
from __future__ import annotations

import datetime as dt
import math
from typing import Optional, Sequence

import numpy as np

from ..schemas.events import Event
from .profiles import PrincipalProfile

NAN = float("nan")

MCC_RISK = {
    # high-risk / cash-like destinations
    "gambling": 1.0, "crypto_exchange": 1.0, "money_transfer": 0.9, "gift_cards": 0.9, "p2p": 0.6,
    # medium
    "electronics": 0.5, "jewellery": 0.6, "travel": 0.4, "luxury": 0.5, "marketplace": 0.4,
    # low
    "groceries": 0.1, "utilities": 0.05, "telecom": 0.05, "food_delivery": 0.1, "fuel": 0.1,
    "pharmacy": 0.1, "education": 0.15, "insurance": 0.1, "ecommerce": 0.25, "rail_travel": 0.15,
    "subscriptions": 0.15, "rent": 0.2,
}
STRUCTURING_THRESHOLDS = (10_000, 25_000, 50_000, 100_000, 200_000)


def _is_payee_add(e: Event) -> bool:
    if e.event_type == "form_submit" and e.page == "/payees/add":
        return True
    return e.event_type == "api_call" and (e.method or "").upper() == "POST" and (e.endpoint or "").rstrip("/").endswith("/payees")


def transaction_features(events: Sequence[Event], profile: Optional[PrincipalProfile]) -> dict[str, float]:
    f: dict[str, float] = {}
    txns = [e for e in events if e.event_type == "transaction" and e.transaction is not None]
    adds = [e.timestamp for e in events if _is_payee_add(e)]
    f["has_txn"] = float(bool(txns))
    f["n_txn"] = float(len(txns))
    f["n_payees_added"] = float(len(adds))
    f["profile_missing"] = float(profile is None)
    t0 = events[0].timestamp

    if not txns:
        for k in ("log_total_amount", "log_max_amount", "amount_z", "amount_vs_p95", "any_new_payee", "frac_new_payee",
                  "payee_unknown_to_history", "mcc_risk_max", "mcc_novel", "txn_per_min", "min_txn_gap_s",
                  "same_payee_repeat", "secs_payee_add_to_txn", "structuring_hits", "payee_age_min_days",
                  "payee_fan_in_max", "first_txn_offset_s", "n_distinct_payees", "amount_vs_balance"):
            f[k] = NAN
    else:
        amounts = np.asarray([e.transaction.amount for e in txns], dtype=float)
        f["log_total_amount"] = float(np.log1p(amounts.sum()))
        f["log_max_amount"] = float(np.log1p(amounts.max()))
        if profile is not None:
            f["amount_z"] = (math.log1p(amounts.max()) - profile.amount_log_mu) / max(profile.amount_log_sigma, 0.1)
            f["amount_vs_p95"] = float(amounts.max() / max(profile.amount_p95, 1.0))
            known = set(profile.known_payees)
            f["payee_unknown_to_history"] = float(np.mean([e.transaction.payee_id not in known for e in txns]))
            kmcc = set(profile.known_mcc)
            f["mcc_novel"] = float(np.mean([(e.transaction.merchant_category or "p2p") not in kmcc for e in txns]))
            f["amount_vs_balance"] = float(amounts.sum() / max(profile.balance, 1.0))
        else:
            f["amount_z"] = f["amount_vs_p95"] = f["payee_unknown_to_history"] = f["mcc_novel"] = NAN
            f["amount_vs_balance"] = NAN
        newp = [bool(e.transaction.new_payee) for e in txns]
        f["any_new_payee"] = float(any(newp))
        f["frac_new_payee"] = float(np.mean(newp))
        f["mcc_risk_max"] = max(MCC_RISK.get(e.transaction.merchant_category or "p2p", 0.3) for e in txns)
        tt = [e.timestamp for e in txns]
        span_min = max((tt[-1] - tt[0]) / 60000.0, 1.0)
        f["txn_per_min"] = len(txns) / span_min
        gaps = [(b - a) / 1000.0 for a, b in zip(tt, tt[1:])]
        f["min_txn_gap_s"] = float(min(gaps)) if gaps else NAN
        payees = [e.transaction.payee_id for e in txns]
        f["n_distinct_payees"] = float(len(set(payees)))
        f["same_payee_repeat"] = float(len(payees) - len(set(payees)))
        if adds:
            d = [min((t - a) / 1000.0 for a in adds if a <= t) for t in tt if any(a <= t for a in adds)]
            f["secs_payee_add_to_txn"] = float(min(d)) if d else NAN
        else:
            f["secs_payee_add_to_txn"] = NAN
        hits = 0
        for a in amounts:
            for th in STRUCTURING_THRESHOLDS:
                if 0.9 * th <= a < th:
                    hits += 1
                    break
        f["structuring_hits"] = float(hits)
        ages = [e.transaction.payee_account_age_days for e in txns if e.transaction.payee_account_age_days is not None]
        fans = [e.transaction.payee_fan_in_7d for e in txns if e.transaction.payee_fan_in_7d is not None]
        f["payee_age_min_days"] = float(min(ages)) if ages else NAN
        f["payee_fan_in_max"] = float(max(fans)) if fans else NAN
        f["first_txn_offset_s"] = (tt[0] - t0) / 1000.0

    # device / channel / time-of-day consistency with the principal's history
    dev = next((e.device for e in events if e.device is not None), None)
    cli = next((e.client for e in events if e.client is not None), None)
    if profile is not None:
        f["device_known"] = float(bool(dev and dev.device_id and dev.device_id in set(profile.devices)))
        ch = (cli.channel if cli and cli.channel else "web")
        f["channel_novel"] = float(ch != profile.typical_channel)
        hour = dt.datetime.fromtimestamp(t0 / 1000.0, tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).hour
        f["off_hours"] = float(not (profile.active_hour_start <= hour <= profile.active_hour_end))
        f["recent_txn_24h"] = float(profile.recent_txn_24h)
        f["principal_uses_agents"] = float(profile.uses_agents)
    else:
        f["device_known"] = f["channel_novel"] = f["off_hours"] = NAN
        f["recent_txn_24h"] = f["principal_uses_agents"] = NAN
    return f
