# 0030 — El túnel del invitado de gestión publica también el `4701` (el protocolo de la vista)

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** `netlabs.yml` → `management.tunnel`; el guion que `deployment_engine/tools/site_console.py`
deja escrito dentro del invitado; la línea de `authorized_keys` que arma el punto de entrada `netlabs`;
y la forma de mirar la vista de NetXMS. No cambia el camino del motor (sigue siendo el `2210`) ni lo
que se despliega.

## El problema

La vista de NetXMS se mira de dos maneras: la **consola web** (el `.war` que sirve Tomcat **en el
`8080` del invitado** y que el túnel publica en el `8443` del nodo de control —el `8080` es el puerto
real de la consola; ADR 0031—) y el **cliente de escritorio** (`nxmc`). El **Agent Explorer** de
la consola web —el árbol de agentes— **está roto por un defecto de NetXMS**, no por esta instalación
(ADR 0029, PR abierto). Mientras siga roto, la salida es **el cliente de escritorio**, y hoy ese cliente
**no se puede alcanzar** desde fuera sin dar **dos saltos SSH a mano**.

La razón es que el túnel inverso que ya existe publica el SSH del invitado (`2210`) y su consola web
(que escucha en el `8080` del invitado y se publica en el `8443` del nodo de control; ADR 0031), pero
**no** el puerto por el que habla el protocolo propio de la vista. Ese puerto es el
`4701`, y por él conectan **las dos** vías: lo dice la documentación oficial de NetXMS —
*«4701 | TCP | Management client connections (desktop client and web management console)»*.

## La decisión

**1. Se declara el puerto en el entorno, junto a los otros dos.** `netlabs.yml` → `management.tunnel`
gana `local_nxcp_port: 4701`. No es un número nuevo del laboratorio: es un puerto del sitio, como el
`2210` y el `8443`, y por eso vive donde ellos y no en `labs/`.

**2. El invitado lo publica por el mismo túnel.** `site_console.py` añade `-R {nxcp}:localhost:4701`
a los `-R` que ya emitía, derivando el puerto del entorno (nunca una constante). El destino es el
`4701` del invitado, que es donde `netxmsd` escucha NXCP.

**3. El nodo de control lo autoriza, o el túnel no sube.** El túnel es **inverso**: el invitado pide
escuchar en el nodo de control, y el `sshd` de allí sólo le deja abrir los puertos que declare su
`permitlisten` en `authorized_keys`. Se añade `permitlisten="4701"` a los otros dos, y la lista se
deriva del entorno en un solo sitio (la función `linea_autorizada` del punto de entrada) para que no
pueda separarse de lo que publica el invitado. Con `ExitOnForwardFailure`, un `-R` que el nodo rechace
**se lleva el túnel entero**, así que esto no es cosmético.

**4. El comentario del bloque dice la verdad.** Decía «el camino base es uno y no cambia». Con un
tercer puerto publicándose, eso ya no era exacto: ahora el comentario explica que son **tres**, qué
publica cada uno y por qué el `4701` (el cliente de escritorio mientras la web siga rota).

## Consecuencias

- `netlabs.yml`: campo `local_nxcp_port: 4701` y el comentario del bloque reescrito.
- `deployment_engine/tools/site_console.py`: el tercer `-R` en el guion del invitado.
- `netlabs`: `linea_autorizada` (nueva) arma el `permitlisten` de los tres puertos; `_clave_del_sitio`
  la usa.
- `deployment_engine/tests/test_site_console.py`: pruebas que miden que el guion y la autorización
  publican **los mismos** puertos (con puertos inventados, para que una constante escondida se caiga)
  y que el entorno de verdad declara el `4701`.
- `docs/diseno.md` §3.4: se dice cómo se abre el camino y qué tres puertos publica.
- **Lo que este ADR no cambia:** el camino del motor sigue siendo el `2210`; el `8443` sigue siendo el
  puerto por el que se publica la consola web (cuyo puerto real dentro del invitado es el `8080`, no el
  `443`; ADR 0031); ninguno de los dos se toca. Se **añade** un puerto, no se mueve ninguno.
- **Lo que hay que recordar al rehacer el invitado:** la clave del túnel autoriza exactamente estos
  tres puertos. Si algún día se publica un cuarto, tiene que entrar por la misma lista o el túnel
  subirá sin él.
