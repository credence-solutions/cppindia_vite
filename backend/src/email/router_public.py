from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.errors import APIError
from src.common.rate_limit import rate_limit
from src.common.text import mask_email
from src.common.tokens import unsign_value
from src.database import get_db
from src.email.models import ChangedVia
from src.email.service import get_preference, set_preference
from src.settings import get_settings

router = APIRouter(prefix="/api/v1/public", tags=["public-email"])
# The page routes are rate limited per IP; one-click is not, because mail providers
# POST it from shared IPs on behalf of many users (RFC 8058) and it only ever opts out.
_limited = [Depends(rate_limit("token_endpoints"))]


class UnsubscribeIn(BaseModel):
    token: str


def _email_from_token(token: str | None) -> str:
    """The address a valid announcements-unsubscribe token was issued for, else TOKEN_INVALID."""
    value = unsign_value(token, secret=get_settings().unsubscribe_secret, salt="unsubscribe") if token else None
    if value:
        email, _, purpose = value.rpartition("|")
        if email and purpose == "announcements":
            return email
    raise APIError(400, "TOKEN_INVALID", "This link isn't valid.")


@router.get("/unsubscribe", dependencies=_limited)
async def unsubscribe_status(t: str | None = Query(None), db: AsyncSession = Depends(get_db)):
    email = _email_from_token(t)
    pref = await get_preference(db, email)
    subscribed = pref is not None and pref.announcements_opt_in and not pref.suppressed
    return {"masked_email": mask_email(email), "subscribed": subscribed}


@router.post("/unsubscribe", dependencies=_limited)
async def unsubscribe(body: UnsubscribeIn, db: AsyncSession = Depends(get_db)):
    email = _email_from_token(body.token)
    await set_preference(db, email, via=ChangedVia.unsubscribe_link, opt_in=False)
    await db.commit()
    return {"status": "unsubscribed"}


@router.post("/unsubscribe/one-click")
async def unsubscribe_one_click(request: Request, t: str | None = Query(None), db: AsyncSession = Depends(get_db)):
    # RFC 8058: mail clients POST `List-Unsubscribe=One-Click` (form-encoded) with the token in the
    # query string. No body param is declared so FastAPI never parses or rejects the body; any
    # content type, or none, is accepted and discarded.
    await request.body()
    email = _email_from_token(t)
    await set_preference(db, email, via=ChangedVia.one_click, opt_in=False)
    await db.commit()
    return Response(status_code=200)
