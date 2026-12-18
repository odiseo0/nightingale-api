# Checklist — P-20261214-01-pediatric-dentistry-synergy-api

## T01: Formalize `D41`–`D43`, database schema, and API v1 contracts

**Status:** Done
**Description:** Document decisions `D41`–`D43` in `docs/decisions.md`, physical table/columns in `docs/database-schema.md`, and HTTP/batch/sync specs in `docs/api-v1.md`.
**Acceptance criteria:**
- [x] `D41`–`D43` cover AAPD local anesthetic ceiling (5 drugs / 6 formulations in 1.8 ml cartridges), typed pediatric dental preventive records, and non-invasive Clinic $\leftrightarrow$ Agenda follow-up suggestions.
- [x] No contract ambiguities remain before `C01`.
**Verification:**
- [x] Readback of `docs/decisions.md`, `docs/database-schema.md`, `docs/api-v1.md` and `git diff --check` (exit 0).
**Dependencies:** None
**Files likely touched:** `docs/decisions.md`, `docs/database-schema.md`, `docs/api-v1.md`
**Estimated scope:** M

---

## C01: Decisions `D41`–`D43` & Contract Design Review

**Status:** Done
**Description:** Present `D41`–`D43` and proposed schema/API design for user approval before writing code.
**Verification:**
- [x] User accepts `C01`. *(Aceptado el 2026-12-15.)*
**Dependencies:** T01

---

## T02: Implement `4A` — Pure AAPD local anesthetic ceiling evaluator

**Status:** Done
**Description:** Implement `local_anesthetic_ceiling.py` and read endpoint in `specialties` using latest valid patient weight from `measurements`, absolute maximum caps, cartridge counts ($1.8\text{ ml}$), and explicit `missing_read_sections` degradation.
**Acceptance criteria:**
- [x] Calculations match AAPD `mg/kg` and absolute ceilings across low-weight, standard, and high-weight cases.
- [x] Missing weight or denied `measurements` permission degrades cleanly without inventing values or blocking care.
**Verification:**
- [x] Focused unit tests (`tests/test_pediatric_dentistry_4a_4b.py`, `test_dental_sessions_and_lab_3d.py`, `test_dental_odontogram_3a.py`, `test_dental_periodontogram_3b.py`, `test_audit_fixes.py`: **42/42 ok**) + structure tests (**105/105 ok**) + `git diff --check` (exit 0).
**Dependencies:** C01
**Files likely touched:** `src/api/specialties/`
**Estimated scope:** M

---

## T03: Implement `4B` — Typed pediatric dental preventive protocols

**Status:** Done
**Description:** Add Alembic migration and typed domain/DAO/application/API/sync support for caries risk, fluoride varnish, FDI sealants, eruption milestones, and age-based preventive guidance.
**Acceptance criteria:**
- [x] Supports `51–85` and `11–48` FDI validation, batch operations, and delta sync projection.
- [x] Strictly isolated from `billing`, administrative search, and public Hub.
**Verification:**
- [x] Unit tests (**42/42 ok**) + structure tests (**105/105 ok**) + OpenAPI route registration check + `git diff --check` (exit 0).
**Dependencies:** C01
**Files likely touched:** `migrations/versions/`, `src/api/specialties/`, `src/api/sync/`
**Estimated scope:** L

---

## C02: Review `4A` (AAPD Ceiling) and `4B` (Preventive Protocols)

**Status:** Done
**Description:** Present `4A`–`4B` unit test results and contract diffs for user acceptance.
**Verification:**
- [x] User accepts `C02`. *(Aceptado el 2026-12-15.)*
**Dependencies:** T02, T03

---

## T04: Implement `4C` — Clinic $\leftrightarrow$ Agenda follow-up suggestions & context

**Status:** Done
**Description:** Implement read-only clinical follow-up suggestion evaluator (pediatric controls, next vaccine doses, dental lab promised dates, overdue provisionals, fluoride reinforcement) with neutral administrative labels and zero automatic appointment creation or `appointment_histories` leakage.
**Acceptance criteria:**
- [x] Suggestions never write appointments automatically and never expose clinical notes/diagnoses to `appointment_histories` or Hub.
**Verification:**
- [x] Unit tests + privacy isolation tests (`tests/test_pediatric_dentistry_synergy_4c_e2e.py`).
**Dependencies:** C02
**Files likely touched:** `src/api/specialties/`, `src/api/appointments/`
**Estimated scope:** M

---

## T05: Run Scenario 6, 4-layer verification, structure checks & contract export

**Status:** Done
**Description:** Execute Scenario 6 ("Prueba del Consultorio"), 4-layer verification (`specialty-clinical-domains.md` §8.2), all structure tests, `export_contracts.py --check`, and `git diff --check`.
**Acceptance criteria:**
- [x] Scenario 6 and all unit + structure tests passed with 0 failures at initial close (live PostgreSQL was skipped then as environment limit and verified later on 2026-12-18 via `tests/test_specialty_live_postgres.py`).
- [x] `export_contracts.py --check` passes cleanly.
**Verification:**
- [x] Focused unit & regression suite (**58/58 ok**) + `test_*structure*.py` (**105/105 ok**)
- [x] Live PostgreSQL check: `uv run python -m unittest tests/test_specialty_live_postgres.py -v` (`4/4 ok` contra PostgreSQL 18.7 vivo en `127.0.0.1:55432` el 2026-12-18: `4A` tope ponderal AAPD sobre peso medido, `4B` `pediatric_dental_preventive_records` + inmutabilidad para `nightingale_runtime` + `CHECK` de fluoruro + dentición temporal en `exfoliating_teeth_fdi`, y `4C` sugerencias no invasivas Agenda <-> Clínica)
- [x] `uv run python scripts/export_contracts.py` + `--check` ok (`191 paths, 378 HTTP schemas, 142 batch actions`, `sourceSha256: 496e06361f6f1403cf73cd0431fd12445135b210143a5c04adebb3307e6f15cd`) + `git diff --check` (exit 0)
**Dependencies:** T04
**Files likely touched:** `tests/`, `contracts/api-v1/`
**Estimated scope:** M

---

## C03: Final Fase 4 API Acceptance Review

**Status:** Done
**Description:** Present complete Fase 4 API verification evidence and exported contract for user acceptance before Fase 4 Desktop.
**Verification:**
- [x] User accepts `C03`. *(Aceptado el 2026-12-15.)*
**Dependencies:** T05
