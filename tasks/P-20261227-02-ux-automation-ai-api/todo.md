# Task List: P-20261227-02-ux-automation-ai-api

**Plan:** [plan.md](plan.md)  
**Updated:** 2026-12-29

## T01: Implementar `GET .../members/{user_id}/permissions` y acción unificada `SetMemberPermissions`

**Status:** Done

**Description:** Añadir el endpoint compuesto `GET /v1/accounts/{account_id}/members/{user_id}/permissions` (incluyendo `clinicalDocumentPermissions` actualmente faltante) y la acción `onlineOnlyActions` `SetMemberPermissions` en `accounts` / `sync` para actualizar múltiples bloques de permisos en una sola `transaction(db)` y un único incremento de `membership.version`.

**Acceptance criteria:**
- [x] `GET .../members/{user_id}/permissions` devuelve en una respuesta los permisos de clínica, documentos clínicos, inventario y facturación junto con `membershipVersion`.
- [x] `SetMemberPermissions` (`onlineOnlyActions`) aplica parches parciales en 1 sola transacción sin `VERSION_CONFLICT` entre bloques y mantiene retrocompatibilidad con acciones previas.
- [x] Solo `owner` autorizado puede consultar o mutar permisos de miembros (`403` para asistentes/ajenos).

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_accounts.py tests/test_clinical_permissions.py tests/test_authorization_policies.py tests/test_account_changes.py tests/test_accounts_structure.py -v` → `Ran 123 tests in 5.670s — OK`.
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 9.299s — OK`.
- [ ] Manual check: Pendiente verificación en PostgreSQL/contrato durante `T04` y revisión en `C01`. *(Nota: `get_member_permissions` se ubicó en `management_cases.py` junto a los 3 getters hermanos `clinical`/`inventory`/`billing`; se agregó `_operation_fingerprint` parcial para `SetMemberPermissions`.)*

**Dependencies:** None

**Files likely touched:**
- `src/api/accounts/domain/accounts.py`
- `src/api/accounts/domain/policies.py`
- `src/api/accounts/application/management_cases.py`
- `src/api/accounts/application/invitations_cases.py`
- `src/api/accounts/repository/dao.py`
- `src/api/accounts/infrastructure/accounts_api.py`
- `src/api/sync/application/capabilities_cases.py`
- `src/api/sync/application/operations_cases.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T02: Implementar códigos/tokens canjeables de invitación (`POST /v1/me/invitations/redeem`)

**Status:** Done

**Description:** Extender `accounts` (`AccountInvitation.invitee_user_id` pasa a nullable + columna `redeem_token_hash` con índice único, nunca almacenando el token en texto claro) para emitir invitaciones con código/token opaco de un solo uso y expiración (sin exigir que el titular conozca el `invitee_user_id` UUID de antemano) y añadir `POST /v1/me/invitations/redeem` para que cualquier usuario autenticado canjee la invitación respetando límite de asientos (`D21`) y sin usar `email` como llave de identidad (`D06`/`D45`).

**Acceptance criteria:**
- [x] El propietario puede crear una invitación con código canjeable sin introducir UUID crudo del invitado; solo el hash SHA-256 del token (`ngi_*`) se persiste en PostgreSQL (`redeem_token_hash`, nunca expuesto en `InvitationResponse`, snapshots ni `operation_receipts`).
- [x] `POST /v1/me/invitations/redeem` valida vigencia, uso único (`hmac.compare_digest`), aislamiento de cuenta, dispositivo no revocado / cuenta activa (`403` antes de `409`), límite de asientos (`D21`), idempotencia (`operation_receipts`) y `change_log` dentro de una sola `transaction(db)` (con `401` antes de `404`).
- [x] Se conserva compatibilidad con el flujo previo por `inviteeUserId`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_accounts.py tests/test_account_changes.py tests/test_accounts_structure.py -v` → Exit `0` (incluye `InvitationCodeTests`).
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 12.518s — OK`.
- [ ] Manual check: Pendiente verificación de migración PostgreSQL y contrato en `T04`/`C01`. *(Nota: la orquestación `create_invitation_code` y `redeem_invitation` se ubicó en `src/api/sync/application/operations_cases.py` para respetar el aislamiento hexagonal sin importar repositorios de `sync` desde `accounts`.)*

**Dependencies:** T01

**Files likely touched:**
- `src/api/accounts/domain/accounts.py`
- `src/api/accounts/application/invitations_cases.py`
- `src/api/accounts/repository/models.py`
- `src/api/accounts/repository/dao.py`
- `src/api/accounts/infrastructure/invitations_api.py`

**Estimated scope:** M

---

## T03: Extraer `_bcv_sync_loop` hacia worker/lock único en PostgreSQL y exponer frescura de tasa global

**Status:** Done

**Description:** Retirar `_bcv_sync_loop` del lifespan ASGI de `src/application.py` (evitando scraping paralelo entre réplicas Uvicorn) hacia un punto de entrada de worker/cron único protegido por `pg_try_advisory_lock` en PostgreSQL, manteniendo compatibilidad con los tests existentes en `tests/test_bcv_rates_auto.py`, y exponer `fetchedAt` / `source` de la tasa BCV vigente en el contrato de lectura.

**Acceptance criteria:**
- [x] Múltiples réplicas HTTP de FastAPI no ejecutan scraping simultáneo a `bcv.org.ve` (`_bcv_sync_loop`, `bcv_task` y `sync_official_bcv_rate_once` retirados de `src/application.py`).
- [x] El worker `scripts/bcv_sync_worker.py` (`--once` o loop) usa `pg_try_advisory_lock` / `pg_advisory_unlock` en `AUTOCOMMIT` (`BcvRateDAO.acquire_sync_lock`/`release_sync_lock`, sin `commit()` y sin transacción abierta durante HTTP per `D03`).
- [x] Los clientes reciben frescura y origen (`fetchedAt` / `source` en `BcvRateResponse` y `BillingRateResponse`, `bcvRateFetchedAt` / `bcvRateSource` en `QuoteResponse`).

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_bcv_rates_auto.py tests/test_billing_domain.py tests/test_billing_money.py tests/test_subscription_domain.py tests/test_subscription_money.py -v` → Exit `0` (con mocks de `BcvRateDAO` y pruebas directas de `acquire_sync_lock`/`release_sync_lock`, `scripts/bcv_sync_worker.run_worker`, y serialización UTC `Z` de `fetchedAt`/`bcvRateFetchedAt`). *(Nota: `fetchedAt` / `bcvRateFetchedAt` refleja `row.created_at`, instante UTC de inserción de la tasa).*
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 9.832s — OK`.
- [ ] Manual check: Pendiente ejecución real del worker contra PostgreSQL vivo en `T04`/`C01` si PG local está disponible.

**Dependencies:** None

**Files likely touched:**
- `src/application.py`
- `src/core/services/bcv_rates.py`
- `src/api/billing/application/rates_cases.py`
- `src/api/subscriptions/application/quote_cases.py`

**Estimated scope:** M

---

## T04: Crear migración Alembic de Fase 1, actualizar `KNOWN_DAO_NAMES` y exportar contratos `api-v1`

**Status:** Done

**Description:** Generar la migración Alembic sobre la base vigente `20261229_01_performance_indexes.py` para invitaciones por código/token (`invitee_user_id` nullable + `redeem_token_hash`), registrar cualquier DAO nuevo en `KNOWN_DAO_NAMES` y ejecutar la exportación oficial de `contracts/api-v1/`.

**Acceptance criteria:**
- [x] Migración `migrations/versions/20261229_02_invitation_redeem_tokens.py` creada sobre `20261229_01` (`uv run alembic heads` → `20261229_02 (head)`). *Límite transparente: PostgreSQL local no está ejecutándose en los puertos `5432`, `55432` ni `55433` (ni existe `.tmp/test-services/postgres-test/data`), por lo que `alembic upgrade head` en vivo queda pendiente hasta levantar PG.*
- [x] `test_*structure*.py` pasa al 100% en los 20 componentes (`KNOWN_DAO_NAMES` sin nuevos DAOs).
- [x] `uv run python scripts/export_contracts.py --check` confirma contratos sincronizados (`228 paths, 486 HTTP schemas, 192 batch actions`, +3 rutas, +4 esquemas, +1 acción respecto al baseline) y los 6 JSONs copiados a `nightingale/docs/contracts/api-v1/` pasan el guard SHA-256 en Desktop `pnpm test:ui` (`291/291`).

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 9.433s — OK`.
- [x] Build or broader check: `uv run python scripts/export_contracts.py --check` → Exit `0` (`Contracts checked: 228 paths, 486 HTTP schemas, 192 batch actions.`); Desktop `pnpm test:ui` → `291/291` pass (`0` fail).
- [ ] Manual check: Ejecutar `alembic upgrade head` y pruebas PG en vivo (`test_billing_http.py`, `test_subscription_quotes.py`, etc.) cuando haya instancia PostgreSQL activa.

**Dependencies:** T01, T02, T03

**Files likely touched:**
- `migrations/versions/`
- `tests/test_accounts_structure.py`
- `contracts/api-v1/`

**Estimated scope:** S

---

## C01: Checkpoint API Fase 1

- [x] Structure tests (`test_*structure*.py`: `110/110` OK) and unit tests (`109/109` OK en accounts/permissions/policies/BCV/billing/subscriptions); *PostgreSQL en vivo pendiente: no hay instancia activa en `5432`/`55432`/`55433` ni `.tmp/test-services/postgres-test/data`; `alembic heads` → `20261229_02 (head)`*
- [x] `uv run python scripts/export_contracts.py --check` passes (`228 paths, 486 HTTP schemas, 192 batch actions`; 6 JSONs copiados a `nightingale/docs/contracts/api-v1/` y verificados con Desktop `pnpm build` + `pnpm test:ui` → `291/291` pass + `cargo test --workspace --locked` → `653` lib / `5` persistence / `1` doc-test OK + `cargo clippy` `0` warnings nuevos, `9` preexistentes)
- [x] Permisos unificados, códigos de invitación y BCV worker verificados *(5 rondas de auditoría independiente y remediación cerradas con `0` Critical / `0` High / `0` Medium / `0` Low accionables restantes; aprobado por el usuario el 2026-12-29; validación PG en vivo pendiente)*
- [x] User review is complete

---

## T05: Implementar acción online atómica `CreateAndIssuePatientCharge` en `billing`

**Status:** Todo

**Description:** Añadir la acción `onlineOnlyActions` `CreateAndIssuePatientCharge` en `billing` para crear y emitir un cargo en una única `transaction(db)` (validando permisos `billing_charges`, catálogo/monto y versión de cuenta), evitando dejar borradores huérfanos cuando hay conexión.

**Acceptance criteria:**
- [ ] `CreateAndIssuePatientCharge` crea y emite el cargo atómicamente en 1 sola transacción PostgreSQL.
- [ ] Si falla cualquier validación o permiso, se revierte todo sin dejar borrador residual.
- [ ] Respeta idempotencia por `operationId` y aislamiento estricto frente a `clinical_records`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_billing_charges.py tests/test_billing_http.py tests/test_billing_sync.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Ejecutar `CreateAndIssuePatientCharge` en prueba unitaria/integración comprobando estado `issued` inmediato y rollback ante error.

**Dependencies:** C01

**Files likely touched:**
- `src/api/accounts/domain/policies.py`
- `src/api/billing/domain/charges.py`
- `src/api/billing/application/charge_cases.py`
- `src/api/billing/infrastructure/charges_api.py`
- `src/api/sync/application/capabilities_cases.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T06: Implementar acción online atómica `CreateAndEmitClinicalDocument` en `clinical_documents`

**Status:** Todo

**Description:** Añadir la acción `onlineOnlyActions` `CreateAndEmitClinicalDocument` en `sync/operations` siguiendo el mismo patrón de cableado que `EmitClinicalDocument` (`policies.py`, `constants.py` en `ONLINE_ONLY_DOCUMENT_ACTIONS`, `capabilities_cases.py`, `sync/domain/operations.py` y `offline_cases.py`), con payload discriminado por `documentType` reutilizando los payloads tipados de los 8 tipos documentales vigentes (`prescription`, `diagnostic_order`, `informed_consent`, `parent_guidance`, `vaccination_certificate`, `medical_leave`, `medical_certificate`, `specialist_referral`), para profesionales activos con permiso de emisión. Valida contenido, secuencia de numeración, guarda LOPNNA `D58` (`is_adolescent_confidential`), `D60` (`REP`/`CST`/`REF`) y `D62` (`encounter.record_status == "valid"`, admitiendo vínculos a atenciones `open` y `closed`, prohibido en `entered-in-error`) en 1 `transaction(db)`. Registra los artefactos PDF en estado `pending` dentro de `transaction(db)` y reutiliza `artifact_cases.render_and_store_artifact` bajo demanda **fuera** de `transaction(db)` (`D03`).

**Acceptance criteria:**
- [ ] `CreateAndEmitClinicalDocument` queda cableada en `policies.py`, `ONLINE_ONLY_DOCUMENT_ACTIONS` (`constants.py`), `capabilities_cases.py`, `operations.py` y `offline_cases.py`, cubriendo los 8 tipos documentales vía payload discriminado en 1 sola transacción sin consumir secuencia si falla una validación.
- [ ] Revalida `D58` (`encounter_id` no confidencial salvo reglas permitidas), `D60` y `D62` (`encounter.record_status == "valid"`).
- [ ] Los artefactos PDF se registran en estado `pending` en la transacción y su renderizado/almacenamiento ocurre bajo demanda vía `artifact_cases.render_and_store_artifact` estrictamente fuera de `transaction(db)` (`D03`), conservando las acciones `*Draft` intactas para flujo offline o asistentes.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_documents_http.py tests/test_clinical_document_sync.py tests/test_document_artifacts.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Emitir un récipe y un reposo (`REP`) en 1 paso vía prueba de integración comprobando numeración secuencial, idempotencia y PDF generado fuera de transacción.

**Dependencies:** C01

**Files likely touched:**
- `src/api/accounts/domain/policies.py`
- `src/core/constants.py`
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/application/document_cases.py`
- `src/api/clinical_documents/application/offline_cases.py`
- `src/api/clinical_documents/application/artifact_cases.py`
- `src/api/clinical_documents/infrastructure/documents_api.py`
- `src/api/sync/application/capabilities_cases.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T07: Implementar `POST .../report-attachments` multipart (15 MB) fuera de `transaction(db)`

**Status:** Todo

**Description:** Añadir el endpoint binario `POST /v1/accounts/{account_id}/patients/{patient_id}/report-attachments` (`UploadFile` multipart) con una tercera constante `MAX_ATTACHMENT_BODY_BYTES = 15 * 1024 * 1024` y regla dedicada en `PathAwareBodyLimitMiddleware` (**sin** elevar `MAX_EVIDENCE_BODY_BYTES` de 6 MB). Exige idempotencia por `attachmentId` (`UUIDv7` en el formulario) + verificación `sha256`, almacena bytes en `report_storage` **fuera/antes** de `transaction(db)`, implementa `report_storage.delete(storage_key)` en `src/core/services/report_storage.py` (local + S3, compatible con `D47`) para compensación ante fallo en PostgreSQL, emite el cambio en `change_log` dentro de `transaction(db)` para propagación multi-dispositivo vía `sync`, y retira `UploadReportAttachment` (`content_base64`) de `sync/operations` (actualizando pruebas y contratos).

**Acceptance criteria:**
- [ ] Un PDF o imagen diagnóstica de hasta 15 MB se sube exitosamente por multipart sin pasar por `sync/operations`, mientras `billing`/`subscriptions` conservan su límite de 6 MB.
- [ ] `report_storage.save()` y `report_storage.delete()` jamás se invocan dentro de `transaction(db)` (corrigiendo el lock de `account_sync_heads` en `_apply_attachment`).
- [ ] El endpoint es idempotente por `attachmentId` + `sha256`, registra compensación `report_storage.delete()` si falla el commit en PostgreSQL, y escribe en `change_log` para que otros dispositivos reciban el metadato vía `sync`.
- [ ] `UploadReportAttachment` (`content_base64`) queda retirado de `sync/operations` con pruebas y contratos actualizados.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_diagnostic_results.py tests/test_diagnostic_result_persistence.py tests/test_audit_fixes.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Subir un PDF de 2 MB con `attachmentId` repetido comprobando idempotencia, descarga autorizada, compensación ante fallo DB simulado y presencia en `change_log`.

**Dependencies:** T06

**Files likely touched:**
- `src/application.py`
- `src/core/constants.py`
- `src/core/services/report_storage.py`
- `src/api/diagnostic_results/domain/results.py`
- `src/api/diagnostic_results/application/report_cases.py`
- `src/api/diagnostic_results/infrastructure/reports_api.py`
- `src/api/sync/domain/operations.py`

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

**Description:** *(Requiere cerrar `AI-O02` y `AI-O07` antes de iniciar.)* Crear el componente hexagonal `src/api/ai_credits/` con modelos y migración Alembic para `ai_credit_balances`, `ai_credit_ledger` (inmutable en micro-USD, con reservas `pending` y `expires_at` para TTL/reconciliación), política de autorización/cuota por rol (`AI-O07`), y reportes/verificación manual de recargas USD/VES a tasa BCV por operador de plataforma (reutilizando patrones de `subscriptions` `D15`/`D22`/`D24`). Autorizar `POST /v1/accounts/{account_id}/ai-credits/topup-reports/{report_id}/evidence` en `PathAwareBodyLimitMiddleware` (`src/application.py`) con `MAX_EVIDENCE_BODY_BYTES` (6 MB, evitando `413 Payload Too Large` >1 MB) almacenando las capturas en `report_storage` fuera de `transaction(db)` (`D03`). Registrar los nuevos DAOs en `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`).

**Acceptance criteria:**
- [ ] El saldo en micro-USD solo cambia mediante asientos inmutables en `ai_credit_ledger` dentro de `transaction(db)`.
- [ ] Las recargas reportadas requieren aprobación explícita del operador para acreditar saldo (idempotente), y su evidencia multipart (>1 MB y ≤6 MB) está permitida en `PathAwareBodyLimitMiddleware` y se guarda en `report_storage` fuera de `transaction(db)` (`D03`).
- [ ] El consumo respeta la política por rol definida en `AI-O07` y la arquitectura hexagonal de `ai_credits` cumple todas las reglas de `test_*structure*.py` (`commit=False` en DAOs).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*ai_credits*.py" -v`
- [ ] Manual check: Crear reporte de recarga en VES, aprobar como operador y comprobar asiento en micro-USD.

**Dependencies:** C02 (y cierre de `AI-O02`, `AI-O07`)

**Files likely touched:**
- `src/api/ai_credits/domain/` (nuevo)
- `src/api/ai_credits/application/` (nuevo)
- `src/api/ai_credits/repository/` (nuevo)
- `src/application.py`
- `src/core/services/report_storage.py`
- `tests/test_accounts_structure.py`
- `migrations/versions/`

**Estimated scope:** M

---

## T10: Implementar proxy stateless OpenRouter con ZDR obligatorio y cero logging clínico

**Status:** Todo

**Description:** Implementar el cliente HTTP hacia OpenRouter (`httpx`, fuera de `transaction(db)`) exigiendo en cada petición `provider: { "data_collection": "deny", "zdr": true, "allow_fallbacks": false }` (más guardrail ZDR-only en cuenta OpenRouter), reserva atómica previa *worst-case* (`SELECT ... FOR UPDATE`, estado `pending` con `expires_at` y reconciliación/liberación automática ante caídas en vuelo), liquidación exacta de tokens tras respuesta y reembolso automático ante fallo externo, sin persistir ni loguear jamás prompts o respuestas clínicas.

**Acceptance criteria:**
- [ ] Cada petición a OpenRouter incluye `provider: { "data_collection": "deny", "zdr": true, "allow_fallbacks": false }` y se ejecuta fuera de transacciones DB.
- [ ] Dos peticiones simultáneas no pueden dejar el saldo negativo gracias a reserva atómica *worst-case* con `SELECT ... FOR UPDATE`, y las reservas vencidas en `pending` se liberan de forma idempotente.
- [ ] Ni PostgreSQL ni los logs registran prompts, transcripciones ni respuestas clínicas.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*ai_credits*.py" -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Simular petición paralela con saldo justo y una reserva `pending` vencida verificando bloqueo de sobregiro, liberación por TTL y ausencia de PII en logs.

**Dependencies:** T09

**Files likely touched:**
- `src/api/ai_credits/application/proxy_cases.py` (nuevo)
- `src/api/ai_credits/infrastructure/ai_credits_api.py` (nuevo)
- `src/core/services/openrouter_client.py` (nuevo)
- `src/settings/api_settings.py`
- `src/api/api.py`

**Estimated scope:** M

---

## T11: Registrar `ai_credits` en pruebas hexagonales dinámicas (21 componentes), concurrencia y exportar contratos `api-v1`

**Status:** Todo

**Description:** Las pruebas estructurales de los 21 componentes se generan dinámicamente en `tests/test_accounts_structure.py` a partir de `src/api/*` y `KNOWN_DAO_NAMES`; verificar la cobertura automática de `ai_credits` sin añadir archivos de estructura redundantes, actualizar `tests/test_project_structure.py` si aplica, añadir pruebas de aislamiento por cuenta y concurrencia de saldo en `tests/test_ai_credits.py`, y verificar `export_contracts.py --check`.

**Acceptance criteria:**
- [ ] `tests/test_accounts_structure.py` valida dinámicamente los 21 componentes hexagonales (incluido `ai_credits` en `KNOWN_DAO_NAMES`) sin violar ratchets de `tests/test_project_structure.py`.
- [ ] Las pruebas de concurrencia, TTL de reservas e idempotencia de `ai_credits` pasan en PostgreSQL.
- [ ] Las pruebas HTTP confirman que la subida de evidencia de recarga `ai_credits` (>1 MB y ≤6 MB) no devuelve `413` y que cargas >6 MB sí son rechazadas.
- [ ] `uv run python scripts/export_contracts.py --check` pasa sin diferencias.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Confirmar presencia de rutas `ai-credits` en `contracts/api-v1/openapi.json`.

**Dependencies:** T10

**Files likely touched:**
- `tests/test_accounts_structure.py`
- `tests/test_project_structure.py`
- `tests/test_ai_credits.py` (nuevo)
- `contracts/api-v1/`

**Estimated scope:** S

---

## C03: Checkpoint Final API

- [ ] Structure tests (21 componentes), unit tests and PostgreSQL checks pass
- [ ] `uv run python scripts/export_contracts.py --check` passes
- [ ] Proxy OpenRouter ZDR, reserva atómica y cero logging clínico verificados
- [ ] User review is complete
