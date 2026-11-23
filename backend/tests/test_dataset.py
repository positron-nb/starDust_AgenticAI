"""Dataset requirements from the problem statement + leakage guards."""
import gzip
import json

import pandas as pd
import pytest

from app.config import ROOT

RAW = ROOT / "data" / "raw"
pytestmark = pytest.mark.skipif(not (RAW / "labels_main.csv").exists(), reason="generate dataset first")
LABEL_WORDS = ("actor_class", "malicious", "scenario", "framework", "typology", "hard_level", "label", "split")


@pytest.fixture(scope="module")
def labels():
    return pd.read_csv(RAW / "labels_main.csv", keep_default_na=False)


def test_minimum_size_and_classes(labels):
    assert len(labels) >= 1000
    assert (labels.actor_class == "human").sum() >= 50
    assert set(labels.actor_class) == {"human", "scripted_bot", "llm_agent"}
    agents = labels[labels.actor_class == "llm_agent"]
    assert agents.malicious.nunique() == 2  # legitimate and malicious agents


def test_heldout_families_only_in_test(labels):
    assert set(labels[labels.framework == "vision_cua"].split) == {"test"}
    assert set(labels[labels.scenario == "agent_mandate_replay"].split) == {"test"}
    assert {"train", "val", "test"} <= set(labels.split)


def test_principal_groups_do_not_cross_train_val(labels):
    seen = labels[~labels.framework.isin(["vision_cua"]) & (labels.scenario != "agent_mandate_replay")]
    by = seen.groupby("principal_id").split.nunique()
    assert (by == 1).all()


def test_no_label_fields_inside_events():
    with gzip.open(RAW / "sessions_main.jsonl.gz", "rt", encoding="utf-8") as fh:
        for i, line in enumerate(fh):
            if i >= 300:
                break
            rec = json.loads(line)
            assert set(rec) == {"session_id", "principal_id", "events"}
            for e in rec["events"]:
                for k in e:
                    assert k not in LABEL_WORDS


def test_feature_names_are_not_label_derived():
    groups = json.loads((ROOT / "data" / "processed" / "feature_groups.json").read_text())
    for g in groups.values():
        for f in g:
            assert not any(w in f for w in ("actor", "malicious", "scenario", "framework", "typology", "label"))
