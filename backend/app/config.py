"""Central configuration for AEGIS-KYA.

Every tunable constant that affects a decision lives here so that it can be
cited in the technical report and changed in one place.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT / "backend"
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
SPLITS_DIR = DATA_DIR / "splits"
METADATA_DIR = DATA_DIR / "metadata"
MODELS_DIR = ROOT / "models"
RESULTS_DIR = ROOT / "results"
DOCS_DIR = ROOT / "docs"

# Runtime state (live demo).  Never committed.
RUNTIME_DIR = Path(os.environ.get("AEGIS_RUNTIME_DIR", ROOT / "runtime"))
SECRETS_DIR = Path(os.environ.get("AEGIS_SECRETS_DIR", BACKEND_DIR / "secrets"))
BANK_DB_PATH = RUNTIME_DIR / "bank.sqlite3"
AUDIT_LOG_PATH = RUNTIME_DIR / "audit_log.jsonl"

ACTOR_CLASSES = ("human", "scripted_bot", "llm_agent")
ACTIONS = ("allow", "step_up", "hold", "block")

# ---------------------------------------------------------------------------
# Official cost matrix (Perfios problem statement, page 6).  Legitimate costs
# are flat INR; fraudulent costs are a fraction of the amount at risk.
# ---------------------------------------------------------------------------
COST_LEGIT = {"allow": 0.0, "step_up": 20.0, "hold": 150.0, "block": 500.0}
COST_FRAUD_FRACTION = {"allow": 1.0, "step_up": 0.30, "hold": 0.10, "block": 0.0}

# Documented assumption: a session with no monetary transaction (e.g. a
# credential-stuffing login run, a balance scrape) still exposes the account.
# We price that exposure at a notional amount so the cost matrix is defined.
# Set to 0 to recover the literal matrix.  See docs/TECHNICAL_REPORT.md §2.
NOTIONAL_ACCESS_EXPOSURE_INR = float(os.environ.get("AEGIS_NOTIONAL_EXPOSURE", 2000.0))

# Probability floors applied by deterministic security gates.  A hard mandate
# failure means the transaction is, by definition, not authorised by the
# principal, so the session is treated as compromised regardless of the ML
# score.  The floor only feeds the trust score; the action is forced to block.
GATE_FRAUD_FLOOR = {
    "signature_invalid": 0.99,
    "issuer_untrusted": 0.99,
    "agent_identity_mismatch": 0.98,
    "agent_proof_invalid": 0.98,
    "replayed": 0.98,
    "revoked": 0.97,
    "expired": 0.95,
    "payee_scope_violation": 0.97,
    "amount_limit_exceeded": 0.96,
    "budget_exceeded": 0.95,
    "frequency_exceeded": 0.93,
    "currency_mismatch": 0.93,
    "action_not_permitted": 0.95,
    "not_yet_valid": 0.93,
    "delegation_invalid": 0.97,
    "agent_revoked": 0.98,
    "checkout_missing": 0.93,
    "checkout_invalid": 0.97,
    "checkout_mismatch": 0.96,
}

# Latency budget from the problem statement.
LATENCY_BUDGET_MS = 100.0

RANDOM_SEED = 20261123
