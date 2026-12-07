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

<svg xmlns="http://www.w3.org/2000/svg" width="388" height="854" viewBox="0 0 388 854" role="img" aria-label="Plano de l_tiempos_de_alta">
<rect width="388" height="854" fill="#ffffff"/>
<text x="194.0" y="28" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="15" font-weight="650" fill="#0f172a">l_tiempos_de_alta</text>
<text x="194.0" y="45" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" fill="#475569">10.100.0.0 - 10.100.255.255 (/16)</text>
<g transform="translate(24.0,76.0)">
<rect x="0.0" y="0.0" width="340.0" height="754.0" rx="14" fill="#3b82f6" fill-opacity="0.03" stroke="#93b4f5" stroke-width="1.4" stroke-dasharray="7 5"/><g data-area="10.100.0.0 - 10.100.255.255 (/16)" data-x="0.0" data-y="0.0" data-ancho="340.0" data-alto="754.0" data-subred="10.100.0.0 - 10.100.255.255 (/16)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="1"/><text x="16.0" y="21.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">10.100.0.0 - 10.100.255.255 (/16)</text><text x="16.0" y="36.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.100.0.0 - 10.100.255.255 (/16)</text>
<rect x="20.0" y="53.0" width="300.0" height="681.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="banco" data-x="20.0" data-y="53.0" data-ancho="300.0" data-alto="681.0" data-subred="10.100.1.0 - 10.100.1.255 (/24)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="36.0" y="74.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">banco</text><text x="36.0" y="89.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.100.1.0 - 10.100.1.255 (/24)</text><text x="36.0" y="104.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3">dhcp 10.100.1.100-199</text>
<g class="cable" data-a="rte1" data-pa="1" data-z="swc1" data-pz="1"><line x1="223.7" y1="184.0" x2="112.7" y2="399.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="2" data-z="wsp1" data-pz="1"><line x1="116.6" y1="399.0" x2="221.8" y2="263.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="3" data-z="wsp2" data-pz="1"><line x1="128.2" y1="399.0" x2="216.0" y2="342.3" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="4" data-z="wsp3" data-pz="1"><line x1="134.0" y1="414.0" x2="216.0" y2="414.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="5" data-z="wsp4" data-pz="1"><line x1="128.2" y1="429.0" x2="216.0" y2="485.7" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="6" data-z="wsp5" data-pz="1"><line x1="116.6" y1="429.0" x2="221.8" y2="565.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="7" data-z="wsp6" data-pz="1"><line x1="112.7" y1="429.0" x2="226.2" y2="649.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<text x="211.7" y="217.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="106.3" y="385.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="150.9" y="399.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e2</text><text x="205.9" y="293.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="168.4" y="394.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e3</text><text x="194.2" y="366.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="178.4" y="406.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e4</text><text x="190.0" y="406.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="150.1" y="435.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e5</text><text x="194.2" y="463.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="114.2" y="463.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e6</text><text x="205.9" y="536.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="106.3" y="444.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e7</text><text x="196.0" y="617.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text>
<g data-rol="swc1" data-x="105.0" data-y="414.0" data-ancho="52.0" data-alto="24.0" transform="translate(105.0,414.0) scale(1.0)"><rect x="-24" y="-10" width="48" height="20" rx="3" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-14" y1="-3" x2="8.8" y2="-4.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="10,-3 6.8,-1.0 6.8,-5.0" fill="#7c4dff"/><line x1="14" y1="3" x2="-11.2" y2="1.8" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-10,3 -6.8,1.0 -6.8,5.0" fill="#7c4dff"/><path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="#7c4dff" stroke-width="1.4"/></g>
<g data-rol="rte1" data-x="235.0" data-y="162.0" data-ancho="38.0" data-alto="38.0" transform="translate(235.0,162.0) scale(1.0)"><circle r="15.5" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-3" y1="0" x2="-12.7" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-11.5,0 -8.1,-2.2 -8.1,2.2" fill="#7c4dff"/><line x1="3" y1="0" x2="10.3" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="11.5,0 8.1,2.2 8.1,-2.2" fill="#7c4dff"/><line x1="0" y1="-3" x2="-1.2" y2="-12.7" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,-11.5 2.2,-8.1 -2.2,-8.1" fill="#7c4dff"/><line x1="0" y1="3" x2="-1.2" y2="10.3" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,11.5 -2.2,8.1 2.2,8.1" fill="#7c4dff"/></g>
<g data-rol="wsp1" data-x="235.0" data-y="246.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,246.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp2" data-x="235.0" data-y="330.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,330.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp3" data-x="235.0" data-y="414.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,414.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp4" data-x="235.0" data-y="498.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,498.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp5" data-x="235.0" data-y="582.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,582.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp6" data-x="235.0" data-y="666.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,666.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<text x="70.0" y="418.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">swc1</text>
<text x="235.0" y="115.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">rte1</text><text x="235.0" y="127.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.100.1.1/24</text>
<text x="235.0" y="291.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp1</text><text x="235.0" y="303.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="328.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp2</text><text x="260.0" y="340.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="412.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp3</text><text x="260.0" y="424.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="496.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp4</text><text x="260.0" y="508.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="235.0" y="609.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp5</text><text x="235.0" y="621.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="235.0" y="693.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp6</text><text x="235.0" y="705.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
</g>
</svg>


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
