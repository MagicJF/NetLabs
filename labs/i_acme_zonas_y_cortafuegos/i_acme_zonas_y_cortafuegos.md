# Laboratorio `i_acme_zonas_y_cortafuegos`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## i_acme_zonas_y_cortafuegos
Address spaces: `198.18.0.0/24`, `10.89.0.0/30`, `10.89.0.4/30`, `10.90.0.0/24`, `10.82.0.0/16`

### Topología

![Plano de i_acme_zonas_y_cortafuegos](i_acme_zonas_y_cortafuegos-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `internet_ficticia` | `198.18.0.0/24` |
| `salida_wan` | `172.30.40.0/24` |
| `transito` | `10.89.0.0/30` |
| `paso_sede` | `10.89.0.4/30` |
| `dmz` | `10.90.0.0/24` |
| `nucleo` | `10.82.0.0/16` |
| `ventas` | `10.82.55.0/24` |
| `ingenieria` | `10.82.66.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rtp1` | router · RB5009UG+S+IN | 1 | `e1`→`internet_ficticia`, `e2`→`salida_wan` | management (derived) | — |
| `swc2` | switch · CRS310-8G+2S+IN | 1 | `e1`→`internet_ficticia`, `e2`→`internet_ficticia` | management (derived) | — |
| `fwe1` | firewall · RB5009UG+S+IN | 2 | `e1`→`transito`, `e2`→`paso_sede`, `e3`→`dmz` | management (derived) | — |
| `rte1` | router · RB5009UG+S+IN | 2 | `e1`→`internet_ficticia`, `e2`→`transito` | management (derived) | — |
| `fwi2` | firewall · RB5009UG+S+IN | 3 | `e1`→`dmz`, `e2`→`nucleo`, `e3`→`paso_sede` | management (derived) | — |
| `swc1` | switch · CRS310-8G+2S+IN | 4 | `e1`→`nucleo`, `e2`→`nucleo`, `e3`→`nucleo` | management (derived) | — |
| `swd1` | switch · CRS310-8G+2S+IN | 4 | `e1`→`dmz`, `e2`→`dmz`, `e3`→`dmz` | management (derived) | — |
| `rta1` | router · RB5009UG+S+IN | 5 | `e1`→`nucleo`, `e2`→`ventas` | management (derived) | — |
| `rta2` | router · RB5009UG+S+IN | 5 | `e1`→`nucleo`, `e2`→`ingenieria` | management (derived) | — |
| `svd1` | server | 5 | `dmz` | `10.90.0.10/24` | disk=4 |
| `swa1` | switch · CRS310-8G+2S+IN | 6 | `e1`→`ventas`, `e2`→`ventas`, `e3`→`ventas` | management (derived) | — |
| `swa2` | switch · CRS310-8G+2S+IN | 6 | `e1`→`ingenieria`, `e2`→`ingenieria`, `e3`→`ingenieria` | management (derived) | — |
| `svs1` | server | 7 | `ventas` | `10.82.55.10/24` | disk=4 |
| `svs2` | server | 7 | `ingenieria` | `10.82.66.10/24` | disk=4 |
| `wsp1` | workstation | 7 | `ventas` | from router (DHCP) | — |
| `wsp2` | workstation | 7 | `ingenieria` | from router (DHCP) | — |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `i_swc2e1_rtp1e1` | `swc2e1` (ether1) | `rtp1e1` (ether1) | `198.18.0.0/24` |
| `i_swc2e2_rte1e1` | `swc2e2` (ether2) | `rte1e1` (ether1) | `198.18.0.0/24` |
| `i_rte1e2_fwe1e1` | `rte1e2` (ether2) | `fwe1e1` (ether1) | `10.89.0.0/30` |
| `i_swc1e2_rta1e1` | `swc1e2` (ether2) | `rta1e1` (ether1) | `10.82.0.0/16` |
| `i_swc1e3_rta2e1` | `swc1e3` (ether3) | `rta2e1` (ether1) | `10.82.0.0/16` |
| `i_fwe1e3_swd1e1` | `fwe1e3` (ether3) | `swd1e1` (ether1) | `10.90.0.0/24` |
| `i_fwi2e1_swd1e2` | `fwi2e1` (ether1) | `swd1e2` (ether2) | `10.90.0.0/24` |
| `i_fwe1e2_fwi2e3` | `fwe1e2` (ether2) | `fwi2e3` (ether3) | `10.89.0.4/30` |
| `i_fwi2e2_swc1e1` | `fwi2e2` (ether2) | `swc1e1` (ether1) | `10.82.0.0/16` |
| `i_swd1e3_svd1e1` | `swd1e3` (ether3) | `svd1e1` (ether1) | `10.90.0.0/24` |
| `i_rta1e2_swa1e1` | `rta1e2` (ether2) | `swa1e1` (ether1) | `10.82.55.0/24` |
| `i_swa1e2_wsp1e1` | `swa1e2` (ether2) | `wsp1e1` (ether1) | `10.82.55.0/24` |
| `i_swa1e3_svs1e1` | `swa1e3` (ether3) | `svs1e1` (ether1) | `10.82.55.0/24` |
| `i_rta2e2_swa2e1` | `rta2e2` (ether2) | `swa2e1` (ether1) | `10.82.66.0/24` |
| `i_swa2e2_wsp2e1` | `swa2e2` (ether2) | `wsp2e1` (ether1) | `10.82.66.0/24` |
| `i_swa2e3_svs2e1` | `swa2e3` (ether3) | `svs2e1` (ether1) | `10.82.66.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `dns`, `files`, `firewall`, `nat`, `packages`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## Lo que se aprendió ejecutándolo

**La DMZ es un tramo, no un apéndice.** La primera versión colgaba la DMZ de una
tercera pata del cortafuegos de perímetro: dos cortafuegos, sí, pero en serie y con la
sede y la web colgando del mismo aparato. Se cambió a subred filtrada —la DMZ entre el
cortafuegos exterior (`fwe1`) y el interior (`fwi2`)— porque es la forma que enseña lo
que el laboratorio quiere enseñar: comprometer el aparato de fuera deja al atacante en
una zona intermedia, y la sede sigue al otro lado de un aparato que no ha visto.

**El precio se paga en una regla y se escribe.** En un tramo con dos routers, el
servidor elige una puerta —la de `fwe1`, la primera dirección de su red— y sus
respuestas salen siempre por ahí. Cuando la petición la inicia la sede, el `SYN` cruza
`fwi2` y llega a la web por el cable de la DMZ: `fwe1` no lo ve. La vuelta sale por la
puerta de la web y llega a `fwe1` sin estado previo, así que hay que devolverla
(`in dmz, out paso_sede`, y sólo desde la dirección de la web). Quien impide que la DMZ
inicie hacia la sede es `fwi2`, que no tiene regla para ello. Un laboratorio que
escondiera esta regla estaría enseñando una arquitectura que no funciona.

**Un tramo compartido no sirve para decidir por dirección.** La primera versión de esta
subred filtrada dejaba a la sede salir al mundo cruzando el mismo cable que la web, y
`fwe1` aceptaba «lo que venga de 10.82.0.0/16»: en un tramo donde también hay un
servidor expuesto, esa dirección no prueba nada —el servidor puede decir que es un
puesto—. Se añadió `paso_sede`, un cable directo entre los dos cortafuegos: la sede sale
por ahí, en esa pata sólo está `fwi2`, y la DMZ se queda con lo que debe estar en ella.
La regla no cambió de forma; cambió el cable que la hace verdad (ADR 0054).

**La vuelta del pie descuadraba el plano.** Una caja con un aparato apoyado en su borde
—la DMZ entre los dos cortafuegos— no es una red con equipos dentro, es un tramo entre
dos; medirla con la cinta de los departamentos rompía la prueba del pie a plomo. Y en
una banda, el nombre del equipo se escribe arriba o abajo: a los lados lo cruza el cable
que entra.
