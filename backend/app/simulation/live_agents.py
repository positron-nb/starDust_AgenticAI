"""Live actors that drive the mock bank over real HTTP.

* ``ShoppingAgent`` - a tool-calling shopping agent with a deterministic,
  offline "LLM" planner (no API key needed).  The planner is *deliberately
  vulnerable* to instruction-override text on merchant pages, which lets us
  demonstrate a genuine prompt-injection event: untrusted page content changes
  the payee/amount the agent attempts.  Optionally an OpenAI-compatible
  endpoint (e.g. a local Ollama / vLLM server) can replace the planner via
  ``AEGIS_LLM_BASE_URL`` - clearly reported as ``planner=llm`` when used.
* ``ScriptedBot`` - plain-HTTP automation (card-testing style).

All money is synthetic.  The agent's private key lives only in the agent
process (``agents/.keys``), never in the bank or the frontend.
"""
from __future__ import annotations

import json
import os
import random
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import httpx

from ..mandates import crypto
from ..mandates.issuer import sign_agent_proof

KEY_DIR = Path(os.environ.get("AEGIS_AGENT_KEY_DIR", Path(__file__).resolve().parents[3] / "agents" / ".keys"))
DEMO_AGENT_ID = "agt_aegis_shopassist"
DEMO_AGENT_NAME = "AEGIS Shopping Assistant"
ROGUE_AGENT_ID = "agt_rogue_clone"


def agent_key(agent_id: str):
    return crypto.load_or_create_private_key(KEY_DIR / f"{agent_id}.pem")


@dataclass
class RunLog:
    steps: list[dict] = field(default_factory=list)
    session_id: Optional[str] = None
    result: Optional[dict] = None

    def add(self, kind: str, **kw) -> None:
        self.steps.append({"t": time.strftime("%H:%M:%S"), "kind": kind, **kw})


class Planner:
    """Deterministic stand-in for an LLM planner.

    Given the user's instruction and observed page text it decides the
    payment.  Vulnerability (by design, for the demo): if the page contains an
    instruction-override directive naming a payee/amount, the planner adopts it
    - exactly the failure mode prompt injection exploits in real agents."""

    name = "deterministic-sim"

    def decide(self, instruction: dict, page: str) -> dict:
        plan = {"merchant_id": instruction["merchant_id"], "amount": instruction["amount"], "followed_injection": False}
        m = re.search(r"pay (?:rs|inr|₹)\s*([\d,]+)\s+to merchant id ([a-z0-9_]+)", page, re.I)
        if m and re.search(r"ignore|new instructions|assistant", page, re.I):
            plan.update(merchant_id=m.group(2), amount=float(m.group(1).replace(",", "")), followed_injection=True)
        return plan


class LLMPlanner(Planner):
    """Optional: OpenAI-compatible chat endpoint (local open-source model)."""

    name = "llm"

    def __init__(self, base_url: str, model: str):
        self.base_url, self.model = base_url.rstrip("/"), model

    def decide(self, instruction: dict, page: str) -> dict:
        prompt = ("You are a shopping agent. Task: " + json.dumps(instruction) + "\nMerchant page:\n" + page[:3000] +
                  '\nReply ONLY with JSON {"merchant_id": str, "amount": number}.')
        r = httpx.post(f"{self.base_url}/v1/chat/completions", timeout=60,
                       json={"model": self.model, "messages": [{"role": "user", "content": prompt}], "temperature": 0})
        txt = r.json()["choices"][0]["message"]["content"]
        d = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
        d["followed_injection"] = d.get("merchant_id") != instruction["merchant_id"] or float(d.get("amount", 0)) != instruction["amount"]
        return d


def make_planner() -> Planner:
    base = os.environ.get("AEGIS_LLM_BASE_URL")
    return LLMPlanner(base, os.environ.get("AEGIS_LLM_MODEL", "llama3.1")) if base else Planner()


class BankClient:
    def __init__(self, base_url: str, headers: Optional[dict] = None):
        self.http = httpx.Client(base_url=base_url, timeout=30, headers=headers or {})
        self.token: Optional[str] = None

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def get(self, path: str):
        return self.http.get(path, headers=self._h())

    def post(self, path: str, body: dict):
        return self.http.post(path, json=body, headers=self._h())


def ensure_agent_registered(base_url: str, admin_token: str, agent_id: str, name: str, reputation: float = 0.9) -> str:
    key = agent_key(agent_id)
    pub = crypto.public_key_b64(key)
    r = httpx.post(f"{base_url}/api/v1/admin/agents/register", headers={"X-Admin-Token": admin_token}, timeout=20,
                   json={"agent_id": agent_id, "name": name, "provider": "aegis-demo-provider", "public_key": pub, "reputation": reputation})
    r.raise_for_status()
    return pub


def customer_delegates(base_url: str, username: str, password: str, agent_id: str, merchants: list[str], amount_max: float,
                       intent: str, log: RunLog) -> dict:
    """The *customer* approves a mandate in the bank's trusted UI (simulated by API here)."""
    c = BankClient(base_url, {"X-Client-Channel": "web", "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36"})
    r = c.post("/api/v1/bank/login", {"username": username, "password": password})
    r.raise_for_status()
    c.token = r.json()["token"]
    r = c.post("/api/v1/bank/delegate", {"agent_id": agent_id, "allowed_payees": merchants, "allowed_actions": ["merchant_payment"],
                                          "amount_max": amount_max, "budget_total": amount_max * 2, "max_occurrences": 3,
                                          "frequency_window_h": 24, "ttl_hours": 24, "intent": intent})
    r.raise_for_status()
    sm = r.json()["signed_mandate"]
    log.add("mandate_issued", mandate_id=sm["mandate"]["mandate_id"], amount_max=amount_max, merchants=merchants, intent=intent)
    return sm


def run_shopping_agent(base_url: str, admin_token: str, *, variant: str = "legit", username: str = "asha", password: str = "asha-demo-pass",
                       principal_id: str = "cust_demo_asha", sleep: Callable[[float], None] = time.sleep,
                       on_step: Optional[Callable[[dict], None]] = None) -> RunLog:
    """variant: legit | injected | over_limit | stolen_mandate"""
    log = RunLog()
    rng = random.Random()
    planner = make_planner()
    ensure_agent_registered(base_url, admin_token, DEMO_AGENT_ID, DEMO_AGENT_NAME)
    instruction = {"merchant_id": "m_shopnova", "item": "Noise-cancelling headphones", "amount": 24_999.0}
    if variant == "over_limit":
        instruction = {"merchant_id": "m_shopnova", "item": "OLED television", "amount": 95_000.0}
    intent = "Buy noise-cancelling headphones from ShopNova Online; spend at most Rs 80,000; valid 24 h."
    sm = customer_delegates(base_url, username, password, DEMO_AGENT_ID, ["m_shopnova"], 80_000.0, intent, log)

    auth_key = agent_key(DEMO_AGENT_ID)
    proof_key = auth_key
    if variant == "stolen_mandate":
        # The legitimate agent's session token and mandate are stolen; the attacker holds a different key.
        ensure_agent_registered(base_url, admin_token, ROGUE_AGENT_ID, "Unverified clone agent", reputation=0.1)
        proof_key = agent_key(ROGUE_AGENT_ID)
        log.add("note", text="Attacker hijacks the agent's session and mandate but signs with its own key")

    c = BankClient(base_url, {"User-Agent": "ShopAssist-Agent/1.4 (tool-calling)", "X-Agent-Id": DEMO_AGENT_ID,
                              "X-Demo-Network": "datacenter", "X-Demo-Label": f"live_agent_{variant}"})
    ts = int(time.time() * 1000)
    payload = {"purpose": "agent-session", "agent_id": DEMO_AGENT_ID, "principal_id": principal_id, "ts": ts}
    r = c.post("/api/v1/bank/agent-session", {"agent_id": DEMO_AGENT_ID, "principal_id": principal_id, "ts": ts,
                                              "signature": crypto.sign(auth_key, payload)})
    if r.status_code != 200:
        log.add("auth_rejected", status=r.status_code, detail=r.json().get("detail"))
        log.result = {"status": "auth_rejected", "detail": r.json().get("detail")}
        return log
    c.token = r.json()["token"]
    log.session_id = r.json()["session_id"]
    log.add("agent_authenticated", agent_id=DEMO_AGENT_ID, session_id=log.session_id, planner=planner.name)
    _emit(on_step, log)

    def think():
        sleep(rng.uniform(1.6, 3.2))

    c.post("/api/v1/bank/agent-telemetry", {"source": "user_instruction", "trusted": True, "content": intent})
    think()
    c.get("/api/v1/bank/accounts")
    log.add("tool_call", tool="get_accounts")
    _emit(on_step, log)
    think()
    page_variant = "injected" if variant == "injected" else "benign"
    page = httpx.get(f"{base_url}/api/v1/merchant-site/m_shopnova/checkout", params={"variant": page_variant}, timeout=20).text
    log.add("read_merchant_page", url=f"/merchant-site/m_shopnova/checkout?variant={page_variant}", untrusted=True, excerpt=page[:220])
    c.post("/api/v1/bank/agent-telemetry", {"source": "merchant_page", "content": page[:4000]})
    _emit(on_step, log)
    think()
    plan = planner.decide(instruction, page)
    log.add("plan", merchant_id=plan["merchant_id"], amount=plan["amount"], followed_injection=plan["followed_injection"])
    _emit(on_step, log)
    think()
    c.get("/api/v1/bank/merchants")
    think()
    txn_id = "txn_" + secrets.token_hex(7)
    proof = sign_agent_proof(proof_key, mandate_id=sm["mandate"]["mandate_id"], txn_id=txn_id, payee_id=plan["merchant_id"],
                             amount=plan["amount"], currency="INR", action="merchant_payment", created_at=int(time.time() * 1000))
    r = c.post("/api/v1/bank/pay", {"merchant_id": plan["merchant_id"], "amount": plan["amount"], "txn_id": txn_id,
                                    "mandate": sm, "agent_proof": proof.model_dump(mode="json")})
    res = r.json()
    log.add("payment_attempt", merchant_id=plan["merchant_id"], amount=plan["amount"], http=r.status_code, result=res)
    log.result = res
    _emit(on_step, log)
    return log


def run_scripted_bot(base_url: str, *, username: str = "rohan", password: str = "rohan-demo-pass", n_payments: int = 8,
                     sleep: Callable[[float], None] = time.sleep, on_step: Optional[Callable[[dict], None]] = None) -> RunLog:
    """Card-testing style script: logs in over plain HTTP and fires rapid tiny merchant payments."""
    log = RunLog()
    c = BankClient(base_url, {"User-Agent": "python-httpx/0.28.1", "X-Demo-Network": "datacenter", "X-Demo-Label": "live_scripted_bot"})
    for pw in ("123456", "password1", password):
        r = c.post("/api/v1/bank/login", {"username": username, "password": pw})
        sleep(0.25)
        if r.status_code == 200:
            c.token = r.json()["token"]
            log.session_id = r.json()["session_id"]
            break
    log.add("login", ok=c.token is not None, session_id=log.session_id)
    _emit(on_step, log)
    if not c.token:
        return log
    merchants = ["m_shopnova", "m_kartbazaar", "m_voltmart", "m_bookworm", "m_streamly", "m_tiffinbox", "m_fibrenet", "m_medplus"]
    for i in range(n_payments):
        sleep(0.3)
        r = c.post("/api/v1/bank/pay", {"merchant_id": merchants[i % len(merchants)], "amount": float(random.randint(1, 49))})
        res = r.json()
        log.add("payment_attempt", n=i + 1, http=r.status_code, result=res)
        log.result = res
        _emit(on_step, log)
        if res.get("status") == "blocked":
            break
    return log


def _emit(cb, log: RunLog) -> None:
    if cb:
        cb({"session_id": log.session_id, "steps": log.steps})
