# Task List: P-20261221-02-registration-api

**Plan:** [plan.md](plan.md)
**Updated:** 2026-12-21

## T01: Formalizar `D53` y la especificación de registro nativo e invitaciones

**Status:** Done

**Description:** Documentar la decisión propuesta `D53` en `docs/decisions.md` (registro autoservicio detrás de `nightingale-api` vía Authentik Admin REST API, `is_active: true` inmediato, verificación de correo diferida a `D46`, sin enlace automático por correo según `D06` y sin migración Alembic), detallar de forma narrativa `POST /v1/auth/register`, `AuthConfigResponse.registrationSupported` y `InvitationResponse.accountDisplayName` en `docs/access-design.md` y `docs/api-v1.md` (sin añadir todavía la fila en la tabla de rutas para no romper `export_contracts.py`), y actualizar la configuración local en `docs/operations/development.md`.

**Component owner:** `authorization` / `accounts` / documentación normativa (`docs/`).

**Contracts & data affected:** `docs/decisions.md` (`D53`), `docs/access-design.md`, `docs/api-v1.md` (solo narrativa), `docs/operations/development.md` (sin cambios SQL/Alembic).

**Transaction boundary:** N/A (solo documentación).

**Sync & consumer impact:** Ninguno sobre `sync`; fija el contrato que implementan `T02`–`T05` y consumirá `nightingale`.

**Acceptance criteria:**
- [x] `D53` queda redactada en `docs/decisions.md` extendiendo `D09`/`D45`, explicando la elección de Admin API con `reset_user_password`, chequeo de email único, compensación y rate-limit en `Cache`.
- [x] `docs/access-design.md` y la sección narrativa de `docs/api-v1.md` especifican `NativeRegisterRequest`, `registrationSupported`, códigos HTTP (`201`, `409`, `422`, `429`, `503`) y `InvitationResponse.accountDisplayName` sin tocar la tabla de rutas.
- [x] `docs/operations/development.md` documenta la variable `OIDC_AUTHENTIK_API_TOKEN` y la cuenta de servicio mínima `nightingale-registrar`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_project_structure.py -v` → `Ran 10 tests in 8.099s — OK`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 6.139s — OK`
- [x] Manual check: `docs/api-v1.md` solo añadió narrativa `D53` (sin fila nueva en tabla §3). `uv run python scripts/export_contracts.py --check` superó la paridad de rutas/acciones (`documents()`) y solo reportó `AssertionError: Stale generated contract: openapi.json` por diferencia preexistente de `sourceHead` (`d2f38eb...` en artefacto vs `fc86241...` en git), manteniendo idénticos `sourceSha256` (`464a43b1a8da8979483c86d9ed5e564d79dc418e6a08ef50c4540be352d7b653`), `paths` y `schemas` (se regenerará en `T08`).

**Dependencies:** None

**Files likely touched:**
- `docs/decisions.md`
- `docs/access-design.md`
- `docs/api-v1.md`
- `docs/operations/development.md`

**Estimated scope:** S

---

## T02: Configurar cuenta de servicio RBAC mínima en Authentik y `OIDC_AUTHENTIK_API_TOKEN`

**Status:** Done

**Description:** Añadir en `test-support/oidc/authentik-blueprint.yaml` una cuenta de servicio no superusuario (`nightingale-registrar`, `path: goauthentik.io/service-accounts`), un `authentik_rbac.role` mínimo de 4 permisos (`authentik_core.add_user`, `view_user`, `delete_user` y **`authentik_core.reset_user_password`**, sin `change_user`), y un `authentik_core.token` (`intent: "api"`). Exponer `OIDC_AUTHENTIK_API_TOKEN` en `compose.yaml`, `.env.example` y `src/settings/oidc_settings.py` (usando `Field(default=None, repr=False)` y rechazando caracteres de control para evitar fugas en errores/logs o `LocalProtocolError`).

**Component owner:** Infraestructura local y configuración (`settings/oidc_settings.py`, `test-support/oidc/`, `compose.yaml`).

**Contracts & data affected:** Variables de entorno en `compose.yaml`/`.env.example`, Blueprint YAML de Authentik y `OIDCSettings`. Sin cambios SQL/Alembic.

**Transaction boundary:** N/A (configuración y Blueprint local).

**Sync & consumer impact:** Ninguno sobre `sync`; habilita la llamada Admin REST API que implementa `T03`.

**Acceptance criteria:**
- [x] `authentik-blueprint.yaml` crea `nightingale-registrar`, su rol RBAC mínimo de 4 permisos (`add_user`, `view_user`, `delete_user`, `reset_user_password`, sin `change_user` ni superusuario) y su token `intent: "api"`.
- [x] `OIDCSettings` carga `authentik_api_token` (y `authentik_register_rate_limit` / ventana) con `repr=False`, normaliza blancos a `None`, rechaza caracteres de control ASCII sin filtrar el valor (`hide_input_in_errors=True`) y mantiene opcional el token para entornos que solo usan login.
- [x] `compose.yaml` y `.env.example` documentan y conectan `OIDC_AUTHENTIK_API_TOKEN` únicamente para el servicio `api` en entorno local de desarrollo.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_project_structure.py -v` → `Ran 10 tests in 5.469s — OK`; `test_*structure*.py` → `Ran 110 tests in 7.206s — OK`.
- [x] Build or broader check: `OIDCSettings` (con `API_SYNC_SIGNING_KEY` fixture de 32+ chars) → `OIDC_SETTINGS_CHECKS_OK` (`default_none: True`, `repr()` oculta token, solo espacios → `None`, `\n`/`\r`/`\x00`/`\t` lanzan `ValidationError` sin filtrar el secreto); paridad de contratos `documents()` → `PARITY_OK paths= 211 schemas= 452 actions= 174`.
- [x] Manual check: Tras retirar `authentik_core.change_user` y reiniciar `authentik-worker`, stack Docker `postgres`, `authentik-server` y `authentik-worker` `healthy`. Inspección en vivo vía `ak shell`: Blueprint `"Nightingale Local Development Fixtures"` → `status: "successful"` (`2026-12-22 00:26:24.639359+00:00`); `EXACT_ROLE_PERMS: ["authentik_core.add_user", "authentik_core.delete_user", "authentik_core.reset_user_password", "authentik_core.view_user"]`; `HAS_CHANGE_USER: False`; `IS_SUPERUSER: False`. Probe HTTP en vivo del ciclo completo con Bearer token de 4 permisos (usuario temporal limpiado al finalizar): `GET ?search=OWNER@EXAMPLE.INVALID&page_size=100` → `200` (`['owner@example.invalid']`); `POST /users/` (`Probe-C01@Example.Invalid`) → `201` (`has_uid=True`); `GET ?search=probe-c01@example.invalid&page_size=100` → `200` (`1` coincidencia exacta *case-insensitive*); `POST /users/{pk}/set_password/` → **`204`**; `PATCH /users/{pk}/` → **`403`** (denegado sin `change_user`); `DELETE /users/{pk}/` → **`204`**; `CLEANUP_REMAINING: 200 0`. `git diff --check` → exit `0`. Nota: `contracts/api-v1/` no se regenera hasta `T08`, por lo que `sourceSha256` incluirá `src/settings/oidc_settings.py` en `T08`.

**Dependencies:** T01

**Files likely touched:**
- `test-support/oidc/authentik-blueprint.yaml`
- `compose.yaml`
- `.env.example`
- `src/settings/oidc_settings.py`

**Estimated scope:** S

---

## C01: Revisión de `D53`, contrato y RBAC de Authentik
- [x] Decisión `D53` aprobada con registro inmediato (`is_active: true`), verificación de correo diferida a `D46` y sin migraciones Alembic
- [x] Stack Docker local aplica el Blueprint YAML con el rol mínimo (incluyendo `authentik_core.reset_user_password`, sin `change_user`) y `OIDC_AUTHENTIK_API_TOKEN`
- [x] User review is complete (2026-12-21)

---

## T03: Implementar `register_user` y `delete_user` en `src/core/services/authentik.py`

**Status:** Done

**Description:** Extender `src/core/services/authentik.py` con `register_user` (`full_name`, `email`, `username`, `password`) y compensación `delete_user(pk)` usando `OIDC_AUTHENTIK_API_TOKEN` y el contexto TLS estricto existente (`_tls_context()`). Normalizar `email = email.strip().lower()`, consultar `GET /api/v3/core/users/?search=<email>&page_size=100` (recorriendo `pagination.next` si aplica, ya que `?email=` es *case-sensitive* en Authentik `2026.11.0`) verificando coincidencia exacta *case-insensitive* en Python antes de crear, ejecutar `POST /api/v3/core/users/` (`is_active: True`, `type: "internal"`) y `POST /api/v3/core/users/{pk}/set_password/`, mapear errores (`EMAIL_OR_USERNAME_TAKEN`, `INVALID_INPUT`, `UNAVAILABLE`), y ejecutar `delete_user(pk)` si falla `set_password`. Ampliar `tests/test_authentik_service.py`.

**Component owner:** `core/services/authentik.py`.

**Contracts & data affected:** Nuevo enumerado/resultado de registro interno en `core/services/authentik.py`. Sin cambios HTTP públicos ni SQL.

**Transaction boundary:** Todas las llamadas HTTP ocurren fuera de cualquier transacción PostgreSQL.

**Sync & consumer impact:** Ninguno sobre `sync`; provee el adaptador externo para `authorization_cases.py` en `T04`.

**Acceptance criteria:**
- [x] `register_user` normaliza email, bloquea duplicados *case-insensitive* aunque Authentik no imponga unicidad, crea el usuario con `is_active: True` y devuelve `(pk, AuthentikAuthenticated)`.
- [x] Si falla `set_password` (400 política de contraseña o 5xx), ejecuta `delete_user(pk)` *best-effort* sin dejar usuarios huérfanos ni filtrar contraseñas o tokens.
- [x] `tests/test_authentik_service.py` cubre éxito, duplicado por username, duplicado por email, política de contraseña (`400`), token ausente/`503` y compensación `DELETE`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_authentik_service.py -v` → `Ran 15 tests in 1.015s — OK` (cubre duplicado de `email` multipágina, duplicado de `username` *case-insensitive*, colisión cruzada `email`/`username`, desempate post-creación TOCTOU `other_pk < pk` con compensación `DELETE` y ganador `other_pk < other`, error DRF dict `code="unique"`, contraseña solo espacios y `delete_user`).
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 8.788s — OK`.
- [x] Manual check: `authentik.py` no loguea `password`, `Authorization` ni cuerpos con secretos; `_has_conflicting_identity` pagina `?search=<término>&page_size=100` (tope `_MAX_EMAIL_CHECK_PAGES = 20`, *fail-closed*) con comparación exacta *case-insensitive* en `email` y `username`. Smoke test en vivo contra Authentik `2026.11.0` (`https://localhost:19443`, TLS real con CA fixture): `register_user` (`Probe.C02@Example.Invalid` / `Probe.C02.User`) → `Ok`, duplicado `PROBE.C02@EXAMPLE.INVALID` → `Err(EMAIL_OR_USERNAME_TAKEN)`, duplicado `PROBE.C02.USER` → `Err(EMAIL_OR_USERNAME_TAKEN)`, `delete_user(pk)` → `True`.

**Dependencies:** T02

**Files likely touched:**
- `src/core/services/authentik.py`
- `tests/test_authentik_service.py`

**Estimated scope:** M

---

## T04: Añadir esquemas de registro, errores y `register_with_credentials` en `authorization`

**Status:** Done

**Description:** Añadir en `src/api/authorization/domain/authorization.py` el esquema `NativeRegisterRequest` (`full_name`, `email`, `username`, `password` con `Field(repr=False)`, `device_name`, `client_version`, `local_schema_version`, `extra="forbid"`) y el campo `registration_supported: bool = False` en `AuthConfigResponse`. Añadir errores de dominio (`IdentityAlreadyExists`, `RegistrationInputInvalid`, `RegistrationRateLimited`) en `src/api/authorization/domain/errors.py`. Implementar `register_with_credentials` en `src/api/authorization/application/authorization_cases.py` aplicando un rate-limit ligero en `Cache`, ejecutando `authentik.register_user` fuera de `transaction(db)`, reutilizando `_issue_native_login` en una sola transacción y ejecutando compensación `authentik.delete_user(pk)` si la transacción o validación posterior fallan.

**Component owner:** `src/api/authorization/` (`domain/` y `application/`).

**Contracts & data affected:** `NativeRegisterRequest`, `AuthConfigResponse.registration_supported` y errores de dominio de `authorization`. Sin cambios en `repository/dao.py` ni Alembic.

**Transaction boundary:** Rate-limit y `authentik.register_user` corren fuera de `transaction(db)`. Solo `_issue_native_login` abre una `transaction(db)` atómica (`AppUser` + `Device` + `DeviceToken` + `ControlAudit`); si falla tras crear en Authentik, compensa con `authentik.delete_user(pk)`.

**Sync & consumer impact:** Ninguno sobre `sync`; conserva exactamente `NativeLoginAuthenticated` para compatibilidad directa con el cliente Rust.

**Acceptance criteria:**
- [x] `AuthConfigResponse` expone `registrationSupported` reflejando si `authentik_base_url` y `authentik_api_token` están configurados (sin exponer valores).
- [x] `register_with_credentials` aplica rate-limit en `Cache`, llama a Authentik fuera de BD, reutiliza `_issue_native_login` y ejecuta `delete_user(pk)` si falla la transacción PostgreSQL.
- [x] No se introducen imports runtime de `sqlalchemy`/`fastapi` en `application/`, ni `httpx`/`jwt`/`core.services` en `domain/`, ni nuevos `Any`/`cast`/`type: ignore`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 8.788s — OK`; validación `NativeRegisterRequest` + `_consume_registration_rate_limit` → `VALIDATION_AND_RATE_LIMIT_OK` (normaliza `email`/`username` a minúsculas, rechaza contraseña solo espacios y chars de control en `fullName`/`email`, oculta `password` en `repr`, recupera contador de caché corrupto no numérico y aplica `remaining_ttl` de ventana fija).
- [x] Build or broader check: `uv run python -m unittest tests/test_native_login.py -v` (con `API_SYNC_SIGNING_KEY` de fixture, PostgreSQL vivo) → `Ran 8 tests in 64.038s — OK`.
- [x] Manual check: `NativeRegisterRequest.password` usa `Field(repr=False)` y `register_with_credentials` compensa con `authentik.delete_user(authentik_pk)` tanto ante excepción como ante `Err(...)` de `_issue_native_login`.

**Dependencies:** T03

**Files likely touched:**
- `src/api/authorization/domain/authorization.py`
- `src/api/authorization/domain/errors.py`
- `src/api/authorization/application/authorization_cases.py`

**Estimated scope:** M

---

## T05: Exponer `POST /v1/auth/register`, sincronizar tabla de rutas y añadir `accountDisplayName` en invitaciones

**Status:** Done

**Description:** Registrar el endpoint `async def register` (`POST /v1/auth/register`, `status_code=201`, `operation_id="registerWithCredentials"`, `dependencies=[Depends(no_query_parameters)]`, retorno `NativeLoginAuthenticated`) en `src/api/authorization/infrastructure/authorization_api.py` mapeando `409 ALREADY_EXISTS`, `422 VALIDATION_ERROR`, `429 CONNECTION_LIMIT` y `503 DEPENDENCY_UNAVAILABLE`. Añadir la fila exacta de `POST /v1/auth/register` en la tabla de rutas de `docs/api-v1.md`. En paralelo dentro de `accounts`, añadir `account_display_name: str | None = None` en `InvitationResponse` (`src/api/accounts/domain/accounts.py`) y poblarlo en `get_invitations` (`src/api/accounts/application/invitations_cases.py`) sin cambiar recibos ni `sync`.

**Component owner:** `src/api/authorization/infrastructure/` y `src/api/accounts/` (`domain/` + `application/`).

**Contracts & data affected:** Nueva ruta `POST /v1/auth/register`, tabla de rutas en `docs/api-v1.md`, campo opcional `accountDisplayName` en `InvitationResponse` (`GET /v1/me/invitations` y `GET /v1/accounts/{account_id}/invitations`). Sin cambios SQL/Alembic.

**Transaction boundary:** `register` delega en `register_with_credentials`. `get_invitations` resuelve `display_name` de las cuentas referenciadas dentro de la misma `transaction(db)` de lectura sin consultas N+1.

**Sync & consumer impact:** Ninguno sobre `sync` ni recibos de `AcceptInvitation`; el cliente móvil/escritorio usará `accountDisplayName` para mostrar la consulta invitante al asistente.

**Acceptance criteria:**
- [x] `POST /v1/auth/register` está registrado con anotación de retorno explícita, sin `Request` ni helpers, y devuelve los códigos exactos de `src/api/errors.py` (`409` con `detail="ALREADY_EXISTS"`).
- [x] `docs/api-v1.md` incluye exactamente la fila `| POST | \`/v1/auth/register\` |` manteniendo paridad 1:1 con FastAPI.
- [x] `InvitationResponse` expone `accountDisplayName` opcional y `get_invitations` lo rellena para cada invitación devuelta.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 8.788s — OK`.
- [x] Build or broader check: `scripts/export_contracts.py` `documents()` → `PARITY_OK paths= 212 schemas= 453 actions= 174` (`/v1/auth/register` en OpenAPI, `registrationSupported` en `AuthConfigResponse`, `accountDisplayName` en `InvitationResponse`).
- [x] Manual check: `src/api/errors.py` ya mapea `409 ALREADY_EXISTS`, `422 VALIDATION_ERROR`, `429 CONNECTION_LIMIT` y `503 DEPENDENCY_UNAVAILABLE` sin cambios; `get_invitations` evita N+1 usando `scope.value.account.display_name` o una sola lectura por lote `dao_accounts.get_multi(..., ordering=[("id", False)], include_total=False)` sin `SELECT COUNT(*)`. `git diff --check` → exit `0`.

**Dependencies:** T04

**Files likely touched:**
- `src/api/authorization/infrastructure/authorization_api.py`
- `src/api/accounts/domain/accounts.py`
- `src/api/accounts/application/invitations_cases.py`
- `docs/api-v1.md`

**Estimated scope:** M

---

## C02: Revisión de adaptador, dominio, casos de uso, HTTP e invitaciones
- [x] Llamadas a Authentik fuera de `transaction(db)`, compensación `DELETE` ante fallo de contraseña/BD y cero fugas de contraseñas o tokens
- [x] `POST /v1/auth/register` responde `201`, `409`, `422`, `429` y `503` según `src/api/errors.py`
- [x] `GET /v1/me/invitations` incluye `accountDisplayName` sin alterar `AcceptInvitation` ni `sync`
- [x] User review is complete (2026-12-21)

---

## T06: Crear `tests/test_native_register.py` y actualizar `tests/test_authorization.py` y `tests/test_native_login.py`

**Status:** Done

**Description:** Añadir la suite completa `tests/test_native_register.py` (siguiendo el patrón de `tests/test_native_login.py`) cubriendo registro exitoso (`201` + `ControlAudit` + `GET /v1/me` con token `ngt_...`), username/email duplicados (`409 ALREADY_EXISTS`), entrada o contraseña rechazada (`422`), rate limit (`429`), token/Authentik no disponible (`503`), compensación `DELETE` ante fallo de BD e `accountDisplayName` en `GET /v1/me/invitations`. Actualizar la lista exacta de rutas `/v1/auth/*` en `tests/test_authorization.py` y añadir aserción de `registrationSupported` en `tests/test_native_login.py`.

**Component owner:** `tests/` (`authorization` y `accounts`).

**Contracts & data affected:** Pruebas automatizadas; sin cambios de código de producción.

**Transaction boundary:** N/A (pruebas).

**Sync & consumer impact:** Verifica que el token emitido en registro funciona inmediatamente en `/v1/me` y `/v1/me/invitations`.

**Acceptance criteria:**
- [x] `tests/test_native_register.py` cubre `201`, `409` (username y email), `422`, `429`, `503`, compensación `DELETE` y `accountDisplayName`.
- [x] `tests/test_authorization.py` incluye `"/v1/auth/register"` en el conjunto exacto de rutas `/v1/auth/*`.
- [x] `tests/test_native_login.py` valida `registrationSupported` en `GET /v1/auth/config`.

**Verification:**
- [x] Focused tests: `tests/test_native_register.py` → `Ran 11 tests` (OK tras endurecer validación estricta `mode="before"`, ráfaga concurrente `429` + `Retry-After`, aislamiento por cliente y `Cache.increment` en memoria/Valkey); `tests/test_authorization.py` → `5/5 OK`; `tests/test_native_login.py` → `8/8 OK`; `tests/test_authentik_service.py` → `17/17 OK`.
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 12.296s — OK`.
- [x] Manual check: Todas las pruebas usan contraseñas y tokens ficticios sin imprimir ni almacenar secretos reales.

**Dependencies:** T05

**Files likely touched:**
- `tests/test_native_register.py`
- `tests/test_authorization.py`
- `tests/test_native_login.py`

**Estimated scope:** M

---

## T07: Actualizar probe vivo `test-support/access/check.py` y verificar estructura

**Status:** Done

**Description:** Actualizar la aserción exacta de claves de `GET /v1/auth/config` en `test-support/access/check.py` para incluir `"registrationSupported"`, añadir una verificación en vivo contra Docker Authentik + PostgreSQL del flujo completo de registro (alta → `set_password` → login nativo con esas credenciales → `GET /v1/me` → rechazo `409` por email duplicado → limpieza del usuario de prueba vía `delete_user`), y ejecutar toda la batería de pruebas estructurales (`test_*structure*.py`).

**Component owner:** `test-support/access/` y `tests/`.

**Contracts & data affected:** Probe vivo de acceso y verificación estructural.

**Transaction boundary:** N/A (probe externo con limpieza al finalizar).

**Sync & consumer impact:** Prueba el comportamiento real de Authentik (incluyendo permisos RBAC `reset_user_password`) antes de exportar contratos al escritorio.

**Acceptance criteria:**
- [x] `test-support/access/check.py` aserta las claves exactas de `GET /v1/auth/config` incluyendo `registrationSupported`.
- [x] El probe en vivo confirma alta, `set_password`, login nativo real, `409` por email y usuario duplicados *case-insensitive*, y limpieza del usuario temporal en Authentik.
- [x] `test_*structure*.py` pasa al 100% sin superar los ratchets de `Any`/`cast`/`type: ignore`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` → `Ran 110 tests in 15.939s — OK`.
- [x] Build or broader check: `uv run python test-support/access/check.py` → `Access checks passed: real Authentik and PostgreSQL, native login, native registration, hash-only storage, isolated devices, atomic rotation/revocation, concurrent rotation and rollback.` (exit `0`, tras eliminar probe duplicado de login y añadir `422` por query/extra, login por email en mayúsculas y usuario, y compensación `DELETE` real ante fallo CHECK en PostgreSQL).
- [x] Manual check: El bloque `finally` del probe eliminó el usuario temporal y comprobó `0` coincidencias residuales en Authentik.

**Dependencies:** T06

**Files likely touched:**
- `test-support/access/check.py`

**Estimated scope:** S

---

## T08: Exportar y verificar contratos oficiales `contracts/api-v1/` y actualizar `docs/nightingale-api.md`

**Status:** Done

**Description:** Regenerar el paquete oficial `contracts/api-v1/` mediante `uv run python scripts/export_contracts.py`, validar con `--check` que `openapi.json`, `public-models.schema.json`, `accepted-operations.schema.json`, `sse.schema.json`, `capabilities.json` y `manifest.json` coinciden con FastAPI y `docs/api-v1.md`, y actualizar el resumen de rutas y esquemas en `docs/nightingale-api.md`.

**Component owner:** Contratos exportados (`contracts/api-v1/`) y `docs/nightingale-api.md`.

**Contracts & data affected:** `contracts/api-v1/*` y `docs/nightingale-api.md` (sin cambios en `src/`).

**Transaction boundary:** N/A (exportación estática sin BD).

**Sync & consumer impact:** Entrega el paquete oficial que importará `P-20261221-02-registration-wizard-desktop/T01`.

**Acceptance criteria:**
- [x] `uv run python scripts/export_contracts.py --check` finaliza en verde con `POST /v1/auth/register`, `registrationSupported` y `InvitationResponse.accountDisplayName`.
- [x] `docs/nightingale-api.md` refleja los conteos actualizados de rutas y esquemas HTTP.
- [x] `git diff --check` no reporta errores de formato ni espacios sobrantes.

**Verification:**
- [x] Focused tests: `uv run python scripts/export_contracts.py --check` → `Contracts checked: 212 paths, 453 HTTP schemas, 174 batch actions.` (exit `0`), confirmando `/v1/auth/register` en `openapi.json` y `registrationSupported`, `accountDisplayName`, `NativeRegisterRequest` en `public-models.schema.json`.
- [x] Build or broader check: `test_*structure*.py` → `Ran 110 tests in 15.933s — OK`; `tests/test_native_register.py` (`11/11 OK`) + `tests/test_project_structure.py` (`10/10 OK`) → `Ran 21 tests in 37.223s — OK`; `tests/test_authentik_service.py` (`17/17 OK`), `test_native_login.py` (`8/8 OK`), `test_authorization.py` (`5/5 OK`), `test_access_credentials.py` (`11/11 OK`), `test_accounts.py` (`5/5 OK`), `test_common_support.py` (`5/5 OK`); `uv run python test-support/access/check.py` → exit `0` (compensación `DELETE` real contra Authentik + PostgreSQL y `0` usuarios residuales `PROBE_USERS: 200 0 []`). Nota ajena documentada: `test-support/team/check.py` pasó las aserciones de invitaciones (`74`–`128`) y falló en la línea `134` preexistente porque su mock `patch.object(dao_changes, "append", ...)` quedó obsoleto tras el refactor previo a `dao_changes.append_many`.
- [x] Manual check: `contracts/api-v1/manifest.json` inspeccionado tras endurecimiento (`modelRevision: "api-v1.3"`, `paths: 212`, `schemas: 453`, `sourceHead: "fc86241bb2ad19cabef063a71bb613fd155b25c1"`, `sourceSha256: "8a2e85060f393fd6a25e260dca1c320bec656f03e9b5e31c952eb365140a65c6"`). `git diff --check` → exit `0`.

**Dependencies:** T07

**Files likely touched:**
- `contracts/api-v1/openapi.json`
- `contracts/api-v1/public-models.schema.json`
- `contracts/api-v1/accepted-operations.schema.json`
- `contracts/api-v1/capabilities.json`
- `contracts/api-v1/manifest.json`
- `docs/nightingale-api.md`

**Estimated scope:** S

---

## C03: Aceptación final API y entrega oficial del contrato `api-v1`
- [x] Pruebas unitarias, HTTP, estructura (`test_*structure*.py`), probe vivo contra Authentik + PostgreSQL y `export_contracts.py --check` en verde (2026-12-21)
- [x] Paquete `contracts/api-v1/` entregado al plan espejo [P-20261221-02-registration-wizard-desktop](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261221-02-registration-wizard-desktop/plan.md) (2026-12-21)
- [x] User review is complete (2026-12-21)
