"""Train the AEGIS-KYA models.  Uses ONLY the train split for fitting and the
validation split for model selection and policy tuning.  The test and hard
splits are never touched here.

    python scripts/train_models.py
"""
from __future__ import annotations

import argparse
import json
import time
import warnings

import numpy as np
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, f1_score, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from _common import ROOT
from _data import X_of, build_features, feature_list

from app.config import ACTOR_CLASSES, RANDOM_SEED  # noqa: E402
from app.models.bundle import ModelBundle, TabularModel  # noqa: E402
from app.policies.cost_policy import choose_action, exposure_amount, realised_cost  # noqa: E402
from app.mandates.verifier import FEATURE_VIOLATIONS as HARD_VIOLATIONS  # noqa: E402  (feature-table gate columns)

warnings.filterwarnings("ignore", category=UserWarning)
MODELS = ROOT / "models"
FEATURE_SPECS = {
    "actor": ("behaviour",),
    "risk_behaviour": ("behaviour",),
    "risk_transaction": ("transaction",),
    "risk_no_mandate": ("behaviour", "transaction", "injection"),
    "risk_full": ("behaviour", "transaction", "injection", "mandate"),
}


def lgbm(multiclass: bool = False) -> LGBMClassifier:
    return LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31, min_child_samples=20, subsample=0.8,
                          subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, random_state=RANDOM_SEED, verbose=-1,
                          n_jobs=4, **({"objective": "multiclass"} if multiclass else {}))


def candidates(multiclass: bool) -> dict:
    return {
        "logistic_regression": lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.5)),
        "random_forest": lambda: RandomForestClassifier(n_estimators=300, min_samples_leaf=2, n_jobs=4, random_state=RANDOM_SEED),
        "hist_gradient_boosting": lambda: HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, random_state=RANDOM_SEED),
        "lightgbm": lambda: lgbm(multiclass),
        "catboost": lambda: CatBoostClassifier(iterations=400, depth=6, learning_rate=0.08, verbose=0, random_seed=RANDOM_SEED, allow_writing_files=False,
                                               thread_count=4),
    }


NEEDS_IMPUTE = {"logistic_regression", "random_forest"}


def fit_tabular(name: str, make, X, y, feats, classes=None) -> TabularModel:
    impute = None
    Xf = X
    if name in NEEDS_IMPUTE:
        impute = np.nan_to_num(np.nanmedian(X, axis=0), nan=0.0)
        Xf = np.where(np.isnan(X), impute, X)
    est = make()
    est.fit(Xf, y)
    return TabularModel(name=name, estimator=est, features=feats, impute=impute, classes=classes)


def single_row_ms(m: TabularModel, X: np.ndarray, n: int = 200) -> float:
    t = time.perf_counter()
    for i in range(n):
        m.raw_proba(X[i % len(X): i % len(X) + 1])
    return (time.perf_counter() - t) * 1000 / n


def calibrate_oof(make_name: str, make, X, y, groups, feats) -> TabularModel:
    """Fit on all of train; isotonic calibrator fitted on group-k-fold OOF scores."""
    oof = np.zeros(len(y))
    for tr, te in GroupKFold(n_splits=5).split(X, y, groups):
        m = fit_tabular(make_name, make, X[tr], y[tr], feats)
        oof[te] = m.raw_proba(X[te])[:, 1]
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(oof, y)
    final = fit_tabular(make_name, make, X, y, feats)
    final.calibrator = iso
    return final


def tune_bias(p: np.ndarray, y: np.ndarray, exposure: np.ndarray, gated: np.ndarray) -> tuple[float, list]:
    curve = []
    for b in np.arange(-4.0, 4.01, 0.25):
        cost = 0.0
        for pi, yi, ei, gi in zip(p, y, exposure, gated):
            a = "block" if gi else choose_action(float(pi), float(ei), float(b))[0]
            cost += realised_cost(a, bool(yi), float(ei))
        curve.append((round(float(b), 2), cost / len(y) * 1000))
    best = min(curve, key=lambda t: (round(t[1], 4), abs(t[0])))
    return best[0], curve


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild-features", action="store_true")
    args = ap.parse_args()
    t_all = time.time()
    df, _hard, groups = build_features(force=args.rebuild_features)
    tr = df[df.y_split == "train"].reset_index(drop=True)
    va = df[df.y_split == "val"].reset_index(drop=True)
    print(f"train={len(tr)} val={len(va)} (test/hard untouched)")
    report: dict = {"n_train": len(tr), "n_val": len(va), "selection": {}}
    feats = {k: feature_list(groups, v) for k, v in FEATURE_SPECS.items()}

    # ------------------------------------------------------------ actor model
    cls_idx = {c: i for i, c in enumerate(ACTOR_CLASSES)}
    ya_tr = tr.y_actor_class.map(cls_idx).to_numpy()
    ya_va = va.y_actor_class.map(cls_idx).to_numpy()
    Xa_tr, Xa_va = X_of(tr, feats["actor"]), X_of(va, feats["actor"])
    actor_res = {}
    best_actor = None
    for name, make in candidates(True).items():
        t = time.time()
        m = fit_tabular(name, make, Xa_tr, ya_tr, feats["actor"], classes=list(ACTOR_CLASSES))
        pred = m.raw_proba(Xa_va).argmax(1)
        f1 = f1_score(ya_va, pred, average="macro")
        lat = single_row_ms(m, Xa_va)
        actor_res[name] = {"val_macro_f1": round(f1, 4), "fit_s": round(time.time() - t, 1), "single_row_ms": round(lat, 3)}
        print(f"actor {name:24s} val macroF1={f1:.4f} latency={lat:.2f}ms")
        if best_actor is None or f1 > actor_res[best_actor[0]]["val_macro_f1"] + 0.002:
            best_actor = (name, m)
    report["selection"]["actor"] = {"candidates": actor_res, "chosen": best_actor[0],
                                    "rule": "highest validation macro-F1 (ties within 0.002 keep the earlier, simpler model)"}
    # binary baseline: human vs non-human with the same features
    yb_tr, yb_va = (ya_tr != 0).astype(int), (ya_va != 0).astype(int)
    mb = fit_tabular("lightgbm", lambda: lgbm(False), Xa_tr, yb_tr, feats["actor"])
    report["binary_baseline_val"] = {"f1_nonhuman": round(f1_score(yb_va, mb.raw_proba(Xa_va).argmax(1)), 4)}

    # ------------------------------------------------------------ risk models
    y_tr, y_va = tr.y_malicious.to_numpy().astype(int), va.y_malicious.to_numpy().astype(int)
    g_tr = tr.y_principal_id.to_numpy()
    fam_res = {}
    Xf_tr, Xf_va = X_of(tr, feats["risk_full"]), X_of(va, feats["risk_full"])
    for name, make in candidates(False).items():
        m = fit_tabular(name, make, Xf_tr, y_tr, feats["risk_full"])
        p = m.raw_proba(Xf_va)[:, 1]
        fam_res[name] = {"val_pr_auc": round(average_precision_score(y_va, p), 4), "val_roc_auc": round(roc_auc_score(y_va, p), 4),
                         "single_row_ms": round(single_row_ms(m, Xf_va), 3)}
        print(f"risk_full {name:24s} val PR-AUC={fam_res[name]['val_pr_auc']:.4f} ROC-AUC={fam_res[name]['val_roc_auc']:.4f}")
    best_fam = max(fam_res, key=lambda k: fam_res[k]["val_pr_auc"])
    chosen_fam = "lightgbm" if fam_res["lightgbm"]["val_pr_auc"] >= fam_res[best_fam]["val_pr_auc"] - 0.01 else best_fam
    report["selection"]["risk_family"] = {"candidates": fam_res, "best_by_val_pr_auc": best_fam, "chosen": chosen_fam,
                                          "rule": "LightGBM preferred (native TreeSHAP reason ranking, fast) unless another family beats it by >0.01 val PR-AUC"}
    make_risk = candidates(False)[chosen_fam]

    risk: dict[str, TabularModel] = {}
    for key in ("risk_behaviour", "risk_transaction", "risk_no_mandate", "risk_full"):
        X_tr = X_of(tr, feats[key])
        risk[key] = calibrate_oof(chosen_fam, make_risk, X_tr, y_tr, g_tr, feats[key])
        p = risk[key].proba_pos(X_of(va, feats[key]))
        report.setdefault("risk_val", {})[key] = {"pr_auc": round(average_precision_score(y_va, p), 4),
                                                 "roc_auc": round(roc_auc_score(y_va, p), 4), "brier": round(brier_score_loss(y_va, p), 4)}
        print(f"{key:18s} val PR-AUC={report['risk_val'][key]['pr_auc']:.4f} Brier={report['risk_val'][key]['brier']:.4f}")

    # --------------------------------------------------- policy tuning (val)
    has_txn = va.has_txn.to_numpy() == 1.0
    total = va.y_exposure_amount.to_numpy()
    exposure = np.array([exposure_amount(a, h) for a, h in zip(total, has_txn)])
    gated = np.zeros(len(va), dtype=bool)
    for v in HARD_VIOLATIONS:
        gated |= va[f"mv_{v}"].to_numpy() == 1.0
    p_full = risk["risk_full"].proba_pos(Xf_va)
    bias, curve = tune_bias(p_full, y_va, exposure, gated)
    p_nm = risk["risk_no_mandate"].proba_pos(X_of(va, feats["risk_no_mandate"]))
    bias_nm, curve_nm = tune_bias(p_nm, y_va, exposure, np.zeros(len(va), dtype=bool))
    report["policy"] = {"bias_full": bias, "bias_no_mandate": bias_nm, "val_cost_curve_full": curve, "val_cost_curve_no_mandate": curve_nm}
    print(f"policy log-odds bias (val-tuned): full={bias} ml_only={bias_nm}")

    version = f"aegis-kya-{time.strftime('%Y%m%d')}-s{RANDOM_SEED}"
    bundle = ModelBundle(version=version, actor=best_actor[1], risk_full=risk["risk_full"], risk_no_mandate=risk["risk_no_mandate"],
                         risk_behaviour=risk["risk_behaviour"], risk_transaction=risk["risk_transaction"], policy_bias=bias,
                         policy_bias_no_mandate=bias_nm, meta={"feature_specs": FEATURE_SPECS, "n_train": len(tr), "n_val": len(va)})
    bundle.save(MODELS / "aegis_bundle.joblib")
    # extra models kept for ablations in evaluate_models.py
    import joblib
    joblib.dump({"binary_actor": mb}, MODELS / "aux_models.joblib", compress=3)
    report["version"] = version
    report["train_seconds"] = round(time.time() - t_all, 1)
    (MODELS / "training_report.json").write_text(json.dumps(report, indent=1))
    print(f"saved {MODELS / 'aegis_bundle.joblib'} ({version}) in {report['train_seconds']}s")


if __name__ == "__main__":
    main()
