# 0042 — La boca de gestión es una boca del aparato, no una tarjeta de más

## Qué se decidió

La pata de gestión de un equipo de red **es la última boca de cobre de su modelo**, cableada al
puente de gestión. El invitado tiene exactamente las tarjetas de su panel: 26 en un
`CRS326-24G-2S+RM`, 10 en un `CRS310-8G+2S+IN`, 9 en un `RB5009UG+S+IN`.

De ahí salen tres reglas, y las tres se comprueban antes de desplegar:

- un laboratorio **no puede cablear** esa boca: sería pedir dos dueños para el mismo puerto;
- el modelo tiene que tener **una boca de cobre de sobra**, contando cables y reservas. Si no la
  tiene, el laboratorio cambia de modelo —es lo que se hace en un armario: si no queda boca, no
  hay dónde llevar el cable—;
- con `bocas: cableadas`, la boca de gestión **se emula igualmente**: su cable existe aunque el
  laboratorio no lo declare.

Un equipo **sin modelo** no promete panel y sigue como estaba: el motor le añade la tarjeta de
gestión al final.

## Por qué

1. **Fidelidad.** Un `CRS326` tiene 26 bocas y una consola; no tiene un puerto «MGMT». En un
   armario se coge un cable y se lleva de una de sus bocas al switch de gestión. El invitado que
   se emula tenía 27 tarjetas: una más de las que el aparato enseña en su panel.
2. **Y una razón que costó dos tardes:** esa tarjeta de más era lo que el hipervisor colocaba
   donde le daba la gana. En `swc3` cayó en la posición 21 de 27 y corrió la numeración de todas
   las bocas siguientes —`ether22` pasó a llamarse `ether23`… y `sfp-sfpplus1` a `ether26`—. Seis
   recreaciones seguidas, mismo sitio. Sin tarjeta extra no hay nada que se pueda colar en medio:
   la numeración la fija el orden de las bocas del panel, que es el que se crea.

## El coste, medido

- `f` pasa sus siete switches de `CRS305-1G-4S+IN` (una sola boca de cobre, y ocupada) a
  `CRS310-8G+2S+IN` (ocho de cobre y dos jaulas).
- Ocho cables de `f` bajan de jaula a cobre: `wsp2` y `svs1` de cada `swa` entraban por
  `sfp-sfpplus2/3`. Un puesto de trabajo con tarjeta SFP+ de 10G era la parte que no se parecía a
  la realidad; por cobre es como va un puesto.
- Los planos de `f` se regeneran y sus siete switches pasan a tener 10 bocas emuladas.

## Alternativa descartada

**Dejar la tarjeta de más y tolerar la numeración corrida.** Rechazada: el aparato emulado tendría
una boca que su panel no tiene, y el motor tendría que aceptar como bueno un equipo que la vista
numera distinto de como lo declara el laboratorio. Un fallo que aparece al recrear invitados y que
se arregla apagando la comprobación es un fallo que se queda.
