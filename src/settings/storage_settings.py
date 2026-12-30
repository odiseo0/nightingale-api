from typing import ClassVar, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.settings._helpers import (
    LOOPBACK_HOSTS,
    normalize_optional_secret,
    normalize_optional_text,
    secret_to_str,
    validate_http_endpoint,
)
from src.settings.api_settings import api_settings


def _validate_storage_endpoint(value: str | None) -> str | None:
    normalized = normalize_optional_text(value, label="STORAGE_ENDPOINT")
    if normalized is None:
        return None
    return validate_http_endpoint(
        normalized, label="STORAGE_ENDPOINT", forbid_path=True
    )


class StorageSettings(BaseSettings):
    STORAGE_BACKEND: Literal["local", "garage"] = "local"
    STORAGE_KEY: SecretStr | None = Field(default=None, repr=False)
    STORAGE_SECRET: SecretStr | None = Field(default=None, repr=False)
    STORAGE_ENDPOINT: str | None = None
    STORAGE_BUCKET: str | None = None
    STORAGE_REGION: str = "garage"
    STORAGE_TLS_CA_FILE: str | None = None
    STORAGE_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=60.0)
    STORAGE_ALLOW_INSECURE_HTTP: bool = False
    STORAGE_ROOT: str = ".tmp/attachments"

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @field_validator("STORAGE_KEY", mode="before")
    @classmethod
    def validate_storage_key(cls, value: SecretStr | str | None) -> SecretStr | None:
        return normalize_optional_secret(value, label="STORAGE_KEY")

    @field_validator("STORAGE_SECRET", mode="before")
    @classmethod
    def validate_storage_secret(
        cls, value: SecretStr | str | None
    ) -> SecretStr | None:
        return normalize_optional_secret(value, label="STORAGE_SECRET")

    @field_validator("STORAGE_ENDPOINT")
    @classmethod
    def validate_endpoint(cls, value: str | None) -> str | None:
        return _validate_storage_endpoint(value)

    @field_validator("STORAGE_BUCKET")
    @classmethod
    def validate_bucket(cls, value: str | None) -> str | None:
        normalized = normalize_optional_text(
            value, label="STORAGE_BUCKET", forbid_whitespace=True
        )
        if normalized is None:
            return None
        if "/" in normalized:
            raise ValueError("STORAGE_BUCKET no debe contener '/'")
        return normalized

    @field_validator("STORAGE_TLS_CA_FILE")
    @classmethod
    def validate_tls_ca_file(cls, value: str | None) -> str | None:
        return normalize_optional_text(value, label="STORAGE_TLS_CA_FILE")

    @field_validator("STORAGE_REGION")
    @classmethod
    def validate_region(cls, value: str) -> str:
        normalized = normalize_optional_text(
            value, label="STORAGE_REGION", forbid_whitespace=True
        )
        if normalized is None or "/" in normalized:
            raise ValueError("STORAGE_REGION no es válido")
        return normalized

    @model_validator(mode="after")
    def validate_backend_configuration(self) -> "StorageSettings":
        is_prod = api_settings.environment == "production"
        if is_prod and self.STORAGE_BACKEND == "local":
            raise ValueError("STORAGE_BACKEND=local no está permitido en producción")
        if is_prod and self.STORAGE_ALLOW_INSECURE_HTTP:
            raise ValueError(
                "STORAGE_ALLOW_INSECURE_HTTP no está permitido en producción"
            )

        if self.STORAGE_BACKEND == "garage" or is_prod:
            if self.STORAGE_ENDPOINT is None:
                raise ValueError(
                    "STORAGE_ENDPOINT es obligatorio para STORAGE_BACKEND=garage"
                )
            if self.STORAGE_BUCKET is None:
                raise ValueError(
                    "STORAGE_BUCKET es obligatorio para STORAGE_BACKEND=garage"
                )
            if self.get_access_key() is None:
                raise ValueError(
                    "STORAGE_KEY es obligatorio para STORAGE_BACKEND=garage"
                )
            if self.get_secret_key() is None:
                raise ValueError(
                    "STORAGE_SECRET es obligatorio para STORAGE_BACKEND=garage"
                )

            url = urlparse(self.STORAGE_ENDPOINT)
            if url.scheme == "http":
                if is_prod:
                    raise ValueError("STORAGE_ENDPOINT requiere HTTPS en producción")
                host = (url.hostname or "").lower()
                if host not in LOOPBACK_HOSTS and not self.STORAGE_ALLOW_INSECURE_HTTP:
                    raise ValueError(
                        "STORAGE_ENDPOINT HTTP fuera de loopback requiere STORAGE_ALLOW_INSECURE_HTTP=true"
                    )
        return self

    def get_access_key(self) -> str | None:
        return secret_to_str(self.STORAGE_KEY)

    def get_secret_key(self) -> str | None:
        return secret_to_str(self.STORAGE_SECRET)


storage_settings = StorageSettings()
