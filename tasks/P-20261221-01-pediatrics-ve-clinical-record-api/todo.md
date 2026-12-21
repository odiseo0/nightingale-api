# Task List: P-20261221-01-pediatrics-ve-clinical-record-api

**Plan:** [plan.md](plan.md)
**Plan status:** Completed
**Updated:** 2026-12-21

**Hard prerequisite:** `C01` aprobado el 2026-12-21 (`D48`–`D52` y las 5 preguntas abiertas confirmadas).

---

## T01: Formalize decisions `D48`–`D52`, schemas, and Fenton license gate

**Status:** Done

**Description:** Record proposed Venezuelan normative decisions `D48`–`D52` in `docs/decisions.md` (including explicit orthogonality of `encounter_kind` vs. `is_adolescent_confidential`, separated `polio`/`dtap_hib` in `ve_pai_svpp`, rolling-12m Influenza, Fenton PMA `22–50w` scope, and `owner`-audience `sync` `remove` redaction for LOPNNA confidentiality) and document all physical tables, `CHECK` constraints, HTTP routes, batch actions, and `sync` projections in `docs/database-schema.md` (§27) and `docs/api-v1.md` (§22). Verify UCalgary Fenton redistribution terms (`CC BY-NC-ND` / Innovate Calgary).

**Acceptance criteria:**
- [x] `D48`–`D52` resolve all 13 audit clarifications (Day-0 rule, LOPNNA `<18` guardian rule, nullable offline `HC-000001` `medical_record_number`, `VAC` actor/QR rules, `40–60` pt sampled bands, `owner` audience + `remove` event in `sync`).
- [x] `docs/database-schema.md` §27 and `docs/api-v1.md` §22 preserve hexagonal ownership, `page`/`shows` pagination, the 12 published clinical permissions (`encounters` reused for new pediatric typed tables), and strict `vademecum`/`billing`/Hub isolation.
- [x] Fenton `CC BY-NC-ND` / Innovate Calgary commercial licensing finding documented alongside INTERGROWTH-21st Preterm fallback for review at `C01`.

**Verification:**
- [x] Focused tests: `git diff --check` (0)
- [x] Build or broader check: reconciled against `docs/decisions.md`, `docs/database-schema.md` §27, and `docs/api-v1.md` §22 (zero runtime code touched)
- [ ] Manual check: user reviews `D48`–`D52`, license finding, and proposed schemas/routes at `C01`

**Dependencies:** None

**Files likely touched:**
- `docs/decisions.md`
- `docs/database-schema.md`
- `docs/api-v1.md`

**Estimated scope:** M

---

## C01: Review `D48`–`D52`, physical schema, license gate, and HTTP contracts

**Status:** Done

**Description:** User approved `D48`–`D52`, all 5 open questions, Alembic migrations, and HTTP/batch/sync contracts before writing migrations or Python code:
- **`D48`:** `HC-000001` monotonic per account (no annual reset, offline-nullable + deterministic backfill) + LOPNNA `<18` always requires active responsible legal guardian even with `own_document` + own phone.
- **`D49`:** Day 0 opt-in (`analytics` reads exclusively `measurements`) + `pediatric_physical_exams` optional `encounter_id` with max 1 active exam per `encounter_id` and default `not_examined`.
- **`D50`:** `VAC-YYYY-000001` includes minimal non-PHI QR (`QrVerificationResponse`, like `REC`/`ORD`/`GUI`), strictly excluded from `patient_document_grants`, Patient Hub, and WhatsApp.
- **`D51`:** Adopt **INTERGROWTH-21st Preterm** (open alternative verified with SHA-256) instead of commercially restricted Fenton `CC BY-NC-ND`.
- **`D52`:** `owner` audience + `remove` event in `sync` on `false -> true` confidentiality transition + LOPNNA barriers.

**Verification:**
- [x] `D48`–`D52` accepted or adjusted in `docs/decisions.md`
- [x] Proposed migrations, routes, and Fenton license status reviewed (**INTERGROWTH-21st Preterm** selected)
- [x] User review is complete

**Dependencies:** T01

---

## T02: Implement VE identification, `home_address`, and nullable/backfilled `medical_record_number`

**Status:** Done

**Description:** Add Alembic migration (chained on actual `alembic head`) and extend `patients` + `sync` with `school_id` (Cédula Escolar) and `birth_certificate` (Partida/Certificado de Nacimiento) on `PatientIdentifier`, plus optional `home_address` and server-assigned monotonic `medical_record_number` on `account_patients` (nullable until server acceptance for offline `RegisterPatient`, with deterministic backfill ordered by `(created_at, patient_id)` per `account_id`). Also update the deferred trigger function `nightingale.check_patient_completeness()` (`20261026_05_patient_completeness.py`) to require `responsible = true` whenever `minor = true` (`<18` years, even with `own_document` + own phone).

**Acceptance criteria:**
- [x] Existing `national_id`/`passport` records and `identification_basis` remain backward-compatible; `school_id` and `birth_certificate` pass domain and SQL `CHECK` validation.
- [x] `medical_record_number` assigns monotonically per account inside `transaction(db)` without duplicates under concurrency and backfills existing rows cleanly.
- [x] Snapshot, delta, and `sync` projections expose `home_address` and `medical_record_number` strictly in authenticated reads (never public Hub).

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_patients.py tests/test_booking_draft_patients.py tests/test_downloads.py` (35 tests OK)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests OK); `uv run alembic heads` (`20261221_01 (head)`); `git diff --check` (0)
- [x] Manual check: confirmed `PatientProfileResponse` and `PatientIdentifierResponse` JSON camelCase output (`homeAddress`, `medicalRecordNumber`, `school_id`, `birth_certificate`) and offline-nullable `medicalRecordNumber`; live PostgreSQL probe pending when DB is available

**Dependencies:** C01

**Files likely touched:**
- `migrations/versions/<new>_patients_ve_legal_fields.py`
- `src/api/patients/domain/patients.py`
- `src/api/patients/repository/models.py`
- `src/api/patients/repository/dao.py`
- `src/api/sync/domain/downloads.py`

**Estimated scope:** M

---

## T03: Extend perinatal profile, pediatric `AntecedentCategory`, allergy severity, and declared medication category

**Status:** Done

**Description:** Add Alembic migration and extend `clinical_records` (`clinical.py`, `antecedents.py`, `allergies.py`) and `medications` with optional full perinatal baseline fields (`delivery_mode`, `apgar_1min`, `apgar_5min`, `birth_length_cm`, `birth_head_circumference_cm`, `blood_type_rh`, prenatal visits/complications, NICU stay, neonatal jaundice), pediatric antecedent categories (`perinatal`, `feeding_nutrition`, `social_biopsychosocial`, `gyneco_obstetric`), allergy `reaction_severity`, and declared medication `medication_category`.

**Acceptance criteria:**
- [x] Existing records remain valid with all new fields optional/backward-compatible; check and update any pre-existing test fixtures that complete a `<18` patient under `own_document` + own phone without a responsible legal guardian now that `check_patient_completeness()` enforces LOPNNA `<18`. (No pre-existing unit fixtures failed; live Postgres suites deferred until DB probe.)
- [x] Domain validators enforce physiological bounds (Apgar `0..10`, birth length `20..70 cm`, birth HC `15..55 cm`, non-negative NICU days).
- [x] Immutable history tables and `sync` projections preserve all new fields.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_clinical_profile.py tests/test_antecedents.py tests/test_allergies.py tests/test_declared_medications.py tests/test_medication_persistence.py tests/test_downloads.py` (41 tests OK)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests OK); `uv run alembic heads` (`20261221_02 (head)`); `git diff --check` (0)
- [x] Manual check: verified explicit `alias="apgar1min"` / `alias="apgar5min"` (avoiding `to_camel` -> `apgar1Min`), out-of-range `ValidationError` rejections, and null omission/preservation on legacy rows

**Dependencies:** C01

**Files likely touched:**
- `migrations/versions/<new>_pediatric_perinatal_and_history_fields.py`
- `src/api/clinical_records/domain/clinical.py`
- `src/api/clinical_records/domain/antecedents.py`
- `src/api/clinical_records/domain/allergies.py`
- `src/api/medications/domain/medications.py`

**Estimated scope:** M

---

## T04: Extend `encounters` (dual orthogonal kind, informant, ICE/SOCRATES) and `pediatric_development`

**Status:** Done

**Description:** Add Alembic migration and extend `encounters` with `encounter_kind: Literal["general", "well_child", "morbidity"] = "general"` (strictly orthogonal to confidentiality), `informant_contact_id` (same-account FK to `contact_people`), and optional ICE/SOCRATES fields; extend `pediatric_development` with `"rop_screening"` and `"headsss"` in `ScreeningInstrumentCode` plus optional age-milestone checklist and executive-function notes (`0–9y`).

**Acceptance criteria:**
- [x] `informant_contact_id` enforces same-account ownership and rejects cross-account references.
- [x] `encounter_kind` excludes `"adolescent_confidential"` and defaults to `"general"` for existing records.
- [x] `rop_screening` and `headsss` validate cleanly under permission `encounters`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_encounters.py tests/test_pediatric_development_domain.py tests/test_pediatric_development_api.py tests/test_downloads.py` (33 tests OK)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests OK); `uv run alembic heads` (`20261221_03 (head)`); `git diff --check` (0)
- [x] Manual check: confirmed cross-account `informant_contact_id` returns `AccountObjectNotFound`, legacy `encounter_kind=None` defaults to `general`, and milestone disjointness is enforced on create and partial update

**Dependencies:** C01

**Files likely touched:**
- `migrations/versions/<new>_pediatric_encounters_and_screenings.py`
- `src/api/encounters/domain/encounters.py`
- `src/api/encounters/infrastructure/encounters_api.py`
- `src/api/clinical_records/domain/pediatric_development.py`
- `src/api/clinical_records/infrastructure/pediatric_api.py`

**Estimated scope:** M

---

## T05: Implement dedicated typed `pediatric_physical_exams` table, DAO, API, and `sync`

**Status:** Done

**Description:** Add Alembic migration and create dedicated typed `pediatric_physical_exams` table + append-only history under permission `encounters` (no free JSON in `specialty_templates`), with explicit `not_examined` default per `R17`/`O13` covering general inspection, skin, head/fontanelle/ORL, cardiopulmonary, abdomen, genitourinary/anorectal, musculoskeletal/Ortolani-Barlow, neurological/meningeal, and `0–2m` primitive reflexes (rooting, sucking, Moro, palmar grasp). `encounter_id` is optional with partial unique index (`WHERE encounter_id IS NOT NULL AND record_status = 'valid'`).

**Acceptance criteria:**
- [x] Every exam field defaults to `not_examined` and never auto-fills normal values.
- [x] Partial unique index enforces at most 1 active physical exam per `encounter_id` while allowing standalone exams.
- [x] HTTP, batch operations, history, and `sync` projections pass hexagonal structure checks.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_accounts.py tests/test_pediatric_development_domain.py tests/test_pediatric_development_api.py tests/test_downloads.py tests/test_patients.py tests/test_booking_draft_patients.py tests/test_clinical_profile.py tests/test_antecedents.py tests/test_allergies.py tests/test_declared_medications.py tests/test_medication_persistence.py tests/test_encounters.py` (87 tests OK)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests OK); `uv run alembic heads` (`20261221_04 (head)`); `git diff --check` (0)
- [x] Manual check: confirmed `not_examined` serialization, note-forbidden-when-`not_examined` validation (on create and partial update), and rejection of duplicate active exam on the same `encounter_id`

**Dependencies:** T04

**Files likely touched:**
- `migrations/versions/<new>_pediatric_physical_exams.py`
- `src/api/clinical_records/domain/pediatric_physical_exam.py`
- `src/api/clinical_records/repository/pediatric_dao.py`
- `src/api/clinical_records/application/pediatric_cases.py`
- `src/api/clinical_records/infrastructure/pediatric_api.py`

**Estimated scope:** M

---

## C02: Review `D48`–`D49` migrations, unit tests, and `sync` projections

**Status:** Done

**Description:** Stop for user review of Phase 2 (`D48`–`D49`) schema, backward compatibility, cross-account informant constraints, `pediatric_physical_exams` partial uniqueness, and `sync` payloads.

**Verification:**
- [x] Focused and structure tests pass (81 non-Postgres modules: 469/469 OK; structure: 110/110 OK; OpenAPI: 219 operationIds, 0 duplicates)
- [x] Alembic head is clean and linear (`20261221_04 (head)`)
- [x] User review is complete (`2026-12-21`)

**Dependencies:** T02, T03, T04, T05

---

## T06: Implement `ve_pai_svpp` immunization profile with separated `polio`/`dtap_hib` and rolling-12m Influenza

**Status:** Done

**Description:** Extend `src/api/clinical_records/domain/immunization_rules.py` and its use case/API with `schedule_profile: Literal["ve_pai_svpp", "cdc_cdsi"]` (default `ve_pai_svpp` for `VE` accounts). Separate **`polio`** (IPV/OPV, 5 doses) and **`dtap_hib`** (Pentavalente 2/4/6m + DPT 18m + 4–6a = 5 doses) as distinct antigen series (Pentavalente -> `("dtap_hib", "hepb")`, Hexavalente -> `("dtap_hib", "hepb", "polio")`), add `meningococcal` (SVPP), tag each series `program_tier` (`pai_mpps | svpp_complementary | standard`), and evaluate **Influenza** on a rolling 12-month window (`<9y` first time = 2 doses spaced `>=28d`, then 1 annually).

**Acceptance criteria:**
- [x] Recording Pentavalente alone never marks `polio` complete; Hexavalente satisfies `dtap_hib`, `hepb`, and `polio`.
- [x] Influenza reports due again when the latest valid dose is `>365` days old and requires 2 initial doses spaced `>=28d` in `<9y`.
- [x] Catch-up without restart, `>=28d` live-vaccine spacing, rotavirus windows, and existing `cdc_cdsi` tests pass unchanged.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_pediatric_immunization_rules.py tests/test_immunizations.py -v` (18/18 OK)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 OK); OpenAPI `schedule-evaluation` exposes `scheduleProfile` with 219 unique `operationId`s and 0 warnings; `git diff --check` (0)
- [x] Manual check: verified `pai_mpps` vs `svpp_complementary` tags, `ve-pai-svpp-2026` version, VE account default + override, and rolling-12m Influenza transitions

**Dependencies:** C02

**Files likely touched:**
- `src/api/clinical_records/domain/immunization_rules.py`
- `src/api/clinical_records/application/immunizations_cases.py`
- `src/api/clinical_records/infrastructure/immunizations_api.py`
- `tests/test_pediatric_immunization_rules.py`

**Estimated scope:** M

---

## T07: Add `vaccination_certificate` (`VAC-YYYY-000001`) PDF and `dose_basis_mode` in `clinical_documents`

**Status:** Done

**Description:** Extend `clinical_documents` with `document_type = "vaccination_certificate"` (sequential `VAC-YYYY-000001`, columns `schedule_profile`, `guardian_snapshot_json`, `vaccination_snapshot_json` with check constraints, `CreateVaccinationCertificateDraftPayload` / `UpdateVaccinationCertificateDraftPayload` with `schedule_profile`, `general_instructions`, optional `appointment_id`/`encounter_id`, immutable snapshot frozen on emit with valid doses + `vaccination_summary` + responsible legal guardian snapshot when minor, private Letter PDF template under `application/vaccination_certificate_templates.py`, default minimal non-PHI QR per `D50`/`C01`, strictly excluded from `patient_document_grants`/Hub/WhatsApp, only active professional emits/supersedes/voids) and add optional `dose_basis_mode: Literal["per_day", "per_dose"] = "per_day"` on `PrescriptionItem`.

**Acceptance criteria:**
- [x] `VAC` documents render valid doses (with lot/expiration/date/source), exclude `entered-in-error` doses and confidential adolescent records, and reject `patient_document_grants`.
- [x] Only active professional (`owner`) can emit/supersede/void `VAC`; assistants with `clinicalDocumentsDraft` can draft only.
- [x] `PrescriptionItem.dose_basis_mode` defaults to `"per_day"` for backward compatibility; `vademecum` remains unimported.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_accounts.py tests/test_clinical_documents_domain.py tests/test_clinical_documents_http.py tests/test_clinical_documents_pediatrics.py tests/test_clinical_document_offline.py tests/test_clinical_document_sync.py tests/test_document_rendering.py tests/test_document_verification.py tests/test_document_artifacts.py tests/test_downloads.py` (49 tests, OK, 1 pre-existing skip)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 OK); `uv run alembic heads` (`20261221_05 (head)`); OpenAPI 219 `operationId`s, 0 duplicates, 0 warnings
- [x] Manual check: verified generated `VAC` PDF bytes (`%PDF-`), `VAC-2026-000001` number, `VACCINATION_CERTIFICATE_HUB_FORBIDDEN` grant rejection, minimal non-PHI QR response, and zero `vademecum` imports across `src/api/clinical_documents/`

**Dependencies:** T06

**Files likely touched:**
- `migrations/versions/<new>_clinical_documents_vac_and_dose_mode.py`
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/domain/prescriptions.py`
- `src/api/clinical_documents/application/vaccination_certificate_templates.py`
- `src/api/clinical_documents/application/artifact_cases.py`

**Estimated scope:** M

---

## T08: Extend `MeasurementKind` across all 3 coupled domains and add `<3y` BP/MAP + hypotension thresholds

**Status:** Done

**Description:** Add Alembic migration and extend `MeasurementKind` in **all 3 coupled domains** (`clinical_records/domain/measurements.py`, `analytics/domain/series.py`, `care_plans/domain/plans.py`) plus SQL `CHECK` constraints with `mid_upper_arm_circumference` (`cm`), `abdominal_circumference` (`cm`), `thoracic_circumference` (`cm`), and `anterior_fontanelle` (`cm`). Extend `analytics/domain/pediatric_vitals.py` with orientative non-blocking neonatal/`<3y` BP/MAP ranges and OMS/OPS hypotension SBP thresholds.

**Acceptance criteria:**
- [x] All 4 new `MeasurementKind` values pass validation across `clinical_records`, `analytics/series`, `care_plans`, and SQL `CHECK` constraints without breaking the 9 existing kinds.
- [x] `<3y` BP/MAP and hypotension SBP outputs are strictly informational/non-blocking (`severity="info"`).
- [x] Existing `AAP 2017` (`3–17y`) evaluations remain unchanged.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_measurements tests.test_clinical_series tests.test_care_plans tests.test_pediatric_vitals tests.test_audit_fixes -v` (45/45 OK)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 OK); `uv run alembic heads` (`20261221_06 (head)`); OpenAPI 219 `operationId`s, 0 duplicates, 0 warnings
- [x] Manual check: confirmed all 3 coupled domains and OpenAPI `MeasurementKind` enum expose the 13 kinds consistently, `PediatricBpEvaluation` exposes `mapMmhg`/`referenceSource`/`hypotensionThresholdSbp`/`hypotensionSignal`/`orientativeRangeSummary`, and `read_pediatric_vitals` skips `length`/`height` queries for `<3y`

**Dependencies:** C02

**Files likely touched:**
- `migrations/versions/<new>_pediatric_complementary_measurements.py`
- `src/api/clinical_records/domain/measurements.py`
- `src/api/analytics/domain/series.py`
- `src/api/care_plans/domain/plans.py`
- `src/api/analytics/domain/pediatric_vitals.py`

**Estimated scope:** M

---

## T09: Add INTERGROWTH-21st Preterm SHA-256 dataset and sampled reference bands (`40–60` pts)

**Status:** Done

**Description:** Following `C01` selection of the open **INTERGROWTH-21st Preterm** dataset (instead of commercial Fenton `CC BY-NC-ND`), bundle SHA-256 verified preterm LMS data evaluated by **Postmenstrual Age (`pma_days = ga_days_total + age_days`)** strictly for **Peso, Longitud, and Perímetro Cefálico** (`gestational_age_weeks < 37`, automatic when `corrected_age_days < 0`). Add deterministic sampled reference curve bands (`P3`, `P15`, `P50`, `P85`, `P97` and `-3SD..+3SD` on a **40–60 point grid** matching the patient's window) to `GrowthResponse`. Authentic published INTERGROWTH-21st Preterm Postnatal range implemented: **`189..=448` PMA days (`27–64` weeks)**.

**Acceptance criteria:**
- [x] Preterm LMS manifest verifies SHA-256 on load, rejects BMI/W-L for preterm curves, and never extrapolates outside authentic published `189..=448` PMA days (`27–64` weeks, Villar et al. Lancet Glob Health 2015).
- [x] Reference bands return 40–60 deterministically sampled points (exact 50, never 1,800+ daily rows) matching verified LMS tables (`<= 0.0001`).
- [x] Existing WHO 2006/2007 oracle tests pass unchanged.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_who_growth` (18/18 OK); consolidated Phase 3 suite (18 modules: 130/130 OK, 1 pre-existing skip)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py"` (110/110 OK); `uv run alembic heads` (`20261221_06 (head)`); OpenAPI 219 `operationId`s, 0 duplicates, 0 warnings; `git diff --check` (0)
- [x] Manual check: verified manifest SHA-256 (`031ce4b6faa4e5f0af22df6e4a7e351b43b805214dd73be507f5dd097e335ef2`), Villar 2015 oracle parity (`<= 0.0001`), zero extrapolation at `188` and `449` PMA days, and OpenAPI query params `['includeReferenceBands', 'indicator', 'referenceCode']` plus `GrowthResponse.referenceBands` / `GrowthPoint.postmenstrualWeeks`

**Dependencies:** T08

**Files likely touched:**
- `src/api/analytics/domain/references.py`
- `src/api/analytics/domain/growth.py`
- `src/api/analytics/domain/data/` (verified preterm LMS + manifest)
- `tests/test_who_growth.py`

**Estimated scope:** M

---

## C03: Review `D50`–`D51` (VE Vaccines, `VAC` PDF, 4 Measurements, INTERGROWTH-21st Preterm & Bands)

**Status:** Done

**Description:** User approved `D50`–`D51`, `ve_pai_svpp`, `VAC` PDF output, 3-domain `MeasurementKind` parity, **INTERGROWTH-21st Preterm** (`C01`-selected open SHA-256 dataset), sampled bands, `<3y` BP/MAP thresholds, and full Phase 3 audit hardening (`2026-12-21`).

**Audit hardening verified (2026-12-21):**
- Fixed all 2 critical, 7 high, and 6 medium audit findings (leap-year infant `0y/365d` BP threshold, `series_for_kind` SQL `ORDER BY` + `valid` filter, `CreatePrescriptionDraft` `dose_basis_mode` legacy idempotency fingerprint, `"dTpa"` vs `"dtp"` substring collision, Influenza partial cross-year & `N/target` ratio, `synergy` `ve_pai_svpp` profile, deterministic verified minor-only `VAC` guardian, Spanish `VAC` PDF labels & 8-line dose pagination, Hub supersession defense-in-depth, `evaluate_growth_signals` reference-boundary reset, bounded `postmenstrual_weeks <= 64w`, no `+0.7 cm` offset on IG-21st, `13–17y` sex-independent AAP 2017 & `3–12y` hypotension preserved without sex/height, concurrent DBP warning, `<3y` non-misleading copy, term/mixed-series `read_growth` bands, 4yo empty `weight_for_length` `height` bands, and `docs/api-v1.md` §5 + `docs/decisions.md` `D50` sync).
- Performance & RAM measured after replacing internal Pydantic `LmsParams` dicts with compact `(float, float, float)` tuples + fast band sampling + `latest_by_kind` in `read_pediatric_vitals`: WHO load `1034.8 ms -> 392.0 ms` (`28.54 MB -> 4.61 MB`, **6.2× less RAM**), IG-21st load `83.1 ms -> 29.9 ms` (`1.52 MB -> 0.41 MB`, **3.7× less RAM**), `200× sample_bands` `13.63 ms -> 3.57 ms/call` (**3.8× faster**).
- Verified: 25 unit test modules (**203/203 OK**, 1 pre-existing skip), `test_*structure*.py` (**110/110 OK**), `alembic heads` (`20261221_06 (head)`), OpenAPI + `docs/api-v1.md` §5 exact parity (`219` ops, `0` warnings, `171` actions, `219` routes), `git diff --check` (`0`).

**Verification:**
- [x] Focused tests pass (`test_pediatric_immunization_rules`, `test_clinical_documents_*`, `test_measurements`, `test_clinical_series`, `test_care_plans`, `test_who_growth`, `test_pediatric_vitals`, `test_pediatric_dentistry_synergy_4c_e2e`, `test_operations`, `test_downloads`, `test_audit_fixes`)
- [x] Structure checks pass (`110/110 OK`)
- [x] User review is complete (`2026-12-21`)

**Dependencies:** T06, T07, T08, T09

---

## T10: Implement `pediatric_adolescent_assessments` (Tanner/HEADSSS) and orthogonal `is_adolescent_confidential`

**Status:** Done

**Description:** Add Alembic migration and implement dedicated typed `pediatric_adolescent_assessments` table/DAO/API/sync under permission `encounters` (Tanner I–V breast/genital & pubic hair, gyneco-obstetric milestones, HEADSSS summary), and add orthogonal `is_adolescent_confidential: bool = False` on `encounters` and `patient_notes` requiring `adolescent_medicine` enabled and professional actor authorization.

**Acceptance criteria:**
- [x] Tanner stages validate `1..=5` (or null), and gyneco-obstetric age fields validate realistic bounds with append-only history.
- [x] Setting `is_adolescent_confidential=True` requires `adolescent_medicine` enabled on the account and rejects unauthorized assistant actors (`403`).
- [x] `encounter_kind` remains orthogonal (`well_child` or `morbidity` can be confidential).

**Verification:**
- [x] Focused tests: `test_accounts`, `test_encounters`, `test_notes`, `test_pediatric_development_domain`, `test_pediatric_development_api` (9/9 OK), `test_operations`, `test_downloads` (61/61 OK)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py"` (110/110 OK); `uv run alembic heads` (`20261221_07 (head)`); OpenAPI + `docs/api-v1.md` §5 parity (`221` ops, `0` warnings, `174` actions); `git diff --check` (`0`)
- [x] Manual check: confirmed `SPECIALTY_MODULE_DISABLED` when `adolescent_medicine` is inactive, `AccessDenied` (`403`) for assistant writes/direct reads/history, silent list/last-visit exclusion, historical owner reads allowed when module disabled, and legacy idempotency fingerprint preservation for `CreatePatientEncounter` & `CreatePatientNote`

**Dependencies:** C03

**Files likely touched:**
- `migrations/versions/<new>_pediatric_adolescent_and_confidentiality.py`
- `src/api/clinical_records/domain/pediatric_adolescent.py`
- `src/api/encounters/domain/encounters.py`
- `src/api/clinical_records/domain/notes.py`
- `src/api/clinical_records/infrastructure/pediatric_api.py`

**Estimated scope:** M

---

## T11: Enforce LOPNNA confidentiality barriers across `sync`, `history`, PDFs, search, and Hub

**Status:** Done

**Description:** Enforce strict exclusion of `is_adolescent_confidential` encounters/notes and `pediatric_adolescent_assessments` for assistant actors and external/parent surfaces:
- Add `patient_clinical_timeline.is_confidential` (migration + projection for `clinical_encounter`, `patient_note`, and `pediatric_adolescent_assessment`; project `pediatric_physical_exam` and `pediatric_adolescent_assessment` under `source_section = 'encounters'`) and filter `is_confidential = false` for non-owners in `history_cases.py` / `PatientClinicalTimelineDAO.page`.
- Widen `projection_audiences()` in `src/api/accounts/domain/policies.py` to `("clinical_encounters", "owner")` for `clinical_encounter` and `pediatric_adolescent_assessment`, and `("clinical_notes", "owner")` for `patient_note`. Pass explicit per-item audience in `snapshot_cases.py` (pitfall: `audience=None` with `len(audiences) > 1` drops items!) and filter confidential rows out of non-owner snapshots.
- In `change_log` and `download_cases.py`, emit `remove` to assistant clinical audience (`clinical_encounters`/`clinical_notes`, suppressed for `context.owner` to avoid spurious deletes) plus `upsert` to `"owner"` when any of the 3 entities (`clinical_encounter`, `patient_note`, `pediatric_adolescent_assessment`) flips from `false` to `true`.
- Exclude unconditionally from `parent_guidance`, `vaccination_certificate`, administrative patient search, `appointment_histories`, and Patient Hub.

**Acceptance criteria:**
- [x] Assistant `sync` snapshot/delta/history responses never include confidential adolescent content or assessment payloads, and non-confidential rows remain visible in snapshots (explicit per-item audience verified).
- [x] Toggling an existing non-confidential `clinical_encounter`, `patient_note`, or `pediatric_adolescent_assessment` to confidential emits `remove` to assistant `sync` deltas (suppressed for `owner`) and `upsert` to `"owner"`.
- [x] `parent_guidance`, `VAC`, administrative search, `appointment_histories`, and Patient Hub exclude confidential adolescent records unconditionally.

**Verification:**
- [x] Focused tests: `test_pediatric_confidentiality_isolation` (9/9 OK), `test_downloads`, `test_clinical_history`, `test_encounters`, `test_notes`, `test_pediatric_development_api`, `test_pediatric_development_domain`, `test_pediatric_dentistry_synergy_4c_e2e` (9/9 OK), `test_operations`, `test_accounts` (all passing)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 OK); `uv run alembic heads` (`20261221_08 (head)`); OpenAPI (`221` ops); `git diff --check` (0)
- [x] Manual check: verified `change_log` `"owner"` audience + `remove` (`projection_json=None`) persistence and suppression of spurious `remove` for `context.owner` on `false -> true` transitions for all 3 entities; fixed `date_updated` -> `updated_at` in `20261221_08_clinical_timeline_confidentiality.py` during final review (covered by regression test)

**Dependencies:** T10

**Files likely touched:**
- `src/api/sync/application/snapshot_cases.py`
- `src/api/sync/application/download_cases.py`
- `src/api/clinical_records/application/history_cases.py`
- `src/api/clinical_documents/application/document_cases.py`
- `tests/test_pediatric_confidentiality_isolation.py`

**Estimated scope:** M

---

## T12: Integral verification, isolated PostgreSQL probe (if available), and contract export check

**Status:** Done

**Description:** Run all 20 hexagonal component structure checks, pediatric/confidentiality unit suites, isolated PostgreSQL probe if available, regenerate `contracts/api-v1/` via `scripts/export_contracts.py`, verify `--check`, and run `git diff --check`.

**Acceptance criteria:**
- [x] All structure tests and pediatric/confidentiality unit suites pass with zero regressions.
- [x] `uv run python scripts/export_contracts.py --check` passes with updated routes, schemas, and batch actions documented.
- [x] Environment limits (e.g., PostgreSQL availability) are explicitly recorded without faking results.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*pediatric*.py" -v` (**75/75 OK**); broad non-Postgres suite (42 modules: **286/286 OK**, 1 pre-existing skip)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (**110/110 OK**); `uv run python scripts/export_contracts.py --check` (**211 paths, 452 HTTP schemas, 174 batch actions**); `uv run alembic heads` (`20261221_08 (head)`); `git diff --check` (0)
- [x] Manual check: `contracts/api-v1/manifest.json` reports `211 paths, 452 schemas, 174 actions`; zero `vademecum`/`billing` imports in `clinical_records`, `encounters`, `analytics`, `clinical_documents`, `care_plans`, and `specialties`; local TCP probe `127.0.0.1:5432` returned `UNREACHABLE` (live PostgreSQL suites remain pending until a DB instance is available)

**Phase 4 audit hardening verified (2026-12-21):**
- Fixed all 12 audit findings from root: historical confidential version filtering after `true -> false` flips across encounters/notes/adolescent assessments; `projection_allowed()` requires the corresponding clinical section on dual-audience `"owner"` rows (blocking non-clinical owner cursors & zero-audit leaks); `encounter_for_record`/`valid_encounter_for_record` default `include_confidential=False` (blocking cross-module linkage/probing incl. `parent_guidance`, `VAC`, and `billing`); confidential guard moved ahead of version/status checks (eliminating version/status oracles); `context.owner` checked before `adolescent_medicine` module gate and owner allowed to correct/declassify/invalidate existing records when module disabled; `Decimal(4,2)` scale + OpenAPI nullable serialization schemas fixed; explicit CHECK names (`<=63` bytes), `ix_ped_adol_patient` (`record_status`), `ix_ped_adol_encounter`, `ix_clinical_timeline_non_conf`, removed redundant `ordering` on `Pediatric*DAO.valid_snapshot()`, UTC microsecond `sort_key` parity, streaming 500-row snapshot inserts, batched `depends_on` receipt lookup, hoisted `_ACTION_ENTITY_TYPES`, and `docs/decisions.md` / `docs/database-schema.md` / `docs/api-v1.md` synced.
- Measured speedup: `1000× projection_allowed(...)`: `8,585.5 ms -> 1.766 ms` (**~4,862× faster**, `8.6 KB` peak RAM) via `@lru_cache(maxsize=1)` + `MappingProxyType`.
- Re-verified: `test_*pediatric*.py` **84/84 OK**, `test_*structure*.py` **110/110 OK**, `test_encounters` + `test_notes` + `test_downloads` **31/31 OK**, 64 non-Postgres cross-domain modules (incl. `accounts`, `billing`, `inventory`, `subscriptions`, `vademecum`, `dental`, `clinical_documents`, `patients`, `schedule`, `sync`) **474/474 OK** (`skipped=1` pre-existing; only live-Postgres `test_billing_pricing` & `test_subscription_sync` cannot run without local PostgreSQL), `scripts/export_contracts.py --check` (**211 paths, 452 HTTP schemas, 174 batch actions**), `alembic heads` (`20261221_08 (head)`), `git diff --check` (0).
- Final independent review pass closed all 4 remaining edge cases: UUID-collision `AccessDenied` on `Create`/`Record` against confidential rows (no version oracle), uniform auth-before-version/status on `Create*` and `Update*` (`false -> true` escalation), block `true -> false` declassification of notes/adolescent assessments still linked to a confidential encounter (`INVALID_STATE_TRANSITION`), and moved `if __name__ == "__main__":` to the bottom of `tests/test_pediatric_confidentiality_isolation.py`.

**Dependencies:** T10, T11

**Files likely touched:**
- `contracts/api-v1/`
- `docs/api-v1.md`
- `tasks/P-20261221-01-pediatrics-ve-clinical-record-api/todo.md`

**Estimated scope:** S

---

## C04: Final API acceptance and contract hand-off to Desktop

**Status:** Done

**Description:** Present complete test, `sync`/LOPNNA confidentiality, and exported contract evidence for user acceptance before starting `nightingale/tasks/P-20261221-01-pediatrics-ve-clinical-record-desktop/T01`.

**Verification:**
- [x] Focused and structure tests pass (`test_*pediatric*.py` 84/84 OK, `test_*structure*.py` 110/110 OK, 64 non-Postgres modules 474/474 OK, `skipped=1` pre-existing)
- [x] `scripts/export_contracts.py --check` passes (`211 paths, 452 HTTP schemas, 174 batch actions`)
- [x] User accepts `C04` (`2026-12-21`)

**Dependencies:** T12
