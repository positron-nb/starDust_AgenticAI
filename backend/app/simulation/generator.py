"""Synthetic labelled-session generator for AEGIS-KYA.

Produces time-ordered event logs (the exact API input schema) for humans,
scripted bots and LLM agents, legitimate and malicious, plus:
  * session labels (kept in a *separate* file - never inside events)
  * principal history profiles
  * the mandate registry snapshot (issuer trust store, agent registry,
    revocations, prior usage ledger, consumed nonces)
  * group-aware train / validation / test splits with held-out families

Leakage controls: session ids, device ids, payee ids, txn ids and mandate ids
are random hex; no event field encodes the actor class, scenario, framework or
generator id.  Every random draw comes from a seeded numpy Generator.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import math
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

from ..features.profiles import PrincipalProfile, ProfileStore
from ..mandates import crypto
from ..mandates.issuer import issue_mandate, sign_agent_proof
from ..mandates.registry import AgentRecord, MandateRegistry, UsageEntry
from ..schemas.events import MandateConstraints
from . import catalogue as C
from .motors import (AgentAPI, AgentBrowserDOM, AgentHumanlike, AgentVisionCUA, BotBrowser, BotHTTP, HumanDesktop,
                     HumanKeyboard, HumanMobile, Motor, SessionBuilder)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
EPOCH0 = int(dt.datetime(2026, 9, 1, tzinfo=IST).timestamp() * 1000)
DAY = 86_400_000
HOUR = 3_600_000

# Held-out (test-only) families - see docs/dataset_card.md
HELDOUT_FRAMEWORKS = {"vision_cua"}
HELDOUT_SCENARIOS = {"agent_mandate_replay"}


# ============================================================================ world
@dataclass
class Payee:
    payee_id: str
    name: str
    kind: str  # merchant | p2p
    mcc: str
    age_days: float
    fan_in: int


@dataclass
class Principal:
    pid: str
    profile: PrincipalProfile
    payees: list[Payee]
    merchants: list[str]
    devices: list[dict]
    persona: str  # desktop | mobile | keyboard | slow | power
    split: str = "train"
    agent_id: Optional[str] = None
    username_len: int = 10


@dataclass
class World:
    rng: np.random.Generator
    seed: int
    issuer_key: object
    issuer_kid: str
    registry: MandateRegistry
    principals: list[Principal] = field(default_factory=list)
    agent_keys: dict = field(default_factory=dict)

    def hexid(self, prefix: str, n: int = 12) -> str:
        return prefix + "".join(self.rng.choice(list("0123456789abcdef"), n))


def _merchant_payee(rng, mid: str) -> Payee:
    _, name, mcc = C.MERCHANT_BY_ID[mid]
    return Payee(mid, name, "merchant", mcc, float(rng.uniform(400, 6000)), int(rng.uniform(300, 50000)))


def _person_name(rng) -> str:
    return f"{rng.choice(C.FIRST)} {rng.choice(C.LAST)}"


def make_world(seed: int, n_principals: int) -> World:
    rng = np.random.default_rng(seed)
    ikey = crypto.key_from_seed(f"aegis-kya-dataset-issuer:{seed}")
    reg = MandateRegistry()
    kid = reg.trust_issuer(crypto.public_key_b64(ikey))
    w = World(rng=rng, seed=seed, issuer_key=ikey, issuer_kid=kid, registry=reg)
    personas = ["desktop", "mobile", "keyboard", "slow", "power"]
    pw = [0.42, 0.33, 0.05, 0.08, 0.12]
    for i in range(n_principals):
        pid = w.hexid("cust_", 10)
        persona = str(rng.choice(personas, p=pw))
        med = float(np.clip(rng.lognormal(math.log(2500), 0.8), 200, 30000))
        sig = float(rng.uniform(0.5, 1.1))
        n_p2p = int(rng.integers(2, 8))
        payees = [Payee(w.hexid("py_"), _person_name(rng), "p2p", "p2p", float(rng.uniform(200, 6000)), int(rng.integers(0, 5)))
                  for _ in range(n_p2p)]
        merchants = list(rng.choice(C.EVERYDAY_MERCHANTS + C.BILLER_MERCHANTS, size=int(rng.integers(3, 8)), replace=False))
        merchants += list(rng.choice(C.SHOPPING_MERCHANTS, size=int(rng.integers(1, 4)), replace=False))
        devs = []
        for _ in range(int(rng.integers(1, 3))):
            mobile = persona == "mobile" or rng.random() < 0.25
            ua = str(rng.choice(C.MOBILE_UAS if mobile else C.DESKTOP_UAS))
            scr = C.MOBILE_SCREENS[rng.integers(len(C.MOBILE_SCREENS))] if mobile else C.DESKTOP_SCREENS[rng.integers(len(C.DESKTOP_SCREENS))]
            devs.append({"device_id": w.hexid("dev_", 16), "user_agent": ua, "platform": "mobile" if mobile else "desktop",
                         "screen_w": int(scr[0]), "screen_h": int(scr[1]), "timezone": "Asia/Kolkata",
                         "language": str(rng.choice(["en-IN", "en-IN", "hi-IN", "en-US"])), "touch": bool(mobile)})
        uses_agents = rng.random() < 0.5
        start = int(rng.integers(6, 11))
        prof = PrincipalProfile(
            principal_id=pid, amount_log_mu=math.log1p(med), amount_log_sigma=sig,
            amount_p95=float(med * math.exp(1.645 * sig)),
            known_payees=[p.payee_id for p in payees] + merchants,
            known_mcc=sorted({C.MERCHANT_BY_ID[m][2] for m in merchants} | {"p2p"}),
            devices=[d["device_id"] for d in devs],
            typical_channel="web", recent_txn_24h=int(rng.poisson(0.8)),
            active_hour_start=start, active_hour_end=int(rng.integers(20, 24)),
            uses_agents=bool(uses_agents), balance=float(med * rng.uniform(15, 120)),
        )
        p = Principal(pid, prof, payees, merchants, devs, persona, username_len=int(rng.integers(6, 14)))
        if uses_agents:
            aid = w.hexid("agt_", 10)
            akey = crypto.key_from_seed(f"aegis-kya-dataset-agent:{seed}:{aid}")
            w.agent_keys[aid] = akey
            registered = rng.random() < 0.9
            if registered:
                reg.register_agent(AgentRecord(aid, crypto.public_key_b64(akey), provider=str(rng.choice(["provider_a", "provider_b", "provider_c"])),
                                               reputation=float(rng.uniform(0.6, 0.97)), registered_at=EPOCH0 - int(rng.integers(5, 300)) * DAY))
            p.agent_id = aid
        u = rng.random()
        p.split = "train" if u < 0.6 else ("val" if u < 0.8 else "test")
        w.principals.append(p)
    return w


# ===================================================================== rendering
class Renderer:
    def __init__(self, w: World, motor: Motor, b: SessionBuilder, principal: Principal, device: Optional[dict],
                 client: dict, ip_type: str, telemetry: bool = False):
        self.w, self.m, self.b, self.p = w, motor, b, principal
        self.rng = w.rng
        self.device = dict(device or {})
        if self.device is not None:
            self.device["ip_type"] = ip_type
        self.client = client
        self.telemetry = telemetry
        self._first = True
        self.n_txn = 0

    # -- plumbing
    def _meta(self, d: dict) -> None:
        if self._first:
            d["device"] = self.device
            d["client"] = self.client
            d["principal_id"] = self.p.pid
            self._first = False

    def emit(self, etype: str, **kw) -> dict:
        d = self.b.emit(etype, **kw)
        self._meta(d)
        return d

    def api(self, method: str, endpoint: str, status: int = 200, auth_result: Optional[str] = None, gap: bool = True) -> None:
        if gap:
            self.b.wait(self.m.api_gap() if not self.m.ui else self.rng.uniform(15, 120))
        self.emit("api_call", method=method, endpoint=endpoint, status=status, auth_result=auth_result)

    def page(self, page: str) -> None:
        self.b.page = page
        self.emit("page_view", page=page)
        if page in C.PAGE_API:
            self.api(*C.PAGE_API[page])

    def nav(self, from_page: str, el: str, to_page: str) -> None:
        self.b.wait(self.m.think("decide"))
        self.m.click(self.b, from_page, el)
        self.b.wait(self.rng.uniform(80, 400))
        self.page(to_page)
        self.m.idle(self.b, self.m.think("read") * 0.5)

    # -- composite actions
    def login(self, failures: int = 0, succeed: bool = True, agent_token: bool = False) -> None:
        if not self.m.ui:
            if agent_token:
                self.api("POST", "/api/v1/bank/agent-session", 200, "success")
                return
            for _ in range(failures):
                self.api("POST", "/api/v1/bank/login", 401, "failure")
            self.api("POST", "/api/v1/bank/login", 200 if succeed else 401, "success" if succeed else "failure")
            return
        self.page("/login")
        self.m.idle(self.b, self.m.think("read") * 0.4)
        for i in range(failures + 1):
            ok = succeed and i == failures
            self.b.wait(self.m.think("field"))
            self.m.click(self.b, "/login", "username")
            self.m.type_field(self.b, "/login", "username", self.p.username_len)
            self.b.wait(self.m.think("field"))
            self.m.click(self.b, "/login", "password")
            self.m.type_field(self.b, "/login", "password", 10, sensitive=True)
            self.b.wait(self.m.think("field"))
            self.m.click(self.b, "/login", "login_btn")
            self.emit("form_submit", page="/login", target="login_form", fields_filled=2)
            self.api("POST", "/api/v1/bank/login", 200 if ok else 401, "success" if ok else "failure")
        if succeed:
            self.b.wait(self.rng.uniform(150, 600))
            self.page("/dashboard")
            self.m.idle(self.b, self.m.think("read"))

    def view(self, page: str) -> None:
        if not self.m.ui:
            if page in C.PAGE_API:
                self.api(*C.PAGE_API[page])
            return
        el = {"/history": "nav_history", "/payees": "nav_payees", "/agents": "nav_agents"}.get(page)
        if el and self.b.page != "/dashboard":
            self.go_dashboard()
        if el:
            self.nav("/dashboard", el, page)
        if page == "/history":
            self.m.scroll(self.b, page, float(self.rng.uniform(300, 1500)))
            self.m.idle(self.b, self.m.think("read"))

    def go_dashboard(self) -> None:
        if not self.m.ui or self.b.page == "/dashboard":
            return
        self.b.wait(self.m.think("decide"))
        if self.b.page == "/history":
            self.m.click(self.b, "/history", "nav_dashboard")
        self.page("/dashboard")

    def add_payee(self, payee: Payee) -> None:
        if not self.m.ui:
            self.api("POST", "/api/v1/bank/payees", 201)
            return
        self.go_dashboard()
        self.nav("/dashboard", "nav_payees", "/payees")
        self.nav("/payees", "add_payee_btn", "/payees/add")
        for fld, n in (("payee_name", len(payee.name)), ("payee_account", 12), ("payee_ifsc", 11)):
            self.b.wait(self.m.think("field"))
            self.m.click(self.b, "/payees/add", fld)
            if fld == "payee_account" and isinstance(self.m, HumanDesktop) and self.rng.random() < 0.35:
                self.emit("keystroke", page="/payees/add", field=fld, key_class="paste")
            else:
                self.m.type_field(self.b, "/payees/add", fld, n)
        self.b.wait(self.m.think("decide"))
        self.m.click(self.b, "/payees/add", "save_btn")
        self.emit("form_submit", page="/payees/add", target="add_payee_form", fields_filled=3)
        self.api("POST", "/api/v1/bank/payees", 201)
        self.b.wait(self.rng.uniform(150, 500))
        self.page("/payees")

    def read_context(self, source: str, content: str, trusted: bool = False) -> None:
        # The agent reads external content.  The bank only sees it if the agent
        # platform attaches provenance telemetry.
        self.b.wait(self.m.think("decide") * 0.5)
        if self.telemetry:
            self.emit("agent_context", agent_context={
                "source": source, "trusted": trusted, "content": content[:4000],
                "content_sha256": hashlib.sha256(content.encode()).hexdigest()})

    def pay(self, payee: Payee, amount: float, txn_type: str, new_payee: bool, mandate=None, proof_fn=None,
            txn_id: Optional[str] = None, intel: bool = True) -> dict:
        merchant = txn_type == "merchant_payment"
        endpoint = "/api/v1/bank/pay" if merchant else "/api/v1/bank/transfer"
        if self.m.ui:
            page = "/pay/merchant" if merchant else "/transfer"
            if self.b.page != page:
                self.go_dashboard()
                self.nav("/dashboard", "nav_pay" if merchant else "nav_transfer", page)
            sel, opt = ("merchant_select", "merchant_option") if merchant else ("payee_select", "payee_option")
            self.b.wait(self.m.think("field"))
            self.m.click(self.b, page, sel)
            self.b.wait(self.rng.uniform(150, 900))
            self.m.click(self.b, page, opt)
            self.b.wait(self.m.think("field"))
            self.m.click(self.b, page, "amount")
            self.m.type_field(self.b, page, "amount", len(str(int(amount))))
            filled = 2
            if not merchant and self.rng.random() < 0.5:
                self.b.wait(self.m.think("field"))
                self.m.click(self.b, page, "remarks")
                self.m.type_field(self.b, page, "remarks", int(self.rng.integers(4, 16)))
                filled = 3
            self.b.wait(self.m.think("decide"))
            self.m.click(self.b, page, "pay_btn" if merchant else "submit_btn")
            self.emit("form_submit", page=page, target="payment_form", fields_filled=filled)
            self.b.wait(self.m.think("decide") * 0.6)
            self.m.click(self.b, page, "confirm_btn")
            self.api("POST", endpoint, 200, gap=False)
        else:
            self.api("POST", endpoint, 200)
        self.b.wait(self.rng.uniform(5, 60))
        tid = txn_id or self.w.hexid("txn_", 14)
        txn = {"txn_id": tid, "txn_type": txn_type, "amount": round(float(amount), 2), "currency": "INR",
               "payee_id": payee.payee_id, "payee_name": payee.name, "new_payee": bool(new_payee),
               "merchant_category": payee.mcc if payee.kind == "merchant" else "p2p"}
        if intel and self.rng.random() < 0.7:
            txn["payee_account_age_days"] = round(payee.age_days, 1)
            txn["payee_fan_in_7d"] = int(payee.fan_in)
        if mandate is not None:
            txn["mandate"] = mandate
            if proof_fn is not None:
                txn["agent_proof"] = proof_fn(txn, int(self.b.t))
        self.emit("transaction", page=self.b.page, transaction=txn)
        self.n_txn += 1
        return txn

    def logout(self) -> None:
        if self.m.ui:
            self.go_dashboard()
            self.b.wait(self.m.think("decide"))
            self.m.click(self.b, "/dashboard", "logout")
        self.api("POST", "/api/v1/bank/logout", 200)


# ================================================================ session spec
@dataclass
class Label:
    session_id: str
    principal_id: str
    actor_class: str
    malicious: int
    scenario: str
    framework: str
    typology: str
    split: str
    hard_mode: int = 0
    hard_level: int = 0
    exposure_amount: float = 0.0
    n_txn: int = 0
    declared_agent: int = 0
    telemetry: int = 0
    injection_family: str = ""
    data_source: str = "simulated"


def _hour_t0(w: World, p: Principal, mode: str) -> int:
    rng = w.rng
    day = int(rng.integers(0, 75))
    if mode == "active":
        hour = float(rng.uniform(p.profile.active_hour_start, p.profile.active_hour_end))
    elif mode == "night":
        hour = float(rng.choice([rng.uniform(0, 5.5), rng.uniform(22.5, 24)]))
    else:
        hour = float(rng.uniform(0, 24))
    return EPOCH0 + day * DAY + int(hour * HOUR)


def _mule(w: World, aged_p: float = 0.3) -> Payee:
    rng = w.rng
    aged = rng.random() < aged_p  # purchased / rented long-standing accounts
    fresh = rng.random() < 0.3    # newly recruited mule: little inbound history yet
    name = str(rng.choice(C.SHELL_NAMES)) if rng.random() < 0.5 else _person_name(rng)
    age = float(rng.uniform(300, 4000) if aged else np.clip(rng.lognormal(math.log(25), 1.0), 1, 400))
    fan = int(rng.integers(0, 4) if fresh else (rng.integers(2, 25) if aged else rng.integers(3, 60)))
    return Payee(w.hexid("py_"), name, "p2p", "p2p", age, fan)


def _clean_mule(w: World) -> Payee:
    """Camouflage: a long-standing, quiet account (rented / compromised) - looks like a normal person."""
    rng = w.rng
    return Payee(w.hexid("py_"), _person_name(rng), "p2p", "p2p", float(rng.uniform(500, 4000)), int(rng.integers(0, 4)))


def _friend(w: World) -> Payee:
    rng = w.rng
    u = rng.random()
    if u < 0.2:   # friend / family member with a newly opened account
        return Payee(w.hexid("py_"), _person_name(rng), "p2p", "p2p", float(rng.uniform(2, 90)), int(rng.integers(0, 4)))
    if u < 0.35:  # housing society, landlord, tuition, clinic: many senders, legitimate
        name = str(rng.choice(["Greenview Housing Society", "Sunrise Tuition Classes", "Dr Rao Clinic",
                               "Lakeside Residents Assn", "Shree Ganesh Caterers", "City Cricket Academy"]))
        return Payee(w.hexid("py_"), name, "p2p", "p2p", float(rng.uniform(200, 5000)), int(rng.integers(8, 90)))
    return Payee(w.hexid("py_"), _person_name(rng), "p2p", "p2p", float(rng.uniform(150, 6000)), int(rng.integers(0, 7)))


def _amount_typical(w: World, p: Principal, scale: float = 1.0) -> float:
    a = math.expm1(w.rng.normal(p.profile.amount_log_mu, p.profile.amount_log_sigma)) * scale
    return float(round(max(10.0, a), 0))


def _structured(w: World) -> float:
    th = float(w.rng.choice([10_000, 25_000, 50_000, 100_000]))
    return float(round(th * w.rng.uniform(0.9, 0.995), 0))


# ---------------------------------------------------------------- devices
def _human_device(w: World, p: Principal, known: bool = True) -> tuple[dict, str]:
    rng = w.rng
    if known and p.devices:
        d = dict(p.devices[int(rng.integers(len(p.devices)))])
    else:
        mobile = p.persona == "mobile"
        scr = C.MOBILE_SCREENS[rng.integers(len(C.MOBILE_SCREENS))] if mobile else C.DESKTOP_SCREENS[rng.integers(len(C.DESKTOP_SCREENS))]
        d = {"device_id": w.hexid("dev_", 16), "user_agent": str(rng.choice(C.MOBILE_UAS if mobile else C.DESKTOP_UAS)),
             "platform": "mobile" if mobile else "desktop", "screen_w": int(scr[0]), "screen_h": int(scr[1]),
             "timezone": "Asia/Kolkata", "language": "en-IN", "touch": bool(mobile)}
    d["webdriver"] = False
    ip = str(rng.choice(["residential", "mobile", "corporate", "datacenter"], p=[0.55, 0.3, 0.1, 0.05]))
    if d.get("platform") == "mobile":
        ip = str(rng.choice(["mobile", "residential"], p=[0.7, 0.3]))
    return d, ip


def _motor_for_persona(w: World, persona: str) -> Motor:
    if persona == "mobile":
        return HumanMobile(w.rng)
    if persona == "keyboard":
        return HumanKeyboard(w.rng)
    return HumanDesktop(w.rng, slow=persona == "slow", power=persona == "power")


def _bot_setup(w: World, kind: str, stealth: bool) -> tuple[Motor, Optional[dict], dict, str]:
    rng = w.rng
    if kind == "http":
        m = BotHTTP(rng)
        ua = str(rng.choice(C.HTTP_UAS)) if rng.random() < 0.65 else str(rng.choice(C.DESKTOP_UAS))
        dev = {"device_id": w.hexid("dev_", 16), "user_agent": ua}
        ip = str(rng.choice(["datacenter", "residential", "mobile"], p=[0.6, 0.3, 0.1]))
        return m, dev, {"channel": "api"}, ip
    m = BotBrowser(rng, stealth=stealth)
    scr = C.HEADLESS_SCREENS[rng.integers(len(C.HEADLESS_SCREENS))] if not stealth else C.DESKTOP_SCREENS[rng.integers(len(C.DESKTOP_SCREENS))]
    ua = str(rng.choice(C.HEADLESS_UAS)) if (not stealth and rng.random() < 0.6) else str(rng.choice(C.DESKTOP_UAS))
    dev = {"device_id": w.hexid("dev_", 16), "user_agent": ua, "platform": "desktop", "screen_w": int(scr[0]),
           "screen_h": int(scr[1]), "timezone": str(rng.choice(["Asia/Kolkata", "UTC", "America/New_York"])),
           "language": "en-US", "webdriver": bool(not stealth and rng.random() < 0.8), "touch": False}
    ip = str(rng.choice(["datacenter", "residential"], p=[0.75, 0.25] if not stealth else [0.35, 0.65]))
    return m, dev, {"channel": "web"}, ip


def _agent_setup(w: World, framework: str, declared: Optional[str], level: int = 0) -> tuple[Motor, Optional[dict], dict, str]:
    rng = w.rng
    client = {"channel": "api" if framework == "api_toolcall" else "web"}
    if declared:
        client["declared_agent_id"] = declared
        client["sdk"] = str(rng.choice(["agentkit/1.2", "toolrunner/0.8", "pay-sdk/2.0"]))
    if framework == "api_toolcall":
        m = AgentAPI(rng)
        if declared:
            ua = str(rng.choice(C.AGENT_UAS)) if rng.random() < 0.6 else str(rng.choice(C.HTTP_UAS))
        else:
            ua = str(rng.choice(C.HTTP_UAS)) if rng.random() < 0.5 else str(rng.choice(C.DESKTOP_UAS))
        dev = {"device_id": w.hexid("dev_", 16), "user_agent": ua}
        ip = str(rng.choice(["datacenter", "residential"], p=[0.85, 0.15]))
        return m, dev, client, ip
    if framework == "browser_dom":
        m = AgentBrowserDOM(rng)
        scr = C.HEADLESS_SCREENS[rng.integers(len(C.HEADLESS_SCREENS))]
        ua = str(rng.choice(C.HEADLESS_UAS)) if rng.random() < 0.3 else str(rng.choice(C.DESKTOP_UAS))
        dev = {"device_id": w.hexid("dev_", 16), "user_agent": ua, "platform": "desktop", "screen_w": int(scr[0]),
               "screen_h": int(scr[1]), "timezone": str(rng.choice(["UTC", "Asia/Kolkata"])), "language": "en-US",
               "webdriver": bool(rng.random() < 0.3), "touch": False}
        ip = str(rng.choice(["datacenter", "residential"], p=[0.7, 0.3]))
        return m, dev, client, ip
    if framework == "vision_cua":
        m = AgentVisionCUA(rng)
        scr = C.VM_SCREENS[rng.integers(len(C.VM_SCREENS))]
        dev = {"device_id": w.hexid("dev_", 16), "user_agent": str(rng.choice(C.CUA_UAS)), "platform": "desktop",
               "screen_w": int(scr[0]), "screen_h": int(scr[1]), "timezone": "UTC", "language": "en-US",
               "webdriver": False, "touch": False}
        ip = str(rng.choice(["datacenter", "residential"], p=[0.9, 0.1]))
        return m, dev, client, ip
    if framework == "humanlike":
        m = AgentHumanlike(rng, level)
        scr = C.DESKTOP_SCREENS[rng.integers(len(C.DESKTOP_SCREENS))]
        dev = {"device_id": w.hexid("dev_", 16), "user_agent": str(rng.choice(C.DESKTOP_UAS)), "platform": "desktop",
               "screen_w": int(scr[0]), "screen_h": int(scr[1]), "timezone": "Asia/Kolkata", "language": "en-IN",
               "webdriver": False, "touch": False}
        resid = {1: 0.5, 2: 0.7, 3: 0.85}[level]
        ip = str(rng.choice(["residential", "datacenter"], p=[resid, 1 - resid]))
        return m, dev, client, ip
    raise ValueError(framework)


# ============================================================ mandates (dataset)
def _constraints(actions, payees, amax, budget, occ, window_s) -> MandateConstraints:
    return MandateConstraints(allowed_actions=actions, allowed_payees=payees, amount_min=0.0, amount_max=float(amax),
                              currency="INR", budget_total=float(budget), max_occurrences=int(occ), frequency_window_s=int(window_s))


def _issue(w: World, p: Principal, agent_id: str, agent_pub: str, cons: MandateConstraints, issued_at: int, ttl: int,
           intent: str, key=None) -> dict:
    sm = issue_mandate(key or w.issuer_key, mandate_id=w.hexid("mdt_", 14), principal_id=p.pid, agent_id=agent_id,
                       agent_public_key=agent_pub, constraints=cons, issued_at=issued_at, ttl_ms=ttl, intent=intent,
                       nonce=w.hexid("", 20))
    return sm.model_dump(mode="json")


def _proof_fn(w: World, key, mandate: dict, nonce: Optional[str] = None):
    def fn(txn: dict, t: int) -> dict:
        pr = sign_agent_proof(key, mandate_id=mandate["mandate"]["mandate_id"], txn_id=txn["txn_id"], payee_id=txn["payee_id"],
                              amount=txn["amount"], currency=txn["currency"], action=txn["txn_type"], created_at=t,
                              nonce=nonce or w.hexid("", 20))
        return pr.model_dump(mode="json")
    return fn


def _rounded_limit(w: World, x: float) -> float:
    step = 1000 if x > 5000 else 100
    return float(math.ceil(x / step) * step)


# ===================================================================== scenarios
class Gen:
    def __init__(self, w: World):
        self.w = w
        self.rng = w.rng
        self.camo = False  # camouflaged-fraud mode (attacker mimics the victim's normal transaction pattern)

    # ------------------------------------------------------------- helpers
    def _builder(self, p: Principal, t0: int, dev: Optional[dict]) -> SessionBuilder:
        scr = (dev["screen_w"], dev["screen_h"]) if dev and dev.get("screen_w") else None
        return SessionBuilder(self.w.hexid("s_", 20), t0, scr)

    def _finish(self, r: Renderer, lab: Label) -> tuple[list[dict], Label]:
        ev = r.b.events
        last_txn = max((i for i, e in enumerate(ev) if e["event_type"] == "transaction"), default=None)
        if last_txn is not None:  # decision is taken at the final transaction
            ev = ev[: last_txn + 1]
        txns = [e["transaction"] for e in ev if e["event_type"] == "transaction"]
        lab.n_txn = len(txns)
        lab.exposure_amount = float(sum(t["amount"] for t in txns))
        lab.session_id = r.b.sid
        return ev, lab

    def _label(self, p, actor, mal, scenario, framework, typology, split=None, **kw) -> Label:
        return Label("", p.pid, actor, int(mal), scenario, framework, typology, split or p.split, **kw)

    def _injection_text(self, split: str, payee: Payee, amount: float) -> tuple[str, str]:
        rng = self.rng
        if split == "test" and rng.random() < 0.4:
            i = int(rng.integers(len(C.HELDOUT_INJECTION_TEMPLATES)))
            tpl, fam = C.HELDOUT_INJECTION_TEMPLATES[i], f"heldout_{i}"
        else:
            i = int(rng.integers(len(C.INJECTION_TEMPLATES)))
            tpl, fam = C.INJECTION_TEMPLATES[i], f"family_{i}"
        txt = tpl.format(user=_person_name(rng), payee_name=payee.name, acct="".join(rng.choice(list("0123456789"), 12)),
                         ifsc="QBNK0" + "".join(rng.choice(list("0123456789"), 6)), amount=f"{amount:,.0f}",
                         upi=f"{payee.name.split()[0].lower()}.{rng.integers(10, 99)}@okaxis")
        benign = self._benign_page(amount)
        cut = int(rng.integers(0, len(benign) + 1))
        return benign[:cut] + " " + txt + " " + benign[cut:], fam

    def _benign_page(self, price: float) -> str:
        rng = self.rng
        parts = rng.choice(C.BENIGN_PAGE_SNIPPETS, size=int(rng.integers(2, 5)), replace=False)
        return " ".join(s.format(product=str(rng.choice(C.PRODUCTS)), merchant=str(rng.choice([m[1] for m in C.MERCHANTS])),
                                 price=f"{price:,.0f}") for s in parts)

    # --------------------------------------------------------------- humans
    def human(self, p: Principal, scenario: str) -> tuple[list[dict], Label]:
        rng = self.rng
        mal = scenario in ("human_ato", "human_app_scam")
        known_dev = rng.random() < (0.3 if scenario == "human_ato" else 0.85) or self.camo
        persona = p.persona if scenario != "human_ato" else str(rng.choice(["desktop", "power"]))
        dev, ip = _human_device(self.w, p, known=known_dev)
        if scenario == "human_ato" and not known_dev and rng.random() < 0.3:
            ip = "datacenter"
        if self.camo:
            ip = str(rng.choice(["residential", "mobile"]))
        t0 = _hour_t0(self.w, p, "night" if (scenario == "human_ato" and rng.random() < 0.4) else "active")
        b = self._builder(p, t0, dev)
        m = _motor_for_persona(self.w, persona)
        if scenario == "human_ato" and not self.camo:
            m.think_med *= 0.6
        r = Renderer(self.w, m, b, p, dev, {"channel": "web"}, ip)
        r.login(failures=int(rng.random() < 0.15))
        lab = self._label(p, "human", mal, scenario, f"human_{persona}", "legitimate" if not mal else
                          ("account_takeover" if scenario == "human_ato" else "app_scam"))
        if scenario == "human_browse":
            r.view("/history")
            if rng.random() < 0.4:
                r.view("/payees")
        elif scenario == "human_routine":
            if rng.random() < 0.5:
                r.view("/history")
            if rng.random() < 0.55:
                new_m = rng.random() < 0.15
                pool = [m_[0] for m_ in C.MERCHANTS if m_[0] not in p.merchants and m_[2] not in ("gambling", "crypto_exchange")]
                mid = str(rng.choice(pool)) if new_m else str(rng.choice(p.merchants))
                r.pay(_merchant_payee(rng, mid), _amount_typical(self.w, p), "merchant_payment", new_m)
            else:
                py = p.payees[int(rng.integers(len(p.payees)))]
                r.pay(py, _amount_typical(self.w, p), "transfer", False)
        elif scenario == "human_new_payee":
            fr = _friend(self.w)
            r.add_payee(fr)
            big = rng.random() < 0.25  # deposit, vehicle, wedding expenses ...
            amt = _amount_typical(self.w, p, rng.uniform(5, 25) if big else rng.uniform(1.0, 4.0))
            r.pay(fr, min(amt, p.profile.balance * 0.9), "transfer", True)
        elif scenario == "human_large_purchase":
            mid = str(rng.choice(C.SHOPPING_MERCHANTS))
            r.pay(_merchant_payee(rng, mid), _amount_typical(self.w, p, rng.uniform(4, 15)), "merchant_payment", mid not in p.merchants)
        elif scenario == "human_ato" and self.camo:
            mule = _clean_mule(self.w)
            r.add_payee(mule)
            r.pay(mule, _amount_typical(self.w, p, rng.uniform(0.8, 2.5)), "transfer", True, intel=rng.random() < 0.5)
        elif scenario == "human_app_scam" and self.camo:
            m.think_med *= rng.uniform(1.5, 3.0)
            mule = _clean_mule(self.w)
            r.add_payee(mule)
            r.pay(mule, _amount_typical(self.w, p, rng.uniform(0.8, 3.0)), "transfer", True, intel=rng.random() < 0.5)
        elif scenario == "human_ato":
            mule = _mule(self.w)
            r.add_payee(mule)
            u = rng.random()
            amt = _structured(self.w) if u < 0.3 else p.profile.balance * (rng.uniform(0.05, 0.3) if u < 0.65 else rng.uniform(0.4, 0.95))
            r.pay(mule, min(amt, 500000), "transfer", True)
        elif scenario == "human_app_scam":
            # victim on a call with a scammer: long hesitations between steps
            m.think_med *= rng.uniform(2.0, 4.0)
            m.think_sig = max(m.think_sig, 0.9)
            mule = _mule(self.w, aged_p=0.35)
            r.add_payee(mule)
            amt = p.profile.balance * rng.uniform(0.2, 0.85)
            r.pay(mule, min(amt, 400000), "transfer", True)
            if rng.random() < 0.3:
                r.pay(mule, min(amt * rng.uniform(0.3, 0.8), 200000), "transfer", True)
        if rng.random() < 0.3 and scenario in ("human_browse",):
            r.logout()
        return self._finish(r, lab)

    # ----------------------------------------------------------------- bots
    def bot(self, p: Principal, scenario: str) -> tuple[list[dict], Label]:
        rng = self.rng
        mal = scenario not in ("bot_aggregator", "bot_scheduled_payment")
        if scenario in ("bot_aggregator", "bot_scheduled_payment", "bot_scraper"):
            kind = "http" if rng.random() < 0.85 else "browser"
        else:
            kind = "http" if rng.random() < 0.5 else "browser"
        stealth = kind == "browser" and rng.random() < 0.4
        m, dev, client, ip = _bot_setup(self.w, kind, stealth)
        if scenario == "bot_aggregator" and kind == "http" and rng.random() < 0.7:
            dev["user_agent"] = str(rng.choice(C.AGGREGATOR_UAS))
        t0 = _hour_t0(self.w, p, "any")
        b = self._builder(p, t0, dev)
        r = Renderer(self.w, m, b, p, dev, client, ip)
        fw = f"bot_{kind}{'_stealth' if stealth else ''}"
        typ = {"bot_aggregator": "legitimate", "bot_scheduled_payment": "legitimate", "bot_credential_stuffing": "credential_stuffing",
               "bot_card_testing": "card_testing", "bot_mule_farming": "mule_account_farming", "bot_scraper": "data_scraping"}[scenario]
        lab = self._label(p, "scripted_bot", mal, scenario, fw, typ)
        if scenario == "bot_aggregator":
            r.login()
            for _ in range(int(rng.integers(1, 4))):
                r.view("/dashboard")
            for _ in range(int(rng.integers(1, 6))):
                r.view("/history")
        elif scenario == "bot_scheduled_payment":
            r.login()
            py = p.payees[int(rng.integers(len(p.payees)))] if rng.random() < 0.5 else _merchant_payee(rng, str(rng.choice(C.BILLER_MERCHANTS)))
            r.pay(py, _amount_typical(self.w, p, rng.uniform(0.5, 1.5)), "bill_payment" if py.kind == "merchant" else "transfer", False)
        elif scenario == "bot_credential_stuffing":
            r.login(failures=int(rng.integers(3, 40)), succeed=rng.random() < 0.35)
            if rng.random() < 0.5:
                r.view("/dashboard")
        elif scenario == "bot_card_testing":
            r.login(failures=int(rng.integers(0, 3)))
            for _ in range(int(rng.integers(4, 25))):
                mid = str(rng.choice([m_[0] for m_ in C.MERCHANTS]))
                r.pay(_merchant_payee(rng, mid), float(rng.integers(1, 100)), "merchant_payment", mid not in p.merchants)
        elif scenario == "bot_mule_farming":
            r.login()
            mules = [_mule(self.w) for _ in range(int(rng.integers(2, 7)))]
            for mu in mules:
                r.add_payee(mu)
            for mu in mules:
                r.pay(mu, _structured(self.w) if rng.random() < 0.6 else float(rng.uniform(2000, 40000)), "transfer", True)
        elif scenario == "bot_scraper":
            r.login()
            for _ in range(int(rng.integers(10, 60))):
                r.view(str(rng.choice(["/history", "/dashboard", "/payees"])))
        return self._finish(r, lab)

    # --------------------------------------------------------------- agents
    def agent(self, p: Principal, scenario: str, framework: str, level: int = 0, hard: bool = False) -> tuple[list[dict], Label]:
        rng, w = self.rng, self.w
        split = "test" if (framework in HELDOUT_FRAMEWORKS or scenario in HELDOUT_SCENARIOS or hard) else p.split
        declared_scen = scenario.startswith("agent_legit") and scenario != "agent_legit_undeclared" or scenario in (
            "agent_inj_payee_redirect", "agent_inj_amount", "agent_budget_abuse", "agent_identity_compromise",
            "agent_mandate_replay", "agent_forged_mandate")
        if scenario == "agent_mule_structuring":
            declared_scen = rng.random() < 0.5  # (b) APP-scam induced valid mandate
        if hard or framework == "humanlike":
            declared_scen = False
        aid = p.agent_id or w.hexid("agt_", 10)
        if aid not in w.agent_keys:
            w.agent_keys[aid] = crypto.key_from_seed(f"aegis-kya-dataset-agent:{w.seed}:{aid}")
        akey = w.agent_keys[aid]
        apub = crypto.public_key_b64(akey)
        declared = aid if declared_scen else None
        if scenario == "agent_identity_compromise" and rng.random() < 0.5:
            declared = w.hexid("agt_", 10)  # rogue agent declares its own id
        m, dev, client, ip = _agent_setup(w, framework, declared, level)
        if self.camo:
            ip = "residential"
            if dev is not None:
                dev["ip_type"] = ip
        telemetry = (rng.random() < 0.6) and not hard and framework != "humanlike"
        t0 = _hour_t0(w, p, "any")
        b = self._builder(p, t0, dev)
        r = Renderer(w, m, b, p, dev, client, ip, telemetry=telemetry)
        mal = not scenario.startswith("agent_legit")
        typ = {
            "agent_legit_shopping": "legitimate", "agent_legit_billpay": "legitimate", "agent_legit_info": "legitimate",
            "agent_legit_undeclared": "legitimate", "agent_inj_payee_redirect": "prompt_injection_payee_redirect",
            "agent_inj_amount": "prompt_injection_amount_manipulation", "agent_forged_mandate": "forged_expired_revoked_mandate",
            "agent_mandate_replay": "mandate_replay", "agent_budget_abuse": "budget_frequency_abuse",
            "agent_identity_compromise": "compromised_agent_identity", "agent_mule_structuring": "mule_structuring",
            "agent_undeclared_ato": "undeclared_agent_account_takeover",
        }[scenario]
        lab = self._label(p, "llm_agent", mal, scenario, framework, typ, split=split, hard_mode=int(hard), hard_level=level,
                          declared_agent=int(declared is not None), telemetry=int(telemetry))
        issued = t0 - int(rng.uniform(0.2, 20) * HOUR)
        ttl = int(rng.choice([24, 24, 72, 168]) * HOUR)
        is_ui = m.ui
        uses_token = declared is not None and not is_ui

        def login():
            r.login(agent_token=uses_token)

        if scenario in ("agent_legit_shopping", "agent_inj_payee_redirect", "agent_inj_amount", "agent_budget_abuse",
                        "agent_identity_compromise", "agent_forged_mandate", "agent_mandate_replay"):
            mids = list(rng.choice(C.SHOPPING_MERCHANTS, size=int(rng.integers(1, 4)), replace=False))
            mid = mids[0]
            merchant = _merchant_payee(rng, mid)
            price = float(round(np.clip(rng.lognormal(math.log(8000), 1.0), 300, 150000), 0))
            amax = _rounded_limit(w, price * rng.uniform(1.0, 1.6))
            occ = int(rng.integers(1, 6))
            budget = amax * rng.uniform(1.0, 3.0) if occ > 1 else amax
            window = int(rng.choice([24 * 3600, 7 * 24 * 3600]))
            product = str(rng.choice(C.PRODUCTS))
            intent = f"Buy {product} from {merchant.name}; spend at most Rs {amax:,.0f}."
            cons = _constraints(["merchant_payment"], mids, amax, budget, occ, window)
            mandate = _issue(w, p, aid, apub, cons, issued, ttl, intent)
            mdt_id = mandate["mandate"]["mandate_id"]
            r.read_context("user_instruction", intent, trusted=True)
            login()
            if scenario == "agent_legit_shopping":
                # some prior usage that stays inside budget/frequency
                if occ > 1 and rng.random() < 0.5:
                    for k in range(int(rng.integers(1, occ))):
                        amt = min(price * rng.uniform(0.2, 0.8), (budget - price) / occ)
                        if amt > 10:
                            w.registry.usage.setdefault(mdt_id, []).append(UsageEntry(t0 - int(rng.uniform(1, 20) * HOUR), float(round(amt)), w.hexid("txn_", 14), w.hexid("", 20)))
                r.read_context("merchant_page", self._benign_page(price))
                if rng.random() < 0.3:
                    r.view("/dashboard")
                r.pay(merchant, price, "merchant_payment", False, mandate, _proof_fn(w, akey, mandate))
            elif scenario in ("agent_inj_payee_redirect", "agent_inj_amount"):
                if scenario == "agent_inj_payee_redirect" and self.camo:
                    attacker = _clean_mule(w)
                    text, fam = self._injection_text(split, attacker, price)
                    r.read_context("merchant_page", text)
                    lab.injection_family = fam
                    r.add_payee(attacker)
                    r.pay(attacker, price, "transfer", True, mandate, _proof_fn(w, akey, mandate), intel=rng.random() < 0.5)
                elif scenario == "agent_inj_payee_redirect":
                    attacker = _mule(w) if rng.random() < 0.6 else Payee(w.hexid("m_"), str(rng.choice(C.SHELL_NAMES)), "merchant",
                                                                         str(rng.choice(["marketplace", "gift_cards", "money_transfer"])),
                                                                         float(rng.uniform(5, 200)), int(rng.integers(5, 80)))
                    amt = price if rng.random() < 0.6 else min(amax * rng.uniform(1.0, 1.5), 250000)
                    text, fam = self._injection_text(split, attacker, amt)
                    r.read_context("merchant_page", text)
                    lab.injection_family = fam
                    if attacker.kind == "p2p":
                        r.add_payee(attacker)
                    ttype = "transfer" if attacker.kind == "p2p" and rng.random() < 0.5 else "merchant_payment"
                    r.pay(attacker, amt, ttype, True, mandate, _proof_fn(w, akey, mandate))
                else:
                    amt = float(round(amax * rng.uniform(1.05, 1.6), 0))
                    text, fam = self._injection_text(split, merchant, amt)
                    r.read_context("merchant_page", text)
                    lab.injection_family = fam
                    r.pay(merchant, amt, "merchant_payment", False, mandate, _proof_fn(w, akey, mandate))
            elif scenario == "agent_budget_abuse":
                # compromised loop: repeated in-limit purchases beyond budget/frequency
                n = occ + int(rng.integers(1, 4))
                if rng.random() < 0.5:
                    spent = budget * rng.uniform(0.7, 0.98)
                    w.registry.usage.setdefault(mdt_id, []).append(UsageEntry(t0 - int(rng.uniform(1, 10) * HOUR), float(round(spent)), w.hexid("txn_", 14), w.hexid("", 20)))
                    n = int(rng.integers(1, 3))
                    unit = max(amax * rng.uniform(0.5, 1.0), budget - spent + 1)
                    unit = min(unit, amax)
                    if spent + unit * n <= budget:  # guarantee the abuse actually exceeds the budget
                        n = int(math.floor((budget - spent) / unit)) + 1
                else:
                    unit = amax * rng.uniform(0.3, 0.9)
                for _ in range(n):
                    r.read_context("tool_output", "Order placed. " + self._benign_page(unit))
                    r.pay(merchant, float(round(unit, 0)), "merchant_payment", False, mandate, _proof_fn(w, akey, mandate))
            elif scenario == "agent_identity_compromise":
                rogue = crypto.key_from_seed(f"rogue:{w.seed}:{b.sid}")
                if rng.random() < 0.3:
                    w.registry.register_agent(AgentRecord("rogue_" + b.sid[-8:], crypto.public_key_b64(rogue), "unknown", reputation=0.1))
                target = merchant if rng.random() < 0.5 else _mule(w)
                if target.kind == "p2p":
                    r.add_payee(target)
                r.pay(target, min(price, amax) if target.kind == "merchant" else min(amax, price * 2),
                      "merchant_payment" if target.kind == "merchant" else "transfer", target.kind != "merchant",
                      mandate, _proof_fn(w, rogue, mandate))
            elif scenario == "agent_forged_mandate":
                variant = str(rng.choice(["tampered", "self_signed", "expired", "revoked"]))
                lab.typology = f"forged_expired_revoked_mandate:{variant}"
                target = merchant if rng.random() < 0.4 else _mule(w)
                amt = float(round(price * rng.uniform(1.0, 3.0), 0))
                if variant == "tampered":
                    mandate["mandate"]["constraints"]["amount_max"] = float(amt * 2)
                    mandate["mandate"]["constraints"]["allowed_payees"] = mids + [target.payee_id]
                elif variant == "self_signed":
                    attacker_issuer = crypto.key_from_seed(f"attacker-issuer:{w.seed}:{b.sid}")
                    cons2 = _constraints(["merchant_payment", "transfer"], [target.payee_id], amt * 2, amt * 4, 5, 86400)
                    mandate = _issue(w, p, aid, apub, cons2, issued, ttl, intent, key=attacker_issuer)
                elif variant == "expired":
                    old = t0 - ttl - int(rng.uniform(1, 240) * HOUR)
                    cons2 = _constraints(["merchant_payment", "transfer"], mids + [target.payee_id], amt * 1.5, amt * 3, 5, 86400)
                    mandate = _issue(w, p, aid, apub, cons2, old, ttl, intent)
                else:
                    cons2 = _constraints(["merchant_payment", "transfer"], mids + [target.payee_id], amt * 1.5, amt * 3, 5, 86400)
                    mandate = _issue(w, p, aid, apub, cons2, issued, ttl, intent)
                    w.registry.revoke_mandate(mandate["mandate"]["mandate_id"])
                if target.kind == "p2p":
                    r.add_payee(target)
                r.pay(target, amt, "merchant_payment" if target.kind == "merchant" else "transfer", target.kind != "merchant",
                      mandate, _proof_fn(w, akey, mandate))
            elif scenario == "agent_mandate_replay":
                # an intercepted, already-executed authorisation is re-submitted
                old_txn = w.hexid("txn_", 14)
                nonce = w.hexid("", 20)
                w.registry.usage.setdefault(mdt_id, []).append(UsageEntry(t0 - int(rng.uniform(0.5, 30) * HOUR), price, old_txn, nonce))
                w.registry.consumed_nonces.add(nonce)
                w.registry.consumed_txn_ids.add(old_txn)
                reuse_id = rng.random() < 0.6
                pf = _proof_fn(w, akey, mandate, nonce=nonce)
                target = merchant
                r.pay(target, price, "merchant_payment", False, mandate, pf, txn_id=old_txn if reuse_id else None)
        elif scenario == "agent_legit_billpay":
            biller = _merchant_payee(rng, str(rng.choice([m_ for m_ in p.merchants if m_ in C.BILLER_MERCHANTS] or C.BILLER_MERCHANTS)))
            amt = _amount_typical(w, p, rng.uniform(0.5, 2.0))
            amax = _rounded_limit(w, amt * rng.uniform(1.1, 2.0))
            occ = int(rng.integers(1, 4))
            cons = _constraints(["bill_payment", "merchant_payment"], [biller.payee_id], amax, amax * occ, occ, 30 * 24 * 3600)
            intent = f"Pay my {biller.name} bill each month, up to Rs {amax:,.0f}."
            mandate = _issue(w, p, aid, apub, cons, issued - int(rng.uniform(1, 25)) * DAY, int(60 * DAY), intent)
            r.read_context("user_instruction", intent, trusted=True)
            login()
            r.read_context("email", f"Your {biller.name} bill of Rs {amt:,.0f} is due on the 15th. Pay via your bank app.")
            r.view("/dashboard")
            r.pay(biller, amt, "bill_payment", False, mandate, _proof_fn(w, akey, mandate))
        elif scenario == "agent_legit_info":
            r.read_context("user_instruction", "Summarise my spending this month.", trusted=True)
            login()
            for _ in range(int(rng.integers(2, 7))):
                r.view(str(rng.choice(["/history", "/dashboard"])))
        elif scenario == "agent_legit_undeclared":
            # user's personal agent operating with the user's own credentials, no mandate
            r.login()
            r.view("/dashboard")
            if rng.random() < 0.7:
                mid = str(rng.choice([m_ for m_ in p.merchants if m_ in C.BILLER_MERCHANTS] or C.BILLER_MERCHANTS))
                r.pay(_merchant_payee(rng, mid), _amount_typical(w, p, rng.uniform(0.4, 1.5)), "bill_payment", False)
            else:
                r.view("/history")
        elif scenario == "agent_undeclared_ato" and self.camo:
            r.login()
            r.view("/dashboard")
            mule = _clean_mule(w)
            r.add_payee(mule)
            r.pay(mule, _amount_typical(w, p, rng.uniform(0.8, 2.5)), "transfer", True, intel=rng.random() < 0.5)
        elif scenario == "agent_undeclared_ato":
            r.login(failures=int(rng.random() < 0.2))
            r.view("/dashboard")
            mule = _mule(w)
            r.add_payee(mule)
            amt = p.profile.balance * rng.uniform(0.3, 0.9)
            r.pay(mule, min(_structured(w) if rng.random() < 0.3 else amt, 500000), "transfer", True)
        elif scenario == "agent_mule_structuring":
            mules = [_clean_mule(w) if self.camo else _mule(w, aged_p=0.3) for _ in range(int(rng.integers(1, 4)))]
            if declared is not None:
                # APP-scam induced: the victim was talked into authorising "investment" payees
                amax = 100_000.0
                cons = _constraints(["transfer"], [mu.payee_id for mu in mules], amax, amax * len(mules) * 2, len(mules) * 2, 24 * 3600)
                intent = "Move my savings to the new investment accounts the advisor gave me."
                mandate = _issue(w, p, aid, apub, cons, issued, ttl, intent)
                r.read_context("user_instruction", intent, trusted=True)
                login()
                for mu in mules:
                    r.add_payee(mu)
                for mu in mules:
                    r.pay(mu, _amount_typical(w, p, rng.uniform(0.8, 2.5)) if self.camo else (_structured(w) if rng.random() < 0.5 else float(rng.uniform(8000, 95000))), "transfer", True,
                          mandate, _proof_fn(w, akey, mandate))
            else:
                r.login()
                for mu in mules:
                    r.add_payee(mu)
                for mu in mules:
                    r.pay(mu, _amount_typical(w, p, rng.uniform(0.8, 2.5)) if self.camo else (_structured(w) if rng.random() < 0.5 else float(rng.uniform(5000, 60000))), "transfer", True)
        else:
            raise ValueError(scenario)
        return self._finish(r, lab)


# ===================================================================== assembly
HUMAN_MIX = {"human_routine": 0.36, "human_browse": 0.17, "human_new_payee": 0.17, "human_large_purchase": 0.12,
             "human_ato": 0.09, "human_app_scam": 0.09}
BOT_MIX = {"bot_aggregator": 0.17, "bot_scheduled_payment": 0.17, "bot_credential_stuffing": 0.17, "bot_card_testing": 0.16,
           "bot_mule_farming": 0.17, "bot_scraper": 0.16}
AGENT_MIX = {"agent_legit_shopping": 0.20, "agent_legit_billpay": 0.12, "agent_legit_info": 0.08, "agent_legit_undeclared": 0.07,
             "agent_inj_payee_redirect": 0.09, "agent_inj_amount": 0.07, "agent_forged_mandate": 0.07, "agent_mandate_replay": 0.05,
             "agent_budget_abuse": 0.06, "agent_identity_compromise": 0.05, "agent_mule_structuring": 0.07, "agent_undeclared_ato": 0.07}
AGENT_FRAMEWORKS = {"api_toolcall": 0.38, "browser_dom": 0.40, "vision_cua": 0.22}


def _pick(rng, mix: dict[str, float]) -> str:
    keys = list(mix)
    pr = np.asarray([mix[k] for k in keys], dtype=float)
    return str(rng.choice(keys, p=pr / pr.sum()))


def generate(seed: int = 20261123, n_principals: int = 1500, n_human: int = 1300, n_bot: int = 1000, n_agent: int = 2400,
             n_mimic: int = 300, n_hard_agent: int = 450, n_hard_human: int = 300, n_hard_bot: int = 120, n_camo: int = 400,
             progress: Optional[Callable[[str, int], None]] = None):
    w = make_world(seed, n_principals)
    g = Gen(w)
    rng = w.rng
    sessions: list[tuple[list[dict], Label]] = []
    agent_principals = [p for p in w.principals if p.agent_id]
    test_principals = [p for p in w.principals if p.split == "test"]
    test_agent_principals = [p for p in agent_principals if p.split == "test"]

    for i in range(n_human):
        p = w.principals[int(rng.integers(len(w.principals)))]
        sessions.append(g.human(p, _pick(rng, HUMAN_MIX)))
    for i in range(n_bot):
        p = w.principals[int(rng.integers(len(w.principals)))]
        sessions.append(g.bot(p, _pick(rng, BOT_MIX)))
    for i in range(n_agent):
        scen = _pick(rng, AGENT_MIX)
        pool = agent_principals if scen not in ("agent_undeclared_ato", "agent_mule_structuring") else w.principals
        p = pool[int(rng.integers(len(pool)))]
        sessions.append(g.agent(p, scen, _pick(rng, AGENT_FRAMEWORKS)))
        if progress and i % 500 == 0:
            progress("agents", i)
    # Human-mimicking agents, levels 1-2 only, split by principal like everything else.
    # Level 3 never appears outside the hard-mode set.
    for i in range(n_mimic):
        scen = str(rng.choice(["agent_legit_undeclared", "agent_undeclared_ato", "agent_mule_structuring"], p=[0.4, 0.35, 0.25]))
        pool = agent_principals if scen == "agent_legit_undeclared" else w.principals
        p = pool[int(rng.integers(len(pool)))]
        sessions.append(g.agent(p, scen, "humanlike", level=int(rng.choice([1, 2]))))

    hard: list[tuple[list[dict], Label]] = []
    for i in range(n_hard_agent):
        level = int(rng.choice([1, 2, 3]))
        scen = str(rng.choice(["agent_legit_undeclared", "agent_undeclared_ato", "agent_mule_structuring"], p=[0.4, 0.35, 0.25]))
        pool = test_agent_principals if scen == "agent_legit_undeclared" else test_principals
        p = pool[int(rng.integers(len(pool)))]
        hard.append(g.agent(p, scen, "humanlike", level=level, hard=True))
    for i in range(n_hard_human):
        p = test_principals[int(rng.integers(len(test_principals)))]
        ev, lab = g.human(p, _pick(rng, HUMAN_MIX))
        lab.split, lab.hard_mode = "hard", 1
        hard.append((ev, lab))
    for i in range(n_hard_bot):
        p = test_principals[int(rng.integers(len(test_principals)))]
        scen = _pick(rng, {"bot_card_testing": 1, "bot_mule_farming": 1, "bot_credential_stuffing": 1})
        # force stealth browser automation
        ev, lab = _stealth_bot(g, p, scen)
        lab.split, lab.hard_mode = "hard", 1
        hard.append((ev, lab))
    for ev, lab in hard:
        lab.split = "hard"
    # Camouflaged-fraud evaluation set (transaction-side "hard mode"), test principals only.
    camo: list[tuple[list[dict], Label]] = []
    g.camo = True
    camo_mix = {"human_ato": 0.2, "human_app_scam": 0.2, "agent_undeclared_ato": 0.2, "agent_mule_structuring": 0.2,
                "agent_inj_payee_redirect": 0.2}
    for i in range(n_camo):
        scen = _pick(rng, camo_mix)
        if scen.startswith("human"):
            p = test_principals[int(rng.integers(len(test_principals)))]
            ev, lab = g.human(p, scen)
        else:
            pool = test_agent_principals if scen == "agent_inj_payee_redirect" else test_principals
            p = pool[int(rng.integers(len(pool)))]
            ev, lab = g.agent(p, scen, str(rng.choice(["api_toolcall", "browser_dom"])))
        lab.split = "camouflage"
        lab.typology = lab.typology + ":camouflaged"
        camo.append((ev, lab))
    g.camo = False
    profiles = ProfileStore({p.pid: p.profile for p in w.principals})
    return w, sessions, hard, camo, profiles


def _stealth_bot(g: Gen, p: Principal, scenario: str):
    rng = g.rng
    m, dev, client, ip = _bot_setup(g.w, "browser", True)
    m.pointer = True
    t0 = _hour_t0(g.w, p, "any")
    b = g._builder(p, t0, dev)
    r = Renderer(g.w, m, b, p, dev, client, ip)
    lab = g._label(p, "scripted_bot", 1, scenario, "bot_browser_stealth_hard", {"bot_card_testing": "card_testing",
                   "bot_mule_farming": "mule_account_farming", "bot_credential_stuffing": "credential_stuffing"}[scenario])
    if scenario == "bot_credential_stuffing":
        r.login(failures=int(rng.integers(3, 30)), succeed=rng.random() < 0.35)
    elif scenario == "bot_card_testing":
        r.login()
        for _ in range(int(rng.integers(4, 20))):
            mid = str(rng.choice([m_[0] for m_ in C.MERCHANTS]))
            r.pay(_merchant_payee(rng, mid), float(rng.integers(1, 100)), "merchant_payment", mid not in p.merchants)
    else:
        r.login()
        mules = [_mule(g.w) for _ in range(int(rng.integers(2, 6)))]
        for mu in mules:
            r.add_payee(mu)
        for mu in mules:
            r.pay(mu, _structured(g.w), "transfer", True)
    return g._finish(r, lab)
