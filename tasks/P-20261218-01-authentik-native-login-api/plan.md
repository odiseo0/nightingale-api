# P-20261218-01-authentik-native-login-api: Reemplazo de Keycloak por Authentik y Login Nativo vía Flow Executor API (API)

**Status:** Completed
**Created:** 2026-12-18
**Updated:** 2026-12-18
**Task list:** [todo.md](todo.md)

## Overview

Reemplazar **Keycloak** por **Authentik** como proveedor externo de identidad en `nightingale-api` y habilitar un flujo de **login nativo** (sin enviar al usuario al navegador externo) respaldado por el **Authentik Flow Executor API** (`/api/v3/flows/executor/<flow-slug>/`), incluyendo soporte completo a verificación MFA (TOTP) de dos pasos y emitiendo el mismo token opaco de dispositivo (`ngt_...`, sin vencimiento y revocable en PostgreSQL) en una única transacción atómica.

Este plan entrega en `nightingale-api` la infraestructura local reproducible (Docker Compose + Blueprint YAML de Authentik), la configuración y adaptadores de identidad/JWT y ciclo de vida del `Cache`, los endpoints `POST /v1/auth/login` y `POST /v1/auth/login/mfa` (además de conservar `POST /v1/auth/device-tokens` adaptado a `RS256` de Authentik y de alinear operadores `D23` con `POST /v1/operator/credentials` + `POST /v1/operator/login` + `POST /v1/operator/login/mfa`), la actualización de probes en vivo y scripts de alta, y la exportación oficial del contrato `api-v1` para consumo del plan espejo en escritorio ([P-20261218-01-authentik-native-login-desktop](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261218-01-authentik-native-login-desktop/plan.md)).

## Source of Truth

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/decisions.md](../../docs/decisions.md) (`D06`, `D09`, `D10`, `D14`, `D23`), [docs/access-design.md](../../docs/access-design.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/architecture.md](../../docs/architecture.md) y [docs/operations/development.md](../../docs/operations/development.md).
- Código actual verificado: `src/application.py`, `src/api/errors.py`, `src/settings/oidc_settings.py`, `src/core/services/oidc.py`, `src/core/services/cache/` (`base.py`, `deps.py`, `valkey.py`), `src/api/authorization/` (`domain/authorization.py`, `domain/errors.py`, `application/authorization_cases.py`, `infrastructure/authorization_api.py`, `repository/dao.py`, `repository/models.py`), `src/api/subscriptions/` (`domain/operators.py`, `application/operator_cases.py`, `infrastructure/operators_api.py`), `scripts/export_contracts.py` y `tests/test_project_structure.py`.

## Architecture Decisions

- **`D45` (propuesta a aprobar en `C01`, actualiza `D06`, `D09` y `D23` · alcance confirmado por el usuario el 2026-12-18):** Reemplazar Keycloak por **Authentik** como proveedor externo de identidad y habilitar autenticación nativa de credenciales desde el escritorio hacia `nightingale-api` mediante **Authentik Flow Executor API** (`/api/v3/flows/executor/<flow-slug>/`). Quedan confirmados los tres puntos de alcance:
  1. **MFA TOTP incluido en este corte** (`POST /v1/auth/login/mfa`).
  2. **Operadores de suscripciones (`D23`)** conservan `POST /v1/operator/credentials` (JWT `RS256` de Authentik) y añaden `POST /v1/operator/login` + `POST /v1/operator/login/mfa` sobre el mismo adaptador Flow Executor, estrictamente aislados del personal.
  3. **`POST /v1/auth/device-tokens` se conserva** adaptado a JWT `RS256` de Authentik para interoperabilidad y herramientas administrativas.
- **Flujo nativo sin navegador externo ni persistencia de contraseñas:**
  - `POST /v1/auth/login` recibe `{ identifier, password, deviceName, clientVersion, localSchemaVersion }` (`extra="forbid"`, `password` con `repr=False` para impedir que aparezca en logs, trazas o errores).
  - `nightingale-api` ejecuta el Flow Executor de Authentik por red privada **antes** de abrir `transaction(db)`: `GET /api/v3/flows/executor/<slug>/?query=` (con parámetro obligatorio `query=`), envía `X-CSRFToken` tomado de la cookie `authentik_csrf` en cada `POST`, sigue redirecciones **únicamente** dentro del mismo origen de `authentik_base_url` (rechazando redirecciones externas), avanza `ak-stage-identification` (`uid_field`) → `ak-stage-password` (`password`), y trata respuestas HTTP `200` con `response_errors` no vacío como fallo de credenciales.
  - Si Authentik completa la autenticación (`xak-flow-redirect`): la API obtiene la identidad canónica vía `GET /api/v3/core/users/me/` (`uid`, `name`/`username`) usando la sesión efímera de ese intento, cierra/descarta inmediatamente la sesión efímera en Authentik, abre `transaction(db)`, ejecuta `dao_users.get_or_create`, crea `Device` + `DeviceToken` opaco (`ngt_...`, sin vencimiento y revocable en PostgreSQL) + `ControlAudit(action="IssueDeviceToken")` y responde `201` con `NativeLoginAuthenticated`: `{ status: "authenticated", oidcIssuer, oidcSubject, displayName, credential: DeviceTokenIssued }`. Incluir `oidcIssuer` y `oidcSubject` es indispensable para que el escritorio persista la credencial única en `NativeSecretStore` (`CredentialKey::new`) antes de llamar a `GET /v1/me`.
  - Si Authentik responde con etapa MFA (`ak-stage-authenticator-validate`, TOTP): la API guarda **solo** el estado/cookies efímeros del flujo, `target_kind: "device" | "operator"`, `flow_slug` y metadatos del dispositivo en `src/core/services/cache` con TTL de `300 s` bajo un `challengeId` opaco de un solo uso (**nunca** guarda la contraseña), y responde `202` con `{ status: "mfa_required", challengeId, methods, expiresAt }`. `POST /v1/auth/login/mfa` recibe `{ challengeId, code }`, verifica `target_kind == "device"` (aislamiento estricto frente a `target_kind == "operator"`), completa el reto en Authentik, elimina el `challengeId` del cache (uso único) y emite `201` con `NativeLoginAuthenticated` dentro de `transaction(db)`.
  - Ante usuario inexistente, contraseña errónea, código MFA inválido/expirado o cuenta deshabilitada en Authentik: respuesta uniforme `401` (`AUTHENTICATION_REQUIRED` vía `http_error` en `src/api/errors.py`), evitando enumeración de cuentas. Usuario `inactive` en `app_users` devuelve `403` (`PERMISSION_DENIED`); indisponibilidad de Authentik devuelve `503` (`DEPENDENCY_UNAVAILABLE`).
- **Ciclo de vida del `Cache` para retos MFA:**
  - `src/application.py` (`listener_lifespan`) inicia y cierra `get_cache()` (`await cache.start()` / `await close_cache()`) junto al ciclo de vida de la app para que `ValkeyCache` funcione entre múltiples procesos en producción e `InMemoryCache` en desarrollo/pruebas.
- **Unicidad canónica `(oidc_issuer, oidc_subject)` y compatibilidad OIDC JWT:**
  - El Blueprint YAML de Authentik configura una `signing_key` RSA (`RS256`, evitando el fallback `HS256`), `grant_types: ["authorization_code"]` y `sub_mode: hashed_user_id`, garantizando que el `uid` devuelto por `GET /api/v3/core/users/me/` coincida exactamente con el claim `sub` emitido en los JWT OIDC de Authentik.
  - `src/core/services/oidc.py` retira la exigencia exclusiva de Keycloak `claims["typ"] == "Bearer"` y valida firma `RS256` contra JWKS, `iss`, `sub`, `aud`, `azp`, `scope`, `exp`, `nbf`, `iat`, rechazando ID tokens (ausencia de `azp`/`scope`, presencia de `at_hash`/`c_hash`, o `typ` de ID token; note que Authentik copia `nonce` también al access token).
- **Invariantes hexagonales, de contratos y de estructura preservados:**
  - **Cero migración Alembic:** las tablas `app_users`, `devices`, `device_tokens` y `platform_operators` ya almacenan `(oidc_issuer, oidc_subject)` agnósticos al proveedor.
  - `scripts/export_contracts.py` exige paridad exacta 1:1 entre la tabla de rutas de `docs/api-v1.md` y las rutas registradas en `FastAPI`; por ello, las nuevas filas de tabla de rutas en `docs/api-v1.md` se añaden en `T06` (al registrar los endpoints) y `--check` se ejecuta en `T10`–`T11`.
  - `infrastructure/` mantiene solo endpoints `async` decorados con `@router.*` sin `Request` ni helpers (`tests/test_authorization_structure.py`), usando `response: Response` para alternar `201`/`202`, `responses={202: {"model": NativeLoginMfaRequired}}` y anotaciones de retorno explícitas en toda ruta (`tests/test_project_structure.py`).
  - `application/` no importa `fastapi` ni `sqlalchemy` en runtime ni llama métodos directos sobre `db`; `domain/` no importa `httpx`/`jwt`/`core.services`; `repository/dao.py` conserva exactamente `{"AppUserDAO", "DeviceDAO", "DeviceTokenDAO"}`.
  - Cero nuevos `Any`, `cast` o `type: ignore` (respetando los límites globales de `tests/test_project_structure.py`: `type: ignore <= 4`, `Any <= 17`, `cast <= 11`).
  - Sin cambios en permisos clínicos, `billing`, `clinical_documents`, `inventory`, `sync` ni Patient Hub.

## Dependency Order

```text
T01 (D45 + docs/decisions.md + access-design.md + api-v1.md sección diseño + development.md)
  └──► T02 (compose.yaml Authentik + init.sql + .env.example + Blueprint YAML + retiro realm.json)
         └──► C01 (Aprobación formal de D45, contratos nativo/MFA/operadores y stack Authentik saludable)
                ├──► T03 (oidc_settings.py + oidc.py compatibles con Authentik RS256)
                └──► T04 (core/services/authentik.py Flow Executor + MFA cache + lifespan application.py + tests)
                       └──► C02 (Revisión adaptadores Authentik/OIDC, Cache lifespan y cero fugas)
                              └──► T05 (authorization/domain + authorization_cases.py login/mfa)
                                     └──► T06 (authorization_api.py + operators domain/cases/api + tabla rutas api-v1.md)
                                            └──► T07 (tests unitarios/HTTP + test_*structure*.py)
                                                   └──► C03 (Revisión casos de uso, HTTP, operadores y estructura)
                                                          ├──► T08 (Probes en vivo Authentik + PostgreSQL)
                                                          └──► T09 (Scripts create_practice/seed + guía remapeo)
                                                                 └──► T10 (export_contracts.py --check)
                                                                        └──► T11 (docs cierre + verificación integral)
                                                                               └──► C04 (Aceptación final API)
```

## Task List

### Phase 1: Decisiones Normativas, Contrato HTTP e Infraestructura Local Authentik
- [x] T01: Formalizar `D45` y la especificación de Authentik + login nativo/MFA en `docs/decisions.md`, `docs/access-design.md`, `docs/api-v1.md` y `docs/operations/development.md`
- [x] T02: Reemplazar Keycloak por Authentik en el entorno Docker Compose local (`compose.yaml`, `docker/postgres/init.sql`, `.env.example`, `test-support/oidc/authentik-blueprint.yaml`)

### C01: Revisión de `D45`, contrato HTTP de login nativo/MFA y stack local Authentik
- [x] Decisión `D45` revisada con el alcance confirmado (MFA TOTP, operadores JWT + login/MFA, conservación de `/v1/auth/device-tokens`) *(Aceptado el 2026-12-18: corregido blueprint a `sub_mode: hashed_user_id` (`uid`) y `grant_types: ["authorization_code"]` tras probe en vivo)*
- [x] Especificación de `POST /v1/auth/login`, `POST /v1/auth/login/mfa`, `POST /v1/operator/login`, `POST /v1/operator/login/mfa` y `NativeLoginAuthenticated` revisada
- [x] Stack local `authentik-server` + `authentik-worker` arranca saludable con blueprint YAML y firma `RS256` aplicados

### Phase 2: Configuración y Adaptadores de Identidad (`settings/` y `core/services/`)
- [x] T03: Adaptar `src/settings/oidc_settings.py` y `src/core/services/oidc.py` a Authentik (settings Flow Executor, validación HTTPS fuera de loopback, retiro de `"typ": "Bearer"` de Keycloak y validación `RS256` JWKS)
- [x] T04: Implementar `src/core/services/authentik.py` (Flow Executor con `?query=`, `X-CSRFToken`, redirección mismo origen, detección de `response_errors`, `/api/v3/core/users/me/` `uid`, descarte de sesión efímera, reto MFA en `Cache` con `target_kind` sin contraseña), enlazar `Cache` en `src/application.py` + `tests/test_authentik_service.py`

### C02: Revisión de adaptadores Authentik/OIDC y ciclo de vida de `Cache`
- [x] Validación JWT `RS256` contra JWKS de Authentik y rechazo de ID tokens verificados
- [x] Flow Executor mockeado cubre éxito directo, `401` uniforme (`AUTHENTICATION_REQUIRED`), `response_errors`, reto MFA con TTL/aislamiento `target_kind`, `Cache` lifespan y cero fugas de contraseñas/cookies
- [x] Revisión del usuario completada

### Phase 3: Dominio, Casos de Uso, Endpoints HTTP y Operadores (`api/authorization` y `api/subscriptions`)
- [x] T05: Añadir esquemas de login nativo/MFA (`NativeLoginRequest`, `NativeMfaRequest`, `NativeLoginAuthenticated` con `oidcIssuer`/`oidcSubject`/`displayName`, `NativeLoginMfaRequired`, `AuthConfigResponse`) en `src/api/authorization/domain/` e implementar `login_with_credentials` y `complete_login_mfa` en `authorization_cases.py`
- [x] T06: Exponer `POST /v1/auth/login` (`201`/`202` con `Response`) y `POST /v1/auth/login/mfa` en `authorization_api.py`, implementar `POST /v1/operator/login` y `POST /v1/operator/login/mfa` en `subscriptions` (`D23`) y sincronizar la tabla de rutas en `docs/api-v1.md`
- [x] T07: Ampliar `tests/test_access_credentials.py`, añadir `tests/test_native_login.py` (cubriendo también `test_subscription_access.py`), y verificar cumplimiento estricto de `tests/test_authorization_structure.py` y `tests/test_project_structure.py` + smoke test en vivo contra Docker (`201`/`401` + `GET /v1/me`)

### C03: Revisión de casos de uso, HTTP, operadores y límites hexagonales
- [x] Todas las pruebas unitarias, HTTP y de estructura (`test_*structure*.py`, incluidos ratchets `Any`/`cast`/`type: ignore`) pasan sin regresiones
- [x] Aislamiento estricto entre personal (`authorization`, `target_kind="device"`) y operadores (`subscriptions`, `target_kind="operator"`) verificado
- [x] Revisión del usuario completada

### Phase 4: Probes en Vivo contra Authentik, Scripts de Alta y Exportación de Contratos
- [x] T08: Migrar probes en vivo (`test-support/oidc/check.py`, `test-support/access/check.py`, `test-support/subscriptions/check.py`, `test-support/sync/check.py` y dependientes `accounts`, `billing`, `vademecum`) y verificar contra Authentik + PostgreSQL reales (pasando `oidc`, `access`, `accounts`, `subscriptions`, `vademecum`; los probes ajenos `sync`/`billing` pasan su fase Authentik y fallan en aserciones previas a esta sesión)
- [x] T09: Actualizar ejemplos `scripts/seed/` y su `README.md` al `issuer`/`subject` (`uid`) de Authentik y documentar el remapeo administrativo Keycloak → Authentik en `docs/operations/development.md`
- [x] T10: Regenerar y verificar el paquete oficial `contracts/api-v1/` (`uv run python scripts/export_contracts.py` y `--check`: `207 paths, 423 HTTP schemas, 166 batch actions`)
- [x] T11: Actualizar `docs/nightingale-api.md`, `README.md` y `test-support/README.md`, alinear SNI `localhost:19443` en `.env.example`/`compose.yaml` y ejecutar la compuerta integral de cierre

### C04: Aceptación final API y entrega oficial del contrato `api-v1`
- [x] Suite completa, pruebas de estructura, probes en vivo contra Authentik+PostgreSQL y `export_contracts.py --check` en verde
- [x] Contrato `contracts/api-v1/` entregado al plan espejo de escritorio ([P-20261218-01-authentik-native-login-desktop](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261218-01-authentik-native-login-desktop/plan.md))
- [x] Aceptación final del usuario completada

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Diferencia entre `uid` de `/api/v3/core/users/me/` y `sub` del JWT OIDC en Authentik | High | Fijar explícitamente `sub_mode: hashed_user_id` en el Blueprint YAML del proveedor Authentik y comprobar equivalencia exacta en `T08` (`test-support/oidc/check.py`). |
| Authentik firma tokens con `HS256` por defecto si no se asigna Signing Key RSA | High | Configurar `signing_key` RSA en el Blueprint YAML y validar `alg == "RS256"` en `oidc.py` y en el probe en vivo. |
| Redirecciones, CSRF o parámetro `?query=` faltante rompen el Flow Executor de Authentik | High | Enviar `?query=` explícito, extraer `authentik_csrf` y enviarlo en `X-CSRFToken`, validar redirecciones solo al mismo origen de Authentik y leer `response_errors` en HTTP `200`. |
| Cruce de `challengeId` MFA entre personal y operadores (`D23`) o reuso de reto | High | Guardar `target_kind: "device" | "operator"` dentro del registro en `Cache` y rechazar/eliminar en un solo uso atómico antes de emitir credencial. |
| Exposición accidental de contraseñas o cookies de flujo en logs/errores/cache | High | Usar `Field(repr=False)` en esquemas Pydantic, no loguear payloads ni cabeceras `Cookie`, no guardar jamás la contraseña en `Cache`, y descartar/cerrar la sesión efímera de Authentik tras obtener identidad. |
| Desincronización prematura entre tabla de rutas de `docs/api-v1.md` y rutas FastAPI | Medium | No añadir filas en la tabla de rutas de `docs/api-v1.md` en `T01`; actualizar la tabla en `T06` al exponer las rutas y validar con `export_contracts.py --check` en `T10`–`T11`. |
| Desincronización de usuarios ya sembrados con `(oidc_issuer, oidc_subject)` de Keycloak | Medium | Documentar en `T09` el procedimiento de remapeo administrativo para bases locales/existentes sin automatizar enlaces por email (`D06`). |

## Open Questions

- Ninguna: las 3 decisiones de alcance de `D45` fueron confirmadas por el usuario el 2026-12-18 (MFA TOTP incluido, operadores con JWT + login/MFA nativo y conservación de `POST /v1/auth/device-tokens` adaptado a `RS256` de Authentik).
