import os
from functools import cached_property
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.db_url import DatabaseConfig, parse_database_url

DEFAULT_CORS_ORIGINS = [
    "https://ahmed3atef.github.io",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]


class Settings(BaseSettings):
    """App settings. The variable names match the old Django app's ``.env``."""

    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        extra="ignore",
    )

    debug: bool = False

    database_url: str
    secret_key: SecretStr = Field(min_length=32)

    # Comma-separated or JSON list in env.
    cors_origins: Annotated[list[str], NoDecode] = DEFAULT_CORS_ORIGINS
    allowed_hosts: Annotated[list[str], NoDecode] = ["*"]

    admin_path: str = "/admin"
    frontend_url: str = "https://ahmed3atef.github.io/Portfolio-Frontend/"

    # Cloudinary
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: SecretStr = SecretStr("")
    cloudinary_api_secret: SecretStr = SecretStr("")

    # SMTP (same names as the Django settings)
    mail_host: str = "localhost"
    mail_port: int = 587
    mail_host_user: str = ""
    mail_host_password: SecretStr = SecretStr("")
    mail_use_tls: bool = True
    mail_from: str | None = None
    contact_recipient: str | None = None
    mail_timeout_seconds: float = 20.0

    # Uploads
    max_image_mb: int = Field(default=5, ge=1, le=50)
    max_cv_mb: int = Field(default=10, ge=1, le=50)

    # Abuse protection
    contact_rate_limit: int = 5
    contact_rate_window_seconds: int = 600
    login_rate_limit: int = 5
    login_rate_window_seconds: int = 900

    # Admin session
    session_max_age_seconds: int = 4 * 60 * 60

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_list(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("["):
                import json

                return json.loads(value)
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("admin_path")
    @classmethod
    def _normalise_admin_path(cls, value: str) -> str:
        value = "/" + value.strip("/")
        if value == "/":
            msg = "ADMIN_PATH cannot be the site root"
            raise ValueError(msg)
        return value

    @cached_property
    def database(self) -> DatabaseConfig:
        return parse_database_url(self.database_url)

    @property
    def sender_address(self) -> str:
        return self.mail_from or self.mail_host_user or "noreply@localhost"

    @property
    def contact_to(self) -> str:
        return self.contact_recipient or self.mail_host_user

    @property
    def max_image_bytes(self) -> int:
        return self.max_image_mb * 1024 * 1024

    @property
    def max_cv_bytes(self) -> int:
        return self.max_cv_mb * 1024 * 1024


def _env_files() -> tuple[str, ...] | None:
    # Tests must never read the real .env (it holds production keys).
    if os.environ.get("APP_TESTING") == "1":
        return None
    # Later files win: .env.local overrides .env for local development.
    return (".env", ".env.local")


settings = Settings(_env_file=_env_files())  # type: ignore[call-arg]
