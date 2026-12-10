"""Count requests per key so one person cannot guess passwords or spend the AI budget.

The counters live in memory, so they reset when the server restarts and each
server process keeps its own count. That is enough for a single-process app.
"""

from collections import deque
from threading import Lock
from time import monotonic


class RateLimiter:
    """Allow at most `limit` requests for a key inside a rolling time window."""

    MAX_KEYS = 10000

    def __init__(self, limit, window_seconds, clock=monotonic):
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits = {}
        self._lock = Lock()

    def allow(self, key):
        now = self._clock()
        with self._lock:
            if len(self._hits) > self.MAX_KEYS:
                # Forget keys past their window so memory stays bounded.
                self._hits = {
                    k: hits for k, hits in self._hits.items()
                    if hits and now - hits[-1] < self.window_seconds
                }
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window_seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def reset(self):
        with self._lock:
            self._hits.clear()


login_ip_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
login_email_limiter = RateLimiter(limit=5, window_seconds=15 * 60)
login_user_limiter = RateLimiter(limit=5, window_seconds=15 * 60)
ai_limiter = RateLimiter(limit=60, window_seconds=60 * 60)
