import hmac
import io
from datetime import datetime, timezone

import pyotp
import segno
from cryptography.fernet import Fernet

from src.settings import get_settings

ISSUER = "CppIndia"


def new_totp_secret() -> str:
    return pyotp.random_base32()


def _fernet() -> Fernet:
    return Fernet(get_settings().totp_encryption_key.encode())


def encrypt_secret(s: str) -> str:
    return _fernet().encrypt(s.encode()).decode()


def decrypt_secret(s: str) -> str:
    return _fernet().decrypt(s.encode()).decode()


def totp_step(secret: str, code: str, now: datetime | None = None) -> int | None:
    """The time step (within +-1 of now) whose code matches, or None.

    Callers record the accepted step and refuse any step <= the last one, so a code
    cannot be replayed within its validity window.
    """
    code = code.strip()
    if not (code.isascii() and code.isdigit()):
        return None
    totp = pyotp.TOTP(secret)
    current = totp.timecode(now or datetime.now(timezone.utc))
    for step in (current - 1, current, current + 1):
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None


def verify_totp(secret: str, code: str) -> bool:
    return totp_step(secret, code) is not None


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def qr_svg(uri: str) -> str:
    buf = io.BytesIO()
    segno.make(uri).save(buf, kind="svg", xmldecl=False, scale=4)
    return buf.getvalue().decode()
