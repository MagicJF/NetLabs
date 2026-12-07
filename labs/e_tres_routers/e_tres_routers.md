# Laboratorio `e_tres_routers`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## e_tres_routers
Address spaces: `10.48.0.0/16`

### Topología

![Plano de e_tres_routers](e_tres_routers-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `nucleo` | `10.48.0.0/20` |
| `ventas` | `10.48.11.0/24` |
| `almacen` | `10.48.12.0/24` |
| `taller` | `10.48.13.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `swc1` | switch | 1 | `nucleo`, `nucleo`, `nucleo` | management (derived) | cores=1, disk=1, memory=256 |
| `rta1` | router | 2 | `nucleo`, `ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `rta2` | router | 2 | `nucleo`, `almacen` | management (derived) | cores=1, disk=1, memory=256 |
| `rta3` | router | 2 | `nucleo`, `taller` | management (derived) | cores=1, disk=1, memory=256 |
| `swa1` | switch | 3 | `ventas`, `ventas`, `ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `swa2` | switch | 3 | `almacen`, `almacen`, `almacen` | management (derived) | cores=1, disk=1, memory=256 |
| `swa3` | switch | 3 | `taller`, `taller`, `taller` | management (derived) | cores=1, disk=1, memory=256 |
| `wsp1` | workstation | 4 | `ventas` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp2` | workstation | 4 | `almacen` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp3` | workstation | 4 | `taller` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp4` | workstation | 4 | `ventas` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp5` | workstation | 4 | `almacen` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp6` | workstation | 4 | `taller` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `e_swc1e1_rta1e1` | `swc1e1` (ether1) | `rta1e1` (ether1) | `10.48.0.0/20` |
| `e_swc1e2_rta2e1` | `swc1e2` (ether2) | `rta2e1` (ether1) | `10.48.0.0/20` |
| `e_swc1e3_rta3e1` | `swc1e3` (ether3) | `rta3e1` (ether1) | `10.48.0.0/20` |
| `e_rta1e2_swa1e1` | `rta1e2` (ether2) | `swa1e1` (ether1) | `10.48.11.0/24` |
| `e_rta2e2_swa2e1` | `rta2e2` (ether2) | `swa2e1` (ether1) | `10.48.12.0/24` |
| `e_rta3e2_swa3e1` | `rta3e2` (ether2) | `swa3e1` (ether1) | `10.48.13.0/24` |
| `e_swa1e2_wsp1e1` | `swa1e2` (ether2) | `wsp1e1` (ether1) | `10.48.11.0/24` |
| `e_swa1e3_wsp4e1` | `swa1e3` (ether3) | `wsp4e1` (ether1) | `10.48.11.0/24` |
| `e_swa2e2_wsp2e1` | `swa2e2` (ether2) | `wsp2e1` (ether1) | `10.48.12.0/24` |
| `e_swa2e3_wsp5e1` | `swa2e3` (ether3) | `wsp5e1` (ether1) | `10.48.12.0/24` |
| `e_swa3e2_wsp3e1` | `swa3e2` (ether2) | `wsp3e1` (ether1) | `10.48.13.0/24` |
| `e_swa3e3_wsp6e1` | `swa3e3` (ether3) | `wsp6e1` (ether1) | `10.48.13.0/24` |

Configured areas: `addresses`, `dhcp_server`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->
