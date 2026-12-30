# Task List: P-20261218-03-garage-object-storage-api

**Plan:** [plan.md](plan.md)  
**Updated:** 2026-12-30

---

## T01: Cerrar decisiones operativas `ST-O01`–`ST-O04` y consolidar `D47`

**Status:** Todo

**Description:** Resolver expresamente con el usuario las cuatro decisiones operativas pendientes (`ST-O01` tag exacto `dxflrs/garage:v2.x`, `ST-O02` bucket único vs por dominio, `ST-O03` motor `sqlite` vs `lmdb` y respaldos en producción, `ST-O04` política de `/health/ready`) y consolidarlas en `docs/object-storage.md` y `docs/decisions.md` (`D47`).

- **Componente propietario:** Documentación transversal (`core/services`, `settings`, infraestructura).
- **Contratos/datos afectados:** Solo documentación normativa (`docs/object-storage.md`, `docs/decisions.md`); cero cambios en `docs/api-v1.md`.
- **Límite de transacción / efecto en sync y consumidores:** N/A (documental; sin cambios de código ni contrato exportado).

**Acceptance criteria:**
- [ ] Las cuatro decisiones `ST-O01`–`ST-O04` quedan cerradas con aprobación expresa del usuario sin valores supuestos.
- [ ] `docs/object-storage.md` y `docs/decisions.md` (`D47`) reflejan exactamente la versión, estrategia de buckets y política de readiness acordadas.
- [ ] Cero modificaciones en código, `compose.yaml`, `pyproject.toml` ni `docs/api-v1.md`.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Build or broader check: `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Revisión conjunta de `docs/object-storage.md` y `D47` con el usuario antes de pasar a `T02`–`T03`.

**Dependencies:** None

**Files likely touched:**
- `docs/object-storage.md`
- `docs/decisions.md`

**Estimated scope:** S

---

## T02: Configurar Garage v2 en `compose.yaml` y bootstrap seguro por Admin API v2

**Status:** Blocked

> **Nota (2026-12-30):** Diferida a infraestructura manual / Compose / Terraform por instrucción del usuario. No se modificó `compose.yaml` ni se crearon `docker/garage/garage.toml` ni `scripts/bootstrap_garage.py`. Imagen de referencia fijada `dxflrs/garage:v2.6.0` (`ST-O01`), bucket único privado `nightingale-private` (`ST-O02`) y variables documentadas en `.env.example`.

**Description:** Crear `docker/garage/garage.toml` (con `rpc_bind_addr` en nivel superior y cero secretos en claro), añadir el script idempotente `scripts/bootstrap_garage.py` (usando Garage Admin API v2 en puerto `3903` con `GARAGE_ADMIN_TOKEN`, sin montar jamás `/var/run/docker.sock`), añadir los servicios `garage` y `garage-init` en `compose.yaml` (`GARAGE_RPC_SECRET` / `GARAGE_ADMIN_TOKEN` por entorno) y documentar las variables `STORAGE_*` en `.env.example` y `docs/operations/development.md`.

- **Componente propietario:** Infraestructura local de desarrollo y pruebas (`compose.yaml`, `docker/garage/`, `scripts/`).
- **Contratos/datos afectados:** Variables locales `STORAGE_*`, `GARAGE_RPC_SECRET` y `GARAGE_ADMIN_TOKEN`; cero impacto en `api-v1`.
- **Límite de transacción / efecto en sync y consumidores:** N/A (infraestructura local; `src/application.py` aún no importa el cliente nuevo).

**Acceptance criteria:**
- [ ] `garage` levanta saludable (`["CMD", "/garage", "-c", "/etc/garage.toml", "status"]`) exponiendo puertos solo en `127.0.0.1` (`3900` y `3903`), sin secretos en `garage.toml`.
- [ ] `scripts/bootstrap_garage.py` aprovisiona layout, llave y bucket de forma idempotente vía Admin API v2 sin requerir `docker.sock`.
- [ ] `.env.example` y `docs/operations/development.md` documentan la configuración local y las notas de producción (`sqlite` vs `lmdb`).

**Verification:**
- [ ] Focused tests: `docker compose config --quiet` y `docker compose up -d garage garage-init` (verificando exit `0` de `garage-init`)
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Confirmar con HTTP contra `http://127.0.0.1:3903/v2/GetClusterHealth` que el nodo único tiene quórum saludable.

**Dependencies:** `T01`, `P-20261218-01-authentik-native-login-api/C01`

**Files likely touched:**
- `docker/garage/garage.toml` *(nuevo)*
- `scripts/bootstrap_garage.py` *(nuevo)*
- `compose.yaml`
- `.env.example`
- `docs/operations/development.md`

**Estimated scope:** M

---

## T03: Ampliar `src/settings/storage_settings.py` conservando mutabilidad para pruebas

**Status:** Done

> **Evidencia (2026-12-30):** Ampliado `StorageSettings` en `src/settings/storage_settings.py` conservando mutabilidad y `STORAGE_BACKEND="local"` por defecto en dev/test, `STORAGE_REGION="garage"`, `SecretStr` con helpers `get_access_key()`/`get_secret_key()` (leídos también por `src/core/services/report_storage.py`), rechazo de `local`/`http` en producción y validación de caracteres de control previos a `.strip()`. `tests/test_storage_settings.py` (`4/4`), `test_*structure*.py` (`115/115`) y regresiones (`test_audit_fixes`, `test_report_attachments_multipart`, `test_billing_evidence`, `test_clinical_documents_http`: `40 passed, 1 skipped` PG) en verde.

**Description:** Actualizar `StorageSettings` en `src/settings/storage_settings.py` para soportar `STORAGE_BACKEND` (`"local" | "garage"`, por defecto `"local"` en dev/test), `STORAGE_REGION` por defecto `"garage"`, `STORAGE_KEY`/`STORAGE_SECRET` protegidos (`SecretStr`), `STORAGE_TLS_CA_FILE`, `STORAGE_TIMEOUT_SECONDS`, rechazo explícito de `local` cuando `API_ENVIRONMENT == "production"`, y verificación de HTTPS fuera de loopback/red interna, conservando `STORAGE_ROOT` mutable en runtime para tests existentes, más `tests/test_storage_settings.py`.

- **Componente propietario:** `src/settings/storage_settings.py`.
- **Contratos/datos afectados:** Configuración por entorno `STORAGE_*`; mantiene compatibilidad en pruebas existentes que parchean `STORAGE_ROOT`.
- **Límite de transacción / efecto en sync y consumidores:** N/A (solo carga/validación de configuración).

**Acceptance criteria:**
- [x] `API_ENVIRONMENT=production` con `STORAGE_BACKEND=local` o sin `STORAGE_ENDPOINT`/`STORAGE_BUCKET`/`STORAGE_KEY`/`STORAGE_SECRET` falla al validar.
- [x] `STORAGE_KEY` y `STORAGE_SECRET` no aparecen en claro en `repr()` ni errores de validación.
- [x] Las pruebas existentes que modifican `storage_settings.STORAGE_ROOT` en runtime siguen pasando sin cambios.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_storage_settings.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Verificar que la app arranca en desarrollo tanto con `STORAGE_BACKEND=local` como con `STORAGE_BACKEND=garage`. *(Arranque contra Garage real diferido hasta provisión manual en `T02`.)*

**Dependencies:** `T01`

**Files likely touched:**
- `src/settings/storage_settings.py`
- `tests/test_storage_settings.py` *(nuevo)*

**Estimated scope:** S

---

## C01: Revisión de `D47`, Garage local saludable y configuración validada
- [ ] `ST-O01`–`ST-O04` cerrados expresamente sin valores supuestos
- [ ] `garage` + `garage-init` levantan saludables en `compose.yaml` y crean bucket/llave vía Admin API v2 sin `docker.sock`
- [ ] `tests/test_storage_settings.py` pasa en verde; revisión y aceptación del usuario completada

---

## T04: Implementar cliente nativo SigV4 path-style `src/core/services/garage_storage.py`

**Status:** Done

> **Evidencia (2026-12-30):** Implementado `GarageStorageClient` y `sign_sigv4_headers` en `src/core/services/garage_storage.py` (AWS SigV4 path-style con puerto no estándar en `Host`, `x-amz-content-sha256` real en `PUT`, `404`/`NoSuchKey` → `StorageNotFoundError`, `check_ready()` separado per `ST-O04`, y `close_transports()` cableado en `src/application.py`). `tests/test_garage_storage.py` (`3/3`), `test_*structure*.py` (`115/115`) y `scripts/export_contracts.py --check` (`243 paths, 509 HTTP schemas, 193 batch actions`) en verde.

**Description:** Implementar en `src/core/services/garage_storage.py` el cliente asíncrono puro sobre `httpx.AsyncClient` con firma AWS SigV4 path-style (`PutObject` con `x-amz-content-sha256` real, `GetObject` mapeando `404`/`NoSuchKey` a `StorageNotFoundError`, `HeadObject`, `DeleteObject`, `check_ready`), soporte correcto para esquemas `http`/`https`, `STORAGE_TLS_CA_FILE` y puertos no estándar (`:3900`) en cabecera `Host`, más pruebas unitarias con `httpx.MockTransport`.

- **Componente propietario:** `src/core/services/garage_storage.py` (sin importar `src/api/`).
- **Contratos/datos afectados:** Ninguno público; define operaciones de bajo nivel contra Garage S3 API.
- **Límite de transacción / efecto en sync y consumidores:** Solo I/O HTTP externo; jamás se invoca dentro de `transaction(db)` cuando se conecte en `T05`.

**Acceptance criteria:**
- [x] Firma SigV4 incluye `host` con puerto explícito cuando difiere de `80`/`443` y `x-amz-content-sha256` real en `PUT`.
- [x] HTTP `404` / XML `NoSuchKey` lanza `StorageNotFoundError`; timeouts, `403` y `5xx` lanzan `StorageError` sin filtrar secretos ni URLs con credenciales.
- [x] `tests/test_garage_storage.py` verifica `PUT`, `GET`, `HEAD`, `DELETE`, `check_ready` y vectores de firma SigV4.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_garage_storage.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: Inspeccionar encabezados canónicos generados en prueba unitaria confirmando formato `host:port` y digest SHA-256.

**Dependencies:** `C01`

**Files likely touched:**
- `src/core/services/garage_storage.py` *(nuevo)*
- `tests/test_garage_storage.py` *(nuevo)*

**Estimated scope:** M

---

## T05: Refactorizar `report_storage.py`, conectar lifecycle en `application.py` y retirar `aioaws`

**Status:** Done

> **Evidencia (2026-12-30):** `StorageError`/`StorageNotFoundError` movidas a `src/core/services/garage_storage.py` y re-exportadas desde `src/core/services/report_storage.py`; `report_storage.py` delega claves `garage://` y legado `s3://` a `GarageStorageClient` (`check_ready()` añadido; `local` bloqueado en `production`). Retirado `aioaws` (y su transitiva `aiofiles`) de `pyproject.toml`/`uv.lock`/`src/`; `httpx2` ya no está en `pyproject.toml` ni `src/` (solo persiste en `uv.lock` como extra transitivo de `fastapi[standard]`). Verificado con `tests/test_report_storage.py` + suite nueva (`35/35`), `test_*structure*.py` (`120/120`), regresiones (`64/64`) y `export_contracts.py --check`.

**Description:** Actualizar `src/core/services/report_storage.py` para delegar en `garage_storage.py` cuando `STORAGE_BACKEND == "garage"`, generando claves `garage://{bucket}/{account_id}/{object_id}`, conservando lectura retrocompatible `s3://` y modo `local` solo en dev/tests, añadiendo `delete()` y `check_ready()`; conectar inicialización/cierre del cliente en `src/application.py`; y retirar `aioaws` (y `httpx2`) de `pyproject.toml` y `uv.lock`, más `tests/test_report_storage.py`.

- **Componente propietario:** `src/core/services/report_storage.py`, `src/application.py` y manifiesto de dependencias.
- **Contratos/datos afectados:** Clave persistida `garage://{bucket}/...` (sin `"http"`); lectura compatible con claves `s3://` y rutas locales previas.
- **Límite de transacción / efecto en sync y consumidores:** Mantiene firmas públicas `save()`, `fetch()`, `decode_and_verify()` y añade `delete()`/`check_ready()`.

**Acceptance criteria:**
- [x] `aioaws` (y `aiofiles`) retirados de `pyproject.toml`, `uv.lock` y `src/`. *(`httpx2` ya no está en `pyproject.toml` ni `src/`; solo permanece en `uv.lock` como extra transitivo de `fastapi[standard]`.)*
- [x] `report_storage.save()` devuelve `garage://{bucket}/{account_id}/{object_id}` en modo `garage`, y `fetch()` lee tanto `garage://` como `s3://` antiguos.
- [x] `tests/test_report_storage.py` y `tests/test_audit_fixes.py` pasan en verde.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_report_storage.py tests/test_audit_fixes.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: Comprobar `uv lock --check` (o `uv sync --locked`) sin `aioaws` en `pyproject.toml`/`uv.lock`/`src/`.

**Dependencies:** `T03`, `T04`

**Files likely touched:**
- `src/core/services/report_storage.py`
- `src/application.py`
- `pyproject.toml`
- `uv.lock`
- `tests/test_report_storage.py` *(nuevo)*

**Estimated scope:** M

---

## T06: Alinear manejo de errores en consumidores `subscriptions` y `billing` (4 archivos)

**Status:** Done

> **Evidencia (2026-12-30):** Añadido `EvidenceStorageUnavailable` (`503 STORAGE_UNAVAILABLE`) en `subscriptions` (`evidence_cases.py`, `report_cases.py`, `review_cases.py`, `reports_api.py`, `reviews_api.py`) distinguiendo `StorageNotFoundError` → `EvidenceNotFound` (`404`) de `StorageError` → `503`. `billing` (`evidence_cases.py`, `receipt_cases.py`) ya distinguía ambos errores. Verificado con `tests/test_storage_consumers_errors.py`, `test_billing_evidence.py`, `test_billing_receipts.py` y `test_subscription_evidence.py`.

**Description:** Revisar y alinear la distinción explícita entre `StorageNotFoundError` (archivo ausente) y `StorageError` (indisponibilidad/timeout de Garage sin filtrar secretos ni endpoints) en los cuatro archivos consumidores de `subscriptions` (`evidence_cases.py`, `review_cases.py`) y `billing` (`evidence_cases.py`, `receipt_cases.py`), junto con pruebas en `tests/test_billing_evidence.py`.

- **Componente propietario:** `subscriptions` y `billing` (consumidores de `report_storage`).
- **Contratos/datos afectados:** Ninguno nuevo; asegura manejo diferenciado ante indisponibilidad de Garage vs objeto faltante.
- **Límite de transacción / efecto en sync y consumidores:** Subidas ocurren fuera o antes de confirmar metadatos; descargas no abren escrituras.

**Acceptance criteria:**
- [x] Los 4 archivos (`subscriptions/evidence_cases.py`, `subscriptions/review_cases.py`, `billing/evidence_cases.py`, `billing/receipt_cases.py`) distinguen `StorageNotFoundError` de `StorageError`.
- [x] Ninguna respuesta HTTP filtra endpoints internos de Garage ni credenciales.
- [x] `tests/test_subscription_evidence.py`, `tests/test_billing_evidence.py` y `tests/test_billing_receipts.py` pasan en verde.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_subscription_evidence.py tests/test_billing_evidence.py tests/test_billing_receipts.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: Simular `StorageNotFoundError` y `StorageError` en descargas de evidencia y comprobantes verificando respuesta limpia (`tests/test_storage_consumers_errors.py`).

**Dependencies:** `T05`

**Files likely touched:**
- `src/api/subscriptions/application/evidence_cases.py`
- `src/api/subscriptions/application/review_cases.py`
- `src/api/billing/application/evidence_cases.py`
- `src/api/billing/application/receipt_cases.py`
- `tests/test_billing_evidence.py`

**Estimated scope:** M

---

## T07: Alinear manejo de errores en `clinical_documents` y verificar `diagnostic_results`

**Status:** Done

> **Evidencia (2026-12-30):** Añadido `DocumentStorageUnavailable` (`503 STORAGE_UNAVAILABLE`) en `clinical_documents` (`domain/errors.py`, `artifact_cases.py`, `patient_cases.py`, `documents_api.py`, `patient_api.py`) distinguiendo `StorageNotFoundError` de `StorageError` sin filtrar endpoints ni secretos. `diagnostic_results/report_cases.py` y `ai_credits` ya distinguían ambos errores. Verificado con `tests/test_storage_consumers_errors.py`, `test_audit_fixes.py`, `test_report_attachments_multipart.py`, `test_document_artifacts.py` y `test_ai_credits.py`.

**Description:** Alinear la distinción explícita entre `StorageNotFoundError` y `StorageError` en ambos archivos consumidores de `clinical_documents` (`artifact_cases.py` y `patient_cases.py`) y verificar `src/api/diagnostic_results/application/report_cases.py` (preservando la conducta existente de escritura en `attach_report_file` y su manejo diferenciado en lectura), junto con `tests/test_document_artifacts.py`.

- **Componente propietario:** `clinical_documents` y `diagnostic_results` (consumidores de `report_storage`).
- **Contratos/datos afectados:** Ninguno nuevo; conserva códigos existentes (`ARTIFACT_STORAGE_MISSING`, `AttachmentStorageUnavailableError`).
- **Límite de transacción / efecto en sync y consumidores:** Mantiene intacto el flujo de PDF bajo demanda y adjuntos clínicos sin guardar bytes en PostgreSQL.

**Acceptance criteria:**
- [x] `clinical_documents/artifact_cases.py` y `clinical_documents/patient_cases.py` distinguen `StorageNotFoundError` de `StorageError` sin filtrar URLs internas.
- [x] `diagnostic_results/report_cases.py` mantiene la separación probada en `test_audit_fixes.py` sin regresiones.
- [x] `tests/test_diagnostic_results.py`, `tests/test_document_artifacts.py` y `tests/test_storage_consumers_errors.py` pasan en verde. *(Prueba PG viva `test_clinical_documents_http.py` diferida sin `NIGHTINGALE_RUN_PG_TESTS=1`.)*

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_storage_consumers_errors.py tests/test_document_artifacts.py tests/test_audit_fixes.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [x] Manual check: Simular `StorageError` y `StorageNotFoundError` en descarga de PDF clínico de paciente y personal (`tests/test_storage_consumers_errors.py`).

**Dependencies:** `T05`

**Files likely touched:**
- `src/api/clinical_documents/application/artifact_cases.py`
- `src/api/clinical_documents/application/patient_cases.py`
- `src/api/diagnostic_results/application/report_cases.py`
- `tests/test_document_artifacts.py`

**Estimated scope:** M

---

## C02: Revisión del cliente Garage, retiro de `aioaws` y los 7 consumidores
- [ ] `aioaws` y `httpx2` retirados de `pyproject.toml`/`uv.lock`; firmas SigV4 path-style y mapeo `404` → `StorageNotFoundError` verificados
- [ ] Pruebas unitarias y HTTP de `diagnostic_results`, `subscriptions`, `billing`, `clinical_documents` y `test_*structure*.py` pasan sin incrementar ratchets
- [ ] Revisión y aceptación del usuario completada

---

## T08: Implementar script administrativo idempotente `scripts/migrate_local_to_garage.py`

**Status:** Done

> **Evidencia (2026-12-30):** Implementado `scripts/migrate_local_to_garage.py` con `MAINTENANCE_DATABASE_URI` explícita, `--dry-run`, `--batch-size`, `--storage-root`, protección contra path traversal, verificación SHA-256 + `HEAD content-length` y cobertura de las **6 tablas vivas reales** (`nightingale.report_attachments`, `nightingale.payment_report_evidence`, `nightingale.patient_payment_evidence`, `nightingale.payment_receipts`, `nightingale.clinical_document_artifacts`, `nightingale.ai_credit_topup_evidences`) sin mutar `report_attachment_histories`. Verificado con `tests/test_migrate_local_to_garage.py` y `test_project_structure.py`.

**Description:** Crear el script administrativo independiente `scripts/migrate_local_to_garage.py` (con `MAINTENANCE_DATABASE_URI` explícita según convención de `scripts/purge_expired_results.py`) para migrar archivos locales (`STORAGE_ROOT`) hacia Garage v2 en las **5 tablas vivas** (`report_attachments`, `subscription_payment_evidences`, `patient_payment_evidences`, `patient_payment_receipts`, `clinical_document_artifacts`), **prohibiendo mutar la tabla inmutable `report_attachment_histories`**, con `--dry-run` y verificación SHA-256 antes/después, más `tests/test_migrate_local_to_garage.py`.

- **Componente propietario:** `scripts/migrate_local_to_garage.py` (sin ser importado desde `src/`).
- **Contratos/datos afectados:** Columna `storage_key` en las 5 tablas vivas migradas (nunca `report_attachment_histories`).
- **Límite de transacción / efecto en sync y consumidores:** Sube a Garage y verifica `HEAD`/digest antes de actualizar `storage_key`; idempotente si se reejecuta.

**Acceptance criteria:**
- [x] Exige `MAINTENANCE_DATABASE_URI` explícita, falla sin efectos si el digest SHA-256 local difiere del de PostgreSQL (o si falta `sha256`) y jamás toca `report_attachment_histories`.
- [x] El modo `--dry-run` reporta cantidades y huellas sobre las 6 tablas vivas sin subir objetos ni modificar filas (sin requerir endpoint/llaves de Garage).
- [x] `tests/test_project_structure.py` confirma que `src/` no importa `scripts/`.

**Verification:**
- [x] Focused tests: `uv run python -m unittest tests/test_migrate_local_to_garage.py -v`
- [x] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Ejecutar `--dry-run` contra una base local de prueba con archivos en `.tmp/attachments`. *(Diferido hasta `T09` / infraestructura manual `T02`.)*

**Dependencies:** `C02`

**Files likely touched:**
- `scripts/migrate_local_to_garage.py` *(nuevo)*
- `tests/test_migrate_local_to_garage.py` *(nuevo)*

**Estimated scope:** M

---

## T09: Crear probe en vivo `test-support/storage/check.py` contra Garage v2 + PostgreSQL reales

**Status:** Todo

**Description:** Implementar el probe de integración en vivo `test-support/storage/check.py` que verifica contra un contenedor Garage v2 real y PostgreSQL real el ciclo completo de subida (`PutObject`), descarga (`GetObject`), verificación SHA-256, `404` → `StorageNotFoundError`, lectura retrocompatible de `s3://`, migración de las 5 tablas vivas desde archivo local y limpieza de prueba, documentándolo en `test-support/README.md`.

- **Componente propietario:** `test-support/storage/check.py`.
- **Contratos/datos afectados:** Ninguno; verifica comportamiento real de infraestructura.
- **Límite de transacción / efecto en sync y consumidores:** Usa base ficticia temporal y objetos de prueba limpios al finalizar.

**Acceptance criteria:**
- [ ] `uv run python test-support/storage/check.py` ejecuta con éxito contra Garage v2 + PostgreSQL reales en `compose.yaml`.
- [ ] Comprueba subida, descarga idéntica byte a byte, `404` diferenciado de indisponibilidad y migración desde archivo local en las 5 tablas vivas.
- [ ] `test-support/README.md` documenta comandos y requisitos previos para ejecutar el probe.

**Verification:**
- [ ] Focused tests: `uv run python test-support/storage/check.py`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- [ ] Manual check: Confirmar que al terminar el probe no quedan objetos ni bases temporales huérfanas.

**Dependencies:** `T06`, `T07`, `T08`, `T02`

**Files likely touched:**
- `test-support/storage/check.py` *(nuevo)*
- `test-support/README.md`

**Estimated scope:** M

---

## T10: Verificación integral, refresco de `sourceSha256` contractual y cierre documental

**Status:** Todo

**Description:** Ejecutar toda la suite relevante (`diagnostic_results`, `subscriptions`, `billing`, `clinical_documents`, `test_audit_fixes.py`, `test_*structure*.py`), refrescar y validar `contracts/api-v1/*` (`uv run python scripts/export_contracts.py` + `--check`, confirmando cero cambios en rutas/esquemas HTTP y solo actualización de `sourceSha256` por `report_storage.py`/`pyproject.toml`), y actualizar `docs/object-storage.md`, `docs/architecture.md`, `docs/nightingale-api.md` y `README.md`.

- **Componente propietario:** Transversal (`contracts/`, `docs/`, `tests/`).
- **Contratos/datos afectados:** Metadatos `sourceSha256` en `contracts/api-v1/*`; cero cambios en rutas o esquemas HTTP.
- **Límite de transacción / efecto en sync y consumidores:** Verifica cero regresiones en todo `nightingale-api`.

**Acceptance criteria:**
- [ ] Toda la suite relevante, `test_*structure*.py`, `scripts/export_contracts.py` y `--check` pasan al 100% sin cambios en rutas ni esquemas HTTP.
- [ ] `docs/object-storage.md`, `docs/architecture.md`, `docs/nightingale-api.md` y `README.md` reflejan Garage v2 implementado y su evidencia medida.
- [ ] Cero imports residuales de `aioaws` o `httpx2` en todo el repositorio.

**Verification:**
- [ ] Focused tests: `uv run python -m unittest tests/test_garage_storage.py tests/test_report_storage.py tests/test_storage_settings.py tests/test_audit_fixes.py -v`
- [ ] Build or broader check: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v` y `uv run python scripts/export_contracts.py --check`
- [ ] Manual check: Revisión final de `git status` limpio antes de solicitar aceptación en `C03`.

**Dependencies:** `T09`, `P-20261218-01-authentik-native-login-api/C04`

**Files likely touched:**
- `contracts/api-v1/*`
- `docs/object-storage.md`
- `docs/architecture.md`
- `docs/nightingale-api.md`
- `README.md`

**Estimated scope:** S

---

## C03: Aceptación final de almacenamiento con Garage
- [ ] Suite completa, `test_*structure*.py`, `export_contracts.py --check` y probe en vivo Garage + PostgreSQL en verde
- [ ] Cero referencias activas a Amazon S3 / `aioaws` en runtime; aceptación final del usuario completada
