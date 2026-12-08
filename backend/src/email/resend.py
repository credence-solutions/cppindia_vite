from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from src.email.models import EmailLog
from src.email.sender import EmailSender

ResendFn = Callable[[AsyncSession, EmailSender, str], Awaitable[EmailLog]]


@dataclass
class Resender:
    template: str
    related_type: str
    permission: str
    fn: ResendFn


_RESENDERS: dict[str, Resender] = {}


def register_resender(template: str, related_type: str, permission: str, fn: ResendFn) -> None:
    _RESENDERS[template] = Resender(template, related_type, permission, fn)


def get_resender(template: str) -> Resender | None:
    return _RESENDERS.get(template)


def unregister_resender(template: str) -> None:
    _RESENDERS.pop(template, None)
