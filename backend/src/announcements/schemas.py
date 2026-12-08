from pydantic import BaseModel, Field, field_validator


def _single_line(v: str | None) -> str | None:
    if v is not None and ("\n" in v or "\r" in v):
        raise ValueError("The subject must be a single line.")
    return v


def _strip(v):
    return v.strip() if isinstance(v, str) else v


class AnnouncementIn(BaseModel):
    subject: str = Field(min_length=1, max_length=120)
    body_text: str = Field(min_length=1, max_length=5000)

    _line = field_validator("subject")(_single_line)
    _strip = field_validator("subject", "body_text", mode="before")(_strip)


class AnnouncementPatch(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=120)
    body_text: str | None = Field(default=None, min_length=1, max_length=5000)

    _line = field_validator("subject")(_single_line)
    _strip = field_validator("subject", "body_text", mode="before")(_strip)


class SendIn(BaseModel):
    confirm: str | None = None
