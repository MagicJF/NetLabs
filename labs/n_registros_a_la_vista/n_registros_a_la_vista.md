# Laboratorio `n_registros_a_la_vista`

Lo que se aprendió ejecutándolo va debajo de la tabla. La tabla se genera con
`./netlabs docs` y no se edita a mano: sale de la declaración.

<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->

## n_registros_a_la_vista
Address spaces: `10.113.0.0/16`

### Topología

![Plano de n_registros_a_la_vista](n_registros_a_la_vista-topologia.svg)

*cada área es una red; su cabecera dice la subred y el rango que reparte. Cada equipo lleva escrito lo que no cambia —su dirección estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea dice que están conectados y va sin flechas: el plano no inventa un sentido de tráfico.*

### Networks

| network | address |
| --- | --- |
| `lan1` | `10.113.1.0/24` |

### Nodes

| role | type | stage | interfaces | address | resources |
| --- | --- | --- | --- | --- | --- |
| `rte1` | router | 1 | `lan1` | management (derived) | cores=1, disk=1, memory=256 |
| `wsp1` | workstation | 2 | `lan1` | from router (DHCP) | cores=1, disk=2, memory=256 |

### Cables

| bridge | a | z | network |
| --- | --- | --- | --- |
| `n_rte1e1_wsp1e1` | `rte1e1` (ether1) | `wsp1e1` (ether1) | `10.113.1.0/24` |

Configured areas: `addresses`, `dhcp_server`, `firewall`, `logging`, `snmp`, `users`.

<!-- netlabs:end -->

## Qué demuestra este laboratorio

Que un equipo de red **cuenta lo que pasa y el sitio lo recibe**. El router rechaza lo
que el puesto no debe hacer contra él —administrarlo— y escribe una línea por cada
rechazo; el área `logging` la manda a la vista, que ya la escucha (ADR 0021). Sin el
área, la línea se queda en el equipo y nadie la oye.

El plan lo dice sin que nadie lo escriba:

```
registros de rte1 -> 10.30.0.103:514: el equipo cuenta lo que pasa y la vista lo guarda
```

`10.30.0.103` es la dirección de gestión del invitado del servicio, derivada de su vmid;
no aparece en ningún YAML. El puerto sale de `observabilidad.registro`.

## Cómo se mide

1. Se despliega el laboratorio y se lee lo que el router tiene puesto. El destino y las
   cuatro reglas —una por tema— están ahí sin que el YAML los nombre:

   ```
   [{'name': 'netlabsSyslog', 'target': 'remote', 'remote': '10.30.0.103',
     'remote-port': '514', 'remote-protocol': 'udp'}]
   [('critical', 'netlabsSyslog'), ('error', 'netlabsSyslog'),
    ('warning', 'netlabsSyslog'), ('firewall', 'netlabsSyslog')]
   ```

2. Se provoca el rechazo desde el puesto, contra un puerto que el cortafuegos no abre. Se
   entra al invitado de gestión por el túnel del sitio y de ahí al puesto:

   ```
   ssh -p 2211 root@192.168.1.155
   ssh root@10.113.1.199
   timeout 2 bash -c 'echo > /dev/tcp/10.113.1.1/2240'
   ```

3. Se lee la línea en la vista: la consola la guarda en su tabla `syslog`, atada al
   equipo por su dirección de origen.

## Lo medido

El 8 de diciembre de 2026, con el laboratorio desplegado y el `apply` ya idempotente
(`changed=0`), un SYN del puesto al puerto 2240 del router produjo dos líneas —el SYN y su
reintento— en la vista:

```
2026-12-08 10:29:42  rte1  sev 5  fac 1  obj 2291  | firewall,info input: in:ether1
  out:(unknown 0), connection-state:new src-mac BC:24:11:00:84:00, proto TCP (SYN),
  10.113.1.199:42236->10.113.1.1:2240, len 60
2026-12-08 10:29:43  rte1  sev 5  fac 1  obj 2291  | firewall,info ... (reintento)
```

La línea llega con el nombre del equipo (`rte1`), su severidad y su instalación, y la hora
del equipo. El objeto 2291 es el nodo que el motor dio de alta en la vista al desplegar.

Lo que **no** está medido, y por eso no se dice: que la línea se eleve a alarma. La vista
la guarda; convertirla en alarma es una regla de proceso de eventos de la consola, que hoy
no escribe el motor (ADR 0061).
