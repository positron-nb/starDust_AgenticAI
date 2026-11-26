# Limitations, assumptions and unfinished work

## Data and evaluation
1. **Entirely synthetic data.** All 6,270 sessions (main, hard and camouflage) come from our generator, so the distributions are design choices. High seen-family scores (macro-F1 0.991; ROC-AUC 0.9998) reflect that and will not transfer to real traffic unchanged.
2. **No real human sessions yet.** We do **not** claim the brief's "at least 50 human sessions" is met: our 1,300 human sessions are simulated personas. The guided, consented study is ready: `/bank?study=<code>` shows the task list, `scripts/collect_human_sessions.py` exports the sessions and `scripts/evaluate_volunteers.py` scores them separately. It has not been run yet. **Collecting at least 50 sessions is the top action item before the finals.**
3. **Real LLMs are tested as attackers, not used for training.** The detector's training data is simulated by motor models. Real open-source LLMs (Qwen3-8B, Qwen2.5-Coder-7B) were evaluated live as hijackable shopping agents (50 runs, `results/llm_agent_eval.json`): 49 of 50 sessions were classified `llm_agent`, and 0 harmful payments completed. The other session made no payment and was never scored. These are API tool-calling agents; a real *browser* agent framework (e.g. browser-use) has not been run against the mock bank. The scripted demo agents still use a deterministic planner for reproducibility.
4. **Same authors wrote attacks and defences.** The held-out injection phrasings and the camouflage set reduce, but do not remove, this bias.
5. **The benchmark was revised after looking at test results.**
   - Generator v1 was too easy. After inspecting v1 test and hard-mode results (fraud ROC-AUC ≈ 0.999; 0% mimic detection), we added overlap, a level-1/2 mimic training population, and the camouflage and hard-mode sets.
   - The v2 test results were also viewed before the camouflage set was added. Adding it did not change the main data or the models.
   - No model hyperparameter, threshold or policy value was ever fitted or tuned on test or hard data; those use train and validation only.
   - Still, the benchmark's *design* was shaped by test-set observations. Treat the numbers as a development benchmark, not a pristine one.

## Detection
6. **Strong mimicry.** Unseen level-3 mimics are detected 33% of the time. Behavioural detection of agents can be defeated by a capable adversary.
7. **Camouflaged human fraud.** ATO and APP scams that copy the victim's normal amounts, use quiet aged mule accounts and run on the victim's own device are intercepted only 27–28% of the time.
8. **Injection scanner.** It is a transparent pattern scorer with held-out phrasing recall of 0.44 and 4.6% false positives on benign pages. It is a supporting signal only.
9. **In-scope manipulation.** A hijacked agent that stays inside its mandate (allowed merchant, within limits) is not caught by the mandate. Our real-LLM test showed this: 10 of 10 in-limit upsells completed. The merchant-signed checkout binding now catches it (10 of 10 blocked), but only for merchants whose backend signs checkouts. Bill payments and transfers without a merchant cart still rely on mandate limits plus ML, and a compromised merchant backend could sign a wrong price.

## Security assumptions
10. The bank's consent surface is trusted, and the issuer key is protected. In the prototype it is a PEM file under `backend/secrets` (git-ignored); production needs an HSM/KMS.
11. Agent private keys are not stolen. If one is, budget, frequency, expiry and revocation bound the damage.
12. A customer socially engineered into signing a malicious mandate passes all gates by design. On test, ML intercepted 100% of these synthetic cases, but camouflaged variants would be harder.
13. The ledger, rate limiter and session store are in-memory or single-process. Multi-instance deployment needs a consistent shared store.
14. **Demo mode** returns the step-up code and a decision summary to the client, honours an `X-Demo-Network` header that simulates IP intelligence, and uses a default admin token. All of this must be disabled or changed outside a local demo.
15. Client telemetry can be forged by a determined attacker. It only influences risk pricing, never authority.

## Cost model
16. Sessions with no transaction use a notional ₹2,000 exposure (configurable). Multi-transaction sessions are decided once, at the final transaction. The live bank, by contrast, scores every payment.
17. The rule-based baseline is our own construction, not a bank's production rule set.

## Engineering
18. The Docker image is defined but was **not built or tested** in this environment.
19. PaySim and IEEE-CIS enrichment is not implemented.
20. The frontend is a single bundle of about 675 kB, not code-split.

## Not attempted
- No metric in the brief's list was skipped. `RESULTS_SUMMARY.csv` has a row for each.
- Not attempted: real-volunteer results (study ready, 0 collected), a real *browser*-agent framework against the mock bank (real tool-calling LLMs *were* tested), and synthetic-identity onboarding at scale (no onboarding flow in the mock bank).
