"""Small in-memory sliding-window rate limiter.

Fine for a single-instance portfolio API. State is per process: with
several replicas each one counts on its own. Use Redis if you scale out.
"""

import time
from collections import deque

from fastapi import Request


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, max_keys: int = 10_000) -> None:
        self.limit = limit
        self.window = window_seconds
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        return hits

    def is_limited(self, key: str) -> bool:
        now = time.monotonic()
        return len(self._prune(key, now)) >= self.limit

    def hit(self, key: str) -> None:
        now = time.monotonic()
        if len(self._hits) >= self.max_keys and key not in self._hits:
            self._evict(now)
        self._prune(key, now).append(now)

    def retry_after(self, key: str) -> int:
        hits = self._hits.get(key)
        if not hits:
            return 0
        return max(1, int(hits[0] + self.window - time.monotonic()) + 1)

    def reset(self, key: str | None = None) -> None:
        if key is None:
            self._hits.clear()
        else:
            self._hits.pop(key, None)

    def _evict(self, now: float) -> None:
        for key in list(self._hits):
            if not self._prune(key, now):
                del self._hits[key]
        if len(self._hits) >= self.max_keys:  # still full: drop the oldest half
            for key in list(self._hits)[: self.max_keys // 2]:
                del self._hits[key]


def client_ip(request: Request) -> str:
    # Uvicorn's proxy-headers support (fastapi run --forwarded-allow-ips) has
    # already put the real client address here when running behind a proxy.
    return request.client.host if request.client else "unknown"
