# 0050 — El filtro es una política ordenada, y el orden lo escribe el motor

## Qué se decidió

Se añade el área `firewall` a los equipos de RouterOS. Un laboratorio declara **cadenas** —`input`
y `forward`— y, dentro de cada una, una lista de reglas **en orden**:

```yaml
configure:
  firewall:
    input:
      - {action: accept, connection_state: [established, related], comment: respuestas}
      - {action: accept, src_address: 10.30.0.0/16, comment: gestión}
      - {action: drop, log: true, comment: lo demás}
    forward:
      - {action: accept, in_interface: sede, out_interface: salida, protocol: tcp, dst_port: 443}
      - {action: drop, comment: nada más atraviesa}
```

El vocabulario es **cerrado**: `accept`, `drop` y `reject`; `tcp`, `udp`, `icmp`, `icmpv6`, `gre`,
`esp` y `ah`; los cinco estados de conexión de RouterOS; y las claves `action`, `protocol`,
`dst_port`, `src_address`, `dst_address`, `in_interface`, `out_interface`, `connection_state`,
`log` y `comment`. Lo que no está en esa lista se rechaza al validar, con el nombre delante, y no
revienta a mitad del `apply` con las reglas a medio poner —que es exactamente el estado en el que un
cortafuegos no filtra—.

Las interfaces se citan por el **nombre de la red** del laboratorio, no por la boca: el laboratorio no
sabe —ni debe— que la pata se llama `ether3`.

## Por qué rehacer y no reconciliar

Cuando una cadena difiere de lo declarado, el motor **borra su tramo y lo vuelve a escribir en
orden**, en vez de reconciliar regla a regla:

- **El orden es la política.** `accept established,related` antes del `drop` final no es estilo: es
  lo que hace que el tráfico de vuelta funcione. Reconciliar por identidad de regla permitiría un
  estado intermedio con la mitad nueva y la mitad vieja, que filtra distinto que cualquiera de las
  dos.
- **El instante importa.** Una política a medias deja pasar lo que ninguna de las dos versiones deja
  pasar. Rehacer tarda milisegundos y deja la cadena entera o la anterior, nunca una mezcla.
- **Sigue siendo idempotente**: si lo declarado y lo que hay coinciden —comparando lo que la regla
  HACE, no su `.id`—, el plan no lleva ni una llamada. La segunda pasada no escribe.

Las reglas que no llevan el comentario del motor no se tocan: se localizan para colocar las nuestras
**delante** de la primera ajena (`place-before`), de modo que una regla puesta a mano nunca queda por
encima de la política del laboratorio ni el motor la pisa.

## Por qué el `comment` entra en la comparación

El comentario es lo que un humano lee en el equipo, así que cambiarlo es un cambio que se escribe.
Y una regla propia que alguien apagó a mano (`disabled: true`) **no está filtrando**: el motor la
rehace, igual que vuelve a encender una ruta propia que alguien apagó. Un cortafuegos que se cree
puesto y está apagado es peor que uno que no está.

## El precio

- **Cada cambio reescribe el tramo entero**, no una regla. En un equipo con veinte reglas son veinte
  `PUT` en vez de uno; se paga una vez por cambio y el plan lo dice regla a regla.
- **El motor no escribe `nat` con destino, ni `mangle`, ni `raw`.** Publicar un servicio hacia dentro
  y marcar paquetes quedan fuera de esta área a propósito: son otra responsabilidad y otro ADR.
  Mezclarlas aquí convertiría el filtro en un cajón.
- **La zona no se deriva del cableado.** Un cortafuegos no sabe qué redes son «de confianza»: lo dice
  el laboratorio con `in_interface`/`out_interface` y sus reglas. Deducirlo del dibujo sería inventar
  una política que nadie escribió.

## La alternativa descartada

**Reconciliar regla a regla por comentario** (buscar la que coincide y `PATCH`earla): menos llamadas
cuando cambia una sola regla, pero deja la cadena en un orden que depende de la historia —la regla
nueva se añade al final— y el orden es la política. Se descarta por eso.

**Escribir `address-list` y reglas con nombre en vez de orden**: RouterOS evalúa por posición, no por
nombre; una lista de direcciones no sustituye una cadena.
