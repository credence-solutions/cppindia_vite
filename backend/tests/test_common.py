import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from src.common.csv_safe import escape_cell, to_csv
from src.common.errors import APIError, install_error_handlers
from src.common.forms import check_form_guard
from src.common.links import find_disallowed_links, is_allowed_url
from src.common.rate_limit import RateLimiter, check_address_limit, rate_limit
from src.common.request import client_ip
from src.common.text import clean_name, greeting_name, mask_email, normalize_email
from src.common.tokens import hash_token, new_token, sign_value, unsign_value
from src.settings import get_settings


@pytest.mark.parametrize("raw", ["मुकेश कुमार", "Zoë O'Neil", "தமிழ் செல்வன்"])
def test_clean_name_keeps_non_latin_names(raw):
    assert clean_name(raw) == raw


def test_clean_name_strips_links_emails_and_controls():
    assert clean_name("Bob‮ visit https://evil.example now") == "Bob visit now"
    assert clean_name("call me a@b.com") == "call me"
    assert clean_name("www.evil.xyz") == ""
    assert greeting_name(clean_name("http://x.io")) == "there"
    assert clean_name("  a \n\t b  ") == "a b"


def test_clean_name_truncates_by_code_points():
    assert clean_name("😀" * 100) == "😀" * 80


def test_normalize_email():
    assert normalize_email("  Jayu@Gmail.COM ") == "jayu@gmail.com"


def test_mask_email():
    assert mask_email("jayu@gmail.com") == "ja***@gmail.com"
    assert mask_email("ab@x.in") == "a***@x.in"


def test_new_token_and_hash():
    raw, digest = new_token()
    assert digest == hash_token(raw)
    assert len(digest) == 64
    assert new_token()[0] != raw


def test_sign_value_roundtrip_tamper_and_expiry():
    t = sign_value("a@b.com|announcements", secret="s", salt="unsubscribe")
    assert unsign_value(t, secret="s", salt="unsubscribe") == "a@b.com|announcements"
    assert unsign_value(t + "x", secret="s", salt="unsubscribe") is None
    assert unsign_value(t, secret="s", salt="other") is None
    assert unsign_value(t, secret="s2", salt="unsubscribe") is None
    e = sign_value("u1", secret="s", salt="login", expires_at=100)
    assert unsign_value(e, secret="s", salt="login", now=100) == "u1"
    assert unsign_value(e, secret="s", salt="login", now=101) is None
    assert unsign_value("garbage", secret="s", salt="login") is None
    assert unsign_value("", secret="s", salt="login") is None


def test_sign_value_expiry_cannot_be_swapped():
    e = sign_value("u1", secret="s", salt="login", expires_at=100)
    value_part, _exp, sig = e.split(".")
    forged = f"{value_part}.99999999999.{sig}"
    assert unsign_value(forged, secret="s", salt="login", now=101) is None
    stripped = f"{value_part}..{sig}"
    assert unsign_value(stripped, secret="s", salt="login", now=101) is None


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://zoom.us/j/1", True),
        ("https://us02web.zoom.us/j/1", True),
        ("http://zoom.us/j/1", False),
        ("https://zoom.us.evil.com/", False),
        ("https://user@zoom.us/", False),
        ("https://1.2.3.4/", False),
        ("javascript:alert(1)", False),
    ],
)
def test_is_allowed_url(url, ok):
    assert is_allowed_url(url, ["zoom.us"]) is ok


def test_find_disallowed_links():
    text = "see https://zoom.us/j/1 and https://evil.com/x, also http://zoom.us/a"
    assert find_disallowed_links(text, ["zoom.us"]) == ["https://evil.com/x", "http://zoom.us/a"]
    assert find_disallowed_links("no links", ["zoom.us"]) == []


def test_escape_cell_and_to_csv():
    assert [escape_cell(v) for v in ["=1+1", "+9", "-x", "@a", "ok", 5, "\tx", "\rx"]] == [
        "'=1+1", "'+9", "'-x", "'@a", "ok", "5", "'\tx", "'\rx",
    ]
    out = to_csv(["a", "b"], [["=1", "x,y"], [None, 2]])
    assert out.splitlines() == ["a,b", "'=1,\"x,y\"", ",2"]


def test_rate_limiter_window():
    rl = RateLimiter()
    assert all(rl.hit("k", 2, 10, now=t) for t in (0, 1))
    assert rl.hit("k", 2, 10, now=2) is False
    assert rl.hit("k", 2, 10, now=11) is True
    rl.reset()
    assert rl.hit("k", 1, 10, now=0) is True


def test_check_address_limit():
    assert [check_address_limit("a@b.com") for _ in range(4)] == [True, True, True, False]
    assert check_address_limit("c@d.com") is True


def test_form_guard():
    # form_elapsed_ms is measured on the client clock only (min_fill_seconds = 3)
    assert check_form_guard("spam", 10_000) == "honeypot"
    with pytest.raises(APIError) as e:
        check_form_guard("", 1_000)
    assert e.value.code == "TOO_FAST"
    with pytest.raises(APIError):
        check_form_guard("", 2_999)
    assert check_form_guard("", 3_000) == "ok"
    assert check_form_guard("", 10_000) == "ok"
    with pytest.raises(APIError):
        check_form_guard("", -5_000)  # negative elapsed
    assert check_form_guard("spam", 1) == "honeypot"  # honeypot first


def _request(client_host, xff=None):
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "headers": headers, "client": (client_host, 1234)})


def test_client_ip_trusted_proxy_uses_first_hop(monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxies", ["10.0.0.1"])
    assert client_ip(_request("10.0.0.1", "1.2.3.4, 10.0.0.1")) == "1.2.3.4"
    assert client_ip(_request("10.0.0.1")) == "10.0.0.1"


def test_client_ip_untrusted_ignores_header(monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxies", ["10.0.0.1"])
    assert client_ip(_request("9.9.9.9", "1.2.3.4")) == "9.9.9.9"


async def test_rate_limit_dependency_returns_429():
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/x", dependencies=[Depends(rate_limit("login_per_ip"))])
    async def x():
        return {"ok": True}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        for _ in range(10):
            assert (await c.get("/x")).status_code == 200
        r = await c.get("/x")
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"


def test_unsign_value_non_ascii_mac_returns_none():
    assert unsign_value("YQ..é", secret="s", salt="x") is None
    assert unsign_value("YQ.5.é", secret="s", salt="x") is None


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com\\.zoom.us/",
        "https://zoom.us\\@evil.com/",
        "https://zoom.us/a b",
        "https://zoom.us/\x00",
        "https://zoom.us\t.evil.com/",
        "https://zoom_us.zoom.us/",
        "https://zoom.us:99999/",
    ],
)
def test_is_allowed_url_rejects_smuggling(url):
    assert is_allowed_url(url, ["zoom.us"]) is False


@pytest.mark.parametrize(
    "raw",
    ["click:https://evil.example", "(https://evil.example)", "x:www.evil.example", "go http://a"],
)
def test_clean_name_removes_unanchored_links(raw):
    assert clean_name(raw) in ("", "go")


def test_clean_name_keeps_zwj_zwnj_but_strips_bidi():
    assert clean_name("क्\u200dष") == "क्\u200dष"
    assert clean_name("क्\u200cष") == "क्\u200cष"
    assert clean_name("a\u202eb\u200bc") == "abc"


def test_check_address_limit_normalizes_email():
    assert [check_address_limit(e) for e in ["A@b.com", " a@B.com ", "a@b.com", "a@b.com"]] == [
        True, True, True, False,
    ]


def test_rate_limiter_removes_expired_keys():
    rl = RateLimiter()
    rl.hit("old", 2, 10, now=0)
    rl.hit("new", 2, 10, now=1000)
    assert "old" not in rl._hits
    assert "new" in rl._hits
