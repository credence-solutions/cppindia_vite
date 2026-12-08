import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.errors import APIError
from src.common.text import normalize_email
from src.common.tokens import hash_token, new_token
from src.tokens.models import EmailToken, TokenPurpose


async def issue_token(
    db: AsyncSession,
    *,
    purpose: TokenPurpose,
    target_id: uuid.UUID,
    email: str,
    expires_at: datetime,
) -> str:
    """Create a token and return the raw value. Only its hash is stored."""
    raw, hashed = new_token()
    db.add(
        EmailToken(
            token_hash=hashed,
            purpose=purpose,
            target_id=target_id,
            email=normalize_email(email),
            expires_at=expires_at,
        )
    )
    await db.flush()
    return raw


async def use_token(
    db: AsyncSession,
    raw: str,
    *,
    purposes: set[TokenPurpose],
    consume: bool = True,
) -> tuple[EmailToken, bool]:
    """Validate a token; returns (token, first_use). Locks the row; the caller commits."""
    token = await db.scalar(
        select(EmailToken)
        .where(EmailToken.token_hash == hash_token(raw))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if token is None or token.purpose not in purposes:
        raise APIError(400, "TOKEN_INVALID", "This link isn't valid.")
    if token.used_at is not None:
        return token, False
    now = datetime.now(timezone.utc)
    if token.expires_at <= now:
        raise APIError(
            410, "TOKEN_EXPIRED", "This link has expired. Please submit the form again."
        )
    if consume:
        token.used_at = now
        await db.flush()
    return token, True


async def invalidate_tokens(
    db: AsyncSession, *, target_id: uuid.UUID, purpose: TokenPurpose
) -> None:
    """Mark every unused token for this target and purpose as used."""
    await db.execute(
        update(EmailToken)
        .where(
            EmailToken.target_id == target_id,
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
        )
        .values(used_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session="fetch")
    )
