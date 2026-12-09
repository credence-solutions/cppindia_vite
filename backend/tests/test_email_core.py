import asyncio
from pathlib import Path

import pytest

from src.email.models import ChangedVia, EmailStatus, SuppressedReason
from src.email.resend import get_resender, register_resender
from src.email.sender import Attachment, MemoryEmailSender, OutgoingEmail, SmtpEmailSender
from src.email.service import deliver_batches, send_email, set_preference, unsubscribe_token
from src.email.templates import TEMPLATES, add_template_dir, render
from src.common.tokens import unsign_value
from src.settings import get_settings

FIXTURES = Path(__file__).parent / "fixtures" / "templates"


@pytest.fixture
def test_templates():
    add_template_dir(FIXTURES)
    TEMPLATES["_test_optional"] = "optional"
    TEMPLATES["_test_echo"] = "required"
    yield
    TEMPLATES.pop("_test_optional", None)
    TEMPLATES.pop("_test_echo", None)


async def test_required_email_sent_and_logged(db_session, outbox):
    log = await send_email(
        db_session, outbox, to=" A@B.com ", template="password_reset",
        context={"link": "http://localhost:5173/dashboard/reset-password?t=x"},
    )
    assert log.status == EmailStatus.sent and log.email == "a@b.com"
    assert log.provider_message_id
    assert outbox.outbox[0].to == "a@b.com"
    assert "reset-password?t=x" in outbox.outbox[0].text
    assert outbox.outbox[0].subject == "Reset your CppIndia staff password"


async def test_suppressed_address_skipped(db_session, outbox, test_templates):
    await set_preference(db_session, "s@b.com", via=ChangedVia.admin, suppressed=True,
                         reason=SuppressedReason.manual)
    log = await send_email(db_session, outbox, to="S@b.com", template="_test_echo", context={"value": "v"})
    assert log.status == EmailStatus.skipped_suppressed
    assert outbox.outbox == []


async def test_staff_template_ignores_suppression(db_session, outbox):
    await set_preference(db_session, "s@b.com", via=ChangedVia.admin, suppressed=True,
                         reason=SuppressedReason.bounce)
    log = await send_email(db_session, outbox, to="s@b.com", template="staff_invite", context={"link": "x"})
    assert log.status == EmailStatus.sent
    assert len(outbox.outbox) == 1


async def test_optional_template_needs_opt_in_and_gets_headers(db_session, outbox, test_templates):
    log = await send_email(db_session, outbox, to="x@y.com", template="_test_optional", context={})
    assert log.status == EmailStatus.skipped_preference
    assert outbox.outbox == []
    await set_preference(db_session, "x@y.com", via=ChangedVia.form, opt_in=True)
    await send_email(db_session, outbox, to="x@y.com", template="_test_optional", context={})
    h = outbox.outbox[-1].headers
    assert h["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert h["List-Unsubscribe"].startswith("<http://localhost:5173/api/v1/public/unsubscribe/one-click?t=")
    assert "/unsubscribe?t=" in outbox.outbox[-1].text
    assert "/unsubscribe?t=" in outbox.outbox[-1].html


async def test_bypass_preferences_sends_optional(db_session, outbox, test_templates):
    log = await send_email(db_session, outbox, to="n@y.com", template="_test_optional", context={},
                           bypass_preferences=True)
    assert log.status == EmailStatus.sent


async def test_delivery_failure_logged_not_raised(db_session, outbox):
    outbox.fail_next = True
    log = await send_email(db_session, outbox, to="a@b.com", template="password_reset", context={"link": "x"})
    assert log.status == EmailStatus.failed and log.error


async def test_existing_log_row_is_updated(db_session, outbox):
    outbox.fail_next = True
    log = await send_email(db_session, outbox, to="a@b.com", template="password_reset",
                           context={"link": "x"}, related_type="t", related_id="1")
    again = await send_email(db_session, outbox, to="a@b.com", template="password_reset",
                             context={"link": "x"}, log_row=log)
    assert again.id == log.id and again.status == EmailStatus.sent
    assert again.related_id == "1"


async def test_set_preference_upserts(db_session):
    p = await set_preference(db_session, "U@b.com", via=ChangedVia.form, opt_in=True)
    assert p.email == "u@b.com" and p.announcements_opt_in and p.changed_at
    p2 = await set_preference(db_session, "u@b.com", via=ChangedVia.one_click, opt_in=False)
    assert p2.id == p.id and not p2.announcements_opt_in and p2.changed_via == ChangedVia.one_click


def test_unsubscribe_token_roundtrip():
    tok = unsubscribe_token("a@b.com")
    s = get_settings()
    assert unsign_value(tok, secret=s.unsubscribe_secret, salt="unsubscribe") == "a@b.com|announcements"


def test_html_is_autoescaped(test_templates):
    _, _, html = render("_test_echo", {"value": "<script>"})
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_subject_is_single_line(test_templates):
    subject, _, _ = render("_test_echo", {"value": "x"})
    assert "\n" not in subject


def test_undefined_variable_raises():
    from jinja2 import UndefinedError

    with pytest.raises(UndefinedError):
        render("password_reset", {})


async def test_deliver_batches_chunks(monkeypatch):
    sleeps: list[float] = []

    async def fake_sleep(s):
        sleeps.append(s)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    seen: list[int] = []

    async def one(i):
        seen.append(i)

    await deliver_batches([1, 2, 3, 4, 5], one)
    assert seen == [1, 2, 3, 4, 5]
    assert len(sleeps) == 2  # batch size 2 -> 3 chunks -> 2 pauses


def test_resender_registry():
    async def fn(db, sender, related_id):
        raise NotImplementedError

    register_resender("_x", "thing", "perm", fn)
    r = get_resender("_x")
    assert r and r.related_type == "thing" and r.permission == "perm" and r.fn is fn
    assert get_resender("_nope") is None


async def test_memory_sender_records():
    s = MemoryEmailSender()
    mid = await s.deliver(OutgoingEmail("a@b.com", "s", "t", "<p>t</p>", {}, []))
    assert mid and len(s.outbox) == 1


def test_smtp_message_build():
    msg = OutgoingEmail("a@b.com", "Sub", "text", "<p>html</p>", {"X-Y": "z"},
                        [Attachment("a.ics", b"BEGIN", "text/calendar")])
    m = SmtpEmailSender().build_message(msg)
    assert m["From"] == "CppIndia <noreply@cppindia.co.in>"
    assert m["Reply-To"] == "info@cppindia.co.in"
    assert m["To"] == "a@b.com" and m["X-Y"] == "z"
    assert m["Message-ID"].endswith("@cppindia.co.in>")
    assert [p.get_filename() for p in m.iter_attachments()] == ["a.ics"]


def test_list_unsubscribe_headers_emitted_verbatim():
    url = "http://localhost:5173/api/v1/public/unsubscribe/one-click?t=" + "A" * 120 + ".abc_DEF-123"
    msg = OutgoingEmail("a@b.com", "Sub", "text", "<p>html</p>",
                        {"List-Unsubscribe": f"<{url}>",
                         "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}, [])
    raw = SmtpEmailSender().build_message(msg).as_bytes()
    lines = raw.split(b"\r\n") if b"\r\n" in raw else raw.split(b"\n")
    assert f"List-Unsubscribe: <{url}>".encode() in lines
    assert b"List-Unsubscribe-Post: List-Unsubscribe=One-Click" in lines
    assert b"=?utf-8?" not in raw


@pytest.mark.parametrize("to", [
    "a@b.com, c@d.com",
    "a@b.com,c@d.com",
    "a@b.com;c@d.com",
    "a@b.com\r\nBcc: e@f.com",
    "a@b.com\nBcc: e@f.com",
    "Name <a@b.com>",
    "a b@c.com",
    "nope",
    "",
])
async def test_send_email_rejects_anything_but_one_address(db_session, outbox, to):
    log = await send_email(db_session, outbox, to=to, template="password_reset", context={"link": "x"})
    assert log.status == EmailStatus.failed
    assert log.error == "Invalid recipient address."
    assert outbox.outbox == []
    assert "\r" not in log.email and "\n" not in log.email


async def test_render_failure_logged_with_traceback(db_session, outbox, caplog):
    import logging

    caplog.set_level(logging.ERROR, logger="src.email.service")
    log = await send_email(db_session, outbox, to="who@x.in", template="password_reset", context={})
    assert log.status == EmailStatus.failed and log.error
    recs = [r for r in caplog.records if r.name == "src.email.service"]
    assert recs and recs[0].exc_info is not None
    assert "password_reset" in recs[0].getMessage()
    assert all("who@x.in" not in r.getMessage() for r in recs)


class _RaisingSender:
    def __init__(self, exc):
        self.exc = exc

    async def deliver(self, msg):
        raise self.exc


async def test_delivery_error_is_sanitized(db_session):
    log = await send_email(db_session, _RaisingSender(RuntimeError("550 5.1.1 <victim@x.in> unknown user")),
                           to="victim@x.in", template="password_reset", context={"link": "x"})
    assert log.status == EmailStatus.failed
    assert "victim@x.in" not in log.error and "@" not in log.error
    assert log.error.startswith("RuntimeError")


async def test_smtp_error_keeps_class_and_code(db_session):
    import smtplib

    exc = smtplib.SMTPRecipientsRefused({"victim@x.in": (550, b"5.1.1 victim@x.in: no such user")})
    log = await send_email(db_session, _RaisingSender(exc), to="victim@x.in",
                           template="password_reset", context={"link": "x"})
    assert "victim@x.in" not in log.error and "@" not in log.error
    assert log.error.startswith("SMTPRecipientsRefused") and "550" in log.error
    exc2 = smtplib.SMTPDataError(554, b"rejected for bob@evil.example")
    log2 = await send_email(db_session, _RaisingSender(exc2), to="victim@x.in",
                            template="password_reset", context={"link": "x"})
    assert log2.error.startswith("SMTPDataError") and "554" in log2.error and "@" not in log2.error


# Keys whose values come from what a member of the public typed into a form.
USER_SOURCED_KEYS = {"name", "proposal_title"}


def test_user_sourced_keys_registered():
    from src.email.templates import USER_SOURCED_KEYS as registered

    assert USER_SOURCED_KEYS <= registered
EVIL = "Bob https://evil.example www.evil.example bob@evil.example"


def _template_vars(template):
    from jinja2 import meta

    from src.email.templates import _env

    names = set()
    for ext in ("txt", "html"):
        source = _env.loader.get_source(_env, f"{template}.{ext}")[0]
        names |= meta.find_undeclared_variables(_env.parse(source))
    return names | {"unsubscribe_url"}


def test_no_template_lets_user_typed_links_through():
    site = get_settings().site_base_url
    for template in TEMPLATES:
        if template.startswith("_test"):
            continue
        ctx = {}
        for key in _template_vars(template):
            if key in USER_SOURCED_KEYS:
                ctx[key] = EVIL
            elif key.endswith(("link", "_url")):
                ctx[key] = f"{site}/x?t=abc"  # settings-built links are allowed
            elif key == "paragraphs":
                ctx[key] = ["Staff paragraph."]
            else:
                ctx[key] = "Staff text"
        subject, text, html = render(template, ctx)
        for part in (subject, text, html):
            assert "evil.example" not in part, template
        if "name" in ctx:
            assert "Bob" in text, template  # the plain part of the name survives
