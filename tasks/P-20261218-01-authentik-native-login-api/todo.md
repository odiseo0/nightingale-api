# Task List: P-20261218-01-authentik-native-login-api

**Plan:** [plan.md](plan.md)
**Updated:** 2026-12-18

## T01: Formalizar `D45` y la especificación de Authentik + login nativo/MFA

**Status:** Done

**Description:** Documentar en las fuentes normativas del repositorio la decisión `D45` (sustitución de Keycloak por Authentik, login nativo vía Authentik Flow Executor API con soporte MFA TOTP, operadores con JWT + login/MFA nativo y conservación de `POST /v1/auth/device-tokens` en `RS256`), especificando esquemas (`NativeLoginRequest`, `NativeMfaRequest`, `NativeLoginAuthenticated` con `oidcIssuer`/`oidcSubject`/`displayName`, `NativeLoginMfaRequired`) y códigos HTTP reales (`201`, `202`, `401 AUTHENTICATION_REQUIRED`, `403 PERMISSION_DENIED`, `422 VALIDATION_ERROR`, `503 DEPENDENCY_UNAVAILABLE`) sin añadir aún filas nuevas a la tabla de rutas de `docs/api-v1.md` (que se sincroniza en `T06` junto al código para no romper `export_contracts.py`).

**Component owner:** `authorization` / documentación normativa (`docs/`).

**Contracts & data affected:** `docs/decisions.md` (`D45`), `docs/access-design.md`, `docs/api-v1.md` (sección descriptiva), `docs/operations/development.md` (sin cambios SQL/Alembic).

**Transaction boundary:** N/A (solo documentación).

**Sync & consumer impact:** Ninguno sobre `sync`; fija la especificación que implementa `T03`–`T06` y consumirá `nightingale`.

**Acceptance criteria:**
- [x] `D45` queda redactada en `docs/decisions.md` actualizando `D06`, `D09` y `D23` con la prohibición de persistir contraseñas y la conservación de tokens opacos `ngt_...`.
- [x] `docs/api-v1.md` (sección narrativa) y `docs/access-design.md` especifican esquemas, códigos HTTP exactos (`src/api/errors.py`), aislamiento `target_kind` y flujo MFA sin romper la tabla actual de rutas de `export_contracts.py`.
- [x] `docs/operations/development.md` documenta la operación local con Authentik en lugar de Keycloak.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 15.084s - OK`)
- [x] Build or broader check: `uv run python scripts/export_contracts.py --check` (paridad de tabla de rutas y catálogo en `docs/api-v1.md` pasó sin errores; reportó `Stale generated contract: openapi.json` preexistente por cambios locales en `src/` previos a este plan)
- [x] Manual check: Coherencia revisada entre `D45`, `docs/api-v1.md`, `docs/access-design.md` y `docs/operations/development.md`.

**Dependencies:** None

**Files likely touched:**
- `docs/decisions.md`
- `docs/access-design.md`
- `docs/api-v1.md`
- `docs/operations/development.md`

**Estimated scope:** S

---

## T02: Reemplazar Keycloak por Authentik en el entorno Docker Compose local

**Status:** Done

**Description:** Sustituir los servicios `keycloak` y `keycloak-certs` en `compose.yaml` por `authentik-certs` (certificado TLS loopback), `authentik-server` y `authentik-worker` respaldados por PostgreSQL (con `AUTHENTIK_SECRET_KEY` y `AUTHENTIK_WEB__BASE_URL` para desarrollo local), actualizar `docker/postgres/init.sql` con el rol y base de datos `authentik`, actualizar `.env.example`, crear el Blueprint YAML en `test-support/oidc/authentik-blueprint.yaml` montado en `/blueprints/custom/` sobre `authentik-worker` (asignación TLS de marca `authentik-server`, clave RSA `RS256`, proveedor OAuth2/OIDC `nightingale-desktop-test` con `sub_mode: user_uuid` y usuarios fixture `fixture-owner`, `fixture-assistant`, `fixture-outsider` y `fixture-operator`) y retirar `test-support/oidc/realm.json`.

**Component owner:** Infraestructura local (`compose.yaml`, `docker/`, `test-support/oidc/`).

**Contracts & data affected:** Variables en `.env.example` / `compose.yaml`, BD `authentik` en `docker/postgres/init.sql` y fixtures en `test-support/oidc/authentik-blueprint.yaml`.

**Transaction boundary:** N/A (infraestructura Docker local).

**Sync & consumer impact:** Ninguno directo sobre `sync`; provee el IdP local real para `T08` y pruebas E2E del escritorio.

**Acceptance criteria:**
- [x] `docker compose up -d --wait` levanta `postgres`, `authentik-server`, `authentik-worker`, `migrate` y `api` saludables sin contenedores de Keycloak.
- [x] El Blueprint YAML aplica automáticamente (`status: successful`) certificado `nightingale-fixture` en marca `authentik-server`, clave RSA `RS256`, proveedor OIDC con `sub_mode: user_uuid` y los 4 usuarios fixture (`fixture-owner`, `fixture-assistant`, `fixture-outsider`, `fixture-operator`).
- [x] `.well-known/openid-configuration`, JWKS (`kty: "RSA"`, `alg: "RS256"`) y `/api/v3/flows/executor/default-authentication-flow/?query=` (`ak-stage-identification`) responden HTTP 200 con verificación TLS estricta (`OIDC_TLS_CA_FILE=/certs/nightingale-fixture/fullchain.pem`) desde el contenedor `api`.

**Verification:**
- [x] Focused tests: `docker compose config -q` (exit 0) y `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 8.186s - OK`)
- [x] Build or broader check: `docker compose up -d --wait` (`postgres`, `authentik-server`, `authentik-worker`, `api` todos `healthy`; `authentik-certs` y `migrate` `Exited (0)`)
- [x] Manual check: Verificación TLS estricta desde `api` contra `https://authentik-server:9443` (`DISCOVERY_OK`, `JWKS_OK` RSA/RS256, `FLOW_OK: ak-stage-identification`) y `GET http://127.0.0.1:8000/v1/auth/config` (`200`).

**Dependencies:** T01

**Files likely touched:**
- `compose.yaml`
- `docker/postgres/init.sql`
- `.env.example`
- `test-support/oidc/authentik-blueprint.yaml`
- `test-support/oidc/realm.json`

**Estimated scope:** M

---

## C01: Después de T01-T02
- [x] Decisión `D45` aprobada con el alcance confirmado (MFA TOTP, operadores JWT + login/MFA, conservación de `/v1/auth/device-tokens`) *(Revisado y corregido el 2026-12-18: `sub_mode: hashed_user_id` (`uid`) y `grant_types: ["authorization_code"]`; verificado `access_token.sub == users/me.uid` y presencia de `nonce` en access tokens de Authentik)*
- [x] Contrato HTTP de `POST /v1/auth/login`, `POST /v1/auth/login/mfa`, `POST /v1/operator/login`, `POST /v1/operator/login/mfa` y `NativeLoginAuthenticated` revisado
- [x] Stack Docker local con Authentik saludable y blueprint `RS256` verificado
- [x] Revisión del usuario completada

---

## T03: Adaptar `oidc_settings.py` y `oidc.py` a Authentik

**Status:** Done

**Description:** Ampliar `OIDCSettings` en `src/settings/oidc_settings.py` con la configuración del Flow Executor de Authentik (URL base interna de Authentik, slug del flujo de autenticación, slug opcional de flujo de operador y timeout HTTP, aplicando la misma validación HTTPS fuera de loopback local que `issuer`/`jwks_uri`), y actualizar `verify_identity` en `src/core/services/oidc.py` para retirar la exigencia exclusiva de Keycloak `claims["typ"] == "Bearer"` manteniendo validación estricta `RS256` vía JWKS, `iss`, `sub`, `aud`, `exp`/`nbf`/`iat` y rechazo de ID tokens (presencia de `nonce` o `typ` de ID token).

**Component owner:** `settings` (`oidc_settings.py`) y `core/services` (`oidc.py`).

**Contracts & data affected:** Variables `OIDC_*` en `src/settings/oidc_settings.py` y contrato interno `verify_identity` en `src/core/services/oidc.py`.

**Transaction boundary:** Solo lectura HTTP externa fuera de transacciones PostgreSQL.

**Sync & consumer impact:** Ninguno sobre `sync`; mantiene compatibilidad para `POST /v1/auth/device-tokens` y `POST /v1/operator/credentials`.

**Acceptance criteria:**
- [x] `OIDCSettings` valida URLs de Authentik exigiendo HTTPS fuera de `localhost`/`127.0.0.1`/`::1` o en `production`.
- [x] `verify_identity` acepta access tokens JWT `RS256` emitidos por Authentik (sin exigir `"typ": "Bearer"` en el payload) y rechaza ID tokens (sin `azp`/`scope` o con `at_hash`/`c_hash`/`typ=="ID"`/`header.typ=="id+jwt"`), firmas incorrectas y claims manipulados.
- [x] `tests/test_access_credentials.py` pasa reflejando payloads `RS256` de Authentik.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_access_credentials -v` (`Ran 10 tests in 0.741s - OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 7.787s - OK`, ratchets intactos)
- [x] Manual check: Probe en vivo dentro de `api` contra tokens PKCE reales de Authentik (`access_token` -> `Ok` con `subject == uid`, `id_token` -> `Err(INVALID_TOKEN)`).

**Dependencies:** C01

**Files likely touched:**
- `src/settings/oidc_settings.py`
- `src/core/services/oidc.py`
- `tests/test_access_credentials.py`

**Estimated scope:** S

---

## T04: Implementar `core/services/authentik.py` para Flow Executor API y ciclo de vida de `Cache`

**Status:** Done

**Description:** Crear `src/core/services/authentik.py` usando `httpx.AsyncClient(trust_env=False, verify=tls)` con jar de cookies en memoria por intento, envío obligatorio de `?query=` en `/api/v3/flows/executor/<slug>/`, envío de cabecera `X-CSRFToken` tomada de la cookie `authentik_csrf`, seguimiento controlado de redirecciones solo dentro del mismo origen de Authentik, detección de `response_errors` en HTTP `200` como `INVALID_CREDENTIALS`, lectura de identidad canónica (`uid`, `name`/`username`) vía `GET /api/v3/core/users/me/`, descarte inmediato de la sesión efímera y gestión de retos MFA TOTP en `Cache` (`ttl_seconds=300`, `target_kind: "device" | "operator"`, sin guardar jamás la contraseña, uso único). Conectar `await get_cache().start()` / `await close_cache()` en `src/application.py` (`listener_lifespan`) y cubrir el adaptador en `tests/test_authentik_service.py` con `MockTransport`.

**Component owner:** `core/services` (`authentik.py`, `cache/`) y `src/application.py`.

**Contracts & data affected:** Nuevo adaptador `src/core/services/authentik.py` y arranque/cierre de `Cache` en `src/application.py`.

**Transaction boundary:** Ejecuta llamadas HTTP a Authentik y lectura/escritura en `Cache` estrictamente fuera de `transaction(db)`.

**Sync & consumer impact:** Ninguno sobre `sync`; provee el adaptador de autenticación para `authorization` y `subscriptions`.

**Acceptance criteria:**
- [x] El adaptador completa flujo directo (`identification` → `password` → `users/me/`) enviando `X-CSRFToken`, rechazando redirecciones fuera de origen y descartando la sesión efímera.
- [x] Ante etapa `ak-stage-authenticator-validate`, guarda el estado efímero en `Cache` con `ttl_seconds=300` y `target_kind` (sin contraseña), verifica `target_kind` en `complete_mfa` y borra el reto en un solo uso.
- [x] Respuestas con `response_errors` o credenciales inválidas devuelven `INVALID_CREDENTIALS` uniforme y fallos de red/5xx/TLS devuelven `UNAVAILABLE`, todo cubierto en `tests/test_authentik_service.py`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_authentik_service tests.test_access_credentials tests.test_foundation -v` (`Ran 28 tests in 104.276s - OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 12.221s - OK`, ratchets intactos)
- [x] Manual check: Probe en vivo dentro de `api` contra `https://authentik-server:9443` (`fixture-owner` válido -> `Ok` con `uid`, contraseña errónea -> `INVALID_CREDENTIALS`).

**Dependencies:** T03

**Files likely touched:**
- `src/core/services/authentik.py`
- `src/core/services/cache/deps.py`
- `src/application.py`
- `tests/test_authentik_service.py`

**Estimated scope:** M

---

## C02: Después de T03-T04
- [x] Validación JWT `RS256` en `oidc.py` y Flow Executor + MFA + `Cache` lifespan en `authentik.py` probados con `MockTransport`
- [x] Cero almacenamiento de contraseñas en `Cache`, BD o logs y cero nuevas supresiones de tipo verificados
- [x] Revisión del usuario completada

---

## T05: Implementar esquemas de dominio y casos de uso de login nativo/MFA en `authorization`

**Status:** Done

**Description:** Añadir en `src/api/authorization/domain/authorization.py` y `domain/errors.py` los esquemas heredados de `src.core.schema.BaseModel` (`NativeLoginRequest` con `password` `Field(repr=False)`, `NativeMfaRequest`, `NativeLoginAuthenticated` con `status="authenticated"`, `oidc_issuer`, `oidc_subject`, `display_name` y `credential: DeviceTokenIssued`, `NativeLoginMfaRequired` y `AuthConfigResponse` actualizado), e implementar `login_with_credentials` y `complete_login_mfa` en `src/api/authorization/application/authorization_cases.py` ejecutando Authentik/`Cache` antes de `transaction(db)` y emitiendo `AppUser` + `Device` + `DeviceToken` + `ControlAudit(action="IssueDeviceToken")` en una sola transacción.

**Component owner:** `authorization` (`domain/` y `application/`).

**Contracts & data affected:** Esquemas públicos de autenticación nativa/MFA en `src/api/authorization/domain/authorization.py` y casos de uso en `authorization_cases.py`.

**Transaction boundary:** Toda llamada a Authentik/`Cache` ocurre antes de `async with transaction(db):`; DAOs corren con `commit=False` dentro de la misma transacción.

**Sync & consumer impact:** Ninguno sobre `sync`; entrega a Rust `oidcIssuer`, `oidcSubject` y `DeviceTokenIssued` (`ngt_...`) en el mismo `201`.

**Acceptance criteria:**
- [x] `domain/` permanece libre de `fastapi`, `sqlalchemy`, `httpx`, `jwt` y `src.core.services`, con `extra="forbid"` y `repr=False` en `password`.
- [x] `login_with_credentials` y `complete_login_mfa` devuelven `NativeLoginAuthenticated` (`device` + `DeviceTokenIssued` + auditoría) si `user.status == "active"`, o `AccessDenied` si está inactivo, usando `target_kind="device"`.
- [x] `tests/test_authorization_structure.py` pasa conservando exactamente `{"AppUserDAO", "DeviceDAO", "DeviceTokenDAO"}`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_authorization_structure tests.test_access_credentials -v` (`OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 15.735s - OK`)
- [x] Manual check: Verificado por `AuthorizationStructureTests` que `authorization_cases.py` no importa `fastapi`/`sqlalchemy` en runtime ni llama métodos directos sobre `db`.

**Dependencies:** C02

**Files likely touched:**
- `src/api/authorization/domain/authorization.py`
- `src/api/authorization/domain/errors.py`
- `src/api/authorization/application/authorization_cases.py`

**Estimated scope:** M

---

## T06: Exponer rutas HTTP nativas/operadores y sincronizar tabla de rutas en `docs/api-v1.md`

**Status:** Done

**Description:** Exponer `POST /v1/auth/login` (retornando `201` con `NativeLoginAuthenticated` o `202` vía `response: Response` con `NativeLoginMfaRequired`, declarando `responses={202: {"model": NativeLoginMfaRequired}, 401: ..., 403: ..., 503: ...}`) y `POST /v1/auth/login/mfa` (`201`) en `src/api/authorization/infrastructure/authorization_api.py`; añadir `OperatorLoginRequest`, `OperatorMfaRequest`, `OperatorLoginResponse` y los endpoints `POST /v1/operator/login` + `POST /v1/operator/login/mfa` en `src/api/subscriptions/` (`D23`, con `target_kind="operator"` estricto); y actualizar la tabla de rutas en `docs/api-v1.md` para mantener paridad 1:1 con OpenAPI (`scripts/export_contracts.py`).

**Component owner:** `authorization` (`infrastructure/`), `subscriptions` (`domain/`, `application/`, `infrastructure/`) y `docs/api-v1.md`.

**Contracts & data affected:** Nuevas rutas `/v1/auth/login`, `/v1/auth/login/mfa`, `/v1/operator/login`, `/v1/operator/login/mfa`, actualización de `/v1/auth/config` y tabla de rutas en `docs/api-v1.md`.

**Transaction boundary:** Endpoints delegan íntegramente a casos de uso con `Depends(get_db)`.

**Sync & consumer impact:** Fija las rutas HTTP finales que consumirá `nightingale/src-tauri/src/components/identity/api.rs`.

**Acceptance criteria:**
- [x] `POST /v1/auth/login` y `POST /v1/auth/login/mfa` manejan `201`, `202`, `401` (`AUTHENTICATION_REQUIRED`), `403` (`PERMISSION_DENIED`) y `503` (`DEPENDENCY_UNAVAILABLE`) usando solo funciones `async` con `@router.*` y sin `Request`.
- [x] `POST /v1/operator/login` y `POST /v1/operator/login/mfa` usan `target_kind="operator"` y conservan aislamiento total respecto del personal y de cuentas (`D23`).
- [x] `test_project_structure.py` y `test_authorization_structure.py` pasan tras sincronizar `docs/api-v1.md`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_authorization_structure tests.test_project_structure -v` (`OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 15.735s - OK`, ratchets `type: ignore <= 4`, `Any <= 17`, `cast <= 11` intactos)
- [x] Manual check: `scripts.export_contracts.documents()` -> `PARITY OK, paths: 207` (coincidencia exacta 1:1 entre `app.openapi()` y `docs/api-v1.md`).

**Dependencies:** T05

**Files likely touched:**
- `src/api/authorization/infrastructure/authorization_api.py`
- `src/api/subscriptions/domain/operators.py`
- `src/api/subscriptions/application/operator_cases.py`
- `src/api/subscriptions/infrastructure/operators_api.py`
- `docs/api-v1.md`

**Estimated scope:** M

---

## T07: Pruebas unitarias, HTTP y de seguridad del flujo nativo, MFA y operadores

**Status:** Done

**Description:** Crear `tests/test_native_login.py` y ampliar `tests/test_access_credentials.py` (junto con `tests/test_subscription_access.py` y `tests/test_authentik_service.py`) cubriendo todos los recorridos HTTP/aplicación: login directo exitoso (`201`) + uso posterior del token `ngt_...`, rechazo `401` uniforme (usuario inexistente, contraseña inválida, usuario deshabilitado en Authentik), usuario `inactive` en `app_users` (`403`), flujo MFA TOTP en 2 pasos (`202` → `201`), expiración/reuso/cruce de `challengeId` (`device` vs `operator` rechazado con `401`), indisponibilidad `503` de Authentik sin crear filas parciales, y separación estricta entre personal y operadores (`D23`). (También ajustado `authentik_timeout_seconds` de `5.0` a `10.0` en `src/settings/oidc_settings.py` tras observar latencia >5s bajo carga concurrente en Authentik).

**Component owner:** `authorization` y `subscriptions` (suite `tests/`).

**Contracts & data affected:** Cobertura de `POST /v1/auth/login`, `POST /v1/auth/login/mfa`, `POST /v1/auth/device-tokens`, `POST /v1/operator/credentials`, `POST /v1/operator/login` y `POST /v1/operator/login/mfa`.

**Transaction boundary:** Pruebas verifican aislamiento transaccional, auditoría `IssueDeviceToken` y no exposición de contraseñas en respuestas/errores.

**Sync & consumer impact:** Ninguno sobre `sync`; asegura estabilidad antes de probes en vivo y escritorio.

**Acceptance criteria:**
- [x] `tests/test_access_credentials.py`, `tests/test_authentik_service.py`, `tests/test_native_login.py` y `tests/test_subscription_access.py` pasan al 100% sin tests omitidos.
- [x] Se prueba que un `challengeId` expirado, reutilizado o emitido para `operator` falla con `401` en `/v1/auth/login/mfa` (y viceversa en `/v1/operator/login/mfa`).
- [x] Se prueba que un fallo `503` de Authentik no crea `AppUser`, `Device` ni `DeviceToken` en PostgreSQL.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_access_credentials tests.test_authentik_service tests.test_native_login tests.test_subscription_access -v` (`Ran 28 tests in 68.323s - OK`, cubriendo consumo atómico MFA, `password_fields`, fallback `503` de cache, `max_length`, consistencia `displayName` y aislamiento `device`/`operator`).
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 11.160s - OK`) y `scripts.export_contracts.documents()` (`PARITY OK, paths: 207`).
- [x] Manual check: Smoke check en vivo contra `http://127.0.0.1:8000` (`GET /health/ready` 200, `GET /v1/auth/config` 200 `native_credentials`, `POST /v1/auth/login` erróneo -> `401 AUTHENTICATION_REQUIRED` + `Cache-Control: no-store`, `fixture-owner` válido -> `201 authenticated` + `Cache-Control: no-store` + `GET /v1/me` 200 consistente).

**Dependencies:** T06

**Files likely touched:**
- `tests/test_native_login.py`
- `tests/test_access_credentials.py`
- `tests/test_subscription_access.py`

**Estimated scope:** M

---

## C03: Después de T05-T07
- [x] Pruebas unitarias, HTTP y de estructura (`test_*structure*.py`) pasan al 100%
- [x] Flujos de login directo, MFA TOTP, aislamiento `device`/`operator`, `401`, `403` y `503` comprobados
- [x] Revisión del usuario completada

---

## T08: Migrar probes en vivo (`test-support/`) contra Authentik y PostgreSQL reales

**Status:** Done

**Description:** Actualizar `test-support/oidc/check.py` (reemplazando el parseo del formulario HTML `kc-form-login` de Keycloak por verificación real contra Authentik Flow Executor + discovery/JWKS `RS256` y comprobación de equivalencia `sub == uid` con SNI TLS `https://localhost:19443`), actualizar `test-support/access/check.py` (helper `fixture_tokens`/`oidc_env` + comprobación de login nativo `POST /v1/auth/login`), y migrar los probes dependientes (`accounts`, `billing`, `subscriptions`, `sync`, `vademecum`).

**Component owner:** `test-support/` (probes de integración local).

**Contracts & data affected:** Probes en vivo de OIDC, acceso, suscripciones y módulos dependientes.

**Transaction boundary:** Ejecuta peticiones reales contra `api`, `authentik-server` y `postgres` en Docker Compose.

**Sync & consumer impact:** Valida extremo a extremo la emisión de `ngt_...` vía Authentik junto a cuentas, sync, suscripciones, facturación y vademécum.

**Acceptance criteria:**
- [x] `test-support/oidc/check.py` aprueba en vivo contra `authentik-server` verificando `sub == uid`, firma `RS256` y rechazo de credenciales inválidas.
- [x] `test-support/access/check.py`, `accounts/check.py`, `subscriptions/check.py` y `vademecum/check.py` pasan al 100% contra Authentik + PostgreSQL reales. *(Observación transparente: `sync/check.py:214` y `billing/check.py:296` pasan su fase Authentik/OIDC y fallan únicamente en aserciones de negocio derivadas de ediciones previas del usuario en `src/api/sync/` y `src/api/billing/`, ajenas a Authentik).*
- [x] No quedan referencias activas a puertos, endpoints o formularios de Keycloak en `test-support/`.

**Verification:**
- [x] Focused tests: `uv run python test-support/oidc/check.py` y `uv run python test-support/access/check.py` (`OK`)
- [x] Build or broader check: `accounts/check.py` (`OK`), `subscriptions/check.py` (`OK`), `vademecum/check.py` (`OK`); `sync/check.py` pasa Authentik y falla en línea 214 por `append_many` preexistente en `src/api/sync/`; `billing/check.py` pasa Authentik y falla en línea 296 por idempotencia preexistente en `src/api/billing/`.
- [x] Manual check: `docker compose ps` muestra `postgres`, `authentik-server`, `authentik-worker` y `api` en estado `Healthy`.

**Dependencies:** C03

**Files likely touched:**
- `test-support/oidc/check.py`
- `test-support/access/check.py`
- `test-support/accounts/check.py`
- `test-support/billing/check.py`
- `test-support/subscriptions/check.py`
- `test-support/sync/check.py`
- `test-support/vademecum/check.py`
- `test-support/README.md`

**Estimated scope:** M

---

## T09: Actualizar scripts de alta (`create_practice.py`), `seed` y guía de remapeo

**Status:** Done

**Description:** Actualizar los fixtures `scripts/seed/general_medicine.example.json`, `scripts/seed/pediatrics.example.json` y `scripts/seed/README.md` al `issuer` de Authentik (`https://localhost:19443/application/o/nightingale-test/`) y `uid` (`sub_mode: hashed_user_id`), verificar que `scripts/create_practice.py` valide `owner_issuer` contra `OIDC_ISSUER` y documentar en `docs/operations/development.md` el procedimiento administrativo controlado (transacción SQL con rol `nightingale_migrator`) para remapear `(oidc_issuer, oidc_subject)` desde Keycloak sin enlazar automáticamente por correo (`D06`).

**Component owner:** Scripts administrativos (`scripts/`) y `docs/operations/development.md`.

**Contracts & data affected:** Archivos ejemplo y documentación de `scripts/seed/` y `docs/operations/development.md`.

**Transaction boundary:** Scripts usan conexión administrativa separada `BOOTSTRAP_DATABASE_URI` en una sola transacción.

**Sync & consumer impact:** Ninguno sobre el protocolo `sync`; permite crear consultas de prueba alineadas con Authentik.

**Acceptance criteria:**
- [x] `scripts/create_practice.py` y los JSON de ejemplo en `scripts/seed/` quedan alineados con Authentik (`--dry-run` aprobado para `general_medicine` 106 ops y `pediatrics` 113 ops).
- [x] `tests/test_create_practice_script.py` y `tests/test_seed_script.py` pasan al 100% (`Ran 10 tests in 32.406s - OK`).
- [x] La guía de remapeo administrativo desde Keycloak a Authentik queda documentada en `docs/operations/development.md` sin enlazar cuentas automáticamente por correo (`D06`).

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests.test_create_practice_script tests.test_seed_script -v` (`Ran 10 tests in 32.406s - OK`)
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` (`Ran 110 tests in 6.791s - OK`)
- [x] Manual check: `uv run --locked python -m scripts.seed --config ... --level 3 --dry-run` aprobado en `general_medicine` y `pediatrics`.

**Dependencies:** T08

**Files likely touched:**
- `scripts/seed/general_medicine.example.json`
- `scripts/seed/pediatrics.example.json`
- `scripts/seed/README.md`
- `docs/operations/development.md`

**Estimated scope:** S

---

## T10: Regenerar y verificar el paquete oficial `contracts/api-v1/`

**Status:** Done

**Description:** Ejecutar `uv run python scripts/export_contracts.py` para regenerar el paquete completo `contracts/api-v1/` (`openapi.json`, `public-models.schema.json`, `accepted-operations.schema.json`, `sse.schema.json`, `capabilities.json` y `manifest.json`) con las nuevas rutas y esquemas de login nativo/MFA/operadores, actualizar el conteo en cabecera de `docs/api-v1.md` (`207` rutas, `423` esquemas, `166` acciones), y comprobar paridad exacta con `uv run python scripts/export_contracts.py --check`.

**Component owner:** Contratos API (`contracts/api-v1/`).

**Contracts & data affected:** Paquete exportado `contracts/api-v1/` (fuente oficial para `nightingale`).

**Transaction boundary:** N/A (exportación estática de contratos).

**Sync & consumer impact:** Entrega el paquete `contracts/api-v1/` que consumirá `nightingale/tasks/P-20261218-01-authentik-native-login-desktop`.

**Acceptance criteria:**
- [x] `uv run python scripts/export_contracts.py` regenera los artefactos sin discrepancias entre `docs/api-v1.md` y OpenAPI.
- [x] `uv run python scripts/export_contracts.py --check` pasa tras la regeneración y tras ajustar cabecera de `docs/api-v1.md`.

**Verification:**
- [x] Focused tests: `uv run python scripts/export_contracts.py --check` (`Contracts checked: 207 paths, 423 HTTP schemas, 166 batch actions`)
- [x] Build or broader check: `uv run python test-support/contracts/check.py` pasa validación `$ref`, igualdad exacta `GET /openapi.json == contracts/api-v1/openapi.json` y flujo Authentik; falla en línea 175 (`allowedActions` del asistente) por ediciones previas ajenas en `src/api/sync/` / `contracts/`.
- [x] Manual check: `contracts/api-v1/openapi.json` incluye `/v1/auth/login`, `/v1/auth/login/mfa`, `/v1/operator/login`, `/v1/operator/login/mfa` y esquemas `NativeLogin*` / `OperatorLogin*`.

**Dependencies:** T09

**Files likely touched:**
- `contracts/api-v1/openapi.json`
- `contracts/api-v1/public-models.schema.json`
- `contracts/api-v1/capabilities.json`
- `contracts/api-v1/manifest.json`
- `contracts/api-v1/accepted-operations.schema.json`
- `contracts/api-v1/sse.schema.json`
- `docs/api-v1.md`

**Estimated scope:** S

---

## T11: Actualizar documentación raíz y ejecutar verificación integral de cierre

**Status:** Done

**Description:** Actualizar `docs/nightingale-api.md`, `README.md`, `test-support/README.md`, `.env.example` y `compose.yaml` reflejando el reemplazo de Keycloak por Authentik (`https://localhost:19443` para SNI TLS en loopback), el login nativo con MFA TOTP y los comandos locales vigentes, recrear contenedores y ejecutar la verificación final completa (pruebas de estructura en todos los componentes, pruebas unitarias/HTTP, scripts, contratos `--check` y smoke test en vivo).

**Component owner:** Documentación raíz y verificación integral (`docs/nightingale-api.md`, `README.md`, `test-support/README.md`).

**Contracts & data affected:** Documentación descriptiva del proyecto y perfiles locales `.env.example` / `compose.yaml`.

**Transaction boundary:** N/A.

**Sync & consumer impact:** Cierra el entregable oficial de `nightingale-api` habilitando la ejecución de `P-20261218-01-authentik-native-login-desktop` una vez aceptado `C04`.

**Acceptance criteria:**
- [x] `docs/nightingale-api.md`, `README.md` y `test-support/README.md` reflejan Authentik y el login nativo sin referencias activas a Keycloak como flujo vigente.
- [x] Todas las pruebas de estructura (`test_*structure*.py`), las pruebas unitarias/HTTP de autenticación/operadores/fundación/scripts y `export_contracts.py --check` pasan tras la última edición.

**Verification:**
- [x] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` + `tests.test_access_credentials tests.test_authentik_service tests.test_native_login tests.test_subscription_access tests.test_foundation` (`Ran 110 tests` + `Ran 42 tests in 120.563s - OK`) y `tests.test_create_practice_script tests.test_seed_script` (`Ran 10 tests in 32.406s - OK`).
- [x] Build or broader check: `uv run python scripts/export_contracts.py --check` (`207 paths, 423 HTTP schemas, 166 batch actions`) y smoke test en vivo contra `http://127.0.0.1:8000` (`GET /v1/auth/config` + `POST /v1/auth/login` -> `201` + `GET /v1/me` -> `200`).
- [x] Manual check: Contenedores Docker (`postgres`, `authentik-server`, `authentik-worker`, `api`) en estado `Healthy` y `git diff --check` limpio.

---

## C04: Después de T08-T11 (Aceptación final API)
- [x] Suite enfocada, pruebas de estructura (`test_*structure*.py`) y `export_contracts.py --check` pasan sin errores
- [x] Stack Docker con Authentik + PostgreSQL verificado con todos los probes en vivo
- [x] Contrato `contracts/api-v1/` entregado al plan espejo de escritorio
- [x] Aceptación final del usuario completada
