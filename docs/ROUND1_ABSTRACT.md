# AEGIS-KYA: Know the agent. Verify its authority. Protect every transaction.

**Team StarDust · Team ID TM-74F08D93A9F**

**Perfios × IIT Bombay Techfest 2026 · Theme 2 (Fraud Detection & Prevention) · Problem 2: Know Your Agent (KYA)**

*Round 1 ideation abstract. One-page architecture diagram attached.*

## 1. Problem & domain chosen
We chose **Know Your Agent**: real-time detection and trust scoring of AI agents in banking. Agents that browse, decide and pay break a core assumption of fraud control, that "automated" means "suspicious". A customer's own agent can be legitimate, so the real question becomes *what it is authorised to do*.

## 2. Understanding of the challenge
There are three separate problems, and solving one does not solve the others.

- **Detection:** humans, bots and LLM agents leave different traces, but recent work finds automation is detectable mainly because pointer and wheel streams are *missing*, which an agent can fake. Detection alone will degrade.
- **Authorisation:** a detected agent may be legitimate or compromised. A prompt-injected shopping agent has valid credentials; behaviour cannot tell whether a ₹95,000 payment to a new merchant was delegated.
- **Decision cost:** false positives block legitimate customers and agents. Every action must be priced with the cost matrix and explained to an analyst.

The crux is to separate *who is acting* from *whether this exact transaction was authorised*. Neither may override the other.

## 3. Proposed approach
A five-layer, CPU-only scoring service behind `POST /api/v1/score-session`:

1. **Ingestion.** A documented Pydantic schema covers the required fields plus pointer, scroll and optional agent-provenance events. Client telemetry is treated as untrusted; no typed values or credential keystrokes are recorded.
2. **Three-class actor detector.** Gradient-boosted trees (LightGBM / CatBoost / scikit-learn, chosen on validation) over about 95 behavioural features: "think-time" statistics, typing cadence, teleport-click ratio, pointer-path geometry, navigation entropy and direct-API ratio. Fingerprint features are a minority and will be ablated.
3. **Intent-to-execution verification (our core novelty).** An AP2-inspired signed mandate (Ed25519) issued only by the bank's trusted consent surface. It binds the principal, the agent's public key, allowed payees and actions, the per-transaction amount, a cumulative budget, frequency, expiry and a nonce. For each payment the agent signs a proof with its own key. Deterministic checks cover signature, trust store, expiry, revocation, delegation, key possession, payee, amount, budget, frequency and replay.
4. **Transaction and provenance risk.** Amount deviation from history, new or mule-like payees, velocity, structuring, device novelty, and a transparent prompt-injection scanner over untrusted content the agent consumed. That content is data and never modifies authority.
5. **Decision engine.** Calibrated P(fraud) gives Trust = 100·(1−P). Any hard mandate failure blocks. Otherwise the action minimises expected cost under the official matrix, and the policy is tuned on validation only. Reason codes are ranked by TreeSHAP and every decision gets a hash-chained audit record.

## 4. Minimum viable
- **End-to-end pipeline behind the scoring API:** a mock bank (login, balance, payees, transfer, merchant pay, delegation) scores every payment before execution.
- **Dataset:** a self-built generator producing ≥1,000 labelled sessions (target 4,000–5,000) with ≥50 human sessions, covering bots, legitimate agents and compromised agents. Splits are grouped by customer, and one agent framework and one attack family are held out of training entirely.
- **Results on every success metric**, with depth in the agent-trust-scoring track.
- **Live demo:** a human, a legitimate agent and a prompt-injected agent in real time.

## 5. Stretch ambitions
- **Hard mode:** agents that replay human-like pointer and typing, tested at three mimicry levels with the strongest level never seen in training.
- **Typology coverage:** mule farming, APP scams, credential stuffing, card testing, mandate replay and identity theft.
- **Optional real-LLM planner:** a local open-source model via an OpenAI-compatible endpoint.

## 6. Expected impact
Banks can allow customers' agents without granting unlimited authority, and stop hijacked agents at the payment boundary. Measured as expected loss per 1,000 sessions against allow-all, rule-based and ML-only policies, legitimate-user friction, and p95 latency against 100 ms.

## 7. Novelty / differentiation
The obvious baseline asks "does this session look suspicious?". We additionally ask "is this exact transaction what the customer delegated to this agent?", answered cryptographically and deterministically. Actor class and maliciousness stay separate, so a trusted agent's single out-of-scope payment is still blocked.

## 8. Evaluation plan
- **Metrics:** macro-F1 and per-class recall; ROC-AUC and PR-AUC for malicious vs legitimate sessions, overall and on the unseen framework and unseen attack; expected cost per 1,000 sessions; p50 and p95 latency; reason-code coverage; hard mode reported separately.
- **Baselines:** allow-all, a rule-based policy and ML without mandates.
- **Ablations:** behaviour-only, transaction-only, mandate-only, ML-only, full pipeline; detector without fingerprint features.
- **Reproducibility:** one script regenerates all numbers from fixed seeds.

## 9. Responsible design
- **Privacy:** interaction timing only, never key values, nothing on credential fields; consent before collection; synthetic data plus consenting volunteers.
- **Fairness:** false-positive rates reported for mobile and keyboard-only (assistive-technology) users, whose traces lack pointer streams like bots.
- **Safety:** no LLM approves a payment; ML cannot override a failed mandate check.

## 10. Feasibility and risks
**Team StarDust:** **Abhishek Kumar Singh** (leader): ML and feature engineering (actor and risk models); **Abhinav Rai**: security and backend (Ed25519 mandates, FastAPI); **Gaurav Singh Rajpoot**: data and evaluation (session generator, metrics); **Naman Singh**: frontend and visualisation (control room, mock bank). A working pipeline skeleton already exists, which de-risks the build.

- **Risk:** synthetic data overstates accuracy. **Mitigation:** held-out families, hard-mode and camouflaged-fraud sets, real volunteer sessions.
- **Risk:** strong mimicry defeats behavioural detection. **Mitigation:** authority is enforced by the mandate regardless of detection.
- **Risk:** prompt-injection phrasing generalises poorly. **Mitigation:** the deviation-based signal does not depend on the wording of the attack.
