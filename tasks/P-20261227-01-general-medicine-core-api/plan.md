# P-20261227-01-general-medicine-core-api: Medicina General Fluida y Base Clínica Transversal (API)

**Status:** Completed
**Created:** 2026-12-27
**Updated:** 2026-12-28
**Task list:** [todo.md](todo.md)
**Related plans:**
- Espejo de escritorio: [P-20261227-01-general-medicine-core-desktop](../../../nightingale/tasks/P-20261227-01-general-medicine-core-desktop/plan.md)
- Comunicaciones (WhatsApp / SMTP, separado e independiente): [P-20261218-02-communications-kapso-mailpit-api](../P-20261218-02-communications-kapso-mailpit-api/plan.md)
- Remediación Pediatría (intacto): [P-20261223-01-pediatrics-audit-remediation-api](../P-20261223-01-pediatrics-audit-remediation-api/plan.md)

## Overview

Dotar a `nightingale-api` de las capacidades de servidor, contratos, persistencia y sincronización necesarias para que un consultorio de **Medicina General** opere con flujo clínico de una sola vista, documentación cotidiana completa y relevo fluido entre recepción y médico, manteniendo **capacidades transversales reutilizables** por Pediatría, Odontología y futuras especialidades sin mezclar sus flujos clínicos.

El plan se organiza en **3 Olas secuenciales**:
1. **Ola 1 — Base Clínica Transversal y Medicina General (`T01`–`T08` → `C01`):** catálogo ambulatorio CIE-10 (3–4 caracteres, licencia abierta verificada), diagnósticos ligados a consulta (`encounter_diagnoses`) + CIE-10 opcional en condiciones longitudinales, credenciales legales del profesional (`CD-O02`), tres nuevos documentos clínicos diarios (`medical_leave` `REP`, `medical_certificate` `CST`, `specialist_referral` `REF`), examen físico estructurado de adulto (`general_physical_exams`), campos personalizados del médico para Medicina General (`specialty = "general"`) y exportación de contratos `api-v1`.
2. **Ola 2 — Operación Diaria Recepción ↔ Consultorio (`T09`–`T10` → `C02`):** estado operativo de sala de espera (`arrival_status`) y marcas de tiempo en `appointments` sin alterar el enum cerrado `Appointment.status` ni acoplar `appointments` con `billing`.
3. **Ola 3 — Confianza Médico-Legal y Portabilidad (`T11`–`T13` → `C03`):** cierre formal de atenciones (`D62`, enmienda de `D13`) con adendas inmutables (`clinical_encounter_addenda`) y exportación portable auditada (`owner`-only) en CSV y JSON por paciente.

## Source of Truth

- [AGENTS.md](../../AGENTS.md) y [docs/architecture.md](../../docs/architecture.md).
- [Registro de decisiones](../../docs/decisions.md) (`D01`, `D02`, `D06`, `D10`, `D13`, `D17`, `D25`, `D29`, `D30`, `D31`, `D46`, `D48`–`D58`).
- [Registro clínico](../../docs/patient-clinical-record.md) y [documentos clínicos](../../docs/clinical-documents.md) (`CD-O02`).
- Investigación NotebookLM del usuario (*"Historia Clínica y Burnout Médico"*, 9 fuentes: AMA 2024, Arndt 2017, Tebra 2024–2026, Gestión Médica 2025, Giant Ventures, Clinea 2026, Medesk 2026, OmniMD 2026).
- Código base verificado: `src/core/constants.py`, `src/api/accounts/`, `src/api/appointments/`, `src/api/clinical_records/`, `src/api/encounters/`, `src/api/clinical_documents/`, `src/api/specialties/`, `src/api/audit/`, `src/api/sync/domain/operations.py`, `tests/test_accounts_structure.py`, `tests/test_project_structure.py`, `scripts/export_contracts.py`.
- Migración base vigente: `migrations/versions/20261226_01_auto_bcv_exchange_rates.py`.

## Architecture Decisions

### Principios de Producto y Diseño
- **Brújula anti-burnout (NotebookLM):** eliminar fricción documental, *pajama time*, *alert fatigue* y *sesgo aditivo*, y facilitar el relevo Médico ↔ Asistente sin WhatsApp personal ni recados verbales.
- **Aislamiento estricto por perfil clínico:** Medicina General (`enabled_specialty_modules == []`), Pediatría y Odontología mantienen flujos separados. Un Médico General nunca ve pantallas o formularios pediátricos ni odontológicos.
- **Base transversal reutilizable:** CIE-10, `REP`/`CST`/`REF`, `CD-O02`, `arrival_status`, cierre con adendas, campos personalizados y exportación son capacidades horizontales aprovechables por cualquier perfil.
- **Divulgación progresiva y cero datos ocultos:** ningún campo clínico válido existente se elimina; las nuevas entidades son opcionales/aditivas y preservan lectura histórica.
- **Plantillas = solo campos personalizados del médico:** Nightingale diseña los flujos nativos; `SpecialtyTemplate` sirve únicamente para que el médico agregue sus propios campos adicionales.

### Decisiones Técnicas Propuestas (`D59`–`D62`)
- **`D59` · CIE-10 ambulatorio opcional y tabla `encounter_diagnoses`:**
  - `patient_conditions` es la lista longitudinal de problemas del paciente y conserva su propósito (se le agregan `icd10_code` e `icd10_display` opcionales retrocompatibles).
  - Los diagnósticos asociados a una atención concreta viven en la nueva entidad `encounter_diagnoses` (+ `_histories`, permiso `encounters`, con `condition_id` opcional, `icd10_code`, `icd10_display`, `label`, `diagnosis_role: primary | secondary` y `record_status`).
  - El catálogo base CIE-10 es ambulatorio en español de **3–4 caracteres** (~12k–14k códigos, evitando la sobrecarga de ~72k códigos hospitalarios de 7 caracteres), verificado con licencia abierta y SHA-256 en `T01`, siempre opcional (texto libre permitido).
- **`D60` · Credenciales `CD-O02` y documentos `REP` / `CST` / `REF` en tablas satélite 1:1:**
  - `professionals` incorpora `license_mpps`, `medical_board_number`, `specialty_title` y `professional_subtitle` opcionales; `UpdateProfessionalProfile` (ya existente en `accounts` y `sync`) se extiende de forma retrocompatible, y `ProfessionalSnapshot` los proyecta en todos los PDFs al emitir.
  - `clinical_documents` incorpora `medical_leave` (`REP-YYYY-000001`), `medical_certificate` (`CST-YYYY-000001`) y `specialist_referral` (`REF-YYYY-000001`) usando **tablas satélite 1:1** (`medical_leave_details`, `medical_certificate_details`, `specialist_referral_details`) con FK compuesta `(account_id, document_id)` en lugar de ampliar las 33 columnas actuales de `clinical_documents`.
  - El diagnóstico impreso en `REP` es **estrictamente opcional** para proteger la privacidad laboral/escolar del paciente.
  - Los tres nuevos tipos quedan excluidos de `patient_document_grants` en Patient Hub (`D56`) y sujetos a la guarda LOPNNA (`D58`), conservando PDF privado y QR mínimo sin PHI (`D30`).
- **`D61` · Examen físico de adulto (`general_physical_exams`) y campos personalizados `"general"`:**
  - Se define el helper `is_general_medicine_mode(context)` (`len(enabled_specialty_modules) == 0`). Habilita la captura activa de `general_physical_exams` (8 sistemas en tabla tipada separada de `pediatric_physical_exams`, iniciando en `not_examined`, nota prohibida si `not_examined`, índice único parcial por `encounter_id` válido). Si luego se activan otros módulos, los registros históricos permanecen legibles en solo lectura (`D31`).
  - `TemplateSpecialty` amplía su dominio a `Literal["general", "dentistry", "pediatrics"]`.
- **`D62` · Sala de espera (`arrival_status`) y cierre formal de atenciones con adendas (enmienda explícita a `D13`):**
  - `appointments` añade `arrival_status` (`not_arrived | waiting | in_consultation | checked_out`, default `not_arrived`) y timestamps operativos (`arrived_at`, `consultation_started_at`, `checked_out_at`) sin tocar el enum cerrado `Appointment.status`. Las 3 acciones nuevas (`CheckInAppointment`, `StartAppointmentConsultation`, `CheckOutAppointment`) **nunca** importan ni consultan `billing`; `CancelAppointment` conserva únicamente su revocación local de grants de `billing` (`D28`).
  - Matriz cruzada estricta (rechazos devueltos en lote HTTP `200` con `OperationResult(status="rejected", error.code="INVALID_STATE_TRANSITION")`): `ConfirmAppointment` exige `status = scheduled` y `arrival_status = not_arrived`; `CheckInAppointment` exige `status in (scheduled, confirmed)` y `arrival_status = not_arrived` (prohibido sobre `cancelled | completed | no_show`); `StartAppointmentConsultation` admite `not_arrived | waiting` (médico operando solo puede saltar recepción); `CheckOutAppointment` exige `arrival_status = in_consultation` tanto si `Appointment.status` sigue `scheduled | confirmed` como si ya pasó a `completed`; `RescheduleAppointment` y `CancelAppointment` solo se permiten en `not_arrived | waiting` (prohibidos en `in_consultation | checked_out`) y reinician `arrival_status` a `not_arrived` limpiando `arrived_at`, `consultation_started_at` y `checked_out_at`; `CompleteAppointment` admite `not_arrived | in_consultation | checked_out` (prohibido desde `waiting`, sin exigir `CheckIn` previo); `MarkAppointmentNoShow` exige `arrival_status = not_arrived`. Se amplía `AppointmentHistoryResponse.action` con `"checked_in"`, `"consultation_started"` y `"checked_out"`.
  - **Enmienda a `D13`:** `clinical_encounters` incorpora `clinical_lock_status` (`open | closed`, default `open`), `closed_at` y `closed_by_user_id`. Solo el profesional propietario activo puede cerrar (`ClosePatientEncounter`). Una atención `closed` rechaza `UpdatePatientEncounter` (`409 ENCOUNTER_CLOSED`), admite adendas inmutables en `clinical_encounter_addenda` (`AddPatientEncounterAddendum`, solo permitida sobre consultas `closed` y siempre rechazada sobre `entered-in-error`) y **conserva `InvalidatePatientEncounter` (`entered-in-error`) para `owner` exigiendo `correction_reason` obligatorio**. Cerrar la atención no bloquea vincular informes diagnósticos tardíos ni documentos de seguimiento.
- **Invariantes transversales de implementación:**
  - Todas las nuevas entidades hijas (`encounter_diagnoses`, `general_physical_exams`, `clinical_encounter_addenda`) se registran en `linked_non_confidential_child_types` de `D58` y en las barreras `owner` de `sync` / timeline.
  - Ejecución **estrictamente secuencial** (una tarea a la vez) por convergencia en `src/api/sync/domain/operations.py`, `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`) y ratchets (`tests/test_project_structure.py`, actualmente en margen **cero**: `type: ignore = 4/4`, `Any = 17/17`, `cast = 11/11`; `dict routes = 14/18`, cero `commit=True` en DAOs). Olas 2 y 3 deben añadir cero supresiones y usar respuestas tipadas (`StreamingResponse` / Pydantic).

## Dependency Order

```text
Fase 1 · Ola 1: Base Clínica Transversal y Medicina General (estrictamente secuencial)
  T01 (Licencia/dataset CIE-10 + GET .../icd10)
    └──► T02 (CIE-10 en conditions + encounter_diagnoses + D58 + sync)
           └──► T03 (Credenciales CD-O02 + UpdateProfessionalProfile + PDF snapshot)
                  └──► T04 (Documentos REP y CST en tablas 1:1 + PDF/QR + D56/D58)
                         └──► T05 (Documento REF en tabla 1:1 + PDF/QR + D56/D58)
                                └──► T06 (general_physical_exams + is_general_medicine_mode)
                                       └──► T07 (TemplateSpecialty "general")
                                              └──► T08 (Migración Ola 1 + KNOWN_DAO_NAMES + contracts)
                                                     └──► C01 (Checkpoint API Ola 1)

Fase 2 · Ola 2: Operación Diaria Recepción ↔ Consultorio
  C01 ──► T09 (arrival_status + CheckIn/Start/CheckOut + matriz estados + sync)
            └──► T10 (Migración Ola 2 + contracts + probes PostgreSQL)
                   └──► C02 (Checkpoint API Ola 2)

Fase 3 · Ola 3: Confianza Médico-Legal y Portabilidad
  C02 ──► T11 (D62 cierre encounter + clinical_encounter_addenda + D58 + sync)
            └──► T12 (Exportación portable CSV/JSON owner-only + AuditEvent)
                   └──► T13 (Migración Ola 3 + contracts + suite completa)
                          └──► C03 (Checkpoint Final API)
```

## Task List

### Phase 1: Ola 1 — Base Clínica Transversal y Medicina General
- [x] T01: Verificar licencia abierta e incorporar catálogo estático CIE-10 ambulatorio (3–4 caracteres) y endpoint de búsqueda
- [x] T02: Añadir CIE-10 opcional en `patient_conditions` y crear entidad `encounter_diagnoses` con `sync` y guarda `D58`
- [x] T03: Añadir credenciales legales (`CD-O02`) en `professionals`, extender `UpdateProfessionalProfile` y proyectar en PDFs
- [x] T04: Implementar documentos `medical_leave` (`REP`) y `medical_certificate` (`CST`) con tablas satélite 1:1, PDF y QR
- [x] T05: Implementar documento `specialist_referral` (`REF`) con tabla satélite 1:1, PDF y QR
- [x] T06: Implementar examen físico de adulto (`general_physical_exams`), `is_general_medicine_mode` y preservación histórica `D31`
- [x] T07: Habilitar `specialty = "general"` en `specialties` para campos personalizados del médico
- [x] T08: Crear migración Alembic consolidada de Ola 1, registrar DAOs y exportar contratos `api-v1`

### C01: Checkpoint API Ola 1
- [x] Estructura (20 componentes + ratchets), unitarias, PostgreSQL, licencia CIE-10 y `export_contracts.py --check` aprobados por el usuario (2026-12-28)

### Phase 2: Ola 2 — Operación Diaria Recepción ↔ Consultorio
- [x] T09: Implementar `arrival_status` y acciones `CheckIn`/`StartConsultation`/`CheckOut` en `appointments` y `sync`
- [x] T10: Crear migración Alembic de Ola 2, exportar contratos `api-v1` y verificar PostgreSQL

### C02: Checkpoint API Ola 2
- [x] Estructura, unitarias, matriz de estados, aislamiento de `billing`, PostgreSQL 18 vivo y contratos aprobados por el usuario (2026-12-28)

### Phase 3: Ola 3 — Confianza Médico-Legal y Portabilidad
- [x] T11: Implementar cierre formal de atenciones (`D62`, enmienda `D13`) y `clinical_encounter_addenda` inmutables
- [x] T12: Implementar exportación portable auditada (`owner`-only) en CSV streaming (anti-inyección) y JSON por paciente
- [x] T13: Crear migración Alembic de Ola 3, exportar contratos `api-v1` y ejecutar compuerta completa

### C03: Checkpoint Final API
- [x] Suite completa de estructura (`110/110 OK`), unitarias (`74/74 OK` Ola 3 + `38/38 OK` regresión cruzada), PostgreSQL 18 vivo y `export_contracts.py --check` (`225 paths, 482 HTTP schemas, 191 batch actions`) aprobados por el usuario (2026-12-28)

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Selección de fuente CIE-10 con licencia restrictiva o exceso de códigos hospitalarios | High | Gate explícito en `T01`: verificar licencia abierta compatible antes de empaquetar y restringir a códigos ambulatorios de 3–4 caracteres con manifiesto SHA-256. |
| Colisión en `src/api/sync/domain/operations.py` o superación de ratchets de `test_project_structure.py` | Medium | Ejecución estrictamente secuencial (una tarea a la vez), cero supresiones nuevas (`type: ignore = 4/4`, `Any = 17/17`, `cast = 11/11` sin margen), respuestas tipadas y verificación continua con `test_*structure*.py` en cada tarea. |
| Imports circulares en exportación portable (`T12`) | Medium | Mantener `patients.csv` en `patients` (generador de `StreamingResponse` en `application/`, sin helpers ni `Request` en `infrastructure/`) y ubicar el export JSON clínico por paciente en un componente superior del DAG (ej. `clinical_records` o un orquestador dedicado) que consuma casos de uso públicos. |
| Fuga de registros confidenciales LOPNNA (`D52`/`D58`) en nuevas tablas hijas o nuevos documentos | High | Registrar `encounter_diagnoses`, `general_physical_exams` y `clinical_encounter_addenda` en `D58` (`linked_non_confidential_child_types`), audiencia `owner` en `sync` y revalidación previa en `EmitClinicalDocument`. |
| Inyección de fórmulas en exportación CSV o timeout por JSON masivo | Medium | Sanitización de celdas (`=`, `+`, `-`, `@`) en CSV streaming y JSON acotado por paciente (adjuntos binarios aparte). |

## Open Questions

None (decisiones de alcance confirmadas por el usuario el 2026-12-27; la verificación de licencia abierta CIE-10 queda como compuerta técnica obligatoria en `T01`).
