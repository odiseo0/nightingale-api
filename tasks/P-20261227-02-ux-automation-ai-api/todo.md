# Task List: P-20261227-02-ux-automation-ai-api

**Plan:** [plan.md](plan.md)  
**Updated:** 2026-12-27

## T01: Implementar `GET .../members/{user_id}/permissions` y acción unificada `SetMemberPermissions`

**Status:** Todo

**Description:** Añadir el endpoint compuesto `GET /v1/accounts/{account_id}/members/{user_id}/permissions` (incluyendo `clinicalDocumentPermissions` actualmente faltante) y la acción `SetMemberPermissions` en `accounts` / `sync` para actualizar múltiples bloques de permisos en una sola `transaction(db)` y un único incremento de `membership.version`.

**Acceptance criteria:**
- [ ] `GET .../members/{user_id}/permissions` devuelve en una respuesta los permisos de clínica, documentos clínicos, inventario y facturación junto con `membershipVersion`.
- [ ] `SetMemberPermissions` aplica parches parciales en 1 sola transacción sin `VERSION_CONFLICT` entre bloques y mantiene retrocompatibilidad con acciones previas.
- [ ] Solo `owner` autorizado puede consultar o mutar permisos de miembros (`403` para asistentes/ajenos).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_accounts_structure.py tests/test_authorization_policies.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Consultar y actualizar clínica + documentos + inventario + facturación de un miembro en 1 sola llamada verificando incremento único de versión.

**Dependencies:** None

**Files likely touched:**
- `src/api/accounts/domain/permissions.py`
- `src/api/accounts/application/invitations_cases.py`
- `src/api/accounts/infrastructure/accounts_api.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T02: Implementar códigos/tokens canjeables de invitación (`POST /v1/me/invitations/redeem`)

**Status:** Todo

**Description:** Extender `accounts` para emitir invitaciones con código/token opaco de un solo uso y expiración (sin exigir que el titular conozca el `invitee_user_id` UUID de antemano) y añadir `POST /v1/me/invitations/redeem` para que cualquier usuario autenticado canjee la invitación respetando límite de asientos (`D21`) y sin usar `email` como llave de identidad (`D06`/`D45`).

**Acceptance criteria:**
- [ ] El propietario puede crear una invitación con código canjeable sin introducir UUID crudo del invitado.
- [ ] `POST /v1/me/invitations/redeem` valida vigencia, uso único, aislamiento de cuenta y límite de asientos dentro de `transaction(db)`.
- [ ] Se conserva compatibilidad con el flujo previo por `inviteeUserId`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_accounts_structure.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Generar un código de invitación, canjearlo con otro usuario autenticado y rechazar un segundo intento de reuso.

**Dependencies:** T01

**Files likely touched:**
- `src/api/accounts/domain/invitations.py`
- `src/api/accounts/application/invitations_cases.py`
- `src/api/accounts/repository/models.py`
- `src/api/accounts/infrastructure/accounts_api.py`

**Estimated scope:** M

---

## T03: Extraer `_bcv_sync_loop` hacia worker/lock único en PostgreSQL y exponer frescura de tasa global

**Status:** Todo

**Description:** Retirar `_bcv_sync_loop` del lifespan ASGI de `src/application.py` (evitando scraping paralelo entre réplicas Uvicorn) hacia un punto de entrada de worker/cron único protegido por advisory lock de PostgreSQL, y exponer `fetchedAt` / `source` de la tasa BCV vigente en el contrato de lectura.

**Acceptance criteria:**
- [ ] Múltiples réplicas HTTP de FastAPI no ejecutan scraping simultáneo a `bcv.org.ve`.
- [ ] El worker usa advisory lock de PostgreSQL para garantizar ejecución única y actualiza `bcv_exchange_rates` sin bloquear transacciones operativas.
- [ ] Los clientes reciben frescura y origen de la tasa global vigente.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_bcv_rates.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Ejecutar el worker manualmente y verificar registro único de tasa y lectura actualizada en `billing`.

**Dependencies:** None

**Files likely touched:**
- `src/application.py`
- `src/core/services/bcv_rates.py`
- `src/api/billing/application/rates_cases.py`
- `src/api/subscriptions/application/quote_cases.py`

**Estimated scope:** M

---

## T04: Crear migración Alembic de Fase 1, actualizar `KNOWN_DAO_NAMES` y exportar contratos `api-v1`

**Status:** Todo

**Description:** Generar la migración Alembic para invitaciones por código/token, registrar cualquier DAO nuevo en `KNOWN_DAO_NAMES` y ejecutar la exportación oficial de `contracts/api-v1/`.

**Acceptance criteria:**
- [ ] `alembic upgrade head` aplica limpiamente sin conflictos sobre la migración base vigente.
- [ ] `test_*structure*.py` pasa al 100% en todos los componentes.
- [ ] `uv run python scripts/export_contracts.py --check` confirma contratos sincronizados.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Verificar los nuevos esquemas en `contracts/api-v1/openapi.json` y copiar a Desktop cuando corresponda.

**Dependencies:** T01, T02, T03

**Files likely touched:**
- `migrations/versions/`
- `tests/test_accounts_structure.py`
- `contracts/api-v1/`

**Estimated scope:** S

---

## C01: Checkpoint API Fase 1

- [ ] Structure tests (`test_*structure*.py`), unit tests and PostgreSQL checks pass
- [ ] `uv run python scripts/export_contracts.py --check` passes
- [ ] Permisos unificados, códigos de invitación y BCV worker verificados
- [ ] User review is complete

---

## T05: Implementar acción online atómica `CreateAndIssuePatientCharge` en `billing`

**Status:** Todo

**Description:** Añadir la acción online `CreateAndIssuePatientCharge` en `billing` para crear y emitir un cargo en una única `transaction(db)` (validando permisos `billing_charges`, catálogo/monto y versión de cuenta), evitando dejar borradores huérfanos cuando hay conexión.

**Acceptance criteria:**
- [ ] `CreateAndIssuePatientCharge` crea y emite el cargo atómicamente en 1 sola transacción PostgreSQL.
- [ ] Si falla cualquier validación o permiso, se revierte todo sin dejar borrador residual.
- [ ] Respeta idempotencia por `operationId` y aislamiento estricto frente a `clinical_records`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_billing_structure.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Ejecutar `CreateAndIssuePatientCharge` en prueba unitaria/integración comprobando estado `issued` inmediato y rollback ante error.

**Dependencies:** C01

**Files likely touched:**
- `src/api/billing/domain/charges.py`
- `src/api/billing/application/charge_cases.py`
- `src/api/billing/infrastructure/billing_api.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T06: Implementar acción online atómica `CreateAndEmitClinicalDocument` en `clinical_documents`

**Status:** Todo

**Description:** Añadir la acción online-only `CreateAndEmitClinicalDocument` para profesionales activos con permiso de emisión, validando contenido, secuencia de numeración y guarda LOPNNA `D58` (`is_adolescent_confidential`) antes de emitir en 1 `transaction(db)` y encolar generación del PDF privado.

**Acceptance criteria:**
- [ ] `CreateAndEmitClinicalDocument` crea y emite el documento en 1 sola transacción sin consumir secuencia si falla una validación.
- [ ] Revalida `D58` (`encounter_id` no confidencial salvo reglas permitidas) antes de emitir.
- [ ] Conserva las acciones `*Draft` intactas para flujo offline o asistentes.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_documents_structure.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Emitir un récipe en 1 paso vía prueba de integración comprobando numeración secuencial e idempotencia.

**Dependencies:** C01

**Files likely touched:**
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/application/document_cases.py`
- `src/api/clinical_documents/infrastructure/documents_api.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T07: Implementar `POST .../report-attachments` multipart (15 MB) fuera de `transaction(db)`

**Status:** Todo

**Description:** Añadir el endpoint binario `POST /v1/accounts/{account_id}/patients/{patient_id}/report-attachments` (`UploadFile` multipart, límite `15 MB` en `PathAwareBodyLimitMiddleware`), almacenando los bytes en `report_storage` **fuera/antes** de `transaction(db)` con compensación en fallo (`D03`/`D47`), y retirar `content_base64` del límite de 64 KB de `sync/operations`.

**Acceptance criteria:**
- [ ] Un PDF o imagen diagnóstica de hasta 15 MB se sube exitosamente por multipart sin pasar por `sync/operations`.
- [ ] `report_storage.save()` jamás se invoca dentro de `transaction(db)` (corrigiendo el lock de `account_sync_heads` en `_apply_attachment`).
- [ ] Si falla la transacción de base de datos tras guardar el objeto, se ejecuta compensación `delete` en storage.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_diagnostic_results_structure.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Subir un PDF de 2 MB y verificar registro en PostgreSQL + descarga autorizada.

**Dependencies:** T06

**Files likely touched:**
- `src/application.py`
- `src/core/constants.py`
- `src/api/diagnostic_results/domain/results.py`
- `src/api/diagnostic_results/application/report_cases.py`
- `src/api/diagnostic_results/infrastructure/reports_api.py`

**Estimated scope:** M

---

## T08: Crear migración Alembic de Fase 2, verificar PostgreSQL y exportar contratos `api-v1`

**Status:** Todo

**Description:** Actualizar esquema si requiere índices/metadatos de adjuntos binarios, validar pruebas sobre PostgreSQL y exportar `contracts/api-v1/` para habilitar `T16`, `T17` y `T22` en Desktop.

**Acceptance criteria:**
- [ ] Todas las pruebas estructurales y unitarias de `billing`, `clinical_documents` y `diagnostic_results` pasan.
- [ ] `uv run python scripts/export_contracts.py --check` pasa sin diferencias.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Revisar el diff de `contracts/api-v1/` para las nuevas acciones atómicas y endpoint multipart.

**Dependencies:** T05, T06, T07

**Files likely touched:**
- `migrations/versions/`
- `contracts/api-v1/`

**Estimated scope:** S

---

## C02: Checkpoint API Fase 2

- [ ] Structure tests, unit tests and PostgreSQL checks pass
- [ ] `uv run python scripts/export_contracts.py --check` passes
- [ ] Acciones atómicas y subida binaria de 15 MB fuera de `transaction(db)` verificadas
- [ ] User review is complete

---

## T09: Implementar dominio, repositorio y ledger USD/VES BCV en `src/api/ai_credits/`

**Status:** Todo

**Description:** Crear el componente hexagonal `src/api/ai_credits/` con modelos y migración Alembic para `ai_credit_balances`, `ai_credit_ledger` (inmutable en micro-USD), y reportes/verificación manual de recargas USD/VES a tasa BCV por operador de plataforma (reutilizando patrones de `subscriptions` `D15`/`D22`/`D24`).

**Acceptance criteria:**
- [ ] El saldo en micro-USD solo cambia mediante asientos inmutables en `ai_credit_ledger` dentro de `transaction(db)`.
- [ ] Las recargas reportadas requieren aprobación explícita del operador para acreditar saldo (idempotente).
- [ ] La arquitectura hexagonal de `ai_credits` cumple todas las reglas de `test_*structure*.py` (`commit=False` en DAOs).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*ai_credits*.py" -v`
- [ ] Manual check: Crear reporte de recarga en VES, aprobar como operador y comprobar asiento en micro-USD.

**Dependencies:** C02

**Files likely touched:**
- `src/api/ai_credits/domain/`
- `src/api/ai_credits/application/`
- `src/api/ai_credits/repository/`
- `migrations/versions/`

**Estimated scope:** M

---

## T10: Implementar proxy stateless OpenRouter con ZDR obligatorio y cero logging clínico

**Status:** Todo

**Description:** Implementar el cliente HTTP hacia OpenRouter (`httpx`, fuera de `transaction(db)`) exigiendo `data_collection: "deny"` (ZDR), reserva atómica previa de saldo (`SELECT ... FOR UPDATE`), liquidación exacta de tokens tras respuesta y reembolso automático ante fallo externo, sin persistir ni loguear jamás prompts o respuestas clínicas.

**Acceptance criteria:**
- [ ] Cada petición a OpenRouter incluye `provider: { data_collection: "deny" }` y se ejecuta fuera de transacciones DB.
- [ ] Dos peticiones simultáneas no pueden dejar el saldo negativo gracias a reserva atómica con `SELECT ... FOR UPDATE`.
- [ ] Ni PostgreSQL ni los logs registran prompts, transcripciones ni respuestas clínicas.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*ai_credits*.py" -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Simular petición paralela con saldo justo y verificar bloqueo de sobregiro y ausencia de PII en logs.

**Dependencies:** T09

**Files likely touched:**
- `src/api/ai_credits/application/proxy_cases.py`
- `src/api/ai_credits/infrastructure/ai_credits_api.py`
- `src/core/services/openrouter_client.py`
- `src/api/api.py`

**Estimated scope:** M

---

## T11: Añadir pruebas hexagonales (21 componentes), concurrencia y exportar contratos `api-v1`

**Status:** Todo

**Description:** Registrar el nuevo componente `ai_credits` en las pruebas estructurales del proyecto (`test_project_structure.py`), añadir pruebas de aislamiento por cuenta, concurrencia de saldo y verificar `export_contracts.py --check`.

**Acceptance criteria:**
- [ ] Las pruebas de estructura cubren los 21 componentes hexagonales sin violar ratchets.
- [ ] Las pruebas de concurrencia e idempotencia de `ai_credits` pasan en PostgreSQL.
- [ ] `uv run python scripts/export_contracts.py --check` pasa sin diferencias.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Confirmar presencia de rutas `ai-credits` en `contracts/api-v1/openapi.json`.

**Dependencies:** T10

**Files likely touched:**
- `tests/test_project_structure.py`
- `tests/test_ai_credits_structure.py`
- `tests/test_ai_credits.py`
- `contracts/api-v1/`

**Estimated scope:** S

---

## C03: Checkpoint Final API

- [ ] Structure tests (21 componentes), unit tests and PostgreSQL checks pass
- [ ] `uv run python scripts/export_contracts.py --check` passes
- [ ] Proxy OpenRouter ZDR, reserva atómica y cero logging clínico verificados
- [ ] User review is complete
