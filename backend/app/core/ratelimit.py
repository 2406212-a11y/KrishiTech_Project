"""Small in-memory sliding-window rate limiter.

Adequate for the single backend instance on Render (assumption A9). Replace with a shared store
(e.g. PostgreSQL or Redis) before running more than one instance.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque


class SlidingWindowLimiter:
    """Thread-safe, bounded in-memory sliding-window rate limiter with expired-key cleanup."""

    def __init__(self, max_keys: int = 10_000) -> None:
        self._max_keys = max(1, max_keys)
        self._hits: OrderedDict[str, tuple[deque[float], float]] = OrderedDict()
        self._lock = threading.Lock()
        self._ops = 0

    @staticmethod
    def _prune_queue(q: deque[float], window: float, now: float) -> None:
        while q and now - q[0] > window:
            q.popleft()

    def _sweep_expired(self, now: float) -> None:
        expired = [k for k, (q, win) in self._hits.items() if not q or now - q[-1] > win]
        for k in expired:
            del self._hits[k]

    def _prune(self, key: str, window: float, now: float) -> deque[float] | None:
        entry = self._hits.get(key)
        if entry is None:
            return None
        q, _ = entry
        self._prune_queue(q, window, now)
        if not q:
            del self._hits[key]
            return None
        return q

    def count(self, key: str, window_seconds: float) -> int:
        with self._lock:
            q = self._prune(key, window_seconds, time.monotonic())
            return len(q) if q is not None else 0

    def hit(self, key: str, window_seconds: float) -> int:
        with self._lock:
            now = time.monotonic()
            self._ops += 1
            if self._ops % 256 == 0:
                self._sweep_expired(now)

            entry = self._hits.get(key)
            if entry is not None:
                q, prev_win = entry
                self._prune_queue(q, window_seconds, now)
                q.append(now)
                self._hits[key] = (q, max(prev_win, window_seconds))
                self._hits.move_to_end(key)
                return len(q)

            if len(self._hits) >= self._max_keys:
                self._sweep_expired(now)
                while len(self._hits) >= self._max_keys:
                    self._hits.popitem(last=False)

            q = deque([now])
            self._hits[key] = (q, window_seconds)
            return 1

    def allow(self, key: str, limit: int, window_seconds: float) -> bool:
        """Record an attempt and report whether it is within the limit."""
        return self.hit(key, window_seconds) <= limit

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._ops = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._hits)


limiter = SlidingWindowLimiter()
