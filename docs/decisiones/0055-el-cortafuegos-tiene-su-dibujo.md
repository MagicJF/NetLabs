# 0055 — El cortafuegos tiene su dibujo, y lo pone el motor

## La decisión

La biblioteca de imágenes de la vista no trae ningún dibujo de cortafuegos. El motor lleva
el suyo —un muro de ladrillo, `deployment_engine/instalacion/cortafuegos.png`—, lo pone en
la biblioteca si no hay ya una imagen con ese nombre, y dibuja con él los nodos de tipo
`firewall`.

## El problema

Un laboratorio de zonas separa la sede del mundo con dos cortafuegos, y en el mapa de la
vista los dos salían con el mismo dibujo que `rte1`: tres aparatos idénticos donde hay una
frontera de confianza en medio. El plano del repositorio sí los distingue; el de la vista,
no, y es el que se mira durante el laboratorio.

La tabla de imágenes decía, con razón, que no había dibujo propio:

```python
# Un router y un cortafuegos enrutan los dos y la biblioteca no trae un dibujo
# propio de cortafuegos: comparten el de aparato de red…
"router":   "bacde727-…",
"firewall": "bacde727-…",
```

Compartir era lo correcto mientras no hubiera dibujo. Lo que faltaba era el dibujo.

## Por qué lo pone el motor y no se declara

Porque el identificador de una imagen **lo asigna la vista**: el del PNG subido es un UUID
nuevo en cada instalación, no una constante que se pueda escribir en el código como los
doce de fábrica. Escribirlo sería inventarse un número que funciona en un sitio y no en el
siguiente.

Así que se lee y se escribe, como todo lo que vive en la vista:

1. `GET /image-library` — lo que hay, con su nombre y su identificador.
2. Si no hay ninguna imagen llamada `Cortafuegos`, se sube el PNG del repositorio.
3. Se vuelve a leer, y el identificador que sale es el que se usa.

La segunda pasada no escribe nada: si el nombre está, no se toca. Una imagen que ya
estuviera en la biblioteca con ese nombre **no se sustituye** —el nombre es la llave—.

## Lo que se aprendió midiendo

- El API de esta versión **no acepta la imagen en un JSON**: `POST` con
  `Content-Type: application/json` contesta `415`, y `multipart/form-data`, también. Lo que
  acepta es el PNG como **cuerpo binario** (`Content-Type: image/png`) con el nombre y la
  categoría en la ruta: `POST /v1/image-library?name=Cortafuegos&category=Network%20Objects`
  → `201` con el objeto creado.
- El inicio de sesión vive en `/v1/login`, no en `/v1/sessions`, y contesta `403`
  (`errorCode: 2`) con credenciales que no son las del API aunque sean las de la consola.
- La respuesta trae `"token": "…"` **con un espacio detrás de los dos puntos**: una
  expresión que espere `"token":"` no lo encuentra y se queda sin sesión sin decir por qué.

## Alternativas descartadas

- **Escribir el UUID en la tabla de iconos.** Funciona en esta instalación y miente en la
  siguiente; el motor dejaría de ser el mismo motor en otro sitio. Es el mismo motivo por
  el que no se declaran identificadores de invitados ni MACs.
- **Dibujar el cortafuegos como un elemento de mapa (adoro) encima del nodo.** El mapa se
  reconstruye desde el plano y un adorno no es un equipo: deja de responder al clic, no
  lleva su ficha y se descoloca en cuanto alguien mueve algo.
- **Reusar el dibujo del router con otro color.** Un color no dice «frontera»; un muro, sí.

## Dónde se ve

`deployment_engine/tools/converge.py` (`netxms_biblioteca_*`, `netxms_icono_de`) y
`deployment_engine/tasks/netxms.yml`, que lee la biblioteca antes de decidir el alta y el
mapa. Las pruebas están en `deployment_engine/tests/test_converge.py`.

## Adenda: el dibujo se reconoce por lo que es, no por su nombre

La primera versión decidía el alta por el nombre: si la biblioteca tenía una imagen
llamada `Cortafuegos`, no se tocaba. Eso hacía **imposible cambiar el dibujo**: el nombre
ya estaba, la vista se quedaba con el PNG que le dieron la primera vez y el mapa seguía
enseñando el viejo aunque el repositorio tuviera otro. Medido: tras sustituir el fichero,
dos `apply` seguidos decían `changed=3` —el alta y los dos cortafuegos— sin que el mapa
cambiara de dibujo, porque la subida llegaba con el nombre de siempre y la huella vieja.

Ahora el motor pide la huella del dibujo guardado (`GET /image-library/{guid}/data`, ya
en bytes) y la compara con la del fichero del repositorio (`sha256`). Si no coincide,
sustituye el dibujo; si coincide, no escribe nada. Cuando la vista no deja bajar la imagen
—o la descarga falla a medias—, la huella no se inventa: queda vacía, y el motor se queda
con lo que ya sabía, que es escribir sólo si falta, como antes. La segunda pasada sigue en
`changed=0`.

La sustitución es **en su sitio**: `PUT /image-library/{guid}` con el PNG como cuerpo
(`Content-Type: image/png`). Que la imagen conserve su identificador no es un detalle: la
biblioteca es de toda la instalación y cada equipo guarda en su `mapImage` el identificador
del dibujo con el que se pinta. Retirar la vieja (`DELETE`) y subir la nueva —un segundo
alta con el mismo nombre contesta `500`— le daba otro identificador y dejaba a los equipos
de los demás laboratorios mirando a un dibujo que ya no existía, hasta que volvieran a
pasar por el motor. Sustituyéndola no hay ni un momento sin dibujo.

El identificador lo pone la vista sólo cuando la imagen **no** existe: el alta
(`POST /image-library?name=…`) devuelve el `guid` que ella asigna, y por eso el motor relee
la biblioteca después de escribir. Cuando la imagen ya está, el `guid` es el que tenía y
no cambia.

Lo medido de la sustitución: la ruta existe en el 7.0.6 instalado —`PUT` sin testigo
contesta `401`, y `PATCH` sobre la misma, `405`— y su contrato (cuerpo binario, `name` y
`category` opcionales, mismo `guid`, `200`) es el del `openapi.yaml` de esa misma versión.
Pide el mismo derecho que el `DELETE` (`MANAGE_IMAGE_LIB`), que ya se usaba.
