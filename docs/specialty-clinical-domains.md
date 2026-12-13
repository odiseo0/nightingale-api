# Dominios clínicos de especialidades y Playbook de Módulos

**Versión:** 0.1
**Fecha:** 2026-12-11
**Estado:** Fase 0 documental (`Propuesta de diseño` y `Pendiente SC-O01`–`SC-O06`). No autoriza migraciones, cambios de contrato HTTP ni implementación sin un plan aprobado por fase.
**Plan propietario:** [P-20261206-01-specialty-clinical-research](../tasks/P-20261206-01-specialty-clinical-research/plan.md)

## 1. Propósito, autoridad y relación con fuentes vigentes

Este documento consolida la investigación clínica de las 12 fuentes del cuaderno NotebookLM *Arquitectura del Software Médico Nightingale* (`e9fe6197-644a-450a-bd1a-e1579baaefbb`) para **Pediatría** y **Odontología**, establece el **modelo de activación modular por cuenta** y fija el **Playbook de Módulos Clínicos de Especialidad** como precedente reutilizable para futuras especialidades y sub-especialidades.

Sus reglas de autoridad siguen estrictamente [registro clínico y seguimiento del paciente](patient-clinical-record.md) (§1.1):

- **Acuerdo Axx / Dxx / CD-Dxx:** decisiones ya aprobadas en [patient-clinical-record.md](patient-clinical-record.md), [decisions.md](decisions.md) (`D01`–`D30`) y [clinical-documents.md](clinical-documents.md).
- **Propuesta de diseño:** desarrollo funcional y de dominio aquí documentado; no equivale a un contrato físico o HTTP aprobado.
- **Pendiente `SC-O01`–`SC-O06`:** fronteras normativas que requieren decisión explícita antes de implementar la fase afectada.
- **Referencia externa:** estándares clínicos y guías oficiales (OMS, CDC, Fenton, AAP, AAPD, ISO 3950, ADA SNODENT/CDT, AAP/EFP 2017, HL7 FHIR R5).

Este documento **no define tablas SQL, columnas ni rutas HTTP**. [database-schema.md](database-schema.md) conserva la única fuente física; [api-v1.md](api-v1.md) conserva el contrato HTTP vigente; [contracts.md](contracts.md) fija la propiedad de contratos; [architecture.md](architecture.md) fija la arquitectura hexagonal por componentes; [patient-billing.md](patient-billing.md) conserva la separación estricta entre clínica y finanzas. Los planes completados (`P-20261115-01-clinical-spec`, `P-20261117-03-patient-billing`, `P-20261117-04-clinical-documents`, `P-20261117-05-clinical-stage-3`, `P-20261122-01-vademecum-read-api`) conservan su alcance sin reapertura.

---

## 2. Auditoría de cobertura, brechas verificadas y mapa «Extender vs. Módulo nuevo» (`T01`)

### 2.1 Cobertura de las 12 fuentes del cuaderno NotebookLM

| # | Fuente del cuaderno (`e9fe6197-644a-450a-bd1a-e1579baaefbb`) | Clasificación en Nightingale | Destino en Fase 1–4 |
|---|---|---|---|
| 1 | `Análisis de Nightingale` | Base conceptual: módulos longitudinales vs. formularios, ciclo Agenda $\leftrightarrow$ Clínica | §3, §4, §7 |
| 2 | `Pediatría - Mapa General del Dominio Clínico` | Paradigma cronológico-preventivo, flujo dual Niño Sano vs. Morbilidad | §5 |
| 3 | `Pediatría - Bloque 1: Antropometría, Curvas y Nutrición` | Extender `measurements` + `analytics`; brecha `C12` + `SC-O03`/`SC-O06` | §5.1, Fase 1–2A |
| 4 | `Pediatría - Bloque 2: Inmunizaciones y Lógica de Esquemas` | Extender `immunizations` + nuevo motor inmunológico de reglas | §5.2, Fase 2B |
| 5 | `Pediatría - Bloque 3: Neurodesarrollo, Tamizajes y Protocolos por Edad` | Módulo tipado nuevo (`O13`/`SC-O05`) + `SC-O03` | §5.3, Fase 2C |
| 6 | `Pediatría - Bloque 4: Prescripción Pediátrica y Entregables a los Padres` | Extender `clinical_documents` + `SC-O02` (Vademecum solo guía) + `SC-O04` | §5.4, Fase 2D |
| 7 | `Odontología - Mapa General del Dominio Clínico` | Paradigma topográfico-secuencial en 5 fases sin finanzas clínicas | §6 |
| 8 | `Odontología - Bloque 1: Odontograma y Periodontograma` | Extender `specialties/odontogram` (3 capas, mixta) + módulo nuevo Periodontograma (`SC-O05`) | §6.1, Fase 3A–3B |
| 9 | `Odontología - Bloque 2: Plan de Tratamiento Clínico por Fases y Seguimiento` | Extender `care_plans` (5 fases, Plan A/B/C, provisionales) separado de `patient-billing.md` | §6.2, §7.1, Fase 3C |
| 10 | `Odontología - Bloque 3: Protocolo Clínico por Sesión y Trazabilidad de Materiales` | Módulo tipado nuevo (evolución técnica dental + laboratorio dental ligado a citas) | §6.3, Fase 3D |
| 11 | `Odontología - Bloque 4: Imagenología, Consentimientos y Farmacología` | Extender `diagnostic_results` + `clinical_documents` (`SC-O04`) + cruce sistémico (`SC-O03`) | §6.4, Fase 3D |
| 12 | `Síntesis General, Conclusiones y Líneas de Profundización` | 3 Ideas Adicionales, 4 Líneas de Profundización, testing/oráculos y post-implementación | §7, §8, §9 |

### 2.2 Brechas técnicas verificadas en el código vigente

| Componente y archivo | Comportamiento verificado hoy | Brecha / riesgo real |
|---|---|---|
| `specialties` (`odontogram.py`: `_valid_fdi`) vs. escritorio (`dentistry.rs`: `valid_tooth_fdi`) | API valida `1..=5` en cuadrantes temporales `5..=8`; escritorio valida `(1..=8).contains(&quadrant) && (1..=8).contains(&tooth)`. | **Bug real de paridad:** escritorio permite guardar piezas temporales inválidas (`56–58`) que API rechaza al sincronizar. |
| `clinical_records` (`measurements.py`: `MeasurementKind`) | Solo 5 tipos: `weight`, `temperature`, `oxygen_saturation`, `heart_rate`, `blood_pressure`. | Faltan `length` (0–24m acostado), `height` ($\ge 24\text{m}$ de pie), `head_circumference` y `respiratory_rate`. |
| `clinical_records` (`clinical.py`: `ClinicalProfileResponse`) | Conserva `sex_at_birth`, `birth_date`, `age_years`. | Faltan metadatos perinatales (`gestational_age_weeks`, `gestational_age_days`, `birth_weight_g`) para edad corregida $<37\text{ sem}$ hasta 24 meses. |
| `analytics` (`references.py`, `growth.py`, `growth_cases.py`) | `FIXTURE_LMS_ROWS` tiene 2 filas (`who2006`, `weight_for_age`, `male`, meses `0` y `5`); `Indicator` omite `head_circumference_for_age`; `GrowthInput` usa `age_months` entero truncado sin colas $|Z|>3$; `read_growth` vacía `rows = []` si `indicator != "weight_for_age"`. | Impide calcular las 5 curvas OMS/CDC con precisión diaria, salto `0.7 cm` y extremos severos $|Z|>3$. |
| `clinical_records` (`immunizations.py`) | Ya incluye `record_kind` (`administered_here`/`reported`), `lot_number`, `route`, `body_site`, `product_name`, `dose_description`. | Faltan código `cvx`, `expiration_date`, `manufacturer`, origen público/privado, referencia ESAVI y motor de intervalos mínimos / *catch-up* / vivas 28d. |
| `specialties` (`templates.py`: `SpecialtyTemplateFields`) | `specialty: Literal["dentistry"] = "dentistry"`. | Bloquea `specialty="pediatrics"` y futuras especialidades; no distingue módulos tipados de plantillas narrativas. |
| `accounts` (`accounts.py`: `AccountResponse`) | `kind: Literal["independent"]` sin configuración de módulos clínicos activos. | No permite aislar Pediatría vs. Odontología por cuenta ni componer Odontopediatría. |
| `care_plans` (`plans.py`: `CarePlanFields`, `PlanStatus`) | Plan plano con `active`/`suspended`/`closed`/`cancelled`. | Sin fases biológicas `1..5`, grupo de alternativas clínicas `Plan A/B/C` ni seguimiento de provisionales/abandonos. |
| `diagnostic_results` (`reports.py`: `ReportKind`) | `laboratory`, `imaging`, `pathology`, `other` genéricos con adjuntos S3 privados. | Falta modalidad dental (`periapical`, `bitewing`, `panoramic`, `cbct`, `intraoral_photo`) y piezas FDI asociadas. |
| `clinical_documents` (`documents.py`) y `vademecum` | `clinical_documents` soporta instantáneas inmutables, `REC`/`ORD`, copias farmacia/paciente, PDF y `CD-D06`. `vademecum` es lectura online aislada. | Listos para extender (`SC-O02`/`SC-O04`) sin reabrir `CD-D01`–`CD-D08` y manteniendo `vademecum` estrictamente como guía de referencia. |

### 2.3 Clasificación «Extender existente vs. Módulo tipado nuevo»

| Capacidad | Estrategia arquitectónica | Componente propietario propuesto |
|---|---|---|
| Activación modular por cuenta (`pediatrics`, `dentistry`, sub-especialidades) | **Extender** `accounts` + proyectar alcance en `identity` | `accounts` / `authorization` |
| Longitud/talla, perímetro cefálico, FR y datos perinatales | **Extender** `clinical_records` (`measurements` + perfil perinatal) | `clinical_records` |
| Motor LMS en días, colas $|Z|>3$, salto `0.7 cm`, edad corregida, velocidad y carriles | **Extender** `analytics` con tablas oficiales SHA-256 | `analytics` |
| CVX, vencimiento, fabricante, público/privado, ESAVI y motor inmunológico | **Extender** `clinical_records` (`immunizations`) + dominio puro de reglas | `clinical_records` |
| Odontograma 3 capas temporales + dentición mixta + paridad FDI `1..=5` | **Extender** `specialties` (`odontogram`) | `specialties` |
| Planes en 5 fases, alternativas `Plan A/B/C` y provisionales | **Extender** `care_plans` sin mezclar facturación | `care_plans` |
| Imagenología dental tipada por modalidad y piezas FDI | **Extender** `diagnostic_results` | `diagnostic_results` |
| Receta pediátrica ponderal (`ml`, frascos, fijo/condicional), consentimientos y entregables | **Extender** `clinical_documents` (`SC-O02`, `SC-O04`) | `clinical_documents` |
| Periodontograma 6 puntos/diente (NIC, BOP, furca, movilidad) | **Módulo tipado nuevo** (no `specialty_templates`) | `specialties` |
| Neurodesarrollo (4 esferas) y tamizajes puntuados (`M-CHAT-R/F`, `ASQ-3`, `PHQ-9A`, `EPDS`) | **Módulo tipado nuevo** (no `specialty_templates`) | `clinical_records` o módulo pediátrico dedicado |
| Evolución técnica dental por sesión + control de laboratorio dental | **Módulo tipado nuevo** vinculado a `encounters` y `appointments` | `specialties` |

---

## 3. Playbook de Módulos Clínicos de Especialidad (Precedente reutilizable) (`T02`)

Un **Módulo Clínico de Especialidad** no es una plantilla de campos (`specialty_templates`): se justifica únicamente cuando la especialidad exige **estado longitudinal específico, invariantes matemáticos o anatómicos propios, ergonomía de captura diferenciada y señales de seguridad clínica cruzada**.

Para incorporar cualquier especialidad o sub-especialidad futura en Nightingale se seguirá este ciclo de 6 pasos:

1. **Levantamiento del paradigma clínico:** identificar eje mental (cronológico, topográfico, gestacional, biomarcador), flujos duales (preventivo vs. agudo/intervencionista), línea base médico-legal inicial y puntos de dolor reales en consulta.
2. **Auditoría de fronteras normativas:** contrastar cada requisito contra `A01`–`A15`, `decisions.md`, `patient-billing.md` y `vademecum`; registrar toda nueva frontera como `Pendiente` explícito antes de diseñar contratos.
3. **Mapa «Extender vs. Módulo nuevo»:** reutilizar el núcleo común (`patients`, `encounters`, `conditions`, `allergies`, `measurements`, `care_plans`, `diagnostic_results`, `clinical_documents`) y aislar como módulo tipado nuevo solo aquello con estructura o cálculos irreductibles.
4. **Congelación de datasets y catálogos:** adquirir tablas y nomenclaturas oficiales con versión, fecha de corte, revisión de licencia y huella SHA-256 antes de implementar lógica.
5. **Testing en 4 capas y oráculos:** validar exactitud contra oráculos externos de referencia, integridad temporal en PostgreSQL real, resiliencia offline/Outbox en escritorio y escenarios clínicos completos cronometrados (*Prueba del Consultorio*).
6. **Validación de campo y gobernanza:** observar uso con especialistas independientes midiendo tiempo por consulta y fatiga de alertas, contrastar primitivas con especialidades vecinas y definir actualizaciones versionadas sin mutar historia clínica.

---

## 4. Activación y Composición Modular por Cuenta (`T02`, `Pendiente SC-O01`)

`Propuesta de diseño · Pendiente SC-O01.`

- **Activación explícita por cuenta:** cada cuenta habilita uno o más módulos clínicos base (`pediatrics`, `dentistry`) y, opcionalmente, sub-especialidades derivadas (`neonatology`, `adolescent_medicine`, `orthodontics`, `endodontics`, `pediatric_dentistry`).
- **Aislamiento de flujo y visibilidad:** una cuenta odontológica no ve herramientas pediátricas en su navegación o captura; una cuenta pediátrica no ve odontograma ni periodontograma; una cuenta con **Odontopediatría** compone odontograma de dentición mixta con dosificación ponderal sobre la misma ficha de paciente.
- **Preservación histórica al desactivar:** desactivar un módulo oculta los flujos activos de nueva captura, pero **nunca elimina registros ni rompe sincronización**; los hechos previos permanecen consultables en solo lectura bajo los permisos clínicos vigentes de la cuenta.
- **Permisos granulares:** la activación modular a nivel de cuenta no sustituye los permisos por sección y miembro definidos por `authorization` / `accounts`.

---

## 5. Dominio Clínico: Pediatría — Paradigma Cronológico y Preventivo (`T02`)

`Propuesta de diseño.` Opera bajo dos flujos diarios distintos: **Consulta del Niño Sano** (preventiva, altamente protocolizada por edad exacta, principal fuente de carga repetitiva) y **Consulta de Morbilidad** (aguda, rápida, enfocada en cálculo ponderal seguro y signos de alarma).

### 5.1 Bloque 1 · Antropometría, Curvas y Nutrición

- **Método matemático LMS:** cálculo por **edad exacta en días** y sexo biológico al nacer mediante $Z = \frac{(X / M)^L - 1}{L \cdot S}$ (con $Z = \frac{\ln(X/M)}{S}$ si $L = 0$), incorporando el ajuste lineal oficial de la OMS 2006 para colas extremas ($|Z| > 3$ usando `SD23pos` / `SD23neg`).
- **Cinco curvas normativas:**
  1. **Peso para la Edad (P/E):** OMS 0–60 meses y referencia 2007 hasta 10 años (120 meses).
  2. **Longitud / Talla para la Edad (L/E o T/E):** de 0 a 24 meses medido acostado (*Longitud*); desde 24 meses medido de pie (*Talla*), respetando el salto sistemático de $0.7\text{ cm}$ contemplado en las tablas OMS.
  3. **Peso para la Longitud / Talla (P/L o P/T):** de 0 a 5 años (emaciación o sobrepeso inmediato).
  4. **IMC para la Edad (IMC/E):** estándar desde 2 años (obligatorio desde 5 hasta 19 años).
  5. **Perímetro Cefálico para la Edad (PC/E):** obligatorio de 0 a 24 meses (hasta 36 meses en seguimiento neurológico; detección de macro/microcefalia).
- **Edad Gestacional Corregida (prematuros $<37\text{ semanas}$):** $\text{Edad Corregida} = \text{Edad Cronológica} - (40\text{ sem} - \text{EG al nacer})$, aplicada estrictamente hasta los **24 meses** de edad cronológica.
- **Velocidad de crecimiento y señales de alerta (`Pendiente SC-O03`):** en recién nacidos, pérdida fisiológica esperada de $7\text{–}10\%$ (días 3–5), recuperación al día 10–14 y ganancia esperada de $25\text{–}35\text{ g/día}$ en el primer trimestre; alerta informativa por **cruce de $\ge 2$ carriles principales de percentil** entre consultas consecutivas aunque permanezca dentro de límites normales.
- **Signos vitales dependientes de edad:** rangos de FC y FR por grupo etario y evaluación de **presión arterial pediátrica** desde los 3 años cruzando Edad + Sexo + Percentil de Talla (guía AAP 2017).

### 5.2 Bloque 2 · Inmunizaciones y Lógica de Esquemas

- **Esquema regular por hitos de edad:** RN 0m (BCG, HepB 24h), 2/4/6m (Hexavalente/Pentavalente, Neumococo, Rotavirus oral), 12–18m (SRP, Varicela, HepA, Fiebre Amarilla endémica, refuerzos), 4–6 años (refuerzos DTaP, Polio, SRP, Varicela), 9–14 años (VPH, Tdap) e Influenza anual $\ge 6\text{ meses}$ (2 dosis separadas por 4 semanas la primera vez en $<9\text{ años}$).
- **Reglas inmunológicas obligatorias (`Pendiente SC-O03`):** nunca reiniciar un esquema atrasado (*catch-up*); respetar edad mínima biológica (ej. SRP $\ge 12\text{m}$) e intervalos mínimos entre dosis (4 u 8 semanas); **vacunas vivas atenuadas** (SRP, Varicela, Fiebre Amarilla) aplicadas el mismo día o separadas por al menos **28 días**; ventana estricta de **Rotavirus** (1ra dosis $<15\text{ semanas}$, última dosis $\le 8\text{ meses}$).
- **Trazabilidad FHIR `Immunization` y dualidad público/privada:** código `CVX`, nombre comercial, lote, fecha de vencimiento, fabricante, vía y sitio anatómico exacto; distinción explícita entre dosis administrada en consultorio (esquema privado/certificado) y reportada históricamente del sistema público; registro de ESAVI y contraindicaciones.

### 5.3 Bloque 3 · Neurodesarrollo, Tamizajes y Protocolos por Edad

- **Evaluación en 4 esferas:** Motor grueso, Motor fino, Lenguaje/audición y Social/Adaptativo, con hitos contextuales a los 2, 4, 6, 9, 12, 18, 24 meses y 3–5 años.
- **Banderas rojas absolutas (`Pendiente SC-O03`):** pérdida o regresión de habilidades previamente adquiridas a cualquier edad, y ausencia de hitos críticos a los 4, 9, 12, 18 y 24 meses.
- **Cuestionarios tipados con puntaje (`Pendiente SC-O05`):** desarrollo general (`ASQ-3`, `Denver II` o `PEDS` a los 9, 18 y 30m), autismo (`M-CHAT-R/F` a los 18 y 24m con riesgo bajo 0–2, medio 3–7 y alto 8–20), depresión adolescente (`PHQ-9A` $\ge 12\text{ años}$) y depresión posparto materna (`Edimburgo` a los 1, 2, 4 y 6m).
- **Tamizajes neonatales, sensoriales y de laboratorio:** talón metabólico, emisiones otoacústicas, oximetría pre/postductal, reflejo rojo en cada visita, agudeza visual (3–4 años), audiometría (4, 5, 6, 8, 10 años) y hemoglobina de rutina a los 12 meses.

### 5.4 Bloque 4 · Dosificación Ponderal Asistida y Entregables a Padres (`Pendiente SC-O02`, `SC-O04`)

- **Autoridad clínica y relación con Vademecum (`SC-O02`):** el Vademecum es **estrictamente una guía de consulta de solo lectura**. Jamás se toman sus dosis como verdad automática ni se auto-prescribe desde él. El pediatra conserva autoridad total para elegir y escribir fármaco, dosis ponderal ($\text{mg/kg/día}$ o $\text{mg/kg/dosis}$), concentración comercial y techo máximo adulto.
- **Calculadora aritmética transparente (4 pasos):** (1) dosis ponderal elegida por el médico $\rightarrow$ (2) $\text{Peso (kg)} \times \text{dosis}$ $\rightarrow$ (3) fraccionamiento horario $\rightarrow$ (4) conversión a volumen ($\text{ml}$ o gotas) según concentración comercial exacta, editable antes de emitir en `clinical_documents`.
- **Reglas de seguridad farmacológica:** verificación informativa de techo de dosis máxima adulta (crítico en sobrepeso y adolescentes), redondeo práctico a $0.5\text{ ml}$ para jeringa dosificadora (prohibido indicar cucharaditas caseras), cálculo exacto de frascos totales ($\text{volumen} \times \text{tomas/día} \times \text{días}$) y alertas por edad (aspirina/Síndrome de Reye, miel $<1\text{ año}$, codeína, loperamida en diarrea aguda, tetraciclinas $<8\text{ años}$).
- **Tres entregables críticos al salir de consulta (`SC-O04`):** (1) receta explícita en $\text{ml}$ con separación visual entre medicamentos fijos y condicionales (ej. antipirético si $\ge 38.0\,^\circ\text{C}$), (2) hoja de signos de alarma (*safety netting*) y (3) guías anticipatorias preventivas para los próximos 2–3 meses (alimentación, sueño seguro, prevención de accidentes).

---

## 6. Dominio Clínico: Odontología — Paradigma Topográfico y Secuencial (`T02`)

`Propuesta de diseño.`

### 6.1 Bloque 1 · Odontograma en 3 Capas y Periodontograma de 6 Puntos

- **Nomenclatura FDI (ISO 3950) y dentición mixta:** permanentes (`11–48`), temporales (`51–85`) y soporte simultáneo de **dentición mixta** (6–12 años). Anatomía por 5 caras (`O/I`, `M`, `D`, `V`, `P/L`) más estado radicular/cervical.
- **Odontograma en 3 capas temporales:**
  1. **Capa inicial / preexistente:** registro médico-legal inmutable de cómo ingresa el paciente el día 1 (amalgamas previas, coronas, ausencias, implantes).
  2. **Hallazgos y patologías activas (rojo):** caries activa, fractura, resto radicular, fístula, movilidad, lesión periapical, restauración filtrada.
  3. **Tratamientos realizados (azul):** conversión de hallazgos tratados conservando trazabilidad histórica por pieza, superficie, fecha y autor.
- **Periodontograma de 6 puntos por diente (`Pendiente SC-O05`):** 3 puntos vestibulares + 3 linguales/palatinos con profundidad de sondaje (normal $1\text{–}3\text{ mm}$, bolsa activa $\ge 4\text{ mm}$), margen/recesión gingival, cálculo automático del **Nivel de Inserción Clínica (NIC)**, sangrado al sondaje (`BOP`), supuración, movilidad (grados I–III) y lesión de furca, con comparativa longitudinal entre citas.

### 6.2 Bloque 2 · Plan de Tratamiento por 5 Fases Biológicas y Seguimiento

- **Jerarquía biológica obligatoria:** `Fase 1 Urgencia/Dolor` $\rightarrow$ `Fase 2 Higiénica/Periodontal` $\rightarrow$ `Fase 3 Restauradora/Endodóntica` $\rightarrow$ `Fase 4 Rehabilitadora/Protésica/Ortodóntica` $\rightarrow$ `Fase 5 Mantenimiento` (cada 3–6 meses).
- **Ciclo de vida y prevención de abandono:** `Propuesto` $\rightarrow$ `Aprobado por paciente` $\rightarrow$ `En Proceso (Provisional)` $\rightarrow$ `Terminado` (o `Interrumpido`), con seguimiento explícito de tratamientos provisionales inconclusos (endodoncias con curación temporal o muñones tallados) para evitar pérdida de piezas.

### 6.3 Bloque 3 · Protocolo por Sesión, Materiales y Laboratorio Dental (`Pendiente SC-O05`)

- **Nota técnica estructurada por sesión:** pieza(s)/superficie(s); anestesia (técnica, fármaco, vasoconstrictor, cantidad en carpules); aislamiento (absoluto con dique vs. relativo); materiales específicos por rama — operatoria (adhesivo, marca y tono exacto de resina ej. A2/A3), endodoncia (conductos, longitud de trabajo en $\text{mm}$, punto de referencia, lima maestra apical, irrigante, obturación/medicación temporal), cirugía/exodoncia (simple vs. compleja, sutura y fecha de retiro), rehabilitación/implantes (marca, diámetro, longitud, torque en $\text{Ncm}$, guía de color, cemento provisional vs. definitivo).
- **Control de laboratorio dental externo:** registro de envío/recepción, especificaciones técnicas (color, material, mordida), fecha prometida ligada a la cita de prueba o cementado y etapas (`Prueba de estructura` $\rightarrow$ `Prueba estética/bizcocho` $\rightarrow$ `Cementado final`).
- **Indicaciones post-operatorias tipadas:** precaución de mordedura tras anestesia troncular (crítico en niños), cuidados post-exodoncia y dieta blanca post-blanqueamiento.

### 6.4 Bloque 4 · Imagenología, Consentimientos Informados y Seguridad Sistémica (`Pendiente SC-O03`, `SC-O04`)

- **Imagenología tipada vinculada a piezas y fechas:** `Periapical`, `Bitewing`, `Panorámica (ortopantomografía)`, `CBCT (Cone-Beam)` y fotografía clínica intraoral/extraoral (antes/después) sobre `diagnostic_results` y adjuntos S3 privados.
- **Consentimientos informados médico-legales (`SC-O04`):** específicos por procedimiento invasivo y pieza (exodoncia/terceros molares: parestesia, comunicación bucosinusal, alveolitis; endodoncia: fractura de instrumento, perforación, persistencia; implantología/periodoncia: no osteointegración, periimplantitis, recesión) con firma manuscrita tras imprimir.
- **Farmacología odontológica y cruce sistémico obligatorio (`SC-O03`):** analgesia/AINEs (con tope en ketorolaco 3–5 días), antibióticos odontogénicos de primera línea (amoxicilina / amoxicilina-clavulánico; clindamicina o azitromicina en alérgicos) y clorhexidina 0.12% (7–14 días). Señal visible obligatoria ante antecedentes registrados en el paciente: alergias (penicilina, látex, anestésicos), embarazo, hipertensión, diabetes, anticoagulantes (riesgo hemorrágico) y bifosfonatos (riesgo de osteonecrosis maxilar).

---

## 7. Las 3 Ideas Adicionales y Sinergia Agenda $\leftrightarrow$ Clínica (`T03`)

### 7.1 Idea 1 · Planes terapéuticos por alternativas clínicas (`Plan A / B / C`)

`Propuesta de diseño.` Modelar rutas terapéuticas comparables ante un mismo diagnóstico (ej. `Plan A: Implante` vs. `Plan B: Puente fijo` vs. `Plan C: Prótesis removible`, extensible a rehabilitación, dermatología u oftalmología) sobre `care_plans` (`CarePlan` / `ServiceRequest`), registrando la opción elegida y consentida frente a las alternativas descartadas, **sin incluir precios, presupuestos ni cobros** (propiedad exclusiva de [patient-billing.md](patient-billing.md)).

### 7.2 Idea 2 · Sub-especialidades internas

- **Odontología:** *Ortodoncia* (cefalometría, arcos/brackets por cita, clasificación de Angle, fotografía seriada) y *Endodoncia* (conductometría electrónica/radiográfica, pruebas de vitalidad pulpar, anatomía radicular).
- **Pediatría:** *Neonatología / Prematuros* (edad gestacional corregida obligatoria hasta 24m, curvas de **Fenton**, tamizajes neonatales) y *Medicina del Adolescente* (curvas de IMC, estadios de **Tanner**, tamizajes `PHQ-9A` y `HEADSSS`).

### 7.3 Idea 3 · Intersección clínica Odontopediatría

Composición natural de ambos módulos cuando la cuenta habilita Odontopediatría:

1. Odontograma simultáneo de **dentición temporal y mixta** (`51–85` + `11–48` en erupción).
2. **Tope ponderal ($\text{mg/kg}$) de anestésicos locales** (límite estricto de lidocaína/articaína según peso vigente del niño para prevenir toxicidad neurológica, conforme al manual de la **AAPD**), además de analgésicos y antibióticos ponderales.
3. Protocolos preventivos por edad (barniz de flúor, sellantes de fosas y fisuras, guías de higiene bucal desde la erupción del primer diente).

### 7.4 Sinergia Agenda $\leftrightarrow$ Clínica

`Propuesta de diseño.` Respetando `A02`, `O02` y `O03` (sin reservas automáticas ni copia de contenido clínico a `appointment_histories`):

- **Clínica $\rightarrow$ Agenda:** al guardar un control pediátrico, una vacuna con dosis siguiente, un trabajo de laboratorio dental o una curación provisional, el sistema propone una **sugerencia editable** de seguimiento (ej. *Control 6 meses*, *2da dosis en 4 semanas*, *Prueba de estructura dental*) que el profesional o asistente confirma explícitamente.
- **Agenda $\rightarrow$ Clínica:** abrir la ficha desde una cita contextualiza la vista inicial del módulo activo (ej. Niño Sano de 4 meses o sesión de endodoncia programada) para reducir clics sin ocultar el resto del historial permitido.

---

## 8. Datasets Oficiales, Estrategia de Testing Clínico y Verificación (`T04`)

### 8.1 Inventario de datasets y catálogos oficiales requeridos

| Dataset / Catálogo | Alcance | Fuente oficial | Requisitos antes de implementar |
|---|---|---|---|
| **OMS Child Growth Standards (0–5 años)** | LMS por **días** (`0–1856`) para P/E, L/T-E, P/L-T, IMC/E, PC/E + ajuste `\|Z\|>3` | [WHO Child Growth Standards](https://www.who.int/tools/child-growth-standards/standards) | Descarga oficial, verificación de licencia, versión y SHA-256 (`SC-O06`) |
| **OMS 5–19 años y CDC 2–20 años** | LMS para talla/edad, IMC/edad y P/E (5–10 años OMS; 2–20 CDC) | [WHO 5–19](https://www.who.int/tools/growth-reference-data-for-5to19-years/) · [CDC Data Files](https://www.cdc.gov/growthcharts/cdc-data-files.htm) | Descarga oficial, corte exacto y SHA-256 (`SC-O06`) |
| **Fenton Preterm Growth** | Curvas para prematuros (`22–50 semanas`) | [Fenton UCalgary](https://ucalgary.ca/resource/preterm-growth-chart/preterm-growth-chart) | Revisión de términos de uso y versión |
| **AAP 2017 Pediatric BP** | Percentiles de presión arterial por edad, sexo y percentil de talla | *Pediatrics* 2017 (Flynn et al.) | Tabla normativa verificada con rango $\ge 3\text{ años}$ |
| **CDC CVX / VIS / CDSi** | Códigos de vacunas, hojas informativas y lógica de intervalos | [CDC CVX](https://www2a.cdc.gov/vaccines/iis/iisstandards/vaccines.asp?rpt=cvx) · [CDC VIS](https://www2.cdc.gov/vaccines/iis/iisstandards/vaccines.asp?rpt=cvxvis) | Mapeo de catálogo versionado + batería de casos CDSi |
| **AAP Bright Futures** | Periodicidad preventiva desde nacimiento hasta 21 años | [Bright Futures Schedule](https://downloads.aap.org/AAP/PDF/periodicity_schedule.pdf) | Guía de hitos preventivos por edad |
| **ADA SNODENT / CDT $\leftrightarrow$ CIE-10** | Nomenclatura dental diagnóstica y de procedimientos | [ADA SNODENT](https://www.ada.org/resources/practice/dental-standards/snodent) | Verificar términos de licencia antes de distribuir códigos |
| **AAPD Reference Manual** | Topes de anestesia local pediátrica y prevención | [AAPD Policies](https://www.aapd.org/research/oral-health-policies--recommendations/) | Fijar límites `mg/kg` de referencia clínica |

### 8.2 Estrategia de testing en 4 capas

1. **Capa 1 · Exactitud matemática y reglas clínicas (casos de oro):**
   - *Pediatría antropometría:* prematuro de **32 semanas** evaluado a los 4 meses cronológicos (edad corregida = 2m) y transición estricta al cumplir **24 meses**; transición exactamente a los **24 meses** con salto de $0.7\text{ cm}$ (longitud acostado vs. talla de pie) y cambio `P/L` $\rightarrow$ `IMC/E`; colas extremas $|Z| > 3$ verificando corrección `SD23`; velocidad neonatal (pérdida 8% día 4 normal vs. $>10\%$ o sin recuperación al día 14; ganancia $<20$ vs. $25\text{–}35\text{ g/día}$); cruce de $\ge 2$ carriles principales dentro de p10–p90.
   - *Pediatría inmunizaciones:* *catch-up* a los 10 meses con 1 dosis previa sin reiniciar esquema; vacunas vivas (SRP + Varicela) a los 14 días (señal `<28d`) vs. mismo día / $\ge 28\text{d}$ (válido); rotavirus 1ra dosis a las 16 semanas o última $>8\text{ meses}$ (fuera de ventana).
   - *Pediatría dosificación:* niño de $55\text{ kg}$ con amoxicilina $90\text{ mg/kg/día}$ activando techo de dosis adulta; cambio de concentración comercial (`250/5` vs. `500/5`), redondeo a $0.5\text{ ml}$ y frascos para 7–10 días; alertas por edad (aspirina, miel `<1 año`, codeína, loperamida, tetraciclinas `<8 años`).
   - *Odontología y Odontopediatría:* rechazo FDI temporal `56–89` tanto en API como en Rust; dentición mixta simultánea (`55` + `16` + `11`); tope ponderal `mg/kg` de lidocaína/articaína según peso; periodontograma (`NIC = sondaje + recesión`, incluyendo margen coronal negativo, bolsas $\ge 4\text{ mm}$, `BOP %`); inmutabilidad de capa preexistente al registrar tratamiento; detección de provisional vencido; cruce sistémico (anticoagulantes, bifosfonatos, alergia a penicilina, embarazo) al abrir cirugía o receta.
2. **Capa 2 · Integridad temporal y concurrencia (PostgreSQL real aislado):**
   - Corregir `birth_date` o `sex_at_birth` y verificar recálculo trazable de Z-scores con versión de entrada identificable (`E21`), sin sobrescribir mediciones históricas.
   - Anulación (`entered-in-error`) y sustitución manteniendo historia inmutable e idempotencia ante pérdida de respuesta (`E22`).
3. **Capa 3 · Offline, Outbox, reinicio y permisos (Rust/SQLite + API):**
   - Captura sin red de consulta completa de Niño Sano o sesión dental multisesión, reinicio de la app, reconexión y revocación de permisos en paralelo (`E23`).
4. **Capa 4 · Privacidad y fronteras de producto:**
   - Verificar que ningún dato de periodontograma, tamizaje neurodesarrollo, consentimiento o alerta sistémica aparezca en búsqueda administrativa, `appointment_histories`, recordatorios o rutas públicas de Patient Hub.

### 8.3 Compuertas de verificación previas al cierre de implementación

1. **Paridad matemática contra oráculos oficiales:** comparar el motor LMS contra **`WHO anthro`** (R) y el macro oficial **CDC SAS/R** sobre $\ge 50$ casos límite (tolerancia $\le 0.0001$ en Z-score); contrastar el motor de vacunas contra casos públicos **CDC CDSi**.
2. **Calidad técnica integrada:** pruebas con PostgreSQL real en `nightingale-api`, contrato exportado e importado oficialmente en `nightingale`, `pnpm quality` y pruebas de teclado/accesibilidad.
3. **Prueba del Consultorio (6 escenarios clínicos cronometrados):**
   - *Escenario 1:* Prematuro 32 sem en control de 4m con esquema vacunal atrasado.
   - *Escenario 2:* Preescolar 18m con regresión de lenguaje y `M-CHAT-R/F` en riesgo medio.
   - *Escenario 3:* Niño febril de 4 años con otitis media (calculadora ponderal + receta explícita en `ml` + signos de alarma).
   - *Escenario 4:* Adulto nuevo en odontología con capa preexistente, periodontitis localizada y `Plan A` (implante) vs. `Plan B` (puente).
   - *Escenario 5:* Endodoncia multisesión + orden de corona a laboratorio dental en paciente anticoagulado y alérgico a penicilina.
   - *Escenario 6:* Odontopediatría (niño 7 años, dentición mixta) con tope ponderal de anestésico local.

---

## 9. Hoja de Ruta Post-Implementación (`T04`)

1. **Validación de campo con especialistas independientes:** observar consultas simuladas y piloto controlado con la pediatra y la odontóloga iniciales, midiendo **tiempo de registro por consulta**, **número de clics en controles repetitivos** y **tasa de descarte de alertas** para ajustar fatiga de alertas antes de escalar.
2. **Tercera especialidad de contraste (Ginecología/Obstetricia prenatal o Endocrinología/Cardiología):** aplicar el Playbook (§3) tomando como guía las [Recomendaciones OMS de atención prenatal](https://www.who.int/publications/i/item/9789241549912) para extraer primitivas compartidas del motor clínico (curvas longitudinales con rangos normativos, cuestionarios puntuados, planes por fases/trimestres, entregables por etapa, cruces sistémicos y sugerencias a Agenda).
3. **Gobernanza y versionado clínico:** establecer actualización versionada de esquemas nacionales de vacunación, tablas OMS/CDC, `CVX` y guías `Bright Futures` mediante paquetes con huella SHA-256 sin reinterpretar ni mutar atenciones pasadas.

---

## 10. Fronteras normativas (`SC-O01`–`SC-O06`) y secuencia de planes sucesores (`T05`)

### 10.1 Decisiones abiertas `SC-O01`–`SC-O06`

| ID | Frontera normativa | Regla vigente afectada | Condición exacta para aprobar en `decisions.md` (`D31+`) |
|---|---|---|---|
| `SC-O01` | Activación y composición modular por cuenta (`pediatrics`, `dentistry`, sub-especialidades) | `accounts` (`kind="independent"` sin módulos) y `O13` | Aprobar campo/entidad de módulos habilitados por cuenta y regla de preservación histórica en solo lectura al desactivar. |
| `SC-O02` | Calculadora aritmética ponderal confirmada por el médico vs. Vademecum | `clinical-documents.md` §3.2 y `vademecum` (solo referencia) | Aprobar excepción acotada: Vademecum nunca auto-prescribe ni fija dosis; calculadora aritmética editable (`mg/kg` $\rightarrow$ `ml`, techo adulto, frascos) confirmada explícitamente antes de emitir. |
| `SC-O03` | Alertas informativas de seguridad (carriles, red flags, vacunas 28d, cruce sistémico dental) | `A02` y `O11` (sin diagnóstico automático) | Aprobar catálogo acotado de señales visuales no bloqueantes de alta señal clínica, siempre subordinadas al criterio del profesional. |
| `SC-O04` | Consentimientos informados dentales y entregables educativos a padres | `CD-D06`, `D29`–`D30` y exclusión clínica de Hub/WhatsApp | Definir si extienden `clinical_documents` (sin ampliar acceso público del Hub) o si los entregables educativos inician como PDF imprimible local. |
| `SC-O05` | Periodontograma, tamizajes puntuados, evolución técnica dental y laboratorio | `O13` (sin editor libre ni JSON genérico) | Confirmar diseño de esquemas tipados dedicados por dominio en `database-schema.md` y `api-v1.md` antes de su fase. |
| `SC-O06` | Datasets LMS OMS/CDC/Fenton/CVX oficiales y disponibilidad offline en escritorio | `analytics` (`who2006` online) y `O11` | Aprobar descarga con licencia/SHA-256 y decidir si los activos LMS verificados se replican en solo lectura en el binario de escritorio para uso sin conexión. |

### 10.2 Secuencia ordenada de planes de implementación sucesores

1. **Fase 1 · Base común y cierre `C11`/`C12`:** activación modular por cuenta (`SC-O01`), corrección de paridad FDI temporal `1..=5` en escritorio, nuevas mediciones (`length`, `height`, `head_circumference`, `respiratory_rate`), datos perinatales, motor LMS oficial en días con `|Z|>3` y `SC-O06`, y `specialty="pediatrics"`.
2. **Fase 2 · Módulo de Pediatría (`2A–2D`):** `2A` Antropometría completa + edad corregida + velocidad/carriles + signos vitales/PA; `2B` Inmunizaciones + motor inmunológico; `2C` Neurodesarrollo + tamizajes puntuados; `2D` Dosificación ponderal asistida (`SC-O02`) + entregables imprimibles (`SC-O04`).
3. **Fase 3 · Módulo de Odontología (`3A–3D`):** `3A` Odontograma 3 capas + dentición mixta; `3B` Periodontograma 6 puntos; `3C` Plan en 5 fases + `Plan A/B/C` sin finanzas + provisionales; `3D` Evolución técnica por sesión + laboratorio dental + imagenología tipada + consentimientos + cruce sistémico.
4. **Fase 4 · Intersección, Sinergia y Validación:** Odontopediatría (dentición mixta + anestésicos `mg/kg` + prevención AAPD), sinergia editable Agenda $\leftrightarrow$ Clínica, validación de campo con especialistas y estudio de 3ra especialidad de contraste.

---

## 11. Referencias

- [HL7 FHIR R5](https://hl7.org/fhir/R5/): `Observation`, `Immunization`, `Questionnaire`, `QuestionnaireResponse`, `CarePlan`, `ServiceRequest`, `MedicationRequest`, `DiagnosticReport`.
- [HL7 US Core Pediatric Weight for Height](https://build.fhir.org/ig/HL7/US-Core/StructureDefinition-pediatric-weight-for-height.html).
- [WHO Child Growth Standards](https://www.who.int/tools/child-growth-standards/standards) y [WHO Anthro Software](https://www.who.int/tools/child-growth-standards/software).
- [WHO Growth Reference 5–19 years](https://www.who.int/tools/growth-reference-data-for-5to19-years/).
- [CDC Growth Chart Data Files](https://www.cdc.gov/growthcharts/cdc-data-files.htm) y [CDC WHO Data Files](https://www.cdc.gov/growthcharts/who-data-files.htm).
- [Fenton Preterm Growth Chart](https://ucalgary.ca/resource/preterm-growth-chart/preterm-growth-chart).
- [AAP Bright Futures Periodicity Schedule](https://downloads.aap.org/AAP/PDF/periodicity_schedule.pdf).
- [CDC CVX Codes](https://www2a.cdc.gov/vaccines/iis/iisstandards/vaccines.asp?rpt=cvx) y [CDC VIS](https://www2.cdc.gov/vaccines/iis/iisstandards/vaccines.asp?rpt=cvxvis).
- [ADA SNODENT](https://www.ada.org/resources/practice/dental-standards/snodent).
- [AAPD Oral Health Policies & Recommendations](https://www.aapd.org/research/oral-health-policies--recommendations/).
- [WHO Antenatal Care Recommendations](https://www.who.int/publications/i/item/9789241549912).
