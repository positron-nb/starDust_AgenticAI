"""CPU latency benchmark of the complete local scoring path.

Measures, per session, the time from raw JSON payload to final decision:
schema validation -> feature extraction -> mandate verification (Ed25519)
-> actor + risk models -> security gates -> cost policy -> reason codes.
Network time is excluded by construction (in-process).  A second pass goes
through the FastAPI stack in-process (TestClient) to include HTTP parsing and
serialisation, still without network.

    python scripts/benchmark_latency.py [--repeat 3]
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time

import numpy as np

from _common import ROOT
from _data import iter_sessions, load_world

from app.features.extractor import extract  # noqa: E402
from app.models.bundle import ModelBundle, to_matrix  # noqa: E402
from app.schemas.events import SessionLog  # noqa: E402
from app.scoring.engine import ScoringEngine  # noqa: E402


def cpu_name() -> str:
    try:
        if sys.platform == "win32":
            import subprocess
            out = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
                                 capture_output=True, text=True, timeout=20).stdout.strip()
            if out:
                return out
    except Exception:
        pass
    return platform.processor() or platform.machine()


def pct(xs, q):
    return round(float(np.percentile(xs, q)), 3)


def summarise(xs):
    return {"n": len(xs), "mean": round(statistics.fmean(xs), 3), "p50": pct(xs, 50), "p95": pct(xs, 95), "p99": pct(xs, 99),
            "max": round(max(xs), 3)}


def hist(xs, bins=40):
    hi = float(np.percentile(xs, 99.5))
    counts, edges = np.histogram(np.clip(xs, 0, hi), bins=bins, range=(0, hi))
    return {"edges": [round(float(e), 2) for e in edges], "counts": [int(c) for c in counts], "clipped_above_ms": round(hi, 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--api-sample", type=int, default=600)
    args = ap.parse_args()
    bundle = ModelBundle.load(ROOT / "models" / "aegis_bundle.joblib")
    profiles, registry = load_world()
    engine = ScoringEngine(bundle, profiles, registry)
    import pandas as pd
    lab = pd.read_csv(ROOT / "data" / "raw" / "labels_main.csv", keep_default_na=False)
    test_ids = set(lab[lab.split == "test"].session_id)
    payloads = [r for r in iter_sessions("main") if r["session_id"] in test_ids] + list(iter_sessions("hard"))
    sizes = [len(p["events"]) for p in payloads]
    for p in payloads[:50]:  # warm-up
        engine.score(p, audit=False)

    lat = []
    for _ in range(args.repeat):
        for p in payloads:
            t = time.perf_counter()
            engine.score(p, audit=False)
            lat.append((time.perf_counter() - t) * 1000)

    # per-stage breakdown on a sample
    stages = {"validate": [], "features+mandate": [], "models": [], "policy+reasons(total-rest)": []}
    for p in payloads[:400]:
        t0 = time.perf_counter()
        s = SessionLog.model_validate(p)
        t1 = time.perf_counter()
        ex = extract(s, profiles, registry)
        t2 = time.perf_counter()
        row = ex.row()
        bundle.actor.raw_proba(to_matrix([row], bundle.actor.features))
        for m in (bundle.risk_full, bundle.risk_behaviour, bundle.risk_transaction, bundle.risk_no_mandate):
            m.proba_pos(to_matrix([row], m.features))
        bundle.risk_full.contributions(to_matrix([row], bundle.risk_full.features))
        t3 = time.perf_counter()
        t4s = time.perf_counter()
        engine.score(s, audit=False)
        t4 = time.perf_counter()
        stages["validate"].append((t1 - t0) * 1000)
        stages["features+mandate"].append((t2 - t1) * 1000)
        stages["models"].append((t3 - t2) * 1000)
        stages["policy+reasons(total-rest)"].append(max(0.0, (t4 - t4s) * 1000 - (t3 - t1) * 1000))

    # through the FastAPI stack, in-process (no network)
    os.environ.setdefault("AEGIS_RUNTIME_DIR", str(ROOT / "runtime" / "bench"))
    from fastapi.testclient import TestClient
    from app.api.main import app
    api_lat = []
    with TestClient(app) as c:
        for p in payloads[: args.api_sample]:
            body = json.dumps(p)
            t = time.perf_counter()
            r = c.post("/api/v1/score-session", content=body, headers={"Content-Type": "application/json"})
            api_lat.append((time.perf_counter() - t) * 1000)
            assert r.status_code == 200, r.text[:200]
    out = {
        "description": f"in-process (no network), {len(payloads)} test+hard sessions x {args.repeat} passes; LightGBM n_jobs=4",
        "machine": {"cpu": cpu_name(), "logical_cpus": os.cpu_count(), "python": platform.python_version(), "os": platform.platform()},
        "session_events": {"median": int(np.median(sizes)), "p95": int(np.percentile(sizes, 95)), "max": int(max(sizes))},
        "engine": summarise(lat),
        "api_inprocess": summarise(api_lat) | {"note": "FastAPI + JSON (de)serialisation + audit log write, TestClient, no network"},
        "stages_ms_mean": {k: round(statistics.fmean(v), 3) for k, v in stages.items()},
        "histogram": hist(lat),
        "budget_ms": 100.0,
        "meets_budget_p95": pct(lat, 95) < 100.0 and pct(api_lat, 95) < 100.0,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    res = ROOT / "results"
    res.mkdir(exist_ok=True)
    (res / "latency_benchmark.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    # refresh the results summary table with the measured latency
    from evaluate_models import summary_table
    summary_table(json.loads((res / "metrics.json").read_text()))


if __name__ == "__main__":
    main()
