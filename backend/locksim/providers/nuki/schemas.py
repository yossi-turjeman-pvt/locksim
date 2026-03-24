"""
Pydantic schemas for the Nuki Web API simulator.
These match the real Nuki API response/request shapes as closely as possible.
Based on: https://api.nuki.io (Swagger spec)
"""
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Lock State response shape (matches Nuki /smartlock GET)
# ---------------------------------------------------------------------------
class NukiSmartLockState(BaseModel):
    mode: int = 2
    state: int
    stateName: str
    batteryCritical: bool = False
    batteryCharging: bool = False
    batteryCharge: int = 80
    keypadBatteryCritical: Optional[bool] = None
    doorsensorState: Optional[int] = None
    doorsensorStateName: Optional[str] = None


class NukiSmartLockConfig(BaseModel):
    name: str
    latitude: float = 0.0
    longitude: float = 0.0
    autoUnlock: bool = False
    autoLock: bool = False
    autoLockTimeout: int = 0
    buttonEnabled: bool = True
    ledEnabled: bool = True
    ledBrightness: int = 3
    timezoneOffset: int = 0
    daylightSavingMode: int = 0
    hasDoorSensor: bool = False
    hasKeypad: bool = True


class NukiSmartLock(BaseModel):
    smartlockId: int
    accountId: str
    type: int = 0          # 0 = Smart Lock
    lmType: int = 0
    name: str
    authId: int = 1
    firmwareVersion: str
    serverState: int = 0   # 0 = online
    adminPinState: int = 0
    virtualDevice: bool = True   # Always true for LockSim devices
    creationDate: str
    updateDate: str
    state: NukiSmartLockState
    config: NukiSmartLockConfig

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class SmartLockActionRequest(BaseModel):
    action: int = Field(..., ge=1, le=5,
                        description="1=unlock, 2=lock, 3=unlatch, 4=lock'n'go, 5=lock'n'go+unlatch")
    option: Optional[int] = None


class SmartLockUpdateRequest(BaseModel):
    name: Optional[str] = None


# ---------------------------------------------------------------------------
# Keypad code schemas
# ---------------------------------------------------------------------------
class KeypadCodeCreate(BaseModel):
    code: int = Field(..., description="6-digit keypad code")
    name: str = Field(..., max_length=100)
    type: int = Field(13, description="13 = pinCode")
    enabled: bool = True
    allowed_from_date: Optional[datetime] = Field(None, alias="allowedFromDate")
    allowed_until_date: Optional[datetime] = Field(None, alias="allowedUntilDate")
    allowed_week_days: int = Field(127, alias="allowedWeekDays")
    allowed_from_time: Optional[int] = Field(None, alias="allowedFromTime")
    allowed_until_time: Optional[int] = Field(None, alias="allowedUntilTime")

    class Config:
        populate_by_name = True


class KeypadCodeResponse(BaseModel):
    id: int
    smartlockId: int
    code: int
    name: str
    type: int
    enabled: bool
    allowedFromDate: Optional[datetime] = None
    allowedUntilDate: Optional[datetime] = None
    allowedWeekDays: int = 127
    allowedFromTime: Optional[int] = None
    allowedUntilTime: Optional[int] = None
    creationDate: datetime

    class Config:
        from_attributes = True
        alias_generator = lambda string: ''.join([string.split('_')[0]] + [word.capitalize() for word in string.split('_')[1:]])
        populate_by_name = True


# ---------------------------------------------------------------------------
# Auth (keypad authorizations) schemas
# ---------------------------------------------------------------------------
class SmartLockAuthCreate(BaseModel):
    name: str
    type: int = Field(13, description="13 = pinCode")
    code: Optional[int] = None
    allowedFromDate: Optional[datetime] = None
    allowedUntilDate: Optional[datetime] = None
    allowedWeekDays: int = 127
    allowedFromTime: Optional[int] = None
    allowedUntilTime: Optional[int] = None
    enabled: bool = True


class SmartLockAuthResponse(BaseModel):
    id: int
    smartlockId: int
    name: str
    type: int
    code: Optional[int] = None
    enabled: bool
    allowedFromDate: Optional[datetime] = None
    allowedUntilDate: Optional[datetime] = None
    allowedWeekDays: int = 127
    allowedFromTime: Optional[int] = None
    allowedUntilTime: Optional[int] = None
    creationDate: datetime

    class Config:
        from_attributes = True
        alias_generator = lambda string: ''.join([string.split('_')[0]] + [word.capitalize() for word in string.split('_')[1:]])
        populate_by_name = True


# ---------------------------------------------------------------------------
# Activity log schemas
# ---------------------------------------------------------------------------
class LogEntry(BaseModel):
    id: int
    smartlockId: int
    date: datetime
    type: int = 1
    source: int = 0
    action: int
    actionName: str
    trigger: int = 1
    state: int
    stateName: str
    authId: Optional[int] = None

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# OAuth
# ---------------------------------------------------------------------------
class OAuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    refresh_token: Optional[str] = None
    scope: Optional[str] = None
