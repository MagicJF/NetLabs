# 0039 — El puente de gestión lo crea el motor; del nodo sólo queda el NAT

**Fecha:** 1 de diciembre de 2026
**Estado:** aceptada (enmienda parte de [0001](0001-nat-de-vmbr30-en-el-nodo.md))
**Ámbito:** `deployment_engine/playbooks/site.yml`, `deployment_engine/instalacion/prepara-nodo.sh`.

## El problema

0001 dejó dicho que la API de Proxmox **no puede dar dirección** a un puente, y que por eso
`vmbr30` se configuraba a mano en `/etc/network/interfaces`. Eso era falso, y el precio de la
creencia se pagó en dos sitios: un nodo reconstruido no recupera su puente por sí solo, y el
motor dependía de un fichero escrito por una persona para algo que sí sabe hacer.

Medido en un nodo 8.4 (2026-12-01):

```
POST /nodes/pve/network {iface: vmbr38, type: bridge, bridge_ports: "",
                         address: 10.38.0.1, netmask: 255.255.0.0,
                         comments: "netlabs site=prueba"}
PUT  /nodes/pve/network            → tarea, exitstatus OK
GET  /nodes/pve/network            → vmbr38 con address 10.38.0.1, method static
DELETE /nodes/pve/network/vmbr38   → retirado, el nodo queda como estaba
```

El API acepta `address` y `netmask` en el alta y en la modificación (esta última exige repetir
`type`), y aplica la configuración con un `PUT` sin parámetros —que hay que mandar con `{}`:
sin cuerpo, el nodo contesta `500 malformed JSON`—.

## La decisión

**El puente de gestión lo crea el motor, con su puerta, por el API.** Si ya existe y es suyo
pero le falta la dirección, se la pone; si la tiene, no se reescribe. `prepara-nodo.sh` se queda
sólo con lo que el API no sabe hacer:

- **NAT** (`MASQUERADE` del espacio de gestión hacia la pata pública) e `ip_forward`, en una
  unidad de systemd propia (`netlabs-nat.service`) y no en un `post-up` de la interfaz: el
  puente puede no existir todavía cuando se ejecuta el guion, y una regla que cuelga de una
  interfaz que otro crea después no se ejecutaría nunca. La regla va por subred.
- **Descomprimir el `.zip` del CHR**: el API importa `local:import/…`, pero no baja ni descomprime.

## La alternativa descartada

Que la recarga la hiciera un humano (`ifreload -a`) una vez, dejando el puente «pendiente». Se
descartó porque un nodo recién instalado no tiene nada que interrumpir y el objetivo es que
`prepara-nodo.sh` + `apply --site` basten; y porque una configuración pendiente que nadie aplica
es justo la clase de verdad a medias que este repositorio evita. El coste aceptado: en un nodo
**con carga**, aplicar la red puede botar un instante una interfaz; por eso el motor sólo la
aplica cuando el puente no existe o le falta la puerta, y nunca en cada pasada.

## Qué queda fuera del repositorio, y por qué

El NAT. El firewall de Proxmox no hace `MASQUERADE`, y una regla de `iptables` no es estado que
el motor deba recordar: vive en el nodo, la pone el guion, y `./netlabs prepara` comprueba al
menos que el puente tiene su puerta.
