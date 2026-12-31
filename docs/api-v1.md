# Contrato de diseño HTTP v1 para escritorio

**Versión de diseño:** 1.3. **Fecha:** 2026-12-30. **Estado:** Implementados los 21 componentes hexagonales en `src/api/` (`243` rutas HTTP, `509` esquemas, `193` acciones por lote, migración `20261230_02 (head)`), con origen, `sourceHead` y huellas reproducibles. `contractVersion=1` y `modelRevision=api-v1.3`. Pendientes fuera de alcance actual: Patient Hub (`D11`), `communications`/workers/WhatsApp/`n8n`, `waitlist` y producción.

Este documento conserva explicación de transporte, permisos y recuperación. [contracts.md](contracts.md) fija propiedad y principios; [database-schema.md](database-schema.md) posee columnas, tipos y restricciones físicas. Los esquemas Pydantic de domain, derivados del BaseModel del proyecto, son la fuente de OpenAPI/JSON Schema exportados por scripts/export_contracts.py. Los generados identifican origen/versión/huella y no se editan a mano. La [guía Rust](rust-api-guide.md) explica su uso y enlaza ejemplos comprobados. Los casos de uso no dependen de FastAPI ni acceden directamente a SQLAlchemy.

## 1. Alcance y autenticación

Solo consultas independientes, un profesional y asistentes. Sin modificación de Rust, Hub, clínicas, comunicaciones, espera, analítica, datos reales o producción. No se exponen CRUD global de usuarios, contraseñas, concesiones Hub, búsqueda/fusión/corrección global de pacientes, verificación de identidad/representación o reapertura/cambio de referencias de citas.

**Aclaración documental del 2026-11-14:** [D11](decisions.md#d11--interfaz-del-hub-y-servidor-en-nightingale-api) acuerda el futuro Hub: interfaz web en su repositorio y todo su servidor en API. Este contrato actual no incluye endpoints públicos de micrositios ni acciones del paciente. Las lecturas públicas actuales de salud, capacidades y configuración OIDC no sirven como contrato de publicación de cuentas, profesionales o servicios. Las rutas internas y operaciones de citas conservan el acceso del personal.

El futuro micrositio tendrá plantillas para médico independiente y clínica/centro, sin cuentas de paciente, inicio de sesión o permisos del personal para leer información destinada a publicación. La gestión privada de una cita usará acceso limitado sin credenciales del personal: consulta permitida, confirmación, cancelación según reglas, solicitud de reprogramación y consulta de resultado. No permitirá crear o reservar citas, explorar disponibilidad para elegir otro horario ni marcar ausencias. Pedir reprogramación conserva estado, horario y confirmación, sin reservar otro intervalo; el personal decide y API aplica el cambio. La presentación pública de clínicas no amplía la gestión interna, las sedes o el escritorio de v1. Mecanismo del enlace, proyecciones y formas HTTP siguen pendientes en [la especificación §5](nightingale-api.md#5-integración-con-patient-hub); no se añaden a este catálogo ni a los artefactos generados.

Keycloak de desarrollo autentica mediante navegador externo, Authorization Code y PKCE S256. El token OIDC solo se acepta en POST /v1/auth/device-tokens; comprobar firma RS256 con JWKS de URL configurada, issuer, audiencia, exp/nbf y azp del cliente público permitido. No aceptar ID token, algoritmos del cliente ni URL de claves del JWT. El proveedor y JWKS se consultan fuera de transacciones; HTTPX asíncrono, caché de claves 5 minutos, recarga única ante kid desconocido; sin clave válida por fallo de red: 503, sin permitir por error. En producción todo externo exige TLS; HTTP se permite solo en el entorno local de desarrollo/prueba y direcciones configuradas.

La pareja OIDC exacta iss/sub identifica al usuario. Primer canje puede crear app_user sin permisos; no crea consulta, pertenencia o profesional. El token API se presenta como Authorization: Bearer ngt_<token_id>.<secret>. tokenId es UUIDv7; secret son 32 bytes aleatorios en base64url sin relleno. Guardar solo SHA-256 de los bytes secretos, comparar de forma segura; nunca devolver huella en respuestas. Token sin expiresAt, ligado a una sola persona y dispositivo. Validar token, dispositivo, usuario, pertenencia, cuenta y autorización por objeto/acción desde estado actual.

Cerrar sesión o desactivar en Keycloak no revoca automáticamente el token API. Revocación efectiva ocurre al commit de API. Recuperar una credencial perdida exige volver a OIDC, crear otro dispositivo y revocar el anterior; no recuperar secretos del servidor. La instalación conserva el token solo en almacenamiento seguro de Rust, fuera de este alcance.

### Actualización `D45` (propuesta `C01` · 2026-12-18): Authentik y login nativo con MFA TOTP

- **Sustitución de Keycloak por Authentik:** el proveedor externo pasa a **Authentik** (`RS256` vía JWKS y `sub_mode: hashed_user_id`, retirando el requisito `"typ": "Bearer"` específico de Keycloak). `POST /v1/auth/device-tokens` y `POST /v1/operator/credentials` se conservan adaptados a JWT `RS256` de Authentik.
- **Login nativo del personal (`POST /v1/auth/login` y `POST /v1/auth/login/mfa`):** `POST /v1/auth/login` recibe `{ identifier, password, deviceName, clientVersion, localSchemaVersion }` (`extra="forbid"`, `password` con `repr=False`) y ejecuta Authentik Flow Executor API antes de abrir transacción SQL:
  - Si autentica directo: crea usuario/dispositivo/token opaco `ngt_...`/auditoría en `transaction(db)` y responde **`201`** con `NativeLoginAuthenticated` (`status: "authenticated"`, `oidcIssuer`, `oidcSubject`, `displayName`, `credential: DeviceTokenIssued`).
  - Si Authentik exige TOTP: guarda estado efímero en `Cache` (`ttl_seconds=300`, uso único, `target_kind="device"`, sin contraseña) y responde **`202`** con `NativeLoginMfaRequired` (`status: "mfa_required"`, `challengeId`, `methods`, `expiresAt`). `POST /v1/auth/login/mfa` (`{ challengeId, code }`) completa el reto y responde **`201`** con `NativeLoginAuthenticated`.
  - Errores uniformes (`src/api/errors.py`): **`401`** `AUTHENTICATION_REQUIRED` (credenciales inválidas, usuario inexistente/deshabilitado o reto MFA expirado/usado), **`403`** `PERMISSION_DENIED` (usuario `inactive` en `app_users`), **`422`** `VALIDATION_ERROR`, **`503`** `DEPENDENCY_UNAVAILABLE` (Authentik no disponible).
- **Login nativo de operadores (`D23`):** `POST /v1/operator/login` y `POST /v1/operator/login/mfa` reutilizan el adaptador Flow Executor con `target_kind="operator"` y devuelven `OperatorLoginResponse` (`OperatorLoginAuthenticated` en `201` con `OperatorTokenIssued`, u `OperatorLoginMfaRequired` en `202`), manteniendo aislamiento estricto frente a personal y cuentas.

### Actualización `D53` (aprobada en `C01` · 2026-12-21): Registro autoservicio vía Authentik Admin API e invitaciones

- **Descubrimiento en `GET /v1/auth/config`:** `AuthConfigResponse` incorpora `registrationSupported: bool`, calculado a partir de la presencia de `authentik_base_url` y `authentik_api_token`, sin exponer credenciales ni URLs internas.
- **Registro nativo (`POST /v1/auth/register`):** recibe `NativeRegisterRequest` (`fullName`, `email`, `username`, `password` marcado `repr=False`, `deviceName`, `clientVersion`, `localSchemaVersion`, `extra="forbid"`). Normaliza `email` y `username` a minúsculas y ejecuta fuera de `transaction(db)` la verificación *case-insensitive* de unicidad y ambigüedad cruzada (`email`/`username` vía `GET /api/v3/core/users/?search=<término>&page_size=100` con paginación y comparación exacta en Python, ya que `?email=` es *case-sensitive* en Authentik `2026.11.0`), el alta con `is_active: true` (`POST /api/v3/core/users/`), el desempate post-creación TOCTOU (`other_pk < pk` → compensación `DELETE` y `409 ALREADY_EXISTS`) y la asignación de contraseña (`POST /api/v3/core/users/{pk}/set_password/`) usando `OIDC_AUTHENTIK_API_TOKEN`. Tras ello, confirma `AppUser`, `Device`, token opaco `ngt_...` y `ControlAudit` en una única `transaction(db)` y responde **`201`** con `NativeLoginAuthenticated`.
- **Compensación y códigos HTTP (`src/api/errors.py`):** ante fallo de `set_password` o del commit PostgreSQL se ejecuta compensación *best-effort* `DELETE /api/v3/core/users/{pk}/` (warning solo con `pk` si falla). Errores: **`409`** `ALREADY_EXISTS` (`username` o `email` duplicado), **`422`** `VALIDATION_ERROR` (entrada, formato estricto de `email`, límites/controles en `deviceName`/`clientVersion` o política de contraseña inválida), **`429`** `CONNECTION_LIMIT` (rate-limit atómico por cliente en `Cache.increment` con cabecera `Retry-After`) y **`503`** `DEPENDENCY_UNAVAILABLE` (Authentik o `OIDC_AUTHENTIK_API_TOKEN` no disponibles). La verificación de correo queda diferida a `D46` y el correo nunca enlaza cuentas existentes automáticamente (`D06`).
- **Nombre de consulta en invitaciones:** `InvitationResponse` añade `accountDisplayName: str | None = None` (retrocompatible) para que los asistentes recién registrados visualicen el nombre de la consulta invitante en `GET /v1/me/invitations` sin modificar recibos de `AcceptInvitation` ni proyecciones de `sync`.

## 2. Reglas de transporte

- JSON público y filtros compuestos en camelCase; atributos Python y nombres SQL en snake_case. Los parámetros de ruta conservan sus nombres internos. Estados, acciones, códigos de error, claims OIDC y valores de protocolos externos conservan su forma exacta. No alterar credenciales ni issuer/subject al validar. Los ejemplos de JSON describen campos públicos, no columnas SQL.
- Prefijo /v1; identificadores UUIDv7 en forma textual canónica. Versiones enteras positivas; expectedVersion=0 solo creación. Nombres de acciones sensibles a mayúsculas.
- Tiempos RFC 3339 con offset explícito y finitos; respuestas de instantes en UTC con Z. Fechas YYYY-MM-DD, zonas IANA reconocidas. No aceptar fecha naive, infinito ni booleano como número. Los extremos de citas tienen segundos/fracción cero y duración entera 1–1440 minutos.
- Campos desconocidos rechazados. Objeto vacío permitido solo en acciones que lo indiquen. Patch: al menos un campo, ausencia conserva valor, nulo solo si el dato admite nulo. No aplicar diccionarios libres al ORM. Cambio sin diferencia devuelve NO_CHANGES y no añade versión funcional.
- Texto presente no vacío tras quitar espacios exteriores; documento conserva prefijos, ceros, mayúsculas internas y puntuación mientras no exista regla nacional aprobada. No verificar titularidad por texto.
- Teléfono con pareja phoneCode/phone ambos presentes o ambos nulos. pycountry valida país ISO asignado; phonenumbers normaliza estructura internacional y longitud posible, preserva ceros significativos; no prueba existencia/propiedad. Código ISO no deriva de prefijo telefónico.
- Lote 1–100 operaciones, cuerpo máximo 1 MiB y cada operación 64 KiB UTF-8. Superar límites rechaza antes de efectos. Lista normal 100/máximo 500; páginas de cambios 100/máximo 500 grupos completos. Página de snapshot 100/máximo 500 elementos; un grupo no se corta aunque contenga varias entidades.
- Correlación UUIDv7 generada en servidor y devuelta en cabecera X-Correlation-ID y errores; no equivale a autorización. Respuestas personales/credenciales: Cache-Control: no-store. No secretos en URL, logs, errores ni métricas.
- Listados y elementos del snapshot: page entero desde 1 (por defecto 1), shows entero de 1 a 500 (por defecto 100); OFFSET=(page-1)*shows y LIMIT=shows en DAO. Respuesta PaginatedResponse con items y total autorizado, sin cursor, firma ni configuración de páginas. Filtros y autorización se aplican antes del conteo y de la paginación. Una página posterior al final devuelve items vacío y el total. Parámetros desconocidos o inconsistentes: 422.
- La posición de avance incremental de sync conserva su contrato de alcance, ventana, época de acceso y recuperación. No es un cursor de página ni se sustituye por OFFSET. El soporte de cursores de listados no se reutiliza para implementarla.
- Listados con orden estable y estado por defecto sin filtrar para no ocultar inactivos/borradores; q opcional, búsqueda literal limitada a cuenta (no directorio global). Rango de instantes [from,until), from < until. Fechas de vigencia mantienen la convención del esquema.
- Solo API. Esta guía indica cómo consumirá Rust el contrato, no acredita integración del escritorio.

## 3. Catálogo de rutas

A equivale exactamente a /v1/accounts/{account_id}. Parámetros de ruta y filtro no conceden acceso. Salvo rutas públicas y emisión OIDC, todas requieren token de dispositivo. Las rutas bajo A requieren además dispositivo registrado activo en la cuenta, salvo GET A/access, RegisterAccountDevice y las excepciones administrativas limitadas de reactivación/restauración. Sin registro se permite descubrir las cuentas en GET /v1/accounts y registrar la instalación; nunca descargar pacientes. Rotación propia exige el dispositivo del token actual; revocación global propia puede dirigirse a otro dispositivo propio.

| Método | Ruta | Acceso | Modelo de respuesta | Entrada / comportamiento |
|---|---|---|---|---|
| GET | `/health/live` | público | LiveResponse | vida del proceso |
| GET | `/health/ready` | público | ReadyResponse | 200 preparado; 503 con dependencia esencial no lista, sin detalles de conexión |
| GET | `/v1/capabilities` | público | CapabilitiesResponse | versión 1, acciones y límites; sin información de cuentas |
| GET | `/v1/auth/config` | público | AuthConfigResponse | issuer, publicClientId, audience, authenticationMode, mfaSupported y registrationSupported; nunca secreto |
| POST | `/v1/auth/login` | credenciales | NativeLoginAuthenticated / NativeLoginMfaRequired | NativeLoginRequest; 201 directo o 202 reto MFA TOTP via Flow Executor de Authentik; nunca guarda contraseña |
| POST | `/v1/auth/login/mfa` | reto MFA | NativeLoginAuthenticated | NativeMfaRequest; 201; uso único y TTL acotado en cache (`target_kind="device"`) |
| POST | `/v1/auth/register` | público | NativeLoginAuthenticated | NativeRegisterRequest; 201; alta en Authentik vía Admin API (RBAC mínimo), 409 ALREADY_EXISTS, 422, 429, 503; nunca guarda contraseña |
| POST | `/v1/auth/device-tokens` | OIDC | DeviceTokenIssued | DeviceRegistrationRequest; 201; solo acepta access token OIDC destinado a API |
| GET | `/v1/me` | token | MeResponse | identidad propia y resumen de cuentas; no registra permisos |
| GET | `/v1/me/devices` | token | PaginatedResponse<DeviceResponse> | dispositivos del mismo usuario, incluidos revocados |
| POST | `/v1/me/devices/{device_id}/rotate-token` | token propio | DeviceTokenIssued | TokenRotationRequest; 201; exige que el token presentado pertenezca al dispositivo indicado |
| POST | `/v1/me/devices/{device_id}/revoke` | token propio | sin cuerpo | 204; el usuario puede revocar cualquiera de sus dispositivos; preserva referencias |
| GET | `/v1/me/invitations` | token | PaginatedResponse<InvitationResponse> | solo invitaciones dirigidas al usuario; filtro status |
| POST | `/v1/me/invitations/{invitation_id}/accept` | token destinatario | InvitationAcceptanceResult | InvitationAcceptRequest; 200; idempotencia con operationId |
| POST | `/v1/me/invitations/redeem` | token autenticado | InvitationAcceptanceResult | InvitationRedeemRequest; 200; canje único de código `ngi_*` con hash SHA-256, asientos (`D21`) e idempotencia (`D64`) |
| GET | `/v1/accounts` | token | PaginatedResponse<AccountSummary> | cuentas del usuario, incluidas inactivas para administrar su reactivación |
| POST | `/v1/accounts` | token | AccountResponse | CreatePracticeRequest; 201; crea la consulta independiente del usuario autenticado (409 si ya posee una) |
| GET | `A` | miembro activo | AccountResponse | propietario conserva acceso administrativo mínimo para reactivar cuenta inactiva |
| GET | `A/access` | miembro | AccessResponse | rol, acciones efectivas, estado y permissionEpoch; funciona antes de registrar instalación en la cuenta |
| GET | `A/members` | propietario | PaginatedResponse<MemberResponse> | userId, displayName, rol derivado y estado; sin claims OIDC |
| GET | `A/members/{user_id}/permissions` | propietario | MemberPermissionsResponse | permisos consolidados (clínica, documentos clínicos, inventario, facturación) y versión de pertenencia (`D63`) |
| GET | `A/members/{user_id}/clinical-permissions` | propietario | MemberClinicalPermissionsResponse | niveles clínicos configurados y versión de pertenencia |
| GET | `A/members/{user_id}/inventory-permissions` | propietario | MemberInventoryPermissionsResponse | permisos de inventario configurados y versión de pertenencia |
| GET | `A/invitations` | propietario | PaginatedResponse<InvitationResponse> | filtro status; destinatario por userId o código canjeable (inviteeUserId nulo hasta el canje); sin email |
| POST | `A/invitations/code` | propietario | InvitationCodeIssuedResponse | InvitationCodeCreateRequest; 201 (200 en reintento idempotente sin código); código opaco `ngi_*` de un solo uso (expira en 72 h, solo hash persistido; `D64`) |
| GET | `A/devices` | propietario | PaginatedResponse<AccountDeviceResponse> | solo autorizaciones de la cuenta, sin otras cuentas ni tokens |
| GET | `A/audit-events` | propietario | PaginatedResponse<AuditEventResponse> | from, until, action, objectType, objectId; orden (occurredAt,id) |
| GET | `A/professionals` | miembro | PaginatedResponse<ProfessionalResponse> | profesional visible de la consulta; filtro status |
| GET | `/v1/me/professional` | profesional propio | ProfessionalResponse | 404 si no existe perfil propio |
| GET | `/v1/me/services` | profesional propio | PaginatedResponse<ServiceResponse> | catálogo propio, ofrecido o no; q y status |
| GET | `A/services` | miembro | PaginatedResponse<ServiceOfferResponse> | ofertas visibles; professionalId, status y q; no catálogo privado completo |
| GET | `A/patients` | miembro | PaginatedResponse<PatientProfileResponse> | q, status, completionStatus; búsqueda por nombre o documento registrado de sus fichas |
| GET | `A/patients/{patient_id}` | miembro | PatientProfileResponse | solo ficha de esta cuenta |
| GET | `A/patients/{patient_id}/identifiers` | miembro | PaginatedResponse<PatientIdentifierResponse> | documentos de identidad vinculada a esa ficha; sin búsqueda global ni verificador de otra cuenta |
| GET | `A/patients/{patient_id}/encounters` | atenciones `read`/`read_write` | PaginatedResponse<PatientEncounterResponse> | filtros recordStatus/from/until; orden occurredAt,id |
| GET | `A/patients/{patient_id}/encounters/{encounter_id}` | atenciones `read`/`read_write` | PatientEncounterResponse | solo esa cuenta/ficha |
| GET | `A/patients/{patient_id}/encounters/{encounter_id}/history` | atenciones `read`/`read_write` | PaginatedResponse<PatientEncounterHistoryResponse> | versión ascendente, afterVersion |
| GET | `A/patients/{patient_id}/encounter-diagnoses` | atenciones `read`/`read_write` | PaginatedResponse<EncounterDiagnosisResponse> | filtros encounterId/recordStatus; oculta confidenciales LOPNNA a asistentes |
| GET | `A/patients/{patient_id}/encounter-diagnoses/{diagnosis_id}` | atenciones `read`/`read_write` | EncounterDiagnosisResponse | diagnóstico de atención con código CIE-10 opcional |
| GET | `A/patients/{patient_id}/encounter-diagnoses/{diagnosis_id}/history` | atenciones `read`/`read_write` | PaginatedResponse<EncounterDiagnosisHistoryResponse> | versión ascendente, afterVersion |
| GET | `A/patients/{patient_id}/encounter-addenda` | atenciones `read`/`read_write` | PaginatedResponse<ClinicalEncounterAddendumResponse> | filtro `encounterId`; oculta confidenciales LOPNNA a asistentes (`D62`) |
| GET | `A/patients/{patient_id}/encounter-addenda/{addendum_id}` | atenciones `read`/`read_write` | ClinicalEncounterAddendumResponse | adenda inmutable append-only de consulta cerrada (`D62`) |
| GET | `A/exports/patients.csv` | propietario | `text/csv` (streaming) | exportación portable CSV sanitizada anti-inyección de fórmulas; auditada |
| GET | `A/exports/patients/{patient_id}` | propietario | PatientClinicalExportResponse | exportación JSON tipada de ficha administrativa y clínica vigente (adjuntos aparte); auditada |
| GET | `A/patients/{patient_id}/general-physical-exams` | atenciones `read`/`read_write` | PaginatedResponse<GeneralPhysicalExamResponse> | examen físico de adulto (8 sistemas); lectura histórica preservada (`D31`) |
| GET | `A/patients/{patient_id}/general-physical-exams/{exam_id}` | atenciones `read`/`read_write` | GeneralPhysicalExamResponse | detalle de examen físico de adulto |
| GET | `A/patients/{patient_id}/general-physical-exams/{exam_id}/history` | atenciones `read`/`read_write` | PaginatedResponse<GeneralPhysicalExamHistoryResponse> | versión ascendente, afterVersion |
| GET | `A/clinical/icd10` | condiciones o atenciones `read`/`read_write` | PaginatedResponse<Icd10EntryResponse> | búsqueda en catálogo estático CIE-10 ambulatorio español (3–4 caracteres) |
| GET | `A/patients/{patient_id}/last-visit` | atenciones `read`/`read_write` | LastVisitResponse | última atención válida de cuenta/paciente |
| GET | `A/patients/{patient_id}/declared-medications` | medicación declarada `read`/`read_write` | PaginatedResponse<DeclaredMedicationResponse> | recordStatus, reviewStatus, sourceType; cuenta/ficha autorizadas |
| GET | `A/patients/{patient_id}/declared-medications/{medication_id}` | medicación declarada `read`/`read_write` | DeclaredMedicationResponse | solo esa cuenta/ficha |
| GET | `A/patients/{patient_id}/declared-medications/{medication_id}/history` | medicación declarada `read`/`read_write` | PaginatedResponse<DeclaredMedicationHistoryResponse> | afterVersion, versión ascendente |
| GET | `A/patients/{patient_id}/notes` | notas `read`/`read_write` | PaginatedResponse<PatientNoteResponse> | recordStatus/encounterId; orden createdAt,id |
| GET | `A/patients/{patient_id}/notes/{note_id}` | notas `read`/`read_write` | PatientNoteResponse | solo esa cuenta/ficha |
| GET | `A/patients/{patient_id}/notes/{note_id}/history` | notas `read`/`read_write` | PaginatedResponse<PatientNoteHistoryResponse> | versión ascendente, afterVersion |
| GET | `A/patients/{patient_id}/measurements` | mediciones `read`/`read_write` | PaginatedResponse<PatientMeasurementResponse> | kind/recordStatus/from/until; orden measuredAt,id |
| GET | `A/patients/{patient_id}/measurements/summary` | mediciones `read`/`read_write` | MeasurementSummaryResponse | última toma válida por tipo |
| GET | `A/patients/{patient_id}/measurements/{measurement_id}` | mediciones `read`/`read_write` | PatientMeasurementResponse | incluye edad derivada y versión de ficha |
| GET | `A/patients/{patient_id}/measurements/{measurement_id}/history` | mediciones `read`/`read_write` | PaginatedResponse<PatientMeasurementHistoryResponse> | versión ascendente, afterVersion |
| GET | `A/patients/{patient_id}/immunizations` | vacunas `read`/`read_write` | PaginatedResponse<PatientImmunizationResponse> | recordKind/recordStatus; orden occurrenceDate,id |
| GET | `A/patients/{patient_id}/immunizations/{immunization_id}` | vacunas `read`/`read_write` | PatientImmunizationResponse | fuente, precisión y detalles opcionales |
| GET | `A/patients/{patient_id}/immunizations/{immunization_id}/history` | vacunas `read`/`read_write` | PaginatedResponse<PatientImmunizationHistoryResponse> | versión ascendente, afterVersion |
| GET | `A/patients/{patient_id}/antecedents` | antecedentes `read`/`read_write` | PaginatedResponse<PatientAntecedentResponse> | category/recordStatus; orden createdAt,id |
| GET | `A/patients/{patient_id}/antecedents/{antecedent_id}` | antecedentes `read`/`read_write` | PatientAntecedentResponse | relato, fuente, fecha y persona relacionada |
| GET | `A/patients/{patient_id}/antecedents/{antecedent_id}/history` | antecedentes `read`/`read_write` | PaginatedResponse<PatientAntecedentHistoryResponse> | versión ascendente, afterVersion |
| GET | `A/patients/{patient_id}/clinical-history` | secciones legibles | PaginatedResponse<ClinicalHistoryEntry> | Referencias sin contenido; filtros por fuente antes de total/página |
| GET | `A/patients/{patient_id}/clinical-profile` | perfil `read`/`read_write` | ClinicalProfileResponse | versión 0 sin fila, sin escritura |
| GET | `A/patients/{patient_id}/clinical-profile/history` | perfil `read`/`read_write` | PaginatedResponse<ClinicalProfileHistoryResponse> | versión ascendente, afterVersion opcional |
| GET | `A/patients/{patient_id}/birth-date-changes` | miembro | PaginatedResponse<PatientBirthDateChangeResponse> | solo cambios desde esta entrega |
| GET | `A/patients/{patient_id}/conditions` | condiciones `read`/`read_write` | PaginatedResponse<PatientConditionResponse> | filtros y orden id |
| GET | `A/patients/{patient_id}/conditions/{condition_id}` | condiciones `read`/`read_write` | PatientConditionResponse | solo esa cuenta/ficha |
| GET | `A/patients/{patient_id}/conditions/{condition_id}/history` | condiciones `read`/`read_write` | PaginatedResponse<PatientConditionHistoryResponse> | versión ascendente |
| GET | `A/patients/{patient_id}/clinical-sections/conditions` | condiciones `read`/`read_write` | ClinicalSectionReviewResponse | revisión actual |
| GET | `A/patients/{patient_id}/clinical-sections/conditions/history` | condiciones `read`/`read_write` | PaginatedResponse<ClinicalSectionReviewHistoryResponse> | versión ascendente |
| GET | `A/patients/{patient_id}/allergy-intolerances` | alergias `read`/`read_write` | PaginatedResponse<PatientAllergyIntoleranceResponse> | filtros y orden id |
| GET | `A/patients/{patient_id}/allergy-intolerances/{allergy_id}` | alergias `read`/`read_write` | PatientAllergyIntoleranceResponse | solo esa cuenta/ficha |
| GET | `A/patients/{patient_id}/allergy-intolerances/{allergy_id}/history` | alergias `read`/`read_write` | PaginatedResponse<PatientAllergyIntoleranceHistoryResponse> | versión ascendente |
| GET | `A/patients/{patient_id}/clinical-sections/allergies` | alergias `read`/`read_write` | ClinicalSectionReviewResponse | revisión actual |
| GET | `A/patients/{patient_id}/clinical-sections/allergies/history` | alergias `read`/`read_write` | PaginatedResponse<ClinicalSectionReviewHistoryResponse> | versión ascendente |
| GET | `A/patients/{patient_id}/contacts` | miembro | PaginatedResponse<PatientContactResponse> | vínculos de esta ficha; status |
| GET | `A/contacts` | miembro | PaginatedResponse<ContactResponse> | q y status; sin buscar contactos globales |
| GET | `A/contacts/{contact_id}` | miembro | ContactResponse | contacto de la misma cuenta |
| GET | `A/contacts/{contact_id}/patients` | miembro | PaginatedResponse<PatientContactResponse> | vínculos y resumen mínimo de fichas de esta cuenta; status |
| GET | `A/schedule/rules` | miembro | PaginatedResponse<ScheduleRuleResponse> | professionalId, isoWeekday, status, fromDate, untilDate |
| GET | `A/schedule/rules/{rule_id}` | miembro | ScheduleRuleResponse | solo regla visible |
| GET | `A/schedule/exceptions` | miembro | PaginatedResponse<ScheduleExceptionResponse> | professionalId, status y rango local de fechas |
| GET | `A/schedule/exceptions/{exception_id}` | miembro | ScheduleExceptionResponse | solo excepción visible |
| GET | `A/schedule/blocks` | miembro | PaginatedResponse<ScheduleBlockResponse> | professionalId, status y rango UTC; bloqueo global ajeno a gestión se proyecta solo como intervalo |
| GET | `A/schedule/blocks/{block_id}` | miembro | ScheduleBlockResponse | sin motivo global para asistente; 404 si no corresponde al ámbito |
| GET | `A/availability` | miembro | AvailabilityResponse | professionalId, serviceId, from, until y durationMinutes opcional; máximo 31 días |
| GET | `A/appointments` | miembro | PaginatedResponse<AppointmentResponse> | from y until requeridos; professionalId, serviceId, patientId, status, arrivalStatus opcionales; máximo 366 días |
| GET | `A/appointments/{appointment_id}` | miembro | AppointmentResponse | permite consulta histórica fuera de ventana descargada |
| GET | `A/appointments/{appointment_id}/history` | miembro | PaginatedResponse<AppointmentHistoryResponse> | orden version ascendente; afterVersion opcional; page/shows |
| POST | `A/sync/operations` | miembro | OperationBatchResult | OperationBatch; 200 con resultado por operación; excepciones de registro/reactivación definidas abajo |
| GET | `A/sync/operations/{operation_id}` | actor original | OperationResult | mismo usuario, cuenta y permiso vigente sobre resultado; nuevo dispositivo propio autorizado puede recuperarlo |
| GET | `A/sync/changes` | miembro | ChangePage | posición incremental obligatoria desde snapshot o última descarga; cursor de sync, nunca OFFSET |
| POST | `A/sync/snapshots` | miembro | SnapshotResponse | SnapshotRequest; 201; materialización síncrona, sin trabajo en memoria pendiente |
| GET | `A/sync/snapshots/{snapshot_id}` | creador | SnapshotResponse | misma cuenta, usuario, dispositivo, ventana y época; 410 vencido o alcance cambiado |
| GET | `A/sync/snapshots/{snapshot_id}/items` | creador | SnapshotPage | page/shows; orden materializado estable; items/total autorizado |
| DELETE | `A/sync/snapshots/{snapshot_id}` | creador | sin cuerpo | 204; libera derivado temporal; no borra negocio ni recibos |
| GET | `A/sync/events` | miembro | text/event-stream | SSE de avisos; Last-Event-ID es una pista, nunca cursor aplicado |

GET /openapi.json, GET /docs y GET /redoc se habilitan solo en desarrollo/prueba. Producción no registra esas rutas. La ruta de bienvenida se conserva fuera del contrato público generado, sin acciones de negocio.

| GET | `A/patients/{patient_id}/declared-medications` | medicación declarada read | PaginatedResponse<DeclaredMedicationResponse> | filtros reviewStatus, sourceType, recordStatus; orden (createdAt,id) |
| GET | `A/patients/{patient_id}/declared-medications/{medication_id}` | medicación declarada read | DeclaredMedicationResponse | detalle; objeto ajeno = ausencia |
| GET | `A/patients/{patient_id}/declared-medications/{medication_id}/history` | medicación declarada read | PaginatedResponse<DeclaredMedicationHistoryResponse> | versiones con acción/actor/operación |
| GET | `A/patients/{patient_id}/care-plans` | planes read | PaginatedResponse<CarePlanResponse> | filtros planStatus, recordStatus |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}` | planes read | CarePlanResponse | detalle del plan |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/history` | planes read | PaginatedResponse<CarePlanHistoryResponse> | historia del plan |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/goals` | planes read | PaginatedResponse<CarePlanGoalResponse> | objetivos del plan |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/goals/{goal_id}` | planes read | CarePlanGoalResponse | detalle del objetivo |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/goals/{goal_id}/history` | planes read | PaginatedResponse<CarePlanGoalHistoryResponse> | historia del objetivo |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/actions` | planes read | PaginatedResponse<CarePlanActionResponse> | acciones del plan |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/actions/{action_id}` | planes read | CarePlanActionResponse | detalle de la acción |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/actions/{action_id}/history` | planes read | PaginatedResponse<CarePlanActionHistoryResponse> | historia de la acción |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/reviews` | planes read | PaginatedResponse<CarePlanReviewResponse> | revisiones del plan |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/reviews/{review_id}` | planes read | CarePlanReviewResponse | detalle de la revisión |
| GET | `A/patients/{patient_id}/care-plans/{plan_id}/reviews/{review_id}/history` | planes read | PaginatedResponse<CarePlanReviewHistoryResponse> | historia de la revisión |
| GET | `A/patients/{patient_id}/diagnostic-reports` | informes read | PaginatedResponse<DiagnosticReportResponse> | filtros reportKind, reportStatus, recordStatus, rango sampleDate |
| GET | `A/patients/{patient_id}/diagnostic-reports/{report_id}` | informes read | DiagnosticReportResponse | detalle del informe |
| GET | `A/patients/{patient_id}/diagnostic-reports/{report_id}/history` | informes read | PaginatedResponse<DiagnosticReportHistoryResponse> | historia del informe |
| GET | `A/patients/{patient_id}/diagnostic-reports/{report_id}/results` | informes read | PaginatedResponse<DiagnosticReportResultResponse> | resultados vigentes |
| POST | `A/patients/{patient_id}/report-attachments` | informes read_write | ReportAttachmentResponse | subida binaria multipart (hasta 15 MiB de archivo, techo HTTP multipart 16 MiB, D66) fuera de `transaction(db)`, idempotente por `attachmentId` + `sha256`, con compensación `report_storage.delete()` ante fallo DB y propagación a `change_log` |
| GET | `A/patients/{patient_id}/report-attachments/{attachment_id}` | informes read | ReportAttachmentResponse | metadatos sin URL ni storageKey |
| GET | `A/patients/{patient_id}/report-attachments/{attachment_id}/content` | informes read | bytes | descarga reautorizada; bytes fuera de sync |
| GET | `A/specialty-templates` | especialidad read | PaginatedResponse<SpecialtyTemplateResponse> | plantillas de la cuenta |
| GET | `A/specialty-templates/{template_id}` | especialidad read | SpecialtyTemplateResponse | plantilla con campos de su versión |
| GET | `A/specialty-templates/{template_id}/history` | especialidad read | PaginatedResponse<SpecialtyTemplateHistoryResponse> | versiones de la plantilla |
| GET | `A/patients/{patient_id}/specialty-records` | especialidad read | PaginatedResponse<SpecialtyRecordResponse> | registros con versión de plantilla |
| GET | `A/patients/{patient_id}/specialty-records/{record_id}` | especialidad read | SpecialtyRecordResponse | detalle del registro |
| GET | `A/patients/{patient_id}/specialty-records/{record_id}/history` | especialidad read | PaginatedResponse<SpecialtyRecordHistoryResponse> | historia del registro |
| GET | `A/patients/{patient_id}/dental-findings` | especialidad read | PaginatedResponse<DentalFindingResponse> | filtros toothFdi, findingKind, findingStatus; orden (toothFdi,surface,id) |
| GET | `A/patients/{patient_id}/dental-findings/{finding_id}` | especialidad read | DentalFindingResponse | detalle del hallazgo |
| GET | `A/patients/{patient_id}/dental-findings/{finding_id}/history` | especialidad read | PaginatedResponse<DentalFindingHistoryResponse> | historia del hallazgo |
| GET | `A/patients/{patient_id}/dental-findings/{finding_id}/treatments` | especialidad read | PaginatedResponse<DentalTreatmentResponse> | actuaciones del hallazgo |
| GET | `A/patients/{patient_id}/dental-treatments/{treatment_id}` | especialidad read | DentalTreatmentResponse | detalle de la actuación |
| GET | `A/patients/{patient_id}/dental-treatments/{treatment_id}/history` | especialidad read | PaginatedResponse<DentalTreatmentHistoryResponse> | historia de la actuación |
| GET | `A/patients/{patient_id}/analytics/series` | mediciones read | SeriesResponse | solo válidos, orden por fecha del hecho; page/shows y total |
| GET | `A/patients/{patient_id}/analytics/growth` | mediciones read | GrowthResponse | z LMS o limitExplanation; sin diagnóstico |
| GET | `A/clinical-documents` | clinical_documents read | PaginatedResponse<ClinicalDocumentResponse> | listado paginado con filtros opcionales; sin bytes PDF ni hashes QR |
| GET | `A/clinical-documents/{document_id}` | clinical_documents read | ClinicalDocumentResponse | detalle completo con ítems, instantáneas y metadatos de artefactos |
| GET | `A/clinical-documents/{document_id}/history` | clinical_documents read | PaginatedResponse<ClinicalDocumentHistoryResponse> | bitácora append-only por transición |
| GET | `A/clinical-documents/{document_id}/artifacts/{copy_kind}/download` | clinical_documents read | application/pdf | descarga privada autorizada; genera bajo demanda si pendiente |
| POST | `A/clinical-documents/{document_id}/artifacts/{copy_kind}/retry` | clinical_documents read | ClinicalDocumentArtifactResponse | reintenta render/almacenamiento sin reemitir documento |
| POST | `A/clinical-documents/{document_id}/grants` | clinical_documents read | DocumentGrantIssuedResponse | emite concesión limitada al paciente (secreto una sola vez) |
| GET | `A/clinical-documents/{document_id}/grants` | clinical_documents read | PaginatedResponse<DocumentGrantResponse> | listado de concesiones del documento |
| POST | `A/clinical-documents/grants/{grant_id}/revoke` | clinical_documents read | DocumentGrantResponse | revoca inmediatamente la concesión del paciente |
| GET | `/v1/patient/clinical-documents` | enlace de concesión | PaginatedResponse<PatientClinicalDocumentView> | lectura del paciente sin borradores; hereda sustituto si aplica |
| GET | `/v1/patient/clinical-documents/{document_id}` | enlace de concesión | PatientClinicalDocumentView | detalle seguro para paciente |
| GET | `/v1/patient/clinical-documents/{document_id}/artifacts/{copy_kind}/download` | enlace de concesión | application/pdf | descarga PDF para paciente (copia `patient` u orden; bloquea `pharmacy`) |
| GET | `/v1/public/clinical-documents/verify/{token}` | público QR | QrVerificationResponse | proyección mínima anti-enumeración (404 uniforme ante inválido/borrador) |
| GET | `A/inventory/summary` | inventory_read | InventorySummaryResponse | resumen operativo (agotados, bajo mínimo, por vencer a 30 días, vencidos y activos) |
| GET | `A/inventory/locations` | inventory_read | PaginatedResponse<InventoryLocationResponse> | filtros q, status; orden name,id |
| GET | `A/inventory/suppliers` | inventory_read | PaginatedResponse<InventorySupplierResponse> | filtros q, status; orden name,id |
| GET | `A/inventory/items` | inventory_read | PaginatedResponse<InventoryItemResponse> | filtros q, category, itemKind, locationId, supplierId, stockStatus, status |
| GET | `A/inventory/items/{item_id}` | inventory_read | InventoryItemResponse | incluye lotes FEFO ordenados para expirable_consumable |
| GET | `A/inventory/items/{item_id}/movements` | inventory_read | PaginatedResponse<InventoryMovementResponse> | Kardex cronológico descendente; filtro movementKind |
| GET | `A/inventory/templates` | inventory_read | PaginatedResponse<InventoryTemplateItem> | catálogo estático filtrable por profile (general/pediatrics/dentistry) |
| GET | `A/inventory/batches/expiring` | inventory_read | PaginatedResponse<ExpiringBatchResponse> | radar FEFO por band (expired/expiring_30d/expiring_60d/expiring_90d) |
| GET | `A/inventory/restock-suggestions` | inventory_read | PaginatedResponse<RestockSuggestionResponse> | artículos activos con currentQty <= minStock filtrables por supplierId |
| GET | `A/inventory/restock-orders` | inventory_read | PaginatedResponse<RestockOrderResponse> | filtros status, supplierId |
| GET | `A/inventory/restock-orders/{order_id}` | inventory_read | RestockOrderResponse | detalle de orden y líneas |
| GET | `A/ai-credits/balance` | miembro | AiCreditsBalanceResponse | saldo prepago micro-USD (`balanceMicroUsd`, `reservedMicroUsd`, `availableMicroUsd`, totales); reconcilia reservas vencidas |
| GET | `A/ai-credits/ledger` | miembro | PaginatedResponse<AiCreditLedgerEntryView> | filtros `entryKind`, `status`; transparencia USD/VES y consumos sin exponer slugs, costos internos ni margen |
| GET | `A/ai-credits/quote` | propietario | AiCreditsQuoteResponse | cotización USD (1:1) o VES (`bcvRateVes`, `bcvRateEur?`, `fxSpreadBps` +20%, `effectiveRateVes`, `amountUsd`, `amountVes`, `amountEur?`) |
| POST | `A/ai-credits/topup-reports` | propietario | AiCreditTopupReportResponse | congela snapshot de tasa BCV/spread; idempotente por `operationId` (`201`, también `201` en reintento idempotente) |
| GET | `A/ai-credits/topup-reports` | propietario | PaginatedResponse<AiCreditTopupReportResponse> | listado paginado de reportes de recarga (`status`) |
| GET | `A/ai-credits/topup-reports/{report_id}` | propietario | AiCreditTopupReportResponse | detalle de reporte de recarga de la cuenta |
| POST | `A/ai-credits/topup-reports/{report_id}/evidence` | propietario | AiCreditTopupEvidenceView | evidencia multipart JPG/PNG/PDF (`≤5 MiB` archivo / `6 MiB` cuerpo HTTP, `Cache-Control: no-store`, `nosniff`, fuera de `transaction(db)`) |
| GET | `A/ai-credits/topup-reports/{report_id}/evidence` | propietario | bytes | descarga privada reautorizada (`no-store`, `nosniff`) |
| POST | `A/ai-credits/completions` | miembro | AiCompletionResponse | proxy stateless OpenRouter ZDR (`providerPreference` + `taskKind`, sin slugs del cliente ni cuotas por rol `AI-O07`, `no-store`, cero PII en logs/BD) |
| GET | `/v1/operator/ai-credits/topup-reports` | operador `review` | PaginatedResponse<OperatorAiCreditTopupReportView> | cola de recargas de créditos IA (`status`, `accountId`) |
| GET | `/v1/operator/ai-credits/topup-reports/{report_id}` | operador `review` | OperatorAiCreditTopupReportView | detalle operativo del reporte de recarga IA |
| GET | `/v1/operator/ai-credits/topup-reports/{report_id}/evidence` | operador `review` | bytes | descarga privada de captura para revisión (`no-store`, `nosniff`) |
| POST | `/v1/operator/ai-credits/topup-reports/{report_id}/approval` | operador `review` | AiCreditTopupApprovalResult | aprueba y acredita micro-USD de forma atómica e idempotente (`operationId`) |
| POST | `/v1/operator/ai-credits/topup-reports/{report_id}/rejection` | operador `review` | AiCreditTopupRejectionResult | rechaza reporte pendiente de forma idempotente |
| GET | `/v1/operator/ai-credits/summary` | operador `metrics` | OperatorAiCreditsSummaryResponse | conciliación financiera (`totalCollectedUsd/Ves`, spread BCV, costo OpenRouter, margen neto, `uncollected`, pasivo y desglose por `model_slug`) |
| GET | `/v1/operator/ai-credits/accounts/{account_id}/ledger` | operador `metrics` | PaginatedResponse<OperatorAiCreditLedgerEntryView> | auditoría de asientos por cuenta (`model_slug`, `openrouterGenerationId`, costo proveedor, margen y `uncollected`) |

## 4. Modelos públicos

### 4.1 Acceso y controles

| Modelo | Campos permitidos / forma |
|---|---|
| DeviceRegistrationRequest | deviceName, clientVersion, localSchemaVersion; no userId/deviceId/rol elegidos por el cliente. |
| TokenRotationRequest | Objeto vacío. Nuevo secreto una vez; anterior revocado en la misma transacción. |
| DeviceTokenIssued | tokenType=Bearer, accessToken, tokenId, deviceId, userId, issuedAt; sin fecha de vencimiento. Nunca se guarda accessToken en recibos o auditoría. |
| InvitationAcceptRequest | operationId; identidad destinataria procede de token. |
| InvitationCodeCreateRequest | invitationId (`UUID7`); el propietario genera un código opaco `ngi_*` de un solo uso (expira en 72 h, solo se persiste `redeem_token_hash`). |
| InvitationCodeIssuedResponse | invitation (`InvitationResponse`), `redeemCode` (`str | None`, visible solo una vez; `null` en reintento idempotente con HTTP 200), `duplicate` (`bool`). |
| InvitationRedeemRequest | operationId (`UUID7`), code (`str`, 1–128); identidad canjeadora procede del token Bearer. |
| InvitationResponse | id, accountId, accountDisplayName?, inviteeUserId (`UUID7 | null` hasta el canje en invitaciones por código), hasRedeemCode (`bool`), createdByUserId, status, createdAt, updatedAt, expiresAt, acceptedAt?, version; nunca expone `redeemTokenHash` ni código en claro. |
| InvitationAcceptanceResult | operationId,status accepted/duplicate,invitationId,accountId,membershipVersion; respuesta perdida recuperable bajo misma identidad sin nueva pertenencia. Rechazo definitivo: 409 con ApiError; no crear pertenencia para guardar un rechazo inicial. |
| AuthConfigResponse | issuer, publicClientId, audience, authorizationFlow=authorization_code, pkceMethod=S256, authenticationMode=native_credentials, mfaSupported, registrationSupported. Sin clientSecret. |
| NativeRegisterRequest | fullName (máx. 150, sin controles), email (validación estricta y normalizado a minúsculas), username (normalizado a minúsculas), password (`repr=False`, mín. 8 caracteres, nunca solo espacios), deviceName (máx. 150, sin controles), clientVersion (máx. 64, sin controles), localSchemaVersion. `extra="forbid"`. |
| CapabilitiesResponse | contractVersion=1,modelRevision,operationCatalog,onlineOnlyActions,maxBatchOperations,maxBodyBytes,maxOperationBytes,maxPageSize,syncRetentionDays=90,snapshotTtlSeconds=900,recoveryRequiredCodes,defaultAppointmentWindow. Solo capacidades implementadas al publicar versión. |
| MeResponse | userId,displayName,status,oidcIssuer,oidcSubject propios y resumen de pertenencias; nunca token o credenciales. |
| AccessResponse | accountId,userId,deviceId,role owner/assistant,status,permissionEpoch,allowedActions,clinicalPermissions; origen remoto, no editable offline. |
| MemberClinicalPermissionsResponse | userId,clinicalPermissions (modelo vigente),membershipVersion. |
| MemberPermissionsResponse | userId, clinicalPermissions, clinicalDocumentPermissions, inventoryPermissions, billingPermissions, membershipVersion (`D63`). |
| MemberPermissionsPayload | Al menos un bloque opcional (`clinicalPermissions` `ClinicalPermissionsPatch`, `clinicalDocumentPermissions` `ClinicalDocumentPermissionsPatch`, `inventoryPermissions` `InventoryPermissionsPatch`, `billingPermissions` `BillingPermissionsPatch`); cada bloque presente exige ≥1 campo no nulo y preserva los campos omitidos (`D63`). |
| LiveResponse / ReadyResponse | status; ready incorpora estado general de database/schema/listener, sin URI ni mensajes internos. |
| PaginatedResponse<T> | items y total (entero no negativo); esquema común existente. No incluye nextCursor ni hasMore. SnapshotPage usa la misma forma con SyncItem. |

Los demás Response proyectan los campos administrativos del diccionario con su clave y versión. AccountSummary solo id,displayName,status y rol propio. MemberResponse no expone issuer/sub o tokens. ProfessionalResponse no expone credenciales. ServiceOfferResponse incluye clave compuesta, nombre de servicio, base, override, duración efectiva y versiones de servicio/oferta. PatientProfileResponse no incluye otras fichas; documentos/contactos se obtienen por sus rutas. PatientIdentifierResponse oculta verifiedByUserId global de otra cuenta; solo estado/instante si permitido. AccountDeviceResponse solo identificador, nombre, actividad/versión reportada y estado de autorización de esta cuenta, sin otras pertenencias.

RelationshipResponse conserva el estado del vínculo para resultados/journal. PatientContactResponse añade a esa lectura patientFullName, contactFullName, phoneCode y phone vigentes de la misma cuenta; no copia documentos del contacto. Los nombres relacionados no se guardan como parte del estado sincronizado del vínculo. Las verificaciones preparadas por administración en pruebas solo acreditan conservación: no existe una acción pública para verificarlas.

Los modelos implementados de [servicios](../src/api/services/domain/services.py), [ofertas](../src/api/services/domain/offers.py) y [reglas semanales](../src/api/schedule/domain/schedule.py) son la fuente de sus esquemas generados. La oferta conserva su versión propia y serviceVersion: un cambio de catálogo actualiza la proyección y serviceVersion sin cambiar el ajuste, estado o versión propia de otra oferta. El resultado de catálogo es privado; el grupo de cada cuenta publica solo sus ofertas para members. El cálculo semanal devuelve tramos locales unidos, con fecha y zona de cuenta; no es disponibilidad completa ni reserva.

AppointmentResponse y AppointmentHistoryResponse conservan los snapshots y el actor funcional del diccionario; no incluyen intentos, tokens, SQL ni payload de otra operación. AvailabilityResponse contiene accountId,professionalId,serviceId,referenceDurationMinutes,requestedDurationMinutes y availableIntervals[{startsAt,endsAt}]; no reserva. AuditEventResponse contiene identificadores, acción/objeto, resultado, instante y correlación, sin cuerpos personales.

Los modelos de [agenda](../src/api/schedule/domain/schedule.py) y [citas](../src/api/appointments/domain/appointments.py) generan ahora sus respuestas y esquemas. Bloques globales muestran reasonCode nulo al asistente y en el journal de miembros; solo el profesional propio lo lee en GET/resultado. Disponibilidad resta ocupación real de todas las cuentas sin devolver sus datos, ajusta extremos a minutos y devuelve 422 ante extremos locales ambiguos/inexistentes. Consultar no reserva. Reprogramar conserva los nueve snapshots y la duración real, aunque cambien catálogo, dirección o zona vigentes.

### 4.2 Créditos IA prepago (`ai_credits` · `D67`)

| Modelo | Campos y semántica |
|---|---|
| AiCreditsQuoteQuery / AiCreditsQuoteResponse | `creditUsd` (`0 < x <= 10000.00`, máx. 2 decimales), `currency` (`USD \| VES`); respuesta exacta con `Decimal` + `creditMicroUsd`, `amountDue`, `amountUsd?`, `amountVes?`, `amountEur?`, snapshot BCV (`bcvRateId`, `bcvRateVes`, `bcvRateEur?`, `bcvRateDate`, `bcvRateSource`, `bcvRateFetchedAt`), `fxSpreadBps` (default `2000`) y `effectiveRateVes`. |
| AiCreditTopupReportCreateRequest / AiCreditTopupReportResponse / AiCreditTopupEvidenceView | `operationId` (`UUID7`), `creditUsd`, `paymentCurrency`, `declaredPaidOn`, `declaredAmount`, `declaredMethod`, `declaredReferenceLast4?`, `declaredNote?`. La respuesta expone snapshot congelado, estado (`pending \| approved \| rejected`), `evidence?` (sin `storageKey`) y metadatos de revisión. |
| OperatorAiCreditTopupReportView / AiCreditTopupApprovalRequest / AiCreditTopupApprovalResult / AiCreditTopupRejectionRequest / AiCreditTopupRejectionResult | Extiende el reporte con `submittedBy` y `reviewedByOperatorId`; aprobación/rechazo exigen `operationId` (`UUID7`) y `expectedVersion`. |
| AiCreditsBalanceResponse | **Nota semántica:** en API `balanceMicroUsd` = **total** (`disponible + reservado`) y `availableMicroUsd` = disponible no reservado; en BD `ai_credit_balances.balance_micro_usd` guarda solo el disponible y `total_billed_micro_usd` guarda el cobrado neto (`billed - uncollected`). Incluye opcionalmente `bcvRateVes?`, `bcvRateEur?` y `bcvRateDate?` vigentes para equivalencias de solo lectura. |
| AiCreditLedgerEntryView / OperatorAiCreditLedgerEntryView | La vista de cuenta oculta `modelSlug`, `openrouterGenerationId`, `providerCostMicroUsd`, `marginMicroUsd` y `uncollectedMicroUsd`. La vista de operador (`metrics`) expone la auditoría completa por asiento y `OperatorAiCreditsSummaryResponse` concilia cobros USD/VES, spread BCV, costo proveedor, margen, `uncollected`, pasivo y desglose `OperatorAiCreditsModelBreakdown` (`totalBilledMicroUsd` incluye `uncollectedMicroUsd`). |
| AiCompletionRequest / AiCompletionResponse | `requestId` (`UUID7`), `providerPreference` (`openai \| google \| deepseek`), `taskKind` (`fast \| deep`), `messages` (`1..64`, `content` preserva espacios y rechaza vacío), `maxTokens` (`1..8192`), `temperature?` (`0..2`). Respuesta con `duplicate`, `content` (`null` en replay), `finishReason`, tokens, `billedMicroUsd`/`billedUsd` y `balanceAfterMicroUsd`/`balanceAfterUsd` sin slugs ni costos internos. |

### 4.3 Filtros y orden

Las consultas GET por recurso muestran la vista vigente de cada petición; no garantizan una única vista de toda una lista paginada mientras otros usuarios la editan. Inserciones o bajas entre páginas pueden desplazar resultados. Para una descarga completa coherente se usa snapshot y luego incremental; page/shows no expresan avance de sincronización.

Listas administrativas ordenan por id ascendente; relaciones por la clave compuesta del diccionario. Patients ordena por patientId, no por nombre mutable; q no cambia ese orden. Reglas/excepciones/bloqueos usan su id y repiten sus filtros en cada petición. Citas por (startsAt,id), historial por version, auditoría por (occurredAt,id). Todo orden termina en una clave única. Cambiar filtros inicia otra consulta desde page=1; no mantiene una vista anterior.

Disponibilidad exige professionalId,serviceId,from,until; durationMinutes opcional usa referencia de oferta, 1–1440. Rango máximo 31 días. Citas requieren from/until, máximo 366 días. Calendario por intersección de intervalos, no solo por inicio; no omitir cita que empieza antes y termina dentro del rango. Listados de excepciones/bloqueos requieren rango acotado a 366 días. No se ordena por fechas del cliente.

### 4.4 Matriz fija

| Capacidad | Propietario | Asistente |
|---|---|---|
| Leer datos operativos de su cuenta | Sí | Sí |
| Pacientes/contactos y citas | Sí | Sí |
| Horarios y bloqueos limitados a la consulta | Sí | Sí |
| Bloqueos globales del profesional propio | Sí | No |
| Catálogo propio, oferta y nombre profesional propio | Sí | No |
| Datos/políticas/actividad de cuenta, invitaciones y asistentes | Sí | No |
| Revocar/restaurar dispositivo dentro de cuenta | Sí | No |
| Auditoría técnica y listado del equipo | Sí | No |
| Dispositivos/tokens propios y aceptar invitación propia | Sí | Sí |

Rol owner se deriva de accounts.owner_user_id; el resto de pertenencias activas son assistant. No se persiste un rol global ni se permite cambiar propietario. Cada usuario puede tener cuentas distintas; conocer un UUID no extiende el alcance. La cuenta inactiva impide negocio; propietario global activo conserva solo lecturas mínimas y operaciones de reactivación. Un dispositivo revocado no puede restaurarse a sí mismo; otro dispositivo propietario autorizado o el operador administrativo realiza recuperación.

## 5. Operaciones y payloads

OperationBatch = {operations:[OperationEnvelope]}. OperationEnvelope = {operationId,contractVersion:1,action,entityKey,expectedVersion,payload,dependsOn?:[],occurredAtLocal?:null}. entityKey es UUID para clave simple de la tabla siguiente, u objeto con las columnas enumeradas para clave compuesta. accountId ya está fijado por la ruta y debe coincidir en cualquier referencia de payload.

Actor/dispositivo no se aceptan en payload. UUID de nuevas entidades procede del cliente para operación offline; el registro de dispositivo lo genera servidor. Para crear expectedVersion=0 y se obtiene versión 1. Cambiar requiere versión positiva actual. dependsOn tiene máximo ocho IDs del mismo actor/cuenta: ya aceptados o anteriores en el lote; dependencias futuras/ciclos/envoltura mal formada producen 422 antes de procesar. Dependencia inexistente o rechazada produce DEPENDENCY_FAILED para esa operación sin impedir independientes. Dependencia temporal pendiente produce retryable_failure sin fijar rechazo.

| Acción | entityKey | Payload (solo estos campos) | Permiso | Resultado/regla |
|---|---|---|---|---|
| UpdateAccountDetails | accountId | Patch de displayName, timeZone, locationName, locationAddress, locationCountry, locationState y locationCity. | propietario; online | No cambia kind/ownerUserId; coordina profesional y rechaza agenda incompatible. |
| UpdateAccountPolicy | accountId | noShowGraceMinutes requerido, entero 0–1440. | propietario; online | Margen se revalida al marcar ausencia; no cambia citas/historia anteriores. |
| UpdateAccountSpecialtyModules | accountId | enabledSpecialtyModules: lista única de módulos/submódulos permitidos (submódulo exige padre). | propietario; online | Actualiza módulos habilitados en solo escritura sin ocultar históricos al desactivar. |
| SetAccountStatus | accountId | status active / inactive. | propietario; online | Propietario activo puede reactivar aunque cuenta esté inactiva; no borra citas. |
| CreatePatientEncounter | encounterId nuevo | patientId, appointmentId?, attendingProfessionalId, assistantUserId?, occurredAt?, endedAt?, capturedAtLocal?, encounterKind?, informantContactId?, iceIdeas?, iceConcerns?, iceExpectations?, whyNowNote?, socratesSummary?, isAdolescentConfidential?, motivo/fuente y contenido clínico opcional. | atenciones read_write | Atención real (inicia `open`; cierre posterior con `ClosePatientEncounter`, `D62`); varias por cita; vínculos de la misma ficha; confidencial exige owner y `adolescent_medicine`. |
| UpdatePatientEncounter | encounterId | Patch de tiempos/captura/contenido/fuente/encounterKind/informantContactId/ICE/SOCRATES/isAdolescentConfidential/correctionReason; versión actual. | atenciones read_write | No cambia ficha/cita/profesional; sin reasignación; confidencial exige owner; rechaza `closed` con `ENCOUNTER_CLOSED` (`D62`). |
| ClosePatientEncounter | encounterId | `{}` (sin campos); versión actual. | propietario con perfil profesional activo | Cierre formal (`clinicalLockStatus="closed"`); registra `"closed"` en historial; bloquea `UpdatePatientEncounter` (`D62`). |
| InvalidatePatientEncounter | encounterId | correctionReason opcional (obligatorio si `closed`); versión actual. | atenciones read_write (owner si `closed` o confidencial) | Anulación terminal entered-in-error; confidencial o `closed` exige owner (`D62`). |
| AddPatientEncounterAddendum | addendumId nuevo | patientId, encounterId, body (1–4000), capturedAtLocal?. | atenciones read_write (owner si confidencial) | Adenda inmutable append-only solo sobre atención válida en estado `closed`; participa en `D58` y timeline (`D62`). |
| CreatePatientNote | noteId nuevo | patientId, encounterId?, body, capturedAtLocal?, isAdolescentConfidential?. | notas read_write | Nota independiente/vinculada; sin diagnóstico o última visita derivados; confidencial exige owner y `adolescent_medicine`. |
| UpdatePatientNote | noteId | Patch de body, capturedAtLocal, isAdolescentConfidential, correctionReason; versión actual. | notas read_write | Ausencia conserva; NO_CHANGES sin versión; confidencial exige owner. |
| InvalidatePatientNote | noteId | correctionReason opcional; versión actual. | notas read_write | Anulación terminal e historia conservada. |
| RecordPatientMeasurement | measurementId nuevo | patientId, encounterId?, kind, measuredAt?, capturedAtLocal?, method?, bodySite?, valores según tipo, unit fija. | mediciones read_write | Nueva toma con ID nuevo; cinco formas y rangos cerrados. |
| CorrectPatientMeasurement | measurementId | Patch de tiempos/captura/método/sitio/valores/correctionReason; versión actual. | mediciones read_write | No cambia tipo/unidad/ficha; conserva historia. |
| InvalidatePatientMeasurement | measurementId | correctionReason opcional; versión actual. | mediciones read_write | Anulación terminal fuera de serie vigente. |
| RecordPatientImmunization | immunizationId nuevo | patientId, encounterId?, vaccineName, occurrenceDate, recordKind, sourceType, captura y detalles opcionales. | vacunas read_write | administered_here exige atención válida; declaración no prueba administración. |
| UpdatePatientImmunization | immunizationId | Patch de vacuna/fecha/tipo/fuente/captura/detalles/correctionReason; versión actual. | vacunas read_write | Conserva historia; no cambia ficha/atención. |
| InvalidatePatientImmunization | immunizationId | correctionReason opcional; versión actual. | vacunas read_write | Anulación terminal. |
| RecordPediatricDevelopmentAssessment | assessmentId nuevo | patientId, encounterId?, assessedAt, ageMonthsAtAssessment, 4 esferas, regressionDetected?, notas?. | atenciones read_write | Módulos pediátricos (`D36`). |
| UpdatePediatricDevelopmentAssessment | assessmentId | Patch de esferas, regresión, notas y correctionReason; versión actual. | atenciones read_write | Conserva historia inmutable. |
| InvalidatePediatricDevelopmentAssessment | assessmentId | correctionReason opcional; versión actual. | atenciones read_write | Anulación terminal. |
| RecordPediatricScreening | screeningId nuevo | patientId, encounterId?, instrumentCode, screenedAt, rawScore?, riskBand, notas?. | atenciones read_write | Módulos pediátricos (`D36`). |
| UpdatePediatricScreening | screeningId | Patch de instrumento, fecha, puntaje, banda, notas y correctionReason; versión actual. | atenciones read_write | Conserva historia inmutable. |
| InvalidatePediatricScreening | screeningId | correctionReason opcional; versión actual. | atenciones read_write | Anulación terminal. |
| RecordPediatricPhysicalExam | examId nuevo | patientId, encounterId?, examinedAt, ageStage?, sistemas y reflejos (default `not_examined`). | atenciones read_write | Máx. 1 examen activo por atención; módulos pediátricos (`D49`). |
| UpdatePediatricPhysicalExam | examId | Patch de sistemas, hallazgos pediátricos, reflejos, notas y correctionReason; versión actual. | atenciones read_write | Conserva historia inmutable (`D49`). |
| InvalidatePediatricPhysicalExam | examId | correctionReason opcional; versión actual. | atenciones read_write | Anulación terminal (`D49`). |
| RecordPediatricAdolescentAssessment | assessmentId nuevo | patientId, encounterId?, assessedAt, isConfidential?, Tanner I–V, gineco-obstétricos, HEADSSS 7 campos, summaryNotes?. | atenciones read_write | Requiere `adolescent_medicine` activo; propietario si confidencial (`D52`). |
| UpdatePediatricAdolescentAssessment | assessmentId | Patch de confidencialidad, Tanner, gineco-obstétricos, HEADSSS, notas y correctionReason; versión actual. | atenciones read_write | Conserva historia inmutable (`D52`). |
| InvalidatePediatricAdolescentAssessment | assessmentId | correctionReason opcional; versión actual. | atenciones read_write | Anulación terminal (`D52`). |
| CreatePatientAntecedent | antecedentId nuevo | patientId, encounterId?, category, content, relatedPersonDescription?, occurrenceDate?, sourceType, capturedAtLocal?. | antecedentes read_write | family exige persona relacionada; sin condición derivada. |
| UpdatePatientAntecedent | antecedentId | Patch de contenido/persona/fecha/fuente/captura/correctionReason; versión actual. | antecedentes read_write | Conserva contexto e historia; valida estado combinado. |
| InvalidatePatientAntecedent | antecedentId | correctionReason opcional; versión actual. | antecedentes read_write | Anulación terminal. |
| DeclarePatientMedication | medicationId nuevo | patientId, encounterId?, medicationName, sourceType, fechas parciales y detalles opcionales; ver §12.4. | declared_medications read_write | Fuente declarada; sin receta, consumo o adherencia derivados. |
| UpdatePatientDeclaredMedication | medicationId | Patch validado de datos declarados y correctionReason. | declared_medications read_write | Conserva ficha/atención e historia. |
| ReviewPatientDeclaredMedication | medicationId | Objeto vacío. | declared_medications read_write | Revisor autenticado; conserva fuente declarada. |
| InvalidatePatientDeclaredMedication | medicationId | correctionReason opcional. | declared_medications read_write | entered-in-error terminal, sin borrar historia. |
| CreateInvitation | invitationId nuevo | inviteeUserId requerido; rol assistant implícito. | propietario; online | Destinatario ya identificado por OIDC; vence 72 h después del instante del servidor; no correo. |
| RevokeInvitation | invitationId | Objeto vacío. | propietario; online | Solo pending no vencida; aceptación/revocación coordinadas; conserva evidencia. |
| SetMembershipStatus | userId destinatario | status active / inactive. | propietario; online | Solo asistentes ya vinculados; no transfiere propiedad ni desactiva usuario global. |
| SetMemberClinicalPermissions | userId destinatario | clinicalPermissions con las secciones implementadas del catálogo; cada nivel none/read/read_write. | propietario; online | Solo asistentes; versión/época/recibo/auditoría/journal juntos; conserva estado y demás datos de pertenencia. |
| RegisterAccountDevice | deviceId autenticado | Objeto vacío. | miembro activo; online | expectedVersion=0; registra instalación propia. Tras revocación no permite autorrestauración. |
| RevokeAccountDevice | deviceId | Objeto vacío. | propietario; online | Revoca solo en esta cuenta; no credencial ni otras cuentas. |
| RestoreAccountDevice | deviceId | Objeto vacío. | propietario; online | Exige dispositivo/usuario globales activos y pertenencia activa; no revive token global revocado. |
| UpdateProfessionalProfile | professionalId | publicName requerido. | propietario profesional | Solo perfil ligado al actor; no cambia userId; no refresca snapshots de citas. |
| RegisterPatient | patientId nuevo | fullName?, birthDate?, phoneCode?, phone?, identificationBasis?; identifiers? como lista de {id,issuingCountry,documentType,documentNumber}. | miembro | Crea patients y account_patients draft; solo identidad nueva, nunca adjunta una identidad global arbitraria. |
| UpdatePatientProfile | patientId | Patch de fullName, birthDate, phoneCode, phone, identificationBasis. | miembro | No cambia cuenta/identidad/completitud en silencio; antes de quitar requisito volver explícitamente a draft. |
| SetPatientSexAtBirth | patientId | sexAtBirth requerido y anulable, sourceType=unknown; versión de perfil, 0 inicial. | perfil read_write | Primera exige valor no nulo; posterior admite nulo. Conserva historia y calcula edad desde nacimiento. |
| SetPatientPerinatalProfile | patientId | gestationalAgeWeeks (22–44?), gestationalAgeDays (0–6?), birthWeightG (200–7000?), sourceType=unknown; versión de perfil, 0 inicial. | perfil read_write | Registra datos perinatales para edad gestacional corregida hasta 24 meses; conserva historia. |
| CreatePatientCondition | conditionId nuevo | patientId, name, clinicalStatus=active, verificationStatus=unconfirmed, onsetDate?, abatementDate?, sourceType=unknown. | condiciones read_write | Crea versión 1 y deriva has_entries en la misma aceptación. |
| UpdatePatientCondition | conditionId | Patch de name, estados, fechas, fuente y correctionReason opcional; versión actual. | condiciones read_write | No cambia ficha ni permite entered-in-error; valida estado combinado. |
| InvalidatePatientCondition | conditionId | correctionReason opcional; versión actual. | condiciones read_write | Anulación terminal entered-in-error, sin reactivación. |
| SetPatientClinicalSectionReview | patientId | section=conditions, informationStatus, sourceType=unknown; versión de revisión, 0 inicial. | condiciones read_write | not_asked/unknown/none_known sin pertinentes o has_entries con pertinentes. |
| CreatePatientAllergyIntolerance | allergyId nuevo | patientId, substance, type=unknown, reactionDescription?, clinicalStatus=active, verificationStatus=unconfirmed, onsetDate?, lastOccurrenceDate?, sourceType=unknown. | alergias read_write | Crea versión 1 y deriva has_entries. |
| UpdatePatientAllergyIntolerance | allergyId | Patch de substance, type, reacción, estados, fechas, fuente y correctionReason; versión actual. | alergias read_write | No cambia ficha ni permite entered-in-error. |
| InvalidatePatientAllergyIntolerance | allergyId | correctionReason opcional; versión actual. | alergias read_write | Anulación terminal entered-in-error; conserva historia. |
| SetPatientCompletion | patientId | completionStatus draft / complete. | miembro | Valida existencia y estado de documentos/contactos; no concede permiso para citar. |
| SetPatientProfileStatus | patientId | status active / inactive. | miembro | Solo ficha de la cuenta; no estado global ni cancelación automática de citas. |
| AddPatientIdentifier | identifierId nuevo | patientId, issuingCountry=VE, documentType national_id / passport, documentNumber. | miembro | Solo identidad ya vinculada a la ficha; estado declared; sin vincular/editar/inutilizar documentos de otras identidades. |
| CreateContactPerson | contactId nuevo | fullName; phoneCode?,phone?; issuingCountry?,documentType?,documentNumber?. | miembro | Conjunto documental opcional completo; parejas telefónicas completas; status active. |
| UpdateContactPerson | contactId | Patch de los datos administrativos anteriores. | miembro | No cambia cuenta/id; coordina todas las fichas que dependen del contacto; no deja falsas complete. |
| SetContactPersonStatus | contactId | status active / inactive. | miembro | Conserva vínculos y constancias; exige resolver completitud afectada. |
| CreatePatientContactRelationship | {patientId,contactPersonId} | relationshipKind mother / father / guardian / other; isResponsibleContact=false; validFrom; validUntil?. | miembro | Ambos de la cuenta; unverified y active; no acepta marcas de comprobación. |
| UpdatePatientContactRelationship | {patientId,contactPersonId} | Patch de relationshipKind,isResponsibleContact,validFrom,validUntil. | miembro | Extremos estables; conserva verificaciones si las hubiera; no nueva comprobación ni acceso. |
| SetPatientContactRelationshipStatus | {patientId,contactPersonId} | status active / inactive. | miembro | No borra constancia; reactivar exige vigencia/completitud actuales. |
| CreateService | serviceId nuevo | professionalId,name,defaultDurationMinutes. | propietario profesional | 1–1440 minutos; profesional ligado al actor; active y versión 1. |
| UpdateService | serviceId | Patch de name,defaultDurationMinutes. | propietario profesional | Propiedad estable; no altera citas; proyecta catálogo propio solo al propietario. |
| SetServiceStatus | serviceId | status active / inactive. | propietario profesional | Inactivar impide nuevas reservas; no cancela ni altera las aceptadas. |
| OfferService | {professionalId,serviceId} | durationMinutesOverride? (nulo por defecto). | propietario profesional | Crea relación con cuenta de ruta, propiedad común comprobada y status active. |
| UpdateServiceOffer | {professionalId,serviceId} | durationMinutesOverride requerido, nulo o entero 1–1440. | propietario profesional | Nulo vuelve a base para reservas futuras; no cambia snapshots. |
| SetServiceOfferStatus | {professionalId,serviceId} | status active / inactive. | propietario profesional | Solo oferta de esta cuenta; sin cancelar citas. |
| SetServicePrice | serviceId | amount (texto decimal ≥ 0; cero = gratuito),currency USD / VES. | propietario profesional | Precio base del catálogo propio; versión optimista (0 al crear); proyecta `service_price` al propietario; nunca reescribe cargos emitidos. |
| SetServiceOfferPrice | {professionalId,serviceId} | amount,currency. | propietario de la oferta | Ajuste de la oferta existente; sustituye al base en la resolución; proyecta `service_offer_price` a miembros. |
| RemoveServiceOfferPrice | {professionalId,serviceId} | {} | propietario de la oferta | Retira el ajuste y devuelve la resolución al precio base; 409 sin ajuste. |
| CreatePatientCharge | chargeId nuevo | patientId,appointmentId?,encounterId?,serviceId?,description?,amount?,currency?,adjustReason?. | billing_charges | Sin importe resuelve el precio vigente y congela instantánea; ajuste manual exige motivo; vínculos por cuenta/paciente; nunca automático desde citas/atenciones; preparable offline (D28). |
| CreateAndIssuePatientCharge | chargeId nuevo | patientId,appointmentId?,encounterId?,serviceId?,description?,amount?,currency?,adjustReason?. | billing_charges | Exclusivamente online (D65); crea y emite el cargo atómicamente en una sola transacción (sin borrador residual), registra `created` e `issued` en historia y proyecta a audiencia `billing`. |
| UpdatePatientCharge | chargeId | Patch de description,amount,currency,adjustReason. | billing_charges | Solo `draft` (`CHARGE_NOT_DRAFT`); ajuste con motivo marca `manual`. |
| IssuePatientCharge | chargeId | {} | billing_charges | Emite con instantánea definitiva; visible para concesiones y proyección `billing`. |
| CancelPatientCharge | chargeId | reason. | billing_charges | 409 `CHARGE_HAS_ACTIVE_PAYMENTS` con pagos vigentes (D27); conserva historia y pagos. |
| SetMemberBillingPermissions | userId miembro | billingPermissions{billingRead,billingCharges,billingReview} none / granted. | propietario | Denegado por defecto (D27); versionado, auditado e invalida capturas del alcance. |
| CreateScheduleRule | ruleId nuevo | professionalId,isoWeekday,localStartMinute,localEndMinute,validFrom,validUntil?. | miembro | Regla de cuenta; active; límites y UQ con NULLS NOT DISTINCT del esquema. |
| UpdateScheduleRule | ruleId | Patch de isoWeekday,localStartMinute,localEndMinute,validFrom,validUntil. | miembro | No cambia profesional/cuenta; rechaza incompatibilidad con cita vigente. |
| SetScheduleRuleStatus | ruleId | status active / inactive. | miembro | Conserva fila; valida disponibilidad después del cambio. |
| CreateScheduleException | exceptionId nuevo | professionalId,localDate,kind closed / replacement,localStartMinute?,localEndMinute?. | miembro | Una por fecha; closed sin extremos; replacement con ambos. |
| UpdateScheduleException | exceptionId | Patch de localDate,kind,localStartMinute,localEndMinute. | miembro | No cambia profesional/cuenta; patch completo resultante válido y UQ. |
| SetScheduleExceptionStatus | exceptionId | status active / inactive. | miembro | Volver a habitual debe conservar citas compatibles. |
| CreateScheduleBlock | blockId nuevo | professionalId,accountId (cuenta de ruta o nulo),startsAt,endsAt,reasonCode. | miembro; global solo profesional propio | reasonCode vacation/administrative/unavailable; sin motivo libre o clínico; intervalo finito. |
| UpdateScheduleBlock | blockId | Patch de startsAt,endsAt,reasonCode. | miembro; global solo profesional propio | Cuenta/profesional/alcance estables; no transforma un bloqueo limitado en global. |
| SetScheduleBlockStatus | blockId | status active / inactive. | miembro; global solo profesional propio | Coordina por profesional; no cancela reservas. |
| CreateAppointment | appointmentId nuevo | patientId,professionalId,serviceId,responsibleContactId?,startsAt,endsAt. | miembro | 1–1440 minutos enteros; ficha activa con nombre y teléfono propio o responsable vigente; snapshots/estado/actor se obtienen en servidor. |
| ConfirmAppointment | appointmentId | Objeto vacío. | miembro | scheduled con arrivalStatus `not_arrived` a confirmed; instante del servidor; versión esperada. |
| RescheduleAppointment | appointmentId | startsAt,endsAt. | miembro | scheduled/confirmed con arrivalStatus `not_arrived`/`waiting` a scheduled (prohibido en `in_consultation`/`checked_out`); conserva duración efectiva y referencias/snapshots; confirmedAt nulo; reinicia arrivalStatus a `not_arrived` y limpia arrivedAt, consultationStartedAt y checkedOutAt. |
| CancelAppointment | appointmentId | changeReason? administrativo. | miembro | scheduled/confirmed con arrivalStatus `not_arrived`/`waiting` a cancelled (prohibido en `in_consultation`/`checked_out`); conserva intervalo e historia, libera ocupación, reinicia arrivalStatus a `not_arrived`, limpia timestamps operativos y revoca grants de billing (`D28`). |
| CompleteAppointment | appointmentId | changeReason? administrativo. | miembro | scheduled/confirmed con arrivalStatus `not_arrived`/`in_consultation`/`checked_out` a completed (prohibido desde `waiting`); ahora >= startsAt; conserva intervalo y arrivalStatus (permite completar sin CheckIn previo). |
| MarkAppointmentNoShow | appointmentId | changeReason? administrativo. | miembro | scheduled/confirmed con arrivalStatus `not_arrived` a no_show; ahora >= startsAt + margen vigente; acción manual. |
| CheckInAppointment | appointmentId | Objeto vacío. | miembro | scheduled/confirmed con arrivalStatus `not_arrived` a `waiting`; fija arrivedAt; prohibido en cancelled/completed/no_show; sin acceso a billing. |
| StartAppointmentConsultation | appointmentId | Objeto vacío. | miembro | scheduled/confirmed con arrivalStatus `not_arrived`/`waiting` a `in_consultation`; fija consultationStartedAt (conserva arrivedAt); sin acceso a billing. |
| CheckOutAppointment | appointmentId | Objeto vacío. | miembro | scheduled/confirmed/completed con arrivalStatus `in_consultation` a `checked_out`; fija checkedOutAt; sin acceso a billing. |

En CreateInvitation el destinatario comunica previamente su propio userId (GET /v1/me); no hay directorio global. El identificador de invitación sirve como código de un solo uso, pero solo su destinatario autenticado puede aceptarlo. La posesión del código no concede acceso. En `CreateInvitation` dirigido no se guarda un secreto adicional; para invitaciones por código (`POST A/invitations/code`, `D64`) se persiste únicamente el hash SHA-256 (`redeem_token_hash`, 32 bytes) de un token opaco `ngi_*` de un solo uso que expira en 72 h, sin usar `email` como llave de identidad (`D45`). Destinatario inexistente produce NOT_FOUND sin revelar información personal.

SetAccountStatus, SetMembershipStatus y controles de dispositivo no otorgan autorización para saltar el control vigente: sus excepciones solo permiten al propietario activo restaurar ámbito administrativo desde una instalación válida. El primer RegisterAccountDevice exige token global válido, pertenencia y cuenta activas, clave igual al dispositivo autenticado; no acepta otro deviceId. El registro es la única operación de cuenta que puede ejecutarse sin una autorización de dispositivo previa, además de lecturas mínimas señaladas.

Cambios de contacto o vínculos que afectan varias fichas deben revisar todas bajo coordinación; si dejan una ficha complete sin base, rechazar COMPLETENESS_CONFLICT. El cliente primero cambia expresamente las fichas necesarias a draft con sus propias versiones y dependencias; no hay democión silenciosa de terceros.

Una ficha con minor_without_document se valida a la fecha local del inicio de la cita en zona de cuenta. Para nacido un 29 de febrero, el cumpleaños administrativo en año no bisiesto es el 1 de marzo (comparación de mes/día, sin guardar edad). Menos de 18 es criterio administrativo aprobado, no prueba legal. own_document admite documento declared o verified y teléfono propio o responsable con teléfono; documento invalidated no sirve. No exigir inspección física.

Confirmar ya confirmed bajo otra operationId devuelve INVALID_STATE_TRANSITION; repetir la misma operación devuelve duplicate. Estados terminales no se reabren. Cambiar catálogo o local no altera snapshots previos. Cambiar zona o agenda debe rechazar incompatibilidad con citas scheduled/confirmed sin recalificar terminales ni mover instantes.

| DeclarePatientMedication | medicationId nuevo | patientId, encounterId?, medicationName, sourceType, periodo y detalles opcionales. | medicación declarada read_write | Sin receta propia ni efectos derivados; fuente obligatoria. |
| UpdatePatientDeclaredMedication | medicationId | Patch de nombre/fuente/periodo/detalles/correctionReason. | medicación declarada read_write | No cambia ficha/atención. |
| ReviewPatientDeclaredMedication | medicationId | sin contenido. | medicación declarada read_write | Marca revisado con revisor del contexto; conserva fuente. |
| InvalidatePatientDeclaredMedication | medicationId | correctionReason opcional. | medicación declarada read_write | Anulación terminal. |
| CreatePatientCarePlan | planId nuevo | patientId, encounterId?, conditionId?, title, purpose?, fechas opcionales. | planes read_write | Preventivo sin condición; vínculos de la ficha. |
| UpdatePatientCarePlan | planId | Patch de campos; planStatus con statusReason. | planes read_write | Transiciones con motivo; cerrado/cancelado terminal. |
| InvalidatePatientCarePlan | planId | correctionReason opcional. | planes read_write | Anulación terminal. |
| AddCarePlanGoal | goalId nuevo | planId, patientId, description, goalKind y meta/medición opcionales. | planes read_write | Medible exige referencia. |
| UpdateCarePlanGoal | goalId | Patch de descripción/referencia/meta/plazo. | planes read_write | No evalúa. |
| EvaluateCarePlanGoal | goalId | evaluationStatus achieved/not_achieved. | planes read_write | Evaluación separada del cumplimiento. |
| InvalidateCarePlanGoal | goalId | correctionReason opcional. | planes read_write | Anulación terminal. |
| AddCarePlanAction | actionId nuevo | planId, patientId, goalId?, description, responsable y plazo opcionales. | planes read_write | goalId del mismo plan. |
| UpdateCarePlanAction | actionId | Patch de descripción/responsable/plazo. | planes read_write | Actividad hecha no evalúa objetivo. |
| CompleteCarePlanAction | actionId | completionNote opcional. | planes read_write | Marca realizada con instante. |
| InvalidateCarePlanAction | actionId | correctionReason opcional. | planes read_write | Anulación terminal. |
| AddCarePlanReview | reviewId nuevo | planId, patientId, summary, findings? opcionales. | planes read_write | No crea hechos nuevos. |
| InvalidateCarePlanReview | reviewId | correctionReason opcional. | planes read_write | Anulación terminal. |
| CreateDiagnosticReport | reportId nuevo | patientId, encounterId?, sourceName, fechas parciales, reportKind, reportStatus, attachmentId? opcional. | informes read_write | Original separado de resultados. |
| UpdateDiagnosticReport | reportId | Patch de fuente/fechas/tipo/resumen/attachmentId. | informes read_write | No cambia ficha. |
| CorrectDiagnosticReport | reportId | correctionReason y results: conjunto vigente completo, con resultId y contenido tipado por elemento. | informes read_write | Versiona informe y resultados, crea los nuevos y anula los omitidos en una aceptación. El payload antiguo sin results recibe VALIDATION_ERROR. |
| AddDiagnosticReportResult | resultId nuevo | reportId, patientId, analyteName, valor tipado con unidad y referencia del informe. | informes read_write | Numérico exige unidad. |
| UpdateDiagnosticReportResult | resultId | Patch del contenido tipado. | informes read_write | Corrección sin duplicar vigentes. |
| InvalidateDiagnosticReportResult | resultId | correctionReason opcional. | informes read_write | Anula el punto vigente. |
| InvalidateReportAttachment | attachmentId | correctionReason opcional. | informes read_write | Retira el adjunto del uso ordinario. |
| CreateSpecialtyTemplate | templateId nuevo | name, specialty, fields tipados. | especialidad read_write | Versión 1; sin defaults clínicos. |
| UpdateSpecialtyTemplate | templateId | name?, changeNote, fields completos. | especialidad read_write | Publica versión nueva; anteriores inmutables. |
| RetireSpecialtyTemplate | templateId | sin contenido. | especialidad read_write | No borra versiones ni registros. |
| CaptureSpecialtyRecord | recordId nuevo | patientId, encounterId?, templateId, values tipados. | especialidad read_write | Versión de plantilla fija; campos ausentes no se generan. |
| UpdateSpecialtyRecord | recordId | values y recordedAt opcionales. | especialidad read_write | Conserva templateVersion aplicada. |
| InvalidateSpecialtyRecord | recordId | correctionReason opcional. | especialidad read_write | Anulación terminal. |
| RecordDentalFinding | findingId nuevo | patientId, encounterId?, toothFdi, surface?, findingKind, note? y fecha opcional. | especialidad read_write | FDI y superficies cerradas; duplicado vigente rechazado. |
| UpdateDentalFinding | findingId | Patch de pieza/superficie/tipo/nota. | especialidad read_write | Duplicado vigente rechazado. |
| ResolveDentalFinding | findingId | correctionReason opcional. | especialidad read_write | Resolver conserva historia y permite nuevo hallazgo. |
| InvalidateDentalFinding | findingId | correctionReason opcional. | especialidad read_write | Anulación terminal. |
| AddDentalTreatment | treatmentId nuevo | findingId, patientId, treatmentKind, note? y fecha opcional. | especialidad read_write | Vinculada al hallazgo de la ficha. |
| UpdateDentalTreatment | treatmentId | Patch de tipo/estado/fecha. | especialidad read_write | performed exige fecha. |
| InvalidateDentalTreatment | treatmentId | correctionReason opcional. | especialidad read_write | Anulación terminal. |
| CreatePrescriptionDraft | documentId nuevo | patientId,appointmentId?,encounterId?,items,generalInstructions?. | clinical_documents draft | Borrador de récipe preparable offline (D29); sin número ni QR. |
| UpdatePrescriptionDraft | documentId | Patch de appointmentId?,encounterId?,items?,generalInstructions?. | clinical_documents draft | Solo `draft`; preparable offline (D29). |
| CreateDiagnosticOrderDraft | documentId nuevo | patientId,appointmentId?,encounterId?,clinicalReason,items,generalInstructions?. | clinical_documents draft | Borrador de orden diagnóstica preparable offline (D29). |
| UpdateDiagnosticOrderDraft | documentId | Patch de appointmentId?,encounterId?,clinicalReason?,items?,generalInstructions?. | clinical_documents draft | Solo `draft`; preparable offline (D29). |
| CreateAndEmitClinicalDocument | documentId nuevo | documentType (`prescription` / `diagnostic_order` / `informed_consent` / `parent_guidance` / `vaccination_certificate` / `medical_leave` / `medical_certificate` / `specialist_referral`), draft (payload tipado `Create*Draft`), selectedPatientIdentifierId?. | propietario | Exclusivamente online (D65); crea y emite en una sola transacción revalidando `D58`/`D60`/`D62` antes de consumir secuencia; crea artefactos PDF en estado `pending` y renderiza/almacena fuera de transacción (`D03`). |
| EmitClinicalDocument | documentId | selectedPatientIdentifierId?. | propietario | Exclusivamente online (D29); asigna REC/ORD, congela snapshots y crea artefactos `pending`. |
| SupersedeClinicalDocument | documentId | replacementDocumentId,reason. | propietario | Exclusivamente online (D29); vincula sustituto emitido y marca `superseded`. |
| VoidClinicalDocument | documentId | reason. | propietario | Exclusivamente online (D29); anulación terminal sin borrar artefactos ni historia. |
| SetMemberClinicalDocumentPermissions | userId miembro | clinicalDocumentPermissions{clinicalDocumentsRead,clinicalDocumentsDraft} none / granted. | propietario | Exclusivamente online (D29); denegado por defecto; invalida capturas del alcance. |
| RecordDentalPeriodontalChart | chartId nuevo | patientId, encounterId?, chartedAt, notes?, capturedAtLocal?, teeth[]. | especialidad read_write | Periodontograma de 6 puntos con cálculo determinista NIC y % BOP (D38). |
| UpdateDentalPeriodontalChart | chartId | Patch de chartedAt?, notes?, capturedAtLocal?, teeth?, correctionReason?. | especialidad read_write | Conserva versiones inmutables por sesión. |
| InvalidateDentalPeriodontalChart | chartId | correctionReason opcional. | especialidad read_write | Anulación terminal `entered-in-error`. |
| RecordDentalSessionNote | sessionId nuevo | patientId, encounterId?, carePlanId?, sessionAt, branch, teethFdi, campos por rama e indicaciones. | especialidad read_write | Evolución técnica tipada por rama sin JSON libre (D38). |
| UpdateDentalSessionNote | sessionId | Patch de sesión, rama, piezas, anestesia, materiales, indicaciones y correctionReason. | especialidad read_write | Conserva historia inmutable; nunca escribe en `appointment_histories`. |
| InvalidateDentalSessionNote | sessionId | correctionReason opcional. | especialidad read_write | Anulación terminal `entered-in-error`. |
| CreateDentalLabOrder | orderId nuevo | patientId, encounterId?, carePlanId?, appointmentId?, laboratoryName, workType, teethFdi, etapas y fechas. | especialidad read_write | Control de laboratorio dental externo (D38). |
| UpdateDentalLabOrder | orderId | Patch de laboratorio, etapa clínica, estado, fechas, especificaciones y correctionReason. | especialidad read_write | Conserva historia inmutable. |
| InvalidateDentalLabOrder | orderId | correctionReason opcional. | especialidad read_write | Anulación terminal `entered-in-error`. |
| CreateInformedConsentDraft | documentId nuevo | patientId, appointmentId?, encounterId?, procedureName, teethFdi?, specificRisks, alternativesDiscussed?, generalInstructions?. | clinical_documents draft | Borrador de consentimiento informado `CON` privado, nunca en Hub público (D40). |
| UpdateInformedConsentDraft | documentId | Patch de appointmentId?, encounterId?, procedureName?, teethFdi?, specificRisks?, alternativesDiscussed?, generalInstructions?. | clinical_documents draft | Solo `draft`; preparable offline. |
| CreateParentGuidanceDraft | documentId nuevo | patientId, appointmentId?, encounterId?, safetyNettingNotes?, anticipatoryGuidanceNotes?, generalInstructions?. | clinical_documents draft | Borrador de guía para padres `GUI` (D35); preparable offline. |
| UpdateParentGuidanceDraft | documentId | Patch de appointmentId?, encounterId?, safetyNettingNotes?, anticipatoryGuidanceNotes?, generalInstructions?. | clinical_documents draft | Solo `draft`; conserva al menos signos de alarma o guías anticipatorias. |
| CreateVaccinationCertificateDraft | documentId nuevo | patientId, appointmentId?, encounterId?, scheduleProfile?, generalInstructions?. | clinical_documents draft | Borrador de certificado vacunal `VAC` privado, nunca en Hub público (`D50`). |
| UpdateVaccinationCertificateDraft | documentId | Patch de appointmentId?, encounterId?, scheduleProfile?, generalInstructions?. | clinical_documents draft | Solo `draft`; preparable offline (`D50`). |
| CreateMedicalLeaveDraft | documentId nuevo | patientId, appointmentId?, encounterId?, scope, startDate, endDate, includeDiagnosis?, diagnosisText?, recommendations?. | clinical_documents draft | Borrador de reposo médico `REP` privado, nunca en Hub público (`D60`). |
| UpdateMedicalLeaveDraft | documentId | Patch de appointmentId?, encounterId?, scope?, startDate?, endDate?, includeDiagnosis?, diagnosisText?, recommendations?. | clinical_documents draft | Solo `draft`; omite diagnóstico si `includeDiagnosis=false`. |
| CreateMedicalCertificateDraft | documentId nuevo | patientId, appointmentId?, encounterId?, purpose, certificateBody, recipient?. | clinical_documents draft | Borrador de constancia médica `CST` privada, nunca en Hub público (`D60`). |
| UpdateMedicalCertificateDraft | documentId | Patch de appointmentId?, encounterId?, purpose?, certificateBody?, recipient?. | clinical_documents draft | Solo `draft`; preparable offline. |
| CreateSpecialistReferralDraft | documentId nuevo | patientId, appointmentId?, encounterId?, targetSpecialty, priority?, referralReason, clinicalSummary?, studiesSummary?, targetProfessionalName?. | clinical_documents draft | Borrador de referencia a especialista `REF` privada, nunca en Hub público (`D60`). |
| UpdateSpecialistReferralDraft | documentId | Patch de appointmentId?, encounterId?, targetSpecialty?, priority?, referralReason?, clinicalSummary?, studiesSummary?, targetProfessionalName?. | clinical_documents draft | Solo `draft`; preparable offline. |
| AddEncounterDiagnosis | diagnosisId nuevo | patientId, encounterId, label, icd10Code?, icd10Display?, diagnosisRole?, conditionId?. | atenciones read_write | Diagnóstico de atención tipado con CIE-10 opcional (`D59`). |
| UpdateEncounterDiagnosis | diagnosisId | Patch de label, icd10Code?, icd10Display?, diagnosisRole?, conditionId?, correctionReason?. | atenciones read_write | Conserva historia inmutable por versión. |
| InvalidateEncounterDiagnosis | diagnosisId | correctionReason opcional. | atenciones read_write | Anulación terminal `entered-in-error`. |
| CaptureGeneralPhysicalExam | examId nuevo | patientId, encounterId?, examinedAt, capturedAtLocal?, 8 sistemas (`not_examined|normal|abnormal` + nota opcional) y summaryNotes?. | atenciones read_write | Requiere modo Medicina General (`enabled_specialty_modules == []`); máx. 1 válido por atención (`D61`). |
| UpdateGeneralPhysicalExam | examId | Patch de sistemas, notas y correctionReason. | atenciones read_write | Requiere modo Medicina General; nota prohibida si `not_examined`. |
| InvalidateGeneralPhysicalExam | examId | correctionReason opcional. | atenciones read_write | Anulación terminal `entered-in-error`. |
| RecordPediatricDentalPreventive | recordId nuevo | patientId, encounterId?, recordedAt, cariesRiskLevel, flúor, sellantes FDI, erupción y guías por edad. | especialidad read_write | Protocolo preventivo odontopediátrico tipado sin JSON libre (D42). |
| UpdatePediatricDentalPreventive | recordId | Patch de riesgo, flúor, sellantes FDI, erupción, guías, notas y correctionReason. | especialidad read_write | Conserva historia inmutable por versión. |
| InvalidatePediatricDentalPreventive | recordId | correctionReason opcional. | especialidad read_write | Anulación terminal `entered-in-error`. |
| SetMemberInventoryPermissions | userId miembro | inventoryPermissions{inventoryRead,inventoryUse,inventoryManage} none / granted. | propietario; online | Denegado por defecto (`D44`); invalida capturas/cursores del alcance. |
| SetMemberPermissions | userId miembro | Al menos un bloque parcial opcional: clinicalPermissions, clinicalDocumentPermissions, inventoryPermissions, billingPermissions (cada bloque presente exige ≥1 campo no nulo). | propietario; online | Parche parcial real por campo (preserva los campos omitidos) con normalización jerárquica `D44` sobre `inventoryPermissions` fusionado, en una sola transacción y un único incremento de versión (`D63`). |
| CreateInventoryLocation | locationId nuevo | name, description?. | inventory_manage | Ubicación física de almacenamiento; unicidad por cuenta. |
| UpdateInventoryLocation | locationId | Patch de name y description; versión actual. | inventory_manage | Control optimista con `expectedVersion`. |
| SetInventoryLocationStatus | locationId | status active / inactive; versión actual. | inventory_manage | Archivo lógico sin borrar historial. |
| CreateInventorySupplier | supplierId nuevo | name, phoneCode?, phone?, email?, notes?. | inventory_manage | Proveedor de reposición; teléfono VE opcional emparejado. |
| UpdateInventorySupplier | supplierId | Patch de name, teléfono, email y notes; versión actual. | inventory_manage | Control optimista con `expectedVersion`. |
| SetInventorySupplierStatus | supplierId | status active / inactive; versión actual. | inventory_manage | Archivo lógico sin alterar órdenes previas. |
| CreateInventoryItem | itemId nuevo | name, itemKind, category, countingUnit, minStock, parLevel, currentQty?, cost?, ubicación/proveedor. | inventory_manage | Si `currentQty > 0` inserta `initial_balance` en Kardex. |
| UpdateInventoryItem | itemId | Patch de metadatos, umbrales, proveedor y ubicación; versión actual. | inventory_manage | No muta stock directamente; `reusable_instrument` exige estado operativo. |
| SetInventoryItemStatus | itemId | status active / inactive; versión actual. | inventory_manage | Conserva Kardex e historial. |
| ApplyInventoryTemplate | templateRunId nuevo | profile (general/pediatrics/dentistry), itemCodes?. | inventory_manage | Alta idempotente de ubicaciones y artículos por `templateItemCode`. |
| RecordInventoryUsage | itemId | qty > 0, batchId?, reason?. | inventory_use | Descuento FEFO atómico (`FOR UPDATE`); 409 `INSUFFICIENT_STOCK` si no alcanza. |
| RecordInventoryWaste | itemId | qty > 0, reason, batchId?. | inventory_manage | Merma/descarte con motivo obligatorio en Kardex. |
| RecordInventoryRestockIn | itemId | qty > 0, batchCode?, expiresAt?, unitCost?, costCurrency?, reason?. | inventory_manage | Exige lote/caducidad en `expirable_consumable`; actualiza costo opcional. |
| SetInventoryBatchQuarantine | batchId | quarantined bool, reason?; versión actual. | inventory_manage | Pasa lote entre `active` y `quarantined`. |
| SubmitInventoryCycleCount | countId nuevo | entries[{itemId, countedQty}], reason?. | inventory_use | Conteo cíclico atómico; emite `cycle_count_adjustment` solo ante diferencia real. |
| UpdateInventoryInstrumentStatus | itemId | instrumentStatus, maintenanceNotes?, nextMaintenanceDate?; versión actual. | inventory_manage | Solo `reusable_instrument`; registra bitácora operativa en Kardex. |
| CreateInventoryRestockOrder | orderId nuevo | supplierId?, notes?, lines[{itemId, requestedQty}]. | inventory_manage | Crea orden `draft` con líneas únicas. |
| UpdateInventoryRestockOrder | orderId | Patch de supplierId, notes y lines; versión actual. | inventory_manage | Permitido solo en estado `draft`. |
| MarkInventoryRestockOrderSent | orderId | {}; versión actual. | inventory_manage | Transición `draft` → `sent` con marca de envío. |
| ReceiveInventoryRestockOrder | orderId | lines[{itemId, receivedQty, unitCost?, costCurrency?, batchCode?, expiresAt?}]; versión actual. | inventory_manage | Suma existencias, crea lotes, guarda costo y bloquea re-recepción. |
| CancelInventoryRestockOrder | orderId | reason?; versión actual. | inventory_manage | Transición desde `draft` / `sent` a `cancelled`. |

## 6. Resultados, idempotencia y errores

OperationBatchResult = {results:[OperationResult],correlationId}. OperationResult = {operationId,status,entityVersion:null|int,state:null|proyección_permitida,error:null|ApiError,originalResult:null|resultado_original}. originalResult solo aparece en duplicate y no se anida recursivamente. La versión de estado actual de conflicto no se confunde con versión de resultado original. Posición de una escritura, si se muestra como dato de correlación, nunca es cursor aplicado.

Clave idempotente (accountId,actorUserId,operationId); el dispositivo del primer intento queda como evidencia, no impide recuperar resultado desde nueva instalación del mismo actor autorizada. Huella SHA-256 de JSON canónico UTF-8 con claves ordenadas, separación compacta, formatos tipados del envoltorio y payload y todos los campos semánticos. No incluir el token, correlación ni dispositivo de transporte. Cambiar payload, acción, versión esperada, dependencias o tiempo local de una misma operación es conflicto de contenido. En altas y acciones completas, campos ausentes opcionales se normalizan a los valores documentados antes de la huella. En parches `Update…` y `CorrectPatientMeasurement`, la huella conserva los campos presentes: omisión y `null` difieren cuando la escritura les da efectos distintos. Un recibo anterior de `CorrectPatientMeasurement` cuya huella antigua coincida devuelve `duplicate` para cualquiera de las variantes ambiguas, sin repetir efectos; no es posible reconstruir el payload original. Payload inválido se canoniza como JSON recibido para conservar su rechazo, sin aplicar coerciones silenciosas.

Efecto, versiones, historia pertinente, auditoría, recibo y cambios se confirman juntos. Rechazo definitivo autorizado puede guardar solo recibo/auditoría, sin cambio de negocio. Fallo temporal revierte y permite reintentar la misma clave, sin reservarla definitivamente. Si se requiere rollback de una restricción, la coordinación conserva el resultado de rechazo en el límite acordado; nunca confirma parte del efecto. Un reintento reautoriza antes de consultar el recibo.

Resultado completo al menos 90 días. Después se retira state/error detallado y se conserva clave/huella/resultado mínimo; resultado vencido 410 RESULT_EXPIRED, nunca nueva ejecución. No decidir caducidad por fecha del UUID ni occurredAtLocal. La misma clave con otra huella sigue siendo IDEMPOTENCY_CONFLICT. Intención no enviada antes puede evaluarse de nuevo con permiso y versión actuales; el consumidor no crea otra identidad para repetir un efecto desconocido.

ApiError = {code,message,correlationId,details:[]}; details solo ubicaciones de campo/códigos seguros, no token, valor personal, SQL o traza. Error HTTP 422 usa esa forma, no incluye input personal. Mensaje humano no es clave contractual.

| HTTP / resultado | Código / condición |
|---|---|
| 200 / accepted | Efecto y resultado confirmados. |
| 200 / duplicate | Resultado original recuperado; un rechazo no se convierte en aceptación. |
| 200 / conflict | VERSION_CONFLICT, SLOT_UNAVAILABLE, IDEMPOTENCY_CONFLICT. |
| 200 / rejected | VALIDATION_ERROR, INVALID_STATE_TRANSITION, NO_CHANGES, COMPLETENESS_CONFLICT, DEPENDENCY_FAILED, UNSUPPORTED_OPERATION o regla de negocio. |
| 200 / retryable_failure | TEMPORARY_FAILURE, DEPENDENCY_UNAVAILABLE o dependencia temporal; sin efecto confirmado. |
| 401 | AUTHENTICATION_REQUIRED / credencial inválida o revocada. |
| 403 | PERMISSION_DENIED / dispositivo no habilitado o acción no permitida en ámbito conocido. |
| 404 | NOT_FOUND para objeto no visible o inexistente; no revela otra cuenta. |
| 409 | Rechazo de aceptación de invitación (`INVALID_STATE_TRANSITION`, `NO_CHANGES`, `IDEMPOTENCY_CONFLICT`) o conflicto de idempotencia en carga multipart `POST A/patients/{patient_id}/report-attachments` (`IDEMPOTENCY_CONFLICT`). Los conflictos del lote conservan HTTP 200 y resultado por operación. |
| 410 | CURSOR_EXPIRED, SNAPSHOT_EXPIRED, SNAPSHOT_SCOPE_CHANGED, RESULT_EXPIRED; recuperación explícita. |
| 413 | REQUEST_TOO_LARGE, antes de efectos. Límites HTTP en tres niveles: `1 MB` general (`MAX_BODY_BYTES`), `6 MB` para evidencias de `billing`/`subscriptions` (`MAX_EVIDENCE_BODY_BYTES`) y hasta `15 MiB` de archivo (`MAX_ATTACHMENT_BYTES`, techo multipart de `16 MiB` vía `MAX_ATTACHMENT_BODY_BYTES`) para `POST A/patients/{patient_id}/report-attachments`. |
| 422 | VALIDATION_ERROR estructural antes de procesar lote; en carga multipart `report-attachments`, además `SHA256_MISMATCH` y `INVALID_ATTACHMENT_CONTENT`. |
| 429 | RATE_LIMITED con Retry-After; antes de procesar. |
| 503 | DEPENDENCY_UNAVAILABLE / TEMPORARY_FAILURE antes de aceptación o sin resultado conocido. |

Desconocer si hubo commit no permite declarar rechazo definitivo: consultar/reintentar la misma identidad. En esta etapa no hay proveedores externos de efectos de negocio.

## 7. Descarga y recuperación

ChangePage = {groups:[ChangeGroup],nextCursor,hasMore}. ChangeGroup = {groupId,operationId,changes:[{entityType,entityKey,entityVersion,changeKind:upsert|remove,state}],acceptedAt}. state es proyección autorizada, no fila SQL arbitraria. La posición interna del grupo no es secuencia asignada antes del commit. Filtrar audiencia no impide avanzar sobre grupos invisibles al usuario; no se devuelve su contenido.

La descarga examina hasta 100 grupos confirmados por petición, sin dividirlos; hasMore indica si quedan grupos aunque sean invisibles. El cursor HMAC queda ligado a contrato, cuenta, usuario, dispositivo, audiencia, época y ventana capturada. Vence a los 90 días de emisión; una descarga válida emite la siguiente posición con nuevo plazo, sin prolongar la retención del journal. Firma inválida, posición futura, alcance distinto o posición anterior a frontera-1 devuelven CURSOR_EXPIRED. La clave API_SYNC_SIGNING_KEY debe ser secreta, tener al menos 32 caracteres y ser igual en todos los procesos; sin configuración la descarga/captura devuelve 503.

Orden de aceptación: controles de usuario/credencial, profesionales, pacientes y cuentas, cada conjunto ordenado por identificador; luego filas de negocio/recibo. Releer tras esperas y reiniciar si cambia conjunto. Todo escritor que afecta una proyección de cuenta bloquea su account_sync_heads hasta commit; incremento transaccional por operación. Un cambio con varias entidades ocupa un grupo y no se corta al paginar. Para globales permitidos se coordinan las cuentas afectadas en el mismo orden, con bloqueo previo del profesional/paciente que estabiliza sus referencias. Estado aceptado y proyección/versiones se conservan juntos.

Audiencia de change_log: members para datos operativos visibles a ambos roles; owner para catálogo privado no ofrecido y equipo/auditoría administrativa si corresponde. Snapshots y páginas aplican la misma audiencia. Ofertar un servicio publica la proyección mínima para miembros, nunca acceso al resto del catálogo. La época de acceso cambia al cambiar pertenencias o autorizaciones, invalidando capturas/cursores de ámbito antiguo; respuesta permite recuperar desde nueva vista sin filtrar datos.

SnapshotRequest = {appointmentsFrom?:date,appointmentsUntil?:date,includeClinical=false}. Valores por defecto: hoy local menos 30 días y hoy más 181 días como límite exclusivo, incluyendo el día hoy+180. Ventana máxima 366 días. SnapshotResponse = {snapshotId,accountId,contractVersion,modelRevision,window,baseCursor,expiresAt,itemCount,clinicalSections=[]}. SnapshotPage = PaginatedResponse<SyncItem> = {items:[SyncItem],total}. SyncItem identifica entityType,entityKey,entityVersion y state tipado. El total y itemCount solo cuentan elementos permitidos de esa captura.

Capturar bajo REPEATABLE READ en una sola lectura/materialización, sin red dentro, datos y baseCursor de esa vista. No mantener transacción entre peticiones; almacenar temporal con vencimiento de 15 minutos. Cualquier cambio de acceso invalida la captura; solo creador/dispositivo autorizado la descarga. Sus elementos se ordenan por la posición materializada única; page/shows aplica LIMIT/OFFSET a ese conjunto inmutable. Repetir snapshot, page y shows devuelve los mismos elementos mientras siga vigente y autorizado. DELETE solo libera derivado temporal; no borra pendientes locales ni crea cambio de negocio.

SnapshotResponse.window incluye las fechas locales, timeZone y límites UTC startsAt/endsAt resueltos al crear. La captura y el cursor firmado conservan esos valores aunque después cambie la zona de la cuenta. No recalcular el alcance de una página o delta desde el estado nuevo de la cuenta; otra ventana requiere nueva captura explícita.

Contenido: datos administrativos operativos de cuenta; fichas activas y draft; contactos y vínculos pertinentes; servicios ofrecidos, reglas/excepciones/bloqueos de ventana; citas que intersectan ventana e historia de esas citas; referencias inactivas necesarias para interpretarlas. Propietario incluye catálogo propio no ofrecido y metadatos de equipo permitidos; asistente no. No copia historia de citas fuera de ventana ni datos de otras cuentas. Las consultas online de historia no cambian el cursor. Una proyección de ocupación global solo expresa indisponibilidad, sin cita/paciente/motivo ajeno.

La historia viaja como appointment_history, con la misma clave de cita y su versión, junto a la proyección appointment. Contiene las entradas hasta esa versión, leídas de historia funcional inmutable; no añade recibos ni reescribe grupos persistidos. Snapshot y delta aplican el mismo criterio. Al salir de ventana se retiran cita e historia del consumidor, sin borrar sus filas funcionales. Los límites UTC de fechas locales usan AT TIME ZONE de PostgreSQL, incluida su regla para medianoches ambiguas, y quedan fijos tras crear la captura.

Cambios fuera de ventana siguen avanzando posición autorizada; cuando una cita deja de pertenecer a la vista emitir remove (retirada de ventana, no borrado real). Cambiar ventana exige nueva captura, conservando Outbox/intentiones del consumidor. Solo el consumidor aplica página y cursor juntos en su SQLite; aquí no se implementa Rust.

Retener grupos completos y resultados completos al menos 90 días desde aceptación; conservar frontera de retención y recibo mínimo. Cursor anterior a la frontera obliga nuevo snapshot. No purgar historia funcional o auditoría en esta etapa. Mantenimiento elimina temporales/resultados vencidos en lotes pequeños, sin borrar el recibo que evita repetir efectos.

El mantenimiento administrativo existente procesa hasta 500 resultados, 100 grupos consecutivos de una cuenta y 100 capturas vencidas por ejecución. El rol operativo no retira resultados ni journal. El recibo mínimo conserva clave, huella, estado y versión; repetir la misma intención vencida devuelve RESULT_EXPIRED y cambiar su contenido conserva IDEMPOTENCY_CONFLICT. SNAPSHOT_EXPIRED y SNAPSHOT_SCOPE_CHANGED exigen otra captura explícita; ningún error permite repetir un efecto con otra identidad de operación.

Una captura ya liberada o retirada físicamente devuelve 404, igual que una captura ajena o un ID inexistente; no se conserva un registro adicional para revelar su existencia. Mientras exista y pertenezca al creador autorizado, el servidor distingue vencimiento y cambio de época con sus errores 410.

## 8. Canal de avisos

T31 implementa GET A/sync/events con query cursor obligatorio, validado igual que GET changes. No acepta page/shows ni sustituye ese cursor por Last-Event-ID. Los errores de entrada/acceso ocurren antes de abrir HTTP 200: 401/403/404, 410 CURSOR_EXPIRED, 422, 429 CONNECTION_LIMIT y 503 DEPENDENCY_UNAVAILABLE. La clave de firma es la misma de descarga/capturas.

changes_available entrega {accountId,cursor}. Ese cursor conserva la posición aplicada que dio el cliente, ventana y época; no salta al head que provocó el aviso. El id SSE contiene la posición observada solo como referencia. heartbeat entrega {serverTime}; access_revoked no contiene data y cierra el stream. El cliente conserva su cursor aplicado tras cada descarga y lo usa al volver a conectar.

El límite de dos conexiones rige entre procesos mediante registros con plazo de 45 segundos renovados al revalidar. No mantiene sesiones SQL por cliente. El listener usa una conexión dedicada por proceso; confirma LISTEN y despierta a los streams tras cada recuperación para releer el journal. Cada stream agrupa avisos pendientes en un único hint por cuenta; un envío de red que tarda más de tres segundos provoca desconexión. La preparación devuelve 503 mientras falta el listener; las rutas de datos siguen disponibles.

GET A/sync/events usa EventSourceResponse/ServerSentEvent de FastAPI instalado; no nueva biblioteca SSE. Emite changes_available con cursor de referencia para solicitar datos, access_revoked sin datos y heartbeat con tiempo del servidor. Heartbeat cada 15 s y revisión de posición/acceso. Reconexión sugerida 3 s; Last-Event-ID no prueba aplicación ni permite saltar descarga.

LISTEN/NOTIFY por proceso, conexión dedicada de escucha, payload mínimo de cuenta/posición sin pacientes. Primero confirmar LISTEN, después comprobar journal; al recuperar listener comparar de nuevo. NOTIFY se registra en la misma transacción y se entrega tras commit. Si se pierde la señal, posición persistida más reconexión/heartbeat recuperan. No es cola durable ni prueba de entrega externa única.

No mantener sesión SQL por conexión SSE. Revalidar al emitir y en heartbeat con transacción breve; revocación avisa/cierra, futuro intercambio rechaza. Máximo dos conexiones por dispositivo y cuenta; buffer de aviso agrupable por cuenta, capacidad uno para hint pendiente. Consumidor lento se desconecta y recupera por cursor; no bloquear aceptación por red del cliente. Listener perdido implica preparación degradada y recuperación, no pérdida del registro.

Objetivo local: p95 de commit a aviso menor de dos segundos con diez conexiones y dos procesos de API, sobre datos ficticios. Registrar configuración y medidas; no promesa de producción. API sirve páginas aunque el canal de avisos se recupere, pero preparación informa la degradación esencial conforme al plan.

## 9. Ejemplo ficticio y comprobación

Ejemplo de creación (el actor/dispositivo proceden del token, no del JSON):

```json
{"operations":[{"operationId":"019a1234-0000-7000-8000-000000000001","contractVersion":1,"action":"CreateAppointment","entityKey":"019a1234-0000-7000-8000-000000000002","expectedVersion":0,"payload":{"patientId":"019a1234-0000-7000-8000-000000000003","professionalId":"019a1234-0000-7000-8000-000000000004","serviceId":"019a1234-0000-7000-8000-000000000005","startsAt":"2026-10-26T13:00:00Z","endsAt":"2026-10-26T13:45:00Z"},"dependsOn":[]}]}
```

La API acepta solo si existen las referencias autorizadas, completas y operativas y el intervalo está libre. El ejemplo es de formato; no demuestra una ruta ni datos creados.

Matriz futura: OIDC emisor/audiencia/ID token; token/dispositivo/miembro revocados; invitación ajena/vencida/usada; lecturas/errores/resultados/páginas de otra cuenta; duplicado concurrente y cuerpo distinto; respuesta perdida; dependencia fallida y lote independiente; menor y cumpleaños 18; responsables compartidos y completitud; servicio ajeno y duración conservada; medianoche/zona ambigua; cita simultánea y cita frente a bloqueo; versión antigua y transición inválida; historia futura/hueco/reescritura; commits invertidos y grupos completos; snapshot concurrente y frontera; vencimiento 90 días; SSE dos procesos/caída/consumidor lento/revocación; secretos y PII ausentes de logs. Estas pruebas se ejecutan en las tareas del plan, no en C01.

Fuentes de API ya contrastadas durante planificación: [lifespan](https://fastapi.tiangolo.com/advanced/events/), [SSE](https://fastapi.tiangolo.com/tutorial/server-sent-events/), [HTTPX y lifespan en pruebas](https://fastapi.tiangolo.com/advanced/async-tests/), [SQLAlchemy 2.1 async](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html), [NOTIFY](https://www.postgresql.org/docs/18/sql-notify.html), [LISTEN](https://www.postgresql.org/docs/18/sql-listen.html), [Keycloak OIDC](https://www.keycloak.org/securing-apps/oidc-layers). Volver a comprobar versión y patrón antes de codear; no se instalan dependencias en este bloque.


## 10. Diseño clínico de etapa 1 para revisión C01

Perfil, cambios de nacimiento, condiciones, alergias/intolerancias, permisos, resultados y descarga clínica están disponibles en el servidor para revisión C07. Los esquemas Pydantic de `clinical_records`, `accounts`, `patients` y `sync` son la fuente ejecutable; esta sección explica su comportamiento y no crea otra definición. Se conserva `contractVersion=1`; la publicación actual es `modelRevision=api-v1.3`.

### 10.1 Acceso clínico

Tres niveles independientes por pertenencia: `clinicalProfile`, `conditions`, `allergies`, cada uno `none`, `read` o `read_write`. El propietario tiene acceso efectivo completo y no puede retirárselo mediante esta operación. Asistentes existentes/nuevos empiezan con `read_write`; solo el propietario los configura, online y con la versión de pertenencia. Desactivar/reactivar no reinicia niveles.

- `none`: sin datos, resúmenes, historias, resultados o descargas de esa sección.
- `read`: consulta actual/historia y recuperación del estado vigente; no escrituras ni reintentos de escritura.
- `read_write`: lectura y acciones de esa sección.
- La recuperación de un resultado de escritura exige `read_write` vigente en su sección. Configurar permisos exige propietario vigente.
- Nacimiento conserva los permisos administrativos existentes; el nivel de perfil controla sexo al nacer y su historia. La autorización precede a duplicados, resultados, conteos y cuerpos. Un objeto de otra cuenta devuelve 404 como uno inexistente.

`AccessResponse` añade `clinicalPermissions` con los tres niveles efectivos propios. La configuración de otro asistente solo se consulta con la ruta de propietario. Cambiar niveles incrementa versión de pertenencia y `permissionEpoch`, invalida capturas/cursores y cierra SSE mediante la revalidación vigente.

### 10.2 Rutas nuevas

A equivale a `/v1/accounts/{account_id}` y todas exigen token, dispositivo y nivel aplicable. `section` admite `conditions` o `allergies`.

| Método | Ruta | Acceso | Modelo de respuesta / comportamiento |
|---|---|---|---|
| GET | `A/patients/{patient_id}/clinical-profile` | perfil `read`/`read_write` | `ClinicalProfileResponse`; versión 0 sin fila |
| GET | `A/patients/{patient_id}/clinical-profile/history` | perfil `read`/`read_write` | Historia ascendente con `afterVersion` |
| GET | `A/patients/{patient_id}/birth-date-changes` | miembro | Cambios por `patientVersion` ascendente y `afterVersion` |
| GET | `A/patients/{patient_id}/conditions` | condiciones `read`/`read_write` | Lista actual y filtros documentados |
| GET | `A/patients/{patient_id}/conditions/{condition_id}` | condiciones `read`/`read_write` | Detalle de la misma cuenta/ficha |
| GET | `A/patients/{patient_id}/conditions/{condition_id}/history` | condiciones `read`/`read_write` | Historia por versión |
| GET | `A/patients/{patient_id}/allergy-intolerances` | alergias `read`/`read_write` | Lista actual y filtros documentados |
| GET | `A/patients/{patient_id}/allergy-intolerances/{allergy_id}` | alergias `read`/`read_write` | Detalle de la misma cuenta/ficha |
| GET | `A/patients/{patient_id}/allergy-intolerances/{allergy_id}/history` | alergias `read`/`read_write` | Historia por versión |
| GET | `A/patients/{patient_id}/clinical-sections/conditions` | condiciones `read`/`read_write` | Revisión actual |
| GET | `A/patients/{patient_id}/clinical-sections/conditions/history` | condiciones `read`/`read_write` | Historia por versión |
| GET | `A/patients/{patient_id}/clinical-sections/allergies` | alergias `read`/`read_write` | Revisión actual |
| GET | `A/patients/{patient_id}/clinical-sections/allergies/history` | alergias `read`/`read_write` | Historia por versión |

Todas usan `page`/`shows`, `items`/`total`, autorización y filtros antes de contar/paginar. Historial acepta `afterVersion`. Condiciones filtra `clinicalStatus`, `verificationStatus` e `includeEnteredInError`; alergias añade `type`. Por defecto incluye estados vigentes, resueltos y refutados, pero excluye `entered-in-error`; un filtro explícito por ese estado o `includeEnteredInError=true` lo incluye. Las listas no tienen búsqueda global ni orden por texto clínico.

### 10.3 Modelos públicos

Campos comunes:

- Fechas clínicas `ClinicalDate`: cadena `YYYY`, `YYYY-MM`, `YYYY-MM-DD` o nulo en entradas que lo admitan. Conserva precisión y valida calendario/bisiestos. No se serializa como fecha completa ficticia.
- `ClinicalSourceType`: `patient`, `related_person`, `professional`, `external_document`, `unknown`; inicial `unknown`.
- Las respuestas actuales incluyen `createdAt`,`updatedAt`,`version`; historias incluyen contenido resultante, `action`,`actorUserId`,`operationId`,`changedAt`. No devuelven ORM, `accountId` redundante de ruta ni datos de otra cuenta.
- Los parches tienen al menos un campo, ausencia conserva y nulo borra solo campos anulables. Un cambio sin diferencia devuelve `NO_CHANGES` sin versión/historia.

| Modelo | Campos |
|---|---|
| `MemberClinicalPermissionsResponse` | `userId`, `clinicalPermissions{clinicalProfile,conditions,allergies}`, `membershipVersion` |
| `ClinicalProfileResponse` | `patientId`, `sexAtBirth`, `sourceType`, `version`, `birthDate`, `patientVersion`, `ageYears`, `ageAsOf`, `createdAt?`, `updatedAt?` |
| `PatientConditionResponse` | `conditionId`, `patientId`, `name`, `clinicalStatus`, `verificationStatus`, `onsetDate`, `abatementDate`, `sourceType`, `correctionReason`, `createdAt`, `updatedAt`, `version` |
| `PatientAllergyIntoleranceResponse` | `allergyId`, `patientId`, `substance`, `type`, `reactionDescription`, `clinicalStatus`, `verificationStatus`, `onsetDate`, `lastOccurrenceDate`, `sourceType`, `correctionReason`, `createdAt`, `updatedAt`, `version` |
| `ClinicalSectionReviewResponse` | `patientId`, `section`, `informationStatus`, `sourceType`, `reviewedByUserId?`, `reviewedAt?`, `activeCount`, `version`, `createdAt?`, `updatedAt?` |
| `PatientBirthDateChangeResponse` | `changeId`, `patientId`, `previousBirthDate`, `newBirthDate`, `patientVersion`, `actorUserId`, `operationId`, `changedAt` |

`sexAtBirth`: `male`,`female`,`other`,`unknown` o nulo. Perfil ausente devuelve sexo/fuente y marcas nulos, versión 0; no escribe. Edad usa años completos y `ageAsOf` fecha local del servidor en zona de cuenta; nacimiento ausente produce edad nula. Cumpleaños 29 de febrero se alcanza el 1 de marzo en año no bisiesto, como la regla administrativa vigente.

Estados de condición: clínico `active`,`recurrence`,`relapse`,`inactive`,`remission`,`resolved`,`unknown`; verificación `unconfirmed`,`provisional`,`differential`,`confirmed`,`refuted`,`entered-in-error`. Alergia: tipo `allergy`,`intolerance`,`unknown`; clínico `active`,`inactive`,`resolved`; verificación `unconfirmed`,`presumed`,`confirmed`,`refuted`,`entered-in-error`.

`informationStatus`: `not_recorded`,`not_asked`,`unknown`,`none_known`,`has_entries`. Pertinente significa no `refuted` ni `entered-in-error`, incluso resuelto. `activeCount` cuenta condiciones `active`,`recurrence`,`relapse` o alergias `active` dentro de pertinentes. Las listas de resumen no prueban diagnóstico, gravedad ni ausencia clínica.

### 10.4 Acciones por lote

Las acciones de etapa 1 ya figuran en §5; la descarga clínica completa se concretará en T16. Conservan envoltura, huella, `expectedVersion`, idempotencia, resultados y límites existentes. No aceptan actor, cuenta, autor o instante técnico del cliente. Los UUID nuevos proceden del cliente para trabajo offline.

| Acción | `entityKey` | Payload / versión | Permiso y regla |
|---|---|---|---|
| `SetPatientSexAtBirth` | `patientId` | `sexAtBirth`, `sourceType`; perfil versión actual o 0 | perfil `read_write`; primera exige valor no nulo |
| `CreatePatientCondition` | `conditionId` nuevo | `patientId`, nombre, estados, fechas y fuente | condiciones `read_write`; no admite `entered-in-error` inicial |
| `UpdatePatientCondition` | `conditionId` | Patch y versión actual | condiciones `read_write`; no anula por patch |
| `InvalidatePatientCondition` | `conditionId` | `correctionReason` y versión actual | condiciones `read_write`; anulación terminal |
| `CreatePatientAllergyIntolerance` | `allergyId` nuevo | `patientId`, sustancia, tipo, reacción, estados, fechas y fuente | alergias `read_write`; no admite `entered-in-error` inicial |
| `UpdatePatientAllergyIntolerance` | `allergyId` | Patch y versión actual | alergias `read_write`; no anula por patch |
| `InvalidatePatientAllergyIntolerance` | `allergyId` | `correctionReason` y versión actual | alergias `read_write`; anulación terminal |
| `SetPatientClinicalSectionReview` | `patientId` | `section`, `informationStatus`, fuente; revisión actual o 0 | `read_write` de la sección indicada |
| `SetMemberClinicalPermissions` | `userId` | Tres niveles y versión de pertenencia | propietario, online |

Crear el primer registro pertinente cambia revisión a `has_entries`; añadir más no crea otra revisión si ya tiene ese estado. Anular/refutar el último cambia a `unknown`. Confirmar `has_entries` sin diferencias devuelve `NO_CHANGES`; para dejar constancia de una nueva revisión se requiere un cambio de fuente u otro dato permitido, sin fabricar versiones repetidas. Altas, anulaciones y revisiones se coordinan por ficha para impedir ausencia conocida concurrente con un alta.

Una fecha de inicio completamente posterior al día local se rechaza. Un fin inequívocamente anterior al inicio se rechaza; si la precisión no decide el orden se conserva. La fecha de aceptación no sustituye fechas clínicas. `refuted` excluye del resumen vigente pero no es anulación por error; `entered-in-error` solo se asigna por la acción terminal.

### 10.5 Descarga, aceptación y auditoría

`SnapshotRequest` añade `includeClinical=false`. Cuando es verdadero, la captura materializa solo secciones legibles y registra `clinicalSections` subconjunto de `profile`,`conditions`,`allergies`; vacío conserva la forma y contenido anteriores. `SnapshotResponse` expone ese conjunto y el cursor firmado lo conserva. Cursores anteriores equivalen a `includeClinical=false`.

Nuevas proyecciones `patient_clinical_profile`, `patient_condition`, `patient_allergy_intolerance`, `patient_clinical_section_review`: último estado, incluidos resueltos, refutados y anulados; no tablas de historial. Ficha/nacimiento y demás referencias administrativas necesarias siguen las reglas existentes; también se reúnen pacientes referenciados por clínica aunque estén inactivos/completos y sin citas en la ventana. Condiciones/alergias no se filtran por ventana de citas. Audiencias cerradas `clinical_profile`,`clinical_conditions`,`clinical_allergies` se comprueban antes de validar/entregar proyecciones; un consumidor que no solicita clínica nunca las recibe. Los grupos invisibles permiten avanzar sin cuerpos.

Cambio de niveles o época exige otra captura; SSE cierra el alcance anterior. Esto no promete borrado remoto de datos ya descargados. No se habilita consumo clínico mientras procesos antiguos sigan activos.

Cada operación conserva efecto, historias/revisión derivada, auditoría, recibo y grupo en una transacción. El recibo clínico persiste `clinical_section`; duplicados y GET exigen `read_write` vigente en esa sección antes de entregar resultados o conflictos informativos. Lecturas clínicas correctas, recuperaciones de resultados, capturas, páginas y deltas con clínica registran actor, dispositivo, cuenta, paciente/objeto o sección, acción, resultado, correlación e instante. No registran nombres, sustancias, reacciones, filtros clínicos, cuerpos o cursores. Si falla esa evidencia, la lectura no entrega datos y devuelve el fallo temporal común; SSE no audita heartbeats.

Las fechas parciales usan biblioteca estándar y validadores del proyecto. Las rutas declaran `response_model` y retorno real; proyecciones se validan antes de commit. Fuentes oficiales: [FastAPI response models](https://fastapi.tiangolo.com/tutorial/response-model/), [Pydantic 2.14.1 validators](https://github.com/pydantic/pydantic/blob/v2.14.1/docs/concepts/validators.md), [PostgreSQL 18 constraints](https://www.postgresql.org/docs/18/ddl-constraints.html), [SQLAlchemy 2.1 transactions](https://docs.sqlalchemy.org/en/21/orm/session_transaction.html) y FHIR R5 enlazado en el plan.

## 11. Diseño clínico de etapa 2 para C01

Diseño futuro de [P-20261116-02-clinical-routine](../tasks/P-20261116-02-clinical-routine/plan.md), no implementado. Conserva `contractVersion=1`; `modelRevision=api-v1.3` se publicará solo al completar T26. Los modelos Pydantic reales seguirán siendo la fuente de los artefactos; esta sección fija comportamiento, nombres y campos sin editar generados.

### 11.1 Forma común

Todas las rutas nuevas están bajo `A/patients/{patient_id}`, exigen token, dispositivo y permiso de la sección. JSON camelCase, `page`/`shows`, `items`/`total`, autorización/filtros antes de contar/paginar y orden estable. Historias usan versión ascendente y `afterVersion`. Detalles/lecturas de objeto ajeno devuelven la misma ausencia que uno inexistente.

Respuestas actuales incluyen `patientId`, `recordStatus`, `correctionReason`, `createdAt`, `updatedAt`, `version` y su ID propio. No repiten `accountId`. Historias contienen el contenido resultante, `action`, `actorUserId`, `operationId`, `changedAt`. El actor procede del contexto; los instantes técnicos no se aceptan como autoridad del cliente.

Parches conservan campos ausentes, admiten null solo en campos anulables, exigen al menos un campo y devuelven `NO_CHANGES` sin crear versión. Crear usa UUID nuevo y `expectedVersion=0`; actualizar/corregir/anular usa la versión actual. `capturedAtLocal` es dato reportado. En atenciones/mediciones, el instante del hecho usa el campo explícito, luego `occurredAtLocal` de la envoltura o reloj del servidor. Un instante futuro se rechaza. Vacunas/antecedentes conservan `ClinicalDate` parcial sin hora ficticia.

### 11.2 Rutas y lecturas

| Recurso | Rutas GET bajo `A/patients/{patient_id}` | Acceso, filtros y orden |
|---|---|---|
| Atenciones | `/encounters`; `/encounters/{encounter_id}`; `/encounters/{encounter_id}/history`; `/last-visit` | `encounters`; lista `recordStatus`, rango `[from,until)`; orden `(occurredAt,id)`; última visita devuelve `encounterId`,`occurredAt`,`scope=account`, todos nulos salvo scope si no hay atención válida |
| Notas | `/notes`; `/notes/{note_id}`; `/notes/{note_id}/history` | `notes`; `recordStatus`, `encounterId`; orden `(createdAt,id)` |
| Mediciones | `/measurements`; `/measurements/{measurement_id}`; `/measurements/{measurement_id}/history`; `/measurements/summary` | `measurements`; `kind`,`recordStatus`, rango de `measuredAt`; orden `(measuredAt,id)`; resumen por tipo solo válidos |
| Vacunas | `/immunizations`; `/immunizations/{immunization_id}`; `/immunizations/{immunization_id}/history` | `immunizations`; `recordKind`,`recordStatus`; orden `(occurrenceDate,id)` |
| Antecedentes | `/antecedents`; `/antecedents/{antecedent_id}`; `/antecedents/{antecedent_id}/history` | `antecedents`; `category`,`recordStatus`; orden `(createdAt,id)` |
| Historial | `/clinical-history` | Permiso por fuente; `sections`,`entryTypes`,`recordStatus`,`from`,`until`; filtra secciones antes de total/página y ordena `(sortKey,entryType,entryId)` |

Las listas ordinarias excluyen `entered-in-error`; solo el filtro explícito lo incluye. `from`/`until` se aplica al tiempo clínico cuando existe y a la referencia documentada en otro caso, sin completar fechas parciales. El resumen de mediciones devuelve una entrada por cada tipo con toma válida; una toma corregida solo aporta su versión actual.

`ClinicalHistoryEntry` contiene `entryType`,`entryId`,`sourceSection`,`occurredAt`,`occurrenceDate`,`datePrecision`,`acceptedAt`,`entityVersion`,`recordStatus`; no contiene cuerpo, nombre, sustancia o valor. Cada referencia se resuelve por la ruta de su fuente y vuelve a autorizar. `LastVisitResponse` se limita a la referencia e instante, sin contenido de atención.

### 11.3 Modelos públicos

| Modelo | Campos específicos además de los comunes |
|---|---|
| `PatientEncounterResponse` | `encounterId`,`appointmentId`,`attendingProfessionalId`,`assistantUserId`,`occurredAt`,`endedAt`,`capturedAtLocal`,`reason`,`reasonSourceType`,`historyPresentIllness`,`findings`,`assessment`,`indications` |
| `PatientNoteResponse` | `noteId`,`encounterId`,`body`,`capturedAtLocal` |
| `PatientMeasurementResponse` | `measurementId`,`encounterId`,`kind`,`measuredAt`,`capturedAtLocal`,`method`,`bodySite`,`value`,`systolicValue`,`diastolicValue`,`unit`,`ageYears`,`ageAsOf`,`patientVersion` |
| `PatientImmunizationResponse` | `immunizationId`,`encounterId`,`vaccineName`,`occurrenceDate`,`recordKind`,`sourceType`,`capturedAtLocal`,`productName`,`doseDescription`,`lotNumber`,`route`,`bodySite`,`locationText`,`administratorName` |
| `PatientAntecedentResponse` | `antecedentId`,`encounterId`,`category`,`content`,`relatedPersonDescription`,`occurrenceDate`,`sourceType`,`capturedAtLocal` |
| `MeasurementSummaryResponse` | `patientId`,`items` de última toma por tipo; cada item es `PatientMeasurementResponse` |
| `LastVisitResponse` | `encounterId`,`occurredAt`,`scope=account` |
| `ClinicalHistoryEntry` | Referencias, tiempos, precisión, versión y estado indicados en §11.2 |

Los valores numéricos se serializan como números decimales JSON sin NaN/infinito ni formato regional. `blood_pressure` admite un componente nulo y `value` nulo; los demás tipos exigen `value` y componentes nulos. Unidad y tipo no se cambian por corrección. `ageYears`,`ageAsOf`,`patientVersion` se derivan del nacimiento en la fecha local de `measuredAt`; nacimiento ausente da edad nula y no se persiste el derivado.

`ClinicalPermissions` añade `encounters`,`notes`,`measurements`,`immunizations`,`antecedents`. `MemberClinicalPermissionsResponse` y `AccessResponse` los incluyen al publicar el contrato. Las respuestas de historia añaden el sufijo `HistoryResponse` al modelo actual correspondiente.

### 11.4 Quince acciones nuevas

Todas conservan envoltura, huella, idempotencia, permiso vigente, alcance persistido en recibo, auditoría y grupo. Los UUID nuevos proceden del cliente. No aceptan autor/cuenta/aceptación del payload.

| Acción | `entityKey` | Payload | Permiso / regla |
|---|---|---|---|
| `CreatePatientEncounter` | `encounterId` nuevo | `patientId`,`appointmentId?`,`attendingProfessionalId`,`assistantUserId?`,`occurredAt?`,`endedAt?`,`capturedAtLocal?`,`reason?`,`reasonSourceType=unknown`,`historyPresentIllness?`,`findings?`,`assessment?`,`indications?` | `encounters read_write`; sin cierre; varias por cita |
| `UpdatePatientEncounter` | `encounterId` | Patch de tiempos/captura/contenido/fuente/`correctionReason` | Igual; no cambia ficha/cita/profesional; anulación aparte |
| `InvalidatePatientEncounter` | `encounterId` | `correctionReason?` | Igual; `entered-in-error` terminal |
| `CreatePatientNote` | `noteId` nuevo | `patientId`,`encounterId?`,`body`,`capturedAtLocal?` | `notes read_write`; sin efecto clínico derivado |
| `UpdatePatientNote` | `noteId` | Patch de `body`,`capturedAtLocal`,`correctionReason` | Igual; no cambia ficha/atención |
| `InvalidatePatientNote` | `noteId` | `correctionReason?` | Igual; terminal |
| `RecordPatientMeasurement` | `measurementId` nuevo | `patientId`,`encounterId?`,`kind`,`measuredAt?`,`capturedAtLocal?`,`method?`,`bodySite?`,`value?`,`systolicValue?`,`diastolicValue?`,`unit` | `measurements read_write`; forma/unidad/rango cerrados |
| `CorrectPatientMeasurement` | `measurementId` | Patch de tiempo/captura/método/sitio/valores/`correctionReason` | Igual; no cambia ficha/tipo/unidad |
| `InvalidatePatientMeasurement` | `measurementId` | `correctionReason?` | Igual; terminal |
| `RecordPatientImmunization` | `immunizationId` nuevo | `patientId`,`encounterId?`,`vaccineName`,`occurrenceDate`,`recordKind=unknown`,`sourceType=unknown`,`capturedAtLocal?` y siete detalles opcionales de §11.3 | `immunizations read_write`; `administered_here` exige atención válida |
| `UpdatePatientImmunization` | `immunizationId` | Patch de vacuna/fecha/tipo/fuente/captura/detalles/`correctionReason` | Igual; no cambia ficha/atención |
| `InvalidatePatientImmunization` | `immunizationId` | `correctionReason?` | Igual; terminal |
| `CreatePatientAntecedent` | `antecedentId` nuevo | `patientId`,`encounterId?`,`category`,`content`,`relatedPersonDescription?`,`occurrenceDate?`,`sourceType=unknown`,`capturedAtLocal?` | `antecedents read_write`; `family` exige persona relacionada |
| `UpdatePatientAntecedent` | `antecedentId` | Patch de contenido/persona/fecha/fuente/captura/`correctionReason` | Igual; no cambia ficha/atención/categoría |
| `InvalidatePatientAntecedent` | `antecedentId` | `correctionReason?` | Igual; terminal |

`SetMemberClinicalPermissions` acepta las ocho secciones. En payloads anteriores, las cinco omitidas se normalizan a `read_write` antes de huella/ejecución. La configuración conserva versiones, época, recibo, auditoría y journal juntos.

### 11.5 Permisos, auditoría y transacción

Cada nivel es independiente: `none` excluye lecturas, historias, resúmenes, resultados y descarga; `read` permite lecturas y excluye escrituras/reintentos; `read_write` permite ambos. Última visita exige `encounters`. El historial no tiene permiso global: filtra por `source_section` antes de contar/paginar y cada detalle vuelve a autorizar. La autorización precede a duplicados y resultados.

Escrituras conservan efecto, historia, timeline, auditoría, recibo y grupo en una transacción. Lecturas de recursos, historias, última visita, historial, resultados, capturas, páginas y deltas clínicos registran actor, dispositivo, cuenta, objeto/sección, acción, resultado, correlación e instante. No guardan motivos, cuerpos, valores, nombres, filtros o cursores. Si falla la evidencia, no se entregan datos.

### 11.6 Captura, delta y compatibilidad

`includeClinical=false` conserva capturas sin clínica. Con `true`, incluye todas las secciones legibles de Etapas 1 y 2 y `clinicalSections` amplía su conjunto cerrado. Cursores/recibos/audiencias conservan ese alcance; cambiar permisos exige nueva captura y cierra SSE anterior.

La captura de Etapa 2 contiene atenciones válidas actuales y vínculos, versión actual válida de notas/antecedentes, todas las tomas válidas y vacunas válidas actuales. No incluye historias de versiones, timeline derivado ni adjuntos. Incluye referencias administrativas necesarias, incluso pacientes inactivos/completos y profesionales necesarios. Ningún hecho se filtra por ventana de citas.

El delta publica correcciones con la versión actual y anulaciones como `entered-in-error`; una captura posterior no incluye la entrada inválida. Los grupos invisibles permiten avanzar sin contenido. La retención de 90 días no borra hechos/historias. No se promete borrado de copias descargadas ni aplicación atómica en SQLite sin prueba del consumidor.

OpenAPI, esquemas, ejemplos y manifiesto se generan desde la app real con `modelRevision=api-v1.3`. Los recuentos proceden del catálogo real, no de cifras fijas. `contractVersion=1` se conserva.

## Compatibilidad de normalización de autorización · T03

La [correspondencia de acceso](access-design.md#correspondencia-para-normalizar-autorización--t03--2026-11-17) fija acciones/reglas/audiencias internas sin duplicar estos modelos HTTP. Se conservan role, allowedActions (incluido orden y las dos posiciones de SetPatientClinicalSectionReview), clinicalPermissions, permissionEpoch, defaults, rutas, estados y recuperación. contractVersion=1 y modelRevision=api-v1.3 no cambian. La excepción autorizada AU-32 deniega GET de un recibo clínico histórico sin sección antes de leer su resultado; no cambia el rechazo ya aplicado al reintento ni añade migración.

## 12. Diseño clínico de etapa 3 para C03

Diseño de [P-20261117-05-clinical-stage-3](../tasks/P-20261117-05-clinical-stage-3/plan.md), no implementado al redactarse. Conserva `contractVersion=1`; `modelRevision=api-v1.4` se publicará solo al completar la fase de contratos. Las reglas funcionales proceden de [patient-clinical-record.md §4.3.1](patient-clinical-record.md) y [database-schema.md §§12–14](database-schema.md). Prescripción/récipes, PDF de esos documentos, QR y su acceso del paciente permanecen en P-20261117-04 y no aparecen aquí.

### 12.1 Forma común

Conserva la forma de §11.1: rutas bajo `A/patients/{patient_id}`, token/dispositivo/permiso de sección, camelCase, `page`/`shows`, `items`/`total`, filtros antes de contar, orden estable, historias con `afterVersion`, objeto ajeno = ausencia. Fechas clínicas parciales usan `ClinicalDate` (`YYYY`,`YYYY-MM`,`YYYY-MM-DD`); `recordStatus`, `correctionReason`, `version`, envoltura, huella, idempotencia y `NO_CHANGES` se conservan. Parches: ausencia se conserva, null solo en anulables, al menos un campo.

Reglas propias: la revisión de medicación (`ReviewPatientDeclaredMedication`) y la evaluación de objetivo (`EvaluateCarePlanGoal`) son acciones propias, no parches; completar una acción (`CompleteCarePlanAction`) no evalúa objetivos. Corregir un informe (`CorrectDiagnosticReport`) es acción propia que versiona el informe y sustituye sus resultados vigentes en la misma aceptación. Las subcolecciones de plan (objetivos/acciones/revisiones) usan rutas anidadas y heredan el permiso `care_plans`.

### 12.2 Rutas y lecturas

| Recurso | Rutas GET bajo `A/patients/{patient_id}` | Acceso, filtros y orden |
|---|---|---|
| Medicación declarada | `/declared-medications`; `/declared-medications/{medication_id}`; `/declared-medications/{medication_id}/history` | `declared_medications`; `recordStatus`,`reviewStatus`,`sourceType`; orden `(createdAt,id)` |
| Planes de cuidados | `/care-plans`; `/care-plans/{plan_id}`; `/care-plans/{plan_id}/history`; `/care-plans/{plan_id}/goals`; `/care-plans/{plan_id}/goals/{goal_id}`; `/care-plans/{plan_id}/actions`; `/care-plans/{plan_id}/actions/{action_id}`; `/care-plans/{plan_id}/reviews`; `/care-plans/{plan_id}/reviews/{review_id}`; historia por cada subrecurso | `care_plans`; planes filtran `planStatus`,`recordStatus`; objetivos `goalKind`,`evaluationStatus`; acciones `completionStatus`; revisiones orden `(reviewedAt,id)`; subcolecciones orden `(createdAt,id)` |
| Informes | `/diagnostic-reports`; `/diagnostic-reports/{report_id}`; `/diagnostic-reports/{report_id}/history`; `/diagnostic-reports/{report_id}/results`; `/report-attachments/{attachment_id}`; `/report-attachments/{attachment_id}/content` | `diagnostic_reports`; informes filtran `reportKind`,`reportStatus`,`recordStatus`, rango de `sampleDate`; orden `(sampleDate,id)`; resultados usan `page`/`shows`, filtran `recordStatus` y ordenan por `id`; el contenido del adjunto exige `read` vigente y reautoriza antes de entregar bytes |
| Plantillas | `/specialty-templates`; `/specialty-templates/{template_id}`; `/specialty-records`; `/specialty-records/{record_id}`; `/specialty-records/{record_id}/history` | `specialty_templates`; plantillas filtran `specialty`,`templateStatus`; registros filtran `templateId`,`recordStatus`; orden `(createdAt,id)` |
| Analítica | `/analytics/series`; `/analytics/growth` | `measurements` para series de mediciones; `clinical_analytics` para proyecciones derivadas y crecimiento |

Las listas ordinarias excluyen `entered-in-error`; solo el filtro explícito lo incluye. Los resultados vigentes de un informe son los `recordStatus=valid` de su versión actual; las historias conservan versiones anteriores. La descarga de adjunto no usa URL firmada pública: la ruta reautoriza y sirve los bytes en la misma sesión autenticada.

### 12.3 Modelos públicos

| Modelo | Campos específicos además de los comunes |
|---|---|
| `DeclaredMedicationResponse` | `medicationId`,`encounterId`,`medicationName`,`sourceType`,`startDate`,`endDate`,`doseDescription`,`frequencyDescription`,`prescriberName`,`routeDescription`,`reviewStatus`,`reviewedAt`,`reviewedByUserId`,`capturedAtLocal` |
| `CarePlanResponse` | `planId`,`encounterId`,`conditionId`,`title`,`purpose`,`startDate`,`expectedEndDate`,`planStatus`,`statusReason`,`capturedAtLocal` |
| `CarePlanGoalResponse` | `goalId`,`planId`,`description`,`goalKind`,`measurementKind`,`referenceDescription`,`expectedResult`,`targetValue`,`unit`,`dueDate`,`evaluationStatus`,`evaluatedAt`,`evaluatedByUserId`,`evaluationNote` |
| `CarePlanActionResponse` | `actionId`,`planId`,`goalId`,`description`,`responsibleUserId`,`dueDate`,`completionStatus`,`completedAt`,`completionNote` |
| `CarePlanReviewResponse` | `reviewId`,`planId`,`reviewedAt`,`summary`,`findings`,`nextReviewDate` |
| `DiagnosticReportResponse` | `reportId`,`encounterId`,`sourceName`,`sourceType`,`sampleDate`,`issuedDate`,`reportKind`,`reportStatus`,`attachmentId`,`clinicalSummary`,`capturedAtLocal` |
| `DiagnosticReportResultResponse` | `resultId`,`reportId`,`analyteName`,`resultKind`,`value`,`textValue`,`unit`,`referenceLow`,`referenceHigh`,`referenceText` |
| `ReportAttachmentResponse` | `attachmentId`,`patientId`,`reportId?` en carga, `fileName`,`contentType`,`byteSize`,`sha256`,`uploadedAt` (sin `storageKey` ni URL) |
| `SpecialtyTemplateResponse` | `templateId`,`name`,`specialty`,`templateStatus`,`changeNote`,`version`,`fields` con `fieldKey`,`label`,`fieldKind`,`required`,`options`,`displayOrder` |
| `SpecialtyRecordResponse` | `recordId`,`encounterId`,`templateId`,`templateVersion`,`recordedAt`,`values` con `fieldKey` y el valor tipado aplicable |
| `SeriesPointResponse` | `measurementKind`,`measuredAt`,`value`,`systolicValue`,`diastolicValue`,`unit`,`sourceMeasurementId`,`sourceVersion` |
| `GrowthResponse` | `indicator`,`referenceCode`,`referenceVersion`,`ageDays`,`points` con medición, percentil/z cuando aplica y `limitExplanation` cuando la referencia no aplica |

`ClinicalPermissions` añade `declaredMedications`,`carePlans`,`diagnosticReports`,`specialtyTemplates`,`clinicalAnalytics`. `sourceType` de medicación admite `patient`,`caregiver`,`other_professional`,`document`. Ningún modelo incluye consumo, adherencia, diagnóstico, normalidad por defecto ni URL de adjunto.

### 12.4 Acciones nuevas

Todas conservan envoltura, huella, idempotencia, permiso vigente, recibo con `clinicalSection`, auditoría y grupo; los UUID nuevos proceden del cliente; no aceptan actor/cuenta/aceptación del payload.

**Medicación declarada** (`declared_medications read_write`):

| Acción | `entityKey` | Payload | Regla |
|---|---|---|---|
| `DeclarePatientMedication` | `medicationId` nuevo | `patientId`,`encounterId?`,`medicationName`,`sourceType`,`startDate?`,`endDate?`,`doseDescription?`,`frequencyDescription?`,`prescriberName?`,`routeDescription?`,`capturedAtLocal?` | Sin receta propia ni efecto derivado |
| `UpdatePatientDeclaredMedication` | `medicationId` | Patch de nombre/fuente/periodo/detalle/captura/`correctionReason` | No cambia ficha/atención |
| `ReviewPatientDeclaredMedication` | `medicationId` | — | Marca `reviewed` con revisor del contexto; conserva fuente |
| `InvalidatePatientDeclaredMedication` | `medicationId` | `correctionReason?` | `entered-in-error` terminal |

**Planes de cuidados** (`care_plans read_write`):

| Acción | `entityKey` | Payload | Regla |
|---|---|---|---|
| `CreatePatientCarePlan` | `planId` nuevo | `patientId`,`encounterId?`,`conditionId?`,`title`,`purpose?`,`startDate?`,`expectedEndDate?`,`capturedAtLocal?` | Condición nula = preventivo; debe ser de la misma ficha |
| `UpdatePatientCarePlan` | `planId` | Patch de título/finalidad/fechas/captura/`correctionReason`; `planStatus` con `statusReason` | Transiciones `active`⇄`suspended`, a `closed`/`cancelled`; terminal con historia |
| `AddCarePlanGoal` | `goalId` nuevo | `planId`,`description`,`goalKind`,`measurementKind?`,`referenceDescription?`,`expectedResult?`,`targetValue?`,`unit?`,`dueDate?` | Medible exige meta o unidad o medición |
| `UpdateCarePlanGoal` | `goalId` | Patch de descripción/referencia/meta/plazo/`correctionReason` | No evalúa |
| `EvaluateCarePlanGoal` | `goalId` | `evaluationStatus`,`note?` | `achieved`/`not_achieved` con evaluador del contexto; la nota se conserva como `evaluationNote` en el estado, la historia y la captura |
| `CompleteCarePlanAction` | `actionId` | `completedAt?`,`completionNote?` | Actividad hecha ≠ objetivo logrado |
| `AddCarePlanAction` / `UpdateCarePlanAction` / `InvalidateCarePlanAction` | `actionId` | Descripción/responsable/plazo/nota; patch; motivo | `goalId` debe pertenecer al mismo plan |
| `AddCarePlanReview` | `reviewId` nuevo | `planId`,`reviewedAt?`,`summary`,`findings?`,`nextReviewDate?` | Registra lo comunicado; no crea hechos |
| `InvalidateCarePlanReview` | `reviewId` | `correctionReason?` | Terminal |

**Informes y adjuntos** (`diagnostic_reports read_write` para escrituras; `read` para lecturas y descarga):

| Acción | `entityKey` | Payload | Regla |
|---|---|---|---|
| `CreateDiagnosticReport` | `reportId` nuevo | `patientId`,`encounterId?`,`sourceName`,`sourceType`,`sampleDate?`,`issuedDate?`,`reportKind`,`reportStatus`,`clinicalSummary?`,`capturedAtLocal?` | Fechas parciales conservan precisión |
| `UpdateDiagnosticReport` | `reportId` | Patch de fuente/fechas/tipo/resumen/captura/`correctionReason` | No cambia ficha |
| `CorrectDiagnosticReport` | `reportId` | `correctionReason` y `results` completos vigentes | Versiona el informe, anula resultados anteriores y crea los corregidos en una aceptación; historias conservan el original |
| `AddDiagnosticReportResult` / `UpdateDiagnosticReportResult` / `InvalidateDiagnosticReportResult` | `resultId` | Nombre/valor/unidad/referencia según tipo | Numérico exige unidad; referencia solo del informe |
| `POST A/patients/{patient_id}/report-attachments` | `attachmentId` nuevo | `file` multipart, `attachmentId`, `sha256`, `reportId?`, `fileName?`, `contentType?` | Subida binaria hasta 15 MiB (techo HTTP multipart 16 MiB) fuera de `sync/operations` y fuera de `transaction(db)` (D66); verifica huella/firma (incl. DICOM `DICM`), compensa con `report_storage.delete()` ante fallo DB/cancelación y proyecta a `change_log` |
| `LinkReportAttachment` | `attachmentId` | `reportId` | Vincula adjunto de la misma ficha |
| `InvalidateReportAttachment` | `attachmentId` | `correctionReason?` | Retira el adjunto del uso ordinario |

**Plantillas y registros** (`specialty_templates read_write`; las plantillas las configura el propietario):

| Acción | `entityKey` | Payload | Regla |
|---|---|---|---|
| `CreateSpecialtyTemplate` | `templateId` nuevo | `name`,`specialty`,`fields` | Versión 1; campos tipados, sin defaults clínicos |
| `UpdateSpecialtyTemplate` | `templateId` | `name?`,`changeNote`,`fields` completos | Publica versión nueva; versiones anteriores inmutables |
| `RetireSpecialtyTemplate` | `templateId` | — | No borra versiones ni registros |
| `CaptureSpecialtyRecord` | `recordId` nuevo | `patientId`,`encounterId?`,`templateId`,`recordedAt?`,`values` | Versión de plantilla vigente queda fija; valores ausentes no se generan |
| `UpdateSpecialtyRecord` / `InvalidateSpecialtyRecord` | `recordId` | Patch de valores/`correctionReason`; motivo | Conserva `templateVersion` aplicada |

### 12.5 Analítica, acceso, sync, auditoría y recuperación

`GET /analytics/series` exige `measurements read` y devuelve solo tomas válidas ordenadas `(measuredAt,id)` con `sourceMeasurementId`/`sourceVersion`; correcciones sustituyen el punto vigente sin duplicar. `GET /analytics/growth` exige `clinical_analytics read`, calcula la edad en cada medición desde el nacimiento y selecciona la referencia OMS por indicador/sexo/edad/método; fuera de rango, dato insuficiente o referencia inaplicable devuelve la medición con `limitExplanation`, sin curva inventada ni diagnóstico. Cambio de nacimiento o corrección recalcula en la consulta: los derivados no se persisten como hechos.

Captura: `clinicalSections` amplía su conjunto con `declaredMedications`,`carePlans`,`diagnosticReports`,`specialtyTemplates`; `clinicalAnalytics` no se descarga, se consulta online. La captura incluye medicación declarada vigente, planes vigentes con objetivos/acciones/revisiones vigentes, informes vigentes con resultados vigentes y referencias de adjuntos sin bytes, y registros de especialidad vigentes con su versión de plantilla; cada plantilla requerida aparece con `entityKey={templateId,version}` para distinguir versiones, incluso si está retirada; sin historias de versiones. El delta publica correcciones con versión actual y anulaciones como `entered-in-error`; los **bytes** de los adjuntos quedan fuera de sync y se recuperan por ruta reautorizada (`X-Content-Type-Options: nosniff`), mientras sus metadatos (`report_attachment`) se propagan vía `change_log` y capturas.

Auditoría y recibos conservan las reglas de §11.5 con las cinco secciones nuevas; la autorización precede a duplicados, resultados, adjuntos y derivados. La respuesta perdida se recupera con la misma clave idempotente; una revocación entre reintento y resultado deniega sin filtrar. `SetMemberClinicalPermissions` acepta las trece secciones; payloads anteriores normalizan las omitidas a `read_write`.

`modelRevision=api-v1.4` se publicará al completar T34 con artefactos generados desde la app real; `contractVersion=1` se conserva.

Integración concurrente del 2026-11-17: el árbol de desarrollo de Etapa 3 añade la sección declared_medications, cuatro acciones y tres lecturas anteriores. Se conservan los ocho permisos y las acciones previas. Los demás bloques del §12 continúan como diseño futuro; esta integración no publica api-v1.4 ni acredita toda Etapa 3.

### 12.7 Primera especialidad: odontograma

Diseño de T22/T24 para C08, no implementado al redactarse; el diccionario clínico está en [patient-clinical-record.md §4.3.2](patient-clinical-record.md). Misma forma común de §12.1 con sección `specialty_templates`.

| Recurso | Rutas GET bajo `A/patients/{patient_id}` | Acceso y orden |
|---|---|---|
| Hallazgos | `/dental-findings`; `/dental-findings/{finding_id}`; `/dental-findings/{finding_id}/history` | `specialty_templates`; filtros `findingKind`,`findingStatus`,`toothFdi`,`recordStatus`; orden `(toothFdi,surface,id)` |
| Actuaciones | `/dental-findings/{finding_id}/treatments`; `/dental-treatments/{treatment_id}`; `/dental-treatments/{treatment_id}/history` | Misma sección; orden `(createdAt,id)` |

Acciones (`specialty_templates read_write`): `RecordDentalFinding` (pieza FDI, superficie nula o cerrada, tipo, nota, fecha), `UpdateDentalFinding`, `ResolveDentalFinding`, `InvalidateDentalFinding`, `AddDentalTreatment` (vinculada al hallazgo), `UpdateDentalTreatment` (incluye `planned`→`performed`), `InvalidateDentalTreatment`. Modelos: `DentalFindingResponse` (`findingId`,`toothFdi`,`surface`,`findingKind`,`findingStatus`,`note`,`recordedDate`) y `DentalTreatmentResponse` (`treatmentId`,`findingId`,`treatmentKind`,`treatmentStatus`,`performedDate`,`note`). Pieza FDI inválida, superficie fuera del conjunto o hallazgo duplicado vigente se rechazan; objeto ajeno = ausencia.


## 13. Diseño del vademecum global para C01

Diseño de [P-20261122-01-vademecum-read-api](../tasks/P-20261122-01-vademecum-read-api/plan.md) y [D20](decisions.md#d20--vademecum-venezolano-global-de-solo-lectura), implementado para revisión C05. No cambia `contractVersion`, `modelRevision`, el catálogo de operaciones ni sync. El contenido procede solo de `vademecum/vademecum_venezuela_2026-11-03.json`; no incluye `historicalProducts`, `supplementaryIngredients` ni `data.js`.

### 13.1 Rutas, acceso y errores

`A` equivale a `/v1/accounts/{account_id}`. Las cuatro rutas exigen token API, usuario y pertenencia activos, cuenta activa y dispositivo registrado activo. Owner y assistant tienen el mismo acceso; no se consulta una sección clínica ni un paciente. La autorización precede a la existencia del release y de los objetos.

| Método | Ruta | Respuesta | Consulta y orden |
|---|---|---|---|
| GET | `A/vademecum/products` | `VademecumProductPage` | `q`, `monographId`, `page`, `shows`; `(name,registrationNumber)` |
| GET | `A/vademecum/products/{registration_number}` | `VademecumProductResponse` | Registro exacto dentro del release activo |
| GET | `A/vademecum/monographs` | `VademecumMonographPage` | `q`, `page`, `shows`; `(name,id)` |
| GET | `A/vademecum/monographs/{monograph_id}` | `VademecumMonographResponse` | ID textual exacto dentro del release activo |

Los listados usan `page` desde 1, `shows=100` por defecto y máximo 500, LIMIT/OFFSET y `items`/`total`. Una página posterior al final devuelve `items=[]` y el total filtrado. Parámetros desconocidos o inválidos producen 422. Sin release activo, cualquiera de las cuatro rutas devuelve 503 `DEPENDENCY_UNAVAILABLE`, no una colección vacía. Un registro o ID ausente devuelve 404 `NOT_FOUND` después de autorizar. Credencial inválida: 401; cuenta/dispositivo inactivo o no registrado: 403; cuenta no visible, outsider o pertenencia inactiva: 404 por la guarda vigente.

No existen rutas de escritura, importación, revisión, histórico, datos suplementarios ni acceso público/paciente. Estas lecturas no crean auditoría clínica ni entidades de sincronización.

### 13.2 Contexto y modelos públicos

Toda respuesta incluye `catalog: VademecumCatalogContext` con `schemaVersion`, `registryCutoffDate`, `medicalNotice` y `sourceSha256` del release activo. El aviso se muestra junto al contenido; la huella identifica la fuente importada y no prueba revisión clínica.

| Modelo | Campos y significado |
|---|---|
| `VademecumProduct` | `registrationNumber`, `name`, `activeIngredientText`, `approvedAt`, `validUntil`, `representative`, `manufacturer` nulo si falta, `monographIds`, `combinationMonographIds`, `canonicalIngredientIds`, `ingredientLinkStatus`, `ingredientResolution`, `productReference` opcional |
| `VademecumProductReference` | `scope`, `monographIds`, `sources`, `matchNote`; evidencia de referencia para ese producto, no una sustitución del estado de vínculo |
| `VademecumReferenceSource` | `title`, `url`; referencia externa conservada sin descargar ni comprobar su contenido en esta entrega |
| `VademecumProductPage` | `catalog`, `items[VademecumProduct]`, `total` |
| `VademecumProductResponse` | `catalog`, `product` |
| `VademecumMonographSummary` | `id`, `name`, `sismedAliases`, `atc{code,description}`, `review{status,date,reviewer}` |
| `VademecumMonographPage` | `catalog`, `items[VademecumMonographSummary]`, `total` |
| `VademecumMonographResponse` | `catalog`, `monograph` con el documento completo del esquema 1.0.0 |

El detalle de monografía conserva todas las secciones clínicas, formas, especialidades de referencia, poblaciones, seguridad, perfil farmacológico, grupo terapéutico, fuentes, procedencia y revisión definidos por `monograph.schema.json`. `referenceSpecialties` conserva país y no representa aprobación venezolana. `review.status=pending_local_review` y sus campos nulos permanecen visibles; no se convierten en revisión profesional aceptada.

`ingredientLinkStatus` admite exactamente `complete`, `unlinked`, `missing_ingredient`, `historical_complete`, `product_reference`, `inferred_complete`, `combination_only`, `historical_partial`, `inferred_partial`, `partial`. `ingredientResolution` admite `source_text`, `historical_product_match`, `unresolved`, `product_name_inference`, `product_reference`. Estos estados describen la calidad de la vinculación; no afirman que el contenido histórico o suplementario excluido esté disponible.

Mapeo fuente→público de producto: `ef`→`registrationNumber`; `nombre`→`name`; `principioActivo`→`activeIngredientText`; `fechaAprobado`→`approvedAt`; `fechaVigencia`→`validUntil`; `representante`→`representative`; `fabricante`→`manufacturer`; `productMonographReference`→`productReference`. Los demás campos públicos conservan su nombre y significado fuente. No se exponen `id`, `sortId`, `rifRepresentante`, `patrocinante`, `premium`, `oficios`, `fechaCancelado`, `supplementaryIngredientIds`, identificadores de usuarios/documentos de la fuente ni administración no seleccionada.

### 13.3 Búsqueda acotada

Python normaliza `q` y los textos persistidos con Unicode NFKD, elimina marcas diacríticas, pasa a minúsculas y pliega espacios. La coincidencia es una subcadena literal; `%`, `_` y el carácter de escape se escapan antes de SQL LIKE/ILIKE. No se añade texto completo, ranking, fuzzy search ni una extensión PostgreSQL.

- Productos: nombre, registro, `activeIngredientText`, IDs canónicos y, solo de monografías vinculadas al producto, nombre, alias y ATC.
- Monografías: nombre, `sismedAliases` y código ATC.
- `monographId` filtra productos por cualquier vínculo simple o de combinación del mismo release antes de contar y paginar.

Nunca se indexan ni consultan mecanismo, indicaciones, posología, seguridad, fuentes, procedencia u otro texto clínico para `q`.

## 14. Diseño de suscripciones de cuenta para C03

Diseño de [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md) según [account-subscriptions.md](account-subscriptions.md) y las decisiones D21–D24. Pendiente de aceptación e implementación; no cambia `contractVersion` ni las rutas existentes. Física en [database-schema.md](database-schema.md) §§17–18.

### 14.1 Actores y acceso

Dos ámbitos separados que nunca se mezclan en una misma ruta:

- **Cuenta:** rutas bajo `A` con token de dispositivo y pertenencia activa. Todas las acciones de suscripción son del **propietario**; el asistente no recibe permiso de suscripción por defecto (§6.2 de la especificación). La autorización precede a la existencia del objeto: un reporte o evidencia de otra cuenta devuelve el mismo 404 `NOT_FOUND` que uno inexistente.
- **Operador:** rutas bajo `/v1/operator` con credencial de operador vigente (D23). La credencial no es un token de dispositivo de cuenta: no abre ninguna ruta bajo `A` ni ninguna ruta clínica, y un token de dispositivo del personal no abre las rutas de operador. Cada ruta exige su acción de plataforma: `review` (bandeja, detalle, evidencia, aprobación, rechazo), `catalog` (planes y versiones), `rates` (tasas BCV) u `operators` (gestión de operadores).

### 14.2 Rutas de la cuenta

Todas exigen propietario con dispositivo registrado activo. Las escrituras son online, con `operationId` UUIDv7 generado por el cliente para idempotencia y recuperación de respuesta perdida, igual que la aceptación de invitaciones; no pasan por el lote de operaciones de sync.

| Método | Ruta | Respuesta | Entrada / comportamiento |
|---|---|---|---|
| GET | `A/subscription` | `SubscriptionResponse` | plan y versión vigentes, estado, periodo actual, fin de gracia cuando aplique, asientos usados/límite, `subscriptionVersion` |
| POST | `A/subscription/quotes` | `QuoteResponse` | `QuoteRequest{operationId, planCode, periodicity}`; 201; conserva USD, tasa USD/EUR, fecha/fuente BCV, VES y EUR calculado (§9.2); no activa nada |
| GET | `A/subscription/payment-methods` | `PlatformPaymentConfigResponse` | métodos de pago activos de la plataforma (`binance_usdt`, `pago_movil`, `bank_transfer`) con datos de transferencia configurados en PostgreSQL y última tasa BCV USD/EUR |
| POST | `A/subscription/reports` | `PaymentReportResponse` | `PaymentReportCreateRequest{operationId, planCode, periodicity, declaredPaidOn, declaredAmount, declaredCurrency, declaredMethod, declaredReferenceLast4?, declaredNote?, previousReportId?}`; 201; deja `pending`, sin activar ni extender |
| GET | `A/subscription/reports` | `PaginatedResponse<PaymentReportResponse>` | `page`, `shows`, filtro `status`; solo reportes de la cuenta |
| GET | `A/subscription/reports/{report_id}` | `PaymentReportDetailResponse` | declaración, estado, evidencia (metadatos) y, si fue revisado, resultado visible para la cuenta: decisión, periodo concedido o motivo seguro |
| POST | `A/subscription/reports/{report_id}/evidence` | `PaymentReportEvidenceResponse` | multipart; una captura por reporte (D24); JPG/PNG/PDF validado por firma real, máximo 5 MB; 409 `EVIDENCE_ALREADY_PRESENT` si ya existe; solo mientras el reporte está `pending` |
| GET | `A/subscription/reports/{report_id}/evidence` | archivo | descarga reautorizada del propietario; `Content-Disposition` con nombre generado; nunca URL pública |
| POST | `A/subscription/plan-changes` | `SubscriptionResponse` | `PlanChangeRequest{operationId, expectedVersion, planCode}`; aplica al siguiente periodo aprobado (D24); un plan inferior exige asientos dentro del límite o política de exceso D21 |
| POST | `A/subscription/cancellation` | `SubscriptionResponse` | `CancellationRequest{operationId, expectedVersion}`; conserva el tiempo pagado; no borra datos |

Presentar un reporte no cambia estado ni vigencia. El cliente no elige operador, resultado ni periodo. `accountId` de ruta se contrasta con la identidad autenticada en cada caso.

### 14.3 Rutas del operador

Prefijo `/v1/operator`, credencial de operador vigente. La emisión de credencial acepta dos vías sobre Authentik sin otorgar pertenencia a cuentas: el access token OIDC (`POST /v1/operator/credentials`, siguiendo el patrón de `/v1/auth/device-tokens`) o credenciales nativas + TOTP vía Flow Executor (`POST /v1/operator/login` y `POST /v1/operator/login/mfa`, `D45`); el alta inicial del primer operador es un flujo administrativo de despliegue fuera del servidor (`D23`).

| Método | Ruta | Acción | Respuesta | Entrada / comportamiento |
|---|---|---|---|---|
| POST | `/v1/operator/credentials` | identidad OIDC de operador | `OperatorTokenIssued` | 201; entrega el secreto una sola vez; solo huella persistida |
| POST | `/v1/operator/login` | credenciales de operador | `OperatorLoginAuthenticated` / `OperatorLoginMfaRequired` | `OperatorLoginRequest`; 201 directo o 202 reto MFA TOTP (`target_kind="operator"`); nunca recupera secretos |
| POST | `/v1/operator/login/mfa` | reto MFA de operador | `OperatorLoginAuthenticated` | `OperatorMfaRequest`; 201; valida reto exclusivo de operador y entrega el secreto una sola vez |
| GET | `/v1/operator/payment-reports` | `review` | `PaginatedResponse<OperatorPaymentReportResponse>` | `page`, `shows`, filtros `status`, `accountId`, `from`, `until`; orden `(createdAt, id)` |
| GET | `/v1/operator/payment-reports/{report_id}` | `review` | `OperatorPaymentReportDetailResponse` | declaración completa, metadatos de evidencia, historial de presentaciones vinculadas y advertencias de coincidencia de referencia parcial (nunca rechazo automático) |
| GET | `/v1/operator/payment-reports/{report_id}/evidence` | `review` | archivo | descarga reautorizada en cada petición |
| POST | `/v1/operator/payment-reports/{report_id}/approval` | `review` | `ApprovalResultResponse` | `ApprovalRequest{operationId, expectedVersion, verifiedPaidOn, verifiedAmount, verifiedCurrency, bcvRateId?}`; confirma revisión, estado, periodo, suscripción, recibo y auditoría en una transacción; 409 `REPORT_NOT_PENDING` si ya fue decidido |
| POST | `/v1/operator/payment-reports/{report_id}/rejection` | `review` | `PaymentReportResponse` | `RejectionRequest{operationId, expectedVersion, reason}`; motivo seguro sin datos bancarios completos; la suscripción conserva su estado anterior |
| GET | `/v1/operator/bcv-rates` | `rates` | `PaginatedResponse<BcvRateResponse>` | `page`, `shows`, rango `from`/`until` por `rateDate` |
| POST | `/v1/operator/bcv-rates` | `rates` | `BcvRateResponse` | `BcvRateCreateRequest{operationId, rateDate, rateVesPerUsd, rateVesPerEur?, source}`; 201; 409 `RATE_DATE_EXISTS` si la fecha ya tiene tasa |
| GET | `/v1/operator/plans` | `catalog` | `PaginatedResponse<OperatorPlanResponse>` | planes con sus versiones e historia |
| GET | `/v1/operator/payment-methods` | `catalog` | `OperatorPlatformPaymentMethodsResponse` | métodos de pago configurados de la plataforma (`Binance (USDT)`, `Pago móvil`, `Transferencia`) |
| POST | `/v1/operator/payment-methods/{code}` | `catalog` | `PlatformPaymentMethodView` | `OperatorPlatformPaymentMethodUpdateRequest{expectedVersion, label, currency, displayOrder, isActive, isTestData, fields, instructions?}`; actualiza datos de transferencia con control de versión, `ControlAudit`, `422 INVALID_METHOD_CURRENCY` y `409 LAST_ACTIVE_PAYMENT_METHOD` / `VERSION_CONFLICT` |
| POST | `/v1/operator/plans/{code}/versions` | `catalog` | `OperatorPlanResponse` | `PlanVersionCreateRequest{operationId, expectedVersion, seatLimit, price30dUsd, priceYearUsd}`; crea la versión siguiente; las anteriores quedan intactas |
| POST | `/v1/operator/plans/{code}/retirement` | `catalog` | `OperatorPlanResponse` | `PlanRetirementRequest{operationId, expectedVersion}`; impide nuevas contrataciones, conserva historia |
| GET | `/v1/operator/operators` | `operators` | `PaginatedResponse<OperatorResponse>` | operadores con estado; sin huellas ni secretos |
| POST | `/v1/operator/operators` | `operators` | `OperatorResponse` | `OperatorCreateRequest{operationId, oidcIssuer, oidcSubject, displayName, actions}`; 201; `actions` es un subconjunto no vacío de `review`, `catalog`, `rates`, `operators`, `metrics` |
| GET | `/v1/operator/metrics/subscriptions` | `metrics` | `SubscriptionMetricsResponse` | indicadores administrativos acotados (§22 de la especificación): cuentas por plan/estado, vigencias próximas, pendientes con antigüedad, periodos por plan/periodicidad, importes verificados por moneda sin mezclar ni revalorizar, y cuentas sobre el límite de asientos |
| POST | `/v1/operator/operators/{operator_id}/revocation` | `operators` | `OperatorResponse` | revoca operador y sus credenciales en una transacción |
| POST | `/v1/operator/operators/{operator_id}/credential-recovery` | `operators` | `OperatorTokenIssued` | revoca credenciales anteriores y emite una nueva; nunca recupera secretos |

Un operador no puede aprobar con una tasa elegida por el cliente: `bcvRateId` referencia una tasa registrada, y la regla de selección (fecha del pago verificada, si no la más reciente anterior) se comprueba en el caso de uso (D22). Aprobar un reporte cuyo importe verificado no cubre el debido devuelve 422 `PAYMENT_MISMATCH`; el operador debe rechazar en su lugar (D24).

### 14.4 Modelos públicos

| Modelo | Campos |
|---|---|
| `SubscriptionResponse` | `plan{code, name}`, `planVersion{version, seatLimit, price30dUsd, priceYearUsd, currency}`, `status`, `currentPeriod{startsAt, endsAt, periodicity}` nulo si no hay, `graceEndsAt` nulo salvo gracia, `seats{used, limit}`, `subscriptionVersion`, `updatedAt` |
| `QuoteRequest` | `operationId`, `planCode` (`independent`, `smallPractice`, `medicalCenter`), `periodicity` (`days_30`, `year_1`) |
| `QuoteResponse` | `quoteId`, `planCode`, `planVersion`, `periodicity`, `amountUsd`, `bcvRate`, `bcvRateEur?`, `bcvRateDate`, `bcvRateSource`, `bcvRateFetchedAt` (instante UTC de inserción de la fila `created_at`), `amountVes`, `amountEur?`, `roundingRule`, `quotedAt` |
| `PlatformPaymentConfigResponse` | `methods` (`PlatformPaymentMethodView[]` con `code`, `label`, `currency`, `displayOrder`, `isActive`, `isTestData`, `fields[]`, `instructions?`, `version`, `updatedAt`) y `exchangeRate?` (`rateDate`, `rateVesPerUsd`, `rateVesPerEur?`, `source`, `fetchedAt`) |
| `PaymentReportResponse` | `reportId`, `planCode`, `periodicity`, `status`, `declared{paidOn, amount, currency, method, referenceLast4?, note?}`, `evidence` metadatos o nulo, `previousReportId` nulo si no aplica, `createdAt`, `version` |
| `PaymentReportDetailResponse` | lo anterior más `review{decision, decidedAt, grantedPeriod{startsAt, endsAt}?, reason?}` nulo mientras `pending` |
| `PaymentReportEvidenceResponse` | `contentType`, `sizeBytes`, `sha256`, `uploadedAt`; nunca `storageKey` ni URL |
| `ApprovalRequest` | `operationId`, `expectedVersion`, `verifiedPaidOn`, `verifiedAmount`, `verifiedCurrency` (`VES`, `USD`), `bcvRateId` obligatorio si la moneda verificada es `VES` |
| `ApprovalResultResponse` | `reportId`, `decision`, `grantedPeriod{startsAt, endsAt, periodicity, sequence}`, `subscription{status, subscriptionVersion}`, `duplicate` para recuperación idempotente |
| `BcvRateResponse` | `rateId`, `rateDate`, `rateVesPerUsd`, `rateVesPerEur?`, `source`, `fetchedAt` (instante UTC de inserción `created_at`), `registeredAt` |
| `OperatorTokenIssued` | `operatorId`, `token` (una sola vez), `issuedAt`; `Cache-Control: no-store` |

Los importes viajan como texto decimal con dos fracciones (`"18.00"`), la tasa con hasta seis; nunca como número binario de punto flotante. `referenceLast4` es texto de exactamente cuatro dígitos y conserva ceros iniciales.

### 14.5 Errores específicos

Además de los códigos vigentes (401 credencial inválida, 403 sin permiso, 404 objeto ajeno o inexistente, 409 versión/duplicado, 422 validación):

| Código | HTTP | Significado |
|---|---|---|
| `SUBSCRIPTION_SUSPENDED` | 403 | escritura operativa bloqueada por suspensión comercial; la lectura y la renovación siguen disponibles (D24) |
| `SEAT_LIMIT_REACHED` | 409 | aceptación/reactivación/cambio superaría el límite de asientos |
| `PLAN_UNAVAILABLE` | 409 | plan retirado o no disponible para nuevas contrataciones |
| `REPORT_NOT_PENDING` | 409 | el reporte ya fue aprobado o rechazado |
| `EVIDENCE_ALREADY_PRESENT` | 409 | el reporte ya tiene su captura (una por reporte) |
| `PAYMENT_MISMATCH` | 422 | importe verificado insuficiente o excedente; corresponde rechazo |
| `RATE_DATE_EXISTS` | 409 | ya existe tasa para esa fecha |

La indisponibilidad comercial nunca se presenta como credencial inválida (§17.4 de la especificación). Un objeto de otra cuenta sigue devolviendo 404 antes de revelar cualquier situación comercial.

### 14.6 Proyección de sincronización

El snapshot/delta añade una proyección comercial mínima por audiencia (§18 de la especificación): la entidad `subscription` (audiencia `members`) lleva `planCode`, `status`, `currentPeriodEndsAt`, `graceEndsAt`, `subscriptionVersion` y `updatedAt`; la entidad `subscription_admin` (audiencia `owner`) añade `seats{used, limit}`. Reportes, tasas, motivos de revisión y evidencias no aparecen en snapshot, delta, SSE, journal, logs ni métricas. La versión comercial es independiente de `permissionEpoch` salvo que una política cambie el alcance de lectura. El reloj del cliente no extiende vigencia; la política offline aplica el fin de gracia comunicado por el servidor (D24).

El delta (`change_log`) solo registra los cambios comerciales causados por operaciones del personal con recibo (la primera presentación que crea la relación, acción `SubmitPaymentReport`). Las decisiones del operador no tienen dispositivo de miembro y por tanto no generan fila de delta: los consumidores recuperan aprobaciones y rechazos mediante la captura (snapshot), que siempre refleja el estado vigente.

## 15. Facturación de pacientes

Implementada según [patient-billing.md](patient-billing.md) y las decisiones D25–D28 (física en [database-schema.md](database-schema.md) §§19–20; migraciones `20261127_03`–`20261223_04`). No cambia `contractVersion` ni las rutas existentes.

### 15.1 Actores y acceso

Tres ámbitos separados que nunca se mezclan en una misma ruta:

- **Personal:** rutas bajo `A/billing` con token de dispositivo y pertenencia activa. Exigen las acciones financieras agrupadas de D27: `billing_read` (consultas y analítica), `billing_charges` (borradores, emisión, cancelación y ajustes) y `billing_review` (revisión, aprobación/rechazo, `staff_entry`, anulaciones y tasas). El propietario las tiene todas; los asistentes solo lo concedido explícitamente. Ningún permiso clínico abre estas rutas ni estas rutas abren contenido clínico. La autorización precede a la existencia del objeto: un cargo, reporte, pago o evidencia de otra cuenta devuelve el mismo 404 `NOT_FOUND` que uno inexistente.
- **Paciente:** rutas bajo `/v1/patient/billing` con el secreto opaco de una concesión `patient_billing_grants` (D28) en `Authorization: Bearer`. No hay cuenta de paciente ni token de dispositivo. API valida huella, vigencia, revocación y acción incluida (`read_charge`, `submit_report`, `read_result`, `read_receipt`); un enlace vencido, revocado o ajeno devuelve el mismo 404 `NOT_FOUND` sin revelar existencia. Conocer el UUID de la concesión no autoriza nada.
- **Precios:** la escritura de precios base/oferta usa el permiso propio de catálogo/oferta existente (D27), no las acciones de facturación.

### 15.2 Rutas del personal

Las escrituras son online, con `operationId` UUIDv7 generado por el cliente para idempotencia y recuperación de respuesta perdida, igual que §14.2; los borradores offline llegan como operaciones tipadas del lote de sync (D28) y se revalidan al aceptarse.

| Acción / Método | Ruta | Permiso | Respuesta | Entrada / comportamiento |
|---|---|---|---|---|
| Batch `SetServicePrice` | `POST A/sync/operations` | catálogo | `ServicePriceResponse` | `SetServicePricePayload{amount, currency}`; precio base del profesional propietario; `amount` texto decimal ≥ 0 (`≤ 9999999999.99`, cero = gratuito) |
| Batch `SetServiceOfferPrice` / `RemoveServiceOfferPrice` | `POST A/sync/operations` | oferta | `ServiceOfferPriceResponse` / remove | `SetServiceOfferPricePayload{amount, currency}` o `{}`; ajuste de la oferta por `(professionalId, serviceId)` |
| GET | `A/billing/price-resolution` | `billing_read` o `billing_charges` | `PriceResolutionResponse` | `serviceId` y `professionalId` (ambos obligatorios); devuelve `source` (`offer`, `base`) o 404 `PRICE_NOT_DEFINED` si no hay precio (o servicio/oferta inactivo) |
| GET | `A/billing/charges` | `billing_read` | `PaginatedResponse<ChargeResponse>` | `page`, `shows`, filtros `patientId`, `appointmentId`, `status`, `currency`, `from`, `until` (ISO-8601 con zona horaria) por emisión |
| GET | `A/billing/charges/{charge_id}` | `billing_read` o `billing_review` | `ChargeDetailResponse` | cargo, saldo, `history[]` y `payments[]` (incl. `sourceAmount` en VES→USD y `evidenceNote` en `staff_entry`) |
| GET | `A/billing/reports` | `billing_read` o `billing_review` | `PaginatedResponse<ReviewItem>` | bandeja; `page`, `shows`, filtros `status` (`pending` default, `approved`, `rejected`, `all`), `chargeId`, `patientId`, `from`, `until` (con zona horaria); orden `(createdAt, id)` |
| GET | `A/billing/reports/{report_id}` | `billing_read` o `billing_review` | `ReviewDetail` | declaración completa, metadatos de evidencia (`sizeBytes`, `uploadedAt`), cadena de presentaciones y advertencias (`declaredPaidOn`, `declaredAmount`, `status`) |
| GET | `A/billing/reports/{report_id}/evidence` | `billing_read` o `billing_review` | archivo | descarga reautorizada en cada petición; `Content-Disposition` con nombre generado |
| POST | `A/billing/reports/{report_id}/approval` | `billing_review` | `ApprovalResult` | `BillingApprovalRequest{operationId, expectedVersion, verifiedPaidOn, verifiedAmount, verifiedCurrency, method, referenceLast4?, internalNote?}`; confirma revisión, estado, pago, saldo bajo bloqueo del cargo, auditoría en una transacción; 409 `REPORT_NOT_PENDING`; 422 `PAYMENT_EXCEEDS_BALANCE` o `PAYMENT_MISMATCH` |
| POST | `A/billing/reports/{report_id}/rejection` | `billing_review` | `ReviewItem` | `BillingRejectionRequest{operationId, expectedVersion, reason, internalNote?}`; sin pago ni cambio de saldo; permite nueva presentación |
| POST | `A/billing/charges/{charge_id}/payments` | `billing_review` | `PaymentResponse` | `DirectPaymentRequest{operationId, expectedVersion, paidOn, amount, currency, method, referenceLast4?, evidenceNote}`; origen `staff_entry` distinguible (`evidenceNote` persistido y devuelto); misma coordinación de saldo; 422 `PAYMENT_EXCEEDS_BALANCE` o `PAYMENT_MISMATCH` |
| GET | `A/billing/payments` | `billing_read` o `billing_review` | `PaginatedResponse<PaymentResponse>` | `page`, `shows`, filtros `chargeId`, `patientId`, `status`, `origin`, `from`, `until` (`balance: null` en listado) |
| POST | `A/billing/payments/{payment_id}/annulment` | `billing_review` | `PaymentResponse` | `PaymentAnnulmentRequest{operationId, expectedVersion, reason}`; el pago deja de sumar al vigente; no afirma devolución (D27) |
| GET | `A/billing/payments/{payment_id}/receipt` | `billing_read` o `billing_review` | archivo | comprobante PDF no fiscal; descarga reautorizada |
| GET | `A/billing/exchange-rates` | `billing_read` o `billing_review` | `PaginatedResponse<BillingRateResponse>` | `page`, `shows`, rango `from`/`until` por `rateDate` |
| POST | `A/billing/exchange-rates` | `billing_review` | `BillingRateResponse` | `BillingRateCreateRequest{operationId, rateDate, rateVesPerUsd, source}`; 201; idempotente por `operationId` (`409 IDEMPOTENCY_CONFLICT` si difiere); 409 `RATE_DATE_EXISTS` |
| GET | `A/members/{user_id}/billing-permissions` | propietario | `MemberBillingPermissionsResponse` | consulta permisos financieros vigentes del miembro |
| POST | `A/billing/grants` | `billing_review` | `GrantIssuedResponse` | `GrantCreateRequest{operationId, patientId, appointmentId?, chargeId?, actions}`; al menos un objeto; entrega el secreto una sola vez; vigencia según D28 |
| POST | `A/billing/grants/{grant_id}/revocation` | `billing_review` | `GrantResponse` | revoca de inmediato; el reporte ya presentado conserva su historia |
| GET | `A/billing/grants` | `billing_read` o `billing_review` | `PaginatedResponse<GrantResponse>` | `page`, `shows`, filtros `patientId`, `chargeId`, `status`; sin huellas ni secretos |
| GET | `A/billing/metrics` | `billing_read` | `BillingMetricsResponse` | los siete indicadores de §19.1 de la especificación con fechas de D28; filtros `from`, `until` (con zona horaria), `professionalId`, `serviceId`, `patientId`, `currency`; totales separados por moneda |

### 15.3 Rutas del paciente

Prefijo `/v1/patient/billing`, `Authorization: Bearer <secreto de concesión>`. La proyección es mínima (§9.3 de la especificación): sin notas internas, sin otros cargos, sin contenido clínico.

| Método | Ruta | Acción de concesión | Respuesta | Entrada / comportamiento |
|---|---|---|---|---|
| GET | `/v1/patient/billing/charge` | `read_charge` | `PatientChargePage` | `{items[], total, estimate?}`: descripción, importe, moneda, saldo, estado de revisión; solo cargos emitidos de la concesión; `estimate` no vinculante disponible cuando la concesión nace de una cita con servicio y aún no hay cargo emitido ni cancelado (D25) |
| POST | `/v1/patient/billing/reports` | `submit_report` | `PatientReportView` | multipart: campos declarados obligatorios de D26 (`paidOn`, `amount`, `currency`, `method`) más captura obligatoria (JPG/PNG/PDF, máx. 5 MB, firma real) en la misma operación; `operationId` para idempotencia; 201 deja `pending` sin cambiar saldo |
| GET | `/v1/patient/billing/reports` | `read_result` | `PatientReportPage` | `{items[], total}` (hasta 100 reportes) presentados con esta concesión o sobre el mismo objeto |
| GET | `/v1/patient/billing/reports/{report_id}` | `read_result` | `PatientReportDetail` | detalle del reporte propio más resultado visible (`result` nulo mientras `pending`): aprobado con datos mínimos del pago o motivo seguro de rechazo; nunca observación interna |
| GET | `/v1/patient/billing/payments/{payment_id}/receipt` | `read_receipt` | archivo | comprobante no fiscal del pago aplicado a su cargo |

Presentar crea `pending` y nunca aprueba ni altera el saldo. Tras un rechazo, el paciente presenta de nuevo con `previousReportId`; un reporte aprobado no se reabre. La respuesta perdida se recupera repitiendo con el mismo `operationId` o consultando `read_result`.

### 15.4 Modelos públicos

| Modelo | Campos |
|---|---|
| `ChargeResponse` | `chargeId`, `patientId`, `appointmentId?`, `encounterId?`, `serviceId?`, `description`, `amount`, `currency`, `priceSource` (`offer`, `base`, `manual`), `status` (`draft`, `issued`, `cancelled`), `balance{paid, outstanding, state}` con `state` en `unpaid`, `partially_paid`, `paid`, `issuedAt?`, `cancelledAt?`, `createdAt`, `version` |
| `ChargeDetailResponse` | lo anterior más `history[]` (acción, actor, motivo, instante) y `payments[]` (pago, origen, estado) |
| `PriceResolutionResponse` | `serviceId`, `source`, `amount`, `currency`, `resolvedAt`; nunca reserva precio |
| `ReviewItem` | `reportId`, `chargeId`, `patientId`, `status`, `declared{paidOn, amount, currency, method, referenceLast4?, note?}`, `evidence{contentType, sizeBytes, sha256, uploadedAt}?`, `previousReportId?`, `createdAt`, `version` |
| `ReviewDetail` | lo anterior más `review{decision, reviewerId, decidedAt, verifiedPaidOn?, verifiedAmount?, verifiedCurrency?, internalNote?, reason?}` nulo mientras `pending`, `resubmissions[]` y `referenceWarnings[{reportId, status, declaredPaidOn, declaredAmount}]` |
| `ApprovalResult` | `reportId`, `decision`, `paymentId`, `chargeId`, `patientId`, `amount`, `currency`, `sourceAmount?`, `status` (`active`, `annulled`), `paidOn`, `registeredBy`, `updatedAt`, `version`, `balance{paid, outstanding, state}`, `duplicate` para recuperación idempotente |
| `PaymentResponse` | `paymentId`, `chargeId`, `patientId`, `origin` (`patient_report`, `staff_entry`), `amount`, `currency`, `sourceAmount?` (VES original en conversiones VES→USD), `exchangeRate?`, `exchangeRateDate?`, `exchangeRateSource?`, `paidOn`, `method`, `referenceLast4?`, `evidenceNote?`, `status`, `registeredBy`, `createdAt`, `updatedAt`, `version`, `balance?` (`null` en listado) |
| `PatientChargePage` / `PatientChargeView` | `{items[], total, estimate?}` con `chargeId`, `description`, `amount`, `currency`, `outstanding`, `balanceState`, `issuedAt`, `reviewState` del último reporte propio (solo cargos `issued`); `estimate` (`serviceName`, `amount`, `currency`, `source`, `nonBinding: true`) si la cita ancla tiene servicio y precio sin cargo emitido ni cancelado |
| `PatientReportView` | `reportId`, `status`, `declaredPaidOn`, `declaredAmount`, `declaredCurrency`, `declaredMethod`, `previousReportId?`, `createdAt`, `duplicate` |
| `PatientReportDetail` | extiende `PatientReportView` con `result?: PatientReportResult` (`decision`, `decidedAt`, `paymentAmount?`, `paymentCurrency?`, `paymentPaidOn?`, `reason?`; sin notas internas ni identidad del revisor) |
| `GrantCreateRequest` | `operationId`, `patientId`, `appointmentId?`, `chargeId?`, `actions` subconjunto no vacío de `read_charge`, `submit_report`, `read_result`, `read_receipt` |
| `GrantIssuedResponse` | `grantId`, `secret?` (una sola vez; `null` en reintento idempotente), `actions`, `expiresAt`, `duplicate`; `Cache-Control: no-store` |
| `GrantResponse` | `grantId`, `patientId`, `appointmentId?`, `chargeId?`, `actions`, `expiresAt`, `revokedAt?`, `status` (`active`, `expired`, `revoked`) |
| `BillingRateResponse` | `rateId`, `rateDate`, `rateVesPerUsd`, `source`, `fetchedAt` (instante UTC de inserción `created_at`), `registeredAt` |
| `BillingMetricsResponse` | `charged`, `collected`, `outstanding`, `pendingReview`, `partiallyPaid`, `paidCharges`, `annulments`; cada importe como lista por moneda `{currency, amount}`; `basisChargedBy`, `basisCollectedBy` (D28), `from`, `until` |

Los importes viajan como texto decimal con dos fracciones y las tasas con hasta seis; nunca punto flotante binario. Nulo significa «sin precio definido» y cero un precio gratuito válido (D25). La evidencia y los comprobantes nunca exponen `storageKey` ni URL.

### 15.5 Errores específicos

Además de los códigos vigentes (401, 403, 404 uniforme, 409 versión/duplicado, 422 validación):

| Código | HTTP | Significado |
|---|---|---|
| `PRICE_NOT_DEFINED` | 404 | el servicio no tiene precio base ni de oferta; distinto de precio cero |
| `CHARGE_NOT_DRAFT` | 409 | la edición exige estado `draft` |
| `CHARGE_NOT_ISSUED` | 409 | la operación exige un cargo emitido |
| `CHARGE_HAS_ACTIVE_PAYMENTS` | 409 | cancelación con pagos vigentes; anular primero (D27) |
| `PAYMENT_EXCEEDS_BALANCE` | 422 | el importe verificado excede el saldo; corresponde rechazo (D26) |
| `PAYMENT_MISMATCH` | 422 | moneda incompatible, tasa BCV ausente o monto convertido que redondea a cero |
| `REPORT_NOT_PENDING` | 409 | el reporte ya fue aprobado o rechazado |
| `EVIDENCE_ALREADY_PRESENT` | 409 | el reporte ya tiene su captura |
| `RATE_DATE_EXISTS` | 409 | ya existe tasa para esa fecha en la cuenta |
| `PAYMENT_ALREADY_ANNULLED` | 409 | el pago ya fue anulado |
| `GRANT_ANCHOR_EXPIRED` | 422 | la cita ancla ya superó su ventana de 30 días para emitir enlace |
| `SUBSCRIPTION_SUSPENDED` | 403 | cuenta suspendida comercialmente |

Un enlace vencido, revocado, ajeno o con acción no concedida devuelve 404 `NOT_FOUND`, nunca un código que confirme la existencia del objeto (D28).

### 15.6 Idempotencia, transacciones y archivos

- Aprobación, pago directo y anulación (rutas HTTP con `operationId`) confirman en una sola transacción: decisión/pago, saldo verificado bajo el bloqueo de la fila del cargo y evento en `audit_events` (`record_control`); la idempotencia se apoya en el PK/UQ de la tabla y no escriben `operation_receipts`, `charge_histories` ni `change_log` (ver §16.2). Las lecturas/escrituras de archivos y cualquier red ocurren fuera de la transacción.
- La presentación del paciente confirma reporte, metadatos de evidencia y evento en `audit_events` juntos; los bytes se escriben fuera de la transacción y un fallo posterior deja a lo sumo un archivo huérfano sin efecto.
- Una respuesta perdida se recupera con el mismo `operationId` sin duplicar reporte, captura, pago ni efecto; `duplicate: true` identifica la recuperación.
- Las descargas de evidencia y comprobante se reautorizan en cada petición y devuelven `404` si el objeto falta o `503` si el almacenamiento privado no responde; los bytes nunca viajan en snapshot, delta, SSE, journal, logs ni auditoría.

## 16. Sincronización y analítica de facturación

Extiende §7–§8 sin cambiar las reglas existentes de snapshot/delta/SSE.

### 16.1 Audiencia financiera

Se añade la audiencia cerrada `billing`, separada de `members`, `owner` y las audiencias clínicas (§16.1 de la especificación). Solo los miembros con `billing_read` vigente reciben las proyecciones financieras en su alcance; la revisión completa (bandeja, declaración, evidencia) no se proyecta y sigue siendo consulta online con `billing_review`.

| Entidad | Audiencia | Campos proyectados |
|---|---|---|
| `billing_charge` | `billing` | `chargeId`, `patientId`, `appointmentId?`, `encounterId?`, `serviceId?`, `description`, `amount`, `currency`, `priceSource`, `status`, `balance{paid, outstanding, state}`, `issuedAt?`, `cancelledAt?`, `createdAt`, `version` |
| `billing_payment` | `billing` | `paymentId`, `chargeId`, `patientId`, `origin` (`patient_report`, `staff_entry`), `amount`, `currency`, `status`, `paidOn`, `registeredBy`, `updatedAt`, `version` |

Borradores (`draft`) no se proyectan a ninguna audiencia: solo cargos emitidos o cancelados. Capturas, comprobantes, referencias bancarias, notas internas, tasas y secretos de concesión nunca aparecen en snapshot, delta, SSE, journal, logs ni métricas; los grupos invisibles permiten avanzar el cursor sin cuerpos (§16.2). Un cambio de permiso financiero invalida las capturas/cursores del alcance afectado igual que un cambio de permisos clínico.

### 16.2 Delta y recuperación

El `change_log` registra los cambios financieros causados por emisión y cancelación de cargos (`CreateAndIssuePatientCharge`, `IssuePatientCharge`, `CancelPatientCharge`). Las operaciones de borrador (`CreatePatientCharge`, `UpdatePatientCharge`) confirman `operation_receipts`, `audit_events` y `charge_histories` sin emitir fila en `change_log` (migración `20261223_03`, coherente con §16.1). **Decisión de implementación (T24):** `change_log` exige un recibo de operación de un miembro con dispositivo (misma restricción documentada en §14.6), por lo que la aprobación, el rechazo, el `staff_entry` y la anulación —rutas HTTP con `operationId`, sin recibo de lote— **no generan fila de delta**: los consumidores los recuperan por la captura (snapshot), que siempre refleja cargos con saldo y pagos vigentes/anulados (y el escritorio actualiza su vista local al recibir la confirmación REST). Las presentaciones del paciente con concesión tampoco generan delta (sin dispositivo de miembro) y se recuperan por la bandeja online y el snapshot. Una aprobación con aviso perdido se recupera por snapshot o reintento idempotente sin duplicar el pago. Las concesiones y sus revocaciones no se proyectan: su gestión y validación son online.

### 16.3 Propiedad de integración

- `billing` posee cargos, reportes, pagos, comprobantes, tasas y concesiones. La concesión del paciente vive en `billing`; ningún otro componente la interpreta.
- `services` resuelve el precio efectivo mediante un caso de uso público; `billing` consume ese caso y congela la instantánea en el cargo. Ningún componente importa repositorios ajenos.
- `appointments`/`encounters` solo aportan validación de vínculo (misma cuenta/paciente) por casos/tipos públicos; crear/completar/cancelar citas o atenciones nunca genera cargos.
- La cancelación de una cita revoca sus concesiones ancladas dentro de la misma aceptación (D28), coordinada por el caso de uso de citas con el caso público de `billing`.

### 16.4 Analítica

El primer panel (D28) se sirve con `GET A/billing/metrics` (§15.2) sobre consultas acotadas de la base operativa: siete indicadores, filtros cerrados, totales por moneda sin revalorizar, cargado/saldo por fecha de emisión, cobrado por fecha de aprobación/registro y `annulments` con pagos anulados por `annulledAt` en la ventana semiabierta `[from, until)`. Los indicadores no leen evidencias ni contenido clínico y exigen `billing_read`. La analítica histórica pesada pertenece al componente `analytics` y su PostgreSQL separado; si el volumen lo exige, `billing` emitirá hechos mínimos (cuenta, tipo de hecho, importe, moneda, fechas, referencias) hacia el cursor ETL existente, sin capturas ni datos bancarios. Ninguna necesidad de gráficos habilita consultas sin límite sobre la transacción operativa.

---

## 17. Base común de especialidades, mediciones pediátricas y crecimiento LMS (Fase 1 · D31/D32)

Diseño HTTP y de sincronización propuesto para `T01` de [P-20261211-01-specialty-core-foundation](../tasks/P-20261211-01-specialty-core-foundation/plan.md) (sujeto a revisión en `C01`; no modifica `contracts/api-v1/` hasta la exportación oficial de `T09`).

### 17.1 Activación modular por cuenta (`SC-O01` / `D31`)

- **`SpecialtyModule`:** literal cerrado `"pediatrics" | "dentistry" | "neonatology" | "adolescent_medicine" | "orthodontics" | "endodontics" | "pediatric_dentistry"`.
- **`AccountResponse`:** añade `enabledSpecialtyModules: list[SpecialtyModule]`.
- **Acción batch `UpdateAccountSpecialtyModules`:**
  - Payload: `{ enabledSpecialtyModules: list[SpecialtyModule] }` con `expectedVersion` de cuenta; rechaza duplicados o sub-módulos sin su módulo padre (`422`).
  - Autorización: exclusiva del propietario (`403` para asistentes).
  - Efectos en la misma transacción: actualiza `accounts.enabled_specialty_modules` e incrementa `version`, emite recibo idempotente, registra `change_log` (audiencia administrativa de cuenta) y auditoría. Proyectado en `GET /account`, snapshot y delta.

### 17.2 Mediciones pediátricas, perfil perinatal y compatibilidad

- **Mediciones (`MeasurementKind`):** amplía `RecordPatientMeasurement`, `CorrectPatientMeasurement`, `GET /analytics/series` y metas medibles de `care_plans` con `"length"`, `"height"`, `"head_circumference"` y `"respiratory_rate"`, conservando intactas las 5 mediciones existentes.
- **Perfil clínico (`ClinicalProfileResponse` y `ClinicalProfileHistoryResponse`):** añaden `gestationalAgeWeeks: int | None`, `gestationalAgeDays: int | None` y `birthWeightG: int | None`.
- **Acción `SetPatientPerinatalProfile` (`clinical_profile read_write`):**
  - Payload tipado con `patientId`, `gestationalAgeWeeks` (`22..44 | null`), `gestationalAgeDays` (`0..6 | null`), `birthWeightG` (`200..7000 | null`) y `sourceType`, usando `expectedVersion` del perfil clínico.
  - Conserva `SetPatientSexAtBirth` 100% compatible hacia atrás para clientes existentes.

### 17.3 Crecimiento OMS oficial en días (5 indicadores · `D32`)

- **`GET /v1/accounts/{account_id}/patients/{patient_id}/analytics/growth?indicator=...`:** amplía `indicator` con `"head_circumference_for_age"` además de `"weight_for_age"`, `"length_height_for_age"`, `"weight_for_length"` y `"bmi_for_age"`. Exige `measurements read`.
- **`GrowthResponse`:** incluye `patientId`, `indicator`, `referenceCode`, `referenceVersion`, `referenceSha256`, `usesCorrectedAge` (`bool`) y `points`.
- **`GrowthPoint`:** incluye `measuredAt`, `value`, `ageDays` (`int`), `correctedAgeDays` (`int | None`), `xValue` (`str`), `xUnit` (`"days"` o `"cm"` para `weight_for_length`), `zScore` (`str | None`), `percentile` (`str | None`), `lengthHeightAdjustmentCm` (`str | None` cuando aplica salto $0.7\text{ cm}$), `limitExplanation` (`str | None`), `sourceMeasurementId` y `sourceVersion`.

### 17.4 Plantillas pediátricas

- `SpecialtyTemplateFields.specialty` y `SpecialtyTemplateResponse.specialty` amplían su literal cerrado a `"dentistry" | "pediatrics"` bajo `specialty_templates read_write`.

---

## 18. Módulo de Pediatría (Fase 2 · `2A–2D` · `D33`–`D36`)

Diseño HTTP, de sincronización y documental propuesto en `T01` de [P-20261213-01-pediatrics-module-api](../tasks/P-20261213-01-pediatrics-module-api/plan.md) (sujeto a revisión en `C01`; no modifica `contracts/api-v1/` hasta la exportación oficial de `T08`).

### 18.1 Antropometría avanzada, velocidad y vitales/PA AAP 2017 (`2A` · `measurements read`)

- **`GrowthResponse`:** añade campos opcionales `velocityGPerDay: str | None` y `signals: list[GrowthSignal]` (`code`, `severity: "info"`, `message`, `measuredAt`) para pérdida fisiológica neonatal ($7\text{–}10\%$, recuperación día 10–14) y cruce de $\ge 2$ carriles principales (`D34`).
- **`GET /v1/accounts/{account_id}/patients/{patient_id}/analytics/pediatric-vitals`:** requiere `measurements read`. Devuelve evaluación informativa no bloqueante de FC y FR según rango etario y percentil/clasificación de PA pediátrica AAP 2017 ($\ge 3$ años, cruzando Edad + Sexo + Percentil de Talla vigente), incluyendo `referenceVersion` y `referenceSha256`.

| Método | Ruta | Operación | Permiso |
|---|---|---|---|
| GET | `A/patients/{patient_id}/analytics/pediatric-vitals` | `getPatientPediatricVitals` | mediciones read |
| GET | `A/patients/{patient_id}/immunizations/schedule-evaluation` | `evaluatePatientImmunizationSchedule` | vacunas read |
| GET | `A/patients/{patient_id}/pediatric-development` | `listPatientPediatricDevelopment` | atenciones read |
| GET | `A/patients/{patient_id}/pediatric-development/{assessment_id}/history` | `listPatientPediatricDevelopmentHistory` | atenciones read |
| GET | `A/patients/{patient_id}/pediatric-screenings` | `listPatientPediatricScreenings` | atenciones read |
| GET | `A/patients/{patient_id}/pediatric-screenings/{screening_id}/history` | `listPatientPediatricScreeningHistory` | atenciones read |
| GET | `A/patients/{patient_id}/pediatric-physical-exams` | `listPatientPediatricPhysicalExams` | atenciones read |
| GET | `A/patients/{patient_id}/pediatric-physical-exams/{exam_id}/history` | `listPatientPediatricPhysicalExamHistory` | atenciones read |
| GET | `A/patients/{patient_id}/pediatric-adolescent` | `listPatientPediatricAdolescentAssessments` | atenciones read |
| GET | `A/patients/{patient_id}/pediatric-adolescent/{assessment_id}/history` | `listPatientPediatricAdolescentAssessmentHistory` | atenciones read |

### 18.2 Inmunizaciones extendidas y evaluación de esquema (`2B` · `immunizations read/read_write`)

- **`RecordPatientImmunization`, `UpdatePatientImmunization` y `PatientImmunizationResponse`:** añaden opcionales `cvxCode`, `manufacturer`, `expirationDate`, `fundingSource` (`"public" | "private" | "unknown"`), `adverseEventNote` y `contraindicationNote`.
- **`GET /v1/accounts/{account_id}/patients/{patient_id}/immunizations/schedule-evaluation`:** lectura pura (`immunizations read`) que evalúa esquema *catch-up* sin reinicio, dosis vencidas/próximas y avisos no bloqueantes (`live_vaccine_28d_spacing`, `rotavirus_window_exceeded`, `min_age_not_met`, `min_interval_not_met`).

### 18.3 Neurodesarrollo y tamizajes puntuados (`2C` · `encounters read/read_write`)

- **Acciones batch:**
  - `RecordPediatricDevelopmentAssessment`, `UpdatePediatricDevelopmentAssessment`, `InvalidatePediatricDevelopmentAssessment`.
  - `RecordPediatricScreening`, `UpdatePediatricScreening`, `InvalidatePediatricScreening`.
- **Rutas GET paginadas (`page` desde 1, `shows` 100 por defecto, máx. 500):**
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/pediatric-development` y `/pediatric-development/{assessment_id}/history`.
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/pediatric-screenings` y `/pediatric-screenings/{screening_id}/history`.
- **Autorización y `sync`:** protegidas bajo permiso clínico `encounters` (`D36`); proyectadas en snapshot, delta y `change_log` (excluidas de Hub público y búsqueda).

### 18.4 Dosificación ponderal y entregables a padres (`2D` · `clinical_documents`)

- **`PrescriptionItemInput` y `PrescriptionItemResponse`:** añaden opcionales `weightKgBasis`, `mgPerKgBasis`, `scheduleKind` (`"fixed" | "conditional"`), `conditionText` (obligatorio cuando `scheduleKind == "conditional"`) y `bottlesCount`. `PharmacyCopyItem` sigue omitiendo posología (`D29`).
- **`ClinicalDocument`:** admite `documentType = "parent_guidance"` y campos opcionales `safetyNettingNotes` / `anticipatoryGuidanceNotes` para generar PDF Carta privado autenticado (sin acceso desde Hub público ni acoplamiento con `vademecum`, `D33`/`D35`).

---

## 19. Módulo de Odontología (Fase 3 · `3A–3D` · `D37`–`D40`)

Diseño HTTP, batch y de sincronización propuesto en `T01` de [P-20261213-02-dentistry-module-api](../tasks/P-20261213-02-dentistry-module-api/plan.md) (sujeto a revisión en `C01`; conserva `contractVersion=1` y no modifica `contracts/api-v1/` hasta la exportación oficial de `T07`).

### 19.1 Odontograma en 3 capas y dentición mixta (`3A` · `specialty_templates`)

- **`DentalFindingFields`, `DentalFindingResponse` y `DentalFindingQuery`:** añaden `layer` (`"preexisting" | "active_finding" | "performed_treatment"`, por defecto `"active_finding"` en creación para retrocompatibilidad).
- **Catálogos ampliados:** `Surface` añade `"radicular"`; `FindingKind` añade `"amalgam"`, `"implant"`, `"root_remnant"`, `"fistula"`, `"mobility"`, `"periapical_lesion"`, `"leaking_restoration"`, `"sealant"`, `"endodontic_treatment"`; `TreatmentKind` añade `"endodontics"`, `"implant"`, `"prophylaxis"`, `"periodontal_therapy"`, `"prosthesis"`, `"sealant"`, `"orthodontics"`.
- **Inmutabilidad de `preexisting`:** `UpdateDentalFinding` y `ResolveDentalFinding` sobre un registro `layer="preexisting"` devuelven `409 INVALID_STATE_TRANSITION`; `InvalidateDentalFinding` sobre `preexisting` exige `correctionReason` no vacío.
- **Dentición mixta:** `toothFdi` acepta simultáneamente piezas permanentes (`11..48`) y temporales (`51..85`) y rechaza valores inválidos (`56..89`, etc.).

### 19.2 Periodontograma de 6 puntos (`3B` · `specialty_templates`)

| Método | Ruta | Operación | Permiso |
|---|---|---|---|
| GET | `A/patients/{patient_id}/periodontal-charts` | `listPatientPeriodontalCharts` | especialidad read |
| GET | `A/patients/{patient_id}/periodontal-charts/compare` | `comparePatientPeriodontalCharts` | especialidad read |
| GET | `A/patients/{patient_id}/periodontal-charts/{chart_id}` | `getPatientPeriodontalChart` | especialidad read |
| GET | `A/patients/{patient_id}/periodontal-charts/{chart_id}/history` | `listPatientPeriodontalChartHistory` | especialidad read |
| GET | `A/patients/{patient_id}/dental-sessions` | `listPatientDentalSessions` | especialidad read |
| GET | `A/patients/{patient_id}/dental-sessions/{session_id}` | `getPatientDentalSession` | especialidad read |
| GET | `A/patients/{patient_id}/dental-sessions/{session_id}/history` | `listPatientDentalSessionHistory` | especialidad read |
| GET | `A/patients/{patient_id}/dental-lab-orders` | `listPatientDentalLabOrders` | especialidad read |
| GET | `A/patients/{patient_id}/dental-lab-orders/{order_id}` | `getPatientDentalLabOrder` | especialidad read |
| GET | `A/patients/{patient_id}/dental-lab-orders/{order_id}/history` | `listPatientDentalLabOrderHistory` | especialidad read |
| GET | `A/patients/{patient_id}/dental/systemic-crosscheck` | `evaluateDentalSystemicCrosscheck` | especialidad read |

- **Rutas GET** (todas con `page`/`shows`, orden estable y autorización `specialty_templates read`):
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/periodontal-charts` (`listPatientPeriodontalCharts`).
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/periodontal-charts/compare?baselineChartId=...&currentChartId=...` (`comparePatientPeriodontalCharts`, registrada antes de `/{chart_id}`).
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/periodontal-charts/{chart_id}` (`getPatientPeriodontalChart`).
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/periodontal-charts/{chart_id}/history` (`listPatientPeriodontalChartHistory`).
- **Acciones batch (`specialty_templates read_write`):** `RecordDentalPeriodontalChart`, `UpdateDentalPeriodontalChart`, `InvalidateDentalPeriodontalChart`.
- **Modelos públicos:** `DentalPeriodontalChartResponse` incluye `teeth` (cada una con `toothFdi`, `isMissing`, `isImplant`, `mobilityGrade`, `furcationGrade` y 6 sitios `MB/B/DB/ML/L/DL` con `probingDepthMm`, `gingivalMarginMm`, `nicMm`, `bleedingOnProbing`, `suppuration`, `plaque`) y `summary` (`totalSites`, `bopSitesCount`, `bopPercent`, `pocketsGe4mmCount`, `maxProbingDepthMm`, `maxNicMm`). `DentalPeriodontalComparisonResponse` entrega deltas deterministas por pieza/sitio entre dos sesiones válidas.
- **Proyección `sync`:** entidad `dental_periodontal_chart` bajo audiencia `clinical_specialty_templates`.

### 19.3 Fases biológicas, `Plan A/B/C` y provisionales (`3C` · `care_plans`)

- **`CreatePatientCarePlan`, `UpdatePatientCarePlan` y `CarePlanResponse`:** incorporan opcionales `treatmentPhase` (`"1_urgency" | "2_hygienic_periodontal" | "3_restorative_endodontic" | "4_rehabilitation_prosthetic_orthodontic" | "5_maintenance"`), `clinicalLifecycleStatus` (`"proposed" | "approved" | "in_progress_provisional" | "completed" | "interrupted"`), `alternativeGroupId`, `alternativeLabel` (`"plan_a" | "plan_b" | "plan_c"`), `isSelectedAlternative`, `provisionalDueDate` y campo derivado `isProvisionalOverdue` (`bool`, calculado en lectura contra la fecha local de la cuenta).
- **Filtros GET en `/care-plans`:** añade `treatmentPhase`, `clinicalLifecycleStatus`, `alternativeGroupId` y `onlyOverdueProvisionals`.
- **Aislamiento financiero:** todos los esquemas usan `extra="forbid"` y prohíben cualquier campo de precio, presupuesto o cobro.

### 19.4 Evolución técnica por sesión y laboratorio dental (`3D` parte 1 · `specialty_templates`)

- **Rutas GET (`specialty_templates read`):**
  - `/dental-sessions`, `/dental-sessions/{session_id}`, `/dental-sessions/{session_id}/history` (`listPatientDentalSessions`, `getPatientDentalSession`, `listPatientDentalSessionHistory`).
  - `/dental-lab-orders`, `/dental-lab-orders/{order_id}`, `/dental-lab-orders/{order_id}/history` (`listPatientDentalLabOrders`, `getPatientDentalLabOrder`, `listPatientDentalLabOrderHistory`).
- **Acciones batch (`specialty_templates read_write`):** `RecordDentalSessionNote`, `UpdateDentalSessionNote`, `InvalidateDentalSessionNote`, `CreateDentalLabOrder`, `UpdateDentalLabOrder`, `InvalidateDentalLabOrder`.
- **Proyección `sync` y aislamiento:** entidades `dental_session_note` y `dental_lab_order` bajo audiencia `clinical_specialty_templates`; nunca se copian a `appointment_histories` ni se exponen en Hub público.

### 19.5 Imagenología tipada, consentimientos `CON` y cruce sistémico (`3D` parte 2)

- **Imagenología tipada (`diagnostic_results`):** `CreateDiagnosticReport`, `UpdateDiagnosticReport` y `DiagnosticReportResponse` añaden `imagingModality` (`"periapical" | "bitewing" | "panoramic" | "cbct" | "intraoral_photo" | "extraoral_photo"`) y `teethFdi: list[ToothFdi]`; `GET /diagnostic-reports` añade filtros `imagingModality` y `toothFdi`, conservando adjuntos S3 privados.
- **Consentimientos informados `CON` (`clinical_documents`):**
  - Acciones batch `CreateInformedConsentDraft` y `UpdateInformedConsentDraft` (`clinicalDocumentsDraft`), además de `EmitClinicalDocument`, `SupersedeClinicalDocument` y `VoidClinicalDocument` (solo propietario profesional).
  - Numeración `CON-YYYY-000001`, copia PDF privada `informed_consent` para firma manuscrita. Exclusión estricta de `patient_document_grants` y de `/v1/patient/documents` (`409 INFORMED_CONSENT_HUB_FORBIDDEN` si se intenta otorgar acceso público).
- **Cruce sistémico dental no bloqueante (`specialties`):**
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/dental/systemic-crosscheck` (`evaluateDentalSystemicCrosscheck`, requiere `specialty_templates read`).
  - Query opcionales: `plannedProcedure`, `plannedAnalgesic`, `plannedDurationDays`.
  - Respuesta `DentalSystemicCrosscheckResponse` con `patientId`, `evaluatedAt`, `missingReadSections` (secciones de alergias/medicación/condiciones/antecedentes no legibles por el actor) y `alerts` (códigos cerrados: `anticoagulant_bleeding_risk`, `bisphosphonate_onj_risk`, `penicillin_allergy`, `latex_allergy`, `anesthetic_allergy`, `pregnancy_precaution`, `hypertension_vasoconstrictor_precaution`, `diabetes_healing_infection_precaution`, `ketorolac_duration_ceiling`). Nunca emite diagnósticos ni bloquea la atención, y jamás se expone en Hub público ni búsqueda administrativa.

---

## 20. Odontopediatría y Sinergia Agenda $\leftrightarrow$ Clínica (Fase 4 · `4A–4C` · `D41`–`D43`)

Diseño HTTP, batch y de sincronización propuesto en `T01` de [P-20261214-01-pediatric-dentistry-synergy-api](../tasks/P-20261214-01-pediatric-dentistry-synergy-api/plan.md) (sujeto a revisión en `C01`; conserva `contractVersion=1` y no modifica `contracts/api-v1/` hasta la exportación oficial de `T05`).

| Método | Ruta | Operación | Permiso |
|---|---|---|---|
| GET | `A/patients/{patient_id}/dental/anesthetic-ceiling` | `evaluateDentalAnestheticCeiling` | especialidad read |
| GET | `A/patients/{patient_id}/pediatric-dental-preventive` | `listPatientPediatricDentalPreventive` | especialidad read |
| GET | `A/patients/{patient_id}/pediatric-dental-preventive/{record_id}` | `getPatientPediatricDentalPreventive` | especialidad read |
| GET | `A/patients/{patient_id}/pediatric-dental-preventive/{record_id}/history` | `listPatientPediatricDentalPreventiveHistory` | especialidad read |
| GET | `A/patients/{patient_id}/clinical-follow-up-suggestions` | `listPatientClinicalFollowUpSuggestions` | al menos una sección clínica read |
| GET | `A/appointments/{appointment_id}/clinical-context` | `getAppointmentClinicalContext` | citas read |

### 20.1 Tope ponderal AAPD de anestésicos locales (`4A` · `D41`)

- **`GET /v1/accounts/{account_id}/patients/{patient_id}/dental/anesthetic-ceiling` (`evaluateDentalAnestheticCeiling`, `specialty_templates read`):**
  - Query opcionales: `weightKgOverride` (`Decimal > 0` y `<= 300`, opcional) y `cartridgeVolumeMl` (`Decimal`, por defecto `1.8`, rango `0.5..5.0`).
  - Lee el último peso válido (`measurementKind = "weight"`) en `clinical_records/measurements` si el actor posee `measurements read`; en caso contrario registra `"measurements"` en `missingReadSections`. Si tampoco se provee `weightKgOverride`, responde con `weightSource = "missing"` y advertencia explícita sin inventar valores ni bloquear la atención.
  - Respuesta `DentalAnestheticCeilingResponse`: `patientId`, `evaluatedAt`, `referenceCode` (`"AAPD-LA-CEILING"`), `referenceVersion`, `cartridgeVolumeMl`, `weightKgUsed`, `weightMeasuredAt`, `weightSource` (`"measured" | "override" | "missing"`), `patientAgeYears`, `missingReadSections`, `warnings` y `agents: list[DentalAnestheticAgentCeiling]` (`agentCode`, `displayName`, `concentrationPercent`, `mgPerMl`, `mgPerCartridge`, `maxMgPerKg`, `absoluteMaxMg`, `weightBasedMaxMg`, `effectiveMaxMg`, `maxCartridgesExact`, `maxCartridgesSafeFloor`, `agePrecaution`).
  - Formulaciones cerradas (`D41`, cartucho estándar `1.8 ml`):

| `agentCode` | Fármaco y concentración | `mg/ml` | `mg/cartucho` (`1.8 ml`) | `mg/kg` | Techo absoluto | Precaución etaria |
|---|---|---:|---:|---:|---:|---|
| `lidocaine_2` | Lidocaína 2% | 20 | 36 | 4.4 | 300 mg | — |
| `articaine_4` | Articaína 4% | 40 | 72 | 7.0 | 500 mg | Precaución `< 4` años |
| `mepivacaine_2` | Mepivacaína 2% | 20 | 36 | 4.4 | 300 mg | — |
| `mepivacaine_3` | Mepivacaína 3% | 30 | 54 | 4.4 | 300 mg | — |
| `prilocaine_4` | Prilocaína 4% | 40 | 72 | 6.0 | 400 mg | — |
| `bupivacaine_0_5` | Bupivacaína 0.5% | 5 | 9 | 1.3 | 90 mg | Precaución `< 12` años |

  - Estrictamente informativo, no bloqueante y sin acoplamiento con `vademecum`.

### 20.2 Protocolos preventivos odontopediátricos tipados (`4B` · `D42`)

- **Rutas GET (`specialty_templates read`, paginadas con `page` desde 1 y `shows` hasta 500):**
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/pediatric-dental-preventive` (`listPatientPediatricDentalPreventive`).
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/pediatric-dental-preventive/{record_id}` (`getPatientPediatricDentalPreventive`).
  - `GET /v1/accounts/{account_id}/patients/{patient_id}/pediatric-dental-preventive/{record_id}/history` (`listPatientPediatricDentalPreventiveHistory`).
- **Acciones batch (`specialty_templates read_write`):**
  - `RecordPediatricDentalPreventive`, `UpdatePediatricDentalPreventive`, `InvalidatePediatricDentalPreventive`.
- **Modelos públicos camelCase (`extra="forbid"`):**
  - `PediatricDentalPreventiveFields` y `PediatricDentalPreventiveResponse`: `recordId`, `patientId`, `encounterId`, `recordedAt`, `capturedAtLocal`, `cariesRiskLevel` (`"low" | "moderate" | "high"`), `fluorideVarnishApplied`, `fluorideVarnishProduct`, `fluorideNextDueDate`, `sealantTeethFdi`, `eruptionStage` (`"pre_eruption" | "primary" | "mixed" | "permanent"`), `eruptingTeethFdi`, `exfoliatingTeethFdi`, `hygieneGuidanceGiven`, `dietCounselingGiven`, `ageGuidanceBand` (`"0_12m" | "1_3y" | "3_6y" | "6_12y" | "12_18y" | null`), `notes`, `recordStatus`, `correctionReason`, `createdAt`, `updatedAt`, `version`.
  - `PediatricDentalPreventiveHistoryItem`: instantánea completa por versión con `action` (`"created" | "updated" | "invalidated"`), `actorUserId`, `operationId` y `changedAt`.
- **Proyección `sync` y aislamiento:** entidad `pediatric_dental_preventive_record` bajo audiencia `clinical_specialty_templates`. Prohibido cualquier campo financiero/billing o exposición en búsqueda administrativa y Hub público.

### 20.3 Sinergia no invasiva Agenda $\leftrightarrow$ Clínica (`4C` · `D43`)

- **`GET /v1/accounts/{account_id}/patients/{patient_id}/clinical-follow-up-suggestions` (`listPatientClinicalFollowUpSuggestions`):**
  - Requiere que el actor sea miembro activo con al menos una sección clínica legible; cada fuente evalúa su propio permiso clínico (`encounters`, `immunizations`, `care_plans`, `specialty_templates`) e informa secciones omitidas en `missingReadSections`.
  - Respuesta `ClinicalFollowUpSuggestionsResponse`: `patientId`, `evaluatedAt`, `missingReadSections` y `suggestions: list[ClinicalFollowUpSuggestion]` con `suggestionKey`, `sourceKind` (`"pediatric_control" | "immunization_next_dose" | "dental_lab_order" | "dental_provisional" | "fluoride_varnish"`), `sourceEntityId`, `suggestedDate`, `urgency` (`"overdue" | "upcoming" | "routine"`), `neutralBookingLabel` (conjunto cerrado administrativo neutro: `"Control pediátrico sugerido"`, `"Refuerzo de vacunación"`, `"Prueba o cementado dental"`, `"Control de provisional dental"`, `"Control preventivo odontopediátrico"`), `suggestedDurationMinutes` y `clinicalRationale` (solo para la vista clínica del personal autenticado).
  - Jamás crea citas automáticamente ni copia `clinicalRationale`, diagnósticos, vacunas o notas clínicas hacia `appointment_histories`, recordatorios o Patient Hub público.
- **`GET /v1/accounts/{account_id}/appointments/{appointment_id}/clinical-context` (`getAppointmentClinicalContext`, `appointments read`):**
  - Respuesta `AppointmentClinicalContextResponse`: `appointmentId`, `patientId`, `serviceId`, `serviceName`, `enabledSpecialtyModules`, `recommendedModule` (`"pediatric_dentistry" | "pediatrics" | "dentistry" | "general"`), `isPediatricPatient` (`bool | null`, derivado únicamente de nacimiento/edad administrativa sin revelar historia clínica).
  - Orienta la vista inicial del módulo en el escritorio sin ocultar el historial clínico permitido ni exponer datos clínicos en rutas administrativas o del Hub público.

## 21. Módulo de Inventario de Consultorio (`inventory` · `D44` · `api-v1.3`)

Contrato HTTP y de sincronización de `inventory` (`P-20261216-01-practice-inventory-api`) bajo las convenciones de §1–§4 (`BaseModel` camelCase, `extra="forbid"`, paginación `page`/`shows` → `items`/`total`, idempotencia por `operationId` y aislamiento total frente a datos clínicos y facturación de pacientes).

### 21.1 Rutas de consulta (`inventory_read`)

- `GET /v1/accounts/{account_id}/inventory/summary` (`getInventorySummary`): resumen operativo de tablero (`outOfStockCount`, `lowStockCount`, `expiring30dCount`, `expiredCount`, `activeItemsCount`).
- `GET /v1/accounts/{account_id}/inventory/items` (`listInventoryItems`): listado paginado con filtros `q`, `category`, `itemKind`, `locationId`, `supplierId`, `stockStatus` (`"ok" | "low_stock" | "out_of_stock"`), `status` (`"active" | "inactive"`). Cada ítem proyecta `stockStatus` y `suggestedReorderQty` (`max(parLevel - currentQty, 0)`).
- `GET /v1/accounts/{account_id}/inventory/items/{item_id}` (`getInventoryItem`): ficha completa del artículo; cuando `itemKind == "expirable_consumable"` incluye lotes ordenados por FEFO (`expiresAt ASC, id ASC`) con `expiryBand` (`"expired" | "expiring_30d" | "expiring_60d" | "expiring_90d" | "valid"`).
- `GET /v1/accounts/{account_id}/inventory/items/{item_id}/movements` (`listInventoryItemMovements`): Kardex cronológico paginado del artículo.
- `GET /v1/accounts/{account_id}/inventory/batches/expiring` (`listExpiringInventoryBatches`): radar FEFO paginado filtrable por `band` (`"expired" | "expiring_30d" | "expiring_60d" | "expiring_90d"`).
- `GET /v1/accounts/{account_id}/inventory/locations` (`listInventoryLocations`) y `GET /v1/accounts/{account_id}/inventory/suppliers` (`listInventorySuppliers`): listados paginados filtrables por `q` y `status`.
- `GET /v1/accounts/{account_id}/inventory/restock-suggestions` (`listInventoryRestockSuggestions`): artículos activos con `currentQty <= minStock`, agrupables/ordenables por `preferredSupplierId` con `suggestedQty`.
- `GET /v1/accounts/{account_id}/inventory/restock-orders` (`listInventoryRestockOrders`) y `GET /v1/accounts/{account_id}/inventory/restock-orders/{order_id}` (`getInventoryRestockOrder`): historial y detalle de pedidos de reposición (`draft | sent | received | cancelled`).
- `GET /v1/accounts/{account_id}/inventory/templates` (`listInventoryTemplates`): catálogo estático de solo lectura filtrable por `profile` (`"general" | "pediatrics" | "dentistry"`).

### 21.2 Acciones tipadas en `POST /v1/accounts/{account_id}/sync/operations`

| Grupo | Acciones | Permiso requerido | Reglas clave |
|---|---|---|---|
| Permisos | `SetMemberInventoryPermissions` | Propietario (online) | Actualiza `inventoryRead`, `inventoryUse`, `inventoryManage` (`"none" \| "granted"`) con normalización jerárquica e invalida capturas/cursores `inventory`. |
| Ubicaciones y proveedores | `CreateInventoryLocation`, `UpdateInventoryLocation`, `SetInventoryLocationStatus`, `CreateInventorySupplier`, `UpdateInventorySupplier`, `SetInventorySupplierStatus` | `inventory_manage` | Edición con `expectedVersion`; unicidad case-insensitive por cuenta. |
| Catálogo y plantillas | `CreateInventoryItem`, `UpdateInventoryItem`, `SetInventoryItemStatus`, `ApplyInventoryTemplate` | `inventory_manage` | `ApplyInventoryTemplate` es idempotente por `templateItemCode` sin sobrescribir artículos existentes. |
| Uso diario y conteo | `RecordInventoryUsage`, `SubmitInventoryCycleCount` | `inventory_use` | `RecordInventoryUsage` descuenta por delta (`qty > 0`); si `itemKind == "expirable_consumable"` y se omite `batchId`, consume en orden FEFO excluyendo vencidos/cuarentena (`IN-O04`). Rechaza con `409 INSUFFICIENT_STOCK` si no alcanza el stock (`IN-O03`). `SubmitInventoryCycleCount` reconcilia en una transacción generando `cycle_count_adjustment` solo en ítems con diferencia; en `expirable_consumable` descuenta faltantes FEFO manteniendo `sum(batches) == currentQty` y rechaza sobrantes sin lote (`BATCH_REQUIRED_FOR_EXPIRABLE`). |
| Entradas, mermas, lotes e instrumental | `RecordInventoryRestockIn`, `RecordInventoryWaste`, `SetInventoryBatchQuarantine`, `UpdateInventoryInstrumentStatus` | `inventory_manage` | `RecordInventoryRestockIn` admite `batchCode`/`expiresAt` (obligatorios en `expirable_consumable`) y `unitCost`/`costCurrency` opcionales; rechaza ingreso sobre lote en cuarentena (`BATCH_UNAVAILABLE`). `SetInventoryBatchQuarantine` persiste `quarantineReason`. `UpdateInventoryInstrumentStatus` aplica solo a `reusable_instrument`. |
| Órdenes de reposición | `CreateInventoryRestockOrder`, `UpdateInventoryRestockOrder`, `MarkInventoryRestockOrderSent`, `ReceiveInventoryRestockOrder`, `CancelInventoryRestockOrder` | `inventory_manage` | `ReceiveInventoryRestockOrder` suma existencias, crea lotes si aplica, registra `purchase_in` en Kardex y guarda costo unitario opcional en decimal exacto. |

### 21.3 `AccessResponse`, audiencia `sync` y aislamiento

- `AccessResponse` incorpora `inventoryPermissions: { inventoryRead, inventoryUse, inventoryManage }` (`"none" | "granted"`).
- Las capturas `REPEATABLE READ` y páginas incrementales de `sync` utilizan la audiencia cerrada `inventory` (con acceso validado por `inventory_read`), proyectando `inventory_location`, `inventory_supplier`, `inventory_item`, `inventory_batch`, `inventory_movement` e `inventory_restock_order`.
- `inventory` nunca expone datos clínicos ni recibe información de pacientes; ningún endpoint público del Patient Hub consulta ni publica existencias de inventario.

---

## 22. Historia Clínica Pediátrica Integral — Normativa Venezuela (MPPS / PAI-SVPP / LOPNNA · `D48`–`D52` · aprobado en `C01` 2026-12-21)

Diseño HTTP, de operaciones por lote y de sincronización aprobado en `C01` (2026-12-21) de [P-20261221-01-pediatrics-ve-clinical-record-api](../tasks/P-20261221-01-pediatrics-ve-clinical-record-api/plan.md). Conserva `contractVersion=1`, `BaseModel` camelCase, `extra="forbid"`, paginación `page`/`shows` (`items`/`total`), los **12 permisos clínicos publicados** y contratos exportados en `contracts/api-v1/` (`T12`).

Las 4 rutas GET implementadas en `T05`/`T10` están publicadas en el catálogo canónico de §18.1 (y las 3 rutas GET ampliadas conservan sus filas vigentes en §§17–18):

- `GET A/patients/{patient_id}/pediatric-physical-exams` (`listPatientPediatricPhysicalExams`, permiso `encounters read`).
- `GET A/patients/{patient_id}/pediatric-physical-exams/{exam_id}/history` (`listPatientPediatricPhysicalExamHistory`, permiso `encounters read`).
- `GET A/patients/{patient_id}/pediatric-adolescent` (`listPatientPediatricAdolescentAssessments`, permiso `encounters read` + propietario/profesional si `isConfidential=true`).
- `GET A/patients/{patient_id}/pediatric-adolescent/{assessment_id}/history` (`listPatientPediatricAdolescentAssessmentHistory`, permiso `encounters read` + propietario/profesional si `isConfidential=true`).
- Rutas ampliadas retrocompatibles:
  - `GET A/patients/{patient_id}/immunizations/schedule-evaluation` (`evaluatePatientImmunizationSchedule`, vacunas read, query opcional `scheduleProfile`).
  - `GET A/patients/{patient_id}/analytics/growth` (`getPatientGrowth`, mediciones read, queries opcionales `includeReferenceBands`, `referenceCode`).
  - `GET A/patients/{patient_id}/analytics/pediatric-vitals` (`getPatientPediatricVitals`, mediciones read, respuesta ampliada `<3a`, PAM e hipotensión).

### 22.1 Identificación venezolana, domicilio y expediente por cuenta (`D48`)

- **`IdentifierData.documentType` y `PatientIdentifierResponse.documentType`:** amplían el literal cerrado a `"national_id" | "passport" | "school_id" | "birth_certificate"`. `documentNumber` admite texto alfanumérico no vacío (`minLength=1`), preservando ceros a la izquierda y prefijos significativos.
- **`PatientFields` y `PatientPatch`:** añaden `homeAddress: str | None` (`minLength=1`, `maxLength=500`).
- **`PatientProfileResponse`:** añade `homeAddress: str | None` y `medicalRecordNumber: str | None` (`HC-000001`, de solo lectura, asignado automáticamente por el servidor dentro de `transaction(db)`; `null` mientras un `RegisterPatient` offline esté pendiente de sync, con backfill determinista para filas existentes). Ninguno de estos campos se expone en el Patient Hub público. Bajo **LOPNNA**, todo menor `<18` años requiere representante legal activo (`isResponsibleContact=true`) para completitud pediátrica incluso si posee `school_id`, `birth_certificate` o `national_id`.

### 22.2 Perfil perinatal, antecedentes, alergias, medicación, consulta dual y examen físico (`D49`)

- **`SetPatientPerinatalProfilePayload`, `ClinicalProfileResponse` y `ClinicalProfileHistoryResponse`:** añaden opcionales `deliveryMode` (`"vaginal" | "cesarean" | "assisted" | "unknown"`), `apgar1min` (`0..10`), `apgar5min` (`0..10`), `birthLengthCm` (`20..70`), `birthHeadCircumferenceCm` (`15..55`), `bloodTypeRh` (`"A+" | "A-" | "B+" | "B-" | "AB+" | "AB-" | "O+" | "O-" | "unknown"`), `prenatalVisitsCount` (`0..40`), `prenatalComplicationsNote`, `perinatalComplicationsNote`, `nicuStayDays` (`0..365`) y `neonatalJaundice` (`bool | null`). **Regla Día 0:** `analytics` lee exclusivamente `measurements` (no sintetiza puntos duplicados desde el perfil perinatal).
- **Antecedentes, alergias y medicación declarada:**
  - `AntecedentCategory`: añade `"perinatal"`, `"feeding_nutrition"`, `"social_biopsychosocial"` y `"gyneco_obstetric"`.
  - `AllergyFields` / respuestas: añade `reactionSeverity: "mild" | "moderate" | "severe" | "anaphylaxis" | "unknown" | None`.
  - `DeclaredMedicationFields` / respuestas: añade `medicationCategory: "prescription" | "otc" | "herbal_supplement" | "unknown" | None`.
- **Consulta dual e ICE/SOCRATES (`encounters`):** `EncounterFields` y respuestas añaden opcionales `encounterKind` (`"general" | "well_child" | "morbidity"`, estrictamente ortogonal a `isAdolescentConfidential`), `informantContactId` (FK misma cuenta a `contact_people`), `iceIdeas`, `iceConcerns`, `iceExpectations`, `whyNowNote` y `socratesSummary`.
- **Examen físico pediátrico tipado (`pediatric_physical_exams`, permiso `encounters`, máx. 1 activo por `encounterId`):**
  - Acciones batch: `RecordPediatricPhysicalExam`, `UpdatePediatricPhysicalExam`, `InvalidatePediatricPhysicalExam`.
  - Payload/Respuesta camelCase (`extra="forbid"`): `examId`, `patientId`, `encounterId`, `examinedAt`, `capturedAtLocal`, `ageStage`, los 8 pares `<system>Status`/`<system>Note` (`generalAppearance`, `skin`, `headEnt`, `cardiopulmonary`, `abdomen`, `genitourinary`, `musculoskeletal`, `neurological`, todos default `"not_examined"` por `R17` y nota prohibida cuando `"not_examined"`), `anteriorFontanelleStatus`, `ortolaniBarlowStatus`, `meningealSignsStatus`, los 4 reflejos arcaicos `0–2m` (`reflexRootingStatus`, `reflexSuckingStatus`, `reflexMoroStatus`, `reflexPalmarGraspStatus`), `summaryNotes`, `recordStatus`, `correctionReason`, `createdAt`, `updatedAt`, `version`.
- **Tamizajes e hitos (`pediatric_development`):**
  - `ScreeningInstrumentCode`: añade `"rop_screening"` y `"headsss"`.
  - `PediatricDevelopmentFields` y respuestas: añaden `milestonesAchievedCodes: list[str]`, `milestonesPendingCodes: list[str]` (disjuntos, sin duplicados) y `executiveFunctionNotes: str | None`.

### 22.3 Esquema vacunal Venezuela `ve_pai_svpp`, certificado `VAC` y `doseBasisMode` (`D50`)

- **`GET A/patients/{patient_id}/immunizations/schedule-evaluation`:** añade query opcional `scheduleProfile` (`"ve_pai_svpp" | "cdc_cdsi"`; por defecto `"ve_pai_svpp"` si `account.locationCountry == "VE"`, `"cdc_cdsi"` en otros países). La respuesta añade `scheduleProfile`, `scheduleVersion` y, por cada serie, `programTier` (`"pai_mpps" | "svpp_complementary" | "standard"`). **Separa estrictamente `"polio"` (5 dosis) y `"dtap_hib"` (5 dosis)** como series independientes (Pentavalente mapea a `("dtap_hib", "hepb")`, Hexavalente a `("dtap_hib", "hepb", "polio")`), añade `"meningococcal"` (SVPP) en `AntigenSeriesCode` conservando `"dtap_hib_polio"` para retrocompatibilidad con `cdc_cdsi`, y evalúa **Influenza por ventana móvil de 12 meses** (`<9` años primera vez = 2 dosis separadas `>=28` días; luego 1 anual), preservando *catch-up* sin reinicio y separación `>=28` días entre vivas atenuadas.
- **Certificado vacunal privado `VAC` (`clinical_documents`):**
  - `DocumentType` y `CopyKind` añaden `"vaccination_certificate"` (prefijo secuencial **`VAC-YYYY-000001`**).
  - Acciones batch: `CreateVaccinationCertificateDraft` (`patientId`, `appointmentId?`, `encounterId?`, `scheduleProfile?: "ve_pai_svpp" | "cdc_cdsi"` default `"ve_pai_svpp"`, `generalInstructions?`, `extra="forbid"`) y `UpdateVaccinationCertificateDraft` (`appointmentId?`, `encounterId?`, `scheduleProfile?`, `generalInstructions?`, al menos 1 campo, `extra="forbid"`) bajo `clinicalDocumentsDraft`, más `EmitClinicalDocument`, `SupersedeClinicalDocument` y `VoidClinicalDocument` (solo propietario profesional).
  - En `EmitClinicalDocument` se congelan las instantáneas inmutables `guardianSnapshot` (representante legal responsable cuando el paciente es menor) y `vaccinationSnapshot` (dosis activas `valid` + `vaccinationSummary` bajo `scheduleProfile`, excluyendo `entered-in-error` y cualquier dato confidencial adolescente) y se genera `qr_token_hash` para verificación pública mínima sin datos del menor (`QrVerificationResponse`, igual que `REC`/`ORD`/`GUI`, confirmado en `C01`).
  - `POST A/clinical-documents/{document_id}/grants` rechaza `vaccination_certificate` con `409 VACCINATION_CERTIFICATE_HUB_FORBIDDEN` (exclusión total de Hub público y WhatsApp).
- **`PrescriptionItemInput` y `PrescriptionItemResponse`:** añaden `doseBasisMode: "per_day" | "per_dose"` (por defecto `"per_day"`). Sin importaciones ni acoplamiento con `vademecum` (`D33`).

### 22.4 Prematuros (INTERGROWTH-21st Preterm), bandas OMS/prematuros, 4 mediciones y PA/PAM `<3a` (`D51`)

- **`GET A/patients/{patient_id}/analytics/growth`:**
  - Queries opcionales: `includeReferenceBands: bool = false` y `referenceCode: "who2006" | "who2007" | "intergrowth21_preterm" | None`. (**INTERGROWTH-21st Preterm** aprobada en `C01` como alternativa abierta verificada con SHA-256 frente a Fenton `CC BY-NC-ND`, automático si `corrected_age_days < 0`, exclusivamente Peso/Longitud/PC en nacidos `<37` semanas.)
  - `GrowthPoint` añade `postmenstrualWeeks: str | None`.
  - `GrowthResponse` añade `referenceBands: list[GrowthReferenceBandPoint]` (`xValue`, `xUnit`, `p3`, `p15`, `p50`, `p85`, `p97`, `sdNeg3`, `sdNeg2`, `sdNeg1`, `sd0`, `sdPos1`, `sdPos2`, `sdPos3`) sobre una **malla determinista muestreada de `40–60` puntos** en la ventana del paciente, calculadas estrictamente desde filas LMS verificadas con SHA-256.
- **`MeasurementKind` (en `clinical_records`, `analytics` y `care_plans`):** añade `"mid_upper_arm_circumference"`, `"abdominal_circumference"`, `"thoracic_circumference"` y `"anterior_fontanelle"` (todas en `"cm"`).
- **`PediatricBpEvaluation` (`GET A/patients/{patient_id}/analytics/pediatric-vitals`):** añade opcionales `mapMmhg`, `referenceSource` (`"aap_2017" | "neonatal_under_3y_orientative"`), `hypotensionThresholdSbp`, `hypotensionSignal` (`bool`), `orientativeRangeSummary` (`str | None`) y categorías informativas no bloqueantes `"orientative_under_3y"` y `"below_hypotension_threshold"`.

### 22.5 Medicina del Adolescente y confidencialidad LOPNNA (`D52`)

- **`pediatric_adolescent_assessments` (permiso `encounters` + actor propietario/profesional si confidencial):**
  - Acciones batch: `RecordPediatricAdolescentAssessment`, `UpdatePediatricAdolescentAssessment`, `InvalidatePediatricAdolescentAssessment`.
  - Payload/Respuesta camelCase (`extra="forbid"`): `assessmentId`, `patientId`, `encounterId`, `assessedAt`, `capturedAtLocal`, `isConfidential` (`bool`, default `true`), `tannerBreastGenital` (`1..5 | null`), `tannerPubicHair` (`1..5 | null`), `tannerTesticularVolumeMl` (`1..30 | null`), `thelarcheAgeYears`, `pubarcheAgeYears`, `menarcheAgeYears`, `lastMenstrualPeriodDate`, `menstrualCycleNotes`, `headsssHome`, `headsssEducation`, `headsssActivities`, `headsssDrugs`, `headsssSexuality`, `headsssSuicideMood`, `headsssSafety`, `summaryNotes`, `recordStatus`, `correctionReason`, `createdAt`, `updatedAt`, `version`.
- **Bandera `isAdolescentConfidential: bool = false` en `encounters` y `patient_notes`:**
  - Exige actor propietario (`context.owner`; `403` para asistentes), permiso `read_write` en la sección y módulo `adolescent_medicine` activo (`SPECIALTY_MODULE_DISABLED`, `rejected` en lote al crear o escalar a `true`; correcciones/anulaciones existentes siguen permitidas para `context.owner`).
  - `isAdolescentConfidential` es estrictamente ortogonal a `encounterKind` (`"general" | "well_child" | "morbidity"`), permitiendo marcar como confidencial cualquier consulta de un adolescente.
  - Exclusión incondicional en `/clinical-history` (`patient_clinical_timeline.is_confidential = false` para no-propietarios), historiales (versiones previas confidenciales filtradas tras `true → false`), enlaces `encounter_id` entre módulos (`include_confidential=false` por defecto), lecturas directas, snapshots y deltas `sync` (la audiencia `"owner"` exige además la sección clínica correspondiente en el cursor), `parent_guidance`, `vaccination_certificate`, búsqueda administrativa (`GET /patients`), `appointment_histories`, sugerencias `D43`, WhatsApp y Patient Hub público.

### 22.6 Resumen de 8 nuevas acciones batch, proyecciones `sync` y permisos

| Acción batch | Permiso / restricción | Audiencia `sync` |
|---|---|---|
| `RecordPediatricPhysicalExam`, `UpdatePediatricPhysicalExam`, `InvalidatePediatricPhysicalExam` | `encounters read_write` | `clinical_encounters` |
| `CreateVaccinationCertificateDraft`, `UpdateVaccinationCertificateDraft` | `clinicalDocumentsDraft` (emisión/sustitución/anulación solo propietario profesional) | `clinical_documents` |
| `RecordPediatricAdolescentAssessment`, `UpdatePediatricAdolescentAssessment`, `InvalidatePediatricAdolescentAssessment` | `encounters read_write` + `adolescent_medicine` activo + propietario/profesional si `isConfidential=true` | `owner` si `isConfidential=true`, `clinical_encounters` si `false` |

- **Proyecciones `sync`:** añade `pediatric_physical_exam` y `pediatric_adolescent_assessment`; mantiene `clinical_encounter`, `patient_note` y `pediatric_adolescent_assessment` bajo audiencia `owner` cuando son confidenciales (emitiendo `remove` hacia la audiencia clínica de asistentes — suprimido para `context.owner` — y `upsert` hacia `owner` si transicionan de `false` a `true`).
- **Invariantes:** conserva los 12 permisos clínicos vigentes, cero importaciones hacia `vademecum` o `billing`, cero diagnósticos automatizados y cero fuga de datos clínicos o confidenciales hacia el Patient Hub público.

### 22.7 Remediación integral de Pediatría (`D54`–`D58`)

- **Crecimiento y PA pediátrica (`D54`):** `bp_tables.json` usa exclusivamente Tablas 4 y 5 oficiales AAP 2017 (`3–17` años); `PediatricBpEvaluation` añade opcionales `heightPercentileReference` (`"who2006" | "who2007"`) y `referenceNote`. FC/FR usan edad civil exacta (`0–18` años). `/analytics/series` proyecta fechas en la zona horaria de la cuenta.
- **Submódulo `neonatology` (`D55`):** `rop_screening` exige `neonatology` activo para escritura/edición; `GrowthResponse` expone `neonatologyModuleActive: bool`.
- **`parent_guidance` en Patient Hub (`D56`):** `POST A/clinical-documents/{document_id}/grants` rechaza `parent_guidance` con `409 PARENT_GUIDANCE_HUB_FORBIDDEN`; `PatientClinicalDocumentView` omite `safetyNettingNotes` y `anticipatoryGuidanceNotes`.
- **Tamizajes (`D57`):** `ScreeningInstrumentCode` suma `"denver_ii"` y `"peds"`; `phq9a` y `epds` permiten `riskBand` `"high"`/`"refer"` con puntaje total bajo e incluyen `selfHarmIdeationPositive: bool | None`; `asq3` suma 5 sub-puntajes opcionales `0..60` (`asq3CommunicationScore`, `asq3GrossMotorScore`, `asq3FineMotorScore`, `asq3ProblemSolvingScore`, `asq3PersonalSocialScore`); `mchat_rf`/`phq9a`/`epds`/`asq3` exigen enteros; `newborn_pulse_ox` (`0..100`) y `hemoglobin_12m` (`0..30`).
- **Confidencialidad LOPNNA (`D58`):** `UpdatePatientEncounter(isAdolescentConfidential: false → true)` devuelve `409 INVALID_STATE_TRANSITION` si existen hijos no confidenciales vinculados (listando los tipos). `emit_clinical_document` re-verifica `encounter_id` y `VAC` excluye dosis ligadas a atenciones confidenciales.
- **Documentos y validaciones (`T08`–`T11`):** `CreateVaccinationCertificateDraft.scheduleProfile` pasa a opcional (`None`, derivado de `account.locationCountry`); `VaccinationDoseSnapshot` suma `productName` y `administratorName`; `PrescriptionItem.mgPerKgBasis <= 99999.999`; `ClinicalEntryType` suma `"pediatric_development_assessment"` y `"pediatric_screening"`; payloads de `encounters`, `notes`, `pediatric_development` y `pediatric_adolescent` aplican `strict=True` en booleanos y enteros.

## 23. Medicina General Fluida y Base Clínica Transversal — Ola 1 (`D59`–`D61`)

- **Catálogo CIE-10 ambulatorio (`D59`):** `GET A/clinical/icd10` consulta el catálogo estático en español de 3–4 caracteres (14,485 códigos, fuente DGIS México `CAT_DIAGNOSTICOS` bajo Términos de Libre Uso MX) con `q` y paginación estándar. `patient_conditions` suma `icd10Code?` e `icd10Display?` retrocompatibles, y `encounter_diagnoses` modela diagnósticos por atención (`AddEncounterDiagnosis`, `UpdateEncounterDiagnosis`, `InvalidateEncounterDiagnosis`) con soporte CIE-10 opcional, proyección en timeline (`entryType="encounter_diagnosis"`) y guarda LOPNNA (`D58`).
- **Credenciales `CD-O02` y documentos `REP` / `CST` / `REF` (`D60`):** `professionals` y `UpdateProfessionalProfile` incorporan `licenseMpps`, `medicalBoardNumber`, `specialtyTitle` y `professionalSubtitle`, proyectados en `ProfessionalSnapshot` de todos los PDFs al emitir. `clinical_documents` añade `medical_leave` (`REP-YYYY-000001`), `medical_certificate` (`CST-YYYY-000001`) y `specialist_referral` (`REF-YYYY-000001`) en tablas satélite 1:1 (`medical_leave_details`, `medical_certificate_details`, `specialist_referral_details`); los tres quedan excluidos de `patient_document_grants` en Patient Hub (`D56`) y sujetos a la guarda LOPNNA (`D58`).
- **Examen físico de adulto y campos personalizados `"general"` (`D61`):** `general_physical_exams` (8 sistemas adultos tipados bajo permiso `encounters`, iniciando en `not_examined`, nota prohibida si `not_examined`, máx. 1 válido por atención) exige `enabled_specialty_modules == []` (`is_general_medicine_mode`) para captura/edición activa y conserva lectura histórica en solo lectura si se activan otros módulos (`D31`). `TemplateSpecialty` amplía su dominio a `"general" | "dentistry" | "pediatrics"` para habilitar campos personalizados propios del médico general.

## 24. Operación Diaria Recepción ↔ Consultorio — Ola 2

- **Estado operativo de sala de espera (`arrivalStatus`):** `appointments` y `appointment_histories` añaden `arrivalStatus` (`not_arrived | waiting | in_consultation | checked_out`, por defecto `not_arrived`) y los instantes opcionales `arrivedAt`, `consultationStartedAt` y `checkedOutAt` sin alterar el enum cerrado `Appointment.status`. `GET A/appointments` admite filtro opcional `arrivalStatus` (índice parcial `ix_appointments_account_active_arrival` para `waiting | in_consultation`).
- **Matriz cruzada estricta y flujo en solitario:**
  - `ConfirmAppointment`: exige `status = scheduled` y `arrivalStatus = not_arrived`.
  - `CheckInAppointment` (`checked_in`): exige `status in (scheduled, confirmed)` y `arrivalStatus = not_arrived` (prohibido en `cancelled | completed | no_show`).
  - `StartAppointmentConsultation` (`consultation_started`): exige `status in (scheduled, confirmed)` y `arrivalStatus in (not_arrived, waiting)` para permitir al médico operando solo saltar recepción.
  - `CheckOutAppointment` (`checked_out`): exige `arrivalStatus = in_consultation` tanto si `status` sigue `scheduled | confirmed` como si ya pasó a `completed`.
  - `RescheduleAppointment` y `CancelAppointment`: permitidos solo en `not_arrived | waiting` (prohibidos en `in_consultation | checked_out`, evitando el bypass `Reschedule → Cancel` y la pérdida de tiempos de atención cerrada); reinician `arrivalStatus = not_arrived` y limpian los tres instantes operativos.
  - `CompleteAppointment`: permitido en `not_arrived | in_consultation | checked_out` (prohibido en `waiting` para evitar estado terminal estancado); no exige `CheckIn` previo.
  - `MarkAppointmentNoShow`: exige `status in (scheduled, confirmed)` y `arrivalStatus = not_arrived`.
- **Sincronización y aislamiento de `billing`:** los campos operativos viajan en snapshots, deltas y SSE de `sync` bajo audiencia `"members"` sin exponer `bookingReason` ni datos clínicos. Las tres acciones nuevas no importan ni consultan `billing`; `CancelAppointment` conserva únicamente su revocación local de grants (`D28`).

## 25. Confianza Médico-Legal y Portabilidad — Ola 3 (`D62`)

- **Cierre formal de atenciones (`clinicalLockStatus`):** `clinical_encounters` y `clinical_encounter_histories` añaden `clinicalLockStatus` (`open | closed`, por defecto `open`), `closedAt` y `closedByUserId` (con defaults retrocompatibles en `PatientEncounterResponse` y `PatientEncounterHistoryResponse` para recibos y `ChangeLog` legados). `PatientEncounterHistoryResponse.action` añade `"closed"`.
  - `ClosePatientEncounter` exige propietario con perfil profesional activo vinculado a la cuenta (`403 AccessDenied` en cualquier otro caso).
  - `UpdatePatientEncounter` sobre una atención `closed` rechaza con `ENCOUNTER_CLOSED` (`409` en HTTP / `OperationResult(status="rejected", error.code="ENCOUNTER_CLOSED")` en lote); igual comportamiento para mutaciones sobre `encounter_diagnoses` y `general_physical_exams` vinculados a una atención `closed`.
  - `InvalidatePatientEncounter` sobre una atención `closed` exige `owner` y `correctionReason` no vacío, preservando `clinicalLockStatus`, `closedAt` y `closedByUserId`, marcando en timeline sus adendas como `entered-in-error` y emitiendo `remove` en `sync` para evitar adendas huérfanas.
  - Cerrar no bloquea vincular informes diagnósticos tardíos ni documentos clínicos de seguimiento mientras `recordStatus = "valid"`.
  - `ClosePatientEncounter` persiste `clinical_section = "encounters"` en su recibo para auditar lecturas posteriores (`ReadOperationResult`).
- **Adendas inmutables (`clinical_encounter_addenda`):** `AddPatientEncounterAddendum` crea registros append-only (`version = 1`, sin `UPDATE`/`DELETE` en PostgreSQL) **únicamente** sobre consultas válidas en estado `closed` (rechazada con `INVALID_STATE_TRANSITION` en `open` y en `entered-in-error`). Hereda `isAdolescentConfidential`, se proyecta en `patient_clinical_timeline` (`entryType="clinical_encounter_addendum"`) y en `sync` bajo audiencia `("clinical_encounters", "owner")`, y participa en la guarda `D58` (`linked_non_confidential_child_types`). Los snapshots y `GET A/patients/{patient_id}/encounter-addenda` excluyen adendas cuya atención padre esté en `entered-in-error`.
- **Exportación portable auditada (`owner`-only):**
  - `GET A/exports/patients.csv` (en `patients`): streaming paginado por clave (primer lote y `AuditEvent` `ExportPatientsCsv` dentro de `REPEATABLE READ`) con sanitización anti-*CSV/Formula Injection* (prefijo `'` ante `=`, `+`, `-`, `@`, `\t`, `\r`, `\n`, incluso precedidos por espacios).
  - `GET A/exports/patients/{patient_id}` (en `sync`, cima del DAG sin acoplar `patients` a datos clínicos): transacción `REPEATABLE READ` con JSON Pydantic tipado con ficha administrativa y todas las secciones clínicas vigentes (incluyendo `encounterDiagnoses`, `generalPhysicalExams` y `encounterAddenda`, excluyendo `entered-in-error` y `voided` por defecto salvo `includeEnteredInError=true`, omitiendo `reportId` de informes invalidados en adjuntos, y referenciando rutas de descarga de adjuntos/PDFs binarios); registra `AuditEvent` (`ExportPatientClinicalRecord`).
  - Cualquier actor sin rol `owner` recibe `403`.
