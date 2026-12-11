"""Reusable dependencies for authentication and role checks."""

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import read_token
from app.db.models import User
from app.db.session import get_db

bearer_scheme = HTTPBearer()


async def current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    """Find the authenticated user and set PostgreSQL RLS context."""

    try:
        token_data = read_token(credentials.credentials)
        user_id = int(token_data["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as error:
        raise HTTPException(
            status_code=401,
            detail="Invalid token",
        ) from error

    user = await db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="User not found",
        )

    await db.execute(
        text("""
            SELECT
                set_config('app.user_id', :user_id, true),
                set_config('app.user_role', :user_role, true)
        """),
        {
            "user_id": str(user.id),
            "user_role": user.role,
        },
    )

    return user


def roles(*allowed_roles):
    """Create a dependency that allows only the listed user roles."""

    async def check_user(user=Depends(current_user)):
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="Insufficient permissions",
            )
        return user

    return check_user