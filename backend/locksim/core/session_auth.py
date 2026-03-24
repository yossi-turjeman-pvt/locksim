"""
Dashboard authentication helpers backed by a signed JWT cookie.
"""
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt
from passlib.hash import pbkdf2_sha256
from sqlalchemy.orm import Session

from locksim.config import get_settings
from locksim.database import get_db
from locksim.models import User

settings = get_settings()

SESSION_COOKIE_NAME = "locksim_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 14


def hash_password(password: str) -> str:
    return pbkdf2_sha256.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pbkdf2_sha256.verify(password, password_hash)


def create_dashboard_session_token(*, user_id: str, company_id: str) -> str:
    payload = {
        "sub": user_id,
        "company_id": company_id,
        "exp": datetime.utcnow() + timedelta(seconds=SESSION_MAX_AGE_SECONDS),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def get_dashboard_claims(request: Request) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    except JWTError:
        return None


def get_dashboard_user(request: Request, db: Session = Depends(get_db)) -> User:
    claims = get_dashboard_claims(request)
    if not claims or not claims.get("sub"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    user = db.query(User).filter(User.id == claims["sub"]).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    request.state.current_user = user
    return user
