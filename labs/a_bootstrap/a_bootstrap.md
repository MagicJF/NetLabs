# Laboratorio `a_bootstrap`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## a_bootstrap

Tipo: control (servicio persistente del sitio, sin topología).
Red: `vmbr30` (`10.30.0.0/16`), la de gestión.

### Nodes

| role | type | stage | address | resources |
| --- | --- | --- | --- | --- |
| `netxms` | control | 1 | management (derived) | — |

Configured areas: `commands`, `files`, `packages`, `repositories`, `services`.

<!-- netlabs:end -->

## Lo aprendido al ejecutarlo

- **El pool se llama como el laboratorio.** La API de Proxmox exige que el nombre
  de un pool empiece por letra, y de ahí que este laboratorio se llame `a_bootstrap`
  y no `00_bootstrap`: un nombre para el laboratorio, la carpeta y el pool, en vez
  de un nombre y un prefijo. El invitado de gestión vive ahí.
- **El servidor no arranca sin esquema.** Con la base de datos vacía sale con
  `status=3/NOTIMPLEMENTED` y se queda en bucle de reinicio. `nxdbmgr init`
  crea el esquema una sola vez y deja una marca en disco; la marca es lo que
  hace que el segundo `apply` no repita el comando.
- **`nxdbmgr init` imprime la contraseña de `admin` una sola vez.** No se
  vuelve a mostrar: si se pierde, hay que recrear la base de datos. La
  contraseña generada no se guarda en el repositorio.
- **El Web API escucha sólo en loopback** (`127.0.0.1:8000`), así que no se
  alcanza desde fuera del invitado. La consola web (`nxmc`) es un WAR de
  Jakarta Servlet y no viene con el paquete `netxms-server`: sin contenedor no
  hay interfaz web, sólo el servidor en `4701` y el API REST.
- **La consola se despliega como WAR, no como paquete.** `tomcat11` sí está en
  trixie, pero el WAR se descarga de `netxms.com` (53 MB) y se suelta en
  `/var/lib/tomcat11/webapps/`. El comando lleva `creates` apuntando al propio
  WAR: se baja una vez y el segundo `apply` no lo repite.
- **La consola necesita saber a qué servidor hablar.** Sin
  `/usr/share/tomcat11/lib/nxmc.properties` (`server=127.0.0.1`) no arranca la
  aplicación. Es el classpath común de Tomcat, no el directorio del WAR.
- **El canal SSH de la consola se paga en el registro del equipo.** Con
  `SubAgent=ssh` el agente abre la sesión y la mantiene —medido: `ss` la enseña
  colgada de `nxagentd` hacia `10.30.0.122`, `.123` y `.124`—, y al identificar
  el aparato la vista le manda un `version` de estilo Cisco, que RouterOS no
  conoce: una línea `script,error,debug (ssh-cmd:admin@10.30.0.103) bad command
  name version` por equipo y hora. No es un fallo del canal: la sesión autentica
  y sigue abierta, y la terminal de la consola funciona. Tampoco llega a alarma
  ni al móvil, porque la línea no casa con el parser (`^firewall,info`). Se deja
  dicho aquí para que nadie lo confunda con un rechazo ni apague el subagente
  creyendo que arregla algo: sin él la terminal contesta «Unknown command».
- **El orden importa y no es cosmético.** Los ficheros se escriben antes que
  los comandos: `nxdbmgr init` lee `/etc/netxmsd.conf` para saber dónde está
  la base de datos. Con el orden inverso funcionó por casualidad —el fichero
  ya estaba de un `apply` anterior— y habría fallado en una máquina nueva.
- **`nxdbmgr set-user-password` lee la clave de `/dev/tty`, no de la entrada
  estándar.** Con `printf ... | nxdbmgr set-user-password admin` contesta
  `Cannot read password`; con `script` los dos prompts se pisan y sale
  `Passwords do not match`. La base de datos además está bloqueada mientras el
  servidor corre. El ayudante `/usr/local/sbin/netlabs-netxms-password` da un
  pseudo-terminal, para el servidor antes y lo vuelve a arrancar; la clave
  entra por `stdin` y nunca por la línea de órdenes.
- **La marca de una credencial se escribe con `&&` en la misma línea.** Puesto
  en una línea nueva, `sh` lo lee como principio de instrucción y aborta con
  `Syntax error: && unexpected`: el comando se aplica pero la marca no queda, y
  el siguiente `apply` lo repite para siempre.
- **La clave del administrador vive en `secrets.yml`**, en
  `credenciales.netxms`, y el laboratorio sólo la referencia por su nombre
  (`secret: netxms`). La marca guarda el sha256 de la clave **y de la línea de
  órdenes**: si cambia la clave en `secrets.yml` o la línea en el laboratorio, el
  siguiente `apply` la aplica; si no, no escribe nada.
- **La alarma del cortafuegos es del sitio, y se escribe por el API.** El motor deja la plantilla
  del evento, la regla del parser `^firewall,info (.+)$` y la regla de la política
  `NETLABS_FW_%i` por las rutas del API del servicio (`/v1/event-templates`,
  `/v1/log-parsers/syslog`, `/v1/event-processing-policy/chains/0`), leyendo antes y escribiendo
  sólo la diferencia —sin parar el servidor—. Al principio se hizo escribiendo en la base con el
  servidor parado, porque se midieron tres rutas con otros nombres y se concluyó mal que el API
  no lo exponía; el ADR 0064 corrige la medida y retira los ayudantes. Medido: el rechazo del
  08-dic a las 10:53:30 aparece como evento y como alarma 1274 sobre `rte1`.
- **El aviso al móvil es del sitio, y el bot es otro bot.** El motor deja el canal
  `netlabs-telegram` (driver Telegram, `/v1/notification-channels`) y la acción
  `netlabs-avisa-telegram` (`/v1/server-actions`) colgada de la regla de alarma, con el mensaje
  `%n — %m`. El destinatario se declara en `netlabs.yml` (`observabilidad.aviso.destinatario`) y
  el token en `secrets.yml` (`credenciales.netxms_telegram`); ninguno de los dos se escribe en el
  repositorio, y el token viaja por la entrada estándar. Sin destinatario no hay canal: la alarma
  se queda y no se da de alta un bot que fallaría con 401. Medido: un rechazo del 08-dic a las
  16:34 dejó **dos** filas en `notification_log` con `success=1` hacia `1611009098` y el móvil las
  recibió.
- **El aviso no repite sin motivo.** `snooze_time = 900` con clave de bloqueo por equipo
  (`netlabs_fw_%i`). Van juntos porque en esta versión el `snooze` sin `blocking_timer_key` no
  bloquea nada (leído en `epp.cpp`). Medido: cinco pings seguidos → **una** notificación.
- **Cambiar el ayudante no lo vuelve a ejecutar.** Su marca guarda la huella del token; si se
  toca el guion y no la clave, hay que borrar `/var/lib/netxms/netlabs-avisa` y volver a aplicar.
  Es el mismo trato que la marca de la alarma (`creates`), y está dicho aquí para no buscarlo.
- **La vista usa un bot propio, no el del agente.** El driver Telegram lee las actualizaciones
  del bot; con el mismo token que Hermes, la vista se comería los mensajes del agente. Y un bot
  no puede iniciar la conversación: quien recibe tiene que haberle escrito antes.
- **El proveedor de IA se declara, y su clave no se escribe.** `netxmsd.conf`
  lleva `[AI]` con `DefaultProvider = openrouter` y el modelo del motor
  (`deepseek/deepseek-v4.1-flash-1017`, comprobado en el catálogo del
  proveedor). La clave está en `secrets.yml` (`credenciales.netxms_ia`) y el
  fichero la pide con `content_secret`: el motor sustituye la marca y manda el
  contenido por la entrada estándar. Medido: el registro del servidor carga el
  proveedor al arrancar y el proveedor responde 200 con ese modelo.
- **Un reintento del API tras releer la configuración.** El `try-restart` de
  `netxmsd.conf` deja el API sin escuchar unos segundos, y entrar en ese hueco
  daba «Connection refused» y paraba el `apply` por una carrera. La puerta del
  API espera ahora con tope (30 × 2 s) a que conteste antes de entrar.
- **El 502 era del proxy, no del invitado.** Caddy apuntaba a
  `10.10.10.254:8080`, una dirección que ya no responde. Se cambió a
  `10.30.0.103:8080` (el invitado de gestión) con copia de seguridad del
  `Caddyfile`; el cambio vive fuera del repositorio, en el contenedor de Caddy.
  La consola responde en `https://netxms.matadepera.eu/nxmc/`.
- **La consola la publica un Caddy de dentro del VPS, no el túnel.** La ruta que
  usa el dueño es `netxms.matadepera.eu` → por DNS a la IP del VPS (`54.36.168.83`)
  → el Caddy del invitado `caddy` del VPS en su `443` → `reverse_proxy
  http://10.30.0.103:8080` (el Tomcat del invitado de gestión) → la consola. El
  nombre **no** resuelve a casa, así que el túnel inverso no participa en esa ruta.
- **El `443` del invitado no escucha: el túnel publicaba un puerto muerto.** El
  reenvío era `-R 8443:localhost:443`, pero la consola escucha en el `8080` y en el
  `443` no hay nada (`ss -ltn` dentro del invitado lo confirma). El `8443` del nodo
  de control escuchaba, pero cada visita moría con `connection reset by peer`.
  Ahora el reenvío apunta al `8080`, el puerto real de la consola; y un invitado que
  quedó con el guion viejo se corrige al repetir `apply --site`, que lo deja al día
  por el camino ya abierto. El porqué está junto al guion, en
  `deployment_engine/tools/site_console.py`, que es donde se lee.
- **Una regla del parser se reconoce por su `guid`, y se sustituye.** Antes sólo se
  insertaba si faltaba: cambiar la expresión dejaba la vieja puesta y el `apply` decía «en
  verde» sobre una regla que ya no era la del motor. Medido: tres `apply` seguidos dieron
  «sin cambios» mientras el parser seguía leyendo `^firewall,info (.+)$`. Ahora la regla se
  busca por su `guid` y se cambia por la que dice el motor; repetirlo sigue sin escribir nada.
- **El `log-prefix` de RouterOS cabe en 31 caracteres y no avisa.** Medido en el RB5009 de
  `m`: pedir 32 guarda 31, pedir 64 guarda 31 igual, y ninguna de las dos contesta con error.
  El motor lo deriva del comentario de la regla —o del `name` que el laboratorio declare— y
  corta en un guion: `the server does not reach into the office` →
  `the-server-does-not-reach`. Es lo que convierte un «rechazo de 10.112.0.11 a 10.111.10.21»
  en «esto lo tira la regla tal», sin que quien lee el móvil tenga que abrir el filtro.
- **Los grupos de la expresión son los parámetros del evento, en orden.** El mensaje de la
  plantilla compone `%1..%9` y un `%n` sin su grupo deja un hueco mudo en el aviso, mientras
  que un grupo de más es un campo que nadie lee. La prueba compara las dos listas, no la una
  contra la otra a ojo.
