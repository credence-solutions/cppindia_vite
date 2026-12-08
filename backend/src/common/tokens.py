import base64
import binascii
import hashlib
import hmac
import secrets
import time


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _mac(secret: str, salt: str, value: str, expires: str) -> str:
    msg = f"{salt}|{value}|{expires}".encode()
    return _b64(hmac.new(secret.encode(), msg, hashlib.sha256).digest())


def sign_value(value: str, *, secret: str, salt: str, expires_at: int | None = None) -> str:
    """Token is `<b64(value)>.<expires or empty>.<mac>`; the MAC covers salt, value and expiry."""
    exp = "" if expires_at is None else str(expires_at)
    return f"{_b64(value.encode())}.{exp}.{_mac(secret, salt, value, exp)}"


def unsign_value(token: str, *, secret: str, salt: str, now: int | None = None) -> str | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    value_b64, exp, mac = parts
    try:
        value = _unb64(value_b64).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if not hmac.compare_digest(mac.encode(), _mac(secret, salt, value, exp).encode()):
        return None
    if exp:
        try:
            expires_at = int(exp)
        except ValueError:
            return None
        if (time.time() if now is None else now) > expires_at:
            return None
    return value
