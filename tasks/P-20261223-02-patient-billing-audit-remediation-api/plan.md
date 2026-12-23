# Plan `P-20261223-02-patient-billing-audit-remediation-api`

Estado: **Completed**
Fecha: 2026-12-23
Plan relacionado (cerrado): [P-20261117-03-patient-billing](../P-20261117-03-patient-billing/plan.md)
Plan espejo de escritorio: [P-20261223-02-patient-billing-desktop](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261223-02-patient-billing-desktop/plan.md)
Hallazgos: [findings.md](findings.md)
Lista de control: [todo.md](todo.md)

## Objetivo

Cerrar íntegramente los hallazgos `BIL-01`–`BIL-25` y los 26 hallazgos de revisión conjunta `R2-01`–`R2-26` en `nightingale-api`, endurecer las pruebas (incluyendo HTTP ASGI y PostgreSQL real), reexportar `contracts/api-v1/` y mantener paridad exacta con el escritorio sin colisionar con `P-20261223-01-pediatrics-audit-remediation-api`.

## Migraciones reservadas

- `20261223_01_billing_evidence_note.py` (`down_revision = "20261221_08"`).
- `20261223_03_billing_draft_receipt_journal.py` (`down_revision = "20261223_02"`).
- `20261223_04_billing_payment_source_amount.py` (`down_revision = "20261223_03"`).

## Tareas y dependencias

| ID | Propietario / componente | Alcance | Depende de | Verificación |
|---|---|---|---|---|
| `T01` | `tasks/` | Documentar `findings.md`, `plan.md`, `todo.md` y enlazar en `tasks/README.md`. | — | Inspección de enlaces y revisión de ID `P-20261223-02`. |
| `T02` | `migrations/` | Cadena Alembic lineal `20261223_01` → `20261223_02` → `20261223_03` (`BIL-22`). | `T01` | `alembic upgrade/downgrade`. |
| `T03` | `src/api/errors.py` | Preservar códigos de error explícitos de `billing` en `http_error()` para 403/404/409/410/422 (`BIL-19`). | `T01` | `test_billing_http.py`. |
| `T04` | `services` | Emitir `change_kind="remove"` y `state=None` al eliminar `service_offer_price` (`BIL-20`). | `T01` | `test_billing_pricing.py`, `test_services.py`, `test_billing_http.py`. |
| `T05` | `appointments` | Rechazar grants anclados a citas `cancelled` en `grant_anchor_appointment` (`BIL-21`). | `T01` | `test_billing_http.py`, `test_appointments.py`. |
| `T06` | `billing`, `docs/api-v1.md` | Añadir `version` a `BillingPaymentProjection` y poblarlo en `snapshot_billing` (`BIL-25`). | `T01` | `test_billing_sync.py`. |
| `T07` | `tests/` | Corregir fixture en `test_billing_charges.py`, falso positivo de expiración en `test_billing_patient_access.py` (`BIL-23`), aserciones `PaginatedResponse` en `test_billing_review.py` y ampliar `test_billing_http.py` (`BIL-17`–`BIL-21`). | `T02`–`T06` | `discover -s tests -p "test_*billing*.py"`. |
| `T08` | `contracts/api-v1/` | Exportar contratos, comprobar estructura, suites cruzadas y `persistence/check.py`. | `T07` | `export_contracts --check`, `test_*structure*.py`, suites cruzadas. |
| `T09` | `billing`, `migrations/` | Pasada de auditoría exhaustiva (`AUD-C1..C3`, `AUD-H1..H12`, `M1..M7`, `L1..L4`) y migración `20261223_03`. | `T08` | `test_billing_http.py`, `alembic`. |
| `T10` | `billing`, `docs/api-v1.md` | Revisión exhaustiva del diff solo API (9 hallazgos: savepoints, `StringConstraints`, `GRANT_ANCHOR_EXPIRED`, `SUBSCRIPTION_SUSPENDED`). | `T09` | `test_billing_http.py`, `102/102` suites cruzadas. |
| `T11` | `billing`, `services`, `appointments`, `migrations/` | Remediación conjunta API ↔ Desktop ↔ Spec (`C1`, `C3`, `H1`, `H6`, `M2`–`M4`, `M6`, `M7`) y migración `20261223_04`. | `T10` | `66/66` billing/services, `110/110` estructura, paridad 7/7. |
| `T12` | `sync`, `billing`, `services`, `appointments`, `migrations/`, `core/services`, `contracts/` | Remediación conjunta pasada 3 (`R2-01`, `R2-02`, `R2-04`, `R2-11`–`R2-18`, `R2-22`, `R2-23a..e`, `R2-25`). | `T11` | `alembic downgrade/upgrade`, `export_contracts --check`, `110/110` estructura, suites `test_billing_*`/`test_services`/`test_operations`/`test_downloads`. |

## Checkpoints

- `C01`: `T01`–`T07` completos con pruebas de `billing` 100% en verde.
- `C02`: `T08` completo con contratos exportados, estructura 110/110, suites cruzadas y cadena Alembic verificada.

## Fuera de alcance

- Interfaz web Patient Hub (`D11`/`D16`), `communications` (`P-20261218-02`), Garage v2 (`P-20261218-03`), pasarelas de pago, facturación fiscal, seguros, nómina, reembolsos reales (`D27`) y suscripciones SaaS.
- Commits, push o despliegue sin solicitud explícita del usuario.
