# 0056 — El cable va por la recta; la escuadra es el rodeo

## Qué se decidió

Un cable entre dos equipos se dibuja **de punta a punta en línea recta** siempre que esa recta
no tache nada: ni el símbolo de un tercer equipo, ni el nombre de nadie, ni el rótulo de un área,
ni el de una salida. Sólo cuando la recta tacha algo se busca el recorrido en escuadra —el carril
entre columnas, el borde del pasillo, el rodeo por fuera de lo que estorba—, que hasta ahora se
usaba siempre.

La regla vive al principio del trazado (`cable_entre`), no en cada caso: se prueba la recta
primero y, si pasa el mismo examen que ya se hacía para los rodeos (`estorban` + `_libre`), se
dibuja. Es el mismo criterio de siempre —un cable no puede tachar el plano—, sólo que ahora se
aplica antes de decidir el camino en vez de después.

## Por qué

Rodeando, el plano mentía en dos direcciones. Hacia fuera, un enlace corto entre dos equipos de
áreas vecinas daba la vuelta al lienzo —medido: un cable de `fwi2` a su switch recorría 2,4 veces
la distancia recta— y el ojo lee ese recorrido como un camino que el cable no hace: un cable de
red es un segmento, no una tubería. Hacia dentro, las escuadras apiladas de varias áreas ponían
tres y cuatro codos donde hay una recta, y con ellos el plano se volvía un jeroglífico de líneas
paralelas que hay que seguir con el dedo.

La escuadra sigue siendo la respuesta correcta cuando hay algo en medio —es lo único que evita
tachar un símbolo o un nombre—, así que no se retira: se relega a cuando de verdad hace falta.

## Qué cambia en lo que ya estaba decidido

- **ADR 0052** (el plano dibuja las zonas): intacta. Las zonas se siguen dibujando como bandas y
  los `/30` como trazas discontinuas. Lo que cambia es por dónde entra el cable a la zona.
- **El puente en los cruces** (adenda de 0052): sigue igual y ahora se usa más, porque con cables
  rectos hay más cruces que antes eran esquinas. Un cruce sigue dibujándose con su arco, para que
  se distinga de una unión.
- **Los rótulos de boca**: todos pasan por la colocación final, también los `p{N}` de un equipo
  sin modelo. Colocados sobre la marcha, dos cables que salen casi en la misma dirección escribían
  sus dos bocas en el mismo punto y el plano decía `p3` donde hay `p3` y `p4`.

## La alternativa descartada

**Dejar la escuadra como camino por defecto y sólo acortar el rodeo cuando fuera muy largo.** Se
descartó porque el umbral es un número inventado que hay que explicar en cada plano, y porque el
defecto no era la longitud sino la forma: una escuadra sin nada que esquivar no es un rodeo más
corto, es un dibujo que dice lo que no hay.

**Dibujar siempre recto, ignorando lo que estorba.** Se descartó sin probarlo: un cable que tacha
el nombre de un equipo deja el plano sin poder decir qué aparato es, y ya hay una prueba
(`test_ningun_cable_atraviesa_un_simbolo_ajeno_ni_un_nombre`) que lo impide por laboratorio.
