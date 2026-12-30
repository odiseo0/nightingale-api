# P-20261230-01-clinical-productivity-api: Macros Clínicas, Cierre de Ciclo de Órdenes y Recalls Agregados (API)

**Status:** Draft
**Created:** 2026-12-30
**Updated:** 2026-12-30
**Task list:** [todo.md](todo.md)
**Related plans (sin solapamiento):**
- Espejo de escritorio: [P-20261230-01-clinical-productivity-desktop](../../../nightingale/tasks/P-20261230-01-clinical-productivity-desktop/plan.md) (`Draft`)
- UX, Automatización e IA: [P-20261227-02-ux-automation-ai-api](../P-20261227-02-ux-automation-ai-api/plan.md) (`Completed`, base Alembic `20261230_02_ai_credits.py`)
- Medicina General y base transversal: [P-20261227-01-general-medicine-core-api](../P-20261227-01-general-medicine-core-api/plan.md) (`Completed`, `D59`–`D62`)
- Comunicaciones (`D46`): [P-20261218-02-communications-kapso-mailpit-api](../P-20261218-02-communications-kapso-mailpit-api/plan.md) (`Draft`)

## Overview

Habilitar en `nightingale-api` los tres bloques sincronizables multi-dispositivo de la **Suite de Productividad Clínica** solicitada por el usuario el 2026-12-30. Los otros cuatro bloques de la suite (renovación en 1 clic de récipes/órdenes y renovación grupal, cruce de seguridad terapéutica transversal, 9 calculadoras clínicas deterministas y hoja de flujo longitudinal *Flowsheet*) se ejecutan 100% en Desktop sin migraciones ni endpoints nuevos en API.

1. **Fase 1 — Macros Clínicas y *Order Sets* (`T01`–`T05` → `C01`, `D68` propuesto):** nuevo componente hexagonal `src/api/clinical_macros/` (22.º componente) para macros de texto (`.atajos`), fórmulas de récipes (`prescription_set` **sin `weight_kg_basis` ni `bottles_count`**), paquetes de órdenes diagnósticas (`diagnostic_order_set`) y paneles de mediciones vacías (`measurement_panel`), con ciclo de vida de catálogo **`macro_status: "active" | "retired"`** (`RetireClinicalMacro`, en paridad con `SpecialtyTemplate`), tablas satélite tipadas (cero JSON libre `O13`), cumplimiento estricto `R17`/`A02`/`D33`, audiencia existente `("clinical_specialty_templates",)` y sincronización completa de snapshots/deltas vía `sync`.
2. **Fase 2 — Cierre de Ciclo de Órdenes Diagnósticas y Referencias (`T06`–`T10` → `C02`, `D69` propuesto):** vínculo opcional **1:N** `diagnostic_order_document_id` en `diagnostic_reports` (+ `_histories`), tabla satélite 1:1 `clinical_document_follow_ups` (+ `_histories`) en `clinical_documents` (sin columna única `linked_report_id`; deriva `linkedReportIds`/`linkedReportsCount`), transición atómica `pending_result <-> result_received` en `transaction(db)` (`D03`, incluyendo reversión si se invalida el último informe válido), exclusión automática de órdenes `voided`/`superseded`, permiso cruzado sin oráculo (`diagnostic_reports = read_write` + `clinical_documents_read = granted`), respaldo portable en `export_patient_clinical_documents`, acción `SetClinicalOrderFollowUp`, proyección `clinical_document_follow_up` bajo audiencia cerrada `("clinical_documents",)`, endpoint paginado `GET /v1/accounts/{account_id}/clinical-documents/pending-orders` y defensa en profundidad LOPNNA (`D52`/`D58`).
3. **Fase 3 — Tablero Agregado de *Recalls* de Práctica (`T11`–`T13` → `C03`, `D70` propuesto):** ampliación de `src/api/specialties/domain/synergy.py` con las fuentes `chronic_condition_follow_up` (catálogo determinista/auditable de prefijos CIE-10 y términos crónicos, `verification_status IN ('confirmed', 'provisional')`) y `pending_diagnostic_order` (excluyendo `voided`/`superseded`) más etiquetas neutras cerradas (`"Control clínico de seguimiento"`, `"Revisión de resultados pendientes"`), y endpoint paginado a nivel cuenta `GET /v1/accounts/{account_id}/clinical/recalls` en un router dedicado `src/api/specialties/infrastructure/recalls_api.py` (excluyendo pacientes `inactive` y pacientes con cita futura `scheduled`/`confirmed`).

## Source of Truth

- [AGENTS.md](../../AGENTS.md), [docs/architecture.md](../../docs/architecture.md) y [docs/nightingale-api.md](../../docs/nightingale-api.md).
- [Registro de decisiones](../../docs/decisions.md) (`D03`, `D06`, `D10`, `D17`, `D30`, `D33`, `D40`, `D43`, `D52`, `D56`, `D58`–`D62`).
- Código base verificado (`alembic head 20261230_02_ai_credits.py`): `src/api/api.py`, `src/api/accounts/domain/policies.py`, `src/api/specialties/domain/templates.py`, `src/api/clinical_records/domain/conditions.py`, `src/api/diagnostic_results/repository/models.py`, `src/api/diagnostic_results/domain/reports.py`, `src/api/diagnostic_results/application/report_cases.py`, `src/api/clinical_documents/repository/models.py`, `src/api/clinical_documents/domain/documents.py`, `src/api/clinical_documents/application/document_cases.py`, `src/api/clinical_documents/application/projection_cases.py`, `src/api/clinical_documents/infrastructure/documents_api.py`, `src/api/specialties/domain/synergy.py`, `src/api/specialties/application/synergy_cases.py`, `src/api/specialties/infrastructure/pediatric_dentistry_api.py`, `src/api/sync/domain/operations.py`, `src/api/sync/domain/downloads.py`, `src/api/sync/repository/dao.py`, `src/api/sync/application/snapshot_cases.py`, `src/api/sync/application/export_cases.py`, `tests/test_authorization_structure.py`, `tests/test_accounts_structure.py`, `tests/test_project_structure.py`, `scripts/export_contracts.py`.

## Architecture Decisions (Propuestas `D68`–`D70`, sujetas a revisión en `C01`–`C03`)

- **`D68` · Componente hexagonal `clinical_macros` (22.º componente):**
  - Cuatro clases tipadas (`text_snippet`, `prescription_set`, `diagnostic_order_set`, `measurement_panel`) persistidas en tablas satélite tipadas sin JSON genérico (`O13`): `clinical_macros`, `clinical_macro_histories`, `clinical_macro_prescription_items`, `clinical_macro_order_items` y `clinical_macro_measurement_kinds`.
  - **Ciclo de vida de catálogo (paridad con `SpecialtyTemplate`):** `macro_status: Literal["active", "retired"]` con acciones `CreateClinicalMacro`, `UpdateClinicalMacro` y **`RetireClinicalMacro`** (en vez de `entered-in-error`, que se reserva a registros clínicos de pacientes). Índice único parcial `(account_id, lower(shortcut)) WHERE macro_status = 'active'` con prefijo punto validado por `^\.[a-z0-9_]{2,32}$`, permitiendo archivar y reutilizar `.atajo` limpiamente. Cero datos de paciente o PHI.
  - **Seguridad ponderal y clínica (`R17`/`A02`/`D33`):** `prescription_set` admite `mg_per_kg_basis`, `dose_basis_mode` (`per_day | per_dose`), `schedule_kind` y `condition_text`, pero **prohíbe explícitamente `weight_kg_basis` y `bottles_count`** (el peso pertenece al paciente actual, nunca a una macro reutilizable). `measurement_panel` prohíbe valores numéricos/unidades pre-llenados; `text_snippet` prohíbe destino de examen físico `normal`; cero importaciones de `vademecum`.
  - **Audiencia `sync` alineada con `policies.py`:** `clinical_macro` usa la audiencia existente `("clinical_specialty_templates",)` (misma sección `specialty_templates` que ya rige `specialty_template` y `CLINICAL_GROUP` en `SettingsLayout.tsx` del escritorio), preservando intactos los 12 `ClinicalPermissions` sin alterar `projection_allowed()`. El detalle de autoría `owner` vs. personal permanece abierto en `CP-O01`.
- **`D69` · Cierre de ciclo 1:N de órdenes diagnósticas y referencias:**
  - `diagnostic_reports` y `diagnostic_report_histories` añaden `diagnostic_order_document_id` nullable con FK compuesta `(account_id, diagnostic_order_document_id)` hacia `clinical_documents`, validando en dominio/caso de uso que pertenezca al mismo `(account_id, patient_id)`, con `document_type IN ('diagnostic_order', 'specialist_referral')` y `status = 'issued'`.
  - **Relación 1:N real (sin `linked_report_id` único):** tabla satélite 1:1 `clinical_document_follow_ups` (+ `_histories`) dentro de `clinical_documents` con estados cerrados (`pending_result`, `result_received`, `reviewed_with_patient`, `cancelled_by_patient`, `no_follow_up_needed`), `expected_by_date` opcional y `review_note` opcional; los informes vinculados se derivan en lectura como `linkedReportIds` y `linkedReportsCount` desde `diagnostic_reports.diagnostic_order_document_id`.
  - **Permiso cruzado sin oráculo:** crear o actualizar un `DiagnosticReport` con `diagnosticOrderDocumentId` exige **ambos** permisos: `diagnostic_reports = read_write` y `clinical_documents_read = granted` (`owner` pasa siempre). En `GET .../pending-orders`, no se exponen resúmenes de informes si el actor carece de `diagnostic_reports >= read`.
  - **Ciclo de vida completo y atómico (`D03`):** órdenes emitidas previas sin fila satélite se proyectan como `pending_result`; órdenes `voided` o `superseded` quedan excluidas automáticamente de `GET .../pending-orders` y `recalls`; vincular un informe válido pasa `pending_result -> result_received` en la misma `transaction(db)`; invalidar (`entered-in-error`) el último informe válido revierte `result_received -> pending_result` (nunca revierte `reviewed_with_patient`).
  - **Audiencia `sync`, `D58` y respaldo portable:** `clinical_document_follow_up` usa la audiencia cerrada `("clinical_documents",)` (igual que `clinical_document`), con revalidación `include_confidential=False` como defensa en profundidad (`D52`/`D58`). Se incluye en `export_patient_clinical_documents` (`projection_cases.py`) para quedar cubierto por el respaldo portable `owner`-only (`export_cases.py`). Exclusión total del Patient Hub (`D56`/`D60`).
- **`D70` · *Recalls* agregados de práctica sin fuga clínica ni ruido:**
  - Extiende `FollowUpSourceKind` y `NeutralBookingLabel` en `src/api/specialties/domain/synergy.py` con `chronic_condition_follow_up` (`"Control clínico de seguimiento"`) y `pending_diagnostic_order` (`"Revisión de resultados pendientes"`).
  - **Reglas anti-falsos positivos en `chronic_condition_follow_up`:** exige `clinical_status IN ('active', 'recurrence', 'relapse')`, `verification_status IN ('confirmed', 'provisional')` y pertenencia a un catálogo determinista/auditable de prefijos CIE-10 y términos crónicos (HTA `I10–I15`, DM `E10–E14`, Asma/EPOC `J44–J45`, Tiroides `E03–E05`, Dislipidemia `E78`, ERC `N18`, IC `I50`, Epilepsia `G40`, entre otros).
  - **Exclusiones operativas en `recalls_cases.py`:** excluye pacientes con `account_patients.status = 'inactive'`, pacientes que **ya tengan una cita futura `scheduled` o `confirmed`**, y órdenes `voided`/`superseded`.
  - El endpoint `GET /v1/accounts/{account_id}/clinical/recalls` vive en el router dedicado a nivel cuenta `src/api/specialties/infrastructure/recalls_api.py`, usa exclusivamente `PageQuery` (`page`/`shows`) y `PaginatedResponse` (`items`/`total`), requiere al menos un permiso clínico de lectura, filtra cada fuente por permiso vigente reportando `missingReadSections`, y excluye registros confidenciales LOPNNA (`D52`) para asistentes antes de contar/paginar. Solo lectura: nunca escribe en `appointments`.

## Architecture Checks

- **Propietario de contratos y migraciones:** `nightingale-api` posee todas las migraciones Alembic, los contratos exportados por `scripts/export_contracts.py` y la validación transaccional en PostgreSQL.
  - *Nota de encadenamiento Alembic:* los nombres `20261230_03..05` son relativos al `head` actual (`20261230_02_ai_credits.py`). Al ejecutar cada migración, verificar `uv run alembic heads` y encadenar `down_revision` sobre el `head` vigente si `D46`/`D47` u otro plan se aplican antes.
- **Invariantes hexagonales verificados por `tests/test_authorization_structure.py` y `tests/test_project_structure.py` (`D03`/`D10`):**
  - `repository/dao.py`: todos los DAOs deben heredar de `DAO[...]`, `ClinicalEntryDAO[...]` o `ClinicalHistoryDAO[...]`, operar con `commit=False`, sin funciones de nivel superior, y quedar registrados en `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`).
  - `infrastructure/*.py`: solo admite handlers `async def` decorados con `@router.*` (y constantes/routers), sin funciones helper ni parámetro `Request`.
  - `application/*.py`: prohibido importar `sqlalchemy` o `fastapi` en runtime (salvo `from sqlalchemy.ext.asyncio import AsyncSession` bajo `if TYPE_CHECKING:`) e invocar métodos directamente sobre `db`.
  - `domain/*.py`: sin `async def`, sin importar `fastapi`, `sqlalchemy`, `httpx`, `jwt`, `repository` o `src.core.services`; todos los DTOs heredan de `src.core.schema.BaseModel` (`camelCase`), nunca `pydantic.BaseModel` directo.
  - Paginación exclusiva `PageQuery`/`PaginatedResponse`; cero llamadas externas dentro de `transaction(db)`; ningún componente importa `repository` de otro componente.
- **Wiring completo de snapshots `sync`:** toda entidad sincronizable nueva se registra en `policies.py` (`projection_audiences`), `src/api/sync/domain/downloads.py` (`PROJECTION_SCHEMAS`), `src/api/sync/repository/dao.py` (`SyncSnapshotDAO.domain_presence` con `EXISTS(...)`) y `src/api/sync/application/snapshot_cases.py` (`parallel_snapshot_reads` + `_snapshot_item_audience` cuando aplique).
- **Verificación de contratos:** tras cada checkpoint (`C01`, `C02`, `C03`), ejecutar `uv run python scripts/export_contracts.py` y validar con `--check` antes de sincronizar hacia `nightingale/docs/contracts/api-v1/`.
- **Ejecución secuencial:** una tarea a la vez por convergencia en `src/api/api.py`, `src/api/accounts/domain/policies.py`, `src/api/sync/domain/operations.py`, `src/api/sync/domain/downloads.py`, `src/api/sync/repository/dao.py`, `src/api/sync/application/snapshot_cases.py`, `KNOWN_DAO_NAMES` y cadena Alembic.

## Dependency Order

```text
Fase 1 (T01..T05 -> C01: clinical_macros active|retired sin peso fijo, 20261230_03, sync y contratos)
  └──► Fase 2 (T06..T10 -> C02: cierre de ciclo 1:N, permiso cruzado, export portable, 20261230_04, sync y contratos)
         └──► Fase 3 (T11..T13 -> C03: recalls anti-ruido en synergy.py + recalls_api.py + 20261230_05)
```

*(Nota: `T11` depende de `C02` porque la fuente `pending_diagnostic_order` consume el estado de seguimiento creado en la Fase 2.)*

## Task List

### Phase 1: Componente `clinical_macros` (Macros Clínicas y *Order Sets*, `D68`)
- [ ] T01: Implementar dominio puro y validadores de `clinical_macros` (`macro_status: active|retired`, `RetireClinicalMacro`, sin `weight_kg_basis`/`bottles_count`, `R17`/`D33`)
- [ ] T02: Implementar modelos SQLAlchemy, DAOs (`commit=False`), migración `20261230_03_clinical_macros.py` y registro en `KNOWN_DAO_NAMES`
- [ ] T03: Implementar casos de uso de lectura/snapshot y router HTTP de `clinical_macros`
- [ ] T04: Registrar políticas `clinical_specialty_templates`, acciones `sync/operations` (incl. `RetireClinicalMacro`) y `capabilities`
- [ ] T05: Registrar proyección `clinical_macro` en `downloads.py`, `SyncSnapshotDAO.domain_presence`, `sync/application/snapshot_cases.py` y exportar `contracts/api-v1/`

### C01: Checkpoint API Fase 1 — `clinical_macros` (`D68`)
- [ ] `test_*structure*.py` (22 componentes), unitarias/HTTP/sync de `clinical_macros`, PostgreSQL vivo y `export_contracts.py --check` pasan; revisión de usuario sobre `D68` completa

### Phase 2: Cierre de Ciclo 1:N de Órdenes Diagnósticas y Referencias (`D69`)
- [ ] T06: Extender dominio y modelos de `diagnostic_results` (`diagnostic_order_document_id`) y `clinical_documents` (`clinical_document_follow_ups` sin `linked_report_id` único)
- [ ] T07: Crear migración `20261230_04_order_follow_up.py`, actualizar `KNOWN_DAO_NAMES`, permiso cruzado sin oráculo y transiciones atómicas bidireccionales en `report_cases.py` (`D58`)
- [ ] T08: Implementar `SetClinicalOrderFollowUp`, proyección + respaldo portable en `projection_cases.py` y `GET .../pending-orders` (excluyendo `voided`/`superseded`, `D52`/`D56`/`D60`)
- [ ] T09: Registrar `SetClinicalOrderFollowUp` y audiencia `("clinical_documents",)` en `policies.py`, `operations.py`, `operations_cases.py` y `capabilities_cases.py`
- [ ] T10: Registrar proyección `clinical_document_follow_up` en `downloads.py`, `SyncSnapshotDAO.domain_presence`, `sync/application/snapshot_cases.py` y exportar `contracts/api-v1/`

### C02: Checkpoint API Fase 2 — Cierre de Ciclo 1:N (`D69`)
- [ ] `test_*structure*.py`, unitarias/HTTP/sync de `diagnostic_results` y `clinical_documents`, PostgreSQL vivo y `export_contracts.py --check` pasan; revisión de usuario sobre `D69` completa

### Phase 3: Tablero Agregado de *Recalls* de Práctica (`D70`)
- [ ] T11: Ampliar `synergy.py` y `synergy_cases.py` con catálogo crónico determinista (`chronic_condition_follow_up`) y `pending_diagnostic_order` (sin `voided`/`superseded`)
- [ ] T12: Implementar `recalls_cases.py` (excluyendo `inactive` y citas futuras `scheduled`/`confirmed`) y router dedicado `recalls_api.py` (`GET /v1/accounts/{account_id}/clinical/recalls`)
- [ ] T13: Añadir índices parciales en `20261230_05_recalls_indexes.py`, verificar PostgreSQL vivo y exportar `contracts/api-v1/`

### C03: Checkpoint Final API — Suite de Productividad Clínica
- [ ] `test_*structure*.py` (22 componentes), suite unitaria/regresión cruzada, PostgreSQL vivo y `export_contracts.py --check` pasan; aprobación final del usuario sobre `D70`

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Riesgo de sobredosis pediátrica por fijar peso en macro `prescription_set` | High | Prohibir explícitamente `weight_kg_basis` y `bottles_count` en dominio `clinical_macros` y CHECK SQL; el editor en Desktop toma el último peso válido del paciente actual. |
| Violación de `R17` en macros de texto o paneles de mediciones | High | Validar en dominio `clinical_macros` y CHECK SQL que `measurement_panel` almacene únicamente `measurement_kind` (sin valores/unidades) y `text_snippet` excluya destino de examen físico `normal`. |
| Oráculo o pérdida de vínculo 1:N en cierre de ciclo de órdenes | High | Exigir `diagnostic_reports = read_write` + `clinical_documents_read = granted` al vincular `diagnosticOrderDocumentId`, ocultar resúmenes de informes sin `diagnostic_reports >= read` y derivar 1:N `linkedReportIds`/`linkedReportsCount`. |
| Fuga de confidencialidad LOPNNA (`D52`/`D58`) en `pending-orders` o `recalls` | High | Revalidar `include_confidential=False` como defensa en profundidad en `D69` y filtrar registros confidenciales para asistentes antes de contar/paginar en `recalls` (`D70`). |
| Ruido por falsos positivos en `recalls` (ej. cuadros agudos o pacientes ya agendados) | Medium | Restringir `chronic_condition_follow_up` a catálogo determinista de prefijos CIE-10/términos crónicos con `verification_status IN ('confirmed', 'provisional')`, y excluir pacientes `inactive`, citas futuras `scheduled`/`confirmed` y órdenes `voided`/`superseded`. |
| Colisión de `shortcut` de macros creadas offline entre dos dispositivos | Medium | Índice único parcial `(account_id, lower(shortcut)) WHERE macro_status = 'active'` en PostgreSQL + rechazo `409 ALREADY_EXISTS`; al retirar una macro (`RetireClinicalMacro`) su atajo vuelve a quedar disponible. |

## Open Questions

- **`CP-O01` · Alcance y autoría de macros:** ¿en v1 las macros son únicamente compartidas por cuenta y gestionadas por `owner`, o también personales por miembro con escritura clínica? *(Recomendado: compartidas por cuenta gestionadas por `owner` en v1, reservando el campo `scope: "account"` extensible luego a `"personal"`.)*
- **`CP-O02` · Ventanas por defecto de *recalls*:** ¿usar `180 días` sin consulta para condición crónica activa y `15 días` tras emisión (si no se especifica `expectedByDate`) para orden diagnóstica/referencia vencida, configurables por query param?
- **`CP-O03` · Placeholders en `text_snippet`:** ¿mantener texto estático limpio en v1, o admitir una lista blanca cerrada de placeholders seguros de solo lectura (`{{edad}}`, `{{peso_kg}}`, `{{fecha_hoy}}`) resueltos localmente en Desktop?
