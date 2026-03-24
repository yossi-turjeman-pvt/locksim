"""
Management API — control plane for LockSim.
Used by the web dashboard to create/manage accounts, devices, and inspect state.
These endpoints are internal and not part of any provider's API surface.
"""
import json
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from locksim.database import get_db
from locksim.models import Account, ActionLog, ApiToken, KeypadCode, OAuthApp, SmartLock, Webhook, WebhookDelivery, RequestLog
from locksim.core.auth import create_api_token, generate_token
from locksim.core.keypad import normalize_utc_naive, resolve_keypad_auth_state, touch_keypad_auth, validate_keypad_code_payload
from locksim.core.device_scheduler import cancel_lock_timer, sync_lock_timers
from locksim.core.session_auth import get_dashboard_user
from locksim.core.webhook_dispatcher import (
    NUKI_WEBHOOK_FEATURES,
    build_nuki_auth_payload,
    build_nuki_config_payload,
    build_nuki_log_payload,
    build_nuki_masterdata_payload,
    build_nuki_status_payload,
    dispatch_event,
    get_webhook_features,
    infer_last_action_from_state,
)
from locksim.core.state_machine import NUKI_ACTION_MAP, apply_action

router = APIRouter(prefix="/mgmt", dependencies=[Depends(get_dashboard_user)])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class AccountCreate(BaseModel):
    name: str
    email: str
    provider: str = "nuki"


class AccountResponse(BaseModel):
    id: str
    name: str
    email: str
    provider: str
    created_at: datetime

    class Config:
        from_attributes = True


class SmartLockCreate(BaseModel):
    account_id: str
    name: str = "Virtual Lock"
    model: str = "Smart Lock 3.0 Pro"
    firmware_version: str = "3.5.8"
    has_keypad: bool = True
    has_door_sensor: bool = False
    has_bridge: bool = True


class SmartLockStateUpdate(BaseModel):
    state: Optional[str] = None
    battery_charge: Optional[int] = None
    battery_critical: Optional[bool] = None
    online: Optional[bool] = None
    bridge_online: Optional[bool] = None
    error_mode: Optional[str] = None   # None | "offline" | "jammed" | "rate_limited"


class SmartLockConfigUpdate(BaseModel):
    name: Optional[str] = None
    firmware_version: Optional[str] = None
    hardware_version: Optional[int] = None
    favorite: Optional[bool] = None
    admin_pin_state: Optional[int] = Field(None, ge=0, le=2)
    location_name: Optional[str] = None
    timezone_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    auto_unlatch: Optional[bool] = None
    lift_up_handle: Optional[bool] = None
    pairing_enabled: Optional[bool] = None
    button_enabled: Optional[bool] = None
    led_enabled: Optional[bool] = None
    led_brightness: Optional[int] = Field(None, ge=0, le=5)
    timezone_offset: Optional[int] = None
    daylight_saving_mode: Optional[int] = Field(None, ge=0, le=1)
    timezone_id: Optional[int] = None
    fob_paired: Optional[bool] = None
    fob_action_1: Optional[int] = None
    fob_action_2: Optional[int] = None
    fob_action_3: Optional[int] = None
    single_lock: Optional[bool] = None
    advertising_mode: Optional[int] = Field(None, ge=0, le=3)
    homekit_state: Optional[int] = None
    matter_state: Optional[int] = None
    wifi_enabled: Optional[bool] = None
    product_variant: Optional[int] = None
    battery_type: Optional[int] = None
    auto_lock: Optional[bool] = None
    auto_lock_timeout: Optional[int] = None
    auto_update_enabled: Optional[bool] = None
    lng_timeout: Optional[int] = None
    single_button_press_action: Optional[int] = None
    double_button_press_action: Optional[int] = None
    automatic_battery_type_detection: Optional[bool] = None
    unlatch_duration: Optional[int] = None
    detached_cylinder: Optional[bool] = None
    total_degrees: Optional[int] = None
    single_locked_position_offset_degrees: Optional[int] = None
    unlocked_to_locked_transition_offset_degrees: Optional[int] = None
    unlocked_position_offset_degrees: Optional[int] = None
    locked_position_offset_degrees: Optional[int] = None
    night_mode: Optional[bool] = None
    keypad_entry_action: Optional[str] = Field(None, pattern="^(unlock|unlatch)$")
    keypad_lock_mode: Optional[str] = Field(None, pattern="^(back_button|code|do_not_lock)$")


class OAuthAppCreate(BaseModel):
    account_id: str
    name: str


class AccountWebhookCreate(BaseModel):
    webhook_url: str
    features: List[str] = Field(default_factory=lambda: ["DEVICE_STATUS", "DEVICE_LOGS", "DEVICE_AUTHS"])


class KeypadCodeCreateMgmt(BaseModel):
    name: str
    code: str
    enabled: bool = True
    allowed_from_date: Optional[datetime] = None
    allowed_until_date: Optional[datetime] = None
    allowed_week_days: int = 127
    allowed_from_time: Optional[int] = None
    allowed_until_time: Optional[int] = None


class KeypadDemoEntry(BaseModel):
    mode: str = "entry_code"
    code: Optional[str] = None
    occurred_at: Optional[datetime] = None


class ButtonDemoPress(BaseModel):
    presses: int = Field(1, ge=1, le=2)
    occurred_at: Optional[datetime] = None


class LockDemoAction(BaseModel):
    action: str = Field(..., pattern="^(unlock|lock|unlatch|lock_n_go|lock_n_go_with_unlatch)$")
    occurred_at: Optional[datetime] = None


class KeypadSettingsUpdate(BaseModel):
    entry_action: str = Field(..., pattern="^(unlock|unlatch)$")
    lock_mode: str = Field(..., pattern="^(back_button|code|do_not_lock)$")


def _company_id(request: Request) -> str:
    return request.state.current_user.company_id


def _get_company_account(db: Session, request: Request, account_id: str) -> Account:
    account = db.query(Account).filter(
        Account.id == account_id,
        Account.company_id == _company_id(request),
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


def _get_company_device(db: Session, request: Request, device_id: int) -> SmartLock:
    lock = db.query(SmartLock).join(Account, SmartLock.account_id == Account.id).filter(
        SmartLock.id == device_id,
        Account.company_id == _company_id(request),
    ).first()
    if not lock:
        raise HTTPException(status_code=404, detail="Device not found")
    return lock


def _serialize_device(lock: SmartLock) -> dict:
    config_payload = build_nuki_config_payload(lock)
    masterdata_payload = build_nuki_masterdata_payload(lock)
    return {
        "id": lock.id,
        "name": lock.name,
        "model": lock.model,
        "state": lock.state,
        "online": lock.online,
        "battery_charge": lock.battery_charge,
        "battery_critical": lock.battery_critical,
        "favorite": bool(lock.favorite),
        "firmware_version": lock.firmware_version,
        "hardware_version": int(lock.hardware_version or 0),
        "admin_pin_state": int(lock.admin_pin_state or 0),
        "has_keypad": lock.has_keypad,
        "keypad_entry_action": lock.keypad_entry_action,
        "keypad_lock_mode": lock.keypad_lock_mode,
        "location_name": lock.location_name or "",
        "timezone_name": lock.timezone_name or "UTC",
        "has_door_sensor": lock.has_door_sensor,
        "has_bridge": lock.has_bridge,
        "bridge_online": lock.bridge_online,
        "error_mode": lock.error_mode,
        "night_mode": bool(lock.night_mode),
        "account_id": lock.account_id,
        "provider": lock.provider,
        "serial_number": lock.serial_number,
        "created_at": lock.created_at,
        "updated_at": lock.updated_at,
        "config": config_payload["config"],
        "advanced_config": config_payload["advancedConfig"],
        "masterdata": masterdata_payload,
    }


def _serialize_auth(code: KeypadCode) -> dict:
    return {
        "id": code.id,
        "name": code.name,
        "code": code.code,
        "enabled": code.enabled,
        "allowed_from_date": code.allowed_from_date,
        "allowed_until_date": code.allowed_until_date,
        "allowed_week_days": code.allowed_week_days,
        "allowed_from_time": code.allowed_from_time,
        "allowed_until_time": code.allowed_until_time,
        "lock_count": int(code.lock_count or 0),
        "last_active_date": code.last_active_date,
        "created_at": code.created_at,
        "updated_at": code.updated_at,
    }


def _detail_message(detail) -> str:
    if isinstance(detail, dict):
        return detail.get("details") or detail.get("detail") or json.dumps(detail)
    return str(detail)


def _device_defaults_for_model(model: str) -> dict:
    name = (model or "").lower()
    return {
        "wifi_enabled": "pro" in name or "smart lock 4" in name or "smart lock 5" in name,
        "product_variant": 0,
        "hardware_version": 65536 if "opener" not in name else 131072,
        "battery_type": 0,
    }


def _resolve_button_action(lock: SmartLock, presses: int) -> Optional[int]:
    configured = int(lock.single_button_press_action if presses == 1 else lock.double_button_press_action)
    if configured == 1:
        if lock.state in {"locked", "locking"}:
            return 1
        if lock.state in {"unlocked", "unlocking", "unlatched"}:
            return 2
        return None
    return {
        2: 1,
        3: 2,
        4: 3,
        5: 4,
    }.get(configured)


def _apply_config_update(lock: SmartLock, body: SmartLockConfigUpdate) -> tuple[bool, bool]:
    config_fields = {
        "name",
        "location_name",
        "timezone_name",
        "latitude",
        "longitude",
        "auto_unlatch",
        "lift_up_handle",
        "pairing_enabled",
        "button_enabled",
        "led_enabled",
        "led_brightness",
        "timezone_offset",
        "daylight_saving_mode",
        "timezone_id",
        "fob_paired",
        "fob_action_1",
        "fob_action_2",
        "fob_action_3",
        "single_lock",
        "advertising_mode",
        "homekit_state",
        "matter_state",
        "wifi_enabled",
        "product_variant",
        "battery_type",
        "auto_lock",
        "auto_lock_timeout",
        "auto_update_enabled",
        "lng_timeout",
        "single_button_press_action",
        "double_button_press_action",
        "automatic_battery_type_detection",
        "unlatch_duration",
        "detached_cylinder",
        "total_degrees",
        "single_locked_position_offset_degrees",
        "unlocked_to_locked_transition_offset_degrees",
        "unlocked_position_offset_degrees",
        "locked_position_offset_degrees",
        "night_mode",
        "keypad_entry_action",
        "keypad_lock_mode",
    }
    masterdata_fields = {"name", "firmware_version", "hardware_version", "favorite", "admin_pin_state"}

    config_changed = False
    masterdata_changed = False
    for field_name, value in body.model_dump(exclude_none=True).items():
        if getattr(lock, field_name) != value:
            setattr(lock, field_name, value)
            if field_name in config_fields:
                config_changed = True
            if field_name in masterdata_fields:
                masterdata_changed = True
    return config_changed, masterdata_changed


def _perform_lock_action(
    db: Session,
    lock: SmartLock,
    *,
    action_name: str,
    trigger: int,
    occurred_at: datetime,
    source: int = 0,
    reason: str = "Action applied.",
) -> dict:
    try:
        lock, action_log, performed = apply_action(
            db,
            lock,
            action_name,
            trigger=trigger,
            source=source,
            occurred_at=occurred_at,
        )
    except HTTPException as exc:
        failed_log = db.query(ActionLog).filter(ActionLog.smart_lock_id == lock.id).order_by(ActionLog.id.desc()).first()
        if failed_log:
            dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, failed_log))
        return {
            "success": False,
            "reason": _detail_message(exc.detail),
            "device": _serialize_device(lock),
        }

    if performed and action_log is not None:
        action_to_int = {"unlock": 1, "lock": 2, "unlatch": 3, "lock_n_go": 4, "lock_n_go_with_unlatch": 5}
        dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, action_log))
        dispatch_event(db, lock, "DEVICE_STATUS", build_nuki_status_payload(lock, last_action=action_to_int.get(action_name), trigger=trigger))
        sync_lock_timers(lock)
    return {
        "success": True,
        "performed": performed,
        "reason": reason if performed else f"Device already {lock.state}. No action was needed.",
        "device": _serialize_device(lock),
    }


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------
@router.get("/accounts", response_model=List[AccountResponse])
def list_accounts(request: Request, db: Session = Depends(get_db)):
    return db.query(Account).filter(Account.company_id == _company_id(request)).all()


@router.post("/accounts", response_model=AccountResponse, status_code=201)
def create_account(body: AccountCreate, request: Request, db: Session = Depends(get_db)):
    if db.query(Account).filter(Account.email == body.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    account = Account(name=body.name, email=body.email, provider=body.provider, company_id=_company_id(request))
    db.add(account)
    db.flush()

    # Auto-create a default API token for the account
    create_api_token(db, account.id, name="Default Token")

    db.commit()
    db.refresh(account)
    return account


@router.get("/accounts/{account_id}", response_model=AccountResponse)
def get_account(account_id: str, request: Request, db: Session = Depends(get_db)):
    return _get_company_account(db, request, account_id)


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: str, request: Request, db: Session = Depends(get_db)):
    account = _get_company_account(db, request, account_id)
    db.delete(account)
    db.commit()


# ---------------------------------------------------------------------------
# API Tokens
# ---------------------------------------------------------------------------
@router.get("/accounts/{account_id}/tokens")
def list_tokens(account_id: str, request: Request, db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)
    tokens = db.query(ApiToken).filter(ApiToken.account_id == account_id).all()
    return [{
        "id": t.id, "name": t.name, "token": t.token,
        "scopes": t.scopes, "expires_at": t.expires_at, "created_at": t.created_at
    } for t in tokens]


@router.post("/accounts/{account_id}/tokens", status_code=201)
def create_token(account_id: str, request: Request, name: str = "New Token", db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)
    token = create_api_token(db, account_id, name=name)
    return {"id": token.id, "name": token.name, "token": token.token, "created_at": token.created_at}


@router.delete("/accounts/{account_id}/tokens/{token_id}", status_code=204)
def delete_token(account_id: str, token_id: str, request: Request, db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)
    token = db.query(ApiToken).filter(ApiToken.id == token_id, ApiToken.account_id == account_id).first()
    if not token:
        raise HTTPException(status_code=404, detail="Token not found")
    db.delete(token)
    db.commit()


# ---------------------------------------------------------------------------
# OAuth Applications
# ---------------------------------------------------------------------------
@router.get("/accounts/{account_id}/oauth-apps")
def list_oauth_apps(account_id: str, request: Request, db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)
    apps = db.query(OAuthApp).filter(OAuthApp.account_id == account_id).all()
    return [{"id": a.id, "name": a.name, "client_id": a.client_id,
             "client_secret": a.client_secret, "created_at": a.created_at} for a in apps]


@router.post("/accounts/{account_id}/oauth-apps", status_code=201)
def create_oauth_app(account_id: str, body: OAuthAppCreate, request: Request, db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)
    app = OAuthApp(account_id=account_id, name=body.name)
    db.add(app)
    db.commit()
    db.refresh(app)
    return {"id": app.id, "name": app.name, "client_id": app.client_id, "client_secret": app.client_secret}


# ---------------------------------------------------------------------------
# Account Webhooks
# ---------------------------------------------------------------------------
@router.get("/accounts/{account_id}/webhooks")
def list_account_webhooks(account_id: str, request: Request, db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)
    webhooks = db.query(Webhook).filter(Webhook.account_id == account_id).order_by(Webhook.created_at.desc()).all()
    return [{
        "id": webhook.id,
        "webhook_url": webhook.url,
        "features": get_webhook_features(webhook),
        "secret": webhook.secret,
        "kind": webhook.webhook_kind,
        "enabled": webhook.enabled,
        "created_at": webhook.created_at,
    } for webhook in webhooks]


@router.post("/accounts/{account_id}/webhooks", status_code=201)
def create_account_webhook(account_id: str, body: AccountWebhookCreate, request: Request, db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)

    invalid = [feature for feature in body.features if feature not in NUKI_WEBHOOK_FEATURES]
    if invalid:
        raise HTTPException(status_code=400, detail=f"Unsupported webhook features: {', '.join(invalid)}")

    webhook = Webhook(
        account_id=account_id,
        url=body.webhook_url,
        webhook_kind="decentral",
        features=json.dumps(body.features),
        secret=generate_token(48),
    )
    db.add(webhook)
    db.commit()
    db.refresh(webhook)
    return {
        "id": webhook.id,
        "webhook_url": webhook.url,
        "features": get_webhook_features(webhook),
        "secret": webhook.secret,
        "kind": webhook.webhook_kind,
        "enabled": webhook.enabled,
        "created_at": webhook.created_at,
    }


@router.delete("/accounts/{account_id}/webhooks/{webhook_id}", status_code=204)
def delete_account_webhook(account_id: str, webhook_id: int, request: Request, db: Session = Depends(get_db)):
    _get_company_account(db, request, account_id)
    webhook = db.query(Webhook).filter(Webhook.id == webhook_id, Webhook.account_id == account_id).first()
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")
    db.delete(webhook)
    db.commit()


# ---------------------------------------------------------------------------
# Smart Locks (device management)
# ---------------------------------------------------------------------------
@router.get("/devices")
def list_devices(request: Request, account_id: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(SmartLock).join(Account, SmartLock.account_id == Account.id).filter(Account.company_id == _company_id(request))
    if account_id:
        q = q.filter(SmartLock.account_id == account_id)
    locks = q.all()
    return [_serialize_device(lock) for lock in locks]


@router.get("/devices/{device_id}")
def get_device(device_id: int, request: Request, db: Session = Depends(get_db)):
    lock = _get_company_device(db, request, device_id)
    return _serialize_device(lock)


@router.post("/devices", status_code=201)
def create_device(body: SmartLockCreate, request: Request, db: Session = Depends(get_db)):
    account = _get_company_account(db, request, body.account_id)

    import uuid
    defaults = _device_defaults_for_model(body.model)
    lock = SmartLock(
        account_id=body.account_id,
        name=body.name,
        model=body.model,
        firmware_version=body.firmware_version,
        has_keypad=body.has_keypad,
        has_door_sensor=body.has_door_sensor,
        has_bridge=body.has_bridge,
        provider=account.provider,
        serial_number=str(uuid.uuid4())[:8].upper(),
        wifi_enabled=defaults["wifi_enabled"],
        product_variant=defaults["product_variant"],
        hardware_version=defaults["hardware_version"],
        battery_type=defaults["battery_type"],
    )
    db.add(lock)
    db.commit()
    db.refresh(lock)
    return _serialize_device(lock)


@router.patch("/devices/{device_id}/config")
def update_device_config(device_id: int, body: SmartLockConfigUpdate, request: Request, db: Session = Depends(get_db)):
    lock = _get_company_device(db, request, device_id)
    config_changed, masterdata_changed = _apply_config_update(lock, body)
    lock.updated_at = datetime.utcnow()
    db.add(lock)
    db.commit()
    db.refresh(lock)

    if config_changed:
        dispatch_event(db, lock, "DEVICE_CONFIG", build_nuki_config_payload(lock))
    if masterdata_changed:
        dispatch_event(db, lock, "DEVICE_MASTERDATA", build_nuki_masterdata_payload(lock))
    sync_lock_timers(lock)

    return _serialize_device(lock)


@router.patch("/devices/{device_id}/state", status_code=200)
def update_device_state(device_id: int, body: SmartLockStateUpdate, request: Request, db: Session = Depends(get_db)):
    """Force-set any aspect of a device state — for testing purposes."""
    lock = _get_company_device(db, request, device_id)

    status_changed = False
    last_action = None

    if body.state is not None:
        status_changed = status_changed or body.state != lock.state
        last_action = infer_last_action_from_state(body.state)
        lock.state = body.state
    if body.battery_charge is not None:
        status_changed = status_changed or body.battery_charge != lock.battery_charge
        lock.battery_charge = max(0, min(100, body.battery_charge))
    if body.battery_critical is not None:
        status_changed = status_changed or body.battery_critical != lock.battery_critical
        lock.battery_critical = body.battery_critical
    if body.online is not None:
        status_changed = status_changed or body.online != lock.online
        lock.online = body.online
    if body.bridge_online is not None:
        lock.bridge_online = body.bridge_online
    if body.error_mode is not None:
        # Allow clearing by sending "none" or empty string
        lock.error_mode = None if body.error_mode in ("none", "", "null") else body.error_mode

    lock.updated_at = datetime.utcnow()
    db.add(lock)
    db.commit()
    db.refresh(lock)
    sync_lock_timers(lock)
    if status_changed:
        dispatch_event(
            db,
            lock,
            "DEVICE_STATUS",
            build_nuki_status_payload(lock, last_action=last_action, trigger=1 if last_action is not None else None),
        )
    return {"id": lock.id, "state": lock.state, "online": lock.online,
            "battery_charge": lock.battery_charge, "error_mode": lock.error_mode}


@router.delete("/devices/{device_id}", status_code=204)
def delete_device(device_id: int, request: Request, db: Session = Depends(get_db)):
    lock = _get_company_device(db, request, device_id)
    cancel_lock_timer(lock.id, "auto_lock")
    cancel_lock_timer(lock.id, "unlatch_release")
    db.delete(lock)
    db.commit()


# ---------------------------------------------------------------------------
# Keypad Codes (Auths)
# ---------------------------------------------------------------------------
@router.get("/devices/{device_id}/auth")
def mgmt_list_auths(device_id: int, request: Request, db: Session = Depends(get_db)):
    _get_company_device(db, request, device_id)
    codes = db.query(KeypadCode).filter(KeypadCode.smart_lock_id == device_id).order_by(KeypadCode.created_at.desc()).all()
    return [_serialize_auth(c) for c in codes]

@router.post("/devices/{device_id}/auth", status_code=201)
def mgmt_create_auth(device_id: int, body: KeypadCodeCreateMgmt, request: Request, db: Session = Depends(get_db)):
    lock = _get_company_device(db, request, device_id)
    if not lock.has_keypad:
        raise HTTPException(status_code=400, detail="This device does not have a keypad")
    validate_keypad_code_payload(
        db,
        lock_id=lock.id,
        code=body.code,
        allowed_from_date=body.allowed_from_date,
        allowed_until_date=body.allowed_until_date,
        allowed_week_days=body.allowed_week_days,
        allowed_from_time=body.allowed_from_time,
        allowed_until_time=body.allowed_until_time,
    )
    c = KeypadCode(
        smart_lock_id=lock.id, name=body.name, code=body.code, enabled=body.enabled,
        allowed_from_date=body.allowed_from_date,
        allowed_until_date=body.allowed_until_date,
        allowed_week_days=body.allowed_week_days,
        allowed_from_time=body.allowed_from_time,
        allowed_until_time=body.allowed_until_time,
        updated_at=datetime.utcnow(),
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    dispatch_event(
        db,
        lock,
        "DEVICE_AUTHS",
        build_nuki_auth_payload(lock, c, deleted=False, updated_at=c.created_at),
    )
    return _serialize_auth(c)


@router.patch("/devices/{device_id}/keypad-settings")
def update_keypad_settings(device_id: int, body: KeypadSettingsUpdate, request: Request, db: Session = Depends(get_db)):
    return update_device_config(
        device_id,
        SmartLockConfigUpdate(
            keypad_entry_action=body.entry_action,
            keypad_lock_mode=body.lock_mode,
        ),
        request,
        db,
    )

@router.delete("/devices/{device_id}/auth/{auth_id}", status_code=204)
def mgmt_delete_auth(device_id: int, auth_id: int, request: Request, db: Session = Depends(get_db)):
    _get_company_device(db, request, device_id)
    c = db.query(KeypadCode).filter(KeypadCode.id == auth_id, KeypadCode.smart_lock_id == device_id).first()
    if c:
        lock = db.query(SmartLock).filter(SmartLock.id == device_id).first()
        payload = build_nuki_auth_payload(lock, c, deleted=True) if lock else None
        db.delete(c)
        db.commit()
        if lock and payload:
            dispatch_event(db, lock, "DEVICE_AUTHS", payload)


@router.post("/devices/{device_id}/demo/keypad")
def simulate_keypad_entry(device_id: int, body: KeypadDemoEntry, request: Request, db: Session = Depends(get_db)):
    lock = _get_company_device(db, request, device_id)
    if not lock.has_keypad:
        raise HTTPException(status_code=400, detail="This device does not have a keypad")

    occurred_at = normalize_utc_naive(body.occurred_at or datetime.utcnow())
    if body.mode not in {"entry_code", "back_button"}:
        raise HTTPException(status_code=400, detail="Unsupported keypad interaction mode")

    keypad_code = None
    action_code = None
    action_name = None

    if body.mode == "entry_code":
        if not body.code:
            raise HTTPException(status_code=400, detail="A keypad code is required")
        keypad_code = db.query(KeypadCode).filter(
            KeypadCode.smart_lock_id == lock.id,
            KeypadCode.code == body.code.strip(),
        ).first()
        if lock.state == "unlocked" and lock.keypad_lock_mode == "code":
            action_code = 2
        else:
            action_code = 3 if lock.keypad_entry_action == "unlatch" else 1
        action_name = NUKI_ACTION_MAP[action_code]
    else:
        if lock.keypad_lock_mode != "back_button":
            return {
                "success": False,
                "reason": "Triangle key locking is disabled for this keypad.",
                "device": _serialize_device(lock),
                "auth": None,
            }
        action_code = 2
        action_name = NUKI_ACTION_MAP[action_code]

    if body.mode == "entry_code" and not keypad_code:
        action_log = ActionLog(
            smart_lock_id=lock.id,
            action=action_name,
            trigger=255,
            source=1,
            state_before=lock.state,
            state_after=lock.state,
            success=False,
            error="rejected",
            date=occurred_at,
        )
        db.add(action_log)
        db.commit()
        db.refresh(action_log)
        dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, action_log))
        return {
            "success": False,
            "reason": "This keypad code was not found.",
            "device": _serialize_device(lock),
            "auth": None,
        }

    if keypad_code:
        is_allowed, reason = resolve_keypad_auth_state(
            keypad_code,
            occurred_at,
            timezone_offset_minutes=int(lock.timezone_offset or 0),
        )
    else:
        is_allowed, reason = True, None
    if not is_allowed:
        action_log = ActionLog(
            smart_lock_id=lock.id,
            action=action_name,
            trigger=255,
            source=1,
            auth_id=keypad_code.id,
            state_before=lock.state,
            state_after=lock.state,
            success=False,
            error="rejected",
            date=occurred_at,
        )
        db.add(action_log)
        db.commit()
        db.refresh(action_log)
        dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, action_log, auth_name=keypad_code.name))
        return {
            "success": False,
            "reason": reason,
            "device": _serialize_device(lock),
            "auth": _serialize_auth(keypad_code),
        }

    try:
        lock, action_log, performed = apply_action(
            db,
            lock,
            action_name,
            auth_id=keypad_code.id if keypad_code else None,
            trigger=255,
            source=1,
            occurred_at=occurred_at,
        )
    except HTTPException as exc:
        failed_log = db.query(ActionLog).filter(ActionLog.smart_lock_id == lock.id).order_by(ActionLog.id.desc()).first()
        if failed_log:
            dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, failed_log, auth_name=keypad_code.name if keypad_code else ""))
        return {
            "success": False,
            "reason": _detail_message(exc.detail),
            "device": _serialize_device(lock),
            "auth": _serialize_auth(keypad_code) if keypad_code else None,
        }

    if not performed:
        return {
            "success": True,
            "performed": False,
            "reason": f"Device already {lock.state}. No action was needed.",
            "device": _serialize_device(lock),
            "auth": _serialize_auth(keypad_code) if keypad_code else None,
        }

    if keypad_code:
        touch_keypad_auth(keypad_code, occurred_at)
        db.add(keypad_code)
        db.commit()
        db.refresh(keypad_code)
    db.refresh(lock)

    dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, action_log, auth_name=keypad_code.name if keypad_code else ""))
    dispatch_event(
        db,
        lock,
        "DEVICE_STATUS",
        build_nuki_status_payload(lock, last_action=action_code, trigger=255),
    )
    sync_lock_timers(lock)
    return {
        "success": True,
        "performed": True,
        "reason": (
            f"Keypad code accepted for {keypad_code.name}."
            if keypad_code else "Triangle key action accepted."
        ),
        "device": _serialize_device(lock),
        "auth": _serialize_auth(keypad_code) if keypad_code else None,
    }


@router.post("/devices/{device_id}/demo/button")
def simulate_button_press(device_id: int, body: ButtonDemoPress, request: Request, db: Session = Depends(get_db)):
    lock = _get_company_device(db, request, device_id)
    occurred_at = normalize_utc_naive(body.occurred_at or datetime.utcnow())
    action_code = _resolve_button_action(lock, body.presses)

    if action_code is None:
        dispatch_event(db, lock, "DEVICE_STATUS", build_nuki_status_payload(lock, trigger=2))
        return {
            "success": True,
            "reason": "Button press configured for status only.",
            "device": _serialize_device(lock),
        }

    action_name = NUKI_ACTION_MAP[action_code]
    return _perform_lock_action(
        db,
        lock,
        action_name=action_name,
        trigger=2,
        source=0,
        occurred_at=occurred_at,
        reason="Button action applied.",
    )


@router.post("/devices/{device_id}/demo/lock-action")
def simulate_lock_demo_action(device_id: int, body: LockDemoAction, request: Request, db: Session = Depends(get_db)):
    lock = _get_company_device(db, request, device_id)
    occurred_at = normalize_utc_naive(body.occurred_at or datetime.utcnow())

    return _perform_lock_action(
        db,
        lock,
        action_name=body.action,
        trigger=0,
        source=0,
        occurred_at=occurred_at,
        reason=f"Demo device action `{body.action}` applied.",
    )

# ---------------------------------------------------------------------------
# Webhook Inspector
# ---------------------------------------------------------------------------
@router.get("/webhooks/deliveries")
def webhook_deliveries(
    request: Request,
    device_id: Optional[int] = None,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    q = db.query(WebhookDelivery).join(SmartLock, WebhookDelivery.smart_lock_id == SmartLock.id).join(Account, SmartLock.account_id == Account.id)
    q = q.filter(Account.company_id == _company_id(request))
    if device_id:
        _get_company_device(db, request, device_id)
        q = q.filter(WebhookDelivery.smart_lock_id == device_id)
    deliveries = q.order_by(WebhookDelivery.delivered_at.desc()).limit(limit).all()
    return [{
        "id": d.id, "smart_lock_id": d.smart_lock_id, "feature": d.feature, "url": d.url,
        "payload": d.payload, "response_status": d.response_status,
        "response_body": d.response_body, "delivered_at": d.delivered_at, "success": d.success
    } for d in deliveries]


# ---------------------------------------------------------------------------
# Request Inspector
# ---------------------------------------------------------------------------
@router.get("/requests")
def request_log(request: Request, limit: int = 100, db: Session = Depends(get_db)):
    logs = db.query(RequestLog).filter(RequestLog.company_id == _company_id(request)).order_by(RequestLog.logged_at.desc()).limit(limit).all()
    return [{
        "id": log.id, "method": log.method, "path": log.path,
        "query_string": log.query_string, "request_body": log.request_body,
        "response_status": log.response_status, "duration_ms": log.duration_ms,
        "provider": log.provider, "logged_at": log.logged_at
    } for log in logs]
