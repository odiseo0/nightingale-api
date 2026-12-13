# P-20261211-01-specialty-core-foundation: Activación modular por cuenta, deuda C11/C12 y base LMS oficial (Fase 1)

**Estado:** Completed (T01–T09 completadas; C01–C03 aceptados por el usuario; C03 el 2026-12-12)
**Fecha:** 2026-12-11
**Actualizado:** 2026-12-11
**Lista y evidencia:** [todo.md](todo.md)

## Encargo y resultado

Implementar en `nightingale-api` la **Fase 1** definida en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§10.2) para habilitar la base común de módulos clínicos completos y resolver la deuda contractual `C11`/`C12` con el escritorio:

1. **Activación modular por cuenta (`SC-O01`):** permitir que cada cuenta habilite o deshabilite módulos base (`pediatrics`, `dentistry`) y sub-especialidades (`neonatology`, `adolescent_medicine`, `orthodontics`, `endodontics`, `pediatric_dentistry`), aislando la captura activa sin eliminar ni ocultar en solo lectura los registros históricos cuando un módulo se desactiva.
2. **Mediciones pediátricas y metadatos perinatales:** ampliar `MeasurementKind` con `length`, `height`, `head_circumference` y `respiratory_rate` (conservando compatibilidad con las 5 mediciones vigentes), e incorporar edad gestacional (`gestational_age_weeks`, `gestational_age_days`) y `birth_weight_g` en el perfil clínico para calcular edad gestacional corregida hasta los 24 meses.
3. **Motor LMS oficial OMS 2006/2007 en días (`SC-O06`):** reemplazar los 2 fixtures de `references.py` por tablas oficiales descargadas y verificadas con licencia y huella SHA-256, cálculo por edad exacta en días (`0–1856` y `5–19 años`), ajuste oficial OMS para colas extremas $|Z|>3$ (`SD23`), regla de salto $0.7\text{ cm}$ (`length` $\leftrightarrow$ `height`), 5 indicadores completos (incluyendo `head_circumference_for_age`) y paridad contra `WHO anthro`.
4. **Plantillas pediátricas (`specialties`):** ampliar `SpecialtyTemplateFields` y su `CHECK` SQL para admitir `specialty="pediatrics"` además de `"dentistry"`.
5. **Exportación oficial del contrato `api-v1`:** regenerar y validar `contracts/api-v1/` para consumo del plan espejo en escritorio ([P-20261211-01-desktop-specialty-foundation](file:///C:/Users/Pedro/Documents/GitHub/nightingale/tasks/P-20261211-01-desktop-specialty-foundation/plan.md)).

## Fuentes de verdad y precedencia

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (Fase 0 aprobada el `2026-12-11`: Playbook, `SC-O01`–`SC-O06`, Fase 1).
- [docs/patient-clinical-record.md](../../docs/patient-clinical-record.md), [docs/decisions.md](../../docs/decisions.md) (`D01`–`D30`), [docs/database-schema.md](../../docs/database-schema.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/contracts.md](../../docs/contracts.md) y [docs/architecture.md](../../docs/architecture.md).

## Radio de impacto verificado en código (CodeGraph)

- **`accounts` (`SC-O01`):** `Account` (`src/api/accounts/repository/models.py`), `AccountResponse` / `AccountPolicyPayload` (`src/api/accounts/domain/accounts.py`), `management_cases.py`, `accounts_cases.py`, `sync/domain/operations.py`, `sync/domain/downloads.py` y `sync/application/snapshot_cases.py`. Patrón de referencia: migración `20261206_02_account_communications_policy.py`.
- **`MeasurementKind` (3 dominios acoplados):** `src/api/clinical_records/domain/measurements.py`, `src/api/analytics/domain/series.py` y `src/api/care_plans/domain/plans.py` (más `UNITS`, `RANGES` y restricción `CHECK` SQL).
- **Perfil clínico (`perinatal`):** `ClinicalProfileResponse` (`src/api/clinical_records/domain/clinical.py`) y sus 8 llamadores en `clinical_cases.py`, `clinical_api.py`, `snapshot_cases.py` y `downloads.py`.
- **`analytics` (LMS y crecimiento):** `src/api/analytics/domain/references.py` (`Indicator`, `LmsRow`, `FIXTURE_LMS_ROWS`, `INDICATOR_RANGES`), `src/api/analytics/domain/growth.py` (`GrowthInput`, `z_score_from_lms`, `compute_growth`), `src/api/analytics/application/growth_cases.py` (`read_growth`) y `src/api/analytics/infrastructure/clinical_api.py`.
- **`specialties`:** `src/api/specialties/domain/templates.py` (`SpecialtyTemplateFields.specialty`, `SpecialtyTemplateResponse.specialty`) y `CHECK` SQL de `specialty_templates`.

## Orden y dependencias

Ejecución secuencial por checkpoints (`T01` $\rightarrow$ `C01` $\rightarrow$ `T02–T05` $\rightarrow$ `C02` $\rightarrow$ `T06–T09` $\rightarrow$ `C03`).

```text
T01 (D31–D32, database-schema.md y api-v1.md)
  └──► C01 (Revisión de decisiones y diseño físico/HTTP)
         ├──► T02 (Migración y dominio módulos por cuenta)
         │      └──► T03 (Caso de uso, HTTP y sync módulos por cuenta)
         └──► T04 (Migración y extensión MeasurementKind en 3 dominios)
                └──► T05 (Metadatos perinatales en perfil clínico y sync)
                       └──► C02 (Revisión modular, mediciones y perinatal en PostgreSQL real)
                              ├──► T06 (Datasets LMS oficiales OMS 2006/2007 con licencia y SHA-256)
                              │      └──► T07 (Motor LMS en días, |Z|>3, edad corregida, 5 indicadores y WHO anthro)
                              └──► T08 (specialty="pediatrics" en specialty_templates)
                                     └──► T09 (Pruebas integrales PostgreSQL real + export_contracts.py --check)
                                            └──► C03 (Revisión final Fase 1 API y entrega de contrato)
```

## Tareas y checkpoints

- [x] **T01 · Formalizar decisiones `D31`–`D32` (`SC-O01`, `SC-O06`) y diseño físico/HTTP en fuentes únicas** (`docs`, sin dependencia)
  - Propietario: `docs` (`decisions.md`, `database-schema.md`, `api-v1.md`).
  - Registrar `D31` (activación modular por cuenta y preservación histórica en solo lectura) y `D32` (tablas LMS oficiales OMS 2006/2007 con SHA-256 y regla de disponibilidad offline). Definir columnas, `CHECK` SQL, acciones batch, payloads y respuestas HTTP antes de crear migraciones.

### C01 · Revisión de decisiones `D31`–`D32`, esquema físico y contrato HTTP de Fase 1
- [x] Detenerse para aprobación del usuario sobre `D31`–`D32`, diseño físico y formas HTTP antes de tocar migraciones o código. *(Aceptado por el usuario el 2026-12-11; confirmada replicación offline SHA-256 LMS para `SC-O06`.)*

- [x] **T02 · Migración y dominio de activación modular por cuenta (`accounts`)** (`code`, depende de C01)
  - Migración Alembic `20261211_01_account_specialty_modules.py` + `models.py` + `domain/accounts.py` (módulos base `pediatrics`, `dentistry` y sub-módulos `neonatology`, `adolescent_medicine`, `orthodontics`, `endodontics`, `pediatric_dentistry`).
- [x] **T03 · Caso de uso, HTTP y sincronización de módulos por cuenta (`accounts` + `sync`)** (`code`, depende de T02)
  - Acción `UpdateAccountSpecialtyModules` exclusiva para propietario con `expectedVersion`, proyección en snapshot/delta/change journal y auditoría.
- [x] **T04 · Migración y extensión de mediciones pediátricas (`clinical_records`, `analytics`, `care_plans`)** (`code`, depende de C01)
  - Migración `20261211_02_pediatric_measurements_and_perinatal.py`; actualizados `MeasurementKind`, `UNITS`, `RANGES` y `CHECK` SQL en los 3 dominios (`length`, `height`, `head_circumference`, `respiratory_rate`), preservando compatibilidad total con las 5 mediciones previas.
- [x] **T05 · Metadatos perinatales en perfil clínico (`clinical_records` + `sync`)** (`code`, depende de T04)
  - Añadidos `gestational_age_weeks` (`22..=44`), `gestational_age_days` (`0..=6`) y `birth_weight_g` (`>0`) al perfil clínico, su historial inmutable y snapshot/delta mediante `SetPatientPerinatalProfile`.

### C02 · Revisión de activación modular, mediciones pediátricas y perfil perinatal en PostgreSQL real
- [x] Presentar evidencia de migraciones, pruebas unitarias y probes en PostgreSQL real aislado para revisión del usuario. *(Aceptado por el usuario el 2026-12-11 para continuar con T06–T09; la ejecución viva contra PostgreSQL queda pendiente por entorno sin servidor PG activo.)*

- [x] **T06 · Incorporar datasets LMS oficiales OMS 2006/2007 verificados con licencia y SHA-256 (`analytics`)** (`data` + `code`, depende de C02)
  - Descargar tablas oficiales OMS 2006 en **días** (`0–1826`) y referencia 2007 (`5–19 años`), registrar manifiesto versionado con URL oficial, licencia y huella SHA-256 verificable en carga y pruebas (`babc7244de29a778656d4d13ea026d32fb26ea2d0654ca8a6ee73b192e3d9418`).
- [x] **T07 · Motor LMS en días, ajuste `|Z|>3`, edad corregida `<37 sem` y 5 indicadores (`analytics`)** (`code`, depende de T06)
  - Añadir `head_circumference_for_age` a `Indicator`, cálculo por días exactos, `usesCorrectedAge` automático hasta 24 meses cronológicos (`<=730d`), regla de salto $0.7\text{ cm}$ entre `length` y `height`, pareo diario para `weight_for_length`, cálculo de `bmi_for_age`, ajuste OMS `SD23` para $|Z|>3$ y suite de paridad contra `WHO anthro`/`anthroplus` (`tests/test_who_growth.py`: 11/11 ok con subtests de oro $\le 0.0001$).
- [x] **T08 · Habilitar `specialty="pediatrics"` en `specialty_templates` (`specialties`)** (`code`, depende de C02)
  - Migración `20261211_03_pediatrics_specialty_templates.py` y actualización de `src/api/specialties/domain/templates.py` (`TemplateSpecialty = Literal["dentistry", "pediatrics"]`) conservando `O13` y pruebas de regresión (`tests/test_specialty_templates.py`: 6/6 ok).
- [x] **T09 · Verificación integral y exportación oficial del contrato `api-v1`** (`verification`, depende de T07 y T08)
  - Alinear tabla `## 5.` de `docs/api-v1.md`, ejecutar pruebas focales (`51/51 ok`), `alembic heads` (`20261211_03 (head)`), chequeo `BaseModel`/alias en `analytics` y `specialties`, regenerar `contracts/api-v1/` (`168 paths, 324 HTTP schemas, 122 batch actions`) y validar `--check` + `git diff --check`. *(Límite registrado: PostgreSQL no activo en entorno; error preexistente ajeno en `clinical_documents` `AccountHeaderSnapshot` dentro de `test_project_structure.py`.)*

### C03 · Revisión final de Fase 1 API y entrega de contrato al escritorio
- [x] Entregar evidencia completa de pruebas en PostgreSQL real, paridad `WHO anthro` y paquete de contrato exportado para aceptación del usuario antes de ejecutar el plan espejo de escritorio. *(Aceptado por el usuario el 2026-12-12; la ejecución viva contra PostgreSQL sigue registrada como límite de entorno.)*

## Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Actualizar `MeasurementKind` en un solo módulo y romper `series` o `care_plans` | Alto | T04 actualiza explícitamente los 3 archivos acoplados (`measurements.py`, `series.py`, `plans.py`) y prueba todos sus llamadores. |
| Desviación numérica en colas extremas `\|Z\|>3` o transición `0.7 cm` | Alto | T07 exige contraste contra casos de oro `WHO anthro` con tolerancia $\le 0.0001$ y pruebas explícitas en días 729–731. |
| Retrocompatibilidad de cuentas y registros históricos al activar módulos | Alto | Migración con valores seguros por defecto y regla explícita de solo lectura histórica al desactivar un módulo. |

## Preguntas abiertas

- **Para `SC-O06` (`T01`/`T06`):** ¿confirmas incluir el paquete de tablas LMS oficiales verificadas con SHA-256 también en el binario de escritorio para cálculo/gráficas offline además de la autoridad en API?
- **Orden tras Fase 1:** una vez cerrada esta base, ¿abrimos primero **Fase 2 (Pediatría)** o **Fase 3 (Odontología)**?
