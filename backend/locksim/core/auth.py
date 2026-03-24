"""
Core authentication utilities for LockSim.
Handles API token validation and OAuth 2.0 token issuance.
"""
import secrets
import string
from datetime import datetime, timedelta
from typing import Optional

from jose import JWTError, jwt
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from locksim.config import get_settings
from locksim.models import Account, ApiToken, OAuthApp, OAuthToken

settings = get_settings()


def generate_token(length: int = 40) -> str:
    """Generate a cryptographically secure random token string."""
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def create_api_token(db: Session, account_id: str, name: str = "Default Token",
                     scopes: str = None, expires_in_days: Optional[int] = None) -> ApiToken:
    """Create and persist a new API token for an account."""
    expires_at = None
    if expires_in_days:
        expires_at = datetime.utcnow() + timedelta(days=expires_in_days)

    token = ApiToken(
        account_id=account_id,
        token=generate_token(40),
        name=name,
        scopes=scopes,
        expires_at=expires_at,
    )
    db.add(token)
    db.commit()
    db.refresh(token)
    return token


def validate_api_token(db: Session, token_str: str) -> Account:
    """
    Validate a Bearer API token string.
    Returns the associated Account or raises 401.
    """
    token = db.query(ApiToken).filter(ApiToken.token == token_str).first()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API token")
    if token.expires_at and token.expires_at < datetime.utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API token expired")
    return token.account


def issue_oauth_token(db: Session, app: OAuthApp, scopes: str = None) -> OAuthToken:
    """Issue a new OAuth 2.0 access token (Client Credentials flow)."""
    token = OAuthToken(
        app_id=app.id,
        access_token=generate_token(48),
        refresh_token=generate_token(48),
        token_type="Bearer",
        scopes=scopes or "smartlock",
        expires_at=datetime.utcnow() + timedelta(minutes=settings.access_token_expire_minutes),
    )
    db.add(token)
    db.commit()
    db.refresh(token)
    return token


def validate_oauth_token(db: Session, token_str: str) -> OAuthApp:
    """
    Validate a Bearer OAuth access token.
    Returns the associated OAuthApp or raises 401.
    """
    token = db.query(OAuthToken).filter(OAuthToken.access_token == token_str).first()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token")
    if token.expires_at and token.expires_at < datetime.utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Access token expired")
    return token.app


def get_account_from_bearer(db: Session, authorization: str) -> Account:
    """
    Universal auth resolver: accept both API tokens and OAuth tokens.
    Checks 'Authorization: Bearer <token>' header value.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Missing or malformed Authorization header")
    token_str = authorization.removeprefix("Bearer ").strip()

    # Try API token first
    api_token = db.query(ApiToken).filter(ApiToken.token == token_str).first()
    if api_token:
        if api_token.expires_at and api_token.expires_at < datetime.utcnow():
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API token expired")
        return api_token.account

    # Try OAuth token
    oauth_token = db.query(OAuthToken).filter(OAuthToken.access_token == token_str).first()
    if oauth_token:
        if oauth_token.expires_at and oauth_token.expires_at < datetime.utcnow():
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Access token expired")
        return oauth_token.app.account

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
