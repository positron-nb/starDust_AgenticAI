"""Scripted plain-HTTP bot (card-testing style) against the mock bank.

    python agents/scripted_bot/run.py [--base-url http://127.0.0.1:8000] [--payments 8]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _run_common  # noqa: E402,F401
from app.simulation.live_agents import run_scripted_bot  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--base-url", default="http://127.0.0.1:8000")
ap.add_argument("--payments", type=int, default=8)
a = ap.parse_args()
log = run_scripted_bot(a.base_url, n_payments=a.payments)
print(json.dumps({"session_id": log.session_id, "steps": log.steps, "result": log.result}, indent=1))
