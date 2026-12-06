# Laboratorio `c_enrutar_y_conmutar`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## c_enrutar_y_conmutar
Address spaces: `10.46.0.0/16`

### Topología

<svg xmlns="http://www.w3.org/2000/svg" width="388" height="602" viewBox="0 0 388 602" role="img" aria-label="Plano de c_enrutar_y_conmutar">
<rect width="388" height="602" fill="#ffffff"/>
<text x="194.0" y="28" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="15" font-weight="650" fill="#0f172a">c_enrutar_y_conmutar</text>
<text x="194.0" y="45" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" fill="#475569">10.46.0.0 - 10.46.255.255 (/16)</text>
<g transform="translate(24.0,76.0)">
<rect x="0.0" y="0.0" width="340.0" height="502.0" rx="14" fill="#3b82f6" fill-opacity="0.03" stroke="#93b4f5" stroke-width="1.4" stroke-dasharray="7 5"/><g data-area="10.46.0.0 - 10.46.255.255 (/16)" data-x="0.0" data-y="0.0" data-ancho="340.0" data-alto="502.0" data-subred="10.46.0.0 - 10.46.255.255 (/16)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="1"/><text x="16.0" y="21.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">10.46.0.0 - 10.46.255.255 (/16)</text><text x="16.0" y="36.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.46.0.0 - 10.46.255.255 (/16)</text>
<rect x="20.0" y="53.0" width="300.0" height="429.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="lan" data-x="20.0" data-y="53.0" data-ancho="300.0" data-alto="429.0" data-subred="10.46.1.0 - 10.46.1.255 (/24)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="36.0" y="74.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">lan</text><text x="36.0" y="89.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.46.1.0 - 10.46.1.255 (/24)</text><text x="36.0" y="104.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3">dhcp 10.46.1.100-199</text>
<g class="cable" data-a="rte1" data-pa="1" data-z="swc1" data-pz="1"><line x1="213.0" y1="183.3" x2="120.5" y2="273.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="2" data-z="swa1" data-pz="1"><line x1="134.0" y1="278.6" x2="206.0" y2="255.4" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swa1" data-pa="2" data-z="wsp1" data-pz="1"><line x1="235.0" y1="261.0" x2="235.0" y2="313.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swa1" data-pa="3" data-z="wsp2" data-pz="1"><polyline points="235.0,246.0 201.5,252.5 201.5,414.0 235.0,414.0" fill="none" stroke="#94a3b8" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></g>
<text x="194.3" y="211.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="139.1" y="264.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="157.6" y="263.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p2</text><text x="182.4" y="255.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="219.6" y="266.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p2</text><text x="219.6" y="292.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="207.5" y="268.5" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p3</text><text x="207.5" y="399.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text>
<g data-rol="swc1" data-x="105.0" data-y="288.0" data-ancho="52.0" data-alto="24.0" transform="translate(105.0,288.0) scale(1.0)"><rect x="-24" y="-10" width="48" height="20" rx="3" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-14" y1="-3" x2="8.8" y2="-4.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="10,-3 6.8,-1.0 6.8,-5.0" fill="#7c4dff"/><line x1="14" y1="3" x2="-11.2" y2="1.8" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-10,3 -6.8,1.0 -6.8,5.0" fill="#7c4dff"/><path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="#7c4dff" stroke-width="1.4"/></g>
<g data-rol="rte1" data-x="235.0" data-y="162.0" data-ancho="38.0" data-alto="38.0" transform="translate(235.0,162.0) scale(1.0)"><circle r="15.5" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-3" y1="0" x2="-12.7" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-11.5,0 -8.1,-2.2 -8.1,2.2" fill="#7c4dff"/><line x1="3" y1="0" x2="10.3" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="11.5,0 8.1,2.2 8.1,-2.2" fill="#7c4dff"/><line x1="0" y1="-3" x2="-1.2" y2="-12.7" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,-11.5 2.2,-8.1 -2.2,-8.1" fill="#7c4dff"/><line x1="0" y1="3" x2="-1.2" y2="10.3" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,11.5 -2.2,8.1 2.2,8.1" fill="#7c4dff"/></g>
<g data-rol="swa1" data-x="235.0" data-y="246.0" data-ancho="52.0" data-alto="24.0" transform="translate(235.0,246.0) scale(1.0)"><rect x="-24" y="-10" width="48" height="20" rx="3" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-14" y1="-3" x2="8.8" y2="-4.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="10,-3 6.8,-1.0 6.8,-5.0" fill="#7c4dff"/><line x1="14" y1="3" x2="-11.2" y2="1.8" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-10,3 -6.8,1.0 -6.8,5.0" fill="#7c4dff"/><path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="#7c4dff" stroke-width="1.4"/></g>
<g data-rol="wsp1" data-x="235.0" data-y="330.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,330.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp2" data-x="235.0" data-y="414.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,414.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<text x="70.0" y="292.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">swc1</text>
<text x="235.0" y="115.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">rte1</text><text x="235.0" y="127.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.46.1.1/24</text>
<text x="235.0" y="218.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">swa1</text>
<text x="253.0" y="357.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp1</text><text x="253.0" y="369.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="235.0" y="441.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp2</text><text x="235.0" y="453.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
</g>
</svg>


*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `lan` | `10.46.1.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router | 1 | `lan` | management (derived) | cores=2, disk=1, memory=512 |
| `swa1` | switch | 2 | `lan`, `lan`, `lan` | management (derived) | cores=2, disk=1, memory=512 |
| `swc1` | switch | 2 | `lan`, `lan` | management (derived) | cores=2, disk=1, memory=512 |
| `wsp1` | workstation | 3 | `lan` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp2` | workstation | 3 | `lan` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `c_rte1e1_swc1e1` | `rte1e1` (ether1) | `swc1e1` (ether1) | `10.46.1.0/24` |
| `c_swc1e2_swa1e1` | `swc1e2` (ether2) | `swa1e1` (ether1) | `10.46.1.0/24` |
| `c_swa1e2_wsp1e1` | `swa1e2` (ether2) | `wsp1e1` (ether1) | `10.46.1.0/24` |
| `c_swa1e3_wsp2e1` | `swa1e3` (ether3) | `wsp2e1` (ether1) | `10.46.1.0/24` |

Configured areas: `addresses`, `dhcp_server`, `services`, `snmp`, `users`.

<!-- netlabs:end -->
