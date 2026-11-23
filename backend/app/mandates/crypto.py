"""Ed25519 signing primitives for mandates and agent proofs.

Design notes
------------
* Payloads are canonicalised from the *validated Pydantic model*, never from
  raw client JSON, so numeric formatting (``80000`` vs ``80000.0``) cannot
  change the signed bytes.
* Every signed object carries a random nonce, so identical business content
  never produces an identical signed payload (AP2 v0.2 warns against
  deterministic signatures over low-entropy content; our nonce addresses that
  concern for Ed25519).
* Private keys never leave the backend.  The runtime issuer key is generated on
  first start under ``backend/secrets`` (git-ignored).  The *dataset* issuer
  key is derived from a published seed so the benchmark is byte-reproducible;
  it is a synthetic test key and must never be used outside the benchmark.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def key_from_seed(label: str) -> Ed25519PrivateKey:
    """Deterministic key for reproducible synthetic datasets only."""
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(label.encode("utf-8")).digest())


def generate_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def public_key_b64(key: Ed25519PrivateKey | Ed25519PublicKey) -> str:
    pub = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    raw = pub.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    return b64u_encode(raw)


def load_public_key(b64: str) -> Ed25519PublicKey:
    return Ed25519PublicKey.from_public_bytes(b64u_decode(b64))


def key_id(public_b64: str) -> str:
    return "ed25519:" + sha256_hex(public_b64.encode("ascii"))[:16]


def sign(key: Ed25519PrivateKey, payload: Any) -> str:
    return b64u_encode(key.sign(canonical_json(payload)))


def verify(public_b64: str, payload: Any, signature_b64: str) -> bool:
    try:
        load_public_key(public_b64).verify(b64u_decode(signature_b64), canonical_json(payload))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def save_private_key(key: Ed25519PrivateKey, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    path.write_bytes(pem)


def load_private_key(path: Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("not an Ed25519 key")
    return key


def load_or_create_private_key(path: Path) -> Ed25519PrivateKey:
    if path.exists():
        return load_private_key(path)
    key = generate_key()
    save_private_key(key, path)
    return key


def hmac_compare(a: str, b: str) -> bool:
    import hmac

    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
