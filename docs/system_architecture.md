# System architecture

![architecture](architecture.svg)

## Components and code map
| Layer | Responsibility | Code |
|---|---|---|
| L1 Ingestion | Event schema and validation; server-observed API calls; sanitised client telemetry; agent provenance events | `backend/app/schemas/events.py`, `backend/app/ingestion/session_store.py`, `backend/app/api/routes_bank.py` |
| L2 Actor detection | 95 behaviour and client features feeding a LightGBM 3-class model | `backend/app/features/behavioural.py`, `models/aegis_bundle.joblib` (`actor`) |
| L3 Signed-authority verification | Customer mandate (Ed25519 trust store, signature, delegation, scope, budget, frequency, revocation), merchant-signed checkout (exact payee and price), agent-key proof bound to both, replay | `backend/app/mandates/{crypto,issuer,registry,verifier}.py`, `backend/app/simulation/merchants.py` |
| L4 Transaction and provenance risk | History-relative transaction features; injection scanner; deviation after untrusted content | `backend/app/features/{transaction,profiles}.py`, `backend/app/scoring/injection.py` |
| L5 Decision | Calibrated risk models, gates, cost policy, trust score, reasons, counterfactual, audit | `backend/app/scoring/{engine,reasons}.py`, `backend/app/policies/cost_policy.py`, `backend/app/audit/logger.py` |
| Mock bank | SQLite customers, payees, transactions, mandates, agents, step-up | `backend/app/simulation/bank.py` |
| Live actors | Shopping agent (deterministic, vulnerable planner; optional OpenAI-compatible LLM), scripted bot | `backend/app/simulation/live_agents.py`, `agents/*/run.py` |
| Data generator | Motor models, scenarios, splits, registry and profile snapshots | `backend/app/simulation/{motors,generator,catalogue}.py`, `scripts/generate_dataset.py` |
| Control room and bank UI | React + TypeScript + Vite + Tailwind + Recharts | `frontend/src` |

## Request lifecycle: a payment from an agent
1. The agent authenticates: `POST /bank/agent-session` with an Ed25519 signature over `{purpose, agent_id, principal_id, ts}`. The ts window is 60 s, the agent must be registered and active, and the principal must have an active mandate.
2. Each request appends an `api_call` event. Optional `agent-telemetry` appends `agent_context` events, which are data only.
3. `POST /bank/pay` carries `{merchant_id, amount, txn_id, mandate, agent_proof, checkout}`. The checkout is signed by the merchant's backend, and the agent's proof includes its hash. All three are schema-validated, and a `transaction` event is created **server-side**. Mandates for merchant payments require a checkout.
4. `ScoringEngine.score(session)` runs:
   1. validate
   2. extract features
   3. `verify_session`
   4. actor model
   5. four calibrated risk models (full, behaviour, transaction, no-mandate counterfactual)
   6. gates
   7. expected-cost policy
   8. reasons (TreeSHAP plus fact checks)
   9. audit record
5. Only `allow` executes the payment. Mandate usage (amount, nonce, txn id) is committed to the ledger **after** execution. `step_up` creates an OTP that only the *customer* session can complete; agents get 403. `hold` and `block` record the attempt.

## Trust boundaries
| Source | Trust | Handling |
|---|---|---|
| Mandate (signed by issuer) | Trusted only if the signature verifies against the trust store | Every field is re-checked against the transaction |
| Agent proof | Trusted only if signed by the key bound in the mandate | Binds the exact payee, amount, txn id and checkout hash |
| Merchant checkout | Trusted only if signed by the merchant's registered key | Payment must equal its payee and total exactly |
| Merchant web page text | Untrusted (can carry injected text) | Shown to the agent; can never change the signed checkout |
| Client telemetry | Untrusted | Session id overwritten; timestamps clamped to the session window; credential fields dropped; server-only event types rejected; capped |
| Agent context (pages, tool output) | Untrusted, attacker-controllable | Stored as data, scanned, never interpreted; cannot reach registry, mandate or ledger state |
| Declared agent id (header) | Claimed | Must match the mandate agent across the whole session |

## Scoring API contract
`POST /api/v1/score-session` accepts `{session_id, principal_id?, events:[...]}` or a bare event list. It returns:

```json
{"session_id":"…","actor_class":"llm_agent","actor_probabilities":{"human":0.0,"scripted_bot":0.0,"llm_agent":1.0},
 "declared_agent":true,"agent_trust_score":0,"fraud_probability":0.97,"model_fraud_probability":0.99,"action":"block",
 "decision_basis":"security_gate","reason_codes":["PAYEE_SCOPE_VIOLATION","AMOUNT_LIMIT_EXCEEDED","POSSIBLE_PROMPT_INJECTION"],
 "reasons":[{"code":"…","severity":"critical","direction":"risk","message":"…","evidence":{…}}],
 "mandate_status":"invalid_for_transaction","mandate_checks":[…],"trust_components":{…},
 "exposure_amount":95000,"expected_costs":{"allow":…,"step_up":…,"hold":…,"block":…},
 "counterfactual_without_mandate":{"action":"block","fraud_probability":…},"scoring_latency_ms":12.4,"model_version":"…"}
```

The values above are illustrative. The full OpenAPI schema is at `http://127.0.0.1:8000/docs`.

## Event schema (input)
- **Required:** `session_id`, `timestamp` (ms), `event_type` ∈ {page_view, click, keystroke, form_submit, api_call, transaction}.
- **Documented extensions:** `pointer_move`, `scroll`, `agent_context`.
- **Device** (`device_id`, `user_agent`, `platform`, `screen_w/h`, `timezone`, `language`, `webdriver`, `touch`, `ip_type`) and **client** (`channel`, `declared_agent_id`, `sdk`) attributes. These may appear on any event and are usually on the first.
- **Transactions:** `txn_id`, `txn_type`, `amount`, `currency`, `payee_id`, `payee_name`, `new_payee`, `merchant_category`, optional payee intelligence (`payee_account_age_days`, `payee_fan_in_7d`), `mandate` and `agent_proof`.
- **Keystrokes:** `key_class` ∈ {char, backspace, nav, enter, paste} and `hold_ms` only. Key values and field contents are never accepted.

## Performance budget
The p95 for the full path is 15.6 ms on a laptop CPU (`results/latency_benchmark.json`; 13.7–15.6 ms across runs).

| Stage | Mean |
|---|---|
| Five tree models with TreeSHAP | 6.0 ms |
| Policy and reasons | 4.2 ms |
| Features and mandate checks (Ed25519 verify ≈ 0.1 ms) | 1.5 ms |
| Validation | 0.5 ms |

Horizontal scaling is stateless except for the mandate ledger. In production that ledger belongs in a strongly consistent store (e.g. Postgres or Redis with an atomic check-and-set on nonce and budget).
