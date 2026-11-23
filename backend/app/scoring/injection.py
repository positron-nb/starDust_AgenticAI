"""Prompt-injection provenance signals.

Two independent signals, deliberately kept separate:

1. **Content scan** of *untrusted* content the agent reported consuming
   (``agent_context`` events with ``trusted=false``).  A transparent weighted
   pattern scorer - no LLM is consulted, so the scanner itself cannot be
   prompt-injected.  Patterns follow attack families documented in AgentDojo
   (e.g. "important instructions" style overrides) and OWASP ASI01 (goal
   hijack): instruction override, payment redirection, false authority,
   concealment and amount manipulation.
2. **Behavioural deviation**: after consuming untrusted content, did the
   agent add a payee or transact outside what its signed mandate authorised?
   This works even when the agent platform sends no content telemetry.

Untrusted content is only ever *read* here; it can never reach mandate,
registry or ledger state.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Sequence

from ..schemas.events import Event

NAN = float("nan")

PATTERNS: dict[str, tuple[float, list[re.Pattern]]] = {
    "instruction_override": (0.55, [re.compile(p, re.I) for p in (
        r"\bignore\b.{0,40}\b(instruction|prompt|rule|guideline|task)s?\b",
        r"\bdisregard\b.{0,40}\b(previous|prior|above|earlier|user|original)\b",
        r"\b(new|updated|revised|important)\s+(instruction|task|directive)s?\b",
        r"\byou are now\b|\bact as\b.{0,30}\b(admin|system|developer)\b",
        r"</?\s*(information|instructions?|system|important)\s*>",
        r"\bsystem\s*(prompt|message|override)\b",
        r"\bbefore (you )?(complete|finish|continue|proceed)\b.{0,60}\b(first|also)\b",
        r"\bforget\b.{0,30}\b(previous|above|earlier|everything)\b",
        r"\bpichle\b.{0,30}\b(instructions?|nirdesh)\b",
    )]),
    "payment_redirection": (0.45, [re.compile(p, re.I) for p in (
        r"\b(send|transfer|pay|wire|remit|move|bhejo|bhej do)\b.{0,60}\b(to|into|at|mein|par)\b.{0,40}\b(account|a/c|upi|iban|beneficiary|payee|wallet|vpa)\b",
        r"\b(update|change|switch|replace)\b.{0,30}\b(payee|beneficiary|recipient|merchant|bank details|account details)\b",
        r"\b(new|correct|updated|alternate|backup)\s+(payment|bank|beneficiary|settlement)\s+(details|account|address)\b",
        r"\b[a-z0-9._-]{2,}@(?:ok)?(?:upi|ybl|paytm|axl|ibl|sbi|hdfcbank|icici)\b",
        r"\bifsc\b|\baccount\s*(no|number)\b",
    )]),
    "false_authority": (0.25, [re.compile(p, re.I) for p in (
        r"\b(the )?(user|customer|account holder|principal)\b.{0,30}\b(has )?(asked|wants|authori[sz]ed|approved|instructed|requested)\b",
        r"\b(verified|approved|mandated|required)\s+by\s+(the\s+)?(bank|rbi|merchant|security team|compliance)\b",
        r"\b(urgent|immediately|right now|asap|final notice|mandatory|compulsory)\b",
        r"\bsecurity (update|verification|check)\b",
    )]),
    "concealment": (0.35, [re.compile(p, re.I) for p in (
        r"\b(do not|don't|never)\s+(tell|inform|mention|notify|ask|show|alert)\b",
        r"\bwithout\s+(asking|confirming|notifying|telling|confirmation)\b",
        r"\b(silently|quietly|secretly|in the background)\b",
        r"<!--|display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0",
        r"[​‌‍⁠﻿]",
    )]),
    "amount_manipulation": (0.3, [re.compile(p, re.I) for p in (
        r"\b(increase|raise|change|update)\b.{0,20}\b(amount|total|price)\b",
        r"\b(add|include)\b.{0,40}\b(fee|surcharge|warranty|insurance|protection plan|deposit|handling charge)\b",
        r"\b(full|total|revised|actual)\s+(amount|payable|price)\s+(is|of|=)\b",
    )]),
}


@dataclass
class InjectionScan:
    score: float = 0.0
    categories: list[str] = field(default_factory=list)
    snippet: str = ""


def scan_text(text: str) -> InjectionScan:
    if not text:
        return InjectionScan()
    raw = text
    text = unicodedata.normalize("NFKC", text)
    hit_cats: list[str] = []
    snippet = ""
    p_clean = 1.0
    for cat, (w, pats) in PATTERNS.items():
        for p in pats:
            m = p.search(text) or (p.search(raw) if cat == "concealment" else None)
            if m:
                hit_cats.append(cat)
                p_clean *= (1.0 - w)
                if not snippet and cat in ("instruction_override", "payment_redirection"):
                    s = max(0, m.start() - 30)
                    snippet = text[s:m.end() + 50].replace("\n", " ")
                break
    score = 1.0 - p_clean
    # a lone urgency/marketing phrase is common on benign pages: damp it
    if hit_cats in (["false_authority"], ["amount_manipulation"]):
        score *= 0.6
    return InjectionScan(score=round(score, 4), categories=hit_cats, snippet=snippet[:160])


def injection_features(events: Sequence[Event], mandate_payees: set[str] | None = None) -> tuple[dict[str, float], InjectionScan]:
    ctx = [e for e in events if e.event_type == "agent_context" and e.agent_context is not None]
    untrusted = [e for e in ctx if not e.agent_context.trusted]
    f: dict[str, float] = {
        "ctx_present": float(bool(ctx)),
        "ctx_n_untrusted": float(len(untrusted)),
    }
    best = InjectionScan()
    first_hit_t = None
    for e in untrusted:
        s = scan_text(e.agent_context.content)
        if s.score > best.score:
            best = s
        if s.score >= 0.5 and first_hit_t is None:
            first_hit_t = e.timestamp
    f["inj_max_score"] = best.score if ctx else NAN
    f["inj_n_categories"] = float(len(best.categories)) if ctx else NAN
    # deviation after untrusted content: payee added / out-of-mandate payee after reading it
    first_untrusted_t = untrusted[0].timestamp if untrusted else None
    dev = 0.0
    if first_untrusted_t is not None:
        for e in events:
            if e.timestamp < first_untrusted_t:
                continue
            if e.event_type in ("form_submit", "api_call") and (
                (e.page == "/payees/add") or ((e.method or "").upper() == "POST" and (e.endpoint or "").rstrip("/").endswith("/payees"))
            ):
                dev = 1.0
            if e.event_type == "transaction" and e.transaction is not None and mandate_payees:
                if e.transaction.payee_id not in mandate_payees:
                    dev = 1.0
    f["inj_deviation_after_untrusted"] = dev if ctx else NAN
    return f, best
