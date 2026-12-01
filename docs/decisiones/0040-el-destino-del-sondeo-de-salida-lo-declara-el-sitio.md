# 0040 — El destino del sondeo de salida lo declara el sitio, no se deduce de su resolutor

**Fecha:** 1 de diciembre de 2026
**Estado:** aceptada
**Ámbito:** `netlabs.yml` → `salida.prueba`; `deployment_engine/tools/identity.py` (`_salidas`, `validate`); `deployment_engine/tasks/salida.yml`.

## El problema

El ADR 0018 pide que el `apply` demuestre la traducción del espacio de salida con un paquete que
salga y vuelva, y el sondeo se hacía con un ping desde el router de cada sede al primer resolutor de
`dns.servers`. Un resolutor no promete contestar a ICMP: lo que el sitio promete de él —ADR 0024— es
que atiende **consultas DNS** por la pata de salida. Un resolutor público que sirva consultas y
descarte ping —decisión suya, y corriente en redes grandes— paraba el despliegue de un laboratorio
que salía perfectamente. Además, el mensaje del fallo nombraba el `MASQUERADE` del nodo como la pieza
que faltaba, así que mandaba a revisar una traducción que podía estar bien.

La lección no es «el ping no vale»: el ping es la única sonda que el motor puede lanzar desde el
router y leer al instante por el REST (`/tool/ping`). La lección es que **la prueba exigía una
propiedad que nadie había declarado**.

## La decisión

El sitio declara el destino del sondeo, con el requisito escrito al lado:

```yaml
salida:
  address_space: 172.30.0.0/16
  uplink: vmbr0
  prueba: 1.1.1.1     # contesta a ICMP desde la pata de salida
```

- **`salida.prueba` es una dirección**, no un nombre: `/tool/ping` quiere una dirección y el error
  de un nombre aparecería al desplegar.
- **Es obligatoria en cuanto un laboratorio declare una red `exit: true`**, y su falta se rechaza en
  `validate` —lo ve `./netlabs check` y lo ve `plan`, antes de tocar el hipervisor—. Sin destino no
  hay paquete con el que demostrar nada, y una salida sin prueba es una promesa.
- **No se deriva de `dns.servers`.** Son dos preguntas distintas: quién resuelve nombres (ADR 0024) y
  quién contesta a un ping por la pata de salida. El motor no adivina la segunda a partir de la
  primera.
- **El mensaje del fallo ya no acusa a una sola pieza**: nombra la traducción y el filtro del nodo
  —los dos los pone `prepara-nodo.sh`— y la posibilidad de que el destino declarado haya dejado de
  contestar, con qué hacer en cada caso.

La decisión del ADR 0018 no cambia: la traducción se demuestra saliendo de verdad desde el router de
la sede. Lo que cambia es a quién se le pregunta y de dónde sale ese a quién.

## Alternativas descartadas

- **Preguntar al resolutor y, si no contesta, no parar.** Deja de haber prueba: un silencio que no
  para no distingue «la sede sale» de «el nodo no traduce», y el laboratorio se despliega sin salir.
- **Preguntar por DNS desde el router.** Sería la prueba exacta de lo que el resolutor promete, pero
  RouterOS no ofrece una consulta DNS suelta por el REST que se pueda leer como respuesta —`/tool`
  documenta `ping`, no un `dig`—, y montarla con un script del invitado sería una sexta vía.
- **Un destino fijo en el motor (un resolutor público conocido).** Mete una decisión del mundo dentro
  del motor, que es justo lo que el repositorio prohíbe: cada sitio sabe qué dirección le contesta
  por su enlace.

## Lo que cuesta

Una clave más en `netlabs.yml`, que se paga con este ADR. Y una dependencia honesta: si el destino
declarado deja de contestar a ICMP, el `apply` para y lo dice —con el destino delante— en vez de
mentir sobre la traducción del nodo.
