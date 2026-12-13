# P-20261206-01-specialty-clinical-research: Consolidar módulos clínicos de especialidades y Playbook en docs/

**Estado:** Completed (C01–C02 aceptados por el usuario el 2026-12-11)
**Fecha:** 2026-12-06
**Actualizado:** 2026-12-11
**Lista y evidencia:** [todo.md](todo.md)

## Encargo y resultado

Consolidar en la documentación oficial de `nightingale-api` (como **Fase 0** documental, de dominio, decisiones, preparación de datasets y estrategia de verificación) la investigación clínica registrada en el cuaderno de NotebookLM *Arquitectura del Software Médico Nightingale* (`e9fe6197-644a-450a-bd1a-e1579baaefbb`, 12 fuentes): **Pediatría** (paradigma cronológico-preventivo, Bloques 1–4 y Mapa), **Odontología** (paradigma topográfico-secuencial, Bloques 1–4 y Mapa), Síntesis General, Conclusiones, las 3 Ideas Adicionales, las 4 Líneas de Profundización y la Sinergia Agenda $\leftrightarrow$ Clínica.

Este encargo formaliza dos objetivos inseparables:

1. **Módulos clínicos completos y activables por cuenta (no plantillas de formularios):** Pediatría y Odontología se diseñan como módulos de dominio completos con estado longitudinal, cálculos, flujos de trabajo, trazabilidad y señales de seguridad —no como campos sueltos sobre `specialty_templates`— porque los dos primeros usuarios reales del sistema serán una pediatra y una odontóloga. Cada cuenta activa únicamente los módulos de especialidad o sub-especialidad que utiliza (un odontólogo ve Odontología; un pediatra ve Pediatría; un odontopediatra puede componer ambos sobre la base compartida del registro clínico). Desactivar un módulo oculta su captura activa sin borrar ni ocultar los registros históricos ya existentes.
2. **Precedente y Playbook de Módulos Clínicos de Especialidad:** dejar establecido un método formal reutilizable (investigación clínica $\rightarrow$ fronteras normativas $\rightarrow$ modelo longitudinal $\rightarrow$ mapa *extender vs. módulo nuevo* $\rightarrow$ estrategia de testing con oráculos y escenarios reales $\rightarrow$ validación de campo y especialidad de contraste) para incorporar futuras especialidades y sub-especialidades con rigor clínico.

Este plan es **solo documental en `nightingale-api`** (Fase 0). Conserva intactos [database-schema.md](../../docs/database-schema.md), [api-v1.md](../../docs/api-v1.md), los contratos exportados, el código fuente, las pruebas y los planes completados (`P-20261115-01-clinical-spec`, `P-20261117-05-clinical-stage-3`, `P-20261122-01-vademecum-read-api`, `P-20261117-03-patient-billing`, `P-20261117-04-clinical-documents`). Trabajo secuencial, sin delegación.

## Fuentes de verdad y precedencia

### Fuentes internas del proyecto

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/patient-clinical-record.md](../../docs/patient-clinical-record.md) (reglas de autoridad §1.1: `Acuerdo Axx`, `Propuesta de diseño`, `Pendiente Oxx`, `Referencia Fxx/Wxx`).
- [docs/clinical-documents.md](../../docs/clinical-documents.md) (`CD-D01`–`CD-D08`, exclusiones de §3.2).
- [docs/decisions.md](../../docs/decisions.md) (`D01`–`D30`, incluyendo `D29`–`D30` de documentos clínicos).
- [docs/patient-billing.md](../../docs/patient-billing.md) (separación estricta entre clínica y facturación).
- [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) (entregable consolidado de Fase 0).
- Cuaderno NotebookLM `Arquitectura del Software Médico Nightingale` (`e9fe6197-644a-450a-bd1a-e1579baaefbb`, 12 fuentes, consultable en línea con `nlm.exe`).

### Guías clínicas oficiales y oráculos de verificación externos

- **Antropometría y crecimiento:** OMS *Child Growth Standards* (0–5 años, tablas LMS por **días** y algoritmo oficial de colas extremas $|Z|>3$) + paquete oficial de verificación `WHO anthro` (CRAN/OMS); OMS *Growth Reference Data for 5–19 years*; CDC *Growth Charts* (2–20 años, archivos LMS CSV/XLS y macro oficial SAS/R); curvas de prematuros de **Fenton** (Universidad de Calgary); tablas normativas de presión arterial pediátrica por edad/sexo/talla de la **AAP (Flynn et al., Pediatrics 2017)**.
- **Preventivo e inmunizaciones:** *AAP Bright Futures Periodicity Schedule*; catálogo oficial **CDC CVX**, hojas **CDC VIS** y casos de prueba públicos de evaluación/forecasting **CDC CDSi** (*Clinical Decision Support for Immunization*).
- **Neurodesarrollo y tamizajes:** **M-CHAT-R/F** (Robins et al., verificando términos de licencia de uso clínico), hitos **CDC *Learn the Signs. Act Early.* (2022)**, **ASQ-3 / PEDS**, **PHQ-9A** y **Escala de Edimburgo (EPDS)**.
- **Odontología y Odontopediatría:** nomenclatura **ISO 3950 (FDI)**; **ADA SNODENT** y mapeo **CDT $\leftrightarrow$ CIE-10**; clasificación periodontal **AAP / EFP 2017**; Manual de Referencia de la **AAPD** (topes ponderales `mg/kg` de anestésicos locales y prevención por edad).
- **Modelado conceptual:** **HL7 FHIR R5** (`Observation`, `Immunization`, `Questionnaire`/`QuestionnaireResponse`, `CarePlan`, `MedicationRequest`, `DiagnosticReport`) y perfiles **HL7 US Core Pediatric Vital Signs / Growth** (como referencia conceptual, sin declarar conformidad FHIR).

## Decisiones y fronteras de partida

- **Fuente única física y HTTP:** No añadir tablas, columnas ni rutas a `database-schema.md` ni a `api-v1.md` mientras las capacidades permanezcan en Fase 0 o `Draft`.
- **Separación de finanzas:** Mantener fuera del dominio clínico presupuestos o cobros (pertenecen a `patient-billing.md`), conservando únicamente alternativas terapéuticas clínicas (`Plan A / B / C`).
- **Seis fronteras normativas y de arquitectura a formalizar como `SC-O01`–`SC-O06` (sin resolverlas por deducción):**
  1. **Activación y composición modular por cuenta (`SC-O01`):** `accounts` gobierna qué módulos de especialidad o sub-especialidad tiene habilitados cada cuenta (`pediatrics`, `dentistry`, sub-especialidades), aislando captura y UI activas y conservando en solo lectura los registros históricos si un módulo se desactiva.
  2. **Calculadora aritmética ponderal vs. Vademecum (`SC-O02`):** el Vademecum es **estrictamente una guía de referencia de solo lectura**; nunca se toman sus dosis como verdad automática ni se auto-prescribe desde él. El médico tiene **autoridad total** para elegir y escribir fármaco, dosis ponderal ($\text{mg/kg/día}$ o $\text{mg/kg/dosis}$), concentración comercial y techo máximo adulto, apoyado por una calculadora aritmética transparente y editable ($\text{ml}$ por toma, redondeo a $0.5\text{ ml}$, cálculo de frascos) confirmada explícitamente antes de emitir en `clinical_documents`.
  3. **Alertas informativas de seguridad vs. `A02` / `O11` (`SC-O03`):** señales visuales de alta señal clínica (cruce de $\ge 2$ carriles de percentil, regresión de hitos, vacunas vivas $<28\text{ días}$, ventana de rotavirus, cruce sistémico dental ante anticoagulantes, bifosfonatos, alergias o embarazo) sin emitir diagnósticos automáticos ni generar fatiga de alertas.
  4. **Entregables imprimibles y consentimientos vs. `CD-D06`/`D30` y Patient Hub (`SC-O04`):** distinguir claramente el flujo ya implementado de `clinical_documents` (récipes y órdenes con lectura privada del paciente bajo `CD-D06`) frente a consentimientos informados odontológicos con firma manuscrita y entregables educativos a padres/cuidadores (signos de alarma, guías anticipatorias, VIS), manteniendo prohibido filtrar contenido clínico a Hub público o WhatsApp/mensajería.
  5. **Módulos clínicos tipados vs. `O13` (`SC-O05`):** periodontograma de 6 puntos, cuestionarios puntuados, trazabilidad técnica por sesión y control de laboratorio dental son componentes tipados de dominio, no JSON clínico genérico ni plantillas libres.
  6. **Datasets LMS y catálogos con disponibilidad offline y gobernanza versionada (`SC-O06`):** tablas OMS/CDC/Fenton/CVX congeladas con versión, fecha de corte, licencia y huella SHA-256, evaluando su empaquetado como activos estáticos verificados tanto en API (autoridad) como en escritorio (consulta offline), con política de actualización versionada que nunca altere registros históricos.

## Orden y dependencias

Ejecución **estrictamente secuencial** (`T01` $\rightarrow$ `T02` $\rightarrow$ `C01` $\rightarrow$ `T03` $\rightarrow$ `T04` $\rightarrow$ `T05` $\rightarrow$ `C02`). El plan espejo en `nightingale` ([P-20261206-01-clinical-research-alignment](file:///C:/Users/Pedro/Documents/GitHub/nightingale/tasks/P-20261206-01-clinical-research-alignment/plan.md)) conserva sus checkpoints `C01`–`C02` abiertos para revisión conjunta tras `C02` de este plan.

```text
T01 (Auditoría cuaderno vs. docs/código vigente y mapa Extender vs. Módulo nuevo)
  └──► T02 (Playbook de Módulos + Activación por cuenta + Pediatría y Odontología en docs/specialty-clinical-domains.md)
         └──► C01 (Revisión de Playbook, modularidad y dominios base)
                └──► T03 (Las 3 Ideas Adicionales + Sinergia Agenda ↔ Clínica)
                       └──► T04 (Datasets/Oráculos + Estrategia de Testing Clínico + Verificación + Post-Implementación)
                              └──► T05 (Formalizar SC-O01–SC-O06, secuencia de Fases 1–4 e índices en docs/)
                                     └──► C02 (Revisión final y comprobación documental)
```

## Tareas y checkpoints

### Fase 0 · Consolidación documental, Playbook, testing y fronteras

- [x] **T01 · Auditar cobertura, brechas técnicas reales y mapa «Extender vs. Módulo nuevo»** (`documentation`, sin dependencia)
  - Verificado acceso real a las 12 fuentes del cuaderno vía `nlm.exe` y contrastadas contra `patient-clinical-record.md`, `clinical-documents.md`, `decisions.md` (`D01`–`D30`), `patient-billing.md` y el código vigente (`accounts`, `specialties`, `analytics`, `clinical_records`, `care_plans`, `medications`, `diagnostic_results`, `clinical_documents`, `vademecum`).
  - Documentadas las brechas técnicas verificadas en código: divergencia FDI temporal (`1..=5` en `odontogram.py` vs. `1..=8` en `dentistry.rs`), 5 mediciones vigentes vs. antropometría completa (`length`, `height` con salto `0.7 cm`, `head_circumference`, `respiratory_rate`), `age_months` truncado en `growth_cases.py`, 2 filas fixture en `references.py`, `specialty="dentistry"` cerrado en `templates.py`, ausencia de activación modular por cuenta en `accounts.py`, y mapa «Extender vs. Módulo nuevo».
- [x] **T02 · Formalizar el Playbook de Módulos Clínicos, la activación por cuenta y Pediatría/Odontología en `docs/specialty-clinical-domains.md`** (`documentation`, depende de T01)
  - Creado [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) con el Playbook reutilizable, el modelo de activación modular por cuenta, Pediatría Bloques 1–4 y Odontología Bloques 1–4, respetando §1.1 sin SQL ni rutas HTTP.

### C01 · Revisión del Playbook, activación modular y dominios base
- [x] Detenerse para revisión del usuario sobre el Playbook de especialidades, la activación modular por cuenta y la fidelidad clínica de Pediatría y Odontología (T01–T02). *(Aceptado por el usuario el 2026-12-11.)*

- [x] **T03 · Documentar las 3 Ideas Adicionales y Sinergia Agenda $\leftrightarrow$ Clínica** (`documentation`, depende de C01)
  - Incorporadas en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §7: alternativas `Plan A / B / C` en 5 fases sin finanzas, sub-especialidades internas, Odontopediatría (AAPD) y sinergia editable Agenda $\leftrightarrow$ Clínica.
- [x] **T04 · Documentar Datasets Oficiales, Estrategia de Testing Clínico, Verificación y Hoja de Ruta Post-Implementación** (`documentation`, depende de T03)
  - Incorporados en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §§8–9: inventario de datasets con licencia/SHA-256, testing en 4 capas con casos de oro, paridad contra oráculos (`WHO anthro`, `CDC SAS/R`, `CDC CDSi`), los 6 escenarios clínicos cronometrados y la hoja de ruta post-implementación.
- [x] **T05 · Formalizar `SC-O01`–`SC-O06`, secuencia de Fases 1–4 e indexación en `docs/`** (`documentation`, depende de T04)
  - Formalizados `SC-O01`–`SC-O06` y la secuencia de Fases 1–4 en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §10; enlazado desde [docs/patient-clinical-record.md](../../docs/patient-clinical-record.md) §13.3 y [docs/clinical-documents.md](../../docs/clinical-documents.md) §29.

### C02 · Revisión final del paquete documental
- [x] Comprobar cobertura de las 12 fuentes del cuaderno, enlaces relativos/anclas, `git diff --check` y ausencia de cambios fuera de documentación; entregar al usuario para aceptación de Fase 0 y apertura del primer plan de implementación. *(Aceptado por el usuario el 2026-12-11.)*

## Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Tratar las especialidades como formularios genéricos en `specialty_templates` | Alto | Exigir módulos tipados de dominio y separar explícitamente `specialty_templates` de `Periodontograma`, `Cuestionarios`, `Odontograma 3 capas` y `LMS`. |
| Confundir Vademecum con calculador/prescriptor automático de dosis | Alto | Fijar en `SC-O02` que Vademecum es solo referencia de lectura; la dosis la decide y confirma el médico sobre cálculo aritmético transparente. |
| Fatiga de alertas en consulta real | Medio | Limitar señales a eventos de alta señal clínica, nunca modales bloqueantes sin criterio médico, y validar tasa de descarte en Fase 4. |
| Dependencia de red para NotebookLM al ejecutar `T01` | Medio | Acceso verificado con `nlm.exe` sobre las 12 fuentes del cuaderno. |
| Deriva de contratos o duplicación física fuera de su fuente única | Alto | Prohibir SQL y rutas HTTP en `docs/specialty-clinical-domains.md`; mantener `database-schema.md` y `api-v1.md` intactos en Fase 0. |

## Preguntas abiertas

- ¿Confirmas la serie **`SC-O01`..`SC-O06`** para distinguir estas decisiones de `Oxx` (`patient-clinical-record.md`) y `CD-Oxx` (`clinical-documents.md`)?
- Una vez cerrada la Fase 0 y la Fase 1 (base común y activación modular), ¿con qué especialidad prefieres abrir implementación primero: **Fase 2 (Pediatría)** o **Fase 3 (Odontología)**?
- Para `SC-O04`, ¿los consentimientos informados odontológicos y entregables educativos a padres extenderán `clinical_documents` desde el inicio, o los entregables educativos partirán como PDF imprimible local?
