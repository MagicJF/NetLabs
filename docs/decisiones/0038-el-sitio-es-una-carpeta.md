# 0038 — El sitio es un dato: una carpeta, y el motor no cambia

**Fecha:** 1 de diciembre de 2026
**Estado:** aceptada
**Ámbito:** el punto de entrada `netlabs` (`--sitio`, `NETLABS_SITIO`, verbo `prepara`), los cuatro
libros de `deployment_engine/playbooks/` (leen `sitio_dir`), el verbo nuevo
`deployment_engine/tools/prepara.py` y `deployment_engine/instalacion/prepara-nodo.sh`.

## El problema

El motor ya no sabía nada de ningún laboratorio, pero sí sabía demasiado del hipervisor donde
nació: `netlabs.yml` y `secrets.yml` nombraban un nodo, unos almacenes y una salida de túnel, y
desplegar en otra máquina significaba **editar ficheros versionados** y volver a dejarlos como
estaban. Peor: un nodo recién instalado no falla en el primer segundo, falla a los veinte minutos,
cuando el `apply` llega al primer invitado y descubre que no hay plantilla, que el puente no tiene
puerta o que el almacén no admite `import`. El fallo aparece lejos de su causa.

## La decisión

**1. Un sitio es una carpeta con su `netlabs.yml` y su `secrets.yml`, y se señala con
`--sitio <carpeta>` (o `NETLABS_SITIO`).** El repositorio no guarda el sitio de nadie. Los
laboratorios siguen siendo los del repositorio: lo que cambia entre hipervisores es el mundo
—nodo, almacenes, imágenes, red de gestión, puertos del túnel—, no la declaración del laboratorio.

El punto de entrada pasa la carpeta a los libros como `netlabs_sitio_dir`; los libros leen `env` y
`secrets` de ahí y el laboratorio del repositorio. Si no se señala nada, es el repositorio mismo:
el comportamiento de siempre.

**2. `./netlabs prepara` contesta «¿puede este nodo hospedar laboratorios?» en dos segundos.**
Recorre por la API: token y versión, nodo declarado, almacenes y su contenido, las dos imágenes,
el puente con su marca y su puerta, la pata pública, la clave del túnel y su salida, y la
credencial del servicio de gestión. `--arregla` hace lo único que la API sabe hacer de eso:
habilitar el contenido que falte en un almacén y descargar la plantilla LXC por `aplinfo`.

**3. Lo que la API no sabe hacer lo hace una persona, una vez, con un guion del nodo.**
`deployment_engine/instalacion/prepara-nodo.sh` da al puente de gestión su dirección y su NAT,
enciende `ip_forward` y deja las dos imágenes. **El motor no lo llama nunca**: sigue hablando
sólo por la API (AGENTS.md §3.1). Va dentro de `deployment_engine/` porque prepara el sustrato del
motor y no es de ningún laboratorio; `checks.py` lo admite explícitamente por eso.

## Alternativas descartadas

- **Perfiles versionados (`sitios/<nombre>.yml`) dentro del repositorio.** Mete en `labs/` y en el
  árbol versionado datos de una máquina concreta —nodo, almacenes, IPs—, que es justo el residuo
  que se quería quitar, y obliga a `check` a distinguir configuraciones de sitio de laboratorios.
  Una carpeta fuera del repositorio no se versiona, se copia, y no puede mentir sobre el mundo.
- **Que el motor haga el NAT y el `ifup` por SSH al nodo.** Rompe la promesa que hace reproducible
  el despliegue (AGENTS.md §3.1) y convierte el motor en un `ssh` con esteroides (§3.7). La
  frontera se mantiene: la API despliega, la persona siembra lo que la API no alcanza.
- **Que `apply --site` cree el puente con dirección.** El API de Proxmox **no** da dirección a un
  puente creado por `POST /nodes/<nodo>/network` (medido: sólo `iface`, `type`, `autostart`,
  `comments`), y sin dirección el invitado de gestión no tiene puerta ni puede salir a instalar
  NetXMS. Por eso la dirección y el NAT viven en el guion del nodo.

## Consecuencias

- Cambiar de hipervisor es copiar dos ficheros y señalar la carpeta; no se toca el repositorio.
- Dos sitios pueden convivir en la misma máquina de control **si no comparten puertos de túnel ni
  clave**: los abre el invitado en el `localhost` de esa máquina.
- `prepara` es la primera comprobación que se corre en un nodo nuevo, y la que convierte un fallo
  de veinte minutos en uno de dos segundos con su arreglo al lado.
