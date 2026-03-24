"""
Webhook dispatcher for LockSim.
Builds Nuki-like webhook payloads and forwards them to matching webhooks.
"""
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from locksim.core.state_machine import NUKI_ACTION_MAP, NUKI_STATE_MAP
from locksim.models import ActionLog, KeypadCode, LockState, SmartLock, Webhook, WebhookDelivery

logger = logging.getLogger(__name__)

NUKI_WEBHOOK_FEATURES = (
    "DEVICE_STATUS",
    "DEVICE_MASTERDATA",
    "DEVICE_CONFIG",
    "DEVICE_LOGS",
    "DEVICE_AUTHS",
    "ACCOUNT_USER",
)

ACTION_NAME_TO_CODE = {name: code for code, name in NUKI_ACTION_MAP.items()}
ERROR_TO_COMPLETION_STATE = {
    "motor_blocked": 1,
    "device_unavailable": 255,
    "rate_limited": 254,
    "rejected": 9,
}

SMARTLOCK_ACTION_CHOICES = {0, 1, 2, 3, 4, 5, 6}


def dispatch_event(db: Session, lock: SmartLock, feature: str, payload: dict):
    """
    Fire a webhook event for all matching webhooks on the lock's account.
    If no webhooks are configured, the payload is still stored for the inspector.
    """
    payload_str = _json_body(payload)
    webhooks = db.query(Webhook).filter(
        Webhook.account_id == lock.account_id,
        Webhook.enabled == True,
    ).all()
    matching_webhooks = [webhook for webhook in webhooks if feature in get_webhook_features(webhook)]

    if not webhooks:
        _store_delivery(
            db,
            webhook_id=None,
            smart_lock_id=lock.id,
            feature=feature,
            url=None,
            payload=payload_str,
            response_status=None,
            response_body=None,
            success=True,
        )
        db.commit()
        return

    for webhook in matching_webhooks:
        response_status = None
        response_body = None
        success = True

        if webhook.url:
            headers = {"Content-Type": "application/json"}
            if webhook.webhook_kind == "decentral" and webhook.secret:
                headers["X-Nuki-Signature-SHA256"] = build_signature(webhook.secret, payload_str)
            try:
                with httpx.Client(timeout=5.0) as client:
                    resp = client.post(webhook.url, content=payload_str, headers=headers)
                    response_status = resp.status_code
                    response_body = resp.text[:2000]
                    success = resp.status_code in (200, 202, 204)
            except Exception as exc:
                logger.warning(f"Webhook delivery failed to {webhook.url}: {exc}")
                success = False
                response_body = str(exc)

        _store_delivery(
            db,
            webhook_id=webhook.id,
            smart_lock_id=lock.id,
            feature=feature,
            url=webhook.url,
            payload=payload_str,
            response_status=response_status,
            response_body=response_body,
            success=success,
        )

    db.commit()


def build_signature(secret: str, payload: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def get_webhook_features(webhook: Webhook) -> list[str]:
    try:
        features = json.loads(webhook.features or "[]")
    except json.JSONDecodeError:
        features = []
    return [feature for feature in features if feature in NUKI_WEBHOOK_FEATURES] or ["DEVICE_STATUS"]


def build_nuki_status_payload(
    lock: SmartLock,
    *,
    last_action: Optional[int] = None,
    trigger: Optional[int] = None,
) -> dict:
    state = {
        "mode": 2,
        "state": NUKI_STATE_MAP.get(LockState(lock.state), 255),
        "batteryCritical": bool(lock.battery_critical),
        "batteryCharging": bool(lock.battery_charging),
        "batteryCharge": int(lock.battery_charge or 0),
        "keypadBatteryCritical": False,
        "doorsensorBatteryCritical": False,
        "doorState": lock.door_state if lock.door_state is not None else 0,
        "ringToOpenTimer": 0,
        "nightMode": bool(lock.night_mode),
    }
    if trigger is not None:
        state["trigger"] = trigger
    if last_action is not None:
        state["lastAction"] = last_action

    return {
        "feature": "DEVICE_STATUS",
        "smartlockId": lock.id,
        "state": state,
        "serverState": 0 if lock.online else 4,
        "adminPinState": 0,
    }


def build_nuki_config_payload(lock: SmartLock) -> dict:
    return {
        "feature": "DEVICE_CONFIG",
        "smartlockId": lock.id,
        "config": {
            "name": lock.name,
            "latitude": float(lock.latitude or 0.0),
            "longitude": float(lock.longitude or 0.0),
            "autoUnlock": False,
            "autoUnlatch": bool(lock.auto_unlatch),
            "liftUpHandle": bool(lock.lift_up_handle),
            "pairingEnabled": bool(lock.pairing_enabled),
            "buttonEnabled": bool(lock.button_enabled),
            "ledEnabled": bool(lock.led_enabled),
            "ledBrightness": int(lock.led_brightness or 0),
            "timezoneOffset": int(lock.timezone_offset or 0),
            "daylightSavingMode": int(lock.daylight_saving_mode or 0),
            "fobPaired": bool(lock.fob_paired),
            "fobAction1": int(lock.fob_action_1 or 0),
            "fobAction2": int(lock.fob_action_2 or 0),
            "fobAction3": int(lock.fob_action_3 or 0),
            "singleLock": bool(lock.single_lock),
            "advertisingMode": int(lock.advertising_mode or 0),
            "hasDoorSensor": lock.has_door_sensor,
            "hasKeypad": lock.has_keypad,
            "keypadPaired": lock.has_keypad,
            "keypad2Paired": False,
            "homekitState": int(lock.homekit_state or 0),
            "matterState": int(lock.matter_state or 0),
            "timezoneId": int(lock.timezone_id or 0),
            "deviceType": _device_type(lock),
            "wifiEnabled": bool(lock.wifi_enabled),
            "productVariant": int(lock.product_variant or 0),
        },
        "advancedConfig": {
            "totalDegrees": int(lock.total_degrees or 0),
            "singleLockedPositionOffsetDegrees": int(lock.single_locked_position_offset_degrees or 0),
            "unlockedToLockedTransitionOffsetDegrees": int(lock.unlocked_to_locked_transition_offset_degrees or 0),
            "unlockedPositionOffsetDegrees": int(lock.unlocked_position_offset_degrees or 0),
            "lockedPositionOffsetDegrees": int(lock.locked_position_offset_degrees or 0),
            "detachedCylinder": bool(lock.detached_cylinder),
            "batteryType": int(lock.battery_type or 0),
            "autoLock": bool(lock.auto_lock),
            "autoLockTimeout": int(lock.auto_lock_timeout or 0),
            "autoUpdateEnabled": bool(lock.auto_update_enabled),
            "lngTimeout": int(lock.lng_timeout or 0),
            "singleButtonPressAction": _valid_action(lock.single_button_press_action),
            "doubleButtonPressAction": _valid_action(lock.double_button_press_action),
            "automaticBatteryTypeDetection": bool(lock.automatic_battery_type_detection),
            "unlatchDuration": int(lock.unlatch_duration or 0),
        },
    }


def build_nuki_masterdata_payload(lock: SmartLock) -> dict:
    return {
        "feature": "DEVICE_MASTERDATA",
        "smartlockId": lock.id,
        "accountId": lock.account_id,
        "type": _root_type(lock),
        "authId": 1,
        "name": lock.name,
        "favorite": bool(lock.favorite),
        "firmwareVersion": _version_to_int(lock.firmware_version),
        "hardwareVersion": int(lock.hardware_version or 0),
        "serverState": 0 if lock.online else 4,
        "adminPinState": int(lock.admin_pin_state or 0),
        "creationDate": _isoformat(lock.created_at),
        "updateDate": _isoformat(lock.updated_at or lock.created_at),
    }


def build_nuki_log_payload(lock: SmartLock, action_log: ActionLog, auth_name: str = "") -> dict:
    source = action_log.source if action_log.source is not None else (1 if action_log.trigger == 255 else 0)
    payload = {
        "id": _object_id(action_log.date, f"log:{lock.id}:{action_log.id}"),
        "smartlockId": lock.id,
        "deviceType": _device_type(lock),
        "name": auth_name,
        "action": ACTION_NAME_TO_CODE.get(action_log.action, 0),
        "trigger": action_log.trigger if action_log.trigger is not None else 0,
        "state": 0 if action_log.success else ERROR_TO_COMPLETION_STATE.get(action_log.error, 255),
        "autoUnlock": False,
        "date": _isoformat(action_log.date),
        "source": source,
    }
    if action_log.auth_id is not None:
        payload["authId"] = action_log.auth_id
    if action_log.error:
        payload["error"] = action_log.error

    return {
        "feature": "DEVICE_LOGS",
        "smartlockLog": payload,
    }


def build_nuki_auth_payload(
    lock: SmartLock,
    code: KeypadCode,
    *,
    deleted: bool,
    updated_at: Optional[datetime] = None,
) -> dict:
    auth = {
        "id": _object_id(code.created_at, f"auth:{lock.id}:{code.id}"),
        "smartlockId": lock.id,
        "authId": code.id,
        "type": code.type,
        "name": code.name,
        "enabled": code.enabled,
        "remoteAllowed": False,
        "lockCount": int(code.lock_count or 0),
        "creationDate": _isoformat(code.created_at),
        "updateDate": _isoformat(updated_at or code.updated_at or datetime.utcnow()),
    }
    if code.code:
        auth["code"] = int(code.code)
    if code.allowed_from_date is not None:
        auth["allowedFromDate"] = _isoformat(code.allowed_from_date)
    if code.allowed_until_date is not None:
        auth["allowedUntilDate"] = _isoformat(code.allowed_until_date)
    if code.allowed_week_days is not None:
        auth["allowedWeekDays"] = code.allowed_week_days
    if code.allowed_from_time is not None:
        auth["allowedFromTime"] = code.allowed_from_time
    if code.allowed_until_time is not None:
        auth["allowedUntilTime"] = code.allowed_until_time
    if code.last_active_date is not None:
        auth["lastActiveDate"] = _isoformat(code.last_active_date)

    return {
        "feature": "DEVICE_AUTHS",
        "deleted": deleted,
        "smartlockAuth": auth,
    }


def infer_last_action_from_state(state: Optional[str]) -> Optional[int]:
    return {
        "unlocked": 1,
        "locked": 2,
        "unlatched": 3,
    }.get(state)


def _store_delivery(
    db: Session,
    *,
    webhook_id: Optional[int],
    smart_lock_id: int,
    feature: str,
    url: Optional[str],
    payload: str,
    response_status: Optional[int],
    response_body: Optional[str],
    success: bool,
):
    db.add(
        WebhookDelivery(
            webhook_id=webhook_id,
            smart_lock_id=smart_lock_id,
            feature=feature,
            url=url,
            payload=payload,
            response_status=response_status,
            response_body=response_body,
            delivered_at=datetime.utcnow(),
            success=success,
        )
    )


def _device_type(lock: SmartLock) -> int:
    model = (lock.model or "").lower()
    if "opener" in model:
        return 2
    if "smart door" in model or model.startswith("smartdoor"):
        return 3
    if "smart lock 5" in model:
        return 5
    if "smart lock 3" in model or "smart lock 4" in model:
        return 4
    return 0


def _root_type(lock: SmartLock) -> int:
    model = (lock.model or "").lower()
    if "opener" in model:
        return 2
    if "smart door" in model or model.startswith("smartdoor"):
        return 3
    return 0


def _object_id(dt: Optional[datetime], seed: str) -> str:
    timestamp = int((dt or datetime.utcnow()).timestamp())
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()
    return f"{timestamp:08x}{digest[:16]}"


def _isoformat(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _version_to_int(value) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        pass
    parts = str(value).split(".")
    if len(parts) >= 3 and all(part.isdigit() for part in parts[:3]):
        major, minor, patch = (int(part) for part in parts[:3])
        return (major << 16) + (minor << 8) + patch
    return 0


def _valid_action(value: Optional[int]) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed in SMARTLOCK_ACTION_CHOICES else 0


def _json_body(payload: dict) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
