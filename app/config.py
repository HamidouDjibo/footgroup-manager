from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    APP_NAME: str = "FootGroup Manager"
    ENVIRONMENT: str = "development"
    SECRET_KEY: str = "change-me-in-production-with-a-long-random-string"
    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'footgroup.db'}"
    UPLOAD_DIR: Path = BASE_DIR / "app" / "static" / "uploads" / "players"

    # Compte administrateur initial (créé automatiquement au premier déploiement)
    ADMIN_USERNAME: str = ""
    ADMIN_PASSWORD: str = ""
    ADMIN_DISPLAY_NAME: str = "Gestionnaire"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if not isinstance(value, str):
            return value
        url = value.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url


settings = Settings()
