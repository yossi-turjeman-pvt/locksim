"""
LockSim backend configuration via environment variables.
Defaults work for local development without any config.
"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Database
    database_url: str = "sqlite:///./data/locksim.db"

    # Security
    secret_key: str = "locksim-dev-secret-change-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days

    # Webhook inspector
    webhook_inspector_capacity: int = 500  # max stored webhook deliveries

    # Management API port (served alongside Nuki API from same process)
    management_api_prefix: str = "/mgmt"

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
