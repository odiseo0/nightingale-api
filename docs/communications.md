# Especificación funcional y técnica: Comunicaciones transaccionales (`communications`) con Kapso (WhatsApp) y Mailpit/SMTP

**Versión:** 0.1  
**Fecha:** 2026-12-18  
**Estado:** Setup base y dominio puro implementados el 2026-12-30 (`T04`, `T05`, `T06` y referencia Mailpit `axllent/mailpit:v1.35.1` en [P-20261218-02-communications-kapso-mailpit-api](../tasks/P-20261218-02-communications-kapso-mailpit-api/plan.md)). Infraestructura (`T02`, Compose/Terraform) diferida a provisión manual; `CM-O01`–`CM-O06` (`T01`), esquema físico (`T03`), persistencia/worker/flujos/HTTP (`T07`–`T20`) siguen pendientes.
**Ámbito:** Notificaciones salientes y recepción de webhooks en `nightingale-api` + configuración, preferencias, disparos explícitos y alertas en `nightingale` escritorio.  
**Documentos relacionados:** [arquitectura de API](architecture.md), [decisiones](decisions.md), [esquema físico](database-schema.md), [contrato HTTP v1](api-v1.md), [autorización RBAC/ABAC](authorization-rbac-abac.md), [facturación de pacientes](patient-billing.md), [documentos clínicos](clinical-documents.md), [inventario del consultorio](practice-inventory.md) y [suscripciones de cuentas](account-subscriptions.md).

---

## 1. Propósito, alcance y retiro de `n8n` en v1

Este documento especifica el componente hexagonal **`communications`** y su infraestructura de mensajería para resolver recordatorios automáticos de citas, entregas de enlaces seguros al paciente, envío directo de reposición a proveedores, notificaciones operativas de cuenta/suscripción/seguridad y seguimientos administrativos neutros.

### 1.1 Por qué prescindimos de `n8n` en v1

Las propuestas históricas (`D03`, `O07`, plan maestro inicial) contemplaban a `n8n` como orquestador externo de flujos de comunicación. Con la madurez alcanzada por `nightingale-api` (20 componentes hexagonales, `LISTEN/NOTIFY` en PostgreSQL, `ValkeyCache` y `httpx` ya en dependencias) y la adopción de **Kapso** como API unificada sobre WhatsApp Business, mantener `n8n` en v1 introduce un servicio adicional sin valor proporcional:

1. **Una sola fuente transaccional y tipada:** el outbox (`communication_jobs`), el planificador, el worker y el receptor de webhooks viven dentro de `nightingale-api` bajo los mismos esquemas Pydantic (`BaseModel`), auditoría y pruebas de estructura.
2. **Menor superficie operativa y de seguridad:** se evita operar, versionar, respaldar y autenticar un orquestador separado con credenciales duplicadas de WhatsApp y correo.
3. **Respeto íntegro a `D03`:** la separación crítica de `D03` se conserva intacta — las transacciones de negocio únicamente escriben intención duradera con `commit=False`, y el worker de `communications` ejecuta toda llamada externa **después del commit** y fuera de `transaction(db)` de sincronización.

---

## 2. Decisiones base (`CM-D01`–`CM-D10`)

| ID | Decisión confirmada / propuesta (`D46`) | Consecuencia arquitectónica |
|---|---|---|
| `CM-D01` | **Retiro de `n8n` en v1:** el módulo `src/api/communications/` y un proceso worker dedicado de `nightingale-api` reemplazan a `n8n`. | Actualiza `D03` y cierra el tramo de orquestación de `O07`; si en el futuro se requieren flujos visuales externos, podrán conectarse como consumidores adicionales sin cambiar la fuente de verdad. |
| `CM-D02` | **Kapso como proveedor oficial de WhatsApp con número central de Nightingale:** se utiliza la API REST de Kapso (`v24.0`, proxy oficial Meta Partner) con un único `phone_number_id` de plataforma. | Cero fricción de onboarding para médicos independientes. Cada mensaje identifica al consultorio mediante `Account.display_name`. Se reserva `provider_phone_number_id` opcional en configuración por cuenta para habilitar multi-tenant futuro vía Kapso Platform sin migrar arquitectura. |
| `CM-D03` | **Adaptador SMTP estándar (`smtplib` + `EmailMessage` vía `asyncio.to_thread`) y Mailpit self-hosted:** cero dependencias Python nuevas; configuración 100% por variables de entorno (`SMTP_*`). | En desarrollo local, staging y CI apunta a **Mailpit**. Cuando exista dominio y correo productivo, el mismo adaptador apunta sin cambios de código a un MTA self-hosted real (p. ej. **Stalwart**, **Postal** o **Postfix**) o relay SMTP con SPF/DKIM/DMARC. |
| `CM-D04` | **Mailpit compartido en `compose.yaml`:** un contenedor `axllent/mailpit` atiende tanto a `nightingale-api` como a **Authentik** (`D45`). | Permite probar de inmediato recuperación de contraseñas, verificación de correo y alertas MFA de Authentik además de todos los flujos de correo de Nightingale. |
| `CM-D05` | **Outbox duradero en PostgreSQL (`communication_jobs`):** toda intención de envío se persiste en la misma `transaction(db)` (`commit=False`) que origina el hecho o comando. | Si el servidor cae tras el commit o la red falla, el trabajo no se pierde. Nunca se ejecutan llamadas HTTP/SMTP dentro de una transacción SQL. |
| `CM-D06` | **Estado `outcome_unknown` obligatorio ante timeout y conciliación previa:** un timeout o error ambiguo ante Kapso jamás dispara un reenvío ciego. | El trabajo pasa a `outcome_unknown` y se concilia contra Kapso (`GET .../messages?fields=kapso(default)` o webhook entrante) antes de reintentar o derivar a revisión manual. |
| `CM-D07` | **Aislamiento clínico absoluto:** ningún mensaje de WhatsApp ni correo electrónico puede incluir diagnósticos, condiciones, alergias, medicamentos, resultados, vacunas, notas clínicas ni consentimientos `CON` / `parent_guidance`. | Solo se envían datos administrativos neutros (fecha/hora, profesional, sede, servicio, importe/saldo administrativo) y enlaces opacos revocables (`PatientBillingGrant`, `PatientDocumentGrant` solo `prescription`/`diagnostic_order`, `neutralBookingLabel` de `D43`). |
| `CM-D08` | **Campo `email` opcional y normalizado en `account_patients` y `contact_people`:** almacenamiento en minúsculas tras `strip()`, validación de formato RFC sintáctico y sincronización bidireccional con escritorio. | Sirve como canal de respaldo o entrega explícita de comprobantes/enlaces. Jamás actúa como llave de identidad ni enlaza cuentas de usuario (`D06`/`D45`). |
| `CM-D09` | **Permisos administrativos independientes en `account_memberships`:** `communications_read_access` y `communications_manage_access` (`'none' \| 'granted'`, inicial `'none'` para asistentes y acceso completo para propietario). | Sigue exactamente el patrón de `D27` (`billing_*`) y `D44` (`inventory_*`): no hereda permisos clínicos ni financieros y revalida autorización vigente en cada operación. |
| `CM-D10` | **Alcance integral de flujos:** recordatorios de cita + respuesta interactiva, entrega de `grants` (`billing` y `clinical_documents` permitidos), pedidos a proveedores (`inventory`), avisos de plataforma (`subscriptions`, `AccountInvitation`, `DeviceToken`), seguimientos neutros (`D43`) y gancho futuro para `waitlist` (`P06`). | Cubre el ciclo completo de comunicaciones del producto sobre un único motor observable y auditable. |

---

## 3. Arquitectura técnica: Kapso (WhatsApp) y Mailpit/SMTP

### 3.1 Integración con Kapso (WhatsApp Business API)

Kapso actúa como proveedor oficial Meta Business Partner con proxy compatible con Graph API `v24.0`, manejo de plantillas y webhooks estructurados:

- **Endpoint de envío:** `POST https://api.kapso.ai/meta/whatsapp/v24.0/{phone_number_id}/messages`
- **Autenticación saliente:** cabecera `X-API-Key: <KAPSO_API_KEY>` y `Content-Type: application/json` usando `httpx.AsyncClient` (ya fijado en `pyproject.toml` como `httpx==0.28.1`). La configuración `KAPSO_*` incluye `KAPSO_ENABLED` (`false` por defecto; exige `KAPSO_API_KEY` y `KAPSO_PHONE_NUMBER_ID` cuando se habilita).
- **Plantillas fuera de ventana de 24 h:** todo mensaje proactivo (recordatorio, enlace, orden a proveedor, seguimiento neutro) usa `type: "template"` con plantilla aprobada en Meta/Kapso, idioma explícito (`es`) y parámetros posicionales ordenados.
- **Verificación criptográfica de webhooks entrantes:**
  - Cabecera `X-Webhook-Signature`: firma HMAC-SHA256 hexadecimal calculada con `KAPSO_WEBHOOK_SECRET` sobre los **bytes crudos (`raw_body`)** de la petición HTTP antes de parsear JSON.
  - Para cumplir la regla hexagonal de `tests/test_authorization_structure.py` (aplicada a todos los componentes por `tests/test_accounts_structure.py`), `src/api/communications/infrastructure/communications_api.py` **no** recibe `request: Request`; los bytes crudos se inyectan mediante una dependencia compartida en `src/core/schema/http.py` (`raw_body: Annotated[bytes, Depends(read_raw_body)]`).
  - Comparación en tiempo constante mediante `hmac.compare_digest`. Cualquier firma inválida o ausente responde `401` antes de tocar base de datos.
  - Cabecera `X-Webhook-Event` (y campo `event` en payload v2):
    - `whatsapp.message.received`: mensajes entrantes, incluyendo respuestas de botón rápido (`type: "interactive"`, `interactive.type == "button_reply"`, `button_reply.id`).
    - `whatsapp.message.sent`, `whatsapp.message.delivered`, `whatsapp.message.read`, `whatsapp.message.failed`: ciclo de vida de entrega saliente.
- **Idempotencia y conciliación de `outcome_unknown`:**
  - Cada intento guarda un `client_correlation_id` y el `provider_message_id` (`wamid...`) devuelto por Kapso.
  - Los webhooks entrantes se registran en `communication_webhook_events` usando clave única de evento (`provider_event_key`) para garantizar procesamiento *at-most-once*.
  - Si un envío sufre timeout o corte de red tras emitir la petición HTTP, el intento queda `outcome_unknown` y el worker ejecuta conciliación consultando `GET https://api.kapso.ai/meta/whatsapp/v24.0/{phone_number_id}/messages?fields=kapso(default)` (o esperando confirmación por webhook dentro de la ventana `CM-O05`) antes de reintentar o escalar a revisión manual.

### 3.2 Integración con Mailpit (desarrollo/staging/CI) y adaptador SMTP genérico

> [!WARNING]
> **Alcance operativo de Mailpit:** Mailpit (`axllent/mailpit`) es un servidor de captura e inspección de correo para desarrollo, staging y CI. **No es un MTA productivo para entrega externa** a buzones reales (no gestiona firma DKIM, SPF, DMARC, listas de supresión ni reputación IP; su modo `MP_SMTP_RELAY_CONFIG` únicamente reenvía a otro SMTP externo). En producción, la misma configuración `SMTP_*` apuntará a un MTA self-hosted dedicado (p. ej. **Stalwart**, **Postal** o **Postfix** con DNS/SPF/DKIM/DMARC) o a un relay SMTP sin modificar el código de `nightingale-api`.

- **Servicio en `compose.yaml`:**
  - Imagen `axllent/mailpit`, expuesta solo en loopback (`127.0.0.1:1025:1025` SMTP y `127.0.0.1:8025:8025` Web UI + API REST `/api/v1/messages`).
  - Variables: `MP_DATABASE=/data/mailpit.db` (volumen persistente), `MP_MAX_MESSAGES=1000`, `MP_SMTP_AUTH_ACCEPT_ANY=1`, `MP_SMTP_AUTH_ALLOW_INSECURE=1`.
  - Healthcheck nativo del binario: `["CMD", "/mailpit", "readyz"]` (endpoints HTTP `/livez` y `/readyz` devuelven `200 OK`).
- **Cableado con Authentik (`D45`):**
  - En `authentik-server` y `authentik-worker`: `AUTHENTIK_EMAIL__HOST=mailpit`, `AUTHENTIK_EMAIL__PORT=1025`, `AUTHENTIK_EMAIL__USE_TLS=false`, `AUTHENTIK_EMAIL__USE_SSL=false`, `AUTHENTIK_EMAIL__TIMEOUT=10`, `AUTHENTIK_EMAIL__FROM=no-reply@nightingale.local`.
  - Verificación reproducible en `T02`: `docker compose exec authentik-worker ak test_email admin@example.invalid` e inspección vía `GET http://127.0.0.1:8025/api/v1/messages`.
- **Adaptador `src/core/services/mailer.py`:**
  - Usa exclusivamente biblioteca estándar Python (`smtplib.SMTP`, `smtplib.SMTP_SSL`, `ssl.create_default_context()`, `email.message.EmailMessage`) ejecutado mediante `asyncio.to_thread` para no bloquear el loop ASGI/worker, evitando dependencias nuevas.
  - Soporta modos `plain` (Mailpit local), `starttls` (puerto 587) y `ssl` (puerto 465), con rechazo explícito si se habilitan `STARTTLS` y `SSL` simultáneamente o si fuera de loopback se desactiva TLS sin `SMTP_ALLOW_INSECURE_PLAIN=true` (solo permitido fuera de `production`). La configuración `SMTP_*` incluye `SMTP_ENABLED` (`false` por defecto; exige `SMTP_HOST` cuando se habilita) y requiere `SMTP_USERNAME` y `SMTP_PASSWORD` juntos si se usa autenticación.

### 3.3 Modelo de ejecución del Worker (`nightingale-api`)

- Proceso separado (`uv run python -m src.api.communications.worker` con módulo `src/api/communications/worker.py`) que respeta la distribución de 4 raíces bajo `src/` (`application.py`, `api/`, `core/`, `settings/` en [docs/architecture.md](architecture.md)), vive fuera de `infrastructure/` y reutiliza la composición de settings, pool SQLAlchemy y adaptadores de `src/application.py` sin levantar Uvicorn.
- Despertar híbrido: escucha canal PostgreSQL `LISTEN/NOTIFY` (`nightingale_comm`) emitido por transacciones que encolan trabajos inmediatos + barrido periódico de respaldo (p. ej. cada 15–30 s) para trabajos programados (`scheduled_at <= now()`) y recuperación de leases expirados (`locked_until < now()`).
- Reclamo concurrente seguro: `SELECT ... FOR UPDATE SKIP LOCKED` por lote acotado con `locked_by` y `locked_until` corto.

---

## 4. Catálogo detallado de los 6 flujos cubiertos

### Flujo 1 · Recordatorios de citas y respuesta interactiva (`appointments`, `P05`, `RF-05`, `RF-07`)

1. **Planificación:** al aceptar `CreateAppointment` o `RescheduleAppointment`, y siempre que `Account.reminders_enabled = true` y el destinatario no tenga opt-out, se crean en la misma `transaction(db)` los `communication_jobs` programados según la configuración de la cuenta (ver `CM-O01`).
2. **Invalidación atómica:** al aceptar `RescheduleAppointment`, `CancelAppointment`, `CompleteAppointment` o `MarkAppointmentNoShow`, toda tarea pendiente/programada ligada a versiones anteriores de esa cita pasa atómicamente a `cancelled` dentro de la misma transacción. Si `RescheduleAppointment` crea un nuevo horario, programa los nuevos jobs para la nueva `version`.
3. **Destinatario y menor de edad (`D09`):** si la cita tiene `responsible_contact_id` activo, el destinatario es ese `ContactPerson`; de lo contrario, el `AccountPatient`. El contenido se construye únicamente desde snapshots de `appointments` (`service_name_snapshot`, `professional_name_snapshot`, `location_name_snapshot`, `location_address_snapshot`, `starts_at` formateado en `time_zone_snapshot`) más `Account.display_name`. Si `reminder_include_appointment_link = true` y existe URL base del Hub configurada, se incluye el enlace; si no, se omite limpiamente.
4. **Revalidación pre-envío:** justo antes de llamar a Kapso/SMTP, el worker relee `Appointment` en PostgreSQL y comprueba que sigue en estado válido (`scheduled` o `confirmed` según el tipo de recordatorio) y que `job.appointment_version == appointment.version`. Si cambió, cancela el job sin enviar.
5. **Webhook de respuesta interactiva:** cuando el paciente pulsa un botón en WhatsApp (`Confirmar asistencia` o acción de cambio/cancelación `CM-O03`), el receptor autenticado de Kapso valida firma y dedup, correlaciona el `provider_message_id` o contexto de botón firmado y ejecuta la transición correspondiente invocando el caso de uso de `appointments` con `actor_kind = "patient" | "contact_person"`, conservando la trazabilidad en `appointment_histories` e invalidando recordatorios redundantes posteriores.
6. **Alertas al personal (`RF-07`):** citas que superen el umbral previo sin `confirmed_at` y envíos en estado `failed` o `outcome_unknown` prolongado aparecen proyectados en la consulta de alertas del escritorio.

### Flujo 2 · Entrega explícita de enlaces `PatientBillingGrant` y `PatientDocumentGrant`

1. **Disparo explícito por personal autorizado:** tras emitir un `PatientBillingGrant` (`D28`) o `PatientDocumentGrant` (`D30`), el personal puede solicitar enviarlo por WhatsApp (Kapso) o correo (SMTP) indicando el canal y el destinatario válido (paciente o contacto responsable).
2. **Guardas estrictas de seguridad clínica (`D35`, `D40`):**
   - `PatientDocumentGrant` solo se permite para documentos `prescription` (`REC`) y `diagnostic_order` (`ORD`) en estado `issued`.
   - **Bloqueo duro** para `informed_consent` (`CON`) y `parent_guidance`: el dominio y caso de uso rechazan con `409` / `403` cualquier intento de envío por WhatsApp o correo, y la UI no ofrece el botón.
   - El cuerpo del mensaje contiene **únicamente** nombre de la consulta (`Account.display_name`), saludo neutro, tipo de documento/cargo administrativo y el enlace opaco con su fecha de vigencia — **cero** medicamentos, exámenes, diagnósticos o detalles clínicos.
3. **Secretos efímeros sin persistencia permanente en claro:** los `PatientBillingGrant` (`src/api/billing/application/grant_cases.py`) y `PatientDocumentGrant` (`src/api/clinical_documents/application/patient_cases.py`) almacenan únicamente `token_hash` / `secret_hash` en PostgreSQL (`D28`, `D30`) y jamás permiten recuperar el secreto desde la base tras su emisión. Por ello, los endpoints de envío aceptan **emisión atómica + envío** (invocando `issue_grant` dentro de la misma `transaction(db)`) o `{ grantId, grantSecret }` validado mediante SHA-256 contra el hash persistido. El enlace/secreto efímero almacenado temporalmente en `communication_jobs.template_params_json` para el worker **se purga (`"[REDACTED]"`) de forma inmediata** al alcanzar cualquier estado terminal (`sent`, `failed` o `cancelled`), impidiendo que queden secretos en claro en reposo.

### Flujo 3 · Órdenes de reposición de inventario (`D44` · `IN-O07`)

1. El flujo offline actual de `inventory` (generar texto estructurado para copiar manualmente a WhatsApp e imprimir) permanece **100% intacto**.
2. En modo online con `communications_manage`, sobre una `InventoryRestockOrder` con `InventorySupplier` que tenga `(phone_code, phone)` o `email`, el personal puede ejecutar «Enviar al proveedor» vía Kapso o SMTP.
3. Al encolar o confirmar el envío (según preferencia transaccional), la orden registra la referencia de comunicación y puede transicionar de `draft` a `sent` (`ordered_at` en PostgreSQL) con trazabilidad del estado de entrega al proveedor (`sent`/`delivered`/`failed`).

### Flujo 4 · Notificaciones de plataforma, suscripciones y seguridad de cuenta

1. **Suscripciones (`subscriptions` · `D15`/`D24`):**
   - Confirmación al propietario cuando registra un reporte de pago (`pending_review`).
   - Aviso al aprobar (`approved`) con nuevo periodo o al rechazar (`rejected`) con motivo.
   - Avisos programados de pre-vencimiento (ej. 5 días y 1 día antes de `ends_at`) e inicio del periodo de **gracia de 7 días** (`D24`).
   - Canal principal: **correo electrónico**; WhatsApp opcional si la cuenta configura teléfono de contacto administrativo.
2. **Invitaciones (`AccountInvitation` · `D09`) y seguridad (`DeviceToken`):**
   - Aviso por correo al invitado cuando se crea una `AccountInvitation` (reemplazando el vacío manual de `D09` sin cambiar la identidad OIDC de Authentik).
   - Alerta de seguridad al usuario cuando se emite un nuevo `DeviceToken` (`IssueDeviceToken` o login nativo `D45`) o cuando se revoca un dispositivo/acceso en cuenta.

### Flujo 5 · Seguimientos administrativos neutros (`D43`)

1. **Disparo exclusivamente manual por el personal:** aprovechando `listPatientClinicalFollowUpSuggestions` (`D43`), el profesional o asistente con permiso puede elegir una sugerencia permitida y disparar un recordatorio de seguimiento por WhatsApp/correo.
2. **Etiqueta cerrada obligatoria:** el mensaje únicamente puede usar la cadena cerrada `neutralBookingLabel` definida en `D43` (p. ej. *"Control de seguimiento programado"*), fecha sugerida y datos de contacto del consultorio para agendar; **prohibido** mencionar vacunas, dosis, percentiles, diagnósticos o provisionales dentales.

### Flujo 6 · Gancho preparado para `waitlist` (`P06`)

1. Dado que `waitlist` aún no existe como componente implementado, `communications` define un tipo de trabajo extensible (`waitlist_offer`) y contrato de adaptador interno sin crear tablas de lista de espera ni reglas de prioridad por adelantado (`P06`).
2. Cuando se implemente `waitlist`, emitirá trabajos a `communications` y recibirá el callback de interés del paciente sin adjudicar citas automáticamente.

---

## 5. Diseño de datos propuesto y máquina de estados

*(Propuesta previa a la actualización física formal en `docs/database-schema.md` en `T03`.)*

### 5.1 Columnas aditivas en tablas existentes

- `nightingale.account_patients`: `email text NULL` + `CHECK (email IS NULL OR (email = lower(btrim(email)) AND email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'))`.
- `nightingale.contact_people`: `email text NULL` + mismo `CHECK`.
- `nightingale.account_memberships`:
  - `communications_read_access text NOT NULL DEFAULT 'none'` (`CHECK IN ('none', 'granted')`)
  - `communications_manage_access text NOT NULL DEFAULT 'none'` (`CHECK IN ('none', 'granted')`)
- *(Pendiente de cierre en `CM-O06`)*: campo `notification_email` en `app_users` o `accounts` para destinatarios internos de suscripciones/seguridad sin convertirlo en llave de identidad.

### 5.2 Tablas nuevas propuestas (esquema `nightingale`)

| Tabla | Propósito | Claves e invariantes clave |
|---|---|---|
| `account_communication_settings` | Política de canales por cuenta (`account_id` PK): ventanas de recordatorio (p. ej. `[1440, 120]` min), *quiet hours* (`quiet_start_min`, `quiet_end_min`), fallback a email, idioma de plantilla y `provider_phone_number_id` opcional (NULL = número central Nightingale). | FK a `accounts`, `version` optimista, minutos `0..1439`. |
| `patient_communication_preferences` | Preferencias por `(account_id, patient_id)`: `whatsapp_opt_out`, `email_opt_out`, `preferred_channel` (`'whatsapp' \| 'email' \| 'both'`), `opt_out_reason`, `updated_at`, `version`. | FK compuesta a `account_patients(account_id, patient_id)`. |
| `communication_jobs` | Outbox duradero y fuente de verdad de cada envío: `id` (UUIDv7), `account_id` (nullable solo para avisos globales de plataforma/operador si aplica), `job_kind`, `channel` (`'whatsapp' \| 'email'`), `recipient_kind`, `recipient_address`, `source_entity_type`, `source_entity_id`, `source_entity_version`, `idempotency_key` (única), `template_key`, `template_params_json`, `status`, `scheduled_at`, `attempts_count`, `next_retry_at`, `locked_by`, `locked_until`, `provider_message_id`, `last_error_code`, `last_error_detail`, `delivered_at`, `read_at`, `responded_at`, `cancelled_at`. | Clave `idempotency_key` única evita duplicados internos; `CHECK` de estados válidos; índice parcial para worker `(status, next_retry_at, scheduled_at) WHERE status IN ('scheduled', 'queued', 'retry_pending')`. |
| `communication_attempts` | Registro inmutable append-only de cada intento de entrega (`id`, `job_id`, `attempt_number`, `started_at`, `finished_at`, `outcome`, `provider_status_code`, `provider_message_id`, `error_code`, `error_message`). | Trazabilidad completa sin mutar historia previa de intentos. |
| `communication_webhook_events` | Bandeja de deduplicación y auditoría de webhooks de Kapso (`id`, `provider_event_key` UNIQUE, `event_type`, `provider_message_id`, `signature_valid`, `received_at`, `processed_at`, `processing_status`, `payload_json`). | Garantiza idempotencia *at-most-once* frente a reintentos de Kapso/Meta. |

### 5.3 Máquina de estados de `communication_jobs`

```mermaid
stateDiagram-v2
    [*] --> scheduled: Persistencia en transaction(db)
    [*] --> queued: Envío inmediato en transaction(db)
    scheduled --> queued: scheduled_at alcanzado
    scheduled --> cancelled: Cita cancelada / reprogramada / opt-out
    queued --> processing: Worker toma lock FOR UPDATE SKIP LOCKED
    processing --> sent: Kapso / SMTP confirma aceptación (wamid)
    processing --> retry_pending: Error temporal confirmado no enviado
    processing --> outcome_unknown: Timeout o corte tras emitir HTTP
    processing --> failed: Error permanente (número inválido / plantilla / opt-out)
    processing --> cancelled: Revalidación pre-envío detecta cita obsoleta
    retry_pending --> processing: Backoff vencido
    outcome_unknown --> sent: Conciliación Kapso confirma envío
    outcome_unknown --> retry_pending: Conciliación confirma no enviado
    outcome_unknown --> failed: Excede TTL sin confirmación (alerta manual)
    sent --> delivered: Webhook whatsapp.message.delivered
    sent --> failed: Webhook whatsapp.message.failed
    delivered --> read: Webhook whatsapp.message.read
    sent --> responded: Webhook whatsapp.message.received (botón)
    delivered --> responded: Webhook whatsapp.message.received (botón)
    read --> responded: Webhook whatsapp.message.received (botón)
```

---

## 6. Propuesta de contratos HTTP, Webhooks, Sync y Permisos

*(Nota: la tabla oficial de rutas en `docs/api-v1.md` **no** se edita hasta el `T18` de implementación, para respetar la verificación `1:1` de `scripts/export_contracts.py --check`.)*

### 6.1 Rutas HTTP planificadas

- **Webhooks externos (público autenticado por firma HMAC `X-Webhook-Signature`):**
  - `POST /v1/webhooks/kapso` — Receptor de eventos de Kapso (`whatsapp.message.received`, `sent`, `delivered`, `read`, `failed`), leyendo bytes crudos vía `Depends(read_raw_body)`.
- **Configuración, consultas y alertas por cuenta (`communications_read` / `communications_manage`):**
  - `GET /v1/accounts/{account_id}/communications/settings`
  - `GET /v1/accounts/{account_id}/communications/jobs` (paginado `page`/`shows`, filtros por estado, canal, cita)
  - `GET /v1/accounts/{account_id}/communications/alerts` (citas sin confirmar `RF-07`, entregas fallidas y `outcome_unknown`)
  - `POST /v1/accounts/{account_id}/communications/jobs/{job_id}/retry` (reintento manual explícito de job `failed`/`outcome_unknown` tras revisión)
  - `POST /v1/accounts/{account_id}/communications/grants/billing/send` (emisión atómica + envío, o `{ grantId, grantSecret }` verificado contra `token_hash`)
  - `POST /v1/accounts/{account_id}/communications/grants/documents/send` (emisión atómica + envío, o `{ grantId, grantSecret }` verificado contra `secret_hash`; bloqueo duro de `CON` y `parent_guidance`)
  - `POST /v1/accounts/{account_id}/communications/inventory-orders/{order_id}/send`
  - `POST /v1/accounts/{account_id}/communications/follow-ups/send` (solo `neutralBookingLabel` de `D43`)

### 6.2 Acciones batch (`sync`) y audiencia cerrada

- **Acciones batch planificadas:**
  - `UpdateAccountCommunicationSettings`
  - `SetPatientCommunicationPreferences`
  - `SetMemberCommunicationsPermissions`
  - `RegisterPatient` / `UpdatePatient` / `RegisterContactPerson` / `UpdateContactPerson` ampliados de forma retrocompatible con `email: str | None = None`.
- **Audiencia `sync` cerrada:** `communications` (se proyectan configuración de cuenta, preferencias por paciente y resumen reciente de estado de recordatorios/alertas necesario para el escritorio; jamás se proyectan payloads de terceros ni secretos de webhook).
- **Auditoría (`audit`):** registro de envíos manuales de enlaces/órdenes/seguimientos, cambios de preferencias/configuración, concesión/revocación de permisos y acciones disparadas por respuesta de paciente vía webhook.

---

## 7. Decisiones operativas abiertas (`CM-O01`–`CM-O06`) a cerrar en `T01` / `C01`

Antes de iniciar migraciones o código en Fase 2, `T01` cerrará expresamente con el usuario estas seis decisiones sin asumir valores por defecto:

| ID | Decisión pendiente | Opciones / alcance a definir |
|---|---|---|
| `CM-O01` | **Ventanas de recordatorio y *quiet hours*** | Definir los offsets por defecto (ej. `24 h` y `2 h` antes de la cita) y la ventana de silencio local (ej. no enviar entre `21:00` y `07:00` hora de la cuenta, reprogramando al inicio permitido). |
| `CM-O02` | **Catálogo exacto de plantillas Meta en Kapso** | Nombres técnicos, idioma (`es`) y placeholders de cada plantilla a aprobar en Meta/Kapso (recordatorio cita, enlace billing, enlace documento, orden inventario proveedor, seguimiento neutro `D43`, aviso de suscripción si aplica). |
| `CM-O03` | **Comportamiento del botón «Cambiar / Cancelar» en WhatsApp** | Definir si el segundo botón de la plantilla de cita: (A) registra una solicitud de reprogramación/contacto separada (`P05`) conservando la cita hasta revisión del personal, o (B) permite cancelación directa cuando la política de la cuenta lo habilite. |
| `CM-O04` | **Política de opt-in / opt-out del paciente** | Definir si registrar teléfono/correo en ficha implica consentimiento operativo inicial con opt-out explícito (respuesta «DETENER» o toggle en ficha), o si se requiere confirmación explícita previa antes del primer recordatorio. |
| `CM-O05` | **Presupuesto de reintentos, TTL de `outcome_unknown` y retención** | Número máximo de reintentos automáticos (ej. 3 con espera `1m / 5m / 30m`), tiempo máximo en `outcome_unknown` antes de alertar revisión manual, y ventana de purga/retención de `communication_jobs` y `communication_webhook_events` (ej. 90–180 días). |
| `CM-O06` | **Origen del correo para avisos a propietarios/personal/operadores** | Definir cómo `nightingale-api` conoce el correo de destino para `subscriptions`, `AccountInvitation` y alertas `DeviceToken` sin convertir el email en llave de identidad (`D45`): p. ej. `notification_email` opcional en `app_users` (sincronizable desde `/api/v3/core/users/me/` al autenticar o editable por el usuario) o correo declarado de facturación de la cuenta. |

---

## 8. Referencias oficiales

- **Kapso — WhatsApp Cloud API proxy, plantillas, mensajes y webhooks:** https://docs.kapso.ai
- **Mailpit — Servidor SMTP de pruebas, Docker, variables `MP_*`, API `/api/v1/` y endpoints `/livez`/`/readyz`:** https://mailpit.axllent.org/docs/
- **Authentik — Configuración global de correo SMTP (`AUTHENTIK_EMAIL__*`) y prueba `ak test_email`:** https://docs.goauthentik.io
- **Python `smtplib` / `email.message` (stdlib Python 3.15):** https://docs.python.org/3/library/smtplib.html
- **PostgreSQL 18 — `SELECT ... FOR UPDATE SKIP LOCKED` y `LISTEN`/`NOTIFY`:** https://www.postgresql.org/docs/18/sql-select.html
