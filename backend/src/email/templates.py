from pathlib import Path
from typing import Literal

from jinja2 import ChoiceLoader, Environment, FileSystemLoader, StrictUndefined, select_autoescape

TEMPLATES: dict[str, Literal["required", "optional"]] = {
    "staff_invite": "required",
    "password_reset": "required",
    "verify_proposal": "required",
    "proposal_received": "required",
    "proposal_accepted": "required",
    "proposal_rejected": "required",
    "verify_registration": "required",
    "already_registered": "required",
    "registration_confirmed": "required",
    "event_reminder": "required",
    "event_updated": "required",
    "event_cancelled": "required",
    "announcement": "optional",
}
# Staff mail is delivered even to suppressed addresses.
STAFF_TEMPLATES = {"staff_invite", "password_reset"}

_loader = ChoiceLoader([FileSystemLoader(str(Path(__file__).parent / "templates"))])
_env = Environment(
    loader=_loader,
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
)


def add_template_dir(path: str | Path) -> None:
    """Prepend a template directory (used by tests); clears the template cache."""
    _loader.loaders.insert(0, FileSystemLoader(str(path)))
    _env.cache.clear()


def render(template: str, context: dict) -> tuple[str, str, str]:
    """Return (subject, text, html). The subject comes from the .txt template's subject block."""
    txt = _env.get_template(f"{template}.txt")
    ctx = txt.new_context(context)
    subject = "".join(txt.blocks["subject"](ctx))
    subject = " ".join(subject.split())
    text = txt.render(context)
    html = _env.get_template(f"{template}.html").render(context)
    return subject, text, html
