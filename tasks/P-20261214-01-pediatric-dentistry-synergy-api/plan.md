# P-20261214-01-pediatric-dentistry-synergy-api: Odontopediatría y Sinergia Agenda $\leftrightarrow$ Clínica en Nightingale API (Fase 4)

**Status:** Completed
**Created:** 2026-12-14
**Updated:** 2026-12-15
**Task list:** [todo.md](todo.md)

## Overview

Implementar en `nightingale-api` la **Fase 4 (Corte 4)** definida en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§7.3, §7.4, §8, §9 y §10.2) sobre la base completada de Pediatría ([P-20261213-01-pediatrics-module-api](../P-20261213-01-pediatrics-module-api/plan.md)) y Odontología ([P-20261213-02-dentistry-module-api](../P-20261213-02-dentistry-module-api/plan.md)):

1. **`4A` · Composición Odontopediatría y Tope Ponderal AAPD de Anestésicos Locales (`specialties`):**
   - Motor puro no bloqueante (`local_anesthetic_ceiling.py`) y endpoint de lectura en `specialties` para calcular la dosis máxima segura ($\text{mg/kg}$, $\text{mg}$ totales con techo absoluto y número máximo de cartuchos/carpules de $1.8\text{ ml}$ según concentración) de lidocaína $2\%$, articaína $4\%$, mepivacaína $2\%/3\%$, prilocaína y bupivacaína conforme al manual **AAPD**.
   - Toma el último peso válido de `clinical_records/measurements` respetando el permiso `measurements` (degradación explícita en `missing_read_sections` si falta lectura o peso vigente, sin inventar valores ni bloquear la atención).
2. **`4B` · Protocolos Preventivos Odontopediátricos Tipados (`specialties`):**
   - Migración Alembic y módulo tipado dedicado (sin JSON libre ni `specialty_templates`) para registrar riesgo de caries (`low` | `moderate` | `high`), aplicaciones de barniz de flúor, sellantes de fosas y fisuras por pieza FDI (`51–85`, `11–48`), hitos de erupción/recambio y guías preventivas por edad, con rutas HTTP, acciones batch y proyección `sync`.
3. **`4C` · Sinergia Agenda $\leftrightarrow$ Clínica (`appointments` / `clinical_records` / `specialties`):**
   - Evaluador puro de **sugerencias administrativas de seguimiento** (a partir de controles pediátricos, próximas dosis vacunales, órdenes de laboratorio dental con fecha prometida y tratamientos provisionales próximos a vencer) expuesto en lectura sin crear citas automáticamente ni copiar contenido clínico a `appointment_histories`, recordatorios o Patient Hub público (`A02`/`O02`/`O03`).
   - Contexto de apertura Agenda $\rightarrow$ Clínica para resaltar el flujo del módulo activo sin ocultar el historial permitido.
4. **Verificación integral y exportación oficial `api-v1`:** Escenario 6 de «Prueba del Consultorio» (`specialty-clinical-domains.md` §8.3), verificación de las 4 capas, aislamiento Hub/búsqueda/`appointment_histories`, controles de estructura y `export_contracts.py --check`.

**Hard prerequisite:** `P-20261213-01-pediatrics-module-api` (`Completed`), `P-20261213-02-dentistry-module-api` (`Completed`) y aprobación del usuario de este plan junto con `D41`–`D43` en `C01`.

## Source of Truth

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§7.3 Odontopediatría, §7.4 Sinergia Agenda $\leftrightarrow$ Clínica, §8 Testing, §9 Post-Implementación).
- [docs/decisions.md](../../docs/decisions.md) (`D01`–`D40`), [docs/database-schema.md](../../docs/database-schema.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/contracts.md](../../docs/contracts.md) y [docs/architecture.md](../../docs/architecture.md).

## Architecture Decisions

- **Aislamiento de Agenda y `appointment_histories` (`A02` / `O02` / `O03`):** las sugerencias Clínica $\rightarrow$ Agenda son solo lectura con motivo administrativo neutro (ej. *"Control sugerido"*, *"Prueba protésica"*, *"Seguimiento preventivo"*); jamás reservan cupos automáticamente ni filtran diagnósticos, vacunas o notas clínicas hacia `appointment_histories`, mensajería o Hub público.
- **Tope ponderal AAPD informativo no bloqueante (`SC-O03` / `O11`):** el cálculo de anestésicos locales es una referencia clínica de seguridad basada en peso válido; no sustituye el criterio del odontopediatra ni se acopla con `vademecum`.
- **Protocolos preventivos tipados (`SC-O05` / `O13`):** tabla, DAO y esquemas Pydantic propios con `extra="forbid"` en `specialties`.
- **Arquitectura hexagonal:** `infrastructure/` solo endpoints; `application/` casos de uso `Ok`/`Err` en `transaction(db)`; `repository/` DAOs con `commit=False`; `domain/` sobre `BaseModel`.

## Dependency Order

```text
T01 (D41–D43, database-schema.md y api-v1.md)
  └──► C01 (Revisión de decisiones y diseño físico/HTTP)
         ├──► T02 (4A: motor puro AAPD mg/kg de anestésicos locales + endpoint en specialties)
         └──► T03 (4B: migración Alembic + protocolos preventivos odontopediátricos tipados + HTTP/batch/sync)
                └──► C02 (Revisión 4A y 4B + casos de oro AAPD)
                       └──► T04 (4C: evaluador puro de sugerencias Clínica -> Agenda + contexto Agenda -> Clínica)
                              └──► T05 (Escenario 6, 4 capas, aislamiento Hub/appointment_histories, PostgreSQL y export_contracts.py --check)
                                     └──► C03 (Aceptación final Fase 4 API y entrega de contrato)
```

## Task List

### Phase 1: Normativa y Contratos (`4A–4C`)
- [x] T01: Formalizar decisiones `D41`–`D43` (tope ponderal AAPD, protocolos preventivos odontopediátricos tipados y frontera de sugerencias Clínica $\leftrightarrow$ Agenda) en `docs/decisions.md`, `docs/database-schema.md` y `docs/api-v1.md`

### C01: Revisión de decisiones `D41`–`D43`, esquema físico y contrato HTTP de Fase 4
- [x] Aprobación del usuario sobre `D41`–`D43`, migraciones previstas y contratos HTTP/batch/sync antes de escribir código *(Aceptado el 2026-12-15)*

### Phase 2: Odontopediatría (`4A` Tope AAPD y `4B` Protocolos Preventivos)
- [x] T02: Implementar `4A` (motor puro no bloqueante `local_anesthetic_ceiling.py` conforme a AAPD con techo absoluto, lectura de último peso en `measurements` y endpoint en `specialties`)
- [x] T03: Implementar `4B` (migración Alembic + módulo tipado de protocolos preventivos odontopediátricos en `specialties`: riesgo de caries, barniz de flúor, sellantes FDI y guía por edad + HTTP, batch y `sync`)

### C02: Revisión de `4A` (AAPD) y `4B` (Protocolos Preventivos)
- [x] Casos de oro AAPD, pruebas unitarias y revisión de contratos de `4A`–`4B` aprobadas por el usuario *(Aceptado el 2026-12-15)*

### Phase 3: Sinergia Agenda $\leftrightarrow$ Clínica (`4C`) y Cierre
- [x] T04: Implementar `4C` (evaluador puro de sugerencias editables Clínica $\rightarrow$ Agenda y contexto Agenda $\rightarrow$ Clínica con aislamiento estricto de `appointment_histories`, búsqueda y Hub)
- [x] T05: Ejecutar Escenario 6 («Prueba del Consultorio»), verificación de las 4 capas, controles de estructura, PostgreSQL aislado y `export_contracts.py --check` *(PostgreSQL vivo pendiente como límite de entorno)*

### C03: Revisión final Fase 4 API y entrega oficial del contrato `api-v1`
- [x] Pruebas, aislamiento y contrato exportado verificados sin regresiones; aceptación final del usuario antes de Fase 4 escritorio *(Aceptado el 2026-12-15)*

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Fuga de datos clínicos hacia `appointment_histories`, recordatorios o Hub desde `4C` | High | Emitir únicamente tipos/fechas sugeridas con etiqueta administrativa neutra y añadir pruebas explícitas de no exposición en Hub, búsqueda y `appointment_histories`. |
| Cálculo de dosis máxima AAPD con peso desactualizado o faltante | High | Devolver `weight_kg_used`, `measured_at` y advertencia explícita si no existe peso válido o falta permiso `measurements`, aplicando siempre techo absoluto máximo. |
| Uso de JSON libre para protocolos preventivos | High | Modelar tabla dedicada y modelos Pydantic con `extra="forbid"` validados por pruebas de estructura. |

## Open Questions

- **`D41` (`4A` Tope ponderal AAPD) — Resuelto (2026-12-15):** incluidos los **5 fármacos AAPD** (6 formulaciones en cartuchos de $1.8\text{ ml}$): lidocaína 2% ($4.4\text{ mg/kg}$, techo $300\text{ mg}$), articaína 4% ($7.0\text{ mg/kg}$, techo $500\text{ mg}$), mepivacaína 2%/3% ($4.4\text{ mg/kg}$, techo $300\text{ mg}$), prilocaína 4% ($6.0\text{ mg/kg}$, techo $400\text{ mg}$) y bupivacaína 0.5% ($1.3\text{ mg/kg}$, techo $90\text{ mg}$).
- **`D42` (`4B` Preventivos) — Resuelto (2026-12-15):** sub-módulo tipado dedicado en `specialties` (`pediatric_dental_preventive_records` + historia inmutable) bajo el permiso clínico `specialty_templates` (`clinical_specialty_templates` en `sync`) para cuentas con `pediatric_dentistry` o `pediatrics`+`dentistry`.
- **`D43` (`4C` Sinergia Agenda $\leftrightarrow$ Clínica) — Resuelto (2026-12-15):** evaluadores de lectura bajo demanda sin tabla ni filas de intención automática hasta que un miembro autorizado confirme manualmente en Agenda.
