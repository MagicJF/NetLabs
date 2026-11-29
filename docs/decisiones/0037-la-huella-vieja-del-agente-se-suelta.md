# 0037 — La huella vieja del agente se suelta: un nodo ciego no pasa por bueno

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** la comprobación del agente de los nodos finales (`deployment_engine/tasks/netxms_agente.yml`)
y el registro de nodos de la vista (`deployment_engine/tools/converge.py`). Añade un ayudante al
invitado de gestión (`labs/a_bootstrap/a_bootstrap.yml`, junto al que cambia la clave) y no toca
`netlabs.yml` ni la declaración de ningún laboratorio.

## El problema

La tarde del 29 de noviembre de 2026, el mapa de `f_acme_cuatro_departamentos` amaneció con dos
equipos en naranja: `wsp2` y `svs2`. La vista contaba esto de ellos:

```
16:51:50 svs2 [93]  Agent ID changed from 88dc9895-… to a3c2e2d4-…
16:52:19 wsp2 [185] Agent TLS certificate fingerprint mismatch
                    (expected 7FD6FC16…, actual 9A5B4208…)
16:52:19 svs2 [185] Agent TLS certificate fingerprint mismatch
                    (expected 54028092…, actual 9EE9FE4E…)
16:52:30 wsp2 [9]   Node status changed to MAJOR
16:52:32 svs2 [9]   Node status changed to MAJOR
```

Los dos equipos estaban **vivos** —contestaban a ping y a SSH— y su agente, en marcha. Lo que
estaba roto era el canal: la vista fija (TOFU) la huella del certificado del agente en su primer
contacto (`SYS_AGENT_TLS_CERT_PINNED`, 184) y, cuando el invitado se rehace o el agente se
reinstala, el certificado es otro y la vista **rechaza** la conexión
(`SYS_AGENT_TLS_CERT_MISMATCH`, 185). Sin canal no hay CPU, ni memoria, ni disco, ni procesos: el
equipo queda MAJOR y en el mapa sale en naranja.

Y el `apply` no decía nada. La comprobación del agente miraba una sola cosa de la ficha del
equipo, `capabilities.isNativeAgent`, y esa casilla **se queda encendida para siempre** una vez que
la vista vio el agente alguna vez. Un nodo ciego pasaba por bueno en cada pasada: verde el
`apply`, naranja el mapa.

Y no todos los ciegos salen en naranja. Los cuatro puestos del mismo laboratorio (`wsp5` a `wsp8`)
llevaban con el canal rechazado desde el mediodía y su estado era **NORMAL**: lo único que
delataba el problema era que la vista seguía enseñando **las MAC de la máquina anterior** — de ahí
un `Duplicate MAC address found (… on wsp7/eth0, svs2/eth0)` que no existía en ningún cable: los
doce invitados del laboratorio tienen doce MAC distintas, comprobadas una a una en el hipervisor.
Un aviso desconcertante que era, en realidad, la huella de un canal muerto.

## La decisión

Se suelta la huella fijada y la vista vuelve a fijarla sola en el contacto siguiente. Es lo que
hace el botón «clear pinned certificate» de la consola; aquí lo hace el motor, sin que nadie
mire el mapa para enterarse.

**A quién se le mira** lo decide el motor, y son dos los motivos, porque con uno solo se escapan
la mitad de los afectados:

- la ficha la da la vista por **MAJOR o CRITICAL**, que es lo que se vio primero;
- **el invitado se ha rehecho en esta misma pasada**, que es el caso que se escapaba: cuatro
  puestos del laboratorio llevaban desde el mediodía en **NORMAL**, con el agente en marcha y el
  canal rechazado —`[185]` cada vez que la vista lo intentaba, a las 16:52, a las 17:34 y a las
  17:53— sin que su estado lo delatara. Su agente es nuevo por construcción, así que cualquier
  huella fijada antes es de un certificado que ya no existe: no hay nada que averiguar.

Un nodo sano de un invitado que no se ha tocado no produce ninguna operación, y el segundo
`apply` no escribe.

**A quién se le suelta** lo decide el invitado de gestión, que es quien tiene delante el registro
de eventos: sólo si el último fallo de huella de ese nodo es **más nuevo** que su última
comunicación buena con el agente. Con esa condición, un agente parado —que no ha fallado en la
huella— no se toca: soltar la fijación de un nodo que no ha cambiado de certificado sería abrir la
puerta a cualquiera que se ponga en su dirección. La huella se suelta porque el certificado es
nuevo, no porque el equipo esté callado.

El API de esta versión no sirve para esto, y se miró antes de descartarlo: el grupo `agent` del
OpenAPI de 7.0.4 (`PATCH /v1/objects/{id}/agent`) acepta puerto, proxy, secreto compartido,
cifrado, túnel, caché, compresión y el mapeo de certificado — **ni la huella ni el modo TLS**.
Por eso la escritura va por la base con el servicio parado (con el servidor en marcha la ficha
vive en memoria y volvería a escribir la vieja) y la decisión se toma donde están los datos, en
un ayudante del invitado: `/usr/local/sbin/netlabs-netxms-suelta-huella`.

## Por qué no las otras salidas

- **Dejar el modo TLS en «best effort» en todos los nodos del laboratorio.** Quitaría el aviso de
  hoy y también el de mañana, pero también cualquier comprobación de que el agente con el que se
  habla es el que se cree: en un laboratorio con direcciones que se reutilizan al rehacer
  invitados, eso es justo lo que la fijación evita.
- **Soltar la huella en cuanto el agente no conteste.** Es la mitad de información: un agente
  parado y un certificado nuevo se ven igual desde la ficha. El registro de eventos los distingue.
- **Darlo por documentado.** El ADR 0029 ya dejó escrito que hacía falta tocar el sitio donde
  pasaba; dejarlo en un aviso es lo que mantuvo el mapa en naranja sin que ningún `apply` se
  enterara.

## Qué se probó

- Quince pruebas (`deployment_engine/tests/test_huella_agente.py`): diez de la decisión del motor
  —nodo sano, MAJOR, CRITICAL, sin agente en la ficha, sin declarar agente, fuera de la vista, los
  dos nodos en una sola pasada, el invitado rehecho en verde, el rehecho sin agente y un `vmid`
  ajeno— y cinco del ayudante ejecutado tal cual, sacado de la declaración, contra una base de
  pruebas y un `systemctl` de mentira: suelta y para el servicio cuando toca, y no toca nada con
  un agente parado, con el fallo ya superado, sin huella fijada o sin ids.
- En la vista de verdad, el mismo caso que lo destapó: `wsp2` y `svs2` volvieron a NORMAL con la
  huella nueva (`9A5B4208…`, `9EE9FE4E…`) en el primer contacto tras soltarla; y los cuatro
  puestos que no lo delataban por el estado volvieron a hablar a las 18:24:25-27, con
  `Connectivity with native agent restored` y su huella nueva.

## Consecuencias

- Un invitado rehecho o un agente reinstalado dejan de dejar el equipo ciego: el `apply` suelta la
  huella y el canal se rehace solo. El precio es un reinicio del servicio de la vista, de
  segundos, y **sólo** cuando de verdad hay una huella que soltar.
- El nodo sigue en MAJOR hasta que la vista fija la huella nueva y el sondeo lo ve; el `apply` que
  suelta la huella no espera a que se recupere, porque esa espera ya la hace la pasada siguiente
  con la comprobación del agente.
- Queda abierto —y fuera de este ADR— que la ficha siga diciendo `isNativeAgent` para siempre:
  mientras la vista no exponga el estado del canal en el API, el motor sólo puede mirar el estado
  del equipo, que es lo que hace ahora.

## Referencias

- `SYS_AGENT_TLS_CERT_PINNED` (184) y `SYS_AGENT_TLS_CERT_MISMATCH` (185) en `event_cfg` de la vista.
- NetXMS, *Agent Tunnels* y *Agent Tunnel Reference* (7.0): fijación por TOFU y el botón de la
  consola para soltarla.
- ADR 0019 (la observabilidad por partes), ADR 0027 (los equipos de red no llevan agente),
  ADR 0029 (la consola web que revienta en el agente, no en la vista).
