import asyncio
import smtplib
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import make_msgid
from typing import Protocol

from src.settings import get_settings

# Bodies are encoded under the SMTP policy (CRLF, 78-char lines). The finished message
# is then serialized without header folding so a long List-Unsubscribe URL is emitted
# verbatim rather than RFC 2047-encoded (mail clients would not recognise it).
_SERIALIZE_POLICY = SMTP.clone(max_line_length=None)


@dataclass
class Attachment:
    filename: str
    content: bytes
    mime_type: str


@dataclass
class OutgoingEmail:
    to: str
    subject: str
    text: str
    html: str
    headers: dict[str, str] = field(default_factory=dict)
    attachments: list[Attachment] = field(default_factory=list)


class EmailSender(Protocol):
    async def deliver(self, msg: OutgoingEmail) -> str:
        """Deliver the message and return the provider message id."""
        ...


class SmtpEmailSender:
    def build_message(self, msg: OutgoingEmail) -> EmailMessage:
        s = get_settings()
        m = EmailMessage(policy=SMTP)
        m["From"] = s.mail_from
        m["Reply-To"] = s.mail_reply_to
        m["To"] = msg.to
        m["Subject"] = msg.subject
        m["Message-ID"] = make_msgid(domain="cppindia.co.in")
        for k, v in msg.headers.items():
            m[k] = v
        m.set_content(msg.text)
        m.add_alternative(msg.html, subtype="html")
        for a in msg.attachments:
            maintype, _, subtype = a.mime_type.partition("/")
            m.add_attachment(a.content, maintype=maintype, subtype=subtype or "octet-stream",
                             filename=a.filename)
        m.policy = _SERIALIZE_POLICY
        return m

    def _send(self, m: EmailMessage) -> None:
        s = get_settings()
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_starttls:
                smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
            smtp.send_message(m)

    async def deliver(self, msg: OutgoingEmail) -> str:
        m = self.build_message(msg)
        await asyncio.to_thread(self._send, m)
        return m["Message-ID"]


class MemoryEmailSender:
    def __init__(self) -> None:
        self.outbox: list[OutgoingEmail] = []
        self.fail_next = False

    async def deliver(self, msg: OutgoingEmail) -> str:
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("simulated delivery failure")
        self.outbox.append(msg)
        return f"<mem-{uuid.uuid4().hex}@cppindia.co.in>"


_sender: EmailSender | None = None


def get_email_sender() -> EmailSender:
    global _sender
    if _sender is None:
        _sender = MemoryEmailSender() if get_settings().email_backend == "memory" else SmtpEmailSender()
    return _sender
