# P-20261221-01-pediatrics-ve-clinical-record-api: Historia Clínica Pediátrica Integral (Normativa Venezuela — MPPS / PAI-SVPP / LOPNNA)

**Status:** Completed
**Created:** 2026-12-21
**Updated:** 2026-12-21
**Task list:** [todo.md](todo.md)

## Overview

Cerrar las brechas funcionales, clínicas, de arquitectura local-first y médico-legales identificadas al contrastar Nightingale API con la investigación de historia clínica pediátrica y el marco normativo **venezolano** (**MPPS**, **PAI Venezuela / SVPP**, **LOPNNA** y **Ley de Ejercicio de la Medicina**), sobre las bases ya completadas en [P-20261211-01-specialty-core-foundation](../P-20261211-01-specialty-core-foundation/plan.md) (`D31`–`D32`), [P-20261213-01-pediatrics-module-api](../P-20261213-01-pediatrics-module-api/plan.md) (`D33`–`D36`) y [P-20261214-01-pediatric-dentistry-synergy-api](../P-20261214-01-pediatric-dentistry-synergy-api/plan.md) (`D41`–`D43`).

Alcance principal:

1. **Identificación venezolana, regla LOPNNA y ficha legal (`D48`):** soporte para Cédula Escolar (`school_id`) y Partida/Certificado de Nacimiento (`birth_certificate`), regla explícita de representante legal para todo menor `<18` años (incluso si posee documento propio), `home_address` opcional y `medical_record_number` secuencial por cuenta (asignado por servidor, nullable en altas offline pendientes de sync, con backfill determinista).
2. **Historia perinatal completa, antecedentes pediátricos, consulta dual ortogonal y examen físico tipado (`D49`):** ampliación de `patient_clinical_profiles` (sin sintetizar puntos duplicados en `analytics`), nuevas categorías de `antecedents`, severidad de alergias, categoría de medicación declarada (`otc`/`herbal_supplement`), consulta dual (`general|well_child|morbidity` ortogonal a la confidencialidad) con `informant_contact_id` real y campos opcionales ICE/SOCRATES, tabla tipada `pediatric_physical_exams` (default explícito `not_examined`, máximo 1 examen activo por `encounter_id`), y tamizajes `rop_screening`/`headsss` + hitos/funciones ejecutivas.
3. **Esquema vacunal Venezuela PAI (MPPS) + SVPP, Certificado `VAC` y `dose_basis_mode` (`D50`):** perfil `ve_pai_svpp` con **`polio` y `dtap_hib` como series separadas**, `meningococcal` SVPP e **Influenza anual por ventana móvil de 12 meses** (2 dosis iniciales `<9` años), certificado imprimible **`VAC-YYYY-000001`** (PDF Carta privado, excluido del Hub/WhatsApp) y `dose_basis_mode` (`per_day`/`per_dose`) en `PrescriptionItem`.
4. **Neonatología Fenton (Edad Postmenstrual), bandas muestreadas, 4 mediciones y PA/PAM `<3` años (`D51`):** curvas **Fenton Preterm (`22–50` semanas de EPM / PMA, `154..=350` días)** exclusivamente para **Peso, Longitud y Perímetro Cefálico** (sujetas a verificación de licencia de redistribución UCalgary con fallback **INTERGROWTH-21st Preterm**), bandas de referencia muestreadas (`40–60` puntos), 4 mediciones complementarias en los **3 dominios acoplados** (`clinical_records`, `analytics`, `care_plans`) y PA/PAM `<3` años + umbrales de hipotensión no bloqueantes.
5. **Medicina del Adolescente y confidencialidad LOPNNA de extremo a extremo incl. `sync` (`D52`):** tabla tipada `pediatric_adolescent_assessments` (Tanner I–V, hitos gineco-obstétricos, HEADSSS) y bandera ortogonal `is_adolescent_confidential` en `encounters`/`patient_notes`, con **filtrado estricto en `sync` (snapshot, delta/downloads, `change_journal`), `history`, `parent_guidance`, `VAC`, búsqueda administrativa y Patient Hub**, incluyendo redacción/tombstone si un registro previo pasa a ser confidencial.

**Hard prerequisite:** Aceptación de `D48`–`D52` y las preguntas abiertas en `C01` antes de iniciar `T02`. No se reabren planes completados previos.

## Source of Truth

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md), [docs/patient-clinical-record.md](../../docs/patient-clinical-record.md) (`A01`–`A15`, `R01`–`R18`, `O01`–`O15`).
- [docs/decisions.md](../../docs/decisions.md) (`D01`–`D52`), [docs/database-schema.md](../../docs/database-schema.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/contracts.md](../../docs/contracts.md) y [docs/architecture.md](../../docs/architecture.md).
- Código actual verificado:
  - `src/api/patients/domain/patients.py`, `src/api/patients/domain/contacts.py`, `src/api/patients/repository/models.py`
  - `src/api/clinical_records/domain/{clinical.py,measurements.py,immunizations.py,immunization_rules.py,pediatric_development.py,allergies.py,antecedents.py,notes.py}`
  - `src/api/clinical_records/application/{immunizations_cases.py,history_cases.py,pediatric_cases.py}`
  - `src/api/clinical_records/infrastructure/{immunizations_api.py,pediatric_api.py}`
  - `src/api/encounters/domain/encounters.py`, `src/api/encounters/infrastructure/encounters_api.py`
  - `src/api/medications/domain/medications.py`
  - `src/api/analytics/domain/{series.py,growth.py,references.py,pediatric_vitals.py}`
  - `src/api/care_plans/domain/plans.py`
  - `src/api/clinical_documents/domain/{documents.py,prescriptions.py}` y `src/api/clinical_documents/application/{artifact_cases.py,document_cases.py,template_common.py}`
  - `src/api/sync/application/{snapshot_cases.py,download_cases.py}` y `src/api/sync/domain/downloads.py`

## Architecture Decisions (Proposed `D48`–`D52` for Review in `C01`)

- **`D48` · Identificación venezolana, regla LOPNNA y ficha médico-legal (`patients`):**
  - Extender `PatientIdentifier.document_type` con `"school_id"` (Cédula Escolar) y `"birth_certificate"` (Partida/Certificado de Nacimiento).
  - **Regla LOPNNA explícita:** todo paciente `<18` años requiere un representante legal activo (`is_responsible_contact = true`) para completitud pediátrica legal **incluso cuando posea `school_id`, `birth_certificate` o `national_id` (desde los 9 años)**. Se conserva `identification_basis` (`"own_document" | "minor_without_document"`) para retrocompatibilidad con `D09`.
  - Añadir en `account_patients` los campos opcionales `home_address` y `medical_record_number` (**`HC-000001`** monotónico por cuenta vía `account_medical_record_sequences` con `SELECT ... FOR UPDATE`, **nullable mientras un `RegisterPatient` offline siga pendiente de sincronizar**, con backfill determinista ordenado por `(created_at, patient_id)` por `account_id` en la migración). Ambos son estrictamente administrativos y nunca se exponen en rutas públicas del Patient Hub.
- **`D49` · Historia perinatal, antecedentes pediátricos, consulta dual ortogonal y examen físico tipado (`clinical_records` / `encounters` / `medications`):**
  - Extender `patient_clinical_profiles` y su historia inmutable con campos perinatales opcionales: `delivery_mode` (`vaginal|cesarean|assisted|unknown`), `apgar_1min` (`0..10`), `apgar_5min` (`0..10`), `birth_length_cm` (`20..70`), `birth_head_circumference_cm` (`15..55`), `blood_type_rh`, `prenatal_visits_count`, `prenatal_complications_note`, `perinatal_complications_note`, `nicu_stay_days` y `neonatal_jaundice`. **Regla Día 0:** `analytics` lee exclusivamente `measurements` (nunca sintetiza puntos duplicados desde `patient_clinical_profiles`); el Escritorio ofrecerá crear opcionalmente las mediciones de Día 0 al guardar datos perinatales.
  - Extender `AntecedentCategory` con `"perinatal"`, `"feeding_nutrition"`, `"social_biopsychosocial"` y `"gyneco_obstetric"` (retrocompatible con `personal|family|other`).
  - Extender `allergies` con `reaction_severity` opcional (`mild|moderate|severe|anaphylaxis|unknown`) y `medications` con `medication_category` opcional (`prescription|otc|herbal_supplement|unknown`).
  - Extender `encounters` con `encounter_kind: Literal["general", "well_child", "morbidity"] = "general"` (**estrictamente ortogonal** a `is_adolescent_confidential` de `D52`), `informant_contact_id` (FK misma cuenta a `contact_people`) y campos opcionales ICE/SOCRATES (`ice_ideas`, `ice_concerns`, `ice_expectations`, `why_now_note`, `socrates_summary`).
  - Incorporar tabla tipada `pediatric_physical_exams` e historia inmutable bajo el permiso `encounters` (sin JSON genérico en `specialty_templates`, con default explícito `not_examined` por `R17`/`O13`): inspección general, piel, cabeza/fontanela/ORL, cardiopulmonar, abdomen, genitourinario/anorrectal, musculoesquelético/Ortolani-Barlow, neurológico/meníngeo y reflejos arcaicos `0–2` meses (búsqueda, succión, Moro, prensión palmar). `encounter_id` es opcional con índice único parcial (`WHERE encounter_id IS NOT NULL AND record_status = 'valid'`, máximo 1 examen activo por atención).
  - Ampliar `ScreeningInstrumentCode` en `pediatric_development.py` con `"rop_screening"` y `"headsss"`, más campos opcionales de checklist de hitos por edad y notas de funciones ejecutivas (`0–9` años).
- **`D50` · Esquema vacunal Venezuela PAI (MPPS) + SVPP, Certificado `VAC` y `dose_basis_mode` (`clinical_records` / `clinical_documents`):**
  - Incorporar `schedule_profile: Literal["ve_pai_svpp", "cdc_cdsi"]` (por defecto `ve_pai_svpp` para cuentas con `location_country == "VE"`, conservando paridad `cdc_cdsi`).
  - **Separación obligatoria de series en `ve_pai_svpp`:** registrar **`polio`** (IPV/OPV, 5 dosis: 2/4/6m + 18m + 4–6a) y **`dtap_hib`** (Pentavalente 2/4/6m + DPT 18m + 4–6a = 5 dosis) como **series independientes**. Pentavalente mapea a `("dtap_hib", "hepb")` (**jamás** satisface `polio`); Hexavalente mapea a `("dtap_hib", "hepb", "polio")`; IPV/OPV mapea a `("polio",)`; se añade `meningococcal` (SVPP).
  - **Influenza estacional por ventana móvil de 12 meses** (no acumulativa de por vida): en `<9` años con `<2` dosis previas de por vida requiere 2 dosis separadas por `>=28` días; en caso contrario, 1 dosis cada 12 meses.
  - Cada `AntigenSeriesEvaluation` expone `program_tier: Literal["pai_mpps", "svpp_complementary", "standard"]`. Se conservan *catch-up* sin reinicio, separación `>=28` días entre vivas atenuadas y ventanas de rotavirus (`<15` sem / `<=8` m).
  - Extender `clinical_documents` con `document_type = "vaccination_certificate"` (prefijo secuencial **`VAC-YYYY-000001`**): solo el profesional activo (`owner`) emite/sustituye/anula; asistentes con `clinicalDocumentsDraft` pueden preparar borrador; instantánea inmutable de dosis válidas (`entered-in-error` excluidas) y encabezado paciente/tutor; PDF Carta privado excluido de `patient_document_grants`, Patient Hub y WhatsApp. Confirmar en `C01` si incluye QR mínimo no-PHI (`QrVerificationResponse`).
  - Extender `PrescriptionItem` con `dose_basis_mode: Literal["per_day", "per_dose"] = "per_day"` manteniendo `vademecum` estrictamente aislado y de solo lectura (`D33`).
- **`D51` · Neonatología Fenton (PMA), bandas muestreadas, 4 mediciones y PA/PAM `<3` años (`analytics` / `clinical_records` / `care_plans`):**
  - **Edad Postmenstrual (PMA / EPM) en Fenton (`22–50` semanas):** `pma_days = gestational_age_weeks * 7 + (gestational_age_days or 0) + age_days` (`154..=350` días, es decir hasta `10` semanas post-término / `corrected_age_days <= 70`), exclusivamente para nacidos `<37` semanas y **únicamente 3 indicadores** (`weight_for_age`, `length_height_for_age`, `head_circumference_for_age` — nunca IMC ni Peso/Longitud). Automático para `corrected_age_days < 0`, seleccionable hasta `50` sem PMA, y transición a OMS 2006 con edad corregida hasta `24` meses (`730` d).
  - **Compuerta de licencia:** **Fenton 2013/2025** (University of Calgary / `CC BY-NC-ND`) requiere licencia comercial de **Innovate Calgary** antes de distribución comercial. Se decide en `C01` entre licenciar Fenton o adoptar **INTERGROWTH-21st Preterm** con verificación SHA-256.
  - **Bandas de referencia muestreadas:** devolver curvas `P3`, `P15`, `P50`, `P85`, `P97` (y `-3DE..+3DE`) sobre una malla determinista acotada (**40–60 puntos** en la ventana etaria/longitud/PMA del paciente) para evitar payloads HTTP de `1.800+` puntos diarios.
  - Ampliar `MeasurementKind` en **los 3 dominios acoplados** (`clinical_records/domain/measurements.py`, `analytics/domain/series.py`, `care_plans/domain/plans.py`) más `CHECK` SQL con: `mid_upper_arm_circumference` (`cm`), `abdominal_circumference` (`cm`), `thoracic_circumference` (`cm`) y `anterior_fontanelle` (`cm`).
  - Ampliar `pediatric_vitals.py` con rangos orientativos de PA/PAM neonatal y `<3` años y umbrales de hipotensión (PAS OMS/OPS por edad), estrictamente informativos y no bloqueantes (`SC-O03`/`D34`).
- **`D52` · Medicina del Adolescente y confidencialidad LOPNNA de extremo a extremo (`clinical_records` / `encounters` / `sync`):**
  - Crear tabla tipada `pediatric_adolescent_assessments` e historia inmutable bajo el permiso `encounters` para estadios de **Tanner (I–V)** (`tanner_breast_genital`, `tanner_pubic_hair`, `tanner_testicular_volume_ml` `1..30` opcional), hitos gineco-obstétricos (`thelarche_age_years`, `pubarche_age_years`, `menarche_age_years`, `last_menstrual_period_date`, `menstrual_cycle_notes`) y 7 columnas estructuradas **HEADSSS** (`headsss_home`, `headsss_education`, `headsss_activities`, `headsss_drugs`, `headsss_sexuality`, `headsss_suicide_mood`, `headsss_safety`).
  - Añadir `is_adolescent_confidential: bool = False` (ortogonal a `encounter_kind`) en `encounters` y `patient_notes`, exigiendo módulo `adolescent_medicine` activo (`409 SPECIALTY_MODULE_DISABLED` si inactivo) y actor profesional (`owner` / profesional activo).
  - **Filtrado obligatorio en `sync` y lecturas:** proyectar exclusivamente bajo audiencia **`owner`** en `change_log`/snapshot `sync`, emitiendo evento **`remove`** hacia audiencias de asistentes cuando una atención o nota existente pase de no-confidencial a confidencial; además filtrar en `download_cases.py`, `downloads.py`, `history_cases.py`, `parent_guidance`, `VAC`, búsqueda administrativa y Patient Hub.
- **Invariantes transversales:** arquitectura hexagonal estricta (`infrastructure/` sin lógica, `application/` sin SQLAlchemy, `repository/` DAOs con `commit=False`, `domain/` heredando del `BaseModel` del proyecto); conservación de los 12 permisos clínicos publicados (`encounters` protege las nuevas tablas tipadas pediátricas); transacciones atómicas en `transaction(db)`; sin diagnósticos automáticos ni mezcla con `billing` o `vademecum`.

## Dependency Order

```text
T01 (D48–D52 en decisions.md, database-schema.md y api-v1.md + licencia Fenton)
  └──► C01 (Revisión D48–D52, esquema físico, QR VAC, licencia Fenton y contratos)
         ├──► T02 (D48: VE IDs, regla LOPNNA, home_address, medical_record_number + backfill)
         ├──► T03 (D49 pt 1: perfil perinatal, antecedentes VE, alergias/medicación + sync)
         ├──► T04 (D49 pt 2: encounters dual + informant + ICE/SOCRATES + pediatric_development)
         └──► T05 (D49 pt 3: tabla tipada pediatric_physical_exams + API/batch/sync)
                └──► C02 (Revisión D48–D49: migraciones, pruebas unitarias y proyecciones sync)
                       ├──► T06 (D50 pt 1: ve_pai_svpp con polio/dtap_hib separados + Influenza 12m)
                       ├──► T07 (D50 pt 2: certificado VAC PDF privado + dose_basis_mode)
                       ├──► T08 (D51 pt 1: 4 MeasurementKind en 3 dominios + PA/PAM <3a)
                       └──► T09 (D51 pt 2: Fenton 22–50w PMA SHA-256 + bandas muestreadas 40–60 pts)
                              └──► C03 (Revisión D50–D51: vacunas VE, VAC PDF, Fenton y vitales)
                                     ├──► T10 (D52 pt 1: Tanner/HEADSSS + is_adolescent_confidential)
                                     └──► T11 (D52 pt 2: barreras LOPNNA en sync/history/PDF/Hub/search)
                                            └──► T12 (Verificación integral + export_contracts.py --check)
                                                   └──► C04 (Aceptación final API y entrega de contrato)
```

## Task List

### Phase 1: Normativa Venezolana y Contratos (`D48`–`D52`)
- [x] T01: Formalizar decisiones `D48`–`D52` en `docs/decisions.md`, `docs/database-schema.md` y `docs/api-v1.md` (incluyendo compuerta de licencia Fenton `CC BY-NC-ND` y reconciliación de los 13 hallazgos de auditoría)

### C01: Revisión de `D48`–`D52`, esquema físico y contrato HTTP
- [x] Aprobación del usuario sobre `D48`–`D52`, las 5 preguntas abiertas, migraciones previstas y contratos HTTP/batch/sync antes de escribir código (`2026-12-21`; **`D51` adopta INTERGROWTH-21st Preterm abierto con verificación SHA-256**)

### Phase 2: Ficha Legal VE, Perinatal, Consulta Dual y Examen Físico (`D48`–`D49`)
- [x] T02: Implementar `school_id`, `birth_certificate`, `home_address` y `medical_record_number` secuencial (nullable offline + backfill) en `patients` + `sync`
- [x] T03: Extender perfil perinatal completo, categorías de `antecedents`, `reaction_severity` en `allergies` y `medication_category` en `medications` + `sync`
- [x] T04: Extender `encounters` (`encounter_kind` ortogonal `general|well_child|morbidity`, `informant_contact_id`, ICE/SOCRATES) y `pediatric_development` (`rop_screening`, `headsss`, hitos/funciones ejecutivas)
- [x] T05: Implementar tabla tipada `pediatric_physical_exams` (default `not_examined`, máx. 1 activo por `encounter_id`, historia append-only) + HTTP/batch/`sync`

### C02: Revisión `D48`–`D49` (Migraciones, Dominio y Sync)
- [x] Pruebas unitarias, retrocompatibilidad, `informant_contact_id` de misma cuenta y proyecciones `sync` aprobadas por el usuario (`2026-12-21`)

### Phase 3: Vacunas VE (PAI/SVPP), Certificado `VAC`, Fenton PMA y Antropometría Ampliada (`D50`–`D51`)
- [x] T06: Implementar perfil `ve_pai_svpp` en `immunization_rules.py` (`polio` y `dtap_hib` separados, `meningococcal`, Influenza móvil 12m `<9a`, etiquetas `PAI`/`SVPP`) preservando `cdc_cdsi`
- [x] T07: Añadir `document_type="vaccination_certificate"` (`VAC-YYYY-000001`, PDF Carta privado) y `dose_basis_mode` (`per_day`/`per_dose`) en `clinical_documents`
- [x] T08: Extender `MeasurementKind` en los 3 dominios acoplados (`clinical_records`, `analytics`, `care_plans`) con 4 mediciones complementarias y añadir PA/PAM `<3a` + hipotensión en `pediatric_vitals.py`
- [x] T09: Incorporar Fenton Preterm `22–50` sem PMA SHA-256 (o INTERGROWTH-21st según compuerta de licencia `C01`) solo para Peso/Longitud/PC y bandas muestreadas (`40–60` pts) en `analytics` — **implementado INTERGROWTH-21st Preterm (`189..=448` d / `27–64` sem PMA) con verificación SHA-256**

### C03: Revisión `D50`–`D51` (Vacunas VE, `VAC` PDF y Fenton/Vitales)
- [x] Paridad `ve_pai_svpp`/`cdc_cdsi`, PDF `VAC` privado y exactitud matemática INTERGROWTH-21st Preterm/bandas muestreadas aprobadas por el usuario (`2026-12-21`)

### Phase 4: Medicina del Adolescente, Confidencialidad LOPNNA (incl. `sync`) y Cierre (`D52`)
- [x] T10: Implementar `pediatric_adolescent_assessments` (Tanner I–V, gineco-obstétricos, HEADSSS) y `is_adolescent_confidential` ortogonal en `encounters`/`patient_notes`
- [x] T11: Implementar y probar barreras de confidencialidad LOPNNA en `sync` (snapshot, delta/downloads, `change_journal` + tombstone al reclasificar), `history`, `parent_guidance`, `VAC`, búsqueda administrativa y Patient Hub
- [x] T12: Ejecutar verificación integral (estructura de 20 componentes, suites focales, PostgreSQL aislado si disponible, `scripts/export_contracts.py --check`, `git diff --check`)

### C04: Aceptación final API y exportación oficial del contrato `api-v1`
- [x] Pruebas, aislamiento y contrato exportado verificados sin regresiones; aceptación final del usuario para desbloquear el plan espejo en escritorio (`2026-12-21`)

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Solapamiento con cambios previos sin commitear y con `P-20261218-02-communications-kapso-mailpit-api` (`account_patients`/`contact_people`) | High | Revisar `git status` y encadenar cada migración Alembic sobre el `alembic head` real al ejecutar; no pisar trabajo previo ajeno. |
| Romper `MeasurementKind` en los 3 dominios acoplados (`clinical_records`, `analytics`, `care_plans`) | High | `T08` actualiza explícitamente `measurements.py`, `series.py`, `plans.py` y el `CHECK` SQL en una sola tarea con pruebas de regresión. |
| Fuga de notas confidenciales adolescentes (`LOPNNA`) vía `sync` hacia el SQLite de asistentes | High | `T11` filtra explícitamente en `snapshot_cases.py`, `download_cases.py`, `downloads.py`, `change_journal` e `history_cases.py` con redacción/tombstone y pruebas automatizadas. |
| Restricción de licencia/redistribución en tablas LMS Fenton (UCalgary) | High | Verificar licencia en `T01`/`C01` antes de empaquetar archivos en `T09`; usar INTERGROWTH-21st Preterm como alternativa verificada si Fenton restringe redistribución. |
| Confusión entre Pentavalente y Polio o Influenza vitalicia en esquema venezolano | High | `T06` separa `polio` y `dtap_hib` en `ve_pai_svpp` y evalúa Influenza en ventana móvil de 12 meses con pruebas dedicadas. |
| Payloads HTTP excesivos al enviar bandas de referencia OMS diarias | Medium | `T09` muestrea determinísticamente 40–60 puntos por ventana de edad/longitud/PMA. |
| Acoplamiento indebido con `vademecum` o `billing`, o diagnósticos automáticos | High | Prohibir importar `vademecum`/`billing` en módulos pediátricos; mantener toda señal clínica como informativa y no bloqueante. |
| Entorno local sin PostgreSQL vivo en ejecución | Medium | Ejecutar suites unitarias y controles de estructura completos; registrar explícitamente el límite si PostgreSQL no está disponible. |

## Open Questions (Resolved in `C01` — 2026-12-21)

- [x] **`D48` (N° de expediente y LOPNNA `<18`):** confirmado **`HC-000001`** monotónico por cuenta (sin reinicio anual, `account_medical_record_sequences`, nullable en altas offline pendientes de sync + backfill determinista) y regla LOPNNA `<18` exigiendo siempre representante legal activo incluso con `school_id`, `birth_certificate` o `national_id` y teléfono propio.
- [x] **`D49` (Día 0 y cardinalidad de examen físico):** confirmado que `analytics` lee exclusivamente `measurements` (creación Día 0 opt-in en UI al guardar datos perinatales) y que `pediatric_physical_exams` admite `encounter_id` opcional con máx. 1 examen activo por atención y default `not_examined`.
- [x] **`D50` (QR en `VAC`):** confirmado incluir el QR mínimo no-PHI (`QrVerificationResponse`, igual que `REC`/`ORD`/`GUI`), manteniendo exclusión total de `VAC` en `patient_document_grants`, Patient Hub y WhatsApp.
- [x] **`D51` (Licencia Fenton vs. INTERGROWTH-21st):** confirmado adoptar la alternativa abierta **INTERGROWTH-21st Preterm** (verificada con SHA-256, únicamente Peso/Longitud/PC en `<37` sem) en lugar de **Fenton 2013/2025** (`CC BY-NC-ND` / licencia comercial Innovate Calgary).
- [x] **`D52` (Política de redacción confidencial en `sync`):** confirmada la proyección bajo audiencia `owner` y emisión de evento `remove` hacia audiencias de asistentes (suprimido para `context.owner`) + `upsert` a `owner` cuando una atención/nota/evaluación previa pase a confidencial.
