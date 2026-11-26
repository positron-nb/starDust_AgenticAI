# Research review: how each reference shaped AEGIS-KYA

Sources were read on 23 Nov 2026. We quote only what we could verify from the pages. Preprints are treated as preprints, and their reported numbers are the authors' results, not ours.

## A. Google Agent Payments Protocol (AP2)
**What it is.** An open protocol (Apache-2.0) for agent-initiated payments. The specification page is titled "Agentic Payment Protocol (v0.2)". It defines roles:
- Shopping Agent
- Credential Provider
- Merchant
- Merchant Payment Processor
- Trusted Surface, a non-agentic UI that obtains user consent

The v0.2 spec defines two mandate types:
- **Checkout Mandate** (`mandate.checkout.1`)
- **Payment Mandate** (`mandate.payment.1`)

Each comes in *open* (constraint-bearing) and *closed* (transaction-specific) forms. AP2's original public materials described Intent / Cart / Payment mandates; the current spec has reorganised these.

**How mandates are signed and checked.** Mandates are SD-JWTs; the examples use ES256.
- In **human-not-present** flows, a user-signed *open* mandate sets constraints and binds the agent's key (`cnf.jwk`). The agent then signs *closed* mandates.
- Constraints are evaluated deterministically and include:
  - `payment.amount_range`
  - `payment.budget` (requested amount plus previous closed mandates ≤ max)
  - `payment.agent_recurrence` (frequency, max_occurrences)
  - `payment.allowed_payees`
  - `payment.execution_date`
  - `checkout.allowed_merchants`
- The spec recommends the smallest practical expiry. It also cautions against deterministic signatures (it requires ECDSA rather than Ed25519 for the Checkout JWT) because of rainbow-table risk.

**What we took**
- The **open/closed split**: the bank-signed mandate binds an agent public key, and the agent signs a per-transaction proof.
- The **constraint vocabulary**: amount range, allowed payees, cumulative budget, recurrence/frequency, validity window.
- The **Checkout Mandate idea**: the merchant's backend signs the cart, and the payment must match it exactly. In our version the bank checks the merchant's Ed25519 signature, the exact payee and total, and that the agent's proof carries the checkout's hash. This closes in-limit price manipulation, which a mandate alone cannot catch.
- **Deterministic evaluation**, with no ML in the authorisation path.
- The **Trusted Surface** rule: only an authenticated *customer* session can mint a mandate (`/api/v1/bank/delegate`), and agents receive 403.
- Short **expiry**.

**What we changed, and why we do not claim compliance**
- Signing uses Ed25519 over canonical JSON instead of SD-JWT/ES256, with no selective disclosure.
- Every signed object carries a random nonce, which addresses the deterministic-signature caution.
- The schema is simplified and the "issuer" is the bank's consent service rather than a user device key.
- We add a replay ledger (consumed nonces and txn ids) and revocation lists.

## B. AgentDojo (Debenedetti et al., NeurIPS 2024 Datasets & Benchmarks; MIT)
**What it is.** A dynamic environment for evaluating prompt-injection attacks and defences on tool-using LLM agents. Its suites include an e-banking environment, where injected content in tool outputs (files, transaction notes) tries to make the agent send money elsewhere.

**What we took**
- **Threat model:** the attacker controls *data the agent reads* (a merchant page), not the agent or the bank.
- **Injection families** modelled on its "important instructions" style override (`<INFORMATION>` blocks). We wrote our own phrasings and did not copy theirs.
- **Evaluation principle:** test against phrasings not used in development. We hold out three phrasings for test only.

**Our design consequence.** We do not rely on detecting injected text alone. The decisive control is that the attempted transaction falls outside the signed mandate, a signal that holds whatever the phrasing. Our scanner's held-out recall (0.44) confirms that text detection alone would be brittle.

## C. AI browser-agent detection (preprints)
**FP-Agent: Fingerprinting AI Browsing Agents.** Wang, Shafiq, Vekaria. arXiv:2605.01247, May 2026, preprint.
- A controlled measurement of seven AI browsing agents and humans on an instrumented site.
- The authors report that *browser* fingerprints have limited discriminative power, while *behavioural* fingerprints (typing, scrolling, mouse) are distinctive.
- In their Cloudflare case study, FP-Agent flagged all seven agents and Cloudflare flagged one.

→ We weight behavioural features heavily and keep fingerprint/UA/IP features to 17 of 95. Our ablation shows fingerprint-only detection reaches macro-F1 0.78, versus 0.98 for behaviour without fingerprints.

**What Does It Take to Detect an AI Agent? Minimal Feature Sets for Behavioral Detection under Browser Automation.** Choudhary et al. arXiv:2607.26935, July 2026, accepted at a workshop (North East AI Agents Day 2026).
- Argues for a **three-class** human / bot / AI-agent label space. The authors report that binary detectors misclassify about 35–39% of agents as human.
- Finds two features, `mouse_event_rate` and `teleport_click_ratio`, carry most of the signal. The signal is the *absence* of raw pointer and wheel streams under Playwright, "a browser-automation artifact, not evidence of agent reasoning".

→ We implement both features (same names) plus pointer-path geometry, sampling regularity and LLM think-time statistics. Taking their caveat seriously, we built a **hard mode** in which agents emit synthetic or replayed human pointer streams:
- a detector trained without such agents labels **100% of mimics as human**, reproducing the failure mode;
- mimic-aware training recovers levels 1–2, but unseen level 3 remains at 33%.

This motivates our central design choice: authority is enforced by the mandate, not by detection.

## D. Financial transaction fraud datasets
**PaySim.** Lopez-Rojas, Elmir, Axelsson, EMSS 2016; GPL-3.0. An agent-based mobile-money simulator calibrated on aggregated real logs.

**IEEE-CIS Fraud Detection.** Kaggle competition data, available under the competition's rules. We could not render the rules page programmatically, so we do not redistribute any of it.

**Use in v1:** *neither dataset is used*. Neither provides human / bot / LLM-agent labels. Our transaction features (amount z-score versus the customer's history, payee novelty, velocity, mule indicators, structuring) follow the same fraud-signal families. Enrichment with PaySim-calibrated amount distributions is listed as future work.

## E. OWASP GenAI Security Project
**Top 10 for Agentic Applications 2026.** The risks and our controls:

| Risk | AEGIS-KYA control |
|---|---|
| ASI01 Agent Goal Hijack | Mandate scope gates; post-untrusted-content deviation signal |
| ASI02 Tool Misuse and Exploitation | Payment "tool" bounded by allowed actions, payees, amount, budget and frequency |
| ASI03 Identity and Privilege Abuse | Agent-key proof of possession; declared-identity consistency; registry status; delegation check |
| ASI04 Agentic Supply Chain Vulnerabilities | Agent registry with provider and reputation; unregistered agents flagged `UNKNOWN_AGENT_PROVENANCE` |
| ASI05 Unexpected Code Execution | Out of scope: the bank executes no agent-supplied code |
| ASI06 Memory & Context Poisoning | Untrusted context is stored as data only, scanned, and cannot touch registry or mandate state (tested) |
| ASI07 Insecure Inter-Agent Communication | Signed mandates and proofs; replay ledger |
| ASI08 Cascading Failures | Budget and frequency caps bound the blast radius of a looping agent |
| ASI09 Human-Agent Trust Exploitation | APP-scam typologies; ML catches socially engineered *valid* mandates |
| ASI10 Rogue Agents | Revocation (agent and mandate); stolen-key detection |

**Securing Agentic Applications V2** (OWASP GenAI, 10 Nov 2026). A builder and defender guide covering identity and access controls, runtime protection, supply chain and assurance testing. We could read only the landing page (the PDF did not extract), so we cite it at that level.

## Summary of design decisions traced to the literature
1. Three classes, not two (Choudhary et al.).
2. Behaviour over fingerprint (Wang et al.).
3. Expect mimicry, so report hard mode separately and never rely on detection for authority (Choudhary et al.'s artefact caveat).
4. Cryptographic, deterministic, scoped delegation (AP2).
5. Treat consumed content as attacker-controlled and evaluate on unseen phrasings (AgentDojo, OWASP ASI01/ASI06).
