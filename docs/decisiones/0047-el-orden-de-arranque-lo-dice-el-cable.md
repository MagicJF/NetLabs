# 0047 — El orden de arranque lo dice el cableado

## Qué se decidió

`stage` y `after` dejan de escribirse donde el cable ya responde: en un nodo final. El motor
deriva su etapa y sus esperas de `lab["cables"]` (por entonces, `links`), con una regla sola:

- **Quién da la red**: cuando un cable une un equipo de red con un nodo final, el nodo final
  recibe su dirección de ese equipo. Su `after` lo nombra y su `stage` es una más.
- **Entre dos equipos de red** el cable no dice quién manda —son vecinos, no deudores—, así que
  su etapa se queda como la declare el laboratorio, y la 1 si no dice nada.
- **Lo declarado manda**, y sólo puede retrasar: un nodo final puede declarar una etapa posterior
  a la que pide su proveedor —el puesto que espera a que la sede entera converja—, nunca anterior.
  Declararla antes es un error con los dos nombres y las dos etapas, no una corrección silenciosa.

## Por qué

Porque el orden era la última cosa que cada ficha declaraba dos veces: la misma relación que ya
está en `cables` —quién cuelga de quién, una línea por cable— escrita otra vez en cada nodo, con la posibilidad de
contradecirla. Un puesto espera al router que le da DHCP porque **el cable lo une a él**, no porque
alguien lo recordara al escribir la ficha.

Medido sobre los laboratorios del repositorio: las siete fichas de topología suman **43 nodos
finales**, y en los 43 la etapa y las esperas declaradas son exactamente las que deriva el cable.
Se quitaron de las fichas y el `plan` calculado antes y después es idéntico en los ocho
laboratorios, paso a paso: mismos vmids, mismas MACs, mismas direcciones, mismas bocas y mismo
orden. Los equipos de red conservan su declaración, que es lo único que el cable no sabe.

## Lo que NO se deriva

**El orden entre equipos de red.** Dos switches unidos por un cable son vecinos: el cable no dice
cuál de los dos es el de arriba. En `c_enrutar_y_conmutar`, `swa1` cuelga de `swc1` y comparte su
etapa 2; en `e_tres_routers`, `swa1` va en la 3 y `swc1` en la 1. Las dos cosas son ciertas y
ninguna sale del cable, así que se quedan declaradas. Inventar una profundidad de árbol daría un
orden plausible y falso en la mitad de las fichas.

## Alternativa descartada

**Derivar la etapa de la profundidad del árbol de cables** —cada salto, una etapa—. Rechazada:
reproduce bien las fichas de un solo switch por sede y miente en las demás (`c` declara el switch
de acceso en la 2, no en la 3), porque un switch es un dominio de difusión y no una etapa de
servicio. La etapa tiene que decir cuándo el nodo **puede** arrancar, no a cuántos cables está.
