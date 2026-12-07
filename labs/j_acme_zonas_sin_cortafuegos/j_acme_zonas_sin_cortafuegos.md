# Laboratorio `j_acme_zonas_sin_cortafuegos`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## j_acme_zonas_sin_cortafuegos
Address spaces: `198.19.0.0/24`, `10.92.0.0/16`

### Topología

![Plano de j_acme_zonas_sin_cortafuegos](j_acme_zonas_sin_cortafuegos-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `internet_ficticia` | `198.19.0.0/24` |
| `salida_wan` | `172.30.50.0/24` |
| `nucleo` | `10.92.0.0/16` |
| `ventas` | `10.92.55.0/24` |
| `ingenieria` | `10.92.66.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rtp1` | router · RB5009UG+S+IN | 1 | `e1`→`internet_ficticia`, `e2`→`salida_wan` | management (derived) | — |
| `swc2` | switch · CRS310-8G+2S+IN | 1 | `e1`→`internet_ficticia`, `e2`→`internet_ficticia` | management (derived) | — |
| `rte1` | router · RB5009UG+S+IN | 2 | `e1`→`internet_ficticia`, `e2`→`nucleo` | management (derived) | — |
| `swc1` | switch · CRS310-8G+2S+IN | 4 | `e1`→`nucleo`, `e3`→`nucleo`, `e4`→`nucleo` | management (derived) | — |
| `rta1` | router · RB5009UG+S+IN | 5 | `e1`→`nucleo`, `e2`→`ventas` | management (derived) | — |
| `rta2` | router · RB5009UG+S+IN | 5 | `e1`→`nucleo`, `e2`→`ingenieria` | management (derived) | — |
| `swa1` | switch · CRS310-8G+2S+IN | 6 | `e1`→`ventas`, `e2`→`ventas`, `e3`→`ventas`, `e4`→`ventas` | management (derived) | — |
| `swa2` | switch · CRS310-8G+2S+IN | 6 | `e1`→`ingenieria`, `e2`→`ingenieria`, `e3`→`ingenieria` | management (derived) | — |
| `svd1` | server | 7 | `ventas` | from router (DHCP) | disk=4 |
| `svs1` | server | 7 | `ventas` | `10.92.55.10/24` | disk=4 |
| `svs2` | server | 7 | `ingenieria` | `10.92.66.10/24` | disk=4 |
| `wsp1` | workstation | 7 | `ventas` | from router (DHCP) | — |
| `wsp2` | workstation | 7 | `ingenieria` | from router (DHCP) | — |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `j_swc2e1_rtp1e1` | `swc2e1` (ether1) | `rtp1e1` (ether1) | `198.19.0.0/24` |
| `j_swc2e2_rte1e1` | `swc2e2` (ether2) | `rte1e1` (ether1) | `198.19.0.0/24` |
| `j_rte1e2_swc1e1` | `rte1e2` (ether2) | `swc1e1` (ether1) | `10.92.0.0/16` |
| `j_swc1e4_rta2e1` | `swc1e4` (ether4) | `rta2e1` (ether1) | `10.92.0.0/16` |
| `j_swc1e3_rta1e1` | `swc1e3` (ether3) | `rta1e1` (ether1) | `10.92.0.0/16` |
| `j_rta1e2_swa1e1` | `rta1e2` (ether2) | `swa1e1` (ether1) | `10.92.55.0/24` |
| `j_swa1e4_svd1e1` | `swa1e4` (ether4) | `svd1e1` (ether1) | `10.92.55.0/24` |
| `j_swa1e2_wsp1e1` | `swa1e2` (ether2) | `wsp1e1` (ether1) | `10.92.55.0/24` |
| `j_swa1e3_svs1e1` | `swa1e3` (ether3) | `svs1e1` (ether1) | `10.92.55.0/24` |
| `j_rta2e2_swa2e1` | `rta2e2` (ether2) | `swa2e1` (ether1) | `10.92.66.0/24` |
| `j_swa2e2_wsp2e1` | `swa2e2` (ether2) | `wsp2e1` (ether1) | `10.92.66.0/24` |
| `j_swa2e3_svs2e1` | `swa2e3` (ether3) | `svs2e1` (ether1) | `10.92.66.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `dns`, `files`, `nat`, `packages`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->
