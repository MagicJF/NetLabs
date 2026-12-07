# Laboratorio `f_acme_cuatro_departamentos`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## f_acme_cuatro_departamentos
Address spaces: `10.50.0.0/16`, `10.60.0.0/16`, `198.51.100.0/24`

### Topología

![Plano de f_acme_cuatro_departamentos](f_acme_cuatro_departamentos-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `transito` | `198.51.100.0/24` |
| `ny_salida` | `172.30.10.0/24` |
| `tk_salida` | `172.30.20.0/24` |
| `ny` | `10.50.0.0/16` |
| `ny_ventas` | `10.50.55.0/24` |
| `ny_ingenieria` | `10.50.66.0/24` |
| `tk` | `10.60.0.0/16` |
| `tk_ventas` | `10.60.55.0/24` |
| `tk_ingenieria` | `10.60.66.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router · hEX S | 1 | `e1`→`ny`, `e2`→`ny_salida`, `s1`→`transito` | management (derived) | cores=1, disk=1, memory=256 |
| `rte2` | router · hEX S | 1 | `e1`→`tk`, `e2`→`tk_salida`, `s1`→`transito` | management (derived) | cores=1, disk=1, memory=256 |
| `rtp1` | router · hEX | 1 | `e1`→`transito` | management (derived) | cores=1, disk=1, memory=256 |
| `swc3` | switch · CRS310-8G+2S+IN | 1 | `e1`→`transito`, `s1`→`transito`, `s2`→`transito` | management (derived) | cores=1, disk=1, memory=256 |
| `rta1` | router · hEX | 2 | `e1`→`ny`, `e2`→`ny_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `rta2` | router · hEX | 2 | `e1`→`ny`, `e2`→`ny_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `rta3` | router · hEX | 2 | `e1`→`tk`, `e2`→`tk_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `rta4` | router · hEX | 2 | `e1`→`tk`, `e2`→`tk_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `swc1` | switch · CRS310-8G+2S+IN | 2 | `e1`→`ny`, `s1`→`ny`, `s2`→`ny` | management (derived) | cores=1, disk=1, memory=256 |
| `swc2` | switch · CRS310-8G+2S+IN | 2 | `e1`→`tk`, `s1`→`tk`, `s2`→`tk` | management (derived) | cores=1, disk=1, memory=256 |
| `swa1` | switch · CRS310-8G+2S+IN | 3 | `e1`→`ny_ventas`, `e2`→`ny_ventas`, `e3`→`ny_ventas`, `s1`→`ny_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `swa2` | switch · CRS310-8G+2S+IN | 3 | `e1`→`ny_ingenieria`, `e2`→`ny_ingenieria`, `e3`→`ny_ingenieria`, `s1`→`ny_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `swa3` | switch · CRS310-8G+2S+IN | 3 | `e1`→`tk_ventas`, `e2`→`tk_ventas`, `e3`→`tk_ventas`, `s1`→`tk_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `swa4` | switch · CRS310-8G+2S+IN | 3 | `e1`→`tk_ingenieria`, `e2`→`tk_ingenieria`, `e3`→`tk_ingenieria`, `s1`→`tk_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `svs1` | server | 4 | `ny_ventas` | `10.50.55.10/24` | cores=1, disk=4, memory=256 |
| `svs2` | server | 4 | `ny_ingenieria` | `10.50.66.10/24` | cores=1, disk=4, memory=256 |
| `svs3` | server | 4 | `tk_ventas` | `10.60.55.10/24` | cores=1, disk=4, memory=256 |
| `svs4` | server | 4 | `tk_ingenieria` | `10.60.66.10/24` | cores=1, disk=4, memory=256 |
| `wsp1` | workstation | 4 | `ny_ventas` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp2` | workstation | 4 | `ny_ventas` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp3` | workstation | 4 | `ny_ingenieria` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp4` | workstation | 4 | `ny_ingenieria` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp5` | workstation | 4 | `tk_ventas` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp6` | workstation | 4 | `tk_ventas` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp7` | workstation | 4 | `tk_ingenieria` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp8` | workstation | 4 | `tk_ingenieria` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `f_swc3e1_rtp1e1` | `swc3e1` (ether1) | `rtp1e1` (ether1) | `198.51.100.0/24` |
| `f_swc3s1_rte1s1` | `swc3s1` (sfp-sfpplus1) | `rte1s1` (sfp1) | `198.51.100.0/24` |
| `f_swc3s2_rte2s1` | `swc3s2` (sfp-sfpplus2) | `rte2s1` (sfp1) | `198.51.100.0/24` |
| `f_rte1e1_swc1e1` | `rte1e1` (ether1) | `swc1e1` (ether1) | `10.50.0.0/16` |
| `f_swc1s1_rta1e1` | `swc1s1` (sfp-sfpplus1) | `rta1e1` (ether1) | `10.50.0.0/16` |
| `f_swc1s2_rta2e1` | `swc1s2` (sfp-sfpplus2) | `rta2e1` (ether1) | `10.50.0.0/16` |
| `f_rte2e1_swc2e1` | `rte2e1` (ether1) | `swc2e1` (ether1) | `10.60.0.0/16` |
| `f_swc2s1_rta3e1` | `swc2s1` (sfp-sfpplus1) | `rta3e1` (ether1) | `10.60.0.0/16` |
| `f_swc2s2_rta4e1` | `swc2s2` (sfp-sfpplus2) | `rta4e1` (ether1) | `10.60.0.0/16` |
| `f_rta1e2_swa1s1` | `rta1e2` (ether2) | `swa1s1` (sfp-sfpplus1) | `10.50.55.0/24` |
| `f_swa1e1_wsp1e1` | `swa1e1` (ether1) | `wsp1e1` (ether1) | `10.50.55.0/24` |
| `f_swa1e2_wsp2e1` | `swa1e2` (ether2) | `wsp2e1` (ether1) | `10.50.55.0/24` |
| `f_swa1e3_svs1e1` | `swa1e3` (ether3) | `svs1e1` (ether1) | `10.50.55.0/24` |
| `f_rta2e2_swa2s1` | `rta2e2` (ether2) | `swa2s1` (sfp-sfpplus1) | `10.50.66.0/24` |
| `f_swa2e1_wsp3e1` | `swa2e1` (ether1) | `wsp3e1` (ether1) | `10.50.66.0/24` |
| `f_swa2e2_wsp4e1` | `swa2e2` (ether2) | `wsp4e1` (ether1) | `10.50.66.0/24` |
| `f_swa2e3_svs2e1` | `swa2e3` (ether3) | `svs2e1` (ether1) | `10.50.66.0/24` |
| `f_rta3e2_swa3s1` | `rta3e2` (ether2) | `swa3s1` (sfp-sfpplus1) | `10.60.55.0/24` |
| `f_swa3e1_wsp5e1` | `swa3e1` (ether1) | `wsp5e1` (ether1) | `10.60.55.0/24` |
| `f_swa3e2_wsp6e1` | `swa3e2` (ether2) | `wsp6e1` (ether1) | `10.60.55.0/24` |
| `f_swa3e3_svs3e1` | `swa3e3` (ether3) | `svs3e1` (ether1) | `10.60.55.0/24` |
| `f_rta4e2_swa4s1` | `rta4e2` (ether2) | `swa4s1` (sfp-sfpplus1) | `10.60.66.0/24` |
| `f_swa4e1_wsp7e1` | `swa4e1` (ether1) | `wsp7e1` (ether1) | `10.60.66.0/24` |
| `f_swa4e2_wsp8e1` | `swa4e2` (ether2) | `wsp8e1` (ether1) | `10.60.66.0/24` |
| `f_swa4e3_svs4e1` | `swa4e3` (ether3) | `svs4e1` (ether1) | `10.60.66.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `dns`, `nat`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## Lo aprendido ejecutándolo

- **La pata de gestión conserva el nombre de su panel y se marca.** Un equipo de red nace con una
  pata por red declarada más la de gestión, **siempre la última de cobre**; el motor **no la
  renombra**: se llama como el panel la rotula (`ether8`) y lleva `e8 gestion` en su `comment` —el
  designador de la boca y, detrás, la marca—, que es lo que la vista enseña en la columna Alias. Un
  nombre, no dos, y sigue dicho de dónde es cada cable (ADR 0049 y 0060). Antes se renombraba a `mgmt` (ADR 0032, sustituida); devolverla a su nombre
  tampoco corta el acceso: la dirección cuelga de la interfaz, no de su nombre.
- **El recuadro de cada boca enseña el `ifIndex` del equipo, no el número de la boca.** El cliente
  de la vista dibuja el número que el servidor pone como *puerto físico* de la interfaz, y para un
  RouterOS ese número **es el `ifIndex`** —lo fija el driver `MIKROTIK` del servidor, no el motor—.
  Y el `ifIndex` viene **corrido uno**: RouterOS expone una interfaz interna `lo` (la del VRF
  `main`) que ocupa el índice 1, así que `ether1`…`ether5` caen en 2…6 y el recuadro enseña `N+1`.
  Por eso el quinto recuadro no cuadra con el dedo: el nombre de la boca es el del panel y el
  recuadro enseña el `ifIndex`, que va uno por delante.
- **La `lo` no se puede quitar, y `port_numbering_scheme` no arregla la numeración.** La `lo` no la
  crea el motor y RouterOS no la deja apagar (responde 400: no es un recurso escribible), así que su
  posición en el orden no es cosa que el motor decida. El campo `port_numbering_scheme` por nodo
  sólo **reparte los recuadros** (arriba-abajo o izquierda-derecha), no cambia el número dibujado.
  No hay palanca limpia; lo que queda es que **el alias de cada boca diga lo que el recuadro no
  dice**: `e1`…`e7` en el cobre y `s1`, `s2` en las jaulas, escritos por el motor en cada pasada
  (ADR 0060). El recuadro sigue numerando por `ifIndex`; la fila ya no hay que traducirla.
- **Medido**: primer `apply` escribe la renombrada de la pata de gestión; el segundo, `changed=0`.
