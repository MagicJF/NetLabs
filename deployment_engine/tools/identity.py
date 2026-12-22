# PROPÓSITO:   la capa pura del motor. (mundo, declaración, entorno) -> plan.
#              No lee ficheros, no habla con la API y no guarda nada: dadas las
#              mismas entradas da la misma salida, y por eso se prueba sin hipervisor.
# INVARIANTES: ningún valor derivado (vmid, MAC, dirección de gestión) se escribe en
#              el repositorio; se re-derivan preguntando al hipervisor.
#              Un vmid ya usado en el clúster no se reutiliza nunca.
#              Un rol que ya existe en el pool del laboratorio conserva su vmid: sin
#              eso, el segundo `apply` no sería idempotente.
#              Lo que la declaración no dice se rechaza con un mensaje, nunca se
#              ignora en silencio.
# LÍMITES:     no sabe si un vmid está libre de verdad: se lo dice el mundo.
#              No crea nada: devuelve pasos; ejecutarlos es tarea de Ansible.
# VER:         docs/diseno.md §2, §5, §6; deployment_engine/tests/test_identity.py

from __future__ import annotations

import copy
import ipaddress
import re

from modelos import CATALOGO, EMULACION_MAX_BOCAS, TIPOS_DE_PUERTO, designador_de_boca

# Los tipos de nodo son un vocabulario cerrado; cada uno puede hacer una cosa.
# `network device` (router, switch) nace con la pata de gestión; `end node`
# (server, workstation) no la tiene y se llega a él por su router.
#
# El código de dos letras es la cabeza del nombre del equipo y la letra de función
# dice qué hace dentro de su tipo: un router de borde y uno de núcleo no se llaman
# igual porque no son lo mismo. La letra se valida contra esta tabla —una función
# que no existe no es un equipo, es una errata— y no se admite cualquier cosa.
TYPES = {
    "router": {"code": "rt", "guest": "qemu", "network_device": True, "routes": True,
               "functions": {"e": "borde", "c": "núcleo", "a": "acceso", "p": "proveedor",
                             "v": "concentrador de túneles"}},
    "firewall": {"code": "fw", "guest": "qemu", "network_device": True, "routes": True,
                 "functions": {"e": "borde", "i": "interior"}},
    "switch": {"code": "sw", "guest": "qemu", "network_device": True, "routes": False,
               "functions": {"c": "núcleo", "a": "acceso", "d": "distribución"}},
    "server": {"code": "sv", "guest": "lxc", "network_device": False, "routes": False,
               "functions": {"s": "servicio", "d": "datos", "w": "waf"}},
    "workstation": {"code": "ws", "guest": "lxc", "network_device": False, "routes": False,
                    "functions": {"p": "puesto"}},
    # Un nodo de control no vive en una topología: es el servicio persistente que
    # observa y abre el camino. Su única pata está en la red de gestión y su
    # dirección se deriva del vmid, igual que la del servicio de gestión. No es
    # un equipo de red ni un puesto: no tiene cables ni recibe DHCP, y se llama por
    # el nombre del servicio que declara el laboratorio, no por el patrón de un equipo.
    "control": {"code": "nx", "guest": "lxc", "network_device": False, "routes": False,
                "control": True, "functions": {}},
}

# El único secreto del sitio que un laboratorio puede nombrar para el administrador
# de un RouterOS: dice el nombre, nunca el valor. `converge.ros_clave` lo resuelve
# contra secrets.yml y falla si no está.
ROS_SECRET = "secrets.routeros_clave"
# La comunidad SNMP tampoco se escribe en el laboratorio: se nombra y se resuelve.
SNMP_SECRET = "secrets.snmp_comunidad"
# El P0 de la observabilidad (ADR 0019) deja atrás la comunidad v2c en claro. La
# identidad v3 tampoco la elige un laboratorio: se nombra UNA vez, en el entorno
# (`observabilidad.snmp`), y su valor vive en `secrets.yml`. Los protocolos son los que
# RouterOS 7.25 admite —medido contra un CHR desplegado, no deducido de la documentación:
# en mayúsculas, y `AES` es AES-128 (no existe `AES256`).
SNMP_V3_SECRET = "secrets.snmp_v3"
# El vocabulario del filtro (ADR 0050). Es cerrado a propósito: una acción que el equipo
# no conoce, o un protocolo inventado, se dice al validar y no revienta a mitad del apply
# con las reglas a medio poner —que es justo el estado en el que un cortafuegos no filtra—.
CADENAS_DE_FILTRO = ("input", "forward")
ACCIONES_DE_FILTRO = ("accept", "drop", "reject")
PROTOCOLOS_DE_FILTRO = ("tcp", "udp", "icmp", "icmpv6", "gre", "esp", "ah")
ESTADOS_DE_CONEXION = ("established", "related", "new", "invalid", "untracked")
CAMPOS_DE_FILTRO = {"action", "protocol", "dst_port", "src_address", "dst_address",
                    "in_interface", "out_interface", "connection_state", "log", "comment",
                    "name"}
# Lo que cabe en el `log-prefix` de una regla: el nombre que el aparato escribe delante
# de cada línea que registra. Medido en un RB5009: pedir 32 caracteres guarda 31 y no
# avisa; pedir 64 guarda 31 igual. Vive aquí porque la declaración se valida aquí y quien
# lo escribe es `converge`, que lo toma de este número: dos números serían dos verdades.
NOMBRE_DE_REGLA_MAX = 31
# El nombre ya es lo que el aparato guarda: minúsculas, cifras y guiones entre palabras.
# Un guion al principio o al final se recorta al escribir, así que declararlo sería
# declarar algo que luego no se lee en el aviso. La marca `netlabs-` tampoco entra: es la
# firma del motor en el comentario, no parte del nombre (`converge` la quita).
NOMBRE_DE_REGLA = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SNMP_V3_AUTENTICACION = ("MD5", "SHA1", "SHA256", "SHA512")
SNMP_V3_CIFRADO = ("DES", "AES")
# Marca que un fichero declarado deja donde va una credencial: el motor la sustituye
# por el valor de `content_secret` en el momento de escribir, así que la clave nunca
# está en el YAML ni en la línea de órdenes.
MARCA_SECRETO = "%NETLABS_SECRETO%"

# Las áreas de configuración que el motor entiende, por clase de equipo. Una clave
# fuera de su lista es un error con mensaje (§2.13), no una nota al pie.
# El nombre del equipo no es un área: sale del rol declarado y el motor lo escribe
# en todas partes (el hostname del invitado, la identidad del RouterOS), así que
# declararlo otra vez sería una segunda verdad esperando a contradecirse.
AREAS = {
    "routeros": {"addresses", "routes", "nat", "dns", "dhcp_server", "services", "users", "snmp",
                 "firewall", "logging"},
    "linux": {"repositories", "packages", "directories", "files", "commands",
              "services", "agente"},
}

# El agente de la vista en los nodos finales Linux (P2, ADR 0019). Un nodo final no
# habla SNMP —con SNMP la vista le saca las interfaces, no la salud—, así que su CPU,
# su memoria, su disco y sus procesos se leen con el agente nativo. El laboratorio
# sólo enciende el área (`agente: {enabled}`) y el motor la expande a las áreas que ya
# sabe converger, con el paquete y el repositorio que declara el **sitio**
# (`observabilidad.agente`): mirar no es cosa de un laboratorio.
#
# El agente lee **un solo** fichero, `/etc/nxagentd.conf` (medido: el paquete 7.0.5-1
# no trae ningún directorio de fragmentos y su man 5 `nxagentd.conf` no lista otro), así
# que la configuración se escribe ahí entera. El paquete lo crea con su plantilla —que
# deja `MasterServers=127.0.0.0/8`, es decir acceso total desde el propio equipo— y el
# motor lo sustituye por lo que declara el sitio: la configuración del agente no se
# adivina, se declara.
NXAGENTE_CONF = "/etc/nxagentd.conf"
NXAGENTE_SERVICIO = "netxms-agent"

LAB_KEYS = {"lab", "kind", "address_spaces", "networks", "nodes", "cables", "por_defecto"}
# Un laboratorio de control no dibuja una topología: declara el servicio que
# observa el resto. Su único nodo vive en la red de gestión y no tiene cables.
KINDS = {"topology", "control"}
NODE_KEYS = {"role", "type", "stage", "after", "resources", "image", "networks",
             "address", "reserve", "configure", "model", "bocas", "puertos"}
# Cómo se emulan las bocas de un aparato declarado con `model`. `completas` (por
# defecto) pone una tarjeta por boca —el aparato entero, con sus bocas libres caídas—;
# `cableadas` emula sólo las bocas que llevan cable, para los aparatos que no caben
# enteros en un invitado (ver `modelos.EMULACION_MAX_BOCAS`).
BOCAS = {"completas", "cableadas"}
# El estado administrativo de una boca (`puertos: {ether5: up}`): `up` la deja
# encendida, `down` la apaga. Sin declararlo, el estado se DERIVA del cableado —una boca
# con cable está encendida, una libre está apagada—, porque el cable ya dice lo que hay
# que saber y repetirlo en 26 líneas es una segunda verdad esperando a contradecirse.
PUERTOS = {"up", "down"}
# `shape` sólo dice cómo se dibuja la red, nunca cómo se despliega: un puente es un
# puente. Hoy hay una forma con nombre —`cloud`—, la del proveedor al que cada sede se
# asoma por su cuenta; el resto de las redes son áreas del plano.
# Dos letras de tipo, una de función y el ordinal: el nombre de un equipo ya dice qué
# clase de aparato es —`sw…` es un switch—, así que el `type` se deriva de su prefijo y
# el laboratorio no lo repite una vez por nodo. Si además lo declara, tiene que decir lo
# mismo que su nombre —`_check_device_name` lo comprueba—, porque un nodo con dos
# identidades es una que se va a contradecir.
PREFIJOS_DE_TIPO = {"rt": "router", "sw": "switch", "fw": "firewall",
                     "ws": "workstation", "sv": "server"}

# Un equipo final pide dirección si no dice otra cosa; el que la quiere fija, la declara.
# Un equipo de red no la declara nunca —su dirección de gestión se deriva de su vmid—,
# así que el defecto es sólo para puestos y servidores.
TIPOS_QUE_PIDEN_DIRECCION = {"workstation", "server"}

# Los tipos que se emulan con RouterOS: su panel se publica por SNMP y la vista ve sus
# bocas sin que nadie le declare nada. Los finales, en cambio, sólo enseñan las suyas si
# el laboratorio les enciende el agente (`configure.agente`), y sin él no hay boca que
# esperar (ADR 0057).
TIPOS_DE_RED = ("router", "switch", "firewall")

NETWORK_KEYS = {"name", "address", "title", "shape", "exit"}
NETWORK_SHAPES = {"cloud"}
LINK_KEYS = {"a", "z"}
END_KEYS = {"node", "port"}

# El nombre de un laboratorio es su identidad completa: una letra y un título que se
# lee. La letra no es decorativa: es lo que hace único el nombre de cada cable en el
# hipervisor —dos laboratorios con la misma topología no comparten un solo puente— y
# lo que hace que el nombre del pool empiece por letra, que es lo que la API de
# Proxmox exige. La letra y el título son también el nombre de la carpeta y del
# fichero: uno, no cuatro.
LAB_NAME_RE = re.compile(r"^([a-z])_[a-z0-9][a-z0-9_]{1,30}$")
# El nombre de un equipo es el rol declarado y vale para todo: el hostname del
# invitado, su nombre en Proxmox y las dos puntas de cada cable que lo toca. Dos
# letras de tipo, una de función y el ordinal: el segundo equipo de una misma clase
# lleva el 2 donde el primero lleva el 1.
DEVICE_RE = re.compile(r"^([a-z]{2})([a-z])([1-9])$")
# El nodo de un laboratorio de control se llama por su nombre de servicio: no es un
# equipo de una topología y renombrarlo en caliente no es una opción.
CONTROL_NODE_RE = re.compile(r"^[a-z][a-z0-9-]{0,20}$")


class LabError(Exception):
    """Un error de la declaración o del mundo, con el motivo escrito."""


# ---------------------------------------------------------------------------
# El aparato: qué bocas tiene un equipo y cómo se llaman
# ---------------------------------------------------------------------------

def tiene_modelo(node: dict) -> bool:
    """Si el equipo declara un aparato del catálogo (`model`)."""
    return isinstance(node.get("model"), str)


def _ficha(node: dict):
    """La entrada del catálogo del equipo, o `None` si no declara modelo."""
    modelo = node.get("model")
    if not isinstance(modelo, str):
        return None
    return CATALOGO.get(modelo)


def bocas_de(node: dict) -> list[dict]:
    """Todas las bocas del aparato del equipo, en orden, con su identidad.

    Se derivan del catálogo si el equipo declara `model`; si no, el equipo declara
    sus patas en `networks` y sus bocas son las que ya tiene hoy: `ether1..etherN`. La
    identidad de una boca (`ident`) es lo que la nombra en la declaración —su nombre
    real si el aparato es de catálogo, su número 1..N si no—, y `index` es la tarjeta
    (0-based) que el hipervisor crea para ella: la N nace `ether<N+1>` y se renombra.
    """
    ficha = _ficha(node)
    if ficha is None:
        return [{"name": f"ether{i}", "type": "rj45", "ident": i, "index": i - 1}
                for i in range(1, len(node.get("networks") or []) + 1)]
    return [{"name": b["name"], "type": b["type"], "ident": b["name"], "index": i}
            for i, b in enumerate(ficha["ports"])]


def patas_declaradas(node: dict) -> list[tuple]:
    """Las bocas CABLEADAS del equipo —o asomadas a una salida— con su red, en orden.

    Es la única lectura de `networks`: para un equipo con `model` es un mapa boca->red
    (y el orden es el del aparato, no el de la declaración); para uno sin él es la lista
    de siempre, y la boca es su número 1..N. Devuelve `[(boca, red)]`.
    """
    ficha = _ficha(node)
    if ficha is None:
        return list(enumerate(node.get("networks") or [], start=1))
    redes = node.get("networks") or {}
    return [(b["name"], redes[b["name"]]) for b in ficha["ports"] if b["name"] in redes]


def bocas_libres(node: dict) -> list[str]:
    """Los nombres de las bocas del aparato que NO llevan cable y SÍ se emulan.

    Son las que un aparato real tiene caídas por no tener nada enchufado; el motor las
    emula para que la vista y el plano enseñen el aparato entero. Es lo que hace visible
    que un modelo se ha elegido más grande de lo que el laboratorio necesita.

    Un equipo con `bocas: cableadas` no emula ninguna: el invitado sólo tiene tarjeta
    para sus patas con cable, así que devolver las demás haría que el plan prometiera
    bocas que no existen y que el aviso del recorte no llegara a decirse nunca.
    """
    if node.get("bocas", "completas") == "cableadas":
        return []
    cableadas = {boca for boca, _ in patas_declaradas(node)}
    gestion = boca_de_gestion(node)
    return [b["name"] for b in bocas_de(node)
            if b["ident"] not in cableadas and b["name"] != gestion]


def estado_de_bocas(node: dict) -> dict[str, str]:
    """El estado administrativo de cada boca del aparato: `up` o `down`.

    Se deriva del cableado, que es lo que el laboratorio sí declara: la boca que lleva
    cable está encendida y la que no lo lleva está apagada. Apagarla no es cosmética —
    es lo que hace un administrador con las bocas que no usa—: el aparato deja de
    anunciar enlace en un puerto que nadie va a usar, y un NMS deja de gritar por lo
    que nunca fue una avería. Cuando se declare el cable, el motor la vuelve a encender
    sola, porque el estado sale otra vez del cableado.

    El laboratorio puede decir lo contrario para una boca concreta con `puertos`:
    `puertos: {ether5: up}` deja encendida una boca libre, que es lo que hace un
    armario real con sus bocas de reserva. Apagar una boca CABLEADA es un error: un
    cable a un puerto apagado no lleva tráfico, y el laboratorio diría dos cosas
    opuestas. Se dice en voz alta en vez de elegir una.
    """
    ident_de = {b["name"]: b["ident"] for b in bocas_de(node)}
    cableadas = {boca for boca, _ in patas_declaradas(node)}
    # La boca de gestión lleva cable aunque el laboratorio no lo declare: va al puente de
    # gestión. Apagarla dejaría el aparato sin la única puerta por la que se le habla.
    gestion = boca_de_gestion(node)
    if gestion is not None:
        cableadas = cableadas | {ident_de.get(gestion)}
    estado: dict[str, str] = {nombre: ("up" if ident in cableadas else "down")
                              for nombre, ident in ident_de.items()}
    # En el plan desplegado el nodo ya trae sus tarjetas resueltas (`interfaces`, cada
    # una con su red o con `network: None`), y es esa la forma que ve la convergencia:
    # ahí el aparato entero se lee sin volver al catálogo. Se prefiere porque es la
    # misma verdad que se va a escribir, y porque una boca libre es exactamente una
    # tarjeta sin red.
    if node.get("interfaces"):
        tarjetas = [i for i in node["interfaces"]
                    if i.get("name") and not i.get("management")]
        if tarjetas:
            estado = {i["name"]: ("up" if i.get("network") is not None else "down")
                      for i in tarjetas}
            cableadas = {i["name"] for i in tarjetas if i.get("network") is not None}
    for boca, dicho in (node.get("puertos") or {}).items():
        if estado.get(boca) is None:
            raise LabError(
                f"el equipo {node['role']!r} declara 'puertos: {boca}: {dicho}', y su "
                f"aparato no tiene esa boca. Sus bocas son {', '.join(sorted(estado))}"
            )
        if dicho == "down" and boca in cableadas:
            raise LabError(
                f"el equipo {node['role']!r} apaga la boca {boca}, y ésa lleva cable: un "
                "puerto apagado no pasa tráfico. Quita el cable de 'networks' o deja la "
                "boca encendida"
            )
        estado[boca] = dicho
    return estado


def red_de_pata(node: dict, port) -> str | None:
    """La red que transporta una boca del equipo, nombrada por su identidad.

    Devuelve None si esa boca no lleva red —o si el laboratorio la declara sin red, como
    un laboratorio de prueba sin cablear—: no es un error del motor, es una boca suelta, y
    quien la dibuja o la cuenta sabe seguir sin red. La boca que sí DEBE existir y no
    existe la caza `validate`, con su mensaje, antes de llegar aquí.
    """
    ficha = _ficha(node)
    if ficha is not None:
        return (node.get("networks") or {}).get(str(port))
    redes = node.get("networks") or []
    if not isinstance(port, int) or not 1 <= port <= len(redes):
        return None
    return redes[port - 1]


def boca_de_gestion(node: dict) -> str | None:
    """La boca del aparato que lleva el cable de gestión: la ÚLTIMA DE COBRE.

    En un armario de verdad el switch no tiene un puerto «MGMT» aparte: se le lleva un
    cable desde una de sus bocas al switch de gestión, y se elige la última de cobre para
    no partir la fila de las útiles. El invitado no gana tarjetas por ello —tiene las de
    su panel— y desaparece la tarjeta de más que el hipervisor colaba en medio y corría la
    numeración de las bocas (docs/decisiones/0041).

    Un equipo sin modelo no promete panel: ahí no hay «última boca» que valga, y el motor
    sigue añadiendo la pata de gestión como tarjeta aparte. Devuelve None.
    """
    if not node.get("model"):
        return None
    cobre = [b["name"] for b in bocas_de(node) if b["type"] == "rj45"]
    return cobre[-1] if cobre else None


def tarjetas_de(node: dict) -> list[dict]:
    """Las bocas que de verdad se emulan como tarjeta, en el orden en que se crean.

    Por defecto es el aparato ENTERO: todas sus bocas, con las libres caídas. Un equipo
    con `bocas: cableadas` —lo que pide un aparato que no cabe entero en un invitado—
    emula sólo las bocas que llevan cable. Cada tarjeta sabe el nombre que RouterOS le
    dará sola (`ether<N+1>`, por orden de creación) y el nombre real de su boca, que es
    lo que el motor compara para saber si hay que renombrarla.
    """
    bocas = bocas_de(node)
    if node.get("bocas", "completas") == "cableadas":
        cableadas = {boca for boca, _ in patas_declaradas(node)}
        gestion = boca_de_gestion(node)
        bocas = [b for b in bocas
                 if b["ident"] in cableadas or (gestion is not None and b["name"] == gestion)]
    return [{"ident": b["ident"], "name": b["name"], "type": b["type"],
             "default_name": f"ether{i + 1}", "index": i}
            for i, b in enumerate(bocas)]


def indice_de_pata(node: dict, port) -> int:
    """La tarjeta (0-based) que el hipervisor crea para esa boca."""
    for tarjeta in tarjetas_de(node):
        if tarjeta["ident"] == port:
            return tarjeta["index"]
    raise LabError(f"la boca {port!r} no existe en el aparato de {node.get('role')!r}")


def etiqueta_de_pata(node: dict, port) -> str:
    """Cómo se nombra una boca donde lo lee una persona: el plano, el mapa y el informe.

    **Siempre el designador del panel** —`e3`, `s1`, `x2`—, que es el mismo con el que se
    nombra el puente y el que define `AGENTS.md`: la letra es la de la familia en RouterOS
    y el número, el de la boca. Un aparato de catálogo se nombra así y no con el nombre
    largo (`ether3`, `sfp-sfpplus1`) porque lo que se lee tiene que caber: escrito entero,
    dos jaulas junto a sus hermanas se montaban unas sobre otras, y media columna del mapa
    se iba en repetir «ether» ocho veces. El nombre largo sigue donde hace falta decirle
    algo al aparato —la API, los frentes de RouterOS— y en la ficha del laboratorio, que
    traduce designador a boca.

    Un equipo sin modelo se nombra por su tarjeta (`e1`: RouterOS la numera `ether1` y un
    invitado Linux puede verla como `eth0`), que es lo mismo que ya decía su puente.
    """
    if _ficha(node) is None:
        return f"e{port}"
    if not isinstance(port, str):
        return str(port)
    try:
        return designador_de_boca(port)
    except ValueError:
        # Una boca fuera de las familias conocidas (`bridge`, `wlan1`) no la dibuja el
        # plano, pero el mensaje de un cable mal declarado la nombra: se dice tal cual.
        return port


def nombre_abreviado_de_boca(boca: str) -> str:
    """El nombre de boca abreviado, para lo que se dibuja: boca de jaula, «sfp+1».

    Un `sfp-sfpplus1` entero ocupa en el plano el sitio de tres `p1`: escrito tal cual
    junto a sus bocas hermanas —que salen a 26 px—, los rótulos se montaban unos sobre
    otros. La abreviatura dice lo mismo de un vistazo —familia y número de jaula— y deja
    el nombre completo donde no estorba: el mapa de la vista, la ficha del laboratorio y
    la propia interfaz de RouterOS.
    """
    # El `+` sólo lo llevan las jaulas que lo son de verdad: el SFP de un `hEX S` se
    # llama `sfp1`, y escribirlo `sfp+1` inventaría en el plano una boca que el aparato
    # no tiene —el catálogo distingue el SFP del SFP+ precisamente para eso—.
    abreviaturas = (("sfp-sfpplus", "sfp+"), ("sfpplus", "sfp+"),
                    ("qsfpplus", "qsfp+"), ("sfp", "sfp"), ("qsfp", "qsfp"))
    for largo, corto in abreviaturas:
        resto = boca[len(largo):] if boca.startswith(largo) else None
        if resto and resto.isdigit():
            return corto + resto
    return boca


def nombre_de_routeros(node: dict, port) -> str:
    """El nombre con el que RouterOS conoce esa boca: el del aparato, o `ether{N}`.

    Es lo que la vista (NetXMS) lee del equipo —y lo que el motor renombra en RouterOS—:
    por eso el mapa busca la interfaz por este nombre y no por `ether{N}`, que es el de
    fábrica y deja de serlo tras la renombrada. Coincide con la etiqueta en un aparato de
    catálogo (`sfp-sfpplus1`), y se separa de ella en un equipo sin modelo (la etiqueta es
    `p3` y el nombre de RouterOS `ether3`).
    """
    return str(port) if _ficha(node) is not None else f"ether{port}"


def _designador_de_pata(node: dict, port) -> str:
    """La boca tal y como entra en el nombre de un puente: su número de PANEL.

    El nombre de un puente de Linux tiene 15 caracteres, así que lleva la letra del
    laboratorio y las dos puntas por su boca (`f_swc1e3_wsp1e1`, `k_rte1s1_swc1s1`),
    no por un ordinal nuestro: `e3` es la boca de cobre 3 del panel y `s1` la jaula 1,
    las mismas que uno señala con el dedo en el aparato. Antes se usaba el ordinal entre
    las cableadas, y un `sfp-sfpplus1` cableado salía como `p2` o `p8` —un puerto que
    en el aparato es otro—. Para un equipo sin modelo la boca es su número de puerto.
    """
    if port not in [boca for boca, _ in patas_declaradas(node)]:
        raise LabError(f"la boca {port!r} de {node.get('role')!r} no está cableada")
    if _ficha(node) is None:
        numero = int(port)
        return f"e{numero}" if numero <= 9 else str(numero)
    return designador_de_boca(str(port))



# ---------------------------------------------------------------------------
# Derivación: identidad a partir del identificador
# ---------------------------------------------------------------------------

def derive_mac(vmid: int, iface: int = 0) -> str:
    """La MAC de la interfaz `iface` es función pura del vmid.

    `vmid << 8 | iface` es una biyección para los vmids que el plano admite, así
    que dos invitados (o dos interfaces) no pueden compartir MAC sin compartir
    vmid, y entonces el choque lo habría dicho la API antes. El campo de la tarjeta
    son DOS dígitos hexadecimales (0..255), no uno: es lo que deja una tarjeta por
    boca en aparatos grandes sin que el vmid se quede sin sitio (el tope del /16 de
    gestión son 64769, por debajo de los 65535 que caben en los dos bytes del vmid).
    """
    _check_vmid(vmid)
    if not 0 <= iface < 256:
        raise LabError(f"una interfaz {iface} no cabe en la MAC derivada de {vmid}: se admiten 256")
    if vmid > 0xFFFF:
        raise LabError(
            f"el vmid {vmid} no cabe en la MAC derivada: el campo del vmid son dos bytes "
            "(el tope del plano de gestión es 64769, así que un vmid así no es de este motor)"
        )
    valor = (vmid << 8) | iface
    return "BC:24:11:{:02X}:{:02X}:{:02X}".format(
        (valor >> 16) & 0xFF, (valor >> 8) & 0xFF, valor & 0xFF
    )


# El tope de vmids que caben en el plano de gestión: un /16 da 255 bloques de 254
# direcciones. Por encima no hay dirección derivada que dar.
VMID_MAXIMO_MANAGEMENT = 254 * 255 - 1


def _red_de_gestion(address_space: str) -> ipaddress.IPv4Network:
    """El plano de gestión, comprobado: es un /16 y por eso cada vmid cae en su sitio."""
    red = ipaddress.ip_network(address_space, strict=False)
    if not isinstance(red, ipaddress.IPv4Network) or red.prefixlen != 16:
        raise LabError(
            f"la red de gestión tiene que ser un /16 y es {address_space!r}; "
            "es lo que hace que la dirección de cada equipo salga de su vmid sin reparto"
        )
    return red


def cabe_management(vmid: int, address_space: str) -> bool:
    """¿Cabe una dirección de gestión para ese vmid en el plano declarado?

    El clúster puede tener invitados que no son del motor —fuera de su rango, o de un
    hipervisor que admite vmids por encima de los que caben en el /16—. Preguntarles su
    dirección derivada no puede tumbar la lectura del clúster: se saltan. El plano mal
    declarado no se salta: es un error del sitio y se dice.
    """
    _red_de_gestion(address_space)
    return 0 < int(vmid) <= VMID_MAXIMO_MANAGEMENT


def derive_management(vmid: int, address_space: str) -> ipaddress.IPv4Address:
    """La dirección de gestión es función pura del vmid dentro del plano compartido.

    `vmid % 254 + 1` nunca da .0 ni .255, que no son direcciones de equipo, y es
    biyección sobre los 254 hosts de cada /24. Un /16 encadena 255 de esos bloques
    (`vmid // 254`), así que caben vmids hasta 64769. Por encima, el motor lo dice
    en vez de inventar una dirección.
    """
    _check_vmid(vmid)
    red = _red_de_gestion(address_space)
    if vmid > VMID_MAXIMO_MANAGEMENT:
        raise LabError(
            f"no cabe una dirección de gestión para el vmid {vmid} en {address_space}: "
            f"un /16 admite vmids hasta {VMID_MAXIMO_MANAGEMENT}"
        )
    base = int(red.network_address)
    return ipaddress.ip_address(base + (vmid // 254) * 256 + (vmid % 254 + 1))


def puerta_de_gestion(management: dict) -> dict:
    """La dirección y la máscara que lleva el puente de gestión.

    La dirección es la que el sitio DECLARA en `management.gateway`, no la primera del
    tramo: es la misma que el plan da como puerta a cada invitado de gestión, así que el
    puente tiene que ser esa o los invitados pierden su salida en cuanto la declarada no
    sea la primera dirección del espacio. Del espacio sólo se deriva la máscara, que el
    API del hipervisor pide en puntos.

    Una puerta que no cae dentro del espacio —o que es la dirección de red o la de
    difusión, que no son de ningún equipo— se rechaza aquí, antes de que nadie escriba
    nada: un puente con esa dirección no sería la puerta de sus invitados.
    """
    espacio = str(management.get("address_space") or "")
    try:
        red = _red_de_gestion(espacio)
    except ValueError as exc:
        raise LabError(
            f"management.address_space no es un CIDR válido: {espacio!r}"
        ) from exc
    declarada = str(management.get("gateway") or "")
    try:
        direccion = ipaddress.ip_address(declarada)
    except ValueError as exc:
        raise LabError(
            f"management.gateway tiene que ser una dirección IPv4 y es {declarada!r}"
        ) from exc
    if (direccion.version != 4 or direccion not in red
            or direccion in (red.network_address, red.broadcast_address)):
        raise LabError(
            f"management.gateway ({direccion}) no es una dirección de equipo de "
            f"management.address_space ({red}): el puente no podría ser la puerta que "
            "reciben los invitados"
        )
    return {"address": str(direccion), "netmask": str(red.netmask)}


def _check_vmid(vmid: int) -> None:
    if not isinstance(vmid, int) or isinstance(vmid, bool) or vmid <= 0:
        raise LabError(f"no se puede derivar identidad de un vmid inválido: {vmid!r}")


def tunnel_port(vmid: int) -> int:
    """El puerto local por el que el motor alcanza el REST de un router.

    Se deriva del vmid para no repartir puertos a mano; el rango 20000-29999 no
    pisa los puertos de servicio que ya usan las máquinas del cortafuegos.
    """
    _check_vmid(vmid)
    return 20000 + (vmid % 10000)


# ---------------------------------------------------------------------------
# Validación de la declaración
# ---------------------------------------------------------------------------

def _validate_registro(registro: dict) -> None:
    """El bloque `observabilidad.registro`: si la vista escucha los registros de los equipos.

    Se enciende una sola vez, para todo el sitio: el laboratorio no lo declara —un equipo no
    elige quién le escucha—, igual que no elige con qué identidad se le sondea (ADR 0019).
    """
    if not isinstance(registro, dict):
        raise LabError("'observabilidad.registro' tiene que ser un mapa")
    sobran = set(registro) - {"recoger", "puerto"}
    if sobran:
        raise LabError(
            f"'observabilidad.registro' no entiende {', '.join(sorted(sobran))}: es "
            "{recoger, puerto}"
        )
    if "recoger" in registro and not isinstance(registro["recoger"], bool):
        raise LabError(
            f"'observabilidad.registro.recoger' es verdadero o falso; dice {registro['recoger']!r}"
        )
    puerto = registro.get("puerto")
    # Un booleano también es `int` en Python, así que `puerto: true` pasaría el rango y viajaría
    # al API como `"True"`: se rechaza antes de llamarlo, como el vmid.
    if puerto is not None and not (
            isinstance(puerto, int) and not isinstance(puerto, bool) and 1 <= puerto <= 65535):
        raise LabError(
            f"'observabilidad.registro.puerto' es un puerto (1-65535); dice {puerto!r}"
        )


def _validate_topologia(topologia: dict) -> None:
    """El bloque `observabilidad.topologia`: si el motor contrasta la capa 2 con el plano.

    La capa 2 la descubre la propia vista por la tabla de reenvío del puente (FDB, ADR 0019);
    el motor no la enciende —el sondeo es de la vista— sino que la lee y la contrasta con lo
    que declara el plano. Se enciende una sola vez, para todo el sitio: el laboratorio no
    elige si su dibujo se comprueba, igual que no elige con qué identidad se le sondea ni
    quién le escucha.
    """
    if not isinstance(topologia, dict):
        raise LabError("'observabilidad.topologia' tiene que ser un mapa")
    sobran = set(topologia) - {"contrastar"}
    if sobran:
        raise LabError(
            f"'observabilidad.topologia' no entiende {', '.join(sorted(sobran))}: es "
            "{contrastar}"
        )
    if "contrastar" in topologia and not isinstance(topologia["contrastar"], bool):
        raise LabError(
            f"'observabilidad.topologia.contrastar' es verdadero o falso; dice "
            f"{topologia['contrastar']!r}"
        )


def _validate_aviso(aviso: dict) -> None:
    """A quién avisa la vista cuando una línea se eleva a alarma (`observabilidad.aviso`).

    El destinatario es un chat de Telegram, no una credencial: el token del bot vive en
    `secrets.yml` y se nombra aquí. Sin destinatario no hay canal —la alarma no lo necesita—,
    así que el bloque entero es opcional y lo que se comprueba es su forma.
    """
    if not isinstance(aviso, dict):
        raise LabError("'observabilidad.aviso' tiene que ser un mapa")
    sobran = set(aviso) - {"destinatario"}
    if sobran:
        raise LabError(
            f"'observabilidad.aviso' no entiende {', '.join(sorted(sobran))}: "
            "es {destinatario}"
        )
    destinatario = aviso.get("destinatario")
    if destinatario is not None:
        texto = str(destinatario).strip()
        if not texto or not texto.lstrip("-").isdigit():
            raise LabError(
                f"'observabilidad.aviso.destinatario' es un chat de Telegram (un número); dice "
                f"{destinatario!r}"
            )


def validate_observabilidad(env: dict) -> None:
    """El bloque `observabilidad` del entorno: cómo se mira a los equipos (ADR 0019).

    No es un laboratorio, así que no lo valida `_validate_area`: se comprueba aquí, con
    el entorno delante, para que un error se lea donde está escrito. El entorno nombra la
    credencial; el valor lo resuelve `converge` contra `secrets.yml`.
    """
    bloque = env.get("observabilidad")
    if bloque is None:
        return
    if not isinstance(bloque, dict):
        raise LabError("'observabilidad' del entorno tiene que ser un mapa")
    sobran = set(bloque) - {"snmp", "registro", "agente", "topologia", "aviso"}
    if sobran:
        raise LabError(
            f"'observabilidad' del entorno no entiende {', '.join(sorted(sobran))}: es "
            "{snmp, registro, agente, topologia, aviso}"
        )
    registro = bloque.get("registro")
    if registro is not None:
        _validate_registro(registro)
    aviso = bloque.get("aviso")
    if aviso is not None:
        _validate_aviso(aviso)
    agente = bloque.get("agente")
    if agente is not None:
        _validate_agente_entorno(agente)
    topologia = bloque.get("topologia")
    if topologia is not None:
        _validate_topologia(topologia)
    snmp = bloque.get("snmp")
    if snmp is None:
        return
    if not isinstance(snmp, dict):
        raise LabError("'observabilidad.snmp' tiene que ser un mapa")
    sobran = set(snmp) - {"version", "credencial_from"}
    if sobran:
        raise LabError(
            f"'observabilidad.snmp' no entiende {', '.join(sorted(sobran))}: es "
            "{version, credencial_from}"
        )
    version = snmp.get("version")
    if version not in (2, 3):
        raise LabError(
            f"'observabilidad.snmp.version' es 2 (comunidad en claro) o 3 (usuario "
            f"autenticado y cifrado); dice {version!r}"
        )
    esperado = SNMP_V3_SECRET if version == 3 else SNMP_SECRET
    if snmp.get("credencial_from") != esperado:
        raise LabError(
            f"la identidad SNMP v{version} sólo puede tomar el nombre de `{esperado}`: "
            "se nombra en el entorno y se resuelve contra secrets.yml, no se escribe aquí"
        )


def _validate_repo(donde: str, item) -> None:
    """La forma de un repositorio de `apt`: {name, url, suite, components, key?, huella?}.

    Se declara en el entorno (el repositorio del agente que pone el sitio) y en el área
    `repositories` de un Linux; la forma es la misma y se comprueba en un solo sitio.

    `key` y `huella` van juntas o no van: la huella es la del OpenPGP de la clave, y el
    motor la comprueba en el invitado antes de dejar la clave donde APT la lee. Sin ella,
    quien sirva el fichero elige qué firma acepta el invitado —el espejo del sitio puede
    estar sirviendo el repositorio oficial y, el día que no, entregar su propia clave y
    sus propios paquetes—. Una clave sin huella no es una comodidad: es una puerta.
    """
    if not isinstance(item, dict):
        raise LabError(f"cada repositorio de {donde} tiene que ser un mapa")
    sobran = set(item) - {"name", "url", "suite", "components", "key", "huella"}
    if sobran:
        # El YAML admite `7: x` y entonces la clave llega como entero: ordenarla junto a
        # las de texto revienta con TypeError y el laboratorio no llega a tener su
        # LabError. El diagnóstico se construye con texto, que es lo que se lee.
        raise LabError(
            f"cada repositorio de {donde} es {{name, url, suite, components, key?, huella?}}: "
            f"sobran {', '.join(sorted(str(clave) for clave in sobran))}")
    for key in ("name", "url", "suite", "components"):
        if key not in item or not isinstance(item[key], str) or not item[key]:
            raise LabError(f"el campo {key!r} del repositorio de {donde} tiene que ser texto no vacío")
    if "key" in item and (not isinstance(item["key"], str) or not item["key"]):
        raise LabError(f"la 'key' del repositorio de {donde} tiene que ser una URL")
    if ("key" in item) != ("huella" in item):
        raise LabError(
            f"el repositorio de {donde} declara 'key' sin 'huella', o 'huella' sin 'key': "
            "una clave que no se comprueba la elige quien la sirve")
    if "huella" in item:
        # La huella de la clave OpenPGP, tal como la imprime gpg: 40 dígitos hexadecimales
        # en mayúsculas. Se compara tal cual en el invitado, así que una minúscula es una
        # huella que no casa y un `apply` que se para sin decir por qué.
        if not isinstance(item["huella"], str) or not re.fullmatch(r"[0-9A-F]{40}", item["huella"]):
            raise LabError(
                f"la 'huella' del repositorio de {donde} tiene que ser la del OpenPGP de "
                "su clave: 40 dígitos hexadecimales en mayúsculas, como los imprime "
                "`gpg --show-keys --with-colons`")


def _validate_agente_entorno(agente) -> None:
    """El bloque `observabilidad.agente`: con qué se instala el agente de la vista.

    El entorno dice el paquete y el repositorio del sitio —los mismos datos que un
    laboratorio podría declarar en su área `repositories`, sólo que aquí no los elige
    un laboratorio—. El puerto del agente y el del sondeo de la vista son los de fábrica
    en los dos extremos, así que no se declaran: escribir un valor que ya es el de por
    defecto sería una segunda verdad esperando a contradecirse.
    """
    if not isinstance(agente, dict):
        raise LabError("'observabilidad.agente' tiene que ser un mapa")
    sobran = set(agente) - {"paquete", "repositorio"}
    if sobran:
        raise LabError(
            f"'observabilidad.agente' no entiende {', '.join(sorted(sobran))}: es "
            "{paquete, repositorio}"
        )
    paquete = agente.get("paquete")
    if not isinstance(paquete, str) or not paquete:
        raise LabError("'observabilidad.agente.paquete' tiene que ser el nombre de un paquete")
    if "repositorio" not in agente:
        raise LabError(
            "'observabilidad.agente' necesita 'repositorio': el agente no está en el "
            "repositorio de fábrica de la imagen"
        )
    _validate_repo("'observabilidad.agente.repositorio'", agente["repositorio"])


def _agente_del_entorno(env: dict) -> dict:
    """El bloque del sitio con el que se instala el agente; se nombra una sola vez."""
    bloque = (env.get("observabilidad") or {}).get("agente")
    if bloque is None:
        raise LabError(
            "el laboratorio enciende el agente de la vista y el entorno no declara "
            "`observabilidad.agente`: no se inventa con qué instalarlo (ADR 0019)"
        )
    return bloque


# El puerto en el que el servicio de gestión escucha registros cuando el sitio no declara otro:
# el de syslog, el de siempre. Es la única copia de ese número: el receptor (`converge`) importa
# ésta, para que los dos extremos no puedan resolverlo de dos maneras (ADR 0061).
REGISTRO_PUERTO_POR_DEFECTO = 514


def destino_de_registro(world: dict, env: dict) -> dict | None:
    """A dónde mandan los equipos sus registros, y por qué puerto (ADR 0061).

    No se declara: se deriva. El destino es la dirección de gestión del invitado del
    servicio —la misma que el motor usa para entrar en él— y el puerto, el que el sitio
    declara en `observabilidad.registro` —o el de fábrica si no lo declara, que es el que
    el receptor se compromete a escuchar—. Devuelve `None` cuando el sitio no pidió
    escuchar o el invitado todavía no existe: entonces un laboratorio que encienda su
    área `logging` no tiene a dónde mandar, y eso se dice antes de desplegar nada en vez
    de inventar una dirección que nadie escucha.
    """
    registro = (env.get("observabilidad") or {}).get("registro") or {}
    if not registro.get("recoger"):
        return None
    gestion = env["management"]
    invitado = next(
        (g for g in world.get("invitados") or [] if g.get("name") == gestion["guest"]),
        None,
    )
    if invitado is None:
        return None
    return {
        "destino": str(derive_management(int(invitado["vmid"]), gestion["address_space"])),
        "puerto": int(registro.get("puerto") or REGISTRO_PUERTO_POR_DEFECTO),
    }


def _expandir_agente(configure: dict, env: dict) -> None:
    """El área `agente` de un nodo final, escrita como las áreas que el motor converge.

    El laboratorio declara `agente: {enabled: true}` y nada más; aquí se convierte en el
    repositorio del sitio, el paquete del agente, su configuración y su servicio. Se
    expande en el plan (y no en una tarea) por dos razones: el interior del nodo se
    converge con los mismos verbos que cualquier otro Linux (`converge.linux_ops`), y la
    segunda pasada del mismo plan no tiene nada que escribir.

    El área `agente` se queda en el `configure` del plan: quien mire la ficha del nodo
    tiene que ver que declaró el agente, no cuatro áreas sueltas que nadie declaró.

    `enabled: false` **no es** lo mismo que no declarar el área: es pedir que el agente
    deje de correr. Un nodo que ya lo tenía encendido —de una declaración anterior— se
    quedaría con el servicio activo y habilitado para siempre, porque el área apagada no
    se expandiría a nada. Por eso el área apagada declara el servicio **de baja** y nada
    más: ni repositorio, ni paquete, ni fichero (apagar no necesita con qué instalarlo).
    """
    agente = configure.get("agente") or {}
    if not agente.get("enabled"):
        if "agente" in configure:
            configure.setdefault("services", {})[NXAGENTE_SERVICIO] = False
        return
    ajustes = _agente_del_entorno(env)
    espacio = env["management"]["address_space"]
    # El agente sólo acepta a la red de gestión, y como **maestra**. El agente tiene tres
    # listas —`Servers` (sólo lectura), `ControlServers` (además acciones) y `MasterServers`
    # (acceso total)— y **no hay un escalón intermedio** que deje leer su configuración sin
    # dejar además escribirla: la lectura de la configuración —la que hace el explorador de
    # agentes de la consola web— la contesta el agente sólo a un servidor **maestro**
    # (`CommSession::getEffectiveConfig` devuelve «Access denied» si quien pregunta no está
    # en `MasterServers`, medido). Con sólo `Servers`, la consola web enseña «Cannot load
    # effective agent configuration: Access denied» al abrir la ficha del nodo. Como no hay
    # una lista de «lectura que incluya la configuración», la red de gestión se declara
    # maestra: es el único escalón que hace que la vista lo lea todo, y el precio —que la
    # vista pueda además reescribir la configuración— se asume porque el agente no ofrece
    # otro (ADR 0035). Lo dice el propio paquete, y el paquete sólo lee `/etc/nxagentd.conf`:
    # no hay directorio de fragmentos donde dejar esto aparte (medido, paquete 7.0.5-1).
    contenido = (
        "### netlabs — el agente de la vista en este equipo. Lo escribe el motor desde\n"
        "### la declaración del laboratorio; no lo edites a mano.\n"
        "[CORE]\n"
        "# La red de gestión es maestra del agente: leerlo todo —configuración\n"
        "# incluida— no tiene escalón propio, y el de sólo lectura la deja fuera.\n"
        f"MasterServers={espacio}\n"
        "# Los registros al diario del sistema, como los dejaba el paquete.\n"
        "LogFile={systemd}\n"
    )
    configure.setdefault("repositories", []).append(dict(ajustes["repositorio"]))
    configure.setdefault("packages", []).append(ajustes["paquete"])
    configure.setdefault("files", []).append({
        "path": NXAGENTE_CONF,
        "content": contenido,
        "mode": "0644",
        # El fichero es la configuración del agente: hasta que no lo relee, el servicio
        # sigue con la vieja, y haberlo escrito no es que lo haya releído.
        "restart": NXAGENTE_SERVICIO,
    })
    configure.setdefault("services", {})[NXAGENTE_SERVICIO] = True


def _validate_agente_no_pisa(node: dict, env: dict) -> None:
    """El área `agente` no admite una segunda verdad para el mismo ajuste.

    La expansión añade un repositorio, un paquete, un fichero y un servicio; si el nodo
    ya declara uno de ellos con el mismo nombre —o un fichero en la misma ruta—, el plan
    llevaría las dos entradas. `linux_ops` compara cada una contra la **misma** lectura
    del invitado, así que no pueden coincidir las dos: cada pasada escribiría lo que la
    anterior deshizo, y el interior no convergería nunca. Se rechaza antes de desplegar,
    nombrando el ajuste que choca; elegir una de las dos en silencio es una decisión que
    nadie recordaría.
    """
    configure = node.get("configure") or {}
    if not (configure.get("agente") or {}).get("enabled"):
        return
    ajustes = _agente_del_entorno(env)
    repo, paquete = ajustes["repositorio"], ajustes["paquete"]
    chocan = [f"el repositorio {repo['name']!r}"
              for r in configure.get("repositories") or [] if r.get("name") == repo["name"]]
    chocan += [f"el paquete {paquete!r}"
               for p in configure.get("packages") or [] if p == paquete]
    chocan += [f"el fichero {NXAGENTE_CONF!r}"
               for f in configure.get("files") or [] if f.get("path") == NXAGENTE_CONF]
    chocan += [f"el servicio {NXAGENTE_SERVICIO!r}"
               for s in configure.get("services") or {} if s == NXAGENTE_SERVICIO]
    if chocan:
        raise LabError(
            f"el nodo {node.get('role')!r} enciende el área 'agente' y declara además "
            f"{', '.join(chocan)}: el agente lo pone el área, y dos entradas para el mismo "
            "ajuste se deshacen la una a la otra en cada pasada"
        )


def validate_dns(env: dict) -> None:
    """El bloque `dns` del entorno: con qué resuelve el sitio (ADR 0024).

    Igual que `observabilidad` (ADR 0019), no es de un laboratorio y por eso no lo valida
    `_validate_area`: se comprueba aquí, con el entorno delante, para que un error se lea
    donde está escrito. El laboratorio sólo dice si sus sedes resuelven; la dirección del
    resolutor aguas arriba —que tiene que ser alcanzable por la pata de salida— se declara
    una sola vez aquí, y el motor la lee para cada router que resuelva.
    """
    bloque = env.get("dns")
    if bloque is None:
        return
    if not isinstance(bloque, dict):
        raise LabError("'dns' del entorno tiene que ser un mapa")
    sobran = set(bloque) - {"servers"}
    if sobran:
        raise LabError(
            f"'dns' del entorno no entiende {', '.join(sorted(sobran))}: es {{servers}}")
    servidores = bloque.get("servers")
    if not isinstance(servidores, list) or not servidores:
        raise LabError(
            "'dns.servers' del entorno tiene que ser una lista con al menos una dirección")
    for servidor in servidores:
        try:
            ipaddress.ip_address(servidor)
        except ValueError as exc:
            raise LabError(f"resolutor inválido en 'dns.servers' del entorno: {exc}") from exc


def tipo_de_role(role) -> str | None:
    """El tipo que dice el nombre del equipo, o `None` si sus dos letras no lo dicen."""
    return PREFIJOS_DE_TIPO.get(str(role)[:2].lower())


def _mezclar(base, encima):
    """Lo declarado encima manda; los mapas se mezclan en vez de sustituirse.

    Un `por_defecto` de switch con `configure: {users, snmp}` y un nodo que sólo quiere
    cambiar el SNMP no tiene que repetir los usuarios: se mezcla área a área.
    """
    if isinstance(base, dict) and isinstance(encima, dict):
        salida = dict(base)
        for clave, valor in encima.items():
            salida[clave] = _mezclar(base[clave], valor) if clave in base else valor
        return salida
    return encima


def _validate_por_defecto(defectos) -> None:
    """El bloque `por_defecto` del laboratorio: una forma de equipo por tipo.

    Vive en la declaración y no en el motor porque es una decisión del laboratorio —qué
    switch y con qué configuración—, pero el motor lo comprueba: una clave que no es de
    nodo, o un tipo que no existe, se dice antes de desplegar nada.
    """
    if not isinstance(defectos, dict):
        raise LabError("'por_defecto' tiene que ser un mapa de tipo de equipo a sus valores")
    for tipo, valores in defectos.items():
        if tipo not in set(PREFIJOS_DE_TIPO.values()):
            raise LabError(
                f"'por_defecto' declara el tipo {tipo!r}, que no existe. Se admite: "
                + ", ".join(sorted(set(PREFIJOS_DE_TIPO.values())))
            )
        if not isinstance(valores, dict):
            raise LabError(f"'por_defecto.{tipo}' tiene que ser un mapa")
        # El tipo lo pone la clave y el nombre lo pone el nodo: repetirlos aquí sería una
        # segunda verdad para lo mismo.
        for prohibida in ("role", "type"):
            if prohibida in valores:
                raise LabError(
                    f"'por_defecto.{tipo}' no puede declarar {prohibida!r}: el tipo lo dice "
                    "la clave y el nombre, el nodo"
                )
        sobran = set(valores) - (NODE_KEYS - {"role", "type"})
        if sobran:
            raise LabError(
                f"'por_defecto.{tipo}' no entiende {', '.join(sorted(sobran))}: se admite "
                "lo que admite un nodo, menos 'role' y 'type'"
            )


def _es_de_red(node: dict) -> bool:
    """Un equipo de red da red; un nodo final la recibe."""
    tipo = node.get("type") or tipo_de_role(node.get("role") or "")
    if not isinstance(tipo, str):
        return False
    return bool(TYPES.get(tipo, {}).get("network_device"))


def _punta(link, lado: str):
    """El rol de una punta, o `None` si el cable no tiene esa forma.

    Un cable mal escrito —una punta que no es un mapa, un lado que falta— no se adivina
    aquí: se deja pasar para
    que `_validate_links` lo explique con el formato que espera, en vez de reventar
    con un `AttributeError` que no dice qué corregir.
    """
    if not isinstance(link, dict):
        return None
    punta = link.get(lado)
    if not isinstance(punta, dict) or set(punta) != END_KEYS:
        return None
    nodo = punta.get("node")
    # Un `node` que no es texto tampoco sirve de clave: devolverlo tal cual hacía que
    # `a not in by_role` reventara con un `TypeError` que no dice qué corregir.
    return nodo if isinstance(nodo, str) else None


def _etapa(valor, defecto: int) -> int:
    """La etapa declarada si vale; si no, la que pide el cable."""
    if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 1:
        return valor
    return defecto


def orden_de_arranque(lab: dict) -> dict:
    """El orden que el cableado ya dice: quién da red a quién (ADR 0047).

    Un cable une dos puntas y no todas valen lo mismo. Cuando una punta es un equipo de
    red y la otra un nodo final, el nodo final no puede arrancar antes que quien le da
    la dirección: su etapa es una más y su `after` nombra al proveedor. Entre dos
    equipos de red el cable no dice quién manda —son vecinos, no deudores—, así que su
    etapa se queda como la declare el laboratorio, y la 1 si no dice nada.

    Devuelve `{rol: {"stage", "after"}}` para todos los nodos. Lo declarado manda sobre
    lo derivado en la etapa; la declaración puede retrasar un nodo, nunca adelantarlo a
    quien le da la red —eso lo rechaza `_validate_orden`—.
    """
    by_role = {n["role"]: n for n in (lab.get("nodes") or [])
               if isinstance(n, dict) and isinstance(n.get("role"), str)}
    proveedores = {role: set() for role in by_role}
    for link in lab.get("cables") or []:
        a, z = _punta(link, "a"), _punta(link, "z")
        if a not in by_role or z not in by_role:
            continue
        if _es_de_red(by_role[a]) and not _es_de_red(by_role[z]):
            proveedores[z].add(a)
        elif _es_de_red(by_role[z]) and not _es_de_red(by_role[a]):
            proveedores[a].add(z)

    etapas = {role: _etapa(node.get("stage"), 1)
              for role, node in by_role.items() if _es_de_red(node)}
    for role, node in by_role.items():
        if role in etapas:
            continue
        minima = 1 + max((etapas[p] for p in proveedores[role]), default=0)
        etapas[role] = _etapa(node.get("stage"), minima)
    return {role: {"stage": etapas[role],
                   "after": list(by_role[role].get("after") or sorted(proveedores[role]))}
            for role in by_role}


def _validate_orden(lab: dict) -> None:
    """Un nodo no arranca antes que el equipo de red que le da la dirección."""
    by_role = {n["role"]: n for n in lab["nodes"]
               if isinstance(n, dict) and isinstance(n.get("role"), str)}
    for link in lab.get("cables") or []:
        a, z = _punta(link, "a"), _punta(link, "z")
        for proveedor, deudor in ((a, z), (z, a)):
            if proveedor not in by_role or deudor not in by_role:
                continue
            if not _es_de_red(by_role[proveedor]) or _es_de_red(by_role[deudor]):
                continue
            if by_role[deudor]["stage"] <= by_role[proveedor]["stage"]:
                raise LabError(
                    f"el nodo {deudor!r} declara etapa {by_role[deudor]['stage']} y el cable dice que "
                    f"{proveedor!r} (etapa {by_role[proveedor]['stage']}) le da la red: no puede "
                    "arrancar antes"
                )


def _cables_de_texto(declarados) -> list:
    """Los cables escritos como se leen: `equipo:boca -> equipo:boca` (una línea por cable).

    La línea dice el cable de izquierda a derecha —qué boca de qué equipo con qué boca de
    qué equipo— y se lee como se lee el cable. Cada cable se declara **una vez**: no se
    repite el mismo cable en los dos equipos, que serían dos verdades esperando a
    contradecirse.

    Aquí sólo se parte el texto. Que el equipo exista, que la boca exista en su aparato y
    que la boca esté declarada en `networks` lo comprueba `_validate_links`, que es quien
    tiene los nodos delante: así el error de un cable mal escrito es el que dice qué
    formato se espera, y el de un cable bien escrito pero imposible dice qué sobra.
    """
    if not isinstance(declarados, list) or not declarados:
        raise LabError(
            "'cables' tiene que ser una lista con al menos un cable, uno por línea: "
            "`equipo:boca -> equipo:boca`"
        )
    cables = []
    for i, linea in enumerate(declarados, 1):
        if not isinstance(linea, str):
            # YAML parte en un mapa una línea con dos puntos y espacio (`equipo: boca`):
            # el error lo dice en vez de dejar que parezca un cable raro.
            raise LabError(
                f"el cable {i} se escribe en una línea de texto —`equipo:boca -> "
                f"equipo:boca`— sin espacio después de los dos puntos, y hay {linea!r}"
            )
        if linea.count("->") != 1:
            raise LabError(
                f"el cable {i} ({linea!r}) no dice sus dos puntas con una flecha: "
                "se escribe `equipo:boca -> equipo:boca`"
            )
        izquierda, derecha = (parte.strip() for parte in linea.split("->"))
        cables.append({"a": _punta_de_texto(izquierda, i, "izquierda"),
                       "z": _punta_de_texto(derecha, i, "derecha")})
    return cables


def _punta_de_texto(texto: str, cable: int, lado: str) -> dict:
    """Una punta de la línea (`equipo:boca`) como `{node, port}`.

    La boca se queda como la escribió quien declaró: una cifra es un número —un puesto no
    tiene nombre de boca, tiene tarjetas numeradas— y el nombre de una boca de aparato
    (`ether1`, `sfp-sfpplus1`) se queda en texto, que es como lo llama RouterOS.
    """
    partes = texto.split(":")
    if len(partes) != 2 or not partes[0].strip() or not partes[1].strip():
        raise LabError(
            f"la punta {lado} del cable {cable} ({texto!r}) se escribe `equipo:boca`: "
            "el nombre del equipo, dos puntos y la boca"
        )
    equipo, boca = partes[0].strip(), partes[1].strip()
    if boca.isdigit():
        return {"node": equipo, "port": int(boca)}
    return {"node": equipo, "port": boca}


def normalizar(lab: dict) -> dict:
    """El laboratorio con lo derivable ya derivado, sin tocar lo declarado.

    Tres cosas que se pueden saber sin preguntarlas: el `type` de cada nodo (sus dos
    primeras letras), los valores de fábrica de su tipo (`por_defecto`) y la dirección de
    un equipo final que no dice nada (`dhcp`). Lo declarado siempre manda sobre el
    defecto; lo que no se puede derivar —`networks`, `reserve`, una dirección fija— se
    queda como está.
    """
    if not isinstance(lab, dict):
        return lab
    # Los cables se declaran como se leen —una línea por cable— y aquí pasan a la forma
    # con la que trabaja el motor: dos puntas con nombre y boca. Se hace antes de nada
    # porque el cableado decide el orden de arranque, y un cable mal escrito tiene que
    # leerse como tal, no como un fallo de la derivación.
    if any(isinstance(c, str) for c in (lab.get("cables") or [])):
        con_cables = dict(lab)
        con_cables["cables"] = _cables_de_texto(lab.get("cables"))
        lab = con_cables
    defectos = lab.get("por_defecto") or {}
    nodos = lab.get("nodes")
    if not isinstance(nodos, list):
        return lab
    nuevos = []
    for node in nodos:
        if not isinstance(node, dict):
            nuevos.append(node)
            continue
        tipo = node.get("type") or tipo_de_role(node.get("role"))
        base = defectos.get(tipo) if tipo in defectos else None
        nuevo = _mezclar(base, node) if isinstance(base, dict) else dict(node)
        if tipo is not None and "type" not in nuevo:
            nuevo["type"] = tipo
        if nuevo.get("type") in TIPOS_QUE_PIDEN_DIRECCION and "address" not in nuevo:
            nuevo["address"] = "dhcp"
        nuevos.append(nuevo)
    copia = dict(lab)
    copia["nodes"] = nuevos
    copia.pop("por_defecto", None)
    # El orden ya no se declara: un nodo final no puede arrancar antes que el equipo de red
    # que le da la dirección, y eso lo dice el cable (ADR 0047). Lo declarado manda.
    orden = orden_de_arranque(copia)
    for nuevo in nuevos:
        role = nuevo.get("role") if isinstance(nuevo, dict) else None
        # Un rol que no es texto lo rechaza `_validate_node` con su motivo; aquí no se
        # consulta, porque una lista como clave revienta antes de que pueda explicarlo.
        if not isinstance(role, str) or role not in orden:
            continue
        nuevo.setdefault("stage", orden[role]["stage"])
        if not nuevo.get("after") and orden[role]["after"]:
            nuevo["after"] = orden[role]["after"]
    return copia


def validate(lab: dict, env: dict) -> None:
    """Rechaza lo que el motor no entiende, con el motivo y el sitio."""
    validate_observabilidad(env)
    validate_dns(env)
    if not isinstance(lab, dict):
        raise LabError("la declaración tiene que ser un mapa YAML")
    unknown = set(lab) - LAB_KEYS
    if unknown:
        # El formato viejo —una lista de dos puntas por cable— se nombra en el error: quien
        # llegue con un laboratorio de antes tiene que saber qué escribir ahora.
        if "links" in unknown:
            raise LabError(
                "'links' ya no se declara: los cables van en 'cables', uno por línea y de "
                "izquierda a derecha (`equipo:boca -> equipo:boca`)"
            )
        raise LabError(
            f"clave desconocida en la declaración: {', '.join(sorted(unknown))}. "
            f"Se admite: {', '.join(sorted(LAB_KEYS))}"
        )
    kind = lab.get("kind", "topology")
    if kind not in KINDS:
        raise LabError(f"el laboratorio declara 'kind' {kind!r}, que no existe. Se admite: {', '.join(sorted(KINDS))}")
    # A partir de aquí se trabaja con lo derivable ya derivado: el tipo de cada nodo, sus
    # valores de fábrica, la dirección que pide un equipo final y el orden que impone el
    # cableado (ADR 0047). Lo declarado no cambia.
    if lab.get("por_defecto") is not None:
        _validate_por_defecto(lab["por_defecto"])
    lab = normalizar(lab)
    if kind == "control":
        _validate_control(lab, env)
        return

    for key in ("lab", "networks", "nodes"):
        if key not in lab:
            raise LabError(f"la declaración no tiene '{key}', y sin eso no hay laboratorio")

    name = lab["lab"]
    if not isinstance(name, str) or not LAB_NAME_RE.match(name):
        raise LabError(
            f"el nombre del laboratorio {name!r} no vale: una letra y un título que se lee, "
            "en minúsculas y con guion bajo"
        )

    spaces = lab.get("address_spaces") or []
    if not isinstance(spaces, list) or not spaces:
        raise LabError("'address_spaces' tiene que ser una lista con al menos un CIDR")
    nets = []
    for space in spaces:
        try:
            nets.append(ipaddress.ip_network(space, strict=False))
        except ValueError as exc:
            raise LabError(f"espacio de direcciones inválido {space!r}: {exc}") from exc
    for i, a in enumerate(nets):
        for b in nets[i + 1:]:
            if a.overlaps(b):
                raise LabError(
                    f"los espacios {a} y {b} del laboratorio '{name}' se pisan: "
                    "cada laboratorio tiene que tener espacios disjuntos"
                )
    mgmt = ipaddress.ip_network(env["management"]["address_space"], strict=False)
    for space in nets:
        if space.overlaps(mgmt):
            raise LabError(
                f"el espacio {space} pisa la red de gestión {mgmt}, que no pertenece a ningún "
                "laboratorio: elige otro rango"
            )

    declared_networks = lab["networks"]
    if not isinstance(declared_networks, list) or not declared_networks:
        raise LabError("'networks' tiene que ser una lista con al menos una red")
    seen = set()
    by_name = {}
    # Las salidas vistas hasta ahora, con su tramo: dos salidas del mismo laboratorio
    # no pueden pisarse, y el solapamiento no siempre es un bloque idéntico.
    salidas_vistas: list[tuple[str, ipaddress.IPv4Network | ipaddress.IPv6Network]] = []
    for net in declared_networks:
        if not isinstance(net, dict):
            raise LabError(f"una red tiene que ser un mapa, y hay {net!r}")
        extra = set(net) - NETWORK_KEYS
        if extra:
            raise LabError(f"clave desconocida en la red {net.get('name')!r}: {', '.join(sorted(extra))}")
        if "name" not in net or "address" not in net:
            raise LabError(f"la red {net!r} necesita 'name' y 'address'")
        if net["name"] in seen:
            raise LabError(f"la red {net['name']!r} está declarada dos veces")
        forma = net.get("shape")
        if forma is not None and forma not in NETWORK_SHAPES:
            raise LabError(
                f"la red {net['name']!r} declara shape {forma!r}: las formas son "
                f"{', '.join(sorted(NETWORK_SHAPES))}")
        seen.add(net["name"])
        try:
            cidr = ipaddress.ip_network(net["address"], strict=False)
        except ValueError as exc:
            raise LabError(f"la red {net['name']!r} tiene una dirección inválida: {exc}") from exc
        if net.get("exit"):
            # Una salida no es una red del laboratorio: es su frontera. No cabe en sus
            # espacios —no es suya—, sino en el espacio de salida del entorno, y se
            # dibuja como nube porque no está dentro de la casa.
            salon = (env.get("salida") or {}).get("address_space")
            if not salon:
                raise LabError(
                    f"la red {net['name']!r} declara exit, y el entorno no tiene salida: "
                    "no hay 'salida' en netlabs.yml de la que sacar su espacio"
                )
            # La salida se prueba con un paquete que salga y vuelva, y para que su silencio
            # signifique algo el destino tiene que contestar a ICMP. Eso no se puede deducir
            # de ninguna otra clave —un resolutor sirve consultas y puede descartar ping—, así
            # que lo declara el sitio, que es quien lo sabe, y aquí se exige antes de
            # desplegar: sin destino no hay prueba, y una salida sin prueba es una promesa.
            prueba = (env.get("salida") or {}).get("prueba")
            if not prueba:
                raise LabError(
                    f"la red {net['name']!r} declara exit, y el entorno no declara "
                    "'salida.prueba': el sondeo de salida pregunta desde el router a una "
                    "dirección que el sitio garantice que contesta a ICMP por esa pata; sin "
                    "ella no hay con qué demostrar que la sede sale"
                )
            try:
                destino = ipaddress.ip_address(str(prueba))
            except ValueError as exc:
                raise LabError(
                    f"el entorno declara 'salida.prueba: {prueba}' y eso no es una "
                    f"dirección: {exc}"
                ) from exc
            # La salida que se prueba es IPv4: el guion del nodo enciende el reenvío y pone
            # `MASQUERADE` de esa familia, y el motor escribe las rutas de la pata en
            # `/rest/ip/route`. Un destino IPv6 pasaría aquí y reventaría al desplegar, con
            # un mensaje que manda revisar una traducción que no tiene nada que ver.
            if destino.version != 4:
                raise LabError(
                    f"el entorno declara 'salida.prueba: {prueba}' y eso es una dirección "
                    "IPv6: la salida que se prueba es IPv4 —el nodo traduce con "
                    "`MASQUERADE` y su reenvío, y el router pone sus rutas en "
                    "`/rest/ip/route`—, así que ese destino no se alcanza desde la pata de "
                    "salida. Declara una dirección IPv4 pública"
                )
            # Una dirección de casa contesta aunque el nodo no traduzca: la puerta del
            # tramo de salida responde al ping porque el filtro del nodo se lo permite
            # expresamente (ADR 0018), y la red de gestión y la LAN del hipervisor están a
            # un salto. Elegir una de ellas deja pasar el `apply` sin demostrar la salida
            # que el sitio anuncia —el silencio tiene que significar «no sale»—, así que el
            # destino es público o no hay prueba.
            if not destino.is_global:
                raise LabError(
                    f"el entorno declara 'salida.prueba: {prueba}' y eso no es una "
                    "dirección pública: una dirección de casa contesta aunque el nodo no "
                    "traduzca (la puerta del tramo responde al ping por el filtro del nodo, "
                    "ADR 0018), así que desde ella no se prueba la salida. Declara una "
                    "dirección de internet que conteste a ICMP por la pata de salida"
                )
            salida = ipaddress.ip_network(salon, strict=False)
            if not cidr.subnet_of(salida):
                raise LabError(
                    f"la salida {net['name']!r} ({cidr}) no cabe en el espacio de salida "
                    f"del entorno ({salida})"
                )
            if forma != "cloud":
                raise LabError(
                    f"la salida {net['name']!r} se dibuja como nube: declara 'shape: cloud', "
                    "que es lo que la saca de las áreas de la casa"
                )
            # Dos salidas del mismo laboratorio son dos fronteras distintas: si sus
            # tramos se solapan, el motor crea dos puentes con dirección dentro del mismo
            # rango y las respuestas del trozo compartido pueden volver por el puente
            # equivocado. No basta con rechazar los bloques idénticos —un /24 y un /25
            # dentro de él no lo son—, así que se rechaza cualquier solapamiento.
            for otra_nombre, otra_red in salidas_vistas:
                if cidr.overlaps(otra_red):
                    raise LabError(
                        f"la salida {net['name']!r} ({cidr}) se solapa con la salida "
                        f"{otra_nombre!r} ({otra_red}): dos tramos de salida no pueden "
                        "pisarse, o compartirían puente y puerta"
                    )
            salidas_vistas.append((net["name"], cidr))
        elif not any(cidr.subnet_of(space) for space in nets):
            raise LabError(
                f"la red {net['name']!r} ({cidr}) no cabe en ningún espacio declarado en "
                f"'address_spaces' ({', '.join(str(s) for s in nets)})"
            )
        # Dos redes en el mismo bloque no son dos áreas: el plano reparte jerarquía por
        # contención y las toma una dentro de otra, así que se queda sin raíz y revienta
        # con un error interno. Se dice aquí, con las dos redes delante.
        if cidr in by_name.values():
            otra = next(n for n, suya in by_name.items() if suya == cidr)
            raise LabError(
                f"la red {net['name']!r} repite el CIDR {cidr}, que ya es de {otra!r}: "
                "dos áreas con la misma dirección no se pueden anidar"
            )
        by_name[net["name"]] = cidr

    nodes = lab["nodes"]
    if not isinstance(nodes, list) or not nodes:
        raise LabError("'nodes' tiene que ser una lista con al menos un nodo")
    roles = set()
    for node in nodes:
        _validate_node(node, by_name, roles, {n["name"] for n in lab["networks"] if n.get("exit")})
        # El área `agente` expande a un repositorio, un paquete, un fichero y un servicio:
        # si el nodo ya declara alguno de ellos, el plan llevaría dos verdades para el
        # mismo ajuste y se rechaza aquí, antes de desplegar nada.
        _validate_agente_no_pisa(node, env)
        roles.add(node["role"])

    for node in nodes:
        for after in node.get("after") or []:
            if after not in roles:
                raise LabError(
                    f"el nodo {node['role']!r} espera a {after!r}, que no está declarado en el laboratorio"
                )
    _reject_stage_cycles(nodes)
    # La forma del cable se comprueba antes de derivar nada de él: si está mal escrita,
    # el error que se lee es el que dice qué formato se espera, no uno de la derivación.
    _validate_links(lab)
    _validate_orden(lab)
    _validate_reservas(lab, by_name)


def _validate_control(lab: dict, env: dict) -> None:
    """Un laboratorio de control: el servicio persistente, sin topología.

    No declara espacios ni cables porque no dibuja una red: su nodo vive en la
    red de gestión, que no pertenece a ningún laboratorio. Su nombre sigue la misma
    regla que el de cualquier laboratorio —una letra y un título— y su nodo se llama
    por el servicio que declara, no por el patrón de un equipo.
    """
    name = lab["lab"]
    if not isinstance(name, str) or not LAB_NAME_RE.match(name):
        raise LabError(
            f"el nombre del laboratorio de control {name!r} no vale: una letra y un "
            "título que se lee, en minúsculas y con guion bajo"
        )
    for key in ("address_spaces", "networks", "cables"):
        if key in lab:
            raise LabError(
                f"el laboratorio de control {name!r} no declara '{key}': no dibuja una "
                "topología; su nodo vive en la red de gestión"
            )
    nodes = lab.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise LabError("'nodes' tiene que ser una lista con al menos un nodo")
    if len(nodes) > 1:
        raise LabError(
            f"el laboratorio de control {name!r} declara {len(nodes)} nodos: un laboratorio "
            "de control es el servicio persistente, y hay uno"
        )
    roles = set()
    for node in nodes:
        _validate_control_node(node, roles)
        roles.add(node["role"])


def _validate_control_node(node: dict, roles: set) -> None:
    if not isinstance(node, dict):
        raise LabError(f"un nodo tiene que ser un mapa, y hay {node!r}")
    extra = set(node) - NODE_KEYS
    if extra:
        raise LabError(f"clave desconocida en el nodo {node.get('role')!r}: {', '.join(sorted(extra))}")
    for key in ("role", "type", "stage"):
        if key not in node:
            raise LabError(f"el nodo {node.get('role')!r} no tiene '{key}', y es obligatorio")
    role = node["role"]
    if not isinstance(role, str) or not CONTROL_NODE_RE.match(role):
        raise LabError(
            f"el nombre del nodo de control {role!r} no vale: se llama por el servicio "
            "que declara el laboratorio, en minúsculas, con números y guiones"
        )
    if role in roles:
        raise LabError(f"el nodo {role!r} está declarado dos veces: es el servicio persistente y hay uno")
    if node["type"] != "control":
        raise LabError(
            f"el nodo {role!r} de un laboratorio de control declara tipo {node['type']!r}: "
            "sólo se admite 'control'"
        )
    if not isinstance(node["stage"], int) or isinstance(node["stage"], bool) or node["stage"] < 1:
        raise LabError(f"el nodo {role!r} tiene que declarar 'stage' como entero >= 1")
    if "networks" in node:
        raise LabError(
            f"el nodo {role!r} no declara 'networks': su única pata es la red de gestión"
        )
    address = node.get("address", "management")
    if address != "management":
        raise LabError(
            f"el nodo {role!r} tiene 'address' {address!r}: en un laboratorio de control la "
            "dirección se deriva del vmid en la red de gestión"
        )
    resources = node.get("resources") or {}
    if not isinstance(resources, dict):
        raise LabError(f"'resources' del nodo {role!r} tiene que ser un mapa")
    unknown = set(resources) - {"cores", "memory", "disk"}
    if unknown:
        raise LabError(f"recurso desconocido en {role!r}: {', '.join(sorted(unknown))}")
    for key, value in resources.items():
        if not isinstance(value, int) or value <= 0:
            raise LabError(f"el recurso {key!r} del nodo {role!r} tiene que ser un entero positivo")
    if "image" in node and not isinstance(node["image"], str):
        raise LabError(f"'image' del nodo {role!r} tiene que ser texto")
    configure = node.get("configure") or {}
    if not isinstance(configure, dict):
        raise LabError(f"'configure' del nodo {role!r} tiene que ser un mapa de áreas")
    for area in configure:
        # El invitado de gestión ya lleva el agente del sitio —es la vista—, y el área
        # `agente` lo instalaría en el mismo sitio donde corre el servicio: se rechaza
        # en vez de escribir dos veces lo mismo.
        if area == "agente":
            raise LabError(
                f"el nodo {role!r} declara el área 'agente': el invitado de gestión ya "
                "es la vista y ya lleva su agente, así que declararlo aquí lo escribiría "
                "dos veces. El agente se declara en los nodos finales Linux"
            )
        if area not in AREAS["linux"]:
            raise LabError(
                f"el nodo {role!r} declara el área {area!r}, que no existe para su tipo. "
                f"Se admite: {', '.join(sorted(AREAS['linux']))}"
            )
    for area, body in configure.items():
        _validate_area(role, area, body, {})


def _validate_links(lab: dict) -> None:
    """Cada cable une dos puertos, y cada puerto del laboratorio va en un cable.

    Un puente es un cable tonto: no tiene dirección, ni puerta, ni MAC. Por eso
    la declaración no puede dejar puertos sueltos —un puerto sin cable no es una
    red, es un olvido— ni unir dos puertos de redes distintas, que sería un
    cable que mezcla dos planes de direcciones sin decirlo.

    Un puerto se llama con una o dos cifras: el nombre del cable tiene que caber en
    los 15 caracteres de un nombre de interfaz de Linux —la letra del laboratorio y
    las dos puntas, que llevan la `p` solo si el puerto es de una cifra (`rte1p9`,
    `rte110`)—. De ahí que un equipo no pueda tener más de 99 puertos cableados, y
    que se diga aquí.
    """
    links = lab.get("cables")
    if not isinstance(links, list) or not links:
        raise LabError(
            "'cables' tiene que ser una lista con al menos un cable: "
            "cada cable une dos puertos y se convierte en un puente"
        )
    by_role = {n["role"]: n for n in lab["nodes"]
               if isinstance(n, dict) and isinstance(n.get("role"), str)}
    # Una salida no es un cable: no se une a nada de dentro (se usa más abajo).
    salidas = {n["name"] for n in lab["networks"] if n.get("exit")}
    used = set()
    for i, link in enumerate(links, 1):
        ends = []
        for end in ("a", "z"):
            body = link[end]
            node = by_role.get(body["node"])
            if node is None:
                raise LabError(
                    f"el cable {i} cita el nodo {body['node']!r}, que no está declarado"
                )
            port = body["port"]
            if tiene_modelo(node):
                # En un aparato de catálogo la punta nombra la BOCA (`sfp-sfpplus1`), no un
                # número: es lo que hace que el cable caiga en la boca que el aparato llama
                # así. Una boca que el aparato no tiene —o que no está cableada— es un error.
                bocas = {b["name"] for b in bocas_de(node)}
                if not isinstance(port, str) or port not in bocas:
                    raise LabError(
                        f"el cable {i} pide la boca {port!r} de {body['node']!r}, que no "
                        f"existe en su aparato: sus bocas son {', '.join(sorted(bocas))}"
                    )
                if port not in (node.get("networks") or {}):
                    raise LabError(
                        f"el cable {i} usa la boca {port!r} de {body['node']!r}, que no "
                        "está declarada en 'networks': sólo las bocas declaradas llevan cable"
                    )
            else:
                if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 99:
                    raise LabError(
                        f"el puerto de {body['node']!r} tiene que ser un entero de 1 a 99: "
                        "el nombre del cable lleva la punta con su puerto y tiene que caber "
                        "en los 15 caracteres de un nombre de interfaz de Linux"
                    )
                if port > len(node["networks"]):
                    raise LabError(
                        f"el nodo {body['node']!r} declara {len(node['networks'])} puerto(s) "
                        f"y el cable {i} pide el puerto {port}"
                    )
            key = (body["node"], port)
            if key in used:
                raise LabError(
                    f"la boca {etiqueta_de_pata(node, port)} de {body['node']!r} está en dos "
                    "cables: cada boca es un cable"
                )
            used.add(key)
            ends.append((node, port))
        red_a = red_de_pata(ends[0][0], ends[0][1])
        red_z = red_de_pata(ends[1][0], ends[1][1])
        if red_a in salidas or red_z in salidas:
            raise LabError(
                f"el cable {i} usa {red_a if red_a in salidas else red_z!r}, que es una "
                "salida a la red pública: una salida tiene una sola punta —el router que se "
                "asoma— y no se cablea"
            )
        if red_a != red_z:
            raise LabError(
                f"el cable {i} une {ends[0][0]['role']!r} {etiqueta_de_pata(ends[0][0], ends[0][1])} "
                f"({red_a}) con {ends[1][0]['role']!r} {etiqueta_de_pata(ends[1][0], ends[1][1])} "
                f"({red_z}): las dos puntas tienen que "
                "estar en la misma red; si quieres unir dos redes, eso es un router, no un cable"
            )
    for node in lab["nodes"]:
        for boca, red in patas_declaradas(node):
            # Una salida no lleva cable: tiene una sola punta, y su puente lo pone el
            # entorno. Las demás bocas sí: una boca sin cable no tiene por dónde ir.
            if red in salidas:
                continue
            if (node["role"], boca) not in used:
                raise LabError(
                    f"la boca {etiqueta_de_pata(node, boca)} de {node['role']!r} no está en "
                    "ningún cable: un puente es un cable, y una boca sin cable no tiene por dónde ir"
                )


def _check_device_name(role: str, kind: str) -> None:
    """El nombre de un equipo lo dice todo: tipo, función y ordinal.

    Dos letras iguales al código del tipo declarado, una letra de función que exista
    para ese tipo, y el ordinal. Si el nombre y el tipo no cuentan lo mismo se para
    aquí: un nombre de switch en un nodo declarado router miente sobre lo que se va a
    desplegar, y ese nombre viaja al hostname del invitado, a su nombre en Proxmox y a
    las puntas de sus cables.
    """
    match = DEVICE_RE.match(role)
    if match is None:
        raise LabError(
            f"el nombre del equipo {role!r} no vale: dos letras de tipo, una de función y "
            "el ordinal (el segundo equipo de una misma clase termina en 2)"
        )
    code, funcion, _orden = match.groups()
    if code != TYPES[kind]["code"]:
        raise LabError(
            f"el nombre del equipo {role!r} empieza por {code!r} y el nodo se declara de "
            f"tipo {kind!r}, cuyo código es {TYPES[kind]['code']!r}: el nombre y el tipo "
            "tienen que contar lo mismo"
        )
    funciones = TYPES[kind]["functions"]
    if funcion not in funciones:
        permite = ", ".join(f"{letra} ({significa})" for letra, significa in sorted(funciones.items()))
        raise LabError(
            f"la función {funcion!r} de {role!r} no existe para un {kind}: se admite {permite}"
        )


def _validate_modelo(node: dict) -> None:
    """El aparato que un equipo declara: que exista, que case con su tipo y que quepa.

    Un `model` que no está en el catálogo es un error, no un aparato que se inventa: el
    catálogo es el vocabulario cerrado de lo que se puede emular. Y un aparato que no
    cabe entero en un invitado —más tarjetas que las que la MAC derivada admite— pide
    que el equipo declare `bocas: cableadas`: se dice aquí, que es gratis, en vez de
    que el plan reviente al derivar la tarjeta que no cabe.
    """
    if "model" not in node:
        if "puertos" in node:
            raise LabError(
                f"el nodo {node.get('role')!r} declara 'puertos' y no declara 'model': el "
                "estado de las bocas se dice de un aparato del catálogo, y sin aparato no "
                "hay bocas que nombrar"
            )
        return
    role = node.get("role")
    kind = node.get("type")
    modelo = node["model"]
    if not isinstance(modelo, str) or not modelo.strip():
        raise LabError(
            f"el 'model' del nodo {role!r} tiene que ser el nombre de un aparato del "
            f"catálogo. Modelos disponibles: {', '.join(sorted(CATALOGO))}"
        )
    ficha = CATALOGO.get(modelo)
    if ficha is None:
        raise LabError(
            f"el nodo {role!r} declara el modelo {modelo!r}, que no está en el catálogo "
            f"de aparatos. Modelos disponibles: {', '.join(sorted(CATALOGO))}"
        )
    # Un cortafuegos no es otro aparato: es un router haciendo sólo de cortafuegos, y
    # por eso se emula con el mismo modelo. Lo que cambia es la responsabilidad —y las
    # áreas que declara—, no el hardware; pedirle un aparato que no existe obligaría a
    # inventarse una ficha.
    if kind != ficha["type"] and not (kind == "firewall" and ficha["type"] == "router"):
        raise LabError(
            f"el nodo {role!r} se declara {kind!r} y el modelo {modelo!r} es un "
            f"{ficha['type']!r}: el aparato y el tipo del nodo tienen que contar lo mismo"
        )
    cuantas = len(ficha["ports"])
    emular = node.get("bocas", "completas")
    if emular not in BOCAS:
        raise LabError(
            f"'bocas' del nodo {role!r} tiene que ser uno de {', '.join(sorted(BOCAS))}"
        )
    if emular == "completas" and cuantas > EMULACION_MAX_BOCAS:
        ejemplo = next((m for m, f in CATALOGO.items()
                        if len(f["ports"]) <= EMULACION_MAX_BOCAS and f["type"] == kind), None)
        raise LabError(
            f"el modelo {modelo!r} de {role!r} tiene {cuantas} bocas y un invitado no admite "
            f"más de {EMULACION_MAX_BOCAS} tarjetas de red además de la de gestión, así que "
            "no cabe entero. Declara `bocas: cableadas` para emular sólo las patas cableadas"
            + (f", o elige un aparato del catálogo que sí quepa (por ejemplo {ejemplo})" if ejemplo else "")
        )

    # La última boca de cobre es la de gestión: lleva el cable al switch de gestión y no
    # es una boca del laboratorio. Cablearla sería pedir dos dueños para el mismo puerto.
    gestion = boca_de_gestion(node)
    if gestion is not None and gestion in {b for b, _ in patas_declaradas(node)}:
        raise LabError(
            f"el nodo {role!r} cablea la boca {gestion!r}, que es la de gestión —la última "
            f"de cobre de un {modelo}— y ese cable va al puente de gestión, no al "
            "laboratorio. O se le da un aparato con más bocas de cobre, o se cablea otra"
        )

    # El estado de las bocas: o se deriva del cableado, o se dice boca a boca. Lo que no
    # vale es decirlo mal —una boca que el aparato no tiene, un estado que no es up/down,
    # o apagar la boca que lleva el cable—, y eso se dice aquí, antes de desplegar.
    if "puertos" in node:
        puertos = node["puertos"]
        if not isinstance(puertos, dict) or not puertos:
            raise LabError(
                f"'puertos' del nodo {role!r} tiene que ser un mapa boca->estado, y hay {puertos!r}"
            )
        nombres = {b["name"] for b in ficha["ports"]}
        cableadas = {b for b, _ in patas_declaradas(node)}
        # Lo que el invitado tendrá de verdad: con `bocas: cableadas` no hay tarjeta para
        # una boca libre. Aceptar su estado sería aceptar una reserva encendida que nunca
        # se va a escribir, y el `apply` terminaría con menos aparato del que el
        # laboratorio cree haber pedido.
        emuladas = {b["name"] for b in tarjetas_de(node)}
        gestion_declarada = boca_de_gestion(node)
        if gestion_declarada is not None and gestion_declarada in puertos:
            raise LabError(
                f"el nodo {role!r} declara 'puertos: {gestion_declarada}' y ésa es la boca de "
                "gestión —la última de cobre del aparato—: su estado no lo decide el "
                "laboratorio, lo pone el cable que va al puente de gestión"
            )
        for boca, dicho in puertos.items():
            if boca not in nombres:
                raise LabError(
                    f"el nodo {role!r} declara 'puertos: {boca}', y el {modelo} no tiene esa "
                    f"boca. Sus bocas son {', '.join(sorted(nombres))}"
                )
            if boca not in emuladas:
                raise LabError(
                    f"el nodo {role!r} declara 'puertos: {boca}: {dicho}' y su aparato "
                    f"emula sólo las bocas cableadas ('bocas: cableadas'): {boca} no "
                    "existe en el invitado y su estado no se podría escribir. Sus bocas "
                    f"emuladas son {', '.join(sorted(emuladas))}"
                )
            # El estado tiene que ser texto antes de buscarlo en el vocabulario: una lista
            # o un mapa de YAML no son un estado inválido, son un valor que ni siquiera se
            # puede comparar, y el usuario perdería el mensaje que nombra la boca.
            if not isinstance(dicho, str) or dicho not in PUERTOS:
                raise LabError(
                    f"el estado de la boca {boca!r} del nodo {role!r} es {dicho!r} y tiene "
                    f"que ser uno de {', '.join(sorted(PUERTOS))}"
                )
            if dicho == "down" and boca in cableadas:
                raise LabError(
                    f"el nodo {role!r} apaga la boca {boca}, y ésa lleva cable: un puerto "
                    "apagado no pasa tráfico. Quita el cable de 'networks' o deja la boca "
                    "encendida"
                )


def _validate_node(node: dict, networks: dict, roles: set, salidas: set | None = None) -> None:
    if not isinstance(node, dict):
        raise LabError(f"un nodo tiene que ser un mapa, y hay {node!r}")
    extra = set(node) - NODE_KEYS
    if extra:
        raise LabError(f"clave desconocida en el nodo {node.get('role')!r}: {', '.join(sorted(extra))}")
    if "role" not in node:
        raise LabError(f"el nodo {node.get('role')!r} no tiene 'role', y es obligatorio")
    role = node["role"]
    # El tipo del nombre se mira antes que el resto: un rol que no es texto no se puede
    # consultar como clave ni comparar, y decir «tiene que ser texto» es lo que se corrige.
    if not isinstance(role, str):
        raise LabError(f"el nombre del equipo {role!r} no vale: tiene que ser texto")
    for key in ("type", "stage", "networks"):
        if key not in node:
            raise LabError(f"el nodo {node.get('role')!r} no tiene '{key}', y es obligatorio")
    if role in roles:
        raise LabError(f"el nombre del equipo {role!r} está declarado dos veces: es el contrato de referencia")
    kind = node["type"]
    if kind not in TYPES:
        raise LabError(
            f"el nodo {role!r} declara tipo {kind!r}, que no existe. "
            f"Se admite: {', '.join(sorted(TYPES))}"
        )
    _check_device_name(role, kind)
    if not isinstance(node["stage"], int) or isinstance(node["stage"], bool) or node["stage"] < 1:
        raise LabError(f"el nodo {role!r} tiene que declarar 'stage' como entero >= 1")

    _validate_modelo(node)

    nets = node["networks"]
    if tiene_modelo(node):
        # Un aparato de catálogo declara sus patas como mapa boca -> red: el cable dice
        # a qué boca va, y sólo ésas llevan cable. Un cable a una boca que el aparato no
        # tiene es un error que aquí se ve, con las bocas que sí tiene.
        if not isinstance(nets, dict) or not nets:
            raise LabError(
                f"el nodo {role!r} declara 'model' y sus patas tienen que ser un mapa "
                "boca -> red (por ejemplo `ether1: ny`), no una lista: cada cable tiene "
                "que decir a qué boca del aparato va"
            )
        bocas = {b["name"] for b in bocas_de(node)}
        for boca in nets:
            if boca not in bocas:
                raise LabError(
                    f"el nodo {role!r} cablea la boca {boca!r}, que el aparato "
                    f"{node['model']!r} no tiene: sus bocas son {', '.join(sorted(bocas))}"
                )
        if len(nets) > 99:
            raise LabError(
                f"el nodo {role!r} cablea {len(nets)} bocas: el nombre del cable lleva el "
                "ordinal de cada punta y tiene que caber en 15 caracteres, así que no "
                "caben más de 99 patas cableadas por equipo"
            )
        nets = list(nets.values())
    else:
        if "bocas" in node:
            raise LabError(
                f"el nodo {role!r} declara 'bocas' sin 'model': sin un aparato del catálogo "
                "no hay bocas que emular más allá de las patas que declara"
            )
        if not isinstance(nets, list) or not nets:
            raise LabError(f"el nodo {role!r} no declara ninguna red: no tendría por dónde hablar")
    for net in nets:
        if net not in networks:
            raise LabError(
                f"el nodo {role!r} usa la red {net!r}, que no está declarada en 'networks' "
                f"({', '.join(sorted(networks)) or 'ninguna'})"
            )
    if kind in ("router", "firewall") and len(set(nets)) != len(nets):
        raise LabError(
            f"el nodo {role!r} declara una red repetida: un router enruta, no conmuta. "
            "Para varias patas en la misma red, declara un switch"
        )
    if kind == "switch" and len(set(nets)) != 1:
        raise LabError(
            f"el nodo {role!r} es un switch y declara {len(set(nets))} redes: un switch es "
            "un solo dominio de difusión; para unir dos redes, un router"
        )

    address = node.get("address")
    if address is None:
        # Un equipo de red no lleva dirección de laboratorio: su gestión se deriva
        # del vmid y va por la pata OOB. Sólo un puesto o un servidor declaran una.
        if not TYPES[kind]["network_device"]:
            raise LabError(f"el nodo {role!r} no declara 'address' (un CIDR o 'dhcp')")
    elif address == "dhcp":
        if TYPES[kind]["network_device"]:
            raise LabError(
                f"el nodo {role!r} es un equipo de red y no puede pedir dirección: "
                "su dirección de gestión se deriva de su vmid"
            )
    else:
        try:
            ip = ipaddress.ip_interface(address)
        except ValueError as exc:
            raise LabError(f"el nodo {role!r} tiene una dirección inválida {address!r}: {exc}") from exc
        if not any(ip.network.subnet_of(net) for net in networks.values()):
            raise LabError(
                f"la dirección {address} del nodo {role!r} no cae en ninguna red que el nodo declare"
            )
        if TYPES[kind]["network_device"] and len(nets) and ip.ip == networks[nets[0]].network_address + 1:
            pass  # la puerta de la primera red es legítima

    reserve = node.get("reserve")
    if reserve is not None:
        # Una reserva es una dirección fija dentro de una red DHCP: el equipo sigue
        # pidiendo dirección, pero el servidor siempre le da la misma. Sólo tiene
        # sentido en un nodo final que pide por DHCP; en un equipo de red su dirección
        # de gestión ya se deriva del vmid.
        if TYPES[kind]["network_device"]:
            raise LabError(
                f"el nodo {role!r} es un equipo de red y no puede declarar 'reserve': "
                "su dirección de gestión se deriva de su vmid"
            )
        if address != "dhcp":
            raise LabError(
                f"el nodo {role!r} declara 'reserve' y no pide la dirección por DHCP: "
                "'reserve' sólo acompaña a 'address: dhcp'"
            )
        try:
            reservada = ipaddress.ip_address(str(reserve))
        except ValueError as exc:
            raise LabError(
                f"la reserva {reserve!r} de {role!r} no es una dirección: {exc}"
            ) from exc
        if reservada.version != 4:
            raise LabError(f"la reserva {reserve!r} de {role!r} no es IPv4")
        if not any(reservada in networks[n] for n in nets):
            raise LabError(
                f"la reserva {reserve} de {role!r} no cae en ninguna red que el nodo declare"
            )
        for n in nets:
            red = networks[n]
            if reservada in red and reservada not in (red.network_address, red.broadcast_address):
                break
        else:
            raise LabError(
                f"la reserva {reserve} de {role!r} es la dirección de red o de difusión"
            )

    resources = node.get("resources") or {}
    if not isinstance(resources, dict):
        raise LabError(f"'resources' del nodo {role!r} tiene que ser un mapa")
    unknown = set(resources) - {"cores", "memory", "disk"}
    if unknown:
        raise LabError(f"recurso desconocido en {role!r}: {', '.join(sorted(unknown))}")
    for key, value in resources.items():
        if not isinstance(value, int) or value <= 0:
            raise LabError(f"el recurso {key!r} del nodo {role!r} tiene que ser un entero positivo")

    if "image" in node and not isinstance(node["image"], str):
        raise LabError(f"'image' del nodo {role!r} tiene que ser texto")

    configure = node.get("configure") or {}
    if not isinstance(configure, dict):
        raise LabError(f"'configure' del nodo {role!r} tiene que ser un mapa de áreas")
    allowed = AREAS["routeros"] if kind in ("router", "switch", "firewall") else AREAS["linux"]
    for area in configure:
        if area not in allowed:
            raise LabError(
                f"el nodo {role!r} declara el área {area!r}, que no existe para su tipo. "
                f"Se admite: {', '.join(sorted(allowed))}"
            )
    for area, body in configure.items():
        _validate_area(role, area, body, networks, salidas, nets)

    # Un nodo que declara el área `agente` se converge por SSH contra su dirección: ahí
    # se instala el paquete y ahí se apaga su servicio. Un `dhcp` sin reserva todavía no
    # tiene ninguna —el servidor se la dará cuando arranque—, así que la puerta del
    # interior se abriría contra un nulo **después** de haber creado el invitado. Se
    # rechaza aquí, que es gratis; el área ausente sigue significando «sin agente».
    if "agente" in configure and address == "dhcp" and node.get("reserve") is None:
        raise LabError(
            f"el nodo {role!r} declara el área 'agente' y pide la dirección por DHCP sin "
            "reserva: el agente se instala y se comprueba por SSH contra su dirección, y "
            "un `dhcp` sin `reserve` no tiene ninguna hasta que arranca. Declara una "
            "dirección estática o una reserva"
        )


def _validate_publicacion(role: str, item: dict, networks: dict, nodo_nets) -> None:
    """Publicar un servicio: lo que llega por una pata se entrega a un equipo de dentro.

    Es la mitad de la traducción que casi nunca se declara y casi siempre existe: sin
    ella, el mundo no llega a nada que no sea el propio router. Se valida con el mismo
    criterio que el filtro: clave cerrada, puerto con protocolo, y el destino tiene que
    ser una dirección, no un nombre —el motor no resuelve por ti—.
    """
    sobran = set(item) - {"in", "protocol", "dst_port", "to", "to_port"}
    if sobran:
        raise LabError(
            f"la publicación de {role!r} lleva {', '.join(sorted(sobran))}, que no se "
            "admite. Se admite: in, protocol, dst_port, to, to_port")
    # El contrato pide texto en la pata de entrada y en el destino: `in: [wan]` no es un
    # nombre de red —el `in` de un `dict` con una lista no revienta hasta la consulta— y
    # un `to: 1234` lo aceptaría `ipaddress` como la IPv4 0.0.4.210, que no es lo escrito.
    entrada = item.get("in")
    if not isinstance(entrada, str):
        raise LabError(
            f"la publicación de {role!r} tiene que decir por qué red entra, como texto: "
            f"`in: <red>`, y lleva {entrada!r}")
    if entrada not in networks:
        raise LabError(
            f"la publicación de {role!r} entra por la red {entrada!r}, que no existe")
    if nodo_nets is not None and entrada not in nodo_nets:
        raise LabError(
            f"la publicación de {role!r} entra por {entrada!r}, que es una red del "
            "laboratorio pero no una pata de este nodo")
    if item.get("protocol") not in ("tcp", "udp"):
        raise LabError(
            f"la publicación de {role!r} tiene que decir `protocol: tcp` o `udp`")
    # Sin `dst_port` no hay nada que publicar: el `apply` lo pediría en `_nat_ops` con un
    # `KeyError` después de haber creado los invitados. `to_port` sí es opcional —se
    # publica el mismo número que entra—, pero el de entrada no lo es.
    if "dst_port" not in item:
        raise LabError(
            f"la publicación de {role!r} no dice por qué puerto entra: falta `dst_port`, "
            "y sin él el router no sabe qué tráfico entregar")
    for clave in ("dst_port", "to_port"):
        if clave not in item:
            continue
        puerto = item[clave]
        # `isinstance(True, int)` es cierto en Python: sin este rechazo explícito un
        # `dst_port: true` pasaría y RouterOS recibiría el puerto "True".
        if isinstance(puerto, bool) or not isinstance(puerto, int) \
                or not 1 <= puerto <= 65535:
            raise LabError(
                f"la publicación de {role!r} lleva {clave}: {puerto!r}, y un puerto es "
                "un entero entre 1 y 65535")
    destino_texto = item.get("to")
    if not isinstance(destino_texto, str):
        raise LabError(
            f"la publicación de {role!r} tiene que entregar a una dirección IPv4 escrita "
            f"como texto, y lleva `to: {destino_texto!r}`")
    try:
        destino = ipaddress.ip_address(destino_texto)
    except ValueError as exc:
        raise LabError(
            f"la publicación de {role!r} entrega a {destino_texto!r}, que no es una "
            "dirección IPv4") from exc
    if not isinstance(destino, ipaddress.IPv4Address):
        raise LabError(
            f"la publicación de {role!r} entrega a una dirección IPv6: el motor escribe "
            "la tabla IPv4 del equipo")


def _validate_area(role: str, area: str, body, networks: dict, salidas=None,
                   nodo_nets=None) -> None:
    """Cada área tiene su forma; lo que no encaja se rechaza con el porqué."""
    if area == "addresses":
        _require_list(role, area, body)
        for item in body:
            if not isinstance(item, dict) or set(item) != {"network", "address"}:
                raise LabError(f"cada dirección de {role!r} es {{network, address}}")
            if item["network"] not in networks:
                raise LabError(f"el área 'addresses' de {role!r} cita la red {item['network']!r}, que no existe")
            try:
                ipaddress.ip_interface(item["address"])
            except ValueError as exc:
                raise LabError(f"dirección inválida en 'addresses' de {role!r}: {exc}") from exc
    elif area == "routes":
        _require_list(role, area, body)
        for item in body:
            if not isinstance(item, dict) or set(item) != {"destination", "gateway"}:
                raise LabError(f"cada ruta de {role!r} es {{destination, gateway}}")
            for key in ("destination", "gateway"):
                ipaddress.ip_interface(item[key])  # valida forma; el error de ValueError se deja subir
            # El área escribe en `/rest/ip/route`, que es la tabla IPv4; una ruta IPv6
            # pasaría la validación y luego no habría operación capaz de instalarla. Se
            # rechaza aquí y se explica el límite, en vez de llegar a `apply` sin camino.
            destino = ipaddress.ip_interface(item["destination"]).ip
            salto = ipaddress.ip_interface(item["gateway"]).ip
            if not isinstance(destino, ipaddress.IPv4Address) \
                    or not isinstance(salto, ipaddress.IPv4Address):
                raise LabError(
                    f"la ruta {item['destination']!r} -> {item['gateway']!r} de {role!r} "
                    "no es IPv4: el área 'routes' administra la tabla IPv4 del router "
                    "(/rest/ip/route) y el motor no escribe la IPv6"
                )
    elif area == "nat":
        _require_list(role, area, body)
        for item in body:
            if isinstance(item, dict) and "in" in item:
                _validate_publicacion(role, item, networks, nodo_nets)
                continue
            if not isinstance(item, dict) or set(item) not in ({"out"}, {"out", "action"}):
                raise LabError(
                    f"cada traducción de {role!r} es {{out, action?}} —lo que sale— o "
                    "{in, protocol, dst_port, to, to_port?} —lo que se publica—")
            if item["out"] not in networks:
                raise LabError(
                    f"el área 'nat' de {role!r} cita la red {item['out']!r}, que no existe")
            if item["out"] not in (salidas or set()):
                raise LabError(
                    f"el área 'nat' de {role!r} traduce por {item['out']!r}, que no es una "
                    "salida a la red pública: sólo se traduce lo que sale de casa"
                )
            # Que la red sea una salida del laboratorio no basta: tiene que ser una pata
            # DE ESTE nodo. Traducir por la salida de otro pasaría la validación y sólo
            # reventaría en `_nat_ops`, a mitad del `apply`, con recursos ya escritos.
            if nodo_nets is not None and item["out"] not in nodo_nets:
                raise LabError(
                    f"el área 'nat' de {role!r} traduce por {item['out']!r}, que es una "
                    "salida del laboratorio pero no una red de este nodo: sólo se traduce "
                    "por una pata que el router tenga"
                )
            if item.get("action", "masquerade") != "masquerade":
                raise LabError(
                    f"la traducción {item.get('action')!r} de {role!r} no vale: el motor sólo "
                    "escribe `masquerade`"
                )
    elif area == "firewall":
        # El filtro se declara por cadena, y en orden: es lo que se lee en `/ip/firewall
        # /filter` y lo que decide. `input` es lo que va al propio equipo; `forward`, lo
        # que lo atraviesa. Un cortafuegos de un solo papel —el de este laboratorio— no
        # necesita nat, ni mangle, ni raw: si un laboratorio los pide, se dice que no.
        if not isinstance(body, dict):
            raise LabError(
                f"el área 'firewall' de {role!r} es un mapa de cadenas: "
                f"{', '.join(CADENAS_DE_FILTRO)}")
        for cadena, reglas in body.items():
            if cadena not in CADENAS_DE_FILTRO:
                raise LabError(
                    f"la cadena {cadena!r} de {role!r} no existe para este motor: "
                    f"el filtro escribe {', '.join(CADENAS_DE_FILTRO)}")
            if not isinstance(reglas, list) or not reglas:
                raise LabError(
                    f"la cadena {cadena!r} de {role!r} va vacía: una cadena declarada "
                    "lleva al menos una regla (un `drop` final no se inventa)")
            for numero, regla in enumerate(reglas, 1):
                donde = f"la regla {numero} de {cadena!r} en {role!r}"
                if not isinstance(regla, dict):
                    raise LabError(f"{donde} tiene que ser un mapa")
                sobran = set(regla) - CAMPOS_DE_FILTRO
                if sobran:
                    raise LabError(
                        f"{donde} lleva {', '.join(sorted(sobran))}, que no se admite. "
                        f"Se admite: {', '.join(sorted(CAMPOS_DE_FILTRO))}")
                accion = regla.get("action")
                if accion not in ACCIONES_DE_FILTRO:
                    raise LabError(
                        f"{donde} hace {accion!r}, y el filtro no sabe hacerlo: "
                        f"{', '.join(ACCIONES_DE_FILTRO)}")
                protocolo = regla.get("protocol")
                if protocolo is not None and protocolo not in PROTOCOLOS_DE_FILTRO:
                    raise LabError(
                        f"{donde} usa el protocolo {protocolo!r}, que no se admite: "
                        f"{', '.join(PROTOCOLOS_DE_FILTRO)}")
                if "dst_port" in regla:
                    if protocolo not in ("tcp", "udp"):
                        raise LabError(
                            f"{donde} filtra por puerto y no dice `protocol: tcp` o `udp`: "
                            "un puerto sin protocolo no es un puerto")
                    puertos = (regla["dst_port"] if isinstance(regla["dst_port"], list)
                               else [regla["dst_port"]])
                    # Una lista vacía no restringe nada: se escribiría `dst-port=""` y la
                    # regla aceptaría todos los puertos del protocolo. Un `bool` también
                    # es `int` en Python, y `true` no es un puerto.
                    if not puertos:
                        raise LabError(
                            f"{donde} lleva `dst_port` vacío: una regla que filtra por "
                            "puerto tiene que decir al menos uno")
                    for puerto in puertos:
                        if isinstance(puerto, bool) or not isinstance(puerto, int) \
                                or not 1 <= puerto <= 65535:
                            raise LabError(
                                f"{donde} lleva el puerto {puerto!r}, y un puerto es un "
                                "entero entre 1 y 65535")
                for campo in ("src_address", "dst_address"):
                    if campo not in regla:
                        continue
                    direccion = regla[campo]
                    # `/rest/ip/firewall/filter` es la tabla IPv4, y su `src-address` /
                    # `dst-address` es UNA dirección: una lista de redes se declara en
                    # una address-list, que este motor no escribe. Se rechaza al
                    # planificar, antes de retirar el tramo anterior, en vez de dejar el
                    # cuerpo a medio escribir a mitad del `apply`.
                    if not isinstance(direccion, str):
                        raise LabError(
                            f"{donde} lleva {campo} como una lista: el filtro escribe "
                            "una sola red IPv4 por regla; varias serían una "
                            "address-list, que este motor no escribe")
                    try:
                        red = ipaddress.ip_network(direccion, strict=False)
                    except ValueError as exc:
                        raise LabError(f"{donde} cita {direccion!r}: {exc}") from exc
                    if not isinstance(red, ipaddress.IPv4Network):
                        raise LabError(
                            f"{donde} cita {direccion!r} en {campo}, que no es IPv4: el "
                            "área 'firewall' escribe en `/rest/ip/firewall/filter`, la "
                            "tabla IPv4; la IPv6 iría en `/ipv6/firewall/filter`, que "
                            "este motor no escribe")
                for campo in ("in_interface", "out_interface"):
                    if campo not in regla:
                        continue
                    red = regla[campo]
                    # Antes de preguntar por la red, el valor tiene que ser su nombre:
                    # una lista no es una clave y `red not in networks` reventaría con un
                    # `TypeError` que no dice qué regla ni qué campo está mal.
                    if not isinstance(red, str):
                        raise LabError(
                            f"{donde} cita {red!r} en {campo}: tiene que ser el nombre "
                            "de una red del laboratorio, no una lista")
                    if red not in networks:
                        raise LabError(
                            f"{donde} cita la red {red!r} en {campo}, y esa red no existe")
                    if nodo_nets is not None and red not in nodo_nets:
                        raise LabError(
                            f"{donde} filtra por {red!r}, que es del laboratorio pero no una "
                            "red de este nodo: por una pata que no tiene no pasa nada")
                if "connection_state" in regla:
                    estados = regla["connection_state"]
                    if not isinstance(estados, list) or not estados:
                        raise LabError(f"{donde} lleva `connection_state` sin estados")
                    for estado in estados:
                        if estado not in ESTADOS_DE_CONEXION:
                            raise LabError(
                                f"{donde} cita el estado {estado!r}, que no existe: "
                                f"{', '.join(ESTADOS_DE_CONEXION)}")
                if "log" in regla and not isinstance(regla["log"], bool):
                    raise LabError(f"{donde} lleva `log` que no es verdadero o falso")
                if "comment" in regla and not str(regla["comment"]).strip():
                    raise LabError(f"{donde} lleva un comentario vacío")
                if "name" in regla:
                    nombre = regla["name"]
                    # El nombre es lo que el aparato escribe en cada línea que registra, y
                    # lo que se lee en el aviso: si se normalizara al escribir —mayúsculas
                    # a minúsculas, tildes fuera, corte a 31— el aviso diría una cosa y el
                    # laboratorio otra. Se exige ya en la forma en que viaja.
                    if isinstance(nombre, str) and nombre.startswith("netlabs-"):
                        raise LabError(
                            f"{donde} se llama {nombre!r}: `netlabs-` es la marca con la "
                            "que el motor firma el comentario de la regla, no parte del "
                            "nombre, que es lo que va en cada línea del aviso")
                    if not isinstance(nombre, str) or not NOMBRE_DE_REGLA.match(nombre):
                        raise LabError(
                            f"{donde} se llama {nombre!r}, y un nombre de regla es "
                            "minúsculas, cifras y guiones entre palabras, sin empezar ni "
                            f"acabar en guion ni llevar la marca del motor: {NOMBRE_DE_REGLA.pattern}")
                    if len(nombre) > NOMBRE_DE_REGLA_MAX:
                        raise LabError(
                            f"{donde} se llama {nombre!r}, y son {len(nombre)} caracteres: "
                            f"el aparato guarda {NOMBRE_DE_REGLA_MAX} en el `log-prefix` y "
                            "no avisa, así que el aviso diría un nombre que el laboratorio "
                            "no escribió")
    elif area == "dns":
        # El laboratorio sólo dice si sus sedes resuelven; con qué resolutor lo hacen es
        # del entorno (`dns.servers`, ADR 0024). Un laboratorio que eligiera su propio
        # servidor DNS tendría a cada sede preguntando a un sitio distinto de lo que el
        # sitio declara, y la dirección tendría que ser alcanzable por la salida de esa
        # sede en concreto —una decisión que no es del laboratorio—.
        if not isinstance(body, dict):
            raise LabError(f"el área 'dns' de {role!r} tiene que ser un mapa")
        sobran = set(body) - {"enabled"}
        if sobran:
            raise LabError(
                f"el área 'dns' de {role!r} no entiende {', '.join(sorted(sobran))}: es "
                "{enabled}. El resolutor aguas arriba vive en el entorno (`dns.servers`), "
                "no en el laboratorio (ADR 0024)"
            )
        if not isinstance(body.get("enabled"), bool):
            raise LabError(f"el área 'dns' de {role!r} declara 'enabled' sí o no")
    elif area == "dhcp_server":
        _require_list(role, area, body)
        for item in body:
            if not isinstance(item, dict) or set(item) not in ({"network", "pool"}, {"network", "pool", "gateway"}):
                raise LabError(
                    f"cada servidor de direcciones de {role!r} es {{network, pool, gateway?}}"
                )
            if item["network"] not in networks:
                raise LabError(f"'dhcp_server' de {role!r} cita la red {item['network']!r}, que no existe")
            try:
                start, end = (ipaddress.ip_address(x) for x in str(item["pool"]).split("-"))
            except ValueError as exc:
                raise LabError(f"el margen {item['pool']!r} de {role!r} no es 'inicio-fin'") from exc
            if start > end or not start in networks[item["network"]] or not end in networks[item["network"]]:
                raise LabError(f"el margen {item['pool']!r} de {role!r} no cae dentro de {item['network']}")
    elif area == "repositories":
        _require_list(role, area, body)
        for item in body:
            _validate_repo(repr(role), item)
    elif area == "packages":
        _require_list(role, area, body)
        for item in body:
            if not isinstance(item, str) or not item:
                raise LabError(f"cada paquete de {role!r} tiene que ser un nombre no vacío")
    elif area == "directories":
        # Un fichero declarado fija su contenido y, si quiere, su modo; una carpeta
        # necesita lo mismo pero no tiene contenido, y crearla con un comando de una
        # sola vez dejaba los permisos a merced de la umask del invitado. Se declara
        # aquí para que el modo y el dueño se comparen y se corrijan en cada pasada,
        # también en una carpeta que ya existía.
        _require_list(role, area, body)
        for item in body:
            if not isinstance(item, dict) or "path" not in item \
                    or set(item) - {"path", "mode", "owner", "group"}:
                raise LabError(
                    f"cada carpeta de {role!r} es {{path, mode?, owner?, group?}}"
                )
            if not isinstance(item["path"], str) or not item["path"].startswith("/"):
                raise LabError(f"la ruta de una carpeta de {role!r} tiene que ser absoluta")
            if not {"mode", "owner", "group"} & set(item):
                raise LabError(
                    f"la carpeta {item['path']!r} de {role!r} no declara ni modo, ni "
                    "dueño, ni grupo: no hay nada que converger"
                )
            if "mode" in item and (not isinstance(item["mode"], str)
                                   or not re.fullmatch(r"[0-7]{3,4}", item["mode"])):
                raise LabError(
                    f"el 'mode' de {item['path']!r} de {role!r} tiene que ser octal, "
                    "por ejemplo '0775'"
                )
            # `chown` usa los dos puntos como separador entre dueño y grupo: un nombre
            # que los lleve dentro cambiaría el sentido de la orden sin avisar.
            for campo in ("owner", "group"):
                if campo in item and (not isinstance(item[campo], str) or not item[campo]
                                      or ":" in item[campo] or " " in item[campo]):
                    raise LabError(
                        f"el '{campo}' de {item['path']!r} de {role!r} tiene que ser un "
                        "nombre sin espacios ni dos puntos"
                    )
    elif area == "files":
        _require_list(role, area, body)
        # Las claves son un vocabulario cerrado: `desprende`, cuando el servicio que relee
        # el fichero corta la conexión por la que se le pidió —el túnel que lleva al
        # invitado—, deja el reinicio en manos de systemd en vez del cliente que se corta.
        permitidas = {"path", "content", "content_secret", "mode", "restart", "desprende"}
        for item in body:
            if not isinstance(item, dict) or not {"path", "content"} <= set(item) \
                    or set(item) - permitidas:
                raise LabError(f"cada fichero de {role!r} es "
                               "{path, content, mode?, restart?, desprende?, content_secret?}")
            # Un fichero que lleva una clave no puede llevarla escrita: declara de dónde
            # sale (`content_secret`, el nombre en secrets.yml) y deja la marca donde va.
            # Si falta la marca no hay dónde ponerla y el motor no adivina.
            if "content_secret" in item:
                if not isinstance(item["content_secret"], str) or not item["content_secret"]:
                    raise LabError(f"el 'content_secret' de {item.get('path')!r} de {role!r} "
                                   "tiene que ser el nombre de una credencial de secrets.yml")
                if MARCA_SECRETO not in str(item.get("content", "")):
                    raise LabError(f"el fichero {item.get('path')!r} de {role!r} declara "
                                   f"'content_secret' y su contenido no lleva {MARCA_SECRETO}")
            if "desprende" in item and "restart" not in item:
                raise LabError(f"el 'desprende' de {item.get('path')!r} de {role!r} no tiene "
                               "sentido sin 'restart': es la recarga la que se desprende")
            if "desprende" in item and not isinstance(item["desprende"], bool):
                raise LabError(f"el 'desprende' de {item['path']!r} de {role!r} tiene que ser "
                               "verdadero o falso")
            if not isinstance(item["path"], str) or not item["path"].startswith("/"):
                raise LabError(f"la ruta de un fichero de {role!r} tiene que ser absoluta")
            if not isinstance(item["content"], str):
                raise LabError(f"el contenido de {item['path']!r} de {role!r} tiene que ser texto")
            if "mode" in item and (not isinstance(item["mode"], str) or not item["mode"]):
                raise LabError(f"el 'mode' de {item['path']!r} de {role!r} tiene que ser texto octal")
            # `restart` es el nombre de la unidad que tiene que releer ESTE fichero
            # cuando cambia: sin él, un fichero de configuración escrito no cambia
            # nada hasta el siguiente reinicio a mano, y el apply diría que ya está.
            if "restart" in item and (not isinstance(item["restart"], str) or not item["restart"]):
                raise LabError(f"el 'restart' de {item['path']!r} de {role!r} tiene que ser "
                               "el nombre de una unidad de systemd")
    elif area == "commands":
        _require_list(role, area, body)
        for item in body:
            if not isinstance(item, dict):
                raise LabError(f"cada comando de {role!r} tiene que ser un mapa")
            # Dos formas, y sólo dos: un trabajo de una sola vez (`creates`) o una
            # credencial (`stamp` + `secret`). La segunda guarda la huella de la
            # clave, no la clave, y la lee de secrets.yml por su nombre.
            if set(item) == {"run", "creates"}:
                if not isinstance(item["creates"], str) or not item["creates"].startswith("/"):
                    raise LabError(f"la ruta 'creates' del comando de {role!r} tiene que ser absoluta")
            elif set(item) == {"run", "stamp", "secret"}:
                if not isinstance(item["stamp"], str) or not item["stamp"].startswith("/"):
                    raise LabError(f"la ruta 'stamp' del comando de {role!r} tiene que ser absoluta")
                if not isinstance(item["secret"], str) or not item["secret"]:
                    raise LabError(f"el campo 'secret' del comando de {role!r} tiene que ser texto no vacío")
            else:
                raise LabError(
                    f"cada comando de {role!r} es {{run, creates}} o {{run, stamp, secret}}: "
                    "sin marca se lanzaría en cada apply"
                )
            if not isinstance(item["run"], str) or not item["run"]:
                raise LabError(f"el campo 'run' del comando de {role!r} tiene que ser texto no vacío")
    elif area == "services":
        if not isinstance(body, dict):
            raise LabError(f"el área 'services' de {role!r} tiene que ser un mapa")
        for key, value in body.items():
            if value not in (True, False):
                raise LabError(f"el servicio {key!r} de {role!r} se declara sí o no, no {value!r}")
    elif area == "users":
        _require_list(role, area, body)
        for item in body:
            if not isinstance(item, dict) or set(item) != {"name", "password_from"}:
                raise LabError(f"cada usuario de {role!r} es {{name, password_from}}")
            if item["password_from"] != ROS_SECRET:
                raise LabError(
                    f"el usuario {item['name']!r} de {role!r} solo puede tomar la clave de "
                    f"`{ROS_SECRET}`: una clave escrita en el laboratorio no se admite"
                )
    elif area == "snmp":
        # El laboratorio sólo dice si se mira al equipo; con qué identidad se mira es
        # del entorno (`observabilidad.snmp`, ADR 0019). Un laboratorio que eligiera su
        # propia versión de SNMP tendría la vista mirando a cada equipo de una manera.
        if not isinstance(body, dict):
            raise LabError(f"el área 'snmp' de {role!r} tiene que ser un mapa")
        sobran = set(body) - {"enabled"}
        if sobran:
            raise LabError(
                f"el área 'snmp' de {role!r} no entiende {', '.join(sorted(sobran))}: "
                "es {enabled}. La identidad con la que se mira vive en el entorno "
                "(`observabilidad.snmp`), no en el laboratorio"
            )
        if not isinstance(body.get("enabled"), bool):
            raise LabError(f"el área 'snmp' de {role!r} declara 'enabled' sí o no")
    elif area == "logging":
        # El laboratorio dice si el equipo cuenta lo que pasa; A DÓNDE lo cuenta y por
        # qué puerto lo declara el sitio (`observabilidad.registro`), por el mismo motivo
        # que la identidad SNMP: no es de un laboratorio. El destino tampoco se escribe
        # aquí —es la dirección de gestión del invitado del servicio, derivada de su
        # vmid—, así que no hay ninguna dirección que un YAML pueda llevar.
        if not isinstance(body, dict):
            raise LabError(f"el área 'logging' de {role!r} tiene que ser un mapa")
        sobran = set(body) - {"enabled"}
        if sobran:
            raise LabError(
                f"el área 'logging' de {role!r} no entiende {', '.join(sorted(sobran))}: "
                "es {enabled}. A dónde van los registros y por qué puerto lo declara el "
                "sitio (`observabilidad.registro`), no el laboratorio"
            )
        if not isinstance(body.get("enabled"), bool):
            raise LabError(f"el área 'logging' de {role!r} declara 'enabled' sí o no")
    elif area == "agente":
        # El laboratorio sólo dice si el nodo se mira por dentro; con qué se instala y
        # desde dónde se le sondea es del entorno (`observabilidad.agente`, ADR 0019).
        # Un laboratorio que eligiera su propio agente tendría la vista mirando a cada
        # nodo de una manera.
        if not isinstance(body, dict):
            raise LabError(f"el área 'agente' de {role!r} tiene que ser un mapa")
        sobran = set(body) - {"enabled"}
        if sobran:
            raise LabError(
                f"el área 'agente' de {role!r} no entiende {', '.join(sorted(sobran))}: "
                "es {enabled}. El paquete y el repositorio con los que se instala viven "
                "en el entorno (`observabilidad.agente`), no en el laboratorio"
            )
        if not isinstance(body.get("enabled"), bool):
            raise LabError(f"el área 'agente' de {role!r} declara 'enabled' sí o no")


def _require_list(role: str, area: str, body) -> None:
    if not isinstance(body, list):
        raise LabError(f"el área {area!r} de {role!r} tiene que ser una lista")


def _reject_stage_cycles(nodes: list) -> None:
    """`after` no puede morderse la cola: un ciclo es una espera eterna."""
    pending = {n["role"]: set(n.get("after") or []) for n in nodes}
    stages = {n["role"]: n["stage"] for n in nodes}
    for role, after in pending.items():
        for other in after:
            if stages[other] > stages[role]:
                raise LabError(
                    f"el nodo {role!r} (etapa {stages[role]}) espera a {other!r} (etapa {stages[other]}): "
                    "un nodo no puede esperar a una etapa posterior"
                )
    seen, stack = set(), set()

    def visit(role, trail):
        if role in stack:
            raise LabError(f"el orden 'after' tiene un ciclo: {' -> '.join(trail + [role])}")
        if role in seen:
            return
        stack.add(role)
        for other in pending[role]:
            visit(other, trail + [role])
        stack.discard(role)
        seen.add(role)

    for role in pending:
        visit(role, [])


def _validate_reservas(lab: dict, networks: dict) -> None:
    """Una reserva no puede pisar una dirección que ya es de alguien.

    El servidor DHCP va a conceder la dirección reservada a un nodo final, así que
    tiene que estar libre: no puede ser la dirección fija de otro equipo ni la puerta
    de la red, y dos nodos no pueden reservar la misma. Se comprueba sobre la
    declaración entera, antes de emitir el plan, para que una errata se descubra al
    calcular y no a mitad de escribir en el router.
    """
    fijas = {}

    def anota(direccion, de_quien):
        fijas.setdefault(str(ipaddress.ip_interface(direccion).ip), de_quien)

    for node in lab["nodes"]:
        role = node["role"]
        if node.get("address") and node["address"] != "dhcp":
            anota(node["address"], f"la dirección de {role!r}")
        configure = node.get("configure") or {}
        for pata in configure.get("addresses") or []:
            anota(pata["address"], f"la dirección de {role!r}")
        for srv in configure.get("dhcp_server") or []:
            if srv.get("gateway"):
                anota(srv["gateway"], f"la puerta que sirve {role!r}")
    # La puerta de cada red —la que el router declara en ella o, si nadie la declara,
    # la primera del rango— también es de alguien: reservarla dejaría al nodo sin
    # salida. Es la misma derivación que el servidor DHCP anuncia, así que una reserva
    # no puede caer en la puerta que de verdad se sirve.
    for net in lab["networks"]:
        fijas.setdefault(_gateway_for(lab, net["name"]), f"la puerta de la red {net['name']!r}")

    reservadas = {}
    for node in lab["nodes"]:
        reserva = node.get("reserve")
        if not reserva:
            continue
        role = node["role"]
        direccion = str(ipaddress.ip_address(str(reserva)))
        if direccion in reservadas:
            raise LabError(
                f"la reserva {direccion} está declarada dos veces: {role!r} y "
                f"{reservadas[direccion]!r} no pueden compartirla"
            )
        reservadas[direccion] = role
        if direccion in fijas:
            raise LabError(
                f"la reserva {direccion} de {role!r} ya es {fijas[direccion]}: "
                "una reserva tiene que estar libre"
            )


# ---------------------------------------------------------------------------
# El plan
# ---------------------------------------------------------------------------

def _dentro(address, red: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    """¿La dirección declarada de una pata cae dentro de ese espacio?

    Un `dhcp` no es una dirección: no sitúa a nadie. Una dirección sin máscara
    tampoco: la declaración de una pata de laboratorio la lleva.
    """
    if not address or address == "dhcp":
        return False
    return ipaddress.ip_interface(address).ip in red


def _patas(node: dict) -> list:
    """Todas las direcciones declaradas de un equipo: la suelta y las de cada pata.

    Un router con una sola interfaz declara `address`; uno con varias patas —el que
    enruta entre dos o más redes— las declara dentro de `configure.addresses`. Para
    saber si el equipo está dentro de un espacio hay que mirar todas, no sólo la
    primera: si no, un router con una pata en la red del laboratorio y otra fuera
    pasa por no estar dentro y su espacio se queda sin ruta.
    """
    direcciones = []
    if node.get("address"):
        direcciones.append(node["address"])
    for pata in (node.get("configure") or {}).get("addresses") or []:
        if pata.get("address"):
            direcciones.append(pata["address"])
    return direcciones


def _vivos(lab: dict, world: dict, env: dict) -> list[dict]:
    """Los equipos declarados que el hipervisor ya tiene, en el orden de la declaración.

    Es lo que mira `rutas_suma`, que no despliega nada: reponer las rutas del sitio no
    puede inventar un salto hacia un invitado que aún no existe. Un router declarado
    pero ausente no contesta, así que no es salto aunque aparezca antes en el YAML.

    La identidad se toma de lo que hay —el nombre y el vmid del pool— y de ese vmid se
    deriva la dirección de gestión, igual que la derivaría el plan. No se le pide una
    identidad nueva al rango de vmids por un puesto declarado y ausente: con el rango
    lleno, esa petición tumbaba `apply --site` antes de reponer una sola ruta.
    """
    pool = lab.get("lab")
    por_rol = {}
    for invitado in sorted(world.get("invitados") or [], key=lambda g: int(g["vmid"])):
        if invitado.get("pool") != pool:
            continue
        # El de menor vmid de cada nombre es el invitado, como en `plan`: un duplicado
        # en el pool sobra y no da identidad.
        por_rol.setdefault(invitado.get("name"), invitado)
    vivos = []
    for node in lab["nodes"]:
        invitado = por_rol.get(node["role"])
        if invitado is None:
            continue
        tipo = node["type"]
        gestion = TYPES[tipo]["network_device"]
        vmid = int(invitado["vmid"])
        vivos.append({
            "role": node["role"],
            "type": tipo,
            "management": gestion,
            "mgmt_address": (str(derive_management(vmid, env["management"]["address_space"]))
                             if gestion else None),
            "address": node.get("address"),
            "configure": node.get("configure") or {},
        })
    return vivos


def _rutas(lab: dict, nodes: list[dict]) -> list[dict]:
    """Una ruta por espacio declarado, con el router del laboratorio como salto.

    Se deriva de lo declarado: el espacio y la dirección de gestión del primer
    router declarado que lleva una pata dentro de él (el orden de la declaración
    decide cuando hay más de uno). Nadie teclea una ruta.

    Un router se cuenta como dentro del espacio si **cualquiera** de sus patas
    declaradas cae dentro, no sólo su `address`: un router de varias patas puede
    tener su primera dirección en otro sitio y seguir siendo el salto.

    Un espacio sin ningún router dentro no se puede alcanzar desde la gestión: no
    se inventa un salto ni se calla — el plan lo dice.

    Lo que se sondea para saber que el cruce está abierto es una dirección
    **detrás** del router —una pata declarada de otro equipo dentro del mismo
    espacio—, porque es lo único que demuestra que el router reenvía. Cuando no
    hay ninguna declarada (los puestos toman dirección por DHCP, y una dirección
    prestada no se declara), se sondea la pata del router y se dice que se
    comprobó el **salto**, no la red: el router responde a su propio ping aunque
    no deje pasar nada, y dar el salto por la red es declarar visto un
    laboratorio que puede seguir siendo un agujero negro.
    """
    # Un cortafuegos enruta igual que un router: es el salto de la DMZ y del tramo
    # entre los dos cortafuegos, y sin él esos espacios se quedan sin ruta desde la
    # gestión —el motor no puede entrar al servidor que acaba de crear— (ADR 0053).
    routers = [n for n in nodes
               if n["type"] in ("router", "firewall") and n.get("management")]
    rutas = []
    for espacio in lab.get("address_spaces") or []:
        red = ipaddress.ip_network(espacio, strict=False)
        salto = None
        for router in routers:
            dentro = next((d for d in _patas(router) if _dentro(d, red)), None)
            if dentro is not None:
                salto = (router, dentro)
                break
        if salto is None:
            continue
        router, pata = salto
        detras = None
        for node in nodes:
            if node is router:
                continue
            detras = next((d for d in _patas(node) if _dentro(d, red)), None)
            if detras is not None:
                break
        rutas.append({
            "space": str(red),
            "via": router["mgmt_address"],
            "role": router["role"],
            # La dirección que se sondea para saber que el cruce está abierto, y
            # hasta dónde llega esa comprobación: la red (hay algo detrás del
            # router) o sólo el salto.
            "prueba": str(ipaddress.ip_interface(detras or pata).ip),
            "alcance": "red" if detras is not None else "salto",
        })
    return rutas


def _salidas(lab: dict, nodes: list[dict], env: dict) -> list[dict]:
    """Un sondeo por sede asomada a la calle: que su router llegue más allá del nodo.

    La pata de un router en una red `exit: true` no es un cable: es la frontera, y su
    puente lo pone el entorno con la primera dirección del tramo como puerta. Que el
    router tenga esa pata y su ruta por defecto no prueba nada: entre su paquete y la
    calle está la traducción de ESE tramo en el nodo, que la API no sabe leer ni
    escribir (`instalacion/prepara-nodo.sh`). Sin ella el laboratorio se despliega
    entero, los puestos no resuelven un nombre y el síntoma no se parece a su causa.

    Se sondea un paquete que sale y vuelve, hacia el destino que el sitio declara para
    esto (`salida.prueba`). No hacia el resolutor de `dns.servers`: de un resolutor el
    sitio sólo promete que contesta consultas DNS por esa pata (ADR 0024), y uno que sirva
    consultas y descarte ICMP pararía un laboratorio que sale bien. Que el destino conteste
    a un ping es, justo, lo que lo hace servir de prueba —y por eso lo declara el sitio,
    que es quien lo sabe, en vez de deducirlo el motor de otra clave. Un router sin salida
    declarada no produce sondeo: no hay nada que prometer.

    Devuelve `[{role, vmid, red, space, puerto, prueba}]`, uno por router y salida.
    """
    salidas_red = {n["name"]: n for n in lab.get("networks") or [] if n.get("exit")}
    if not salidas_red:
        return []
    prueba = (env.get("salida") or {}).get("prueba")
    if not prueba:
        return []
    vistas: set[tuple] = set()
    salidas = []
    for router in (n for n in nodes if n["type"] == "router" and n.get("management")):
        for iface in router.get("interfaces") or []:
            red = iface.get("network")
            if red not in salidas_red or (router["role"], red) in vistas:
                continue
            vistas.add((router["role"], red))
            salidas.append({
                "role": router["role"],
                "vmid": int(router["vmid"]),
                "red": red,
                "space": str(ipaddress.ip_network(salidas_red[red]["address"], strict=False)),
                "puerto": iface["name"],
                "prueba": str(prueba),
            })
    return salidas


def _misma_mascara(declarada: str | None, puesta: str | None) -> bool:
    """Si las dos máscaras dicen lo mismo, aunque se escriban distinto.

    La API del nodo **devuelve** la máscara de un puente como longitud de prefijo («24») pero
    **acepta** —y el plano declara— la forma punteada («255.255.255.0»): compararlas tal cual da
    por cambiado un puente que ya está como debe, y el motor pediría el mismo cambio en cada
    pasada para siempre. Medido: así estaba, y por eso el `apply` intentaba «cambiar el tramo» de
    una salida que ya estaba bien. Se comparan por lo que significan, no por cómo se escriben.
    """
    def ancho(valor: str | None) -> int | None:
        texto = str(valor or "").strip()
        if not texto:
            return None
        try:
            return (ipaddress.ip_network(f"0.0.0.0/{texto}").prefixlen
                    if "." in texto else int(texto))
        except ValueError:
            return None
    return ancho(declarada) == ancho(puesta)


def validate_world(world: dict, lab: dict, env: dict) -> None:
    """La declaración, comprobada contra el entorno Y contra lo que ya hay vivo.

    Es la puerta que abre cualquier verbo que escriba o borre, no sólo el que calcula
    el plan: `destroy` también actúa sobre `address_spaces` —retira las subredes de la
    vista que caen en ellos—, así que si sólo validara el plan, una declaración copiada
    y ampliada a mano borraría el rastro de otro laboratorio sin que nadie la hubiera
    mirado. Validar en el plan y no en el destroy es validar el camino que menos riesgo
    tiene.
    """
    validate(lab, env)
    # El laboratorio de control no se despliega ni se destruye por espacios: su pool es
    # el del servicio persistente y no declara redes que repartir.
    if lab.get("kind", "topology") != "control":
        _check_foreign_spaces(world, lab, env)


def plan(world: dict, lab: dict, env: dict) -> dict:
    """Calcula qué hay que hacer, sin tocar el mundo.

    `world` viene de la API (lo lee tasks/pve.yml); `env` de netlabs.yml. El
    resultado lleva dos mitades: `effects` (lo que un humano lee) y `steps` (lo
    que Ansible ejecuta), y las dos salen del mismo cálculo.
    """
    lab = normalizar(lab)
    validate_world(world, lab, env)
    name = lab["lab"]
    control = lab.get("kind", "topology") == "control"
    # El pool se llama como el laboratorio: un nombre, no dos. La letra por la que
    # empieza el nombre es lo que la API de Proxmox exige de un pool, así que no hace
    # falta ningún prefijo que no signifique nada.
    pool = name
    management = env["management"]
    mgmt_net = ipaddress.ip_network(management["address_space"], strict=False)

    if not control:
        _check_foreign_spaces(world, lab, env)

    invitados = world.get("invitados") or []
    bridges = world.get("bridges") or []
    used = set(int(v) for v in (world.get("used_vmids") or []))
    mine = {g["vmid"]: g for g in invitados if g.get("pool") == pool}
    by_role = {}
    sobra = []
    # El invitado se reconoce por su nombre, que es el del equipo, dentro del pool del
    # laboratorio: no hay traducción que hacer entre el rol y el nombre porque son el
    # mismo, y no hace falta ninguna marca más — el pool ya dice de quién es.
    nombres = {n["role"]: n["role"] for n in lab["nodes"]}
    roles = {n["role"] for n in lab["nodes"]}
    for guest in sorted(mine.values(), key=lambda g: int(g["vmid"])):
        role = nombres.get(guest.get("name") or "")
        if role in roles and role not in by_role:
            by_role[role] = guest
        else:
            # Duplicado del mismo rol o invitado que la declaración no pide: sobra.
            sobra.append(guest)

    # Un rol que ya vive en el pool conserva su vmid: si no, el segundo apply
    # movería el invitado en vez de no hacer nada.
    assigned = {}
    for node in lab["nodes"]:
        if node["role"] in by_role:
            assigned[node["role"]] = int(by_role[node["role"]]["vmid"])
            used.discard(assigned[node["role"]])

    low, high = env["vmids"]["min"], env["vmids"]["max"]
    taken = set(used) | set(assigned.values()) | _ids_of(world.get("invitados") or [])
    for node in lab["nodes"]:
        if node["role"] in assigned:
            continue
        vmid = _lowest_free(taken, low, high)
        assigned[node["role"]] = vmid
        taken.add(vmid)

    # Los cables: cada uno es un puente tonto entre dos puertos. El nombre lleva la
    # letra del laboratorio y sus dos puntas, así que dos laboratorios con la misma
    # topología no chocan en el mismo hipervisor.
    los_cables = (cables(lab) if not control
                  else {"per_port": {}, "cables": [], "exits": [], "ciegos": {}})
    nodes = []
    effects = []
    steps = []
    for node in lab["nodes"]:
        if control:
            built = _build_control_node(node, assigned[node["role"]], name, env, mgmt_net)
        else:
            built = _build_node(node, assigned[node["role"]], name, lab, env, mgmt_net, los_cables)
        nodes.append(built)
        effects.append(
            f"{built['name']:<18} vmid {built['vmid']:<5} "
            f"{' '.join(i['label'] for i in built['interfaces'])}"
        )
        if tiene_modelo(node):
            libres = bocas_libres(node)
            nota = (f"el aparato de {built['name']!r} es un {node['model']}: "
                    f"{len(bocas_de(node))} bocas, {len(patas_declaradas(node))} cableadas")
            if libres:
                # Una boca libre y seis bocas libres no se dicen igual: el informe lo lee
                # una persona, y «1 libres» es una errata que se cuela en cada plan.
                cuantas = len(libres)
                nota += (f", {cuantas} libre{'s' if cuantas != 1 else ''} "
                         f"que se emula{'n' if cuantas != 1 else ''} caída{'s' if cuantas != 1 else ''} "
                         f"({', '.join(libres)})")
            elif node.get("bocas") == "cableadas":
                nota += "; se emulan sólo las cableadas, no el aparato entero"
            # La boca de gestión no está en `libres` —lleva la dirección del motor, no un
            # cable de laboratorio— y sin decirla aquí la cuenta no cuadra: quien sume
            # «4 cableadas + 5 libres» sobre 10 bocas creerá que falta una.
            gestion = boca_de_gestion(node)
            if gestion:
                nota += f"; la última de cobre ({gestion}) es la de gestión"
            effects.append(nota)
    _reservar_direcciones(nodes)

    # Las rutas hacia las redes del laboratorio: una por espacio declarado, con el
    # router como salto. Las pone el invitado de gestión —por donde entra el SSH
    # del motor y donde vive lo que observa—, y sin ellas el laboratorio es un
    # agujero negro: se despliega y no se ve.
    rutas = [] if control else _rutas(lab, nodes)
    for ruta in rutas:
        # El plan dice hasta dónde llega la comprobación: con una dirección declarada
        # detrás del router se prueba la red; sin ella, sólo el salto, y decirlo es lo
        # que evita dar por visto un laboratorio que puede seguir siendo un agujero negro.
        comprobacion = ("se comprueba la red" if ruta["alcance"] == "red"
                        else "sólo hay dirección del router: se comprueba el salto")
        effects.append(
            f"ruta {ruta['space']} -> {ruta['via']} ({ruta['role']}): la red del "
            f"laboratorio, vista desde la gestión — {comprobacion}"
        )
    con_router = {r["space"] for r in rutas}
    for espacio in lab.get("address_spaces") or []:
        red = str(ipaddress.ip_network(espacio, strict=False))
        if red not in con_router:
            effects.append(
                f"el espacio {red} no tiene ningún router dentro: desde la gestión "
                "no hay camino hacia él y no se verá"
            )

    # Un puente es un cable: ni dirección, ni puerta, ni MAC. Sólo su nombre y
    # su marca, para que el motor sepa que es suyo y pueda retirarlo.
    for cable in los_cables["cables"]:
        bridge = cable["name"]
        comment = f"netlabs lab={name} space={cable['space']} cable={bridge}"
        exists = next((b for b in bridges if b.get("iface") == bridge), None)
        if exists is None:
            steps.append({"op": "bridge_ensure", "bridge": bridge, "comment": comment})
            effects.append(f"crear el cable {bridge} ({cable['a']} <-> {cable['z']})")
        elif comment not in (exists.get("comments") or ""):
            raise LabError(
                f"el puente {bridge} ya existe y no lleva la marca de este laboratorio "
                f"({comment!r}): no es suyo y el motor no lo toca. Si es de otro laboratorio, "
                "cambia su 'slot'; si era tuyo, retíralo a mano"
            )

    # Las bocas sin cable de un aparato viven en un puente ciego, uno por equipo: no une
    # dos puntas y no lleva dirección. Es lo que hace que RouterOS muestre el aparato
    # entero —sus bocas libres, caídas— sin un cable que nadie declaró.
    por_role = {n["role"]: n for n in lab["nodes"]}
    for role, bridge in sorted(los_cables["ciegos"].items()):
        comment = f"netlabs lab={name} equipo={role} bocas=ciegas"
        exists = next((b for b in bridges if b.get("iface") == bridge), None)
        if exists is None:
            steps.append({"op": "bridge_ensure", "bridge": bridge, "comment": comment})
            effects.append(
                f"crear el puente ciego {bridge}: las {len(bocas_libres(por_role[role]))} bocas "
                f"sin cable de {role!r} se emulan caídas, como un aparato con nada enchufado"
            )
        elif comment not in (exists.get("comments") or ""):
            raise LabError(
                f"el puente {bridge} ya existe y no lleva la marca de este laboratorio "
                f"({comment!r}): no es suyo y el motor no lo toca"
            )

    # La salida no es un cable: no une dos puntas, y lleva dirección —la primera de su
    # tramo, que es la puerta que ve el router desde su pata— porque no es una red de
    # dentro del laboratorio, es su frontera. Un puente que ya existe sin la marca de
    # este laboratorio no se toca: no es suyo.
    for salida in los_cables["exits"]:
        bridge = salida["name"]
        comment = f"netlabs lab={name} space={salida['space']} salida={salida['red']}"
        exists = next((b for b in bridges if b.get("iface") == bridge), None)
        if exists is None:
            steps.append({"op": "bridge_ensure", "bridge": bridge, "comment": comment,
                          "address": salida["address"], "netmask": salida["netmask"]})
            effects.append(f"crear la salida {bridge} ({salida['address']}/{salida['netmask']})")
            continue
        if lab_from_comment(exists.get("comments") or "") != name:
            raise LabError(
                f"el puente {bridge} ya existe y no lleva la marca de este laboratorio "
                f"({comment!r}): no es suyo y el motor no lo toca. Si es de otro laboratorio, "
                "cambia el nombre de la red; si era tuyo, retíralo a mano"
            )
        # El tramo de una salida puede cambiar (se reparte de otra manera), y entonces
        # la dirección de la puerta y el espacio del comentario dejan de ser los suyos:
        # eso no es un puente de otro, es el nuestro con la dirección vieja.
        # Se comparan dirección Y máscara: un puente al que le quitaron la dirección o
        # le cambiaron la máscara es una salida rota, y el plan tiene que repararla.
        # El comentario del fichero del nodo lleva su salto de línea al final: se
        # compara por contención, igual que la marca de un cable. La máscara se compara
        # por lo que significa: la API la devuelve como longitud y el plano la declara
        # punteada, y tal cual daría por cambiado un puente que ya está bien.
        if (comment not in (exists.get("comments") or "")
                or (exists.get("address") or "") != salida["address"]
                or not _misma_mascara(salida["netmask"], exists.get("netmask"))):
            steps.append({"op": "bridge_set", "bridge": bridge, "comment": comment,
                          "address": salida["address"], "netmask": salida["netmask"]})
            effects.append(f"la salida {bridge} pasa a {salida['address']}/{salida['netmask']}")

    # La otra mitad de la diferencia, también para los cables: un puente que
    # lleva la marca de este laboratorio y ya no se declara es basura suya y se
    # retira. Uno sin marca no se toca: puede ser de otro o del propio hipervisor.
    declarados = ({c["name"] for c in los_cables["cables"]}
                  | {s["name"] for s in los_cables["exits"]}
                  | set(los_cables["ciegos"].values()))
    for bridge in bridges:
        iface = bridge.get("iface")
        if iface in declarados or lab_from_comment(bridge.get("comments") or "") != name:
            continue
        steps.append({"op": "bridge_destroy", "bridge": iface,
                      "comment": bridge.get("comments") or ""})
        effects.append(f"retirar el cable {iface}: lleva la marca de {name} y no se declara")

    if pool not in (world.get("pools") or []):
        steps.append({"op": "pool_ensure", "pool": pool})
        effects.append(f"crear el pool {pool}")

    # Lo que sobra en el pool: la otra mitad de la diferencia. Sin esta cuenta, un
    # apply tras otro deja juegos de invitados viejos dentro del laboratorio.
    for guest in sobra:
        steps.append({
            "op": "guest_destroy",
            "vmid": int(guest["vmid"]),
            "name": guest.get("name"),
            # Misma forma que un nodo del plan: `type` es la clase de equipo y
            # `guest` el tipo de invitado del hipervisor. Así el retiro usa el mismo
            # fichero que `destroy` sin traducir claves.
            "type": guest.get("type"),
            "guest": guest.get("type"),
        })
        effects.append(
            f"retirar {guest.get('name')} ({guest['vmid']}): está en {pool} y la "
            "declaración no lo pide"
        )

    for built in nodes:
        existing = by_role.get(built["role"])
        if existing is None:
            steps.append({"op": "guest_create", "guest": built})
            effects.append(
                f"crear {built['guest']} {built['vmid']} '{built['name']}' en {pool} "
                f"(etapas {built['stage']})"
            )
        else:
            paso = _diferencia_del_invitado(built, existing)
            if paso is not None:
                steps.append(paso)
                if paso["op"] == "guest_set":
                    piezas = []
                    tenia = paso["tenia"]
                    if "memory" in paso and tenia.get("memory") != paso["memory"]:
                        piezas.append(f"memoria {tenia.get('memory')} -> {paso['memory']} MB")
                    if "cores" in paso and tenia.get("cores") != paso["cores"]:
                        piezas.append(f"{tenia.get('cores')} -> {paso['cores']} core(s)")
                    for movida in paso.get("movidas") or []:
                        if movida["antes"] != movida["ahora"]:
                            piezas.append(
                                f"net{movida['index']} {movida['antes']} -> {movida['ahora']}")
                        if movida.get("direccion"):
                            piezas.append(
                                f"net{movida['index']} dirección {movida['direccion']}")
                    effects.append(
                        f"ajustar {paso['name']} ({paso['vmid']}): "
                        f"{', '.join(piezas) or 'recursos'} — se para un momento y vuelve a "
                        "arrancar; su disco no se toca"
                    )
                else:
                    effects.append(
                        f"rehacer {paso['name']} ({paso['vmid']}) y sólo ese: {paso['motivo']}"
                    )
            elif existing.get("status") != "running":
                steps.append({"op": "guest_start", "vmid": built["vmid"]})
                effects.append(f"arrancar {built['name']} ({built['vmid']})")
        # Un invitado que ya está como debe no genera paso: un plan lleno de
        # "asegurar" que no cambian nada diría que hay trabajo donde no lo hay, y
        # el segundo apply dejaría de poder decir "nada que hacer".

    if any(s["op"] == "guest_create" for s in steps):
        effects.append("cada invitado nuevo se arranca y se espera a que responda (sin dormir a ciegas)")

    # El interior de un nodo de control se converge por SSH, no por REST: su
    # configuración es la de un Linux normal (repositorios, paquetes, servicios).
    # Es un paso, no una nota al margen: el plan no puede leer el interior sin
    # entrar, así que no sabe si hay diferencia. Decir "nada que hacer" cuando
    # queda un interior por converger sería la mentira que este fichero evita.
    # La idempotencia la sostiene el apply: si el interior ya es lo declarado,
    # `linux_ops` no devuelve ninguna orden y no se escribe nada.
    for built in nodes:
        if built.get("control") and (built.get("configure") or {}):
            steps.append({
                "op": "interior_converge",
                "vmid": built["vmid"],
                "role": built["role"],
                "address": built["mgmt_address"],
            })
            effects.append(
                f"converger el interior de {built['name']} ({built['mgmt_address']}): "
                "repositorios, paquetes y servicios"
            )

    # Las rutas hacia las redes del laboratorio viven dentro del invitado de
    # gestión, así que el plan no puede leerlas sin entrar y no sabe si hay
    # diferencia. Como con el interior de un nodo de control, se dice que hay
    # trabajo por hacer; la idempotencia la sostiene el apply, que escribe sólo la
    # diferencia que encuentra.
    if rutas:
        steps.append({"op": "rutas_converge", "rutas": rutas})

    # Los equipos de red del laboratorio se registran en lo que observa el sitio para
    # que quien mira los vea con su credencial y pueda abrir su terminal sin teclear
    # nada. El plan tampoco puede leer ese censo sin entrar por su API, así que vuelve
    # a decir que hay trabajo y el apply escribe sólo la diferencia. Es una vía del
    # motor —la quinta— y tiene su propio paso porque no es converger un interior ni
    # poner una ruta: es hablar con un servicio del sitio.
    equipos = [n for n in nodes if n.get("netxms_address")]
    if equipos:
        steps.append({
            "op": "netxms_registro",
            "equipos": [{"role": n["role"], "address": n["netxms_address"]} for n in equipos],
        })
        effects.append(
            "registrar en lo que observa el sitio los equipos y nodos finales del laboratorio "
            "que falten, con su usuario y su clave cuando la tengan, y retirar los que apunten "
            "a una máquina que ya no es la suya: "
            + ", ".join(f"{n['name']} ({n['netxms_address']})" for n in equipos)
        )
        # Y el mapa: la vista dibuja su topología sola —cada equipo donde le parece, que
        # no se parece a nada de lo que dibuja el plano—, así que se le manda uno a
        # medida, con las áreas del plano y cada equipo donde el plano lo pone. Su paso
        # es el de al lado y no el mismo: el mapa se escribe después de registrar, porque
        # un elemento del mapa sin equipo detrás no lo acepta la vista.
        steps.append({"op": "netxms_mapa"})
        effects.append(
            "colocar en lo que observa el sitio el mapa de la red de este laboratorio, "
            "con cada equipo donde lo pone el plano y las redes del plano entre ellos"
        )

    # La salida de cada sede se prueba desde su router, y esta vez no es una ruta: es la
    # calle. La traducción del tramo de salida vive en el nodo y el motor no la puede leer
    # ni escribir, así que el único modo de saber que está es salir de verdad —un paquete
    # del router hasta un resolutor del sitio—. Va aquí y no en un paso: no escribe nada,
    # y meterlo en `steps` dejaría el segundo apply sin poder decir «nada que hacer».
    salidas = [] if control else _salidas(lab, nodes, env)
    for salida in salidas:
        effects.append(
            f"salida {salida['space']} por {salida['role']} ({salida['puerto']}): probar que "
            f"la sede llega al mundo ({salida['prueba']}) — prueba la traducción del espacio "
            "de salida en el nodo"
        )

    # Los equipos que declaran el área `logging` mandan sus registros a la vista. A dónde
    # y por qué puerto sale del sitio, y el destino se deriva del invitado del servicio:
    # no hay ninguna dirección que el laboratorio pueda declarar (ADR 0061). Si lo pide y
    # el sitio no tiene a quién mandarlos, se para aquí y se dice —no se despliega un
    # equipo que cuenta lo que pasa a un buzón que no existe—.
    registro = destino_de_registro(world, env)
    cuentan = [n["name"] for n in nodes
               if ((n.get("configure") or {}).get("logging") or {}).get("enabled")]
    if cuentan and registro is None:
        raise LabError(
            "los equipos " + ", ".join(cuentan) + " declaran el área 'logging' y el sitio "
            "no tiene a quién mandar sus registros: `observabilidad.registro.recoger` no "
            "está encendido en netlabs.yml o el invitado de gestión "
            f"({management['guest']}) todavía no existe. Se enciende la escucha y se "
            "despliega el servicio antes (ADR 0019)"
        )
    if cuentan and registro is not None:
        effects.append(
            f"registros de {', '.join(cuentan)} -> {registro['destino']}:{registro['puerto']}: "
            "el equipo cuenta lo que pasa y la vista lo guarda"
        )

    return {
        "lab": name,
        "pool": pool,
        "nodes": nodes,
        "effects": effects,
        "steps": steps,
        "stages": sorted({n["stage"] for n in nodes}),
        "surplus": [int(g["vmid"]) for g in sobra],
        "rutas": rutas,
        "salidas": salidas,
        "registro": registro,
        "tunnel_forwards": [
            {"vmid": n["vmid"], "role": n["role"], "address": n["mgmt_address"]}
            for n in nodes
            if n["management"]
        ],
    }


def rutas_suma(acumulado: dict, world: dict, env: dict, lab: dict) -> dict:
    """Suma a la tabla del sitio las rutas que pide un laboratorio, si existe.

    `apply --site` no despliega laboratorios: deja al día lo que es del sitio. Pero las
    rutas hacia las redes de los laboratorios viven en el invitado de gestión, y cuando
    ese invitado se reinicia se las lleva todas por delante. Reponerlas obligaba a
    aplicar cada laboratorio a mano —y a acordarse de cuáles—, con lo que un reinicio
    dejaba el sitio ciego y en rojo hasta que alguien lo notaba.

    Aquí la pregunta es la misma de siempre, leída del hipervisor y no de un fichero:
    **¿existe este laboratorio?** Si su pool tiene invitados, existe y pide sus rutas.
    Si no, no pide nada — ni ruta ni espacio, porque un laboratorio que ya no está no
    manda sobre la tabla.

    Se devuelve el acumulado (`{rutas, espacios}`) para que el playbook lo llame una vez
    por laboratorio declarado y la tabla salga de sumar, no de un estado guardado. Dos
    laboratorios que declaren el mismo espacio no se pelean: la primera ruta que llega
    se queda y el espacio se cuenta una vez.

    Las rutas se calculan sobre lo que el hipervisor tiene, no sobre el plan del
    laboratorio: un router declarado y ausente no es salto, y un puesto ausente no
    pide un vmid para que la tabla se pueda escribir.
    """
    tabla = {"rutas": list((acumulado or {}).get("rutas") or []),
             "espacios": list((acumulado or {}).get("espacios") or [])}
    world = world or {}
    pool = (lab or {}).get("lab")
    if not pool:
        raise LabError("un laboratorio sin nombre no puede pedir rutas")
    if not any(g.get("pool") == pool for g in world.get("invitados") or []):
        # No está desplegado: no manda sobre la tabla del sitio.
        return tabla

    lab = normalizar(lab)
    validate_world(world, lab, env)
    ya = set(tabla["espacios"])
    for ruta in _rutas(lab, _vivos(lab, world, env)):
        if ruta["space"] in {r["space"] for r in tabla["rutas"]}:
            continue
        tabla["rutas"].append(ruta)
    for espacio in lab.get("address_spaces") or []:
        red = str(ipaddress.ip_network(espacio, strict=False))
        if red not in ya:
            tabla["espacios"].append(red)
            ya.add(red)
    return tabla


def _endpoint(role: str, designador: str) -> str:
    """La punta de un cable: el rol y la boca tal y como la numera el panel (`rte1s1`).

    El nombre del puente tiene que caber en los 15 caracteres de un nombre de interfaz de
    Linux, así que la punta no puede pasar de seis: el rol mide SIEMPRE cuatro (dos de
    tipo, una de función y el ordinal) y la boca viene detrás en dos (`e3`, `s1`) o, si
    tiene dos cifras, en dos sin letra (`13`), que es el mismo trato que ya tenían las
    bocas de cobre a partir de la 10. La boca la elige `_designador_de_pata` —el número
    del panel, no el ordinal del cableado—, así que la punta dice un puerto que existe.
    """
    return f"{role}{designador}"


def _nombre_de_salida(letra: str, red: str) -> str:
    """El puente de una salida: la letra del laboratorio y el nombre de su red.

    Lleva la letra delante por lo mismo que un cable —todos los laboratorios tienen
    una salida, y dos con el mismo nombre de red no pueden compartir puente— y tiene
    que caber en los 15 caracteres de un nombre de interfaz de Linux.
    """
    nombre = f"{letra}_{red}"
    if len(nombre) > 15:
        raise LabError(
            f"la salida {red!r} no cabe en un nombre de interfaz (15 caracteres): "
            f"{nombre!r} es más largo. Acorta el nombre de la red"
        )
    return nombre


def cables(lab: dict) -> dict:
    """Los cables del laboratorio, con su nombre y la red que transportan.

    El nombre empieza por la letra del laboratorio y sigue con sus dos puntas, así
    que dos laboratorios con la misma topología en el mismo hipervisor no comparten
    un solo puente. Devuelve `{equipo: {puerto: nombre}}` para que cada interfaz
    sepa qué puente lleva, y `cables` con la lista ordenada para crear los puentes.

    Una red con `exit: true` no es un cable: tiene una sola punta y no une dos
    puertos, así que no transporta nada dentro del laboratorio. Es la salida a la
    red pública, y su puente es del entorno —uno por laboratorio y red— con la
    primera dirección de su tramo del lado del hipervisor, que es la puerta que ve
    el router. Van en `exits`, y ocupan su puerto como cualquier otra pata.
    """
    lab = normalizar(lab)
    letra = lab["lab"][0]
    by_role = {n["role"]: n for n in lab["nodes"]
               if isinstance(n, dict) and isinstance(n.get("role"), str)}
    cidrs = {n["name"]: str(ipaddress.ip_network(n["address"], strict=False)) for n in lab["networks"]}
    salidas = {n["name"]: n for n in lab["networks"] if n.get("exit")}
    per_port = {}
    links = []
    exits = []
    # Una boca, un designador: dos bocas del mismo aparato no pueden compartir el nombre
    # de su punta. Pasa cuando el panel pasa de nueve —la jaula 10 y el cobre 10 se
    # llaman las dos `10`— y se dice aquí, con las dos bocas, en vez de dejar que dos
    # cables pidan el mismo puente (el segundo `add` fallaría a mitad del despliegue).
    designadores: dict[str, dict[str, str]] = {}

    def _punta(role: str, port) -> str:
        designador = _designador_de_pata(by_role[role], port)
        if len(designador) > 2:
            raise LabError(
                f"la boca {port!r} de {role!r} no cabe en el nombre de un puente: su "
                f"punta sería {designador!r} y el puente tiene 15 caracteres. Una boca "
                "de tres cifras o un canal de jaula QSFP+ no caben en esta nomenclatura"
            )
        de_este = designadores.setdefault(role, {})
        if designador in de_este and de_este[designador] != port:
            raise LabError(
                f"las bocas {de_este[designador]!r} y {port!r} de {role!r} se llaman "
                f"igual en un puente ({designador!r}): con dos cifras la boca pierde su "
                "letra. Cablea una de las dos por otra boca"
            )
        de_este[designador] = port
        return _endpoint(role, designador)

    for link in lab["cables"]:
        a, z = link["a"], link["z"]
        ea = _punta(a["node"], a["port"])
        ez = _punta(z["node"], z["port"])
        name = f"{letra}_{ea}_{ez}"
        if len(name) > 15:
            raise LabError(
                f"el cable {name!r} no cabe en un nombre de interfaz (15 caracteres): "
                "acorta el nombre del equipo o usa menos puertos"
            )
        red = red_de_pata(by_role[a["node"]], a["port"])
        per_port.setdefault(a["node"], {})[a["port"]] = name
        per_port.setdefault(z["node"], {})[z["port"]] = name
        # `space` es el CIDR de la red que el cable transporta, no su nombre: es
        # lo que otro laboratorio puede leer del comentario para no pisarlo.
        # `a_boca`/`z_boca` son la boca como la nombra el aparato (`sfp-sfpplus1`):
        # la documentación las enseña junto a la punta para que la nomenclatura del
        # puente no haya que traducirla a mano.
        links.append({"name": name, "a": ea, "z": ez, "space": cidrs[red],
                      "a_boca": nombre_de_routeros(by_role[a["node"]], a["port"]),
                      "z_boca": nombre_de_routeros(by_role[z["node"]], z["port"])})

    # Las bocas sin cable: un aparato real las tiene y las enseña caídas. Se cuelgan de
    # un puente ciego —uno POR EQUIPO, no uno compartido— para que RouterOS las muestre
    # sin que dos aparatos queden unidos por sus bocas libres, que sería un cable que
    # nadie ha declarado. Un equipo con `bocas: cableadas` no las emula.
    puentes_ciegos = {}
    for nodo in lab["nodes"]:
        if _ficha(nodo) is None or nodo.get("bocas", "completas") == "cableadas":
            continue
        if not bocas_libres(nodo):
            continue
        puente = f"{letra}_{nodo['role']}libres"
        if len(puente) > 15:
            raise LabError(
                f"el equipo {nodo['role']!r} no cabe en un nombre de interfaz (15 caracteres) "
                f"para sus bocas libres: {puente!r} es más largo"
            )
        puentes_ciegos[nodo["role"]] = puente

    # Dos recursos no pueden compartir puente: un nombre de red con forma de par de
    # puntas (`rte1p1_wsp1p1`) produce el mismo puente que el cable entre esos dos
    # puertos, y el plan pediría crearlo dos veces —la segunda falla y deja el
    # despliegue a medias—. Se rechaza aquí, que es donde se ven los dos nombres.
    nombres_de_cable = {c["name"] for c in links} | set(puentes_ciegos.values())

    # Las salidas: cada una con su puente y su tramo, una sola vez aunque dos equipos
    # de la misma sede la compartan —salir los dos por el mismo cable es decisión suya—.
    vistas = set()
    for nodo in lab["nodes"]:
        for boca, red in patas_declaradas(nodo):
            if red not in salidas:
                continue
            puente = _nombre_de_salida(letra, red)
            if puente in nombres_de_cable:
                raise LabError(
                    f"la salida {red!r} produce el puente {puente!r}, que ya es el nombre "
                    "de un cable: renombra la red para que su puente no choque con un cable"
                )
            per_port.setdefault(nodo["role"], {})[boca] = puente
            if puente in vistas:
                continue
            vistas.add(puente)
            tramo = ipaddress.ip_network(cidrs[red])
            if tramo.num_addresses < 2:
                raise LabError(
                    f"la salida {red!r} ({tramo}) no tiene sitio para una puerta: "
                    "un tramo de salida necesita al menos dos direcciones"
                )
            exits.append({"name": puente, "red": red, "space": cidrs[red],
                          "address": str(tramo[1]), "netmask": str(tramo.netmask)})
    return {"per_port": per_port, "cables": links, "exits": exits, "ciegos": puentes_ciegos}


def _reservar_direcciones(nodes: list[dict]) -> None:
    """Convierte cada `reserve` de un nodo final en una concesión fija del router.

    La reserva no es un objeto del invitado: es una entrada en el servidor DHCP del
    router que sirve su red. Se inyecta en el `configure.dhcp_server` del router para
    que `converge._dhcp_ops` la trate como cualquier otra diferencia declarada, sin
    que el laboratorio tenga que repetir la MAC ni el nombre del servidor.

    La reserva cae en UNA de las redes del nodo —la que la contiene— y de ahí salen la
    interfaz y su MAC: un puesto con dos patas no puede acabar reservado en el servidor
    de la primera con la tarjeta de la segunda. Las colisiones con direcciones ya
    declaradas las rechaza `_validate_reservas` antes de llegar aquí.
    """
    for nodo in nodes:
        direccion = nodo.get("reserve")
        if not direccion:
            continue
        reservada = ipaddress.ip_address(direccion)
        cidrs = {n["name"]: ipaddress.ip_network(n["address"], strict=False)
                 for n in nodo["networks"]}
        indice = next(
            (iface["index"] for iface in nodo["interfaces"]
             if iface.get("network") in cidrs
             and reservada in cidrs[iface["network"]]),
            None,
        )
        # `_validate_node` ya garantiza que la reserva cae en una red del nodo; el
        # guardia está por si esa comprobación cambia, para no reservar en la red
        # equivocada en silencio.
        if indice is None:
            raise LabError(
                f"la reserva {direccion} de {nodo['role']!r} no cae en ninguna red del nodo"
            )
        red = nodo["interfaces"][indice]["network"]
        mac = nodo["interfaces"][indice]["mac"]
        servidor = None
        for router in nodes:
            if router["type"] not in ("router", "firewall"):
                continue
            for item in (router.get("configure") or {}).get("dhcp_server") or []:
                if item.get("network") == red:
                    servidor = (router, item)
                    break
            if servidor:
                break
        if servidor is None:
            raise LabError(
                f"el nodo {nodo['role']!r} reserva {direccion} en la red {red!r}, "
                "pero ningún router declara un servidor DHCP para esa red"
            )
        _router, item = servidor
        item.setdefault("leases", []).append({
            "address": direccion,
            "mac": mac,
            "role": nodo["role"],
        })


def _build_node(node, vmid, lab_name, lab, env, mgmt_net, cables) -> dict:
    kind = node["type"]
    code = TYPES[kind]["code"]
    redes = {n["name"]: ipaddress.ip_network(n["address"], strict=False) for n in lab["networks"]}
    cableadas = dict(patas_declaradas(node))
    ciego = cables["ciegos"].get(node["role"])
    interfaces = []
    for tarjeta in tarjetas_de(node):
        ident = tarjeta["ident"]
        if ident in cableadas:
            red = cableadas[ident]
            puente = cables["per_port"][node["role"]][ident]
        else:
            # Una boca sin cable existe en el aparato y se enseña: cuelga de un puente
            # ciego —aislado por equipo— para que RouterOS la muestre caída sin que el
            # motor invente un cable que nadie declaró.
            red = None
            puente = ciego
        interfaces.append({
            "index": tarjeta["index"],
            # El nombre real de la boca (`sfp-sfpplus1`): es lo que el motor renombra en
            # RouterOS para que un cable a esa boca caiga donde el aparato la llama así.
            "name": tarjeta["name"],
            # El nombre que RouterOS le da sola, por orden de creación: si el de la boca
            # no es éste, el motor la renombra. Un nodo sin modelo no se renombra nunca.
            "default_name": tarjeta["default_name"],
            "port_type": tarjeta["type"],
            "network": red,
            "bridge": puente,
            "mac": derive_mac(vmid, tarjeta["index"]),
            # La etiqueta dice el cable que de verdad lleva la tarjeta, no la red:
            # si dijera la red, el plan mentiría sobre lo que hay en el hipervisor.
            "label": f"net{tarjeta['index']}={puente}",
            "dummy": ident not in cableadas,
            "management": False,
            "address": None,
            "gateway": None,
        })
    # La pata de gestión no es una tarjeta de más: es la última boca de cobre del aparato,
    # cableada al puente de gestión. Un equipo sin modelo no promete panel y sigue ganando
    # la tarjeta aparte, que es como se desplegaban los laboratorios pequeños.
    management = TYPES[kind]["network_device"]
    boca_de_la_gestion = boca_de_gestion(node) if management else None
    if boca_de_la_gestion is not None:
        boca = next(i for i in interfaces if i["name"] == boca_de_la_gestion)
        if not boca["dummy"]:
            raise LabError(
                f"la boca {boca['name']!r} de {node.get('role')!r} es la de gestión —la "
                "última de cobre, como el cable al switch de gestión de un armario— y el "
                "laboratorio la está cableando. O se le da un aparato con más bocas de "
                "cobre, o se deja libre esa")
        direccion = derive_management(vmid, env["management"]["address_space"])
        boca.update({
            "network": None,
            "bridge": env["management"]["bridge"],
            "label": f"net{boca['index']}=oob({direccion})",
            "dummy": False,
            "management": True,
        })
    elif management:
        index = len(interfaces)
        address = derive_management(vmid, env["management"]["address_space"])
        interfaces.append({
            "index": index,
            "name": f"ether{index + 1}",
            "default_name": f"ether{index + 1}",
            "port_type": None,
            "network": None,
            "bridge": env["management"]["bridge"],
            "mac": derive_mac(vmid, index),
            "label": f"net{index}=oob({address})",
            "dummy": False,
            "management": True,
            "address": None,
            "gateway": None,
        })

    address = node.get("address")
    static = None if address in (None, "dhcp") else str(ipaddress.ip_interface(address))
    reservada = None
    if address == "dhcp" and node.get("reserve"):
        reservada = str(ipaddress.ip_address(node["reserve"]))
    # Un puesto con dirección fija sale por la puerta que declara el router de su red;
    # si nadie la declara, la primera del rango. Se deriva, no se pide.
    if static and not TYPES[kind]["network_device"]:
        interfaces[0]["address"] = static
        interfaces[0]["gateway"] = _gateway_for(lab, patas_declaradas(node)[0][1])
    # El plan no comparte estructura con la declaración que recibe: si el motor
    # añadiera la concesión al `dhcp_server` del laboratorio, el segundo plan de la
    # misma declaración la volvería a validar y rechazaría su propia clave.
    configure = copy.deepcopy(node.get("configure") or {})
    # El área `agente` de un nodo final se expande aquí, con el entorno delante: el
    # laboratorio dice que se mira por dentro y el sitio dice con qué.
    _expandir_agente(configure, env)
    return {
        "role": node["role"],
        "type": kind,
        "guest": TYPES[kind]["guest"],
        "vmid": vmid,
        "name": node["role"],
        "description": f"netlabs lab={lab_name} role={node['role']}",
        "stage": node["stage"],
        "after": node.get("after") or [],
        # De fábrica, lo que cabe: un core y 256 MB. Medido en un aparato de red desplegado,
        # con sus bocas todas y su SNMP en marcha: 61–74 MB y 0,6 % de CPU, así que 256 deja
        # más del triple de aire. Un CHR no necesita disco —1 GB— y un nodo final sí, dos. El
        # laboratorio puede declarar otra cosa y manda lo declarado.
        "cores": (node.get("resources") or {}).get("cores", 1),
        "memory": (node.get("resources") or {}).get("memory", 256),
        "disk": (node.get("resources") or {}).get("disk",
                                                   1 if TYPES[kind]["network_device"] else 2),
        "image": node.get("image") or (
            # Un cortafuegos es un router filtrando: el mismo aparato, la misma imagen.
            env["proxmox"]["template_router"] if TYPES[kind]["network_device"] else None
        ),
        # El estado declarado de cada boca cruza hasta aquí: el plan despliega con este
        # nodo, y una boca que el laboratorio deja encendida sin cable tiene que seguir
        # encendida al converger, no sólo al validar.
        "puertos": copy.deepcopy(node.get("puertos") or {}),
        "interfaces": interfaces,
        "management": management,
        "mgmt_address": str(derive_management(vmid, env["management"]["address_space"])) if management else None,
        # La dirección con la que la vista registra este nodo: la de gestión para un
        # equipo de red, la estática o la reservada para un nodo final. Un `dhcp` sin
        # reserva no tiene ninguna todavía, y por eso no entra en el registro ni en el
        # mapa; con reserva sí, porque el servidor siempre le dará esa.
        "netxms_address": (
            str(derive_management(vmid, env["management"]["address_space"])) if management
            else (str(ipaddress.ip_interface(static).ip)
                  if static and not TYPES[kind]["network_device"] else reservada)
        ),
        "address": static or ("dhcp" if address == "dhcp" else None),
        "reserve": reservada,
        "networks": [{"name": red, "address": str(redes[red])}
                     for _, red in patas_declaradas(node)],
        "configure": configure,
    }


def _build_control_node(node, vmid, lab_name, env, mgmt_net) -> dict:
    """El nodo de control: una sola pata en la red de gestión y nombre de servicio.

    Se llama por su rol, no por `<código>-<rol>`: es el servicio que ya existía
    antes de que hubiera motor, y renombrarlo en caliente no es una opción. Su
    MAC y su dirección se derivan del vmid, igual que las del resto.
    """
    management = env["management"]
    address = derive_management(vmid, management["address_space"])
    prefix = ipaddress.ip_network(management["address_space"], strict=False).prefixlen
    # El invitado de control **es** el de gestión, y ese se declara en `netlabs.yml`
    # (`management`): sus recursos salen de ahí, no de un número por defecto. Si el
    # laboratorio no declarara unos, el plan pediría 1 core contra los 2 del invitado
    # vivo y `apply a_bootstrap` se pararía diciendo que hace falta destroy —un desacuerdo
    # entre el sitio y el laboratorio que no existe en la realidad—. El laboratorio puede
    # sobreescribirlos con `resources` si algún día hace falta.
    resources = node.get("resources") or {}
    return {
        "role": node["role"],
        "type": node["type"],
        "guest": TYPES[node["type"]]["guest"],
        "vmid": vmid,
        "name": node["role"],
        "description": f"netlabs lab={lab_name} role={node['role']}",
        "stage": node["stage"],
        "after": node.get("after") or [],
        "cores": resources.get("cores", management["cores"]),
        "memory": resources.get("memory", management["memory"]),
        "disk": resources.get("disk", management["disk"]),
        "image": node.get("image"),
        "interfaces": [{
            "index": 0,
            "network": None,
            "bridge": management["bridge"],
            "mac": derive_mac(vmid, 0),
            "address": f"{address}/{prefix}",
            "gateway": management["gateway"],
            "label": f"net0=oob({address})",
        }],
        "management": False,
        "control": True,
        "mgmt_address": str(address),
        "address": f"{address}/{prefix}",
        "networks": [],
        "configure": node.get("configure") or {},
    }


def _gateway_for(lab: dict, network: str) -> str:
    """La puerta de una red es la dirección que el router declara en ella; si no
    declara ninguna, la primera del rango. Es derivación, no un número escrito."""
    for node in lab["nodes"]:
        if not TYPES[node["type"]]["network_device"]:
            continue
        for item in (node.get("configure") or {}).get("addresses") or []:
            if item["network"] == network:
                return str(ipaddress.ip_interface(item["address"]).ip)
    for declared in lab["networks"]:
        if declared["name"] == network:
            return str(ipaddress.ip_network(declared["address"]).network_address + 1)
    raise LabError(f"la red {network!r} no está declarada y no tiene puerta")


def _pares_de_la_tarjeta(linea: str) -> dict[str, str]:
    """Los pares `clave=valor` de una línea `netN`, tal como los escribió Proxmox."""
    pares = {}
    for parte in str(linea or "").split(","):
        nombre, _, dato = parte.strip().partition("=")
        if nombre:
            pares[nombre] = dato
    return pares


def _tarjetas_del_config(config) -> dict[int, tuple[str | None, str | None]] | None:
    """Las tarjetas que un invitado tiene ESCRITAS en su config, por índice: (puente, MAC).

    Proxmox guarda cada tarjeta en una clave `netN` con pares `clave=valor`; el
    puente es lo que dice por dónde sale y la MAC —`virtio=` en una máquina, `hwaddr=`
    en un contenedor— es la identidad con la que el invitado se presenta. Se devuelven
    las DOS: la reserva DHCP se ata a la MAC, así que un cambio de derivación que sólo
    alcanzara a la reserva dejaría al puesto sin la dirección que el router le guarda.
    Se devuelve `None` cuando el config no se leyó —un invitado sin config no se
    compara— y un diccionario vacío cuando se leyó y no tiene ninguna tarjeta, que sí
    es una diferencia.
    """
    if not isinstance(config, dict):
        return None
    tarjetas = {}
    for clave, valor in config.items():
        coincidencia = re.fullmatch(r"net(\d+)", str(clave))
        if not coincidencia:
            continue
        pares = _pares_de_la_tarjeta(valor)
        mac = (pares.get("virtio") or pares.get("hwaddr") or "").upper() or None
        tarjetas[int(coincidencia.group(1))] = (pares.get("bridge"), mac)
    return tarjetas


def _con_el_puente(linea: str, tarjeta: dict, invitado: str) -> str:
    """La misma tarjeta —modelo y MAC— con la salida que pide la declaración.

    La línea del config no es sólo el puente: lleva el modelo, la MAC y, en un
    contenedor, el nombre de la interfaz de dentro y su dirección. Se reescribe SÓLO lo
    que el motor declara —`bridge=`, `link_down=` y, en un contenedor, `ip=` y `gw=`— y
    se conserva el resto tal cual vino del hipervisor; reescribirla desde cero perdería
    lo que el motor no declara.

    `bridge=` puede faltar si alguien desconectó la tarjeta a mano: se añade, o el
    invitado se quedaría para siempre sin la salida que la declaración pide. Y una boca
    sin cable nace con `link_down=1`: al cablearla hay que retirarlo, o la tarjeta queda
    en el puente nuevo con el enlace bajado y RouterOS no la levanta por su cuenta.
    """
    partes = [parte.strip() for parte in str(linea or "").split(",") if parte.strip()]
    partes = [parte for parte in partes
              if parte.partition("=")[0] not in ("bridge", "link_down", "ip", "gw")]
    partes.append(f"bridge={tarjeta['bridge']}")
    if tarjeta.get("dummy"):
        partes.append("link_down=1")
    if invitado == "lxc":
        if tarjeta.get("address"):
            partes.append(f"ip={tarjeta['address']}")
            if tarjeta.get("gateway"):
                partes.append(f"gw={tarjeta['gateway']}")
        else:
            partes.append("ip=dhcp")
    return ",".join(partes)


def _la_tarjeta_ya_es(linea: str, tarjeta: dict, invitado: str) -> bool:
    """¿La línea `netN` escrita ya pide lo mismo que la declaración?

    Se compara sólo lo que el motor declara: por dónde sale la tarjeta, si su enlace
    está bajado y —en un contenedor— su dirección y su puerta. El modelo, la MAC y el
    nombre de dentro son de la tarjeta y no cambian al moverla. Así una tarjeta que sólo
    cambió de cable, o un contenedor cuya dirección declarada cambió, se reescriben una
    vez y no en cada `apply`.
    """
    pares = _pares_de_la_tarjeta(linea)
    if pares.get("bridge") != tarjeta.get("bridge"):
        return False
    if (pares.get("link_down") == "1") != bool(tarjeta.get("dummy")):
        return False
    if invitado == "lxc":
        if pares.get("ip") != (tarjeta.get("address") or "dhcp"):
            return False
        if tarjeta.get("address") and pares.get("gw") != tarjeta.get("gateway"):
            return False
    return True


def _diferencia_del_invitado(built: dict, existing: dict) -> dict | None:
    """Qué hay que hacer con un invitado que ya existe, sin tocar a los demás.

    Antes cualquier diferencia de recursos paraba el plan con un «hace falta
    destroy», y el destroy se lleva el laboratorio entero: subir la memoria de ocho
    switches costaba tirar otros dieciséis equipos que estaban bien. Arreglar uno
    costaba arreglarlos todos.

    Se distinguen dos arreglos, cada uno sobre UN invitado:

    - `guest_set`: recursos y, si sólo cambió el nombre del puente de una tarjeta,
      también su línea `netN`. Proxmox los escribe en el config del invitado; como
      aquí no hay globo de memoria, se para un momento y vuelve a arrancar. Su disco
      no se toca: no pierde lo que tenía dentro.
    - `guest_recreate`: lo que no se cambia en caliente de ninguna manera —de máquina
      virtual a contenedor, el nombre, que es el del rol, o una tarjeta que cambia de
      número, de MAC o de juego, que dicen por dónde habla cada pata—: se retira ese y
      se vuelve a crear ese, y sólo ese.
    """
    if int(existing["vmid"]) != built["vmid"]:
        raise LabError(
            f"el rol {built['role']!r} sale con vmid {built['vmid']} y en el mundo está con "
            f"{existing['vmid']}: un vmid no se reescribe, porque los demás invitados y los "
            "puentes lo referencian por número"
        )
    motivo = ""
    if existing.get("name") and existing["name"] != built["name"]:
        motivo = f"se llamaba {existing['name']!r}"
    elif {existing.get("type")} != {built["guest"]}:
        motivo = f"pasa de {existing.get('type')} a {built['guest']}"
    if motivo:
        return {"op": "guest_recreate", "vmid": built["vmid"], "name": built["name"],
                "type": existing.get("type"), "built": built, "motivo": motivo}

    # Las tarjetas tampoco se cambian en caliente sin dejar de ser las que el invitado
    # tiene: si la declaración nueva usa otra pata para la gestión o para la salida, el
    # invitado viejo seguiría hablando por la tarjeta de antes. Se compara también la
    # MAC: es lo que ata una reserva DHCP a su puesto, y una tarjeta que conserva el
    # puente con la MAC vieja deja la reserva apuntando a una tarjeta que ya no existe.
    # Se rehace SÓLO éste, que es lo que vuelve a poner cada tarjeta en su sitio sin
    # tocar a los demás.
    # Un invitado de control se ADOPTA, no se crea: rehacerlo sería tirar el invitado
    # que sostiene la gestión del sitio. Sus tarjetas se dan por buenas aunque el
    # config diga otra cosa; lo que el motor converge en él es su interior, por SSH.
    #
    # Un cambio SÓLO del nombre del puente no es una tarjeta distinta: mismo índice,
    # misma MAC, otra salida. Renombrar un cable (ADR 0058) mandaba al invitado a
    # `guest_recreate`, y rehacerlo lo borra con `purge=1`: se perdía su disco por un
    # nombre. Se reescribe su `netN` con el puente nuevo, igual que `guest_set`
    # reescribe los recursos; la tarjeta que se rehace de verdad es la que cambia de
    # número, de MAC o de juego, no la que cambia de cable.
    tarjetas = _tarjetas_del_config(existing.get("config_interfaces"))
    redes: dict[str, str] = {}
    movidas: list[dict] = []
    if not built.get("control") and tarjetas is not None:
        esperadas = {int(i["index"]): i for i in built.get("interfaces") or []}
        if (set(tarjetas) != set(esperadas)
                or {i: mac for i, (_puente, mac) in tarjetas.items()}
                != {indice: (tarjeta.get("mac") or "").upper() or None
                    for indice, tarjeta in esperadas.items()}):
            return {"op": "guest_recreate", "vmid": built["vmid"], "name": built["name"],
                    "type": existing.get("type"), "built": built,
                    "motivo": "sus tarjetas no son las declaradas"}
        crudas = existing.get("config_interfaces") or {}
        for indice, (puente, _mac) in sorted(tarjetas.items()):
            nueva = esperadas[indice]
            cruda = crudas.get(f"net{indice}", "")
            # La tarjeta se reescribe cuando lo que el motor declara de ella ya no es
            # lo escrito: su salida, el estado de su enlace o, en un contenedor, su
            # dirección y su puerta. Un `bridge=` que falta también entra aquí, o el
            # invitado se pararía y arrancaría en cada `apply` sin reconectarse nunca.
            if _la_tarjeta_ya_es(cruda, nueva, built["guest"]):
                continue
            redes[f"net{indice}"] = _con_el_puente(cruda, nueva, built["guest"])
            movida = {"index": indice, "antes": puente, "ahora": nueva.get("bridge")}
            if built["guest"] == "lxc":
                antes = _pares_de_la_tarjeta(cruda).get("ip") or "dhcp"
                ahora = nueva.get("address") or "dhcp"
                if antes != ahora:
                    movida["direccion"] = f"{antes} -> {ahora}"
            movidas.append(movida)

    # Los valores ESCRITOS en su config mandan; los del clúster son de en marcha y no
    # ven el cambio que aún no se ha aplicado (a un invitado encendido se le cambia la
    # memoria en el config y sigue con la vieja hasta reiniciar).
    cores_vivos = existing.get("config_cores")
    if cores_vivos is None:
        cores_vivos = existing.get("cores")
    memoria_mb = existing.get("config_memory")
    if not memoria_mb:
        memoria_bytes = existing.get("memory_bytes")
        memoria_mb = (int(memoria_bytes) // (1024 * 1024)) if memoria_bytes else None

    nuevo: dict = {}
    if cores_vivos is not None and int(cores_vivos) != int(built["cores"]):
        nuevo["cores"] = int(built["cores"])
    if memoria_mb and int(memoria_mb) != int(built["memory"]):
        nuevo["memory"] = int(built["memory"])
    if not nuevo and not redes:
        return None
    paso = {
        "op": "guest_set",
        "vmid": built["vmid"],
        "name": built["name"],
        "type": built["guest"],
        "status": existing.get("status") or "unknown",
        "cores": int(built["cores"]),
        "memory": int(built["memory"]),
        # Cuántas tarjetas tiene este invitado. El paso no lleva la lista de interfaces —la
        # tiene el nodo del plan—, pero el tope de espera del arranque que este paso
        # provoca se deriva de ellas: se para y se vuelve a arrancar, y un aparato de
        # veintisiete tarjetas tarda mucho más que uno de cinco.
        "tarjetas": len(built.get("interfaces") or []),
        # Lo que tenía, para poder contarlo en el plan y en el informe: un plan que
        # dice el valor nuevo y calla el viejo no enseña la diferencia.
        "tenia": {"cores": cores_vivos, "memory": memoria_mb},
    }
    if redes:
        # Las líneas `netN` enteras, no sólo el puente nuevo: la tarjeta lleva más cosas
        # —el modelo, la MAC, el nombre de dentro— y se reescribe la misma con otra
        # salida. `movidas` es lo que el plan cuenta; `redes` es lo que el apply escribe.
        paso["redes"] = redes
        paso["movidas"] = movidas
    return paso


def _check_foreign_spaces(world: dict, lab: dict, env: dict) -> None:
    """Los espacios declarados no se pisan con lo que ya hay en el hipervisor."""
    mine = {ipaddress.ip_network(s, strict=False) for s in lab["address_spaces"]}
    for bridge in world.get("bridges") or []:
        comment = bridge.get("comments") or ""
        other = lab_from_comment(comment)
        if not other or other == lab["lab"]:
            continue
        # Un puente es un cable tonto: no lleva CIDR. El espacio del otro
        # laboratorio viaja en la marca, que es lo que se puede leer de él.
        cidr = _space_from_comment(comment) or bridge.get("cidr")
        if not cidr:
            continue
        try:
            live = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            continue
        for space in mine:
            if space.overlaps(live):
                raise LabError(
                    f"el espacio {space} del laboratorio '{lab['lab']}' se pisa con el de '{other}' "
                    f"({live} en {bridge['iface']}): los espacios de direcciones tienen que ser disjuntos"
                )


def lab_from_comment(comment: str):
    # El nombre de un laboratorio lleva guion bajo (`b_router_dos_puestos`) y la letra
    # por la que empieza: si la marca se partiera en la primera palabra, el laboratorio
    # no se reconocería a sí mismo y se tomaría por otro con el mismo espacio. El
    # patrón es el de un nombre válido (`LAB_NAME_RE`: minúsculas, una letra inicial y
    # guion bajo), no uno más ancho: una marca como `lab=a_x-space=...` contaría como
    # un laboratorio distinto, y esto decide qué puentes se retiran en `bridge_destroy`.
    match = re.search(r"netlabs\s+lab=([a-z][a-z0-9_]*)", comment)
    return match.group(1) if match else None


def _space_from_comment(comment: str):
    match = re.search(r"\bspace=([0-9./]+)", comment or "")
    return match.group(1) if match else None


def _ids_of(invitados) -> set:
    return {int(g["vmid"]) for g in invitados if g.get("vmid") is not None}


def _lowest_free(taken: set, low: int, high: int) -> int:
    for vmid in range(low, high + 1):
        if vmid not in taken:
            return vmid
    raise LabError(
        f"no queda ningún vmid libre entre {low} y {high} en el clúster: "
        "retira algún invitado o sube el rango en netlabs.yml"
    )


# ---------------------------------------------------------------------------
# El servicio de gestión: el invitado persistente que abre el camino
# ---------------------------------------------------------------------------

def site(world: dict, env: dict) -> dict:
    """La identidad del invitado de gestión, que no pertenece a ningún laboratorio.

    Se deriva igual que la de un invitado de laboratorio (vmid libre más bajo,
    MAC y dirección función del vmid) y por eso no hay un número escrito en el
    repositorio. No sale del pool de ningún laboratorio y `destroy` de un
    laboratorio no lo toca.
    """
    management = env["management"]
    used = set(int(v) for v in (world.get("used_vmids") or []))
    used |= _ids_of(world.get("invitados") or [])
    vmid = _lowest_free(used, env["vmids"]["min"], env["vmids"]["max"])
    address = derive_management(vmid, management["address_space"])
    # El invitado de gestión se reconoce por su NOMBRE, no por su pool: es el servicio
    # que ya existía antes que el motor y su nombre es único en el hipervisor. Cuando el
    # laboratorio que lo declara cambia de nombre, su pool cambia con él y el invitado
    # se queda en el viejo: reconocerlo por el pool lo daría por ausente y el motor
    # crearía un segundo servicio al lado del que ya corre. La diferencia de pool se
    # arregla moviéndolo (`allow-move`, medido en la API), no creando otro.
    existing = next(
        (g for g in world.get("invitados") or [] if g.get("name") == management["guest"]),
        None,
    )
    if existing:
        vmid = int(existing["vmid"])
        address = derive_management(vmid, management["address_space"])
    pool_actual = (existing or {}).get("pool") or None
    return {
        # El rol y el nombre salen de netlabs.yml: el motor no sabe qué servicio
        # corre dentro, sólo que hay un invitado de gestión que abre el camino.
        "role": management["guest"],
        "type": "control",
        "guest": "lxc",
        "vmid": vmid,
        "name": management["guest"],
        "description": f"netlabs site=management role={management['guest']}",
        "stage": 1,
        "after": [],
        "cores": management["cores"],
        "memory": management["memory"],
        "disk": management["disk"],
        "image": None,
        "interfaces": [{
            "index": 0,
            "network": None,
            "bridge": management["bridge"],
            "mac": derive_mac(vmid, 0),
            "address": f"{address}/{ipaddress.ip_network(management['address_space']).prefixlen}",
            "gateway": management["gateway"],
            "label": f"net0=oob({address})",
        }],
        "management": False,
        "mgmt_address": str(address),
        "address": f"{address}/{ipaddress.ip_network(management['address_space']).prefixlen}",
        "networks": [],
        "configure": {},
        "exists": existing is not None,
        "pool": management["pool"],
        "pool_actual": pool_actual,
        "mover": existing is not None and pool_actual != management["pool"],
    }


# ---------------------------------------------------------------------------
# La documentación de cada laboratorio: una región generada, comprobada
# ---------------------------------------------------------------------------

DOC_BEGIN = "<!-- netlabs:begin -- generado por `./netlabs docs`; no se edita a mano -->"
DOC_END = "<!-- netlabs:end -->"


def _render_control_docs(lab: dict, env: dict) -> str:
    """La página de un laboratorio de control: un servicio, no una topología.

    No hay cables ni redes que dibujar, así que la tabla sería una mentira con
    columnas vacías. Se dice lo que el laboratorio es: qué nodo, en qué red vive y
    qué áreas convergerá dentro.
    """
    management = env["management"]
    lines = [DOC_BEGIN, "", f"## {lab['lab']}", ""]
    lines.append("Tipo: control (servicio persistente del sitio, sin topología).")
    lines.append(f"Red: `{management['bridge']}` (`{management['address_space']}`), la de gestión.")
    lines.append("")
    lines += ["### Nodes", "", "| role | type | stage | address | resources |",
              "| --- | --- | --- | --- | --- |"]
    for node in sorted(lab["nodes"], key=lambda n: n["role"]):
        resources = node.get("resources") or {}
        res = ", ".join(f"{k}={v}" for k, v in sorted(resources.items())) or "—"
        lines.append(
            f"| `{node['role']}` | {node['type']} | {node['stage']} | "
            f"management (derived) | {res} |"
        )
    areas = sorted({area for node in lab["nodes"] for area in (node.get("configure") or {})})
    if areas:
        lines += ["", "Configured areas: " + ", ".join(f"`{a}`" for a in areas) + "."]
    lines += ["", DOC_END]
    return "\n".join(lines) + "\n"


def _subred(address: str) -> str:
    """La red con una `x` en los octetos de host: `10.20.55.x/24`, como se lee un plano.

    Una red no es una dirección: escribir el `.0` hace creer que ese octeto es un
    equipo. La `x` dice lo que de verdad es, el hueco donde se numeran los equipos.
    """
    red = ipaddress.ip_network(address, strict=False)
    octetos = str(red.network_address).split(".")
    # Los octetos de host son los que quedan por debajo de la máscara: en /24 el
    # cuarto, en /16 el tercero y el cuarto. Los de red se quedan como están.
    for i in range(red.prefixlen // 8, 4):
        octetos[i] = "x"
    return ".".join(octetos) + f"/{red.prefixlen}"


def _profundidad(lab: dict) -> dict[str, int]:
    """Cuántos saltos separan a cada equipo de la raíz de la topología.

    Se mide sobre los `after` declarados: quien no espera a nadie es la raíz —lo más
    cerca de la salida— y quien espera cuelga debajo. Ordenar por esto pone arriba lo
    que da salida y abajo lo que la consume, que es el sentido N-S de la red; los
    equipos del mismo nivel quedan en la misma franja, que es el sentido E-O.
    """
    por_rol = {n["role"]: n for n in lab["nodes"]}
    memo: dict[str, int] = {}

    def prof(rol: str, vistos: frozenset) -> int:
        if rol in memo:
            return memo[rol]
        if rol in vistos:
            raise LabError(f"el ciclo de 'after' pasa por {rol!r}")
        padres = [p for p in (por_rol[rol].get("after") or []) if p in por_rol]
        memo[rol] = 1 + max((prof(p, vistos | {rol}) for p in padres), default=-1)
        return memo[rol]

    return {rol: prof(rol, frozenset()) for rol in por_rol}


def _principal(lab: dict) -> dict[str, str]:
    """En qué red se dibuja cada equipo: aquella donde tiene más patas.

    Un equipo multi-homed no puede estar dentro de dos cajas a la vez, así que se
    dibuja en la que más le ata; las demás patas se ven en las aristas y en la tabla.
    """
    principal: dict[str, str] = {}
    for node in lab["nodes"]:
        patas = list(node.get("networks") or [])
        if not patas:
            continue
        cuenta: dict[str, int] = {}
        for net in patas:
            cuenta[net] = cuenta.get(net, 0) + 1
        principal[node["role"]] = max(cuenta, key=lambda n: (cuenta[n], -patas.index(n)))
    return principal


def _pie_plano(topologia: bool) -> str:
    """El pie de figura: qué hay que saber para leer el plano sin adivinar.

    Sin clave de símbolos: lo que hay que saber para leerlo es qué es un área y qué
    dice cada línea, y eso va aquí, no en una leyenda que repita el dibujo.
    """
    if topologia:
        return ("*cada área es una red; su cabecera dice la subred y el rango que "
                "reparte. Cada equipo lleva escrito lo que no cambia —su dirección "
                "estática, o `dhcp`— y la forma de su símbolo dice su clase. La línea "
                "dice que están conectados y va sin flechas: el plano no inventa un "
                "sentido de tráfico.*")
    return ("*cada punta de cada cable dice el puerto que ocupa; la línea, el cable que "
            "los une tal y como se declara.*")


def render_docs(lab: dict, env: dict) -> str:
    """La región generada de la página del laboratorio, desde la declaración.

    No lleva vmid, MAC ni dirección de gestión: esos se derivan del hipervisor y
    un documento que los clavara mentiría en el siguiente despliegue.
    """
    lab = normalizar(lab)
    validate(lab, env)
    if lab.get("kind", "topology") == "control":
        return _render_control_docs(lab, env)
    lines = [DOC_BEGIN, "", f"## {lab['lab']}"]
    lines.append("Address spaces: " + ", ".join(f"`{s}`" for s in lab["address_spaces"]))
    if lab.get("networks"):
        # El plano se enseña apuntando a su fichero suelto, no escrito aquí dentro.
        # Estuvo dentro, como SVG en texto, con dos razones: compararlo en el diff y no
        # dejar imágenes al lado de la página. La primera sigue en pie —el `.svg` se
        # versiona y su diff enseña qué cambió en el dibujo—; la segunda resultó falsa
        # donde de verdad se lee: GitHub no pinta SVG en línea (lo sanea y lo borra), así
        # que la página se abría sin plano para todo el que la mirara en el repositorio.
        # Apuntar al `.svg` —que ya existe y lo escribe `docs.escribir_plano` desde el
        # mismo dibujo, en la misma pasada— se ve en GitHub, en el visor de VS Code y en
        # cualquier navegador, y no crea una segunda verdad: es el mismo dibujo.
        # Un solo plano. Hubo dos —topología y cableado— y el de cableado lo dibujaba
        # otro motor, plano y antiguo: enseñaba los mismos equipos, los mismos puertos
        # y las mismas direcciones, pero con otra colocación, y quien abría el
        # documento veía dos dibujos que no coincidían. El bueno es este, que ya dibuja
        # un símbolo por equipo y una línea por cable con el puerto de cada punta.
        lines += ["", "### Topología", "",
                  f"![Plano de {lab['lab']}]({lab['lab']}-topologia.svg)", "",
                  _pie_plano(True)]
    lines += ["", "### Networks", "", "| network | address |", "| --- | --- |"]
    for net in lab["networks"]:
        lines.append(f"| `{net['name']}` | `{net['address']}` |")
    lines += ["", "### Nodes", "", "| role | type | stage | interfaces | address | resources |",
              "| --- | --- | --- | --- | --- | --- |"]
    for node in sorted(lab["nodes"], key=lambda n: (n["stage"], n["role"])):
        resources = node.get("resources") or {}
        res = ", ".join(f"{k}={v}" for k, v in sorted(resources.items())) or "—"
        if TYPES[node["type"]]["network_device"]:
            address = "management (derived)"
        else:
            address = "from router (DHCP)" if node["address"] == "dhcp" else f"`{node['address']}`"
        if tiene_modelo(node):
            # Con un aparato de catálogo se enseña la boca y la red: es lo que se dicta
            # por teléfono al que va a cablear. Un equipo sin modelo se deja como estaba.
            patas_txt = ", ".join(f"`{etiqueta_de_pata(node, b)}`→`{red}`"
                                  for b, red in patas_declaradas(node))
        else:
            patas_txt = ", ".join(f"`{red}`" for _, red in patas_declaradas(node))
        lines.append(
            f"| `{node['role']}` | {node['type']}"
            f"{' · ' + node['model'] if tiene_modelo(node) else ''} | {node['stage']} | "
            f"{patas_txt} | {address} | {res} |"
        )
    lines += ["", "### Cables", "",
              "| bridge | a | z | network |", "| --- | --- | --- | --- |"]
    los_cables = cables(lab)
    for cable in los_cables["cables"]:
        # La punta y, entre paréntesis, la boca como la nombra el aparato: el puente dice
        # `rte1s1` y el aparato `sfp-sfpplus1`, y sin las dos el lector tiene que
        # traducir a mano cuál es cuál.
        lines.append(f"| `{cable['name']}` | `{cable['a']}` ({cable['a_boca']}) | "
                     f"`{cable['z']}` ({cable['z_boca']}) | `{cable['space']}` |")
    areas = sorted({area for node in lab["nodes"] for area in (node.get("configure") or {})})
    if areas:
        lines += ["", "Configured areas: " + ", ".join(f"`{a}`" for a in areas) + "."]
    lines += ["", DOC_END]
    return "\n".join(lines) + "\n"
