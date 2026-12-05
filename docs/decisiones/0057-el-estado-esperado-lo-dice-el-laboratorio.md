# 0057 — El estado esperado de una boca lo dice el laboratorio

- **Fecha:** 2025-12-05
- **Estado:** aceptada
- **Ámbito:** `deployment_engine/tools/converge.py`, `deployment_engine/tasks/netxms_mapa.yml`

## El problema

La vista aprende el **estado esperado** de cada interfaz en el momento en que la
descubre, y en un despliegue la descubre mientras el invitado de enfrente todavía está
arrancando. La boca entra entonces como «esperada abajo»; cuando el cable sube de verdad,
el cambio se cuenta como *inesperado* y la vista pinta el equipo —y su cable— en crítico.
Nada está roto: el aparato contesta, el enlace está en `link-ok` y admin y oper están en
UP. Lo que está mal es la expectativa, y no hay forma de que la vista la acierte sola,
porque el dato que le falta —qué bocas llevan cable— no lo tiene.

Medido en `j` el 5-dic: `ether4` de `swa1`, la boca del servidor de la zona de ventas,
con `link-ok`, admin UP, oper UP y `expectedState = DOWN`; el switch entero en rojo.

## La decisión

El laboratorio **ya declara** qué bocas llevan cable: son las puntas de sus enlaces. El
motor se lo dice a la vista en vez de dejarlo al azar del instante en que cada invitado
arranca. Para cada boca que un enlace del plano usa, se deja `expectedState = UP`; las
bocas que ningún cable toca no se tocan, porque su estado esperado no lo ha declarado
nadie.

Se escribe **sólo la diferencia**: se lee el estado de cada boca y se escribe únicamente
la que no está ya en «arriba». El guion lo declara con `CAMBIO:1`, así que un segundo
`apply` con todo en su sitio no escribe —la prueba de idempotencia sigue en pie—.

La traducción de «puerto del plano» a «interfaz de la vista» no es nueva: es la misma con
la que el mapa ata cada cable a su boca (`tools/mapa.py`, `interfaz_de`), incluida la del
invitado Linux, cuya primera tarjeta se llama `eth0` y no `ether1`. Se reutiliza en vez de
escribir una segunda que pudiera discrepar.

**Se espera a las bocas, pero no a las que no van a llegar.** La vista descubre las
interfaces de un equipo *después* de darlo de alta, así que una boca puede faltar en la
primera lectura; por eso se vuelve a mirar con un tope, y agotado se dice qué punta no
apareció. Pero sólo se esperan las bocas que la vista **puede** publicar: las de un aparato
de red, por SNMP, y las de un invitado Linux sólo si el laboratorio le enciende el agente
(`configure.agente`). La de un nodo que únicamente se mira por ICMP no la publica nadie, y
contarla como pendiente hacía fallar un `apply` correcto por una interfaz que no iba a
aparecer nunca: es confundir «no la veo todavía» con «no la va a ver nadie».

## La alternativa descartada

**Dejar que la vista lo aprenda y corregirlo a mano cuando salga rojo.** Es lo que se
hacía: cada despliegue podía dejar una boca «esperada abajo» y el rojo aparecía horas
después, cuando ya nadie relacionaba el color con el arranque. Un aviso que hay que
investigar cada vez para descubrir que no significa nada es un aviso que se deja de mirar.

**Fijar `expectedState` en todas las bocas del aparato, cableadas o no.** Las que no
llevan cable están abajo de verdad y deben seguir siéndolo; ponerlas «esperadas arriba»
convertiría en crítico un aparato sano por sus bocas libres. La declaración del
laboratorio es justo lo que distingue una de otra.

## Lo que cuesta

Una lectura por boca cableada en cada `apply` (una petición al API por boca, dentro del
mismo viaje que ya se hace al invitado de gestión). Con un laboratorio de una docena de
equipos son unas decenas de peticiones locales, y sólo se escribe cuando hay algo que
escribir.

El color tarda un pase de sondeo de estado en reflejarlo: la vista recalcula el estado de
la interfaz en su siguiente sondeo, no en el instante del `PATCH`. Es un desfase de
segundos, no un fallo.
