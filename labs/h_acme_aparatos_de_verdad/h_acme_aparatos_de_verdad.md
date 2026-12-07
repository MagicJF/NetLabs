# Laboratorio `h_acme_aparatos_de_verdad`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## h_acme_aparatos_de_verdad
Address spaces: `10.80.0.0/16`, `10.81.0.0/16`, `192.0.2.0/24`

### Topología

![Plano de h_acme_aparatos_de_verdad](h_acme_aparatos_de_verdad-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `transito` | `192.0.2.0/24` |
| `salida_wan` | `172.30.30.0/24` |
| `ny` | `10.80.0.0/16` |
| `ny_ventas` | `10.80.55.0/24` |
| `ny_ingenieria` | `10.80.66.0/24` |
| `tk` | `10.81.0.0/16` |
| `tk_ventas` | `10.81.55.0/24` |
| `tk_ingenieria` | `10.81.66.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router · RB5009UG+S+IN | 1 | `e1`→`transito`, `e2`→`ny` | management (derived) | — |
| `rte2` | router · RB5009UG+S+IN | 1 | `e1`→`transito`, `e2`→`tk` | management (derived) | — |
| `rtp1` | router · RB5009UG+S+IN | 1 | `e1`→`transito`, `e2`→`salida_wan` | management (derived) | — |
| `swc3` | switch · CRS310-8G+2S+IN | 1 | `e1`→`transito`, `e2`→`transito`, `e3`→`transito` | management (derived) | — |
| `rta1` | router · RB5009UG+S+IN | 2 | `e1`→`ny`, `e2`→`ny_ventas` | management (derived) | — |
| `rta2` | router · RB5009UG+S+IN | 2 | `e1`→`ny`, `e2`→`ny_ingenieria` | management (derived) | — |
| `rta3` | router · RB5009UG+S+IN | 2 | `e1`→`tk`, `e2`→`tk_ventas` | management (derived) | — |
| `rta4` | router · RB5009UG+S+IN | 2 | `e1`→`tk`, `e2`→`tk_ingenieria` | management (derived) | — |
| `swc1` | switch · CRS310-8G+2S+IN | 2 | `e1`→`ny`, `e2`→`ny`, `e3`→`ny` | management (derived) | — |
| `swc2` | switch · CRS310-8G+2S+IN | 2 | `e1`→`tk`, `e2`→`tk`, `e3`→`tk` | management (derived) | — |
| `swa1` | switch · CRS310-8G+2S+IN | 3 | `e1`→`ny_ventas`, `e2`→`ny_ventas`, `e3`→`ny_ventas`, `e4`→`ny_ventas` | management (derived) | — |
| `swa2` | switch · CRS310-8G+2S+IN | 3 | `e1`→`ny_ingenieria`, `e2`→`ny_ingenieria`, `e3`→`ny_ingenieria`, `e4`→`ny_ingenieria` | management (derived) | — |
| `swa3` | switch · CRS310-8G+2S+IN | 3 | `e1`→`tk_ventas`, `e2`→`tk_ventas`, `e3`→`tk_ventas`, `e4`→`tk_ventas` | management (derived) | — |
| `swa4` | switch · CRS310-8G+2S+IN | 3 | `e1`→`tk_ingenieria`, `e2`→`tk_ingenieria`, `e3`→`tk_ingenieria`, `e4`→`tk_ingenieria` | management (derived) | — |
| `svs1` | server | 4 | `ny_ventas` | `10.80.55.10/24` | disk=4 |
| `svs2` | server | 4 | `ny_ingenieria` | `10.80.66.10/24` | disk=4 |
| `svs3` | server | 4 | `tk_ventas` | `10.81.55.10/24` | disk=4 |
| `svs4` | server | 4 | `tk_ingenieria` | `10.81.66.10/24` | disk=4 |
| `wsp1` | workstation | 4 | `ny_ventas` | from router (DHCP) | — |
| `wsp2` | workstation | 4 | `ny_ventas` | from router (DHCP) | — |
| `wsp3` | workstation | 4 | `ny_ingenieria` | from router (DHCP) | — |
| `wsp4` | workstation | 4 | `ny_ingenieria` | from router (DHCP) | — |
| `wsp5` | workstation | 4 | `tk_ventas` | from router (DHCP) | — |
| `wsp6` | workstation | 4 | `tk_ventas` | from router (DHCP) | — |
| `wsp7` | workstation | 4 | `tk_ingenieria` | from router (DHCP) | — |
| `wsp8` | workstation | 4 | `tk_ingenieria` | from router (DHCP) | — |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `h_swc3e1_rtp1e1` | `swc3e1` (ether1) | `rtp1e1` (ether1) | `192.0.2.0/24` |
| `h_swc3e2_rte1e1` | `swc3e2` (ether2) | `rte1e1` (ether1) | `192.0.2.0/24` |
| `h_swc3e3_rte2e1` | `swc3e3` (ether3) | `rte2e1` (ether1) | `192.0.2.0/24` |
| `h_rte1e2_swc1e1` | `rte1e2` (ether2) | `swc1e1` (ether1) | `10.80.0.0/16` |
| `h_swc1e2_rta1e1` | `swc1e2` (ether2) | `rta1e1` (ether1) | `10.80.0.0/16` |
| `h_swc1e3_rta2e1` | `swc1e3` (ether3) | `rta2e1` (ether1) | `10.80.0.0/16` |
| `h_rte2e2_swc2e1` | `rte2e2` (ether2) | `swc2e1` (ether1) | `10.81.0.0/16` |
| `h_swc2e2_rta3e1` | `swc2e2` (ether2) | `rta3e1` (ether1) | `10.81.0.0/16` |
| `h_swc2e3_rta4e1` | `swc2e3` (ether3) | `rta4e1` (ether1) | `10.81.0.0/16` |
| `h_rta1e2_swa1e1` | `rta1e2` (ether2) | `swa1e1` (ether1) | `10.80.55.0/24` |
| `h_swa1e2_wsp1e1` | `swa1e2` (ether2) | `wsp1e1` (ether1) | `10.80.55.0/24` |
| `h_swa1e3_wsp2e1` | `swa1e3` (ether3) | `wsp2e1` (ether1) | `10.80.55.0/24` |
| `h_swa1e4_svs1e1` | `swa1e4` (ether4) | `svs1e1` (ether1) | `10.80.55.0/24` |
| `h_rta2e2_swa2e1` | `rta2e2` (ether2) | `swa2e1` (ether1) | `10.80.66.0/24` |
| `h_swa2e2_wsp3e1` | `swa2e2` (ether2) | `wsp3e1` (ether1) | `10.80.66.0/24` |
| `h_swa2e3_wsp4e1` | `swa2e3` (ether3) | `wsp4e1` (ether1) | `10.80.66.0/24` |
| `h_swa2e4_svs2e1` | `swa2e4` (ether4) | `svs2e1` (ether1) | `10.80.66.0/24` |
| `h_rta3e2_swa3e1` | `rta3e2` (ether2) | `swa3e1` (ether1) | `10.81.55.0/24` |
| `h_swa3e2_wsp5e1` | `swa3e2` (ether2) | `wsp5e1` (ether1) | `10.81.55.0/24` |
| `h_swa3e3_wsp6e1` | `swa3e3` (ether3) | `wsp6e1` (ether1) | `10.81.55.0/24` |
| `h_swa3e4_svs3e1` | `swa3e4` (ether4) | `svs3e1` (ether1) | `10.81.55.0/24` |
| `h_rta4e2_swa4e1` | `rta4e2` (ether2) | `swa4e1` (ether1) | `10.81.66.0/24` |
| `h_swa4e2_wsp7e1` | `swa4e2` (ether2) | `wsp7e1` (ether1) | `10.81.66.0/24` |
| `h_swa4e3_wsp8e1` | `swa4e3` (ether3) | `wsp8e1` (ether1) | `10.81.66.0/24` |
| `h_swa4e4_svs4e1` | `swa4e4` (ether4) | `svs4e1` (ether1) | `10.81.66.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `dns`, `nat`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->
