"""Input event schema for the scoring API.

The official specification requires: session ID, timestamp (ms), event type
(page_view, click, keystroke, form_submit, api_call, transaction), device and
client attributes and, for transactions, amount, payee, new-payee flag,
merchant category and any attached agent mandate.

Documented extensions (all optional):
  * event types ``pointer_move``, ``scroll`` and ``agent_context``
  * click geometry (``x``, ``y``, offset from target centre)
  * keystroke timing (``hold_ms``) and *class* (char / backspace / nav) - never
    the key value, never field contents
  * ``agent_context``: provenance telemetry an agent platform may attach,
    describing *untrusted* content the agent consumed (page / tool output).
    Content is truncated and hashed; it is scanned for injection markers and is
    never allowed to modify mandate or authorisation state.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EventType = Literal[
    "page_view",
    "click",
    "keystroke",
    "form_submit",
    "api_call",
    "transaction",
    # documented extensions
    "pointer_move",
    "scroll",
    "agent_context",
]

MAX_EVENTS_PER_SESSION = 5000
MAX_CONTEXT_CHARS = 4000


class DeviceInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: Optional[str] = Field(None, max_length=128)
    user_agent: Optional[str] = Field(None, max_length=512)
    platform: Optional[str] = Field(None, max_length=64)
    screen_w: Optional[int] = Field(None, ge=0, le=20000)
    screen_h: Optional[int] = Field(None, ge=0, le=20000)
    timezone: Optional[str] = Field(None, max_length=64)
    language: Optional[str] = Field(None, max_length=32)
    webdriver: Optional[bool] = None
    touch: Optional[bool] = None
    ip_type: Optional[Literal["residential", "mobile", "datacenter", "corporate", "unknown"]] = None


class ClientInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    channel: Optional[Literal["web", "mobile_app", "api"]] = None
    # Self-declared agent identity (e.g. an ``X-Agent-Id`` header).  Declared
    # identity is *claimed*, not trusted, until the mandate proof verifies.
    declared_agent_id: Optional[str] = Field(None, max_length=128)
    sdk: Optional[str] = Field(None, max_length=128)


class MandateConstraints(BaseModel):
    """AP2-inspired constraint vocabulary (simplified; not AP2-compliant)."""

    model_config = ConfigDict(extra="forbid")

    allowed_actions: list[Literal["merchant_payment", "transfer", "bill_payment", "read_only"]]
    allowed_payees: list[str] = Field(default_factory=list)  # payee ids
    amount_min: float = 0.0
    amount_max: float
    currency: str = "INR"
    budget_total: float
    max_occurrences: int = Field(..., ge=1)
    frequency_window_s: int = Field(..., ge=60)
    # When true, every merchant payment under this mandate must carry a checkout
    # signed by the merchant, and the payment must match it exactly (AP2 Checkout
    # Mandate analogue).  Omitted (None) on mandates issued before this field existed.
    require_checkout: Optional[bool] = None


class CheckoutItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., max_length=120)
    quantity: int = Field(1, ge=1, le=1000)
    unit_price: float = Field(..., ge=0)


class Checkout(BaseModel):
    """Cart / checkout as signed by the merchant's own backend (not the web page)."""

    model_config = ConfigDict(extra="forbid")

    checkout_id: str = Field(..., max_length=128)
    merchant_id: str = Field(..., max_length=128)
    items: list[CheckoutItem] = Field(..., min_length=1, max_length=50)
    total: float = Field(..., ge=0)
    currency: str = "INR"
    created_at: int
    expires_at: int
    nonce: str = Field(..., max_length=128)


class SignedCheckout(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checkout: Checkout
    alg: Literal["Ed25519"] = "Ed25519"
    kid: str = Field(..., max_length=128)
    signature: str = Field(..., max_length=256)


class Mandate(BaseModel):
    """Open mandate: issued (signed) by the bank's trusted consent surface after
    the principal approves it.  It binds a specific agent public key."""

    model_config = ConfigDict(extra="forbid")

    mandate_id: str = Field(..., max_length=128)
    version: Literal["aegis-mandate/1"] = "aegis-mandate/1"
    principal_id: str = Field(..., max_length=128)
    agent_id: str = Field(..., max_length=128)
    agent_public_key: str = Field(..., max_length=128)  # base64url raw Ed25519
    issuer: str = Field(..., max_length=128)
    issued_at: int  # ms
    not_before: int  # ms
    expires_at: int  # ms
    nonce: str = Field(..., max_length=128)
    intent: str = Field("", max_length=500)  # principal's natural-language instruction
    constraints: MandateConstraints


class SignedMandate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mandate: Mandate
    alg: Literal["Ed25519"] = "Ed25519"
    kid: str = Field(..., max_length=128)
    signature: str = Field(..., max_length=256)  # base64url


class AgentProof(BaseModel):
    """Closed, per-transaction authorisation signed by the *agent* key that the
    open mandate binds (proof of possession + replay protection)."""

    model_config = ConfigDict(extra="forbid")

    mandate_id: str = Field(..., max_length=128)
    txn_id: str = Field(..., max_length=128)
    payee_id: str = Field(..., max_length=128)
    amount: float
    currency: str = "INR"
    action: str = Field(..., max_length=32)
    nonce: str = Field(..., max_length=128)
    created_at: int
    signature: str = Field(..., max_length=256)
    checkout_hash: Optional[str] = Field(None, max_length=64)  # sha256 of the canonical signed checkout


class TransactionInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    txn_id: str = Field(..., max_length=128)
    txn_type: Literal["merchant_payment", "transfer", "bill_payment"] = "transfer"
    amount: float = Field(..., ge=0, le=1e9)
    currency: str = "INR"
    payee_id: str = Field(..., max_length=128)
    payee_name: Optional[str] = Field(None, max_length=128)
    new_payee: bool = False
    merchant_category: Optional[str] = Field(None, max_length=64)
    # Optional bank-side payee intelligence (documented engineered fields).
    payee_account_age_days: Optional[float] = Field(None, ge=0)
    payee_fan_in_7d: Optional[int] = Field(None, ge=0)
    mandate: Optional[SignedMandate] = None
    agent_proof: Optional[AgentProof] = None
    checkout: Optional[SignedCheckout] = None


class AgentContext(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source: Literal["user_instruction", "merchant_page", "tool_output", "email", "search_result", "memory"]
    trusted: bool = False
    content: str = Field("", max_length=MAX_CONTEXT_CHARS)
    content_sha256: Optional[str] = Field(None, max_length=64)


class Event(BaseModel):
    model_config = ConfigDict(extra="ignore")

    session_id: str = Field(..., min_length=1, max_length=128)
    timestamp: int = Field(..., ge=0)  # epoch ms
    event_type: EventType
    page: Optional[str] = Field(None, max_length=256)
    target: Optional[str] = Field(None, max_length=128)
    # geometry
    x: Optional[float] = None
    y: Optional[float] = None
    dx_center: Optional[float] = None  # click offset from target centre (px)
    dy_center: Optional[float] = None
    scroll_dy: Optional[float] = None
    # keystroke timing - never key values
    key_class: Optional[Literal["char", "backspace", "nav", "enter", "paste"]] = None
    hold_ms: Optional[float] = Field(None, ge=0, le=60000)
    field: Optional[str] = Field(None, max_length=64)
    # form
    fields_filled: Optional[int] = Field(None, ge=0, le=100)
    # api
    method: Optional[str] = Field(None, max_length=8)
    endpoint: Optional[str] = Field(None, max_length=256)
    status: Optional[int] = Field(None, ge=100, le=599)
    auth_result: Optional[Literal["success", "failure"]] = None
    # context
    principal_id: Optional[str] = Field(None, max_length=128)
    device: Optional[DeviceInfo] = None
    client: Optional[ClientInfo] = None
    transaction: Optional[TransactionInfo] = None
    agent_context: Optional[AgentContext] = None

    @model_validator(mode="after")
    def _transaction_payload(self) -> "Event":
        if self.event_type == "transaction" and self.transaction is None:
            raise ValueError("transaction events must carry a 'transaction' object")
        if self.event_type == "agent_context" and self.agent_context is None:
            raise ValueError("agent_context events must carry an 'agent_context' object")
        return self


class SessionLog(BaseModel):
    model_config = ConfigDict(extra="ignore")

    session_id: str = Field(..., min_length=1, max_length=128)
    principal_id: Optional[str] = Field(None, max_length=128)
    events: list[Event] = Field(..., min_length=1, max_length=MAX_EVENTS_PER_SESSION)

    @field_validator("events")
    @classmethod
    def _sorted(cls, events: list[Event]) -> list[Event]:
        # The spec says the log is time-ordered; we enforce a stable order
        # rather than trusting the client.
        return sorted(events, key=lambda e: e.timestamp)

    @model_validator(mode="after")
    def _consistent_session(self) -> "SessionLog":
        bad = {e.session_id for e in self.events if e.session_id != self.session_id}
        if bad:
            raise ValueError(f"events reference foreign session ids: {sorted(bad)[:3]}")
        if self.principal_id is None:
            for e in self.events:
                if e.principal_id:
                    self.principal_id = e.principal_id
                    break
        return self

    @classmethod
    def from_payload(cls, payload: Any) -> "SessionLog":
        """Accept either ``{"session_id", "events": [...]}`` or a bare list."""
        if isinstance(payload, list):
            if not payload:
                raise ValueError("empty event list")
            sid = payload[0].get("session_id") if isinstance(payload[0], dict) else None
            return cls.model_validate({"session_id": sid, "events": payload})
        return cls.model_validate(payload)
