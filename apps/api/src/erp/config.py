"""Configuracion por variables de entorno (pydantic-settings). Nunca se loguea el contenido."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_DEV_SECRET = "dev-only-change-me-0123456789abcdef0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["local", "ci", "production"] = "local"
    log_level: str = "INFO"
    expose_openapi: bool = True

    database_url: str = "postgresql+psycopg://postgres:dev@127.0.0.1:5433/postgres"
    database_url_direct: str | None = None
    db_pool_size: int = Field(5, ge=0, le=50)  # 0 = sin pool (NullPool)
    db_max_overflow: int = Field(5, ge=0, le=50)

    secret_key: str = _DEV_SECRET

    session_idle_minutes: int = Field(30, ge=5, le=480)
    session_absolute_hours: int = Field(12, ge=1, le=72)
    login_max_attempts: int = Field(5, ge=1)
    login_lock_minutes: int = Field(15, ge=1)
    rate_limit_per_minute: int = Field(20, ge=1)
    trusted_proxies: Annotated[list[str], NoDecode] = []  # IPs o redes CIDR del par TCP de confianza
    trusted_proxy_hops: int = Field(0, ge=0, le=5)  # proxies de confianza delante de la app (0 = ninguno)
    cookie_secure: bool = False

    cors_origins: Annotated[list[str], NoDecode] = []
    allowed_hosts: Annotated[list[str], NoDecode] = ["*"]

    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "erp@localhost"
    app_base_url: str = "http://localhost:5173"
    password_reset_path: str = "/reset-password"

    max_upload_mb: int = 10

    # Modo demostracion (empresa ficticia "Vivero Los Andes" + acceso de solo lectura sin credenciales).
    demo_enabled: bool = False
    demo_session_hours: int = Field(2, ge=1, le=24)  # caducidad absoluta de las sesiones demo
    demo_rate_limit_per_minute: int = Field(10, ge=1)  # POST /auth/demo por IP
    dev_admin_password: str = ""

    @field_validator("trusted_proxies", "cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_csv(cls, v: object) -> object:
        if isinstance(v, str):
            return [p.strip() for p in v.split(",") if p.strip()]
        return v

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key == _DEV_SECRET or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY debe definirse (>= 32 caracteres) en production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE debe ser true en production")
        return self

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host)


@lru_cache
def get_settings() -> Settings:
    return Settings()
