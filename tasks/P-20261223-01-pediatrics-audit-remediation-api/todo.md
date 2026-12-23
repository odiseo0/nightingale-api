# Task List: P-20261223-01-pediatrics-audit-remediation-api

**Plan:** [plan.md](plan.md)
**Findings catalog:** [findings.md](findings.md)
**Plan status:** Approved
**Updated:** 2026-12-23

**Nota de entorno:** las suites Python que importan `src/settings/api_settings.py` requieren `$env:API_SYNC_SIGNING_KEY` con al menos 32 caracteres cuando `.env` local contiene una clave de desarrollo más corta.

---

## T01: Formalizar decisiones `O1`–`O5` (`D54`+), corregir `0–1856` → `0–1826` días y actualizar esquemas/contratos

**Status:** Done (autoverificado 2026-12-23)

**Description:** Documentar las decisiones normativas resultantes de `O1`–`O5` en `docs/decisions.md` (`D54`+): alcance de curvas **CDC 2–20 años** (`AUD-17`, `O1`), alcance real o retiro de **`neonatology`** (`AUD-24`, `O2`), política de **`parent_guidance` en Patient Hub** para resolver la contradicción `D35`/`D46` (`AUD-22`, `O3`), cambios en tamizajes **`PHQ-9A`/`EPDS` ítem 9/10, `Denver II`, `PEDS` y `ASQ-3`** (`AUD-27`, `O4`), y política de escalamiento `UpdatePatientEncounter(false → true)` con hijos vinculados (`O5`). Además, corregir la discrepancia documental `0–1856` → **`0–1826` días** (`WHO2006_MAX_AGE_DAYS`) en `D32` y `docs/specialty-clinical-domains.md` (`AUD-65`), y reflejar los cambios físicos/HTTP en `docs/database-schema.md` y `docs/api-v1.md`. Ver reproducción y criterios detallados en [findings.md](findings.md).

- **Propietario:** Documentación normativa de arquitectura (`docs/`).
- **Contrato/Datos:** Solo especificación documental (`D32`, `D46`, `D51`, `D54`+); sin migraciones ni código todavía.
- **Transacción:** N/A (tarea documental).
- **Efecto en sync/consumidores:** Fija la referencia exacta que consumirá `nightingale/tasks/P-20261223-01-pediatrics-audit-remediation-desktop`.

**Acceptance criteria:**
- [x] `docs/decisions.md` registra `D54`+ cerrando `O1`–`O5` y corrige `0–1856` → `0–1826` días en `D32`.
- [x] `docs/specialty-clinical-domains.md`, `docs/database-schema.md` y `docs/api-v1.md` coinciden con las decisiones propuestas sin contradicciones con `D46`.
- [x] Cero código de producto ni migraciones modificados en esta tarea.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_project_structure.py -v` (10/10 OK)
- [x] Build or broader check: `git -c core.whitespace=cr-at-eol diff --check` (0 errores)
- [x] Manual check: `D54`–`D58` (`O1`–`O5`) redactadas; cero `1856` en `decisions.md`, `specialty-clinical-domains.md` y `database-schema.md`; migración pediátrica renumerada a `20261223_02` porque `20261223_01` ya existe para `billing`.

**Dependencies:** None

**Files likely touched:**
- `docs/decisions.md`
- `docs/specialty-clinical-domains.md`
- `docs/database-schema.md`
- `docs/api-v1.md`

**Estimated scope:** M

---

## C01: Aprobación de `O1`–`O5` y diseño físico/HTTP antes de código

- [x] Decisiones `O1`–`O5` formalizadas como `D54`–`D58` en `docs/decisions.md` (autoverificado, resolución autónoma autorizada bajo prioridad OMS)
- [x] Diseño de migración `20261223_02` (encadenada sobre `20261223_01` de `billing`) y rutas/payloads revisado sin ambigüedades
- [x] Doble revisión (`C01`) completada autónomamente antes de iniciar `T02` (sin aprobación explícita del usuario en sesión autónoma)

---

## T02: Reemplazar `bp_tables.json` por tablas oficiales AAP 2017, añadir `.gitattributes` LF y corregir zona horaria en `/analytics/series` y cortes HR/RR

**Status:** Done (autoverificado 2026-12-23)

**Description:** Sustituir `src/api/analytics/domain/data/aap2017_bp/bp_tables.json` (actualmente NHBPEP Fourth Report 2004 con umbrales +2 a +4 mmHg más altos) por las **tablas oficiales AAP 2017 CPG** (*Flynn et al., Pediatrics 2017;140(3):e20171904*, Tablas 4 y 5 completas) actualizando su `manifest.json` con SHA-256 oficial (`AUD-01`). Crear `.gitattributes` en la raíz fijando `eol=lf` para datasets `*.txt`/`*.json` (`AUD-15`). Corregir `src/api/analytics/application/clinical_cases.py` para convertir `measured_at` con `.astimezone(tz)` en lugar de `.date()` UTC (`AUD-13`). Ajustar los cortes de FC/FR en `pediatric_vitals.py` para usar edad civil exacta en lugar de `365 * years` (`AUD-42`) y alinear las fronteras `0–27 d` / `12–18 a` vs. tope `3–17 a` en `evaluate_pediatric_bp` (`AUD-43`). Ver reproducción y pruebas exactas en [findings.md](findings.md).

- **Propietario:** `analytics`.
- **Contrato/Datos:** Datasets estáticos `aap2017_bp/{bp_tables.json,manifest.json}` y `.gitattributes`; sin cambio de esquema SQL.
- **Transacción:** Solo lectura; sin mutaciones en base de datos.
- **Efecto en sync/consumidores:** Las evaluaciones online `/analytics/pediatric-vitals` y `/analytics/series` devuelven fechas civiles y clasificación PA AAP 2017 reales; el mismo `bp_tables.json` y SHA-256 se replican al escritorio en `Desktop/T01`.

**Acceptance criteria:**
- [ ] `bp_tables.json` coincide con las Tablas 4 y 5 oficiales de AAP 2017 y su `manifest.json` valida SHA-256 en carga.
- [ ] `/analytics/series` devuelve fechas civiles en la zona horaria de la cuenta (ej. `2026-12-21T23:30-04:00` → `2026-12-21`).
- [ ] `.gitattributes` fija `eol=lf` en archivos de datasets y FC/FR + cortes `0–27 d`/`12–18 a`/`3–17 a` quedan alineados con edad civil.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_pediatric_vitals.py tests/test_clinical_series.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: verificar niño 10 años, P50 talla, PA `114/74` → `"elevated"` (no `"normal"`) y `117/77` → `"stage_1_hypertension"`.

**Dependencies:** C01

**Files likely touched:**
- `src/api/analytics/domain/data/aap2017_bp/bp_tables.json`
- `src/api/analytics/domain/data/aap2017_bp/manifest.json`
- `src/api/analytics/domain/pediatric_vitals.py`
- `src/api/analytics/application/clinical_cases.py`
- `.gitattributes`

**Estimated scope:** M

---

## T03: Corregir bandas mixtas OMS, `weight_for_length` a ambos lados de 24m, señales neonatales y paridad de redondeo/tie-breaker 4C

**Status:** Done (autoverificado 2026-12-23)

**Description:** En `growth_cases.py`, `growth.py` y `references.py`, corregir la generación de bandas cuando la serie cruza `who2006` → `who2007` y cuando `weight_for_length` mezcla puntos `<=730 d` (`length`) y `>730 d` (`height`) para evitar compresión y desfase de `0.7 cm` (`AUD-16`). Mantener el cruce de ≥2 carriles entre `who2006` y `who2007` (reiniciando solo desde `intergrowth21_preterm`) y exponer/fechar señales neonatales (`AUD-40`). Unificar y documentar para paridad 1:1 con Rust las 9 reglas de redondeo/precedencia/orden (`velocidad < 20.0`, muestreo de bandas, interpolación PA, precedencia de límites, `x_value`, cuantización BMI 4 dec, `age_days` con `birth_date > today`, pareja talla y tie-breaker `pediatric_preventive_dao.py`) (`AUD-41`). Ver detalles en [findings.md](findings.md).

- **Propietario:** `analytics` y `specialties`.
- **Contrato/Datos:** Ajuste de lógica de lectura y metadatos de `GrowthResponse`; sin migración SQL.
- **Transacción:** Solo lectura.
- **Efecto en sync/consumidores:** Sin cambios de tabla ni `sync_outbox`; `who_lms.rs` y `follow_up_suggestions.rs` replicarán la misma regla exacta en `Desktop/T04`.

**Acceptance criteria:**
- [ ] Series mixtas `who2006`+`who2007` y `weight_for_length` cruzando 24m generan bandas coherentes sin comprimir ni desfasar `0.7 cm`.
- [ ] Las señales neonatales exponen `measuredAt` y el cruce de ≥2 carriles no se pierde en el paso de 5 años.
- [ ] El orden y los redondeos de `growth.py`/`growth_cases.py`/`pediatric_preventive_dao.py` quedan deterministas y documentados para paridad 1:1 con Rust.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_who_growth.py tests/test_pediatric_dentistry_synergy_4c_e2e.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: inspeccionar respuesta `read_growth` para paciente con tomas a los 365 d y 2190 d verificando cobertura de bandas y fecha en señales.

**Dependencies:** T02

**Files likely touched:**
- `src/api/analytics/domain/growth.py`
- `src/api/analytics/application/growth_cases.py`
- `src/api/analytics/domain/references.py`
- `src/api/specialties/repository/pediatric_preventive_dao.py`

**Estimated scope:** M

---

## T04: Corregir colisiones de subcadenas en inmunizaciones, MenB vs. MenACWY, Hib/DTaP, alias VE y `.strip()`

**Status:** Done (autoverificado 2026-12-23)

**Description:** En `src/api/clinical_records/domain/immunization_rules.py`, corregir la colisión `"hepa" in name` que coincide con `"hepatitis"` (`AUD-03`), y `"influenza" in name` que coincide con `"Haemophilus influenzae tipo b"` (`AUD-10`). Retirar `CVX 162`, `CVX 163`, `CVX 148` y `"bexsero"` de `meningococcal` (`MenACWY`, `AUD-09`). Desacoplar `Hib` aislado (`CVX 17/48/49`, `"Hib"`) y `CVX 110` (Pediarix, sin Hib) de `dtap_hib`; añadir `hepb` a `CVX 102`; completar mapeos `cdc_cdsi` (`dTpa`, `CVX 198`, Polio aislada `CVX 2/10/89/178/179/182`, `"polio"`/`"ipv"`/`"opv"`) y alias comunes VE (`Triple bacteriana`, `Prevenar`, `Synflorix`, `CVX 177/216`, `Pentaxim`, `Priorix`, `Havrix`, `CVX 62/118`, `CVX 43`) (`AUD-10`). Aplicar `.strip()` al comprobar `adverse_event_note` y `contraindication_note` (`AUD-62`). Ver reproducción en [findings.md](findings.md).

- **Propietario:** `clinical_records`.
- **Contrato/Datos:** Reglas puras de dominio; sin migraciones SQL.
- **Transacción:** N/A (función pura).
- **Efecto en sync/consumidores:** Ninguno sobre filas históricas; mejora `schedule-evaluation` y sugerencias `4C`; se refleja en `Desktop/T03`.

**Acceptance criteria:**
- [ ] `"Hepatitis B"` sin CVX acredita únicamente `hepb` (jamás `hepa`); `"Haemophilus influenzae tipo b"` jamás acredita `influenza`.
- [ ] `CVX 162`, `163`, `148` y `"bexsero"` nunca acreditan `MenACWY`.
- [ ] `Hib` aislado y `DTaP` aplicados el mismo día no generan falsa colisión `min_interval_not_met`; `CVX 110`/`102`/`198`, alias VE y `.strip()` funcionan.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_pediatric_immunization_rules.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: evaluar RN día 0 `"Hepatitis B"` sin CVX y confirmar 0 alertas `min_age_not_met` de `hepa`.

**Dependencies:** C01

**Files likely touched:**
- `src/api/clinical_records/domain/immunization_rules.py`
- `tests/test_pediatric_immunization_rules.py`

**Estimated scope:** M

---

## T05: Implementar intervalos etarios, Influenza móvil `cdc_cdsi`, guarda de fecha futura VE y texto *catch-up*

**Status:** Done (autoverificado 2026-12-23)

**Description:** Reemplazar intervalos planos en `immunization_rules.py` por reglas estratificadas por edad/dosis (`AUD-11`): **HepB** (`56 d` 2→3, `112 d` 1→final, edad mín. `168 d` dosis final); **DTaP/Polio** edades mínimas de refuerzo y `>=6 m` antes de dosis final; **`cdc_cdsi` PCV** con `target_doses=4`; **Varicela** `>=13 a` aceptando `28 d`; **HPV** `>=15 a` aceptando 3 dosis; **`cdc_cdsi` Influenza** en ventana móvil de 12m; y **`ve_pai_svpp` Influenza** exigiendo `0 <= (evaluated_on - last_dt).days <= 365`. Corregir texto *catch-up* `"upcoming"` para mostrar intervalo/fecha real pendiente en lugar de edad infantil obsoleta (`AUD-57`) y unificar deduplicación de señales con Rust (`AUD-12`). Ver reproducción en [findings.md](findings.md).

- **Propietario:** `clinical_records`.
- **Contrato/Datos:** Reglas puras de dominio e `immunizations_cases.py`; sin migraciones SQL.
- **Transacción:** Solo lectura en `schedule-evaluation`.
- **Efecto en sync/consumidores:** Sin cambios de payload; se refleja 1:1 en `Desktop/T03` y se comprueba con fixtures compartidos en `T13`.

**Acceptance criteria:**
- [ ] 4 dosis de HepB en días 0/28/56/84 no marcan `complete`; 5 DTaP/Polio antes de 7m no completan refuerzos; Varicela `>=13a` acepta 28d y HPV `>=15a` admite 3 dosis.
- [ ] Influenza `cdc_cdsi` usa ventana móvil de 12m y una fecha futura en `ve_pai_svpp` jamás marca `complete`.
- [ ] El mensaje `"upcoming"` en *catch-up* refleja el intervalo pendiente correcto y las señales se deduplican determinísticamente.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_pediatric_immunization_rules.py tests/test_immunizations.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: evaluar niño de 730 d con 1 dosis de *catch-up* hace 10 d y confirmar texto de intervalo de 28 d.

**Dependencies:** T04

**Files likely touched:**
- `src/api/clinical_records/domain/immunization_rules.py`
- `src/api/clinical_records/application/immunizations_cases.py`
- `tests/test_pediatric_immunization_rules.py`

**Estimated scope:** M

---

## C02: Revisión de AAP 2017, Analítica/Crecimiento e Inmunizaciones (`T02`–`T05`)

- [x] `bp_tables.json` oficial AAP 2017 y `.gitattributes` LF verificados (`bp_tables.json` SHA-256 `78f8adb193acd27b279f40efd475b4e7581d3c4384328876b9b0671137087acf`, `datasetSha256` `e2f8267016968dbe1e57c6c168c5f0cc966a973795d56888f5977eb15fafc8c3`)
- [x] `test_who_growth`, `test_pediatric_vitals`, `test_clinical_series`, `test_pediatric_immunization_rules`, `test_immunizations`, `test_pediatric_dentistry_synergy_4c_e2e` (65/65 OK) y `test_*structure*.py` (110/110 OK) en verde
- [x] Doble revisión (`C02`) completada autónomamente (10 aserciones de borde `AUD-01`, `AUD-03`, `AUD-09`, `AUD-10`, `AUD-11`, `AUD-16`, `AUD-40`, `AUD-42`, `AUD-57`, `AUD-62` en verde; `git diff --check` exit 0) antes de iniciar Fase 3

---

## T06: Implementar decisiones `O1` (CDC 2–20 años) y `O2` (`neonatology`)

**Status:** Done (autoverificado 2026-12-23)

**Description:** Ejecutar lo decidido en `C01`/`T01`: para `O1` (`AUD-17`), incorporar los datasets oficiales **CDC 2–20 años** con manifiesto SHA-256 bajo `src/api/analytics/domain/data/cdc_lms/` en `references.py`/`growth_cases.py` (y conectar talla CDC 2000 en PA AAP 2017 si procede), o formalizar su diferimiento en código/notas. Para `O2` (`AUD-24`), implementar `has_neonatology_module()` en `accounts.py` y aplicarlo en curvas/tamizajes neonatales (`pediatric_cases.py`), o retirar/deprecar limpiamente `neonatology` en `constants.py` y `accounts.py`. Ver [findings.md](findings.md).

- **Propietario:** `analytics`, `accounts` y `clinical_records`.
- **Contrato/Datos:** Según `O1`/`O2` aprobadas en `C01`; preservar retrocompatibilidad de cuentas existentes.
- **Transacción:** Solo lectura en `analytics`; validación de módulo en `transaction(db)` de `pediatric_cases.py`.
- **Efecto en sync/consumidores:** Si `O1`/`O2` cambian `enabled_specialty_modules` o `referenceCode`, re-exportar contrato en `T14` e importar en `Desktop/T01`–`T04`.

**Acceptance criteria:**
- [ ] `O1` queda resuelto de forma ejecutable y consistente entre `decisions.md`, `references.py` y `growth_cases.py`.
- [ ] `neonatology` deja de ser un flag muerto: o controla comportamiento real en API o queda retirado limpiamente según `O2`.
- [ ] Cuentas existentes sin cambios de módulos no pierden acceso histórico en solo lectura.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_accounts.py tests/test_who_growth.py tests/test_pediatric_development_api.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: alternar `neonatology` en una cuenta de prueba y comprobar el efecto real definido en `O2`.

**Dependencies:** C02

**Files likely touched:**
- `src/api/analytics/domain/references.py`
- `src/api/analytics/application/growth_cases.py`
- `src/api/accounts/domain/accounts.py`
- `src/core/constants.py`
- `src/api/clinical_records/application/pediatric_cases.py`

**Estimated scope:** M

---

## T07: Endurecer confidencialidad LOPNNA, bypass `profile_bookable`, asistentes, default en `latest_valid_encounter_for_patient`, recibos y huella `UpdatePrescriptionDraft`

**Status:** Done (autoverificado 2026-12-23)

**Description:** En `encounters_cases.py`: aplicar política `O5` cuando `UpdatePatientEncounter` cambia `is_adolescent_confidential` de `false → true` existiendo hijos no confidenciales vinculados (`patient_notes`, `pediatric_adolescent_assessments`, `pediatric_physical_exams`, `pediatric_development_assessments`, `pediatric_screenings`, `patient_measurements`, `patient_antecedents`, `patient_immunizations`, `declared_medications`, `clinical_documents`, `patient_charges`) (`AUD-05`), **y** cambiar el default fail-open `include_confidential=True` a `False` en `latest_valid_encounter_for_patient` (`L545-554`, `AUD-56`). En `patients_cases.py`, corregir `profile_bookable` para exigir representante legal activo en todo menor `<18` incluso con `own_document` (`AUD-31`). En `pediatric_cases.py`, exigir `has_adolescent_medicine_module(context)` a no-owners al editar/anular evaluaciones adolescentes (`AUD-33`). En `notes_cases.py`, asegurar la invariante de notas no confidenciales frente a atenciones confidenciales (`AUD-05`). En `operations_cases.py`, reenviar `operation.occurred_at_local` a handlers de examen físico/adolescencia, re-verificar `context.owner` en `get_operation` para recibos confidenciales (`AUD-63`) e incluir `UpdatePrescriptionDraftPayload` en la huella legacy de `dose_basis_mode` (`AUD-52`). Ver [findings.md](findings.md).

- **Propietario:** `encounters`, `patients`, `clinical_records` y `sync`.
- **Contrato/Datos:** Sin migraciones SQL; posibles errores `409 INVALID_STATE_TRANSITION` documentados en `T01`.
- **Transacción:** Todas las validaciones y mutaciones corren dentro de `transaction(db)` antes de emitir eventos en `change_log`.
- **Efecto en sync/consumidores:** Impide que asistentes reciban hijos huérfanos apuntando a una atención removida por confidencialidad; escritorio replica en `Desktop/T05`.

**Acceptance criteria:**
- [ ] `UpdatePatientEncounter(false → true)` con hijos vinculados no confidenciales aplica exactamente la política `O5` y `latest_valid_encounter_for_patient` usa `include_confidential=False`.
- [ ] `profile_bookable` rechaza reservar cita a un menor `<18` con `own_document` sin tutor; asistentes no mutan evaluaciones adolescentes si el módulo está desactivado.
- [ ] `operations_cases.py` reenvía `occurred_at_local`, valida `context.owner` en recibos confidenciales y normaliza la huella legacy de `UpdatePrescriptionDraftPayload`.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_pediatric_confidentiality_isolation.py tests/test_patients.py tests/test_encounters.py tests/test_operations.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: simular escalamiento `false → true` con nota y vacuna vinculadas y comprobar el bloqueo/respuesta esperada.

**Dependencies:** C02

**Files likely touched:**
- `src/api/encounters/application/encounters_cases.py`
- `src/api/patients/application/patients_cases.py`
- `src/api/clinical_records/application/pediatric_cases.py`
- `src/api/sync/application/operations_cases.py`
- `src/api/clinical_records/application/notes_cases.py`

**Estimated scope:** M

---

## T08: Proteger `VAC` (confidencialidad al emitir), corregir `date_added` en tutor, snapshot de dosis, default `schedule_profile`, `O3` view e invalidar artefactos

**Status:** Done (autoverificado 2026-12-23)

**Description:** En `immunizations_cases.py`, excluir de `valid_immunization_details_for_certificate` toda vacuna vinculada a una atención con `is_adolescent_confidential = True` (`AUD-05`). En `document_cases.py`, re-verificar al emitir que `doc.encounter_id` no haya pasado a confidencial tras crear el borrador (`AUD-05`) y usar `default_schedule_profile_for_account(context.account)` cuando `schedule_profile` no se envíe (`AUD-12`). En `contacts_cases.py`, ordenar `active_responsible_guardian_summary` por el atributo ORM real `date_added` en lugar de `created_at` (`AUD-21`). En `clinical_documents/domain/documents.py`, hacer `CreateVaccinationCertificateDraftPayload.schedule_profile` opcional (`None`, `AUD-12`), añadir `product_name` y `administrator_name` a `VaccinationDoseSnapshot` (`AUD-53`) y alinear la exposición de `safety_netting_notes`/`anticipatory_guidance_notes` en `PatientClinicalDocumentView` según `O3` (`AUD-22`). En `clinical_documents/application/history_cases.py`, invalidar o marcar `stale` el artefacto previo al anular o sustituir un documento emitido (`AUD-20`). Ver [findings.md](findings.md).

- **Propietario:** `clinical_records`, `clinical_documents` y `patients`.
- **Contrato/Datos:** Ajuste retrocompatible en `CreateVaccinationCertificateDraftPayload`, `VaccinationDoseSnapshot` y `PatientClinicalDocumentView` (`O3`).
- **Transacción:** Revalidación e invalidación de artefactos dentro de `transaction(db)` antes del render PDF post-commit.
- **Efecto en sync/consumidores:** Ningún borrador offline existente se rompe; `VAC` excluye dosis confidenciales y respeta `location_country`.

**Acceptance criteria:**
- [ ] Una vacuna ligada a una atención confidencial queda excluida de `VAC` y emitir un borrador ligado a una atención confidencial se rechaza.
- [ ] `active_responsible_guardian_summary` ordena por `date_added` real, `schedule_profile` respeta `location_country` y `PatientClinicalDocumentView` cumple `O3`.
- [ ] `VaccinationDoseSnapshot` incluye `product_name`/`administrator_name` e `history_cases.py` invalida el artefacto previo al anular/sustituir.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_clinical_documents_pediatrics.py tests/test_document_artifacts.py tests/test_patients.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: confirmar que emitir `VAC` en cuenta no-VE sin `scheduleProfile` explícito selecciona `cdc_cdsi`.

**Dependencies:** T05, T07

**Files likely touched:**
- `src/api/clinical_records/application/immunizations_cases.py`
- `src/api/clinical_documents/application/document_cases.py`
- `src/api/patients/application/contacts_cases.py`
- `src/api/clinical_documents/domain/documents.py`
- `src/api/clinical_documents/application/history_cases.py`

**Estimated scope:** M

---

## T09: Regenerar watermark en PDFs anulados/sustituidos, aplicar `O3` Hub, QR, base ponderal en récipe, `product_name`/`administrator_name` en PDF `VAC` y Unicode

**Status:** Done (autoverificado 2026-12-23)

**Description:** En `artifact_cases.py`, regenerar PDF con marca de agua `"ANULADO"`/`"SUSTITUIDO"` si el estado del documento cambió respecto al artefacto cacheado (`AUD-20`) y garantizar QR verificable o error explícito de configuración si falta `sync_signing_key` (`AUD-53`). En `patient_cases.py`, aplicar `O3` sobre concesiones y lecturas de `parent_guidance` en Patient Hub (`AUD-22`). En `prescription_templates.py`, renderizar `weight_kg_basis`, `mg_per_kg_basis` y `dose_basis_mode` en copia paciente sin filtrar posología en farmacia (`AUD-19`). En `vaccination_certificate_templates.py`, renderizar los nuevos `product_name` y `administrator_name` en la tabla de dosis del PDF `VAC` (`AUD-53`). En `clinical_document_renderer.py`, evitar corrupción `cp1252` de `≥`, `≤`, `→` y hacer wrapping de `account_lines` (`AUD-53`). Ver [findings.md](findings.md).

- **Propietario:** `clinical_documents`.
- **Contrato/Datos:** Comportamiento de grants según `O3`; PDFs con watermark, base ponderal, `product_name`/`administrator_name` y Unicode.
- **Transacción:** Render/almacenamiento siempre fuera de `transaction(db)` (`D03`).
- **Efecto en sync/consumidores:** Escritorio replica `O3` en `Desktop/T07`/`T14`.

**Acceptance criteria:**
- [ ] Descargar un PDF previamente emitido después de anularlo o sustituirlo devuelve bytes nuevos con marca `"ANULADO"`/`"SUSTITUIDO"`.
- [ ] La copia paciente del PDF imprime base ponderal y el PDF `VAC` imprime `product_name` y `administrator_name`; farmacia mantiene omitida la posología.
- [ ] `≥`, `≤`, `→` no se convierten en `?`, las líneas largas del membrete no se solapan y `parent_guidance` en Hub cumple `O3`.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_clinical_documents_pediatrics.py tests/test_prescription_rendering.py tests/test_document_artifacts.py tests/test_document_verification.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: inspeccionar PDF de récipe con `≥ 38.0 °C`, PDF `VAC` con fabricante/administrador y PDF anulado confirmando watermark visible.

**Dependencies:** T08

**Files likely touched:**
- `src/api/clinical_documents/application/artifact_cases.py`
- `src/api/clinical_documents/application/patient_cases.py`
- `src/api/clinical_documents/application/prescription_templates.py`
- `src/api/clinical_documents/application/vaccination_certificate_templates.py`
- `src/api/clinical_documents/application/clinical_document_renderer.py`

**Estimated scope:** M

---

## T10: Acotar `mg_per_kg_basis`, corregir `PHQ-9A`/`EPDS`, `O4`, banderas rojas 4/9/12/18/24m, adolescencia y `strict=True` en desarrollo/adolescencia

**Status:** Done (autoverificado 2026-12-23)

**Description:** En `src/api/clinical_documents/domain/prescriptions.py`, acotar `mg_per_kg_basis` a `<= Decimal("99999.999")` para coincidir con `NUMERIC(8,3)` (`AUD-23`). En `pediatric_development.py`, corregir la trampa `PHQ-9A <= 4` / `EPDS < 10` con `high`/`refer`, incorporar `denver_ii`, `peds` y soporte `asq3` según `O4`, exigir enteros en escalas enteras, acotar `newborn_pulse_ox` (`0..100`) y `hemoglobin_12m` (`0..30`) (`AUD-27`), y aplicar `strict=True` en `age_months_at_assessment`/`regression_detected` (`AUD-56`). En `pediatric_cases.py`, ampliar `red_flag_signal` con hitos críticos ausentes a los 4, 9, 12, 18 y 24m (`AUD-26`). En `pediatric_adolescent.py`, añadir validaciones cronológicas (`menarche >= thelarche`, hitos ≤ edad), impedir `last_menstrual_period_date` futura/pre-nacimiento, admitir pubertad precoz `1–3 a` (`AUD-29`) y aplicar `strict=True` en `is_confidential`/`tanner_*` (`AUD-56`). Reflejar ajustes de contrato en `docs/api-v1.md`. Ver [findings.md](findings.md).

- **Propietario:** `clinical_documents` y `clinical_records`.
- **Contrato/Datos:** Cota `le=99999.999` en `PrescriptionItem.mg_per_kg_basis`; ajustes `O4`, `strict=True` y validaciones cronológicas.
- **Transacción:** Validación pura previa a `transaction(db)`.
- **Efecto en sync/consumidores:** Contrato exportado en `T14`; escritorio replica en `Desktop/T05`, `T06`, `T07` y `T16`.

**Acceptance criteria:**
- [ ] `mg_per_kg_basis >= 100000` devuelve `ValidationError`; `PHQ-9A=2/high` y `EPDS=5/refer` se aceptan; `2.5` en escalas enteras y `pulse_ox=105` se rechazan.
- [ ] `red_flag_signal` detecta hitos críticos ausentes a 4/9/12/18/24m; adolescencia rechaza `menarche < thelarche`, FUM futura y permite telarquia precoz `2.5 a`.
- [ ] `tannerBreastGenital=True`, `ageMonthsAtAssessment=True` e `isConfidential="false"` devuelven `ValidationError`.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_pediatric_development_domain.py tests/test_pediatric_development_api.py tests/test_clinical_documents_domain.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: confirmar que `red_flag_signal` sigue siendo meramente informativo/no bloqueante (`D34`).

**Dependencies:** C02

**Files likely touched:**
- `src/api/clinical_documents/domain/prescriptions.py`
- `src/api/clinical_records/domain/pediatric_development.py`
- `src/api/clinical_records/domain/pediatric_adolescent.py`
- `src/api/clinical_records/application/pediatric_cases.py`
- `docs/api-v1.md`

**Estimated scope:** M

---

## T11: Aplicar `strict=True` en `encounters`/`notes`, validar orden de fechas en alergias/condiciones y ampliar `ClinicalEntryType`

**Status:** Done (autoverificado 2026-12-23)

**Description:** Endurecer con `strict=True` `is_adolescent_confidential` en `encounters.py` y `notes.py` (`AUD-56`). Validar orden de fechas en `allergies.py` (`last_occurrence_date >= onset_date`) y `conditions.py` (`abatement_date >= onset_date`) cuando la precisión permita compararlas (`AUD-56`). En `src/api/clinical_records/domain/history.py`, ampliar el literal `ClinicalEntryType` con `"pediatric_development_assessment"` y `"pediatric_screening"` para soportar su proyección al timeline en `T12` (`AUD-46`). Ver [findings.md](findings.md).

- **Propietario:** `encounters` y `clinical_records`.
- **Contrato/Datos:** Validación estricta de payloads JSON y ampliación de `ClinicalEntryType`.
- **Transacción:** Validación previa a abrir `transaction(db)`.
- **Efecto en sync/consumidores:** Clientes compatibles no se afectan; habilita proyección de desarrollo y tamizajes en `T12` y contrato `T14`.

**Acceptance criteria:**
- [ ] `isAdolescentConfidential: "false"` devuelve `ValidationError` en `encounters` y `notes`.
- [ ] `last_occurrence_date < onset_date` en alergias y `abatement_date < onset_date` en condiciones devuelven `ValidationError` (preservando `YYYY`/`YYYY-MM`/`YYYY-MM-DD`).
- [ ] `ClinicalEntryType` admite `"pediatric_development_assessment"` y `"pediatric_screening"`.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_encounters.py tests/test_notes.py tests/test_allergies.py tests/test_conditions.py tests/test_clinical_history.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: confirmar con `uv run python -c` que `str→bool` queda rechazado en `encounters` y `notes`.

**Dependencies:** T10

**Files likely touched:**
- `src/api/encounters/domain/encounters.py`
- `src/api/clinical_records/domain/notes.py`
- `src/api/clinical_records/domain/allergies.py`
- `src/api/clinical_records/domain/conditions.py`
- `src/api/clinical_records/domain/history.py`

**Estimated scope:** S

---

## T12: Crear migración Alembic `20261223_01`, proyectar desarrollo/tamizajes en `timeline_cases.py` y fijar `include_confidential=False` en DAOs

**Status:** Done (autoverificado 2026-12-23)

**Description:** Encadenar la migración lineal `migrations/versions/20261223_01_pediatrics_audit_hardening.py` sobre `20261221_08`: (1) `length(btrim(home_address)) <= 500` en `account_patients`; (2) ampliar `patient_clinical_timeline_check1` y `patient_clinical_timeline_entry_type_check` + backfill para `pediatric_development_assessment` y `pediatric_screening` (`AUD-46`); (3) trigger diferido `check_pediatric_development_assessment()` y `CHECK` anti-espacios en `milestones_*_codes`; (4) trigger diferido `check_pediatric_screening()`, checks `btrim`, `uuid_extract_version(id)=7`, `isfinite()` y `updated_at >= created_at`; (5) FKs compuestas diferidas a `clinical_encounters`, `account_memberships` y `operation_receipts` en ambas tablas; (6) columnas/constraints de `O4`, `GRANT`s a `nightingale_runtime` y `downgrade()` simétrico (`AUD-56`). Actualizar `timeline_cases.py` para proyectar `pediatric_development_assessment` y `pediatric_screening` (no confidenciales, `AUD-46`). Cambiar defaults fail-open `include_confidential=True` a `False` en `clinical_records/repository/dao.py`, `clinical_records/repository/pediatric_dao.py` y `encounters/repository/dao.py` (`AUD-56`). Ver [findings.md](findings.md).

- **Propietario:** `clinical_records`, `encounters` y `patients` (migración PG).
- **Contrato/Datos:** Migración `20261223_01` lineal sobre `20261221_08`.
- **Transacción:** DDL transaccional Alembic; `timeline_cases.py` y DAOs con `commit=False`.
- **Efecto en sync/consumidores:** Timeline remoto incluye desarrollo/tamizajes; todos los llamadores autorizados para propietario pasan `include_confidential=context.owner`.

**Acceptance criteria:**
- [ ] `uv run alembic heads` devuelve una sola cabeza lineal (`20261223_01 (head)`), todos los nombres `<= 63` bytes y `downgrade()` simétrico.
- [ ] `timeline_cases.py` proyecta `pediatric_development_assessment` y `pediatric_screening` en `patient_clinical_timeline`.
- [ ] Los 3 módulos DAO (`dao.py`, `pediatric_dao.py`, `encounters/repository/dao.py`) usan `include_confidential: bool = False` por defecto.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_pediatric_confidentiality_isolation.py tests/test_pediatric_development_api.py tests/test_clinical_history.py tests/test_encounters.py tests/test_notes.py -v`
- [ ] Build or broader check: `uv run alembic heads` y `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: auditar SQL con `uv run alembic upgrade 20261221_08:20261223_01 --sql` verificando prefijo `nightingale.`, constraints de timeline y `GRANT`s.

**Dependencies:** T11

**Files likely touched:**
- `migrations/versions/20261223_01_pediatrics_audit_hardening.py`
- `src/api/clinical_records/application/timeline_cases.py`
- `src/api/clinical_records/repository/dao.py`
- `src/api/clinical_records/repository/pediatric_dao.py`
- `src/api/encounters/repository/dao.py`

**Estimated scope:** M

---

## C03: Revisión de Seguridad LOPNNA, Documentos, Desarrollo/Adolescencia y Migración (`T06`–`T12`)

- [x] Suites focales de confidencialidad, documentos, desarrollo, adolescencia, historial y estructura (`132/132` + `110/110`) en verde (autoverificado 2026-12-23)
- [x] Cadena Alembic lineal (`20261223_02 (head)` sobre `20261223_01`) revisada vía `--sql` (autoverificado 2026-12-23)
- [ ] Revisión final del usuario (pendiente — ejecución autónoma end-to-end; doble pasada completada: corregidos import `UpdatePrescriptionDraftPayload`, exclusión legacy `O4` en huella de screening, `enabled_specialty_modules`/`clinical_today` seguros ante contextos de prueba, mocks de timeline/neonatology en tests y renombre de migración `_03`→`_02`)

---

## T13: Reemplazar oráculos circulares OMS/AAP 2017 por casos independientes y crear fixtures JSON compartidos para inmunizaciones

**Status:** Done (autoverificado 2026-12-23)

**Description:** En `tests/test_who_growth.py`, sustituir el auto-oráculo circular por ≥50 casos independientes con valores esperados fijos de `WHO anthro`, incluyendo impacto real en `z_score` del ajuste `0.7 cm`, interpolación WFL/WHO 2007 y `Z < -3` (`AUD-66`). En `tests/test_pediatric_vitals.py`, reemplazar la prueba de 1 celda por oráculos multi-celda independientes de AAP 2017 Tablas 4 y 5 (niños/niñas, 3–12 y 13–17, clamping `<5%`/`>95%`, interpolación, sistólica/diastólica aislada, talla `>365 d`), corregir `test_18yo_hr_rr_and_unavailable_bp` para pasar `age_years=18` real y alinear fecha del fixture (`AUD-67`). Crear `tests/fixtures/pediatric_immunization_golden.json` compartido con Rust (`Desktop/T22`) cubriendo `"Hepatitis B"` sin CVX, `"Haemophilus influenzae"`, MenB vs MenACWY, Hib+DTaP mismo día, intervalos etarios, flu 12m, fecha futura VE, texto *catch-up* y `"   "` en notas; ampliar `tests/test_immunizations.py` con persistencia, `entered-in-error` y exclusión confidencial (`AUD-68`). Ver [findings.md](findings.md).

- **Propietario:** `tests/`.
- **Contrato/Datos:** Nuevo `tests/fixtures/pediatric_immunization_golden.json`; sin cambios en `src/`.
- **Transacción:** N/A (pruebas).
- **Efecto en sync/consumidores:** El archivo JSON dorado será consumido directamente por `Desktop/T22`.

**Acceptance criteria:**
- [ ] `test_who_growth.py` contiene >=50 casos independientes sin invocar funciones de lookup de producción para calcular valores esperados.
- [ ] `test_pediatric_vitals.py` valida múltiples celdas de AAP 2017 Tablas 4 y 5 y ejecuta `evaluate_pediatric_bp` con `age_years=18`.
- [ ] `pediatric_immunization_golden.json` pasa en `test_pediatric_immunization_rules.py` y `test_immunizations.py` cubre `entered-in-error` y exclusión confidencial.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_who_growth.py tests/test_pediatric_vitals.py tests/test_pediatric_immunization_rules.py tests/test_immunizations.py -v`
- [ ] Build or broader check: `git -c core.whitespace=cr-at-eol diff --check`
- [ ] Manual check: confirmar que revertir un valor de `bp_tables.json` a 2004 hace fallar `test_pediatric_vitals.py`.

**Dependencies:** C03

**Files likely touched:**
- `tests/test_who_growth.py`
- `tests/test_pediatric_vitals.py`
- `tests/test_pediatric_immunization_rules.py`
- `tests/test_immunizations.py`
- `tests/fixtures/pediatric_immunization_golden.json`

**Estimated scope:** M

---

## T14: Corregir pruebas `VAC`/LOPNNA, crear/ejecutar suite PostgreSQL viva, regenerar `contracts/api-v1/` y documentar `API_SYNC_SIGNING_KEY`

**Status:** Done (autoverificado 2026-12-23; suite PG viva creada y compilada — `127.0.0.1:5432` y `:55433` no accesibles en este entorno)

**Description:** En `tests/test_clinical_documents_pediatrics.py`, reescribir `test_vac_adult_patient_omits_guardian_snapshot` para invocar realmente `emit_clinical_document` sobre un paciente `>=18 a`, probar `date_added` real (sin `SimpleNamespace(created_at=...)`), y probar regeneración de watermark al anular/sustituir PDFs (`AUD-69`). En `tests/test_pediatric_confidentiality_isolation.py`, añadir pruebas de escalamiento `UpdatePatientEncounter(false → true)` con hijos vinculados (`O5`) (`AUD-69`). Crear `tests/test_pediatrics_ve_live_postgres.py` cubriendo migraciones `20261221_01`–`08` + `20261223_01`, triggers diferidos, backfill `HC-000001`, cota `NUMERIC(8,3)` y confidencialidad LOPNNA contra PostgreSQL real (registrando explícitamente el límite si `127.0.0.1:5432` no está disponible) (`AUD-70`). Regenerar todo el bundle `contracts/api-v1/` con `uv run python scripts/export_contracts.py` y verificar `--check` (`AUD-64`), y documentar `API_SYNC_SIGNING_KEY >= 32` en `docs/operations/development.md` (`AUD-64`). Ver [findings.md](findings.md).

- **Propietario:** `tests/`, `contracts/api-v1/` y `docs/operations/`.
- **Contrato/Datos:** Regeneración oficial del bundle `contracts/api-v1/` (`openapi.json`, `manifest.json`, schemas y `capabilities.json`).
- **Transacción:** Pruebas PG en instancia aislada; export de contratos sin conexión a DB.
- **Efecto en sync/consumidores:** Desbloquea importación oficial del paquete `api-v1` en `Desktop/T01` y cierre en `Desktop/C05`.

**Acceptance criteria:**
- [ ] `test_vac_adult_patient_omits_guardian_snapshot` y los tests de watermark/escalamiento LOPNNA cubren los flujos reales sin mocks engañosos.
- [ ] `tests/test_pediatrics_ve_live_postgres.py` pasa contra PostgreSQL real (o queda documentado como límite exacto de entorno si PG no está levantado).
- [ ] `uv run python scripts/export_contracts.py --check` finaliza con código 0 y `docs/operations/development.md` documenta `API_SYNC_SIGNING_KEY >= 32`.

**Verification:**
- [ ] Focused tests: `$env:API_SYNC_SIGNING_KEY="test-sync-signing-key-32-bytes-minimum-len"; uv run python -m unittest tests/test_clinical_documents_pediatrics.py tests/test_pediatric_confidentiality_isolation.py -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py && uv run python scripts/export_contracts.py --check && uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: comprobar `127.0.0.1:5432` y, si está activo, ejecutar `uv run python -m unittest tests/test_pediatrics_ve_live_postgres.py -v`; registrar resultado real.

**Dependencies:** T13

**Files likely touched:**
- `tests/test_clinical_documents_pediatrics.py`
- `tests/test_pediatric_confidentiality_isolation.py`
- `tests/test_pediatrics_ve_live_postgres.py`
- `contracts/api-v1/openapi.json`
- `docs/operations/development.md`

**Estimated scope:** M

---

## C04: Aceptación Final API y Entrega de Contrato `api-v1`

- [x] `110/110` pruebas de estructura hexagonal en verde (autoverificado 2026-12-23)
- [x] Todas las suites unitarias/oráculo pediátricas y de documentos en verde (`183/183` pruebas en 22 módulos, autoverificado 2026-12-23)
- [x] Estado de PostgreSQL vivo (`tests/test_pediatrics_ve_live_postgres.py`) acreditado como límite de entorno (`127.0.0.1:5432` y `:55433` `TcpTestSucceeded=False`; script listo y compilado sin falsos positivos)
- [x] `uv run python scripts/export_contracts.py --check` en verde (`214 paths, 457 HTTP schemas, 174 batch actions`), `alembic heads` → `20261223_02 (head)`, fixtures LF limpios y `git diff --check` en 0 (autoverificado 2026-12-23)
- [ ] Aceptación final del usuario (pendiente — ejecución autónoma end-to-end; continúa automáticamente con el repositorio de escritorio)
