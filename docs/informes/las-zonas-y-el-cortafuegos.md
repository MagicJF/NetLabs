# Zones, Firewalls and the Engine That Draws Them

*A segmented teaching network built entirely through an API, where the topology is data and every
number is derived.*

---

## Abstract

This is a written record of how one network laboratory — three zones, two firewalls, sixteen guests,
eight networks — was designed, drawn, deployed and repaired inside an Ansible engine that only speaks
the Proxmox HTTP API. It is not a product announcement. It is the reasoning, in order, including the
parts that were wrong first: the drawing that lied about where a cable goes, the firewall that left
its own administrator outside, the server that was published with nothing behind it. Each mistake is
here with the rule it produced, because the rule is the only thing that survives.

The engine has no state file. What exists is read from the hypervisor at every run, and every
identifier, MAC address, management address and cable name is derived from what the engine finds.
That single constraint explains almost every decision that follows.

---

## 1. Why a segmented laboratory

A flat network teaches addressing and nothing else. Every question worth asking in network security
is a question about a boundary: *what may cross here, in which direction, and who decided it*. If the
laboratory is one bridge with twenty guests on it, those questions have no answer, because there is no
boundary to ask about.

So the laboratory declares three zones and two devices whose only job is to separate them:

```mermaid
flowchart TB
  subgraph net["The invented internet"]
    cloud["rtp1 · edge<br/>198.18.0.1"]
  end
  rte1["rte1 · carrier router<br/>10.89.0.1"]
  subgraph per["Perimeter"]
    fwi1["fwi1 · 3 legs<br/>10.89.0.2 · 10.82.0.1 · 10.91.0.1"]
  end
  subgraph seat["Sede · 10.82.0.0/16"]
    swc1["swc1 · core"]
    rta1["rta1 · Sales"]
    rta2["rta2 · Engineering"]
  end
  subgraph dmz["DMZ · 10.90.0.0/24"]
    fwi2["fwi2 · 10.91.0.2 · 10.90.0.1"]
    svd1["svd1 · web 443"]
  end
  cloud --> rte1 --> fwi1
  fwi1 --> swc1
  swc1 --> rta1
  swc1 --> rta2
  fwi1 -->|"10.91.0.0/30"| fwi2 --> svd1
```

Three properties matter here, and they are all visible in the diagram:

1. **The DMZ does not hang off the core switch.** It hangs off the perimeter firewall's third leg,
   crosses two points of address space (`10.91.0.0/30`, `10.90.0.0/24`) and reaches the seat only
   through `fwi2` and then `fwi1`. A compromised DMZ host has two policies between it and a
   workstation, not a shared broadcast domain.
2. **Every `/30` is a corridor, not a network.** `10.89.0.0/30` and `10.91.0.0/30` exist so that two
   devices have somewhere to meet. Nothing lives there.
3. **The seat is not one network either.** `10.82.0.0/16` is a *space*; Sales (`10.82.55.0/24`) and
   Engineering (`10.82.66.0/24`) are networks inside it, each behind its own router.

The distinction between a space and a network — a box that contains boxes versus a box that contains
equipment — is what makes the drawing legible later, and it is also what broke it first (§6).

---

## 2. Four invariants, and what each one costs

The engine is small on purpose. Four rules hold it together, and every one of them was paid for.

**The laboratory is data.** `labs/i_acme_zonas_y_cortafuegos/i_acme_zonas_y_cortafuegos.yml` declares
roles, device types, ports, cables, and what to configure inside. It never names a VLAN, a MAC, an
identifier or a management address. If a line of engine code mentions `fwi1` or `10.90.0.0/24`, that
line is a bug even when it works — the second laboratory would inherit a decision that belongs to the
first.

**Nothing that can be derived is declared.** The engine picks the lowest free identifier in the
cluster, names each guest after its role (`fwi1`: two letters of type, one of function, the ordinal),
derives the MAC from that identifier, and derives the management address from the site's management
space. Declaring them would be a file that lies the moment someone touches the hypervisor.

**No blind waiting.** There is no `sleep 300` anywhere. Every wait is a condition with a cap, and when
the cap expires the run fails. A generous sleep hides exactly the failure you were looking for.

**What is not demonstrated is not done.** Every "it works" in this document is followed by the command
that produced it. Where the evidence is missing, it says so.

One consequence worth stating explicitly, because it shapes the rest: **there is no state file**. The
engine reads the hypervisor at every run and compares what it finds with what the laboratory declares
— in both directions. What is declared and missing gets created; what exists, carries the laboratory's
mark and is not declared gets removed. Counting only one of those two directions is how a laboratory
ends up "correct" with garbage inside it.

---

## 3. A policy, not a list of commands

The first version of this laboratory had no way to express filtering. A router could be given
addresses, routes, NAT and a DHCP server — the things that make a network *work* — but not the things
that make it a *boundary*. There was nothing to declare, so there was nothing to draw, and the drawing
said "trust" everywhere.

The `firewall` area (ADR 0050) introduced one idea: **the laboratory declares a policy — an ordered
list of rules per chain — and the engine writes it, in order, and recognises it later by what it
does.** The vocabulary is closed:

```yaml
firewall:
  input:
    - {action: accept, connection_state: [established, related], comment: lo que vuelve}
    - {action: accept, in_interface: nucleo, protocol: tcp, dst_port: 22, comment: la sede la administra}
    - {action: drop, comment: lo demás no}
  forward:
    - {action: accept, connection_state: [established, related], comment: lo que vuelve}
    - {action: accept, in_interface: nucleo, out_interface: paso_dmz, protocol: tcp, dst_port: 443}
```

*(Abridged. The real rule also pins the destination —`dst_address: 10.90.0.10/32`—; a rule that
accepts 443 anywhere is a policy, and this document will not teach a wider one than the laboratory
runs.)*

Three decisions are hidden in those nine lines.

**Closed vocabulary over expressive power.** `accept`, `drop`, `reject`; a protocol; ports; states;
addresses; `log`; `comment`. Nothing else. A laboratory that needs a rule the vocabulary cannot say is
telling us the vocabulary is wrong — which is a design conversation, not a YAML escape hatch.

**Order is content.** Two policies with the same rules in different order are different policies. So
the engine compares rules by a *behavioural signature* — action, protocol, ports, addresses, states,
interfaces, comment — not by RouterOS's internal identifier, and it rewrites the whole prefix when
the signature changes. Reordering the YAML reorders the device.

**Comments are part of the identity.** The comment in the YAML is the comment on the device. That is
how a person reading `ip/firewall/filter` six months later knows which line of which laboratory wrote
which rule.

---

## 4. Publishing a service is two rules, not one

The DMZ exists to be reached from outside. Reaching it needs a translation *and* a permission at every
device the packet crosses — one `dstnat` on the edge and one filter rule on each firewall along the
path — and the interesting part is that neither is useful alone:

```mermaid
sequenceDiagram
  participant W as Worker (internet)
  participant R as rtp1 (edge)
  participant F1 as fwi1 (perimeter)
  participant F2 as fwi2 (DMZ)
  participant S as svd1:443
  W->>R: TCP dport 443, arriving on salida_wan
  Note over R: nat dstnat<br/>in salida_wan, tcp/443 → 10.90.0.10:443
  R->>F1: routed as 10.90.0.0/24 → 198.18.0.2, then transito
  Note over F1: forward: transito → paso_dmz<br/>tcp/443 → 10.90.0.10/32
  F1->>F2: across the /30 corridor
  Note over F2: forward: paso_dmz → dmz<br/>tcp/443
  F2->>S: delivered
  S-->>W: reply follows established/related
```

The `nat` area (ADR 0051) gained an inbound form — `{in: …, protocol: …, dst_port: …, to: …}` — that
becomes a `dstnat` rule on the device that owns the public side. The filter rules that let the
translated packet through are declared in the `firewall` area of each device it crosses, with the
destination written explicitly.

That explicitness is the point. A translation without a permission is a service nobody can use; a
permission without a translation is a hole that reaches nothing. Publishing a service means declaring
both, in every place that owns one — three declarations in this laboratory (one `dstnat`, two filters),
each of them written where the device that applies it lives.

---

## 5. The management plane is not the laboratory's business

Here is the bug that took the longest to see, because it only appears after everything else works.

A security laboratory's whole purpose is to end its `input` chain with `drop`. That is correct, and it
is exactly what locks the engine out: the engine configures RouterOS over its REST API, through the
management leg. After the first `apply` that ends in `drop`, the device stops answering REST, the
engine cannot finish configuring the laboratory, and the only way back in is the hypervisor console.
The same cut lands on a second path: Linux guests behind a firewall are configured over SSH, so a
`drop` in `forward` also leaves them unreachable — created and unconfigurable.

The naive fix is to write the management rule in the laboratory's YAML — and it is wrong twice. It
makes every security laboratory repeat a rule that has nothing to do with its story, and it makes the
laboratory responsible for a path the laboratory does not own: the management network is the *site's*,
not the laboratory's.

ADR 0053 moved it into the engine. Before writing the declared prefix, the engine prepends an `accept`
rule for the management leg in **`input`**, and — this is the part that was missing at first — in
**`forward`** as well:

```mermaid
flowchart LR
  A["admin host<br/>10.30.0.x"] -->|"vmbr30"| B["router's mgmt leg<br/>(ether8)"]
  B --> C{"input chain"}
  C -->|"accept: mgmt leg"| D["the router itself"]
  B --> E{"forward chain"}
  E -->|"accept: mgmt leg"| F["guests behind it"]
  C -.->|"later: drop"| X["everything else"]
  E -.->|"later: drop"| X
```

Without the `forward` rule, the router itself answers but nothing behind it does — and a DMZ server
that is only reachable *through* two firewalls is unreachable from the management plane. The engine
writes both, the laboratory writes neither, and the rule is written with a comment that says where it
came from.

---

## 6. Drawing the zones: the first drawing was wrong

The engine generates the topology diagram from the same declaration it deploys — the same data, two
outputs. It is an SVG embedded in the laboratory's page and shipped beside it, so the picture can be
opened, shared and diffed.

The first version of the drawing was, in the owner's words, *"deja que desear"*. Three complaints, and
each one was a real defect rather than a matter of taste:

**The DMZ looked like a branch of the core switch.** It was not — it hangs off the perimeter
firewall's third leg — but it was drawn in the same band, at the same height, next to Sales and
Engineering. A reader concluded what the geometry said, not what the cables said. The fix was not a
nudge: an area that contains other areas stopped stretching its neighbours, and each network got back
the height its contents need.

**Two `/30` corridors were drawn as rooms.** The rule *"all networks in a plan measure the same"* was
written for the leaf networks that hold equipment, and it silently captured the corridors too. Two
point-to-point links became two bands of 1000×430 points. Worse than wasteful: a large box around a
cable between two devices reads as *"something lives in here"*, and anything crossing it looks like it
is escaping.

The fix introduced a distinction the declaration already had — a network with equipment versus a
corridor with a name:

| | before | after |
| --- | --- | --- |
| Transit `/30` | 1000 × 430 | 1000 × 71 |
| DMZ-to-perimeter `/30` | 1000 × 430 | 1000 × 71 |
| Whole drawing | 1128 × 2031 | 1128 × 1144 |

**The corridors claimed width they did not occupy.** With the bands thin, the two cables between the
devices on their borders read as what they are: a link crossing a named segment. The picture lost 44%
of its height and gained the one thing it was missing — a reader can now see that trust boundaries are
thin, and that what is inside them is nothing.

Every box in the SVG declares what it is (`data-pasillo="0|1"`), so the checks can distinguish a
corridor from a network without guessing from its height. A test that has to be excluded by eye is a
test that can be wrong.

---

## 7. What review found that a green pipeline did not

The laboratory passed `./netlabs check` — every structural rule, every identity derivation, every
diagram test — and could not have been deployed. An external reviewer read the declaration and found
seven things, six of them real bugs:

| Finding | What it would have done |
| --- | --- |
| The seat router routed towards an address in no network of its own | The seat had no path to the perimeter |
| The perimeter's default route pointed at itself | Nothing left the laboratory |
| A published 443 with no service behind it | A published refusal |
| `firewall` was deployed with `image=None` | The guest asked to import `import/None` |
| The management leg was not accepted in `forward` | The DMZ server was unreachable from the engine |
| The DMZ had no egress | The server could not install its own packages |

Two of those were *engine* bugs, not laboratory bugs, and that is the useful part of the exercise:
a green pipeline proves the declaration is internally consistent, not that it is true. The laboratory
had never been applied. The first `apply` is the only test that counts.

The lesson written into the engine: a device type that routes is a routing hop. Firewalls were being
excluded from the set of devices the engine may use as a gateway, so every space that only a firewall
touched had no route from the management plane — the engine would have created a DMZ server and then
been unable to configure it. Fixed in `_rutas`, with a test that renames a router into a firewall and
asserts its zone still gets a route.

---

## 8. What the checks prove, and what they do not

The suite is not a formality; each test exists because something failed. Two kinds of claim follow, and
they are not the same kind of thing: **[suite]** means a test asserts it on every run, without a
hypervisor; **[deployment]** only becomes true when `apply` runs and its output is pasted next to the
claim. A document that blurs the two ends up asserting things nobody measured.

- **[suite]** Derivation is a pure function: identifiers, names, MACs, management addresses and cable
  names come from (what exists, what is declared), and are tested with invented worlds.
- **[deployment]** Identity does not repeat. Two laboratories deployed at once never share a number —
  verified by reading the cluster, not by reasoning about the code.
- **[deployment]** The engine is idempotent in the strict sense: the second `apply` writes nothing. If
  it writes, some decision was made by accident.
- **[deployment]** The difference runs both ways. Declared-but-missing and present-but-undeclared are
  two separate counts, and both must be zero.
- **A corridor is a band, not a box.** Every area marked as a corridor must be at most 90 points tall,
  at least three times wider than tall, and contain no areas — and at least one laboratory must declare
  one, so the test cannot pass by finding nothing.
- **Behavioural signatures, not identifiers.** Changing a rule's order changes the policy; changing its
  comment changes its identity.

What they do not prove: that the thing works. For that there is one command and its output, and the
laboratory is deployed by it or it is not deployed at all.

---

## 9. Limits, stated plainly

- **The vocabulary is small.** No address lists, no connection marks, no rate limits, no `mangle`. The
  moment a laboratory needs one of those, the answer is a design conversation, not a YAML key.
- **Some rules cannot be said.** "The DMZ may reach anywhere except the seat" has no expression in the
  closed vocabulary: there is no negation. So the DMZ egress is written by port and by source address,
  out towards the transit — and the seat is kept out of reach by the perimeter's own policy, where the
  only forwarded path towards the seat that does not exist is the one that is not written: anything the
  DMZ sends towards `nucleo` from `nucleo` falls into the final `drop` on `fwi1`. The limit is real
  even though the boundary holds: the rule that stops it is implicit, and an implicit rule is one
  nobody reads.
- **Remote access is not built yet.** A mobile worker reaching this laboratory over an encrypted tunnel
  is a design in progress: it needs a concentrator, a network for the peers, a decision about where the
  keys come from (derived from the site's secret, or held as state) and a published UDP port on the
  site's edge. The engine covers the first two today. The other two are decisions, not code, and they
  are being taken in the open.
- **One laboratory, one owner.** The engine does not touch what it did not create, even when it is
  wrong. That is a safety property and also a limitation: a leftover from a renamed laboratory stays
  until someone removes it on purpose.

---

## Appendix — the declaration, in full

<!-- Si el lector quiere ver el fichero entero, está en labs/i_acme_zonas_y_cortafuegos/. Es la única
     fuente de verdad: este documento lo describe, no lo sustituye. -->

The laboratory is one YAML file: eight networks, sixteen guests, fifteen cables, two firewalls and
twenty-seven rules. It names no address that could be derived, and no device that does not have a role
in the story. Everything else in this document — the addressing, the management addresses, the MAC
addresses, the cable names, the diagram — is a consequence of it.
