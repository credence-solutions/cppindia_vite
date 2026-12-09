from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.cfp.schemas import ProposalIn
from src.cfp.service import list_open_calls, submit_proposal, withdraw_proposal
from src.common.forms import check_form_guard
from src.common.rate_limit import rate_limit
from src.common.request import client_ip
from src.database import get_db
from src.email.sender import EmailSender, get_email_sender

router = APIRouter(prefix="/api/v1/public", tags=["public-cfp"])


class WithdrawIn(BaseModel):
    token: str


@router.get("/cfp")
async def open_calls(db: AsyncSession = Depends(get_db)):
    return [
        {"slug": c.slug, "title": c.title, "closes_at": c.closes_at}
        for c in await list_open_calls(db)
    ]


@router.post("/cfp/{slug}/proposals", status_code=202, dependencies=[Depends(rate_limit("form_submit"))])
async def create_proposal(
    slug: str,
    body: ProposalIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    if check_form_guard(body.website, body.form_elapsed_ms) == "ok":
        await submit_proposal(db, sender, slug, body, client_ip(request))
    return JSONResponse({"status": "check_email"}, status_code=202)


@router.post("/proposals/withdraw", dependencies=[Depends(rate_limit("token_endpoints"))])
async def withdraw(body: WithdrawIn, db: AsyncSession = Depends(get_db)):
    return await withdraw_proposal(db, body.token)
