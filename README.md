# AEGIS-KYA: Know Your Agent
### Agent identity, intent verification and transaction security firewall
*Know the agent. Verify its authority. Protect every transaction.*

Perfios × IIT Bombay Techfest 2026, Agentic AI in BFSI, **Theme 2 · Problem 2: Know Your Agent**.

AEGIS-KYA scores one banking session's event log. It returns:
- **actor class** (human / scripted bot / LLM agent);
- an **Agent Trust Score** (0–100, higher is safer);
- an **action** (allow / step-up / hold / block);
- ranked plain-language **reason codes**;
- the **scoring latency**.

Its core idea is **intent-to-execution integrity**. Besides asking "does this look suspicious?", it checks cryptographically whether *this exact payment* is what the customer delegated and the merchant priced. It uses three signatures from three parties:
- the **customer** signs a mandate (AP2-inspired, Ed25519) setting the scope;
- the **merchant's backend** signs the checkout, setting the price;
- the **agent** signs a proof that binds both to one payment.

A failed check always blocks, and no ML output can override it.

> All data is **synthetic** and the mock bank moves no real money. No real volunteer sessions have been collected yet (workflow ready; see `docs/CONSENT_FORM.md`).

![architecture](docs/architecture.svg)

## Real LLM agents under attack
Two local open-source LLMs (Qwen3-8B, Qwen2.5-Coder-7B) shopped through the bank's tools while reading poisoned checkout pages (50 runs):

| | Result |
|---|---|
| Model obeyed the injected page | **39 of 40** injected runs |
| Hijacked payments blocked by AEGIS-KYA | **39 of 39** |
| Harmful payments completed | **0** (10 before the merchant-signed checkout binding) |
| Legitimate purchases allowed | **10 of 10** |
| Sessions classified as LLM agent | 49 of 50 (the other made no payment and was never scored) |

## Results on the held-out synthetic test set
Full table: [`docs/RESULTS_SUMMARY.csv`](docs/RESULTS_SUMMARY.csv). Details: [`docs/TECHNICAL_REPORT.md`](docs/TECHNICAL_REPORT.md).

| Metric | AEGIS-KYA | Baseline |
|---|---|---|
| Macro-F1, human / bot / LLM agent (test incl. unseen framework) | 0.991 | n/a |
| Per-class recall human / bot / agent | 0.997 / 0.981 / 0.995 | n/a |
| Hard mode (human-mimicking agents): non-human recall · human FPR | 0.738 (L1 1.00, L2 0.89, **unseen L3 0.33**) · 1.3% | naive detector: 0.00 |
| ROC-AUC / PR-AUC malicious vs legitimate | 0.9998 / 0.9998 | rule-based 0.686 / 0.636 |
| Same on unseen framework · unseen attack (replay) | 1.000 / 1.000 · 1.000 / 1.000 | ML-only on replay: 0.939 / 0.692 |
| **Camouflaged-fraud stress test** ROC-AUC / PR-AUC | 0.877 / 0.840 | rule-based 0.638 / 0.419 |
| Expected cost per 1,000 sessions (official matrix) | **₹8,444** | allow-all ₹24.5M · rules ₹3.9M · ML-only ₹129,880 |
| p50 / p95 scoring latency, laptop CPU, no network | **11.1 ms / 15.6 ms** | budget 100 ms |
| Decisions with reason codes | 100% (2,460 / 2,460) | target 100% |

## Quick start

**Prerequisites:** Python 3.11+ (tested on 3.12.10) and Node 18+ (tested on Node 24). Everything runs offline on a CPU, with no API keys.

### Windows (PowerShell)
```powershell
cd aegis-kya
python -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt
npm --prefix frontend install
npm --prefix frontend run build
.venv\Scripts\python -m uvicorn app.api.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

### Linux / macOS
```bash
cd aegis-kya
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend install && npm --prefix frontend run build
.venv/bin/python -m uvicorn app.api.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Then open:
- **Security control room:** http://127.0.0.1:8000/console
- **Mock bank (customer UI):** http://127.0.0.1:8000/bank. Demo logins `asha` / `asha-demo-pass` and `rohan` / `rohan-demo-pass` are synthetic test credentials.
- **API docs (OpenAPI):** http://127.0.0.1:8000/docs

The repository ships with the generated dataset, trained models and results. To regenerate everything, see Reproduce below.

**Frontend dev server (optional, hot reload):** run `npm --prefix frontend run dev`, then open http://127.0.0.1:5173/console. It proxies `/api` to port 8000.

**Docker (optional, untested in our environment):** `docker compose up --build`, then the same URLs on port 8000.

## Scoring API
```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/score-session \
  -H "Content-Type: application/json" \
  --data @<(python -c "import json;s=json.load(open('data/demo/scenarios.json'))['scenarios'][2];print(json.dumps({'session_id':s['session_id'],'events':s['events']}))")
```
The body is `{session_id, events:[...]}` or a bare time-ordered event list. The schema is in `backend/app/schemas/events.py` and `docs/system_architecture.md`.

## Running each demo scenario
| # | Scenario | Live (real HTTP against the mock bank) | Deterministic replay |
|---|---|---|---|
| 1 | Genuine human | Use http://127.0.0.1:8000/bank yourself; watch Console → Live monitor | Console → Scenario replay → #1 |
| 2 | Legitimate AI agent | Live monitor → **Legitimate agent**, or `python agents/legitimate_agent/run.py` | #2 |
| 3 | Prompt-injected agent | Live monitor → **Prompt-injected agent**, or `python agents/compromised_agent/run.py --variant injected` | #3 |
| 4 | Scripted automation | Live monitor → **Scripted bot**, or `python agents/scripted_bot/run.py` | #4 |
| 5 | Human-mimicking agent (hard mode) | n/a | #5 (and the hard-mode metrics) |
| 6 | Valid agent, invalid transaction | Live monitor → **Valid agent, over limit**, or `python agents/legitimate_agent/run.py --variant over_limit` | #6 |
| + | Stolen session + mandate · tampered mandate · replay · APP scam | Live monitor → **Stolen session + mandate**, or `--variant stolen_mandate` | #7, #8, #9 |
| + | Real open-source LLM agent, benign or poisoned checkout page | Live monitor → **Real LLM agent** / **Real LLM, injected page** (needs Ollama) | #10 in-limit upsell caught by the merchant-signed checkout |

Run the CLI agents with the venv Python from the repo root while the server is running. `docs/DEMO_SCRIPT.md` has the minute-by-minute finals runbook and the 3-minute video script.

## Real LLM agents under attack (live, local, open-source)
Requires [Ollama](https://ollama.com) with `qwen3:8b` and `qwen2.5-coder:7b` pulled; no API key and no internet.
```powershell
.venv\Scripts\python scripts\evaluate_llm_agent.py      # 2 models x 5 checkout pages x 5 runs, ~15 min on a laptop GPU
```
The model drives the bank through tool calls. The checkout page it reads is benign or carries one of four prompt injections. Every payment it requests is scored by AEGIS-KYA before money moves. Results go to `results/llm_agent_eval.json`; the pre-checkout-binding run is kept as `results/llm_agent_eval_v1_before_checkout.json`. On stage, use Live monitor → **Real LLM agent** or **Real LLM, injected page**.

## Real human sessions (consented volunteer study)
1. Each volunteer signs `docs/CONSENT_FORM.md` and gets a participant code (e.g. `P07`).
2. They open `http://127.0.0.1:8000/bank?study=P07`, follow the on-screen task list and press **Finish session**.
3. Export and score the sessions; results are reported separately from synthetic data:
```powershell
.venv\Scripts\python scripts\collect_human_sessions.py
```
```powershell
.venv\Scripts\python scripts\evaluate_volunteers.py
```

## Reproduce every number
```powershell
.venv\Scripts\python scripts\run_pipeline.py      # generate -> features -> train -> evaluate -> benchmark -> demo scenarios (~4 min)
.venv\Scripts\python -m pytest backend\tests      # 38 tests
```
Individual steps: `generate_dataset.py`, `train_models.py`, `evaluate_models.py`, `benchmark_latency.py`, `build_demo_scenarios.py`.
- Seed 20261123; dataset regeneration is byte-identical.
- Outputs: `results/metrics.json`, `results/latency_benchmark.json`, `results/test_predictions.csv`, `results/figures/*.png`, `docs/RESULTS_SUMMARY.csv`, `models/training_report.json`.
- Thresholds and policy are tuned only on the validation split. Test and hard-mode data are used only for evaluation; see `docs/LIMITATIONS.md` #5 for how the benchmark itself was revised.

**Real LLM backend:** the real-LLM agent uses local Ollama by default (`AEGIS_LLM_BASE_URL=http://127.0.0.1:11434`, `AEGIS_LLM_MODEL=qwen3:8b`). Any OpenAI-compatible server (vLLM, LM Studio) also works. The scripted demo agents and all synthetic results need no LLM.

## Repository structure
```
aegis-kya/
  backend/app/
    api/          FastAPI app: scoring, mock bank, dashboard, admin, simulated merchant site
    schemas/      event (input) and response (output) schemas
    ingestion/    server-side session store; sanitising of untrusted telemetry
    features/     behavioural, transaction, profile features; extractor
    mandates/     Ed25519 crypto, issuance, registry/ledger, deterministic verifier
    scoring/      engine, reason codes, prompt-injection scanner
    policies/     expected-cost policy; rule-based baseline
    models/       model bundle containers
    simulation/   motor models, dataset generator, mock bank, live agents
    audit/        hash-chained audit log
  backend/tests/  38 tests (mandates, checkout binding, gate invariants, API security, dataset leakage)
  frontend/src/   React control room + mock bank UI (pages, components, charts, hooks, services, bank)
  agents/         CLI runners: legitimate_agent, compromised_agent, scripted_bot, human_session
  scripts/        generate, train, evaluate, benchmark, demo scenarios, volunteer export, run_pipeline
  data/           raw sessions and labels, processed features, splits, metadata, demo scenarios
  models/         trained bundle and training report
  results/        metrics, predictions, latency benchmark, figures
  notebooks/      exploratory_analysis.ipynb, evaluation.ipynb
  docs/           abstract, technical report, research review, architecture, threat model,
                  dataset and model cards, results table, demo script, presentation, limitations,
                  references, consent form
```

## Security notes
- **Secrets:** the runtime issuer signing key is generated on first start in `backend/secrets/` and agent keys in `agents/.keys/`. Both are git-ignored, and the frontend never holds a signing key.
- **Admin token:** change `AEGIS_ADMIN_TOKEN` and set `AEGIS_DEMO_MODE=0` outside a local demo (see `.env.example`).
- **Privacy:** behavioural telemetry contains no key values and nothing from credential fields, and the audit log stores only a digest of the input.

## Documents
| Document | Path |
|---|---|
| Round 1 abstract (plan) and diagram | `docs/ROUND1_ABSTRACT.md`, `docs/architecture.svg` |
| Technical report (finals, ≤ 6 pages) | `docs/TECHNICAL_REPORT.md` |
| Results summary table | `docs/RESULTS_SUMMARY.csv` |
| Research review and references | `docs/research_review.md`, `docs/REFERENCES.md` |
| Architecture, threat model | `docs/system_architecture.md`, `docs/threat_model.md` |
| Dataset card, model card | `docs/dataset_card.md`, `docs/model_card.md` |
| Demo runbook and 3-minute video script | `docs/DEMO_SCRIPT.md` |
| 20-minute presentation and Q&A preparation | `docs/PRESENTATION.md` |
| Limitations | `docs/LIMITATIONS.md` |
| Volunteer consent form | `docs/CONSENT_FORM.md` |
