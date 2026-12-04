# 0053 — La pata de gestión no la filtra el laboratorio

## Qué se decidió

Cuando un equipo declara un área `firewall` (ADR 0050), el motor escribe **antes de su primera regla**
una que no está en el YAML:

```
/ip/firewall/filter add chain=input   action=accept in-interface=ether8 comment="netlabs: la gestión del sitio entra por su pata"
/ip/firewall/filter add chain=forward action=accept in-interface=ether8 comment="netlabs: la gestión del sitio entra por su pata"
```

`ether8` es la pata de gestión de ese aparato: la que el motor deriva, saca del puente del laboratorio y
marca con el comentario `gestión` (ADR 0049). La regla lleva el prefijo del motor, así que se rehace con
el resto del tramo y la segunda pasada no escribe nada.

## Por qué la pone el motor y no el laboratorio

Porque la pata de gestión no es del laboratorio: es la puerta por la que el motor despliega y por la que
lo que observa el sitio lo mira. El laboratorio declara la política de **sus** zonas —qué sale, qué
entra, qué se enseña—, y esa política no tiene nada que decir sobre si el sitio puede administrar el
aparato; pedirle al YAML que se acordara de exceptuar su propia puerta sería pedirle que declarara algo
que no decide, y el día que se olvidara el síntoma no se parecería a la causa: el `apply` moriría en el
siguiente paso, con un `permission check failed` o un tiempo agotado, sobre un equipo que acababa de
quedar configurado.

Hay una segunda mitad, menos visible: un **invitado sin pata de gestión** —un servidor de la DMZ, que es
una LXC con una sola tarjeta— se alcanza por SSH a través del cortafuegos que lo separa de la sede. Un
`drop` al final de `forward` corta ese camino igual que corta el de un atacante, y el motor se queda sin
poder configurar el servidor que acaba de crear. La misma regla, en `forward`, lo deja pasar.

## Lo que esta regla no hace

No abre el aparato al laboratorio: sólo a la red de gestión del sitio, por **su** pata y por ninguna
otra. La sede, la DMZ y el mundo siguen cruzando el cortafuegos como el YAML diga, y lo que se declara
se escribe detrás, en su orden.

Tampoco es una excepción escondida: sale en `./netlabs plan` como una regla más del tramo, con su frase,
y la prueba del plano de configuración la puede leer.

## El precio

Una regla que el YAML no escribió aparece en el aparato. Se paga a gusto: la alternativa era que el
laboratorio tuviera que acordarse de una puerta que no ve, y que un `drop` correcto dejara el equipo
inalcanzable para el motor que lo administra.

## La alternativa descartada

Que el laboratorio declare `in_interface: ether8` en su propia regla. Se descartó porque `ether8` es un
nombre de fábrica que depende del modelo, y porque el sitio ya tiene una regla igual en la cabeza de
cada cadena: repetirla por laboratorio es cómo se llega a que uno se olvide.
