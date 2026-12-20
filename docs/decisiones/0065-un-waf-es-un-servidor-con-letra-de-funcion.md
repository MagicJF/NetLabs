# 0065 — Un WAF es un servidor con letra de función, no un tipo nuevo

- **Estado:** aceptada
- **Fecha:** 2026-12-20
- **Ámbito:** `deployment_engine/tools/identity.py` (`TYPES`), `labs/o_small_business_waf/`

## Contexto

El laboratorio `m_small_business_secured` tiene una pared y una lista en la puerta: `fwe1`
decide *quién* puede hablar con la sala de servidores, y nombra los servicios por puerto. Lo
que no puede hacer un filtro de paquetes es leer lo que va dentro del paquete. Para que la
intranet deje de responder a lo que le llegue hacen falta dos cosas nuevas: una zona DMZ y un
aparato que reciba la petición web, la inspeccione y sólo después pregunte al servidor.

Ese aparato es un contenedor Debian con nginx, ModSecurity y el OWASP Core Rule Set: tiene
paquetes, ficheros, servicios y una dirección estática. Es, en todo lo que el motor sabe hacer,
un `server`.

El nombre de un equipo es su identidad y el motor la comprueba: dos letras de tipo, una de
función y el ordinal (`DEVICE_RE`). `waf1` no cabe —tres letras de función— y `x-waf1` tampoco
—el guion no está en la gramática—. La pregunta no era cosmética: sin nombre legal el
laboratorio no se puede declarar, y la alternativa era abrir un tipo nuevo.

## Decisión

Se añade **una letra de función** al tipo que ya existe: `server` pasa a admitir
`{s: servicio, d: datos, w: waf}`, y el aparato se llama **`svw1`** en todas partes —hostname,
nombre en Proxmox y punta de cada cable—. La DMZ entra como una red más del laboratorio y el
nodo como un `lxc` con dirección estática; su puerta (`10.114.0.1`) se deriva de la boca de
`fwe1` en esa red, como la de cualquier nodo final, y no se escribe.

No se crea un tipo `waf`/`proxy`.

## Por qué

- **Todo lo que el motor haría con un tipo nuevo ya lo hace con `server`.** Crear, arrancar,
  instalar paquetes, escribir ficheros, recargar servicios, registrar en la vista y dibujar en
  el plano son cinco capas que ya funcionan; un tipo nuevo tendría que repetirlas o
  ramificarlas en cada una para no aportar ni una decisión distinta. La diferencia entre un WAF
  y el servidor de ficheros de al lado es *qué* corre dentro, y eso lo dice el laboratorio con
  `packages` y `files`, no el motor.
- **El tipo responde a «cómo se despliega», no a «para qué sirve».** `router`, `switch` y
  `firewall` existen porque cambian el despliegue: uno es un CHR emulado con panel y SNMP, el
  otro un Linux sin panel. Un WAF se despliega exactamente como un servidor Linux; su
  propósito es una letra de función, que es justo el hueco que la gramática del nombre tiene
  para eso.
- **La letra es lo que mantiene legible el plano.** `svw1` dice las tres cosas a la vez
  (servidor, WAF, primero) sin una tabla de traducción, y la vista, el plano y la prosa del
  laboratorio lo llaman igual.
- **El vocabulario sigue siendo cerrado.** Añadir `w` se dice en un sitio —`TYPES`— y se
  comprueba en otro —la puerta del nombre—, y la prueba lo fija: la letra vale para `server` y
  sigue sin valer para un `router`.

## Alternativas descartadas

- **Un tipo `waf` con código `wf`** (`wfw1`): obliga a tocar las cinco capas que tratan con los
  invitados Linux para no cambiar nada de cómo se despliegan, y deja dos tipos que se
  comportan igual. Un tipo se gana cuando cambia el despliegue.
- **Reusar `svs` (servicio)** (`svs2`): cero cambios en el motor, pero el nombre deja de decir
  por qué el equipo está ahí. El nombre es identidad y viaja al hostname, al hipervisor y a la
  punta de cada cable; «el segundo servidor» es exactamente lo que este laboratorio no quiere
  que sea.
- **`x-waf1` / `waf1`**: no son legales en `DEVICE_RE`, y hacerlos legales pide relajar la
  gramática que hoy impide que un nombre mienta sobre el aparato.

## Consecuencias

- `TYPES["server"]["functions"]` gana `w`, y con él la puerta del nombre admite `svw1`, `svw2`…
- La prueba `ElWafEsUnServidorConLetraDeFuncion` fija las dos mitades: la letra se admite en
  `server` y no en otro tipo, y el nodo del laboratorio se despliega como `lxc` con la puerta
  derivada de la red, no escrita.
- Un WAF no es una zona: la DMZ es la red, y el cortafuegos sigue siendo el único que decide
  quién cruza. El WAF decide qué se puede decir, y ninguna de las dos cosas sustituye a la otra.
