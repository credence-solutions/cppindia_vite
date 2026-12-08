import time
from typing import Literal

from src.common.errors import APIError
from src.config import get_config


def check_form_guard(
    website: str, form_started_at_ms: int, now_ms: int | None = None
) -> Literal["ok", "honeypot"]:
    if website:
        return "honeypot"
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    elapsed = now_ms - form_started_at_ms
    if elapsed < 0 or elapsed < get_config().get("forms.min_fill_seconds") * 1000:
        raise APIError(422, "TOO_FAST", "Please take a moment and submit again.")
    return "ok"
