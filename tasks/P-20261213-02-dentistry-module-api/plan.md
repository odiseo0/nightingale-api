# P-20261213-02-dentistry-module-api: Módulo de Odontología (3A–3D) en Nightingale API (Fase 3)

**Status:** Completed
**Created:** 2026-12-13
**Updated:** 2026-12-14
**Task list:** [todo.md](todo.md)

## Overview

Implementar en `nightingale-api` la **Fase 3 (`3A–3D`)** definida en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§6, §7.1, §8 y §10.2) sobre la base común aprobada en Fase 1 ([P-20261211-01-specialty-core-foundation](../P-20261211-01-specialty-core-foundation/plan.md)) y tras completar Fase 2 ([P-20261213-01-pediatrics-module-api](../P-20261213-01-pediatrics-module-api/plan.md)):

1. **`3A` · Odontograma en 3 capas y dentición mixta (`specialties/odontogram`):** extender el odontograma con `layer` (`preexisting` | `active_finding` | `performed_treatment`), catálogo ampliado de hallazgos/tratamientos/superficies (`O/I`, `M`, `D`, `V`, `P/L`, `cervical`, radicular), **inmutabilidad médico-legal de la capa `preexisting`** tras su registro inicial y soporte simultáneo de dentición mixta (`11–48` + `51–85`) con proyección `sync`.
2. **`3B` · Periodontograma de 6 puntos (`specialties`):** crear módulo tipado dedicado (sin JSON libre ni `specialty_templates`) para 6 sitios por pieza (`MB`, `B`, `DB`, `ML`, `L`, `DL`), profundidad de sondaje ($\text{mm}$), margen/recesión gingival (valores negativos permitidos para sobrecrecimiento/margen coronal), cálculo determinista de **Nivel de Inserción Clínica (`NIC = sondaje + recesión`)**, sangrado al sondaje (`BOP` + `% BOP`), supuración, movilidad (grados I–III), lesión de furca y comparativa longitudinal entre sesiones, con rutas HTTP, acciones batch y proyección `sync`.
3. **`3C` · Plan de tratamiento en 5 fases biológicas, alternativas `Plan A/B/C` y provisionales (`care_plans`):** extender `care_plans` con jerarquía biológica (`1_urgency` $\rightarrow$ `2_hygienic_periodontal` $\rightarrow$ `3_restorative_endodontic` $\rightarrow$ `4_rehabilitation_prosthetic_orthodontic` $\rightarrow$ `5_maintenance`), ciclo de vida (`proposed` | `approved` | `in_progress_provisional` | `completed` | `interrupted`), agrupación por alternativas clínicas (`Plan A / Plan B / Plan C` elegida vs. descartadas) **sin precios, presupuestos ni cobros** (propiedad exclusiva de `billing`), y seguimiento explícito de tratamientos provisionales vencidos.
4. **`3D` · Evolución técnica por sesión, laboratorio dental, imagenología tipada, consentimientos `CON` y cruce sistémico:**
   - Evolución técnica tipada por sesión (anestesia/carpules, aislamiento absoluto/relativo, campos tipados por rama: operatoria, endodoncia, cirugía/exodoncia, rehabilitación/implantes, indicaciones post-op) y control de laboratorio dental externo (envío, recepción, especificaciones técnicas, fecha prometida, etapas `structure_try_in` $\rightarrow$ `esthetic_try_in` $\rightarrow$ `final_cementation`) con rutas HTTP, acciones batch y proyección `sync`.
   - Imagenología dental tipada en `diagnostic_results` (`imaging_modality`: `periapical`, `bitewing`, `panoramic`, `cbct`, `intraoral_photo`, `extraoral_photo`; `teeth_fdi: list[ToothFdi]`) conservando intactos los adjuntos S3 privados.
   - Consentimientos informados odontológicos en `clinical_documents` (`document_type="informed_consent"`, prefijo de numeración `CON`, procedimiento invasivo, piezas FDI y riesgos específicos con PDF privado para firma manuscrita, **nunca en Hub público**).
   - Motor puro no bloqueante de **cruce sistémico dental** (alertando anticoagulantes, bifosfonatos, alergias a penicilina/látex/anestésicos, embarazo, HTA, diabetes y tope de ketorolaco $3\text{–}5\text{ días}$ según antecedentes del paciente).
5. **Exportación oficial del contrato `api-v1`:** regenerar y validar `contracts/api-v1/` para consumo del plan espejo en escritorio ([P-20261213-02-dentistry-module-desktop](file:///C:/Users/Pedro/Documents/GitHub/nightingale/tasks/P-20261213-02-dentistry-module-desktop/plan.md)).

**Hard prerequisite:** `P-20261213-01-pediatrics-module-api` **Completed** y aprobación del usuario de este plan junto con las decisiones `D37`–`D40` en `C01`.

## Source of Truth

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (§6 `3A–3D`, §7.1 `Plan A/B/C`, §8–§11).
- [docs/decisions.md](../../docs/decisions.md) (`D01`–`D36`), [docs/database-schema.md](../../docs/database-schema.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/contracts.md](../../docs/contracts.md) y [docs/architecture.md](../../docs/architecture.md).
- Código actual verificado: `src/api/specialties/domain/odontogram.py`, `src/api/care_plans/domain/plans.py`, `src/api/diagnostic_results/domain/reports.py`, `src/api/clinical_documents/domain/documents.py`.

## Architecture Decisions

- **Separación estricta clínica vs. facturación (`D26` / `O13`):** `Plan A/B/C` y los planes por 5 fases biológicas jamás almacenan montos, precios, saldos ni presupuestos (propiedad exclusiva de `billing`).
- **Cruce sistémico no bloqueante (`SC-O03` / `O11`):** el evaluador de cruce sistémico dental emite señales descriptivas de alta prioridad sin diagnóstico automático ni bloqueo del criterio clínico del odontólogo.
- **Módulos tipados por dominio (`SC-O05` / `O13`):** periodontograma de 6 puntos, evolución técnica dental por rama y órdenes de laboratorio dental usan tablas, DAOs y esquemas Pydantic tipados dedicados (nunca JSON libre en `specialty_templates`).
- **Consentimientos privados bajo `clinical_documents` (`SC-O04` / `D29`–`D30`):** los consentimientos informados (`CON`) se rigen por los permisos y PDF privado de `clinical_documents`; jamás se exponen en Patient Hub público ni WhatsApp.
- **Arquitectura hexagonal por componente:** `infrastructure/` solo endpoints; `application/` casos de uso `Ok`/`Err` sin SQLAlchemy en ejecución; `repository/` DAOs sobre `core/db/dao.py` con `commit=False`; `domain/` esquemas heredando del `BaseModel` del proyecto.

## Dependency Order

```text
T01 (D37–D40, database-schema.md y api-v1.md)
  └──► C01 (Revisión de decisiones y diseño físico/HTTP)
         ├──► T02 (3A: migración + odontograma 3 capas, preexisting inmutable y dentición mixta)
         └──► T03 (3B: migración + periodontograma 6 puntos tipado con NIC/BOP)
                └──► C02 (Revisión 3A y 3B + pruebas y oráculos)
                       └──► T04 (3C: migración + care_plans 5 fases biológicas, Plan A/B/C y provisionales)
                              └──► T05 (3D parte 1: migración + evolución técnica dental y laboratorio)
                                     └──► T06 (3D parte 2: imagenología tipada, consentimientos CON y cruce sistémico)
                                            └──► T07 (Pruebas 4 capas, aislamiento Hub/búsqueda, PostgreSQL y export_contracts.py --check)
                                                   └──► C03 (Aceptación final Fase 3 API y entrega de contrato)
```

## Task List

### Phase 1: Normativa y Contratos (`3A–3D`)
- [x] T01: Formalizar decisiones `D37`–`D40` en `docs/decisions.md`, `docs/database-schema.md` y `docs/api-v1.md`

### C01: Revisión de decisiones `D37`–`D40`, esquema físico y contrato HTTP de Fase 3
- [x] Aprobación del usuario sobre `D37`–`D40`, migraciones previstas y contratos HTTP/batch/sync antes de escribir código (Aceptado el 2026-12-14.)

### Phase 2: Odontograma 3 Capas (`3A`) y Periodontograma 6 Puntos (`3B`)
- [x] T02: Implementar `3A` (migración Alembic + extensión de `specialties/odontogram` para `layer` con `preexisting` inmutable, catálogo ampliado, dentición mixta y proyección `sync`)
- [x] T03: Implementar `3B` (migración Alembic + módulo tipado de periodontograma 6 puntos en `specialties` con `NIC = sondaje + recesión`, `BOP`, supuración, movilidad, furca, comparativa longitudinal, HTTP, batch y `sync`)

### C02: Revisión de `3A` (Odontograma) y `3B` (Periodontograma)
- [x] Pruebas unitarias, paridad NIC/BOP y revisión de contratos de `3A`–`3B` aprobadas por el usuario (Aceptado el 2026-12-14.)

### Phase 3: Fases Biológicas (`3C`), Sesión/Laboratorio/Imagenología/Consentimientos/Cruce (`3D`) y Cierre
- [x] T04: Implementar `3C` (migración Alembic + extensión de `care_plans` para 5 fases biológicas, `Plan A/B/C` sin finanzas y seguimiento de provisionales vencidos + `sync`)
- [x] T05: Implementar `3D` parte 1 (migración Alembic + evolución técnica tipada por sesión dental y control de laboratorio dental externo + HTTP, batch y `sync`)
- [x] T06: Implementar `3D` parte 2 (imagenología dental tipada en `diagnostic_results`, consentimientos informados `CON` en `clinical_documents` y motor puro no bloqueante de cruce sistémico dental)
- [x] T07: Ejecutar verificación integral (4 capas de `specialty-clinical-domains.md` §8.2, aislamiento Hub/búsqueda, controles de estructura, PostgreSQL aislado y `export_contracts.py --check`)

### C03: Revisión final Fase 3 API y entrega oficial del contrato `api-v1`
- [x] Pruebas, aislamiento y contrato exportado verificados sin regresiones; aceptación final del usuario antes de Fase 3 escritorio *(Aceptado por el usuario el 2026-12-14).*

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Mutación indebida de la capa `preexisting` tras el día 1 | High | Bloquear actualizaciones sobre `layer="preexisting"` en dominio y DAO tras su confirmación inicial (solo corrección explícita `entered-in-error`). |
| Mezcla de precios, presupuestos o cobros dentro de `Plan A/B/C` | High | Prohibir campos monetarios en `care_plans` (`extra="forbid"`) y probar aislamiento estricto respecto de `billing`. |
| Uso de JSON libre en lugar de esquemas tipados para periodontograma o sesión técnica | High | Modelar tablas dedicadas y modelos Pydantic con `extra="forbid"` validados por controles de estructura. |
| Exposición de consentimientos, alertas sistémicas o periodontograma en Hub/búsqueda | High | Aplicar autorización estricta por cuenta/sección y pruebas explícitas de no exposición en Hub público ni búsqueda administrativa. |

## Open Questions

- **`D37` (`3A` Capa preexistente inmutable):** ¿La capa `preexisting` se vuelve inmutable inmediatamente después de su creación confirmada (permitiendo solo anulación `entered-in-error` con motivo)? *(Recomendado: Sí, inmutable tras creación; solo admite anulación `entered-in-error` para corregir errores de registro inicial.)*
- **`D38` (`3B` Periodontograma 6 puntos):** ¿Alojamos el periodontograma como sub-módulo tipado dentro de `specialties` bajo permiso `specialtyTemplates` (o `clinicalProfile`/`encounters`) sin crear un permiso clínico adicional fuera de los 12 publicados? *(Recomendado: Sí, dentro de `specialties` sin alterar los 12 permisos publicados ni usar JSON genérico.)*
- **`D39` (`3C` `Plan A/B/C` sin finanzas):** ¿Modelamos `Plan A/B/C` como campos tipados opcionales en `care_plans` (`treatment_phase`, `alternative_group_id`, `alternative_label`, `is_selected_alternative`, `provisional_due_date`) manteniendo compatibilidad total con planes no odontológicos? *(Recomendado: Sí, opcionales en `care_plans` y estrictamente sin importes ni precios.)*
- **`D40` (`3D` Consentimientos informados `CON`):** ¿Extendemos `clinical_documents` con `document_type="informed_consent"` y prefijo secuencial `CON-YYYY-NNNNNN` usando los mismos permisos `clinicalDocumentsRead`/`clinicalDocumentsDraft` y PDF privado? *(Recomendado: Sí, reutilizando `clinical_documents` con PDF privado y exclusión total del Hub público.)*
