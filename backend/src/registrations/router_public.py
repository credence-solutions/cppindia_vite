from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.forms import check_form_guard
from src.common.rate_limit import rate_limit
from src.common.request import client_ip
from src.database import get_db
from src.email.sender import EmailSender, get_email_sender
from src.events.schemas import EventRegistrationInfo
from src.registrations.schemas import CancelIn, RegistrationIn
from src.registrations.service import cancel_registration, registration_info, submit_registration

router = APIRouter(prefix="/api/v1/public", tags=["public-registrations"])


@router.get("/events/{event_id}/registration", response_model=EventRegistrationInfo)
async def event_registration(event_id: str, db: AsyncSession = Depends(get_db)):
    return await registration_info(db, event_id)


@router.post(
    "/events/{event_id}/registrations", status_code=202, dependencies=[Depends(rate_limit("form_submit"))]
)
async def create_registration(
    event_id: str,
    body: RegistrationIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    if check_form_guard(body.website, body.form_elapsed_ms) == "ok":
        await submit_registration(db, sender, event_id, body, client_ip(request))
    return JSONResponse({"status": "check_email"}, status_code=202)


@router.post("/registrations/cancel", dependencies=[Depends(rate_limit("token_endpoints"))])
async def cancel(body: CancelIn, db: AsyncSession = Depends(get_db)):
    return await cancel_registration(db, body.token)
