# Lista de tareas: P-20261206-01-specialty-clinical-research

**Plan:** [plan.md](plan.md)  
**Estado del plan:** Draft  
**Actualizado:** 2026-12-06

---

## T01 · Auditar cobertura y brechas entre el cuaderno y `docs/` / código vigente

**Estado:** Todo  
**Propietario:** Documentación API  
**Descripción:** Revisar sistemáticamente las 12 fuentes del cuaderno NotebookLM *Arquitectura del Software Médico Nightingale* frente a `docs/patient-clinical-record.md`, `docs/clinical-documents.md`, `docs/decisions.md`, `docs/patient-billing.md` y los módulos vigentes (`specialties`, `analytics`, `clinical_records`, `care_plans`, `medications`, `diagnostic_results`, `vademecum`), generando la matriz de cobertura, brechas de `C11`/`C12`, alcance nuevo y conflictos normativos.  
**Entradas:** 12 fuentes del cuaderno `e9fe6197-644a-450a-bd1a-e1579baaefbb`; documentación y código de dominio en `nightingale-api`.  
**Aceptación:**
- [ ] Cada bloque (Pediatría 1–4, Odontología 1–4), las 3 ideas adicionales y las 4 líneas de profundización aparecen mapeados con estado explícito (`Cubierto`, `Brecha C11/C12`, `Alcance futuro`, `Conflicto normativo`).
- [ ] Queda identificada la divergencia actual de validación FDI temporal (`1..=5` en API vs. `1..=8` en escritorio) y los fixtures LMS de `references.py`.
- [ ] No se modifican `database-schema.md`, `api-v1.md` ni código ejecutable.

**Comprobación:**
- [ ] Revisión cruzada de referencias contra archivos leídos en el repositorio.
- [ ] `git status --short` sin cambios en código ni esquema.

**Dependencias:** Ninguna

---

## T02 · Documentar Pediatría profunda y Odontología profunda

**Estado:** Todo  
**Propietario:** Documentación API  
**Descripción:** Redactar `docs/specialty-clinical-domains.md` recogiendo de forma estructurada y fiel todo el dominio clínico de Pediatría (Bloques 1–4) y Odontología (Bloques 1–4) del cuaderno, manteniendo estrictamente las etiquetas de autoridad (`Propuesta de diseño`, `Referencia`, `Pendiente`) y las fronteras de `A02` y `O13`.  
**Entradas:** T01; fuentes de Pediatría y Odontología del cuaderno.  
**Aceptación:**
- [ ] Cubre los 4 bloques de Pediatría: antropometría LMS y edad corregida, inmunizaciones (intervalos/vivas/catch-up/lote-sitio), neurodesarrollo en 4 esferas y tamizajes (ASQ-3, M-CHAT-R, PHQ-9, Edimburgo), dosificación ponderal y entregables a padres.
- [ ] Cubre los 4 bloques de Odontología: odontograma en 3 capas temporales + FDI + 5 caras, periodontograma de 6 puntos, plan terapéutico en 5 fases, trazabilidad técnica por sesión y laboratorio dental, imagenología tipada, consentimientos informados y cruce sistémico.
- [ ] Ninguna sección define tablas SQL ni rutas HTTP.

**Comprobación:**
- [ ] Verificar enlaces internos y fuentes externas citadas.
- [ ] `git diff --check` sin errores de formato.

**Dependencias:** T01

---

## C01 · Revisión de la base clínica de Pediatría y Odontología

**Estado:** Todo  
**Criterio:** Detener la ejecución tras T02 y presentar `docs/specialty-clinical-domains.md` (secciones de Pediatría y Odontología) al usuario para validar fidelidad clínica y clasificación respecto al alcance vigente antes de redactar extensiones.

---

## T03 · Documentar las 3 Ideas Adicionales de la Síntesis

**Estado:** Todo  
**Propietario:** Documentación API  
**Descripción:** Añadir a `docs/specialty-clinical-domains.md` el análisis funcional de las 3 ideas adicionales surgidas en la síntesis: (1) planes terapéuticos estructurados por alternativas (Plan A/B/C) separados de facturación, (2) sub-especialidades internas (Ortodoncia, Endodoncia, Neonatología/Fenton, Adolescencia) y (3) la intersección de Odontopediatría.  
**Entradas:** C01; `Síntesis General, Conclusiones y Líneas de Profundización` del cuaderno; `docs/patient-billing.md`.  
**Aceptación:**
- [ ] Idea 1 modela alternativas clínicas (`Propuesto` $\rightarrow$ `Aprobado` $\rightarrow$ `En proceso` $\rightarrow$ `Terminado`) apoyándose conceptualmente en `care_plans` y `CarePlan`/`ServiceRequest`, sin mezclar costos.
- [ ] Idea 2 detalla datos y flujos diferenciales de Ortodoncia, Endodoncia, Neonatología (Fenton y tamizajes) y Adolescencia (IMC, Tanner, HEADSSS/PHQ-9).
- [ ] Idea 3 documenta Odontopediatría (dentición mixta 51–85 + permanentes, tope ponderal de anestésicos locales en $\text{mg/kg}$ y prevención por edad) citando AAPD.

**Comprobación:**
- [ ] Verificación de enlaces externos (FHIR `CarePlan`, Fenton, AAPD) y consistencia con `patient-clinical-record.md`.

**Dependencias:** C01

---

## T04 · Documentar las 4 Líneas de Profundización y Sinergia Agenda $\leftrightarrow$ Clínica

**Estado:** Todo  
**Propietario:** Documentación API  
**Descripción:** Incorporar en `docs/specialty-clinical-domains.md` el detalle accionable de las 4 líneas de profundización de la síntesis (datasets LMS OMS/CDC y catálogos CVX/SNODENT/CDT/CIE-10; 3ra especialidad de contraste; biblioteca de entregables validados; protocolo de validación de campo con especialistas) junto con el patrón transversal de sinergia Agenda $\leftrightarrow$ Clínica.  
**Entradas:** T03; `Síntesis General` y `Análisis de Nightingale` del cuaderno.  
**Aceptación:**
- [ ] Cada una de las 4 líneas incluye propósito, referencias oficiales verificables, criterios de validación (incluyendo licencia/hash para tablas LMS y control de fatiga de alertas) y qué patrón arquitectónico busca validar.
- [ ] La sinergia Agenda $\leftrightarrow$ Clínica respeta `A02` y `O02`/`O03` (sugerencia editable y confirmación explícita, sin reservas automáticas ni copia de datos clínicos a `appointment_histories`).

**Comprobación:**
- [ ] Revisar enlaces y consistencia con `O02`, `O03` y `O11`.

**Dependencias:** T03

---

## T05 · Registrar `SC-Oxx` pendientes, fronteras normativas e indexación en `docs/`

**Estado:** Todo  
**Propietario:** Documentación API  
**Descripción:** Consolidar al cierre de `docs/specialty-clinical-domains.md` las decisiones abiertas `SC-Oxx` para las 5 fronteras normativas (calculadora ponderal, alertas informativas vs. diagnóstico automático, entregables PDF vs. Hub/WhatsApp, módulos tipados vs. `O13`, referencia online vs. offline) y añadir enlaces de navegación desde `docs/patient-clinical-record.md` y `docs/clinical-documents.md` sin modificar acuerdos ya cerrados.  
**Entradas:** T04; `AGENTS.md`; `docs/decisions.md`.  
**Aceptación:**
- [ ] Cada frontera normativa identifica la regla vigente afectada, el conflicto potencial y la condición exacta para aprobar un cambio futuro en `decisions.md`.
- [ ] `docs/patient-clinical-record.md` y `docs/clinical-documents.md` enlazan el nuevo documento como referencia de dominio futura sin reinterpretar sus alcances aprobados.
- [ ] Todos los enlaces relativos en `docs/` y `tasks/` resuelven correctamente.

**Comprobación:**
- [ ] Comprobación de enlaces locales y `git diff --check`.
- [ ] Revisión de `git status --short` confirmando alcance exclusivamente documental.

**Dependencias:** T04

---

## C02 · Revisión final del documento consolidado

**Estado:** Todo  
**Criterio:** Entregar el documento consolidado, la matriz de cobertura de las 12 fuentes del cuaderno, la lista de pendientes `SC-Oxx` y la evidencia de comprobación documental (`git diff --check`, enlaces) para aceptación del usuario.
