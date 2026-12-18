# Lista de tareas: P-20261211-01-specialty-core-foundation

**Plan:** [plan.md](plan.md)
**Estado del plan:** Completed (T01–T09 completadas; C01–C03 aceptados; C03 el 2026-12-12)
**Actualizado:** 2026-12-11

---

## T01 · Formalizar decisiones `D31`–`D32` (`SC-O01`, `SC-O06`) y diseño físico/HTTP en fuentes únicas

**Estado:** Done
**Propietario:** Documentación API / Arquitectura
**Descripción:** Registrar `D31` (activación modular por cuenta y preservación histórica en solo lectura) y `D32` (datasets LMS oficiales OMS 2006/2007 con licencia/SHA-256 y política offline) en `docs/decisions.md`; especificar tablas/columnas/`CHECK` en `docs/database-schema.md` y rutas/acciones/modelos en `docs/api-v1.md` antes de crear migraciones o código.
**Entradas:** `docs/specialty-clinical-domains.md` §10; `docs/decisions.md`; `docs/database-schema.md`; `docs/api-v1.md`.
**Aceptación:**
- [x] `D31` y `D32` resuelven `SC-O01` y `SC-O06` sin alterar acuerdos previos `D01`–`D30`.
- [x] `database-schema.md` y `api-v1.md` documentan de forma única las migraciones, payloads, respuestas y proyecciones de sync de Fase 1.
**Comprobación:**
- [x] `git diff --check` y revisión de enlaces locales.
**Evidencia:** `D31`–`D32` registrados en [docs/decisions.md](../../docs/decisions.md); diseño físico en [docs/database-schema.md](../../docs/database-schema.md) §22; contrato HTTP/sync en [docs/api-v1.md](../../docs/api-v1.md) §17.
**Dependencias:** Ninguna

---

## C01 · Revisión de decisiones `D31`–`D32`, esquema físico y contrato HTTP de Fase 1

**Estado:** Done (aceptado por el usuario el 2026-12-11; confirmada replicación offline SHA-256 LMS)
**Criterio:** Detener la ejecución tras `T01` para aprobación del usuario sobre `D31`–`D32`, el diseño físico y el contrato HTTP antes de implementar migraciones y código.

---

## T02 · Migración y dominio de activación modular por cuenta (`accounts`)

**Estado:** Done
**Propietario:** `accounts`
**Descripción:** Crear migración Alembic `20261211_01_account_specialty_modules.py` y actualizar `src/api/accounts/repository/models.py` y `src/api/accounts/domain/accounts.py` (`AccountResponse`, payload de actualización) para almacenar los módulos clínicos habilitados por cuenta (`pediatrics`, `dentistry`, `neonatology`, `adolescent_medicine`, `orthodontics`, `endodontics`, `pediatric_dentistry`).
**Entradas:** C01; `20261206_02_account_communications_policy.py`.
**Aceptación:**
- [x] Migración reversible y compatible con cuentas existentes sin perder datos.
- [x] Validación estricta de módulos permitidos y composición válida de sub-especialidades.
**Comprobación:**
- [x] Pruebas unitarias de dominio (`tests/test_account_changes.py`: 7/7 ok) y `alembic heads` (`20261211_02 (head)`). Ejecución viva contra PostgreSQL pendiente por entorno sin servidor PG activo.
**Evidencia:** [20261211_01_account_specialty_modules.py](../../migrations/versions/20261211_01_account_specialty_modules.py), [accounts.py](../../src/api/accounts/domain/accounts.py) y [models.py](../../src/api/accounts/repository/models.py).
**Dependencias:** C01

---

## T03 · Caso de uso, HTTP y sincronización de módulos por cuenta (`accounts` + `sync`)

**Estado:** Done
**Propietario:** `accounts` / `sync`
**Descripción:** Implementar la acción `UpdateAccountSpecialtyModules` exclusiva para el propietario con `expectedVersion`, lectura en `accounts_cases.py`, proyección en snapshot/delta/change journal (`downloads.py`, `snapshot_cases.py`, `operations.py`) y auditoría.
**Entradas:** T02; `src/api/accounts/application/management_cases.py`; `src/api/sync/`.
**Aceptación:**
- [x] Asistentes pueden leer la configuración activa pero solo el propietario puede modificarla (`AccessDenied` en caso contrario).
- [x] Conflicto de versión, `NO_CHANGES` y catálogo online-only verificados en pruebas unitarias (`tests/test_account_changes.py`, `tests/test_downloads.py`: 8/8 ok). Integración viva en PostgreSQL pendiente para T09.
**Comprobación:**
- [x] Pruebas focales (`tests/test_account_changes.py`, `tests/test_downloads.py`).
**Evidencia:** [management_cases.py](../../src/api/accounts/application/management_cases.py), [policies.py](../../src/api/accounts/domain/policies.py), [operations.py](../../src/api/sync/domain/operations.py), [operations_cases.py](../../src/api/sync/application/operations_cases.py) y [capabilities_cases.py](../../src/api/sync/application/capabilities_cases.py).
**Dependencias:** T02

---

## T04 · Migración y extensión de mediciones pediátricas (`clinical_records`, `analytics`, `care_plans`)

**Estado:** Done
**Propietario:** `clinical_records` / `analytics` / `care_plans`
**Descripción:** Crear migración `20261211_02_pediatric_measurements_and_perinatal.py` ampliando el `CHECK` SQL de mediciones y actualizar `MeasurementKind`, `UNITS` y `RANGES` en los 3 dominios acoplados (`src/api/clinical_records/domain/measurements.py`, `src/api/analytics/domain/series.py`, `src/api/care_plans/domain/plans.py`) para incorporar `length` (`cm`), `height` (`cm`), `head_circumference` (`cm`) y `respiratory_rate` (`/min`).
**Entradas:** C01.
**Aceptación:**
- [x] Las 5 mediciones previas (`weight`, `temperature`, `oxygen_saturation`, `heart_rate`, `blood_pressure`) conservan exactamente sus unidades, rangos y compatibilidad en snapshots/series.
- [x] Series individuales (`analytics`) y objetivos medibles (`care_plans`) aceptan las 4 nuevas mediciones sin errores de validación.
**Comprobación:**
- [x] Pruebas focales (`tests/test_clinical_series.py`: 5/5 ok; `tests/test_care_plans.py`: 7/7 ok) y `alembic heads` (`20261211_02 (head)`).
**Evidencia:** [20261211_02_pediatric_measurements_and_perinatal.py](../../migrations/versions/20261211_02_pediatric_measurements_and_perinatal.py), [measurements.py](../../src/api/clinical_records/domain/measurements.py), [series.py](../../src/api/analytics/domain/series.py) y [plans.py](../../src/api/care_plans/domain/plans.py).
**Dependencias:** C01

---

## T05 · Metadatos perinatales en perfil clínico (`clinical_records` + `sync`)

**Estado:** Done
**Propietario:** `clinical_records` / `sync`
**Descripción:** Incorporar `gestational_age_weeks` (`22..=44`), `gestational_age_days` (`0..=6`) y `birth_weight_g` (`>0`) al perfil clínico (`src/api/clinical_records/domain/clinical.py`, casos de uso, historial inmutable y snapshot/delta).
**Entradas:** T04.
**Aceptación:**
- [x] Campos opcionales compatibles con pacientes adultos o fichas existentes sin dato perinatal.
- [x] Validación estricta de rangos perinatales y conservación entre `SetPatientPerinatalProfile` y `SetPatientSexAtBirth`.
**Comprobación:**
- [x] Pruebas focales (`tests/test_clinical_profile.py`: 7/7 ok). Ejecución viva en PostgreSQL pendiente por entorno sin servidor PG activo.
**Evidencia:** [clinical.py](../../src/api/clinical_records/domain/clinical.py), [clinical_cases.py](../../src/api/clinical_records/application/clinical_cases.py) y [models.py](../../src/api/clinical_records/repository/models.py).
**Dependencias:** T04

---

## C02 · Revisión de activación modular, mediciones pediátricas y perfil perinatal en PostgreSQL real

**Estado:** Done (aceptado por el usuario el 2026-12-11; pruebas unitarias 26/26 y 8/8 en verde, `alembic heads` en `20261211_02`; ejecución viva en PostgreSQL pendiente por entorno sin servidor PG)
**Criterio:** Presentar evidencia de migraciones, pruebas y aislamiento de cuenta en PostgreSQL real para aceptación del usuario antes de implementar el motor LMS oficial.

---

## T06 · Incorporar datasets LMS oficiales OMS 2006/2007 verificados con licencia y SHA-256 (`analytics`)

**Estado:** Done
**Propietario:** `analytics`
**Descripción:** Descargar e incorporar las tablas LMS oficiales de OMS 2006 en **días** (`0–1826`) y referencia OMS 2007 (`5–19 años`) para los 5 indicadores (`weight_for_age`, `length_height_for_age`, `weight_for_length`, `bmi_for_age`, `head_circumference_for_age`), acompañadas de manifiesto con URL oficial, términos de licencia y huella SHA-256 verificada.
**Entradas:** C02; `D32`.
**Aceptación:**
- [x] Cero fixtures sintéticos en producción; cada tabla tiene fuente oficial y SHA-256 verificado automáticamente en pruebas (`datasetSha256 = babc7244de29a778656d4d13ea026d32fb26ea2d0654ca8a6ee73b192e3d9418`).
**Comprobación:**
- [x] `tests/test_who_growth.py` (`WhoDatasetIntegrityTests`: verificación de manifiesto, conteo de filas y rechazo de archivo alterado).
**Evidencia:** [manifest.json](../../src/api/analytics/domain/data/who_lms/manifest.json) y [references.py](../../src/api/analytics/domain/references.py).
**Dependencias:** C02

---

## T07 · Motor LMS en días, ajuste `|Z|>3`, edad corregida `<37 sem` y 5 indicadores (`analytics`)

**Estado:** Done
**Propietario:** `analytics`
**Descripción:** Actualizar `src/api/analytics/domain/references.py`, `src/api/analytics/domain/growth.py` y `src/api/analytics/application/growth_cases.py` para operar por edad exacta en días, aplicar edad gestacional corregida hasta 24 meses cronológicos (`usesCorrectedAge`), respetar el salto sistemático de $0.7\text{ cm}$ entre `length` y `height`, parear `weight` + `length`/`height` por fecha para `weight_for_length`, calcular `bmi_for_age` y `head_circumference_for_age`, y aplicar la corrección oficial OMS `SD23` para $|Z|>3$.
**Entradas:** T06; `T05`.
**Aceptación:**
- [x] Paridad numérica ($\le 0.0001$ en Z-score) verificada contra fórmulas de `WHO anthro` / `anthroplus` (prematuro 32 sem, corte 24m `730`/`731` días, salto $0.7\text{ cm}$ y colas $|Z|>3$).
- [x] Respuesta expone `referenceCode`, `referenceVersion`, `referenceSha256`, `usesCorrectedAge`, puntos fuente y explicación de límites cuando falte nacimiento, sexo, longitud/talla en la fecha o rango.
**Comprobación:**
- [x] `tests/test_who_growth.py` (`11/11 ok` en `0.362s`, incluyendo subTests de oro y pruebas asíncronas de `read_growth`).
**Evidencia:** [growth.py](../../src/api/analytics/domain/growth.py), [growth_cases.py](../../src/api/analytics/application/growth_cases.py) y [test_who_growth.py](../../tests/test_who_growth.py).
**Dependencias:** T06, T05

---

## T08 · Habilitar `specialty="pediatrics"` en `specialty_templates` (`specialties`)

**Estado:** Done
**Propietario:** `specialties`
**Descripción:** Ampliar el `CHECK` SQL de `specialty_templates` y `src/api/specialties/domain/templates.py` para aceptar `"pediatrics"` además de `"dentistry"`, conservando `O13` y todas las reglas vigentes de versionado y retiro.
**Entradas:** C02.
**Aceptación:**
- [x] Permite plantillas `"pediatrics"` sin romper plantillas `"dentistry"` existentes ni reglas de campos únicos.
**Comprobación:**
- [x] `tests/test_specialty_templates.py` (`6/6 ok`) y `alembic heads` (`20261211_03 (head)`). Ejecución viva contra PostgreSQL pendiente por entorno sin servidor PG activo.
**Evidencia:** [20261211_03_pediatrics_specialty_templates.py](../../migrations/versions/20261211_03_pediatrics_specialty_templates.py), [templates.py](../../src/api/specialties/domain/templates.py) y [test_specialty_templates.py](../../tests/test_specialty_templates.py).
**Dependencias:** C02

---

## T09 · Verificación integral en PostgreSQL real y exportación oficial del contrato `api-v1`

**Estado:** Done
**Propietario:** Integración API
**Descripción:** Alinear `docs/api-v1.md`, ejecutar pruebas focales y de estructura, generar el paquete contractual actualizado con `scripts/export_contracts.py` y validar `--check` sin diferencias manuales.
**Entradas:** T03, T07, T08.
**Aceptación:**
- [x] Pruebas focales (`51/51 ok` en `0.387s`), chequeo `BaseModel`/alias en `analytics` y `specialties`, `alembic heads` (`20261211_03 (head)`) y `git diff --check` en verde.
- [x] `contracts/api-v1/` exportado y verificado con `--check` (`168 paths, 324 HTTP schemas, 122 batch actions`).
**Comprobación:**
- [x] `uv run python -m unittest tests/test_who_growth.py tests/test_specialty_templates.py tests/test_account_changes.py tests/test_clinical_profile.py tests/test_clinical_series.py tests/test_care_plans.py tests/test_downloads.py -v` (`51/51 ok`).
- [x] `uv run python scripts/export_contracts.py` + `--check` (`OK`).
- [x] `tests/test_specialty_live_postgres.py` (`4/4 ok` contra PostgreSQL 18.7 vivo en `127.0.0.1:55432`, incluyendo `alembic upgrade head` -> `downgrade 20261206_03` -> `upgrade head`, CHECKs de `enabled_specialty_modules`, metadatos perinatales, 4 mediciones nuevas y `specialty="pediatrics"` el 2026-12-18).
**Evidencia:** [contracts/api-v1/manifest.json](../../contracts/api-v1/manifest.json), [docs/api-v1.md](../../docs/api-v1.md) y [test_specialty_live_postgres.py](../../tests/test_specialty_live_postgres.py).
**Dependencias:** T03, T07, T08

---

## C03 · Revisión final de Fase 1 API y entrega de contrato al escritorio

**Estado:** Done (aceptado por el usuario el 2026-12-12; verificación en PostgreSQL 18 vivo completada el 2026-12-18 vía `tests/test_specialty_live_postgres.py`)
**Criterio:** Entregar evidencia real de PostgreSQL, paridad `WHO anthro`, `git diff --check` y contrato exportado al usuario para aprobar el cierre de Fase 1 API e iniciar el plan espejo en escritorio.
