import uuid

from src.auth.models import StaffUser
from src.auth.passwords import hash_password
from src.auth.permissions import Role
from src.auth.totp import encrypt_secret, new_totp_secret
from src.common.text import normalize_email


async def make_staff(
    db,
    role: Role,
    *,
    email: str | None = None,
    password: str = "correct horse battery",
    totp: bool = True,
    active: bool = True,
) -> tuple[StaffUser, str | None]:
    secret = new_totp_secret() if totp else None
    user = StaffUser(
        email=normalize_email(email or f"{role.value}-{uuid.uuid4().hex[:8]}@example.com"),
        name=f"Test {role.value.title()}",
        role=role,
        password_hash=hash_password(password),
        totp_secret=encrypt_secret(secret) if secret else None,
        totp_enabled=totp,
        is_active=active,
        failed_logins=0,
    )
    db.add(user)
    await db.flush()
    return user, secret
