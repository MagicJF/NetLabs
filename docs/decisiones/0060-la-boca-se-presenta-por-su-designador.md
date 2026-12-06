# 0060 — Cada boca se presenta en la vista por su designador

## Qué se decidió

Toda boca de un aparato de catálogo lleva escrito en su **`comment`** su designador del panel
—`e3`, `s1`, `x2`—, y la pata de gestión lleva además su marca: `e8 gestion`.

El `comment` es lo que un administrador escribe en el armario y lo que la vista (NetXMS) enseña en
la columna **Alias**, que hasta ahora sólo tenía algo en la pata de gestión. Ese campo pasa a estar
poblado en todas las bocas, con el mismo nombre que llevan el cable y el puente.

Completa la [0049](0049-la-gestion-conserva-el-nombre-de-su-panel.md), que dejaba la marca
sólo en la de gestión, y la [0058](0058-el-puente-nombra-la-boca-del-panel.md), que puso el nombre
corto en el puente.

## Por qué

- **La vista no puede numerar por el panel.** Su pestaña *Ports* numera por el `ifIndex` SNMP, y en
  un RouterOS el 1 lo ocupa `lo`: `ether1` sale como 2 y la última jaula como 11. No es
  configurable —es una vista derivada, y la única petición de la comunidad sobre ella (NX-2120) era
  para el tamaño de las casillas—, así que el número de panel no se puede pedir ahí. Se pide en el
  sitio que sí se controla: el alias.
- **Un nombre para la boca, no tres.** El designador ya está en el nombre del puente, en el rótulo
  del plano y en la tabla del laboratorio. El alias es el cuarto sitio donde alguien mira, y
  dejarlo vacío en siete de cada ocho bocas obligaba a traducir `ether3` → `e3` de cabeza.
- **Sigue habiendo una sola marca de gestión.** `e8 gestion` dice las dos cosas en el mismo campo:
  qué boca es y que no es del laboratorio. Sin tilde, por lo mismo que la 0049: el `comment` viaja
  por SNMP como cadena de octetos y `gestión` llegaba a la vista como `gestiÃ³n`.

## El precio

- **Una tarjeta fuera de las familias del panel no lleva alias.** Un `bridge`, una `wlan1`: no se
  inventa un designador que el panel no tiene. La pata de gestión sí se marca aunque su boca no sea
  de familia conocida: es la puerta por la que entra el motor.
- **El alias lo escribe el motor en cada pasada.** No es un campo que el laboratorio declare: se
  deriva de la boca, como su designador. Un alias escrito a mano que diga otra cosa se corrige, y
  eso se ve en el plan antes de ejecutarlo.
- **Sin `default-name` no hay alias.** Cada tarjeta se reconoce por su nombre de fábrica, que es el
  único que sobrevive a una renombrada; una lectura que no lo exponga no se adivina.
