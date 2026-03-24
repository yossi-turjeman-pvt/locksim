"""
Lock state machine for LockSim.
Enforces valid state transitions and applies actions.
"""
from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from locksim.models import SmartLock, ActionLog, LockState


# Valid state transitions per action
_TRANSITIONS = {
    "unlock": {
        LockState.locked: LockState.unlocked,
        LockState.locking: LockState.unlocked,   # interrupt locking
    },
    "lock": {
        LockState.unlocked: LockState.locked,
        LockState.unlocking: LockState.locked,   # interrupt unlocking
    },
    "unlatch": {
        LockState.locked: LockState.unlatched,
        LockState.unlocked: LockState.unlatched,
    },
    "lock_n_go": {
        LockState.unlocked: LockState.locked,
        LockState.locked: LockState.locked,
    },
    "lock_n_go_with_unlatch": {
        LockState.unlocked: LockState.unlatched,
        LockState.locked: LockState.unlatched,
    },
}

# Nuki action integer codes -> string names
NUKI_ACTION_MAP = {
    1: "unlock",
    2: "lock",
    3: "unlatch",
    4: "lock_n_go",
    5: "lock_n_go_with_unlatch",
}

# Nuki state integer codes
NUKI_STATE_MAP = {
    LockState.uncalibrated: 0,
    LockState.locked: 1,
    LockState.unlocking: 2,
    LockState.unlocked: 3,
    LockState.locking: 4,
    LockState.unlatched: 5,
    LockState.unlatching: 6,
    LockState.motor_blocked: 254,
    LockState.undefined: 255,
}


def apply_action(
    db: Session,
    lock: SmartLock,
    action: str,
    auth_id: Optional[int] = None,
    trigger: int = 0,
    source: Optional[int] = None,
    occurred_at: Optional[datetime] = None,
):
    """
    Apply an action to a lock, verify it's valid, persist state change.
    Raises 403 if lock is in error mode, 400 if action is invalid.
    Returns the updated lock.
    """
    source = 1 if source is None and trigger == 255 else (source or 0)

    # Check error injection first
    if lock.error_mode == "offline" or not lock.online:
        action_log = _log_action(
            db,
            lock,
            action,
            auth_id,
            trigger=trigger,
            source=source,
            success=False,
            error="device_unavailable",
            date=occurred_at,
        )
        db.commit()
        db.refresh(action_log)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"statusCode": 2, "detailCode": 1, "details": "Device offline"}
        )
    if lock.error_mode == "jammed":
        action_log = _log_action(
            db,
            lock,
            action,
            auth_id,
            trigger=trigger,
            source=source,
            success=False,
            error="motor_blocked",
            date=occurred_at,
        )
        db.commit()
        db.refresh(action_log)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"statusCode": 254, "detailCode": 0, "details": "Motor blocked"}
        )
    if lock.error_mode == "rate_limited":
        action_log = _log_action(
            db,
            lock,
            action,
            auth_id,
            trigger=trigger,
            source=source,
            success=False,
            error="rate_limited",
            date=occurred_at,
        )
        db.commit()
        db.refresh(action_log)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded"
        )

    current_state = LockState(lock.state)

    # Nuki tolerates redundant lock/unlock requests as a no-op from the UI.
    if (action == "unlock" and current_state == LockState.unlocked) or (action == "lock" and current_state == LockState.locked):
        return lock, None, False

    transitions = _TRANSITIONS.get(action, {})

    if current_state not in transitions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Action '{action}' not valid from state '{current_state}'"
        )

    new_state = transitions[current_state]
    state_before = lock.state
    lock.state = new_state
    lock.updated_at = datetime.utcnow()
    db.add(lock)

    action_log = _log_action(
        db,
        lock,
        action,
        auth_id,
        trigger=trigger,
        source=source,
        state_before=state_before,
        state_after=new_state,
        success=True,
        date=occurred_at,
    )

    db.commit()
    db.refresh(lock)
    db.refresh(action_log)
    return lock, action_log, True


def _log_action(
    db: Session,
    lock: SmartLock,
    action: str,
    auth_id: Optional[int],
    trigger: int = 0,
    source: int = 0,
    state_before: str = None,
    state_after: str = None,
    success: bool = True,
    error: str = None,
    date: Optional[datetime] = None,
):
    log = ActionLog(
        smart_lock_id=lock.id,
        action=action,
        trigger=trigger,
        source=source,
        auth_id=auth_id,
        state_before=state_before or lock.state,
        state_after=state_after,
        success=success,
        error=error,
        date=date or datetime.utcnow(),
    )
    db.add(log)
    db.flush()
    return log
