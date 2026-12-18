# P-20261213-02-dentistry-module-api: Task Checklist

**Plan:** [plan.md](plan.md)
**Plan status:** Completed
**Last updated:** 2026-12-14

---

## T01: Formalize `D37`–`D40`, database schema, and API v1 contracts for Fase 3

**Status:** Done
**Description:** Document decisions `D37`–`D40` in `docs/decisions.md`, physical tables/columns in `docs/database-schema.md`, and HTTP/batch/sync contracts in `docs/api-v1.md` covering `3A` (3-layer odontogram), `3B` (6-point periodontogram), `3C` (5 biological phases, `Plan A/B/C` without billing, provisionals), and `3D` (session technical notes, dental lab, typed imaging, `CON` informed consents, and systemic cross-check).
**Acceptance criteria:**
- [x] `D37`–`D40` explicitly resolve `preexisting` immutability, `specialties` periodontogram ownership, `care_plans` billing isolation, and `CON` consent privacy.
- [x] `docs/database-schema.md` and `docs/api-v1.md` define typed schemas without free-form JSON or financial fields.
**Verification:**
- [x] Focused check: review `docs/decisions.md`, `docs/database-schema.md`, and `docs/api-v1.md` consistency (`D37`–`D40`, §24, §19)
- [x] Broader check: `git -C c:\Users\Pedro\Documents\GitHub\nightingale-api diff --check` (0)
**Dependencies:** None (plan approval required)
**Files likely touched:**
- `docs/decisions.md`
- `docs/database-schema.md`
- `docs/api-v1.md`
**Estimated scope:** M

---

## C01: Review `D37`–`D40`, Physical Schema, and HTTP Contracts

**Status:** Done
**Description:** Stop for user approval of `D37`–`D40` and planned migrations/endpoints before writing code.
**Verification:**
- [x] User accepts `C01`. (Aceptado el 2026-12-14.)
**Dependencies:** T01

---

## T02: Implement `3A` 3-layer odontogram and mixed dentition in `specialties`

**Status:** Done
**Description:** Add Alembic migration and extend `src/api/specialties/odontogram` with `layer` (`preexisting` | `active_finding` | `performed_treatment`), expanded dental findings/treatments/surfaces, immutability enforcement for `preexisting`, simultaneous mixed dentition (`11–48` + `51–85`), and `sync` projection.
**Acceptance criteria:**
- [x] `preexisting` records reject mutation after creation (only `entered-in-error` invalidation allowed).
- [x] FDI validation accepts mixed dentition (`11–48`, `51–85`) and rejects invalid numbers (`56–89`, etc.).
**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_dental_odontogram_3a.py tests/test_dental_periodontogram_3b.py tests/test_specialty_persistence.py tests/test_specialty_templates.py -v` (**24/24 ok**)
- [x] Broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (**105/105 ok**) and `git diff --check` (**0**)
**Dependencies:** C01
**Files likely touched:**
- `migrations/versions/`
- `src/api/specialties/`
- `src/api/sync/`
**Estimated scope:** M

---

## T03: Implement `3B` typed 6-point periodontogram in `specialties`

**Status:** Done
**Description:** Add Alembic migration and dedicated typed periodontogram module in `specialties` (6 sites per tooth `MB/B/DB/ML/L/DL`, probing depth, gingival margin/recession allowing negative coronal values, deterministic `NIC = probing + recession`, `BOP` & `% BOP`, suppuration, mobility I–III, furcation, longitudinal comparison, HTTP endpoints, batch actions, and `sync`).
**Acceptance criteria:**
- [x] `NIC` calculation handles negative gingival margin/coronal overgrowth accurately.
- [x] No free-form JSON or `specialty_templates` misuse; all fields strictly typed.
**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_dental_odontogram_3a.py tests/test_dental_periodontogram_3b.py tests/test_specialty_persistence.py tests/test_specialty_templates.py -v` (**24/24 ok**)
- [x] Broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (**105/105 ok**) and `git diff --check` (**0**)
**Dependencies:** C01
**Files likely touched:**
- `migrations/versions/`
- `src/api/specialties/`
- `src/api/sync/`
**Estimated scope:** M

---

## C02: Review `3A` (Odontogram) and `3B` (Periodontogram)

**Status:** Done
**Description:** Present `3A`–`3B` tests, `NIC`/`BOP` oracle parity, and contract changes for user acceptance before Phase 3.
**Verification:**
- [x] User accepts `C02`. (Aceptado el 2026-12-14.)
**Dependencies:** T02, T03

---

## T04: Implement `3C` 5 biological phases, `Plan A/B/C`, and provisionals in `care_plans`

**Status:** Done
**Description:** Add Alembic migration and extend `src/api/care_plans` with biological phase (`1_urgency`..`5_maintenance`), alternative group metadata (`Plan A / B / C` chosen vs. discarded) strictly free of pricing/billing fields, provisional lifecycle tracking (`provisional_due_date`), and `sync` projection.
**Acceptance criteria:**
- [x] `care_plans` rejects any financial/pricing field and tracks overdue provisionals accurately.
**Verification:**
- [x] Focused tests: `tests/test_dental_care_plans_3c.py` (5/5 ok) + `tests/test_care_plans.py` (7/7 ok)
- [x] Broader check: `test_*structure*.py` (105/105 ok)
**Dependencies:** C02
**Files likely touched:**
- `migrations/versions/20261213_06_care_plans_dental_phases.py`
- `src/api/care_plans/`
**Estimated scope:** M

---

## T05: Implement `3D` part 1 — Session technical evolution and dental lab tracking

**Status:** Done
**Description:** Add Alembic migration and typed domain/DAO/use-cases/HTTP/batch/`sync` for dental session technical notes (anesthesia/carpules, isolation, branch-specific operative/endodontic/surgical/rehab fields, post-op instructions) and external dental lab orders (stages, specs, promised date).
**Acceptance criteria:**
- [x] Dental technical notes and lab orders stay isolated from `appointment_histories` and public Hub routes.
**Verification:**
- [x] Focused tests: `tests/test_dental_sessions_and_lab_3d.py` (4/4 ok)
- [x] Broader check: `test_*structure*.py` (105/105 ok)
**Dependencies:** T04
**Files likely touched:**
- `migrations/versions/20261213_07_dental_sessions_and_lab_orders.py`
- `src/api/specialties/`
- `src/api/sync/`
**Estimated scope:** L

---

## T06: Implement `3D` part 2 — Typed dental imaging, `CON` consents, and systemic cross-check

**Status:** Done
**Description:** Extend `diagnostic_results` with typed dental imaging metadata (`imaging_modality`, `teeth_fdi`) preserving S3 private attachments; extend `clinical_documents` with `document_type="informed_consent"` (`CON` sequence, private PDF, never Hub); and implement pure non-blocking dental systemic cross-check evaluator (anticoagulants, bisphosphonates, penicillin/latex/anesthetic allergies, pregnancy, hypertension, diabetes, ketorolac 3–5d ceiling).
**Acceptance criteria:**
- [x] Consents (`CON`) never appear on public Patient Hub routes; systemic cross-check warns without automated diagnosis or blocking.
**Verification:**
- [x] Focused tests: `tests/test_dental_imaging_consents_crosscheck_3d.py` (5/5 ok), `tests/test_diagnostic_results.py` (5/5 ok), `tests/test_clinical_documents_domain.py` (5/5 ok), `tests/test_clinical_document_offline.py` (3/3 ok)
- [x] Broader check: `test_*structure*.py` (105/105 ok)
**Dependencies:** T05
**Files likely touched:**
- `migrations/versions/20261213_08_dental_imaging_and_consents.py`
- `src/api/diagnostic_results/`
- `src/api/clinical_documents/`
- `src/api/clinical_records/`
- `src/api/medications/`
- `src/api/specialties/`
**Estimated scope:** L

---

## T07: Run 4-layer verification, isolation checks, PostgreSQL tests, and `export_contracts.py --check`

**Status:** Done
**Description:** Execute 4-layer test suite (`specialty-clinical-domains.md` §8.2), verify zero Hub/administrative search leakage, run structure checks and isolated PostgreSQL tests (where available), and regenerate/verify `contracts/api-v1/`.
**Acceptance criteria:**
- [x] All structure checks, suite tests, and `export_contracts.py --check` passed cleanly at initial close (live PostgreSQL was skipped then as environment limit and verified later on 2026-12-18 via `tests/test_specialty_live_postgres.py`).
**Verification:**
- [x] Focused checks: 58/58 unit/regression tests ok; 105/105 `test_*structure*.py` ok; `export_contracts.py --check` ok (`185 paths, 367 HTTP schemas, 139 batch actions`)
- [x] Live PostgreSQL check: `uv run python -m unittest tests/test_specialty_live_postgres.py -v` (`4/4 ok` contra PostgreSQL 18.7 vivo en `127.0.0.1:55432` el 2026-12-18: inmutabilidad de capa `preexisting` vía trigger SQL, dentición mixta FDI, periodontograma de 6 puntos, fases/alternativas `Plan A/B/C` con unicidad parcial, evolución técnica/laboratorio, imagenología tipada y consentimientos `CON` sin QR público)
- [x] Broader check: `git diff --check` exit 0
**Dependencies:** T06
**Files likely touched:**
- `tests/`
- `contracts/api-v1/`
**Estimated scope:** M

---

## C03: Final Fase 3 API Acceptance and Contract Delivery

**Status:** Done
**Description:** Deliver verified Fase 3 API evidence and official `api-v1` contract export for user acceptance prior to Desktop Fase 3.
**Verification:**
- [x] User accepts `C03` *(Accepted 2026-12-14).*
**Dependencies:** T07
