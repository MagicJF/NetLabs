# 0061 — El equipo cuenta lo que pasa, y el sitio lo guarda

**Fecha:** 8 de diciembre de 2026
**Estado:** aceptada
**Ámbito:** el envío de los registros de los equipos RouterOS al servicio de gestión; el
área `configure.logging`; a quién se le manda y qué temas.

## El problema

El ADR 0021 dejó puesta la escucha de registros en la vista, y dijo en voz alta que
faltaba la otra mitad: **que los equipos manden sus registros**. Sin ella, el cortafuegos
de `m_small_business_secured` marca con `log: true` los paquetes que rechaza —lo que se
puede leer en el equipo— y nadie los recibe: la alarma se anuncia y no suena.

Enviar un registro en RouterOS son dos objetos: una **acción** (`/system/logging/action`)
con el destino y el puerto, y una o más **reglas** (`/system/logging`) que dicen qué temas
van a esa acción. No hay un interruptor único, y por eso no basta con «encenderlo».

Quedan tres preguntas que no se contestan solas:

1. ¿Lo declara el laboratorio o el sitio? La escucha es del sitio (ADR 0021); mandar los
   registros, en cambio, es una decisión de cada equipo: un router de un laboratorio de
   tránsito puede no tener nada que contar.
2. ¿A qué dirección se manda? La del invitado del servicio de gestión en la red de
   gestión. Es un número derivado de su vmid, como la de cualquier equipo, y escribirlo en
   un YAML sería una segunda verdad que miente en cuanto el invitado se rehace.
3. ¿Qué temas? Si el laboratorio los eligiera, dos equipos del mismo sitio contarían cosas
   distintas a la misma vista, y la alarma dependería de que alguien los recordara.

## La decisión

**1. El área es del laboratorio y se llama `logging`.** El equipo declara
`logging: {enabled: true}` y **nada más**. `enabled: false` pide dejar de mandar los
registros —se retiran la regla y la acción del motor—; no declarar el área no toca el
registro del equipo. Es la misma forma que `snmp` y `agente`: el laboratorio dice **si**,
el sitio dice **cómo**.

**2. El destino lo deriva el motor, y el puerto lo declara el sitio.** El destino es la
dirección de gestión del invitado de `management.guest`, derivada de su vmid con la misma
función que la de cualquier equipo (`identity.derive_management`). El puerto sale de
`observabilidad.registro.puerto`, y sin él es el 514 de syslog. Si el sitio no pidió
escuchar (`recoger: false`) o el invitado todavía no existe, un laboratorio que encienda
`logging` **para el plan** con el motivo: no se despliega un equipo que cuenta lo que pasa
a un buzón que nadie abre.

**3. Los temas son del motor y no se negocian por laboratorio.** El motor manda
`critical,error,warning,info,firewall` en una sola regla. `critical`, `error` y `warning`
son lo que puede hacer daño; `firewall` es la decisión del cortafuegos —la línea que la
alarma de `m` necesita—; `info` es donde RouterOS cuenta sus propios cambios de
configuración, y sin él un registro «encendido» no diría si el equipo sigue vivo. La lista
se midió contra la vista: es la que llega y se guarda.

**4. Lo que es del motor se reconoce por su marca, no por su posición.** La acción se
llama `netlabsSyslog` (el prefijo de siempre, sin guion porque RouterOS no lo admite en el
nombre de una acción —medido: «action name can contain only letters and numbers»—) y las
reglas se reconocen porque **citan esa acción**. Dentro del área declarada, una regla que sobra —un tema añadido a mano, una
segunda regla para lo mismo— se retira y se reescribe la declarada; una regla que va a
`memory` o a una acción ajena no se toca. Es la frontera de siempre: dentro se quita lo que
sobra, fuera no se entra.

**5. La convergencia no escribe dos veces.** Se lee `/system/logging` y
`/system/logging/action`, se compara lo que hay con lo declarado y sólo se escribe la
diferencia. Los temas se comparan como **conjunto**, porque RouterOS puede devolverlos en
otro orden; comparar la cadena daría una diferencia falsa en cada pasada. El `apply`
vuelve a leer lo escrito y se para si la diferencia sigue ahí, como con cualquier otra
área.

## Lo que esto no hace

- **No comprueba que un mensaje llegue y se guarde en la vista.** El motor verifica que el
  equipo tiene el destino y la regla; que la línea aparezca en la consola se mide sobre un
  laboratorio desplegado (en `n_registros_a_la_vista`), porque para verla hace falta que
  algo ocurra y no se puede fabricar un mensaje sin inventarlo. La escucha de la vista ya
  está puesta y medida por el ADR 0021.
- **No manda los registros de los nodos finales Linux.** El agente de la vista (P2, ADR
  0019) ya lleva su propio registro a la consola por su protocolo; el syslog es la vía de
  los aparatos que no tienen agente.
- **No elige el formato ni la instalación syslog.** RouterOS manda un datagrama UDP
  estándar; `bsd-syslog` y la instalación se quedan en su valor de fábrica, que es el que
  la vista entiende.

## Consecuencias

- Un laboratorio que quiera que su cortafuegos suene declara `logging: {enabled: true}` en
  el equipo que filtra; no escribe ni una dirección ni un puerto.
- El registro de un equipo apagado se retira con su área; el de un equipo que ya no
  declara el área se queda como esté, porque no declararlo no es una orden.
- La lista de temas vive en un solo sitio (`converge.LOGGING_TEMAS`). Añadir uno es un
  cambio del motor, con su prueba, y no una línea de un YAML.
