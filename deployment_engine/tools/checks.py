# PROPÓSITO:   las comprobaciones que no necesitan hipervisor: lo que puede romperse
#              sin que nadie mire. Es la mitad barata de "lo que no se demuestra, no se
#              ha hecho", y la que se puede correr en cada commit.
# INVARIANTES: cada comprobación dice QUÉ falla y DÓNDE; un fallo no se salta.
#              Ninguna necesita credenciales: el repositorio se comprueba entero.
# LÍMITES:     no prueba el despliegue (eso es `plan`/`apply`); aquí no se habla con el
#              mundo.
# VER:         AGENTS.md §5; docs/diseno.md §2.10, §7

from __future__ import annotations

import ipaddress
import pathlib
import re
import subprocess
import sys
import unittest

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import identity  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
MOTOR = RAIZ / "deployment_engine"
IGNORAR = {".git", ".venv", "__pycache__", "node_modules", "logs"}


class _SinDuplicados(yaml.SafeLoader):
    """PyYAML se queda con el último valor de una clave repetida y no dice nada.

    Un YAML con dos `stage:` en el mismo nodo no falla: se lee como si tuviera uno,
    y el error aparece tres capas más abajo. Aquí se para en la declaración.
    """


def _constructor(loader, node, profundo=False):
    claves = set()
    for clave, _ in node.value:
        valor = loader.construct_object(clave, deep=profundo)
        if valor in claves:
            raise yaml.constructor.ConstructorError(
                None, None, f"clave duplicada: {valor!r}", clave.start_mark
            )
        claves.add(valor)
    return yaml.SafeLoader.construct_mapping(loader, node, profundo)


_SinDuplicados.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _constructor)


def ficheros_yaml():
    for ruta in sorted(RAIZ.rglob("*")):
        if any(parte in IGNORAR for parte in ruta.parts):
            continue
        if ruta.suffix in (".yml", ".yaml") and ruta.is_file():
            yield ruta


def leer_yaml(ruta):
    with ruta.open() as fichero:
        return [(ruta, yaml.load(fichero, Loader=_SinDuplicados))]


def comprobar_yaml() -> list[str]:
    errores = []
    for ruta in ficheros_yaml():
        try:
            for _, _ in leer_yaml(ruta):
                pass
        except yaml.YAMLError as exc:
            errores.append(f"{ruta.relative_to(RAIZ)}: YAML inválido: {exc}")
    return errores


RAIZ_PERMITIDA = {
    "netlabs", "netlabs.yml", "secrets.yml", "README.md", "AGENTS.md",
    ".gitignore", ".yamllint", "deployment_engine", "labs", "docs", "logs",
    # El aseo del repositorio corre a diario: sus unidades de
    # systemd de usuario se versionan aquí, junto a lo que ejecutan.
    "systemd",
    # Greptile busca su configuración en la raíz y en ningún otro sitio: movida a un
    # punto-directorio deja de revisar, su check obligatorio no se pronuncia y el PR se
    # queda cerrado sin que nada lo explique. Se queda aquí por eso, no por descuido.
    "greptile.json",
    # La licencia se lee donde la busca quien la busca: GitHub sólo la detecta en la raíz
    # —y con ella el programa open source de Greptile—, así que subirla a `docs/` sería
    # esconderla. No es código: dice qué se puede hacer con lo que sí lo es.
    "LICENSE",
    # Un artefacto de un tercero que el motor sirve **parcheado** (ADR 0029): su fuente,
    # su receta de construcción y sus huellas. No vive dentro del motor porque no es
    # motor —no converge nada— ni dentro de un laboratorio, porque no es de uno solo.
    "parches",
}
MOTOR_PERMITIDO = {
    "playbooks", "tasks", "filter_plugins", "tools", "tests",
    # Lo único del motor que NO se ejecuta por el API: el guion que una persona con
    # root lanza UNA vez en un nodo recién instalado para darle al puente de gestión la
    # dirección y el NAT que el API no sabe ponerle. No es una sexta vía —el motor no lo
    # llama— y por eso vive aquí, junto a lo que prepara, y no en un laboratorio.
    "instalacion",
}


def comprobar_estructura() -> list[str]:
    """Cada carpeta tiene un solo dueño: el motor, los laboratorios o la ejecución.

    Sin esta frontera, un fichero de configuración acaba en el sitio equivocado y
    nadie sabe si es del motor o de un laboratorio concreto. La raíz sólo guarda el
    punto de entrada, la configuración del sitio y la documentación.
    """
    errores = []
    for ruta in sorted(RAIZ.iterdir()):
        if ruta.name.startswith(".") or ruta.name in RAIZ_PERMITIDA:
            continue
        errores.append(f"{ruta.name}: no está en la estructura declarada (README.md §Estructura)")

    for ruta in sorted(MOTOR.iterdir()):
        if ruta.name.startswith(".") or ruta.name in MOTOR_PERMITIDO:
            continue
        errores.append(f"deployment_engine/{ruta.name}: el motor sólo tiene "
                       f"{', '.join(sorted(MOTOR_PERMITIDO))}")

    for carpeta in sorted((RAIZ / "labs").iterdir()):
        if not carpeta.is_dir():
            errores.append(f"labs/{carpeta.name}: no es una carpeta de laboratorio")
            continue
        # La declaración, su página, sus dibujos y sus informes: nada más. Un dibujo se llama
        # como su laboratorio y dice qué enseña (`<lab>-topologia.svg`); la página lo enseña con
        # una imagen que apunta a él y nunca con el SVG escrito dentro, porque GitHub no
        # pinta SVG en línea: la página se abriría sin dibujo justo donde se lee. Un informe
        # que se guarda en el repo se llama igual —como su laboratorio— y dice lo que mide
        # (`<lab>-pentest-interno.md`): así la carpeta sigue teniendo un solo dueño y ningún
        # fichero suelto se cuela por no tener nombre.
        permitidos = {f"{carpeta.name}.yml", f"{carpeta.name}.md"}
        for dentro in sorted(carpeta.iterdir()):
            dibujo = (dentro.name.startswith(f"{carpeta.name}-")
                      and dentro.suffix == ".svg" and dentro.is_file())
            informe = (dentro.name.startswith(f"{carpeta.name}-")
                       and dentro.suffix == ".md" and dentro.is_file())
            if dentro.name not in permitidos and not dibujo and not informe:
                errores.append(f"labs/{carpeta.name}/{dentro.name}: un laboratorio sólo "
                               f"declara {carpeta.name}.yml, su {carpeta.name}.md, sus "
                               f"dibujos {carpeta.name}-*.svg y sus informes {carpeta.name}-*.md")
        pagina = carpeta / f"{carpeta.name}.md"
        if pagina.exists():
            # Y lo que la página enseña existe: una imagen que apunta a un dibujo que
            # falta deja un hueco en el navegador y nadie se entera leyendo el Markdown.
            for dibujo in re.findall(r"!\[[^\]]*\]\(([^)]+\.svg)\)", pagina.read_text()):
                if not (carpeta / dibujo).exists():
                    errores.append(f"labs/{carpeta.name}/{pagina.name}: enseña {dibujo}, "
                                   f"que no existe")
        if not (carpeta / f"{carpeta.name}.yml").exists():
            errores.append(f"labs/{carpeta.name}: falta {carpeta.name}.yml")

    for ruta in sorted(RAIZ.rglob("logs")):
        relativa = ruta.relative_to(RAIZ)
        if not ruta.is_dir() or any(parte.startswith(".") for parte in relativa.parts):
            continue
        if relativa.parts[:1] != ("logs",):
            errores.append(f"{relativa}: los informes van a logs/, no dentro "
                           f"del motor ni de un laboratorio")
    return errores


def cargar_entorno():
    return yaml.load((RAIZ / "netlabs.yml").open(), Loader=_SinDuplicados)


def laboratorios():
    resultado = {}
    for ruta in sorted((RAIZ / "labs").glob("*/*.yml")):
        with ruta.open() as fichero:
            resultado[ruta.parent.name] = (ruta, yaml.load(fichero, Loader=_SinDuplicados))
    return resultado


def comprobar_declaraciones(env) -> list[str]:
    errores = []
    labs = laboratorios()
    for nombre, (ruta, lab) in labs.items():
        if lab.get("lab") != nombre:
            errores.append(f"{ruta.relative_to(RAIZ)}: el fichero está en labs/{nombre}/ "
                           f"pero declara lab: {lab.get('lab')!r}")
            continue
        try:
            identity.validate(lab, env)
        except identity.LabError as exc:
            errores.append(f"{ruta.relative_to(RAIZ)}: {exc}")
    return errores


def comprobar_espacios(env) -> list[str]:
    """Ni dos laboratorios ni el entorno pueden compartir espacio de direcciones.

    Las redes del entorno —la de gestión y la salida a la red pública— no son de nadie
    y están siempre en pie: un laboratorio que declare una red que las toque no está
    declarando un laboratorio, está rompiendo el camino por el que se le mira.
    """
    errores = []
    vistos = {}
    # La puerta del puente de gestión es la que reciben los invitados: si no cae dentro
    # del espacio (o es la dirección de red o la de difusión), el puente no puede ser su
    # salida. Se dice aquí —sin hipervisor— y no cuando `apply --site` ya va a escribir.
    try:
        identity.puerta_de_gestion(env["management"])
    except identity.LabError as exc:
        errores.append(f"netlabs.yml: {exc}")
    del_entorno = {"la red de gestión": [ipaddress.ip_network(env["management"]["address_space"])]}
    if env.get("salida"):
        del_entorno["la salida a la red pública"] = [
            ipaddress.ip_network(env["salida"]["address_space"])]
    for nombre, (ruta, lab) in laboratorios().items():
        # Las redes internas del laboratorio: sus espacios y sus redes que no son salida.
        internos = (list(lab.get("address_spaces") or [])
                    + [n["address"] for n in lab.get("networks") or [] if not n.get("exit")])
        # Las salidas a la red pública: no son redes del laboratorio —caer dentro del
        # espacio de salida del entorno es justo lo que se les pide—, así que no se
        # comparan con el entorno. Pero sus direcciones SÍ viven juntas en el mismo
        # hipervisor: dos laboratorios no pueden elegir el mismo tramo y acabar con la
        # misma puerta en puentes distintos, o las respuestas saldrían por el puente
        # equivocado. Se comprueban entre laboratorios, como cualquier otra red.
        salidas = [n["address"] for n in lab.get("networks") or [] if n.get("exit")]
        for espacio in internos:
            red = ipaddress.ip_network(espacio, strict=False)
            for cual, suyas in del_entorno.items():
                for suya in suyas:
                    if red.overlaps(suya):
                        errores.append(f"{ruta.relative_to(RAIZ)}: {red} pisa {cual} ({suya})")
        for espacio in internos + salidas:
            red = ipaddress.ip_network(espacio, strict=False)
            for otro, otras in vistos.items():
                for otra_red in otras:
                    if otro != nombre and red.overlaps(otra_red):
                        errores.append(f"{ruta.relative_to(RAIZ)}: {red} se pisa con el "
                                       f"de '{otro}' ({otra_red})")
            vistos.setdefault(nombre, []).append(red)
    return errores


RESOLUTOR = re.compile(r"^\s*nameserver\s+(\S+)", re.MULTILINE)


def _resolutores_declarados(node: dict) -> list[tuple[str, str]]:
    """Las direcciones que un nodo escribe como resolutor, con el fichero donde van.

    Un host estático no aprende el resolutor por DHCP: lo escribe a mano, y por eso es
    el único número de un laboratorio que nadie deriva. Se lee lo que el fichero dice
    escribir —no una clave nueva del vocabulario que ningún laboratorio usa—, porque el
    error está justo ahí: en el texto que alguien copió de otro laboratorio.
    """
    encontrados = []
    for fichero in (node.get("configure") or {}).get("files") or []:
        if not isinstance(fichero, dict):
            continue
        for direccion in RESOLUTOR.findall(str(fichero.get("content") or "")):
            encontrados.append((str(fichero.get("path") or "?"), direccion))
    return encontrados


def comprobar_resolutores(env) -> list[str]:
    """Un resolutor escrito a mano tiene que ser la puerta de una red de su nodo.

    Es el número que se equivoca quien copia un laboratorio de otro: apuntado a una
    dirección que ningún equipo del laboratorio tiene, el host no resuelve y la avería
    se lee tres capas más abajo como «no hay salida». Una dirección fuera de los
    espacios del laboratorio se deja en paz: entonces no es del laboratorio —es de la
    salida, que es del sitio—, y `comprobar_espacios` ya vigila que nadie la pise.
    """
    errores = []
    for _, (ruta, crudo) in laboratorios().items():
        try:
            lab = identity.normalizar(crudo)
            espacios = [ipaddress.ip_network(e) for e in lab.get("address_spaces") or []]
        except (identity.LabError, ValueError):
            # Un laboratorio que no se puede leer ya lo cuenta `comprobar_declaraciones`;
            # repetirlo aquí sólo añadiría un segundo mensaje para el mismo fallo.
            continue
        for node in lab.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            resolutores = _resolutores_declarados(node)
            if not resolutores:
                continue
            try:
                puertas = {identity._gateway_for(lab, red)
                           for _, red in identity.patas_declaradas(node)}
            except (identity.LabError, KeyError):
                continue
            for camino, direccion in resolutores:
                try:
                    escrita = ipaddress.ip_address(direccion)
                except ValueError:
                    errores.append(f"{ruta.relative_to(RAIZ)}: {node.get('role')!r} escribe en "
                                   f"{camino} el resolutor {direccion!r}, que no es una dirección")
                    continue
                if not any(escrita in espacio for espacio in espacios):
                    continue
                if str(escrita) not in puertas:
                    errores.append(
                        f"{ruta.relative_to(RAIZ)}: {node.get('role')!r} resuelve contra "
                        f"{direccion} ({camino}), que no es la puerta de ninguna de sus redes "
                        f"({', '.join(sorted(puertas)) or 'ninguna'}): la consulta no llega")
    return errores


def comprobar_letras(env) -> list[str]:
    """Dos laboratorios no pueden compartir letra: la letra va dentro del nombre de cada cable.

    Un cable se llama por la letra del laboratorio y sus dos puntas (`c_rte1p1_swc1p1`),
    y el pool de Proxmox se llama como el laboratorio. Si dos laboratorios comparten
    letra comparten nombre de cable y de pool, y el segundo `apply` se encuentra
    puentes ajenos con el suyo. La letra es la única defensa contra eso, así que se
    comprueba aquí.
    """
    errores = []
    vistos = {}
    for nombre, (ruta, lab) in laboratorios().items():
        # El nombre tiene que ser una cadena antes de mirarle la primera letra: un `lab: 4`
        # o `lab: [a_bootstrap]` es un nombre mal escrito, y tomarlo por una ruta de fichero
        # o un índice hacía fallar la comprobación consigo misma —una lista no tiene
        # `[:1]`— en vez de decir el error. Un YAML se escribe a mano y esto no se negocia.
        valor = lab.get("lab")
        if not isinstance(valor, str):
            errores.append(f"{ruta.relative_to(RAIZ)}: el nombre del laboratorio "
                           f"{valor!r} ({type(valor).__name__}) no es una cadena")
            continue
        letra = valor[:1]
        if not re.fullmatch(r"[a-z]", letra):
            errores.append(f"{ruta.relative_to(RAIZ)}: el nombre del laboratorio "
                           f"{valor!r} no empieza por una letra de la a a la z")
            continue
        if letra in vistos:
            errores.append(
                f"{ruta.relative_to(RAIZ)}: la letra {letra!r} ya la usa '{vistos[letra]}'; "
                "dos laboratorios con la misma letra comparten nombres de cable y de pool"
            )
        else:
            vistos[letra] = nombre
    return errores


def comprobar_documentacion(env) -> list[str]:
    errores = []
    for nombre, (ruta, lab) in laboratorios().items():
        pagina = ruta.parent / f"{nombre}.md"
        if not pagina.exists():
            errores.append(f"labs/{nombre}/: falta {pagina.relative_to(RAIZ)}")
            continue
        texto = pagina.read_text()
        if identity.DOC_BEGIN not in texto or identity.DOC_END not in texto:
            errores.append(f"{pagina.relative_to(RAIZ)}: faltan las marcas de la región generada")
            continue
        generado = identity.render_docs(lab, env)
        dentro = texto.split(identity.DOC_BEGIN, 1)[1].split(identity.DOC_END, 1)[0]
        esperado = generado.split(identity.DOC_BEGIN, 1)[1].split(identity.DOC_END, 1)[0]
        if dentro.strip() != esperado.strip():
            errores.append(f"{pagina.relative_to(RAIZ)}: la tabla generada no coincide con la "
                           "declaración (ejecuta `./netlabs docs`)")
    return errores


DIR_DECISIONES = RAIZ / "docs" / "decisiones"
# El número del ADR es el prefijo del nombre: `NNNN-titulo-en-minusculas.md`. Se exige
# que la tirada inicial de dígitos sea de cuatro y vaya pegada a un guion; cualquier
# otra cosa (un `README`, una nota sin número) no es un ADR.
PREFIJO_ADR = re.compile(r"^(\d{4})-")
PRINCIPIO_NUMERICO = re.compile(r"^(\d+)")


def comprobar_decisiones() -> list[str]:
    """Dos ADR no pueden compartir número: el número es por lo que se citan.

    Los ADR se referencian por su número (`docs/decisiones/0022`) en el diseño, en los
    comentarios y entre ellos. Dos ficheros con el mismo número hacen que una cita no
    diga a cuál se refiere —y al mezclar dos ramas que reservaron el mismo número, la
    colisión entra sin ruido—. Esta comprobación mira el árbol que tiene delante: no
    previene el choque (en la rama que añade un ADR solo no hay duplicado), lo detecta
    en cuanto los dos están juntos. Bloquea el árbol antes de que la cita ambigua se
    propague.

    Criterio para lo que no es un ADR: un fichero que **no** empieza por un número
    (`README.md`, una nota suelta) se ignora —no es un ADR y no se le pide nada—. Un
    fichero que **sí** empieza por dígitos pero cuyo prefijo no es `NNNN-` (cuatro
    dígitos y un guion: `29-titulo.md`, `20261-titulo.md`) se avisa como prefijo mal
    formado: en el directorio de ADR eso casi siempre es un número mal escrito, y
    callarlo lo escondería. Ese número mal formado **también cuenta para la colisión**:
    `29-titulo.md` y `0029-otro.md` son el mismo número y chocan igual, así que quien
    corrija el prefijo debe ver las dos cosas a la vez —el formato y el choque— en lugar
    de descubrir la colisión en una segunda ejecución.
    """
    errores = []
    if not DIR_DECISIONES.is_dir():
        return errores
    por_numero: dict[int, list[str]] = {}
    for ruta in sorted(DIR_DECISIONES.iterdir()):
        if not ruta.is_file() or ruta.suffix != ".md":
            continue
        inicio = PRINCIPIO_NUMERICO.match(ruta.name)
        if not inicio:
            continue
        if not PREFIJO_ADR.match(ruta.name):
            errores.append(f"docs/decisiones/{ruta.name}: el número de un ADR es el "
                           f"prefijo NNNN- (cuatro dígitos y un guion)")
        # Se agrupa por el VALOR del número, no por su texto: `0029` y `29` son el
        # mismo número y chocarían igual al citarlo. Un prefijo mal formado (`29-`) se
        # avisa arriba pero no se descarta: su número cuenta igual para la colisión.
        por_numero.setdefault(int(inicio.group(1)), []).append(ruta.name)
    for numero, ficheros in sorted(por_numero.items()):
        if len(ficheros) > 1:
            errores.append(f"docs/decisiones/: el número {numero:04d} está en "
                           f"{len(ficheros)} ficheros ({', '.join(ficheros)}); "
                           f"renumera todos menos uno")
    return errores


def comprobar_pureza(env) -> list[str]:
    """El motor no puede mencionar nada de un laboratorio concreto: si lo hace, es un bug
    aunque funcione, porque el siguiente laboratorio lo hereda.

    La excepción es el vocabulario del **sitio**: el invitado de gestión y su pool se
    declaran en `netlabs.yml`, no en un laboratorio, y el motor sí habla con el servicio
    que observa el sitio (la quinta vía, `tasks/netxms.yml`). Que el laboratorio de control
    adopte ese invitado como su nodo no lo convierte en palabra de ese laboratorio; si un
    laboratorio lo reusara para otra cosa, su declaración y la del sitio discreparían y lo
    diría `comprobar_declaraciones`, no esto.
    """
    del_sitio = {env["management"]["guest"], env["management"]["pool"]}
    errores = []
    for nombre, (ruta, lab) in laboratorios().items():
        vocabulario = {nombre}
        vocabulario |= {n["role"] for n in lab.get("nodes") or []}
        vocabulario |= {n["name"] for n in lab.get("networks") or []}
        vocabulario |= set(lab.get("address_spaces") or [])
        vocabulario |= {n["address"] for n in lab.get("networks") or []}
        vocabulario -= del_sitio
        for fichero in sorted(MOTOR.rglob("*")):
            if not fichero.is_file() or fichero.suffix not in (".py", ".yml", ".yaml", ".j2"):
                continue
            # Las pruebas se inventan un laboratorio a propósito: su vocabulario es
            # un fixture, no una referencia. La pureza se mide en el motor.
            if "tests" in fichero.relative_to(MOTOR).parts:
                continue
            texto = fichero.read_text(errors="replace")
            # El nombre del laboratorio puede ser una palabra corriente (la palabra uno
            # es un artículo): se busca donde de verdad aparecería una referencia —
            # una ruta, una marca o un valor entrecomillado —, no como palabra suelta.
            nombre_del_lab = nombre
            for patron in (rf"labs/{re.escape(nombre_del_lab)}\b",
                           rf"lab={re.escape(nombre_del_lab)}\b",
                           rf"lab:\s*{re.escape(nombre_del_lab)}\b",
                           rf"['\"]{re.escape(nombre_del_lab)}['\"]"):
                if re.search(patron, texto):
                    errores.append(f"{fichero.relative_to(RAIZ)}: menciona {nombre_del_lab!r}, que es "
                                   f"de un laboratorio concreto (labs/{nombre})")
                    break
            for palabra in sorted(vocabulario - {nombre_del_lab}):
                # Un nombre de dos letras coincide con media lengua castellana (la palabra uno es un artículo). Los CIDR y las direcciones, que son lo que de verdad
                # distingue, se comprueban siempre.
                if len(palabra) < 3:
                    continue
                if re.search(rf"(?<![\w.-]){re.escape(palabra)}(?![\w-])", texto):
                    errores.append(f"{fichero.relative_to(RAIZ)}: menciona {palabra!r}, que es "
                                   f"de un laboratorio concreto (labs/{nombre})")
    return errores


def comprobar_enlaces() -> list[str]:
    errores = []
    patron = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    for ruta in sorted(RAIZ.rglob("*.md")):
        if any(parte in IGNORAR for parte in ruta.parts):
            continue
        for destino in patron.findall(ruta.read_text()):
            if destino.startswith(("http://", "https://", "#", "mailto:")):
                continue
            limpio = destino.split("#", 1)[0]
            if not (ruta.parent / limpio).exists():
                errores.append(f"{ruta.relative_to(RAIZ)}: el enlace {destino!r} no lleva a ningún sitio")
    return errores


def comprobar_pruebas() -> list[str]:
    carga = unittest.defaultTestLoader.discover(str(RAIZ / "deployment_engine" / "tests"))
    resultado = unittest.TextTestRunner(verbosity=0, stream=open("/dev/null", "w")).run(carga)
    if resultado.wasSuccessful():
        return []
    fallos = [str(t[0]) for t in resultado.failures + resultado.errors]
    return [f"pruebas: {f}" for f in fallos]


def comprobar_yamllint() -> list[str]:
    """Si yamllint está instalado, sus reglas también cuentan. Si no, se dice y se sigue:
    la comprobación que no depende de él ya se hizo arriba."""
    if not _hay("yamllint"):
        print("nota: yamllint no está instalado; se omite el estilo (el YAML ya se validó).")
        return []
    proceso = subprocess.run(
        ["yamllint", "-f", "parsable", str(RAIZ / "netlabs.yml"),
         str(RAIZ / "deployment_engine"), str(RAIZ / "labs")],
        capture_output=True, text=True,
    )
    return [linea for linea in proceso.stdout.splitlines() if linea.strip()]


def _hay(programa: str) -> bool:
    from shutil import which

    return which(programa) is not None


def comprobar_aseo() -> list[str]:
    """Avisos del aseo local. No son fallos: en CI un clon no tiene worktrees.

    Un worktree de más o una rama ya fusionada que sigue ahí no rompen nada, pero
    son el síntoma de un agente que se fue sin recoger. Se dicen en voz alta para
    que se arreglen con `./netlabs limpia`, no para cerrar un PR.
    """
    import aseo

    sobrantes, viejas = aseo.sobrantes()
    avisos = []
    if sobrantes:
        avisos.append(f"{len(sobrantes)} worktree(s) además del principal: "
                      + ", ".join(sobrantes))
    if viejas:
        avisos.append(f"{len(viejas)} rama(s) ya fusionadas que siguen ahí: "
                      + ", ".join(viejas))
    return avisos


def ejecutar() -> int:
    env = cargar_entorno()
    comprobaciones = [
        ("estructura del repositorio", comprobar_estructura),
        ("YAML válido y sin claves duplicadas", lambda: comprobar_yaml()),
        ("declaraciones del vocabulario cerrado", lambda: comprobar_declaraciones(env)),
        ("espacios de direcciones disjuntos", lambda: comprobar_espacios(env)),
        ("resolutores escritos a mano", lambda: comprobar_resolutores(env)),
        ("letras de laboratorio distintas", lambda: comprobar_letras(env)),
        ("documentación generada al día", lambda: comprobar_documentacion(env)),
        ("números de ADR sin repetir", comprobar_decisiones),
        ("el motor no conoce ningún laboratorio", lambda: comprobar_pureza(env)),
        ("enlaces de la documentación", comprobar_enlaces),
        ("pruebas de la capa pura", comprobar_pruebas),
        ("estilo YAML (yamllint, si está)", comprobar_yamllint),
    ]
    errores = []
    for nombre, comprobacion in comprobaciones:
        fallos = comprobacion()
        if fallos:
            print(f"FALLA  {nombre}")
            errores += fallos
        else:
            print(f"ok     {nombre}")
    # El aseo no cierra el check: sólo avisa. Se imprime después para que el lector
    # vea que el repositorio está verde y, aparte, qué dejó un agente atrás.
    avisos = comprobar_aseo()
    for aviso in avisos:
        print(f"AVISO  aseo local: {aviso}")
    if avisos:
        print("       (no es un fallo; se arregla con `./netlabs limpia`)")
    if errores:
        print("\n" + "\n".join(f"  - {error}" for error in errores))
        return 1
    print("\nnetlabs check: en verde")
    return 0


if __name__ == "__main__":
    sys.exit(ejecutar())
