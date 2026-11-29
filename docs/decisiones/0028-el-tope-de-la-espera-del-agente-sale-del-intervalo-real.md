# 0028 — El tope de la espera del agente sale del intervalo de sondeo de la vista, no de una cifra supuesta

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** cuánto espera el motor a que la vista vea el agente de un nodo final (la comprobación
de P2, ADR 0027) y, con ella, el intervalo de sondeo de configuración del servicio de gestión. No
cambia lo que se escribe ni lo que se declara: cambia **de dónde sale el tope** y qué se dice cuando
se agota.

## El problema

El ADR 0027 dejó la comprobación del agente en «esperar con tope a que el poll de configuración de la
vista lo vea», con un tope de **20 intentos × 15 s = 300 s**. Ese 300 s salía de una creencia escrita
en el propio motor: que el poll de configuración de la vista corría «cada ~30 s». Consecuencia: la
espera **agotaba el tope siempre** en cuanto el agente tardaba más de cinco minutos en verse, y el
paso fallaba con «la vista no ha visto el agente … en 300 s» aunque el inquilino estuviera bien. Con
la cifra real, el sondeo no tenía **ninguna** posibilidad de llegar dentro del tope.

## La averiguación

- **El intervalo real no son ~30 s.** Medido en la vista del laboratorio desplegado:
  `Objects.ConfigurationPollingInterval = 3600`, es decir **una hora**. La creencia de los ~30 s
  estaba mal por un factor de 120, y ningún tope de 300 s podía cubrir un intervalo de una hora.
- **El API de esta versión no ofrece forzar el sondeo.** `POST /objects/{id}/poll/{tipo}` responde
  **404** (ya medido en el P0, ADR 0019, y confirmado en el código que no se usa). No se puede pedir
  «sondea ahora»: lo único honesto es esperar lo que el propio intervalo pide.

## La decisión

**1. El intervalo se lee, no se supone.** El motor lo lee de la configuración del propio servicio
(`GET /server-config`, la misma llamada que ya hacía para la escucha de registros), donde vive como
`Objects.ConfigurationPollingInterval`. Es coherente con la regla del repositorio: *no se declara a
mano lo que se puede derivar*. Si la lectura no lo trae —una versión que no lo exponga—, se usa el
defecto del servicio (**3600 s**), que es la única cadencia que consta, nunca una cifra inventada.

**2. El tope se deriva del intervalo.** El tope de la espera es el intervalo leído **más un colchón**
(`NETXMS_AGENTE_MARGEN`, 60 s): el sondeo tarda un poco en terminar tras su turno, y sin el colchón
una espera de justo un intervalo podría rendirse en el mismo instante en que la vista empieza a
mirar. El colchón no inventa cadencia: sólo cubre que un sondeo ya disparado acabe.

**3. Sigue sin forzarse el sondeo y sigue sin taparse el fallo.** No se usa la variable para pedir
una pasada —el API no puede—; se usa para saber **cuánto** hay que esperar. Se sigue saliendo en el
instante en que la ficha dice que hay agente, y agotar el tope sigue siendo un fallo que **se dice**
(con el equipo, el tope del cálculo y el intervalo del que salió), no un aviso que se tapa.

## Consecuencias

- `deployment_engine/tools/converge.py`: `netxms_sondeo_intervalo` lee la variable;
  `netxms_agente_cmd`/`netxms_agente_ops` reciben el intervalo y derivan el tope. Desaparece la
  constante de intentos fijos (`NETXMS_AGENTE_INTENTOS`).
- `deployment_engine/tasks/netxms_agente.yml`: una lectura de la configuración antes del plan de
  espera, y el intervalo pasa al cálculo de las operaciones.
- Se corrigen las menciones a «cada ~30 s» que quedaban en `docs/diseno.md` y en los ADR 0020 y 0027
  (estos ADR llevan ahora la remisión a éste).
- **Lo que este ADR no puede afirmar sin desplegar:** que la espera converja «en una pasada» exige un
  `apply` contra la vista de verdad; lo medido aquí es el intervalo real (arriba) y lo comprobado en
  frío son las pruebas puras de `netxms_sondeo_intervalo`, el tope derivado y su efecto en el guion.
