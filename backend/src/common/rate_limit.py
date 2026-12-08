import time
from collections import deque
from collections.abc import Callable

from fastapi import Request

from src.common.errors import APIError
from src.common.request import client_ip
from src.common.text import normalize_email
from src.config import get_config


class RateLimiter:
    """In-process sliding-window limiter. True = allowed."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._windows: dict[str, int] = {}
        self._last_sweep: float | None = None

    def hit(self, key: str, limit: int, window_seconds: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        self._sweep(now)
        self._windows[key] = window_seconds
        q = self._hits.setdefault(key, deque())
        while q and q[0] <= now - window_seconds:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True

    def _sweep(self, now: float) -> None:
        """Drop keys whose hits have all expired, at most once a minute, so memory stays bounded."""
        if self._last_sweep is not None and now - self._last_sweep < 60:
            return
        self._last_sweep = now
        for k in [k for k, q in self._hits.items() if not q or q[-1] <= now - self._windows[k]]:
            del self._hits[k]
            del self._windows[k]

    def reset(self) -> None:
        self._hits.clear()
        self._windows.clear()
        self._last_sweep = None


limiter = RateLimiter()


def _rule(rule: str) -> tuple[int, int]:
    cfg = get_config()
    return cfg.get(f"rate_limits.{rule}.limit"), cfg.get(f"rate_limits.{rule}.window_seconds")


def rate_limit(rule: str) -> Callable:
    async def _dep(request: Request) -> None:
        limit, window = _rule(rule)
        if not limiter.hit(f"{rule}:{client_ip(request)}", limit, window):
            raise APIError(429, "RATE_LIMITED", "Too many requests. Please try again later.")

    return _dep


def check_address_limit(email: str) -> bool:
    """False when over the per-address limit; callers skip sending silently."""
    rule = "verify_email_per_address"
    limit, window = _rule(rule)
    return limiter.hit(f"{rule}:{normalize_email(email)}", limit, window)
