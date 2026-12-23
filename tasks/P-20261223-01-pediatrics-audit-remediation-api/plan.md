# P-20261223-01-pediatrics-audit-remediation-api: Remediación Integral de Auditoría de Pediatría (API)

**Status:** Approved
**Created:** 2026-12-23
**Updated:** 2026-12-23
**Task list:** [todo.md](todo.md)
**Findings catalog:** [findings.md](findings.md) (`AUD-01`–`AUD-72`: ubicación exacta, causa raíz, reproducción, solución y pruebas de regresión)
**Related plans:** [P-20261211-01-specialty-core-foundation](../P-20261211-01-specialty-core-foundation/plan.md) (Completed), [P-20261213-01-pediatrics-module-api](../P-20261213-01-pediatrics-module-api/plan.md) (Completed), [P-20261214-01-pediatric-dentistry-synergy-api](../P-20261214-01-pediatric-dentistry-synergy-api/plan.md) (Completed), [P-20261221-01-pediatrics-ve-clinical-record-api](../P-20261221-01-pediatrics-ve-clinical-record-api/plan.md) (Completed), plan espejo de escritorio [P-20261223-01-pediatrics-audit-remediation-desktop](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261223-01-pediatrics-audit-remediation-desktop/plan.md) (Approved)

## Overview

Corregir de raíz **todos** los hallazgos detectados en las Pasadas 1 y 2 de la auditoría integral del módulo de Pediatría (`AUD-01`–`AUD-72`) correspondientes a `nightingale-api` — sin atajos, sin reabrir planes cerrados y manteniendo estricta paridad con el plan espejo de escritorio:

1. **Bloqueantes clínicos de datos y reglas (`AUD-01`, `AUD-03`, `AUD-09`–`AUD-12`, `AUD-57`, `AUD-62`):** sustituir `bp_tables.json` (actualmente Fourth Report 2004 etiquetado como AAP 2017) por las **tablas oficiales AAP 2017** (Tablas 4 y 5), eliminar las colisiones de subcadena (`"hepa"` en `"hepatitis"`, `"influenza"` en `"Haemophilus influenzae"`), separar MenB de MenACWY, desacoplar Hib de DTaP, incorporar alias VE y reglas estratificadas por edad en `ve_pai_svpp`/`cdc_cdsi`.
2. **Bloqueantes de confidencialidad LOPNNA y `patients` (`AUD-05`, `AUD-31`, `AUD-33`, `AUD-63`):** cerrar el escalamiento `UpdatePatientEncounter(is_adolescent_confidential: false → true)` con hijos vinculados (`O5`), excluir dosis ligadas a atenciones confidenciales en `VAC`, re-verificar `encounter_id` al emitir documentos, cerrar el bypass LOPNNA `<18` en `profile_bookable`, exigir `adolescent_medicine` a asistentes en `pediatric_cases.py`, reenviar `occurred_at_local` y re-verificar `context.owner` en recibos confidenciales.
3. **Analítica, crecimiento, `O1`/`O2` y paridad de zona horaria (`AUD-13`, `AUD-15`, `AUD-16`, `AUD-17`, `AUD-24`, `AUD-40`, `AUD-41`, `AUD-42`, `AUD-43`, `AUD-65`):** añadir `.gitattributes` LF, corregir `.astimezone(tz)` en `/analytics/series`, alinear rangos etarios (`0–27 d`, `12–18 a` vs `3–17 a` PA), bandas mixtas `who2006`/`who2007` y `weight_for_length` a ambos lados de 24m, cruce de carriles en edad 5, fechas de señales neonatales, redondeo/precedencia y tie-breaker 4C, y ejecutar las decisiones explícitas sobre **CDC 2–20 años (`O1`)** y **`neonatology` (`O2`)**.
4. **Documentos clínicos (`REC`, `VAC`, `GUI`) y `O3` (`AUD-19`, `AUD-20`, `AUD-21`, `AUD-22`, `AUD-23`, `AUD-52`, `AUD-53`):** invalidar/regenerar watermark `"ANULADO"`/`"SUSTITUIDO"` al anular/sustituir PDFs, usar `date_added` en el tutor de `VAC`, añadir `product_name`/`administrator_name` al snapshot de dosis **y** renderizarlos en el PDF `VAC`, quitar el default fijo `"ve_pai_svpp"` en `VAC`, asegurar QR cuando falta `sync_signing_key`, imprimir la base ponderal en copia paciente de récipes, acotar `mg_per_kg_basis <= 99999.999` (`NUMERIC(8,3)`), corregir `cp1252` (`≥`, `≤`, `→`) y wrapping de cabecera, incluir `UpdatePrescriptionDraftPayload` en huella legacy, y aplicar `O3` sobre `parent_guidance` en Hub y `PatientClinicalDocumentView`.
5. **Neurodesarrollo, tamizajes (`O4`), adolescencia, timeline y endurecimiento PG (`AUD-26`, `AUD-27`, `AUD-29`, `AUD-46`, `AUD-56`):** eliminar la trampa clínica `PHQ-9A` ítem 9 / `EPDS` ítem 10, añadir banderas rojas 4/9/12/18/24m, ejecutar `O4` (`denver_ii`, `peds`, `asq3`), validar enteros y rangos fisiológicos, validación cronológica/FUM futura/pubertad precoz en adolescencia, ampliar `ClinicalEntryType` (`history.py`), constraints PG y `timeline_cases.py` para desarrollo/tamizajes, endurecer Pydantic `strict=True`, orden de fechas en alergias/condiciones, defaults `include_confidential=False` en DAOs y `latest_valid_encounter_for_patient`, y migración Alembic `20261223_01`.
6. **Pruebas reales, oráculos independientes, PostgreSQL vivo y contrato oficial (`AUD-64`, `AUD-66`–`AUD-70`):** reemplazar oráculos circulares por casos independientes `WHO anthro` y AAP 2017 multi-celda (incl. `age_years=18`), crear fixtures JSON compartidos Python↔Rust para inmunizaciones, arreglar `test_vac_adult_patient_omits_guardian_snapshot`, añadir `tests/test_pediatrics_ve_live_postgres.py` y regenerar `contracts/api-v1/`.

## Source of Truth

- [findings.md](findings.md) — **fuente detallada de cada hallazgo `AUD-01`–`AUD-72`** (ubicación exacta, causa raíz, reproducción, solución y cómo probar que quedó corregido).
- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§5, §7.2–7.4, §8, §10).
- [docs/decisions.md](../../docs/decisions.md) (`D31`–`D53`, y `D54`+ a aprobar en `C01`).
- [docs/database-schema.md](../../docs/database-schema.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/contracts.md](../../docs/contracts.md) y [docs/architecture.md](../../docs/architecture.md).

## Matriz Completa de Trazabilidad de Hallazgos (`AUD-01`–`AUD-72`)

Todos los hallazgos de ambas pasadas están trazados sin omisiones y coinciden 1:1 con [findings.md](findings.md) y con el plan espejo de escritorio.

| ID | Severidad | Resumen verificable | API (`nightingale-api`) | Escritorio (`nightingale`) |
|---|---|---|---|---|
| `AUD-01` | CRÍTICO | `bp_tables.json` contiene Fourth Report 2004 etiquetado como AAP 2017 (+2 a +4 mmHg) | `T02` | `T01` |
| `AUD-02` | CRÍTICO | `ClinicalImmunizationSchedulePanel.tsx:286` envía `sourceType: "observed" \| "patient_reported"` (crash 100%) | N/A (solo escritorio) | `T09` |
| `AUD-03` | CRÍTICO | Colisión `"hepa"` dentro de `"hepatitis"` acredita HepA por cada dosis de HepB | `T04` | `T03` |
| `AUD-04` | CRÍTICO | Resurrección LOPNNA en `clinical_local` tras `RemoteChange::Remove` en Rust | N/A (solo escritorio) | `T02` |
| `AUD-05` | CRÍTICO | `UpdatePatientEncounter` `false → true` sin validar hijos; `VAC` y emisión no re-verifican confidencialidad | `T07`, `T08` | `T05` |
| `AUD-06` | CRÍTICO | `weight_for_length` grafica y muestra puntos `xUnit: "days"` como `"365 cm"` | N/A (solo escritorio) | `T13` |
| `AUD-07` | CRÍTICO | Crash 100% IPC `patients_add_patient_identifier` (`unknown field 'id'`) | N/A (solo escritorio) | `T09` |
| `AUD-08` | CRÍTICO | Fuga de historial remoto entre pacientes en `ClinicalHistoryPanel.tsx` | N/A (solo escritorio) | `T10` |
| `AUD-09` | ALTO | MenB (`CVX 162/163`, `148`, `"bexsero"`) acreditado erróneamente como MenACWY | `T04` | `T03` |
| `AUD-10` | ALTO | Hib/`CVX 110` colapsados en `dtap_hib`; `"influenza"` en `"Haemophilus influenzae"`; `CVX 102`/alias VE | `T04` | `T03` |
| `AUD-11` | ALTO | Intervalos planos (HepB, DTaP/Polio, PCV, Varicela ≥13a, HPV ≥15a); flu móvil `cdc_cdsi`; fecha futura VE | `T05` | `T03` |
| `AUD-12` | ALTO | Default `VePaiSvpp` fijo en Rust/`follow_up_suggestions`/`VAC`; fecha UTC en `inbound.rs`; dedup señales | `T05`, `T08` | `T03`, `T09`, `T12` |
| `AUD-13` | ALTO | Divergencia UTC vs. zona de cuenta (`who_lms.rs`, `anesthetic_ceiling.rs`, `follow_up_suggestions.rs`, `/analytics/series`) | `T02` | `T04` |
| `AUD-14` | ALTO | Rust `who_lms.rs` sella bandas `intergrowth21_preterm` con metadatos OMS cuando `points` está vacío | N/A (solo escritorio) | `T04` |
| `AUD-15` | ALTO | SHA-256 en Rust sin normalizar CRLF→LF y ausencia de `.gitattributes` | `T02` | `T01`, `T04` |
| `AUD-16` | ALTO | Eje X invertido (`xValue < 0`); bandas colapsadas en series mixtas `who2006`/`who2007` y `P/L` 24m | `T03` | `T04`, `T13` |
| `AUD-17` | ALTO | Curvas **CDC 2–20 años** faltantes sin decisión formal (`decisions.md`); PA AAP 2017 usa talla CDC 2000 | `T01`, `T06` | `T04` |
| `AUD-18` | ALTO | Dosificación: coma `"12,5"`, redondeo `0.5 ml` (±33%), `Math.round(24/n)`, `"1 días"`, `frequency` vacío, sin gotas | N/A (solo escritorio) | `T14` |
| `AUD-19` | ALTO | PDF récipe omite base ponderal; `ClinicalDocumentPreview.tsx` filtra posología en Copia Farmacia | `T09` | `T14` |
| `AUD-20` | ALTO | PDFs anulados/sustituidos sirven caché antiguo sin marca `"ANULADO"`/`"SUSTITUIDO"` | `T08`, `T09` | N/A (solo API) |
| `AUD-21` | ALTO | `active_responsible_guardian_summary` usa `created_at` inexistente en lugar de `date_added` | `T08` | N/A (solo API) |
| `AUD-22` | ALTO | `parent_guidance` permitido en Patient Hub en contradicción con `D46` | `T01`, `T08`, `T09` | `T07`, `T14` |
| `AUD-23` | ALTO | `mg_per_kg_basis` sin cota causa overflow `NUMERIC(8,3)` en PostgreSQL (`>=100000`) | `T10` | `T07` |
| `AUD-24` | ALTO | Submódulo `neonatology` 100% muerto / sin efecto en API, Rust y UI | `T01`, `T06` | `T04` |
| `AUD-25` | ALTO | `milestonesAchievedCodes`, `milestonesPendingCodes` y `executiveFunctionNotes` (`0–9a`) sin cablear en UI | N/A (solo escritorio) | `T09`, `T16` |
| `AUD-26` | ALTO | Violación `R17` (4 esferas como `"expected"`) y banderas rojas 4/9/12/18/24m ausentes | `T10` | `T05`, `T16` |
| `AUD-27` | ALTO | Trampa `PHQ-9A` ítem 9 / `EPDS` ítem 10; faltan `Denver II`/`PEDS`/30m; `ASQ-3`; decimales; cotas; `riskBand` UI | `T01`, `T10` | `T05`, `T16` |
| `AUD-28` | ALTO | Tarjetas de Examen Físico y Adolescencia ocultan notas/reflejos/HEADSSS sin *"Ver detalle"* en solo lectura | N/A (solo escritorio) | `T16` |
| `AUD-29` | ALTO | Adolescencia sin adaptación por sexo, sin validación cronológica/FUM futura, mínimo `4.0` y `Decimal(4,2)` | `T10` | `T06`, `T16` |
| `AUD-30` | ALTO | Revelación de metadatos LOPNNA en hoja impresa; sin aviso al incluir; anexo adolescente truncado | N/A (solo escritorio) | `T15` |
| `AUD-31` | ALTO | Bypass LOPNNA `<18` en `profile_bookable` para menores `own_document` sin representante legal | `T07` | N/A (solo API) |
| `AUD-32` | ALTO | Selectores de atención en 8 modales exponen atenciones confidenciales y `entered-in-error` | N/A (solo escritorio) | `T12`, `T14`, `T17`, `T18` |
| `AUD-33` | ALTO | Desajuste de gating `canMarkConfidential`, ausencia de gating modular en Rust y asistentes en `pediatric_cases.py` | `T07` | `T05`, `T06`, `T07`, `T11` |
| `AUD-34` | ALTO | Estado obsoleto/carreras en `patientId` (`PhysicalExam`, `Adolescent`, `FollowUp`) y bucle *"Sin atención asociada"* | N/A (solo escritorio) | `T10`, `T16` |
| `AUD-35` | ALTO | Checkbox LOPNNA duplicado/Escape en `ClinicalVisitModals`; campos pediátricos no editables; trampa `"administered_here"` y UTC | N/A (solo escritorio) | `T11`, `T12`, `T17`, `T18` |
| `AUD-36` | ALTO | Rechazos offline→sync (adulto `minor_without_document`, UTC 18a, cruces confidenciales, `encounterKind: null`, `fundingSource: null`, `depends_on`, decimales, `getPediatricAdolescentAssessment`) | N/A (solo escritorio) | `T05`, `T06`, `T09`, `T12` |
| `AUD-37` | MEDIO | `ClinicalRecordPage.tsx` omite `listPediatricPhysicalExams` y `"vaccination_certificate"` en `initialCreateType` | N/A (solo escritorio) | `T11` |
| `AUD-38` | MEDIO | Guardado parcial en `ClinicalPediatricVisitModal`: cancelar sin `onSaved()`, `resolveEncounterLink` y `occurredAt` | N/A (solo escritorio) | `T17` |
| `AUD-39` | MEDIO | Guardas `shouldAcceptRemote*` rechazan anulaciones remotas (`entered-in-error`) | N/A (solo escritorio) | `T13` |
| `AUD-40` | MEDIO | Alertas neonatales sin fecha y permanentes; cruce de carriles reiniciado en edad 5; bandas vacías ocultas | `T03` | `T04`, `T13` |
| `AUD-41` | MEDIO | Paridad Python↔Rust en redondeos, precedencia de límites, `x_value`, BMI, `age_days`, pareja talla y tie-breaker 4C | `T03` | `T04` |
| `AUD-42` | MEDIO | PA sistólica aislada oculta umbral de hipotensión; rangos FC/FR usan `365 * years` | `T02` | `T13` |
| `AUD-43` | MEDIO | Etapas etarias en conflicto entre 5 módulos (`0–27d`/`0–28d`/`0–60d`, `10a`/`12a`, hueco `10–11a`, `toddler`, tope `17/18a`) | `T02` | `T04`, `T13`, `T16`, `T21` |
| `AUD-44` | MEDIO | Omisiones en guías anticipatorias (RN `3–5d`, sueño seguro `1–11m`, petequias `<24m`, silla contramarcha) | N/A (solo escritorio) | `T13` |
| `AUD-45` | MEDIO | `stage_one.rs` degrada `sourceType` a `"unknown"`; `ClinicalProfileSection` UTC, `currentBase` y solo-fuente | N/A (solo escritorio) | `T05`, `T19` |
| `AUD-46` | MEDIO | Paridad de timeline/historial (desarrollo/tamizajes en API; examen/adolescencia en Rust y `online.rs`; navegación) | `T11`, `T12` | `T05`, `T08`, `T10` |
| `AUD-47` | MEDIO | `ClinicalHistorySheet.tsx` omite `medicationCategory` e ICE/informante de atenciones | N/A (solo escritorio) | `T15` |
| `AUD-48` | MEDIO | `ClinicalOverviewPanel`/`ContextSidebar`: `localTodayIso()`, primera talla vs. más reciente, `indications` crudas | N/A (solo escritorio) | `T20` |
| `AUD-49` | MEDIO | `ClinicalSafetyStrip.tsx` renderiza contenedor vacío al degradar permisos | N/A (solo escritorio) | `T20` |
| `AUD-50` | MEDIO | UI Pacientes: Wizard 500 chars, validaciones/edición de IDs en Editor, MRN duplicado, aviso tutor, tope 500 | N/A (solo escritorio) | `T20`, `T21` |
| `AUD-51` | MEDIO | `ClinicalDocumentsSection.tsx` sin reset por `patientId` y chips pediátricos siempre visibles | N/A (solo escritorio) | `T11` |
| `AUD-52` | MEDIO | Editor/calc de récipes (`defaultWeightForNew`, `<details open>`, duplicados/keywords, `bottlesCount`, Paso 1, UTC, huella `UpdatePrescriptionDraft`) | `T07` | `T14` |
| `AUD-53` | MEDIO | QR sin `sync_signing_key`, `cp1252` (`≥/≤/→`), wrap cabecera, `product_name`/`administrator_name` y enums crudos en preview VAC | `T08`, `T09` | `T14` |
| `AUD-54` | MEDIO | `DESIGN.md`/a11y/higiene React (`.modal-actions`, SVG `role="img"`, modal sin `alert`, `tabular-nums`, `busyRef`, `noValidate`) | N/A (solo escritorio) | `T11`, `T12`, `T13`, `T16`, `T17`, `T19` |
| `AUD-55` | MEDIO | 20+ wrappers `unknown` en `clinical.ts`, 4 comandos Tauri muertos, `ClinicalEditorLegacyFields` (`Number`, `type`) | N/A (solo escritorio) | `T09`, `T18` |
| `AUD-56` | MEDIO | PG `home_address <= 500`, triggers/FKs/btrim desarrollo y tamizajes, Pydantic `strict=True`, `include_confidential=False`, fechas alergias/condiciones, Rust `non_null`/`MAX_ITEMS` | `T07`, `T10`, `T11`, `T12` | `T05`, `T07` |
| `AUD-57` | MEDIO | Texto *catch-up* `"upcoming"` muestra edad infantil obsoleta | `T05` | `T03` |
| `AUD-58` | BAJO | `timeZone="America/Caracas"` hardcodeado en `ClinicalRiskModals`/`LegacyFields`; `localTodayIso()` en `ParentGuidance` | N/A (solo escritorio) | `T12`, `T18`, `T19` |
| `AUD-59` | BAJO | `ClinicalMeasurementModals.tsx` trunca segundos en cada edición y sin detección no-op | N/A (solo escritorio) | `T18` |
| `AUD-60` | BAJO | `cvxCode` permite `maxLength={32}` sin validar `^\d{1,6}$` en `ClinicalImmunizationSchedulePanel.tsx` | N/A (solo escritorio) | `T09` |
| `AUD-61` | BAJO | `ClinicalPediatricVpcdPanel.tsx` permite duplicar inserción en notas sin feedback/reset | N/A (solo escritorio) | `T16` |
| `AUD-62` | BAJO | `immunization_rules.py` comprueba notas sin `.strip()` | `T04` | N/A (solo API) |
| `AUD-63` | BAJO | `operations_cases.py` no reenvía `occurred_at_local`; `get_operation` no re-verifica `context.owner` | `T07` | N/A (solo API) |
| `AUD-64` | BAJO | `contracts/api-v1/openapi.json` con `x-generated.sourceHead` desactualizado + nota `.env` `API_SYNC_SIGNING_KEY >= 32` | `T14` | `T01` |
| `AUD-65` | BAJO | `P-20261221-01-desktop/plan.md` desincronizado y `0–1856` vs. `0–1826` días en `D32`/docs | `T01` | `T24` |
| `AUD-66` | PRUEBAS | Reemplazar oráculo circular OMS en `test_who_growth.py` por >=50 casos independientes `WHO anthro` | `T13` | N/A (solo API) |
| `AUD-67` | PRUEBAS | Reemplazar test PA de 1 celda, `test_18yo` roto y fecha futura por oráculo AAP 2017 Tablas 4 y 5 | `T13` | N/A (solo API) |
| `AUD-68` | PRUEBAS | Fixtures JSON dorados compartidos Python↔Rust para inmunizaciones + ampliar `test_immunizations.py` | `T13` | `T22` |
| `AUD-69` | PRUEBAS | Arreglar `test_vac_adult_patient_omits_guardian_snapshot` (`date_added` real) + tests watermark/escalamiento LOPNNA | `T14` | N/A (solo API) |
| `AUD-70` | PRUEBAS | Suite viva `tests/test_pediatrics_ve_live_postgres.py` para migraciones `20261221_01`–`08` + `20261223_01` | `T14` | N/A (solo API) |
| `AUD-71` | PRUEBAS | Ampliar pruebas Rust (`clinical_local`+`remove`, AAP 2017, UTC-4, bandas vacías, gating, adulto `minor_without_document`, CRLF) | N/A (solo escritorio) | `T22`, `T23` |
| `AUD-72` | PRUEBAS | Reemplazar regex débiles en `tests/ui/` por pruebas conductuales y de validación de payload | N/A (solo escritorio) | `T23`, `T24` |

## Architecture Decisions

- **Cero atajos sobre invariantes vigentes:** se mantiene la arquitectura hexagonal estricta (los DAOs con `commit=False`, `application/` sin SQLAlchemy en runtime, `infrastructure/` solo endpoints), los 12 permisos clínicos publicados, aislamiento total de `vademecum` y `billing`, y ausencia de diagnósticos automáticos.
- **No reabrir planes cerrados:** toda corrección vive en `P-20261223-01-pediatrics-audit-remediation-api`; las referencias a `P-20261213-01`, `P-20261214-01` y `P-20261221-01` permanecen intactas como histórico.
- **Compuerta de decisiones `O1`–`O5` antes de código:** `T01` y `C01` cierran explícitamente las 5 decisiones normativas antes de modificar datasets, esquemas, migraciones o contratos.
- **Fuente única de verdad de contratos y fixtures:** `nightingale-api` exporta `contracts/api-v1/` (consumido byte a byte en `nightingale/docs/contracts/api-v1/`) y publica los fixtures JSON dorados de inmunizaciones (`AUD-68`) para consumo del plan espejo.
- **Migración única lineal `20261223_01`:** consolida endurecimientos PG (`home_address <= 500`, triggers diferidos y FKs compuestas en desarrollo/tamizajes, ampliación de `patient_clinical_timeline_check1` + `patient_clinical_timeline_entry_type_check` + backfill para `pediatric_development_assessment` y `pediatric_screening`, y cambios derivados de `O4`), encadenada sobre `20261221_08`.

## Dependency Order

```text
T01 (O1–O5, D54+, docs 0–1826 d, schema/api-v1)
  └──► C01 (Aprobación de O1–O5 y diseño antes de tocar código)
         ├──► T02 (AAP 2017 oficial + .astimezone + HR/RR civil + cortes etarios + .gitattributes LF)
         │      └──► T03 (Bandas mixtas, P/L 24m, carriles edad 5, señales, redondeo/4C)
         └──► T04 (Inmunizaciones: colisiones, MenB/MenACWY, Hib/DTaP, alias VE, .strip)
                └──► T05 (Intervalos etarios, flu 12m, fecha futura VE, perfil y texto catch-up)
                       └──► C02 (Revisión AAP 2017, analítica/crecimiento e inmunizaciones)
                              ├──► T06 (O1: CDC 2–20a + O2: neonatology real o retiro)
                              ├──► T07 (LOPNNA false→true, profile_bookable, asistentes, default DAO, huella Rx)
                              ├──► T08 (VAC confidencial/date_added/snapshot/default + history_cases + O3 view)
                              ├──► T09 (Watermark PDF, O3 Hub, Rx PDF, VAC PDF product/admin, Unicode)
                              ├──► T10 (mg_per_kg_basis, PHQ-9A/EPDS, O4, banderas rojas, adolescencia, strict)
                              └──► T11 (strict encounters/notes, fechas alergias/condiciones, history.py)
                                     └──► T12 (Migración 20261223_01 + timeline_cases + DAOs include_confidential=False)
                                            └──► C03 (Revisión seguridad, docs, desarrollo y migración)
                                                   ├──► T13 (Oráculos WHO/AAP 2017 + fixtures JSON vacunas)
                                                   └──► T14 (VAC/LOPNNA tests, PG vivo, export_contracts.py --check)
                                                          └──► C04 (Aceptación final API y entrega de contrato)
```

## Task List

### Phase 1: Decisiones Normativas (`O1`–`O5`) y Alineación Documental
- [ ] T01: Formalizar decisiones `O1`–`O5` (`D54`+), corregir `0–1856` → `0–1826` días en `D32`/`specialty-clinical-domains.md` y actualizar `database-schema.md` y `api-v1.md` (`AUD-17`, `AUD-22`, `AUD-24`, `AUD-27`, `AUD-65`)

### C01: Aprobación de `O1`–`O5` y diseño físico/HTTP antes de código
- [ ] Decisiones `O1`–`O5` resueltas explícitamente y aprobadas por el usuario en `docs/decisions.md` antes de iniciar `T02`

### Phase 2: Datos Normativos AAP 2017, Analítica e Inmunizaciones
- [ ] T02: Reemplazar `bp_tables.json` por tablas oficiales AAP 2017 (Tablas 4 y 5), añadir `.gitattributes` LF, corregir `.astimezone(tz)` en `/analytics/series` y alinear edad civil/cortes HR/RR vs PA (`AUD-01`, `AUD-13`, `AUD-15`, `AUD-42`, `AUD-43`)
- [ ] T03: Corregir bandas mixtas `who2006`/`who2007`, `weight_for_length` a ambos lados de 24m, cruce de carriles en edad 5, señales neonatales y paridad de redondeo/tie-breaker 4C (`AUD-16`, `AUD-40`, `AUD-41`)
- [ ] T04: Corregir colisiones de subcadenas (`hepa`/`hepatitis`, `influenza`/`Haemophilus`), MenB vs. MenACWY, Hib/DTaP/`CVX 110`/`102`/`198`/Polio/`dTpa`/alias VE y `.strip()` (`AUD-03`, `AUD-09`, `AUD-10`, `AUD-62`)
- [ ] T05: Implementar intervalos estratificados por edad, Influenza móvil 12m en `cdc_cdsi`, guarda de fecha futura en `ve_pai_svpp`, texto *catch-up* correcto y paridad de perfil/deduplicación (`AUD-11`, `AUD-12`, `AUD-57`)

### C02: Revisión de AAP 2017, Analítica/Crecimiento e Inmunizaciones
- [ ] Tablas AAP 2017 verificadas con SHA-256 oficial, suites focales en verde y revisión del usuario completada

### Phase 3: `O1`/`O2`, Seguridad LOPNNA, Documentos, Desarrollo/Adolescencia y Migración
- [ ] T06: Ejecutar `O1` (CDC 2–20 años SHA-256 o diferimiento formal) y `O2` (`has_neonatology_module()` o retiro limpio de `neonatology`) (`AUD-17`, `AUD-24`)
- [ ] T07: Endurecer LOPNNA en `UpdatePatientEncounter` (`O5`), cerrar bypass `<18` en `profile_bookable`, exigir `adolescent_medicine` a asistentes, `include_confidential=False` en `latest_valid_encounter_for_patient`, reenviar `occurred_at_local`, validar `context.owner` en recibos y huella legacy `UpdatePrescriptionDraft` (`AUD-05`, `AUD-31`, `AUD-33`, `AUD-52`, `AUD-56`, `AUD-63`)
- [ ] T08: Proteger `VAC` (excluir dosis confidenciales, re-verificar `encounter_id` al emitir), corregir `date_added` en tutor, añadir `product_name`/`administrator_name`, quitar default fijo `"ve_pai_svpp"`, aplicar `O3` en `PatientClinicalDocumentView` e invalidar artefactos al anular/sustituir (`AUD-05`, `AUD-12`, `AUD-20`, `AUD-21`, `AUD-22`, `AUD-53`)
- [ ] T09: Regenerar watermark `"ANULADO"`/`"SUSTITUIDO"` en PDFs, aplicar `O3` (`parent_guidance` en Hub), asegurar QR sin `sync_signing_key`, imprimir base ponderal en récipe, renderizar `product_name`/`administrator_name` en PDF `VAC`, soportar Unicode y wrap de cabecera (`AUD-19`, `AUD-20`, `AUD-22`, `AUD-53`)
- [ ] T10: Acotar `mg_per_kg_basis <= 99999.999`, corregir `PHQ-9A`/`EPDS` ítem 9/10, implementar `O4` (`denver_ii`, `peds`, `asq3`), enteros/cotas fisiológicas, banderas rojas 4/9/12/18/24m, validación cronológica/FUM/pubertad precoz en adolescencia y `strict=True` en desarrollo/adolescencia (`AUD-23`, `AUD-26`, `AUD-27`, `AUD-29`, `AUD-56`)
- [ ] T11: Aplicar `strict=True` en `encounters`/`notes`, validar orden de fechas en alergias/condiciones y ampliar `ClinicalEntryType` en `history.py` con desarrollo y tamizajes (`AUD-46`, `AUD-56`)
- [ ] T12: Crear migración Alembic `20261223_01` (incl. `home_address <= 500`, `patient_clinical_timeline_check1`/backfill, triggers/FKs desarrollo y tamizajes, `O4`), proyectar desarrollo/tamizajes en `timeline_cases.py` y cambiar defaults `include_confidential=False` en DAOs (`AUD-46`, `AUD-56`)

### C03: Revisión de Seguridad LOPNNA, Documentos, Desarrollo/Adolescencia y Migración
- [ ] Suites focales, `test_*structure*.py` (`110/110`) y cadena Alembic lineal en verde; revisión del usuario completada

### Phase 4: Oráculos Independientes, PostgreSQL Vivo y Exportación Oficial de Contrato
- [ ] T13: Reemplazar oráculos circulares OMS/AAP 2017 por casos independientes, crear fixtures JSON dorados compartidos Python↔Rust para inmunizaciones y ampliar `test_immunizations.py` (`AUD-66`, `AUD-67`, `AUD-68`)
- [ ] T14: Corregir `test_vac_adult_patient_omits_guardian_snapshot` y tests de watermark/escalamiento LOPNNA, ejecutar `tests/test_pediatrics_ve_live_postgres.py`, regenerar `contracts/api-v1/` (`export_contracts.py --check`) y documentar `API_SYNC_SIGNING_KEY >= 32` (`AUD-64`, `AUD-69`, `AUD-70`)

### C04: Aceptación Final API y Entrega de Contrato `api-v1`
- [ ] Estructura, suites unitarias/oráculos, PostgreSQL vivo (o límite de entorno explícito) y `export_contracts.py --check` verificados; aceptación final del usuario para desbloquear cierre del plan espejo de escritorio

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Fuente oficial AAP 2017 (Tablas 4 y 5) transcrita con errores o sin trazabilidad | High | Descargar/verificar desde la publicación oficial *Pediatrics* 2017 (`doi:10.1542/peds.2017-1904`), actualizar `manifest.json` con SHA-256 y probar múltiples celdas de niños y niñas (edades 3–12 y 13–17) en `T13`. |
| Cambio de `bp_tables.json` o reglas de inmunización modifica evaluaciones previas al recomputar | Medium | No mutar mediciones ni dosis históricas; las evaluaciones son derivadas en lectura. Actualizar `reference_version` y documentar el cambio en `decisions.md`. |
| Entorno local sin PostgreSQL activo (`127.0.0.1:5432`) al ejecutar `T14` | High | Dejar `tests/test_pediatrics_ve_live_postgres.py` completo y ejecutable; si PG no está disponible, reportar explícitamente el límite sin simular éxito. |
| Regresión de compatibilidad en `sync_outbox` de escritorio por cambios en `O4` o `O5` | High | Mantener campos nuevos opcionales/retrocompatibles, respetar huellas de idempotencia legacy (`UpdatePrescriptionDraftPayload`) y coordinar exportación oficial `contracts/api-v1/`. |
| Fuente `cp1252` embebida en `clinical_document_renderer.py` sin glifos `≥/≤/→` | Medium | Sustituir por fuente TrueType Unicode verificada (p. ej. Liberation/DejaVu con licencia compatible) o normalización tipográfica segura documentada antes de emitir (`>=`, `<=`, `->` solo como último fallback si no se añade TTF). |

## Open Questions

- **`O1` (Curvas CDC 2–20 años):** ¿Implementar tablas oficiales **CDC 2–20 años** con SHA-256 (alineando percentiles de talla CDC 2000 como entrada de PA AAP 2017) **o** diferir formalmente CDC 2–20 años en `D54` manteniendo OMS 2006/2007 como único estándar (con nota clínica explícita en PA AAP 2017)? *(Recomendado: implementar CDC 2–20 años con SHA-256.)*
- **`O2` (Alcance real del submódulo `neonatology`):** ¿Dar comportamiento real a `neonatology` (gating/énfasis sobre curvas INTERGROWTH-21st Preterm, tamizajes neonatales `rop_screening`/`newborn_*` y vista neonatal) **o** mantener todo bajo `pediatrics` y retirar/deprecar `neonatology` del catálogo en `D54`? *(Recomendado: darle comportamiento real en analítica/UI neonatal.)*
- **`O3` (`parent_guidance` en Patient Hub — contradicción `D35` vs. `D46`):** ¿Bloquear `parent_guidance` (`GUI`) en `patient_document_grants` y Patient Hub igual que `VAC` y `CON` (alineando código con `D46`) **o** permitir concesión privada en Hub (actualizando `D46`)? *(Recomendado: bloquear `parent_guidance` en Hub para alinear con `D46` y `D35`.)*
- **`O4` (Tamizajes `PHQ-9A`/`EPDS`, `Denver II`/`PEDS` y `ASQ-3`):** Confirmar: (a) añadir flag de ideación autolesiva o permitir `risk_band = "high"/"refer"` en `PHQ-9A`/`EPDS` independientemente del puntaje total; (b) añadir `denver_ii`, `peds` y el control VPCD de `30 meses`; y (c) mantener `asq3` con puntaje global opcional o ampliar con 5 sub-puntajes (`0–60`). *(Recomendado: sí a (a) y (b), y 5 sub-puntajes opcionales en `asq3`.)*
- **`O5` (Política al escalar `UpdatePatientEncounter` `is_adolescent_confidential: false → true` con hijos vinculados):** ¿Rechazar con `409 INVALID_STATE_TRANSITION` mientras existan hijos no confidenciales vinculados **o** cascadear automáticamente notas/evaluaciones y rechazar solo ante hijos no confidenciales incompatibles (`VAC`, `parent_guidance`, `billing`, mediciones)? *(Recomendado: rechazar con `409 INVALID_STATE_TRANSITION` listando los tipos vinculados para mantener invariante explícita sin mutaciones ocultas.)*
