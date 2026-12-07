# P-20261206-01-specialty-clinical-research: Consolidar investigación clínica de especialidades en docs/

**Estado:** Draft  
**Fecha:** 2026-12-06  
**Actualizado:** 2026-12-06  
**Lista y evidencia:** [todo.md](todo.md)

## Encargo y resultado

Consolidar en la documentación oficial de `nightingale-api` toda la investigación clínica registrada en el cuaderno de NotebookLM *Arquitectura del Software Médico Nightingale* (Pediatría Bloques 1–4 y Mapa, Odontología Bloques 1–4 y Mapa, Síntesis General, Conclusiones, las 3 Ideas Adicionales y las 4 Líneas de Profundización), dejándola estructurada como referencia de dominio, propuestas de diseño y decisiones abiertas (`Oxx`) listas para futuras aprobaciones.

Este encargo es **solo documental en `nightingale-api`**. Conserva intactos [database-schema.md](../../docs/database-schema.md), [api-v1.md](../../docs/api-v1.md), los contratos exportados, el código fuente, las pruebas y los planes vigentes/aprobados (`P-20261117-03-patient-billing`, `P-20261117-04-clinical-documents`) y completados (`P-20261115-01-clinical-spec`, `P-20261117-05-clinical-stage-3`, `P-20261122-01-vademecum-read-api`). Trabajo secuencial, sin delegación.

## Fuentes de verdad y precedencia

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/patient-clinical-record.md](../../docs/patient-clinical-record.md) (reglas de autoridad §1.1: `Acuerdo Axx`, `Propuesta de diseño`, `Pendiente Oxx`, `Referencia Fxx/Wxx`).
- [docs/clinical-documents.md](../../docs/clinical-documents.md) (`CD-D01`–`CD-D08`, exclusiones de §3.2).
- [docs/decisions.md](../../docs/decisions.md) (`D01`–`D28`).
- [docs/patient-billing.md](../../docs/patient-billing.md) (separación entre clínica y facturación).
- Cuaderno NotebookLM `Arquitectura del Software Médico Nightingale` (`e9fe6197-644a-450a-bd1a-e1579baaefbb`, 12 fuentes).

## Decisiones y fronteras de partida

- **Fuente única física y HTTP:** No añadir tablas, columnas ni rutas a `database-schema.md` ni a `api-v1.md` mientras las capacidades permanezcan en fase de investigación o `Draft`.
- **Separación de finanzas:** Mantener fuera del dominio clínico los presupuestos o cobros (pertenecen a `patient-billing.md`), conservando únicamente las alternativas terapéuticas clínicas (`Plan A / B / C`).
- **Fronteras normativas a registrar explícitamente sin resolver por deducción:**
  1. Calculadora ponderal ($\text{mg/kg/día} \rightarrow \text{ml}$) frente a la exclusión actual de cálculo/recomendación de dosis en `clinical-documents.md` §3.2 y reglas de `vademecum`.
  2. Alertas visuales (cruce de carriles, red flags, intervalos de vacunas, cruce sistémico en odontología) frente a `A02` y `O11` (sin diagnóstico o decisión automática).
  3. Entregables a padres/cuidadores (signos de alarma, guías anticipatorias, VIS) como PDF imprimible local frente a la prohibición de contenido clínico en Patient Hub y WhatsApp/mensajería.
  4. Estructuras especializadas (periodontograma, cuestionarios con puntaje, laboratorio dental) como módulos tipados frente a `O13` (sin editor libre ni JSON clínico genérico).
  5. Tablas de referencia online vs. disponibilidad offline en escritorio.

## Orden y dependencias

```text
T01 (Auditoría cuaderno vs. API/docs actuales)
  ├──► T02 (Pediatría y Odontología profundas en docs/specialty-clinical-domains.md)
  │      └──► C01 (Revisión de bloques clínicos base)
  │             ├──► T03 (Las 3 Ideas Adicionales: Plan A/B/C, Sub-especialidades, Odontopediatría)
  │             └──► T04 (Las 4 Líneas de Profundización + Sinergia Agenda ↔ Clínica)
  │                    └──► T05 (Registro de SC-Oxx pendientes, conflictos e índices en docs/)
  │                           └──► C02 (Revisión final y comprobación documental)
```

## Tareas y checkpoints

### Fase 1 · Auditoría y dominios clínicos principales

- [ ] **T01 · Auditar cobertura y brechas entre el cuaderno y `docs/` / código vigente** (`documentation`, sin dependencia)
  - Contrastar las 12 fuentes del cuaderno contra `patient-clinical-record.md`, `clinical-documents.md`, `specialties`, `analytics`, `clinical_records`, `care_plans`, `medications`, `diagnostic_results` y `vademecum`.
  - Clasificar cada requisito en: cubierto en `api-v1.3`, brecha de `C11`/`C12` del escritorio, alcance futuro nuevo o conflicto normativo.
- [ ] **T02 · Documentar Pediatría profunda y Odontología profunda** (`documentation`, depende de T01)
  - Crear `docs/specialty-clinical-domains.md` con secciones de `Propuesta de diseño` y `Referencia` para Pediatría (Bloques 1–4: LMS, edad corregida, velocidad/carriles, signos vitales por edad/talla, vacunación e intervalos, neurodesarrollo/tamizajes, dosificación ponderal, entregables) y Odontología (Bloques 1–4: odontograma 3 capas, periodontograma 6 puntos, 5 fases, trazabilidad por sesión, laboratorio dental, imagenología tipada, consentimientos, cruce sistémico).

### C01 · Revisión de la base clínica de Pediatría y Odontología
- [ ] Detenerse para revisión del usuario sobre fidelidad clínica de T01–T02 y separación clara entre lo existente y lo propuesto.

### Fase 2 · Ideas adicionales, profundización y decisiones abiertas

- [ ] **T03 · Documentar las 3 Ideas Adicionales de la Síntesis** (`documentation`, depende de C01)
  - Incorporar en `docs/specialty-clinical-domains.md`: (1) Planes terapéuticos estructurados por alternativas (Plan A/B/C sin finanzas sobre `CarePlan`/`ServiceRequest`), (2) Sub-especialidades internas (Ortodoncia, Endodoncia, Neonatología/Fenton, Adolescencia), y (3) Intersección clínica Odontopediatría.
- [ ] **T04 · Documentar las 4 Líneas de Profundización y Sinergia Agenda $\leftrightarrow$ Clínica** (`documentation`, depende de T03)
  - Incorporar: (1) Datasets oficiales LMS OMS/CDC y catálogos (`CVX`, `SNODENT`/`CDT`, `CIE-10/11`) con requisitos de licencia/hash, (2) Protocolo de 3ra especialidad de contraste (Obstetricia prenatal / Crónicos), (3) Biblioteca de entregables validados (Bright Futures, CDC VIS, consentimientos), (4) Guión de validación de campo con especialistas (cuellos de botella y fatiga de alertas), y (5) Sinergia Agenda $\leftrightarrow$ Clínica.
- [ ] **T05 · Registrar `SC-Oxx` pendientes, fronteras normativas e indexación en `docs/`** (`documentation`, depende de T04)
  - Formalizar los pendientes `SC-O01`–`SC-O06` con las 5 fronteras normativas y enlazar `docs/specialty-clinical-domains.md` desde `docs/patient-clinical-record.md` y `docs/clinical-documents.md`, sin alterar decisiones cerradas ni el esquema físico.

### C02 · Revisión final del documento consolidado
- [ ] Comprobar cobertura de las 12 fuentes del cuaderno, enlaces relativos/anclas, `git diff --check` y ausencia de cambios fuera de documentación; entregar al usuario para revisión y eventual traslado a planes de implementación o `decisions.md`.

## Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Confundir propuestas de investigación con contratos ya aprobados | Alto | Etiquetar explícitamente cada sección con `Propuesta de diseño`, `Pendiente SC-Oxx` o `Referencia externa`, siguiendo `patient-clinical-record.md` §1.1. |
| Mezclar alcance de `P-20261117-04` (récipes/órdenes) con nuevos entregables educativos | Medio | Referenciar `clinical-documents.md` como base futura sin reabrir ni editar sus decisiones `CD-D01`–`CD-D08`. |
| Duplicar reglas físicas o contratos HTTP fuera de su fuente única | Alto | Prohibir definiciones de tablas SQL o rutas en `specialty-clinical-domains.md`. |

## Preguntas abiertas

- ¿Qué identificador/rango prefieres para los pendientes de este documento (`SC-O01`..`SC-Oxx`) para distinguirlos de `Oxx` de `patient-clinical-record.md` y `CD-Oxx` de `clinical-documents.md`?
- Al aprobar este plan, ¿deseas mantener como fuera de alcance las alertas automáticas de prescripción/interacciones o evaluar una excepción acotada para calculadora aritmética ponderal confirmada por el médico?
