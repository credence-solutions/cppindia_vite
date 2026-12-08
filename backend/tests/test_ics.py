from datetime import datetime, timezone

from src.events.models import Event
from src.events.service import format_ist
from src.registrations.ics import build_ics


def _event(**over):
    base = dict(
        id="e1",
        title="A, B; C",
        starts_at=datetime(2027, 1, 14, 13, 30, tzinfo=timezone.utc),
        ends_at=datetime(2027, 1, 14, 15, 0, tzinfo=timezone.utc),
        location_text="Online",
    )
    base.update(over)
    return Event(**base)


def test_ics_escaping_and_utc():
    text = build_ics(_event(), "abc@cppindia.co.in").decode()
    assert "SUMMARY:A\\, B\\; C\r\n" in text
    assert "DTSTART:20270114T133000Z\r\n" in text
    assert "DTEND:20270114T150000Z\r\n" in text
    assert "UID:abc@cppindia.co.in\r\n" in text
    assert "DTSTAMP:" in text and "LOCATION:Online\r\n" in text
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "URL" not in text
    assert "\n" not in text.replace("\r\n", "")


def test_ics_newline_and_backslash_escaped():
    text = build_ics(_event(title="x\\y\nz"), "u").decode()
    assert "SUMMARY:x\\\\y\\nz\r\n" in text


def test_ics_folds_at_75_octets():
    text = build_ics(_event(title="é" * 100), "u").decode()
    raw = text.encode()
    for line in raw.split(b"\r\n"):
        assert len(line) <= 75
    unfolded = text.replace("\r\n ", "")
    assert "SUMMARY:" + "é" * 100 in unfolded


def test_format_ist():
    assert format_ist(datetime(2027, 1, 14, 13, 30, tzinfo=timezone.utc)) == "Thu, 14 Jan 2027, 7:00 PM IST"
    assert format_ist(datetime(2027, 1, 14, 18, 30, tzinfo=timezone.utc)) == "Fri, 15 Jan 2027, 12:00 AM IST"
