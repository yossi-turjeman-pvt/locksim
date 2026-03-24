from sqlalchemy import create_engine, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from locksim.config import get_settings

settings = get_settings()

# Connect args needed for SQLite + threading
connect_args = {"check_same_thread": False} if "sqlite" in settings.database_url else {}

engine = create_engine(settings.database_url, connect_args=connect_args)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def ensure_schema():
    """Create tables and add backward-compatible columns for local dev DBs."""
    Base.metadata.create_all(bind=engine)

    required_columns = {
        "webhooks": {
            "webhook_kind": "VARCHAR NOT NULL DEFAULT 'decentral'",
            "features": "TEXT NOT NULL DEFAULT '[\"DEVICE_STATUS\"]'",
            "secret": "VARCHAR",
        },
        "accounts": {
            "company_id": "VARCHAR",
        },
        "webhook_deliveries": {
            "feature": "VARCHAR",
        },
        "request_logs": {
            "company_id": "VARCHAR",
        },
        "smart_locks": {
            "keypad_entry_action": "VARCHAR NOT NULL DEFAULT 'unlock'",
            "keypad_lock_mode": "VARCHAR NOT NULL DEFAULT 'do_not_lock'",
            "location_name": "VARCHAR NOT NULL DEFAULT ''",
            "timezone_name": "VARCHAR NOT NULL DEFAULT 'UTC'",
            "hardware_version": "INTEGER NOT NULL DEFAULT 65536",
            "favorite": "BOOLEAN NOT NULL DEFAULT 0",
            "admin_pin_state": "INTEGER NOT NULL DEFAULT 0",
            "night_mode": "BOOLEAN NOT NULL DEFAULT 0",
            "wifi_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "homekit_state": "INTEGER NOT NULL DEFAULT 0",
            "matter_state": "INTEGER NOT NULL DEFAULT 0",
            "latitude": "FLOAT NOT NULL DEFAULT 0.0",
            "longitude": "FLOAT NOT NULL DEFAULT 0.0",
            "auto_unlatch": "BOOLEAN NOT NULL DEFAULT 0",
            "lift_up_handle": "BOOLEAN NOT NULL DEFAULT 0",
            "pairing_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "button_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "led_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "led_brightness": "INTEGER NOT NULL DEFAULT 3",
            "timezone_offset": "INTEGER NOT NULL DEFAULT 0",
            "daylight_saving_mode": "INTEGER NOT NULL DEFAULT 1",
            "timezone_id": "INTEGER NOT NULL DEFAULT 0",
            "fob_paired": "BOOLEAN NOT NULL DEFAULT 0",
            "fob_action_1": "INTEGER NOT NULL DEFAULT 0",
            "fob_action_2": "INTEGER NOT NULL DEFAULT 0",
            "fob_action_3": "INTEGER NOT NULL DEFAULT 0",
            "single_lock": "BOOLEAN NOT NULL DEFAULT 0",
            "advertising_mode": "INTEGER NOT NULL DEFAULT 0",
            "product_variant": "INTEGER NOT NULL DEFAULT 0",
            "battery_type": "INTEGER NOT NULL DEFAULT 0",
            "auto_lock": "BOOLEAN NOT NULL DEFAULT 0",
            "auto_lock_timeout": "INTEGER NOT NULL DEFAULT 0",
            "auto_update_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "lng_timeout": "INTEGER NOT NULL DEFAULT 20",
            "single_button_press_action": "INTEGER NOT NULL DEFAULT 1",
            "double_button_press_action": "INTEGER NOT NULL DEFAULT 5",
            "automatic_battery_type_detection": "BOOLEAN NOT NULL DEFAULT 1",
            "unlatch_duration": "INTEGER NOT NULL DEFAULT 5",
            "detached_cylinder": "BOOLEAN NOT NULL DEFAULT 0",
            "total_degrees": "INTEGER NOT NULL DEFAULT 360",
            "single_locked_position_offset_degrees": "INTEGER NOT NULL DEFAULT 0",
            "unlocked_to_locked_transition_offset_degrees": "INTEGER NOT NULL DEFAULT 0",
            "unlocked_position_offset_degrees": "INTEGER NOT NULL DEFAULT 0",
            "locked_position_offset_degrees": "INTEGER NOT NULL DEFAULT 0",
        },
        "keypad_codes": {
            "lock_count": "INTEGER NOT NULL DEFAULT 0",
            "last_active_date": "DATETIME",
            "updated_at": "DATETIME",
        },
        "action_logs": {
            "source": "INTEGER NOT NULL DEFAULT 0",
        },
    }

    with engine.begin() as conn:
        inspector = inspect(conn)
        for table_name, columns in required_columns.items():
            existing = {column["name"] for column in inspector.get_columns(table_name)}
            for column_name, ddl in columns.items():
                if column_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {ddl}"))


def get_db():
    """FastAPI dependency: yields a database session and closes it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
