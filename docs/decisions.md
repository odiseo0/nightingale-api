# Registro de decisiones

**Fecha:** 2026-10-21. Confirmada significa acordada en el encargo o fuente vigente; propuesta requiere revisión; pendiente no autoriza una elección por defecto. Ningún estado acredita implementación.

## Confirmadas

### D01 · Tres proyectos y API transaccional

**Contexto:** el escritorio puede modificarse y operar sin red. **Decisión:** conserva casos de uso Rust/SQLite y envía operaciones completas; API autoriza y acepta el estado compartido en PostgreSQL privado. Repositorios separados. **Actualización del 2026-11-14, D11:** Patient Hub contiene la interfaz web; Nightingale API tendrá todas sus funciones de servidor.

**Antecedente sustituido por D11:** D01 asignaba al Hub web, API, enlaces, reglas, solicitudes y almacenamiento propios, con llamadas entre su backend y API. Ese reparto ya no rige; se conserva aquí como historia.

**Sustituye:** propuestas históricas de sincronización SQL directa y de un solo proyecto cloud. **Consecuencia:** ni escritorio ni Hub reciben credenciales SQL; API debe validar aun si el cliente afirma haberlo hecho. No convierte el guardado local en dependiente de la red. Fuente: encargo y especificación §§1–5; ADR del escritorio del 2026-10-21 identificado en [fuentes](sources.md).

### D02 · Propiedad y aceptación

API posee contratos remotos, migraciones operativas, idempotencia, Change Log, historial/auditoría y trabajo persistente. Acepta cada operación en su límite atómico y responde tras commit; los contratos no exponen el esquema SQL. Fuente: especificación §§2–4 y 8. Consecuencia: los adaptadores del Hub y los workers no crean otra vía de escritura de citas.

### D03 · Apoyo posterior al commit

Recordatorios, entregas/webhooks, n8n y analítica son módulos/workers de API. Persisten intención duradera, ejecutan fuera de la transacción de sync y usan permisos propios. Analítica tiene PostgreSQL separado. n8n es una herramienta externa sin SQL operativo. Fuente: especificación §6.

### D04 · Organización y alcance

Python/FastAPI/PostgreSQL y arquitectura hexagonal práctica por componentes según `src/application.py`, `api/`, `core/`, `settings/`. Sin una clase o puerto obligatorio por acción. Primera versión y exclusiones: [README](../README.md). Fuente: encargo y especificación; Free-Win Orders solo aporta organización.

### D05 · Trabajo revisable

La entrega inicial T01 solo documentó. El usuario autorizó T03 después y, tras pedir la corrección de anotaciones, autorizó continuar con T04. Plan y checkpoints conservan la revisión antes del trabajo que habilitan. La especificación copiada a `docs/nightingale-api.md` es la fuente de alcance de este proyecto. Al cerrar T01 no se cambió la copia del escritorio.

**Ampliación del 2026-10-23:** el usuario añadió la documentación del escritorio aquí y autorizó resolver sus diferencias. Se alinean las copias locales con los acuerdos confirmados y se sustituye el cuerpo duplicado de la especificación API por una referencia. Su [índice](nightingale-desktop-docs/README.md) identifica origen y versiones. No se modifica el repositorio original del escritorio.

**Revisión del usuario del 2026-10-23:** aprueba C13 y los criterios P05/P06, con derecho a cambiarlos antes o durante su implementación. Se conservan sus identificadores para mantener las referencias. La aprobación no cierra los detalles restantes de O04/O05 ni habilita código. El usuario trasladará los documentos del escritorio a su repositorio: conservar sus rutas originales y evitar dependencias relativas hacia archivos exclusivos de API.

**Nuevo foco del 2026-10-23:** el usuario confirmó el traslado y pidió trabajar en el diseño de la base de datos. Se abre T24 para un diseño lógico documental inicial, sin crear tablas ni cambiar modelos Python. Se leen Plan Maestro, SRS y arquitectura desde su repositorio original; no se copian ni modifican sus rutas. T04 conserva su acuerdo parcial para retomarlo, sin trabajo paralelo ni cierre de seguridad por anticipación.

### D06 · Identidad externa y permisos vigentes

**Confirmada por el usuario el 2026-10-21:** proveedor externo OIDC para el personal; Nightingale API conserva permisos y dispositivos. Al aceptar una operación pendiente se aplican los permisos vigentes. Si falta permiso, se rechaza sin efecto y el escritorio conserva la intención para revisión. No se deduce autorización de la fecha local.

Proveedor, dispositivo y acceso del escritorio se concretan después en D09 y [diseño de acceso](access-design.md). D11 fija el alcance y el propietario de servidor del Hub; su acceso limitado a citas sigue pendiente de diseño. Las alternativas previas de sesiones quedan como antecedente. Ninguna decisión acredita implementación ni permite eludir permisos vigentes.

### D07 · Bases del modelo de datos

**Antecedente sustituido en parte por D08 el 2026-10-24.** La lista siguiente registra las respuestas iniciales; no se usa para imponer una sola cuenta por profesional ni documento propio obligatorio para todo paciente. El esquema vigente define las reglas aplicables.

**Confirmadas por el usuario el 2026-10-23**, al responder las preguntas del diseño:

- La primera versión impide solapamientos del tiempo del profesional, sin añadir consultorios o equipos como recursos de reserva.
- Un profesional tiene una sola cuenta profesional. Se conserva el alcance inicial de un profesional y sus asistentes por cuenta; no se habilitan cuentas de varios médicos.
- La duración se determina por servicio y permite ajuste al crear la cita. Límites, precisión, permisos y ajuste en reprogramaciones siguen pendientes.
- Para registrar una cita, el paciente debe tener nombre, teléfono y documento. Formato, tipos de documento y reglas de duplicados siguen pendientes; obligatoriedad no implica unicidad global.

Estos acuerdos concretaron parte de O04 para el diseño inicial. No definían el esquema físico ni el mecanismo SQL de integridad. El borrador lógico 0.1 queda retirado por instrucción del usuario; D08 fija la fuente vigente.

### D08 · Fuente única del modelo de datos

**Confirmada por el usuario el 2026-10-24:** usar [database-schema.md](database-schema.md) como única fuente para pensar el modelo y el esquema de base de datos. No volver a usar el borrador lógico anterior. Las decisiones de cuentas, profesionales, pacientes y servicios que el esquema revisa sustituyen las reglas anteriores incompatibles, incluidas las de D07. Se conserva D07 como antecedente.

El usuario aplaza la solución de correcciones de identidad global y permite avanzar en las partes independientes. Confirma que las correcciones administrativas pueden quedar en la historia de la cita y pide contemplar la hora de médico y paciente en telemedicina. Después acepta la revisión y las propuestas 2 y 3 al responder «Listo, todo bien»: conservar fecha y autor de verificación y usar minutos desde medianoche para horarios de Agenda. La revisión 0.9 del esquema las incorpora y registra su alcance en §8.10. C14 queda aceptado y T24 cierra la revisión documental. Seguridad y sincronización mantienen sus fuentes y checkpoints; no se inicia código ni migraciones.

### D09 · Primera etapa de API compartida para escritorio

**Confirmada el 2026-10-24:** el usuario eligió núcleo compartido, aviso inmediato, plan sucesor, Keycloak de desarrollo, consultas independientes, Docker Compose, operaciones tipadas con lecturas por recurso, solo API, roles fijos, alta controlada y ventana de 90 días. Sustituyó la propuesta de sesiones por un token sin vencimiento y aceptó límites de duración, margen de ausencia y criterio administrativo de menor. Después pidió «Por favor, implementa este plan».

La ejecución vive en [P-20261024-01-desktop-shared-api](../tasks/P-20261024-01-desktop-shared-api/plan.md); el plan anterior conserva evidencia y pasa a Superseded, sin dar por hechas sus tareas pendientes. T01–T03 documentan este bloque. C01 aún requiere revisión; la aprobación no habilita saltar checkpoints ni desplegar.

- Keycloak identifica al emitir un token opaco por usuario/dispositivo, sin vencimiento y revocable en API. No hay ciclo de sesiones/renovación API ni promesa de revocación automática por logout OIDC. La API guarda solo huella y comprueba acceso actual por petición. Esto sustituye las propuestas de sesiones limitadas de la especificación 0.2 para esta etapa.
- Alta de consulta controlada, propietario y asistentes con permisos fijos; invitación dirigida a identidad concreta, sin correo automático. La cuenta independiente mantiene un solo profesional; el esquema conserva capacidad relacional de clínicas y exclusión global por profesional sin exponer su gestión.
- Todas las escrituras de negocio van por operaciones tipadas, una transacción por operación y resultado propio. Pydantic del adaptador será fuente de OpenAPI/JSON Schema; las reglas de dominio no importan esos DTO. El [contrato v1](api-v1.md) contiene el diseño HTTP previo a código y [database-schema.md](database-schema.md) la única fuente del modelo físico ampliado.
- Cursor con contador transaccional por cuenta, grupos completos y snapshot coherente; retención mínima 90 días de cambios/resultados. Recibo mínimo conservado impide repetir efectos después del vencimiento. SSE avisa mediante LISTEN/NOTIFY entre procesos; páginas/journal siguen siendo la recuperación persistente. No confundir señal con aplicación de datos en Rust.
- Duración 1–1440 minutos, precisión de un minuto, ajustable al crear; reprogramar conserva duración efectiva e invalida confirmación. Ausencia manual desde inicio más margen de cuenta, inicialmente 15 minutos (0–1440). Menor sin documento: menos de 18 en fecha de cita y contacto responsable vigente; no prueba legal ni acceso al Hub.
- La etapa solo cambia API y usa datos ficticios. Hub, mensajes, espera, analítica, producción, corrección/fusión global y verificación de identidad/representación siguen fuera. No cierra O02/O05–O07/O11 ni los recorridos excluidos de O04.

Fuentes de organización: Plan Maestro 0.3, DAT 0.3 y SRS 0.5 con revisión del 2026-10-23, en el repositorio original del escritorio. La instrucción de esta etapa no modifica ese repositorio. Las reglas de rutas, modelos y pruebas del plan aprobado se traducen a documentos para revisar en C01; no son evidencia de implementación.

### P05 · Solicitud de reprogramación separada

**Estado:** criterio aprobado por el usuario el 2026-10-23; revisable antes o durante la implementación si el usuario lo cambia. Se conserva el ID de la propuesta. No implementado; O04 sigue abierto para los detalles restantes.

La solicitud forma parte del alcance futuro del Hub; D11 asigna su servidor a Nightingale API. Referencia una cita y su versión. Pedir un cambio no altera el estado, horario ni confirmación de la cita ni reserva otro horario. `reschedule_requested` no forma parte del estado de negocio de Citas; el escritorio muestra la solicitud como información separada. La reserva original sigue vigente hasta una operación autorizada que la cambie o cancele. Este criterio sustituye la propuesta de incluir la solicitud como estado de cita en DAT §11; no fija todavía el ciclo completo de la solicitud.

**Antecedente de diseño sustituido por D11:** la tabla y la conciliación entre almacenes siguientes describen la propuesta del 2026-10-23, cuando el Hub tenía backend propio. No fijan la propiedad actual ni obligan a crear dos servidores. Se conserva la separación entre pedir y aplicar el cambio; las formas y el ciclo siguen pendientes.

| Recorrido propuesto | Efecto en la solicitud / cita |
|---|---|
| Paciente pide cambio | Hub registra una solicitud pendiente; cita y confirmación permanecen |
| Personal rechaza o paciente retira | Hub registra motivo permitido y resultado; la cita permanece |
| Personal selecciona otro horario | Rust guarda intención local; la solicitud sigue pendiente de resultado remoto |
| API acepta la reprogramación | API cambia horario e invalida confirmación en una transacción; Hub resuelve la solicitud contra esa operación y versión aceptadas |
| API rechaza, encuentra conflicto o no se conoce el resultado | No resolver la solicitud como completada; conservar intención. Solo si el resultado es desconocido, consultar la misma operación antes de repetir. Un fallo no confirma el nuevo horario |
| Cita cambia por otra vía o termina | Hub revalida la versión y registra si la solicitud ya no aplica; no cambia la nueva cita usando una versión antigua |

Si falla el aviso al Hub después de la aceptación, conservar la conciliación pendiente y recuperar el mismo resultado; no ejecutar otra reprogramación para compensar. Rechazo y retirada concurrentes con una reprogramación necesitan un orden acordado y evidencia del resultado; no se promete atomicidad entre almacenes.

Antes de cerrar O04: definir identificadores y transiciones de solicitud, duplicados, orden entre retirada/rechazo/resolución, vencimiento si se necesita, y recuperación de avisos. La separación ya está aprobada; los recorridos de detalle de la tabla requieren cierre de diseño. No se eligen duraciones ni se crea un endpoint por este acuerdo.

Comprobaciones futuras del acuerdo: petición sobre cita confirmada conserva confirmación; rechazo/retirada conserva horario; conflicto de reserva no resuelve la solicitud; caída tras commit deja confirmación invalidada y conciliación recuperable; resolución antigua no sobrescribe una versión nueva. Son criterios, no pruebas ejecutadas.

### P06 · Ofertas con asignación por el personal

**Estado:** criterio aprobado por el usuario el 2026-10-23; revisable antes o durante la implementación si el usuario lo cambia. Se conserva el ID de la propuesta. No implementado; O05 sigue abierto para los detalles restantes. No habilita al paciente a crear o reservar citas desde el Hub.

Una oferta presenta un intervalo concreto y un vencimiento; no reserva ese intervalo. La respuesta del paciente expresa interés o rechazo. Solo el profesional o asistente autorizado pide a API asignar el horario, y API comprueba vigencia de oferta, permisos, disponibilidad y versiones con la reserva. La respuesta de interés no se muestra como cita confirmada.

Como recorrido mínimo propuesto, el personal recibe la respuesta por el canal de comunicación que se apruebe, verifica al paciente y registra el interés mediante una operación autorizada. No se añade ahora una acción pública al Hub ni se supone que WhatsApp tenga una respuesta automática implementada. Cualquier recorrido digital directo del paciente necesita su contrato de acceso y una decisión expresa de alcance.

| Situación propuesta | Resultado |
|---|---|
| Paciente responde con interés | Registrar interés verificable; informar que la asignación sigue pendiente del personal |
| Personal conectado pide asignación | API acepta una reserva válida o devuelve conflicto; oferta y resultado no permiten asignar dos veces el mismo horario |
| Escritorios apagados o personal sin conexión | Cloud puede enviar y conservar ofertas conforme a la política aprobada; no adjudica una cita por la sola respuesta. Una intención local no acredita recepción remota ni detiene el vencimiento |
| Oferta vencida, retirada o intervalo ocupado | No asignar por esa oferta; personal revisa otra alternativa. La siguiente oferta depende de la prioridad aún por acordar |
| Se pierde la respuesta del API al asignar | Consultar o reintentar la misma operación; no crear otra reserva para averiguar el resultado |

Antes de cerrar O05: fijar canal y prueba de respuesta, prioridad, compatibilidad, vencimiento, ofertas simultáneas, notificación al personal y tratamiento de respuestas tardías. La asignación por personal ya está aprobada; los recorridos de detalle de la tabla requieren cierre de diseño. No se fijan tiempos ni se amplía el Hub por deducción.

Comprobaciones futuras del acuerdo: dos personas interesadas no obtienen dos reservas incompatibles; interés sin personal no crea cita; oferta vencida o intervalo ocupado no se asigna; respuesta perdida recupera el resultado original; conocer una oferta no concede acceso a otra cuenta. Son criterios, no pruebas ejecutadas.

### D10 · Corrección de arquitectura y estilo

**Confirmada el 2026-10-26:** el usuario aprobó implementar T34–T45 dentro del plan vigente. Sustituye la distribución previa incompatible de D04/D09 y arquitectura, sin borrar su historia ni cambiar el modelo físico.

- Referencia de estilo: api/authorization. infrastructure solo endpoints/configuración; application casos de uso sin acceso directo a SQLAlchemy; repository modelos y DAOs derivados; domain esquemas, objetos de valor, tipos y errores.
- authorization posee identidad, credenciales y dispositivos globales; accounts cuenta, pertenencias, perfil profesional y autorizaciones por cuenta. Entre componentes, casos de uso y tipos de dominio, no repositorios ajenos.
- Todos los esquemas de datos heredan de la base del proyecto. JSON camelCase y Python snake_case; conservar nombres de protocolos externos y valores exactos de identidad/credenciales.
- Listas y páginas de snapshot usan page/shows, LIMIT/OFFSET e items/total. Eliminar cursores de página y su configuración. Conservar el avance incremental de sincronización y sus garantías, nunca sustituirlo por OFFSET.
- App de módulo, Depends(get_db), fábrica existente y Uvicorn directo; sin lifespan para base de datos. Soporte mínimo de transacción con la sesión recibida; DAOs coordinados con commit=False.
- Scripts pequeños en scripts/, empezando por create_practice.py, en lugar de CLI con subcomandos. No añadir funciones de negocio, dependencias, cambios físicos o despliegues en la corrección.

T34–T36 se detienen en C12; T37–T39 en C13; T40–T42 en C14; T43–T45 en C15. Solo la aceptación de C15 permite retomar T09 y T07. La aprobación no acepta esos checkpoints ni C03. T08 conserva la evidencia histórica y requiere nuevas pruebas tras el traslado.

### D11 · Interfaz del Hub y servidor en Nightingale API

**Confirmada por el usuario el 2026-11-14.** Motivo: reunir en Nightingale API todas las funciones de servidor del Hub. El encargo autoriza solo documentación; no acredita ni autoriza implementar estas funciones.

- Nightingale sigue como escritorio. Patient Hub tendrá repositorio propio para su interfaz web. Nightingale API tendrá todo el servidor que necesite el Hub. El Hub no tendrá backend/API ni almacén privado propios, ni acceso directo a PostgreSQL.
- La primera versión del Hub incluirá micrositios con plantillas definidas para médico independiente (profesional, servicios, ubicación y contacto) y clínica o centro médico (centro, catálogo de servicios, profesionales y ubicación). Sin editor libre ni gestión de pacientes en el Hub. Esto no habilita toda la gestión interna de clínicas, varias sedes o cambios generales del escritorio.
- La lectura del micrositio será pública, sin cuentas de paciente, inicio de sesión o permisos del personal. API ofrecerá endpoints públicos con información destinada a publicación. Las rutas internas actuales conservan su acceso; no se publicarán fichas de pacientes, listados de citas, notas internas ni otros datos privados.
- El paciente podrá consultar la información permitida de una cita existente, confirmar asistencia, cancelar según las reglas, solicitar reprogramación y consultar el resultado. API verificará accesos limitados a esa cita, acción e información necesaria, sin exigir credenciales del personal. Esa información privada no forma parte del micrositio público.
- El paciente no creará ni reservará citas, no explorará disponibilidad para elegir otro horario y no marcará ausencias. El personal conserva el registro de ausencias. Pedir reprogramación conserva estado, horario y confirmación y no reserva otro intervalo. El personal decide el cambio; API aplica la reprogramación con las reglas comunes, incluida la invalidación de confirmación.

**Sustituye:** el reparto anterior de D01 y de las fuentes históricas que asignaba servidor, API pública, almacenamiento, enlaces y solicitudes al Hub; la propuesta entre dos servidores de T04/O02 en access-design.md y contracts.md; y la propiedad/conciliación entre almacenes de los recorridos propuestos en P05. Conserva el criterio funcional de P05. D09 sigue delimitando la implementación actual para escritorio; su exclusión de Hub y clínicas no impide documentar este alcance futuro. P06 no añade reservas ni exploración de horarios por el paciente.

**Pendientes reales:** mecanismo y ciclo del enlace/acceso limitado, vigencia y revocación, proyecciones de publicación y de cita, rutas y formas HTTP, ciclo de solicitud y consulta de resultados. No se deducen cuentas de paciente, sesiones, tablas, campos o un segundo servidor. O02/O04 conservan estos detalles; ya no queda pendiente decidir qué proyecto posee el servidor. El [contrato actual](api-v1.md) no incluye endpoints de micrositio ni acciones del paciente.

**Fuentes y alcance:** encargo de revisión documental del 2026-11-14 y [especificación §5](nightingale-api.md#5-integración-con-patient-hub). [Plan documental](../tasks/P-20261114-01-patient-hub-docs/plan.md). La reunión de documentos en `patient-hub-docs/` con `Master-Plan.md` queda para otra sesión en el repositorio del escritorio; aquí no se crea ni se modifica ese repositorio.

### D12 · Registro clínico y seguimiento del paciente

**Alcance acordado por el usuario el 2026-11-15.** Tras el descubrimiento, el usuario solicita una especificación detallada como referencia principal de los planes de tres etapas. La fuente funcional es [patient-clinical-record.md](patient-clinical-record.md), con acuerdos A01–A15, propuestas de requisitos y pendientes identificados. La redacción completa espera revisión; no se atribuye aceptación de sus detalles nuevos.

El producto ampliará datos de referencia, registro habitual y funciones completas del profesional. El médico decide y el sistema registra. La información clínica mantiene ámbito cuenta/paciente; la cita conserva su función de compromiso. Se automatizan fecha/autor/unidad en la entrada habitual y se distinguen tomas nuevas y correcciones. Edad y última visita se calculan. Médico y asistente son los usuarios principales, con acceso configurable cuyo detalle debe diseñarse.

La tercera etapa incluye planes de cuidados, medicación declarada y prescripción diferenciadas, informes/resultados, funciones por especialidad y analítica histórica individual, con crecimiento pediátrico y comparación con referencias OMS. Toxicidad queda fuera. FHIR R5 aporta referencias conceptuales y de unidades; no se acuerda implementar todo el estándar.

**Efecto sobre acuerdos previos:** amplía el alcance futuro respecto de las exclusiones clínicas de D09 y de la especificación, sin cambiar aquella entrega, su contrato o sus checkpoints. D08 conserva database-schema.md como fuente física; D10 mantiene arquitectura y D11 los límites del Hub. El recorrido de motivo sin conocer servicio queda acordado; su traducción a la obligación actual de serviceId sigue pendiente, no se cambia la FK por deducción.

**Autorización y límites iniciales:** el encargo documental [P-20261115-01-clinical-spec](../tasks/P-20261115-01-clinical-spec/plan.md) no inició código, migraciones ni cambios en escritorio/Hub. C11 del núcleo y C01 documental del Hub conservan su revisión pendiente. Los Oxx de la especificación clínica tienen ámbito propio y no renumeran los pendientes históricos de este registro.

**Ejecución aprobada de etapa 1 el 2026-11-15:** el usuario aprobó [P-20261115-02-patient-clinical-data](../tasks/P-20261115-02-patient-clinical-data/plan.md) y autorizó T01 → T02 → T03, una tarea a la vez y sin delegación, hasta presentar C01. Aprueba las decisiones de producto de §1.1 del plan: sexo al nacer opcional; nacimiento completo opcional existente; edad calculada; texto libre para condiciones y sustancias; alergias, intolerancias y tipo desconocido; fechas clínicas históricas opcionales con precisión variable; permisos por asistente/sección con lectura/escritura inicial; descarga del estado actual e historial aparte; aislamiento por cuenta/paciente. El diseño físico y HTTP se incorpora a sus fuentes únicas para revisión C01. No se acepta C01, no se habilita T04 y no cambian los límites de C11 o de los encargos documentales anteriores.

### D13 · Registro clínico habitual de etapa 2

**Confirmada por el usuario el 2026-11-16** al aprobar [P-20261116-02-clinical-routine](../tasks/P-20261116-02-clinical-routine/plan.md) y autorizar T01–T03. Integra O02/O03/O06/O07/O08/O14/O15 de [patient-clinical-record.md](patient-clinical-record.md); no acepta C01 ni autoriza T04.

- Una atención registrada afirma que ocurrió, sin estados de planificación, firma o cierre. Puede existir sin cita; una cita admite varias atenciones. La anulación por error es terminal y no representa evolución clínica.
- Última visita es el `occurredAt` de la última atención válida de la cuenta/paciente. No depende de citas, notas, aceptación remota ni cierre.
- `serviceId` continúa obligatorio al reservar. Etapa 2 no cambia disponibilidad, duración o snapshots; una atención sin cita conserva el motivo en palabras del paciente.
- Atenciones/notas se editan con versión esperada. Nueva entrada, corrección y anulación se distinguen para mediciones, vacunas y antecedentes; el motivo de corrección es opcional.
- Las mediciones iniciales son peso, presión arterial, temperatura, saturación de oxígeno y frecuencia cardíaca. Talla, perímetro cefálico, frecuencia respiratoria, IMC y curvas quedan fuera.
- Los detalles de vacunas no conocidos son opcionales. Antecedentes narrativos `personal`, `family` u `other` no crean condiciones automáticamente.
- Las cinco nuevas clases de datos tienen permisos por sección; el historial filtra cada fuente antes de contar/paginar.
- La descarga incluye atenciones válidas, versión actual válida de notas/antecedentes, todas las tomas válidas y vacunas vigentes, sin versiones anteriores ni adjuntos.

D08 conserva la fuente física y D10 la arquitectura. El diseño detallado se revisa en C01. Las políticas de copias, restauración, datos reales y producción no quedan resueltas; Etapa 1 conserva sus aceptaciones y límites.

### D14 · Especificación separada de autorización RBAC/ABAC

**Alcance acordado por el usuario el 2026-11-17.** Antes de planificar el desarrollo de los nuevos componentes, cada uno tendrá una especificación propia y detallada. El usuario eligió comenzar por autorización y confirmó que quiere estandarizar de forma deliberada los permisos actuales mediante roles y atributos, en vez de mantenerlos solo como una consecuencia del desarrollo.

La fuente funcional aprobada es [authorization-rbac-abac.md](authorization-rbac-abac.md). Distingue comportamiento vigente, dirección acordada, propuestas de destino y pendientes. Conserva `owner`/`assistant`, la condición profesional como relación, los niveles clínicos por sección, la autoridad de API y la separación D10 entre `authorization` y `accounts`. No traslada permisos de negocio a Keycloak ni introduce un motor externo, roles nuevos, rutas, tablas o dependencias por esta decisión.

La suscripción y sus asientos son condiciones comerciales separadas del permiso personal. El futuro paciente, el operador de Nightingale y los servicios tampoco heredan roles del personal. Sus concesiones concretas pertenecen a las especificaciones correspondientes.

El usuario aprobó la especificación completa el 2026-11-17, incluidas sus propuestas de destino; los `AU-Oxx` permanecen abiertos para las decisiones que expresamente remiten a otros componentes. Esta entrega es documental y no forma un plan de desarrollo: no autoriza código o migraciones, no cambia C09 de Etapa 2 y no acredita implementación nueva. Las especificaciones de suscripciones, facturación y documentos se elaboran por separado.

### D15 · Especificación de suscripciones con verificación manual

**Alcance acordado por el usuario el 2026-11-17.** El siguiente componente especificado es `subscriptions`. La fuente funcional aprobada es [account-subscriptions.md](account-subscriptions.md), separada de autorización y de la futura facturación de pacientes.

El ámbito inicial es Venezuela. Los planes se expresan en USD y se calcula su equivalente a tasa BCV del día; no se utiliza Stripe ni otra plataforma de Billing. El cliente paga fuera del sistema y presenta una captura con los últimos cuatro dígitos de referencia o datos manuales. Un operador de Nightingale revisa y aprueba/rechaza: reportar no activa ni extiende por sí solo. Las periodicidades acordadas son 30 días o un año.

Los planes comerciales son médico independiente, consultorio pequeño y centro médico. Todos conceden las mismas capacidades sin límites comerciales salvo asientos; no se crea una matriz de entitlements por función. Plan, suscripción, pertenencia y dispositivo son conceptos distintos. El plan de centro médico no acredita gestión interna de clínicas ya implementada.

La especificación conserva historia de precios/tasas/periodos, separa datos declarados y verificados, exige aprobación idempotente, protege capturas como documentos privados y coordina asientos concurrentes. Precios, límites, regla anual, fecha exacta de tasa BCV, gracia, suspensión y demás `SU-Oxx` permanecen pendientes; no se inventan valores por esta decisión.

El usuario aprobó la especificación completa el 2026-11-17, incluidas sus propuestas de destino; los `SU-Oxx` permanecen abiertos para las decisiones expresamente pendientes. La entrega es documental: no autoriza código, migraciones, almacenamiento de archivos, operador, rutas o enforcement comercial y no acredita funciones implementadas.

### D16 · Especificación de facturación administrativa de pacientes

**Alcance acordado por el usuario el 2026-11-17.** El siguiente componente especificado es `billing`, con fuente funcional aprobada en [patient-billing.md](patient-billing.md). Registra precios de consultas, cargos, documentos y pagos aprobados, y entrega analítica financiera. No procesa ni mueve dinero, no integra una pasarela y no emite factura fiscal por esta decisión.

El paciente realiza el pago fuera del sistema y presenta un reporte con captura. La asistente autorizada revisa, anota datos verificados y aprueba o rechaza. Un reporte pendiente no reduce saldo ni cuenta como cobrado; una aprobación crea un efecto administrativo único. Datos declarados/verificados, evidencia, cargo, pago y comprobante son conceptos separados.

**Ampliación del acceso futuro del paciente:** D11 se amplía para que el enlace de una cita pueda autorizar también consultar un cargo relacionado, presentar el reporte, consultar su resultado y obtener un comprobante permitido. Sigue sin crear una cuenta general de paciente ni abrir rutas del personal o el micrositio público. El mecanismo, vigencia, revocación y proyecciones concretas permanecen pendientes en `BI-O09`; conocer identificadores no concede acceso.

Los permisos financieros son independientes de los clínicos y de las suscripciones. El componente conserva instantáneas de precios, moneda exacta, historia, idempotencia, concurrencia de saldo y almacenamiento privado. Monedas/BCV para pacientes, permisos iniciales, pagos parciales/excedentes, archivos y demás `BI-Oxx` no se fijan por esta decisión.

El usuario aprobó la especificación completa el 2026-11-17, incluidas sus propuestas de destino; los `BI-Oxx` permanecen abiertos para las decisiones expresamente pendientes. La entrega es documental: no autoriza código, migraciones, almacenamiento, rutas del Hub o analítica nueva y no acredita funciones implementadas.

### D17 · Especificación de récipes y órdenes de diagnóstico

**Alcance acordado por el usuario el 2026-11-17.** El siguiente componente especificado es `clinical_documents`, con fuente funcional aprobada en [clinical-documents.md](clinical-documents.md). Comprende récipes con copia para farmacia/paciente y órdenes de diagnóstico con motivo, exámenes e indicaciones, siguiendo el estilo de las imágenes aportadas.

El médico emite el documento y firma a mano después de imprimir. No se añade firma digital, certificado, envío a farmacias/laboratorios, recomendación clínica o seguimiento de cumplimiento. API conserva datos, instantáneas, historia, sustitución/anulación y PDF privado. Emitir no acredita consumo, dispensación, realización de exámenes o firma física.

El documento creado desde una cita queda vinculado automáticamente, sin copiar contenido a `appointment_histories` ni cambiar cita, atención o última visita. **D11/D16 se amplían** para que el enlace privado pueda autorizar lectura/descarga de documentos clínicos emitidos relacionados con la cita. No crea cuenta general de paciente, acceso a toda la historia ni publicación en el micrositio. Concesión, vigencia, revocación y herencia a sustitutos quedan en `CD-O10`.

El QR se propone para verificación mínima de número/fecha/estado, separado del enlace privado y sin paciente, medicamentos, diagnóstico o exámenes. La emisión exige profesional activo y permiso específico; ser propietario o asistente no basta. Numeración, datos mínimos, permisos iniciales, emisión online/offline, plantilla, requisitos jurídicos y demás `CD-Oxx` permanecen pendientes.

El usuario aprobó la especificación completa el 2026-11-17, incluidas sus propuestas de destino; los `CD-Oxx` permanecen abiertos para las decisiones expresamente pendientes. Con esta aprobación, las cuatro especificaciones nuevas son referencias funcionales aprobadas. La entrega es documental: no autoriza código, migraciones, PDF, almacenamiento, rutas del Hub o verificación pública y no acredita funciones implementadas.

### D18 · Planes separados para implementar los cuatro componentes

**Alcance acordado por el usuario el 2026-11-17.** El usuario pidió un plan de implementación dedicado a cada especificación aprobada, redactados en secuencia sin detenerse entre ellos para aprobar cada borrador. Se aplicó `planning-task-breakdown` y se conservó `docs-first-framework-code` para las futuras decisiones de bibliotecas/plataforma. No se delegó ni se implementó código.

Los planes son [P-20261117-01-authorization-policies](../tasks/P-20261117-01-authorization-policies/plan.md), [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md), [P-20261117-03-patient-billing](../tasks/P-20261117-03-patient-billing/plan.md) y [P-20261117-04-clinical-documents](../tasks/P-20261117-04-clinical-documents/plan.md). Contienen 103 tareas y 36 checkpoints en total, con propietarios, dependencias, datos/contratos/transacciones/consumidores, archivos previstos, comprobaciones y evidencia pendiente.

El orden de ejecución es autorización → suscripciones → facturación → documentos clínicos. Autorización requiere antes el cierre aceptado de C09 de Etapa 2; cada plan posterior depende del checkpoint final aceptado del anterior. Las decisiones `SU-Oxx`, `BI-Oxx` y `CD-Oxx` se resuelven en tareas iniciales antes del trabajo dependiente, sin valores supuestos. Almacenamiento, comprobantes y PDF exigen fuentes oficiales/versiones antes de elegir herramientas.

El usuario aprobó los cuatro planes el 2026-11-17. Quedan **Approved** y todas sus tareas Todo; ningún checkpoint está aceptado. La aprobación no habilita trabajo paralelo ni elimina las precondiciones y el orden de ejecución, y no cambia por sí sola el plan activo de Etapa 2. Solo el usuario acepta los checkpoints durante la ejecución.

### D19 · Plan del resto de Etapa 3 sin prescripción

**Alcance acordado por el usuario el 2026-11-17.** El usuario pidió dejar prescripción/récipes en su plan existente y planificar los demás bloques de Etapa 3, sin afectar el trabajo actual de Autorización. La nueva fuente de ejecución propuesta es [P-20261117-05-clinical-stage-3](../tasks/P-20261117-05-clinical-stage-3/plan.md), con [lista de tareas](../tasks/P-20261117-05-clinical-stage-3/todo.md).

El plan cubre medicación declarada, tratamiento/planes de cuidados, informes/resultados, plantillas/primera especialidad y analítica histórica individual con referencias OMS. Contiene 36 tareas y 12 checkpoints. No modifica ni sustituye P-20261117-04 y no ejecuta prescripción, emisión, PDF, QR o acceso del paciente a esos documentos.

La planificación usa las reglas de `planning-task-breakdown`; datasets, bibliotecas, almacenamiento y métodos OMS requieren fuentes oficiales/versiones según `docs-first-framework-code`. El usuario aprobó el plan el 2026-11-17: queda **Approved**, con todas las tareas Todo y ningún checkpoint aceptado. No se inicia mientras Autorización esté In progress y no se modifican sus tareas, archivos o estados. No hay trabajo paralelo ni cambios en Rust/Hub.

**Inicio anticipado autorizado el 2026-11-17.** El usuario decidió expresamente comenzar la ejecución de P-20261117-05 ese mismo día, sin esperar el cierre Completed de Autorización (P-20261117-01), que sigue In progress. Esta autorización sustituye solo la precondición de espera de este plan: no modifica el plan de Autorización ni interrumpe su trabajo, no habilita ediciones paralelas sobre sus archivos y no acepta ningún checkpoint de Etapa 3 por adelantado. Las tareas de Etapa 3 que consuman el resultado final de Autorización esperan su cierre; el resto avanza por fases con revisión de checkpoints por el usuario.

**Decisiones de producto cerradas para Etapa 3 el 2026-11-17 (T02/T03):** la primera especialidad es odontología con odontograma; los indicadores OMS iniciales son peso/edad, talla o longitud/edad, peso/talla o longitud e IMC/edad (patrones 2006 y referencia 2007); los permisos de los nuevos bloques reusan las secciones `none/read/read_write` por pertenencia de Etapas 1/2; los adjuntos privados usan almacenamiento de objetos S3 con adaptador mínimo sin instalar dependencias. El detalle figura en [§4.3.1 de la especificación clínica](patient-clinical-record.md) y cierra O09–O13 para el alcance de este plan.

### D20 · Vademecum venezolano global de solo lectura

**Confirmada por el usuario el 2026-11-22** al aprobar [P-20261122-01-vademecum-read-api](../tasks/P-20261122-01-vademecum-read-api/plan.md). La decisión fija alcance y arquitectura; no declara implementación, revisión profesional, integración con el escritorio ni despliegue.

- La fuente autoritativa de importación es [vademecum_venezuela_2026-11-03.json](../vademecum/vademecum_venezuela_2026-11-03.json), con monografías conformes a [monograph.schema.json](../vademecum/monograph.schema.json). Comprende los productos vigentes y las monografías de esa fuente, incluidos productos sin vínculo y monografías sin productos. Las copias individuales de apoyo y `data.js` no son fuentes de importación.
- `src/api/vademecum` será un componente global dentro de la aplicación FastAPI existente, con domain/application/repository/infrastructure y persistencia PostgreSQL. No será otra aplicación ni parte de la medicación declarada por pacientes. Las rutas llevan `account_id` para reutilizar el contexto de acceso, sin duplicar el catálogo por cuenta.
- Solo el propietario profesional y los asistentes con usuario, pertenencia, cuenta y dispositivo activos pueden consultar el catálogo en línea. No se añade acceso público/paciente, permiso clínico nuevo, escrituras HTTP, flujo de revisión, sincronización ni almacenamiento offline.
- Las lecturas incluyen productos vigentes, monografías completas, búsqueda acotada por nombre, alias, registro, ingrediente e identificador canónico y ATC. Excluyen productos históricos, dataset suplementario, administración cruda de la fuente y búsqueda en todo el texto clínico.
- El contenido pendiente se publica con aviso visible, estado de revisión, fuentes, procedencia, corte del registro, huella de fuente y calidad del vínculo/resolución. Las referencias extranjeras no se presentan como registros venezolanos.
- Cada importación administrativa valida todo el archivo y crea un release por huella SHA-256; guarda su contenido y lo activa en una sola transacción. Solo un release está activo, repetir la huella no cambia datos y los releases anteriores se conservan. La identidad administrativa es separada y el rol runtime recibe solo SELECT sobre las tablas del componente.

### D21 · Planes, precios y asientos de suscripciones (T01)

**Decidido por el usuario el 2026-11-26** durante la ejecución de T01 de [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md). Cierra `SU-O02`, `SU-O05` y `SU-O08` de [account-subscriptions.md](account-subscriptions.md); no autoriza por sí solo código, migraciones ni contratos.

- **Precios USD (`SU-O05`):** médico independiente USD 18 por 30 días y USD 100 por año; consultorio pequeño USD 24 y USD 240; centro médico USD 75 y USD 500. Son los precios iniciales del catálogo; un cambio posterior crea una versión nueva del plan conforme a §7.3.
- **Cómputo de asientos (`SU-O02`):** se confirma la regla de §8.1. Cuenta cada pertenencia humana activa y única por cuenta, incluido el propietario; un usuario con varias relaciones profesionales en la misma cuenta consume un solo asiento. Invitaciones pendientes, pertenencias inactivas, dispositivos, pacientes/contactos y el operador de Nightingale no consumen asiento.
- **Límites numéricos (`SU-O02`):** independiente 2 asientos, consultorio pequeño 5, centro médico 20.
- **Exceso de asientos (`SU-O08`):** se confirma §8.4. Una reducción de plan o corrección que deje a la cuenta por encima del límite no desactiva personas automáticamente; conserva acceso e historia, impide nuevas incorporaciones y reactivaciones hasta volver al límite y señala la situación al propietario.

### D22 · Tasa BCV, monedas y periodos de suscripciones (T02)

**Decidido por el usuario el 2026-11-26** durante la ejecución de T02 de [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md). Cierra `SU-O03`, `SU-O04` y `SU-O06` de [account-subscriptions.md](account-subscriptions.md); no autoriza por sí solo código, migraciones ni integración BCV automática.

- **Fecha de la tasa (`SU-O03`):** se aplica la tasa BCV de la fecha del pago declarada y verificada por el operador. Si ese día no hay publicación, se usa la tasa publicada más reciente anterior. Si la fecha del pago no es verificable, el operador no aprueba con una tasa elegida por el cliente y registra su decisión conforme a la política administrativa.
- **Monedas de pago admitidas (`SU-O03`):** VES y USD. La aprobación conserva importe y moneda efectivamente verificados junto a la tasa, fecha y fuente aplicadas.
- **Periodicidad anual (`SU-O04`):** un año es el año civil en `America/Caracas`: el periodo termina en la misma fecha civil del año siguiente. Un inicio el 29 de febrero termina el 28 de febrero del año siguiente.
- **Inicio de periodos (`SU-O06`):** se confirma la propuesta de §11. El periodo inicial comienza en el instante de aprobación del operador. La renovación anticipada comienza en el `endsAt` del último periodo aprobado, sin perder días. La renovación tardía comienza en el instante de aprobación del servidor, sin retroactividad por fechas declaradas salvo corrección administrativa justificada.

### D23 · Operador de Nightingale: identidad, ciclo de vida y canal (T03)

**Decidido por el usuario el 2026-11-26** durante la ejecución de T03 de [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md). Cierra `SU-O01` y `SU-O12` de [account-subscriptions.md](account-subscriptions.md); no autoriza por sí solo código, migraciones ni contratos.

- **Autenticación (`SU-O01`):** el operador se autentica en Keycloak con una identidad separada del personal de cuentas. API lo reconoce como operador de plataforma y emite una credencial opaca sin vencimiento, revocable en API, siguiendo el patrón vigente de dispositivos. No recibe pertenencia, rol de cuenta ni acceso clínico. La revocación en API es la que retira el acceso; logout o desactivación en Keycloak no revocan por sí solos una credencial ya emitida.
- **Ciclo de vida (`SU-O01`):** el alta, la recuperación y la revocación de operadores son un componente de la propia API, gestionable por el usuario, no solo un script. Un operador con la acción separada de gestión de operadores puede dar de alta, revocar y recuperar a otros operadores. La recuperación revoca la credencial anterior y emite una nueva; no se recuperan secretos guardados. El alta del primer operador usa el flujo administrativo de despliegue.
- **Canal (`SU-O12`):** rutas de operador dentro de la misma aplicación FastAPI, protegidas por acciones de plataforma separadas del RBAC de cuentas. No se deduce un módulo del Hub ni una interfaz nueva en esta etapa.

### D24 · Gracia, evidencias y excepciones de pago en suscripciones (T04)

**Decidido por el usuario el 2026-11-26** durante la ejecución de T04 de [P-20261117-02-account-subscriptions](../tasks/P-20261117-02-account-subscriptions/plan.md). Cierra `SU-O07` y `SU-O09`–`SU-O11` de [account-subscriptions.md](account-subscriptions.md); no autoriza por sí solo código, migraciones ni almacenamiento.

- **Gracia y suspensión (`SU-O07`):** 7 días de gracia con servicio normal tras el fin del periodo. Después, suspensión: se bloquean las escrituras operativas, se conserva la lectura/exportación de datos y permanecen siempre disponibles la renovación y la consulta del estado comercial. Offline: el servidor comunica el fin de gracia en la proyección; el reloj local no extiende vigencia ni concede días. Nada de esto borra datos ni revoca identidades.
- **Capturas (`SU-O09`):** formatos admitidos JPG, PNG y PDF; máximo 5 MB por archivo; una captura por reporte. La evidencia y los reportes se conservan mientras la cuenta exista; no se borran al rechazar ni al vencer la suscripción. La eliminación solo ocurre por un proceso administrativo trazado. Copias de seguridad y restauración siguen la política general de operación antes de datos reales.
- **Pagos atípicos (`SU-O10`):** solo se aprueba como periodo completo un reporte cuyo importe verificado cubre el importe debido. Pagos parciales o excedentes no se aprueban: el operador los rechaza con motivo y el cliente presenta un reporte corregido. Varios periodos requieren un reporte por periodo. Las coincidencias de referencia parcial generan advertencia al operador, nunca rechazo ni borrado automático.
- **Cambio de plan (`SU-O11`):** sin prorrateo. El nuevo plan y su precio aplican al siguiente periodo aprobado; el tiempo pagado del plan anterior se conserva completo. Un plan inferior exige cumplir el límite de asientos o la política de exceso de D21.

### D25 · Monedas, precios y vínculos de cargos de pacientes (T01)

**Decidido por el usuario el 2026-11-27** durante la ejecución de T01 de [P-20261117-03-patient-billing](../tasks/P-20261117-03-patient-billing/plan.md). Cierra `BI-O01`–`BI-O03` de [patient-billing.md](patient-billing.md); no autoriza por sí solo código, migraciones ni contratos.

- **Monedas (`BI-O01`):** precios de catálogo y cargos de pacientes admiten USD y VES. Cada precio/cargo declara una sola moneda ISO 4217; nunca se suman ni restan monedas distintas ni se revaloriza historia.
- **Conversión USD/VES (`BI-O01`):** se admiten cargos USD pagados en VES. La conversión es explícita y previa a aplicar el pago, con la tasa BCV de la fecha del pago declarada y verificada por quien revisa (misma regla de fecha/fuente de D22, con configuración e historia propias de facturación). El pago conserva importe USD, tasa, fecha/fuente, equivalente VES y redondeo; nada se revaloriza después.
  - *Actualización 2026-12-26 (sincronización BCV automática):* la plataforma sincroniza automáticamente la tasa oficial del BCV (con carga histórica inicial y respaldo) en la tabla global unificada `bcv_exchange_rates` (`registered_by` nullable), compartida entre suscripciones y facturación de pacientes (conservando compatibilidad con filas históricas/manuales de `billing_exchange_rates`).
- **Precisión y redondeo (`BI-O01`):** importes con decimal exacto (nunca punto flotante binario), dos decimales; el redondeo de la conversión VES es half-up a dos decimales y queda registrado junto a la tasa. Nulo significa «sin precio definido»; cero es un precio válido (servicio gratuito) y no equivale a nulo.
- **Precio base/oferta (`BI-O02`):** se confirma la resolución base/oferta: el precio de la oferta de la cuenta sustituye al precio base del profesional cuando existe. El paciente puede ver una estimación no vinculante antes de que exista cargo; la estimación no crea obligación ni reserva precio. El cargo emitido copia descripción, importe, moneda, tasa y origen en instantánea; cambios posteriores del catálogo no alteran cargos.
- **Vínculos y ajustes (`BI-O03`):** se permiten cargos sin cita/atención (cargo libre) y ajustes manuales del importe, ambos solo con el permiso financiero correspondiente y registrados en la historia del cargo. Nunca hay cargo automático por crear, completar o cancelar citas o atenciones.

### D26 · Reportes de pago, parciales/excedentes y pagos directos (T02)

**Decidido por el usuario el 2026-11-27** durante la ejecución de T02 de [P-20261117-03-patient-billing](../tasks/P-20261117-03-patient-billing/plan.md). Cierra `BI-O04`, `BI-O06` y `BI-O07` de [patient-billing.md](patient-billing.md); no autoriza por sí solo código, migraciones ni contratos.

- **Datos del reporte (`BI-O04`):** obligatorios: cargo, fecha del pago, importe y moneda, método declarado y captura válida. La referencia es opcional y siempre parcial (por ejemplo, últimos dígitos); la nota breve es opcional. Nunca se solicitan números bancarios completos.
- **Parciales y excedentes (`BI-O06`):** se admiten varios pagos aprobados sobre un cargo mientras la suma de pagos vigentes no supere el total. Un pago que excede el saldo no se aprueba: la asistente lo rechaza con motivo y el paciente presenta un reporte corregido. Un pago se aplica a un solo cargo; no genera crédito ni se aplica a otros cargos automáticamente. Dos aprobaciones simultáneas no pueden exceder el total (coordinación de saldo en PostgreSQL).
- **Pagos directos (`BI-O07`):** se incluye el origen `staff_entry` para efectivo u otros pagos recibidos por la consulta, con permiso propio y evidencia propia; nunca se simula un reporte del paciente. Comparte las mismas reglas de moneda, saldo y efecto único, y su origen queda distinguible en lecturas y analítica.

### D27 · Permisos financieros iniciales y correcciones (T03)

**Decidido por el usuario el 2026-11-27** durante la ejecución de T03 de [P-20261117-03-patient-billing](../tasks/P-20261117-03-patient-billing/plan.md). Cierra `BI-O05` y `BI-O08` de [patient-billing.md](patient-billing.md); no autoriza por sí solo código, migraciones ni contratos.

- **Valores iniciales (`BI-O05`):** asistentes nuevos y existentes no reciben ninguna acción financiera por defecto; el propietario concede cada acción explícitamente. El propietario conserva acceso financiero completo en su cuenta. Ningún permiso clínico concede acciones financieras ni viceversa.
- **Granularidad (`BI-O05`):** el catálogo agrupa la autorización financiera de pacientes en tres acciones: `billing_read` (consultar cargos/saldos, reportes/evidencias en lectura y analítica autorizada), `billing_charges` (crear/editar borradores, emitir y cancelar cargos, ajustes manuales de D25) y `billing_review` (revisar reportes, aprobar/rechazar, registrar `staff_entry` y anular pagos/corregir). Modificar precios sigue con el permiso propio de catálogo/oferta. Estas acciones sustituyen la tabla granular de §15.1.
- **Corrección con pagos (`BI-O08`):** un cargo con pagos vigentes no puede cancelarse; primero se anulan los pagos con la acción de corrección, motivo, actor e instante, conservando reporte, evidencia, comprobante e historia. Anular un pago lo excluye del saldo vigente y no afirma devolución de fondos; no existe reembolso real ni constancia de devolución en esta etapa. Los comprobantes emitidos conservan su instantánea y muestran el estado posterior.

### D28 · Concesión del paciente, offline, archivos y primer panel (T04)

**Decidido por el usuario el 2026-11-27** durante la ejecución de T04 de [P-20261117-03-patient-billing](../tasks/P-20261117-03-patient-billing/plan.md). Cierra `BI-O09`–`BI-O12` de [patient-billing.md](patient-billing.md); no autoriza por sí solo código, migraciones ni contratos.

- **Concesión (`BI-O09`):** la concesión del enlace vive mientras la cita esté activa y hasta 30 días después de la atención o el cierre de la cita; el personal puede revocarla en cualquier momento. Cancelar la cita revoca la concesión (un reporte ya presentado conserva su historia y su revisión); reprogramar la cita la mantiene. El secreto del enlace se almacena con huella, nunca en claro, y conocer el UUID no concede nada.
- **Offline (`BI-O10`):** solo los borradores de cargo pueden prepararse offline, como operaciones tipadas que API revalida al sincronizar (precio, objeto, permiso y versión vigentes; un rechazo conserva la intención local). Reportes del paciente, carga/descarga de evidencia, aprobación/rechazo, anulaciones, pagos directos `staff_entry` y cambios de permisos son online. La copia local nunca prueba saldo ni permiso vigente.
- **Archivos (`BI-O11`):** misma política de capturas de D24: JPG, PNG y PDF; máximo 5 MB por archivo; una captura por reporte. Los comprobantes son PDF generado por API. Capturas, comprobantes y reportes se conservan mientras la cuenta exista; no se borran al rechazar, vencer o cancelar. La eliminación solo ocurre por un proceso administrativo trazado. Copias de seguridad y restauración siguen la política general de operación antes de datos reales.
- **Primer panel (`BI-O12`):** los siete indicadores de §19.1 (total cargado, total cobrado, saldo pendiente, pendiente de revisión, pagos parciales, cargos pagados, anulaciones). Fechas: cargado y saldo por fecha de emisión del cargo; cobrado por fecha de aprobación, declarada así en el contrato. Totales siempre separados por moneda, sin revalorizar VES histórico; pendientes no cuentan como cobrado y anulados no suman al vigente.

### D29 · Documentos clínicos: diferidos, permisos, numeración, contenido y offline (T01–T03)

**Decidido por el usuario el 2026-12-06** durante la ejecución de T01–T03 de [P-20261117-04-clinical-documents](../tasks/P-20261117-04-clinical-documents/plan.md). Cierra `CD-O03`–`CD-O07` y registra el diferimiento explícito de `CD-O01`, `CD-O02` y `CD-O12`.

- **Diferidos fuera de esta etapa (`CD-O01`, `CD-O02`, `CD-O12`):** la revisión jurídica venezolana (`CD-O01`), los campos profesionales extendidos MPPS/colegiatura/especialidad y la matriz normativa mínima (`CD-O02`), y la regla multi-profesional para emitir sobre la atención de otro profesional (`CD-O12`) quedan explícitamente fuera de esta etapa para reabrirse antes de uso real o soporte de clínicas con múltiples profesionales. Esta etapa usa únicamente los campos ya existentes de cuenta (`display_name`, dirección), profesional (`public_name` + vínculo profesional activo) y paciente (`full_name` + documento/nacimiento/sexo opcionales si existen, mostrados como *"No registrado"* si faltan).
- **Permisos de asistentes (`CD-O03`):** siguen el patrón de `D27`: valor inicial `'none'` en `account_memberships` para `clinical_documents_read_access` y `clinical_documents_draft_access` (`'none'|'granted'`). Los asistentes con permiso pueden leer o preparar/editar borradores; **nunca** emiten, sustituyen ni anulan. El propietario profesional activo conserva las acciones de emisión, sustitución y anulación.
- **Numeración (`CD-O04`):** por cuenta, tipo y año civil en zona de cuenta (`REC-YYYY-000001` para `prescription`, `ORD-YYYY-000001` para `diagnostic_order`), secuencia monotónica en PostgreSQL con `SELECT ... FOR UPDATE`, sin reutilizar números al anular o sustituir; huecos admisibles solo por rollback transaccional.
- **Contenido del récipe (`CD-O05`):** al menos un medicamento con `medicationName` (obligatorio) y `dosageInstructions` (obligatorio para copia paciente), más opcionales `strength`, `dosageForm`, `route`, `frequency`, `duration`, `quantity`, `itemNotes` y `generalInstructions` a nivel de documento. Copia farmacia muestra medicamentos/concentración/forma/cantidad; copia paciente añade posología completa e indicaciones generales.
- **Contenido de orden de diagnóstico (`CD-O06`):** `clinicalReason` obligatorio, al menos un examen con `examName` (texto libre obligatorio) y `itemNotes` opcional, más `generalInstructions` opcional.
- **Online vs offline (`CD-O07`):** borradores offline permitidos como operaciones tipadas revalidadas al sincronizar; emisión, sustitución y anulación exclusivamente online (`T25` fijará y probará el rechazo offline).

### D30 · Documentos clínicos: plantillas, QR, enlace del paciente y retención (T04)

**Decidido por el usuario el 2026-12-06** durante la ejecución de T04 de [P-20261117-04-clinical-documents](../tasks/P-20261117-04-clinical-documents/plan.md). Cierra `CD-O08`–`CD-O11`.

- **Plantillas/PDF (`CD-O08`):** Carta (`Letter`, 612×792 pt) vertical, paginación automática sin truncar, encabezado + número + fecha + QR + bloque de firma/sello manuscrito en blanco en cada copia.
- **QR público (`CD-O09`):** token opaco aleatorio cuya huella SHA-256 se guarda en PostgreSQL (nunca UUID enumerable); la consulta pública devuelve solo identidad mínima (`documentNumber`, `documentType`, `status`, `issuedDate`, nombre de cuenta y nombre público del profesional), cero datos del paciente ni medicamentos/exámenes.
- **Enlace del paciente (`CD-O10`):** misma política de concesión de `D28` (activo mientras la cita esté vigente y hasta 30 días tras atención/cierre, o 30 días si es independiente; revocable manualmente; si un documento se sustituye, la concesión hereda visibilidad del sustituto y muestra estado `superseded` en el original).
- **Almacenamiento y retención (`CD-O11`):** almacenamiento privado de objetos (mismo patrón S3/local de adjuntos y comprobantes), conservado mientras exista la cuenta y nunca borrado al anular o sustituir.

### D31 · Activación y composición modular de especialidades por cuenta (Fase 1, T01)

**Decidido por el usuario el 2026-12-11** en `C01` de [P-20261211-01-specialty-core-foundation](../tasks/P-20261211-01-specialty-core-foundation/plan.md). Cierra `SC-O01` de [specialty-clinical-domains.md](specialty-clinical-domains.md).

- **Catálogo modular por cuenta:** `accounts` incorpora `enabled_specialty_modules` (`text[] NOT NULL DEFAULT ARRAY[]::text[]`) con conjunto cerrado de módulos base (`'pediatrics'`, `'dentistry'`) y sub-módulos (`'neonatology'`, `'adolescent_medicine'`, `'orthodontics'`, `'endodontics'`, `'pediatric_dentistry'`), sin elementos duplicados y con coherencia de dependencia (`'neonatology'` y `'adolescent_medicine'` exigen `'pediatrics'`; `'orthodontics'` y `'endodontics'` exigen `'dentistry'`; `'pediatric_dentistry'` puede activarse sola o compuesta).
- **Gobierno y sincronización:** solo el propietario modifica los módulos activos mediante `UpdateAccountSpecialtyModules` con `expectedVersion`, proyectado en `AccountResponse`, snapshot/delta y auditoría. Los asistentes leen la configuración activa (`403` si intentan modificarla).
- **Regla de no-destrucción:** desactivar un módulo oculta su captura activa en la interfaz del escritorio, pero **nunca** elimina registros ni bloquea la consulta histórica en solo lectura bajo los permisos clínicos vigentes.
- **Retrocompatibilidad:** las cuentas existentes inician con `ARRAY[]::text[]` sin perder ni ocultar registros previos de Etapas 1–3.

### D32 · Base antropométrica, perfil perinatal y datasets LMS oficiales OMS 2006/2007 (Fase 1, T01)

**Decidido por el usuario el 2026-12-11** en `C01` de [P-20261211-01-specialty-core-foundation](../tasks/P-20261211-01-specialty-core-foundation/plan.md). Cierra `SC-O06` de [specialty-clinical-domains.md](specialty-clinical-domains.md).

- **Ampliación de mediciones (`MeasurementKind`):** `clinical_records`, `analytics` y `care_plans` incorporan `'length'` (`cm`, `20..130`), `'height'` (`cm`, `45..250`), `'head_circumference'` (`cm`, `15..80`) y `'respiratory_rate'` (`/min`, `4..120`), conservando intactas las cinco mediciones previas (`weight`, `temperature`, `oxygen_saturation`, `heart_rate`, `blood_pressure`).
- **Metadatos perinatales:** `patient_clinical_profiles` y su historia añaden `gestational_age_weeks` (`22..44`), `gestational_age_days` (`0..6`, solo cuando hay semanas) y `birth_weight_g` (`200..7000`) opcionales mediante la acción dedicada `SetPatientPerinatalProfile`, manteniendo 100% compatible `SetPatientSexAtBirth`. La edad gestacional corregida aplica automáticamente a nacidos `<37` semanas hasta los `730` días (24 meses cronológicos).
- **Datasets LMS oficiales y paridad matemática:** reemplaza los fixtures mínimos de `references.py` por tablas LMS oficiales verificadas de **OMS 2006** (0–5 años en días `0–1826`) y **OMS 2007** (5–19 años) con manifiesto versionado (URL oficial, licencia y huella **SHA-256** verificada en carga/pruebas), cinco indicadores completos (incluyendo `head_circumference_for_age`), salto sistemático de `0.7 cm` (`length` $\leftrightarrow$ `height`), ajuste oficial OMS `SD23` para $|Z|>3$ y paridad $\le 0.0001$ contra `WHO anthro`.
- **Disponibilidad offline en escritorio (`SC-O06`):** API conserva la autoridad remota y el usuario confirmó el `2026-12-11` replicar el mismo paquete LMS verificado con SHA-256 en solo lectura dentro del binario de escritorio.

### D33 · Dosificación ponderal asistida editable y aislamiento estricto de Vademecum (Fase 2, T01 · cierra `SC-O02`)

**Decidido por el usuario el 2026-12-13** en `C01` de [P-20261213-01-pediatrics-module-api](../tasks/P-20261213-01-pediatrics-module-api/plan.md). Cierra `SC-O02` de [specialty-clinical-domains.md](specialty-clinical-domains.md).

- **Aislamiento de `vademecum`:** `vademecum` permanece estrictamente online-only, de solo lectura y sin importación ni acoplamiento con `clinical_documents`. Jamás auto-llena dosis ni fija posologías en récipes.
- **Metadatos ponderales opcionales en `PrescriptionItem`:** incorpora `weight_kg_basis`, `mg_per_kg_basis`, `schedule_kind` (`"fixed" | "conditional"`), `condition_text` y `bottles_count`, siempre confirmados explícitamente por el profesional antes de emitir; los récipes adultos/generales omiten estos campos con compatibilidad total.
- **Calculadora aritmética transparente (4 pasos):** la conversión (`mg/kg` $\rightarrow$ `ml`, redondeo práctico `0.5 ml`, techo máximo adulto, frascos totales y avisos por edad) opera como asistencia editable en el borrador, sin prescripción automática.

### D34 · Catálogo acotado de señales informativas pediátricas no bloqueantes (Fase 2, T01 · cierra `SC-O03`)

**Decidido por el usuario el 2026-12-13** en `C01` de [P-20261213-01-pediatrics-module-api](../tasks/P-20261213-01-pediatrics-module-api/plan.md). Cierra `SC-O03` de [specialty-clinical-domains.md](specialty-clinical-domains.md).

- **Carácter estrictamente informativo:** ninguna señal bloquea el guardado clínico ni emite diagnóstico médico automatizado; todas quedan subordinadas al criterio del profesional.
- **Catálogo cerrado de Fase 2:**
  1. **Antropometría y vitales (`2A`):** velocidad de crecimiento ($\text{g/día}$), pérdida fisiológica neonatal ($>10\%$ o sin recuperación al día 14), cruce de $\ge 2$ carriles principales de percentil (`P3, P10, P25, P50, P75, P90, P97` / OMS), rangos etarios de FC/FR y clasificación de PA pediátrica AAP 2017 ($\ge 3$ años cruzando Edad + Sexo + Percentil de Talla).
  2. **Inmunizaciones (`2B`):** reglas puras `CDC CDSi` (*catch-up* sin reinicio de esquema, edad mínima biológica, intervalo mínimo entre dosis, separación $\ge 28$ días entre vacunas vivas atenuadas no simultáneas y ventana de rotavirus $<15\text{ sem}$ / $\le 8\text{ meses}$).
  3. **Neurodesarrollo y tamizajes (`2C`):** bandera roja por pérdida o regresión de hitos previamente adquiridos y bandas de riesgo en tamizajes puntuados (`M-CHAT-R/F`, `ASQ-3`, `PHQ-9A`, `EPDS`).

### D35 · Entregables imprimibles para padres bajo `clinical_documents` (Fase 2, T01 · cierra `SC-O04`)

**Decidido por el usuario el 2026-12-13** en `C01` de [P-20261213-01-pediatrics-module-api](../tasks/P-20261213-01-pediatrics-module-api/plan.md). Cierra `SC-O04` de [specialty-clinical-domains.md](specialty-clinical-domains.md).

- **Alcance documental:** la hoja de signos de alarma (*safety netting*) y las guías anticipatorias preventivas se integran en `clinical_documents` mediante `document_type = 'parent_guidance'` y campos opcionales `safety_netting_notes` / `anticipatory_guidance_notes` en instantánea inmutable con PDF Carta privado autenticado y retención `D30`.
- **Exclusiones intactas:** cero exposición de contenido clínico en Hub público o WhatsApp; la copia de farmacia en `prescription` sigue omitiendo la posología del paciente (`D29`) y la copia del paciente separa visualmente medicamentos fijos (`fixed`) de condicionales (`conditional`).

### D36 · Esquemas tipados dedicados para neurodesarrollo y tamizajes bajo permiso `encounters` (Fase 2, T01 · cierra `SC-O05`)

**Decidido por el usuario el 2026-12-13** en `C01` de [P-20261213-01-pediatrics-module-api](../tasks/P-20261213-01-pediatrics-module-api/plan.md). Cierra `SC-O05` de [specialty-clinical-domains.md](specialty-clinical-domains.md).

- **Tablas tipadas propias:** el neurodesarrollo en 4 esferas (`pediatric_development_assessments`) y los tamizajes puntuados (`pediatric_screenings`) usan tablas e historias inmutables tipadas propias en `clinical_records`, sin JSON libre ni sobrecarga de `specialty_templates`.
- **Autorización bajo los 12 permisos publicados:** se autorizan y proyectan bajo el permiso clínico existente **`encounters`** (`none`/`read`/`read_write`), manteniendo exactamente los 12 permisos publicados en `api-v1.3`.

### D37 · Odontograma en 3 capas, inmutabilidad de capa preexistente y dentición mixta (Fase 3, T01 · `3A`)

**Decidido por el usuario el 2026-12-14** en `C01` de [P-20261213-02-dentistry-module-api](../tasks/P-20261213-02-dentistry-module-api/plan.md).

- **Tres capas temporales explícitas:** `dental_findings` y `dental_finding_histories` incorporan `layer` (`'preexisting' | 'active_finding' | 'performed_treatment'`, por defecto `'active_finding'` para retrocompatibilidad con registros previos).
- **Inmutabilidad médico-legal de `preexisting`:** tras su creación confirmada, los registros con `layer = 'preexisting'` rechazan `UpdateDentalFinding` y `ResolveDentalFinding` (`409 INVALID_STATE_TRANSITION`) en dominio, caso de uso y trigger SQL `BEFORE UPDATE`. Solo admiten anulación terminal `InvalidateDentalFinding` (`entered-in-error`) con `correctionReason` obligatorio y no vacío para corregir errores de registro inicial.
- **Catálogo ampliado (`3A`):** `Surface` añade `'radicular'` a las 8 existentes (`vestibular`, `palatina`, `lingual`, `mesial`, `distal`, `oclusal`, `incisal`, `cervical`). `FindingKind` añade `'amalgam'`, `'implant'`, `'root_remnant'`, `'fistula'`, `'mobility'`, `'periapical_lesion'`, `'leaking_restoration'`, `'sealant'`, `'endodontic_treatment'`. `TreatmentKind` añade `'endodontics'`, `'implant'`, `'prophylaxis'`, `'periodontal_therapy'`, `'prosthesis'`, `'sealant'`, `'orthodontics'`.
- **Dentición mixta simultánea:** conserva la validación FDI estricta (`11–48` con dígitos `1..8` y `51–85` con dígitos `1..5`; rechaza `56–89`, etc.) permitiendo coexistencia simultánea de piezas temporales y permanentes en el mismo paciente.
- **Unicidad activa por capa:** `uq_dental_findings_active` incluye `layer` y `COALESCE(surface, '')` para que hallazgos preexistentes, patologías activas y tratamientos realizados no colisionen entre capas sobre la misma pieza/superficie.

### D38 · Periodontograma de 6 puntos, evolución técnica dental y laboratorio dental tipados en `specialties` (Fase 3, T01 · `3B`/`3D` · cierra `SC-O05` para Odontología)

**Decidido por el usuario el 2026-12-14** en `C01` de [P-20261213-02-dentistry-module-api](../tasks/P-20261213-02-dentistry-module-api/plan.md). Cierra `SC-O05` de [specialty-clinical-domains.md](specialty-clinical-domains.md) para Odontología.

- **Esquemas tipados dedicados:** periodontograma de 6 puntos, evolución técnica por sesión dental y órdenes de laboratorio dental externo usan tablas propias, historias inmutables append-only, DAOs (`commit=False`) y modelos Pydantic estrictos (`extra="forbid"`) dentro del componente `specialties`, sin JSON libre ni sobrecarga de `specialty_templates`.
- **Autorización bajo los 12 permisos publicados:** se autorizan, auditan y proyectan en `sync` bajo el permiso clínico vigente **`specialty_templates`** (`none`/`read`/`read_write`, audiencia `clinical_specialty_templates`), conservando exactamente los 12 permisos publicados en `api-v1.3`.
- **Periodontograma de 6 puntos (`3B`):** 6 sitios por pieza (`MB`, `B`, `DB`, `ML`, `L`, `DL`), `probing_depth_mm` (`0..15`), `gingival_margin_mm` (`-10..15`, admitiendo negativos para sobrecrecimiento/margen coronal), cálculo determinista **`NIC = probing_depth_mm + gingival_margin_mm`**, sangrado al sondaje (`BOP` + `% BOP`), supuración, placa, movilidad (`0..3`), furca (`0..3`) y comparativa longitudinal pura entre sesiones.

### D39 · Plan de tratamiento dental en 5 fases biológicas, alternativas `Plan A/B/C` sin finanzas y provisionales en `care_plans` (Fase 3, T01 · `3C`)

**Decidido por el usuario el 2026-12-14** en `C01` de [P-20261213-02-dentistry-module-api](../tasks/P-20261213-02-dentistry-module-api/plan.md).

- **Extensión retrocompatible de `care_plans`:** `care_plans` y `care_plan_histories` añaden columnas opcionales `treatment_phase` (`'1_urgency' | '2_hygienic_periodontal' | '3_restorative_endodontic' | '4_rehabilitation_prosthetic_orthodontic' | '5_maintenance'`), `clinical_lifecycle_status` (`'proposed' | 'approved' | 'in_progress_provisional' | 'completed' | 'interrupted'`), `alternative_group_id` (`uuid`), `alternative_label` (`'plan_a' | 'plan_b' | 'plan_c'`), `is_selected_alternative` (`bool | null`) y `provisional_due_date` (`ClinicalDate | null`), manteniendo intacto `plan_status` (`active`/`suspended`/`closed`/`cancelled`) para planes no odontológicos.
- **Integridad de alternativas y provisionales:** unicidad parcial por `(account_id, patient_id, alternative_group_id, alternative_label)` y máximo una alternativa seleccionada (`is_selected_alternative = true`) por grupo en registros válidos. `is_provisional_overdue` se deriva en lectura comparando `provisional_due_date` contra la fecha civil local de la cuenta en el servidor.
- **Aislamiento financiero estricto (`D26` / `O13`):** `care_plans` jamás almacena precios, montos, monedas, presupuestos ni cobros (`extra="forbid"`, propiedad exclusiva de `billing`).

### D40 · Imagenología dental tipada, consentimientos informados `CON` privados y cruce sistémico dental no bloqueante (Fase 3, T01 · `3D` · cierra `SC-O03`/`SC-O04` para Odontología)

**Decidido por el usuario el 2026-12-14** en `C01` de [P-20261213-02-dentistry-module-api](../tasks/P-20261213-02-dentistry-module-api/plan.md). Cierra `SC-O03` y `SC-O04` de [specialty-clinical-domains.md](specialty-clinical-domains.md) para Odontología.

- **Imagenología dental tipada (`diagnostic_results`):** `diagnostic_reports` y `diagnostic_report_histories` incorporan `imaging_modality` (`'periapical' | 'bitewing' | 'panoramic' | 'cbct' | 'intraoral_photo' | 'extraoral_photo'`, solo cuando `report_kind = 'imaging'`) y `teeth_fdi` (`smallint[]` FDI válido sin duplicados), conservando adjuntos S3 privados (`report_attachments`) y permiso `diagnostic_reports`.
- **Consentimientos informados `CON` privados (`clinical_documents`):** amplía `document_type` y `copy_kind` con `'informed_consent'`, prefijo secuencial **`CON-YYYY-000001`** por cuenta y año civil (`D29`), y campos tipados opcionales (`procedure_name`, `teeth_fdi`, `specific_risks`, `alternatives_discussed`, obligatorios en `informed_consent`) con PDF Carta privado para firma manuscrita bajo `clinicalDocumentsRead`/`clinicalDocumentsDraft` (solo el propietario profesional emite, sustituye o anula). **Exclusión total del Hub público:** no admite concesiones `patient_document_grants` ni exposición en `/v1/patient/documents` o WhatsApp.
- **Cruce sistémico dental no bloqueante (`specialties`):** motor puro de lectura (`GET A/patients/{patient_id}/dental/systemic-crosscheck`) que evalúa alergias (penicilina, látex, anestésicos), medicación declarada (anticoagulantes, bifosfonatos), condiciones/antecedentes (embarazo, HTA, diabetes) y tope de ketorolaco (`3–5 días`). Emite señales informativas sin diagnóstico automático ni bloqueo del criterio profesional, e informa `missingReadSections` si el actor carece de permiso de lectura en alguna sección fuente.

### D41 · Composición Odontopediatría y tope ponderal AAPD de anestésicos locales (Fase 4, T01 · `4A`)

**Decidido por el usuario el 2026-12-15** para `C01` de [P-20261214-01-pediatric-dentistry-synergy-api](../tasks/P-20261214-01-pediatric-dentistry-synergy-api/plan.md).

- **Catálogo AAPD cerrado (5 fármacos / 6 formulaciones en cartuchos estándar de `1.8 ml`):**
  1. `lidocaine_2` — Lidocaína 2% (`20 mg/ml`, `36 mg/cartucho`): `4.4 mg/kg`, techo absoluto `300 mg`.
  2. `articaine_4` — Articaína 4% (`40 mg/ml`, `72 mg/cartucho`): `7.0 mg/kg`, techo absoluto `500 mg` (precaución etaria informativa en `< 4` años).
  3. `mepivacaine_2` — Mepivacaína 2% (`20 mg/ml`, `36 mg/cartucho`): `4.4 mg/kg`, techo absoluto `300 mg`.
  4. `mepivacaine_3` — Mepivacaína 3% (`30 mg/ml`, `54 mg/cartucho`): `4.4 mg/kg`, techo absoluto `300 mg`.
  5. `prilocaine_4` — Prilocaína 4% (`40 mg/ml`, `72 mg/cartucho`): `6.0 mg/kg`, techo absoluto `400 mg`.
  6. `bupivacaine_0_5` — Bupivacaína 0.5% (`5 mg/ml`, `9 mg/cartucho`): `1.3 mg/kg`, techo absoluto `90 mg` (precaución etaria informativa en `< 12` años).
- **Evaluador puro no bloqueante en `specialties` (`local_anesthetic_ceiling.py`):** solo lectura sobre el último peso válido en `clinical_records/measurements` cuando el actor tiene `measurements read`; admite `weightKgOverride` y `cartridgeVolumeMl` (`1.8` por defecto) sin persistir valores. Si falta el permiso `measurements`, registra `"measurements"` en `missingReadSections`; si no hay peso válido ni `weightKgOverride`, devuelve `weightSource = "missing"` con advertencias explícitas sin inventar peso ni bloquear la atención (`SC-O03`/`O11`).
- **Aislamiento de `vademecum`:** cero importación o acoplamiento con `vademecum` (`D33`).

### D42 · Protocolos preventivos odontopediátricos tipados en `specialties` (Fase 4, T01 · `4B`)

**Decidido por el usuario el 2026-12-15** para `C01` de [P-20261214-01-pediatric-dentistry-synergy-api](../tasks/P-20261214-01-pediatric-dentistry-synergy-api/plan.md).

- **Esquema tipado dedicado en `specialties`:** `pediatric_dental_preventive_records` y su historia inmutable `pediatric_dental_preventive_record_histories` usan DAO con `commit=False` y esquemas Pydantic con `extra="forbid"`, sin JSON libre ni sobrecarga de `specialty_templates` (`SC-O05`/`O13`).
- **Autorización y proyección bajo los 12 permisos publicados:** protegidos y proyectados en `sync` (`pediatric_dental_preventive_record`) bajo el permiso clínico **`specialty_templates`** (`none`/`read`/`read_write`, audiencia `clinical_specialty_templates`).
- **Activación modular y preservación histórica (`D31`):** captura activa habilitada para cuentas con `'pediatric_dentistry'` o la composición `'pediatrics'` + `'dentistry'`; al desactivar el módulo se conserva la lectura histórica bajo permisos vigentes.
- **Validación FDI y fronteras:** `sealant_teeth_fdi` y `erupting_teeth_fdi` aceptan dentición mixta válida (`11..48` dígito `1..8` y `51..85` dígito `1..5`, sin duplicados); `exfoliating_teeth_fdi` se restringe a dentición temporal (`51..85` dígito `1..5`). Aislamiento estricto frente a `billing`, búsqueda administrativa y Patient Hub público.

### D43 · Sinergia no invasiva Agenda ↔ Clínica en solo lectura (Fase 4, T01 · `4C`)

**Decidido por el usuario el 2026-12-15** para `C01` de [P-20261214-01-pediatric-dentistry-synergy-api](../tasks/P-20261214-01-pediatric-dentistry-synergy-api/plan.md).

- **Cero tablas nuevas y cero reservas automáticas:** ambos flujos operan como evaluadores de lectura bajo demanda sin crear tablas, citas ni filas de intención automática hasta que un miembro autorizado confirme manualmente en Agenda.
- **Clínica → Agenda (`listPatientClinicalFollowUpSuggestions`):** agrega señales de seguimiento desde fuentes permitidas (controles pediátricos, próximas dosis vacunales, órdenes de laboratorio dental con fecha prometida, provisionales de `care_plans` vencidos/por vencer y refuerzos preventivos de flúor) respetando permisos por sección (`missingReadSections`) y emitiendo únicamente etiquetas administrativas neutras cerradas (`neutralBookingLabel`), sin filtrar diagnósticos, vacunas o notas clínicas hacia `appointment_histories`, recordatorios o Patient Hub público (`A02`/`O02`/`O03`).
- **Agenda → Clínica (`getAppointmentClinicalContext`):** devuelve contexto de apertura de la cita (`serviceId`, `serviceName`, `enabledSpecialtyModules`, `recommendedModule`, `isPediatricPatient`) para sugerir la pestaña inicial del módulo activo sin ocultar el resto del historial clínico permitido ni copiar contenido clínico a `appointment_histories` o Hub.

### D44 · Módulo de Inventario de Consultorio (`inventory` · Fase 1, T01 · cierra `IN-O01`–`IN-O08`)

**Confirmada por el usuario el 2026-12-16 en `C01`** dentro de [P-20261216-01-practice-inventory-api](../tasks/P-20261216-01-practice-inventory-api/plan.md) (habilita Fase 2 `T04`–`T07`).

- **Permisos administrativos independientes (`IN-O01`):** tres acciones en `account_memberships` (`inventory_read_access`, `inventory_use_access`, `inventory_manage_access`, valores `'none' | 'granted'`, por defecto `'none'` para asistentes; el propietario conserva acceso completo; mismo patrón de `BillingPermissions` en `D27`, sin herencia clínica ni financiera).
- **Cantidades enteras no negativas (`IN-O02`):** `current_qty`, `min_stock`, `par_level`, `qty_remaining`, `requested_qty` y `received_qty` son enteros `>= 0` (y `qty_delta` entero distinto de cero para movimientos cuantitativos), apoyados en `counting_unit` (`unit | box | pack | bottle | roll | set | kit | tray`) y `pack_size_note` opcional.
- **Conflicto offline de existencia insuficiente (`IN-O03`):** cualquier consumo que dejase stock negativo se rechaza con `409 CONFLICT` (`INSUFFICIENT_STOCK`) sin saldo negativo silencioso; el escritorio conserva la intención en «Por revisar» para conciliación explícita.
- **Asignación FEFO en salida rápida (`IN-O04`):** para `expirable_consumable`, si `batchId` se omite en `RecordInventoryUsage`, el servidor descuenta en orden **FEFO** (`expires_at ASC, id ASC`) únicamente de lotes con `status = 'active'`, `qty_remaining > 0` y `expires_at >= fecha_civil_local_cuenta` (excluyendo vencidos y cuarentena); si se especifica `batchId`, valida y descuenta de ese lote concreto.
- **Ventanas de alerta de vencimiento (`IN-O05`):** bandas deterministas calculadas en lectura respecto a la fecha civil local de la cuenta en el servidor: `expired` (`< 0` días), `expiring_30d` (`0..30` días), `expiring_60d` (`31..60` días), `expiring_90d` (`61..90` días) y `valid` (`> 90` días).
- **Ciclo y mantenimiento de instrumental reutilizable (`IN-O06`):** `reusable_instrument` usa `instrument_status` cerrado (`operational | in_sterilization | maintenance | damaged | retired`), más `maintenance_notes` (`text` opcional no vacío) y `next_maintenance_date` (`date` finito opcional).
- **Formato de orden de reposición (`IN-O07`):** texto estructurado listo para copiar a **WhatsApp** + vista imprimible directa en escritorio (sin motor PDF adicional en API en v1), respaldado por `inventory_restock_orders` (`draft | sent | received | cancelled`) persistido en API.
- **Plantillas iniciales por especialidad (`IN-O08`):** catálogo estático de solo lectura en `src/api/inventory/domain/templates.py` con tres perfiles curados (`general`, `pediatrics`, `dentistry`), aplicables de forma opcional e idempotente mediante `template_item_code` único por cuenta sin sobrescribir artículos o existencias previas.

### D45 · Reemplazo de Keycloak por Authentik y login nativo vía Flow Executor API (2026-12-18)

**Propuesta para revisión en `C01` (alcance confirmado por el usuario el 2026-12-18)** dentro de [P-20261218-01-authentik-native-login-api](../tasks/P-20261218-01-authentik-native-login-api/plan.md). Actualiza [D06](#d06--identidad-externa-y-permisos-vigentes), [D09](#d09--primera-etapa-de-api-compartida-para-escritorio) y [D23](#d23--operador-de-nightingale-identidad-ciclo-de-vida-y-canal-t03).

- **Proveedor externo Authentik:** Keycloak se sustituye por **Authentik** como proveedor externo de identidad en desarrollo y operación, manteniendo `app_users`, `devices`, `device_tokens` y `platform_operators` enlazados por la pareja canónica `(oidc_issuer, oidc_subject)` sin migración de esquema SQL ni enlace automático por correo electrónico.
- **Compatibilidad OIDC `RS256` y `POST /v1/auth/device-tokens`:** se conserva `POST /v1/auth/device-tokens` adaptado a access tokens JWT `RS256` emitidos por Authentik (retirando la exigencia exclusiva de Keycloak `claims["typ"] == "Bearer"` y exigiendo clave asimétrica RSA `RS256` + `sub_mode: hashed_user_id` para paridad exacta entre el `uid` de `/api/v3/core/users/me/` y el claim `sub`).
- **Login nativo sin navegador externo ni persistencia de contraseñas:** el escritorio envía credenciales a `POST /v1/auth/login` (`identifier`, `password` marcado `repr=False`, `deviceName`, `clientVersion`, `localSchemaVersion`). `nightingale-api` ejecuta el **Authentik Flow Executor API** (`/api/v3/flows/executor/<flow-slug>/`) por red privada antes de abrir `transaction(db)` (`ak-stage-identification` → `ak-stage-password`), consulta `/api/v3/core/users/me/` con la sesión efímera y la descarta de inmediato. Las contraseñas jamás se persisten en PostgreSQL, `Cache` ni registros.
- **MFA TOTP en dos pasos:** cuando Authentik solicita `ak-stage-authenticator-validate`, la API almacena únicamente las cookies/estado efímeros del flujo, `flow_slug`, `target_kind: "device" | "operator"` y metadatos del dispositivo en `Cache` (`ttl_seconds=300`) bajo un `challengeId` opaco de un solo uso y responde `202` (`NativeLoginMfaRequired`). `POST /v1/auth/login/mfa` (`{ challengeId, code }`) valida `target_kind == "device"`, completa la etapa en Authentik, elimina el reto del cache y emite el token opaco `ngt_...`.
- **Respuesta `201` y códigos de error alineados con `src/api/errors.py`:** al autenticar con éxito, la API emite `Device` + `DeviceToken` opaco (`ngt_...`, sin vencimiento y revocable en PostgreSQL) + `ControlAudit(action="IssueDeviceToken")` en una sola `transaction(db)` y responde `201` con `NativeLoginAuthenticated` (`status: "authenticated"`, `oidcIssuer`, `oidcSubject`, `displayName`, `credential: DeviceTokenIssued`). Credenciales inválidas, usuario inexistente, usuario deshabilitado en Authentik o reto MFA inválido/expirado devuelven `401` uniforme (`AUTHENTICATION_REQUIRED`); usuario inactivo en `app_users` devuelve `403` (`PERMISSION_DENIED`); entrada inválida devuelve `422` (`VALIDATION_ERROR`); e indisponibilidad de Authentik devuelve `503` (`DEPENDENCY_UNAVAILABLE`).
- **Operadores de suscripciones (`D23`):** se conserva `POST /v1/operator/credentials` (JWT `RS256` de Authentik) y se añaden `POST /v1/operator/login` y `POST /v1/operator/login/mfa` sobre el mismo adaptador Flow Executor con `target_kind="operator"`, manteniendo aislamiento estricto frente a personal, cuentas y rutas clínicas.

### D46 · Comunicaciones transaccionales vía Kapso (WhatsApp central) y SMTP/Mailpit, prescindiendo de n8n (2026-12-18)

**Setup base en código aprobado el 2026-12-30** dentro de [P-20261218-02-communications-kapso-mailpit-api](../tasks/P-20261218-02-communications-kapso-mailpit-api/plan.md) y su especificación [docs/communications.md](communications.md). Actualiza [D03](#d03--apoyo-posterior-al-commit) y resuelve parcialmente `O06`/`O07`, manteniendo vigentes `D09`, `D11`, `D24`, `D28`, `D30`, `D35`, `D40`, `D43`, `D44` y `D45`. El tramo aprobado implementó únicamente settings (`KAPSO_*`, `SMTP_*`), `read_raw_body`, `kapso.py` y `mailer.py` (imagen de referencia Mailpit `axllent/mailpit:v1.35.1`); la infraestructura (`T02`) queda para provisión manual en Compose/Terraform y `CM-O01`–`CM-O06` (`T01`, `T03`, `T06`–`T20`) siguen pendientes.

- **Retiro de `n8n` en v1 (`CM-D01`):** `nightingale-api` asume directamente el outbox persistente (`communication_jobs`), el planificador, el worker asíncrono en Python, los reintentos y el receptor de webhooks dentro del componente hexagonal `src/api/communications/`, prescindiendo de `n8n` como orquestador externo en v1. Toda llamada externa sigue ocurriendo fuera de `transaction(db)` (`D03`).
- **WhatsApp vía Kapso con número central (`CM-D02`):** se adopta **Kapso** (Meta Business Partner, API REST `v24.0`, autenticación `X-API-Key`, verificación HMAC-SHA256 `X-Webhook-Signature` sobre bytes crudos) operando inicialmente con un **número central de Nightingale** que identifica cada consulta vía `Account.display_name`, reservando `provider_phone_number_id` opcional por cuenta para multi-tenant futuro.
- **Correo self-hosted vía Mailpit en dev/CI y adaptador SMTP estándar (`CM-D03`, `CM-D04`):** `compose.yaml` incorporará `axllent/mailpit` para capturar e inspeccionar correos tanto de **Authentik** (`D45`, `AUTHENTIK_EMAIL__*`) como de `nightingale-api` en desarrollo, staging y pruebas automáticas. La API usará un adaptador SMTP estándar (`src/core/services/mailer.py`, biblioteca estándar Python vía `asyncio.to_thread`, sin dependencias adicionales), dejando documentado que Mailpit no es un MTA productivo externo (sin DKIM/SPF/DMARC ni gestión de reputación) y que en producción el mismo adaptador apuntará sin cambios de código a un MTA self-hosted (Stalwart, Postal, Postfix) o relay SMTP cuando exista dominio productivo.
- **Alcance integral y aislamiento clínico (`CM-D05`–`CM-D10`):** cubre recordatorios automáticos + respuestas interactivas de citas (`appointments`/`P05`), entrega explícita de enlaces `PatientBillingGrant` y `PatientDocumentGrant` (con exclusión estricta de `informed_consent` `CON` y `parent_guidance` según `D35`/`D40`), envío directo de `InventoryRestockOrder` a `InventorySupplier` (`D44`, preservando la copia manual offline), notificaciones de `subscriptions` (`D15`/`D24`), `AccountInvitation` (`D09`) y seguridad `DeviceToken` (`D45`), seguimientos neutros `D43` (`neutralBookingLabel`), campo `email` opcional y normalizado en `account_patients`/`contact_people` (jamás llave de identidad), permisos `communications_read`/`communications_manage` en `account_memberships`, estado `outcome_unknown` obligatorio ante timeouts con conciliación contra Kapso, y gancho extensible para `waitlist` (`P06`). Los seis pendientes operativos `CM-O01`–`CM-O06` se cierran en `T01`/`C01`.

### D47 · Almacenamiento privado de objetos con Garage self-hosted en lugar de Amazon S3 (2026-12-18)

**Setup base en código y decisiones `ST-O01`, `ST-O02`, `ST-O04` aprobados el 2026-12-30** dentro de [P-20261218-03-garage-object-storage-api](../tasks/P-20261218-03-garage-object-storage-api/plan.md) y su especificación [docs/object-storage.md](object-storage.md). Sustituye a Amazon S3 como proveedor de objetos en [D19](#d19--plan-del-resto-de-etapa-3-sin-prescripción), [D24](#d24--gracia-evidencias-y-excepciones-de-pago-en-suscripciones-t04), [D28](#d28--concesión-del-paciente-offline-archivos-y-primer-panel-t04) y [D30](#d30--documentos-clínicos-plantillas-qr-enlace-del-paciente-y-retención-t04), conservando intactas todas las reglas de privacidad, retención y aislamiento por cuenta, con **cero impacto en el repositorio de escritorio**. El tramo aprobado implementó `StorageSettings` (`T03`, conservando mutabilidad y `STORAGE_BACKEND="local"` por defecto en dev/test) y `garage_storage.py` (`T04`), fijando `dxflrs/garage:v2.6.0` (`ST-O01`), bucket único privado `nightingale-private` (`ST-O02`) y sonda separada `check_ready()` sin degradar `/health/ready` a `503` (`ST-O04`). La infraestructura (`T02`) queda para provisión manual en Compose/Terraform; `ST-O03` y la integración/retiro de `aioaws` (`T05`–`T10`) siguen pendientes.

- **Garage v2 self-hosted (`ST-D01`):** el almacenamiento privado de adjuntos diagnósticos (`diagnostic_results`), capturas de suscripciones (`subscriptions`), capturas y comprobantes PDF de pacientes (`billing`) y artefactos PDF clínicos (`clinical_documents`) utilizará **Garage v2** (`dxflrs/garage:v2.x` con versión fijada), eliminando cualquier dependencia de Amazon S3.
- **Cliente nativo SigV4 path-style y retiro de `aioaws`/`httpx2` (`ST-D02`–`ST-D04`):** `src/core/services/garage_storage.py` implementará un cliente asíncrono minimalista sobre `httpx==0.28.1` + biblioteca estándar (`PutObject` con `x-amz-content-sha256` real, `GetObject` mapeando `404`/`NoSuchKey` a `StorageNotFoundError`, `HeadObject`, `DeleteObject`, `Host` con puerto no estándar y esquema `http`/`https`), retirando `aioaws` y `httpx2` de `pyproject.toml` y `uv.lock`.
- **Esquema `garage://`, bootstrap Admin API v2 y retención (`ST-D05`–`ST-D08`):** las nuevas escrituras usarán `garage://{bucket}/{account_id}/{object_id}`, conservando lectura retrocompatible de claves previas `s3://` y modo `local` restringido a desarrollo/pruebas (bloqueado en producción). El aprovisionamiento en `compose.yaml` empleará **Garage Admin API v2 (`3903`)** sin montar jamás `/var/run/docker.sock`. Los cuatro pendientes operativos `ST-O01`–`ST-O04` se cierran en `T01`/`C01`.

### D48 · Identificación venezolana, domicilio y número de expediente clínico por cuenta (2026-12-21)

**Aprobada en `C01` (2026-12-21)** dentro de [P-20261221-01-pediatrics-ve-clinical-record-api](../tasks/P-20261221-01-pediatrics-ve-clinical-record-api/plan.md). Autoriza la implementación de migraciones y código según el plan aprobado.

- **Tipos documentales venezolanos (`patient_identifiers` / `IdentifierData`):** extiende `document_type` de `('national_id', 'passport')` a `('national_id', 'passport', 'school_id', 'birth_certificate')` para soportar Cédula Escolar y Partida/Certificado de Nacimiento (`EV-25`). `document_number` conserva texto alfanumérico libre no vacío (`min_length=1`, `btrim <> ''`, intercalación `C`), preservando ceros a la izquierda y prefijos significativos según §4.2, sin regex rígido que bloquee variantes municipales o escolares. Compatible con `own_document` y `minor_without_document`.
- **Domicilio habitual y número de expediente clínico (`account_patients`):** añade `home_address` (`text` opcional no vacío, máx. `500` caracteres en dominio) y `medical_record_number` (`text` opcional en fichas legadas o altas offline pendientes de sincronizar, asignado automáticamente por el servidor en nuevas fichas). **Regla LOPNNA `<18` años:** todo paciente menor de 18 años requiere representante legal activo (`is_responsible_contact = true`) para completitud pediátrica legal incluso cuando posea `school_id`, `birth_certificate` o `national_id` (desde los 9 años).
- **Secuencia recomendada de `medical_record_number`:** **`HC-000001`** monotónico por cuenta (sin reinicio anual, ampliable tras 6 dígitos), generado dentro de `transaction(db)` mediante `account_medical_record_sequences` con `SELECT ... FOR UPDATE`, inmutable una vez asignado y nunca reutilizado al pasar a `inactive` (huecos admisibles solo por rollback transaccional). Permanece `null` mientras un `RegisterPatient` offline esté pendiente de sync y se rellena con backfill determinista ordenado por `(created_at, patient_id)` por `account_id` para filas existentes.
- **Aislamiento administrativo:** estrictamente por cuenta; nunca se expone en el Patient Hub público ni en búsqueda global.

### D49 · Historia perinatal completa, antecedentes pediátricos, consulta dual y examen físico tipado (2026-12-21)

**Aprobada en `C01` (2026-12-21)** dentro de [P-20261221-01-pediatrics-ve-clinical-record-api](../tasks/P-20261221-01-pediatrics-ve-clinical-record-api/plan.md). Autoriza la implementación de migraciones y código según el plan aprobado.

- **Perfil perinatal ampliado (`patient_clinical_profiles` + `_histories`):** añade 11 campos opcionales retrocompatibles mediante `SetPatientPerinatalProfile`: `delivery_mode` (`vaginal|cesarean|assisted|unknown`), `apgar_1min` (`0..10`), `apgar_5min` (`0..10`), `birth_length_cm` (`20..70`), `birth_head_circumference_cm` (`15..55`), `blood_type_rh` (`A+|A-|B+|B-|AB+|AB-|O+|O-|unknown`), `prenatal_visits_count` (`0..40`), `prenatal_complications_note`, `perinatal_complications_note`, `nicu_stay_days` (`0..365`) y `neonatal_jaundice` (`boolean` nullable — nunca `false` por defecto por `R17`). **Regla Día 0:** `analytics` lee exclusivamente `measurements` (nunca sintetiza puntos duplicados desde `patient_clinical_profiles`; el escritorio ofrece creación opt-in de mediciones Día 0 al guardar datos perinatales).
- **Antecedentes, alergias y medicación declarada:** `AntecedentCategory` suma `'perinatal'`, `'feeding_nutrition'`, `'social_biopsychosocial'` y `'gyneco_obstetric'` (retrocompatible con `'personal' | 'family' | 'other'`; solo `'family'` exige `related_person_description`). `patient_allergy_intolerances` suma `reaction_severity` opcional (`mild|moderate|severe|anaphylaxis|unknown`). `declared_medications` suma `medication_category` opcional (`prescription|otc|herbal_supplement|unknown`).
- **Consulta dual e ICE/SOCRATES (`clinical_encounters` + `_histories`):** añade `encounter_kind` opcional (`general|well_child|morbidity`, **estrictamente ortogonal** a `is_adolescent_confidential` de `D52`), `informant_contact_id` (FK compuesta misma cuenta a `contact_people`), y campos opcionales `ice_ideas`, `ice_concerns`, `ice_expectations`, `why_now_note` y `socrates_summary`.
- **Examen físico pediátrico tipado (`pediatric_physical_exams` + `_histories`, permiso `encounters`, sin JSON genérico por `O13`):** todos los campos inician explícitamente en `'not_examined'` por `R17` (nunca se rellenan valores normales). `encounter_id` es opcional con índice único parcial (`WHERE encounter_id IS NOT NULL AND record_status = 'valid'`, máximo 1 examen activo por atención). Incluye `age_stage` opcional (`newborn_0_2m|infant_2_24m|preschool_2_5y|school_6_11y|adolescent_12_18y`), 8 sistemas (`general_appearance`, `skin`, `head_ent`, `cardiopulmonary`, `abdomen`, `genitourinary`, `musculoskeletal`, `neurological`, cada uno con `*_status` IN `('not_examined','normal','abnormal')` + `*_note` prohibida si `'not_examined'`), 3 hallazgos pediátricos dirigidos con dominios clínicos cerrados (`anterior_fontanelle_status` IN `('not_examined','normotensive','bulging','sunken','closed')`, `ortolani_barlow_status` IN `('not_examined','negative','positive_right','positive_left','positive_bilateral','not_applicable')`, `meningeal_signs_status` IN `('not_examined','absent','present')`), 4 reflejos arcaicos `0–2m` (`reflex_rooting_status`, `reflex_sucking_status`, `reflex_moro_status`, `reflex_palmar_grasp_status`, todos IN `('not_examined','present_symmetric','asymmetric','absent','not_applicable')`) y `summary_notes`.
- **Tamizajes e hitos (`pediatric_screenings` / `pediatric_development_assessments`):** amplía `ScreeningInstrumentCode` con `'rop_screening'` y `'headsss'`; añade `milestones_achieved_codes`, `milestones_pending_codes` (disjuntos, sin duplicados) y `executive_function_notes` opcionales en `pediatric_development_assessments` + `_histories`.

### D50 · Esquema vacunal Venezuela PAI (MPPS) + SVPP, Certificado PDF `VAC` y `dose_basis_mode` (2026-12-21)

**Aprobada en `C01` (2026-12-21)** dentro de [P-20261221-01-pediatrics-ve-clinical-record-api](../tasks/P-20261221-01-pediatrics-ve-clinical-record-api/plan.md). Autoriza la implementación de migraciones y código según el plan aprobado.

- **Perfil `ve_pai_svpp` en `immunization_rules.py`:** parámetro opcional `scheduleProfile` (`"ve_pai_svpp" | "cdc_cdsi"`); por defecto `"ve_pai_svpp"` cuando `account.location_country == "VE"` y `"cdc_cdsi"` en otros países, conservando 100% la paridad y pruebas de `cdc_cdsi`. Diferencia cada serie con `programTier` (`"pai_mpps"` vs. `"svpp_complementary"` vs. `"standard"`), **separa estrictamente `"polio"` (IPV/OPV, 5 dosis: 2/4/6m + 18m + 4–6a) y `"dtap_hib"` (Pentavalente 2/4/6m + DPT 18m + 4–6a = 5 dosis)** como series independientes (Pentavalente mapea a `("dtap_hib", "hepb")` y **nunca** satisface `"polio"`; Hexavalente mapea a `("dtap_hib", "hepb", "polio")`), conserva `"dtap_hib_polio"` en `AntigenSeriesCode` para retrocompatibilidad con `cdc_cdsi`, agrega `"meningococcal"` (SVPP), y cubre BCG, HepB `<24h`, Rotavirus (`<15` sem / `<=8` m), **Neumococo conjugada (PCV)**, SRP (12m/18m), Fiebre Amarilla (12m), HepA, Varicela, VPH, Td/dTpa e **Influenza anual por ventana móvil de 12 meses** (no acumulativa de por vida: `<9` años con `<2` dosis previas requiere 2 dosis separadas `>=28` d; en caso contrario, 1 dosis cada 12 meses), manteniendo *catch-up* sin reinicio y separación `>=28` días entre vivas atenuadas no simultáneas.
- **Certificado vacunal `VAC` (`clinical_documents`):** añade `document_type = 'vaccination_certificate'` y `copy_kind = 'vaccination_certificate'`, numeración secuencial **`VAC-YYYY-000001`** por cuenta y año civil (`D29`), instantáneas inmutables `guardian_snapshot_json` y `vaccination_snapshot_json` (solo dosis `valid`, excluyendo `entered-in-error` y notas/atenciones confidenciales adolescentes), y PDF Carta privado para firma y sello manuscrito. **Exclusión total de Hub público y WhatsApp** (`409 VACCINATION_CERTIFICATE_HUB_FORBIDDEN` en `patient_document_grants`, igual que `CON`). Incluye el QR público de verificación mínima sin datos del menor (`QrVerificationResponse`, `D30`, igual que `REC`/`ORD`/`GUI`), confirmado en `C01` (2026-12-21).
- **`dose_basis_mode` en `prescription_items`:** añade `dose_basis_mode: Literal["per_day", "per_dose"] = "per_day"` retrocompatible; `vademecum` permanece 100% aislado y sin importarse (`D33`).

### D51 · Neonatología prematuros (INTERGROWTH-21st Preterm, aprobado en `C01`), bandas OMS/INTERGROWTH-21st, 4 mediciones complementarias y PA/PAM `<3` años (2026-12-21)

**Aprobada en `C01` (2026-12-21)** dentro de [P-20261221-01-pediatrics-ve-clinical-record-api](../tasks/P-20261221-01-pediatrics-ve-clinical-record-api/plan.md). Autoriza la implementación de migraciones y código según el plan aprobado.

- **Curvas de prematuros (Edad Postmenstrual — EPM/PMA) y resolución de licencia en `C01`:** se adopta la referencia abierta **INTERGROWTH-21st Preterm** (`reference_code = "intergrowth21_preterm"`, manifiesto versionado y verificación **SHA-256**) en lugar de **Fenton 2013/2025** (University of Calgary / `CC BY-NC-ND`, que requiere licencia comercial de **Innovate Calgary** antes de distribución comercial). Evalúa por **Edad Postmenstrual (`pma_days = gestational_age_weeks * 7 + (gestational_age_days or 0) + age_days`)**, automático cuando `corrected_age_days < 0`, exclusivamente para nacidos `<37` semanas y **únicamente 3 indicadores** (`weight_for_age`, `length_height_for_age`, `head_circumference_for_age`; nunca IMC ni Peso/Longitud). Nunca extrapola fuera de rango (`R18`).
- **Bandas de referencia deterministas muestreadas:** `GET /analytics/growth` añade `includeReferenceBands` y `referenceCode` opcionales para devolver puntos de bandas (`P3`, `P15`, `P50`, `P85`, `P97` y `-3DE..+3DE`) sobre una **malla determinista acotada de `40–60` puntos** en la ventana etaria/longitud/PMA del paciente (evitando payloads de `1.800+` puntos diarios), calculados estrictamente desde filas LMS verificadas con SHA-256.
- **Cuatro mediciones complementarias (alcance cerrado para esta entrega, sin plicometría ni segmento inferior):** amplía `MeasurementKind` en `clinical_records`, `analytics`, `care_plans` y `CHECK` SQL con `mid_upper_arm_circumference` (`cm`, `5..60`), `abdominal_circumference` (`cm`, `15..200`), `thoracic_circumference` (`cm`, `15..180`) y `anterior_fontanelle` (`cm`, `0..10`).
- **PA/PAM `<3` años y umbrales de hipotensión (`pediatric_vitals.py`):** añade cálculo de `mapMmhg`, rangos orientativos neonatales y `<3` años (`referenceSource = "neonatal_under_3y_orientative"`, categoría `"orientative_under_3y"`), y umbrales PALS/OMS-OPS de hipotensión por edad (`hypotensionThresholdSbp`, `hypotensionSignal`, categoría `"below_hypotension_threshold"`), estrictamente informativos y no bloqueantes (`SC-O03`/`D34`).

### D52 · Medicina del Adolescente y confidencialidad LOPNNA (2026-12-21)

**Aprobada en `C01` (2026-12-21)** dentro de [P-20261221-01-pediatrics-ve-clinical-record-api](../tasks/P-20261221-01-pediatrics-ve-clinical-record-api/plan.md). Autoriza la implementación de migraciones y código según el plan aprobado.

- **Tabla tipada `pediatric_adolescent_assessments` y `_histories` (permiso `encounters`, sin JSON libre):** estadios de **Tanner (I–V)** (`tanner_breast_genital`, `tanner_pubic_hair`, más `tanner_testicular_volume_ml` `1..30` opcional), hitos gineco-obstétricos (`thelarche_age_years`, `pubarche_age_years`, `menarche_age_years`, `last_menstrual_period_date`, `menstrual_cycle_notes`), resumen estructurado **HEADSSS** (`headsss_home`, `headsss_education`, `headsss_activities`, `headsss_drugs`, `headsss_sexuality`, `headsss_suicide_mood`, `headsss_safety`), `summary_notes` e `is_confidential` (`boolean NOT NULL DEFAULT true`). La captura activa exige el módulo `adolescent_medicine` activo (`D31`); al desactivarlo se conserva la lectura histórica únicamente para actores autorizados.
- **Bandera `is_adolescent_confidential: bool = False` en `clinical_encounters` y `patient_notes` (+ `_histories`):** marcar `true` exige actor propietario (`context.owner`; `403` para asistentes), permiso clínico correspondiente en `read_write` y módulo `adolescent_medicine` activo (`SPECIALTY_MODULE_DISABLED`, `rejected` en lote si está inactivo; las correcciones/anulaciones de registros existentes siguen permitidas para `context.owner`). `is_adolescent_confidential` es estrictamente ortogonal a `encounter_kind` (`general | well_child | morbidity`), permitiendo marcar como confidencial cualquier consulta de un adolescente.
- **Control de acceso estricto y audiencia `sync` (`LOPNNA` / Ley de Ejercicio de la Medicina):** solo `context.owner` puede leer, crear, editar o anular registros confidenciales (`403` para asistentes en lectura directa, historial o escritura — incluso ante versiones desactualizadas — y filtrado de versiones históricas confidenciales si un registro revierte de `true` a `false`; excluidos silenciosamente de listados y timeline, y proyectados exclusivamente bajo audiencia **`owner`** en `change_log`/snapshot `sync` requiriendo además la sección clínica correspondiente en el cursor, emitiendo `remove` hacia audiencias de asistentes si un registro previo pasa a confidencial). Mantiene intactos los **12 permisos clínicos publicados**.
- **Barreras incondicionales de no-exposición:** `is_adolescent_confidential = true` y `pediatric_adolescent_assessments` quedan estrictamente excluidos de `parent_guidance`, `vaccination_certificate`, búsqueda administrativa (`GET /patients`), `appointment_histories`, sugerencias `D43`, WhatsApp y Patient Hub público.

### D53 · Registro autoservicio de usuarios en Authentik (Admin REST API) e invitaciones con nombre de consulta (2026-12-21)

**Aprobada en `C01` (2026-12-21)** dentro de [P-20261221-02-registration-api](../tasks/P-20261221-02-registration-api/plan.md). Amplía [D09](#d09--primera-etapa-de-api-compartida-para-escritorio) y [D45](#d45--reemplazo-de-keycloak-por-authentik-y-login-nativo-vía-flow-executor-api-2026-12-18), conserva íntegra [D06](#d06--identidad-externa-y-permisos-vigentes) y **no añade migraciones Alembic**.

- **Registro autoservicio detrás de `nightingale-api`:** `POST /v1/auth/register` da de alta usuarios en **Authentik** por red privada mediante la **Admin REST API** (`POST /api/v3/core/users/` y `POST /api/v3/core/users/{pk}/set_password/`), evitando exponer la interfaz de Authentik o redirigir a un navegador externo desde escritorio o móvil. Se elige Admin REST API frente a Enrollment Flow Executor porque ofrece errores deterministas por campo, devuelve de inmediato el `uid` canónico (`sub_mode: hashed_user_id`), permite establecer la contraseña en un paso separado y admite compensación limpia (`DELETE /api/v3/core/users/{pk}/`).
- **Activación inmediata, verificación diferida y sin enlace automático:** el usuario se crea con `is_active: true` y `type: "internal"`; la verificación de correo electrónico queda diferida al componente de comunicaciones (`D46`). Conforme a `D06`, el correo electrónico jamás enlaza cuentas existentes automáticamente y registrarse no crea por sí solo consulta, pertenencia ni permisos.
- **Cuenta de servicio RBAC mínima en Authentik (sin superusuario):** `nightingale-registrar` (`type: "service_account"`, `path: "goauthentik.io/service-accounts"`, `is_superuser: false`) recibe un `authentik_rbac.role` dedicado con únicamente 4 permisos: `authentik_core.add_user`, `authentik_core.view_user`, `authentik_core.delete_user` y **`authentik_core.reset_user_password`** (obligatorio para invocar `set_password`, sin `authentik_core.change_user`). La credencial se inyecta en `nightingale-api` mediante `OIDC_AUTHENTIK_API_TOKEN` (`Field(default=None, repr=False)`). Debido a que `delete_user` y `reset_user_password` a nivel de modelo aplican sobre el directorio Authentik, este token es un secreto de alta sensibilidad exclusivo del servicio `api` (nunca expuesto a clientes ni otros servicios) que debe rotarse periódicamente en producción.
- **Unicidad de correo electrónico y usuario (*case-insensitive*) y desempate TOCTOU:** Django/Authentik no impone unicidad de `email` por defecto en `POST /api/v3/core/users/`, el filtro `?email=` es *case-sensitive* en `2026.11.0`, y `ak-stage-identification` resuelve `email`/`username` con `case_insensitive_matching=True`. Antes de crear, el adaptador normaliza `email` y `username` a minúsculas, consulta `GET /api/v3/core/users/?search=<término>&page_size=100` (paginado, tope *fail-closed*) verificando coincidencia exacta *case-insensitive* en ambos campos (incluyendo ambigüedad cruzada `username == email`), y rechaza con `409 ALREADY_EXISTS` cualquier colisión. Tras crear en Authentik, ejecuta una verificación de desempate determinista (`other_pk < pk`) que compensa con `DELETE` y devuelve `409 ALREADY_EXISTS` ante registros concurrentes.
- **Límite transaccional, compensación, higiene de contraseñas y rate-limit:** todas las llamadas HTTP a Authentik ocurren **fuera** de `transaction(db)`. Tras el alta exitosa en Authentik, una única `transaction(db)` emite `AppUser` + `Device` + token opaco `DeviceToken` (`ngt_...`, sin vencimiento y revocable en PostgreSQL) + `ControlAudit`, respondiendo `201` con `NativeLoginAuthenticated`. Si falla `set_password` o falla el commit en PostgreSQL, se ejecuta compensación *best-effort* `DELETE /api/v3/core/users/{pk}/` (registrando solo `pk` en warning si falla, nunca secretos ni PII). El campo `password` de `NativeRegisterRequest` usa `Field(repr=False)` y jamás se persiste en PostgreSQL, `Cache` ni logs; `email` aplica validación estricta de formato y `deviceName`/`clientVersion` quedan acotados y sin caracteres de control. La ruta aplica un límite atómico por cliente (`Cache.increment`, clave con hash SHA-256 de `request.client.host`), respondiendo `429 CONNECTION_LIMIT` con cabecera `Retry-After`.
- **Descubrimiento e invitaciones:** `GET /v1/auth/config` incorpora `registrationSupported: bool` (calculado desde la presencia de `authentik_base_url` y `authentik_api_token`, sin exponer valores secretos). `InvitationResponse` añade `accountDisplayName: str | None = None` (retrocompatible) para que los asistentes recién registrados vean el nombre de la consulta invitante en `GET /v1/me/invitations` sin alterar recibos de `AcceptInvitation` ni proyecciones de `sync`.

### D54 · Estándar primario OMS 2006/2007, diferimiento formal de CDC 2–20 años y referencia de talla en PA AAP 2017 (`O1` · 2026-12-23)

**Resuelta autónomamente el 2026-12-23** conforme a la regla de prioridad OMS y al plan aprobado [P-20261223-01-pediatrics-audit-remediation-api](../tasks/P-20261223-01-pediatrics-audit-remediation-api/plan.md). Complementa [D32](#d32--base-antropométrica-perfil-perinatal-y-datasets-lms-oficiales-oms-20062007-fase-1-t01) y [D51](#d51--neonatología-prematuros-intergrowth-21st-preterm-aprobado-en-c01-bandas-omsintergrowth-21st-4-mediciones-complementarias-y-papam-3-años-2026-12-21).

- **Estándar oficial de crecimiento en v1:** se fijan **OMS Child Growth Standards 2006** (`0–1826` días), **OMS Reference 2007** (`5–19` años) e **INTERGROWTH-21st Preterm** (`<37` semanas, `189–448` días PMA) como las únicas referencias antropométricas activas en Nightingale v1. Las tablas **CDC 2–20 años** quedan formalmente diferidas fuera de v1.
- **Presión arterial pediátrica AAP 2017 (Tablas 4 y 5 oficiales):** se sustituye el dataset `bp_tables.json` (anteriormente NHBPEP Fourth Report 2004) por las **Tablas 4 y 5 oficiales de Flynn et al. (*Pediatrics* 2017;140(3):e20171904)** para edades `3–17` años (con verificación SHA-256 LF/CRLF). Dado que AAP 2017 se calibró originalmente sobre percentiles de talla CDC 2000 mientras Nightingale utiliza el estándar OMS, `PediatricBpEvaluation` expone los campos opcionales `heightPercentileReference` (`"who2006" | "who2007"`) y `referenceNote` con aviso clínico informativo no bloqueante en edades `3–12` años.
- **Cobertura etaria explícita:** FC/FR cubren `0–18` años por edad civil exacta; PA AAP 2017 cubre `3–17` años (con rangos orientativos `<3` años y umbrales de hipotensión PALS/OMS-OPS).

### D55 · Comportamiento real del submódulo `neonatology` (`O2` · 2026-12-23)

**Resuelta autónomamente el 2026-12-23** dentro de [P-20261223-01-pediatrics-audit-remediation-api](../tasks/P-20261223-01-pediatrics-audit-remediation-api/plan.md). Complementa [D31](#d31--activación-modular-por-cuenta-y-gobierno-de-sub-módulos-fase-1-t01) y [D51](#d51--neonatología-prematuros-intergrowth-21st-preterm-aprobado-en-c01-bandas-omsintergrowth-21st-4-mediciones-complementarias-y-papam-3-años-2026-12-21).

- **Helper dedicado `has_neonatology_module(context)`:** se añade en `accounts` respetando la dependencia existente `neonatology -> pediatrics`.
- **Alcance real sin pérdida histórica:** la captura/actualización activa del tamizaje especializado de retinopatía del prematuro (`rop_screening`) requiere `neonatology` habilitado (los tamizajes neonatales universales `newborn_metabolic`, `newborn_hearing`, `newborn_pulse_ox` y `red_reflex` continúan disponibles bajo `pediatrics`). Además, `GrowthResponse` expone `neonatologyModuleActive: bool` como contexto para curvas prematuras INTERGROWTH-21st. Al desactivar `neonatology`, todos los registros previos permanecen legibles en solo lectura conforme a `D31`.

### D56 · Exclusión estricta de `parent_guidance` (`GUI`) del Patient Hub (`O3` · 2026-12-23)

**Resuelta autónomamente el 2026-12-23** dentro de [P-20261223-01-pediatrics-audit-remediation-api](../tasks/P-20261223-01-pediatrics-audit-remediation-api/plan.md). Alinea el código con [D35](#d35--entregables-imprimibles-para-padres-bajo-clinical_documents-fase-2-t01--cierra-sc-o04) y [D46](#d46--comunicaciones-transaccionales-vía-kapso-whatsapp-central-y-smtpmailpit-prescindiendo-de-n8n-2026-12-18).

- **Bloqueo en `patient_document_grants` y `/v1/patient/documents`:** igual que `informed_consent` (`CON`) y `vaccination_certificate` (`VAC`), `parent_guidance` (`GUI`) queda estrictamente excluido de concesiones en Patient Hub (`409 PARENT_GUIDANCE_HUB_FORBIDDEN`) y de entregas por WhatsApp. `PatientClinicalDocumentView` nunca expone `safety_netting_notes` ni `anticipatory_guidance_notes`.
- **Entregable privado preservado:** el profesional conserva la emisión/descarga de PDF Carta privado y la verificación pública mínima por QR sin datos del menor (`QrVerificationResponse`, `D30`).

### D57 · Endurecimiento de tamizajes `PHQ-9A`/`EPDS`, `Denver II`, `PEDS`, control 30m y `ASQ-3` en 5 dominios (`O4` · 2026-12-23)

**Resuelta autónomamente el 2026-12-23** dentro de [P-20261223-01-pediatrics-audit-remediation-api](../tasks/P-20261223-01-pediatrics-audit-remediation-api/plan.md). Amplía [D36](#d36--esquemas-tipados-dedicados-para-neurodesarrollo-y-tamizajes-bajo-permiso-encounters-fase-2-t01--cierra-sc-o05) y [D49](#d49--historia-perinatal-completa-antecedentes-pediátricos-consulta-dual-y-examen-físico-tipado-2026-12-21).

- **Seguridad clínica en `PHQ-9A` (ítem 9) y `EPDS` (ítem 10):** se permite registrar `risk_band in ("high", "refer")` independientemente del puntaje total `raw_score`, eliminando el bloqueo que impedía escalar ideación suicida/autolesiva positiva con puntaje bajo. Se añade el campo opcional `self_harm_ideation_positive: bool | None` (admitido solo en `phq9a` y `epds`).
- **Instrumentos y control de 30 meses:** `ScreeningInstrumentCode` incorpora `'denver_ii'` y `'peds'`; el calendario VPCD en escritorio incorpora el control de `30 meses`.
- **`ASQ-3` tipado sin JSON libre (`O13`):** se añaden 5 columnas opcionales `smallint` (`0..60`) en `pediatric_screenings` y `_histories`: `asq3_communication_score`, `asq3_gross_motor_score`, `asq3_fine_motor_score`, `asq3_problem_solving_score` y `asq3_personal_social_score`.
- **Enteros y cotas fisiológicas:** `mchat_rf`, `phq9a`, `epds` y `asq3` exigen puntaje entero; `newborn_pulse_ox` se acota a `0..100` (`%`) y `hemoglobin_12m` a `0..30` (`g/dL`).

### D58 · Política explícita ante escalamiento `UpdatePatientEncounter(is_adolescent_confidential: false → true)` (`O5` · 2026-12-23)

**Resuelta autónomamente el 2026-12-23** dentro de [P-20261223-01-pediatrics-audit-remediation-api](../tasks/P-20261223-01-pediatrics-audit-remediation-api/plan.md). Refuerza [D52](#d52--medicina-del-adolescente-y-confidencialidad-lopnna-2026-12-21).

- **Sin cascadas ocultas (`409 INVALID_STATE_TRANSITION`):** `UpdatePatientEncounter` rechaza cambiar `is_adolescent_confidential` de `false` a `true` con `409 INVALID_STATE_TRANSITION` mientras exista cualquier registro hijo activo/no confidencial vinculado al `encounter_id` en: `patient_notes`, `pediatric_adolescent_assessments`, `pediatric_physical_exams`, `pediatric_development_assessments`, `pediatric_screenings`, `patient_measurements`, `patient_antecedents`, `patient_immunizations`, `declared_medications`, `clinical_documents` o `patient_charges`. La respuesta enumera los tipos hijos vinculados para permitir una regularización explícita por el propietario.
- **Revalidación de `VAC` y emisión documental:** `valid_immunization_details_for_certificate` excluye dosis ligadas a atenciones confidenciales, y `emit_clinical_document` re-verifica antes de emitir que `encounter_id` no haya pasado a confidencial.

### D59 · Catálogo ambulatorio CIE-10 opcional y diagnósticos por atención (`encounter_diagnoses`) (2026-12-28)

**Aprobada en `C01` (2026-12-28)** dentro de [P-20261227-01-general-medicine-core-api](../tasks/P-20261227-01-general-medicine-core-api/plan.md).

- **Catálogo estático ambulatorio CIE-10 en español (3–4 caracteres):** dataset DGIS / Secretaría de Salud de México (`CAT_DIAGNOSTICOS` `2024.04.16`, 14.485 entradas, *Términos de Libre Uso MX* `https://datos.gob.mx/libreusomx`, SHA-256 `f8fe760f6f1e73029527832fee73b1f24162d6f48841d19485545efc4669da33`), servido en `GET /v1/accounts/{account_id}/clinical/icd10` sin dependencias de red.
- **`patient_conditions` retrocompatible:** conserva su propósito longitudinal y añade `icd10_code` e `icd10_display` opcionales (texto libre preservado).
- **Tabla `encounter_diagnoses` (+ `_histories`):** entidad por atención bajo permiso `encounters`, con `condition_id` opcional, `label`, `icd10_code`, `icd10_display`, `diagnosis_role: primary | secondary`, `is_adolescent_confidential` y `record_status`, sincronizada vía `sync`, proyectada en timeline y registrada en la guarda `D58` (`linked_non_confidential_child_types`).

### D60 · Credenciales profesionales `CD-O02` y documentos `REP` / `CST` / `REF` en tablas satélite 1:1 (2026-12-28)

**Aprobada en `C01` (2026-12-28)** dentro de [P-20261227-01-general-medicine-core-api](../tasks/P-20261227-01-general-medicine-core-api/plan.md). Cierra `CD-O02` de [docs/clinical-documents.md](clinical-documents.md).

- **Credenciales legales en `professionals`:** se añaden `license_mpps`, `medical_board_number`, `specialty_title` y `professional_subtitle` opcionales; `UpdateProfessionalProfile` se extiende de forma retrocompatible y `ProfessionalSnapshot` los proyecta en nuevos PDFs preservando intactos los snapshots históricos.
- **Tres nuevos documentos clínicos en tablas satélite 1:1:** `clinical_documents` incorpora `medical_leave` (`REP-YYYY-000001`), `medical_certificate` (`CST-YYYY-000001`) y `specialist_referral` (`REF-YYYY-000001`) mediante `medical_leave_details`, `medical_certificate_details` y `specialist_referral_details` con FK compuesta `(account_id, document_id)`.
- **Privacidad y barreras `D30` / `D56` / `D58`:** el diagnóstico impreso en `REP` es estrictamente opcional; los tres tipos quedan excluidos de Patient Hub (`MEDICAL_LEAVE_HUB_FORBIDDEN`, `MEDICAL_CERTIFICATE_HUB_FORBIDDEN`, `SPECIALIST_REFERRAL_HUB_FORBIDDEN`) y sujetos a la guarda LOPNNA (`D58`), conservando PDF Carta privado y QR mínimo sin PHI (`D30`).

### D61 · Modo Medicina General (`is_general_medicine_mode`), examen físico de adulto (`general_physical_exams`) y campos personalizados `"general"` (2026-12-28)

**Aprobada en `C01` (2026-12-28)** dentro de [P-20261227-01-general-medicine-core-api](../tasks/P-20261227-01-general-medicine-core-api/plan.md). Complementa [D31](#d31--activación-modular-por-cuenta-y-gobierno-de-sub-módulos-fase-1-t01).

- **Modo Medicina General y tabla `general_physical_exams` (+ `_histories`):** el helper `is_general_medicine_mode(context)` (`len(enabled_specialty_modules) == 0`) habilita la captura activa del examen físico de adulto (permiso `encounters`, 8 sistemas tipados: `general_appearance`, `head_ent`, `neck_thyroid`, `cardiopulmonary`, `abdomen`, `genitourinary`, `musculoskeletal_extremities`, `neurological_skin`; estado inicial `not_examined`, nota prohibida si `not_examined`, índice único parcial por `encounter_id` válido). Si luego se activan otros módulos, los registros históricos permanecen legibles en solo lectura (`D31`). Participa en la guarda `D58` y proyecta bajo audiencia `clinical_encounters` en `sync`/timeline.
- **Campos personalizados `"general"`:** `TemplateSpecialty` se amplía a `Literal["general", "dentistry", "pediatrics"]` para que el médico general defina sus propios campos adicionales sin mezclar plantillas de especialidad.

### D62 · Sala de espera (`arrival_status`) y cierre formal de atenciones con adendas (enmienda a `D13`) (2026-12-28)

**Consolidada en Ola 2 (`C02`, 2026-12-28) y completada en Ola 3 (`T11`, 2026-12-28)** dentro de [P-20261227-01-general-medicine-core-api](../tasks/P-20261227-01-general-medicine-core-api/plan.md). Enmienda explícitamente la cláusula de [D13](#d13--registro-clínico-habitual-de-etapa-2) que excluía el cierre de atenciones; `D13` se conserva como historial.

- **Sala de espera (`arrival_status`) en `appointments` (Ola 2):**
  - Se incorporan `arrival_status` (`'not_arrived' | 'waiting' | 'in_consultation' | 'checked_out'`, default `'not_arrived'`) y los instantes `arrived_at`, `consultation_started_at` y `checked_out_at` en `appointments` y `appointment_histories`, sin alterar el enum cerrado `Appointment.status`. Se amplía `AppointmentHistoryResponse.action` con `'checked_in'`, `'consultation_started'` y `'checked_out'`.
  - **Matriz cruzada estricta** (rechazos en lote con `OperationResult(status="rejected", error.code="INVALID_STATE_TRANSITION")`):
    - `ConfirmAppointment`: exige `status = 'scheduled'` y `arrival_status = 'not_arrived'`.
    - `CheckInAppointment`: exige `status IN ('scheduled', 'confirmed')` y `arrival_status = 'not_arrived'` (prohibido en `'cancelled' | 'completed' | 'no_show'`).
    - `StartAppointmentConsultation`: admite `arrival_status IN ('not_arrived', 'waiting')` (el médico operando solo puede omitir recepción).
    - `CheckOutAppointment`: exige `arrival_status = 'in_consultation'` tanto si `Appointment.status` sigue `'scheduled' | 'confirmed'` como si ya pasó a `'completed'`.
    - `RescheduleAppointment` y `CancelAppointment`: permitidos solo en `arrival_status IN ('not_arrived', 'waiting')` (prohibidos en `'in_consultation' | 'checked_out'`); reinician `arrival_status` a `'not_arrived'` y limpian `arrived_at`, `consultation_started_at` y `checked_out_at`.
    - `CompleteAppointment`: admite `arrival_status IN ('not_arrived', 'in_consultation', 'checked_out')` (prohibido desde `'waiting'`, sin exigir `CheckIn` previo).
    - `MarkAppointmentNoShow`: exige `arrival_status = 'not_arrived'`.
  - **Aislamiento de `billing`:** las tres acciones nuevas (`CheckInAppointment`, `StartAppointmentConsultation`, `CheckOutAppointment`) nunca importan ni consultan `billing`; `CancelAppointment` conserva únicamente su revocación local de grants (`D28`).
- **Enmienda a `D13` — cierre formal de atenciones (`clinical_lock_status`) y adendas append-only (`clinical_encounter_addenda`):**
  - `clinical_encounters` y `clinical_encounter_histories` añaden `clinical_lock_status` (`'open' | 'closed'`, default `'open'`), `closed_at` y `closed_by_user_id` (con defaults retrocompatibles en `PatientEncounterResponse` y `PatientEncounterHistoryResponse` para recibos y `ChangeLog` legados). `PatientEncounterHistoryResponse.action` se amplía con `'closed'`.
  - **`ClosePatientEncounter`:** exclusivo del propietario con perfil profesional activo vinculado a la cuenta (`403 AccessDenied` en cualquier otro caso). Registra `'closed'` en el historial y bloquea ediciones posteriores sobre la atención cerrada.
  - **`UpdatePatientEncounter` sobre atención `closed`:** se rechaza con `ENCOUNTER_CLOSED` (`409` en HTTP / `OperationResult(status="rejected", error.code="ENCOUNTER_CLOSED")` en lote). También se rechazan con `ENCOUNTER_CLOSED` las mutaciones sobre `encounter_diagnoses` (`Add/Update/InvalidateEncounterDiagnosis`) y `general_physical_exams` (`Capture/Update/InvalidateGeneralPhysicalExam`) vinculados a una atención `closed`.
  - **`AddPatientEncounterAddendum` (`clinical_encounter_addenda` append-only e inmutable):** permitido **únicamente** sobre consultas válidas en estado `closed` (siempre rechazado con `INVALID_STATE_TRANSITION` en `'open'` y en `'entered-in-error'`). No admite `UPDATE` ni `DELETE` en base de datos (`guard_clinical_history` y privilegios `SELECT, INSERT`). Hereda `is_adolescent_confidential` del encuentro padre, se proyecta en `patient_clinical_timeline` y en `sync` bajo audiencia `("clinical_encounters", "owner")`, y participa en la guarda de escalamiento `D58` (`linked_non_confidential_child_types`).
  - **`InvalidatePatientEncounter` sobre atención `closed`:** permitido únicamente al `owner`, exigiendo `correction_reason` no vacío (`VALIDATION_ERROR` en caso contrario); conserva intactos `clinical_lock_status`, `closed_at` y `closed_by_user_id`, marca las entradas de timeline de sus adendas como `entered-in-error` y emite `remove` en `sync` para retirarlas de snapshots/deltas activos.
  - **Vínculos posteriores:** cerrar una atención no bloquea vincular informes diagnósticos tardíos ni documentos clínicos de seguimiento mientras la atención permanezca en `record_status = 'valid'`.
  - **Auditoría de lectura de recibos (`ClosePatientEncounter`):** el recibo se registra con `clinical_section = 'encounters'`, por lo que las lecturas posteriores (`GET /v1/accounts/{account_id}/sync/operations/{operation_id}` y replay idempotente) registran `ControlAudit(action='ReadOperationResult')`.

### D63 · Permisos de miembro unificados (`GET .../permissions` y `SetMemberPermissions`) (2026-12-29)

**Aprobada en `C01` (2026-12-29)** dentro de [P-20261227-02-ux-automation-ai-api](../tasks/P-20261227-02-ux-automation-ai-api/plan.md).

- **Lectura unificada (`GET /v1/accounts/{account_id}/members/{user_id}/permissions`):** devuelve en una sola respuesta autorizada solo para `owner` los bloques `clinicalPermissions`, `clinicalDocumentPermissions` (antes sin endpoint dedicado), `inventoryPermissions`, `billingPermissions` y `membershipVersion`.
- **Escritura atómica (`SetMemberPermissions`, `onlineOnlyActions`):** aplica parches parciales por campo sobre uno o más bloques en una sola `transaction(db)` y un único incremento de `membership.version`, normalizando la jerarquía `D44` sobre `inventoryPermissions` fusionado y preservando la retrocompatibilidad con las acciones granulares previas.

### D64 · Invitaciones por código/token opaco canjeable (`D06`/`D45`) y worker BCV dedicado (2026-12-29)

**Aprobada en `C01` (2026-12-29)** dentro de [P-20261227-02-ux-automation-ai-api](../tasks/P-20261227-02-ux-automation-ai-api/plan.md).

- **Invitaciones por código (`POST /v1/accounts/{account_id}/invitations/code` y `POST /v1/me/invitations/redeem`):** extiende `account_invitations` (migración `20261229_02`) haciendo `invitee_user_id` nullable y añadiendo `redeem_token_hash` con índice único; emite un token opaco `ngi_*` de un solo uso con vigencia de 72 h visible una sola vez, jamás almacenado en claro ni expuesto en respuestas/recibos/snapshots, y validado con `hmac.compare_digest` sin usar `email` como llave de identidad (`D45`). Conserva compatibilidad con `CreateInvitation` dirigido por `inviteeUserId`.
- **Extracción del sincronizador BCV:** retira `_bcv_sync_loop` del lifespan ASGI de `src/application.py` hacia `scripts/bcv_sync_worker.py` protegido por `pg_try_advisory_lock` en PostgreSQL y expone `fetchedAt`/`source` (`bcvRateFetchedAt`/`bcvRateSource`) en las respuestas de tasas y cotizaciones.

### D65 · Acciones online atómicas `CreateAndIssuePatientCharge` y `CreateAndEmitClinicalDocument` (2026-12-30)

**Implementada para `C02` (2026-12-30)** dentro de [P-20261227-02-ux-automation-ai-api](../tasks/P-20261227-02-ux-automation-ai-api/plan.md).

- **`CreateAndIssuePatientCharge` (`onlineOnlyActions`, `billing_charges`):** crea y emite un cargo en una única `transaction(db)` (`status='issued'`, `version=1`, timestamps consistentes `created_at == updated_at == issued_at`, historial `created` + `issued` y proyección inmediata a audiencia `billing`), sin dejar borradores huérfanos ante fallos ni acoplarse a `clinical_records`.
- **`CreateAndEmitClinicalDocument` (`onlineOnlyActions`, propietario profesional activo):** payload discriminado por `documentType` que cubre los 8 tipos documentales vigentes (`prescription`, `diagnostic_order`, `informed_consent`, `parent_guidance`, `vaccination_certificate`, `medical_leave`, `medical_certificate`, `specialist_referral`), revalida `D58` (`include_confidential=False`), `D60` y `D62` (`valid_encounter_for_record`) antes de consumir secuencia, registra artefactos PDF en estado `pending` en la misma transacción y ejecuta renderizado/almacenamiento bajo demanda fuera de `transaction(db)` (`D03`). Conserva intactas las acciones `*Draft` para flujo offline o asistentes.

### D66 · Adjuntos diagnósticos binarios multipart fuera de `sync/operations` (`D03`/`D47`) (2026-12-30)

**Implementada para `C02` (2026-12-30)** dentro de [P-20261227-02-ux-automation-ai-api](../tasks/P-20261227-02-ux-automation-ai-api/plan.md).

- **Ruta dedicada `POST /v1/accounts/{account_id}/patients/{patient_id}/report-attachments`:** subida `multipart/form-data` hasta `15 MiB` de archivo (`MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024`, DB `CHECK (byte_size <= 15728640)`) con `1 MiB` de holgura de entramado multipart (`MAX_ATTACHMENT_BODY_BYTES = 16 * 1024 * 1024`) en `PathAwareBodyLimitMiddleware` con segmentos UUID estrictos, preservando `MAX_EVIDENCE_BODY_BYTES = 6 MiB` para `billing`/`subscriptions` y `MAX_BODY_BYTES = 1 MiB` para el resto.
- **Integridad, preflight y compensación fuera de transacción (`D03`):** ejecuta autorización y preflight antes de leer los bytes del archivo a memoria, valida tamaño, `sha256` y firmas mágicas de los 7 tipos MIME permitidos (incluyendo cabecera DICOM Part 10 `DICM` en bytes `128:132`), sube a `report_storage.save()` estrictamente fuera de `transaction(db)`, persiste metadatos/vínculo opcional/recibo/auditoría/`change_log` en una sola transacción (migración `20261230_01`), y compensa con `asyncio.shield(report_storage.delete())` fuera de transacción ante rollback, cancelación (`asyncio.CancelledError`), colisión de integridad o carrera concurrente perdida.
- **Descarga segura y retiro de `content_base64`:** `GET .../report-attachments/{attachment_id}/content` responde con `X-Content-Type-Options: nosniff`; `UploadReportAttachment` queda retirado de `sync/operations` (conservando `InvalidateReportAttachment` y propagando metadatos `report_attachment` en `change_log` y snapshots vía `SyncSnapshotDAO.domain_presence`).

### D67 · Componente hexagonal `ai_credits` (proxy OpenRouter ZDR + ledger USD/VES BCV) (2026-12-30)

**Implementada para `C03` (2026-12-30)** dentro de [P-20261227-02-ux-automation-ai-api](../tasks/P-20261227-02-ux-automation-ai-api/plan.md). Cierra `AI-O01`, `AI-O02` y `AI-O07`.

- **Modelo comercial y sin cuotas por rol (`AI-O01`, `AI-O07`):** sin micro-bono único de bienvenida y sin cuotas ni topes de gasto por rol; el consumo corre directamente sobre el saldo prepago 100% gastable de la cuenta médica (`1 USD = 1_000_000 micro_usd`), conservando siempre re-autorización vigente (`D06`), cuenta/suscripción activa (`D24`) y aislamiento clínico (`D52`).
- **Enrutamiento transparente ZDR (`AI-O02`):** el cliente solo envía `providerPreference` (`openai | google | deepseek`) y `taskKind` (`fast | deep`). El servidor resuelve en `APISettings` (rechazando aliases `-latest`) hacia slugs fijos ZDR (`openai/gpt-6-luna`, `openai/gpt-6-luna-pro`, `google/gemma-4-31b-it`, `google/gemini-helium`, `deepseek/deepseek-v4.1-flash`, `deepseek/deepseek-v4.1-flash-1214`). `src/core/services/openrouter_client.py` exige en cada llamada `provider: {"data_collection": "deny", "zdr": true, "allow_fallbacks": false}` y `usage: {"include": true}`, parseando `usage.cost` con `json.loads(..., parse_float=Decimal)`.
- **Aritmética exacta y transparencia financiera:** prohibido `float` en dinero o tasas (`Decimal` + `ROUND_HALF_UP` + micro-USD enteros). Recargas USD 1:1; recargas VES aplican `API_AI_CREDITS_VES_SPREAD_BPS` (default `2000` = +20%) sobre la tasa oficial BCV vigente al momento de enviar el reporte (`today_caracas`, con guarda de antigüedad `API_AI_CREDITS_BCV_RATE_MAX_AGE_DAYS`, default `5` días; a diferencia de `D22`, la aprobación valida contra `expected_amount` congelado sin recalcular por `verified_paid_on`). Evidencias multipart (`≤5 MiB` archivo / `6 MiB` cuerpo HTTP en `PathAwareBodyLimitMiddleware` con segmentos UUIDv7) con `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, re-autorización `D06` en Fase 3 y compensación `asyncio.shield(report_storage.delete())` fuera de `transaction(db)` (`D03`). El ledger inmutable `ai_credit_ledger` (migración `20261230_02`) audita `provider_cost_micro_usd`, `markup_bps` (`API_AI_CREDITS_MARKUP_BPS`, default `2000` = +20%), `billed_micro_usd = provider_cost_micro_usd + margin_micro_usd` y `openrouter_generation_id`; las vistas de cuenta ocultan slug interno, costo del proveedor y margen, mientras `/v1/operator/ai-credits/summary` y `/v1/operator/ai-credits/accounts/{account_id}/ledger` (`metrics`) exponen conciliación completa.
- **Concurrencia, TTL y cero PII:** ciclo de vida en 3 fases (`D03`): reserva atómica *worst-case* (`SELECT ... FOR UPDATE` en `ai_credit_balances` con `expires_at` >= `openrouter_timeout_seconds + 30`, deadline total `asyncio.timeout` en OpenRouter y reconciliación idempotente de vencidas; `reconcile_all_expired_reservations` queda expuesto para barrido periódico de worker/cron además de la reconciliación perezosa por cuenta), llamada HTTP externa fuera de transacción y liquidación/liberación atómica idempotente (con recuperación tardía `expired -> settled` si el TTL venció en vuelo antes de recibir el 200). Si `billed_micro_usd > reserved_micro_usd` y supera el saldo total, se lleva el saldo disponible a `0`, se registra `uncollected_micro_usd` y se emite alerta estructurada sin PII (jamás `503` tras servir la respuesta). Prohibido persistir o loguear prompts, transcripciones o respuestas del modelo. `ai_credits` es 100% HTTP online (`193` batch actions sin cambios).

## Propuestas

| ID | Propuesta, motivo y alternativa | Consecuencia / revisión |
|---|---|---|
| P01 | Una aplicación modular con procesos HTTP y worker; componentes de [arquitectura](architecture.md). Evita dividir despliegues por capacidad antes de necesitarlo | Compartir casos de uso y recursos con permisos separados; revisar en C01 |
| P02 | Una unidad de trabajo pequeña coordina propietarios sin commits en repositorios. Alternativa: función explícita equivalente si resulta más simple | No filtrar SQL al dominio/aplicación; demostrar rollback integral; C01 y T07 |
| P03 | OpenAPI y JSON Schema con una fuente por tipo. Alternativas de fuente: esquema primero o modelos del adaptador que generan artefactos | Elegir origen, generación y compatibilidad en T05 antes del contrato ejecutable |
| P04 | Trabajo duradero en PostgreSQL y publicación tras commit; un broker puede servir de transporte | Un broker no sustituye la evidencia persistente. Comparar sondeo y publicación en T16; no escoger cola ahora |

P05/P06 conservan sus IDs de origen, pero sus criterios ya figuran entre las decisiones confirmadas. Los detalles no aprobados se distinguen en sus apartados y en O04/O05.

## Herramientas: propuesta inicial y selección actual

La propuesta inicial no fijaba versiones. Después, el usuario añadió Python, `uv` y las dependencias del manifiesto y autorizó iniciar la fundación. Se conservó esa selección y se añadió el extra `sqlalchemy[asyncio]` que exige su API asíncrona. Versiones comprobadas y fuentes por API: [guía de desarrollo](operations/development.md). La tabla siguiente conserva la comparación inicial; no ordena instalar alternativas.

| Necesidad | Candidato y razón | Alternativa / condición de elección |
|---|---|---|
| Entorno y dependencias reproducibles | `uv`, por gestión de entorno y [lockfile verificable](https://docs.astral.sh/uv/concepts/projects/sync/) | `venv`/pip con estrategia de bloqueo explícita; elegir un solo gestor en T02 |
| Persistencia y migraciones | SQLAlchemy, por consultas y [control de transacciones](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html), con Alembic para [migraciones versionadas](https://alembic.sqlalchemy.org/en/latest/) | Psycopg con SQL explícito y migraciones controladas; comparar coste y claridad antes de elegir. No mantener dos vías de persistencia para el mismo caso; SQLAlchemy sí necesita un controlador |
| Controlador PostgreSQL | Psycopg si satisface el modo de I/O y las versiones elegidas | Comparar con el controlador compatible requerido; su [gestión de transacciones](https://www.psycopg.org/psycopg3/docs/basic/transactions.html) exige límites explícitos |
| Configuración | Validación de entorno al iniciar; evaluar `pydantic-settings` si reduce código real | Biblioteca estándar con validación concreta. No convertir configuración ni DTO en dominio |
| Pruebas y revisión estática | Evaluar pytest y Ruff; HTTPX solo si hace falta al cliente de prueba | Biblioteca estándar donde baste; T02 debe justificar cada herramienta, versiones y comandos |
| Servicio HTTP | Evaluar Uvicorn como servidor ASGI de FastAPI | Modo y número de procesos según entorno y medidas, sin copiar Docker/Compose ni elegir cloud |

**Selección para T03:** Python 3.15.1, uv/uv_build 0.13.4, FastAPI 0.159.1, Pydantic 2.14.1, pydantic-settings 2.16.1, SQLAlchemy 2.1.6, asyncpg 0.32.0 y Uvicorn 0.54.0. `uv.lock` fija las dependencias; greenlet 3.5.6 llegó mediante el extra asyncio. Se usa unittest y el cliente HTTPX ya instalado, sin añadir pytest o Ruff. PostgreSQL de prueba, migraciones/Alembic y despliegue siguen pendientes. No se interpreta “PostgreSQL 18” en una referencia como versión elegida.

## Pendientes y condición para resolverlos

**Lectura vigente tras D11:** D11 fija el servidor y el alcance futuro del Hub; quedan su diseño de acceso y contratos, sin implementar. O04 conserva el ciclo de solicitud separado de Citas. Las pruebas del escritorio y sus límites figuran en el plan vigente, no se deducen de una decisión.

**Lectura histórica tras D09:** O01 se concreta para el escritorio de esta etapa en el contrato v1 (queda su prueba, no una elección de sesiones). O03 y la parte sync de O10 tienen diseño acotado de contador/snapshot/90 días y compatibilidad v1, aún sin comprobación de producto. O08 tiene selección local aprobada, no entorno ejecutado ni despliegue. O09 incorpora el objetivo local de avisos, no un SLO de producción. O04 fija duración, margen y criterio administrativo; globales y Hub siguen aplazados. La tabla siguiente conserva la trazabilidad del plan anterior; sus Txx no son la lista vigente de ejecución.

| ID | Decisión y evidencia necesaria | Propietario de decisión / antes de |
|---|---|---|
| O01 | Parcialmente resuelta por D06: OIDC externo, permisos/dispositivos en API y permisos vigentes al aceptar. Faltan proveedor, sesiones, alta/vínculo de dispositivo, roles, orden de revocación y recorrido de revisión | Usuario y responsable de seguridad/API; T04, antes de T08 |
| O02 | D11 resuelve servidor y lectura pública. Falta diseñar en API el acceso limitado a una cita, enlace, vigencia/revocación y consulta de resultados, sin credenciales del personal ni autorización entre dos backends | API y web Hub con revisión del usuario; antes de implementar el contrato futuro. T04/T15 solo como antecedentes |
| O03 | Orden confirmado, snapshot/cursor, expiración, bajas, retención de idempotencia y ventana de compatibilidad | API + consumidores; prueba razonada de carreras y recuperación en T05, antes de T07/T13 |
| O04 | D08 fija el esquema como fuente del modelo; sus §§8.3 y 8.9 distinguen acuerdos, propuestas y pendientes. La corrección de identidad global queda aplazada sin bloquear trabajo independiente. T06 concreta las reglas restantes de su alcance y el ciclo de solicitud separado según P05 | Usuario/producto, API + Hub; revisión T24 y cierre de lo necesario en T06, antes de la función afectada en T09–T12/T15 |
| O05 | Lista de espera: prioridad, oferta/expiración, canal y prueba de respuesta y tratamiento de casos tardíos. P06 confirma interés separado y asignación por personal; quedan sus detalles | Usuario/producto y propietarios; T19 antes de T20. Mantener límite actual del Hub |
| O06 | Política y proveedor oficial de WhatsApp, datos permitidos, cancelación de trabajos y conciliación de resultado desconocido | Usuario/producto y comunicaciones; evidencia del proveedor en T17 antes de envíos reales |
| O07 | Cola, reclamación y recuperación de workers; reintentos, límite, revisión manual y autenticación de n8n | API/operación; diseño y fallos controlados en T16/T18, antes de activar integración |
| O08 | Entornos de desarrollo/prueba, versión de PostgreSQL, proveedor cloud, red, secretos y despliegue | Usuario/operación; T02 para entorno de prueba, T22 para despliegue. No heredar las decisiones cloud históricas del escritorio |
| O09 | Límites, carga representativa, latencia, disponibilidad y demora admisible; alertas y umbrales | Usuario/producto/operación; medición y presupuesto en T22, antes de aceptar producción |
| O10 | Retención por clase (cambios, resultados, auditoría, datos, trabajos, copias), acceso y eliminación; RPO/RTO y restauración | Usuario/producto/operación; T05 para sync, T22 antes de datos reales/producción |
| O11 | Definición de indicadores, datos mínimos, ventana y frecuencia ETL; límites de uso analítico | Usuario/producto + API; T21 antes de fijar proyecciones |

Los pendientes no impiden revisar esta propuesta. Sí impiden implementar la parte que dependa de ellos. Para cambiar una decisión, registrar fecha, motivo, alcance, alternativa, consecuencia y qué ID sustituye; conservar la anterior como historial.
