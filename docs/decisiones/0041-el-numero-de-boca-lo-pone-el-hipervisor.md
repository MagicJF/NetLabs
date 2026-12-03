# 0041 — El número de boca lo pone el hipervisor; el nombre, el cable

**Fecha:** 3 de diciembre de 2026
**Estado:** propuesta — necesita decisión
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

## Las opciones

1. **Rehacer el aparato hasta que salga en orden.** Es lo que hoy hace un humano con `destroy` y
   `apply`. No es determinista —12 de 14 salen mal— y convierte cada despliegue en una lotería que
   hay que vigilar. **Descartada como norma**; sigue siendo el remedio cuando falta una boca.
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

Mientras no se decida, el motor **no miente ni se para**: dice en voz alta qué bocas numera en otro
orden (`AVISO` en el informe) y para el `apply` sólo cuando falta una boca **que un cable usa**.

La segunda medida —que el mismo aparato pase de ordenado a torcido sin que nadie lo toque— es la que
más pesa: no hay «dejarlo bien una vez» posible, porque el número no se queda donde se le deja.
