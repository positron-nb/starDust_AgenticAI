"""Score the consented real-volunteer sessions and report them separately from synthetic results.

    python scripts/collect_human_sessions.py      # export volunteer sessions from the running server
    python scripts/evaluate_volunteers.py         # score them -> results/volunteer_eval.json

Reported: number of sessions and participants, human recall (classified as human),
share flagged as automation, friction (any action other than allow), mean trust,
broken down by device type.  These are real humans, so every session is legitimate.
"""
from __future__ import annotations

import csv
import json
import os
import statistics
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

os.environ.setdefault("AEGIS_RUNTIME_DIR", tempfile.mkdtemp(prefix="aegis_vol_eval_"))

from _common import ROOT, read_jsonl_gz  # noqa: E402

from app.api.state import AppState  # noqa: E402

SESS = ROOT / "data" / "raw" / "sessions_volunteer.jsonl.gz"
LABELS = ROOT / "data" / "raw" / "sessions_volunteer_labels.csv"
OUT = ROOT / "results" / "volunteer_eval.json"


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    if not SESS.exists():
        OUT.write_text(json.dumps({"n_sessions": 0, "status": "not collected yet",
                                   "how": "run the volunteer study (docs/CONSENT_FORM.md), then scripts/collect_human_sessions.py"}, indent=1))
        print("no volunteer sessions yet -> results/volunteer_eval.json")
        return
    codes = {}
    if LABELS.exists():
        with open(LABELS, encoding="utf-8") as fh:
            codes = {r["session_id"]: r["participant_code"] for r in csv.DictReader(fh)}
    st = AppState()
    rows = []
    for rec in read_jsonl_gz(SESS):
        r = st.engine.score(rec, counterfactual=False, audit=False)
        dev = next((e.get("device") for e in rec["events"] if e.get("device")), {}) or {}
        rows.append({"session_id": rec["session_id"], "participant": codes.get(rec["session_id"], "?"),
                     "device": "mobile" if dev.get("touch") else "desktop", "n_events": len(rec["events"]),
                     "actor_class": r.actor_class, "p_human": r.actor_probabilities.get("human"), "action": r.action,
                     "trust": r.agent_trust_score, "reasons": r.reason_codes[:5], "latency_ms": r.scoring_latency_ms})

    def summary(rs):
        return {"n_sessions": len(rs), "human_recall": round(sum(r["actor_class"] == "human" for r in rs) / len(rs), 4),
                "flagged_as_automation": round(sum(r["actor_class"] != "human" for r in rs) / len(rs), 4),
                "friction_rate": round(sum(r["action"] != "allow" for r in rs) / len(rs), 4),
                "hold_block_rate": round(sum(r["action"] in ("hold", "block") for r in rs) / len(rs), 4),
                "mean_trust": round(statistics.fmean(r["trust"] for r in rs), 1),
                "actions": dict(Counter(r["action"] for r in rs)), "actor_class": dict(Counter(r["actor_class"] for r in rs))}

    by_dev = defaultdict(list)
    for r in rows:
        by_dev[r["device"]].append(r)
    out = {"data_source": "real consented volunteers (pseudonymous participant codes)", "n_participants": len({r["participant"] for r in rows}),
           **summary(rows), "by_device": {k: summary(v) for k, v in by_dev.items()}, "sessions": rows}
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "sessions"}, indent=1))


if __name__ == "__main__":
    main()
