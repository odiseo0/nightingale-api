# Checklist — P-20261214-01-pediatric-dentistry-synergy-api

## T01: Formalize `D41`–`D43`, database schema, and API v1 contracts

**Status:** Todo
**Description:** Document decisions `D41`–`D43` in `docs/decisions.md`, physical table/columns in `docs/database-schema.md`, and HTTP/batch/sync specs in `docs/api-v1.md`.
**Acceptance criteria:**
- [ ] `D41`–`D43` cover AAPD local anesthetic ceiling, typed pediatric dental preventive records, and non-invasive Clinic $\leftrightarrow$ Agenda follow-up suggestions.
- [ ] No contract ambiguities remain before `C01`.
**Verification:**
- [ ] Readback of `docs/decisions.md`, `docs/database-schema.md`, `docs/api-v1.md`.
**Dependencies:** None
**Files likely touched:** `docs/decisions.md`, `docs/database-schema.md`, `docs/api-v1.md`
**Estimated scope:** M

---

## C01: Decisions `D41`–`D43` & Contract Design Review

**Status:** Todo
**Description:** Present `D41`–`D43` and proposed schema/API design for user approval before writing code.
**Verification:**
- [ ] User accepts `C01`.
**Dependencies:** T01

---

## T02: Implement `4A` — Pure AAPD local anesthetic ceiling evaluator

**Status:** Todo
**Description:** Implement `local_anesthetic_ceiling.py` and read endpoint in `specialties` using latest valid patient weight from `measurements`, absolute maximum caps, cartridge counts ($1.8\text{ ml}$), and explicit `missing_read_sections` degradation.
**Acceptance criteria:**
- [ ] Calculations match AAPD `mg/kg` and absolute ceilings across low-weight, standard, and high-weight cases.
- [ ] Missing weight or denied `measurements` permission degrades cleanly without inventing values or blocking care.
**Verification:**
- [ ] Focused unit tests for AAPD golden cases + structure tests.
**Dependencies:** C01
**Files likely touched:** `src/api/specialties/`
**Estimated scope:** M

---

## T03: Implement `4B` — Typed pediatric dental preventive protocols

**Status:** Todo
**Description:** Add Alembic migration and typed domain/DAO/application/API/sync support for caries risk, fluoride varnish, FDI sealants, eruption milestones, and age-based preventive guidance.
**Acceptance criteria:**
- [ ] Supports `51–85` and `11–48` FDI validation, batch operations, and delta sync projection.
- [ ] Strictly isolated from `billing`, administrative search, and public Hub.
**Verification:**
- [ ] Unit tests + structure tests + contract check.
**Dependencies:** C01
**Files likely touched:** `migrations/versions/`, `src/api/specialties/`, `src/api/sync/`
**Estimated scope:** L

---

## C02: Review `4A` (AAPD Ceiling) and `4B` (Preventive Protocols)

**Status:** Todo
**Description:** Present `4A`–`4B` unit test results and contract diffs for user acceptance.
**Verification:**
- [ ] User accepts `C02`.
**Dependencies:** T02, T03

---

## T04: Implement `4C` — Clinic $\leftrightarrow$ Agenda follow-up suggestions & context

**Status:** Todo
**Description:** Implement read-only clinical follow-up suggestion evaluator (pediatric controls, next vaccine doses, dental lab promised dates, overdue provisionals) with neutral administrative labels and zero automatic appointment creation or `appointment_histories` leakage.
**Acceptance criteria:**
- [ ] Suggestions never write appointments automatically and never expose clinical notes/diagnoses to `appointment_histories` or Hub.
**Verification:**
- [ ] Unit tests + privacy isolation tests.
**Dependencies:** C02
**Files likely touched:** `src/api/specialties/`, `src/api/appointments/`
**Estimated scope:** M

---

## T05: Run Scenario 6, 4-layer verification, structure checks & contract export

**Status:** Todo
**Description:** Execute Scenario 6 ("Prueba del Consultorio"), 4-layer verification (`specialty-clinical-domains.md` §8.2), all structure tests, `export_contracts.py --check`, and `git diff --check`.
**Acceptance criteria:**
- [ ] Scenario 6 and all unit + structure tests pass with 0 failures.
- [ ] `export_contracts.py --check` passes cleanly.
**Verification:**
- [ ] `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] `uv run python scripts/export_contracts.py --check`
**Dependencies:** T04
**Files likely touched:** `tests/`, `contracts/api-v1/`
**Estimated scope:** M

---

## C03: Final Fase 4 API Acceptance Review

**Status:** Todo
**Description:** Present complete Fase 4 API verification evidence and exported contract for user acceptance before Fase 4 Desktop.
**Verification:**
- [ ] User accepts `C03`.
**Dependencies:** T05
