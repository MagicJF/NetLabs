# PROPÓSITO:   el barrido acotado del plano de gestión: qué direcciones pudo haber dado
#              el sitio, cuáles contestan y qué dice de ellas la ficha y la vista. Es un
#              contraste a demanda y de sólo lectura; no borra ni escribe nada.
# INVARIANTES: se recorren sólo las direcciones que salen de un vmid del rango declarado
#              en `netlabs.yml` (`vmids.min..vmids.max`), no el /16 entero: el sitio no
#              reparte direcciones, las deriva de un identificador, y fuera de ese rango
#              no hay invitado que pueda tener una (docs/diseno.md §3.3).
#              Ninguna función habla con la red: se prueban con casos inventados.
#              Lo que no se puede derivar no se inventa: un nodo final sin dirección fija
#              no entra en el contraste, y sin la vista la marca queda «desconocida», no
#              «falsa».
# LÍMITES:     no decide qué hacer con un hallazgo. Un equipo sin declarar se nombra y se
#              deja; retirarlo es de una persona, no del motor (ADR 0020, ADR 0048).
# VER:         docs/decisiones/0048-el-barrido-acotado-del-plano-de-gestion.md;
#              docs/diseno.md §7.1; deployment_engine/tests/test_barrido.py

from __future__ import annotations

import ipaddress
import re

import identity

# El ritmo del barrido. No son números de un laboratorio: son el trato entre lo que tarda
# un /16 derivado del rango de vmids y lo que se acepta esperar delante de una consola.
# El tope global manda sobre la suma de las tandas: si se agota, el motor lo dice y no da
# verde, aunque las tandas que sí corrieron hayan ido bien.
PARALELO = 32
LOTE = 1000
TOPE_SEGUNDOS = 600

# Lo que imprime el sondeo por cada dirección visitada, contestara o no. Sin la línea de
# la que no contesta no se puede distinguir «se miró y calló» de «no se llegó a mirar»,
# y un corte del tope convertiría lo no visitado en un «no responde» falso.
_SONDEO = re.compile(r"^([RN]):(\d{1,3}(?:\.\d{1,3}){3})$")


def tope_de_tanda(cuantas: int, paralelo: int = PARALELO,
                  restante: int | None = None) -> int:
    """Los segundos que se le dan a una tanda: su tamaño acotado por el reloj global.

    El tope de una tanda sale de `n / paralelo` segundos en el peor caso más un margen
    para arrancar `xargs`. Si el tope global está a punto de agotarse, ese número manda:
    una tanda lanzada al final no puede vivir más que el tiempo que le queda al barrido.
    El suelo es 1 s y no 0: `timeout 0` desactiva el tope en vez de agotarlo, y quien
    llama ni siquiera lanza una tanda con el reloj agotado.
    """
    natural = (int(cuantas) + max(1, int(paralelo)) - 1) // max(1, int(paralelo)) + 15
    if restante is None:
        return natural
    return max(1, min(natural, int(restante)))


def sondeos_de(lineas) -> dict:
    """Separa lo que contestó de lo que sólo se llegó a mirar.

    El sondeo imprime una línea por dirección visitada —`R:<dirección>` si contestó,
    `N:<dirección>` si calló—. Cuando el tope corta la tanda a medias, las líneas que ya
    salieron siguen valiendo: las respuestas se conservan y las direcciones visitadas se
    registran, de modo que las demás quedan «sin juzgar» en vez de contarse como calladas.
    Una línea partida por el corte no casa con el patrón y se descarta: no se inventa una
    dirección a partir de un fragmento.
    """
    responden, sondeadas = set(), set()
    for linea in lineas or []:
        casado = _SONDEO.match(str(linea).strip())
        if not casado:
            continue
        clase, address = casado.groups()
        sondeadas.add(address)
        if clase == "R":
            responden.add(address)
    orden = lambda direcciones: sorted(direcciones, key=ipaddress.ip_address)  # noqa: E731
    return {"responden": orden(responden), "sondeadas": orden(sondeadas)}


def servicio_del_sitio(env: dict, vista) -> set[str]:
    """Las direcciones de la vista que son el servicio de gestión del sitio.

    El invitado de gestión no es de ningún laboratorio: lo nombra el sitio
    (`netlabs.yml` → `management.guest`) y nunca llevó la marca del motor, así que su
    falta de marca no es un hallazgo. Cuando se barre un laboratorio normal su plan no
    lo declara, y sin esta exclusión el propio servidor de la vista se contaría a la vez
    como «contesta y no está declarado» y como «existe sin la marca». Se identifica por
    el nombre que el sitio le da, no por una dirección escrita en el motor.
    """
    nombre = str((env.get("management") or {}).get("guest") or "").strip()
    if not nombre:
        return set()
    return {
        str(ficha.get("address"))
        for ficha in vista or []
        if str(ficha.get("name") or "").strip() == nombre
        and ficha.get("marked") is not True
    }


def candidatos(env: dict) -> list[str]:
    """Las direcciones que el sitio pudo haber dado, una por vmid de su rango.

    El plano de gestión es un /16 —65 536 direcciones—, pero el sitio no reparte
    direcciones: la de cada equipo es una función de su vmid (`identity.derive_management`).
    Un invitado de este motor sólo puede tener un vmid del rango declarado en
    `netlabs.yml`, así que recorrer los 65 536 sería multiplicar por seis el trabajo para
    visitar direcciones que ningún equipo del sitio puede ocupar. Se recorre el rango, con
    sus dos bordes, y nada más: eso es el acotamiento del barrido.

    Un vmid del rango que no cabe en el /16 —el rango puede declararse más alto que el
    plano— se salta en vez de reventar: no tiene dirección derivada que sondear. El plano
    mal declarado no se salta: `derive_management` lo rechaza y el barrido no empieza.
    """
    bajo = int(env["vmids"]["min"])
    alto = int(env["vmids"]["max"])
    espacio = env["management"]["address_space"]
    return [str(identity.derive_management(vmid, espacio))
            for vmid in range(bajo, alto + 1)
            if identity.cabe_management(vmid, espacio)]


def declarados_de(plan: dict, env: dict) -> list[dict]:
    """Los nodos de la ficha que el barrido del plano de gestión puede encontrarse.

    Sólo entra lo que tiene una dirección **en el plano de gestión**: un equipo de red
    (su pata OOB, derivada del vmid) o el invitado de control. Un nodo final con dirección
    fija vive en la red de su laboratorio, no en la OOB —no tiene pata de gestión—, así
    que este barrido no puede verlo y no se declara aquí: meterlo daría un «no responde»
    que no significa nada. Un nodo final que pide DHCP sin reserva no tiene dirección que
    contrastar, y por eso tampoco aparece: `netxms_address` es nulo y no se inventa.

    El invitado de control se marca con `servicio`: no lo registra el motor como a un
    equipo del laboratorio, así que no lleva la marca `netlabs lab=…` y su ausencia de
    marca no es un hallazgo (ADR 0020 midió esos objetos sin marca y son del sitio).
    """
    red = ipaddress.ip_network(env["management"]["address_space"], strict=False)
    salida = []
    vistos = set()
    for nodo in plan.get("nodes") or []:
        # `mgmt_address` es la pata de gestión del equipo de red; `netxms_address` es la
        # dirección con la que la vista registra un nodo final, que puede ser fija. Las
        # dos se miran y el plano decide: lo que no cae en el /16 no lo ve este barrido.
        address = nodo.get("mgmt_address") or nodo.get("netxms_address")
        if not address:
            continue
        try:
            direccion = ipaddress.ip_address(str(address).split("/", 1)[0])
        except ValueError:
            continue
        if direccion not in red or str(direccion) in vistos:
            continue
        vistos.add(str(direccion))
        entrada = {
            "role": nodo.get("role"),
            "name": nodo.get("name") or nodo.get("role"),
            "address": str(direccion),
        }
        if nodo.get("control"):
            entrada["servicio"] = True
        salida.append(entrada)
    return sorted(salida, key=lambda d: ipaddress.ip_address(d["address"]))


def encontrados_de(respuestas, vista, declarados, servicio=None) -> list[dict]:
    """Reúne lo que respondió y lo que la vista conoce en una sola lista de hallazgos.

    `respuestas` son direcciones que contestaron al sondeo; `vista` son las fichas que la
    vista tiene dentro del plano, con su nombre y si llevan la marca del motor. Una
    dirección que contesta pero la vista no conoce queda con `name` y `marked` nulos:
    «no se sabe» no es «no tiene marca», y confundirlos convertiría todo invitado recién
    arrancado en un hallazgo.

    `servicio` son las direcciones del servicio de gestión del sitio
    (`servicio_del_sitio`): se marcan para que el contraste sepa que son del sitio y no
    del laboratorio barrido, aunque éste no las declare.

    `declared` se calcula aquí desde `declarados`, no se copia de `vista`: una sola
    verdad sobre lo que la ficha declara.
    """
    declaradas = {d["address"] for d in declarados or []}
    del_sitio = {str(address) for address in servicio or []}
    por_direccion = {}
    for ficha in vista or []:
        address = ficha.get("address")
        if address:
            por_direccion[str(address)] = ficha
    salida = []
    vistas = set()
    for address in respuestas or []:
        address = str(address)
        ficha = por_direccion.get(address) or {}
        entrada = {
            "address": address,
            "name": ficha.get("name"),
            "marked": ficha.get("marked"),
            "lab": ficha.get("lab"),
            "declared": address in declaradas,
            "responde": True,
        }
        if address in del_sitio:
            entrada["servicio"] = True
        salida.append(entrada)
        vistas.add(address)
    for address, ficha in por_direccion.items():
        if address in vistas:
            continue
        entrada = {
            "address": address,
            "name": ficha.get("name"),
            "marked": ficha.get("marked"),
            "lab": ficha.get("lab"),
            "declared": address in declaradas,
            "responde": False,
        }
        if address in del_sitio:
            entrada["servicio"] = True
        salida.append(entrada)
    return sorted(salida, key=lambda e: ipaddress.ip_address(e["address"]))


def contrasta(declarados, encontrados, sondeadas=None, candidatas=None) -> dict:
    """Las cuatro cuentas del contraste, separadas y con nombre.

    (a) `sin_declarar`: contesta y la ficha no lo declara. Es el equipo que apareció sin
        que nadie lo pidiera —o el resto de otro laboratorio, que también es ajeno—.
    (b) `nombres_repetidos`: dos equipos que contestan con el mismo nombre. La vista los
        confunde entre sí, y una terminal abierta desde la consola puede ir al equivocado.
    (c) `sin_marca`: existe y no lleva la marca `netlabs lab=…` del motor. Lo que es del
        sitio —el servicio de gestión, lo declare o no el laboratorio barrido— se excluye:
        nunca la llevó y no es un hallazgo. `marked` nulo (la vista no se pudo leer) no
        cuenta como falso.
    (d) `no_responde`: la ficha lo declara, se sondeó y el sondeo no lo oyó. Un invitado
        apagado o roto, no un equipo de más.

    `sondeadas` y `candidatas` separan lo que no se puede juzgar de lo que sí. Una
    dirección declarada fuera del rango de vmids (`candidatas`) no se sondeó porque el
    acotamiento la dejó fuera —el plan conserva un invitado que ya existía aunque el rango
    se haya movido—: se nombra en `fuera_de_rango`. Una dirección del rango que no llegó a
    sondearse —el tope cortó la tanda— queda en `sin_juzgar`. Ninguna de las dos es «no
    responde»: no haber mirado no es haber oído silencio. Sin `sondeadas` se supone que
    todo lo declarado se miró (el caso de las pruebas y de un barrido completo).

    Las cuentas se solapan a propósito: un equipo sin declarar puede estar además sin
    marca, y las dos cosas se dicen. Mezclarlas en un solo número escondería cuál de las
    dos falta. Lo declarado se calcula aquí desde `declarados`, no se copia de cada
    hallazgo: una sola verdad sobre lo que la ficha pide.
    """
    declaradas = {d["address"]: d for d in declarados or []}
    servicios = {d["address"] for d in declarados or [] if d.get("servicio")}
    servicios |= {e["address"] for e in encontrados or [] if e.get("servicio")}
    alcance = None if candidatas is None else {str(a) for a in candidatas}
    miradas = None if sondeadas is None else {str(a) for a in sondeadas}
    responden = [e for e in encontrados or [] if e.get("responde", True)]
    respondidas = {e["address"] for e in responden}

    sin_declarar = [
        {"address": e["address"], "name": e.get("name"), "lab": e.get("lab")}
        for e in responden
        if e["address"] not in declaradas and e["address"] not in servicios
    ]

    por_nombre = {}
    for entrada in responden:
        nombre = (entrada.get("name") or "").strip()
        if nombre:
            por_nombre.setdefault(nombre, []).append(entrada["address"])
    nombres_repetidos = [
        {"name": nombre, "addresses": sorted(direcciones, key=ipaddress.ip_address)}
        for nombre, direcciones in sorted(por_nombre.items()) if len(direcciones) > 1
    ]

    sin_marca = [
        {"address": e["address"], "name": e.get("name")}
        for e in encontrados or []
        if e.get("marked") is False and e["address"] not in servicios
    ]

    no_responde, fuera_de_rango, sin_juzgar = [], [], []
    for d in declarados or []:
        address = d["address"]
        if address in respondidas:
            continue
        entrada = {"role": d.get("role"), "name": d.get("name"), "address": address}
        if alcance is not None and address not in alcance:
            fuera_de_rango.append(entrada)
        elif miradas is not None and address not in miradas:
            sin_juzgar.append(entrada)
        else:
            no_responde.append(entrada)

    cuentas = {
        "sin_declarar": sin_declarar,
        "nombres_repetidos": nombres_repetidos,
        "sin_marca": sin_marca,
        "no_responde": no_responde,
    }
    return {
        **cuentas,
        "fuera_de_rango": fuera_de_rango,
        "sin_juzgar": sin_juzgar,
        "declarados": len(declarados or []),
        "encontrados": len(encontrados or []),
        "responden": len(responden),
        "hallazgos": sum(len(lista) for lista in cuentas.values()),
    }


def ids_de(censo) -> list[int]:
    """Los números de objeto de lo que devolvió el censo de la vista.

    El buscador contesta la lista o su envoltorio `{"objects": [...]}`, según la versión;
    se aceptan las dos formas y se piden una sola vez. Se filtran por clase `Node` en el
    propio buscador, así que aquí no se decide qué es un equipo.
    """
    objetos = censo.get("objects") if isinstance(censo, dict) else censo
    return sorted({int(o["id"]) for o in objetos or [] if o.get("id") is not None})


def vista_de(fichas, address_space: str) -> list[dict]:
    """Lo que la vista conoce dentro del plano de gestión, con nombre y marca.

    De la ficha se toman sólo tres cosas —dirección, nombre y si el comentario lleva la
    marca `netlabs lab=…`— porque lo demás incluye credenciales del equipo que este
    barrido no necesita y no debe pasear por un fichero temporal. Una ficha sin
    dirección no dice nada del plano y se salta; una dirección fuera del /16 es un equipo
    del laboratorio, no de la OOB, y tampoco entra.
    """
    red = ipaddress.ip_network(address_space, strict=False)
    if isinstance(fichas, dict):
        fichas = fichas.get("objects") or []
    salida = []
    for ficha in fichas or []:
        address = (ficha.get("ipAddress") or {}).get("address")
        if not address:
            continue
        try:
            direccion = ipaddress.ip_address(str(address))
        except ValueError:
            continue
        if direccion not in red:
            continue
        nombre = str(ficha.get("name") or "").strip()
        lab = identity.lab_from_comment(str(ficha.get("comments") or ""))
        salida.append({
            "address": str(direccion),
            "name": nombre or None,
            "marked": lab is not None,
            # El nombre del laboratorio de la marca no es un adorno: distingue «de otro
            # laboratorio del sitio» de «no lo ha creado nadie», que se leen distinto.
            "lab": lab,
        })
    return salida


def _nombre(entrada: dict) -> str:
    return entrada.get("name") or "sin nombre en la vista"


def _procedencia(entrada: dict) -> str:
    """De quién es lo que contesta sin estar declarado: la marca lo dice, si la hay."""
    lab = entrada.get("lab")
    return f" — lleva la marca de lab={lab}" if lab else ""


def formatea(informe: dict, *, espacio: str, vmid_min: int, vmid_max: int,
             candidatas: int, sondeadas: int, sin_sondear: bool | int = 0,
             cortado: bool = False, vista_error: str = "") -> str:
    """El informe en prosa, para la consola y para el registro.

    Dice en voz alta cuántas direcciones se sondearon y cuántas quedaron fuera si el tope
    se agotó: un barrido a medias que no lo dice se lee como un barrido limpio.
    """
    lineas = [
        f"Barrido acotado del plano de gestión ({espacio}), vmid {vmid_min}..{vmid_max}",
        f"  {candidatas} dirección(es) candidata(s): las que salen de un vmid del rango.",
        f"  sondeadas {sondeadas}; sin sondear {int(sin_sondear)}.",
    ]
    if cortado:
        lineas.append(
            "  AVISO: el tope de tiempo se agotó y el barrido quedó a medias; las "
            "direcciones que faltan no se han mirado y el contraste no puede darse por "
            "bueno."
        )
    if vista_error:
        lineas.append(
            f"  AVISO: no se pudo leer la vista ({vista_error}); los nombres de (a) y (b) "
            "y la marca de (c) no se pueden juzgar y no se cuentan como hallazgo."
        )
    lineas.append(
        f"  la ficha declara {informe.get('declarados', 0)} dirección(es) en el plano; "
        f"{informe.get('responden', 0)} de {informe.get('encontrados', 0)} "
        "dirección(es) conocida(s) contestan."
    )
    if informe.get("fuera_de_rango"):
        lineas.append(
            f"  {len(informe['fuera_de_rango'])} dirección(es) declarada(s) fuera del rango "
            "de vmids: no se han sondeado y no se juzgan (el plan conserva al invitado "
            "que ya existía)."
        )
    if informe.get("sin_juzgar"):
        lineas.append(
            f"  {len(informe['sin_juzgar'])} dirección(es) declarada(s) sin sondear: no se "
            "cuentan como «no responde» porque no se llegó a mirarlas."
        )

    titulos = (
        ("sin_declarar", "a) contesta y no está declarado"),
        ("nombres_repetidos", "b) contesta con un nombre repetido"),
        ("sin_marca", "c) existe sin la marca del motor"),
        ("no_responde", "d) declarado que no responde"),
    )
    for clave, titulo in titulos:
        hallazgos = informe.get(clave) or []
        lineas.append(f"\n{titulo}: {len(hallazgos)}")
        for hallazgo in hallazgos:
            if clave == "nombres_repetidos":
                lineas.append(
                    f"  - {hallazgo['name']} en {', '.join(hallazgo['addresses'])}"
                )
            elif clave == "no_responde":
                lineas.append(
                    f"  - {hallazgo.get('role') or _nombre(hallazgo)} "
                    f"({hallazgo['address']})"
                )
            else:
                lineas.append(
                    f"  - {_nombre(hallazgo)} ({hallazgo['address']})"
                    f"{_procedencia(hallazgo)}"
                )

    if informe.get("hallazgos") or cortado:
        lineas.append(
            "\nHay hallazgos o el barrido no terminó: el contraste NO da cero. "
            "No se ha borrado ni escrito nada."
        )
    elif vista_error:
        lineas.append(
            "\nLas cuentas que se pudieron mirar dan cero, pero (c) quedó sin juzgar por "
            "la vista: el contraste NO se puede dar por bueno."
        )
    else:
        lineas.append(
            "\nLas cuatro cuentas dan cero: lo que contestó está declarado, con nombre "
            "propio, con la marca del motor, y todo lo declarado que se miró responde."
        )
        if informe.get("fuera_de_rango") or informe.get("sin_juzgar"):
            lineas.append(
                "Lo que quedó fuera del alcance o sin sondear no se ha juzgado; no es un "
                "hallazgo, pero tampoco está certificado."
            )
    return "\n".join(lineas)
