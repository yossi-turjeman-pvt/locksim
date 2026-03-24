"""
In-process timers for simulated lock follow-up behavior such as auto-lock.
"""
import math
import threading
from datetime import datetime

from locksim.database import SessionLocal
from locksim.models import ActionLog, SmartLock
from locksim.core.webhook_dispatcher import build_nuki_log_payload, build_nuki_status_payload, dispatch_event

_timers = {}
_timers_lock = threading.Lock()


def sync_lock_timers(lock: SmartLock):
    if lock.state == "unlatched" and int(lock.unlatch_duration or 0) > 0:
        _schedule_timer(lock.id, "unlatch_release", int(lock.unlatch_duration), _run_unlatch_release)
    else:
        cancel_lock_timer(lock.id, "unlatch_release")

    if lock.auto_lock and lock.state == "unlocked" and int(lock.auto_lock_timeout or 0) > 0:
        _schedule_timer(lock.id, "auto_lock", int(lock.auto_lock_timeout), _run_auto_lock)
    else:
        cancel_lock_timer(lock.id, "auto_lock")


def bootstrap_lock_timers():
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        timer_plan = []
        for lock in db.query(SmartLock).all():
            if lock.state == "unlatched" and int(lock.unlatch_duration or 0) > 0:
                elapsed = max(0.0, (now - (lock.updated_at or now)).total_seconds())
                remaining = max(0.0, float(lock.unlatch_duration) - elapsed)
                timer_plan.append((lock.id, "unlatch_release", remaining))
            elif lock.auto_lock and lock.state == "unlocked" and int(lock.auto_lock_timeout or 0) > 0:
                elapsed = max(0.0, (now - (lock.updated_at or now)).total_seconds())
                remaining = max(0.0, float(lock.auto_lock_timeout) - elapsed)
                timer_plan.append((lock.id, "auto_lock", remaining))
    finally:
        db.close()

    for lock_id, timer_name, remaining in timer_plan:
        if remaining <= 0:
            if timer_name == "unlatch_release":
                _run_unlatch_release(lock_id)
            elif timer_name == "auto_lock":
                _run_auto_lock(lock_id)
            continue
        _schedule_timer(lock_id, timer_name, max(1, math.ceil(remaining)), _run_unlatch_release if timer_name == "unlatch_release" else _run_auto_lock)


def cancel_lock_timer(lock_id: int, timer_name: str):
    key = (lock_id, timer_name)
    with _timers_lock:
        timer = _timers.pop(key, None)
    if timer:
        timer.cancel()


def cancel_all_timers():
    with _timers_lock:
        timers = list(_timers.values())
        _timers.clear()
    for timer in timers:
        timer.cancel()


def _schedule_timer(lock_id: int, timer_name: str, delay_seconds: int, callback):
    key = (lock_id, timer_name)
    cancel_lock_timer(lock_id, timer_name)
    timer = threading.Timer(delay_seconds, callback, args=[lock_id])
    timer.daemon = True
    with _timers_lock:
        _timers[key] = timer
    timer.start()


def _run_auto_lock(lock_id: int):
    key = (lock_id, "auto_lock")
    try:
        db = SessionLocal()
        lock = db.query(SmartLock).filter(SmartLock.id == lock_id).first()
        if not lock:
            return
        if not (lock.auto_lock and lock.state == "unlocked" and lock.online and int(lock.auto_lock_timeout or 0) > 0):
            return

        state_before = lock.state
        lock.state = "locked"
        lock.updated_at = datetime.utcnow()
        db.add(lock)

        action_log = ActionLog(
            smart_lock_id=lock.id,
            action="lock",
            trigger=6,
            source=0,
            state_before=state_before,
            state_after="locked",
            success=True,
            date=datetime.utcnow(),
        )
        db.add(action_log)
        db.commit()
        db.refresh(lock)
        db.refresh(action_log)

        dispatch_event(db, lock, "DEVICE_LOGS", build_nuki_log_payload(lock, action_log))
        dispatch_event(db, lock, "DEVICE_STATUS", build_nuki_status_payload(lock, last_action=2, trigger=6))
    finally:
        with _timers_lock:
            _timers.pop(key, None)
        try:
            db.close()
        except Exception:
            pass


def _run_unlatch_release(lock_id: int):
    key = (lock_id, "unlatch_release")
    try:
        db = SessionLocal()
        lock = db.query(SmartLock).filter(SmartLock.id == lock_id).first()
        if not lock:
            return
        if not (lock.state == "unlatched" and int(lock.unlatch_duration or 0) > 0):
            return

        lock.state = "unlocked"
        lock.updated_at = datetime.utcnow()
        db.add(lock)
        db.commit()
        db.refresh(lock)

        dispatch_event(db, lock, "DEVICE_STATUS", build_nuki_status_payload(lock, last_action=3))
        sync_lock_timers(lock)
    finally:
        with _timers_lock:
            _timers.pop(key, None)
        try:
            db.close()
        except Exception:
            pass
