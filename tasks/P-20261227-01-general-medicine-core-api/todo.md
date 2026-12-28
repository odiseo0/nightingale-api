# Task List: P-20261227-01-general-medicine-core-api

**Plan:** [plan.md](plan.md)
**Updated:** 2026-12-27

## T01: Verificar licencia abierta e incorporar catálogo estático CIE-10 ambulatorio (3–4 caracteres) y endpoint de búsqueda

**Status:** Done

**Description:** Verificar documentalmente la fuente oficial en español y la licencia abierta compatible del catálogo CIE-10 ambulatorio (códigos de 3–4 caracteres, ~12k–14k entradas, excluyendo variantes hospitalarias de 7 caracteres), empaquetar el dataset estático con manifiesto SHA-256 verificable y exponer `GET /v1/accounts/{account_id}/clinical/icd10` en `clinical_records` con búsqueda por código o texto y paginación estándar (`page`/`shows`).

*(Fuente verificada: DGIS / Secretaría de Salud de México `CAT_DIAGNOSTICOS` `DIAGNOSTICOS_20240416.zip`, Términos de Libre Uso MX `https://datos.gob.mx/libreusomx`, 14,485 entradas de 3–4 caracteres, SHA-256 `f8fe760f6f1e73029527832fee73b1f24162d6f48841d19485545efc4669da33`.)*

**Acceptance criteria:**
- [x] El catálogo empaquetado cuenta con fuente/licencia abierta verificada, hash SHA-256 validado al cargar y contiene únicamente códigos ambulatorios de 3–4 caracteres en español.
- [x] `GET /v1/accounts/{account_id}/clinical/icd10` autentica actor, dispositivo y permiso de lectura clínica (`conditions` o `encounters`), respondiendo en formato `PaginatedResponse`.
- [x] La búsqueda por prefijo de código (ej. `I10`, `E11`) y por texto normalizado (sin distinción de tildes/mayúsculas) funciona en memoria sin dependencias externas ni acceso a red.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_clinical_records_icd10 -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: consultar `GET /v1/accounts/{id}/clinical/icd10?q=hipertension` y verificar resultados precisos sin ruido hospitalario.

**Dependencies:** None

**Files likely touched:**
- `src/api/clinical_records/domain/icd10.py`
- `src/api/clinical_records/domain/icd10_dataset.json`
- `src/api/clinical_records/application/icd10_cases.py`
- `src/api/clinical_records/infrastructure/clinical_api.py`
- `tests/test_clinical_records_icd10.py`

**Estimated scope:** S

---

## T02: Añadir CIE-10 opcional en `patient_conditions` y crear entidad `encounter_diagnoses` con `sync` y guarda `D58`

**Status:** Done

**Description:** Extender `patient_conditions` (+ `_histories`) con `icd10_code` e `icd10_display` opcionales retrocompatibles (validados contra el catálogo cuando se suministran, conservando 100% la entrada por texto libre) y crear en `encounters` la entidad `encounter_diagnoses` (+ `_histories`, permiso `encounters`, con `encounter_id`, `condition_id` opcional, `icd10_code`, `icd10_display`, `label`, `diagnosis_role: primary | secondary` y `record_status`). Integrar operaciones batch (`AddEncounterDiagnosis`, `UpdateEncounterDiagnosis`, `InvalidateEncounterDiagnosis`), proyecciones en `sync` / timeline y registrar `encounter_diagnoses` en la guarda de confidencialidad `D58` (`linked_non_confidential_child_types`).

**Acceptance criteria:**
- [x] `patient_conditions` admite `icd10_code`/`icd10_display` opcionales sin romper registros existentes ni texto libre, y `encounter_diagnoses` permite vincular múltiples diagnósticos (principal/secundario) a una atención sin duplicar la lista longitudinal.
- [x] Todas las mutaciones corren en `transaction(db)` con DAOs `commit=False`, generan recibo idempotente, cambio `sync` y entrada en timeline respetando audiencia `owner` cuando el encuentro es confidencial.
- [x] `UpdatePatientEncounter(is_adolescent_confidential: false → true)` rechaza con `409 INVALID_STATE_TRANSITION` si existen `encounter_diagnoses` activos no confidenciales (`D58`).

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_encounters_diagnoses -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: probar carga de diagnóstico con CIE-10 en atención y verificar que `condition_id` opcional no duplica condiciones crónicas.

**Dependencies:** T01

**Files likely touched:**
- `src/api/clinical_records/domain/conditions.py`
- `src/api/encounters/domain/diagnoses.py`
- `src/api/encounters/application/encounters_cases.py`
- `src/api/encounters/repository/models.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T03: Añadir credenciales legales (`CD-O02`) en `professionals`, extender `UpdateProfessionalProfile` y proyectar en PDFs

**Status:** Done

**Description:** Añadir los campos opcionales `license_mpps`, `medical_board_number`, `specialty_title` y `professional_subtitle` en `Professional` (`accounts`), extender de forma retrocompatible `ProfessionalPayload`, `ProfessionalResponse`, `dao_professionals.revise` y el caso de uso `UpdateProfessionalProfile` (incluyendo cambios en `sync`), y proyectarlos en `ProfessionalSnapshot` y los encabezados/pies PDF de `clinical_documents` sin alterar documentos ya emitidos.

**Acceptance criteria:**
- [x] `UpdateProfessionalProfile` admite actualizar `public_name` y cualquiera de los cuatro campos de credenciales legales en `transaction(db)` propagando cambio `sync` a la cuenta.
- [x] Al emitir un documento clínico nuevo, `professional_snapshot_json` captura y renderiza en PDF las credenciales vigentes (omitiendo etiquetas vacías), mientras documentos emitidos previamente conservan su snapshot histórico intacto.
- [x] `test_accounts_structure.py` y `test_project_structure.py` pasan sin nuevos `Any`/`cast`/`type: ignore`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_accounts_professionals tests.test_clinical_documents_pdf -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: emitir un récipe de prueba con credenciales MPPS/colegiatura cargadas y verificar el PDF resultante.

**Dependencies:** T02

**Files likely touched:**
- `src/api/accounts/domain/accounts.py`
- `src/api/accounts/repository/models.py`
- `src/api/accounts/application/management_cases.py`
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/application/snapshot_cases.py`

**Estimated scope:** S

---

## T04: Implementar documentos `medical_leave` (`REP`) y `medical_certificate` (`CST`) con tablas satélite 1:1, PDF y QR

**Status:** Done

**Description:** Ampliar `clinical_documents` con `medical_leave` (`REP-YYYY-000001`) y `medical_certificate` (`CST-YYYY-000001`) utilizando tablas satélite 1:1 (`medical_leave_details` y `medical_certificate_details` con FK compuesta `(account_id, document_id)`). Implementar borradores offline (`Create*/Update*Draft`), emisión online-only con numeración secuencial `D29`, PDF Carta para firma manuscrita (con diagnóstico estrictamente opcional en `REP`), QR mínimo sin PHI (`D30`), exclusión estricta de `patient_document_grants` (`D56`) y revalidación LOPNNA (`D58`).

**Acceptance criteria:**
- [x] `medical_leave` valida rango de fechas/días, ámbito (`work | school | physical_activity | other`) y permite omitir el diagnóstico en el PDF impreso; `medical_certificate` soporta motivo y cuerpo estructurado.
- [x] Ambos tipos soportan borrador offline en `sync` y emisión/sustitución/anulación online-only en `transaction(db)`, generando PDF Carta y QR mínimo sin PHI.
- [x] `patient_document_grants` rechaza con `409` cualquier concesión de `REP` o `CST` en Patient Hub, y `emit_clinical_document` rechaza si el `encounter_id` vinculado es confidencial LOPNNA.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_clinical_documents_leave_cert -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: emitir un reposo con diagnóstico oculto y verificar que el PDF impreso no exponga el diagnóstico.

**Dependencies:** T03

**Files likely touched:**
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/repository/models.py`
- `src/api/clinical_documents/application/document_cases.py`
- `src/api/clinical_documents/application/patient_cases.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T05: Implementar documento `specialist_referral` (`REF`) con tabla satélite 1:1, PDF y QR

**Status:** Done

**Description:** Ampliar `clinical_documents` con `specialist_referral` (`REF-YYYY-000001`) y su tabla satélite 1:1 (`specialist_referral_details`: especialidad destino, prioridad `routine | priority | urgent`, motivo de referencia, resumen clínico relevante y estudios realizados/sugeridos). Integrar borrador offline, emisión online-only `D29`, PDF Carta para firma manuscrita, QR mínimo sin PHI (`D30`), bloqueo en Patient Hub (`D56`), guarda LOPNNA (`D58`) y operaciones en `sync`.

**Acceptance criteria:**
- [x] `specialist_referral` valida especialidad destino y motivo clínico no vacíos, soporta borradores offline y emisión/sustitución/anulación con numeración `REF-YYYY-000001`.
- [x] El PDF Carta presenta claramente especialidad destino, prioridad, resumen clínico y espacio de firma/sello con credenciales `CD-O02`.
- [x] Se bloquean concesiones en Patient Hub (`409`) y emisiones ligadas a encuentros confidenciales LOPNNA (`D58`).

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_clinical_documents_referral -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: emitir una interconsulta urgente y validar el PDF generado.

**Dependencies:** T04

**Files likely touched:**
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/repository/models.py`
- `src/api/clinical_documents/application/document_cases.py`
- `src/api/clinical_documents/application/pdf_renderer.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T06: Implementar examen físico de adulto (`general_physical_exams`), `is_general_medicine_mode` y preservación histórica `D31`

**Status:** Done

**Description:** Definir el helper `is_general_medicine_mode(context)` (`len(enabled_specialty_modules) == 0`) en `accounts` y crear la entidad tipada `general_physical_exams` (+ `_histories`, permiso `encounters`, sin JSON libre) en `clinical_records` con 8 sistemas adultos (`general_appearance`, `head_ent`, `neck_thyroid`, `cardiopulmonary`, `abdomen`, `genitourinary`, `musculoskeletal_extremities`, `neurological_skin`), iniciando en `not_examined`, nota prohibida cuando `not_examined` e índice único parcial por `encounter_id` válido. Integrar operaciones batch (`CaptureGeneralPhysicalExam`, `UpdateGeneralPhysicalExam`, `InvalidateGeneralPhysicalExam`), `sync`, timeline, lectura histórica en solo lectura si se activan otros módulos (`D31`) y guarda `D58`.

**Acceptance criteria:**
- [x] La captura/edición activa exige `is_general_medicine_mode(context)` (`SPECIALTY_MODULE_DISABLED` si hay módulos activos); si la cuenta activa módulos luego, los exámenes previos siguen siendo legibles en solo lectura.
- [x] Todos los campos de estado inician en `not_examined` y prohíben nota asociada mientras permanezcan en `not_examined`.
- [x] El registro se sincroniza vía `sync`, aparece en timeline respetando confidencialidad LOPNNA y participa en la guarda `D58`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_general_physical_exams -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: verificar rechazo al capturar en cuenta pediátrica y lectura histórica preservada tras activar Pediatría.

**Dependencies:** T05

**Files likely touched:**
- `src/api/accounts/domain/accounts.py`
- `src/api/clinical_records/domain/general_exam.py`
- `src/api/clinical_records/application/general_exam_cases.py`
- `src/api/clinical_records/repository/models.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T07: Habilitar `specialty = "general"` en `specialties` para campos personalizados del médico

**Status:** Done

**Description:** Ampliar `TemplateSpecialty` en `src/api/specialties/domain/templates.py` a `Literal["general", "dentistry", "pediatrics"]` y actualizar la restricción SQL correspondiente, permitiendo que médicos generales creen y capturen sus propios campos personalizados (`SpecialtyTemplate` / `SpecialtyRecord`) sin mezclar plantillas de Pediatría u Odontología.

**Acceptance criteria:**
- [x] `CreateSpecialtyTemplate` y `UpdateSpecialtyTemplate` aceptan `specialty = "general"` y conservan validación estricta de `field_key` y `display_order`.
- [x] Los registros capturados con `specialty = "general"` se sincronizan normalmente por `sync` y aparecen en la ficha clínica bajo permiso `specialty_templates`.
- [x] Las plantillas y registros existentes de `"dentistry"` y `"pediatrics"` permanecen 100% intactos.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_specialties_templates -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: crear una plantilla de campo personalizado con `specialty = "general"` y capturar un valor en consulta.

**Dependencies:** T06

**Files likely touched:**
- `src/api/specialties/domain/templates.py`
- `src/api/specialties/repository/models.py`
- `src/api/specialties/application/template_cases.py`
- `tests/test_specialties_templates.py`

**Estimated scope:** S

---

## T08: Crear migración Alembic consolidada de Ola 1, registrar DAOs y exportar contratos `api-v1`

**Status:** Done

**Description:** Consolidar todas las tablas, columnas y restricciones `CHECK` de Ola 1 en una migración Alembic limpia sobre `20261226_01_auto_bcv_exchange_rates.py`, registrar cualquier nuevo DAO en `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`), ejecutar `uv run python scripts/export_contracts.py` y verificar `export_contracts.py --check` más probes contra PostgreSQL vivo.

**Acceptance criteria:**
- [x] `alembic upgrade head` y `alembic downgrade` ejecutan limpiamente sobre `20261226_01_auto_bcv_exchange_rates.py`.
- [x] `uv run python scripts/export_contracts.py --check` termina con código `0` y sin diferencias pendientes.
- [x] `tests/test_accounts_structure.py` y `tests/test_project_structure.py` pasan al 100% respetando todos los ratchets.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [x] Manual check: inspeccionar `git diff contracts/api-v1/manifest.json` para confirmar las nuevas rutas, esquemas y acciones batch de Ola 1.

**Dependencies:** T07

**Files likely touched:**
- `migrations/versions/20261227_01_general_medicine_core_wave1.py`
- `tests/test_accounts_structure.py`
- `contracts/api-v1/manifest.json`
- `contracts/api-v1/openapi.json`
- `docs/api-v1.md`

**Estimated scope:** S

---

## C01: Checkpoint API Ola 1
- [x] Pruebas de estructura (20 componentes + ratchets), unitarias y probes PostgreSQL pasan
- [x] `uv run python scripts/export_contracts.py --check` pasa en verde
- [x] Licencia abierta de CIE-10 y exclusiones de privacidad (`REP`, `D56`, `D58`) verificadas
- [ ] Revisión del usuario completada

---

## T09: Implementar `arrival_status` y acciones `CheckIn`/`StartConsultation`/`CheckOut` en `appointments` y `sync`

**Status:** Todo

**Description:** Añadir `arrival_status` (`not_arrived | waiting | in_consultation | checked_out`, default `not_arrived`) y los instantes `arrived_at`, `consultation_started_at` y `checked_out_at` a `appointments` (+ `_histories`), sin modificar el enum cerrado `Appointment.status`. Implementar las acciones batch `CheckInAppointment`, `StartAppointmentConsultation` y `CheckOutAppointment`, respetando la matriz cruzada de estados (sin `CheckIn` en `cancelled/completed/no_show`, reschedule/cancel reinicia a `not_arrived`, prohibido cancelar en `in_consultation`, médico solo puede iniciar/completar sin `CheckIn` previo) y manteniendo cero importaciones o consultas hacia `billing` (`D25`).

**Acceptance criteria:**
- [ ] Las transiciones válidas e inválidas entre `Appointment.status` y `arrival_status` se aplican atómicamente en `transaction(db)` con historial en `appointment_histories` y eventos `sync`.
- [ ] Un médico operando solo puede ejecutar `StartAppointmentConsultation` desde `not_arrived` o `CompleteAppointment` sin pasar por `CheckIn`.
- [ ] `appointments` conserva cero dependencias hacia `billing` y no expone ningún dato clínico en proyecciones de agenda.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests.test_appointments_arrival -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: verificar secuencia `waiting -> in_consultation -> checked_out` y reinicio a `not_arrived` tras reprogramar.

**Dependencies:** C01

**Files likely touched:**
- `src/api/appointments/domain/appointments.py`
- `src/api/appointments/repository/models.py`
- `src/api/appointments/application/appointments_cases.py`
- `src/api/sync/domain/operations.py`
- `tests/test_appointments_arrival.py`

**Estimated scope:** M

---

## T10: Crear migración Alembic de Ola 2, exportar contratos `api-v1` y verificar PostgreSQL

**Status:** Todo

**Description:** Generar la migración Alembic de Ola 2 con columnas y restricciones `CHECK` para `arrival_status` y sus timestamps en `appointments` y `appointment_histories`, exportar contratos con `scripts/export_contracts.py` y ejecutar pruebas unitarias, estructura y PostgreSQL.

**Acceptance criteria:**
- [ ] La migración aplica limpiamente sobre la revisión de Ola 1 con valores por defecto `not_arrived` para filas existentes.
- [ ] `uv run python scripts/export_contracts.py --check` pasa sin diferencias.
- [ ] Las pruebas de estructura y de citas/sync pasan en verde.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests.test_appointments_arrival -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: confirmar en `contracts/api-v1/manifest.json` las 3 nuevas acciones batch de `appointments`.

**Dependencies:** T09

**Files likely touched:**
- `migrations/versions/20261227_02_appointments_arrival_status.py`
- `contracts/api-v1/manifest.json`
- `contracts/api-v1/openapi.json`
- `docs/api-v1.md`

**Estimated scope:** S

---

## C02: Checkpoint API Ola 2
- [ ] Pruebas de estructura, unitarias de matriz de estados y PostgreSQL pasan
- [ ] `uv run python scripts/export_contracts.py --check` pasa en verde
- [ ] Aislamiento estricto `appointments` vs `billing` verificado
- [ ] Revisión del usuario completada

---

## T11: Implementar cierre formal de atenciones (`D62`, enmienda `D13`) y `clinical_encounter_addenda` inmutables

**Status:** Todo

**Description:** Documentar `D62` en `docs/decisions.md` (enmendando la cláusula de `D13` sobre ausencia de cierre) e implementar `clinical_lock_status` (`open | closed`, default `open`), `closed_at` y `closed_by_user_id` en `clinical_encounters` (+ `_histories`), junto con la tabla append-only `clinical_encounter_addenda`. Exponer `ClosePatientEncounter` (solo profesional propietario activo) y `AddPatientEncounterAddendum` en `encounters` y `sync`: una atención `closed` rechaza `UpdatePatientEncounter` con `409 ENCOUNTER_CLOSED`, admite adendas inmutables, conserva `InvalidatePatientEncounter` (`entered-in-error`) para `owner` exigiendo `correction_reason` obligatorio, no bloquea informes tardíos y participa en la guarda `D58` / audiencia `owner`.

**Acceptance criteria:**
- [ ] `ClosePatientEncounter` exige profesional propietario activo; tras el cierre, `UpdatePatientEncounter` devuelve `409 ENCOUNTER_CLOSED`.
- [ ] `InvalidatePatientEncounter` sobre atención `closed` solo se permite al `owner` con `correction_reason` no vacío; `AddPatientEncounterAddendum` crea registros inmutables visibles en timeline.
- [ ] `clinical_encounter_addenda` respeta confidencialidad LOPNNA (`owner` en `sync`) y bloquea escalamiento `D58` si hay adendas activas no confidenciales.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests.test_encounters_closure_addenda -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: cerrar una atención, verificar rechazo de edición, añadir una adenda y comprobar que un informe diagnóstico tardío aún puede vincularse.

**Dependencies:** C02

**Files likely touched:**
- `docs/decisions.md`
- `src/api/encounters/domain/encounters.py`
- `src/api/encounters/repository/models.py`
- `src/api/encounters/application/encounters_cases.py`
- `src/api/sync/domain/operations.py`

**Estimated scope:** M

---

## T12: Implementar exportación portable auditada (`owner`-only) en CSV streaming (anti-inyección) y JSON por paciente

**Status:** Todo

**Description:** Añadir endpoints exclusivos de `owner` (verificando dispositivo y cuenta activa, y registrando evento en `AuditEvent`) para portabilidad de datos: `GET /v1/accounts/{account_id}/exports/patients.csv` en streaming con sanitización contra *CSV/Formula Injection* (prefijando celdas que inicien en `=`, `+`, `-`, `@`, `\t`, `\r`), y `GET /v1/accounts/{account_id}/exports/patients/{patient_id}` devolviendo JSON estructurado con datos administrativos y clínicos vigentes del paciente (aclarando referencias a adjuntos binarios descargables aparte, excluyendo `entered-in-error` por defecto).

**Acceptance criteria:**
- [ ] Cualquier actor sin rol `owner` recibe `403` en ambos endpoints; toda exportación exitosa genera un registro en `AuditEvent`.
- [ ] `patients.csv` hace streaming eficiente y neutraliza intentos de *CSV/Formula Injection* en nombres, direcciones o notas.
- [ ] La exportación JSON por paciente incluye todas las secciones clínicas vigentes (incluyendo `encounter_diagnoses`, `general_physical_exams` y `clinical_encounter_addenda`) dentro del presupuesto `REQUEST_TIMEOUT_SECONDS`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests.test_account_exports -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: exportar CSV con un nombre malicioso `=CMD|...` y verificar neutralización en la salida.

**Dependencies:** T11

**Files likely touched:**
- `src/api/patients/infrastructure/exports_api.py`
- `src/api/patients/application/export_cases.py`
- `src/api/patients/domain/exports.py`
- `src/application.py`
- `tests/test_account_exports.py`

**Estimated scope:** M

---

## T13: Crear migración Alembic de Ola 3, exportar contratos `api-v1` y ejecutar compuerta completa

**Status:** Todo

**Description:** Crear la migración Alembic de Ola 3 (`clinical_lock_status`, `closed_at`, `closed_by_user_id` y tabla `clinical_encounter_addenda`), registrar DAOs en `KNOWN_DAO_NAMES`, exportar contratos `contracts/api-v1/` (`--check`) y ejecutar toda la suite de estructura, unitarias y probes PostgreSQL.

**Acceptance criteria:**
- [ ] La migración Alembic de Ola 3 aplica limpiamente sobre Ola 2 con valores por defecto `open` en atenciones previas.
- [ ] `uv run python scripts/export_contracts.py --check` pasa en verde.
- [ ] La suite de estructura (`test_*structure*.py`) y las suites unitarias del proyecto pasan sin regresiones.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: revisar `git status` y `git diff --check` confirmando árbol limpio y contratos sincronizados.

**Dependencies:** T12

**Files likely touched:**
- `migrations/versions/20261227_03_encounter_closure_addenda.py`
- `tests/test_accounts_structure.py`
- `contracts/api-v1/manifest.json`
- `contracts/api-v1/openapi.json`
- `docs/api-v1.md`

**Estimated scope:** S

---

## C03: Checkpoint Final API
- [ ] Suite completa de estructura, unitarias y PostgreSQL vivo en verde
- [ ] `uv run python scripts/export_contracts.py --check` pasa en verde
- [ ] Revisión final del usuario completada
