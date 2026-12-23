# Catálogo Completo de Hallazgos — Auditoría Integral de Pediatría (`AUD-01`–`AUD-72`)

**Fecha de auditoría:** 2026-12-23
**Alcance:** Pasada 1 + Pasada 2 en `nightingale-api` y `nightingale` (Rust / SQLite / React / TypeScript / Datasets / Migraciones / Pruebas).
**Planes propietarios:**
- API: [plan.md](file:///c:/Users/Usuario/Documents/Github/nightingale-api/tasks/P-20261223-01-pediatrics-audit-remediation-api/plan.md) (`T01`–`T14`, `C01`–`C04`)
- Escritorio: [plan.md](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261223-01-pediatrics-audit-remediation-desktop/plan.md) (`T01`–`T24`, `C01`–`C05`)

Este archivo es idéntico byte a byte en ambos repositorios. Cada entrada documenta ubicación exacta, causa raíz con todos los subcasos, cómo reproducirlo, solución esperada y cómo probar que quedó corregido (con aserciones que **fallan antes** del fix y **pasan después**).

---

## Críticos (`AUD-01`–`AUD-08`)

### AUD-01 [CRÍTICO]: `bp_tables.json` contiene umbrales del Fourth Report 2004 etiquetados como AAP 2017 CPG

**Ubicación:** `nightingale-api/src/api/analytics/domain/data/aap2017_bp/bp_tables.json:1-160`, `manifest.json:1-8`, `src/api/analytics/domain/pediatric_vitals.py:13-16`; `nightingale/src-tauri/data/aap2017_bp/bp_tables.json:1-160`, `manifest.json:1-8`, `src-tauri/src/components/clinical_records/who_lms.rs:28-31`.
**Causa raíz y detalle completo:** Ambos manifiestos declaran `AAP-2017-CPG` (`doi:10.1542/peds.2017-1904`), pero los valores numéricos coinciden con el **NHBPEP Fourth Report (2004)** (que incluía población con sobrepeso/obesidad y arroja cortes 2–4 mmHg más altos):
- Niño 3 años (P5–P95 talla): el archivo tiene P50 SBP `[86,87,89,91,93,94,95]`, P90 `[100,101,103,105,107,108,109]`, P95 `[104,105,107,109,111,112,113]`; **AAP 2017 Tabla 4** oficial: P50 `[88,89,89,90,91,92,92]`, P90 `[101,102,102,103,104,105,105]`, P95 `[106,106,107,107,108,109,109]`.
- Niño 10 años, P50 talla: archivo P90 `115/75`, P95 `119/79`; **AAP 2017**: P90 `112/74`, P95 `116/77` (+3/+2 mmHg).
- Niño 12 años, P50 talla: archivo P90 `120/76`, P95 `124/80`; **AAP 2017**: P90 `117/75`, P95 `121/78` (+3/+2 mmHg).
- Niña 3 años (P5–P95 talla): archivo P50 `[86,87,88,89,91,92,93]`, P90 `[100,100,102,103,104,106,106]`; **AAP 2017 Tabla 5**: P50 `[88,89,89,90,91,92,93]`, P90 `[102,103,104,104,105,106,107]`.
**Cómo reproducir:** Evaluar un niño de 10 años en percentil 50 de talla con PA `114/74` (o `117/77`) en `evaluate_pediatric_bp` o en `ClinicalPediatricVitalsPanel`. Actualmente `114/74` devuelve `"normal"` (debería ser `"elevated"` ≥ `112/74`) y `117/77` devuelve `"elevated"` (debería ser `"stage_1_hypertension"` ≥ `116/77`).
**Solución esperada:** Reemplazar `bp_tables.json` en API y Desktop por las Tablas 4 y 5 oficiales de Flynn et al. (*Pediatrics* 2017) y actualizar `manifest.json` con SHA-256 idéntico en ambos repos.
**Cómo probar que quedó corregido:** En `tests/test_pediatric_vitals.py` y `who_lms.rs`, afirmar múltiples celdas de Tablas 4 y 5 (niño 3a, 10a P50 `112/74`/`116/77`, 12a P50 `117/75`/`121/78`, niña 3a y 13–17a) más verificación SHA-256 cruzada entre repos (`Get-FileHash`). Confirmar que `114/74` → `"elevated"` y `117/77` → `"stage_1_hypertension"`.
**Tareas asignadas:** `API/T02`, `Desktop/T01`

### AUD-02 [CRÍTICO]: `ClinicalImmunizationSchedulePanel.tsx` envía `sourceType` inválido (crash 100% en runtime)

**Ubicación:** `nightingale/src/features/clinical/ClinicalImmunizationSchedulePanel.tsx:286`; `nightingale/src-tauri/src/components/clinical_records/domain.rs:28-34`; `nightingale/src/shared/api/clinical.ts:38`; `nightingale-api/src/api/clinical_records/domain/clinical.py:18-20`.
**Causa raíz y detalle completo:** La acción rápida *"Registrar dosis"* envía `sourceType: recordKind === "administered_here" ? "observed" : "patient_reported"`. Ninguno de esos valores pertenece al enum `SourceType` (`"patient" | "related_person" | "professional" | "external_document" | "unknown"`). TypeScript no lo detectó porque `recordImmunization` estaba tipado como `(input: unknown)`.
**Cómo reproducir:** En un paciente pediátrico, abrir la sub-pestaña *Vacunas*, pulsar *"Registrar dosis"* en cualquier fila del esquema, completar fecha/nombre y guardar (tanto `administered_here` como `reported`). Rust IPC rechaza inmediatamente con `VALIDATION_ERROR`.
**Solución esperada:** Enviar `"professional"` cuando `recordKind === "administered_here"` y `"patient"` / `"related_person"` (o `"external_document"` según elección) cuando `recordKind === "reported"`; tipar estrictamente `recordImmunization` en `src/shared/api/clinical.ts`.
**Cómo probar que quedó corregido:** Prueba conductual/esquema en `tests/ui/clinical-pediatrics.test.mjs` que valide el payload construido por el helper/componente contra el enum real `SourceType`, `pnpm exec tsc --noEmit` sin `unknown` y prueba manual/integración guardando ambas variantes (`administered_here` y `reported`) en SQLite local sin error.
**Tareas asignadas:** `Desktop/T09`

### AUD-03 [CRÍTICO]: Colisión de subcadena `"hepa"` dentro de `"hepatitis"` acredita Hepatitis A por cada dosis de Hepatitis B

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/immunization_rules.py:322-323`; `nightingale/src-tauri/src/components/clinical_records/immunization_rules.rs:492-494`.
**Causa raíz y detalle completo:** `if "hepatitis a" in name or "hepa" in name:` coincide con el prefijo de `"hepatitis"` (`h-e-p-a-t-i-t-i-s`). Toda vacuna registrada por nombre como `"Hepatitis B"` o `"Vacuna contra Hepatitis B"` sin código CVX acredita simultáneamente `hepb` **y** `hepa`.
**Cómo reproducir:** Evaluar: (1) un recién nacido día 0 con `"Hepatitis B"` sin CVX → aparece falsa alerta `min_age_not_met` para `hepa` (`<365 d`); (2) un niño ≥12m con 2 dosis de `"Hepatitis B"` sin CVX separadas ≥6 meses → `hepa` aparece `complete` (2/2) con cero protección real contra Hepatitis A.
**Solución esperada:** Sustituir el match literal `"hepa"` por coincidencia con límites de palabra (`\bhep[\s-]?a\b` o `"hepatitis a"`) en Python y Rust.
**Cómo probar que quedó corregido:** Añadir ambos casos al fixture dorado compartido `pediatric_immunization_golden.json` y ejecutarlos en `tests/test_pediatric_immunization_rules.py` y `immunization_rules.rs`. Afirmar que `"Hepatitis B"` acredita únicamente `hepb`, `hepa.valid_doses_recorded == 0` y no existe alerta de `hepa`.
**Tareas asignadas:** `API/T04`, `Desktop/T03`

### AUD-04 [CRÍTICO]: Resurrección LOPNNA de registros confidencializados en `clinical_local` tras `RemoteChange::Remove`

**Ubicación:** `nightingale/src-tauri/src/components/clinical_records/adapters/projector.rs:770-811`; `adapters/outbound.rs:103-114, 664-693, 764-803`; `application.rs:191-197, 627-684`.
**Causa raíz y detalle completo:** Cuando un asistente crea o edita localmente una atención, nota o evaluación adolescente no confidencial, se guarda una fila en `clinical_local` que nunca se borra (`DELETE FROM clinical_local` no existe). Al sincronizar, `entity_view()` la marca `confirmed = true` porque `accepted_version >= confirmed`. Si luego el propietario clasifica el registro como confidencial (`false → true`), el servidor envía `RemoteChange::Remove` al asistente; `ClinicalProjector` borra solo la vista aceptada y deja intacta `clinical_local`. En la siguiente lectura, `accepted_version` es `None`, `confirmed` vuelve a `false` y el borrador antiguo (`isAdolescentConfidential: false`) resucita como entidad `provisional` visible para el asistente — incluso después de un `reset()` de snapshot.
**Cómo reproducir:** En un SQLite de asistente, crear y aceptar `v1` de una atención/nota no confidencial (dejando su fila en `clinical_local`). Aplicar `RemoteChange::Remove` para esa entidad (o `reset()` sin la entidad). Llamar `read()` o `list()`: la entidad reaparece como `provisional` con `isAdolescentConfidential: false`.
**Solución esperada:** En `ClinicalProjector` + `outbound.rs` + `application.rs`, purgar de `clinical_local` únicamente las filas del ámbito `(account_id, user_id, device_id)` y `(entity_type, entity_key)` correspondientes a entidades confidencializables (`clinical_encounter`, `patient_note`, `pediatric_adolescent_assessment`) afectadas por `RemoteChange::Remove`, y evitar que filas ya `confirmed = true` resuciten tras un `reset()` si fueron removidas. Preservar intenciones pendientes de otros registros.
**Cómo probar que quedó corregido:** Ampliar `pediatrics_ve_tests.rs` con un caso donde `clinical_local` contiene (a) un borrador aceptado previamente y (b) un borrador pendiente editado offline antes de ser confidencializado, además de (c) una intención pendiente de otra entidad no confidencial. Tras aplicar `RemoteChange::Remove` y luego `reset()`, afirmar que (a) y (b) no aparecen en `read()`/`list()` y (c) sigue intacto.
**Tareas asignadas:** `Desktop/T02`

### AUD-05 [CRÍTICO]: Escalamiento `UpdatePatientEncounter(false → true)` expone hijos vinculados; `VAC` y emisión no re-verifican confidencialidad

**Ubicación:** `nightingale-api/src/api/encounters/application/encounters_cases.py:299-363`; `src/api/clinical_records/application/notes_cases.py:122-129, 192-203`; `src/api/clinical_records/application/pediatric_cases.py:665-670, 942-950, 1011-1022`; `src/api/clinical_records/application/timeline_cases.py:94-112`; `migrations/versions/20261221_08_clinical_timeline_confidentiality.py:123-139`; `src/api/clinical_records/application/immunizations_cases.py:464-478`; `src/api/clinical_documents/application/document_cases.py:170, 1143-1255`.
**Causa raíz y detalle completo:** Aunque crear o desclasificar registros hijos ligados a una atención **ya** confidencial se bloquea, `UpdatePatientEncounter` permite cambiar `is_adolescent_confidential` de `false → true` sin comprobar si ya existen hijos no confidenciales vinculados (`patient_notes`, `pediatric_adolescent_assessments`, `pediatric_physical_exams` [hardcodeado `is_confidential=False` en `timeline_cases.py:110`], `pediatric_development_assessments`, `pediatric_screenings`, `patient_measurements`, `patient_antecedents`, `patient_immunizations`, `declared_medications`, `clinical_documents`, `patient_charges`). Además: (1) los asistentes siguen viendo los hijos con `encounterId` apuntando a la atención confidencial y pueden consultar `/notes?encounterId=<id>`; (2) `valid_immunization_details_for_certificate` no excluye vacunas ligadas a atenciones confidenciales; (3) `emit_clinical_document` no re-verifica si `doc.encounter_id` pasó a confidencial tras crear el borrador.
**Cómo reproducir:** Crear atención no confidencial `E1`, vincularle una nota no confidencial, un examen físico, una vacuna y un borrador `parent_guidance`/`VAC`. Llamar `UpdatePatientEncounter(E1, is_adolescent_confidential=True)`. Consultar como asistente `GET /notes?encounterId=E1`, `/clinical-history`, emitir `VAC` o emitir el borrador vinculado.
**Solución esperada:** Implementar la decisión `O5` (recomendado: rechazar `false → true` con `409 INVALID_STATE_TRANSITION` listando los tipos hijos vinculados), filtrar vacunas ligadas a atenciones confidenciales en `valid_immunization_details_for_certificate`, re-verificar `encounter_id` en `emit_clinical_document` y replicar la guarda offline en Rust (`stage_two.rs`).
**Cómo probar que quedó corregido:** Nuevos tests en `tests/test_pediatric_confidentiality_isolation.py` y `tests/test_immunizations.py`/`tests/test_clinical_documents_pediatrics.py` verificando rechazo `409` al escalar con hijos vinculados (cada tipo), exclusión en `VAC`, rechazo al emitir borrador ligado a atención confidencial y paridad en `pediatrics_ve_tests.rs`.
**Tareas asignadas:** `API/T07`, `API/T08`, `Desktop/T05`

### AUD-06 [CRÍTICO]: Gráfica y tabla de `weight_for_length` grafican y muestran puntos `xUnit: "days"` como centímetros (`cm`)

**Ubicación:** `nightingale/src/features/clinical/pediatric-helpers.ts:175-182, 785-810`; `src/features/clinical/ClinicalGrowthPanel.tsx:563-565`; origen de puntos límite: `growth_cases.py:194-209`, `who_lms.rs:966-970`.
**Causa raíz y detalle completo:** Cuando una visita tiene peso pero no talla, API/Rust devuelven un punto límite con `xValue: "365"`, `xUnit: "days"`, `referenceCode: null`. `selectPlotPointsForReference` deja pasar todo `!p.referenceCode`, `buildGrowthChartGeometry` ignora `xUnit` y traza el punto en **X = 365 cm** (aplastando las bandas OMS 45–110 cm al ~18% izquierdo del SVG), y `ClinicalGrowthPanel.tsx:564` imprime literalmente `{pt.xValue} cm` → `"365 cm"`. El mismo `!p.referenceCode` también filtra puntos límite fuera de rango (p. ej. `correctedAgeDays = -46` en `who2006` o `>448 d` PMA en `intergrowth21_preterm`).
**Cómo reproducir:** En un lactante, registrar Visita 1 a 200 d (peso + longitud `70.0 cm`) y Visita 2 a 365 d (solo peso `10.1 kg`, sin longitud). Abrir la curva `Peso para la longitud / talla`. La gráfica se comprime a la izquierda con un punto en `365` y la tabla muestra `"365 cm"`.
**Solución esperada:** En `selectPlotPointsForReference`, excluir puntos con `xUnit !== "cm"` cuando el indicador sea `weight_for_length` y excluir puntos límite fuera de rango en los ejes activos (listándolos solo en aviso/tabla con su unidad real). En `ClinicalGrowthPanel.tsx`, formatear la columna usando `pt.xUnit` (`cm`, `d`, `sem EPM`) y nunca concatenar `"cm"` a ciegas.
**Cómo probar que quedó corregido:** Prueba unitaria en `tests/ui/clinical-pediatrics.test.mjs` con el escenario Visita 1 (`70.0 cm`) + Visita 2 (`xValue: "365", xUnit: "days", referenceCode: null`), afirmando que `buildGrowthChartGeometry` mantiene dominio `~45–110 cm`, no plotea `365` y que la tabla etiqueta `"365 d"` (o nota de falta de talla) y nunca `"365 cm"`.
**Tareas asignadas:** `Desktop/T13`

### AUD-07 [CRÍTICO]: Crash 100% IPC en `patients_add_patient_identifier` (`unknown field 'id'`)

**Ubicación:** `nightingale/src/shared/api/patients.ts:109-115`; `nightingale/src/features/patients/PatientEditorPage.tsx:656-662`; `nightingale/src-tauri/src/components/patients/adapters/inbound_profiles.rs:198-206`.
**Causa raíz y detalle completo:** `addPatientIdentifier` en TS exige y envía `id: identifier.id`. En Rust, `AddPatientIdentifierRequest` usa `#[serde(rename_all = "camelCase", deny_unknown_fields)]` con solo 4 campos (`patient_id`, `issuing_country`, `document_type`, `document_number`), sin `id`, porque Rust genera el UUIDv7 internamente (y `AddPatientIdentifierPayload` en `accepted-operations.schema.json` tampoco admite `id`).
**Cómo reproducir:** Abrir un paciente existente en `PatientEditorPage`, agregar cualquier documento nuevo (Cédula Escolar, Partida de Nacimiento, Cédula o Pasaporte) y pulsar Guardar. Tauri IPC rechaza con `unknown field 'id'`.
**Solución esperada:** Eliminar `id` del tipo de entrada de `addPatientIdentifier` en `src/shared/api/patients.ts` y de la llamada en `PatientEditorPage.tsx:656-662`.
**Cómo probar que quedó corregido:** Prueba de contrato/esquema en `tests/ui/patients-directory.test.mjs` verificando que el payload enviado a `patients_add_patient_identifier` coincide exactamente con las 4 claves de `AddPatientIdentifierRequest` (sin `id`), `pnpm exec tsc --noEmit` y prueba manual agregando una `school_id` a un paciente existente.
**Tareas asignadas:** `Desktop/T09`

### AUD-08 [CRÍTICO]: Fuga de historial clínico remoto entre pacientes en `ClinicalHistoryPanel.tsx`

**Ubicación:** `nightingale/src/features/clinical/ClinicalHistoryPanel.tsx:53-71`; `src/features/clinical/ClinicalRecordSectionView.tsx:167-180`.
**Causa raíz y detalle completo:** `ClinicalHistoryPanel` conserva `remoteItems`, `remoteError`, `selectedKey`, `page` y filtros en estado local sin ningún `useEffect` que los reinicie cuando cambia `patientId`, y `ClinicalRecordSectionView` lo renderiza sin `key={patientId}`.
**Cómo reproducir:** Abrir Paciente A → pestaña *Historial* → pulsar *"Consultar historial completo en línea"*. Navegar directamente a Paciente B (`seccion=history`). Los registros clínicos remotos del Paciente A siguen visibles bajo la cabecera del Paciente B hasta recargar manualmente.
**Solución esperada:** Pasar `key={patientId}` desde `ClinicalRecordSectionView.tsx` **y** resetear todo el estado remoto/selección/paginación/filtros en un `useEffect([patientId])` con contador de generación (`loadGenRef`) en `ClinicalHistoryPanel.tsx`.
**Cómo probar que quedó corregido:** Prueba conductual/guarda en `tests/ui/clinical-record.test.mjs` confirmando `key={patientId}`, reset síncrono al cambiar `patientId` y descarte de respuestas tardías; verificación manual alternando Paciente A (con historial remoto cargado) → Paciente B.
**Tareas asignadas:** `Desktop/T10`

---

## Altos (`AUD-09`–`AUD-36`)

### AUD-09 [ALTO]: Meningococo `MenACWY` acredita erróneamente dosis de `MenB` (`Bexsero`/`Trumenba`) y `Hib-MenCY`

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/immunization_rules.py:93-99, 315-324`; `nightingale/src-tauri/src/components/clinical_records/immunization_rules.rs:413, 452-462`.
**Causa raíz y detalle completo:** `_VE_CVX_TO_SERIES` mapea CVX `162` (Trumenba, MenB-FHbp), `163` (Bexsero, MenB-4C) y `148` (Hib-MenCY) — y el match por nombre mapea `"bexsero"` — a `"meningococcal"` (etiquetado `"Meningococo conjugada (MenACWY)"`). MenB no confiere inmunidad contra serogrupos A/C/W/Y.
**Cómo reproducir:** Registrar 2 dosis de `Bexsero` (`CVX 163`) o 1 `MenB` + 1 `MenACWY`. El motor marca `meningococcal` (`MenACWY`) como `complete` (2/2).
**Solución esperada:** Retirar `162`, `163`, `148` y `"bexsero"` de `meningococcal` (MenACWY) en API y Rust (y documentar si `menb` queda fuera o separado).
**Cómo probar que quedó corregido:** Casos en `pediatric_immunization_golden.json` verificando que `CVX 162`, `CVX 163`, `CVX 148` y `"Bexsero"` arrojan `0` dosis acreditadas en `meningococcal` (`MenACWY`).
**Tareas asignadas:** `API/T04`, `Desktop/T03`

### AUD-10 [ALTO]: Colapso de Hib/`CVX 110` en `dtap_hib`, colisión `"influenza"` en `"Haemophilus influenzae"`, `CVX 102` y alias VE faltantes

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/immunization_rules.py:72-82, 307-308, 350-351`; `nightingale/src-tauri/src/components/clinical_records/immunization_rules.rs:403-406, 444-447, 495-497`.
**Causa raíz y detalle completo:** (1) Hib aislado (`CVX 17/48/49`, `"Hib"`) y `DTaP-HepB-IPV` (`CVX 110`, Pediarix sin Hib) mapean a `dtap_hib`: aplicar `DTaP` + `Hib` el mismo día produce falsa alerta `min_interval_not_met` (`0 d < 28 d`) y espaciados suman hacia el tope de 5; (2) `"influenza" in name` coincide con `"Haemophilus influenzae tipo b"`, acreditando Influenza estacional; (3) `CVX 102` (`DTP-Hib-HepB`) omite `hepb`; (4) bajo `cdc_cdsi` no se mapean `"dtpa"`, `CVX 198` ni Polio aislada (`CVX 2/10/89/178/179/182`, `"polio"`/`"ipv"`/`"opv"`); (5) faltan alias VE frecuentes (`Triple bacteriana`, `Prevenar`, `Synflorix`, `CVX 177/216`, `Pentaxim`, `Priorix`, `Havrix`, `CVX 62/118`, `CVX 43`).
**Cómo reproducir:** Registrar `"Haemophilus influenzae tipo b"` sin CVX (acredita `influenza`); registrar `DTaP` + `Hib` mismo día (falsa alerta `min_interval_not_met`); registrar `CVX 198` bajo `cdc_cdsi` (0 dosis de `hepb`).
**Solución esperada:** Desacoplar Hib aislado de `dtap_hib` y quitar `CVX 110` de Hib (o evaluar serie `hib` propia); usar match que excluya `haemophilus` al detectar `influenza`; añadir `hepb` a `CVX 102`; completar mapeos `cdc_cdsi` y alias VE en Python y Rust.
**Cómo probar que quedó corregido:** Casos en `pediatric_immunization_golden.json` ejecutados en API y Rust afirmando 0 falsas colisiones y mapeo correcto de cada CVX/alias VE.
**Tareas asignadas:** `API/T04`, `Desktop/T03`

### AUD-11 [ALTO]: Intervalos mínimos planos y ausencia de reglas estratificadas por edad/dosis en inmunizaciones

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/immunization_rules.py:144-180, 441, 667-679`; `nightingale/src-tauri/src/components/clinical_records/immunization_rules.rs:100-342, 606, 907-918`.
**Causa raíz y detalle completo:** (1) HepB usa intervalo plano de 28 d sin exigir `56 d` (2→3), `112 d` (1→final) ni edad mínima `168 d` (24 sem) para la dosis final; (2) DTaP/Polio con 28 d planos permiten completar 5 dosis antes de los 7 m sin edad mínima de refuerzo (`>=12–15 m` / `>=4 a`) ni `>=6 m` antes del último refuerzo; (3) `cdc_cdsi` PCV fija `target_doses=3` en lugar de 4; (4) Varicela usa `84 d` planos (rechaza el intervalo válido de `28 d` en `>=13 a`); (5) HPV usa `target_doses=2`, `min_interval=150 d` (rechaza esquema de 3 dosis `0/1–2m/6m` en `>=15 a`); (6) `cdc_cdsi` Influenza no usa ventana móvil de 12 meses (1 dosis vitalicia marca `complete`); (7) `ve_pai_svpp` Influenza evalúa `(evaluated_on - last_dt).days <= 365`, verdadero para deltas negativos (fechas futuras).
**Cómo reproducir:** HepB a días 0/28/56/84 → `complete` indebido; 5 DTaP a 60/90/120/150/180 d → `complete`; Varicela `>=13 a` con 2 dosis a 30 d → inválida; Influenza con `occurrence_date > evaluated_on` → `complete`.
**Solución esperada:** Implementar reglas estratificadas por edad/dosis para HepB, DTaP/Polio, PCV (`cdc_cdsi` 4 dosis), Varicela `>=13 a`, HPV `>=15 a`, ventana móvil 12m en `cdc_cdsi` Influenza y guarda `0 <= delta <= 365` en `ve_pai_svpp` Influenza (Python y Rust).
**Cómo probar que quedó corregido:** Batería en `pediatric_immunization_golden.json` verificando cada uno de los 7 escenarios en Python y Rust.
**Tareas asignadas:** `API/T05`, `Desktop/T03`

### AUD-12 [ALTO]: Default `VePaiSvpp` fijo en Rust/`follow_up_suggestions`/`VAC`, fecha UTC en `inbound.rs` y deduplicación asimétrica

**Ubicación:** `nightingale/src-tauri/src/components/clinical_records/immunization_rules.rs:1012`; `adapters/inbound.rs:451`; `follow_up_suggestions.rs:248`; `immunization_rules.rs:994-995`; `nightingale-api/src/api/clinical_documents/domain/documents.py:483`; `nightingale/src/features/clinical/ClinicalImmunizationSchedulePanel.tsx:101`; `ClinicalVaccinationCertificateEditorModal.tsx:55`.
**Causa raíz y detalle completo:** (1) Rust `evaluate_local_immunization_schedule` y `follow_up_suggestions.rs` fijan `ScheduleProfile::VePaiSvpp` incluso en cuentas no-VE; (2) `inbound.rs:451` pasa `chrono::Utc::now().date_naive()` en vez de la fecha civil de `account.time_zone` (desfase 20:00–23:59 VET); (3) Rust deduplica `signals` con `BTreeSet` mientras Python no; (4) `CreateVaccinationCertificateDraftPayload.schedule_profile` tiene default `"ve_pai_svpp"` anulando el fallback por país en `document_cases.py:1221`; (5) UI fija `"ve_pai_svpp"` en ambos paneles/modales.
**Cómo reproducir:** En cuenta con `location_country = "CO"`, omitir `scheduleProfile` al evaluar vacunas o crear `VAC` → devuelve `ve_pai_svpp` en vez de `cdc_cdsi`. Evaluar localmente a las 21:00 VET en el día 104 de un lactante (rotavirus) → evalúa como día 105.
**Solución esperada:** Leer `location_country == "VE"` para decidir el default en Rust, API `VAC`, `follow_up_suggestions.rs` y UI; pasar fecha civil de `account.time_zone` en `inbound.rs`; deduplicar señales de forma idéntica en Python y Rust.
**Cómo probar que quedó corregido:** Tests con cuenta `location_country = "CO"` (`cdc_cdsi`) y `"VE"` (`ve_pai_svpp`) en `test_clinical_documents_pediatrics.py`, `immunization_rules.rs` y `tests/ui/clinical-pediatrics.test.mjs`, más test de reloj a `2026-12-22T01:00:00Z` (`2026-12-21` VET).
**Tareas asignadas:** `API/T05`, `API/T08`, `Desktop/T03`, `Desktop/T09`, `Desktop/T12`

### AUD-13 [ALTO]: Desfase UTC vs. zona horaria de cuenta en `who_lms.rs`, `anesthetic_ceiling.rs`, `follow_up_suggestions.rs` y `/analytics/series`

**Ubicación:** `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:724, 736, 1079, 2158, 2172, 2192, 2212, 2259`; `stage_two.rs:987`; `anesthetic_ceiling.rs:373`; `follow_up_suggestions.rs:94-95, 184`; `nightingale-api/src/api/analytics/application/clinical_cases.py:55`.
**Causa raíz y detalle completo:** API `growth_cases.py` convierte `measured_at` a la zona de la cuenta (`America/Caracas`, UTC-4), mientras Rust corta `.chars().take(10)` (fecha UTC) y usa `Utc::now().date_naive()`, y `stage_two.rs:987`/`who_lms.rs:628-635` ordenan timestamps RFC3339 lexicográficamente (rompe con offsets mixtos). En API, `/analytics/series` (`clinical_cases.py:55`) usa `row.measured_at.date()` en UTC.
**Cómo reproducir:** Registrar peso a las `2026-12-21T23:55:00-04:00` (`2026-12-22T03:55:00Z`) y longitud a las `2026-12-21T19:55:00-04:00` (`2026-12-21T23:55:00Z`). API los empareja en el mismo día `2026-12-21`; Rust no los empareja y calcula `age_days` +1.
**Solución esperada:** Convertir todos los instantes RFC3339 a `account.time_zone` usando `chrono_tz` (o parser de offset/zona existente) en Rust y `.astimezone(tz)` en `clinical_cases.py`, y ordenar por instante parseado en `stage_two.rs`/`who_lms.rs`.
**Cómo probar que quedó corregido:** Tests en `tests/test_clinical_series.py` y `who_lms.rs` / `pediatric_dentistry_tests.rs` con timestamps a las `23:30-04:00` (`03:30Z` del día siguiente) y cumpleaños `4a`/`12a` en esa franja, verificando paridad exacta API↔Rust.
**Tareas asignadas:** `API/T02`, `Desktop/T04`

### AUD-14 [ALTO]: Rust `who_lms.rs` sella bandas `intergrowth21_preterm` con metadatos OMS cuando `points` está vacío

**Ubicación:** `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:1057-1071, 1129-1139` vs `growth_cases.py:157-159, 300-309, 368-375`.
**Causa raíz y detalle completo:** Con `seen_ref_codes` vacío, Rust inicializa `reference_version = Some(WHO_LMS_VERSION)` y `reference_sha256 = Some(WHO_LMS_DATASET_SHA256)`. Luego la línea 1129 solo sobrescribe esos metadatos si `reference_version.is_none() || seen_ref_codes.len() > 1`, condición siempre `false` con 0 puntos. Además, con `include_reference_bands = false` y 0 puntos devuelve `Some(WHO_*)` en vez de `None`.
**Cómo reproducir:** Invocar `compute_local_growth` para un prematuro de 32 semanas con 0 mediciones y `include_reference_bands = true`. Devuelve bandas `intergrowth21_preterm` con `reference_code: None`, `reference_version = WHO_LMS_VERSION` y SHA-256 de OMS.
**Solución esperada:** Inicializar `reference_version`/`reference_sha256` como `None` cuando `seen_ref_codes` está vacío y poblarlos únicamente desde la referencia real elegida para las bandas (igual que `growth_cases.py`).
**Cómo probar que quedó corregido:** Test unitario en `who_lms.rs` con `points = []` para: (a) prematuro `include_reference_bands = true` (`intergrowth21_preterm` + SHA-256 IG-21st); (b) a término `true` (`who2006`/`who2007`); (c) `false` (todos `None`).
**Tareas asignadas:** `Desktop/T04`

### AUD-15 [ALTO]: Verificación SHA-256 en Rust no normaliza CRLF→LF y falta `.gitattributes`

**Ubicación:** `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:111, 243, 1511` vs `nightingale-api/src/api/analytics/domain/references.py:194, 448` y `pediatric_vitals.py:61`.
**Causa raíz y detalle completo:** Python reemplaza `\r\n → \n` antes de calcular SHA-256; Rust hashea `include_bytes!()` en crudo y ningún repositorio tiene `.gitattributes` forzando LF en `data/**/*.txt` / `*.json`. Un checkout Windows con `core.autocrlf=true` rompe todo crecimiento y PA local en runtime con `INTERNAL_ERROR: SHA-256 inválido`.
**Cómo reproducir:** Convertir un archivo `who_lms/*.txt` o `bp_tables.json` a CRLF y compilar/ejecutar tests de `who_lms.rs`: falla la verificación SHA-256.
**Solución esperada:** Añadir `.gitattributes` con `eol=lf` para datasets en ambos repos **y** normalizar `\r\n → \n` en los verificadores SHA-256 de `who_lms.rs`.
**Cómo probar que quedó corregido:** Test en `who_lms.rs` que pase un buffer con `\r\n` a la función de verificación SHA-256 esperando `Ok`, más comprobación de `.gitattributes` en ambos repos.
**Tareas asignadas:** `API/T02`, `Desktop/T01`, `Desktop/T04`

### AUD-16 [ALTO]: Eje X invertido en SVG para punto único negativo y bandas colapsadas/desfasadas en series mixtas

**Ubicación:** `nightingale/src/features/clinical/pediatric-helpers.ts:195-199, 836-840`; `nightingale-api/src/api/analytics/application/growth_cases.py:322-367`; `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:1084-1126`.
**Causa raíz y detalle completo:** (1) `if (minAge === maxAge) { minAge = Math.max(0, minAge - 1); maxAge = maxAge + 1; }` produce `minAge = 0 > maxAge = -45` para un punto único con `xValue = "-46"`, invirtiendo el eje X y trazando fuera del SVG (`toX = 726.6 > 712`); (2) en series que cruzan `who2006` (<5a) → `who2007` (≥5a), API/Rust emiten bandas solo del tramo `who2007` (aplastadas al ~9% derecho); (3) en `weight_for_length` cruzando los 24m (`<=730 d` acostado vs `>730 d` de pie), se emiten solo bandas de `height` (65–120 cm), dejando `<65 cm` fuera y desfasando `0.7 cm`.
**Cómo reproducir:** (1) Punto único `xValue = "-46"` sin bandas en `buildGrowthChartGeometry`; (2) Tomas a 365 d y 2190 d en `read_growth`; (3) Tomas `weight_for_length` a `55 cm` (90 d) y `90 cm` (900 d).
**Solución esperada:** Cambiar `Math.max(0, minAge - 1)` a `minAge - 1` (o clamp coherente cuando `minAge < 0`) en `buildGrowthChartGeometry`; devolver/renderizar segmentos de banda por referencia/tipo de medición o limitar explícitamente la ventana visible al tramo activo de la curva (`who2006` vs `who2007` y `length` vs `height`).
**Cómo probar que quedó corregido:** Tests unitarios en `test_who_growth.py`, `who_lms.rs` y `tests/ui/clinical-pediatrics.test.mjs` cubriendo los 3 casos exactos (`minAge < maxAge` y `plotLeft <= toX <= plotRight`, cobertura completa en 365 d → 2190 d y separación `length`/`height` en 24m).
**Tareas asignadas:** `API/T03`, `Desktop/T04`, `Desktop/T13`

### AUD-17 [ALTO]: Curvas CDC 2–20 años faltantes sin decisión formal (y PA AAP 2017 usa talla CDC 2000)

**Ubicación:** `nightingale-api/docs/specialty-clinical-domains.md:196-200, §8.1, §8.3`; `src/api/analytics/domain/references.py`; `growth_cases.py:618`; `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:2254`.
**Causa raíz y detalle completo:** La investigación estipula tablas oficiales **CDC 2–20 años**, pero no existen en API, Rust ni UI, y `decisions.md` (`D32`/`D51`) nunca registró su descarte ni diferimiento. Además, la guía AAP 2017 indexa percentiles de talla usando **CDC 2000**, mientras Nightingale usa OMS.
**Cómo reproducir:** Buscar `cdc2000` / `cdc_lms` en ambos repositorios y revisar `decisions.md` `D32`–`D53`: no existe ni dataset ni decisión explícita.
**Solución esperada:** Resolver `O1` en `T01`/`C01`: implementar tablas oficiales CDC 2–20 años con SHA-256 (conectando talla CDC 2000 en PA AAP 2017) **o** diferir formalmente en `D54` con nota clínica explícita en PA AAP 2017.
**Cómo probar que quedó corregido:** Si se implementa: test SHA-256 y oráculo CDC SAS/R (`<=0.0001`) en `test_who_growth.py` y `who_lms.rs`. Si se difiere: verificación de decisión `D54` y nota informativa visible en respuesta/UI de PA pediátrica.
**Tareas asignadas:** `API/T01`, `API/T06`, `Desktop/T04`

### AUD-18 [ALTO]: Dosificación ponderal: coma decimal rompe guardado, redondeo `0.5 ml` (±33%), frecuencia errónea y sin gotas

**Ubicación:** `nightingale/src/features/clinical/ClinicalPrescriptionEditorModal.tsx:145-146`; `pediatric-dosing-helpers.ts:94, 229-231, 340-349`; `ClinicalPediatricDosingCalcFieldset.tsx:235-251`; `nightingale-api/src/api/clinical_documents/domain/prescriptions.py:37-38`; `nightingale/src-tauri/src/components/clinical_documents/domain.rs:940`.
**Causa raíz y detalle completo:** (1) `computePediatricDosing` acepta coma española (`"12,5"`), pero `toPayloadItems` envía `"12,5"` crudo a Rust `f64::parse` y Pydantic `Decimal`, que lo rechazan; (2) el redondeo cambia de `0.1 ml` a `0.5 ml` en `>= 0.5 ml` (`0.75 ml → 1.0 ml`, **+33.3%**; `0.74 ml → 0.5 ml`, **-32.4%**); (3) `Math.round(24 / dosesPerDay)` convierte `5` tomas/día en `"cada 5 horas"` y `10` tomas/día en `"cada 2 horas"` (12x/día = **+20%**); (4) `"1 días"` en plural y `frequency` queda vacío; (5) falta soporte de **gotas** estipulado en `specialty-clinical-domains.md` §5.4.
**Cómo reproducir:** Calcular peso `"12,5"`, volumen `0.75 ml`, `10` tomas/día, `durationDays = 1` y pulsar *"Aplicar al medicamento"* + Guardar borrador.
**Solución esperada:** Normalizar comas a punto en `toPayloadItems`; mantener paso de `0.1 ml` al menos hasta `2.0–5.0 ml` (para jeringa oral); usar texto exacto de frecuencia cuando `24 % dosesPerDay !== 0` (p. ej. `"5 tomas al día"`), singular `"1 día"` y rellenar `frequency`; añadir modo/conversión a **gotas** (`gotas/ml`).
**Cómo probar que quedó corregido:** Tests unitarios en `tests/ui/clinical-pediatrics.test.mjs`: `"12,5"` serializa `"12.5"`, `0.75 ml` no redondea a `1.0 ml`, `10` tomas/día no produce `"cada 2 horas"`, `durationDays = 1` produce `"1 día"`, y conversión `gotas/ml` exacta.
**Tareas asignadas:** `Desktop/T14`

### AUD-19 [ALTO]: PDF de récipe omite base ponderal y preview de Escritorio filtra posología en Copia Farmacia

**Ubicación:** `nightingale-api/src/api/clinical_documents/application/prescription_templates.py:53-74`; `nightingale/src/features/clinical/ClinicalDocumentPreview.tsx:346, 397-412, 429`.
**Causa raíz y detalle completo:** `_patient_item_block` nunca renderiza `weight_kg_basis`, `mg_per_kg_basis` ni `dose_basis_mode` en el PDF copia paciente (aunque sí se persisten). Inversamente, `ClinicalDocumentPreview.tsx` muestra `item.dosageInstructions` (L346) y `doc.generalInstructions` (L429) dentro de la pestaña **"Copia farmacia"**, violando `D29`.
**Cómo reproducir:** Emitir/previsualizar un récipe pediátrico con `weightKgBasis="14"`, `mgPerKgBasis="50"`, `doseBasisMode="per_day"`, `dosageInstructions="5 ml cada 8 h"` y `generalInstructions="Control febril"`: el PDF paciente omite `14 kg / 50 mg/kg/día` y el preview farmacia muestra posología e indicaciones.
**Solución esperada:** Imprimir base ponderal (`weight_kg_basis`, `mg_per_kg_basis`, `dose_basis_mode`) en la copia paciente del PDF y eliminar `dosageInstructions` e `generalInstructions` de la vista *"Copia farmacia"* en `ClinicalDocumentPreview.tsx`.
**Cómo probar que quedó corregido:** Test de texto extraído del PDF en `tests/test_prescription_rendering.py` / `test_clinical_documents_pediatrics.py` afirmando presencia en copia paciente y ausencia en farmacia; test en `tests/ui/clinical-pediatrics.test.mjs` verificando que el render de copia farmacia excluye ambos campos.
**Tareas asignadas:** `API/T09`, `Desktop/T14`

### AUD-20 [ALTO]: PDFs anulados o sustituidos sirven caché antiguo sin marca `"ANULADO"`/`"SUSTITUIDO"`

**Ubicación:** `nightingale-api/src/api/clinical_documents/application/artifact_cases.py:92-93, 219-227`; `src/api/clinical_documents/application/history_cases.py:130-156, 216-243`; `template_common.py:42-46`.
**Causa raíz y detalle completo:** Una vez renderizado un PDF en estado `issued` (`artifact.status == "ready"`), anular o sustituir el documento nunca invalida ni regenera el artefacto. Las descargas posteriores devuelven el PDF viejo sin marca de agua (`status_watermark()` queda código muerto).
**Cómo reproducir:** Emitir `REC`/`VAC`, descargar su PDF (`artifact.status = "ready"`), anular el documento (`void_clinical_document`) y volver a descargar el PDF: no aparece `"ANULADO"`.
**Solución esperada:** En `history_cases.py` (al anular/sustituir) invalidar o marcar `stale` el artefacto previo; en `artifact_cases.py`, si el estado del documento no coincide con el estado con el que se renderizó el caché, regenerar el PDF con `"ANULADO"`/`"SUSTITUIDO"`.
**Cómo probar que quedó corregido:** Test en `tests/test_clinical_documents_pediatrics.py` / `test_document_artifacts.py`: renderizar emitido → anular → volver a descargar → afirmar bytes nuevos distintos y presencia de `"ANULADO"` (y análogo para `"SUSTITUIDO"`).
**Tareas asignadas:** `API/T08`, `API/T09`

### AUD-21 [ALTO]: `active_responsible_guardian_summary` ordena por atributo ORM inexistente `created_at`

**Ubicación:** `nightingale-api/src/api/patients/application/contacts_cases.py:124` vs `src/api/patients/repository/models.py:72`.
**Causa raíz y detalle completo:** Se ordena usando `str(getattr(pair[0], "created_at", ""))`, pero `PatientContactRelationship` hereda `Date` cuya columna real es **`date_added`**. En producción siempre evalúa `""` rompiendo el desempate determinista del representante más antiguo (oculto por mocks con `SimpleNamespace(created_at=...)`).
**Cómo reproducir:** Tener dos representantes legales activos en una relación ORM real con distinto `date_added` y emitir `VAC`: `getattr(..., "created_at", "")` devuelve `""` para ambos.
**Solución esperada:** Cambiar `"created_at"` por `"date_added"` (con tie-breaker secundario determinista por `contact_person_id`).
**Cómo probar que quedó corregido:** Test en `tests/test_patients.py` / `test_clinical_documents_pediatrics.py` usando instancias con `date_added` real (sin `created_at`) verificando que siempre gana el vínculo más antiguo.
**Tareas asignadas:** `API/T08`

### AUD-22 [ALTO]: Contradicción `D46` vs. código — `parent_guidance` permitido en Patient Hub

**Ubicación:** `nightingale-api/src/api/clinical_documents/application/patient_cases.py:139-146, 257, 353`; `domain/documents.py:617-618`; `nightingale-api/docs/decisions.md:493`; `nightingale/src-tauri/src/components/clinical_documents/application/artifacts_grants.rs:12-23`; `nightingale/src/features/clinical/document-helpers.ts:62-67`.
**Causa raíz y detalle completo:** `VAC` y `CON` están bloqueados en Hub en las 3 capas, pero `parent_guidance` sí permite `patient_document_grants` y expone `safety_netting_notes` / `anticipatory_guidance_notes` en `PatientClinicalDocumentView`, contradiciendo `D46` (*"con exclusión estricta de `informed_consent` `CON` y `parent_guidance` según `D35`/`D40`"*).
**Cómo reproducir:** Emitir `parent_guidance` e invocar `issue_document_grant` (API) o `canShareDocumentInHub("parent_guidance")` (UI): devuelve éxito / `true`.
**Solución esperada:** Resolver `O3` en `T01`/`C01` (recomendado: bloquear `parent_guidance` en `patient_cases.py`, `documents.py`, `artifacts_grants.rs` y `document-helpers.ts` alineando con `D46`).
**Cómo probar que quedó corregido:** Tests en `tests/test_clinical_documents_pediatrics.py`, `clinical_documents` Rust y `tests/ui/clinical-pediatrics.test.mjs` verificando la política aprobada en `O3` (con `409` en grant y `false` en UI si se bloquea).
**Tareas asignadas:** `API/T01`, `API/T08`, `API/T09`, `Desktop/T07`, `Desktop/T14`

### AUD-23 [ALTO]: `mg_per_kg_basis` sin cota causa overflow `NUMERIC(8,3)` en PostgreSQL

**Ubicación:** `nightingale-api/src/api/clinical_documents/domain/prescriptions.py:40`; `migrations/versions/20261213_03_pediatric_prescriptions_and_deliverables.py:53`; `nightingale/src-tauri/src/components/clinical_documents/domain.rs:930-954`.
**Causa raíz y detalle completo:** Ni Pydantic ni Rust acotan el límite superior de `mg_per_kg_basis`, pero la columna PostgreSQL es `NUMERIC(8, 3)` (máx. `99999.999`). Valores `>= 100000` pasan validación y lanzan `NumericValueOutOfRange` → `DAOError` → `retryable_failure`, envenenando la cola de reintentos.
**Cómo reproducir:** Enviar `CreatePrescriptionDraft` con `mgPerKgBasis: "100000"` en Rust o API: pasa validación de dominio y falla en PostgreSQL.
**Solución esperada:** Añadir `le=Decimal("99999.999")` en `prescriptions.py` y `max_val: Some(99999.999)` en `clinical_documents/domain.rs`.
**Cómo probar que quedó corregido:** Tests unitarios API y Rust afirmando `VALIDATION_ERROR` para `"100000"` y aceptación para `"99999.999"`, más comprobación en PG vivo (`API/T14`).
**Tareas asignadas:** `API/T10`, `Desktop/T07`

### AUD-24 [ALTO]: Submódulo `neonatology` es un flag 100% muerto en API, Rust y UI

**Ubicación:** `nightingale-api/src/core/constants.py:50, 57`; `src/api/accounts/domain/accounts.py:113, 555-583`; `nightingale/src-tauri/src/components/account/domain.rs:149-185`; `src/features/clinical/record-helpers.ts:254, 298`; `src/features/inventory/InventoryTemplatesModal.tsx:31`.
**Causa raíz y detalle completo:** `neonatology` aparece únicamente en enums/catálogos/onboarding (incluso en `InventoryTemplatesModal.tsx:31` es redundante porque exige `pediatrics`). No existe `has_neonatology_module()` ni ningún endpoint, curva (`intergrowth21_preterm`), tamizaje neonatal o vista clínica que cambie al activarlo o desactivarlo.
**Cómo reproducir:** Activar y desactivar `neonatology` en una cuenta con `pediatrics` activo: el comportamiento de API, Rust y UI es idéntico.
**Solución esperada:** Resolver `O2` en `T01`/`C01`: darle gating/énfasis real (`has_neonatology_module()`) en curvas INTERGROWTH-21st / tamizajes neonatales **o** retirarlo/deprecarlo limpiamente en `D54`.
**Cómo probar que quedó corregido:** Tests en `tests/test_accounts.py`, `test_pediatric_development_api.py` y `who_lms.rs` verificando el comportamiento real acordado en `O2` al alternar `neonatology`.
**Tareas asignadas:** `API/T01`, `API/T06`, `Desktop/T04`

### AUD-25 [ALTO]: Hitos estructurados VPCD y funciones ejecutivas (`0–9a`) completamente sin cablear en UI

**Ubicación:** `nightingale/src/shared/api/clinical.ts:1568-1600`; `src/features/clinical/ClinicalPediatricDevelopmentPanel.tsx:230-245, 460-513`; `src/features/clinical/ClinicalPediatricVpcdPanel.tsx:66-78, 174`.
**Causa raíz y detalle completo:** API y Rust implementaron `milestones_achieved_codes`, `milestones_pending_codes` y `executive_function_notes` (`0–9 a`), pero los DTOs TypeScript los omiten; `handleSaveDevelopment` no los envía, la tabla no los muestra y `ClinicalPediatricVpcdPanel` los aplana a texto libre en `summaryNotes` sin permitir marcar pendientes y ocultando funciones ejecutivas para `<6 a`.
**Cómo reproducir:** Registrar hitos desde `ClinicalPediatricVpcdPanel` en un niño de 4 años: no existe campo de funciones ejecutivas ni opción de pendientes, y el payload enviado carece de los 3 campos estructurados.
**Solución esperada:** Añadir los 3 campos a `PediatricDevelopmentState`/`NewPediatricDevelopmentInput` en `clinical.ts`, capturar logros y pendientes por separado + `executiveFunctionNotes` para `0–9 a` en `ClinicalPediatricVpcdPanel` y `ClinicalPediatricDevelopmentPanel`, y mostrarlos en tabla/detalle.
**Cómo probar que quedó corregido:** Prueba conductual/esquema en `tests/ui/clinical-pediatrics.test.mjs` verificando que el guardado envía `milestonesAchievedCodes`, `milestonesPendingCodes` (disjuntos) y `executiveFunctionNotes`, y que `0–9 a` muestra el campo de funciones ejecutivas.
**Tareas asignadas:** `Desktop/T09`, `Desktop/T16`

### AUD-26 [ALTO]: Violación `R17` en Neurodesarrollo (4 esferas como `"expected"`) y falta de banderas rojas 4/9/12/18/24m

**Ubicación:** `nightingale/src/features/clinical/ClinicalPediatricDevelopmentPanel.tsx:96-99, 145-148, 246-249`; `nightingale-api/src/api/clinical_records/application/pediatric_cases.py:94-98`; `nightingale/src-tauri/src/components/clinical_records/pediatric_development.rs:116-118`; `pediatric-helpers.ts:1177-1240`.
**Causa raíz y detalle completo:** (1) El modal inicializa y reinicia `grossMotor`, `fineMotor`, `languageHearing` y `socialAdaptive` en `"expected"` en vez de `"not_evaluated"`, guardando silenciosamente esferas no evaluadas como normales (`R17`); (2) `red_flag_signal` en API y Rust solo comprueba `regression_detected` e ignora la ausencia de hitos críticos a los **4, 9, 12, 18 y 24 meses** exigidos en `specialty-clinical-domains.md:106`.
**Cómo reproducir:** Abrir modal de Neurodesarrollo, evaluar solo lenguaje y guardar → las otras 3 esferas se guardan `"expected"`. Registrar un lactante de 18m sin hitos críticos de lenguaje/marcha y `regression_detected = false` → `red_flag_signal = false`.
**Solución esperada:** Cambiar el default UI a `"not_evaluated"` en las 4 esferas; definir hitos críticos por edad (4, 9, 12, 18, 24 m) y encender `red_flag_signal` (informativo no bloqueante) cuando falten hitos críticos o exista regresión en API, Rust y UI.
**Cómo probar que quedó corregido:** Tests en `tests/test_pediatric_development_api.py`, `pediatric_development.rs` y `tests/ui/clinical-pediatrics.test.mjs` verificando default `"not_evaluated"` y `red_flag_signal = true` ante hito crítico ausente a 4/9/12/18/24m sin regresión.
**Tareas asignadas:** `API/T10`, `Desktop/T05`, `Desktop/T16`

### AUD-27 [ALTO]: Trampa clínica `PHQ-9A` ítem 9 / `EPDS` ítem 10, instrumentos faltantes (`Denver II`/`PEDS`/30m), `ASQ-3`, decimales y `riskBand` UI

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/pediatric_development.py:18-32, 52, 76-102, 225`; `nightingale/src-tauri/src/components/clinical_records/pediatric_development.rs:152-183, 212-238`; `src/features/clinical/pediatric-helpers.ts:957-1053, 1118-1164`; `ClinicalPediatricDevelopmentPanel.tsx:793-799`.
**Causa raíz y detalle completo:** (1) API y Rust **bloquean** guardar `risk_band = "high"` o `"refer"` si `PHQ-9A <= 4` o `EPDS < 10`, impidiendo escalar riesgo inmediato ante ideación suicida/autolesiva positiva (ítem 9 / ítem 10) con puntaje total bajo; (2) faltan `denver_ii`, `peds` y la visita VPCD de **30 meses** (`specialty-clinical-domains.md:107`); (3) `ASQ-3` se modela como un total único `0–300` (clínicamente 5 dominios `0–60`) y UI tiene `maxScore: null`; (4) instrumentos enteros (`M-CHAT-R/F`, `PHQ-9A`, `EPDS`) aceptan decimales (`2.5`); (5) `newborn_pulse_ox` y `hemoglobin_12m` aceptan hasta `9999.99`; (6) UI ofrece las 6 bandas para todo instrumento con default `"low"` y no sincroniza/valida contra el puntaje.
**Cómo reproducir:** Guardar `PHQ-9A` puntaje `2` con `risk_band = "high"` (rechazado); guardar `M-CHAT-R/F` puntaje `2.5` (aceptado); guardar `newborn_pulse_ox` `150` (aceptado).
**Solución esperada:** Aplicar `O4` (`T01`/`C01`): permitir `high`/`refer` en `PHQ-9A`/`EPDS` independientemente del puntaje total; añadir `denver_ii`, `peds`, control 30m y 5 áreas opcionales `asq3`; exigir enteros en escalas enteras; acotar `pulse_ox` (`0..100`) y `hemoglobin_12m` (`0..30`); restringir/sincronizar `riskBand` en UI.
**Cómo probar que quedó corregido:** Tests en `tests/test_pediatric_development_domain.py`, `pediatric_development.rs` y `tests/ui/clinical-pediatrics.test.mjs` verificando aceptación de `PHQ-9A=2/high`, `EPDS=5/refer`, rechazo de `2.5` y `pulse_ox=105`, y bandas UI válidas por instrumento.
**Tareas asignadas:** `API/T01`, `API/T10`, `Desktop/T05`, `Desktop/T16`

### AUD-28 [ALTO]: Tarjetas de Examen Físico y Adolescencia ocultan hallazgos registrados en modo solo lectura / desactivado

**Ubicación:** `nightingale/src/features/clinical/ClinicalPediatricAdolescentPanel.tsx:369-431`; `src/features/clinical/ClinicalPediatricPhysicalExamPanel.tsx:385-470`.
**Causa raíz y detalle completo:** Las tarjetas de Adolescencia solo imprimen nombres de dominios HEADSSS (ninguna de las 7 notas textuales) y omiten `menstrualCycleNotes`. Las tarjetas de Examen Físico omiten todas las notas de los 8 sistemas (aun `abnormal`) y los 4 reflejos arcaicos. Cuando `canWrite`/`canCreate` es `false` (solo lectura o módulo desactivado), el botón *Editar* desaparece y no existe *"Ver detalle"*, violando `D31`/`D52`.
**Cómo reproducir:** Guardar un examen físico con notas anormales y reflejos, o una evaluación adolescente con textos HEADSSS; desactivar el módulo o abrir como usuario `read`: no hay forma de leer esas notas en UI.
**Solución esperada:** Añadir acción/modal *"Ver detalle"* (solo lectura) en ambos paneles accesible incluso con módulo desactivado o permiso `read`, mostrando todos los campos guardados (8 notas, 4 reflejos, 7 notas HEADSSS, `menstrualCycleNotes`, Tanner completo).
**Cómo probar que quedó corregido:** Prueba en `tests/ui/clinical-pediatrics.test.mjs` y verificación manual con módulo desactivado comprobando lectura completa de notas/reflejos/HEADSSS sin controles de escritura.
**Tareas asignadas:** `Desktop/T16`

### AUD-29 [ALTO]: Medicina del Adolescente sin adaptación por `sexAtBirth`, sin validación cronológica/FUM futura y con `f64` vs `Decimal(4,2)`

**Ubicación:** `nightingale/src/features/clinical/ClinicalPediatricAdolescentPanel.tsx:20-29`; `nightingale-api/src/api/clinical_records/domain/pediatric_adolescent.py:49-85`; `nightingale/src-tauri/src/components/clinical_records/pediatric_adolescent.rs:161-200`; `pediatric-helpers.ts:1410-1474`.
**Causa raíz y detalle completo:** (1) UI no recibe `sexAtBirth` ni `birthDate`: muestra *Telarquia/Menarquia/FUM* a varones y *Vol. testicular* a niñas; (2) API, Rust y UI aceptan `menarche_age_years < thelarche_age_years`, edades de hitos > edad actual del paciente y `last_menstrual_period_date` futura (`2099-12-31`) o pre-nacimiento; (3) el mínimo `4.0` bloquea registrar telarquia/pubarquia precoz en `1–3 a`; (4) Rust acepta decimales arbitrarios (`12.345`, `1e1`) vs API `Decimal(4,2)`.
**Cómo reproducir:** Abrir Adolescencia en un varón (muestra Menarquia/FUM); guardar `menarche=7`, `thelarche=14`, `LMP="2099-12-31"` y `thelarche=12.345` en Rust.
**Solución esperada:** Pasar `sexAtBirth`/`birthDate` a `ClinicalPediatricAdolescentPanel` y adaptar campos/etiquetas; validar orden cronológico, FUM no futura/post-nacimiento, permitir desde `>= 0` (o `>= 1` según estándar) para pubertad precoz y aplicar validación exacta `Decimal(4,2)` en Rust.
**Cómo probar que quedó corregido:** Tests en `tests/test_pediatric_development_domain.py`, `pediatrics_ve_tests.rs` y `tests/ui/clinical-pediatrics.test.mjs` verificando rechazo de `menarche < thelarche`, FUM futura y `12.345`, aceptación de telarquia precoz `2.5 a`, y adaptación visual por sexo.
**Tareas asignadas:** `API/T10`, `Desktop/T06`, `Desktop/T16`

### AUD-30 [ALTO]: Revelación de metadatos LOPNNA en hoja impresa, falta de advertencia al incluir y anexo adolescente truncado

**Ubicación:** `nightingale/src/features/clinical/ClinicalHistorySheet.tsx:774-778`; `ClinicalHistoryPrintModal.tsx:359-371`; `ClinicalHistoryAnnexes.tsx:251-265`.
**Causa raíz y detalle completo:** (1) Con `includeConfidential = false`, la hoja impresa (y `.ch-print-portal`) imprime literalmente `"Se omitieron registros confidenciales en esta impresión."`, revelando a padres o terceros la existencia de registros confidenciales del adolescente; (2) activar *"Incluir registros confidenciales LOPNNA"* no muestra aviso/confirmación ni advertencia impresa; (3) `ClinicalHistoryAnnexes.tsx` solo imprime `assessedAt`, `tannerBreastGenital`, `tannerPubicHair` y `summaryNotes`, omitiendo `tannerTesticularVolumeMl`, hitos gineco-obstétricos y las 7 notas HEADSSS (y usa `!== null` en vez de `!= null`).
**Cómo reproducir:** Imprimir historia de un adolescente con registros confidenciales teniendo el toggle apagado (aparece el texto delator sobre el papel) y encendido (sin aviso y anexo incompleto).
**Solución esperada:** Mover el aviso de omisión exclusivamente a la barra `.no-print` del modal; añadir banner de advertencia/confirmación (y marca de confidencialidad) cuando `includeConfidential = true`; completar el anexo adolescente con todos los campos usando `!= null`.
**Cómo probar que quedó corregido:** Tests en `tests/ui/clinical-record.test.mjs` verificando que `ClinicalHistorySheet` no emite `"Se omitieron registros confidenciales"` y que el anexo incluye volumen testicular, hitos gineco-obstétricos y los 7 campos HEADSSS.
**Tareas asignadas:** `Desktop/T15`

### AUD-31 [ALTO]: Bypass LOPNNA `<18` en `profile_bookable` para menores `own_document` sin representante legal

**Ubicación:** `nightingale-api/src/api/patients/application/patients_cases.py:130-150`.
**Causa raíz y detalle completo:** `profile_satisfies` exige representante legal activo para todo `<18 a` (incluso con `own_document` + teléfono propio, `D48`), pero `profile_bookable` (usado al reservar citas) solo verifica `is_minor_on` cuando `identification_basis == "minor_without_document"`.
**Cómo reproducir:** Crear menor de 15 años con `identification_basis="own_document"`, cédula y teléfono propio, sin representante legal activo, e invocar `profile_bookable` / reserva de cita: devuelve `True`.
**Solución esperada:** Exigir representante legal activo con teléfono en `profile_bookable` siempre que `is_minor_on(birth_date, day)` sea `True`, sin importar `identification_basis`.
**Cómo probar que quedó corregido:** Test en `tests/test_patients.py` afirmando `profile_bookable(...) is False` para un menor de 15 años con `own_document` sin tutor activo y `True` cuando sí lo tiene.
**Tareas asignadas:** `API/T07`

### AUD-32 [ALTO]: Selectores de atención en 8 modales exponen atenciones confidenciales (y `entered-in-error` en Rx/Órdenes)

**Ubicación:** `ClinicalParentGuidanceEditorModal.tsx:89-95`, `ClinicalInformedConsentEditorModal.tsx:82-88`, `ClinicalPrescriptionEditorModal.tsx:857-865`, `ClinicalDiagnosticOrderEditorModal.tsx:513-521`, `ClinicalBackgroundModals.tsx:100-106`, `ClinicalMeasurementModals.tsx:66-72`, `ClinicalMedicationModals.tsx:66-72`, `ClinicalEditorPage.tsx:785-792` (y verificar `ClinicalVaccinationCertificateEditorModal.tsx:73-79`, `ClinicalPediatricVisitModal.tsx`).
**Causa raíz y detalle completo:** Ninguno filtra `isAdolescentConfidential === true` (y Rx/Órdenes tampoco filtran `entered-in-error`). En `ParentGuidance`/`VAC` expone motivos confidenciales en flujos para padres; en todos crea borradores offline que API rechaza permanentemente en sync (`include_confidential=False`).
**Cómo reproducir:** Como titular, crear una atención confidencial adolescente; abrir cualquiera de los 8 modales → la atención aparece seleccionable en el dropdown; guardarla offline → falla con `404` en sync.
**Solución esperada:** Crear un helper compartido (o filtro consistente) que excluya `isAdolescentConfidential === true` y `recordStatus === "entered-in-error"` en todos los selectores de atención no confidenciales.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-pediatrics.test.mjs` / `clinical-record.test.mjs` verificando que el helper y cada uno de los 8 modales excluyen atenciones confidenciales y anuladas.
**Tareas asignadas:** `Desktop/T12`, `Desktop/T14`, `Desktop/T17`, `Desktop/T18`

### AUD-33 [ALTO]: Desajustes de gating modular (`canMarkConfidential`, Rust offline y asistentes en API)

**Ubicación:** `nightingale/src/features/clinical/ClinicalRecordPage.tsx:500`; `ClinicalPediatricSection.tsx:400`; `src-tauri/src/components/clinical_records/{stage_one.rs:212, pediatric_development.rs:390, pediatric_physical_exam.rs:265, pediatric_preventive.rs:202}`; `clinical_documents/application/drafts.rs:733-1035`; `nightingale-api/src/api/clinical_records/application/pediatric_cases.py:972-1035`.
**Causa raíz y detalle completo:** (1) `ClinicalRecordPage` y `ClinicalPediatricSection` permiten marcar confidencial con solo `pediatrics` activo, aunque Rust y API exigen `adolescent_medicine`; (2) Rust omite validar `enabled_specialty_modules` en perinatal, desarrollo, examen físico, preventivos 4B y borradores `VAC`/`GUI`/`CON` (encola ops condenadas a fallar en sync); (3) API `apply_pediatric_adolescent_operation` permite a asistentes editar/anular evaluaciones adolescentes no confidenciales aunque `adolescent_medicine` esté desactivado.
**Cómo reproducir:** (1) Cuenta con `pediatrics` sin `adolescent_medicine`: toggle visible pero falla al guardar; (2) desactivar `pediatrics`/`pediatric_dentistry` y llamar IPC local de escritura; (3) como asistente con `adolescent_medicine` desactivado, invocar `UpdatePediatricAdolescentAssessment`.
**Solución esperada:** Restringir `canMarkConfidential` a `role === "owner" && adolescentModuleActive`; añadir checks de módulos en los 5 archivos Rust; en API `pediatric_cases.py` exigir `has_adolescent_medicine_module(context)` a no-owners en update/invalidate.
**Cómo probar que quedó corregido:** Tests en `tests/test_pediatric_confidentiality_isolation.py` (asistente rechazado con módulo apagado), tests Rust de gating en `pediatrics_ve_tests.rs`/`pediatric_dentistry_tests.rs`/`clinical_documents`, y test UI en `tests/ui/clinical-pediatrics.test.mjs`.
**Tareas asignadas:** `API/T07`, `Desktop/T05`, `Desktop/T06`, `Desktop/T07`, `Desktop/T11`

### AUD-34 [ALTO]: Estado obsoleto/carreras al cambiar `patientId` y bucle *"Sin atención asociada"*

**Ubicación:** `nightingale/src/features/clinical/ClinicalPediatricPhysicalExamPanel.tsx:168-188`; `ClinicalPediatricAdolescentPanel.tsx:135-161`; `ClinicalFollowUpSuggestionsPanel.tsx:28-44`; `ClinicalPediatricDevelopmentPanel.tsx:81-87, 180-191, 349`.
**Causa raíz y detalle completo:** (1) `PhysicalExamPanel` no tiene `loadGenRef` ni limpia `rows` (una respuesta lenta del Paciente A sobreescribe al Paciente B); (2) `AdolescentPanel` no limpia `rows` en el cambio (mantiene registros LOPNNA del Paciente A visibles bajo B mientras carga o si falla); (3) `FollowUpSuggestionsPanel` no limpia `suggestions` (clic rápido abre `/cita/nueva` con `patientId` de B y sugerencia de A); (4) `DevelopmentPanel` recrea `activeEncounters` en cada render y su `useEffect` sobreescribe `!selectedEncounterId` con `latestEncounterId`, impidiendo elegir `<option value="">Sin atención asociada</option>`.
**Cómo reproducir:** Cambiar rápido de Paciente A → B en los 3 primeros paneles; en `DevelopmentPanel`, elegir `"Sin atención asociada"` con ≥1 atención existente: vuelve instantáneamente a la última atención.
**Solución esperada:** Limpiar síncronamente `rows`/`suggestions` en `useEffect([patientId])` y añadir `loadGenRef` en `PhysicalExamPanel`; memoizar `activeEncounters` y auto-seleccionar solo al abrir modal o cambiar paciente en `DevelopmentPanel`.
**Cómo probar que quedó corregido:** Pruebas conductuales/estructura en `tests/ui/clinical-pediatrics.test.mjs` verificando limpieza síncrona, guardia de generación y que `""` permanece seleccionado al cambiar la opción.
**Tareas asignadas:** `Desktop/T10`, `Desktop/T16`

### AUD-35 [ALTO]: Checkbox LOPNNA duplicado/Escape en `ClinicalVisitModals`, campos pediátricos no editables y trampa `"administered_here"`/UTC

**Ubicación:** `nightingale/src/features/clinical/ClinicalVisitModals.tsx:690-692, 775-790, 889-904`; `ClinicalVisitsSection.tsx:705-714`; `ClinicalEditorPage.tsx:332-447, 745-815`; `ClinicalEditorEncounterFields.tsx`; `ClinicalEditorLegacyFields.tsx:58-92`; `ClinicalBackgroundModals.tsx:135, 177-180, 365`.
**Causa raíz y detalle completo:** (1) `ClinicalEncounterModal` renderiza el checkbox `isAdolescentConfidential` dos veces (el segundo con texto de notas) y su `onClose` omite `requestEncounterClose()`; (2) `ClinicalVisitsSection` oculta `encounterKind`, `informantContactId`, ICE, `whyNowNote` y `socratesSummary`, y *"Corregir atención"* en `ClinicalEncounterModal` / `ClinicalEditorPage` no permite editarlos (y `LegacyFields` carece de las 4 nuevas categorías de antecedentes, `reactionSeverity` y las 8 mediciones pediátricas); (3) `ClinicalBackgroundModals` usa UTC `toISOString().slice(0,10)` (mañana tras las 20:00 VET) y exige `encounterId` para `"administered_here"` mientras oculta el `<Select>` si `!canReadEncounters || isEditing`.
**Cómo reproducir:** Abrir `ClinicalEncounterModal` (2 checkboxes LOPNNA; pulsar Escape descarta cambios sin confirmar); abrir *"Corregir atención"* en visita pediátrica (sin campos pediátricos); editar una vacuna `"reported"` → `"administered_here"` (error sin selector visible).
**Solución esperada:** Eliminar checkbox duplicado y cablear `requestEncounterClose()`; mostrar y permitir editar campos pediátricos en `VisitsSection`/`VisitModals`/`EditorEncounterFields`/`EditorPage`; completar `LegacyFields`; usar `civilToday(zone)` y resolver la trampa `"administered_here"` en `BackgroundModals`.
**Cómo probar que quedó corregido:** Tests en `tests/ui/clinical-pediatrics.test.mjs`, `clinical-visit.test.mjs` y `clinical-record.test.mjs` verificando 1 único checkbox, confirmación al cerrar, campos visibles/editables y ausencia de trampa `"administered_here"` / UTC.
**Tareas asignadas:** `Desktop/T11`, `Desktop/T12`, `Desktop/T17`, `Desktop/T18`

### AUD-36 [ALTO]: Rechazos offline→sync en Rust y wrapper IPC roto `getPediatricAdolescentAssessment`

**Ubicación:** `nightingale/src-tauri/src/components/patients/domain.rs:289-313`; `patients/adapters/documents.rs:256-260, 375`; `clinical_records/stage_two.rs:158-163, 195-221, 338-343, 617-652, 1110-1144`; `stage_one.rs:48-56`; `pediatric_adolescent.rs:17-34, 146-152, 283-322, 388-393`; `pediatric_physical_exam.rs:265-326`; `pediatric_development.rs:395-430, 560-595`; `nightingale/src/features/clinical/ClinicalBackgroundModals.tsx:620-633`; `nightingale/src/shared/api/clinical.ts:1811-1815`; `inbound.rs:59-63, 760-768`.
**Causa raíz y detalle completo:** (1) `patients/domain.rs` permite `complete` a adultos con `minor_without_document` y `documents.rs` evalúa mayoría de edad en UTC; (2) `stage_two.rs` permite `{"encounterKind": null}` y `{"fundingSource": null}` (API los rechaza) y omite `depends_on` hacia `informantContactId` creado offline; (3) Rust no bloquea vincular registros no confidenciales a atenciones confidenciales ni desclasificar registros ligados a una atención confidencial; (4) `stage_one.rs` (`validate_perinatal_cm`) y `pediatric_adolescent.rs` (`validate_age`) aceptan `>2` decimales / exponentes (`50.123`, `"5e1"`) vs API `Decimal(5,2)`/`(4,2)`; (5) `getPediatricAdolescentAssessment(entityId)` omite `patientId` requerido por `EntityRequest`.
**Cómo reproducir:** Enviar cada payload en pruebas Rust/IPC: todos se aceptan localmente y fallan al sincronizar (o `getPediatricAdolescentAssessment` falla al invocar con `missing field 'patientId'`).
**Solución esperada:** Corregir las 5 familias en `stage_one.rs`, `stage_two.rs`, `pediatric_development.rs`, `pediatric_physical_exam.rs`, `pediatric_adolescent.rs`, `patients/{domain.rs, adapters/documents.rs}`, `ClinicalBackgroundModals.tsx` (`"" → "unknown"`) y `clinical.ts` (pasar `patientId`).
**Cómo probar que quedó corregido:** Tests en `pediatrics_ve_tests.rs`, `completeness_tests.rs` (adulto `minor_without_document` + 21:00 VET víspera 18a), `clinical.ts` (test de payload `patientId`) y `ClinicalBackgroundModals` (`fundingSource` nunca `null`).
**Tareas asignadas:** `Desktop/T05`, `Desktop/T06`, `Desktop/T09`, `Desktop/T12`

---
## Medios (`AUD-37`–`AUD-57`)

### AUD-37 [MEDIO]: `ClinicalRecordPage.tsx` omite `listPediatricPhysicalExams` y `"vaccination_certificate"` en `initialCreateType`

**Ubicación:** `nightingale/src/features/clinical/ClinicalRecordPage.tsx:303-312, 517-522`.
**Causa raíz y detalle completo:** Cuando `pediatrics` se desactiva, `hasExtraPediatricHistory` consulta desarrollo, tamizajes y adolescencia, pero omite `listPediatricPhysicalExams(patientId)`, ocultando exámenes físicos históricos aislados. Además, `initialCreateType` no reconoce `"vaccination_certificate"` (`?crear=vaccination_certificate`).
**Cómo reproducir:** Registrar un examen físico pediátrico independiente y desactivar `pediatrics`: la pestaña *Pediatría* desaparece. Navegar con `?crear=vaccination_certificate`: no pre-abre el borrador `VAC`.
**Solución esperada:** Incluir `listPediatricPhysicalExams(patientId)` dentro de `checkExtraPed` y añadir `rawCreate === "vaccination_certificate"` en `initialCreateType`.
**Cómo probar que quedó corregido:** Tests en `tests/ui/clinical-pediatrics.test.mjs` verificando ambas rutas y prueba manual desactivando `pediatrics` con un examen físico guardado.
**Tareas asignadas:** `Desktop/T11`

### AUD-38 [MEDIO]: Guardado parcial y reintento en `ClinicalPediatricVisitModal.tsx`

**Ubicación:** `nightingale/src/features/clinical/ClinicalPediatricVisitModal.tsx:206-214, 318-395, 487-525`.
**Causa raíz y detalle completo:** (1) Si `createEncounter` triunfa, falla una medición posterior y el usuario pulsa Cancelar, nunca se llama `onSaved()` (vista padre desactualizada); (2) `resolveEncounterLink` solo busca `row.provisional?.operationId === opId` — si background sync confirma la atención antes de reintentar, `row.provisional` es `null` y el reintento falla permanentemente; (3) `occurredAt` e `informantContactId` están fuera del `<fieldset disabled={encounterLocked || saving}>`, permitiendo cambiarlos entre reintentos.
**Cómo reproducir:** Crear atención pediátrica con una medición que falle, pulsar Cancelar (la lista no muestra la atención) o esperar sync y pulsar Reintentar (error de enlace).
**Solución esperada:** Llamar `onSaved()` al cerrar si ya se persistió al menos el paso 1; buscar también en la lista aceptada (`accepted.state.encounterId === createdEncounterId`) en `resolveEncounterLink`; mover `occurredAt` e `informantContactId` dentro del fieldset deshabilitado tras el paso 1.
**Cómo probar que quedó corregido:** Test conductual/helper en `tests/ui/clinical-pediatrics.test.mjs` y prueba manual simulando fallo parcial + cancelación y reintento tras aceptación remota.
**Tareas asignadas:** `Desktop/T17`

### AUD-39 [MEDIO]: Guardas `shouldAcceptRemote*` rechazan anulaciones remotas (`entered-in-error`)

**Ubicación:** `nightingale/src/features/clinical/pediatric-helpers.ts:668-677, 699-717, 731-752`.
**Causa raíz y detalle completo:** `shouldAcceptRemoteImmunizationSchedule` (`sumDoses(remote) >= sumDoses(local)`), `shouldAcceptRemoteGrowth` (`remote.points.length >= local.points.length`) y `shouldAcceptRemotePediatricVitals` (`r.count >= l.count`) descartan la respuesta remota cuando otro dispositivo marca una vacuna o medición como `entered-in-error`.
**Cómo reproducir:** Anular una medición o vacuna en el dispositivo B mientras el dispositivo A tiene el estado previo cargado y refrescar remotamente: la UI mantiene el dato anulado.
**Solución esperada:** Usar frescura/versiones aceptadas (o permitir reemplazo cuando la respuesta remota proviene de una consulta exitosa tras sync sin intenciones locales pendientes) en lugar de exigir `count >= local.count`.
**Cómo probar que quedó corregido:** Tests unitarios en `tests/ui/clinical-pediatrics.test.mjs` afirmando que los 3 helpers aceptan `remote.count < local.count` cuando no hay operaciones locales sin confirmar.
**Tareas asignadas:** `Desktop/T13`

### AUD-40 [MEDIO]: Alertas neonatales sin fecha y permanentes, reinicio de cruce de carriles en edad 5 y bandas vacías ocultas

**Ubicación:** `nightingale-api/src/api/analytics/domain/growth.py:774-841`; `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:1200-1297`; `src/features/clinical/ClinicalGrowthPanel.tsx:286-291, 309-313`.
**Causa raíz y detalle completo:** (1) Las alertas neonatales (pérdida >10% días 1–13, recuperación días 14–30) permanecen para siempre incluso en un niño de 5 años y se muestran sin `measuredAt`; (2) `evaluate_growth_signals` reinicia el tracking de carriles al cambiar `reference_code` (`who2006 → who2007`), suprimiendo cruces de ≥2 carriles alrededor del cumpleaños 5; (3) `ClinicalGrowthPanel.tsx:309` hace short-circuit si `points.length === 0`, descartando las bandas de referencia que API/Rust sí calculan.
**Cómo reproducir:** Consultar un niño de 5 años con pérdida neonatal histórica día 4 (sigue sin fecha), un cruce de P75 → P25 entre 4.5 y 5.5 años (no se alerta) y un paciente con 0 mediciones (sin SVG de referencia).
**Solución esperada:** Mostrar `signal.measuredAt` y distinguir/acotar alertas históricas en UI; mantener el tracking de carriles entre `who2006` y `who2007` (reiniciar solo desde `intergrowth21_preterm`); renderizar `<svg>` con bandas aunque `points.length === 0`.
**Cómo probar que quedó corregido:** Tests en `test_who_growth.py`, `who_lms.rs` (cruce 4.5 → 5.5 a genera señal) y `tests/ui/clinical-pediatrics.test.mjs` (fecha en señal y SVG con bandas cuando `points = []`).
**Tareas asignadas:** `API/T03`, `Desktop/T04`, `Desktop/T13`

### AUD-41 [MEDIO]: Pequeñas divergencias de redondeo, precedencia, formato y tie-breaker 4C entre Python y Rust

**Ubicación:** `growth.py:345, 566, 577, 762-764` vs `who_lms.rs:331, 345, 766-970, 899, 930-932, 1184-1186`; `pediatric_vitals.py:394-397` vs `who_lms.rs:1938-1942`; `growth_cases.py:194-209, 231, 518, 591-606` vs `who_lms.rs:2160, 2261-2269`; `pediatric_preventive_dao.py:40` vs `follow_up_suggestions.rs:345`.
**Causa raíz y detalle completo:** (1) Velocidad `< 20.0`: Python compara `Decimal` redondeado (`19.96 → 20.0`, sin alerta) vs Rust `f64` sin redondear (`19.96 < 20.0`, alerta diciendo `"20.0 g/día"`); (2) muestreo de bandas: half-to-even vs half-away-from-zero altera 25/50 coordenadas X en `0..1005`; (3) interpolación PA AAP: `100.25 → 100.2` vs `100.3`; (4) precedencia de falta de talla/peso vs `eff_days < 0` y `postmenstrual_weeks`; (5) `weight_for_length` `x_value` exacto vs 1 decimal; (6) BMI cuantizado a 4 dec vs `f64`; (7) `age_days` con `birth_date > today`: `0` vs `None`; (8) pareja de talla en PA por segundos vs días; (9) tie-breaker preventivo 4C: `(recorded_at DESC, id ASC)` vs `(recorded_at DESC, record_id DESC)`.
**Cómo reproducir:** Comparar salidas API vs Rust sobre `0..1005` bandas, velocidad `19.96 g/d`, PA interpolada `.25`, `birth_date > today` y dos preventivos con igual `recorded_at`.
**Solución esperada:** Fijar una única convención determinista (documentada en `API/T03`) y replicarla 1:1 en `who_lms.rs` y `follow_up_suggestions.rs`.
**Cómo probar que quedó corregido:** Tests de paridad exacta Python↔Rust para cada uno de los 9 puntos en `test_who_growth.py`, `test_pediatric_vitals.py`, `who_lms.rs` y `pediatric_dentistry_tests.rs`.
**Tareas asignadas:** `API/T03`, `Desktop/T04`

### AUD-42 [MEDIO]: PA sistólica aislada oculta `hypotensionThresholdSbp`; rangos FC/FR usan `365 * years`

**Ubicación:** `nightingale/src/features/clinical/ClinicalPediatricVitalsPanel.tsx:222-229`; `nightingale-api/src/api/analytics/domain/pediatric_vitals.py:150-155`; `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:1544-1583`.
**Causa raíz y detalle completo:** (1) `ClinicalPediatricVitalsPanel` solo renderiza `hypotensionThresholdSbp` dentro de `{data.bloodPressure.mapMmhg && ...}`, ocultándolo cuando falta diastólica (`mapMmhg === null`); (2) FC/FR usan `4380..6939` (`12*365`), clasificando a un niño de 11a 362d (3 bisiestos) como `"Adolescente (12–18 a)"` 3 días antes de cumplir 12.
**Cómo reproducir:** Registrar solo PA sistólica `85` en un niño de 5 años (no se muestra umbral de hipotensión sin diastólica). Evaluar un niño 3 días antes de cumplir 12 años en FC/FR.
**Solución esperada:** Renderizar `hypotensionThresholdSbp` siempre que exista el dato (independiente de `mapMmhg`); evaluar límites de FC/FR por edad civil cuando exista `birth_date`.
**Cómo probar que quedó corregido:** Tests en `tests/test_pediatric_vitals.py`, `who_lms.rs` y `tests/ui/clinical-pediatrics.test.mjs` para sistólica aislada y víspera de 12 años con años bisiestos.
**Tareas asignadas:** `API/T02`, `Desktop/T13`

### AUD-43 [MEDIO]: Etapas etarias en conflicto entre 5 módulos (neonato, adolescencia, hueco `10–11 a`, `toddler`, tope `17/18 a`)

**Ubicación:** `directory-helpers.ts:116-125, 160-171`; `pediatric-helpers.ts:1074-1097, 1154-1167, 1370-1384`; `ClinicalPediatricVpcdPanel.tsx:21`; `ClinicalPediatricPhysicalExamPanel.tsx:33, 103-106`; `pediatric_vitals.py:149-154, 253`.
**Causa raíz y detalle completo:** (1) Neonato acaba en `<28 d` en directorio/vitales, `<=28 d` en VPCD/guías y `0–60 d` (`newborn_0_2m`) en Examen Físico; (2) adolescencia inicia a los `10 a` en guías/HEADSSS vs `12 a` en directorio/examen/vitales; (3) `VPCD_CONTROL_CALENDAR` termina en `3650 d` (`6–9 a`) y `ClinicalPediatricVpcdPanel` cae en `"6_9y"` incluso para jóvenes de 16 años; (4) `toddler` se etiqueta `"Lactante mayor (1–2 a)"` solapando `"Preescolar (2–5 a)"` y `wellChildAgeStage` usa `<=2190 d` vs `<=2189 d`; (5) `pediatric_vitals.py` cubre FC/FR `12–18 a` (`<=6939 d`) mientras `evaluate_pediatric_bp` rechaza `>17 a`; (6) `suggestPhysicalExamAgeStage` asigna `adolescent_12_18y` a adultos sin tope.
**Cómo reproducir:** Revisar un bebé de exactamente `28 días`, un niño de `11 años` y un adulto de `25 años` en cabecera, VPCD, vitales y Examen Físico.
**Solución esperada:** Unificar la tabla de fronteras (neonato `0–27 d` / `<28 d`, `12–23 m` vs `2–5 a`, cobertura explícita `10–11 a` / `12–17 a` en VPCD, `adolescent_12_18y` solo `<18 a` y nota explícita `3–17 a` para PA AAP vs `18 a` FC/FR) entre API, Rust y UI.
**Cómo probar que quedó corregido:** Tests de frontera en `tests/ui/patients-directory.test.mjs`, `tests/ui/clinical-pediatrics.test.mjs`, `test_pediatric_vitals.py` y `who_lms.rs` para `27 d`, `28 d`, `24 m`, `10 a`, `12 a`, `17 a`, `18 a` y `25 a`.
**Tareas asignadas:** `API/T02`, `Desktop/T04`, `Desktop/T13`, `Desktop/T16`, `Desktop/T21`

### AUD-44 [MEDIO]: Omisiones clínicas en plantillas de Guías Anticipatorias y primer control RN

**Ubicación:** `nightingale/src/features/clinical/pediatric-helpers.ts:1154, 1320-1378`.
**Causa raíz y detalle completo:** (No se hallaron consejos peligrosos.) Sin embargo: (1) el primer control RN en `newborn` y `VPCD_CONTROL_CALENDAR` indica `7–15 días` en vez de **`3–5 días`** (Bright Futures / pico de pérdida fisiológica e ictericia); (2) sueño seguro falta en `infant` (`1–11 m`, pico SMSL 2–4 m); (3) petequias / signos meníngeos faltan en `<24 m`; (4) silla a contramarcha falta en `0–24 m`.
**Cómo reproducir:** Inspeccionar los presets `newborn`, `infant` y `toddler` en `ClinicalParentGuidanceEditorModal`.
**Solución esperada:** Incorporar las 4 recomendaciones preventivas en `PARENT_GUIDANCE_PRESETS` y actualizar primer control RN a `3–5 días` en `VPCD_CONTROL_CALENDAR`.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-pediatrics.test.mjs` verificando presencia de `3–5 días` en RN, sueño seguro en `infant`, petequias/meníngeos en `<24 m` y silla a contramarcha en `0–24 m`.
**Tareas asignadas:** `Desktop/T13`

### AUD-45 [MEDIO]: `stage_one.rs` degrada `sourceType` perinatal a `"unknown"`; `ClinicalProfileSection` UTC, `currentBase` y solo-fuente

**Ubicación:** `nightingale/src-tauri/src/components/clinical_records/stage_one.rs:272, 416`; `nightingale/src/features/clinical/ClinicalProfileSection.tsx:128, 194-264, 310`.
**Causa raíz y detalle completo:** (1) `stage_one.rs` hace `source.unwrap_or(SourceType::Unknown)` y siempre escribe `sourceType` en el payload, pisando una fuente previa `"professional"`/`"external_document"` (a diferencia de API que la preserva si se omite); (2) `ClinicalProfileSection.tsx:128` usa `localTodayIso()` en lugar de `civilToday(zone)`; (3) si `setSexAtBirth` triunfa y `setPerinatalProfile` falla, reintentar re-lee `baseOfClinical(profileView)` posiblemente obsoleto al no guardar `res.saved.operationId`; (4) editar solo `sourceType` cuando solo hay `gestationalAgeWeeks` (sin `hasBirthAnthro`) no dispara el guardado.
**Cómo reproducir:** Guardar perfil perinatal con `sourceType="professional"`, luego actualizar solo `apgar5min` omitiendo `source` en Rust → queda `"unknown"`. En UI, cambiar solo `sourceType` con solo `gestationalAgeWeeks` → no guarda.
**Solución esperada:** En `stage_one.rs` omitir `sourceType` cuando `source` sea `None` preservando el existente; en `ClinicalProfileSection.tsx` usar `civilToday(zone)`, persistir el `operationId` del paso 1 para reintento y detectar cambios de `sourceType` ante cualquier campo perinatal presente.
**Cómo probar que quedó corregido:** Tests en `stage_one`/Rust (`sourceType` preservado) y `tests/ui/clinical-pediatrics.test.mjs` (`civilToday`, `operationId` y cambio solo-fuente).
**Tareas asignadas:** `Desktop/T05`, `Desktop/T19`

### AUD-46 [MEDIO]: Paridad de timeline/historial integrado (API, Rust local, `online.rs`) y navegación *"Abrir registro"*

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/history.py:10-25`; `application/timeline_cases.py:92-125`; `nightingale-api/migrations/versions/20261221_08_clinical_timeline_confidentiality.py`; `nightingale/src-tauri/src/components/clinical_records/stage_two.rs:1307-1479`; `adapters/online.rs:965-990`; `adapters/inbound_online.rs:140-145`; `src/features/clinical/ClinicalHistoryPanel.tsx:400-407`.
**Causa raíz y detalle completo:** (1) API omite `pediatric_development_assessment` y `pediatric_screening` en `patient_clinical_timeline` (y `ClinicalEntryType` / constraints PG `patient_clinical_timeline_check1` y `entry_type_check` no los incluyen); (2) Rust `clinical_history` omite `pediatric_physical_exam` y `pediatric_adolescent_assessment`; (3) `online.rs`/`inbound_online.rs` no cablean los endpoints remotos de historial de versiones para examen físico y adolescencia; (4) *"Abrir registro"* en `ClinicalHistoryPanel` navega a `encounters` en lugar de `pediatric` para registros pediátricos.
**Cómo reproducir:** Crear examen físico, evaluación adolescente, neurodesarrollo y tamizaje; consultar `/clinical-history` remoto y local y pulsar *"Abrir registro"*.
**Solución esperada:** Ampliar `ClinicalEntryType` (`history.py`), constraints PG (`20261223_01`) y `timeline_cases.py` en API; añadir examen físico y adolescencia en `clinical_history` local (`stage_two.rs`); cablear endpoints remotos de historial en `online.rs`/`inbound_online.rs`/`lib.rs`/`build.rs`/`capabilities/default.json`; enrutar *"Abrir registro"* a `pediatric`.
**Cómo probar que quedó corregido:** Tests en `tests/test_clinical_history.py`, `pediatrics_ve_tests.rs`, `sync::contract_tests` y `tests/ui/clinical-record.test.mjs`.
**Tareas asignadas:** `API/T11`, `API/T12`, `Desktop/T05`, `Desktop/T08`, `Desktop/T10`

### AUD-47 [MEDIO]: `ClinicalHistorySheet.tsx` omite `medicationCategory` e informante/ICE de atenciones

**Ubicación:** `nightingale/src/features/clinical/ClinicalHistorySheet.tsx:559-587, 701-735`.
**Causa raíz y detalle completo:** La tabla impresa *"Medicación declarada"* omite `medicationCategory` (OTC, herbal, suplemento, prescripción) y las atenciones impresas omiten `informantContactId`, `iceIdeas`, `iceConcerns`, `iceExpectations`, `whyNowNote` y `socratesSummary`.
**Cómo reproducir:** Imprimir una historia clínica que contenga un remedio herbal y una consulta pediátrica con informante/ICE: esos datos no aparecen en la hoja.
**Solución esperada:** Mostrar la etiqueta de `medicationCategory` en medicación declarada y los campos informante/ICE/SOCRATES cuando existan en atenciones impresas.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-record.test.mjs` verificando presencia de `medicationCategory` e informante/ICE/SOCRATES en el render de `ClinicalHistorySheet`.
**Tareas asignadas:** `Desktop/T15`

### AUD-48 [MEDIO]: `ClinicalOverviewPanel` y `ClinicalEditorContextSidebar` (`localTodayIso`, primera talla y raw `indications`)

**Ubicación:** `nightingale/src/features/clinical/ClinicalOverviewPanel.tsx:104, 120-122, 142-151`; `ClinicalEditorContextSidebar.tsx:138-143`.
**Causa raíz y detalle completo:** (1) `ClinicalOverviewPanel` sigue usando `localTodayIso()` en vez de `civilToday(zone)`; (2) `measurementsSummary.find((m) => m.kind === "length" || m.kind === "height")` toma la primera entrada en orden del array en lugar de comparar `measuredAt`, mostrando una longitud vieja de lactante en vez de la talla más reciente; (3) ambos renderizan `latestEncounter.indications` crudo sin `parseEncounterIndications(...)`.
**Cómo reproducir:** Paciente con `length` a 6m (primero en array) y `height` a 4a + atención con indicaciones serializadas: el resumen muestra la longitud antigua y bloques serializados.
**Solución esperada:** Usar `civilToday(zone)`, seleccionar el `length`/`height` con mayor `measuredAt` y formatear con `parseEncounterIndications(...)` en ambos componentes.
**Cómo probar que quedó corregido:** Tests en `tests/ui/clinical-record.test.mjs` / `clinical-pediatrics.test.mjs` cubriendo los 3 comportamientos.
**Tareas asignadas:** `Desktop/T20`

### AUD-49 [MEDIO]: `ClinicalSafetyStrip.tsx` renderiza contenedor vacío al degradar permisos

**Ubicación:** `nightingale/src/features/clinical/ClinicalSafetyStrip.tsx:47-51, 83-105`; `usePatientClinicalStrip.ts:103, 141`.
**Causa raíz y detalle completo:** Para un niño a término con `birthDate`, sin peso (`measurements: none`), sin resumen de representante y con `allergies`/`conditions`/`clinicalProfile` en `none`, `showPediatricStrip` es `true` pero no se renderiza ningún chip, dejando un `.clinical-safety-strip` vacío en la cabecera.
**Cómo reproducir:** Abrir un paciente escolar a término con permisos `allergies/conditions/measurements = none` y sin responsable activo.
**Solución esperada:** Devolver `null` en `ClinicalSafetyStrip` cuando la lista final de chips visibles sea vacía.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-record.test.mjs` confirmando que no se renderiza el contenedor vacío cuando no hay chips.
**Tareas asignadas:** `Desktop/T20`

### AUD-50 [MEDIO]: Brechas en UI de Pacientes (Wizard 500 chars, validaciones/IDs en Editor, MRN duplicado, aviso tutor y tope 500)

**Ubicación:** `PatientRegistrationWizardModal.tsx:907-917`; `src/features/patients/presentation.ts:244-266`; `PatientEditorPage.tsx:412-441, 583-599, 976-983, 1118-1155`; `PatientRecordPage.tsx:508-516, 557`; `PatientsPage.tsx:249-256`.
**Causa raíz y detalle completo:** (1) Wizard no tiene `maxLength={500}` ni validación de 500 chars en `validateWizardDetailsStep()` para `homeAddress`; (2) `PatientEditorPage.validate()` no rechaza `birthDate` futura, adulto con `minor_without_document` ni identificadores duplicados; (3) en modo edición, `PatientEditorPage` permite editar/borrar documentos existentes pero `save()` solo añade nuevos (generando duplicados o ignorando la papelera) y hardcodea `issuingCountry="VE"`; (4) `PatientRecordPage` y `PatientEditorPage` duplican `"Pendiente de sincronizar [Pendiente de sincronizar]"` cuando MRN es `null`; (5) `PatientRecordPage` oculta el bloque de responsables si está vacío sin aviso LOPNNA `<18`; (6) `PatientsPage` trunca silenciosamente el filtro `ageStage` a los primeros `500` pacientes.
**Cómo reproducir:** Ingresar >500 chars en Wizard; editar un documento en `PatientEditorPage` o pulsar Trash; ver un menor offline sin tutor en `PatientRecordPage`; filtrar por `ageStage` con >500 pacientes.
**Solución esperada:** Añadir `maxLength={500}` y validación en `presentation.ts`; completar validaciones y `issuingCountry` en `PatientEditorPage` y hacer los IDs guardados de solo lectura (u operación honesta); eliminar texto MRN duplicado; mostrar alerta LOPNNA en `PatientRecordPage`; cargar todas las páginas o avisar/paginar en `PatientsPage`.
**Cómo probar que quedó corregido:** Tests en `tests/ui/patients-directory.test.mjs` y `tests/ui/registration-wizard.test.mjs` cubriendo los 6 puntos.
**Tareas asignadas:** `Desktop/T20`, `Desktop/T21`

### AUD-51 [MEDIO]: `ClinicalDocumentsSection.tsx` sin reset por `patientId` y chips pediátricos siempre visibles

**Ubicación:** `nightingale/src/features/clinical/ClinicalDocumentsSection.tsx:114-160, 336-346`; `ClinicalRecordSectionView.tsx:333-355`.
**Causa raíz y detalle completo:** No hay `key={patientId}` ni `useEffect` que reinicie modales abiertos, `filter` o `actionNotice` al cambiar de paciente; los chips `"Guías padres"` y `"Cert. vacunación"` aparecen siempre incluso con `pediatricsModuleActive === false` y sin documentos de ese tipo.
**Cómo reproducir:** Abrir un modal o filtro en Documentos del Paciente A y cambiar al Paciente B; abrir una cuenta odontológica pura y revisar los filtros de Documentos.
**Solución esperada:** Resetear estado en `useEffect([patientId])` y ocultar chips pediátricos si `pediatrics` está desactivado y `rows` no contiene esos tipos.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-pediatrics.test.mjs` verificando reset por paciente y ocultamiento de chips cuando el módulo está apagado sin historial.
**Tareas asignadas:** `Desktop/T11`

### AUD-52 [MEDIO]: Editor/calculadora de récipes y huella legacy `UpdatePrescriptionDraftPayload`

**Ubicación:** `nightingale/src/features/clinical/ClinicalPrescriptionEditorModal.tsx:151-164, 194, 557, 715-723`; `ClinicalPediatricDosingCalcFieldset.tsx:214, 221`; `pediatric-dosing-helpers.ts:60, 300-340`; `nightingale-api/src/api/sync/application/operations_cases.py:371-378`.
**Causa raíz y detalle completo:** (1) `defaultWeightForNew` rellena `weightKgBasis` en toda fila nueva aunque no se abra la calculadora; (2) `<details open={row.scheduleKind === "conditional" ...}>` abre a la fuerza la calculadora al pasar a condicional; (3) `pediatricAgeSafetyNotices` se renderiza duplicado y omite `"ibuprofen"`, `"aspirin"`/`"aas"`/`"subsalicilato"`/`"bismuto"`, `"minociclina"`/`"oxitetraciclina"`, `"prometazina"`, `"metoclopramida"`; (4) `bottlesCount` descarta silenciosamente `0`/decimales a `null` y envía `>=100` a error Rust; (5) Paso 1 muestra `dailyMg` sin techo mientras Paso 2 muestra `doseMg` con techo; (6) `weightStalenessNotice` corta fecha UTC; (7) API solo omite `dose_basis_mode == "per_day"` en huella legacy de `CreatePrescriptionDraftPayload`, no en `UpdatePrescriptionDraftPayload`.
**Cómo reproducir:** Abrir nuevo récipe (peso pre-llenado sin calculadora), cambiar a condicional, introducir `subsalicilato` o `bottlesCount = 100`, superar techo adulto, o reenviar `UpdatePrescriptionDraft` legacy sin `doseBasisMode`.
**Solución esperada:** Corregir los 6 puntos de UI/helpers en `Desktop/T14` y añadir `UpdatePrescriptionDraftPayload` a la normalización de huella en `operations_cases.py` (`API/T07`).
**Cómo probar que quedó corregido:** Tests en `tests/ui/clinical-pediatrics.test.mjs` (todos los keywords, no duplicado, techo en Paso 1, `bottlesCount`, `zone`) y en `tests/test_operations.py` / `test_clinical_documents_pediatrics.py` (huella legacy de update).
**Tareas asignadas:** `API/T07`, `Desktop/T14`

### AUD-53 [MEDIO]: QR ausente sin `sync_signing_key`, `cp1252`, wrap cabecera, `VaccinationDoseSnapshot` y enums crudos en preview `VAC`

**Ubicación:** `nightingale-api/src/api/clinical_documents/application/document_cases.py:1203-1211`; `artifact_cases.py:110-118`; `clinical_document_renderer.py:390, 525`; `domain/documents.py:114-126`; `vaccination_certificate_templates.py`; `nightingale/src/features/clinical/ClinicalDocumentPreview.tsx:548, 612`.
**Causa raíz y detalle completo:** (1) Sin `sync_signing_key`, un token QR aleatorio no se puede re-derivar al renderizar y el PDF **emitido** imprime `"Sin código QR (Borrador no emitido)"`; (2) `cp1252` (`errors="replace"`) convierte `≥`, `≤`, `→` en `?`; (3) `account_lines` no hace wrap y puede colisionar con la cabecera derecha; (4) `VaccinationDoseSnapshot` omite `product_name` y `administrator_name`; (5) `ClinicalDocumentPreview.tsx` muestra `"mother"`, `"catch_up_due"`, `"aged_out"` crudos en inglés en el preview de `VAC`.
**Cómo reproducir:** Emitir PDF con `"Si fiebre ≥ 38 °C → usar jeringa"` y dirección larga, o abrir preview `VAC` en Escritorio.
**Solución esperada:** Asegurar QR derivable o error de configuración explícito; soportar Unicode (o sustitución segura explícita) y wrap en `clinical_document_renderer.py`; añadir `product_name`/`administrator_name` a `VaccinationDoseSnapshot` y renderizarlos en `vaccination_certificate_templates.py`; traducir enums de `VAC` en `ClinicalDocumentPreview.tsx`.
**Cómo probar que quedó corregido:** Tests en `tests/test_document_verification.py`, `test_prescription_rendering.py`, `test_clinical_documents_pediatrics.py` y `tests/ui/clinical-pediatrics.test.mjs`.
**Tareas asignadas:** `API/T08`, `API/T09`, `Desktop/T14`

### AUD-54 [MEDIO]: Defectos de `DESIGN.md`, accesibilidad WAI-ARIA e higiene React en paneles pediátricos

**Ubicación:** `ClinicalPediatricAdolescentPanel.tsx:233, 663, 676-711`; `ClinicalVaccinationCertificateEditorModal.tsx:332`; `ClinicalGrowthPanel.tsx:325, 397-429`; `ClinicalPediatricVisitModal.tsx:618-715`; `ClinicalPerinatalModalFields.tsx:167-395`; `ClinicalPediatricSection.tsx:274, 299, 320`; `ClinicalPediatricDevelopmentPanel.tsx:224, 263`; `ClinicalPediatricPhysicalExamPanel.tsx:474`; `ClinicalPediatricDentistryPanel.tsx:69, 112-125, 160-162`.
**Causa raíz y detalle completo:** Clase CSS inexistente `.modal-actions` en Adolescencia y `VAC` (debe ser `.dialog-actions`); `<svg role="img">` con descendientes `<g tabIndex={0}>` interactivos en `ClinicalGrowthPanel` (violación WAI-ARIA); modal destructivo de anulación en Adolescencia sin `alert` ni `initialFocusRef`; falta `tabular-nums` en inputs numéricos de visita pediátrica/perinatal y fechas/contadores de `ClinicalPediatricSection`; falta `busyRef` anti doble-submit en Adolescencia y Desarrollo; falta `noValidate` en Examen Físico y Adolescencia; `ClinicalPediatricDentistryPanel` no limpia `showInvalidated` y dispara llamada IPC transitoria con `weightOverride` del paciente anterior.
**Cómo reproducir:** Inspeccionar clases CSS, tabulación en `<svg>`, foco al abrir anulación en Adolescencia, doble clic rápido al guardar y cambio de paciente en Odontopediatría.
**Solución esperada:** Corregir cada uno de los 7 puntos siguiendo `DESIGN.md`, `DESIGN-RULES.md` y Modern Web Guidance.
**Cómo probar que quedó corregido:** Guardas en `tests/ui/clinical-pediatrics.test.mjs` (0 `.modal-actions`, `alert`+`initialFocusRef`, `tabular-nums`, `noValidate`, `busyRef`, `role="group"` en SVG interactivo) + verificación manual de teclado.
**Tareas asignadas:** `Desktop/T11`, `Desktop/T12`, `Desktop/T13`, `Desktop/T16`, `Desktop/T17`, `Desktop/T19`

### AUD-55 [MEDIO]: 20+ wrappers `unknown` en `clinical.ts`, 4 comandos Tauri muertos y bugs en `ClinicalEditorLegacyFields`

**Ubicación:** `nightingale/src/shared/api/clinical.ts:18-48, 1817-1823`; `inbound_online.rs:1022-1044`; `patients/adapters/inbound_contacts.rs`; `ClinicalEditorLegacyFields.tsx:257-259, 299`.
**Causa raíz y detalle completo:** Más de 20 wrappers de escritura clínica aceptan `(input: unknown)` o `Record<string, unknown>` (causa sistémica de `AUD-02`); 4 comandos registrados en `lib.rs`/`build.rs`/`capabilities/default.json` (`clinical_get_remote_pediatric_development_history`, `clinical_get_remote_pediatric_screening_history`, `patients_list_contact_patients`, `patients_set_contact_person_status`) no tienen wrapper ni uso en `src/`; `ClinicalEditorLegacyFields` usa `Number(...)` sin normalizar coma (`NaN → null`) y omite `type` al actualizar alergias.
**Cómo reproducir:** Buscar `(input: unknown)` en `clinical.ts` y los 4 nombres de comando en `src/`; editar alergia o medición con `"12,5"` en `ClinicalEditorLegacyFields`.
**Solución esperada:** Tipar estrictamente los wrappers de escritura en `clinical.ts`; decidir/cablear o retirar limpiamente los 4 comandos muertos; normalizar comas y enviar `type` en `ClinicalEditorLegacyFields`.
**Cómo probar que quedó corregido:** `pnpm exec tsc --noEmit` sin `unknown` en escrituras clínicas, `sync::contract_tests` y test de `ClinicalEditorLegacyFields` en `tests/ui/clinical-record.test.mjs`.
**Tareas asignadas:** `Desktop/T09`, `Desktop/T18`

### AUD-56 [MEDIO]: Endurecimiento PostgreSQL (`home_address`, triggers/FKs desarrollo y tamizajes), Pydantic `strict=True`, DAOs fail-closed, fechas alergias/condiciones y Rust `non_null`/`MAX_ITEMS`

**Ubicación:** `nightingale-api/migrations/versions/20261221_01_patients_ve_legal_fields.py:39-41`; `20261213_02_pediatric_development_and_screenings.py:137-205`; `20261216_01_specialty_audit_hardening.py:114-166`; `20261221_03_pediatric_encounters_and_screenings.py:91-109`; `pediatric_development.py:107, 112`; `pediatric_adolescent.py:52-55, 108-111`; `encounters.py:35, 53`; `notes.py:22, 30`; `allergies.py:24-36`; `conditions.py:41-50`; `encounters_cases.py:545-554`; `encounters/repository/dao.py:24, 57, 74`; `clinical_records/repository/dao.py:259, 523`; `pediatric_dao.py:173, 195`; `nightingale/src-tauri/src/components/clinical_records/pediatric_development.rs`; `stage_two.rs:223, 388`; `clinical_documents/domain.rs:1022`.
**Causa raíz y detalle completo:** (1) PG `home_address` carece de `<= 500`; (2) `pediatric_development_assessments` carece de trigger diferido de paridad con historia y chequeo anti-espacios en `milestones_*_codes`; (3) `pediatric_screenings` carece de trigger `check_pediatric_screening()`, `btrim`, `uuid_extract_version(id)=7`, `isfinite()` y `updated_at >= created_at`; ambas tablas carecen de FKs compuestas diferidas a `clinical_encounters`, `account_memberships` y `operation_receipts`; (4) Pydantic omite `strict=True` (coercionando `bool→int` y `str→bool`); (5) `include_confidential` tiene default `True` en varios DAOs y `latest_valid_encounter_for_patient`; (6) `allergies.py`/`conditions.py` no validan `last_occurrence_date >= onset_date` / `abatement_date >= onset_date`; (7) Rust omite `milestones*` e `isAdolescentConfidential` en `non_null` y `MAX_CLINICAL_DOCUMENT_ITEMS` en `clinical_documents/domain.rs`.
**Cómo reproducir:** Revisar `migrations/versions/` o pasar `tannerBreastGenital=True`, `isAdolescentConfidential="false"`, `last_occurrence_date < onset_date` o `> MAX_CLINICAL_DOCUMENT_ITEMS`.
**Solución esperada:** Migración `20261223_01` (`API/T12`), `strict=True` (`API/T10`, `API/T11`), fechas (`API/T11`), defaults `include_confidential=False` (`API/T07`, `API/T12`), y `non_null`/`MAX_ITEMS` en Rust (`Desktop/T05`, `Desktop/T07`).
**Cómo probar que quedó corregido:** Tests unitarios Pydantic/Rust + inspección `--sql` y `test_pediatrics_ve_live_postgres.py` (`API/T14`).
**Tareas asignadas:** `API/T07`, `API/T10`, `API/T11`, `API/T12`, `Desktop/T05`, `Desktop/T07`

### AUD-57 [MEDIO]: Texto *catch-up* `"upcoming"` muestra edad infantil obsoleta

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/immunization_rules.py:749`; `nightingale/src-tauri/src/components/clinical_records/immunization_rules.rs:978`.
**Causa raíz y detalle completo:** En un niño de 2 años (`730 d`) esperando 28 d tras la 1.ª dosis *catch-up*, el mensaje dice `"Próxima dosis 2/5 prevista desde 120 días"` en vez de indicar el intervalo pendiente real desde la última dosis.
**Cómo reproducir:** Evaluar un niño de 730 d con 1 dosis de *catch-up* puesta hace 10 d.
**Solución esperada:** Calcular y mostrar la fecha/intervalo real restante (`>= 28 d` desde la última dosis) cuando el paciente ya superó la edad mínima de rutina.
**Cómo probar que quedó corregido:** Caso en `pediatric_immunization_golden.json` verificando el texto en Python y Rust.
**Tareas asignadas:** `API/T05`, `Desktop/T03`

---

## Bajos (`AUD-58`–`AUD-65`)

### AUD-58 [BAJO]: `timeZone="America/Caracas"` hardcodeado y `localTodayIso()` en `ClinicalParentGuidanceEditorModal`

**Ubicación:** `ClinicalRiskModals.tsx:355, 367`; `ClinicalEditorLegacyFields.tsx:44, 102`; `ClinicalParentGuidanceEditorModal.tsx:66, 111`.
**Causa raíz y detalle completo:** Los `DatePicker` de `ClinicalRiskModals` (que ni siquiera recibe prop `zone` desde `ClinicalRiskSection.tsx:481`) y `ClinicalEditorLegacyFields` hardcodean `"America/Caracas"`. `ClinicalParentGuidanceEditorModal` calcula `ageDays` con `localTodayIso()` y omite `ageDays` en dependencias de `useEffect`.
**Cómo reproducir:** Abrir esos modales en una cuenta con otra zona horaria (p. ej. `Europe/Madrid` o `America/Bogota`).
**Solución esperada:** Pasar `zone` desde `ClinicalRiskSection.tsx` a `ClinicalRiskEditorModal`, usar `timeZone={zone}` en `LegacyFields` y `civilToday(zone)` + `[ageDays]` en `ClinicalParentGuidanceEditorModal`.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-record.test.mjs` / `clinical-pediatrics.test.mjs` verificando 0 occurrences de `"America/Caracas"` hardcodeado y uso de `civilToday(zone)`.
**Tareas asignadas:** `Desktop/T12`, `Desktop/T18`, `Desktop/T19`

### AUD-59 [BAJO]: `ClinicalMeasurementModals.tsx` trunca segundos en cada edición y carece de detección no-op

**Ubicación:** `nightingale/src/features/clinical/ClinicalMeasurementModals.tsx:136-148`.
**Causa raíz y detalle completo:** Compara `measuredIso !== current.measuredAt` tras `toLocalDateTimeInput` (que trunca segundos/ms), enviando `measuredAt` con segundos `:00` en cada edición aunque no se haya tocado.
**Cómo reproducir:** Editar únicamente la nota de una medición con `measuredAt = "2026-12-21T10:15:42Z"`: envía `"2026-12-21T10:15:00Z"`.
**Solución esperada:** Seguir el patrón de `ClinicalVisitModals.tsx:526-530` para detectar cambio real de fecha/hora y preservar `current.measuredAt` cuando no cambió, además de rechazar envíos sin cambios.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-record.test.mjs` verificando preservación de segundos y aviso sin cambios.
**Tareas asignadas:** `Desktop/T18`

### AUD-60 [BAJO]: `cvxCode` permite `maxLength={32}` sin validar `^\d{1,6}$` en `ClinicalImmunizationSchedulePanel.tsx`

**Ubicación:** `nightingale/src/features/clinical/ClinicalImmunizationSchedulePanel.tsx:536-545`.
**Causa raíz y detalle completo:** A diferencia de `ClinicalBackgroundModals.tsx:188-193`, el input rápido de `cvxCode` acepta letras y hasta 32 caracteres, fallando recién en Rust/API (`^[0-9]{1,6}$`).
**Cómo reproducir:** Ingresar `"ABC12345"` en `cvxCode` desde *"Registrar dosis"* y pulsar guardar.
**Solución esperada:** Limitar `maxLength={6}` y validar `/^\d{1,6}$/` en cliente antes de invocar el IPC.
**Cómo probar que quedó corregido:** Test en `tests/ui/clinical-pediatrics.test.mjs` rechazando `"ABC"` y `"1234567"` y aceptando `"146"`.
**Tareas asignadas:** `Desktop/T09`

### AUD-61 [BAJO]: `ClinicalPediatricVpcdPanel.tsx` permite duplicar inserciones en notas sin feedback/reset

**Ubicación:** `nightingale/src/features/clinical/ClinicalPediatricVpcdPanel.tsx:62-73`.
**Causa raíz y detalle completo:** Pulsar *"Insertar resumen VPCD en notas"* no limpia `checkedIds` ni muestra confirmación visual, facilitando duplicados accidentales.
**Cómo reproducir:** Marcar 2 hitos y pulsar el botón dos veces.
**Solución esperada:** Mostrar confirmación breve (`role="status"`) y limpiar o marcar como insertada la selección.
**Cómo probar que quedó corregido:** Test / revisión manual en `ClinicalPediatricVpcdPanel` confirmando feedback visible y no duplicación accidental.
**Tareas asignadas:** `Desktop/T16`

### AUD-62 [BAJO]: `immunization_rules.py` evalúa `adverse_event_note`/`contraindication_note` sin `.strip()`

**Ubicación:** `nightingale-api/src/api/clinical_records/domain/immunization_rules.py:554, 562, 688` vs `immunization_rules.rs:782, 792, 920`.
**Causa raíz y detalle completo:** Una cadena compuesta solo por espacios (`"   "`) se evalúa `True` en Python y `False` en Rust.
**Cómo reproducir:** Pasar `contraindication_note = "   "` en `evaluate_immunization_schedule`.
**Solución esperada:** Comprobar `bool(note and note.strip())` en Python.
**Cómo probar que quedó corregido:** Caso en `pediatric_immunization_golden.json` con `"   "` afirmando paridad API↔Rust.
**Tareas asignadas:** `API/T04`

### AUD-63 [BAJO]: `operations_cases.py` no reenvía `occurred_at_local` ni re-verifica `context.owner` en recibos confidenciales

**Ubicación:** `nightingale-api/src/api/sync/application/operations_cases.py:968-990, 1554-1658`.
**Causa raíz y detalle completo:** (1) `apply_pediatric_physical_exam_operation` y `apply_pediatric_adolescent_operation` no reciben `operation.occurred_at_local` del envelope; (2) `get_operation` no re-verifica `context.owner` si un recibo contiene estado confidencial (riesgo ante transferencia de titularidad antes de expiración).
**Cómo reproducir:** Enviar operación con `occurredAtLocal` solo en envelope; consultar recibo confidencial tras degradar/cambiar `owner`.
**Solución esperada:** Pasar `operation.occurred_at_local` a ambos handlers y verificar `context.owner` si el recibo es confidencial.
**Cómo probar que quedó corregido:** Tests en `tests/test_operations.py` / `test_pediatric_confidentiality_isolation.py`.
**Tareas asignadas:** `API/T07`

### AUD-64 [BAJO]: `contracts/api-v1/openapi.json` desactualizado (`x-generated.sourceHead`) + falta nota `.env` `API_SYNC_SIGNING_KEY >= 32`

**Ubicación:** `nightingale-api/contracts/api-v1/openapi.json`; `scripts/export_contracts.py --check`; `src/settings/api_settings.py:9`.
**Causa raíz y detalle completo:** Tras el commit `a88f3f6`, `export_contracts.py --check` falla con `Stale generated contract: openapi.json` (solo difiere `x-generated.sourceHead`). Además, las pruebas que importan `api_settings.py` fallan si `.env` tiene `API_SYNC_SIGNING_KEY < 32` caracteres.
**Cómo reproducir:** Ejecutar `uv run python scripts/export_contracts.py --check` y `uv run python -m unittest tests/test_who_growth.py` sin variable de entorno.
**Solución esperada:** Regenerar `contracts/api-v1/` (`API/T14`), copiar byte a byte a `nightingale/docs/contracts/api-v1/` (`Desktop/T01`) y documentar el requisito de `API_SYNC_SIGNING_KEY >= 32` en `docs/operations/development.md`.
**Cómo probar que quedó corregido:** `uv run python scripts/export_contracts.py --check` exit 0 y SHA-256 idéntico de `manifest.json` entre ambos repositorios.
**Tareas asignadas:** `API/T14`, `Desktop/T01`

### AUD-65 [BAJO]: Documentación desincronizada (`P-20261221-01-desktop/plan.md` y `0–1856` vs. `0–1826` días)

**Ubicación:** `nightingale/tasks/P-20261221-01-pediatrics-ve-clinical-record-desktop/plan.md:3, 88-100`; `nightingale-api/docs/decisions.md` (`D32`); `docs/specialty-clinical-domains.md:196`.
**Causa raíz y detalle completo:** `plan.md` de escritorio dice `Waiting at checkpoint C02` con `T08–T12` sin marcar aunque su `todo.md` está `Completed`. `D32` y `specialty-clinical-domains.md` mencionan `0–1856` días cuando `WHO2006_MAX_AGE_DAYS = 1826`.
**Cómo reproducir:** Comparar el encabezado de `plan.md` vs `todo.md` y buscar `1856` en `docs/`.
**Solución esperada:** Corregir `1856 → 1826` en `API/T01` y sincronizar estado/checkboxes de `P-20261221-01-pediatrics-ve-clinical-record-desktop/plan.md` en `Desktop/T24`.
**Cómo probar que quedó corregido:** Revisión directa confirmando coherencia con `todo.md` y `WHO2006_MAX_AGE_DAYS = 1826`.
**Tareas asignadas:** `API/T01`, `Desktop/T24`

---

## Remediación de Calidad de Pruebas (`AUD-66`–`AUD-72`)

### AUD-66 [PRUEBAS]: Oráculo circular OMS 2006/2007 en `test_who_growth.py`

**Ubicación:** `nightingale-api/tests/test_who_growth.py:51-65, 113-168, 303-360, 390-416`.
**Causa raíz y detalle completo:** Los 38 casos "dorados" llaman a las funciones de producción `lookup_who2006_*` / `lookup_who2007_*` para construir el valor esperado (solo existen 2 Z-scores hardcodeados). `test_length_height_07cm_conversion_at_730_731_days` no verifica que `z_score` cambie por los `0.7 cm`.
**Cómo reproducir:** Introducir un error de interpolación en `lookup_who2006_lenhei_lms`: el test sigue pasando.
**Solución esperada:** ≥50 casos independientes con valores esperados fijos de `WHO anthro` (incl. `0.7 cm` en `z_score`, interpolación WFL/WHO 2007 y `Z < -3`).
**Cómo probar que quedó corregido:** `uv run python -m unittest tests/test_who_growth.py -v` en verde y comprobación de que perturbar `lookup_who2006_lenhei_lms` hace fallar la suite.
**Tareas asignadas:** `API/T13`

### AUD-67 [PRUEBAS]: Tests débiles y rotos en `test_pediatric_vitals.py`

**Ubicación:** `nightingale-api/tests/test_pediatric_vitals.py:114-155, 180-209, 320-340`.
**Causa raíz y detalle completo:** Solo afirma 1 celda (`niño 5a, P50`), donde 2004 y 2017 coinciden (dejando pasar `AUD-01`). `test_18yo_hr_rr_and_unavailable_bp` pasa `age_years=6` en vez de `18`. `test_read_pediatric_vitals_evaluates_latest_records` usa `measured_at` 2 meses en el futuro. Faltan tests de clamping `<5%`/`>95%`, interpolación, sistólica/diastólica aislada y talla `>365 d`.
**Cómo reproducir:** Inspeccionar las 3 funciones citadas en `test_pediatric_vitals.py`.
**Solución esperada:** Reemplazar por oráculos multi-celda independientes de AAP 2017 Tablas 4 y 5, pasar `age_years=18` real, corregir fecha del fixture y cubrir bordes faltantes.
**Cómo probar que quedó corregido:** `uv run python -m unittest tests/test_pediatric_vitals.py -v` en verde y verificar que revertir 1 celda a 2004 hace fallar el test.
**Tareas asignadas:** `API/T13`

### AUD-68 [PRUEBAS]: Falta de fixtures JSON dorados compartidos Python↔Rust y tests finos en `test_immunizations.py`

**Ubicación:** `nightingale-api/tests/test_pediatric_immunization_rules.py`; `tests/test_immunizations.py`; `nightingale/src-tauri/src/components/clinical_records/immunization_rules.rs`.
**Causa raíz y detalle completo:** No existen tests para `"Hepatitis B"` sin CVX, `Bexsero`/MenB vs MenACWY, `DTaP` + `Hib` mismo día, `"Haemophilus influenzae"` ni intervalos estratificados; `test_immunizations.py` solo valida Pydantic (77 líneas) sin probar DAO ni `valid_immunization_details_for_certificate`; no hay fixture JSON cruzado Python↔Rust.
**Cómo reproducir:** Revisar `tests/test_immunizations.py` y `test_pediatric_immunization_rules.py`.
**Solución esperada:** Crear `pediatric_immunization_golden.json` compartido y ejecutado por Python y Rust, y ampliar `test_immunizations.py` con persistencia, `entered-in-error` y exclusión confidencial.
**Cómo probar que quedó corregido:** Ambas suites (`test_pediatric_immunization_rules.py` + `immunization_rules` Rust) pasan 100% de los casos del mismo JSON.
**Tareas asignadas:** `API/T13`, `Desktop/T22`

### AUD-69 [PRUEBAS]: Test `VAC` mal nombrado / mock falso (`created_at`) y falta de pruebas de watermark/escalamiento

**Ubicación:** `nightingale-api/tests/test_clinical_documents_pediatrics.py:950-1005`; `tests/test_pediatric_confidentiality_isolation.py`.
**Causa raíz y detalle completo:** `test_vac_adult_patient_omits_guardian_snapshot` nunca invoca `emit_clinical_document` ni usa un adulto `>=18 a`; usa `SimpleNamespace(created_at=...)` enmascarando `AUD-21`. Falta probar watermark tras anular/sustituir PDF y escalamiento `false → true` con hijos vinculados.
**Cómo reproducir:** Leer líneas 950–1005 de `test_clinical_documents_pediatrics.py`.
**Solución esperada:** Reescribir el test llamando `emit_clinical_document` con paciente `>=18 a`, usar objeto con `date_added` real y añadir tests de watermark y escalamiento LOPNNA.
**Cómo probar que quedó corregido:** `uv run python -m unittest tests/test_clinical_documents_pediatrics.py tests/test_pediatric_confidentiality_isolation.py -v` en verde.
**Tareas asignadas:** `API/T14`

### AUD-70 [PRUEBAS]: Ausencia de pruebas ejecutadas contra PostgreSQL vivo para migraciones `20261221_01`–`08` + `20261223_01`

**Ubicación:** `nightingale-api/tests/test_pediatric_development_api.py`; `tests/test_pediatric_confidentiality_isolation.py`.
**Causa raíz y detalle completo:** Todas las verificaciones de migraciones `20261221_01`–`08` han sido aserciones de texto (`self.assertIn`) con DAOs mockeados (`AsyncMock`). Nunca se han probado triggers diferidos, backfill `HC-000001`, reemplazo de `patient_clinical_timeline_check1`, trigger LOPNNA `<18` ni cota `NUMERIC(8,3)` en PostgreSQL real.
**Cómo reproducir:** Buscar `20261221_` en `tests/`: solo inspecciones estáticas.
**Solución esperada:** Crear `tests/test_pediatrics_ve_live_postgres.py` completo y ejecutarlo cuando `127.0.0.1:5432` esté disponible (documentando explícitamente el límite si no lo está).
**Cómo probar que quedó corregido:** Ejecutar `uv run python -m unittest tests/test_pediatrics_ve_live_postgres.py -v` contra PostgreSQL aislado (sin fallos ni `skip` engañosos).
**Tareas asignadas:** `API/T14`

### AUD-71 [PRUEBAS]: Brechas en pruebas Rust (`clinical_local`+`remove`, AAP 2017, UTC-4, bandas vacías, gating, adulto `minor_without_document`, CRLF)

**Ubicación:** `nightingale/src-tauri/src/components/clinical_records/who_lms.rs:2320-2520`; `src-tauri/src/tests/components/clinical_records/pediatrics_ve_tests.rs:255-430, 800-885`; `src-tauri/src/tests/components/patients/completeness_tests.rs`.
**Causa raíz y detalle completo:** `pediatrics_ve_tests.rs` probó `RemoteChange::Remove` con `clinical_local` vacío (ocultando `AUD-04`) y en `L255-430` armó un grafo con registros no confidenciales ligados a atención confidencial. `who_lms.rs` usa aserciones `.is_some()` y omite `points = []`, UTC-4, CRLF, WHO 2007/WFL, `Z < -3` y `age 13–17`. Faltan tests de gating offline y adulto `minor_without_document`.
**Cómo reproducir:** Inspeccionar los rangos de líneas citados.
**Solución esperada:** Añadir cobertura real para todos los casos enumerados en `who_lms.rs`, `pediatrics_ve_tests.rs`, `pediatric_dentistry_tests.rs` y `completeness_tests.rs`, y corregir el grafo inválido en `pediatrics_ve_tests.rs`.
**Cómo probar que quedó corregido:** `cargo test --workspace --locked` (MSVC) en verde con 0 `#[ignore]` en los nuevos tests.
**Tareas asignadas:** `Desktop/T22`, `Desktop/T23`

### AUD-72 [PRUEBAS]: Pruebas UI basadas en regex sobre código fuente que no detectan bugs reales

**Ubicación:** `nightingale/tests/ui/clinical-pediatrics.test.mjs:890-900, 1107, 1199-1217, 1244-1246, 1414`; `tests/ui/patients-directory.test.mjs`; `tests/ui/clinical-record.test.mjs:725`.
**Causa raíz y detalle completo:** Checks `readFileSync` + regex (p. ej. `/recordImmunization/`, `encounterId: selectedEncounterId || null`, `modal-actions` solo en un archivo, `localTodayIso` solo en un archivo) dejaron pasar `AUD-02`, `AUD-06`, `AUD-07`, `AUD-16`, `AUD-18`, `AUD-19`, `AUD-33`, `AUD-37`, `AUD-39`, `AUD-48` y `AUD-54`.
**Cómo reproducir:** Ejecutar `pnpm test:ui` hoy: `233/233` pasan pese a los crashes y bugs críticos confirmados.
**Solución esperada:** Reemplazar regex débiles por pruebas conductuales/de helper y validación de payloads reales contra los esquemas de Rust/API en los 3 archivos de `tests/ui/`.
**Cómo probar que quedó corregido:** `pnpm test:ui` en verde y verificación de que reintroducir cualquiera de los bugs listados hace fallar el test correspondiente.
**Tareas asignadas:** `Desktop/T23`, `Desktop/T24`
