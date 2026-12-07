# Laboratorio `l_tiempos_de_alta`

El banco de medidas del alta: seis puestos Linux iguales —tres con el agente de
la vista, tres sin—, un switch que los cuelga y un router que les da dirección.
Lo que se mide es el `apply` en frío entero —el tiempo total de convergencia—; lo
que esa cifra incluye, y lo que no, está debajo de la tabla.

La tabla se genera con `./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## l_tiempos_de_alta
Address spaces: `10.100.0.0/16`

### Topología

![Plano de l_tiempos_de_alta](l_tiempos_de_alta-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `banco` | `10.100.1.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router | 1 | `banco` | management (derived) | cores=2, disk=1, memory=512 |
| `swc1` | switch | 2 | `banco`, `banco`, `banco`, `banco`, `banco`, `banco`, `banco` | management (derived) | cores=2, disk=1, memory=512 |
| `wsp1` | workstation | 3 | `banco` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp2` | workstation | 3 | `banco` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp3` | workstation | 3 | `banco` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp4` | workstation | 3 | `banco` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp5` | workstation | 3 | `banco` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp6` | workstation | 3 | `banco` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `l_rte1e1_swc1e1` | `rte1e1` (ether1) | `swc1e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e2_wsp1e1` | `swc1e2` (ether2) | `wsp1e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e3_wsp2e1` | `swc1e3` (ether3) | `wsp2e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e4_wsp3e1` | `swc1e4` (ether4) | `wsp3e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e5_wsp4e1` | `swc1e5` (ether5) | `wsp4e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e6_wsp5e1` | `swc1e6` (ether6) | `wsp5e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e7_wsp6e1` | `swc1e7` (ether7) | `wsp6e1` (ether1) | `10.100.1.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## Lo que la cifra mide

El `apply` en frío se cronometra entero, y ese total es el número del banco: el **tiempo
de convergencia** de seis puestos Linux y sus dos equipos de red, que es lo que cuesta
tener el laboratorio desplegado y mirado, no lo que cuesta crear seis invitados.

La diferencia entre los dos grupos de puestos no es el coste de instalar el agente. Un
puesto con el área `agente` encendida paga dos cosas: la instalación que hace su interior
y la espera, con tope, a que pase el *poll* de configuración de la vista —de fábrica, una
hora— para que la ficha lo sondee por dentro. El motor no da por desplegado un agente que
la vista no ve: esa espera agotada es un fallo del `apply`, así que viaja en el mismo
total. Restar los dos grupos da lo que cuesta pasar de un puesto sin agente a uno con
agente puesto **y visto**; para la instalación sola hay que cronometrar el paso del
interior del invitado, que es otro banco.
