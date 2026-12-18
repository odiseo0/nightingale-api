# Arquitectura de API

**Actualizada:** 2026-11-17. **Estado:** C09/C10 aceptados; T31–T33 para revisión C11. Etapa 3 en ejecución: `medications` y `care_plans` añadidos como propietarios según [database-schema.md §12](database-schema.md). Cada componente aporta su proyección a la captura REPEATABLE READ. application sigue sin SQL; DAOs con la sesión recibida y commit=False. appointments posee citas/historia por versión; sync grupos, cursores y derivados temporales. La aceptación conserva un groupId al proyectar en varias cuentas. SSE usa NOTIFY transaccional y un listener dedicado por proceso; consultas breves reautorizan cada aviso/heartbeat sin sesión SQL por cliente. Leases de 45 segundos imponen dos streams por dispositivo/cuenta entre procesos. La app de módulo conserva su fábrica y gestiona solo el listener en el ciclo de proceso. Dos procesos/diez streams comprobados; consumidores y producción pendientes. Límites en [la especificación](nightingale-api.md).

## Tres proyectos

Reparto futuro del Hub confirmado el 2026-11-14 por [D11](decisions.md#d11--interfaz-del-hub-y-servidor-en-nightingale-api). El diagrama incluye capacidades futuras; no acredita su implementación. El contrato actual para escritorio sigue en [api-v1.md](api-v1.md).

```mermaid
flowchart LR
    subgraph D["Nightingale · escritorio"]
        UI["React / Tauri"] --> R["Rust · casos de uso y sincronización"]
        R <--> L["SQLite · datos locales e intenciones pendientes"]
    end
    subgraph H["Nightingale Patient Hub"]
        W["Interfaz web · micrositios y gestión limitada de cita"]
    end
    subgraph A["Nightingale API"]
        HTTP["FastAPI · entradas limitadas"] --> APP["Aplicación · autorización y aceptación"]
        APP <--> PG["PostgreSQL operativo privado"]
        PG --> JOB["Trabajos persistentes / eventos"]
        JOB --> WORK["Workers · comunicaciones y datos"]
        WORK --> PG
    end
    R <-->|"HTTPS · operaciones y páginas de cambios"| HTTP
    W <-->|"HTTPS · lectura pública de información para publicación"| HTTP
    W <-->|"HTTPS · cita existente con acceso limitado"| HTTP
    WORK <-->|"HTTPS · API REST y webhooks HMAC"| K["Kapso · WhatsApp Business API (número central, planificado D46)"]
    WORK -->|"SMTP · Mailpit local / MTA productivo (planificado D46)"| M["Mailpit / Servidor SMTP"]
    WORK --> AN["PostgreSQL analítico separado"]
```

Solo API y sus procesos autorizados acceden al PostgreSQL operativo. El repositorio del Hub contendrá la interfaz web; todas sus funciones de servidor pertenecerán a API. D11 sustituye el backend y el almacén privado del Hub del diagrama anterior. La flecha de workers permite escribir datos de su módulo; cambiar una cita exige el mismo caso de aceptación. Los trabajos nacen con el commit, pero se ejecutan después. El diagrama no representa una transacción entre proyectos.

## Organización interna

```text
src/
├── application.py          # composición y recursos del proceso
├── api/
│   └── <componente>/
│       ├── domain/         # esquemas, objetos de valor, tipos y errores
│       ├── application/    # casos de uso y límite de transacción
│       ├── infrastructure/ # solo endpoints y su configuración
│       └── repository/     # modelos SQLAlchemy y DAOs derivados de la base
├── core/                   # soporte técnico con uso concreto
└── settings/               # configuración por entorno y validación
```

`api/` agrupa capacidades, incluidas las que no exponen HTTP. No es solo una colección de rutas. `application.py` conecta adaptadores, rutas y recursos; no acepta citas ni decide permisos. Los procesos de worker reutilizan esa composición con su configuración y permisos, sin arrancar un servidor por obligación.

La referencia de estilo es `api/authorization`. El endpoint recibe esquemas de `domain`, llama al caso de uso y traduce `Ok`/`Err` a HTTP. `infrastructure` no contiene esquemas, helpers ni proveedores. Los esquemas de entrada y salida heredan del `BaseModel` de `core/schema`; Python usa snake_case y el JSON público usa sus alias camelCase. Los tipos y errores del dominio no dependen de FastAPI ni SQLAlchemy.

Los casos de uso aplican reglas y llaman a DAOs, sin construir consultas ni llamar execute, scalar, add o flush sobre sesiones. SQLAlchemy solo puede aparecer en anotaciones de tipos bajo TYPE_CHECKING, como en `authorization`. Los DAOs heredan de `core/db/dao.py` y extienden sus métodos cuando hace falta; no crear funciones de persistencia sueltas ni otra base. Una función o un tipo simple bastan para coordinar un caso; no se exige una clase o interfaz por acción.

`core/db` conserva el DAO base, el motor y la fábrica de sesiones del usuario. Una función pequeña permite delimitar la transacción sobre la sesión recibida; no crea otra sesión ni oculta commits parciales. Las rutas usan Depends(get_db), sin lifespan para la base de datos. La app sigue siendo un objeto de módulo y arranca con Uvicorn directo. `core/services` aloja soporte concreto para OIDC y credenciales, sin reglas de cuenta. `settings/` conserva configuración por tema y secretos fuera del código.

Los errores HTTP y la correlación se resuelven en soporte común; no añadir Request a cada endpoint solo para generar un error. Los workflows administrativos pequeños viven en `scripts/`; el servidor no depende de ellos. No crear un sistema de subcomandos ni seeders sin una necesidad actual.

## Componentes y propiedad propuesta

| Componente | Datos y comportamiento propios | Dependencias permitidas |
|---|---|---|
| `authorization` | Identidad autenticada, credenciales y dispositivos globales | Soporte OIDC y credenciales de core/services; expone casos de uso y tipos de identidad |
| `accounts` | Cuentas, pertenencias, perfil profesional y autorización de dispositivos por cuenta | Casos de uso y tipos de authorization y sync; expone contexto y permisos por cuenta |
| `patients` | Datos administrativos mínimos, contacto, actividad, versiones de pacientes e historial de cambios de nacimiento | Casos de autorización de accounts |
| `clinical_records` | Sexo al nacer, condiciones, alergias/intolerancias, revisiones, notas, mediciones, vacunas, antecedentes y timeline por cuenta/paciente | Casos de autorización de accounts, tipos/casos de patients y encounters; sync y auditoría en la misma aceptación. Reutiliza acceso/paginación; reglas específicas por tipo, sin importar repositorios ajenos |
| `encounters` | Atenciones reales, profesional/asistente del ámbito, vínculo opcional con cita y última visita | Casos/tipos de accounts, patients y appointments; sync, timeline y auditoría coordinados en la misma aceptación |
| `medications` | Medicación declarada por paciente, responsable, otro profesional o documento, con periodo, precisión, revisión y correcciones | Casos de autorización de accounts; tipos de patients y encounters; sync y auditoría en la misma aceptación. Sin relación con prescripción, catálogo ni consumo |
| `care_plans` | Tratamientos y planes de cuidados con objetivos, acciones, responsables, revisiones y ciclo activo/suspendido/cerrado/cancelado | Casos de autorización de accounts; tipos de patients, encounters y clinical_records (condiciones/mediciones); sync y auditoría coordinados |
| `diagnostic_results` | Informes originales, resultados estructurados tipados, correcciones con vigencia y adjuntos con metadatos/huella en almacenamiento privado de objetos (Garage v2 planificado en [D47](decisions.md#d47--almacenamiento-privado-de-objetos-con-garage-self-hosted-en-lugar-de-amazon-s3-2026-12-18)) | Casos de autorización de accounts; tipos de patients y encounters; sync y auditoría en la misma aceptación. Sin extracción automática ni integración externa |
| `specialties` | Plantillas versionadas de propietario con campos tipados, registros con versión aplicada y primera especialidad (odontología) | Casos de autorización de accounts; tipos de patients y encounters; sync y auditoría coordinados. Sin editor libre ni JSON clínico |
| `analytics` | Series de puntos reconstruibles, cursor ETL durable y referencias OMS versionadas en PostgreSQL analítico separado | Lecturas autorizadas de clinical_records/mediciones; reautorización en cada consulta; sin contenido clínico adicional |
| `services` | Catálogo propio del profesional, ofertas por cuenta y duración según el esquema vigente | Casos de autorización de accounts |
| `schedule` | Horarios, excepciones, bloqueos, ausencias del profesional y zona aplicable | accounts; no mantiene otra reserva |
| `appointments` | Intervalos ocupados, transiciones, confirmación, asistencia e historial | Casos de uso y tipos de accounts, patients, services y schedule; sync y auditoría en la misma transacción |
| `sync` | Registro de operaciones/resultados, Change Log, avance incremental y recuperación remota | Casos de uso por composición; sus modelos y DAOs poseen el acceso a sus datos |
| `waitlist` | Entradas, preferencias, ofertas, vencimientos y resultado de asignación | Consultas autorizadas de pacientes/servicios; pide asignación a `appointments` |
| `communications` | Planificación de recordatorios, outbox duradero, intentos, entregas y recepción de webhooks vía Kapso (WhatsApp) y SMTP/Mailpit; sin `n8n` en v1 ([D46](decisions.md#d46--comunicaciones-transaccionales-vía-kapso-whatsapp-central-y-smtpmailpit-prescindiendo-de-n8n-2026-12-18)) | Casos de uso y tipos de `accounts`, `patients`, `appointments`, `billing`, `clinical_documents` (sin `CON`/`parent_guidance`), `inventory`, `subscriptions`, `authorization`, `sync` y `audit`; adaptadores `core/services/kapso.py` y `mailer.py` |
| `analytics` | Consumo incremental, cursor ETL y proyecciones de indicadores básicos | Eventos/lecturas autorizadas; PostgreSQL analítico separado |
| `audit` | Evidencia de acciones y consulta autorizada; política de acceso y retención | Contexto validado y hechos del caso de uso; no usa logs como sustituto |
| `subscriptions` | Planes/versiones, suscripciones/periodos, cotizaciones USD/BCV, reportes de pago, revisiones, evidencias (metadatos), asientos y operadores de plataforma con sus credenciales | Casos de uso y tipos de accounts (cuenta, pertenencias para asientos) y sync/audit en la misma aceptación; almacenamiento privado vía core/services. El operador no obtiene rol de cuenta ni acceso clínico (D23) |
| `billing` | Precios base/oferta (con services), cargos e instantáneas, historias, reportes de pago del paciente, revisiones, pagos/aplicaciones y saldos, tasas BCV propias, comprobantes no fiscales, evidencias (metadatos) y concesiones limitadas del paciente | Casos de uso y tipos de accounts (autorización financiera D27), patients, appointments/encounters (vínculos coherentes) y services (resolución de precio por caso público); sync y audit en la misma aceptación; almacenamiento privado vía core/services compartido con subscriptions sin importar repositorios ajenos. La concesión no crea cuenta de paciente ni acceso clínico (D28) |
| `inventory` | Ubicaciones internas, proveedores, catálogo de insumos/caducables/instrumental, lotes FEFO, Kardex inmutable, conteos rápidos y órdenes de reposición | Casos de autorización y permisos de `accounts` (`D44`), `sync` y `audit` en la misma transacción. Cero importación o acceso a `clinical_records`, `patients`, `appointments`, `vademecum` o `billing` |

El usuario exige separar cuentas de autenticación/autorización global. `access` era la agrupación anterior y ya no tiene módulos fuente ni imports; no es un tercer propietario. Esta corrección conserva las tablas físicas y la evidencia histórica.

Cada componente escribe solo sus datos. Las referencias entre cuentas deben ser coherentes también en las restricciones SQL. Entre componentes se consumen casos de uso y tipos de dominio, nunca repositorios o modelos persistentes ajenos. Los casos coordinados reciben la misma sesión y no abren otra transacción. Citas consulta Agenda sin crear una dependencia circular.

Cambiar agenda, actividad de paciente/servicio o permisos debe coordinarse con las reservas concurrentes. Una lectura previa no basta. El esquema vigente propone la coordinación por profesional y el tratamiento de citas existentes. T06 concreta los acuerdos restantes antes de implementarlos, sin dar por probada la concurrencia.

El [esquema de base de datos](database-schema.md) es la única fuente vigente del modelo de datos y sus reglas físicas. Sustituye el borrador lógico anterior y las restricciones de D07 que contradiga. No es un modelo ORM global ni autoriza crear tablas; sus pendientes afectan solo al trabajo que los necesita.

## Aceptación y transacciones

1. La entrada privada verifica el acceso y obtiene el contexto permitido; la futura lectura pública del micrositio solo entregará información destinada a publicación. Una operación completa identifica intención, objeto, versión y datos mínimos según [el contrato](contracts.md).
2. El caso de aplicación abre una transacción por operación. Coordina autorización vigente y sus carreras con revocaciones, clave idempotente y reglas del componente.
3. Los DAOs de los propietarios usan esa misma transacción con commit=False: efecto y versión, historial, auditoría, resultado, Change Log e intención duradera de trabajo derivado. El soporte de core/db confirma al salir sin error o revierte ante un fallo. No añadir una capa de clases de unidad de trabajo ni un sistema de comandos.
4. La API responde tras el commit. Un reintento vuelve a autorizar antes de devolver un resultado anterior. Si el commit tiene resultado desconocido para el proceso, consulta/reintenta la misma identidad de operación para averiguarlo.

El caso del componente delimita la transacción; `sync` aporta registros técnicos a ese límite, sin abrir otro commit. Un fallo revierte el conjunto. La política de persistencia de rechazos, sus claves y sus reintentos queda en T05: un fallo temporal no puede fijar para siempre un resultado que impida reintentar.

Las restricciones finales protegen versiones, referencias por cuenta y reservas incompatibles aunque lleguen dos conexiones a la vez. Una reprogramación cambia intervalo e invalida confirmación dentro de la misma aceptación. Si falla, conserva la reserva anterior. El lote transporta operaciones independientes; sus dependencias causales y fallos parciales no crean un commit global.

## Descarga y recuperación

Los listados y los elementos del snapshot usan page/shows y LIMIT/OFFSET en DAO; devuelven items/total, con orden estable y filtros de autorización antes de paginar y contar. No hay cursores de página, firmas ni configuración para ellos. Una lista normal puede cambiar entre peticiones; el snapshot materializado ofrece una descarga coherente.

El avance incremental de sync se conserva separado de esa paginación: D09 fija un contador transaccional por cuenta y grupos completos, con frontera compartida por snapshot y cambios. OFFSET no sustituye la posición del último cambio aplicado. Una secuencia asignada antes de confirmar no prueba el orden de commit; [PostgreSQL documenta ese comportamiento](https://www.postgresql.org/docs/18/transaction-iso.html). T28–T30 comprueban espera de escritores, grupos completos, captura/base coherentes y retención en PostgreSQL aislado. El escritorio debe aplicar datos y avance juntos en SQLite y conservar sus intenciones; ese código pertenece a su repositorio y sigue sin prueba de consumidor.

## Hub y trabajo posterior

El Hub mostrará micrositios con plantillas para médico independiente y clínica o centro: presentación, servicios y ubicación; contacto del profesional y profesionales del centro según cada plantilla. No habrá editor libre ni gestión de pacientes. Esto no habilita gestión interna completa de clínicas, varias sedes ni cambios generales del escritorio.

API ofrecerá lectura pública solo de información destinada a publicación, sin cuenta de paciente, inicio de sesión ni permisos del personal. Las rutas internas conservan su acceso. Fichas de pacientes, listados de citas, notas internas y otros datos privados quedan fuera de esa lectura.

La gestión de una cita existente tendrá acceso limitado que API verificará por cita y acción, sin credenciales del personal: consulta permitida, confirmación, cancelación según reglas, solicitud de reprogramación y consulta del resultado. No se crea ni reserva otra cita, no se explora disponibilidad para elegir horario y el paciente no marca ausencias. El personal conserva esa acción.

La solicitud sigue separada del estado de cita según P05, pero su servidor pertenecerá a API. Pedir el cambio conserva estado, horario y confirmación, sin reservar otro intervalo. El personal decide el nuevo horario y API aplica las reglas comunes con invalidación atómica de confirmación. O02/O04 conservan el diseño de acceso, proyecciones, formas HTTP y ciclo de solicitud pendientes. No se exige conciliación entre un almacén del Hub y otro de API ni autorización entre dos backends. P06 no amplía las acciones del paciente por deducción.

Estas capacidades no figuran en el contrato actual. Los componentes existentes pueden aportar datos y reglas; no se añade aquí un componente, ruta o modelo para anticipar la implementación.

Los workers reclaman trabajo persistente, registran intento y recuperan trabajo interrumpido según una política aprobada. Revalidan cita, versión y permiso antes de un envío. Cancelar o reprogramar invalida trabajo obsoleto, sin prometer retirar un mensaje ya enviado. Las colas llevan referencias mínimas. No se deduce entrega única externa de una clave local: ante timeout se consulta al proveedor o se deriva a revisión antes de repetir.

En v1, [D46](decisions.md#d46--comunicaciones-transaccionales-vía-kapso-whatsapp-central-y-smtpmailpit-prescindiendo-de-n8n-2026-12-18) retira `n8n` como orquestador externo y delega la ejecución directa al proceso worker de `communications` dentro de `nightingale-api`, hablando con Kapso (HTTPS + webhooks firmados) y SMTP (Mailpit en local/CI, MTA productivo en despliegue) mediante APIs tipadas y outbox PostgreSQL. ETL conserva su avance con los efectos en el almacén analítico y admite repetición. El panel consulta proyecciones, sin cargar el flujo operativo con informes costosos. Frecuencias, plantillas y retenciones operativas quedan en `CM-O01`–`CM-O06` ([communications.md](communications.md)).

## Normalización de autorización · implementación para C06

`api/accounts/domain/policies.py` contiene los descriptores y funciones puras que usan descubrimiento, guardas administrativas, niveles clínicos, resultados y audiencias. `published_actions` conserva orden y posiciones repetidas; `projection_allowed` filtra capturas y deltas antes de contar o entregar. `sync_scope_matches` compara rol, secciones y época al recuperar capturas, cursores y streams. `scope_changes` identifica las mutaciones que invalidan alcance dentro de la transacción existente.

Authorization conserva identidad, credenciales y dispositivos globales. Accounts conserva contexto, pertenencias y permisos. Cada recurso mantiene sus relaciones, estados, versiones, consultas y reglas por objeto. Sync coordina aceptación y resultados con la misma sesión; el catálogo no consulta SQL ni decide propiedad desde un identificador. No se añade un motor de reglas ni lógica de producto a core.

[La correspondencia de acceso](access-design.md#correspondencia-para-normalizar-autorización--t03--2026-11-17) documenta la fuente ejecutable. La normalización conserva los dos roles y las 66 acciones de la línea base. La Etapa 3 añade sus acciones y permisos al mismo catálogo según D19. Las pruebas de carreras usan PostgreSQL Test aislado y verifican ambos órdenes de aceptación y revocación. La API deniega la recuperación de recibos clínicos históricos sin sección antes de leer su cuerpo (AU-32 autorizado). La huella de permisos conserva compatibilidad con el formato de ocho secciones cuando las cuatro secciones añadidas conservan el nivel `read_write`.

La evidencia está en el plan de autorización; las pruebas locales no acreditan consumidores Rust/Hub, datos reales ni producción.


## Vademecum global · diseño C01

[P-20261122-01-vademecum-read-api](../tasks/P-20261122-01-vademecum-read-api/plan.md) añade el componente `vademecum`, pendiente de implementación y aceptación. Posee releases, productos vigentes, referencias canónicas, monografías y vínculos del catálogo global. Su dominio valida el dataset y las respuestas; application coordina importación y lecturas; repository posee cinco tablas y DAOs; infrastructure solo expone los cuatro GET previstos.

Las rutas consumen `get_account_context` de `accounts` y tipos de identidad/autorización existentes, sin importar repositorios ajenos. El contenido es global, pero cada petición exige una cuenta y dispositivo autorizados. No hay relación con `medications`, pacientes, prescripción, consumo, sync o auditoría clínica. La lectura reconstruye y valida la monografía JSONB antes de responder.

El importador es un script administrativo separado del arranque. Valida todo el archivo antes de abrir la escritura, usa una identidad administrativa y una sola transacción para guardar el release completo y activarlo al final. Los DAOs no confirman partes. Los releases anteriores se conservan; solo el activo se lee y el runtime recibe SELECT. No se crea otra aplicación, servidor, almacén offline, API administrativa ni dependencia nueva.

## Documentos clínicos imprimibles · `clinical_documents` (P-20261117-04, D29/D30)

`src/api/clinical_documents` implementa récipes médicos y órdenes de diagnóstico en arquitectura hexagonal: `domain/` define los esquemas tipados de cabecera, ítems, vistas de paciente y verificación QR; `repository/` posee 7 tablas (`clinical_documents`, `prescription_items`, `diagnostic_order_items`, `clinical_document_histories`, `clinical_document_sequences`, `clinical_document_artifacts`, `patient_document_grants`) con DAOs derivados `commit=False`; `application/` coordina instantáneas inmutables, borradores, emisión atómica con secuencia monotónica (`REC-YYYY-000001`/`ORD-YYYY-000001`), renderizado PDF bajo demanda (`src/core/services/clinical_document_renderer.py`), almacenamiento privado (`report_storage.py`), sustitución/anulación, concesiones limitadas de paciente y verificación pública QR por hash SHA-256; `infrastructure/` expone los endpoints de personal, paciente y verificación pública sin lógica de negocio. Los borradores offline usan la audiencia cerrada `clinical_documents`; la emisión, sustitución y anulación son exclusivamente online. La validez jurídica real, la firma digital/electrónica y la integración con farmacias/laboratorios permanecen fuera de alcance (`D29`).

## Inventario de consultorio · `inventory` (P-20261216-01, D44 · diseño `C01`)

`src/api/inventory` gestiona insumos consumibles, consumibles con caducidad FEFO e instrumental reutilizable en arquitectura hexagonal: `domain/` define esquemas `BaseModel`, reglas puras de semáforo/FEFO y plantillas estáticas por especialidad; `repository/` posee 7 tablas (`inventory_locations`, `inventory_suppliers`, `inventory_items`, `inventory_batches`, `inventory_movements`, `inventory_restock_orders`, `inventory_restock_order_items`) con DAOs derivados `commit=False` y Kardex append-only protegido contra modificaciones; `application/` coordina transacciones `transaction(db)` con bloqueo `SELECT ... FOR UPDATE` en movimientos concurrentes, conteos cíclicos rápidos y órdenes de reposición; `infrastructure/` expone consultas paginadas y resumen de alertas sin lógica de negocio. Consume únicamente `accounts`, `sync` (audiencia cerrada `inventory`) y `audit`, manteniendo aislamiento estricto frente a datos clínicos, `vademecum`, `billing` y Patient Hub.

## Comunicaciones transaccionales · `communications` (P-20261218-02, D46 · diseño planificado)

**Estado:** en planificación (`Draft`, pendiente de aprobación del plan y `C01`; aún no implementado en `src/`). Según [docs/communications.md](communications.md) y `D46`, `src/api/communications` centralizará el outbox duradero (`communication_jobs`, `communication_attempts`, `communication_webhook_events`, `account_communication_settings`, `patient_communication_preferences`), la planificación e invalidación atómica de recordatorios de citas, el envío explícito de enlaces `PatientBillingGrant` / `PatientDocumentGrant` (excluyendo `informed_consent` `CON` y `parent_guidance`), el despacho directo de órdenes `inventory` a proveedores, las notificaciones de `subscriptions` / `AccountInvitation` / `DeviceToken` y los seguimientos neutros `D43`, prescindiendo de `n8n`. Consumirá los adaptadores técnicos puros `src/core/services/kapso.py` (WhatsApp Business API `v24.0` con número central Nightingale y verificación HMAC-SHA256 de webhooks) y `src/core/services/mailer.py` (SMTP estándar sobre Mailpit en local/CI y MTA productivo en despliegue). Toda llamada externa se ejecutará en un proceso worker dedicado fuera de `transaction(db)`, con estado `outcome_unknown` obligatorio ante timeouts y reconciliación previa contra Kapso.

## Almacenamiento privado de objetos · Garage (P-20261218-03, D47 · diseño planificado)

**Estado:** en planificación (`Draft`, pendiente de aprobación del plan y `C01`; aún no aplicado en `src/`). Según [docs/object-storage.md](object-storage.md) y `D47`, **Garage v2** self-hosted sustituye a Amazon S3 como almacén privado de objetos para `diagnostic_results`, `subscriptions`, `billing` y `clinical_documents`. `src/core/services/garage_storage.py` implementará un cliente SigV4 path-style nativo sobre `httpx` + biblioteca estándar detrás de `report_storage.py` (retirando `aioaws`/`httpx2`), con claves `garage://{bucket}/{account_id}/{object_id}`, lectura retrocompatible de `s3://`, modo `local` restringido a dev/tests, bootstrap vía Garage Admin API v2 sin `docker.sock` y cero impacto en el escritorio.
