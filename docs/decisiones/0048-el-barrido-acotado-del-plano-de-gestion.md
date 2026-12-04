# 0048 — El barrido acotado del plano de gestión

## Qué se decidió

`./netlabs barrido <lab>` contrasta, **a demanda y sin escribir nada**, lo que el sitio pudo
haber dado en el plano de gestión con lo que la ficha declara. Recorre las direcciones que salen
de un vmid del rango declarado en `netlabs.yml` (`vmids.min..vmids.max`), las sondea con ICMP y
contrasta el resultado con el plan del laboratorio y con lo que la vista conoce de cada dirección.

El contraste tiene **cuatro cuentas separadas**, no un número mezclado:

- **(a) contesta y no está declarado** — un equipo en el plano que ninguna ficha pide. Puede ser
  un resto de otro laboratorio, un aparato dado de alta a mano o basura. Se nombra; no se toca.
- **(b) contesta con un nombre repetido** — dos direcciones responden con el mismo nombre. La
  vista los confunde entre sí y una terminal abierta desde la consola puede ir al equivocado.
- **(c) existe sin la marca del motor** — el objeto no lleva `netlabs lab=…` en su comentario.
  Lo que es del sitio —el invitado de gestión— se excluye siempre, no sólo cuando se barre el
  laboratorio de control: su plan no lo declara en un laboratorio normal, y sin excluirlo por el
  nombre que el sitio le da (`netlabs.yml` → `management.guest`) el propio servidor de la vista
  saldría a la vez en (a) y en (c). Nunca llevó marca y no es un hallazgo (ADR 0020 ya midió que
  los dos objetos sin marca del sitio son suyos).
- **(d) declarado que no responde** — la ficha lo pide, se sondeó y el sondeo no lo oyó. Es un
  invitado apagado o roto, no un equipo de más.

Las cuentas se solapan a propósito. Un equipo que contesta y no está declarado puede estar además
sin marca, y las dos cosas se dicen: separarlas es lo que permite saber **qué** falta —la ficha o
la procedencia— en vez de sólo que algo falta.

Fuera de las cuatro cuentas hay dos cosas que **no se juzgan** y se dicen aparte, porque contarlas
como hallazgo o como «no responde» sería mentir sobre lo que no se miró:

- **fuera del rango de vmids** — el plan conserva un invitado que ya existía aunque
  `vmids.min..vmids.max` se haya reducido o movido; `candidatos` ya no recorre su dirección. No es
  «no responde»: no se sondeó porque el acotamiento la dejó fuera.
- **sin sondear** — el tope cortó la tanda antes de llegar a esa dirección. Tampoco es «no
  responde»: no haber mirado no es haber oído silencio.

## El rango que recorre, y por qué no el /16 entero

La red de gestión es un **/16** —65 536 direcciones— y el barrido **no** la recorre entera.
Recorre el rango de vmids del sitio, hoy `100..9999`: **9 900 direcciones**, con sus dos bordes.
El motivo no es ahorrar tiempo, es que el sitio **no reparte direcciones**: la de cada equipo es
una función de su vmid (§3.3). Un invitado de este motor sólo puede tener un vmid de ese rango,
así que las demás direcciones del /16 no las puede haber dado el sitio. Barrerlas sería multiplicar
por seis el trabajo para visitar direcciones que ningún equipo del sitio puede ocupar, y —peor—
convertiría en hallazgo cualquier vecino de otro hipervisor o de otro uso del espacio.

Un vmid del rango que no cabe en el /16 (el rango se puede declarar más alto que el plano) se
salta: no tiene dirección derivada que sondear. El plano mal declarado no se salta: el barrido no
empieza y lo dice. El acotamiento está en una sola función (`barrido.candidatos`), probada con los
bordes y con el tope del plano; si alguien lo abre al /16, esa prueba se rompe.

## El ritmo

- **ICMP de un paquete y un segundo** por dirección (`ping -c1 -W1`): es el sondeo que la propia
  vista usa para saber si un equipo contesta, y no añade dependencias.
- **En tandas de 1 000 direcciones**, por la **única puerta a un interior** (`interior_ssh.yml`,
  sin salto: el túnel aterriza en el invitado de gestión). Las direcciones viajan por la entrada
  estándar, no en la línea de órdenes, y de la misma puerta se lee después la vista. No hay una
  sexta vía.
- **32 pings en paralelo** (`xargs -P 32`) dentro de cada tanda. Una tanda de 1 000 tarda, en el
  peor caso, unos 32 segundos.
- **Tope global de 600 segundos**, y un tope por tanda derivado de su tamaño (`n / 32 + 15`), pero
  **acotado por el tiempo que queda**: una tanda lanzada al final no puede vivir más que el reloj
  global. Al cerrar cada tanda se vuelve a mirar el reloj. El tope global manda: antes de cada
  tanda se mira y, si se agotó, no se lanza. **No hay `sleep` a ciegas** en ninguna parte.
- Cada dirección visitada deja una línea —`R:` si contestó, `N:` si calló—, no sólo las que
  contestan. Así, cuando el tope corta una tanda, las respuestas que ya llegaron se conservan y se
  sabe **qué direcciones llegaron a sondearse**; las que no, quedan sin juzgar en vez de contarse
  como «no responde».
- Si el tope se agota, el informe dice **cuántas direcciones se sondearon y cuántas quedaron sin
  sondear**, y el verbo sale con código 1. Un barrido a medias que no lo dijera se leería como un
  barrido limpio.

## Qué contrasta, y qué no

- **Sólo lo que tiene dirección en el plano de gestión.** Un equipo de red entra por su pata OOB
  (derivada de su vmid) y el invitado de control por la suya. El conjunto declarado sale del mismo
  `plan` que calcula `apply` —mismos vmids, misma validación—, así que el barrido no tiene su
  propia idea de dónde está cada cosa. Un **nodo final con dirección fija** vive en la red de su
  laboratorio, no en la OOB: no tiene pata de gestión, este barrido no puede verlo y no lo declara
  —si lo declarara, saldría siempre como «no responde»—. Un nodo final que pide DHCP sin reserva no
  tiene dirección que contrastar y tampoco aparece: no se inventa la que le tocaría.
- **La vista es opcional y se dice cuando falta.** Los nombres y la marca salen de la vista, por
  la misma puerta y con la puerta de la quinta vía (`netxms_entrar.yml`). Si el API no contesta,
  el informe lo dice y la cuenta (c) queda **sin juzgar**, no en falso: una marca desconocida no
  es una marca ausente. Y como (c) no se pudo mirar, el verbo sale con código 1 aunque las otras
  tres den cero: no se puede certificar lo que no se ha mirado. De la ficha se toman sólo
  dirección, nombre y comentario; las credenciales que trae no salen del invitado ni pasan por un
  fichero temporal.
- **No se borra ni se escribe.** Igual que el resto del motor: se nombra lo que sobra y decide una
  persona. Ni el hipervisor, ni la vista, ni el invitado se tocan más allá de leerlos.

## Lo que falta

El barrido del plano de gestión **no ve los nodos finales**, porque no están en ese plano. Un
barrido de las redes de cada laboratorio sería otro barrido, con otro acotamiento (los espacios
que el laboratorio declara) y otra puerta; no se ha hecho aquí y no se finge. Lo que sí queda
cubierto es lo que el ADR 0020 dejó pendiente: el rango exacto y el ritmo, y la comprobación de lo
que existe y no está declarado en el plano compartido.

La lectura de la vista y el sondeo se han probado **en seco** (sintaxis del libro y funciones
puras); no se han ejecutado contra el hipervisor en esta rama. El primer `./netlabs barrido` real
es la prueba que falta, y su registro queda en `logs/<lab>/barrido-<fecha>.log`.

## Alternativa descartada

**Recorrer el /16 entero.** Es lo que el ADR 0020 dejó escrito como «el plano de gestión entero»,
y con 65 536 direcciones a un segundo por dirección y 32 en paralelo son ~34 minutos para visitar
direcciones que ningún vmid del sitio puede tener. El acotamiento por el rango de vmids no pierde
ni una dirección que el sitio pueda haber dado, y hace el barrido repetible delante de una consola.

**Sondear en serie.** 9 900 segundos —casi tres horas— para lo que en tandas tarda minutos; y sin
tope, un solo equipo que no contesta alarga el barrido sin que se sepa cuándo acaba.

**Dar de baja lo que sobra en el mismo verbo.** Convertiría un contraste en un borrado guiado por
un ping, sin la marca que el resto del motor exige para tocar algo. La decisión de retirar un
equipo ajeno es de una persona, con el nombre delante (ADR 0014, ADR 0020).
