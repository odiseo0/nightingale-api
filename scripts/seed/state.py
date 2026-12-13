from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from uuid import UUID, uuid7


@dataclass
class SeedManifest:
    profile_key: str
    base_date: str
    max_level_applied: int = -1
    account_id: str | None = None
    professional_id: str | None = None
    owner_user_id: str | None = None
    assistant_user_id: str | None = None
    devices: dict[str, str] = field(default_factory=dict)
    entities: dict[str, str] = field(default_factory=dict)
    operations: dict[str, str] = field(default_factory=dict)

    def entity_id(self, key: str) -> UUID:
        existing = self.entities.get(key)
        if existing is not None:
            return UUID(existing)
        value = uuid7()
        self.entities[key] = str(value)
        return value

    def operation_id(self, key: str) -> UUID:
        existing = self.operations.get(key)
        if existing is not None:
            return UUID(existing)
        value = uuid7()
        self.operations[key] = str(value)
        return value

    def device_id(self, role: str) -> UUID:
        existing = self.devices.get(role)
        if existing is not None:
            return UUID(existing)
        value = uuid7()
        self.devices[role] = str(value)
        return value

    @classmethod
    def load(cls, path: Path, *, profile_key: str, base_date: str) -> SeedManifest:
        if not path.exists():
            return cls(profile_key=profile_key, base_date=base_date)

        raw = json.loads(path.read_text(encoding="utf-8"))
        manifest = cls(
            profile_key=raw.get("profile_key", profile_key),
            base_date=raw.get("base_date", base_date),
            max_level_applied=raw.get("max_level_applied", -1),
            account_id=raw.get("account_id"),
            professional_id=raw.get("professional_id"),
            owner_user_id=raw.get("owner_user_id"),
            assistant_user_id=raw.get("assistant_user_id"),
            devices=dict(raw.get("devices", {})),
            entities=dict(raw.get("entities", {})),
            operations=dict(raw.get("operations", {})),
        )
        if manifest.profile_key != profile_key:
            raise ValueError(
                "El manifiesto existente pertenece a otro perfil (issuer/subjects). "
                "Usa --manifest con otra ruta o elimina el archivo anterior."
            )
        return manifest

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp")
        tmp.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
