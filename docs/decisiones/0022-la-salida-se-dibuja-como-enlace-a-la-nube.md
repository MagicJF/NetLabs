# 0022 — La salida se dibuja como enlace a la nube, y el tránsito se queda con la nube

**Fecha:** 28 de noviembre de 2026 — revisada el 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** el reparto del plano (`deployment_engine/tools/plano.py`); las nubes con `exit: true`
de un laboratorio; el rótulo de cada salida; la vista (`deployment_engine/tools/mapa.py`).

## El problema

El laboratorio `f_acme_cuatro_departamentos` declara **tres nubes**: el tránsito del proveedor y una
salida por sede (`ny_salida`, `tk_salida`). El plano las dibujaba **apiladas en columna, centradas
las tres en el mismo `x`**, encima de la caja de la empresa. Y las dos salidas salían con **el mismo
rótulo** —«Salida»— y sin bloque de direcciones (regla del ADR 0015), así que eran **indistinguibles
entre sí** y no se veía cuál era la de qué sede.

Peor: los routers de borde viven en los **extremos** de la empresa —`rte1` en el lado de Nueva York,
`rte2` en el de Tokio, cada uno a caballo del techo de su sede—, así que sus patas de salida tenían
que subir atravesando la caja del tránsito para llegar a una nube centrada que no era la suya. El
dibujo decía lo contrario de lo que dice la declaración: una salida de nadie, compartida.

La primera versión de este ADR lo resolvió separando las nubes: cada salida junto a su sede. Y al
mirar el plano, el dueño del laboratorio dijo sin rodeos que eso seguía estando mal:

> «¿por qué salen estas tres nubes? las dos de arriba no creo que aporten nada»

Tenía razón, y por un motivo de fondo: **tres nubes se leen como tres internets**. Y no son lo mismo
ni de lejos. El tránsito del proveedor es una red **con equipos dentro** —sus routers `rtp1` y `swc3`
viven ahí y el plano los dibuja—; una salida no contiene nada: dentro de `172.30.10.0/24` no hay un
solo equipo que dibujar, sólo la frontera por la que esa sede se asoma. Dibujar la frontera como una
caja más no era sólo ruido: ponía al mismo nivel una red del laboratorio y el exterior, y hacía
contar tres exteriores donde hay uno.

Lo que **no** se puede perder, y este ADR no toca: cada router de borde tiene de verdad **dos patas**
—`rte1` sale a `transito` por `p1`, a su sede por `p2` y a su salida propia por `p3`, con
`nat: masquerade` y su ruta por defecto por `172.30.10.1`—, el tránsito **entre sedes** va por el
proveedor (`198.51.100.1`) y la **navegación a internet** por la salida de cada sede. Son dos caminos
distintos (ADR 0018) y la declaración del laboratorio no cambia. Cambia **la forma de dibujarlo**, no
el hecho.

## La decisión

**Hay una sola nube, y las salidas son sus enlaces.**

- **El tránsito del proveedor se queda con la nube**: una **banda centrada** por encima de la
  empresa, que es por donde pasan las dos sedes —es del centro, y el centro es la empresa entera—.
  Es la única nube porque es la red del **proveedor** —una red que no es de la casa—, contenga o no
  equipos nuestros: que una nube contenga equipos sólo tiene sentido para el tránsito, no para las
  salidas; y un tránsito declarado sin nada dentro se dibuja igual como nube, con una pata desde
  cada router que se asoma.
- **Cada salida (`exit: true`) deja de ser un área y pasa a ser un enlace rótulado** desde el router
  de borde que la alcanza hasta esa nube —o hasta el borde del dibujo cuando el laboratorio no
  declara tránsito, que es el exterior que le queda—, con **su bloque** («172.30.10.0 - 172.30.10.255 (/24)») y
  **su nombre** («Salida de New York») escritos sobre el enlace. Así se sigue viendo que cada sede
  sale por su cuenta —y por dónde— sin multiplicar el exterior.
- **El enlace sale del costado del router y entra por el lado del router en la nube.** Por el centro
  del router de borde baja el cable de tránsito hasta el propio equipo: si la pata de salida
  arrancase centrada, las dos líneas caerían sobre la misma vertical y se leerían como una sola. Y
  dos salidas no comparten punto de entrada —ni en la nube ni en el borde del dibujo—: dos patas que
  entran por el mismo sitio se leen como una repetida.

En el motor: `exit: true` deja de crear una `Region` —dentro de una salida no hay nada que numerar ni
que contener—; `_enlace_de_salida` dibuja la pata como línea discontinua con su rótulo y su puerto;
el reparto reserva una banda bajo la nube para que quepa ese rótulo; y los routers de borde se
colocan sobre la **vertical de su sede**, no centrados bajo la nube —centrados caerían todos en el
mismo punto y ninguno diría de qué sede es—.

## Alternativa descartada

**Dejar las tres nubes y sólo mejorar sus rótulos.** Es la versión anterior de este ADR, y seguía
dibujando el exterior tres veces: dos de las tres nubes estaban vacías, y no había forma de saberlo
sin abrir el YAML. La nube no es una decoración del nombre de una red; es una red con alcance. Lo que
no tiene alcance propio —una frontera— se dibuja como lo que es: una línea que sale.

**Poner el enlace y además dejar la nube** (para «no perder» el dibujo anterior) duplicaría la misma
información dos veces —nombre y bloque— y el plano volvería a tener tres nubes. Se pierde la caja; no
se pierde ningún dato: nombre, bloque y puerto siguen escritos en el enlace.

## Lo que cuesta

- El plano deja de decir «aquí hay una red» con una nube para las salidas: la salida no tiene caja.
  A cambio, **cada nube del plano es una red de verdad**, y contar nubes vuelve a significar algo.
- La regla del ADR 0015 que quitaba el bloque a la salida queda sin objeto: el bloque vuelve, pero
  escrito en el enlace y no en una nube —que era lo que se leía como un segmento más de la casa—.
- En la vista, ninguna salida es un área, así que su leyenda («salida a la red pública») se queda sin
  uso: el mecanismo se conserva porque el rótulo de un área admite leyenda, pero hoy no lo emplea
  nadie.
- El tránsito entre sedes y la salida a internet siguen siendo cosas distintas en el plano sólo si se
  leen los puertos (`p1` al tránsito, `p3` a la salida) y los enlaces: es menos redundante que tres
  cajas, pero exige mirar una vez más.
