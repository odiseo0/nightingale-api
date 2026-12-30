from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.settings._helpers import (
    LOOPBACK_HOSTS,
    normalize_optional_secret,
    normalize_optional_text,
    normalize_smtp_host,
    secret_to_str,
    validate_http_endpoint,
    validate_identifier_segment,
    validate_single_email_address,
)
from src.settings.api_settings import api_settings


def _validate_kapso_base_url(value: str) -> str:
    validated = validate_http_endpoint(value, label="KAPSO_BASE_URL")
    url = urlparse(validated)
    if url.scheme == "http" and (
        api_settings.environment == "production"
        or (url.hostname or "").lower() not in LOOPBACK_HOSTS
    ):
        raise ValueError("Kapso requiere HTTPS fuera de loopback local")
    return validated


class KapsoSettings(BaseSettings):
    enabled: bool = False
    base_url: str = "https://api.kapso.ai/meta/whatsapp/v24.0"
    api_key: SecretStr | None = Field(default=None, repr=False)
    phone_number_id: str | None = None
    webhook_secret: SecretStr | None = Field(default=None, repr=False)
    timeout_seconds: float = Field(default=10.0, gt=0, le=60.0)

    model_config = SettingsConfigDict(
        env_prefix="KAPSO_",
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        return _validate_kapso_base_url(value)

    @field_validator("phone_number_id")
    @classmethod
    def validate_phone_number_id(cls, value: str | None) -> str | None:
        normalized = normalize_optional_text(value, label="KAPSO_PHONE_NUMBER_ID")
        if normalized is None:
            return None
        return validate_identifier_segment(
            normalized, label="KAPSO_PHONE_NUMBER_ID"
        )

    @field_validator("api_key", mode="before")
    @classmethod
    def validate_api_key(cls, value: SecretStr | str | None) -> SecretStr | None:
        return normalize_optional_secret(value, label="KAPSO_API_KEY")

    @field_validator("webhook_secret", mode="before")
    @classmethod
    def validate_webhook_secret(cls, value: SecretStr | str | None) -> SecretStr | None:
        return normalize_optional_secret(value, label="KAPSO_WEBHOOK_SECRET")

    @model_validator(mode="after")
    def validate_enabled_requirements(self) -> "KapsoSettings":
        if self.enabled:
            if self.get_api_key() is None:
                raise ValueError("KAPSO_API_KEY es obligatorio cuando KAPSO_ENABLED=true")
            if self.phone_number_id is None:
                raise ValueError(
                    "KAPSO_PHONE_NUMBER_ID es obligatorio cuando KAPSO_ENABLED=true"
                )
        return self

    def get_api_key(self) -> str | None:
        return secret_to_str(self.api_key)

    def get_webhook_secret(self) -> str | None:
        return secret_to_str(self.webhook_secret)


class SMTPSettings(BaseSettings):
    enabled: bool = False
    host: str | None = None
    port: int = Field(default=1025, ge=1, le=65535)
    username: str | None = None
    password: SecretStr | None = Field(default=None, repr=False)
    tls_mode: Literal["plain", "starttls", "ssl"] = "plain"
    allow_insecure_plain: bool = False
    from_address: str = "no-reply@nightingale.local"
    timeout_seconds: float = Field(default=10.0, gt=0, le=60.0)

    model_config = SettingsConfigDict(
        env_prefix="SMTP_",
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @field_validator("host")
    @classmethod
    def validate_host(cls, value: str | None) -> str | None:
        return normalize_smtp_host(value, label="SMTP_HOST")

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None) -> str | None:
        return normalize_optional_text(value, label="SMTP_USERNAME")

    @field_validator("password", mode="before")
    @classmethod
    def validate_password(cls, value: SecretStr | str | None) -> SecretStr | None:
        return normalize_optional_secret(value, label="SMTP_PASSWORD")

    @field_validator("from_address")
    @classmethod
    def validate_from_address(cls, value: str) -> str:
        return validate_single_email_address(value, label="SMTP_FROM_ADDRESS")

    @model_validator(mode="after")
    def validate_smtp_security(self) -> "SMTPSettings":
        has_username = self.username is not None
        has_password = self.get_password() is not None
        if has_username != has_password:
            raise ValueError(
                "SMTP_USERNAME y SMTP_PASSWORD deben configurarse juntos"
            )
        if self.allow_insecure_plain and api_settings.environment == "production":
            raise ValueError(
                "SMTP_ALLOW_INSECURE_PLAIN no está permitido en producción"
            )
        if self.enabled:
            if self.host is None:
                raise ValueError("SMTP_HOST es obligatorio cuando SMTP_ENABLED=true")
            if self.tls_mode == "plain":
                if api_settings.environment == "production":
                    raise ValueError(
                        "SMTP requiere STARTTLS o SSL en producción"
                    )
                if (
                    self.host.lower() not in LOOPBACK_HOSTS
                    and not self.allow_insecure_plain
                ):
                    raise ValueError(
                        "SMTP en modo plain fuera de loopback requiere SMTP_ALLOW_INSECURE_PLAIN=true"
                    )
        return self

    def get_password(self) -> str | None:
        return secret_to_str(self.password)


kapso_settings = KapsoSettings()
smtp_settings = SMTPSettings()
