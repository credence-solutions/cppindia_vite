from pathlib import Path

import pytest
from sqlalchemy import func, select

from src.common.tokens import sign_value
from src.email.models import ChangedVia, EmailPreference
from src.email.service import get_preference as get_pref
from src.email.service import send_email, set_preference, unsubscribe_token
from src.email.templates import TEMPLATES, add_template_dir
from src.settings import get_settings

FIXTURES = Path(__file__).parent / "fixtures" / "templates"



@pytest.fixture
def test_templates():
    add_template_dir(FIXTURES)
    TEMPLATES["_test_optional"] = "optional"
    yield
    TEMPLATES.pop("_test_optional", None)


BASE = "/api/v1/public/unsubscribe"


async def _count(db) -> int:
    return (await db.execute(select(func.count()).select_from(EmailPreference))).scalar_one()


async def test_get_shows_masked_and_changes_nothing(client, db_session):
    await set_preference(db_session, "jayu@gmail.com", via=ChangedVia.form, opt_in=True)
    r = await client.get(f"{BASE}?t={unsubscribe_token('jayu@gmail.com')}")
    assert r.status_code == 200
    assert r.json() == {"masked_email": "ja***@gmail.com", "subscribed": True}
    pref = await get_pref(db_session, "jayu@gmail.com")
    assert pref.announcements_opt_in is True and pref.changed_via == ChangedVia.form


async def test_get_unknown_address_creates_no_row(client, db_session):
    r = await client.get(f"{BASE}?t={unsubscribe_token('new@x.com')}")
    assert r.status_code == 200 and r.json()["subscribed"] is False
    assert await get_pref(db_session, "new@x.com") is None
    assert await _count(db_session) == 0


async def test_get_not_subscribed_when_suppressed(client, db_session):
    await set_preference(db_session, "s@x.com", via=ChangedVia.form, opt_in=True, suppressed=True)
    r = await client.get(f"{BASE}?t={unsubscribe_token('s@x.com')}")
    assert r.json()["subscribed"] is False


async def test_post_unsubscribes(client, db_session):
    await set_preference(db_session, "jayu@gmail.com", via=ChangedVia.form, opt_in=True)
    r = await client.post(BASE, json={"token": unsubscribe_token("jayu@gmail.com")})
    assert r.status_code == 200 and r.json() == {"status": "unsubscribed"}
    pref = await get_pref(db_session, "jayu@gmail.com")
    assert pref.announcements_opt_in is False and pref.changed_via == ChangedVia.unsubscribe_link


async def test_one_click_accepts_form_encoded_body(client, db_session):
    await set_preference(db_session, "jayu@gmail.com", via=ChangedVia.form, opt_in=True)
    t = unsubscribe_token("jayu@gmail.com")
    r = await client.post(f"/api/v1/public/unsubscribe/one-click?t={t}",
                          content="List-Unsubscribe=One-Click",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200 and r.content == b""
    pref = await get_pref(db_session, "jayu@gmail.com")
    assert pref.announcements_opt_in is False and pref.changed_via == ChangedVia.one_click


async def test_one_click_empty_body(client, db_session):
    await set_preference(db_session, "e@x.com", via=ChangedVia.form, opt_in=True)
    r = await client.post(f"{BASE}/one-click?t={unsubscribe_token('e@x.com')}")
    assert r.status_code == 200 and r.content == b""
    assert (await get_pref(db_session, "e@x.com")).announcements_opt_in is False


async def test_one_click_json_body(client, db_session):
    await set_preference(db_session, "j@x.com", via=ChangedVia.form, opt_in=True)
    r = await client.post(f"{BASE}/one-click?t={unsubscribe_token('j@x.com')}", json={"a": 1})
    assert r.status_code == 200 and r.content == b""
    assert (await get_pref(db_session, "j@x.com")).announcements_opt_in is False


async def test_one_click_bad_token_400(client):
    r = await client.post(f"{BASE}/one-click?t=garbage", content="List-Unsubscribe=One-Click",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"


async def test_unsubscribe_twice_is_harmless(client, db_session):
    t = unsubscribe_token("jayu@gmail.com")
    for _ in range(2):
        r = await client.post(BASE, json={"token": t})
        assert r.status_code == 200
    assert (await get_pref(db_session, "jayu@gmail.com")).announcements_opt_in is False
    assert await _count(db_session) == 1


async def test_unknown_address_gets_row_opted_out(client, db_session):
    assert await get_pref(db_session, "new@x.com") is None
    r = await client.post(BASE, json={"token": unsubscribe_token("new@x.com")})
    assert r.status_code == 200
    assert (await get_pref(db_session, "new@x.com")).announcements_opt_in is False


async def test_tampered_token_400(client):
    t = unsubscribe_token("a@x.com")
    bad = t[:-2] + ("AA" if not t.endswith("AA") else "BB")
    for r in (await client.get(f"{BASE}?t={bad}"), await client.post(BASE, json={"token": bad})):
        assert r.status_code == 400
        assert r.json()["error"]["code"] == "TOKEN_INVALID"
        assert r.json()["error"]["message"] == "This link isn't valid."


async def test_missing_token_400(client):
    for r in (await client.get(BASE), await client.post(f"{BASE}/one-click")):
        assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"


async def test_wrong_purpose_token_400(client, db_session):
    t = sign_value("a@x.com|other", secret=get_settings().unsubscribe_secret, salt="unsubscribe")
    assert (await client.get(f"{BASE}?t={t}")).status_code == 400
    assert (await client.post(BASE, json={"token": t})).status_code == 400
    assert (await client.post(f"{BASE}/one-click?t={t}")).status_code == 400
    assert await _count(db_session) == 0


async def test_unsubscribed_address_skipped_by_send_email(client, db_session, outbox, test_templates):
    await set_preference(db_session, "x@y.com", via=ChangedVia.form, opt_in=True)
    await client.post(BASE, json={"token": unsubscribe_token("x@y.com")})
    await send_email(db_session, outbox, to="x@y.com", template="_test_optional", context={})
    assert outbox.outbox == []


async def test_one_click_is_not_rate_limited_but_page_routes_are(client, db_session):
    tok = unsubscribe_token("bulk@x.in")
    for _ in range(25):  # token_endpoints limit is 20 per window
        r = await client.post(f"{BASE}/one-click?t={tok}", content=b"List-Unsubscribe=One-Click")
        assert r.status_code == 200
    codes = [(await client.get(f"{BASE}?t={tok}")).status_code for _ in range(21)]
    assert codes[:20] == [200] * 20 and codes[20] == 429
