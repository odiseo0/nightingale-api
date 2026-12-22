# P-20261221-02-registration-api: Registro Autoservicio de Usuarios en Authentik (Admin API) e Invitaciones con Nombre de Consulta

**Status:** Completed
**Created:** 2026-12-21
**Updated:** 2026-12-21
**Task list:** [todo.md](todo.md)
**Mirror desktop plan:** [P-20261221-02-registration-wizard-desktop](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261221-02-registration-wizard-desktop/plan.md)
**Related plans:** [P-20261218-01-authentik-native-login-api](../P-20261218-01-authentik-native-login-api/plan.md) (Authentik y login nativo)

## Overview

Habilitar el registro autoservicio de usuarios detrás de `nightingale-api` mediante **`POST /v1/auth/register`**, de modo que las aplicaciones de escritorio y móvil nunca expongan la interfaz de Authentik ni redirijan a un navegador externo. La API crea el usuario en **Authentik** por red privada usando la **Admin REST API** (`POST /api/v3/core/users/` y `POST /api/v3/core/users/{pk}/set_password/`) con un token de cuenta de servicio de privilegios mínimos (`OIDC_AUTHENTIK_API_TOKEN`), registra `AppUser` + `Device` + token opaco `DeviceToken` (`ngt_...`, sin vencimiento y revocable en PostgreSQL) + `ControlAudit` en una única `transaction(db)`, y responde `201` con el mismo contrato `NativeLoginAuthenticated` del login nativo.

El registro establece `is_active: true` de forma inmediata (la verificación de correo queda diferida al componente de comunicaciones `D46`). Asimismo, `GET /v1/auth/config` expone `registrationSupported: bool` y `InvitationResponse` incorpora `accountDisplayName: str | None = None` (retrocompatible) para que los asistentes recién registrados visualicen el nombre de la consulta que los invita en `GET /v1/me/invitations` en lugar de un UUID crudo. **No se requieren migraciones Alembic.**

## Source of Truth

- [AGENTS.md](../../AGENTS.md) y [tasks/README.md](../README.md).
- [docs/decisions.md](../../docs/decisions.md) (`D06`, `D09`, `D10`, `D14`, `D45`, `D46`), [docs/access-design.md](../../docs/access-design.md), [docs/api-v1.md](../../docs/api-v1.md), [docs/nightingale-api.md](../../docs/nightingale-api.md) y [docs/operations/development.md](../../docs/operations/development.md).
- Código actual verificado: `src/settings/oidc_settings.py`, `src/core/services/authentik.py`, `src/core/services/cache/`, `src/application.py`, `src/api/errors.py`, `src/api/authorization/` (`domain/authorization.py`, `domain/errors.py`, `application/authorization_cases.py`, `infrastructure/authorization_api.py`, `repository/dao.py`, `repository/models.py`), `src/api/accounts/` (`domain/accounts.py`, `application/invitations_cases.py`), `test-support/oidc/authentik-blueprint.yaml`, `test-support/access/check.py`, `compose.yaml`, `.env.example`, `scripts/export_contracts.py`, `tests/test_authorization.py`, `tests/test_native_login.py`, `tests/test_authorization_structure.py` y `tests/test_project_structure.py`.

## Architecture Decisions

- **`D53` (propuesta para revisión en `C01`, amplía `D09` y `D45`):** Registro autoservicio nativo de usuarios en Authentik vía Admin REST API detrás de `nightingale-api` (`POST /v1/auth/register`). El usuario se activa de inmediato (`is_active: true`), el correo jamás enlaza cuentas existentes automáticamente (`D06`), la verificación por correo queda diferida a `D46`, y no se añaden migraciones Alembic.
- **Por qué Admin REST API y no Enrollment Flow Executor:** el login utiliza Flow Executor porque Authentik no expone un endpoint REST directo para verificar contraseñas ni resolver retos MFA TOTP. Para dar de alta usuarios, Admin REST API ofrece errores deterministas por campo, devuelve inmediatamente el `uid` canónico (`sub_mode: hashed_user_id`), permite fijar la contraseña y admite compensación limpia (`DELETE /api/v3/core/users/{pk}/`) si falla la contraseña o PostgreSQL.
- **Cuenta de servicio RBAC mínima en Authentik (sin superusuario):** `test-support/oidc/authentik-blueprint.yaml` define el usuario de servicio `nightingale-registrar` (`path: goauthentik.io/service-accounts`, `attributes: { goauthentik.io/user/service-account: true }`), un `authentik_rbac.role` dedicado con únicamente 4 permisos: `authentik_core.add_user`, `authentik_core.view_user`, `authentik_core.delete_user` y **`authentik_core.reset_user_password`** (obligatorio en Authentik para invocar `set_password`, sin `change_user`), y un `authentik_core.token` con `intent: "api"`. El secreto se inyecta en API vía `OIDC_AUTHENTIK_API_TOKEN` (`repr=False`, sin caracteres de control) y debe tratarse como secreto de alta sensibilidad exclusivo del servicio `api`.
- **Unicidad de correo electrónico en Authentik:** Django/Authentik no impone unicidad de `email` por defecto en `POST /api/v3/core/users/`, y el filtro `?email=` de Authentik `2026.11.0` es *case-sensitive*, lo que volvería ambiguo el inicio de sesión por correo en `ak-stage-identification`. Antes de crear, `authentik.register_user` normaliza `email = email.strip().lower()`, consulta `GET /api/v3/core/users/?search=<email>&page_size=100` (recorriendo `pagination.next` si aplica) comprobando coincidencia exacta *case-insensitive* en Python, y rechaza con `409 ALREADY_EXISTS` tanto `username` como `email` duplicados.
- **Límite transaccional, compensación y protección de contraseñas:** todas las llamadas HTTP a Authentik ocurren **fuera** de `transaction(db)`. Si `POST /api/v3/core/users/{pk}/set_password/` falla o falla el commit en PostgreSQL, se ejecuta compensación *best-effort* `DELETE /api/v3/core/users/{pk}/` para no dejar usuarios huérfanos en Authentik. El campo `password` de `NativeRegisterRequest` usa `Field(repr=False)` y nunca se persiste en PostgreSQL, `Cache` ni logs.
- **Rate limiting ligero en `Cache` existente (sin nuevas dependencias):** `POST /v1/auth/register` aplica un límite sencillo de intentos reutilizando `src/core/services/cache` (ya gestionado en el lifespan de `src/application.py`), respondiendo `429 CONNECTION_LIMIT` vía `src/api/errors.py`.
- **Nombre de consulta en invitaciones para asistentes:** `InvitationResponse` (`src/api/accounts/domain/accounts.py`) añade `account_display_name: str | None = None` (retrocompatible), poblado en `get_invitations` (`src/api/accounts/application/invitations_cases.py`) sin alterar los recibos idempotentes de `AcceptInvitation`, sus proyecciones de `sync` ni el esquema físico.
- **Contrato HTTP alineado con `src/api/errors.py`:**
  - `GET /v1/auth/config` añade `registrationSupported: bool` calculado desde la presencia de `authentik_base_url` y `authentik_api_token` (sin exponer secretos).
  - `POST /v1/auth/register` recibe `NativeRegisterRequest` (`fullName`, `email`, `username`, `password` con `repr=False`, `deviceName`, `clientVersion`, `localSchemaVersion`, `extra="forbid"`). Responde `201` (`NativeLoginAuthenticated`), `409` (`ALREADY_EXISTS` para `username`/`email` duplicado), `422` (`VALIDATION_ERROR` para entrada o política de contraseña inválida), `429` (`CONNECTION_LIMIT`) o `503` (`DEPENDENCY_UNAVAILABLE` cuando Authentik o `OIDC_AUTHENTIK_API_TOKEN` no están disponibles).
- **Invariantes hexagonales, ratchets y paridad contractual:**
  - `tests/test_authorization_structure.py`: conservar exactamente `{"AppUserDAO", "DeviceDAO", "DeviceTokenDAO"}`, solo endpoints `async` decorados en `infrastructure/`, sin imports runtime de `sqlalchemy`/`fastapi` en `application/`, y sin `httpx`/`jwt`/`core.services` en `domain/`.
  - `tests/test_project_structure.py`: cero nuevos `Any`, `cast` o `type: ignore` (`type: ignore <= 4`, `Any <= 17`, `cast <= 11`) y anotaciones de retorno explícitas en toda ruta.
  - `scripts/export_contracts.py`: exige paridad 1:1 entre la tabla de rutas de `docs/api-v1.md` y FastAPI; la nueva fila `POST /v1/auth/register` se añade en `T05` junto con la ruta y `--check` se ejecuta en `T08`.
  - No modifica permisos clínicos, `billing`, `clinical_documents`, `inventory`, `sync`, `subscriptions` ni Patient Hub.

## Dependency Order

```text
T01 (D53 + docs/decisions.md + access-design.md + api-v1.md narrativa + development.md)
  └──► T02 (authentik-blueprint.yaml RBAC mínimo + compose.yaml + .env.example + oidc_settings.py)
         └──► C01 (Aprobación formal de D53, contrato HTTP y cuenta de servicio RBAC en Authentik local)
                └──► T03 (core/services/authentik.py: register_user + email único + delete_user + tests)
                       └──► T04 (authorization/domain + errors + authorization_cases.py register_with_credentials + rate limit)
                              └──► T05 (authorization_api.py POST /v1/auth/register + tabla docs/api-v1.md + InvitationResponse.accountDisplayName)
                                     └──► C02 (Revisión adaptador, casos de uso, HTTP, compensación e invitaciones)
                                            └──► T06 (tests/test_native_register.py + actualización test_authorization.py y test_native_login.py)
                                                   └──► T07 (Probe vivo test-support/access/check.py + test_*structure*.py)
                                                          └──► T08 (export_contracts.py + --check + docs/nightingale-api.md)
                                                                 └──► C03 (Aceptación final API y entrega de contracts/api-v1/)
```

## Task List

### Phase 1: Decisión Normativa, Cuenta de Servicio RBAC y Configuración
- [x] T01: Formalizar `D53` y la especificación de registro nativo e invitaciones en `docs/decisions.md`, `docs/access-design.md`, `docs/api-v1.md` (narrativa) y `docs/operations/development.md`
- [x] T02: Configurar cuenta de servicio RBAC mínima (`reset_user_password`) en `test-support/oidc/authentik-blueprint.yaml`, `compose.yaml`, `.env.example` y `src/settings/oidc_settings.py`

### C01: Revisión de `D53`, contrato y RBAC de Authentik
- [x] Decisión `D53` aprobada con registro inmediato (`is_active: true`), verificación de correo diferida a `D46` y sin migraciones Alembic (aceptado por el usuario el 2026-12-21)
- [x] Stack Docker local aplica el Blueprint YAML con el rol mínimo de 4 permisos (incluyendo `authentik_core.reset_user_password`, sin `change_user`) y `OIDC_AUTHENTIK_API_TOKEN` sin hacer superusuario a la cuenta de servicio
- [x] Revisión del usuario completada (2026-12-21)

### Phase 2: Adaptador Authentik, Casos de Uso, Endpoint HTTP e Invitaciones
- [x] T03: Implementar `register_user` (con verificación *case-insensitive* de email único) y `delete_user` en `src/core/services/authentik.py` y cubrirlos en `tests/test_authentik_service.py`
- [x] T04: Añadir `NativeRegisterRequest`, `AuthConfigResponse.registration_supported`, errores de dominio y `register_with_credentials` (con rate-limit en `Cache` y compensación) en `src/api/authorization/`
- [x] T05: Exponer `POST /v1/auth/register`, sincronizar la tabla de rutas en `docs/api-v1.md` y añadir `accountDisplayName` retrocompatible en `InvitationResponse` / `invitations_cases.py`

### C02: Revisión de adaptador, dominio, casos de uso, HTTP e invitaciones
- [x] Llamadas a Authentik estrictamente fuera de `transaction(db)`, compensación `DELETE` ante fallo de contraseña o BD, y cero persistencia/log de contraseñas
- [x] `POST /v1/auth/register` devuelve `201`, `409 ALREADY_EXISTS`, `422 VALIDATION_ERROR`, `429 CONNECTION_LIMIT` y `503 DEPENDENCY_UNAVAILABLE`
- [x] `GET /v1/me/invitations` incluye `accountDisplayName` sin alterar `AcceptInvitation` ni `sync`
- [x] Revisión del usuario completada (2026-12-21)

### Phase 3: Pruebas, Probe Vivo, Estructura y Exportación de Contratos
- [x] T06: Crear `tests/test_native_register.py` y actualizar aserciones estrictas en `tests/test_authorization.py` y `tests/test_native_login.py`
- [x] T07: Actualizar `test-support/access/check.py` (nuevas claves de `/v1/auth/config` y probe vivo de registro/compensación) y verificar `test_*structure*.py`
- [x] T08: Regenerar y verificar `contracts/api-v1/` (`scripts/export_contracts.py` y `--check`) y actualizar `docs/nightingale-api.md`

### C03: Aceptación final API y entrega oficial del contrato `api-v1`
- [x] Pruebas unitarias, HTTP, estructura (`test_*structure*.py`), probe vivo contra Authentik + PostgreSQL y `export_contracts.py --check` en verde (aceptado por el usuario el 2026-12-21)
- [x] Paquete `contracts/api-v1/` listo para importarse en [P-20261221-02-registration-wizard-desktop](file:///c:/Users/Usuario/Documents/Github/nightingale/tasks/P-20261221-02-registration-wizard-desktop/plan.md)
- [x] Aceptación final del usuario completada (2026-12-21)

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Email duplicado en Authentik (Django no impone unicidad de `email` por defecto y `?email=` es *case-sensitive*) vuelve ambiguo el login por correo | High | `authentik.register_user` normaliza `email` a minúsculas, consulta `GET /api/v3/core/users/?search=<email>&page_size=100` (con paginación) y comparación exacta *case-insensitive* en Python, devolviendo `409 ALREADY_EXISTS` antes de crear. |
| Falta del permiso `authentik_core.reset_user_password` provoca `403` en `set_password` y usuarios sin contraseña | High | Declarar explícitamente `authentik_core.reset_user_password` en el `authentik_rbac.role` del Blueprint YAML y probarlo contra Docker Authentik vivo en `T02`/`T07`. |
| Usuario huérfano en Authentik si falla `set_password` o la transacción PostgreSQL | High | Ejecutar compensación *best-effort* `DELETE /api/v3/core/users/{pk}/` en ambos caminos de error y cubrirlo en `tests/test_native_register.py`. |
| Exposición accidental de contraseñas o `OIDC_AUTHENTIK_API_TOKEN` en logs, errores o esquemas | High | Usar `Field(repr=False)` en `NativeRegisterRequest.password` y `OIDCSettings.authentik_api_token`, sin loguear payloads ni cabeceras `Authorization`. |
| Fallo de pruebas estrictas existentes al añadir `/v1/auth/register` y `registrationSupported` | Medium | Actualizar explícitamente `tests/test_authorization.py` (conjunto exacto de rutas `/v1/auth/*`), `test-support/access/check.py` (claves exactas de `/v1/auth/config`) y la tabla de rutas en `docs/api-v1.md` en `T05`–`T07`. |
| Ruptura de paridad `docs/api-v1.md` en `export_contracts.py` si se añade la fila antes del endpoint | Medium | Documentar solo de forma narrativa en `T01` y añadir la fila de tabla `| POST | \`/v1/auth/register\` |` únicamente en `T05` al registrar la ruta FastAPI. |
| Superación de ratchets en `tests/test_project_structure.py` (`type: ignore <= 4`, `Any <= 17`, `cast <= 11`) | Medium | No introducir nuevos `Any`, `cast` ni `type: ignore`; tipar explícitamente cada retorno de endpoint y validar `test_*structure*.py` en `T07`. |

## Open Questions

- Ninguna bloqueante: las decisiones de producto y arquitectura (Authentik Admin API detrás de la API, registro inmediato `is_active: true`, verificación de correo diferida a `D46`, e inclusión del camino de asistentes) fueron confirmadas y revisadas el 2026-12-21.
