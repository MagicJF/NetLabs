# 0043 — El invitado no ve más de veinticinco tarjetas: el switch de 24 bocas no cabe

## Qué se midió

Un invitado de este nodo **no enumera todas las tarjetas que su config declara**. Los siete
switches del laboratorio `h` declaraban 26 tarjetas —las 24 bocas de cobre y las 2 jaulas de un
`CRS326-24G-2S+RM`— y los siete, leídos por el agente del hipervisor, enseñaban 25:

```
109 swc2: config=26 vistas=25
108 swc1: config=26 vistas=25
116 swa3: config=26 vistas=25
104 swc3: config=26 vistas=25
115 swa2: config=26 vistas=25
117 swa4: config=26 vistas=25
114 swa1: config=26 vistas=25
```

En el invitado, RouterOS numera `ether1…ether20`, `ether22…ether26`: falta la tarjeta 21 y el
nombre `ether21` se queda sin dueño. Recrear el aparato no lo arregla —se probó tres veces
seguidas con `swc3`, y las tres perdió la misma— y no hay MAC repetida en el clúster (se miró
también). No es una carrera del arranque: es el techo del nodo.

El techo es **25 tarjetas**, no las 32 de la config (`net0..net31`).

## Qué se decidió

**El modelo se elige para que su panel quepa entero.** El switch más grande que se puede emular
completo es el `CRS310-8G+2S+IN`: 8 bocas de cobre de 2.5G y 2 jaulas, 10 tarjetas. Un switch de
24 bocas de cobre y 2 jaulas necesita 26 y no cabe; quitarle una boca para que entre sería un
aparato que miente, que es lo que un banco de pruebas no debe hacer.

Por eso `h_acme_aparatos_de_verdad` usa `CRS310` en sus siete switches: el mismo aparato pequeño
que `f`, con cobre de 2.5G y sin ventilador. La reserva de bocas encendidas de `swa2` baja de
cuatro a tres, que es lo que deja el panel.

## Por qué no se tolera

La alternativa era dejar al motor aceptar un aparato con una boca de menos y seguir. Rechazada:
el motor ya se para nombrándola («la boca 22 la numera ether23 y su aparato la llama ether22»),
y ese mensaje es el que evita que un laboratorio parezca correcto mientras le falta un puerto.
Un techo del hipervisor se documenta y se esquiva eligiendo aparato; no se esconde apagando la
comprobación.

## Consecuencia

Ningún laboratorio de este nodo puede emular un aparato de más de 25 bocas. Si algún día hace
falta uno (un `CRS354` de 60, un switch de 48), hay que cambiar de hipervisor o de modelo de
tarjeta; no basta con declararlo.
