# Laboratorio `g_bocas_del_aparato`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## g_bocas_del_aparato
Address spaces: `10.72.0.0/16`

### Topología

<svg xmlns="http://www.w3.org/2000/svg" width="388" height="434" viewBox="0 0 388 434" role="img" aria-label="Plano de g_bocas_del_aparato">
<rect width="388" height="434" fill="#ffffff"/>
<text x="194.0" y="28" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="15" font-weight="650" fill="#0f172a">g_bocas_del_aparato</text>
<text x="194.0" y="45" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" fill="#475569">10.72.0.0 - 10.72.255.255 (/16)</text>
<g transform="translate(24.0,76.0)">
<rect x="0.0" y="0.0" width="340.0" height="334.0" rx="14" fill="#3b82f6" fill-opacity="0.03" stroke="#93b4f5" stroke-width="1.4" stroke-dasharray="7 5"/><g data-area="10.72.0.0 - 10.72.255.255 (/16)" data-x="0.0" data-y="0.0" data-ancho="340.0" data-alto="334.0" data-subred="10.72.0.0 - 10.72.255.255 (/16)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="1"/><text x="16.0" y="21.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">10.72.0.0 - 10.72.255.255 (/16)</text><text x="16.0" y="36.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.72.0.0 - 10.72.255.255 (/16)</text>
<rect x="20.0" y="53.0" width="300.0" height="261.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="lan1" data-x="20.0" data-y="53.0" data-ancho="300.0" data-alto="261.0" data-subred="10.72.1.0 - 10.72.1.255 (/24)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="36.0" y="74.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">lan1</text><text x="36.0" y="89.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.72.1.0 - 10.72.1.255 (/24)</text><text x="36.0" y="104.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3">dhcp 10.72.1.100-199</text>
<g class="cable" data-a="rte1" data-pa="1" data-z="swc1" data-pz="1"><line x1="213.0" y1="169.1" x2="134.0" y2="194.6" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="2" data-z="wsp1" data-pz="1"><line x1="134.0" y1="213.4" x2="216.0" y2="239.9" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<text x="188.3" y="169.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="158.7" y="196.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether1</text><text x="158.7" y="213.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether2</text><text x="191.3" y="223.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text>
<g data-rol="swc1" data-x="105.0" data-y="204.0" data-ancho="52.0" data-alto="24.0" transform="translate(105.0,204.0) scale(1.0)"><rect x="-24" y="-10" width="48" height="20" rx="3" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-14" y1="-3" x2="8.8" y2="-4.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="10,-3 6.8,-1.0 6.8,-5.0" fill="#7c4dff"/><line x1="14" y1="3" x2="-11.2" y2="1.8" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-10,3 -6.8,1.0 -6.8,5.0" fill="#7c4dff"/><path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="#7c4dff" stroke-width="1.4"/></g>
<g data-rol="rte1" data-x="235.0" data-y="162.0" data-ancho="38.0" data-alto="38.0" transform="translate(235.0,162.0) scale(1.0)"><circle r="15.5" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-3" y1="0" x2="-12.7" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-11.5,0 -8.1,-2.2 -8.1,2.2" fill="#7c4dff"/><line x1="3" y1="0" x2="10.3" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="11.5,0 8.1,2.2 8.1,-2.2" fill="#7c4dff"/><line x1="0" y1="-3" x2="-1.2" y2="-12.7" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,-11.5 2.2,-8.1 -2.2,-8.1" fill="#7c4dff"/><line x1="0" y1="3" x2="-1.2" y2="10.3" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,11.5 -2.2,8.1 2.2,8.1" fill="#7c4dff"/></g>
<g data-rol="wsp1" data-x="235.0" data-y="246.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,246.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<text x="70.0" y="208.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">swc1</text>
<text x="235.0" y="115.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">rte1</text><text x="235.0" y="127.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.72.1.1/24</text>
<text x="260.0" y="244.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp1</text><text x="260.0" y="256.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
</g>
</svg>


*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `lan1` | `10.72.1.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router | 1 | `lan1` | management (derived) | cores=2, disk=1, memory=512 |
| `swc1` | switch · CRS326-24G-2S+RM | 2 | `ether1`→`lan1`, `ether2`→`lan1` | management (derived) | cores=1, disk=1, memory=256 |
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
