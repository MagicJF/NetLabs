# 0064 — La vista se configura por su API, no por debajo

- **Estado:** aceptada
- **Fecha:** 2026-12-08
- **Sustituye a:** la parte de escritura de 0062 (y corrige lo que 0061 y 0062 dieron por cierto)

## Contexto

Para que un rechazo del cortafuegos se eleve a alarma, la vista necesita cuatro piezas —plantilla
del evento, regla del parser de syslog, regla de la política de proceso de eventos y, si hay a
quién avisar, el canal del bot y la acción—. Cuando se montaron (ADRs 0061 y 0062) se midió el API
del servicio con tres rutas —`/v1/event-policy`, `/v1/epp`, `/v1/scripts`—, las tres respondieron
**404**, y de ahí se concluyó «el API no expone esto». La conclusión era falsa: 404 significaba
«esa ruta no existe», no «esa capacidad no existe». Las rutas reales se llaman de otra manera y
están documentadas en el `openapi.yaml` del propio proyecto:

| Pieza | Ruta del API | Métodos |
| --- | --- | --- |
| plantilla del evento | `/v1/event-templates` | `GET`, `POST`, `PUT /{code}` |
| parser de syslog | `/v1/log-parsers/syslog` | `GET`, `PUT` |
| reglas de la política | `/v1/event-processing-policy/chains/{id}` y `/rules` | `GET`, `PUT` |
| canales de notificación | `/v1/notification-channels` | `GET`, `POST`, `PUT /{name}` |
| acciones de servidor | `/v1/server-actions` | `GET`, `POST`, `PUT /{id}` |

Medido contra la instalación (7.0.6): las cinco contestan 200 con un testigo válido, y
`/v1/notification-drivers` lista `Telegram` entre los drivers del producto —el bot nunca lo
escribimos nosotros, ya venía con el servidor—.

Con esa premisa falsa, los ayudantes `netlabs-netxms-alarma` y `netlabs-netxms-avisa` escribían en
SQLite con el servidor parado y lo volvían a arrancar. Funcionaba, pero pagaba un precio que no
hacía falta: cada `apply` que cambiaba algo paraba el servicio de todos los laboratorios, y la
escritura quedaba a medias si el corte llegaba entre el `stop` y el `start`.

## Decisión

**Las cinco piezas se escriben por el API del servicio, desde dentro de su invitado, por la quinta
vía.** Los dos ayudantes desaparecen; en su lugar hay una tarea (`tasks/netxms_reglas.yml`) y dos
funciones puras en `converge.py`:

- `netxms_avisos_ops(plantillas, canales, acciones, parser, destinatario, token, api)` — la
  plantilla, el canal, la acción y la regla del parser;
- `netxms_regla_ops(cadena, plantillas, acciones, api)` — la regla de la política, con su silencio
  por equipo (`snoozeTime = 900`, `blockingTimerKey = netlabs_fw_%i`).

Las tres reglas que ordenan la escritura:

1. **Sólo la diferencia.** Cada pieza se lee antes y se compara; un `apply` repetido no escribe
   nada. Medido: contra la instalación existente el plan sale vacío.
2. **La cadena entera vuelve.** `PUT .../rules` **reemplaza** la lista, no la mezcla: se lee la
   cadena con sus 71 reglas y se devuelve con la nuestra dentro, en el mismo orden. Se manda
   `version`, así que un cambio concurrente contesta 409 en vez de pisarse.
3. **El código del evento no se elige.** `POST /v1/event-templates` lo asigna el servidor; la
   regla toma el que devuelve la lectura. Escribir 100200 a mano —como hacía el ayudante con la
   base— ataba la instalación a un número que sólo era cierto en una máquina.

El destinatario del aviso pasa a `netlabs.yml` → `observabilidad.aviso.destinatario` (es del sitio,
no de un laboratorio); el token del bot sigue en `secrets.yml` (`credenciales.netxms_telegram`) y
viaja en el cuerpo por la entrada estándar. **Sin destinatario no hay canal**: se deja la alarma,
que no necesita bot, y no se da de alta un canal que fallaría con 401 en cada envío.

## Alternativa descartada

**Seguir escribiendo en SQLite.** Era lo que había. Se descarta porque el API existe, porque
pararlo todo para tocar una regla es un coste desproporcionado y porque una escritura a medias
entre `stop` y `start` deja el servicio caído sin que nadie lo note hasta que alguien mira.

## Consecuencias

- Un `apply` ya no para el servidor de la vista: cambiar el aviso no corta la monitorización de
  ningún laboratorio.
- La prosa de 0061 y 0062 decía que el API «no tiene esa ruta»; era un error de medida, no un
  límite del producto. Se corrige allí y aquí queda el porqué.
- La prueba de la capa pura cubre los dos planes con casos inventados
  (`tests/test_reglas_de_la_vista.py`), incluido que las reglas de otros vuelven intactas.
