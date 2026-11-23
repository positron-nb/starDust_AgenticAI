"""Generate the AEGIS-KYA labelled session dataset (fully reproducible).

    python scripts/generate_dataset.py --seed 20261123

Outputs (see docs/dataset_card.md):
  data/raw/sessions_main.jsonl.gz   one session per line: {session_id, principal_id, events}
  data/raw/sessions_hard.jsonl.gz   hard-mode evaluation sessions
  data/raw/labels_main.csv / labels_hard.csv   labels (never inside events)
  data/splits/{train,val,test,hard}.txt
  data/metadata/principal_profiles.json, mandate_registry.json, generator_config.json, dataset_stats.json
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from dataclasses import asdict

from _common import ROOT, write_jsonl_gz

from app.simulation import generator as G  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261123)
    ap.add_argument("--principals", type=int, default=1500)
    ap.add_argument("--humans", type=int, default=1300)
    ap.add_argument("--bots", type=int, default=1000)
    ap.add_argument("--agents", type=int, default=2400)
    ap.add_argument("--mimic", type=int, default=300)
    ap.add_argument("--hard-agents", type=int, default=450)
    ap.add_argument("--hard-humans", type=int, default=300)
    ap.add_argument("--hard-bots", type=int, default=120)
    ap.add_argument("--camouflage", type=int, default=400)
    args = ap.parse_args()

    t = time.time()
    w, main_sessions, hard_sessions, camo_sessions, profiles = G.generate(
        seed=args.seed, n_principals=args.principals, n_human=args.humans, n_bot=args.bots, n_agent=args.agents, n_mimic=args.mimic,
        n_hard_agent=args.hard_agents, n_hard_human=args.hard_humans, n_hard_bot=args.hard_bots, n_camo=args.camouflage,
        progress=lambda k, i: print(f"  {k}: {i}", flush=True))
    print(f"generated {len(main_sessions)} main + {len(hard_sessions)} hard sessions in {time.time() - t:.1f}s")

    raw, meta, splits = ROOT / "data" / "raw", ROOT / "data" / "metadata", ROOT / "data" / "splits"
    for d in (raw, meta, splits):
        d.mkdir(parents=True, exist_ok=True)

    def rows(sess):
        for ev, lab in sess:
            yield {"session_id": lab.session_id, "principal_id": lab.principal_id, "events": ev}

    n_ev_main = sum(len(ev) for ev, _ in main_sessions)
    write_jsonl_gz(raw / "sessions_main.jsonl.gz", rows(main_sessions))
    write_jsonl_gz(raw / "sessions_hard.jsonl.gz", rows(hard_sessions))
    write_jsonl_gz(raw / "sessions_camouflage.jsonl.gz", rows(camo_sessions))
    fields = list(asdict(main_sessions[0][1]).keys())
    for name, sess in (("labels_main.csv", main_sessions), ("labels_hard.csv", hard_sessions), ("labels_camouflage.csv", camo_sessions)):
        with open(raw / name, "w", newline="", encoding="utf-8") as fh:
            wr = csv.DictWriter(fh, fieldnames=fields)
            wr.writeheader()
            for _, lab in sess:
                wr.writerow(asdict(lab))
    for sp in ("train", "val", "test"):
        (splits / f"{sp}.txt").write_text("\n".join(l.session_id for _, l in main_sessions if l.split == sp) + "\n", encoding="utf-8")
    (splits / "camouflage.txt").write_text("\n".join(l.session_id for _, l in camo_sessions) + "\n", encoding="utf-8")
    (splits / "hard.txt").write_text("\n".join(l.session_id for _, l in hard_sessions) + "\n", encoding="utf-8")

    profiles.save(meta / "principal_profiles.json")
    w.registry.save(meta / "mandate_registry.json")
    (meta / "generator_config.json").write_text(json.dumps({
        "seed": args.seed, "args": vars(args), "human_mix": G.HUMAN_MIX, "bot_mix": G.BOT_MIX, "agent_mix": G.AGENT_MIX,
        "agent_frameworks": G.AGENT_FRAMEWORKS, "heldout_frameworks": sorted(G.HELDOUT_FRAMEWORKS),
        "heldout_scenarios": sorted(G.HELDOUT_SCENARIOS), "dataset_issuer_kid": w.issuer_kid,
        "note": "All sessions are SIMULATED. No real customer, device or transaction data is included.",
    }, indent=2), encoding="utf-8")

    labs = [l for _, l in main_sessions]
    hl = [l for _, l in hard_sessions]
    stats = {
        "n_sessions_main": len(labs), "n_sessions_hard": len(hl), "n_events_main": n_ev_main,
        "by_split": dict(Counter(l.split for l in labs)),
        "by_actor": dict(Counter(l.actor_class for l in labs)),
        "by_actor_split": {sp: dict(Counter(l.actor_class for l in labs if l.split == sp)) for sp in ("train", "val", "test")},
        "malicious_by_split": {sp: sum(l.malicious for l in labs if l.split == sp) for sp in ("train", "val", "test")},
        "by_scenario": dict(sorted(Counter(l.scenario for l in labs).items())),
        "by_framework": dict(sorted(Counter(l.framework for l in labs).items())),
        "hard_by_actor": dict(Counter(l.actor_class for l in hl)),
        "n_sessions_camouflage": len(camo_sessions),
        "camouflage_by_scenario": dict(Counter(l.scenario for _, l in camo_sessions)),
        "hard_by_level": dict(Counter(l.hard_level for l in hl if l.actor_class == "llm_agent")),
        "real_human_sessions": 0,
        "simulated_human_sessions": sum(l.actor_class == "human" for l in labs),
    }
    (meta / "dataset_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
