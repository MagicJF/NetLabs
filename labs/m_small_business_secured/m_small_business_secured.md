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
| office → server | every port | two ports (445, 80) |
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

<svg xmlns="http://www.w3.org/2000/svg" width="1166" height="944" viewBox="0 0 1166 944" role="img" aria-label="Plano de m_small_business_secured">
<rect width="1166" height="944" fill="#ffffff"/>
<text x="583.0" y="28" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="15" font-weight="650" fill="#0f172a">m_small_business_secured</text>
<text x="583.0" y="45" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" fill="#475569">10.111.0.0 - 10.111.255.255 (/16) · 10.112.0.0 - 10.112.0.255 (/24)</text>
<g transform="translate(24.0,76.0)">
<rect x="0.0" y="106.0" width="1118.0" height="738.0" rx="14" fill="#3b82f6" fill-opacity="0.03" stroke="#93b4f5" stroke-width="1.4" stroke-dasharray="7 5"/><g data-area="10.96.0.0 - 10.127.255.255 (/11)" data-x="0.0" data-y="106.0" data-ancho="1118.0" data-alto="738.0" data-subred="" data-lema="" data-nube="0" data-pasillo="0" data-hijas="2"/><text x="16.0" y="127.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">10.96.0.0 - 10.127.255.255 (/11)</text>
<rect x="20.0" y="154.0" width="670.0" height="670.0" rx="14" fill="#3b82f6" fill-opacity="0.03" stroke="#93b4f5" stroke-width="1.4" stroke-dasharray="7 5"/><g data-area="10.111.0.0 - 10.111.255.255 (/16)" data-x="20.0" data-y="154.0" data-ancho="670.0" data-alto="670.0" data-subred="10.111.0.0 - 10.111.255.255 (/16)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="2"/><text x="36.0" y="175.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">10.111.0.0 - 10.111.255.255 (/16)</text><text x="36.0" y="190.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.111.0.0 - 10.111.255.255 (/16)</text>
<rect x="40.0" y="207.0" width="300.0" height="597.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="Transit" data-x="40.0" data-y="207.0" data-ancho="300.0" data-alto="597.0" data-subred="10.111.99.0 - 10.111.99.3 (/30)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="56.0" y="228.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">Transit</text><text x="56.0" y="243.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.111.99.0 - 10.111.99.3 (/30)</text>
<rect x="370.0" y="207.0" width="300.0" height="597.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="Office" data-x="370.0" data-y="207.0" data-ancho="300.0" data-alto="597.0" data-subred="10.111.10.0 - 10.111.10.255 (/24)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="386.0" y="228.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">Office</text><text x="386.0" y="243.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.111.10.0 - 10.111.10.255 (/24)</text><text x="386.0" y="258.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3">dhcp 10.111.10.100-199</text>
<rect x="798.0" y="154.0" width="300.0" height="597.0" rx="14" fill="#3b82f6" fill-opacity="0.06" stroke="#93b4f5" stroke-width="1.4"/><g data-area="Server room" data-x="798.0" data-y="154.0" data-ancho="300.0" data-alto="597.0" data-subred="10.112.0.0 - 10.112.0.255 (/24)" data-lema="" data-nube="0" data-pasillo="0" data-hijas="0"/><text x="814.0" y="175.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">Server room</text><text x="814.0" y="190.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">10.112.0.0 - 10.112.0.255 (/24)</text>
<g class="cable" data-a="rte1" data-pa="2" data-z="fwe1" data-pz="1"><line x1="212.0" y1="308.0" x2="717.0" y2="445.2" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="fwe1" data-pa="3" data-z="swc1" data-pz="7"><line x1="717.0" y1="465.0" x2="614.0" y2="512.6" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="fwe1" data-pa="2" data-z="svs1" data-pz="1"><line x1="761.0" y1="435.5" x2="932.0" y2="265.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="1" data-z="wsp1" data-pz="1"><path d="M575.7,511.0 L500.5,389.6 A4.5,4.5 0 0 1 495.8,381.9 L465.5,333.0" fill="none" stroke="#94a3b8" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="2" data-z="wsp2" data-pz="1"><line x1="569.5" y1="511.0" x2="472.5" y2="417.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="3" data-z="wsp3" data-pz="1"><line x1="556.0" y1="516.6" x2="474.0" y2="490.1" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="4" data-z="wsp4" data-pz="1"><line x1="556.0" y1="535.4" x2="474.0" y2="561.9" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="5" data-z="wsp5" data-pz="1"><line x1="569.5" y1="541.0" x2="472.5" y2="635.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="cable" data-a="swc1" data-pa="6" data-z="wsp6" data-pz="1"><line x1="575.7" y1="541.0" x2="465.5" y2="719.0" stroke="#94a3b8" stroke-width="1.6" stroke-linecap="round"/></g>
<text x="237.1" y="306.8" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e2</text><text x="691.9" y="430.3" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="693.4" y="467.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">s1</text><text x="637.6" y="493.7" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">s1</text><text x="779.4" y="427.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e2</text><text x="913.6" y="293.3" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="562.0" y="480.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="479.2" y="347.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="532.5" y="495.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e2</text><text x="491.2" y="427.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="512.9" y="489.6" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e3</text><text x="498.7" y="490.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="531.3" y="535.4" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e4</text><text x="498.7" y="545.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="532.5" y="558.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e5</text><text x="491.2" y="626.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="562.0" y="573.1" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e6</text><text x="479.2" y="706.9" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text>
<g class="salida" data-salida="Internet" data-bloque="172.30.80.0 - 172.30.80.255 (/24)" data-x="69.1" data-y="46.0" data-ancho="241.8" data-alto="50.0"><polyline points="190.0,281.0 215.0,281.0 215.0,42.0 190.0,42.0 190.0,0.0" fill="none" stroke="#94a3b8" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="5 4"/><text x="221.0" y="35.0" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" fill="#475569">e1</text><text x="190.0" y="57.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8" paint-order="stroke" stroke="#ffffff" stroke-width="3.2">Internet</text><text x="190.0" y="71.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" fill="#475569" paint-order="stroke" stroke="#ffffff" stroke-width="3">172.30.80.0 - 172.30.80.255 (/24)</text></g>
<g data-rol="fwe1" data-x="744.0" data-y="452.5" data-ancho="48.0" data-alto="28.0" transform="translate(744.0,452.5) scale(1.0)"><rect x="-23" y="-13" width="46" height="26" rx="2" fill="#fdf0f1" stroke="#d93f4c" stroke-width="1.8"/><path d="M-23 -4.3H23M-23 4.3H23" stroke="#d93f4c" stroke-width="1.4"/><path d="M-7.7 -13V-4.3M7.7 -13V-4.3M0 -4.3V4.3M-15.3 4.3V13M15.3 4.3V13" stroke="#d93f4c" stroke-width="1.4"/></g>
<g data-rol="rte1" data-x="190.0" data-y="302.0" data-ancho="38.0" data-alto="38.0" transform="translate(190.0,302.0) scale(1.0)"><circle r="15.5" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-3" y1="0" x2="-12.7" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-11.5,0 -8.1,-2.2 -8.1,2.2" fill="#7c4dff"/><line x1="3" y1="0" x2="10.3" y2="-1.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="11.5,0 8.1,2.2 8.1,-2.2" fill="#7c4dff"/><line x1="0" y1="-3" x2="-1.2" y2="-12.7" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,-11.5 2.2,-8.1 -2.2,-8.1" fill="#7c4dff"/><line x1="0" y1="3" x2="-1.2" y2="10.3" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="0,11.5 -2.2,8.1 2.2,8.1" fill="#7c4dff"/></g>
<g data-rol="swc1" data-x="585.0" data-y="526.0" data-ancho="52.0" data-alto="24.0" transform="translate(585.0,526.0) scale(1.0)"><rect x="-24" y="-10" width="48" height="20" rx="3" fill="#ffffff" stroke="#7c4dff" stroke-width="2"/><line x1="-14" y1="-3" x2="8.8" y2="-4.2" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="10,-3 6.8,-1.0 6.8,-5.0" fill="#7c4dff"/><line x1="14" y1="3" x2="-11.2" y2="1.8" stroke="#7c4dff" stroke-width="1.5" stroke-linecap="round"/><polygon points="-10,3 -6.8,1.0 -6.8,5.0" fill="#7c4dff"/><path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="#7c4dff" stroke-width="1.4"/></g>
<g data-rol="wsp1" data-x="455.0" data-y="316.0" data-ancho="32.0" data-alto="28.0" transform="translate(455.0,316.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp2" data-x="455.0" data-y="400.0" data-ancho="32.0" data-alto="28.0" transform="translate(455.0,400.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp3" data-x="455.0" data-y="484.0" data-ancho="32.0" data-alto="28.0" transform="translate(455.0,484.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp4" data-x="455.0" data-y="568.0" data-ancho="32.0" data-alto="28.0" transform="translate(455.0,568.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp5" data-x="455.0" data-y="652.0" data-ancho="32.0" data-alto="28.0" transform="translate(455.0,652.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="wsp6" data-x="455.0" data-y="736.0" data-ancho="32.0" data-alto="28.0" transform="translate(455.0,736.0) scale(1.0)"><rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="#eef5fb"/><path d="M-4 8v5h8V8" fill="none" stroke="#5b7793" stroke-width="1.6"/><rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="#5b7793"/></g>
<g data-rol="svs1" data-x="948.0" data-y="249.0" data-ancho="26.0" data-alto="38.0" transform="translate(948.0,249.0) scale(1.0)"><rect x="-12" y="-18" width="24" height="36" rx="2.5" fill="#ffffff" stroke="#5b7793" stroke-width="1.8"/><path d="M-12 -10H12M-12 -2H12M-12 6H12" stroke="#5b7793" stroke-width="1.2"/><circle cx="-7" cy="-14" r="1.7" fill="#16a34a"/><circle cx="-7" cy="-6" r="1.7" fill="#16a34a"/><circle cx="-7" cy="2" r="1.7" fill="#5b7793"/></g>
<text x="744.0" y="479.5" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">fwe1</text><text x="744.0" y="491.5" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.111.99.2/30</text><text x="744.0" y="503.5" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.112.0.1/24</text><text x="744.0" y="515.5" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.111.10.1/24</text>
<text x="162.0" y="294.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">rte1</text><text x="162.0" y="306.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">172.30.80.2/24</text><text x="162.0" y="318.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.111.99.1/30</text>
<text x="585.0" y="569.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">swc1</text>
<text x="455.0" y="274.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp1</text><text x="455.0" y="286.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="430.0" y="398.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp2</text><text x="430.0" y="410.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="430.0" y="482.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp3</text><text x="430.0" y="494.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="430.0" y="566.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp4</text><text x="430.0" y="578.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="430.0" y="650.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp5</text><text x="430.0" y="662.0" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="455.0" y="763.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">wsp6</text><text x="455.0" y="775.0" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">dhcp</text>
<text x="970.0" y="247.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="600" fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">svs1</text><text x="970.0" y="259.0" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">10.112.0.11/24</text>
</g>
</svg>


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

Configured areas: `addresses`, `agente`, `dhcp_server`, `directories`, `dns`, `files`, `firewall`, `nat`, `packages`, `routes`, `services`, `snmp`, `users`.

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

<figure>
<svg xmlns="http://www.w3.org/2000/svg" width="720" height="430" viewBox="0 0 720 430" role="img" aria-label="La cadena física del laboratorio y la lista ordenada de fwe1">
<rect width="720" height="430" fill="#ffffff"/>
<text x="360" y="24" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="14" font-weight="650" fill="#0f172a">Three zones, one device in the middle, and one ordered list</text>
<rect x="20" y="54" width="130" height="54" rx="8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5" stroke-dasharray="6 4"/>
<text x="85" y="76" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#0f172a">Internet</text>
<text x="85" y="92" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10" font-weight="400" fill="#64748b">172.30.80.0/24</text>
<line x1="150" y1="81" x2="186" y2="81" stroke="#94a3b8" stroke-width="1.7"/>
<text x="168" y="72" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" font-weight="400" fill="#64748b">e1</text>
<rect x="186" y="54" width="104" height="54" rx="8" fill="#ffffff" stroke="#7c4dff" stroke-width="1.5"/>
<text x="238" y="76" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#0f172a">rte1</text>
<text x="238" y="92" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10" font-weight="400" fill="#64748b">the door</text>
<line x1="290" y1="81" x2="322" y2="81" stroke="#94a3b8" stroke-width="1.7"/>
<text x="306" y="72" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" font-weight="400" fill="#64748b">transit</text>
<rect x="322" y="44" width="150" height="74" rx="8" fill="#fdf0f1" stroke="#d93f4c" stroke-width="1.5"/>
<text x="397" y="68" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13.5" font-weight="700" fill="#a41b26">fwe1</text>
<text x="397" y="86" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="600" fill="#a41b26">the policy</text>
<text x="397" y="103" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9.5" font-weight="400" fill="#7f1d1d">every refusal is logged</text>
<line x1="472" y1="70" x2="512" y2="58" stroke="#94a3b8" stroke-width="1.7"/>
<text x="492" y="52" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" font-weight="400" fill="#64748b">s1</text>
<line x1="472" y1="92" x2="512" y2="120" stroke="#94a3b8" stroke-width="1.7"/>
<text x="492" y="122" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" font-weight="400" fill="#64748b">e2</text>
<rect x="512" y="26" width="188" height="64" rx="8" fill="#eff6ff" stroke="#3b82f6" stroke-width="1.5"/>
<text x="606" y="48" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#1b5fa8">Office</text>
<text x="606" y="64" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10" font-weight="400" fill="#1b5fa8">10.111.10.0/24</text>
<text x="606" y="80" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9.5" font-weight="400" fill="#64748b">wsp1 … wsp6</text>
<rect x="512" y="104" width="188" height="64" rx="8" fill="#f0fdfa" stroke="#0f766e" stroke-width="1.5"/>
<text x="606" y="126" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="650" fill="#0f766e">Server room</text>
<text x="606" y="142" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10" font-weight="400" fill="#0f766e">10.112.0.0/24</text>
<text x="606" y="158" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9.5" font-weight="400" fill="#64748b">svs1 · one cable</text>
<rect x="20" y="190" width="680" height="224" rx="10" fill="#f8fafc" stroke="#e2e8f0" stroke-width="1.5"/>
<text x="38" y="214" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12" font-weight="650" fill="#334155">fwe1's list — read top to bottom, the first match wins</text>
<text x="44" y="246" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#15803d">✓</text>
<text x="64" y="246" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="400" fill="#0f172a">what comes back (established, related)</text>
<text x="682" y="246" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">free</text>
<text x="44" y="270" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#15803d">✓</text>
<text x="64" y="270" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="400" fill="#0f172a">office → server room, tcp 445 and 80</text>
<text x="682" y="270" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">files, intranet</text>
<text x="44" y="294" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#15803d">✓</text>
<text x="64" y="294" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="400" fill="#0f172a">office → internet</text>
<text x="682" y="294" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">the company works</text>
<text x="44" y="318" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#15803d">✓</text>
<text x="64" y="318" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="400" fill="#0f172a">server room → internet</text>
<text x="682" y="318" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">patches and DNS</text>
<text x="44" y="342" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#b91c1c">✗</text>
<text x="64" y="342" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="400" fill="#0f172a">server room → office</text>
<text x="682" y="342" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#b91c1c">lateral movement</text>
<text x="44" y="366" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#b91c1c">✗</text>
<text x="64" y="366" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="400" fill="#0f172a">internet → anything</text>
<text x="682" y="366" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#b91c1c">the world</text>
<text x="44" y="390" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#b91c1c">✗</text>
<text x="64" y="390" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="400" fill="#0f172a">everything else</text>
<text x="682" y="390" text-anchor="end" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#b91c1c">—</text>
<text x="38" y="402" text-anchor="start" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10" font-weight="400" fill="#64748b">✓ allowed by a rule      ✗ refused, and the refusal is logged</text>
</svg>
<figcaption>The physical chain above, and below it the list `fwe1` applies to every packet it forwards. A tick is a rule; a cross is a decision not to write one — and those are the ones that get logged.</figcaption>
</figure>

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
| 2 | accept office → server room, `tcp` 445 and 80 | the shared folder and the intranet page — named as ports, not as "the server" |
| 3 | accept office → transit | the office goes out; without this the wall would also be a prison |
| 4 | accept server room → transit | the server patches itself; a server that cannot update is compromised by a 2023 bug |
| 5 | drop server room → office, **log** | the server never starts a conversation with a desk |
| 6 | drop from transit, **log** | the world does not come in |
| 7 | drop, **log** | and nothing else crosses |

Two of these deserve the sentence that makes them understandable:

- **Why 445 and 80, and not the server's address.** A rule that accepted "the server"
  would also open the SSH it runs, and the SSH is exactly what an attacker on a
  compromised desk would look for. Filtering by port says *what* the office needs,
  not *who* it can reach — and when the server grows a third service, the rule has to
  be changed by someone who thought about it.
- **Why the server may go out but not in.** It needs the internet for updates and
  nothing else. It has no reason to open a connection to a desk; if one appears in
  the log, that is a sentence worth reading.

### 4.4 The log line, and the alarm that is not ringing yet

Rule 6 of `forward` is the one that refuses the world, and it is the one rule with a
reason to be watched continuously: if it ever stops matching, either the office has
been opened by mistake or the network has changed shape without anybody saying so.

The three refusals of `forward` carry `log: true`, and that can be read off the device:

```
$ /ip firewall filter print where action=drop
 6  chain=forward action=drop in-interface=ether1 log=yes  ... the world does not come in
```

**What is done:** the refusals are recorded, with the interface they came in on, on the
device itself.

**What is not done yet, said plainly:** shipping those lines to the console and raising
the alarm. The site's console (NetXMS) does listen for syslog, but a router only sends
its log somewhere if it is told to — and the engine today has no way to declare a syslog
target: `configure.logging` does not exist. Adding it is a change to the engine, not to
this lab, and it deserves its own step with its own tests, so it is written here as the
next increment rather than pretended as part of this one. A firewall whose alarm is
announced and never rings is worse than one that admits it is quiet.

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

<figure>
<svg xmlns="http://www.w3.org/2000/svg" width="720" height="330" viewBox="0 0 720 330" role="img" aria-label="Tres conversaciones y dónde termina cada una">
<rect width="720" height="330" fill="#ffffff"/>
<text x="360" y="24" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="14" font-weight="650" fill="#0f172a">Three conversations, and the rule that decides each one</text>
<rect x="20" y="46" width="110" height="54" rx="8" fill="#eff6ff" stroke="#3b82f6" stroke-width="1.6"/>
<text x="75" y="70" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12" font-weight="650" fill="#1b5fa8">a desk</text>
<text x="75" y="86" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">wsp1</text>
<rect x="20" y="146" width="110" height="54" rx="8" fill="#eff6ff" stroke="#3b82f6" stroke-width="1.6"/>
<text x="75" y="170" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12" font-weight="650" fill="#1b5fa8">a desk</text>
<text x="75" y="186" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">wsp1</text>
<rect x="20" y="246" width="110" height="54" rx="8" fill="#f0fdfa" stroke="#0f766e" stroke-width="1.6"/>
<text x="75" y="270" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12" font-weight="650" fill="#0f766e">the server</text>
<text x="75" y="286" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">svs1</text>
<rect x="180" y="46" width="120" height="54" rx="8" fill="#ffffff" stroke="#7c4dff" stroke-width="1.6"/>
<text x="240" y="70" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12" font-weight="650" fill="#0f172a">swc1</text>
<text x="240" y="86" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#64748b">no opinion</text>
<rect x="180" y="246" width="120" height="54" rx="8" fill="#ffffff" stroke="#7c4dff" stroke-width="1.6"/>
<text x="240" y="270" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12" font-weight="650" fill="#0f172a">its own cable</text>
<text x="240" y="286" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#64748b">no switch</text>
<rect x="350" y="46" width="150" height="54" rx="8" fill="#fdf0f1" stroke="#d93f4c" stroke-width="1.6"/>
<text x="425" y="70" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="700" fill="#a41b26">fwe1</text>
<text x="425" y="86" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#7f1d1d">rule 3: accept</text>
<rect x="350" y="146" width="150" height="54" rx="8" fill="#fdf0f1" stroke="#d93f4c" stroke-width="1.6"/>
<text x="425" y="170" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="700" fill="#a41b26">fwe1</text>
<text x="425" y="186" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#7f1d1d">rule 2: accept 445</text>
<rect x="350" y="246" width="150" height="54" rx="8" fill="#fdf0f1" stroke="#d93f4c" stroke-width="1.6"/>
<text x="425" y="270" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="12.5" font-weight="700" fill="#a41b26">fwe1</text>
<text x="425" y="286" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="700" fill="#a41b26">rule 5: DROP</text>
<rect x="550" y="46" width="150" height="54" rx="8" fill="#e6ebf2" stroke="#ffffff" stroke-width="1.6"/>
<text x="625" y="70" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="650" fill="#0f172a">rte1 → internet</text>
<text x="625" y="86" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">1.1.1.1 answers</text>
<rect x="550" y="146" width="150" height="54" rx="8" fill="#e6ebf2" stroke="#ffffff" stroke-width="1.6"/>
<text x="625" y="170" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="650" fill="#0f172a">svs1 :445</text>
<text x="625" y="186" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#475569">the share opens</text>
<rect x="550" y="246" width="150" height="54" rx="8" fill="#e6ebf2" stroke="#ffffff" stroke-width="1.6"/>
<text x="625" y="270" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="11.5" font-weight="650" fill="#a41b26">stopped here</text>
<text x="625" y="286" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#7f1d1d">logged, not delivered</text>
<line x1="130" y1="73" x2="178" y2="73" stroke="#16a34a" stroke-width="1.8" marker-end="url(#a-16a34a)"/>
<line x1="300" y1="73" x2="348" y2="73" stroke="#16a34a" stroke-width="1.8" marker-end="url(#a-16a34a)"/>
<line x1="500" y1="73" x2="548" y2="73" stroke="#16a34a" stroke-width="1.8" marker-end="url(#a-16a34a)"/>
<line x1="130" y1="173" x2="348" y2="173" stroke="#16a34a" stroke-width="1.8" marker-end="url(#a-16a34a)"/>
<line x1="500" y1="173" x2="548" y2="173" stroke="#16a34a" stroke-width="1.8" marker-end="url(#a-16a34a)"/>
<line x1="130" y1="273" x2="178" y2="273" stroke="#16a34a" stroke-width="1.8" marker-end="url(#a-16a34a)"/>
<line x1="300" y1="273" x2="348" y2="273" stroke="#16a34a" stroke-width="1.8" marker-end="url(#a-16a34a)"/>
<line x1="500" y1="273" x2="548" y2="273" stroke="#dc2626" stroke-width="1.8" marker-end="url(#a-dc2626)" stroke-dasharray="6 4"/>
<text x="360" y="322" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="10.5" font-weight="400" fill="#64748b">the desk's request to the share crosses the same box as the server's attempt to reach back — and only one of them has a rule</text>
<text x="240" y="164" text-anchor="middle" font-family="'Inter','Segoe UI',Helvetica,Arial,sans-serif" font-size="9" font-weight="400" fill="#64748b">through swc1</text></svg>
<figcaption>The same three flows the next section measures. Rule numbers are the ones in §4.3.</figcaption>
</figure>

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
| open the intranet (`curl http://<server>/`) | HTTP 200 | **HTTP 200** |
| list the shared folder (`smbclient`) | `README.txt` | **`README.txt`** |
| connect to the server's SSH (port 22) | OPEN | **blocked** |
| connect to the server's web and file ports (80, 445) | OPEN | **OPEN** |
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

And the firewall's own counters, read after those tests, say *why* — every number is a
rule doing its job:

| packets | rule |
| --- | --- |
| 270 069 | accept — what comes back costs nothing |
| 18 | accept — files and the intranet page (office → server, 445 and 80) |
| 90 | accept — the office goes out |
| 51 | accept — the server room updates and resolves |
| **2** | **drop — the server does not reach into the office** |
| **6** | **drop — the world does not come in** |
| 30 | drop — and nothing else crosses the firewall |

Two pings from the server, six packets from the door: the refusals are not a claim in a
document, they are a counter that moved when the packets arrived. That is the whole
difference between `k` and this lab — not fewer open ports on paper, but a device in
the middle that counts what it refuses.

## 8. What this buys you

- **A compromised desk cannot reach the server's SSH.** It can read the share and the
  intranet page, which is what the company needs, and nothing else on that box.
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
- **The application layer is untouched.** The share is still `guest ok`, the intranet
  still speaks plain HTTP, there is no account per person. Deliberate: this round is
  about the network.
- **One device, one point of failure.** If `fwe1` stops, the office loses its gateway
  and its DHCP. A real deployment pairs it or keeps a cold spare; this lab does not,
  and pretending otherwise with a second firewall would teach the wrong lesson at this
  size.
- **Nothing is published**, so there is no DMZ — and no certificate, no reverse proxy,
  no exposure to protect. When that changes, the menu in §3 comes back out and a DMZ
  is the first thing on it.
- **No detection.** The firewall refuses and logs; it does not notice patterns. That
  is the tool that needs a person to read it, and this company does not have one yet.
