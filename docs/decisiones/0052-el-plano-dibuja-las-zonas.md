# 0052 — El plano dibuja las zonas que un cortafuegos separa

## Qué se decidió

Un laboratorio con zonas —fuera, perímetro, dentro, y lo que se enseña al mundo— no se lee como una
empresa: se lee como una **política**. Fuera, el
perímetro, dentro, y la zona que se enseña al mundo en medio. El plano tenía tres reglas que
servían para lo primero y no para lo segundo, y esta decisión arregla las tres.

1. **Un tramo sin equipos es un pasillo, no una red.** El cable que va del borde al perímetro
   (un `/30` entre el borde y el perímetro) no es un sitio donde vivan equipos: es el hueco por el que se sale. Se dibuja
   como **banda** a lo ancho del área que lo contiene, pegado al techo del que cuelga —igual que la
   nube—, y no como una caja más de la fila de abajo. Antes, dibujado como caja, el cortafuegos que
   lo cruza caía al pie del dibujo y su cable hasta la sede atravesaba la sede entera.
2. **El equipo que une dos zonas apiladas busca el hueco de la frontera.** Cuando dos áreas se
   apilan —la sede y la DMZ, una encima de otra— el equipo que las separa se apoya en la frontera
   común; si se queda en el centro, su cable baja por la misma vertical que los equipos de dentro y
   los tacha. Se prueba a lo largo de la frontera y se elige el punto cuya vertical esté despejada.
3. **El cable también ocupa.** El nombre de un equipo se coloca después de mirar qué hay alrededor,
   y alrededor sólo se miraban símbolos, rótulos de boca y bocas: un nombre podía escribirse justo
   encima de su propio cable y dejar al equipo sin identificar. Ahora los tramos rectos de los
   cables cuentan como sitio ocupado, y el segundo renglón de la cabecera de cada área también.

## Por qué en el motor y no en el laboratorio

Porque el laboratorio es un dato y el plano se genera: si el dibujo necesitara que un YAML concreto
se declarara de una forma concreta para salir legible, la regla estaría en el sitio equivocado. Las
tres reglas son generales —se cumplen en cualquier laboratorio con zonas apiladas y un cortafuegos
en medio— y por eso viven en `plano.py` y las comprueban las pruebas del plano, que corren sobre
todos los laboratorios del repositorio.

## El precio

El reparto del punto 2 se guía por lo que ya está colocado: es una heurística, no una demostración
de que exista hueco. Si no lo hay, el equipo se queda donde estaba y la prueba del plano lo dice —
tacha un símbolo, o monta dos nombres— en vez de dibujar algo bonito y falso.

Y la banda del punto 1 se salta la regla del pie a plomo (`test_el_pie_del_plano_queda_a_plomo`)
para las áreas sin equipos: una banda no es una red de clientes y no tiene que medir como ellas. La
regla se mantiene para las redes **con** equipos, que es donde el pie se descosía de verdad.

## La alternativa descartada

Que el laboratorio declarara el tránsito como una red normal y se aceptara el cruce. Se descartó
porque el resultado no era un plano peor: era un plano que **mentía** —un cable que pasa por encima
del símbolo de un cortafuegos se lee como si lo atravesara sin pasar por él, que es exactamente lo
contrario de lo que el laboratorio enseña—.

## Adenda — el pasillo se dibuja como pasillo, y no estira a nadie

La primera versión dejaba al pasillo con el **mismo tamaño que una red de clientes**: la regla de que
todas las redes de un plano miden lo mismo lo alcanzaba, y dos `/30` de tránsito ocupaban dos bandas de
1000x430. El resultado no era sólo grande: era **ambiguo**. Una caja enorme alrededor de un cable de dos
aparatos hace pensar que dentro vive algo, y que lo que cruza por fuera se escapa de su sitio.

Tres correcciones, todas en la medida:

- Un área **sin equipos y sin hijas** que existe para dar nombre a un cable (un `/30` entre dos
  aparatos) se marca como **pasillo** y mide lo que mide su cabecera más la mitad del aparato que se
  apoya en su borde: 71 puntos. Deja de ser una sala.
- El alto se iguala entre **redes** —hojas con equipos—, no con un área que contiene otras. La sede
  crece por lo que lleva dentro; estirar con ella a la DMZ de al lado le daba el doble de aire del que
  necesita y rompía la regla del pie a plomo por el otro extremo.
- El plano declara `data-pasillo` en cada caja, para que las comprobaciones distingan un pasillo de una
  red sin adivinarlo por su altura. Un área que la prueba tiene que excluir a ojo es una prueba que se
  puede equivocar.

## Adenda — un pasillo de dos direcciones es un cable, y no se le dibuja la caja

El pasillo se había quedado a medias: se medía estrecho —71 puntos, ya no una sala— pero seguía
saliendo con su **rectángulo**, y un rectángulo dice «aquí vive alguien». En un laboratorio de zonas
eso se lee mal: el tránsito `10.89.0.0/30` entre `rte1` y `fwe1` aparecía como un compartimento más,
al mismo nivel que la DMZ y que la sede, cuando no contiene ni un equipo ni un servicio.

La regla queda así: un área **sin equipos** y de **dos direcciones** (`/30` o más estrecha) no es un
sitio, es el cable que une sus dos puntas. Se dibuja el trazo —discontinuo, como el resto de lo que no
es un equipo— con su prefijo escrito al lado, y **sin caja**. Una red vacía de otro tamaño sigue
siendo un sitio sin nadie todavía: ésa conserva su caja, porque quitarle el rectángulo diría que es un
enlace y no lo es.

La marca del área (`data-area`, y `data-pasillo` con ella) se conserva aunque no haya rectángulo: hay
quien la lee —el plano y las comprobaciones—, y una caja que desaparece del dibujo no debe desaparecer
del modelo.

Medido en `i_acme_zonas_y_cortafuegos`: de cinco cajas a tres, con los dos `/30` —el tránsito de borde
y el cable de la sede— convertidos en trazos etiquetados.
