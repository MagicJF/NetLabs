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

## El dibujo, y de dónde sale

El que se usa es el icono `firewall` de **Material Design Icons** (Apache 2.0), rasterizado a
48×48 —el tamaño que usa la biblioteca de la vista— en rojo, que es el único color que en un
mapa de azules y morados dice «aquí hay una barrera». La licencia es compatible con la del
repositorio (MIT) y no obliga a nada más que a decir de dónde viene, que es esto. Se descartó
dibujarlo a mano: tres intentos propios —muralla almenada, muro con arco, muro con llama—
se leían como un castillo, una tumba y un adorno, no como un aparato de red.

Y una consecuencia de cómo se pone: **el motor sólo añade la imagen si no hay ninguna con ese
nombre**, que es lo que hace idempotente al `apply`. Cambiar el dibujo de una instalación que
ya lo tiene no basta con cambiar el PNG: hay que borrar la imagen de la biblioteca
(`DELETE /v1/image-library/<guid>`) y volver a desplegar, o el viejo se queda para siempre.

