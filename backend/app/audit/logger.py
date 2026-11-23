"""Append-only, hash-chained audit log (JSON lines).

Each record carries ``prev_hash`` and its own ``hash`` = sha256(prev_hash ||
canonical record), so any edit or deletion breaks the chain and is detected by
``verify_chain``.  Raw event content is not stored - only a digest of the
scored input - keeping behavioural telemetry out of long-lived logs.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Iterator, Optional

from ..mandates.crypto import canonical_json, sha256_hex

GENESIS = "0" * 64


class AuditLog:
    def __init__(self, path: Optional[Path]):
        self.path = path
        self._lock = threading.Lock()
        self._last = GENESIS
        self._memory: list[dict] = []
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                for rec in self._read():
                    self._last = rec.get("hash", self._last)

    def _read(self) -> Iterator[dict]:
        if self.path is None or not self.path.exists():
            return iter(self._memory)
        def gen():
            with open(self.path, encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        yield json.loads(line)
        return gen()

    def append(self, record: dict) -> dict:
        with self._lock:
            body = dict(record)
            body["prev_hash"] = self._last
            h = sha256_hex(self._last.encode() + canonical_json(body))
            body["hash"] = h
            self._last = h
            if self.path is None:
                self._memory.append(body)
            else:
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(body, separators=(",", ":")) + "\n")
            return body

    def tail(self, n: int = 50) -> list[dict]:
        recs = list(self._read())
        return recs[-n:]

    def verify_chain(self) -> tuple[bool, int]:
        prev = GENESIS
        n = 0
        for rec in self._read():
            body = {k: v for k, v in rec.items() if k != "hash"}
            if body.get("prev_hash") != prev:
                return False, n
            h = sha256_hex(prev.encode() + canonical_json(body))
            if h != rec.get("hash"):
                return False, n
            prev = h
            n += 1
        return True, n
