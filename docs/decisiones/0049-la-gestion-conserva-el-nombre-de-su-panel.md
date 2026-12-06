# 0049 — La pata de gestión conserva el nombre de su panel, y se marca

## Qué se decidió

La pata de gestión de un equipo de red **no se renombra**. Se llama como el panel del aparato la
rotula —la última de cobre, `ether8` en un `CRS310`, `ether5` en un `hEX S`— y lo que se escribe es
su **`comment`**: `gestión`.

Así el aparato tiene **un solo nombre por boca** —el suyo— y sigue dicho cuál de ellas no es del
laboratorio sino del motor. Es la misma marca que un administrador deja en el armario y la que la
vista (NetXMS) enseña en la columna Alias, que estaba vacía.

Sustituye a la [0032](0032-la-pata-de-gestion-se-llama-mgmt.md), que la renombraba a `mgmt` para
que «se explicara sola». El motivo del cambio es el que entonces se descartó: renombrar creaba dos
nombres para la misma boca —el del panel y el de la vista— y el plano tenía que elegir cuál citar.
Ahora cita el del aparato, siempre.

## Por qué

- **Un nombre, no dos.** El nombre de una boca es el del aparato en todas partes: en RouterOS, en
  la vista, en el plano, en el mapa y en la ficha del laboratorio. La 0032 lo rompía sólo para la
  de gestión y obligaba a traducir (`eter8` aquí, `mgmt` allá) al leer cualquier informe.
- **La marca no se pierde.** El `comment` viaja con la interfaz, sobrevive a la segunda pasada y lo
  enseña la vista en la columna Alias. La información de «esta boca es de gestión» sigue estando,
  sólo que en el sitio donde un administrador la escribiría.
- **No hay renombrada que ordenar.** Con `bocas: cableadas` la tarjeta de gestión nace con un
  nombre de fábrica que una boca de laboratorio puede querer para sí (es el caso que la 0032
  resolvía renombrando primero). Ahora la de gestión vuelve a su nombre de panel —el suyo— y libera
  el de fábrica igual, pero el orden ya no es una regla que haya que recordar: es la misma
  corrección que devuelve a cualquier boca a su nombre.

## El precio

- **El motor sigue teniendo que reconocerla.** La reconoce por su marca interna (`management`) y
  por su `default-name`, que es lo que sobrevive a cualquier renombrada; no por su nombre actual.
  Una lectura sin `default-name` no se adivina y no escribe nada.
- **Hay dos correcciones, no una.** Un `apply` que se encuentre la pata aún llamada `mgmt` (de un
  despliegue anterior) **la devuelve** a su nombre de panel, además de marcarla. Devolverla no corta
  el acceso por lo mismo que renombrarla no lo cortaba: la dirección de gestión cuelga de la
  interfaz, no de su nombre, y RouterOS la reapunta sola (medido en la 0032 contra un CHR 7.25).
- **La vista no cambia de golpe.** El nombre de la interfaz en NetXMS pasa de `mgmt` a `ether8` en
  el primer `apply` que toque cada equipo; hasta entonces conviven las dos formas. El mapa busca la
  interfaz por el nombre que el motor declara, así que un mapa viejo y uno nuevo no se pisan.

## La alternativa descartada

**Dejar `mgmt` y no renombrar nada más** (lo que había): el nombre se explica solo, pero es el
único sitio donde el plano y el aparato no dicen lo mismo, y cualquier lector tiene que aprender que
esa boca se llama distinto. Se descarta por eso: el criterio que se quiere sostener es que el nombre
de una boca es el suyo en todas partes.

**Marcarla sólo en el plano y no en el aparato**: la vista, que es lo que mira quien administra, no
lo vería. El `comment` es barato, idempotente y se lee donde hace falta.

## Nota

La marca se escribe **sin tilde** (`gestion`). El `comment` viaja por SNMP como cadena de
octetos, sin juego de caracteres, y quien la lee la decodifica como puede: NetXMS enseñaba
`gestiÃ³n` —UTF-8 leído como latin-1— en la columna Alias, que es justo donde se mira. En
ASCII llega igual a todas partes. Medido en `k_small_business` el 6-dic-2026.
