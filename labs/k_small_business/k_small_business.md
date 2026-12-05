# The office network — `k_small_business`

A small business with six people, one room, one switch, one router and one server.
This page explains **what was built, why each box exists, and how to prove it works**.
It is not a configuration dump: everything numeric in here (addresses, cable names,
ports) is *derived* by the engine from the declaration, and the tables below are
regenerated from it — which is why they cannot drift from reality.

If you only read one thing: **one device, one job**. The router routes, the switch
switches, the server serves. Nothing in this network does two network jobs at once, and
nothing is hidden inside a box that "also does" something else.

## 1. Who works here

Six desks, six people — or five and a spare.

| Desk | Person | Address | Notes |
| --- | --- | --- | --- |
| `wsp1` | Antonio | 10.110.10.21 | runs the company |
| `wsp2` | Arnau | 10.110.10.22 | |
| `wsp3` | Mouad | 10.110.10.23 | |
| `wsp4` | Yu Zhou | 10.110.10.24 | |
| `wsp5` | Joan | 10.110.10.25 | |
| `wsp6` | *spare* | 10.110.10.26 | prepared for the next hire |

The addresses are *reserved* in DHCP, not typed into the machines: the desk asks for an
address, the router answers with the one that belongs to that person's network card.
Nobody has to remember an address, and nobody has to configure one by hand.

## 2. What the company bought, and why

| Qty | Device | Real model | The one job it does |
| --- | --- | --- | --- |
| 1 | `rte1` | MikroTik RB5009UG+S+IN | routes between the office and the internet |
| 1 | `swc1` | MikroTik CRS310-8G+2S+IN | switches: joins every cable into one network |
| 6 | `wsp1..6` | Debian 13 host (container) | one person's desk |
| 1 | `svs1` | Debian 13 host (container) | keeps the shared folder and serves the intranet page |

**Why a router and a switch, and not one box doing both.** A router that also switches
is the most common small-office shortcut, and it is exactly what this lab refuses: the
moment the router has two ports on the same network, it is switching, and nobody can
tell any more where routing ends. Here `rte1` has **one** leg on the office — everything
that crosses from one desk to another goes through `swc1`, and everything that leaves
the building goes through `rte1`. Two devices, two jobs, no ambiguity.

**Why a CRS310 and not a 24-port switch.** Seven devices need seven ports. The engine
reserves the last copper port (`ether8`) for its own management cable, so this switch
offers exactly seven copper ports to the office plus two 10G cages. Buying 24 ports for
seven devices is what people do when they don't know their own network; this lab does.

**Why the uplink is a cage and not a copper port.** With seven copper ports taken by the
desks and the server, and the eighth reserved for management, the only port left for
the uplink is a `sfp-sfpplus` cage — a DAC cable between the switch and the router, in
real hardware. That is why the router is an RB5009 (it has a 10G cage) and not a 5-port
hEX.

**Why the server has a static address and the desks don't.** A desk is a person: they
sit down, it works, and nobody cares which number it had last Tuesday. A server is
found *by* its address — a mounted drive, a bookmark, a backup job — so it keeps
10.110.10.11 forever, written down here and in the machine.

## 3. The network as declared

Everything between the two markers below is generated from the declaration by
`./netlabs docs`. The topology drawing, the address spaces, the network list and the
table of every cable — with both ends and the bridge the hypervisor creates for it —
come from the same source, so the picture and the reality cannot disagree.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## k_small_business
Address spaces: `10.110.0.0/16`

### Topología

<svg xmlns="http://www.w3.org/2000/svg" width="388" height="1044" viewBox="0 0 388 1044" role="img" aria-label="Plano de k_small_business">
<rect width="388" height="1044" fill="#ffffff"/>
<text x="194.0" y="28" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="15" font-weight="650" fill="#0f172a">k_small_business</text>
<text x="194.0" y="45" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" fill="#475569">10.110.0.0 - 10.110.255.255 (/16)</text>
<g transform="translate(24.0,76.0)">
<rect x="0.0" y="106.0" width="340.0" height="838.0" rx="14" fill="#3b82f6" fill-opacity="0.03" stroke="#93b4f5" stroke-width="1.4" stroke-dasharray="7 5"/><g data-area="10.110.0.0 - 10.110.255.255 (/16)" data-x="0.0" data-y="106.0" data-ancho="340.0" data-alto="838.0" data-subred="10.110.0.0 - 10.110.255.255 (/16)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="1"/><text x="16.0" y="127.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">10.110.0.0 - 10.110.255.255 (/16)</text><text x="16.0" y="142.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.110.0.0 - 10.110.255.255 (/16)</text>
<rect x="20.0" y="159.0" width="300.0" height="765.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="Office" data-x="20.0" data-y="159.0" data-ancho="300.0" data-alto="765.0" data-subred="10.110.10.0 - 10.110.10.255 (/24)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="36.0" y="180.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">Office</text><text x="36.0" y="195.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.110.10.0 - 10.110.10.255 (/24)</text><text x="36.0" y="210.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3">dhcp 10.110.10.100-199</text>
<g class="cable" data-a="rte1" data-pa="2" data-z="swc1" data-pz="8"><line x1="225.3" y1="290.0" x2="111.6" y2="547.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="1" data-z="wsp1" data-pz="1"><line x1="114.3" y1="547.0" x2="224.5" y2="369.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="2" data-z="wsp2" data-pz="1"><line x1="120.5" y1="547.0" x2="217.5" y2="453.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="3" data-z="wsp3" data-pz="1"><line x1="134.0" y1="552.6" x2="216.0" y2="526.1" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="4" data-z="wsp4" data-pz="1"><line x1="134.0" y1="571.4" x2="216.0" y2="597.9" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="5" data-z="wsp5" data-pz="1"><line x1="120.5" y1="577.0" x2="217.5" y2="671.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="6" data-z="wsp6" data-pz="1"><line x1="114.3" y1="577.0" x2="224.5" y2="755.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="7" data-z="svs1" data-pz="1"><line x1="111.6" y1="577.0" x2="225.3" y2="834.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<text x="214.8" y="323.8" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">sfp+1</text><text x="89.7" y="533.2" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">sfp+1</text><text x="165.1" y="523.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether1</text><text x="210.8" y="401.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="139.1" y="538.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether2</text><text x="198.8" y="481.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="158.7" y="554.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether3</text><text x="209.6" y="515.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="158.7" y="571.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether4</text><text x="191.3" y="581.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="176.2" y="609.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether5</text><text x="198.8" y="644.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="90.9" y="602.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether6</text><text x="210.8" y="724.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text><text x="85.1" y="614.8" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether7</text><text x="196.4" y="802.2" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">p1</text>
<g class="salida" data-salida="Internet" data-bloque="172.30.60.0 - 172.30.60.255 (/24)" data-x="98.2" data-y="46.0" data-ancho="241.8" data-alto="50.0"><polyline points="235.0,247.0 260.0,247.0 260.0,42.0 235.0,42.0 235.0,0.0" fill="none" stroke="#94a3b8" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="5 4"/><text x="266.0" y="35.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">ether1</text><text x="219.1" y="57.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">Internet</text><text x="219.1" y="71.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">172.30.60.0 - 172.30.60.255 (/24)</text></g>
<g data-rol="swc1" data-x="105.0" data-y="562.0" data-ancho="52.0" data-alto="24.0" transform="translate(105.0,562.0) scale(1.0)"><rect x="-24" y="-10" width="48" height="20" rx="3" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-14" y1="-3" x2="8.8" y2="-4.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="10,-3 6.8,-1.0 6.8,-5.0" fill="#7c4dff"/><line x1="14" y1="3" x2="-11.2" y2="1.8" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-10,3 -6.8,1.0 -6.8,5.0" fill="#7c4dff"/><path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="#7c4dff" stroke-width="1.4"/></g>
<g data-rol="rte1" data-x="235.0" data-y="268.0" data-ancho="38.0" data-alto="38.0" transform="translate(235.0,268.0) scale(1.0)"><circle r="15.5" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-3" y1="0" x2="-12.7" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-11.5,0 -8.1,-2.2 -8.1,2.2" fill="#7c4dff"/><line x1="3" y1="0" x2="10.3" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="11.5,0 8.1,2.2 8.1,-2.2" fill="#7c4dff"/><line x1="0" y1="-3" x2="-1.2" y2="-12.7" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,-11.5 2.2,-8.1 -2.2,-8.1" fill="#7c4dff"/><line x1="0" y1="3" x2="-1.2" y2="10.3" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,11.5 -2.2,8.1 2.2,8.1" fill="#7c4dff"/></g>
<g data-rol="wsp1" data-x="235.0" data-y="352.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,352.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp2" data-x="235.0" data-y="436.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,436.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp3" data-x="235.0" data-y="520.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,520.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp4" data-x="235.0" data-y="604.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,604.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp5" data-x="235.0" data-y="688.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,688.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp6" data-x="235.0" data-y="772.0" data-ancho="32.0" data-alto="28.0" transform="translate(235.0,772.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="svs1" data-x="235.0" data-y="856.0" data-ancho="26.0" data-alto="38.0" transform="translate(235.0,856.0) scale(1.0)"><rect x="-12" y="-18" width="24" height="36" rx="2.5" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><path d="M-12 -10H12M-12 -2H12M-12 6H12" stroke="#5b7793" stroke-width="1.2"/><circle cx="-7" cy="-14" r="1.7" fill="#16a34a"/><circle cx="-7" cy="-6" r="1.7" fill="#16a34a"/><circle cx="-7" cy="2" r="1.7" fill="#5b7793"/></g>
<text x="70.0" y="566.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">swc1</text>
<text x="235.0" y="209.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">rte1</text><text x="235.0" y="221.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">172.30.60.2/24</text><text x="235.0" y="233.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.110.10.1/24</text>
<text x="235.0" y="397.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp1</text><text x="235.0" y="409.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="434.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp2</text><text x="260.0" y="446.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="518.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp3</text><text x="260.0" y="530.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="602.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp4</text><text x="260.0" y="614.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="260.0" y="686.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp5</text><text x="260.0" y="698.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="235.0" y="799.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp6</text><text x="235.0" y="811.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="235.0" y="888.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">svs1</text><text x="235.0" y="900.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.110.10.11/24</text>
</g>
</svg>


*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `salida_wan` | `172.30.60.0/24` |
| `oficina` | `10.110.10.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router · RB5009UG+S+IN | 1 | `ether1`→`salida_wan`, `sfp-sfpplus1`→`oficina` | management (derived) | cores=1, disk=1, memory=256 |
| `swc1` | switch · CRS310-8G+2S+IN | 2 | `ether1`→`oficina`, `ether2`→`oficina`, `ether3`→`oficina`, `ether4`→`oficina`, `ether5`→`oficina`, `ether6`→`oficina`, `ether7`→`oficina`, `sfp-sfpplus1`→`oficina` | management (derived) | cores=1, disk=1, memory=128 |
| `svs1` | server | 3 | `oficina` | `10.110.10.11/24` | cores=1, disk=4, memory=512 |
| `wsp1` | workstation | 3 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp2` | workstation | 3 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp3` | workstation | 3 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp4` | workstation | 3 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp5` | workstation | 3 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp6` | workstation | 3 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `k_rte1p2_swc1p8` | `rte1p2` | `swc1p8` | `10.110.10.0/24` |
| `k_swc1p1_wsp1p1` | `swc1p1` | `wsp1p1` | `10.110.10.0/24` |
| `k_swc1p2_wsp2p1` | `swc1p2` | `wsp2p1` | `10.110.10.0/24` |
| `k_swc1p3_wsp3p1` | `swc1p3` | `wsp3p1` | `10.110.10.0/24` |
| `k_swc1p4_wsp4p1` | `swc1p4` | `wsp4p1` | `10.110.10.0/24` |
| `k_swc1p5_wsp5p1` | `swc1p5` | `wsp5p1` | `10.110.10.0/24` |
| `k_swc1p6_wsp6p1` | `swc1p6` | `wsp6p1` | `10.110.10.0/24` |
| `k_swc1p7_svs1p1` | `swc1p7` | `svs1p1` | `10.110.10.0/24` |

Configured areas: `addresses`, `agente`, `commands`, `dhcp_server`, `dns`, `files`, `nat`, `packages`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

### The same network, seen from the rack

The drawing above says *who is connected to whom*. This one says **where the cables go**:
the router's two legs, the switch's front panel with one badge per copper port, and the
seven devices that plug into it. The red port is the one that is not part of the office at
all — it is the engine's management cable.

<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="660" viewBox="0 0 1000 660" role="img" aria-label="Physical map of k_small_business">
<rect width="1000" height="660" fill="#ffffff"/>
<text x="500.0" y="26" font-family="'Inter','DejaVu Sans',sans-serif" font-size="16" fill="#0f172a" text-anchor="middle" font-weight="bold">k_small_business — the same network, on the floor</text>
<rect x="30" y="50" width="250" height="78" rx="36" fill="#f8fafc" stroke="#94a3b8" stroke-width="1.6"/>
<text x="155" y="80" font-family="'Inter','DejaVu Sans',sans-serif" font-size="14" fill="#0f172a" text-anchor="middle" font-weight="bold">Internet</text>
<text x="155" y="100" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10.5" fill="#475569" text-anchor="middle" font-weight="normal">172.30.60.0/24 · .1 is the wall socket</text>
<rect x="330" y="50" width="340" height="78" rx="10" fill="#ede9fe" stroke="#6d28d9" stroke-width="1.6"/>
<text x="500" y="72" font-family="'Inter','DejaVu Sans',sans-serif" font-size="13.5" fill="#4c1d95" text-anchor="middle" font-weight="bold">rte1 · RB5009UG+S+IN</text>
<text x="500" y="92" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10.5" fill="#5b21b6" text-anchor="middle" font-weight="normal">one job: route (no bridge, no switch chip)</text>
<text x="500" y="112" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10.5" fill="#5b21b6" text-anchor="middle" font-weight="normal">ether1 → internet · sfp-sfpplus1 → swc1</text>
<line x1="280" y1="89" x2="330" y2="89" stroke="#334155" stroke-width="1.6"/>
<text x="305" y="80" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#334155" text-anchor="middle" font-weight="normal">ether1</text>
<line x1="500" y1="128" x2="500" y2="186" stroke="#0f766e" stroke-width="2.2" stroke-dasharray="6 4"/>
<text x="510" y="160" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#0f766e" text-anchor="start" font-weight="normal">10G DAC — sfp-sfpplus1 ↔ sfp-sfpplus1</text>
<rect x="280" y="186" width="440" height="84" rx="10" fill="#e0f2fe" stroke="#0369a1" stroke-width="1.6"/>
<text x="500" y="210" font-family="'Inter','DejaVu Sans',sans-serif" font-size="13.5" fill="#075985" text-anchor="middle" font-weight="bold">swc1 · CRS310-8G+2S+IN</text>
<text x="500" y="230" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10.5" fill="#0369a1" text-anchor="middle" font-weight="normal">one job: switch (all ports, one broadcast domain)</text>
<text x="500" y="250" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10.5" fill="#0369a1" text-anchor="middle" font-weight="normal">8 copper + 2 cages · no address on the office LAN</text>
<line x1="500" y1="270" x2="500" y2="320" stroke="#94a3b8" stroke-width="1.6"/>
<rect x="20" y="320" width="960" height="54" rx="8" fill="#f1f5f9" stroke="#cbd5e1" stroke-width="1.6"/>
<text x="30" y="340" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#64748b" text-anchor="start" font-weight="normal">swc1 front panel</text>
<rect x="54" y="348" width="52" height="20" rx="4" fill="#ffffff" stroke="#94a3b8"/>
<text x="80" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#334155" text-anchor="middle" font-weight="normal">ether1</text>
<rect x="174" y="348" width="52" height="20" rx="4" fill="#ffffff" stroke="#94a3b8"/>
<text x="200" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#334155" text-anchor="middle" font-weight="normal">ether2</text>
<rect x="294" y="348" width="52" height="20" rx="4" fill="#ffffff" stroke="#94a3b8"/>
<text x="320" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#334155" text-anchor="middle" font-weight="normal">ether3</text>
<rect x="414" y="348" width="52" height="20" rx="4" fill="#ffffff" stroke="#94a3b8"/>
<text x="440" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#334155" text-anchor="middle" font-weight="normal">ether4</text>
<rect x="534" y="348" width="52" height="20" rx="4" fill="#ffffff" stroke="#94a3b8"/>
<text x="560" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#334155" text-anchor="middle" font-weight="normal">ether5</text>
<rect x="654" y="348" width="52" height="20" rx="4" fill="#ffffff" stroke="#94a3b8"/>
<text x="680" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#334155" text-anchor="middle" font-weight="normal">ether6</text>
<rect x="774" y="348" width="52" height="20" rx="4" fill="#ffffff" stroke="#94a3b8"/>
<text x="800" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#334155" text-anchor="middle" font-weight="normal">ether7</text>
<rect x="894" y="348" width="52" height="20" rx="4" fill="#fee2e2" stroke="#b91c1c"/>
<text x="920" y="362" font-family="'DejaVu Sans Mono',monospace" font-size="8.5" fill="#b91c1c" text-anchor="middle" font-weight="normal">ether8</text>
<rect x="24" y="470" width="112" height="96" rx="10" fill="#f8fafc" stroke="#475569" stroke-width="1.6"/>
<text x="80" y="494" font-family="'Inter','DejaVu Sans',sans-serif" font-size="12.5" fill="#0f172a" text-anchor="middle" font-weight="bold">wsp1</text>
<text x="80" y="514" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">Antonio</text>
<text x="80" y="534" font-family="'DejaVu Sans Mono',monospace" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">10.110.10.21</text>
<text x="80" y="552" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#64748b" text-anchor="middle" font-weight="normal">dhcp</text>
<line x1="80" y1="374" x2="80" y2="470" stroke="#64748b" stroke-width="1.6"/>
<rect x="144" y="470" width="112" height="96" rx="10" fill="#f8fafc" stroke="#475569" stroke-width="1.6"/>
<text x="200" y="494" font-family="'Inter','DejaVu Sans',sans-serif" font-size="12.5" fill="#0f172a" text-anchor="middle" font-weight="bold">wsp2</text>
<text x="200" y="514" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">Arnau</text>
<text x="200" y="534" font-family="'DejaVu Sans Mono',monospace" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">10.110.10.22</text>
<text x="200" y="552" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#64748b" text-anchor="middle" font-weight="normal">dhcp</text>
<line x1="200" y1="374" x2="200" y2="470" stroke="#64748b" stroke-width="1.6"/>
<rect x="264" y="470" width="112" height="96" rx="10" fill="#f8fafc" stroke="#475569" stroke-width="1.6"/>
<text x="320" y="494" font-family="'Inter','DejaVu Sans',sans-serif" font-size="12.5" fill="#0f172a" text-anchor="middle" font-weight="bold">wsp3</text>
<text x="320" y="514" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">Mouad</text>
<text x="320" y="534" font-family="'DejaVu Sans Mono',monospace" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">10.110.10.23</text>
<text x="320" y="552" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#64748b" text-anchor="middle" font-weight="normal">dhcp</text>
<line x1="320" y1="374" x2="320" y2="470" stroke="#64748b" stroke-width="1.6"/>
<rect x="384" y="470" width="112" height="96" rx="10" fill="#f8fafc" stroke="#475569" stroke-width="1.6"/>
<text x="440" y="494" font-family="'Inter','DejaVu Sans',sans-serif" font-size="12.5" fill="#0f172a" text-anchor="middle" font-weight="bold">wsp4</text>
<text x="440" y="514" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">Yu Zhou</text>
<text x="440" y="534" font-family="'DejaVu Sans Mono',monospace" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">10.110.10.24</text>
<text x="440" y="552" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#64748b" text-anchor="middle" font-weight="normal">dhcp</text>
<line x1="440" y1="374" x2="440" y2="470" stroke="#64748b" stroke-width="1.6"/>
<rect x="504" y="470" width="112" height="96" rx="10" fill="#f8fafc" stroke="#475569" stroke-width="1.6"/>
<text x="560" y="494" font-family="'Inter','DejaVu Sans',sans-serif" font-size="12.5" fill="#0f172a" text-anchor="middle" font-weight="bold">wsp5</text>
<text x="560" y="514" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">Joan</text>
<text x="560" y="534" font-family="'DejaVu Sans Mono',monospace" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">10.110.10.25</text>
<text x="560" y="552" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#64748b" text-anchor="middle" font-weight="normal">dhcp</text>
<line x1="560" y1="374" x2="560" y2="470" stroke="#64748b" stroke-width="1.6"/>
<rect x="624" y="470" width="112" height="96" rx="10" fill="#f8fafc" stroke="#475569" stroke-width="1.6"/>
<text x="680" y="494" font-family="'Inter','DejaVu Sans',sans-serif" font-size="12.5" fill="#0f172a" text-anchor="middle" font-weight="bold">wsp6</text>
<text x="680" y="514" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">spare desk</text>
<text x="680" y="534" font-family="'DejaVu Sans Mono',monospace" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">10.110.10.26</text>
<text x="680" y="552" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#64748b" text-anchor="middle" font-weight="normal">dhcp</text>
<line x1="680" y1="374" x2="680" y2="470" stroke="#64748b" stroke-width="1.6"/>
<rect x="744" y="470" width="112" height="96" rx="10" fill="#ecfdf5" stroke="#047857" stroke-width="1.6"/>
<text x="800" y="494" font-family="'Inter','DejaVu Sans',sans-serif" font-size="12.5" fill="#065f46" text-anchor="middle" font-weight="bold">svs1</text>
<text x="800" y="514" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">files + intranet</text>
<text x="800" y="534" font-family="'DejaVu Sans Mono',monospace" font-size="10" fill="#334155" text-anchor="middle" font-weight="normal">10.110.10.11</text>
<text x="800" y="552" font-family="'Inter','DejaVu Sans',sans-serif" font-size="9.5" fill="#047857" text-anchor="middle" font-weight="normal">static</text>
<line x1="800" y1="374" x2="800" y2="470" stroke="#64748b" stroke-width="1.6"/>
<text x="40" y="610" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#b91c1c" text-anchor="start" font-weight="normal">ether8 of swc1 is not a lab port: it carries the engine's management cable (OOB), outside every bridge.</text>
<text x="40" y="628" font-family="'Inter','DejaVu Sans',sans-serif" font-size="10" fill="#475569" text-anchor="start" font-weight="normal">The uplink rides the 10G cage, so seven copper ports are enough for six desks and one server — no 24-port box for seven devices.</text>
</svg>


![The office on the floor: the router, the switch's front panel, the desks and the server, with one port badge per cable.](../../docs/img/k_small_business-plano-fisico.png)

*The same drawing as an image, for readers whose viewer does not render inline SVG.*

## 4. A packet's journey

Take Antonio's desk, `wsp1`, sending a ping to `1.1.1.1` (the internet).

1. **It wakes up and asks for an address.** It broadcasts a DHCP request. `rte1` answers
   with 10.110.10.21, mask 255.255.255.0, gateway 10.110.10.1, DNS 10.110.10.1. The
   answer is not luck: the reservation is keyed to the MAC address the engine derived
   for that container.
2. **It has no idea where 1.1.1.1 is.** 1.1.1.1 is not in 10.110.10.0/24, so the packet
   goes to the gateway — the router's MAC address, resolved by ARP.
3. **The switch does its only job.** `swc1` looks at the destination MAC, finds the port
   where that MAC lives, and forwards the frame there. It does not look at IP addresses
   at all: that is not its job.
4. **The router decides.** `rte1` sees a packet for the internet. Its routing table has
   one line that matters — `0.0.0.0/0 via 172.30.60.1` — so it sends it out of
   `ether1`.
5. **The translation.** The packet leaves with a private source address, which cannot
   survive on the internet. `rte1` rewrites the source to 172.30.60.2 and remembers the
   conversation; when the answer comes back it rewrites it the other way. This is NAT,
   and it is **not** a security measure — it is the only way a private address reaches
   the world. The wall socket, 172.30.60.1, does the same thing once more on the way
   out of the building.
6. **The way back** is the reverse, and the states NAT keeps are what let the answer in.

From one desk to another (`wsp1` → `wsp2`) steps 2 to 5 never happen: the switch
forwards the frame directly, because both are in the same network. From a desk to the
server (`wsp1` → 10.110.10.11) it is the same: one hop through the switch, no router.

## 5. How to prove it works

These are the checks I ran after deploying it, and the answers that mean "correct".

**On a desk** (SSH to the container, or from the NetXMS console):

```
ip -4 addr show eth0          # inet 10.110.10.21/24 (the reserved address)
ip route                      # default via 10.110.10.1
ping -c2 10.110.10.1          # the router answers
ping -c2 10.110.10.11         # the server answers, one hop away
ping -c2 1.1.1.1              # the world answers through the door
curl -s http://10.110.10.11/  # the intranet page, served by svs1
```

**On the router** (management leg, 10.30.0.105):

```
/ip address print             # 172.30.60.2/24 on ether1, 10.110.10.1/24 on sfp-sfpplus1
/ip route print               # 0.0.0.0/0 via 172.30.60.1
/ip dhcp-server lease print   # six fixed leases, one per desk
/ip firewall nat print        # exactly one rule: chain=srcnat, out-interface=ether1
```

**From the repository** — the proof that nothing is left to do:

```
./netlabs plan k_small_business    # "nada que hacer" after the first apply
```

## 6. What this lab deliberately does not do

There is **no security layer**, on purpose, and it is worth being explicit about what
that means:

- No firewall rules anywhere. Every desk can reach every other desk, the server and the
  internet; the server can reach the desks; anything that gets in can go anywhere.
- No VLANs and no zones. The office is one broadcast domain: a broadcast from one desk
  is heard by all of them.
- The file share accepts guests without a password (`guest ok = yes`).
- The intranet page is plain HTTP, and it is not published to the internet.

This is the "before" picture. The value of drawing it honestly is that the next
iteration — a firewall, a DMZ, a rule that says *this does not pass* — can be measured
against it: the same `ping`, the same `curl`, and a different answer. A network that is
already "secure" by accident teaches nothing.

## 7. What I saw when I deployed it

Deployed on 5 December 2026, then deployed **again** to see whether the second run
would write anything. These are the answers, not the intentions.

**First `./netlabs apply k_small_business`** — nine guests created (104 → 112), the
router configured over its REST API, the switch's ports turned on and off to match the
cables, every interior configured over SSH:

```
localhost : ok=916  changed=84  failed=0   ·  ['rte1','swc1','wsp1'..'wsp6','svs1']
```

**Second `./netlabs apply k_small_business`, same file, nothing touched by hand:**

```
localhost : ok=435  changed=0   failed=0
```

Zero changes. That is what "idempotent" means here: the engine found the world it had
declared and did nothing at all. If it had written one line, some decision would have
been taken by accident.

**From Antonio's desk, `wsp1`** (a container with no configuration of its own):

```
$ ip -4 -o addr show eth0
2: eth0    inet 10.110.10.21/24 brd 10.110.10.255 scope global dynamic eth0
$ ip route
default via 10.110.10.1 dev eth0
$ ping -c2 10.110.10.1     → 2 packets transmitted, 2 received, 0% packet loss
$ ping -c2 10.110.10.11    → 2 packets transmitted, 2 received, 0% packet loss
$ ping -c2 1.1.1.1         → 2 packets transmitted, 2 received, 0% packet loss
$ curl -s http://10.110.10.11/
<h1>Small business intranet</h1>
```

The address is `dynamic` — it came from DHCP — and it is exactly the one reserved for
that desk. The three pings cross three different things: the router, the switch, and
the door. The `curl` proves the server answers through the switch without the router
ever seeing the packet.

**On `svs1`:**

```
$ systemctl is-active nginx smbd   → active / active
$ ls -l /srv/shared                → README.txt
$ bash -c 'exec 3<>/dev/tcp/127.0.0.1/445'  → port 445 listening
```

**In the console that watches the site (NetXMS):** the lab is on the map as
`k_small_business` — 9 devices, 8 cables and 2 areas — with the subnet
`10.110.10.0/24` marked as belonging to this lab, so the next `apply` or `destroy`
recognises its own work instead of guessing.

What the checks did **not** prove, and I am not claiming: nothing here tests a failure
(there is nothing that can fail yet — no rule, no filter). The first lab that adds a
firewall will need a second kind of check: one that shows what is *blocked*.
