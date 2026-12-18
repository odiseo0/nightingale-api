# Sembrado incremental de datos de prueba (`scripts/seed`)

Este módulo crea datos sintéticos realistas en **PostgreSQL** (local o en la nube) pasando por la **capa de aplicación real** de Nightingale API (`bootstrap_practice`, `accept_operation`, `accept_invitation`), de modo que `change_log`, `account_sync_heads`, `operation_receipts`, `audit_events` y las validaciones de dominio se generen exactamente igual que en producción.

No depende de Authentik ni de ningún proveedor OIDC concreto: solo recibe `issuer` y los `subject` de los dos actores (médico titular y asistente).

## Perfiles disponibles

| Perfil | Archivo de ejemplo | Descripción |
|---|---|---|
| `general_medicine` | `scripts/seed/general_medicine.example.json` | Médico general independiente + asistente, adultos y menores, agenda mixta. |
| `pediatrics` | `scripts/seed/pediatrics.example.json` | Pediatra independiente + asistente, activa módulos `pediatrics`, `neonatology` y `adolescent_medicine`, servicios pediátricos y pacientes desde recién nacidos hasta adolescentes (incluyendo gemelos con madre compartida). |

Puedes seleccionar el perfil en el JSON (`"profile": "pediatrics"`) o sobrescribirlo por CLI con `--profile pediatrics`.

## Niveles disponibles

| Nivel | Contenido |
|---|---|
| `0` | Alta de consulta independiente, dispositivos temporales del seeder, invitación/aceptación del asistente y permisos clínicos mixtos (`read_write` en mediciones/vacunas, `read` en perfil/alergias/condiciones/atenciones, `none` en el resto). |
| `1` | 5 servicios (4 activos con distintas duraciones + 1 inactivo), reglas semanales (L–V jornada partida, sábado mañana), 1 excepción de horario y 2 bloqueos. |
| `2` | 4 contactos y 13 pacientes sintéticos con casos borde (doble documento, menores con representante compartido, adultos mayores, nacimiento 29-feb, nombres largos con acentos, borradores e inactivo). |
| `3` | ~22 citas relativas a `--base-date`: pasado (`completed`, `no_show`, `cancelled`), día denso con 8 citas activas + 1 turno cancelado y re-agendado, cita reprogramada e historial futuro. |

## Configuración

1. Copia `scripts/seed/general_medicine.example.json` a `.tmp/seed-general.json` (Git ignora `.tmp/`).
2. Reemplaza `issuer`, `owner.subject` y `assistant.subject` con los valores reales de tu proveedor OIDC (**Authentik** local o IdP en producción). El valor de `issuer` debe coincidir exactamente con `OIDC_ISSUER` (`scripts/create_practice.py` rechaza discrepancias).

> Para obtener los `subject` en Authentik local (`fixture-owner` y `fixture-assistant`, que corresponden al campo `uid` de Authentik con `sub_mode: hashed_user_id`), inicia sesión una vez vía `POST /v1/auth/login` o consúltalos en la respuesta de `GET /v1/me` / consola de Authentik. También puedes pasarlos por CLI con `--issuer`, `--owner-subject` y `--assistant-subject`.

## Uso

### 1. Validar sin conectar a la base de datos (`--dry-run`)

```powershell
uv run --locked python -m scripts.seed `
  --config scripts/seed/general_medicine.example.json `
  --level 3 `
  --dry-run
```

### 2. Ejecutar contra PostgreSQL local (Docker Compose o clúster local)

```powershell
$env:SEED_DATABASE_URI = 'postgresql+asyncpg://nightingale_migrator:Fixture-migrator-2026!@127.0.0.1:55432/nightingale_local'
uv run --locked python -m scripts.seed `
  --config .tmp/seed-general.json `
  --level 3
Remove-Item Env:SEED_DATABASE_URI
```

### 3. Ejecutar contra PostgreSQL en la nube

Usa la misma URI `postgresql+asyncpg://...` de tu instancia cloud (con parámetros TLS si aplican, por ejemplo `?ssl=require`) y el rol con permisos de `bootstrap` (el mismo que ejecuta migraciones o `create_practice.py`):

```powershell
$env:SEED_DATABASE_URI = 'postgresql+asyncpg://USER:PASSWORD@HOST:5432/DBNAME?ssl=require'
uv run --locked python -m scripts.seed `
  --config .tmp/seed-general.json `
  --level 3
Remove-Item Env:SEED_DATABASE_URI
```

### 4. Ejecución incremental e idempotencia

El seeder guarda los UUIDv7 creados en `.tmp/seed-manifest.json` (configurable con `--manifest`).
- Puedes ejecutar primero `--level 1` y más adelante `--level 3`: las operaciones ya aplicadas responderán `duplicate` de forma segura y solo se crearán los niveles nuevos.
- Al finalizar cada corrida, los tokens temporales usados por el CLI se revocan automáticamente.

## Prueba de flujo real en Nightingale Desktop (una sola ventana)

1. Inicia sesión en Desktop como **médico titular** (`owner`): verás la descarga automática del snapshot inicial con la agenda, pacientes y servicios.
2. Atiende una cita del día (crea una atención, registra mediciones/notas, marca como atendida).
3. Cierra sesión localmente en Desktop e inicia sesión como **asistente** (`assistant`): comprobarás la sincronización de tus cambios y las restricciones de permisos clínicos (puede ver perfil/alergias/condiciones, editar mediciones/vacunas, y no ve notas/planes).
