from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from uuid import UUID, uuid7

from asyncpg import PostgresError
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from .config import SeedConfig, validate_database_uri
from .engine import (
    SeedContext,
    SeedOperationError,
    compute_schedule_dates,
    execute_live_seed,
    resolve_timezone,
    validate_planned_operations,
)
from .levels import (
    LEVEL_BUILDERS,
    LEVEL_DESCRIPTIONS,
    PROFILE_LEVEL_BUILDERS,
    builders_for_profile,
)
from .state import SeedManifest


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed",
        description="Poblar datos de prueba incrementales (niveles 0–3) para Nightingale",
    )
    parser.add_argument(
        "--config", type=Path, required=True, help="Ruta al JSON de configuración"
    )
    parser.add_argument(
        "--level",
        type=int,
        choices=sorted(LEVEL_BUILDERS),
        default=3,
        help="Nivel máximo a aplicar (0=consulta/equipo, 1=servicios/horarios, 2=pacientes, 3=citas)",
    )
    parser.add_argument(
        "--base-date",
        type=str,
        default=None,
        help="Fecha base YYYY-MM-DD para fechas relativas (por defecto hoy en la zona de la consulta)",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path(".tmp/seed-manifest.json"),
        help="Ruta al archivo de manifiesto para idempotencia incremental",
    )
    parser.add_argument(
        "--issuer", type=str, default=None, help="Sobrescribe el OIDC issuer"
    )
    parser.add_argument(
        "--owner-subject",
        type=str,
        default=None,
        help="Sobrescribe el subject del médico titular",
    )
    parser.add_argument(
        "--assistant-subject",
        type=str,
        default=None,
        help="Sobrescribe el subject del asistente",
    )
    parser.add_argument(
        "--profile",
        type=str,
        choices=sorted(PROFILE_LEVEL_BUILDERS),
        default=None,
        help="Sobrescribe el perfil de datos (por defecto se lee de config.profile)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Valida configuración, contratos y payloads sin conectar a PostgreSQL",
    )
    return parser.parse_args(argv)


def _run_dry(
    *,
    config: SeedConfig,
    manifest: SeedManifest,
    base_date: date,
    target_level: int,
    level_builders: dict[int, object],
) -> dict[str, object]:
    account_id = UUID(manifest.account_id) if manifest.account_id else uuid7()
    professional_id = (
        UUID(manifest.professional_id) if manifest.professional_id else uuid7()
    )
    owner_user_id = UUID(manifest.owner_user_id) if manifest.owner_user_id else uuid7()
    assistant_user_id = (
        UUID(manifest.assistant_user_id) if manifest.assistant_user_id else uuid7()
    )
    owner_device_id = manifest.device_id("owner")
    assistant_device_id = manifest.device_id("assistant")

    ctx = SeedContext(
        config=config,
        manifest=manifest,
        base_date=base_date,
        tz_name=config.practice.time_zone,
        account_id=account_id,
        professional_id=professional_id,
        owner_user_id=owner_user_id,
        assistant_user_id=assistant_user_id,
        owner_device_id=owner_device_id,
        assistant_device_id=assistant_device_id,
        dates=compute_schedule_dates(base_date),
    )
    for lvl in range(target_level + 1):
        level_builders[lvl](ctx)  # type: ignore[operator]

    validate_planned_operations(ctx.planned, manifest)

    per_level = Counter(op.level for op in ctx.planned)
    per_action = Counter(op.action for op in ctx.planned)
    return {
        "mode": "dry_run",
        "profile": config.profile,
        "level": target_level,
        "description": LEVEL_DESCRIPTIONS[target_level],
        "baseDate": base_date.isoformat(),
        "operations": {
            "total": len(ctx.planned),
            "byLevel": {str(k): per_level[k] for k in sorted(per_level)},
            "byAction": dict(sorted(per_action.items())),
        },
    }


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    try:
        raw_config = args.config.read_text(encoding="utf-8")
        config = SeedConfig.model_validate_json(raw_config)
    except OSError, UnicodeError, ValidationError:
        print(
            "El archivo de configuración no es válido o no se pudo leer",
            file=sys.stderr,
        )
        return 2

    if args.profile:
        config.profile = args.profile
    if args.owner_subject:
        config.owner.subject = args.owner_subject
    if args.assistant_subject:
        config.assistant.subject = args.assistant_subject

    level_builders = builders_for_profile(config.profile)

    issuer = args.issuer or config.issuer or os.environ.get("OIDC_ISSUER")
    if not issuer:
        print("Configura --issuer, issuer en el JSON u OIDC_ISSUER", file=sys.stderr)
        return 2

    try:
        if args.base_date is not None:
            base_date = date.fromisoformat(args.base_date)
        else:
            tz = resolve_timezone(config.practice.time_zone)
            base_date = datetime.now(tz).date()
    except ValueError:
        print("La fecha --base-date debe usar formato YYYY-MM-DD", file=sys.stderr)
        return 2

    profile_key = config.profile_key(issuer)
    try:
        manifest = SeedManifest.load(
            args.manifest, profile_key=profile_key, base_date=base_date.isoformat()
        )
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        print(f"No se pudo cargar el manifiesto: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        try:
            summary = _run_dry(
                config=config,
                manifest=manifest,
                base_date=base_date,
                target_level=args.level,
                level_builders=level_builders,
            )
        except (ValidationError, ValueError) as exc:
            print(f"Error de validación en dry-run: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    uri = os.environ.get("SEED_DATABASE_URI") or os.environ.get(
        "BOOTSTRAP_DATABASE_URI"
    )
    if not uri:
        print(
            "Configura SEED_DATABASE_URI o BOOTSTRAP_DATABASE_URI con la conexión a PostgreSQL",
            file=sys.stderr,
        )
        return 2

    try:
        validate_database_uri(uri)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        summary = asyncio.run(
            execute_live_seed(
                db_uri=uri,
                issuer=issuer,
                config=config,
                manifest=manifest,
                base_date=base_date,
                target_level=args.level,
                level_builders=level_builders,
            )
        )
        summary["profile"] = config.profile
    except SeedOperationError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except SQLAlchemyError, PostgresError, OSError, TimeoutError, RuntimeError:
        print(
            "No se pudo completar el sembrado contra PostgreSQL; revisa conexión, migraciones y estado",
            file=sys.stderr,
        )
        return 2

    try:
        manifest.save(args.manifest)
    except OSError:
        print(
            "El sembrado terminó pero no se pudo guardar el manifiesto", file=sys.stderr
        )
        return 2

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
