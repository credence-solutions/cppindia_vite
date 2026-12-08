from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.rate_limit import rate_limit
from src.database import get_db
from src.email.sender import EmailSender, get_email_sender
from src.tokens.models import EmailToken, TokenPurpose
from src.tokens.service import use_token

Verifier = Callable[[AsyncSession, EmailSender, EmailToken, bool], Awaitable[dict]]
_verifiers: dict[TokenPurpose, Verifier] = {}


def register_verifier(purpose: TokenPurpose, fn: Verifier) -> None:
    _verifiers[purpose] = fn


router = APIRouter(
    prefix="/api/v1/public", tags=["public-verify"], dependencies=[Depends(rate_limit("token_endpoints"))]
)


class VerifyIn(BaseModel):
    token: str


@router.post("/verify")
async def verify(
    body: VerifyIn,
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    token, first_use = await use_token(db, body.token, purposes=set(_verifiers))
    return await _verifiers[token.purpose](db, sender, token, first_use)
