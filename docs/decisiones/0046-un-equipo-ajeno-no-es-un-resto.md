# 0046 — Un equipo ajeno en el mapa no es un resto

## Qué se decidió

Al decidir si el mapa que la vista tiene es el del plano, un **icono que apunta a un objeto que
sigue existiendo en la vista pero que el plano no declara** —un equipo dado de alta a mano, con su
descubrimiento puntual— se trata como **un ajuste**, igual que si alguien hubiera movido un icono:
no se redibuja y se dice cuántos hay. Un icono que apunta a un objeto que **ya no existe** sigue
siendo un resto, y ahí el motor redibuja (ADR 0022 y su atajo de iconos muertos).

Para distinguirlos hace falta una cosa más que el plano: **la lista de objetos vivos**, que el
motor ya tiene en el `censo` de la vista, y que ahora viaja hasta `mapa.que_escribir`.

## Por qué

Porque sin esa lista los dos casos son el mismo dibujo —un icono de un objeto que no está en el
plano— y el motor sólo podía leerlos como restos. Con eso, un equipo que alguien añadiera a mano
sobrevivía hasta el siguiente `apply` y desaparecía sin que nadie hubiera hecho nada malo: el `PUT`
del mapa reemplaza el dibujo entero. La regla que el diseño ya tenía escrita —«manda quien lo ha
ajustado a mano»— no se cumplía para el caso más probable de todos, que es añadir un aparato.

## Lo que cuesta

Mientras haya un equipo ajeno en el mapa, **el motor no lo reescribe**, así que un cambio del
plano —un equipo nuevo declarado— no entrará en el mapa hasta que el ajeno se quite o el mapa se
borre para que lo vuelva a dibujar. Es el mismo trato que ya existía con cualquier ajuste a mano:
el mapa es de quien lo toca, y el motor sólo manda mientras nadie lo haya hecho suyo. La
diferencia es que ahora **se dice cuántos ajenos hay** en cada `apply`, para que no parezca que el
mapa está al día cuando no lo está ni que el motor ha perdido equipos.

## Alternativa descartada

**Redibujar siempre, y que el ajeno se vuelva a colocar a mano cada vez.** Es lo que pasaba antes
de esta decisión, y con un `apply` de por medio significa que el trabajo manual no se puede
conservar: nadie vuelve a colocar el icono en su sitio en cada pasada.

**Contar como ajeno cualquier icono que el plano no declare, sin mirar si el objeto vive.** Dejaría
el mapa congelado para siempre con el hueco de un objeto borrado —el caso que el atajo de iconos
muertos vino a resolver—.
