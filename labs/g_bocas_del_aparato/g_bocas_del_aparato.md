# Laboratorio `g_bocas_del_aparato`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## g_bocas_del_aparato
Address spaces: `10.72.0.0/16`

### Topología

![Plano de g_bocas_del_aparato](g_bocas_del_aparato-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `lan1` | `10.72.1.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router | 1 | `lan1` | management (derived) | cores=2, disk=1, memory=512 |
| `swc1` | switch · CRS326-24G-2S+RM | 2 | `e1`→`lan1`, `e2`→`lan1` | management (derived) | cores=1, disk=1, memory=256 |
| `wsp1` | workstation | 3 | `lan1` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `g_rte1e1_swc1e1` | `rte1e1` (ether1) | `swc1e1` (ether1) | `10.72.1.0/24` |
| `g_swc1e2_wsp1e1` | `swc1e2` (ether2) | `wsp1e1` (ether1) | `10.72.1.0/24` |

Configured areas: `addresses`, `dhcp_server`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## Lo aprendido ejecutándolo

- **El aparato de 26 bocas no se despliega en este nodo, y el CHR no tiene la culpa.** Arrancando
  el mismo QEMU a mano —sin el tope de `qm start`— RouterOS 7.25.1 llega a `CHR Login:` con 26
  tarjetas virtio, y con 8 también. El invitado arranca; lo que falla es el hipervisor antes de que
  arranque.
- **`qm start` mata al invitado por su propio tope de tiempo.** PVE cobra el arranque como
  `30 s + 5 s por tarjeta` (`config_aware_timeout`, `QemuServer/Helpers.pm`), calibrado con unos
  450 ms por tarjeta. Aquí cada tarjeta cuesta **unos 9 s**: medido, aparece una `tap` cada 9 s, y
  `pve-bridge` tarda 9,5 s por invocación. De ahí la tabla medida con 1 núcleo:

  | tarjetas | tope de PVE | coste medido | resultado |
  | --- | --- | --- | --- |
  | 3 | 45 s | 27 s | arranca |
  | 6 | 60 s | 54 s | arranca (el aparato de `f`) |
  | 8 | 70 s | 72 s | `start failed … got timeout`, invitado parado |
  | 11 | 85 s | 99 s | igual, y sin consola |
  | 14 | 100 s | 126 s | igual |
  | 26 | 160 s | 234 s | igual |

- **Los 9 s por tarjeta son del nodo, no del motor.** Cada tap lo cablea un `pve-bridge` en Perl
  que carga el aparato de módulos de PVE: `perl -MPVE::Firewall -e1` tarda **7,8 s** en este nodo y
  **0,48 s** en el otro Proxmox del sitio; un bucle Perl de 10 M iteraciones, 3,7 s contra 0,16 s
  (unas veinte veces más lento). Los núcleos se quedan a ~420 MHz bajo carga, con el *governor* en
  `performance` y 54 °C: el reloj no sube. Mientras eso siga así, el techo son **seis tarjetas por
  invitado** y un switch de 24 bocas no cabe en este sitio.
- **Un aparato grande no se pide "por realismo".** El banco existe para volver a medirlo cuando el
  nodo se arregle: si un día `pve-bridge` cuesta lo que debe, este laboratorio desplegará el
  CRS326 entero sin tocar una línea del motor.
