"""Password hashing and JWT creation/validation."""

from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Return a secure hash of a plain-text password."""
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Check a plain-text password against its stored hash."""
    return password_hasher.verify(password, password_hash)


def create_token(user_id: int, role: str) -> str:
    """Create a signed JWT containing the user ID, role and expiry time."""
    expires_at = datetime.now(UTC) + timedelta(
        minutes=settings.ACCESS_TOKEN_MINUTES
    )

    token_data = {
        "sub": str(user_id),
        "role": role,
        "exp": expires_at,
    }

    return jwt.encode(
        token_data,
        settings.JWT_SECRET,
        algorithm="HS256",
    )


def read_token(token: str) -> dict:
    """Decode a JWT and verify its signature and expiry."""
    return jwt.decode(
        token,
        settings.JWT_SECRET,
        algorithms=["HS256"],
    )
