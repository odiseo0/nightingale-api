# Nightingale API

API de autorización, aceptación del estado compartido y sincronización de Nightingale. Python y FastAPI; PostgreSQL operativo privado. Este repositorio también tendrá los módulos y workers de recordatorios, entregas, integración con n8n e indicadores básicos.

El escritorio guarda su trabajo con Rust/SQLite sin esperar a esta API. Patient Hub tendrá su propio repositorio para la interfaz web; Nightingale API tendrá todas sus funciones de servidor. Ninguno recibe acceso SQL al PostgreSQL operativo. Este reparto sustituye el servidor y almacén propios antes propuestos para el Hub ([D11](docs/decisions.md#d11--interfaz-del-hub-y-servidor-en-nightingale-api)).

El alcance futuro del Hub incluye micrositios públicos con plantillas para médico independiente y clínica o centro médico, sin cuentas de paciente ni inicio de sesión. El acceso a una cita existente será limitado: consulta permitida, confirmación, cancelación según reglas, solicitud de reprogramación y consulta del resultado. El paciente no podrá reservar, explorar horarios para elegir otro ni marcar ausencias. Pedir un cambio conserva estado, horario y confirmación; el personal decide y API aplica la reprogramación.

El [contrato actual](docs/api-v1.md) sirve al escritorio y al personal autorizado. No incluye endpoints públicos de micrositio ni acciones del paciente. Sus datos y rutas internas no son un contrato público del Hub. D11 acuerda el alcance futuro; quedan por diseñar accesos, proyecciones y formas HTTP. La presentación pública de clínicas no amplía por sí sola su gestión interna, las sedes o el escritorio.

## Documentos

| Documento | Función |
|---|---|
| [Especificación](docs/nightingale-api.md) | Fuente del alcance y los límites confirmados |
| [Registro clínico y seguimiento del paciente](docs/patient-clinical-record.md) | Referencia funcional para los planes de las tres etapas clínicas; acuerdos, requisitos, pendientes y fuentes FHIR/OMS |
| [Reglas de trabajo](AGENTS.md) | Guía común para colaboradores y agentes |
| [Desarrollo y evidencia](docs/operations/development.md) | Corrección actual y registros de comprobaciones previas |
| [Soporte local de pruebas](test-support/README.md) | PostgreSQL y Authentik; OIDC, migraciones y transacciones con datos ficticios |
| [Arquitectura](docs/architecture.md) | Componentes, datos, dependencias y flujos propuestos |
| [Contratos](docs/contracts.md) | Propiedad, criterios de diseño y acuerdos por cerrar |
| [Contrato de diseño HTTP v1](docs/api-v1.md) | Rutas, operaciones, modelos públicos, permisos y recuperación de esta etapa |
| [Artefactos de contrato](contracts/README.md) | OpenAPI/JSON Schema generados desde código, origen y huellas |
| [Referencia para el escritorio](contracts/api-v1/nightingale-api.md) | Documento portable para nightingale: estado, decisiones, datos, endpoints y flujos, junto a los contratos |
| [Guía para Rust](docs/rust-api-guide.md) | Acceso, lotes, conflictos, SSE, cursores y recuperación; consumidor pendiente |
| [Esquema físico de diseño](docs/database-schema.md) | Única fuente del modelo; implementación parcial en migraciones y pruebas aisladas |
| [Calidad y pruebas](docs/quality.md) | Requisitos verificables y pruebas futuras |
| [Decisiones](docs/decisions.md) | Qué está confirmado, propuesto o pendiente |
| [Diseño de acceso](docs/access-design.md) | Acceso actual del personal; lectura pública y acceso limitado a citas del futuro Hub |
| [Autorización RBAC/ABAC](docs/authorization-rbac-abac.md) | Especificación aprobada e implementada para normalizar roles, atributos, relaciones, permisos y revocación |
| [Suscripciones](docs/account-subscriptions.md) | Especificación aprobada e implementada de planes, asientos, USD/BCV, reportes de pago y verificación manual |
| [Facturación de pacientes](docs/patient-billing.md) | Especificación aprobada e implementada de precios, cargos, capturas, revisión por asistentes, saldos y analítica |
| [Récipes y órdenes de diagnóstico](docs/clinical-documents.md) | Especificación aprobada e implementada de emisión profesional, impresión, firma manuscrita, PDF, historia y acceso del paciente (`CD-O01`/`CD-O02`/`CD-O12` diferidos antes de uso real) |
| [Especialidades clínicas](docs/specialty-clinical-domains.md) | Playbook de módulos clínicos por cuenta y especificación de Pediatría, Odontología y Odontopediatría (Fases 1–4 implementadas) |
| [Inventario de consultorio](docs/practice-inventory.md) | Especificación aprobada e implementada de insumos, caducidades FEFO, instrumental, Kardex y reposición (`D44`) |
| [Fuentes y revisión](docs/sources.md) | Referencias, diferencias y comprobaciones documentales |
| [Plan sucesor aprobado](tasks/P-20261024-01-desktop-shared-api/plan.md) | Tareas, dependencias y checkpoints de API para escritorio |
| [Revisión documental del Hub](tasks/P-20261114-01-patient-hub-docs/plan.md) | Alcance del encargo del 2026-11-14 y comprobaciones; sin implementar funciones |


## Entorno local de desarrollo

Sin Docker; todos los servicios quedan en loopback y las claves son ficticias públicas de prueba. Secuencia comprobada en Windows 11 con PowerShell; las variantes de Linux son los comandos equivalentes sobre la instalación local de cada herramienta (psql y pg_ctl suelen estar ya en el PATH del paquete del sistema; keytool viene con el JDK).

Requisitos: `uv`, Python 3.15, PostgreSQL 18 y Docker Compose (o una instancia local de **Authentik**). Para pruebas y desarrollo reproducible, [compose.yaml](compose.yaml) levanta `postgres` y `authentik-server` / `authentik-worker` con [test-support/oidc/authentik-blueprint.yaml](test-support/oidc/authentik-blueprint.yaml); consulta también [test-support/README.md](test-support/README.md).

### 1. Dependencias

```powershell
uv sync --locked
```

`uv run` usa `.venv` sin activarlo. `--locked` conserva las versiones de `uv.lock`.

### 2. Base de datos: elige una opción

**Opción A — clúster aislado del proyecto (Windows).** El script mantiene este perfil separado del servicio habitual de PostgreSQL en 5432; los datos permanecen al detenerlo:

```powershell
.\test-support\postgres.ps1 -Action Start -Mode Development
```

Queda en `127.0.0.1:55432`, usuario inicial `nightingale_fixture`. En Linux no hay equivalente del script: usa la opción B o crea tu propio clúster con `initdb`/`pg_ctl` de PostgreSQL 18.

**Opción B — servicio PostgreSQL propio ya abierto.** Usa tu servicio habitual (el de Windows en 5432, o el servicio del sistema en Linux) en vez del clúster aislado. No ejecutes `postgres.ps1` ni uses `.tmp`. Conéctate con un rol administrativo del servicio (en Windows, el superusuario del instalador; en Linux, normalmente `sudo -u postgres psql`) y ejecuta el mismo bloque de preparación del paso 3, adaptando nombres de base, puerto y claves a tu servicio. Ten en cuenta:

- Los roles son del clúster, no de la base. Si `already exists` aparece, reutilízalos; no borres nada.
- Las claves públicas de prueba solo sirven en loopback. En un servicio compartido elige claves propias.
- Refleja los cambios en las URIs de los pasos 4 y 5. El controlador es siempre `postgresql+asyncpg`.

### 3. Preparar roles y base (una vez)

Con la opción A (PowerShell):

```powershell
$env:PGPASSWORD = 'Fixture-postgres-only-2026!'
& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' `
    -X -w -h 127.0.0.1 -p 55432 `
    -U nightingale_fixture -d postgres
```

Con la opción B en Linux:

```bash
sudo -u postgres psql -X -d postgres
```

Dentro de psql, el mismo bloque (ajusta `-p 55432` a tu puerto en la opción B):

```sql
\set ON_ERROR_STOP on

CREATE ROLE nightingale_runtime NOLOGIN;

CREATE ROLE nightingale_migrator
    LOGIN PASSWORD 'Fixture-migrator-2026!';

CREATE ROLE nightingale_app
    LOGIN PASSWORD 'Fixture-app-2026!'
    IN ROLE nightingale_runtime;

CREATE DATABASE nightingale_local OWNER nightingale_migrator;

REVOKE ALL ON DATABASE nightingale_local FROM PUBLIC;
GRANT CONNECT ON DATABASE nightingale_local TO nightingale_runtime;

ALTER DATABASE nightingale_local
    SET search_path = nightingale, public;
```

La separación sigue el uso de roles y propietario de PostgreSQL: `nightingale_migrator` crea el esquema y las tablas; `nightingale_app` solo ejecuta. Sal con `\q`. En PowerShell, limpia la variable: `Remove-Item Env:PGPASSWORD`.

### 4. Migraciones

La API no migra al arrancar; repite este paso cuando el proyecto añada revisiones:

```powershell
$env:ALEMBIC_DATABASE_URI = 'postgresql+asyncpg://nightingale_migrator:Fixture-migrator-2026!@127.0.0.1:55432/nightingale_local'

uv run --locked alembic upgrade head
uv run --locked alembic current

Remove-Item Env:ALEMBIC_DATABASE_URI
```

En Linux usa `export ALEMBIC_DATABASE_URI='...'`. `alembic current` debe mostrar `20261216_02 (head)` con el código actual.

### 5. Configurar `.env`

`.env.example` documenta las variables. Añade o ajusta estas en tu `.env`, una línea por variable:

```dotenv
API_ENVIRONMENT=development
SQLALCHEMY_DATABASE_URI=postgresql+asyncpg://nightingale_app:Fixture-app-2026!@127.0.0.1:55432/nightingale_local
OIDC_ISSUER=https://localhost:19443/application/o/nightingale-test/
OIDC_JWKS_URI=https://localhost:19443/application/o/nightingale-test/jwks/
OIDC_TLS_CA_FILE=.tmp/authentik-certs/nightingale-fixture/fullchain.pem
OIDC_PUBLIC_CLIENT_ID=nightingale-desktop-test
OIDC_AUDIENCE=nightingale-api
OIDC_AUTHENTIK_BASE_URL=https://localhost:19443
OIDC_AUTHENTIK_FLOW_SLUG=default-authentication-flow
```

En la opción B, ajusta `SQLALCHEMY_DATABASE_URI` a tu host, puerto, base y claves. Genera la clave de firma de cursores y consérvala entre arranques:

```powershell
uv run --locked python -c "import secrets; print(secrets.token_hex(32))"
# API_SYNC_SIGNING_KEY=<resultado>
```

### 6. Authentik (proveedor externo de identidad y Flow Executor)

Si levantas únicamente PostgreSQL + Authentik desde Docker Compose mientras corres la API en tu máquina (`uvicorn`):

```bash
docker compose up -d --wait postgres authentik-server authentik-worker
mkdir -p .tmp/authentik-certs/nightingale-fixture
docker compose cp authentik-server:/certs/nightingale-fixture/fullchain.pem .tmp/authentik-certs/nightingale-fixture/fullchain.pem
```

> Usa `https://localhost:19443` desde el host (el proxy TLS de Authentik envía el certificado configurado cuando recibe SNI `localhost`); dentro de `compose.yaml`, `api` se conecta por red interna a `https://authentik-server:9443`.

### 7. API

En otra terminal, desde la raíz:

```powershell
uv run --locked uvicorn src.application:app `
    --host 127.0.0.1 `
    --port 8000 `
    --reload
```

`--reload` reinicia la API al cambiar el código. Deja la terminal abierta.

### 8. Comprobar el arranque

| Enlace | Qué debes ver |
|---|---|
| http://127.0.0.1:8000/ | Mensaje de bienvenida |
| http://127.0.0.1:8000/health/live | `"status": "alive"` |
| http://127.0.0.1:8000/health/ready | `"status": "ready"` |
| http://127.0.0.1:8000/docs | Lista de rutas |
| http://127.0.0.1:8000/v1/auth/config | Configuración pública de Authentik / login nativo |

En `ready`, el código actual también comprueba el canal de avisos de PostgreSQL; puede tardar unos segundos en quedar listo.

### 9. Cuenta de desarrollador y datos de prueba

El blueprint fixture en [test-support/oidc/authentik-blueprint.yaml](test-support/oidc/authentik-blueprint.yaml) aprovisiona cuatro usuarios ficticios, todos con la clave `Fixture-only-2026!`:

| Usuario | Uso |
|---|---|
| `fixture-owner` | Propietario de la consulta de prueba |
| `fixture-assistant` | Miembro de equipo con permisos limitados |
| `fixture-outsider` | Sin pertenencia; sirve para probar rechazos |
| `fixture-operator` | Operador de suscripciones (`D23`/`D45`, aislado de cuentas) |

No son cuentas de administración automática de la plataforma, y tener un usuario en Authentik no concede acceso a una cuenta de la API. No hay seeders automáticos que poblen pacientes al arrancar: los probes de `test-support/` crean bases temporales y las eliminan al terminar. Para datos persistentes, el flujo es:

1. Crear la consulta con [scripts/create_practice.py](scripts/create_practice.py), usando el `uid` (`sub_mode: hashed_user_id`) asignado por Authentik al usuario.
2. Iniciar sesión nativa desde el escritorio (`POST /v1/auth/login` + `/v1/auth/login/mfa` si hay TOTP) o canjear un access token OIDC `RS256` (`POST /v1/auth/device-tokens`) para registrar el dispositivo y recibir el token opaco `ngt_...`.
3. Crear los pacientes mediante las operaciones de la API.

El alta administrativa detallada y su JSON de entrada están en [test-support/README.md](test-support/README.md).

### 10. Detener los servicios

Pulsa Ctrl+C en la terminal de la API y detén Authentik/PostgreSQL (`docker compose stop` o `.\test-support\postgres.ps1 -Action Stop -Mode Development` si usaste el clúster local).

En los próximos arranques, la base, los roles, el blueprint y el `.env` quedan guardados.

## Entorno local con Docker Compose

Alternativa contenerizada completa para desarrollo y pruebas locales sobre loopback (`127.0.0.1`), usando [compose.yaml](compose.yaml) y el script de inicialización [docker/postgres/init.sql](docker/postgres/init.sql) con credenciales ficticias públicas. No usar esta configuración en producción.

```bash
docker compose up -d --build --wait
```

Servicios y puertos expuestos solo en `127.0.0.1`:

| Servicio | Puerto local | Descripción |
|---|---|---|
| `api` | `http://127.0.0.1:8000` | API FastAPI con `--reload` sobre `./src` y usuario runtime `nightingale_app` |
| `postgres` | `127.0.0.1:55432` | PostgreSQL 18 Alpine con roles separados (`nightingale_migrator`, `nightingale_app`) y base `authentik` aislada |
| `authentik-server` | `http://127.0.0.1:19000`, `https://127.0.0.1:19443` | Authentik `2026.11.0` servidor HTTP/HTTPS y Flow Executor API |
| `authentik-worker` | interno | Worker de Authentik que aplica [test-support/oidc/authentik-blueprint.yaml](test-support/oidc/authentik-blueprint.yaml) (`RS256`, `hashed_user_id`) |

Cómo operan los servicios auxiliares:

- **Migraciones (`migrate`)**: ejecuta `alembic upgrade head` una vez al arrancar usando `nightingale_migrator` antes de levantar la API; la API nunca recibe credenciales de migración.
- **Certificado TLS (`authentik-certs`)**: genera una sola vez un certificado autofirmado (`/certs/nightingale-fixture/fullchain.pem` y `privkey.pem`) con SAN para `authentik-server`, `localhost` y `127.0.0.1`, montado en solo lectura por Authentik y `api`.

Para validar TLS desde el host contra `https://localhost:19443`, exporta el certificado público al directorio temporal ignorado por Git:

```bash
mkdir -p .tmp/authentik-certs/nightingale-fixture
docker compose cp authentik-server:/certs/nightingale-fixture/fullchain.pem .tmp/authentik-certs/nightingale-fixture/fullchain.pem
```

Comandos habituales de inspección y limpieza:

```bash
docker compose run --rm migrate alembic current
docker compose down        # Detiene los contenedores conservando los volúmenes
docker compose down -v     # Detiene y elimina bases de datos, certificados y adjuntos locales
```

## Soporte para CodeGraph

Este repositorio está preparado para indexarse con **CodeGraph** mediante `.codegraph/.gitignore`, manteniendo fuera del control de versiones la base de datos local y los archivos del daemon (`.codegraph/codegraph.db*`, `daemon.*`).

- **Consulta por CLI**: `codegraph explore "<símbolos o pregunta>"`
- **Agentes/MCP**: cuando `.codegraph/` está presente, los agentes pueden usar `codegraph_explore` para localizar símbolos, definiciones y rutas de llamada antes de leer archivos completos.
