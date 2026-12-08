"""Small in-memory sliding-window rate limiter.

Adequate for the single backend instance on Render (assumption A9). Replace with a shared store
(e.g. PostgreSQL or Redis) before running more than one instance.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, window: float, now: float) -> deque[float]:
        q = self._hits[key]
        while q and now - q[0] > window:
            q.popleft()
        return q

    def count(self, key: str, window_seconds: float) -> int:
        with self._lock:
            return len(self._prune(key, window_seconds, time.monotonic()))

    def hit(self, key: str, window_seconds: float) -> int:
        with self._lock:
            now = time.monotonic()
            q = self._prune(key, window_seconds, now)
            q.append(now)
            return len(q)

    def allow(self, key: str, limit: int, window_seconds: float) -> bool:
        """Record an attempt and report whether it is within the limit."""
        return self.hit(key, window_seconds) <= limit

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()
