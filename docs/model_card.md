# Model card: AEGIS-KYA scoring bundle `aegis-kya-20261123-s20261123`

**Artefact.** `models/aegis_bundle.joblib`, with `models/training_report.json` and `models/aux_models.joblib` (ablation models).

## Models
| Name | Task | Features | Algorithm | Selection |
|---|---|---|---|---|
| `actor` | human / scripted_bot / llm_agent | 95 behaviour + client features; declared identity and mandate **excluded** | LightGBM (300 trees, 31 leaves) | Best validation macro-F1 of LR, RF, HGB, LightGBM, CatBoost (0.995) |
| `risk_full` | P(malicious or compromised) | behaviour + transaction + injection + mandate outcome (152) | LightGBM + isotonic calibration (5-fold customer-grouped OOF) | Family kept within 0.01 validation PR-AUC of the best; TreeSHAP available |
| `risk_no_mandate` | same | behaviour + transaction + injection (128) | same | Used for the ML-only baseline and counterfactual |
| `risk_behaviour` | same | behaviour (95) | same | Trust-component display and ablation |
| `risk_transaction` | same | transaction (28) | same | Trust-component display and ablation |

**Decision policy.**
- Hard mandate failure → `block`, with P(fraud) raised to a documented floor (0.93–0.99).
- Otherwise the action is the argmin of expected cost under the official matrix, after a validation-tuned log-odds bias (full model 0.0, ML-only −1.0).
- Trust = round(100·(1−P)).

**Intended use.** A research prototype that scores banking sessions for agent involvement and authorisation risk. It supports a human fraud analyst and a deterministic authorisation layer; it does not replace them.

**Out of scope.** Real customer decisions without validation on real data. Credit or onboarding decisions. Any use where the actor class alone triggers adverse action.

## Evaluation summary (synthetic; details in `docs/TECHNICAL_REPORT.md`)
- **Actor macro-F1:** 0.991 on test, 0.891 in hard mode. Non-human recall at mimicry level 3 (unseen) is 0.33; human false-positive rate is 1.3%.
- **Malicious ROC-AUC (full pipeline):** 0.9998 on test, 1.000 on the unseen framework and unseen attack, 0.998 in hard mode, and **0.877 on camouflaged fraud**.
- **Calibration** (test): Brier 0.0051, ECE 0.003. This is in-distribution only; calibration under real-world shift is unknown.
- **Latency:** p50 11.1 ms, p95 15.6 ms on a laptop CPU.
- **Real-LLM attack test:** two local open-source LLMs obeyed poisoned pages in 39 of 40 runs; all 39 hijacked payments were blocked (0 harmful); 10 of 10 legitimate purchases were allowed; 49 of 50 sessions were classified `llm_agent`.

**Fairness.** The rate of legitimate humans flagged as automation is 0–1.8% across desktop, mobile, keyboard-only/assistive, slow and power-user personas; mobile and keyboard-only users are at 0%. Measured on simulated personas only.

**Caveats**
- Trained only on synthetic data, so expect degradation on real traffic. Recalibrate before use.
- The detector learns generator-specific regularities. Unseen agent frameworks and strong mimicry reduce accuracy.
- The transaction model relies on bank-side payee intelligence assumed to be available.
- Reason codes are ranked by TreeSHAP over correlated features. They explain the model, not causality, and each message is guarded by a factual check.

**Retraining.** Run `python scripts/run_pipeline.py`. Train and val are the only data used for fitting and selection.
