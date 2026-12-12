"""Count requests per key so one person cannot guess passwords or spend the AI budget.

The counters live in a small SQLite file by default, so a restart does not clear
them and every worker process shares one count. Set `RATE_LIMIT_STORE=memory`
for a quick local run, or when the app runs with `TESTING` turned on. When the
file cannot be used, the limiter falls back to in-memory counts.
"""

import logging
import os
import sqlite3
from collections import deque
from threading import Lock
from time import monotonic, time

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS rate_limit_hits (
    limiter TEXT NOT NULL,
    key TEXT NOT NULL,
    hit_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rate_limit_hits_lookup
    ON rate_limit_hits (limiter, key, hit_at);
CREATE INDEX IF NOT EXISTS ix_rate_limit_hits_prune
    ON rate_limit_hits (limiter, hit_at);
"""

PRUNE_EVERY = 500


class RateLimiter:
    """Allow at most `limit` requests for a key inside a rolling time window."""

    MAX_KEYS = 10000

    def __init__(self, limit, window_seconds, clock=monotonic, name='default'):
        self.limit = limit
        self.window_seconds = window_seconds
        self.name = name
        self._clock = clock
        self._hits = {}
        self._lock = Lock()
        self._db_path = None
        self._calls_since_prune = 0

    def use_memory(self):
        """Keep the count in this process only."""
        self._db_path = None

    def use_sqlite(self, db_path, name=None):
        """Keep the count in a file that every worker and restart shares."""
        if name:
            self.name = name
        if db_path != self._db_path:
            os.makedirs(os.path.dirname(db_path) or '.', exist_ok=True)
            connection = self._connect(db_path)
            try:
                connection.execute('PRAGMA journal_mode=WAL')
                connection.executescript(SCHEMA)
            finally:
                connection.close()
            self._db_path = db_path

    def allow(self, key):
        if self._db_path:
            try:
                return self._allow_sqlite(key)
            except sqlite3.Error as error:
                logger.warning(
                    'Rate limit store failed (%s). Using in-memory counts.', error
                )
        return self._allow_memory(key)

    def reset(self):
        """Forget every count for this limiter. Used by tests and operators."""
        with self._lock:
            self._hits.clear()
        if self._db_path:
            connection = self._connect(self._db_path)
            try:
                connection.execute(
                    'DELETE FROM rate_limit_hits WHERE limiter = ?', (self.name,)
                )
            except sqlite3.Error as error:
                logger.warning('Could not clear the rate limit store: %s', error)
            finally:
                connection.close()

    def _allow_memory(self, key):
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

    def _allow_sqlite(self, key):
        now = time()
        cutoff = now - self.window_seconds
        connection = self._connect(self._db_path)
        try:
            # One writer at a time, so two workers cannot both see room for
            # the last allowed request.
            connection.execute('BEGIN IMMEDIATE')
            connection.execute(
                'DELETE FROM rate_limit_hits '
                'WHERE limiter = ? AND key = ? AND hit_at <= ?',
                (self.name, key, cutoff)
            )
            count = connection.execute(
                'SELECT COUNT(*) FROM rate_limit_hits WHERE limiter = ? AND key = ?',
                (self.name, key)
            ).fetchone()[0]
            allowed = count < self.limit
            if allowed:
                connection.execute(
                    'INSERT INTO rate_limit_hits (limiter, key, hit_at) '
                    'VALUES (?, ?, ?)',
                    (self.name, key, now)
                )
            connection.execute('COMMIT')
        except sqlite3.Error:
            try:
                connection.execute('ROLLBACK')
            except sqlite3.Error:
                pass
            raise
        finally:
            connection.close()

        self._prune(cutoff)
        return allowed

    def _prune(self, cutoff):
        self._calls_since_prune += 1
        if self._calls_since_prune < PRUNE_EVERY:
            return
        self._calls_since_prune = 0
        connection = self._connect(self._db_path)
        try:
            connection.execute(
                'DELETE FROM rate_limit_hits WHERE limiter = ? AND hit_at <= ?',
                (self.name, cutoff)
            )
        except sqlite3.Error as error:
            logger.warning('Could not prune the rate limit store: %s', error)
        finally:
            connection.close()

    @staticmethod
    def _connect(db_path):
        return sqlite3.connect(db_path, timeout=5, isolation_level=None)


login_ip_limiter = RateLimiter(limit=10, window_seconds=15 * 60, name='login_ip')
login_email_limiter = RateLimiter(limit=5, window_seconds=15 * 60, name='login_email')
login_user_limiter = RateLimiter(limit=5, window_seconds=15 * 60, name='login_user')
ai_limiter = RateLimiter(limit=60, window_seconds=60 * 60, name='ai')

_LIMITERS = (
    login_ip_limiter,
    login_email_limiter,
    login_user_limiter,
    ai_limiter,
)


def init_app(app):
    """Choose the store for this app: a shared file, or memory for tests."""
    store = (app.config.get('RATE_LIMIT_STORE') or 'sqlite').lower()
    db_path = app.config.get('RATE_LIMIT_DB_PATH') or os.path.join(
        app.instance_path, 'rate_limits.db'
    )

    for limiter in _LIMITERS:
        if app.config.get('TESTING') or store == 'memory':
            limiter.use_memory()
            continue
        try:
            limiter.use_sqlite(db_path)
        except (sqlite3.Error, OSError) as error:
            logger.warning(
                'Cannot open the rate limit store at %s (%s). '
                'Using in-memory counts.', db_path, error
            )
            limiter.use_memory()
