# 0033 — Los números de ADR no se repiten, y `check` lo bloquea

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** cómo se numera un ADR en `docs/decisiones/` y qué hace `./netlabs check` cuando
dos ficheros traen el mismo número. No cambia el contenido de ninguna decisión: cambia que el
repositorio no pueda quedarse con dos ADR que se citen igual.

## El problema

Un ADR se cita por su **número** (`docs/decisiones/0022`), en el diseño, en los comentarios del
motor y entre los propios ADR. El número es lo que hace que una cita diga de qué se habla.

Los números se reservan a mano al abrir una rama: cada ADR nuevo toma el siguiente libre. Dos
ramas abiertas a la vez no se ven la una a la otra, así que las dos pueden tomar el mismo número
«libre» y las dos estarán verdes —en su rama no hay duplicado, porque sólo llevan su ADR—. El
choque aparece cuando las dos entran en `main`: dos ficheros con el mismo prefijo `NNNN-`, y una
cita `docs/decisiones/NNNN` que ya no dice a cuál de los dos se refiere. Nada lo veía hasta
mirarlo a mano.

## La decisión

Una comprobación nueva dentro de `./netlabs check` —**«números de ADR sin repetir»**— recorre
`docs/decisiones/` y **falla si dos ficheros comparten número**. El fallo nombra el número
repetido y los ficheros que chocan, tal cual, para que se vea de un golpe qué hay que renumerar.

- El **número de un ADR** es el prefijo del nombre del fichero: `NNNN-titulo-en-minusculas.md`.
- Un fichero que **no empieza por un número** (`README.md`, una nota suelta) **no es un ADR y se
  ignora**: no se le pide nada.
- Un fichero que **sí empieza por dígitos** pero cuyo prefijo no es `NNNN-` (`29-titulo.md`,
  `20261-titulo.md`) se **avisa** como prefijo mal formado: en el directorio de ADR eso casi
  siempre es un número mal escrito, y callarlo lo escondería.
- La agrupación es por el **valor** del número, no por su texto: `0029` y `29` son el mismo número
  y chocarían igual al citarlo.

## La limitación, escrita

La comprobación mira **sólo el árbol que tiene delante**. En la rama de un PR que añade un único
ADR nuevo nunca saltará: dentro de esa rama no hay duplicado. Salta cuando dos ADR ya están
juntos, es decir, en `main` ya mezclados. **Detecta, no previene**: el objetivo es que bloquee el
árbol en cuanto el duplicado esté, para verlo antes de que la cita ambigua se propague. No
consulta ramas remotas ni `main` por red.

## Las consecuencias

- `main` hoy pasa sin más (llega hasta el 0028, todos distintos).
- Una fusión que deje dos ADR con el mismo número se para en `check`, con el número y los
  ficheros a renumera.
- La reserva de un número sigue siendo a mano; lo que deja de poder pasar es que dos acaben
  juntos sin que nadie se enteré.
