from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    APP_NAME: str = "FootGroup Manager"
    ENVIRONMENT: str = "development"
    SECRET_KEY: str = "changez-moi-par-une-cle-secrete-longue-et-aleatoire"
    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'footgroup.db'}"
    UPLOAD_DIR: Path = BASE_DIR / "app" / "static" / "uploads" / "players"
    MAX_UPLOAD_SIZE_MB: int = 5

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()