# P-20261213-02-dentistry-module-api: Task Checklist

**Plan:** [plan.md](plan.md)
**Plan status:** Draft
**Last updated:** 2026-12-13

---

## T01: Formalize `D37`–`D40`, database schema, and API v1 contracts for Fase 3

**Status:** Todo
**Description:** Document decisions `D37`–`D40` in `docs/decisions.md`, physical tables/columns in `docs/database-schema.md`, and HTTP/batch/sync contracts in `docs/api-v1.md` covering `3A` (3-layer odontogram), `3B` (6-point periodontogram), `3C` (5 biological phases, `Plan A/B/C` without billing, provisionals), and `3D` (session technical notes, dental lab, typed imaging, `CON` informed consents, and systemic cross-check).
**Acceptance criteria:**
- [ ] `D37`–`D40` explicitly resolve `preexisting` immutability, `specialties` periodontogram ownership, `care_plans` billing isolation, and `CON` consent privacy.
- [ ] `docs/database-schema.md` and `docs/api-v1.md` define typed schemas without free-form JSON or financial fields.
**Verification:**
- [ ] Focused check: review `docs/decisions.md`, `docs/database-schema.md`, and `docs/api-v1.md` consistency
- [ ] Broader check: `git diff --check`
**Dependencies:** None (plan approval required)
**Files likely touched:**
- `docs/decisions.md`
- `docs/database-schema.md`
- `docs/api-v1.md`
**Estimated scope:** M

---

## C01: Review `D37`–`D40`, Physical Schema, and HTTP Contracts

**Status:** Todo
**Description:** Stop for user acceptance of `D37`–`D40` and planned migrations/endpoints before writing code.
**Verification:**
- [ ] User accepts `C01`.
**Dependencies:** T01

---

## T02: Implement `3A` 3-layer odontogram and mixed dentition in `specialties`

**Status:** Todo
**Description:** Add Alembic migration and extend `src/api/specialties/odontogram` with `layer` (`preexisting` | `active_finding` | `performed_treatment`), expanded dental findings/treatments/surfaces, immutability enforcement for `preexisting`, simultaneous mixed dentition (`11–48` + `51–85`), and `sync` projection.
**Acceptance criteria:**
- [ ] `preexisting` records reject mutation after creation (only `entered-in-error` invalidation allowed).
- [ ] FDI validation accepts mixed dentition (`11–48`, `51–85`) and rejects invalid numbers (`56–89`, etc.).
**Verification:**
- [ ] Focused tests: `specialties` odontogram unit + integration tests
- [ ] Broader check: structure checks and `sync` contract tests
**Dependencies:** C01
**Files likely touched:**
- `migrations/versions/`
- `src/api/specialties/`
- `src/api/sync/`
**Estimated scope:** M

---

## T03: Implement `3B` typed 6-point periodontogram in `specialties`

**Status:** Todo
**Description:** Add Alembic migration and dedicated typed periodontogram module in `specialties` (6 sites per tooth `MB/B/DB/ML/L/DL`, probing depth, gingival margin/recession allowing negative coronal values, deterministic `NIC = probing + recession`, `BOP` & `% BOP`, suppuration, mobility I–III, furcation, longitudinal comparison, HTTP endpoints, batch actions, and `sync`).
**Acceptance criteria:**
- [ ] `NIC` calculation handles negative gingival margin/coronal overgrowth accurately.
- [ ] No free-form JSON or `specialty_templates` misuse; all fields strictly typed.
**Verification:**
- [ ] Focused tests: periodontogram domain/oracle (`NIC`/`BOP`) and HTTP/sync tests
- [ ] Broader check: structure checks for `specialties`
**Dependencies:** C01
**Files likely touched:**
- `migrations/versions/`
- `src/api/specialties/`
- `src/api/sync/`
**Estimated scope:** M

---

## C02: Review `3A` (Odontogram) and `3B` (Periodontogram)

**Status:** Todo
**Description:** Present `3A`–`3B` tests, `NIC`/`BOP` oracle parity, and contract changes for user acceptance before Phase 3.
**Verification:**
- [ ] User accepts `C02`.
**Dependencies:** T02, T03

---

## T04: Implement `3C` 5 biological phases, `Plan A/B/C`, and provisionals in `care_plans`

**Status:** Todo
**Description:** Add Alembic migration and extend `src/api/care_plans` with biological phase (`1_urgency`..`5_maintenance`), alternative group metadata (`Plan A / B / C` chosen vs. discarded) strictly free of pricing/billing fields, provisional lifecycle tracking (`provisional_due_date`), and `sync` projection.
**Acceptance criteria:**
- [ ] `care_plans` rejects any financial/pricing field and tracks overdue provisionals accurately.
**Verification:**
- [ ] Focused tests: `care_plans` unit and `sync` projection tests
- [ ] Broader check: structure checks for `care_plans`
**Dependencies:** C02
**Files likely touched:**
- `migrations/versions/`
- `src/api/care_plans/`
- `src/api/sync/`
**Estimated scope:** M

---

## T05: Implement `3D` part 1 — Session technical evolution and dental lab tracking

**Status:** Todo
**Description:** Add Alembic migration and typed domain/DAO/use-cases/HTTP/batch/`sync` for dental session technical notes (anesthesia/carpules, isolation, branch-specific operative/endodontic/surgical/rehab fields, post-op instructions) and external dental lab orders (stages, specs, promised date).
**Acceptance criteria:**
- [ ] Dental technical notes and lab orders stay isolated from `appointment_histories` and public Hub routes.
**Verification:**
- [ ] Focused tests: dental session & lab unit/API/sync tests
- [ ] Broader check: structure checks
**Dependencies:** T04
**Files likely touched:**
- `migrations/versions/`
- `src/api/specialties/`
- `src/api/sync/`
**Estimated scope:** L

---

## T06: Implement `3D` part 2 — Typed dental imaging, `CON` consents, and systemic cross-check

**Status:** Todo
**Description:** Extend `diagnostic_results` with typed dental imaging metadata (`imaging_modality`, `teeth_fdi`) preserving S3 private attachments; extend `clinical_documents` with `document_type="informed_consent"` (`CON` sequence, private PDF, never Hub); and implement pure non-blocking dental systemic cross-check evaluator (anticoagulants, bisphosphonates, penicillin/latex/anesthetic allergies, pregnancy, hypertension, diabetes, ketorolac 3–5d ceiling).
**Acceptance criteria:**
- [ ] Consents (`CON`) never appear on public Patient Hub routes; systemic cross-check warns without automated diagnosis or blocking.
**Verification:**
- [ ] Focused tests: `diagnostic_results`, `clinical_documents` (`CON`), and systemic cross-check tests
- [ ] Broader check: structure checks
**Dependencies:** T05
**Files likely touched:**
- `migrations/versions/`
- `src/api/diagnostic_results/`
- `src/api/clinical_documents/`
- `src/api/specialties/`
**Estimated scope:** L

---

## T07: Run 4-layer verification, isolation checks, PostgreSQL tests, and `export_contracts.py --check`

**Status:** Todo
**Description:** Execute 4-layer test suite (`specialty-clinical-domains.md` §8.2), verify zero Hub/administrative search leakage, run structure checks and isolated PostgreSQL tests (where available), and regenerate/verify `contracts/api-v1/`.
**Acceptance criteria:**
- [ ] All structure checks, suite tests, and `export_contracts.py --check` pass cleanly.
**Verification:**
- [ ] Focused checks: `export_contracts.py --check` and full pytest suite
- [ ] Broader check: `git diff --check`
**Dependencies:** T06
**Files likely touched:**
- `tests/`
- `contracts/api-v1/`
**Estimated scope:** M

---

## C03: Final Fase 3 API Acceptance and Contract Delivery

**Status:** Todo
**Description:** Deliver verified Fase 3 API evidence and official `api-v1` contract export for user acceptance prior to Desktop Fase 3.
**Verification:**
- [ ] User accepts `C03`.
**Dependencies:** T07
