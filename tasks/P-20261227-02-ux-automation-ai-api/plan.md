# P-20261227-02-ux-automation-ai-api: Contratos Unificados, Adjuntos Binarios, BCV Worker y Créditos IA (API)

**Status:** Draft  
**Created:** 2026-12-27  
**Updated:** 2026-12-27  
**Task list:** [todo.md](todo.md)  
**Related plans (sin solapamiento):**
- Espejo de escritorio: [P-20261227-02-ux-automation-ai-desktop](../../../nightingale/tasks/P-20261227-02-ux-automation-ai-desktop/plan.md) (`Draft`)
- Medicina General y base transversal: [P-20261227-01-general-medicine-core-api](../P-20261227-01-general-medicine-core-api/plan.md) (`Draft`)
- Comunicaciones (`D46`): [P-20261218-02-communications-kapso-mailpit-api](../P-20261218-02-communications-kapso-mailpit-api/plan.md) (`Draft`)
- Almacenamiento Garage (`D47`): [P-20261218-03-garage-object-storage-api](../P-20261218-03-garage-object-storage-api/plan.md) (`Draft` — prerequisito productivo para almacenamiento binario real de adjuntos y evidencias)

## Overview

Resolver las brechas de backend y contratos detectadas en la auditoría de `nightingale-api` para desbloquear flujos rápidos de un solo paso en Desktop y habilitar la **Opción 2 de IA (Créditos prepago vía OpenRouter ZDR)**:

1. **Fase 1 — Permisos Unificados, Invitaciones por Código y BCV Worker (`T01`–`T04` → `C01`):** unificar lectura y escritura de permisos de miembro (`GET .../permissions` + `SetMemberPermissions`), incorporar códigos/enlaces canjeables de invitación (`POST /v1/me/invitations/redeem`) sin depender de UUIDs crudos ni usar `email` como llave de identidad (`D06`/`D45`), mover `_bcv_sync_loop` fuera del lifespan de Uvicorn hacia un proceso/lock único en PostgreSQL, y exportar contratos `api-v1`.
2. **Fase 2 — Acciones Online Atómicas y Adjuntos Binarios Reales (`T05`–`T08` → `C02`):** añadir `CreateAndIssuePatientCharge` (`billing`) y `CreateAndEmitClinicalDocument` (`clinical_documents` con revalidación `D58`) en 1 `transaction(db)`, habilitar subida binaria multipart `POST .../report-attachments` (10–15 MB fuera de `transaction(db)` sobre almacenamiento privado `D47`, retirando `content_base64` del canal JSON de 64 KB de `sync/operations`), y exportar contratos `api-v1`.
3. **Fase 3 — Componente `ai_credits` (Proxy OpenRouter ZDR + Ledger USD/VES BCV) (`T09`–`T11` → `C03`):** crear el componente hexagonal `src/api/ai_credits/` con ledger inmutable en micro-USD, recargas USD/VES a tasa BCV verificadas manualmente por operador (`D15`/`D22`/`D24`), proxy stateless hacia OpenRouter con `data_collection: "deny"` (ZDR obligatorio), cero logging de prompts o respuestas clínicas, y compuerta completa de estructura/PostgreSQL/contratos.

## Source of Truth

- [AGENTS.md](../../AGENTS.md), [docs/architecture.md](../../docs/architecture.md) y [docs/nightingale-api.md](../../docs/nightingale-api.md).
- [Registro de decisiones](../../docs/decisions.md) (`D01`–`D03`, `D06`, `D10`, `D15`, `D17`, `D21`–`D24`, `D45`, `D47`, `D52`, `D58`).
- [Especificación de Voz e IA (Desktop)](../../../nightingale/docs/specifications/voice-and-ai-assistant.md) y [Auditoría Integral](../../../nightingale/tasks/P-20261227-02-ux-automation-ai-desktop/audit.md).
- Código base verificado: `src/application.py`, `src/core/constants.py`, `src/api/accounts/`, `src/api/authorization/`, `src/api/billing/`, `src/api/clinical_documents/`, `src/api/diagnostic_results/`, `src/api/subscriptions/`, `src/api/sync/domain/operations.py`, `tests/test_project_structure.py`, `scripts/export_contracts.py`.

## Architecture Decisions (Propuestas `D63` – `D67`, sujetas a aprobación en `C01`–`C03`)

- **`D63` · Permisos de miembro unificados:** exponer `GET /v1/accounts/{account_id}/members/{user_id}/permissions` (resolviendo también la ausencia actual de lectura de `clinical_document_permissions`) y la acción `SetMemberPermissions` con parche parcial por bloque (`clinical`, `clinicalDocuments`, `inventory`, `billing`) en una única `transaction(db)` y un único incremento de `membership.version`.
- **`D64` · Invitaciones por código/token canjeable (`D06`/`D45`):** permitir crear una invitación dirigida a un `invitee_user_id` conocido **o** generar un código/token opaco de un solo uso con expiración, canjeable por un usuario autenticado vía `POST /v1/me/invitations/redeem` (verificando asientos y permisos en `transaction(db)`), sin convertir `email` en llave de identidad.
- **`D65` · Acciones online atómicas `CreateAndIssuePatientCharge` y `CreateAndEmitClinicalDocument`:** conservar `Create*Draft` para uso offline/asistente y añadir variantes online atómicas que validan reglas, consumen secuencia y emiten en una sola `transaction(db)` sin dejar borradores huérfanos. En `CreateAndEmitClinicalDocument` se mantiene la revalidación `D58` (`is_adolescent_confidential`).
- **`D66` · Adjuntos diagnósticos binarios fuera de `sync/operations` (`D03`/`D47`):** agregar `POST /v1/accounts/{account_id}/patients/{patient_id}/report-attachments` (`multipart/form-data`, `UploadFile`, límite `15 MB` en `PathAwareBodyLimitMiddleware`) subiendo bytes a `report_storage` **antes** de `transaction(db)` con compensación en fallo, corrigiendo la violación de `D03` en `_apply_attachment` y retirando `content_base64` del canal JSON de 64 KB.
- **`D67` · Componente hexagonal `ai_credits` (Opción 2 OpenRouter ZDR, sin tarifa plana IA):**
  - Ledger inmutable en **micro-USD** (`1 USD = 1_000_000 micro_usd`) con reserva atómica previa al llamado (`SELECT ... FOR UPDATE` en `ai_credit_balances`) y liquidación exacta post-respuesta.
  - Recargas prepago en USD o VES (tasa BCV) con captura y verificación manual por operador de plataforma, reutilizando el patrón de `subscriptions` (`D15`, `D22`, `D24`).
  - Proxy HTTP stateless hacia OpenRouter exigiendo `provider: { data_collection: "deny" }` (ZDR) sobre una lista inicial curada de modelos rápidos y de bajo coste (`Helium`, `Hydrogen`, `Gemini Flash`, `Sonnet`, `Luna 6`). **Prohibido** persistir prompts, transcripciones, contexto de pacientes o respuestas del modelo en PostgreSQL o logs.
  - Se descarta formalmente incluir cuotas ilimitadas de IA dentro de los planes comerciales actuales (`D21`/`SU-D08`) y, por decisión del usuario (2026-12-27, cierra `AI-O01`), **no habrá micro-bono único de bienvenida**.

## Architecture Checks

- **Propietario de contratos y migraciones:** `nightingale-api` posee todas las migraciones Alembic, el catálogo OpenAPI/batch (`scripts/export_contracts.py`) y la validación transaccional en PostgreSQL.
- **Límites de transacción (`D03`):** ninguna llamada HTTP externa (OpenRouter, Garage/S3, scraping BCV) ocurre dentro de `transaction(db)`; los DAOs operan siempre con `commit=False`.
- **Ejecución secuencial:** una tarea a la vez por convergencia en `src/api/sync/domain/operations.py`, `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`) y ratchets de `tests/test_project_structure.py`.

## Dependency Order

```text
Fase 1 (T01..T04 -> C01: Permisos unificados, invitaciones por código, BCV worker, contracts)
  └──► Fase 2 (T05..T08 -> C02: CreateAndIssueCharge, CreateAndEmitDocument, multipart report-attachments, contracts)
         └──► Fase 3 (T09..T11 -> C03: Componente ai_credits ledger + proxy OpenRouter ZDR + suite completa)
```

## Task List

### Phase 1: Permisos Unificados, Invitaciones por Código y BCV Worker
- [ ] T01: Implementar `GET .../members/{user_id}/permissions` y acción unificada `SetMemberPermissions` en `accounts` / `sync`
- [ ] T02: Implementar códigos/tokens canjeables de invitación (`POST /v1/me/invitations/redeem`) en `accounts` respetando `D06`/`D45`
- [ ] T03: Extraer `_bcv_sync_loop` de `application.py` hacia worker/lock único en PostgreSQL y exponer frescura de tasa global
- [ ] T04: Crear migración Alembic de Fase 1, actualizar `KNOWN_DAO_NAMES` y exportar contratos `api-v1`

### C01: Checkpoint API Fase 1
- [ ] Estructura (20 componentes), unitarias, PostgreSQL y `export_contracts.py --check` aprobados por el usuario

### Phase 2: Acciones Online Atómicas y Adjuntos Binarios Reales
- [ ] T05: Implementar acción online atómica `CreateAndIssuePatientCharge` en `billing` (`1` transacción)
- [ ] T06: Implementar acción online atómica `CreateAndEmitClinicalDocument` en `clinical_documents` con revalidación `D58`
- [ ] T07: Implementar `POST .../report-attachments` multipart (15 MB) fuera de `transaction(db)` y retirar `content_base64` de `sync/operations`
- [ ] T08: Crear migración Alembic de Fase 2, verificar PostgreSQL y exportar contratos `api-v1`

### C02: Checkpoint API Fase 2
- [ ] Estructura, unitarias, aislamiento `D03` (cero I/O en DB tx), PostgreSQL y `export_contracts.py --check` aprobados por el usuario

### Phase 3: Componente `ai_credits` (OpenRouter ZDR + Ledger USD/VES BCV)
- [ ] T09: Implementar dominio, repositorio, ledger micro-USD y reportes/verificación USD/VES BCV en `src/api/ai_credits/` + migración Alembic
- [ ] T10: Implementar proxy stateless OpenRouter con ZDR obligatorio, reserva/liquidación atómica y cero logging clínico
- [ ] T11: Añadir pruebas hexagonales (21 componentes), concurrencia de saldo y exportar contratos `api-v1`

### C03: Checkpoint Final API
- [ ] Suite completa de estructura, unitarias, PostgreSQL vivo y `export_contracts.py --check` aprobados por el usuario

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Condición de carrera en saldo de `ai_credits` ante peticiones concurrentes | High | Reserva atómica previa con `SELECT ... FOR UPDATE` en PostgreSQL y liquidación/reembolso idempotente por `request_id`. |
| Timeout o fallo de Garage/OpenRouter dejando transacción bloqueada | High | Ejecutar toda subida binaria y llamado OpenRouter **fuera** de `transaction(db)` con compensación/limpieza explícita (`D03`). |
| Superación de ratchets estructurales en `test_project_structure.py` | Medium | Mantener arquitectura hexagonal estricta (`domain`/`application`/`repository`/`infrastructure`), cero `commit=True` en DAOs y verificar estructura en cada tarea. |

## Open Questions

- **`AI-O01` cerrada (2026-12-27):** no habrá micro-bono único de bienvenida.
- **`AI-O02` parcialmente cerrada (2026-12-27):** catálogo inicial ZDR fijado en modelos rápidos y de bajo coste (`Helium`, `Hydrogen`, `Gemini Flash`, `Sonnet`, `Luna 6`); permanece abierto únicamente definir el margen operativo transparente sobre el costo de OpenRouter antes de iniciar `T09`.
