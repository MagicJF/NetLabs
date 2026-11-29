# 0031 — La consola web del invitado se publica en su puerto real (el `8080`), no en su `443`

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** `deployment_engine/tools/site_console.py` —el `-R` con el que el invitado de gestión
publica su consola—. **No** toca `netlabs.yml` (los puertos del nodo siguen siendo `2210`, `8443` y
`4701`), ni el camino del motor, ni lo que se despliega, ni la URL con la que el dueño entra.

## El problema

El túnel inverso del invitado de gestión publicaba su consola con
`-R {local_web_port}:localhost:443`: el `8443` del nodo de control reenviaba al **`443` del invitado**.
Pero la consola —el WAR `nxmc-7.0.4.war`— la sirve el **conector HTTP de Tomcat, en el `8080`**, y en
el `443` del invitado **no escucha nadie**: `ss -ltn` dentro del invitado no tiene `:443`. Medido: el
puerto del nodo escuchaba, pero cada visita moría con `Recv failure: Connection reset by peer` —el
reenvío apuntaba a un puerto donde nadie contesta—.

Ese `8443` **no está en la ruta por la que el dueño entra**. Esa ruta es otra y va por el VPS:

```
netxms.matadepera.eu  ──DNS──▶  54.36.168.83 (el VPS)
                                │
                                └─▶ LXC 101 `caddy` :443 (TLS, Caddy)
                                      reverse_proxy http://10.30.0.103:8080
                                      │
                                      └─▶ LXC 102 `netxms` :8080 (Tomcat) ──▶ nxmc-light.app
```

El nombre resuelve al **VPS**, y el Caddy **de dentro del VPS** reenvía al `8080` del invitado de
gestión, su puerto real. El `8443` del túnel no participa: nada en el nodo de control (este host)
consume ese `8443` —no hay Caddy ahí y el DNS no apunta a casa—. Por eso el `443` del reenvío era un
**resto muerto**: apuntaba al puerto equivocado y, además, nadie lo leía.

## La decisión

**El `-R` de la consola apunta al `8080` del invitado**, que es donde el WAR responde de verdad, con
la misma derivación del entorno que los otros `-R`. `local_web_port` sigue siendo el `8443`: es el
puerto que se publica **en el nodo de control**, no el del invitado. Así el puerto del túnel deja de
ser un resto muerto y pasa a cumplir lo que su nombre dice —publicar la consola—, y la premisa que ya
daba por hecha el ADR 0030 («el `8443` … su consola web») pasa a ser verdad en vez de creencia.

No se cambia el nombre del dominio, ni el valor `local_web_port`, ni el camino del motor (`2210`), ni
se añade ni se quita ningún puerto. Es una sola línea: el **destino** del reenvío.

## Consecuencias

- `deployment_engine/tools/site_console.py`: el `-R` de la consola pasa de `localhost:443` a
  `localhost:8080`, con el porqué escrito al lado.
- `deployment_engine/tests/test_tunel_de_la_consola.py`: prueba que mide que el `-R` de la consola
  apunta al `8080` (con puertos inventados, para que una constante escondida se caiga).
- `labs/a_bootstrap/a_bootstrap.md`: lo aprendido al ejecutar —que la consola la publica el proxy del
  VPS, no el túnel, y que el `443` del invitado no escucha— queda en la prosa del laboratorio.
- **Lo que hay que recordar al rehacer el invitado:** la consola escucha en el `8080`. Si algún día se
  le pone delante un terminador TLS dentro del invitado, ese será el puerto que el túnel tendrá que
  publicar, no el `443` a secas.
