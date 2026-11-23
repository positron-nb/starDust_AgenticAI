# Human sessions

Human sessions come from a person using the mock bank UI at `http://127.0.0.1:8000/bank`.
The UI collector (`frontend/src/bank/collector.ts`) records interaction timing and pointer geometry only:
no key values, no field contents, and nothing at all on password / OTP fields. Collection starts only after
the on-screen notice is accepted.

**Volunteer study (real human data, written consent):**

1. The volunteer reads and signs `docs/CONSENT_FORM.md`; the team assigns a participant code (e.g. `P07`).
2. The volunteer opens `http://127.0.0.1:8000/bank?study=P07` and follows the task card in the consent form.
3. Export with `python scripts/collect_human_sessions.py` (writes `data/raw/sessions_volunteer.jsonl.gz`).

**Status: 0 real volunteer sessions have been collected so far.** Every human session in `data/raw` is simulated.
