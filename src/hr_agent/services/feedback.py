"""Human feedback on assistant replies (thumbs up / down), stored as JSON lines.

The file sits next to the audit log in ``data/runtime/human_feedback.jsonl`` and feeds the
human-evaluation part of the evaluation report (``eval/run_eval.py``).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()


class FeedbackStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def append(self, entry: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(entry, ensure_ascii=False)
        with _LOCK, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def read(self, limit: int | None = None) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        for raw in self.path.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(raw)
            except ValueError:
                continue
            if isinstance(item, dict) and item.get("rating") in ("up", "down"):
                out.append(item)
        return out[-limit:] if limit else out

    def summary(self) -> dict[str, Any]:
        items = self.read()
        up = sum(1 for i in items if i["rating"] == "up")
        down = len(items) - up
        by_role: dict[str, dict[str, int]] = {}
        for i in items:
            r = by_role.setdefault(str(i.get("role") or "unknown"), {"up": 0, "down": 0})
            r[i["rating"]] += 1
        return {"total": len(items), "up": up, "down": down,
                "approval_rate": round(up / len(items), 3) if items else None, "by_role": by_role}
