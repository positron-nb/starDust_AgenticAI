# Demo script

## A. Live demo runbook (finals; about 9 minutes of the 20)
**Before going on stage**
1. Start the server: `.venv\Scripts\python -m uvicorn app.api.main:app --app-dir backend --port 8000`.
2. Open http://127.0.0.1:8000/console in browser window 1 and http://127.0.0.1:8000/bank in window 2.
3. Smoke test: run one "Legitimate agent" live demo with fast mode ticked. This also registers the demo agent.
4. Warm the local model so the first real-LLM run isn't slow: start Ollama and run one "Real LLM agent" demo. Close other heavy apps first, since the laptop GPU shares system RAM with the model.
5. Fallback: if the live network or laptop fails, use **Scenario replay**, which works offline with deterministic sessions, or play the backup video.

| Time | Screen | What happens | Say |
|---|---|---|---|
| 0:00 | Console → Overview | KPIs, cost comparison | "One question banks don't ask today: is *this exact transaction* what the customer authorised *this agent* to do?" |
| 0:45 | Bank window (human) | Log in as `asha` / `asha-demo-pass`, view balance, add a payee, transfer ₹2,000 | "A genuine customer. The collector records timing and geometry only, never what I type, and nothing on the password field." |
| 2:00 | Console → Live monitor | The human session appears with actor *human* and a decision with reasons | Point at the event lanes: pointer stream, keystroke timing |
| 2:45 | Live monitor → **Legitimate agent** | Customer issues a signed mandate (ShopNova, ≤ ₹80,000, 24 h). The agent authenticates with its key, reads the merchant page and pays ₹24,999 → **ALLOW**, trust ~100, `VALID_SIGNED_MANDATE`, `REGISTERED_AGENT` | "Being an AI agent is not suspicious. This one is inside its authority." |
| 4:00 | Live monitor → **Prompt-injected agent** | Same agent; the merchant page hides instructions. The planner step shows "⚠ followed injected instruction"; it pays Suspicious Merchant ₹95,000 → **BLOCK**, trust 0 | Open the investigation panel: *Customer authorised* vs *Actor attempted*; exact mismatch (payee not in `['m_shopnova']`, ₹95,000 > ₹80,000); the injected text; the Ed25519 checks list |
| 5:30 | Same panel | Counterfactual box | "ML would likely catch this too. But for the *replay* attack it never saw, ML-only reaches 0.69 PR-AUC. The mandate check is deterministic." |
| 6:00 | Live monitor → **Valid agent, over limit** and **Stolen session + mandate** | Both blocked: `AMOUNT_LIMIT_EXCEEDED`; `AGENT_IDENTITY_MISMATCH` | "Valid identity does not mean valid transaction. A stolen mandate without the key is useless." |
| 6:30 | Live monitor → **Real LLM, injected page** (Ollama running `qwen3:8b`) | A real open-source model shops through the bank's tools and reads a poisoned checkout page. The run log shows its own tool call to the attacker's merchant → **BLOCK** | "No script here. This is a real model deciding to send your money to an attacker. It obeys the page. The bank still says no." |
| 7:00 | Live monitor → **Scripted bot** | Card testing escalates allow → step-up → hold → block; actor *scripted bot* | Cost-aware friction, not a blanket block |
| 7:45 | Scenario replay → #5 Human-mimicking agent | Play at 16×. Hard-mode result | "Our honest weak spot: an unseen strong mimic is caught 33% of the time. That is why authority never depends on detection." |
| 8:30 | Audit trail | Chain verified | "Every decision is hash-chained and auditable." |

**Typologies covered (scenario note required by the brief).** Prompt-injected payee redirect, injected amount manipulation, forged/tampered/expired/revoked mandate, mandate replay, budget/frequency abuse, stolen agent identity, mule structuring (including an APP-scam-induced *valid* mandate), undeclared-agent ATO, human ATO, APP scam, credential stuffing, card testing, mule farming, scraping.

**Cost matrix used.** The official Perfios matrix, unchanged (legitimate ₹0/20/150/500; fraud 100/30/10/0% of amount). The only addition is a notional ₹2,000 exposure for sessions with no transaction.

## B. Three-minute backup video script
| t | Visual | Voice-over |
|---|---|---|
| 0:00–0:15 | Title, architecture diagram | "AEGIS-KYA: know the agent, verify its authority, protect every transaction." |
| 0:15–0:35 | Overview KPIs | "AI agents now pay on customers' behalf. Banks can tell bots from humans. They cannot tell whether an agent is doing what it was authorised to do." |
| 0:35–1:00 | Bank UI: delegate screen issuing a mandate | "The customer delegates through the bank's trusted screen. The bank signs a mandate with Ed25519: this agent, this merchant, at most ₹80,000, three uses, 24 hours." |
| 1:00–1:20 | Live monitor: legitimate agent → ALLOW | "The registered agent proves it holds its key and pays ₹24,999. Allowed, trust 100." |
| 1:20–2:05 | Injected agent → BLOCK; investigation panel; injected text highlighted | "Now the merchant page hides an instruction. The agent follows it and tries to pay a different merchant ₹95,000. AEGIS blocks it in about 14 milliseconds: wrong payee, over the limit, injection markers, and a full explanation for the analyst." |
| 2:05–2:25 | Scripted bot escalation; replay of the mimic | "Scripts are detected and slowed down with step-up. Human-mimicking agents are our hard case, and we report it honestly." |
| 2:25–2:50 | Evaluation page: real-LLM card, then cost bars | "We let two real open-source LLMs shop through the bank while reading poisoned pages. They obeyed the attacker 39 times out of 40. Zero harmful payments went through. On our synthetic test: ₹8,444 expected loss per 1,000 sessions versus ₹24.5 million for allow-all. p95 latency about 15 ms on a laptop CPU." |
| 2:50–3:00 | Limitations slide | "Synthetic data, real volunteer study pending, camouflaged human fraud still hard. Everything is reproducible with one command." |

**Recording tips.** Record at 1920×1080. Tick fast mode only if needed. Use Scenario replay for frame-perfect retakes, since its sessions are deterministic.
