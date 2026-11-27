"""Lightweight in-process metrics (counters + latency histograms).

Used for monitoring tool reliability (success / failure per tool), ingestion throughput
and guardrail hits. ``snapshot()`` is exposed through the API ``/metrics`` endpoint and is
persisted to ``runtime/metrics.json``. In production these map 1:1 to OpenTelemetry
instruments (Agent Framework already emits OTel spans when observability is enabled),
so Azure Monitor / Application Insights can scrape them.
"""

from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = defaultdict(int)
        self._latencies: dict[str, list[float]] = defaultdict(list)

    def incr(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[name] += value

    def observe(self, name: str, seconds: float) -> None:
        with self._lock:
            bucket = self._latencies[name]
            bucket.append(seconds)
            if len(bucket) > 1000:
                del bucket[:500]

    @contextmanager
    def timer(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.observe(name, time.perf_counter() - start)

    def snapshot(self) -> dict:
        with self._lock:
            lat = {}
            for k, v in self._latencies.items():
                s = sorted(v)
                lat[k] = {
                    "count": len(s),
                    "p50_ms": round(s[len(s) // 2] * 1000, 2) if s else 0,
                    "p95_ms": round(s[min(len(s) - 1, int(len(s) * 0.95))] * 1000, 2) if s else 0,
                }
            return {"counters": dict(self._counters), "latency": lat}

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._latencies.clear()

    def persist(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.snapshot(), indent=2))


metrics = MetricsRegistry()
