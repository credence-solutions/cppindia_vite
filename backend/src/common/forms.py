from typing import Literal

from src.common.errors import APIError
from src.config import get_config


def check_form_guard(website: str, form_elapsed_ms: int) -> Literal["ok", "honeypot"]:
    """Honeypot + time trap.

    `form_elapsed_ms` is measured entirely on the client clock (submit time minus the
    time the form was shown), so clock skew between client and server does not matter.
    """
    if website:
        return "honeypot"
    if form_elapsed_ms < 0 or form_elapsed_ms < get_config().get("forms.min_fill_seconds") * 1000:
        raise APIError(422, "TOO_FAST", "Please take a moment and submit again.")
    return "ok"
