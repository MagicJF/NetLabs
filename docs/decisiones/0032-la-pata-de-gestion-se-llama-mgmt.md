# 0032 — La pata de gestión se llama `mgmt`, y el recuadro del puerto enseña el ifIndex

**Fecha:** 29 de noviembre de 2026
**Estado:** sustituida por la [0049](0049-la-gestion-conserva-el-nombre-de-su-panel.md)
**Ámbito:** el nombre de la pata de gestión de un equipo de red en RouterOS (la que lleva la
dirección derivada del vmid y por la que entra el motor), y —de paso— por qué el recuadro de cada
boca en la vista (NetXMS) enseña el `ifIndex` del equipo y no el número de la boca física, y por qué
eso no se puede cambiar sin tocar el cliente.

## El problema

Un equipo de red nace con tantas patas como redes declara el laboratorio **más una**: la de gestión,
**siempre la última** (`converge.management_interface`). El motor las nombra como las nombra el CHR
de fábrica —`ether1`…`ether{N}`— y pone la dirección de gestión en la última (`bootstrap_script`).
El dueño pide dos cosas:

1. Que esa pata se llame **`mgmt`** y se explique sola, en vez de un `ether{N}` que hay que contar.
2. Que la numeración del recuadro de puerto de la vista **coincida con la boca física**, o —si no se
   puede— que quede dicho por qué, porque hoy el quinto recuadro de un switch enseña un número que no
   es el que uno cuenta con el dedo.

## La averiguación

**1. Renombrar la pata de gestión no corta el acceso.** La dirección de gestión cuelga de la
**interfaz**, no de su nombre: RouterOS la reapunta sola al renombrar. Medido en vivo contra `swa2`
(10.30.0.159, CHR 7.25.1) con el REST del propio equipo:

    PATCH /rest/interface/*6  {"name":"mgmt"}   → 200
    /rest/ip/address                            → 10.30.0.159/16 -> mgmt   (antes -> ether5)
    GET  /rest/system/identity                  → 200                     (el acceso sigue)

El `default-name` **se conserva** tras la renombrada (`{"name":"mgmt","default-name":"ether5"}`):
es la marca que sobrevive y la que permite reconocer la pata en la segunda pasada sin adivinar.

**2. El recuadro del puerto enseña el `ifIndex`, no el número de la boca.** El cliente (nxmc,
`SlotViewWidget`) dibuja el número con `Integer.toString(p.getPort())`, y `PortInfo.getPort()` es
`iface.getPort()`, que en el servidor es el **puerto de la ubicación física** de la interfaz
(`phy_port`). Para un RouterOS, quien pone ese puerto es el driver `MIKROTIK` del servidor
(`src/server/drivers/mikrotik/mikrotik.cpp`), que para **cada** interfaz ethernet escribe
`iface->setPhysicalLocation(0, 1, 0, iface->index)`: chassis 0, módulo 1, pic 0 y **puerto =
`ifIndex`**. No hay más: el número es el `ifIndex` del equipo.

**3. El `ifIndex` va corrido uno por la `lo` de RouterOS, y la `lo` no se puede quitar.** RouterOS
expone desde 2024, como parte de su VRF `main`, una interfaz interna `lo` (tipo `loopback`,
`vrf=main`); ocupa el `ifIndex` 1 y empuja a `ether1`…`ether5` a 2…6. Medido: `ifDescr.1 = lo`,
`ifDescr.2..6 = ether1..ether5`, `dot1dBasePortIfIndex.1..4 = 2..5`. La `lo` **no la crea el motor**
(no aparece en `bootstrap_script` ni en ninguna tarea) y **no es gestionable**: `GET
/rest/interface/lo` responde, pero `PATCH … {"disabled":"yes"}` da **HTTP 400 «missing or invalid
resource identifier»** —no es un recurso escribible—, así que ni se renombra ni se apaga. Su posición
en el orden, por tanto, **no es algo que el motor pueda decidir**.

**4. `port_numbering_scheme` no es una palanca sobre el número.** Es un campo por nodo
(`nodes.port_numbering_scheme`, que el API expone y acepta en el `PATCH` del objeto) que el cliente
usa **sólo para repartir los recuadros** en el panel: `SlotViewWidget.createPortCalculator` elige,
según ese valor, uno de cuatro `PortCalculator` (arriba-abajo vs. izquierda-derecha). No cambia el
número que se dibuja —ése sale de `p.getPort()`, o sea del `ifIndex`—, y por eso ponerlo a otro valor
no arregla nada: recoloca las cajas, no las renumera.

**5. La única vía que quedaría es parchear el cliente, y se descarta.** Para que el recuadro enseñara
la boca física habría que cambiar lo que el servidor pone en `phy_port` (que es del driver) o lo que
el cliente dibuja (que es del cliente). Ninguna de las dos es una palanca declarativa del motor, y el
cliente no se toca.

## La decisión

**1. La pata de gestión se renombra a `mgmt`, declarativamente, en el mismo sitio que el nombre del
equipo.** `converge.ros_ops` emite, si aún no se llama así, un `PATCH /rest/interface/{id}
{"name":"mgmt"}`, **antes** del corte de las áreas declaradas —igual que la identidad del router—,
porque un switch con `configure: {}` también tiene pata de gestión y también debe llamarse `mgmt`. Se
reconoce por su **`default-name`** (`ether{N}`, el nombre de fábrica que sobrevive a la renombrada);
una lectura que no lo exponga **no se adivina** y no escribe nada. La segunda pasada no vuelve a
tocar nada: el nombre ya es `mgmt` y no hay llamada.

**2. Renombrar no mueve la dirección, y por eso el orden no arriesga el acceso.** La renombrada vive
junto a la identidad y no toca ninguna llamada más: ninguna referencia a `ether{N}` es la de gestión
—las de laboratorio, la del puente y las direcciones, son `ether1..ether{len(networks)}`—. Como la
dirección cuelga de la interfaz, el motor sigue entrando por su dirección de siempre después del
cambio (medido, punto 1 de la averiguación). No hace falta renombrar antes de tocar la dirección ni
después: la renombrada no la toca.

**3. La numeración del recuadro no se fuerza.** El número es el `ifIndex` del equipo, el `ifIndex`
va corrido por una `lo` que RouterOS no deja quitar, y `port_numbering_scheme` sólo reparte las
cajas. No hay palanca limpia; se descarta parchear el cliente. Queda escrito en el laboratorio, que
es donde se mira el quinto recuadro.

## Consecuencias

- El quinto recuadro de un switch deja de ser un número anónimo: **la interfaz se llama `mgmt`**, y
  eso —el nombre— es lo que aclara que esa boca es la de gestión y no una pata de laboratorio. El
  rótulo de la ranura (`0/1`, chassis/módulo) y el número del recuadro siguen siendo del equipo.
- **El número del recuadro es el `ifIndex`**, y con una `lo` en el 1, `etherN` enseña `N+1`. No es
  un error del motor ni del plano ni de la vista: es cómo numera el driver `MIKROTIK` del servidor,
  sobre el `ifIndex` que asigna RouterOS.
- Si una versión futura de RouterOS deja de exponer la `lo`, o NetXMS deja de numerar por `ifIndex`,
  se revisa: no hay nada del motor atado a ese número, sólo la expectativa del que mira.
- La renombrada es una llamada más del `apply` la primera vez y **ninguna** la segunda: la
  convergencia idempotente no se rompe.

## Ver también

- `docs/decisiones/0019-la-observabilidad-por-partes.md` — la vista y su reparto.
- `docs/decisiones/0026-la-topologia-la-dice-la-tabla-del-puente.md` — lo que la vista ve por SNMP.
- `docs/diseno.md` §4.4 (las áreas de RouterOS) y §7.
- `deployment_engine/tools/converge.py` — `management_interface`, `_pata_gestion_ops`, `ROS_READS`.
