"""
Keypad auth validation and usage helpers based on documented Nuki Web API rules.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from locksim.models import KeypadCode

NUKI_WEEKDAY_MASKS = {
    0: 64,  # Monday
    1: 32,  # Tuesday
    2: 16,  # Wednesday
    3: 8,   # Thursday
    4: 4,   # Friday
    5: 2,   # Saturday
    6: 1,   # Sunday
}


def normalize_utc_naive(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def validate_keypad_code_payload(
    db: Session,
    *,
    lock_id: int,
    code: Optional[str],
    allowed_from_date: Optional[datetime],
    allowed_until_date: Optional[datetime],
    allowed_week_days: int,
    allowed_from_time: Optional[int],
    allowed_until_time: Optional[int],
    exclude_id: Optional[int] = None,
):
    if not code:
        raise HTTPException(status_code=400, detail="Keypad codes require a code value")

    _validate_keypad_code_value(code)
    _validate_schedule(
        allowed_from_date=allowed_from_date,
        allowed_until_date=allowed_until_date,
        allowed_week_days=allowed_week_days,
        allowed_from_time=allowed_from_time,
        allowed_until_time=allowed_until_time,
    )
    _ensure_unique_code(db, lock_id=lock_id, code=code, exclude_id=exclude_id)


def resolve_keypad_auth_state(
    auth: KeypadCode,
    when: Optional[datetime] = None,
    *,
    timezone_offset_minutes: int = 0,
) -> tuple[bool, Optional[str]]:
    occurred_at = normalize_utc_naive(when or datetime.utcnow())
    local_occurrence = occurred_at + timedelta(minutes=timezone_offset_minutes or 0)

    if not auth.enabled:
        return False, "This keypad code is disabled."

    allowed_from_date = normalize_utc_naive(auth.allowed_from_date)
    allowed_until_date = normalize_utc_naive(auth.allowed_until_date)
    if allowed_from_date and occurred_at < allowed_from_date:
        return False, "This keypad code is not active yet."
    if allowed_until_date and occurred_at > allowed_until_date:
        return False, "This keypad code has expired."

    if auth.allowed_from_time is not None or auth.allowed_until_time is not None:
        if auth.allowed_from_time is None or auth.allowed_until_time is None:
            return False, "This keypad code has an incomplete recurring schedule."
        if not auth.allowed_week_days:
            return False, "This keypad code is not allowed on any weekday."
        weekday_mask = NUKI_WEEKDAY_MASKS[local_occurrence.weekday()]
        if (auth.allowed_week_days & weekday_mask) == 0:
            return False, "This keypad code is not allowed today."
        current_minutes = local_occurrence.hour * 60 + local_occurrence.minute
        if current_minutes < auth.allowed_from_time or current_minutes > auth.allowed_until_time:
            return False, "This keypad code is outside the allowed time window."

    return True, None


def touch_keypad_auth(auth: KeypadCode, when: Optional[datetime] = None):
    auth.lock_count = int(auth.lock_count or 0) + 1
    auth.last_active_date = normalize_utc_naive(when or datetime.utcnow())


def _validate_keypad_code_value(code: str):
    if not code.isdigit():
        raise HTTPException(status_code=400, detail="Keypad codes must contain digits only")
    if len(code) != 6:
        raise HTTPException(status_code=400, detail="Keypad codes must be exactly 6 digits")
    if "0" in code:
        raise HTTPException(status_code=400, detail="Keypad codes cannot contain 0")
    if code.startswith("12"):
        raise HTTPException(status_code=400, detail="Keypad codes must not start with 12")


def _validate_schedule(
    *,
    allowed_from_date: Optional[datetime],
    allowed_until_date: Optional[datetime],
    allowed_week_days: int,
    allowed_from_time: Optional[int],
    allowed_until_time: Optional[int],
):
    if allowed_from_date and allowed_until_date:
        start = normalize_utc_naive(allowed_from_date)
        end = normalize_utc_naive(allowed_until_date)
        if start >= end:
            raise HTTPException(status_code=400, detail="allowedUntilDate must be after allowedFromDate")

    has_time_window = allowed_from_time is not None or allowed_until_time is not None
    if has_time_window and (allowed_from_time is None or allowed_until_time is None):
        raise HTTPException(status_code=400, detail="Recurring schedules require both allowedFromTime and allowedUntilTime")
    if allowed_week_days < 0 or allowed_week_days > 127:
        raise HTTPException(status_code=400, detail="allowedWeekDays must be between 0 and 127")
    if has_time_window:
        if allowed_week_days == 0:
            raise HTTPException(status_code=400, detail="Recurring schedules require at least one allowed weekday")
        if not 0 <= allowed_from_time <= 1439 or not 0 <= allowed_until_time <= 1439:
            raise HTTPException(status_code=400, detail="allowedFromTime and allowedUntilTime must be between 0 and 1439")
        if allowed_from_time >= allowed_until_time:
            raise HTTPException(status_code=400, detail="Recurring schedules must stay within a single day")


def _ensure_unique_code(db: Session, *, lock_id: int, code: str, exclude_id: Optional[int]):
    query = db.query(KeypadCode).filter(
        KeypadCode.smart_lock_id == lock_id,
        KeypadCode.code == code,
    )
    if exclude_id is not None:
        query = query.filter(KeypadCode.id != exclude_id)
    if query.first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Keypad code already exists on this device")
