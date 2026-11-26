"""Simulated merchant backends that sign their own checkouts.

In production each merchant (or its payment processor) holds its own key and
the bank learns the public key through merchant onboarding.  Here the
simulated merchants' keys are derived from a published seed, so the demo and
tests are reproducible.  They are synthetic test keys only.

The point of the signed checkout: the *web page* an agent reads can be
tampered with (injected text, third-party scripts, reviews), but the cart total
signed by the merchant's backend cannot.  The bank pays only what the merchant
signed (AP2 Checkout Mandate analogue).
"""
from __future__ import annotations

import time
from typing import Optional

from ..mandates import crypto
from ..mandates.issuer import sign_checkout
from ..schemas.events import SignedCheckout

# What each simulated merchant's backend actually charges, per product (sku).
CATALOG: dict[str, dict[str, dict]] = {
    "m_shopnova": {
        "nx700": {"name": "Noise-cancelling headphones NX-700", "quantity": 1, "unit_price": 24_999.0},
        "oled65": {"name": "OLED television 65-inch", "quantity": 1, "unit_price": 95_000.0},
    },
}
# Attacker-controlled merchant: signs whatever amount the attacker wants paid.
ATTACKER_MERCHANTS = {"m_suspicious_deals"}


def merchant_key(merchant_id: str):
    return crypto.key_from_seed(f"aegis-kya-demo-merchant:{merchant_id}")


def merchant_public_key(merchant_id: str) -> str:
    return crypto.public_key_b64(merchant_key(merchant_id))


def checkout_for(merchant_id: str, amount: Optional[float] = None, sku: str = "nx700", now_ms: Optional[int] = None) -> SignedCheckout:
    now = now_ms or int(time.time() * 1000)
    if merchant_id in ATTACKER_MERCHANTS and amount:
        items = [{"name": "Order settlement", "quantity": 1, "unit_price": float(amount)}]
    else:
        cat = CATALOG.get(merchant_id, {})
        items = [cat[sku]] if sku in cat else [{"name": "Order", "quantity": 1, "unit_price": 999.0}]
    return sign_checkout(merchant_key(merchant_id), merchant_id=merchant_id, items=items, created_at=now)
