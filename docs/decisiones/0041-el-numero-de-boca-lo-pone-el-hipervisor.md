# 0041 — El número de boca lo pone el hipervisor; el nombre, el cable

**Fecha:** 3 de diciembre de 2026
**Estado:** decidida — se rehace el aparato mientras no numere en su sitio; uno que ya existía se para sin destruirlo (ver «Lo que se hizo»).
**Ámbito:** `deployment_engine/tools/converge.py` (`bocas_descolocadas`), `deployment_engine/tasks/ros.yml`, `deployment_engine/tools/identity.py` (modelos).

## El problema

El laboratorio `h` emula aparatos de verdad con todas sus bocas (26 en un `CRS326-24G-2S+RM`,
9 en un `RB5009UG+S+IN`), una tarjeta virtual por boca. Medido en su primer despliegue completo:

| Aparato | Boca que no cuadra |
| --- | --- |
| `swa1`, `swc2`, `swc3` | desde la 20: la 20 la numera `ether21`, la 21 `ether22`, … hasta la 24 `ether27` |
| `swa2`, `swc1` | la 25 la numera `ether27` y la 26 `ether25` |
| `rtp1`, `rte1`, `rte2`, `rta1`…`rta4` | la 9 la numera `ether10` |
| `swa3`, `swa4` | ninguna: sus 26 bocas salieron en orden |

Doce de catorce, torcidos. El patrón es siempre el mismo: **la tarjeta de gestión** —la última del
plan, `net26`/`net8`— aparece antes de tiempo, y todo lo que venía detrás se corre una posición.

El daño es concreto: el servicio que observa el sitio enseña sus puertos por `ifIndex`, que en
RouterOS es el orden de creación de la tarjeta. La boca que en el plano es `ether20` se ve como
«puerto 19». Cada cable sigue yendo a la boca que le toca y cada nombre es el de su tarjeta —el
motor renombra por `.id`, no por número—, pero **el número con el que se cuenta la boca no es el
suyo**, y una vista que numera mal es una vista en la que no se puede señalar un puerto por su
número.

## Lo que se midió (y lo que se descartó con la medida)

- **Apagar y arrancar el invitado no lo arregla.** Se probó sobre un aparato ya torcido y siguió
  torcido: el ciclo de encendido no le devuelve el orden. Y peor: un apagado forzado de un CHR **se
  llevó por delante su configuración** —volvió con identidad `CHR` y sin usuario—, y el motor escribió
  después sobre un puente que ya no existía (`400 input does not match any value of bridge`). El
  remedio hacía más daño que el defecto.
- **El orden no viene de cómo el laboratorio declara los cables.** Los dos aparatos que salieron
  bien tienen la misma forma de plan que los doce torcidos.
- **El orden ni siquiera es estable entre arranques.** Medido hoy: `swa3` y `swa4` salieron con sus 26
  bocas en orden en el primer despliegue y, dos pasadas después —sin recrearlas—, ya numeraban la 25
  como `ether27` y la 26 como `ether25`. Los nombres siguen siendo los de su tarjeta; el número que
  enseña la vista se mueve solo. Esto descarta cualquier arreglo que consista en «dejarlo bien una vez».
- **El orden no está en manos del invitado.** Lo fija cómo el hipervisor escribe las tarjetas en su
  config, y el invitado se limita a enumerarlas al arrancar: ni apagar, ni arrancar, ni renombrar lo
  ponen en el orden que uno quiera — el aparato no obedece, y a veces ni se mantiene (punto anterior). Ref: `netlabs_bocas_descolocadas` compara el `default-name` de fábrica contra el puesto,
  que es el único dato que sobrevive a la renombrada.

## La ley, medida al final

Con el orden bueno —el de creación, que es el `.id` de RouterOS, no la lista de
`/rest/interface`, que viene por nombre— la foto del mismo hipervisor, el mismo día:

| Aparato | Tarjetas | `ifIndex` (lo que ve la vista) |
| --- | --- | --- |
| routers (4 de 5) | 10 | `ether1…ether8, sfp-sfpplus1, mgmt`: en su sitio |
| dos switches | 27 | `ether1…ether24, sfp1, sfp2, mgmt`: en su sitio |
| un switch | 27 | rotado 6: empieza en `ether7` y `ether1…ether6` van al final |

`mgmt` aparece en estas fotos porque se tomaron antes de la [0049](0049-la-gestion-conserva-el-nombre-de-su-panel.md):
desde ella la pata de gestión conserva el nombre de su panel. La numeración —lo que esta decisión
fija— no cambia.
| un switch | 26 | rotado 21 **y con `ether20` ausente** |

Mismo modelo, mismas tarjetas, mismo hipervisor: unos arrancan en orden y otros no. **Es una
carrera al arrancar, no una ley que se pueda invertir.** Y se pierde una tarjeta de vez en
cuando, con lo que un puerto con cable desaparece del aparato.

La causa está por encima del invitado: Proxmox reparte las ranuras PCI de las tarjetas en un
orden que no es el de las bocas —las seis primeras van a `0x12…0x17` y el resto empieza en
`0x1`—, y el invitado, al arrancar, unas veces enumera en el orden en que se las enchufaron y
otras en el de las ranuras. Cuando gana el de las ranuras, la numeración sale rotada 6.

## Las opciones

1. **Rehacer el aparato hasta que salga en orden.** Medido: unos arrancan bien y otros no, la
   misma tarde y con la misma forma. Recrear no lo garantiza; convierte el despliegue en una
   lotería que se puede repetir con tope (recrear hasta 4 veces y rendirse diciéndolo), pero
   cuesta minutos por aparato y no promete nada. **Es la única que puede dar la numeración
   buena hoy**, y por eso está sobre la mesa pese a lo feo.
2. **Aceptar el número del hipervisor y atar el nombre a la MAC.** El nombre de cada boca es el de
   su cable (ya lo es); el número que enseña la vista es el que el aparato le dio. Se documenta que
   el «puerto N» de la vista no es `etherN`, y quien señale un puerto lo hace por su nombre. Cero
   código nuevo, cero mentiras nuevas… pero deja en pie justo lo que el usuario vio como desorden.
3. **Forzar el orden al crear el invitado.** Escribir las tarjetas en el config una a una, en orden,
   con la máquina parada, y comprobar antes de arrancar que el invitado las enumera como el modelo.
   Si el hipervisor respeta el orden de escritura, es determinista y la promesa «boca N es etherN»
   se cumple siempre. **Necesita una prueba corta** (un invitado de 27 tarjetas, crear, arrancar,
   leer el orden) antes de decidir: la hipótesis de que Proxmox conserva el orden de inserción de
   las claves `netN` no está medida, y la lectura del API las devuelve desordenadas.

## Recomendación

Probar (3) con un aparato desechable. Si el orden se obedece, es la respuesta: el motor deja de
depender de la suerte y la vista numera como el plano. Si el hipervisor reordena por su cuenta, la
respuesta es (2) con el porqué escrito aquí, porque (1) no es una norma sino una esperanza.

## Lo que se hizo

El motor **rehace el aparato** —sólo uno recién nacido en esta misma pasada— mientras no numere
en su sitio, con tope (tres intentos) y antes de escribirle nada: se pierde el cuerpo y no la
configuración. Medido en el laboratorio de verdad, no en teoría:

- un aparato rotado **sigue rotado** después de apagarlo y arrancarlo dos veces;
- un aparato **rehecho desde cero** salió numerando en su sitio, cuatro veces de cuatro;
- un CHR recién nacido **atiende lecturas antes que escrituras**: las 26 primeras escrituras
  entraron y las siguientes volvieron 400 hasta que terminó de arrancar. Se sondea con una
  escritura que no cambia nada (`/system/identity/set` a su propio nombre) antes de escribir,
  en vez de esperar a ciegas.

Un aparato rehecho es **otro aparato con el mismo nombre y la misma dirección** también
para la vista: su ficha —sus interfaces, sus índices, lo que recolecta— es la del anterior,
y la vista lo pinta en rojo aunque el nuevo conteste a SNMP. Medido: cuatro aparatos
rehechos, cuatro en rojo. Por eso el registro **retira la ficha y la vuelve a dar de alta**
en el mismo `apply`, para todo aparato que nazca o se rehaga en esa pasada, y sólo si la
ficha lleva la marca de este laboratorio (AGENTS.md §3.6). Sin eso, cada reintento de
numeración dejaba un nodo en rojo hasta que alguien lo limpiaba a mano.

Y queda comprobado por el número que ve la vista (SNMP `ifDescr`), no por el `.id`:
`ether1…ether24, sfp1, sfp2, mgmt` en los 14 aparatos.

Lo que hace el motor hoy —una sola explicación, la misma de «Lo que se hizo»—: mide el orden
por el `.id` (el de creación, que es el que numera) y, si no está en su sitio, **rehace el
aparato mientras nació en esta misma pasada**, con tope de tres intentos. Un aparato **que ya
existía no se destruye**: puede tener configuración dentro de áreas que este laboratorio no
declara, y recrearlo se la llevaría por delante (`docs/diseno.md` §4.4); el `apply` se para
nombrando las bocas. Un `apply` sobre un laboratorio ya desplegado, por tanto, nunca borra y
recrea sus aparatos por este motivo —sólo los que acaban de nacer en la misma pasada—. Los
nombres siguen siendo los de su cable en todos los casos: lo que se mueve es el número de la
vista.

La segunda medida —que el mismo aparato pase de ordenado a torcido sin que nadie lo toque— es la que
más pesa: no hay «dejarlo bien una vez» posible, porque el número no se queda donde se le deja.
