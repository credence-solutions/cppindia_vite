from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from src.common.errors import APIError
from src.config import get_config

_hasher = PasswordHasher()


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, pw)
    except (VerificationError, InvalidHashError):
        return False


def validate_password(pw: str) -> None:
    minimum = get_config().get("auth.min_password_length", 12)
    if len(pw) < minimum:
        raise APIError(422, "WEAK_PASSWORD", f"Password must be at least {minimum} characters.")
