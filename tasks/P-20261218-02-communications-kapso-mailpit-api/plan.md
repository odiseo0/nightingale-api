# P-20261218-02-communications-kapso-mailpit-api: Comunicaciones Transaccionales con Kapso (WhatsApp) y Mailpit/SMTP en Nightingale API

**Status:** In progress
**Created:** 2026-12-18
**Updated:** 2026-12-30
**Task list:** [todo.md](todo.md)

## Overview

Diseñar e implementar en `nightingale-api` el componente hexagonal **`communications`**, su infraestructura local **Mailpit** (`axllent/mailpit` compartida con Authentik), el adaptador **Kapso** (WhatsApp Business API `v24.0` con número central Nightingale y webhooks firmados HMAC-SHA256) y el adaptador **SMTP** genérico (`smtplib` vía `asyncio.to_thread`, sin dependencias nuevas), prescindiendo de `n8n` en v1 (`D46`).

El alcance integral cubre:
1. Mailpit local/CI para Authentik (`D45`) y `nightingale-api`, con salto sin cambios de código a MTA self-hosted productivo (Stalwart/Postal/Postfix) o relay SMTP.
2. Recordatorios automáticos de citas, respuestas interactivas por botón vía webhook de Kapso (`appointments`, `P05`, `RF-05`) y alertas de citas sin confirmar (`RF-07`).
3. Entrega explícita de enlaces seguros `PatientBillingGrant` (`D28`) y `PatientDocumentGrant` (`D30`, bloqueando estrictamente `informed_consent` `CON` y `parent_guidance` por `D35`/`D40`), mediante emisión atómica + envío o verificación SHA-256 de `grantSecret`, y purga inmediata de secretos efímeros al finalizar el job.
4. Campo `email` opcional y normalizado en `account_patients` y `contact_people` (nunca llave de identidad).
5. Envío directo de `InventoryRestockOrder` (`D44`) al WhatsApp o correo de `InventorySupplier`, conservando el flujo offline de copia manual.
6. Notificaciones de `subscriptions` (`D15`/`D24`), `AccountInvitation` (`D09`) y seguridad `DeviceToken` (`D45`), además de seguimientos neutros `D43` (`neutralBookingLabel`) y gancho futuro para `waitlist` (`P06`).

**Prerrequisitos explícitos de ejecución:**
- [P-20261218-01-authentik-native-login-api](../P-20261218-01-authentik-native-login-api/plan.md) **`C01` aceptado** antes de ejecutar `T02` (modificación compartida de `compose.yaml` y `.env.example` sobre los servicios de Authentik).
- [P-20261218-02-communications-kapso-mailpit-api](plan.md) **`C01` aceptado** antes de iniciar Fase 2 (`T04`), cerrando `CM-O01`–`CM-O06` en `T01`.
- [P-20261218-01-authentik-native-login-api](../P-20261218-01-authentik-native-login-api/plan.md) **`C04` aceptado** antes de ejecutar `T20` (`scripts/export_contracts.py --check` sobre el estado conjunto de `docs/api-v1.md` y `contracts/api-v1/`).

## Source of Truth

- [Especificación funcional y técnica de comunicaciones](../../docs/communications.md) (`CM-D01`–`CM-D10` y pendientes `CM-O01`–`CM-O06`).
- [Registro de decisiones](../../docs/decisions.md) (`D03`, `D06`, `D09`, `D10`, `D11`, `D15`, `D24`, `D27`, `D28`, `D30`, `D35`, `D40`, `D43`, `D44`, `D45`, `D46`).
- [Arquitectura de API](../../docs/architecture.md), [esquema físico](../../docs/database-schema.md), [contrato HTTP v1](../../docs/api-v1.md) y [autorización RBAC/ABAC](../../docs/authorization-rbac-abac.md).
- Referencias de código y estructura: `src/application.py`, `src/core/schema/http.py`, `src/api/authorization/`, `src/api/appointments/`, `src/api/billing/application/grant_cases.py`, `src/api/clinical_documents/application/patient_cases.py`, `src/api/inventory/application/restock_cases.py`, `src/api/subscriptions/`, `src/core/services/pg_notifications.py`, `tests/test_accounts_structure.py`, `tests/test_project_structure.py` y `scripts/export_contracts.py`.
- Fuentes oficiales externas:
  - Kapso Docs (`https://docs.kapso.ai`)
  - Mailpit Docs (`https://mailpit.axllent.org/docs/`)
  - Authentik SMTP Docs (`https://docs.goauthentik.io`)
  - Plan espejo de escritorio: [P-20261218-02-communications-kapso-mailpit-desktop](../../../nightingale/tasks/P-20261218-02-communications-kapso-mailpit-desktop/plan.md).

## Architecture Decisions

- **Retiro de `n8n` en v1 (`CM-D01`, `D46`):** el outbox PostgreSQL, el planificador, el worker (`src/api/communications/worker.py`, invocable como `uv run python -m src.api.communications.worker` respetando las 4 raíces de `src/`) y el receptor de webhooks viven dentro de `nightingale-api` (`src/api/communications/`), eliminando la operación de un orquestador externo en v1.
- **Kapso con número central Nightingale (`CM-D02`):** envío vía `POST https://api.kapso.ai/meta/whatsapp/v24.0/{phone_number_id}/messages` con `X-API-Key` usando `httpx==0.28.1` ya bloqueado; recepción segura validando `X-Webhook-Signature` HMAC-SHA256 sobre bytes crudos (`hmac.compare_digest`) inyectados en `infrastructure/` mediante la dependencia compartida `read_raw_body` en `src/core/schema/http.py` (sin parámetro `Request` en rutas, cumpliendo `test_authorization_structure.py`). Se reserva `provider_phone_number_id` opcional por cuenta para multi-tenant futuro.
- **Mailpit self-hosted + adaptador SMTP genérico (`CM-D03`, `CM-D04`):** `compose.yaml` añade `axllent/mailpit` (`1025`/`8025`, healthcheck `/mailpit readyz`, `MP_DATABASE`) sirviendo a Authentik y `nightingale-api`. El adaptador `src/core/services/mailer.py` usa stdlib (`smtplib` + `EmailMessage` vía `asyncio.to_thread`), dejando explícito que Mailpit solo captura correos en dev/staging/CI y en producción apuntará sin cambios de código a un MTA real (Stalwart/Postal/Postfix) o relay SMTP.
- **Outbox duradero e invariantes hexagonales (`CM-D05`, `CM-D06`):** toda creación de trabajos corre dentro de `transaction(db)` con DAOs `commit=False`. El worker ejecuta llamadas externas fuera de transacciones usando `SELECT ... FOR UPDATE SKIP LOCKED`, `LISTEN/NOTIFY` (`nightingale_comm`) y barrido periódico. Ante timeouts ante Kapso, el job pasa obligatoriamente a `outcome_unknown` y se concilia vía `GET .../messages?fields=kapso(default)` o webhook antes de reintentar.
- **Secretos de grants efímeros, aislamiento clínico y permisos (`CM-D07`–`CM-D09`):** prohibido enviar datos clínicos; los `PatientDocumentGrant` de `informed_consent` (`CON`) y `parent_guidance` quedan bloqueados; como `PatientBillingGrant` (`token_hash`) y `PatientDocumentGrant` (`secret_hash`) solo persisten hashes, el envío usa emisión atómica + envío o `{ grantId, grantSecret }` verificado por SHA-256 y purga (`"[REDACTED]"`) el secreto efímero al finalizar el job; los seguimientos `D43` usan únicamente `neutralBookingLabel`; `email` en pacientes/contactos es opcional y jamás llave de identidad; `account_memberships` añade `communications_read_access` y `communications_manage_access` (`'none'` inicial para asistentes).
- **Integridad contractual y ratchets:** no se toca la tabla de rutas de `docs/api-v1.md` hasta `T18`; `T07` registra los 5 DAOs en `KNOWN_DAO_NAMES["communications"]` (`tests/test_accounts_structure.py`); todas las rutas declaran anotaciones de retorno explícitas; todos los esquemas heredan de `src/core/schema/BaseModel`; cero nuevos `Any`, `cast` o `type: ignore` sobre los límites de `tests/test_project_structure.py`.

## Dependency Order

```text
Fase 1 · Cierre de Decisiones, Mailpit Local y Esquema Físico (T01–T03 → C01)
  T01 (Cerrar CM-O01..CM-O06 en communications.md y decisions.md D46)
   ├──► T02 (compose.yaml Mailpit + AUTHENTIK_EMAIL__* + .env.example; req: P-20261218-01 C01)
   └──► T03 (Esquema físico PostgreSQL de communications y columnas aditivas en database-schema.md)
          └──► [C01 · Revisión de D46, Mailpit+Authentik saludables y esquema físico]
                 │
Fase 2 · Configuración, Adaptadores Puros, Dominio y Persistencia (T04–T07 → C02)
                 ▼
                T04 (settings/communications_settings.py + tests)
                 ├──► T05 (core/services/kapso.py, mailer.py y core/schema/http.py read_raw_body + tests)
                 ├──► T06 (api/communications/domain/: esquemas, máquina de estados y guardas neutras)
                 └──► T07 (Migración Alembic, modelos, DAOs commit=False y KNOWN_DAO_NAMES en test_accounts_structure.py)
                        └──► [C02 · Revisión de adaptadores, dominio, migración y estructura]
                               │
Fase 3 · Pacientes/Permisos, Worker Outbox, Citas y Webhooks (T08–T12 → C03)
                               ▼
                              T08 (email opcional en patients: domain, models, patients_cases, contacts_cases)
                               └──► T09 (Permisos communications_read/manage en accounts/authorization)
                                      ├──► T10 (Motor worker outbox SKIP LOCKED + LISTEN/NOTIFY + scrubbing + worker.py)
                                      └──► T11 (Planificación/invalidación de recordatorios en appointments)
                                             └──► T12 (Procesamiento webhooks Kapso + respuestas interactivas en appointments)
                                                    └──► [C03 · Revisión de worker, recordatorios, idempotencia y webhooks]
                                                           │
Fase 4 · Grants, Inventario, Plataforma/Suscripciones y Alertas (T13–T17 → C04)
                                                           ▼
                                                          T13 (Envío explícito de PatientBillingGrant y PatientDocumentGrant sin CON/guías)
                                                           ├──► T14 (Envío directo de InventoryRestockOrder a proveedor manteniendo copia offline)
                                                           ├──► T15 (Notificaciones post-commit de subscriptions D15/D24)
                                                           ├──► T16 (Notificaciones post-commit de AccountInvitation y seguridad DeviceToken)
                                                           └──► T17 (Alertas RF-07 / fallos y disparo explícito de seguimientos neutros D43)
                                                                  └──► [C04 · Revisión de los 6 flujos y aislamiento clínico]
                                                                         │
Fase 5 · HTTP, Sync/Audit y Cierre Contractual (T18–T20 → C05)
                                                                         ▼
                                                                        T18 (Rutas HTTP con read_raw_body, wiring application.py y docs/api-v1.md)
                                                                         └──► T19 (Audiencia cerrada communications en sync + eventos audit)
                                                                                └──► T20 (Aislamiento cruzado, probes PG+Mailpit, export_contracts --check; req: P-20261218-01 C04)
                                                                                       └──► [C05 · Aceptación final API y entrega de contrato a escritorio]
```

## Task List

### Phase 1: Cierre de decisiones, Mailpit local y esquema físico (`T01`–`T03`)
- [ ] T01: Cerrar decisiones operativas `CM-O01`–`CM-O06` con el usuario y actualizar `docs/communications.md` y `docs/decisions.md` (`D46`)
- [ ] T02: *(Diferida a infraestructura manual / Compose / Terraform por instrucción del usuario el 2026-12-30)* Añadir `mailpit` (`axllent/mailpit:v1.35.1`) a `compose.yaml`, cablear `AUTHENTIK_EMAIL__*` en Authentik y documentar en `.env.example` y `docs/operations/development.md`
- [ ] T03: Diseñar el esquema físico PostgreSQL de `communications` y columnas aditivas (`email` y permisos) en `docs/database-schema.md`

### C01: Revisión de `D46`, Mailpit + Authentik locales y esquema físico
- [ ] `CM-O01`–`CM-O06` cerrados expresamente sin supuestos ni cambios no solicitados en `docs/api-v1.md`
- [ ] Stack local `mailpit` + `authentik-worker` saludable y verificado con `ak test_email` y captura en `http://127.0.0.1:8025/api/v1/messages`
- [ ] Esquema físico en `docs/database-schema.md` coherente con `account_id`/`UUIDv7` e inmutabilidad de intentos; revisión y aceptación del usuario

### Phase 2: Configuración, adaptadores técnicos, dominio y persistencia (`T04`–`T07`)
- [x] T04: Implementar `src/settings/communications_settings.py` (Kapso + SMTP con validación TLS fuera de loopback) y pruebas unitarias
- [x] T05: Implementar `src/core/services/kapso.py` (REST `v24.0`, consulta mensajes, verificación HMAC `X-Webhook-Signature`), `src/core/services/mailer.py` (SMTP `asyncio.to_thread`) y dependencia `read_raw_body` en `src/core/schema/http.py`
- [x] T06: Implementar `src/api/communications/domain/` (esquemas `BaseModel`, máquina de estados `communication_jobs`, constructores neutros y contratos webhook Kapso) + pruebas de dominio
- [ ] T07: Crear migración Alembic, modelos SQLAlchemy y DAOs (`commit=False`) de `communications`, registrar `KNOWN_DAO_NAMES["communications"]` en `tests/test_accounts_structure.py` y verificar persistencia

### C02: Revisión de adaptadores, dominio, migraciones y límites hexagonales
- [ ] Firma HMAC-SHA256 de Kapso, manejo de timeouts hacia `outcome_unknown`, adaptador SMTP contra Mailpit y reglas de dominio probadas en verde
- [ ] Migración Alembic aplica/revierte limpio y `test_*structure*.py` pasa sin incrementar `Any`/`cast`/`type: ignore`
- [ ] Revisión y aceptación del usuario completada

### Phase 3: Pacientes, Permisos, Worker Outbox, Citas y Webhooks (`T08`–`T12`)
- [ ] T08: Añadir `email` opcional normalizado en `patients` (`domain/patients.py`, `repository/models.py`, `patients_cases.py`, `contacts_cases.py`) + pruebas
- [ ] T09: Añadir permisos `communications_read`/`communications_manage` en `accounts`/`authorization` (`policies.py`, `models.py`, `management_cases.py`, `accounts_cases.py`) y operación `SetMemberCommunicationsPermissions`
- [ ] T10: Implementar motor worker outbox (`SELECT ... FOR UPDATE SKIP LOCKED`, leases, backoff, reconciliación `outcome_unknown`, `LISTEN/NOTIFY`, scrubbing de secretos efímeros) y `src/api/communications/worker.py`
- [ ] T11: Integrar planificación e invalidación atómica de recordatorios en `appointments` (creación, reprogramación, cancelación, completado, ausencia, menor → `responsible_contact_id`, revalidación pre-envío)
- [ ] T12: Implementar casos de uso de recepción de webhooks de Kapso (deduplicación `communication_webhook_events`, estados de entrega y respuesta interactiva de botón sobre `appointments`)

### C03: Revisión de worker, recordatorios de citas e idempotencia
- [ ] Cita creada/reprogramada/cancelada planifica e invalida trabajos en la misma transacción; webhook de botón aplica confirmación/solicitud vía `appointments` con trazabilidad
- [ ] Simulación de timeout produce `outcome_unknown` y concilia sin doble envío; deduplicación de webhooks probada
- [ ] Revisión y aceptación del usuario completada

### Phase 4: Grants, Inventario, Plataforma/Suscripciones y Alertas (`T13`–`T17`)
- [ ] T13: Implementar envío explícito de `PatientBillingGrant` y `PatientDocumentGrant` (emisión atómica + envío o `grantSecret` verificado por SHA-256, bloqueo duro de `CON` y `parent_guidance`, scrubbing post-entrega)
- [ ] T14: Implementar envío directo de `InventoryRestockOrder` (`D44`) al WhatsApp/correo de `InventorySupplier` preservando el flujo offline manual
- [ ] T15: Implementar encolado post-commit de notificaciones de `subscriptions` (`D15`/`D24`: reporte, aprobación/rechazo, pre-vencimiento, 7 días de gracia)
- [ ] T16: Implementar encolado post-commit de notificaciones de `AccountInvitation` (`D09`) y seguridad `DeviceToken` (`D45`)
- [ ] T17: Implementar alertas de citas sin confirmar (`RF-07`) / entregas fallidas y envío explícito de seguimientos neutros `D43` (`neutralBookingLabel`)

### C04: Revisión de los seis flujos y aislamiento clínico
- [ ] Todos los flujos verificados con pruebas unitarias/integración; pruebas negativas garantizan cero fuga clínica en WhatsApp/correo, purga de secretos efímeros de grants y bloqueo duro de `CON` y `parent_guidance`
- [ ] Revisión y aceptación del usuario completada

### Phase 5: Contratos HTTP, Sync, Auditoría y Entrega (`T18`–`T20`)
- [ ] T18: Exponer rutas HTTP en `src/api/communications/infrastructure/communications_api.py` (usando `Depends(read_raw_body)` en `POST /v1/webhooks/kapso`), registrar en `src/application.py` y sincronizar `docs/api-v1.md`
- [ ] T19: Integrar audiencia cerrada `communications` en `sync` (`snapshot REPEATABLE READ` + deltas incrementales) y eventos en `audit`
- [ ] T20: Ejecutar pruebas de aislamiento entre cuentas, `test_*structure*.py`, probe en vivo PostgreSQL + Mailpit (`/api/v1/messages`), `scripts/export_contracts.py --check` y actualizar `docs/nightingale-api.md` / `README.md`

### C05: Aceptación final API y entrega contractual a escritorio
- [ ] Suite completa, `test_*structure*.py`, probes en vivo PostgreSQL + Mailpit y `uv run python scripts/export_contracts.py --check` en verde
- [ ] Contratos oficiales `contracts/api-v1/` listos para consumo de [P-20261218-02-communications-kapso-mailpit-desktop](../../../nightingale/tasks/P-20261218-02-communications-kapso-mailpit-desktop/plan.md)
- [ ] Aceptación final del usuario completada

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Confusión operativa usando Mailpit como servidor de envío a usuarios reales en producción | High | Documentar explícitamente en `docs/communications.md`, `D46` y `.env.example` que Mailpit es exclusivo para dev/staging/CI; mantener adaptador SMTP estándar listo para MTA real (Stalwart/Postal/Postfix) o relay con SPF/DKIM/DMARC. |
| Timeout HTTP hacia Kapso provocando mensajes duplicados al paciente | High | Transición obligatoria a `outcome_unknown` ante timeout y reconciliación previa con `GET .../messages?fields=kapso(default)` o webhook antes de reintentar (`CM-D06`, `T10`/`T12`). |
| Fuga de información clínica o envío de consentimientos `CON`/`parent_guidance` por WhatsApp o correo | High | Validadores puros en `communications/domain` (`CM-D07`), bloqueo explícito en casos de uso (`T13`, `T17`) y pruebas negativas dedicadas en `C04`. |
| Colisión en `compose.yaml` o `docs/api-v1.md` con el plan activo `P-20261218-01` | Medium | Declarar prerrequisito estricto `P-20261218-01/C01` antes de `T02`, `P-20261218-01/C04` antes de `T20` y diferir la tabla de rutas de `docs/api-v1.md` hasta `T18`. |
| Secretos de `PatientBillingGrant`/`PatientDocumentGrant` (guardados solo con hash) o tokens de webhook expuestos en BD/logs | High | Verificar `X-Webhook-Signature` sobre bytes crudos (`read_raw_body` + `hmac.compare_digest`), usar emisión atómica o `grantSecret` verificado por SHA-256 en `T13`, y purgar (`"[REDACTED]"`) secretos efímeros de `template_params_json` al terminar el job (`T10`). |
| Ruptura de invariantes hexagonales (`Request` en `infrastructure/`, DAOs no listados, ratchets) | Medium | Registrar `KNOWN_DAO_NAMES["communications"]` en `T07`, usar `Depends(read_raw_body)` en `T18`, correr `test_*structure*.py` en cada checkpoint y mantener cero nuevos `Any`/`cast`/`type: ignore`. |

## Open Questions

- Las seis decisiones operativas `CM-O01`–`CM-O06` detalladas en [docs/communications.md §7](../../docs/communications.md#7-decisiones-operativas-abiertas-cm-o01cm-o06-a-cerrar-en-t01--c01), que se resolverán expresamente con el usuario en `T01` antes de iniciar migraciones o código en Fase 2.
