from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from src.common.text import clean_name, normalize_email
from src.registrations.models import ExperienceLevel


class RegistrationIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    organisation: str | None = Field(default=None, max_length=120)
    experience_level: ExperienceLevel | None = None
    heard_from: str | None = Field(default=None, max_length=120)
    coc_accepted: Literal[True]
    recording_consent: bool
    announcements_opt_in: bool = False
    website: str = ""
    form_elapsed_ms: int  # client-measured time from showing the form to submit

    @field_validator("name", "organisation", "heard_from", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v):
        return normalize_email(v) if isinstance(v, str) else v

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        cleaned = clean_name(v)
        if not cleaned:
            raise ValueError("Please enter your name.")
        return cleaned

    @field_validator("organisation", "heard_from")
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        return v or None


class CancelIn(BaseModel):
    token: str
