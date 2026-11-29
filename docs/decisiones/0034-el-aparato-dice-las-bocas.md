# 0034 — El aparato que declara un equipo elige la FORMA de la máquina, no su silicio

**Fecha:** 29 de noviembre de 2026
**Estado:** aceptada
**Ámbito:** qué se emula de un equipo de red. Un equipo puede declarar con `model` el aparato real
que representa (`hEX`, `CRS310-8G+2S+IN`, …) y el motor deriva de ahí **sus bocas**: cuántas tiene,
cómo se llama cada una y de qué tipo es. Cambia cómo se declara un cable (dice a qué boca va, no un
número), cómo se emula el aparato (entero, con las bocas sin cable caídas) y cómo se dibuja. **No
cambia** el tamaño del invitado ni añade ninguna emulación del aparato por dentro.

## El problema

La máquina emulada de un equipo de red tenía tantas tarjetas como cables escritos
(`len(networks)`), y RouterOS las nombraba por orden de creación: `ether1..etherN`. Dos
consecuencias, las dos de la misma raíz:

1. **El nombre del puerto no era el del aparato.** El plano rotulaba `p3` y el router decía
   `ether3`; en un aparato de verdad, la tercera jaula no se llama `ether3` sino `sfp-sfpplus1`. Se
   hablaba de dos cosas distintas con el mismo cable.
2. **El aparato no tenía forma.** Un switch de 5 bocas y uno de 48 se emulaban igual: un juego de
   tarjetas del tamaño exacto del cableado. Un armario de departamento con ocho bocas de cobre y dos
   jaulas —y cuatro cables— se veía como un trasto de cuatro bocas justas, que no existe.

Y había un efecto colateral: el número de cables fijaba el número de puertos, así que no se podía
describir el aparato y cablerlo por separado.

## La decisión

**1. Un catálogo curado, en el repositorio y cerrado.** `deployment_engine/tools/modelos.py` guarda
el catálogo: identificador, familia, clase (`router`/`switch`) y la lista **ordenada** de bocas de
cada aparato, con el nombre que RouterOS usa de verdad (`ether1..etherN`, `sfp-sfpplus1..`,
`sfp28-1..`, y las jaulas QSFP+ desdobladas en sus canales `qsfpplus1-1..4`). Los datos van escritos
y fijos —**nada de consultar internet en tiempo de ejecución**— y salen de las fichas y manuales de
MikroTik, anotados en la cabecera del módulo. Cubre el rango entero, porque la gracia es **elegir**:
enrutadores de puesto y de operador, y conmutadores de bolsillo, de armario y de distribución, de 5 a
60 bocas (nueve aparatos: cinco enrutadores y cuatro conmutadores).

**2. `model` es OPCIONAL y afina, no sustituye.** Un laboratorio sin `model` se comporta exactamente
como hoy: `networks` es la lista de siempre y el orden numera las bocas. `type: switch`/`type: router`
ya existía y sigue mandando; `model` sólo dice **qué aparato** de ese tipo es, y se comprueba que
casa (un `router` no puede declarar un aparato `switch`). Un `model` que no está en el catálogo es un
error, no un aparato que se inventa.

**3. El aparato elige el TAMAÑO, no el silicio — el que el equipo necesita.** El catálogo tiene de
todo precisamente para no poner un trasto de 48 bocas donde el laboratorio usa cuatro patas: con el
aparato ajustado, las bocas libres son pocas. **Los núcleos, la memoria y el disco del invitado NO
salen del catálogo**: siguen siendo los de `resources`, como lo decidió el dueño. El catálogo describe
la forma del aparato; su ficha real se anota en un comentario, para leer, no para dimensionar.

**4. El cable declara su boca.** Con `model`, `networks` deja de ser una lista y pasa a ser un mapa
boca→red: `networks: {ether1: ny, sfp-sfpplus1: transito}`. Un cable a una boca que el aparato **no
tiene** es un error de validación, con el mensaje delante; y un cable a una boca que el aparato tiene
pero el equipo no declaró también, porque sería un cable que sale de una boca que nadie dijo. Esto es
lo que de verdad da valor: al rotular el cable por la boca, el plano y el mapa dicen el nombre que el
router usa, y el problema del `p1` contra `ether1` desaparece de raíz.

**5. La máquina emulada tiene el aparato ENTERO.** Por defecto se emula una tarjeta por boca del
aparato —las que llevan cable y las que no—, no sólo las cableadas: un switch con nada enchufado
enseña sus bocas caídas. Las bocas sin cable se cuelgan de **un puente ciego por equipo** —aislado,
creado sólo para eso—, con lo que RouterOS las muestra caídas sin que el motor invente un cable que
nadie declaró, y sin que dos aparatos queden unidos por sus bocas libres. La consecuencia querida: el
informe dice en voz alta «el aparato de `swa1` es un CRS310-8G+2S+IN: 10 bocas, 4 cableadas, 6 libres
que se emulan caídas», y así un modelo más grande de lo que el laboratorio necesita **no se cuela en
silencio**.

**6. El motor renombra cada tarjeta al nombre de su boca.** RouterOS auto-nombra `ether1..etherN` por
orden de creación, así que para que un cable a `sfp-sfpplus1` caiga de verdad en la boca que ese
aparato llama así hay que **mapear cable → tarjeta → nombre**: el aparato da el orden (la tarjeta N
nace `ether<N+1>`), y el motor, ya con el router arrancado, renombra por el `default-name` de fábrica
—que sobrevive al renombrado, igual que en la pata de gestión (ADR 0032)— al nombre real de la boca.
Es idempotente: la segunda pasada no escribe nada. Un equipo sin `model` no se renombra nunca.

**7. Lo que NO cabe entero, lo dice.** El tope de la MAC derivada (`derive_mac`) da un campo
de dos dígitos hexadecimales a la tarjeta —256—, así que no es ella la que aprieta. **El muro
de verdad es el hipervisor:** cada boca emulada es UNA tarjeta de red y cada cable UN puente,
así que un laboratorio con varios aparatos de 48 bocas enteros se lo lleva por delante. Por eso
el dial está en **32 bocas** (`EMULACION_MAX_BOCAS`, medido contra `derive_mac`, no supuesto):
es lo que cubre entero el aparato arquetípico —un switch de 24 bocas de cobre y 2 de fibra (26),
con holgura— y deja fuera, a propósito, el armario de 48. Un aparato de más bocas —un CRS354 de
60— no se cuela: al validar se para y pide declarar `bocas: cableadas`, que emula sólo las patas
cableadas (la opción declarativa; el defecto sigue siendo el fiel).

## El límite, dicho en voz alta

Esto describe la **forma** del aparato. No es el aparato. En el laboratorio **no** hay conmutación en
hardware, ni descarga por ASIC, ni PoE, ni semántica de fibra (un cable a una boca `sfp+` es cobre del
hipervisor), ni caudal, ni VLAN por hardware, ni la CPU ni la memoria del aparato. Y los recursos del
invitado no son los del aparato: son los que el equipo declara. Un equipo con `model` es un RouterOS
con el juego de bocas de su aparato y **su mismo nombre de boca**, no un banco de pruebas del
aparato. Sin este párrafo, el laboratorio aparentaría ser real, y eso sería peor que ser honestamente
teórico.

## Coste medido

En `f_acme_cuatro_departamentos` (14 equipos de red, 25 cables), con el aparato entero emulado:

| | |
|---|---|
| tarjetas de red del laboratorio | **118** (106 en los equipos de red + 12 en los puestos y servidores) |
| máximo por invitado | **11** (los cuatro switches de acceso CRS310: 10 bocas + gestión) |
| puentes ciegos | **14**, uno por equipo con bocas libres (`f_<equipo>libres`) |
| puentes de cable | 25 (los mismos que antes: el aparato no añade cables) |
| bocas libres emuladas caídas | **52** (2+4+3+3+2+2+3×4+6×4) |

El tope real por invitado en este repositorio son 32 bocas (`EMULACION_MAX_BOCAS`), así que 11 es
holgado; 14 puentes más en un hipervisor que ya trae los del laboratorio es barato, y su nombre
(`f_<equipo>libres`) los hace reconocibles y retirables como cualquier otro. Con los aparatos
ajustados al tamaño que cada equipo necesita, el coste no crece: si en vez de eso se le hubiera
puesto a cada switch un CRS354, no habría cabido entero en un invitado y habría habido que declarar
`bocas: cableadas`. **El muro de verdad es el hipervisor, no el número:** cada boca es una tarjeta y
cada cable un puente, así que el mismo laboratorio con los 14 aparatos de 48 bocas completos se
llevaría por delante al hipervisor.

Los de arriba son números del plan (y del tope de tarjetas del motor), no de un laboratorio
desplegado. Lo que SÍ se midió en el hipervisor real, con estos aparatos emulados, es el coste de
ARRANCAR: un invitado de once tarjetas tardó ~96 s en levantar su `kvm` y el hipervisor dio la tarea
`qmstart` por fallida —«got timeout»— aunque la máquina acabó arrancando; con el hipervisor ocupado a
la vez por otra convergencia, hasta un invitado de seis tarjetas rebasó ese tiempo. El motor no sigue
a ciegas: si la tarea de arranque no cuaja, planta el `apply` en lugar de dar por bueno un invitado
que no responde. Es la cara fea de emular el aparato entero —muchas tarjetas por invitado pesan en el
arranque, no en el tamaño del invitado, que no cambia— y es otra razón para dejar el dial en 32.

## Consecuencias

- `deployment_engine/tools/modelos.py`: nuevo. El catálogo, `TIPOS_DE_PUERTO`, `EMULACION_MAX_BOCAS`.
- `deployment_engine/tools/identity.py`: `bocas_de`, `patas_declaradas` (lee el mapa boca→red),
  `bocas_libres`, `tarjetas_de`, `indice_de_pata`, `nombre_de_routeros`, `_validate_modelo`; el
  puente ciego por equipo en `cables()`; y el informe del aparato en los efectos del plan.
- `deployment_engine/tools/converge.py`: `_renombrado_de_bocas` (el renombrado por `default-name`),
  e `interface_of` lee la boca real de la tarjeta en vez de contar redes.
- `deployment_engine/tools/plano.py` y `mapa.py`: el rótulo del cable es el nombre real de la boca
  (abreviado para que quepa: `sfp-sfpplus1` → `sfp+1`); el plano coloca los rótulos apartándose de lo
  ya escrito, porque un `ether2` es más ancho que un `p2`.
- `labs/f_acme_cuatro_departamentos/`: migrado como demostración, con el aparato del tamaño que cada
  equipo necesita (hEX, hEX S, CRS305-1G-4S+IN y CRS310-8G+2S+IN). Los demás laboratorios no llevan
  `model` y se comportan como antes.
- La forma del YAML, el catálogo y el límite quedan en `docs/diseno.md` §2 y §3.9.
- El nombre de la punta del cable no lleva `p` cuando el puerto ocupa dos cifras (`rte110`), para
  que quepa en los 15 caracteres sin tocar el puerto de una cifra (`rte1p1`): nada desplegado migra.
- La derivación de MAC da dos dígitos hexadecimales a la tarjeta (`derive_mac`), lo que deja sitio
  al campo de dos bytes del vmid. **Cambia la MAC de todo invitado ya desplegado**; el motor la
  reconcilia en el siguiente `apply` (reserva la dirección nueva y recrea la tarjeta, y con ella el
  invitado), pero conviene saberlo.
- **Lo que este ADR no puede afirmar sin desplegar:** que RouterOS renombre y muestre caídas las bocas
  libres como aquí se describe exige un `apply` contra el hipervisor de verdad; lo comprobado en frío
  son las pruebas puras del catálogo, la validación, la derivación de tarjetas, el renombrado y el
  plano.
