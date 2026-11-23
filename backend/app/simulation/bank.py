"""Mock bank (SQLite).  Entirely synthetic customers, accounts and money.
Never connects to a real bank or payment rail."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
import sqlite3
import threading
from pathlib import Path
from typing import Optional

from ..features.profiles import PrincipalProfile
from . import catalogue as C

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (principal_id TEXT PRIMARY KEY, username TEXT UNIQUE, name TEXT, pw_salt TEXT,
    pw_hash TEXT, balance REAL);
CREATE TABLE IF NOT EXISTS payees (payee_id TEXT PRIMARY KEY, principal_id TEXT, name TEXT, account_masked TEXT, kind TEXT,
    mcc TEXT, created_ms INTEGER, age_days REAL, fan_in INTEGER);
CREATE TABLE IF NOT EXISTS transactions (txn_id TEXT PRIMARY KEY, principal_id TEXT, session_id TEXT, payee_id TEXT,
    payee_name TEXT, amount REAL, txn_type TEXT, status TEXT, action TEXT, trust INTEGER, reasons TEXT, created_ms INTEGER,
    mandate_id TEXT, agent_id TEXT);
CREATE TABLE IF NOT EXISTS mandates (mandate_id TEXT PRIMARY KEY, principal_id TEXT, agent_id TEXT, body TEXT, status TEXT,
    created_ms INTEGER);
CREATE TABLE IF NOT EXISTS agents (agent_id TEXT PRIMARY KEY, name TEXT, provider TEXT, public_key TEXT, status TEXT,
    reputation REAL, created_ms INTEGER);
CREATE TABLE IF NOT EXISTS step_up (txn_id TEXT PRIMARY KEY, otp_hash TEXT, expires_ms INTEGER, payload TEXT);
"""

DEMO_CUSTOMERS = [
    # principal_id, username, display name, demo password (synthetic test credential), balance
    ("cust_demo_asha", "asha", "Asha Verma", "asha-demo-pass", 250_000.0),
    ("cust_demo_rohan", "rohan", "Rohan Iyer", "rohan-demo-pass", 90_000.0),
]
DEMO_PAYEES = {
    "cust_demo_asha": [("py_demo_landlord", "Ramesh Kulkarni (rent)", 3200, 4), ("py_demo_sister", "Priya Verma", 2100, 1)],
    "cust_demo_rohan": [("py_demo_rohan_mom", "Lakshmi Iyer", 5000, 2)],
}
DEMO_MERCHANTS = ["m_shopnova", "m_quickbasket", "m_powergrid", "m_telefast", "m_voltmart"]
EXTRA_MERCHANTS = [("m_suspicious_deals", "Suspicious Merchant (QuickSettle Deals)", "marketplace")]


def _hash_pw(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 120_000).hex()


class Bank:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()
        self._seed()

    # ---------------------------------------------------------------- seed
    def _seed(self) -> None:
        with self._lock:
            for pid, user, name, pw, bal in DEMO_CUSTOMERS:
                if self.conn.execute("SELECT 1 FROM customers WHERE principal_id=?", (pid,)).fetchone():
                    continue
                salt = secrets.token_hex(16)
                self.conn.execute("INSERT INTO customers VALUES (?,?,?,?,?,?)", (pid, user, name, salt, _hash_pw(pw, salt), bal))
                for py, pname, age, fan in DEMO_PAYEES.get(pid, []):
                    self.conn.execute("INSERT OR IGNORE INTO payees VALUES (?,?,?,?,?,?,?,?,?)",
                                      (py, pid, pname, "XXXX" + secrets.token_hex(2), "p2p", "p2p", 0, age, fan))
            self.conn.commit()

    def profile_for(self, pid: str) -> Optional[PrincipalProfile]:
        c = self.customer(pid)
        if c is None:
            return None
        payees = [r["payee_id"] for r in self.conn.execute("SELECT payee_id FROM payees WHERE principal_id=? AND created_ms=0", (pid,))]
        executed = [r["payee_id"] for r in self.conn.execute(
            "SELECT DISTINCT payee_id FROM transactions WHERE principal_id=? AND status='completed'", (pid,))]
        med = 3000.0 if pid == "cust_demo_asha" else 1500.0
        sig = 0.8
        return PrincipalProfile(principal_id=pid, amount_log_mu=math.log1p(med), amount_log_sigma=sig,
                                amount_p95=med * math.exp(1.645 * sig), known_payees=sorted(set(payees + executed + DEMO_MERCHANTS)),
                                known_mcc=sorted({C.MERCHANT_BY_ID[m][2] for m in DEMO_MERCHANTS} | {"p2p"}),
                                devices=["dev_demo_asha_laptop"] if pid == "cust_demo_asha" else [],
                                typical_channel="web", recent_txn_24h=0, active_hour_start=0, active_hour_end=23,
                                uses_agents=True, balance=float(c["balance"]))

    # ------------------------------------------------------------- queries
    def customer(self, pid: str) -> Optional[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM customers WHERE principal_id=?", (pid,)).fetchone()

    def authenticate(self, username: str, password: str) -> Optional[str]:
        row = self.conn.execute("SELECT * FROM customers WHERE username=?", (username,)).fetchone()
        dummy_salt = "00" * 16
        if row is None:
            _hash_pw(password, dummy_salt)  # constant-ish time
            return None
        ok = hmac.compare_digest(_hash_pw(password, row["pw_salt"]), row["pw_hash"])
        return row["principal_id"] if ok else None

    def accounts(self, pid: str) -> dict:
        c = self.customer(pid)
        return {"principal_id": pid, "name": c["name"], "account": "SB-" + pid[-6:].upper(), "balance": round(c["balance"], 2), "currency": "INR"}

    def payees(self, pid: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT payee_id, name, account_masked, kind FROM payees WHERE principal_id=? ORDER BY created_ms", (pid,))]

    def payee(self, pid: str, payee_id: str) -> Optional[dict]:
        r = self.conn.execute("SELECT * FROM payees WHERE principal_id=? AND payee_id=?", (pid, payee_id)).fetchone()
        return dict(r) if r else None

    def add_payee(self, pid: str, name: str, account: str, now: int) -> dict:
        pid_ = "py_" + secrets.token_hex(6)
        masked = "XXXX" + "".join(ch for ch in account if ch.isdigit())[-4:]
        # synthetic payee intelligence: accounts whose name looks like a settlement shell are "young, high fan-in"
        shell = any(k in name.lower() for k in ("settle", "refund", "payout", "escrow", "clearing", "deals"))
        age, fan = (12.0, 37) if shell else (1800.0, 1)
        with self._lock:
            self.conn.execute("INSERT INTO payees VALUES (?,?,?,?,?,?,?,?,?)", (pid_, pid, name[:80], masked, "p2p", "p2p", now, age, fan))
            self.conn.commit()
        return {"payee_id": pid_, "name": name[:80], "account_masked": masked, "kind": "p2p"}

    @staticmethod
    def merchants() -> list[dict]:
        rows = [{"merchant_id": m, "name": n, "category": c} for m, n, c in C.MERCHANTS if c not in ("gambling", "crypto_exchange")]
        rows += [{"merchant_id": m, "name": n, "category": c} for m, n, c in EXTRA_MERCHANTS]
        return rows

    @staticmethod
    def merchant(mid: str) -> Optional[dict]:
        for m in Bank.merchants():
            if m["merchant_id"] == mid:
                return m
        return None

    def transactions(self, pid: str, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT txn_id, payee_name, amount, txn_type, status, action, trust, created_ms, agent_id FROM transactions "
            "WHERE principal_id=? ORDER BY created_ms DESC LIMIT ?", (pid, limit))]

    def all_transactions(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM transactions ORDER BY created_ms DESC LIMIT ?", (limit,))]

    # -------------------------------------------------------- transactions
    def record_txn(self, *, txn_id: str, pid: str, session_id: str, payee_id: str, payee_name: str, amount: float, txn_type: str,
                   status: str, action: str, trust: int, reasons: list[str], now: int, mandate_id: Optional[str],
                   agent_id: Optional[str]) -> None:
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO transactions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              (txn_id, pid, session_id, payee_id, payee_name, amount, txn_type, status, action, trust,
                               json.dumps(reasons), now, mandate_id, agent_id))
            if status == "completed":
                self.conn.execute("UPDATE customers SET balance = balance - ? WHERE principal_id=?", (amount, pid))
            self.conn.commit()

    def complete_txn(self, txn_id: str) -> Optional[dict]:
        with self._lock:
            r = self.conn.execute("SELECT * FROM transactions WHERE txn_id=?", (txn_id,)).fetchone()
            if r is None or r["status"] != "pending_step_up":
                return None
            self.conn.execute("UPDATE transactions SET status='completed' WHERE txn_id=?", (txn_id,))
            self.conn.execute("UPDATE customers SET balance = balance - ? WHERE principal_id=?", (r["amount"], r["principal_id"]))
            self.conn.commit()
            return dict(r)

    # ------------------------------------------------------------- step-up
    def create_step_up(self, txn_id: str, now: int, payload: dict) -> str:
        otp = f"{secrets.randbelow(10**6):06d}"
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO step_up VALUES (?,?,?,?)",
                              (txn_id, hashlib.sha256(otp.encode()).hexdigest(), now + 5 * 60_000, json.dumps(payload)))
            self.conn.commit()
        return otp

    def verify_step_up(self, txn_id: str, otp: str, now: int) -> Optional[dict]:
        r = self.conn.execute("SELECT * FROM step_up WHERE txn_id=?", (txn_id,)).fetchone()
        if r is None or r["expires_ms"] < now:
            return None
        if not hmac.compare_digest(hashlib.sha256(otp.encode()).hexdigest(), r["otp_hash"]):
            return None
        with self._lock:
            self.conn.execute("DELETE FROM step_up WHERE txn_id=?", (txn_id,))
            self.conn.commit()
        return json.loads(r["payload"])

    # ------------------------------------------------------- mandates/agents
    def store_mandate(self, mandate: dict, now: int) -> None:
        m = mandate["mandate"]
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO mandates VALUES (?,?,?,?,?,?)",
                              (m["mandate_id"], m["principal_id"], m["agent_id"], json.dumps(mandate), "active", now))
            self.conn.commit()

    def mandates(self, pid: Optional[str] = None, agent_id: Optional[str] = None) -> list[dict]:
        q, args = "SELECT * FROM mandates WHERE 1=1", []
        if pid:
            q += " AND principal_id=?"
            args.append(pid)
        if agent_id:
            q += " AND agent_id=?"
            args.append(agent_id)
        return [{"mandate_id": r["mandate_id"], "status": r["status"], "agent_id": r["agent_id"], "principal_id": r["principal_id"],
                 "signed_mandate": json.loads(r["body"]), "created_ms": r["created_ms"]}
                for r in self.conn.execute(q + " ORDER BY created_ms DESC", args)]

    def set_mandate_status(self, mandate_id: str, pid: str, status: str) -> bool:
        with self._lock:
            cur = self.conn.execute("UPDATE mandates SET status=? WHERE mandate_id=? AND principal_id=?", (status, mandate_id, pid))
            self.conn.commit()
            return cur.rowcount > 0

    def upsert_agent(self, agent_id: str, name: str, provider: str, public_key: str, reputation: float, now: int) -> None:
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO agents VALUES (?,?,?,?,?,?,?)",
                              (agent_id, name, provider, public_key, "active", reputation, now))
            self.conn.commit()

    def agents(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT agent_id, name, provider, public_key, status, reputation FROM agents")]

    def set_agent_status(self, agent_id: str, status: str) -> bool:
        with self._lock:
            cur = self.conn.execute("UPDATE agents SET status=? WHERE agent_id=?", (status, agent_id))
            self.conn.commit()
            return cur.rowcount > 0
