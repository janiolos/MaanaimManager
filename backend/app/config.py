"""Configuração da aplicação lendo variáveis de ambiente."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_DEFAULT_INSECURE_JWT_PREFIX = "changeme"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    PROJECT_NAME: str = "MaanaimManager"
    ENVIRONMENT: Literal["dev", "prod", "test"] = "dev"
    TIMEZONE: str = "America/Sao_Paulo"

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://eventa:eventa@localhost:5432/eventa"

    # JWT / Auth
    JWT_SECRET_KEY: str = "changeme-please-generate-a-32-byte-random-string"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    INACTIVITY_TIMEOUT_SECONDS: int = 1800

    # Rate limit de login (janela deslizante em memória)
    LOGIN_RATE_LIMIT_ATTEMPTS: int = 10
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 300

    # Uploads / Media
    MEDIA_DIR: str = ""
    MAX_UPLOAD_SIZE_BYTES: int = 10 * 1024 * 1024  # 10 MB

    # CORS — NoDecode permite receber tanto JSON array quanto CSV via env var
    BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:8090",
    ]

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(o).strip() for o in value if str(o).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        return [str(o).strip() for o in parsed if str(o).strip()]
                except (json.JSONDecodeError, ValueError):
                    pass
            return [o.strip() for o in raw.split(",") if o.strip()]
        return []

    @model_validator(mode="after")
    def _validate_prod_secrets(self) -> Settings:
        if self.ENVIRONMENT == "prod":
            key = self.JWT_SECRET_KEY.strip()
            if len(key) < 32 or _DEFAULT_INSECURE_JWT_PREFIX in key.lower():
                raise ValueError(
                    "JWT_SECRET_KEY inválida em produção: informe um segredo aleatório com ao menos 32 caracteres."
                )
        return self

    @property
    def is_dev(self) -> bool:
        return self.ENVIRONMENT == "dev"

    @property
    def resolved_media_dir(self) -> Path:
        if self.MEDIA_DIR:
            return Path(self.MEDIA_DIR)
        docker_media = Path("/app/media")
        return docker_media if docker_media.exists() else Path("./media")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
