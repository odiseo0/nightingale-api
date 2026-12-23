# Lista de control — `P-20261223-02-patient-billing-audit-remediation-api`

Estado del plan: **Completed**
- Migración reservada: `20261223_01_billing_evidence_note.py` + `20261223_03_billing_draft_receipt_journal.py` + `20261223_04_billing_payment_source_amount.py` (cadena lineal `20261221_08 → 20261223_01 → 20261223_02 → 20261223_03 → 20261223_04`, coordinada con `P-20261223-01`)

## Tareas

- [x] `T01` (`Done`) Documentados `findings.md`, `plan.md`, `todo.md` y entrada en `tasks/README.md`.
- [x] `T02` (`Done`) Cadena Alembic lineal verificada: `20261223_01_billing_evidence_note.py` (`down_revision="20261221_08"`), `20261223_02_pediatrics_audit_hardening.py` (`down_revision="20261223_01"`), y `20261223_03_billing_draft_receipt_journal.py` (`down_revision="20261223_02"`). Verificado `ALEMBIC_20261223_03_OK` (`upgrade head → downgrade 20261223_02 → upgrade head`).
- [x] `T03` (`Done`) `src/api/errors.py` (`http_error`) preserva códigos explícitos de facturación en 403/404/409/410/422 (`BIL-19`).
- [x] `T04` (`Done`) `src/api/services/application/offers_cases.py` emite `change_kind="remove"` y `state=None` al ejecutar `RemoveServiceOfferPrice` (`BIL-20`).
- [x] `T05` (`Done`) `src/api/appointments/application/appointments_cases.py` (`grant_anchor_appointment`) rechaza citas con `status == "cancelled"` (`BIL-21`).
- [x] `T06` (`Done`) `BillingPaymentProjection` incluye `version: Annotated[int, Field(ge=1)]` y `snapshot_billing` envía `version=row.version` (`BIL-25`).
- [x] `T07` (`Done`) Corregidos `test_billing_charges.py`, `test_billing_patient_access.py` (`BIL-23`), `test_billing_review.py`, `test_billing_sync.py`, `test_billing_receipts.py`, `test_billing_reports.py` y `test_billing_http.py`. Adicionalmente se corrigió `CurrencyMismatchError` en `direct_payment_cases.py`/`review_cases.py` y el P0 de auditoría profunda abajo.
- [x] `T08` (`Done`) Contratos exportados y verificados (`214 paths, 457 HTTP schemas, 174 batch actions`, `sourceHead: a88f3f60632f56af8eef8b25dc62ba0a301fe540`, `sourceSha256: 61e2328fbebd792a8f22b0ace6cad9d2109ad347dbef3b1a27b7f78bb1ba097b`), estructura `110/110` en verde y suites cruzadas + billing `63/63` en verde.
- [x] `T09` (`Done`) **Pasada de auditoría exhaustiva (`AUD-*` + P0):**
  - `AUD-C1`: `AccountNotFound` manejado como 404 uniforme en `GET .../billing/charges/{charge_id}` (`charge_cases.py`, `charges_api.py`).
  - `AUD-C2`: `convert_verified()` rechaza montos VES que redondean a `0.00 USD` con `CurrencyMismatchError` (`422 PAYMENT_MISMATCH`, no 500) y replay seguro en `direct_payment_cases.py`.
  - `AUD-C3`: `CreatePatientCharge` siempre valida ownership de `serviceId` y toma `reference["name"]` cuando falta `description`.
  - `AUD-H1`–`AUD-H6`, `AUD-H12`: `AwareDatetime` en queries; `billing_scope` exige `account.status == "active"`; `ensure_commercially_available()` en las 7 rutas HTTP de escritura (tras autorización personal); `UUID7` en `operationId` de grants/tasas/reportes; `read_patient_charges` y `list_own_reports` excluyen `cancelled` y filtran en SQL antes de limitar; `savepoint(db)` + manejo de `DAOIntegrityError` / lookup global PK en `receipt_cases`, `rates_cases`, `grant_cases`, `direct_payment_cases`, `review_cases`, `report_cases`, `charge_cases`; `status="all"` en `listBillingReports`.
  - `M1`–`M7`, `L1`–`L4`: `StorageUnavailableError` → 503; `BillingMetricsResponse.from_` usa `Field(alias="from")`; `ApprovalResult.balance: BalanceView`; `409` documentado en `reports_api.py`; filtros `Literal` estrictos; cota `le=9999999999.99` en precios de servicio/oferta; `GRANT_ANCHOR_EXPIRED`; `transaction(db)` en `patient_api.py`; 404 uniforme en `resolve_billing_price`; `dao_evidence.by_reports` sin N+1; `docs/api-v1.md` §§15–16 sincronizado.
  - **P0 descubierto por `test_billing_http.py`:** migración `20261223_03_billing_draft_receipt_journal.py` excluye `CreatePatientCharge` y `UpdatePatientCharge` del requisito de `change_log` en `nightingale.check_operation_journal()` (manteniendo `audit_events` obligatorio para todo recibo y `change_log` para el resto de acciones).

- [x] `T10` (`Done`) **Revisión exhaustiva del diff de billing solo API (9 hallazgos corregidos):**
  - **Crítico #1:** `review_cases.py` mueve `dao_reports.apply_status(...)` dentro de `async with savepoint(db):` en `approve_report` y `reject_report`; extrae `_approval_replay_or_conflict(...)` y re-lanza `DAOIntegrityError` si el registro raced no existe.
  - **Alto #2:** `StringConstraints(strip_whitespace=True, min_length=1)` en campos de texto obligatorios (`direct_payment_cases.py`, `review_cases.py`, `report_cases.py`, `correction_cases.py`, `domain/payments.py`, `domain/charges.py`); `except DAOIntegrityError:` re-lanza cuando no hay colisión real en `rates_cases.py`, `grant_cases.py`, `report_cases.py` y `direct_payment_cases.py`.
  - **Alto #3:** `approve_report` evita oráculo cross-account devolviendo `AccountObjectNotFound` (`404`) cuando `operation_id` pertenece a otra cuenta (`409` solo dentro de la misma cuenta).
  - **Alto #4:** `receipt_cases.py::read_receipt_detached` captura `report_storage.StorageError` al persistir el recibo y devuelve `StorageUnavailableError` (`503`); propagado en `patient_cases.py`, `payments_api.py` y `patient_api.py`.
  - **Medio #5:** `GRANT_ANCHOR_EXPIRED` añadido a la allowlist de `src/api/errors.py` y documentado en `docs/api-v1.md` §15.5.
  - **Medio #6:** `direct_payment_cases.py` reutiliza `_direct_replay_or_conflict(...)` dentro de `except DAOIntegrityError:` para preservar replay idempotente.
  - **Bajo #7–#8:** ruta `POST A/sync/operations` corregida en `docs/api-v1.md` §15.2; anotación exacta en `review_cases.py::download_review_evidence`; imports sin usar removidos en `metrics_cases.py`, `charges_api.py` y `reviews_api.py`.
  - **Bajo #9:** regresiones en `tests/test_billing_http.py` (whitespace `422`, ciclo completo `/sync/operations`, `503` en `report_storage.save`, `422 GRANT_ANCHOR_EXPIRED`, `404` cross-account `operation_id`, `403 SUBSCRIPTION_SUSPENDED` con fixture real `platform_operators → payment_reports → subscription_reviews → subscription_periods`, y dueño inactivo `403`).

- [x] `T11` (`Done`) **Remediación conjunta API ↔ Desktop ↔ Spec (`C1`, `C3`, `H1`, `H6`, `M2`–`M4`, `M6`, `M7`):**
  - `C1`: `resolve_service_price` (`services_cases.py`) verifica primero que exista oferta (`professional_services`) para `(account_id, professional_id, service_id)`; devuelve `None` (`404 PRICE_NOT_DEFINED`) si no pertenece a la cuenta (sin oráculo de precios base entre cuentas).
  - `H1` + `M6`: migración `20261223_04_billing_payment_source_amount.py` (`down_revision="20261223_03"`, `source_amount NUMERIC(14,2)` + CHECK `source_amount IS NULL OR (source_amount > 0 AND exchange_rate IS NOT NULL)`); `PatientPayment.source_amount`, `Conversion.source_amount`, `ChargePaymentEntry.source_amount`, `PaymentResponse` (`patient_id`, `source_amount`, `updated_at`), rechazo `409 IDEMPOTENCY_CONFLICT` cuando distinto `source_amount` en VES redondea al mismo centavo USD, y `ApprovalResult` enriquecido (`charge_id`, `patient_id`, `paid_on`, `registered_by`, `updated_at`, `version`) en aprobación y replay.
  - `C3`: `billing_scope` acepta `str | tuple[str, ...]`; `read_charge_detail`, `list_exchange_rates` y `list_billing_grants` aceptan `("billing_read", "billing_review")`.
  - `H6`: `grant_anchor_service` en `appointments_cases.py` y `PatientChargePage.estimate` (`PatientPriceEstimate`) en `patient_cases.py` para grants anclados a cita sin cargos emitidos aún (`D25` no vinculante).
  - `M2`: `matching_reference` (`dao.py`) busca coincidencias de los últimos 4 dígitos en toda la cuenta (sin restringir a `charge_id`, `limit=25`).
  - `M3`: `evidence_cases.py` y `receipt_cases.py` distinguen `StorageNotFoundError` (`404`) de `StorageError` (`503`); propagado en `review_cases.py` y `reviews_api.py`.
  - `M4`: `account_display_name` (`accounts_cases.py`) y metadatos §11.3 en PDF de recibo (`Consulta`, `Paciente`, `Importe original verificado`, `Fecha de aprobacion/registro`, `Version`).
  - `M7`: `docs/api-v1.md`, `docs/database-schema.md` y `docs/nightingale-api.md` sincronizados (`214` rutas HTTP, `458` esquemas, `174` acciones batch, `20261223_04 (head)`).
  - Regresiones añadidas en `tests/test_billing_http.py` (`9e2`–`9e6`: C1 IDOR `404`, H1 VES `sourceAmount` + `409` por distinto `sourceAmount`, H6 `estimate.nonBinding`, M2 `referenceWarnings` entre cargos distintos, M3 `503` en `report_storage.fetch`).

- [x] `T12` (`Done`) **Remediación conjunta pasada 3 (`R2-01`–`R2-26` alcance API):**
  - `R2-01`: guarda `policy.billing` antes de leer recibos en `accept_operation` y `get_operation` (`operations_cases.py`).
  - `R2-02` + `R2-23e`: `ApprovalResult.{status, source_amount}` en aprobación y replay (`review_cases.py`).
  - `R2-04`: PDF español `/Encoding /WinAnsiEncoding`, `cp1252`, saneo `\r`/`\n` y `56 756 Td` (`billing_receipts.py`).
  - `R2-11` + `R2-16` + `R2-18`: migración `20261223_04` (CHECK `ck_patient_payments_source_amount`, `ix_patient_payment_reports_account_ref`, `uq_audit_events_annul_payment_op`) + ORM + `savepoint(db)` en `annul_payment`.
  - `R2-12` + `R2-13` + `R2-14`: filtro `status == "active"` en `services`, rechazo `None` en `UpdatePatientChargePayload`, detección 404/`NoSuchKey` en S3 `report_storage.fetch`.
  - `R2-15`: matriz de permisos `D27` en `reviews_api.py`, `review_cases.py`, `direct_payment_cases.py`, `receipt_cases.py`, `rates_api.py`.
  - `R2-17` + `R2-22` + `R2-23a..d`: eliminar `read_receipt()`, replay VES pre-`20261223_04`, `bool` de `dao_grants.revoke`, `included_offers` en `snapshot_services`, `has_non_draft_for_appointment` + `service_name_snapshot` en `grant_anchor_service`, docs y reexportación de contratos.
  - `R2-25`: endurecimiento y regresiones en `test_billing_approval.py`, `test_billing_receipts.py` y `test_billing_http.py`.

## Evidencia de verificación (2026-12-23, tras remediación conjunta pasada 3 `T12`)

- Cadena Alembic (`verify_alembic_r2.py`): **ALEMBIC_R2_OK** (`upgrade head → downgrade 20261223_03 → upgrade head`; verificados `ck_patient_payments_source_amount`, `ix_patient_payment_reports_account_ref` y `uq_audit_events_annul_payment_op`).
- `scripts/export_contracts.py --check`: **214 paths, 458 HTTP schemas, 174 batch actions** (`sourceHead: a88f3f60632f56af8eef8b25dc62ba0a301fe540`, `sourceSha256: 62083f5f92644379c10aefefa9d7306d096cde99ebe1f445c8969919bce44dbc`), paridad **7/7 SHA-256** con Desktop.
- `test_*structure*.py`: **110/110 OK** (`7.408s`).
- Suites `test_billing_*`, `test_services`, `test_operations`, `test_downloads`: **104/104 OK** (101/103 en la corrida inicial + `test_billing_http` `1/1 OK` tras ajustar aserción de 404 en lote de 1 op + `test_billing_receipts` `3/3 OK` tras añadir `from sqlalchemy import text`, escapar paréntesis en la aserción PDF y aislar sesión antes de `read_receipt_detached`).

## Evidencia de verificación (2026-12-23, tras remediación conjunta `T11`)

- Cadena Alembic: `ALEMBIC_20261223_04_OK` (`upgrade head → downgrade 20261223_03 → upgrade head`).
- `scripts/export_contracts.py --check` (`task-2004`): `214 paths, 458 HTTP schemas, 174 batch actions` (`sourceSha256: 8204ee0b8aab8792e8bb9b35d89bce980a4ec6561bd4526b6747685968b60b61`), paridad 7/7 SHA-256 con Desktop.
- `test_*structure*.py` (`task-2075`): **110/110 OK** (`10.708s`).
- Suites billing + services (`task-1923` 65/65 + `task-2075` `test_billing_http` 1/1): **66/66 OK** (`test_billing_http`: `63.991s`).

## Evidencia previa (2026-12-23, tras revisión solo API `T10`)

- Cadena Alembic (`task-1312`): `ALEMBIC_20261223_03_OK` (`upgrade head → downgrade 20261223_02 → upgrade head`).
- `scripts.export_contracts` y `--check` (`task-1422`): `214 paths, 457 HTTP schemas, 174 batch actions` (`sourceHead: a88f3f60632f56af8eef8b25dc62ba0a301fe540`, `sourceSha256: 828dd3b73e5b03ba9b2e001a02e4f0ddfee738560b7a627f4fe3d70d6d12e388`). Nota: contratos no copiados a Desktop por alcance exclusivo de API.
- `test_*structure*.py` (`task-1422`): **110/110 OK** (`5.990s`).
- Suites billing + cruzadas (`task-1422`: `test_billing_charges`, `test_billing_sync`, `test_billing_reports`, `test_billing_receipts`, `test_billing_patient_access`, `test_billing_review`, `test_billing_metrics`, `test_billing_direct_payments`, `test_billing_approval`, `test_billing_corrections`, `test_billing_domain`, `test_billing_offline`, `test_services`, `test_downloads`, `test_operations`, `test_appointments`): **102/102 OK**.
- `tests.test_billing_http` (`task-1469`): **1/1 OK** (`31.023s`, incluye fixture real `SUBSCRIPTION_SUSPENDED`).
- Nota previa sobre `test-support/persistence/check.py` (`task-579`): falló únicamente en `assert defaults == 121` (línea 217, conteo de defaults de timestamp ajeno a las migraciones de billing); no se alteraron archivos de `P-20261223-01`.

## Checkpoints

- [x] `C01` Todas las pruebas de `billing` en verde contra PostgreSQL 18 real.
- [x] `C02` Contratos, estructura, suites cruzadas y cadena de migraciones `20261223_01` → `20261223_02` → `20261223_03` verificados.
