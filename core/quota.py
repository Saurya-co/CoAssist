"""SQLite quota ledger — every provider request, counted and remembered.

Persisted across sessions (M2 principle: quota is the scarce resource):
- request_log: RPM / daily counters, latency history, token usage
- rate_state: what the provider's rate-limit headers told us (self-correction)
- cooldowns: backoff state after 429 / 5xx / auth failures

All methods accept an optional `now` for deterministic tests.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .providers.base import (
    AuthError,
    ProviderError,
    RateLimitError,
    RateInfo,
    RequestTooLargeError,
)

DAY = 86400.0
MINUTE = 60.0


class QuotaLedger:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS request_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider TEXT NOT NULL,
                model TEXT,
                ts REAL NOT NULL,
                status TEXT NOT NULL,          -- 'ok' | '429' | 'auth' | 'error'
                latency_ms REAL,
                ttft_ms REAL,
                prompt_tokens INTEGER,
                completion_tokens INTEGER
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_req ON request_log(provider, ts)"
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rate_state (
                provider TEXT PRIMARY KEY,
                limit_requests INTEGER,
                remaining_requests INTEGER,
                limit_tokens INTEGER,
                remaining_tokens INTEGER,
                reset_at REAL,                 -- when a 'remaining=0' observation expires
                updated_at REAL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cooldowns (
                provider TEXT PRIMARY KEY,
                until_ts REAL NOT NULL,
                reason TEXT
            )
            """
        )
        self._conn.commit()

    # ------------------------------------------------------------- recording

    def record(
        self,
        provider: str,
        model: str | None,
        status: str,
        latency_ms: float | None = None,
        ttft_ms: float | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        now: float | None = None,
    ) -> None:
        self._conn.execute(
            "INSERT INTO request_log(provider, model, ts, status, latency_ms,"
            " ttft_ms, prompt_tokens, completion_tokens) VALUES(?,?,?,?,?,?,?,?)",
            (
                provider,
                model,
                now if now is not None else time.time(),
                status,
                latency_ms,
                ttft_ms,
                prompt_tokens,
                completion_tokens,
            ),
        )
        self._conn.commit()

    def record_outcome(
        self, provider: str, model: str | None, exc: Exception, now: float | None = None
    ) -> None:
        status = (
            "429"
            if isinstance(exc, RateLimitError)
            else "auth"
            if isinstance(exc, AuthError)
            else "413"
            if isinstance(exc, RequestTooLargeError)
            else "error"
        )
        self.record(provider, model, status, now=now)

    def update_rate_state(
        self, provider: str, info: RateInfo | None, now: float | None = None
    ) -> None:
        if info is None:
            return
        now = now if now is not None else time.time()
        reset_at = None
        if info.remaining_requests == 0:
            reset_at = now + (info.retry_after or MINUTE)
        elif info.remaining_tokens == 0:
            # Input-token window is the one that actually bites (Groq's
            # 7000 ITPM) — when the header says zero, stop trying for a
            # minute rather than rediscovering it through 429s.
            reset_at = now + (info.retry_after or MINUTE)
        self._conn.execute(
            """
            INSERT INTO rate_state(provider, limit_requests, remaining_requests,
                limit_tokens, remaining_tokens, reset_at, updated_at)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(provider) DO UPDATE SET
                limit_requests=excluded.limit_requests,
                remaining_requests=excluded.remaining_requests,
                limit_tokens=excluded.limit_tokens,
                remaining_tokens=excluded.remaining_tokens,
                reset_at=excluded.reset_at,
                updated_at=excluded.updated_at
            """,
            (
                provider,
                info.limit_requests,
                info.remaining_requests,
                info.limit_tokens,
                info.remaining_tokens,
                reset_at,
                now,
            ),
        )
        self._conn.commit()

    # ------------------------------------------------------------- counters

    def rpm(self, provider: str, now: float | None = None) -> int:
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT COUNT(*) FROM request_log WHERE provider=? AND ts>?",
            (provider, now - MINUTE),
        ).fetchone()
        return int(row[0])

    def daily(self, provider: str, now: float | None = None) -> int:
        """Requests in the rolling last 24h."""
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT COUNT(*) FROM request_log WHERE provider=? AND ts>?",
            (provider, now - DAY),
        ).fetchone()
        return int(row[0])

    def avg_ttft(
        self, provider: str, window: int = 20, now: float | None = None
    ) -> float | None:
        """Average time-to-first-token over the last `window` successful calls."""
        now = now if now is not None else time.time()
        rows = self._conn.execute(
            "SELECT ttft_ms FROM request_log WHERE provider=? AND status='ok'"
            " AND ttft_ms IS NOT NULL AND ts>? ORDER BY id DESC LIMIT ?",
            (provider, now - DAY, window),
        ).fetchall()
        if not rows:
            return None
        return sum(r[0] for r in rows) / len(rows)

    def tokens_in_minute(self, provider: str, now: float | None = None) -> int:
        """Input tokens we have already sent in the last rolling minute."""
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT COALESCE(SUM(prompt_tokens),0) FROM request_log"
            " WHERE provider=? AND status='ok' AND ts>?",
            (provider, now - MINUTE),
        ).fetchone()
        return int(row[0])

    def rate_tokens_remaining(self, provider: str, now: float | None = None) -> int | None:
        """Provider-reported input tokens left in the current window."""
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT remaining_tokens, reset_at FROM rate_state WHERE provider=?",
            (provider,),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        if row[0] <= 0 and row[1] is not None and now >= row[1]:
            return None  # window presumed reset — attempt again
        return int(row[0])

    def rate_remaining(self, provider: str, now: float | None = None) -> int | None:
        """Provider-reported remaining requests; None if unknown/stale-expired."""
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT remaining_requests, reset_at FROM rate_state WHERE provider=?",
            (provider,),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        if row[0] <= 0 and row[1] is not None and now >= row[1]:
            return None  # window presumed reset — attempt again
        return int(row[0])

    def rate_fraction(self, provider: str, now: float | None = None) -> float | None:
        """Provider-reported remaining/limit from headers; None if unknown."""
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT remaining_requests, limit_requests, reset_at FROM rate_state"
            " WHERE provider=?",
            (provider,),
        ).fetchone()
        if row is None or row[0] is None or not row[1]:
            return None
        if row[0] <= 0 and row[2] is not None and now >= row[2]:
            return None
        return max(0.0, row[0] / row[1])

    # ---------------------------------------------------------- health/cooldown

    def quota_health(
        self,
        provider: str,
        rpm_limit: int | None,
        daily_limit: int | None,
        now: float | None = None,
        margin: float = 0.9,
        tokens_per_minute: int | None = None,
    ) -> float:
        """Fraction of quota left in [0, 1]: min(RPM, daily, TIPM, headers)."""
        now = now if now is not None else time.time()
        health = 1.0
        if rpm_limit:
            used = self.rpm(provider, now)
            health = min(health, max(0.0, 1.0 - used / max(1.0, rpm_limit * margin)))
        if daily_limit:
            used = self.daily(provider, now)
            health = min(health, max(0.0, 1.0 - used / max(1.0, daily_limit)))
        if tokens_per_minute:
            used = self.tokens_in_minute(provider, now)
            health = min(
                health, max(0.0, 1.0 - used / max(1.0, tokens_per_minute * margin))
            )
        fraction = self.rate_fraction(provider, now)
        if fraction is not None:
            health = min(health, fraction)
        return health

    def has_quota(
        self,
        provider: str,
        rpm_limit: int | None,
        daily_limit: int | None,
        now: float | None = None,
        margin: float = 0.9,
        tokens_per_minute: int | None = None,
        estimated_tokens: int = 0,
    ) -> bool:
        """Would a request of `estimated_tokens` input tokens still fit?

        The input-token check is the one that catches Groq's ITPM ceiling
        *before* dispatch: a large tool-carrying turn that would 429 gets held
        back (or never selected) instead of burning the provider's window.
        """
        now = now if now is not None else time.time()
        if rpm_limit and self.rpm(provider, now) >= rpm_limit * margin:
            return False
        if daily_limit and self.daily(provider, now) >= daily_limit:
            return False
        if tokens_per_minute and estimated_tokens > 0:
            if self.tokens_in_minute(provider, now) + estimated_tokens > (
                tokens_per_minute * margin
            ):
                return False
        remaining = self.rate_remaining(provider, now)
        if remaining is not None and remaining <= 0:
            return False
        token_remaining = self.rate_tokens_remaining(provider, now)
        if token_remaining is not None and estimated_tokens > 0:
            if estimated_tokens > token_remaining:
                return False
        elif token_remaining is not None and token_remaining <= 0:
            return False
        return True

    def set_cooldown(
        self, provider: str, seconds: float, reason: str = "", now: float | None = None
    ) -> None:
        now = now if now is not None else time.time()
        self._conn.execute(
            """
            INSERT INTO cooldowns(provider, until_ts, reason) VALUES(?,?,?)
            ON CONFLICT(provider) DO UPDATE SET
                until_ts=MAX(until_ts, excluded.until_ts),
                reason=excluded.reason
            """,
            (provider, now + seconds, reason),
        )
        self._conn.commit()

    def cooldown_remaining(self, provider: str, now: float | None = None) -> float:
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT until_ts FROM cooldowns WHERE provider=?", (provider,)
        ).fetchone()
        if row is None:
            return 0.0
        return max(0.0, row[0] - now)

    def is_cooling(self, provider: str, now: float | None = None) -> bool:
        return self.cooldown_remaining(provider, now) > 0

    def report_failure(
        self, provider: str, exc: Exception, cfg, now: float | None = None
    ) -> None:
        """Map an error to a cooldown (self-correction from real responses)."""
        if isinstance(exc, RequestTooLargeError):
            # Our request was too big, not the provider's fault — cooling it
            # down would take a healthy provider out of rotation for everyone.
            return
        if isinstance(exc, RateLimitError):
            seconds = exc.retry_after or cfg.cooldown_429
        elif isinstance(exc, AuthError):
            seconds = cfg.cooldown_auth
        else:
            seconds = cfg.cooldown_5xx
        self.set_cooldown(provider, seconds, type(exc).__name__, now)

    # ----------------------------------------------------------------- stats

    def session_stats(self, since: float) -> dict[str, dict]:
        """Aggregates per provider for /cost: requests, tokens, latency."""
        rows = self._conn.execute(
            """
            SELECT provider, status, COUNT(*),
                   COALESCE(SUM(prompt_tokens),0), COALESCE(SUM(completion_tokens),0),
                   AVG(ttft_ms)
            FROM request_log WHERE ts>=? GROUP BY provider, status
            """,
            (since,),
        ).fetchall()
        out: dict[str, dict] = {}
        for provider, status, n, ptok, ctok, ttft in rows:
            d = out.setdefault(
                provider,
                {"ok": 0, "failed": 0, "requests": 0, "prompt_tokens": 0,
                 "completion_tokens": 0, "ttft_sum": 0.0, "ttft_n": 0},
            )
            d["requests"] += n
            if status == "ok":
                d["ok"] += n
            else:
                d["failed"] += n
            d["prompt_tokens"] += ptok
            d["completion_tokens"] += ctok
            if ttft is not None:
                d["ttft_sum"] += ttft * n
                d["ttft_n"] += n
        return out

    def close(self) -> None:
        self._conn.close()
