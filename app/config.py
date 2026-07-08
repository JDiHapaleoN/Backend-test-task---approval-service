import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Approval Service"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"

    # Database URLs
    # Defaulting to a local PostgreSQL running via docker-compose/localhost
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@db:5432/approval_db"

    # To run migrations synchronously or check connectivity:
    # Alembic might need a sync URL or we can handle it in env.py
    SYNC_DATABASE_URL: str = "postgresql://postgres:postgres@db:5432/approval_db"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
