from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["dev", "test", "prod"]
    database_url: str
    session_secret: str
    unsubscribe_secret: str
    totp_encryption_key: str  # Fernet key
    cookie_secure: bool = True
    email_backend: Literal["smtp", "memory"] = "smtp"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = False
    site_base_url: str
    api_base_url: str
    mail_from: str = "CppIndia <noreply@cppindia.co.in>"
    mail_reply_to: str = "info@cppindia.co.in"
    trusted_proxies: list[str] = []

    @model_validator(mode="after")
    def _secure_cookies_in_prod(self) -> "Settings":
        if self.environment == "prod" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true when ENVIRONMENT=prod")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
