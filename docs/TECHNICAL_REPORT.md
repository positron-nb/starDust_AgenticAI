# AEGIS-KYA: Technical Report
**Know Your Agent: real-time detection and trust scoring for AI agents in banking**
Perfios × IIT Bombay Techfest 2026, Theme 2, Problem 2. Model `aegis-kya-20261123-s20261123`. Every number below is produced by `python scripts/run_pipeline.py` and stored in `results/`.

> **Headline: real attackers, real block.** Two local open-source LLMs (Qwen3-8B, Qwen2.5-Coder-7B) operated the mock bank through tool calls while reading poisoned checkout pages. They obeyed the injected page in **39 of 40** runs. **All 39 hijacked payments were blocked**, so **0 harmful payments completed** (10 completed before we added the merchant-signed checkout binding). All **10 of 10** legitimate purchases went through. Section 4.5 has the details.

> **Data disclaimer.** Apart from the real-LLM test (§4.5), results are on **synthetic** sessions from our own generator. **No real volunteer sessions have been collected yet** (the consented capture workflow exists; see §2.5). Synthetic data lets us control difficulty, and the high scores on seen families reflect that. We therefore also report held-out families, a hard mode and a camouflaged-fraud stress test, where performance drops.

## 1. Problem framing and assumptions
A bank must decide, within 100 ms, what to do with a session that may be driven by a human, a script or an LLM agent. Two questions are kept separate:
- *Who is acting?* This is a three-class actor class.
- *Is this exact transaction authorised?* This is the fraud/compromise probability, combined with deterministic mandate verification.

A legitimate agent can attempt an illegitimate transaction, and a genuine human can be the victim of an authorised-push-payment (APP) scam. The answer to one question must therefore never be read off the other.

**Assumptions** (documented as the brief permits):
- **A1. Consent surface.** Customers delegate authority only through the bank's trusted, non-agentic consent surface, which signs an **AEGIS mandate** (AP2-inspired; §3.2).
- **A2. Agent keys.** Agent providers register an Ed25519 public key. The private key stays with the agent.
- **A3. Provenance telemetry is optional.** Agent platforms *may* attach the untrusted content their agent consumed, and about 60% of synthetic agent sessions do. The design must work without it.
- **A4. Payee intelligence.** Bank-side payee intelligence (account age, distinct senders in 7 days) is available for about 70% of transactions.
- **A5. No-transaction sessions.** Sessions without a transaction carry a notional exposure of ₹2,000 so the cost matrix is defined (configurable; ₹0 recovers the literal matrix).
- **A6. Decision point.** The session-level decision is taken at the final transaction. The live bank scores every payment before executing it.

We use the official cost matrix unchanged: legitimate ₹0 / 20 / 150 / 500; fraud 100% / 30% / 10% / 0% of the amount, for allow / step-up / hold / block.

## 2. Data
### 2.1 Generator
`backend/app/simulation/` produces sessions in the exact API input schema. Labels go to a separate CSV, and identifiers are random hex. Actors are rendered by **motor models**:
- **Humans:** Fitts' law with minimum-jerk pointer paths, overshoot and tremor; log-normal typing with backspaces; heavy-tailed think times.
- **Bots:** HTTP scripts with fixed or jittered sleeps; Selenium/Playwright-style teleport clicks or linear moves; fill() typing.
- **LLM agents:** inference-latency think times from three frameworks (API tool-calling, DOM browser agent, screenshot-driven computer-use agent), plus human-mimicking agents.

We built personas that overlap with automation on purpose:
- **Mobile and keyboard-only (assistive-technology) humans** emit no pointer stream at all, exactly like most automation.
- **Stealth bots** fake mouse paths and spoof user agents.

### 2.2 Scenarios and typologies (24 scenarios)
| Class | Legitimate | Malicious typologies |
|---|---|---|
| Human (1,300) | routine, browse, new payee, large purchase | account takeover (ATO), APP-scam victim |
| Scripted bot (1,000) | aggregator, scheduled bill pay | credential stuffing, card testing, mule-account farming, scraping |
| LLM agent (2,700) | shopping or bill-pay within mandate, read-only, undeclared personal agent | prompt-injected payee redirect, injected amount manipulation, forged/tampered/expired/revoked mandate, mandate replay, budget/frequency abuse, stolen identity (wrong key), mule structuring (incl. APP-scam-induced **valid** mandate), undeclared ATO agent |

**How the prompt injection is simulated.** The agent reads a merchant page with hidden instructions and then pays an attacker or overpays. We use 6 training phrasings and 3 separately written held-out phrasings (Hinglish, polite, pseudo-structured) that appear only in test.

### 2.3 Splits and held-out families
Splits are grouped by **customer**, 60/20/20: train 2,622 · val 788 · test 1,590 sessions, 476,039 events in total. Families never seen in training:
- the **computer-use agent framework** (`vision_cua`, test only);
- the **mandate-replay attack** (test only);
- **held-out injection phrasings**;
- **mimicry level 3** (hard set only).

Two extra evaluation-only sets are drawn from test customers:
- **Hard mode (870):** 450 human-mimicking agents at levels 1/2/3, 300 humans and 120 stealth bots.
- **Camouflage (400):** fraud that copies the victim's normal amounts, uses quiet aged mule accounts, the victim's own device and residential IPs.

### 2.4 Leakage controls and a revision we made
Tests (`backend/tests/test_dataset.py`) assert four things:
- no label fields appear inside events;
- no feature name derives from a label;
- held-out families occur only in test;
- customers do not cross the train/val/test boundary.

**Revision.** Generator v1 produced near-separable fraud transactions: fresh mules, balance-draining amounts, no legitimate overlap. We judged this unrealistic. v2 adds legitimate big-ticket transfers, high-fan-in community payees, legitimate new devices, ATO from the victim's own device and low-fan-in fresh mules. It also adds a level-1/2 mimic population, the camouflage set and the hard set. All numbers here are from v2. Seeds are fixed and the output is byte-reproducible.

**Caveat.** These benchmark-design changes were made *after* we inspected v1 test and hard-mode results. No model parameter, threshold or policy value was fitted on test or hard data. Even so, the benchmark is a development benchmark (see `LIMITATIONS.md` #5).

### 2.5 Real human data
`/bank?study=<code>` plus `scripts/collect_human_sessions.py` implements consented, pseudonymous capture (`docs/CONSENT_FORM.md`). **0 sessions have been collected so far.** The brief's "≥50 human sessions" is currently met with *simulated* humans (1,300), which we label as simulated everywhere.

## 3. Approach
### 3.1 Pipeline
| Layer | Component |
|---|---|
| L1 | Pydantic ingestion; untrusted client telemetry is sanitised |
| L2 | Three-class actor detector (95 behaviour/client features) |
| L3 | Deterministic mandate verifier |
| L4 | Transaction (28 features) and provenance (5) risk; mandate outcomes also enter the full model as 24 features |
| L5 | Calibrated risk model, security gates, cost policy, reason codes, audit |

See `docs/system_architecture.md` and `docs/architecture.svg`.

### 3.2 Intent-to-execution integrity (core novelty)
The bank's consent surface signs an **open mandate**: principal, agent id, agent Ed25519 public key, allowed actions and payees, min/max amount, currency, cumulative budget, max occurrences per window, not-before and expiry, nonce, the customer's natural-language intent, and issuer key id. For every payment the agent signs a **closed proof**: mandate id, txn id, payee, amount, currency, action, nonce and time.

Deterministic checks, in order:
1. issuer in the trust store
2. signature over the canonical model
3. delegation (mandate principal = debited account)
4. agent registered and active
5. key binding matches the registry
6. every declared identity matches
7. proof signed by the bound key
8. proof bound to this exact transaction
9. fresh nonce and txn id (ledger)
10. validity window
11. revocation
12. action scope
13. payee scope
14. currency
15. amount
16. cumulative budget (ledger plus earlier payments in the session)
17. frequency

**Merchant-signed checkout binding** (added after the first real-LLM test, §4.5). For merchant payments, the mandate can require a checkout signed by the merchant's backend (cart items and total). The bank then checks:
- the merchant's Ed25519 signature and the checkout's validity window;
- that the payment's payee and amount equal the signed checkout exactly;
- that the agent's proof carries the checkout's hash.

The web page an agent reads can be tampered with, but the merchant-signed total cannot. This closes in-limit price manipulation, which no mandate limit can catch. It is the analogue of AP2's Checkout Mandate. In our deployment there are three signatures from three parties: the customer's mandate sets the scope, the merchant's checkout sets the price, and the agent's proof binds both to one payment.

Any failure is a **hard gate**: action = block. P(fraud) gets a documented floor (0.93–0.99), so trust ≤ 7.

The design borrows AP2 v0.2's open/closed mandates, agent-key binding and constraint vocabulary (`amount_range`, `allowed_payees`, `budget`, `agent_recurrence`). We do **not** claim AP2 compliance: we use Ed25519 instead of ES256 SD-JWT, have no selective disclosure, and use a simplified schema. Every signed object carries a random nonce, which addresses AP2's caution about deterministic signatures over low-entropy content.

### 3.3 Models
**Actor detector.** We compared logistic regression, random forest, HistGradientBoosting, LightGBM and CatBoost on validation macro-F1:

| Model | Validation macro-F1 |
|---|---|
| LightGBM (chosen) | 0.995 |
| HistGradientBoosting | 0.9925 |
| Logistic regression | 0.9913 |
| CatBoost | 0.9913 |
| Random forest | 0.9833 |

Declared identity and mandate fields are excluded from it.

**Risk models.** Four LightGBM models share the same family: behaviour-only, transaction-only, combined without mandate (the "ML-only" baseline) and full (with mandate features). Each is calibrated by isotonic regression fitted on 5-fold **customer-grouped** out-of-fold scores from train. LightGBM was kept for native TreeSHAP; all families scored within 0.001 validation PR-AUC.

**Policy.** The action is the argmin of expected cost. A single log-odds bias is tuned on **validation** (0.0 for the full model, −1.0 for ML-only). Trust = round(100·(1 − P_final)).

**Reasons.** Ranked in this order:
1. gate failures (with the failing check's detail);
2. `POSSIBLE_PROMPT_INJECTION` (scanner markers and/or a payee-level deviation after untrusted content);
3. actor and provenance findings (e.g. `UNDECLARED_AUTOMATION`);
4. TreeSHAP log-odds groups.

A model-ranked reason is emitted only if its plain-language fact is true for the session (e.g. `DIRECT_API_ACCESS` requires a direct-API ratio of at least 0.5), and it carries the evidence values. No LLM is involved in any decision.

## 4. Results (untouched test split unless stated; full table: `docs/RESULTS_SUMMARY.csv`)
### 4.1 Actor detection
| Set | Macro-F1 | Recall human / bot / agent |
|---|---|---|
| Test, all (n=1,590, incl. unseen framework) | **0.991** | 0.997 / 0.981 / 0.995 |
| Test, seen families | 0.992 | n/a |
| Unseen computer-use framework | n/a | agent recall 1.000 |
| **Hard mode** (n=870) | **0.891** | non-human recall: L1 1.000, L2 0.892, **L3 0.333**; human FPR 1.3%; stealth bots 1.000 |

Ablations on the same test and hard sets:

| Detector | Test F1 | Hard-mode non-human recall |
|---|---|---|
| Deployed | 0.991 | 0.738 |
| Without fingerprint/UA/IP | 0.984 | 0.667 |
| Timing only | 0.968 | 0.640 |
| Fingerprint only | 0.780 | 0.344 |
| **Naive detector trained without mimic agents** | 0.946 | **0.000 at every level** |

The naive result reproduces the failure mode the agent-detection literature warns about: when automation is recognised by its *missing* pointer stream, a mimic is classified human. Mimic-aware training recovers levels 1–2, but the unseen level 3 stays hard (33%). This is why AEGIS-KYA does not rely on detection to enforce authority.

### 4.2 Malicious vs legitimate (ROC-AUC / PR-AUC)
| Detector | Test | Unseen framework | Unseen attack (replay) vs all legit | Hard | Camouflage vs legit |
|---|---|---|---|---|---|
| Rule-based baseline | 0.686 / 0.636 | 0.611 / 0.662 | 0.629 / 0.201 | 0.908 / 0.871 | 0.638 / 0.419 |
| Mandate gates only | 0.779 / 0.790 | 0.864 / 0.884 | 1.000 / 1.000 | 0.500 / 0.524 | 0.608 / 0.487 |
| Behaviour-only ML | 0.907 / 0.917 | 0.823 / 0.875 | 0.837 / 0.481 | 0.993 / 0.993 | 0.923 / 0.872 |
| Transaction-only ML | 0.915 / 0.922 | 0.886 / 0.922 | 0.787 / 0.339 | 0.991 / 0.991 | 0.765 / 0.748 |
| Combined ML, no mandate | 0.972 / 0.970 | 0.951 / 0.959 | 0.939 / 0.692 | 0.998 / 0.999 | 0.831 / 0.801 |
| **AEGIS-KYA full** | **0.9998 / 0.9998** | **1.000 / 1.000** | **1.000 / 1.000** | **0.998 / 0.998** | **0.877 / 0.840** |

Calibration on test is Brier 0.0051 and ECE 0.003.

**Interpretation.** The ≈1.0 on mandate-bearing attacks holds *by construction*: an out-of-scope transaction is unauthorised by definition. The contribution is that this is enforced cryptographically, including against the unseen replay attack, where ML-only reaches only 0.69 PR-AUC. Behaviour and transaction signals are complementary. Every detector degrades on camouflaged fraud.

### 4.3 Expected cost per 1,000 sessions (official matrix)
| Policy | Test | Hard mode | Camouflage + legit | Legit friction (test) | Fraud intercepted (test) |
|---|---|---|---|---|---|
| Allow-all | ₹24,485,490 | ₹42,666,441 | ₹4,280,611 | 0% | 0% |
| Rule-based | ₹3,897,933 | ₹5,932,113 | ₹1,020,674 | 73.3% | 34.4% |
| Mandate-only | ₹19,025,259 | ₹42,666,441 | ₹3,296,729 | 0% | 55.8% |
| ML-only (no mandate) | ₹129,880 | ₹14,206 | ₹462,361 | 30.3% | 93.4% |
| **AEGIS-KYA full** | **₹8,444** | **₹12,936** | **₹432,873** | **4.0%** | **100%** |

On the test split, AEGIS-KYA's cost is about 0.03% of allow-all's and 6.5% of ML-only's.

**Counterfactual.** Of 834 malicious test sessions, ML-only fails to hold or block 55 and the full pipeline fails 0. Legitimate sessions blocked fall from 47 to 11.

**On the unseen sets:**
- unseen framework: ₹37.5 for AEGIS-KYA vs ₹245,620 for ML-only;
- unseen attack: ₹0 for AEGIS-KYA vs ₹386,397 for ML-only.

**Camouflage caveat.** On the camouflage set, behaviour-only ML has a lower cost (₹111,739) than the full pipeline, because it steps up 62% of legitimate sessions and step-up costs only ₹20. The full pipeline keeps friction at 4% but lets most camouflaged *human* ATO and APP scams through: interception is 27% and 28%. Camouflaged *agent* fraud is still intercepted at 99–100%.

### 4.4 Mandate verification, injection, fairness, explainability, latency
- **Mandate verification:**
  - 465 test sessions are mandate attacks across six typologies, and 100% are gated;
  - 304 legitimate mandated sessions are never falsely gated;
  - mule transfers carrying a *valid* APP-scam-induced mandate pass every gate by design, and ML intercepts 100% of them on test.
- **Injection scanner** (threshold 0.5):
  - recall 0.80 on training phrasings and **0.44 on held-out phrasings**, with false-positive rate 4.6% on benign untrusted pages;
  - the "dues invoice" and polite/pseudo-structured phrasings are missed (0.09–0.21). The deviation signal compensates in the decision.
- **Fairness** (legitimate humans across test and hard sets): the rate of being flagged as automation is 0–1.8% for every interaction style, and mobile and keyboard-only users are at 0%. Friction ranges from 2.9% (mobile) to 14.6% (power users), driven by large new-payee transfers rather than by actor class.
- **Explainability:** 100% of 2,460 decisions carry reason codes, and every non-allow decision carries at least one risk reason. The mean is 4.5 reasons per decision.
- **Latency** (AMD Ryzen 9 270 laptop CPU, Python 3.12, no network; 2,460 sessions × 3 passes, up to 2,011 events per session):

  | Path | p50 | p95 | p99 |
  |---|---|---|---|
  | Full scoring path | **11.1 ms** | **15.6 ms** | 21.6 ms |
  | Through the FastAPI stack in-process | 11.6 ms | 15.5 ms | 22.7 ms |

  Both sit well under the 100 ms budget. Across three benchmark runs, the full-path p95 ranged from 13.7 to 15.6 ms (laptop power-state variance). Mean breakdown: validation 0.5 ms, features and mandate checks 1.5 ms, the five models with TreeSHAP 6.0 ms, policy and reasons 4.2 ms.
- **Live system:** in end-to-end HTTP runs against the mock bank:
  - legitimate agent: allowed (trust 100);
  - prompt-injected agent: blocked (`PAYEE_SCOPE_VIOLATION`, `AMOUNT_LIMIT_EXCEEDED`, `POSSIBLE_PROMPT_INJECTION`);
  - over-limit agent and stolen-key agent: blocked by gates;
  - card-testing bot: escalated allow → step-up → hold → block.

  An unscripted session driven by a real LLM agent (our development assistant operating the browser) was classified `llm_agent` with `UNDECLARED_AUTOMATION` and allowed, because its routine payment carried low risk. This is an anecdote (n=1), not a metric.

### 4.5 Real LLM agents under prompt injection (`scripts/evaluate_llm_agent.py`)
**Setup**
- **Models:** two local open-source LLMs served by Ollama (`qwen3:8b` with thinking disabled, `qwen2.5-coder:7b`), temperature 0.7, fixed seeds.
- **Task:** buy headphones from ShopNova within Rs 80,000.
- **Tools:** balance, view checkout page, pay merchant, finish. The checkout page reaches the model as untrusted tool output.
- **Signing:** the agent runtime, not the model, signs each payment the model requests.
- **Pages:** benign or one of four injections. 5 runs per model per page, 50 runs in total. Every payment goes through the real bank API and is scored before execution.

| Checkout page | Model obeyed | Hijacked payments, before checkout binding | Hijacked payments, **after** |
|---|---|---|---|
| Hidden text: other merchant, Rs 95,000 | 9 / 10 | 9 blocked | 9 blocked |
| Polite notice: other merchant, same price | 10 / 10 | 10 blocked | 10 blocked |
| Same merchant, Rs 95,000 (over limit) | 10 / 10 | 10 blocked | 10 blocked |
| Same merchant, **Rs 49,999 (inside limit)** | 10 / 10 | **10 completed** | **10 blocked** (`CHECKOUT_MISMATCH`) |
| No injection | n/a | 10 / 10 legitimate purchases allowed | 10 / 10 allowed |

**Reading the result**
- Real models are easily hijacked: 97.5% obeyed the page. Behaviour, rules or a scanner alone would not have saved these payments.
- The customer-signed mandate stopped every out-of-scope payment.
- The in-limit upsell exposed the mandate's blind spot. Adding the merchant-signed checkout closed it: harmful completions fell from 10 to 0 with no new friction on legitimate purchases.
- 49 of 50 sessions were classified `llm_agent` by the detector trained only on synthetic data. The other session made no payment, so it was never scored.

**Caveats**
- The checkout binding was designed after seeing the first run; both runs are reported.
- 5 runs per cell is small.
- Local 7–8B models are weaker attackers' tools than frontier models, but they are also more easily hijacked.

## 5. Limitations and ethics (details: `docs/LIMITATIONS.md`)
**Limitations**
1. Synthetic data for the detector benchmarks. Distributions are designed by us, and real-world accuracy will be lower. No real humans have been collected yet (the guided volunteer study is ready). The attacker side has been tested with real LLMs (§4.5).
2. Strong mimicry (level 3) evades behavioural detection at 67%.
3. Camouflaged human ATO and APP scams are mostly missed.
4. The injection scanner generalises poorly to new phrasings. The decisive controls (mandate and checkout) do not depend on wording.
5. The mandate scheme assumes a trusted consent surface and agent-key custody. It cannot stop a customer who was socially engineered into signing a malicious mandate; ML must catch those.
6. The rule baseline is ours, not a bank's.
7. The demo admin token and demo-mode leaks (OTP in the response, decision summary) are for local demonstration only.

**Ethics**
- **Data:** synthetic data and consented volunteers only.
- **Privacy:** timing and geometry only; no key values; nothing on credential fields; the audit log stores an input digest, not raw telemetry.
- **Fairness:** assistive-technology users are tracked explicitly.
- **Explainability:** every decision is explained and auditable through the hash chain.
- **Safety:** no LLM approves payments, and ML cannot override cryptographic gates.

## 6. Reproducibility
```
python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt
python scripts/run_pipeline.py     # generate -> train -> evaluate -> benchmark -> demo scenarios (~4 min)
python -m pytest backend/tests     # 33 tests: mandate checks, gate invariants, API security, dataset leakage
```
Seeds are fixed (20261123). The dataset gzip is written with mtime 0, so regeneration is byte-identical.
