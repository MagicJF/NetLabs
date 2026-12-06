# 0058 — El puente nombra la boca del panel, no su ordinal

- **Fecha:** 2026-12-06
- **Estado:** aceptada
- **Ámbito:** `deployment_engine/tools/identity.py`, `deployment_engine/tools/modelos.py`,
  la tabla de cables de `./netlabs docs`

## El problema

El nombre de un puente no cabe entero —15 caracteres de interfaz de Linux— y por eso la
punta se abreviaba con el **ordinal de la boca entre las cableadas**: `k_rte1p2_swc1p8`
eran la segunda boca con cable del router y la octava del switch. Leído contra el aparato,
ese nombre señala dos puertos que no son: `p2` es `ether2` y `p8` es `ether8`, la de
gestión, y ni una ni otra es el uplink, que está en `sfp-sfpplus1`.

Medido en `k_small_business`: la UI de Proxmox enseña el puente `k_rte1p2_swc1p8`, el
YAML dice `rte1:sfp-sfpplus1 ↔ swc1:sfp-sfpplus1`, y en el panel del CRS310 —y en el del
RB5009— esa boca se llama `sfp-sfpplus1` y está en la jaula, no en el cobre. Tres nombres
para la misma punta y dos de ellos apuntando a un puerto que está caído.

## La decisión

La boca entra en el nombre **como la numera el aparato**: el cobre por su número de panel
(`ether3` → `e3`) y las jaulas por su número de jaula, que es el que usa RouterOS y el que
rota la ficha (`sfp-sfpplus1` → `s1`, `sfp1` → `s1`, `sfp28-2` → `x2`). La letra es la de
la familia en RouterOS —`e` de ether, `s` de sfp, `x` de sfp28—, no una abreviatura de
«puerto»: una jaula también es un puerto. El ordinal entre
las cableadas desaparece: no describe el aparato, describe el orden en que el laboratorio
las fue declarando.

La derivación vive en `modelos.designador_de_boca`, junto a los nombres de boca que ya
eran la fuente de verdad, y no en el laboratorio: cualquier aparato del catálogo se nombra
igual sin tocar el motor. Con dos cifras la letra cae (`13`) —lo mismo que ya pasaba con
el cobre a partir de la 10—, así que caben hasta 99 bocas cableadas. Un canal de jaula
QSFP+ necesita tres caracteres (`q11`) y no cabe: el motor se para con ese motivo en vez
de inventar una abreviatura.

La documentación del laboratorio deja de tener que traducir: la tabla de cables enseña la
punta **y** la boca del aparato (`rte1s1 (sfp-sfpplus1)`), y la ficha ya incluía el
rótulo del panel.

## Lo que cambia en el mundo

El puente de un cable a una jaula se renombra **una vez**: `apply` crea el nuevo, mueve la
tarjeta y retira el viejo, que lleva la marca del laboratorio y ya no se declara. La tarjeta
es la misma —mismo índice y misma MAC—, así que el invitado se para, se le reescribe su
`netN` y se vuelve a arrancar: no se rehace, y su disco no se toca. No hay que tocar nada a
mano ni hay estado guardado: la diferencia se lee del hipervisor.

La garantía del cobre es más estrecha de lo que parece: un cable a una boca de cobre
conserva su nombre **sólo cuando el número de su boca en el panel coincide con el ordinal
que tenía**. `k_swc1p1_wsp1p1` sigue igual porque era la primera boca cableada y la 1 del
panel, pero un `hEX S` que sólo cablea `ether3` pasaba de `z_rta1p1_wsp1p1` a
`z_rta1p3_wsp1p1`: con cableado disperso, un laboratorio exclusivamente de cobre también
migra. No es una excepción a la regla —la boca es la del panel, no un ordinal nuestro—,
sino su consecuencia.

## La alternativa descartada

**Mantener el ordinal y enseñar la boca sólo en la documentación.** Es lo que había para
el plano: el nombre del puente queda corto y todo el mundo traduce al leerlo. Se descarta
porque el nombre del puente es lo que se ve en la UI del hipervisor y en un `bridge fdb`,
donde nadie tiene la documentación al lado.

**Alargar la punta con el nombre de la boca** (`k_rte1sfp1_swc1sfp1`): 19 caracteres, el
kernel no lo acepta. Un nombre de interfaz de Linux no perdona.

**Numerar las jaulas 9 y 10** para que el cobre y la fibra compartan una sola serie: el
panel del CRS310 no numera las jaulas —sólo rotula `SFP+` y sus LEDs—, y RouterOS las
llama `sfp-sfpplus1/2`. Sería inventar una numeración que el aparato no tiene.
