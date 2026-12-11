# netlabs

[![netlabs check](https://github.com/MagicJF/NetLabs/actions/workflows/verificar.yml/badge.svg)](https://github.com/MagicJF/NetLabs/actions/workflows/verificar.yml)

Motor en Ansible que despliega laboratorios de red en un nodo Proxmox **sólo por su API**: crea los
invitados, les pone identidad sin que nadie la declare, configura su interior y lo documenta.

El diseño —qué es cada pieza y por qué— está en [`docs/diseno.md`](docs/diseno.md). Las reglas de
trabajo del repositorio, en [`AGENTS.md`](AGENTS.md).

## Estado

**v1.0.0** — el motor está completo y verificado contra el hipervisor real: los ocho laboratorios se
despliegan con `./netlabs apply <lab>`, se retiran con `./netlabs destroy <lab>`, y el segundo
`apply` no escribe nada. Lo que hace, lo que todavía no y cómo comprobarlo, en las
[notas de la versión](https://github.com/MagicJF/NetLabs/releases/tag/v1.0.0).

| Laboratorio | Qué enseña |
| --- | --- |
| `a_bootstrap` | el invitado que observa el sitio: existe antes que los laboratorios y sobrevive a todos |
| `b_router_dos_puestos` | el mínimo que se sostiene: un router, dos puestos, su DHCP y su salida |
| `c_enrutar_y_conmutar` | varios equipos en un solo dominio de difusión: la frontera entre enrutar y conmutar, a la vista |
| `d_acme_dos_sedes` | ACME con dos sedes: ocho routers y el switching donde toca |
| `e_tres_routers` | tres RouterOS enrutando de verdad: el más pequeño con un mapa que mirar |
| `f_acme_cuatro_departamentos` | dos sedes, dos departamentos en cada una y tres clientes por departamento |
| `g_bocas_del_aparato` | el banco de pruebas del aparato grande: dónde se mide el techo de tarjetas del nodo |
| `h_acme_aparatos_de_verdad` | el plano de `f` con aparatos de verdad: RB5009 y CRS310, todo cobre y una sola salida a internet |

Cada laboratorio lleva su página (`labs/<lab>/<lab>.md`) con su plano, sus tablas y lo aprendido al
ejecutarlo; su plano suelto, en `<lab>-topologia.svg`. Las dos salen de la declaración con
`./netlabs docs`.

## Las cinco vías de acceso

| A dónde | Por dónde |
| --- | --- |
| Hipervisor Proxmox | su API REST (`/api2/json`) |
| RouterOS | su REST, por la red de gestión |
| Interior de un Linux | SSH, con una ruta estática al router del laboratorio |
| Primer arranque de un router | el agente del invitado, por la API |
| El servicio que observa el sitio | su API REST, por el túnel, desde dentro de su invitado |

Ninguna otra. El motor no entra nunca por SSH al hipervisor ni usa su consola.

## En otro hipervisor

El repositorio no guarda el sitio de nadie: un sitio es una carpeta con su `netlabs.yml` y su
`secrets.yml`, y se señala con `--sitio` (o `NETLABS_SITIO`). Los laboratorios siguen siendo los del
repositorio.

```
./netlabs --sitio ~/sitios/<nombre> prepara            # ¿puede este nodo?
./netlabs --sitio ~/sitios/<nombre> apply --site       # el servicio de gestión
./netlabs --sitio ~/sitios/<nombre> apply <lab>        # un laboratorio
```

Tomar un Proxmox recién instalado y dejarlo desplegando, paso a paso, en
[`docs/instalacion.md`](docs/instalacion.md).

## Verbos

```
./netlabs plan    <lab>     # qué haría, sin tocar el mundo
./netlabs barrido <lab>     # qué hay en el plano de gestión que no está declarado
./netlabs apply   <lab>     # lo hace y termina demostrando servicio
./netlabs destroy <lab>     # lo retira; nunca toca lo ajeno
./netlabs apply   --site    # converge el plano de gestión
./netlabs prepara [--arregla] # ¿puede este nodo hospedar laboratorios?
./netlabs docs  [--check]   # regenera la tabla de cada laboratorio
./netlabs check             # comprobaciones del repositorio
```

## Estructura

Cada carpeta de primer nivel tiene **un solo dueño**. Si un fichero no encaja en esta tabla, está
en el sitio equivocado.

```
netlabs                    # punto de entrada único; se ejecuta desde la raíz
netlabs.yml                # configuración del SITIO (nodo, almacenes, gestión): no es un lab
secrets.yml                # credenciales; gitignored
deployment_engine/         # el motor: no conoce ningún laboratorio concreto
  playbooks/               #   los verbos de Ansible: plan, apply, destroy, site
  tasks/                   #   las cinco vías: pve, ros, interior_ssh, bootstrap, netxms
  filter_plugins/          #   el puente entre la capa pura y Ansible
  tools/                   #   identidad, convergencia, comprobaciones, documentación
  tests/                   #   pruebas de la capa pura, sin hipervisor
  instalacion/             #   lo que una persona hace UNA vez en el nodo (red de gestión, imágenes)
labs/<lab>/<lab>.yml       # el estado deseado de ESE laboratorio
labs/<lab>/<lab>.md        # su página: el plano (SVG en texto) + las tablas + lo aprendido
labs/<lab>/<lab>-topologia.svg  # su plano suelto: el mismo dibujo, para abrirlo y compartirlo
logs/<lab>/                # informes de ejecución; gitignored
logs/site/                 # informes del plano de gestión; gitignored
docs/                      # diseño y decisiones (ADR)
.coderabbit.yaml           # qué revisa CodeRabbit y qué no deja pasar
.yamllint                  # las reglas con las que `./netlabs check` lee los YAML
.gitignore                 # lo que no se versiona: informes, credenciales y caché
greptile.json              # residuo: config de Greptile, que ya no revisa (sin créditos)
LICENSE                    # con qué licencia se puede usar: MIT, y en la raíz porque ahí la lee GitHub
.github/workflows/         # lo que se comprueba solo en cada PR: ./netlabs check
systemd/                   # el aseo diario del repositorio (unidades de usuario)
parches/<artefacto>/       # un artefacto ajeno que se sirve parcheado: fuente, receta y huellas
```

Reglas de la estructura:

- **La raíz no guarda código.** Sólo el punto de entrada, la configuración del sitio y la
  documentación. Un fichero nuevo en la raíz se justifica o se va a `docs/`. La configuración de
  las herramientas que miran el repositorio desde fuera —revisores, CI— vive en carpetas con punto
  (`.github/`), que no ensucian la raíz y no se mezclan con lo que se despliega. Las dos
  excepciones son `greptile.json`, que se queda en la raíz porque es donde su herramienta lo lee,
  y `LICENSE`, que se queda porque es donde GitHub la detecta.
- **`deployment_engine/` no conoce ningún laboratorio.** No lee `labs/`: el laboratorio es un
  parámetro. Un valor concreto de un lab aquí es un bug.
- **`labs/<lab>/` sólo declara `<lab>.yml`, `<lab>.md`, `<lab>-*.svg` y `<lab>-*.md`.** El plano va
  en los dos sitios y los dos salen del mismo dibujo, así que no pueden discrepar: en la página
  como SVG en texto —entra en el mismo diff que la declaración, y `docs --check` lo comprueba— y
  en su `.svg`, que se abre y se comparte por sí solo y sirve de fondo al mapa de la vista. Nada
  de PNG ni de otros ficheros de imagen que regenerar. Nada de configuración global ni de ficheros de estado. Lo
  que se ejecuta no vive aquí.
- **El nombre de un laboratorio es una letra y un título** (`c_enrutar_y_conmutar`). La letra es la
  cabeza del nombre de cada cable y la que hace que el pool de Proxmox empiece por letra; ese nombre
  es también el de la carpeta, el del fichero y el del pool. Dos laboratorios no comparten letra, y
  `./netlabs check` lo comprueba.
- **El nombre de un equipo es su rol** (`rte1`, `swc2`): dos letras de tipo, una de función y el
  ordinal. Ese mismo nombre es el hostname del invitado, su nombre en Proxmox y la punta de cada
  cable que lo toca (AGENTS.md §3.8).
- **Los informes van a `logs/`.** Ni el motor ni los laboratorios guardan su propia salida.
- **`netlabs.yml` es del sitio, no de un laboratorio.** Dice qué hipervisor, qué almacenes y cómo
  se llega a la gestión; nunca qué invitados tiene un laboratorio concreto.

`./netlabs check` comprueba esta estructura: un fichero fuera de su sitio o una carpeta con dos
dueños es un fallo, no una convención.

## Credenciales

`secrets.yml` en la raíz, en texto plano y **gitignored**. Sin vault, sin cifrado: se escriben a mano.
Nunca se imprime su contenido ni se sube.

## Licencia

MIT (ver [`LICENSE`](LICENSE)). Se puede usar, copiar, modificar y redistribuir, también en
productos comerciales, conservando el aviso de copyright. Lo que se despliega con el motor —los
laboratorios, sus invitados, sus configuraciones— no sale de este repositorio.
