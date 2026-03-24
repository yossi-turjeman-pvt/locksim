"""
Integration tests for the Nuki API simulator.
Run with: pytest tests/ -v
"""
import hashlib
import hmac
import json
import time

import pytest
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from locksim.core import webhook_dispatcher
from locksim.core import device_scheduler
from locksim.main import app
from locksim.database import Base, get_db
from locksim.models import Account, ApiToken, SmartLock

# Use an in-memory SQLite DB for testing
SQLALCHEMY_TEST_URL = "sqlite:///./test.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def setup_db():
    device_scheduler.cancel_all_timers()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    device_scheduler.cancel_all_timers()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def dashboard_session(setup_db):
    response = client.post(
        "/mgmt/auth/register",
        json={
            "company_name": "Acme Demo Co",
            "email": "owner@acme-demo.test",
            "password": "secret123",
        },
    )
    assert response.status_code == 201, response.text
    yield


app.dependency_overrides[get_db] = override_get_db
device_scheduler.SessionLocal = TestingSessionLocal
client = TestClient(app)


def _create_account_and_token():
    """Helper: create a test account and return (account, token_string)."""
    r = client.post("/mgmt/accounts", json={"name": "Test", "email": "test@locksim.io", "provider": "nuki"})
    assert r.status_code == 201, r.text
    account = r.json()
    # Get the auto-created token
    tokens = client.get(f"/mgmt/accounts/{account['id']}/tokens").json()
    return account, tokens[0]["token"]


def _create_lock(account_id: str) -> dict:
    r = client.post("/mgmt/devices", json={"account_id": account_id, "name": "Front Door", "model": "Smart Lock 3.0 Pro"})
    assert r.status_code == 201, r.text
    return r.json()


def _register_decentral_webhook(token: str, features: list[str]) -> dict:
    response = client.put(
        "/api/decentralWebhook",
        json={"webhookUrl": "https://hooks.example.test/nuki", "webhookFeatures": features},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _mock_webhook_client(monkeypatch, deliveries):
    class FakeWebhookClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, content=None, headers=None, **kwargs):
            deliveries.append({"url": url, "content": content, "headers": headers or {}})
            request = httpx.Request("POST", url, content=content, headers=headers)
            return httpx.Response(204, request=request, text="")

    monkeypatch.setattr(webhook_dispatcher.httpx, "Client", FakeWebhookClient)


# ===========================================================================
# Health
# ===========================================================================
def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ===========================================================================
# Management API — Accounts
# ===========================================================================
def test_create_account():
    r = client.post("/mgmt/accounts", json={"name": "Acme PMS", "email": "acme@pm.com", "provider": "nuki"})
    assert r.status_code == 201
    data = r.json()
    assert data["name"] == "Acme PMS"
    assert data["provider"] == "nuki"


def test_create_account_duplicate_email():
    client.post("/mgmt/accounts", json={"name": "A", "email": "dup@test.com", "provider": "nuki"})
    r = client.post("/mgmt/accounts", json={"name": "B", "email": "dup@test.com", "provider": "nuki"})
    assert r.status_code == 400


def test_auto_api_token_on_account_creation():
    r = client.post("/mgmt/accounts", json={"name": "Auto", "email": "auto@test.com", "provider": "nuki"})
    account = r.json()
    tokens = client.get(f"/mgmt/accounts/{account['id']}/tokens").json()
    assert len(tokens) >= 1
    assert len(tokens[0]["token"]) >= 20


def test_create_and_list_account_webhooks():
    account, _ = _create_account_and_token()
    created = client.post(
        f"/mgmt/accounts/{account['id']}/webhooks",
        json={"webhook_url": "https://hooks.example.test/demo", "features": ["DEVICE_STATUS", "DEVICE_AUTHS"]},
    )
    assert created.status_code == 201, created.text
    assert created.json()["features"] == ["DEVICE_STATUS", "DEVICE_AUTHS"]
    assert created.json()["secret"]

    listed = client.get(f"/mgmt/accounts/{account['id']}/webhooks")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["webhook_url"] == "https://hooks.example.test/demo"


# ===========================================================================
# Nuki API — Authentication
# ===========================================================================
def test_no_auth_returns_401():
    r = client.get("/smartlock")
    assert r.status_code == 401


def test_invalid_token_returns_401():
    r = client.get("/smartlock", headers={"Authorization": "Bearer invalidtoken123"})
    assert r.status_code == 401


def test_valid_api_token_lists_locks():
    account, token = _create_account_and_token()
    r = client.get("/smartlock", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ===========================================================================
# Nuki API — SmartLock CRUD
# ===========================================================================
def test_create_and_list_virtual_lock():
    account, token = _create_account_and_token()
    _create_lock(account["id"])
    r = client.get("/smartlock", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    locks = r.json()
    assert len(locks) == 1
    assert locks[0]["name"] == "Front Door"
    assert locks[0]["virtualDevice"] is True


def test_get_single_lock():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    r = client.get(f"/smartlock/{lock['id']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["smartlockId"] == lock["id"]


def test_get_nonexistent_lock_returns_404():
    _, token = _create_account_and_token()
    r = client.get("/smartlock/999999", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404


# ===========================================================================
# Nuki API — Lock Actions
# ===========================================================================
def test_lock_action_unlock():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    # Default state is locked
    r = client.post(f"/smartlock/{lock['id']}/action",
                    json={"action": 1},  # 1=unlock
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    # Verify state changed
    state = client.get(f"/smartlock/{lock['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert state["state"]["stateName"] == "unlocked"


def test_lock_action_lock():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    # First unlock it
    client.post(f"/smartlock/{lock['id']}/action", json={"action": 1}, headers={"Authorization": f"Bearer {token}"})
    # Then lock
    r = client.post(f"/smartlock/{lock['id']}/action", json={"action": 2}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    state = client.get(f"/smartlock/{lock['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert state["state"]["stateName"] == "locked"


def test_lock_action_same_state_is_a_successful_noop():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    lock_again = client.post(f"/smartlock/{lock['id']}/action", json={"action": 2}, headers={"Authorization": f"Bearer {token}"})
    assert lock_again.status_code == 200
    assert lock_again.json()["success"] is True
    assert lock_again.json()["performed"] is False

    client.post(f"/smartlock/{lock['id']}/action", json={"action": 1}, headers={"Authorization": f"Bearer {token}"})
    unlock_again = client.post(f"/smartlock/{lock['id']}/action", json={"action": 1}, headers={"Authorization": f"Bearer {token}"})
    assert unlock_again.status_code == 200
    assert unlock_again.json()["success"] is True
    assert unlock_again.json()["performed"] is False


def test_lock_action_offline_device_returns_503():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    # Make it offline
    client.patch(f"/mgmt/devices/{lock['id']}/state", json={"online": False})
    # Try to act on it
    r = client.post(f"/smartlock/{lock['id']}/action", json={"action": 1}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 503


def test_lock_action_jammed_returns_409():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    client.patch(f"/mgmt/devices/{lock['id']}/state", json={"error_mode": "jammed"})
    r = client.post(f"/smartlock/{lock['id']}/action", json={"action": 1}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 409


# ===========================================================================
# Nuki API — Keypad Codes
# ===========================================================================
def test_create_keypad_code():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    r = client.post(f"/smartlock/{lock['id']}/auth",
                    json={"name": "Guest", "type": 13, "code": 252525},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201
    assert r.json()["name"] == "Guest"


def test_list_keypad_codes():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    client.post(f"/smartlock/{lock['id']}/auth", json={"name": "Code1", "code": 252525}, headers={"Authorization": f"Bearer {token}"})
    client.post(f"/smartlock/{lock['id']}/auth", json={"name": "Code2", "code": 343434}, headers={"Authorization": f"Bearer {token}"})
    codes = client.get(f"/smartlock/{lock['id']}/auth", headers={"Authorization": f"Bearer {token}"}).json()
    assert len(codes) == 2


def test_delete_keypad_code():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    code = client.post(f"/smartlock/{lock['id']}/auth", json={"name": "Temp", "code": 454545}, headers={"Authorization": f"Bearer {token}"}).json()
    r = client.delete(f"/smartlock/{lock['id']}/auth/{code['id']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 204


def test_register_decentral_webhook_returns_nuki_shape():
    _, token = _create_account_and_token()
    data = _register_decentral_webhook(token, ["DEVICE_STATUS", "DEVICE_LOGS"])
    assert data["id"] >= 1
    assert data["webhookUrl"] == "https://hooks.example.test/nuki"
    assert data["webhookFeatures"] == ["DEVICE_STATUS", "DEVICE_LOGS"]
    assert isinstance(data["secret"], str) and len(data["secret"]) >= 32


def test_action_emits_status_and_log_webhooks_with_signature(monkeypatch):
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    webhook = _register_decentral_webhook(token, ["DEVICE_STATUS", "DEVICE_LOGS"])
    deliveries = []

    _mock_webhook_client(monkeypatch, deliveries)

    response = client.post(
        f"/smartlock/{lock['id']}/action",
        json={"action": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert len(deliveries) == 2

    payloads = [json.loads(delivery["content"]) for delivery in deliveries]
    status_payload = next(payload for payload in payloads if payload["feature"] == "DEVICE_STATUS")
    log_payload = next(payload for payload in payloads if payload["feature"] == "DEVICE_LOGS")

    assert status_payload["smartlockId"] == lock["id"]
    assert status_payload["state"]["state"] == 3
    assert status_payload["state"]["lastAction"] == 1
    assert log_payload["smartlockLog"]["smartlockId"] == lock["id"]
    assert log_payload["smartlockLog"]["action"] == 1
    assert isinstance(log_payload["smartlockLog"]["id"], str)

    for delivery in deliveries:
        signature = delivery["headers"]["X-Nuki-Signature-SHA256"]
        expected = hmac.new(
            webhook["secret"].encode("utf-8"),
            delivery["content"].encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        assert signature == expected


def test_webhook_feature_filtering_skips_unsubscribed_events(monkeypatch):
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    _register_decentral_webhook(token, ["DEVICE_AUTHS"])
    deliveries = []

    _mock_webhook_client(monkeypatch, deliveries)

    response = client.post(
        f"/smartlock/{lock['id']}/action",
        json={"action": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert deliveries == []


def test_auth_changes_emit_device_auth_webhooks(monkeypatch):
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    _register_decentral_webhook(token, ["DEVICE_AUTHS"])
    deliveries = []

    raw_deliveries = []
    _mock_webhook_client(monkeypatch, raw_deliveries)

    create_response = client.put(
        f"/smartlock/{lock['id']}/auth",
        json={"name": "booking-751908", "type": 13, "code": 713433},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert create_response.status_code == 201
    auth = create_response.json()

    delete_response = client.delete(
        f"/smartlock/{lock['id']}/auth/{auth['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert delete_response.status_code == 204

    deliveries = [json.loads(delivery["content"]) for delivery in raw_deliveries]
    assert len(deliveries) == 2
    created_payload, deleted_payload = deliveries
    assert created_payload["feature"] == "DEVICE_AUTHS"
    assert created_payload["deleted"] is False
    assert created_payload["smartlockAuth"]["authId"] == auth["id"]
    assert created_payload["smartlockAuth"]["code"] == 713433
    assert deleted_payload["feature"] == "DEVICE_AUTHS"
    assert deleted_payload["deleted"] is True
    assert deleted_payload["smartlockAuth"]["authId"] == auth["id"]


# ===========================================================================
# Nuki API — Activity Log
# ===========================================================================
def test_action_creates_log_entry():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    client.post(f"/smartlock/{lock['id']}/action", json={"action": 1}, headers={"Authorization": f"Bearer {token}"})
    log = client.get(f"/smartlock/{lock['id']}/log", headers={"Authorization": f"Bearer {token}"}).json()
    assert len(log) >= 1
    assert log[0]["actionName"] == "unlock"


def test_keypad_demo_unlock_emits_keypad_log_and_status_webhooks(monkeypatch):
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    _register_decentral_webhook(token, ["DEVICE_STATUS", "DEVICE_LOGS"])
    deliveries = []

    _mock_webhook_client(monkeypatch, deliveries)

    create_auth = client.post(
        f"/mgmt/devices/{lock['id']}/auth",
        json={"name": "booking-252525", "code": "252525", "enabled": True},
    )
    assert create_auth.status_code == 201, create_auth.text

    response = client.post(
        f"/mgmt/devices/{lock['id']}/demo/keypad",
        json={"mode": "entry_code", "code": "252525", "occurred_at": "2026-03-23T08:15:00"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is True

    log_payload = next(json.loads(item["content"]) for item in deliveries if json.loads(item["content"])["feature"] == "DEVICE_LOGS")
    status_payload = next(json.loads(item["content"]) for item in deliveries if json.loads(item["content"])["feature"] == "DEVICE_STATUS")

    assert log_payload["smartlockLog"]["trigger"] == 255
    assert log_payload["smartlockLog"]["source"] == 1
    assert log_payload["smartlockLog"]["authId"] == create_auth.json()["id"]
    assert status_payload["state"]["trigger"] == 255
    assert status_payload["state"]["lastAction"] == 1

    auths = client.get(f"/mgmt/devices/{lock['id']}/auth").json()
    assert auths[0]["lock_count"] == 1
    assert auths[0]["last_active_date"].startswith("2026-03-23T08:15:00")


def test_keypad_demo_rejects_wrong_weekday_using_documented_bitmask():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    create_auth = client.post(
        f"/mgmt/devices/{lock['id']}/auth",
        json={
            "name": "weekday-only",
            "code": "262626",
            "enabled": True,
            "allowed_week_days": 64,
            "allowed_from_time": 600,
            "allowed_until_time": 840,
        },
    )
    assert create_auth.status_code == 201, create_auth.text

    response = client.post(
        f"/mgmt/devices/{lock['id']}/demo/keypad",
        json={"mode": "entry_code", "code": "262626", "occurred_at": "2026-03-29T11:00:00"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "not allowed today" in response.json()["reason"].lower()

    log = client.get(f"/smartlock/{lock['id']}/log", headers={"Authorization": f"Bearer {token}"}).json()
    assert log[0]["trigger"] == 255
    assert log[0]["source"] == 1
    assert log[0]["success"] is False


def test_keypad_demo_rejects_outside_allowed_time_and_logs_keypad_source():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    create_auth = client.post(
        f"/mgmt/devices/{lock['id']}/auth",
        json={
            "name": "office-hours",
            "code": "363636",
            "enabled": True,
            "allowed_week_days": 127,
            "allowed_from_time": 600,
            "allowed_until_time": 840,
        },
    )
    assert create_auth.status_code == 201, create_auth.text

    response = client.post(
        f"/mgmt/devices/{lock['id']}/demo/keypad",
        json={"mode": "entry_code", "code": "363636", "occurred_at": "2026-03-23T09:15:00"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "outside the allowed time" in response.json()["reason"].lower()

    log = client.get(f"/smartlock/{lock['id']}/log", headers={"Authorization": f"Bearer {token}"}).json()
    assert log[0]["trigger"] == 255
    assert log[0]["source"] == 1
    assert log[0]["success"] is False


def test_keypad_codes_follow_documented_nuki_constraints():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])

    invalid = client.post(
        f"/smartlock/{lock['id']}/auth",
        json={"name": "bad", "type": 13, "code": 120123},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert invalid.status_code == 400

    valid = client.post(
        f"/smartlock/{lock['id']}/auth",
        json={"name": "good", "type": 13, "code": 454545},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert valid.status_code == 201

    duplicate = client.post(
        f"/smartlock/{lock['id']}/auth",
        json={"name": "duplicate", "type": 13, "code": 454545},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert duplicate.status_code == 400


def test_keypad_settings_control_valid_code_action_and_triangle_lock(monkeypatch):
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    _register_decentral_webhook(token, ["DEVICE_STATUS", "DEVICE_LOGS", "DEVICE_CONFIG"])
    deliveries = []
    _mock_webhook_client(monkeypatch, deliveries)

    settings = client.patch(
        f"/mgmt/devices/{lock['id']}/keypad-settings",
        json={"entry_action": "unlatch", "lock_mode": "back_button"},
    )
    assert settings.status_code == 200, settings.text
    assert settings.json()["keypad_entry_action"] == "unlatch"
    assert settings.json()["keypad_lock_mode"] == "back_button"

    auth = client.post(
        f"/mgmt/devices/{lock['id']}/auth",
        json={"name": "guest", "code": "565656", "enabled": True},
    )
    assert auth.status_code == 201, auth.text

    unlock = client.post(
        f"/mgmt/devices/{lock['id']}/demo/keypad",
        json={"mode": "entry_code", "code": "565656", "occurred_at": "2026-03-23T08:15:00"},
    )
    assert unlock.status_code == 200
    assert unlock.json()["success"] is True
    assert unlock.json()["device"]["state"] == "unlatched"

    client.patch(f"/mgmt/devices/{lock['id']}/state", json={"state": "unlocked"})
    triangle = client.post(
        f"/mgmt/devices/{lock['id']}/demo/keypad",
        json={"mode": "back_button", "occurred_at": "2026-03-23T08:16:00"},
    )
    assert triangle.status_code == 200
    assert triangle.json()["success"] is True
    assert triangle.json()["device"]["state"] == "locked"

    payloads = [json.loads(delivery["content"]) for delivery in deliveries]
    config_payload = next(payload for payload in payloads if payload["feature"] == "DEVICE_CONFIG")
    assert config_payload["config"]["keypadPaired"] is True
    assert config_payload["config"]["autoUnlatch"] is False
    assert config_payload["advancedConfig"]["unlatchDuration"] == 5


def test_smartlock_config_reflects_documented_config_fields():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])

    client.patch(
        f"/mgmt/devices/{lock['id']}/config",
        json={
            "latitude": 48.2082,
            "longitude": 16.3738,
            "timezone_offset": 120,
            "timezone_id": 700,
            "auto_unlatch": True,
            "auto_lock": True,
            "auto_lock_timeout": 30,
            "unlatch_duration": 10,
            "single_button_press_action": 4,
            "double_button_press_action": 5,
        },
    )

    data = client.get(f"/smartlock/{lock['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert data["config"]["hasKeypad"] is True
    assert data["config"]["keypadPaired"] is True
    assert data["config"]["latitude"] == pytest.approx(48.2082)
    assert data["config"]["longitude"] == pytest.approx(16.3738)
    assert data["config"]["timezoneOffset"] == 120
    assert data["config"]["timezoneId"] == 700
    assert data["config"]["autoUnlatch"] is True
    assert data["advancedConfig"]["autoLock"] is True
    assert data["advancedConfig"]["autoLockTimeout"] == 30
    assert data["advancedConfig"]["unlatchDuration"] == 10
    assert data["advancedConfig"]["singleButtonPressAction"] == 4
    assert data["advancedConfig"]["doubleButtonPressAction"] == 5


def test_dashboard_persists_location_and_timezone_labels():
    account, _ = _create_account_and_token()
    lock = _create_lock(account["id"])

    response = client.patch(
        f"/mgmt/devices/{lock['id']}/config",
        json={
            "location_name": "Sarona, Tel Aviv",
            "timezone_name": "Asia/Jerusalem",
            "timezone_offset": 120,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["location_name"] == "Sarona, Tel Aviv"
    assert payload["timezone_name"] == "Asia/Jerusalem"
    assert payload["config"]["timezoneOffset"] == 120


def test_device_timezone_controls_keypad_schedule_evaluation():
    account, _ = _create_account_and_token()
    lock = _create_lock(account["id"])

    update = client.patch(
        f"/mgmt/devices/{lock['id']}/config",
        json={"timezone_offset": 120},
    )
    assert update.status_code == 200, update.text

    create_auth = client.post(
        f"/mgmt/devices/{lock['id']}/auth",
        json={
            "name": "timezone-sensitive",
            "code": "575757",
            "enabled": True,
            "allowed_week_days": 64,
            "allowed_from_time": 0,
            "allowed_until_time": 60,
        },
    )
    assert create_auth.status_code == 201, create_auth.text

    response = client.post(
        f"/mgmt/devices/{lock['id']}/demo/keypad",
        json={"mode": "entry_code", "code": "575757", "occurred_at": "2026-03-22T22:30:00"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["device"]["state"] == "unlocked"


def test_masterdata_webhook_emitted_on_masterdata_change(monkeypatch):
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])
    _register_decentral_webhook(token, ["DEVICE_MASTERDATA"])
    deliveries = []
    _mock_webhook_client(monkeypatch, deliveries)

    response = client.patch(
        f"/mgmt/devices/{lock['id']}/config",
        json={
            "name": "Lobby Door",
            "firmware_version": "4.1.2",
            "hardware_version": 131840,
            "favorite": True,
            "admin_pin_state": 2,
        },
    )
    assert response.status_code == 200, response.text

    assert len(deliveries) == 1
    payload = json.loads(deliveries[0]["content"])
    assert payload["feature"] == "DEVICE_MASTERDATA"
    assert payload["name"] == "Lobby Door"
    assert payload["favorite"] is True
    assert payload["adminPinState"] == 2
    assert payload["hardwareVersion"] == 131840
    assert payload["firmwareVersion"] == ((4 << 16) + (1 << 8) + 2)


def test_button_press_uses_documented_button_action_settings():
    account, _ = _create_account_and_token()
    lock = _create_lock(account["id"])

    update = client.patch(
        f"/mgmt/devices/{lock['id']}/config",
        json={"single_button_press_action": 4, "double_button_press_action": 3},
    )
    assert update.status_code == 200, update.text

    single = client.post(f"/mgmt/devices/{lock['id']}/demo/button", json={"presses": 1})
    assert single.status_code == 200
    assert single.json()["success"] is True
    assert single.json()["device"]["state"] == "unlatched"

    client.patch(f"/mgmt/devices/{lock['id']}/state", json={"state": "unlocked"})
    double = client.post(f"/mgmt/devices/{lock['id']}/demo/button", json={"presses": 2})
    assert double.status_code == 200
    assert double.json()["success"] is True
    assert double.json()["device"]["state"] == "locked"


def test_lock_demo_action_route_applies_state_machine_actions():
    account, _ = _create_account_and_token()
    lock = _create_lock(account["id"])

    unlock = client.post(f"/mgmt/devices/{lock['id']}/demo/lock-action", json={"action": "unlock"})
    assert unlock.status_code == 200, unlock.text
    assert unlock.json()["success"] is True
    assert unlock.json()["device"]["state"] == "unlocked"

    relock = client.post(f"/mgmt/devices/{lock['id']}/demo/lock-action", json={"action": "lock"})
    assert relock.status_code == 200, relock.text
    assert relock.json()["success"] is True
    assert relock.json()["device"]["state"] == "locked"


def test_unlatch_returns_to_unlocked_after_unlatch_duration():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])

    update = client.patch(
        f"/mgmt/devices/{lock['id']}/config",
        json={"unlatch_duration": 1},
    )
    assert update.status_code == 200, update.text

    unlatch = client.post(
        f"/smartlock/{lock['id']}/action",
        json={"action": 3},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert unlatch.status_code == 200, unlatch.text

    immediate = client.get(f"/smartlock/{lock['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert immediate["state"]["stateName"] == "unlatched"

    state = None
    for _ in range(8):
        time.sleep(0.25)
        state = client.get(f"/smartlock/{lock['id']}", headers={"Authorization": f"Bearer {token}"}).json()
        if state["state"]["stateName"] == "unlocked":
            break
    assert state["state"]["stateName"] == "unlocked"


def test_auto_lock_relocks_after_configured_timeout():
    account, token = _create_account_and_token()
    lock = _create_lock(account["id"])

    update = client.patch(
        f"/mgmt/devices/{lock['id']}/config",
        json={"auto_lock": True, "auto_lock_timeout": 1},
    )
    assert update.status_code == 200, update.text

    unlock = client.post(
        f"/smartlock/{lock['id']}/action",
        json={"action": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert unlock.status_code == 200

    state = None
    for _ in range(8):
      time.sleep(0.25)
      state = client.get(f"/smartlock/{lock['id']}", headers={"Authorization": f"Bearer {token}"}).json()
      if state["state"]["stateName"] == "locked":
          break
    assert state["state"]["stateName"] == "locked"

    log = client.get(f"/smartlock/{lock['id']}/log", headers={"Authorization": f"Bearer {token}"}).json()
    assert any(entry["trigger"] == 6 and entry["actionName"] == "lock" for entry in log)


# ===========================================================================
# Management API — State Control
# ===========================================================================
def test_force_set_battery():
    account, _ = _create_account_and_token()
    lock = _create_lock(account["id"])
    r = client.patch(f"/mgmt/devices/{lock['id']}/state", json={"battery_charge": 15, "battery_critical": True})
    assert r.status_code == 200
    assert r.json()["battery_charge"] == 15


def test_force_set_error_mode_and_clear():
    account, _ = _create_account_and_token()
    lock = _create_lock(account["id"])
    r = client.patch(f"/mgmt/devices/{lock['id']}/state", json={"error_mode": "jammed"})
    assert r.json()["error_mode"] == "jammed"
    r = client.patch(f"/mgmt/devices/{lock['id']}/state", json={"error_mode": "none"})
    assert r.json()["error_mode"] is None


# ===========================================================================
# OAuth 2.0
# ===========================================================================
def test_oauth_token_client_credentials():
    account, _ = _create_account_and_token()
    # Create OAuth app
    app_data = client.post(f"/mgmt/accounts/{account['id']}/oauth-apps",
                           json={"account_id": account["id"], "name": "My PMS"}).json()
    # Request token
    r = client.post("/oauth/token", data={
        "grant_type": "client_credentials",
        "client_id": app_data["client_id"],
        "client_secret": app_data["client_secret"],
        "scope": "smartlock"
    })
    assert r.status_code == 200
    token_data = r.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "Bearer"
    # Use OAuth token to access Nuki API
    r2 = client.get("/smartlock", headers={"Authorization": f"Bearer {token_data['access_token']}"})
    assert r2.status_code == 200


def test_oauth_token_invalid_credentials():
    r = client.post("/oauth/token", data={
        "grant_type": "client_credentials",
        "client_id": "bad_id",
        "client_secret": "bad_secret",
    })
    assert r.status_code == 401
