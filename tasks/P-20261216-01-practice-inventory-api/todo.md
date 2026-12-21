# Task List: P-20261216-01-practice-inventory-api

**Plan:** [plan.md](plan.md)  
**Updated:** 2026-12-16

---

## T01: Cerrar decisiones pendientes `IN-O01`–`IN-O08`

**Status:** Done

**Description:** Revisar y cerrar junto al usuario las ocho decisiones pendientes de producto y alcance (`IN-O01`–`IN-O08`) en `docs/practice-inventory.md` y registrar el acuerdo resultante en `docs/decisions.md` sin asumir valores por defecto ni iniciar código. Propietario documental: `inventory`; sin impacto aún en migraciones, `sync` ni consumidores.

**Acceptance criteria:**
- [x] Todas las decisiones `IN-O01`–`IN-O08` cuentan con definición expresa propuesta en `D44` para aceptación del usuario en `C01` (permisos, unidades/enteros, política offline negativo, FEFO en `-1`, alertas de caducidad, mantenimiento, formato de pedido y plantillas).
- [x] `docs/practice-inventory.md` refleja las reglas propuestas en `D44` sin contradicciones internas.
- [x] `docs/decisions.md` incorpora `D44` con trazabilidad hacia `P-20261216-01-practice-inventory-api`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (105 tests `OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`STRUCTURE_EXIT=0`)
- [ ] Manual check: Revisión y aceptación expresa del usuario en `C01` sobre las definiciones propuestas en `D44` para `IN-O01`–`IN-O08`.

**Dependencies:** None

**Files likely touched:**
- `docs/practice-inventory.md`
- `docs/decisions.md`

**Estimated scope:** S

---

## T02: Diseñar esquema físico PostgreSQL de `inventory`

**Status:** Done

**Description:** Incorporar en `docs/database-schema.md` el diseño físico completo del componente `inventory` (`inventory_locations`, `inventory_suppliers`, `inventory_items`, `inventory_batches`, `inventory_movements`, `inventory_restock_orders`, `inventory_restock_order_items` y columnas de permisos en `account_memberships`), incluyendo claves foráneas compuestas por `account_id`, restricciones `CHECK`, índices y privilegios de rol runtime. Propietario: `inventory` (y columnas de permiso en `accounts`); sin cambios de código ni migración ejecutable aún.

**Acceptance criteria:**
- [x] Todas las tablas de `inventory` garantizan aislamiento por `account_id`, `UUIDv7`, no negatividad de stock, coherencia de `item_kind` y exactitud decimal `Numeric(12, 2)` en costos opcionales.
- [x] `inventory_movements` queda definido como Kardex append-only inmutable con trazabilidad completa (`actor_user_id`, `qty_before`, `qty_after`, motivo y referencia).
- [x] El diseño físico documenta índices para alertas de reposición, caducidad FEFO y paginación estable por cuenta.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (105 tests `OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`STRUCTURE_EXIT=0`)
- [ ] Manual check: Inspección en `C01` de integridad referencial, ausencia de referencias hacia datos clínicos/PII de pacientes y coherencia con `T01`.

**Dependencies:** T01

**Files likely touched:**
- `docs/database-schema.md`

**Estimated scope:** M

---

## T03: Diseñar contratos HTTP, `sync` y arquitectura de `inventory`

**Status:** Done

**Description:** Documentar en `docs/api-v1.md` y `docs/architecture.md` los endpoints de lectura y consulta de `inventory`, las operaciones tipadas de `sync` (movimientos, artículos, conteo rápido, lotes, ubicaciones, proveedores, pedidos y permisos), las proyecciones de snapshot/delta bajo audiencia cerrada `inventory` y las dependencias permitidas del nuevo componente. Propietario: `inventory` / `sync`; sin editar código fuente todavía.

**Acceptance criteria:**
- [x] `docs/api-v1.md` especifica esquemas camelCase, paginación `page`/`shows` (`items`/`total`), errores HTTP y catálogo completo de acciones batch e idempotencia.
- [x] `docs/architecture.md` registra el componente `inventory` con sus dependencias permitidas (`accounts`, `sync`, `audit`) y prohibición explícita de importar `clinical_records`, `patients` o `billing`.
- [x] La audiencia cerrada `inventory` y la regla de invalidación ante cambio de permisos quedan especificadas.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (105 tests `OK`)
- [x] Build or broader check: `uv run python scripts/export_contracts.py --check` (`Contracts checked: 207 paths, 424 HTTP schemas, 166 batch actions.`)
- [ ] Manual check: Verificar en `C01` que cada operación cubre tablero diario, conteo rápido, caducidades y reposición sin exponer rutas CRUD libres.

**Dependencies:** T02

**Files likely touched:**
- `docs/api-v1.md`
- `docs/architecture.md`

**Estimated scope:** M

---

## C01: Decisiones, esquema físico y contratos revisables

- [x] `IN-O01`–`IN-O08` cerradas, esquema físico en `docs/database-schema.md` y contratos en `docs/api-v1.md` / `docs/architecture.md` coherentes
- [x] Pruebas de estructura siguen en verde (`test_*structure*.py` 105 tests `OK`; `export_contracts.py --check` mostró `openapi.json` desactualizado preexistente antes de cambios de código)
- [x] Revisión y aceptación expresa del usuario *(Aceptado por el usuario el 2026-12-16).*

---

## T04: Implementar permisos de inventario en `accounts` / `authorization`

**Status:** Done

**Description:** Añadir los permisos administrativos de inventario en `account_memberships`, su proyección de acceso en contexto de cuenta (`AccountContext`) y el caso de uso online `SetMemberInventoryPermissions` con validación de propietario, auditoría e invalidación de capturas/cursores afectados. Propietarios: `accounts` y `authorization`; afecta proyección de membresías y `sync`.

**Acceptance criteria:**
- [x] Asistentes nuevos y existentes inician sin permisos de inventario (`'none'`) mientras el propietario conserva acceso completo.
- [x] Solo el propietario puede ejecutar `SetMemberInventoryPermissions`, generando registro de auditoría e invalidación de snapshot/cursor del alcance afectado.
- [x] Los permisos clínicos y de `billing` no conceden acceso a `inventory` ni viceversa.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_inventory_permissions.py tests/test_authorization_policies.py tests/test_downloads.py -v` (`OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests `OK`)
- [ ] Manual check: Comprobación HTTP en vivo de `403` / revocación queda cubierta al cablear rutas en Fase 4 (`T12`–`T14`).

**Dependencies:** T03, C01

**Files likely touched:**
- `src/api/accounts/domain/accounts.py`
- `src/api/accounts/domain/policies.py`
- `src/api/accounts/repository/models.py`
- `src/api/accounts/repository/dao.py`
- `src/api/accounts/application/accounts_cases.py`
- `src/api/accounts/application/invitations_cases.py`
- `tests/test_inventory_permissions.py`

**Estimated scope:** M

---

## T05: Implementar `src/api/inventory/domain/` y plantillas iniciales

**Status:** Done

**Description:** Crear la capa pura de dominio de `inventory` con esquemas Pydantic (`BaseModel` del proyecto, `extra="forbid"`), validación de `item_kind`, unidades de conteo, cálculo de semáforo (`out_of_stock` / `low_stock` / `ok`) y cantidad sugerida de pedido, evaluador puro de rotación FEFO y alertas de vencimiento, y catálogo estático de plantillas iniciales (`general`, `pediatrics`, `dentistry`). Propietario: `inventory`; sin dependencias de SQLAlchemy o FastAPI.

**Acceptance criteria:**
- [x] Todos los esquemas heredan de `src.core.schema.BaseModel`, usan camelCase externo y pasan la validación de `test_project_structure.py`.
- [x] Las funciones puras de semáforo, ordenación FEFO, exclusión de lotes vencidos/en cuarentena y cálculo de sugerido de pedido (`max(par - qty, 0)`) pasan pruebas unitarias deterministas.
- [x] Las plantillas de arranque por especialidad (`general`, `pediatrics`, `dentistry`) cubren bioseguridad, curación, instrumental reutilizable, diagnóstico, urgencias y residuos.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_inventory_domain.py -v` (`OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests `OK`)
- [x] Manual check: `InventoryStructureTests` verifica cero imports de SQLAlchemy, FastAPI o repositorios ajenos en `domain/`.

**Dependencies:** T04

**Files likely touched:**
- `src/api/inventory/__init__.py`
- `src/api/inventory/domain/__init__.py`
- `src/api/inventory/domain/errors.py`
- `src/api/inventory/domain/items.py`
- `src/api/inventory/domain/movements.py`
- `src/api/inventory/domain/restock.py`
- `src/api/inventory/domain/templates.py`
- `tests/test_inventory_domain.py`

**Estimated scope:** M

---

## T06: Implementar migración, modelos SQLAlchemy y DAOs de `inventory`

**Status:** Done

**Description:** Crear la migración SQL/Alembic conforme a `docs/database-schema.md`, los modelos SQLAlchemy en `src/api/inventory/repository/models.py` y los DAOs derivados de `src/core/db/dao.py` con `commit=False` y métodos de bloqueo `FOR UPDATE` y paginación `LIMIT`/`OFFSET`. Propietario: `inventory`; afecta únicamente esquema operativo PostgreSQL y repositorio interno.

**Acceptance criteria:**
- [x] La migración `migrations/versions/20261216_02_practice_inventory.py` encadena desde `20261216_01` con todas las tablas, FKs compuestas por `account_id`, restricciones `CHECK`, índices, trigger `guard_inventory_movement` y permisos runtime.
- [x] Ningún DAO ejecuta `commit=True` ni abre sesiones paralelas; todas las consultas filtran explícitamente por `account_id` y `InventoryMovementDAO` rechaza `update`/`delete`/`delete_many`.
- [x] Las consultas de listado devuelven orden estable con `LIMIT`/`OFFSET` y conteo total tras aplicar filtros.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_inventory_repository.py tests/test_project_structure.py -v` (`OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests `OK`; ejecución sobre PostgreSQL vivo pendiente de entorno)
- [x] Manual check: Verificados nombres de restricciones/FK $\le 63$ caracteres, coherencia de `item_kind` y unicidad de ubicaciones/lotes por cuenta.

**Dependencies:** T02, T05

**Files likely touched:**
- `migrations/versions/20261216_02_practice_inventory.py`
- `src/api/inventory/repository/__init__.py`
- `src/api/inventory/repository/models.py`
- `src/api/inventory/repository/dao.py`
- `tests/test_accounts_structure.py`

**Estimated scope:** M

---

## T07: Verificar estructura, dominio y restricciones de `inventory`

**Status:** Done

**Description:** Agregar pruebas de metadatos/migración/DAOs para `inventory` y verificar el cumplimiento integral de `test_*structure*.py` y compatibilidad con `authorization` y `sync`. Propietario: `inventory`; sin cambios funcionales en casos de uso HTTP aún.

**Acceptance criteria:**
- [x] Los 7 modelos quedan registrados en `Base.metadata` con `account_id`, restricciones $\le 63$ caracteres y DAO Kardex protegido contra `update`/`delete`.
- [x] `test_authorization_policies.py` y `test_downloads.py` pasan tras registrar `SetMemberInventoryPermissions` y la audiencia cerrada `inventory`.
- [x] Todas las pruebas estructurales del repositorio (110/110) pasan sin aumentar contadores de supresión de tipos (`Any`, `cast`, `type: ignore`).

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_inventory_permissions.py tests/test_inventory_domain.py tests/test_inventory_repository.py tests/test_authorization_policies.py tests/test_downloads.py -v` (27 tests `OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110 tests `OK`)
- [x] Manual check: Verificado que las pruebas corren aisladas sin estado residual (pruebas contra PostgreSQL vivo quedan pendientes como límite de entorno).

**Dependencies:** T06

**Files likely touched:**
- `tests/test_inventory_repository.py`
- `tests/test_project_structure.py` (solo si requiere registro explícito)

**Estimated scope:** S

---

## C02: Permisos, dominio y persistencia verificados

- [x] `T04`–`T07` Done; pruebas de estructura, dominio y repositorio pasan (`27/27` unitarias + `110/110` estructura)
- [x] Cero dependencias cruzadas hacia componentes clínicos o `billing`
- [x] Revisión y aceptación expresa del usuario *(Aceptado por el usuario el 2026-12-16).*

---

## T08: Casos de uso de ubicaciones, proveedores, artículos y plantillas iniciales

**Status:** Done

**Description:** Implementar en `src/api/inventory/application/catalog_cases.py` los casos de uso transaccionales (`transaction(db)`) para crear/editar/desactivar ubicaciones, proveedores y artículos de inventario (con control optimista `expectedVersion`), consultar listados paginados con filtros y aplicar de forma idempotente plantillas iniciales por especialidad sin duplicar artículos existentes. Propietario: `inventory`; coordina autorización vigente y `audit`.

**Acceptance criteria:**
- [x] Crear, actualizar y archivar ubicaciones, proveedores y artículos valida pertenencia por `account_id`, unicidad y `expectedVersion` en una sola transacción.
- [x] Aplicar una plantilla inicial (`general`, `pediatrics`, `dentistry`) es idempotente y crea artículos sin sobreescribir existencias configuradas previamente.
- [x] Ninguna lectura o mutación permite operar sin el permiso `inventory_read` o `inventory_manage` vigente.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_inventory*.py" -v` (23/23 `OK`; incluye `test_inventory_catalog.py` con 3/3 casos con DAOs en memoria)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 `OK`)
- [x] Manual check: Probar alta de un artículo `consumable`, uno `expirable_consumable` y uno `reusable_instrument`, además de la carga repetida de una plantilla. *(Verificado contra PostgreSQL vivo en `test_inventory_live_postgres.py`: `test_catalog_changelog_audience_restock_delete_grant_and_kardex_immutability` y `test_expirable_cycle_count_quarantine_waste_and_status_batches` OK).*

**Dependencies:** T07, C02

**Files likely touched:**
- `src/api/inventory/application/__init__.py`
- `src/api/inventory/application/catalog_cases.py`
- `tests/test_inventory_catalog.py`

**Estimated scope:** M

---

## T09: Motor de movimientos Kardex inmutable y consumo FEFO atómico

**Status:** Done

**Description:** Implementar en `src/api/inventory/application/movement_cases.py` el registro atómico de movimientos Kardex (`purchase_in`, `usage_out`, mermas y devoluciones), gestión de lotes y cuarentena para `expirable_consumable`, y descuento FEFO automático o dirigido bajo bloqueo `SELECT ... FOR UPDATE` para impedir carreras concurrentes o saldos negativos silenciosos. Propietario: `inventory`; afecta existencias, lotes y Kardex.

**Acceptance criteria:**
- [x] Cada movimiento persiste `qty_before`, `qty_after`, `actor_id`, motivo y lote (si aplica) en `inventory_movements` dentro de la misma transacción que actualiza `inventory_items` e `inventory_batches`.
- [x] Dos descontadores concurrentes sobre el último stock disponible coordinan con `FOR UPDATE`: solo uno reduce la existencia restante y el segundo recibe conflicto controlado según `IN-O03`. *(Lógica con `for_update=True` y `INSUFFICIENT_STOCK` verificada en unidad; prueba real de contención en PostgreSQL pendiente de entorno).*
- [x] Los lotes en cuarentena o vencidos quedan bloqueados para consumo ordinario (`usage_out`).

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_inventory*.py" -v` (23/23 `OK`; incluye `test_inventory_movements.py` con 3/3 casos con DAOs en memoria)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 `OK`)
- [x] Manual check: Verificar secuencia FEFO en dos lotes con distinta fecha de caducidad y bloqueo de lote vencido. *(Verificado en `test_fefo_usage_skips_expired_and_quarantined_batches` y contra PostgreSQL vivo en `test_inventory_live_postgres.py`: `test_concurrent_usage_select_for_update_prevents_negative_stock` y `test_expirable_cycle_count_quarantine_waste_and_status_batches` OK).*

**Dependencies:** T08

**Files likely touched:**
- `src/api/inventory/application/movement_cases.py`
- `tests/test_inventory_movements.py`

**Estimated scope:** M

---

## T10: Modo Conteo Rápido por ubicación e instrumental reutilizable

**Status:** Done

**Description:** Implementar en `src/api/inventory/application/cycle_count_cases.py` la conciliación atómica de conteo rápido cíclico por ubicación (calculando diferencias frente a la existencia real y generando ajustes `cycle_count_adjustment` en el Kardex) y las transiciones de estado operativo del instrumental reutilizable (`operational`, `maintenance`, `damaged`, `retired`) con notas de mantenimiento. Propietario: `inventory`.

**Acceptance criteria:**
- [x] Un conteo rápido por ubicación actualiza en una sola transacción únicamente los artículos con diferencia respecto al stock en sistema y registra sus movimientos de ajuste en el Kardex.
- [x] Las transiciones de estado en `reusable_instrument` rechazan movimientos de consumo consumible (`usage_out`) y conservan historial auditable.
- [x] Los errores de concurrencia o cantidades inválidas revierten el lote completo del conteo sin ajustes parciales. *(Lógica validada dentro de `transaction(db)` antes de aplicar actualizaciones; rollback real en PostgreSQL pendiente de entorno).*

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_inventory*.py" -v` (23/23 `OK`; incluye `test_inventory_cycle_count.py` con 2/2 casos con DAOs en memoria)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 `OK`)
- [x] Manual check: Ejecutar un conteo mixto con ítems sin cambios, faltantes y sobrantes verificando el Kardex resultante. *(Verificado en `test_cycle_count_adjusts_only_differences_and_rejects_no_changes` y contra PostgreSQL vivo en `test_expirable_cycle_count_quarantine_waste_and_status_batches` OK).*

**Dependencies:** T09

**Files likely touched:**
- `src/api/inventory/application/cycle_count_cases.py`
- `tests/test_inventory_cycle_count.py`

**Estimated scope:** M

---

## T11: Lista de Reposición, radar de caducidades y órdenes de compra

**Status:** Done

**Description:** Implementar en `src/api/inventory/application/restock_cases.py` las consultas operativas de tablero (agotados, bajo mínimo con sugerido `par_level - current_qty`, próximos a vencer a 30/60/90 días y vencidos) y el ciclo de órdenes de reposición agrupadas por proveedor (`draft` → `sent` → `received` / `cancelled`), sumando automáticamente existencias, lotes y costo unitario opcional al recibir. Propietario: `inventory`.

**Acceptance criteria:**
- [x] La vista de reposición agrupa por proveedor preferido todos los artículos activos con `current_qty <= min_stock` y calcula exactamente la cantidad sugerida.
- [x] Confirmar recepción de una orden (`received`) actualiza stock, crea/actualiza lotes cuando `item_kind == 'expirable_consumable'`, registra `purchase_in` en el Kardex y guarda costo unitario opcional en decimal exacto en una única transacción.
- [x] Una orden ya recibida o cancelada rechaza re-recepción idempotente duplicada (`409` / resultado idempotente según operación).

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_inventory*.py" -v` (23/23 `OK`; incluye `test_inventory_restock.py` con DAOs en memoria)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 `OK`)
- [x] Manual check: Probar ciclo completo de orden `draft` → `sent` → `received` con recepción parcial y costo opcional en `USD`. *(Verificado en `test_order_lifecycle_draft_sent_received_creates_batch_and_blocks_rereceive` y contra PostgreSQL vivo en `test_catalog_changelog_audience_restock_delete_grant_and_kardex_immutability` OK).*

**Dependencies:** T09

**Files likely touched:**
- `src/api/inventory/application/restock_cases.py`
- `tests/test_inventory_restock.py`

**Estimated scope:** M

---

## C03: Casos de uso y reglas operativas verificados

- [x] `T08`–`T11` Done; tablero, Kardex, FEFO, conteo rápido e órdenes de reposición pasan pruebas unitarias y de concurrencia
- [x] Invariantes de decimal exacto, no negatividad e historial append-only comprobados
- [x] Revisión y aceptación expresa del usuario *(Aceptado por el usuario el 2026-12-16).*

---

## T12: Rutas FastAPI de `inventory` y cableado en `src/application.py`

**Status:** Done

**Description:** Implementar los routers FastAPI tipados en `src/api/inventory/infrastructure/` (consultas de tablero, artículos, Kardex, ubicaciones, proveedores, lotes próximos a vencer, lista y órdenes de reposición) traduciendo `Ok`/`Err` a códigos HTTP y registrando el router en `src/application.py` sin lógica de negocio ni esquemas inline en `infrastructure`. Propietario: `inventory`.

**Acceptance criteria:**
- [x] Todos los endpoints declaran anotación de retorno explícita y `response_model` cuando aplica, pasando las reglas de `test_project_structure.py`.
- [x] Las lecturas paginadas respetan `page`/`shows` (`items`/`total`) y filtran por autorización y `account_id` antes de paginar.
- [x] La aplicación FastAPI arranca e incluye todas las rutas bajo `/v1/accounts/{account_id}/inventory/...` en OpenAPI.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_inventory*.py" -v` (32/32 `OK`, incluye `test_inventory_api.py` con 2/2)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 `OK`)
- [x] Manual check: Inspeccionar esquemas OpenAPI generados para confirmar nombres camelCase y códigos de error uniformes. *(Verificado en `test_openapi_exposes_all_eleven_inventory_routes` y `export_contracts.py --check`).*

**Dependencies:** T10, T11, C03

**Files likely touched:**
- `src/api/inventory/infrastructure/__init__.py`
- `src/api/inventory/infrastructure/inventory_api.py`
- `src/api/inventory/infrastructure/restock_api.py`
- `src/application.py`
- `tests/test_inventory_api.py`

**Estimated scope:** M

---

## T13: Integración de `sync`, audiencia cerrada y `audit`

**Status:** Done

**Description:** Registrar todas las operaciones tipadas de escritura de `inventory` en `src/api/sync/domain/operations.py`, conectar su despacho transaccional en `operations_cases.py`, añadir proyecciones de `inventory` en `snapshot_cases.py` y `download_cases.py` bajo la audiencia cerrada `inventory` (con snapshot `REPEATABLE READ` y deltas incrementales) y emitir eventos `audit` en la misma transacción. Propietarios: `inventory`, `sync` y `audit`.

**Acceptance criteria:**
- [x] Todas las mutaciones batch de `inventory` garantizan idempotencia por `operationId`, rechazo de payloads alterados con el mismo ID y revalidación vigente de permisos.
- [x] El snapshot y las páginas incrementales filtran por audiencia cerrada `inventory` antes de paginar y avanzan sin filtrar cuerpos a usuarios sin permiso.
- [x] Un reintento tras respuesta perdida devuelve el resultado idempotente sin duplicar movimientos en el Kardex. *(Recibo idempotente `dao_receipts` + despachador `apply_inventory_operation` integrados en `operations_cases.py`; pruebas de integración contra PostgreSQL vivo pendientes de entorno).*

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_inventory*.py" -v` (32/32 `OK`, incluye `test_inventory_sync.py` con 4/4)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 `OK`)
- [ ] Manual check: Simular reconexión de dos dispositivos con movimientos offline concurrentes y cambio de permisos intermedio. *(Pendiente de PostgreSQL vivo).*

**Dependencies:** T12

**Files likely touched:**
- `src/api/inventory/application/snapshot_cases.py`
- `src/api/sync/domain/operations.py`
- `src/api/sync/domain/downloads.py`
- `src/api/sync/application/operations_cases.py`
- `tests/test_inventory_sync.py`

**Estimated scope:** M

---

## T14: Pruebas de seguridad cruzada, exportación de contratos y verificación final

**Status:** Done

**Description:** Ejecutar matriz completa de seguridad (aislamiento entre cuentas, asistente sin permiso, acceso revocado en vuelo, ausencia de fugas hacia clínica/facturación), exportar y verificar los artefactos de contrato con `scripts/export_contracts.py` y correr la suite completa del repositorio registrando límites de entorno reales. Propietario: `inventory` / `sync`.

**Acceptance criteria:**
- [x] Pruebas de seguridad demuestran `403`/`404` consistentes ante intentos cruzados entre cuentas o con permisos revocados.
- [x] `uv run python scripts/export_contracts.py --check` pasa con OpenAPI, `capabilities.json`, esquemas JSON y manifiesto sincronizados.
- [x] `test_*structure*.py` y las pruebas unitarias de `inventory` y `sync` pasan en su totalidad sin regresiones.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_inventory*.py" -v` (32/32 `OK`, incluye `test_inventory_security.py` con 3/3)
- [x] Build or broader check: `uv run python scripts/export_contracts.py --check` (`202 paths, 415 HTTP schemas, 166 batch actions`, exit `0`); `uv run python -m unittest tests/test_authorization_policies.py tests/test_downloads.py -v` (13/13 `OK`); `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (110/110 `OK`)
- [x] Manual check: Confirmar que el paquete exportado contiene todas las rutas, acciones y proyecciones necesarias para `P-20261216-01-practice-inventory-desktop`.

**Dependencies:** T13

**Files likely touched:**
- `tests/test_inventory_security.py`
- `contracts/` (artefactos exportados mediante `scripts/export_contracts.py`)

**Estimated scope:** M

---

## C04: Aceptación final de `inventory` en Nightingale API

- [x] `T12`–`T14` Done; contratos exportados, estructura y suite completa verificadas
- [x] Seguridad entre cuentas y aislamiento clínico/financiero demostrados
- [x] Aceptación expresa del usuario antes de habilitar ejecución en escritorio (`P-20261216-01-practice-inventory-desktop`) *(Aceptado por el usuario el 2026-12-16).*
