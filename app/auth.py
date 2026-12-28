import asyncio
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import User

hasher = PasswordHash.recommended()
FAKE_HASH = hasher.hash("no-such-user")
oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login")


async def hash_password(password: str) -> str:
    # Hashing is slow, so it runs in a thread and does not block other requests.
    return await asyncio.to_thread(hasher.hash, password)


async def check_login(db: AsyncSession, username: str, password: str) -> User | None:
    if "\x00" in username:
        return None
    user = await db.scalar(select(User).where(User.username == username))
    # Unknown users get a hash check too, so response time does not reveal usernames.
    stored = user.password_hash if user else FAKE_HASH
    correct = await asyncio.to_thread(hasher.verify, password, stored)
    return user if user and correct else None


def create_token(username: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.token_minutes)
    return jwt.encode({"sub": username, "exp": expires}, settings.secret_key, "HS256")


async def current_user(
    token: Annotated[str, Depends(oauth2)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    error = HTTPException(401, "Invalid or expired token", {"WWW-Authenticate": "Bearer"})
    try:
        data = jwt.decode(token, settings.secret_key, ["HS256"], options={"require": ["sub", "exp"]})
    except jwt.InvalidTokenError:
        raise error
    user = await db.scalar(select(User).where(User.username == data["sub"]))
    if user is None:
        raise error
    return user


async def admin_only(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Admins only")
    return user
