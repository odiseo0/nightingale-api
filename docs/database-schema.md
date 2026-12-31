# Esquema de base de datos de Nightingale

**Versión:** 1.3; conserva la ampliación 1.0 aceptada en C01, el soporte de T31, el diseño clínico de etapa 1 y añade el diseño de etapa 2 para revisión C01.\
**Fecha:** 2026-11-16.\
**Estado:** Etapa 2 implementada para revisión C09 mediante migraciones `20261116_04`–`20261116_10`, comprobadas en PostgreSQL Test aislado. Consumidores y producción siguen pendientes.\
**Motor del diseño:** PostgreSQL. Referencia técnica: documentación oficial de PostgreSQL 18; no fija la versión de un despliegue.  
**Propietario de los datos operativos:** Nightingale API.  
**Fuente del diseño:** este documento, por instrucción expresa del usuario.

Es la única fuente vigente para el modelo de datos y el esquema. `docs/data-model.md` queda retirado; sus reglas y las de D07 que este documento sustituye no se usan para diseñar o implementar. El usuario aceptó la revisión 0.8 y sus propuestas 2 y 3 al responder «Listo, todo bien». La revisión 0.9 las incorpora al diccionario y a los diagramas; §8.10 registra el alcance.

Lectura por grupos: [cuentas y profesionales](#3-cuentas-usuarios-y-profesionales), [pacientes y contactos](#4-pacientes-y-contactos), [servicios y agenda](#5-servicios-y-agenda), [citas e historial](#6-citas-e-historial), [diagrama general](#7-vista-general-del-esquema) y [revisión del conjunto](#8-revisión-del-conjunto).

## 1. Alcance y lectura

Este documento describe el esquema físico propuesto: tablas, columnas, tipos de PostgreSQL, nulabilidad, valores por defecto, claves, restricciones, índices, cardinalidades y conservación. No contiene SQL ni instrucciones para crear modelos o bases de datos.

La entrega cubre cuentas, usuarios, profesionales, pacientes, contactos responsables, servicios, agenda, citas e historial funcional de citas. Los nombres y detalles físicos son propuestas revisables; no acreditan tablas existentes ni funciones implementadas.

El núcleo original no cubre SQLite, sincronización, auditoría técnica, comunicaciones, lista de espera, APIs, migraciones o código de aplicación. La ampliación documental de §9 añade soporte físico de acceso, sincronización y auditoría de esa etapa; el transporte sigue en api-v1.md. La revisión 1.2 incorpora en §10 los datos clínicos de referencia aprobados para diseño, sin consultas, notas, mediciones, medicación, archivos médicos, inventario, facturación ni campos genéricos anticipados. Ninguna sección documental acredita por sí sola tablas o funciones implementadas.

**Aclaración de alcance del 2026-11-14, [D11](decisions.md#d11--interfaz-del-hub-y-servidor-en-nightingale-api):** Patient Hub tendrá la interfaz web y API todas sus funciones de servidor; no habrá almacén privado del Hub ni acceso SQL desde la web. Cuentas, profesionales y servicios pueden aportar datos al futuro micrositio de médico o clínica, pero sus tablas no constituyen una proyección pública. El contrato actual no ofrece esa publicación ni las acciones limitadas del paciente. El diseño de accesos, contenido público y solicitudes queda pendiente en API; no se añaden aquí campos, tablas, relaciones ni restricciones. La presentación pública de clínicas no habilita toda su gestión interna o varias sedes. Solicitar reprogramación conserva estado, horario y confirmación y no reserva otro intervalo; el personal decide y API aplica el cambio. El paciente no registra ausencias.

### 1.1 Estado de las decisiones

| Marca | Significado |
|---|---|
| Acuerdo | El usuario lo definió o aprobó en esta conversación. |
| Propuesta física | Una elección de tablas, columnas o restricciones para revisar. |
| Pendiente | Aún no hay una decisión suficiente; no permite deducir una regla automática. |

La aprobación del plan autoriza redactar esta propuesta. Cada revisión de etapa acepta o cambia sus decisiones físicas por separado.

### 1.2 Acuerdos del 2026-10-23

- El primer uso se centra en consultorios independientes. Las relaciones admitirán clínicas y personas en varias cuentas, sin desarrollar ahora gestión clínica avanzada.
- Un profesional siempre tiene usuario. Puede poseer su consulta independiente y trabajar en varias clínicas. Un asistente tiene una sola identidad aunque pertenezca a varias cuentas.
- Cada cuenta tiene un lugar de atención. El tiempo del profesional no puede reservarse simultáneamente en cuentas distintas.
- Una identidad interna identifica al paciente; sus fichas y contactos por cuenta no dan acceso entre consultas.
- Se admiten cédula y pasaporte venezolanos. Un paciente puede tener varios documentos propios.
- Una ficha puede guardarse como borrador y completarse después; completitud y actividad son estados distintos.
- Un menor sin documento propio puede tener cita con nombre, fecha de nacimiento y contacto responsable. Su documento queda pendiente; el del adulto no identifica al menor.
- El contacto responsable no necesita ser paciente ni usuario. Parentesco, representación declarada, representación verificada y permiso son conceptos distintos.
- Coincidencias de nombre, teléfono o representante no unen pacientes automáticamente. Añadir un documento conserva la identidad e historial del menor.
- Las citas pasadas siguen siendo citas; su historial describe modificaciones. La duración real no se recalcula por cambiar el servicio.

Estos acuerdos sustituyen, para este diseño, la lectura anterior que limitaba todas las cuentas a un profesional o exigía documento propio a todo paciente antes de citar. Concretan también la identidad común del profesional entre cuentas. Conservan el aislamiento y la separación de responsabilidades del producto.

### 1.3 Cambios solicitados el 2026-10-24

Estos acuerdos actualizan la propuesta aceptada el día anterior:

- Para agendar basta registrar los datos del documento propio; no se exige verlo físicamente ni verificarlo antes. La comprobación es independiente de la reserva y de la completitud de la ficha. La excepción del menor sin documento se conserva.
- Cada profesional mantiene su catálogo de servicios y elige en qué cuentas los ofrece. Cada oferta por cuenta puede ajustar la duración base del servicio.
- Los identificadores propios usan UUIDv7; las referencias conservan el mismo valor y el tipo PostgreSQL `uuid`.
- Todas las tablas usan nombres en plural, incluidas las tablas de relación y `appointment_histories`. Las columnas de referencia mantienen el singular.
- Cada `phone` tiene un `phone_code` para su prefijo internacional, como `+58`. La pareja puede quedar vacía cuando el teléfono es opcional.
- Los documentos propios del paciente admiten país emisor extranjero y los tipos `national_id` o `passport`. La misma estructura identifica el documento opcional de un contacto.
- El único lugar de atención de la cuenta incorpora país, estado o división equivalente, y ciudad. El país toma `VE` como valor por defecto. Las citas y sus versiones conservan también esos datos del lugar comunicado.

### 1.4 Límites de autoridad

El [plan maestro](master-plan.md), la [arquitectura](technical-architecture.md) y la [SRS](srs.md) conservan sus responsabilidades generales. Las instrucciones expresas de esta conversación concretan el alcance de este documento; no se modifican esas fuentes como efecto de esta entrega.

La ubicación de esta documentación no concede al escritorio acceso SQL. El [reparto de tres proyectos](decisions/transactional-sync-three-projects.md) conserva a Nightingale API como propietario de PostgreSQL operativo. Aquí solo se especifican datos y relaciones.

## 2. Convenciones físicas propuestas

### 2.1 Nombres e identificadores

- Tablas en plural y `snake_case`; columnas en `snake_case`. Las referencias conservan el nombre singular de la entidad, como `account_id`, `patient_id` o `appointment_id`. Los nombres técnicos son ingleses; las explicaciones son españolas.
- `accounts` representa la cuenta, sea independiente o clínica. `account_id` expresa ese ámbito en las tablas de este diseño.
- `app_users` representa a la persona que accede al sistema. Evita usar `user` como nombre físico: PostgreSQL reserva esa palabra. Véase [palabras reservadas](https://www.postgresql.org/docs/18/sql-keywords-appendix.html).
- Las entidades con identidad propia usan una PK `id` UUIDv7 conforme a RFC 9562, de tipo PostgreSQL `uuid`, no nula y estable. Cada `id` propio exige un CHECK de versión 7 y variante RFC 9562; el tipo `uuid` por sí solo admite otras versiones. Las FK conservan el valor de su destino, sin generar otro UUID. Las tablas de relación mantienen sus PK compuestas, sin añadirles un `id`.
- UUIDv7 contiene un componente temporal; no codifica nombre ni documento de la persona ni demuestra autorización. No sustituye `created_at`, `updated_at`, los instantes de citas o el contador de versión; tampoco garantiza el orden real de cambios entre equipos. Esta decisión permite el componente temporal al concretar §11.4 del plan maestro para este diseño. El documento no fija biblioteca, función ni lugar de generación. Fuentes: [RFC 9562, §5.7](https://www.rfc-editor.org/rfc/rfc9562.html#section-5.7) y [PostgreSQL: tipo UUID](https://www.postgresql.org/docs/18/datatype-uuid.html).
- PK significa clave primaria; FK, clave foránea; UQ, unicidad; NN, columna no nula. Los índices se describen aparte de las claves que ya crean su propio índice.

### 2.2 Tipos y valores

| Tipo | Uso previsto | Regla del diseño |
|---|---|---|
| `uuid` | Identificadores UUIDv7 y sus referencias | Mismo tipo en ambos extremos; versión y variante según §2.1; sin valor por defecto salvo indicación expresa. |
| `text` | Nombres, documentos, códigos y zona horaria | Números de documento y teléfono no son cantidades; no pierden prefijos ni ceros por conversión numérica. |
| `date` | Fecha civil, por ejemplo nacimiento | No contiene hora ni sustituye un instante. |
| `timestamptz` | Instantes de creación, cambio y cita | Representa un instante; la zona IANA de la cuenta se conserva por separado. |
| `boolean` | Una condición binaria real | No sustituye un ciclo con varios estados. |
| `smallint` | Valores discretos pequeños y minutos desde medianoche en Agenda | Cada campo documenta su intervalo; 1440 solo representa el fin del día local. |
| `integer` | Duración o cantidades administrativas | Unidad y límites explícitos en cada campo; no se inventan límites de citas en T01. |

Se usa `text` sin longitudes arbitrarias mientras no haya una regla de producto que justifique un límite. Los campos requeridos de texto no admiten una cadena vacía o compuesta solo por espacios. Los códigos enumerados propuestos son `text` con conjunto cerrado documentado, no un ENUM global reutilizado por tablas con significados distintos. Fuentes: [tipos de texto](https://www.postgresql.org/docs/18/datatype-character.html) y [tipos numéricos](https://www.postgresql.org/docs/18/datatype-numeric.html).

`timestamptz` no conserva el nombre de la zona original. Por eso `America/Caracas`, como ejemplo de zona IANA, vive en su propia columna. No se guarda una edad que cambie con el tiempo. Fuente: [fecha, hora y zona](https://www.postgresql.org/docs/18/datatype-datetime.html).

Cada diccionario declara obligatoriedad y valor por defecto por separado. **Sin valor por defecto** significa que el campo requiere un valor explícito cuando es obligatorio; **nulo** solo se permite si la columna lo indica. Un guion en la explicación nunca implica una cadena literal guardada.

Todos los campos `date` y `timestamptz` de este diccionario exigen valores finitos cuando no son nulos, incluidos nacimiento, creación, actualización, verificación, confirmación, cambios y extremos de vigencia. Cada campo lleva un CHECK de finitud: no se admite `infinity` ni `-infinity` como fecha o instante. Los finales abiertos usan exclusivamente el nulo que ya permita la columna; no se añade otra forma de indicar ausencia de fin. Fuente: [PostgreSQL: isfinite](https://www.postgresql.org/docs/18/functions-datetime.html).

Las marcas `created_at` y `updated_at`, cuando figuren, son obligatorias y tienen `DEFAULT CURRENT_TIMESTAMP` como fallback físico de alta; `device_tokens`, `sync_snapshots` y `analytics.etl_state` aplican ese default solo a su sello presente. La segunda no puede ser anterior a la primera cuando ambas existen. En ORM, los modelos con ambos sellos heredan `Date`; los de un solo sello usan `CreatedDate` o `UpdatedDate`. Los atributos Python son `date_added`/`date_updated`, mapeados a las columnas físicas anteriores. `insert_default` genera los sellos con `datetime_now()` y reutiliza el otro valor del mismo INSERT para mantener su orden; `onupdate=datetime_now` cubre modificaciones ORM/Core sin valor explícito. No se usan triggers de UPDATE. Las historias reciben valores explícitos para conservar su correspondencia con la versión del estado. Los instantes de negocio, hecho, aceptación, caducidad o revocación no reciben estos defaults automáticos. Las consultas de hora necesarias para reglas, caducidad, recibos, auditoría o journal usan `src.core.utils.utils.datetime_now()` y no ejecutan SQL.

### 2.3 Claves, restricciones e índices

Las PK y UQ tienen su índice de unicidad; no se añade otro índice con las mismas columnas y orden. Una FK no crea por sí sola un índice en su origen. Los índices adicionales se justifican por búsqueda, relación o control de integridad concretos; no son resultados de una medición.

Una FK compuesta comprobará también el ámbito cuando una relación deba permanecer en la misma cuenta. Sus columnas obligatorias serán NN para evitar que un nulo eluda parte de la referencia. No se presentará un CHECK de fila como garantía sobre datos de otra tabla.

Las reglas entre tablas que no cubran PK/FK/UQ se identificarán por separado, junto con el mecanismo propuesto y la necesidad de comprobar concurrencia. Las restricciones diferidas, cuando se indiquen, deben cumplirse al final de la transacción; no permiten un estado inválido persistido. Fuentes: [restricciones](https://www.postgresql.org/docs/18/ddl-constraints.html), [índices parciales](https://www.postgresql.org/docs/18/indexes-partial.html) y [restricciones disparadas diferidas](https://www.postgresql.org/docs/18/sql-createtrigger.html).

La propuesta conserva identificadores: no actualiza PK ni usa borrado en cascada para eliminar identidad o historia funcional. Cada FK declara el tratamiento de eliminación. Desactivar no borra filas ni rompe referencias; no equivale a resolver una solicitud de supresión de datos, cuya política queda fuera de esta entrega.

### 2.4 Ámbito de los datos

| Ámbito | Significado | Límite |
|---|---|---|
| Global interno | Una identidad de usuario, profesional o paciente, reutilizable en varias relaciones | No es un directorio público ni da acceso entre cuentas. |
| Por cuenta | Pertenencia, ficha administrativa, contacto, oferta de servicio o dato operativo de esa cuenta | Conocer un identificador global no permite consultar estos datos. |
| Por profesional | Catálogo propio y actividad de la misma persona en distintas cuentas | La futura restricción de ocupación debe comprobar toda su actividad, sin revelar detalles de otras cuentas. |

Ejemplo de lectura: Ana es una persona con un usuario y un perfil profesional. Su consulta y una clínica son cuentas distintas; cada una requiere sus propias relaciones. La pertenencia de otra persona a la consulta de Ana no la incorpora automáticamente a la clínica.

### 2.5 Extensión y conservación

Una capacidad nueva añadirá relaciones específicas cuando exista una necesidad definida. No se añaden a las tablas actuales campos JSON de contenido libre, columnas clínicas anticipadas ni un catálogo genérico de atributos.

Los nombres, tipos y restricciones de esta versión son una propuesta objetivo, no una transformación de datos existentes. No se documentan migraciones ni métodos de generación de modelos. Las políticas legales de acceso y retención no se deducen de una edad, un parentesco o un estado de actividad.

### 2.6 Países y teléfonos

`issuing_country` y `location_country` usan `text` con un código ISO 3166-1 alfa-2 en mayúsculas, como `VE`. El CHECK de forma exige dos letras de A a Z; validar que el código esté asignado requiere contrastarlo con el catálogo ISO admitido. No se fija una lista limitada a Venezuela ni se añade una tabla de países en esta revisión. El país emisor, la nacionalidad, la ubicación de la consulta y el prefijo telefónico son datos distintos. Fuente: [ISO 3166](https://www.iso.org/iso-3166-country-codes.html).

`phone_code` y `phone` son `text` y forman una pareja: ambos nulos o ambos presentes, incluso en borradores. No tienen valor por defecto; asignar `+58` sin teléfono dejaría una pareja incompleta. `phone_code` guarda el signo `+` seguido del indicativo internacional asignado, sin espacios; `phone` guarda la parte nacional en dígitos, sin repetir el indicativo ni el prefijo de marcación nacional. Ejemplo ficticio: `+58` y `4120000000`. Los CHECK de forma y pareja no prueban que el número exista o pertenezca a la persona. No se impone unicidad: familiares pueden usar el mismo teléfono.

El prefijo telefónico no sustituye el código ISO de país ni acredita residencia o nacionalidad; distintos países pueden compartir un indicativo. Cuando §4 exige teléfono, exige la pareja completa. Los planes nacionales determinan la longitud y los prefijos de marcación; sus reglas de normalización y validación quedan pendientes antes de aceptar datos reales. Fuente de la estructura internacional: [UIT-T E.164](https://www.itu.int/rec/T-REC-E.164/en).

## 3. Cuentas, usuarios y profesionales

**Estado del grupo:** revisado y aceptado en C01. Las reglas de identidad, pertenencia múltiple y usuario obligatorio del profesional son acuerdos; las propuestas físicas de este grupo se aceptaron para esta primera versión, que admite revisiones posteriores.

| Tabla | Propietario funcional | Ámbito | Propósito |
|---|---|---|---|
| `app_users` | Identidad y acceso | Global interno | Identificar a una persona que accede al sistema. |
| `accounts` | Cuenta | Por cuenta | Identificar consulta independiente o clínica y su único lugar de atención. |
| `account_memberships` | Cuenta y acceso | Por cuenta | Representar la pertenencia de una persona a una cuenta. |
| `professionals` | Profesionales | Global interno | Identificar al profesional cuyo tiempo se reserva, ligado a un usuario. |
| `account_professionals` | Profesionales | Por cuenta | Vincular al profesional con cada cuenta donde atiende. |

Una identidad global no es una ficha de paciente, una sesión ni un permiso global. La propiedad de una cuenta y la condición profesional son relaciones separadas de la pertenencia. La gestión detallada de roles y permisos queda fuera de esta versión del esquema: estas cinco tablas no constituyen por sí solas un sistema completo de autorización.

### 3.1 `app_users`

Una fila por persona que accede al sistema. No se crea una fila por clínica. Médico, asistente, administrador y otros integrantes del equipo pueden tener esta identidad; su condición no se fija mediante un tipo global de usuario.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; CHECK UUIDv7 | Identidad interna de la persona. |
| `oidc_issuer` | `text` | Sí | Sin valor por defecto | UQ con `oidc_subject` | Emisor de su identidad externa. |
| `oidc_subject` | `text` | Sí | Sin valor por defecto | UQ con `oidc_issuer` | Sujeto dentro de ese emisor. |
| `display_name` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre para identificar a la persona dentro del equipo. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`; estado de esta identidad. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Instante de creación de la identidad. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Instante del último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK en `id`; UQ en `(oidc_issuer, oidc_subject)`. Los dos valores OIDC se comparan exactamente y con distinción de mayúsculas, sin cambiar su contenido para deduplicar. Se propone intercalación determinista `C` para esas columnas. Un correo o nombre coincidente no une identidades. No hay contraseña ni correo obligatorio en esta propuesta. Un vínculo OIDC por usuario es una propuesta de esta versión, no una prohibición de admitir varios mediante una relación futura.

**Índices:** los de PK y UQ cubren consulta por identidad interna y por emisor/sujeto; no se propone índice de nombre ni búsqueda global de personas sin un caso aprobado.

**Cambios y conservación:** `id` permanece estable. Cambiar nombre no crea otro usuario. Desactivar no borra perfil profesional, propiedad o pertenencias; tampoco declara que las cuentas o citas desaparecen. No se eliminan identidades referenciadas. Estas columnas no describen tokens ni su validación.

### 3.2 `accounts`

Una fila por espacio administrativo. La consulta independiente y la clínica usan la misma tabla. En esta propuesta ambas tienen un propietario responsable y un único lugar de atención, sin una tabla anticipada de sedes.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; parte de FK de propietario; CHECK UUIDv7 | Identidad de la cuenta. |
| `kind` | `text` | Sí | Sin valor por defecto | CHECK | `independent` o `clinic`. |
| `owner_user_id` | `uuid` | Sí | Sin valor por defecto | FK; UQ parcial | Persona propietaria responsable, no un rol global. |
| `display_name` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre administrativo de la cuenta. |
| `time_zone` | `text` | Sí | Sin valor por defecto | Regla de zona | Zona IANA válida, por ejemplo `America/Caracas`. |
| `location_name` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre del lugar de atención de esta cuenta. |
| `location_address` | `text` | Sí | Sin valor por defecto | Ninguna | Calle, edificio y demás datos de dirección del lugar; país, estado y ciudad se guardan aparte. |
| `location_country` | `text` | Sí | `VE` | CHECK de país | País del lugar de atención, según §2.6; no determina la zona horaria. |
| `location_state` | `text` | Sí | Sin valor por defecto | CHECK de texto | Estado o división equivalente; por ejemplo, Lara. |
| `location_city` | `text` | Sí | Sin valor por defecto | CHECK de texto | Ciudad; por ejemplo, Barquisimeto. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`; actividad de la cuenta. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Instante de creación. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Instante del último cambio. |
| `no_show_grace_minutes` | `integer` | Sí | 15 | CHECK 0–1440 | Margen administrativo desde inicio para registrar ausencia manual; no recalcula citas. |
| `reminders_enabled` | `boolean` | Sí | `true` | CHECK | Habilita recordatorios administrativos de cita para la cuenta. |
| `reminder_include_appointment_link` | `boolean` | Sí | `true` | CHECK (`reminders_enabled OR NOT reminder_include_appointment_link`) | Incluye el enlace limitado de cita en recordatorios cuando los recordatorios están activos. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK en `id`; FK de `owner_user_id` a `app_users.id`; FK compuesta de `(id, owner_user_id)` a `account_memberships.(account_id, user_id)`, diferida al cierre de la transacción. La segunda exige que el propietario pertenezca a su cuenta; no prueba permisos por sí sola. Las referencias y su tratamiento de eliminación aparecen en §3.6.

Se propone un índice único parcial sobre `owner_user_id` para las filas `independent`, incluidas las inactivas: una persona conserva una consulta independiente, aunque además pertenezca a clínicas o sea propietaria de estas. `display_name`, dirección y zona no son únicos. Dos cuentas pueden atender en la misma dirección sin compartir pacientes o permisos.

**Índices:** PK; UQ parcial de consulta independiente; índice B-tree no único en `owner_user_id` para listar todas las cuentas propias, incluidas clínicas. No duplica el parcial, cuyo alcance excluye clínicas.

`location_state` y `location_city` requieren texto no vacío; no son catálogos ni claves foráneas en esta versión. No se presume que un nombre de ciudad sea único o que el texto compruebe su pertenencia al estado y país. Tampoco se añaden índices geográficos sin una consulta definida. El país por defecto es Venezuela; estado y ciudad deben indicarse, sin deducirlos de la zona horaria.

**Reglas adicionales:** una cuenta `independent` tiene exactamente un profesional, cuyo usuario es el propietario. Una clínica admite varios profesionales. Estas reglas no caben en un CHECK de esta fila; §3.7 describe el control propuesto. Un propietario de clínica no tiene que ser profesional. Admitir copropietarios o cambiar el profesional responsable de una consulta independiente requerirá revisar esta propuesta; no se deducen esas capacidades de una pertenencia.

`time_zone` requiere pertenencia al catálogo de zonas IANA admitidas; `text` y no vacío no bastan para probarlo. Se propone validación de integridad al escribir la cuenta contra las zonas reconocidas por PostgreSQL, sin tratar ese catálogo como tabla de pacientes o zona copiada a cada usuario. No se fija una zona por defecto para evitar asignar Caracas a una cuenta distinta sin decisión.

**Cambios y conservación:** la cuenta conserva su identificador al cambiar nombre, dirección o estado. En esta primera propuesta `kind` y el propietario de una consulta independiente son estables; convertirla a clínica o transferirla a otra persona queda pendiente de un caso específico. La dirección comunicada de cada cita se conserva según §6, sin sustituirla por una edición posterior de esta cuenta. No se borra una cuenta con relaciones existentes.

### 3.3 `account_memberships`

Una fila por pareja cuenta/persona. La pertenencia expresa vínculo administrativo; no concede acceso a otras cuentas de la misma persona ni define por sí sola sus acciones permitidas.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; FK | Cuenta a la que pertenece la persona. |
| `user_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; FK | Persona que pertenece a la cuenta. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`; estado del vínculo. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Instante en que se registra el vínculo. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Instante del último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `(account_id, user_id)`; FK de cada extremo a su entidad. Se conserva una sola fila por pareja, aunque se desactive y reactive. No se añade un `id` que permita duplicar la misma pertenencia.

**Índices:** el de PK sirve para equipo por cuenta y la FK hacia cuenta. Índice B-tree no único `(user_id, account_id)` para cuentas de la persona y referencias al usuario. No se añade UQ sobre `user_id`: impediría que el mismo asistente acompañe al profesional en varias cuentas.

**Cambios y conservación:** desactivar conserva el vínculo y sus referencias. La FK de propietario conserva la identidad del propietario aunque su pertenencia esté inactiva; no debe interpretarse como autorización para operar. Una revocación no exige cambiar al propietario ni borrar datos históricos. No se conserva aquí un historial de permisos ni se presume que pertenencia activa equivalga a administración.

### 3.4 `professionals`

Una fila por profesional. Su identidad permanece al atender en otra clínica o abrir su consulta independiente. El perfil no es una identidad de paciente ni exige que toda persona con usuario sea profesional.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; parte de UQ de referencia; CHECK UUIDv7 | Identidad estable del profesional. |
| `user_id` | `uuid` | Sí | Sin valor por defecto | FK; UQ; parte de UQ de referencia | Usuario propio y obligatorio del profesional. |
| `public_name` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre profesional que se usa al presentar sus citas. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`; actividad del perfil. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Instante de creación del perfil. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Instante del último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `id`; FK `user_id` a `app_users.id`; UQ `user_id`, que permite como máximo un perfil por persona; UQ `(id, user_id)` para que §3.5 pueda comprobar los dos valores en una FK compuesta. Esta última unicidad ya se deduce de la PK, pero su declaración explícita sirve como destino de esa FK.

**Índices:** los de las tres claves anteriores. No se añade otro índice a `user_id` ni a `id`. No se proponen índices de especialidades, datos clínicos o licencias que aún no tienen columnas definidas.

`public_name` tiene un propósito distinto de `app_users.display_name`: presentación profesional frente a identificación del integrante del equipo. Ambos pueden coincidir; no se propone sincronizarlos ni usarlos como identificadores únicos.

**Cambios y conservación:** la relación con el usuario es estable en esta versión. Desactivar no elimina citas ni vinculaciones con cuentas. Asociar el perfil de una persona a otra no es una edición de nombre. El nombre presentado en cada cita se conserva según §6.

### 3.5 `account_professionals`

Una fila por profesional y cuenta donde atiende. Se distingue de la pertenencia para no convertir en profesional a todo asistente o administrador de la cuenta.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de UQ/FK | Cuenta donde atiende. |
| `professional_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK | Identidad común del profesional. |
| `user_id` | `uuid` | Sí | Sin valor por defecto | Parte de UQ/FK | Usuario del perfil, necesario para comprobar pertenencia. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`; actividad de esta vinculación profesional. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Instante de creación del vínculo. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Instante del último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `(account_id, professional_id)`; UQ `(account_id, user_id)`; FK `(professional_id, user_id)` a `professionals.(id, user_id)`; FK `(account_id, user_id)` a `account_memberships.(account_id, user_id)`.

La repetición deliberada de `user_id` permite que esas dos FK impidan asignar el perfil de una persona utilizando la pertenencia de otra. No es otra identidad editable; debe coincidir con el usuario del perfil. La UQ identifica como máximo una vinculación profesional por pertenencia y documenta esa cardinalidad de forma explícita.

**Índices:** los de PK y UQ; índice B-tree no único `(professional_id, account_id)` para obtener las cuentas del profesional y cubrir el origen de la FK hacia su perfil. El índice de UQ cubre la FK hacia la pertenencia. No hay unicidad global sobre `professional_id`, porque impediría trabajar en varias cuentas.

**Cambios y conservación:** una baja en una clínica desactiva esta vinculación, no el perfil común ni las vinculaciones en otras cuentas. No se reasigna una fila a otro profesional. La actividad efectiva requiere revisar cuenta, usuario, pertenencia, perfil y vinculación; las FK prueban correspondencia y existencia, no que todos sus estados sean activos. La definición de permisos y sus comprobaciones queda fuera de estas tablas.

### 3.6 Referencias y cardinalidades

Todas las columnas referenciadas son del mismo tipo que su destino. Las siete FK siguientes son propuestas. Ninguna autoriza a leer otra cuenta.

| Referencia | Origen → destino | Comprobación | Eliminación / cambio de clave |
|---|---|---|---|
| F01 | `accounts.owner_user_id` → `app_users.id` | El propietario existe. | RESTRICT; identidades estables. |
| F02 | `accounts.(id, owner_user_id)` → `account_memberships.(account_id, user_id)` | El propietario pertenece a esa misma cuenta. | NO ACTION diferida al cierre; evita perder la pertenencia del propietario. |
| F03 | `account_memberships.account_id` → `accounts.id` | La cuenta de la pertenencia existe. | RESTRICT. |
| F04 | `account_memberships.user_id` → `app_users.id` | La persona de la pertenencia existe. | RESTRICT. |
| F05 | `professionals.user_id` → `app_users.id` | El profesional tiene usuario propio. | RESTRICT. |
| F06 | `account_professionals.(professional_id, user_id)` → `professionals.(id, user_id)` | Perfil y usuario corresponden a la misma persona. | RESTRICT. |
| F07 | `account_professionals.(account_id, user_id)` → `account_memberships.(account_id, user_id)` | Esa persona pertenece a la cuenta donde atiende. | RESTRICT. |

F02 forma un ciclo de referencias con F03: al cierre de una transacción deben existir cuenta y pertenencia de su propietario. Se propone diferir F02, no hacer opcional al propietario ni dejar una cuenta huérfana. RESTRICT y NO ACTION diferida no se presentan como equivalentes; véase [claves foráneas y acciones](https://www.postgresql.org/docs/18/ddl-constraints.html#DDL-CONSTRAINTS-FK).

| Relación | Cardinalidad persistida | Condición |
|---|---|---|
| Usuario → cuentas propias | Cero o muchas | Como máximo una `independent`, por el índice parcial propuesto. |
| Cuenta → propietario | Exactamente uno | FK F01 y pertenencia F02. |
| Usuario → pertenencias | Cero o muchas | Una por cuenta; incluye profesionales y personal de apoyo. |
| Cuenta → pertenencias | Una o muchas | Al menos la del propietario al cierre. |
| Usuario → perfil profesional | Cero o uno | Perfil: usuario obligatorio; usuario: puede no ser profesional. |
| Perfil profesional → vinculaciones con cuentas | Cero o muchas | La misma identidad puede atender en varias. |
| Pertenencia → vinculación profesional | Cero o una | Un asistente puede pertenecer sin tener esa vinculación. |
| Cuenta → profesionales | Uno si es independiente; cero o muchos si es clínica | Regla adicional §3.7. Una clínica sin profesionales aún no ofrece agenda profesional. |

### 3.7 Integridad entre tablas y límites

Las siguientes son propuestas físicas para revisión; no se afirma que estén implementadas:

| Regla | Garantía exigida | Mecanismo propuesto |
|---|---|---|
| I01 | Una consulta `independent` tiene exactamente una fila en `account_professionals`, y el usuario de esa fila es su propietario. | Restricción de integridad diferida entre las tablas afectadas; un trigger de restricción con cambios de la misma cuenta coordinados sobre esa cuenta. Las dos partes —cardinalidad y propietario— deben comprobarse juntas antes del cierre. |
| I02 | Una cuenta `clinic` puede vincular varios profesionales sin exigir que su propietario lo sea. | F01–F07; I01 solo aplica a cuentas independientes. |
| I03 | El tipo de cuenta, su propietario independiente y la relación perfil/usuario no cambian de significado por una edición administrativa. | Restricción de cambio sobre esos atributos mientras no exista un caso de conversión o transferencia revisado. No se bloquea cambiar nombre, dirección o actividad. |
| I04 | `time_zone` identifica una zona IANA admitida, no una cadena cualquiera. | Validación de integridad al escribir la fila contra el catálogo de zonas PostgreSQL. |

Un CHECK que consulte otra tabla no cubre I01. Tampoco basta con contar profesionales antes de una escritura sin coordinar cambios concurrentes. La propuesta exige control diferido y coordinación por cuenta; su prueba con dos conexiones pertenece a una implementación posterior, fuera de este documento. Fuente del mecanismo diferido: [constraint triggers](https://www.postgresql.org/docs/18/sql-createtrigger.html).

No se crean en estas cinco tablas reservas o calendarios duplicados. La identidad `professionals.id` será la referencia común para impedir solapamientos incluso entre cuentas; el mecanismo temporal y las tablas de cita se describen en §6. Ningún índice de este grupo demuestra todavía esa protección.

### 3.8 Diagrama de cuentas, usuarios y profesionales

Los atributos muestran todas las columnas del grupo. PK y FK corresponden al diccionario; las UQ simples se marcan en los atributos y las compuestas se detallan en el texto. Las líneas representan cardinalidad; no convierten todas las relaciones semánticas en una FK simple.

```mermaid
erDiagram
    direction LR
    APP_USERS ||--o{ ACCOUNTS : owns
    APP_USERS ||--o{ ACCOUNT_MEMBERSHIPS : joins
    ACCOUNTS ||--|{ ACCOUNT_MEMBERSHIPS : contains
    APP_USERS ||--o| PROFESSIONALS : has_profile
    PROFESSIONALS ||--o{ ACCOUNT_PROFESSIONALS : works_in
    ACCOUNT_MEMBERSHIPS ||--o| ACCOUNT_PROFESSIONALS : enables_link

    APP_USERS {
        uuid id PK
        text oidc_issuer
        text oidc_subject
        text display_name
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    ACCOUNTS {
        uuid id PK,FK
        text kind
        uuid owner_user_id FK
        text display_name
        text time_zone
        text location_name
        text location_address
        text location_country
        text location_state
        text location_city
        text status
        timestamptz created_at
        timestamptz updated_at
        integer no_show_grace_minutes
        boolean reminders_enabled
        boolean reminder_include_appointment_link
        integer version
    }
    ACCOUNT_MEMBERSHIPS {
        uuid account_id PK,FK
        uuid user_id PK,FK
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    PROFESSIONALS {
        uuid id PK
        uuid user_id FK,UK
        text public_name
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    ACCOUNT_PROFESSIONALS {
        uuid account_id PK,FK
        uuid professional_id PK,FK
        uuid user_id FK
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
```

En el diagrama se usan mayúsculas para las entidades Mermaid; sus nombres físicos son los mismos en minúsculas. F02 es una referencia adicional del propietario a su pertenencia, incluida en §3.6; se omite como segunda línea entre las mismas cajas para evitar superposición. La cardinalidad condicional de profesionales por tipo de cuenta aparece en §3.6/I01; la ruta a través de pertenencia no la sustituye.

### 3.9 Ejemplos ficticios de lectura

| Caso | Filas y relaciones esperadas | Lo que no se deduce |
|---|---|---|
| Ana abre su consulta | Una fila en `app_users`, una en `professionals`, una cuenta `independent`, su pertenencia y su vinculación profesional. | Una cuenta sin pertenencia del propietario no es un estado persistido válido. |
| Ana atiende en dos clínicas | Se reutilizan usuario y perfil; se añaden pertenencias y vinculaciones para las dos cuentas `clinic`. | No se crean otros dos usuarios ni otros dos perfiles. |
| Luis asiste a Ana en las tres cuentas | Un usuario de Luis y tres pertenencias autorizadas por separado. No necesita perfil profesional. | Ser asistente en una cuenta no lo incorpora automáticamente a las otras. |
| Una administradora no médica posee una clínica | Usuario propietario, cuenta y pertenencia; los perfiles de quienes atienden se vinculan por separado. | Propietaria no equivale a profesional de la salud. |
| Otra persona intenta vincular el perfil de Ana con su propia pertenencia | F06 exige el usuario de Ana y F07 exige la pertenencia de ese mismo usuario. | Conocer `professional_id` no permite usar el vínculo de otra persona. |
| Se intenta añadir otro profesional a la cuenta independiente | I01 debe rechazar el resultado persistido; para una clínica se admiten varios. | La FK por sí sola no comprueba el máximo de profesionales de una consulta independiente. |
| Ana deja una clínica | Se desactiva esa vinculación y, si corresponde, su pertenencia; se conservan perfil, consulta y demás relaciones. | Una baja en una cuenta no es una baja global ni borra citas previas. |

### 3.10 Revisión C01

Revisar los nombres físicos y, en especial, estas propuestas: un propietario responsable por cuenta; máximo de una consulta independiente por propietario incluso inactiva; lugar y dirección obligatorios; una identidad OIDC por usuario; `public_name` separado del nombre del usuario; pertenencia distinta de la vinculación profesional; controles de integridad diferidos para la consulta independiente. Son decisiones físicas propuestas, no nuevas aprobaciones atribuidas al usuario.

El usuario aceptó C01 el 2026-10-23 al responder «Puedes continuar, por favor». La lista anterior conserva los puntos presentados para esa revisión; no se extiende esa aceptación a las tablas de etapas posteriores.

El esquema de este grupo no contiene un historial de cambios de propietario, ni un sistema de roles y permisos, ni una prueba ejecutada de aislamiento o concurrencia. Pacientes y contactos se definen en la siguiente etapa.

## 4. Pacientes y contactos

**Estado del grupo:** revisado y aceptado en C02 el 2026-10-23. Identidad interna, fichas por cuenta, borrador, excepción del menor y ausencia de acceso automático son acuerdos; los campos y controles se aceptaron como primera propuesta física revisable.

### 4.1 `patients`

**Propietario:** Pacientes. **Ámbito:** global interno. Es la identidad estable de la persona atendida, no un usuario ni una ficha compartida. Mantiene deliberadamente pocos datos.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; CHECK UUIDv7 | Identidad interna, también para menores sin documento. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación de la identidad. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio de esta fila. |

**Claves y restricciones:** PK `id`; regla temporal de §2.2. No hay unicidad por nombre, nacimiento, teléfono o representante. La fila no contiene esos datos ni un estado global de actividad: cada consulta administra la actividad de su propia ficha.

**Índices:** solo PK. No se propone un buscador público de pacientes globales.

**Cambios y conservación:** obtener un documento, cambiar de contacto o acudir a otra consulta no cambia `id`. No se elimina una identidad referenciada. Una unión de identidades erróneamente duplicadas requiere revisión expresa y conservación de referencias; no se diseña aquí una reasignación masiva ni se borra una de las historias para resolver la coincidencia.

### 4.2 `patient_identifiers`

**Propietario:** Identificación de pacientes. **Ámbito:** global interno restringido. Conserva identificadores propios y su estado de comprobación. Su existencia no permite consultar la ficha o conocer otras cuentas del paciente. Un registro `declared` permite satisfacer la base `own_document` de §4.7; no se exige pasar a `verified` para agendar.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; CHECK UUIDv7 | Identidad del registro de documento. |
| `patient_id` | `uuid` | Sí | Sin valor por defecto | FK | Paciente al que se atribuye el documento. |
| `issuing_country` | `text` | Sí | `VE` | CHECK de país; parte de UQ parcial | País emisor según §2.6; admite Venezuela y otros países. No expresa nacionalidad. |
| `document_type` | `text` | Sí | Sin valor por defecto | CHECK; parte de UQ parcial | `national_id` para cédula o ID nacional del país emisor; `passport` para pasaporte. |
| `document_number` | `text` | Sí | Sin valor por defecto | UQ parcial | Número canónico, con prefijos significativos y ceros conservados. |
| `verification_status` | `text` | Sí | `declared` | CHECK | `declared`, `verified` o `invalidated`; comprobación independiente de la posibilidad de agendar. |
| `verified_at` | `timestamptz` | No | Nulo | CHECK de pareja; CHECK finito | Instante de la comprobación, si la hubo. |
| `verified_by_user_id` | `uuid` | No | Nulo | FK; CHECK de pareja | Persona que dejó constancia de la comprobación. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación del registro. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `id`; FK `patient_id` a `patients.id`; FK opcional `verified_by_user_id` a `app_users.id`. UQ parcial `(issuing_country, document_type, document_number)` solo para `verified`. Una fila declarada no se convierte en una asociación fiable solo porque otro registro tenga el mismo número. La colisión entre dos identidades al verificar exige revisión, no una unión automática.

Las marcas de comprobación son ambas nulas o ambas no nulas. `verified` exige ambas y `declared` exige ambas nulas; `invalidated` conserva la comprobación anterior si existió; no permite borrarla. Cuando hay `verified_at`, no precede a `created_at` ni supera `updated_at`. El tipo y número se comparan con intercalación determinista `C`. La normalización del ID nacional o pasaporte según su país emisor debe aprobarse antes de aceptar valores reales; un texto no vacío no demuestra validez ni titularidad. No se eliminan ceros o prefijos por convertir a número.

La clave verificada incluye país emisor, tipo y número. Dos documentos con el mismo número y tipo, emitidos por países distintos, no colisionan por ello. Una persona extranjera puede presentar un ID emitido por su país, un pasaporte o un documento emitido por Venezuela: no se añade un tipo `foreign` ni se deduce nacionalidad del emisor.

**Índices:** PK; UQ parcial verificada; B-tree `(patient_id, verification_status)` para documentos de esa identidad; B-tree en `verified_by_user_id` para su referencia. Las coincidencias declaradas no justifican un índice global de búsqueda disponible al personal de cualquier cuenta.

**Cambios y conservación:** `patient_id` no cambia. Mientras una fila siga en `declared`, se pueden corregir país emisor, tipo o número sin atribuirles una verificación. Desde que se verifica o invalida la fila, la terna `(issuing_country, document_type, document_number)` queda inmutable. Las marcas `verified_at` y `verified_by_user_id` se asignan únicamente al pasar de `declared` a `verified` y, una vez presentes, se conservan. Invalidar una declaración sin comprobar mantiene ambas nulas; no se añaden marcas a una fila ya invalidada.

Las transiciones permitidas son `declared` a `verified` o `invalidated`, y `verified` a `invalidated`. `invalidated` es terminal: no se reactiva ni vuelve a declarada para editar la terna y reutilizar una comprobación anterior. Corregir un documento verificado exige conservar e invalidar el registro previo y añadir otro registro `declared` que reciba su propia comprobación antes de pasar a `verified`. Un documento nuevo de la misma persona conserva `patient_id`; un documento mal atribuido exige revisión y no reasignación directa.

Se propone un trigger de control de cambios por fila que compare valores anteriores y nuevos y rechace modificaciones de identidad, terna protegida, marcas o transiciones no permitidas. Los CHECK de estado y pareja solo comprueban la fila resultante; no prueban esa inmutabilidad. Fuente: [comportamiento de triggers de PostgreSQL](https://www.postgresql.org/docs/18/trigger-definition.html).

La invalidación y la incorporación del documento corregido respetan juntas la unicidad verificada y la completitud diferida de §4.7: al cierre, las fichas afectadas deben conservar una base válida o pasar a borrador según la revisión autorizada. No se traslada una comprobación al nuevo registro. Un documento invalidado no participa en la unicidad verificada; esa baja no autoriza a vincular otra persona sin comprobación.

**Límite:** verificación es una constancia administrativa, no una comprobación automática con un registro estatal. La comprobación es opcional para la gestión de citas; puede permanecer en `declared` sin impedir agendar la cita. Este esquema no define el procedimiento o permiso para verificar ni hace público el dato global. Pueden persistir coincidencias declaradas sin resolver; por eso no se promete ausencia absoluta de duplicados antes de identificar a la persona.

### 4.3 `account_patients`

**Propietario:** Pacientes de la cuenta. **Ámbito:** por cuenta. Es la ficha administrativa que esa consulta mantiene y puede completar. Una cuenta no recibe los nombres o contactos de otra por reutilizar `patient_id`.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; FK | Cuenta de la ficha. |
| `patient_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; FK | Identidad interna común. |
| `full_name` | `text` | No | Nulo | CHECK condicional | Nombre que la cuenta registró. |
| `birth_date` | `date` | No | Nulo | Regla de fecha; CHECK finito | Fecha registrada por esta cuenta; necesaria para la excepción de menor. |
| `phone_code` | `text` | No | Nulo | CHECK de forma y pareja | Prefijo internacional del teléfono propio, según §2.6; por ejemplo `+58`. |
| `phone` | `text` | No | Nulo | CHECK de forma y pareja | Parte nacional del teléfono propio, según §2.6; no es única. |
| `identification_basis` | `text` | No | Nulo | CHECK condicional | `own_document` para documento propio registrado o `minor_without_document`; permite nulo en borrador. |
| `completion_status` | `text` | Sí | `draft` | CHECK | `draft` o `complete`. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`, separado de completitud. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación de la ficha en esta cuenta. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio de la ficha. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `(account_id, patient_id)`; FK a `accounts.id` y a `patients.id`. No hay otro `id` ni otra ficha de esa identidad en la misma cuenta. Los textos presentes no son vacíos. La pareja `phone_code`/`phone` cumple §2.6 aunque la ficha sea borrador. Para `complete`, `full_name` e `identification_basis` son obligatorios; `minor_without_document` exige además `birth_date`. Borrador admite esos campos nulos y conserva el identificador para volver a completarlos.

Las condiciones dependientes de documento, contacto y fecha no se dan por cubiertas por un CHECK de esta fila: se detallan en §4.7. No se fija una edad legal automática ni se persiste una edad. La fecha de nacimiento exige un valor finito cuando existe; que no sea futura se valida al registrarla; no se usa una condición dependiente del paso del tiempo como prueba permanente de minoría de edad.

**Índices:** PK para ficha/listado por cuenta; B-tree `(patient_id, account_id)` para referencias internas de identidad; B-tree `(account_id, completion_status, status)` para listas de borradores o fichas operativas. No se añade unicidad a nombre, teléfono o nacimiento. Una búsqueda por nombre puede requerir otro índice cuando se defina su forma; no se presume búsqueda parcial eficiente por estos índices.

**Cambios y conservación:** cambios de nombre, nacimiento o teléfono no alteran otra cuenta. Cambiar completitud no activa/desactiva la ficha. Una corrección que deje sin requisitos una ficha completa debe conservarse como borrador o rechazarse según el resultado revisado; no debe continuar marcada completa. Desactivar no borra citas. Completar después el documento del menor conserva la misma PK.

### 4.4 `contact_people`

**Propietario:** Contactos de pacientes de la cuenta. **Ámbito:** por cuenta. Una persona de contacto puede relacionarse con varios pacientes de esa cuenta, sin convertirse en paciente o usuario por ello.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; parte de UQ de referencia; CHECK UUIDv7 | Identidad del contacto en esta cuenta. |
| `account_id` | `uuid` | Sí | Sin valor por defecto | FK; parte de UQ de referencia | Cuenta que conserva sus datos. |
| `full_name` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre del contacto. |
| `phone_code` | `text` | No | Nulo | CHECK de forma y pareja | Prefijo internacional del teléfono, según §2.6. |
| `phone` | `text` | No | Nulo | CHECK de forma y pareja | Parte nacional; la pareja será necesaria si sustenta el contacto responsable para citar. |
| `issuing_country` | `text` | No | Nulo | CHECK de país y conjunto | País emisor del documento opcional, según §2.6; admite Venezuela y otros países. |
| `document_type` | `text` | No | Nulo | CHECK de conjunto | `national_id` o `passport` propios del adulto, según el país emisor. |
| `document_number` | `text` | No | Nulo | CHECK de conjunto | Número propio, no el identificador del menor. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación del contacto. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `id`; UQ `(account_id, id)` como destino de FK que impide cruzar cuentas; FK `account_id` a `accounts.id`. `issuing_country`, `document_type` y `document_number` son todos nulos o todos presentes; tipo y número usan la comparación exacta de §4.2. La pareja telefónica cumple §2.6. El país del documento no se toma del teléfono ni de la cuenta. No se impone unicidad global a los documentos, nombres o teléfonos del contacto: no se usa esta tabla como registro global de identidad.

**Índices:** PK; UQ compuesta; B-tree `(account_id, status)` para contactos de la cuenta. La reutilización consciente de un contacto evita copiarlo por cada hijo; una coincidencia de teléfono no une adultos automáticamente.

**Cambios y conservación:** el contacto pertenece a una sola cuenta y no se traslada cambiando `account_id`. Su edición afecta a sus vínculos dentro de esa cuenta. No se sincronizan sus datos con otra consulta ni con una ficha propia que esa persona pueda tener como paciente. Desactivar conserva relaciones y sus comprobaciones; no los elimina en cascada.

### 4.5 `patient_contact_relationships`

**Propietario:** Vínculos de pacientes de la cuenta. **Ámbito:** por cuenta. Separa relación declarada, función de contacto y comprobación de representación. No concede permisos al Hub ni acceso a información clínica.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK | Cuenta del vínculo. |
| `patient_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK | Paciente de esa cuenta. |
| `contact_person_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK | Contacto de la misma cuenta. |
| `relationship_kind` | `text` | Sí | Sin valor por defecto | CHECK | `mother`, `father`, `guardian` u `other`; vínculo declarado, no tutela probada. |
| `is_responsible_contact` | `boolean` | Sí | Falso | Ninguna | Función administrativa de contacto responsable para citas. |
| `representation_status` | `text` | Sí | `unverified` | CHECK | `unverified` o `verified`; no equivale a permiso de acceso. |
| `verified_at` | `timestamptz` | No | Nulo | CHECK de pareja; CHECK finito | Constancia de comprobación de representación, si la hubo. |
| `verified_by_user_id` | `uuid` | No | Nulo | FK compuesta; CHECK de pareja | Persona perteneciente a esta cuenta que dejó constancia. |
| `valid_from` | `timestamptz` | Sí | Sin valor por defecto | CHECK temporal; CHECK finito | Inicio de vigencia declarado para el vínculo. |
| `valid_until` | `timestamptz` | No | Nulo | CHECK temporal; CHECK finito | Fin exclusivo; nulo significa sin fin definido. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`; conserva la fila al terminar el vínculo. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación del registro. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `(account_id, patient_id, contact_person_id)`; FK `(account_id, patient_id)` a `account_patients`; FK `(account_id, contact_person_id)` a `contact_people.(account_id, id)`; FK opcional `(account_id, verified_by_user_id)` a `account_memberships`. La última usa la nulabilidad deliberada del verificador: sin comprobación no exige verificador; con valor debe pertenecer a la cuenta correcta.

`verified` exige las dos marcas de comprobación y `unverified` exige ambas nulas. Una relación que termina se desactiva o cierra su vigencia, conservando una comprobación anterior; no se borra esa evidencia cambiando a no verificada. Si `valid_until` existe, supera `valid_from`; su intervalo es cerrado al inicio y abierto al final. Cuando existe, `verified_at` queda entre creación y última actualización. Las validaciones no prueban por sí solas la validez legal de la representación.

**Conservación aceptada en la revisión 0.9:** las marcas `verified_at` y `verified_by_user_id` se asignan únicamente al pasar de `unverified` a `verified`; desde entonces ambas quedan inmutables y no se vuelve a `unverified`. El control propuesto compara los valores anteriores y nuevos, además de comprobar su pareja y finitud. Desactivar o cerrar la vigencia conserva las marcas. Reactivar no cambia fecha ni autor y no equivale a una nueva comprobación: requiere revisar vigencia y alcance actuales. Una comprobación que sustituya la anterior necesita un diseño que conserve ambas; no se habilita sobrescribir la constancia ni se añade ahora un historial jurídico. Esta regla no concede acceso ni convierte la comprobación en prueba legal permanente.

**Índices:** PK para contactos por paciente/cuenta; B-tree `(account_id, contact_person_id, patient_id)` para pacientes de un contacto y su FK; B-tree `(account_id, verified_by_user_id)` para la referencia del verificador. No se exige un único responsable: varios contactos pueden cumplir esa función. No se crea un índice cuya pertenencia dependa de la hora actual.

**Cambios y conservación:** los extremos no cambian de persona ni cuenta. Estado y vigencia conservan la relación al terminarla. La propuesta mantiene una fila por vínculo, no un historial jurídico completo de cada cambio. Tutela, prueba documental, concesiones del Hub y cambios de acceso por edad necesitan su propio diseño; no se simulan mediante `relationship_kind`.

### 4.6 Referencias y cardinalidades

Las FK F08–F15 tienen tipos compatibles y eliminación/cambio de identidad RESTRICT. No se borra una identidad, ficha, contacto o pertenencia referenciada para ocultar un error de identificación.

| Referencia | Origen → destino | Comprobación |
|---|---|---|
| F08 | `patient_identifiers.patient_id` → `patients.id` | El documento se atribuye a una identidad existente. |
| F09 | `patient_identifiers.verified_by_user_id` → `app_users.id` | Existe el autor de la constancia, si se registró. |
| F10 | `account_patients.account_id` → `accounts.id` | La ficha pertenece a una cuenta existente. |
| F11 | `account_patients.patient_id` → `patients.id` | La ficha conserva una identidad existente. |
| F12 | `contact_people.account_id` → `accounts.id` | El contacto pertenece a una cuenta existente. |
| F13 | `patient_contact_relationships.(account_id, patient_id)` → `account_patients.(account_id, patient_id)` | Existe esa ficha en esa cuenta. |
| F14 | `patient_contact_relationships.(account_id, contact_person_id)` → `contact_people.(account_id, id)` | Contacto y ficha pertenecen a la misma cuenta. |
| F15 | `patient_contact_relationships.(account_id, verified_by_user_id)` → `account_memberships.(account_id, user_id)` | El autor pertenece a esa cuenta; columna de verificador opcional. |

| Relación | Cardinalidad | Condición |
|---|---|---|
| Paciente → documentos | Cero o muchos | El menor puede no tener documento propio; cada documento apunta a un paciente. |
| Paciente → fichas por cuenta | Cero o muchas | Una ficha por pareja cuenta/paciente. Una identidad en revisión puede aún no tener ficha. |
| Cuenta → fichas / contactos | Cero o muchas | No se copian por pertenecer a otra cuenta. |
| Ficha → vínculos de contacto | Cero o muchos | Para completar la excepción de menor se necesita al menos un responsable vigente con teléfono. |
| Contacto → vínculos de pacientes | Cero o muchos | Permite hermanos con el mismo contacto. |
| Usuario / pertenencia → constancias | Cero o muchas | El verificador es opcional hasta que se deja constancia; su existencia no acredita permisos. |

### 4.7 Completitud e identificación

Se propone el siguiente resultado de integridad, con control diferido de existencia y estado de documentos y contactos para las fichas que deban seguir completas. Ese control de integridad no exige ver físicamente un documento. Completitud, actividad y comprobación documental son conceptos separados. La fecha de nacimiento, vigencia y condición de menor se revalidan al citar; no se consideran ciertas para siempre por el estado `complete`.

| Situación | Requisitos / resultado propuesto |
|---|---|
| Ficha `draft` | Permite datos incompletos; mantiene cuenta, identidad y valores ya registrados. No habilita una cita nueva por estar activa. |
| Ficha `complete`, base `own_document` | Nombre y al menos un documento propio registrado con país, tipo y número, en `declared` o `verified`; teléfono propio o contacto responsable activo con teléfono. `invalidated` no sirve como base. Admitir contacto en vez de teléfono propio evita exigir móvil personal a un menor que sí tenga cédula. |
| Ficha `complete`, base `minor_without_document` | Nombre, nacimiento y vínculo responsable vigente, activo y con contacto activo que tenga teléfono. No exige documento del menor ni exige convertir al adulto en paciente. |
| Se añade documento propio al menor | Se conserva `patients.id`; la ficha puede pasar a `own_document` con los datos registrados, aunque sigan en `declared`. No cambian por sí solas las fichas de otras cuentas. |
| Se invalida el único documento o se retira el único contacto requerido | Antes de persistir el cambio, las fichas afectadas deben dejar de estar completas o satisfacer otra base válida. No se mantienen completas por una FK que solo prueba existencia. |
| Documento declarado sin inspección física | Permite completar `own_document` y agendar si se cumplen nombre, teléfono o contacto y demás reglas operativas. No se exige una comprobación posterior por el hecho de reservar. |
| Se verifica después un documento ya registrado | No cambia por sí solo la completitud, el estado ni el intervalo de sus citas; conserva la identidad y la reserva existente. |
| Dos pacientes declaran el mismo documento | Se mantiene la coincidencia por revisar; solo una identidad puede tener la clave verificada. No se fusionan por una declaración ni se revela información ajena. |

El control entre tablas se propone como integridad diferida coordinada por identidad y ficha, incluyendo las escrituras que retiran documentos o contactos. No se da por cumplido con una consulta previa aislada. Que `verified_by_user_id` exista no concede derecho a comprobar representación o identidad: esa autorización no forma parte de este esquema documental.

La búsqueda de coincidencias se limita a identificación administrativa. No devuelve por este hecho nombre, teléfono, nacimiento, consultas visitadas ni vínculos de otra cuenta. Se necesita un recorrido autorizado de comprobación antes de atribuir una ficha a una identidad ya existente. La unicidad técnica no prueba que el documento pertenezca a quien lo declara.

### 4.8 Diagrama de pacientes y contactos

Incluye las cinco tablas nuevas y los extremos ya definidos que necesitan. Las marcas de UQ parcial/compuesta se explican en el diccionario; las columnas `text` con varios estados no son nuevos tipos de PostgreSQL.

```mermaid
erDiagram
    direction LR
    ACCOUNTS ||--o{ ACCOUNT_PATIENTS : keeps
    PATIENTS ||--o{ ACCOUNT_PATIENTS : has_record
    PATIENTS ||--o{ PATIENT_IDENTIFIERS : identified_by
    APP_USERS o|--o{ PATIENT_IDENTIFIERS : verifies
    ACCOUNTS ||--o{ CONTACT_PEOPLE : keeps_contact
    ACCOUNT_PATIENTS ||--o{ PATIENT_CONTACT_RELATIONSHIPS : relates
    CONTACT_PEOPLE ||--o{ PATIENT_CONTACT_RELATIONSHIPS : supports
    ACCOUNT_MEMBERSHIPS o|--o{ PATIENT_CONTACT_RELATIONSHIPS : verifies

    PATIENTS {
        uuid id PK
        timestamptz created_at
        timestamptz updated_at
    }
    PATIENT_IDENTIFIERS {
        uuid id PK
        uuid patient_id FK
        text issuing_country
        text document_type
        text document_number
        text verification_status
        timestamptz verified_at
        uuid verified_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    ACCOUNT_PATIENTS {
        uuid account_id PK,FK
        uuid patient_id PK,FK
        text full_name
        date birth_date
        text phone_code
        text phone
        text identification_basis
        text completion_status
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    CONTACT_PEOPLE {
        uuid id PK
        uuid account_id FK
        text full_name
        text phone_code
        text phone
        text issuing_country
        text document_type
        text document_number
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    PATIENT_CONTACT_RELATIONSHIPS {
        uuid account_id PK,FK
        uuid patient_id PK,FK
        uuid contact_person_id PK,FK
        text relationship_kind
        boolean is_responsible_contact
        text representation_status
        timestamptz verified_at
        uuid verified_by_user_id FK
        timestamptz valid_from
        timestamptz valid_until
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
```

Las cajas de `ACCOUNTS`, `APP_USERS` y `ACCOUNT_MEMBERSHIPS` solo indican extremos existentes; sus columnas están en §3 y no se duplican aquí. Las relaciones de verificación permiten cero o un verificador por fila. No representan acceso a la ficha.

### 4.9 Casos ficticios y revisión C02

| Caso | Resultado que debe representar el esquema |
|---|---|
| Misma persona en consulta de Ana y otra clínica | Una identidad en `patients`, dos fichas en `account_patients`; nombres/contactos por cuenta sin acceso cruzado. |
| Hermanos sin documento con su madre Marta | Dos identidades de paciente, dos fichas, un contacto de Marta en esa cuenta y dos vínculos; el documento de Marta no aparece como identificador de los hijos. |
| Uno de los hermanos obtiene cédula | Se añade su documento y se revisa su ficha; mantiene identidad y citas, sin tocar a su hermano. |
| Ficha sin nombre o sin datos suficientes para una base de identificación | Persiste como `draft`; se completa después sin crear otra identidad por cada edición. Un documento declarado no obliga a dejarla en borrador. |
| Dos personas comparten teléfono y apellido | No se unen por esa coincidencia. |
| Paciente con pasaporte extranjero | `issuing_country` registra el país emisor y `document_type` vale `passport`; no se exige que el emisor sea `VE`. |
| Dos ID nacionales con el mismo número, emitidos por países distintos | Pueden coexistir verificados; la clave incluye país, tipo y número. Una coincidencia de esos tres datos exige revisión antes de atribuir otra identidad. |
| Contacto extranjero de un menor | Su propio país emisor, tipo y número permanecen en `contact_people`; no identifican al menor. |
| Ficha o contacto sin teléfono | `phone_code` y `phone` quedan nulos; solo uno presente es inválido. Para citar mediante ese responsable se exige la pareja. |
| Cambiar país, tipo o número de un documento ya verificado | Se rechaza la edición; la comprobación no puede atribuirse a otra terna. |
| Corregir el número tras verificar | Conserva e invalida el registro previo; crea otro declarado, suficiente para `own_document` si conserva los demás requisitos. Solo una nueva comprobación permite marcar el nuevo registro como verificado. |
| Reactivar un documento invalidado o borrar sus marcas de verificación | Se rechaza; no se reutiliza la fila para evitar una nueva comprobación. |
| Nacimiento o marca de verificación con `-infinity` | Se rechaza por finitud; un fin de vigencia abierto usa nulo, no infinito. |
| Paciente dicta su documento por teléfono | Registra país, tipo y número como `declared` y permite agendar con ficha completa; no exige inspección física ni cambia a verificado por reservar. |
| Se declara por error un documento que ya está verificado para otra identidad | Conflicto de identificación por revisar; no copia ficha ni confirma una unión. |
| Se desactiva un contacto con representación verificada | Se conserva la constancia; deja de servir como vínculo operativo. No se revoca o concede por ello un acceso del Hub diseñado aparte. |

En C02 se revisaron y aceptaron para esta primera versión las propuestas de separar documento declarado/verificado; guardar datos administrativos por cuenta; completar una ficha con contacto responsable en lugar de teléfono propio; constancias de representación sin almacenar archivos; controles diferidos de completitud. Los procedimientos de verificación y el tratamiento legal por edad siguen pendientes. La revisión 0.7 permite agendar con documento declarado. La revisión del 2026-10-24 define la separación de indicativo/número y el país emisor extranjero; la normalización y validación por país aún requieren reglas específicas.

## 5. Servicios y agenda

**Estado del grupo:** revisado y aceptado en C02 el 2026-10-23. El intervalo real de cita y su historial se definen en §6; este grupo no demuestra por sí solo la prevención de reservas simultáneas.

### 5.1 `services`

**Propietario:** Servicios del profesional. **Ámbito:** por profesional. Describe su catálogo propio de servicios que se pueden reservar, sin campos de tratamiento o datos clínicos. El profesional elige mediante §5.2 en qué cuentas ofrece cada servicio; no necesita copiarlo por clínica.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; parte de UQ de referencia; CHECK UUIDv7 | Identidad estable del servicio. |
| `professional_id` | `uuid` | Sí | Sin valor por defecto | FK; parte de UQ de referencia | Profesional propietario del catálogo. |
| `name` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre administrativo del servicio del profesional. |
| `default_duration_minutes` | `integer` | Sí | Sin valor por defecto | CHECK 1–1440 | Duración base en minutos enteros según D09, usada cuando la oferta no fija otra. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive` para el servicio del profesional. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación del servicio. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio del catálogo. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `id`; UQ `(professional_id, id)` para comprobar propiedad en las ofertas; FK `professional_id` a `professionals.id`. La UQ también se deduce de la PK, pero se declara como destino compuesto de F18. Duración entera mayor que cero. D09 y §9.1 fijan para esta etapa 1–1440 minutos enteros; no es un límite clínico ni una regla de tratamiento. El nombre no es un identificador único: dos profesionales pueden llamar igual a sus servicios sin compartir su propiedad.

**Índices:** PK; UQ compuesta; B-tree `(professional_id, status)` para el catálogo activo o inactivo del profesional. No se indexan precios, especialidades o campos futuros inexistentes.

**Cambios y conservación:** `professional_id` es estable: no se transfiere un servicio a otro profesional. Cambiar nombre o duración base modifica el catálogo propio, sin recalcular citas existentes. Las ofertas sin ajuste usan la nueva base en reservas futuras; las que tienen ajuste mantienen el suyo. Desactivar impide nuevas reservas del servicio en todas sus ofertas, sin cancelar las existentes. Una cuenta consulta los servicios ofrecidos allí mediante §5.2; una pertenencia no concede acceso al catálogo completo ni permite editarlo por sí sola.

### 5.2 `professional_services`

**Propietario:** Ofertas de servicios en la cuenta. **Ámbito:** por cuenta y profesional. Indica dónde ofrece el profesional un servicio de su catálogo y permite ajustar allí su duración habitual.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK | Cuenta donde se ofrece el servicio. |
| `professional_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK | Profesional que pertenece a esa cuenta y posee el servicio. |
| `service_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK | Servicio del catálogo de ese mismo profesional. |
| `duration_minutes_override` | `integer` | No | Nulo | CHECK 1–1440 si presente | Duración habitual de esta oferta; nulo usa la duración base del servicio. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive` solo para esta oferta. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación de la oferta. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio de la oferta. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `(account_id, professional_id, service_id)`; FK `(account_id, professional_id)` a `account_professionals`; FK `(professional_id, service_id)` a `services.(professional_id, id)`. Juntas exigen que quien ofrece el servicio pertenezca a la cuenta y sea su propietario. No basta con que existan por separado profesional y servicio. Las columnas obligatorias no dejan una referencia compuesta parcialmente nula. Si existe `duration_minutes_override`, es un entero entre 1 y 1440 según D09; cero no significa usar la base.

**Índices:** PK para ofertas por cuenta/profesional; B-tree `(professional_id, service_id, account_id)` para las cuentas donde se ofrece el servicio y su FK de propiedad. No hay unicidad sobre servicio o profesional por separado: un profesional puede ofrecer varios servicios y el mismo servicio puede ofrecerse en varias cuentas.

**Duración de referencia:** se usa `duration_minutes_override` cuando existe y, en caso contrario, `services.default_duration_minutes`. Esa duración se resuelve al crear la cita y se conserva como `offered_duration_minutes_snapshot`; no se guarda otra columna editable con el valor calculado en la oferta. El intervalo real de la cita puede diferir de esa referencia.

**Cambios y conservación:** los extremos de la oferta son estables. Inactivarla impide nuevas reservas en esa cuenta, sin retirar el servicio de otras ni borrar citas. La actividad efectiva requiere cuenta, usuario, pertenencia, perfil, vinculación, servicio y oferta activos. Cambiar o retirar el ajuste no recalcula citas existentes; solo cambia la referencia para reservas futuras. La cuenta puede ajustar la oferta dentro de sus permisos, sin cambiar por ello el catálogo propio del profesional.

### 5.3 `schedule_rules`

**Propietario:** Agenda. **Ámbito:** profesional dentro de una cuenta. Representa un intervalo habitual de un día de la semana, en la zona de la cuenta. Una jornada partida usa varias filas.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; CHECK UUIDv7 | Identidad de la regla. |
| `account_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK/UQ | Cuenta de la regla. |
| `professional_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK/UQ | Profesional cuyo horario describe. |
| `iso_weekday` | `smallint` | Sí | Sin valor por defecto | CHECK; parte de UQ | Día ISO: 1 lunes, hasta 7 domingo. |
| `local_start_minute` | `smallint` | Sí | Sin valor por defecto | CHECK; parte de UQ | Inicio local en minutos desde medianoche, entre 0 y 1439. |
| `local_end_minute` | `smallint` | Sí | Sin valor por defecto | CHECK; parte de UQ | Fin local exclusivo entre 1 y 1440, mayor que inicio; 1440 es medianoche del día siguiente. |
| `valid_from` | `date` | Sí | Sin valor por defecto | CHECK; parte de UQ; CHECK finito | Primer día incluido de vigencia. |
| `valid_until` | `date` | No | Nulo | CHECK; parte de UQ; CHECK finito | Último día incluido; nulo si no se define fin. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación de la regla. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `id`; FK `(account_id, professional_id)` a `account_professionals`. Día entre 1 y 7; inicio entre 0 y 1439, fin entre 1 y 1440 e inicio menor que fin; si hay `valid_until`, no precede a `valid_from`. Las fechas de vigencia son finitas; no se usa un valor infinito como segundo modo de expresar fin abierto.

Se propone UQ `(account_id, professional_id, iso_weekday, local_start_minute, local_end_minute, valid_from, valid_until)` tratando dos nulos de `valid_until` como iguales. Esto evita duplicar exactamente una regla abierta. No prohíbe que distintos intervalos de disponibilidad se solapen; su unión se calcula sin producir dos reservas. Unicidad con nulos no distintos es una propiedad explícita de esta propuesta, no el comportamiento ordinario de UQ. Fuente: [unicidad y nulos en PostgreSQL](https://www.postgresql.org/docs/18/ddl-constraints.html#DDL-CONSTRAINTS-UNIQUE-CONSTRAINTS).

**Índices:** PK; UQ compuesta, que también sirve al origen de FK y búsqueda por cuenta/profesional/día. B-tree `(professional_id, account_id, iso_weekday)` para vista conjunta del profesional en sus cuentas. La conveniencia de índices temporales adicionales necesita consultas y mediciones posteriores.

**Cambios y conservación:** desactivar conserva la regla. Cambiar fechas u horas no mueve citas ni reserva intervalos. Una regla que cruza medianoche se expresa en dos días; usa 1440 como fin del primer día y 0 como inicio del siguiente, sin intervalos de duración cero. La precisión de estas reglas es de minutos. No se guarda una lista ilimitada de eventos futuros por cada repetición.

### 5.4 `schedule_exceptions`

**Propietario:** Agenda. **Ámbito:** profesional dentro de una cuenta, en una fecha local. Sustituye el horario habitual de ese día; no añade un segundo horario a la regla habitual.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; CHECK UUIDv7 | Identidad de la excepción. |
| `account_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK/UQ | Cuenta afectada. |
| `professional_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK/UQ | Profesional afectado. |
| `local_date` | `date` | Sí | Sin valor por defecto | UQ compuesta; CHECK finito | Fecha finita en la zona de la cuenta. |
| `kind` | `text` | Sí | Sin valor por defecto | CHECK | `closed` o `replacement`. |
| `local_start_minute` | `smallint` | No | Nulo | CHECK condicional | Inicio local del reemplazo en minutos desde medianoche, entre 0 y 1439. |
| `local_end_minute` | `smallint` | No | Nulo | CHECK condicional | Fin local exclusivo entre 1 y 1440; 1440 es medianoche del día siguiente. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación de la excepción. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `id`; UQ `(account_id, professional_id, local_date)`; FK `(account_id, professional_id)` a `account_professionals`. `closed` exige ambos extremos nulos; `replacement` exige ambos no nulos, inicio entre 0 y 1439, fin entre 1 y 1440 e inicio menor que fin. Su precisión es de minutos. Una fila inactiva no reemplaza el horario y se reutiliza si se revisa esa misma fecha.

La primera propuesta admite un solo intervalo de reemplazo por día. Una pausa dentro de ese intervalo se representa mediante un bloqueo de esa cuenta, sin crear dos excepciones incompatibles. Ampliar el modelo a varios intervalos de reemplazo independientes requeriría una relación de detalle; no se añade sin necesidad validada.

**Índices:** PK; UQ compuesta para excepción de cuenta/profesional/fecha y su FK. B-tree `(professional_id, local_date, account_id)` para la vista del profesional entre cuentas.

**Cambios y conservación:** inactivar permite volver al horario habitual para ese día, sujeto a la integridad de reservas existentes. Cambiar una excepción no cambia el estado ni el intervalo de las citas. No se usa esta fila como registro de vacaciones globales; esos intervalos corresponden a `schedule_blocks`.

### 5.5 `schedule_blocks`

**Propietario:** Agenda del profesional. **Ámbito:** global del profesional o limitado a una cuenta. Representa una indisponibilidad concreta, incluidas vacaciones; sus instantes son absolutos.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; CHECK UUIDv7 | Identidad del bloqueo. |
| `professional_id` | `uuid` | Sí | Sin valor por defecto | FK; parte de FK compuesta | Profesional cuya disponibilidad limita. |
| `account_id` | `uuid` | No | Nulo | Parte de FK compuesta | Nulo: todas sus cuentas. Valor: solo esa cuenta. |
| `starts_at` | `timestamptz` | Sí | Sin valor por defecto | CHECK temporal; CHECK finito | Inicio absoluto incluido y finito. |
| `ends_at` | `timestamptz` | Sí | Sin valor por defecto | CHECK temporal; CHECK finito | Fin absoluto exclusivo y finito, posterior al inicio. |
| `reason_code` | `text` | Sí | Sin valor por defecto | CHECK | `vacation`, `administrative` u `unavailable`; sin notas clínicas. |
| `status` | `text` | Sí | `active` | CHECK | `active` o `inactive`. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación del bloqueo. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio. |
| `version` | `integer` | Sí | 1 | CHECK positivo | Versión autoritativa de esta fila para aceptación optimista; no se deriva de updated_at. |

**Claves y restricciones:** PK `id`; FK obligatoria `professional_id` a `professionals.id`; FK opcional `(account_id, professional_id)` a `account_professionals`. La nulabilidad de cuenta es intencional: con cuenta nula no se comprueba esa FK compuesta, pero la FK al profesional sigue siendo obligatoria. Con cuenta presente se exige su vinculación a ese mismo profesional. Inicio anterior al fin; no se permiten intervalos vacíos.

**Índices:** PK; B-tree `(professional_id, starts_at)` para bloqueos de la persona y la FK global; B-tree `(account_id, professional_id, starts_at)` para bloqueos de una cuenta y su FK compuesta. No se impide que dos bloqueos se solapen: restan disponibilidad, no crean dos reservas incompatibles. No se confunde el índice de búsqueda con una exclusión de citas.

**Cambios y conservación:** inactivar conserva el registro. Las vacaciones de toda la actividad se expresan con cuenta nula; un cierre limitado a una cuenta no impide por sí solo atender en otra. Ni crear ni retirar un bloqueo cancela o reprograma citas automáticamente. El motivo de un bloqueo global no se convierte en información visible a todas las cuentas por tener una identidad profesional común.

### 5.6 Referencias y cardinalidades

F16–F22 continúan la numeración de §4.6. Eliminación/cambio de identidades: RESTRICT en todos los casos. No se eliminan servicios o vinculaciones que conserven referencias.

| Referencia | Origen → destino | Comprobación |
|---|---|---|
| F16 | `services.professional_id` → `professionals.id` | El catálogo pertenece a ese profesional. |
| F17 | `professional_services.(account_id, professional_id)` → `account_professionals.(account_id, professional_id)` | El profesional pertenece a esa cuenta. |
| F18 | `professional_services.(professional_id, service_id)` → `services.(professional_id, id)` | El servicio pertenece al mismo profesional de la oferta. |
| F19 | `schedule_rules.(account_id, professional_id)` → `account_professionals.(account_id, professional_id)` | La regla habitual corresponde a esa vinculación. |
| F20 | `schedule_exceptions.(account_id, professional_id)` → `account_professionals.(account_id, professional_id)` | La excepción corresponde a esa vinculación. |
| F21 | `schedule_blocks.professional_id` → `professionals.id` | Todo bloqueo identifica a un profesional, incluso sin cuenta. |
| F22 | `schedule_blocks.(account_id, professional_id)` → `account_professionals.(account_id, professional_id)` | Si se limita a una cuenta, debe existir esa vinculación. |

| Relación | Cardinalidad | Condición |
|---|---|---|
| Profesional → servicios propios | Cero o muchos | Cada servicio tiene exactamente un profesional propietario. |
| Vinculación profesional → ofertas de servicio | Cero o muchas | Una por servicio propio en esa cuenta; la vinculación no incorpora todo el catálogo automáticamente. |
| Servicio → ofertas en cuentas | Cero o muchas | Siempre del mismo profesional; cada oferta tiene su cuenta y puede ajustar la duración base. |
| Vinculación profesional → reglas / excepciones | Cero o muchas | Una excepción por fecha; varias reglas semanales. |
| Profesional → bloqueos | Cero o muchos | Profesional obligatorio en cada bloqueo. |
| Vinculación profesional → bloqueos limitados | Cero o muchos | Cada bloqueo tiene cero o una cuenta; sin cuenta afecta toda su actividad. |

### 5.7 Lectura de disponibilidad e integridad pendiente con Citas

La propuesta calcula disponibilidad por profesional, cuenta y fecha, sin otra tabla de huecos que compita con las reservas:

1. Toma los intervalos habituales activos aplicables al día y a su vigencia; une los solapados.
2. Si hay una excepción activa de esa fecha, usa el cierre o el reemplazo en lugar de los intervalos habituales.
3. Combina los minutos desde medianoche con la fecha local: 1440 designa medianoche del día siguiente, no sumar 24 horas fijas a un instante UTC. Convierte los extremos locales usando la fecha y zona de esa cuenta. Una hora ambigua o inexistente requiere una resolución explícita antes de aceptar un instante; no se presupone un desplazamiento UTC fijo.
4. Resta bloqueos activos del profesional con alcance global o de esa cuenta.
5. Resta las citas incompatibles del mismo profesional en cualquiera de sus cuentas, según los estados y reservas de §6.3.

Los intervalos horarios y de bloqueo incluyen inicio y excluyen fin: terminar a las 10:00 no invade por sí solo un intervalo que empieza a las 10:00. Las fechas de vigencia semanal incluyen ambos días extremos, como indica su diccionario. No son dos convenciones temporales intercambiables.

**Regla aceptada en C02:** un cambio de horario, zona, excepción o bloqueo que vuelva incompatible una cita aceptada debe rechazarse hasta una resolución explícita de esa cita. No mueve ni cancela reservas por su cuenta. La garantía debe cubrir también la carrera entre esa modificación y una nueva reserva; Su protección conjunta con Citas se describe en §6.4. Las FK de este grupo no la prueban.

Tampoco basta con que una vinculación o servicio existan para reservar: deben encontrarse operativos junto a la cuenta y sus relaciones. Desactivar un catálogo o profesional no borra citas ya aceptadas. Las decisiones de cancelación o reprogramación continúan como operaciones propias de Citas.

El calendario de una cuenta reúne sus profesionales, reglas, excepciones, bloqueos pertinentes y citas autorizadas. El calendario del profesional reúne su actividad entre cuentas. Son vistas de los mismos datos; no se duplican eventos ni se concede acceso a nombres de pacientes o motivos ajenos por comprobar que está ocupado.

### 5.8 Diagrama de servicios, agenda y citas

Diagrama del tercer grupo, ampliado con Citas e historial de §6. Las cajas sin atributos remiten a sus diccionarios en §§3–4. Los atributos de los siete modelos de este grupo coinciden con sus tablas físicas.

```mermaid
erDiagram
    direction LR
    PROFESSIONALS ||--o{ SERVICES : owns_catalog
    ACCOUNT_PROFESSIONALS ||--o{ PROFESSIONAL_SERVICES : offers
    SERVICES ||--o{ PROFESSIONAL_SERVICES : offered_in
    ACCOUNT_PROFESSIONALS ||--o{ SCHEDULE_RULES : has_rules
    ACCOUNT_PROFESSIONALS ||--o{ SCHEDULE_EXCEPTIONS : has_exceptions
    PROFESSIONALS ||--o{ SCHEDULE_BLOCKS : blocked_by
    ACCOUNT_PROFESSIONALS o|--o{ SCHEDULE_BLOCKS : limits_to_account
    ACCOUNT_PATIENTS ||--o{ APPOINTMENTS : books
    PROFESSIONAL_SERVICES ||--o{ APPOINTMENTS : selected_offer
    PATIENT_CONTACT_RELATIONSHIPS o|--o{ APPOINTMENTS : responsible_for
    APPOINTMENTS ||--|{ APPOINTMENT_HISTORIES : has_versions
    ACCOUNT_MEMBERSHIPS o|--o{ APPOINTMENT_HISTORIES : actor_staff
    CONTACT_PEOPLE o|--o{ APPOINTMENT_HISTORIES : actor_contact

    SERVICES {
        uuid id PK
        uuid professional_id FK
        text name
        integer default_duration_minutes
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    PROFESSIONAL_SERVICES {
        uuid account_id PK,FK
        uuid professional_id PK,FK
        uuid service_id PK,FK
        integer duration_minutes_override
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    SCHEDULE_RULES {
        uuid id PK
        uuid account_id FK
        uuid professional_id FK
        smallint iso_weekday
        smallint local_start_minute
        smallint local_end_minute
        date valid_from
        date valid_until
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    SCHEDULE_EXCEPTIONS {
        uuid id PK
        uuid account_id FK
        uuid professional_id FK
        date local_date
        text kind
        smallint local_start_minute
        smallint local_end_minute
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    SCHEDULE_BLOCKS {
        uuid id PK
        uuid professional_id FK
        uuid account_id FK
        timestamptz starts_at
        timestamptz ends_at
        text reason_code
        text status
        timestamptz created_at
        timestamptz updated_at
        integer version
    }
    APPOINTMENTS {
        uuid id PK,FK
        uuid account_id FK
        uuid patient_id FK
        uuid professional_id FK
        uuid service_id FK
        uuid responsible_contact_id FK
        timestamptz starts_at
        timestamptz ends_at
        text status
        timestamptz confirmed_at
        integer version FK
        text service_name_snapshot
        integer offered_duration_minutes_snapshot
        text professional_name_snapshot
        text location_name_snapshot
        text location_address_snapshot
        text location_country_snapshot
        text location_state_snapshot
        text location_city_snapshot
        text time_zone_snapshot
        timestamptz created_at
        timestamptz updated_at
    }
    APPOINTMENT_HISTORIES {
        uuid appointment_id PK,FK
        integer version PK
        uuid account_id FK
        text action
        text status
        timestamptz starts_at
        timestamptz ends_at
        timestamptz confirmed_at
        uuid responsible_contact_id FK
        text service_name_snapshot
        integer offered_duration_minutes_snapshot
        text professional_name_snapshot
        text location_name_snapshot
        text location_address_snapshot
        text location_country_snapshot
        text location_state_snapshot
        text location_city_snapshot
        text time_zone_snapshot
        text actor_kind
        uuid actor_user_id FK
        uuid actor_contact_person_id FK
        text change_reason
        timestamptz changed_at
    }
```

Los extremos locales del diagrama usan `smallint` en minutos desde medianoche, con los límites del diccionario. La cuenta opcional del bloqueo expresa su alcance, no un profesional opcional. Su FK global conserva siempre la identidad de la persona. La referencia de la cita a su entrada actual se describe como F26; no se dibuja otra línea paralela a la historia. La referencia histórica al contacto conservado F28 se detalla en §6.6; la línea de contacto del diagrama muestra solo el actor de tipo contacto, F30.

### 5.9 Casos ficticios y revisión C02

| Caso | Resultado que debe representar el esquema |
|---|---|
| Servicio de 30 minutos, cita acordada de 45, catálogo cambia a 20 | Solo cambia el valor por defecto; la cita de §6 conserva los 45 minutos aceptados. |
| Ana ofrece el mismo servicio en su consulta y en una clínica | Un servicio de Ana y dos ofertas, cada una con su cuenta; no duplica el catálogo. |
| Servicio base de 30, oferta sin ajuste y oferta de 45 | La primera usa 30 y la segunda 45; una cita conserva la referencia de su oferta y su intervalo real. |
| Se cambia la base a 20 o se retira el ajuste | Solo afecta referencias de reservas futuras; las citas e historias previas conservan lo acordado. |
| Otro profesional intenta ofrecer el servicio de Ana | F18 rechaza la pareja de propietario y servicio, aunque ambos pertenezcan a la clínica. |
| Horario de lunes en dos tramos | Dos reglas del mismo profesional/cuenta/día; no dos calendarios con citas copiadas. |
| Un lunes de atención especial | Una excepción `replacement` sustituye todos los tramos habituales de esa fecha; una pausa se resta mediante bloqueo. |
| Cierre de una clínica | Excepción `closed` de esa cuenta; no modifica horarios de la consulta independiente. |
| Vacaciones de Ana | Un bloqueo global con `account_id` nulo afecta todas sus cuentas; el motivo no se publica a todas ellas. |
| Bloqueo limitado a la clínica | No permite reservar allí ese intervalo, pero no cierra por sí solo la consulta independiente. |
| Horarios disponibles en dos cuentas al mismo tiempo | Son posibilidades de atención; aceptar dos citas solapadas para Ana seguirá prohibido. La exclusión y su alcance se definen en §6.3. |
| Cambio de horario o vacaciones sobre una cita aceptada | Propuesta: rechazar el cambio incompatible hasta resolver la cita expresamente; no cancelarla en silencio. |

En C02 se revisaron y aceptaron para esta primera versión la separación entre reglas, excepción diaria y bloqueo; un solo intervalo de reemplazo por día; bloqueo global o por cuenta; duración positiva en minutos sin máximo todavía fijado; y rechazo de cambios de agenda incompatibles con reservas existentes. Los estados ocupantes y la protección conjunta se definen en §6. La duración al reprogramar sigue la propuesta de §6.5; las garantías no se presentan como comprobadas por ejecución.

## 6. Citas e historial

**Estado del grupo:** base aceptada en C03; la revisión 0.6 actualiza la referencia de duración de la oferta y los controles de fechas. Mantiene los estados de negocio de la arquitectura vigente y separa el historial funcional de cualquier auditoría técnica o estado de sincronización, que no se diseñan aquí.

### 6.1 `appointments`

**Propietario:** Citas. **Ámbito:** por cuenta, con ocupación global del profesional. Una fila conserva el estado actual de una cita; una reprogramación mantiene su identidad.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor por defecto | PK; parte de UQ/FK; CHECK UUIDv7 | Identidad estable de la cita. |
| `account_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK/UQ | Cuenta responsable. |
| `patient_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK | Paciente con ficha en esa cuenta. |
| `professional_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK/exclusión | Profesional cuyo tiempo se reserva en todas sus cuentas. |
| `service_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK | Servicio ofrecido allí por ese profesional. |
| `responsible_contact_id` | `uuid` | No | Nulo | Parte de FK | Contacto elegido para esa cita, si corresponde. |
| `booking_reason` | `text` | No | Nulo | CHECK 1–240 no vacío | Motivo opcional ingresado por el titular al agendar; protegido por permiso de atenciones y ausente en lecturas administrativas. |
| `starts_at` | `timestamptz` | Sí | Sin valor por defecto | CHECK; exclusión; CHECK finito | Inicio absoluto incluido y finito. |
| `ends_at` | `timestamptz` | Sí | Sin valor por defecto | CHECK; exclusión; CHECK finito | Fin absoluto exclusivo y finito, posterior al inicio. |
| `status` | `text` | Sí | `scheduled` | CHECK; exclusión | `scheduled`, `confirmed`, `cancelled`, `completed` o `no_show`. |
| `confirmed_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Confirmación del horario vigente, si existió. |
| `arrival_status` | `text` | Sí | `not_arrived` | CHECK; CHECK matriz; índice parcial | Estado operativo de sala de espera: `not_arrived`, `waiting`, `in_consultation` o `checked_out` (Ola 2). |
| `arrived_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Instante de check-in en sala de espera, si ocurrió. |
| `consultation_started_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Instante de inicio de atención médica, si ocurrió. |
| `checked_out_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Instante de salida/check-out, si ocurrió. |
| `version` | `integer` | Sí | 1 | FK; CHECK positivo | Versión funcional actual; no es una fecha ni se incrementa automáticamente por el tipo. |
| `service_name_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre del servicio acordado, conservado para esta cita. |
| `offered_duration_minutes_snapshot` | `integer` | Sí | Sin valor por defecto | CHECK 1–1440 | Duración de referencia de la oferta al acordar la cita, tras resolver ajuste o base; no es su duración efectiva. |
| `professional_name_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre profesional presentado al acordarla. |
| `location_name_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Lugar de atención comunicado para esa versión. |
| `location_address_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Dirección comunicada para esa versión. |
| `location_country_snapshot` | `text` | Sí | Sin valor por defecto | CHECK de país | Código de país del lugar comunicado, según §2.6; no se completa con un país por defecto. |
| `location_state_snapshot` | `text` | Sí | Sin valor por defecto | CHECK de texto | Estado o división equivalente del lugar comunicado. |
| `location_city_snapshot` | `text` | Sí | Sin valor por defecto | CHECK de texto | Ciudad del lugar comunicado. |
| `time_zone_snapshot` | `text` | Sí | Sin valor por defecto | Regla de zona | Zona de presentación de la cita, conservada como dato administrativo. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación de la cita; coincide con la primera entrada de historial. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal; CHECK finito | Último cambio; coincide con la entrada de su versión actual. |

**Claves y restricciones:** PK `id`; UQ `(account_id, id)` para referencias históricas con cuenta; FK `(account_id, patient_id)` a `account_patients`; FK `(account_id, professional_id, service_id)` a `professional_services`; FK opcional `(account_id, patient_id, responsible_contact_id)` a `patient_contact_relationships`. Una cita no combina una ficha y una oferta de cuentas distintas ni usa el servicio de otro profesional. Las referencias obligatorias son NN; la del responsable admite nulo de forma deliberada.

FK diferida `(account_id, id, version)` a `appointment_histories.(account_id, appointment_id, version)`: la cita y su entrada actual deben existir al cierre. La referencia no prueba por sí sola que estado, intervalo y valores conservados coincidan; §6.4 exige esa igualdad. Inicio menor que fin; versión positiva; duración de referencia conservada positiva; textos requeridos no vacíos; país conservado con forma de §2.6; zona conservada reconocida. Si existe `confirmed_at`, queda entre creación y última actualización. `confirmed` exige confirmación no nula y `scheduled` exige nulo; los estados terminales pueden conservar la confirmación del horario que terminó. `ck_appointments_arrival_timestamps`, `ck_appointments_arrival_bounds` y `ck_appointments_status_arrival_matrix` aseguran coherencia entre `status`, `arrival_status` y los tres instantes operativos (`cancelled | no_show` exigen `not_arrived`; `completed` prohíbe `waiting`).

**Índices:** PK; UQ compuesta; exclusión GiST de §6.3; B-tree `(account_id, starts_at, id)` para calendario de cuenta; B-tree `(professional_id, starts_at, id)` para agenda del profesional; B-tree `(account_id, patient_id, starts_at, id)` para citas actuales y pasadas de esa ficha; B-tree `(account_id, professional_id, service_id)` para la oferta referenciada; B-tree `(account_id, patient_id, responsible_contact_id)` para el vínculo responsable; índice parcial B-tree `ix_appointments_account_active_arrival` sobre `(account_id, arrival_status, starts_at, id) INCLUDE (ends_at) WHERE arrival_status IN ('waiting', 'in_consultation')` para la cola activa del día (permite *Index-Only Scan* en conteos de rango). Son índices propuestos según consultas y referencias, no resultados de rendimiento medidos. La PK por `id` permite encontrar la fila para su FK a la versión actual; no se añade un índice idéntico por cada clave citada.

**Cambios y conservación:** cuenta, paciente, profesional y servicio identifican esta reserva y se mantienen estables en la primera versión. Trasladarla a otra cuenta o cambiar paciente/profesional/servicio requiere un caso específico, no una edición libre de sus FK. Reprogramar mantiene `id`, cambia el intervalo autorizado, pasa a `scheduled` e invalida la confirmación en ese mismo cambio. Cancelar conserva la fila y libera su ocupación; atender o registrar ausencia conserva la reserva histórica. No se elimina una cita para quitar un conflicto ni se borran sus entradas de historial.

Los nueve campos `snapshot` conservan datos administrativos necesarios para entender la cita. Cambiar el catálogo, nombre profesional, dirección, país, estado o ciudad de cuenta no los reemplaza silenciosamente. La duración efectiva se calcula con inicio y fin: no se vuelve a obtener desde el servicio ni desde el ajuste de la oferta. La conservación de nombres y dirección está acotada a la cita y su historial; no incluye datos clínicos ni una copia completa de la ficha del paciente.

### 6.2 `appointment_histories`

**Propietario:** Citas. **Ámbito:** la misma cuenta de su cita. Una fila describe el resultado de un cambio funcional aceptado. La versión anterior se obtiene de la entrada precedente: no se repiten columnas anteriores y nuevas para cada atributo.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| `appointment_id` | `uuid` | Sí | Sin valor por defecto | PK compuesta; parte de FK/UQ | Cita cuyo cambio se conserva. |
| `version` | `integer` | Sí | Sin valor por defecto | PK compuesta; parte de UQ | Versión resultante, mayor que cero. |
| `account_id` | `uuid` | Sí | Sin valor por defecto | Parte de FK/UQ | Cuenta de la cita, conservada y comprobada. |
| `action` | `text` | Sí | Sin valor por defecto | CHECK | `created`, `confirmed`, `rescheduled`, `cancelled`, `completed`, `no_show`, `checked_in`, `consultation_started` o `checked_out`. |
| `status` | `text` | Sí | Sin valor por defecto | CHECK | Estado de la cita después de este cambio, con el mismo conjunto de §6.1. |
| `starts_at` | `timestamptz` | Sí | Sin valor por defecto | CHECK temporal; CHECK finito | Inicio de la reserva después del cambio. |
| `ends_at` | `timestamptz` | Sí | Sin valor por defecto | CHECK temporal; CHECK finito | Fin exclusivo posterior al inicio. |
| `confirmed_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Confirmación que conserva la versión resultante. |
| `arrival_status` | `text` | Sí | `not_arrived` | CHECK; CHECK matriz | Estado operativo resultante de la sala de espera (mismo dominio de §6.1). |
| `arrived_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Instante de llegada conservado en esa versión. |
| `consultation_started_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Instante de inicio de atención conservado en esa versión. |
| `checked_out_at` | `timestamptz` | No | Nulo | CHECK condicional; CHECK finito | Instante de salida conservado en esa versión. |
| `responsible_contact_id` | `uuid` | No | Nulo | Parte de FK | Contacto asociado a la versión, si existe. |
| `service_name_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre de servicio conservado en esa versión. |
| `offered_duration_minutes_snapshot` | `integer` | Sí | Sin valor por defecto | CHECK 1–1440 | Duración de referencia de la oferta conservada en esa versión, sin volver a calcular ajuste o base. |
| `professional_name_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Nombre profesional conservado en esa versión. |
| `location_name_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Lugar comunicado en esa versión. |
| `location_address_snapshot` | `text` | Sí | Sin valor por defecto | Ninguna | Dirección comunicada en esa versión. |
| `location_country_snapshot` | `text` | Sí | Sin valor por defecto | CHECK de país | Código de país del lugar comunicado, según §2.6; no se completa con un país por defecto. |
| `location_state_snapshot` | `text` | Sí | Sin valor por defecto | CHECK de texto | Estado o división equivalente del lugar comunicado. |
| `location_city_snapshot` | `text` | Sí | Sin valor por defecto | CHECK de texto | Ciudad del lugar comunicado. |
| `time_zone_snapshot` | `text` | Sí | Sin valor por defecto | Regla de zona | Zona de presentación conservada en esa versión. |
| `actor_kind` | `text` | Sí | Sin valor por defecto | CHECK | `staff`, `patient` o `contact`; diferencia responsabilidad sin convertir al paciente en usuario. |
| `actor_user_id` | `uuid` | No | Nulo | Parte de FK; CHECK de actor | Integrante de la cuenta que realizó el cambio, si es `staff`. |
| `actor_contact_person_id` | `uuid` | No | Nulo | Parte de FK; CHECK de actor | Contacto que realizó la acción, si es `contact`. No es un permiso. |
| `change_reason` | `text` | No | Nulo | CHECK de texto | Motivo administrativo, cuando se registra; sin notas clínicas ni secretos. |
| `changed_at` | `timestamptz` | Sí | Sin valor por defecto | CHECK temporal; CHECK finito | Instante del cambio funcional aceptado. |

**Claves y restricciones:** PK `(appointment_id, version)`; UQ `(account_id, appointment_id, version)` para la referencia desde la cita actual; FK `(account_id, appointment_id)` a `appointments.(account_id, id)`; FK opcional `(account_id, responsible_contact_id)` a `contact_people.(account_id, id)`; FK opcional `(account_id, actor_user_id)` a `account_memberships`; FK opcional `(account_id, actor_contact_person_id)` a `contact_people.(account_id, id)`.

Para `staff`, solo `actor_user_id` es no nulo; para `contact`, solo `actor_contact_person_id` es no nulo; para `patient`, ambos son nulos y el actor es el paciente inmutable de la cita. El conjunto de actores no concede acciones automáticas: origen y alcance deben ser válidos. Un contacto existente en la cuenta no prueba vínculo con ese paciente ni representación legal; §6.4 exige la correspondencia y la autorización necesaria al realizar el cambio. No se habilita un portal ni un contrato HTTP por registrar este dato.

Versión positiva; inicio/fin finitos e intervalo no vacío; duración de referencia positiva; textos requeridos no vacíos; motivo opcional no vacío si existe; país conservado con forma de §2.6. Las condiciones de `status`/`confirmed_at` son las de §6.1 y una confirmación no puede ser posterior a `changed_at`. `ck_appointment_histories_arrival_timestamps`, `ck_appointment_histories_arrival_bounds` y `ck_appointment_histories_status_arrival_matrix` replican de forma simétrica los invariantes de §6.1 (con instantes operativos `<= changed_at`). Acciones y estados deben corresponder a §6.5 y `validate_appointment_history`. La referencia del contacto histórico prueba cuenta y existencia; su relación con el paciente debe comprobarse contra la cita, sin añadir un segundo `patient_id` mutable a esta tabla.

**Índices:** los de PK y UQ cubren secuencia por cita y referencia a la cita por cuenta. B-tree `(account_id, actor_user_id)` y `(account_id, actor_contact_person_id)` para sus FK; B-tree `(account_id, responsible_contact_id)` para su referencia. No se añade un índice de texto al motivo ni una segunda restricción de exclusión: los intervalos de versiones antiguas pueden coincidir entre sí y no son reservas adicionales.

**Cambios y conservación:** solo se añaden entradas; no se actualizan ni eliminan para corregir la cita. Las claves y los valores históricos permanecen. Una corrección futura requiere un hecho nuevo con regla explícita, no reescribir la acción anterior. Las referencias no se eliminan en cascada. Esta es historia funcional de citas, no una bitácora técnica de intentos, sesiones, entregas o sincronización.

### 6.3 Integridad temporal entre cuentas

Se propone una **restricción de exclusión GiST** en `appointments`, combinando igualdad de `professional_id` y solapamiento del rango `tstzrange` formado por inicio y fin, con inicio incluido y fin excluido. No se incluye `account_id` como límite de la exclusión: dos cuentas distintas no pueden reservar al mismo profesional en el mismo intervalo.

Participan `scheduled`, `confirmed`, `completed` y `no_show`. `cancelled` queda fuera y libera el intervalo. Conservar los estados atendida/ausencia en la exclusión impide introducir después reservas históricas incompatibles para ese mismo profesional. Los estados terminales no se reabren mediante una asignación de texto.

La combinación de UUID y rango en GiST requiere las clases de operadores correspondientes de `btree_gist`. Es un requisito de ese mecanismo de base de datos, no una dependencia de aplicación añadida aquí. Fuentes: [rangos y exclusión](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT) y [btree_gist](https://www.postgresql.org/docs/18/btree-gist.html).

La exclusión protege frente a dos escrituras incompatibles, incluso si ambas consultas previas vieron el intervalo disponible. No demuestra que el horario esté habilitado ni comprueba otra tabla de bloqueos. Esas condiciones necesitan el control adicional de §6.4. Tampoco equivale a reservar un hueco por consultar el calendario.

No se guarda un rango independiente editable junto a inicio y fin. El rango usado por el índice deriva de esos extremos. Se propone comprobación inmediata de la exclusión; la reprogramación modifica una misma fila, no crea una segunda reserva temporal para luego borrar la primera. No se prescribe SQL para construirla.

### 6.4 Integridad funcional y conservación conjunta

| Regla | Garantía exigida | Mecanismo propuesto de integridad |
|---|---|---|
| CI01 | Paciente y oferta profesional pertenecen a la misma cuenta que la cita. | FK compuestas F23–F24. No basta con UUID existentes en tablas distintas. |
| CI02 | Un responsable elegido corresponde al paciente de esa cuenta. | FK compuesta F25; para la excepción de menor se exige valor no nulo y contacto/vínculo operativo al citar. |
| CI03 | Una nueva cita o reprogramación respeta completitud, disponibilidad, bloqueos y estados operativos de sus referencias. | Comprobación coordinada con las filas implicadas y la ocupación del profesional; una FK solo prueba existencia/correspondencia. |
| CI04 | Reserva y cambios de horario/bloqueos no pueden confirmarse en un orden que deje una cita vigente incompatible. | Coordinación de escrituras sobre la identidad estable del profesional, común a todas sus cuentas; la exclusión temporal añade la protección entre citas. |
| CI05 | Estado actual e historial se conservan juntos. | FK de versión actual diferida y control diferido de correspondencia, secuencia y último estado. No permite persistir una cita sin su historia ni una historia futura sin estado actual. |
| CI06 | Un cambio conserva su actor y respeta su transición. | CHECK de forma del actor más integridad con la cita y su predecesora; comprobación de vínculo y alcance al realizar la acción. No concede acceso por declarar el actor. |

Para CI04 se propone que las escrituras que cambian ocupación o disponibilidad de una persona se coordinen sobre su fila `professionals`, incluso si proceden de cuentas diferentes. Los cambios que afectan a varios profesionales deben coordinarse en un orden estable por identificador. El control debe cubrir también modificación de horarios, excepciones y bloques, no solo inserción de citas. La lectura de validación debe usar el estado vigente tras esa coordinación; no una copia previa a la espera. Fuentes: [bloqueos de fila](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS) y [restricciones entre filas/tablas](https://www.postgresql.org/docs/18/ddl-constraints.html).

El rechazo de cambios de agenda aceptado en C02 se aplica a las citas vigentes `scheduled`/`confirmed` que el cambio afecte. Los hechos terminales conservan lo sucedido; no se recalifican como inválidos porque cambie después el horario habitual. Un cambio de zona no recalcula los instantes ni los datos comunicados de citas existentes. Reprogramar es una decisión expresa con un intervalo nuevo.

Para CI05, la versión empieza en 1 con `created`; cada cambio añade exactamente la siguiente versión, sin huecos. El máximo histórico coincide con `appointments.version`. La fila actual y su última entrada comparten estado, intervalo, confirmación, `arrival_status`, `arrived_at`, `consultation_started_at`, `checked_out_at`, responsable y los nueve valores `snapshot`. `created_at` coincide con el instante de la versión 1; `updated_at` coincide con `changed_at` de la última. Los instantes históricos no retroceden. Los identificadores de cuenta/paciente/profesional/servicio del padre son estables, por lo que no necesitan repetirse en cada entrada.

La FK diferida y un control de integridad diferido con coordinación de la misma cita son mecanismos propuestos para esa correspondencia. El control debe considerar inserciones históricas, cambios de versión y modificaciones del estado actual; comprobar solo la existencia de la última versión no prueba igualdad ni continuidad. La protección de historia inmutable necesita además impedir su actualización/eliminación por las identidades de escritura ordinarias. No se presenta la PK como protección contra una reescritura autorizada de sus columnas. Fuente: [restricciones disparadas diferidas](https://www.postgresql.org/docs/18/sql-createtrigger.html).

Los bloqueos de profesional y cita no sustituyen la autorización ni prueban consentimiento del paciente. Las carreras de permisos, protocolos remotos y reintentos quedan fuera de este esquema acotado. Esta documentación describe las garantías exigidas a los datos, sin afirmar que su implementación exista o haya superado pruebas concurrentes.

### 6.5 Estados, acciones y datos conservados

| Acción | Estado anterior → resultante | Condiciones vigentes |
|---|---|---|
| `created` | Sin cita → `scheduled` | Versión 1; actor del personal; confirmación nula; `arrival_status = not_arrived` y tiempos operativos nulos; ficha completa y referencias operativas. En `own_document` basta documento declarado o verificado; no exige inspección física. |
| `confirmed` | `scheduled` → `confirmed` | `arrival_status = not_arrived`; mismo intervalo y columnas operativas sin cambios; confirmación registrada; personal, paciente o contacto con alcance autorizado. Una solicitud de cambio no es esta acción. |
| `rescheduled` | `scheduled`/`confirmed` → `scheduled` | Personal autorizado; `arrival_status` en `not_arrived`/`waiting` (prohibido en `in_consultation`/`checked_out`); nuevo intervalo válido; confirmación nula y reinicio de `arrival_status = not_arrived` con los tres tiempos operativos en nulo. |
| `cancelled` | `scheduled`/`confirmed` → `cancelled` | Actor autorizado; `arrival_status` en `not_arrived`/`waiting` (prohibido en `in_consultation`/`checked_out`); conserva intervalo e historia, libera ocupación, reinicia `arrival_status = not_arrived` con los tres tiempos operativos en nulo y revoca grants de `billing` (`D28`). |
| `completed` | `scheduled`/`confirmed` → `completed` | Personal registra atención; `arrival_status` en `not_arrived`/`in_consultation`/`checked_out` (prohibido desde `waiting`); ahora >= `starts_at`; conserva intervalo, confirmación y estado operativo. No crea una historia clínica. |
| `no_show` | `scheduled`/`confirmed` → `no_show` | Personal confirma ausencia con `arrival_status = not_arrived` después de la hora y margen aplicables; falta de respuesta no basta. |
| `checked_in` | `scheduled`/`confirmed` (`not_arrived`) → `waiting` | Personal registra llegada; fija `arrived_at = changed_at`; sin acceso a `billing`. |
| `consultation_started` | `scheduled`/`confirmed` (`not_arrived`/`waiting`) → `in_consultation` | Personal inicia consulta; conserva `arrived_at` (nulo si omitió recepción) y fija `consultation_started_at = changed_at`; sin acceso a `billing`. |
| `checked_out` | `scheduled`/`confirmed`/`completed` (`in_consultation`) → `checked_out` | Personal registra salida incluso si `status` ya pasó a `completed`; conserva `arrived_at` y `consultation_started_at`, fija `checked_out_at = changed_at`; sin acceso a `billing`. |

`cancelled`, `completed` y `no_show` son terminales respecto a `Appointment.status`; `completed` admite únicamente la transición operativa `checked_out` cuando `arrival_status = in_consultation`. No se incluye `reschedule_requested` como estado ni se registra una petición del Hub como si ya hubiera cambiado el horario. Confirmar una cita ya confirmada sin otro cambio no crea una nueva transición funcional.

**Duración:** al crear se conserva la referencia de la oferta resuelta según §5.2; puede elegirse un intervalo real distinto. Al reprogramar se conserva la duración efectiva anterior mientras no se apruebe una regla específica para ajustarla durante ese acto. Los límites de esta etapa se fijan después en D09 y §9.1: 1–1440 minutos, precisión de minuto y margen de ausencia de cuenta inicialmente 15. No se deducen de los tipos de PostgreSQL.

Los valores conservados no se refrescan por editar sus fuentes. Para la reprogramación de esta versión se conservan servicio, nombre profesional y lugar acordados; no se cambia ubicación o cuenta en silencio. La zona conservada permite interpretar lo comunicado, mientras la aceptación del intervalo usa la zona y disponibilidad vigentes. Cambiar los datos acordados, el responsable elegido o reabrir un estado terminal requerirá una acción administrativa explícita revisada; no se habilita una edición general de columnas por disponer de ellas.

### 6.6 Referencias y cardinalidades

F23–F30 continúan la numeración de §5.6. Todas las referencias mantienen tipos compatibles. No se eliminan citas, fichas o personas referenciadas; ninguna FK borra historia en cascada.

| Referencia | Origen → destino | Comprobación | Eliminación / cambio de clave |
|---|---|---|---|
| F23 | `appointments.(account_id, patient_id)` → `account_patients.(account_id, patient_id)` | Existe la ficha de esa cuenta. | RESTRICT. |
| F24 | `appointments.(account_id, professional_id, service_id)` → `professional_services.(account_id, professional_id, service_id)` | La oferta corresponde a cuenta, profesional y servicio. | RESTRICT. |
| F25 | `appointments.(account_id, patient_id, responsible_contact_id)` → `patient_contact_relationships.(account_id, patient_id, contact_person_id)` | El responsable elegido tiene vínculo con ese paciente y cuenta, si se elige. | RESTRICT. |
| F26 | `appointments.(account_id, id, version)` → `appointment_histories.(account_id, appointment_id, version)` | La versión actual tiene historia de la misma cita/cuenta. | NO ACTION diferida al cierre. |
| F27 | `appointment_histories.(account_id, appointment_id)` → `appointments.(account_id, id)` | La entrada corresponde a esa cita/cuenta. | RESTRICT. |
| F28 | `appointment_histories.(account_id, responsible_contact_id)` → `contact_people.(account_id, id)` | El contacto conservado existe en esa cuenta. | RESTRICT. |
| F29 | `appointment_histories.(account_id, actor_user_id)` → `account_memberships.(account_id, user_id)` | El actor de personal pertenece a esa cuenta, si es de ese tipo. | RESTRICT. |
| F30 | `appointment_histories.(account_id, actor_contact_person_id)` → `contact_people.(account_id, id)` | El actor de contacto existe en esa cuenta, si es de ese tipo. | RESTRICT. |

La PK histórica por cita/versión no incluye datos personales. F26 y F27 forman un ciclo deliberado: los datos de una nueva cita y de su primera versión deben existir juntos al cierre. F26 no comprueba que sea la última entrada ni que sus valores coincidan; CI05 completa esa garantía. Las FK opcionales permiten nulo solo en el identificador opcional; cuenta, paciente y oferta siguen siendo obligatorios.

| Relación | Cardinalidad | Condición |
|---|---|---|
| Ficha de paciente → citas | Cero o muchas | Cada cita pertenece a exactamente una ficha de cuenta. |
| Oferta profesional de servicio → citas | Cero o muchas | Una oferta por cita; no un catálogo global mezclado. |
| Vínculo responsable → citas | Cero o muchas | Cada cita tiene cero o un contacto elegido; obligatorio para la base de menor sin documento. |
| Cita → entradas históricas | Una o muchas | La versión 1 existe; exactamente una entrada por versión. |
| Cita → entrada actual | Exactamente una | Referencia diferida a su versión; coincide con el máximo histórico. |
| Pertenencia / contacto → acciones históricas | Cero o muchas | El tipo de actor determina la referencia; paciente no necesita usuario. |

### 6.7 Casos ficticios y revisión C03

| Caso | Estado e historia que se deben poder representar |
|---|---|
| Crear cita de 45 minutos con servicio de 30 y oferta sin ajuste | Intervalo real de 45; referencia conservada de 30; versión 1 `created`/`scheduled`. |
| Crear cita de 50 minutos para una oferta de 45 con base de 30 | `offered_duration_minutes_snapshot` conserva 45; inicio/fin expresan los 50 reales. La base de 30 no sustituye la referencia acordada. |
| Cambiar el servicio a 20 minutos | La cita y su primera historia mantienen 45 reales y 30 de referencia; no se recalculan. |
| Confirmar y reprogramar esa cita | Versiones 2 `confirmed` y 3 `rescheduled`/`scheduled`; nuevo intervalo, confirmación nula y antecedentes conservados. |
| Fallar el cambio antes de conservar su historia | No puede quedar solo el intervalo nuevo persistido; se conserva la versión anterior completa. |
| Dos cuentas reservan a Ana en intervalos solapados | La exclusión por `professional_id` impide dos reservas incompatibles sin limitarse a una cuenta. |
| Una reserva termina a las 10:00 y otra empieza a las 10:00 | Pueden ser contiguas; la exclusión no las trata como solapadas. Horario y bloqueos siguen requiriendo validación. |
| Cancelar una cita confirmada | Nueva versión terminal que conserva el intervalo y la confirmación previa; libera ocupación sin eliminar historia. |
| Madre gestiona una cita de su hijo sin usuario propio | Actor `contact` con referencia de cuenta y comprobación del vínculo/alcance; no se crea un usuario ficticio para el menor o la madre. |
| Registrar atención o ausencia | Conserva la cita pasada y añade el hecho; ausencia no se deduce del silencio del paciente. |
| Vacaciones concurrentes con reserva | La protección debe cubrir ambos cambios sobre el mismo profesional; una FK o consulta previa aislada no basta. |
| Dos cambios sobre la misma versión | No pueden producir dos predecesoras válidas de la misma siguiente versión ni reescribir una entrada; se conserva una secuencia coherente. |
| Un paciente pide reprogramar | La petición no cambia `appointments.status`, intervalo o confirmación; su ciclo no está en estas tablas. |

Para C03 se presentan las dos tablas, conservación por versión, actores funcionales, exclusión global por profesional, control conjunto con Agenda y conservación de duración al reprogramar. Los límites de negocio aún no fijados quedan enumerados al cierre de la revisión completa; la documentación no equivale a una base de producción probada.

Ejemplo de la misma cita, con instantes UTC, servicio de base inicial de 30 minutos y oferta sin ajuste:

| Versión | Acción / estado resultante | Intervalo conservado | Confirmación | Instante del cambio |
|---|---|---|---|---|
| 1 | `created` / `scheduled` | 2026-10-26 13:00 a 13:45 | Nula | 2026-10-23 12:00 |
| 2 | `confirmed` / `confirmed` | 2026-10-26 13:00 a 13:45 | 2026-10-23 12:05 | 2026-10-23 12:05 |
| 3 | `rescheduled` / `scheduled` | 2026-10-27 14:00 a 14:45 | Nula | 2026-10-23 12:10 |

Si el catálogo cambia a 20 minutos o se añade un ajuste a la oferta a las 12:08, las tres versiones conservan 30 como valor de referencia y 45 como duración efectiva. La fila `appointments` apunta a versión 3 y coincide con ella; las entradas 1 y 2 conservan lo anterior. Una petición del paciente sin reprogramación aceptada no añade una versión 3 con horario inventado.

## 7. Vista general del esquema

**Base histórica:** esta vista resume las 17 tablas del núcleo; §9 añade diez tablas técnicas. Los diagramas de detalle incorporan las nuevas columnas y conservan las relaciones del núcleo. Las cifras de la revisión 0.9 no son el inventario de toda la ampliación.

El conjunto contiene 17 tablas. Este diagrama muestra las relaciones funcionales principales, sin repetir las 174 columnas de los tres diagramas de detalle. Las FK F01–F30 y sus condiciones opcionales o diferidas se describen en §§3.6, 4.6, 5.6 y 6.6. Las relaciones de verificador, actor, versión actual y los vínculos opcionales de responsable/alcance se omiten en esta vista para no superponer líneas; la cuenta del contacto se detalla en §4; no desaparecen del esquema.

```mermaid
erDiagram
    direction LR
    APP_USERS ||--o{ ACCOUNTS : owns
    APP_USERS ||--o{ ACCOUNT_MEMBERSHIPS : joins
    ACCOUNTS ||--|{ ACCOUNT_MEMBERSHIPS : contains
    APP_USERS ||--o| PROFESSIONALS : has_profile
    PROFESSIONALS ||--o{ ACCOUNT_PROFESSIONALS : works_in
    ACCOUNT_MEMBERSHIPS ||--o| ACCOUNT_PROFESSIONALS : enables_link
    ACCOUNTS ||--o{ ACCOUNT_PATIENTS : keeps_record
    PATIENTS ||--o{ ACCOUNT_PATIENTS : has_record
    PATIENTS ||--o{ PATIENT_IDENTIFIERS : identified_by
    ACCOUNT_PATIENTS ||--o{ PATIENT_CONTACT_RELATIONSHIPS : relates
    CONTACT_PEOPLE ||--o{ PATIENT_CONTACT_RELATIONSHIPS : supports
    PROFESSIONALS ||--o{ SERVICES : owns_catalog
    ACCOUNT_PROFESSIONALS ||--o{ PROFESSIONAL_SERVICES : offers
    SERVICES ||--o{ PROFESSIONAL_SERVICES : offered_in
    ACCOUNT_PROFESSIONALS ||--o{ SCHEDULE_RULES : has_rules
    ACCOUNT_PROFESSIONALS ||--o{ SCHEDULE_EXCEPTIONS : has_exceptions
    PROFESSIONALS ||--o{ SCHEDULE_BLOCKS : blocked_by
    ACCOUNT_PATIENTS ||--o{ APPOINTMENTS : books
    PROFESSIONAL_SERVICES ||--o{ APPOINTMENTS : selected_offer
    APPOINTMENTS ||--|{ APPOINTMENT_HISTORIES : has_versions
```

La cuenta identifica el ámbito administrativo, mientras `professionals` conserva la identidad de quien atiende entre cuentas. `patients` y `patient_identifiers` son identidad interna; `account_patients` y los contactos conservan datos propios de cada cuenta. Los servicios pertenecen al profesional y sus ofertas indican las cuentas donde los presta. Las citas reúnen ficha y oferta de la misma cuenta y mantienen su historia. Reglas, excepciones y bloqueos describen disponibilidad; no son reservas ni calendarios duplicados.

## 8. Revisión del conjunto

### 8.1 Inventario y límites físicos

**Inventario histórico de la base 0.9:** la ampliación 1.0 y su inventario vigente se describen en §9.7.

| Grupo | Tablas | Columnas | FK declaradas | Diagramas de detalle |
|---|---:|---:|---|---|
| Cuentas y profesionales | 5 | 37 | F01–F07 | §3.8 |
| Pacientes y contactos | 5 | 48 | F08–F15 | §4.8 |
| Servicios y agenda | 5 | 44 | F16–F22 | §5.8 |
| Citas e historial | 2 | 45 | F23–F30 | §5.8, junto a servicios y agenda |
| Total | 17 | 174 | 30 | Tres de detalle y uno general |

Todas las tablas tienen propietario, ámbito, campos/tipos, obligatoriedad, valores por defecto, claves, restricciones, índices y conservación. Las tablas de relación usan sus extremos como PK cuando no necesitan otro identificador. `patients` conserva solo identidad y tiempos; `appointment_histories` conserva tiempo del hecho y secuencia, sin inventar un estado de actividad editable para la historia.

Las restricciones de fila comprueban forma y coherencia local. Las FK compuestas mantienen cuenta y correspondencia; no sustituyen autorización o validación de estados activos. La exclusión evita solapamientos de reservas del mismo profesional; no reemplaza el control conjunto con Agenda. Las reglas diferidas completan cardinalidad o correspondencia donde una FK no basta. Son mecanismos de diseño propuestos, sin SQL ejecutado en esta entrega.

Los índices de PK/UQ no se duplican sin propósito. Los adicionales declaran su consulta o referencia. La exclusión usa su índice GiST, no se añade otro GiST idéntico como supuesto índice de lectura. No se promete rendimiento sin consultas y mediciones reales.

### 8.2 Recorridos documentales

| Caso de revisión | Resultado esperado | Sección |
|---|---|---|
| Profesional independiente que también atiende en clínicas | Un usuario y un perfil, con pertenencias y vinculaciones por cuenta. | §3.9 |
| Asistente acompaña al profesional en varias cuentas | Un usuario; cada pertenencia se concede por separado. | §3.9 |
| Consulta en Barquisimeto, Lara | `location_country` toma `VE` si no se indica; estado `Lara` y ciudad `Barquisimeto` se guardan aparte de la dirección. No deducen zona horaria. | §3.2 |
| Teléfono registrado con prefijo internacional | Guarda `phone_code` y `phone` juntos; el prefijo no determina país de residencia ni emisor del documento. | §§2.6 y 4.3–4.4 |
| Paciente o contacto con ID o pasaporte extranjero | País emisor explícito; mismo tipo/número en países distintos no implica identidad común. | §§4.2, 4.4 y 4.9 |
| Cuenta cambia después su estado o ciudad | Las citas y sus versiones conservan los datos del lugar comunicado; una edición de cuenta no los reemplaza. | §§6.1–6.5 |
| Paciente identificado en dos consultas | Identidad común con fichas y datos administrativos separados. | §4.9 |
| Hermanos con un contacto responsable | Dos pacientes, un contacto en la cuenta y vínculos distintos. | §4.9 |
| Menor obtiene después su cédula | Añade documento sin perder identidad o citas. | §4.9 |
| Ficha incompleta guardada | Borrador recuperable, independiente de su actividad. | §4.7 |
| Documento coincidente sin comprobación | Revisión; no unión automática ni consulta de ficha ajena. | §4.7 |
| Cédula del adulto asociada a varios hijos como contacto | El documento sigue siendo del adulto; no identifica a ninguno de los hijos. | §4.9 |
| Servicio propio ofrecido en dos cuentas | Un catálogo del profesional; una oferta por cuenta, con ajuste opcional de duración. | §§5.1–5.2 |
| Profesional intenta ofrecer un servicio ajeno | La FK de propiedad F18 lo impide, aunque exista pertenencia a la cuenta. | §5.6 |
| Servicio u oferta cambia su duración | No recalcula la duración efectiva ni la referencia conservada de citas previas. | §§5.9 y 6.7 |
| Documento verificado corregido | Conserva la fila previa y registra otra declarada; no reutiliza la comprobación. La nueva declaración permite agendar sin esperar a verificarla. | §§4.2 y 4.9 |
| Documento dictado por teléfono | Permite ficha completa y cita sin ver el documento; mantiene separadas la declaración y su comprobación. | §§4.7, 4.9 y 6.5 |
| Fecha o instante infinito | Se rechaza cuando el campo tiene valor; los finales abiertos permitidos usan nulo. | §2.2 |
| Horario habitual, excepción, cierre y vacaciones | Sustitución diaria y bloqueos con alcance claro, sin citas copiadas a otra tabla. | §§5.7–5.9 |
| Reserva simultánea entre cuentas | No pueden coexistir dos intervalos ocupantes solapados para el mismo profesional. | §6.3 |
| Dos intervalos contiguos | Fin exclusivo permite que uno termine donde empieza el otro. | §6.7 |
| Confirmación seguida de reprogramación | Misma cita, siguiente versión, confirmación invalidada e historia previa intacta. | §6.7 |
| Cancelación y citas pasadas | La cancelación libera ocupación; todas conservan su fila e historia. | §§6.1–6.5 |
| Cambio con respuesta o escritura incompleta | Los datos no pueden quedar persistidos sin la entrada correspondiente; no se diseña aquí el transporte. | §6.4 |
| Vacaciones concurrentes con una reserva | Coordinación por profesional debe proteger ambos lados de la integridad. | §6.4 |
| Petición del paciente de cambiar horario | No se convierte en estado de cita ni reserva otro intervalo. | §6.5 |

Esta matriz sirve para revisar el texto y sus relaciones. No es una lista de pruebas SQL ejecutadas, no verifica permisos reales ni demuestra que una restricción concurrente ya funcione en producción.

### 8.3 Pendientes de producto y de verificación

**Actualización 1.0:** D09 y §9.1 concretan duración, precisión, margen de ausencia y criterio administrativo de menor para esta etapa. El contrato v1 concreta documentos declarados, países y teléfonos; no resuelve política legal, verificación o corrección global, que siguen excluidas. Los pendientes históricos siguientes conservan su ámbito restante.

El primer esquema físico es revisable. Antes de aplicar sus reglas a datos reales deben concretarse, según el trabajo afectado:

- Normalización y validación de ID nacionales y pasaportes según país emisor; planes nacionales de teléfono y comprobación de indicativos asignados; procedimiento autorizado de identificación y tratamiento de coincidencias o atribuciones erróneas. Ninguna coincidencia débil fusiona personas.
- Prueba y alcance de representación, política legal por edad y permisos de cada actor. No se deducen acceso o tutela de parentesco, documento o usuario existente.
- Límites y precisión de duración, margen para ausencia y reglas temporales de cancelación. La propuesta inicial conserva duración al reprogramar; ajustar esa duración requiere una decisión expresa.
- Acciones de corrección administrativa que cambien datos acordados, responsable, profesional, servicio o un estado terminal. El usuario confirma que sus cambios deben quedar en el historial de la cita (§8.9); falta definir las acciones y sus reglas antes de implementarlas. No se implementan mediante actualización general de columnas o reescritura de historia.
- Tratamiento autorizado de conversión o transferencia de una consulta independiente, copropiedad y evolución posterior del modelo. Las relaciones actuales no constituyen gestión clínica avanzada.
- Pruebas futuras de FK, nulos, restricciones diferidas, historia inmutable, aislamiento, interbloqueos y carreras entre reservas y disponibilidad sobre PostgreSQL real. El diccionario y Mermaid no acreditan esos resultados.

Estos pendientes no se rellenan con proveedores, tiempos legales, campos clínicos o parámetros arbitrarios. La entrega no define APIs, migraciones, modelos de aplicación, sincronización, almacenamiento local, auditoría técnica ni módulos futuros excluidos.

### 8.4 Revisión C03

La revisión final cubre Citas e historial, los datos administrativos conservados, actores sin usuario de paciente, exclusión global por profesional, integridad de disponibilidad y correspondencia entre cita actual e historia. El usuario aceptó C03 el 2026-10-23 al responder «Confirmado» a la solicitud de cerrar esta versión. C01 y C02 conservan sus aceptaciones.

La aceptación cierra la versión documental 0.3; no declara implementadas las tablas ni verificados los mecanismos de base de datos por ejecución. Los pendientes de §8.3 mantienen su estado y las definiciones aceptadas no cambian como parte del cierre.

**Comprobación documental del 2026-10-23:** 17 tablas, 161 columnas y 30 FK con tipos y destinos PK/UQ contrastados; todos los atributos de los diagramas de detalle coinciden con el diccionario. Los cuatro bloques Mermaid se analizaron y renderizaron con Mermaid 11.12.0; los detalles y la vista general se revisaron visualmente. La vista general simplifica vínculos secundarios que permanecen definidos en las referencias. Los seis enlaces de navegación interna resuelven sus encabezados. La matriz de §8.2 y el ejemplo histórico se revisaron por lectura; no se ejecutaron pruebas de base de datos.

### 8.5 Revisión 0.4 del 2026-10-24

Esta revisión aplica los cuatro cambios solicitados por el usuario: nombres plurales, indicativo telefónico separado, documentos con país emisor extranjero y ubicación de cuenta desglosada. Mantiene las 17 tablas y 30 FK; añade 12 columnas: tres de ubicación de cuenta, dos indicativos telefónicos, un país emisor de contacto y seis datos de ubicación conservados entre cita e historial. El total pasa de 161 a 173 columnas.

No cambia los valores funcionales como `actor_kind = patient` ni pluraliza columnas de referencia. `phone_code` queda nulo junto con el teléfono ausente, y el país emisor opcional del contacto queda nulo junto con su documento ausente. Los valores geográficos conservados en citas requieren datos expresos; no se rellenan con el país por defecto de una cuenta editada después.

**Comprobación documental del 2026-10-24:** 17 tablas y 173 columnas; las 30 FK conservan sus definiciones salvo los nombres de tablas en plural, con columnas existentes y tipos compatibles. Los tipos, nulabilidad y valores por defecto de las 161 columnas previas permanecen. Los 173 atributos de los diagramas de detalle coinciden con el diccionario; los cuatro bloques se analizaron, renderizaron con Mermaid 11.12.0 y revisaron visualmente. Los diez enlaces locales, incluidos los seis de navegación, resuelven su destino. Se revisaron los casos de documentos extranjeros, teléfonos opcionales y ubicación conservada. Estas comprobaciones validan el documento; no se ejecutó una base de datos.

### 8.6 Revisión 0.5 del 2026-10-24

El usuario fija UUIDv7 para los identificadores propios. §2.1 y los once campos `id` documentan el control de versión y variante; las referencias mantienen el mismo UUID y las relaciones conservan sus claves compuestas. PostgreSQL y Mermaid siguen usando el tipo `uuid`. Los valores por defecto permanecen sin generador definido.

La comprobación documental confirma que las 17 tablas, 173 columnas, 30 FK y los cuatro diagramas mantienen su estructura. Esta revisión solo cambia la convención de identificadores, su restricción y sus fuentes; no requiere volver a renderizar diagramas sin cambios ni acredita una base ejecutada.

### 8.7 Revisión 0.6 del 2026-10-24

El usuario autorizó corregir los hallazgos y definió catálogo propio del profesional con duración ajustable por cuenta. `services.professional_id` sustituye a `services.account_id`; F16 y F18 comprueban propietario y correspondencia de la oferta. `professional_services.duration_minutes_override` añade una columna opcional positiva. Citas e historial usan `offered_duration_minutes_snapshot` para la referencia resuelta de esa oferta, independiente de su duración real.

La revisión protege la terna y la constancia de documentos verificados o invalidados mediante control de cambios y transiciones explícitas. Corregir exige conservar el registro previo y comprobar otro. Todos los campos `date` y `timestamptz` reciben una regla de finitud; nulo conserva el sentido de ausencia o fin abierto donde ya se permita.

El total queda en 17 tablas, 174 columnas y 30 FK. Los cambios mantienen UUIDv7, nombres plurales, países, teléfonos y separación de datos por cuenta. El criterio de documento registrado o verificado antes de citar quedó pendiente en esta revisión; la decisión posterior de §8.8 lo resuelve.

**Comprobación documental:** las 30 FK usan columnas existentes, tipos compatibles y destinos PK/UQ; los 174 atributos de los tres diagramas de detalle coinciden con el diccionario. Los 49 campos de fecha e instante incluyen el CHECK de finitud. Los cuatro diagramas se analizaron y renderizaron con Mermaid 11.12.0; el detalle de servicios y la vista general se revisaron visualmente. La vista general usa dirección horizontal para separar etiquetas. Los diez enlaces locales, incluidos los seis de navegación, resuelven su destino. Los ejemplos cubren servicio propio en dos cuentas, ajuste de duración, rechazo de servicio ajeno, corrección de documento y fechas infinitas. No se ejecutaron SQL, migraciones ni una base de datos.

### 8.8 Revisión 0.7 del 2026-10-24

El usuario confirma que se puede agendar con los datos del documento que declara el paciente, sin exigir verlo físicamente. La base `own_document` admite documentos `declared` o `verified`, con país, tipo y número registrados y los demás requisitos de §4.7. La comprobación documental es independiente de la completitud y de la reserva; agendar no cambia por sí solo el documento a verificado ni impone presentarlo después.

Se conserva la excepción del menor sin documento, el tratamiento de documentos invalidados y la separación entre contacto, representación y acceso. Una corrección de documento antes verificado puede dejar el nuevo registro en declarado y mantener la ficha completa; no traslada la constancia anterior ni obliga a verificar para agendar. La decisión elimina el pendiente correspondiente de §8.3.

La comprobación documental confirma que las 17 tablas, 174 columnas, 30 FK y los cuatro diagramas mantienen su estructura. Esta revisión cambia reglas y ejemplos de completitud y creación de cita; los diagramas no requieren otro renderizado y no se ejecuta una base de datos.

### 8.9 Preparación para desarrollo · revisión 0.8 del 2026-10-24

Registro de la revisión 0.8: el usuario pidió avanzar con las partes definidas y aplazar la corrección de identidad global. Los puntos 2 y 3 se presentaron entonces como propuestas. Después los aceptó al responder «Listo, todo bien»; §8.10 registra su incorporación. El texto de esta sección conserva lo presentado para revisión.

**1. Identificadores globales: abierto y aplazado.** Falta definir quién puede corregir o invalidar una atribución global y cómo se resuelve su efecto en fichas de varias cuentas. Este pendiente no detiene el desarrollo de las partes independientes. Antes de habilitar ese recorrido debe resolverse su autorización y su efecto conjunto en completitud; no se permite una edición general que lo eluda. Se conservan las reglas actuales de documentos declarados y verificados, sin exigir inspección física para agendar.

**2. Constancias de representación: propuesta de conservación.** Registrar `verified_at` y `verified_by_user_id` al pasar de `unverified` a `verified` y conservar ambos sin cambios desde entonces. Desactivar o terminar la vigencia no borra la constancia ni vuelve la fila a `unverified`. Reactivar no cambia la fecha ni el autor y no equivale a una nueva verificación: la operación debe revisar vigencia y alcance actuales. Una nueva comprobación que sustituya la anterior necesita un diseño propio para conservar ambas; no se sobrescribe evidencia para simularlo. Comparar valores anteriores y nuevos permite proteger esta regla al implementar. No se añade ahora una tabla de pruebas ni se convierte esta constancia en permiso de acceso o prueba legal permanente. Esta propuesta debe resolverse antes de implementar cambios de verificación; no impide trabajar con contactos administrativos no verificados.

**3. Fin de jornada: propuesta de minutos desde medianoche.** Para reglas y excepciones de Agenda, sustituir las cuatro columnas `local_start`/`local_end` por `local_start_minute`/`local_end_minute`, de tipo `smallint`. El inicio admitiría 0–1439 y el fin 1–1440, siempre con inicio menor que fin. En una excepción `closed`, ambos seguirían nulos. `1440` significa medianoche del día siguiente: se combina con la fecha local y después se resuelve la zona; no se suman 24 horas fijas a un instante UTC. Un tramo de 22:00 a 02:00 se divide en `[1320, 1440)` y `[0, 120)` en días consecutivos. Así se evita convertir `24:00` en un `datetime.time` de Python, cuyo límite de hora es 23. La propuesta fija precisión de minutos solo para esos horarios y exige aprobación antes de cambiar tipos, nombres, claves y diagramas o implementar Agenda. Citas y bloqueos conservan sus instantes `timestamptz`. Fuentes: [PostgreSQL 18: fecha y hora](https://www.postgresql.org/docs/18/datatype-datetime.html) y [Python 3.15: objetos time](https://docs.python.org/3.15/library/datetime.html#time-objects).

**4. Correcciones administrativas: historial de la cita.** El usuario acepta conservar estos cambios en `appointment_histories`. Cada corrección autorizada debe añadir una versión con actor, fecha, motivo y valores resultantes, manteniendo los anteriores. Ya existen los campos necesarios para conservar responsable y lugar comunicado; no se añade otra tabla. Antes de habilitar una corrección concreta se definirá su acción y efecto en confirmación y estado según §6.5. El historial no concede permiso para cambiar columnas ni para reabrir estados terminales.

**5. Mudanza y telemedicina: conservar el instante.** El usuario sitúa el cambio de zona como un caso poco frecuente de mudanza y pide tener en cuenta la telemedicina. Las citas existentes conservan su instante y la zona comunicada; cambiar el lugar o zona de la cuenta no las desplaza. Los horarios futuros se interpretan con la fecha y zona vigentes de la cuenta. Para una cita a distancia, médico y paciente deben ver el mismo instante expresado en sus respectivas zonas, con fecha y zona visibles; no se deduce la zona del paciente por su teléfono o documento. No se añade una zona fija a la identidad global del paciente ni se define ahora una modalidad de consulta. Esta necesidad no cambia la exclusión global por profesional ni elimina las pruebas concurrentes previstas para Agenda y Citas. Los detalles de presentación corresponden a los consumidores.

**Siguiente paso.** Usar este esquema para el trabajo definido, resolver las propuestas 2 y 3 antes de sus escrituras afectadas y mantener el punto 1 aplazado. Las decisiones de acceso y sincronización conservan sus tareas y límites. Esta revisión prepara documentación; no autoriza por sí sola SQL, migraciones ni implementación, ni acepta checkpoints del plan de API. Los C01–C03 citados en este documento pertenecen a su revisión de diseño y no sustituyen los checkpoints de `P-20261021-01-api-foundation`.

### 8.10 Aceptación e incorporación · revisión 0.9 del 2026-10-24

El usuario acepta la revisión y las propuestas 2 y 3 al responder «Listo, todo bien». Se incorporan la conservación de las constancias en §4.5 y los extremos en minutos en §§2.2, 5.3–5.4, 5.7 y el diagrama de detalle. La UQ de las reglas usa los nuevos nombres. El esquema mantiene 17 tablas, 174 columnas y 30 FK. El punto 1 sigue abierto y aplazado; los puntos 4 y 5 conservan el alcance acordado.

C14 del plan de API queda aceptado por esa respuesta; T24 cierra su revisión documental. Los C01–C03 citados en otras secciones pertenecen al proceso de revisión del esquema. La aceptación no cierra los acuerdos de acceso y sincronización ni habilita código, SQL o migraciones por sí sola.

## 9. Ampliación de la etapa compartida · revisión 1.0

**Estado:** diseño derivado del plan aprobado, pendiente de revisión C01 del [plan sucesor](../tasks/P-20261024-01-desktop-shared-api/plan.md). La aprobación del plan autoriza redactar este diccionario, no acepta C01 ni acredita SQL/ORM. La base 0.9 y sus aceptaciones siguen como historia; las reglas de este apartado sustituyen sus pendientes incompatibles solo para esta etapa.

### 9.1 Cambios al núcleo y límites

Se añaden versiones enteras positivas con valor inicial 1 a las catorce tablas mutables que no tenían versión. appointments conserva la suya; patients conserva identidad mínima sin ruta de edición global; appointment_histories conserva versión de su PK y append-only. Cambios autoritativos incrementan exactamente una versión bajo control optimista; no inferir versión de updated_at. Marcas diagnósticas de instalación no alteran versión de negocio.

accounts incorpora no_show_grace_minutes, entero obligatorio 0–1440 con valor inicial 15. Servicios, ajustes y duración efectiva de citas se limitan a 1–1440 minutos; instantes de cita con precisión de minuto. Reprogramar conserva duración efectiva. completed requiere inicio alcanzado; no_show requiere ahora >= inicio+margen de cuenta y acción del personal. Excepción de menor: edad administrativa inferior a 18 en fecha local de cita, nacimiento y responsable vigente; no permiso de acceso ni prueba legal. Para 29 de febrero, comparación administrativa de mes/día alcanza cumpleaños el 1 de marzo en año no bisiesto.

Las columnas de país/documento/teléfono mantienen el diccionario anterior. En esta etapa documentos nuevos son declared y vínculos nuevos unverified; no hay API de verificación, corrección/fusión/reasignación global o edición de constancias. Se conservan las restricciones de verified/invalidated para integridad futura y pruebas con datos ficticios; tener columnas no habilita el recorrido. No se crean campos clínicos ni plantillas de módulos posteriores.

El transporte y los payloads viven solo en [api-v1.md](api-v1.md). Este apartado es la única fuente física de soporte técnico: JSONB solo para claves conocidas, proyecciones derivadas y resultados concretos; nunca atributos genéricos de producto, secretos o payloads personales de entrada.

### 9.2 Convenciones técnicas

Además de §2: bigint para posiciones de grupos/ordinales y épocas, con límites positivos/no negativos documentados; bytea para huellas de 32 octetos; jsonb con forma de objeto o clave explícita del contrato. Todos los UUID propios mantienen versión 7 y variante RFC; FK conserva valor destino. Todos date/timestamptz finitos cuando presentes, nunca infinitos para fin abierto. Texto obligatorio no vacío y claves/huellas/identidades estables.

Todas las FK nuevas usan mismo tipo que destino, identidades estables y RESTRICT salvo las diferencias indicadas en §9.4. Las opcionales permiten nulo solo en el componente señalado y un CHECK de pareja/actor impide eludir correspondencia. Estados, existencia y permisos son controles distintos; FK no demuestra autorización. PK/UQ no llevan índices repetidos.

### 9.3.1 `devices`

**Propietario:** access. **Ámbito:** global del usuario.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| id | uuid | Sí | Sin valor | PK; CHECK UUIDv7 | Instalación registrada por servidor al canjear OIDC. |
| user_id | uuid | Sí | Sin valor | FK app_users; parte de UQ | Usuario al que pertenece, inmutable. |
| display_name | text | Sí | Sin valor | Texto no vacío | Nombre administrativo de instalación. |
| status | text | Sí | active | CHECK active/revoked | Revoked es terminal; recuperar exige nueva instalación. |
| client_version | text | Sí | Sin valor | Texto no vacío | Versión reportada; evidencia, no permiso. |
| local_schema_version | integer | Sí | Sin valor | CHECK positivo | Esquema local reportado; no versión de contrato API. |
| last_seen_at | timestamptz | No | Nulo | CHECK finito | Actividad observada en servidor, no fecha declarada. |
| created_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación. |
| updated_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Cambio de datos autoritativos. |
| version | integer | Sí | 1 | CHECK positivo | Versión de nombre/actividad; last_seen y reportes técnicos no son cambios de negocio. |

PK id; UQ (id,user_id) para F32 y F34. Índice (user_id,id) para listar propios. Usuario/id estables. Revocar actualiza estado/versión y todas sus credenciales en una transacción. No se elimina un dispositivo referenciado; reportes técnicos no conceden permisos.

### 9.3.2 `device_tokens`

**Propietario:** access. **Ámbito:** global del usuario.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| id | uuid | Sí | Sin valor | PK; CHECK UUIDv7 | Identificador público del token, distinto del secreto. |
| device_id | uuid | Sí | Sin valor | Parte de FK/UQ | Dispositivo inmutable. |
| user_id | uuid | Sí | Sin valor | Parte de FK/UQ | Debe coincidir con usuario de instalación. |
| secret_hash | bytea | Sí | Sin valor | UQ; CHECK 32 octetos | SHA-256 de 32 bytes aleatorios; nunca secreto o token completo. |
| created_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK finito | Instante de emisión. |
| revoked_at | timestamptz | No | Nulo | CHECK temporal/finito | Nulo significa vigente hasta revocación, no vencimiento. |
| replaced_by_token_id | uuid | No | Nulo | Parte de FK compuesta | Sucesor de rotación en la misma instalación/usuario. |

PK id; UQ (id,device_id,user_id) para sucesor; UQ secret_hash; índices (device_id,created_at,id) y (replaced_by_token_id,device_id,user_id) para referencias/rotación. F32 comprueba instalación/usuario; F33 sucesor del mismo dispositivo/usuario. Sucesor distinto de id exige revoked_at; revocación >= creación. Campos de identidad/huella/emisión inmutables y revoked_at se asigna una vez. No expires_at ni refresh token. Solo emisión devuelve secreto una vez. Rotar no puede persistir sucesor sin revocar anterior. No hay más de un token no revocado por dispositivo: UQ parcial device_id donde revoked_at nulo, con revocación del previo antes de insertar sucesor en esa misma transacción.

### 9.3.3 `account_device_accesses`

**Propietario:** access. **Ámbito:** por cuenta y dispositivo.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| account_id | uuid | Sí | Sin valor | PK/FK compuesta | Cuenta autorizada. |
| device_id | uuid | Sí | Sin valor | PK/FK compuesta | Instalación registrada. |
| user_id | uuid | Sí | Sin valor | Parte de FK compuesta | Mismo usuario que dispositivo y pertenencia. |
| status | text | Sí | active | CHECK active/revoked | Autorización solo en esta cuenta. |
| created_by_user_id | uuid | Sí | Sin valor | Parte de FK | Autor de alta; registro inicial corresponde al usuario de instalación. |
| changed_by_user_id | uuid | Sí | Sin valor | Parte de FK | Autor del último cambio autorizado en la cuenta. |
| created_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK finito | Alta. |
| updated_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Cambio. |
| version | integer | Sí | 1 | CHECK positivo | Control optimista de autorización. |

PK (account_id,device_id). F34 impide usar dispositivo de otro usuario; F35 exige pertenencia en la misma cuenta; F36/F37 autores de esa cuenta. Índices (device_id,user_id), (account_id,user_id), (account_id,created_by_user_id), (account_id,changed_by_user_id). Existencia no prueba actividad: validar cuenta/usuario/dispositivo/pertenencia y estado. Inicialmente registrar solo dispositivo propio; restaurar tras revocación exige propietario. Cambios incrementan época de acceso y journal en la misma transacción. No se traslada fila de cuenta/persona.

### 9.3.4 `account_invitations`

**Propietario:** access. **Ámbito:** por cuenta.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| id | uuid | Sí | Sin valor | PK; CHECK UUIDv7 | Código de invitación, no credencial suficiente. |
| account_id | uuid | Sí | Sin valor | Parte de FK | Cuenta destinataria. |
| invitee_user_id | uuid | Sí | Sin valor | FK app_users | Identidad OIDC ya vinculada; no correo coincidente. |
| created_by_user_id | uuid | Sí | Sin valor | Parte de FK | Propietario emisor. |
| status | text | Sí | pending | CHECK pending/accepted/revoked | Expired se deriva de reloj al leer pending vencida, sin estado que dependa del reloj en un CHECK. |
| created_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación desde reloj servidor. |
| updated_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Último cambio. |
| expires_at | timestamptz | Sí | Sin valor | CHECK finito/72 horas | Exactamente 72 horas desde creación; no dato cliente. |
| accepted_at | timestamptz | No | Nulo | CHECK temporal/finito | Instante de consumo único. |
| accepted_operation_id | uuid | No | Nulo | Parte de FK; CHECK UUIDv7 | Recibo de aceptación del mismo destinatario y cuenta. |
| version | integer | Sí | 1 | CHECK positivo | Control concurrente del ciclo. |

PK id. F38 creador de cuenta; F39 destinatario global; F40 recibo (account_id,invitee_user_id,accepted_operation_id). accepted exige accepted_at/accepted_operation_id presentes; pending/revoked ambos nulos. accepted_at entre creación y actualización y antes de expires_at. Accepted/revoked terminales. Cuenta/destinatario/creador/expiración estables. No unicidad por destinatario: puede haber otra invitación, pero PK de membership y autorización impiden doble alta; segunda aceptación activa devuelve NO_CHANGES. Índices (account_id,status,id), (invitee_user_id,status,id), (account_id,created_by_user_id) y origen de F40. No rol libre: concede assistant. Código solo funciona con identidad destinataria; no secreto ni enlace de paciente. Aceptación/pertenencia/recibo/época/cambios atómicos.

### 9.3.5 `operation_receipts`

**Propietario:** sync. **Ámbito:** por cuenta y actor.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| account_id | uuid | Sí | Sin valor | PK/FK compuesta | Cuenta origen de aceptación. |
| actor_user_id | uuid | Sí | Sin valor | PK/FK compuesta | Identidad comprobada, nunca declarada. |
| operation_id | uuid | Sí | Sin valor | PK; CHECK UUIDv7 | Identidad estable de intención dentro del ámbito. |
| source_device_id | uuid | Sí | Sin valor | Parte de FK | Primera instalación autenticada; no limita consulta desde otra instalación propia autorizada. |
| contract_version | integer | Sí | 1 | CHECK =1 | Versión de operación. |
| action | text | Sí | Sin valor | Texto no vacío | Acción recibida; puede conservar un rechazo de acción desconocida. |
| entity_type | text | Sí | Sin valor | Texto no vacío | Tipo reconocido o unknown para rechazo sin efecto. |
| entity_key | jsonb | Sí | Sin valor | CHECK forma de clave | UUIDv7 textual o clave compuesta de UUIDv7 conocida; no cuerpo personal libre. |
| request_hash | bytea | Sí | Sin valor | CHECK 32 octetos | Huella canónica; no payload completo. |
| clinical_section | text | No | Nulo | CHECK profile/conditions/allergies | Sección clínica que debe conservar `read_write` para recuperar el resultado; nulo fuera de clínica o si es indeterminado. |
| status | text | Sí | Sin valor | CHECK accepted/conflict/rejected | Duplicate es lectura del original; temporal no se fija como rechazo. |
| entity_version | integer | No | Nulo | CHECK positivo condicional | Versión del efecto o conflicto, si permitido. |
| result_json | jsonb | No | Nulo | CHECK objeto | Resultado permitido, retirado al vencer; no tokens ni payload de entrada. |
| completed_at | timestamptz | Sí | Sin valor | CHECK finito | Instante servidor de resultado confirmado. |
| result_expires_at | timestamptz | Sí | Sin valor | CHECK finito/mínimo 90 días | No antes de completed_at + 90 días. |
| purged_at | timestamptz | No | Nulo | CHECK temporal/finito | Retirada de resultado completo; no eliminación del recibo. |

PK (account_id,actor_user_id,operation_id), F41 pertenencia y F42 instalación/actor del origen. Índice (source_device_id,actor_user_id) y (result_expires_at) parcial para resultados no retirados. result_json nulo si y solo si purged_at existe; purged_at >= result_expires_at. Conservar clave, huella, estado y versión mínimos indefinidamente en esta etapa, sin reejecutar al retirar resultado. Recibo inmutable salvo retirar result_json/asignar purged_at. No registrar recibo de éxito antes del commit ni fallos temporales definitivos. AcceptInvitation usa esta misma clave y su acción interna, no una acción adicional permitida en el lote. La migración 20261116_02 rellena secciones conocidas; para revisiones compartidas usa solo result_json.state.section y deja nulos los casos ambiguos, que no son recuperables.

### 9.3.6 `account_sync_heads`

**Propietario:** sync. **Ámbito:** por cuenta.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| account_id | uuid | Sí | Sin valor | PK/FK accounts | Un control por cuenta creada. |
| last_sequence | bigint | Sí | 0 | CHECK >=0 | Último grupo confirmado de esa cuenta. |
| retained_from_sequence | bigint | Sí | 1 | CHECK de frontera | Primer grupo que aún puede descargarse; <= last_sequence+1. |
| permission_epoch | bigint | Sí | 1 | CHECK positivo | Revisión de alcance que invalida cursores/capturas anteriores. |
| created_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK finito | Creación con la cuenta. |
| updated_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Último cambio de control. |

PK/F43. Fila creada junto a cuenta y conservada. Todo escritor de proyección de la cuenta bloquea esta fila antes de escribir; aumenta last_sequence en la transacción, nunca secuencia SQL precommit. permission_epoch no retrocede y cambia junto a permisos/dispositivos. Frontera de retención avanza solo al retirar grupos completos de al menos 90 días; un cursor en frontera-1 aún puede continuar. No otro índice ni permiso para clientes SQL. Cuenta activa requiere este control; comprobar integridad diferida al bootstrap.

### 9.3.7 `change_log`

**Propietario:** sync. **Ámbito:** por cuenta de proyección.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| account_id | uuid | Sí | Sin valor | PK/FK accounts | Cuenta de la vista receptora. |
| sequence | bigint | Sí | Sin valor | PK; CHECK positivo | Posición transaccional del grupo en esa cuenta. |
| ordinal | integer | Sí | Sin valor | PK; CHECK positivo | Orden del elemento dentro del grupo. |
| group_id | uuid | Sí | Sin valor | CHECK UUIDv7 | Identidad servidor del grupo, compartida al proyectar en varias cuentas. |
| group_size | integer | Sí | Sin valor | CHECK positivo | Cantidad de elementos del grupo completo. |
| source_account_id | uuid | Sí | Sin valor | Parte de FK recibo | Cuenta que aceptó la operación; no se expone a otros consumidores. |
| actor_user_id | uuid | Sí | Sin valor | Parte de FK recibo | Actor origen, comprobado. |
| operation_id | uuid | Sí | Sin valor | Parte de FK recibo | Recibo origen. |
| entity_type | text | Sí | Sin valor | Conjunto de proyecciones v1 | No equivale a nombre de tabla pública. |
| entity_key | jsonb | Sí | Sin valor | CHECK forma de clave | Identificador simple/compuesto del contrato. |
| entity_version | integer | Sí | Sin valor | CHECK positivo | Versión autoritativa de proyección. |
| change_kind | text | Sí | Sin valor | CHECK upsert/remove | Estado nuevo o retirada de vista. |
| audience | text | Sí | members | CHECK members/owner | Catálogo privado/equipo solo owner; ambos requieren acceso actual. |
| projection_json | jsonb | No | Nulo | CHECK de objeto/estado | Objeto tipado para upsert; nulo para remove. No token, SQL o fila global libre. |
| previous_starts_at | timestamptz | No | Nulo | CHECK pareja/finito | Intervalo previo de cita para detectar salida de ventana. |
| previous_ends_at | timestamptz | No | Nulo | CHECK pareja/finito | Fin previo exclusivo; posterior a inicio. |
| accepted_at | timestamptz | Sí | Sin valor | CHECK finito | Instante de aceptación, no orden de commit. |

PK (account_id,sequence,ordinal), F44 cuenta destino, F45 recibo origen (source_account_id,actor_user_id,operation_id). Índice por columnas de F45; PK cubre páginas. Control diferido: ordinal 1..group_size sin huecos, mismo group_id/origen/tamaño/instante para una sequence, sequence <= head y grupos continuos desde frontera. Solo recibo accepted genera hechos. projection_json objeto para upsert, nulo para remove. Pareja de intervalo previo ambas nulas o ambas finitas con inicio<fin; solo para citas. Fuera de ventana puede producir remove derivado sin borrar fila de cita. Sin UPDATE ordinario; mantenimiento retira grupos completos. No copiar catálogo privado a members ni exponer origen de otra cuenta. NOTIFY transporta solo cuenta/posición; log persistido es la recuperación.

### 9.3.8 `sync_snapshots`

**Propietario:** sync. **Ámbito:** por cuenta, usuario y dispositivo.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| id | uuid | Sí | Sin valor | PK; CHECK UUIDv7 | Captura derivada, no identidad de negocio. |
| account_id | uuid | Sí | Sin valor | Parte de FK | Cuenta de captura. |
| user_id | uuid | Sí | Sin valor | Parte de FK | Usuario creador. |
| device_id | uuid | Sí | Sin valor | Parte de FK | Instalación creadora. |
| contract_version | integer | Sí | 1 | CHECK =1 | Contrato de proyección. |
| model_revision | text | Sí | Sin valor | Texto no vacío | Revisión del diseño implementado; no confundir con migración. |
| appointments_from | date | Sí | Sin valor | CHECK finito | Primer día local incluido de la ventana. |
| appointments_until | date | Sí | Sin valor | CHECK finito | Límite local exclusivo, mayor que inicio; ventana <=366 días. |
| window_time_zone | text | Sí | Sin valor | Zona IANA reconocida | Zona de cuenta en la vista de creación; queda fija en la captura y su cursor. |
| window_starts_at | timestamptz | Sí | Sin valor | CHECK finito | Inicio UTC resuelto desde appointments_from y la zona capturada. |
| window_ends_at | timestamptz | Sí | Sin valor | CHECK temporal/finito | Fin UTC exclusivo resuelto desde appointments_until y la zona capturada; posterior al inicio. |
| base_sequence | bigint | Sí | Sin valor | CHECK >=0 | Posición coherente de la vista de lectura. |
| permission_epoch | bigint | Sí | Sin valor | CHECK positivo | Época capturada; revalidar antes de cada página. |
| audience | text | Sí | Sin valor | CHECK members/owner | Proyección permitida al crear, revalidada al leer. |
| item_count | bigint | Sí | Sin valor | CHECK >=0 | Total permitido de elementos materializados. |
| created_at | timestamptz | Sí | CURRENT_TIMESTAMP | CHECK finito | Instante servidor de creación. |
| expires_at | timestamptz | Sí | Sin valor | CHECK finito/15 minutos | created_at + 15 minutos; TTL no renueva autoridad. |

PK id; F46 pertenencia (account_id,user_id), F47 dispositivo (device_id,user_id), F48 autorización (account_id,device_id). Índices (account_id,user_id,id), (device_id,user_id), (account_id,device_id) y expires_at para mantenimiento. Una transacción REPEATABLE READ materializa datos y base_sequence; solo confirma captura completa, sin estado pending ni red. Control diferido de item_count y orden completo de hijos; inmutable hasta liberar/vencer. Lectura vuelve a validar identidad/dispositivo/época/cuenta; no prolonga transacción entre páginas. Snapshot antiguo no extiende permisos.

### 9.3.9 `sync_snapshot_items`

**Propietario:** sync. **Ámbito:** derivado de una captura.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| snapshot_id | uuid | Sí | Sin valor | PK/FK | Único ámbito, heredado de captura. |
| ordinal | bigint | Sí | Sin valor | PK; CHECK positivo | Orden inmutable de materialización. |
| entity_type | text | Sí | Sin valor | Conjunto de proyecciones v1 | Tipo público limitado por contrato. |
| entity_key | jsonb | Sí | Sin valor | CHECK forma de clave | Clave semántica, nunca cuerpo personal como clave. |
| entity_version | integer | Sí | Sin valor | CHECK positivo | Versión capturada. |
| state_json | jsonb | Sí | Sin valor | CHECK objeto | Proyección generada, con audiencia/permisos de captura. |

PK (snapshot_id,ordinal); UQ (snapshot_id,entity_type,entity_key) impide repetir entidad. F49 a sync_snapshots con ON DELETE CASCADE solo para estos derivados temporales. Es excepción explícita a conservación de identidades/historia: liberar snapshot no borra negocio ni recibos. No tiempos o cuenta duplicados; control a través del padre. Ordinal continuo 1..item_count; no mutar página ya emitida.

### 9.3.10 `audit_events`

**Propietario:** audit. **Ámbito:** global técnico o por cuenta.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| id | uuid | Sí | Sin valor | PK; CHECK UUIDv7 | Identidad inmutable del hecho técnico. |
| account_id | uuid | No | Nulo | FK accounts | Nulo solo para control global autenticación/operador. |
| actor_kind | text | Sí | Sin valor | CHECK staff/operator/anonymous | Clase comprobada, no claim aceptado del cliente. |
| actor_user_id | uuid | No | Nulo | FK app_users | Obligatorio para staff; nulo para operador/entrada no autenticada. |
| actor_device_id | uuid | No | Nulo | Parte de FK | Si se registra dispositivo, debe pertenecer a actor_user_id. |
| operator_ref | text | No | Nulo | CHECK de actor | Referencia técnica de operador solo para CLI autorizado; no usuario ficticio. |
| action | text | Sí | Sin valor | Texto no vacío | Código técnico establecido por el caso de uso. |
| object_type | text | Sí | Sin valor | Texto no vacío | Clase del objeto, sin payload. |
| object_key | jsonb | No | Nulo | CHECK clave conocida | Solo IDs semánticos válidos; no valores personales libres. |
| outcome | text | Sí | Sin valor | CHECK accepted/rejected/conflict | Resultado técnico. |
| operation_id | uuid | No | Nulo | Parte de FK recibo | Solo para primer hecho de operación aceptada/rechazada del actor/cuenta. |
| correlation_id | uuid | Sí | Sin valor | CHECK UUIDv7 | Correlación generada, no prueba de permiso. |
| occurred_at | timestamptz | Sí | Sin valor | CHECK finito | Instante de servidor. |

PK id; F50 cuenta opcional, F51 actor opcional, F52 (actor_device_id,actor_user_id) a dispositivos y F53 (account_id,actor_user_id,operation_id) a recibos. Si operation_id existe, actor_kind staff y cuenta/usuario/dispositivo presentes; se registra junto al recibo. UQ parcial (account_id,actor_user_id,operation_id) con operación no nula, un hecho por resultado. Reintentos no añaden otro hecho funcional; diagnósticos independientes no usan operation_id como segunda aceptación. Índices (account_id,occurred_at,id), actor_user_id, (actor_device_id,actor_user_id) y correlation_id. Staff exige usuario y operator_ref nulo; operator exige operator_ref no vacío y usuario/dispositivo nulos; anonymous sin esos tres campos. Dispositivo presente exige usuario. Append-only; no purga en esta etapa, sin secretos, bodies, nombre/teléfono de paciente o traza SQL.

### 9.4 Referencias físicas nuevas

T31 añade F54–F56 y la tabla siguiente, sin dar a cada stream una sesión SQL persistente.

#### `sync_stream_leases` · T31

**Propietario:** sync. **Ámbito:** conexión SSE por cuenta/usuario/dispositivo; derivado temporal sin datos personales ni credenciales.

| Columna | Tipo | Obligatoria | Por defecto | Clave | Significado |
|---|---|---|---|---|---|
| id | uuid | Sí | Sin valor | PK; CHECK UUIDv7 | Identidad servidor de la conexión. |
| account_id | uuid | Sí | Sin valor | F54/F56 | Cuenta autorizada al abrir. |
| user_id | uuid | Sí | Sin valor | F54/F55 | Actor validado. |
| device_id | uuid | Sí | Sin valor | F55/F56 | Dispositivo validado. |
| expires_at | timestamptz | Sí | Sin valor | CHECK finito | Reloj servidor más 45 segundos; renovar al revalidar. |

Índices (account_id,device_id,expires_at), (account_id,user_id), (device_id,user_id) y expires_at. La aplicación adquiere el bloqueo de account_sync_heads antes de retirar vencidos de ese ámbito, contar y crear: máximo dos registros vigentes por dispositivo/cuenta entre procesos. Cada aviso/heartbeat reautoriza y renueva mediante una transacción breve. Cierre libera el registro; una caída deja solo 45 segundos de vigencia. Mantenimiento retira hasta 100 registros vencidos por ejecución. No guarda cursor aplicado ni altera journal, recibos, auditoría o historia.

La migración 20261028_01 añade un trigger AFTER UPDATE de last_sequence/permission_epoch en account_sync_heads. pg_notify usa nightingale_sync y payload account_id:sequence, sin cuerpos ni datos personales. La transacción confirma antes de entregar el aviso; no crea grupos de negocio por conectar o renovar un stream.

F01–F30 del núcleo se conservan. F31–F56 añaden soporte técnico; las FK diferidas deben cumplirse al cierre del mismo límite atómico, sin llamadas externas. No se puede purgar un recibo para eludir referencias históricas.

| Referencia | Origen | Destino | Eliminación |
|---|---|---|---|
| F31 | `devices.user_id` | `app_users.id` | RESTRICT |
| F32 | `device_tokens.(device_id,user_id)` | `devices.(id,user_id)` | RESTRICT |
| F33 | `device_tokens.(replaced_by_token_id,device_id,user_id)` | `device_tokens.(id,device_id,user_id)` | NO ACTION diferida |
| F34 | `account_device_accesses.(device_id,user_id)` | `devices.(id,user_id)` | RESTRICT |
| F35 | `account_device_accesses.(account_id,user_id)` | `account_memberships.(account_id,user_id)` | RESTRICT |
| F36 | `account_device_accesses.(account_id,created_by_user_id)` | `account_memberships.(account_id,user_id)` | RESTRICT |
| F37 | `account_device_accesses.(account_id,changed_by_user_id)` | `account_memberships.(account_id,user_id)` | RESTRICT |
| F38 | `account_invitations.(account_id,created_by_user_id)` | `account_memberships.(account_id,user_id)` | RESTRICT |
| F39 | `account_invitations.invitee_user_id` | `app_users.id` | RESTRICT |
| F40 | `account_invitations.(account_id,invitee_user_id,accepted_operation_id)` | `operation_receipts.(account_id,actor_user_id,operation_id)` | NO ACTION diferida |
| F41 | `operation_receipts.(account_id,actor_user_id)` | `account_memberships.(account_id,user_id)` | RESTRICT |
| F42 | `operation_receipts.(source_device_id,actor_user_id)` | `devices.(id,user_id)` | RESTRICT |
| F43 | `account_sync_heads.account_id` | `accounts.id` | RESTRICT |
| F44 | `change_log.account_id` | `accounts.id` | RESTRICT |
| F45 | `change_log.(source_account_id,actor_user_id,operation_id)` | `operation_receipts.(account_id,actor_user_id,operation_id)` | RESTRICT |
| F46 | `sync_snapshots.(account_id,user_id)` | `account_memberships.(account_id,user_id)` | RESTRICT |
| F47 | `sync_snapshots.(device_id,user_id)` | `devices.(id,user_id)` | RESTRICT |
| F48 | `sync_snapshots.(account_id,device_id)` | `account_device_accesses.(account_id,device_id)` | RESTRICT |
| F49 | `sync_snapshot_items.snapshot_id` | `sync_snapshots.id` | CASCADE, solo derivados temporales |
| F50 | `audit_events.account_id` | `accounts.id` | RESTRICT |
| F51 | `audit_events.actor_user_id` | `app_users.id` | RESTRICT |
| F52 | `audit_events.(actor_device_id,actor_user_id)` | `devices.(id,user_id)` | RESTRICT |
| F53 | `audit_events.(account_id,actor_user_id,operation_id)` | `operation_receipts.(account_id,actor_user_id,operation_id)` | NO ACTION diferida |
| F54 | `sync_stream_leases.(account_id,user_id)` | `account_memberships.(account_id,user_id)` | RESTRICT |
| F55 | `sync_stream_leases.(device_id,user_id)` | `devices.(id,user_id)` | RESTRICT |
| F56 | `sync_stream_leases.(account_id,device_id)` | `account_device_accesses.(account_id,device_id)` | RESTRICT |

La referencia de historia a su versión actual sigue diferida F26. F40/F53 se difieren para registrar en la misma transacción aceptación de invitación/auditoría y recibo. F33 permite crear sucesor de rotación de forma coherente. Para F49, CASCADE solo elimina una materialización derivada, nunca persona/cita/historia/recibo. Las FK opcionales de actor/aceptación/sucesor exigen los CHECK de contexto descritos; no presuponer MATCH FULL cuando otras columnas de cuenta/usuario sean obligatorias.

### 9.5 Límite atómico y concurrencia

Orden global de coordinación para escritores: identidades/credenciales afectadas, profesionales, pacientes, controles de cuenta, filas de negocio y recibos; dentro de cada grupo orden estable por identificador. Recoger las filas afectadas antes de bloquear, volver a comprobar conjunto y valores tras esperas y reiniciar si cambia. Revocaciones siguen el mismo orden: si confirman primero, no hay aceptación posterior usando acceso anterior. Los controles no prometen borrar datos ya descifrados offline.

Cuenta y account_sync_heads se crean juntas. Cada escritor que afecta una proyección bloquea su control hasta commit, incrementa contador dentro de la transacción y conserva el grupo completo. No usar bigserial/nextval, fecha cliente o UUID temporal como prueba de orden confirmado. La PK del journal por cuenta/sequence/ordinal no concede autoridad ni continuidad sola: control diferido y coordinación deben probarlas. Globales permitidos estabilizan conjunto de referencias por profesional/paciente antes de coordinar cuentas en orden; proyección solo autorizada para cada audiencia.

El efecto, todas sus versiones, historia cuando aplica, auditoría, recibo y Change Log se conservan juntos. Un rechazo autorizado sin efectos puede conservar solo recibo/auditoría; no fijar un fallo temporal como rechazo eterno. Repositorios no hacen commit. NOTIFY se registra con la transacción y se entrega después del commit; datos personales quedan en proyecciones autorizadas, no en su payload. No se añade broker, worker de mensajes o transacción distribuida.

Coordinación de profesional y exclusión de §6 siguen complementarias. Cambios de datos del contacto que afecten fichas completas deben validar todas sus dependencias bajo coordinación; no democión implícita. La modificación global de identidad que cruza cuentas sigue aplazada, no se habilita por estas tablas.

### 9.6 Recuperación, retención y visibilidad

La captura conserva window_time_zone y los límites UTC window_starts_at/window_ends_at resueltos en su vista inicial, con inicio menor que fin. No se recalculan con una edición posterior de accounts.time_zone ni con el reloj del lector. El cursor incremental mantiene ese mismo alcance hasta recuperación explícita con nueva ventana.

Snapshot materializado bajo vista REPEATABLE READ con datos/cursor base coherentes y época vigente; páginas derivadas inmutables durante 15 minutos, sin transacción abierta entre peticiones. Ventana por defecto desde hoy-30 hasta hoy+181 exclusivo, incluyendo hoy+180; máximo 366 días. Solo datos operativos y referencias necesarias de esa cuenta, no historia ilimitada. Members nunca recibe catálogo privado no ofrecido o equipo reservado al propietario. Audiencia se aplica a captura y journal de la misma forma; filtrar grupos invisibles no filtra sus cuerpos ni impide avanzar posición autorizada.

Conservar resultado completo y grupos al menos 90 días, desde reloj del servidor. Retirar solo grupos enteros; frontera-1 puede continuar y cursor anterior exige recuperación. Recibo mínimo no se borra: clave/huella/resultado mínimo impiden reejecutar al vencer result_json. No purgar auditoría o historia funcional durante esta etapa. Fuera de ventana se generan retiradas de vista según intervalo previo de cita, no borrados de negocio.

Token no vence: no columna expires_at en device_tokens, ninguna sesión API ni refresh token. Rol no se fija en app_users: owner deriva de accounts.owner_user_id y demás miembros activos son assistant. OIDC solo identifica al emitir. La credencial de dispositivo y membresía se comprueban en cada operación/lectura; logout externo no la revoca por sí solo.

### 9.7 Diagramas y comprobación documental

Inventario documental 1.1: 28 tablas, 305 columnas y 56 FK; núcleo de 17 tablas/189 columnas y soporte de once tablas/116 columnas. Las cifras de §§7–8 conservan el inventario histórico de la base 0.9. El diagrama siguiente conserva las diez tablas técnicas de 1.0; sync_stream_leases y sus tres referencias se describen en §9.4. No se afirma un render nuevo. T31 aplica, revierte y reaplica 20261028_01 en PostgreSQL Test aislado con 28 tablas; la evidencia vive en la lista del plan.

```mermaid
erDiagram
    APP_USERS ||--o{ DEVICES : owns
    DEVICES ||--o{ DEVICE_TOKENS : authenticates
    ACCOUNT_MEMBERSHIPS ||--o{ ACCOUNT_DEVICE_ACCESSES : permits
    DEVICES ||--o{ ACCOUNT_DEVICE_ACCESSES : authorized_in
    ACCOUNT_MEMBERSHIPS ||--o{ ACCOUNT_INVITATIONS : issues
    APP_USERS ||--o{ ACCOUNT_INVITATIONS : receives
    ACCOUNTS ||--|| ACCOUNT_SYNC_HEADS : orders
    ACCOUNT_MEMBERSHIPS ||--o{ OPERATION_RECEIPTS : accepts
    DEVICES ||--o{ OPERATION_RECEIPTS : originates
    OPERATION_RECEIPTS ||--o{ CHANGE_LOG : projects
    ACCOUNT_DEVICE_ACCESSES ||--o{ SYNC_SNAPSHOTS : captures
    SYNC_SNAPSHOTS ||--o{ SYNC_SNAPSHOT_ITEMS : materializes
    OPERATION_RECEIPTS o|--o{ AUDIT_EVENTS : records
```

Relaciones opcionales de actor global y recibo se definen en §9.4; el diagrama resume semántica y no sustituye claves compuestas. El detalle de modelos no implica que todos deban migrarse juntos: cada tabla se implementa cuando existe el caso de uso aprobado de su componente.


## 10. Datos clínicos de referencia · revisión 1.2

**Estado:** C01 aceptado por el usuario. La revisión `20261115_01` implementa los niveles de pertenencia y el alcance de capturas, comprobada en PostgreSQL Test aislado para C02. La revisión `20261115_02` añade perfil/historia y cambios de nacimiento para revisión C03. La revisión `20261115_03` añade condiciones y revisiones de sección para revisión C04. La revisión `20261115_04` añade alergias/intolerancias e historia para revisión C05. Las nueve tablas clínicas ya están diseñadas e implementadas por bloques; la descarga completa queda para T16.

### 10.1 Cambios a tablas existentes y convenciones

`account_memberships` añade tres columnas `text` obligatorias con valor inicial `read_write` y CHECK `none`/`read`/`read_write`: `clinical_profile_access`, `conditions_access` y `allergies_access`. Inicializan igual a asistentes existentes y nuevos. El propietario conserva acceso efectivo completo por su condición, no por otro valor almacenado. Cambiar niveles incrementa `version` y la época de acceso; desactivar/reactivar conserva los niveles.

`sync_snapshots` añade `clinical_sections` `jsonb` obligatorio con valor inicial `[]`: conjunto cerrado y sin duplicados de `profile`, `conditions`, `allergies`, materializado al crear. Vacío equivale a captura anterior sin clínica. `change_log.audience` amplía su CHECK a `members`, `owner`, `clinical_profile`, `clinical_conditions`, `clinical_allergies`; las tres últimas solo se entregan a quien conserve lectura de esa sección. No se guardan niveles clínicos en `change_log` ni historiales completos en capturas.

Convenciones clínicas:

- Toda fila funcional contiene `account_id`/`patient_id` y una FK compuesta a `account_patients`. Identidad, cuenta y paciente son estables; no hay reasignación ni borrado en cascada.
- Los IDs propios de condiciones, alergias e historiales de nacimiento son UUIDv7. Perfil y revisiones usan su clave compuesta. Versiones enteras positivas comienzan en 1; la ausencia de perfil/revisión se proyecta como versión 0 sin insertar una fila.
- `source_type` es `text` obligatorio, inicial `unknown`, con CHECK `patient`, `related_person`, `professional`, `external_document`, `unknown`. Autor, operación e instante proceden del servidor y de la aceptación, no de esa fuente declarada.
- Las fechas clínicas históricas son `text` nulo o cadena `YYYY`, `YYYY-MM`, `YYYY-MM-DD`, con CHECK de forma y validación de calendario. No se convierten a `date` ni se completa un día ficticio. La aplicación valida bisiestos, inicio completamente futuro en el día local de cuenta y orden solo cuando la precisión lo determina; una restricción de fila protege la forma, no el paso del tiempo.
- Los textos obligatorios no son vacíos tras quitar espacios exteriores. No hay unicidad ni índice global por nombre/sustancia.
- Cada historial conserva el contenido completo resultante, acción, actor, operación e instante. La FK de versión actual es diferida al cierre; un control diferido comprueba secuencia desde 1, ausencia de huecos, máximo igual a la versión actual e igualdad de contenido. Historias y cambios de nacimiento son append-only: el rol operativo recibe SELECT/INSERT, sin UPDATE/DELETE/TRUNCATE.
- Altas y retiradas del último registro pertinente coordinan la revisión de su sección sobre la fila `account_patients`, tras autorización y antes del estado/revisión. Efecto, revisión derivada, historias, recibo, auditoría y grupo comparten commit. Los bloqueos y relecturas conservan §9.5.
- La migración 20261116_03 añade una guarda `BEFORE UPDATE` compartida por perfil, condiciones y alergias actuales. Rechaza cambios de `account_id`, `patient_id` o `id` y revierte la transacción; las ediciones clínicas ordinarias siguen permitidas.

### 10.2 `patient_clinical_profiles`

**Propietario:** `clinical_records`. Una fila por ficha de cuenta, solo cuando existe una afirmación o corrección de sexo al nacer que conservar.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor | PK/FK compuesta | Cuenta de la ficha. |
| `patient_id` | `uuid` | Sí | Sin valor | PK/FK compuesta | Paciente de esa cuenta. |
| `sex_at_birth` | `text` | No | Nulo | CHECK `male`,`female`,`other`,`unknown` | Nulo: sin dato vigente; `unknown`: desconocimiento registrado. |
| `source_type` | `text` | Sí | `unknown` | CHECK de fuente | Origen declarado, no autor. |
| `created_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor del primer registro. |
| `updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor del cambio vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Primera aceptación. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptación vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

PK `(account_id,patient_id)`. F57 a `account_patients`; F58/F59 de `(account_id,created_by_user_id)` y `(account_id,updated_by_user_id)` a `account_memberships`. F60 diferida `(account_id,patient_id,version)` a su historia. No se crea una fila al migrar o leer. La primera acción exige un valor no nulo; una corrección posterior puede dejarlo nulo conservando historia.

### 10.3 `patient_clinical_profile_histories`

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor | PK/FK compuesta |
| `patient_id` | `uuid` | Sí | Sin valor | PK/FK compuesta |
| `version` | `integer` | Sí | Sin valor | PK; CHECK positivo |
| `sex_at_birth` | `text` | No | Nulo | Mismo CHECK del perfil |
| `source_type` | `text` | Sí | Sin valor | CHECK de fuente |
| `action` | `text` | Sí | Sin valor | CHECK `set` |
| `actor_user_id` | `uuid` | Sí | Sin valor | Parte de FK a recibo |
| `operation_id` | `uuid` | Sí | Sin valor | Parte de FK a recibo; CHECK UUIDv7 |
| `changed_at` | `timestamptz` | Sí | Sin valor | CHECK finito |

PK `(account_id,patient_id,version)`. F61 a perfil; F62 `(account_id,actor_user_id,operation_id)` a `operation_receipts`. Índice de FK a recibo. Cada versión coincide con sexo, fuente y marcas del perfil resultante.

### 10.4 `patient_conditions`

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 | Identidad estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK compuesta | Cuenta propietaria. |
| `patient_id` | `uuid` | Sí | Sin valor | FK compuesta | Ficha propietaria. |
| `name` | `text` | Sí | Sin valor | Texto no vacío | Nombre libre, sin catálogo. |
| `clinical_status` | `text` | Sí | `active` | CHECK | `active`,`recurrence`,`relapse`,`inactive`,`remission`,`resolved`,`unknown`. |
| `verification_status` | `text` | Sí | `unconfirmed` | CHECK | `unconfirmed`,`provisional`,`differential`,`confirmed`,`refuted`,`entered-in-error`. |
| `onset_date` | `text` | No | Nulo | Fecha parcial válida | Inicio conocido con su precisión. |
| `abatement_date` | `text` | No | Nulo | Fecha parcial válida | Fin conocido; no equivale a corrección. |
| `source_type` | `text` | Sí | `unknown` | CHECK de fuente | Origen declarado. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional del cambio vigente. |
| `created_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor de alta. |
| `updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Alta aceptada. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Cambio vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

PK `id`; UQ `(account_id,id)`; F63 `(account_id,patient_id)` a ficha; F64/F65 autores a pertenencias; F66 diferida `(account_id,id,version)` a historia. Índices `(account_id,patient_id,id)`, `(account_id,created_by_user_id)` y `(account_id,updated_by_user_id)`. `entered-in-error` solo se alcanza por anulación y es terminal. Los registros no `refuted` ni `entered-in-error` son pertinentes para `has_entries`; activos para resumen son `active`,`recurrence`,`relapse` con certeza distinta de esos dos valores.

### 10.5 `patient_condition_histories`

Conserva las quince columnas siguientes con los mismos tipos, nulabilidad y conjuntos del estado resultante: `account_id`, `id`, `version`, `name`, `clinical_status`, `verification_status`, `onset_date`, `abatement_date`, `source_type`, `correction_reason`, `action`, `actor_user_id`, `operation_id`, `changed_at`, `patient_id`.

PK `(account_id,id,version)`. `account_id`, `id`, `patient_id`, `action`, `actor_user_id`, `operation_id` y `changed_at` son obligatorios; `version` es positivo; `action` admite `created`,`updated`,`invalidated`. Los demás campos clínicos conservan la nulabilidad y defaults conceptuales de §10.4, pero la historia exige valores explícitos y no tiene defaults de inserción. F67 a `patient_conditions.(account_id,id)`; F68 a recibo. Índices PK/UQ de padre y recibo. `created_at`/`updated_at` se derivan de la primera/última entrada y no se duplican.

### 10.6 `patient_allergy_intolerances`

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 | Identidad estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK compuesta | Cuenta propietaria. |
| `patient_id` | `uuid` | Sí | Sin valor | FK compuesta | Ficha propietaria. |
| `substance` | `text` | Sí | Sin valor | Texto no vacío | Sustancia o producto descrito. |
| `type` | `text` | Sí | `unknown` | CHECK | `allergy`,`intolerance`,`unknown`. |
| `reaction_description` | `text` | No | Nulo | Texto no vacío si presente | Descripción única en esta etapa, no episodios. |
| `clinical_status` | `text` | Sí | `active` | CHECK | `active`,`inactive`,`resolved`. |
| `verification_status` | `text` | Sí | `unconfirmed` | CHECK | `unconfirmed`,`presumed`,`confirmed`,`refuted`,`entered-in-error`. |
| `onset_date` | `text` | No | Nulo | Fecha parcial válida | Identificación/inicio conocido. |
| `last_occurrence_date` | `text` | No | Nulo | Fecha parcial válida | Última reacción conocida. |
| `source_type` | `text` | Sí | `unknown` | CHECK de fuente | Origen declarado. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional del cambio vigente. |
| `created_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor de alta. |
| `updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Alta aceptada. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Cambio vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

PK `id`; UQ `(account_id,id)`; F69 a ficha; F70/F71 autores; F72 diferida a historia. Índices equivalentes a condiciones. F73, en §10.7, vincula historia con estado actual; F74, con recibo. Anulación terminal por `entered-in-error`. Registros pertinentes y activos para resumen siguen las exclusiones de §10.4, pero estados clínicos activos solo `active`.

### 10.7 `patient_allergy_intolerance_histories`

Conserva diecisiete columnas: los datos y claves de §10.6, sustituyendo autores/marcas duplicadas por `action`, `actor_user_id`, `operation_id` y `changed_at` de cada versión. En total: `account_id`, `id`, `patient_id`, `version`, `substance`, `type`, `reaction_description`, `clinical_status`, `verification_status`, `onset_date`, `last_occurrence_date`, `source_type`, `correction_reason`, `action`, `actor_user_id`, `operation_id`, `changed_at`.

PK `(account_id,id,version)`; F73 a estado actual y F74 a recibo. `action` admite `created`,`updated`,`invalidated`; campos técnicos obligatorios; contenido con tipos/nulabilidad de §10.6 y valores explícitos. Índices PK y recibo. El texto anterior queda disponible en la versión correspondiente.

### 10.8 `patient_clinical_section_reviews`

Una fila por sección revisada o derivada de una ficha; `section` vale `conditions` o `allergies`.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor | PK/FK compuesta | Cuenta. |
| `patient_id` | `uuid` | Sí | Sin valor | PK/FK compuesta | Ficha. |
| `section` | `text` | Sí | Sin valor | PK; CHECK de sección | Sección independiente. |
| `information_status` | `text` | Sí | Sin valor | CHECK | `not_asked`,`unknown`,`none_known`,`has_entries`; ausencia de fila significa `not_recorded`. |
| `source_type` | `text` | Sí | `unknown` | CHECK de fuente | Origen declarado. |
| `reviewed_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor de revisión o derivación. |
| `reviewed_at` | `timestamptz` | Sí | Sin valor | CHECK finito | Aceptación vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Primera revisión. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Cambio vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

PK `(account_id,patient_id,section)`; F75 a ficha; F76 a pertenencia; F77 diferida a historia. No se permite persistir `not_recorded`: se representa sin fila. Un control diferido exige `has_entries` si existe al menos un registro pertinente y lo prohíbe si no existe; `none_known`,`not_asked` solo sin pertinentes. Al retirar el último se deriva `unknown`, nunca `none_known`.

### 10.9 `patient_clinical_section_review_histories`

Columnas: `account_id`, `patient_id`, `section`, `version`, `information_status`, `source_type`, `action`, `actor_user_id`, `operation_id`, `changed_at`. PK `(account_id,patient_id,section,version)`; F78 a revisión actual y F79 a recibo. Tipos/nulabilidad de §10.8; `version` positivo; `action` `set` o `derived`; campos técnicos obligatorios; `changed_at` finito. Índices PK y recibo. La revisión actual coincide con su última entrada.

### 10.10 `patient_birth_date_changes`

**Propietario:** `patients`. Historial solo de cambios aceptados desde esta entrega; no reconstruye valores anteriores.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 | Identidad del cambio. |
| `account_id` | `uuid` | Sí | Sin valor | FK compuesta | Cuenta de la ficha. |
| `patient_id` | `uuid` | Sí | Sin valor | FK compuesta | Paciente de la ficha. |
| `previous_birth_date` | `date` | No | Nulo | CHECK finito | Valor anterior. |
| `new_birth_date` | `date` | No | Nulo | CHECK finito | Valor resultante distinto. |
| `patient_version` | `integer` | Sí | Sin valor | CHECK positivo | Versión resultante de `account_patients`; admite huecos por otras ediciones. |
| `actor_user_id` | `uuid` | Sí | Sin valor | Parte de FK a recibo | Autor autenticado. |
| `operation_id` | `uuid` | Sí | Sin valor | Parte de FK a recibo; CHECK UUIDv7 | Operación de origen. |
| `changed_at` | `timestamptz` | Sí | Sin valor | CHECK finito | Aceptación. |

F80 `(account_id,patient_id)` a ficha y F81 a recibo. Índice `(account_id,patient_id,id)` y recibo. Append-only; `patient_version` no exige continuidad ni unicidad propia, pero la operación y versión actual de la ficha se conservan en la misma aceptación. Nacimiento mantiene permisos administrativos y no forma parte de la descarga clínica adicional: ya pertenece a la ficha existente.

### 10.11 Integridad, referencias e inventario

F57–F81 continúan F01–F56. Las referencias de autor usan `(account_id,user_id)` a `account_memberships`; las de operación usan `(account_id,actor_user_id,operation_id)` a `operation_receipts`; todas RESTRICT salvo las FK de versión actual, `NO ACTION` diferidas al cierre. Las FK historia→estado actual son RESTRICT y no permiten borrar el padre.

| Grupo | Tablas | Columnas nuevas | FK nuevas |
|---|---:|---:|---:|
| Perfil actual/historia | 2 | 18 | F57–F62 |
| Condición actual/historia | 2 | 30 | F63–F68 |
| Alergia/intolerancia actual/historia | 2 | 34 | F69–F74 |
| Revisión actual/historia | 2 | 20 | F75–F79 |
| Cambios de nacimiento | 1 | 9 | F80–F81 |
| Cambios a pertenencia/captura | 0 | 4 | 0 |
| **Total de la ampliación** | **9** | **115** | **25** |

El inventario documental objetivo queda en **37 tablas, 420 columnas y 81 FK**. Las cifras anteriores de §9.7 conservan su historia. No se añaden historiales a snapshot; las cuatro proyecciones actuales usan audiencias por sección. Permisos SQL, restricciones diferidas, calendario, carreras y reversión se comprobarán en PostgreSQL aislado durante sus tareas, no en esta revisión documental.

## Fuentes técnicas consultadas

Consultadas el 2026-10-23; restricciones, triggers, fechas y tipo UUID de PostgreSQL, RFC 9562, ISO 3166 y UIT-T E.164 contrastadas para esta revisión el 2026-10-24. PostgreSQL 18 sirve como referencia documental, no como afirmación de una instalación existente. Se enlazan páginas oficiales específicas; sus ejemplos SQL no forman parte de esta entrega.

| Tema | Fuente | Uso en esta versión |
|---|---|---|
| UUID | [PostgreSQL 18: UUID](https://www.postgresql.org/docs/18/datatype-uuid.html) y [RFC 9562, §5.7](https://www.rfc-editor.org/rfc/rfc9562.html#section-5.7) | UUIDv7 para identificadores propios, tipo físico `uuid` y referencias del mismo valor. |
| Texto | [PostgreSQL 18: character types](https://www.postgresql.org/docs/18/datatype-character.html) | Nombres y códigos como texto. |
| Intercalación | [PostgreSQL 18: collation support](https://www.postgresql.org/docs/18/collation.html) | Comparación exacta propuesta para emisor/sujeto OIDC. |
| Fecha y hora | [PostgreSQL 18: date/time types](https://www.postgresql.org/docs/18/datatype-datetime.html) y [isfinite](https://www.postgresql.org/docs/18/functions-datetime.html) | Instantes y zona de cuenta separada; fechas e instantes finitos cuando tienen valor. |
| Zonas reconocidas | [PostgreSQL 18: pg_timezone_names](https://www.postgresql.org/docs/18/view-pg-timezone-names.html) | Referencia del catálogo de zonas para validar la cuenta. |
| Tipos numéricos | [PostgreSQL 18: numeric types](https://www.postgresql.org/docs/18/datatype-numeric.html) | Día ISO y duración positiva en minutos. |
| PK, UQ, FK y CHECK | [PostgreSQL 18: constraints](https://www.postgresql.org/docs/18/ddl-constraints.html) | Existencia, correspondencia, unicidad y límites de un CHECK. |
| Unicidad parcial | [PostgreSQL 18: partial indexes](https://www.postgresql.org/docs/18/indexes-partial.html) | Cuenta independiente por propietario e identificación documental verificada. |
| Control de cambios | [PostgreSQL 18: trigger behavior](https://www.postgresql.org/docs/18/trigger-definition.html) | Comparación anterior/nueva para conservar documentos verificados y controlar sus transiciones. |
| Integridad diferida | [PostgreSQL 18: CREATE TRIGGER](https://www.postgresql.org/docs/18/sql-createtrigger.html) | Mecanismo propuesto para cardinalidad entre tablas; sin definición ejecutable. |
| Rangos y reservas | [PostgreSQL 18: range types](https://www.postgresql.org/docs/18/rangetypes.html) | Intervalos de cita con fin exclusivo y exclusión de solapamientos. |
| GiST con UUID | [PostgreSQL 18: btree_gist](https://www.postgresql.org/docs/18/btree-gist.html) | Clases de operadores para combinar identidad profesional y rango. |
| Coordinación de datos | [PostgreSQL 18: row-level locks](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS) | Garantía exigida entre reservas y cambios de disponibilidad; sin código de implementación. |
| Nombres reservados | [PostgreSQL 18: SQL key words](https://www.postgresql.org/docs/18/sql-keywords-appendix.html) | Nombre físico `app_users`. |
| Diagramas | [Mermaid: entity relationship diagrams](https://mermaid.js.org/syntax/entityRelationshipDiagram.html) | Cardinalidades y atributos del diagrama. |
| Países | [ISO 3166: country codes](https://www.iso.org/iso-3166-country-codes.html) | Código alfa-2 del país emisor y de la ubicación; distinto del indicativo telefónico. |
| Teléfonos | [UIT-T E.164](https://www.itu.int/rec/T-REC-E.164/en) | Indicativo internacional separado de la parte nacional; validación por plan nacional pendiente. |

## 11. Registro clínico habitual · revisión 1.3 para C01

**Estado:** diseño físico propuesto para [P-20261116-02-clinical-routine](../tasks/P-20261116-02-clinical-routine/plan.md), pendiente de C01. No crea migraciones, modelos ni datos. Las reglas funcionales proceden de D13 y patient-clinical-record.md §4.2.1.

### 11.1 Cambios existentes y reglas comunes

`appointments` añade UQ `(account_id,id,patient_id)` como destino del vínculo de atenciones. No añade unicidad por cita ni contenido clínico; `service_id` sigue obligatorio y las transiciones de cita no crean atenciones.

`account_memberships` añade `encounters_access`, `notes_access`, `measurements_access`, `immunizations_access` y `antecedents_access`: cinco columnas `text` NN, valor inicial `read_write`, CHECK `none`/`read`/`read_write`. `operation_receipts.clinical_section`, `sync_snapshots.clinical_sections` y `change_log.audience` amplían sus conjuntos cerrados con `encounters`,`notes`,`measurements`,`immunizations`,`antecedents`; las audiencias de journal usan el prefijo `clinical_` ya establecido. Los cambios de nivel conservan versión, época, capturas, cursores y SSE de §§9–10.

Las once tablas nuevas son cinco pares de estado actual/historia y `patient_clinical_timeline`. Reglas comunes:

- IDs `uuid` UUIDv7; cuenta, paciente e ID estables. Toda fila funcional actual tiene FK `(account_id,patient_id)` a `account_patients`; no hay borrado en cascada ni reasignación.
- `record_status` `text` NN, inicial `valid`, CHECK `valid`/`entered-in-error`. Solo describe validez de la afirmación; no es ciclo de atención. La anulación es terminal y una nueva afirmación usa otro ID.
- `version` `integer` NN desde 1; cada cambio añade la siguiente versión. La FK actual→historia es NO ACTION diferida. Controles diferidos comprueban continuidad, máximo e igualdad completa del contenido resultante; historias son append-only y el rol operativo recibe SELECT/INSERT, no UPDATE/DELETE/TRUNCATE.
- Autores `(account_id,created_by_user_id)` y `(account_id,updated_by_user_id)` referencian `account_memberships`; historia referencia `(account_id,actor_user_id,operation_id)` a `operation_receipts`. Todas RESTRICT salvo la FK de versión actual.
- `created_at`,`updated_at`,`changed_at` y demás instantes son `timestamptz` finitos. `updated_at >= created_at`; `created_at` coincide con la primera historia y `updated_at` con la última. `captured_at_local` conserva captura reportada y no sustituye hecho o aceptación.
- `occurrence_date` usa `text` con `YYYY`,`YYYY-MM` o `YYYY-MM-DD`, validación de calendario y precisión conservada. Textos presentes no vacíos tras quitar espacios. Los CHECK de fila protegen forma; autorización, fechas futuras y vínculos válidos se comprueban en la aceptación coordinada.
- Cada historia contiene todo el contenido resultante, `action` `created`/`updated`/`invalidated`, actor, operación e instante, sin defaults de inserción. No duplica autores ni `created_at`/`updated_at`: se derivan de la primera/última versión.
- Efecto, historia, timeline cuando aplique, auditoría, recibo y grupo comparten transacción. Proyecciones se validan antes del commit. No se crean filas vacías al migrar.

### 11.2 `clinical_encounters`

**Propietario:** `encounters`. Una atención real de una ficha; no existe una atención planificada por deducción de una cita.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id,patient_id)`; CHECK UUIDv7 | Atención estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK | Cuenta de la ficha. |
| `patient_id` | `uuid` | Sí | Sin valor | UQ/FK | Paciente atendido. |
| `appointment_id` | `uuid` | No | Nulo | FK compuesta | Cita de la misma ficha, si existe. |
| `attending_professional_id` | `uuid` | Sí | Sin valor | FK compuesta | Profesional vinculado a la cuenta. |
| `assistant_user_id` | `uuid` | No | Nulo | FK compuesta | Asistente perteneciente a la cuenta. |
| `occurred_at` | `timestamptz` | Sí | Sin valor | CHECK finito | Inicio/hecho de la atención. |
| `ended_at` | `timestamptz` | No | Nulo | CHECK finito y `>= occurred_at` | Fin conocido; no cierre. |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito | Captura reportada. |
| `reason` | `text` | No | Nulo | Texto no vacío | Motivo, incluso sin cita/servicio. |
| `reason_source_type` | `text` | Sí | `unknown` | CHECK de fuente | Fuente declarada del motivo. |
| `history_present_illness` | `text` | No | Nulo | Texto no vacío | Relato del problema actual. |
| `findings` | `text` | No | Nulo | Texto no vacío | Hallazgos. |
| `assessment` | `text` | No | Nulo | Texto no vacío | Valoración; no crea condición. |
| `indications` | `text` | No | Nulo | Texto no vacío | Indicaciones; no crea prescripción/plan. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez, no ciclo asistencial. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor inicial. |
| `updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Primera aceptación. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptación vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

PK `id`; UQ `(account_id,id)` para la historia y UQ `(account_id,id,patient_id)` para notas/mediciones/vacunas/antecedentes. F82 a ficha; F83 opcional `(account_id,appointment_id,patient_id)` a `appointments`; F84 `(account_id,attending_professional_id)` a `account_professionals`; F85 opcional `(account_id,assistant_user_id)` a `account_memberships`; F86/F87 autores; F88 diferida a historia. No hay UQ por `appointment_id`.

Índices B-tree `(account_id,patient_id,record_status,occurred_at,id)` para atenciones/última visita; `(account_id,appointment_id,patient_id)` para el vínculo; autores, profesional y asistente para sus FK. Varios registros pueden compartir cita. Corregir no cambia paciente/cita/profesional: un vínculo erróneo exige anular y crear otro registro. Completar/cancelar/ausentar una cita no crea una atención ni escribe `appointment_histories`.

### 11.3 `clinical_encounter_histories`

Contiene `account_id`,`id`,`patient_id`,`appointment_id`,`attending_professional_id`,`assistant_user_id`,`occurred_at`,`ended_at`,`captured_at_local`,`reason`,`reason_source_type`,`history_present_illness`,`findings`,`assessment`,`indications`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con tipos/nulabilidad/conjuntos de §11.2 y campos técnicos NN.

PK `(account_id,id,version)`; F109 a `(account_id,id)` actual y F110 a recibo. Índice de recibo. Cada fila conserva el contenido resultante completo y es inmutable.

### 11.4 `patient_notes`

**Propietario:** `clinical_records`. Nota actual independiente o vinculada a una atención de la misma ficha.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | UQ `(account_id,id)`; FK a ficha |
| `encounter_id` | `uuid` | No | Nulo | FK `(account_id,encounter_id,patient_id)` a atención |
| `body` | `text` | Sí | Sin valor | Texto no vacío |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito |
| `record_status` | `text` | Sí | `valid` | CHECK común |
| `correction_reason` | `text` | No | Nulo | Texto no vacío |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo |

F89 ficha; F90 atención; F91/F92 autores; F93 diferida a historia. Índices `(account_id,patient_id,record_status,id)`, vínculo de atención y autores. No hay firma/cierre ni efecto clínico automático. Paciente y atención no se reasignan por edición.

### 11.5 `patient_note_histories`

Columnas `account_id`,`id`,`patient_id`,`encounter_id`,`body`,`captured_at_local`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §11.4. PK `(account_id,id,version)`; F111 actual y F112 recibo; índice de recibo; append-only.

### 11.6 `patient_measurements`

**Propietario:** `clinical_records`. Cada fila es una toma; una toma nueva usa otro ID y una corrección conserva el mismo.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | UQ `(account_id,id)`; FK a ficha |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta a atención de la ficha |
| `kind` | `text` | Sí | Sin valor | CHECK `weight`,`temperature`,`oxygen_saturation`,`heart_rate`,`blood_pressure` |
| `measured_at` | `timestamptz` | Sí | Sin valor | CHECK finito; fecha del hecho |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito |
| `method`,`body_site` | `text` | No | Nulo | Texto no vacío |
| `value` | `numeric` | No | Nulo | CHECK por tipo; finito por rechazo de NaN/infinity |
| `systolic_value`,`diastolic_value` | `numeric` | No | Nulo | CHECK por tipo y presencia |
| `unit` | `text` | Sí | Sin valor | CHECK de unidad fija por tipo |
| `record_status` | `text` | Sí | `valid` | CHECK común |
| `correction_reason` | `text` | No | Nulo | Texto no vacío |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo |

F94 ficha; F95 atención; F96/F97 autores; F98 diferida a historia. Índices `(account_id,patient_id,kind,record_status,measured_at,id)`, vínculo y autores. `kind`, paciente y unidad son inmutables por corrección.

| `kind` | Forma y rango técnico | Unidad exacta |
|---|---|---|
| `weight` | `value` 0,01–1000; componentes nulos | `kg` |
| `temperature` | `value` 20–45; componentes nulos | `Cel` |
| `oxygen_saturation` | `value` 0–100; componentes nulos | `%` |
| `heart_rate` | `value` 1–300; componentes nulos | `/min` |
| `blood_pressure` | `value` nulo; sistólico y/o diastólico 20–300, al menos uno presente | `mm[Hg]` |

Los límites son de captura, no umbrales clínicos. No se admiten otras unidades ni se inventa cero. La serie ordena `(measured_at,id)` y usa solo tomas válidas; la carga histórica no desplaza una toma posterior por `created_at`.

### 11.7 `patient_measurement_histories`

Columnas `account_id`,`id`,`patient_id`,`encounter_id`,`kind`,`measured_at`,`captured_at_local`,`method`,`body_site`,`value`,`systolic_value`,`diastolic_value`,`unit`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §11.6. PK `(account_id,id,version)`; F113 actual y F114 recibo; índice de recibo; append-only.

### 11.8 `patient_immunizations`

**Propietario:** `clinical_records`. Vacuna administrada en la atención, declarada o de tipo desconocido.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | UQ `(account_id,id)`; FK a ficha |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta a atención de la ficha |
| `vaccine_name` | `text` | Sí | Sin valor | Texto no vacío |
| `occurrence_date` | `text` | Sí | Sin valor | Fecha clínica parcial válida |
| `record_kind` | `text` | Sí | `unknown` | CHECK `administered_here`,`reported`,`unknown` |
| `source_type` | `text` | Sí | `unknown` | CHECK de fuente |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito |
| `product_name`,`dose_description`,`lot_number`,`route`,`body_site`,`location_text`,`administrator_name` | `text` | No | Nulo | Texto no vacío si presente |
| `record_status` | `text` | Sí | `valid` | CHECK común |
| `correction_reason` | `text` | No | Nulo | Texto no vacío |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo |

F99 ficha; F100 atención; F101/F102 autores; F103 diferida a historia. Índices `(account_id,patient_id,record_status,occurrence_date,id)`, vínculo y autores. `administered_here` exige `encounter_id` y atención válida en la aceptación; `reported`/`unknown` no afirman administración actual. No hay catálogo, recomendación, reacción o alergia automática.

### 11.9 `patient_immunization_histories`

Columnas `account_id`,`id`,`patient_id`,`encounter_id`,`vaccine_name`,`occurrence_date`,`record_kind`,`source_type`,`captured_at_local`,`product_name`,`dose_description`,`lot_number`,`route`,`body_site`,`location_text`,`administrator_name`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §11.8. PK `(account_id,id,version)`; F115 actual y F116 recibo; índice de recibo; append-only.

### 11.10 `patient_antecedents`

**Propietario:** `clinical_records`. Relato narrativo tipado, sin codificación o atribución automática.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | UQ `(account_id,id)`; FK a ficha |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta a atención de la ficha |
| `category` | `text` | Sí | Sin valor | CHECK `personal`,`family`,`other` |
| `content` | `text` | Sí | Sin valor | Texto no vacío |
| `related_person_description` | `text` | No | Nulo | Texto no vacío; obligatorio si `family` |
| `occurrence_date` | `text` | No | Nulo | Fecha clínica parcial válida |
| `source_type` | `text` | Sí | `unknown` | CHECK de fuente |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito |
| `record_status` | `text` | Sí | `valid` | CHECK común |
| `correction_reason` | `text` | No | Nulo | Texto no vacío |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo |

F104 ficha; F105 atención; F106/F107 autores; F108 diferida a historia. Índices `(account_id,patient_id,category,record_status,id)`, vínculo y autores. `family` no atribuye el relato como condición del paciente. Categoría y ficha no se reasignan por corrección.

### 11.11 `patient_antecedent_histories`

Columnas `account_id`,`id`,`patient_id`,`encounter_id`,`category`,`content`,`related_person_description`,`occurrence_date`,`source_type`,`captured_at_local`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §11.10. PK `(account_id,id,version)`; F117 actual y F118 recibo; índice de recibo; append-only.

### 11.12 `patient_clinical_timeline`

**Propietario:** `clinical_records`. Proyección actual reconstruible, sin segunda fuente editable ni contenido clínico.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | PK; FK a ficha |
| `entry_type` | `text` | Sí | Sin valor | PK; CHECK `encounter`,`note`,`measurement`,`immunization`,`antecedent`,`condition`,`allergy_intolerance` |
| `entry_id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7; referencia lógica a la fuente |
| `source_section` | `text` | Sí | Sin valor | CHECK coherente con tipo |
| `occurred_at` | `timestamptz` | No | Nulo | CHECK finito; instante o referencia explícita |
| `occurrence_date` | `text` | No | Nulo | Fecha parcial; no completar |
| `date_precision` | `text` | Sí | Sin valor | CHECK `instant`,`year`,`month`,`day`,`reference` |
| `sort_key` | `text` | Sí | Sin valor | Texto no vacío | Clave técnica estable, no afirmación de exactitud |
| `accepted_at` | `timestamptz` | Sí | Sin valor | CHECK finito | Aceptación de la versión actual |
| `entity_version` | `integer` | Sí | Sin valor | CHECK positivo | Versión de la fuente |
| `record_status` | `text` | Sí | Sin valor | CHECK común | Estado actual de la fuente |

PK `(account_id,patient_id,entry_type,entry_id)`; F119 a ficha. Índice `(account_id,patient_id,record_status,sort_key,entry_type,entry_id)` y `(account_id,patient_id,source_section,record_status,sort_key,entry_type,entry_id)`. La pareja `entry_type`/`source_section` se limita a `encounter/encounters`, `note/notes`, `measurement/measurements`, `immunization/immunizations`, `antecedent/antecedents`, `condition/conditions`, `allergy_intolerance/allergies`. Exactamente uno de `occurred_at`/`occurrence_date` es no nulo; su precisión coincide con el valor original o `reference`.

Atenciones/mediciones usan su instante exacto. Notas usan aceptación como referencia temporal, sin llamarla momento clínico. Vacunas/antecedentes conservan fecha parcial; antecedente sin fecha usa aceptación como `reference`. Condiciones/alergias usan inicio conocido o marca actual como `reference`, sin presentarla como inicio. `sort_key` se deriva sin cambiar el valor/precisión públicos y desempata por tipo/ID.

La fuente escribe/actualiza timeline en la misma aceptación. La migración de integración rellena Etapa 1 de forma idempotente; la proyección puede borrarse y reconstruirse desde estados actuales sin borrar historias. No se descarga como entidad adicional.

### 11.13 Integridad, conservación e inventario

F82–F119 continúan F01–F81. Las referencias actuales a ficha, cita, atención, profesional y autores usan RESTRICT; las de versión actual son NO ACTION diferidas. Las historias usan RESTRICT a actual y recibo. Los vínculos opcionales solo anulan su identificador; cuenta/paciente siguen NN.

El estado actual y su historia comparten contenido, versión y marcas; los controles diferidos exigen secuencia desde 1 sin huecos y máximo actual. La guarda de identidad existente se aplica a las cinco tablas actuales. `patient_clinical_timeline` se reconstruye y no recibe una FK polimórfica que no pueda expresar su destino; su escritura transaccional y las pruebas contra fuentes mantienen la correspondencia.

Las once tablas añaden 197 columnas y 38 FK; cinco columnas de permisos y la UQ técnica modifican tablas existentes. El inventario objetivo es **48 tablas, 622 columnas y 119 FK**. Las cifras son documentales y deberán contrastarse con las migraciones reales. No se purgan historias funcionales por retención técnica de 90 días.


## 12. Medicación declarada y planes de cuidados · revisión 1.4 para C04

**Estado:** diseño físico propuesto para T04 de [P-20261117-05-clinical-stage-3](../tasks/P-20261117-05-clinical-stage-3/plan.md), pendiente de C02/C04. No crea migraciones, modelos ni datos. Las reglas funcionales proceden de [patient-clinical-record.md §4.3.1](patient-clinical-record.md) (O09/O10 cerrados el 2026-11-17).

### 12.1 Cambios existentes y reglas comunes

`patient_conditions` añade UQ `(account_id,id,patient_id)` como destino del vínculo de planes; no cambia su ciclo ni sus estados.

`account_memberships` añade `declared_medications_access` y `care_plans_access`: dos columnas `text` NN, valor inicial `read_write`, CHECK `none`/`read`/`read_write`. `operation_receipts.clinical_section`, `sync_snapshots.clinical_sections` y `change_log.audience` amplían sus conjuntos cerrados con `declared_medications`,`care_plans`. Los cambios de nivel conservan versión, época, capturas, cursores y SSE de §§9–11.

Son ocho tablas nuevas: dos pares estado actual/historia para medicación declarada y cuatro pares para planes (plan, objetivo, acción y revisión). Reutilizan las reglas comunes de §11.1: IDs UUIDv7; FK `(account_id,patient_id)` a `account_patients` sin borrado en cascada ni reasignación; `record_status` `valid`/`entered-in-error` con anulación terminal; `version` secuencial con FK diferida e historia append-only; autores a `account_memberships` e historia a `operation_receipts`; instantes `timestamptz` finitos; fechas clínicas parciales en `text` (`YYYY`,`YYYY-MM`,`YYYY-MM-DD`) con validación de calendario; texto no vacío; efecto/historia/timeline/auditoría/recibo/grupo en una transacción.

Reglas propias de este bloque:

- La medicación declarada no es prescripción: no hay relación con recetas, catálogo, dispensación ni administración, y ninguna restricción exige vínculo con condición o atención.
- Los planes no exigen condición (`condition_id` nulo = plan preventivo). Cerrar, suspender o cancelar usa `plan_status`; sustituir una indicación conserva la fila anterior con su historia.
- Cumplir una acción (`completion_status`) no evalúa el objetivo: `evaluation_status` del objetivo se cambia solo en una evaluación explícita.
- Todas las filas de objetivos, acciones y revisiones referencian su plan por `(account_id,plan_id,patient_id)`; no cruzan fichas ni cuentas.

### 12.2 `declared_medications`

**Propietario:** `medications`. Lo que el paciente comunica que toma o tomó, aunque otro profesional lo indicara.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id,patient_id)`; CHECK UUIDv7 | Registro estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK | Cuenta de la ficha. |
| `patient_id` | `uuid` | Sí | Sin valor | UQ/FK | Paciente. |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta | Atención donde se comunicó, si existe. |
| `medication_name` | `text` | Sí | Sin valor | Texto no vacío | Nombre declarado; texto libre, sin catálogo. |
| `source_type` | `text` | Sí | `patient` | CHECK `patient`,`caregiver`,`other_professional`,`document` | Quién informa el dato. |
| `start_date` | `text` | No | Nulo | Fecha parcial válida | Inicio conocido del periodo. |
| `end_date` | `text` | No | Nulo | Fecha parcial válida | Fin conocido; posterior a inicio en la aceptación cuando ambos existen. |
| `dose_description` | `text` | No | Nulo | Texto no vacío | Dosis declarada; nulo = desconocida, no inventada. |
| `frequency_description` | `text` | No | Nulo | Texto no vacío | Frecuencia declarada; nulo = desconocida. |
| `prescriber_name` | `text` | No | Nulo | Texto no vacío | Prescriptor declarado; puede ser de otro profesional. |
| `route_description` | `text` | No | Nulo | Texto no vacío | Vía declarada, si se conoce. |
| `review_status` | `text` | Sí | `declared` | CHECK `declared`,`reviewed` | Revisión profesional; no cambia la fuente original. |
| `reviewed_at` | `timestamptz` | No | Nulo | CHECK finito | Momento de la revisión. |
| `reviewed_by_user_id` | `uuid` | No | Nulo | FK a pertenencia | Revisor; obligatorio si `reviewed`. |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito | Captura reportada. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez de la afirmación. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor inicial. |
| `updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Primera aceptación. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptación vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

CHECK de coherencia: `review_status='reviewed'` exige `reviewed_at` y `reviewed_by_user_id`; `declared` los exige nulos. F120 a ficha; F121 opcional `(account_id,encounter_id,patient_id)` a `clinical_encounters`; F122/F123 autores; F124 revisión a pertenencia; F125 diferida a historia. Índices B-tree `(account_id,patient_id,record_status,id)` para listas y `(account_id,patient_id,review_status,id)` para revisión pendiente; vínculo de atención y autores para sus FK.

Corregir conserva paciente, fuente e inicio cuando proceda; un vínculo de atención erróneo exige anular y crear otro registro. Marcar como revisado no modifica `medication_name` ni `source_type`. No hay CHECK de interacciones, adherencia ni consumo: esas funciones están excluidas.

### 12.3 `declared_medication_histories`

Contiene `account_id`,`id`,`patient_id`,`encounter_id`,`medication_name`,`source_type`,`start_date`,`end_date`,`dose_description`,`frequency_description`,`prescriber_name`,`route_description`,`review_status`,`reviewed_at`,`reviewed_by_user_id`,`captured_at_local`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con tipos/nulabilidad/conjuntos de §12.2 y campos técnicos NN.

PK `(account_id,id,version)`; F126 a `(account_id,id)` actual y F127 a recibo. Índice de recibo. Cada fila conserva el contenido resultante completo y es inmutable.

### 12.4 `care_plans`

**Propietario:** `care_plans`. Organiza el cuidado en el tiempo; admite planes preventivos sin condición.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id,patient_id)`; CHECK UUIDv7 | Plan estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK | Cuenta de la ficha. |
| `patient_id` | `uuid` | Sí | Sin valor | UQ/FK | Paciente. |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta | Atención de origen, si existe. |
| `condition_id` | `uuid` | No | Nulo | FK compuesta a `patient_conditions` | Problema relacionado; nulo = preventivo. |
| `title` | `text` | Sí | Sin valor | Texto no vacío | Nombre del plan. |
| `purpose` | `text` | No | Nulo | Texto no vacío | Finalidad; puede ser preventiva. |
| `start_date` | `text` | No | Nulo | Fecha parcial válida | Inicio previsto o acordado. |
| `expected_end_date` | `text` | No | Nulo | Fecha parcial válida | Fin previsto. |
| `plan_status` | `text` | Sí | `active` | CHECK `active`,`suspended`,`closed`,`cancelled` | Ciclo del plan, no validez de la afirmación. |
| `status_reason` | `text` | No | Nulo | Texto no vacío | Motivo de cierre/suspensión/cancelación. |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito | Captura reportada. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez, independiente de `plan_status`. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor inicial. |
| `updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Primera aceptación. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptación vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

CHECK de coherencia: `plan_status` distinto de `active` exige `status_reason`. F128 a ficha; F129 opcional a atención; F130 opcional `(account_id,condition_id,patient_id)` a `patient_conditions`; F131/F132 autores; F133 diferida a historia. Índices `(account_id,patient_id,plan_status,record_status,id)` y `(account_id,patient_id,record_status,id)`; vínculos y autores para sus FK. Paciente, condición y atención no se reasignan por corrección.

### 12.5 `care_plan_histories`

Contiene `account_id`,`id`,`patient_id`,`encounter_id`,`condition_id`,`title`,`purpose`,`start_date`,`expected_end_date`,`plan_status`,`status_reason`,`captured_at_local`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §12.4. PK `(account_id,id,version)`; F134 actual y F135 recibo; índice de recibo; append-only.

### 12.6 `care_plan_goals`

**Propietario:** `care_plans`. Objetivo del plan; narrativo o medible. Evaluarlo es distinto de cumplir acciones.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id)`; CHECK UUIDv7 | Objetivo estable. |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | UQ `(account_id,id,plan_id)` implícito por FK; FK a plan | Ámbito del plan. |
| `plan_id` | `uuid` | Sí | Sin valor | FK `(account_id,plan_id,patient_id)` | Plan del objetivo. |
| `description` | `text` | Sí | Sin valor | Texto no vacío | Qué se busca. |
| `goal_kind` | `text` | Sí | Sin valor | CHECK `narrative`,`measurable` | Tipo de objetivo. |
| `measurement_kind` | `text` | No | Nulo | CHECK `weight`,`temperature`,`oxygen_saturation`,`heart_rate`,`blood_pressure` | Medición de seguimiento cuando existe. |
| `reference_description` | `text` | No | Nulo | Texto no vacío | Punto de referencia inicial conocido. |
| `expected_result` | `text` | No | Nulo | Texto no vacío | Resultado esperado. |
| `target_value` | `numeric` | No | Nulo | Finito | Meta numérica cuando aplica. |
| `unit` | `text` | No | Nulo | Texto no vacío; coherente con `measurement_kind` en la aceptación | Unidad de la meta. |
| `due_date` | `text` | No | Nulo | Fecha parcial válida | Plazo de revisión. |
| `evaluation_status` | `text` | Sí | `pending` | CHECK `pending`,`achieved`,`not_achieved` | Evaluación profesional del objetivo. |
| `evaluated_at` | `timestamptz` | No | Nulo | CHECK finito | Momento de la evaluación. |
| `evaluated_by_user_id` | `uuid` | No | Nulo | FK a pertenencia | Evaluador. |
| `evaluation_note` | `text` | No | Nulo | Texto no vacío | Nota opcional de la evaluación; nula en filas anteriores a 20261118_05. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias | Autores. |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptaciones. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

CHECK de coherencia: `goal_kind='measurable'` exige al menos una de `target_value`,`unit`,`measurement_kind`; `evaluation_status` distinto de `pending` exige `evaluated_at` y `evaluated_by_user_id`. F136 a plan; F137/F138 autores; F139 evaluador a pertenencia; F140 diferida a historia. Índices `(account_id,plan_id,record_status,id)` y `(account_id,patient_id,record_status,id)`; autores para sus FK. La evaluación nunca se deriva de acciones completadas.

### 12.7 `care_plan_goal_histories`

Contiene `account_id`,`id`,`patient_id`,`plan_id`,`description`,`goal_kind`,`measurement_kind`,`reference_description`,`expected_result`,`target_value`,`unit`,`due_date`,`evaluation_status`,`evaluated_at`,`evaluated_by_user_id`,`evaluation_note`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §12.6. PK `(account_id,id,version)`; F141 actual y F142 recibo; índice de recibo; append-only.

### 12.8 `care_plan_actions`

**Propietario:** `care_plans`. Acción acordada con responsable y periodo; cumplirla no evalúa el objetivo.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id)`; CHECK UUIDv7 | Acción estable. |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | FK a plan | Ámbito del plan. |
| `plan_id` | `uuid` | Sí | Sin valor | FK `(account_id,plan_id,patient_id)` | Plan de la acción. |
| `goal_id` | `uuid` | No | Nulo | FK `(account_id,goal_id,patient_id)` a objetivo del mismo plan | Objetivo al que contribuye, si existe. |
| `description` | `text` | Sí | Sin valor | Texto no vacío | Actividad acordada. |
| `responsible_user_id` | `uuid` | No | Nulo | FK a pertenencia | Responsable; nulo = sin responsable concreto. |
| `due_date` | `text` | No | Nulo | Fecha parcial válida | Fecha prevista. |
| `completion_status` | `text` | Sí | `not_completed` | CHECK `not_completed`,`completed` | Actividad realizada o no. |
| `completed_at` | `timestamptz` | No | Nulo | CHECK finito | Momento del cumplimiento. |
| `completion_note` | `text` | No | Nulo | Texto no vacío | Constancia del cumplimiento. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias | Autores. |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptaciones. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

CHECK de coherencia: `completion_status='completed'` exige `completed_at`; `goal_id` debe pertenecer al mismo plan. F143 a plan; F144 a objetivo; F145 responsable y F146/F147 autores a pertenencias; F148 diferida a historia. Índices `(account_id,plan_id,record_status,id)` y `(account_id,patient_id,record_status,id)`. Sustituir una indicación conserva la acción anterior en historia; no se borra.

### 12.9 `care_plan_action_histories`

Contiene `account_id`,`id`,`patient_id`,`plan_id`,`goal_id`,`description`,`responsible_user_id`,`due_date`,`completion_status`,`completed_at`,`completion_note`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §12.8. PK `(account_id,id,version)`; F149 actual y F150 recibo; índice de recibo; append-only.

### 12.10 `care_plan_reviews`

**Propietario:** `care_plans`. Revisión fechada del plan con hallazgos; evalúa objetivos sin confundirlos con actividades.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id)`; CHECK UUIDv7 | Revisión estable. |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | FK a plan | Ámbito del plan. |
| `plan_id` | `uuid` | Sí | Sin valor | FK `(account_id,plan_id,patient_id)` | Plan revisado. |
| `reviewed_at` | `timestamptz` | Sí | Sin valor | CHECK finito | Momento de la revisión. |
| `summary` | `text` | Sí | Sin valor | Texto no vacío | Síntesis de la revisión. |
| `findings` | `text` | No | Nulo | Texto no vacío | Hallazgos y notas. |
| `next_review_date` | `text` | No | Nulo | Fecha parcial válida | Próxima revisión prevista. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias | Autores. |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptaciones. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

F151 a plan; F152/F153 autores; F154 diferida a historia. Índices `(account_id,plan_id,record_status,reviewed_at,id)` y `(account_id,patient_id,record_status,id)`. La revisión registra lo comunicado y las mediciones disponibles como texto referenciado; no copia valores de otras tablas ni crea hechos nuevos.

### 12.11 `care_plan_review_histories`

Contiene `account_id`,`id`,`patient_id`,`plan_id`,`reviewed_at`,`summary`,`findings`,`next_review_date`,`record_status`,`correction_reason`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`, con reglas de §12.10. PK `(account_id,id,version)`; F155 actual y F156 recibo; índice de recibo; append-only.

### 12.12 Timeline

`patient_clinical_timeline` añade `declared_medication` y `care_plan` a `entry_type`, con `source_section` `declared_medications` y `care_plans`. La medicación usa `start_date` como `occurrence_date` (precisión `year`/`month`/`day`) o marca de aceptación como `reference` cuando falta; el plan usa `start_date` o `reference`. T31 evaluará si objetivos, acciones y revisiones entran al timeline; este diseño no los incluye.

### 12.13 Integridad, conservación e inventario

F120–F156 continúan F01–F119 con las mismas reglas: actuales RESTRICT a ficha, atención, condición y autores; FK de versión NO ACTION diferida; historias RESTRICT a actual y recibo. Los CHECK de coherencia revisados en aceptación complementan, no sustituyen, la autorización por sección. Los objetivos, acciones y revisiones no pueden referenciar planes de otra ficha por la forma de la FK compuesta.

Las ocho tablas añaden 173 columnas y 37 FK; dos columnas de permisos y los conjuntos cerrados modifican tablas existentes; el timeline amplía dos conjuntos. El inventario objetivo pasa a **56 tablas, 795 columnas y 156 FK**. Las cifras son documentales y deberán contrastarse con las migraciones reales. No se purgan historias funcionales por retención técnica de 90 días.


## 13. Informes, resultados y adjuntos · revisión 1.4 para C04

**Estado:** diseño físico propuesto para T05 de [P-20261117-05-clinical-stage-3](../tasks/P-20261117-05-clinical-stage-3/plan.md), pendiente de C02/C06. No crea migraciones, modelos ni datos. Las reglas funcionales proceden de [patient-clinical-record.md §4.3.1](patient-clinical-record.md) (O12 cerrado el 2026-11-17).

### 13.1 Cambios existentes y reglas comunes

`account_memberships` añade `diagnostic_reports_access`: columna `text` NN, valor inicial `read_write`, CHECK `none`/`read`/`read_write`. `operation_receipts.clinical_section`, `sync_snapshots.clinical_sections` y `change_log.audience` amplían sus conjuntos cerrados con `diagnostic_reports`. Los cambios de nivel conservan versión, época, capturas, cursores y SSE de §§9–11.

Son seis tablas nuevas: informe y resultado como pares estado actual/historia, y adjunto como par de metadatos/historia. Reutilizan las reglas comunes de §11.1 y las reglas propias de §12.1.

Reglas propias de este bloque:

- El informe original y los resultados estructurados son entidades distintas; el PDF u otro archivo es un adjunto privado y nunca sustituye a los resultados.
- La corrección de un informe crea una nueva versión del mismo informe y anula los resultados de la versión anterior en la misma aceptación; el contenido anterior queda en historias. Solo hay un conjunto de resultados válidos por informe.
- Los adjuntos guardan solo metadatos y huella; los bytes viven en almacenamiento de objetos S3 privado fuera de la base, del journal y de los logs. `storage_key` es una clave interna, nunca una URL pública.
- Un adjunto puede existir sin informe (carga previa al vínculo); no acredita informe ni resultado. La descarga reautoriza en `diagnostic_reports` antes de entregar bytes.
- No hay extracción automática, intervalo universal por nombre de prueba ni integración con laboratorios.

### 13.2 `diagnostic_reports`

**Propietario:** `diagnostic_results`. Informe recibido de una fuente diagnóstica; lo corregible es el registro, no el documento original.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id,patient_id)`; CHECK UUIDv7 | Informe estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK | Cuenta de la ficha. |
| `patient_id` | `uuid` | Sí | Sin valor | UQ/FK | Paciente. |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta | Atención relacionada, si existe. |
| `source_name` | `text` | Sí | Sin valor | Texto no vacío | Laboratorio, clínica u origen. |
| `source_type` | `text` | Sí | `unknown` | CHECK de fuente | Cómo se conoce el origen. |
| `sample_date` | `text` | No | Nulo | Fecha parcial válida | Fecha de muestra/estudio. |
| `issued_date` | `text` | No | Nulo | Fecha parcial válida | Fecha de emisión del informe. |
| `report_kind` | `text` | Sí | Sin valor | CHECK `laboratory`,`imaging`,`pathology`,`other` | Tipo de informe. |
| `report_status` | `text` | Sí | Sin valor | CHECK `preliminary`,`final` | Preliminar o final según el informe. |
| `attachment_id` | `uuid` | No | Nulo | FK compuesta | Adjunto del documento original, si existe. |
| `clinical_summary` | `text` | No | Nulo | Texto no vacío | Resumen libre del profesional; no extrae datos. |
| `captured_at_local` | `timestamptz` | No | Nulo | CHECK finito | Captura reportada. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez del registro. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo de la corrección vigente. |
| `created_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor inicial. |
| `updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencia | Autor vigente. |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito | Primera aceptación; fecha de carga. |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptación vigente. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual; la corrección la incrementa. |

F157 a ficha; F158 opcional a atención; F159 opcional a adjunto; F160/F161 autores; F162 diferida a historia. Índices `(account_id,patient_id,record_status,sample_date,id)` y `(account_id,patient_id,record_status,id)`; vínculos y autores para sus FK. Corregir no cambia paciente ni fuente; `report_status` final puede pasar a una nueva versión solo por corrección. La fecha de carga (`created_at`) no se presenta como fecha clínica.

### 13.3 `diagnostic_report_histories`

Contiene las columnas de §13.2 más `action`,`actor_user_id`,`operation_id`,`changed_at`, con tipos/nulabilidad/conjuntos del estado resultante y campos técnicos NN. PK `(account_id,id,version)`; F163 a `(account_id,id)` actual y F164 a recibo. Índice de recibo; append-only. La versión corregida conserva el contenido anterior completo.

### 13.4 `diagnostic_report_results`

**Propietario:** `diagnostic_results`. Resultado estructurado de un informe; unidad obligatoria solo para valores numéricos.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id)`; CHECK UUIDv7 | Resultado estable. |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | FK a informe | Ámbito de la ficha. |
| `report_id` | `uuid` | Sí | Sin valor | FK `(account_id,report_id,patient_id)` | Informe del resultado. |
| `analyte_name` | `text` | Sí | Sin valor | Texto no vacío | Qué se midió; texto libre. |
| `result_kind` | `text` | Sí | Sin valor | CHECK `numeric`,`text` | Forma del valor. |
| `value` | `numeric` | No | Nulo | Finito | Valor numérico. |
| `text_value` | `text` | No | Nulo | Texto no vacío | Valor no numérico. |
| `unit` | `text` | No | Nulo | Texto no vacío; obligatorio si `numeric` | Unidad del valor. |
| `reference_low`,`reference_high` | `numeric` | No | Nulo | Finito; `high >= low` | Intervalo del informe. |
| `reference_text` | `text` | No | Nulo | Texto no vacío | Referencia textual del informe. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez; la corrección anula la versión anterior. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias | Autores. |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptaciones. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

CHECK de coherencia: `result_kind='numeric'` exige `value` y `unit` y prohíbe `text_value`; `text` exige `text_value` y prohíbe `value`,`unit`. Exactamente una referencia por fila: intervalo (`reference_low`/`reference_high`, al menos uno presente y ordenado) o `reference_text`; la aceptación verifica que proceden del informe. No hay CHECK de rango por analyte ni banderas: eso sería interpretación. F165 a informe; F166/F167 autores; F168 diferida a historia. Índices `(account_id,report_id,record_status,id)` y `(account_id,patient_id,record_status,id)`.

### 13.5 `diagnostic_report_result_histories`

Contiene las columnas de §13.4 más `action`,`actor_user_id`,`operation_id`,`changed_at`. PK `(account_id,id,version)`; F169 actual y F170 recibo; índice de recibo; append-only.

### 13.6 `report_attachments`

**Propietario:** `diagnostic_results`. Metadatos del archivo privado; los bytes están en S3 y no se tocan en la transacción.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id,patient_id)`; CHECK UUIDv7 | Adjunto estable. |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | FK a ficha | Ámbito. |
| `file_name` | `text` | Sí | Sin valor | Texto no vacío | Nombre original. |
| `content_type` | `text` | Sí | Sin valor | Texto no vacío | Tipo MIME declarado y verificado en carga. |
| `byte_size` | `bigint` | Sí | Sin valor | CHECK positivo y `<= 15728640` (`ck_report_attachments_byte_size_max`, 15 MiB) | Tamaño verificado. |
| `sha256` | `text` | Sí | Sin valor | Texto fijo 64 hex; índice no único `ix_report_attachments_account_sha256 (account_id, sha256)` | Huella de integridad calculada en carga. |
| `storage_key` | `text` | Sí | Sin valor | Texto no vacío; UQ no parcial `uq_report_attachments_storage_key (account_id, storage_key)` | Clave interna en objeto-almacén; nunca URL. |
| `uploaded_at` | `timestamptz` | Sí | Sin valor | CHECK finito | Carga confirmada. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional. |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias | Autores. |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptaciones. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión actual. |

F171 a ficha; F172/F173 autores; F174 diferida a historia. Índices `(account_id,patient_id,record_status,id)`, único no parcial `uq_report_attachments_storage_key (account_id,storage_key)`, no único `ix_report_attachments_account_sha256 (account_id,sha256)` e índice parcial `ix_operation_receipts_attachment_uploads (account_id,entity_key) WHERE action='UploadReportAttachment' AND entity_type='report_attachment' AND status='accepted'` en `operation_receipts` (migración `20261230_01`, `D66`). La carga confirma bytes y huella fuera de `transaction(db)`; ante fallo de commit o carrera perdida, compensa borrando el objeto con `report_storage.delete()` fuera de la transacción. Conocer `storage_key` no concede acceso: la descarga exige autorización vigente y entrega los bytes con `X-Content-Type-Options: nosniff` por una ruta reautorizada.

### 13.7 `report_attachment_histories`

Contiene las columnas de §13.6 más `action`,`actor_user_id`,`operation_id`,`changed_at`. PK `(account_id,id,version)`; F175 actual y F176 recibo; índice de recibo; append-only.

### 13.8 Corrección y vigencia

Corregir un informe (E18) es una operación sobre el mismo `id`: incrementa `version` del informe, anula con `record_status='entered-in-error'` los resultados de la versión anterior y crea los resultados corregidos en la misma aceptación. Las historias conservan el contenido anterior; las consultas vigentes filtran `record_status='valid'`, por lo que no hay puntos duplicados. Un resultado válido nunca se edita in place: la corrección crea otra versión del resultado. El adjunto original se conserva; un informe corregido puede añadir otro adjunto sin borrar el anterior.

### 13.9 Timeline

`patient_clinical_timeline` añade `diagnostic_report` a `entry_type`, con `source_section` `diagnostic_reports`. Usa `sample_date` como `occurrence_date` (precisión conservada) o `issued_date`; sin ambas, marca de aceptación como `reference`. Los resultados y adjuntos no son entradas de timeline propias.

### 13.10 Integridad, conservación e inventario

F157–F176 continúan F01–F156 con las mismas reglas de §11.13/§12.13. La FK de informe a adjunto y las de resultados a informe usan la forma compuesta que impide cruzar fichas; el adjunto sin informe es legal y no acredita nada. Las seis tablas añaden 124 columnas y 20 FK; una columna de permiso y los conjuntos cerrados modifican tablas existentes; el timeline amplía un conjunto. El inventario objetivo pasa a **62 tablas, 919 columnas y 176 FK**. Las cifras son documentales y deberán contrastarse con las migraciones reales. Los bytes en S3 quedan fuera del recuento y su retención sigue la política operativa pendiente.


## 14. Plantillas, especialidad y analítica · revisión 1.4 para C04

**Estado:** diseño físico propuesto para T06 de [P-20261117-05-clinical-stage-3](../tasks/P-20261117-05-clinical-stage-3/plan.md), pendiente de C02. No crea migraciones, modelos ni datos. Las reglas funcionales proceden de [patient-clinical-record.md §4.3.1](patient-clinical-record.md) (O11/O13 cerrados el 2026-11-17). El diccionario odontológico concreto se fija en T22 y sus tablas en T23; esta sección define el mecanismo de plantillas y el almacén analítico.

### 14.1 Cambios existentes y reglas comunes

`account_memberships` añade `specialty_templates_access` y `clinical_analytics_access`: columnas `text` NN, valor inicial `read_write`, CHECK `none`/`read`/`read_write`. `operation_receipts.clinical_section`, `sync_snapshots.clinical_sections` y `change_log.audience` amplían sus conjuntos cerrados con `specialty_templates`; las consultas analíticas heredan la sección `measurements` de las mediciones que usan como entrada, y `clinical_analytics` gobierna las proyecciones derivadas. Los cambios de nivel conservan versión, época, capturas, cursores y SSE de §§9–11.

Son seis tablas nuevas en el almacén operativo (plantilla, campo, registro y valor, cada uno con su historia donde aplica) más dos grupos en el almacén analítico separado. Reutilizan las reglas comunes de §11.1.

Reglas propias de este bloque:

- Las plantillas las define el propietario de la cuenta; son datos de la cuenta, no configuración global. No hay editor libre ni almacén JSON clínico: los campos se declaran con tipo cerrado y los valores se guardan en columnas tipadas.
- Cambiar una plantilla crea una versión nueva; los registros creados con versiones anteriores conservan su `(template_id, template_version)` y su significado. Ningún valor normal, diagnóstico o respuesta se genera por defecto: los campos ausentes quedan ausentes.
- El almacén analítico vive en PostgreSQL analítico separado; el ETL avanza con cursor durable y reconstruye proyecciones desde entradas/versiones identificables. Los conjuntos cerrados y permisos del almacén operativo no se copian: cada consulta analítica reautoriza contra el operativo.

### 14.2 `specialty_templates`

**Propietario:** `specialties`. Plantilla de captura para un uso clínico concreto, versionada.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id)`; CHECK UUIDv7 | Plantilla estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK a cuenta | Cuenta propietaria de la definición. |
| `name` | `text` | Sí | Sin valor | Texto no vacío | Nombre de la plantilla. |
| `specialty` | `text` | Sí | Sin valor | CHECK `dentistry` | Especialidad; solo la primera elegida. |
| `template_status` | `text` | Sí | `active` | CHECK `active`,`retired` | Retirar no borra versiones ni registros. |
| `change_note` | `text` | No | Nulo | Texto no vacío | Qué cambia en esta versión. |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias | Autores. |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptaciones. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión vigente de la plantilla. |

F177 a cuenta; F178/F179 autores; F180 diferida a historia. Índices `(account_id,template_status,id)` y autores. Publicar una versión nueva incrementa `version` y copia los campos vigentes a filas de la nueva versión en la misma aceptación; no modifica versiones anteriores.

### 14.3 `specialty_template_histories`

Contiene `account_id`,`id`,`name`,`specialty`,`template_status`,`change_note`,`version`,`action`,`actor_user_id`,`operation_id`,`changed_at`. PK `(account_id,id,version)`; F181 actual y F182 recibo; append-only. Cada fila es una versión completa e inmutable de la plantilla.

### 14.4 `specialty_template_fields`

**Propietario:** `specialties`. Campo tipado de una versión de plantilla.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 | Campo estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ compuesta | Cuenta. |
| `template_id` | `uuid` | Sí | Sin valor | FK `(account_id,template_id)` a versión vigente | Plantilla del campo. |
| `template_version` | `integer` | Sí | Sin valor | CHECK positivo | Versión a la que pertenece. |
| `field_key` | `text` | Sí | Sin valor | Texto no vacío | Clave estable del campo dentro de la versión. |
| `label` | `text` | Sí | Sin valor | Texto no vacío | Etiqueta visible. |
| `field_kind` | `text` | Sí | Sin valor | CHECK `text`,`number`,`boolean`,`date_partial` | Tipo cerrado; sin JSON libre. |
| `required` | `boolean` | Sí | `false` | — | Obligatorio al capturar. |
| `options` | `text` | No | Nulo | Lista cerrada separada por `|` | Solo para campos con opciones; no inventa respuestas. |
| `display_order` | `integer` | Sí | Sin valor | CHECK positivo | Orden de captura. |

UQ `(account_id,template_id,template_version,field_key)`. F183 a plantilla; la aceptación verifica que `template_version` coincide con la versión vigente al crear campos. Índice UQ. Los campos de versiones anteriores se conservan para lectura histórica y no se editan.

### 14.5 `specialty_records`

**Propietario:** `specialties`. Registro capturado con una versión concreta de plantilla.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; UQ `(account_id,id,patient_id)`; CHECK UUIDv7 | Registro estable. |
| `account_id` | `uuid` | Sí | Sin valor | UQ/FK | Cuenta. |
| `patient_id` | `uuid` | Sí | Sin valor | UQ/FK | Ficha. |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta | Atención, si existe. |
| `template_id` | `uuid` | Sí | Sin valor | FK `(account_id,template_id)` | Plantilla usada. |
| `template_version` | `integer` | Sí | Sin valor | CHECK positivo | Versión aplicada; inmutable. |
| `recorded_at` | `timestamptz` | Sí | Sin valor | CHECK finito | Momento del hecho o captura. |
| `record_status` | `text` | Sí | `valid` | CHECK común | Validez. |
| `correction_reason` | `text` | No | Nulo | Texto no vacío | Motivo opcional vigente. |
| `created_by_user_id`,`updated_by_user_id` | `uuid` | Sí | Sin valor | FK a pertenencias | Autores. |
| `created_at`,`updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK temporal/finito | Aceptaciones. |
| `version` | `integer` | Sí | 1 | FK diferida; CHECK positivo | Versión del registro. |

F184 a ficha; F185 opcional a atención; F186 a plantilla; F187/F188 autores; F189 diferida a `specialty_record_histories`. Índices `(account_id,patient_id,record_status,id)` y `(account_id,template_id,template_version,id)`. Corregir no cambia plantilla ni versión aplicada.

### 14.6 `specialty_record_histories`

Contiene las columnas de §14.5 más `action`,`actor_user_id`,`operation_id`,`changed_at`. PK `(account_id,id,version)`; F190 actual y F191 recibo; append-only. La historia conserva la versión de plantilla con la que se capturó.

### 14.7 `specialty_record_values`

**Propietario:** `specialties`. Valor tipado de un campo; las columnas tipadas sustituyen a cualquier JSON clínico.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 | Valor estable. |
| `account_id`,`patient_id` | `uuid` | Sí | Sin valor | FK a registro | Ámbito. |
| `record_id` | `uuid` | Sí | Sin valor | FK `(account_id,record_id,patient_id)` | Registro del valor. |
| `field_key` | `text` | Sí | Sin valor | Texto no vacío | Campo de la versión aplicada. |
| `value_text` | `text` | No | Nulo | Texto no vacío | Valor textual. |
| `value_number` | `numeric` | No | Nulo | Finito | Valor numérico. |
| `value_boolean` | `boolean` | No | Nulo | — | Valor sí/no. |
| `value_date` | `text` | No | Nulo | Fecha parcial válida | Valor de fecha. |
| `version` | `integer` | Sí | Sin valor | CHECK positivo | Versión del registro a la que pertenece. |

UQ `(account_id,record_id,field_key,version)`. F192 a registro; índice UQ y `(account_id,patient_id,field_key)`. CHECK de coherencia: exactamente una columna de valor no nula; el tipo debe coincidir con `field_kind` del campo en la versión aplicada, verificado en la aceptación. Los campos ausentes no se crean: ausencia frente a null se conserva. La corrección del registro crea versiones nuevas de los valores cambiados en la misma aceptación.

### 14.8 Almacén analítico separado

**Propietario:** `analytics`. PostgreSQL analítico distinto del operativo; sin permisos del operativo ni contenido clínico adicional. Dos tablas de proyección y una de referencias OMS versionadas; su migración pertenece al T26.

`analytic_measurement_points`: punto de serie reconstruible.

| Columna | Tipo | Regla |
|---|---|---|
| `account_id`,`patient_id` | `uuid` | Ámbito de la ficha. |
| `measurement_kind` | `text` | CHECK de las cinco mediciones. |
| `measured_at` | `timestamptz` | Fecha del hecho; orden de la serie. |
| `value`,`systolic_value`,`diastolic_value` | `numeric` | Como la toma fuente. |
| `unit` | `text` | Unidad de la serie. |
| `source_measurement_id` | `uuid` | Toma de origen. |
| `source_version` | `integer` | Versión de la toma que produjo el punto. |
| `etl_batch` | `bigint` | Lote de avance; reintento idempotente por `(source_measurement_id,source_version)`. |

UQ `(account_id,patient_id,measurement_kind,measured_at,source_measurement_id,source_version)`. La corrección de una toma produce un punto nuevo con `source_version` distinto y retira el anterior en el mismo lote; la serie consulta solo el punto vigente por entrada.

`analytic_etl_state`: cursor durable por cuenta.

| Columna | Tipo | Regla |
|---|---|---|
| `account_id` | `uuid` | PK parcial. |
| `last_change_seq` | `bigint` | Frontera consumida del journal. |
| `updated_at` | `timestamptz` | Último avance confirmado; `DEFAULT CURRENT_TIMESTAMP` y `UpdatedDate.onupdate` en ORM/Core. |

El ETL reclama, procesa y confirma avance con los efectos; una caída reanuda desde `last_change_seq` sin duplicar puntos por la UQ de origen/versión. La reconstrucción borra proyecciones y vuelve a correr desde cero con el mismo resultado.

`who_reference_values`: referencias OMS verificadas en T28.

| Columna | Tipo | Regla |
|---|---|---|
| `reference_code` | `text` | CHECK `who2006`,`who2007`; versión identificable. |
| `indicator` | `text` | CHECK `weight_for_age`,`length_height_for_age`,`weight_for_length`,`bmi_for_age`. |
| `sex` | `text` | CHECK `male`,`female`. |
| `age_days` | `integer` | CHECK positivo; edad al día del cálculo. |
| `metric` | `text` | CHECK `median`,`sd`,`z_scores`,`percentiles` según lo verificado en T28. |
| `value` | `numeric` | Valor de referencia documentado. |

UQ `(reference_code,indicator,sex,age_days,metric)`. Ninguna fila fuera del rango publicado de su referencia; el cálculo rechaza edades fuera de rango con límite explícito (E20). Los datos se incorporan solo tras T28 con fuente, versión y licencia registradas.

### 14.9 Timeline e inventario

`patient_clinical_timeline` añade `specialty_record` a `entry_type`, con `source_section` `specialty_templates`, usando `recorded_at` como instante. Las seis tablas operativas añaden 94 columnas y 15 FK; dos columnas de permiso y los conjuntos cerrados modifican tablas existentes. El inventario operativo objetivo pasa a **68 tablas, 1013 columnas y 191 FK**; las tres tablas analíticas viven fuera de ese inventario. Las cifras son documentales y deberán contrastarse con las migraciones reales.

## 15. Odontograma de la primera especialidad · revisión 1.5 para C08

**Estado:** diseño físico propuesto para T23 de [P-20261117-05-clinical-stage-3](../tasks/P-20261117-05-clinical-stage-3/plan.md), pendiente de C08. El diccionario clínico (FDI, superficies, hallazgos, actuaciones) está en [patient-clinical-record.md §4.3.2](patient-clinical-record.md); solo odontología, sin afirmar otras especialidades.

`account_memberships` reutiliza `specialty_templates_access` (los hallazgos y actuaciones comparten la sección de la especialidad). `operation_receipts.clinical_section`, `sync_snapshots.clinical_sections` y `change_log.audience` ya incluyen `specialty_templates` desde la revisión 1.4.

Dos pares estado actual/historia con las reglas comunes de §11.1:

### 15.1 `dental_findings`

**Propietario:** `specialties`. Hallazgo vigente por pieza/superficie/tipo.

| Columna | Tipo | Regla |
|---|---|---|
| `id`,`account_id`,`patient_id` | `uuid` | PK/UQ compuesta; CHECK UUIDv7 |
| `encounter_id` | `uuid` | Opcional; FK a atención de la ficha |
| `tooth_fdi` | `smallint` | CHECK: (11–48 y diente 1–8) o (51–85 y diente 1–5) |
| `surface` | `text` | Nulo o CHECK `vestibular`,`palatina`,`lingual`,`mesial`,`distal`,`oclusal`,`incisal`,`cervical` |
| `finding_kind` | `text` | CHECK `healthy`,`caries`,`missing`,`filling`,`crown`,`fracture`,`other` |
| `finding_status` | `text` | `active`/`resolved`; resolver conserva historia |
| `note` | `text` | Nota libre opcional |
| `recorded_date` | `text` | Fecha parcial del hecho |
| `record_status`,`correction_reason` | `text` | CHECK común |
| autores, instantes, `version` | | Reglas comunes; historia `dental_finding_histories` |

UQ parcial vigente: `UNIQUE (account_id,patient_id,tooth_fdi,surface,finding_kind) WHERE record_status='valid' AND finding_status='active' AND surface IS NOT NULL` y la misma variante con `surface IS NULL`. Índices por ficha y por pieza.

### 15.2 `dental_treatments`

**Propietario:** `specialties`. Actuación vinculada al hallazgo.

| Columna | Tipo | Regla |
|---|---|---|
| `id`,`account_id`,`patient_id` | `uuid` | PK/UQ compuesta |
| `finding_id` | `uuid` | FK `(account_id,finding_id,patient_id)` a hallazgo de la ficha |
| `treatment_kind` | `text` | CHECK `cleaning`,`filling`,`crown`,`extraction`,`other` |
| `treatment_status` | `text` | `planned`/`performed` |
| `performed_date` | `text` | Fecha parcial; obligatoria si `performed` |
| `note` | `text` | Opcional |
| `record_status`,`correction_reason`, autores, instantes, `version` | | Reglas comunes; historia `dental_treatment_histories` |

CHECK: `treatment_status='performed'` exige `performed_date`. No hay derivación clínica automática entre hallazgo y actuación.


## 16. Vademecum global · diseño para C01

Diseño físico de [P-20261122-01-vademecum-read-api](../tasks/P-20261122-01-vademecum-read-api/plan.md), pendiente de aceptación e implementación. Añade cinco tablas al esquema `nightingale`, sin modificar tablas existentes, sync, datos clínicos o medicación declarada. Los IDs textuales y registros conservan la forma de la fuente; las tablas de relación no tienen UUID propio. No hay FK a cuentas porque el contenido es global, ni FK de ingredientes canónicos a monografías porque un ID puede estar no resuelto.

### 16.1 `vademecum_datasets`

Una fila por archivo importado y huella. El contenido del release no se edita; solo cambia `active` durante la activación transaccional.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `source_sha256` | `text` | Sí | Sin valor | UQ; CHECK 64 hex minúsculos |
| `schema_version` | `text` | Sí | Sin valor | CHECK `1.0.0` |
| `registry_cutoff_date` | `date` | Sí | Sin valor | CHECK finito |
| `medical_notice` | `text` | Sí | Sin valor | CHECK no vacío |
| `imported_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `active` | `boolean` | Sí | `false` | Parte de índice único parcial |

Índice único parcial sobre `(active)` con `WHERE active`: como máximo un release activo. La huella repetida se recupera sin insertar ni cambiar el release activo. Los releases antiguos se conservan; no hay retención automática en esta versión.

### 16.2 `vademecum_products`

Una fila por producto vigente del release. `active_ingredient_text` puede ser cadena vacía porque la fuente contiene productos sin principio activo; no se inventa contenido.

| Columna | Tipo | Obligatoria | Clave / regla |
|---|---|---|---|
| `dataset_id` | `uuid` | Sí | PK/FK compuesta a `vademecum_datasets.id` |
| `registration_number` | `text` | Sí | PK; no vacío; forma fuente |
| `name` | `text` | Sí | No vacío |
| `active_ingredient_text` | `text` | Sí | Admite vacío |
| `approved_at` | `timestamptz` | Sí | CHECK finito |
| `valid_until` | `timestamptz` | Sí | CHECK finito |
| `representative` | `text` | Sí | No vacío |
| `manufacturer` | `text` | No | No vacío si presente |
| `ingredient_link_status` | `text` | Sí | CHECK con los diez estados del contrato |
| `ingredient_resolution` | `text` | Sí | CHECK con los cinco estados del contrato |
| `product_reference` | `jsonb` | No | CHECK objeto si presente; esquema validado al importar/responder |
| `search_text` | `text` | Sí | Texto normalizado y acotado de §13.3 de api-v1 |

PK `(dataset_id,registration_number)`; FK `dataset_id` RESTRICT. Índice `(dataset_id,name,registration_number)` para orden estable. `product_reference` conserva `scope`, `monographIds`, `sources` y `matchNote`, nunca oficios o administración fuente. `search_text` reúne solo nombre, registro, principio activo, IDs canónicos y nombre/alias/ATC de monografías vinculadas. No contiene secciones clínicas ni datos suplementarios/históricos.

### 16.3 `vademecum_product_ingredients`

| Columna | Tipo | Obligatoria | Clave / regla |
|---|---|---|---|
| `dataset_id` | `uuid` | Sí | PK/FK de producto |
| `registration_number` | `text` | Sí | PK/FK de producto |
| `ingredient_id` | `text` | Sí | PK; ID canónico textual no vacío |

PK `(dataset_id,registration_number,ingredient_id)`; FK compuesta `(dataset_id,registration_number)` a productos, RESTRICT. Índice `(dataset_id,ingredient_id,registration_number)` para la referencia inversa. No hay nombre derivado ni FK a monografía: el ID puede no estar resuelto.

### 16.4 `vademecum_monographs`

| Columna | Tipo | Obligatoria | Clave / regla |
|---|---|---|---|
| `dataset_id` | `uuid` | Sí | PK/FK a dataset |
| `id` | `text` | Sí | PK; patrón de ID del esquema fuente |
| `name` | `text` | Sí | No vacío |
| `atc_code` | `text` | Sí | Admite vacío según la fuente |
| `document` | `jsonb` | Sí | CHECK objeto; documento 1.0.0 completo validado |
| `search_text` | `text` | Sí | Solo nombre, alias y ATC normalizados |

PK `(dataset_id,id)`; FK `dataset_id` RESTRICT. Índice `(dataset_id,name,id)` para orden estable. `document` conserva todas las secciones, fuentes, procedencia y revisión. No se agregan columnas clínicas consultables ni se incluye texto clínico en `search_text`.

### 16.5 `vademecum_product_monographs`

| Columna | Tipo | Obligatoria | Clave / regla |
|---|---|---|---|
| `dataset_id` | `uuid` | Sí | PK y parte de ambas FK |
| `registration_number` | `text` | Sí | PK/FK de producto |
| `monograph_id` | `text` | Sí | PK/FK de monografía |
| `combination` | `boolean` | Sí | Verdadero si el vínculo figura como combinación |

PK `(dataset_id,registration_number,monograph_id)`; FK compuesta a `(dataset_id,registration_number)` de productos y a `(dataset_id,id)` de monografías, ambas RESTRICT. Un ID presente en ambas colecciones fuente produce un solo vínculo con `combination=true`. Índice `(dataset_id,monograph_id,registration_number)` para filtro inverso.

### 16.6 Importación, activación y permisos

Antes de abrir la transacción de escritura se validan contexto, los 6.264 productos y las 868 monografías con modelos completos; registros/IDs duplicados, vínculos a monografías ausentes y estadísticas vigentes discrepantes rechazan el archivo. Las colecciones históricas y suplementarias conocidas se ignoran explícitamente y no se importan ni se usan para completar datos.

La única transacción inserta dataset, productos, ingredientes, monografías y vínculos en lotes acotados con `commit=False`; después desactiva el release anterior y activa el nuevo. La coordinación de activación y el índice parcial impiden dos activos confirmados. Un error revierte todas las inserciones y el cambio de activo. Repetir una huella no escribe ni altera activación. Las lecturas usan solo el release activo y validan el documento JSONB al reconstruir la respuesta.

La migración concede `SELECT` sobre las cinco tablas a `nightingale_runtime`; no concede INSERT, UPDATE, DELETE, TRUNCATE ni DDL. La importación usa `VADEMECUM_IMPORT_DATABASE_URI` con identidad administrativa distinta del runtime, fuera del servidor. El downgrade revoca los privilegios y elimina las cinco tablas en orden de dependencias sin tocar el resto del esquema.

## 17. Suscripciones de cuenta · diseño para revisión C02

Diseño físico del núcleo comercial de [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md) según [account-subscriptions.md](account-subscriptions.md) y las decisiones [D21](decisions.md#d21--planes-precios-y-asientos-de-suscripciones-t01), [D22](decisions.md#d22--tasa-bcv-monedas-y-periodos-de-suscripciones-t02) y [D24](decisions.md#d24--gracia-evidencias-y-excepciones-de-pago-en-suscripciones-t04). Pendiente de aceptación e implementación. Añade cuatro tablas al esquema `nightingale`, sin modificar tablas existentes. Las tasas BCV, reportes, revisiones y evidencias se diseñan aparte en la revisión de T06; la FK de origen de cada periodo hacia su aprobación se añade con ellas.

### 17.1 `subscription_plans`

Una fila por identidad comercial estable. El catálogo inicial contiene `independent`, `small_practice` y `medical_center`; retirar un plan cambia `status`, nunca borra la fila.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `code` | `text` | Sí | Sin valor | UQ; CHECK en `independent`, `small_practice`, `medical_center` |
| `name` | `text` | Sí | Sin valor | CHECK no vacío |
| `description` | `text` | Sí | Sin valor | CHECK no vacío |
| `status` | `text` | Sí | `available` | CHECK `available` o `retired` |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo; aceptación optimista |

`code` es el conjunto cerrado decidido en `SU-D09`; añadir un plan futuro exige revisar el CHECK. Retirar impide nuevas contrataciones pero conserva la historia (`SU-O05`/§7.3).

### 17.2 `subscription_plan_versions`

Una fila por versión histórica de precios y asientos de un plan. Las filas son inmutables: cambiar precio o límite inserta la versión siguiente; las cotizaciones, reportes y periodos referencian la versión usada y nunca se recalculan (§7.3, D21).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `plan_id` | `uuid` | Sí | Sin valor | FK a `subscription_plans.id`, RESTRICT |
| `version` | `integer` | Sí | Sin valor | UQ con `plan_id`; CHECK positivo |
| `seat_limit` | `integer` | Sí | Sin valor | CHECK positivo |
| `price_30d_usd` | `numeric(12,2)` | Sí | Sin valor | CHECK mayor que cero |
| `price_year_usd` | `numeric(12,2)` | Sí | Sin valor | CHECK mayor que cero |
| `currency` | `text` | Sí | `USD` | CHECK `USD` (ISO 4217) |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

UQ `(plan_id, version)`; FK RESTRICT. Los importes usan `numeric` exacto con dos decimales (§9.1); no se admite NaN ni infinito por el tipo y la escala. Los valores iniciales de la versión 1 son los de D21: 18/100 con 2 asientos, 24/240 con 5 y 75/500 con 20.

### 17.3 `account_subscriptions`

Una fila por cuenta con relación comercial. El estado es una etiqueta administrativa; la disponibilidad efectiva se calcula con fechas del servidor (§10.2) y nunca reutiliza `accounts.status`.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | UQ; FK a `accounts.id`, RESTRICT |
| `plan_version_id` | `uuid` | Sí | Sin valor | FK a `subscription_plan_versions.id`, RESTRICT; versión contratada vigente o próxima según D24 |
| `status` | `text` | Sí | `pending_activation` | CHECK `pending_activation`, `active`, `grace`, `suspended` o `cancelled` |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo; aceptación optimista y coordinación de revisiones |

UQ `account_id` garantiza una sola suscripción por cuenta. La fila se bloquea (`SELECT ... FOR UPDATE`) en aprobaciones, cambios de plan y comprobaciones de asientos para serializar efectos sobre la misma cuenta (§8.3, §14.3). El cambio de plan sin prorrateo de D24 actualiza `plan_version_id` con efecto en el siguiente periodo aprobado; el periodo vigente conserva su propia versión.

### 17.4 `subscription_periods`

Una fila por intervalo pagado y aprobado. Los intervalos son `[starts_at, ends_at)` con inicio incluido y fin excluido (§11.1).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `subscription_id` | `uuid` | Sí | Sin valor | FK a `account_subscriptions.id`, RESTRICT |
| `plan_version_id` | `uuid` | Sí | Sin valor | FK a `subscription_plan_versions.id`, RESTRICT; versión congelada del periodo |
| `periodicity` | `text` | Sí | Sin valor | CHECK `days_30` o `year_1` |
| `starts_at` | `timestamptz` | Sí | Sin valor | CHECK finito |
| `ends_at` | `timestamptz` | Sí | Sin valor | CHECK finito y posterior a `starts_at` |
| `sequence` | `integer` | Sí | Sin valor | UQ con `subscription_id`; CHECK positivo |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

UQ `(subscription_id, sequence)` ordena la historia. El no solape de periodos ordinarios se garantiza con una restricción de exclusión sobre `(subscription_id WITH =, tstzrange(starts_at, ends_at) WITH &&)`, que requiere la extensión `btree_gist` para comparar `uuid`; la migración la crea y la prueba de carrera de T12 la verifica con conexiones independientes. La FK `origin_review_id` hacia la aprobación de origen y su UQ (una aprobación produce como máximo un periodo) se definen en §18.6 junto a la tabla de revisiones. La gracia de 7 días (D24) no se persiste: se deriva de `ends_at` al evaluar disponibilidad.

### 17.5 Asientos sin tabla nueva

El consumo de asientos se calcula desde `account_memberships` activas de la cuenta según la regla confirmada en D21: cada pertenencia humana activa y única cuenta una vez, incluido el propietario; un usuario con varias relaciones profesionales en la misma cuenta no duplica asiento; invitaciones pendientes, pertenencias inactivas, dispositivos, pacientes y el operador no cuentan. No se duplica identidad ni se crea tabla de asientos.

La comprobación del límite (`seat_limit` de la versión aplicable) ocurre dentro de la misma transacción que acepta una invitación, reactiva una pertenencia o cambia de plan, con el bloqueo de la fila `account_subscriptions` de esa cuenta como punto de serialización. Así, dos aceptaciones concurrentes del último asiento tienen un solo ganador y una reducción de plan con exceso no desactiva a nadie (D21): solo impide nuevas incorporaciones hasta volver al límite. La consulta de consumo usa el índice existente de pertenencias por cuenta; no se añade índice nuevo sin caso medido.

### 17.6 Integridad, concurrencia y permisos

- Toda escritura de estas tablas ocurre dentro de la transacción del caso de uso con DAOs `commit=False`; la aprobación confirma decisión, periodo, suscripción, historia, recibo y auditoría una sola vez (§14).
- Las lecturas de disponibilidad usan el reloj del servidor (`datetime_now()`), nunca fechas del cliente.
- El rol `nightingale_runtime` recibe los privilegios mínimos de estas tablas a través de los DAOs; ningún flujo del personal escribe el catálogo, que solo modifica el operador con su acción separada (D23). El detalle de grants se fija en la migración de T12.
- El downgrade elimina las cuatro tablas en orden de dependencias sin tocar el resto del esquema.

## 18. Suscripciones: tasas, reportes, revisiones y operador · diseño para revisión C03

Completa el diseño físico de [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md) según [account-subscriptions.md](account-subscriptions.md) y las decisiones [D22](decisions.md#d22--tasa-bcv-monedas-y-periodos-de-suscripciones-t02), [D23](decisions.md#d23--operador-de-nightingale-identidad-ciclo-de-vida-y-canal-t03) y [D24](decisions.md#d24--gracia-evidencias-y-excepciones-de-pago-en-suscripciones-t04). Pendiente de aceptación e implementación. Añade seis tablas al esquema `nightingale` y dos columnas a `subscription_periods` (§17.4). Los bytes de las capturas nunca se guardan en PostgreSQL: solo metadatos y una referencia interna de almacenamiento privado.

### 18.1 `platform_operators`

Una fila por operador de plataforma. No es un `app_users` de cuenta ni tiene pertenencia: la identidad es separada según D23.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `oidc_issuer` | `text` | Sí | Sin valor | UQ con `oidc_subject`; comparación exacta |
| `oidc_subject` | `text` | Sí | Sin valor | UQ con `oidc_issuer` |
| `display_name` | `text` | Sí | Sin valor | CHECK no vacío |
| `actions` | `text[]` | Sí | Sin valor | CHECK no vacío y subconjunto de `review`, `catalog`, `rates`, `operators`, `metrics`; acciones de plataforma separadas del RBAC de cuentas (§14.1 de api-v1) |
| `status` | `text` | Sí | `active` | CHECK `active` o `revoked` |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo |

### 18.2 `platform_operator_credentials`

Credencial opaca sin vencimiento, revocable en API, siguiendo el patrón de `device_tokens`. Se guarda solo la huella del secreto, que se entrega una vez.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `operator_id` | `uuid` | Sí | Sin valor | FK a `platform_operators.id`, RESTRICT |
| `token_hash` | `text` | Sí | Sin valor | UQ; CHECK 64 hex minúsculos |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `revoked_at` | `timestamptz` | No | Nulo | CHECK finito si presente; nulo = vigente |

Índice `(operator_id)` para revocar todas las credenciales de un operador. La recuperación marca `revoked_at` en las anteriores y emite una nueva en la misma transacción; nunca se recupera un secreto guardado (D23).

### 18.3 `bcv_exchange_rates`

Una fila por fecha de publicación registrada por el operador con su fuente. La selección usa la fecha del pago verificada y, si no hay publicación ese día, la más reciente anterior (D22).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `rate_date` | `date` | Sí | Sin valor | UQ; CHECK finito |
| `rate_ves_per_usd` | `numeric(18,6)` | Sí | Sin valor | CHECK mayor que cero |
| `rate_ves_per_eur` | `numeric(18,6)` | No | Nulo | CHECK nulo o mayor que cero; backfill único vía trigger cuando es nulo |
| `source` | `text` | Sí | Sin valor | CHECK no vacío; origen administrativo de la tasa |
| `registered_by` | `uuid` | No | Nulo | FK a `platform_operators.id`, RESTRICT; nulo en sincronización automática |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

UQ `rate_date`: una tasa oficial por fecha. Una corrección antes de aprobar registra una fila nueva en otra fecha o ajusta la fila del día con auditoría; ninguna aprobación ya confirmada se recalcula (§9.4). Las tasas históricas se conservan sin retención automática. El rol `nightingale_runtime` tiene `GRANT UPDATE (rate_ves_per_eur)` con el trigger `guard_bcv_exchange_rates_eur_backfill` para completar `rate_ves_per_eur` únicamente cuando pasa de `NULL` a un valor positivo sin alterar el resto de la fila.

### 18.3b `platform_payment_methods`

Configuración administrable de métodos de cobro de la plataforma (`binance_usdt`, `pago_movil`, `bank_transfer`) consultada por la UI para mostrar datos de transferencia y por el operador con permiso `catalog`.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `code` | `text` | Sí | Sin valor | UQ; CHECK `binance_usdt`, `pago_movil` o `bank_transfer` |
| `label` | `text` | Sí | Sin valor | CHECK no vacío |
| `currency` | `text` | Sí | Sin valor | CHECK `USD` o `VES` |
| `display_order` | `integer` | Sí | `1` | CHECK `>= 1` |
| `is_active` | `boolean` | Sí | `true` | — |
| `is_test_data` | `boolean` | Sí | `true` | Indica si los datos son de prueba |
| `fields` | `jsonb` | Sí | `'[]'::jsonb` | CHECK `jsonb_typeof(fields) = 'array'` |
| `instructions` | `text` | No | Nulo | CHECK nulo o no vacío |
| `version` | `integer` | Sí | `1` | CHECK `>= 1`; control optimista de concurrencia |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y `>= created_at` |

### 18.4 `payment_reports`

Una fila por presentación del cliente. Los datos declarados son inmutables tras presentar salvo corrección trazada antes de revisar; los datos verificados viven solo en `subscription_reviews` (§12.5).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | FK a `accounts.id`, RESTRICT |
| `subscription_id` | `uuid` | Sí | Sin valor | Parte de FK compuesta; el reporte no cruza cuentas |
| `plan_version_id` | `uuid` | Sí | Sin valor | FK a `subscription_plan_versions.id`, RESTRICT; intención de plan/precio |
| `periodicity` | `text` | Sí | Sin valor | CHECK `days_30` o `year_1` |
| `status` | `text` | Sí | `pending` | CHECK `pending`, `approved` o `rejected` |
| `declared_paid_on` | `date` | Sí | Sin valor | CHECK finito; fecha del pago declarada |
| `declared_amount` | `numeric(12,2)` | Sí | Sin valor | CHECK mayor que cero |
| `declared_currency` | `text` | Sí | Sin valor | CHECK `VES` o `USD` (D22) |
| `declared_method` | `text` | Sí | Sin valor | CHECK no vacío; método o banco descrito por el cliente |
| `declared_reference_last4` | `text` | No | Nulo | CHECK 4 dígitos si presente; texto, conserva ceros iniciales; sin unicidad |
| `declared_note` | `text` | No | Nulo | CHECK no vacío si presente |
| `previous_report_id` | `uuid` | No | Nulo | FK a `payment_reports.id`, RESTRICT; vínculo de nueva presentación (§15) |
| `submitted_by` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT; actor que presentó |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo; coordinación de revisión concurrente |

La FK compuesta `(subscription_id, account_id)` referencia una UQ `(id, account_id)` nueva de `account_subscriptions`, de modo que un reporte no pueda apuntar a una suscripción de otra cuenta. Los últimos cuatro dígitos no son únicos (§12.6): las coincidencias solo generan advertencia al operador (D24). Índice `(account_id, created_at)` para la lista propia y `(status, created_at)` para la bandeja de pendientes del operador.

### 18.5 `payment_report_evidence`

Una fila por captura cargada; D24 fija una captura por reporte. Solo metadatos: los bytes viven en almacenamiento privado fuera de la base y de la ruta pública.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `report_id` | `uuid` | Sí | Sin valor | UQ; FK a `payment_reports.id`, RESTRICT |
| `storage_key` | `text` | Sí | Sin valor | UQ; nombre interno generado por API; nunca URL pública |
| `content_type` | `text` | Sí | Sin valor | CHECK `image/jpeg`, `image/png` o `application/pdf` (D24) |
| `size_bytes` | `integer` | Sí | Sin valor | CHECK positivo y no mayor que 5242880 (5 MB, D24) |
| `sha256` | `text` | Sí | Sin valor | CHECK 64 hex minúsculos; integridad de la carga |
| `uploaded_by` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

La fila solo se inserta cuando la carga terminó y su vínculo es válido (§13.3); una carga fallida no deja evidencia ni efecto. La retención es mientras la cuenta exista; la eliminación es un proceso administrativo trazado (D24), no un efecto del rechazo ni del vencimiento.

### 18.6 `subscription_reviews`

Una fila por decisión del operador sobre un reporte. La UQ sobre `report_id` hace imposible reabrir o decidir dos veces el mismo reporte; una corrección del cliente es una presentación nueva (§15).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `report_id` | `uuid` | Sí | Sin valor | UQ; FK a `payment_reports.id`, RESTRICT |
| `operator_id` | `uuid` | Sí | Sin valor | FK a `platform_operators.id`, RESTRICT; quién decidió realmente |
| `decision` | `text` | Sí | Sin valor | CHECK `approved` o `rejected` |
| `verified_paid_on` | `date` | No | Nulo | CHECK finito si presente; obligatorio al aprobar |
| `verified_amount` | `numeric(12,2)` | No | Nulo | CHECK mayor que cero si presente; obligatorio al aprobar |
| `verified_currency` | `text` | No | Nulo | CHECK `VES` o `USD` si presente; obligatorio al aprobar |
| `bcv_rate_id` | `uuid` | No | Nulo | FK a `bcv_exchange_rates.id`, RESTRICT; tasa aplicada cuando el pago verificado es VES |
| `reason` | `text` | No | Nulo | CHECK no vacío si presente; obligatorio al rechazar; sin secretos ni datos bancarios completos |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

Un CHECK de coherencia exige que `approved` tenga fecha, importe y moneda verificados, y que `rejected` tenga motivo. Los datos verificados no sobrescriben la declaración (§12.5). La aprobación congela precio, versión, tasa y periodo en las filas relacionadas; los informes no revalorizan pagos antiguos (§9.4).

`subscription_periods` (§17.4) recibe ahora `origin_review_id uuid` NN con FK a `subscription_reviews.id` RESTRICT y UQ, que garantiza que una aprobación produce como máximo un periodo ordinario (§11.6). La restricción de exclusión de intervalos sigue impidiendo solapes aunque una carrera eluda la coordinación de aplicación.

### 18.7 Integridad, concurrencia y permisos

- Aprobar confirma en una sola transacción: revisión, cambio de estado del reporte, periodo con `origin_review_id`, suscripción, recibo, auditoría y aviso mínimo; las lecturas de archivo y red ocurren fuera (§14.1).
- Dos operadores sobre el mismo reporte se serializan con el bloqueo de la fila del reporte y su `version`; el perdedor recibe duplicado o conflicto y la UQ de `subscription_reviews.report_id` es la última línea de defensa.
- `nightingale_runtime` recibe los privilegios mínimos por DAO; las capturas nunca aparecen en journal, snapshots, logs ni auditoría (§21.2). El detalle de grants se fija en la migración de T13.
- El downgrade elimina las seis tablas en orden de dependencias y retira las columnas y UQ añadidas a `subscription_periods` y `account_subscriptions`, sin tocar el resto del esquema.

## 19. Facturación de pacientes: precios, cargos y pagos · diseño para revisión C02

Diseño físico del núcleo financiero de [P-20261117-03-patient-billing](../tasks/P-20261117-03-patient-billing/plan.md) según [patient-billing.md](patient-billing.md) y las decisiones [D25](decisions.md#d25--monedas-precios-y-vínculos-de-cargos-de-pacientes-t01), [D26](decisions.md#d26--reportes-de-pago-parciales-excedentes-y-pagos-directos-t02) y [D27](decisions.md#d27--permisos-financieros-iniciales-y-correcciones-t03). Pendiente de aceptación e implementación. Añade cuatro tablas al esquema `nightingale`, sin modificar tablas existentes. Reportes, revisiones, evidencias, comprobantes y concesiones se diseñan aparte en §20; la FK de origen de cada pago hacia su aprobación se añade con ellas. Los bytes de capturas y comprobantes nunca se guardan en PostgreSQL.

### 19.1 `service_prices`

Una fila por servicio del catálogo con su precio base vigente. Nulo significa «sin precio definido» (no existe fila); cero es un precio válido de servicio gratuito (D25). Las filas no versionan el historial: el cargo copia su instantánea al emitirse y los cambios de catálogo nunca lo reescriben (§8.2 de patient-billing).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `professional_id` | `uuid` | Sí | Sin valor | PK compuesta; parte de FK |
| `service_id` | `uuid` | Sí | Sin valor | PK compuesta; FK `(professional_id, service_id)` a `services.(professional_id, id)`, RESTRICT |
| `amount` | `numeric(12,2)` | Sí | Sin valor | CHECK mayor o igual que cero; decimal exacto, sin NaN ni infinito |
| `currency` | `text` | Sí | Sin valor | CHECK `USD` o `VES` (D25, ISO 4217) |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo; aceptación optimista |

PK `(professional_id, service_id)`: un precio base por servicio. Solo el profesional propietario del catálogo lo modifica, con el permiso de catálogo existente (§15.1 de patient-billing).

### 19.2 `service_offer_prices`

Una fila por oferta con precio ajustado. La resolución es: precio de la oferta cuando existe, si no el base del servicio (D25); la estimación al paciente usa la misma resolución y no reserva precio.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `account_id` | `uuid` | Sí | Sin valor | PK compuesta; parte de FK |
| `professional_id` | `uuid` | Sí | Sin valor | PK compuesta; parte de FK |
| `service_id` | `uuid` | Sí | Sin valor | PK compuesta; FK `(account_id, professional_id, service_id)` a `professional_services`, RESTRICT |
| `amount` | `numeric(12,2)` | Sí | Sin valor | CHECK mayor o igual que cero |
| `currency` | `text` | Sí | Sin valor | CHECK `USD` o `VES` |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo; aceptación optimista |

La FK compuesta a la oferta garantiza que solo se ajusta el precio de un servicio efectivamente ofrecido en esa cuenta por ese profesional. Retirar el ajuste (borrar la fila) devuelve la resolución al precio base sin tocar cargos emitidos.

### 19.3 `patient_charges`

Una fila por cargo con sus instantáneas. Nunca se genera por crear/completar/cancelar citas o atenciones: toda fila nace de una acción explícita del personal (D25). Un cargo libre no exige cita, atención ni servicio, pero siempre pertenece a una cuenta y un paciente.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | Parte de FKs compuestas; el cargo no cruza cuentas |
| `patient_id` | `uuid` | Sí | Sin valor | FK `(account_id, patient_id)` a `account_patients`, RESTRICT |
| `appointment_id` | `uuid` | No | Nulo | FK `(account_id, appointment_id, patient_id)` a `appointments.(account_id, id, patient_id)`, RESTRICT si presente; garantiza la misma cuenta y paciente |
| `encounter_id` | `uuid` | No | Nulo | FK `(account_id, encounter_id, patient_id)` a `clinical_encounters.(account_id, id, patient_id)`, RESTRICT si presente; garantiza la misma cuenta y paciente |
| `service_id` | `uuid` | No | Nulo | Referencia informativa al servicio de origen; sin FK de precio: la instantánea manda |
| `description` | `text` | Sí | Sin valor | CHECK no vacío; instantánea de la descripción al emitir |
| `amount` | `numeric(12,2)` | Sí | Sin valor | CHECK mayor o igual que cero; ajuste manual solo con `billing_charges` (D25) |
| `currency` | `text` | Sí | Sin valor | CHECK `USD` o `VES`; los pagos aplicados comparten esta moneda |
| `price_source` | `text` | Sí | Sin valor | CHECK `offer`, `base` o `manual`; origen de la instantánea |
| `status` | `text` | Sí | `draft` | CHECK `draft`, `issued` o `cancelled` |
| `issued_at` | `timestamptz` | No | Nulo | CHECK finito si presente; obligatorio con `issued`/`cancelled` |
| `cancelled_at` | `timestamptz` | No | Nulo | CHECK finito si presente; obligatorio con `cancelled` |
| `cancellation_reason` | `text` | No | Nulo | CHECK no vacío si presente; obligatorio al cancelar |
| `created_by` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo; aceptación optimista |

UQ `(id, account_id)` como destino de las FK compuestas de pagos, reportes y concesiones. CHECK de coherencia: `draft` no tiene `issued_at`; `issued` tiene `issued_at` y no `cancelled_at`; `cancelled` tiene ambos y motivo. Vínculos coherentes: las FK compuestas por cuenta impiden cruzar cuenta; la aplicación valida además que la cita/atención pertenece al mismo paciente del cargo. Índices `(account_id, patient_id, created_at)` para la lista por paciente y `(account_id, status, created_at)` para la bandeja. Borrador no es visible al paciente: las proyecciones y concesiones solo admiten `issued`/`cancelled`.

### 19.4 `charge_histories`

Una fila por cambio relevante del cargo: creación, edición de borrador, ajuste manual, emisión, cancelación y correcciones. Las filas son inmutables y nunca se borran al cancelar (§8.5).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `charge_id` | `uuid` | Sí | Sin valor | Parte de FK compuesta |
| `account_id` | `uuid` | Sí | Sin valor | FK `(charge_id, account_id)` a `patient_charges.(id, account_id)`, RESTRICT |
| `action` | `text` | Sí | Sin valor | CHECK `created`, `draft_updated`, `amount_adjusted`, `issued`, `cancelled` o `corrected` |
| `charge_version` | `integer` | Sí | Sin valor | CHECK positivo; versión resultante del cambio |
| `actor_id` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT |
| `reason` | `text` | No | Nulo | CHECK no vacío si presente; obligatorio en ajuste, cancelación y corrección |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

Índice `(charge_id, created_at)` para la historia ordenada. No guarda payloads completos: la fila del cargo y sus versiones son la fuente; la historia registra acción, actor, motivo e instante.

### 19.5 `patient_payments`

Una fila por pago administrativo vigente o anulado. D26 fija un pago aplicado a un solo cargo, por lo que la aplicación es una columna y no una tabla separada; la lista conceptual `payment_applications` de §17 de patient-billing queda resuelta así. La UQ de `origin_report_id` (§20.3) garantiza que un reporte aprobado produce como máximo un pago ordinario.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | Parte de FK compuesta |
| `charge_id` | `uuid` | Sí | Sin valor | FK `(charge_id, account_id)` a `patient_charges.(id, account_id)`, RESTRICT |
| `patient_id` | `uuid` | Sí | Sin valor | FK `(account_id, patient_id)` a `account_patients`, RESTRICT; coherente con el cargo |
| `origin` | `text` | Sí | Sin valor | CHECK `patient_report` o `staff_entry` (D26) |
| `origin_report_id` | `uuid` | No | Nulo | FK a `patient_payment_reports.id`, RESTRICT si presente; obligatorio con `patient_report`, nulo con `staff_entry` |
| `amount_usd` | `numeric(12,2)` | No | Nulo | CHECK mayor que cero si presente; importe en USD cuando hay conversión |
| `source_amount` | `numeric(14,2)` | No | Nulo | CHECK `ck_patient_payments_source_amount`: `IS NULL OR (source_amount > 0 AND exchange_rate IS NOT NULL)`; monto VES original verificado (migración `20261223_04`) |
| `amount` | `numeric(14,2)` | Sí | Sin valor | CHECK mayor que cero; importe verificado en la moneda del cargo |
| `currency` | `text` | Sí | Sin valor | CHECK `USD` o `VES`; debe igualar la moneda del cargo |
| `exchange_rate` | `numeric(18,6)` | No | Nulo | CHECK mayor que cero si presente; tasa BCV instantánea de la conversión (D25) |
| `exchange_rate_date` | `date` | No | Nulo | CHECK finito si presente; fecha de publicación aplicada |
| `exchange_rate_source` | `text` | No | Nulo | CHECK no vacío si presente; fuente registrada |
| `paid_on` | `date` | Sí | Sin valor | CHECK finito; fecha del pago verificada |
| `method` | `text` | Sí | Sin valor | CHECK no vacío |
| `reference_last4` | `text` | No | Nulo | CHECK 4 dígitos si presente; texto, conserva ceros; sin unicidad |
| `evidence_note` | `text` | No | Nulo | CHECK no vacío si presente; solo permitido con `origin = 'staff_entry'` (D26) |
| `status` | `text` | Sí | `active` | CHECK `active` o `annulled` |
| `annulled_at` | `timestamptz` | No | Nulo | CHECK finito si presente; obligatorio con `annulled` |
| `annulled_by` | `uuid` | No | Nulo | FK a `app_users.id`, RESTRICT si presente; obligatorio con `annulled` |
| `annulment_reason` | `text` | No | Nulo | CHECK no vacío si presente; obligatorio con `annulled`; no afirma devolución (D27) |
| `registered_by` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT; revisor que aprobó o registró |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo |

Un CHECK de coherencia exige que la conversión sea completa o ausente: `exchange_rate`, `exchange_rate_date`, `exchange_rate_source`, `amount_usd` y `source_amount` (VES original verificado, migración `20261223_04`) presentes cuando el pago verificado fue VES aplicado a un cargo USD (D25); nada se revaloriza después. `evidence_note` (migración `20261223_01`) solo aplica a `staff_entry`. Otro CHECK liga `origin` con `origin_report_id`. El saldo vigente es `totalDelCargo - suma(pagos active)`; los anulados dejan de sumar sin borrar historia (§13.5). Índices `(account_id, charge_id, status)` para el cálculo de saldo y `(account_id, created_at)` para analítica.

### 19.6 Integridad, concurrencia y permisos

- El saldo se coordina bloqueando la fila del cargo (`SELECT ... FOR UPDATE`) dentro de la transacción que aprueba o registra el pago: dos aprobaciones simultáneas no pueden exceder el total ni duplicar el pago (§13.3); la UQ de origen y el CHECK de moneda son la última línea de defensa.
- Un cargo con pagos `active` no puede cancelarse: la cancelación verifica dentro del mismo bloqueo que no existan pagos vigentes; corregir exige anularlos primero (D27).
- La moneda del pago debe igualar la del cargo; la conversión VES→USD es explícita y previa, con redondeo half-up a dos decimales registrado (D25).
- Toda escritura usa DAOs `commit=False` dentro de la transacción del caso de uso. Las operaciones batch `CreateAndIssuePatientCharge`/`IssuePatientCharge`/`CancelPatientCharge` confirman recibo, auditoría, historia y `change_log`; `CreatePatientCharge`/`UpdatePatientCharge` confirman recibo, auditoría e historia sin `change_log` (migración `20261223_03`); las rutas HTTP de pago/aprobación/anulación confirman estado y `audit_events` (`record_control`) sin `operation_receipts` ni `change_log` (`api-v1.md` §16.2). El índice único parcial `uq_audit_events_annul_payment_op` sobre `audit_events (account_id, action, correlation_id) WHERE action = 'AnnulPatientPayment' AND outcome = 'accepted' AND correlation_id IS NOT NULL` (migración `20261223_04`) garantiza idempotencia concurrente en anulaciones.
- `nightingale_runtime` recibe los privilegios mínimos por DAO; el detalle de grants se fija en la migración de T11/T12. El rol operativo no ejecuta DDL.
- El downgrade elimina las cuatro tablas en orden de dependencias sin tocar el resto del esquema.

## 20. Facturación de pacientes: reportes, revisiones, evidencias y concesiones

Implementado según [patient-billing.md](patient-billing.md) y las decisiones [D26](decisions.md#d26--reportes-de-pago-parciales-excedentes-y-pagos-directos-t02), [D27](decisions.md#d27--permisos-financieros-iniciales-y-correcciones-t03) y [D28](decisions.md#d28--concesión-del-paciente-offline-archivos-y-primer-panel-t04). Añade cinco tablas al esquema `nightingale` y la UQ de origen en `patient_payments` (§20.3). Los bytes de capturas y comprobantes viven en almacenamiento privado fuera de la base, del journal y de los logs; solo se guardan metadatos y referencia interna.

### 20.1 `billing_exchange_rates`

Tasas BCV propias de facturación por cuenta (D25: configuración e historia propias, sin reutilizar la tabla global de suscripciones). La selección usa la fecha del pago verificada y, si no hay publicación ese día, la más reciente anterior (misma regla de D22).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | UQ con `rate_date`; FK a `accounts.id`, RESTRICT |
| `rate_date` | `date` | Sí | Sin valor | UQ con `account_id`; CHECK finito |
| `rate_ves_per_usd` | `numeric(18,6)` | Sí | Sin valor | CHECK mayor que cero |
| `source` | `text` | Sí | Sin valor | CHECK no vacío; origen administrativo de la tasa |
| `registered_by` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

UQ `(account_id, rate_date)`: una tasa por cuenta y fecha. Las tasas históricas se conservan; ninguna aprobación confirmada se recalcula.

### 20.2 `patient_payment_reports`

Una fila por presentación del paciente. Los datos declarados son inmutables tras presentar; los verificados viven solo en `billing_reviews` (§12.2 de patient-billing). Presentar nunca altera el saldo.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | Parte de FKs compuestas |
| `charge_id` | `uuid` | Sí | Sin valor | FK `(charge_id, account_id)` a `patient_charges.(id, account_id)`, RESTRICT |
| `patient_id` | `uuid` | Sí | Sin valor | FK `(account_id, patient_id)` a `account_patients`, RESTRICT; coherente con el cargo |
| `grant_id` | `uuid` | Sí | Sin valor | FK a `patient_billing_grants.id`, RESTRICT; concesión con la que se presentó |
| `status` | `text` | Sí | `pending` | CHECK `pending`, `approved` o `rejected` |
| `declared_paid_on` | `date` | Sí | Sin valor | CHECK finito; obligatorio (D26) |
| `declared_amount` | `numeric(12,2)` | Sí | Sin valor | CHECK mayor que cero; obligatorio |
| `declared_currency` | `text` | Sí | Sin valor | CHECK `USD` o `VES`; obligatorio |
| `declared_method` | `text` | Sí | Sin valor | CHECK no vacío; obligatorio |
| `declared_reference_last4` | `text` | No | Nulo | CHECK 4 dígitos si presente; opcional y siempre parcial (D26); sin unicidad |
| `declared_note` | `text` | No | Nulo | CHECK no vacío si presente; opcional |
| `previous_report_id` | `uuid` | No | Nulo | FK a `patient_payment_reports.id`, RESTRICT; cadena de nueva presentación tras rechazo |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito y no anterior a `created_at` |
| `version` | `integer` | Sí | 1 | CHECK positivo; coordinación de revisión concurrente |

UQ `(id, account_id)` como destino de la FK de `patient_payments.origin_report_id`. Las coincidencias de importe/fecha/referencia solo generan advertencia al revisor, nunca rechazo ni borrado automático (§10.5). Índices `(account_id, status, created_at)` para la bandeja de pendientes, `(charge_id, created_at)` para la historia del cargo e índice parcial `ix_patient_payment_reports_account_ref` sobre `(account_id, declared_reference_last4, created_at DESC, id DESC) WHERE declared_reference_last4 IS NOT NULL` (migración `20261223_04`) para advertencias de referencia entre cargos. La idempotencia de presentación usa el recibo de operación existente: un reintento con la misma identidad recupera el mismo reporte sin duplicar captura ni efecto.

### 20.3 `patient_payment_evidence` y FK de origen del pago

Una fila por captura; D28 fija una captura por reporte, con la política de formatos de D24. Solo metadatos.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `report_id` | `uuid` | Sí | Sin valor | UQ; FK a `patient_payment_reports.id`, RESTRICT |
| `storage_key` | `text` | Sí | Sin valor | UQ; nombre interno generado por API; nunca URL pública |
| `content_type` | `text` | Sí | Sin valor | CHECK `image/jpeg`, `image/png` o `application/pdf` (D28/D24) |
| `size_bytes` | `integer` | Sí | Sin valor | CHECK positivo y no mayor que 5242880 (5 MB) |
| `sha256` | `text` | Sí | Sin valor | CHECK 64 hex minúsculos |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

La fila solo se inserta cuando la carga terminó y su vínculo es válido; una carga fallida no deja evidencia ni efecto. La captura es obligatoria en el recorrido del paciente (§10.2): la aceptación del reporte exige su evidencia en la misma operación.

`patient_payments` (§19.5) recibe `origin_report_id` con UQ: una aprobación produce como máximo un pago ordinario, y la carrera entre dos revisores pierde contra la restricción aunque eluda la coordinación de aplicación. `staff_entry` no usa esta vía: su `origin_report_id` es nulo y su actor queda en `registered_by`.

### 20.4 `billing_reviews`

Una fila por decisión del personal sobre un reporte. La UQ sobre `report_id` hace imposible decidir dos veces; una corrección del paciente es una presentación nueva encadenada (§10.4).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `report_id` | `uuid` | Sí | Sin valor | UQ; FK a `patient_payment_reports.id`, RESTRICT |
| `account_id` | `uuid` | Sí | Sin valor | La revisión no cruza cuentas; coherencia validada con el reporte |
| `reviewer_id` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT; revisor real con `billing_review` (D27) |
| `decision` | `text` | Sí | Sin valor | CHECK `approved` o `rejected` |
| `verified_paid_on` | `date` | No | Nulo | CHECK finito si presente; obligatorio al aprobar |
| `verified_amount` | `numeric(12,2)` | No | Nulo | CHECK mayor que cero si presente; obligatorio al aprobar |
| `verified_currency` | `text` | No | Nulo | CHECK `USD` o `VES` si presente; obligatorio al aprobar |
| `billing_exchange_rate_id` | `uuid` | No | Nulo | FK a `billing_exchange_rates.id`, RESTRICT; tasa aplicada cuando el pago verificado es VES para un cargo USD |
| `internal_note` | `text` | No | Nulo | CHECK no vacío si presente; nunca se proyecta al paciente (§12.2) |
| `reason` | `text` | No | Nulo | CHECK no vacío si presente; obligatorio al rechazar; sin datos bancarios completos |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

Un CHECK de coherencia exige que `approved` tenga fecha, importe y moneda verificados, y que `rejected` tenga motivo. Los datos verificados no sobrescriben lo declarado. La aprobación confirma en una sola transacción: revisión, estado del reporte, pago con `origin_report_id`, saldo verificado bajo el bloqueo del cargo y evento en `audit_events` (`record_control`); no escribe `operation_receipts` ni `change_log` (`api-v1.md` §16.2).

### 20.5 `payment_receipts`

Una fila por comprobante administrativo no fiscal generado tras la aprobación. La instantánea del contenido se conserva; cambios posteriores de nombres o anulaciones no lo reescriben, y el estado posterior se consulta por el pago (§11.3, D27).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | Parte de FK compuesta |
| `payment_id` | `uuid` | Sí | Sin valor | UQ; FK a `patient_payments.id`, RESTRICT; un comprobante por pago |
| `storage_key` | `text` | Sí | Sin valor | UQ; PDF generado por API (D28); nunca URL pública |
| `content_type` | `text` | Sí | `application/pdf` | CHECK `application/pdf` |
| `size_bytes` | `integer` | Sí | Sin valor | CHECK positivo |
| `sha256` | `text` | Sí | Sin valor | CHECK 64 hex minúsculos |
| `issued_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

El comprobante identifica pago, cargo, concepto, importe/moneda verificados, fechas y método/referencia parcial permitida, y se rotula como constancia administrativa: no es factura fiscal ni constancia de devolución (D26/D27). La descarga se reautoriza en cada solicitud; conocer `storage_key` no concede acceso.

### 20.6 `patient_billing_grants`

Una fila por concesión de acceso limitado del paciente. No crea cuenta general de paciente ni pertenencia: es el soporte mínimo de D11/D16 ampliado por D28. El secreto del enlace se entrega una vez; solo se guarda su huella.

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | Parte de FKs compuestas |
| `patient_id` | `uuid` | Sí | Sin valor | FK `(account_id, patient_id)` a `account_patients`, RESTRICT |
| `appointment_id` | `uuid` | No | Nulo | FK `(account_id, appointment_id)` a `appointments`, RESTRICT; ancla de vigencia cuando la concesión nace de una cita |
| `charge_id` | `uuid` | No | Nulo | FK `(charge_id, account_id)` a `patient_charges.(id, account_id)`, RESTRICT; objeto concreto cubierto |
| `token_hash` | `text` | Sí | Sin valor | UQ; CHECK 64 hex minúsculos; nunca el secreto en claro |
| `actions` | `text[]` | Sí | Sin valor | CHECK no vacío y subconjunto de `read_charge`, `submit_report`, `read_result`, `read_receipt` |
| `expires_at` | `timestamptz` | Sí | Sin valor | CHECK finito; vigencia ligada a la cita con máximo 30 días tras atención/cierre (D28) |
| `revoked_at` | `timestamptz` | No | Nulo | CHECK finito si presente; nulo = no revocada |
| `created_by` | `uuid` | Sí | Sin valor | FK a `app_users.id`, RESTRICT |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |

Un CHECK exige al menos un objeto (`appointment_id` o `charge_id`): la concesión es siempre por objeto concreto, nunca por paciente en abstracto. Un cargo sin cita requiere su propia concesión sobre el cargo (§9.4). Cancelar la cita revoca las concesiones ancladas a ella en la misma operación; reprogramarla no las toca (D28). Conocer el UUID de la concesión no autoriza: la validación exige huella coincidente, vigencia, no revocación y acción incluida. Índices `(account_id, patient_id)` y `(appointment_id)` para revocación por cita.

### 20.7 Integridad, concurrencia y permisos

- Presentar reporte confirma en una transacción: reporte, metadatos de evidencia y evento en `audit_events` (`record_control`); los bytes se escriben fuera de la transacción y un fallo posterior deja a lo sumo un archivo huérfano sin efecto (§11.1). No escribe `operation_receipts` ni `change_log` (`api-v1.md` §16.2).
- Dos revisores sobre el mismo reporte se serializan con el bloqueo de la fila del reporte y su `version`; la UQ de `billing_reviews.report_id` y la de `patient_payments.origin_report_id` son la última línea de defensa.
- Capturas, comprobantes, secretos de enlace y referencias bancarias nunca aparecen en journal, snapshots, deltas, SSE, logs ni auditoría; solo metadatos y proyecciones mínimas (§20.2 de patient-billing).
- La revocación de la concesión o del permiso financiero impide nuevas lecturas después de su orden; las respuestas perdidas se recuperan por el recibo idempotente y la consulta autorizada.
- `nightingale_runtime` recibe los privilegios mínimos por DAO; el detalle de grants se fija en la migración de T12.
- El downgrade elimina las cinco tablas en orden de dependencias y retira la UQ añadida a `patient_payments`, sin tocar el resto del esquema.

---

## 21. Documentos clínicos imprimibles: récipes y órdenes de diagnóstico (D29/D30)

Modelo físico propuesto para `P-20261117-04-clinical-documents` en el esquema `nightingale`, sujeto a migraciones propias en T12–T13.

### 21.1 `clinical_documents`

Cabecera común inmutable en ámbito (`account_id`, `patient_id`, `document_type`). Un documento emitido conserva sus instantáneas de encabezado, profesional y paciente (`D29`).

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla |
|---|---|---|---|---|
| `id` | `uuid` | Sí | Sin valor | PK; CHECK UUIDv7 |
| `account_id` | `uuid` | Sí | Sin valor | FK compuesta a `account_patients` |
| `patient_id` | `uuid` | Sí | Sin valor | FK `(account_id, patient_id)` a `account_patients`, RESTRICT |
| `document_type` | `text` | Sí | Sin valor | CHECK IN `('prescription', 'diagnostic_order')` |
| `status` | `text` | Sí | `'draft'` | CHECK IN `('draft', 'issued', 'superseded', 'voided')` |
| `appointment_id` | `uuid` | No | Nulo | FK `(account_id, appointment_id, patient_id)` a `appointments`, RESTRICT |
| `encounter_id` | `uuid` | No | Nulo | FK `(account_id, encounter_id, patient_id)` a `clinical_encounters`, RESTRICT |
| `professional_id` | `uuid` | No | Nulo | FK a `professionals(id)` / `account_professionals`; obligatorio al emitir |
| `draft_author_user_id` | `uuid` | Sí | Sin valor | FK a `app_users(id)`, RESTRICT |
| `issued_by_user_id` | `uuid` | No | Nulo | FK a `app_users(id)`, RESTRICT; obligatorio si `status <> 'draft'` |
| `document_number` | `text` | No | Nulo | UQ parcial `(account_id, document_number)` WHERE NOT NULL (`REC-YYYY-000001` / `ORD-YYYY-000001`) |
| `issued_at` | `timestamptz` | No | Nulo | CHECK finito; obligatorio si `status <> 'draft'` |
| `issued_date` | `date` | No | Nulo | Fecha civil en zona de cuenta al emitir (`D29`) |
| `issued_time_zone` | `text` | No | Nulo | Zona IANA fijada al emitir |
| `general_instructions` | `text` | No | Nulo | CHECK no vacío si presente |
| `clinical_reason` | `text` | No | Nulo | Obligatorio en `diagnostic_order` al emitir |
| `header_snapshot_json` | `jsonb` | No | Nulo | Instantánea de cuenta al emitir |
| `professional_snapshot_json` | `jsonb` | No | Nulo | Instantánea profesional al emitir |
| `patient_snapshot_json` | `jsonb` | No | Nulo | Instantánea de paciente al emitir |
| `template_version` | `text` | Sí | `'v1'` | Versión de plantilla aplicada |
| `qr_token_hash` | `text` | No | Nulo | UQ parcial WHERE NOT NULL; CHECK 64 hex minúsculos (`D30`) |
| `supersedes_document_id` | `uuid` | No | Nulo | FK a `clinical_documents(id)` |
| `superseded_by_document_id` | `uuid` | No | Nulo | FK a `clinical_documents(id)` |
| `voided_at` | `timestamptz` | No | Nulo | CHECK finito si presente; obligatorio si `status = 'voided'` |
| `void_reason` | `text` | No | Nulo | Obligatorio si `status = 'voided'` |
| `created_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito |
| `updated_at` | `timestamptz` | Sí | CURRENT_TIMESTAMP | CHECK finito `>= created_at` |
| `version` | `integer` | Sí | `1` | CHECK positivo |

Restricción `UNIQUE (id, account_id, document_type)` (`uq_clinical_documents_id_account_type`) para garantizar que las tablas de elementos no mezclen tipos documentales.

### 21.2 `prescription_items` y `diagnostic_order_items`

- **`prescription_items`:** `id` (PK UUIDv7), `account_id`, `document_id`, `document_type` (`CHECK (document_type = 'prescription')`), `position` (`integer > 0`, `UNIQUE (document_id, position)`), `medication_name` (obligatorio no vacío), `strength`, `dosage_form`, `dosage_instructions` (obligatorio no vacío), `route`, `frequency`, `duration`, `quantity`, `item_notes`. FK compuesta `(document_id, account_id, document_type)` a `clinical_documents(id, account_id, document_type)`.
- **`diagnostic_order_items`:** `id` (PK UUIDv7), `account_id`, `document_id`, `document_type` (`CHECK (document_type = 'diagnostic_order')`), `position` (`integer > 0`, `UNIQUE (document_id, position)`), `exam_name` (obligatorio no vacío), `item_notes`. FK compuesta `(document_id, account_id, document_type)` a `clinical_documents(id, account_id, document_type)`.

### 21.3 `clinical_document_histories`

Bitácora append-only por transición (`created`, `updated`, `issued`, `superseded`, `voided`): `id` (PK UUIDv7), `account_id`, `document_id`, `version`, `event_kind`, `actor_user_id`, `operation_id`, `snapshot_json` (`jsonb`), `reason`, `occurred_at`.

### 21.4 `clinical_document_sequences`, `clinical_document_artifacts` y `patient_document_grants`

- **`clinical_document_sequences`:** PK `(account_id, document_type, sequence_year)`, `last_value integer NOT NULL CHECK (last_value >= 0)`, `updated_at`.
- **`clinical_document_artifacts`:** `id` (PK UUIDv7), `account_id`, `document_id`, `copy_kind` IN `('pharmacy', 'patient', 'diagnostic_order')`, `template_version`, `status` IN `('pending', 'ready', 'failed')`, `storage_key`, `content_type`, `sha256`, `byte_size`, `attempt_count`, `last_error_code`, `created_at`, `updated_at`, `UNIQUE (document_id, copy_kind, template_version)`.
- **`patient_document_grants`:** `id` (PK UUIDv7), `account_id`, `patient_id`, `document_id`, `appointment_id`, `secret_hash` (`UNIQUE`, 64 hex), `actions` (`text[]` subconjunto de `read_document`, `download_pdf`), `expires_at`, `revoked_at`, `created_by_user_id`, `created_at`, `updated_at`.

### 21.5 `account_memberships` y `change_log`

- `account_memberships` incorpora `clinical_documents_read_access` y `clinical_documents_draft_access` (`text NOT NULL DEFAULT 'none'`, `CHECK (... IN ('none', 'granted'))`, `D29`).
- `change_log.audience` incorpora `'clinical_documents'`.

---

## 22. Base común de especialidades, mediciones pediátricas y perfil perinatal (Fase 1 · D31/D32)

Modelo físico propuesto para `T01` de [P-20261211-01-specialty-core-foundation](../tasks/P-20261211-01-specialty-core-foundation/plan.md) en el esquema `nightingale` (sujeto a revisión en `C01` antes de crear migraciones).

### 22.1 `accounts` (migración `20261211_01_account_specialty_modules.py`)

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `enabled_specialty_modules` | `text[]` | Sí | `ARRAY[]::text[]` | CHECK subconjunto cerrado (`'pediatrics'`, `'dentistry'`, `'neonatology'`, `'adolescent_medicine'`, `'orthodontics'`, `'endodontics'`, `'pediatric_dentistry'`); sin duplicados (`cardinality = count(distinct)`) | Módulos y sub-módulos activos de la cuenta (`D31`). |

CHECK adicional de coherencia de sub-módulos:

- Si contiene `'neonatology'` o `'adolescent_medicine'`, debe contener `'pediatrics'`.
- Si contiene `'orthodontics'` o `'endodontics'`, debe contener `'dentistry'`.
- `'pediatric_dentistry'` puede activarse por sí sola o compuesta con `'pediatrics'`/`'dentistry'`.

### 22.2 `patient_measurements`, `patient_measurement_histories` y `analytic_measurement_points` (migración `20261211_02_pediatric_measurements_and_perinatal.py`)

Amplía el conjunto cerrado `kind` / `measurement_kind` (conservando las 5 mediciones vigentes) y añade las restricciones de unidad y rango físico para las 4 nuevas mediciones:

| `kind` | `unit` obligatorio | Rango numérico (`CHECK`) | Nota |
|---|---|---|---|
| `'length'` | `'cm'` | `20.0` .. `130.0` | Longitud en decúbito (0–24 meses). |
| `'height'` | `'cm'` | `45.0` .. `250.0` | Talla de pie ($\ge 24$ meses). |
| `'head_circumference'` | `'cm'` | `15.0` .. `80.0` | Perímetro cefálico. |
| `'respiratory_rate'` | `'/min'` | `4` .. `120` | Frecuencia respiratoria. |

`patient_measurement_histories` y `analytic_measurement_points` actualizan su `CHECK` de `kind`/`measurement_kind` con los mismos cuatro valores.

### 22.3 `patient_clinical_profiles` y `patient_clinical_profile_histories` (migración `20261211_02_pediatric_measurements_and_perinatal.py`)

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `gestational_age_weeks` | `smallint` | No | Nulo | `CHECK (gestational_age_weeks IS NULL OR gestational_age_weeks BETWEEN 22 AND 44)` | Semanas de gestación al nacer (`<37` activa edad corregida). |
| `gestational_age_days` | `smallint` | No | Nulo | `CHECK (gestational_age_days IS NULL OR (gestational_age_weeks IS NOT NULL AND gestational_age_days BETWEEN 0 AND 6))` | Días adicionales de edad gestacional (`0..6`). |
| `birth_weight_g` | `integer` | No | Nulo | `CHECK (birth_weight_g IS NULL OR birth_weight_g BETWEEN 200 AND 7000)` | Peso al nacer en gramos. |

`patient_clinical_profile_histories` incorpora las mismas tres columnas y amplía `action` (`CHECK (action IN ('set', 'set_perinatal'))`).

### 22.4 `specialty_templates` y `specialty_template_histories`

Amplía `CHECK (specialty IN ('dentistry', 'pediatrics'))` en ambas tablas dentro de la migración `20261211_02_pediatric_measurements_and_perinatal.py`.

### 22.5 Dataset analítico LMS OMS 2006/2007 (`who_reference_values` en almacén analítico)

- Amplía `indicator` para incluir `'head_circumference_for_age'` junto a `'weight_for_age'`, `'length_height_for_age'`, `'weight_for_length'` y `'bmi_for_age'`.
- Conserva parámetros `L`, `M`, `S` por sexo, edad exacta en días (`0..1826` para OMS 2006) o meses/días (`5–19 años` OMS 2007) o longitud/talla (`45..110 cm` / `65..120 cm`), acompañados de `reference_version` y `source_sha256` verificados contra manifiesto oficial antes de carga.

---

## 23. Módulo de Pediatría (Fase 2 · `2A–2D` · `D33`–`D36`)

Modelo físico propuesto en `T01` de [P-20261213-01-pediatrics-module-api](../tasks/P-20261213-01-pediatrics-module-api/plan.md) en el esquema `nightingale` (sujeto a revisión en `C01` antes de crear migraciones Alembic).

### 23.1 `patient_immunizations` y `patient_immunization_histories` (migración `20261213_01_pediatric_immunizations_extended.py`)

Amplía ambas tablas con columnas opcionales retrocompatibles:

| Columna | Tipo | Obligatoria | Por defecto | Regla (`CHECK`) | Significado |
|---|---|---|---|---|---|
| `cvx_code` | `text` | No | Nulo | `CHECK (cvx_code IS NULL OR cvx_code ~ '^[0-9]{1,6}$')` | Código estándar CDC CVX. |
| `manufacturer` | `text` | No | Nulo | `CHECK (manufacturer IS NULL OR btrim(manufacturer) <> '')` | Fabricante comercial. |
| `expiration_date` | `date` | No | Nulo | — | Fecha de vencimiento del lote. |
| `funding_source` | `text` | Sí | `'unknown'` | `CHECK (funding_source IN ('public', 'private', 'unknown'))` | Esquema público vs. privado. |
| `adverse_event_note` | `text` | No | Nulo | `CHECK (adverse_event_note IS NULL OR btrim(adverse_event_note) <> '')` | Registro ESAVI asociado. |
| `contraindication_note` | `text` | No | Nulo | `CHECK (contraindication_note IS NULL OR btrim(contraindication_note) <> '')` | Contraindicación o precaución documentada. |

### 23.2 `pediatric_development_assessments` y `pediatric_development_assessment_histories` (migración `20261213_02_pediatric_development_and_screenings.py`)

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | — | PK UUIDv7 | Identificador de evaluación de desarrollo. |
| `account_id`, `patient_id` | `uuid` | Sí | — | FK compuesta a `patients(id, account_id)` | Aislamiento por cuenta y paciente. |
| `encounter_id` | `uuid` | No | Nulo | FK compuesta opcional a `encounters(id, account_id, patient_id)` | Atención asociada si existe. |
| `assessed_at` | `timestamptz` | Sí | — | — | Instante clínico de evaluación. |
| `age_months_at_assessment` | `smallint` | Sí | — | `CHECK (age_months_at_assessment >= 0 AND age_months_at_assessment <= 240)` | Edad en meses al evaluar. |
| `gross_motor_status`, `fine_motor_status`, `language_hearing_status`, `social_adaptive_status` | `text` | Sí | — | `CHECK (... IN ('expected', 'monitor', 'concern', 'not_evaluated'))` | Estado en las 4 esferas de neurodesarrollo. |
| `regression_detected` | `boolean` | Sí | `false` | — | Señal de pérdida/regresión de hitos (`D34`). |
| `regression_notes`, `summary_notes` | `text` | No | Nulo | `CHECK (... IS NULL OR btrim(...) <> '')` | Observaciones clínicas no vacías. |
| `record_status` | `text` | Sí | `'valid'` | `CHECK (record_status IN ('valid', 'entered-in-error'))` | Anulación lógica terminal. |
| `correction_reason` | `text` | No | Nulo | — | Motivo de corrección o anulación. |
| `version`, `created_at`, `updated_at` | `integer`, `timestamptz` | Sí | `1` | `CHECK (version >= 1)` | Control optimista optimizado por versión. |

`pediatric_development_assessment_histories` replica la instantánea inmutable con `action` (`CHECK (action IN ('created', 'updated', 'invalidated'))`), `actor_user_id` y `operation_id`.

### 23.3 `pediatric_screenings` y `pediatric_screening_histories` (migración `20261213_02_pediatric_development_and_screenings.py`)

| Columna | Tipo | Obligatoria | Por defecto | Clave / regla | Significado |
|---|---|---|---|---|---|
| `id` | `uuid` | Sí | — | PK UUIDv7 | Identificador de tamizaje. |
| `account_id`, `patient_id`, `encounter_id` | `uuid` | Sí / No | — | FK compuestas a `patients` y opcional `encounters` | Ámbito y atención vinculada. |
| `instrument_code` | `text` | Sí | — | `CHECK (instrument_code IN ('mchat_rf', 'asq3', 'phq9a', 'epds', 'newborn_metabolic', 'newborn_hearing', 'newborn_pulse_ox', 'red_reflex', 'visual_acuity', 'audiometry', 'hemoglobin_12m'))` | Instrumento estandarizado aplicado. |
| `screened_at` | `timestamptz` | Sí | — | — | Fecha/hora de realización. |
| `raw_score` | `numeric(6,2)` | No | Nulo | `CHECK (raw_score IS NULL OR raw_score >= 0)` | Puntaje numérico cuando aplica. |
| `risk_band` | `text` | Sí | — | `CHECK (risk_band IN ('low', 'medium', 'high', 'pass', 'refer', 'not_applicable'))` | Resultado/banda informativa del instrumento. |
| `domain_summary`, `follow_up_note` | `text` | No | Nulo | `CHECK (... IS NULL OR btrim(...) <> '')` | Resumen y seguimiento sugerido. |
| `record_status`, `correction_reason`, `version`, `created_at`, `updated_at` | — | Sí / No | `'valid'`, `1` | Igual que `23.2` | Estado, trazabilidad y concurrencia. |

`pediatric_screening_histories` conserva la historia inmutable equivalente.

### 23.4 `prescription_items` y `clinical_documents` (migración `20261213_03_pediatric_prescriptions_and_deliverables.py`)

- **`prescription_items`:** añade columnas opcionales `weight_kg_basis` (`numeric(5,2)`, `CHECK (weight_kg_basis IS NULL OR (weight_kg_basis > 0 AND weight_kg_basis <= 300))`), `mg_per_kg_basis` (`numeric(8,3)`, `CHECK (mg_per_kg_basis IS NULL OR mg_per_kg_basis > 0)`), `schedule_kind` (`text NOT NULL DEFAULT 'fixed'`, `CHECK (schedule_kind IN ('fixed', 'conditional'))`), `condition_text` (`text`, `CHECK ((schedule_kind = 'conditional' AND condition_text IS NOT NULL AND btrim(condition_text) <> '') OR schedule_kind = 'fixed')`) y `bottles_count` (`smallint`, `CHECK (bottles_count IS NULL OR (bottles_count BETWEEN 1 AND 99))`).
- **`clinical_documents`:** amplía `document_type` (`CHECK (document_type IN ('prescription', 'diagnostic_order', 'parent_guidance'))`) y añade `safety_netting_notes` (`text`) y `anticipatory_guidance_notes` (`text`) opcionales.

### 23.5 Referencia AAP 2017 y `change_log`

- Almacén analítico incorpora paquete estático verificado por **SHA-256** de tablas normativas **AAP 2017** para percentil de PA pediátrica ($\ge 3$ años) por edad, sexo y percentil de talla.
- `change_log` proyecta `pediatric_development_assessment` y `pediatric_screening` bajo la audiencia clínica `encounters` (`D36`).

---

## 24. Módulo de Odontología (Fase 3 · `3A–3D` · `D37`–`D40`)

Modelo físico propuesto en `T01` de [P-20261213-02-dentistry-module-api](../tasks/P-20261213-02-dentistry-module-api/plan.md) en el esquema `nightingale` (sujeto a revisión en `C01` antes de crear migraciones Alembic).

### 24.1 `dental_findings`, `dental_finding_histories`, `dental_treatments` y `dental_treatment_histories` (migración `20261213_04_dental_odontogram_3layers.py` · `3A`)

- **`dental_findings` y `dental_finding_histories`:**
  - Añaden columna `layer` (`text NOT NULL DEFAULT 'active_finding'`, sin default en historia, `CHECK (layer IN ('preexisting', 'active_finding', 'performed_treatment'))`).
  - Amplían `surface` `CHECK` con `'radicular'` además de las 8 existentes (`'vestibular'`, `'palatina'`, `'lingual'`, `'mesial'`, `'distal'`, `'oclusal'`, `'incisal'`, `'cervical'`).
  - Amplían `finding_kind` `CHECK` con `'amalgam'`, `'implant'`, `'root_remnant'`, `'fistula'`, `'mobility'`, `'periapical_lesion'`, `'leaking_restoration'`, `'sealant'`, `'endodontic_treatment'`.
  - Conservan el `CHECK` estricto de dentición mixta FDI (`11..48` dígito `1..8`, `51..85` dígito `1..5`).
  - Reemplazan `uq_dental_findings_active` por índice único parcial sobre `(account_id, patient_id, layer, tooth_fdi, COALESCE(surface, ''), finding_kind) WHERE record_status = 'valid' AND finding_status = 'active'`.
  - Añaden trigger `guard_dental_preexisting_immutable` (`BEFORE UPDATE` en `dental_findings`): cuando `OLD.layer = 'preexisting'`, solo permite la transición de anulación terminal (`OLD.record_status = 'valid' AND NEW.record_status = 'entered-in-error'` con `correction_reason` no vacío y sin mutar campos clínicos); rechaza cualquier otra actualización o resolución.
- **`dental_treatments` y `dental_treatment_histories`:**
  - Amplían `treatment_kind` `CHECK` con `'endodontics'`, `'implant'`, `'prophylaxis'`, `'periodontal_therapy'`, `'prosthesis'`, `'sealant'`, `'orthodontics'`.

### 24.2 Periodontograma de 6 puntos (`specialties` · migración `20261213_05_dental_periodontogram.py` · `3B`)

Cuatro tablas tipadas (sin JSON libre) bajo propietario `specialties` y permiso `specialty_templates`:

- **`dental_periodontal_charts` y `dental_periodontal_chart_histories`:**
  - `id` (`uuid` PK UUIDv7), `account_id`, `patient_id` (FK compuesta a `account_patients`, `RESTRICT`), `encounter_id` (FK compuesta opcional a `clinical_encounters`, `RESTRICT`), `charted_at` (`timestamptz` finito), `notes` (`text` opcional no vacío), `captured_at_local` (`timestamptz` opcional finito), `record_status` (`'valid' | 'entered-in-error'`), `correction_reason` (`text` opcional no vacío), `created_by_user_id`, `updated_by_user_id` (FK a `account_memberships`), `created_at`, `updated_at`, `version` (`integer >= 1`, FK diferida a historia).
  - `dental_periodontal_chart_histories` replica la instantánea de cabecera más `teeth_snapshot_json` o filas asociadas inmutables con `action` (`'created' | 'updated' | 'invalidated'`), `actor_user_id`, `operation_id` (FK diferida a `operation_receipts`) y `changed_at`, protegida con `guard_history` (`SELECT, INSERT` para `nightingale_runtime`).
- **`dental_periodontal_teeth`:**
  - `id` (`uuid` PK UUIDv7), `account_id`, `patient_id`, `chart_id` (FK compuesta a `dental_periodontal_charts(account_id, id, patient_id)`), `chart_version` (`integer >= 1`), `tooth_fdi` (`smallint`, `CHECK` FDI mixto `11..48`/`51..85`), `is_missing` (`boolean NOT NULL DEFAULT false`), `is_implant` (`boolean NOT NULL DEFAULT false`), `mobility_grade` (`smallint`, `CHECK (mobility_grade IS NULL OR mobility_grade BETWEEN 0 AND 3)`), `furcation_grade` (`smallint`, `CHECK (furcation_grade IS NULL OR furcation_grade BETWEEN 0 AND 3)`), `note` (`text` opcional no vacío).
  - `UNIQUE (account_id, chart_id, chart_version, tooth_fdi)`.
- **`dental_periodontal_sites`:**
  - `id` (`uuid` PK UUIDv7), `account_id`, `patient_id`, `tooth_record_id` (FK a `dental_periodontal_teeth(id)`), `site_code` (`text NOT NULL CHECK (site_code IN ('MB', 'B', 'DB', 'ML', 'L', 'DL'))`), `probing_depth_mm` (`smallint NOT NULL CHECK (probing_depth_mm BETWEEN 0 AND 15)`), `gingival_margin_mm` (`smallint NOT NULL CHECK (gingival_margin_mm BETWEEN -10 AND 15)` — negativo permitido para sobrecrecimiento/margen coronal), `bleeding_on_probing` (`boolean NOT NULL DEFAULT false`), `suppuration` (`boolean NOT NULL DEFAULT false`), `plaque` (`boolean NOT NULL DEFAULT false`).
  - `UNIQUE (tooth_record_id, site_code)`.
  - `NIC = probing_depth_mm + gingival_margin_mm` y `% BOP` se calculan de forma determinista en dominio (sin duplicar columnas calculadas mutables).

### 24.3 Fases biológicas, `Plan A/B/C` y provisionales (`care_plans` · migración `20261213_06_care_plans_dental_phases.py` · `3C`)

Extiende `care_plans` y `care_plan_histories` con columnas opcionales retrocompatibles (estrictamente **sin precios, montos ni campos financieros**):

| Columna | Tipo | Obligatoria | Regla (`CHECK`) | Significado |
|---|---|---|---|---|
| `treatment_phase` | `text` | No | `IN ('1_urgency', '2_hygienic_periodontal', '3_restorative_endodontic', '4_rehabilitation_prosthetic_orthodontic', '5_maintenance')` | Jerarquía biológica odontológica. |
| `clinical_lifecycle_status` | `text` | No | `IN ('proposed', 'approved', 'in_progress_provisional', 'completed', 'interrupted')` | Ciclo clínico de avance/abandono. |
| `alternative_group_id` | `uuid` | No | `uuid_extract_version(alternative_group_id) IS NOT DISTINCT FROM 7` | Agrupa alternativas `Plan A/B/C` comparables. |
| `alternative_label` | `text` | No | `IN ('plan_a', 'plan_b', 'plan_c')`; en pareja con `alternative_group_id` | Etiqueta de alternativa terapéutica. |
| `is_selected_alternative` | `boolean` | No | Solo presente si `alternative_group_id IS NOT NULL` | Marca la alternativa elegida frente a las descartadas. |
| `provisional_due_date` | `text` | No | Fecha clínica parcial válida (`ClinicalDate`) | Fecha límite de curación/provisional para alerta de vencimiento. |

- Índices únicos parciales en `care_plans`:
  - `uq_care_plans_alternative_label`: `(account_id, patient_id, alternative_group_id, alternative_label) WHERE record_status = 'valid' AND alternative_group_id IS NOT NULL`.
  - `uq_care_plans_selected_alternative`: `(account_id, patient_id, alternative_group_id) WHERE record_status = 'valid' AND is_selected_alternative = true`.

### 24.4 Evolución técnica por sesión y laboratorio dental (`specialties` · migración `20261213_07_dental_sessions_and_lab_orders.py` · `3D` parte 1)

Dos pares de tablas tipadas (estado actual + historia inmutable append-only) bajo propietario `specialties` y permiso `specialty_templates`:

- **`dental_session_notes` y `dental_session_note_histories`:**
  - Ámbito: `id`, `account_id`, `patient_id`, `encounter_id` (opcional), `care_plan_id` (opcional FK compuesta a `care_plans`), `session_at` (`timestamptz` finito), `branch` (`'operative' | 'endodontics' | 'surgery_extraction' | 'rehabilitation_implants' | 'periodontics' | 'orthodontics' | 'general'`), `teeth_fdi` (`smallint[]` FDI válido no vacío), `surfaces` (`text[]` subconjunto cerrado de `Surface`).
  - Anestesia y aislamiento: `anesthesia_technique`, `anesthetic_drug`, `vasoconstrictor`, `anesthesia_carpules` (`numeric(4,2) CHECK (> 0 AND <= 20)`), `isolation_kind` (`'absolute_rubber_dam' | 'relative' | 'none'`).
  - Campos tipados por rama (sin JSON libre):
    - Operatoria: `adhesive_system`, `resin_brand`, `resin_shade`.
    - Endodoncia: `canal_count` (`smallint 1..8`), `working_length_mm` (`numeric(5,2) > 0`), `reference_point`, `master_apical_file`, `irrigant`, `obturation_or_medication`.
    - Cirugía/Exodoncia: `extraction_complexity` (`'simple' | 'complex'`), `suture_material`, `suture_removal_due_date` (`ClinicalDate`).
    - Rehabilitación/Implantes: `implant_brand`, `implant_diameter_mm` (`numeric(4,2) > 0`), `implant_length_mm` (`numeric(4,2) > 0`), `insertion_torque_ncm` (`numeric(5,2) >= 0`), `shade_guide`, `cement_type` (`'provisional' | 'definitive'`).
  - Indicaciones post-operatorias tipadas: `post_op_bite_precaution` (`boolean`), `post_op_extraction_care` (`boolean`), `post_op_white_diet` (`boolean`), `post_op_notes` (`text` opcional no vacío), más columnas estándar de vigencia (`record_status`, `correction_reason`, autores, `version`).
- **`dental_lab_orders` y `dental_lab_order_histories`:**
  - Ámbito: `id`, `account_id`, `patient_id`, `encounter_id` (opcional), `care_plan_id` (opcional), `appointment_id` (opcional FK compuesta a `appointments`), `laboratory_name` (`text NOT NULL` no vacío), `work_type` (`text NOT NULL` no vacío), `teeth_fdi` (`smallint[]` FDI válido no vacío), `material` (`text` opcional no vacío), `shade_spec` (`text` opcional no vacío), `bite_registration_note` (`text` opcional no vacío), `clinical_stage` (`'structure_try_in' | 'esthetic_try_in' | 'final_cementation'`), `order_status` (`'ordered' | 'sent_to_lab' | 'received_from_lab' | 'try_in_completed' | 'cemented' | 'cancelled'`), `sent_date` (`ClinicalDate`), `promised_date` (`ClinicalDate`), `received_date` (`ClinicalDate`), `notes` (`text` opcional no vacío), más columnas estándar de vigencia (`record_status`, `correction_reason`, autores, `version`).

### 24.5 Imagenología tipada y consentimientos informados `CON` (migración `20261213_08_dental_imaging_and_consents.py` · `3D` parte 2)

- **`diagnostic_reports` y `diagnostic_report_histories`:**
  - Añaden `imaging_modality` (`text`, `CHECK (imaging_modality IS NULL OR (report_kind = 'imaging' AND imaging_modality IN ('periapical', 'bitewing', 'panoramic', 'cbct', 'intraoral_photo', 'extraoral_photo')))`) y `teeth_fdi` (`smallint[]`, `CHECK` FDI válido sin duplicados cuando presente).
- **`clinical_documents` y `clinical_document_artifacts`:**
  - `clinical_documents.document_type` amplía su `CHECK` a `('prescription', 'diagnostic_order', 'parent_guidance', 'informed_consent')`.
  - `clinical_documents` añade `procedure_name` (`text`), `teeth_fdi` (`smallint[]` FDI válido), `specific_risks` (`text`) y `alternatives_discussed` (`text`). Un `CHECK` exige `procedure_name` y `specific_risks` no vacíos cuando `document_type = 'informed_consent'`.
  - `clinical_document_artifacts.copy_kind` amplía su `CHECK` a `('pharmacy', 'patient', 'diagnostic_order', 'parent_guidance', 'informed_consent')`.
  - `clinical_document_sequences` admite `document_type = 'informed_consent'` para emitir numeración `CON-YYYY-000001`.
  - `patient_document_grants` mantiene exclusión aplicativa para `document_type = 'informed_consent'` (nunca concedible al Hub público).

### 24.6 `change_log` y proyecciones `sync`

- `change_log` y las proyecciones `sync` incorporan `dental_periodontal_chart`, `dental_session_note` y `dental_lab_order` bajo la audiencia clínica `clinical_specialty_templates` (`specialty_templates`), y amplían `dental_finding`, `dental_treatment`, `care_plan`, `diagnostic_report` y `clinical_document` de forma retrocompatible. No se crean permisos clínicos nuevos ni audiencias adicionales.

---

## 25. Odontopediatría y Sinergia Agenda $\leftrightarrow$ Clínica (Fase 4 · `4A–4C` · `D41`–`D43`)

Modelo físico propuesto en `T01` de [P-20261214-01-pediatric-dentistry-synergy-api](../tasks/P-20261214-01-pediatric-dentistry-synergy-api/plan.md) en el esquema `nightingale` (sujeto a revisión en `C01` antes de crear migraciones Alembic).

### 25.1 Protocolos preventivos odontopediátricos (`specialties` · migración `20261215_01_pediatric_dental_preventive.py` · `4B`)

Un par de tablas tipadas (estado actual + historia inmutable append-only, sin JSON libre ni sobrecarga de `specialty_templates`) bajo propietario `specialties` y permiso `specialty_templates`:

- **`pediatric_dental_preventive_records`:**
  - `id` (`uuid` PK UUIDv7), `account_id`, `patient_id` (FK compuesta a `account_patients`, `RESTRICT`), `encounter_id` (FK compuesta opcional a `clinical_encounters`, `RESTRICT`), `recorded_at` (`timestamptz` finito NOT NULL), `captured_at_local` (`timestamptz` finito opcional).
  - Riesgo y flúor: `caries_risk_level` (`text NOT NULL`, `CHECK (caries_risk_level IN ('low', 'moderate', 'high'))`), `fluoride_varnish_applied` (`boolean NOT NULL DEFAULT false`), `fluoride_varnish_product` (`text` opcional, `CHECK (fluoride_varnish_product IS NULL OR (fluoride_varnish_applied AND btrim(fluoride_varnish_product) <> ''))`), `fluoride_next_due_date` (`text` opcional, fecha clínica parcial válida `ClinicalDate`).
  - Sellantes y erupción: `sealant_teeth_fdi` (`smallint[] NOT NULL DEFAULT ARRAY[]::smallint[]`, `CHECK` FDI mixto válido `11..48` dígito `1..8` o `51..85` dígito `1..5` y sin duplicados), `eruption_stage` (`text NOT NULL`, `CHECK (eruption_stage IN ('pre_eruption', 'primary', 'mixed', 'permanent'))`), `erupting_teeth_fdi` (`smallint[] NOT NULL DEFAULT ARRAY[]::smallint[]`, `CHECK` FDI mixto válido y sin duplicados), `exfoliating_teeth_fdi` (`smallint[] NOT NULL DEFAULT ARRAY[]::smallint[]`, `CHECK` FDI temporal válido `51..85` dígito `1..5` y sin duplicados).
  - Guías preventivas por edad: `hygiene_guidance_given` (`boolean NOT NULL DEFAULT false`), `diet_counseling_given` (`boolean NOT NULL DEFAULT false`), `age_guidance_band` (`text` opcional, `CHECK (age_guidance_band IS NULL OR age_guidance_band IN ('0_12m', '1_3y', '3_6y', '6_12y', '12_18y'))`), `notes` (`text` opcional no vacío `CHECK (notes IS NULL OR btrim(notes) <> '')`).
  - Ciclo de vida y concurrencia: `record_status` (`text NOT NULL DEFAULT 'valid'`, `CHECK (record_status IN ('valid', 'entered-in-error'))`), `correction_reason` (`text` opcional no vacío; obligatorio si `record_status = 'entered-in-error'`), `created_by_user_id`, `updated_by_user_id` (FK compuesta a `account_memberships`), `created_at` (`timestamptz` finito NOT NULL), `updated_at` (`timestamptz` finito NOT NULL `>= created_at`), `version` (`integer NOT NULL DEFAULT 1`, `CHECK (version >= 1)`, FK diferida a historia).
  - Restricciones `CHECK` con identificadores $\le 63$ caracteres en PostgreSQL (`ck_pd_prev_*`) y clave única `(account_id, id, version)` para la FK diferida con historia; índice de lectura `(account_id, patient_id, recorded_at DESC, id)`.
- **`pediatric_dental_preventive_record_histories`:**
  - Replica la instantánea completa de los campos de `pediatric_dental_preventive_records` junto con `id` (`uuid` PK UUIDv7), `record_id` (`uuid`), `action` (`text NOT NULL`, `CHECK (action IN ('created', 'updated', 'invalidated'))`), `actor_user_id` (`uuid`), `operation_id` (`uuid`, FK diferida a `operation_receipts`) y `changed_at` (`timestamptz` finito NOT NULL).
  - `UNIQUE (account_id, record_id, version)` y protección mediante `guard_history` (`SELECT, INSERT` para `nightingale_runtime`, sin `UPDATE` ni `DELETE`).

### 25.2 Sin nuevas tablas para `4A` (tope AAPD) ni `4C` (sinergia Agenda $\leftrightarrow$ Clínica)

- **`4A` (`local_anesthetic_ceiling.py`):** evaluador puro de solo lectura que consume el último peso válido en `patient_measurements` (si el actor posee `measurements read`) y fecha de nacimiento en `patient_clinical_profiles` sin crear tablas ni persistir cálculos.
- **`4C` (sinergia en lectura bajo demanda):** evaluadores puros sin tablas nuevas ni filas de intención automática sobre `patient_clinical_profiles`, `patient_immunizations`, `care_plans`, `dental_lab_orders`, `pediatric_dental_preventive_records`, `appointments` y `accounts`. Nunca escriben en `appointment_histories` ni amplían permisos o el Hub público (`D43`).

### 25.3 `change_log` y proyecciones `sync`

- `change_log` y las proyecciones `sync` añaden `pediatric_dental_preventive_record` bajo la audiencia clínica existente `clinical_specialty_templates` (`specialty_templates`), sin introducir nuevos permisos clínicos ni audiencias adicionales.

## 26. Módulo de Inventario de Consultorio (`inventory` · `D44` · diseño para revisión `C01`)

Modelo físico propuesto en `T02` de [P-20261216-01-practice-inventory-api](../tasks/P-20261216-01-practice-inventory-api/plan.md) en el esquema `nightingale` (sujeto a aceptación de `C01` antes de crear migraciones Alembic). Conserva las convenciones de §2: `id` UUIDv7 con `CHECK` de versión 7/variante RFC 9562, `account_id` obligatorio con FK compuesta en toda relación, `isfinite(...)` en cada `date` y `timestamptz`, restricciones `CHECK` con identificadores $\le 63$ caracteres (`ck_inv_*`), sin triggers de `UPDATE`, sin referencias hacia datos clínicos ni PII de pacientes.

### 26.1 Permisos de inventario en `account_memberships`

Extiende `account_memberships` con tres columnas administrativas independientes (mismo patrón que `billing_*_access`, `D27`/`D44`):

| Columna | Tipo | Obligatoria | Default | Regla (`CHECK`) |
|---|---|---|---|---|
| `inventory_read_access` | `text` | Sí | `'none'` | `IN ('none', 'granted')` |
| `inventory_use_access` | `text` | Sí | `'none'` | `IN ('none', 'granted')` |
| `inventory_manage_access` | `text` | Sí | `'none'` | `IN ('none', 'granted')` |

### 26.2 Tablas físicas de `inventory`

1. **`inventory_locations`:**
   - Columnas: `id` (`uuid` PK UUIDv7), `account_id` (`uuid` NOT NULL, FK a `accounts`, `RESTRICT`), `name` (`text` NOT NULL, `CHECK (btrim(name) <> '')`), `description` (`text` opcional, `CHECK (description IS NULL OR btrim(description) <> '')`), `status` (`text` NOT NULL DEFAULT `'active'`, `CHECK (status IN ('active', 'inactive'))`), `created_at` (`timestamptz` finito NOT NULL DEFAULT `CURRENT_TIMESTAMP`), `updated_at` (`timestamptz` finito NOT NULL `>= created_at`), `version` (`integer` NOT NULL DEFAULT `1`, `CHECK (version >= 1)`).
   - Claves e índices: `UNIQUE (account_id, id)`; índice único `uq_inv_locations_name` sobre `(account_id, lower(btrim(name)))`.

2. **`inventory_suppliers`:**
   - Columnas: `id` (`uuid` PK UUIDv7), `account_id` (`uuid` NOT NULL, FK a `accounts`, `RESTRICT`), `name` (`text` NOT NULL, `CHECK (btrim(name) <> '')`), `phone_code` (`text` opcional, en pareja con `phone` cuando uno está presente), `phone` (`text` opcional, `CHECK (phone IS NULL OR btrim(phone) <> '')`), `email` (`text` opcional, `CHECK (email IS NULL OR btrim(email) <> '')`), `notes` (`text` opcional, `CHECK (notes IS NULL OR btrim(notes) <> '')`), `status` (`text` NOT NULL DEFAULT `'active'`, `CHECK (status IN ('active', 'inactive'))`), `created_at`, `updated_at`, `version`.
   - Claves e índices: `UNIQUE (account_id, id)`; índice único `uq_inv_suppliers_name` sobre `(account_id, lower(btrim(name)))`.

3. **`inventory_items`:**
   - Identidad y clasificación: `id` (`uuid` PK UUIDv7), `account_id` (`uuid` NOT NULL, FK a `accounts`, `RESTRICT`), `name` (`text` NOT NULL, `CHECK (btrim(name) <> '')`), `sku` (`text` opcional, `CHECK (sku IS NULL OR btrim(sku) <> '')`), `template_item_code` (`text` opcional, `CHECK (template_item_code IS NULL OR btrim(template_item_code) <> '')`), `item_kind` (`text` NOT NULL, `CHECK (item_kind IN ('consumable', 'expirable_consumable', 'reusable_instrument'))`), `category` (`text` NOT NULL, `CHECK (category IN ('ppe_biosafety', 'wound_care_injection', 'reusable_instruments', 'diagnostic_equipment', 'specialty_supplies', 'emergency_kit', 'waste_and_office'))`).
   - Conteo, ubicación y proveedor: `counting_unit` (`text` NOT NULL, `CHECK (counting_unit IN ('unit', 'box', 'pack', 'bottle', 'roll', 'set', 'kit', 'tray'))`), `pack_size_note` (`text` opcional, `CHECK (pack_size_note IS NULL OR btrim(pack_size_note) <> '')`), `location_id` (`uuid` opcional, FK compuesta `(account_id, location_id)` a `inventory_locations(account_id, id)`, `RESTRICT`), `preferred_supplier_id` (`uuid` opcional, FK compuesta `(account_id, preferred_supplier_id)` a `inventory_suppliers(account_id, id)`, `RESTRICT`).
   - Existencias y umbrales (`IN-O02`): `current_qty` (`integer` NOT NULL DEFAULT `0`, `CHECK (current_qty >= 0)`), `min_stock` (`integer` NOT NULL DEFAULT `0`, `CHECK (min_stock >= 0)`), `par_level` (`integer` NOT NULL DEFAULT `0`, `CHECK (par_level >= min_stock)`).
   - Instrumental reutilizable (`IN-O06`): `instrument_status` (`text` opcional, `CHECK ((item_kind = 'reusable_instrument' AND instrument_status IN ('operational', 'in_sterilization', 'maintenance', 'damaged', 'retired')) OR (item_kind <> 'reusable_instrument' AND instrument_status IS NULL))`), `maintenance_notes` (`text` opcional, `CHECK (maintenance_notes IS NULL OR (item_kind = 'reusable_instrument' AND btrim(maintenance_notes) <> ''))`), `next_maintenance_date` (`date` finito opcional, `CHECK (next_maintenance_date IS NULL OR item_kind = 'reusable_instrument')`).
   - Costo unitario de compra opcional (`IN-D08`): `last_unit_cost` (`numeric(12, 2)` opcional), `cost_currency` (`text` opcional, `CHECK ((last_unit_cost IS NULL AND cost_currency IS NULL) OR (last_unit_cost IS NOT NULL AND last_unit_cost >= 0 AND cost_currency IN ('USD', 'VES')))`).
   - Estado y concurrencia: `notes` (`text` opcional, `CHECK (notes IS NULL OR btrim(notes) <> '')`), `status` (`text` NOT NULL DEFAULT `'active'`, `CHECK (status IN ('active', 'inactive'))`), `created_at`, `updated_at`, `version`.
   - Claves e índices: `UNIQUE (account_id, id)`; índice único parcial `uq_inv_items_template_code` sobre `(account_id, template_item_code) WHERE template_item_code IS NOT NULL`; índices `ix_inv_items_alerts` sobre `(account_id, status, current_qty, min_stock)` y `ix_inv_items_location` sobre `(account_id, location_id, status)`.

4. **`inventory_batches`** *(solo para artículos `expirable_consumable`; validado también en aplicación)*:
   - Columnas: `id` (`uuid` PK UUIDv7), `account_id` (`uuid` NOT NULL), `item_id` (`uuid` NOT NULL, FK compuesta `(account_id, item_id)` a `inventory_items(account_id, id)`, `RESTRICT`), `batch_code` (`text` NOT NULL, `CHECK (btrim(batch_code) <> '')`), `expires_at` (`date` finito NOT NULL), `qty_remaining` (`integer` NOT NULL DEFAULT `0`, `CHECK (qty_remaining >= 0)`), `status` (`text` NOT NULL DEFAULT `'active'`, `CHECK ((status = 'depleted' AND qty_remaining = 0) OR (status = 'active' AND qty_remaining > 0) OR (status = 'quarantined'))`), `quarantine_reason` (`text` opcional, `CHECK (quarantine_reason IS NULL OR btrim(quarantine_reason) <> '')`), `created_at`, `updated_at`, `version`.
   - Claves e índices: `UNIQUE (account_id, id)`; `UNIQUE (account_id, item_id, batch_code, expires_at)`; índice FEFO `ix_inv_batches_fefo` sobre `(account_id, item_id, status, expires_at, id)`.

5. **`inventory_movements`** *(Kardex inmutable append-only)*:
   - Columnas: `id` (`uuid` PK UUIDv7), `account_id` (`uuid` NOT NULL), `item_id` (`uuid` NOT NULL, FK compuesta a `inventory_items`), `batch_id` (`uuid` opcional, FK compuesta `(account_id, batch_id)` a `inventory_batches(account_id, id)`, `RESTRICT`), `restock_order_id` (`uuid` opcional, FK compuesta `(account_id, restock_order_id)` a `inventory_restock_orders(account_id, id)`, `RESTRICT`), `movement_kind` (`text` NOT NULL, `CHECK (movement_kind IN ('purchase_in', 'usage_out', 'cycle_count_adjustment', 'waste_expired', 'waste_damaged', 'return_in', 'instrument_status_change'))`), `qty_delta` (`integer` NOT NULL, `CHECK ((movement_kind = 'instrument_status_change' AND qty_delta = 0) OR (movement_kind <> 'instrument_status_change' AND qty_delta <> 0))`), `qty_before` (`integer` NOT NULL, `CHECK (qty_before >= 0)`), `qty_after` (`integer` NOT NULL, `CHECK (qty_after >= 0 AND qty_after = qty_before + qty_delta)`), `unit_cost` (`numeric(12, 2)` opcional), `cost_currency` (`text` opcional coherente en pareja con `unit_cost`, `>= 0` y `'USD' | 'VES'`), `reason` (`text` opcional, `CHECK (reason IS NULL OR btrim(reason) <> '')`), `actor_user_id` (`uuid` NOT NULL, FK a `app_users`, `RESTRICT`), `operation_id` (`uuid` opcional UUIDv7), `occurred_at` (`timestamptz` finito NOT NULL), `created_at` (`timestamptz` finito NOT NULL DEFAULT `CURRENT_TIMESTAMP`).
   - Protección e índices: `nightingale_runtime` recibe únicamente `SELECT, INSERT` (sin `UPDATE` ni `DELETE`, protegido con `guard_history`); índice de lectura `ix_inv_movements_item` sobre `(account_id, item_id, occurred_at DESC, id)`.

6. **`inventory_restock_orders` y `inventory_restock_order_items`:**
   - `inventory_restock_orders`: `id` (`uuid` PK UUIDv7), `account_id` (`uuid` NOT NULL, FK a `accounts`, `RESTRICT`), `supplier_id` (`uuid` opcional, FK compuesta a `inventory_suppliers(account_id, id)`, `RESTRICT`), `status` (`text` NOT NULL DEFAULT `'draft'`, `CHECK (status IN ('draft', 'sent', 'received', 'cancelled'))`), `notes` (`text` opcional no vacío), `ordered_at` (`timestamptz` finito opcional), `received_at` (`timestamptz` finito opcional), `created_by_user_id` (`uuid` NOT NULL, FK a `app_users`, `RESTRICT`), `created_at`, `updated_at`, `version`; `CHECK` de coherencia (`status = 'sent' -> ordered_at IS NOT NULL`, `status = 'received' -> received_at IS NOT NULL`); `UNIQUE (account_id, id)`; índice `ix_inv_orders_status` sobre `(account_id, status, created_at DESC, id)`.
   - `inventory_restock_order_items`: `id` (`uuid` PK UUIDv7), `account_id` (`uuid` NOT NULL), `order_id` (`uuid` NOT NULL, FK compuesta a `inventory_restock_orders`, `RESTRICT`), `item_id` (`uuid` NOT NULL, FK compuesta a `inventory_items`, `RESTRICT`), `requested_qty` (`integer` NOT NULL, `CHECK (requested_qty > 0)`), `received_qty` (`integer` NOT NULL DEFAULT `0`, `CHECK (received_qty >= 0)`), `unit_cost` (`numeric(12, 2)` opcional), `cost_currency` (`text` opcional coherente con `unit_cost`), `batch_code` (`text` opcional no vacío), `expires_at` (`date` finito opcional); `UNIQUE (order_id, item_id)`. `nightingale_runtime` recibe `SELECT, INSERT, UPDATE, DELETE` para soportar `replace_lines` en borradores.

### 26.3 `change_log` y proyecciones `sync`

- `change_log_audience_check` incorpora la audiencia cerrada `inventory` (`inventory_read`) y entidades `inventory_location`, `inventory_supplier`, `inventory_item`, `inventory_batch`, `inventory_movement` e `inventory_restock_order`. No proyecta datos hacia audiencias clínicas, `billing` o Patient Hub.

---

## 27. Historia Clínica Pediátrica Integral — Normativa Venezuela (MPPS / PAI-SVPP / LOPNNA · `D48`–`D52` · aprobado en `C01` 2026-12-21)

Modelo físico aprobado en `C01` (2026-12-21) de [P-20261221-01-pediatrics-ve-clinical-record-api](../tasks/P-20261221-01-pediatrics-ve-clinical-record-api/plan.md) en el esquema `nightingale`. Respeta las convenciones de §2 y §§21–26: `id` UUIDv7 con `CHECK` de versión 7/variante RFC 9562, `account_id` obligatorio con FK compuesta en toda relación, `isfinite(...)` en cada `date`/`timestamptz`, restricciones `CHECK` con identificadores `<= 63` caracteres, FK diferida hacia historias append-only protegidas con `guard_history` (`SELECT, INSERT` para `nightingale_runtime`), y aislamiento total frente a `vademecum`, `billing` y Patient Hub público.

### 27.1 Identificación venezolana y ficha médico-legal (`patients` · `D48`)

- **`patient_identifiers`:** amplía `CHECK (document_type IN ('national_id', 'passport', 'school_id', 'birth_certificate'))` (intercalación `C`). Conserva `document_number` alfanumérico libre no vacío (`btrim(document_number) <> ''`, intercalación `C`, sin recortar ceros ni prefijos significativos según §4.2) y el índice único parcial verificado `(issuing_country, document_type, document_number) WHERE verification_status = 'verified'`.
- **`account_patients`:** añade dos columnas opcionales retrocompatibles:
  - `home_address` (`text`, `CHECK (home_address IS NULL OR btrim(home_address) <> '')`): domicilio habitual del paciente registrado por la cuenta.
  - `medical_record_number` (`text COLLATE "C"`, `CHECK (medical_record_number IS NULL OR medical_record_number ~ '^HC-[0-9]{6,}$')`): número de expediente clínico secuencial por cuenta (`HC-000001`), opcional en fichas legadas o altas offline pendientes de sync (se asigna automáticamente por el servidor al aceptar `RegisterPatient`, con backfill determinista ordenado por `(created_at, patient_id)` por `account_id` en la migración); índice único parcial `uq_account_patients_mrn` sobre `(account_id, medical_record_number) WHERE medical_record_number IS NOT NULL`.
  - **Regla LOPNNA `<18` años:** la completitud pediátrica legal exige un representante legal activo (`is_responsible_contact = true`) para todo menor de 18 años incluso cuando posea `school_id`, `birth_certificate` o `national_id` (desde los 9 años). La migración debe actualizar explícitamente la función trigger diferida **`nightingale.check_patient_completeness()`** (creada en `20261026_05_patient_completeness.py`) para que, cuando `minor = true` (`<18` años en la fecha local de la cuenta), `completion_status = 'complete'` exija siempre `responsible = true` incluso bajo `identification_basis = 'own_document'` y aunque el menor tenga `phone_code`/`phone`.
- **Nueva tabla `account_medical_record_sequences`:**
  - `account_id` (`uuid`, PK, FK a `accounts(id)`, `RESTRICT`).
  - `last_value` (`integer NOT NULL DEFAULT 0`, `CHECK (last_value >= 0)`).
  - `updated_at` (`timestamptz` finito NOT NULL DEFAULT `CURRENT_TIMESTAMP`).
  - Bloqueo `SELECT ... FOR UPDATE` dentro de `transaction(db)` para asignar valores monotónicos sin colisiones bajo concurrencia ni reutilización al desactivar fichas.

### 27.2 Perfil perinatal ampliado, antecedentes pediátricos, alergias y medicación declarada (`D49` parte 1)

- **`patient_clinical_profiles` y `patient_clinical_profile_histories`:** añaden 11 columnas opcionales retrocompatibles (todas nullable, nunca valores clínicos por defecto según `R17`):

| Columna | Tipo | Obligatoria | Regla (`CHECK`) | Significado |
|---|---|---|---|---|
| `delivery_mode` | `text` | No | `IN ('vaginal', 'cesarean', 'assisted', 'unknown')` | Vía de parto. |
| `apgar_1min` | `smallint` | No | `BETWEEN 0 AND 10` | Puntaje Apgar al minuto 1. |
| `apgar_5min` | `smallint` | No | `BETWEEN 0 AND 10` | Puntaje Apgar al minuto 5. |
| `birth_length_cm` | `numeric(5,2)` | No | `BETWEEN 20 AND 70` | Longitud al nacer (cm). |
| `birth_head_circumference_cm` | `numeric(5,2)` | No | `BETWEEN 15 AND 55` | Perímetro cefálico al nacer (cm). |
| `blood_type_rh` | `text` | No | `IN ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-', 'unknown')` | Grupo sanguíneo y factor Rh. |
| `prenatal_visits_count` | `smallint` | No | `BETWEEN 0 AND 40` | Número de controles prenatales. |
| `prenatal_complications_note` | `text` | No | `btrim(...) <> ''` | Complicaciones prenatales declaradas. |
| `perinatal_complications_note` | `text` | No | `btrim(...) <> ''` | Complicaciones perinatales/parto declaradas. |
| `nicu_stay_days` | `smallint` | No | `BETWEEN 0 AND 365` | Días de hospitalización en UCIN. |
| `neonatal_jaundice` | `boolean` | No | — | Antecedente de ictericia neonatal (sin default `false`). |

- **`patient_antecedents` y `patient_antecedent_histories`:** amplían `CHECK (category IN ('personal', 'family', 'other', 'perinatal', 'feeding_nutrition', 'social_biopsychosocial', 'gyneco_obstetric'))`. Solo `'family'` exige `related_person_description`.
- **`patient_allergy_intolerances` y `patient_allergy_intolerance_histories`:** añaden `reaction_severity` (`text`, `CHECK (reaction_severity IS NULL OR reaction_severity IN ('mild', 'moderate', 'severe', 'anaphylaxis', 'unknown'))`).
- **`declared_medications` y `declared_medication_histories`:** añaden `medication_category` (`text`, `CHECK (medication_category IS NULL OR medication_category IN ('prescription', 'otc', 'herbal_supplement', 'unknown'))`).

### 27.3 Consulta dual, informante legal, ICE/SOCRATES y bandera LOPNNA (`clinical_encounters`, `patient_notes` + `_histories` · `D49` / `D52`)

- **`clinical_encounters` y `clinical_encounter_histories`:** añaden:
  - `encounter_kind` (`text`, `CHECK (encounter_kind IS NULL OR encounter_kind IN ('general', 'well_child', 'morbidity'))`, estrictamente ortogonal a `is_adolescent_confidential`).
  - `informant_contact_id` (`uuid`, FK compuesta opcional `(account_id, informant_contact_id)` -> `contact_people(account_id, id)`, `RESTRICT`; índice parcial B-tree `ix_clinical_encounters_informant` sobre `(account_id, informant_contact_id) WHERE informant_contact_id IS NOT NULL`). Apunta intencionalmente a `contact_people(account_id, id)` (clave única compuesta existente en la misma cuenta, no a `patient_contact_relationships`) para permitir documentar a un familiar acompañante registrado en la práctica sin obligarlo a tener condición de representante legal; la UI prioriza contactos vinculados en `patient_contact_relationships`.
  - `ice_ideas`, `ice_concerns`, `ice_expectations`, `why_now_note`, `socrates_summary` (`text` opcional, `CHECK (... IS NULL OR btrim(...) <> '')`).
  - `is_adolescent_confidential` (`boolean NOT NULL DEFAULT false`; en `clinical_encounter_histories` se retira el `DEFAULT` tras el backfill con `DROP DEFAULT`).
- **`patient_notes` y `patient_note_histories`:** añaden `is_adolescent_confidential` (`boolean NOT NULL DEFAULT false`; en `patient_note_histories` se retira el `DEFAULT` tras el backfill con `DROP DEFAULT`).

### 27.4 Examen físico pediátrico tipado (`pediatric_physical_exams` y `pediatric_physical_exam_histories` · `D49` parte 2)

Par de tablas tipadas (estado actual + historia inmutable append-only, sin JSON libre) bajo propietario `clinical_records` y permiso clínico vigente `encounters` (`ck_ped_pe_*` `<= 63` caracteres):

- **`pediatric_physical_exams`:**
  - Ámbito: `id` (`uuid` PK UUIDv7), `account_id`, `patient_id` (FK compuesta a `account_patients`, `RESTRICT`), `encounter_id` (FK compuesta opcional a `clinical_encounters(account_id, id, patient_id)`, `RESTRICT`), `examined_at` (`timestamptz` finito NOT NULL), `captured_at_local` (`timestamptz` finito opcional).
  - Etapa etaria opcional: `age_stage` (`text`, `CHECK (age_stage IS NULL OR age_stage IN ('newborn_0_2m', 'infant_2_24m', 'preschool_2_5y', 'school_6_11y', 'adolescent_12_18y'))`).
  - Ocho sistemas tipados (todos `DEFAULT 'not_examined'` por `R17`, `CHECK (..._status IN ('not_examined', 'normal', 'abnormal'))`, y `CHECK (..._note IS NULL OR (..._status <> 'not_examined' AND btrim(..._note) <> ''))`):
    1. `general_appearance_status` / `general_appearance_note`
    2. `skin_status` / `skin_note`
    3. `head_ent_status` / `head_ent_note`
    4. `cardiopulmonary_status` / `cardiopulmonary_note`
    5. `abdomen_status` / `abdomen_note`
    6. `genitourinary_status` / `genitourinary_note`
    7. `musculoskeletal_status` / `musculoskeletal_note`
    8. `neurological_status` / `neurological_note`
  - Tres hallazgos pediátricos dirigidos (todos `text NOT NULL DEFAULT 'not_examined'`):
    - `anterior_fontanelle_status`: `CHECK (anterior_fontanelle_status IN ('not_examined', 'normotensive', 'bulging', 'sunken', 'closed'))`.
    - `ortolani_barlow_status`: `CHECK (ortolani_barlow_status IN ('not_examined', 'negative', 'positive_right', 'positive_left', 'positive_bilateral', 'not_applicable'))`.
    - `meningeal_signs_status`: `CHECK (meningeal_signs_status IN ('not_examined', 'absent', 'present'))`.
  - Cuatro reflejos arcaicos `0–2` meses (`reflex_rooting_status`, `reflex_sucking_status`, `reflex_moro_status`, `reflex_palmar_grasp_status`), todos `text NOT NULL DEFAULT 'not_examined'`, `CHECK (... IN ('not_examined', 'present_symmetric', 'asymmetric', 'absent', 'not_applicable'))`.
  - Notas generales: `summary_notes` (`text` opcional no vacío `CHECK (summary_notes IS NULL OR btrim(summary_notes) <> '')`).
  - Ciclo de vida y concurrencia: `record_status` (`'valid' | 'entered-in-error'`), `correction_reason` (`text` opcional no vacío), `created_by_user_id`, `updated_by_user_id` (FK a `account_memberships`), `created_at`, `updated_at` (`timestamptz` finitos, `updated_at >= created_at`), `version` (`integer NOT NULL DEFAULT 1`, `CHECK (version >= 1)`).
  - Claves e índices: `UNIQUE (account_id, id)` con FK diferida `(account_id, id, version)` a `pediatric_physical_exam_histories` y trigger diferido `check_pediatric_physical_exam()` que exige paridad de versión y columnas con la historia; índice único parcial `uq_ped_pe_active_encounter` sobre `(account_id, encounter_id) WHERE encounter_id IS NOT NULL AND record_status = 'valid'` (máx. 1 examen activo por atención); índice de lectura `ix_ped_pe_patient` sobre `(account_id, patient_id, record_status, examined_at DESC, id)`.
- **`pediatric_physical_exam_histories`:** replica la instantánea completa de los campos más `action` (`CHECK (action IN ('created', 'updated', 'invalidated'))`), `actor_user_id`, `operation_id` (FK diferida a `operation_receipts`) y `changed_at` (`timestamptz` finito NOT NULL); PK `(account_id, id, version)`; protegida con `guard_history` (`SELECT, INSERT` para `nightingale_runtime`).

### 27.5 Ampliación de neurodesarrollo y tamizajes (`D49` parte 2)

- **`pediatric_screenings` y `pediatric_screening_histories`:** amplían `CHECK (instrument_code IN (..., 'rop_screening', 'headsss'))` conservando intactos los 11 instrumentos vigentes.
- **`pediatric_development_assessments` y `pediatric_development_assessment_histories`:** añaden:
  - `milestones_achieved_codes` (`text[] NOT NULL DEFAULT ARRAY[]::text[]`) y `milestones_pending_codes` (`text[] NOT NULL DEFAULT ARRAY[]::text[]`): elementos no vacíos, sin duplicados y mutuamente disjuntos (`NOT (milestones_achieved_codes && milestones_pending_codes)`).
  - `executive_function_notes` (`text`, `CHECK (executive_function_notes IS NULL OR btrim(executive_function_notes) <> '')`).

### 27.6 Certificado vacunal privado `VAC` y `dose_basis_mode` (`clinical_documents` · `D50`)

- **`clinical_documents`:**
  - Amplía `CHECK (document_type IN ('prescription', 'diagnostic_order', 'parent_guidance', 'informed_consent', 'vaccination_certificate'))`.
  - Añade `schedule_profile` (`text`, `CHECK (schedule_profile IS NULL OR schedule_profile IN ('ve_pai_svpp', 'cdc_cdsi'))`), `guardian_snapshot_json` (`jsonb` opcional) y `vaccination_snapshot_json` (`jsonb` opcional, poblado inmutablemente en `EmitClinicalDocument` con dosis activas `valid`, `vaccination_summary` y snapshot del representante legal responsable cuando el paciente es menor).
  - `CHECK (document_type = 'vaccination_certificate' OR (schedule_profile IS NULL AND vaccination_snapshot_json IS NULL))` (`ck_cd_vac_cols_only`) y `CHECK (document_type <> 'vaccination_certificate' OR status = 'draft' OR vaccination_snapshot_json IS NOT NULL)` (`ck_cd_vac_snapshot_req`).
  - `patient_document_grants` rechaza en aplicación cualquier concesión sobre `document_type = 'vaccination_certificate'` (`409 VACCINATION_CERTIFICATE_HUB_FORBIDDEN`).
- **`clinical_document_artifacts`:** amplía `CHECK (copy_kind IN ('pharmacy', 'patient', 'diagnostic_order', 'parent_guidance', 'informed_consent', 'vaccination_certificate'))`.
- **`clinical_document_sequences`:** admite `document_type = 'vaccination_certificate'` para emitir numeración secuencial **`VAC-YYYY-000001`** por cuenta y año civil (`D29`).
- **`prescription_items`:** añade `dose_basis_mode` (`text NOT NULL DEFAULT 'per_day'`, `CHECK (dose_basis_mode IN ('per_day', 'per_dose'))`).

### 27.7 Mediciones complementarias y paquete LMS neonatal (`D51`)

- **`patient_measurements`, `patient_measurement_histories`, `analytic_measurement_points`, `care_plan_goals` y `care_plan_goal_histories`:** amplían el conjunto cerrado `kind` / `measurement_kind` (conservando las 9 mediciones existentes) con cuatro mediciones escalares (`value IS NOT NULL AND systolic_value IS NULL AND diastolic_value IS NULL`):

| `kind` | `unit` obligatorio | Rango numérico (`CHECK`) | Nota |
|---|---|---|---|
| `'mid_upper_arm_circumference'` | `'cm'` | `5.0` .. `60.0` | Perímetro braquial / CMB. |
| `'abdominal_circumference'` | `'cm'` | `15.0` .. `200.0` | Perímetro abdominal. |
| `'thoracic_circumference'` | `'cm'` | `15.0` .. `180.0` | Perímetro torácico. |
| `'anterior_fontanelle'` | `'cm'` | `0.0` .. `10.0` | Diámetro de fontanela anterior. |

- **Paquete LMS estático de prematuros (`analytics`):** archivo/manifiesto versionado de solo lectura con metadatos de fuente, licencia y huella **SHA-256** verificada en carga y pruebas para la referencia abierta **INTERGROWTH-21st Preterm** (`intergrowth21_preterm`), aprobada en `C01` (2026-12-21) en lugar de Fenton `CC BY-NC-ND`. Sin tablas mutables ni extrapolación fuera de rango (`R18`).

### 27.8 Medicina del Adolescente (`pediatric_adolescent_assessments` y `pediatric_adolescent_assessment_histories` · `D52`)

Par de tablas tipadas (estado actual + historia inmutable append-only, sin JSON libre) bajo propietario `clinical_records` y permiso clínico vigente `encounters` (`ck_ped_adol_*` `<= 63` caracteres):

- **`pediatric_adolescent_assessments`:**
  - Ámbito y confidencialidad: `id` (`uuid` PK UUIDv7), `account_id`, `patient_id` (FK compuesta a `account_patients`, `RESTRICT`), `encounter_id` (FK compuesta opcional a `clinical_encounters`, `RESTRICT`), `assessed_at` (`timestamptz` finito NOT NULL), `captured_at_local` (`timestamptz` finito opcional), `is_confidential` (`boolean NOT NULL DEFAULT true`).
  - Estadios de Tanner: `tanner_breast_genital` (`smallint`, `CHECK (tanner_breast_genital IS NULL OR tanner_breast_genital BETWEEN 1 AND 5)`), `tanner_pubic_hair` (`smallint`, `CHECK (tanner_pubic_hair IS NULL OR tanner_pubic_hair BETWEEN 1 AND 5)`), `tanner_testicular_volume_ml` (`smallint`, `CHECK (tanner_testicular_volume_ml IS NULL OR tanner_testicular_volume_ml BETWEEN 1 AND 30)`).
  - Hitos gineco-obstétricos: `thelarche_age_years` (`numeric(4,2)`, `CHECK (... BETWEEN 4.0 AND 20.0)`), `pubarche_age_years` (`numeric(4,2)`, `CHECK (... BETWEEN 4.0 AND 20.0)`), `menarche_age_years` (`numeric(4,2)`, `CHECK (... BETWEEN 7.0 AND 20.0)`), `last_menstrual_period_date` (`text`, fecha clínica parcial válida `ClinicalDate`), `menstrual_cycle_notes` (`text` opcional no vacío).
  - Resumen estructurado **HEADSSS** (7 columnas `text` opcionales no vacías `CHECK (... IS NULL OR btrim(...) <> '')`): `headsss_home`, `headsss_education`, `headsss_activities`, `headsss_drugs`, `headsss_sexuality`, `headsss_suicide_mood`, `headsss_safety`.
  - Notas generales: `summary_notes` (`text` opcional no vacío).
  - Ciclo de vida y concurrencia: `record_status`, `correction_reason`, `created_by_user_id`, `updated_by_user_id`, `created_at`, `updated_at`, `version` (`UNIQUE (account_id, id)` con FK diferida `(account_id, id, version)` a historia).
  - Índices de lectura y FK: `ix_ped_adol_patient` sobre `(account_id, patient_id, record_status, assessed_at DESC, id)` e índice parcial `ix_ped_adol_encounter` sobre `(account_id, encounter_id, patient_id) WHERE encounter_id IS NOT NULL`.
- **`pediatric_adolescent_assessment_histories`:** replica la instantánea completa más `action` (`'created' | 'updated' | 'invalidated'`), `actor_user_id`, `operation_id` y `changed_at`; PK `(account_id, id, version)`; protegida con `guard_history`.

### 27.9 `patient_clinical_timeline`, `change_log`, audiencias y proyecciones `sync`

- **`patient_clinical_timeline`:** añade `is_confidential boolean NOT NULL DEFAULT false` e índice parcial `ix_clinical_timeline_non_conf` sobre `(account_id, patient_id, record_status, sort_key, entry_type, entry_id) WHERE is_confidential = false`, propagado desde `clinical_encounters.is_adolescent_confidential`, `patient_notes.is_adolescent_confidential` y `pediatric_adolescent_assessments.is_confidential` (y proyecta `pediatric_physical_exam` y `pediatric_adolescent_assessment` bajo `source_section = 'encounters'`). `PatientClinicalTimelineDAO.page` debe filtrar obligatoriamente `is_confidential = false` cuando `not context.owner`.
- **Nuevas entidades proyectadas:**
  - `pediatric_physical_exam`: audiencia clínica `clinical_encounters` (`encounters`).
  - `pediatric_adolescent_assessment`: registrada en `projection_audiences()` como `("clinical_encounters", "owner")`; audiencia **`owner`** cuando `is_confidential = true` y `clinical_encounters` si `is_confidential = false`.
- **Registros confidenciales en entidades existentes y regla de `snapshot_cases.py`:** `projection_audiences()` amplía `clinical_encounter` a `("clinical_encounters", "owner")` y `patient_note` a `("clinical_notes", "owner")`. Como las 3 entidades admiten ahora **2 audiencias**, `snapshot_cases.py` debe pasar explícitamente la audiencia por ítem (`"owner"` si es confidencial; si no, `"clinical_encounters"` / `"clinical_notes"`) a `projection_allowed(...)` en lugar de `None` (de lo contrario `len(audiences) > 1` descartaría todas las filas de los snapshots) y excluir las filas confidenciales en snapshots de no-propietarios.
- **Transición `false -> true` de confidencialidad:** cuando `clinical_encounter`, `patient_note` o `pediatric_adolescent_assessment` pasa de no-confidencial a confidencial, el servidor emite en la misma secuencia un evento `remove` hacia la audiencia clínica de asistentes (`clinical_encounters` / `clinical_notes`) — suprimido en `download_cases.py` para `context.owner` para evitar un `remove` espurio — y un `upsert` hacia `owner`.
- **Estabilidad de permisos:** cero permisos clínicos nuevos ni audiencias adicionales en `change_log_audience_check`.

### 27.10 Endurecimiento de auditoría pediátrica (migración `20261223_02_pediatrics_audit_hardening.py` · `D54`–`D58`)

*(Nota: la revisión `20261223_01` corresponde a `20261223_01_billing_evidence_note.py`; esta migración se encadena linealmente con `down_revision = '20261223_01'`.)*

- **`account_patients`:** añade `CHECK (home_address IS NULL OR length(btrim(home_address)) <= 500)`.
- **`patient_clinical_timeline`:** amplía `patient_clinical_timeline_check1` y `patient_clinical_timeline_entry_type_check` (y backfill idempotente) para proyectar `'pediatric_development_assessment'` y `'pediatric_screening'` (`is_confidential = false`, `source_section = 'encounters'`).
- **`pediatric_development_assessments` y `_histories`:** añade `CHECK` anti-espacios en elementos de `milestones_achieved_codes` / `milestones_pending_codes`, trigger diferido `check_pediatric_development_assessment()` de paridad con la historia, y FKs compuestas diferidas a `clinical_encounters`, `account_memberships` y `operation_receipts`.
- **`pediatric_screenings` y `_histories` (`D57`):**
  - Amplía `CHECK (instrument_code IN (..., 'denver_ii', 'peds'))`.
  - Añade `self_harm_ideation_positive` (`boolean` nullable, solo permitido en `'phq9a'` / `'epds'`) y 5 columnas `smallint` opcionales (`0..60`, solo en `'asq3'`): `asq3_communication_score`, `asq3_gross_motor_score`, `asq3_fine_motor_score`, `asq3_problem_solving_score` y `asq3_personal_social_score`.
  - Añade checks `btrim`, `uuid_extract_version(id) = 7`, `isfinite()` y `updated_at >= created_at`, trigger diferido `check_pediatric_screening()` y FKs compuestas diferidas a `clinical_encounters`, `account_memberships` y `operation_receipts`.
- **`pediatric_adolescent_assessments` y `_histories`:** ajusta cota inferior de `thelarche_age_years` y `pubarche_age_years` a `1.0` años para permitir registro de pubertad precoz (`1–3` años).
- **Permisos PG:** `REVOKE ALL ... FROM PUBLIC` sobre las nuevas funciones de trigger diferido (`check_pediatric_development_assessment()` y `check_pediatric_screening()`), sin alterar privilegios de `nightingale_runtime` sobre tablas de historia (`SELECT, INSERT`).

## 28. Ola 3 de Medicina General: Cierre formal de atenciones (`D62`) y `clinical_encounter_addenda` (`20261227_03`)

- **`clinical_encounters` y `clinical_encounter_histories`:**
  - Añaden `clinical_lock_status text NOT NULL DEFAULT 'open'` (`CHECK IN ('open','closed')`; `DEFAULT` eliminado en la tabla histórica), `closed_at timestamptz` (`isfinite`), y `closed_by_user_id uuid` (FK compuesta `fk_encounters_closed_by` a `nightingale.account_memberships(account_id, user_id)` `ON DELETE RESTRICT` en la tabla actual).
  - Checks de coherencia: `ck_encounters_closure_fields` / `ck_ench_closure_fields` (`open` implica `closed_at` y `closed_by_user_id` nulos; `closed` exige ambos no nulos) y `ck_encounters_closed_bounds` (`closed_at BETWEEN created_at AND updated_at`) / `ck_ench_closed_bounds` (`closed_at <= changed_at`).
  - `ck_ench_action`: amplía el conjunto permitido a `('created','updated','closed','invalidated')`.
  - Trigger diferido `check_clinical_encounter()`: incluye paridad de `(clinical_lock_status, closed_at, closed_by_user_id)` con `max_history_version` separado y `REVOKE ALL ... FROM PUBLIC`.
- **`clinical_encounter_addenda` (append-only inmutable):**
  - Columnas: `id` (`uuid` PK UUIDv7), `account_id`, `patient_id`, `encounter_id`, `body` (`text NOT NULL`, `btrim(body) <> '' AND length(body) <= 4000`), `captured_at_local` (`timestamptz` finito opcional), `is_adolescent_confidential` (`boolean NOT NULL DEFAULT false`), `author_user_id` (`uuid`), `operation_id` (`uuid` UUIDv7), `created_at` (`timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP`), `version` (`integer NOT NULL DEFAULT 1 CHECK (version = 1)`).
  - Constraints e índices: `uq_enc_addenda_account_id`, FKs compuestas a `account_patients`, `clinical_encounters(account_id, id, patient_id)`, `account_memberships`, y FK diferida `fk_enc_addenda_receipt` a `operation_receipts`; índices `ix_enc_addenda_patient`, `ix_enc_addenda_encounter` e `ix_enc_addenda_receipt`.
  - Inmutabilidad: trigger `guard_history` (`BEFORE UPDATE OR DELETE`, `nightingale.guard_clinical_history()`) y privilegios mínimos `GRANT SELECT, INSERT` a `nightingale_runtime` (sin `UPDATE`/`DELETE`).
- **`patient_clinical_timeline`:** amplía `patient_clinical_timeline_check1` y `patient_clinical_timeline_entry_type_check` con `entry_type = 'clinical_encounter_addendum'` emparejado con `source_section = 'encounters'`.

## 29. Índices de rendimiento (`20261229_01`)

La migración reversible `migrations/versions/20261229_01_performance_indexes.py` (`down_revision = '20261227_03'`) añade **28 índices** (`CREATE INDEX IF NOT EXISTS`) en el esquema `nightingale`, sin alterar tablas, restricciones ni datos. La extensión `pg_trgm` (esquema `nightingale`) fue introducida previamente en `20261218_01` y no se elimina en `downgrade()`.

- **Búsqueda insensible a mayúsculas con `pg_trgm` (GIN, `nightingale.gin_trgm_ops`) — 9 índices:**
  - `account_patients`: `ix_account_patients_full_name_trgm` (`full_name`), `ix_account_patients_mrn_trgm` (`medical_record_number`).
  - `patient_identifiers`: `ix_patient_identifiers_doc_num_trgm` (`document_number`).
  - `contact_people`: `ix_contact_people_full_name_trgm` (`full_name`), `ix_contact_people_doc_num_trgm` (`document_number`).
  - `inventory_items`: `ix_inventory_items_name_trgm` (`name`), `ix_inventory_items_sku_trgm` (`sku`).
  - `inventory_locations`: `ix_inventory_locations_name_trgm` (`name`).
  - `inventory_suppliers`: `ix_inventory_suppliers_name_trgm` (`name`).
- **Facturación — 5 índices:**
  - `patient_charges`: `ix_patient_charges_issued` (`account_id, status, issued_at, id`), `ix_patient_charges_encounter` (`account_id, encounter_id WHERE encounter_id IS NOT NULL`), `ix_patient_charges_appointment` (`account_id, appointment_id WHERE appointment_id IS NOT NULL`).
  - `patient_payments`: `ix_patient_payments_status_created` (`account_id, status, created_at`), `ix_patient_payments_annulled` (`account_id, status, annulled_at WHERE annulled_at IS NOT NULL`).
  - *(Las columnas FK únicas de `payment_receipts(payment_id)`, `patient_payment_evidence(report_id)`, `billing_reviews(report_id)`, `subscription_reviews(report_id)` y `payment_report_evidence(report_id)` ya cuentan con índice B-tree por su restricción `UNIQUE`.)*
- **Índices parciales clínicos `(account_id, encounter_id) WHERE encounter_id IS NOT NULL` — 11 índices:**
  - `ix_care_plans_encounter`, `ix_specialty_records_encounter`, `ix_dental_findings_encounter`, `ix_dental_periodontal_charts_encounter`, `ix_dental_session_notes_encounter`, `ix_dental_lab_orders_encounter`, `ix_pd_prev_records_encounter`, `ix_clinical_documents_encounter`, `ix_pda_encounter`, `ix_ps_encounter`, `ix_enc_diag_encounter`.
- **Inventario e historial de pacientes — 3 índices:**
  - `ix_inv_batches_expiring` (`inventory_batches`: `account_id, expires_at, id WHERE qty_remaining > 0`).
  - `ix_inv_restock_order_items_order` (`inventory_restock_order_items`: `account_id, order_id, id`).
  - `ix_birth_changes_patient_version` (`patient_birth_date_changes`: `account_id, patient_id, patient_version, id`).

## 30. Créditos IA prepago (`ai_credits`, `20261230_02` · `D67`)

La migración reversible `migrations/versions/20261230_02_ai_credits.py` (`down_revision = '20261230_01'`) introduce el soporte transaccional del componente hexagonal `ai_credits` (proxy OpenRouter ZDR + ledger inmutable en micro-USD, `1 USD = 1_000_000 micro_usd`, sin cuotas por rol `AI-O07`):

- **`ai_credit_balances`:** PK `account_id` (FK `accounts.id`, `RESTRICT`). `balance_micro_usd` (saldo disponible no reservado, `>= 0`), `reserved_micro_usd` (reservas `pending`, `>= 0`), `total_credited_micro_usd` (`>= 0`), `total_billed_micro_usd` (total efectivamente cobrado al saldo, `billed - uncollected`, `>= 0`; distinto de `OperatorAiCreditsSummaryResponse.totalBilledMicroUsd`, que suma `ai_credit_ledger.billed_micro_usd` incluyendo `uncollected_micro_usd`), `version >= 1`, `created_at`/`updated_at` (`DEFAULT CURRENT_TIMESTAMP`, finitos, `updated_at >= created_at`). Check de invariante contable `ck_ai_credit_balances_invariant`: `total_billed_micro_usd <= total_credited_micro_usd AND (balance_micro_usd::numeric + reserved_micro_usd::numeric) = (total_credited_micro_usd::numeric - total_billed_micro_usd::numeric)`.
- **`ai_credit_topup_reports`:** PK `id` UUIDv7 (`uuid_extract_version(id) = 7`), FK `account_id`, `status` (`'pending' | 'approved' | 'rejected'`), `credit_usd` (`numeric(12,2) > 0`), `credit_micro_usd` (`= (credit_usd * 1000000)::bigint`), `payment_currency` (`'USD' | 'VES'`), `expected_amount` (`numeric(14,2) > 0`), snapshot BCV opcional (`bcv_rate_id`, `bcv_rate_ves`, `bcv_rate_date`, `bcv_rate_fetched_at`, `fx_spread_bps >= 0`, `effective_rate_ves`; `ck_ai_credit_topup_reports_fx_coherence` exige nulidad/1:1 en `USD` y `NOT NULL` en `VES` — la fórmula exacta `effective_rate_ves` y `expected_amount` se valida en capa de aplicación), campos declarados (`declared_paid_on` finito, `declared_amount > 0`, `declared_method` no vacío, `declared_reference_last4` 4 dígitos opcional, `declared_note` no vacío opcional, `submitted_by` FK `app_users.id`), revisión de operador (`review_operation_id` UUIDv7 único, `reviewed_by_operator_id`, `reviewed_at` finito, `verified_paid_on` finito, `verified_amount > 0`, `rejection_reason` no vacío con `ck_ai_credit_topup_reports_review_coherence`), `version >= 1`, `created_at`/`updated_at` finitos (`updated_at >= created_at`). Índices `ix_ai_credit_topup_reports_account (account_id, created_at DESC, id DESC)` e `ix_ai_credit_topup_reports_status (status, created_at, id)`. Trigger `guard_ai_credit_topup_reports_immutability` (`BEFORE UPDATE OR DELETE`, `REVOKE ALL FROM PUBLIC`, SQLSTATE `22023`) impide borrar filas, mutar reportes finalizados, alterar campos snapshot o retroceder `updated_at`.
- **`ai_credit_topup_evidences`:** PK `id` UUIDv7, `report_id` único (FK `ai_credit_topup_reports.id`), `storage_key` único, `content_type` (`image/jpeg | image/png | application/pdf`), `size_bytes` (`1..5242880`), `sha256` (`^[0-9a-f]{64}$`), `uploaded_by`, `created_at`.
- **`ai_credit_ledger`:** PK `id` UUIDv7, FK `account_id`, `entry_kind` (`'topup' | 'usage'`), `status` (`'pending' | 'settled' | 'released' | 'expired'`), `request_id` UUIDv7 único (usage), `topup_report_id` único (topup), `provider_preference` (`'openai' | 'google' | 'deepseek'`), `task_kind` (`'fast' | 'deep'`), `model_slug`, `openrouter_generation_id`, `prompt_tokens`/`completion_tokens`, `reserved_micro_usd`, `provider_cost_micro_usd`, `markup_bps`, `billed_micro_usd`, `margin_micro_usd`, `uncollected_micro_usd`, `credit_micro_usd`, `balance_after_micro_usd`, `actor_user_id`, `operator_id`, `expires_at`, `settled_at`. Checks: `billed_micro_usd = provider_cost_micro_usd + margin_micro_usd`, `margin_micro_usd >= 0`, `uncollected_micro_usd <= billed_micro_usd` y coherencia estricta por tipo/estado. Índices: `ix_ai_credit_ledger_account_created (account_id, created_at DESC, id DESC)`, parciales `ix_ai_credit_ledger_pending_expires`, `ix_ai_credit_ledger_all_pending_expires` y `ix_ai_credit_ledger_settled_usage`. **Nunca** almacena prompts, transcripciones, contexto de pacientes ni respuestas del modelo.
- **Inmutabilidad y privilegios:** trigger `guard_ai_credit_ledger_immutability` (`BEFORE UPDATE OR DELETE`, `REVOKE ALL FROM PUBLIC`, SQLSTATE `22023`) que impide borrar filas, modificar filas `settled`/`released`, retroceder `updated_at` o alterar metadatos de una reserva (permite `pending -> settled | released | expired` y recuperación tardía única `expired -> settled` cuando OpenRouter respondió tras expirar el TTL). Rol `nightingale_runtime`: `SELECT, INSERT, UPDATE` en `ai_credit_balances`, `ai_credit_topup_reports` y `ai_credit_ledger`; `SELECT, INSERT` en `ai_credit_topup_evidences`.
