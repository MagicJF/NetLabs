# The office, with somebody deciding

This is the second round of the small business: the same six people, the same
server, the same services — and for the first time, a device whose only job is to
decide who may talk to whom.

Read [`k_small_business`](../k_small_business/k_small_business.md) first. That page
is the company before this one: it explains who works there, what the office owns,
why the router is an RB5009 and the switch a CRS310, and what every cable carries.
None of that changed. Repeating it here would make two pages that drift apart; this
one starts where that one stops.

| | `k_small_business` | this lab |
| --- | --- | --- |
| devices in the rack | router + switch | router + **firewall** + switch |
| networks | one (`/24`) | **three** (office, server room, transit) |
| who decides | nobody | `fwe1`, by rule |
| what is logged | nothing | every refusal, with a reason |
| server | on the office wire | on a cable of its own |
| office → server | every port | one port (445) |
| server → office | everything | nothing |
| world → office | everything the router could route | nothing |

If you only remember one sentence: **`k` had a door and no wall; this one has a wall
with a door in it, and the door has a list.**

## 1. The problem, stated without jargon

In `k` the company was connected and nothing more. That is not a mistake, it is a
stage — but it has consequences that are worth naming before fixing them, because a
fix you cannot describe is a fix you cannot check.

**What a stranger could do.** From the internet, anything that found the office could
reach the router itself: it was configured to route, and it had no rule saying who
may speak to it. From any desk — Antonio's, the spare one, a laptop with a piece of
malware on it — you could reach every other desk, the server on *every* port it
runs, and the router's management interface. From the server you could reach every
desk. The office was one room with no internal doors.

**Why that happens, mechanically.** A router forwards packets it knows how to
deliver. It is a delivery service, not a guard: unless you give it rules, "I can
reach it" and "I am allowed to reach it" are the same sentence. The switch is worse
still — it forwards frames by MAC address and has no opinion at all. So in `k` there
was, literally, **no device between the parts of the company whose job was to say
no.** Everything was reachable because everything was routable or switchable, and
those are not the same thing as permitted.

**The three specific flaws**, in the order this lab fixes them:

1. **The door forwarded everything it could route.** The office was reachable from
   the internet the moment something knew its address.
2. **The server shared a wire with the desks.** A compromised desk was one hop from
   the two things the company cannot afford to lose, and there was no device in
   between to refuse the second hop.
3. **Nothing recorded a decision.** There were no decisions. So nobody could answer
   "is anything being blocked?" — a question that, in `k`, had the honest answer
   "nothing is blocked, nothing *can* be".

## 2. The words you need, from zero

Nothing here assumes you have studied security. Six ideas carry the whole page.

**Frame and packet.** A *frame* is what a switch moves: a chunk of data with MAC
addresses, never leaving the local network. A *packet* is what a router moves: a
chunk with IP addresses, crossing between networks. Same data, two envelopes, and
the difference decides who can inspect it.

**Switch.** Forwards frames inside one network, by MAC address. It is fast and it is
blind: it has no rules and no memory of who is allowed to talk to whom. A switch can
no more refuse a frame than a cable can.

**Router.** Joins two networks and forwards packets between them. It *does* look at
each packet — which is exactly why a policy can be attached to it. This is the whole
trick of the lab: **a firewall is a router that says no.** It can only refuse what it
forwards, which is why the desk-to-desk problem survives (see §9) — that traffic
never reaches it.

**Firewall.** A device (or a role) that, for every packet crossing it, evaluates an
ordered list of rules and takes the first match: accept, drop (silent), or reject
(polite refusal). Order matters more than content: the first rule that matches wins,
so "accept what comes back" has to sit above the rules that would otherwise kill the
return traffic.

**Zone.** A network on its own leg of the firewall. A zone is what a policy can have
an opinion about: "the office", "the server room". Two machines in the same zone are
invisible to the firewall — it never sees their traffic. That single sentence
explains almost every limitation in this page.

**Stateful filtering.** The firewall remembers conversations. When a desk opens a
connection to the internet, the firewall records it; when the answer comes back it is
`established` and accepted without a new decision. Anything arriving that is not part
of a conversation the office started is `new`, and `new` is what the policy judges.
This is why a single rule — "accept established and related" — is not a hole: it only
lets through answers to questions we asked.

**NAT.** Address translation: it rewrites the source address of outgoing packets so
that private addresses can use one public address. It is *not* security. It happens
to hide the office as a side effect, but nothing about NAT decides who may pass; the
door could translate and still forward everything, which is precisely what `k` did.

**DMZ.** A zone for the machines you publish to the internet, deliberately outside
the office and between two filters. This lab has none, and that is a decision, not an
omission: nothing here is published. The day somebody wants the intranet reachable
from outside, a DMZ becomes the right answer — publishing a service on the same
network as the desks is how a small company loses its files to a web bug.

## 3. The expert's toolkit, and what we kept

Asked to secure a six-person office, a network security engineer has a menu. The
useful part of this page is not the choices, it is the menu — because the same menu
returns at every size, only the prices change.

**1. Filter at the border — close the door.** Rules on the device that faces the
internet: what comes back is allowed, what arrives uninvited is not.
*Stops* the office being reachable from outside. *Costs* a handful of rules and the
discipline of logging them. **Kept**, on `rte1` for its own management and on `fwe1`
for everything that crosses.

**2. Zones and a policy between them.** Split the network into parts that mean
something (office, servers) and put a device between them that evaluates traffic.
*Stops* lateral movement between zones, and lets "the server" be reachable only on
the ports its services use. *Costs* a device, cables, and one more thing to keep
patched. **Kept** — this is the core of the lab.

**3. Separation of duties.** The router routes; the firewall decides. One device, one
job, so that "why is this blocked?" has exactly one file to look in.
*Costs* one guest on the hypervisor. **Kept**, and it is the reason the policy is
readable in one place.

**4. VLANs — one cable, many networks.** The textbook way to segment without buying
cables: tagged frames on a trunk, one VLAN per zone, the firewall routing between
them. *Stops* the same things as zones, with less copper. *Costs* a switching
capability the engine does not model today (its bridges are dumb cables by design),
plus a switch configuration that is easy to get wrong. **Not now**: with seven hosts
and a spare port, a second cable is cheaper than a new capability — and the honest
reason is recorded here rather than discovered later by someone reading the YAML.

**5. Isolate the switch ports.** Private-VLAN-style isolation: each port sees the
uplink and nothing else, so desks cannot reach each other even inside one subnet.
*Stops* desk-to-desk traffic — the piece this lab cannot do. *Costs* one small engine
capability. **Next round**, deliberately (§9).

**6. Harden the hosts.** Patching, no root over SSH, keys instead of passwords,
updates applied on their own. *Stops* most of what actually happens to small
businesses. *Costs* almost nothing. **Next round**: it is application-level work, and
it would hide the network lessons if mixed into this one.

**7. Watch what the rules do.** Ship refusals to the console the site already runs,
alarm on the interesting ones. *Stops* the slow decay where a rule is quietly
"temporarily" opened and nobody notices. *Costs* a rule with `log: true` on it.
**Half kept**: the rules log, on the device (`log: true` on all three refusals). The
trip to the console is not written yet — see §4.4 — because it needs a field the
engine does not have.

**8. Out of scope, and why.** Intrusion detection, a proxy, 802.1X, a SIEM: all real,
all defensible, all requiring someone to read what they produce. A six-person company
that cannot staff an alarm queue does not get value from a tool that produces more
alarms — it gets noise and a false sense of safety. The same reason applies to
application security here: an open Samba share is a decision this round does not
touch, because the question "who may reach the server" and the question "who may read
a file on it" are different questions, and mixing them would hide both.

**What we did not choose, in one line each:** no VLANs (engine, and a cable was
cheaper); no switch isolation yet (next round, it is the only way to get the desks
apart); no host hardening yet (application-level, next round); no IDS/proxy/NAC
(nobody to read the output); no DMZ (nothing is published).

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## m_small_business_secured
Address spaces: `10.111.0.0/16`, `10.112.0.0/24`

### Topología

![Plano de m_small_business_secured](m_small_business_secured-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `salida_wan` | `172.30.80.0/24` |
| `transito` | `10.111.99.0/30` |
| `oficina` | `10.111.10.0/24` |
| `sala_servidores` | `10.112.0.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router · RB5009UG+S+IN | 1 | `e1`→`salida_wan`, `e2`→`transito` | management (derived) | cores=1, disk=1, memory=256 |
| `fwe1` | firewall · RB5009UG+S+IN | 2 | `e1`→`transito`, `e2`→`sala_servidores`, `s1`→`oficina` | management (derived) | cores=2, disk=1, memory=512 |
| `swc1` | switch · CRS310-8G+2S+IN | 3 | `e1`→`oficina`, `e2`→`oficina`, `e3`→`oficina`, `e4`→`oficina`, `e5`→`oficina`, `e6`→`oficina`, `s1`→`oficina` | management (derived) | cores=1, disk=1, memory=128 |
| `svs1` | server | 4 | `sala_servidores` | `10.112.0.11/24` | cores=1, disk=4, memory=512 |
| `wsp1` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp2` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp3` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp4` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp5` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |
| `wsp6` | workstation | 4 | `oficina` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `m_rte1e2_fwe1e1` | `rte1e2` (ether2) | `fwe1e1` (ether1) | `10.111.99.0/30` |
| `m_fwe1s1_swc1s1` | `fwe1s1` (sfp-sfpplus1) | `swc1s1` (sfp-sfpplus1) | `10.111.10.0/24` |
| `m_fwe1e2_svs1e1` | `fwe1e2` (ether2) | `svs1e1` (ether1) | `10.112.0.0/24` |
| `m_swc1e1_wsp1e1` | `swc1e1` (ether1) | `wsp1e1` (ether1) | `10.111.10.0/24` |
| `m_swc1e2_wsp2e1` | `swc1e2` (ether2) | `wsp2e1` (ether1) | `10.111.10.0/24` |
| `m_swc1e3_wsp3e1` | `swc1e3` (ether3) | `wsp3e1` (ether1) | `10.111.10.0/24` |
| `m_swc1e4_wsp4e1` | `swc1e4` (ether4) | `wsp4e1` (ether1) | `10.111.10.0/24` |
| `m_swc1e5_wsp5e1` | `swc1e5` (ether5) | `wsp5e1` (ether1) | `10.111.10.0/24` |
| `m_swc1e6_wsp6e1` | `swc1e6` (ether6) | `wsp6e1` (ether1) | `10.111.10.0/24` |

Configured areas: `addresses`, `agente`, `dhcp_server`, `directories`, `dns`, `files`, `firewall`, `logging`, `nat`, `packages`, `routes`, `services`, `snmp`, `users`.

<!-- netlabs:end -->

## 4. What we built

### 4.1 One more device, and the shape it makes

`fwe1` is a MikroTik RB5009 — the same model as the door, because the company already
buys that model and a firewall that needs its own snowflake is a firewall nobody will
replace in five years. It has three legs, and each one is a zone:

- **`transito` → `rte1`** (`10.111.99.0/30`): a `/30` because there are exactly two
  devices on that cable, so the address plan says so. This is the way out.
- **`oficina` → `swc1`** (`10.111.10.1/24`): the office's default gateway, its DHCP
  server, and its resolver.
- **`sala_servidores` → `svs1`** (`10.112.0.1/24`): one cable, one server, one zone.

`rte1` still routes — to the world — and still translates. It has **no forwarding
rules at all**, on purpose: the company's policy lives in one place, and a second
place with a second opinion is how you get a network where nobody can explain why
something is blocked.

```
 Internet 172.30.80.0/24
      │ ether1
   ┌──┴──┐
   │rte1 │  the door: routes, translates, decides nothing about the office
   └──┬──┘
      │ ether2 · 10.111.99.0/30
   ┌──┴──────────────┐
   │     fwe1        │  the policy: three legs, one ordered list
   └──┬───────────┬──┘
      │ sfp1      │ ether2 · 10.112.0.0/24
   ┌──┴──┐     ┌──┴──┐
   │swc1 │     │svs1 │  the server room: one cable, its own /24
   └──┬──┘     └─────┘
      │ e1…e6 · 10.111.10.0/24
   wsp1 … wsp6
```

### 4.2 The zones, drawn as what they are

A zone is not a box in a diagram, it is a leg of the firewall. What follows is the
same network as the plan above, drawn to show **what may cross** — green arrows are
rules, red ones are the absence of a rule, which is also a decision:

![La cadena física y la lista de reglas de fwe1](m_small_business_secured-politica.svg)

*The physical chain above, and below it the list `fwe1` applies to every packet it forwards. A tick is a rule; a cross is a decision not to write one — and those are the ones that get logged.*

### 4.3 The policy, rule by rule

The list is read top to bottom and the first match wins. Both chains are shown; each
rule carries the reason it exists, because a rule without a reason is the first thing
someone deletes at 2 a.m.

**`input` — who may speak to the firewall itself.** Short by design: the only things
this box needs to hear are DHCP and DNS from the two networks it serves.

| # | rule | why |
| --- | --- | --- |
| 1 | accept, on the management leg | the engine reaches the box through here (ADR 0053); it is not the policy, it is the way in |
| 2 | accept `established, related` | answers to what it asked |
| 3 | accept `icmp` | diagnostics; a silent firewall is unmaintainable |
| 4 | accept `udp` from office to 67 | the desks ask for addresses |
| 5 | accept `udp` from office to 53 | DNS |
| 6 | accept `tcp` from office to 53 | the same question, when the answer does not fit in a datagram |
| 7 | accept `udp` from server room to 53 | the server resolves too |
| 8 | accept `tcp` from server room to 53 | over either protocol |
| 9 | drop from office, **log** | the office routes through it and cannot log into it |
| 10 | drop from transit, **log** | nor does anything from outside |
| 11 | drop, **log** | and nothing else reaches the firewall |

**`forward` — what crosses it.** Seven rules, four of them acceptances and three refusals, in this order:

| # | rule | why |
| --- | --- | --- |
| 1 | accept `established, related` | what comes back costs nothing |
| 2 | accept office → server room, `tcp` 445 | the shared folder — named as a port, not as "the server" |
| 3 | accept office → transit | the office goes out; without this the wall would also be a prison |
| 4 | accept server room → transit | the server patches itself; a server that cannot update is compromised by a 2023 bug |
| 5 | drop server room → office, **log** | the server never starts a conversation with a desk |
| 6 | drop from transit, **log** | the world does not come in |
| 7 | drop, **log** | and nothing else crosses |

Three of these deserve the sentence that makes them understandable:

- **Why 445, and not the server's address.** A rule that accepted "the server"
  would also open the SSH it runs, and the SSH is exactly what an attacker on a
  compromised desk would look for. Filtering by port says *what* the office needs,
  not *who* it can reach — and when the server grows a third service, the rule has to
  be changed by someone who thought about it.
- **Why 80 was here and is not any more.** The internal test (§7) found the intranet
  page answering anyone, without credentials, with `svs1`, `10.112.0.11`, the office
  subnet and the share path written into its HTML. A page that hands out the map of
  the building to whoever opens it does not belong in front of a door: the rule lost
  `80` and the office can no longer open it. The server still serves it — the change
  is in the policy, not on the machine, which is the whole difference between
  *hardening a box* and *deciding who may talk to it*. What used to be an `HTTP 200`
  is now a refusal with a name, `fw-no-cross`, and a line in the log.
- **Why the server may go out but not in.** It needs the internet for updates and
  nothing else. It has no reason to open a connection to a desk; if one appears in
  the log, that is a sentence worth reading.

### 4.4 The log line, and the alarm that now leaves the device

Rule 6 of `forward` is the one that refuses the world, and it is the one rule with a
reason to be watched continuously: if it ever stops matching, either the office has
been opened by mistake or the network has changed shape without anybody saying so.

The three refusals of `forward` carry `log: true`, and that can be read off the device:

```
$ /ip firewall filter print where action=drop
 6  chain=forward action=drop in-interface=ether1 log=yes  ... the world does not come in
```

**What is done:** the refusals are recorded with the interface they came in on, and the
firewall now declares `logging: {enabled: true}`. The engine gives it the site's syslog
destination —the management address of the console's guest, derived from its vmid— and
one rule per topic (`critical`, `error`, `warning`, `firewall`), so a refusal leaves the
device and is stored by the console (ADR 0061). Where it goes and on which port is the
site's business: no address is written in this lab.

**What is measured, and where:** not in this lab. `n_registros_a_la_vista` is the MVP
built for it —a router, a desk and one cable— and a refused connection from the desk was
read back from the console's `syslog` table, tied to the router by its source address. The
steps and the two lines are in that lab's page.

**What is still not done, said plainly:** the alarm itself. The console stores the line;
turning it into an alarm is a rule of the node's event processing policy, which the engine
does not write. Until that rule exists, the log is kept and can be read, but nobody is
woken up by it. A firewall whose alarm is announced and never rings is worse than one that
admits it is quiet — and it still is, one step further along.

## 5. How the engine writes this

Nothing here was typed into RouterOS. The engine reads the YAML and produces the
configuration, which matters for one reason: **the page and the network cannot
disagree**, because both come from the same declaration.

- `fwe1` is declared with a role prefix that says what it is — `fw` — and the engine
  checks it against the declared type instead of guessing. A firewall is a real
  MikroTik, not a Linux box pretending.
- The three legs are three networks in the YAML; each cable becomes a bridge on the
  hypervisor named after the lab and both endpoints (`m_fwe1e2_svs1e1`), so two labs
  never share a wire.
- The **management leg is not the lab's**. Every network device keeps a port outside
  every bridge, on the site's management network, and the engine writes an `accept`
  for it *before* the first rule of the lab — input and forward. That is not a hole in
  the policy: it is the door the engine and the console use, and it exists in every
  lab, declared or not (ADR 0053). Without it, `apply` would cut its own path to the
  guest it just created, and the failure would look like a broken firewall.
- The desks' reservations are written on `fwe1`, because it is the device that serves
  DHCP for the office. Same last octets as `k` (`.21`–`.26`), so the people who read
  both pages are not made to translate.
- `rte1` knows both zones by **declared routes**, not by inference: a router that
  guesses where a network is becomes the source of the next outage.
- The engine reaches every guest through the management network, and to do that it
  puts **one route per address space** on the management guest, pointing at *the first
  routing device whose declaration carries a leg inside that space*. That is why
  `fwe1` is declared before `rte1` in the YAML: the office's gateway is the firewall,
  and a route that pointed at the door would enter the office by the wrong side of the
  policy — the packets would be dropped by the very rule this lab is about, and the
  symptom would be an SSH timeout with nothing in the log to explain it. This is not a
  trick of this file; it is a rule of the engine, and it is written here because the
  first version of this lab got it wrong and spent an afternoon proving it.
- Only `rte1` translates. Translating twice would make every log line say "the
  firewall" instead of "the desk that did it", and the log is half of this lab.

## 6. Three conversations, walked packet by packet

Before the commands, the picture: what actually happens, in order, for the three
things this policy is about. Each row is a real request from this lab.

![Las tres conversaciones y la regla que decide cada una](m_small_business_secured-conversaciones.svg)

*The same three flows the next section measures. Rule numbers are the ones in §4.3.*

## 7. Before and after, measured

Each claim is a command, run on both labs. `k` is still deployed, so the two answers
exist at the same time — that is the point of keeping it.

Both labs are deployed at the same time. `wsp1` is the same person at the same desk
in both, with the same client tools; only the address block changes (`10.110.x` in `k`,
`10.111.x` here), because two labs side by side cannot share one.

**From a desk** (`10.110.10.21` in `k`, `10.111.10.21` here):

| what the desk tries | `k_small_business` | this lab |
| --- | --- | --- |
| reach the internet (`ping 1.1.1.1`) | 0% loss | **0% loss** |
| open the intranet (`curl http://<server>/`) | HTTP 200 | **times out** (see §7.1) |
| list the shared folder (`smbclient`) | `README.txt` | **`README.txt`** |
| connect to the server's SSH (port 22) | OPEN | **blocked** |
| connect to the server's web and file ports (80, 445) | OPEN · OPEN | **blocked · OPEN** |
| log into its gateway (22, 80, 8291) | OPEN · OPEN · OPEN | **blocked · blocked · blocked** |
| ping the desk next to it | OPEN | OPEN (see §9) |

**From the server to a desk** — the direction nobody thinks about:

```
k$ ping -c2 10.110.10.21   →  2 packets transmitted, 2 received, 0% packet loss
m$ ping -c2 10.111.10.21   →  2 packets transmitted, 0 received, 100% packet loss
```

**From the door to the office** — what something on the internet would do:

```
k$ (on rte1) ping 10.110.10.21   →  3 sent, 3 received, 0% packet loss
m$ (on rte1) ping 10.111.10.21   →  3 sent, 0 received, 100% packet loss
```

And the firewall's own counters, read after those tests on the deployment day, say
*why* — every number is a rule doing its job (§7.1 has the reading from the day the
page was closed):

| packets | rule |
| --- | --- |
| 270 069 | accept — what comes back costs nothing |
| 18 | accept — files and the intranet page, while 80 was still open (office → server, 445 and 80) |
| 90 | accept — the office goes out |
| 51 | accept — the server room updates and resolves |
| **2** | **drop — the server does not reach into the office** |
| **6** | **drop — the world does not come in** |
| 30 | drop — and nothing else crosses the firewall |

Two pings from the server, six packets from the door: the refusals are not a claim in a
document, they are a counter that moved when the packets arrived. That is the whole
difference between `k` and this lab — not fewer open ports on paper, but a device in
the middle that counts what it refuses.

### 7.1 The day the page was closed

The `forward` rule that admits the office into the server room used to accept `445`
and `80`; it accepts `445`. One line of the lab file, and the engine rewrote the
device's rule list and nothing else: the identity in the plan is the same before and
after (same vmids, same MACs, same cables), and a second `apply` writes nothing.

Measured from `wsp5` (`10.111.10.25`) with the same tools as the table above:

```
$ curl -sS -m 8 http://10.112.0.11/
curl: (28) Connection timed out after 8001 milliseconds

$ timeout 5 bash -c "</dev/tcp/10.112.0.11/445"   → open
$ smbclient -L 10.112.0.11 -N                     → Sharename   shared
$ ping -c2 1.1.1.1                                → 0% loss, 6.2 ms
```

The silence is the point, and it is a different silence from aiming at a subnet that
does not exist: the packet arrives at `fwe1`, matches nothing until the last rule, and
is refused **with a name**. The device's counters, read straight after:

```
2   120 B   accept   the shared folder (445)    ← the two SYNs of the 445 check
7   420 B   drop     and nothing else crosses    ← the refused 80s
0     0     drop     the server does not reach into the office
```

Seven packets refused and nothing accepted for the page: the policy changed in a file
and the counter on the device moved to prove it. That is the difference between a
change someone made and a change someone can show.

A login banner is a promise, and the desks were still making one the wall refuses: the
`motd` of all six workstations announced `Intranet: http://10.112.0.11/`. The same
change dropped the line, so the screen a person reads when they sit down now names only
the share — the thing the policy still lets them open. A banner that advertises a URL
the firewall drops is a support ticket written in advance.

## 8. What this buys you

- **A compromised desk cannot reach the server's SSH.** It can read the share, and not
  the intranet page any more — the one line that separates "the company works" from
  "the company exposes its own map".
- **The server cannot start a conversation with the office.** The direction that
  matters in a ransomware story is not the one people think about: it is the server
  reaching the desks.
- **Nothing on the internet reaches the office.** Not the router's management, not a
  service, not an experiment.
- **A desk cannot log into its own gateway** — it routes through it, and that is all.
- **Every refusal is written down**, with the rule that produced it and the leg it
  arrived on. Getting those lines to the console and raising the alarm on the one that
  matters is the small piece still missing (§4.4), and it is a change to the engine,
  not a hole in this policy.

## 9. What this does not fix, and the next round

Said plainly, because a security page that only lists wins is a sales page.

- **Desks can still reach each other.** They are in the same `/24` on the same switch;
  their frames never touch `fwe1`, so no rule can refuse them. Writing "drop desk to
  desk" in this YAML would produce a document that claims something the network does
  not do. The fix is **switch port isolation** — each port sees the uplink and
  nothing else — and it needs a small capability the engine does not have yet: a
  switch area that says which ports may talk. That is the next round, and it is the
  honest half of the "D" option.
- **The application layer is untouched.** The share is still `guest ok` and the intranet
  still speaks plain HTTP with no account per person — it is simply no longer reachable
  from the office. Deliberate: this round is about the network, and closing a port is
  not the same as fixing a page.
- **One device, one point of failure.** If `fwe1` stops, the office loses its gateway
  and its DHCP. A real deployment pairs it or keeps a cold spare; this lab does not,
  and pretending otherwise with a second firewall would teach the wrong lesson at this
  size.
- **Nothing is published**, so there is no DMZ — and no certificate, no reverse proxy,
  no exposure to protect. When that changes, the menu in §3 comes back out and a DMZ
  is the first thing on it.
- **No detection.** The firewall refuses and logs; it does not notice patterns. That
  is the tool that needs a person to read it, and this company does not have one yet.
- **The devices are not hidden from each other, but their chatter is.** MikroTik boxes
  announce themselves on every cable (MNDP, UDP 5678 to the broadcast address): `rte1`
  on the transit and `swc1` in the office. That announcement is useless here —the lab
  declares every device and every cable, so nothing is discovered— and, while the
  firewall logged it, it reached the phone as an alarm every quarter of an hour. The
  policy drops it **before** the logged refusals and without a log line: it is not a
  refusal somebody should read. Measured: 369 lines before the rule, zero after.
- **`svs1` runs one of Samba's two daemons, not both.** `nmbd` is NetBIOS name
  service: it shouts the server's name at its segment's broadcast (UDP 137/138) so a
  Windows box can find `\\svs1\shared` without an address. Nobody here looks the share
  up by name —it is reached at 10.112.0.11— and the shout never crosses the firewall
  anyway. It was logged as a refusal and pushed to the phone every quarter of an hour,
  so the cause is switched off instead of the symptom muted: `services: {nmbd: false}`
  in the lab file, converged by the engine. Measured: `nmbd` `inactive`/`disabled`, no
  socket on 138, and `smbclient -L 10.112.0.11 -N` from `wsp1` still lists `shared`.
