# 0054 — La sede sale por un cable, no por una dirección

## Qué se decidió

El laboratorio de zonas (`i_acme_zonas_y_cortafuegos`) une sus dos cortafuegos con un cable
directo, `paso_sede` (`10.89.0.4/30`), además del tramo de la DMZ que ya compartían:

```
   fwe1 ──┬── dmz (swd1 -- svd1) ──┬── fwi2 ── sede
          └────── paso_sede ────────┘
```

El tráfico de la sede hacia el mundo sale por ese cable: `fwi2` → `paso_sede` → `fwe1` →
tránsito. La regla que lo permite sigue siendo una regla de origen (`in paso_sede,
out transito, src 10.82.0.0/16`), y sigue siendo cierto lo que dice: en esa pata sólo hay un
aparato, `fwi2`.

## Por qué

Porque una regla que se fía de una dirección sólo vale si el cable no da acceso a quien pueda
escribirla. En una subred filtrada la DMZ es un tramo compartido: `svd1`, `fwe1` y `fwi2` cuelgan
del mismo switch, y un servidor expuesto —el que más probabilidades tiene de caer— puede poner en
el origen de sus paquetes la dirección de un puesto. El cortafuegos exterior no puede distinguir
«lo que entregó el interior» de «lo que se inventó el servidor» mirando el paquete: los dos llegan
por la misma pata y con el mismo origen.

Con un cable propio para la sede, esa distinción deja de ser una cuestión de confianza y pasa a ser
un hecho del cableado: por `paso_sede` no pasa nadie más. La regla no cambia de forma; cambia el
cable que la hace verdad.

## La alternativa que se descartó

**Traducir el origen en `fwi2`** (`masquerade` de la sede hacia el exterior). Habría bastado para
que `fwe1` aceptara una sola dirección… salvo que esa dirección también está en el tramo de la DMZ
y el servidor puede escribirla. Cambia el número que hay que falsificar, no la posibilidad de
falsificarlo. Y esconde en una traducción lo que el laboratorio quiere enseñar: quién habla con
quién.

**Fiarse de la dirección y no hacer nada.** Es lo que había, y es exactamente el fallo: en un tramo
compartido la dirección de origen no prueba el origen.

## El precio

- **Un cable y una dirección más por cortafuegos.** El plano lo dibuja como un tramo entre los dos,
  fuera de la caja de la DMZ (ADR 0052).
- **El tráfico de la sede ya no cruza la DMZ.** Quien lea el plano no verá sus paquetes pasar por el
  tramo filtrado, y es correcto: no pasan. La web sigue siendo alcanzable porque es la sede la que
  la busca, y eso sí cruza `fwi2` → DMZ.
- **La vuelta de la web a la sede necesita su regla en `fwe1`** (`in dmz, out paso_sede, src
  10.90.0.10/32`), porque la puerta del servidor es la primera dirección de su red, que es la de
  `fwe1`. Es el precio de una subred filtrada y va escrito, no escondido.
