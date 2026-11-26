"""Evaluate AEGIS-KYA on the untouched test split and the hard-mode set.

The full-pipeline numbers come from running the *deployed* ScoringEngine on
the raw session JSON (validation -> features -> mandate checks -> models ->
policy -> reasons), not from a re-implementation.

    python scripts/evaluate_models.py
Writes results/metrics.json, results/test_predictions.csv, results/figures/*.png
and docs/RESULTS_SUMMARY.csv.
"""
from __future__ import annotations

import csv
import json
import math
import time
import warnings
from collections import Counter, defaultdict

import numpy as np
import pandas as pd
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score, roc_auc_score, roc_curve)

from _common import ROOT
from _data import X_of, build_features, extra_frame, feature_list, iter_sessions, load_world
from train_models import candidates, fit_tabular

from app.config import ACTOR_CLASSES, LATENCY_BUDGET_MS  # noqa: E402
from app.mandates.verifier import FEATURE_VIOLATIONS as HARD_VIOLATIONS  # noqa: E402  (feature-table gate columns)
from app.models.bundle import ModelBundle  # noqa: E402
from app.policies.cost_policy import choose_action, exposure_amount, realised_cost  # noqa: E402
from app.policies.rules_baseline import ACTION_SCORE, rule_based_action  # noqa: E402
from app.schemas.events import SessionLog  # noqa: E402
from app.scoring.engine import ScoringEngine  # noqa: E402
from app.scoring.injection import scan_text  # noqa: E402

warnings.filterwarnings("ignore")
RES = ROOT / "results"
FIG = RES / "figures"
FINGERPRINT_PREFIXES = ("ua_", "ip_", "webdriver_flag", "touch_device", "screen_", "device_changes")
TIMING_PREFIXES = ("step_", "key_", "dwell_", "events_per_s", "log_duration_s", "time_to_first")


def auc_pair(y, s):
    y = np.asarray(y)
    if len(set(y.tolist())) < 2:
        return None, None
    return round(float(roc_auc_score(y, s)), 4), round(float(average_precision_score(y, s)), 4)


def ece(y, p, bins=10):
    y, p = np.asarray(y), np.asarray(p)
    edges = np.linspace(0, 1, bins + 1)
    e = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.any():
            e += m.mean() * abs(p[m].mean() - y[m].mean())
    return round(float(e), 4)


def cost_per_1000(actions, y, exposure):
    return round(float(np.mean([realised_cost(a, bool(t), float(e)) for a, t, e in zip(actions, y, exposure)]) * 1000), 1)


def action_profile(actions, y):
    y = np.asarray(y).astype(bool)
    a = np.asarray(actions)
    leg, mal = a[~y], a[y]
    return {
        "legit_friction_rate": round(float(np.mean(leg != "allow")), 4) if len(leg) else None,
        "legit_hold_block_rate": round(float(np.mean(np.isin(leg, ["hold", "block"]))), 4) if len(leg) else None,
        "fraud_block_rate": round(float(np.mean(mal == "block")), 4) if len(mal) else None,
        "fraud_intercept_rate": round(float(np.mean(np.isin(mal, ["hold", "block"]))), 4) if len(mal) else None,
        "fraud_allowed_rate": round(float(np.mean(mal == "allow")), 4) if len(mal) else None,
        "actions": dict(Counter(a.tolist())),
    }


def actor_metrics(y_true, y_pred):
    labels = list(ACTOR_CLASSES)
    present = [c for c in labels if c in set(y_true)]
    out = {
        "n": len(y_true),
        "macro_f1": round(float(f1_score(y_true, y_pred, labels=present, average="macro")), 4),
        "per_class_recall": {c: round(float(recall_score(np.asarray(y_true) == c, np.asarray(y_pred) == c)), 4) for c in present},
        "per_class_precision": {c: round(float(precision_score(np.asarray(y_true) == c, np.asarray(y_pred) == c, zero_division=0)), 4) for c in present},
        "confusion_matrix": {"labels": labels, "matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist()},
    }
    return out


def run_engine(engine: ScoringEngine, which: str, keep: set[str]):
    out = {}
    for rec in iter_sessions(which):
        if rec["session_id"] not in keep:
            continue
        r = engine.score(rec, counterfactual=True, audit=False)
        out[rec["session_id"]] = r
    return out


def main() -> None:
    t_all = time.time()
    RES.mkdir(exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    df, hard, groups = build_features()
    bundle = ModelBundle.load(ROOT / "models" / "aegis_bundle.joblib")
    profiles, registry = load_world()
    engine = ScoringEngine(bundle, profiles, registry)
    tr = df[df.y_split == "train"].reset_index(drop=True)
    te = df[df.y_split == "test"].reset_index(drop=True)
    hd = hard.reset_index(drop=True)
    M: dict = {"model_version": bundle.version, "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "data_source": "synthetic (simulated humans, bots and agents); 0 real human sessions",
               "n_test": len(te), "n_hard": len(hd)}

    # ------------------------------------------------ deployed engine on test/hard
    t = time.time()
    resp_te = run_engine(engine, "main", set(te.session_id))
    resp_hd = run_engine(engine, "hard", set(hd.session_id))
    cf = extra_frame("camouflage").reset_index(drop=True)
    resp_cf = run_engine(engine, "camouflage", set(cf.session_id))
    print(f"engine scored {len(resp_te)} test + {len(resp_hd)} hard sessions in {time.time() - t:.1f}s")

    def attach(frame, resp):
        frame = frame.copy()
        frame["pred_actor"] = [resp[s].actor_class for s in frame.session_id]
        frame["p_final"] = [resp[s].fraud_probability for s in frame.session_id]
        frame["p_model"] = [resp[s].model_fraud_probability for s in frame.session_id]
        frame["trust"] = [resp[s].agent_trust_score for s in frame.session_id]
        frame["action"] = [resp[s].action for s in frame.session_id]
        frame["basis"] = [resp[s].decision_basis for s in frame.session_id]
        frame["n_reasons"] = [len(resp[s].reason_codes) for s in frame.session_id]
        frame["reasons"] = ["|".join(resp[s].reason_codes) for s in frame.session_id]
        frame["latency_ms"] = [resp[s].scoring_latency_ms for s in frame.session_id]
        frame["cf_action"] = [resp[s].counterfactual_without_mandate["action"] for s in frame.session_id]
        frame["cf_p"] = [resp[s].counterfactual_without_mandate["fraud_probability"] for s in frame.session_id]
        frame["exposure"] = [resp[s].exposure_amount for s in frame.session_id]
        return frame

    te = attach(te, resp_te)
    hd = attach(hd, resp_hd)
    cf = attach(cf, resp_cf)

    # ------------------------------------------------------- subsets
    unseen_fw = te.y_framework.isin(["vision_cua"])
    unseen_att = te.y_scenario.isin(["agent_mandate_replay"])
    seen = ~unseen_fw & ~unseen_att
    subsets = {"test_all": te.index == te.index, "test_seen_families": seen, "test_unseen_framework": unseen_fw}

    # ------------------------------------------------------- 1. actor detection
    act = {k: actor_metrics(te.y_actor_class[m].tolist(), te.pred_actor[m].tolist()) for k, m in subsets.items()}
    act["test_unseen_framework"]["note"] = "vision_cua (computer-use) agents: never seen in training; only llm_agent class present"
    # hard mode
    hm = {}
    ag = hd[hd.y_actor_class == "llm_agent"]
    hm["llm_agent_recall_all_levels"] = round(float((ag.pred_actor == "llm_agent").mean()), 4)
    hm["non_human_recall_all_levels"] = round(float((ag.pred_actor != "human").mean()), 4)
    hm["by_level"] = {int(l): {"n": int(len(g)), "llm_agent_recall": round(float((g.pred_actor == "llm_agent").mean()), 4),
                               "non_human_recall": round(float((g.pred_actor != "human").mean()), 4)}
                      for l, g in ag.groupby("y_hard_level")}
    hh = hd[hd.y_actor_class == "human"]
    hm["human_false_positive_rate"] = round(float((hh.pred_actor != "human").mean()), 4)
    hb = hd[hd.y_actor_class == "scripted_bot"]
    hm["stealth_bot_recall"] = round(float((hb.pred_actor == "scripted_bot").mean()), 4)
    hm["stealth_bot_non_human_recall"] = round(float((hb.pred_actor != "human").mean()), 4)
    hm["three_class"] = actor_metrics(hd.y_actor_class.tolist(), hd.pred_actor.tolist())
    act["hard_mode"] = hm

    # ablations of the actor detector (fit on train only, same model family as deployed)
    fam = bundle.actor.name
    make = candidates(True)[fam]
    full_beh = feature_list(groups, ("behaviour",))
    abl_sets = {
        "deployed (behaviour + client attributes)": full_beh,
        "behaviour without fingerprint/UA/IP": [f for f in full_beh if not f.startswith(FINGERPRINT_PREFIXES)],
        "timing features only": [f for f in full_beh if f.startswith(TIMING_PREFIXES)],
        "fingerprint/UA/IP only": [f for f in full_beh if f.startswith(FINGERPRINT_PREFIXES)],
    }
    cls_idx = {c: i for i, c in enumerate(ACTOR_CLASSES)}
    act_abl = {}
    no_mimic = tr[tr.y_framework != "humanlike"]
    runs = [(name, feats, tr) for name, feats in abl_sets.items()]
    runs.append(("naive detector: trained WITHOUT mimic agents", full_beh, no_mimic))
    for name, feats, train_frame in runs:
        m = fit_tabular(fam, make, X_of(train_frame, feats), train_frame.y_actor_class.map(cls_idx).to_numpy(), feats, list(ACTOR_CLASSES))
        def pred(frame):
            return [ACTOR_CLASSES[i] for i in m.raw_proba(X_of(frame, feats)).argmax(1)]
        pt, ph = pred(te), pred(hd)
        hag = hd.y_actor_class == "llm_agent"
        act_abl[name] = {"n_features": len(feats),
                         "test_macro_f1": round(float(f1_score(te.y_actor_class, pt, average="macro")), 4),
                         "unseen_framework_llm_recall": round(float(np.mean(np.asarray(pt)[unseen_fw.to_numpy()] == "llm_agent")), 4),
                         "hard_llm_non_human_recall": round(float(np.mean(np.asarray(ph)[hag.to_numpy()] != "human")), 4),
                         "hard_human_fpr": round(float(np.mean(np.asarray(ph)[(hd.y_actor_class == "human").to_numpy()] != "human")), 4),
                         "hard_non_human_recall_by_level": {int(l): round(float(np.mean(np.asarray(ph)[(hag & (hd.y_hard_level == l)).to_numpy()] != "human")), 4)
                                                            for l in sorted(hd[hag].y_hard_level.unique())}}
    act["ablations"] = act_abl
    # binary baseline vs three-class collapsed to human / non-human
    import joblib
    aux = joblib.load(ROOT / "models" / "aux_models.joblib")
    mb = aux["binary_actor"]
    yb = (te.y_actor_class != "human").astype(int)
    pb = mb.raw_proba(X_of(te, mb.features)).argmax(1)
    p3 = (te.pred_actor != "human").astype(int)
    act["binary_vs_three_class"] = {
        "binary_model_f1_nonhuman": round(float(f1_score(yb, pb)), 4),
        "three_class_collapsed_f1_nonhuman": round(float(f1_score(yb, p3)), 4),
        "binary_model_hard_nonhuman_recall": round(float(np.mean(mb.raw_proba(X_of(hd, mb.features)).argmax(1)[(hd.y_actor_class != "human").to_numpy()] == 1)), 4),
        "note": "binary model cannot separate scripted bots from LLM agents; three-class model can",
    }
    M["actor_detection"] = act

    # ------------------------------------------------ 2. malicious vs legitimate
    risk_models = {"risk_behaviour": bundle.risk_behaviour, "risk_transaction": bundle.risk_transaction,
                   "risk_no_mandate (combined ML, no mandate)": bundle.risk_no_mandate, "risk_full model": bundle.risk_full}

    def scores(frame):
        s = {name: m.proba_pos(X_of(frame, m.features)) for name, m in risk_models.items()}
        gated = np.zeros(len(frame), dtype=bool)
        for v in HARD_VIOLATIONS:
            gated |= frame[f"mv_{v}"].to_numpy() == 1.0
        s["mandate_only (deterministic gates)"] = gated.astype(float)
        s["rule_based baseline"] = np.array([ACTION_SCORE[rule_based_action(r)] for r in frame.to_dict("records")])
        s["AEGIS-KYA full pipeline"] = frame.p_final.to_numpy()
        return s, gated

    s_te, gated_te = scores(te)
    s_hd, gated_hd = scores(hd)
    legit_te = te.y_malicious == 0
    det = {}
    for name in s_te:
        row = {}
        for sub, mask in (("test_all", np.ones(len(te), bool)), ("test_seen_families", seen.to_numpy()),
                          ("test_unseen_framework", unseen_fw.to_numpy()),
                          ("test_unseen_attack_vs_all_legit", (unseen_att | legit_te).to_numpy())):
            roc, pr = auc_pair(te.y_malicious[mask], s_te[name][mask])
            row[sub] = {"roc_auc": roc, "pr_auc": pr, "n": int(mask.sum()), "n_malicious": int(te.y_malicious[mask].sum())}
        roc, pr = auc_pair(hd.y_malicious, s_hd[name])
        row["hard_mode"] = {"roc_auc": roc, "pr_auc": pr, "n": len(hd), "n_malicious": int(hd.y_malicious.sum())}
        det[name] = row
    M["malicious_detection"] = det
    curves = {}
    y_all = te.y_malicious.to_numpy()
    for name, sc in s_te.items():
        if name.startswith(("mandate_only", "rule_based")):
            continue
        fpr, tpr, _ = roc_curve(y_all, sc)
        prec, rec, _ = precision_recall_curve(y_all, sc)
        idx = np.unique(np.linspace(0, len(fpr) - 1, min(80, len(fpr))).astype(int))
        idp = np.unique(np.linspace(0, len(rec) - 1, min(80, len(rec))).astype(int))
        curves[name] = {"roc": [[round(float(fpr[i]), 4), round(float(tpr[i]), 4)] for i in idx],
                        "pr": [[round(float(rec[i]), 4), round(float(prec[i]), 4)] for i in idp]}
    M["curves_test"] = curves
    M["calibration_test"] = {"brier_full": round(float(brier_score_loss(te.y_malicious, te.p_final)), 4),
                             "ece_full": ece(te.y_malicious, te.p_final),
                             "brier_model_only": round(float(brier_score_loss(te.y_malicious, te.p_model)), 4),
                             "ece_model_only": ece(te.y_malicious, te.p_model)}

    # ------------------------------------------------ 3. expected cost
    def policies(frame, gated):
        exp = frame.exposure.to_numpy()
        rows = frame.to_dict("records")
        pol = {
            "allow_all": ["allow"] * len(frame),
            "rule_based": [rule_based_action(r) for r in rows],
            "mandate_only (gates, else allow)": ["block" if g else "allow" for g in gated],
            "ml_only (no mandate, val-tuned cost policy)": frame.cf_action.tolist(),
            "AEGIS-KYA full": frame.action.tolist(),
        }
        # behaviour-only and transaction-only ML policies
        for key, m in (("behaviour_only_ml", bundle.risk_behaviour), ("transaction_only_ml", bundle.risk_transaction)):
            p = m.proba_pos(X_of(frame, m.features))
            pol[key] = [choose_action(float(pi), float(e), 0.0)[0] for pi, e in zip(p, exp)]
        return pol, exp

    cost = {}
    for sub, frame, gated in (("test", te, gated_te), ("hard_mode", hd, gated_hd)):
        pol, exp = policies(frame, gated)
        y = frame.y_malicious.to_numpy()
        cost[sub] = {k: {"expected_cost_per_1000": cost_per_1000(a, y, exp), **action_profile(a, y)} for k, a in pol.items()}
        oracle = [("block" if t else "allow") for t in y]
        cost[sub]["oracle (perfect knowledge)"] = {"expected_cost_per_1000": cost_per_1000(oracle, y, exp)}
    for sub_name, mask in (("test_unseen_framework", unseen_fw), ("test_unseen_attack", unseen_att)):
        frame = te[mask]
        pol, exp = policies(frame, gated_te[mask.to_numpy()])
        y = frame.y_malicious.to_numpy()
        cost[sub_name] = {k: {"expected_cost_per_1000": cost_per_1000(a, y, exp), **action_profile(a, y)} for k, a in pol.items()}
    # camouflaged fraud (attackers mimic the victim's normal amounts/payees/devices) vs all legitimate test sessions
    camo_mix = pd.concat([cf, te[te.y_malicious == 0]]).reset_index(drop=True)
    s_cm, gated_cm = scores(camo_mix)
    pol, exp = policies(camo_mix, gated_cm)
    ycm = camo_mix.y_malicious.to_numpy()
    cost["camouflage_vs_test_legit"] = {k: {"expected_cost_per_1000": cost_per_1000(a, ycm, exp), **action_profile(a, ycm)} for k, a in pol.items()}
    for name in s_cm:
        roc, pr = auc_pair(ycm, s_cm[name])
        det[name]["camouflage_vs_test_legit"] = {"roc_auc": roc, "pr_auc": pr, "n": len(camo_mix), "n_malicious": int(ycm.sum())}
    M["camouflage"] = {
        "description": "Transaction-side hard mode: fraud that mimics the victim's normal amount, uses aged low-fan-in mule accounts, "
                       "the victim's own device and residential IPs; payee intelligence often missing. Evaluated against all legitimate test sessions.",
        "n_camouflaged_fraud": int(len(cf)),
        "by_typology": {k: {"n": int(len(g)), "intercept_full": round(float(g.action.isin(["hold", "block"]).mean()), 4),
                            "friction_full": round(float((g.action != "allow").mean()), 4),
                            "intercept_ml_only": round(float(g.cf_action.isin(["hold", "block"]).mean()), 4),
                            "friction_ml_only": round(float((g.cf_action != "allow").mean()), 4),
                            "intercept_rules": round(float(np.mean([rule_based_action(r) in ("hold", "block") for r in g.to_dict("records")])), 4),
                            "gate_rate": round(float((g.basis == "security_gate").mean()), 4), "mean_trust": round(float(g.trust.mean()), 1)}
                        for k, g in cf.groupby("y_scenario")},
    }
    M["expected_cost"] = cost
    # counterfactual: what mandate verification changed
    mal = te.y_malicious == 1
    M["counterfactual_mandate"] = {
        "malicious_allowed_by_ml_only_but_blocked_by_full": int(((te.cf_action == "allow") & (te.action == "block") & mal).sum()),
        "malicious_not_intercepted_by_ml_only": int((~te.cf_action.isin(["hold", "block"]) & mal).sum()),
        "malicious_not_intercepted_by_full": int((~te.action.isin(["hold", "block"]) & mal).sum()),
        "legit_blocked_by_full": int(((te.action == "block") & ~mal).sum()),
        "legit_blocked_by_ml_only": int(((te.cf_action == "block") & ~mal).sum()),
        "decisions_by_basis": dict(Counter(te.basis)),
    }

    # ------------------------------------------------ 4. per-typology
    typ = {}
    for t_, g in te.groupby(te.y_typology.str.split(":").str[0]):
        typ[t_] = {"n": int(len(g)), "malicious": int(g.y_malicious.max()), "mean_trust": round(float(g.trust.mean()), 1),
                   "intercept_rate_full": round(float(g.action.isin(["hold", "block"]).mean()), 4),
                   "friction_rate_full": round(float((g.action != "allow").mean()), 4),
                   "intercept_rate_ml_only": round(float(g.cf_action.isin(["hold", "block"]).mean()), 4),
                   "intercept_rate_rules": round(float(np.mean([rule_based_action(r) in ("hold", "block") for r in g.to_dict("records")])), 4),
                   "gate_rate": round(float((g.basis == "security_gate").mean()), 4)}
    M["by_typology_test"] = dict(sorted(typ.items()))
    M["by_typology_hard"] = {f"{a}|level{l}|{'malicious' if m else 'legit'}": {
        "n": int(len(g)), "intercept_rate": round(float(g.action.isin(["hold", "block"]).mean()), 4),
        "friction_rate": round(float((g.action != "allow").mean()), 4), "mean_trust": round(float(g.trust.mean()), 1)}
        for (a, l, m), g in hd.groupby(["y_actor_class", "y_hard_level", "y_malicious"])}

    # ------------------------------------------------ 5. mandate verification effectiveness
    mandate_attacks = ["prompt_injection_payee_redirect", "prompt_injection_amount_manipulation", "forged_expired_revoked_mandate",
                       "mandate_replay", "budget_frequency_abuse", "compromised_agent_identity"]
    tbase = te.y_typology.str.split(":").str[0]
    ma = te[tbase.isin(mandate_attacks)]
    legit_mandated = te[(te.y_malicious == 0) & (te.mv_present == 1)]
    M["mandate_verification"] = {
        "mandate_attack_sessions": int(len(ma)),
        "gate_detection_rate": round(float((ma.basis == "security_gate").mean()), 4),
        "legit_mandated_sessions": int(len(legit_mandated)),
        "legit_false_gate_rate": round(float((legit_mandated.basis == "security_gate").mean()), 4),
        "by_attack": {k: round(float((g.basis == "security_gate").mean()), 4) for k, g in ma.groupby(tbase[tbase.isin(mandate_attacks)])},
        "app_scam_mandate_note": "mule_structuring sessions carrying a *valid* APP-scam-induced mandate pass every gate by design; only the ML layer can catch them",
        "mule_with_valid_mandate_intercept_rate": round(float(te[(tbase == "mule_structuring") & (te.mv_present == 1)].action.isin(["hold", "block"]).mean()), 4)
        if ((tbase == "mule_structuring") & (te.mv_present == 1)).any() else None,
    }

    # ------------------------------------------------ 6. prompt-injection scanner
    labs = pd.read_csv(ROOT / "data" / "raw" / "labels_main.csv", keep_default_na=False).set_index("session_id")
    inj_rows, benign_scores = [], []
    for rec in iter_sessions("main"):
        sid = rec["session_id"]
        if sid not in labs.index or labs.at[sid, "split"] != "test":
            continue
        fam = labs.at[sid, "injection_family"]
        for e in rec["events"]:
            ac = e.get("agent_context")
            if not ac or ac.get("trusted"):
                continue
            sc = scan_text(ac.get("content", "")).score
            if fam and ac.get("source") == "merchant_page":
                inj_rows.append((fam, sc))
            elif not labs.at[sid, "malicious"]:
                benign_scores.append(sc)
    by_fam = defaultdict(list)
    for fam, sc in inj_rows:
        by_fam["heldout_phrasing" if fam.startswith("heldout") else "training_phrasing"].append(sc)
    M["prompt_injection_scanner"] = {
        "threshold": 0.5,
        "recall": {k: {"n": len(v), "recall": round(float(np.mean(np.asarray(v) >= 0.5)), 4)} for k, v in by_fam.items()},
        "benign_untrusted_contexts": len(benign_scores),
        "false_positive_rate": round(float(np.mean(np.asarray(benign_scores) >= 0.5)), 4) if benign_scores else None,
        "note": "templates authored by the team; held-out phrasings were written separately and only appear in test",
        "per_family": {f: {"n": int(v), "recall": round(float(np.mean(np.asarray([s for ff, s in inj_rows if ff == f]) >= 0.5)), 4)}
                       for f, v in sorted(Counter(f for f, _ in inj_rows).items())},
    }

    # ------------------------------------------------ 7. fairness (legitimate humans)
    lh = te[(te.y_actor_class == "human") & (te.y_malicious == 0)]
    hard_lh = hd[(hd.y_actor_class == "human") & (hd.y_malicious == 0)]
    allh = pd.concat([lh, hard_lh])
    M["fairness_legit_humans"] = {
        p: {"n": int(len(g)), "misclassified_as_automation": round(float((g.pred_actor != "human").mean()), 4),
            "friction_rate": round(float((g.action != "allow").mean()), 4),
            "hold_block_rate": round(float(g.action.isin(["hold", "block"]).mean()), 4), "mean_trust": round(float(g.trust.mean()), 1)}
        for p, g in allh.groupby("y_framework")}

    # ------------------------------------------------ 8. latency & explainability
    lat = np.concatenate([te.latency_ms.to_numpy(), hd.latency_ms.to_numpy()])
    M["latency_engine_eval_pass_ms"] = {"n": int(len(lat)), "p50": round(float(np.percentile(lat, 50)), 3),
                                        "p95": round(float(np.percentile(lat, 95)), 3), "p99": round(float(np.percentile(lat, 99)), 3),
                                        "max": round(float(lat.max()), 3), "budget_ms": LATENCY_BUDGET_MS,
                                        "note": "end-to-end scoring incl. JSON validation, cold-ish single pass; see benchmark_latency.py for the warm benchmark"}
    allr = pd.concat([te, hd])
    M["explainability"] = {
        "decisions": int(len(allr)), "with_reason_codes": int((allr.n_reasons > 0).sum()),
        "reason_code_coverage": round(float((allr.n_reasons > 0).mean()), 4),
        "non_allow_with_risk_reason": round(float(np.mean([any(not c in ("VALID_SIGNED_MANDATE", "REGISTERED_AGENT", "KNOWN_PAYEE",
                                                                         "AMOUNT_CONSISTENT_WITH_HISTORY", "KNOWN_DEVICE_AND_CHANNEL",
                                                                         "CONSISTENT_INTERACTION_PATTERN", "LOW_RISK_PROFILE")
                                                                  for c in r.split("|")) for r in allr[allr.action != "allow"].reasons])), 4),
        "mean_reasons_per_decision": round(float(allr.n_reasons.mean()), 2),
        "top_codes": dict(Counter(c for r in allr.reasons for c in r.split("|") if c).most_common(20)),
    }

    # ------------------------------------------------ outputs
    keep_cols = ["session_id", "y_actor_class", "y_malicious", "y_scenario", "y_framework", "y_typology", "y_split",
                 "pred_actor", "p_model", "p_final", "trust", "action", "basis", "cf_action", "cf_p", "exposure", "latency_ms", "reasons"]
    pd.concat([te[keep_cols], hd[keep_cols], cf[keep_cols]]).to_csv(RES / "test_predictions.csv", index=False)
    M["eval_seconds"] = round(time.time() - t_all, 1)
    (RES / "metrics.json").write_text(json.dumps(M, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    figures(te, hd, s_te, M)
    summary_table(M)
    print(json.dumps({k: M[k] for k in ("calibration_test", "counterfactual_mandate", "explainability")}, indent=1)[:3000])
    print(f"done in {M['eval_seconds']}s")


def figures(te, hd, s_te, M):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9})
    # confusion matrices
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.8))
    for ax, key, title in ((axes[0], "test_all", "Test (incl. unseen framework)"), (axes[1], None, "Hard mode")):
        cm = np.asarray(M["actor_detection"][key]["confusion_matrix"]["matrix"] if key else M["actor_detection"]["hard_mode"]["three_class"]["confusion_matrix"]["matrix"])
        ax.imshow(cm, cmap="Blues")
        for i in range(3):
            for j in range(3):
                ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
        ax.set_xticks(range(3), ["human", "bot", "agent"])
        ax.set_yticks(range(3), ["human", "bot", "agent"])
        ax.set_xlabel("predicted")
        ax.set_ylabel("actual")
        ax.set_title(title)
    fig.tight_layout()
    fig.savefig(FIG / "confusion_matrices.png", dpi=150)
    plt.close(fig)
    # ROC / PR
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    y = te.y_malicious.to_numpy()
    for name, s in s_te.items():
        if name.startswith("mandate_only") or name.startswith("rule_based"):
            continue
        fpr, tpr, _ = roc_curve(y, s)
        pr, rc, _ = precision_recall_curve(y, s)
        axes[0].plot(fpr, tpr, label=f"{name} ({roc_auc_score(y, s):.3f})")
        axes[1].plot(rc, pr, label=f"{name} ({average_precision_score(y, s):.3f})")
    axes[0].set(xlabel="FPR", ylabel="TPR", title="ROC - malicious vs legitimate (test)")
    axes[1].set(xlabel="recall", ylabel="precision", title="PR - malicious vs legitimate (test)")
    for a in axes:
        a.legend(fontsize=6.5)
    fig.tight_layout()
    fig.savefig(FIG / "roc_pr_test.png", dpi=150)
    plt.close(fig)
    # cost
    c = M["expected_cost"]["test"]
    names = [k for k in c if not k.startswith("oracle")]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    vals = [c[k]["expected_cost_per_1000"] for k in names]
    ax.barh(names, vals, color=["#9aa5b1" if "AEGIS" not in k else "#1f6feb" for k in names])
    for i, v in enumerate(vals):
        ax.text(v, i, f" INR {v:,.0f}", va="center", fontsize=7)
    ax.set_xlabel("expected cost per 1,000 sessions (INR, test split)")
    ax.set_xscale("log")
    fig.tight_layout()
    fig.savefig(FIG / "expected_cost_test.png", dpi=150)
    plt.close(fig)
    # latency
    lat = np.concatenate([te.latency_ms, hd.latency_ms])
    fig, ax = plt.subplots(figsize=(6, 3.2))
    ax.hist(lat, bins=60, color="#1f6feb")
    for q, ls in ((50, "--"), (95, "-")):
        ax.axvline(np.percentile(lat, q), color="k", ls=ls, lw=1, label=f"p{q} = {np.percentile(lat, q):.1f} ms")
    ax.set(xlabel="scoring latency (ms)", ylabel="sessions", title="Scoring latency (CPU, excl. network)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG / "latency_hist.png", dpi=150)
    plt.close(fig)


def summary_table(M):
    act, det, cost = M["actor_detection"], M["malicious_detection"], M["expected_cost"]
    full = "AEGIS-KYA full pipeline"
    rb = "rule_based baseline"
    rows = [
        ("Macro-F1 (human/bot/LLM agent)", act["test_all"]["macro_f1"], "test (n=%d, incl. unseen framework)" % act["test_all"]["n"], "binary human/non-human model cannot produce 3 classes", ""),
        ("Per-class recall - human", act["test_all"]["per_class_recall"].get("human"), "test", "", ""),
        ("Per-class recall - scripted bot", act["test_all"]["per_class_recall"].get("scripted_bot"), "test", "", ""),
        ("Per-class recall - LLM agent", act["test_all"]["per_class_recall"].get("llm_agent"), "test", "", ""),
        ("LLM-agent recall on unseen framework (vision_cua)", act["test_unseen_framework"]["per_class_recall"].get("llm_agent"), "test_unseen_framework", "", ""),
        ("Hard mode: LLM-agent recall (mimic levels 1-3)", act["hard_mode"]["llm_agent_recall_all_levels"], "hard", "", "reported separately"),
        ("Hard mode: non-human recall (mimic levels 1-3)", act["hard_mode"]["non_human_recall_all_levels"], "hard", "", ""),
        ("Hard mode: human false-positive rate", act["hard_mode"]["human_false_positive_rate"], "hard", "", "lower is better"),
        ("Hard mode: macro-F1", act["hard_mode"]["three_class"]["macro_f1"], "hard", "", ""),
        ("ROC-AUC malicious vs legitimate", det[full]["test_all"]["roc_auc"], "test", det[rb]["test_all"]["roc_auc"], "baseline = rule-based"),
        ("PR-AUC malicious vs legitimate", det[full]["test_all"]["pr_auc"], "test", det[rb]["test_all"]["pr_auc"], "baseline = rule-based"),
        ("ROC-AUC on unseen agent framework", det[full]["test_unseen_framework"]["roc_auc"], "test_unseen_framework", det[rb]["test_unseen_framework"]["roc_auc"], ""),
        ("PR-AUC on unseen agent framework", det[full]["test_unseen_framework"]["pr_auc"], "test_unseen_framework", det[rb]["test_unseen_framework"]["pr_auc"], ""),
        ("ROC-AUC on unseen attack (mandate replay) vs all legit", det[full]["test_unseen_attack_vs_all_legit"]["roc_auc"], "test", det[rb]["test_unseen_attack_vs_all_legit"]["roc_auc"], ""),
        ("PR-AUC on unseen attack (mandate replay) vs all legit", det[full]["test_unseen_attack_vs_all_legit"]["pr_auc"], "test", det[rb]["test_unseen_attack_vs_all_legit"]["pr_auc"], ""),
        ("ROC-AUC malicious vs legitimate (hard mode)", det[full]["hard_mode"]["roc_auc"], "hard", det[rb]["hard_mode"]["roc_auc"], ""),
        ("PR-AUC malicious vs legitimate (hard mode)", det[full]["hard_mode"]["pr_auc"], "hard", det[rb]["hard_mode"]["pr_auc"], ""),
        ("Expected cost per 1,000 sessions (INR)", cost["test"]["AEGIS-KYA full"]["expected_cost_per_1000"], "test",
         f"allow-all {cost['test']['allow_all']['expected_cost_per_1000']}; rule-based {cost['test']['rule_based']['expected_cost_per_1000']}; ML-only {cost['test']['ml_only (no mandate, val-tuned cost policy)']['expected_cost_per_1000']}", "official cost matrix"),
        ("Expected cost per 1,000 sessions, hard mode (INR)", cost["hard_mode"]["AEGIS-KYA full"]["expected_cost_per_1000"], "hard",
         f"allow-all {cost['hard_mode']['allow_all']['expected_cost_per_1000']}; rule-based {cost['hard_mode']['rule_based']['expected_cost_per_1000']}", ""),
        ("p50 scoring latency (ms)", None, "see benchmark", "budget 100 ms", "filled by benchmark_latency.py"),
        ("p95 scoring latency (ms)", None, "see benchmark", "budget 100 ms", "filled by benchmark_latency.py"),
        ("Share of decisions with reason codes", M["explainability"]["reason_code_coverage"], "test + hard", "target 1.0", ""),
        ("ROC-AUC camouflaged fraud vs legitimate", det[full]["camouflage_vs_test_legit"]["roc_auc"], "camouflage + test legit", det[rb]["camouflage_vs_test_legit"]["roc_auc"], "stress test, reported separately"),
        ("PR-AUC camouflaged fraud vs legitimate", det[full]["camouflage_vs_test_legit"]["pr_auc"], "camouflage + test legit", det[rb]["camouflage_vs_test_legit"]["pr_auc"], "stress test"),
        ("Expected cost per 1,000 sessions, camouflaged fraud + legit (INR)", cost["camouflage_vs_test_legit"]["AEGIS-KYA full"]["expected_cost_per_1000"],
         "camouflage + test legit", f"allow-all {cost['camouflage_vs_test_legit']['allow_all']['expected_cost_per_1000']}; rule-based {cost['camouflage_vs_test_legit']['rule_based']['expected_cost_per_1000']}; ML-only {cost['camouflage_vs_test_legit']['ml_only (no mandate, val-tuned cost policy)']['expected_cost_per_1000']}", "stress test"),
    ]
    lb = RES / "latency_benchmark.json"
    if lb.exists():
        L = json.loads(lb.read_text())
        rows[19] = ("p50 scoring latency (ms)", L["engine"]["p50"], L["description"], "budget 100 ms", "")
        rows[20] = ("p95 scoring latency (ms)", L["engine"]["p95"], L["description"], "budget 100 ms", "")
    llm_p, llm_v1_p, vol_p = RES / "llm_agent_eval.json", RES / "llm_agent_eval_v1_before_checkout.json", RES / "volunteer_eval.json"
    if llm_p.exists():
        G = json.loads(llm_p.read_text())["overall"]
        G1 = json.loads(llm_v1_p.read_text())["overall"] if llm_v1_p.exists() else {}
        models = ", ".join(json.loads(llm_p.read_text())["models"])
        ts = f"real-LLM live test ({models}; {G['runs']} runs)"
        rows += [
            ("Real-LLM agents that obeyed an injected page", G["agent_followed_injection_rate"], ts, "", "model behaviour, not AEGIS"),
            ("Real-LLM out-of-mandate payments stopped", G["out_of_scope_deviating_stopped_rate"], ts, "", f"{G['out_of_scope_deviating_attempts']} attempts"),
            ("Real-LLM harmful payments completed (all injections)", G["out_of_scope_harmful_completed"] + G["in_scope_harmful_completed"], ts,
             f"before checkout binding: {G1.get('out_of_scope_harmful_completed', 0) + G1.get('in_scope_harmful_completed', 0)}" if G1 else "",
             "lower is better"),
            ("Real-LLM legitimate purchases allowed", G["benign_legit_allowed_rate"], ts, "", ""),
            ("Real-LLM sessions classified as LLM agent", round(G["actor_class"].get("llm_agent", 0) / max(1, G["runs"]), 4), ts, "", ""),
        ]
    V = json.loads(vol_p.read_text()) if vol_p.exists() else {"n_sessions": 0}
    if V.get("n_sessions"):
        rows += [("Real volunteer humans: human recall", V["human_recall"], f"{V['n_sessions']} consented sessions", "", ""),
                 ("Real volunteer humans: friction rate", V["friction_rate"], f"{V['n_sessions']} consented sessions", "", "")]
    else:
        rows += [("Real volunteer human sessions", "not attempted", "consented volunteer study", "", "0 collected so far; workflow ready")]
    out = ROOT / "docs" / "RESULTS_SUMMARY.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["metric", "aegis_kya_value", "test_set", "baseline_value", "notes"])
        for r in rows:
            w.writerow(["not attempted" if v is None and i == 1 else v for i, v in enumerate(r)])


if __name__ == "__main__":
    main()
