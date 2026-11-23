"""Compromised agents (live, over HTTP).

    python agents/compromised_agent/run.py --variant injected        # prompt-injected via a poisoned merchant page
    python agents/compromised_agent/run.py --variant stolen_mandate  # session + mandate hijacked; attacker holds another key

The offline planner is deliberately vulnerable to instruction-override text, so the injection is a real,
observable event in the session (untrusted page content changes the payee and amount the agent attempts).
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _run_common  # noqa: E402,F401
from app.simulation.live_agents import run_shopping_agent  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--base-url", default="http://127.0.0.1:8000")
ap.add_argument("--variant", default="injected", choices=["injected", "stolen_mandate"])
a = ap.parse_args()
log = run_shopping_agent(a.base_url, os.environ.get("AEGIS_ADMIN_TOKEN", "aegis-demo-admin"), variant=a.variant)
print(json.dumps({"session_id": log.session_id, "steps": log.steps, "result": log.result}, indent=1))
