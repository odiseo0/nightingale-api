from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class APISettings(BaseSettings):
    environment: Literal["development", "test", "production"] = "development"
    sync_signing_key: SecretStr | None = Field(default=None, min_length=32)
    cors_allowed_origins: list[str] = [
        "http://127.0.0.1:4321",
        "http://localhost:4321",
    ]
    bcv_sync_enabled: bool = True
    bcv_sync_interval_seconds: int = Field(default=3600, ge=60, le=86400)
    bcv_primary_url: str = "https://www.bcv.org.ve/"
    bcv_fallback_url: str = "https://ve.dolarapi.com/v1/dolares/oficial"
    bcv_history_url: str = "https://ve.dolarapi.com/v1/historicos/dolares/oficial"
    bcv_ca_bundle: str | None = None

    model_config = SettingsConfigDict(
        env_prefix="API_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )


api_settings = APISettings()
