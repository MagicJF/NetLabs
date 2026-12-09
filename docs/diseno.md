# Netlabs · documento de diseño

**Para quien lo construye.** Este documento es el encargo. Describe un sistema que todavía
no existe. Lo que no esté aquí se decide con los principios de §2 y se anota como decisión
donde se implementa.

**Referencia autorizada y con reservas.** Existe un repositorio previo,
`/home/hermes/repos/netlabs-iac`, que puede consultarse. **No es un modelo a seguir**: fue un
desarrollo prematuro que llegó a verde y desplegó laboratorios reales, con aciertos claros (la
separación motor/laboratorio, la documentación comprobada) y errores y decisiones mal tomadas
(ceremonia excesiva, ficheros y capas de más, un vocabulario del interior que se volvió un
laberinto, despliegues lentos con esperas a ciegas, y un registro por llamada que nadie
leía). Se consulta para **no repetir lo malo** y para reutilizar ideas probadas; nunca para
copiar estructura ni para dar por bueno algo porque allí funcione.

**Idioma y nomenclatura.** La **prosa y los comentarios** van en castellano. Todo lo demás
—claves de la declaración, nombres de ficheros y directorios, verbos, campos de los
informes y mensajes de error— va en **inglés**, con el vocabulario de la API que
corresponda (`vmid`, `memory`, `cores`, `bridge`, `address`, `net0`, `ip/dhcp-server`,
`ip/service`). Un ingeniero tiene que poder leer el repositorio y la declaración **sin saber
castellano**; el castellano es para explicar, no para nombrar.

---

## 1. Qué es Netlabs

Netlabs despliega **laboratorios de red efímeros** —topologías de routers y equipos Linux—
en un hipervisor Proxmox, **exclusivamente por su API REST**, a partir de la declaración de
cada laboratorio, y los deja **observables desde la consola web de NetXMS**.

Tres objetivos, en este orden:

1. **Predictible y observable.** Lo desplegado es siempre lo declarado, se despliega igual
   cada vez, y se ve entero desde una sola consola.
2. **Rápido.** Un laboratorio se declara en un fichero y existe en pocos minutos; se retira
   sin dejar residuos.
3. **Comprensible.** El sistema completo cabe en la cabeza de una persona; la complejidad
   que no compre un objetivo se rechaza.

**No objetivos de esta versión:** aprovisionamiento por cloud-init (además, en este hipervisor
no está disponible: §3.8), agentes de monitorización dentro de los invitados, servicios
persistentes de infraestructura más allá del de observación, alta disponibilidad, multi-nodo,
Windows, contenedores de aplicación, ni certificados o gestión de secretos más allá de un
fichero ignorado por git.

**Un despliegue bien hecho vale más que uno rápido.** Los tiempos importan —un despliegue de
media hora no se usa—, pero no se persigue un cronómetro a costa de garantías: entre llegar
antes y saber que lo desplegado está bien, se elige lo segundo.

---

## 2. Principios

Cada principio lleva el fracaso concreto que evita.

### 2.1. El motor es agnóstico de los laboratorios

El motor sabe que existen nodos, redes, direcciones, roles y etapas; **no sabe qué topología
tiene nadie**. Conoce reglas genéricas (el identificador libre más bajo del clúster, la MAC
se deriva del identificador, el nombre dice qué equipo es), nunca valores. **Añadir un
laboratorio no toca ni un fichero del motor.**

*Evita:* el motor convertido en un archivo de casos especiales, donde cualquier cambio obliga
a leerlo entero.

### 2.2. Dos capas, sólo dos

```
engine/         generic: knows no lab
labs/<lab>/     the declaration of THAT topology, plus its documentation
```

Dentro de `engine/` no hay capas intermedias ni un subdirectorio por función: un fichero, un
propósito, y el nombre lo dice. Si un cambio pide una estructura más profunda, se justifica
por escrito o se descarta.

*Evita:* el laberinto de rutas donde ya nadie sabe dónde vive nada.

### 2.3. El estado deseado es la declaración; no hay otro estado

Cada laboratorio se declara en **un fichero YAML**, y ese fichero **es** el estado deseado.
**Ansible** lo lleva a la realidad, es **idempotente** y no guarda nada propio en disco: ni
inventario, ni fichero de asignaciones, ni memoria de lo que desplegó.

Todo lo derivado se **re-deriva** preguntando al hipervisor: identificadores, MAC,
direcciones de gestión y pertenencia. El **nombre de un equipo sí se declara** —es su
identidad—, y de él salen el hostname del invitado, su nombre en el hipervisor y las
puntas de sus cables. La **frontera de propiedad** —qué es de este
laboratorio y qué es ajeno— se lee también del hipervisor: un grupo de recursos con el
nombre del laboratorio y una descripción en cada nodo que dice a qué rol pertenece.

*Evita:* el estado que se desincroniza del mundo y convierte cada despliegue en una
negociación entre dos verdades.

### 2.4. Un único punto de entrada, con tres verbos

```
./netlabs plan     --lab <lab>   what would be done, without touching the world
./netlabs apply    --lab <lab>   do it, and prove that it serves
./netlabs destroy  --lab <lab>   take it down
```

Empezamos con tres; un verbo nuevo se añade cuando alguien demuestre que lo necesita. Ningún
verbo se copia por laboratorio y todos se lanzan desde la raíz del repositorio. **Netlabs no
es un servicio**: es el envoltorio que lanza Ansible sobre una declaración.

El **plano de gestión** —el servicio persistente— se aplica con el mismo verbo y la misma clase
de declaración, pero **no es un laboratorio**: `apply --site` lo converge, y `destroy` no lo
acepta. Lo persistente no se destruye desde la herramienta.

Las **comprobaciones del repositorio** no son un verbo: son la verificación que corre en CI
(§11). `apply` termina **demostrando servicio** —no sólo que los recursos existen— y
`destroy` desmonta lo que el laboratorio dejó en cada sitio donde lo dejó —el hipervisor, el
invitado de gestión y la vista— y **comprueba que no queda nada** —equipos, subredes y mapa,
por marca y por espacio de direcciones—: lo que se retiró se lee de vuelta.

*Evita:* scripts sueltos que hacen «casi lo mismo» y se separan con el tiempo; y la ambigüedad
de dos verbos que parecen mirar lo mismo.

### 2.5. Ninguna espera a ciegas

Nada de dormir un tiempo fijo «para dar tiempo». Toda espera es **una condición con un tope**:
se sondea y se sale en el instante en que se cumple; agotar el tope es un **fallo**, no un
verde.

*Evita:* el despliegue que tarda de más porque durmió, el que mira antes de tiempo y el proceso
que se queda parado sin decir por qué.

**La condición se escribe para que pueda fallar.** «El puesto tiene dirección» es una IPv4 en una
interfaz que no sea `lo`, no la palabra `inet` en cualquier parte de la respuesta: el bucle local
siempre la lleva y una comprobación así nunca falla —y una comprobación que no puede fallar no
comprueba nada—. Si el puesto arrancó antes de que su router sirviera DHCP y se quedó mudo, el
motor lo **reinicia una vez** (una reparación acotada, visible en el informe) y vuelve a sondear;
si aun así no hay dirección, el `apply` para con su nombre.

### 2.6. Nunca para en silencio, nunca sigue de largo

Un paso que no puede cumplirse **para y dice qué falta y cómo se arregla**. No hay «continuar
de todos modos», ni valores por defecto silenciosos, ni un verde que tape un aviso.

*Evita:* el despliegue que «termina bien» dejando medio laboratorio sin configurar.

### 2.7. Idempotencia

Dos `apply` seguidos: el segundo **no cambia nada**. Es una propiedad del diseño —derivar en
vez de recordar, comparar antes de escribir—, no un extra.

*Evita:* el motor que duplica recursos y no se puede ejecutar dos veces sin miedo.

### 2.8. Una sola vía para cada cosa

Al hipervisor se le habla **sólo** por su API REST, desde un fichero del motor. A un RouterOS,
**sólo** por su API REST —salvo su primer arranque, que va por el agente del hipervisor, es
decir, también por la API (§3.8)—. A un Linux, **sólo** por SSH. Al servicio que observa el sitio
(NetXMS), **sólo** por su API REST y **desde dentro de su invitado** —ahí aterriza el túnel del
motor—: por esa puerta registra el motor cada equipo de red con su credencial y le coloca el
mapa de la red (§3.4), y no toca su base
por ninguna otra (§3.4; `docs/decisiones/0003`, `0004` y `0005`). Un equipo se identifica en la
vista por su **nombre y su dirección de gestión**: dos laboratorios pueden tener a la vez un
`rta1`, y el nombre solo no basta para saber de cuál es el registro. La dirección se deriva del
vmid, así que cambia cuando al invitado se le
asigna **otro** vmid —rehacerlo conservando el vmid conserva la dirección—, y un nodo con el
nombre bueno y la dirección de otra máquina se retira y se vuelve a dar de alta —el API no deja
corregir la dirección—. Una vía nueva para lo mismo es un defecto, no una
comodidad.

*Evita:* llamadas a la API repartidas por todo el motor, imposibles de seguir y de auditar.

### 2.9. El informe de la ejecución es el de Ansible

No hay un registro propio. Lo que queda de una ejecución es **el informe que Ansible ya
produce** —tareas, `changed`, `failed`, tiempos— guardado como texto **fuera del
repositorio** y publicado como artefacto en CI.

Ese texto se escribe **al paso**, línea a línea, y la ruta se anuncia al empezar: quien
mira una ejecución con `tail -f` ve la tarea que corre ahora. No es un detalle de
fontanería — con el fichero escrito al cerrar, un `apply` que avanzaba con normalidad
parecía colgado durante veinte minutos, y el tiempo se fue en buscar un fallo que no
existía.

*Evita:* el diario por llamada en formato máquina que nadie lee, que ensucia el repositorio y
que hay que mantener sincronizado con el código; y el efecto contrario, no saber qué pasó.

**Lo que se calla, y cómo se levanta.** Las tareas que llevan una credencial en el cuerpo —las
escrituras a RouterOS, las órdenes al interior con clave— van con `no_log`, y en el informe sólo
dejan `(censored due to no_log)`. No se pierde información de qué se hace: `plan` ya enumera
operación por operación lo que se va a escribir. Lo que se calla es el campo que resuelve a una
clave, y se calla porque el informe se pega en un PR o se enseña en una captura más veces de las
que uno cree.

Quien necesite ver los cuerpos enteros puede poner `log_sin_censura: true` en el `secrets.yml`
del sitio —el fichero que no se versiona—. La opción levanta el `no_log` de todas las tareas que
usan este interruptor en esa ejecución, no sólo el de un aparato, y el lanzador sube la
verbosidad de Ansible para que el cuerpo de una tarea que salió bien también llegue al informe:
sin ella, quitar el `no_log` sólo enseñaría lo que falla. En un `destroy` el informe puede
llevar además las contraseñas de los equipos que quedan en otros laboratorios —se descubre el
sitio entero para saber qué sobra—, así que no se comparte como si sólo tuviera los datos del
laboratorio elegido. Es una decisión del sitio, no una variable de entorno que se cuela en un
`cron`, y se lee donde se leen las claves que va a imprimir.

### 2.10. La documentación se comprueba, no se promete

La página de cada laboratorio tiene dos regiones: una **generada** desde la declaración
(tablas de nodos, direcciones, etapas) y otra de **prosa** escrita a mano (por qué se hizo
así, qué se aprendió). La comprobación re-renderiza la región generada y **falla si difiere**
de lo que hay en el fichero.

La región generada lleva además un **plano**, también sacado de la declaración: la
**topología** (cada red como área translúcida con su nombre y su subred, y dentro quién cuelga
de ella —la dirección de la puerta no se repite en la cabecera del área: se lee junto al símbolo
del router, que es quien la tiene—), con un símbolo por equipo y una línea por cable, cada una
con el puerto de sus dos puntas. Un solo plano: hubo también un dibujo de cableado, hecho
por un segundo motor plano, que enseñaba los mismos equipos y los mismos puertos con otra
colocación —dos retratos del mismo dato que no coincidían y hacían dudar de los dos—. Lo dibuja
`tools/plano.py` y va **en los dos sitios**: dentro del `.md`, como SVG en texto —es código
generado, entra en el mismo diff que la declaración y se lee y se compara como cualquier otra
línea del documento—, y en su `<lab>-topologia.svg`, el mismo dibujo en un fichero que se abre y
se comparte por sí solo y que sirve de fondo al mapa de la vista (§3.4). Los dos salen del mismo
dibujo en la misma pasada, así que no pueden discrepar.
`./netlabs docs --check` vuelve a dibujarlo y compara el texto con el del fichero —y con el del
`.svg`—, así que un plano viejo es un fallo. Mermaid no
sirve para esto: no sabe dibujar los símbolos de una red (router, switch, cortafuegos, servidor)
y sus áreas no pueden tocarse, así que un router con pata en dos redes no se puede poner entre
ellas.

El plano se dibuja como un plano de red, no como un organigrama. **El eje lo marca el router**:
un equipo con pata en varias redes se sienta donde se tocan, **encima del cruce** —el borde de
cada área pasa por debajo de su símbolo, no a un lado—, con una red a cada lado y la salida a
Internet arriba; con una sola red, el router se sienta sobre el techo del área.

Las nubes no se apilan por ser nubes. **El tránsito del proveedor se dibuja como una banda
centrada por encima de la empresa**, que es por donde pasan las dos sedes; **cada salida a
Internet (`exit: true`) se dibuja como enlace rótulado desde el router de borde que la
alcanza** —el que tiene una pata en la salida y otra en su sede— hasta esa única nube, con su
bloque y su nombre («172.30.10.0 - 172.30.10.255 (/24)», «Salida de New York») escritos sobre
el enlace. Una nube por sede —tres nubes en el plano— se leería como tres internets y la
salida no se distingue del tránsito; en el enlace se ve que cada sede sale por su cuenta sin
multiplicar el exterior. El tránsito es del centro; la salida, de su sede
(`docs/decisiones/0022`). **La excepción es la salida del que ya está dentro de la nube**: un
equipo que pisa el tránsito y no tiene otra pata fuera de él —el router del proveedor cuando es
él quien traduce y sale— nace de la nube y no de la empresa, así que su enlace no se dibuja:
una línea de la nube a la nube no dice nada y su rótulo tapaba el cable de al lado
(`docs/decisiones/0045`). Sin tránsito declarado —una sede y su salida, sin proveedor— el enlace
sube igual hasta el borde del dibujo, y los rótulos de dos sedes hermanas cuyos routers comparten
techo se reparten en filas: a la misma altura se escribirían uno encima del otro. Una nube sin
equipos nuestros —el tránsito entre dos sedes, sin nada de proveedor dentro— se alcanza con una
pata desde cada router que se asoma, que es lo que dice que esas dos sedes se hablan.

**Lo que no cambia se escribe**: cada equipo lleva su dirección estática bajo el nombre —una por
pata si tiene varias, como un router con un pie en cada red— y el que sale por DHCP lo dice con
esa palabra. Cada área, en su cabecera, lleva su nombre, su subred y **el rango que sirve su
DHCP**. La red se escribe como el bloque que es —`10.20.55.0 - 10.20.55.255 (/24)`,
`10.20.0.0 - 10.20.255.255 (/16)`—: la primera y la última dirección se leen de un golpe y el
prefijo va al final, así dos áreas de tamaños distintos se comparan sin contar octetos. Una
dirección sola va sin `/32`, que no añade nada a quien ya la ve entera. La puerta no se repite en la cabecera: es la dirección del equipo que toca la red y va
escrita en él, que es su dueño. Un equipo de una sola red vive
dentro de la suya, y dentro de cada red la profundidad baja: lo que cuelga de la puerta queda
pegado a ella. **La clase la dice el símbolo**, plano y de línea, sin volumen ni perspectiva: el router
es el círculo con las cuatro flechas, el switch la caja con las flechas cruzadas y sus puertos, el
cortafuegos el muro de ladrillos, el servidor la torre de bahías, el puesto la pantalla con su peana
y el nodo de gestión la pantalla con la rueda dentada. El color de acento dice la familia, como en
los juegos de iconos de AWS: morado para lo que conmuta y enruta, rojo para lo que filtra, gris para
lo que atiende al usuario. Se dibujan aquí con vectores, hijo a hijo del mismo generador, y no se
copian de ningún pack de iconos: los de Cisco y los de AWS son suyos, sus licencias no permiten
redistribuirlos y este plano se versiona entero junto al laboratorio. No lleva clave de símbolos:
la forma y el nombre de cada equipo ya dicen lo que es, y una clave que repite lo que el dibujo
enseña sólo ocupa sitio. Un solo color para todas las redes —el color dice «esto es una red», no «esta red es distinta»—. Las líneas van **sin
flecha**: el plano dice quién toca a quién, y una punta sugeriría un tráfico que nadie declaró;
la salida a Internet se distingue por el trazo discontinuo, que no es un cable del laboratorio.
Un plano que no sale de la declaración no se dibuja: se pudre el primero que alguien cambie algo
a mano.

*Evita:* el documento que describe un sistema que ya no existe.

### 2.11. Las comprobaciones se ganan el sitio

Hay las comprobaciones que aportan valor real: que la declaración sea coherente, que los
espacios de direcciones no se pisen, que la documentación no se quede vieja, que sólo las
vías autorizadas hablen con el hipervisor, que el motor no lleve valores de ningún
laboratorio, que las referencias resuelvan, que los números de ADR no se repitan (ADR 0033).
Ninguna más por completitud ni heredada sin motivo. Cada una tiene que haberse visto **gritar** rompiendo a propósito lo que vigila.

*Evita:* la batería de comprobaciones que se mantiene por sí misma y ya nadie entiende.

### 2.12. Las decisiones se escriben cuando son caras de revertir

No hay un registro de decisiones por cambio. Se escribe una nota corta cuando la decisión
afecta a varias partes **y** sería cara de deshacer. Todo lo demás vive en el comentario del
fichero que lo implementa, que es donde se lee.

*Evita:* el archivo de decisiones que crece más rápido que el producto.

### 2.13. La declaración es explícita y el error es educativo

Lo declarado se aplica; lo que el motor no entiende es un **error con mensaje**, que dice qué
se admite y dónde está el límite. El vocabulario se diseña **por composición**: pocas
primitivas que se combinan, no una casilla por caso. Una clave desconocida nunca se ignora en
silencio.

*Evita:* por un lado, el laboratorio que cree haber configurado algo que el motor descartó;
por otro, el vocabulario que exige horas de estudio para escribir dos líneas.

### 2.14. La vía de configuración y la de observación son la misma

No hay una red de gestión para desplegar y otra para vigilar: hay **una**. Ansible configura
por ella y NetXMS observa por ella. Si no responde, el verbo para y dice qué pieza falta.

*Evita:* dos planos de gestión que mantener sincronizados y el intermediario que existe sólo
porque el observador no llegaba.

---

## 3. Los actores

### 3.1. El hipervisor (Proxmox)

Es el **mundo**: guarda los invitados, sus recursos, sus tarjetas, los bridges y los grupos de
recursos. Nadie le supone nada; **Ansible le pregunta** antes de actuar y le vuelve a preguntar
al terminar. Netlabs no habla con Proxmox: lo hace Ansible, a través de la vía de acceso del
motor.

**Por qué sólo por su API REST.** Es la vía que da **predictibilidad** (la misma petición
produce el mismo efecto), **observabilidad** (el informe de Ansible nombra cada recurso que
tocó) e **idempotencia** (se puede preguntar el estado antes de escribir). El acceso por SSH
abre una puerta por la que se pueden lanzar acciones que escapan a las tres: no aparecen en el
informe, no se comparan con el estado deseado y no son reproducibles. **El motor no entra por
SSH al hipervisor, jamás.** (§9 para el uso excepcional del SSH como herramienta de
diagnóstico durante el desarrollo.)

### 3.2. El motor (Ansible)

Convierte una declaración en realidad. Se lanza desde fuera del hipervisor y trabaja en cuatro
pasos: **leer el mundo, calcular la diferencia, aplicarla por etapas y demostrar que lo
declarado sirve**.

Ansible se usa como vehículo —tareas, hechos, condicionales, manejo de errores— porque es
inspeccionable: se lee lo que va a hacer y su informe es la evidencia de lo que hizo.

### 3.3. La red de gestión (OOB)

Una red que **no pertenece a ningún laboratorio** y por la que se llega a los **equipos de
red** de todos. Es infraestructura del sistema, no topología: **no se declara en el
laboratorio y el motor no la replantea en cada despliegue** — siempre es la misma red, con la
misma puerta, y por eso todos los laboratorios comparten plano de gestión.

- **Por qué una sola y compartida.** Es la expresión mínima de «existe un plano de gestión».
  Con una por laboratorio habría que enrutar entre ellas y mantener un punto de entrada por
  laboratorio.
- **Un solo espacio de direcciones, no uno por laboratorio.** La red de gestión es **un /16** y
  la dirección de cada equipo de red sale de su identificador (único en todo el hipervisor), así
  que **no hay reparto que llevar**: ni índice por laboratorio, ni una dirección de puerta por
  laboratorio, ni estado que se pueda desincronizar. Un trozo de red por laboratorio parece más
  ordenado, pero obliga a que la puerta tenga una dirección en cada trozo y a que alguien
  reparta los trozos: dos cosas que mantener para no ganar nada, porque el identificador ya
  garantiza que no se repita una dirección.
- **Por qué la dirección de gestión se deriva del identificador.** Todo lo derivado se calcula
  (§2.3): la dirección de gestión de un equipo de red es una **función de su identificador**,
  sin servidor que la reparta, sin caducidad y sin estado. Cuando el espacio se acaba, el
  motor lo dice en vez de inventar una dirección.
- **Por qué no DHCP en la OOB.** Un servidor más que mantener en el host y una dependencia del
  orden de arranque, a cambio de nada.
- **Qué NO está en la OOB.** Los nodos finales (servidores, puestos): no tienen pata de
  gestión. Se llega a ellos por el router de su red (§4).

### 3.4. NetXMS: el servicio persistente (observar, y el camino del motor)

NetXMS **no es un actor del laboratorio**: es un servicio **persistente**, en su propio pool,
que sobrevive a los `apply` y a los `destroy` de cualquier laboratorio.

Es **un solo invitado**, y cubre dos necesidades del sistema:

1. **Observación.** Su consola web es la vista única de todo lo desplegado, y su histórico
   sobrevive a que un laboratorio se destruya. Vigila por **SNMP e ICMP**, por la red de
   gestión y por las rutas hacia las redes de cada laboratorio (§4).
2. **El camino del motor.** Ansible se ejecuta fuera del hipervisor y las direcciones de
   gestión son privadas: necesita entrar en la red de gestión. Ese camino se abre **por este
   mismo servicio**, porque ya tiene que ver todas las redes. **No hay un invitado aparte para
   esto, ni un bastión por laboratorio**: es una función del servicio, no una pieza nueva.

**Cómo se abre ese camino.** El invitado de gestión abre un **túnel inverso** hacia el nodo de
control por el `443` (lo único que su cortafuegos deja entrar) y publica allí **tres** de sus
servicios, cada uno en su puerto local (`netlabs.yml` → `management.tunnel`): su SSH (`2210`),
que es el camino por el que Ansible llega a la red de gestión; su consola web (`8443`); y el
protocolo propio de la vista (`4701`), por el que conectan **tanto esa consola web como el
cliente de escritorio** —el `4701` lo pide que el Agent Explorer de la web está roto por un
defecto de NetXMS (ADR 0029), así que mientras siga roto la vista se mira de escritorio—. Los
tres puertos los abre el invitado de gestión —son del sitio—; ningún laboratorio añade uno suyo
(`docs/decisiones/0030-el-tunel-publica-tambien-el-4701.md`).

Si el camino no responde, `apply` **para** y dice qué falta; no lo rodea por otra vía.

**Coste aceptado y dicho claro:** es **punto único de fallo** del despliegue y tiene dos
papeles (observar y transportar). Se acepta porque la alternativa —un equipo de paso
dedicado— es un segundo servicio permanente que instalar, actualizar y explicar para hacer lo
mismo.

**Es el único servicio persistente.** Fuera de los laboratorios no hay nada más, y lo que
tenga que persistir **vive dentro de este mismo invitado**: si algún día hace falta un
servicio auxiliar (por ejemplo, algo que responda en la red donde arrancan los routers), es
un proceso más en esa máquina, no otro invitado ni otro pool.

**Por qué no una «antena» por laboratorio.** Una antena es un agente NetXMS en modo proxy:
alguien dentro del laboratorio que reenvía al servidor lo que el servidor no alcanza. Resuelve
un problema real —que el servidor no llegue— y con rutas hacia las redes del laboratorio ese
problema se resuelve sin instalar nada dentro: añadir la antena sería un agente más por
laboratorio que puede caerse, un salto que explicar y menos realismo.

**La terminal de la consola web.** NetXMS puede abrir una shell a un equipo desde el
navegador. Se usa para **todos los equipos del laboratorio**: los de red van por su **dirección
de gestión** (la OOB), y los puestos y servidores por la dirección estable de su interfaz, con
la cuenta `root` del invitado Linux. El motor abre esa puerta al crear el invitado —le deja
autorizada su clave pública para poder configurarlo— y, antes de registrarlo en la vista, le
pone una clave de root y un `sshd` que la acepte; la contraseña es `linux_clave` de
`secrets.yml`, una credencial del sitio, no del laboratorio. Así la consola de la vista abre su
terminal igual que la de un RouterOS, sin depender de la clave del motor. La contraseña viaja
por la entrada estándar y no queda escrita en ningún comando; el invitado guarda su huella, no
la contraseña, para que el segundo `apply` no vuelva a tocarlo. Esa shell es **para una
persona**, no para el motor: Ansible configura por su vía (§6) y no por la terminal de nadie.

**Qué nodos finales entran en la vista.** Un equipo de red entra por su pata de gestión. Un
servidor o un puesto no tiene pata de gestión: entra por la dirección de su interfaz, y sólo si
esa dirección es **estable**. Por eso un nodo final con dirección **estática** se registra y se
dibuja en el mapa, mientras que uno con `address: dhcp` y sin reserva no se inventa una
dirección que todavía no tiene. Para que un nodo DHCP aparezca hay dos caminos: darle una
dirección estática (deja de ejercer de cliente DHCP) o **reservarle una dirección por MAC** en el
router que sirve su red;
la reserva convierte el DHCP en una dirección estable y el nodo se registra igual que uno
estático. El laboratorio la declara con `reserve: <ip>` en el nodo final; el motor deriva la
MAC, crea la concesión fija en el servidor DHCP del router que sirve esa red y usa esa dirección
para registrarlo y dibujarlo. NetXMS no adivina la dirección leyendo la tabla de leases: un
lease puede cambiar y el nodo quedaría apuntando a una dirección que ya no es la suya. La
reserva es del router, no del invitado: si se retira la declaración, el motor retira la
concesión.

**Dos laboratorios con los mismos nombres.** NetXMS admite dos nodos llamados `rta1`; lo que
los distingue es su **dirección de gestión**, que sale del vmid y por tanto es única. El mapa
de cada laboratorio se construye sólo con los objetos cuya pareja nombre+dirección es la suya,
así que el mapa de uno no enseña equipos del otro. La terminal de la consola también va a la
dirección del nodo, no a su nombre: abrir `rta1` desde el mapa del laboratorio `d` conecta con
el `rta1` de `d`, no con el de `e`. Lo único que puede confundir es el árbol de objetos, donde
los dos nombres se ven iguales; ahí ayudan la dirección y el comentario de propiedad del nodo.

**Las subredes de la vista también son del laboratorio.** La subred no la crea el motor: la
crea la vista al aprender la dirección de un equipo (su topología IP). Por eso no nace con la
marca en un cuerpo de alta como un nodo; el `apply` la marca **en cuanto aparece**, y el
`destroy` la retira por esa marca y, para las que nacieron antes del marcado, por el **espacio
de direcciones** que el laboratorio declara —que es suyo por contrato—. Una subred dentro de
ese espacio que lleve la marca de otro laboratorio no se borra: se dice y el `destroy` se para.
La comprobación final cuenta equipos por marca, subredes por marca **o por espacio** y el mapa;
si sobrevive cualquiera, falla y dice cuál y con qué número (0014).

**El mapa a medida: lo que la vista enseña es el plano.** La vista sabe dibujar su propia
topología —descubre por direcciones y la reparte a su manera—, y ese dibujo **no se parece a
nada de lo que dibuja el plano**: ni las áreas, ni dónde cae cada router, ni qué redes quedan
a un lado y a otro. Así que el motor **le manda un mapa hecho a medida**, con el mismo dibujo
que la documentación:

- las **áreas** del plano, como cajas de grupo; su nombre y su bloque de direcciones van en **cajas
  de texto** colocadas **dentro de su propia área**, empezando por la esquina de arriba a la
  izquierda —como las cabeceras del plano— y, si un equipo o un cable la tapan, **bajando por el
  mismo borde izquierdo** antes de correr hacia el centro: nunca de un extremo al otro, que es lo
  que hacía parecer que cada cabecera se colocaba donde le daba la gana. Lo que no puede pasar es
  que **un equipo** quede encima del rótulo —tapa la letra y además miente, porque parece estar en
  la red que no es—; que lo cruce un cable fino se admite, porque una cabecera arrinconada al fondo
  del área no la lee nadie (ADR 0015);
- cada **equipo de red** del laboratorio donde el plano lo pone —el router en la frontera de
  las redes que une, el switch del núcleo en el centro—, dibujado con su **icono** —la imagen del
  propio objeto, que el motor le fija al registrarlo según el **tipo** de su rol y no deja que la
  vista adivine: un servidor y un puesto, los dos nodos genéricos, salen con dibujos distintos, y un
  router y un switch lo hacen de forma explícita (ADR 0025)— y con el hueco
  que de verdad ocupa su símbolo (el plano lo escribe en `data-ancho` y `data-alto`): con un hueco
  fijo de 100×100, el icono de un puesto se comía el bloque de direcciones de su área; sin etiqueta
  de nombre e IP al lado ni cartel de patas: con veintiséis equipos, una ficha por equipo tapa el
  dibujo y los cables que pasan por debajo;
- cada **cable** del laboratorio, entre los dos equipos que une, con la **boca de cada punta**
  (`e1`, `e2`) y sin repetir la interfaz —con cuatro puertos juntos, `e2 ether2` y `e3 ether3` se
  pisaban entre sí—: la interfaz **no se pierde**, viaja en el número de interfaz del enlace, que
  es lo que la vista necesita para atar la punta a su equipo. Los **ajustes** dicen cómo se dibuja:
  color propio y trazo fino, porque el gris ancho que pone
  la vista se pierde en el gris de las cajas. El **nombre del cable** —el del puente que lo tiende
  el despliegue— no se dibuja: la vista lo pone en el centro del enlace y tapa el cable. Viaja en
  la configuración del enlace, donde queda informado sin estorbar.

El dibujo **no se escribe a mano y lo que dice tampoco**: la geometría se lee del propio plano
(`plano.py` escribe la posición de cada cosa en atributos `data-*` del SVG) —así el mapa de la
vista y el plano de la documentación **no pueden discrepar**: son el mismo dibujo—, y los nombres,
puertos e interfaces salen del **YML** y viajan con esos mismos atributos. El mapa se
nombra como el laboratorio, y se escribe **sólo si no es ya el que el plano pide** —escribirlo de
más sería perder cualquier ajuste hecho a mano, porque el API lo reemplaza entero—. Y **un equipo
que el plano no declara pero que existe en la vista es un ajuste, no un resto**: si alguien lo da
de alta y lo coloca en el mapa, el motor no lo borra —lo dice, y el mapa deja de redibujarse
mientras esté ahí—. Lo que distingue un ajeno de un resto es que su objeto siga **vivo**: un icono
que apunta a un objeto que ya no existe sí se redibuja, porque ése lo dejó la propia vista al
retirar una ficha (ADR 0046).

Dos cosas se dicen en voz alta. Los **puestos de trabajo no salen en el mapa**: la quinta vía
registra equipos de red (§3.4), y un elemento del mapa sin equipo detrás lo rechaza la vista.
Y un equipo de red que la vista no conozca —porque lleva otras credenciales, o porque el
registro no llegó— tampoco se dibuja: sale en `pendientes`. Un mapa al que le falta un router
sin decirlo es un mapa que miente.

**Cada boca cableada, esperada arriba.** El color de un equipo también depende de algo que no
está en el mapa: el **estado esperado** de cada una de sus bocas. La vista lo aprende cuando
descubre la interfaz, y en un despliegue la descubre mientras el invitado de enfrente todavía
está arrancando —así que la boca entra como «esperada abajo» y, cuando el cable sube de verdad,
el cambio se cuenta como inesperado y el equipo se pinta en crítico sin nada roto—. El
laboratorio ya dice qué bocas llevan cable: son las puntas de sus enlaces. Por eso el motor se
lo dice a la vista —`expectedState` en «arriba» para las bocas que un cable usa, y ninguna otra—
y lo hace escribiendo sólo la diferencia (ADR 0057).

**Un solo mapa, el del laboratorio.** El motor no da de alta los mapas de capa 2 ni de
direcciones que dibuja el servidor con lo que sus equipos le cuentan: añaden ruido y no enseñan
el plano. El mapa que se mantiene es el que el motor coloca a medida, y es el único que hay que
mirar. Los mapas de comunicación interna y de OSPF tampoco se dan de alta: describen protocolos
que estos laboratorios no usan.

**El marcador se deja limpio.** El color de un equipo en el mapa sale de sus alarmas vivas, y
la vista **no resuelve sola** una alarma que saltó una vez —la MAC de un invitado que cambió al
volver a crearlo se queda viva para siempre, y con ella el equipo en amarillo aunque el mal ya
no esté—. Por eso, al final del `apply` —después del registro y del mapa, que son quienes dan
de alta y dibujan—, el motor lee el registro de alarmas y **da por resueltas las de los equipos
de este laboratorio**: sólo las vivas y de aviso para arriba, y sólo si su `source` es uno de
los equipos que este laboratorio registró. Las de otro laboratorio no se tocan, y el ruido que
la vista apunta sola (un paquete instalado) tampoco. No se arregla ninguna causa: si el mal
sigue, la vista **vuelve a levantar** su alarma en la siguiente vuelta —resolver no es esconder,
es dejar de repetir lo que ya pasó—, y el informe dice cuántas se dieron por resueltas. Un
`apply` sin nada que resolver sigue dando `changed=0`. Queda una alarma que el motor no puede
quitar: la de la **máscara**, que sale de la topología IP de la vista —una subred que aprendió
cuando las patas del tránsito eran `/30`— y que su API no expone; sólo se retira desde su
consola (0013).

### 3.5. Pools: el plano de gestión y los laboratorios no se mezclan

- **Pool de gestión (persistente):** el servicio de observación y camino. Ningún laboratorio
  lo crea, lo modifica ni lo destruye.
- **Pool del laboratorio (efímero):** todo lo del laboratorio. `destroy --lab X` actúa **sólo**
  sobre este pool y sobre lo que el motor creó y marcó como suyo; nada más.
- La separación no es un acuerdo de caballeros: es la **frontera de propiedad** (§2.3) leída
  del hipervisor. Si algo no está en el pool del laboratorio ni lleva su marca, no se toca.

**El servicio persistente se configura como cualquier invitado**: es una máquina del hipervisor
y Ansible entra en ella como en cualquier Linux (§6). Su declaración vive en su propio fichero y
su propio pool —no es un laboratorio, y ningún laboratorio la escribe—. Lo que sí cambia con
cada laboratorio son las **rutas** que necesita para ver sus redes: se derivan de lo declarado y
se ponen al aplicar el laboratorio.
- Un laboratorio nuevo **no crea ni toca** el servicio persistente: sólo añade sus equipos, sus
  puentes y sus rutas, y lo retira todo al destruirse.
- **Los puentes se van con el laboratorio**, igual que sus invitados: se crean con la marca de
  propiedad, y `destroy` se lleva los que llevan la marca y ya no usa nadie de fuera. Nada se
  acumula entre despliegues.
- **Un puente no es una red: es un cable.** El hipervisor no hace de conmutador. Lo que aquí se
  llama puente es el cable tonto que une dos puertos, y se explica en §3.9.

### 3.6. La consola serie: puerta de emergencia

**Ya no es el camino de arranque**: eso lo hace el agente (§3.8). Se conserva como **puerta de
emergencia** para un router que no responde al agente, y se usa **la consola serie de la
máquina** (`serial0`), no la gráfica: la serie es texto, se puede leer entera, se puede buscar
una marca en ella y no depende de que alguien mire una pantalla en el momento justo.

Se abre **a mano y sólo cuando algo ha fallado**; sigue siendo **sólo para RouterOS** y no sirve
para configurar nada: lo que se configure, se configura por la vía del equipo. Y si una
emergencia enseña algo, su fruto es una comprobación nueva o un mensaje mejor del motor (§9), no
un procedimiento paralelo.

### 3.7. El Guest Agent del hipervisor no es un agente de monitorización

Son dos cosas distintas y conviene no confundirlas:

- **Guest Agent del hipervisor (QEMU).** Toda VM nace con él habilitado, y el token del motor
  lleva **lectura** para observar y **ejecución**, acotada, para el arranque de un router
  (§3.8). Sirve para **leer** el estado del invitado sin entrar en él: si está arrancado, qué
  interfaces tiene y qué direcciones tiene puestas. Y sirve para **una cosa más**: ejecutar el
  script de arranque de un router. Nada más: no es una vía para configurar lo que ya está en
  marcha.
- **Agente de monitorización (NetXMS).** Un programa dentro del invitado que reporta métricas
  al servidor. **No se instala en esta fase** (§12).

Tres vías, tres papeles, y no son intercambiables: la **API** crea, el **Guest Agent** lee y
ejecuta el script de arranque (§3.8), y a partir de ahí la **vía del equipo** (REST de RouterOS,
SSH de Linux) configura.


### 3.8. Cómo arranca un router que aún no tiene dirección (medido, no supuesto)

Un router recién creado no tiene dirección. Se probó con **seis CHR 7.25.1 de fábrica**,
cada uno con disco nuevo importado de la imagen, y esto es lo que se midió.

**Lo que trae de fábrica.** Un **cliente de direcciones en su primera interfaz**
(`dhcp-client` sobre `ether1`), y nada más: sin dirección, sin rutas, sin scripts. Con un
servidor delante, toma dirección **a los siete segundos** del arranque.

**El servicio de metadatos no se usa aquí.** Se levantó el escenario completo: servidor de
direcciones en el segmento, `169.254.169.254/32` puesto en la interfaz del hipervisor y un
HTTP en el puerto 80 sirviendo `/latest/user-data`. En todos los arranques de fábrica:
**cero paquetes** hacia esa dirección —ni ARP ni HTTP—, y en los dos últimos la dirección se
tomó a los siete segundos, o sea **dentro de la ventana del primer arranque**. Tampoco lo
intentó después, con dirección y ruta ya puestas. Conclusión: lo que lo dispara es **detectar
una nube**, no estar recién creado; en este hipervisor no ocurre nunca. **Descartado con
evidencia.**

**Qué es esa dirección y por qué aquí no aparece (documentado).** `169.254.169.254` es el
servicio de metadatos de las nubes —el de Amazon EC2—: el invitado pregunta ahí su nombre y su
clave pública al arrancar. MikroTik lo explicó en su foro: la consulta **se repite sólo mientras
no haya ruta** hacia esa dirección y **se detiene al primer fallo**; y **desde 6.42 el CHR
detecta si está dentro de EC2 y, si no lo está, no hace la comprobación**. En 2015 fue un fallo
que inundó registros de routers (los caminos pedidos eran `/latest/meta-data/public-keys/0/openssh-key`
y `/latest/meta-data/hostname`); en 2018 un CHR sobre ESX hizo 250 000 intentos en doce horas
hasta que se le puso una ruta *blackhole*.

**Probado también con la firma de EC2 puesta a mano.** Se arrancó un CHR de fábrica con el
firmware de la máquina declarando `Amazon EC2` como fabricante y producto, con dirección tomada
a los siete segundos y el servicio respondiendo en esa dirección: **cero conexiones y ninguna
línea en el registro del router**. Qué comprueba exactamente para «saber» que está en una nube
no está publicado —se lo preguntaron a MikroTik en ese mismo hilo y no hubo respuesta—, así que
no se persigue: **en este hipervisor la vía de metadatos está cerrada**.

**Trampa del entorno, medida y cara de encontrar:** en el puente, el *offload* de checksum de
la tarjeta virtual corrompe las respuestas del servidor de direcciones y el invitado las
descarta en silencio (en la captura se ve el checksum UDP malo). Hay que apagarlo en la
interfaz virtual del invitado (`ethtool -K tap<id> tx off`) o el router se queda buscando
dirección para siempre.

**Lo que sí funciona: el Guest Agent del propio RouterOS.** Tres pasos, todos por la API del
hipervisor:

1. `agent/network-get-interfaces` devuelve las interfaces con su MAC y sus direcciones.
   **Basta el permiso de lectura** (`VM.GuestAgent.Audit`).
2. `agent/file-write` deja un fichero de script dentro del invitado (`encode: 1`, contenido en
   claro). El hipervisor avisa de un `guest-file-close` con *timeout*: es **cosmético**, el
   fichero llega entero (probado con sesenta líneas).
3. `agent/exec` ejecuta ese script y devuelve **salida y código de retorno**. Probado con
   `:put "…"` (salida exacta, código 0) y con un alta real de dirección: el router la tomó y la
   lectura del agente la mostró.

**Decisión: el arranque va por el Guest Agent.** No hace falta consola, ni dirección, ni
servicio auxiliar, ni una interfaz de más. La **consola serie** queda como **puerta de
emergencia** (si el agente no responde), no como camino normal, y sigue siendo **sólo para
RouterOS**.

**Decisión adoptada, con su alcance escrito.** El motor arranca los routers por el Guest Agent,
y para eso el token lleva `VM.GuestAgent.Unrestricted`. Se acepta porque la ejecución va **por
la API**: aparece en el informe de la ejecución, es idempotente y no abre una puerta lateral
como SSH. Y se acota en tres reglas, para que no se convierta en una vía general de configurar
invitados:

- **Un solo fichero de arranque**, escrito para poder ejecutarse dos veces sin cambiar nada.
- **Sólo en el arranque de un router.** Lo que se configure después va por la vía del equipo
  (§6); el agente no es un atajo para saltársela.
- **Leer se hace con el permiso mínimo** (`VM.GuestAgent.Audit`), y el token está acotado al
  pool del laboratorio, de modo que no alcanza a nada de fuera de él.

### 3.9. El cableado: un puente es un cable, no un conmutador

**El hipervisor no conmuta nada.** Un puente de Proxmox es, en este diseño, un **cable tonto**:
une exactamente dos puertos y transporta lo que le metan. No tiene dirección, ni puerta, ni MAC,
ni DHCP, ni VLAN: si tuviera cualquiera de esas cosas, sería un conmutador, y el motor no crea
conmutadores.

**El nombre del cable lleva la letra del laboratorio y sus dos bocas.** Se nombra
`<letra>_<equipo><boca>_<equipo><boca>`, y cada equipo por su rol y cada boca por el
número que tiene en su panel:

```
c_rte1e1_swc1e1     laboratorio `c`: router de borde 1, boca ether1 -> switch de núcleo 1, boca 1
k_rte1s1_swc1s1     laboratorio `k`: la jaula SFP+ 1 del router -> la jaula SFP+ 1 del switch
```

**La letra es la del nombre del laboratorio** (`c_enrutar_y_conmutar`) y es lo que hace
que dos laboratorios con la misma topología en el mismo hipervisor no compartan un solo
nombre de puente. Cada punta mide seis caracteres, así que el nombre mide 15 y **cabe en
el tope de 15 caracteres de un nombre de interfaz en Linux** (`IFNAMSIZ` es 16, con el
nulo final). El nombre del cable dice qué une sin consultar la declaración: es la mitad
de la documentación.

**La boca se presenta por ese designador (ADR 0060).** El `comment` de cada interfaz —la columna
*Alias* de la vista— lleva `e3`, `s1`, `x2`, y la pata de gestión lleva además su marca, `e8
gestion`. Es el único sitio donde el número de panel se puede leer: la pestaña *Ports* de NetXMS
numera por el `ifIndex` SNMP —el 1 es `lo`, así que `ether1` sale como 2— y eso no se configura.
Sin alias, traducir `ether3` a `e3` era cosa de quien miraba.

**La boca es la del panel, no un ordinal nuestro.** El cobre va numerado 1..N en el
plástico, así que `ether3` es `e3`; las jaulas no llevan número impreso y se nombran como
las nombra RouterOS, así que `sfp-sfpplus1` es `s1` y `sfp28-2` es `x2`. La letra es la de
la familia en RouterOS —`e` de ether, `s` de sfp, `x` de sfp28—, no una abreviatura de
«puerto»: una jaula también es un puerto y no se llama `e`. Un cable a la
segunda boca *cableada* de un aparato ya no se llama `p2` porque sea la segunda con cable:
antes eso señalaba un puerto que en el aparato es otro (`p2` era `ether2`, caído, mientras
el cable estaba en `sfp-sfpplus1`). El número de dos cifras pierde su letra (`13`), que es
lo mismo que ya pasaba con las bocas de cobre a partir de la 10, y de ahí que **un equipo
no pueda tener más de 99 puertos cableados**. El límite se dice: al pedir el puerto 100 el
motor se para con un mensaje, en vez de dejar que la API de Proxmox acepte el nombre y el
puente falle después, al levantarlo. Un canal de una jaula QSFP+ necesita tres caracteres
(`q11`) y con dos roles de cuatro no cabe: el motor lo dice y no inventa una abreviatura.

**Ese designador es el que se lee.** El plano, el mapa y la tabla del laboratorio nombran la
boca `e3`, `s1`, `x2` —lo mismo que su cable y su puente, un solo nombre— y el nombre largo
(`ether3`, `sfp-sfpplus1`) se queda donde hay que hablarle al aparato: la API y los frentes de
RouterOS. Escrito entero, ocho bocas de cobre seguidas gastaban media columna del plano en
repetir «ether», y una jaula no cabía junto a sus hermanas.

**El comentario del puente dice de quién es.** Como el cable no puede llevar CIDR, su marca vive
en el comentario: `netlabs lab=<lab> space=<cidr> cable=<nombre>`. Es lo que permite a `destroy`
retirar sólo lo suyo y a otro laboratorio detectar que ese nombre ya está ocupado. Un puente con
el nombre de un cable de este laboratorio y sin su marca **no se toca**: es de otro.

**Funciones de conmutación: se declaran, no se improvisan.** Cuando un laboratorio necesita
conmutar (VLAN, agregación, varios puertos en un mismo dominio), se declara un nodo de tipo
`switch`: un **RouterOS** que hace ese papel. Sus puertos se conectan con cables a los demás
equipos, igual que cualquier otro. El hipervisor nunca conmuta; el que conmuta es un equipo del
laboratorio, y por tanto se puede leer, configurar y destruir como cualquier otro.

**El aparato dice las bocas.** Un equipo de red puede declarar con `model` el aparato real que
representa (`hEX`, `CRS310-8G+2S+IN`, …), y de ahí el motor deriva **sus bocas**: cuántas tiene, cómo
se llama cada una y de qué tipo es. Es opcional y sólo afina lo que ya dice `type`: un laboratorio sin
`model` se comporta exactamente como siempre. El catálogo es curado, fijo y cerrado
(`deployment_engine/tools/modelos.py`), con los nombres de puerto que RouterOS usa de verdad, y cubre
todo el rango —de 5 a 60 bocas— porque la gracia es **elegir el aparato del tamaño que cada equipo
necesita**, no poner el más grande. Con `model`, un cable no es una posición en una lista sino que
**dice a qué boca va**: `networks: {ether1: ny, sfp-sfpplus1: transito}`. Un cable a una boca que el
aparato no tiene —o que el equipo no declaró— es un error de validación, con su motivo.

La máquina emulada lleva el aparato **entero**, no sólo lo cableado: las bocas sin cable se cuelgan de
un puente ciego por equipo (`f_<equipo>libres`) y el motor las deja **apagadas** en RouterOS
(`disabled=yes`), que es lo que hace un administrador con los puertos que no usa: el aparato no
anuncia enlace en una boca que nadie va a usar, y un NMS deja de gritar por lo que nunca fue una
avería. Cuando el laboratorio declara el cable, el motor la vuelve a encender sola, porque el estado
sale del cableado. Y puede decir lo contrario para una boca concreta con `puertos: {ether5: up}`
—la boca de reserva encendida de un armario real—; apagar una boca **cableada** es un error de
validación, con su motivo, porque un cable a un puerto apagado no lleva tráfico. Con `bocas:
cableadas` sólo valen las bocas que se emulan: la que no tiene tarjeta en el invitado no tiene
estado que escribir, y pedirlo es un error con su motivo en vez de una reserva que nunca existirá.
Al nacer, RouterOS nombra las tarjetas `ether1..etherN` por orden de creación; el
motor mapea cada cable a su tarjeta y **renombra** cada una al nombre real de su boca por el
`default-name` de fábrica (la misma marca con la que se reconoce la pata de gestión, ADR 0049),
así que el nombre del plano, el del mapa y el del router son el mismo. El informe dice en voz alta cuántas bocas tiene el
aparato y cuántas van sin cable, para que un aparato más grande de lo que el laboratorio necesita no
se cuele en silencio.

**El aparato entero cabe hasta 32 bocas.** Un invitado admite un aparato de hasta
`EMULACION_MAX_BOCAS` bocas (32) emulado entero; por encima, el motor no lo cuela: se para al
validar y pide declarar `bocas: cableadas`, que emula **sólo las patas cableadas** (la salida
declarativa; el defecto sigue siendo el aparato fiel). El 32 no es un límite del hipervisor ni el
tope de la MAC derivada —que daría 256, con dos dígitos hexadecimales para la tarjeta—: es una
elección, y su porqué es que **el muro de verdad es el hipervisor**: cada boca es una tarjeta de red
y cada cable un puente, así que un laboratorio con varios aparatos de 48 bocas enteros se lo lleva
por delante. El dial está donde cubre entero el aparato arquetípico —un switch de 24 bocas de cobre
y 2 de fibra (26)— con holgura.

Ese coste se paga sobre todo en el **arranque**, y así se midió en un hipervisor desplegado: un
invitado de once tarjetas tardó ~96 s en levantar su `kvm` y el hipervisor dio la tarea `qmstart` por
fallida —«got timeout»— aunque la máquina acabó arrancando, y con el hipervisor ocupado a la vez por
otra convergencia hasta un invitado de seis tarjetas rebasó ese tiempo. Un invitado así **no** es más
grande en recursos (núcleos, memoria y disco son los de `resources`): lo que pesa es el número de
tarjetas. Si la tarea de arranque no cuaja, el motor no sigue a ciegas: planta el `apply`.

**Lo que esto NO es.** El aparato describe la FORMA de la máquina: sus bocas, sus nombres y sus tipos.
No se emula conmutación en hardware, ni descarga, ni PoE, ni semántica de fibra (un cable a una boca
`sfp+` es cobre del hipervisor), ni caudal; y los núcleos, la memoria y el disco del invitado NO son
los del aparato, sino los que el equipo declara en `resources`. Un equipo con `model` es un RouterOS
con las bocas y los nombres de su aparato, no un banco de pruebas del aparato (ADR 0034).

**El aparato no cambia el invitado.** El aparato elige la forma; los recursos siguen siendo los de
`resources` y el número de cables sigue siendo el declarado. Lo único que añade son tarjetas para las
bocas sin cable y, en un equipo, un puente ciego para colgarlas.

**Lo que esto implica.** Un puerto declarado sin cable es un error, no una red implícita; un
cable que une dos redes distintas es un error, porque eso es enrutar, y enrutar es un router.
Cambiar el cableado de un invitado que ya existe no se hace en caliente: se rehace **ese**
invitado —se retira y se vuelve a crear— y **ningún otro se toca**; el plan lo dice antes de
tocar nada. Los recursos no llegan a eso: los cores y la memoria se escriben en el config del
invitado con él parado un momento, y su disco, sus cables y lo que tenga dentro siguen donde
estaban. Se comparan contra lo **escrito** en el config, no contra lo que el invitado tiene en
marcha: a una máquina encendida se le puede cambiar la memoria en el config y seguir con la
vieja hasta reiniciar, y la lectura del clúster no vería la diferencia justo cuando existe.

Antes cualquier diferencia paraba el plan con un «hace falta destroy», y el `destroy` se lleva el
laboratorio entero: subir la memoria de ocho conmutadores costaba tirar otros dieciséis equipos
que estaban bien. Arreglar uno costaba arreglarlos todos, y eso no es converger: es demoler.

---

## 4. Dos clases de nodo, y cómo se llega a cada uno

Esta es la pieza que hay que entender bien, porque de ella salen casi todas las demás
decisiones.

### 4.1. Equipos de red (`type: router`, `type: switch`)

Son los que **hacen la red**: routers y conmutadores. **El conmutador es un RouterOS** que hace
funciones de conmutación, no un puente del hipervisor: se declara como cualquier otro equipo y se
conecta con cables (§3.9). Su **pata de gestión no es una tarjeta de más**: es la **última boca
de cobre del aparato** —la que en un armario se lleva con un cable al switch de gestión—, y su
dirección se deriva del identificador. El invitado tiene así exactamente las tarjetas de su panel,
y desaparece la tarjeta extra que el hipervisor podía colar en medio y correr la numeración
(ADR 0041, ADR 0042). Un aparato sin una boca de cobre de sobra no cabe: se dice y se cambia de
modelo.

Por ahí los alcanza **Ansible** (entrando por el servicio persistente, §3.4) y por ahí los
observa **NetXMS**.
Es su plano de gestión; su tráfico de datos no pasa por ahí.

**Un switch, dentro, es un puente.** El motor no le pone direcciones de laboratorio (no declara
`address`) y converge su interior a un único `/interface/bridge` llamado `netlabs-<red>` con una
sola entrada por cada pata de laboratorio; la pata de gestión queda **fuera** del puente, porque
si entrara el switch sería un cable entre la red de gestión y el laboratorio. El puente va sin STP
(`protocol-mode: none`): no hay bucles que romper en un cableado declarado, y un protocolo que no
se declara no se enciende. Todas sus patas tienen que ser de la **misma red** —un switch que une
dos redes está enrutando— y por eso el mismo tipo no admite la red repetida que un router sí
prohíbe.

### 4.2. Nodos finales (`type: server`, `type: workstation`)

Son los que **usan la red**: servidores y puestos, contenedores Linux. **No tienen red de
gestión, ni dirección derivada, ni pata extra.** Viven en una red del laboratorio, detrás de
su router.

**Cómo se llega a ellos: por el router.** Igual que en una red desplegada de verdad:

- **Ansible** les habla por **SSH** a su dirección del laboratorio, y el router sólo **enruta**:
  el equipo que ejecuta Ansible tiene una **ruta estática** hacia el espacio del laboratorio que
  apunta a la dirección de gestión del router. No se salta *por dentro* del router (nada de
  abrir sesión en el RouterOS para pasar de un lado a otro): el router hace lo que sabe hacer,
  enrutar. Esa ruta se pone con `apply` y se retira con `destroy`.
- **NetXMS** los alcanza por una **ruta hacia el espacio de direcciones del laboratorio**, con
  el router como siguiente salto. Esa ruta se **deriva**: espacio declarado por el laboratorio
  + dirección de gestión de su router. Se da de alta con `apply` y se retira con `destroy`; no
  la teclea nadie. Y **`apply --site` las repone todas de una vez** —las de todos los
  laboratorios que existen en el hipervisor—, porque viven en el invitado de gestión y un
  reinicio suyo se las lleva: sin eso, el sitio se queda ciego y los equipos se tiñen de rojo
  hasta que alguien se acuerda de aplicar cada laboratorio a mano.
- Se observan **por ICMP** (disponibilidad) y aparecen en la topología como lo que son: hojas del
  segmento que el router publica. Un laboratorio puede además pedir que se mire **por dentro** del
  nodo —CPU, memoria, disco y procesos— encendiendo el área `agente` de ese nodo (§7.5); sin ella el
  nodo se queda en «responde», que es el precio consciente de no instalar nada en él.

### 4.3. Lo que esto implica (y hay que asumir)

1. **El router tiene que dejar pasar ese tráfico.** Sin una regla que permita el cruce desde
   la red de gestión hacia sus redes, el laboratorio es un agujero negro: el motor no llega a
   los nodos finales y NetXMS los ve caídos. Esa regla es parte de lo que se configura en el
   router, y el motor la comprueba (si no está, `apply` falla diciéndolo).
2. **Si el router no responde, sus nodos son invisibles.** No se enmascara: el fallo se
   diagnostica en el router, que es donde está. Es una propiedad deseable —se parece a la
   realidad— y no un defecto que haya que sortear.
3. **Los espacios de direcciones de los laboratorios deben ser disjuntos**, o las rutas de
   NetXMS se pisan. Ya es regla de la declaración.
4. **Un nodo final no necesita entrada desde fuera del laboratorio**: lo que la vista le pregunta
   —ICMP, o su agente— lo pregunta desde la red de gestión, por la ruta derivada del punto
   anterior. El agente no abre una puerta hacia fuera: acepta como lectora a esa red y a nadie más
   (§7.5).
5. **Menos piezas por laboratorio**: una pata por equipo de red, ninguna por nodo final, y una
   ruta por red declarada — derivada, no escrita a mano.

### 4.4. El recorrido completo

```
  declaración YAML (estado deseado)
        │
        │  plan:  Ansible lee el mundo por la API y calcula la diferencia
        ▼
  Ansible ──API REST──► Proxmox: crea grupo, redes y nodos
        │                       (identidad derivada: id, nombre, MAC)
        │
        │  arranque: el agente escribe y ejecuta un script en el EQUIPO DE RED,
        │            que aún no tiene dirección (sin consola y sin IP)
        ▼
  el equipo de red recibe su dirección de gestión en la red OOB
        │
        ├──► Ansible configura por OOB: RouterOS por su REST
        │    y los nodos finales por SSH, con el router como salto
        │
        └──► NetXMS observa: equipos de red por OOB; nodos finales por rutas
             hacia las redes del laboratorio → consola web
```

Un laboratorio nuevo aparece en la consola de NetXMS **sin que nadie dé de alta nada por
laboratorio**: los equipos de red tienen dirección de gestión, las rutas se derivan de lo
declarado, y la topología se dibuja con lo que los propios equipos cuentan.

---

## 5. La declaración de un laboratorio

Siguiendo la convención más extendida en infraestructura declarativa —la de Compose y
Terraform, también la de los manifiestos de Kubernetes—: **primero se nombran las redes,
después los nodos, y los nodos se refieren a las redes por su nombre**. No hay referencias
posicionales ni números mágicos, y el orden de las patas es el orden en que se declaran.

```yaml
lab: <letra>_<título>                    # la letra es la cabeza de cada cable y el nombre
                                         # es también el de la carpeta, el fichero y el pool

address_spaces: [<cidr>, ...]            # los espacios que este laboratorio puede usar;
                                         # ningún otro se puede solapar con ellos

networks:                                # las redes con nombre del laboratorio
  - name: <nombre-de-red>
    address: <cidr>

por_defecto:                             # opcional: lo que comparten los equipos de una
  switch:                                # clase, dicho una vez. Manda lo que declare el
    model: CRS310-8G+2S+IN               # nodo; lo que aquí falte, lo pone el nodo
    configure: {users: ..., snmp: ...}
  workstation:
    configure: {agente: {enabled: true}}

nodes:
  - role: <equipo>                       # su nombre en todas partes: dos letras de tipo,
                                         # una de función y el ordinal (`swc2`)
    type: router | server | workstation | switch   # opcional: si no está, lo dicen las dos
                                         # primeras letras del nombre (`sw…` = switch)
    stage: <entero>                      # opcional: si no está, lo deriva el cableado —
                                         # un nodo final, una etapa después del equipo de
                                         # red que le da la dirección; los equipos de red,
                                         # en la 1. Lo declarado manda y sólo puede retrasar
    after: [<rol>, ...]                  # opcional: si no está, lo derivan los cables; el
                                         # orden fino entre equipos de red, donde el cable no
                                         # dice quién manda, se declara
    model: <aparato del catálogo>        # opcional (sólo router/switch): de qué aparato real
                                         # es la máquina — sus bocas, sus nombres y sus tipos
                                         # (`hEX`, `CRS310-8G+2S+IN`, …). NO cambia los
                                         # recursos del invitado ni emula su silicio
    bocas: completas | cableadas         # opcional (sólo con model): emular el aparato entero
                                         # —por defecto, con las bocas sin cable caídas— o
                                         # sólo las patas cableadas, para un aparato que no
                                         # cabe entero en un invitado
    puertos: {<boca>: up | down}         # opcional (sólo con model): el estado de una boca,
                                         # boca a boca; sin él se deriva del cable. Con
                                         # `bocas: cableadas` sólo valen las emuladas
    resources: {cores, memory, disk}
    image: <imagen, cuando aplica>
    networks: [<nombre-de-red>, ...]     # el orden numera las interfaces: net0, net1...
    networks: {<boca>: <nombre-de-red>}  # con `model`: cada cable dice a qué BOCA del aparato
                                         # va (`{ether1: ny, sfp-sfpplus1: transito}`); una
                                         # boca que el aparato no tiene es un error
    address: <cidr | dhcp>               # opcional en un equipo final: sin ella pide una
                                         # a su red (dhcp); el que la quiere fija, la dice
    reserve: <ip>                        # opcional: la dirección fija que le da el DHCP
                                         # (sólo con address: dhcp; el motor crea la
                                         # concesión por MAC en el router que sirve su red)
    configure:                           # opcional: si falta, el motor no entra
      <area>: { ... }

cables:                                  # cada cable, una línea, de izquierda a derecha
  - swc1:ether1 -> wsp1:1                # `equipo:boca -> equipo:boca`; se declara una vez
  - rte1:sfp-sfpplus1 -> swc1:sfp-sfpplus1   # y no en los dos equipos: sería dos verdades
  # ether8 de swc1 se queda sin cable: es su boca de gestión
```

Reglas:

1. **Nada derivado.** Ni identificadores, ni MAC, ni direcciones de gestión. El **nombre de un
   equipo sí se declara entero** —tipo, función y ordinal— y de él sale su `type`: si el nodo
   además lo declara y no cuentan lo mismo, se para antes de tocar nada. Lo mismo con lo que
   comparten los equipos de una clase: se dice una vez en `por_defecto`, no una vez por nodo.
2. **Los espacios de direcciones son exclusivos** entre laboratorios, y **no se confía en la
   palabra**: el plan lo comprueba contra lo que ya existe en el hipervisor (y contra el espacio
   de gestión), y falla antes de tocar nada si se pisan.
3. **El tipo de nodo manda:** lo que un tipo no puede hacer se rechaza antes de tocar nada,
   con el motivo. Un puesto no enruta; un router no es un puesto.
4. **El orden es explícito y en dos niveles.** La **etapa** ordena lo grueso —una etapa no
   empieza hasta que la anterior converge y sirve— y, dentro de una etapa, `after` ordena lo
   fino: un nodo espera a que los roles que cita estén sirviendo. Lo que no se declara no se
   adivina, y así se evita la carrera de direccionamiento por construcción y no por suerte.
5. **Lo declarado se aplica y lo ausente se respeta:** dentro de un área declarada, lo que
   sobra se quita; fuera de las áreas declaradas, el nodo se deja como está.

---

## 6. El interior de los nodos

Tres vías, cada una en un fichero del motor:

- **RouterOS, el primer arranque:** un único script, escrito y ejecutado por el **agente del
  hipervisor**, que le da su dirección de gestión y abre el servicio (§3.8). Es lo único que el
  agente hace, y no se vuelve a usar después.
- **RouterOS, a partir de ahí:** su API REST, autenticada, por la red de gestión.
- **Linux:** SSH, por la red de gestión hasta el router del laboratorio y desde ahí a la red del
  nodo, con la contraseña del fichero de secretos (§10).

Lo configurable se declara por **áreas**, nombradas con el vocabulario de la API del equipo
(`addresses`, `routes`, `nat`, `dhcp_server`, `services`, `users`, `snmp`, `dns`, `firewall`,
`logging`). Un área declarada se
converge entera; un área ausente se deja intacta. El **nombre del equipo no es un área**: sale del
rol declarado y el motor lo escribe en todas partes (el hostname del invitado, la identidad del
RouterOS), así que declararlo otra vez sería una segunda verdad esperando a contradecirse. Todas las
áreas y sus claves caben en **una tabla que se lee de una sentada**; si un laboratorio necesita algo
que no está, se añade la primitiva al motor **con su prueba**, no se abre una puerta genérica del
tipo «ejecuta esta orden» ni se permite un caso especial por laboratorio.

El área `snmp` enciende el servicio y mantiene una identidad de **sólo lectura, restringida a la
red de gestión**. El laboratorio dice `enabled` y **nada más**: con qué identidad se mira —SNMP v3
con autenticación y cifrado, o la comunidad v2c en claro— lo declara el **entorno**
(`observabilidad.snmp`, §7), porque mirar a un equipo no es cosa de un laboratorio y, si lo fuera,
dos equipos del mismo laboratorio podrían mirarse de dos maneras. Sin el área, el motor no toca el
servicio; es lo que permite a NetXMS leer nombre, interfaces, rutas y tabla ARP del router, y de ahí
lo que cuelga de sus redes (§3.4).

El área `dns` hace que el router de la sede **resuelva y reenvíe**: el laboratorio dice
`dns: {enabled: true}` y **nada más**. Con qué resolutor aguas arriba lo hace lo declara una vez el
**entorno** (`dns.servers`), porque una dirección que resuelva tiene que ser alcanzable por la pata
de salida de **esa** sede —una decisión del entorno, no del laboratorio—, igual que la identidad
SNMP (ADR 0024). El motor deriva lo que no se declara: el router atiende a los suyos
(`allow-remote-requests`) y su servidor DHCP **anuncia al propio router** como servidor DNS en la
opción de la red servida. Así los puestos —que toman su dirección por DHCP— quedan resueltos solos:
**nada se toca dentro del invitado**. Los servidores declaran dirección estática y no pasan por el
DHCP, así que este anuncio no les llega: su resolutor queda fuera de este cambio.

El área `logging` hace que el equipo **cuente lo que pasa y lo mande al sitio**: el laboratorio
dice `logging: {enabled: true}` y **nada más**. A dónde va —la dirección de gestión del invitado
del servicio, derivada de su vmid— y por qué puerto —`observabilidad.registro.puerto`, 514 si no
se declara— lo dice el **entorno**, y los temas son del motor: lo que puede hacer daño
(`critical`, `error`, `warning`) y lo que el cortafuegos decide (`firewall`), con una regla
por tema porque RouterOS sólo manda un mensaje a la regla cuyos temas están todos presentes
(`info` se queda fuera: es el tema de cada sesión del API y llenaría la vista de ruido). Lo
que es del motor —la acción `netlabsSyslog` y las reglas que la citan— se converge entero; al
declarar `logging: {enabled: false}` se retiran todas —omitir el área, o quitarla del YAML, la
deja intacta (§6)—, y una regla que va a la memoria del equipo o a una acción ajena no se toca
(ADR 0061).

El área `directories` declara una carpeta con el dueño y el modo que debe tener, y los
converge en cada pasada. No es un detalle de comodidad: `mkdir -p` crea con la umask de
quien lo ejecuta y `install -d` no cambia una carpeta que ya existe, así que un recurso
compartido abierto a invitados —`read only = no`— se quedaba sin poder escribir por los
permisos del sistema de ficheros y la declaración no podía arreglarlo. El modo se compara
como número octal (`775` y `0775` son el mismo) para que el segundo `apply` no reescriba
una carpeta que ya está bien.

El área que abre el laboratorio al plano de gestión (permitir el cruce desde la red de gestión
hacia sus redes) forma parte del router y la aplica el motor: sin ella, §4.3.

---

## 7. Observabilidad

- La consola web de NetXMS **es** la vista: estado de cada equipo, interfaces, topología,
  histórico y alertas.
- **Equipos de red:** alcanzables por su dirección de gestión; se vigilan por SNMP (el propio
  equipo expone su estado) y por ICMP.
- **Nodos finales:** alcanzables por las rutas derivadas hacia las redes del laboratorio; aparecen como
  hojas del segmento de su router y se vigilan por ICMP. Cuando el laboratorio lo declara
  (`agente: {enabled: true}`), el motor pone además el **agente de NetXMS** dentro del invitado y la
  vista le lee **CPU, memoria, disco y procesos** (§7.5): un nodo final deja de ser un «responde».
- Un laboratorio desplegado aparece **porque lo declarado basta** para saber a quién alcanzar.
- Al destruir un laboratorio **no queda nada suyo en la vista**: sus equipos registrados y su
  mapa se retiran con lo demás, por la marca que llevan (ADR 0014). Lo que es persistente es el
  **servicio** —su base, su configuración y el histórico de todo lo demás—, no el rastro de un
  laboratorio efímero: un `destroy` que dejara equipos en rojo y el mapa de una red apagada
  haría que «destruido» y «desplegado» se vieran igual en la consola.
- La vista se desmonta **antes** de tocar el hipervisor: si no se puede, el laboratorio queda
  entero en vez de quedar medio destruido.
- NetXMS no configura nodos: lo que se configure se configura por la vía normal de cada uno.

### 7.1. Qué se enciende y en qué orden

Por partes, de lo barato a lo profundo, y cada parte es su propio cambio (ADR 0019):

- **P0.** SNMP v3 en lugar de la comunidad en claro, los registros de los equipos recogidos por la
  vista, y el **poll de topología** —que este § daba por «sin ejecutar» y **ya está encendido**: no
  hay interruptor global que apagar, va por temporizador (`Topology.PollingInterval`, 1800 s) y el flag
  por equipo está en `false`. **Corre y sí descubre** la capa 2: lo que pasa es que la deja en la
  vecindad de cada interfaz y no en `physical_links`, que es una tabla manual —eso lo resolvió el P1
  (ADR 0026)—. La parte de SNMP está hecha: la
  identidad se declara **una vez, en el entorno** (`observabilidad.snmp`, `version: 3`), y el
  laboratorio sólo dice si se mira al equipo; el motor crea en cada RouterOS una entrada
  `/snmp/community` con `security: private` —autenticación y cifrado—, acota **todas** las
  identidades a la red de gestión y **apaga las comunidades v2c**, porque mientras una siga viva el
  equipo sigue contestando en claro y la migración sería decorativa. La rama v2c se conserva para un
  equipo que no sepa v3, y se elige con una palabra (`version: 2`), no por equipo. La **misma**
  identidad se le dice a la vista, traducida a su idioma —la instalación llama `AES-128` a lo que
  RouterOS llama `AES`, y a la comunidad de v2c la llama `authName`—, por el grupo SNMP del equipo
  (`/objects/{id}/snmp`): sin eso, retirar las comunidades en claro dejaría a la vista sin poder
  sondear y el cambio sería decorativo por el otro lado. Va en el alta y se corrige después con un
  `PATCH` de fusión, así que un `apply` repetido no escribe. Queda de esta parte la recogida de
  registros; el poll de topología ya está encendido y lo lee el P1. Lo que no cambia es dónde vive: la
  consola pública no está en el camino del motor, que habla con la vista por su API desde dentro de su
  invitado (`management.api`).
- **P1.** La topología L2 real por la **tabla del puente (FDB)**, no por LLDP: el LLDP de MikroTik no
  lo lee bien la vista. Con ella delante, se contrasta con el plano del motor (ADR 0004). **Está hecha**
  (ADR 0026): lo medido es que la vista **ya descubre** la capa 2 por la FDB —el `physical_links`
  vacío era la tabla equivocada, que es manual— y la deja en la **vecindad de cada interfaz**
  (`peerNodeId`/`peerDiscoveryProtocol`), así que el motor no enciende nada: **lee** esa vecindad y la
  contrasta con `lab["cables"]`, diciendo quién discrepa. El contraste lo declara el entorno
  (`observabilidad.topologia`); el laboratorio no dice nada nuevo (§7.4).
- **P2.** **Agente** en los nodos finales Linux —CPU, memoria, disco y procesos— (ADR 0027, §7.5).
  En RouterOS no existe: por eso su ficha pone «No» y ahí no hay nada que activar. El laboratorio
  enciende el área `agente` de su nodo; con qué se instala lo declara el entorno
  (`observabilidad.agente`), y quien lo detecta es el poll de configuración de la vista.
- El **descubrimiento automático de red** se queda apagado: el inventario lo declara el motor. No se
  pierde con ello la comprobación que importa —estado, interfaces, contadores y alcance salen de las
  polls de la vista, y un equipo que el motor cree sano sale **en rojo** si no contesta—, pero
  conviene no exagerar la independencia: el **mapa** —áreas, equipos y cables— lo dibuja el motor a
  partir de `lab["cables"]` (`mapa.contenido`), es decir, de la **declaración**, y el motor además da
  por resueltas las alarmas de sus propios equipos al converger (`netxms_alarmas_propias`): son
  canales que el motor también escribe. El contraste **independiente** del cableado es el P1
  —topología L2 real contra el plano, por la tabla del puente—, y **ya está** (ADR 0026). Declarar
  el inventario no es pintar el resultado (ADR 0020). Un rastreo abierto, además, no añade rigor:
  arrastra los equipos de los demás laboratorios que comparten el espacio de gestión. Lo que sí caza
  el descubrimiento —lo que existe y no está declarado— lo dice `./netlabs barrido <lab>`, el
  **barrido acotado** del plano de gestión compartido (§3.3), **a demanda** y sin escribir nada:
  recorre sólo las direcciones que salen de un vmid del rango declarado en `netlabs.yml`
  (`vmids.min..vmids.max`; hoy son 9 900, no las 65 536 del /16), las sondea con `ping -c1 -W1` en
  tandas de 1 000 y 32 en paralelo, con tope global de 600 s —cada tanda se acota además con el
  tiempo que le queda al global— y contrasta con el plan del
  laboratorio y con lo que la vista sabe de cada dirección. Da **cuatro cuentas separadas** —lo que
  contesta y no está declarado, los nombres repetidos, lo que existe sin la marca del motor y lo
  declarado que no responde— y sale con código 1 en cuanto una no da cero. El invitado de gestión
  —el que nombra `netlabs.yml`, no una dirección escrita en el motor— se excluye de (a) y (c)
  también cuando se barre un laboratorio normal, y lo que quedó fuera del rango de vmids o sin
  sondear se dice aparte: no se cuenta como «no responde» lo que no se miró. Si el tope se agota,
  dice cuántas direcciones quedaron sin sondear y tampoco da verde. **No borra ni da de alta**: nombra lo
  que sobra y decide una persona. No ve los nodos finales —no tienen pata de gestión, su dirección
  no está en la OOB—, y eso se dice en el ADR 0048 en vez de fingir que el plano entero está
  mirado.
- Las capacidades de un equipo las detecta el **poll de configuración**: tras cambiar RouterOS hay que
  forzarlo para que la ficha deje de mentir.
- OSPF, VRRP, BFD y 802.1x son **laboratorios**, no monitorización: se modelan para poder romperlos.

### 7.2. Los registros de los equipos: los escucha la vista, y lo enciende el entorno

La vista nace con la escucha de registros apagada, y encenderla tiene dos partes incómodas: la
variable vive **en la base del servicio** —no en su fichero de arranque— y el servicio **sólo la lee
al arrancar**. De ahí que la decisión (ADR 0021) no sea «escribir una variable» sino dos cosas:

- **Es del entorno, no del laboratorio.** Se declara en `observabilidad.registro` (`recoger`,
  `puerto`), junto a la identidad con la que se sondea y por el mismo motivo: un equipo no elige
  quién le escucha. La validación **rechaza** que un laboratorio lo declare.
- **Se escribe sólo la diferencia, y por la vía del API.** Una lectura de todas las variables
  (`GET /server-config`) y, por cada una que difiera, su `PUT /server-config/{nombre}`. Un `apply`
  repetido no escribe nada.
- **El reinicio lo dice la variable, no el motor.** Cada variable trae en la lectura si su cambio
  exige reiniciar (`needServerRestart`); el motor no mantiene su propia lista de nombres que
  reinician —se quedaría vieja—. Sólo reinicia si escribió algo que lo pide, y **si no pudo leer la
  variable asume que sí**: ante la duda, que el cambio surta efecto, porque creer encendido lo que
  está apagado engaña. Después espera a que el servicio vuelva a atender antes de darlo por bueno,
  que un reinicio que no levanta dejaría el despliegue en verde y la vista muerta.
- **El valor escrito no es la escucha en pie, y se mide.** La lectura no trae ningún campo que diga
  «esto está escrito y todavía no en vigor», así que una pasada que escriba y se corte antes de
  reiniciar deja el valor correcto y la escucha apagada, y la pasada siguiente —al ver el valor
  correcto— no reiniciaría **jamás**. Se llegó ahí, y por eso el motor no se fía del valor: mira el
  puerto (`ss -lun`) y, si el entorno pidió escuchar y no hay nadie escuchando, falta el reinicio
  aunque no hubiera nada que escribir. Lo que no se puede medir no se suple reiniciando a ciegas:
  reiniciar el servicio en cada pasada sería peor que el problema.
- **La otra mitad ya está, y es del laboratorio:** que los equipos **manden** sus registros a la
  vista. El equipo declara `configure.logging: {enabled: true}`, y a dónde va, por qué puerto y
  con qué temas lo deriva el motor (ADR 0061): el destino es la dirección de gestión del invitado
  del servicio, y el puerto y la escucha son del entorno. Ese puerto es **uno solo para las dos
  mitades** —el declarado, o el de fábrica si no se declara—: medir la escucha en el que la vista
  tuviera guardado mientras los equipos mandan al de fábrica dejaba un `apply` en verde y la vista
  vacía. No hay ninguna dirección que un
  laboratorio escriba. Lo que el motor **no** puede demostrar solo es que un mensaje llegue y se
  guarde —para eso hace falta que algo ocurra—, y por eso se mide sobre un laboratorio desplegado
  (`n_registros_a_la_vista`): se provoca un rechazo del cortafuegos y se lee la línea en la vista.
- **Y la línea se eleva a alarma, por dos piezas que deja el sitio** (ADR 0062, revisado por 0064). Un parser que
  convierte `firewall,info …` en un evento y una regla de la política de proceso de eventos
  que lo eleva a una alarma informativa **por equipo** (`NETLABS_FW_%i`) —informativa porque una
  alarma activa pinta su nodo con su severidad, y un rechazo suelto no es un aparato roto—. Las
  dos, y el canal y la acción del aviso, se escriben **por el API del servicio**
  (`/v1/log-parsers/syslog`, `/v1/event-processing-policy/chains/0`, `/v1/server-actions`,
  `/v1/notification-channels`), leyendo antes y escribiendo sólo la diferencia: una vez, sin
  parar el servidor. El motor las deja al aplicar el sitio: son del sitio y sobreviven a los
  laboratorios.
- **La consola piensa con el mismo modelo que el motor** (ADR 0062). `netxmsd.conf` declara un
  proveedor compatible con OpenAI sobre OpenRouter y el modelo del motor; la clave llega de
  `secrets.yml` por `content_secret`, una capacidad nueva: un fichero declarado cuyo contenido
  lleva una credencial y que se escribe por la entrada estándar, nunca por la línea de órdenes.

### 7.3. El aspecto de la consola no lo pone el sitio

El tema (claro/oscuro) de la consola **no es una palanca del servidor y el motor no lo declara**
(ADR 0023). Lo elige cada navegador en una preferencia local del cliente (`CurrentTheme` en su
`PreferenceStore`), y en la consola web esa preferencia vive en el directorio de estado del
contenedor, atada a una cookie del navegador. La configuración del servicio —`GET /server-config`,
las mismas variables que el motor sí escribe (ADR 0021)— **no expone ningún tema**: medido en la
instalación, 438 variables y ninguna que gobierne el aspecto de la consola (`Server.Color` es el
distintivo del servidor, y `Objects.NetworkMaps.DefaultBackgroundColor`, el fondo de un mapa). Y en
la consola web desplegada el oscuro no se aplica por un **fallo conocido** de NetXMS (NX-2569), no
por una mala configuración: quien quiera oscuro usa la consola de escritorio o la consola web nueva
(Vue). Antes de declarar una palanca nueva en el entorno, se comprueba que el servidor la expone.

### 7.4. La topología de capa 2 la dice la tabla del puente, y el motor la lee y la contrasta

La fase P1 (ADR 0019) se ejecuta según el ADR 0026, y lo que se midió en el laboratorio desplegado
cambia el punto de partida:

- **`physical_links` está vacía porque no es la tabla del descubrimiento: es manual.** El poll de
  topología de la vista **corre y sí ve**; deja lo que ve en la **vecindad de cada interfaz**
  (`peerNodeId`/`peerInterfaceId`/`peerDiscoveryProtocol`, con `FDB` como origen), no en
  `physical_links`. Así que el P1 no enciende nada —no existe el interruptor que lo apagaría, y va por
  temporizador a 1800 s—: **lee esa vecindad del sitio correcto**.
- **El contraste se declara en el entorno, no en el laboratorio.** `netlabs.yml` gana
  `observabilidad.topologia: {contrastar: true}`, junto a `snmp` y `registro` y por el mismo motivo:
  mirar no es cosa de un laboratorio. El laboratorio no declara nada nuevo: su mínimo sigue siendo
  `snmp: {enabled: true}` en el equipo, que es lo que hace que la vista lo sondee y, con ello, lea su
  FDB. `contrastar: false` lo apaga y no se gasta ni una llamada al API.
- **El contraste dice quién discrepa, y no actúa.** Compara la vecindad que la vista ve con los
  cables de `lab["cables"]` —cada cable declarado cuenta por separado, y lo que la vista ve se cuenta
  por el par de interfaces de cada enlace, para no confundir en uno dos cables paralelos entre los
  mismos equipos—. La vista **no inventa enlaces** —los aprende del puente—, así que un enlace que ve
  y el plano no declara es **del plano** la falta; y un
  cable que el plano declara y la vista no ve sólo la delata **a la vista** cuando sus **dos puntas
  son equipos que el motor sondea** —cruzan tramas siempre, dejan rastro en el puente—. Si una punta
  es un **nodo final**, el puente sólo lo ve cuando habla, y entonces **no se concluye** en vez de
  culpar a quien no consta. No se escribe nada: es una lectura, y una segunda pasada no toca la vista.
- **La vista puede perder enlaces, y se dice.** Medido: de los 25 cables que declara el plano del
  laboratorio de cuatro departamentos, la vista descubre 23. En los dos que no enlaza —`swc3↔rtp1` y
  `swa2↔wsp4`— la MAC del otro extremo **sí está** en la tabla del puente del switch (`nxsnmpwalk`
  contra el equipo), o sea que **los cables existen** y lo que falla es la correlación de la vista, no
  el plano. El motivo exacto no se ha fijado y no se inventa una palanca por él: es una limitación
  medida de la vista, y el contraste la nombra —a la vista, o «sin concluir»— en vez de taparla.

### 7.5. El agente de la vista en los nodos finales Linux

Un nodo final no habla SNMP —con SNMP la vista le sacaría las interfaces, no la salud—, así que su
CPU, su memoria, su disco y sus procesos se leen con el **agente nativo** de NetXMS, que corre dentro
del invitado. Ese agente lo pone el motor desde la declaración; no se instala a mano en ninguna
máquina (ADR 0027).

- **Lo enciende el laboratorio, lo instala el sitio.** El nodo declara `configure: {agente: {enabled:
  true}}`, igual que un RouterOS declara `snmp`; **con qué** se instala —el paquete y el repositorio
  del agente— vive en el entorno (`observabilidad.agente`), porque mirar no es cosa de un
  laboratorio: un nodo no elige cómo se le mira. La validación rechaza un laboratorio que declare el
  paquete, el área `agente` en un equipo de red (donde no hay agente que poner) y el área en el
  invitado de gestión (que ya es la vista y ya lleva el suyo).
- **Se expande a las áreas que el motor ya converge.** El plan convierte ese `agente: {enabled}` en
  el vocabulario de siempre —un repositorio, un paquete, un fichero de configuración y un servicio—,
  y el interior del invitado se converge con las mismas tareas que cualquier Linux: el agente no
  estrena una vía de escritura, y el segundo `apply` no escribe.
- **El agente lee un solo fichero, y el motor escribe el que declara.** El paquete de la imagen no
  trae el agente (por eso se añade su repositorio) y el agente lee **sólo** `/etc/nxagentd.conf`
  (medido: no hay directorio de fragmentos). El motor lo escribe con `[CORE] MasterServers=<espacio de
  gestión>`: la red de gestión queda como **maestra** del agente, que es el único escalón que deja
  **leer su configuración** —lo que hace el explorador de agentes de la consola web—, porque el agente
  no ofrece una lista de «sólo lectura que incluya la configuración» (medido; ADR 0035).
- **No se fuerza el sondeo: se espera con tope, y agotarlo es un fallo.** El API de esta versión no
  tiene sondeo forzado (`POST /objects/{id}/poll/{tipo}` responde 404: medido, ADR 0019), así que el
  motor no pide una pasada: mira la ficha del nodo hasta que el **poll de configuración** de la
  vista —cuya cadencia **se lee** de la propia vista, `Objects.ConfigurationPollingInterval`; medido,
  una hora, ADR 0028— diga que hay agente (`capabilities.isNativeAgent`). El tope de la espera sale de
  ese intervalo leído más un colchón, no de una cifra supuesta. Se sale en el instante en que
  lo dice y, si el tope se agota, la tarea **falla y lo dice** con el equipo y el tiempo esperado
  delante: no se tapa con `failed_when: false`. Un laboratorio que no se puede mirar por dentro no
  está desplegado.
- **Un nodo que la vista ya ve no produce ninguna llamada.** La comprobación es la ficha, así que la
  segunda pasada no escribe: la idempotencia se mantiene también aquí.
- **La ficha no basta: la huella del agente se fija a la del certificado que tiene el invitado.**
  `isNativeAgent` se queda encendida para siempre, así que un invitado rehecho —agente con
  certificado nuevo— pasaba por bueno y el equipo se quedaba ciego y en MAJOR sin que el `apply`
  dijera nada. Cuando la vista da el equipo por malo, el motor lee **dentro del invitado**, por la
  puerta de siempre, la huella del certificado de su agente, y la fija en la vista: la vista acepta
  el certificado en el contacto siguiente. No se borra la fijación —un fallo de huella lo produce
  igual un certificado interceptado que un invitado rehecho, y borrarla dejaría que la vista
  aceptara al primero que se presentara en la dirección del equipo—; si la fijada ya es la del
  invitado, el que falla es otro y no se toca. El ayudante del invitado de gestión decide además
  cuándo hay algo que hacer, mirando el registro de eventos: sólo si el fallo de huella es
  posterior a la última comunicación buena, para no tocar la fijación de un equipo cuyo agente
  simplemente está parado (ADR 0037).
- **Apagarlo también es declararlo, y el área exige una dirección.** `agente: {enabled: false}` no es
  lo mismo que no declarar el área: la ausente dice «este nodo no se mira por dentro» y no pide nada;
  la apagada dice «deja de mirarlo», y eso es una diferencia que hay que escribir —el servicio del
  agente, de baja— o el nodo que lo tenía encendido se queda con el servicio activo y la vista
  siguiéndole las métricas. Como el interior del invitado se converge por SSH, el área —encendida o
  apagada— necesita una dirección estable: la validación rechaza un nodo que pida la dirección por
  DHCP sin reserva, en vez de dejar que la puerta del interior se abra contra un nulo **después** de
  haber creado el invitado. Y no admite una segunda verdad: si el nodo declara a mano el mismo
  repositorio, el mismo paquete, el mismo fichero de configuración o el mismo servicio, se rechaza
  —dos entradas para el mismo ajuste se deshacen la una a la otra en cada pasada, porque `linux_ops`
  las compara las dos contra la misma lectura del invitado—.

---

## 8. El informe de una ejecución

No hay registro propio, ni ficheros por llamada, ni nada que ensucie el repositorio. Lo que
queda de una ejecución es **el informe que Ansible produce**: qué tareas corrieron, qué
cambió, qué falló, cuánto tardó.

- Se guarda como **texto, fuera del repositorio**, y en CI se publica como artefacto del
  trabajo. El repositorio guarda declaración, documentación y código; nada más.
- Se puede subir el detalle con la verbosidad de Ansible cuando hace falta depurar; no se
  guarda por defecto.
- **Lo que se pierde** con esta decisión: la traza por llamada a la API. **Por qué es
  aceptable**: el informe ya nombra la tarea y el recurso, y para el detalle fino están la
  verbosidad de Ansible y el registro de tareas del propio hipervisor. Un diario por llamada se
  pagó con mantenimiento y no se leyó nunca.
- **Las credenciales no aparecen** en el informe mientras `log_sin_censura` esté desactivado:
  las tareas que las tocan se marcan para que su salida no se imprima.

---

## 9. Depuración por SSH: uso excepcional y declarado

El motor nunca usa SSH contra el hipervisor (§3.1). Pero **durante el desarrollo** hace falta
ver las cosas por dentro: por qué un router no respondió, qué le pasó a una interfaz, qué dice
el registro de un sistema. Para eso existe una vía de depuración por SSH, **temporal y
excepcional**, a cualquier máquina: el hipervisor, una VM, un RouterOS o un contenedor.

1. **Sólo para diagnosticar.** Nunca para cambiar el mundo: si algo se puede saber por la API
   o por la vía normal del equipo, se sabe por ahí.
2. **Sólo cuando la vía normal no alcanza**, y se anota qué se intentó antes y por qué no
   bastó.
3. **Su fruto es una mejora del harness.** Lo averiguado por SSH se convierte en una
   comprobación nueva, un mensaje de error mejor o una primitiva del motor. Una sesión de
   depuración que no deja nada es una sesión perdida.
4. **No deja código.** Ningún fichero del motor, ninguna tarea y ningún verbo abre una conexión
   SSH que no sea la vía declarada hacia un Linux. La depuración se hace a mano, fuera del
   motor.
5. **Se dice cuando se usa:** en el informe de lo hecho, qué se miró por SSH y qué se aprendió.

---

## 10. Credenciales y autenticación

Fase experimental: **la simplicidad manda**.

- Todo en **un fichero `secrets.yml` en texto plano**, ignorado por git. Sin vault, sin
  cifrado, sin gestor de secretos y sin certificados.
- **Sin contraseña cuando no es obligatoria**: si un equipo o una API admiten acceso sin
  autenticar, se usa así.
- Cuando la autenticación es obligatoria, **usuario y contraseña** bastan; nada de certificados
  ni de rotación.
- Las credenciales **no se imprimen** en la salida de Ansible.
- **El token del hipervisor lleva permisos mínimos, y cada permiso ampliado tiene su motivo
  escrito.** Lectura del agente para observar, y ejecución del agente
  (`VM.GuestAgent.Unrestricted`) **sólo** para el arranque de los routers (§3.8). Está acotado
  al pool del laboratorio, así que no alcanza a nada que no sea suyo.
- Se asume y se dice: es un entorno de laboratorio, aislado y de usar y tirar. Llevarlo a
  producción obligaría a cambiar esta sección entera.

---

## 11. Repositorio, versiones y entrega continua

Desde el primer commit, porque el proyecto va a cambiar mucho y conviene ver su evolución:

- **Versión semántica** (`MAYOR.MENOR.PARCHE`) en un fichero `VERSION`, con su `CHANGELOG.md`.
  Mientras la MAYOR sea `0`, cualquier MENOR puede romper.
- **GitHub** con ramas cortas por cambio (`feat/…`, `fix/…`, `docs/…`), pull request y
  *squash* a `main`: un cambio, un commit.
- **CI en cada pull request**: las comprobaciones del repositorio, la comprobación de
  documentación y el *lint* de lo que se pueda analizar. Un pull request no se mezcla con el CI
  en rojo.
- **Release por etiqueta**: al publicar, la versión sube, el CHANGELOG pasa de «no publicado» a
  su versión con fecha, se etiqueta y se crea la release con esa entrada.
- **Nunca se sube** `secrets.yml`, ni informes de ejecución, ni nada que no sea declaración,
  documentación o código.

---

## 12. Lo que se descarta del intento anterior, y lo que se deja para más adelante

| se descarta | por qué |
| --- | --- |
| Muchos ficheros y subdirectorios por función | Nadie sabía dónde vivía nada; cada cambio costaba una exploración |
| Un registro de decisiones por cambio | Creció más rápido que el producto y se volvió burocracia |
| Decenas de comprobaciones | Se mantenían por sí mismas; nadie recordaba qué protegía cada una |
| Un vocabulario del interior con una casilla por caso | Escribir un laboratorio exigía estudiarlo; el modelo se volvió el producto |
| Esperas de duración fija («duerme y mira») | Despliegues lentos y, a veces, procesos parados sin motivo |
| Un equipo de paso (bastión) por laboratorio | Un invitado, una red y un arranque más por laboratorio, para hacer lo que ya hace la red de gestión |
| Antenas (agente proxy) por laboratorio | Piezas de más que sólo existían porque el observador no llegaba |
| Un diario por llamada en formato máquina | Ruido que se mantiene y no se lee, y que ensucia el repositorio |
| La consola gráfica (VNC) para arrancar un equipo | No es texto: no se puede leer entera ni buscar en ella una marca |
| Un camino de configuración distinto del de observación | Dos planos que mantener sincronizados |
| La consola como camino normal de arranque | Ya no hace falta: el agente escribe y ejecuta el script de arranque por la API; la consola queda para emergencias |

**Lo que se conserva, porque funcionó:** la separación motor/laboratorio; el estado deseado en
YAML como única verdad; derivar la identidad en vez de guardarla; una sola vía de acceso por
protocolo; la documentación generada y comprobada; y el hábito de no dar nada por bueno sin la
salida real del comando que lo prueba.

**Lo que se deja para más adelante, con su porqué:** las **máquinas virtuales con cloud-init** (los
contenedores cubren el caso, y el primer arranque de un router ya lo resuelve el agente: en este
hipervisor la vía de metadatos está cerrada, §3.8).

---

## 13. Entregables, en dos fases

### Fase 1 — el mínimo que demuestra el modelo

1. Repositorio `Netlabs` con el ejecutable único, `engine/`, `labs/`, un README que explica el
   modelo sin valores de ningún laboratorio, `VERSION`, `CHANGELOG` y CI en verde.
2. **Laboratorio mínimo**: un router, dos redes y dos puestos que toman dirección del router.
3. Ciclo completo en verde: `plan`, `apply` (que termina demostrando servicio) y un segundo
   `apply` **sin cambios**.
4. Los equipos del laboratorio **aparecen en la consola de NetXMS**: el router por su dirección
   de gestión, los puestos por la ruta derivada hacia su red.
5. Un router recién creado recibe su dirección de gestión **sin consola y sin tocar nada a
   mano**, y la prueba es la lectura del agente y la respuesta del propio router.
6. `destroy` retira el laboratorio sin residuos y el histórico de NetXMS sobrevive.

### Fase 2 — el laboratorio de dos sedes

6. Dos sedes con **la misma numeración interna por departamento** (ventas, ingeniería,
   marketing), unidas por una red de tránsito, cada sede con su router y **una ruta estática
   hacia la sede contraria** —no un bridge compartido—.
7. Ciclo completo en verde, con la segunda pasada sin cambios y las dos sedes intercambiando
   tráfico.
8. Todo el laboratorio visible en NetXMS como una topología de dos sedes.

### Evidencia

Cada entrega se acompaña de la **salida real** de los comandos, el informe de Ansible y el
resultado de las comprobaciones. No se afirma nada que no esté respaldado por esa salida.

### Criterio de aceptación global

Una persona que no haya participado escribe un laboratorio nuevo **leyendo sólo el README y un
ejemplo de declaración**, y el motor lo despliega **sin tocar `engine/`**.

---

## 14. Glosario

| término | qué es |
| --- | --- |
| **lab** | topología declarada, efímera, con su propio espacio de direcciones |
| **engine** | programa genérico que la hace existir; no conoce ninguna topología |
| **node** | un elemento del laboratorio: router, switch, server, workstation |
| **network device** | el que hace la red (router, switch): tiene red de gestión |
| **end node** | el que usa la red (server, workstation): se llega a él por su router |
| **role** | el papel de un node dentro de su lab: su contrato de referencia y su nombre en todas partes |
| **stage** | unidad de orden: una no empieza hasta que la anterior converge y sirve |
| **area** | conjunto de ajustes que se convergen enteros dentro de un node |
| **OOB** | red de gestión compartida, por la que se llega a los equipos de red |
| **management pool** | pool del servicio persistente: es el de su laboratorio de control, y ningún otro laboratorio lo toca |
| **lab pool** | pool efímero de un laboratorio, que se llama como él; es el alcance de `destroy` |
| **guest agent (QEMU)** | agente del hipervisor: sólo **lee** estado del invitado |
| **serial console** | la consola de texto del router, alcanzada por la API; por ahí va la línea de arranque |
| **guest agent (QGA)** | el agente del CHR: lee estado y puede ejecutar un script de RouterOS |
| **derive** | calcular a partir de la identidad del nodo, en vez de guardarlo |
| **ownership boundary** | cómo se distingue lo creado por Netlabs de lo ajeno |
| **service proof** | la comprobación, al final de `apply`, de que lo declarado **sirve** |
