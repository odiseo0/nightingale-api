from typing import Literal

from pydantic import Field, SecretStr, model_validator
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
    bcv_eur_fallback_url: str = "https://ve.dolarapi.com/v1/euros/oficial"
    bcv_history_url: str = "https://ve.dolarapi.com/v1/historicos/dolares/oficial"
    bcv_ca_bundle: str | None = None

    # OpenRouter ZDR proxy & AI prepaid credits (D67 / AI-O02 / AI-O07)
    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_timeout_seconds: int = Field(default=60, ge=5, le=300)
    openrouter_app_url: str = "https://nightingale.app"
    openrouter_app_title: str = "Nightingale"
    ai_credits_ves_spread_bps: int = Field(default=2000, ge=0, le=100_000)
    ai_credits_markup_bps: int = Field(default=2000, ge=0, le=100_000)
    ai_credits_reservation_ttl_seconds: int = Field(default=180, ge=35, le=3600)
    ai_credits_bcv_rate_max_age_days: int = Field(default=5, ge=1, le=30)
    ai_model_openai_fast: str = "openai/gpt-6-luna"
    ai_model_openai_deep: str = "openai/gpt-6-luna-pro"
    ai_model_google_fast: str = "google/gemma-4-31b-it"
    ai_model_google_deep: str = "google/gemini-helium"
    ai_model_deepseek_fast: str = "deepseek/deepseek-v4.1-flash"
    ai_model_deepseek_deep: str = "deepseek/deepseek-v4.1-flash-1214"

    model_config = SettingsConfigDict(
        env_prefix="API_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    @model_validator(mode="after")
    def _validate_ai_credits_settings(self) -> "APISettings":
        if (
            self.ai_credits_reservation_ttl_seconds
            < self.openrouter_timeout_seconds + 30
        ):
            raise ValueError(
                "ai_credits_reservation_ttl_seconds must be >= openrouter_timeout_seconds + 30"
            )
        for field_name in (
            "ai_model_openai_fast",
            "ai_model_openai_deep",
            "ai_model_google_fast",
            "ai_model_google_deep",
            "ai_model_deepseek_fast",
            "ai_model_deepseek_deep",
        ):
            slug = getattr(self, field_name).strip()
            if (
                not slug
                or any(ch.isspace() for ch in slug)
                or slug.lower().endswith("-latest")
            ):
                raise ValueError(f"Invalid fixed ZDR model slug for {field_name}")
            setattr(self, field_name, slug)
        return self

    def ai_model_routing_table(self) -> dict[tuple[str, str], str]:
        return {
            ("openai", "fast"): self.ai_model_openai_fast,
            ("openai", "deep"): self.ai_model_openai_deep,
            ("google", "fast"): self.ai_model_google_fast,
            ("google", "deep"): self.ai_model_google_deep,
            ("deepseek", "fast"): self.ai_model_deepseek_fast,
            ("deepseek", "deep"): self.ai_model_deepseek_deep,
        }


api_settings = APISettings()
