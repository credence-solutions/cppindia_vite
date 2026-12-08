import time
from collections import deque
from collections.abc import Callable

from fastapi import Request

from src.common.errors import APIError
from src.common.request import client_ip
from src.config import get_config


class RateLimiter:
    """In-process sliding-window limiter. True = allowed."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str, limit: int, window_seconds: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self._hits.setdefault(key, deque())
        while q and q[0] <= now - window_seconds:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True

    def reset(self) -> None:
        self._hits.clear()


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
    return limiter.hit(f"{rule}:{email}", limit, window)
