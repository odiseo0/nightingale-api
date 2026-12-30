# Especificación técnica: Almacenamiento privado de objetos con Garage v2 (`garage_storage`)

**Versión:** 0.1  
**Fecha:** 2026-12-18  
**Estado:** Implementación incremental avanzada el 2026-12-30 (`T03`, `T04`, `T05`, `T06`, `T07`, `T08` y decisiones `ST-O01`, `ST-O02`, `ST-O04` en [P-20261218-03-garage-object-storage-api](../tasks/P-20261218-03-garage-object-storage-api/plan.md)). Infraestructura (`T02`, Compose/Terraform) diferida a provisión manual; `ST-O03`, el probe en vivo (`T09`) y el cierre final (`T10`) siguen pendientes.
**Ámbito:** `nightingale-api` únicamente. El repositorio de escritorio (`nightingale`) tiene **cero acoplamiento directo** con almacenamiento de objetos: toda carga y descarga binaria pasa por endpoints autenticados de `nightingale-api`.  
**Documentos relacionados:** [arquitectura de API](architecture.md), [decisiones](decisions.md), [resultados diagnósticos](patient-clinical-record.md), [suscripciones](account-subscriptions.md), [facturación](patient-billing.md) y [documentos clínicos](clinical-documents.md).

---

## 1. Propósito y diagnóstico de la implementación actual

Nightingale almacena objetos privados fuera de PostgreSQL en **6 tablas vivas** repartidas entre **5 componentes** (incluido `ai_credits` incorporado después en `P-20261227-02`):
1. **`diagnostic_results`** → tabla `nightingale.report_attachments`: adjuntos de informes y estudios diagnósticos ([report_cases.py](../src/api/diagnostic_results/application/report_cases.py)). *(Nota: `nightingale.report_attachment_histories` es una tabla de historia **inmutable append-only** que jamás debe mutarse durante migraciones de almacenamiento.)*
2. **`subscriptions`** → tabla `nightingale.payment_report_evidence`: capturas de pago declaradas por cuentas ([evidence_cases.py](../src/api/subscriptions/application/evidence_cases.py) y descarga para revisión de operador en [review_cases.py](../src/api/subscriptions/application/review_cases.py)).
3. **`billing`** → tablas `nightingale.patient_payment_evidence` y `nightingale.payment_receipts`: capturas de pago de pacientes y comprobantes PDF no fiscales ([evidence_cases.py](../src/api/billing/application/evidence_cases.py), [receipt_cases.py](../src/api/billing/application/receipt_cases.py)).
4. **`clinical_documents`** → tabla `nightingale.clinical_document_artifacts`: artefactos PDF Carta de récipes (`REC`), órdenes (`ORD`) y consentimientos (`CON`) ([artifact_cases.py](../src/api/clinical_documents/application/artifact_cases.py) y descarga limitada del paciente en [patient_cases.py](../src/api/clinical_documents/application/patient_cases.py)).
5. **`ai_credits`** → tabla `nightingale.ai_credit_topup_evidences`: capturas de recarga prepagada de créditos de IA ([topup_cases.py](../src/api/ai_credits/application/topup_cases.py) y [operator_cases.py](../src/api/ai_credits/application/operator_cases.py)).

Los 5 componentes distinguen `StorageNotFoundError` de `StorageError` (`503 STORAGE_UNAVAILABLE`). Dado que el proyecto **no utilizará Amazon S3**, se adopta **Garage** (almacenamiento de objetos self-hosted compatible con S3 v4, ligero y reproducible en un nodo o clúster).

### 1.1 Defectos verificados en `report_storage.py` + `aioaws`

La inspección de [src/core/services/report_storage.py](../src/core/services/report_storage.py) y de la dependencia actual `aioaws` (`aioaws @ git+https://github.com/odiseo0/aioaws@main` en `pyproject.toml`) identificó **cinco incompatibilidades concretas** que impiden operar contra Garage sin reemplazar el cliente:

1. **Subida por formulario HTML (`POST Object`) y símbolos no importados:** `aioaws.s3.S3Client.upload` construye una política multipart `POST` orientada a formularios de navegador en lugar de un `PutObject` (`PUT`) estándar, y utiliza anotaciones no importadas (`Union`, `Optional`, `Dict`, `Any`) en `aioaws/s3.py`.
2. **Esquema `https` fijo:** `aioaws.core.AwsClient` fija `self.schema = 'https'`, impidiendo conectarse por red privada interna (`http://garage:3900`) dentro de Docker Compose.
3. **URL virtual-hosted incompatible con path-style:** `aioaws` no inserta `/{bucket}/` en la ruta cuando usa `aws_host`, rompiendo el enrutamiento path-style `{endpoint}/{bucket}/{key}` contra endpoints locales o por IP/servicio.
4. **Firma SigV4 sin puerto en cabecera `Host`:** `aioaws` firma `'host': url.host` omitiendo puertos no estándar (como `:3900`), provocando `SignatureDoesNotMatch` ante Garage.
5. **Manejo incompleto de errores y ciclo HTTP:** `report_storage.fetch()` convierte cualquier excepción S3 en `StorageError` genérico en lugar de distinguir HTTP `404`/`NoSuchKey` como `StorageNotFoundError`, carece de `delete()` / `head()` / `check_ready()` y crea un `AsyncClient` nuevo por petición.

---

## 2. Decisiones base (`ST-D01`–`ST-D08`)

| ID | Decisión propuesta (`D47`) | Consecuencia |
|---|---|---|
| `ST-D01` | **Garage v2 self-hosted (`dxflrs/garage:v2.x` con versión fijada):** reemplaza a Amazon S3 como único almacén remoto privado de objetos. | Cero dependencia de AWS S3, IAM o proveedores externos; mismo binario ligero para desarrollo local (1 nodo) y producción. |
| `ST-D02` | **Cliente nativo SigV4 path-style sobre `httpx==0.28.1` + stdlib:** implementado en `src/core/services/garage_storage.py`, retirando `aioaws` y `httpx2` de `pyproject.toml`. | Cero dependencias nuevas, control total sobre esquema `http`/`https`, puertos no estándar (`:3900`), pool HTTP compartido y mapeo exacto de errores. |
| `ST-D03` | **Integridad criptográfica de extremo a extremo:** cada `PutObject` envía el digest real `x-amz-content-sha256` del contenido (verificado por Garage al recibir), manteniendo la validación previa en `private_evidence.py` y `validate_attachment_bytes()`. | Garantiza integridad desde el origen hasta el almacenamiento en disco de Garage. |
| `ST-D04` | **Distinción estricta de errores:** HTTP `404` / código XML `NoSuchKey` devuelve `StorageNotFoundError`; fallos de red, timeout, `403` o `5xx` devuelven `StorageError` sin filtrar secretos ni URLs internas. | Permite a consumidores como `diagnostic_results` diferenciar bytes ausentes (`404`/`ARTIFACT_STORAGE_MISSING`) de indisponibilidad de infraestructura (`503`). |
| `ST-D05` | **Esquema de clave `garage://{bucket}/{account_id}/{object_id}`:** sin substring `"http"`, con lectura retrocompatible de claves previas `s3://` (resueltas contra Garage) y modo `local` restringido exclusivamente a desarrollo y pruebas unitarias (bloqueado si `API_ENVIRONMENT == "production"`). | Preserva compatibilidad con pruebas existentes (`test_billing_evidence.py`) y datos históricos sin migraciones destructivas en PostgreSQL. |
| `ST-D06` | **Bootstrap local seguro vía Garage Admin API v2 (`3903`):** `scripts/bootstrap_garage.py` configura layout, llave y bucket por red privada usando `GARAGE_ADMIN_TOKEN`, **sin montar jamás `/var/run/docker.sock`**. | Mantiene el entorno Docker Compose seguro y reproducible desde el primer arranque. |
| `ST-D07` | **Operación fuera de `transaction(db)` y retención inmutable (`D24`, `D28`, `D30`):** los bytes nunca entran en PostgreSQL ni `ChangeLog`; `delete()` queda restringido a compensación ante fallo antes de commit o purga administrativa trazada. | Conserva intactas las garantías de retención contable, clínica y documental mientras exista la cuenta. |
| `ST-D08` | **Migración controlada de archivos locales previos:** script administrativo independiente (`scripts/migrate_local_to_garage.py`) con `MAINTENANCE_DATABASE_URI` explícita y verificación SHA-256 sobre las **6 tablas vivas** (`nightingale.report_attachments`, `nightingale.payment_report_evidence`, `nightingale.patient_payment_evidence`, `nightingale.payment_receipts`, `nightingale.clinical_document_artifacts`, `nightingale.ai_credit_topup_evidences`), **prohibido** mutar `report_attachment_histories`. | Evita mezcla automática en el arranque del servidor y preserva trazabilidad e inmutabilidad histórica. |

---

## 3. Arquitectura técnica con Garage v2

### 3.1 Entorno Docker Compose y `docker/garage/garage.toml`

- **Servicio `garage` (`compose.yaml`):**
  - Imagen fijada `dxflrs/garage:v2.x` (versión exacta cerrada en `ST-O01`; nunca `latest`).
  - Puertos expuestos únicamente en loopback para inspección/herramientas locales: `127.0.0.1:3900:3900` (S3 API) y `127.0.0.1:3903:3903` (Admin API v2).
  - Volúmenes persistentes separados para metadatos (`/var/lib/garage/meta`) y bloques (`/var/lib/garage/data`).
  - Healthcheck nativo: `["CMD", "/garage", "-c", "/etc/garage.toml", "status"]`.
- **Configuración `docker/garage/garage.toml` (desarrollo single-node vs producción):**
  - **Sintaxis y cero secretos en TOML:** `rpc_bind_addr = "[::]:3901"` es una clave de **nivel superior** en `garage.toml` (no bajo una sección `[rpc]`), y el archivo `docker/garage/garage.toml` no contiene secretos en claro: `GARAGE_RPC_SECRET` y `GARAGE_ADMIN_TOKEN` se inyectan exclusivamente por variables de entorno en `compose.yaml`.
  - **Local/CI:** `replication_factor = 1`, `db_engine = "sqlite"`, `[s3_api]` con `api_bind_addr = "[::]:3900"`, `s3_region = "garage"` y `root_domain = ".s3.garage.localhost"`, `[admin]` con `api_bind_addr = "[::]:3903"`.
  - **Producción:** si el despliegue escala a múltiples nodos (`replication_factor >= 2`), la documentación oficial recomienda `db_engine = "lmdb"` acompañado de `metadata_auto_snapshot_interval = "6h"` (o snapshots de sistema de archivos) y terminación TLS en reverse proxy o red privada verificada con `STORAGE_TLS_CA_FILE`.
- **Bootstrap idempotente (`garage-init` → `scripts/bootstrap_garage.py`):**
  - Espera a `garage` saludable y consulta Admin API v2 (`Authorization: Bearer <GARAGE_ADMIN_TOKEN>` en puerto `3903`):
    1. `GET /v2/GetClusterStatus` → si el nodo no tiene rol en el layout, llama `POST /v2/UpdateClusterLayout` y `POST /v2/ApplyClusterLayout`.
    2. `POST /v2/ImportKey` (o búsqueda idempotente) para registrar la pareja (`STORAGE_KEY`, `STORAGE_SECRET`) de desarrollo.
    3. `POST /v2/CreateBucket` y `POST /v2/AllowBucketKey` (`read: true`, `write: true`, `owner: false`) para el bucket privado.

### 3.2 Cliente nativo SigV4 path-style (`src/core/services/garage_storage.py`)

Implementado directamente sobre `httpx.AsyncClient` (reutilizando `httpx==0.28.1` ya fijado en `pyproject.toml`):

- **Operaciones soportadas:**
  - `put_object(bucket, key, content, content_type)`: `PUT {endpoint}/{bucket}/{key}` con firma AWS SigV4 y `x-amz-content-sha256` igual al SHA-256 real de `content`.
  - `get_object(bucket, key)`: `GET {endpoint}/{bucket}/{key}` con `x-amz-content-sha256` de payload vacío (`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`); `404` / XML `<Code>NoSuchKey</Code>` lanza `StorageNotFoundError`.
  - `head_object(bucket, key)`: `HEAD {endpoint}/{bucket}/{key}` para comprobaciones sin transferir bytes.
  - `delete_object(bucket, key)`: `DELETE {endpoint}/{bucket}/{key}` para compensación o purga autorizada.
  - `check_ready(bucket)`: `HEAD {endpoint}/{bucket}` para sondas operativas/readiness.
- **Canonicidad SigV4:** incluye el encabezado `host` con puerto explícito cuando difiere de `80`/`443` (p. ej. `garage:3900` o `127.0.0.1:3900`), codificación RFC 3986 de la ruta `/{bucket}/{key}` y timeout configurable.
- **Ciclo de vida:** `src/application.py` inicializa y cierra el pool `httpx.AsyncClient` de almacenamiento en `listener_lifespan` junto a `ValkeyCache`, manteniendo compatibilidad con pruebas ASGI sin lifespan mediante cliente efímero de respaldo controlado.

### 3.3 Configuración (`src/settings/storage_settings.py`) y contratos

Variables previstas en `StorageSettings` (conservando `STORAGE_ROOT` **mutable** en runtime — sin `frozen=True` — y `STORAGE_BACKEND = "local"` por defecto en desarrollo/pruebas para que las pruebas existentes como `test_billing_evidence.py` o `test_clinical_documents_http.py` que parchean `storage_settings.STORAGE_ROOT` sigan funcionando intactas):
- `STORAGE_BACKEND`: `"local" | "garage"` (por defecto `"local"` en desarrollo/test; en `API_ENVIRONMENT == "production"`, `"local"` queda rechazado al validar configuración).
- `STORAGE_ENDPOINT`: URL base sin ruta final (ej. `http://garage:3900` en Compose o `https://storage.internal:3900` en producción). Fuera de loopback/red interna o en producción exige `https://`.
- `STORAGE_BUCKET`: nombre de bucket privado (ej. `nightingale-private`).
- `STORAGE_REGION`: región configurada en `garage.toml` (por defecto `"garage"`).
- `STORAGE_KEY` / `STORAGE_SECRET`: credenciales `SecretStr` (`repr=False`) sin imprimirse en logs ni trazas.
- `STORAGE_TLS_CA_FILE`: ruta opcional a CA privada (siguiendo el mismo patrón de `OIDC_TLS_CA_FILE`).
- `STORAGE_TIMEOUT_SECONDS`: tiempo límite HTTP (ej. `10.0`).
- `STORAGE_ALLOW_INSECURE_HTTP`: bandera booleana (`false` por defecto) que permite `http://` hacia hosts privados no-loopback únicamente en entornos distintos de `production` (rechazada al validar si `API_ENVIRONMENT == "production"`).
- `STORAGE_ROOT`: directorio local de respaldo exclusivo para desarrollo/tests (`.tmp/attachments`), mutable en pruebas.

*(Nota de contratos: retirar `aioaws`/`httpx2` de `pyproject.toml`/`uv.lock` y modificar `src/core/services/report_storage.py` actualiza la huella `sourceSha256` en `contracts/api-v1/` sin cambiar ninguna ruta ni esquema HTTP; por ello, el cierre del plan vuelve a exportar y validar `scripts/export_contracts.py --check`.)*

---

## 4. Pendientes operativos (`ST-O01`–`ST-O04`) a cerrar en `T01` / `C01`

| ID | Decisión pendiente | Opciones / alcance a definir |
|---|---|---|
| `ST-O01` | **Tag exacto de imagen `dxflrs/garage`** | **Cerrada (2026-12-30):** imagen de referencia fijada `dxflrs/garage:v2.6.0` (verificada en Docker Hub) para documentación y futuro Compose/Terraform manual. |
| `ST-O02` | **Estrategia de buckets** | **Cerrada (2026-12-30):** único bucket privado `nightingale-private` con prefijos `{account_id}/{object_id}`. |
| `ST-O03` | **Motor de metadatos y respaldo en producción** | **Pendiente:** confirmar si el primer despliegue productivo será single-node (`sqlite` + backup periódico de volumen) o clúster (`lmdb` + `metadata_auto_snapshot_interval` + TLS vía `STORAGE_TLS_CA_FILE`). |
| `ST-O04` | **Política de `GET /health/ready` frente a Garage** | **Cerrada (2026-12-30):** sin degradar `GET /health/ready` a `503` si Garage cae temporalmente; se expone como sonda separada `GarageStorageClient.check_ready()` para no bloquear agenda/sync. |

---

## 5. Referencias oficiales

- **Garage HQ — Documentación oficial:** https://garagehq.deuxfleurs.fr/
- **Garage — Referencia de compatibilidad S3 (SigV4, Path-style, PutObject/GetObject/HeadObject/DeleteObject):** https://garagehq.deuxfleurs.fr/documentation/reference-manual/s3-compatibility/
- **Garage — Referencia de configuración (`garage.toml`, `sqlite` vs `lmdb`, `[s3_api]`, `[admin]`):** https://garagehq.deuxfleurs.fr/documentation/reference-manual/configuration/
- **Garage — Administration API v2 (OpenAPI/Redoc):** https://garagehq.deuxfleurs.fr/api/garage-admin-v2.html
