# 0063 — El plano se lee de norte a sur

## Qué se decidió

El plano de un laboratorio se compone en dos ejes, y cada uno tiene su regla:

1. **De norte a sur.** Cada área se coloca según **a cuántos aparatos está de la salida a
   internet**: la nube queda arriba, después lo que cuelga directamente de ella, y así hacia
   dentro. Dos áreas a la misma distancia comparten banda —van a la par, en la misma fila—:
   la banda es la profundidad, no el aparato del que cuelgan, y dos áreas a la misma distancia
   pueden llegar por tránsitos distintos. Un laboratorio sin salida declarada no
   tiene norte: no se ordena, y se queda la composición de siempre.
2. **El área crece a lo ancho.** Dentro de un área con switch, el switch va arriba y centrado y
   sus clientes en una fila debajo, con el nombre de cada uno **bajo** su símbolo. El abanico de
   cables sale de un solo punto y no cruza por encima de ningún equipo, porque cada cliente es
   el final de su propio cable. El centrado es la posición por defecto, y cede cuando el cable
   de un tránsito tiene que pasar por el centro de un área estirada: se aparta el switch y queda
   libre el paso. Manda el cable, no el centro, porque un cable encima de un equipo es un error
   de lectura del plano y un switch descentrado no lo es.

La distancia es una función del laboratorio, no del dibujo: se cuenta una vez, recorriendo el
grafo de redes y aparatos desde las redes declaradas como salida, y se guarda en cada área.

**Con varias salidas no se elige una: se mide contra todas y vale la más corta.** Hay
laboratorios con más de una —`f` declara `ny_salida` y `tk_salida`, una por sede—, y cada sede
se asoma a la suya. La distancia de un área es el **mínimo** de sus distancias a cada salida
declarada, que es lo que sale de recorrer el grafo una sola vez desde todas ellas a la vez. No
se toma una raíz —la sede lejana contaría saltos que no da, porque su tráfico no vuelve por la
salida de la otra—, ni se suman, ni se toma la mayor: un área con dos caminos a internet no
está dos veces lejos, está tan cerca como su salida más cercana; y quedarse con la mayor
hundiría en una banda honda algo que ya está fuera.

## Por qué

El plano gastaba el eje que sobra y estiraba el que falta. Medido sobre los laboratorios que
hay hoy:

- `k_small_business`, hoy: **388 × 1044** — una tira vertical de relación 1:2,7, que en una
  pantalla obliga a desplazar para ver el final.
- `k_small_business`, con esta regla: **1168 × 518**, relación 1,9:1, que es la de la pantalla
  donde se lee.
- `m_small_business_secured`, hoy: **1166 × 944**; con esta regla: **1148 × 809**, y en el orden
  que el laboratorio ya declara: internet, tránsito, y debajo la oficina y la sala de servidores
  a la par.

Y hay una segunda razón, que no es de píxeles: **el orden dice la topología**. Hoy la oficina y
la sala de servidores caen una debajo de la otra porque sí —las dos cuelgan del mismo
cortafuegos—, y el dibujo insinúa una jerarquía que la red no tiene. Leído de norte a sur, el
plano cuenta lo que el laboratorio hace: lo de fuera arriba, lo de dentro abajo, y a la par lo
que está a la misma profundidad.

## Lo que falta para que se dibuje así

**Hoy el motor no lo dibuja**, y esto no es un cambio de una tarde: la colocación y el trazado
de cables se construyeron para la geometría contraria —el área estrecha y alta, el cliente en
columna al lado del switch—, y cada invariante del plano se apoya en esa geometría. Medido con
el cambio aplicado en una rama: **19 comprobaciones en rojo** repartidas por `d`, `f`, `g`, `i`,
`k` y `m`. Los fallos, agrupados:

- **Cables que tachan lo que no deben**: la recta `rta4-swa4` pasa por el símbolo de `wsp5` en
  `d`; `rte1-fwe1` pasa por `swc1` y por su propio nombre en `m`; `fwe1-svs1` tacha el rótulo
  «Server room».
- **Dos cables del mismo equipo dibujados como uno**: `fwe1-swc1` y `fwe1-svs1` salen pegados
  163 px, porque ahora el cortafuegos tiene sus dos zonas a los lados y no encima y debajo.
- **Rótulos montados**: la línea de servicios del área (`10.111.99.0/30`) y el nombre de `rte1`
  compiten por el mismo punto en `m`.
- **Y las dos convenciones que esta decisión sustituye**, que fallan precisamente porque cambian
  de sentido: «el pie del plano queda a plomo» y «todas las redes miden lo mismo». Con bandas,
  el pie a plomo es **dentro de cada banda** —lo que comparte fila— y no entre bandas: la
  primera banda es un tránsito de dos equipos y no tiene por qué medir lo que la oficina.

El trabajo, en el orden en que se puede verificar cada capa:

1. **Bandas por distancia.** Hecho y verde: la cuenta y el agrupado no tocan la geometría, sólo
   el orden; con ellos solos, las 52 comprobaciones del plano pasan. Pero con ellos solos el
   plano de `m` se vuelve una torre de 428 × 2198, porque cada banda conserva la columna: faltan
   los pasos 2 y 3 para que el ancho se aproveche.
2. **Los renglones de la hoja**: switch arriba, clientes en fila, y el aire del final para el
   nombre del último.
3. **El trazado**, que es donde está el trabajo de verdad: separar el abanico de un equipo con
   varias patas, decidir cuándo la recta cruza un área que no es la suya, apartar el switch de
   un área estirada —dejando libre el centro por donde pasa el cable de un tránsito— y colocar
   el aparato asomado sobre la cabecera del área de abajo y no encima de su nombre.
4. **Las dos convenciones** en las pruebas, y las doce láminas regeneradas y miradas una a una.

Mientras eso no esté, la decisión está tomada y el dibujo no la cumple: es la diferencia entre
un ADR y un `git log`.

## La alternativa descartada

- **Dejar la columna.** Es lo que hay: gasta el ancho de la pantalla en aire y obliga a
  desplazar. Un plano que hay que recorrer con el dedo no se lee de un vistazo, y el de `k` es
  hoy una tira de 1044 px de alto.
- **Dibujar `m` a mano.** El plano se genera del laboratorio; escribir a mano lo generado deja
  dos verdades y la herramienta sobrescribe la una (`AGENTS.md` §3.3). El problema no es de
  `m`: es de la regla con la que se dibuja cualquier laboratorio.
- **Cambiar sólo el laboratorio** —mover el tránsito a su propio `/30`, meter la sala de
  servidores dentro del `/16` de la oficina— para que el motor viejo lo componga mejor. Sirve
  para un dibujo y no cambia la regla; el siguiente laboratorio vuelve al mismo sitio.
