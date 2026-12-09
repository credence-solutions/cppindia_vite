from typing import Literal

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator

from src.cfp.models import ProposalFormat, ProposalLevel
from src.cfp.topics import TOPICS
from src.common.text import clean_name, has_link, normalize_email


class ProposalIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    title: str = Field(min_length=1, max_length=150)
    abstract: str = Field(min_length=1, max_length=2000)
    format: ProposalFormat
    level: ProposalLevel
    bio: str = Field(min_length=1, max_length=1000)
    co_speakers: str | None = Field(default=None, max_length=200)
    previous_talks_url: HttpUrl | None = None
    topics: list[str] = Field(default_factory=list, max_length=5)
    coc_accepted: Literal[True]
    recording_consent: bool
    announcements_opt_in: bool = False
    website: str = ""
    form_elapsed_ms: int  # client-measured time from showing the form to submit

    @field_validator("name", "title", "abstract", "bio", "co_speakers", mode="before")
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

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        # The title is quoted in proposal emails, so it must not carry links.
        if has_link(v):
            raise ValueError("Please remove links from the title.")
        return v

    @field_validator("co_speakers")
    @classmethod
    def _co(cls, v: str | None) -> str | None:
        return v or None

    @field_validator("previous_talks_url", mode="before")
    @classmethod
    def _blank_url(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None
            if len(v) > 300:
                raise ValueError("Link is too long.")
        return v

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        if any(t not in TOPICS for t in v):
            raise ValueError("Unknown topic.")
        return list(dict.fromkeys(v))
