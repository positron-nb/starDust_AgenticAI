"""Legitimate shopping agent acting within its signed mandate (live, over HTTP).

    python agents/legitimate_agent/run.py [--base-url http://127.0.0.1:8000] [--variant legit|over_limit]

Uses the deterministic offline planner unless AEGIS_LLM_BASE_URL points at an OpenAI-compatible server
(e.g. a local open-source model), in which case the run log reports planner=llm.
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
ap.add_argument("--variant", default="legit", choices=["legit", "over_limit"])
a = ap.parse_args()
log = run_shopping_agent(a.base_url, os.environ.get("AEGIS_ADMIN_TOKEN", "aegis-demo-admin"), variant=a.variant)
print(json.dumps({"session_id": log.session_id, "steps": log.steps, "result": log.result}, indent=1))
