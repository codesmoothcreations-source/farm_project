# (settings: DB URL, JWT secret, SMTP)
from pathlib import Path
from typing import Annotated
from functools import lru_cache

from pydantic import PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, NoDecode


_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding='utf-8',
        case_sensitive=True,
        extra='ignore',
    )

    # App settings
    APP_NAME: str = "Farm Project"
    ENV: str = 'development'
    DEBUG: bool = True
    API_V1_PREFIX: str = '/api/v1'
    
    # Database url
    DATABASE_URL: PostgresDsn = 'postgresql+asyncpg://postgres:postgres@localhost:5432/farm_project'

    # Security settings
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # password settings
    BCRYPT_ROUNDS: int = 12
    PASSWORD_MIN_LENGTH: int = 8
    MAX_LOGIN_ATTEMPTS: int = 5
    LOCKOUT_MINUTES: int = 15

    # Cross
    ALLOWED_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    # CLOUDINARY
    CLOUDINARY_CLOUD_NAME: str
    CLOUDINARY_API_KEY: str
    CLOUDINARY_API_SECRET: str

    @property
    def is_product(self) -> bool:
        return self.ENV == 'productions'

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def _split_origins(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):                      # allow JSON too
                import json
                return json.loads(v)
            return [x.strip() for x in v.split(",") if x.strip()]   # comma-separated
        return v


# It will memorizes funstion results using Last Recent Used (LRU)
# wWhen called again with the same arguments, it returns the cached 
# result instead of re-executing the function
@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
# (settings: DB URL[/], JWT[-/] secret[-/], SMTP[0])
