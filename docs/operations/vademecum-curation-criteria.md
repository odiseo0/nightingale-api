# Criterio de Depuración y Calidad del Vademecum

**Ámbito:** Dataset `vademecum/vademecum_venezuela_2026-11-03.json`, monografías individuales `vademecum/monographs/*.json`, datos suplementarios `vademecum/supplementary_ingredient_data.json` y catálogo comercial SISMED Venezuela.

---

## 1. Fuentes de verdad y jerarquía clínica

1. **Referencia clínica principal:** [Vademecum.es](https://www.vademecum.es/) — esquema conceptual, redacción clínica concisa, clasificación de poblaciones especiales, alertas, posología e interacciones.
2. **Soporte técnico regulatorio:** CIMA (AEMPS, España) y fichas oficiales (DailyMed / EMA) únicamente como respaldo de datos farmacológicos, depurando todo sesgo local ajeno.
3. **Catálogo comercial venezolano:** SISMED Venezuela (`productos_sismed_2026-11-03_vigentes_2026-11-03.json`). Las especialidades extranjeras en `referenceSpecialties` son meramente referenciales y nunca implican registro en Venezuela.

### Reglas absolutas de exclusión (tolerancia cero)
- **Cero ruido de scraping o publicidad:** eliminar `"Publicidad"`, `"Medicamentos"`, `"ver más"`, encabezados vacíos (`"Posología"`, `"Sistema de clasificación por órganos"`) y restos HTML/encoding (mojibake).
- **Cero normativa o marcas extranjeras en prosa clínica:** eliminar alertas administrativas de otros países (`Requiere Visado` del SNS español), avisos de farmacovigilancia extranjeros (`notificaRAM.es`, `Sistema Español de Farmacovigilancia`), advertencias de excipientes propios de una marca concreta (`"Este medicamento contiene lactosa / E110 / glucosa..."`), nombres de laboratorios genéricos españoles (`Kern Pharma`, `Cinfa`, `Normon`, `Tarbis`, `Teva`, `Davurgama`, `Aurovitas`, `Altan`, `Hikma`, etc.) y frases de prospecto individual (`"este medicamento"`).
- **Cero referencias internas huérfanas:** eliminar remisiones muertas (`ver sección 4.4`, `sección 6.1`, `ver apartado X.Y`, `ver epígrafe...`, notas al pie `§`, `†`, `‡`) que no existen dentro de Nightingale.

---

## 2. Estándar campo por campo (`monograph.schema.json` v1.0.0)

| Campo | Criterio oficial de depuración |
|---|---|
| `id` | Slug estable en minúsculas sin datos de concentración ni sufijos de sal redundantes cuando exista monografía base equivalente. |
| `name` | DCI en español en *Sentence case* con tildes correctas (ej. `Ácido acetilsalicílico`, `Aceite de soja purificado`). Prohibido TODO MAYÚSCULAS, `" De "` en mayúscula y nombres invertidos (`"Cítrico ácido"` → `"Ácido cítrico"`). |
| `sismedAliases` | Valores exactos de `principioActivo` SISMED sin duplicados. Al fusionar duplicados de sal/hidratación, conservar todos los alias válidos en la monografía canónica. |
| `atc` y `therapeuticGroup.atcCode` | Código ATC OMS estándar (7 caracteres cuando exista, sin sufijos propietarios `-P1`/`-P2`). `therapeuticGroup.atcCode` debe coincidir con el prefijo nivel 4 (5 caracteres) si `atc.code` tiene 7 caracteres, o ser igual a `atc.code` si este tiene ≤ 5 caracteres. |
| `therapeuticOverview` | Síntesis clínica clara, completa y propia del principio activo (nunca truncada en `:`, nunca `:;`, nunca doble `"indicado en: ... está indicado"`, nunca marca comercial). |
| `mechanismOfAction` | Mecanismo farmacodinámico/farmacológico limpio, sin encabezados regulatorios pegados (`"Grupo farmacoterapéutico: ... Código ATC:"`) ni enlaces web sueltos. |
| `indications` | Lista estructurada de indicaciones clínicas (`primary`, `secondary`, `off_label`) propias de todas las presentaciones habituales del principio activo, evitando ítems > 250 caracteres que peguen secciones enteras. |
| `alerts` | Solo alertas clínicas relevantes para seguridad del paciente (teratogenicidad, estrecho margen terapéutico, conducción, retirada gradual obligatoria, criterios STOPP/START, AWaRe, cribado genético). Nunca avisos administrativos locales ni texto con `"Publicidad"`. |
| `posology` | Una fila por indicación/vía/población real. Prohibido `usualDose` vacío, terminado en `:`, con meros encabezados (`"Posología"`, `"Adultos y niños ≥ 40 kg"`, `"GFR (ml/min)"`), símbolos `?` corruptos en lugar de `≤`/`≥`/`µ`, frases cortadas en `:`, mezclar indicación solo de adultos con dosis pediátricas, o etiquetar `"Insuficiencia renal"` con dosis de `"función renal normal"`. Reemplazar `"Población general de la ficha técnica"` por `"Adultos / Población general"`. |
| `specialPopulations` | Coherencia estricta entre `status`, `label` y `detail` en **las 6 poblaciones**:<br>• Contraindicación explícita o teratogenicidad en cualquiera de las 6 poblaciones → `status: "contraindicated"` (y en `pregnancy`, `trimesters` poblado según trimestre).<br>• Sin ajuste requerido → `status: "no_adjustment"` (nunca `dose_adjustment_required` + `"Sin ajuste"`).<br>• Sin datos verificados → `status: "no_data"`, `label: "Sin datos"`, `detail: ""` (nunca `no_data` con prosa clínica ni placeholders `"Consultar la ficha técnica..."` / `"Precautions"`). |
| `safety.contraindications` | Títulos clínicos descriptivos (prohibido `"Contraindicación 1"`, `"Contraindicación 2"`, etc.) y categorías normalizadas (`Hipersensibilidad y alergias`, `Embarazo y lactancia`, `Función renal y hepática`, `Patologías y condiciones clínicas`, `Interacciones absolutas`). Eliminar encabezados introductorios terminados en `:` y filas vacías o `"Publicidad"`. |
| `safety.precautions` | Precauciones clínicas accionables del principio activo; eliminar subtítulos sueltos (`"Insuficiencia renal y hepática"`, `"Embarazo"`), advertencias de excipientes de marcas concretas y referencias muertas. |
| `safety.interactions` | Identificar el agente o clase farmacológica real en `agent` (o categoría clínica limpia). Prohibido truncar descripciones a mitad de oración (terminando en preposición/artículo o frases narrativas) y eliminar `"Interacción descrita en la ficha técnica"`, `"Información no disponible"`, párrafos meta introductorios y celdas huérfanas de tabla PK. |
| `safety.adverseEffects` | Términos clínicos limpios sin notas al pie, títulos de tabla ni textos introductorios o de farmacovigilancia. Normalizar `system` a los 18 órganos/sistemas estándar estilo `vademecum.es` / MedDRA (sin asignar `"Gastrointestinal"` por sesgo a párrafos multi-sistema). Marcar `critical: true` en reacciones graves/potencialmente mortales. |
| `sources` | En enlaces a `vademecum.es`, usar URL canónica con sufijo ATC en minúsculas (`/principios-activos-<slug>-<atc>`, sin `.html` ni `+++`). |
| `forms` y `referenceSpecialties` | Sin prefijos de sitio/laboratorio en `substance` o `name` (`"DailyMed, "`, `"AEMPS, "`, `"Eurostaga, "`, `"Roemmers, "`, `"OMS, "`). Sin entradas basura (`"Medicamentos"`). |
| `review` | Conservar `status: "pending_local_review"` hasta revisión formal por un profesional sanitario local; nunca marcar `"reviewed"` automáticamente. |

---

## 3. Reglas de deduplicación y exclusión de catálogo

1. **Principio activo puro vs. combinación:** Ninguna monografía con ID de monofármaco puede contener datos clínicos de una combinación fija (ej. `etinilestradiol`, `noretisterona`, `salicilato-de-metilo`, `trigliceridos-de-cadena-media`).
2. **Representatividad multi-presentación:** Cuando un principio activo se comercialice en múltiples dosis o vías bajo la misma monografía (ej. `acetaminofen`, `difenhidramina`, `fenitoina`, `pantoprazol`, `ketoprofeno`), la monografía no puede restringir la población pediátrica o las indicaciones basándose únicamente en una presentación de alta dosis o uso hospitalario específico.
3. **Deduplicación segura:** Fusionar duplicados que representen exactamente la misma entidad activa, misma vía y misma clase ATC nivel 4 (sales/hidratos/variantes ortográficas como `enoxaparina-sodica`/`enoxaparina-sodio`, `diclofenaco`/`diclofenac-potasico`, `acido-alendronico`/`alendronato-sodico`, `acido-valproico`/`valproato-de-sodio`, y fichas `-sistemico` sin productos vinculados sobre su base canónica equivalente), preservando el `id` y `name` canónico del principio activo, conservando el contenido clínico más completo de ambas fichas, unificando `sismedAliases` y actualizando todas las referencias en `products` e `historicalProducts`.
4. **No fusionar variantes clínicamente distintas:** Conservar separadas las monografías que distingan vía, molécula biológica distinta o indicación clínica diferenciada (ej. `H02AB` sistémico vs. `D07AC`/`S01BA` tópico/oftálmico, `ketoconazol` vs `ketoconazol-topico`, `fumarato-ferroso` vs. `sulfato-ferroso`, `epoetina-alfa` vs `epoetina-beta`, `acido-acetilsalicilico` antitrombótico `B01AC06` vs. `acido-acetilsalicilico-analgesico` `N02BA01`).
5. **Exclusión de basura de catálogo:** Retirar monografías completamente vacías (0/6 secciones clínicas sin productos asociados) y excipientes puros sin productos comerciales (`acido-citrico`).

---

## 4. Validación y puerta de calidad

Todo cambio al dataset debe superar:
1. Validación Pydantic estricta (`validate_vademecum()` y round-trip `Monograph.model_validate()`).
2. Recálculo exacto de los 27 contadores de `statistics` según `src/api/vademecum/application/import_cases.py`.
3. Sincronización 1:1 entre `vademecum/vademecum_venezuela_2026-11-03.json` (**713 monografías**), `vademecum/monographs/*.json` y `vademecum/supplementary_ingredient_data.json` (con **0 monografías vacías** sin posología ni seguridad).
4. Idempotencia verificada (`curate_vademecum.py` ejecutado dos veces consecutivas produce el mismo hash SHA-256).
5. Puerta de calidad automatizada (`scripts/audit_vademecum.py`) con cero errores críticos (incluyendo símbolos `?`, `:;`, agentes truncados, contraindicaciones no marcadas en las 6 poblaciones, marcas residuales, `"este medicamento"` y URLs canónicas).
