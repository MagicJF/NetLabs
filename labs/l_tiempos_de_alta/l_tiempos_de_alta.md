# Laboratorio `l_tiempos_de_alta`

El banco de medidas del alta: siete puestos Linux iguales —cuatro con el agente de
la vista, tres sin— y un router que les da dirección. Lo que se mide es el `apply`
en frío; lo aprendido, debajo de la tabla.

La tabla se genera con `./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## l_tiempos_de_alta
Address spaces: `10.100.0.0/16`

### Topología

<svg xmlns="http://www.w3.org/2000/svg" width="388" height="960" viewBox="0 0 388 960" role="img" aria-label="Plano de l_tiempos_de_alta">
<rect width="388" height="960" fill="#ffffff"/>
<text x="194.0" y="28" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="15" font-weight="650" fill="#0f172a">l_tiempos_de_alta</text>
<text x="194.0" y="45" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" fill="#475569">10.100.0.0 - 10.100.255.255 (/16)</text>
<g transform="translate(24.0,76.0)">
<rect x="0.0" y="106.0" width="340.0" height="754.0" rx="14" fill="#3b82f6" fill-opacity="0.03" stroke="#93b4f5" stroke-width="1.4" stroke-dasharray="7 5"/><g data-area="10.100.0.0 - 10.100.255.255 (/16)" data-x="0.0" data-y="106.0" data-ancho="340.0" data-alto="754.0" data-subred="10.100.0.0 - 10.100.255.255 (/16)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="1"/><text x="16.0" y="127.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">10.100.0.0 - 10.100.255.255 (/16)</text><text x="16.0" y="142.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.100.0.0 - 10.100.255.255 (/16)</text>
<rect x="20.0" y="159.0" width="300.0" height="681.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="banco" data-x="20.0" data-y="159.0" data-ancho="300.0" data-alto="681.0" data-subred="10.100.1.0 - 10.100.1.255 (/24)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="36.0" y="180.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">banco</text><text x="36.0" y="195.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.100.1.0 - 10.100.1.255 (/24)</text><text x="36.0" y="210.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3">dhcp 10.100.1.100-199</text>
<g class="cable" data-a="rte1" data-pa="2" data-z="swc1" data-pz="1"><line x1="223.7" y1="290.0" x2="112.7" y2="505.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="2" data-z="wsp1" data-pz="1"><line x1="116.6" y1="505.0" x2="221.8" y2="369.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="3" data-z="wsp2" data-pz="1"><line x1="128.2" y1="505.0" x2="216.0" y2="448.3" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="4" data-z="wsp3" data-pz="1"><line x1="134.0" y1="520.0" x2="216.0" y2="520.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="5" data-z="wsp4" data-pz="1"><line x1="128.2" y1="535.0" x2="216.0" y2="591.7" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="6" data-z="wsp5" data-pz="1"><line x1="116.6" y1="535.0" x2="221.8" y2="671.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="7" data-z="wsp6" data-pz="1"><line x1="112.7" y1="535.0" x2="226.2" y2="755.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<text x="211.7" y="323.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e2</text><text x="106.3" y="491.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="150.9" y="505.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e2</text><text x="205.9" y="399.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="168.4" y="500.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e3</text><text x="194.2" y="472.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="178.4" y="512.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e4</text><text x="190.0" y="512.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="150.1" y="541.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e5</text><text x="194.2" y="569.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="114.2" y="569.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e6</text><text x="205.9" y="642.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="106.3" y="550.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e7</text><text x="196.0" y="723.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text>
<g class="salida" data-salida="Internet" data-bloque="172.30.70.0 - 172.30.70.255 (/24)" data-x="98.2" data-y="46.0" data-ancho="241.8" data-alto="50.0"><polyline points="235.0,247.0 260.0,247.0 260.0,42.0 235.0,42.0 235.0,0.0" fill="none" stroke="#94a3b8" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="5 4"/><text x="266.0" y="35.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="219.1" y="57.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">Internet</text><text x="219.1" y="71.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">172.30.70.0 - 172.30.70.255 (/24)</text></g>
<g data-rol="swc1" data-x="105.0" data-y="520.0" data-ancho="52.0" data-alto="24.0" transform="translate(105.0,520.0) scale(1.0)"><rect x="-24" y="-10" width="48" height="20" rx="3" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-14" y1="-3" x2="8.8" y2="-4.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="10,-3 6.8,-1.0 6.8,-5.0" fill="#7c4dff"/><line x1="14" y1="3" x2="-11.2" y2="1.8" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-10,3 -6.8,1.0 -6.8,5.0" fill="#7c4dff"/><path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="#7c4dff" stroke-width="1.4"/></g>
<g data-rol="rte1" data-x="235.0" data-y="268.0" data-ancho="38.0" data-alto="38.0" transform="translate(235.0,268.0) scale(1.0)"><circle r="15.5" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-3" y1="0" x2="-12.7" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-11.5,0 -8.1,-2.2 -8.1,2.2" fill="#7c4dff"/><line x1="3" y1="0" x2="10.3" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="11.5,0 8.1,2.2 8.1,-2.2" fill="#7c4dff"/><line x1="0" y1="-3" x2="-1.2" y2="-12.7" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,-11.5 2.2,-8.1 -2.2,-8.1" fill="#7c4dff"/><line x1="0" y1="3" x2="-1.2" y2="10.3" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,11.5 -2.2,8.1 2.2,8.1" fill="#7c4dff"/></g>
<g data-rol="wsp1" data-x="235.0" data-y="352.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,352.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp2" data-x="235.0" data-y="436.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,436.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp3" data-x="235.0" data-y="520.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,520.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp4" data-x="235.0" data-y="604.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,604.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp5" data-x="235.0" data-y="688.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,688.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp6" data-x="235.0" data-y="772.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,772.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<text x="70.0" y="524.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">swc1</text>
<text x="235.0" y="209.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">rte1</text><text x="235.0" y="221.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">172.30.70.2/24</text><text x="235.0" y="233.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.100.1.1/24</text>
<text x="235.0" y="397.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp1</text><text x="235.0" y="409.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="434.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp2</text><text x="260.0" y="446.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="518.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp3</text><text x="260.0" y="530.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="602.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp4</text><text x="260.0" y="614.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="235.0" y="715.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp5</text><text x="235.0" y="727.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="235.0" y="799.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp6</text><text x="235.0" y="811.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
</g>
</svg>


*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `salida_wan` | `172.30.70.0/24` |
| `banco` | `10.100.1.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router | 1 | `salida_wan`, `banco` | management (derived) | cores=2, disk=1, memory=512 |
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
| `l_rte1e2_swc1e1` | `rte1e2` (ether2) | `swc1e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e2_wsp1e1` | `swc1e2` (ether2) | `wsp1e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e3_wsp2e1` | `swc1e3` (ether3) | `wsp2e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e4_wsp3e1` | `swc1e4` (ether4) | `wsp3e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e5_wsp4e1` | `swc1e5` (ether5) | `wsp4e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e6_wsp5e1` | `swc1e6` (ether6) | `wsp5e1` (ether1) | `10.100.1.0/24` |
| `l_swc1e7_wsp6e1` | `swc1e7` (ether7) | `wsp6e1` (ether1) | `10.100.1.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `dns`, `nat`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## Lo aprendido ejecutándolo

- **El alta en frío de ocho invitados tardó 18 min 38 s** (7-dic-2026, `apply` desde
  cero: un router, un switch y seis puestos). El segundo `apply` tardó **90 s** y dijo
  `changed=0`: lo caro no es el estado, es la primera vez.
- **Casi todo el tiempo es `apt` dentro del puesto, no crear el invitado.** Por cada
  puesto con agente, el paso del repositorio —que incluye el `apt-get update` completo
  que necesita un contenedor recién nacido, porque no trae ningún índice— tardó entre
  **200 y 240 s**, y los paquetes del agente **24 s** más. Son **~4 min 25 s por puesto**,
  y con tres puestos con agente eso son **13 min de los 18**: el 70% del alta.
- **El puesto sin agente no paga nada de eso.** Los tres sin agente sólo pagan creación,
  arranque y su configuración básica: el banco existe para que esa diferencia se pueda
  medir en vez de suponer.
- **La primera pasada del banco murió a los 7 min 47 s**: sin salida a la red pública el
  invitado no resuelve `deb.debian.org`, el `apt-get install` de `curl`/`gpg` no tiene de
  dónde, y el comando vuelve `Killed`. Un banco de pruebas sin puerta no mide el alta, mide
  el fallo. La salida va por la boca 2 de `rte1` (172.30.70.0/24) y desde ahí se mide.

Lo que esto deja escrito para la decisión: **el objetivo no es crear invitados más rápido
—son segundos— sino que un invitado recién nacido no tenga que bajar el índice de Debian
entero para instalar tres paquetes.** Las dos formas de quitarlo de en medio son un espejo
local de Debian (o de los paquetes que se usan) y una imagen base que ya traiga `curl`,
`ca-certificates` y `gnupg`; la plantilla con el agente dentro ahorra además los 24 s de
paquetes, pero a cambio hay que reconstruirla con cada versión.
