"""Application settings, read from environment variables or a .env file (see config/.env.example)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

#: src/backend in the repository, /app in the Docker image.
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_secret_key: str = "change-me"
    database_url: str = "postgresql+psycopg://yfpm:yfpm@localhost:5432/yfpm"
    cors_allowed_origins: str = "http://localhost:5173"
    access_token_expire_minutes: int = 60
    jwt_algorithm: str = "HS256"
    bcrypt_rounds: int = 12
    #: Season used to derive age groups (e.g. U14). Configurable per academy.
    season_year: int = 2026
    #: Recommendation rules (FR-13); docker-compose.yml mounts the file into the container.
    rules_file: Path = BACKEND_DIR.parent.parent / "config" / "recommendation-rules.yaml"

    @property
    def sqlalchemy_url(self) -> str:
        # Accept plain postgresql:// URLs and use the psycopg 3 driver.
        url = self.database_url
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
