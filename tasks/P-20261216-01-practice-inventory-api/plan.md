# P-20261216-01-practice-inventory-api: Módulo de Inventario de Insumos e Instrumental en Nightingale API

**Status:** Done  
**Created:** 2026-12-16  
**Updated:** 2026-12-16  
**Task list:** [todo.md](todo.md)

## Overview

Diseñar e implementar en `nightingale-api` el componente hexagonal **`inventory`** para gestionar suministros médicos, consumibles con caducidad **FEFO**, instrumental reutilizable, ubicaciones internas, proveedores, umbrales (`min_stock` / `par_level`), Kardex inmutable, conteos rápidos cíclicos y listas/órdenes de reposición, con aislamiento estricto por cuenta (`account_id`), permisos propios e integración completa en `sync`, `audit` y contratos exportados `api-v1` para su consumo posterior en el escritorio ([P-20261216-01-practice-inventory-desktop](../../../nightingale/tasks/P-20261216-01-practice-inventory-desktop/plan.md)).

## Source of Truth

- [Especificación funcional y de investigación de inventario](../../docs/practice-inventory.md) (`IN-D01`–`IN-D08` y pendientes `IN-O01`–`IN-O08`).
- [Arquitectura de API](../../docs/architecture.md) (componente hexagonal `api/<comp>/{domain,application,infrastructure,repository}`, `commit=False` en DAOs, `transaction(db)` único, `BaseModel` camelCase/snake_case).
- [Autorización RBAC/ABAC](../../docs/authorization-rbac-abac.md), [esquema físico](../../docs/database-schema.md), [contrato HTTP v1](../../docs/api-v1.md) y [decisiones](../../docs/decisions.md) (`D08`, `D10`, `D25`, `D27`).
- Referencias de estilo y pruebas: `src/api/authorization/`, `src/api/billing/`, `tests/test_project_structure.py` y `uv run python scripts/export_contracts.py --check`.

## Architecture Decisions

- **Componente propietario `inventory`:** vive en `src/api/inventory/{domain,application,repository,infrastructure}` siguiendo el estilo de `authorization` y `billing`. `domain` define esquemas Pydantic (`BaseModel` del proyecto, `extra="forbid"`), reglas puras de semáforo, rotación FEFO y plantillas de arranque; `application` coordina transacciones `transaction(db)` sin SQL directo; `repository` define modelos SQLAlchemy y DAOs derivados de `core/db/dao.py` con `commit=False`; `infrastructure` expone únicamente rutas HTTP tipadas y mapeo `Ok`/`Err`.
- **Tres naturalezas tipadas (`item_kind`):** `consumable`, `expirable_consumable` y `reusable_instrument` evitan obligar lotes/caducidades en artículos ordinarios o tratar instrumental metálico reutilizable como descartable.
- **Kardex inmutable append-only + concurrencia segura:** todo movimiento de existencia (`purchase_in`, `usage_out`, `cycle_count_adjustment`, `waste_expired`, `waste_damaged`, `return_in`, `maintenance_*`) bloquea la fila de `inventory_items` (y lotes afectados) con `SELECT ... FOR UPDATE` dentro de una única transacción PostgreSQL e impide existencias negativas silenciosas.
- **Permisos administrativos independientes:** las acciones de inventario se almacenan en `account_memberships` con valor inicial `'none'` para asistentes y acceso completo para el propietario; no heredan permisos clínicos ni de `billing` y revalidan autorización vigente en cada lectura, mutación y descarga de `sync`.
- **Audiencia `sync` cerrada y contrato único:** las lecturas paginadas usan `page`/`shows` (`LIMIT`/`OFFSET`, `items`/`total`), mientras que el snapshot `REPEATABLE READ` y los deltas incrementales proyectan la audiencia cerrada `inventory`; las escrituras transaccionales entran como operaciones tipadas del catálogo `sync`.
- **Puente futuro sin acoplamiento v1:** el costo unitario opcional (`Numeric(12, 2)` en `USD` o `VES`) se guarda solo cuando el usuario lo registra al recibir pedidos, dejando preparada la correlación futura con `services` y `analytics` sin tocar `clinical_records` ni `billing` en esta entrega.

## Dependency Order

```text
Fase 1 · Decisiones y Diseño Documental (T01–T03 → C01)
  T01 (Cerrar IN-O01..IN-O08 en decisions.md y practice-inventory.md)
    └──► T02 (Esquema físico PostgreSQL de inventory en database-schema.md)
           └──► T03 (Contratos HTTP, batch/sync y arquitectura en api-v1.md y architecture.md)
                  └──► [C01 · Revisión de decisiones, esquema y contratos]
                         │
Fase 2 · Permisos, Dominio y Persistencia (T04–T07 → C02)
                         ▼
                        T04 (Permisos inventory en accounts/authorization + SetMemberInventoryPermissions)
                         ├──► T05 (inventory/domain: esquemas, semáforo, FEFO y plantillas iniciales)
                         └──► T06 (Migración SQL, modelos SQLAlchemy y DAOs commit=False)
                                └──► T07 (Pruebas de estructura, dominio y restricciones PostgreSQL)
                                       └──► [C02 · Revisión de permisos, dominio y migraciones]
                                              │
Fase 3 · Casos de Uso Operativos (T08–T11 → C03)
                                              ▼
                                             T08 (Ubicaciones, proveedores, catálogo y plantillas)
                                              └──► T09 (Movimientos Kardex atómicos y FEFO con FOR UPDATE)
                                                     ├──► T10 (Conteo rápido cíclico e instrumental reutilizable)
                                                     └──► T11 (Alertas, radar FEFO y órdenes de reposición)
                                                            └──► [C03 · Revisión de casos de uso y concurrencia]
                                                                   │
Fase 4 · HTTP, Sync, Auditoría y Exportación (T12–T14 → C04)
                                                                   ▼
                                                                  T12 (Rutas FastAPI en infrastructure/ y wiring)
                                                                   └──► T13 (Integración sync, audiencia cerrada y audit)
                                                                          └──► T14 (Seguridad cruzada, contratos y suite)
                                                                                 └──► [C04 · Aceptación final API]
```

## Task List

### Phase 1: Decisiones de producto, esquema físico y contratos (`T01`–`T03`)
- [x] T01: Cerrar decisiones pendientes `IN-O01`–`IN-O08` con el usuario y registrarlas en `docs/decisions.md` y `docs/practice-inventory.md`
- [x] T02: Diseñar el esquema físico PostgreSQL de `inventory` (tablas, claves compuestas por cuenta, restricciones `CHECK`, índices y permisos) en `docs/database-schema.md`
- [x] T03: Diseñar rutas HTTP, operaciones tipadas `sync` y audiencia cerrada `inventory` en `docs/api-v1.md` y `docs/architecture.md`

#### C01: Decisiones, esquema físico y contratos revisables
- [x] `IN-O01`–`IN-O08` cerradas sin supuestos, esquema físico coherente con `account_id`/`UUIDv7` y contratos documentados en fuentes únicas; revisión y aceptación expresa del usuario. *(Aceptado por el usuario el 2026-12-16).*

### Phase 2: Permisos, dominio puro y base persistente (`T04`–`T07`)
- [x] T04: Añadir permisos de inventario en `accounts` / `authorization` y operación `SetMemberInventoryPermissions` con invalidación de capturas
- [x] T05: Implementar `src/api/inventory/domain/` (esquemas `BaseModel`, reglas de semáforo, lógica FEFO pura y catálogo estático de plantillas iniciales)
- [x] T06: Implementar migración Alembic, modelos SQLAlchemy y DAOs (`commit=False`) de `inventory` en `src/api/inventory/repository/`
- [x] T07: Verificar estructura hexagonal (`test_*structure*.py`), pruebas unitarias de dominio y metadatos/migración (PostgreSQL vivo pendiente de entorno)

#### C02: Permisos, dominio y persistencia verificados
- [x] Pruebas de estructura, dominio y restricciones PostgreSQL en verde; revisión y aceptación expresa del usuario. *(Aceptado por el usuario el 2026-12-16).*

### Phase 3: Casos de uso del consultorio (`T08`–`T11`)
- [x] T08: Implementar casos de uso de ubicaciones, proveedores, catálogo de artículos y aplicación idempotente de plantillas iniciales
- [x] T09: Implementar motor de movimientos Kardex inmutable (`purchase_in`, `usage_out`, mermas y consumo FEFO con bloqueo `FOR UPDATE`)
- [x] T10: Implementar casos de uso de Modo Conteo Rápido por ubicación y ciclo de estado operativo de instrumental reutilizable
- [x] T11: Implementar casos de uso de Lista de Reposición (umbrales `min_stock`/`par_level`), radar de caducidades y órdenes de compra (`draft` → `sent` → `received`)

#### C03: Casos de uso y reglas operativas verificados
- [x] Flujos de uso diario, conteo cíclico, FEFO y reposición probados con concurrencia y rollback transaccional; revisión y aceptación expresa del usuario. *(Aceptado por el usuario el 2026-12-16).*

### Phase 4: Adaptadores HTTP, Sync, Auditoría y Exportación (`T12`–`T14`)
- [x] T12: Implementar rutas FastAPI en `src/api/inventory/infrastructure/` y registrar el componente en `src/application.py`
- [x] T13: Integrar acciones tipadas, audiencia cerrada `inventory`, snapshot `REPEATABLE READ`, deltas incrementales y eventos `audit` en `sync`
- [x] T14: Ejecutar pruebas de aislamiento entre cuentas y permisos, exportar contratos (`scripts/export_contracts.py --check`) y correr suite completa

#### C04: Aceptación final de `inventory` en Nightingale API
- [x] Contratos exportados y verificados, suite completa y `test_*structure*.py` aprobados, y aceptación expresa del usuario antes de habilitar el plan de escritorio. *(Aceptado por el usuario el 2026-12-16).*

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Conflictos entre consumo offline concurrente de dos equipos y saldo real en servidor | High | Modelar movimientos rápidos como deltas idempotentes con `SELECT ... FOR UPDATE` en servidor y definir la política exacta en `IN-O03` (`T01`) antes de implementar `sync`. |
| Fricción en lotes cuando el usuario solo quiere descontar `-1` caja rápida | Medium | Limitar el control de lotes a `expirable_consumable` y cerrar en `IN-O04` si el descuento rápido aplica FEFO automático o pide lote explícito cuando hay múltiples lotes activos. |
| Filtración de datos administrativos/financieros hacia perfiles sin permiso o mezcla con historia clínica | High | Mantener audiencia `inventory` cerrada, permisos propios separados de `ClinicalPermissions` y `billing_*`, y claves foráneas compuestas por `account_id`. |
| Sobrecarga de datos en el catálogo inicial o discrepancias con necesidades reales por especialidad | Medium | Mantener las plantillas iniciales como datos estáticos revisados en `IN-O08` y aplicables de forma opcional e idempotente (`T08`). |
| Violación de límites hexagonales o supresión de tipos en `test_project_structure.py` | Medium | Verificar `test_*structure*.py` desde `T07` y en `T14`, manteniendo DAOs con `commit=False`, `BaseModel` del proyecto y anotaciones de retorno en rutas. |

## Open Questions

- Las ocho decisiones de producto listadas en `docs/practice-inventory.md` §10 (`IN-O01`–`IN-O08`), que se resolverán expresamente con el usuario en `T01` antes de pasar a esquema físico y código.
