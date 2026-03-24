"""
Nuki SmartLock API router.
Implements the core Nuki Web API endpoints for locks, actions, keypad codes, and logs.
All endpoints are protected by Bearer token auth (API token or OAuth token).
"""
import json
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from locksim.database import get_db
from locksim.core.device_scheduler import sync_lock_timers
from locksim.models import SmartLock, KeypadCode, ActionLog, LockState
from locksim.core.auth import get_account_from_bearer
from locksim.core.keypad import validate_keypad_code_payload
from locksim.core.state_machine import apply_action, NUKI_STATE_MAP, NUKI_ACTION_MAP
from locksim.core.webhook_dispatcher import (
    build_nuki_auth_payload,
    build_nuki_config_payload,
    build_nuki_log_payload,
    build_nuki_masterdata_payload,
    build_nuki_status_payload,
    dispatch_event,
)
from locksim.providers.nuki.schemas import (
    NukiSmartLock, NukiSmartLockState, NukiSmartLockConfig,
    SmartLockActionRequest, SmartLockUpdateRequest,
    KeypadCodeCreate, KeypadCodeResponse,
    SmartLockAuthCreate, SmartLockAuthResponse, LogEntry
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _to_nuki_lock(lock: SmartLock) -> dict:
    """Convert ORM SmartLock to Nuki API response dict."""
    state_enum = LockState(lock.state)
    state_int = NUKI_STATE_MAP.get(state_enum, 255)
    config_payload = build_nuki_config_payload(lock)
    masterdata_payload = build_nuki_masterdata_payload(lock)
    return {
        "smartlockId": lock.id,
        "accountId": lock.account_id,
        "type": masterdata_payload["type"],
        "lmType": 0,
        "name": lock.name,
        "authId": 1,
        "favorite": masterdata_payload["favorite"],
        "firmwareVersion": masterdata_payload["firmwareVersion"],
        "hardwareVersion": masterdata_payload["hardwareVersion"],
        "serverState": 0 if lock.online else 255,
        "adminPinState": masterdata_payload["adminPinState"],
        "virtualDevice": True,
        "creationDate": lock.created_at.isoformat() + "Z",
        "updateDate": lock.updated_at.isoformat() + "Z" if lock.updated_at else lock.created_at.isoformat() + "Z",
        "state": {
            "mode": 2,
            "state": state_int,
            "stateName": lock.state,
            "batteryCritical": lock.battery_critical,
            "batteryCharging": lock.battery_charging,
            "batteryCharge": lock.battery_charge,
            "doorsensorState": lock.door_state,
        },
        "config": config_payload["config"],
        "advancedConfig": config_payload["advancedConfig"],
    }


def _get_lock_for_account(db: Session, lock_id: int, account_id: str) -> SmartLock:
    lock = db.query(SmartLock).filter(
        SmartLock.id == lock_id,
        SmartLock.account_id == account_id,
        SmartLock.provider == "nuki",
    ).first()
    if not lock:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SmartLock not found")
    return lock


def _serialize_auth(lock: SmartLock, code: KeypadCode) -> dict:
    return {
        "id": code.id,
        "smartlockId": lock.id,
        "name": code.name,
        "type": code.type,
        "code": int(code.code) if code.code else None,
        "enabled": code.enabled,
        "allowedFromDate": code.allowed_from_date.isoformat() if code.allowed_from_date else None,
        "allowedUntilDate": code.allowed_until_date.isoformat() if code.allowed_until_date else None,
        "allowedWeekDays": code.allowed_week_days,
        "allowedFromTime": code.allowed_from_time,
        "allowedUntilTime": code.allowed_until_time,
        "lockCount": int(code.lock_count or 0),
        "lastActiveDate": code.last_active_date.isoformat() + "Z" if code.last_active_date else None,
        "creationDate": code.created_at.isoformat() + "Z",
        "updateDate": code.updated_at.isoformat() + "Z" if code.updated_at else None,
    }


# ---------------------------------------------------------------------------
# GET /smartlock — list all locks for account
# ---------------------------------------------------------------------------
@router.get("/smartlock")
def list_smartlocks(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    locks = db.query(SmartLock).filter(
        SmartLock.account_id == account.id,
        SmartLock.provider == "nuki",
    ).all()
    return [_to_nuki_lock(lock) for lock in locks]


# ---------------------------------------------------------------------------
# GET /smartlock/{smartlockId} — get single lock
# ---------------------------------------------------------------------------
@router.get("/smartlock/{smartlock_id}")
def get_smartlock(
    smartlock_id: int,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)
    return _to_nuki_lock(lock)


# ---------------------------------------------------------------------------
# PUT /smartlock/{smartlockId} — update lock name
# ---------------------------------------------------------------------------
@router.put("/smartlock/{smartlock_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_smartlock(
    smartlock_id: int,
    body: SmartLockUpdateRequest,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)
    if body.name:
        lock.name = body.name
        lock.updated_at = datetime.utcnow()
        db.add(lock)
        db.commit()
        db.refresh(lock)
        dispatch_event(db, lock, "DEVICE_CONFIG", build_nuki_config_payload(lock))
        dispatch_event(db, lock, "DEVICE_MASTERDATA", build_nuki_masterdata_payload(lock))


# ---------------------------------------------------------------------------
# POST /smartlock/{smartlockId}/action — lock, unlock, unlatch, etc.
# ---------------------------------------------------------------------------
@router.post("/smartlock/{smartlock_id}/action")
def smartlock_action(
    smartlock_id: int,
    body: SmartLockActionRequest,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)

    action_name = NUKI_ACTION_MAP.get(body.action)
    if not action_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Unknown action code: {body.action}")

    lock, action_log, performed = apply_action(db, lock, action_name, trigger=0)
    if performed and action_log is not None:
        dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, action_log))
        dispatch_event(
            db,
            lock,
            "DEVICE_STATUS",
            build_nuki_status_payload(lock, last_action=body.action, trigger=action_log.trigger),
        )
        sync_lock_timers(lock)
        return {"success": True, "performed": True, "message": f"Action '{action_name}' applied successfully"}

    return {"success": True, "performed": False, "message": f"Action '{action_name}' ignored because the device is already {lock.state}"}


# ---------------------------------------------------------------------------
# GET /smartlock/{smartlockId}/log — activity log
# ---------------------------------------------------------------------------
@router.get("/smartlock/{smartlock_id}/log")
def get_smartlock_log(
    smartlock_id: int,
    limit: int = Query(default=50, le=500),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)

    logs = db.query(ActionLog).filter(
        ActionLog.smart_lock_id == lock.id
    ).order_by(ActionLog.date.desc()).limit(limit).all()

    action_to_int = {"unlock": 1, "lock": 2, "unlatch": 3, "lock_n_go": 4, "lock_n_go_with_unlatch": 5}

    return [{
        "id": log.id,
        "smartlockId": lock.id,
        "date": log.date.isoformat() + "Z",
        "type": 1,
        "source": log.source if log.source is not None else (1 if log.trigger == 255 else 0),
        "action": action_to_int.get(log.action, 0),
        "actionName": log.action,
        "trigger": log.trigger,
        "state": NUKI_STATE_MAP.get(LockState(log.state_after), 255) if log.state_after else 255,
        "stateName": log.state_after or "unknown",
        "authId": log.auth_id,
        "success": log.success,
    } for log in logs]


# ---------------------------------------------------------------------------
# Keypad Codes (Nuki uses /smartlock/{id}/auth for keypad codes)
# ---------------------------------------------------------------------------
@router.get("/smartlock/{smartlock_id}/auth")
def list_keypad_codes(
    smartlock_id: int,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)
    codes = db.query(KeypadCode).filter(KeypadCode.smart_lock_id == lock.id).all()
    return [_serialize_auth(lock, code) for code in codes]


@router.put("/smartlock/{smartlock_id}/auth", status_code=status.HTTP_201_CREATED)
@router.post("/smartlock/{smartlock_id}/auth", status_code=status.HTTP_201_CREATED)
def create_keypad_code(
    smartlock_id: int,
    body: SmartLockAuthCreate,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)
    if not lock.has_keypad:
        raise HTTPException(status_code=400, detail="This smart lock does not have a keypad paired")
    validate_keypad_code_payload(
        db,
        lock_id=lock.id,
        code=str(body.code) if body.code is not None else None,
        allowed_from_date=body.allowedFromDate,
        allowed_until_date=body.allowedUntilDate,
        allowed_week_days=body.allowedWeekDays,
        allowed_from_time=body.allowedFromTime,
        allowed_until_time=body.allowedUntilTime,
    )

    code = KeypadCode(
        smart_lock_id=lock.id,
        code=str(body.code),
        name=body.name,
        type=body.type,
        enabled=body.enabled,
        allowed_from_date=body.allowedFromDate,
        allowed_until_date=body.allowedUntilDate,
        allowed_week_days=body.allowedWeekDays,
        allowed_from_time=body.allowedFromTime,
        allowed_until_time=body.allowedUntilTime,
        updated_at=datetime.utcnow(),
    )
    db.add(code)
    db.commit()
    db.refresh(code)
    dispatch_event(
        db,
        lock,
        "DEVICE_AUTHS",
        build_nuki_auth_payload(lock, code, deleted=False, updated_at=code.created_at),
    )
    return _serialize_auth(lock, code)


@router.post("/smartlock/{smartlock_id}/auth/{auth_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_keypad_code(
    smartlock_id: int,
    auth_id: int,
    body: SmartLockAuthCreate,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)
    code = db.query(KeypadCode).filter(
        KeypadCode.id == auth_id,
        KeypadCode.smart_lock_id == lock.id
    ).first()
    if not code:
        raise HTTPException(status_code=404, detail="Keypad code not found")
    next_code = str(body.code) if body.code is not None else code.code
    validate_keypad_code_payload(
        db,
        lock_id=lock.id,
        code=next_code,
        allowed_from_date=body.allowedFromDate,
        allowed_until_date=body.allowedUntilDate,
        allowed_week_days=body.allowedWeekDays,
        allowed_from_time=body.allowedFromTime,
        allowed_until_time=body.allowedUntilTime,
        exclude_id=code.id,
    )
    code.name = body.name
    code.enabled = body.enabled
    code.allowed_from_date = body.allowedFromDate
    code.allowed_until_date = body.allowedUntilDate
    code.allowed_week_days = body.allowedWeekDays
    code.allowed_from_time = body.allowedFromTime
    code.allowed_until_time = body.allowedUntilTime
    if body.code:
        code.code = str(body.code)
    code.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(code)
    dispatch_event(
        db,
        lock,
        "DEVICE_AUTHS",
        build_nuki_auth_payload(lock, code, deleted=False),
    )


@router.delete("/smartlock/{smartlock_id}/auth/{auth_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_keypad_code(
    smartlock_id: int,
    auth_id: int,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    account = get_account_from_bearer(db, authorization)
    lock = _get_lock_for_account(db, smartlock_id, account.id)
    code = db.query(KeypadCode).filter(
        KeypadCode.id == auth_id,
        KeypadCode.smart_lock_id == lock.id
    ).first()
    if not code:
        raise HTTPException(status_code=404, detail="Keypad code not found")
    payload = build_nuki_auth_payload(lock, code, deleted=True)
    db.delete(code)
    db.commit()
    dispatch_event(db, lock, "DEVICE_AUTHS", payload)
