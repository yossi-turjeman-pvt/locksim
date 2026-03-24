"""
Nuki OAuth 2.0 simulator endpoints.
Implements: POST /oauth/token (Client Credentials)
"""
from datetime import datetime
from fastapi import APIRouter, Form, HTTPException, Depends, status
from sqlalchemy.orm import Session

from locksim.database import get_db
from locksim.models import OAuthApp, OAuthToken
from locksim.core.auth import issue_oauth_token
from locksim.providers.nuki.schemas import OAuthTokenResponse

router = APIRouter()


@router.post("/oauth/token", response_model=OAuthTokenResponse)
def token(
    grant_type: str = Form(...),
    client_id: str = Form(...),
    client_secret: str = Form(...),
    scope: str = Form(default="smartlock"),
    db: Session = Depends(get_db),
):
    """
    Issue an OAuth 2.0 access token via Client Credentials grant.
    Mirrors the Nuki oauth/token endpoint.
    """
    if grant_type != "client_credentials":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "unsupported_grant_type"}
        )

    app = db.query(OAuthApp).filter(
        OAuthApp.client_id == client_id,
        OAuthApp.client_secret == client_secret,
    ).first()

    if not app:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_client", "error_description": "Invalid client credentials"}
        )

    token = issue_oauth_token(db, app, scopes=scope)
    expires_in = int((token.expires_at - datetime.utcnow()).total_seconds()) if token.expires_at else 3600

    return OAuthTokenResponse(
        access_token=token.access_token,
        token_type="Bearer",
        expires_in=expires_in,
        refresh_token=token.refresh_token,
        scope=token.scopes,
    )
