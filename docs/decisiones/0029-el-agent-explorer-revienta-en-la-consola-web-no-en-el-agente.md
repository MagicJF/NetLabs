# 0029 — El Agent Explorer de la consola web revienta por un defecto de la consola, no del agente

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** el error «Cannot load agent data: The parameter 'display' must not be null» que sale al abrir
la ficha (Agent Explorer) de un nodo final Linux en la consola del sitio desplegado. De dónde sale ese
texto; si es una palanca del motor; y qué salida queda mientras no lo arregle su autor. No cambia nada
de `netlabs.yml` ni del motor, y lo dice para que nadie lo busque.

## El problema

Al abrir el Agent Explorer de una workstation del laboratorio, la vista enseña el aviso rojo
«Cannot load agent data: The parameter 'display' must not be null» y el árbol se queda vacío. El
agente nativo está instalado, activo y escuchando en el 4700 en las doce máquinas, y la vista las
sondea como agente: el fallo no es que falte el agente, es la consola al pintar su ficha. El dueño
preguntó si el motor escribía algo (un `nxagentd.conf` no estándar) o si el paquete no traía las
descripciones de parámetros del agente (ficheros `.nxp`) y por eso `display` llegaba nulo.

## La averiguación

**1. La consola del pantallazo es la web clásica (nxmc sobre Eclipse RWT/RAP), no la de escritorio ni
la nueva (Vue).** Medido en el invitado de gestión de la vista:

- El WAR desplegado es `nxmc-7.0.4.war` (53 745 387 bytes) en Tomcat 11, servido en el **8080** por un
  proceso Java; su `sha256` es `5f0641d4…` — **exactamente el que el motor declara y verifica** al
  bajarlo (`labs/a_bootstrap/a_bootstrap.yml`). Es el artefacto de NetXMS **sin tocar**.
- Lleva `netxms-client-7.0.4.jar`, `org.eclipse.rap.rwt-4.5.0.jar` y `org.eclipse.rap.jface-4.5.0.jar`
  dentro de `WEB-INF/lib`, y `rwt-resources/` en la raíz: es el **port RWT** de la consola clásica.
- No hay rastro de la consola nueva (`netxms/web-ui`, Vue) instalada en la máquina, y además esa
  consola **no tiene** vista de Agent Explorer (sí `agent-log`, `agent-tunnels`, `agent-policy`, pero
  no el explorador de parámetros del agente).

**2. El texto del error sale del comprobador de nulos de RWT, y la traza acusa a `AgentExplorer`.** El
propio contenedor registra la excepción con la pila entera (`journalctl -u tomcat11`), y en ella se lee
el camino exacto — hilo `JobWorker-210`, es decir un hilo **de trabajo, no el de la interfaz**:

```
java.lang.NullPointerException: The parameter 'display' must not be null.
    at org.eclipse.rap.rwt.internal.util.ParamCheck.notNull(ParamCheck.java:29)
    at org.eclipse.rap.rwt.RWT.getUISession(RWT.java:657)
    at org.netxms.nxmc.Registry.getInstance(Registry.java:83)
    at org.netxms.nxmc.Registry.getInstance(Registry.java:72)
    at org.netxms.nxmc.Registry.getSession(Registry.java:136)
    at org.netxms.nxmc.modules.agentmanagement.views.AgentExplorer$2.run(AgentExplorer.java:203)
    at org.netxms.nxmc.base.jobs.Job.execute(Job.java:140)
    at org.netxms.nxmc.base.jobs.JobManager.lambda$submit$1(JobManager.java:110)
    at java.base/java.util.concurrent.ThreadPoolExecutor.runWorker(ThreadPoolExecutor.java:1144)
    …
```

Y las líneas, una a una, dicen lo que pasa:

- **La plantilla del mensaje es de RWT**, no de NetXMS: `ParamCheck.java`
  (`org.eclipse.rap.rwt.internal.util.ParamCheck`) declara
  `NOT_NULL_TEXT = "The parameter ''{0}'' must not be null."` y la lanza desde `notNull(...)`.
- **`RWT.java:657`**: `public static UISession getUISession( Display display )` empieza por
  `ParamCheck.notNull( display, "display" );`. El parámetro que «no puede ser nulo» es el
  **`Display` de SWT/RWT**, no un campo de un parámetro de agente.
- **`AgentExplorer.java:203`** (idéntico en 7.0.4, 7.0.5 y master): dentro del `run()` del Job, en el
  hilo de trabajo, la primera sentencia es `NXCSession session = Registry.getSession();`. La misma
  llamada vuelve a aparecer en `AgentExplorer.java:304` (el job de «Querying agent data»).
- **El `Registry` de la consola web resuelve la sesión POR EL DISPLAY**, no como un campo global: la
  variante `src/rwt/java/.../Registry.java` hace `getInstance()` → `getInstance(Display.getCurrent())`
  (línea 72) → `RWT.getUISession(display)` (línea 83). En un hilo de trabajo `Display.getCurrent()`
  devuelve **null**, y ahí revienta.

**3. Por eso falla sólo la consola web: la de escritorio no recorre ese camino.** En el build SWT
(`src/swt/java/.../Registry.java:132`) `getSession()` devuelve un **campo estático** (`return session;`),
sin `Display` ninguno: se puede llamar desde cualquier hilo. Es el mismo patrón que el propio autor ya
arregló en otro sitio para el mismo error — el *issue* `netxms/netxms#3390` («display must not be null»
en la consola web, **funciona en la de escritorio**), cuya corrección es exactamente **capturar la
sesión en el hilo de interfaz antes de lanzar el Job**:
`final NXCSession session = Registry.getSession();` … `session.executeAction(...)` (`ObjectsPerspective.java`).
En `AgentExplorer` esa captura no se hizo: sigue llamando a `Registry.getSession()` dentro del `run()`.

**4. No es del motor, y la sospecha del dato nulo es falsa.** El fallo ocurre en la **primera** línea
del `run()`, antes de tocar al agente: no depende de si hay agente, de su versión ni de su fichero de
configuración. Medido además en el equipo:

- El agente está en pie: `netxms-agent` **active**, escuchando `0.0.0.0:4700`.
- Su `/etc/nxagentd.conf` es **exactamente lo que el motor declara** —cabecera de netlabs, `[CORE]`
  `Servers=10.30.0.0/16` y `LogFile={systemd}`—; no hay ningún valor raro que rompa una lectura.
- **No existe ningún `.nxp` en NetXMS** (ni en el paquete ni en el código fuente, ni en el disco del
  invitado): los «nombres para mostrar» de los parámetros **no** viajan en ficheros de descripción,
  viajan por NXCP desde el agente (`displayName`, `src/agent/core/datacoll.cpp`). Y en todo caso el
  `display` de este error es el `Display` gráfico, no ese campo: la hipótesis no se sostiene.

## La decisión

**1. El motor no toca nada, y no es una carencia: es una frontera.** Como el tema de la consola
(ADR 0023), esto es un defecto de **la consola web clásica** —un artefacto de NetXMS que el motor sólo
descarga y coloca, no construye—. No hay variable de servidor ni ajuste de agente que lo evite: el
fallo es de código del cliente, antes de cualquier consulta. Poner una palanca inventada sería la
palanca falsa que el repositorio prohíbe.

**2. El arreglo es una línea, y es de su autor.** El propio proyecto ya usa el patrón bueno en otro
sitio (`ObjectsPerspective`): **capturar `Registry.getSession()` en el hilo de interfaz y usar esa
sesión dentro del Job**. Se lleva a `netxms/netxms` como informe con la traza y la línea —`AgentExplorer.java:203`
(y `:304`)—, que sigue sin corregir en 7.0.4, 7.0.5 y master.

**3. La salida que sí abre el Agent Explorer hoy es la consola de escritorio (nxmc SWT).** Por el
código, su `Registry.getSession()` es un campo estático y no pasa por `RWT.getUISession(Display)`: el
mismo explorador que revienta en la web abre en la de escritorio (es lo que reporta el *issue* #3390
para su caso). El precio es el de siempre (ADR 0023): no es web, y NetXMS no la publica para aarch64.
La consola web nueva (Vue) todavía **no** tiene esta vista, así que hoy no es un relevo para esto.

**4. Parchear el WAR sería un parche binario de un artefacto ajeno, y no se hace.** Es técnicamente
posible (el motor ya baja y verifica el WAR; podría reescribir una clase), pero es frágil, rompe la
verificación por `sha256` y ata el motor a los entresijos de un tercero. Se rechaza.

## Consecuencias

- `netlabs.yml` y el motor quedan **exactamente como estaban**: este ADR no cambia una línea de
  configuración ni de código, y lo dice para que nadie lo busque.
- La pregunta «¿por qué revienta el Agent Explorer?» tiene **una respuesta con evidencia** —es la
  consola web, en el `Display` que RWT exige— en vez de una supuesta falta de descripciones de agente.
- Queda escrito el criterio: **si algún día NetXMS corrige `AgentExplorer` y publica un WAR nuevo, la
  palanca del motor es subir la versión del WAR** (`a_bootstrap`) y su `sha256`; hasta entonces, no hay
  nada que declarar. Y subir versión y huella **no basta por sí solo**: la descarga lleva `creates:`
  apuntando al propio WAR (`/var/lib/tomcat11/webapps/nxmc.war`), y `linux_ops` omite un comando
  mientras su marca exista —la marca es el fichero—, así que un `apply` con la versión nueva deja la
  consola vieja en su sitio sin bajar la nueva. Para sustituirla hay que borrar antes el WAR instalado
  y la copia desempaquetada que Tomcat deja en `webapps/nxmc/`: al desaparecer la marca, el siguiente
  `apply` descarga el WAR nuevo, comprueba su `sha256` y sólo entonces lo mueve a su sitio. Sin ese
  borrado, el operador aplica la declaración nueva y sigue mirando la consola defectuosa.

## No confundir con «Access denied»

Hay **otro** aviso que también sale en el Agent Explorer y que **no** es éste: «Cannot load effective
agent configuration: Access denied». Aquél es un **acceso denegado del propio agente** —sólo contesta
la lectura de su configuración a un servidor maestro— y se arregla en el motor, no en la consola. Está
medido y decidido en el **ADR 0035**. Si el aviso dice «display must not be null», es este ADR; si dice
«Access denied», es el 0035. No son el mismo fallo ni se arreglan en el mismo sitio.

## Adenda (29-nov-2026): el dueño decide arreglarlo igualmente

La decisión de arriba —**no tocar la consola**— era la correcta como ingeniería y se queda
escrita tal cual, porque el razonamiento no ha cambiado: el fallo es de código ajeno y el
parche es frágil. Lo que cambia es que **el dueño lo ha pedido expresamente** después de
volver a toparse con el aviso, y una frontera se sostiene mientras quien la fija la quiere
sostener. Así que se cruza, con el precio a la vista.

**Lo que se hace.** Se sirve el WAR del fabricante con **tres clases recompiladas** —el
`AgentExplorer` y sus dos `Job` anónimos— con el arreglo que el propio ADR dejó escrito:
la sesión se toma **en el hilo de interfaz**, antes de crear el `Job`, y se usa dentro. La
fuente, la receta de construcción y las huellas viven en `parches/nxmc-7.0.4/`,
y el artefacto se publica como adjunto de la versión `nxmc-7.0.4-parche-1` de este
repositorio. `labs/a_bootstrap` lo declara con su `sha256`, y lo comprueba **antes** de
moverlo a su sitio.

**Lo que se gana, y es todo lo que se gana.** El Agent Explorer de la consola web abre y
enseña los parámetros del agente. Nada más del laboratorio cambia.

**Lo que cuesta, sin adornos.**

- El motor deja de desplegar un artefacto del fabricante y pasa a desplegar **uno propio**.
  Quien audite el laboratorio ya no puede comprobar la huella contra la de NetXMS: tiene que
  fiarse de la de este repositorio (por eso `construye.sh` verifica primero el WAR oficial:
  la procedencia queda demostrable aunque el resultado no sea el oficial).
- **Está atado a la 7.0.4.** Cada subida de versión obliga a rehacer el parche o a retirarlo.
  Un WAR nuevo con las clases viejas no es una opción: se sustituyen por ruta, y las clases
  de otra versión no tienen por qué encajar con el resto.
- Si el proyecto publica su arreglo, **esto sobra**: se apunta `a_bootstrap` al WAR oficial
  nuevo con su huella, se borra `parches/` y esta adenda se cierra diciendo
  cuándo se retiró.

**Y un defecto de la versión anterior que esto corrige de paso.** La descarga llevaba
`creates:` apuntando al propio WAR, así que una consola ya desplegada **nunca** se sustituía:
la marca existía y el comando no se repetía —el propio ADR lo avisaba al final—. Ahora son
**dos pasos**, porque el motor decide «¿hace falta?» por la existencia de una marca y una
sola mentiría en uno de los dos sentidos:

1. **que haya WAR** — su marca es el propio fichero, como estaba: si alguien lo borra, el
   `apply` siguiente lo vuelve a bajar. Con sólo la marca del parche, un WAR borrado no
   volvería nunca y la consola se quedaría muerta con la marca puesta, que es peor que no
   tener parche;
2. **que el WAR sea el nuestro** — su marca es del parche (`.nxmc-parche-1`), así que una
   consola ya desplegada con el WAR del fabricante converge en el `apply` siguiente y una
   ya parcheada no se toca.

Y como la marca lleva la versión del parche, el día que haya que rehacerlo la marca es otra
y vuelve a correr.
