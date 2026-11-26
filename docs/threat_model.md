# Threat model

**Assets:** customer funds and account; delegated authority (mandates); agent private keys; the bank issuer key; decision integrity; behavioural telemetry (personal data).

**Adversaries**
1. External fraudster with stolen credentials (human or automated).
2. Bot operator (credential stuffing, card testing, mule farming, scraping).
3. Prompt-injection attacker who controls content an agent reads (merchant page, email, tool output).
4. Attacker who has stolen an agent's session token or mandate, but not its private key.
5. Malicious agent provider or rogue agent.
6. Social engineer who manipulates the *customer* (APP scam), including into signing a mandate.
7. An adversary probing the scoring system itself (evasion, explanation mining, DoS).

| # | Threat (STRIDE / OWASP ASI) | Attack in our simulator | Control | Residual risk |
|---|---|---|---|---|
| T1 | Agent goal hijack (ASI01, Tampering) | Injected merchant page redirects payee or raises amount (tested with real open-source LLMs) | Mandate payee/amount/action gates; **merchant-signed checkout binding** (payment must equal the merchant's signed total); deviation-after-untrusted-content signal; injection scanner | Merchants that do not sign checkouts (or bill payments / transfers without a merchant cart) fall back to mandate limits plus ML; a compromised *merchant backend* can sign a wrong price |
| T2 | Forged or tampered mandate (Spoofing, Tampering) | Edited `amount_max` / `allowed_payees`; mandate self-signed by attacker key | Ed25519 signature over the canonical model; issuer trust store | Compromise of the bank issuer key (mitigation: HSM/KMS, rotation, kid pinning) |
| T3 | Replay (Repudiation) | Re-submit a used proof (same nonce or txn id) | Ledger of consumed nonces and txn ids; in-session replay check | The ledger must be strongly consistent across replicas (prototype: single process) |
| T4 | Stolen session or mandate, wrong key (ASI03) | Hijacked agent session; proof signed by a clone key | Proof of possession of the mandate-bound key; declared-identity consistency | Theft of the agent's *private key* defeats this. Then budget, frequency, expiry and ML limit the blast radius |
| T5 | Expired or revoked authority | Old mandate; customer-revoked mandate; revoked agent | Validity window; mandate and agent revocation lists | Revocation propagation delay in distributed deployments |
| T6 | Runaway or compromised agent loop (ASI08) | Many in-limit purchases | Cumulative budget and frequency gates | None within the budget, by design |
| T7 | Undeclared automation (credential stuffing, ATO bots, undeclared agents) | Scripts, DOM agents, computer-use agents | Three-class detector; `UNDECLARED_AUTOMATION`; failed-login and velocity features | Human-mimicking agents: 33% detection at unseen level 3 |
| T8 | Mule and APP-scam typologies (ASI09) | Fresh/aged mules, structuring; victim coached on a call; scam-induced *valid* mandate | Transaction model: amount vs history, payee age and fan-in, structuring, velocity | Camouflaged fraud (normal amount, quiet aged mule, victim's device): about 72% of human cases missed in our stress test |
| T9 | Context poisoning of the control plane (ASI06) | Injected text claiming to be "system" instructions | No LLM in the decision path; untrusted content cannot write to registry, ledger or mandates (tested) | n/a |
| T10 | Telemetry forgery | Client posts fake events or server-only types | Session id forced server-side; type allow-list; timestamps clamped; transactions only created server-side | A determined client can still fabricate *behavioural* telemetry, which is why authority is not decided by behaviour |
| T11 | Explanation mining / oracle attacks | Repeatedly probing decisions | Customers get a generic message; detailed reasons only on the admin API (demo mode exposes a summary, documented); rate limits | Demo mode must be off in production |
| T12 | DoS on scoring | Huge payloads, floods | 2 MB body limit; ≤5,000 events per session; per-IP rate limits; O(n) features | Prototype limiter is in-memory, per process |
| T13 | Privacy harm from telemetry | Keystroke-dynamics capture | No key values; nothing on credential fields; consent before collection; the audit log stores an input digest, not raw events | Behavioural data is still personal data: retention limits and DPDP Act 2023 obligations apply in production |
| T14 | Unfair friction | Assistive-technology users look "automated" | Fairness tracking by interaction style; detection never blocks on its own (the cost policy prices risk) | Real-user distribution unknown until volunteer data is collected |
| T15 | Secret leakage | Issuer key in repo or frontend | Key generated at first start under `backend/secrets` (git-ignored); agent keys under `agents/.keys` (git-ignored); frontend holds no signing keys | The demo admin token is a documented default and must be changed |

**Security invariants enforced in code and tests**
- A hard mandate failure always produces `block`. `test_gate_cannot_be_overridden_by_model` monkeypatches every model to output 0.
- Only customer sessions can mint mandates or complete step-up (`test_agent_cannot_mint_mandates_or_complete_step_up`).
- Credential keystrokes and server-only event types are never stored (`test_telemetry_never_keeps_credential_keystrokes`).
- Untrusted agent context cannot alter authority state (`test_untrusted_agent_context_cannot_change_authority`).
- The audit chain detects edits (`test_audit_chain_is_tamper_evident`).
