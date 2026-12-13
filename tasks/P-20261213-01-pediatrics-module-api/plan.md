# P-20261213-01-pediatrics-module-api: Módulo de Pediatría (2A–2D) en Nightingale API (Fase 2)

**Status:** Completed (T01–T08 completadas; C01–C03 aceptados el 2026-12-13)
**Created:** 2026-12-13
**Updated:** 2026-12-13
**Task list:** [todo.md](todo.md)

## Overview

Implementar en `nightingale-api` la **Fase 2 (`2A–2D`)** definida en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§5 y §10.2) sobre la base común aprobada en Fase 1 ([P-20261211-01-specialty-core-foundation](../P-20261211-01-specialty-core-foundation/plan.md)):

1. **`2A` · Velocidad de crecimiento, señales de carriles, signos vitales por edad y PA AAP 2017:** ampliar `analytics` con cálculo de velocidad de crecimiento ($\text{g/día}$), ventana fisiológica neonatal (pérdida esperada $7\text{–}10\%$ días 3–5, recuperación días 10–14), señales informativas no bloqueantes por cruce de $\ge 2$ carriles principales de percentil (`SC-O03`), rangos de FC/FR dependientes de edad y percentil de presión arterial pediátrica desde los 3 años (Edad + Sexo + Percentil de Talla según guía AAP 2017).
2. **`2B` · Trazabilidad ampliada de inmunizaciones y motor de reglas de esquema:** extender `clinical_records/immunizations` con `cvx_code`, `manufacturer`, `expiration_date`, `funding_source`, `adverse_event_note` y `contraindication_note` + proyección `sync`; implementar motor puro de reglas inmunológicas (*catch-up* sin reinicio, edades e intervalos mínimos, separación de $28\text{ días}$ entre vacunas vivas atenuadas y ventana estricta de rotavirus $<15\text{ sem}$ / $\le 8\text{ meses}$) contrastado contra `CDC CDSi`.
3. **`2C` · Neurodesarrollo en 4 esferas y tamizajes puntuados (`SC-O05`):** crear módulo tipado dedicado (sin JSON libre ni `specialty_templates`) para evaluación en 4 esferas (*Motor grueso, Motor fino, Lenguaje/audición, Social/Adaptativo*), banderas rojas de regresión (`SC-O03`) y tamizajes puntuados (`M-CHAT-R/F`, `ASQ-3`, `PHQ-9A`, `EPDS`, tamizajes neonatales/sensoriales) con historial inmutable, acciones batch, rutas HTTP, permisos por sección y proyección en `sync`.
4. **`2D` · Metadatos de dosificación ponderal confirmada y entregables (`SC-O02`, `SC-O04`):** extender `PrescriptionItem` en `clinical_documents` con metadatos opcionales confirmados por el médico (`weight_kg_basis`, `mg_per_kg_basis`, `schedule_kind: fixed|conditional`, `condition_text`, `bottles_count`) y entregables imprimibles para padres (*signos de alarma* y *guías anticipatorias*), manteniendo `vademecum` estrictamente aislado y de solo lectura.
5. **Exportación oficial del contrato `api-v1`:** regenerar y validar `contracts/api-v1/` para consumo del plan espejo en escritorio ([P-20261213-01-pediatrics-module-desktop](file:///C:/Users/Pedro/Documents/GitHub/nightingale/tasks/P-20261213-01-pediatrics-module-desktop/plan.md)).

**Hard prerequisite:** `P-20261211-01-specialty-core-foundation` **Completed** (`C03` aceptado el 2026-12-12) y aprobación explícita de `D33`–`D36` (`SC-O02`–`SC-O05`) en `C01`.

## Source of Truth

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§5 `2A–2D`, §8–§11).
- [docs/decisions.md](../../docs/decisions.md) (`D01`–`D32`), [docs/database-schema.md](../../docs/database-schema.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/contracts.md](../../docs/contracts.md) y [docs/architecture.md](../../docs/architecture.md).
- Código actual verificado: `src/api/analytics/domain/{growth.py,references.py}`, `src/api/clinical_records/domain/immunizations.py`, `src/api/clinical_documents/domain/prescriptions.py`.

## Architecture Decisions

- **Separación estricta de `vademecum` (`SC-O02`):** `vademecum` nunca auto-llena prescripciones ni aporta dosis vinculantes; `clinical_documents` solo persiste valores y bases ponderales explícitamente confirmados por el profesional.
- **Señales informativas sin diagnóstico automático (`SC-O03`):** los cruces de $\ge 2$ carriles, banderas rojas de neurodesarrollo y alertas de vacunas vivas/rotavirus son señales descriptivas no bloqueantes, subordinadas siempre al criterio médico.
- **Módulo tipado para neurodesarrollo y tamizajes (`SC-O05`):** se modelan tablas e historia inmutable dedicadas en lugar de JSON genérico en `specialty_templates`, preservando validación estricta, permisos por sección y trazabilidad.
- **Arquitectura hexagonal por componente:** `infrastructure/` solo endpoints; `application/` casos de uso `Ok`/`Err` sin SQLAlchemy en ejecución; `repository/` DAOs sobre `core/db/dao.py` con `commit=False`; `domain/` esquemas heredando del `BaseModel` del proyecto.

## Dependency Order

```text
T01 (D33–D36, database-schema.md y api-v1.md)
  └──► C01 (Revisión de decisiones y diseño físico/HTTP)
         ├──► T02 (2A: velocidad, carriles, FC/FR y PA AAP 2017 en analytics)
         └──► T03 (2B: migración y extensión de campos/sync en immunizations)
                └──► T04 (2B: motor inmunológico catch-up/28d/rotavirus + CDSi)
                       └──► C02 (Revisión 2A y 2B)
                              └──► T05 (2C: migración, DAOs y dominio neurodesarrollo/tamizajes)
                                     └──► T06 (2C: casos de uso, HTTP, batch y sync)
                                            └──► T07 (2D: dosificación ponderal y entregables en clinical_documents)
                                                   └──► T08 (Pruebas integrales, PostgreSQL y export_contracts.py --check)
                                                          └──► C03 (Aceptación final Fase 2 API y entrega de contrato)
```

## Task List

### Phase 1: Normativa y Contratos (`2A–2D`)
- [x] T01: Formalizar decisiones `D33`–`D36` (`SC-O02`–`SC-O05`) en `decisions.md`, `database-schema.md` y `api-v1.md`

### C01: Revisión de decisiones `D33`–`D36`, esquema físico y contrato HTTP de Fase 2
- [x] Aprobación del usuario sobre `D33`–`D36`, migraciones previstas y contratos HTTP/batch/sync antes de escribir código *(Aceptado el 2026-12-13.)*

### Phase 2: Antropometría avanzada (`2A`) e Inmunizaciones (`2B`)
- [x] T02: Implementar velocidad de crecimiento, señales de $\ge 2$ carriles, FC/FR por edad y PA pediátrica AAP 2017 en `analytics`
- [x] T03: Extender `immunizations` (migración Alembic, dominio, DAO y proyección `sync`) con trazabilidad CVX/lote/ESAVI/público-privada
- [x] T04: Implementar motor puro de reglas inmunológicas (*catch-up*, vivas $28\text{ d}$, rotavirus) + ruta de evaluación y paridad `CDC CDSi`

### C02: Revisión de `2A` (Antropometría/PA) y `2B` (Inmunizaciones y CDSi)
- [x] Pruebas unitarias, paridad con oráculos y revisión de contratos de `2A`–`2B` aprobadas por el usuario *(Aceptado el 2026-12-13.)*

### Phase 3: Neurodesarrollo (`2C`), Dosificación/Entregables (`2D`) y Cierre
- [x] T05: Crear migración Alembic, modelos/DAOs y dominio tipado para neurodesarrollo (4 esferas + banderas rojas) y tamizajes puntuados
- [x] T06: Implementar casos de uso, endpoints HTTP, acciones batch y proyecciones `sync` para neurodesarrollo y tamizajes
- [x] T07: Extender `clinical_documents` con metadatos ponderales opcionales, esquema fijo/condicional y entregables imprimibles para padres (`SC-O02`, `SC-O04`)
- [x] T08: Ejecutar verificación integral, controles de estructura, pruebas en PostgreSQL aislado y `export_contracts.py --check`

### C03: Revisión final Fase 2 API y entrega oficial del contrato `api-v1`
- [x] Pruebas, paridad y contrato exportado verificados sin regresiones; aceptación final del usuario antes de Fase 2 escritorio *(Aceptado el 2026-12-13.)*

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Tablas AAP 2017 (PA por talla) o referencias CDSi sin trazabilidad de fuente/hash | High | Registrar fuente oficial, versión y SHA-256 en `references.py` y validar contra casos públicos antes de `C02`. |
| Acoplar `vademecum` o auto-llenar dosis en `clinical_documents` | High | Prohibido importar `vademecum` desde `clinical_documents`; exigir confirmación explícita y pruebas de aislamiento. |
| Exposición clínica accidental en Hub público o búsqueda | High | Mantener rutas bajo autorización por cuenta/sección y verificar que Hub público jamás consulte tablas clínicas. |
| Entorno Windows local sin PostgreSQL vivo en el momento de ejecución | Medium | Ejecutar suites unitarias/integración completas y documentar explícitamente la verificación en PostgreSQL aislado cuando esté disponible. |

## Open Questions

- **`SC-O02` (Dosificación ponderal):** Confirmar si los campos ponderales (`weight_kg_basis`, `mg_per_kg_basis`, `schedule_kind`, `condition_text`, `bottles_count`) se añaden como campos opcionales directamente en `PrescriptionItem` manteniendo total compatibilidad con récipes adultos/generales. *(Recomendado: Sí, opcionales y confirmados por el médico, sin vínculo a `vademecum`.)*
- **`SC-O03` (Señales informativas):** Confirmar el catálogo exacto no bloqueante de Fase 2 (cruce de $\ge 2$ carriles, pérdida neonatal $>10\%$, regresión de hitos, intervalo $<28\text{ d}$ en vivas, ventana rotavirus). *(Recomendado: Sí, catálogo descriptivo no bloqueante.)*
- **`SC-O04` (Entregables a padres):** Confirmar si la hoja de signos de alarma y guías anticipatorias se modelan como proyección/PDF imprimible dentro de `clinical_documents` (solo cuenta autenticada, nunca en Hub público). *(Recomendado: Sí, PDF privado emitido bajo `clinical_documents`.)*
- **`SC-O05` (Neurodesarrollo y tamizajes):** Confirmar la nueva sección clínica tipada (o sub-recurso bajo `encounters`/`clinical_records`) para `M-CHAT-R/F`, `ASQ-3`, `PHQ-9A`, `EPDS` y 4 esferas de desarrollo. *(Recomendado: Entidades tipadas dedicadas en `clinical_records` con permiso propio o `encounters` según `authorization`.)*
