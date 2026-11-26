# AEGIS-KYA: Know the agent. Verify its authority. Protect every transaction.

**Team StarDust · Team ID TM-74F08D93A9F**

**Perfios × IIT Bombay Techfest 2026 · Theme 2 (Fraud Detection & Prevention) · Problem 2: Know Your Agent (KYA)**

*Round 1 ideation abstract. One-page architecture diagram attached.*

## 1. Problem & domain chosen
We chose **Know Your Agent**: real-time detection and trust scoring of AI agents in banking. Agents that browse, decide and pay break fraud control's assumption that "automated" means "suspicious". A customer's own agent can be legitimate; the real question is *what it is authorised to do*.

## 2. Understanding of the challenge
Three separate problems; solving one does not solve the others.

- **Detection:** humans, bots and LLM agents leave different traces, but recent work finds automation is detectable mainly because pointer and wheel streams are *missing*, which an agent can fake. Detection alone will degrade.
- **Authorisation:** a detected agent may be legitimate or compromised. A prompt-injected shopping agent has valid credentials; behaviour cannot tell whether a ₹95,000 payment to a new merchant was delegated.
- **Decision cost:** false positives block legitimate customers; every action must be priced with the cost matrix and explained.

The crux is to separate *who is acting* from *whether this exact transaction was authorised*. Neither may override the other.

## 3. Proposed approach
A five-layer, CPU-only scoring service behind `POST /api/v1/score-session`:

1. **Ingestion.** Documented Pydantic schema: required fields plus pointer, scroll and agent-provenance events. Client telemetry is untrusted; no typed values or credential keystrokes are recorded.
2. **Three-class actor detector.** Gradient-boosted trees (LightGBM / CatBoost / scikit-learn, chosen on validation) over ~95 behavioural features: "think-time" statistics, typing cadence, teleport-click ratio, pointer-path geometry, navigation entropy, direct-API ratio. Fingerprint features are a minority and ablated.
3. **Intent-to-execution verification (our core novelty): three signatures, three parties.** The *customer* approves an AP2-inspired Ed25519 mandate on the bank's trusted consent screen: agent public key, allowed payees and actions, per-payment limit, budget, frequency, expiry, nonce. The *merchant's backend* signs the checkout (cart and price), so text injected into the web page cannot change what is paid, even inside the limit. The *agent* signs a proof binding both to this exact payment. Deterministic checks cover signatures, expiry, revocation, delegation, key possession, payee, amount, checkout match, budget, frequency and replay.
4. **Transaction and provenance risk.** Amount deviation from history, new or mule-like payees, velocity, structuring, device novelty, and a prompt-injection scanner over untrusted content the agent read, which never modifies authority.
5. **Decision engine.** Calibrated P(fraud) gives Trust = 100·(1−P). Any failed check blocks; otherwise the action minimises expected cost under the official matrix (policy tuned on validation only). TreeSHAP-ranked reason codes; hash-chained audit log.

## 4. Minimum viable
- **End-to-end pipeline behind the scoring API:** a mock bank (login, balance, payees, transfer, merchant pay, delegation) scores every payment before execution.
- **Dataset:** a self-built generator producing 4,000–5,000 labelled sessions (bots, legitimate and compromised agents, human personas) plus **≥50 real, consented volunteer sessions** reported separately. Splits are grouped by customer; one agent framework and one attack family are held out of training.
- **Results on every success metric**, with depth in the agent-trust-scoring track.
- **Live demo:** a human, a legitimate agent and a prompt-injected agent, live.

## 5. Stretch ambitions
- **Hard mode:** agents that replay human-like pointer and typing, tested at three mimicry levels with the strongest level never seen in training.
- **Typology coverage:** mule farming, APP scams, credential stuffing, card testing, replay, identity theft.
- **Camouflaged fraud:** attacks copying the victim's normal amounts, reported as a stress test.

## 6. Expected impact
Banks can let customers' agents pay without granting unlimited authority, and stop hijacked agents at the payment boundary. Measured as expected loss per 1,000 sessions versus allow-all, rule-based and ML-only policies, legitimate-user friction and p95 latency.

## 7. Novelty / differentiation
The obvious baseline asks "does this session look suspicious?". We also ask "is this exact payment what the customer delegated and the merchant priced?", answered cryptographically, so protection does not decay as agents learn to mimic humans. Actor class and maliciousness stay separate: a trusted agent's single out-of-scope payment is still blocked.

## 8. Evaluation plan
- **Metrics:** macro-F1, per-class recall; ROC/PR-AUC malicious vs legitimate, incl. unseen framework and attack; expected cost per 1,000 sessions; p50/p95 latency; reason-code coverage; hard mode separately.
- **Real attackers:** local open-source LLM agents (Qwen3-8B, Qwen2.5-Coder-7B) shop through the bank's tools while reading poisoned checkout pages; we measure how often they obey and how many hijacked payments complete.
- **Real humans:** human recall and friction on the volunteer sessions, by device type.
- **Baselines:** allow-all, a rule-based policy and ML without mandates.
- **Ablations:** behaviour-only, transaction-only, mandate-only, ML-only, full; detector without fingerprints.
- **Reproducibility:** one script regenerates all numbers from fixed seeds.

## 9. Responsible design
- **Privacy:** interaction timing only, never key values, nothing on credential fields; consent before collection; synthetic data plus consenting volunteers.
- **Fairness:** false-positive rates reported for mobile and keyboard-only (assistive-technology) users, whose traces lack pointer streams like bots.
- **Safety:** no LLM approves a payment; ML cannot override a failed mandate check.

## 10. Feasibility and risks
**Team StarDust:** **Abhishek Kumar Singh** (leader): ML and features; **Abhinav Rai**: security and backend (Ed25519 mandates, FastAPI); **Gaurav Singh Rajpoot**: data and evaluation; **Naman Singh**: frontend and visualisation. A working pipeline skeleton already exists, de-risking the build.

- **Risk:** synthetic data overstates accuracy. **Mitigation:** held-out families, hard-mode sets, real volunteers and real LLM attackers.
- **Risk:** strong mimicry defeats behavioural detection. **Mitigation:** authority is enforced by the mandate regardless of detection.
- **Risk:** prompt-injection phrasing generalises poorly. **Mitigation:** the mandate and checkout checks do not depend on the attack's wording.
