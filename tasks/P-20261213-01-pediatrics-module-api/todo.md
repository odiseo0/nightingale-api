# Task List: P-20261213-01-pediatrics-module-api

**Plan:** [plan.md](plan.md)
**Plan status:** Completed (T01–T08 completadas; C01–C03 aceptados el 2026-12-13)
**Updated:** 2026-12-13

**Hard prerequisite:** `P-20261211-01-specialty-core-foundation` **Completed** (`C03` accepted 2026-12-12).

---

## T01: Formalize decisions `D33`–`D36` (`SC-O02`–`SC-O05`) and physical/HTTP design

**Status:** Done
**Description:** Record decisions `D33`–`D36` in `docs/decisions.md` and specify the Phase 2 tables, `CHECK` constraints, HTTP routes, batch actions, and sync projections in `docs/database-schema.md` and `docs/api-v1.md` without modifying runtime code.
**Acceptance criteria:**
- [x] `D33`–`D36` clearly define the non-blocking signal bounds, typed screening schemas, editable pediatric prescription metadata, and isolated `vademecum` boundary.
- [x] `docs/database-schema.md` and `docs/api-v1.md` stay consistent with hexagonal component ownership and `page`/`shows` pagination rules.
**Verification:**
- [x] Focused check: `git diff --check` (0)
- [x] Broader check: cross-reference against `docs/specialty-clinical-domains.md` §5 and §10.1
- [ ] Manual check: user reviews `D33`–`D36` and proposed contracts at `C01`
**Dependencies:** None
**Files likely touched:**
- `docs/decisions.md`
- `docs/database-schema.md`
- `docs/api-v1.md`
**Estimated scope:** M

---

## C01: Review decisions `D33`–`D36`, physical schema, and HTTP contracts

**Status:** Done
**Description:** Stop for user approval of `D33`–`D36` and Phase 2 schema/API design before creating Alembic migrations or Python implementation.
**Verification:**
- [x] User accepts `C01`. (Aceptado el 2026-12-13.)
**Dependencies:** T01

---

## T02: Implement growth velocity, lane crossing signals, HR/RR bounds, and AAP 2017 BP percentile (`2A`)

**Status:** Done
**Description:** Extend `analytics` (`domain/references.py`, `domain/growth.py`, `application/growth_cases.py`, `infrastructure/clinical_api.py`) with SHA-256 verified AAP 2017 pediatric BP reference tables, age-based HR/RR ranges, growth velocity (`g/day` + neonatal 7–10% / day 10–14 window), and `>=2` percentile-lane crossing informational signals.
**Acceptance criteria:**
- [x] Velocity and lane-crossing signals handle sparse series without inventing missing measurements or blocking clinical capture.
- [x] AAP 2017 BP percentiles (`>=3` years) cross age, sex, and height percentile accurately with explicit source/version metadata.
**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_who_growth.py tests/test_pediatric_vitals.py` (**ok**)
- [x] Broader check: `tests/test_project_structure.py` (**ok** dentro de los **30/30 ok** en `3.447s`)
- [x] Manual check: verified `GrowthResponse` velocity/signals and `PediatricVitalsResponse` shape
**Dependencies:** C01
**Files likely touched:**
- `src/api/analytics/domain/references.py`
- `src/api/analytics/domain/growth.py`
- `src/api/analytics/application/growth_cases.py`
- `src/api/analytics/infrastructure/clinical_api.py`
- `tests/test_who_growth.py`
**Estimated scope:** M

---

## T03: Extend `immunizations` schema, domain, DAO, and `sync` projections (`2B`)

**Status:** Done
**Description:** Add an Alembic migration and update `clinical_records` + `sync` so immunizations support `cvx_code`, `manufacturer`, `expiration_date`, `funding_source` (`public`/`private`/`unknown`), `adverse_event_note`, and `contraindication_note` while keeping existing records backward-compatible.
**Acceptance criteria:**
- [x] Existing `ImmunizationFields` / `PatientImmunizationResponse` callers and records remain valid without mandatory new fields.
- [x] Snapshot, delta, change journal, and history projections preserve the new fields in camelCase JSON.
**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_immunizations.py` (**ok** dentro de **30/30 ok**)
- [x] Broader check: `tests/test_project_structure.py` (**ok**)
- [x] Manual check: verified `20261213_01_pediatric_immunizations_extended.py` constraints and `immunization_response`/`history_response`
**Dependencies:** C01
**Files likely touched:**
- `alembic/versions/<new>_pediatric_immunizations_extended.py`
- `src/api/clinical_records/domain/immunizations.py`
- `src/api/clinical_records/repository/models.py`
- `src/api/clinical_records/repository/dao.py`
- `src/api/sync/domain/downloads.py`
**Estimated scope:** M

---

## T04: Implement pure domain immunization rules engine and CDC CDSi parity (`2B`)

**Status:** Done
**Description:** Implement pure domain evaluation in `clinical_records` for catch-up without restarting series, minimum biological age/intervals, 28-day live-vaccine spacing, and rotavirus age windows (`<15w` first dose, `<=8m` last dose), exposed via an authorized read endpoint.
**Acceptance criteria:**
- [x] Evaluates due/overdue/contraindicated/interval warnings purely from recorded patient immunizations and birth date without mutating history.
- [x] Passes public CDC CDSi test cases for catch-up, live-vaccine spacing, and rotavirus windows.
**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_pediatric_immunization_rules.py` (**ok** dentro de **30/30 ok**)
- [x] Broader check: `tests/test_project_structure.py` (**ok**)
- [x] Manual check: verified non-blocking Spanish messages and route ordering before `/{immunization_id}`
**Dependencies:** T03
**Files likely touched:**
- `src/api/clinical_records/domain/immunization_rules.py`
- `src/api/clinical_records/application/immunization_cases.py`
- `src/api/clinical_records/infrastructure/clinical_api.py`
- `tests/test_pediatric_immunization_rules.py`
**Estimated scope:** M

---

## C02: Review `2A` (Anthropometry/BP) and `2B` (Immunizations & CDSi)

**Status:** Done
**Description:** Stop for user review of `2A` oracle parity, `2B` schema extension, and `CDC CDSi` immunization rules verification.
**Verification:**
- [x] User accepts `C02`. (Aceptado el 2026-12-13.)
**Dependencies:** T02, T04

---

## T05: Add Alembic migration, DAOs, and typed domain for neurodevelopment & scored screenings (`2C`)

**Status:** Done
**Description:** Create the Alembic migration, SQLAlchemy models/DAOs (`commit=False`), and strict Pydantic `BaseModel` schemas for 4-sphere neurodevelopment evaluations (with regression red flags) and scored screenings (`M-CHAT-R/F`, `ASQ-3`, `PHQ-9A`, `EPDS`, newborn/sensory), including immutable history tables.
**Acceptance criteria:**
- [x] Rejects invalid scores, unsupported questionnaire codes, or missing required sphere statuses; preserves `entered-in-error` terminal invalidation.
- [x] Zero SQLAlchemy imports in `domain/` and zero raw session commits in DAOs.
**Verification:**
- [x] Focused tests: `tests/test_pediatric_development_domain.py` (**ok** dentro de **47/47 ok** en `2.035s`)
- [x] Broader check: `tests/test_project_structure.py` (**ok**)
- [x] Manual check: verified `20261213_02_pediatric_development_and_screenings.py` constraints and history tables
**Dependencies:** C02
**Files likely touched:**
- `alembic/versions/<new>_pediatric_development_and_screenings.py`
- `src/api/clinical_records/domain/pediatric_development.py`
- `src/api/clinical_records/repository/models.py`
- `src/api/clinical_records/repository/pediatric_dao.py`
- `tests/test_pediatric_development_domain.py`
**Estimated scope:** M

---

## T06: Implement use cases, HTTP routes, batch actions, and `sync` for `2C`

**Status:** Done
**Description:** Wire `Ok`/`Err` application use cases, authorized HTTP endpoints, batch sync actions, and snapshot/delta/change journal projections for neurodevelopment evaluations and scored screenings, enforcing per-section permissions and excluding them from public Hub/search.
**Acceptance criteria:**
- [x] Enforces account/object/section authorization and `expectedVersion` concurrency on every mutation and read.
- [x] Batch outbox replay is idempotent and writes effect + receipt + audit + change journal in one transaction.
**Verification:**
- [x] Focused tests: `tests/test_pediatric_development_api.py` (**ok** dentro de **47/47 ok**)
- [x] Broader check: `tests/test_project_structure.py` (**ok**) and `capabilities` catalog verified
- [x] Manual check: verified snapshot (`encounters`), batch dispatch, and permission denial responses
**Dependencies:** T05
**Files likely touched:**
- `src/api/clinical_records/application/pediatric_cases.py`
- `src/api/clinical_records/infrastructure/clinical_api.py`
- `src/api/sync/domain/operations.py`
- `src/api/sync/application/snapshot_cases.py`
- `tests/test_pediatric_development_api.py`
**Estimated scope:** M

---

## T07: Extend `clinical_documents` for pediatric dosing metadata and parent deliverables (`2D`)

**Status:** Done
**Description:** Add optional clinician-confirmed weight-based dosing metadata (`weight_kg_basis`, `mg_per_kg_basis`, `schedule_kind`, `condition_text`, `bottles_count`) to `PrescriptionItem` and support printable parent deliverables (*safety netting* and *anticipatory guidance* PDFs) under `clinical_documents`, keeping `vademecum` strictly isolated.
**Acceptance criteria:**
- [x] Existing adult/general prescriptions remain 100% compatible when pediatric fields are omitted.
- [x] `clinical_documents` never imports `vademecum` and pharmacy copies continue omitting patient-only posology (`D29`).
**Verification:**
- [x] Focused tests: `tests/test_clinical_documents_pediatrics.py` + `tests/test_clinical_document_offline.py` (**ok** dentro de **47/47 ok**)
- [x] Broader check: verified zero `vademecum` imports in `src/api/clinical_documents/`
- [x] Manual check: verified fixed vs. conditional separation and `parent_guidance` PDF layout
**Dependencies:** T06
**Files likely touched:**
- `src/api/clinical_documents/domain/prescriptions.py`
- `src/api/clinical_documents/repository/models.py`
- `src/api/clinical_documents/application/document_cases.py`
- `tests/test_clinical_documents_pediatrics.py`
**Estimated scope:** M

---

## T08: Run full API verification, PostgreSQL probes, and `export_contracts.py --check`

**Status:** Done
**Description:** Run the full `nightingale-api` test suite, type/lint/structure checks, isolated PostgreSQL concurrency/integrity probes (if PG server available), and regenerate/verify `contracts/api-v1/` via `export_contracts.py`.
**Acceptance criteria:**
- [x] All unit, contract, and structure checks pass with 0 warnings; `contracts/api-v1/` is up to date and verified with `--check`.
- [x] Environment gaps at initial close (no live PostgreSQL instance running and pre-existing `UsersStructureTests` missing `src/api/users/repository/dao.py`) explicitly recorded without masking failures (live PostgreSQL gap closed on 2026-12-18 via `tests/test_specialty_live_postgres.py`).
**Verification:**
- [x] Focused tests: `uv run python scripts/export_contracts.py --check` (**174 paths, 347 HTTP schemas, 128 batch actions**, `sourceHead=7ede8abf138814947ebdb6617daf830429373b1d`, `sourceSha256=09a7e19ef49578dc9a9911c39573f8588e8935fc528d3060136fe1671c821b6d`) and `git diff --check` (0)
- [x] Broader check: `47/47 ok` (`2.035s`) across Fase 2, offline documents, and `test_project_structure` / `test_authorization_structure`
- [x] Live PostgreSQL check: `uv run python -m unittest tests/test_specialty_live_postgres.py -v` (`4/4 ok` contra PostgreSQL 18.7 vivo en `127.0.0.1:55432` el 2026-12-18: inmunizaciones extendidas, historias inmutables de neurodesarrollo y tamizajes con `DELETE` denegado a `nightingale_runtime`, dosificación ponderal y entregables `parent_guidance` `GUI`)
**Dependencies:** T07
**Files likely touched:**
- `contracts/api-v1/`
- `tasks/P-20261213-01-pediatrics-module-api/todo.md`
**Estimated scope:** S

---

## C03: Final Fase 2 API Acceptance & Contract Bundle Handoff

**Status:** Done
**Description:** Present complete Fase 2 API verification evidence and official `contracts/api-v1/` export for user acceptance before starting `P-20261213-01-pediatrics-module-desktop`.
**Verification:**
- [x] User accepts `C03` *(Aceptado el 2026-12-13).*
**Dependencies:** T08
