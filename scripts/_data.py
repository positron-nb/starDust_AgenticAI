"""Feature-table construction shared by training and evaluation."""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from _common import ROOT, read_jsonl_gz

from app.features.extractor import extract  # noqa: E402
from app.features.profiles import ProfileStore  # noqa: E402
from app.mandates.registry import MandateRegistry  # noqa: E402
from app.schemas.events import SessionLog  # noqa: E402

RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
META = ROOT / "data" / "metadata"
GROUP_NAMES = ("behaviour", "transaction", "injection", "mandate")


def load_world() -> tuple[ProfileStore, MandateRegistry]:
    return ProfileStore.load(META / "principal_profiles.json"), MandateRegistry.load(META / "mandate_registry.json")


def iter_sessions(which: str):
    for rec in read_jsonl_gz(RAW / f"sessions_{which}.jsonl.gz"):
        yield rec


def load_labels(which: str) -> pd.DataFrame:
    return pd.read_csv(RAW / f"labels_{which}.csv", keep_default_na=False)


def build_features(force: bool = False) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, list[str]]]:
    PROC.mkdir(parents=True, exist_ok=True)
    fm, fh, fg = PROC / "features_main.csv.gz", PROC / "features_hard.csv.gz", PROC / "feature_groups.json"
    fc = PROC / "features_camouflage.csv.gz"
    if fm.exists() and fh.exists() and fc.exists() and fg.exists() and not force:
        groups = json.loads(fg.read_text())
        return _join(pd.read_csv(fm), "main"), _join(pd.read_csv(fh), "hard"), groups
    profiles, registry = load_world()
    groups: dict[str, list[str]] = {}
    for which, path in (("main", fm), ("hard", fh), ("camouflage", fc)):
        rows = []
        t = time.time()
        for rec in iter_sessions(which):
            s = SessionLog.model_validate(rec)
            ex = extract(s, profiles, registry)
            if not groups:
                groups = {g: list(getattr(ex, g).keys()) for g in GROUP_NAMES}
            r = {"session_id": s.session_id}
            r.update(ex.row())
            rows.append(r)
        df = pd.DataFrame(rows)
        df.to_csv(path, index=False, compression="gzip")
        print(f"features[{which}]: {len(df)} sessions x {df.shape[1] - 1} features in {time.time() - t:.1f}s", flush=True)
    fg.write_text(json.dumps(groups, indent=1))
    return _join(pd.read_csv(fm), "main"), _join(pd.read_csv(fh), "hard"), groups


def extra_frame(which: str) -> pd.DataFrame:
    return _join(pd.read_csv(PROC / f"features_{which}.csv.gz"), which)


def _join(df: pd.DataFrame, which: str) -> pd.DataFrame:
    lab = load_labels(which).add_prefix("y_").rename(columns={"y_session_id": "session_id"})
    out = df.merge(lab, on="session_id", how="inner", validate="one_to_one")
    assert len(out) == len(df), "label join lost rows"
    return out


def feature_list(groups: dict[str, list[str]], spec: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for g in spec:
        out += groups[g]
    return out


def X_of(df: pd.DataFrame, feats: list[str]) -> np.ndarray:
    return df[feats].to_numpy(dtype=np.float64)


LEAK_COLUMNS = [c for c in ("y_actor_class", "y_malicious", "y_scenario", "y_framework", "y_typology", "y_split")]
