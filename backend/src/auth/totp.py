import io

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


def verify_totp(secret: str, code: str) -> bool:
    code = code.strip()
    if not (code.isascii() and code.isdigit()):
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def qr_svg(uri: str) -> str:
    buf = io.BytesIO()
    segno.make(uri).save(buf, kind="svg", xmldecl=False, scale=4)
    return buf.getvalue().decode()
