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

1. Se despliega el laboratorio y se comprueba que el router tiene el destino y la regla:
   `/system logging action print` enseña `netlabs-syslog` con el destino, y
   `/system logging print` la regla que la cita.
2. Se provoca el rechazo desde el puesto, contra un puerto que el cortafuegos no abre:

   ```
   ssh -p 2210 root@127.0.0.1   # al invitado de gestión; de ahí, al puesto
   nc -w 1 10.113.1.1 2222
   ```

3. Se lee la línea en la vista. La consola la guarda en su tabla `syslog`, atada al
   equipo por su dirección de origen.

Lo medido, con la fecha, va aquí debajo. Un «ya funciona» sin esta salida no cuenta.
