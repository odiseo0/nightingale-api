# P-20261227-02-ux-automation-ai-api: Contratos Unificados, Adjuntos Binarios, BCV Worker y Créditos IA (API)

**Status:** In progress (Bloque A: Fases 1–2 aprobadas; Fase 3 bloqueada hasta cerrar AI-O02 y AI-O07)  
**Created:** 2026-12-27  
**Updated:** 2026-12-29  
**Task list:** [todo.md](todo.md)  
**Related plans (sin solapamiento):**
- Espejo de escritorio: [P-20261227-02-ux-automation-ai-desktop](../../../nightingale/tasks/P-20261227-02-ux-automation-ai-desktop/plan.md) (`In progress — Bloque A: Fases 1–4; Fases 5–6 bloqueadas`)
- Medicina General y base transversal: [P-20261227-01-general-medicine-core-api](../P-20261227-01-general-medicine-core-api/plan.md) (`Completed`, 2026-12-28; `D59`–`D62`, `alembic head 20261229_01_performance_indexes.py`, contrato `api-v1`: `225 paths, 482 HTTP schemas, 191 batch actions`)
- Comunicaciones (`D46`): [P-20261218-02-communications-kapso-mailpit-api](../P-20261218-02-communications-kapso-mailpit-api/plan.md) (`Draft`)
- Almacenamiento Garage (`D47`): [P-20261218-03-garage-object-storage-api](../P-20261218-03-garage-object-storage-api/plan.md) (`Draft` — prerrequisito productivo para almacenamiento binario real de adjuntos y evidencias; si no se ejecuta antes de Fase 2, `T07` implementará `report_storage.delete()` sobre el servicio actual `local` + S3 para cumplir la compensación `D03` sin quedar bloqueado)

## Overview

Resolver las brechas de backend y contratos detectadas en la auditoría de `nightingale-api` para desbloquear flujos rápidos de un solo paso en Desktop y habilitar la **Opción 2 de IA (Créditos prepago vía OpenRouter ZDR)**:

1. **Fase 1 — Permisos Unificados, Invitaciones por Código y BCV Worker (`T01`–`T04` → `C01`):** unificar lectura y escritura de permisos de miembro (`GET .../permissions` + `SetMemberPermissions`), incorporar códigos/enlaces canjeables de invitación (`POST /v1/accounts/{account_id}/invitations/code` + `POST /v1/me/invitations/redeem`) sin depender de UUIDs crudos ni usar `email` como llave de identidad (`D06`/`D45`), mover `_bcv_sync_loop` fuera del lifespan de Uvicorn hacia un proceso/lock único en PostgreSQL, y exportar contratos `api-v1`.
2. **Fase 2 — Acciones Online Atómicas y Adjuntos Binarios Reales (`T05`–`T08` → `C02`):** añadir `CreateAndIssuePatientCharge` (`billing`) y `CreateAndEmitClinicalDocument` (`clinical_documents` con revalidación `D58`/`D60`/`D62`) en 1 `transaction(db)` y render/storage PDF fuera de transacción, habilitar subida binaria multipart `POST .../report-attachments` (15 MB con `MAX_ATTACHMENT_BODY_BYTES` fuera de `transaction(db)`, `report_storage.delete()` compensatorio, idempotencia por `attachmentId`, propagación en `change_log` y retiro de `content_base64` de `sync/operations`), y exportar contratos `api-v1`.
3. **Fase 3 — Componente `ai_credits` (Proxy OpenRouter ZDR + Ledger USD/VES BCV) (`T09`–`T11` → `C03`):** crear el componente hexagonal `src/api/ai_credits/` con ledger inmutable en micro-USD, recargas USD/VES a tasa BCV verificadas manualmente por operador (`D15`/`D22`/`D24`), proxy stateless hacia OpenRouter con `provider: { "data_collection": "deny", "zdr": true, "allow_fallbacks": false }` (ZDR obligatorio), reserva *worst-case* con TTL/reconciliación, gobernanza de gasto por rol (`AI-O07`), cero logging de prompts o respuestas clínicas, y compuerta completa de estructura/PostgreSQL/contratos.

## Source of Truth

- [AGENTS.md](../../AGENTS.md), [docs/architecture.md](../../docs/architecture.md) y [docs/nightingale-api.md](../../docs/nightingale-api.md).
- [Registro de decisiones](../../docs/decisions.md) (`D01`–`D03`, `D06`, `D10`, `D15`, `D17`, `D21`–`D24`, `D45`, `D47`, `D52`, `D58`, `D59`–`D62`).
- [Especificación de Voz e IA (Desktop)](../../../nightingale/docs/specifications/voice-and-ai-assistant.md) y [Auditoría Integral](../../../nightingale/tasks/P-20261227-02-ux-automation-ai-desktop/audit.md).
- Código base verificado (`alembic head 20261229_01_performance_indexes.py`): `src/application.py`, `src/core/constants.py`, `src/core/services/report_storage.py`, `src/api/accounts/`, `src/api/authorization/`, `src/api/billing/`, `src/api/clinical_documents/`, `src/api/diagnostic_results/`, `src/api/subscriptions/`, `src/api/sync/domain/operations.py`, `tests/test_project_structure.py`, `tests/test_accounts_structure.py`, `scripts/export_contracts.py`.

## Architecture Decisions (Propuestas `D63` – `D67`, sujetas a aprobación en `C01`–`C03`)

- **`D63` · Permisos de miembro unificados:** exponer `GET /v1/accounts/{account_id}/members/{user_id}/permissions` (resolviendo también la ausencia actual de lectura de `clinical_document_permissions`) y la acción `SetMemberPermissions` (en `onlineOnlyActions` de `sync/operations`) con parche parcial por bloque (`clinical`, `clinicalDocuments`, `inventory`, `billing`) en una única `transaction(db)` y un único incremento de `membership.version`.
- **`D64` · Invitaciones por código/token canjeable (`D06`/`D45`):** extender `AccountInvitation` (`invitee_user_id` pasa a nullable + `redeem_token_hash` con índice único y expiración, sin almacenar el token en texto claro) para crear una invitación dirigida a un `invitee_user_id` conocido **o** generar un código/token opaco de un solo uso con expiración vía `POST /v1/accounts/{account_id}/invitations/code`, canjeable por un usuario autenticado vía `POST /v1/me/invitations/redeem` (verificando asientos y permisos en `transaction(db)`), sin convertir `email` en llave de identidad.
- **`D65` · Acciones online atómicas `CreateAndIssuePatientCharge` y `CreateAndEmitClinicalDocument`:** conservar `Create*Draft` para uso offline/asistente y añadir variantes `onlineOnlyActions` en `sync/operations` siguiendo el mismo patrón de cableado que `EmitClinicalDocument` (`policies.py`, `constants.py`, `capabilities_cases.py`, `sync/domain/operations.py`, `offline_cases.py`). Validan reglas, consumen secuencia y emiten en una sola `transaction(db)` sin dejar borradores huérfanos. `CreateAndEmitClinicalDocument` usa un payload discriminado por `documentType` que reutiliza los payloads tipados de los 8 tipos documentales vigentes (`prescription`, `diagnostic_order`, `informed_consent`, `parent_guidance`, `vaccination_certificate`, `medical_leave`, `medical_certificate`, `specialist_referral`), revalida `D58` (`is_adolescent_confidential`), `D60` (`REP`/`CST`/`REF`) y `D62` (`encounter.record_status == "valid"`, admitiendo vínculos a atenciones `open` y `closed`, prohibido en `entered-in-error`). Las filas de artefactos PDF se registran en estado `pending` dentro de `transaction(db)` y su renderizado/almacenamiento en `report_storage` ocurre bajo demanda y **estrictamente fuera de `transaction(db)` (`D03`)** vía `artifact_cases.render_and_store_artifact`.
- **`D66` · Adjuntos diagnósticos binarios fuera de `sync/operations` (`D03`/`D47`):** agregar `POST /v1/accounts/{account_id}/patients/{patient_id}/report-attachments` (`multipart/form-data`, `UploadFile`, con una tercera constante `MAX_ATTACHMENT_BODY_BYTES = 15 * 1024 * 1024` y regla dedicada en `PathAwareBodyLimitMiddleware`, **sin** elevar `MAX_EVIDENCE_BODY_BYTES` de 6 MB de `billing`/`subscriptions`), exigiendo idempotencia por `attachmentId` (`UUIDv7` en el formulario) + verificación `sha256`. Sube bytes a `report_storage` **antes** de `transaction(db)`, implementa `report_storage.delete(storage_key)` en `src/core/services/report_storage.py` (local + S3, compatible con `D47`) para compensación real ante fallo en PostgreSQL, emite el evento correspondiente en `change_log` dentro de `transaction(db)` para propagación multi-dispositivo vía `sync` y retira `UploadReportAttachment` (`content_base64`) del canal JSON de 64 KB de `sync/operations` actualizando pruebas y contratos.
- **`D67` · Componente hexagonal `ai_credits` (Opción 2 OpenRouter ZDR, sin tarifa plana IA):**
  - Ledger inmutable en **micro-USD** (`1 USD = 1_000_000 micro_usd`) con reserva atómica previa *worst-case* (`SELECT ... FOR UPDATE` en `ai_credit_balances`) en estado `pending` con TTL/reconciliación automática (liberación tras timeout si el proceso cae en vuelo) y liquidación exacta post-respuesta.
  - Gobernanza de gasto por rol: `owner` por defecto y política configurable para asistentes según cierre de `AI-O07`.
  - Recargas prepago en USD o VES (tasa BCV) con captura y verificación manual por operador de plataforma, reutilizando el patrón de `subscriptions` (`D15`, `D22`, `D24`). La ruta multipart de evidencia de pago (`POST /v1/accounts/{account_id}/ai-credits/topup-reports/{report_id}/evidence`) debe quedar autorizada en `PathAwareBodyLimitMiddleware` (`src/application.py`) con límite `MAX_EVIDENCE_BODY_BYTES` (6 MB, igual que `subscriptions`/`billing`) y almacenar los bytes en `report_storage` estrictamente fuera de `transaction(db)` (`D03`).
  - Proxy HTTP stateless hacia OpenRouter exigiendo en cada petición `provider: { "data_collection": "deny", "zdr": true, "allow_fallbacks": false }` más enforcement ZDR-only a nivel de cuenta/guardrail en OpenRouter (excluyendo *Safety Retention*). El catálogo inicial de **slugs públicos exactos de OpenRouter** (`provider/model-slug` con `zdr: true` verificado en `/api/v1/models`) y el margen operativo transparente quedan pendientes de cierre en `AI-O02` antes de iniciar `T09`. **Prohibido** persistir prompts, transcripciones, contexto de pacientes o respuestas del modelo en PostgreSQL o logs.
  - Se descarta formalmente incluir cuotas ilimitadas de IA dentro de los planes comerciales actuales (`D21`/`SU-D08`) y, por decisión del usuario (2026-12-27, cierra `AI-O01`), **no habrá micro-bono único de bienvenida**.

## Architecture Checks

- **Propietario de contratos y migraciones:** `nightingale-api` posee todas las migraciones Alembic (base actual: `20261229_01_performance_indexes.py`), el catálogo OpenAPI/batch (`scripts/export_contracts.py`) y la validación transaccional en PostgreSQL.
- **Límites de transacción (`D03`):** ninguna llamada HTTP externa (OpenRouter, Garage/S3, scraping BCV) ni renderizado/almacenamiento de PDF o adjuntos ocurre dentro de `transaction(db)`; los DAOs operan siempre con `commit=False`.
- **Bloqueo selectivo:** Fases 1–2 (`T01`–`T08` → `C01`–`C02`) pueden ejecutarse de inmediato sin depender de `AI-O02`/`AI-O07`. Fase 3 (`T09`–`T11` → `C03`) queda bloqueada únicamente hasta cerrar `AI-O02` y `AI-O07`.
- **Ejecución secuencial:** una tarea a la vez por convergencia en `src/api/sync/domain/operations.py`, `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`) y ratchets de `tests/test_project_structure.py`.

## Dependency Order

```text
Fase 1 (T01..T04 -> C01: Permisos unificados, invitaciones por código, BCV worker, contracts)
  └──► Fase 2 (T05..T08 -> C02: CreateAndIssueCharge, CreateAndEmitDocument, multipart report-attachments, contracts)
         └──► Fase 3 (T09..T11 -> C03: Componente ai_credits ledger + proxy OpenRouter ZDR + suite completa)
```

## Task List

### Phase 1: Permisos Unificados, Invitaciones por Código y BCV Worker
- [x] T01: Implementar `GET .../members/{user_id}/permissions` y acción unificada `SetMemberPermissions` en `accounts` / `sync`
- [x] T02: Implementar códigos/tokens canjeables de invitación (`POST /v1/me/invitations/redeem`) en `accounts` respetando `D06`/`D45`
- [x] T03: Extraer `_bcv_sync_loop` de `application.py` hacia worker/lock único en PostgreSQL y exponer frescura de tasa global
- [x] T04: Crear migración Alembic de Fase 1, actualizar `KNOWN_DAO_NAMES` y exportar contratos `api-v1`

### C01: Checkpoint API Fase 1
- [x] Estructura (20 componentes), unitarias, PostgreSQL y `export_contracts.py --check` aprobados por el usuario *(aprobado el 2026-12-29; validación PostgreSQL en vivo pendiente hasta levantar instancia local)*

### Phase 2: Acciones Online Atómicas y Adjuntos Binarios Reales
- [ ] T05: Implementar acción online atómica `CreateAndIssuePatientCharge` en `billing` (`1` transacción)
- [ ] T06: Implementar acción online atómica `CreateAndEmitClinicalDocument` en `clinical_documents` (8 tipos, revalidación `D58`/`D60`/`D62` y PDF fuera de tx)
- [ ] T07: Implementar `POST .../report-attachments` multipart (15 MB, `report_storage.delete()` compensatorio, idempotente, `change_log`) fuera de `transaction(db)` y retirar `UploadReportAttachment` (`content_base64`) de `sync/operations`
- [ ] T08: Crear migración Alembic de Fase 2, verificar PostgreSQL y exportar contratos `api-v1`

### C02: Checkpoint API Fase 2
- [ ] Estructura, unitarias, aislamiento `D03` (cero I/O en DB tx), PostgreSQL y `export_contracts.py --check` aprobados por el usuario

### Phase 3: Componente `ai_credits` (OpenRouter ZDR + Ledger USD/VES BCV)
- [ ] T09: Implementar dominio, repositorio, ledger micro-USD y reportes/verificación USD/VES BCV en `src/api/ai_credits/` + migración Alembic *(requiere cerrar `AI-O02` y `AI-O07`)*
- [ ] T10: Implementar proxy stateless OpenRouter con `data_collection: "deny"`, `zdr: true`, `allow_fallbacks: false`, reserva *worst-case* con TTL/reconciliación y cero logging clínico
- [ ] T11: Registrar `ai_credits` en pruebas hexagonales dinámicas (`tests/test_accounts_structure.py`, 21 componentes), pruebas de concurrencia y exportar contratos `api-v1`

### C03: Checkpoint Final API
- [ ] Suite completa de estructura, unitarias, PostgreSQL vivo y `export_contracts.py --check` aprobados por el usuario

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Condición de carrera en saldo de `ai_credits` ante peticiones concurrentes | High | Reserva atómica previa *worst-case* con `SELECT ... FOR UPDATE` en PostgreSQL y liquidación/reembolso idempotente por `request_id`. |
| Reservas `pending` colgadas en `ai_credits` por caída o reinicio del proceso API durante llamada externa | High | Persistir `expires_at` (TTL corto) en cada reserva y ejecutar tarea/barrido de reconciliación idempotente que libera reservas vencidas sin liquidación. |
| Timeout o fallo de Garage/S3/OpenRouter dejando transacción bloqueada | High | Ejecutar toda subida binaria, render PDF y llamado OpenRouter **fuera** de `transaction(db)` con compensación `report_storage.delete()` explícita (`D03`). |
| Superación de ratchets estructurales en `test_project_structure.py` | Medium | Mantener arquitectura hexagonal estricta (`domain`/`application`/`repository`/`infrastructure`), cero `commit=True` en DAOs y verificar estructura en cada tarea. |

## Open Questions

- **`AI-O01` cerrada (2026-12-27):** no habrá micro-bono único de bienvenida.
- **`AI-O02` abierta (pendiente antes de `T09`):** definir los **slugs públicos exactos de OpenRouter** (`provider/model-slug` verificados con `zdr: true` en `/api/v1/models`) para los perfiles *Rápido* y *Profundo* —en sustitución de las etiquetas informales previas no mapeadas— junto con el margen operativo transparente sobre el costo de OpenRouter.
- **`AI-O07` abierta (pendiente antes de `T09`):** definir la política de autorización y cuota de consumo de `ai_credits` dentro de la cuenta (solo `owner` vs. habilitación opt-in para asistentes con límite diario/mensual) para evitar agotamiento involuntario del saldo prepago.
