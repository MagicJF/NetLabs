# Laboratorio `d_acme_dos_sedes`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## d_acme_dos_sedes
Address spaces: `10.20.0.0/16`, `10.40.0.0/16`, `203.0.113.0/24`

### Topología

![Plano de d_acme_dos_sedes](d_acme_dos_sedes-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `transito` | `203.0.113.0/24` |
| `ny` | `10.20.0.0/16` |
| `ny_ventas` | `10.20.55.0/24` |
| `ny_ingenieria` | `10.20.66.0/24` |
| `ny_marketing` | `10.20.77.0/24` |
| `tk` | `10.40.0.0/16` |
| `tk_ventas` | `10.40.55.0/24` |
| `tk_ingenieria` | `10.40.66.0/24` |
| `tk_marketing` | `10.40.77.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router | 1 | `transito`, `ny` | management (derived) | cores=1, disk=1, memory=256 |
| `rte2` | router | 1 | `transito`, `tk` | management (derived) | cores=1, disk=1, memory=256 |
| `rtp1` | router | 1 | `transito` | management (derived) | cores=1, disk=1, memory=256 |
| `swc3` | switch | 1 | `transito`, `transito`, `transito` | management (derived) | cores=1, disk=1, memory=256 |
| `rta1` | router | 2 | `ny`, `ny_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `rta2` | router | 2 | `ny`, `ny_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `rta3` | router | 2 | `ny`, `ny_marketing` | management (derived) | cores=1, disk=1, memory=256 |
| `rta4` | router | 2 | `tk`, `tk_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `rta5` | router | 2 | `tk`, `tk_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `rta6` | router | 2 | `tk`, `tk_marketing` | management (derived) | cores=1, disk=1, memory=256 |
| `swc1` | switch | 2 | `ny`, `ny`, `ny`, `ny` | management (derived) | cores=1, disk=1, memory=256 |
| `swc2` | switch | 2 | `tk`, `tk`, `tk`, `tk` | management (derived) | cores=1, disk=1, memory=256 |
| `swa1` | switch | 3 | `ny_ventas`, `ny_ventas`, `ny_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `swa2` | switch | 3 | `ny_ingenieria`, `ny_ingenieria`, `ny_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `swa3` | switch | 3 | `ny_marketing`, `ny_marketing` | management (derived) | cores=1, disk=1, memory=256 |
| `swa4` | switch | 3 | `tk_ventas`, `tk_ventas` | management (derived) | cores=1, disk=1, memory=256 |
| `swa5` | switch | 3 | `tk_ingenieria`, `tk_ingenieria` | management (derived) | cores=1, disk=1, memory=256 |
| `swa6` | switch | 3 | `tk_marketing`, `tk_marketing` | management (derived) | cores=1, disk=1, memory=256 |
| `svs1` | server | 4 | `ny_ingenieria` | `10.20.66.10/24` | cores=1, disk=4, memory=256 |
| `wsp1` | workstation | 4 | `ny_ventas` | from router (DHCP) | cores=1, disk=2, memory=128 |
| `wsp2` | workstation | 4 | `ny_ventas` | from router (DHCP) | cores=1, disk=2, memory=128 |
| `wsp3` | workstation | 4 | `ny_ingenieria` | from router (DHCP) | cores=1, disk=2, memory=128 |
| `wsp4` | workstation | 4 | `ny_marketing` | from router (DHCP) | cores=1, disk=2, memory=128 |
| `wsp5` | workstation | 4 | `tk_ventas` | from router (DHCP) | cores=1, disk=2, memory=128 |
| `wsp6` | workstation | 4 | `tk_ingenieria` | from router (DHCP) | cores=1, disk=2, memory=128 |
| `wsp7` | workstation | 4 | `tk_marketing` | from router (DHCP) | cores=1, disk=2, memory=128 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `d_swc3e1_rtp1e1` | `swc3e1` (ether1) | `rtp1e1` (ether1) | `203.0.113.0/24` |
| `d_swc3e2_rte1e1` | `swc3e2` (ether2) | `rte1e1` (ether1) | `203.0.113.0/24` |
| `d_swc3e3_rte2e1` | `swc3e3` (ether3) | `rte2e1` (ether1) | `203.0.113.0/24` |
| `d_rte1e2_swc1e1` | `rte1e2` (ether2) | `swc1e1` (ether1) | `10.20.0.0/16` |
| `d_swc1e2_rta1e1` | `swc1e2` (ether2) | `rta1e1` (ether1) | `10.20.0.0/16` |
| `d_swc1e3_rta2e1` | `swc1e3` (ether3) | `rta2e1` (ether1) | `10.20.0.0/16` |
| `d_swc1e4_rta3e1` | `swc1e4` (ether4) | `rta3e1` (ether1) | `10.20.0.0/16` |
| `d_rte2e2_swc2e1` | `rte2e2` (ether2) | `swc2e1` (ether1) | `10.40.0.0/16` |
| `d_swc2e2_rta4e1` | `swc2e2` (ether2) | `rta4e1` (ether1) | `10.40.0.0/16` |
| `d_swc2e3_rta5e1` | `swc2e3` (ether3) | `rta5e1` (ether1) | `10.40.0.0/16` |
| `d_swc2e4_rta6e1` | `swc2e4` (ether4) | `rta6e1` (ether1) | `10.40.0.0/16` |
| `d_rta1e2_swa1e1` | `rta1e2` (ether2) | `swa1e1` (ether1) | `10.20.55.0/24` |
| `d_swa1e2_wsp1e1` | `swa1e2` (ether2) | `wsp1e1` (ether1) | `10.20.55.0/24` |
| `d_swa1e3_wsp2e1` | `swa1e3` (ether3) | `wsp2e1` (ether1) | `10.20.55.0/24` |
| `d_rta2e2_swa2e1` | `rta2e2` (ether2) | `swa2e1` (ether1) | `10.20.66.0/24` |
| `d_swa2e2_wsp3e1` | `swa2e2` (ether2) | `wsp3e1` (ether1) | `10.20.66.0/24` |
| `d_swa2e3_svs1e1` | `swa2e3` (ether3) | `svs1e1` (ether1) | `10.20.66.0/24` |
| `d_rta3e2_swa3e1` | `rta3e2` (ether2) | `swa3e1` (ether1) | `10.20.77.0/24` |
| `d_swa3e2_wsp4e1` | `swa3e2` (ether2) | `wsp4e1` (ether1) | `10.20.77.0/24` |
| `d_rta4e2_swa4e1` | `rta4e2` (ether2) | `swa4e1` (ether1) | `10.40.55.0/24` |
| `d_swa4e2_wsp5e1` | `swa4e2` (ether2) | `wsp5e1` (ether1) | `10.40.55.0/24` |
| `d_rta5e2_swa5e1` | `rta5e2` (ether2) | `swa5e1` (ether1) | `10.40.66.0/24` |
| `d_swa5e2_wsp6e1` | `swa5e2` (ether2) | `wsp6e1` (ether1) | `10.40.66.0/24` |
| `d_rta6e2_swa6e1` | `rta6e2` (ether2) | `swa6e1` (ether1) | `10.40.77.0/24` |
| `d_swa6e2_wsp7e1` | `swa6e2` (ether2) | `wsp7e1` (ether1) | `10.40.77.0/24` |

Configured areas: `addresses`, `dhcp_server`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## Lo aprendido ejecutándolo

- **El área `routes` no existía de verdad.** Estaba validada desde el principio, pero el
  motor no tenía ninguna primitiva que la aplicara: un laboratorio que la declaraba se
  desplegaba sin las rutas y sin decir nada. Se añadió `_route_ops` (crea, corrige el
  salto y retira lo marcado que sobra) con sus pruebas, y aquí es lo que hace que las
  dos sedes se vean: `ruta 10.40.0.0/16 -> 203.0.113.2` en `rte1` y la simétrica en `rte2`.
- **Sin switch, un departamento no cabe.** Un puerto de router es un cable y no se
  comparte: cada departamento tiene su switch de acceso (`swa1`…`swa6`) y sus equipos
  cuelgan de él. En el de ingeniería de Nueva York, `svs1` (el servidor) y `wsp3` comparten
  el segmento por `swa2` (puente `netlabs-ny_ingenieria`), y en el de ventas `wsp1` y `wsp2`
  por `swa1`.
- **El tránsito es una red más, no un puente especial.** `203.0.113.0/30` con una pata en
  cada router —`rte1` en `.1` y `rte2` en `.2`—; el camino entre sedes es la ruta estática,
  no un cable compartido.
- **Los tres espacios se ven desde la gestión**, cada uno con su salto: `10.20.0.0/16`
  por `rte1`, `10.40.0.0/16` por `rte2` y `203.0.113.0/30` por `rte1`. El cruce de
  `10.20.0.0/16` se comprueba contra `svs1` (dirección declarada), así que dice «red» y
  no «salto».
- **Medido**: segundo `apply` con `changed=0`; `rte1` alcanza `10.40.55.199` (puesto de
  ventas de Tokio) con 4/4 y TTL 63, y `rte2` alcanza `10.20.66.10` (el servidor de
  Nueva York) con 4/4 y TTL 63. Las dos sedes se hablan.
- **El plano automático** reparte las áreas alrededor de **cada** router de borde: cada
  sede tiene su salida a Internet, así que los dos routers se apoyan en el techo de la
  empresa a la altura de su sede y no en el mismo punto. Los cables del switch de núcleo
  bajan por el pasillo lateral en vez de cortar en diagonal por el departamento de al
  lado, los clientes de un área con switch cuelgan en columna —en fila, el cable al del
  fondo pasaba por encima del de en medio y el dibujo decía «cadena» donde hay
  «estrella»— y cada router de borde lleva su nombre fuera del hueco de la nube. Los
  cables que salen de la nube lo hacen por su base, que es su única frontera visible, y
  no por el techo del lienzo: por arriba atravesaban el switch que los saca y su nombre.
  Lo vigilan seis pruebas de `tests/test_plano.py`: áreas anidadas, equipos dentro de su
  área, la nube fuera de la empresa, ninguna etiqueta montada sobre otra, ningún cable
  encima de un símbolo ajeno o de un nombre y las dos salidas sin apilarse.
