from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class EventRegistrationInfo(BaseModel):
    status: Literal["open", "closed", "full", "not_started"]
    title: str
    starts_at: datetime
    ends_at: datetime
    location_text: str
