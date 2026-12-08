# 0062 — la línea se eleva a alarma, y la vista piensa con el mismo modelo

## Estado

Aceptada el 08-dic-2026. Continúa el ADR 0061.
**Revisada por el ADR 0064:** las piezas que aquí se escribían en la base con el servidor parado
se escriben por el API del servicio, sin pararlo. Las medidas de este ADR que decían «el API no
tiene esa ruta» eran un error de nombres de ruta, no un límite del producto.

## Contexto

El ADR 0061 dejó cerrada la mitad del equipo: un router cuenta sus rechazos y los manda a la
vista, que los guarda. Pero una línea guardada **no es una alarma**: para que suene hacen falta
dos piezas más, y las dos viven en la consola:

1. un **parser** que reconozca la línea y la convierta en un evento del catálogo;
2. una **regla de la política de proceso de eventos** que eleve ese evento a alarma.

Se midió si el motor podía escribirlas por su quinta vía, con un testigo de sesión válido contra
el API del servicio: `/v1/event-policy`, `/v1/epp` y `/v1/scripts` responden **404**;
`/v1/server-config` y `/v1/objects` responden 200. Las rutas **con otro nombre** sí existen
(`/v1/log-parsers/syslog`, `/v1/event-processing-policy/chains/0`), como corrigió el ADR 0064: lo
que aquí se concluyó era falso, y la escritura por base que decidió este ADR se retiró por eso.

En la misma pasada se pidió algo que sí es del sitio y no del laboratorio: que la consola tenga
**un modelo de IA** para resumir alarmas y analizar incidentes. Es configuración del servicio
(`netxmsd.conf`, secciones `[AI]` y `[AI/Provider/<nombre>]`), con una clave de proveedor.

## Decisión

**Las dos piezas de la alarma las deja el sitio al desplegarse, no el motor al desplegar un
laboratorio.** `a_bootstrap` declara un ayudante —`/usr/local/sbin/netlabs-netxms-alarma`— y un
comando que lo ejecuta una vez, con su marca; el ayudante escribe, con el servidor parado y
volviéndolo a arrancar pase lo que pase:

- el evento **100200 `NETLABS_FIREWALL_DROP`**, severidad 0 (informativa), mensaje
  `Rechazo del cortafuegos: %1`;
- la regla del parser `^firewall,info (.+)$` con instalación 1, que es la de los mensajes del
  equipo;
- la regla de la política con clave de alarma **`NETLABS_FW_%i`** —una alarma por equipo, que
  se repite en vez de multiplicarse— y la acción de alarma de la casa.

Los GUID se derivan del nombre (`uuid5`), así que dos instalaciones no chocan y una repetición
reconoce lo suyo: el ayudante comprueba las cuatro piezas por separado, escribe sólo las que
faltan y no reinicia el servicio si no hay nada que escribir. La marca del comando es del propio
comando, como las demás de la lista (§7 de `AGENTS.md`).

**Es una alarma informativa y agrupada, a propósito.** Un rechazo suelto informa; no tumba
nada, y **no debe teñir el aparato**: en NetXMS el estado de un nodo es la mayor severidad de sus
alarmas activas, así que una alarma de severidad 3 —que es *mayor*, no *menor*: las severidades
son 0 informativa, 1 aviso, 2 menor, 3 mayor, 4 crítica— pintaba el `fwe1` en rojo por un paquete
rechazado y la gente mira el mapa, no la lista. Con severidad **0** la alarma sigue en la lista
—se lee, se cierra, se cuenta— y el nodo sigue en verde. Medido: tras el cambio, `GET
/v1/objects/2224` responde `status: 0, statusText: "Normal"` con la alarma activa.

El tema `info` sigue fuera del registro (ADR 0061): lo que se eleva es
el rechazo, que es el que el laboratorio provoca para medirse.

**La IA es del sitio y su clave no se escribe.** `netxmsd.conf` gana `[AI]` con
`DefaultProvider = openrouter` y un proveedor compatible con OpenAI sobre OpenRouter, con el
**mismo modelo que el motor usa para sí** (`deepseek/deepseek-v4.1-flash-1017`, comprobado en el
catálogo del proveedor). La clave vive en `secrets.yml` (`credenciales.netxms_ia`) y el fichero
declara `content_secret`: el motor sustituye la marca `%NETLABS_SECRETO%` al escribir y manda el
contenido **por la entrada estándar**, nunca por la línea de órdenes. Es una capacidad nueva del
motor, pequeña y general: un fichero declarado cuyo contenido lleva una credencial.

## El aviso al móvil

Una alarma que sólo se ve cuando alguien abre la consola no avisa. La vista sabe mandarla por
un **canal de notificación**, y el canal es un bot de Telegram: un ayudante más
(`netlabs-netxms-avisa`) deja el canal `netlabs-telegram` (driver `Telegram`, `AuthToken` con la
clave del bot) y la acción `netlabs-avisa-telegram` (tipo 3, notificación) colgada de la misma
regla de alarma, con el mensaje `%n — %m`. El destinatario es el chat de quien recibe, que ya le
habló al bot antes: un bot no puede empezar una conversación, y el driver lo dice con un `403`.

El canal **sí** está en el API (`/v1/notification-channels`) y la acción también
(`/v1/server-actions`, ADR 0064), así que ya no se escribe nada en la base: el motor lee lo que
hay y escribe la diferencia por el API. La contraseña del bot se converge por su huella: si la
clave cambia en `secrets.yml`, se vuelve a poner; si no, no escribe nada.

**El aviso no repite sin motivo.** Una línea por paquete rechazado es un aviso por paquete, y un
barrido convierte el móvil en ruido. La acción lleva `snooze` de **900 s con una clave de bloqueo
por equipo** (`netlabs_fw_%i`): la primera línea avisa y las que repiten la misma alarma dentro del
margen no. Las dos cosas van juntas porque en esta versión el `snooze` **solo** hace algo si hay
clave de bloqueo —leído en `epp.cpp`, no supuesto: `snooze_time` sin `blocking_timer_key` no
programa el bloqueo y la acción se ejecuta igual—. Medido: cinco pings seguidos desde `svs1`
dejaron **una** fila en `notification_log`, no cinco.

## Alternativas descartadas

- **Escribir la alarma desde el motor, al desplegar un laboratorio.** El motor no conoce la
  consola más allá del contrato de su API; meterle la base por la puerta de atrás lo convertiría
  en un `ssh` con esteroides. Y el parser y la política son del sitio: sobreviven a los
  laboratorios, como la propia vista.
- **Dejarlo como paso a mano.** Se descartó por lo mismo que el ADR 0021 descartó el paso a mano
  de la escucha: un sitio nuevo quedaría con un cortafuegos que anuncia y no suena, y nadie
  sabría por qué hasta que doliera.
- **Una sola regla con varios temas.** Medido en el ADR 0061: RouterOS sólo entrega un mensaje a
  una regla si están **todos** sus temas. Una regla por tema, o nada.
- **Escribir la clave en el YAML o en la línea de órdenes.** La clave acabaría en el repositorio,
  en `ps` y en el informe. Por eso `content_secret` y la entrada estándar.

## Consecuencias

- Un sitio recién desplegado tiene la alarma puesta sin que nadie abra la consola, y un `apply`
  repetido no escribe nada (medido: `changed=0` en la segunda pasada).
- La alarma no distingue de qué laboratorio viene el equipo: la clave es por nodo, y el nodo ya
  dice de quién es por su descripción y su pool. Si algún día hiciera falta separar, la clave
  puede llevar el nombre del laboratorio, pero eso es una decisión nueva.
- La IA queda disponible para la consola con el modelo del motor. Que el proveedor responda se
  mide contra él, no se supone: el 08-dic respondió `200` con el modelo configurado.
- El motor gana `content_secret` para ficheros. Se documenta aquí y en `docs/diseno.md`; quien
  escriba un fichero con una clave ya no tiene que elegir entre versionarla o no declararla.
