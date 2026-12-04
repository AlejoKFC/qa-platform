"""Limits failed logins, before any password is checked.

Two counters, both over a sliding window:
- per username (analyst and staff counted apart): stops guessing one account's password;
- per client IP: stops trying one password against many accounts.

The username counter does not care whether the account exists, so a lock never reveals which
usernames are real. A successful login clears that username's counter.

State lives in memory: right for the single API process this MVP runs. With several instances it
must move to a shared store (Redis) or to the gateway in front of the API.
"""

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from app.core.config import get_settings


@dataclass(frozen=True)
class ThrottleRules:
    max_failures_per_user: int = 5
    max_failures_per_ip: int = 50
    window_seconds: int = 15 * 60


class TooManyAttempts(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many failed sign-in attempts")
        self.retry_after = retry_after


class LoginThrottle:
    def __init__(
        self, rules: ThrottleRules | None = None, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.rules = rules or ThrottleRules()
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    @staticmethod
    def _user_key(kind: str, username: str) -> str:
        return f"user:{kind}:{username.strip().lower()}"

    @staticmethod
    def _ip_key(ip: str) -> str:
        return f"ip:{ip}"

    def _recent(self, key: str, now: float) -> deque[float]:
        """Failures of `key` still inside the window (older ones are dropped)."""
        failures = self._failures[key]
        while failures and failures[0] <= now - self.rules.window_seconds:
            failures.popleft()
        if not failures:
            del self._failures[key]
            return deque()
        return failures

    def _retry_after(self, failures: deque[float], limit: int, now: float) -> int | None:
        if len(failures) < limit:
            return None
        # The lock ends when the failure that reached the limit leaves the window.
        unlock_at = failures[-limit] + self.rules.window_seconds
        return max(1, math.ceil(unlock_at - now))

    def check(self, kind: str, username: str, ip: str) -> None:
        """Raises TooManyAttempts if this username or this IP is locked right now."""
        with self._lock:
            now = self._clock()
            waits = [
                self._retry_after(
                    self._recent(self._user_key(kind, username), now),
                    self.rules.max_failures_per_user,
                    now,
                ),
                self._retry_after(
                    self._recent(self._ip_key(ip), now), self.rules.max_failures_per_ip, now
                ),
            ]
        locked = [w for w in waits if w is not None]
        if locked:
            raise TooManyAttempts(max(locked))

    def record_failure(self, kind: str, username: str, ip: str) -> None:
        with self._lock:
            now = self._clock()
            self._failures[self._user_key(kind, username)].append(now)
            self._failures[self._ip_key(ip)].append(now)

    def record_success(self, kind: str, username: str) -> None:
        with self._lock:
            self._failures.pop(self._user_key(kind, username), None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


@lru_cache
def get_login_throttle() -> LoginThrottle:
    """One shared instance for the process (a FastAPI dependency, so tests can replace it)."""
    settings = get_settings()
    return LoginThrottle(
        ThrottleRules(
            max_failures_per_user=settings.login_max_failures_per_user,
            max_failures_per_ip=settings.login_max_failures_per_ip,
            window_seconds=settings.login_lock_minutes * 60,
        )
    )
