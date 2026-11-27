"""Tamper-evident audit log.

Every agent action (tool call, decision, guardrail hit, approval) is appended as a JSON
line whose ``hash`` covers the previous entry's hash, forming a chain. ``verify()`` detects
any edited or deleted line. Arguments are PII-scrubbed before writing. In production the
same events are forwarded to Microsoft Purview / Sentinel.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from ..domain.models import utcnow
from ..observability.logging_setup import get_correlation_id, scrub

_GENESIS = "0" * 64


class AuditLogger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _last_hash(self) -> str:
        if not self.path.exists():
            return _GENESIS
        last = _GENESIS
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    last = json.loads(line)["hash"]
        return last

    def record(self, actor: str, role: str, action: str, outcome: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            entry = {
                "ts": utcnow(),
                "correlation_id": get_correlation_id(),
                "actor": actor,
                "role": role,
                "action": action,
                "outcome": outcome,
                "details": json.loads(scrub(json.dumps(details or {}, default=str))),
                "prev_hash": self._last_hash(),
            }
            entry["hash"] = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
            return entry

    def read(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = [json.loads(ln) for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return lines[-limit:]

    def verify(self) -> tuple[bool, int | None]:
        """Return (ok, index_of_first_bad_entry)."""
        prev = _GENESIS
        for i, entry in enumerate(self.read(limit=10**9)):
            claimed = entry.get("hash")
            body = {k: v for k, v in entry.items() if k != "hash"}
            if body.get("prev_hash") != prev or hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != claimed:
                return False, i
            prev = claimed
        return True, None
