# Finals presentation (20 minutes) and Q&A preparation (5 minutes)

**Core message.** *Traditional banking security asks who is accessing the account. AEGIS-KYA also verifies which autonomous agent is acting, what authority the customer delegated, and whether the actual payment matches that authority and the merchant's own price.*

**Lead with the proof, not the synthetic AUC.** Real open-source LLMs obeyed poisoned checkout pages in 39 of 40 runs, and AEGIS-KYA let 0 harmful payments through. Put that slide right after the problem.

## 20-minute structure
| Min | Slide / segment | Content | Evidence |
|---|---|---|---|
| 0–2 | Problem | Agents pay on customers' behalf; bot controls cannot tell a good agent from a hijacked one. Three questions: who, authorised?, what action | Brief p.4 |
| 2–4 | Insight | Detection degrades (mimicry), so authority must be cryptographic. Show the separation of actor class and maliciousness | Research review §C |
| 4–6 | Architecture | Five layers; signed mandate plus agent proof; gates before the cost policy; no LLM in the decision | `architecture.svg` |
| 6–14 | **Live demo** | Human, legit agent, injected agent (signature), over-limit, stolen key, bot, replay of the mimic, audit | `DEMO_SCRIPT.md` |
| 14–15 | Real-LLM attack test | 39/40 hijacked, 39/39 blocked, 0 harmful, 10/10 legitimate allowed; before/after checkout binding | Evaluation page, `llm_agent_eval.json` |
| 15–18 | Results table | One row per metric (`RESULTS_SUMMARY.csv`); cost bars; ablations; hard mode with the naive 0% vs mimic-aware 74%; camouflage stress test | Evaluation page |
| 18–19 | Responsible design | Privacy (no key values, nothing on credential fields, consent); fairness for assistive-tech users; hash-chained audit; threat model | `threat_model.md` |
| 19–20 | Limitations and next steps | Synthetic data; volunteer study; camouflaged human fraud; ledger at scale; AP2 alignment | `LIMITATIONS.md` |

## Q&A preparation
**1. How do you identify an AI agent that behaves like a human?**
- Partly, and we say so. A detector trained only on classic automation labels every mimic human (0%), because pointer-stream presence is an automation artefact.
- With mimic-aware training we detect 100% at level 1 and 89% at level 2, but only 33% at an unseen level 3, at 1.3% human FPR.
- Residual tells are LLM think-time floors, sampling regularity and navigation efficiency.
- The real answer: we don't *need* to detect it to stop unauthorised payments. Any payment without a valid mandate falls to the transaction-risk model, and any payment with one is scope-checked.

**2. How do you detect a compromised agent with valid credentials?** *(We tested this with real LLMs: 39 of 40 were hijacked, 0 harmful payments went through.)*
- Credentials authenticate the agent; the mandate authorises the *transaction*. A hijacked agent with valid keys still cannot pay an unlisted payee, exceed the amount, budget or frequency, or reuse a nonce.
- If it stays inside scope, which is the residual risk, the blast radius is bounded by the mandate. The transaction model also scores the payee (age, fan-in) and the amount against history.

**3. Why is a signed mandate better than ordinary rule-based limits?**
- Rules are bank-wide and static, and anyone holding the session can use them.
- A mandate is per customer, per agent, per purpose. It is signed at consent time, bound to the agent's key, carries a nonce and expiry, and is verifiable offline by any party.
- It answers "did the customer authorise *this*?", which a rule cannot.
- Empirically, mandate gates catch 100% of the six mandate-attack typologies with 0 false gates on 304 legitimate mandated sessions, including the unseen replay attack.

**4. Can the agent's own model manipulate the trust score?**
- Not the authority part. Gates are deterministic and use only server-side state plus signatures the agent cannot forge.
- Agent-supplied content is data: scanned, never interpreted. No LLM is in the decision path.
- The agent *can* shape its behavioural telemetry, which is why behaviour only affects risk pricing, never authority.

**5. How do you prevent prompt injection from changing transaction authority?** *(Live proof: real Qwen models obeyed the page and were blocked; the in-limit upsell is caught by the merchant-signed checkout.)*
- Authority lives in a signed record issued by a non-agentic consent surface. Only a customer session can mint or revoke it, and agents get 403 (tested).
- Injected text cannot reach the registry or ledger (tested). The injected payment is simply out of scope.
- The scanner (0.80 recall on training phrasings, 0.44 on held-out ones) is an extra signal, not the control.

**6. How do you handle unknown agent frameworks?**
- The computer-use framework was held out entirely. LLM-agent recall on it was 1.0, and the full pipeline's cost there was ₹37.5 per 1,000.
- We caution that the generator shares design assumptions with training.
- Mandate checks are framework-agnostic. Unregistered agents are flagged `UNKNOWN_AGENT_PROVENANCE`.

**7. How do you balance fraud losses and customer friction?**
- The action minimises expected cost under the official matrix using calibrated probabilities (ECE 0.003). The single bias is tuned on validation.
- On test, legitimate friction is 4.0% vs 73% for rules and 30% for ML-only, with 100% fraud interception.
- Trade-off example: on the camouflage set a behaviour-only policy is cheaper because ₹20 step-ups are cheap, but it adds friction to 62% of legitimate users. We show this rather than hide it.

**8. How do you meet the 100 ms CPU budget?**
- Features are O(n) in pure Python/NumPy, Ed25519 verify takes about 0.1 ms, and the tree models run on a single row.
- p50 is 11.1 ms and p95 15.6 ms over 7,380 scorings on a laptop CPU, including JSON validation and sessions of up to 2,011 events (p95 13.7–15.6 ms across runs).
- Through the FastAPI stack in-process, p95 is 15.5 ms.

**9. How reproducible are your results?**
- One command (`scripts/run_pipeline.py`), fixed seeds, byte-identical dataset regeneration.
- Every dashboard chart reads `results/metrics.json`.
- 38 automated tests, including checkout binding, leakage and security invariants.

**10. How would this scale in a production bank?**
- Scoring is stateless and horizontally scalable.
- The mandate ledger moves to a strongly consistent store with atomic check-and-set on nonce, budget and frequency. The issuer key moves to an HSM/KMS.
- Agent registry onboarding goes through provider attestation. Payee intelligence comes from the bank's graph.
- Telemetry retention follows the DPDP Act. The model is recalibrated on real traffic and monitored for drift.

**Extra questions to be ready for**
- *Why is the full-pipeline AUC about 1.0?* Mandate attacks are unauthorised by definition. The point is the cryptographic enforcement; see the camouflage (0.877) and hard-mode numbers for the hard cases.
- *Is the data real?* The detector benchmark is synthetic. The attackers in §4.5 are real open-source LLMs. The consented volunteer study is ready; report its real count honestly on the day.
- *Why not just raise the mandate limit check?* Our real-LLM test found the gap a limit cannot close: an injected Rs 49,999 upsell inside an Rs 80,000 limit. The merchant-signed checkout fixes it (10 of 10 completed before, 0 after).
- *What about AP2 compliance?* AP2-inspired, not compliant: Ed25519 and a simplified schema instead of SD-JWT/ES256.
