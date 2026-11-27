from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .errors import AppError
from .models import User

bearer = HTTPBearer(auto_error=False)
STAFF_ROLES = ("staff", "admin")


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.access_token_expire_minutes)
    # The role claim is informational only: authorization always uses the role stored in the database.
    claims = {"sub": str(user.id), "role": user.role, "iat": now, "exp": exp}
    return jwt.encode(claims, settings.jwt_signing_key, algorithm=settings.jwt_algorithm)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise AppError(401, "unauthenticated", "Please sign in to continue.")
    try:
        data = jwt.decode(creds.credentials, settings.jwt_signing_key, algorithms=[settings.jwt_algorithm],
                          options={"require": ["exp", "sub"]})  # a token without expiry is never accepted
        user = db.get(User, int(data["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise AppError(401, "invalid_token", "Your session is invalid or expired. Please sign in again.")
    if not user:
        raise AppError(401, "invalid_token", "Your session is invalid or expired. Please sign in again.")
    return user


def staff_user(user: User = Depends(current_user)) -> User:
    if user.role not in STAFF_ROLES:
        raise AppError(403, "forbidden", "Support staff access only.")
    return user


def is_staff(user: User) -> bool:
    return user.role in STAFF_ROLES
