# Task List: P-20261230-01-clinical-productivity-api

**Plan:** [plan.md](plan.md)
**Updated:** 2026-12-30

## T01: Implementar dominio puro y validadores de `clinical_macros`

**Status:** Todo

**Description:** Crear el esqueleto de dominio del nuevo componente hexagonal `src/api/clinical_macros/` (22.º componente) con esquemas Pydantic `camelCase` heredados de `src.core.schema.BaseModel` para los cuatro tipos tipados (`text_snippet`, `prescription_set`, `diagnostic_order_set`, `measurement_panel`), ciclo de vida de catálogo `macro_status: Literal["active", "retired"]` con `RetireClinicalMacroPayload` (en paridad con `SpecialtyTemplate`), validación de atajo `^\.[a-z0-9_]{2,32}$` y guardas estrictas `R17`/`A02`/`D33` (prohibiendo explícitamente `weight_kg_basis` y `bottles_count` en `prescription_set`), cumpliendo las reglas AST de `test_authorization_structure.py`.

**Acceptance criteria:**
- [ ] Los 4 tipos tipados y sus payloads (`Create`, `Update`, `Retire`) usan `macro_status = "active" | "retired"` (sin `entered-in-error`), rechazan `extra="forbid"`, atajos fuera de `^\.[a-z0-9_]{2,32}$` y cualquier valor numérico en `measurement_panel`.
- [ ] `prescription_set` admite `mg_per_kg_basis`/`dose_basis_mode`/`schedule_kind`/`condition_text` pero rechaza explícitamente `weight_kg_basis` y `bottles_count`; `text_snippet` prohíbe destino de examen físico `normal` (`R17`).
- [ ] El dominio no importa `vademecum` (`D33`), carece de `async def` y todos los DTOs heredan de `src.core.schema.BaseModel`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_macros_domain.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Inspeccionar que los mensajes de error de validación sean claros en español y no acepten JSON libre (`O13`).

**Dependencies:** None

**Files likely touched:**
- `src/api/clinical_macros/__init__.py`
- `src/api/clinical_macros/domain/__init__.py`
- `src/api/clinical_macros/domain/macros.py`
- `tests/test_clinical_macros_domain.py`

**Estimated scope:** M

---

## T02: Implementar modelos SQLAlchemy, DAOs (`commit=False`) y migración `20261230_03_clinical_macros.py`

**Status:** Todo

**Description:** Definir las tablas tipadas `clinical_macros`, `clinical_macro_histories`, `clinical_macro_prescription_items` (sin `weight_kg_basis` ni `bottles_count`), `clinical_macro_order_items` y `clinical_macro_measurement_kinds` en PostgreSQL con `macro_status IN ('active', 'retired')` e índice único parcial `(account_id, lower(shortcut)) WHERE macro_status = 'active'`, sus DAOs derivados (`commit=False`, sin funciones sueltas), la migración Alembic `20261230_03_clinical_macros.py` encadenada sobre el `head` vigente (base actual `20261230_02_ai_credits.py`), y el registro en `KNOWN_DAO_NAMES`.

**Acceptance criteria:**
- [ ] La migración `20261230_03_clinical_macros.py` crea tablas, FK compuestas por `account_id`, restricciones `CHECK` (`R17` y `macro_status`) e índice único parcial de `shortcut` activo con `downgrade` limpio.
- [ ] Todos los DAOs en `src/api/clinical_macros/repository/dao.py` heredan de la base DAO del proyecto, carecen de funciones de nivel superior, operan con `commit=False` y quedan registrados en `KNOWN_DAO_NAMES`.
- [ ] `clinical_macro_histories` impide `UPDATE`/`DELETE` siguiendo el patrón append-only del proyecto.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_accounts_structure.py tests/test_project_structure.py -v`
- [ ] Build or broader check: `uv run alembic heads` (único head) y `uv run alembic upgrade head` cuando haya PostgreSQL local activo.
- [ ] Manual check: Verificar que al archivar (`retired`) una macro su `.atajo` puede reutilizarse en una macro nueva sin colisión SQL.

**Dependencies:** T01

**Files likely touched:**
- `src/api/clinical_macros/repository/__init__.py`
- `src/api/clinical_macros/repository/models.py`
- `src/api/clinical_macros/repository/dao.py`
- `migrations/versions/20261230_03_clinical_macros.py`
- `tests/test_accounts_structure.py`

**Estimated scope:** M

---

## T03: Implementar casos de uso de lectura/snapshot y router HTTP de `clinical_macros`

**Status:** Todo

**Description:** Implementar los casos de uso de consulta paginada (`PageQuery`/`PaginatedResponse`), detalle e historial y proyección de snapshot en `src/api/clinical_macros/application/` (sin `sqlalchemy`/`fastapi` en runtime salvo `AsyncSession` bajo `TYPE_CHECKING` y sin llamadas `db.*`), junto con el router HTTP `src/api/clinical_macros/infrastructure/macros_api.py` (solo handlers `async def` decorados con `@router.*`, sin helpers ni `Request`), registrándolo en `src/api/api.py`.

**Acceptance criteria:**
- [ ] `GET /v1/accounts/{account_id}/clinical-macros` y `GET .../clinical-macros/{macro_id}` usan `PageQuery`/`PaginatedResponse`, filtran por `macroKind`/`macroStatus`/`q` y respetan el aislamiento entre cuentas (`403`/`404`).
- [ ] El caso de snapshot devuelve los ítems tipados completos (sin JSON libre ni peso fijo) para el proyector de escritorio.
- [ ] Cumple estrictamente las reglas AST de `test_authorization_structure.py` (sin `sqlalchemy`/`fastapi` en `application/`, sin helpers ni `Request` en `infrastructure/`, sin repositorios ajenos).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_macros_http.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Confirmar en OpenAPI generado que las rutas siguen la convención `camelCase` y `PageQuery` (`page`, `shows`).

**Dependencies:** T02

**Files likely touched:**
- `src/api/clinical_macros/application/macro_cases.py`
- `src/api/clinical_macros/application/snapshot_cases.py`
- `src/api/clinical_macros/infrastructure/macros_api.py`
- `src/api/api.py`
- `tests/test_clinical_macros_http.py`

**Estimated scope:** M

---

## T04: Registrar políticas `clinical_specialty_templates`, acciones `sync` y `capabilities`

**Status:** Todo

**Description:** Añadir la regla de objeto/políticas para `CreateClinicalMacro`, `UpdateClinicalMacro` y **`RetireClinicalMacro`** y la audiencia existente `("clinical_specialty_templates",)` en `src/api/accounts/domain/policies.py` (manteniendo intactos los 12 `ClinicalPermissions` y sin alterar `projection_allowed()`), y cablear las tres acciones en `operations.py`, `operations_cases.py` y `capabilities_cases.py` (validando `409 ALREADY_EXISTS` e idempotencia).

**Acceptance criteria:**
- [ ] `clinical_macro` usa exactamente la audiencia existente `("clinical_specialty_templates",)` sin modificar la lógica cerrada de `projection_allowed()` ni los 12 `ClinicalPermissions`.
- [ ] Crear, editar y retirar (`RetireClinicalMacro`) una macro operan dentro de una sola `transaction(db)` con recibo idempotente, historial inmutable y evento en `change_log`.
- [ ] Dos altas concurrentes o sin conexión con el mismo `shortcut` activo devuelven `ALREADY_EXISTS`; una macro `retired` libera el atajo.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_macros_domain.py tests/test_clinical_macros_http.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Verificar que `CP-O01` quede reflejado en la autorización de escritura y que `capabilities.json` conserve exactamente los 12 permisos clínicos.

**Dependencies:** T03

**Files likely touched:**
- `src/api/accounts/domain/policies.py`
- `src/api/sync/domain/operations.py`
- `src/api/sync/application/operations_cases.py`
- `src/api/sync/application/capabilities_cases.py`
- `tests/test_clinical_macros_http.py`

**Estimated scope:** M

---

## T05: Registrar proyección `clinical_macro` en snapshots `sync` y exportar contratos `api-v1`

**Status:** Todo

**Description:** Completar el cableado de snapshots de `clinical_macro` en `src/api/sync/domain/downloads.py` (`PROJECTION_SCHEMAS`), `src/api/sync/repository/dao.py` (`SyncSnapshotDAO.domain_presence` con `EXISTS(...)`) y `src/api/sync/application/snapshot_cases.py` (`parallel_snapshot_reads` + audiencia `clinical_specialty_templates`), añadir pruebas sync y ejecutar `scripts/export_contracts.py`.

**Acceptance criteria:**
- [ ] `PROJECTION_SCHEMAS`, `SyncSnapshotDAO.domain_presence` y `parallel_snapshot_reads` incluyen `clinical_macro` respetando el filtrado por `specialty_templates` en el cursor.
- [ ] Las pruebas de snapshot/delta confirman que un asistente sin lectura de `specialty_templates` no recibe `clinical_macro`.
- [ ] `uv run python scripts/export_contracts.py --check` pasa reflejando las rutas, esquemas, acciones (`RetireClinicalMacro`) y proyección de `clinical_macros`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_macros_sync.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` y `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Confirmar que `contracts/api-v1/manifest.json` y los 6 JSONs exportados estén listos para copiar a Desktop en `C01`.

**Dependencies:** T04

**Files likely touched:**
- `src/api/sync/domain/downloads.py`
- `src/api/sync/repository/dao.py`
- `src/api/sync/application/snapshot_cases.py`
- `tests/test_clinical_macros_sync.py`
- `contracts/api-v1/manifest.json`

**Estimated scope:** M

---

## C01: Checkpoint API Fase 1 — `clinical_macros` (`D68`)

- [ ] `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` pasa al 100% (22 componentes)
- [ ] Pruebas unitarias/HTTP/sync de `clinical_macros` y PostgreSQL vivo (si está disponible) pasan
- [ ] `uv run python scripts/export_contracts.py --check` pasa sin divergencias
- [ ] Revisión y aceptación del usuario sobre `D68` y `CP-O01`/`CP-O03` completa

---

## T06: Extender dominio y modelos para cierre de ciclo 1:N

**Status:** Todo

**Description:** Añadir `diagnostic_order_document_id` opcional en `diagnostic_results` (`DiagnosticReport` y `DiagnosticReportHistory` + DTOs de dominio) y crear la entidad satélite 1:1 `ClinicalDocumentFollowUp` / `ClinicalDocumentFollowUpHistory` y su DAO derivado (`commit=False`) en `clinical_documents` con estados cerrados (`pending_result`, `result_received`, `reviewed_with_patient`, `cancelled_by_patient`, `no_follow_up_needed`), **sin columna única `linked_report_id`** (para soportar relación real **1:N** derivada en lectura como `linkedReportIds` / `linkedReportsCount`).

**Acceptance criteria:**
- [ ] `diagnostic_reports` admite `diagnosticOrderDocumentId` opcional únicamente para documentos del mismo `(account_id, patient_id)` de tipo `diagnostic_order` o `specialist_referral` en estado `issued`.
- [ ] `clinical_document_follow_ups` modela estado, `expected_by_date`, `reviewed_at` y `review_note` opcional en esquema tipado (sin `linked_report_id` único ni JSON libre).
- [ ] Todos los DAOs heredan de la base DAO con `commit=False` y los DTOs heredan de `src.core.schema.BaseModel`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_diagnostic_results.py tests/test_clinical_documents_domain.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Confirmar retrocompatibilidad en DTOs de `diagnostic_reports` existentes cuando `diagnosticOrderDocumentId` es nulo.

**Dependencies:** C01

**Files likely touched:**
- `src/api/diagnostic_results/domain/reports.py`
- `src/api/diagnostic_results/repository/models.py`
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/repository/models.py`
- `src/api/clinical_documents/repository/dao.py`

**Estimated scope:** M

---

## T07: Migración `20261230_04_order_follow_up.py`, permiso cruzado y transiciones atómicas 1:N

**Status:** Todo

**Description:** Generar la migración Alembic `20261230_04_order_follow_up.py` (encadenada sobre el `head` vigente tras `20261230_03`) con FK compuesta `(account_id, diagnostic_order_document_id)` e índices de órdenes pendientes, registrar `ClinicalDocumentFollowUpDAO` en `KNOWN_DAO_NAMES`, y actualizar `report_cases.py` para exigir **permiso cruzado** (`diagnostic_reports = read_write` + `clinical_documents_read = granted`, evitando oráculos de UUID) y ejecutar en `transaction(db)` (`D03`/`D58`) tanto la transición `pending_result -> result_received` al vincular como la reversión **`result_received -> pending_result`** al invalidar (`entered-in-error`) el último informe válido (sin revertir nunca `reviewed_with_patient`).

**Acceptance criteria:**
- [ ] La migración `20261230_04_order_follow_up.py` aplica y revierte limpiamente con FK compuestas, restricciones `CHECK` e índice parcial para búsquedas 1:N y órdenes abiertas.
- [ ] Crear/actualizar un informe con `diagnosticOrderDocumentId` exige `diagnostic_reports = read_write` **y** `clinical_documents_read = granted` (`owner` pasa siempre) y revalida `include_confidential=False` (`D58`).
- [ ] Invalidar el último informe válido vinculado revierte `result_received -> pending_result` atómicamente (si existen otros informes válidos o ya está `reviewed_with_patient`, conserva estado).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_diagnostic_results.py tests/test_accounts_structure.py -v`
- [ ] Build or broader check: `uv run alembic heads` (único head) y `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Comprobar con una orden vinculada a 2 informes distintos que anular solo 1 mantiene `result_received`, y anular ambos revierte a `pending_result`.

**Dependencies:** T06

**Files likely touched:**
- `migrations/versions/20261230_04_order_follow_up.py`
- `tests/test_accounts_structure.py`
- `src/api/diagnostic_results/application/report_cases.py`
- `src/api/diagnostic_results/application/snapshot_cases.py`
- `tests/test_diagnostic_results.py`

**Estimated scope:** M

---

## T08: Implementar `SetClinicalOrderFollowUp`, respaldo portable y `GET .../pending-orders`

**Status:** Todo

**Description:** Implementar los casos de uso de actualización de estado de seguimiento (con defensa en profundidad `D58`: `include_confidential=False`), extender `src/api/clinical_documents/application/projection_cases.py` (incluyendo `export_patient_clinical_documents` para el respaldo portable `owner`-only en `export_cases.py`), y añadir el endpoint paginado `GET /v1/accounts/{account_id}/clinical-documents/pending-orders` derivando 1:N `linkedReportIds`/`linkedReportsCount`, ocultando resúmenes de informes sin `diagnostic_reports >= read`, excluyendo órdenes `voided`/`superseded` y confirmando exclusión total del Patient Hub (`D56`/`D60`).

**Acceptance criteria:**
- [ ] `GET .../clinical-documents/pending-orders` usa `PageQuery`/`PaginatedResponse`, excluye automáticamente órdenes `voided`/`superseded`, proyecta órdenes `issued` previas sin fila como `pending_result`, y omite resúmenes de informes si falta `diagnostic_reports >= read`.
- [ ] `projection_cases.py` proyecta `clinical_document_follow_up` bajo audiencia cerrada `("clinical_documents",)` e incluye los seguimientos en `export_patient_clinical_documents`.
- [ ] Ningún dato de `clinical_document_follow_ups` se expone en `/v1/patient/documents` ni en QR público (`D30`/`D56`/`D60`).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_documents_follow_up.py tests/test_clinical_documents_persistence.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Confirmar que `infrastructure/documents_api.py` no añade helpers ni parámetro `Request` (`test_authorization_structure.py`).

**Dependencies:** T07

**Files likely touched:**
- `src/api/clinical_documents/application/follow_up_cases.py`
- `src/api/clinical_documents/application/projection_cases.py`
- `src/api/clinical_documents/infrastructure/documents_api.py`
- `tests/test_clinical_documents_follow_up.py`
- `tests/test_clinical_documents_persistence.py`

**Estimated scope:** M

---

## T09: Registrar `SetClinicalOrderFollowUp` y audiencia `clinical_documents` en políticas y `sync`

**Status:** Todo

**Description:** Registrar la acción `SetClinicalOrderFollowUp` y la audiencia cerrada `("clinical_documents",)` para `clinical_document_follow_up` en `policies.py` (alineada con `clinical_document`, sin ampliar el alcance de `projection_allowed()`), y cablear la acción en `operations.py`, `operations_cases.py` y `capabilities_cases.py`.

**Acceptance criteria:**
- [ ] `SetClinicalOrderFollowUp` es idempotente, valida versión esperada (`VERSION_CONFLICT`) y emite eventos en `change_log` dentro de una sola `transaction(db)`.
- [ ] `clinical_document_follow_up` usa la audiencia cerrada `("clinical_documents",)` en `policies.py` (nunca derivada de secciones clínicas ni accesible sin permiso documental).
- [ ] Las pruebas cubren rechazo `403` para asistentes sin permiso de `clinical_documents`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_documents_follow_up.py tests/test_clinical_document_sync.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Verificar que `diagnostic_order_document_id` esté correctamente aceptado en las operaciones de `diagnostic_results`.

**Dependencies:** T08

**Files likely touched:**
- `src/api/accounts/domain/policies.py`
- `src/api/sync/domain/operations.py`
- `src/api/sync/application/operations_cases.py`
- `src/api/sync/application/capabilities_cases.py`
- `tests/test_clinical_documents_follow_up.py`

**Estimated scope:** M

---

## T10: Registrar proyección `clinical_document_follow_up` en snapshots `sync` y exportar contratos

**Status:** Todo

**Description:** Completar el registro de `clinical_document_follow_up` en `src/api/sync/domain/downloads.py` (`PROJECTION_SCHEMAS`), `src/api/sync/repository/dao.py` (`SyncSnapshotDAO.domain_presence` con `EXISTS(...)`) y `src/api/sync/application/snapshot_cases.py` (`parallel_snapshot_reads` invocando `projection_cases.py`), añadir cobertura en `test_clinical_document_sync.py` y exportar `contracts/api-v1/`.

**Acceptance criteria:**
- [ ] `PROJECTION_SCHEMAS`, `SyncSnapshotDAO.domain_presence` y `parallel_snapshot_reads` incluyen `clinical_document_follow_up` respetando el permiso `clinical_documents`.
- [ ] Un asistente sin permiso de `clinical_documents` no recibe `clinical_document_follow_up` en snapshots ni deltas.
- [ ] `uv run python scripts/export_contracts.py --check` pasa reflejando la nueva ruta, esquemas, acción y proyección 1:N.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_document_sync.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` y `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Verificar en `accepted-operations.schema.json` y `public-models.schema.json` los esquemas de `SetClinicalOrderFollowUp`, `diagnosticOrderDocumentId` y `linkedReportIds`.

**Dependencies:** T09

**Files likely touched:**
- `src/api/sync/domain/downloads.py`
- `src/api/sync/repository/dao.py`
- `src/api/sync/application/snapshot_cases.py`
- `tests/test_clinical_document_sync.py`
- `contracts/api-v1/manifest.json`

**Estimated scope:** M

---

## C02: Checkpoint API Fase 2 — Cierre de Ciclo 1:N (`D69`)

- [ ] `test_*structure*.py` pasa al 100%
- [ ] Pruebas unitarias/HTTP/sync de `diagnostic_results` y `clinical_documents` y PostgreSQL vivo (si está disponible) pasan
- [ ] `uv run python scripts/export_contracts.py --check` pasa sin divergencias
- [ ] Revisión y aceptación del usuario sobre `D69` completa

---

## T11: Ampliar `synergy.py` con catálogo crónico determinista y órdenes pendientes

**Status:** Todo

**Description:** Extender `FollowUpSourceKind` y `NeutralBookingLabel` en `src/api/specialties/domain/synergy.py` (y `synergy_cases.py`) con `chronic_condition_follow_up` (`"Control clínico de seguimiento"`) exigiendo `clinical_status IN ('active', 'recurrence', 'relapse')`, `verification_status IN ('confirmed', 'provisional')` y pertenencia a un catálogo determinista/auditable de prefijos CIE-10 y términos crónicos (HTA `I10–I15`, DM `E10–E14`, Asma/EPOC `J44–J45`, Tiroides `E03–E05`, Dislipidemia `E78`, ERC `N18`, IC `I50`, Epilepsia `G40`), más `pending_diagnostic_order` (`"Revisión de resultados pendientes"`) excluyendo órdenes `voided`/`superseded`.

**Acceptance criteria:**
- [ ] Cuadros agudos olvidados (fuera del catálogo crónico o `unconfirmed`) y órdenes `voided`/`superseded` no generan falsos positivos.
- [ ] Ambos nuevos `source_kind` emiten exclusivamente etiquetas administrativas neutras cerradas y respetan `missingReadSections` (`conditions`, `encounters`, `diagnostic_reports`, `clinical_documents`).
- [ ] Las pruebas de paridad `test_pediatric_dentistry_synergy_4c_e2e.py` siguen pasando junto con los nuevos casos anti-ruido.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_pediatric_dentistry_synergy_4c_e2e.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Comprobar que las ventanas por defecto respeten `CP-O02` (`180` días crónicos / `15` días órdenes).

**Dependencies:** C02

**Files likely touched:**
- `src/api/specialties/domain/synergy.py`
- `src/api/specialties/application/synergy_cases.py`
- `tests/test_pediatric_dentistry_synergy_4c_e2e.py`

**Estimated scope:** M

---

## T12: Implementar `recalls_cases.py` (anti-ruido) y router dedicado `recalls_api.py`

**Status:** Todo

**Description:** Crear el caso de uso de práctica `src/api/specialties/application/recalls_cases.py` y el router dedicado a nivel cuenta `src/api/specialties/infrastructure/recalls_api.py` (registrado en `src/api/api.py`) para servir `GET /v1/accounts/{account_id}/clinical/recalls` con `PageQuery`/`PaginatedResponse`, excluyendo pacientes con `account_patients.status = 'inactive'`, pacientes que **ya tengan una cita futura `scheduled`/`confirmed`** y órdenes `voided`/`superseded`, filtrando por los 12 `ClinicalPermissions` (`missingReadSections`) y excluyendo registros confidenciales LOPNNA (`D52`).

**Acceptance criteria:**
- [ ] Pacientes inactivos o con cita futura `scheduled`/`confirmed` no aparecen en la cola de `recalls`; un asistente con lectura parcial recibe solo las fuentes permitidas y lista explícitamente `missingReadSections`.
- [ ] Los registros con `is_adolescent_confidential = true` se excluyen antes de contar y paginar para asistentes (`D52`), sin crear oráculos en `total` (y `403` si no hay ningún permiso clínico de lectura).
- [ ] El router dedicado cumple `test_authorization_structure.py` (solo handlers `async def`, sin helpers ni `Request`) y jamás escribe en `appointments`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_recalls.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Revisar que `total` e `items` sean consistentes al combinar filtros de urgencia (`overdue`, `upcoming`, `routine`) y `sourceKind`.

**Dependencies:** T11

**Files likely touched:**
- `src/api/specialties/application/recalls_cases.py`
- `src/api/specialties/infrastructure/recalls_api.py`
- `src/api/api.py`
- `tests/test_clinical_recalls.py`

**Estimated scope:** M

---

## T13: Añadir índices parciales en `20261230_05_recalls_indexes.py`, probar PG vivo y exportar contratos

**Status:** Todo

**Description:** Crear la migración Alembic `20261230_05_recalls_indexes.py` (encadenada sobre el `head` vigente tras `20261230_04`) con índices compuestos parciales que soporten las consultas agregadas de `recalls` y `pending-orders` sin escaneos completos en cuentas grandes, añadir cobertura PostgreSQL en `tests/test_specialty_live_postgres.py` y exportar `contracts/api-v1/`.

**Acceptance criteria:**
- [ ] `20261230_05_recalls_indexes.py` aplica y revierte limpiamente dejando un único `head` Alembic.
- [ ] La verificación en PostgreSQL (cuando esté activo) confirma filtrado LOPNNA (`D52`), exclusión de citas futuras/inactivos y uso de índices en consultas paginadas.
- [ ] `uv run python scripts/export_contracts.py --check` confirma los contratos finales sincronizados.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_clinical_recalls.py tests/test_specialty_live_postgres.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` y `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Confirmar que `nightingale-api` no introduce regresiones en los tests cruzados de `clinical_records`, `clinical_documents` ni `specialties`.

**Dependencies:** T12

**Files likely touched:**
- `migrations/versions/20261230_05_recalls_indexes.py`
- `tests/test_specialty_live_postgres.py`
- `tests/test_clinical_recalls.py`
- `contracts/api-v1/manifest.json`

**Estimated scope:** S

---

## C03: Checkpoint Final API — Suite de Productividad Clínica

- [ ] `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` pasa al 100% (22 componentes)
- [ ] Suite unitaria/regresión cruzada y PostgreSQL vivo (si está disponible) pasan
- [ ] `uv run python scripts/export_contracts.py --check` pasa sin divergencias
- [ ] Revisión y aprobación final del usuario sobre `D70` y cierre del plan espejo API completa
