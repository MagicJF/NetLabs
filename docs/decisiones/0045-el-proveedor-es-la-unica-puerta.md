# 0045 — El proveedor es la única puerta, y el único NAT

## Qué se decidió

En `h_acme_aparatos_de_verdad`, el laboratorio deja de tener una salida a internet por sede.
**Hay una sola, y cuelga del router del proveedor (`rtp1`)**, que es también el único equipo del
laboratorio que traduce:

- `rtp1` gana una pata en `salida_wan` (172.30.30.2/24, puerta 172.30.30.1 — el hipervisor),
  `0.0.0.0/0` por ella y el `masquerade`. Sigue sabiendo volver a cada sede.
- `rte1` y `rte2` pierden su pata de salida, su `masquerade` y su ruta por defecto: mandan
  `0.0.0.0/0` a `192.0.2.1` y **sólo enrutan**. Conservan su DHCP, su DNS y su `www`.
- Desaparecen dos áreas (`ny_salida`, `tk_salida`), dos direcciones y dos reglas de NAT; aparece
  una (`salida_wan`) y una regla.

## Por qué

Porque el laboratorio decía dos cosas incompatibles a la vez. `swc3` pone a los dos routers de
borde **en la misma L2** —`192.0.2.0/26`, una sola nube, la del proveedor—, y eso es *un*
proveedor con las dos sedes colgadas de su red. Y a la vez cada sede tenía **su propia puerta al
mundo**, con su tramo y su NAT distintos, que es *dos* proveedores. Un plano no puede tener un
proveedor en medio y dos en las puntas.

De las dos lecturas coherentes —un proveedor con router en medio, o un L2VPN entre sedes con
internet propio de cada una— se elige la primera, que es la que el dibujo ya contaba: hay un
aparato que no es de ACME, y por tanto es él quien saca a ACME.

Y sale mejor de lo que costaba: **el NAT queda donde está en la vida real**, en el borde de lo
ajeno, y el tráfico entre sedes viaja con sus direcciones privadas **intactas** (`10.80 ↔ 10.81`
sin traducir), que es exactamente lo que hace un L3VPN de proveedor. Antes, cruzar de sede en sede
pasaba por el `masquerade` de cada borde, que es lo que hace un cliente que sale a internet, no
una empresa con dos sedes.

## Lo que cuesta

- **El sondeo de salida** (`exit: true`, ADR 0040) pasa de probarse desde dos routers a probarse
  desde uno: el laboratorio demuestra que *el proveedor* llega al mundo, y que las sedes llegan al
  proveedor lo demuestra la ruta entre sedes. Es menos de lo que había, y es honesto: la salida ya
  no es de las sedes.
- **«Cada sede sale por su cuenta» deja de ser cierto** en la prosa del laboratorio, y hay que
  reescribirla junto con el plano.
- La salida del proveedor **no se dibuja**: nace de la nube y no de la empresa, y su enlace iba de
  la nube a la nube. El rótulo, además, tapaba el cable de al lado (lo cazó la prueba del plano).

## Alternativa descartada

**L2VPN entre sedes, cada una con su internet.** Es coherente también, pero entonces sobra
`rtp1`: en un L2VPN el proveedor no pone un router en medio. Se quedaría `swc3` (o un cable
directo entre los dos bordes) y cada sede saldría por su puerta. Descartada porque deja el
laboratorio sin ningún aparato del exterior que conteste —el «mundo» sería el NAT del sitio, que
no es del laboratorio— y porque el objetivo del laboratorio es justamente enseñar dónde acaba lo
propio.
