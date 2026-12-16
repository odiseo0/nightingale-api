# Especificación funcional y de investigación: Inventario de insumos e instrumental del consultorio

**Versión:** 0.1  
**Fecha:** 2026-12-16  
**Estado:** Implementada y verificada en API y Escritorio ([D44](decisions.md#d44--módulo-de-inventario-de-consultorio-inventory--fase-1-t01--cierra-in-o01in-o08)).  
**Ámbito:** Gestión diaria de suministros, consumibles, caducidades, instrumental reutilizable, conteos cíclicos y listas de reposición en las cuentas de Nightingale (`nightingale-api` + `nightingale` escritorio).  
**Documentos relacionados:** [arquitectura de API](architecture.md), [autorización RBAC/ABAC](authorization-rbac-abac.md), [facturación administrativa](patient-billing.md), [especialidades clínicas](specialty-clinical-domains.md), [esquema físico](database-schema.md), [contrato HTTP v1](api-v1.md) y [decisiones](decisions.md).

---

## 1. Propósito y visión diaria («un paseo en el parque»)

Este documento define el componente `inventory` desde la perspectiva real de un **médico independiente** y de un **administrador o asistente de consultorio** que necesitan controlar existencias diarias sin convertir la consulta en un almacén burocrático.

### 1.1 Por qué fracasan los módulos de inventario médico tradicionales

La investigación operativa y de mercado muestra que muchos consultorios adoptan software de inventario y lo abandonan en pocas semanas para volver a notas adhesivas, hojas de cálculo o revisión visual de gavetas por tres causas concretas:

1. **Impuesto administrativo entre pacientes:** exigir formularios largos o registros obligatorios por cada par de guantes o hisopo consumido choca con turnos reales de pocos minutos entre consultas.
2. **Pérdida de confianza (*Garbage In, Garbage Out*):** cuando los registros diarios se saltan por prisa, el inventario digital deja de coincidir con el estante físico y el equipo deja de consultarlo.
3. **Tratar todo con la misma ficha:** obligar a rellenar lote, fecha de caducidad y unidad de empaque en artículos que no caducan (como un mango de bisturí, pinzas o papel de camilla) añade fricción innecesaria.

### 1.2 Los 4 momentos reales de uso cotidiano

El diseño de `inventory` optimiza únicamente las cuatro interacciones que ocurren de verdad en un consultorio:

1. **Salida o apertura rápida (5 segundos):** al abrir una caja del depósito o notar un consumo relevante, marcar `-1` (o `+1`) en un toque sin formularios.
2. **Conteo rápido semanal (5 minutos):** recorrer una ubicación (p. ej. *Depósito*, *Consultorio 1*, *Nevera*) en modo conteo cíclico y escribir las cantidades reales vistas en el estante; el sistema genera los ajustes en el Kardex automáticamente.
3. **¿Qué toca pedir hoy? (1 minuto):** abrir la lista de reposición generada automáticamente con los artículos que bajaron de su umbral mínimo (*threshold*), agrupados por proveedor habitual.
4. **Recepción de pedido (2 minutos):** confirmar la entrada de lo comprado en un flujo único (registrando vencimiento solo si el artículo caduca, y costo unitario opcional).

---

## 2. Investigación de mercado y referentes

| Referente | Fortaleza principal adoptada por Nightingale | Fricción rechazada en Nightingale |
|---|---|---|
| **Sortly** | Organización visual por **ubicaciones físicas** (*Depósito*, *Consultorio*, *Nevera*, *Esterilización*), búsqueda inmediata y simplicidad extrema para aprender en minutos. | Carece de distinción clínica entre consumibles caducables e instrumental reutilizable, y no genera listas de pedido por proveedor. |
| **ZenSupplies (ZenOne)** | Modelo de **Threshold + Par Level** (mínimo y objetivo) que calcula automáticamente cuánto pedir y consolida listas de reposición sin compras impulsivas. | Acoplamiento rígido a distribuidores y catálogos comerciales de EE. UU. |
| **Sowingo** | Control estricto de **lotes y caducidades FEFO** (*First-Expired, First-Out*) para material estéril, anestésicos y consumibles de alto valor. | Complejidad diseñada para centros quirúrgicos corporativos con flujos de cumplimiento pesado. |
| **Dentalink / Medilink / Nimbo X** *(LatAm)* | Semáforo claro de existencias, trazabilidad tipo **Kardex** por movimientos y puente posterior con costos de servicios. | Pantallas densas estilo ERP clásico con demasiados pasos para tareas de uso diario. |

---

## 3. Taxonomía real de insumos e instrumentos del consultorio

### 3.1 Las tres naturalezas operativas (`item_kind`)

| Naturaleza (`item_kind`) | Ejemplos reales en consultorio | Comportamiento operativo | Campos clave |
|---|---|---|---|
| `consumable` *(Consumible ordinario)* | Guantes (S/M/L), hisopos no estériles, bajalenguas, gasas no estériles, algodón/torundas, papel camilla, mascarillas, eyectores de saliva, bolsas rojas, rollos de esterilización | Se gasta y repone continuamente; no exige fecha de caducidad. | Stock actual, unidad práctica, **mínimo (`min_stock`)**, **objetivo (`par_level`)**, ubicación |
| `expirable_consumable` *(Consumible con vencimiento / botiquín)* | Hojas de bisturí estériles, suturas estériles, gasas estériles, carpules/frascos de anestesia, antisépticos (clorhexidina, alcohol, yodo), tiras reactivas, vacunas, ampollas de urgencias (adrenalina, dexametasona, salbutamol), resinas/flúor/sellantes | Se gasta **y caduca**; exige rotación **FEFO** y alertas previas antes del vencimiento o paso a cuarentena. | Todo lo anterior **+ lotes (`batch_code`, `expires_at`)** y alertas de caducidad |
| `reusable_instrument` *(Instrumental reutilizable y equipo menor)* | Mangos de bisturí (#3/#4), tijeras (iris/botón), pinzas (disección, Kelly/mosquito, algodoneras), portaagujas, espéculos, espejos/exploradores/sondas/fórceps dentales, estetoscopio, tensiómetro y brazaletes, otoscopio, termómetro, oxímetro, autoclave, lámpara de fotocurado | **No se consume** por paciente; circula, se esteriliza, puede dañarse, entrar en mantenimiento o darse de baja. | Cantidad total, ubicación, **estado operativo** (`operational`, `maintenance`, `damaged`, `retired`), notas de mantenimiento/calibración |

> **Ejemplo ilustrativo:** el **bisturí** combina dos naturalezas distintas: el **mango metálico** es `reusable_instrument` (existencia fija, mantenimiento/esterilización), mientras que las **hojas de bisturí** descartables son `expirable_consumable` (cajas con umbral mínimo y fecha de esterilidad/caducidad).

### 3.2 Categorías prácticas y plantillas iniciales por perfil (`starter_templates`)

El catálogo admite 7 categorías claras para ordenar el consultorio desde el primer día:

1. **Bioseguridad y EPP:** guantes por talla, mascarillas/N95, gorros, batas, caretas, jabón antibacterial, gel alcoholado, desinfectante de superficies, bolsas/cinta de esterilización.
2. **Curación, Inyectología y Procedimientos:** hisopos, bajalenguas, gasas, algodón, cintas micropore, vendas, jeringas (1/3/5/10/20 ml), agujas, catéteres, hojas de bisturí, suturas, alcohol, clorhexidina, yodopovidona, solución fisiológica.
3. **Instrumental Reutilizable:** mangos de bisturí, pinzas, tijeras, portaagujas, riñoneras, espéculos, sets básicos de exploración.
4. **Equipos de Diagnóstico y Apoyo Clínico:** estetoscopio, tensiómetros/brazaletes, termómetro, oxímetro, otoscopio/oftalmoscopio, martillo de reflejos, cintas métricas, balanza/tallímetro, nebulizador.
5. **Insumos de Especialidad:**
   - *Pediatría:* brazaletes pediátricos/neonatales, conos pequeños de otoscopio, cámaras espaciadoras, mascarillas pediátricas, bajalenguas infantiles, insumos de cadena de frío.
   - *Odontología / Odontopediatría:* carpules de anestesia, agujas cortas/largas, rollos de algodón, eyectores, resinas, ácido grabador, adhesivos, ionómeros, sellantes, flúor, limas, espejos, exploradores, sondas periodontales, fórceps.
6. **Botiquín de Urgencias:** adrenalina, hidrocortisona/dexametasona, antihistamínicos, analgésicos/antipiréticos, salbutamol, sales de rehidratación, glucosa.
7. **Residuos Biológicos y Apoyo de Consultorio:** contenedores rígidos para punzocortantes, bolsas rojas biocontaminadas, bolsas comunes, papel de camilla, toallas de papel, papelería.

La aplicación ofrecerá **plantillas de arranque estáticas** (`general`, `pediatrics`, `dentistry`) que el propietario puede importar de forma idempotente al activar el módulo para no empezar con una tabla vacía.

---

## 4. Decisiones base (`IN-D01`–`IN-D08`), alcance y exclusiones

| ID | Decisión propuesta | Consecuencia |
|---|---|---|
| `IN-D01` | Tres naturalezas explícitas (`consumable`, `expirable_consumable`, `reusable_instrument`) | La interfaz oculta lotes/vencimientos cuando no aplican y evita tratar activos reutilizables como descartables. |
| `IN-D02` | Umbral mínimo (`min_stock`) + Stock objetivo (`par_level`) | El sistema deriva automáticamente estado (`out_of_stock`, `low_stock`, `ok`) y cantidad sugerida a pedir `max(par_level - current_qty, 0)`. |
| `IN-D03` | Unidad práctica de conteo configurable por artículo (`unit`, `box`, `pack`, `bottle`, `roll`, `set`, `kit`, `tray`) + nota opcional de equivalencia | Permite contar por cajas o paquetes (estilo *Two-Bin Kanban*) sin obligar a contar piezas individuales en consumibles de alta rotación. |
| `IN-D04` | Kardex inmutable append-only para todo cambio de cantidad | Todo movimiento registra motivo, actor, fecha, origen y referencia; los conteos rápidos generan ajustes trazables sin borrar historia. |
| `IN-D05` | Lotes y rotación FEFO solo para `expirable_consumable` | Alerta por tramos (p. ej. 90 / 60 / 30 días y vencidos) y cuarentena explícita (`quarantined`) para impedir consumo accidental de lotes vencidos. |
| `IN-D06` | Compras adaptadas a consultorios privados LatAm (proveedores + lista WhatsApp/PDF + recepción en 1 flujo) | No requiere integraciones EDI con distribuidores; el pedido se copia listo para enviar por WhatsApp o imprimir, y al recibir suma stock al Kardex. |
| `IN-D07` | Aislamiento estricto frente a historia clínica y facturación de pacientes | Sin PII de pacientes, sin descuentos automáticos desde notas clínicas en v1 y sin acoplar precios de pacientes (`billing`) al stock. |
| `IN-D08` | Costo unitario de compra opcional en moneda explícita (`USD` / `VES`, decimal exacto) | No bloquea el uso diario si se deja vacío (`null`), pero deja listo el puente limpio hacia analítica futura de costos y márgenes. |

### 4.1 Incluye
- Ubicaciones internas de la cuenta (*Depósito*, *Consultorio 1*, *Nevera*, *Esterilización*).
- Directorio sencillo de proveedores (nombre, contacto/teléfono/WhatsApp, correo, notas).
- Catálogo tipado de artículos por cuenta con versión optimista y archivo lógico (`active | inactive`).
- Lotes con código y fecha de vencimiento + estado (`active | quarantined | depleted`) para `expirable_consumable`.
- Bitácora Kardex inmutable (`purchase_in`, `usage_out`, `cycle_count_adjustment`, `waste_expired`, `waste_damaged`, `return_in`, `maintenance_out`, `maintenance_in`).
- Modo de conteo rápido por ubicación y estado operativo de instrumental reutilizable.
- Lista automática de reposición y órdenes internas de compra (`draft | sent | received | cancelled`) con exportación de texto para WhatsApp y vista imprimible/PDF.

### 4.2 Excluye (fuera de v1)
- Contabilidad general, impuestos, facturas fiscales de compra o cuentas por pagar a proveedores.
- Integraciones EDI o pedidos electrónicos automáticos contra plataformas de distribuidores.
- Dispensación clínica a pacientes, prescripción electrónica o acoplamiento con `vademecum`.
- Descuento automático de insumos al guardar notas clínicas o citas (se evaluará en una fase posterior opcional).
- Transferencias entre múltiples sedes/sucursales independientes (alcance actual de Nightingale: una cuenta = un consultorio).

---

## 5. Modelo conceptual de datos

Sin sustituir a [database-schema.md](database-schema.md) (donde se formalizará el esquema físico en `T02` del plan de API), el componente `inventory` posee siete entidades conceptuales aisladas por `account_id`:

| Entidad conceptual | Responsabilidad | Reglas clave |
|---|---|---|
| `inventory_locations` | Espacios físicos dentro del consultorio (*Depósito*, *Consultorio 1*, *Nevera*) | Única por `(account_id, lower(btrim(name)))`; estado `active | inactive`. |
| `inventory_suppliers` | Proveedores habituales para reposición | Nombre, teléfono/WhatsApp, correo y notas; estado `active | inactive`. |
| `inventory_items` | Ficha del insumo o instrumento | `item_kind`, `category`, `counting_unit`, `pack_size_note`, `min_stock`, `par_level`, `current_qty`, `location_id`, `preferred_supplier_id`, `instrument_status`, `last_unit_cost`, `cost_currency`, `version`. |
| `inventory_batches` | Lotes y caducidades de `expirable_consumable` | `batch_code`, `expires_at`, `qty_remaining`, `status` (`active | quarantined | depleted`); suma de lotes coherente con `current_qty`. |
| `inventory_movements` | Kardex append-only inmutable | `movement_kind`, `qty_delta`, `qty_before`, `qty_after`, `reason`, `batch_id` opcional, `restock_order_id` opcional, `actor_id`, `occurred_at`. |
| `inventory_restock_orders` | Pedidos de reposición agrupados por proveedor | `supplier_id`, `status` (`draft | sent | received | cancelled`), `notes`, `ordered_at`, `received_at`, `version`. |
| `inventory_restock_order_items` | Líneas del pedido de reposición | `item_id`, `requested_qty`, `received_qty`, `unit_cost`, `cost_currency`, `expires_at` opcional al recibir. |

### 5.1 Reglas de integridad en PostgreSQL
- Toda entidad tiene `account_id` obligatorio y claves foráneas compuestas por cuenta para impedir referencias cruzadas entre cuentas.
- Identificadores `UUIDv7` validados por restricción `CHECK`.
- Cantidades no negativas (`current_qty >= 0`, `min_stock >= 0`, `par_level >= min_stock` cuando ambos existen).
- Costo unitario opcional con `Numeric(12, 2)` y `cost_currency IN ('USD', 'VES')` coherente (`(last_unit_cost IS NULL AND cost_currency IS NULL) OR (last_unit_cost IS NOT NULL AND last_unit_cost >= 0 AND cost_currency IS NOT NULL)`).
- Movimientos concurrentes sobre un artículo bloquean la fila con `SELECT ... FOR UPDATE` en una sola transacción `transaction(db)` con `commit=False` en DAOs.

---

## 6. Autorización y fronteras de arquitectura

### 6.1 Permisos propios del componente
Siguiendo el estándar de `authorization-rbac-abac.md` y `D27`:

- **Propietario:** acceso completo de lectura, uso diario y administración de inventario en su cuenta.
- **Asistentes:** inician sin acceso por defecto (`'none'` en `account_memberships`) y reciben permisos explícitos configurados por el propietario (online, auditado, con invalidación de capturas/cursores).
- **Aislamiento estricto:** ningún permiso clínico (`ClinicalPermissions`) ni financiero (`billing_*`) concede acceso a `inventory`, ni `inventory` otorga lectura clínica o de facturación.

Acciones propuestas en el catálogo (sujetas a confirmación final en `IN-O01`):

| Acción | Capacidad |
|---|---|
| `inventory_read` | Ver tablero de existencias, alertas, Kardex, ubicaciones, proveedores y lista de reposición. |
| `inventory_use` | Registrar consumos rápidos (`-1/+1`), movimientos cotidianos de uso y conteo rápido en ubicación autorizada. |
| `inventory_manage` | Crear/editar/desactivar artículos, ajustar umbrales (`min_stock`/`par_level`), gestionar lotes/cuarentena, ubicaciones, proveedores y órdenes de reposición. |

### 6.2 Fronteras entre componentes
- `inventory` consume únicamente casos públicos y tipos de `accounts` (contexto/permisos), `sync` y `audit`.
- `inventory` **no** importa repositorios ni modelos de `clinical_records`, `patients`, `appointments`, `vademecum` o `billing`.
- En el escritorio, las búsquedas globales de pacientes jamás devuelven artículos de inventario, ni el inventario almacena datos de pacientes.

---

## 7. Sincronización, offline y resolución de conflictos

1. **Lectura y trabajo diario 100% offline:** el escritorio conserva en SQLite la última proyección autorizada de artículos, ubicaciones, proveedores, lotes, alertas y movimientos recientes. Las salidas rápidas (`-1/+1`), conteos rápidos locales y borradores de reposición funcionan sin red mediante `sync_outbox` y transacciones `IMMEDIATE`.
2. **Operaciones basadas en delta vs. versión esperada:**
   - Los movimientos de consumo/entrada (`RecordInventoryMovement`) expresan un **delta idempotente** (`operationId`, `qtyDelta`, `movementKind`) para evitar que dos asistentes que marcaron `-1` en equipos distintos se sobrescriban entre sí.
   - Si al sincronizar un consumo offline el stock remoto ya bajó y el delta causaría saldo negativo, se aplica la política definida en `IN-O03` (rechazo con intención conservada para revisión o tope controlado sin saldo negativo silencioso).
   - La edición de metadatos del artículo (nombre, umbral mínimo, stock objetivo, estado) usa control optimista con `expectedVersion`.
3. **Operaciones estrictamente online:** cambios de permisos de miembros (`SetMemberInventoryPermissions`) y acciones administrativas sobre conflictos ya escalados.
4. **Audiencia de sync dedicada:** audiencia cerrada `inventory` (separada de `members` y de audiencias clínicas/financieras) que proyecta snapshot `REPEATABLE READ` y deltas incrementales solo a miembros con `inventory_read`.

---

## 8. Experiencia diaria en escritorio («un paseo en el parque»)

La interfaz del escritorio debe cumplir `DESIGN.md`, `DESIGN-RULES.md`, `laws-of-ux` y *Modern Web Guidance*: tema claro único, tipografía Montserrat (títulos) y Mulish (cuerpo/tablas con `tabular-nums` en todas las cifras), íconos Phosphor únicamente, sincronización normal invisible y **cero significado comunicado solo por color** (siempre acompañar estado con etiqueta e ícono).

La experiencia se concentra en **3 vistas limpias**:

1. **Tablero de Estado Diario (`Inventario`):**
   - **Banda superior de alertas accionables:** tarjetas sobrias con conteo exacto para *Agotados*, *Bajo mínimo (para pedir)* y *Por vencer ($\le$ 30 días) / Vencidos*, clicables para filtrar al instante.
   - **Barra de filtro compacta:** búsqueda instantánea por nombre/SKU, filtro por categoría, ubicación y naturaleza (`Consumibles` / `Caducables` / `Instrumental`).
   - **Filas limpias con acción en 1 clic:** nombre, ubicación, unidad práctica, barra o semáforo textual (`Óptimo` / `Bajo mínimo` / `Agotado`), existencias con `tabular-nums`, y botones `-` / `+` para registrar consumo o reposición inmediata (respetando permisos `inventory_use`).
2. **Modo «Conteo Rápido» (auditoría cíclica por ubicación):**
   - El usuario elige una ubicación (*Depósito*, *Consultorio 1*, *Nevera*).
   - Aparece una lista enfocada operable 100% por teclado (`Tab` / `Enter` entre filas): solo muestra stock en sistema y un campo numérico para ingresar el **conteo físico real**, mostrando en vivo la diferencia (`+2`, `-1`, `0`) antes de confirmar todos los ajustes en una sola operación.
3. **«Lista de Reposición» y Recepción de Pedidos:**
   - Lista automática de todos los artículos por debajo de `min_stock`, mostrando `stock actual`, `objetivo (par)` y `cantidad sugerida`, agrupados por **proveedor habitual**.
   - **Acción rápida «Copiar pedido para WhatsApp»** (texto limpio con nombre del insumo, unidad y cantidad) y **vista imprimible / PDF**.
   - **Acción «Recibir pedido»:** permite confirmar lo que llegó, ajustar cantidades realmente recibidas, capturar fecha de vencimiento/lote únicamente para artículos `expirable_consumable` y registrar costo unitario opcional.

---

## 9. Puente futuro hacia `services`, `billing` y `analytics`

Sin agregar complejidad en v1, esta arquitectura deja preparado el crecimiento natural hacia rentabilidad del consultorio:

1. **Costos unitarios listos:** al guardar opcionalmente `last_unit_cost` y `cost_currency` (`USD` / `VES`) en compras/recepciones, el consultorio acumula historial real de precios de reposición sin fricción obligatoria.
2. **Correlación futura con servicios (`services` + `analytics`):** en una etapa posterior podrá añadirse una plantilla opcional de consumo estándar por servicio (o registro de insumos consumidos en procedimientos) para que el componente `analytics` cruce ingresos de `billing` contra costo real de insumos consumidos en `inventory` y calcule margen por procedimiento y consumo mensual del consultorio.

---

## 10. Decisiones cerradas (`D44` · `IN-O01`–`IN-O08`)

Las ocho decisiones abiertas quedan cerradas en [D44](decisions.md#d44--módulo-de-inventario-de-consultorio-inventory--fase-1-t01--cierra-in-o01in-o08) (aceptadas por el usuario en `C01` el 2026-12-16):

| ID | Decisión | Definición propuesta (`D44`) |
|---|---|---|
| `IN-O01` | Granularidad de permisos de asistentes | Tres acciones independientes en `account_memberships`: `inventory_read`, `inventory_use`, `inventory_manage` (`'none' \| 'granted'`, defecto `'none'`). |
| `IN-O02` | Tipo numérico de cantidades | Enteros no negativos (`>= 0`) sobre `counting_unit` (`unit`, `box`, `pack`, `bottle`, `roll`, `set`, `kit`, `tray`) + `pack_size_note` opcional. |
| `IN-O03` | Consumo offline con stock remoto insuficiente | Rechazo `409 CONFLICT` (`INSUFFICIENT_STOCK`), sin saldo negativo silencioso; el escritorio conserva la intención en «Por revisar». |
| `IN-O04` | Lote en salida rápida `-1` (`expirable_consumable`) | FEFO automático (`expires_at ASC, id ASC`) solo sobre lotes `active` vigentes (`expires_at >= fecha_civil_local_cuenta`) si no se indica `batchId`. |
| `IN-O05` | Ventanas de alerta de vencimiento | Bandas fijas deterministas en lectura: `expired` (`<0d`), `expiring_30d` (`0..30d`), `expiring_60d` (`31..60d`), `expiring_90d` (`61..90d`), `valid` (`>90d`). |
| `IN-O06` | Mantenimiento de `reusable_instrument` | `instrument_status` (`operational \| in_sterilization \| maintenance \| damaged \| retired`) + `maintenance_notes` y `next_maintenance_date` opcionales. |
| `IN-O07` | Formato de orden de reposición | Texto formateado para WhatsApp + vista imprimible directa en escritorio (sin PDF en API en v1), con estado persistido en `inventory_restock_orders`. |
| `IN-O08` | Plantillas de arranque por especialidad | Catálogo estático de solo lectura (`general`, `pediatrics`, `dentistry`) en dominio, aplicable de forma idempotente vía `template_item_code`. |
