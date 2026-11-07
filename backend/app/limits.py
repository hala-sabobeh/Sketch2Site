from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class SlidingWindow:
    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self.calls = 0

    def allow(self, key: str, limit: int, window_s: float) -> bool:
        now = time.monotonic()
        self.calls += 1
        if self.calls % 1000 == 0:
            self._forget_old(now, window_s)
        hits = self.hits[key]
        while hits and now - hits[0] >= window_s:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True

    def _forget_old(self, now: float, window_s: float) -> None:
        for key in [k for k, hits in self.hits.items() if not hits or now - hits[-1] >= window_s]:
            del self.hits[key]

    def reset(self) -> None:
        self.hits.clear()


limiter = SlidingWindow()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def enforce(key: str, limit: int, window_s: float, message: str) -> None:
    if not limiter.allow(key, limit, window_s):
        raise HTTPException(429, message, headers={"Retry-After": str(int(window_s))})
