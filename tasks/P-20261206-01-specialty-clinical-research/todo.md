# Lista de tareas: P-20261206-01-specialty-clinical-research

**Plan:** [plan.md](plan.md)
**Estado del plan:** Completed (C01–C02 aceptados por el usuario el 2026-12-11)
**Actualizado:** 2026-12-11

---

## T01 · Auditar cobertura, brechas técnicas reales y mapa «Extender vs. Módulo nuevo»

**Estado:** Done
**Propietario:** Documentación API
**Descripción:** Consultar las 12 fuentes del cuaderno NotebookLM *Arquitectura del Software Médico Nightingale* mediante `nlm.exe` y contrastarlas sistemáticamente frente a `docs/patient-clinical-record.md`, `docs/clinical-documents.md`, `docs/decisions.md` (`D01`–`D30`), `docs/patient-billing.md` y los módulos vigentes (`accounts`, `specialties`, `analytics`, `clinical_records`, `care_plans`, `medications`, `diagnostic_results`, `clinical_documents`, `vademecum`), generando la matriz de cobertura, brechas técnicas reales y clasificación «Extender existente vs. Módulo tipado nuevo».
**Entradas:** 12 fuentes del cuaderno `e9fe6197-644a-450a-bd1a-e1579baaefbb`; documentación y código de dominio en `nightingale-api` (y referencia de paridad `dentistry.rs` en escritorio).
**Aceptación:**
- [x] Cada bloque (Pediatría 1–4, Odontología 1–4), las 3 ideas adicionales y las 4 líneas de profundización aparecen mapeados con estado explícito (`Cubierto`, `Extender módulo existente`, `Módulo nuevo`, `Brecha C11/C12`, `Frontera normativa SC-Oxx`).
- [x] Quedan documentadas las brechas técnicas verificadas hoy en código: divergencia FDI temporal (`1..=5` en `odontogram.py` vs. `1..=8` en `dentistry.rs`), 5 mediciones vigentes vs. antropometría completa (`length`, `height` con salto `0.7 cm`, `head_circumference`, `respiratory_rate`), `age_months` truncado en `growth_cases.py` frente a edad en días, 2 filas fixture en `references.py`, `specialty="dentistry"` cerrado en `templates.py` y ausencia de activación modular por cuenta en `accounts.py`.
- [x] No se modifican `database-schema.md`, `api-v1.md` ni código ejecutable.

**Comprobación:**
- [x] Acceso real verificado a las 12 fuentes del cuaderno vía `nlm.exe`.
- [x] Revisión cruzada de rutas y símbolos citados contra archivos leídos en el repositorio.
- [x] `git status --short` sin cambios en código ni esquema.

**Evidencia:** Matriz de cobertura y brechas registrada en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §2.

**Dependencias:** Ninguna

---

## T02 · Formalizar Playbook de Módulos Clínicos, activación por cuenta y dominios base

**Estado:** Done
**Propietario:** Documentación API
**Descripción:** Redactar `docs/specialty-clinical-domains.md` recogiendo: (a) el **Playbook reutilizable de Módulos Clínicos** (criterios para distinguir módulo completo vs. plantilla, pasos de investigación $\rightarrow$ dominio longitudinal $\rightarrow$ pruebas con oráculos $\rightarrow$ validación de campo para futuras especialidades y sub-especialidades), (b) el **modelo de activación y composición modular por cuenta** (`pediatrics`, `dentistry`, composición Odontopediatría, ocultamiento de captura y preservación en solo lectura al desactivar), y (c) el dominio clínico fiel de **Pediatría (Bloques 1–4)** y **Odontología (Bloques 1–4)**, manteniendo estrictamente las etiquetas de autoridad (`Propuesta de diseño`, `Referencia`, `Pendiente SC-Oxx`).
**Entradas:** T01; fuentes de Pediatría, Odontología, Análisis de Nightingale y Síntesis del cuaderno.
**Aceptación:**
- [x] Define el Playbook reutilizable y la arquitectura de activación modular por cuenta sin obligar a un odontólogo a ver Pediatría ni viceversa.
- [x] Cubre los 4 bloques de Pediatría: antropometría LMS en días y edad corregida `<37 sem` hasta 24 meses, salto `0.7 cm` longitud/talla, velocidad `g/día` y cruce de carriles, signos vitales por edad y PA por talla; inmunizaciones (`CVX`, lote/vencimiento/sitio, público vs. privado, intervalos mínimos, *catch-up* sin reinicio, 28 días en vivas, ventana rotavirus); neurodesarrollo en 4 esferas + banderas rojas + tamizajes puntuados (`ASQ-3`, `M-CHAT-R/F`, `PHQ-9A`, `Edimburgo`) + sensoriales/neonatales; dosificación ponderal aritmética editable (`mg/kg/día` $\rightarrow$ `ml`, techo adulto, redondeo `0.5 ml`, frascos, contraindicaciones por edad) con Vademecum solo como referencia; entregables a padres.
- [x] Cubre los 4 bloques de Odontología: odontograma en 3 capas temporales + FDI + dentición mixta + 5 caras + estado radicular; periodontograma de 6 puntos con NIC/BOP/furca/movilidad; plan terapéutico en 5 fases biológicas; trazabilidad técnica por sesión y laboratorio dental; imagenología tipada; consentimientos informados y cruce sistémico (alergias, embarazo, anticoagulantes, bifosfonatos).
- [x] Ninguna sección define tablas SQL ni rutas HTTP.

**Comprobación:**
- [x] Verificar enlaces internos y fuentes externas citadas.
- [x] `git diff --check` sin errores de formato.

**Evidencia:** Redactado en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §§3–6.

**Dependencias:** T01

---

## C01 · Revisión del Playbook, activación modular y dominios base

**Estado:** Done (aceptado por el usuario el 2026-12-11)
**Criterio:** Presentar `docs/specialty-clinical-domains.md` (Playbook, activación por cuenta, Pediatría y Odontología) al usuario para aceptar la fidelidad clínica y la separación entre módulos completos y plantillas.

---

## T03 · Documentar las 3 Ideas Adicionales y Sinergia Agenda $\leftrightarrow$ Clínica

**Estado:** Done
**Propietario:** Documentación API
**Descripción:** Añadir a `docs/specialty-clinical-domains.md` el análisis funcional de las 3 ideas adicionales y la sinergia transversal Agenda $\leftrightarrow$ Clínica: (1) planes terapéuticos en 5 fases con alternativas clínicas `Plan A / B / C` y seguimiento de provisionales sin mezclar facturación, (2) sub-especialidades internas (Ortodoncia, Endodoncia, Neonatología/Fenton, Adolescencia), (3) intersección clínica de Odontopediatría (dentición mixta + tope ponderal `mg/kg` de anestésicos locales + prevención por edad), y (4) ciclo Agenda $\leftrightarrow$ Clínica con sugerencias editables y apertura contextual.
**Entradas:** C01; `Síntesis General, Conclusiones y Líneas de Profundización` del cuaderno; `docs/patient-billing.md`.
**Aceptación:**
- [x] Idea 1 modela alternativas clínicas (`Propuesto` $\rightarrow$ `Aprobado` $\rightarrow$ `En proceso` $\rightarrow$ `Terminado` / `Interrumpido`) apoyándose conceptualmente en `care_plans` (`CarePlan`/`ServiceRequest`), sin mezclar precios ni cobros.
- [x] Idea 2 detalla flujos diferenciales de Ortodoncia, Endodoncia, Neonatología (Fenton y tamizajes) y Adolescencia (IMC, Tanner, HEADSSS/PHQ-9A).
- [x] Idea 3 documenta Odontopediatría (dentición mixta `51–85` + `11–48`, tope ponderal `mg/kg` de anestésicos locales y prevención) citando AAPD.
- [x] Sinergia Agenda $\leftrightarrow$ Clínica respeta `A02` y `O02`/`O03` (sugerencia editable con confirmación explícita, sin reservas automáticas ni copia clínica a `appointment_histories`).

**Comprobación:**
- [x] Verificación de enlaces externos (FHIR `CarePlan`, Fenton, AAPD) y consistencia con `patient-clinical-record.md` y `patient-billing.md`.

**Evidencia:** Redactado en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §7.

**Dependencias:** C01

---

## T04 · Documentar Datasets Oficiales, Estrategia de Testing Clínico, Verificación y Post-Implementación

**Estado:** Done
**Propietario:** Documentación API
**Descripción:** Incorporar en `docs/specialty-clinical-domains.md`: (1) inventario oficial de datasets LMS y catálogos (`OMS 0–5y días`, `OMS 5–19y`, `CDC 2–20y`, `Fenton`, `AAP BP 2017`, `CDC CVX/VIS`, `ADA SNODENT/CDT`, `AAP Bright Futures`) con requisitos de versión, licencia y SHA-256; (2) estrategia de testing en 4 capas (exactitud matemática/clínica con casos de oro, integridad temporal en PostgreSQL real, offline/Outbox/permisos, privacidad/Hub); (3) compuertas de verificación contra oráculos (`WHO anthro`, `CDC SAS/R`, `CDC CDSi`) y los 6 escenarios clínicos simulados cronometrados (*Prueba del Consultorio*); y (4) hoja de ruta post-implementación (validación de campo con especialistas, 3ra especialidad de contraste —Control Prenatal o Crónicos— y gobernanza de actualización versionada).
**Entradas:** T03; `Síntesis General` y `Análisis de Nightingale` del cuaderno.
**Aceptación:**
- [x] Cada dataset/catálogo incluye fuente oficial verificable, requisitos de licencia y exigencia de SHA-256 sin alteración retroactiva de historia clínica.
- [x] La estrategia de testing cubre explícitamente: prematuro `<37 sem` y corte 24m, salto `0.7 cm`, colas $|Z|>3$, techo dosis adulto, redondeo `0.5 ml`, contraindicaciones por edad, catch-up sin reinicio, vacunas vivas `<28d`, rotavirus, FDI temporal `1..=5`, NIC periodontal, provisionales abandonados y cruce sistémico.
- [x] Quedan definidos los oráculos matemáticos de contraste y los 6 escenarios clínicos cronometrados previos al cierre de implementación.
- [x] Queda documentado el protocolo post-implementación (campo + 3ra especialidad de contraste + gobernanza).

**Comprobación:**
- [x] Revisar enlaces oficiales y consistencia con `O02`, `O03`, `O11`, `D29`–`D30`.

**Evidencia:** Redactado en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §§8–9.

**Dependencias:** T03

---

## T05 · Formalizar `SC-O01`–`SC-O06`, secuencia de Fases 1–4 e indexación en `docs/`

**Estado:** Done
**Propietario:** Documentación API
**Descripción:** Consolidar al cierre de `docs/specialty-clinical-domains.md` las 6 fronteras normativas `SC-O01`–`SC-O06`, la secuencia recomendada de planes de implementación sucesores (**Fase 1:** Activación modular + paridad `C11`/`C12` + base antropométrica/LMS; **Fase 2:** Pediatría `2A–2D`; **Fase 3:** Odontología `3A–3D`; **Fase 4:** Odontopediatría + Sinergia Agenda $\leftrightarrow$ Clínica + validación de campo) y enlazar `docs/specialty-clinical-domains.md` desde `docs/patient-clinical-record.md` y `docs/clinical-documents.md` sin alterar acuerdos cerrados ni el esquema físico.
**Entradas:** T04; `AGENTS.md`; `docs/decisions.md`.
**Aceptación:**
- [x] Cada `SC-O01`–`SC-O06` identifica la regla vigente afectada (`A02`, `O11`, `O13`, `CD-D06`, `D29`–`D30`, `vademecum`), el conflicto potencial y la condición exacta para aprobar una decisión en `decisions.md` (`D31+`).
- [x] Fija la secuencia de Fases 1–4 como guía para los planes ejecutables posteriores sin abrir carpetas `tasks/` prematuras.
- [x] `docs/patient-clinical-record.md` y `docs/clinical-documents.md` enlazan el nuevo documento como referencia futura sin reinterpretar sus alcances aprobados.

**Comprobación:**
- [x] Comprobación de enlaces locales y `git diff --check`.
- [x] Revisión de `git status --short` confirmando alcance exclusivamente documental.

**Evidencia:** Formalizado en [docs/specialty-clinical-domains.md](../../docs/specialty-clinical-domains.md) §10 e indexado en [docs/patient-clinical-record.md](../../docs/patient-clinical-record.md) §13.3 y [docs/clinical-documents.md](../../docs/clinical-documents.md) §29.

**Dependencias:** T04

---

## C02 · Revisión final del paquete documental

**Estado:** Done (aceptado por el usuario el 2026-12-11)
**Criterio:** Entregar `docs/specialty-clinical-domains.md`, la matriz de cobertura de las 12 fuentes, el mapa *Extender vs. Módulo nuevo*, los pendientes `SC-O01`–`SC-O06` y la evidencia (`git diff --check`, enlaces) para aceptación del usuario antes de abrir los planes de implementación de Fases 1–4.
