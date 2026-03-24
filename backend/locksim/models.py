"""
SQLAlchemy ORM models for LockSim.
All providers share the same database tables.
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, Boolean, DateTime, Float, ForeignKey, Text, Enum
)
from sqlalchemy.orm import relationship
from locksim.database import Base
import enum


def new_id() -> str:
    return str(uuid.uuid4())


class Provider(str, enum.Enum):
    nuki = "nuki"
    igloohome = "igloohome"
    salto = "salto"
    vauban = "vauban"


class LockState(str, enum.Enum):
    uncalibrated = "uncalibrated"
    locked = "locked"
    unlocking = "unlocking"
    unlocked = "unlocked"
    locking = "locking"
    unlatched = "unlatched"
    unlatching = "unlatching"
    motor_blocked = "motor_blocked"
    undefined = "undefined"


class LockAction(str, enum.Enum):
    unlock = "unlock"
    lock = "lock"
    unlatch = "unlatch"
    lock_n_go = "lock_n_go"
    lock_n_go_with_unlatch = "lock_n_go_with_unlatch"


# ---------------------------------------------------------------------------
# Company — one tenant/company using the shared LockSim instance
# ---------------------------------------------------------------------------
class Company(Base):
    __tablename__ = "companies"

    id = Column(String, primary_key=True, default=new_id)
    name = Column(String, nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    users = relationship("User", back_populates="company", cascade="all, delete-orphan")
    accounts = relationship("Account", back_populates="company", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# User — dashboard user that belongs to a company
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=new_id)
    company_id = Column(String, ForeignKey("companies.id"), nullable=False)
    email = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="owner")
    created_at = Column(DateTime, default=datetime.utcnow)

    company = relationship("Company", back_populates="users")


# ---------------------------------------------------------------------------
# Account — one per simulated provider account
# ---------------------------------------------------------------------------
class Account(Base):
    __tablename__ = "accounts"

    id = Column(String, primary_key=True, default=new_id)
    company_id = Column(String, ForeignKey("companies.id"), nullable=True)
    name = Column(String, nullable=False)
    provider = Column(String, nullable=False, default=Provider.nuki)
    email = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    company = relationship("Company", back_populates="accounts")
    api_tokens = relationship("ApiToken", back_populates="account", cascade="all, delete-orphan")
    oauth_apps = relationship("OAuthApp", back_populates="account", cascade="all, delete-orphan")
    smart_locks = relationship("SmartLock", back_populates="account", cascade="all, delete-orphan")
    webhooks = relationship("Webhook", back_populates="account", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# ApiToken — API tokens that authenticates requests to the provider simulator
# ---------------------------------------------------------------------------
class ApiToken(Base):
    __tablename__ = "api_tokens"

    id = Column(String, primary_key=True, default=new_id)
    account_id = Column(String, ForeignKey("accounts.id"), nullable=False)
    token = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=False, default="Default Token")
    scopes = Column(String, nullable=True)   # comma-separated, e.g. "smartlock:read,smartlock:write"
    expires_at = Column(DateTime, nullable=True)  # None = never expires
    created_at = Column(DateTime, default=datetime.utcnow)

    account = relationship("Account", back_populates="api_tokens")


# ---------------------------------------------------------------------------
# OAuthApp — registered OAuth 2.0 applications
# ---------------------------------------------------------------------------
class OAuthApp(Base):
    __tablename__ = "oauth_apps"

    id = Column(String, primary_key=True, default=new_id)
    account_id = Column(String, ForeignKey("accounts.id"), nullable=False)
    client_id = Column(String, unique=True, nullable=False, default=new_id)
    client_secret = Column(String, nullable=False, default=new_id)
    name = Column(String, nullable=False)
    redirect_uris = Column(Text, nullable=True)   # JSON list of allowed redirect URIs
    created_at = Column(DateTime, default=datetime.utcnow)

    access_tokens = relationship("OAuthToken", back_populates="app", cascade="all, delete-orphan")
    account = relationship("Account", back_populates="oauth_apps")


# ---------------------------------------------------------------------------
# OAuthToken — access tokens issued via OAuth 2.0 flows
# ---------------------------------------------------------------------------
class OAuthToken(Base):
    __tablename__ = "oauth_tokens"

    id = Column(String, primary_key=True, default=new_id)
    app_id = Column(String, ForeignKey("oauth_apps.id"), nullable=False)
    access_token = Column(String, unique=True, nullable=False)
    refresh_token = Column(String, unique=True, nullable=True)
    token_type = Column(String, default="Bearer")
    scopes = Column(String, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    app = relationship("OAuthApp", back_populates="access_tokens")


# ---------------------------------------------------------------------------
# SmartLock — virtual lock device
# ---------------------------------------------------------------------------
class SmartLock(Base):
    __tablename__ = "smart_locks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(String, ForeignKey("accounts.id"), nullable=False)

    # Device identity
    name = Column(String, nullable=False, default="Virtual Lock")
    provider = Column(String, nullable=False, default=Provider.nuki)
    model = Column(String, nullable=False, default="Smart Lock 3.0 Pro")   # e.g. "Smart Lock 3.0 Pro"
    firmware_version = Column(String, nullable=False, default="3.5.8")
    hardware_version = Column(Integer, nullable=False, default=65536)
    serial_number = Column(String, nullable=False, default=new_id)
    favorite = Column(Boolean, default=False)
    admin_pin_state = Column(Integer, default=0)

    # Device state
    state = Column(String, nullable=False, default=LockState.locked)
    door_state = Column(Integer, nullable=True)   # 0=closed, 1=open (Nuki door sensor)
    battery_critical = Column(Boolean, default=False)
    battery_charge = Column(Integer, default=80)      # percentage
    battery_charging = Column(Boolean, default=False)
    night_mode = Column(Boolean, default=False)

    # Connectivity
    online = Column(Boolean, default=True)
    has_bridge = Column(Boolean, default=True)
    bridge_online = Column(Boolean, default=True)
    wifi_enabled = Column(Boolean, default=True)
    homekit_state = Column(Integer, default=0)
    matter_state = Column(Integer, default=0)

    # Features
    has_keypad = Column(Boolean, default=True)
    has_door_sensor = Column(Boolean, default=False)
    keypad_entry_action = Column(String, nullable=False, default="unlock")  # unlock | unlatch
    keypad_lock_mode = Column(String, nullable=False, default="do_not_lock")  # back_button | code | do_not_lock
    location_name = Column(String, nullable=False, default="")
    timezone_name = Column(String, nullable=False, default="UTC")
    latitude = Column(Float, default=0.0)
    longitude = Column(Float, default=0.0)
    auto_unlatch = Column(Boolean, default=False)
    lift_up_handle = Column(Boolean, default=False)
    pairing_enabled = Column(Boolean, default=True)
    button_enabled = Column(Boolean, default=True)
    led_enabled = Column(Boolean, default=True)
    led_brightness = Column(Integer, default=3)
    timezone_offset = Column(Integer, default=0)
    daylight_saving_mode = Column(Integer, default=1)
    timezone_id = Column(Integer, default=0)
    fob_paired = Column(Boolean, default=False)
    fob_action_1 = Column(Integer, default=0)
    fob_action_2 = Column(Integer, default=0)
    fob_action_3 = Column(Integer, default=0)
    single_lock = Column(Boolean, default=False)
    advertising_mode = Column(Integer, default=0)
    product_variant = Column(Integer, default=0)
    battery_type = Column(Integer, default=0)
    auto_lock = Column(Boolean, default=False)
    auto_lock_timeout = Column(Integer, default=0)
    auto_update_enabled = Column(Boolean, default=True)
    lng_timeout = Column(Integer, default=20)
    single_button_press_action = Column(Integer, default=1)
    double_button_press_action = Column(Integer, default=5)
    automatic_battery_type_detection = Column(Boolean, default=True)
    unlatch_duration = Column(Integer, default=5)
    detached_cylinder = Column(Boolean, default=False)
    total_degrees = Column(Integer, default=360)
    single_locked_position_offset_degrees = Column(Integer, default=0)
    unlocked_to_locked_transition_offset_degrees = Column(Integer, default=0)
    unlocked_position_offset_degrees = Column(Integer, default=0)
    locked_position_offset_degrees = Column(Integer, default=0)

    # Error injection
    error_mode = Column(String, nullable=True)       # None | "offline" | "jammed" | "rate_limited"
    action_delay_seconds = Column(Float, default=1.0)  # simulated action duration

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    account = relationship("Account", back_populates="smart_locks")
    keypad_codes = relationship("KeypadCode", back_populates="smart_lock", cascade="all, delete-orphan")
    action_logs = relationship("ActionLog", back_populates="smart_lock", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# KeypadCode — PIN codes for keypad access
# ---------------------------------------------------------------------------
class KeypadCode(Base):
    __tablename__ = "keypad_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    smart_lock_id = Column(Integer, ForeignKey("smart_locks.id"), nullable=False)
    code = Column(String, nullable=False)
    name = Column(String, nullable=False, default="Code")
    type = Column(Integer, default=13)      # 13 = pinCode (Nuki spec)
    enabled = Column(Boolean, default=True)
    allowed_from_date = Column(DateTime, nullable=True)
    allowed_until_date = Column(DateTime, nullable=True)
    allowed_week_days = Column(Integer, default=127) # Bitmask: 64=Mon, 32=Tue ... 1=Sun
    allowed_from_time = Column(Integer, nullable=True) # Minutes from midnight
    allowed_until_time = Column(Integer, nullable=True) # Minutes from midnight
    lock_count = Column(Integer, default=0)
    last_active_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)

    smart_lock = relationship("SmartLock", back_populates="keypad_codes")


# ---------------------------------------------------------------------------
# ActionLog — every operation on a lock
# ---------------------------------------------------------------------------
class ActionLog(Base):
    __tablename__ = "action_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    smart_lock_id = Column(Integer, ForeignKey("smart_locks.id"), nullable=False)
    action = Column(String, nullable=False)   # "lock", "unlock", "unlatch", etc.
    trigger = Column(Integer, default=0)      # 0=system, 1=manual, ... 255=keypad
    source = Column(Integer, default=0)       # 0=default, 1=keypad code, 2=fingerprint
    auth_id = Column(Integer, nullable=True)  # who performed the action
    state_before = Column(String, nullable=True)
    state_after = Column(String, nullable=True)
    success = Column(Boolean, default=True)
    error = Column(String, nullable=True)
    date = Column(DateTime, default=datetime.utcnow)

    smart_lock = relationship("SmartLock", back_populates="action_logs")


# ---------------------------------------------------------------------------
# Webhook — registered webhook endpoints per account
# ---------------------------------------------------------------------------
class Webhook(Base):
    __tablename__ = "webhooks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(String, ForeignKey("accounts.id"), nullable=False)
    url = Column(String, nullable=False)
    webhook_kind = Column(String, nullable=False, default="decentral")
    features = Column(Text, nullable=False, default='["DEVICE_STATUS"]')
    secret = Column(String, nullable=True)
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    account = relationship("Account", back_populates="webhooks")


# ---------------------------------------------------------------------------
# WebhookDelivery — captured webhook deliveries (the inspector store)
# ---------------------------------------------------------------------------
class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    webhook_id = Column(Integer, ForeignKey("webhooks.id", ondelete="CASCADE"), nullable=True)
    smart_lock_id = Column(Integer, nullable=True)
    feature = Column(String, nullable=True)
    url = Column(String, nullable=True)
    payload = Column(Text, nullable=False)   # JSON string
    response_status = Column(Integer, nullable=True)
    response_body = Column(Text, nullable=True)
    delivered_at = Column(DateTime, default=datetime.utcnow)
    success = Column(Boolean, default=True)


# ---------------------------------------------------------------------------
# RequestLog — all incoming HTTP requests (for the request inspector)
# ---------------------------------------------------------------------------
class RequestLog(Base):
    __tablename__ = "request_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    method = Column(String, nullable=False)
    path = Column(String, nullable=False)
    query_string = Column(String, nullable=True)
    request_headers = Column(Text, nullable=True)  # JSON
    request_body = Column(Text, nullable=True)
    response_status = Column(Integer, nullable=True)
    response_body = Column(Text, nullable=True)
    account_id = Column(String, nullable=True)
    company_id = Column(String, nullable=True)
    provider = Column(String, nullable=True)
    duration_ms = Column(Float, nullable=True)
    logged_at = Column(DateTime, default=datetime.utcnow)
