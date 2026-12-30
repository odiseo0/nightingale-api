# Task List: P-20261218-02-communications-kapso-mailpit-api

**Plan:** [plan.md](plan.md)  
**Updated:** 2026-12-30

---

## T01: Cerrar decisiones operativas `CM-O01`–`CM-O06` y consolidar `D46`

**Status:** Todo

**Description:** Resolver expresamente con el usuario las seis decisiones operativas pendientes (`CM-O01` ventanas de recordatorio y *quiet hours*, `CM-O02` catálogo de plantillas Meta/Kapso, `CM-O03` comportamiento del segundo botón de WhatsApp, `CM-O04` política opt-in/opt-out, `CM-O05` presupuesto de reintentos/TTL/retención, `CM-O06` origen del correo de propietarios/personal) y consolidarlas en `docs/communications.md` y `docs/decisions.md` (`D46`).

- **Componente propietario:** Documentación transversal (`communications`, `appointments`, `patients`, `accounts`, `subscriptions`).
- **Contratos/datos afectados:** Solo documentación normativa (`docs/communications.md`, `docs/decisions.md`).
- **Límite de transacción / efecto en sync y consumidores:** N/A (documental; sin cambios de código ni contrato exportado).

**Acceptance criteria:**
- [ ] Las seis decisiones `CM-O01`–`CM-O06` quedan cerradas con aprobación expresa del usuario sin valores inventados.
- [ ] `docs/communications.md` y `docs/decisions.md` (`D46`) reflejan los acuerdos cerrados manteniendo trazabilidad histórica intacta.
- [ ] `docs/api-v1.md` permanece sin cambios prematuros en su tabla de rutas/acciones.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Revisión conjunta de `docs/communications.md` y `D46` con el usuario antes de pasar a `T02`–`T03`.

**Dependencies:** None

**Files likely touched:**
- `docs/communications.md`
- `docs/decisions.md`

**Estimated scope:** S

---

## T02: Integrar `mailpit` en `compose.yaml` y cablear SMTP en Authentik

**Status:** Blocked

> **Nota (2026-12-30):** Diferida a infraestructura manual / Compose / Terraform por instrucción del usuario. No se modificó `compose.yaml`. Referencia de imagen fijada: `axllent/mailpit:v1.35.1`. Variables documentadas en `.env.example`.

**Description:** Añadir el servicio `mailpit` (`axllent/mailpit`) en `compose.yaml` con persistencia `MP_DATABASE` y healthcheck `/mailpit readyz`, conectar `authentik-server` y `authentik-worker` mediante variables `AUTHENTIK_EMAIL__*`, y documentar las variables y pruebas en `.env.example` y `docs/operations/development.md`.

- **Componente propietario:** Infraestructura local de desarrollo y pruebas (`compose.yaml`, `authentik`, `settings`).
- **Contratos/datos afectados:** Variables de entorno locales de desarrollo (`SMTP_*`, `AUTHENTIK_EMAIL__*`); cero impacto en `api-v1`.
- **Límite de transacción / efecto en sync y consumidores:** N/A (infraestructura local; ningún cliente depende aún).

**Acceptance criteria:**
- [ ] `compose.yaml` levanta `mailpit` saludable en loopback (`127.0.0.1:1025` SMTP y `127.0.0.1:8025` UI/API) sin exponer puertos públicos.
- [ ] `authentik-worker` ejecuta `ak test_email admin@example.invalid` y el correo aparece en `http://127.0.0.1:8025/api/v1/messages`.
- [ ] `.env.example` y `docs/operations/development.md` documentan la diferencia entre Mailpit local/CI y un MTA productivo real.

**Verification:**
- [ ] Focused tests: `docker compose exec authentik-worker ak test_email admin@example.invalid` (y consulta HTTP `http://127.0.0.1:8025/api/v1/messages`)
- [ ] Build or broader check: `docker compose config --quiet` y `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Abrir `http://127.0.0.1:8025` y confirmar visualización del correo de prueba de Authentik.

**Dependencies:** `T01`, `P-20261218-01-authentik-native-login-api/C01`

**Files likely touched:**
- `compose.yaml`
- `.env.example`
- `docs/operations/development.md`

**Estimated scope:** S

---

## T03: Incorporar esquema físico de `communications` y columnas aditivas en `docs/database-schema.md`

**Status:** Todo

**Description:** Documentar en la fuente única `docs/database-schema.md` las tablas físicas de `communications` (`account_communication_settings`, `patient_communication_preferences`, `communication_jobs`, `communication_attempts`, `communication_webhook_events`), las columnas aditivas (`account_patients.email`, `contact_people.email`, `account_memberships.communications_*_access` y campo acordado en `CM-O06`), restricciones `CHECK`, claves compuestas por `account_id` e índices parciales de worker.

- **Componente propietario:** `communications` (con extensiones aditivas documentadas sobre `patients`, `accounts` y el alcance `CM-O06`).
- **Contratos/datos afectados:** Diseño físico en `docs/database-schema.md`; sin migración SQL ni cambios de modelos hasta `T07`.
- **Límite de transacción / efecto en sync y consumidores:** N/A (documentación de esquema).

**Acceptance criteria:**
- [ ] Las 5 tablas nuevas y las columnas aditivas cumplen convenciones `UUIDv7`, nombres plurales, restricciones `CHECK` e integridad por `account_id`.
- [ ] Los índices parciales de `communication_jobs` cubren lectura de worker (`FOR UPDATE SKIP LOCKED`) y reconciliación de `outcome_unknown`.
- [ ] `communication_attempts` y `communication_webhook_events` quedan modelados como append-only/dedup sin mutar historia previa.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Revisión de sección nueva en `docs/database-schema.md` verificando consistencia con `docs/communications.md`.

**Dependencies:** `T01`

**Files likely touched:**
- `docs/database-schema.md`
- `docs/communications.md`

**Estimated scope:** M

---

## C01: Revisión de `D46`, Mailpit + Authentik locales y esquema físico
- [ ] `CM-O01`–`CM-O06` cerrados expresamente sin supuestos ni cambios no solicitados en `docs/api-v1.md`
- [ ] Stack local `mailpit` + `authentik-worker` saludable y verificado con `ak test_email` y captura en `http://127.0.0.1:8025/api/v1/messages`
- [ ] Esquema físico en `docs/database-schema.md` coherente con `account_id`/`UUIDv7` e inmutabilidad de intentos; revisión y aceptación del usuario

---

## T04: Implementar `src/settings/communications_settings.py`

**Status:** Done

> **Evidencia (2026-12-30):** Implementados `KapsoSettings` (`KAPSO_*`) y `SMTPSettings` (`SMTP_*`) en `src/settings/communications_settings.py` con `SecretStr`, validación de URL/TLS y rechazo de caracteres de control previos a `.strip()`. `tests/test_communications_settings.py` (`4/4`) y `test_*structure*.py` (`115/115`) en verde.

**Description:** Crear el módulo de configuración validada con `pydantic-settings` para Kapso (`base_url`, `api_key`, `phone_number_id`, `webhook_secret`, `timeout_seconds`) y SMTP (`host`, `port`, `username`, `password`, `tls_mode`, `from_address`, `timeout_seconds`, `enabled`), aplicando validación estricta de HTTPS fuera de loopback y rechazo de combinaciones TLS inválidas.

- **Componente propietario:** `src/settings/` (soporte transversal).
- **Contratos/datos afectados:** Variables de entorno `KAPSO_*` y `SMTP_*`; cero cambios en `api-v1`.
- **Límite de transacción / efecto en sync y consumidores:** N/A (solo lectura de configuración al iniciar/inyectar).

**Acceptance criteria:**
- [x] Secretos (`api_key`, `webhook_secret`, `password`) quedan protegidos (`SecretStr` o `repr=False`) sin imprimirse en logs ni errores.
- [x] En entornos distintos de desarrollo/loopback se exige HTTPS para `KAPSO_BASE_URL` y se rechaza `STARTTLS` + `SSL` simultáneos.
- [x] Pruebas unitarias cubren carga por defecto, rechazo de configuración insegura y serialización segura.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_communications_settings.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Verificar que la app arranca con valores de desarrollo sin requerir claves reales de Kapso cuando el worker está deshabilitado. *(Diferido con verificación de arranque completo / worker en fases posteriores.)*

**Dependencies:** `C01`

**Files likely touched:**
- `src/settings/communications_settings.py` *(nuevo)*
- `src/settings/__init__.py`
- `tests/test_communications_settings.py` *(nuevo)*

**Estimated scope:** S

---

## T05: Implementar adaptadores técnicos puros `kapso.py`, `mailer.py` y `read_raw_body`

**Status:** Done

> **Evidencia (2026-12-30):** Implementados `read_raw_body` en `src/core/schema/http.py`, `KapsoClient` + `verify_webhook_signature` + `close_transports()` en `src/core/services/kapso.py` (cableado en `src/application.py`), y `SMTPMailer` (`plain`/`starttls`/`ssl` vía `asyncio.to_thread`) en `src/core/services/mailer.py`. `tests/test_communications_adapters.py` (`6/6`, con `MockTransport` y mocks de `smtplib`; prueba en vivo contra Mailpit diferida junto con `T02`), `test_*structure*.py` (`115/115`) y `scripts/export_contracts.py --check` (`243 paths, 509 HTTP schemas, 193 batch actions`) en verde.

**Description:** Construir en `src/core/services/` el cliente asíncrono de Kapso (`kapso.py` sobre `httpx.AsyncClient` para envío de plantillas `v24.0`, consulta `GET .../messages?fields=kapso(default)` y verificación HMAC-SHA256 de `X-Webhook-Signature` sobre bytes crudos) y el adaptador SMTP (`mailer.py` usando `smtplib` + `EmailMessage` vía `asyncio.to_thread` sin dependencias nuevas), más la dependencia `read_raw_body` en `src/core/schema/http.py` para inyectar bytes crudos sin `Request` en rutas.

- **Componente propietario:** `src/core/services/` y `src/core/schema/http.py` (sin importar `src/api/`).
- **Contratos/datos afectados:** Ninguno público; define tipos internos de resultado (`sent`, `temp_failure`, `perm_failure`, `outcome_unknown`).
- **Límite de transacción / efecto en sync y consumidores:** Ejecución estrictamente externa a transacciones PostgreSQL; no toca `sync`.

**Acceptance criteria:**
- [x] `kapso.py` clasifica explícitamente timeouts/cortes post-envío como `outcome_unknown`, `429`/`5xx` previos como `temp_failure` y `4xx` de plantilla/número como `perm_failure`, y verifica `X-Webhook-Signature` con `hmac.compare_digest` sobre bytes crudos.
- [x] `mailer.py` envía correos UTF-8 (texto plano y HTML opcional) en modos `plain`, `starttls` y `ssl` sin bloquear el event loop.
- [x] Pruebas unitarias (mock `httpx.MockTransport` para Kapso + mocks `smtplib` para SMTP) pasan en verde. *(Envío real contra Mailpit diferido junto con `T02`.)*

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_communications_adapters.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Inspeccionar un correo enviado por `mailer.py` en la interfaz web de Mailpit (`http://127.0.0.1:8025`). *(Diferido hasta provisión manual de infraestructura en `T02`.)*

**Dependencies:** `T04`, `T02`

**Files likely touched:**
- `src/core/services/kapso.py` *(nuevo)*
- `src/core/services/mailer.py` *(nuevo)*
- `src/core/services/__init__.py`
- `src/core/schema/http.py`
- `tests/test_communications_adapters.py` *(nuevo)*

**Estimated scope:** M

---

## T06: Implementar `src/api/communications/domain/` y constructores neutros

**Status:** Done

> **Evidencia (2026-12-30):** Creado `src/api/communications/domain/` (`models.py`, `templates.py`, `webhooks.py`, `__init__.py`), marcador `src/api/communications/repository/dao.py` y entrada `"communications": set()` en `KNOWN_DAO_NAMES` (`tests/test_accounts_structure.py`). Máquina de estados prohíbe `outcome_unknown -> processing`/`queued` (`CM-D06`), constructores bloquean contenido clínico y documentos restringidos (`informed_consent`, `parent_guidance`, etc.), e incluyen `scrub_ephemeral_params()` (`"[REDACTED]"`). Nombres exactos de plantillas Meta (`CM-O02`) permanecen parametrizables hasta `T01`. Verificado con `tests/test_communications_domain.py` y `test_*structure*.py` (`120/120`).

**Description:** Crear el paquete `src/api/communications/domain/` con esquemas Pydantic heredados de `src.core.schema.BaseModel` (`extra="forbid"`), tipos puros de la máquina de estados (`CommunicationJobStatus`), validación de direcciones/canales, constructores puros de parámetros de plantilla con rechazo estricto de contenido clínico (`CM-D07`), y esquemas de payload webhook v2 de Kapso.

- **Componente propietario:** `src/api/communications/domain/`.
- **Contratos/datos afectados:** Esquemas internos y DTOs futuros de `communications`; sin dependencias de FastAPI, SQLAlchemy ni `core.services`.
- **Límite de transacción / efecto en sync y consumidores:** Dominio puro sin I/O ni persistencia.

**Acceptance criteria:**
- [x] Todos los esquemas heredan de `src.core.schema.BaseModel` y mantienen camelCase JSON / snake_case Python (`test_project_structure.py`).
- [x] La máquina de estados valida transiciones legales y prohíbe pasar directamente de `outcome_unknown` a nuevo envío sin conciliación.
- [x] Los constructores de plantillas rechazan explícitamente documentos `informed_consent`/`parent_guidance` y cualquier campo no administrativo.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_communications_domain.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: Verificar que `domain/` no importa `httpx`, `smtplib`, `fastapi` ni `sqlalchemy`.

**Dependencies:** `C01`

**Files likely touched:**
- `src/api/communications/domain/__init__.py` *(nuevo)*
- `src/api/communications/domain/models.py` *(nuevo)*
- `src/api/communications/domain/templates.py` *(nuevo)*
- `src/api/communications/domain/webhooks.py` *(nuevo)*
- `tests/test_communications_domain.py` *(nuevo)*

**Estimated scope:** M

---

## T07: Crear migración Alembic, modelos SQLAlchemy, DAOs (`commit=False`) y registrar `KNOWN_DAO_NAMES`

**Status:** Todo

**Description:** Implementar la migración Alembic conforme a `docs/database-schema.md` (5 tablas de `communications` + columnas aditivas `email` y `communications_*_access`), los modelos ORM y los 5 DAOs derivados de `core/db/dao.py` con `commit=False`, registrando `KNOWN_DAO_NAMES["communications"]` en `tests/test_accounts_structure.py`, junto a pruebas de persistencia.

- **Componente propietario:** `src/api/communications/repository/` + migración Alembic operativa.
- **Contratos/datos afectados:** Esquema físico PostgreSQL `nightingale`; aún sin exposición HTTP ni cambios en `api-v1`.
- **Límite de transacción / efecto en sync y consumidores:** Todos los DAOs reciben `AsyncSession` y usan `commit=False`.

**Acceptance criteria:**
- [ ] `alembic upgrade head` y `alembic downgrade -1` ejecutan limpiamente sobre PostgreSQL local.
- [ ] Todos los DAOs en `src/api/communications/repository/dao.py` heredan de `DAO` y están declarados en `KNOWN_DAO_NAMES["communications"]` sin `commit=True`.
- [ ] `test_*structure*.py` y pruebas de restricciones/índices en PostgreSQL pasan en verde.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_persistence.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Verificar en PostgreSQL local las restricciones `CHECK` y claves únicas de `communication_jobs` y `communication_webhook_events`.

**Dependencies:** `T03`, `T06`

**Files likely touched:**
- `migrations/versions/20261218_03_communications_and_emails.py` *(nuevo; ajustar prefijo secuencial)*
- `src/api/communications/repository/models.py` *(nuevo)*
- `src/api/communications/repository/dao.py` *(nuevo)*
- `tests/test_accounts_structure.py`
- `tests/test_communications_persistence.py` *(nuevo)*

**Estimated scope:** M

---

## C02: Revisión de adaptadores, dominio, migraciones y límites hexagonales
- [ ] Firma HMAC-SHA256 de Kapso, manejo de timeouts hacia `outcome_unknown`, adaptador SMTP contra Mailpit y reglas de dominio probadas en verde
- [ ] Migración Alembic aplica/revierte limpio y `test_*structure*.py` pasa sin incrementar `Any`/`cast`/`type: ignore`
- [ ] Revisión y aceptación del usuario completada

---

## T08: Añadir `email` opcional normalizado en `patients`

**Status:** Todo

**Description:** Extender de forma retrocompatible `patients` (`AccountPatient` y `ContactPerson`) con `email: str | None = None` normalizado a minúsculas tras `strip()`, actualizando dominio, modelos SQLAlchemy y casos de uso de pacientes y contactos (`patients_cases.py` y `contacts_cases.py`), preservando el aislamiento respecto a identidad (`D06`/`D45`).

- **Componente propietario:** `src/api/patients/`.
- **Contratos/datos afectados:** Esquemas y proyecciones de `RegisterPatient`, `UpdatePatient`, `RegisterContactPerson` y `UpdateContactPerson` (tabla en `docs/api-v1.md` se sincroniza en `T18`).
- **Límite de transacción / efecto en sync y consumidores:** Transacción única `transaction(db)`; `email` entra de forma aditiva/retrocompatible en `sync` de pacientes.

**Acceptance criteria:**
- [ ] `RegisterPatient`, `UpdatePatient`, `RegisterContactPerson` y `UpdateContactPerson` aceptan `email=None` retrocompatiblemente, normalizan a minúsculas y rechazan formatos inválidos.
- [ ] Pacientes y contactos existentes sin `email` conservan compatibilidad total en lecturas y snapshots.
- [ ] `email` jamás actúa como criterio de fusión ni llave de identidad entre cuentas (`D08`/`D45`).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_patients.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Comprobar en JSON camelCase que `email` se serializa como `null` cuando no existe.

**Dependencies:** `C02`

**Files likely touched:**
- `src/api/patients/domain/patients.py`
- `src/api/patients/repository/models.py`
- `src/api/patients/application/patients_cases.py`
- `src/api/patients/application/contacts_cases.py`
- `tests/test_patients.py`

**Estimated scope:** M

---

## T09: Añadir permisos `communications_read` y `communications_manage` en `accounts`/`authorization`

**Status:** Todo

**Description:** Incorporar `communications_read_access` y `communications_manage_access` en `AccountMembership` (`'none'` por defecto para asistentes, acceso completo para propietario), registrar ambas acciones en `src/api/accounts/domain/policies.py`, implementar `SetMemberCommunicationsPermissions` en `management_cases.py` y proyectarlas en `accounts_cases.py` con invalidación de `permission_epoch` para `sync`.

- **Componente propietario:** `src/api/accounts/` (y contexto consumido por `authorization` / `sync`).
- **Contratos/datos afectados:** Proyección de membresía y permisos, y acción `SetMemberCommunicationsPermissions`.
- **Límite de transacción / efecto en sync y consumidores:** Transacción única `transaction(db)`; invalida `permission_epoch`/alcance en `sync` al modificar permisos.

**Acceptance criteria:**
- [ ] Asistentes inician con `communications_read = "none"` y `communications_manage = "none"`, sin herencia desde permisos clínicos, `billing` ni `inventory`.
- [ ] Cambiar permisos con `SetMemberCommunicationsPermissions` exige rol propietario y actualiza `permission_epoch` en la misma transacción.
- [ ] Todas las mutaciones y lecturas restringidas revalidan el permiso vigente en `AccountContext`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_permissions.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Verificar que asistentes sin permiso reciben `403` al consultar o disparar comunicaciones.

**Dependencies:** `T07`, `T08`

**Files likely touched:**
- `src/api/accounts/repository/models.py`
- `src/api/accounts/domain/policies.py`
- `src/api/accounts/application/management_cases.py`
- `src/api/accounts/application/accounts_cases.py`
- `tests/test_communications_permissions.py` *(nuevo)*

**Estimated scope:** M

---

## T10: Implementar motor worker outbox, reconciliación `outcome_unknown`, scrubbing y `worker.py`

**Status:** Todo

**Description:** Implementar en `src/api/communications/application/` el ciclo del worker outbox (`SELECT ... FOR UPDATE SKIP LOCKED` con `locked_by`/`locked_until`), despacho hacia `kapso.py` / `mailer.py` fuera de transacciones, backoff incremental por errores temporales, reconciliación de `outcome_unknown`, despertar `LISTEN/NOTIFY` (`nightingale_comm`), purga (`"[REDACTED]"`) de secretos efímeros de grants al alcanzar estado terminal, y entrypoint `src/api/communications/worker.py`.

- **Componente propietario:** `src/api/communications/application/` + entrypoint `src/api/communications/worker.py`.
- **Contratos/datos afectados:** Estados de `communication_jobs` y filas inmutables en `communication_attempts`.
- **Límite de transacción / efecto en sync y consumidores:** Reclamo breve en PostgreSQL → cierre de transacción → llamada externa → nueva transacción breve para registrar resultado; cero HTTP bloqueado.

**Acceptance criteria:**
- [ ] Dos workers concurrentes nunca reclaman el mismo `communication_job` (`SKIP LOCKED`) y un lease expirado se recupera automáticamente.
- [ ] Un timeout ante Kapso transiciona el trabajo a `outcome_unknown` y el ciclo siguiente concilia con `GET .../messages` antes de decidir si reintenta o marca `sent`/`failed`.
- [ ] Al pasar un job de grant a `sent`/`failed`/`cancelled`, cualquier secreto efímero en `template_params_json` queda purgado (`"[REDACTED]"`).

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_worker.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Ejecutar `uv run python -m src.api.communications.worker` en modo prueba contra Mailpit local y verificar cambio `queued → sent`.

**Dependencies:** `T05`, `T07`

**Files likely touched:**
- `src/api/communications/application/outbox.py` *(nuevo)*
- `src/api/communications/application/worker.py` *(nuevo)*
- `src/api/communications/worker.py` *(nuevo)*
- `tests/test_communications_worker.py` *(nuevo)*

**Estimated scope:** M

---

## T11: Integrar planificación e invalidación atómica de recordatorios en `appointments`

**Status:** Todo

**Description:** Conectar `appointments` (`appointments_cases.py`) con casos de uso de `communications` dentro de `transaction(db)` (`commit=False`) para planificar recordatorios según `Account.reminders_enabled` y `AccountCommunicationSettings` al crear/reprogramar citas (destinando a `responsible_contact_id` si existe), cancelar trabajos obsoletos en reprogramaciones/cancelaciones/completados/ausencias, y revalidar estado/versión de la cita en el worker justo antes del envío.

- **Componente propietario:** `src/api/communications/application/appointment_reminders.py` consumido por `src/api/appointments/application/appointments_cases.py`.
- **Contratos/datos afectados:** `communication_jobs` ligados a `appointment_id` y `appointment_version`; snapshots administrativos de cita únicamente.
- **Límite de transacción / efecto en sync y consumidores:** Planificación/cancelación corre en la misma `transaction(db)` de `appointments` sin llamadas externas; fallos de envío no revierten citas.

**Acceptance criteria:**
- [ ] `CreateAppointment` y `RescheduleAppointment` generan trabajos con `idempotency_key` determinista y `RescheduleAppointment`/`CancelAppointment` cancelan trabajos previos atómicamente.
- [ ] Si el paciente es menor con `responsible_contact_id`, el recordatorio usa el contacto responsable; si cambia de versión antes de enviarse, el worker cancela el job sin enviar.
- [ ] Ningún payload de recordatorio contiene motivos clínicos ni campos ajenos a snapshots administrativos y enlace opcional.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_appointment_reminders.py -v`
- [ ] Build or broader check: `uv run python -m unittest tests/test_operations.py tests/test_communications_worker.py -v`
- [ ] Manual check: Crear y reprogramar una cita en prueba de integración verificando que solo quede activo el recordatorio de la versión vigente.

**Dependencies:** `T09`, `T10`

**Files likely touched:**
- `src/api/communications/application/appointment_reminders.py` *(nuevo)*
- `src/api/appointments/application/appointments_cases.py`
- `tests/test_appointment_reminders.py` *(nuevo)*

**Estimated scope:** M

---

## T12: Procesar webhooks de Kapso (estados de entrega y respuestas interactivas de citas)

**Status:** Todo

**Description:** Implementar el caso de uso receptor de webhooks de Kapso que verifica `X-Webhook-Signature`, deduplica eventos en `communication_webhook_events`, actualiza estados de `communication_jobs` (`sent`, `delivered`, `read`, `failed` y resolución de `outcome_unknown`), maneja opt-out entrante y traduce pulsaciones de botón interactivo invocando el caso de uso autorizado de `appointments` (`actor_kind = "patient" | "contact_person"`).

- **Componente propietario:** `src/api/communications/application/webhooks.py` (invocando `appointments`).
- **Contratos/datos afectados:** `communication_webhook_events`, `communication_jobs`, `patient_communication_preferences` y `appointments`/`appointment_histories`.
- **Límite de transacción / efecto en sync y consumidores:** Transacción atómica por evento webhook; cambios sobre cita emiten delta normal en `ChangeLog`/`sync` para el escritorio.

**Acceptance criteria:**
- [ ] Firma HMAC inválida devuelve error de autenticación antes de abrir escritura; evento repetido (`provider_event_key`) es idempotente (`200` sin doble efecto).
- [ ] `whatsapp.message.delivered` / `read` / `failed` actualizan el job correspondiente y resuelven trabajos en `outcome_unknown`.
- [ ] Respuesta de botón interactivo aplica confirmación o flujo acordado en `CM-O03` sobre la versión vigente de la cita, registrando `actor_kind` correcto en `appointment_histories`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_webhooks.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Simular secuencia `sent → delivered → button_reply` y verificar cambio reflejado en `ChangeLog` de citas.

**Dependencies:** `T11`

**Files likely touched:**
- `src/api/communications/application/webhooks.py` *(nuevo)*
- `src/api/appointments/application/appointments_cases.py`
- `tests/test_communications_webhooks.py` *(nuevo)*

**Estimated scope:** M

---

## C03: Revisión de worker, recordatorios de citas e idempotencia
- [ ] Cita creada/reprogramada/cancelada planifica e invalida trabajos en la misma transacción; webhook de botón aplica confirmación/solicitud vía `appointments` con trazabilidad
- [ ] Simulación de timeout produce `outcome_unknown` y concilia sin doble envío; deduplicación de webhooks probada
- [ ] Revisión y aceptación del usuario completada

---

## T13: Implementar envío explícito de `PatientBillingGrant` y `PatientDocumentGrant`

**Status:** Todo

**Description:** Implementar los casos de uso para que personal con `communications_manage` envíe por Kapso o SMTP un `PatientBillingGrant` o `PatientDocumentGrant` mediante **emisión atómica + envío** (invocando `issue_grant` en `billing`/`clinical_documents`) o pasando `{ grantId, grantSecret }` verificado por SHA-256 contra `token_hash`/`secret_hash`, aplicando bloqueo duro a `informed_consent` (`CON`) y `parent_guidance` y sin contenido clínico.

- **Componente propietario:** `src/api/communications/application/grant_delivery.py` (consumiendo `billing` y `clinical_documents`).
- **Contratos/datos afectados:** `communication_jobs`, tablas de grants si emite en el acto y auditoría de envío.
- **Límite de transacción / efecto en sync y consumidores:** Valida permisos, verifica hash o emite grant y encola `communication_job` en `transaction(db)`; envío ocurre en worker y purga el secreto efímero al finalizar (`T10`).

**Acceptance criteria:**
- [ ] Enviar un `PatientDocumentGrant` de tipo `informed_consent` (`CON`) o `parent_guidance` falla deterministamente (`403`/`409`) sin emitir grant ni crear job.
- [ ] Un `grantSecret` que no coincide con el `token_hash`/`secret_hash` persistido, o un grant revocado/expirado, falla antes de encolar.
- [ ] Un envío válido (`prescription`, `diagnostic_order`, `billing`) genera trabajo neutro sin medicamentos, exámenes ni diagnósticos y purga el secreto al concluir.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_grants.py -v`
- [ ] Build or broader check: `uv run python -m unittest tests/test_billing_patient_access.py tests/test_clinical_documents_http.py -v`
- [ ] Manual check: Inspeccionar payload generado para WhatsApp y correo confirmando ausencia de medicamentos, exámenes o diagnósticos.

**Dependencies:** `T09`, `T10`

**Files likely touched:**
- `src/api/communications/application/grant_delivery.py` *(nuevo)*
- `src/api/billing/application/grant_cases.py`
- `src/api/clinical_documents/application/patient_cases.py`
- `tests/test_communications_grants.py` *(nuevo)*

**Estimated scope:** M

---

## T14: Implementar envío directo de `InventoryRestockOrder` a proveedores

**Status:** Todo

**Description:** Implementar el caso de uso de `communications` que toma una `InventoryRestockOrder` y su `InventorySupplier`, valida teléfono WhatsApp o correo según canal elegido, encola el pedido formateado sin PII de pacientes y permite transicionar la orden de `draft` a `sent` manteniendo intacta la capacidad offline de copia manual en `inventory`.

- **Componente propietario:** `src/api/communications/application/inventory_dispatch.py` (coordinado con `inventory`).
- **Contratos/datos afectados:** `communication_jobs`, `inventory_restock_orders` (`status = "sent"`, `ordered_at`) y `ChangeLog` de `inventory`.
- **Límite de transacción / efecto en sync y consumidores:** Valida orden y proveedor, actualiza estado si aplica y encola job en una sola `transaction(db)`; la entrega externa corre en worker.

**Acceptance criteria:**
- [ ] Proveedor sin teléfono/correo para el canal elegido devuelve error de regla claro (`422`/`409`) sin mutar la orden.
- [ ] El mensaje contiene únicamente insumos, cantidades y notas de compra, jamás datos de pacientes o clínicos.
- [ ] El flujo previo `MarkInventoryRestockOrderSent` para copia offline en escritorio sigue funcionando sin cambios.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_inventory.py -v`
- [ ] Build or broader check: `uv run python -m unittest tests/test_inventory_restock.py -v`
- [ ] Manual check: Enviar una orden de prueba por correo hacia Mailpit y confirmar su formato y paso a `sent`.

**Dependencies:** `T09`, `T10`

**Files likely touched:**
- `src/api/communications/application/inventory_dispatch.py` *(nuevo)*
- `src/api/inventory/application/restock_cases.py`
- `tests/test_communications_inventory.py` *(nuevo)*

**Estimated scope:** S

---

## T15: Implementar notificaciones post-commit de `subscriptions` (`D15`/`D24`)

**Status:** Todo

**Description:** Conectar el ciclo de vida de `subscriptions` (reporte de pago recibido en `report_cases.py`, aprobación/rechazo en `review_cases.py`, y recordatorios programados de pre-vencimiento y entrada en periodo de gracia de 7 días en `subscription_cases.py`) con el encolado duradero de `communications` vía correo electrónico (y WhatsApp administrativo opcional), usando el correo resuelto en `CM-O06`.

- **Componente propietario:** `src/api/communications/application/platform_notices.py` consumido por `src/api/subscriptions/application/`.
- **Contratos/datos afectados:** `communication_jobs`; cero cambios en las respuestas HTTP o cálculos de saldo/gracia de `subscriptions`.
- **Límite de transacción / efecto en sync y consumidores:** El encolado usa `commit=False` dentro de la transacción de la acción origen; fallos de envío SMTP nunca bloquean revisiones ni reportes.

**Acceptance criteria:**
- [ ] Reportar pago, aprobar/rechazar reporte o entrar en gracia de 7 días genera exactamente un trabajo idempotente al propietario.
- [ ] Si un reporte es rechazado, el correo incluye el motivo administrativo sin exponer evidencia ni archivos adjuntos.
- [ ] Pruebas unitarias cubren todos los eventos sin romper la suite existente de `test_subscription_*`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_subscriptions.py -v`
- [ ] Build or broader check: `uv run python -m unittest tests/test_subscription_reports.py tests/test_subscription_renewals.py -v`
- [ ] Manual check: Aprobar y rechazar un reporte de prueba verificando los correos capturados en Mailpit.

**Dependencies:** `T10`, `T01`

**Files likely touched:**
- `src/api/communications/application/platform_notices.py` *(nuevo)*
- `src/api/subscriptions/application/report_cases.py`
- `src/api/subscriptions/application/review_cases.py`
- `src/api/subscriptions/application/subscription_cases.py`
- `tests/test_communications_subscriptions.py` *(nuevo)*

**Estimated scope:** M

---

## T16: Implementar notificaciones post-commit de `AccountInvitation` (`D09`) y seguridad `DeviceToken` (`D45`)

**Status:** Todo

**Description:** Conectar `src/api/accounts/application/invitations_cases.py` (creación de `AccountInvitation`) y `src/api/authorization/application/authorization_cases.py` (`IssueDeviceToken`, login nativo y revocación de dispositivo/token) con `platform_notices.py` para enviar avisos de correo sin exponer jamás tokens opacos `ngt_...`, contraseñas ni códigos MFA.

- **Componente propietario:** `src/api/communications/application/platform_notices.py` consumido por `accounts` y `authorization`.
- **Contratos/datos afectados:** `communication_jobs`; cero cambios en las respuestas de login/dispositivos existentes.
- **Límite de transacción / efecto en sync y consumidores:** El encolado corre en la misma `transaction(db)` (`commit=False`); fallos externos nunca bloquean emisión o revocación de credenciales.

**Acceptance criteria:**
- [ ] Crear una `AccountInvitation` encola un aviso idempotente al invitado cuando exista correo destino resuelto (`CM-O06`).
- [ ] Emitir o revocar un `DeviceToken` encola alerta de seguridad mostrando únicamente nombre del dispositivo y hora, jamás el secreto `ngt_...`.
- [ ] `tests/test_access_credentials.py` y las nuevas pruebas pasan sin regresiones.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_account_notices.py -v`
- [ ] Build or broader check: `uv run python -m unittest tests/test_access_credentials.py -v`
- [ ] Manual check: Inspeccionar el correo de alerta en Mailpit comprobando ausencia total de tokens o datos sensibles.

**Dependencies:** `T15`, `T09`

**Files likely touched:**
- `src/api/communications/application/platform_notices.py`
- `src/api/accounts/application/invitations_cases.py`
- `src/api/authorization/application/authorization_cases.py`
- `tests/test_communications_account_notices.py` *(nuevo)*

**Estimated scope:** S

---

## T17: Implementar alertas operativas (`RF-07`) y disparo de seguimientos neutros (`D43`)

**Status:** Todo

**Description:** Implementar las consultas paginadas de alertas de comunicación (citas próximas sin confirmar, entregas `failed` y `outcome_unknown` vencidos), el reintento manual explícito tras revisión y el caso de uso de disparo manual de recordatorios de seguimiento usando exclusivamente la etiqueta cerrada `neutralBookingLabel` de `D43` (`src/api/specialties/application/synergy_cases.py`).

- **Componente propietario:** `src/api/communications/application/alerts_and_followups.py`.
- **Contratos/datos afectados:** Lecturas paginadas `page`/`shows` e ítems de seguimiento neutro sin exponer historia clínica.
- **Límite de transacción / efecto en sync y consumidores:** Reintento manual y disparo de seguimiento corren en `transaction(db)` con auditoría y permiso `communications_manage`.

**Acceptance criteria:**
- [ ] La consulta de alertas pagina con `page`/`shows` (`items`/`total`) respetando aislamiento por `account_id` y permiso `communications_read`.
- [ ] El disparo de seguimiento acepta únicamente `neutralBookingLabel` del catálogo cerrado `D43` y rechaza texto clínico libre o etiquetas no autorizadas.
- [ ] El reintento manual solo opera sobre trabajos en `failed` o `outcome_unknown` vencido, registrando nueva auditoría.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_followups.py -v`
- [ ] Build or broader check: `uv run python -m unittest tests/test_pediatric_dentistry_synergy_4c_e2e.py -v`
- [ ] Manual check: Comprobar en JSON que una alerta o seguimiento jamás expone diagnósticos, vacunas o notas de evolución.

**Dependencies:** `T11`, `T12`

**Files likely touched:**
- `src/api/communications/application/alerts_and_followups.py` *(nuevo)*
- `src/api/specialties/application/synergy_cases.py`
- `tests/test_communications_followups.py` *(nuevo)*

**Estimated scope:** M

---

## C04: Revisión de los seis flujos y aislamiento clínico
- [ ] Todos los flujos verificados con pruebas unitarias/integración; pruebas negativas garantizan cero fuga clínica en WhatsApp/correo, purga de secretos efímeros de grants y bloqueo duro de `CON` y `parent_guidance`
- [ ] Revisión y aceptación del usuario completada

---

## T18: Exponer rutas HTTP, registrar en `src/application.py` y actualizar tabla de `docs/api-v1.md`

**Status:** Todo

**Description:** Construir `src/api/communications/infrastructure/communications_api.py` (rutas de consulta, configuración, alertas, envíos explícitos y `POST /v1/webhooks/kapso` usando `Depends(read_raw_body)` sin `Request` para cumplir `test_authorization_structure.py`), registrar el router en `src/application.py`, y añadir las filas correspondientes en las tablas de rutas y acciones de `docs/api-v1.md`.

- **Componente propietario:** `src/api/communications/infrastructure/` + `src/application.py`.
- **Contratos/datos afectados:** Rutas HTTP públicas y tabla de rutas/acciones en `docs/api-v1.md`.
- **Límite de transacción / efecto en sync y consumidores:** Los endpoints delegan en casos de uso y traducen `Ok`/`Err` sin lógica de negocio, helpers ni `Request` en `infrastructure/`.

**Acceptance criteria:**
- [ ] Todas las rutas declaran anotaciones de retorno explícitas, sin `Request`, helpers ni violaciones a `test_*structure*.py`.
- [ ] `POST /v1/webhooks/kapso` valida firma HMAC sobre `raw_body` antes de invocar el caso de uso y responde `401` ante firma inválida.
- [ ] `docs/api-v1.md` queda 100% alineado con las rutas FastAPI registradas.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_http.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Abrir `/docs` de FastAPI en local y verificar esquemas camelCase y códigos de respuesta.

**Dependencies:** `C04`

**Files likely touched:**
- `src/api/communications/infrastructure/__init__.py` *(nuevo)*
- `src/api/communications/infrastructure/communications_api.py` *(nuevo)*
- `src/application.py`
- `docs/api-v1.md`
- `tests/test_communications_http.py` *(nuevo)*

**Estimated scope:** M

---

## T19: Integrar audiencia cerrada `communications` en `sync` y eventos en `audit`

**Status:** Todo

**Description:** Registrar la audiencia cerrada `communications` en `src/api/sync/` (catálogo de acciones `UpdateAccountCommunicationSettings`, `SetPatientCommunicationPreferences`, `SetMemberCommunicationsPermissions`, proyección `REPEATABLE READ` en snapshots, deltas en `ChangeLog` y registro de auditoría en `audit`) respetando filtrado por permiso y época.

- **Componente propietario:** `src/api/sync/` y `src/api/audit/` en coordinación con `communications`.
- **Contratos/datos afectados:** `OperationEnvelope` / `capabilities.json` / `sync` snapshots y deltas.
- **Límite de transacción / efecto en sync y consumidores:** Cada operación batch y su registro en `ChangeLog` + `audit` comparten la misma `transaction(db)`.

**Acceptance criteria:**
- [ ] `snapshot` y `changes` filtran la audiencia `communications` por permiso vigente (`communications_read`) y jamás filtran secretos o payloads externos.
- [ ] Las operaciones batch son idempotentes por `(account_id, actor_user_id, operation_id)` y actualizan `AccountSyncHead`.
- [ ] Las acciones relevantes quedan trazadas en `audit` sin usar logs como sustituto.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_communications_sync.py -v`
- [ ] Build or broader check: `uv run python -m unittest tests/test_operations.py tests/test_downloads.py -v`
- [ ] Manual check: Ejecutar flujo batch de preferencias + descarga incremental verificando orden estable y aislamiento entre cuentas.

**Dependencies:** `T18`

**Files likely touched:**
- `src/api/sync/domain/operations.py`
- `src/api/sync/application/operations_cases.py`
- `src/api/sync/application/snapshot_cases.py`
- `src/api/audit/domain/audit.py`
- `tests/test_communications_sync.py` *(nuevo)*

**Estimated scope:** M

---

## T20: Verificación integral, aislamiento cruzado, probes en vivo y exportación contractual

**Status:** Todo

**Description:** Ejecutar pruebas de aislamiento entre cuentas/clínica, escribir probe en vivo contra PostgreSQL + Mailpit (`/api/v1/messages`) y Kapso Sandbox opcional (`test-support/communications/check.py`), correr la suite completa + `test_*structure*.py`, exportar y validar `contracts/api-v1/` (`scripts/export_contracts.py --check`) y actualizar el resumen en `docs/nightingale-api.md` y `README.md`.

- **Componente propietario:** Transversal (`tests/`, `test-support/`, `contracts/api-v1/`, `docs/`).
- **Contratos/datos afectados:** Paquete contractual `contracts/api-v1/` consumido por `nightingale` escritorio.
- **Límite de transacción / efecto en sync y consumidores:** Verifica compatibilidad integral antes de habilitar el plan espejo de escritorio.

**Acceptance criteria:**
- [ ] `uv run python scripts/export_contracts.py --check` y `test_*structure*.py` pasan sin errores ni desviaciones de ratchet.
- [ ] El probe en vivo confirma envío real SMTP a Mailpit (`/api/v1/messages`) y ciclo completo en PostgreSQL real.
- [ ] `docs/nightingale-api.md` y `README.md` reflejan el nuevo componente implementado sin afirmaciones no verificadas.

**Verification:**
- [ ] Focused tests: `uv run python test-support/communications/check.py` y `uv run python -m unittest discover -s tests -p "test_*communications*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check` y `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Verificar `git status` limpio de temporales antes de solicitar aceptación en `C05`.

**Dependencies:** `T19`, `P-20261218-01-authentik-native-login-api/C04`

**Files likely touched:**
- `test-support/communications/check.py` *(nuevo)*
- `contracts/api-v1/*`
- `docs/nightingale-api.md`
- `README.md`

**Estimated scope:** M

---

## C05: Aceptación final API y entrega contractual a escritorio
- [ ] Suite completa, `test_*structure*.py`, probes en vivo PostgreSQL + Mailpit y `uv run python scripts/export_contracts.py --check` en verde
- [ ] Contratos oficiales `contracts/api-v1/` listos para consumo de [P-20261218-02-communications-kapso-mailpit-desktop](../../../nightingale/tasks/P-20261218-02-communications-kapso-mailpit-desktop/plan.md)
- [ ] Aceptación final del usuario completada
