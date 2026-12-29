from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError


class _SeedModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class OwnerConfig(_SeedModel):
    subject: str = Field(min_length=1)
    name: str = Field(min_length=1)
    professional_name: str = Field(min_length=1)


class AssistantConfig(_SeedModel):
    subject: str = Field(min_length=1)
    name: str = Field(min_length=1)


class PracticeConfig(_SeedModel):
    display_name: str = Field(min_length=1)
    time_zone: str = Field(default="America/Caracas", min_length=1)
    location_name: str = Field(min_length=1)
    location_address: str = Field(min_length=1)
    location_country: str = Field(default="VE", min_length=2, max_length=2)
    location_state: str = Field(min_length=1)
    location_city: str = Field(min_length=1)
    specialty_modules: list[str] = Field(default_factory=list)


class SeedConfig(_SeedModel):
    profile: Literal["general_medicine", "pediatrics"] = "general_medicine"
    issuer: str | None = Field(default=None, min_length=1)
    owner: OwnerConfig
    assistant: AssistantConfig
    practice: PracticeConfig

    def profile_key(self, resolved_issuer: str) -> str:
        raw = (
            f"{self.profile}\n{resolved_issuer}\n"
            f"{self.owner.subject}\n{self.assistant.subject}"
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def validate_database_uri(uri: str) -> str:
    """Validate an asyncpg PostgreSQL URI without exposing credentials in errors."""
    try:
        url = make_url(uri)
        if (
            url.drivername != "postgresql+asyncpg"
            or not all((url.host, url.database, url.username, url.password))
            or (url.port is not None and not 1 <= url.port <= 65535)
        ):
            raise ValueError("Invalid PostgreSQL asyncpg URI")
    except (ArgumentError, ValueError, SQLAlchemyError) as exc:
        raise ValueError("La URI de base de datos no es válida") from exc

    return uri
