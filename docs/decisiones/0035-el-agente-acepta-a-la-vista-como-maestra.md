# 0035 — El agente de los nodos finales acepta a la vista como maestra: leerle la configuración no tiene un escalón intermedio

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** la lista de acceso de `/etc/nxagentd.conf` que el motor escribe en cada nodo final Linux
(ADR 0027, punto 3). Corrige la elección de `Servers` (sólo lectura) por `MasterServers` (maestra),
que es lo que hace que la consola web del sitio pueda **leer la configuración** de un nodo. Toca el
motor (la expansión del área `agente`, `deployment_engine/tools/identity.py`), su prueba, y una línea
de `docs/diseno.md §7`. No cambia `netlabs.yml` ni la declaración de ningún laboratorio.

## El problema

Al abrir la ficha (Agent Explorer) de un puesto del laboratorio `f_acme_cuatro_departamentos` en la
consola web, la vista enseña el aviso rojo:

```
Cannot load effective agent configuration: Access denied
```

No es el error del ADR 0029 —aquél, «The parameter 'display' must not be null», es un desplome del
cliente web en su primer renglón y no llega a preguntar nada—. Éste es un **acceso denegado**, y por
tanto ocurre *después* de preguntar: hay permiso de por medio. La pregunta es de quién.

## La averiguación

**1. El texto sale de la vista de configuración efectiva, y el fallo es del lado servidor.** En el
WAR de la consola (`/var/lib/tomcat11/webapps/nxmc`), el mensaje es de
`AgentEffectiveConfigurationView.java:132`, dentro del `getErrorMessage()` de un `Job` cuyo `run()`
llama a `session.readAgentEffectiveConfiguration(getObjectId())`. Es una **lectura**, y el servidor la
contesta con `RCC_ACCESS_DENIED` (el «Access denied» que se ve es la traducción de ese código).

**2. En el servidor hay dos caminos que devuelven «acceso denegado», y uno es del agente.** En el
código de NetXMS 7.0.4 (`src/server/core/session.cpp`, `ClientSession::readAgentConfiguration`):

- si el usuario no tiene `OBJECT_ACCESS_READ_AGENT` sobre el objeto → `RCC_ACCESS_DENIED`;
- si lo tiene, se pide la configuración al agente y, **si el agente la deniega**, se devuelve también
  `RCC_ACCESS_DENIED` (sin usar la copia en caché: `src/server/core/node.cpp`, `readAgentConfiguration`).

**3. El agente la deniega porque no lo considera maestro.** En el propio agente, leer la configuración
es una operación de **servidor maestro** y de nadie más:

```
// src/agent/core/session.cpp
void CommSession::getEffectiveConfig(NXCPMessage *response)
{
   if (m_masterServer) { ... ERR_SUCCESS ... }
   else                { response->setField(VID_RCC, ERR_ACCESS_DENIED); }
}
```

`m_masterServer` es verdadero sólo si la dirección del que pregunta está en la lista `MasterServers`
(`src/agent/core/nxagentd.cpp`, `ParseServerList(m_pszMasterServerList, true, true, true)`). El motor
escribía `Servers=` (lista de **sólo lectura**), así que el servidor no es maestro y el agente le
cierra la lectura de la configuración.

**4. Medido en la instalación, con el idioma del propio servidor.** Desde el invitado de gestión (que
es quien sondea, `10.30.0.103`), con el nodo `wsp1` tal y como lo dejó el motor (`Servers=10.30.0.0/16`):

```
$ nxget -I 10.50.55.50 | head -1        # métricas de sólo lectura: SÍ responden
System.IsVirtual INT "Virtual system indicator"

$ nxget -c 10.50.55.50                   # configuración efectiva: DENEGADA
403: Access denied

$ nxget -C 10.50.55.50                   # fichero de configuración: DENEGADA
403: Access denied
```

`nxget` habla el mismo NXCP que el servidor→agente y sale desde la misma dirección: reproduce la
llamada del servidor. Añadiendo `MasterServers=10.30.0.0/16` a `/etc/nxagentd.conf` del nodo y
reiniciando el agente, la **misma** lectura pasa a responder:

```
$ nxget -c 10.50.55.50
{
   "CORE": { "Servers": "10.30.0.0/16", "LogFile": "{systemd}", "MasterServers": "10.30.0.0/16" }
}
$ nxget -C 10.50.55.50 | head -1
### netlabs — el agente de la vista en este equipo. ...
```

Revirtiendo el cambio, vuelve el `403: Access denied`. La lista de acceso es la única causa.

**5. No hay user ni cliente de por medio.** El usuario con el que se entra es `admin` (acceso total en
la vista) y el mismo dato tampoco se lee por el API ni con la herramienta del servidor; el fallo está
en la respuesta del agente, no en el cliente web. No es el ADR 0029.

## La decisión

**1. La red de gestión se declara maestra del agente.** El motor escribe
`[CORE] MasterServers=<espacio de gestión>` en lugar de `Servers=<espacio de gestión>`. El agente no
tiene una lista de «sólo lectura **que incluya la configuración**»: sus tres escalones son `Servers`
(métricas), `ControlServers` (métricas y acciones) y `MasterServers` (todo, configuración escrita
incluida). Como el explorador de agentes de la consola web **lee** la configuración, y esa lectura
sólo la concede el escalón maestro, no hay forma de que la vista la lea sin que sea maestra.

**2. El precio se asume y se dice.** `MasterServers` concede también **reescribir** la configuración
del agente desde la vista. Es más privilegio del que el ADR 0027 quería, y la diferencia con lo que
decía (`Servers`, «sólo lectura») queda escrita aquí en vez de escondida. Se acepta porque el dueño
usa el explorador de agentes —que hoy sale con el aviso rojo— y porque el agente no ofrece un escalón
intermedio: entre «sólo métricas» (que rompe la vista) y «maestra» (que la arregla) no hay nada que
elegir. La lista queda **acotada al espacio de gestión**, como antes: no se abre a nadie más.

**3. El motor no se vuelve a equivocar en silencio.** La prueba que exigía la regla vieja
(`test_identity.py`, «no puede contener `MasterServers`») es una trampa una vez cambiada la regla: se
sustituye por la que mide la nueva (`MasterServers=<espacio de gestión>`, sin `ControlServers`).

## Consecuencias

- El motor escribe una palabra distinta en el fichero del agente: la configuración de los doce nodos
  finales converge en la siguiente pasada (el fichero reinicia `netxms-agent`, como ya hacía).
- La consola web deja de enseñar «Cannot load effective agent configuration: Access denied» al abrir
  la ficha de un nodo final: la vista efectiva de configuración carga.
- Queda dicho, para no volver a elegir `Servers` «por prudencia»: la prudencia ahí **rompe** una
  lectura que la vista usa. El escalón de sólo lectura parece más seguro y es el que falla.
- Sigue fuera de este ADR el error del ADR 0029 (`display must not be null`): ése es del cliente web
  clásico y no se arregla desde aquí.
