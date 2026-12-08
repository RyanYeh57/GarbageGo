"""Sliding-window request limit kept in memory (one process). Used by /chat to cap Claude spend."""
from collections import deque


class RateLimiter:
    def __init__(self, limit: int, window_s: float = 60.0):
        self.limit = limit
        self.window_s = window_s
        self._calls: deque[float] = deque()

    def allow(self, now: float) -> bool:
        """Record and allow a call if fewer than `limit` happened in the last `window_s` seconds."""
        while self._calls and self._calls[0] <= now - self.window_s:
            self._calls.popleft()
        if len(self._calls) >= self.limit:
            return False
        self._calls.append(now)
        return True
