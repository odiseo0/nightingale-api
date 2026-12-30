# Task List: P-20261227-02-ux-automation-ai-api

**Plan:** [plan.md](plan.md)  
**Updated:** 2026-12-30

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

**Status:** Done

**Description:** Añadir la acción `onlineOnlyActions` `CreateAndIssuePatientCharge` en `billing` para crear y emitir un cargo en una única `transaction(db)` (validando permisos `billing_charges`, catálogo/monto y versión de cuenta), evitando dejar borradores huérfanos cuando hay conexión.

**Acceptance criteria:**
- [x] `CreateAndIssuePatientCharge` crea y emite el cargo atómicamente en 1 sola transacción PostgreSQL (`status="issued"`, `issued_at=now`, `version=1`, historial `created` + `issued`, proyección `billing_charge` a audiencia `billing`).
- [x] Si falla cualquier validación o permiso, se revierte todo sin dejar borrador residual.
- [x] Respeta idempotencia por `operationId` y aislamiento estricto frente a `clinical_records`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_billing_charges_atomic.py tests/test_billing_offline.py tests/test_billing_domain.py tests/test_authorization_policies.py tests/test_accounts.py -v` → OK (incluye `test_billing_charges_atomic.py`: 6/6 OK validando `status="issued"`, timestamps consistentes `created_at == updated_at == issued_at`, historial `["created", "issued"]`, refs inválidos 404, duplicado `ALREADY_EXISTS`, cargo gratuito `0.00` `paid` y replay idempotente; *pruebas PG en vivo en `tests/test_billing_charges.py`, `tests/test_billing_http.py` y `tests/test_billing_sync.py` pendientes de instancia PostgreSQL local activa*).
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests — OK`.
- [x] Manual check: `CreateAndIssuePatientCharge` verificado en `tests/test_billing_charges_atomic.py` comprobando estado `issued` inmediato, timestamps uniformes sin clock-skew, historial `["created", "issued"]`, proyección `billing`, cero escrituras ante error/permiso y replay idempotente en 1 `transaction(db)`.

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

**Status:** Done

**Description:** Añadir la acción `onlineOnlyActions` `CreateAndEmitClinicalDocument` en `sync/operations` siguiendo el mismo patrón de cableado que `EmitClinicalDocument` (`policies.py`, `constants.py` en `ONLINE_ONLY_DOCUMENT_ACTIONS`, `capabilities_cases.py`, `sync/domain/operations.py` y `offline_cases.py`), con payload discriminado por `documentType` reutilizando los payloads tipados de los 8 tipos documentales vigentes (`prescription`, `diagnostic_order`, `informed_consent`, `parent_guidance`, `vaccination_certificate`, `medical_leave`, `medical_certificate`, `specialist_referral`), para profesionales activos con permiso de emisión. Valida contenido, secuencia de numeración, guarda LOPNNA `D58` (`is_adolescent_confidential`), `D60` (`REP`/`CST`/`REF`) y `D62` (`encounter.record_status == "valid"`, admitiendo vínculos a atenciones `open` y `closed`, prohibido en `entered-in-error`) en 1 `transaction(db)`. Registra los artefactos PDF en estado `pending` dentro de `transaction(db)` y reutiliza `artifact_cases.render_and_store_artifact` bajo demanda **fuera** de `transaction(db)` (`D03`).

**Acceptance criteria:**
- [x] `CreateAndEmitClinicalDocument` queda cableada en `policies.py`, `ONLINE_ONLY_DOCUMENT_ACTIONS` (`constants.py`), `capabilities_cases.py`, `operations.py` y `offline_cases.py`, cubriendo los 8 tipos documentales vía payload discriminado (`CreateAndEmitClinicalDocumentPayload`) en 1 sola transacción sin consumir secuencia si falla una validación.
- [x] Revalida `D58` (`include_confidential=False`), `D60` (`REP`/`CST`/`REF` con tablas satélite) y `D62` (`valid_encounter_for_record`, exigiendo `encounter.record_status == "valid"`).
- [x] Los artefactos PDF se registran en estado `pending` en la transacción y su renderizado/almacenamiento ocurre bajo demanda vía `artifact_cases.render_and_store_artifact` estrictamente fuera de `transaction(db)` (`D03`), conservando las acciones `*Draft` intactas para flujo offline o asistentes. *(Nota: también se corrigió un shadowing preexistente de `_render_pdf_bytes_for_doc` en `artifact_cases.py` que impedía que `render_and_store_artifact` invocara al renderizador síncrono vía `asyncio.to_thread`.)*

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_clinical_documents_atomic.py` (`9/9` OK, incluyendo `medical_leave` con `includeDiagnosis=False`, `vaccination_certificate` adulto, reenvío de `selectedPatientIdentifierId`, bloqueo sin módulo `pediatrics` y cobertura directa de `valid_encounter_for_record` en matriz `D58`/`D62`) + `test_clinical_document_offline.py`, `test_clinical_documents_domain.py`, `test_clinical_documents_pdf.py`, `test_document_rendering.py` → OK *(pruebas PG en vivo en `tests/test_clinical_documents_http.py`, `tests/test_clinical_document_sync.py` y `tests/test_document_artifacts.py` pendientes de instancia PostgreSQL local activa)*.
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests — OK`.
- [x] Manual check: Emisión atómica de los 8 tipos (incl. récipe `REC` y reposo `REP`), guardas `D58`/`D62` sin consumo de secuencia, idempotencia en `accept_operation` y renderizado PDF bajo demanda vía `render_and_store_artifact` verificados en `tests/test_clinical_documents_atomic.py`.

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

**Status:** Done

**Description:** Añadir el endpoint binario `POST /v1/accounts/{account_id}/patients/{patient_id}/report-attachments` (`UploadFile` multipart) con `MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024` (techo de archivo de 15 MiB) + `MAX_ATTACHMENT_BODY_BYTES = 16 * 1024 * 1024` (techo de cuerpo HTTP multipart de 16 MiB) y regla dedicada en `PathAwareBodyLimitMiddleware` (**sin** elevar `MAX_EVIDENCE_BODY_BYTES` de 6 MB). Exige idempotencia por `attachmentId` (`UUIDv7` en el formulario) + verificación `sha256`, almacena bytes en `report_storage` **fuera/antes** de `transaction(db)`, implementa `report_storage.delete(storage_key)` en `src/core/services/report_storage.py` (local + S3, compatible con `D47`) para compensación ante fallo en PostgreSQL, emite el cambio en `change_log` dentro de `transaction(db)` para propagación multi-dispositivo vía `sync`, y retira `UploadReportAttachment` (`content_base64`) de `sync/operations` (actualizando pruebas y contratos).

**Acceptance criteria:**
- [x] Un PDF o imagen diagnóstica de hasta 15 MB se sube exitosamente por multipart (`POST /v1/accounts/{account_id}/patients/{patient_id}/report-attachments`, `Cache-Control: no-store`) sin pasar por `sync/operations`, mientras `billing`/`subscriptions` conservan su límite de 6 MB (`MAX_EVIDENCE_BODY_BYTES`).
- [x] `report_storage.save()` y `report_storage.delete()` jamás se invocan dentro de `transaction(db)` (verificado en pruebas con seguimiento explícito de `tx_active == False`, usando `storage_object_id` único por intento para evitar sobreescrituras concurrentes).
- [x] El endpoint es idempotente por `attachmentId` + `sha256` (rechaza conflictos con `409 IDEMPOTENCY_CONFLICT` y bytes alterados con `422 SHA256_MISMATCH`), ejecuta compensación `report_storage.delete()` si falla el commit en PostgreSQL o pierde una carrera concurrente, y escribe en `operation_receipts`, `audit_events` y `change_log` (`clinical_diagnostic_reports`).
- [x] `UploadReportAttachment` (`content_base64`) queda retirado de `sync/operations` (`OPERATION_SCHEMAS`, `policies.py`, `report_cases.py`, `docs/api-v1.md`) con pruebas actualizadas.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_report_attachments_multipart.py tests/test_diagnostic_results.py tests/test_diagnostic_result_persistence.py tests/test_audit_fixes.py -v` → `Ran 45 tests — OK` (incluye `test_report_attachments_multipart.py`: `19/19` OK cubriendo archivo exacto `15 MiB` `201` con techo HTTP multipart `16 MiB`, `15 MiB + 1 B` `413`, `> 16 MiB` `413`, rutas no-UUID y sufijo `\n` (`\Z`) `413`, `project_stage3_entry` al vincular `reportId` con fecha y sin fecha (`occurrence_date=None`, `date_precision="reference"`) y omitido cuando `reportId=None`, predicados literales del índice parcial + `::JSONB` en `OperationReceiptDAO.get_attachment_upload_receipt`, preflight antes de `file.read()`, compensación `asyncio.shield(report_storage.delete())` ante `DAOError`/`CancelledError`/`DAOIntegrityError`, colisión cross-account `404`, DICOM Part 10 `DICM`, 7 MIME types, `X-Content-Type-Options: nosniff`, `ControlAudit` en replay idempotente resiliente a desvinculación de informe y `SyncSnapshotDAO.domain_presence()` incluyendo `report_attachments`); `uv run python -m py_compile test-support/diagnostic_results/check.py` → Exit `0`.
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests — OK`.
- [x] Manual check: Subida de PDF de 2 MB y exacto de 15 MiB por multipart, replay idempotente auditado, descarga autorizada con `nosniff`, compensación `report_storage.delete()` fuera de transacción y presencia de `report_attachment` + `diagnostic_report` en `change_log` verificadas en `tests/test_report_attachments_multipart.py`.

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

**Status:** Done

**Description:** Actualizar esquema si requiere índices/metadatos de adjuntos binarios, validar pruebas sobre PostgreSQL y exportar `contracts/api-v1/` para habilitar `T16`, `T17` y `T22` en Desktop.

**Acceptance criteria:**
- [x] Migración `migrations/versions/20261230_01_report_attachment_binary_indexes.py` creada sobre `20261229_02` (`uv run alembic heads` → `20261230_01 (head)`), reemplazando el índice heredado `uq_report_attachments_storage_key` sobre `(account_id, sha256)` por unicidad real sobre `(account_id, storage_key)`, índice `ix_report_attachments_account_sha256`, índice parcial `ix_operation_receipts_attachment_uploads` sobre `operation_receipts (account_id, entity_key)` y `CHECK (byte_size <= 15728640)`. *Verificado en PostgreSQL 18 vivo (Kiri `127.0.0.1:55432`) el 2026-12-30: `upgrade head`, inserción duplicada `(account_id, sha256)`, rechazo `CHECK` `15728641`, guarda `downgrade` `23505`, `DAO` + `EXPLAIN` (`Index Scan using ix_operation_receipts_attachment_uploads`), `downgrade` tras dedup y `re-upgrade head` en verde.*
- [x] Todas las pruebas estructurales (20 componentes, `110/110`) y unitarias/regresión de `billing`, `clinical_documents`, `diagnostic_results`, `accounts`, `bcv_rates`, `subscriptions` y `audit_fixes` (`169/169` en 18 módulos) pasan.
- [x] `uv run python scripts/export_contracts.py --check` pasa sin diferencias (`229 paths, 487 HTTP schemas, 193 batch actions`, `sourceSha256=a4cbbf1a494417d1ff05da0e740eb848864baae75932872e764045c404ca275d`), y los 6 JSONs fueron copiados a `nightingale/docs/contracts/api-v1/` actualizando `sync/contract_tests.rs` y `vademecum/contract_tests.rs`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests — OK`; suite unitaria y de regresión (`18` módulos) → `Ran 169 tests — OK`.
- [x] Build or broader check: `uv run python scripts/export_contracts.py --check` → Exit `0` (`Contracts checked: 229 paths, 487 HTTP schemas, 193 batch actions.`); Desktop `pnpm build` (`4821 modules`, exit `0`), guard SHA-256 de contratos en `tests/ui/architecture-and-design-rules.test.mjs` (`7/7` pass) y tests de contrato Rust (`contract_tests`, `28/28` pass).
- [x] Manual check: Validado el 2026-12-30 sobre PostgreSQL 18 vivo (Kiri `127.0.0.1:55432`): `test-support/persistence/check.py` exit `0`, probe `20261230_01` (duplicado `(account_id, sha256)`, `ck_report_attachments_byte_size_max`, `downgrade` `23505`, `dao_receipts.get_attachment_upload_receipt` y `EXPLAIN` `Index Scan using ix_operation_receipts_attachment_uploads`), y 9 módulos PG (`test_billing_charges`, `test_billing_http`, `test_billing_sync`, `test_clinical_documents_http`, `test_clinical_document_sync`, `test_document_artifacts`, `test_subscription_quotes`, `test_billing_evidence`, `test_subscription_evidence`) → `Ran 30 tests in 108.151s — OK (skipped=1)` *(omitido `test_end_to_end_http_batch_staff_patient_and_qr` por requerir `NIGHTINGALE_RUN_PG_TESTS=1`; `test-support/diagnostic_results/check.py` requiere Authentik activo)*.

**Dependencies:** T05, T06, T07

**Files likely touched:**
- `migrations/versions/`
- `contracts/api-v1/`

**Estimated scope:** S

---

## C02: Checkpoint API Fase 2

- [x] Structure tests (`110/110` OK) and unit/regression tests (`169/169` OK en 18 módulos no-PG tras remediación de Auditoría Ronda 2) pass; *PostgreSQL 18 vivo verificado el 2026-12-30 en Kiri `127.0.0.1:55432`: `test-support/persistence/check.py` OK, probe `20261230_01` (`23505` + `EXPLAIN` índice parcial `ix_operation_receipts_attachment_uploads`) OK, 9 módulos PG `30 tests — OK (skipped=1)` (`test_end_to_end_http_batch_staff_patient_and_qr` omitido sin `NIGHTINGALE_RUN_PG_TESTS=1`; `test-support/diagnostic_results/check.py` requiere Authentik); `alembic heads` → `20261230_01 (head)`*
- [x] `uv run python scripts/export_contracts.py --check` passes (`229 paths, 487 HTTP schemas, 193 batch actions`, `sourceSha256=a4cbbf1a494417d1ff05da0e740eb848864baae75932872e764045c404ca275d`; artefactos sincronizados en `nightingale/docs/contracts/api-v1/`)
- [x] Acciones atómicas (`CreateAndIssuePatientCharge`, `CreateAndEmitClinicalDocument`) y subida binaria multipart de 15 MiB (`16 MiB` techo HTTP multipart) fuera de `transaction(db)` con compensación `asyncio.shield(report_storage.delete())` verificadas
- [x] User review is complete *(aprobado por el usuario el 2026-12-30; validación PostgreSQL 18 en vivo ejecutada el 2026-12-30 en Kiri `127.0.0.1:55432`, pendiente únicamente `test_end_to_end_http_batch_staff_patient_and_qr` con `NIGHTINGALE_RUN_PG_TESTS=1` y `test-support/diagnostic_results/check.py` con Authentik)*

---

## T09: Implementar dominio, repositorio y ledger USD/VES BCV en `src/api/ai_credits/`

**Status:** Done

**Description:** *(`AI-O02` y `AI-O07` cerradas el 2026-12-30.)* Crear el componente hexagonal `src/api/ai_credits/` con modelos y migración Alembic para `ai_credit_balances`, `ai_credit_ledger` (inmutable en micro-USD, saldo prepago 100% gastable, reservas `pending` con `expires_at` para TTL/reconciliación, y columnas `model_slug`, `provider_preference`, `task_kind`, `provider_cost_micro_usd`, `billed_micro_usd` y `margin_micro_usd`), **sin cuotas ni topes de gasto por rol** (`AI-O07`), y reportes/verificación manual de recargas USD/VES a tasa BCV con **+20% spread cambiario VES configurable** (`API_AI_CREDITS_VES_SPREAD_BPS = 2000`) por operador de plataforma (reutilizando patrones de `subscriptions` `D15`/`D22`/`D24`). Autorizar `POST /v1/accounts/{account_id}/ai-credits/topup-reports/{report_id}/evidence` en `PathAwareBodyLimitMiddleware` (`src/application.py`) con `MAX_EVIDENCE_BODY_BYTES` (6 MB, evitando `413 Payload Too Large` >1 MB) almacenando las capturas en `report_storage` fuera de `transaction(db)` (`D03`). Registrar los nuevos DAOs en `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`).

**Acceptance criteria:**
- [x] El saldo en micro-USD es 100% gastable y solo cambia mediante asientos inmutables en `ai_credit_ledger` dentro de `transaction(db)`, registrando `provider_cost_micro_usd`, `billed_micro_usd` y `margin_micro_usd = billed_micro_usd - provider_cost_micro_usd`.
- [x] Las recargas reportadas aplican `API_AI_CREDITS_VES_SPREAD_BPS = 2000` (+20% sobre BCV en VES, configurable), requieren aprobación explícita del operador para acreditar saldo (idempotente), y su evidencia multipart (>1 MB y ≤6 MB) está permitida en `PathAwareBodyLimitMiddleware` y se guarda en `report_storage` fuera de `transaction(db)` (`D03`).
- [x] Sin cuotas ni topes de gasto por rol (`AI-O07`), manteniendo permisos clínicos vigentes y `D52` al armar contexto; la arquitectura hexagonal de `ai_credits` cumple todas las reglas de `test_*structure*.py` (`commit=False` en DAOs).

**Verification:**
- [x] Focused tests: `uv run alembic heads` → `20261230_02 (head)`; `uv run python test-support/persistence/check.py` (PostgreSQL 18 Kiri `127.0.0.1:55432`) → Exit `0` (`defaults == 153`, `upgrade`/`downgrade`/`upgrade` OK).
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 115 tests in 7.293s — OK` (21 componentes dinámicos).
- [x] Manual check: Suite PG completa `tests/test_ai_credits.py` (`17/17` OK en PostgreSQL 18 Kiri `127.0.0.1:55432`) verificada en `T11`.

**Dependencies:** C02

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

**Status:** Done

**Description:** Implementar el cliente HTTP hacia OpenRouter (`httpx`, fuera de `transaction(db)`) con enrutamiento transparente configurable en servidor `(provider_preference, task_kind) -> slug fijo ZDR` (`AI-O02`: `openai` → `openai/gpt-6-luna` / `openai/gpt-6-luna-pro`; `google` → `google/gemma-4-31b-it` / `google/gemini-helium`; `deepseek` → `deepseek/deepseek-v4.1-flash` / `deepseek/deepseek-v4.1-flash-1214`; sin aliases `~*-latest`), exigiendo en cada petición `provider: { "data_collection": "deny", "zdr": true, "allow_fallbacks": false }` (más guardrail ZDR-only en cuenta OpenRouter), margen operativo configurable `API_AI_CREDITS_MARKUP_BPS = 2000` (+20%), reserva atómica previa *worst-case* (`SELECT ... FOR UPDATE`, estado `pending` con `expires_at` y reconciliación/liberación automática ante caídas en vuelo), liquidación exacta de `provider_cost_micro_usd` / `billed_micro_usd` / `margin_micro_usd` tras respuesta y reembolso automático ante fallo externo, sin persistir ni loguear jamás prompts o respuestas clínicas.

**Acceptance criteria:**
- [x] Cada petición a OpenRouter resuelve `(provider_preference, task_kind)` a un slug fijo ZDR configurable, incluye `provider: { "data_collection": "deny", "zdr": true, "allow_fallbacks": false }` y se ejecuta fuera de transacciones DB.
- [x] Dos peticiones simultáneas no pueden dejar el saldo negativo gracias a reserva atómica *worst-case* con `SELECT ... FOR UPDATE`, las reservas vencidas en `pending` se liberan de forma idempotente y la liquidación registra `provider_cost_micro_usd`, `billed_micro_usd` (+20% configurable) y `margin_micro_usd`.
- [x] Ni PostgreSQL ni los logs registran prompts, transcripciones ni respuestas clínicas.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_ai_credits.py -v` → `Ran 17 tests in 34.944s — OK` (PostgreSQL 18 Kiri `127.0.0.1:55432`, sin `ResourceWarning`).
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 115 tests in 12.650s — OK` (incluye `AiCreditsStructureTests` y todos los ratchets de `test_project_structure.py`).
- [x] Manual check: Simulación PG de concurrencia (`SELECT ... FOR UPDATE`), liberación idempotente TTL, recuperación tardía `expired -> settled` (incluso con fila ORM retenida en `identity_map`), sobrecosto parcial/total sin `503` y cero PII/prompts en logs y BD verificada en `tests/test_ai_credits.py` (`17/17` OK).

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

**Status:** Done

**Description:** Las pruebas estructurales de los 21 componentes se generan dinámicamente en `tests/test_accounts_structure.py` a partir de `src/api/*` y `KNOWN_DAO_NAMES`; verificar la cobertura automática de `ai_credits` sin añadir archivos de estructura redundantes, actualizar `tests/test_project_structure.py` si aplica, añadir pruebas de aislamiento por cuenta y concurrencia de saldo en `tests/test_ai_credits.py`, y verificar `export_contracts.py --check`.

**Acceptance criteria:**
- [x] `tests/test_accounts_structure.py` valida dinámicamente los 21 componentes hexagonales (incluido `ai_credits` en `KNOWN_DAO_NAMES`) sin violar ratchets de `tests/test_project_structure.py` (`115/115` OK).
- [x] Las pruebas de concurrencia (`SELECT ... FOR UPDATE`), TTL de reservas, recuperación tardía `expired -> settled` (con `populate_existing=True` sobre `identity_map`), liquidación exacta/overrun, agregación SQL de `summary`, re-raise de `DAOIntegrityError` sin colisión e idempotencia de `ai_credits` pasan en PostgreSQL 18 Kiri (`tests/test_ai_credits.py`: `17/17` OK; regresión previa de 5 módulos: `43/43` OK).
- [x] Las pruebas HTTP confirman que la subida de evidencia de recarga `ai_credits` (`>1 MiB` y exacto `5 MiB` JPEG) es aceptada (`201`/sin `413`), que cargas `>5 MiB` devuelven `413 EVIDENCE_TOO_LARGE` y cargas `>6 MiB` (o rutas no-UUID / `\n` `\Z`) devuelven `413 REQUEST_TOO_LARGE`, con compensación `report_storage.delete()` fuera de `transaction(db)`.
- [x] `uv run python scripts/export_contracts.py --check` pasa sin diferencias (`243 paths, 509 HTTP schemas, 193 batch actions`, `23 onlineOnlyActions`, `sourceHead=bf668fe8e9c855f1123b000a6be5ede24dd0a027`, `sourceSha256=64fdf6c6679d82dc03d642c41204fe81b4154a98ce5040c3979b037c2057872d`), sincronizado byte a byte en Desktop.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 115 tests in 12.650s — OK` (21 componentes); `uv run python -m unittest tests/test_ai_credits.py -v` → `Ran 17 tests in 34.944s — OK` (PG 18 Kiri `127.0.0.1:55432`).
- [x] Build or broader check: `uv run python test-support/persistence/check.py` → Exit `0` (`defaults == 153`, `upgrade`/`downgrade`/`upgrade` PG 18); regresión previa (`test_ai_credits`, `test_subscription_evidence`, `test_subscription_quotes`, `test_subscription_metrics`, `test_report_attachments_multipart`) → `43/43` OK; `uv run python scripts/export_contracts.py --check` → Exit `0` (`243 paths, 509 HTTP schemas, 193 batch actions.`); Desktop: `pnpm build` (`4827 modules`, exit `0`), `node --test tests/ui/architecture-and-design-rules.test.mjs` (`7/7` pass), `cargo test --workspace --locked contract_tests` (`28/28` pass).
- [x] Manual check: Confirmadas 14 rutas / 16 operaciones HTTP online `ai-credits` en `contracts/api-v1/openapi.json` (incluyendo `503` en descargas de evidencia y sin cambios en las `193` acciones batch), paridad byte a byte SHA-256 de los 6 JSONs en `nightingale/docs/contracts/api-v1/`, 5 archivos de procedencia/tests de Desktop actualizados a `64fdf6c6679d82dc03d642c41204fe81b4154a98ce5040c3979b037c2057872d` sin hashes obsoletos, y cero bases `nightingale_test_*` residuales en PG 18 Kiri.

**Dependencies:** T10

**Files likely touched:**
- `tests/test_accounts_structure.py`
- `tests/test_project_structure.py`
- `tests/test_ai_credits.py` (nuevo)
- `contracts/api-v1/`

**Estimated scope:** S

---

## C03: Checkpoint Final API

- [x] Structure tests (21 componentes, `115/115` OK), unit/regression tests (`43/43` OK en regresión previa de 5 módulos; `test_ai_credits.py` `17/17` OK sin `ResourceWarning`) and PostgreSQL 18 Kiri checks pass (`test-support/persistence/check.py` exit `0`, `defaults == 153`, `alembic heads` → `20261230_02 (head)`, cero bases `nightingale_test_*` residuales)
- [x] `uv run python scripts/export_contracts.py --check` passes (`243 paths, 509 HTTP schemas, 193 batch actions`, `23 onlineOnlyActions`, `sourceSha256=64fdf6c6679d82dc03d642c41204fe81b4154a98ce5040c3979b037c2057872d`; sincronizado byte a byte en Desktop con `pnpm build` `4827 modules` OK, `architecture-and-design-rules.test.mjs` `7/7` pass, `cargo test --workspace --locked contract_tests` `28/28` pass)
- [x] Proxy OpenRouter ZDR, reserva atómica (`SELECT ... FOR UPDATE`), reconciliación TTL, exactitud `Decimal`/micro-USD, evidencia multipart fuera de `transaction(db)` y cero logging clínico verificados (4 rondas de auditoría + revisión manual de Neon con los 5 hallazgos corregidos y verificados)
- [x] User review is complete *(aprobado por el usuario el 2026-12-30)*
