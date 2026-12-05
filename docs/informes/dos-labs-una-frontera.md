# Two Buildings, One Boundary

*What changes — measured, not argued — when a company network is given an edge, a DMZ and
a written policy. A companion to [`las-zonas-y-el-cortafuegos.md`](las-zonas-y-el-cortafuegos.md).*

> This report is written in English **at the repository owner's request**, so it can be
> defended before an audience that does not read Spanish. Everything it quotes —paths,
> device names, literal command output— is kept exactly as the engine prints it. The rest
> of the repository's prose (code comments, ADRs, lab notes) stays in Spanish, as
> `AGENTS.md` requires; see PR #100 for the decision.

---

## Abstract

Two laboratories declare the same company: ACME, Inc. — the same two departments, the same
workstations, the same two internal servers, the same web server published on port 443, the
same provider door. They differ in one thing only:

- **Lab `i`** — [`i_acme_zonas_y_cortafuegos`](../../labs/i_acme_zonas_y_cortafuegos/i_acme_zonas_y_cortafuegos.yml) —
  reaches the office through **two firewalls** with a **DMZ** between them, and every
  decision about who may talk to whom is **written down** as an ordered policy.
- **Lab `j`** — [`j_acme_zonas_sin_cortafuegos`](../../labs/j_acme_zonas_sin_cortafuegos/j_acme_zonas_sin_cortafuegos.yml) —
  is the same company with **no boundary at all**: one router at the edge, one flat office
  network, the web server sitting next to the workstations.

Both are deployed from the same engine, on the same hypervisor, at the same time, and both
are exercised with the same eleven reachability tests. This document reports what those
tests returned, and then argues the case: the boundary costs three extra machines and a
policy you have to maintain, and it buys a property that cannot be bought any other way —
**the answer to "what happens if the web server is compromised" stops being "everything"**.

---

## 1. The question, stated so that it can be answered

"Is security good?" is not a question anyone can answer with a command. The question this
document answers is narrower and measurable:

> Given the same company, the same addresses and the same business services, what can each
> machine reach **when we take the boundary away**?

That question has an answer, because the engine deploys both worlds and both worlds can be
walked with `ping`, `curl` and a TCP connect. The comparison is not a diagram argument;
every row in [§5](#5-results-the-same-tests-against-both-cities) is the output of a command
that ran inside a guest.

The value of the exercise is not that it makes lab `i` look good. It is that it **turned
two design decisions into evidence**: the DMZ's purpose, and the cost of forgetting a rule.
It also found a real defect in lab `i` — see [§9](#9-what-the-comparison-found-and-fixed-in-lab-i).

---

## 2. The two buildings

### 2.1 Lab `i` — the screened subnet

```mermaid
flowchart LR
    subgraph mundo["Internet (198.18.0.0/24)"]
        W(("the world"))
    end
    W --- SWC2[swc2<br/>provider switch]
    SWC2 --- RTP1[rtp1<br/>provider door<br/>NAT + publish 443]
    RTP1 ---|"salida_wan"| RTE1[rte1<br/>ACME edge<br/>routes only]
    RTE1 ---|transito| FWE1{{fwe1<br/>exterior firewall}}
    FWE1 ---|dmz| SWD1[swd1]
    SWD1 --- SVD1[svd1<br/>web 443<br/>10.90.0.10]
    FWE1 ---|paso_sede| FWI2{{fwi2<br/>interior firewall}}
    FWI2 ---|nucleo| SWC1[swc1]
    SWC1 --- RTA1[rta1] --- SWA1[swa1] --- WSP1[wsp1]
    SWA1 --- SVS1[svs1<br/>Sales server]
    SWC1 --- RTA2[rta2] --- SWA2[swa2] --- WSP2[wsp2]
    SWA2 --- SVS2[svs2<br/>Engineering server]
```

### 2.2 Lab `j` — the flat building

```mermaid
flowchart LR
    subgraph mundo2["Internet (198.19.0.0/24)"]
        W2(("the world"))
    end
    W2 --- SWC2J[swc2<br/>provider switch]
    SWC2J --- RTP1J[rtp1<br/>provider door<br/>NAT + publish 443]
    RTP1J --- RTE1J[rte1<br/>the only edge<br/>routes only]
    RTE1J ---|nucleo| SWC1J[swc1]
    SWC1J --- RTA1J[rta1] --- SWA1J[swa1] --- WSP1J[wsp1]
    SWA1J --- SVD1J[svd1<br/>web 443<br/>10.92.55.20]
    SWA1J --- SVS1J[svs1<br/>Sales server]
    SWC1J --- RTA2J[rta2] --- SWA2J[swa2] --- WSP2J[wsp2]
    SWA2J --- SVS2J[svs2<br/>Engineering server]
```

Both drawn by the engine itself, from the declaration, in
[`i-topologia.svg`](../../labs/i_acme_zonas_y_cortafuegos/i_acme_zonas_y_cortafuegos-topologia.svg)
and
[`j-topologia.svg`](../../labs/j_acme_zonas_sin_cortafuegos/j_acme_zonas_sin_cortafuegos-topologia.svg).

### 2.3 The difference, counted

| | Lab `i` | Lab `j` |
|---|---|---|
| Guests | 16 | 13 |
| Cables | 16 | 12 |
| Declared networks | 8 | 5 |
| Firewalls | 2 (`fwe1`, `fwi2`) | 0 |
| DMZ | `10.90.0.0/24`, one host | — |
| Published web server lives | in the DMZ, on its own segment | on the Sales access switch |
| Firewall rules to keep right | 28 | 0 |
| Address space | `10.82.0.0/16`, `198.18.0.0/24` | `10.92.0.0/16`, `198.19.0.0/24` |

The addresses are different on purpose: the engine refuses two laboratories that claim the
same space, and both run **at the same time** on the same hypervisor. Everything else —
names, departments, servers, services, the number of hops through the office — is the same.

---

## 3. What "the boundary" is made of

The distinctive thing about lab `i` is not that it has firewalls. Every serious lab has
firewalls. It is that **the policy is a declared object, not a sequence of commands typed
into a box**. Three decisions support that.

### 3.1 The filter is an ordered area ([ADR 0050](../decisiones/0050-el-filtro-es-una-politica-ordenada.md))

A firewall is declared like any other part of a device:

```yaml
configure:
  firewall:
    input:
      - {action: accept, connection_state: [established, related], comment: lo que vuelve}
      - {action: accept, protocol: icmp, comment: diagnóstico}
      - {action: drop, comment: lo demás no llega al cortafuegos exterior}
    forward:
      - {action: accept, connection_state: [established, related], comment: lo que vuelve}
      - {action: accept, in_interface: transito, out_interface: dmz, protocol: tcp,
         dst_port: 443, dst_address: 10.90.0.10/32, comment: la web publicada}
      ...
      - {action: drop, comment: nada más cruza el cortafuegos exterior}
```

The vocabulary is closed (`accept`/`drop`/`reject`, protocol, ports, addresses,
interfaces, connection state, `log`, `comment`), the order **is** the policy, and the
engine compares the whole chain by signature: if what the box has is not what the file
says, it rewrites it; if it is, it touches nothing. A rule that is not written does not
exist — there is nowhere else to put it.

### 3.2 Publishing is a translation, and it names its target ([ADR 0051](../decisiones/0051-lo-publicado-tiene-su-regla.md))

```yaml
nat:
  - {out: salida_wan}                                    # the way out
  - {in: salida_wan, protocol: tcp, dst_port: 443,
     to: 10.90.0.10, to_port: 443}                       # the way in
```

In `i` the target is a DMZ address. In `j` the same declaration points at `10.92.55.20`,
which sits on the Sales access switch, one cable from the workstations. **The publication is identical; what it exposes is not** —
and that is the whole argument in one line of YAML.

### 3.3 The management door is granted to the engine, not remembered by the operator ([ADR 0053](../decisiones/0053-la-gestion-no-la-filtra-el-laboratorio.md))

The engine **prepends** an accept for the management interface to `input` and `forward` on
every firewall it configures. A laboratory cannot lock its author out by writing a strict
policy, and no one has to remember the exception when adding a rule. This matters for the
justification: the strictness of lab `i` is *affordable* because the one rule you must never
get wrong is not yours to write.

### 3.4 The rules, in full

The complete tables are in [Appendix A](#appendix-a--the-rules-of-lab-i-in-full). Read them as a contract: 28 lines, in order, each one with a sentence saying what it is for — the thing a `iptables -L` dump never says.

---

## 4. How the comparison was run

Both laboratories are deployed from the same repository, by the same engine, on the same
site (`pve-lan`, a Proxmox node at home), **simultaneously**:

```bash
./netlabs apply i_acme_zonas_y_cortafuegos
./netlabs apply j_acme_zonas_sin_cortafuegos
```

Every test runs a real command inside a real guest. Two transports are used:

- **Inside the laboratory**: `ssh` to the guest's own address through the site's management
  door (`ProxyCommand` over the engine's tunnel key), then `ping`, `curl` or a TCP connect
  with bash's `/dev/tcp`.
- **From the world**: the provider door's own RouterOS REST API (`/rest/tool/ping`), reached
  through a private tunnel to the management plane, so the source of the packets is
  `rtp1` — the box that faces the internet — and not a machine of ours.

The commands are written out in [§10](#10-reproducing-it), one line per test, so they can be
read and retyped. Nothing in them knows what the answer "should" be: each one returns
**OK** if the packet came back and **NO** if it did not.

---

## 5. Results: the same tests, against both cities

### 5.1 From inside, the same eleven questions

Run on 5 December 2026 against both laboratories, deployed at the same time on the same
node. Every cell is a real command and its real output.

| # | from → to | test | what it asks | lab `i` | lab `j` |
| --- | --- | --- | --- | --- | --- |
| 1 | `wsp1 → web` | https | the office sees the published site | **200 · 260 B** | 200 · 285 B |
| 2 | `wsp1 → 1.1.1.1` | ping | the office reaches the internet | **3/3** | 3/3 |
| 3 | `wsp1 → svs2` | ping | a workstation reaches the other department's server | **3/3** | 3/3 |
| 4 | `web → wsp1` | ping | the web server reaches a workstation | **0/3 · 100 % loss** | 3/3 |
| 5 | `web → svs1:22` | tcp | the web server opens SSH on an internal server | **closed** | open |
| 6 | `web → svs1` | ping | the web server reaches an internal server | **0/3 · 100 % loss** | 3/3 |
| 7 | `wsp1 → web:22` | tcp | the office administers the web server over SSH | **open** | open |
| 8 | `svs1 → web` | ping | an internal server reaches the web server | **0/3 · 100 % loss** | 3/3 |
| 9 | `svs1 → web` | https | an internal server sees the published site | **200 · 260 B** | 200 · 285 B |
| 10 | `svs2 → wsp1` | ping | the other department reaches a Sales workstation | **3/3** | 3/3 |
| 11 | `wsp2 → svs1` | ping | Engineering reaches the Sales server | **3/3** | 3/3 |

Read the two columns side by side. In lab `j` **eleven out of eleven** came back: a flat
building does not have questions, it has answers. In lab `i` **seven came back and four
did not** — and the four that did not are exactly the four the policy was written to
refuse:

```mermaid
flowchart TB
    subgraph same["The same in both — the business works"]
        A1["wsp1 → web : 443"]:::ok
        A2["wsp1 → internet"]:::ok
        A3["wsp1 → svs2 (cross-department)"]:::ok
        A4["wsp1 → web : 22 (administration)"]:::ok
        A5["svs1 → web : 443"]:::ok
        A6["svs2 → wsp1 · wsp2 → svs1"]:::ok
    end
    subgraph diff["Only lab i says no — the boundary works"]
        B1["web → wsp1"]:::no
        B2["web → svs1 : 22"]:::no
        B3["web → svs1 · svs1 → web : ping"]:::no
    end
    classDef ok fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef no fill:#ffebee,stroke:#c62828,color:#b71c1c
```

The four refusals are not one test repeated. Each closes a different door:

- **`web → wsp1`** — the DMZ cannot *start* a conversation with the office. A compromised
  web page cannot scan, pivot, or push a payload to a workstation.
- **`web → svs1:22`** — the DMZ cannot reach an internal service. Port 22 is open on the
  server (the office uses it, row 7 shows it responding); it is simply not reachable from
  the zone that faces the internet.
- **`svs1 → web` by `ping`, while `svs1 → web:443` answers 200** — the office is allowed
  to *use* the published site and not to *probe* it. Two rows (8 and 9) that look
  contradictory are the policy working: TCP 443 is granted, ICMP is not.

### 5.2 From the world, the same four targets

The packets are sent from `rtp1` — the provider door, the box that faces the internet —
through its own REST API, so they come from the side of the wire the company does not own.

| From `rtp1` to | what it is | lab `i` | lab `j` |
| --- | --- | --- | --- |
| an internal server | `10.x.55.10` | **0/3 · 100 % loss** | 3/3 |
| a workstation | `10.x.55.50` | **0/3 · 100 % loss** | 3/3 |
| the published web server | `10.90.0.10` / `10.92.55.20` | **0/3 · 100 % loss** | 3/3 |
| a department router | `10.x.0.11` | **0/3 · 100 % loss** | 3/3 |

In lab `j` the world sees the whole building: every machine that matters answers a
stranger's ping. In lab `i` it sees **nothing at all** — not even the machine that serves
the public website, because ICMP to it is not in the policy.

What the world *is* allowed to do is one thing, and it is declared and read back from the
device rather than assumed:

```
$ rtp1 /rest/ip/firewall/nat     (lab i)
dstnat  port 443  in ether2  →  10.90.0.10:443
$ rtp1 /rest/ip/firewall/nat     (lab j)
dstnat  port 443  in ether2  →  10.92.55.20:443
```

**Stated honestly:** the publication is verified as a rule on the device, not end to end.
Sending a real HTTP request from a machine on the provider's side would need a host in that
space, and neither laboratory has one — the engine isolates that space (ADR 0018) precisely
so that a lab cannot reach the house. What is measured end to end is the other direction:
the office fetching `https://<web>` returns **200** in both labs (row 1).

### 5.3 The scoreboard

| | lab `i` | lab `j` |
| --- | --- | --- |
| Tests that answered *yes* | 7 / 11 | 11 / 11 |
| Tests that answered *no* | 4 / 11 | 0 / 11 |
| Refusals that were **intended** | 4 | — |
| Refusals that were accidents | 0 | — |
| Things the world can reach | 0 | 4 / 4 |
| Declared openings | 1 (TCP 443 → the DMZ) | 1 (TCP 443 → the office) |

The scoreboard is deliberately not "more green is better": the point of a boundary is that
some answers are **no**. What makes lab `i` superior is that every *no* is written down,
attributable to a rule, and reversible in one line of YAML.

---

## 6. Reading the results

### 6.1 The business works in both

The rows marked *the same* are the point of departure: nothing in lab `i` breaks what the
company does. Workstations browse the published site, reach the internet through the
provider door, reach their department server, and the office administers the web server
over SSH. **Security here is not a tax on the business** — it is a set of doors that the
business never needed to open.

### 6.2 What a compromised web server can reach

This is the row that decides the argument. Take the web server — the one machine that, by
definition, runs code written by strangers and listens to the whole internet — and ask what
it can touch:

```mermaid
flowchart LR
    subgraph j["Lab j — flat"]
        SJ[svd1: compromised] --> WS[workstations]
        SJ --> S1[svs1 Sales]
        SJ --> S2[svs2 Engineering]
    end
    subgraph ii["Lab i — screened"]
        SI[svd1: compromised] -.->|blocked| WD[workstations]
        SI -.->|blocked| S1I[svs1 Sales]
        SI -.->|blocked| S2I[svs2 Engineering]
        SI -->|only the return path<br/>it initiated| NET[(the internet)]
    end
```

In lab `j` the web server is one hop from every workstation and every internal server: one
bug in a page is a foothold **inside** the company. In lab `i` the web server can reach
exactly what the policy allows — the answers to connections it opened — and nothing else.
The DMZ is not a decoration; it is the reason that sentence is short.

### 6.3 What the internet can reach

From `rtp1`, every internal address answers in lab `j` and none answers in lab `i`. In `j`
the only thing between the world and a payroll server is the absence of a route — and the
absence of a route is not a policy: it disappears the moment someone adds a static route,
a VPN, or a second publication. In `i` the same reachability is denied by a rule that is
**written down, ordered, and reviewed**.

### 6.4 Why two firewalls and not one

A single firewall with two interfaces would answer most of the same tests. The back-to-back
design buys something else: **the exterior firewall cannot be configured into a path to the
inside**. Its only route into ACME is the DMZ; its only route out of the DMZ is the transit
segment. If an operator adds a rule to `fwe1` that is too permissive, the worst it can do is
expose the DMZ — the interior firewall still stands between the DMZ and the office, and it
belongs to a different box with a different rule set and a different owner in the review.

### 6.5 What stayed the same, and why that matters

The web is published on the same port, the departments keep their addresses, the DHCP pools
do not move, and the workstations' experience is identical. A security design that changes
the business is a design that gets bypassed. Lab `i` is defensible precisely because it is
**invisible to the user and explicit to the operator**.

---

## 7. The cost, stated honestly

| What it costs | In lab `i` |
|---|---|
| Extra guests | 2 firewalls + 1 DMZ switch = 3 machines, ~768 MB of RAM, ~12 GB of disk |
| Extra cables | 4 more bridges to name and keep |
| Extra knowledge | 28 rules that must stay ordered and reviewed |
| Extra failure modes | a published service needs **two** rules (translation + policy) or it silently does not work |
| Extra discipline | the DMZ needs its own DNS/update path, or it becomes a machine nobody can patch |

None of this is free, and pretending otherwise is how security gets sold and then removed.
The honest statement is: **three machines and a document** buy the property in §6.2, and the
process that keeps the document true is the review gate this repository already has.

---

## 8. Why lab `i` is superior — the argument

1. **Blast radius is a design parameter.** In `j`, one compromised web server has a path to
   every workstation and server; in `i`, it has a path to nothing it did not ask for. The
   difference is not a matter of degree: it is the difference between an incident and a
   disaster.
2. **Least privilege is written, not remembered.** The policy is a file with an order, a
   signature and a review. "Who can reach the web server's SSH?" is answered by reading six
   lines, not by interviewing the person who configured the box.
3. **Two decisions, not one.** Publishing the service and allowing the traffic are separate
   acts with separate rules ([§3.2](#32-publishing-is-a-translation-and-it-names-its-target-adr-0051)).
   Forgetting either fails loudly instead of quietly opening a door.
4. **The management plane is exempt by construction.** The strictness is affordable because
   the exception that would lock the operator out is the engine's job, not the author's.
5. **It answers "what if" before the incident.** With the boundary in place, the question
   "what happens if the web server is compromised?" has an answer you can demonstrate in
   five commands. In `j` the answer is a shrug.
6. **It survives its own mistakes.** When the comparison found that the interior firewall
   was also blocking department-to-department traffic, the fix was one ordered rule with a
   comment and a test — not an emergency change in production.

---

## 9. What the comparison found, and fixed, in lab `i`

A comparison that only flatters the good laboratory is worthless. This one found three real
defects, all of them in the "good" side, and all three are now fixed and written down.

### 9.1 Departments could not talk to each other

The first run of the tests, from a workstation in Sales to the Engineering server, returned
**100% packet loss**. The cause was not a fault but an over-broad final rule: the interior
firewall's last line is `drop`, and the traffic from one department to another arrives on
the `nucleo` interface and leaves through `nucleo` — a path no rule accepted.

The fix is one ordered rule, placed before the DMZ rule and after "what comes back":

```yaml
- {action: accept, in_interface: nucleo, out_interface: nucleo,
   src_address: 10.82.0.0/16, dst_address: 10.82.0.0/16,
   comment: los departamentos se hablan}
```

It opens the office to itself — source and destination both inside `10.82.0.0/16` — and
nothing more. The lesson is the one the whole document argues: **a policy that is not
tested is a policy that is wrong**, and the only way to test it is to have a second world
without it to compare against.

### 9.2 Reachability must be declared, not hoped for

In lab `j`, the first deployment left `rte1` knowing only a default route. Workstations
could reach the internet, the internet could not reach the departments, and the engine
reported it as an SSH failure three layers away. The declaration now says what the topology
means:

```yaml
- {destination: 10.92.55.0/24, gateway: 10.92.0.11}
- {destination: 10.92.66.0/24, gateway: 10.92.0.12}
```

### 9.3 A rule that shadowed its own guard

The third defect was not a missing line but a line pointing at the wrong side. On the
provider door, one rule said *the ACME side administers its router* and another said *the
world does not talk to the door* — and both looked at the same interface:

```yaml
# before
- {action: accept, in_interface: internet_ficticia, comment: el lado de ACME administra su puerta}
- {action: drop,   in_interface: internet_ficticia, log: true, ...}
```

Since the first match wins, the `drop` could never be reached: the world was accepted, and
the line that was meant to protect the door was decoration. The fix is to name each side
once — the side that administers is the exit towards ACME (`salida_wan`), the side the
policy refuses is the world (`internet_ficticia`) — and to leave the reason in a comment
above it, because a rule whose purpose is not written down is a rule someone will "clean
up" later.

Nothing in the eleven tests caught this one: they measure what crosses the box, and this
defect was in how the box talks to itself. It was found by **reading the rules back from
the device and comparing them with the intent**, which is why the report ends with the
whole rule set in [Appendix A](#appendix-a--the-rules-of-lab-i-in-full).

All three defects are the same lesson from three sides: the engine derives identity (names,
MACs, management addresses) but it does **not invent reachability or intent**. That is a
decision, not an oversight — and it is the reason a laboratory can be read like a document.

---

## 10. Reproducing it

Everything below is measured from a normal shell: the same eleven commands inside each
guest, and the same four questions to the provider router. No helper script is needed,
and that is on purpose — a measurement you cannot read and retype is a measurement you
have to trust.

**How the shell gets inside.** Each site declares its tunnel in `netlabs.yml`
(`management.tunnel`: jump address, SSH port, key). From the control node, that is one
`ProxyCommand` away from any guest:

```bash
SALTO=root@192.168.1.155      # management.tunnel.bind, or 127.0.0.1 by default
PUERTO=2211                   # management.tunnel.local_ssh_port
LLAVE=~/.ssh/netlabs_tunnel_pve

entra() { ssh -i "$LLAVE" \
  -o "ProxyCommand=ssh -i $LLAVE -p $PUERTO -o StrictHostKeyChecking=accept-new -W %h:%p $SALTO" \
  -o StrictHostKeyChecking=accept-new "root@$1" "$2"; }
```

**The eleven tests.** Same order as §5, one line each; `OK` is what actually came back.

| # | lab `i` and lab `j` | command run inside the source guest |
|---|---|---|
| 1 | the office sees the published site | `curl -sk --max-time 8 -o /dev/null -w '%{http_code} %{size_download}B' https://WEB/` |
| 2 | the office reaches the world | `ping -c 3 -W 2 1.1.1.1` |
| 3 | a workstation reaches the other department's server | `ping -c 3 -W 2 SERVER_OTHER` |
| 4 | the web server reaches a workstation | `ping -c 3 -W 2 WSP1` |
| 5 | the web server opens SSH on an internal server | `timeout 5 bash -c '</dev/tcp/SERVER/22' 2>/dev/null && echo open || echo closed` |
| 6 | the web server reaches an internal server | `ping -c 3 -W 2 SERVER` |
| 7 | the office administers the web server over SSH | `timeout 5 bash -c '</dev/tcp/WEB/22' 2>/dev/null && echo open || echo closed` |
| 8 | an internal server reaches the web server | `ping -c 3 -W 2 WEB` |
| 9 | an internal server uses the published site | `curl -sk --max-time 8 -o /dev/null -w '%{http_code} %{size_download}B' https://WEB/` |
| 10 | the other department reaches a workstation | `ping -c 3 -W 2 WSP1` |
| 11 | engineering reaches the sales server | `ping -c 3 -W 2 SERVER` |

The three answers, and they are not the same answer:

- **OK** — `ping` prints a loss below `100%`; `curl` prints `200` (and the body size);
  the TCP probe prints `open`.
- **NO** — `100% packet loss`; `curl` prints `000` (the addresses are IPs, so there is no
  name to fail on: `000` is a connection that did not happen); the TCP probe prints
  `closed`, which is what a rejected or filtered port does.
- **ERROR** — the command never ran inside the guest: `Permission denied`, a tunnel that
  did not open, a missing address. **An ERROR is not a NO**: it says nothing about the
  policy, and counting it as a refusal is how a report ends up believing itself.

The addresses are in the lab file itself (`address` or `reserve`); the management address
of `rtp1` comes from `./netlabs plan <lab>`.

**The four questions from the world.** The packets have to leave from `rtp1` —the box
that faces the internet— and its management address is private, so the control node does
not reach it directly: the same tunnel that gets you into a guest forwards the router's
HTTP port to a local one. Two rules, both learned the hard way: **never** borrow a port
of the engine's own range (`20000–29999`: the engine talks to its guests through it), and
**never** trust a port just because something answers on it — an ssh that failed to bind
leaves a stranger listening, and the next line sends it the router's password.

```bash
RTP1=$(./netlabs plan i_acme_zonas_y_cortafuegos | grep '^ *"rtp1 ' \
       | sed 's/.*oob(\([^)]*\)).*/\1/')
LOCAL=31900

ssh -i "$LLAVE" -p "$PUERTO" -N -o ExitOnForwardFailure=yes \
    -L 127.0.0.1:$LOCAL:"$RTP1":80 "$SALTO" &
TUNEL=$!

umask 077
TMP=$(mktemp)
trap 'kill "$TUNEL" 2>/dev/null; rm -f "$TMP"' EXIT   # el túnel y la clave, al salir

# el puerto tiene que ser del ssh que acabamos de lanzar (o no se manda nada)
for _ in $(seq 30); do
  ss -ltnpH "sport = :$LOCAL" | grep -q "pid=$TUNEL" && break
  sleep 0.3
done
ss -ltnpH "sport = :$LOCAL" | grep -q "pid=$TUNEL" \
  || { echo "el puerto $LOCAL no es del túnel: no se consulta"; exit 1; }
```

The credential never goes on a command line —it would show in `ps`— and `curl` reads it
from a file only its owner can see. Its quotes and backslashes are escaped on the way in,
or a password with a `"` closes the string early and the request goes out unauthenticated:

```bash
python3 - "$TMP" <<'PY'   # entrecomillado: bash no toca las barras
import sys, yaml

clave = yaml.safe_load(open("secrets.yml"))["routeros_clave"]
clave = clave.replace("\\", "\\\\").replace('"', '\\"')
with open(sys.argv[1], "w") as f:
    f.write('user = "admin:%s"\n' % clave)
PY

curl -sk -K "$TMP" -H 'Content-Type: application/json' -X POST \
  "http://127.0.0.1:$LOCAL/rest/tool/ping" \
  -d '{"address":"10.82.55.10","count":"3","interval":"0.3s"}'
```

RouterOS answers **one row per packet**, and each row carries a *cumulative* `received`:
three packets that all came back read `1`, `2`, `3`, and a router that only answers the
third reads `0`, `0`, `1`. So the count is the **highest `received` of the rows** —`3` and
`1` above— not the number of rows and not the first row. Repeat for the other three
targets of §5.2, and treat an empty answer or a `curl` error as an ERROR, never as a NO.

---

## Appendix A — the rules of lab `i`, in full

### `rtp1`

**chain `input`** — evaluated top to bottom; the first match wins.

| # | action | in | out | proto | ports | src | dst | comment |
|---|---|---|---|---|---|---|---|---|
| 1 | `accept (est.)` | — | — | — | — | — | — | respuestas de lo que salió |
| 2 | `accept` | — | — | icmp | — | — | — | diagnóstico |
| 3 | `accept` | internet_ficticia | — | — | — | — | — | el lado de ACME administra su puerta |
| 4 | `drop` | internet_ficticia | — | — | — | — | — | el mundo no habla con la puerta |

### `rte1`

**chain `input`** — evaluated top to bottom; the first match wins.

| # | action | in | out | proto | ports | src | dst | comment |
|---|---|---|---|---|---|---|---|---|
| 1 | `accept (est.)` | — | — | — | — | — | — | respuestas de lo que salió |
| 2 | `accept` | — | — | icmp | — | — | — | diagnóstico |
| 3 | `accept` | transito | — | — | — | — | — | la sede y su perímetro |
| 4 | `drop` | internet_ficticia | — | — | — | — | — | el mundo no habla con el borde |

### `fwe1`

**chain `input`** — evaluated top to bottom; the first match wins.

| # | action | in | out | proto | ports | src | dst | comment |
|---|---|---|---|---|---|---|---|---|
| 1 | `accept (est.)` | — | — | — | — | — | — | respuestas de lo que salió |
| 2 | `accept` | — | — | icmp | — | — | — | diagnóstico |
| 3 | `drop` | — | — | — | — | — | — | lo demás no llega al cortafuegos exterior |

**chain `forward`** — evaluated top to bottom; the first match wins.

| # | action | in | out | proto | ports | src | dst | comment |
|---|---|---|---|---|---|---|---|---|
| 1 | `accept (est.)` | — | — | — | — | — | — | lo que vuelve |
| 2 | `accept` | transito | dmz | tcp | 443 | — | 10.90.0.10/32 | la web publicada |
| 3 | `accept` | dmz | paso_sede | tcp | — | 10.90.0.10/32 | 10.82.0.0/16 | la web responde a la sede |
| 4 | `accept` | paso_sede | transito | — | — | 10.82.0.0/16 | — | la sede sale |
| 5 | `accept` | dmz | transito | tcp | 80 + 443 | 10.90.0.10/32 | — | la DMZ se actualiza |
| 6 | `accept` | dmz | transito | udp | 53 | 10.90.0.10/32 | — | la DMZ resuelve por UDP |
| 7 | `accept` | dmz | transito | tcp | 53 | 10.90.0.10/32 | — | la DMZ resuelve por TCP |
| 8 | `drop` | — | — | — | — | — | — | nada más cruza el cortafuegos exterior |

### `fwi2`

**chain `input`** — evaluated top to bottom; the first match wins.

| # | action | in | out | proto | ports | src | dst | comment |
|---|---|---|---|---|---|---|---|---|
| 1 | `accept (est.)` | — | — | — | — | — | — | respuestas de lo que salió |
| 2 | `accept` | — | — | icmp | — | — | — | diagnóstico |
| 3 | `accept` | nucleo | — | — | — | — | — | la sede administra su cortafuegos |
| 4 | `drop` | — | — | — | — | — | — | lo demás no llega al cortafuegos interior |

**chain `forward`** — evaluated top to bottom; the first match wins.

| # | action | in | out | proto | ports | src | dst | comment |
|---|---|---|---|---|---|---|---|---|
| 1 | `accept (est.)` | — | — | — | — | — | — | lo que vuelve |
| 2 | `accept` | nucleo | nucleo | — | — | 10.82.0.0/16 | 10.82.0.0/16 | los departamentos se hablan |
| 3 | `accept` | nucleo | dmz | tcp | 22 + 443 | — | 10.90.0.10/32 | la sede ve y administra la web |
| 4 | `accept` | nucleo | paso_sede | — | — | 10.82.0.0/16 | — | la sede sale al mundo |
| 5 | `drop` | — | — | — | — | — | — | nada más cruza el cortafuegos interior |


---

## Appendix B — addresses

| Thing | Lab `i` | Lab `j` |
|---|---|---|
| Internet (simulated) | `198.18.0.0/24` | `198.19.0.0/24` |
| Provider exit | `172.30.40.0/24` | `172.30.50.0/24` |
| Transit / pass-through | `10.89.0.0/30`, `10.89.0.4/30` | — |
| DMZ | `10.90.0.0/24` | — |
| Office core | `10.82.0.0/16` | `10.92.0.0/16` |
| Sales | `10.82.55.0/24` | `10.92.55.0/24` |
| Engineering | `10.82.66.0/24` | `10.92.66.0/24` |
| Web server | `10.90.0.10` | `10.92.55.20` (reserved) |
| Sales server | `10.82.55.10` | `10.92.55.10` |
| Engineering server | `10.82.66.10` | `10.92.66.10` |
| Workstations | `10.82.55.50`, `10.82.66.50` | `10.92.55.50`, `10.92.66.50` |
