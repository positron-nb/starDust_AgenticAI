"""Reproduce every reported number with one command.

    python scripts/run_pipeline.py            # full: data -> features -> models -> evaluation -> latency -> demo
    python scripts/run_pipeline.py --skip-data # reuse the generated dataset
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(script: str, *args: str) -> None:
    t = time.time()
    print(f"\n=== {script} {' '.join(args)}", flush=True)
    subprocess.run([sys.executable, str(HERE / script), *args], check=True, cwd=HERE.parent)
    print(f"=== {script} finished in {time.time() - t:.1f}s", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-data", action="store_true")
    ap.add_argument("--seed", default="20261123")
    a = ap.parse_args()
    if not a.skip_data:
        run("generate_dataset.py", "--seed", a.seed)
    run("train_models.py", "--rebuild-features")
    run("evaluate_models.py")
    run("benchmark_latency.py")
    run("build_demo_scenarios.py")
    print("\nAll results written to results/ and docs/RESULTS_SUMMARY.csv")


if __name__ == "__main__":
    main()
