# Dataset card: AEGIS-KYA synthetic agent-session dataset (v2)

| Field | Value |
|---|---|
| Version | v2, seed 20261123; regenerate with `python scripts/generate_dataset.py --seed 20261123` |
| Content | Time-ordered banking session event logs in the AEGIS-KYA API input schema |
| Size | main 5,000 sessions / 476,039 events; hard mode 870; camouflage 400 |
| Real human sessions | **0** (consented capture workflow ready; see below) |
| Simulated human sessions | 1,300 (main), 300 (hard) |
| Personal data | None. All customers, devices, payees, accounts and amounts are synthetic |
| Licence | Released with the repository for evaluation and reproducibility |

## Files
| File | Content |
|---|---|
| `data/raw/sessions_{main,hard,camouflage}.jsonl.gz` | One session per line: `{session_id, principal_id, events}` |
| `data/raw/labels_{main,hard,camouflage}.csv` | Labels (kept separate from events) |
| `data/splits/{train,val,test,hard,camouflage}.txt` | Session ids per split |
| `data/metadata/principal_profiles.json` | Customer history profiles used for history-relative features |
| `data/metadata/mandate_registry.json` | Issuer trust store (dataset issuer public key), agent registry, revocations, prior-usage ledger, consumed nonces |
| `data/metadata/generator_config.json`, `dataset_stats.json` | Configuration and statistics |
| `data/processed/features_*.csv.gz`, `feature_groups.json` | Extracted features (rebuildable) |
| `data/demo/scenarios.json` | Nine deterministic demo sessions |

**Label columns:** `actor_class` (human / scripted_bot / llm_agent), `malicious` (0/1), `scenario`, `framework` (generator motor), `typology`, `split`, `hard_mode`, `hard_level`, `exposure_amount`, `n_txn`, `declared_agent`, `telemetry`, `injection_family`, `data_source`. Labels never appear in events, and generator identifiers never appear in features. Both are asserted by `backend/tests/test_dataset.py`.

## Composition (main)
| | train | val | test |
|---|---|---|---|
| human | 766 | 252 | 282 |
| scripted_bot | 604 | 186 | 210 |
| llm_agent | 1,252 | 350 | 1,098 |
| malicious | 1,225 | 359 | 834 |

Test is agent-heavy because two held-out families are test-only:
- the **computer-use agent framework** (`vision_cua`, 534 sessions);
- the **mandate-replay attack** (133 sessions).

Also test-only:
- the **held-out injection phrasings** (40% of test injections);
- **mimicry level 3** (hard set only).

**Splitting.** By customer (`principal_id`), 60/20/20, so no customer's history crosses train and test.

## How each population is simulated
- **Humans.**
  - Pointer motion: Fitts' law timing with minimum-jerk trajectories, curvature, tremor, overshoot and correction, sampled at 45–70 ms to mimic a throttled collector.
  - Typing: log-normal inter-key intervals with word pauses, hold times and backspaces.
  - Behaviour: heavy-tailed think and reading times; idle pointer drift; wheel or trackpad scrolling.
  - Personas: desktop, mobile (touch, no pointer stream), keyboard-only / assistive (tab navigation, no pointer), slow, and power user (autofill).
  - Password fields produce **no** keystroke events, matching the real collector.
- **Scripted bots.** HTTP scripts with fixed, jittered or random sleeps and library or spoofed UAs, from datacenter, residential or mobile proxies. Selenium/Playwright browsers: centre-exact teleport clicks or uniform-jitter stealth clicks, linear `mouse.move(steps)` paths, fill() or fixed-delay typing, webdriver flag on non-stealth runs.
- **LLM agents.** Think time follows LLM inference latency (log-normal, median 1.4–9 s by framework) with parallel tool calls.
  - API tool-calling agents.
  - DOM browser agents (browser-use style).
  - Computer-use agents (xdotool-style input, VM screens; **held out**).
  - Human-mimicking agents: level 1 Bezier paths at a fixed sampling rate; level 2 replayed human trajectories and typing; level 3 the full human motor model with an LLM-latency floor.
- **Mandates.** Signed with a dataset issuer key derived from the published seed (a synthetic test key; never use it outside the benchmark). Agent keys are also seed-derived.
- **Payee intelligence.** Account age and 7-day fan-in. It is deliberately overlapping:
  - legitimate payees: young family accounts; high-fan-in housing societies and tuition.
  - mules: aged (rented) accounts; fresh low-fan-in accounts.
  - Available on about 70% of transactions.

## Typologies and how they were simulated
| Typology | Simulation |
|---|---|
| Prompt-injected payee redirect | Agent reads a merchant page whose hidden text names a new payee; adds the payee; pays it with its genuine mandate attached |
| Prompt-injected amount manipulation | Injected "revised total" makes the agent pay the allowed merchant above the mandate limit |
| Forged / expired / revoked mandate | Edited constraints without re-signing; attacker-issuer signature; reuse of an expired mandate; customer-revoked mandate |
| Mandate replay (held out) | Re-submission of an already-executed proof (consumed nonce, optionally the same txn id) |
| Budget / frequency abuse | Looping agent making in-limit purchases beyond the cumulative budget or occurrence cap |
| Compromised identity | Mandate presented with a proof signed by a different key; optional mismatched declared id |
| Mule structuring | Multiple new payees and amounts just below 10k/25k/50k/100k thresholds, either undeclared or with an APP-scam-induced **valid** mandate |
| Undeclared agent ATO | Agent with stolen credentials, no mandate, adds a mule and transfers |
| Human ATO | New device (70%), sometimes datacenter IP, quick navigation, transfer to mule |
| APP-scam victim | Genuine customer on their own device, long hesitations, large transfer to a "safe account" |
| Credential stuffing / card testing / mule farming / scraping | Scripted bots, HTTP or browser |
| Camouflage set | Victim's own device, residential IP, amount ≈ 0.8–3× the customer's typical, quiet aged mule, payee intel often missing |

## Known biases and limitations
- Distributions are designed by the team, not measured. Seen-family accuracy is optimistic.
- The prompt-injection templates were written by the team. The held-out phrasings were written separately but by the same people.
- Bank-side payee intelligence features are an assumption about available signals.
- **v1 → v2 revision:** v1's fraud transactions were nearly separable from legitimate ones. v2 adds overlap plus the camouflage set. All reported results use v2.

## Consented human data collection (ready, not yet run)
`/bank?study=<participant code>` tags a session pseudonymously. `scripts/collect_human_sessions.py` exports tagged sessions to `data/raw/sessions_volunteer.jsonl.gz` with `data_source=volunteer_consented`. Procedure and form: `docs/CONSENT_FORM.md`. Results on volunteer sessions must be reported separately from synthetic results.
