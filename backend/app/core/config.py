from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core import constants


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "water-quality-platform-api"
    app_version: str = "0.1.0"
    environment: str = "development"
    database_url: str = "sqlite:///./storage/app.db"
    upload_dir: str = "storage/uploads"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    floc_lag_minutes: int = constants.FLOC_LAG_MINUTES
    effluent_lag_minutes: int = constants.EFFLUENT_LAG_MINUTES

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
