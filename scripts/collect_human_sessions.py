"""Export consented volunteer sessions from a running AEGIS-KYA server.

Workflow (see docs/dataset_card.md and docs/CONSENT_FORM.md):
  1. The volunteer signs the written consent form; the team assigns a participant code (e.g. P07).
  2. The volunteer opens  http://127.0.0.1:8000/bank?study=P07 , accepts the on-screen notice and performs
     the task card (log in, view balance, add a payee, transfer, pay a merchant) with the demo accounts.
  3. Run:  python scripts/collect_human_sessions.py
     Only sessions tagged volunteer:<code> are exported; they are labelled human / legitimate with
     data_source=volunteer_consented.

Nothing exported identifies a person: the participant code is the only link to the signed form, kept offline.
"""
from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path

import httpx

from _common import ROOT, write_jsonl_gz


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--admin-token", default=os.environ.get("AEGIS_ADMIN_TOKEN", "aegis-demo-admin"))
    ap.add_argument("--out", default=str(ROOT / "data" / "raw" / "sessions_volunteer.jsonl.gz"))
    a = ap.parse_args()
    h = {"X-Admin-Token": a.admin_token}
    live = httpx.get(f"{a.base_url}/api/v1/dashboard/live", headers=h, timeout=30).json()
    rows, labels = [], []
    for s in live:
        hint = s.get("label_hint") or ""
        if not hint.startswith("volunteer:"):
            continue
        d = httpx.get(f"{a.base_url}/api/v1/dashboard/sessions/{s['session_id']}", headers=h, timeout=30).json()
        if d["n_events"] > len(d["events"]):
            print(f"warning: {s['session_id']} truncated to {len(d['events'])} events")
        rows.append({"session_id": d["session_id"], "principal_id": d["principal_id"], "events": d["events"]})
        labels.append({"session_id": d["session_id"], "participant_code": hint.split(":", 1)[1], "actor_class": "human",
                       "malicious": 0, "data_source": "volunteer_consented"})
    out = Path(a.out)
    n = write_jsonl_gz(out, rows)
    with open(str(out).replace(".jsonl.gz", "_labels.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["session_id", "participant_code", "actor_class", "malicious", "data_source"])
        w.writeheader()
        w.writerows(labels)
    print(f"exported {n} volunteer sessions -> {out}")


if __name__ == "__main__":
    main()
