"""
Nuki Web API Webhook simulator endpoints.
Supports Nuki-style webhook registration with feature subscriptions.
"""
import json
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from locksim.core.auth import generate_token, get_account_from_bearer
from locksim.core.webhook_dispatcher import NUKI_WEBHOOK_FEATURES, get_webhook_features
from locksim.database import get_db
from locksim.models import Webhook

router = APIRouter(prefix="/api")


class WebhookCreate(BaseModel):
    webhook_url: str = Field(alias="webhookUrl")
    webhook_features: list[str] = Field(default_factory=lambda: ["DEVICE_STATUS"], alias="webhookFeatures")

    @model_validator(mode="before")
    @classmethod
    def support_legacy_payload(cls, data):
        if not isinstance(data, dict):
            return data
        payload = dict(data)
        if "webhookUrl" not in payload and "url" in payload:
            payload["webhookUrl"] = payload["url"]
        if "webhookFeatures" not in payload and "features" in payload:
            payload["webhookFeatures"] = payload["features"]
        return payload

    @field_validator("webhook_features")
    @classmethod
    def validate_features(cls, features: list[str]) -> list[str]:
        invalid = [feature for feature in features if feature not in NUKI_WEBHOOK_FEATURES]
        if invalid:
            raise ValueError(f"Unsupported webhook features: {', '.join(invalid)}")
        return features or ["DEVICE_STATUS"]


def _serialize_webhook(webhook: Webhook, *, include_secret: bool) -> dict:
    payload = {
        "id": webhook.id,
        "webhookUrl": webhook.url,
        "webhookFeatures": get_webhook_features(webhook),
    }
    if include_secret and webhook.secret:
        payload["secret"] = webhook.secret
    return payload


def _create_webhook(
    *,
    kind: str,
    body: WebhookCreate,
    authorization: Optional[str],
    db: Session,
) -> dict:
    account = get_account_from_bearer(db, authorization)
    webhook = Webhook(
        account_id=account.id,
        url=body.webhook_url,
        webhook_kind=kind,
        features=json.dumps(body.webhook_features),
        secret=generate_token(48) if kind == "decentral" else None,
    )
    db.add(webhook)
    db.commit()
    db.refresh(webhook)
    return _serialize_webhook(webhook, include_secret=kind == "decentral")


@router.put("/decentralWebhook", status_code=status.HTTP_201_CREATED)
@router.post("/decentralWebhook", status_code=status.HTTP_201_CREATED)
def register_decentral_webhook(
    body: WebhookCreate,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    return _create_webhook(kind="decentral", body=body, authorization=authorization, db=db)


@router.put("/webhook", status_code=status.HTTP_201_CREATED)
@router.post("/webhook", status_code=status.HTTP_201_CREATED)
def register_webhook(
    body: WebhookCreate,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    return _create_webhook(kind="central", body=body, authorization=authorization, db=db)


@router.get("/decentralWebhook")
@router.get("/webhook")
def list_webhooks(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    webhooks = db.query(Webhook).filter(Webhook.account_id == account.id).all()
    return [_serialize_webhook(webhook, include_secret=False) for webhook in webhooks]


@router.delete("/decentralWebhook/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
@router.delete("/webhook/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
def unregister_webhook(
    webhook_id: int,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    webhook = db.query(Webhook).filter(Webhook.id == webhook_id, Webhook.account_id == account.id).first()
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")
    db.delete(webhook)
    db.commit()
