# P-20261218-03-garage-object-storage-api: Almacenamiento Privado de Objetos con Garage Self-Hosted en Nightingale API

**Status:** In progress
**Created:** 2026-12-18
**Updated:** 2026-12-30
**Task list:** [todo.md](todo.md)

## Overview

Reemplazar **Amazon S3** y la dependencia actual `aioaws` / `httpx2` en `nightingale-api` por **Garage v2** self-hosted (`dxflrs/garage:v2.x` con versión fijada) y un cliente nativo **AWS SigV4 path-style** asíncrono sobre `httpx==0.28.1` + biblioteca estándar Python (`src/core/services/garage_storage.py`) detrás de `src/core/services/report_storage.py`, cubriendo los **4 módulos y 7 archivos consumidores** de objetos privados (`diagnostic_results/report_cases.py`, `subscriptions/evidence_cases.py` + `review_cases.py`, `billing/evidence_cases.py` + `receipt_cases.py`, `clinical_documents/artifact_cases.py` + `patient_cases.py`), su entorno local reproducible en `compose.yaml`, el script de migración sobre las **5 tablas vivas** (sin mutar la historia inmutable `report_attachment_histories`), el probe en vivo contra Garage + PostgreSQL reales y la actualización de `sourceSha256` en `contracts/api-v1/`.

**Impacto en escritorio (`nightingale`):** ninguno. El escritorio no interactúa jamás con Garage ni S3; toda carga y descarga binaria circula por endpoints autenticados de `nightingale-api`, por lo que no requiere plan espejo.

**Prerrequisitos explícitos de ejecución:**
- [P-20261218-01-authentik-native-login-api](../P-20261218-01-authentik-native-login-api/plan.md) **`C01` aceptado** antes de ejecutar `T02` (modificación compartida de `compose.yaml`, `.env.example` y `docs/operations/development.md`).
- [P-20261218-03-garage-object-storage-api](plan.md) **`C01` aceptado** (cerrando `ST-O01`–`ST-O04` en `T01`) antes de ejecutar `T04`–`T07`.
- [P-20261218-01-authentik-native-login-api](../P-20261218-01-authentik-native-login-api/plan.md) **`C04` aceptado** antes de ejecutar `T10` (`scripts/export_contracts.py` y `--check` para refrescar `sourceSha256` en `contracts/api-v1/`).

## Source of Truth

- [Especificación técnica de almacenamiento con Garage](../../docs/object-storage.md) (`ST-D01`–`ST-D08` y pendientes `ST-O01`–`ST-O04`).
- [Registro de decisiones](../../docs/decisions.md) (`D19`, `D24`, `D28`, `D30`, `D47`).
- [Arquitectura de API](../../docs/architecture.md) y [guía de desarrollo](../../docs/operations/development.md).
- Código actual verificado: `src/settings/storage_settings.py`, `src/core/services/report_storage.py`, `src/core/services/private_evidence.py`, `src/application.py`, `pyproject.toml`, `src/api/diagnostic_results/application/report_cases.py`, `src/api/subscriptions/application/evidence_cases.py`, `src/api/subscriptions/application/review_cases.py`, `src/api/billing/application/evidence_cases.py`, `src/api/billing/application/receipt_cases.py`, `src/api/clinical_documents/application/artifact_cases.py`, `src/api/clinical_documents/application/patient_cases.py` y `tests/test_audit_fixes.py`.
- Documentación oficial de Garage HQ:
  - Garage Docs: `https://garagehq.deuxfleurs.fr/`
  - S3 Compatibility: `https://garagehq.deuxfleurs.fr/documentation/reference-manual/s3-compatibility/`
  - Configuration (`garage.toml`): `https://garagehq.deuxfleurs.fr/documentation/reference-manual/configuration/`
  - Admin API v2: `https://garagehq.deuxfleurs.fr/api/garage-admin-v2.html`

## Architecture Decisions

- **Retiro de Amazon S3 y `aioaws` (`ST-D01`, `ST-D02`, `D47`):** se eliminan los 5 defectos observados en `aioaws` + `report_storage.py` (`POST` multipart de formulario en lugar de `PutObject` `PUT`, esquema `https` fijo que bloquea `http://garage:3900`, URLs virtual-hosted incompatibles con path-style, firma SigV4 sin puerto `:3900` en `Host`, y ausencia de mapeo `404` → `StorageNotFoundError` / `delete()` / `head()`). El cliente nuevo vive en `src/core/services/garage_storage.py` usando únicamente `httpx==0.28.1` (ya fijado) y stdlib, sin añadir dependencias externas.
- **Compatibilidad de pruebas con `STORAGE_ROOT` mutable (`ST-D05`):** `StorageSettings` conserva `STORAGE_ROOT` mutable en runtime (sin `frozen=True`) y `STORAGE_BACKEND = "local"` por defecto en desarrollo/pruebas para que las pruebas existentes (`test_billing_evidence.py`, `test_clinical_documents_http.py`, etc.) sigan pasando sin cambios, mientras rechaza `STORAGE_BACKEND = "local"` cuando `API_ENVIRONMENT == "production"`.
- **Integridad y errores diferenciados en los 7 consumidores (`ST-D03`, `ST-D04`):** `PutObject` envía `x-amz-content-sha256` real calculado sobre los bytes para verificación en Garage; `GetObject` traduce HTTP `404` / `<Code>NoSuchKey</Code>` a `StorageNotFoundError` y fallos de red/timeout/`403`/`5xx` a `StorageError`. Los 7 archivos consumidores distinguen ambos errores sin filtrar credenciales ni URLs internas.
- **Bootstrap seguro vía Admin API v2 y TOML sin secretos (`ST-D06`):** `docker/garage/garage.toml` coloca `rpc_bind_addr = "[::]:3901"` como clave de nivel superior sin secretos en claro; `GARAGE_RPC_SECRET` y `GARAGE_ADMIN_TOKEN` se pasan por entorno en `compose.yaml` y `scripts/bootstrap_garage.py` aprovisiona layout, llave y bucket vía Admin API v2 (`3903`) sin montar jamás `/var/run/docker.sock`.
- **Migración acotada a 5 tablas vivas y refresco de `sourceSha256` (`ST-D07`, `ST-D08`):** `scripts/migrate_local_to_garage.py` migra únicamente las 5 tablas vivas (`report_attachments`, `subscription_payment_evidences`, `patient_payment_evidences`, `patient_payment_receipts`, `clinical_document_artifacts`) y jamás muta `report_attachment_histories`. En `T10`, `scripts/export_contracts.py` actualiza `sourceSha256` en `contracts/api-v1/` (sin alterar rutas ni esquemas HTTP) y pasa `--check`.

## Dependency Order

```text
Fase 1 · Decisiones, Stack Local Garage y Configuración (T01–T03 → C01)
  T01 (Cerrar ST-O01..ST-O04 en docs/object-storage.md y docs/decisions.md D47)
   ├──► T02 (docker/garage/garage.toml + bootstrap_garage.py + compose.yaml + .env.example; req: P-20261218-01 C01)
   └──► T03 (Ampliar src/settings/storage_settings.py con STORAGE_ROOT mutable + tests/test_storage_settings.py)
          └──► [C01 · Revisión de D47, stack Garage saludable y configuración]
                 │
Fase 2 · Cliente SigV4 Path-Style, Adaptador y 7 Consumidores (T04–T07 → C02)
                 ▼
                T04 (src/core/services/garage_storage.py SigV4 path-style sobre httpx + tests)
                 └──► T05 (Refactor report_storage.py + lifespan application.py + retiro aioaws/httpx2 en pyproject/uv.lock)
                        ├──► T06 (Alinear StorageNotFoundError/StorageError en subscriptions y billing: 4 archivos)
                        └──► T07 (Alinear en clinical_documents y verificar diagnostic_results: 3 archivos)
                               └──► [C02 · Revisión de cliente Garage, retiro aioaws y 7 consumidores]
                                      │
Fase 3 · Migración de 5 Tablas Vivas, Probe en Vivo y Cierre (T08–T10 → C03)
                                      ▼
                                     T08 (scripts/migrate_local_to_garage.py sobre 5 tablas vivas sin mutar historias + tests)
                                      ├──► T09 (Probe en vivo test-support/storage/check.py contra Garage + PG reales)
                                      └──► T10 (Suite completa, test_*structure*.py, export_contracts --check y docs; req: P-20261218-01 C04)
                                             └──► [C03 · Aceptación final de Garage en Nightingale API]
```

## Task List

### Phase 1: Decisiones operativas, entorno local Garage y configuración (`T01`–`T03`)
- [ ] T01: Cerrar decisiones operativas `ST-O01`–`ST-O04` con el usuario y consolidar `D47` en `docs/object-storage.md` y `docs/decisions.md`
- [ ] T02: *(Diferida a infraestructura manual / Compose / Terraform por instrucción del usuario el 2026-12-30)* Configurar `docker/garage/garage.toml` (sin secretos, `rpc_bind_addr` top-level), `scripts/bootstrap_garage.py` (Admin API v2 sin `docker.sock`), `compose.yaml`, `.env.example` y `docs/operations/development.md`
- [x] T03: Ampliar `src/settings/storage_settings.py` (conservando `STORAGE_ROOT` mutable para tests, `STORAGE_BACKEND="local"` en dev y bloqueado en `production`, `SecretStr`, TLS/timeout) + `tests/test_storage_settings.py`

### C01: Revisión de `D47`, Garage local saludable y configuración validada
- [ ] `ST-O01`–`ST-O04` cerrados expresamente sin valores supuestos
- [ ] `garage` + `garage-init` levantan saludables en `compose.yaml` y crean bucket/llave vía Admin API v2 sin `docker.sock`
- [ ] `tests/test_storage_settings.py` pasa en verde; revisión y aceptación del usuario completada

### Phase 2: Cliente SigV4 path-style, adaptador y los 7 consumidores (`T04`–`T07`)
- [x] T04: Implementar cliente puro SigV4 path-style `src/core/services/garage_storage.py` (`PutObject` con `x-amz-content-sha256`, `GetObject`, `HeadObject`, `DeleteObject`, `check_ready`, puerto en `Host`) + `tests/test_garage_storage.py`
- [x] T05: Refactorizar `src/core/services/report_storage.py` (`garage://`, lectura `s3://`, `local` solo dev/tests, `delete`/`check_ready`), conectar lifecycle HTTP en `src/application.py`, retirar `aioaws` de `pyproject.toml`/`uv.lock` y añadir `tests/test_report_storage.py`
- [x] T06: Alinear manejo de `StorageNotFoundError` vs `StorageError` en `subscriptions` (`evidence_cases.py`, `review_cases.py`) y `billing` (`evidence_cases.py`, `receipt_cases.py`) + `tests/test_storage_consumers_errors.py`
- [x] T07: Alinear manejo de `StorageNotFoundError` vs `StorageError` en `clinical_documents` (`artifact_cases.py`, `patient_cases.py`) y verificar `diagnostic_results/report_cases.py` y `ai_credits` + `tests/test_storage_consumers_errors.py`

### C02: Revisión del cliente Garage, retiro de `aioaws` y los 7 consumidores
- [ ] `aioaws` y `httpx2` retirados de `pyproject.toml`/`uv.lock`; firmas SigV4 path-style y mapeo `404` → `StorageNotFoundError` verificados
- [ ] Pruebas unitarias y HTTP de `diagnostic_results`, `subscriptions`, `billing`, `clinical_documents` y `test_*structure*.py` pasan sin incrementar ratchets
- [ ] Revisión y aceptación del usuario completada

### Phase 3: Migración de 5 tablas vivas, probe en vivo y cierre (`T08`–`T10`)
- [x] T08: Implementar script administrativo idempotente `scripts/migrate_local_to_garage.py` (`MAINTENANCE_DATABASE_URI` explícita, 6 tablas vivas incluyendo `ai_credit_topup_evidences` sin mutar `report_attachment_histories`, verificación SHA-256, `--dry-run`) + `tests/test_migrate_local_to_garage.py`
- [ ] T09: Implementar probe en vivo `test-support/storage/check.py` contra Garage v2 + PostgreSQL reales cubriendo los 4 módulos/5 tablas y documentarlo en `test-support/README.md`
- [ ] T10: Ejecutar compuerta completa (`unittest`, `test_*structure*.py`), refrescar `sourceSha256` en `contracts/api-v1/*` (`scripts/export_contracts.py` y `--check`) y actualizar `docs/object-storage.md`, `docs/architecture.md`, `docs/nightingale-api.md` y `README.md`

### C03: Aceptación final de almacenamiento con Garage
- [ ] Suite completa, `test_*structure*.py`, `export_contracts.py --check` y probe en vivo Garage + PostgreSQL en verde
- [ ] Cero referencias activas a Amazon S3 / `aioaws` en runtime; aceptación final del usuario completada

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Firma AWS SigV4 rechazada por Garage (`SignatureDoesNotMatch`) al usar puerto no estándar (`:3900`) o prefijos con `/` | High | Incluir explícitamente el puerto en `Host` cuando no es `80`/`443`, normalizar RFC 3986 en path-style `/{bucket}/{key}` y validar en `T04` (unitarios) y `T09` (probe real contra Garage). |
| Ruptura de pruebas existentes que parchean `storage_settings.STORAGE_ROOT` en runtime | Medium | Mantener `StorageSettings` mutable y `STORAGE_BACKEND="local"` por defecto en dev/tests (`T03`), bloqueando `"local"` únicamente cuando `API_ENVIRONMENT == "production"`. |
| Pérdida de disponibilidad o corrupción de metadatos LMDB en cortes abruptos de producción | High | Usar `sqlite` para desarrollo single-node (`T02`) y documentar `lmdb` + `metadata_auto_snapshot_interval = "6h"` + backups en `ST-O03` (`T01`). |
| Mutación accidental de `report_attachment_histories` o discrepancia de hashes al migrar archivos locales | High | Limitar `T08` estrictamente a las 5 tablas vivas, validar SHA-256 antes/después de `PutObject`, soportar `--dry-run` y exigir `MAINTENANCE_DATABASE_URI`. |
| Colisión en `compose.yaml` o `contracts/api-v1/` con el plan activo `P-20261218-01` | Medium | Declarar prerrequisitos `P-20261218-01/C01` antes de `T02` y `P-20261218-01/C04` antes de `T10`. |

## Open Questions

- Las cuatro decisiones operativas `ST-O01`–`ST-O04` detalladas en [docs/object-storage.md §4](../../docs/object-storage.md#4-pendientes-operativos-st-o01st-o04-a-cerrar-en-t01--c01), a cerrar con el usuario en `T01` antes de pasar a código.
