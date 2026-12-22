# The office, with somebody reading the web before the server does

This is the third round of the small business. [`k_small_business`](../k_small_business/k_small_business.md)
is the company connected; [`m_small_business_secured`](../m_small_business_secured/m_small_business_secured.md)
put a wall around the server room and a list on the door. This lab adds the layer `m` could
not have: a machine that reads the request before the server answers it.

Read `m` first. Who works here, which addresses the desks keep, why the router is an RB5009
and the switch a CRS310, why the transit is a `/30` — none of that changed, and repeating it
would make two pages that drift apart. This one starts where that one stops.

| | `k` | `m` | this lab |
| --- | --- | --- | --- |
| decides who may talk | nobody | `fwe1`, by rule | `fwe1`, by rule |
| decides what they may say | nobody | nobody | **`svw1`, by inspecting it** |
| zones | one | three | **four** (+ DMZ) |
| office → intranet page | direct | direct, port 80 | **only through the WAF** |
| office → share (445) | direct | direct | direct |
| DMZ → office | — | — | nothing, and logged |

If you only remember one sentence: **`m` decided who knocks; this one decides whether the
envelope is allowed in.**

## 1. What a packet filter cannot do

`m`'s policy says "the office reaches `10.112.0.11` on 80". It is a good rule and it cannot be
made better *as a rule*: a packet filter reads the header of a packet, and the difference
between `GET /` and `GET /?q=<script>alert(1)</script>` is not in the header. Both are TCP to
port 80 with the flags of an ordinary conversation. A firewall that wanted to tell them apart
would have to open the payload, understand HTTP, and keep state per request — and at that
point it is not a firewall any more, it is a proxy with a policy nobody reads.

So the web path gets a third device, in a zone of its own, whose only job is that difference.
Three sentences, one per device:

- the office reaches **the WAF** on 80, and only on 80;
- the WAF reaches **the intranet server** on 80 — one protocol, one port, one address;
- the server answers **the WAF**, and does not know that anything else exists.

## 2. The zone, and why it is a zone and not a rule

A DMZ is not "a network inside the firewall" as a figure of speech: it is a third leg, so that
traffic between it and the other two zones is *routed through the box that decides*. `fwe1`
grows a fourth address (`10.114.0.1/24`) on `ether3`, and the WAF hangs from it on a cable of
its own. Nothing else lives there. That is what makes "the DMZ does not reach the office" a
sentence with a mechanism behind it — the packets arrive at `fwe1`, and there is a rule waiting
for them with a log line attached.

The office lost a rule and gained one: `oficina → sala_servidores` now names **445 and only
445**. The web moved to `oficina → dmz` on 80, and the server room is no longer open to a
desk on port 80 at all. That single edit is the whole point of the lab, and it is why a test
from a desk can tell the two paths apart with `curl` and nothing else.

## 3. The device: nginx, ModSecurity, and the Core Rule Set

`svw1` is a Debian 13 container: nginx in front, ModSecurity in **blocking** mode
(`SecRuleEngine On`), and the OWASP CRS fed by the distribution's packages
(`modsecurity-crs`, `libnginx-mod-http-modsecurity`). One server block, on 80, `default_server`,
with `modsecurity on` and a `proxy_pass` to the intranet that keeps the original `Host`. Nothing
else listens, nothing else is installed, and `curl` is there for the tests rather than for the
service.

Three details that are easy to get wrong and are declared explicitly:

- **The engine's include roots are two.** Debian puts `crs-setup.conf` and the two exclusion
  files under `/etc/modsecurity/crs/`, and the rules under `/usr/share/modsecurity-crs/rules/`.
  Neither path is interchangeable, and both wrong gives a proxy that answers `200` to an attack
  while `nginx -t` is delighted.
- **The default site is emptied, not deleted.** It claims `default_server` on 80, so leaving it
  gives two default servers and nginx refuses to start. The engine writes files and does not
  know how to remove them (`AGENTS.md` §3), so `/etc/nginx/sites-available/default` is rewritten
  with a comment and no servers: the symlink stays, the package's file stays, and the box has
  exactly one default server.
- **The resolver is written and it points at `fwe1`.** A static host learns nothing over DHCP.
  The firewall answers DNS on the DMZ leg (`udp`/`tcp` 53), which is also what lets `apt-get`
  resolve anything during the first apply.

## 4. Why the WAF is a `server` and not a new type

It is a Linux container with packages, files and a service — the exact shape the engine already
deploys for `svs1`. A new type would duplicate five layers to gain a name, so the name gained a
function letter instead: `server` now admits `w` (waf), and the device is `svw1` everywhere.
The reasoning and the discarded alternatives are in
[ADR 0065](../../docs/decisiones/0065-un-waf-es-un-servidor-con-letra-de-funcion.md).

## 5. The DMZ's way out, and why it is web only

A DMZ that cannot update itself is a DMZ that gets compromised by a bug somebody else fixed in
2023. So there is a rule out — and it is the narrowest shape that still lets a package manager
work: `tcp 80` and `tcp 443` towards the transit, nothing else. Repositories follow redirects to
mirrors, and both speak those two ports. `DNS` is not in that rule because it never leaves the
lab: the WAF asks `fwe1`, which is its gateway.

The alternative shape — no egress at all, packages baked into a template — was rejected: it
would put the cost of one lab into an artifact the whole site has to maintain, and it would make
the DMZ a zone that cannot be patched. The lab already proves the other path works, because
`svs1` installs Samba and nginx the same way, through `fwe1` and the door.

## 6. What this lab does not do

- **No TLS.** The office reaches the WAF on 80 and 443 is not open at all: a rule that opens a
  port nothing answers describes a service the lab does not have. That round adds the port and
  the certificate together, and it will be one rule wide.
- **No VLANs.** The office is still one broadcast domain; a rule cannot keep one desk from
  another inside it.
- **SMB stays direct.** A WAF is an HTTP device. Pretending it filters a file share would be a
  rule that lies about what it protects, so 445 goes straight and says so.
- **No publishing.** Nothing here is reachable from the internet, on purpose: this lab is about
  what happens to a request the office makes, not about serving strangers.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## o_small_business_waf
Address spaces: `10.114.0.0/16`, `10.115.0.0/24`

### Topología

![Plano de o_small_business_waf](o_small_business_waf-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `salida_wan` | `172.30.90.0/24` |
| `transito` | `10.114.99.0/30` |
| `dmz` | `10.114.0.0/24` |
| `oficina` | `10.114.10.0/24` |
| `sala_servidores` | `10.115.0.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router · RB5009UG+S+IN | 1 | `e1`→`salida_wan`, `e2`→`transito` | management (derived) | cores=1, disk=1, memory=256 |
| `fwe1` | firewall · RB5009UG+S+IN | 2 | `e1`→`transito`, `e2`→`sala_servidores`, `e3`→`dmz`, `s1`→`oficina` | management (derived) | cores=2, disk=1, memory=512 |
| `swc1` | switch · CRS310-8G+2S+IN | 3 | `e1`→`oficina`, `e2`→`oficina`, `e3`→`oficina`, `e4`→`oficina`, `e5`→`oficina`, `e6`→`oficina`, `s1`→`oficina` | management (derived) | cores=1, disk=1, memory=128 |
| `svs1` | server | 4 | `sala_servidores` | `10.115.0.11/24` | cores=1, disk=4, memory=512 |
| `svw1` | server | 4 | `dmz` | `10.114.0.11/24` | cores=1, disk=4, memory=512 |
| `wsp1` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp2` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp3` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp4` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp5` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp6` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `o_rte1e2_fwe1e1` | `rte1e2` (ether2) | `fwe1e1` (ether1) | `10.114.99.0/30` |
| `o_fwe1s1_swc1s1` | `fwe1s1` (sfp-sfpplus1) | `swc1s1` (sfp-sfpplus1) | `10.114.10.0/24` |
| `o_fwe1e2_svs1e1` | `fwe1e2` (ether2) | `svs1e1` (ether1) | `10.115.0.0/24` |
| `o_fwe1e3_svw1e1` | `fwe1e3` (ether3) | `svw1e1` (ether1) | `10.114.0.0/24` |
| `o_swc1e1_wsp1e1` | `swc1e1` (ether1) | `wsp1e1` (ether1) | `10.114.10.0/24` |
| `o_swc1e2_wsp2e1` | `swc1e2` (ether2) | `wsp2e1` (ether1) | `10.114.10.0/24` |
| `o_swc1e3_wsp3e1` | `swc1e3` (ether3) | `wsp3e1` (ether1) | `10.114.10.0/24` |
| `o_swc1e4_wsp4e1` | `swc1e4` (ether4) | `wsp4e1` (ether1) | `10.114.10.0/24` |
| `o_swc1e5_wsp5e1` | `swc1e5` (ether5) | `wsp5e1` (ether1) | `10.114.10.0/24` |
| `o_swc1e6_wsp6e1` | `swc1e6` (ether6) | `wsp6e1` (ether1) | `10.114.10.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `directories`, `dns`, `files`, `firewall`, `logging`, `nat`, `packages`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## 7. Lo que se aprendió ejecutándolo

Todavía no se ha desplegado: el laboratorio espera la aprobación de quien manda en el sitio. Lo
que sí existe es una **copia hecha a mano** de `m` (pool `x_small_business_secured`, VMIDs
9121-9140, CT 9140 en `10.113.0.11`) sobre la que se probó la idea: la página llega por el WAF,
el motor de reglas devuelve `403` a XSS, inyección SQL y salto de ruta, el servidor deja de
contestar el 80 desde un puesto y sigue contestando el 445, y el WAF no alcanza la oficina. Eso
prueba la idea, no el despliegue: la copia no la hizo el motor, no tiene sus direcciones ni sus
puentes, y sus números no son los de este laboratorio. Las cuatro pruebas, con su comando y las
dos columnas —copia y laboratorio—, están en `o_small_business_waf-waf.md`; la columna de este
laboratorio se rellena después del primer `apply`.
