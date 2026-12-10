# PROPÓSITO:   la convergencia es también una función: (lo declarado, lo que hay) ->
#              las llamadas que faltan. Aquí viven cuatro derivaciones puras que usan
#              tasks/ros.yml, tasks/interior_ssh.yml, tasks/bootstrap.yml y tasks/pve.yml:
#              leer el interior, comparar y decir qué escribir. Nada de esto habla con
#              la red: se prueba con casos inventados como la identidad.
# INVARIANTES: dentro de un área declarada, lo que sobra se quita; fuera, no se entra.
#              El nombre de cada objeto que el motor crea en el interior lleva prefijo
#              `netlabs-`: es la marca que separa lo suyo de lo que ya estaba.
#              Ninguna llamada depende de la posición en una lista: las interfaces se
#              citan por el nombre que el motor les dio (etherN), no por índice leído.
#              La pata de gestión conserva el nombre de su panel y se marca en el
#              `comment`, no en el nombre (ADR 0049).
# LÍMITES:     no sabe si el interior responde; si no responde, el plan no se ejecuta.
# VER:         docs/diseno.md §2.12-§2.13, §4.4, §6; deployment_engine/tests/test_converge.py

from __future__ import annotations

import base64
import copy
import hashlib
import ipaddress
import json
import os
import pathlib
import re
import unicodedata
import shlex
from urllib.parse import urlsplit

from identity import (ACCIONES_DE_FILTRO, CADENAS_DE_FILTRO, ESTADOS_DE_CONEXION,
                      LabError, MARCA_SECRETO, PROTOCOLOS_DE_FILTRO,
                      REGISTRO_PUERTO_POR_DEFECTO, ROS_SECRET,
                      SNMP_V3_AUTENTICACION, SNMP_V3_CIFRADO, TIPOS_DE_RED, TYPES,
                      estado_de_bocas, lab_from_comment, normalizar)

import mapa
import modelos
import plano

# Las áreas de RouterOS que el motor sabe leer por REST. Son las mismas que valida
# identity.AREAS["routeros"]: una lectura de más es una dependencia de más.
# Cada lectura lleva su clave pegada: lo leído se ordena por lo que cada lectura ES, no
# por el orden en que salió. Con una lista de rutas y otra de nombres —paralelas— basta
# con que una se descuadre para que el diccionario entero se descoloque: el motor ve
# entonces un equipo vacío y le propone escribir lo que ya tiene.
ROS_READS = (
    {"clave": "identity", "ruta": "/rest/system/identity"},
    # Las interfaces por su nombre actual y su `default-name`: es lo que permite
    # renombrar una boca a su nombre real sin perder de vista de qué tarjeta es —el
    # `default-name` de fábrica sobrevive a la renombrada— y encontrar la pata de
    # gestión por esa misma marca —la última de cobre del panel— para devolverla a su
    # nombre si un `apply` viejo la renombró (ADR 0049). No es un área
    # que un laboratorio declare: `identity.AREAS["routeros"]` no la admite.
    {"clave": "interfaces", "ruta": "/rest/interface"},
    {"clave": "addresses", "ruta": "/rest/ip/address"},
    {"clave": "routes", "ruta": "/rest/ip/route"},
    {"clave": "pools", "ruta": "/rest/ip/pool"},
    {"clave": "dhcp_servers", "ruta": "/rest/ip/dhcp-server"},
    {"clave": "dhcp_networks", "ruta": "/rest/ip/dhcp-server/network"},
    {"clave": "services", "ruta": "/rest/ip/service"},
    {"clave": "users", "ruta": "/rest/user"},
    {"clave": "snmp", "ruta": "/rest/snmp"},
    {"clave": "snmp_community", "ruta": "/rest/snmp/community"},
    {"clave": "bridges", "ruta": "/rest/interface/bridge"},
    {"clave": "bridge_ports", "ruta": "/rest/interface/bridge/port"},
    # Las concesiones fijas de los nodos finales: una reserva no se puede leer del
    # invitado, vive en el servidor DHCP del router.
    {"clave": "dhcp_leases", "ruta": "/rest/ip/dhcp-server/lease"},
    # La salida a la red pública: la traducción que la hace posible y el resolutor con
    # el que los puestos resuelven de verdad.
    {"clave": "nat", "ruta": "/rest/ip/firewall/nat"},
    # El filtro del equipo: `input` (lo que va a él) y `forward` (lo que lo atraviesa).
    # Se lee entero porque para ordenar las reglas propias hace falta saber dónde
    # empiezan las de otro: nuestras van delante y no se mezclan con las de nadie.
    {"clave": "firewall_filter", "ruta": "/rest/ip/firewall/filter"},
    {"clave": "dns", "ruta": "/rest/ip/dns"},
    # El registro del equipo: las acciones (a dónde) y las reglas (qué temas van a cada
    # acción). Se leen juntas porque una regla sin su acción no dice nada, y para saber
    # qué es del motor —la acción con su prefijo y las reglas que la citan— hay que ver
    # las dos.
    {"clave": "logging", "ruta": "/rest/system/logging"},
    {"clave": "logging_actions", "ruta": "/rest/system/logging/action"},
)

PREFIX = "netlabs-"

# Lo que cabe en el `log-prefix` de una regla de RouterOS. Medido en un RB5009: pedir 32
# caracteres guarda 31 y no dice nada; pedir 64 guarda 31 igual.
LIMITE_PREFIJO = 31

# La acción de registro con la que un equipo manda sus registros al servicio de gestión.
# Lleva el prefijo del motor porque es la marca que separa lo suyo de lo que ya estaba:
# las reglas que la citan se reconocen por ella, no por su posición (ADR 0061). Va sin
# guion porque RouterOS no lo admite en el nombre de una acción —medido: «action name
# can contain only letters and numbers»—, y el prefijo sigue leyéndose igual.
LOGGING_ACCION = "netlabsSyslog"

# Los temas que el motor manda al sitio. Fijos, y no los elige el laboratorio: lo que
# puede hacer daño (`critical`, `error`, `warning`) y lo que el cortafuegos decide
# (`firewall`). `info` se queda fuera a propósito, y se midió el porqué: es el tema de
# cada sesión del API —«logged in via api», «log rule added by api:admin»—, así que una
# regla de `info` inunda la vista con una línea por lectura del motor. La línea de un
# rechazo del cortafuegos lleva `firewall,info`, y la regla de `firewall` la recoge sin
# arrastrar el resto. Una regla por tema: RouterOS manda un mensaje a la regla cuyos
# temas están *todos* presentes —medido: una regla con cinco temas no recibió una línea
# que sólo tenía dos, y una por tema sí—, y un mensaje que casa con dos reglas que citan
# la misma acción se manda una sola vez.
LOGGING_TEMAS = ("critical", "error", "warning", "firewall")

# Las condiciones de una regla de traducción: lo que RouterOS compara para decidir si
# la regla toca un paquete. El motor sólo escribe `out-interface`, así que cualquier
# otra puesta en la regla la hace traducir menos de lo declarado.
CONDICIONES_NAT = (
    "src-address", "dst-address", "src-address-list", "dst-address-list",
    "src-port", "dst-port", "protocol", "in-interface", "in-interface-list",
    "out-interface-list", "src-mac-address", "connection-mark", "packet-mark",
    "routing-mark", "tcp-flags", "icmp-options", "connection-state", "dscp",
    "content", "layer7-protocol", "tls-host",
)

# Las comunidades que RouterOS trae puestas de fábrica. Cualquier cliente que no se
# configure manda una de estas; si el equipo las apaga, el cliente deja de ver nada.
COMUNIDADES_DE_FABRICA = ("public", "default")

# El nombre de la interfaz es el que el motor le puso al crear el invitado: la pata
# i es ether<i>, y la de gestión es la última. No es un número de un laboratorio: es
# cómo se llama lo que el propio motor creó.
def interface_of(node: dict, network: str) -> str | None:
    """El NOMBRE con el que el router conoce la pata que lleva una red de laboratorio.

    Es el nombre REAL de la boca cuando el aparato es de catálogo (`sfp-sfpplus1`) y
    `ether{N}` cuando el nodo no declara modelo: es el nombre al que el motor renombra
    la tarjeta (ver `_renombrado_de_bocas`), así que las direcciones y los puentes se
    escriben en la boca correcta y no en la `ether{N}` de fábrica. Se recorre
    `interfaces`, que trae el nombre de cada boca: contar por `networks` daría ether0
    y, con un aparato de catálogo, devolvería el nombre equivocado.
    """
    for iface in node["interfaces"]:
        if iface.get("network") == network:
            return iface.get("name") or f"ether{iface['index'] + 1}"
    return None


def _pata_de_gestion(node: dict) -> dict | None:
    """La interfaz que hace de pata de gestión, o `None` si el nodo no la declara.

    La marca `management` la pone quien construye el nodo desde el laboratorio. Un nodo
    montado a mano puede no traerla: entonces la de gestión es la ÚLTIMA de las que no
    llevan red de laboratorio y no son una boca libre declarada —una boca sin cable
    también tiene `network` a None, pero no es la pata de gestión—.
    """
    gestión = next((i for i in node["interfaces"] if i.get("management")), None)
    if gestión is None:
        libres = [i for i in node["interfaces"]
                  if i.get("network") is None and not i.get("dummy")]
        gestión = libres[-1] if libres else None
    return gestión


def management_interface(node: dict) -> str:
    """La pata de gestión es la que no tiene red de laboratorio, y la ÚLTIMA.

    Se reconoce por su marca (`management`), no por tener `network` a None: desde que un
    aparato de catálogo puede declarar bocas libres, una boca sin cable también tiene
    `network` a None y quedarse con la primera devolvería una boca de laboratorio. Si el
    nodo se construyó a mano sin la marca, la de gestión es la última, como siempre.
    """
    gestión = _pata_de_gestion(node)
    if gestión is None:
        raise LabError(f"el nodo {node['role']!r} no tiene pata de gestión declarada")
    return gestión.get("name") or f"ether{gestión['index'] + 1}"


def management_interface_name(node: dict) -> str | None:
    """El nombre de fábrica de la pata de gestión (`ether{N}`), o `None` si no la declara.

    `management_interface` es la versión estricta —la que para el arranque si falta—;
    ésta es la que usa el diff, que no puede parar por un nodo parcial: un equipo sin
    pata de gestión declarada no tiene nada que renombrar, y una comprobación estricta
    ahí solo convertiría un laboratorio a medio declarar en un error de renombrada.

    Se reconoce la pata por la MISMA marca que `management_interface` (y por la misma
    última sin red si la marca falta): con un aparato de catálogo, la primera boca sin
    `network` es una boca libre, y tratarla como la de gestión se llevaría la marca a un
    puerto caído.
    """
    gestión = _pata_de_gestion(node)
    if gestión is None:
        return None
    return gestión.get("default_name") or f"ether{gestión['index'] + 1}"


def _tarjetas_en_orden_de_creacion(interfaces: list | None) -> list:
    """Las tarjetas del aparato en el orden en que el invitado las creó.

    Es el único orden que sirve para numerar: RouterOS numera las bocas al crearlas y ese
    número es el `ifIndex` con el que las cuenta la vista. `/rest/interface` NO devuelve
    ese orden —lista por nombre, con `mgmt` y `sfp-sfpplus*` detrás de `ether8`—, así que
    comparar la lista tal cual contra el modelo acusaba a aparatos sanos de tener las
    bocas corridas (medido en un router del hipervisor: la lista decía `ether1..ether8,
    mgmt, sfp-sfpplus1` y el orden de creación era `ether1..ether8, ether9, ether10`, en
    su sitio).
    """
    tarjetas = [i for i in interfaces or [] if str(i.get("type")) == "ether"]

    def puesto(tarjeta: dict) -> int:
        ident = str(tarjeta.get(".id") or "")
        try:
            return int(ident.lstrip("*"), 16)
        except ValueError:
            return 1 << 30

    return sorted(tarjetas, key=puesto)


def bocas_descolocadas(node: dict, interfaces: list | None) -> dict:
    """Qué bocas del aparato no están donde su modelo dice: las que faltan y las corridas.

    RouterOS numera sus interfaces por el orden en que las crea, y el `ifIndex` con el que
    las ve el servicio de gestión es ese número. Cuando el invitado no enumera todas sus
    tarjetas al arrancar, la que llega tarde entra AL FINAL: las bocas quedan corridas,
    con su nombre bueno y su número cambiado. Y una que no llega deja el aparato con una
    boca de menos.

    Se devuelven las dos cosas por separado porque no pesan igual:
    - `faltan`: bocas del modelo que el aparato no tiene. Si es una boca cableada, el
      laboratorio no es el que declara y el `apply` se para.
    - `corridas`: están todas, pero el orden no es el de fábrica. El nombre de cada cable
      sigue siendo el suyo; lo que no cuadra es el número que enseña la vista.

    Se compara por el nombre de FÁBRICA (`default-name`) y no por el puesto: esta
    comprobación corre ANTES de renombrar, así que en un aparato recién nacido los SFP aún
    se llaman `ether25`/`ether26` y sus bocas finales no existen todavía. Y el nombre de
    fábrica es justo el que numera: RouterOS lo asigna por orden de creación.
    """
    # Se compara por el SITIO de cada tarjeta en el panel, gestión incluida: desde que la
    # gestión es una boca del aparato (ADR 0042), saltársela dejaría sin comprobar la
    # última boca del panel —y las de después, porque el sitio dejaría de cuadrar—.
    modelo = [(int(i["index"]) + 1, str(i["name"]))
              for i in node.get("interfaces") or [] if i.get("name")]
    if not modelo:
        return {"faltan": [], "corridas": []}
    tarjetas = _tarjetas_en_orden_de_creacion(interfaces)
    if not tarjetas:
        return {"faltan": [], "corridas": []}
    fabricas = [str(i.get("default-name") or i.get("name") or "") for i in tarjetas]
    # Una boca falta cuando no hay ninguna tarjeta con el nombre de fábrica que le toca. Se
    # busca por ese nombre y no por la longitud de la lista: una boca que falta en MEDIO
    # —y no al final— deja la lista con el mismo tamaño y antes se colaba (medido por
    # revisión: tres tarjetas con `ether2` ausente daban «no falta ninguna»).
    faltan = [nombre for sitio, nombre in modelo if f"ether{sitio}" not in fabricas]
    corridas = [
        f"la boca {sitio} la numera {fabricas[sitio - 1]} y su aparato la llama {nombre}"
        for sitio, nombre in modelo
        if sitio <= len(tarjetas) and f"ether{sitio}" in fabricas
        and fabricas[sitio - 1] != f"ether{sitio}"
    ]
    return {"faltan": faltan, "corridas": corridas}


def remedio_de_bocas(bocas: dict, recien_nacido: bool, intentos: int = 0,
                     tope: int = 3) -> dict:
    """Qué hacer con un aparato cuyas bocas no están en su sitio.

    Tres desenlaces, y el orden importa:

    - `nada`: no hay nada que enderezar (ni bocas corridas ni bocas que falten).
    - `parar_existente`: el aparato ya existía. Rehacerlo perdería su cuerpo y todo lo que
      tenga dentro de las áreas que este laboratorio NO declara —que el diseño manda
      respetar (docs/diseno.md §4.4)—, así que no se destruye: se para y se dice.
    - `rehacer`: nació en esta misma pasada y aún quedan intentos. Es lo único medido que
      devuelve la numeración a su sitio (ADR 0041); se rehace el cuerpo, no la configuración,
      porque todavía no se le ha escrito ninguna.
    - `parar_agotado`: nació en esta pasada pero el tope de recreaciones se agotó. Se para
      en vez de dar por bueno un aparato que la vista numera distinto de como lo declara el
      laboratorio.

    Devuelve la acción y el detalle de las bocas para que el mensaje nombre lo que falla y no
    sólo el número de intentos.
    """
    corridas = list((bocas or {}).get("corridas") or [])
    faltan = list((bocas or {}).get("faltan") or [])
    if not corridas and not faltan:
        return {"accion": "nada", "motivo": ""}
    detalle = "; ".join(corridas + faltan)
    if not recien_nacido:
        return {"accion": "parar_existente", "motivo": detalle}
    if int(intentos) >= int(tope):
        return {"accion": "parar_agotado", "motivo": detalle}
    return {"accion": "rehacer", "motivo": detalle}


def _renombrado_de_bocas(node: dict, interfaces: list | None) -> list[dict]:
    """Las llamadas que ponen a cada boca el nombre que su aparato le da de verdad.

    RouterOS auto-nombra las interfaces por orden de creación (`ether1..etherN`), así que
    un cable al puerto que un aparato llama `sfp-sfpplus1` caería en una boca llamada
    `ether{N}` y el nombre del plano no sería el del router. Aquí se mapea cada tarjeta a
    su boca por el `default-name` de fábrica —la marca que SOBREVIVE a la renombrada, igual
    que en el renombrado de la gestión (ADR 0032)— y se renombra a lo que el aparato dice.

    Es idempotente: tras la renombrada, `default-name` sigue siendo `ether{N}` y `name` ya
    es el bueno, así que la segunda pasada no escribe nada. Una tarjeta sin `default-name`
    que demuestre de qué tarjeta es no se toca: no se adivina. Y el nombre de fábrica es
    también un destino —una boca que se renombró antes a `ether2` vuelve a `ether1` cuando
    ésa es la boca que el laboratorio declara—, así que lo que decide es el nombre que la
    tarjeta tiene HOY, no si el deseado es el de fábrica.

    La pata de gestión entra en la MISMA pasada que las bocas (ADR 0049): su nombre de
    panel puede ser el que una boca quiere para sí —con `bocas: cableadas` nace con un
    `ether{N}` que otra tarjeta reclama—, y el orden que evita los choques es uno solo
    para todas. Ordenarlas por separado dejaba a la gestión tomando un nombre que otra
    tarjeta aún tenía puesto.
    """
    pendientes: list[tuple[str, dict]] = []
    gestion = _pata_de_gestion(node)
    for iface in node.get("interfaces") or []:
        fabrica = iface.get("default_name")
        deseado = iface.get("name")
        if iface is gestion:
            # Un nodo montado a mano puede no traerlos: la marca `management` basta para
            # saber que es la pata de gestión, y su nombre de panel es el que debe tener.
            fabrica = fabrica or management_interface_name(node)
            deseado = deseado or fabrica
        if not fabrica or not deseado:
            continue
        actual = next((i for i in interfaces or [] if i.get("default-name") == fabrica), None)
        if actual is None or actual.get("name") == deseado:
            continue
        pendientes.append((deseado, actual))

    def _orden(pendiente: tuple[str, dict]) -> tuple[int, int]:
        """De mayor a menor entre las de cobre, y las demás familias después.

        `bocas: cableadas` crea una cadena de nombres que se pisan: la tarjeta de
        fábrica `ether1` quiere llamarse `ether2` mientras otra aún se llama `ether2`.
        Una cadena sólo se recorre empezando por el final, así que las `ether{N}` se
        aplican de mayor a menor. Las demás familias (`sfp-sfpplus1`) no comparten
        nombre con una de fábrica y no necesitan orden.
        """
        coincidencia = re.fullmatch(r"ether(\d+)", pendiente[0])
        return (0, -int(coincidencia.group(1))) if coincidencia else (1, 0)

    # El orden lo decide de quién es el nombre: una renombrada espera a la que libera el
    # suyo. La cadena puede subir (`ether1→ether2, ether2→ether3`) o bajar al volver a
    # los nombres de fábrica (`ether2→ether1, ether3→ether2`); en los dos sentidos se
    # aplica primero la que no le quita el nombre a ninguna otra que también se mueva.
    orden: list[tuple[str, dict]] = []
    quedan = list(pendientes)
    while quedan:
        for indice, (deseado, actual) in enumerate(quedan):
            if not any(a is not actual and a.get("name") == deseado for _, a in quedan):
                orden.append(quedan.pop(indice))
                break
        else:
            # Dos tarjetas intercambiadas a mano: una cadena cerrada no se puede recorrer
            # sin un nombre temporal, y el motor no inventa nombres que el plano no dice.
            # Se aplica el orden de siempre y lo que RouterOS rechace lo dirá él.
            orden.extend(sorted(quedan, key=_orden))
            break

    ops: list[dict] = []
    for deseado, actual in orden:
        ops.append({"method": "PATCH", "path": f"/rest/interface/{actual['.id']}",
                    "body": {"name": deseado},
                    "effect": f"la boca {actual.get('name')} pasa a llamarse {deseado}"})
    return ops


def _nombres_tras_renombrar(node: dict, interfaces: list | None) -> dict[str, str]:
    """El nombre que tendrá cada interfaz cuando haya corrido la renombrada de este plan.

    La lectura del equipo es ANTERIOR a las llamadas que este mismo plan va a hacer, y un
    puerto de puente de RouterOS cita su interfaz por NOMBRE. Comparar el puente contra
    el nombre viejo programa un puerto que ya existe —renombrar no crea otro— y después
    borra por `.id` el que estaba bien, cortando la conexión. La renombrada no toca el
    `.id` de la tarjeta, así que aquí se adelanta el nombre que tendrá.

    Se adelanta también la boca que vuelve a su nombre de fábrica: la lectura puede decir
    `ether2` para una tarjeta que este plan deja en `ether1`, y comparar con el nombre
    viejo programaba una dirección sobre una boca que ya no existe.

    La pata de gestión no entra aquí: la resuelve `_cambios_de_nombre`, que la devuelve a
    su nombre de panel si un `apply` viejo la renombró. Tratarla como una boca más la
    dejaría a merced del mismo cruce de nombres que las de laboratorio —con `bocas:
    cableadas`, una boca puede querer para sí el nombre que la de gestión tenía—, y su
    dirección de gestión pasaría por una sobrante de esa pata: el plan programaría
    borrarla y el siguiente apply cortaría el acceso al router.
    """
    cambios: dict[str, str] = {}
    for iface in node.get("interfaces") or []:
        if iface.get("management"):
            continue
        fabrica = iface.get("default_name")
        deseado = iface.get("name")
        if not fabrica or not deseado:
            continue
        actual = next((i for i in interfaces or [] if i.get("default-name") == fabrica), None)
        if actual and actual.get("name") and actual["name"] != deseado:
            cambios[actual["name"]] = deseado
    return cambios


def _cambios_de_nombre(node: dict, interfaces: list | None) -> dict[str, str]:
    """El nombre que tendrá CADA interfaz cuando corra la renombrada de este plan.

    Son dos renombradas y las dos van en este mismo plan: las bocas a su nombre de
    aparato y la pata de gestión **de vuelta** a su nombre de panel si un `apply` viejo
    la había renombrado (ADR 0049). Se adelantan juntas porque lo que se lee del equipo
    es anterior a las dos, y cualquier comparación que se haga con el nombre viejo
    programa una escritura sobre algo que ya estará hecho.
    """
    cambios = _nombres_tras_renombrar(node, interfaces)
    pata = _pata_de_gestion(node)
    if pata is None:
        return cambios
    fabrica = pata.get("default_name") or f"ether{pata['index'] + 1}"
    deseado = pata.get("name") or fabrica
    actual = next((i for i in interfaces or [] if i.get("default-name") == fabrica), None)
    if actual and actual.get("name") and actual["name"] != deseado:
        cambios.setdefault(actual["name"], deseado)
    return cambios


# Dónde cita una lectura el nombre de una interfaz. Es la lista de lo que la renombrada
# deja obsoleto: todo lo demás de la lectura (`pools`, `dhcp_networks`, `users`, `snmp`,
# `dns`) no nombra una tarjeta y no cambia.
_CITAS_DE_INTERFAZ = (("addresses", "interface"),
                      ("bridge_ports", "interface"),
                      ("dhcp_servers", "interface"),
                      ("nat", "in-interface"),
                      ("nat", "out-interface"),
                      # El filtro cita la boca por su nombre en las dos direcciones; si
                      # el mismo plan la renombra, comparar con el nombre viejo rehace
                      # un tramo que RouterOS ya habrá dejado correcto.
                      ("firewall_filter", "in-interface"),
                      ("firewall_filter", "out-interface"))


def _lectura_tras_renombrar(node: dict, current: dict) -> dict:
    """La lectura del equipo con los nombres que tendrán las interfaces al ejecutarse.

    La lectura es anterior a la renombrada del mismo plan, y el `.id` de una tarjeta no
    cambia al renombrarla: adelantar aquí el nombre que tendrá es lo que permite comparar
    cada área contra lo que de verdad va a haber. Sin esto, una dirección que ya vive en
    la tarjeta renombrada se programa otra vez —RouterOS rechaza el alta repetida y el
    despliegue se para— y un puerto de puente o una regla de traducción se dan de alta
    con el nombre nuevo antes de borrar el viejo, que era el bueno.

    Devuelve una copia: `current` sigue siendo la lectura cruda, que es la que hace falta
    para saber de qué tarjeta es cada `.id` (`default-name`).
    """
    cambios = _cambios_de_nombre(node, current.get("interfaces") or [])
    if not cambios:
        return current

    def nuevo(nombre):
        return cambios.get(nombre, nombre)

    lectura = copy.deepcopy(current)
    for iface in lectura.get("interfaces") or []:
        iface["name"] = nuevo(iface.get("name"))
    for clave, campo in _CITAS_DE_INTERFAZ:
        for objeto in lectura.get(clave) or []:
            if campo in objeto:
                objeto[campo] = nuevo(objeto.get(campo))
    # El salto de una ruta puede llevar la pata pegada (`10.99.0.2%ether1`): es una cita
    # más, y dejarla con el nombre viejo haría comparar una ruta distinta de la misma.
    for ruta in lectura.get("routes") or []:
        salto = str(ruta.get("gateway") or "")
        if "%" in salto:
            direccion, pata = salto.split("%", 1)
            ruta["gateway"] = f"{direccion}%{nuevo(pata)}"
    return lectura


# La marca con la que la pata de gestión se explica sola: la que no tiene red de
# laboratorio, la que lleva la dirección de gestión y por la que entra el motor. Va en el
# `comment` de la interfaz —lo mismo que escribe un administrador en un armario— y NO en
# su nombre, que es el del panel (`ether8`): un nombre, no dos (ADR 0049).
#
# Sin tilde a propósito: el comentario viaja por SNMP como cadena de octetos, sin juego de
# caracteres, y quien la lee la decodifica como puede. NetXMS enseñaba `gestiÃ³n` —UTF-8
# leído como latin-1— en la columna Alias, que es justo donde se mira. En ASCII llega
# igual a todas partes y no hay nada que adivinar.
MARCA_DE_GESTION = "gestion"


def _marcas_de_boca_ops(node: dict, interfaces: list | None) -> list[dict]:
    """La llamada que deja cada boca del aparato presentándose por su designador.

    El `comment` de una interfaz es lo que un administrador escribe en el armario y lo
    que la vista enseña en la columna **Alias**: por eso es el sitio donde va el nombre
    corto con el que se lee la boca en todo lo demás —`e3`, `s1`—, que es el mismo que
    llevan su cable y su puente. Sin él la vista sólo podía numerar por `ifIndex`, y
    `ether1` salía como 2 (el 1 es `lo`): un número que no es el del panel.

    La pata de gestión lleva, además, su marca (`e8 gestion`): es la que dice que esa
    boca no tiene red de laboratorio y por la que entra el motor (ADR 0049). Sin tilde a
    propósito: el comentario viaja por SNMP como cadena de octetos, sin juego de
    caracteres, y `gestión` llegaba a la vista como `gestiÃ³n`.

    Se reconoce cada tarjeta por `default-name`, la marca de fábrica que sobrevive a una
    renombrada: es lo que hace que la segunda pasada no escriba nada. Una lectura que no
    exponga ese campo no se adivina —sin `default-name` no hay llamada— y una boca que no
    pertenece a una familia del panel no lleva alias: no se inventa un designador.
    """
    gestion = _pata_de_gestion(node)
    ops: list[dict] = []
    for iface in node.get("interfaces") or []:
        fabrica = iface.get("default_name")
        if iface is gestion:
            # Un nodo montado a mano puede no traerlos: la marca `management` basta para
            # saber cuál es y cuál es su nombre de panel.
            fabrica = fabrica or management_interface_name(node)
        if not fabrica:
            continue
        deseado = iface.get("name") or fabrica
        try:
            designador = modelos.designador_de_boca(deseado)
        except ValueError:
            # Una tarjeta que no es de una familia del panel no lleva alias inventado; la
            # pata de gestión, en cambio, se marca igual: es la puerta por la que se entra.
            designador = ""
            if iface is not gestion:
                continue
        # La pata de gestión dice las dos cosas en el mismo campo: qué boca es y que no
        # es del laboratorio. Las demás, sólo su designador.
        marca = (f"{designador} {MARCA_DE_GESTION}".strip() if iface is gestion
                 else designador)
        actual = next((i for i in interfaces or [] if i.get("default-name") == fabrica), None)
        if actual is None or str(actual.get("comment") or "") == marca:
            continue
        ops.append({"method": "PATCH", "path": f"/rest/interface/{actual['.id']}",
                    "body": {"comment": marca},
                    "effect": f"la boca {deseado} se presenta como {marca!r}"})
    return ops


# ---------------------------------------------------------------------------
# Arranque del router: el único script que se escribe por el agente
# ---------------------------------------------------------------------------

def bootstrap_script(node: dict, env: dict, routeros_clave: str) -> str:
    """El script que deja al router con dirección de gestión. Una sola vez, al nacer.

    Quita el cliente de direcciones que el CHR trae de fábrica en su primera pata
    —si no, más tarde pediría una concesión en una red donde él es el servidor— y
    pone la dirección derivada en la pata de gestión, que es la ÚLTIMA: las de
    laboratorio se configuran después por REST, que es el camino normal.

    El mismo script vuelve a ejecutarse sobre un router que perdió su dirección
    (`apply.yml` lo rehace cuando el agente no la ve), así que localiza la pata de
    gestión por su `default-name` —la marca de fábrica que sobrevive a una renombrada
    vieja— y no por `ether{N}`, que puede haber dejado de ser su nombre. Y
    espera a que esa boca exista: un invitado de 26 tarjetas tarda en enumerarlas, y
    escribir la dirección «en ninguna parte» deja al equipo sin red en silencio.
    """
    if not TYPES[node["type"]]["network_device"]:
        raise LabError(f"el nodo {node['role']!r} no es un equipo de red y no se arranca por el agente")
    username = _declared_user(node) or "admin"
    space = ipaddress.ip_network(env["management"]["address_space"], strict=False)
    mgmt = node["mgmt_address"]
    return "\n".join([
        "/delay 2s",
        f'/ip service set www address={space}',
        "/ip service enable www",
        "/ip dhcp-client remove [find where interface=ether1]",
        f'/ip address remove [find where address="{mgmt}/16"]',
        # La pata de gestión puede llevar su nombre de panel o uno viejo (`mgmt`, de un
        # apply anterior): se resuelve por su `default-name`, que el equipo mantiene tras
        # cualquier renombrada, y no por `ether{N}`, que puede no ser su nombre. Sin esto,
        # un router que perdió su dirección no la recuperaría
        # —el arranque escribiría en una `ether{N}` que no existe y el equipo se quedaría
        # sin red—; con esto, la encuentra con el nombre que tenga.
        # El invitado de un aparato grande tarda en enumerar sus tarjetas: la boca de
        # gestión puede no existir todavía cuando el agente ejecuta esto la primera vez.
        # Se espera a que aparezca en vez de escribir en ninguna parte: una vez se ejecutó
        # en vacío, terminó «bootstrap done» y el equipo se quedó sin red —lo peor que
        # puede pasar aquí—.
        ':local pata ""',
        ':local vueltas 0',
        ':while ([:len $pata] = 0 and $vueltas < 30) do={ '
        ':set pata [/interface get [find where default-name="%s"] name]; '
        ':if ([:len $pata] = 0) do={ :delay 2s; :set vueltas ($vueltas + 1) } }'
        % (management_interface_name(node) or management_interface(node)),
        '/ip address add address=%s/16 interface=$pata' % mgmt,
        ':if ([:len [/user find where name="%s"]] = 0) do={/user add name="%s" group=full}'
        % (username, username),
        # El agente ejecuta con una política sin `sensitive`: `/user set` falla con
        # "not enough permissions (9)" (medido). Se intenta sin abortar el script —
        # la dirección es lo que no puede perderse — y la clave la pone la puerta
        # REST, que sí corre con la política completa del admin.
        ':do {/user set [find where name="%s"] password="%s"} on-error={:put "clave pendiente: la pone REST"}'
        % (username, _quote(routeros_clave)),
        ':put "netlabs bootstrap done"',
        "",
    ])


def _declared_user(node: dict) -> str | None:
    for user in (node.get("configure") or {}).get("users") or []:
        return user["name"]
    return None


def _quote(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace('"', '\\"')


# ---------------------------------------------------------------------------
# RouterOS: comparar lo declarado con lo leído y decir qué falta
# ---------------------------------------------------------------------------

def ros_ops(node: dict, current: dict, routeros_clave: str,
            secrets: dict | None = None, mgmt_cidr: str | None = None,
            observabilidad: dict | None = None, dns: dict | None = None,
            registro: dict | None = None) -> list[dict]:
    """Las llamadas REST que llevan el router de lo que hay a lo declarado.

    `current` es lo que devolvieron las lecturas de ROS_READS. Cada llamada lleva
    `effect`, la frase que el humano lee en el plan: si un cambio no se puede
    explicar en una frase, no se hace.

    SNMP es un área declarada (`snmp: {enabled}`); sin ella el motor no toca el
    servicio. Con qué se mira —SNMP v3, o la comunidad v2c en claro— lo declara el
    entorno (`observabilidad.snmp`, ADR 0019), no el laboratorio: sólo lectura y
    restringido a la red de gestión en ambos casos.

    DNS es igual (ADR 0024): el laboratorio declara `dns: {enabled}` y nada más, y el
    resolutor aguas arriba sale del entorno (`dns.servers`), que es quien conoce una
    dirección alcanzable desde la salida de cada sede.

    El registro también (ADR 0061): el laboratorio declara `logging: {enabled}` y nada
    más. A dónde van los registros —la dirección de gestión del invitado del servicio— y
    por qué puerto lo dice el sitio, y `registro` llega ya resuelto desde el plan.
    """
    ops: list[dict] = []
    configure = node.get("configure") or {}

    # El nombre del equipo lo pone el motor desde el rol declarado: no es un área que
    # el laboratorio repita, porque una segunda verdad acaba contradiciendo a la
    # primera. El equipo se llama igual en su identidad, en su hostname y en sus cables.
    # Va antes del corte de abajo: un equipo sin áreas declaradas —un switch con
    # `configure: {}`— sigue teniendo nombre, y reconciliarlo no depende de que declare
    # nada. Lo que sí queda condicionado a su área es cada configuración de más abajo.
    actual = (current.get("identity") or {}).get("name")
    if actual != node["name"]:
        ops.append({"method": "POST", "path": "/rest/system/identity/set",
                    "body": {"name": node["name"]},
                    "effect": f"identidad del router -> {node['name']}"})

    # Cada boca se presenta en la vista por su designador del panel (`e3`, `s1`) y la
    # pata de gestión, además, por su marca (`e8 gestion`, ADR 0049). Va aquí, junto a la
    # identidad y ANTES del corte de las áreas declaradas, por el mismo motivo: un switch
    # con `configure: {}` también tiene bocas y también las marca. No toca ninguna
    # llamada más —el alias no mueve una dirección ni un puente—, así que el orden no
    # depende de las áreas.
    #
    # Se busca cada tarjeta por su `default-name`, no por su nombre de hoy, así que el
    # alias puede escribirse antes o después de la renombrada de las bocas: el resultado
    # es el mismo y no depende de en qué orden hayan corrido los `apply` anteriores.
    ops += _marcas_de_boca_ops(node, current.get("interfaces") or [])

    # Cada boca con el nombre que su aparato le da de verdad. Va aquí, junto a la
    # identidad y ANTES del corte de las áreas: un switch con `configure: {}` también
    # tiene bocas que renombrar. No toca ninguna llamada más —las direcciones y los
    # puentes se escriben por `interface_of`, que ya devuelve este nombre—; lo único que
    # hace falta es que vaya antes de escribir esas direcciones, y va.
    ops += _renombrado_de_bocas(node, current.get("interfaces") or [])

    # A partir de aquí se compara lo declarado contra una lectura que YA lleva los
    # nombres que tendrán las interfaces: la lectura es anterior a las renombradas de
    # este mismo plan (bocas y gestión), y comparar con el nombre viejo programa de más
    # sobre algo que estará hecho —una dirección que se da de alta dos veces, un puerto
    # de puente sano que se borra, una traducción duplicada—. La lectura cruda se queda
    # para las renombradas, que localizan cada tarjeta por su `default-name`.
    lectura = _lectura_tras_renombrar(node, current)

    # Las bocas que no llevan cable, apagadas —y encendidas las que sí—. Va tras la
    # renombrada porque se escribe por el nombre real de la boca, y antes de las áreas
    # porque un switch con `configure: {}` también tiene bocas que apagar. Nunca apaga la
    # pata de gestión: no es una boca del aparato y `estado_de_bocas` no la nombra.
    ops += _bocas_apagadas_ops(node, lectura.get("interfaces") or [])

    # Un switch no enruta: junta sus patas de laboratorio en un solo puente. Va DESPUÉS
    # de renombrar las bocas —el puente se arma con los nombres reales del aparato, que
    # no existen hasta que la renombrada ha corrido— y antes del corte de las áreas,
    # porque un switch suele no declarar ninguna.
    if node.get("type") == "switch":
        ops += _switch_ops(node, lectura)

    if not configure:
        return ops

    area_snmp = configure.get("snmp")
    if area_snmp is not None:
        # La identidad con la que se mira no se resuelve aquí: `_snmp_ops` la pide sólo si el
        # área enciende el servicio. Apagar SNMP no necesita credencial —una retirada o a medias
        # no puede impedir apagarlo—, y resolverla antes dejaría el servicio encendido por un
        # secreto que no hace falta para dejarlo como el laboratorio dice.
        ops += _snmp_ops(current.get("snmp") or {}, current.get("snmp_community") or [],
                         area_snmp, observabilidad, secrets, mgmt_cidr)

    if "services" in configure:
        servicios = {s.get("name"): s for s in current.get("services") or []}
        for nombre, activo in sorted(configure["services"].items()):
            servicio = servicios.get(nombre)
            if servicio is None:
                # Los servicios de RouterOS son fijos: no se crean, se encienden o se
                # apagan. Un nombre que no existe es una errata en el laboratorio, y se
                # dice en vez de inventar un servicio que el router no tiene.
                raise LabError(
                    f"el servicio {nombre!r} no existe en el router: los servicios son "
                    f"fijos. Los que hay: {', '.join(sorted(servicios))}"
                )
            esta_deshabilitado = str(servicio.get("disabled", "false")).lower() in ("true", "yes")
            if activo == esta_deshabilitado:
                ops.append({"method": "PATCH", "path": f"/rest/ip/service/{servicio['.id']}",
                            "body": {"disabled": "no" if activo else "yes"},
                            "effect": f"servicio {nombre} {'al alta' if activo else 'de baja'}"})

    if "addresses" in configure:
        ops += _address_ops(node, configure["addresses"], lectura.get("addresses") or [])
    if "dhcp_server" in configure:
        ops += _dhcp_ops(node, configure["dhcp_server"], lectura)
    if "routes" in configure:
        ops += _route_ops(configure["routes"], lectura.get("routes") or [])
    if "nat" in configure:
        ops += _nat_ops(node, configure["nat"], lectura.get("nat") or [])
    if "firewall" in configure:
        ops += _firewall_ops(node, configure["firewall"],
                             lectura.get("firewall_filter") or [])
    if "dns" in configure:
        ops += _dns_ops(configure["dns"], current.get("dns") or {}, dns)
    if "users" in configure:
        ops += _user_ops(configure["users"], current.get("users") or [], routeros_clave)
    if "logging" in configure:
        ops += _logging_ops(configure["logging"], registro,
                            current.get("logging") or [],
                            current.get("logging_actions") or [])
    return ops


def observabilidad_de(bloque: dict | None, secrets: dict | None) -> dict | None:
    """La identidad con la que se mira a los equipos, resuelta (ADR 0019).

    El entorno declara la versión y **nombra** la credencial; aquí se resuelve contra
    `secrets.yml`. Devuelve `None` si el entorno no declara nada: entonces un laboratorio
    que encienda SNMP no tiene con qué mirarlo, y `_snmp_ops` lo dice en vez de
    inventarse una identidad.
    """
    snmp = (bloque or {}).get("snmp")
    if snmp is None:
        return None
    nombre = snmp["credencial_from"].removeprefix("secrets.")
    if snmp["version"] == 2:
        comunidad = secreto(secrets or {}, nombre)
        if not comunidad or len(comunidad) > 32 or any(c.isspace() for c in comunidad):
            raise LabError(
                "la comunidad SNMP de secrets.yml no vale: entre 1 y 32 caracteres, sin espacios"
            )
        return {"version": 2, "comunidad": comunidad}

    bloque_v3 = secreto_bloque(secrets or {}, nombre)
    faltan = {"usuario", "autenticacion", "clave_autenticacion", "cifrado", "clave_cifrado"} - set(bloque_v3)
    if faltan:
        raise LabError(f"a `secrets.{nombre}` le falta {', '.join(sorted(faltan))}")
    usuario = str(bloque_v3["usuario"])
    if not usuario or len(usuario) > 32 or any(c.isspace() for c in usuario):
        raise LabError(
            f"el usuario SNMP v3 de `secrets.{nombre}` no vale: entre 1 y 32 caracteres, "
            "sin espacios (en RouterOS el usuario ES el nombre de la entrada)"
        )
    autenticacion = str(bloque_v3["autenticacion"]).upper()
    cifrado = str(bloque_v3["cifrado"]).upper()
    if autenticacion not in SNMP_V3_AUTENTICACION:
        raise LabError(
            f"la autenticación SNMP v3 de `secrets.{nombre}` es {autenticacion!r}, y el "
            f"equipo admite {', '.join(SNMP_V3_AUTENTICACION)}"
        )
    if cifrado not in SNMP_V3_CIFRADO:
        raise LabError(
            f"el cifrado SNMP v3 de `secrets.{nombre}` es {cifrado!r}, y el equipo admite "
            f"{', '.join(SNMP_V3_CIFRADO)} (`AES` es AES-128)"
        )
    # SNMP v3 exige una clave de al menos ocho octetos: el equipo acepta menos, y luego la
    # mano falla en el sondeo con un «usmStats» que no dice por qué. Se corta antes.
    for campo in ("clave_autenticacion", "clave_cifrado"):
        if len(str(bloque_v3[campo])) < 8:
            raise LabError(f"`secrets.{nombre}.{campo}` tiene menos de 8 caracteres: SNMP v3 no la admite")
    return {
        "version": 3,
        "usuario": usuario,
        "autenticacion": autenticacion,
        "clave_autenticacion": str(bloque_v3["clave_autenticacion"]),
        "cifrado": cifrado,
        "clave_cifrado": str(bloque_v3["clave_cifrado"]),
    }


def _snmp_ops(ajustes: dict, comunidades: list, area: dict,
              bloque: dict | None, secrets: dict | None,
              mgmt_cidr: str | None) -> list[dict]:
    """El área `snmp` de un laboratorio: el servicio encendido, y con qué se mira.

    NetXMS no puede sacar el nombre, las interfaces ni las tablas de rutas y ARP de un
    CHR sin SNMP; con él, el router se convierte en la fuente de lo que cuelga de sus
    redes. El laboratorio decide **si** se enciende y nada más —la versión y la identidad
    las declara el entorno (`observabilidad.snmp`, ADR 0019), porque mirar no es cosa de
    un laboratorio—, y el motor deriva lo que no se declara: sólo lectura, y sólo desde la
    red de gestión.

    La identidad se resuelve **sólo** cuando el área la enciende: apagar el servicio —o
    dejarlo como está— no necesita las claves del sitio, y resolverlas antes del corte hacía
    que `snmp: {enabled: false}` fallara si `secrets.snmp_v3` faltaba o ya no valía, en vez
    de apagar SNMP.
    """
    encendido_ahora = str(ajustes.get("enabled", "")).lower() in ("true", "yes")
    if not area["enabled"]:
        if encendido_ahora:
            return [{"method": "POST", "path": "/rest/snmp/set",
                     "body": {"enabled": "no"},
                     "effect": "SNMP apagado (el laboratorio no lo declara encendido)"}]
        return []

    identidad = observabilidad_de(bloque, secrets)
    if identidad is None:
        raise LabError(
            "el laboratorio enciende SNMP y el entorno no declara `observabilidad.snmp`: "
            "no se inventa una identidad con la que mirar (ADR 0019)"
        )
    if not mgmt_cidr:
        raise LabError("falta la red de gestión para restringir el acceso SNMP")
    if identidad["version"] == 3:
        return _snmp_v3_ops(identidad, comunidades, mgmt_cidr, encendido_ahora)
    return _snmp_v2c_ops(identidad["comunidad"], comunidades, mgmt_cidr, encendido_ahora)


def _snmp_v2c_ops(comunidad: str, comunidades: list, mgmt_cidr: str,
                  encendido_ahora: bool) -> list[dict]:
    """SNMP v2c: una comunidad de lectura, acotada a la gestión, y el resto igual.

    La rama que el P0 deja atrás, y que sigue viva porque un equipo que no sepa v3 tiene
    que poder mirarse de alguna manera. Las claves se declaran en el entorno: aquí ya
    llegan resueltas.
    """
    # El encendido va al final, no al principio: mientras la comunidad siga abierta a
    # `::/0`, encender el servicio lo deja expuesto. El bucle de escritura de `ros.yml`
    # ejecuta estas llamadas en orden y para en la primera que falla —y con ella el
    # play—, así que una restricción que no se aplica deja el servicio **apagado**, que
    # es el fallo inocuo. Encender primero era exponerlo y confiar en que el PATCH
    # posterior llegara: el contrato del área exige el acceso sólo desde la red de gestión.
    ops: list[dict] = []
    propia = next((c for c in comunidades if c.get("name") == comunidad), None)
    # La comunidad del laboratorio es v2c, y en RouterOS el campo que lo decide es
    # `security`: con `none` el equipo atiende peticiones v1/v2c con esa comunidad. Los
    # protocolos de autenticación y cifrado son de SNMPv3 — RouterOS trae MD5/DES puestos
    # y rechaza `none` con un 400 — así que no se tocan: con `security=none` no cuentan.
    v2c = {"security": "none"}
    if propia is None:
        ops.append({"method": "PUT", "path": "/rest/snmp/community",
                    "body": {"name": comunidad, "addresses": mgmt_cidr,
                             "read-access": "yes", "write-access": "no", **v2c},
                    "effect": f"comunidad SNMP de sólo lectura (v2c), desde {mgmt_cidr}"})
    else:
        cambios: dict = {}
        # Una comunidad declarada que quedó apagada —una rotación, o alguien que la
        # apagó— no responde aunque sus permisos ya coincidan: se vuelve a encender.
        # La rama de las demás comunidades sí respeta una apagada a mano; la propia es
        # la que el laboratorio declara, y declararla es quererla viva.
        if str(propia.get("disabled", "")).lower() in ("true", "yes"):
            cambios["disabled"] = "no"
        if propia.get("addresses") != mgmt_cidr:
            cambios["addresses"] = mgmt_cidr
        if str(propia.get("read-access", "")).lower() not in ("true", "yes"):
            cambios["read-access"] = "yes"
        if str(propia.get("write-access", "")).lower() in ("true", "yes"):
            cambios["write-access"] = "no"
        for campo, valor in v2c.items():
            if str(propia.get(campo, "")).lower() != valor:
                cambios[campo] = valor
        if cambios:
            ops.append({"method": "PATCH", "path": f"/rest/snmp/community/{propia['.id']}",
                        "body": cambios,
                        "effect": f"comunidad SNMP -> {mgmt_cidr} (v2c, sólo lectura)"})

    # Dentro del área, lo que sobra no se apaga: una comunidad que el equipo trae de
    # fábrica (`public`, `default`) es la que cualquier cliente del sitio usa por defecto
    # —NetXMS, un `snmpwalk` a mano—, y apagarla obliga a configurar el cliente. Se acota
    # a la red de gestión, de sólo lectura y v2c, que es lo que la hace inofensiva: lo que
    # no se admite es una comunidad abierta a `::/0`, y ninguna queda así.
    for otra in comunidades:
        if otra.get("name") == comunidad:
            continue
        # Una comunidad que alguien apagó a mano se respeta; la de fábrica no: si está
        # apagada es residuo de una configuración anterior, y dejarla así es justo lo
        # que obliga a tocar el cliente. Se vuelve a encender, ya acotada.
        apagada = str(otra.get("disabled", "")).lower() in ("true", "yes")
        if apagada and otra.get("name") not in COMUNIDADES_DE_FABRICA:
            continue
        cambios = {}
        if apagada:
            cambios["disabled"] = "no"
        if otra.get("addresses") != mgmt_cidr:
            cambios["addresses"] = mgmt_cidr
        if str(otra.get("read-access", "")).lower() not in ("true", "yes"):
            cambios["read-access"] = "yes"
        if str(otra.get("write-access", "")).lower() in ("true", "yes"):
            cambios["write-access"] = "no"
        for campo, valor in v2c.items():
            if str(otra.get(campo, "")).lower() != valor:
                cambios[campo] = valor
        if cambios:
            ops.append({"method": "PATCH", "path": f"/rest/snmp/community/{otra['.id']}",
                        "body": cambios,
                        # Por su id interno, no por su nombre: el nombre de una comunidad
                        # es su valor secreto, y `ros.yml` imprime el `effect` antes de
                        # escribir. Un valor renombrado en el diagnóstico es un secreto
                        # en el informe (la declaración nombra el secreto, no lo escribe).
                        "effect": f"acotar la comunidad SNMP {otra['.id']} -> {mgmt_cidr} "
                                  "(v2c, sólo lectura)"})

    # Sólo ahora, con las comunidades ya acotadas: mientras la comunidad siga abierta a
    # `::/0`, encender el servicio lo deja expuesto. Va MARCADO para que `ros.yml` lo
    # ejecute en un paso propio, después de que el anterior haya terminado entero —una
    # llamada que falla dentro del mismo bucle NO impide que Ansible siga con los
    # elementos siguientes (medido: recorre todos y falla al final), así que el orden
    # dentro de la lista no bastaba—. El contrato del área exige acceso sólo desde la
    # red de gestión, y si una restricción falla el servicio queda apagado.
    if not encendido_ahora:
        ops.append({"method": "POST", "path": "/rest/snmp/set",
                    "body": {"enabled": "yes"},
                    "tras_restricciones": True,
                    "effect": "SNMP encendido, con la comunidad ya acotada a la gestión"})
    return ops


def _snmp_v3_ops(identidad: dict, comunidades: list, mgmt_cidr: str,
                 encendido_ahora: bool) -> list[dict]:
    """SNMP v3: un usuario autenticado y cifrado, y ninguna comunidad en claro.

    En RouterOS la identidad v3 **es una entrada de `/snmp/community`** con `security`
    distinto de `none` —`private` es autenticación y cifrado—, y su nombre es el usuario
    de SNMP v3. Medido contra un CHR 7.25 desplegado, no deducido: con `security=private`
    el equipo deja de responder a v2c con ese nombre, que es justo lo que el P0 busca, y
    las claves vuelven al leerlas, así que la comparación es real y un `apply` repetido no
    reescribe nada.
    """
    usuario = identidad["usuario"]
    v3 = {
        "security": "private",
        "authentication-protocol": identidad["autenticacion"],
        "authentication-password": identidad["clave_autenticacion"],
        "encryption-protocol": identidad["cifrado"],
        "encryption-password": identidad["clave_cifrado"],
    }
    ops: list[dict] = []
    propia = next((c for c in comunidades if c.get("name") == usuario), None)
    if propia is None:
        ops.append({"method": "PUT", "path": "/rest/snmp/community",
                    "body": {"name": usuario, "addresses": mgmt_cidr,
                             "read-access": "yes", "write-access": "no", **v3},
                    "effect": f"identidad SNMP v3 (authPriv), sólo lectura, desde {mgmt_cidr}"})
    else:
        cambios: dict = {}
        # La propia se vuelve a encender aunque alguien la apagara: declararla es quererla
        # viva. Las demás no: ésas las respeta esta rama y las apaga la de abajo.
        if str(propia.get("disabled", "")).lower() in ("true", "yes"):
            cambios["disabled"] = "no"
        if propia.get("addresses") != mgmt_cidr:
            cambios["addresses"] = mgmt_cidr
        if str(propia.get("read-access", "")).lower() not in ("true", "yes"):
            cambios["read-access"] = "yes"
        if str(propia.get("write-access", "")).lower() in ("true", "yes"):
            cambios["write-access"] = "no"
        for campo, valor in v3.items():
            # RouterOS devuelve las claves al leerlas (medido), así que comparar es
            # comparar de verdad: si ya coinciden, no hay llamada y el apply no cambia nada.
            if str(propia.get(campo, "")) != str(valor):
                cambios[campo] = valor
        if cambios:
            ops.append({"method": "PATCH", "path": f"/rest/snmp/community/{propia['.id']}",
                        "body": cambios,
                        "effect": f"identidad SNMP v3 -> {mgmt_cidr} (authPriv, sólo lectura)"})

    # Con v3 declarado, una comunidad v2c es exactamente el claro que el P0 retira: se
    # apaga. Medido: mientras `security=none` siguiera en pie, el equipo seguiría
    # contestando a `snmpwalk -v2c` con ese nombre, y la migración sería decorativa. Se
    # nombran por su id, nunca por su nombre: el nombre de una comunidad es su valor.
    for otra in comunidades:
        if otra.get("name") == usuario:
            continue
        if str(otra.get("disabled", "")).lower() in ("true", "yes"):
            continue
        ops.append({"method": "PATCH", "path": f"/rest/snmp/community/{otra['.id']}",
                    "body": {"disabled": "yes"},
                    "effect": f"apagar la comunidad v2c {otra['.id']} (con v3 no queda claro)"})

    # Sólo al final, y marcado para que `ros.yml` lo ejecute en un paso propio, después de
    # que las restricciones hayan terminado enteras: encender antes de acotar es abrir.
    if not encendido_ahora:
        ops.append({"method": "POST", "path": "/rest/snmp/set",
                    "body": {"enabled": "yes"},
                    "tras_restricciones": True,
                    "effect": "SNMP encendido, con la identidad v3 ya puesta"})
    return ops


def _bocas_apagadas_ops(node: dict, interfaces: list | None) -> list[dict]:
    """Las llamadas que dejan cada boca encendida o apagada como el laboratorio dice.

    El estado se deriva del cableado (una boca con cable está encendida, una libre está
    apagada) y el laboratorio puede decir otra cosa boca a boca con `puertos`. Se compara
    contra lo que el aparato tiene de verdad y se escribe sólo la diferencia, así que la
    segunda pasada no escribe nada.

    Apagar una boca libre no es un adorno: es lo que hace un administrador con los puertos
    que no usa, y evita que un puerto sin cable se anuncie como si esperara algo. La boca
    que lleva cable nunca se apaga —validarlo es cosa de la identidad—, porque un cable a
    un puerto apagado no lleva tráfico.
    """
    deseadas = estado_de_bocas(node)
    por_nombre = {i.get("name"): i for i in interfaces or []}
    ops: list[dict] = []
    for boca in sorted(deseadas):
        actual = por_nombre.get(boca)
        if actual is None:
            continue                       # la tarjeta aún no tiene el nombre: lo hará la renombrada
        apagada = str(actual.get("disabled", "false")).lower() in ("true", "yes")
        if apagada == (deseadas[boca] == "down"):
            continue
        ops.append({"method": "PATCH", "path": f"/rest/interface/{actual['.id']}",
                    "body": {"disabled": "yes" if deseadas[boca] == "down" else "no"},
                    "effect": (f"la boca {boca} queda apagada (sin cable)" if deseadas[boca] == "down"
                               else f"la boca {boca} se enciende (el laboratorio lo declara)")})
    return ops


def _switch_ops(node: dict, current: dict) -> list[dict]:
    """Un switch no enruta: junta sus patas de laboratorio en un solo puente.

    La pata de gestión (la última) queda fuera del puente: si entrara, el switch
    sería un cable entre la red de gestión y el laboratorio, que es justo lo que
    el diseño prohíbe. El puente se llama por la red, no por el equipo: dos
    switches del mismo laboratorio no comparten puente dentro de su RouterOS.
    """
    red = node["networks"][0]["name"]
    nombre = f"{PREFIX}{red}"
    ops: list[dict] = []

    puentes = {b.get("name") for b in current.get("bridges") or []}
    if nombre not in puentes:
        ops.append({"method": "PUT", "path": "/rest/interface/bridge",
                    "body": {"name": nombre, "protocol-mode": "none"},
                    "effect": f"puente {nombre} (sin STP: no hay bucles que romper)"})

    puertos = current.get("bridge_ports") or []
    # Los nombres de esta lectura son los que tendrán las interfaces al ejecutarse: la
    # renombrada del mismo plan no crea otro puerto, así que el puerto sano —hoy citado
    # por su nombre de fábrica— se compara por el nombre nuevo y no se da de alta dos
    # veces ni se borra por su `.id`.
    puestas = {(p.get("bridge"), p.get("interface")) for p in puertos}
    deseadas = {(nombre, iface.get("name") or f"ether{iface['index'] + 1}")
                for iface in node["interfaces"] if iface.get("network") is not None}
    for _, interfaz in sorted(deseadas):
        if (nombre, interfaz) not in puestas:
            ops.append({"method": "PUT", "path": "/rest/interface/bridge/port",
                        "body": {"bridge": nombre, "interface": interfaz},
                        "effect": f"{interfaz} al puente {nombre}"})

    # Dentro del puente, lo que sobra se quita: una pata de gestión metida a mano
    # dejaría el laboratorio colgando de la red OOB.
    for puerto in puertos:
        if puerto.get("bridge") == nombre and \
                (puerto.get("bridge"), puerto.get("interface")) not in deseadas:
            ops.append({"method": "DELETE",
                        "path": f"/rest/interface/bridge/port/{puerto['.id']}",
                        "effect": f"sacar {puerto.get('interface')} del puente {nombre}"})
    return ops


def _address_ops(node: dict, deseadas: list, actuales: list) -> list[dict]:
    ops = []
    nuestras = {iface.get("name") or f"ether{iface['index'] + 1}"
                for iface in node["interfaces"] if iface.get("network") is not None}
    deseadas_por_pata = {}
    for item in deseadas:
        deseadas_por_pata.setdefault(interface_of(node, item["network"]), []).append(item["address"])
    for iface, direcciones in deseadas_por_pata.items():
        for direccion in direcciones:
            if not any(a.get("interface") == iface and a.get("address") == direccion for a in actuales):
                ops.append({"method": "PUT", "path": "/rest/ip/address",
                            "body": {"address": direccion, "interface": iface},
                            "effect": f"dirección {direccion} en {iface}"})
    for actual in actuales:
        if actual.get("interface") not in nuestras or actual.get("dynamic") == "true":
            continue
        if actual.get("address") not in sum(deseadas_por_pata.values(), []):
            ops.append({"method": "DELETE", "path": f"/rest/ip/address/{actual['.id']}",
                        "effect": f"sobra la dirección {actual.get('address')} en {actual.get('interface')}"})
    return ops


def _route_ops(declaradas: list, actuales: list) -> list[dict]:
    """Las rutas estáticas declaradas, y sólo las que son del motor.

    Una ruta de RouterOS se reconoce por su destino y su salto. Las que crea el
    motor llevan el prefijo en el comentario: es lo que separa lo suyo de una ruta
    puesta a mano, que se respeta aunque caiga en una red del laboratorio. Dentro
    de lo marcado, lo que sobra se retira, igual que en las demás áreas.

    Un destino ya ocupado por una ruta ajena con un salto que el laboratorio no declara
    no se pisa: se dice, porque el motor no puede cumplir lo declarado sin tocar lo que
    no es suyo. Una ruta ajena apagada no cuenta: no lleva tráfico, así que ni hace de
    declarada ni impide poner la del laboratorio. Una ajena encendida sí cuenta aunque
    la del motor ya esté puesta: compite con ella por la distancia, y darla por buena
    escondería que el tráfico puede salir por donde el laboratorio no declara.
    """
    def clave(ruta: dict) -> tuple[str, str]:
        # El salto puede venir con la pata pegada (`10.99.0.2%ether1`): la
        # dirección es lo que identifica la ruta, no cómo se alcanza la pata.
        return (str(ipaddress.ip_network(ruta.get("dst-address", ""), strict=False)),
                str(ruta.get("gateway", "")).split("%")[0])

    es_dinamica = lambda r: str(r.get("dynamic", "false")).lower() in ("true", "yes")
    # El área administra la tabla `main`: una ruta de otra tabla (`backup`, o la que
    # declare una regla de enrutado) no la consulta este tráfico, así que no satisface
    # una declarada, no compite con ella y no se retira. Se queda fuera del área entera.
    es_main = lambda r: str(r.get("routing-table") or "main") == "main"
    estaticas = [r for r in actuales or [] if not es_dinamica(r) and es_main(r)]
    propias = [r for r in estaticas
               if str(r.get("comment", "")).startswith(PREFIX)]

    def apagada(ruta: dict) -> bool:
        return str(ruta.get("disabled", "false")).lower() in ("true", "yes")

    # Una ruta ajena apagada no lleva tráfico: no puede hacer de la declarada —el motor
    # se apoyaría en un camino cortado— ni ocupar el destino para impedir la suya. Sólo
    # cuenta la ajena que de verdad está en uso.
    ajenas = {clave(r) for r in estaticas
              if not str(r.get("comment", "")).startswith(PREFIX) and not apagada(r)}

    deseadas = []
    for item in declaradas or []:
        red = str(ipaddress.ip_network(item["destination"], strict=False))
        via = str(ipaddress.ip_interface(item["gateway"]).ip)
        deseadas.append((red, via))

    ops: list[dict] = []
    # Los saltos que el laboratorio declara para cada destino. Una ruta ajena por uno de
    # ellos no ofrece un camino que la declaración no pida ya —el motor tiene la suya por
    # ese salto—, así que no es un conflicto. Dos rutas al mismo destino con saltos
    # distintos son dos rutas declaradas, y comparar la ajena sólo con el salto que se está
    # declarando tomaba la del otro salto por un intruso y paraba el `apply` con el
    # laboratorio correcto.
    saltos_declarados: dict[str, set[str]] = {}
    for red, via in deseadas:
        saltos_declarados.setdefault(red, set()).add(via)

    # Cada entrada declarada se lleva UNA entrada propia, y ninguna se comparte: dos
    # rutas al mismo destino con saltos distintos son dos rutas, y si las dos reclamaran
    # la misma entrada cada pasada le cambiaría el salto a la otra y no convergería.
    sin_reclamar = list(propias)
    # Se reservan PRIMERO las coincidencias exactas de todas las declaradas, antes de
    # corregir ninguna. Con dos saltos declarados (A, B) y sólo la entrada propia por B,
    # corregir en el orden declarado tomaba la de B para A y luego volvía a crear B: un
    # PATCH y un PUT donde basta un PUT, y si el PUT falla el equipo pierde el salto que
    # ya tenía. Reservando, cada declarada encuentra la suya o se crea.
    exactas: list = [None] * len(deseadas)
    for i, (red, via) in enumerate(deseadas):
        # Una ruta ajena ENCENDIDA al mismo destino y por un salto que el laboratorio no
        # declara compite con la declarada —RouterOS se queda con la de menos distancia y,
        # a distancias iguales, reparte el tráfico— y el motor no puede retirarla: se dice.
        # Se mira ANTES de dar la declarada por puesta, porque una propia ya en su sitio
        # también deja el camino a merced de la de fuera; mirarlo después escondía justo
        # ese caso.
        if any(destino == red and salto not in saltos_declarados[red]
               for destino, salto in ajenas):
            raise LabError(
                f"ya hay una ruta a {red} que no es del motor: el motor no la toca y no "
                "puede poner la que declara el laboratorio. Se retira a mano o se cambia "
                "el destino declarado"
            )
        igual = next((r for r in sin_reclamar if clave(r) == (red, via)), None)
        if igual is not None:
            sin_reclamar.remove(igual)
            exactas[i] = igual

    for i, (red, via) in enumerate(deseadas):
        igual = exactas[i]
        if igual is not None:
            # Una ruta propia apagada no lleva tráfico: declararla es quererla en uso, y
            # una que alguien apagó a mano no puede quedarse así para siempre mientras el
            # laboratorio siga declarándola —las sedes se quedarían sin comunicación y
            # nada lo diría—.
            if apagada(igual):
                ops.append({"method": "PATCH", "path": f"/rest/ip/route/{igual['.id']}",
                            "body": {"disabled": "no"},
                            "effect": f"encender la ruta {red} -> {via}"})
            continue
        if (red, via) in ajenas:
            continue
        # Mismo destino, otro salto: el salto viejo es justo lo que hay que corregir —es
        # un router que ya no está—, y `PUT` respondería que la ruta ya existe.
        otra = next((r for r in sin_reclamar if clave(r)[0] == red), None)
        if otra is not None:
            sin_reclamar.remove(otra)
            cuerpo = {"gateway": via}
            if apagada(otra):
                cuerpo["disabled"] = "no"
            ops.append({"method": "PATCH", "path": f"/rest/ip/route/{otra['.id']}",
                        "body": cuerpo,
                        "effect": f"ruta {red} -> {via} (antes {otra.get('gateway')})"})
            continue
        ops.append({"method": "PUT", "path": "/rest/ip/route",
                    "body": {"dst-address": red, "gateway": via,
                             "comment": f"{PREFIX}ruta"},
                    "effect": f"ruta {red} -> {via}"})

    # Lo propio que ninguna entrada declarada reclamó sobra. No hay excepción por
    # compartir destino: lo declarado ya tiene su entrada, así que ésta es un resto.
    for ruta in sin_reclamar:
        red, via = clave(ruta)
        ops.append({"method": "DELETE", "path": f"/rest/ip/route/{ruta['.id']}",
                    "effect": f"sobra la ruta {red} -> {via}"})
    return ops


def _sin_condiciones_extra(regla: dict) -> bool:
    """Verdadero si la regla no lleva ninguna condición más que su pata de salida.

    Las condiciones son lo que RouterOS compara para decidir si la regla toca un
    paquete. El motor sólo escribe `out-interface`, así que cualquier otra puesta en la
    regla —un `src-address`, un `protocol`— la hace traducir menos de lo declarado: no
    es la del laboratorio aunque coincida en interfaz, acción y cadena, y se reemplaza
    en vez de darla por buena.
    """
    return not any(str(regla.get(campo) or "") for campo in CONDICIONES_NAT)


def _nat_ops(node: dict, declaradas: list, actuales: list) -> list[dict]:
    """La traducción de la salida: lo que sale por la pata pública.

    Un laboratorio con salida real tiene direcciones privadas dentro y el mundo fuera,
    y sin traducir no vuelve nada. El laboratorio declara por dónde sale (`out`, el
    nombre de una red suya, que se traduce a la pata que la lleva) y qué hace
    (`action`, por defecto `masquerade`).

    Sólo se escribe en la cadena `srcnat`, y sólo se reconoce como propio lo que lleva
    el comentario del motor, igual que en las rutas: una regla puesta a mano no se
    toca ni se pisa.
    """
    ops = []
    nuestras = [r for r in actuales if str(r.get("comment", "")).startswith(PREFIX)]
    sin_reclamar = list(nuestras)
    for item in declaradas:
        if "in" in item:
            # Publicar: lo que llega por una pata se entrega a un equipo de dentro. La
            # regla vive en `dstnat` y no toca la salida; se reconoce por lo que HACE
            # —pata, protocolo, puerto y destino—, no por su identificador.
            cuerpo = {"chain": "dstnat", "action": "dst-nat",
                      "in-interface": interface_of(node, item["in"]),
                      "protocol": item["protocol"], "dst-port": str(item["dst_port"]),
                      "to-addresses": item["to"],
                      "comment": f"{PREFIX}publica {item['protocol']}/{item['dst_port']}"}
            if "to_port" in item:
                cuerpo["to-ports"] = str(item["to_port"])
            igual = next((r for r in sin_reclamar if _es_la_publicacion(r, cuerpo)), None)
            if igual is not None:
                sin_reclamar.remove(igual)
                if str(igual.get("disabled", "false")).lower() in ("true", "yes"):
                    ops.append({"method": "PATCH",
                                "path": f"/rest/ip/firewall/nat/{igual['.id']}",
                                "body": {"disabled": "no"},
                                "effect": f"volver a publicar {item['protocol']}/{item['dst_port']}"})
                continue
            ops.append({"method": "PUT", "path": "/rest/ip/firewall/nat", "body": cuerpo,
                        "effect": (f"publicar {item['protocol']}/{item['dst_port']} por "
                                   f"{item['in']} hacia {item['to']}")})
            continue
        iface = interface_of(node, item["out"])
        if iface is None:
            raise LabError(
                f"la salida {item['out']!r} de {node['name']} no es una red suya: "
                "no hay pata por la que traducir"
            )
        accion = item.get("action", "masquerade")
        igual = next((r for r in sin_reclamar
                      if r.get("out-interface") == iface and r.get("action") == accion
                      and r.get("chain") == "srcnat" and _sin_condiciones_extra(r)), None)
        if igual is not None:
            sin_reclamar.remove(igual)
            # Una regla propia apagada con `disabled: true` no traduce: coincidir en
            # interfaz, acción y cadena no basta. Se vuelve a encender, igual que se
            # hace con una ruta propia que alguien apagó a mano.
            if str(igual.get("disabled", "false")).lower() in ("true", "yes"):
                ops.append({"method": "PATCH",
                            "path": f"/rest/ip/firewall/nat/{igual['.id']}",
                            "body": {"disabled": "no"},
                            "effect": f"encender la traducción por {iface} ({accion})"})
            continue
        ops.append({"method": "PUT", "path": "/rest/ip/firewall/nat",
                    "body": {"chain": "srcnat", "action": accion,
                             "out-interface": iface, "comment": f"{PREFIX}salida"},
                    "effect": f"traducir la salida por {iface} ({accion})"})

    for regla in sin_reclamar:
        ops.append({"method": "DELETE", "path": f"/rest/ip/firewall/nat/{regla['.id']}",
                    "effect": f"sobra la traducción por {regla.get('out-interface')}"})
    return ops


# Lo que hace a una regla distinta de otra para el motor. `comment` entra porque el
# comentario es lo que un humano lee en el equipo: cambiarlo es un cambio que se escribe,
# no ruido, y por eso se compara tal cual —sin perder mayúsculas—. `disabled` entra al
# revés —como «está apagada»— porque una regla propia que alguien apagó a mano no está
# filtrando, y el motor la vuelve a encender rehaciéndola.
CAMPOS_DE_COMPARACION = ("chain", "action", "protocol", "dst-port", "src-address",
                         "dst-address", "in-interface", "out-interface",
                         "connection-state", "log", "log-prefix", "comment")

# Condiciones que RouterOS puede devolver y que el motor no escribe. Si una regla propia
# lleva una —un `src-port` añadido a mano, una `src-address-list`—, hace algo que no se
# declaró: la firma la daría por buena y la regla dejaría de coincidir con el tráfico que
# el laboratorio dice. Se comparan también, y la regla se rehace. Los metadatos de
# lectura (`.id`, los contadores, `disabled`) no son condiciones y no entran.
CONDICIONES_DE_MAS = tuple(campo for campo in CONDICIONES_NAT
                           if campo not in CAMPOS_DE_COMPARACION)


def _prefijo_de_regla(regla: dict, cadena: str, numero: int) -> str:
    """El nombre corto que la regla escribe en cada línea que registra.

    RouterOS no pone en la línea ni el comentario ni el número de la regla: sólo lo que
    lleve `log-prefix`. Sin él, un rechazo dice de qué a dónde iba pero no **por qué** se
    tiró, y quien lee el móvil tiene que ir a mirar el filtro. Con él, la línea empieza por
    el nombre de la regla y la alarma se lee sola.

    El nombre se declara en la regla con `name`; si no, se deriva de su comentario —el
    laboratorio ya escribe uno— para no obligar a nombrar veinte reglas. El aparato corta
    a 31 caracteres y **no avisa**: medido en un RB5009, pedir 32 guarda 31. Así que se
    corta aquí, y se corta en un guion para que no quede una palabra a medias.
    """
    if not regla.get("log"):
        return ""
    crudo = regla.get("name") or regla.get("comment") or f"{cadena}-{numero}"
    texto = str(crudo).strip()
    if texto.startswith(PREFIX):
        texto = texto[len(PREFIX):]
    # Sólo lo que el aparato admite en un nombre: minúsculas, cifras y guiones. Las
    # tildes se quitan primero —«lo demás» es `lo-demas`, no `lo-dem-s`—.
    texto = (unicodedata.normalize("NFKD", texto)
             .encode("ascii", "ignore").decode("ascii").lower())
    texto = re.sub(r"[^a-z0-9]+", "-", texto).strip("-")
    if not texto:
        texto = f"{cadena}-{numero}"
    if len(texto) > LIMITE_PREFIJO:
        recortado = texto[:LIMITE_PREFIJO].rstrip("-")
        # El corte puede caer a mitad de palabra: se queda la última completa si cabe.
        texto = recortado.rsplit("-", 1)[0] if "-" in recortado else recortado
        if not texto:
            texto = recortado
    if regla.get("name") and str(regla["name"]).strip() != texto:
        raise LabError(
            f"la regla {numero!r} de {cadena} se llama {regla['name']!r}, y un nombre de "
            f"regla sólo admite minúsculas, cifras y guiones, hasta {LIMITE_PREFIJO} "
            "caracteres: es lo que el aparato escribe en cada línea y lo que se lee en el aviso"
        )
    return texto


def _regla_de_filtro(node: dict, cadena: str, regla: dict, numero: int) -> tuple[dict, str]:
    """El cuerpo REST de una regla del filtro, y la frase con la que se lee en el plan.

    Las redes se citan por su NOMBRE en el laboratorio y aquí se traducen a la pata que
    las lleva: el laboratorio no sabe —ni debe— que la boca se llama `ether3`.
    """
    texto = str(regla.get("comment") or f"{cadena} {numero}")
    cuerpo: dict = {"chain": cadena, "action": regla["action"],
                    "comment": f"{PREFIX}{texto}"}
    if regla.get("protocol"):
        cuerpo["protocol"] = regla["protocol"]
    if "dst_port" in regla:
        puertos = (regla["dst_port"] if isinstance(regla["dst_port"], list)
                   else [regla["dst_port"]])
        cuerpo["dst-port"] = ",".join(str(p) for p in puertos)
    for campo, clave in (("src_address", "src-address"), ("dst_address", "dst-address")):
        if campo in regla:
            valores = (regla[campo] if isinstance(regla[campo], list) else [regla[campo]])
            cuerpo[clave] = ",".join(_sin_mascara_de_una(v) for v in valores)
    for campo, clave in (("in_interface", "in-interface"),
                         ("out_interface", "out-interface")):
        if campo in regla:
            pata = interface_of(node, regla[campo])
            if pata is None:
                raise LabError(
                    f"la regla {numero!r} de {cadena} en {node['name']!r} filtra por "
                    f"{regla[campo]!r}, que no es una red suya")
            cuerpo[clave] = pata
    if regla.get("connection_state"):
        cuerpo["connection-state"] = ",".join(regla["connection_state"])
    if regla.get("log"):
        cuerpo["log"] = "yes"
        # El nombre de la regla viaja en cada línea que registra: es lo que convierte un
        # «rechazo de 10.112.0.11 a 10.111.10.21» en «esto lo tira la regla tal».
        cuerpo["log-prefix"] = _prefijo_de_regla(regla, cadena, numero)
    return cuerpo, texto


def _sin_mascara_de_una(direccion: str) -> str:
    """La dirección como la escribe RouterOS: `10.90.0.10/32` es `10.90.0.10`.

    El aparato no guarda la máscara de una sola dirección —la quita al leerla—, así que
    comparar en crudo daba por distinta una regla que estaba escrita tal cual. Y como la
    comparación de una cadena es posicional, una sola regla con `/32` rehacía la cadena
    entera en cada pasada.
    """
    texto = str(direccion).strip()
    return texto[:-3] if texto.endswith("/32") else texto


def _firma_de_regla(regla: dict) -> tuple:
    firma = []
    for campo in CAMPOS_DE_COMPARACION:
        valor = regla.get(campo)
        if campo == "log":
            # RouterOS escribe `log: true` en la lectura y `yes` en la escritura: el mismo
            # interruptor con dos formas, y compararlas en crudo rehace el filtro en cada
            # pasada.
            firma.append("yes" if str(valor if valor is not None else "").strip().lower()
                         in ("yes", "true") else "")
            continue
        if campo == "comment":
            # El comentario se compara sin cambiar mayúsculas: `diagnóstico` y
            # `Diagnóstico` son dos comentarios distintos para quien mira el equipo.
            firma.append("" if valor is None else str(valor).strip())
            continue
        if campo in ("src-address", "dst-address"):
            # Una dirección suelta se guarda sin su `/32`, y una lista se guarda como se
            # escribió: se compara cada una por separado, ya sin la máscara de una sola.
            firma.append(",".join(_sin_mascara_de_una(v).lower()
                                  for v in str(valor or "").split(",")).strip())
            continue
        firma.append("" if valor is None else str(valor).strip().lower())
    # Las condiciones que el motor no escribe, si están, cambian lo que la regla hace.
    firma.append(tuple((campo, str(regla.get(campo)).strip().lower())
                       for campo in CONDICIONES_DE_MAS
                       if str(regla.get(campo) or "").strip()))
    firma.append(str(regla.get("disabled", "false")).lower() in ("true", "yes"))
    return tuple(firma)


def _es_regla_propia(regla: dict) -> bool:
    """Una regla es del motor si lleva su prefijo en el comentario; lo demás es de otro."""
    return str(regla.get("comment", "")).startswith(PREFIX)


def _firewall_ops(node: dict, declarado: dict, actuales: list) -> list[dict]:
    """El filtro del equipo: `input` y `forward`, en el orden en que se declaran.

    El orden ES la política: `accept established,related` antes que el `drop` final no es
    un detalle de estilo. Por eso el motor no reordena reglas sueltas: cuando lo declarado
    y lo que hay difieren, rehace **su** tramo de la cadena y deja intactas las de otro,
    colocando las suyas delante de la primera ajena. En la segunda pasada, si coinciden,
    no escribe nada.

    Rehacer en vez de reconciliar regla a regla es una decisión, no una comodidad: una
    política a medias —la mitad del tramo nuevo con la mitad del viejo— es peor que la
    anterior, y el instante en que se aplica es justo el que no se quiere dejar abierto.

    El tramo se rehace **creando antes de retirar**. Las reglas declaradas se escriben
    delante de la primera regla de la cadena —propia vieja o ajena— y las propias
    anteriores se retiran después, marcadas para el paso propio de `ros.yml`. Mientras se
    escriben las nuevas, las viejas siguen detrás sosteniendo la política; si una escritura
    falla, la anterior queda en pie en vez de una cadena abierta. El paso propio no es
    adorno: una llamada que falla dentro de un bucle de Ansible no detiene los elementos
    siguientes (medido), así que el orden dentro de la lista no bastaba para que un
    `DELETE` no se adelantara a un `PUT` fallido.
    """
    nuestras = [r for r in actuales if _es_regla_propia(r)]
    deseadas: dict[str, list[tuple[dict, str]]] = {}
    for cadena in CADENAS_DE_FILTRO:
        deseadas[cadena] = [(cuerpo, texto) for cuerpo, texto in
                            (_regla_de_filtro(node, cadena, r, n)
                             for n, r in enumerate(declarado.get(cadena) or [], 1))]
        # La pata de gestión no la filtra el laboratorio: es la puerta por la que el
        # motor y lo que observa el sitio entran al aparato, y vive fuera de las zonas
        # —su propia red, su propio puente (ADR 0049)—. Sin esta regla delante, un
        # `drop` al final de `input` deja el equipo donde sólo se llega por consola, y
        # un `drop` en `forward` corta el camino a los invitados que no tienen pata de
        # gestión propia (un servidor de la DMZ, al que el motor entra por SSH a través
        # del cortafuegos). Va la primera para que ninguna regla de dentro pueda taparla,
        # y lleva el prefijo del motor para que se rehaga con el resto del tramo.
        gestion = management_interface_name(node)
        if gestion:
            deseadas[cadena].insert(0, ({
                "chain": cadena, "action": "accept",
                "in-interface": gestion,
                "comment": f"{PREFIX}la gestión del sitio entra por su pata",
            }, "la gestión del sitio entra por su pata"))

    ops: list[dict] = []
    for cadena in CADENAS_DE_FILTRO:
        propias = [r for r in nuestras if r.get("chain") == cadena]
        firmas = [_firma_de_regla(cuerpo) for cuerpo, _ in deseadas[cadena]]
        en_cadena = [r for r in actuales if r.get("chain") == cadena]
        # Una cadena se omite sólo si lo declarado ocupa sus PRIMERAS posiciones, en su
        # orden, y no queda ninguna regla propia fuera del tramo. Comparar sólo las
        # propias dejaba pasar una regla ajena delante —o intercalada— que puede saltarse
        # el `drop` declarado aunque el contenido de las nuestras coincida.
        if len(propias) == len(firmas) \
                and all(_es_regla_propia(r) for r in en_cadena[:len(firmas)]) \
                and [_firma_de_regla(r) for r in en_cadena[:len(firmas)]] == firmas:
            continue
        # Delante de la primera regla de la cadena, sea propia o ajena: las nuevas quedan
        # por encima de la política anterior y de cualquier regla puesta a mano.
        ancla = next((r[".id"] for r in en_cadena if r.get(".id")), None)
        for cuerpo, texto in deseadas[cadena]:
            cuerpo_a_escribir = dict(cuerpo)
            if ancla is not None:
                cuerpo_a_escribir["place-before"] = ancla
            ops.append({"method": "PUT", "path": "/rest/ip/firewall/filter",
                        "body": cuerpo_a_escribir,
                        "effect": f"regla de {cadena}: {texto}"})
        for regla in propias:
            ops.append({"method": "DELETE",
                        "path": f"/rest/ip/firewall/filter/{regla['.id']}",
                        # La segunda oleada de `ros.yml`: si el alta de las nuevas no
                        # terminó entera, la política anterior sigue puesta.
                        "tras_restricciones": True,
                        "effect": f"se retira una regla propia de {cadena} para rehacer el filtro"})
    return ops


def _es_la_publicacion(regla: dict, cuerpo: dict) -> bool:
    """Si la regla que hay ya hace exactamente lo que la publicación pide."""
    campos = ("chain", "action", "in-interface", "protocol", "dst-port", "to-addresses")
    for campo in campos:
        if str(regla.get(campo, "")).strip().lower() != str(cuerpo[campo]).strip().lower():
            return False
    # Una condición que la publicación no pide —un `src-address`, un `dst-address`—
    # limita a quién llega el servicio, y el motor no la escribe: con ella puesta la
    # regla no publica lo declarado, aunque coincida en pata, protocolo y puerto. Se
    # reemplaza, igual que se hace con la salida.
    for campo in CONDICIONES_NAT:
        if campo in campos:
            continue
        if str(regla.get(campo) or "").strip():
            return False
    return (str(regla.get("to-ports", "")).strip() == str(cuerpo.get("to-ports", "")).strip())


def _dns_ops(declarado: dict, actual: dict, entorno: dict | None) -> list[dict]:
    """El resolutor del router: a quién pregunta y si atiende a los suyos (ADR 0024).

    RouterOS no tiene un objeto por servidor: `/ip/dns` es un ajuste único, con la
    lista en una sola cadena separada por comas. El laboratorio sólo declara **si** sus
    sedes resuelven (`dns: {enabled}`); con qué resolutor lo hacen sale del entorno
    (`dns.servers`), que es quien conoce una dirección alcanzable por la salida de cada
    sede. Un router que resuelve tiene que **atender** las peticiones de su red
    (`allow_remote_requests`): es lo que hace que los puestos que sirve su DHCP resuelvan
    contra él sin que se toque nada dentro del invitado.
    """
    ops = []
    if declarado.get("enabled"):
        servidores = (entorno or {}).get("servers") or []
        if not servidores:
            raise LabError(
                "el laboratorio declara que sus sedes resuelven (`dns`) y el entorno no "
                "declara `dns.servers`: no hay a quién preguntar")
        deseado = ",".join(str(s) for s in servidores)
        ahora = str(actual.get("servers") or "").replace(" ", "")
        if ahora != deseado:
            ops.append({"method": "POST", "path": "/rest/ip/dns/set",
                        "body": {"servers": deseado},
                        "effect": f"resolver -> {deseado}"})
        if str(actual.get("allow-remote-requests", "")).lower() not in ("true", "yes"):
            ops.append({"method": "POST", "path": "/rest/ip/dns/set",
                        "body": {"allow-remote-requests": "yes"},
                        "effect": "el resolutor atiende a la red"})
    elif str(actual.get("allow-remote-requests", "")).lower() in ("true", "yes"):
        # El laboratorio no lo quiere y ahora sí atiende: se deja de atender a la red.
        ops.append({"method": "POST", "path": "/rest/ip/dns/set",
                    "body": {"allow-remote-requests": "no"},
                    "effect": "el resolutor no atiende a la red"})
    return ops


def _temas_de_registro(texto) -> set:
    """Los temas de una regla de registro, como conjunto.

    RouterOS los devuelve en una cadena separada por comas y puede reordenarla: comparar
    la cadena literal daría una diferencia en cada pasada y escribiría la regla entera
    cada vez. Lo que se declara es el conjunto de temas, no su orden.
    """
    return {t.strip().lower() for t in str(texto or "").replace(" ", "").split(",") if t.strip()}


def _logging_ops(declarado: dict, registro: dict | None,
                 reglas: list, acciones: list) -> list[dict]:
    """El área `logging`: el equipo cuenta lo que pasa, y el sitio lo guarda (ADR 0061).

    El laboratorio dice **si** el equipo manda sus registros; a dónde van y por qué puerto
    lo declara el entorno (`observabilidad.registro`), y el destino llega ya derivado del
    invitado del servicio —su dirección de gestión, la misma por la que entra el motor—.
    No hay ninguna dirección que un YAML pueda llevar.

    Lo que es del motor es la acción con su prefijo (`netlabsSyslog`) y las reglas que
    la citan: se reconocen por la acción, no por su posición ni por un número. Dentro del
    área declarada, una regla que sobra —un tema añadido a mano, una segunda regla para
    el mismo tema, una regla con varios temas— se retira; fuera de ella no se entra, y
    las reglas que van a la memoria del equipo o a otra acción ajena se quedan como
    están.

    Los temas son fijos y no los elige el laboratorio: lo que puede hacer daño
    —`critical`, `error`, `warning`— y lo que el cortafuegos decide —`firewall`—. Se
    escribe una regla por tema porque RouterOS sólo manda un mensaje a la regla cuyos
    temas están *todos* presentes, y un mensaje que casa con dos reglas de la misma
    acción se manda una vez.
    """
    habilitado = bool(declarado.get("enabled"))
    accion = next((a for a in acciones or []
                   if str(a.get("name", "")).strip() == LOGGING_ACCION), None)
    nuestras = [r for r in reglas or []
                if str(r.get("action", "")).strip() == LOGGING_ACCION]

    if not habilitado:
        # Un destino se retira después de las reglas que lo citan: al revés, RouterOS
        # puede negarse a borrar una acción que todavía alguien usa.
        ops = [{"method": "DELETE", "path": f"/rest/system/logging/{r['.id']}",
                "effect": "el equipo deja de mandar sus registros al sitio"}
               for r in nuestras]
        if accion is not None:
            ops.append({"method": "DELETE",
                        "path": f"/rest/system/logging/action/{accion['.id']}",
                        "effect": "retirar el destino de los registros del equipo"})
        return ops

    if registro is None:
        raise LabError(
            "el laboratorio enciende el área 'logging' y el sitio no declara a dónde "
            "mandar los registros: falta `observabilidad.registro.recoger` en el entorno "
            "o el invitado de gestión todavía no existe (ADR 0019)"
        )

    destino = str(registro["destino"])
    puerto = str(registro["puerto"])
    ops: list[dict] = []
    if accion is None:
        ops.append({"method": "POST", "path": "/rest/system/logging/action/add",
                    "body": {"name": LOGGING_ACCION, "target": "remote",
                             "remote": destino, "remote-port": puerto},
                    "effect": f"registros -> {destino}:{puerto}"})
    elif (str(accion.get("target", "")).strip() != "remote"
          or str(accion.get("remote", "")).strip() != destino
          or str(accion.get("remote-port", "")).strip() != puerto):
        # `target` va en la comparación y en la corrección: un destino que quedó en
        # `memory` guarda los registros dentro del equipo, y corregir sólo la dirección
        # dejaría el `apply` en verde con los registros sin salir. Se converge entero.
        ops.append({"method": "PATCH",
                    "path": f"/rest/system/logging/action/{accion['.id']}",
                    "body": {"target": "remote", "remote": destino, "remote-port": puerto},
                    "effect": f"registros -> {destino}:{puerto}"})

    # Una regla por tema, y ninguna de más. Una regla con varios temas no manda nunca
    # una línea que no los tenga todos, y una repetida no manda dos veces lo mismo; las
    # dos son una diferencia que se corrige reescribiéndolas.
    deseados = set(LOGGING_TEMAS)
    por_tema: dict[str, list[dict]] = {t: [] for t in LOGGING_TEMAS}
    for regla in nuestras:
        temas = _temas_de_registro(regla.get("topics"))
        # Un `regex` es un filtro más estrecho que el tema: RouterOS no ejecuta la acción
        # para un mensaje que no casa, así que la regla existe, dice `firewall` y no manda
        # nada. Se reescribe sin él; una regla que no lo lleva —o lo lleva vacío, que es
        # como devuelve el API la que escribimos— está entera.
        sin_filtro = not str(regla.get("regex") or "").strip()
        if (len(temas) == 1 and temas <= deseados and sin_filtro
                and str(regla.get("disabled", "false")).lower() not in ("true", "yes")):
            por_tema[temas.pop()].append(regla)
        else:
            ops.append({"method": "DELETE",
                        "path": f"/rest/system/logging/{regla['.id']}",
                        "effect": "retirar una regla de registro que el laboratorio no declara"})
    for tema, escritas in por_tema.items():
        for regla in escritas[1:]:
            ops.append({"method": "DELETE",
                        "path": f"/rest/system/logging/{regla['.id']}",
                        "effect": "retirar una regla de registro repetida"})
        if not escritas:
            ops.append({"method": "POST", "path": "/rest/system/logging/add",
                        "body": {"topics": tema, "action": LOGGING_ACCION},
                        "effect": f"contar al sitio {tema}"})
    return ops


def _resuelve(node: dict) -> bool:
    """¿El router resuelve para su red? Lo dice su área `dns` (ADR 0024)."""
    return bool(((node.get("configure") or {}).get("dns") or {}).get("enabled"))


def _dhcp_ops(node: dict, declarados: list, current: dict) -> list[dict]:
    """Un servidor de direcciones son tres objetos en RouterOS: margen, servidor y red.

    Los tres llevan el prefijo del motor; lo que se llame de otra forma no se toca
    aunque viva en la misma interfaz, y lo que declaramos y no está se crea.
    """
    ops = []
    pools = {p.get("name"): p for p in current.get("pools") or []}
    servidores = {s.get("name"): s for s in current.get("dhcp_servers") or []}
    redes = {r.get("address"): r for r in current.get("dhcp_networks") or []}
    concesiones = {str(l.get("comment") or ""): l for l in current.get("dhcp_leases") or []}
    deseados_pool, deseados_srv, deseados_red, deseados_reserva = set(), set(), set(), set()

    for item in declarados:
        iface = interface_of(node, item["network"])
        nombre = f"{PREFIX}{item['network']}"
        red = item.get("network")
        gateway = _gateway_served(node, red, item)
        resolutor = _router_address(node, red)
        rango = str(item["pool"])
        deseados_pool.add(nombre)
        deseados_srv.add(nombre)
        deseados_red.add(_network_cidr(node, red))

        if nombre not in pools:
            ops.append({"method": "PUT", "path": "/rest/ip/pool",
                        "body": {"name": nombre, "ranges": rango},
                        "effect": f"margen de direcciones {rango} ({nombre})"})
        elif pools[nombre].get("ranges") != rango:
            ops.append({"method": "PATCH", "path": f"/rest/ip/pool/{pools[nombre]['.id']}",
                        "body": {"ranges": rango},
                        "effect": f"margen de direcciones {rango} ({nombre})"})

        if nombre not in servidores:
            ops.append({"method": "PUT", "path": "/rest/ip/dhcp-server",
                        "body": {"name": nombre, "interface": iface,
                                 "address-pool": nombre, "disabled": "no"},
                        "effect": f"servidor de direcciones en {iface} ({nombre})"})
        else:
            srv = servidores[nombre]
            if srv.get("interface") != iface or srv.get("address-pool") != nombre:
                ops.append({"method": "PATCH", "path": f"/rest/ip/dhcp-server/{srv['.id']}",
                            "body": {"interface": iface, "address-pool": nombre},
                            "effect": f"servidor de direcciones en {iface} ({nombre})"})

        cidr = _network_cidr(node, red)
        # La red servida anuncia, además de la puerta, quién resuelve: si el router
        # resuelve (ADR 0024) se anuncia a sí mismo, y los puestos lo aprenden por DHCP
        # sin que se toque nada dentro del invitado. Si no resuelve, no se anuncia —y se
        # retira un anuncio viejo— para no mandar a los puestos a un resolutor que no
        # atiende.
        anunciado = str(redes.get(cidr, {}).get("dns-server") or "").replace(" ", "")
        cuerpo_red = {"address": cidr, "gateway": gateway}
        if _resuelve(node):
            cuerpo_red["dns-server"] = resolutor
        if cidr not in redes:
            ops.append({"method": "PUT", "path": "/rest/ip/dhcp-server/network",
                        "body": cuerpo_red,
                        "effect": f"red servida {cidr} por {gateway}"})
        else:
            cambios = {}
            if redes[cidr].get("gateway") != gateway:
                cambios["gateway"] = gateway
            if _resuelve(node) and anunciado != resolutor:
                cambios["dns-server"] = resolutor
            elif not _resuelve(node) and anunciado:
                # Sin `dns` no hay resolutor que anunciar, y el anuncio viejo puede
                # apuntar a la puerta anterior o a cualquier otra dirección: se retira
                # mire lo que mire la puerta nueva. Comparar sólo con la puerta nueva
                # dejaba el anuncio puesto justo cuando las dos cosas cambian a la vez.
                cambios["dns-server"] = ""
            if cambios:
                ops.append({"method": "PATCH", "path": f"/rest/ip/dhcp-server/network/{redes[cidr]['.id']}",
                            "body": cambios,
                            "effect": f"red servida {cidr} por {gateway}"})

        for reserva in item.get("leases") or []:
            comentario = f"{PREFIX}reserva-{reserva['role']}"
            deseados_reserva.add(comentario)
            cuerpo = {
                "address": str(reserva["address"]),
                "mac-address": str(reserva["mac"]),
                "server": nombre,
                "comment": comentario,
                "disabled": "no",
            }
            actual = concesiones.get(comentario)
            if actual is None:
                ops.append({"method": "PUT", "path": "/rest/ip/dhcp-server/lease",
                            "body": cuerpo,
                            "effect": f"reserva {reserva['address']} para {reserva['role']} "
                                      f"({reserva['mac']}) en {nombre}"})
            else:
                cambios = {}
                if str(actual.get("address")) != cuerpo["address"]:
                    cambios["address"] = cuerpo["address"]
                if str(actual.get("mac-address") or "").lower() != cuerpo["mac-address"].lower():
                    cambios["mac-address"] = cuerpo["mac-address"]
                if actual.get("server") != nombre:
                    cambios["server"] = nombre
                if str(actual.get("disabled", "false")).lower() in ("true", "yes"):
                    cambios["disabled"] = "no"
                if cambios:
                    ops.append({"method": "PATCH", "path": f"/rest/ip/dhcp-server/lease/{actual['.id']}",
                                "body": cambios,
                                "effect": f"reserva {reserva['address']} para {reserva['role']} "
                                          f"({reserva['mac']}) en {nombre}"})

    for nombre, pool in pools.items():
        if nombre.startswith(PREFIX) and nombre not in deseados_pool:
            ops.append({"method": "DELETE", "path": f"/rest/ip/pool/{pool['.id']}",
                        "effect": f"sobra el margen {nombre}"})
    for nombre, srv in servidores.items():
        if nombre.startswith(PREFIX) and nombre not in deseados_srv:
            ops.append({"method": "DELETE", "path": f"/rest/ip/dhcp-server/{srv['.id']}",
                        "effect": f"sobra el servidor {nombre}"})
    for cidr, red in redes.items():
        if cidr not in deseados_red and _is_declared_network(node, cidr):
            ops.append({"method": "DELETE", "path": f"/rest/ip/dhcp-server/network/{red['.id']}",
                        "effect": f"sobra la red servida {cidr}"})
    for comentario, concesion in concesiones.items():
        if comentario.startswith(f"{PREFIX}reserva-") and comentario not in deseados_reserva:
            ops.append({"method": "DELETE", "path": f"/rest/ip/dhcp-server/lease/{concesion['.id']}",
                        "effect": f"sobra la reserva {concesion.get('address')} "
                                  f"({concesion.get('comment')})"})
    return ops


def _gateway_served(node: dict, network: str, item: dict) -> str:
    """La puerta que el servidor anuncia: la suya o la del router en esa red.

    Si el servidor no repite la puerta, la primera del rango no sirve cuando el
    router vive en otra dirección: el cliente saldría por una dirección que no
    enruta. Se usa la que el router declara en esa red, la misma que el plan
    deriva para las patas estáticas; sólo si tampoco la declara se cae a la
    primera del rango.
    """
    if item.get("gateway"):
        return item["gateway"]
    for pata in (node.get("configure") or {}).get("addresses") or []:
        if pata.get("network") == network:
            return str(ipaddress.ip_interface(pata["address"]).ip)
    return _first_host(node, network)


def _router_address(node: dict, network: str) -> str:
    """La dirección del propio router en esa red: la que sirve el DHCP y resuelve.

    La puerta anunciada puede ser de otro equipo —el laboratorio puede declarar un
    `gateway` que no es el router—, pero el resolutor tiene que ser quien de verdad
    atiende las peticiones: este router. Se usa su dirección declarada en esa red; si
    no la declara, la primera del rango, que es donde el motor pone la pata cuando no
    se le dice otra cosa.
    """
    for pata in (node.get("configure") or {}).get("addresses") or []:
        if pata.get("network") == network:
            return str(ipaddress.ip_interface(pata["address"]).ip)
    return _first_host(node, network)


def _first_host(node: dict, network: str) -> str:
    for declarada in node["networks"]:
        if declarada["name"] == network:
            cidr = ipaddress.ip_network(declarada["address"])
            return str(cidr.network_address + 1)
    raise LabError(f"el nodo {node['role']!r} no declara la red {network!r}")


def _network_cidr(node: dict, network: str) -> str:
    for declarada in node["networks"]:
        if declarada["name"] == network:
            return str(ipaddress.ip_network(declarada["address"]))
    raise LabError(f"el nodo {node['role']!r} no declara la red {network!r}")


def _is_declared_network(node: dict, cidr: str) -> bool:
    return any(str(ipaddress.ip_network(n["address"])) == cidr for n in node["networks"])


def secreto(secrets: dict, nombre: str) -> str:
    """El valor de un secreto del sitio, por su nombre. Ausente o vacío es un fallo."""
    valor = (secrets or {}).get(nombre)
    if not isinstance(valor, str) or not valor:
        raise LabError(
            f"secrets.yml no tiene {nombre!r} o está vacío: la credencial se nombra, "
            "el valor vive en secrets.yml"
        )
    return valor


def secreto_bloque(secrets: dict, nombre: str) -> dict:
    """Un secreto del sitio que es un mapa —una credencial con varios campos—, por su nombre.

    Es a la identidad v3 lo que `secreto` es a la comunidad v2c: la identidad de SNMP v3
    no cabe en una cadena —usuario, protocolo de autenticación, protocolo de cifrado y sus
    dos claves—, así que vive en un mapa y aquí se comprueba que lo sea antes de leer campo
    a campo. Ausente o de otro tipo es un fallo del sitio y se dice.
    """
    valor = (secrets or {}).get(nombre)
    if not isinstance(valor, dict):
        raise LabError(
            f"secrets.yml no tiene {nombre!r} o no es un mapa: la credencial se nombra, "
            "el valor vive en secrets.yml"
        )
    return valor


def ros_clave(node: dict, secrets: dict) -> str:
    """La clave del router, resuelta desde el nombre que declara el laboratorio.

    El laboratorio escribe `password_from: secrets.routeros_clave`, no la clave.
    Aquí se convierte ese nombre en el valor de secrets.yml: si el nombre no
    apunta a nada, es un fallo del sitio y se dice, no se sigue con una clave
    vacía que fallaría luego en el login sin explicar por qué.
    """
    users = (node.get("configure") or {}).get("users") or [{"password_from": ROS_SECRET}]
    nombre = str(users[0].get("password_from", ROS_SECRET))
    clave_del_sitio = nombre.removeprefix("secrets.")
    valor = (secrets or {}).get(clave_del_sitio)
    if not isinstance(valor, str) or not valor:
        raise LabError(
            f"{node.get('name') or node.get('role')} toma la clave de {nombre!r} y "
            f"secrets.yml no tiene {clave_del_sitio!r}: se declara por su nombre y el "
            "valor vive en secrets.yml"
        )
    return valor


def _user_ops(declarados: list, actuales: list, routeros_clave: str) -> list[dict]:
    """Sólo se da de alta; la clave no se puede leer, así que no se comprueba.

    Reaplicarla en cada pasada haría `changed` en la segunda, que es justo lo que no
    puede pasar. Un cambio de clave se aplica con `destroy` + `apply`, y se dice.
    """
    existentes = {u.get("name") for u in actuales}
    ops = []
    for user in declarados:
        if user["name"] not in existentes:
            ops.append({"method": "PUT", "path": "/rest/user",
                        "body": {"name": user["name"], "password": routeros_clave,
                                 "group": "full"},
                        "effect": f"usuario {user['name']}"})
    return ops


# ---------------------------------------------------------------------------
# Interior Linux: identidad y servicios, sin inventar vocabulario
# ---------------------------------------------------------------------------

# Dónde deja el motor las marcas que no caben en el fichero declarado: que un
# repositorio ya actualizó su índice y que una unidad ya releyó su configuración.
# Fuera de las rutas que el laboratorio declara, para no pisar lo suyo.
MARCA_DIR = "/var/lib/netlabs"

# Un paquete declarado puede fijar su versión (`curl=8.14.1-2`): la petición entera es lo
# que entiende `apt-get`, pero `dpkg-query` sólo conoce **nombres**, y preguntarle por la
# petición literal —`curl=8.14.1-2`— diría siempre que no está y el paquete se
# reinstalaría en cada pasada. El sondeo pregunta por el nombre (`${p%%=*}`) y guarda la
# petición entera como clave, que es lo que cambia al cambiar la versión fijada.
#
# El valor es la versión **instalada**, no un simple sí/no: una declaración que fija la
# versión sólo está satisfecha si coincide con la que hay dentro. Sin la versión, un
# `curl` viejo daba la petición por buena y el `apply` terminaba dejando una versión
# distinta de la declarada. El campo va separado por un tabulador porque la petición
# puede llevar época (`curl=1:8.14.1-2`), que trae `:` y rompería el separador de los
# demás hechos; ni un nombre ni una versión llevan tabulador.
LINUX_STATE_SCRIPT = """\
echo "HOST:$(hostname)"
for p in {packages}; do
  if dpkg-query -W -f='${{Status}}' "${{p%%=*}}" 2>/dev/null | grep -q 'install ok installed'; then
    printf 'PKG:%s\\t%s\\n' "$p" "$(dpkg-query -W -f='${{Version}}' "${{p%%=*}}" 2>/dev/null)"
  else
    printf 'PKG:%s\\t\\n' "$p"
  fi
done
for s in {services}; do
  echo "SVC:$s:$(systemctl is-active "$s" 2>/dev/null || true)"
  echo "SVC_ENABLED:$s:$(systemctl is-enabled "$s" 2>/dev/null || true)"
done
for r in {repos}; do
  f="/etc/apt/sources.list.d/$r.list"
  if [ -f "$f" ]; then
    echo "REPO:$r:$(base64 -w0 < "$f")"
  else
    echo "REPO:$r:-"
  fi
  m="{reload_dir}/apt/$r.ok"
  if [ -f "$m" ]; then echo "REPO_OK:$r:$(cat "$m")"; else echo "REPO_OK:$r:-"; fi
done
for d in {dirs}; do
  # `-L` porque `chmod` y `chown` actúan sobre el destino de un enlace, no sobre el enlace:
  # sondear el enlace daría el modo del enlace y un `chmod` que nunca converge.
  if [ -d "$d" ]; then
    echo "DIR:$d:$(stat -L -c '%a:%U:%G' "$d")"
  else
    echo "DIR:$d:-"
  fi
done
for f in {files}; do
  if [ -f "$f" ]; then
    echo "FILE:$f:$(sha256sum "$f" | cut -d' ' -f1)"
    echo "MODE:$f:$(stat -c '%a' "$f")"
  else
    echo "FILE:$f:-"
  fi
done
for c in {commands}; do
  if [ -e "$c" ]; then echo "CMD:$c:1"; else echo "CMD:$c:0"; fi
done
for s in {stamps}; do
  if [ -f "$s" ]; then echo "STAMP:$s:$(cat "$s")"; else echo "STAMP:$s:-"; fi
done
for f in {reloads}; do
  m="{reload_dir}/reload/$(printf '%s' "$f" | sha256sum | cut -d' ' -f1).ok"
  if [ -f "$m" ]; then echo "RELOAD:$f:$(cat "$m")"; else echo "RELOAD:$f:-"; fi
done
true
"""


def _marca_repo(nombre: str) -> str:
    """Dónde queda registrado que un repositorio declarado ya actualizó su índice.

    Escribir el `.list` y actualizar el índice son dos hechos distintos, y sólo el
    segundo hace que un paquete nuevo sea instalable. La marca guarda la huella de
    la línea declarada: si cambia el repositorio, la marca vieja no vale y se
    vuelve a actualizar.
    """
    return f"{MARCA_DIR}/apt/{nombre}.ok"


def _marca_de_lo_puesto(repo: dict) -> str:
    """Lo que se guarda en la marca del índice: la línea del repositorio y su clave.

    La huella de la clave entra en la marca para que un invitado que puso el repositorio
    antes de que el motor comprobara las claves vuelva a ejecutar el guion UNA vez: la
    marca vieja no casa, el guion baja la clave otra vez y la comprueba, en vez de
    quedarse con una clave que nadie miró. Un repositorio sin clave sigue guardando lo
    mismo que antes, así que no se reescribe por este cambio.
    """
    contenido = _repo_line(repo)
    if repo.get("huella"):
        contenido += "\n" + repo["huella"]
    return _sha256(contenido)


def _marca_recarga(ruta: str) -> str:
    """Dónde queda registrado que una unidad ya releyó la configuración de un fichero.

    La ruta se resume a su huella porque puede llevar `/`; la marca no necesita ser
    legible, sólo distinguir un fichero de otro.
    """
    return f"{MARCA_DIR}/reload/{hashlib.sha256(ruta.encode('utf-8')).hexdigest()}.ok"


def linux_probe(node: dict) -> str:
    """El sondeo que se ejecuta por SSH para leer el interior de un Linux.

    Pregunta sólo por lo declarado: los paquetes que el nodo pide, los servicios
    que toca y las fuentes APT que declara. Un paquete que no se declara no se
    consulta, y una fuente que el laboratorio no declara tampoco: leer las demás
    sería sacar del huésped lo que no es del motor —una fuente con credenciales en
    la URL viaja en base64, que no la esconde—, y además `HOST:` ya lee el nombre
    del huésped, que sí hace falta para su identidad.

    Todo lo que se interpola va entrecomillado con `shlex.quote`: una ruta con
    espacios, sin comillas, se parte en dos palabras y el sondeo no la encuentra —
    el estado no tendría su clave, y cada apply volvería a escribir el fichero, a
    ejecutar el comando y a aplicar la credencial, porque nada de eso coincidiría.
    """
    configure = node.get("configure") or {}
    paquetes = " ".join(configure.get("packages") or [])
    servicios = " ".join(sorted((configure.get("services") or {}).keys()))
    ficheros = " ".join(shlex.quote(f["path"]) for f in configure.get("files") or [])
    comandos = " ".join(shlex.quote(c["creates"])
                        for c in configure.get("commands") or [] if "creates" in c)
    # Una marca de credencial guarda la huella de la clave, nunca la clave: así el
    # sondeo puede comparar sin que el secreto salga del fichero de secretos.
    marcas = " ".join(shlex.quote(c["stamp"])
                      for c in configure.get("commands") or [] if "stamp" in c)
    repos = " ".join(shlex.quote(r["name"]) for r in configure.get("repositories") or [])
    directorios = " ".join(shlex.quote(d["path"]) for d in configure.get("directories") or [])
    recargas = " ".join(shlex.quote(f["path"])
                        for f in configure.get("files") or [] if f.get("restart"))
    return LINUX_STATE_SCRIPT.format(
        packages=paquetes, services=servicios, files=ficheros, commands=comandos,
        stamps=marcas, repos=repos, dirs=directorios,
        reloads=recargas, reload_dir=MARCA_DIR,
    )


def linux_state(text: str) -> dict:
    """El estado de un interior Linux, leído de la salida del sondeo.

    El sondeo es un script `sh` que el motor ejecuta por SSH y que imprime una
    línea por hecho: `HOST:`, `PKG:`, `SVC:`, `REPO:`, `REPO_OK:`, `RELOAD:` y las
    demás. Se parsea aquí, en Python puro, para que la comparación se pruebe sin
    hipervisor.
    """
    import base64

    state = {"hostname": "", "packages": {}, "services": {}, "enabled": {},
             "repositories": {}, "repos_ok": {}, "dirs": {}, "files": {}, "modes": {},
             "commands": {}, "stamps": {}, "reloads": {}}
    for linea in (text or "").splitlines():
        if linea.startswith("HOST:"):
            state["hostname"] = linea[5:].strip()
        elif linea.startswith("PKG:"):
            # El campo va separado por tabulador: la petición puede fijar una versión con
            # época (`curl=1:8.14.1-2`), que lleva `:`, y el separador de los demás hechos
            # partiría la clave. El valor es la versión **instalada**, o vacío si no lo está.
            resto = linea[4:]
            nombre, _, version = resto.partition("\t")
            state["packages"][nombre] = version.strip()
        elif linea.startswith("SVC_ENABLED:"):
            _, nombre, valor = linea.split(":", 2)
            state["enabled"][nombre] = valor.strip()
        elif linea.startswith("SVC:"):
            _, nombre, valor = linea.split(":", 2)
            state["services"][nombre] = valor.strip()
        elif linea.startswith("REPO_OK:"):
            _, nombre, valor = linea.split(":", 2)
            state["repos_ok"][nombre] = valor.strip()
        elif linea.startswith("REPO:"):
            _, nombre, valor = linea.split(":", 2)
            try:
                state["repositories"][nombre] = base64.b64decode(valor.strip()).decode("utf-8", "replace")
            except Exception:  # noqa: BLE001 - una línea rota no debe tumbar el plan
                state["repositories"][nombre] = ""
        elif linea.startswith("DIR:"):
            # El valor es `modo:dueño:grupo`; una carpeta que no existe deja un solo
            # campo y no entra en el estado: "no está" no es un juego de permisos.
            resto = linea[4:]
            campos = resto.rsplit(":", 3)
            if len(campos) == 4:
                ruta, modo, propietario, grupo = campos
                state["dirs"][ruta] = {"mode": modo.strip(),
                                       "owner": propietario.strip(),
                                       "group": grupo.strip()}
        elif linea.startswith("MODE:"):
            # La ruta puede llevar `:`, así que se parte por el último separador.
            resto = linea[5:]
            ruta, _, modo = resto.rpartition(":")
            state["modes"][ruta] = modo.strip()
        elif linea.startswith("FILE:"):
            # La ruta puede llevar `:`, así que se parte por el último separador.
            resto = linea[5:]
            ruta, _, huella = resto.rpartition(":")
            state["files"][ruta] = huella.strip()
        elif linea.startswith("CMD:"):
            resto = linea[4:]
            ruta, _, valor = resto.rpartition(":")
            state["commands"][ruta] = valor.strip() == "1"
        elif linea.startswith("STAMP:"):
            resto = linea[6:]
            ruta, _, huella = resto.rpartition(":")
            state["stamps"][ruta] = huella.strip()
        elif linea.startswith("RELOAD:"):
            resto = linea[7:]
            ruta, _, huella = resto.rpartition(":")
            state["reloads"][ruta] = huella.strip()
    return state


def _repo_line(repo: dict) -> str:
    """La línea de `sources.list.d` que representa un repositorio declarado."""
    signed = f" [signed-by=/etc/apt/keyrings/{repo['name']}.gpg]" if repo.get("key") else ""
    return f"deb{signed} {repo['url']} {repo['suite']} {repo['components']}"


def _repo_script(repo: dict) -> str:
    """El script que deja el repositorio puesto *y* su índice actualizado.

    Las dos cosas son inseparables en un solo script, pero se comprueban por
    separado: la marca de índice completado se escribe al final y sólo si todo lo
    anterior salió bien (`set -e`), así que el sondeo puede distinguir un `.list`
    bien escrito de un `apt-get update` terminado. Sin esa distinción, un `update`
    que falló tras escribir el `.list` quedaba invisible para siempre —el fichero
    ya coincidía— y un paquete que sólo está en el índice nuevo no se instalaba
    nunca, sin que nada lo dijera.
    """
    # `gpg` no es adorno cuando hay clave: es quien lee su huella antes de dejarla
    # puesta. Un repositorio sin clave no lo necesita y no se le pide.
    faltan = "! command -v curl >/dev/null 2>&1"
    if repo.get("key"):
        faltan += " || ! command -v gpg >/dev/null 2>&1"
    instala = "apt-get install -y -qq --no-install-recommends curl ca-certificates gnupg"
    lineas = [
        "set -e",
        "install -d /etc/apt/keyrings",
        "export DEBIAN_FRONTEND=noninteractive",
        # El `update` de aquí sólo hace falta si el invitado no tiene ningún índice: con
        # índices, instalar `curl` —o `gpg`— no necesita refrescarlos. Antes eran dos
        # `update` completos por equipo sin mirar si el primero ya había servido.
        f"if {faltan}; then",
        "  ls /var/lib/apt/lists/*_Packages >/dev/null 2>&1 || apt-get update -qq",
        # Pero tener un índice no es que siga sirviendo: el espejo retira versiones, y la
        # que pide la instalación deja de estar aunque su fichero siga ahí. Se reintenta
        # una vez con los índices ya refrescados —el que los necesita paga ese `update`
        # una sola vez— y, si el segundo intento también falla, `set -e` para `apply` con
        # el error de verdad en vez de repetir la misma instalación en cada pasada.
        f"  if ! {instala}; then",
        "    apt-get update -qq",
        f"    {instala}",
        "  fi",
        "fi",
    ]
    if repo.get("key"):
        destino = shlex.quote(f"/etc/apt/keyrings/{repo['name']}.gpg")
        nueva = shlex.quote(f"/etc/apt/keyrings/{repo['name']}.gpg.nueva")
        huella = shlex.quote(repo["huella"])
        # La clave puede venir de un espejo del sitio —el original, detrás de un bloqueo—
        # pero no se usa por haber llegado: se comprueba su huella. Quien controle el
        # espejo no debe poder elegir qué firma acepta APT; con su clave y sus paquetes
        # firmados con ella, el invitado instalaría lo que le dieran. Se descarga al lado,
        # se comprueba, y sólo entonces se mueve a donde APT la lee: un fichero que no
        # pasa la comprobación no llega a usarse ni una vez.
        lineas.append(f"curl -fsSL {shlex.quote(repo['key'])} -o {nueva}")
        # No basta con leer la primera huella del fichero: un fichero puede traer la
        # clave declarada y otra primera detrás, y APT aceptaría también las firmas de
        # esa segunda, que nadie declaró. Se cuentan las claves primarias y sólo se
        # devuelve huella si hay exactamente una; con dos, la comparación falla y el
        # fichero no llega a moverse.
        lineas.append(
            f"huella=$(gpg --batch --with-colons --show-keys {nueva} 2>/dev/null "
            "| awk -F: '/^pub:/ {claves++} /^fpr:/ && !huella {huella=$10} "
            "END {if (claves == 1) print huella}')"
        )
        lineas.append(
            f'if [ "$huella" != {huella} ]; then rm -f {nueva}; '
            f'echo "la clave del repositorio {repo["name"]} no es la declarada: gpg lee '
            f'${{huella:-nada}}"; exit 1; fi'
        )
        # La marca del índice se retira ANTES de poner la clave nueva: si el `update`
        # falla, la marca vieja —la de la clave anterior— no puede quedar validando una
        # clave que ya no es la declarada. Sin ella, la siguiente ejecución vuelve a
        # ejecutar el guion y comprueba e instala la que toque.
        lineas.append(f"rm -f {shlex.quote(_marca_repo(repo['name']))}")
        lineas.append(f"mv -f {nueva} {destino}")
    lineas.append(
        f"printf '%s\\n' {shlex.quote(_repo_line(repo))} > "
        f"/etc/apt/sources.list.d/{repo['name']}.list"
    )
    # El índice que hace falta es el del repositorio que se acaba de escribir, no el de
    # todo el mundo: refrescar Debian entero otra vez duplicaba el trabajo más caro del
    # invitado —cuatro fuentes, decenas de megabytes de metadatos— por cada equipo. Sólo
    # se pide el índice completo cuando el invitado no tiene ninguno, que es la primera
    # vez en un contenedor recién creado y entonces sí hace falta. Si el índice está pero
    # ya no sirve, quien lo paga es la instalación de los paquetes, que lo refresca al
    # fallar: aquí no se puede saber si está caducado sin pedirlo primero.
    lineas.append(
        "if ls /var/lib/apt/lists/*_Packages >/dev/null 2>&1; then\n"
        f"  apt-get update -qq -o Dir::Etc::sourcelist=/etc/apt/sources.list.d/{repo['name']}.list"
        ' -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0\n'
        "else\n"
        "  apt-get update -qq\n"
        "fi"
    )
    marca = _marca_repo(repo["name"])
    lineas.append(f"install -d {shlex.quote(os.path.dirname(marca))}")
    lineas.append(
        f"printf '%s' {shlex.quote(_marca_de_lo_puesto(repo))} > {shlex.quote(marca)}"
    )
    return "\n".join(lineas)


def _sha256(content: str) -> str:
    """La huella del contenido declarado, que es lo que se compara con el fichero."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _modo_igual(fichero: dict, current: dict) -> bool:
    """¿El fichero tiene, además del contenido, los permisos declarados?

    El contenido y los permisos son cosas distintas: un fichero con el contenido
    correcto pero el modo cambiado —un ayudante al que alguien quitó el bit de
    ejecución— pasaba por bueno y nunca se corregía. Si la declaración no fija
    `mode`, los permisos no se tocan. `stat -c %a` y el modo declarado son ambos
    octales; se comparan como número para que `0755` y `755` sean el mismo.
    """
    if not fichero.get("mode"):
        return True
    tiene = (current.get("modes") or {}).get(fichero["path"])
    if tiene is None:
        return False
    try:
        return int(str(fichero["mode"]).strip(), 8) == int(str(tiene).strip(), 8)
    except ValueError:
        return False


def _file_script(fichero: dict, contenido: str | None = None,
                 por_entrada: bool = False) -> str:
    """El script que deja un fichero con su contenido exacto.

    El contenido viaja en base64: entrecomillarlo a mano rompe con cualquier
    apóstrofo, salto de línea o `$` que lleve dentro, y un fichero de
    configuración los lleva. Base64 no tiene ninguno de esos caracteres.

    Un fichero que declara `content_secret` no puede llevar su contenido en la
    línea de órdenes —acabaría en `ps` y en el informe—, así que se escribe por la
    entrada estándar: el motor manda el base64 y aquí sólo queda el decodificador.
    """
    ruta = shlex.quote(fichero["path"])
    lineas = [
        "set -e",
        f"install -d {shlex.quote(os.path.dirname(fichero['path']))}",
    ]
    if por_entrada:
        lineas.append(f"base64 -d > {ruta}")
    else:
        payload = base64.b64encode((contenido if contenido is not None
                                    else fichero["content"]).encode("utf-8")).decode("ascii")
        lineas.append(f"printf '%s' {shlex.quote(payload)} | base64 -d > {ruta}")
    if fichero.get("mode"):
        lineas.append(f"chmod {shlex.quote(fichero['mode'])} {ruta}")
    return "\n".join(lineas)


def _directorio_igual(directorio: dict, actual: dict | None) -> bool:
    """¿La carpeta tiene ya el modo y el dueño declarados?

    Sólo se compara lo que la declaración fija: una carpeta a la que no se le pide
    el grupo puede tener el que sea. Ausente del estado es "no está", y una carpeta
    que no está siempre es una diferencia.
    """
    if not isinstance(actual, dict):
        return False
    for campo in ("mode", "owner", "group"):
        declarado = directorio.get(campo)
        if declarado is None:
            continue
        tiene = actual.get(campo)
        # `stat -c %a` escribe `775` donde la declaración dice `0775`: el modo se
        # compara como número octal, o una carpeta correcta se reescribiría en cada
        # pasada y el segundo apply dejaría de dar cero cambios.
        if campo == "mode":
            try:
                if int(str(declarado), 8) == int(str(tiene), 8):
                    continue
            except ValueError:
                pass
            return False
        if str(declarado) != str(tiene):
            return False
    return True


def _directorio_script(directorio: dict) -> str:
    """El script que deja una carpeta con el modo y el dueño declarados.

    `install -d` no cambia los permisos de una carpeta que ya existe, que es justo
    el caso que dejaba a los invitados sin poder escribir: el `chmod` y el `chown`
    van aparte y se ejecutan igual sobre una carpeta vieja.
    """
    ruta = shlex.quote(directorio["path"])
    lineas = ["set -e", f"install -d {ruta}"]
    if directorio.get("mode"):
        lineas.append(f"chmod {shlex.quote(str(directorio['mode']))} {ruta}")
    if directorio.get("owner") or directorio.get("group"):
        destino = directorio.get("owner") or ""
        if directorio.get("group"):
            destino += f":{directorio['group']}"
        lineas.append(f"chown {shlex.quote(destino)} {ruta}")
    return "\n".join(lineas)


def _sh(script: str) -> list:
    """Un script como argv para `ssh <host> sh -c ...`.

    SSH pega los argumentos con espacios y el shell remoto los vuelve a partir:
    sin comillas, un script de varias palabras llega hecho trizas y `sh -c` se
    queda con la primera. Por eso el script viaja entrecomillado con `shlex.quote`,
    que es lo mismo que hace el shell al recibirlo.
    """
    return ["sh", "-c", shlex.quote(script)]


def linux_probe_cmd(node: dict) -> list:
    """El sondeo listo para ejecutarse: el script, ya entrecomillado."""
    return _sh(linux_probe(node))


def linux_access_cmd(clave_publica: str, contrasena: str) -> list:
    """El script que deja abierta la puerta de root de un invitado Linux.

    El invitado nace con la clave pública del motor ya autorizada —se la pasa
    `create_guest` al crearlo—, pero esa clave sirve para que el motor entre, no
    para que entre una persona desde la consola de la vista. Para eso hace falta
    una clave de root y un sshd que acepte contraseña; las dos cosas se escriben
    aquí, una sola vez.

    La contraseña no viaja en el comando: entra por la entrada estándar y se lee
    sólo cuando la huella del marcador no coincide. El marcador guarda la huella,
    nunca la contraseña, y es lo que hace que el segundo `apply` no escriba ni
    reinicie el servicio. El script imprime `CAMBIO:1` si tocó algo, para que la
    tarea pueda distinguir «ya estaba» de «lo he abierto».
    """
    if not contrasena:
        raise LabError(
            "no hay contraseña para los invitados Linux: declara `linux_clave` en secrets.yml"
        )
    huella = hashlib.sha256(contrasena.encode("utf-8")).hexdigest()
    config = "PermitRootLogin yes\nPasswordAuthentication yes"
    script = f"""set -eu
cambio=0
install -d -m 700 /root/.ssh
clave={shlex.quote(clave_publica)}
touch /root/.ssh/authorized_keys
chmod 600 /root/.ssh/authorized_keys
if [ -n "$clave" ] && ! grep -qxF "$clave" /root/.ssh/authorized_keys; then
  printf '%s\\n' "$clave" >> /root/.ssh/authorized_keys
  cambio=1
fi
if [ "$(cat /etc/netlabs-ssh 2>/dev/null || true)" != {shlex.quote(huella)} ]; then
  IFS= read -r clave_root || true
  if [ -n "$clave_root" ]; then
    printf 'root:%s\\n' "$clave_root" | chpasswd
    printf '%s\\n' {shlex.quote(huella)} > /etc/netlabs-ssh
    chmod 600 /etc/netlabs-ssh
    cambio=1
  fi
fi
config={shlex.quote(config)}
if [ "$(cat /etc/ssh/sshd_config.d/90-netlabs.conf 2>/dev/null || true)" != "$config" ]; then
  printf '%s' "$config" > /etc/ssh/sshd_config.d/90-netlabs.conf
  chmod 644 /etc/ssh/sshd_config.d/90-netlabs.conf
  cambio=1
fi
if [ "$cambio" = 1 ]; then
  systemctl restart ssh 2>/dev/null || service ssh restart
fi
echo "CAMBIO:$cambio"
"""
    return _sh(script)


def _huella_de_credencial(comando: dict, valor: str) -> str:
    """La huella que guarda la marca de un comando con credencial.

    Cubre lo que el comando declara: la clave y su línea de órdenes. La clave no
    viaja en el comando —va por la entrada estándar—, pero el argumento de la línea
    sí, y es estado deseado: cambiar a quién avisa o qué cuenta toca tiene que volver
    a ejecutar el comando aunque la clave sea la misma. El NUL separa las dos partes
    porque no aparece ni en un `run` de YAML ni en una clave, así que dos parejas
    distintas no dan el mismo texto.
    """
    return _sha256(comando["run"] + "\x00" + valor)


def _credencial(credenciales: dict, nombre: str) -> str:
    """El valor de una credencial declarada en `secrets.yml`.

    Se admite la forma corta (`nombre: clave`) y la larga (`nombre: {usuario,
    clave}`): el motor sólo necesita la clave, el usuario lo lee quien entra.
    """
    if not credenciales or nombre not in credenciales:
        raise LabError(
            f"la credencial {nombre!r} no está en secrets.yml: una clave no se "
            "escribe en el laboratorio, se declara por su nombre"
        )
    valor = credenciales[nombre]
    if isinstance(valor, dict):
        valor = valor.get("clave")
    if not isinstance(valor, str) or not valor:
        raise LabError(f"la credencial {nombre!r} de secrets.yml no tiene 'clave'")
    return valor


def _paquete_presente(peticion: str, paquetes: dict) -> bool:
    """Si un paquete declarado ya está en el interior, con la versión pedida si la fija.

    Una petición puede fijar la versión (`curl=8.14.1-2`): la petición entera es lo que
    entiende `apt-get`, y el sondeo guarda como valor la versión **instalada**. Mirar sólo
    la presencia daba por buena una versión distinta de la declarada. La comparación es
    literal —la misma cadena que acepta el `=` de `apt`— porque `dpkg-query` devuelve la
    versión con su época, que es justo la que hay que igualar.
    """
    instalada = (paquetes or {}).get(peticion)
    if not instalada:
        return False
    if "=" not in peticion:
        return True
    return instalada == peticion.split("=", 1)[1]


def linux_ops(node: dict, current: dict, credenciales: dict | None = None) -> list[dict]:
    """La diferencia entre lo declarado y lo que hay dentro de un Linux.

    El área es la frontera: se tocan identidad, repositorios, paquetes y
    servicios. Nada más. Cada operación lleva su comando y su efecto legible; si
    no hay diferencia, no hay operación y el segundo apply no cambia nada.
    """
    ops = []
    configure = node.get("configure") or {}
    current = current or {}
    paquetes_ahora = current.get("packages") or {}
    servicios_ahora = current.get("services") or {}
    repos_ahora = current.get("repositories") or {}

    # El repositorio primero: un paquete que sólo está en un repo nuevo no se
    # puede instalar antes de que el repo esté puesto.
    for repo in configure.get("repositories") or []:
        esperado = _repo_line(repo) + "\n"
        puesto = (repos_ahora.get(repo["name"]) or "").strip() == esperado.strip()
        # El fichero bien escrito no basta: sin el índice actualizado, un paquete que
        # sólo vive en este repositorio no existe para `apt-get install`. Se reintenta
        # mientras el `.list` no coincida **o** la marca de índice completado no esté,
        # y el script entero se vuelve a ejecutar (es idempotente) porque un `update`
        # que falló dejó el `.list` ya correcto.
        actualizado = (current.get("repos_ok") or {}).get(repo["name"]) == _marca_de_lo_puesto(repo)
        if puesto and actualizado:
            continue
        ops.append({
            "cmd": _sh(_repo_script(repo)),
            "effect": f"repositorio {repo['name']} -> {repo['url']} {repo['suite']}",
        })

    faltan = [p for p in configure.get("packages") or []
              if not _paquete_presente(p, paquetes_ahora)]
    if faltan:
        lista = " ".join(shlex.quote(p) for p in faltan)
        # El código de salida de `apt-get` no basta para saber que el paquete quedó
        # puesto: si el killer por memoria del invitado se lleva un **hijo** suyo
        # —`dpkg`, un script de maintainer— mientras el proceso de arriba termina en 0,
        # la tarea pasaba por buena con el paquete a medias (medido: un hijo muerto por
        # señal y el padre saliendo 0 dan `rc=0`, y el `failed_when` del motor no lo ve).
        # Por eso no se cree al código de salida: se comprueba el **efecto** —el mismo
        # `install ok installed` que mira el sondeo— y un paquete que no llegó a estar se
        # dice y falla la tarea, en vez de darla por buena.
        ops.append({
            "cmd": _sh(
                "export DEBIAN_FRONTEND=noninteractive\n"
                # La ruta rápida no refresca los índices: el del repositorio que se acaba
                # de escribir ya se refrescó en su guion. Pero un paquete declarado puede
                # arrastrar una dependencia de Debian que ese índice viejo ya no tiene
                # —el espejo la retiró—, y la instalación falla sin que nada esté mal
                # escrito. Se refresca todo y se reintenta una vez; el fallo del segundo
                # intento se propaga, que es el que ya no se arregla reintentando.
                f"if ! apt-get install -y -qq --no-install-recommends {lista}; then\n"
                "  apt-get update -qq\n"
                f"  apt-get install -y -qq --no-install-recommends {lista} || exit $?\n"
                "fi\n"
                f"for p in {lista}; do\n"
                # La petición puede traer la versión fijada (`curl=8.14.1-2`); `dpkg-query`
                # sólo conoce el nombre, así que se le pregunta por `nombre`, no por la
                # petición entera, que diría siempre que no está y fallaría la tarea.
                "  dpkg-query -W -f='${Status}' \"${p%%=*}\" 2>/dev/null"
                " | grep -q 'install ok installed' || {\n"
                "    echo \"el paquete $p no quedó instalado\" >&2\n"
                "    exit 1\n"
                "  }\n"
                "done"
            ),
            "effect": "paquetes: " + ", ".join(faltan),
        })

    # Las carpetas van antes que los ficheros: un fichero declarado dentro crea su
    # carpeta con `install -d` y los permisos de fábrica, y si la carpeta ya existía
    # con otros, el fichero no los arregla. Primero el sitio, después lo que va en él.
    for directorio in configure.get("directories") or []:
        actual = (current.get("dirs") or {}).get(directorio["path"])
        if _directorio_igual(directorio, actual):
            continue
        ops.append({
            "cmd": _sh(_directorio_script(directorio)),
            "effect": f"directorio {directorio['path']}",
        })

    # Los ficheros van antes que los comandos y que los servicios: un comando de
    # inicialización lee su configuración, y un servicio que arranca con una
    # configuración que aún no está escrita falla y se queda en bucle de reinicio.
    for fichero in configure.get("files") or []:
        contenido = fichero["content"]
        por_entrada = bool(fichero.get("content_secret"))
        if por_entrada:
            if MARCA_SECRETO not in contenido:
                raise LabError(
                    f"el fichero {fichero['path']} declara content_secret "
                    f"{fichero['content_secret']!r} pero su contenido no lleva "
                    f"{MARCA_SECRETO}: no hay dónde poner la credencial")
            contenido = contenido.replace(
                MARCA_SECRETO, _credencial(credenciales or {}, fichero["content_secret"]))
        esperado = _sha256(contenido)
        coincide = ((current.get("files") or {}).get(fichero["path"]) == esperado
                    and _modo_igual(fichero, current))
        if not coincide:
            op = {
                "cmd": _sh(_file_script(fichero, contenido, por_entrada)),
                "effect": f"fichero {fichero['path']}",
            }
            if por_entrada:
                # El contenido del fichero va por la entrada estándar, igual que una
                # clave: lo que se transporta es su base64, no el fichero en claro.
                op["contenido"] = base64.b64encode(
                    contenido.encode("utf-8")).decode("ascii")
            ops.append(op)
        if not fichero.get("restart"):
            continue
        # Un fichero que **es** la configuración de un servicio no se nota hasta que el
        # servicio lo vuelve a leer, y haberlo escrito no es que se haya releído: si la
        # conexión se cortó antes de `try-restart`, el fichero ya coincide en la pasada
        # siguiente y la unidad se queda con la configuración vieja para siempre. La
        # recarga completada se registra en su propia marca y se reintenta hasta que
        # esté —y la segunda pasada, entonces, no escribe nada—.
        # `try-restart` y no `restart`: en el primer apply el servicio puede no estar en
        # pie todavía (su base de datos se inicializa más abajo, en los comandos), y
        # `try-restart` sobre algo que no corre no arranca nada —los servicios se
        # convergen al final— mientras que sobre lo que corre sí relee. Medido: sale 0 si
        # la unidad existe y 5 si no existe, así que una errata en el nombre se dice en
        # vez de pasar por buena.
        if coincide and (current.get("reloads") or {}).get(fichero["path"]) == esperado:
            continue
        marca = _marca_recarga(fichero["path"])
        recarga = (f"systemctl try-restart {shlex.quote(fichero['restart'])} && "
                   f"install -d {shlex.quote(os.path.dirname(marca))} && "
                   f"printf '%s' {shlex.quote(esperado)} > {shlex.quote(marca)}")
        # La marca de una pasada anterior no es recibo de ESTA recarga. Si alguien tocó
        # el fichero a mano, el servicio pudo releerlo y dejar la marca con la huella de
        # lo declarado; al restaurar el contenido, la marca vieja casaría con la huella
        # esperada y quien la espera daría por hecho el reinicio antes de que ocurra —o
        # aunque falle—. Por eso se borra antes de pedir la recarga, y en el cliente, no
        # dentro de la unidad desprendida: si se borrase allí, el sondeo podría leerla
        # todavía en el hueco entre encolarla y que systemd la empiece.
        sin_marca = f"rm -f {shlex.quote(marca)}"
        # Hay un servicio cuyo reinicio **corta la misma conexión** por la que se le pide:
        # el túnel que lleva hasta su invitado. Reiniciándolo desde el cliente, el cliente
        # muere antes de escribir la marca, la tarea ve la conexión caída y falla aunque el
        # servicio vuelva —y la marca que falta hace reintentar el reinicio en cada pasada,
        # sin llegar nunca—. `desprende` encarga la recarga a systemd (una unidad
        # transitoria, sin cliente que se corte) para que la marca la escriba quien la
        # cumple; el cliente vuelve en cuanto queda encolada y el resultado se comprueba al
        # reconectar. No se hace siempre porque, desprendida, una errata en el nombre de la
        # unidad ya no viaja en el código de salida de la tarea.
        if fichero.get("desprende"):
            recarga = (f"{sin_marca} && systemd-run --collect --quiet -- /bin/sh -c "
                       f"{shlex.quote(recarga)}")
        else:
            recarga = f"{sin_marca} && {recarga}"
        ops.append({
            "cmd": _sh(recarga),
            "effect": (f"releer la configuración de {fichero['restart']}: cambió "
                       f"{fichero['path']}" if not coincide
                       else f"releer la configuración de {fichero['restart']} "
                            "(quedó pendiente de la pasada anterior)"),
        })

    # Los comandos con `creates` son el trabajo de una sola vez (inicializar una
    # base de datos, desplegar un WAR): se ejecutan si su marca no existe y nunca
    # más. Van después de los ficheros y antes de los servicios.
    for comando in configure.get("commands") or []:
        if "creates" in comando:
            if (current.get("commands") or {}).get(comando["creates"]):
                continue
            ops.append({
                "cmd": _sh(comando["run"]),
                "effect": f"comando: {comando['creates']}",
            })
            continue
        # Una credencial se converge por su huella, y la huella cubre las dos cosas
        # que el comando declara: la clave —que viaja por la entrada estándar, nunca
        # en la línea de órdenes— y la línea de órdenes misma, porque su argumento
        # (a quién avisa, qué cuenta toca) es tan estado deseado como la clave. Con
        # sólo la clave, cambiar el argumento en el laboratorio dejaba la marca buena
        # y el comando no se volvía a ejecutar: el mundo se quedaba con el anterior.
        nombre = comando["secret"]
        huella = _huella_de_credencial(comando, _credencial(credenciales or {}, nombre))
        if (current.get("stamps") or {}).get(comando["stamp"]) == huella:
            continue
        # La marca sólo se escribe si el comando salió bien: si falla, el
        # siguiente apply lo vuelve a intentar en vez de dar por hecho un
        # cambio que no ocurrió.
        # El `&&` va en la misma línea que el final del comando: en una línea
        # nueva, `sh` lo lee como principio de instrucción y aborta con
        # «Syntax error: && unexpected».
        script = (comando["run"].rstrip() + " && "
                  f"printf '%s' {shlex.quote(huella)} > {shlex.quote(comando['stamp'])}")
        ops.append({
            "cmd": _sh(script),
            "effect": f"credencial {nombre}",
            "secret": nombre,
        })

    habilitado_ahora = current.get("enabled") or {}
    for service, activo in sorted((configure.get("services") or {}).items()):
        # Arrancar y arrancar-al-iniciar son dos cosas distintas: un servicio
        # activo pero deshabilitado no recibía `enable` y uno parado pero
        # habilitado no recibía `disable`, así que se quedaba mal para siempre.
        # Se comparan las dos.
        quiere_activo = "active" if activo else "inactive"
        tiene_activo = servicios_ahora.get(service, "unknown")
        quiere_arranque = "enabled" if activo else "disabled"
        tiene_arranque = habilitado_ahora.get(service, "unknown")
        # Una unidad que no existe no está habilitada: `systemctl is-enabled` la llama
        # `not-found` (medido en Debian 13). Sin esto, apagar un servicio que no llegó a
        # instalarse —el agente de la vista, en un nodo que lo declara `enabled: false` y
        # nunca lo tuvo— generaba un `systemctl disable --now` que sale con error por
        # apagar lo que no está. Se compara por lo que significa, no por cómo se llama;
        # encenderlo sigue pidiendo la unidad, y ahí el error sí se dice.
        if tiene_arranque == "not-found":
            tiene_arranque = "disabled"
        if tiene_activo == quiere_activo and tiene_arranque == quiere_arranque:
            continue
        # `restart` y no `start`: un servicio que ya está en bucle de reinicio por
        # una configuración mala no vuelve a leerla con un `start`; con `restart`
        # sí, y es lo que hace que la convergencia se note.
        comando = _sh(
            f"systemctl enable {service} && systemctl restart {service}" if activo
            else f"systemctl disable --now {service}"
        )
        ops.append({"cmd": comando,
                    "effect": f"servicio {service} {'al alta' if activo else 'de baja'}",
                    "check": ["systemctl", "is-active", service],
                    "want": quiere_activo})

    identidad = node["name"]
    if identidad and identidad != current.get("hostname"):
        ops.append({"cmd": ["hostnamectl", "set-hostname", identidad],
                    "effect": f"nombre del equipo -> {identidad}"})
    return ops


def recargas_desprendidas(node: dict) -> list[dict]:
    """Las recargas que hay que confirmar reentrando: las que el cliente no puede ver.

    Un fichero con `desprende` encarga su recarga a systemd y el cliente vuelve antes de
    que termine: la única señal de que la unidad releyó su configuración es la marca que
    escribe quien la cumple. Se devuelve, por cada una, la marca que hay que esperar y la
    huella que debe llevar —la del contenido declarado—, para que quien la pidió vuelva a
    entrar a comprobarla. Sin esta comprobación, un `try-restart` que falló deja el
    servicio con la configuración vieja y el apply anuncia un sitio listo que no lo está.
    """
    recargas = []
    for fichero in (node.get("configure") or {}).get("files") or []:
        if fichero.get("restart") and fichero.get("desprende"):
            recargas.append({
                "ruta": fichero["path"],
                "marca": _marca_recarga(fichero["path"]),
                "huella": _sha256(fichero["content"]),
            })
    return recargas


def espera_recarga_cmd(recarga: dict, intentos: int = 15, espera: int = 2) -> list:
    """El sondeo de una recarga desprendida: la marca, hasta que la escriba quien la cumple.

    Con tope —un número de intentos y una espera entre ellos— y con un `exit` que dice si
    apareció. El tope va dentro del script porque `until` no es válido sobre un
    `include_tasks` (medido): el `systemd-run` que lanzó la recarga ya devolvió el control,
    así que la única señal de que terminó es la marca, y un tope agotado es un fallo, no un
    verde.
    """
    return _sh(
        f"for i in $(seq 1 {int(intentos)}); do "
        f"[ \"$(cat {shlex.quote(recarga['marca'])} 2>/dev/null)\" = {shlex.quote(recarga['huella'])} ] "
        f"&& exit 0; sleep {int(espera)}; done; exit 1"
    )


# ---------------------------------------------------------------------------
# Las rutas hacia las redes del laboratorio
# ---------------------------------------------------------------------------

def _en_mis_espacios(red, espacios: list) -> bool:
    """¿Esa ruta cae dentro de un espacio que este laboratorio declara?

    Es la frontera: dentro se quita lo que sobra, fuera no se entra. Así la ruta
    por defecto y la de la red de gestión —que también están en la tabla— no se
    tocan, y las de otro laboratorio tampoco.
    """
    return any(red.subnet_of(ipaddress.ip_network(e, strict=False)) for e in espacios or [])


def _salto(entrada: dict) -> str:
    """El salto de una entrada tal y como lo nombra `ip route del`.

    El mismo salto con otra métrica son dos entradas distintas de la tabla, así que hay
    que decir cuál se retira: `ip route del <prefijo>` a secas se lleva la primera que
    encaje, que puede no ser la que se quiere quitar. La métrica por defecto no se
    nombra —viene sin ella—, y nombrarla apuntaría a otra entrada.
    """
    salto = f"via {entrada['gateway']}"
    if entrada.get("metric") not in (None, 0):
        salto += f" metric {entrada['metric']}"
    return salto


def rutas_ops(actuales: list, deseadas: list, espacios: list) -> list[dict]:
    """La diferencia entre las rutas declaradas y las que tiene el invitado de gestión.

    `actuales` es la tabla real (`ip -4 -j route show`); `deseadas`, las que derivó
    el plan (una por espacio, con el router del laboratorio como salto); `espacios`,
    la frontera declarada. Cada operación lleva su comando y su efecto legible: si no
    hay diferencia, no hay operación y el segundo apply no escribe nada.
    """
    ops: list[dict] = []
    ahora: dict = {}
    for ruta in actuales or []:
        destino = ruta.get("dst") or ruta.get("destination")
        if not destino or destino == "default":
            continue
        red = ipaddress.ip_network(destino, strict=False)
        if not _en_mis_espacios(red, espacios):
            continue
        # Una lista, no un valor: dos rutas al mismo prefijo con métricas distintas son
        # dos entradas de la tabla, y quedarse con una dejaba la otra sin retirar —el
        # `del` se emitía una sola vez y la sobrante se quedaba dentro del espacio para
        # siempre—. La métrica es lo que las distingue, así que se conserva.
        ahora.setdefault(red, []).append({"gateway": ruta.get("gateway"),
                                          "metric": ruta.get("metric")})

    declaradas = {}
    for deseada in deseadas or []:
        red = ipaddress.ip_network(deseada["space"], strict=False)
        declaradas[red] = deseada
        entradas = ahora.get(red, [])
        mia = any(entrada["gateway"] == deseada["via"] for entrada in entradas)
        # Sólo un salto compite con el nuestro: una ruta conectada —sin salto— no es un
        # salto que retirar, y quitarla se llevaría por delante una interfaz.
        ajenas = [e for e in entradas if e["gateway"] and e["gateway"] != deseada["via"]]
        if mia and not ajenas:
            continue
        # Que la nuestra esté puesta no basta: con otra entrada del mismo prefijo el
        # tráfico no sale necesariamente por ella —`ip route` se queda con la de menos
        # métrica y, a métricas iguales, reparte el tráfico entre las dos—. El salto que
        # sobra es lo que se retira, y retirarlo es lo que deja a la declarada mandando
        # de verdad. Se retira antes de poner la nuestra: si no, la tabla se queda con
        # las dos y el problema vuelve a esconderse.
        for entrada in ajenas:
            ops.append({
                "cmd": _sh(f"ip route del {red} {_salto(entrada)}"),
                "effect": (f"retirar el salto {entrada['gateway']} de {red}: el "
                           f"laboratorio declara {deseada['via']}"),
            })
        if not mia:
            # `replace` y no `add`: una ruta que ya existe con otro salto no se puede
            # añadir, y el salto viejo —un router que ya no está— es justo lo que hay
            # que corregir.
            verbo = "replace" if red in ahora else "add"
            ops.append({
                "cmd": _sh(f"ip route {verbo} {red} via {deseada['via']}"),
                "effect": f"ruta {red} -> {deseada['via']} ({deseada['role']})",
            })

    for red in sorted(ahora):
        if red in declaradas:
            continue
        # Una retirada por entrada: `ip route del <prefijo>` quita una de las que
        # encajan en el prefijo, así que hacen falta tantas órdenes como entradas haya.
        for _entrada in ahora[red]:
            ops.append({
                "cmd": _sh(f"ip route del {red}"),
                "effect": f"retirar la ruta {red}: el laboratorio ya no la declara",
            })
    return ops


def cruce_cmd(ruta: dict, intentos: int = 15, espera: int = 2) -> list:
    """El sondeo del cruce: se pregunta por la pata del router dentro del espacio.

    Con tope —un número de intentos y una espera entre ellos— y con un `exit` que
    dice si respondió. El tope va dentro del script porque `until` no es válido
    sobre un `include_tasks` (medido): no se espera a ciegas, y el silencio no se
    da por bueno.
    """
    return _sh(
        f"for i in $(seq 1 {int(intentos)}); do "
        f"ping -c1 -W1 {shlex.quote(ruta['prueba'])} >/dev/null 2>&1 && exit 0; "
        f"sleep {int(espera)}; done; exit 1"
    )


# ---------------------------------------------------------------------------
# La quinta vía: registrar los equipos en lo que observa el sitio (NetXMS)
# ---------------------------------------------------------------------------
#
# El API del servicio de gestión escucha **dentro** de su invitado, y el túnel del
# motor aterriza ahí: por eso se llama con `curl` desde dentro y por la puerta de
# siempre (`interior_ssh.yml`), no desde el nodo de control.
#
# Nada viaja en la línea de órdenes donde lo vería `ps`: el testigo de la sesión va
# en la **primera línea de la entrada estándar** y el cuerpo —que lleva la clave del
# equipo— detrás. Cada llamada se lleva su testigo, así que no queda ningún fichero
# de sesión en el invitado que haya que limpiar.
#
# Medido contra NetXMS 7.0.4 (la última publicada): el login devuelve un testigo; la
# búsqueda por IP no trae las credenciales (hay que pedir la ficha del objeto); y las
# credenciales SSH **sólo se aceptan al crear el equipo** —un `PATCH` con ellas
# responde 200 y no toca la base—, que es lo que hace que un equipo ya registrado con
# otras credenciales no se pueda corregir por el API y se diga en voz alta.

NETXMS_PUERTO_SSH = 22
# El tope de tiempo de cada llamada al API: sin él, un servicio que escucha pero no
# contesta deja el `curl` colgado y el `apply` con él. Un fallo se dice en vez de
# esperar a ciegas. El tope de consulta se nombra aparte porque la espera del agente lo
# usa también como **techo por vuelta**: una consulta que no responde no puede comerse la
# espera entera, o el bucle no volvería a mirar aunque el agente hubiera aparecido.
NETXMS_CONECTA_TOPE = 10
NETXMS_CONSULTA_TOPE = 60
NETXMS_TOPE = f"--connect-timeout {NETXMS_CONECTA_TOPE} --max-time {NETXMS_CONSULTA_TOPE}"

# El guion comprueba cada petición. Una lectura que no llega —o que no trae el estado— para
# en vez de escribir sobre lo que no ha leído, y una escritura rechazada también: `cambio=1`
# va después del `PATCH` que respondió, porque declararlo tras uno fallido deja a `apply`
# diciendo «actualizada» de una boca que sigue como estaba. La tubería de la lectura no
# puede esconder el fallo del `curl`: la respuesta se recoge primero y se mira su estado.
PLANTILLA_ESPERA = """IFS= read -r t
cambio=0
for id in __IDS__; do
  exec 3<<EOF
Authorization: Bearer $t
EOF
  respuesta=$(curl -sS __TOPE__ --fail-with-body -H @/dev/fd/3 \
    "__API__/objects/$id") || {
    echo "boca $id: no se pudo leer su estado" >&2
    exit 1
  }
  ahora=$(printf '%s' "$respuesta" | tr -d ' \n' \
    | grep -o '"expectedState":[0-9]*' | cut -d: -f2)
  if [ -z "$ahora" ]; then
    echo "boca $id: la lectura no trae su estado esperado" >&2
    exit 1
  fi
  if [ "$ahora" != "0" ]; then
    exec 3<<EOF
Authorization: Bearer $t
EOF
    curl -sS __TOPE__ --fail-with-body -X PATCH -H @/dev/fd/3 \
      -H 'Content-Type: application/json' -d '{"expectedState":0}' \
      "__API__/objects/$id" >/dev/null || {
      echo "boca $id: no se pudo escribir su estado esperado" >&2
      exit 1
    }
    cambio=1
  fi
done
echo "bocas: $cambio"
if [ "$cambio" = "1" ]; then echo CAMBIO:1; fi
"""
# Las rutas del API que el motor usa, en un solo sitio: son la parte del motor que
# sabe cómo se llama esto por dentro. Cambiar de versión del servicio se toca aquí.
NETXMS_RUTA_LOGIN = "/login"
NETXMS_RUTA_CENSO = "/objects/search"
NETXMS_RUTA_FICHAS = "/objects/details"
# El tope de objetos por petición de `/objects/details`: por encima de él la vista rechaza
# la llamada entera, así que la lectura se hace por tandas de este tamaño y se reúnen las
# respuestas (`netxms_fichas_tandas`). El número es del API, no del laboratorio.
NETXMS_FICHAS_TOPE = 500
NETXMS_RUTA_CREAR = "/objects"

# El grupo SNMP de un equipo: `GET`/`PATCH /objects/{id}/snmp`, una ruta por equipo —el
# API no tiene ninguna que escriba el grupo de varios de una vez—. Es el único sitio por
# el que se le dice a la vista **con qué identidad** sondea un equipo: las credenciales
# SSH de la ficha común sólo se aceptan al crear, pero las de SNMP sí se corrigen después
# (medido: `PATCH` 200 y el grupo cambia).
NETXMS_RUTA_SNMP = "/objects/{}/snmp"

# La tabla de reenvío del puente (FDB) es lo que hace que la vista vea la capa 2 cuando el
# equipo no publica LLDP —el de MikroTik no lo lee bien, y hay hilos en el foro del servicio
# que lo cuentan (ADR 0019)—. La vista marca con qué lo supo en cada interfaz
# (`peerDiscoveryProtocol`): este número es «tabla de reenvío» (medido en la instalación, el
# texto que lo acompañaba era «FDB»). El motor no decide con el número: sólo dice con qué lo
# supo la vista.
NETXMS_PROTOCOLO_FDB = 1
NETXMS_PROTOCOLO_NOMBRES = {1: "FDB"}

# Cómo se llama el cifrado en cada sistema. El entorno declara la identidad en el idioma
# de RouterOS —donde `AES` es AES-128— y la vista la escribe a la suya: medido contra la
# instalación (`libnxsnmp`, `s_snmpPrivMethodNames`), admite `NONE|DES|AES-128|AES-192|
# AES-256`, así que `AES` a secas le contesta 400 y hay que traducirlo aquí. Los métodos
# de autenticación se llaman igual en los dos (MD5, SHA1, SHA256, SHA512), y la vista
# admite además SHA224 y SHA384, que RouterOS no sabe.
NETXMS_CIFRADO_DESDE_ROUTEROS = {"DES": "DES", "AES": "AES-128"}


def netxms_login_cmd(api: str) -> list:
    """El login: el único que no lleva testigo. El cuerpo entra por la entrada estándar.

    Con tope de tiempo: sin él, un servicio que escucha pero no contesta deja el
    `curl` colgado para siempre y el `apply` con él. Un fallo se dice en vez de
    esperar a ciegas.
    """
    return _sh(f"curl -sS {NETXMS_TOPE} -X POST -H 'Content-Type: application/json' "
               f"-d @- {api}{NETXMS_RUTA_LOGIN}")


def netxms_login_cuerpo(usuario: str, clave: str) -> str:
    """El cuerpo del login, en JSON y sin escapar a mano."""
    return json.dumps({"username": usuario, "password": clave})


def netxms_cmd(api: str, ruta: str, metodo: str = "POST") -> list:
    """Una llamada con testigo: el testigo en la primera línea de la entrada, y el cuerpo detrás.

    El testigo no se guarda en ningún fichero del invitado —cada llamada se lleva el
    suyo— y ni él ni el cuerpo aparecen en la línea de órdenes, donde los vería `ps`.
    """
    return _sh(
        # El testigo se lee de la entrada y se entrega a `curl` por una cabecera
        # leída de un descriptor (`-H @/dev/fd/3`): así no se expande en la línea
        # de órdenes y `ps` no lo ve. `--fail-with-body` hace fallar un 4xx/5xx en
        # vez de darlo por bueno: un alta rechazada no puede parecer correcta.
        "IFS= read -r t; exec 3<<EOF\n"
        "Authorization: Bearer $t\n"
        "EOF\n"
        f"curl -sS {NETXMS_TOPE} --fail-with-body -X {metodo} -H @/dev/fd/3 "
        f"-H 'Content-Type: application/json' -d @- {api}{ruta}"
    )


def netxms_objeto_cmd(api: str, id_objeto) -> list:
    """Leer un objeto entero —el mapa y sus banderas— sin cuerpo: sólo el testigo.

    El testigo entra igual que en las demás llamadas: por la entrada y al descriptor 3,
    para que no se vea en la línea de órdenes.
    """
    return _sh(
        "IFS= read -r t; exec 3<<EOF\n"
        "Authorization: Bearer $t\n"
        "EOF\n"
        f"curl -sS {NETXMS_TOPE} --fail-with-body -X GET -H @/dev/fd/3 "
        f"{api}/objects/{int(id_objeto)}"
    )


def netxms_borrar_cmd(api: str, id_objeto) -> list:
    """Retirar de la vista un equipo que apunta a una máquina que ya no es la suya.

    El API de esta versión **no deja corregir** la dirección de un equipo: ni `PUT` ni
    `PATCH` la cambian (medido: contestan 200 y la ficha sigue igual). Lo único que
    funciona es retirarlo y volver a darlo de alta con la dirección buena.
    """
    return netxms_cmd(api, f"/objects/{int(id_objeto)}", metodo="DELETE")


def netxms_censo_cmd(api: str) -> list:
    """El censo de equipos de la vista."""
    return netxms_cmd(api, NETXMS_RUTA_CENSO)


def netxms_censo_cuerpo() -> str:
    """Sólo los equipos: lo que el motor registra son equipos, no subredes ni mapas."""
    return json.dumps({"class": ["Node"]})


def netxms_subredes_cmd(api: str) -> list:
    """El censo de subredes de la vista.

    Es la misma ruta que el censo de equipos —el buscador filtra por clase—, y trae
    el comentario de cada objeto: la subred se puede marcar y reconocer sin pedir su
    ficha, que además arrastraría credenciales que una subred no tiene.
    """
    return netxms_cmd(api, NETXMS_RUTA_CENSO)


def netxms_subredes_cuerpo() -> str:
    return json.dumps({"class": [NETXMS_CLASE_SUBRED]})


def netxms_marca_cmd(api: str, id_objeto) -> list:
    """Escribir en un objeto la marca de propiedad del laboratorio.

    `PATCH` de fusión: sólo se manda el comentario, y la vista conserva lo demás.
    Medido contra la instalación: una `Subnet` acepta el `PATCH` de `comments` (200)
    y devuelve el valor al leerla; el comentario es, por tanto, la marca que mañana
    demuestra quién la creó.
    """
    return netxms_cmd(api, f"/objects/{int(id_objeto)}", metodo="PATCH")


def netxms_marca_cuerpo(comentario: str) -> str:
    return json.dumps({"comments": comentario})


def netxms_fichas_cmd(api: str) -> list:
    """Las fichas de los equipos que ya están, de una vez."""
    return netxms_cmd(api, NETXMS_RUTA_FICHAS)


def netxms_fichas_cuerpo(ids: list) -> str:
    return json.dumps({"ids": [int(i) for i in ids or []]})


def netxms_fichas_tandas(ids: list | None) -> list[list[int]]:
    """Los identificadores partidos en tandas que el API admite de una vez.

    `/objects/details` da la ficha de **hasta 500 objetos por petición** (medido, ADR 0003):
    por encima de ese tope la llamada falla entera, y sin las fichas no hay marca que leer
    —ni el `apply` sabe qué subred ya lleva la suya, ni el `destroy` distingue «de otro» de
    «sin marca»—. Por eso la lectura se parte en tandas y se reúnen las respuestas: el
    laboratorio es el mismo con dos subredes que con seiscientas, así que el tamaño del
    sitio no puede decidir si el motor ve lo que ya está.

    El orden se conserva y un identificador repetido se pide una sola vez: una ficha es una
    ficha, y un duplicado gastaría sitio de la tanda. La lista vacía da cero tandas, que es
    lo que hace que no se gaste ninguna llamada cuando no hay nada que leer.
    """
    vistas: set[int] = set()
    limpios: list[int] = []
    for id_objeto in ids or []:
        numero = int(id_objeto)
        if numero in vistas:
            continue
        vistas.add(numero)
        limpios.append(numero)
    return [limpios[i:i + NETXMS_FICHAS_TOPE]
            for i in range(0, len(limpios), NETXMS_FICHAS_TOPE)]


def netxms_interfaces_cmd(api: str) -> list:
    """Las interfaces que la vista conoce, todas de una vez.

    La vista las cuelga de su equipo —son sus hijos—, pero el censo no dice de quién es
    cada una: por eso se leen aparte, y se cruzan con la ficha de cada equipo, que sí trae
    la lista de sus hijos. Son dos lecturas que ya se hacen, no una nueva.
    """
    return netxms_cmd(api, NETXMS_RUTA_CENSO)


def netxms_interfaces_cuerpo() -> str:
    """Sólo las interfaces: los cables del mapa se atan a ellas."""
    return json.dumps({"class": [NETXMS_CLASE_INTERFAZ]})


def netxms_crear_cmd(api: str) -> list:
    """Dar de alta un equipo con sus credenciales."""
    return netxms_cmd(api, NETXMS_RUTA_CREAR)


def netxms_snmp_cmd(api: str, id_objeto) -> list:
    """Escribir con qué identidad sondea la vista a un equipo (su grupo SNMP)."""
    return netxms_cmd(api, NETXMS_RUTA_SNMP.format(int(id_objeto)), metodo="PATCH")


def netxms_imagen_cmd(api: str, id_objeto) -> list:
    """Decirle a la vista con qué imagen dibuja a un equipo (su `mapImage`).

    Es un `PATCH` del propio objeto: la imagen no viaja en el mapa —el mapa sólo pide el
    icono de cada objeto— sino que se guarda en el objeto, y de ahí la lee la vista (ver
    `netxms_icono_de`). El API de esta versión acepta el `mapImage` en un `PATCH` del
    objeto, igual que el grupo SNMP de al lado.
    """
    return netxms_cmd(api, f"/objects/{int(id_objeto)}", metodo="PATCH")



# La configuración del propio servicio de la vista: `GET`/`PUT /server-config/{nombre}`. No es
# un objeto del inventario sino una variable del servicio, y el API las trata como al resto: una
# lectura y una escritura por nombre. Medido en la instalación: la lectura devuelve, además del
# valor, si el cambio exige reiniciar el servicio (`needServerRestart`), así que el motor no
# adivina cuándo hay que reiniciar — se lo pregunta a quien lo sabe.
NETXMS_RUTA_CONFIGS = "/server-config"
NETXMS_RUTA_CONFIG = "/server-config/{}"

# Cómo se llama en el servicio lo que enciende la escucha de registros y dónde escucha. Los
# nombres son suyos, no del motor: cambiarlos es cambiar de versión de la vista.
NETXMS_REGISTRO_ESCUCHA = "Syslog.EnableListener"
NETXMS_REGISTRO_PUERTO = "Syslog.ListenPort"


def netxms_configs_cmd(api: str) -> list:
    """Todas las variables de configuración visibles del servicio, de una vez.

    Una sola lectura en vez de una por variable: el servicio las devuelve juntas y el motor
    decide con esa foto si hay algo que escribir. Sin cuerpo —es una lectura—, y con el
    testigo por el descriptor de siempre para que no se vea en la línea de órdenes.
    """
    return _sh(
        "IFS= read -r t; exec 3<<EOF\n"
        "Authorization: Bearer $t\n"
        "EOF\n"
        f"curl -sS {NETXMS_TOPE} --fail-with-body -X GET -H @/dev/fd/3 "
        f"{api}{NETXMS_RUTA_CONFIGS}"
    )


def netxms_config_cmd(api: str, nombre: str) -> list:
    """Escribir una variable de configuración del servicio; el valor va en el cuerpo."""
    return netxms_cmd(api, NETXMS_RUTA_CONFIG.format(nombre), metodo="PUT")


# --- la vista se configura por su API ---------------------------------------
# Una línea de un equipo no es una alarma: para eso hacen falta una plantilla de evento, una
# regla del parser de syslog, una regla de la política de proceso de eventos y —si hay que
# avisar al móvil— un canal de notificación y una acción. Todo eso lo expone el API del
# servicio (`/v1/event-templates`, `/v1/log-parsers/...`, `/v1/event-processing-policy/...`,
# `/v1/notification-channels`, `/v1/server-actions`), así que el motor lo escribe por ahí:
# parar el servidor para tocar su base nunca fue necesario, y dejaba el aviso a merced de
# una parada que se corta a medias.
NETXMS_RUTA_PLANTILLAS = "/event-templates"
NETXMS_RUTA_PARSER_SYSLOG = "/log-parsers/syslog"
NETXMS_RUTA_CADENA = "/event-processing-policy/chains/0"
NETXMS_RUTA_CANALES = "/notification-channels"
NETXMS_RUTA_ACCIONES = "/server-actions"

NETXMS_EVENTO = "NETLABS_FIREWALL_DROP"
# El mensaje se compone de los campos de la línea, no de la línea entera: quien lo lee en
# el móvil quiere saber **qué regla** lo tiró y de dónde a dónde iba, y el resto —la MAC, el
# estado de la conexión— viene detrás sin estorbar. %1 es el nombre de la regla, que el
# equipo escribe en cada línea desde que el motor le pone `log-prefix`.
NETXMS_EVENTO_MENSAJE = ("Rechazo del cortafuegos [%1] \u00b7 %2 %3 \u2192 %4 \u00b7 "
                        "%7 %8 \u00b7 %9 B \u00b7 %6 \u00b7 %5")
NETXMS_EVENTO_DESCRIPCION = (
    "Generado por el motor netlabs cuando un equipo de red cuenta un rechazo (topic "
    "firewall). Parámetros: 1 el nombre de la regla, 2 la cadena, 3 y 4 las bocas de "
    "entrada y salida, 5 el estado de la conexión, 6 la MAC de origen, 7 el protocolo, "
    "8 las direcciones —con sus puertos— y 9 el tamaño en bytes.")
# El código del evento lo asigna el servicio al dar la plantilla de alta —no se elige—, así
# que la regla de la política toma el que devuelve la lectura, nunca un número escrito aquí.
NETXMS_CANAL = "netlabs-telegram"
NETXMS_CANAL_DESCRIPCION = "netlabs — avisos al móvil"
NETXMS_ACCION = "netlabs-avisa-telegram"
NETXMS_ACCION_MENSAJE = "%n — %m"
NETXMS_ALARMA_MENSAJE = "%m"
NETXMS_ALARMA_CLAVE = "NETLABS_FW_%i"
NETXMS_ALARMA_SEVERIDAD = 0
NETXMS_SNOOZE = "900"
NETXMS_BLOQUEO = "netlabs_fw_%i"
# Los guids van escritos para que una instalación que ya los tiene se reconozca a sí misma en
# vez de crear un gemelo: son la identidad de estas dos reglas, no un número derivable.
NETXMS_GUID_PARSER = "c234b253-9e0f-5d3a-aac1-1054e8692b83"
NETXMS_GUID_POLITICA = "52b3f2d8-1c4c-50e7-9d47-3ef79ea8b5df"
# La línea de un rechazo, en trozos que se pueden leer por separado. El nombre de la
# regla es opcional: una línea de antes de que el motor pusiera `log-prefix` no lo
# trae, y entonces el mensaje lo enseña vacío en vez de mentir con otro nombre.
NETXMS_PARSER_MATCH = (
    r"^firewall,info\s+(?:(\S+)\s+)?(input|forward|output):\s+"
    r"in:(\S+)\s+out:(.+?),\s+connection-state:(\S+?),?\s+"
    r"(?:src-mac\s+(\S+?),\s+)?proto\s+(.+?),\s+(\S+),\s+len\s+(\d+)$")
NETXMS_PARSER_FACILITY = 1
NETXMS_POLITICA_FLAGS = 7944


def _netxms_op(api: str, ruta: str, metodo: str, cuerpo, efecto: str) -> dict:
    """Una escritura del plan: el comando que la hace, el cuerpo que viaja y qué es."""
    return {
        "cmd": netxms_cmd(api, ruta, metodo),
        "metodo": metodo,
        "ruta": ruta,
        "cuerpo": json.dumps(cuerpo, ensure_ascii=False),
        "effect": efecto,
    }


def _sin_sangria(texto: str) -> str:
    """El texto sin los tabuladores de delante de cada línea: para comparar, no para escribir."""
    return "\n".join(linea.strip() for linea in texto.splitlines())


def _regla_del_parser(contenido: str) -> str:
    """El XML del parser con la regla de netlabs dentro, si no estaba.

    Se inserta antes de `</rules>`, que es donde el propio fichero cierra su lista: ni al
    principio ni al final, y sin reescribir lo que ya hay. Si el documento no tiene esa forma,
    se para en vez de escribir un XML a medias que el servicio rechazaría al arrancar.
    """
    regla = (
        f'<rule guid="{NETXMS_GUID_PARSER}" name="netlabs — rechazo del cortafuegos">\n'
        f'\t<match repeatInterval="0" reset="false">{NETXMS_PARSER_MATCH}</match>\n'
        f"\t<event>{NETXMS_EVENTO}</event>\n"
        f"\t<facility>{NETXMS_PARSER_FACILITY}</facility>\n"
        '\t<agentAction action="" />\n'
        "</rule>")
    # La regla se busca por su guid —es la marca del motor— y se cambia por la que diga el
    # motor: sin esto, cambiar la expresión no cambiaba nada en una instalación que ya la
    # tenía, y el motor habría dicho «en verde» sobre una regla vieja.
    sangrada = "\t\t" + regla.replace("\n", "\n\t\t") + "\n"
    ya_esta = re.search(rf'<rule guid="{re.escape(NETXMS_GUID_PARSER)}".*?</rule>', contenido, re.S)
    if ya_esta:
        # Se compara sin contar la sangría: es del fichero, no de la regla, y contarla haría
        # que dos textos iguales parecieran distintos y el motor escribiera en cada pasada.
        if _sin_sangria(ya_esta.group(0)) == _sin_sangria(regla):
            return contenido
        return contenido.replace(ya_esta.group(0), regla, 1)
    if "\t</rules>" not in contenido:
        raise ValueError("el parser de syslog no tiene la forma esperada: no hay </rules>")
    return contenido.replace("\t</rules>", sangrada + "\t</rules>", 1)


def _regla_de_la_politica(codigo_evento: int, id_accion: int) -> dict:
    """La regla de la política tal y como la devuelve el API, para comparar y para escribir."""
    return {
        "guid": NETXMS_GUID_POLITICA,
        "chainCalls": [],
        "sources": [],
        "sourceExclusions": [],
        "events": [int(codigo_evento)],
        "timeFrames": [],
        "actions": ([{
            "id": int(id_accion),
            "timerDelay": "0",
            "timerKey": "",
            "blockingTimerKey": NETXMS_BLOQUEO,
            "snoozeTime": NETXMS_SNOOZE,
            "active": True,
        }] if id_accion else []),
        "timerCancellations": [],
        "comments": "netlabs — rechazo del cortafuegos",
        "downtimeTag": "",
        "filterScript": "",
        "actionScript": "",
        "rootCauseAnalysisScript": "",
        "alarmCategories": [],
        "alarmCategoryScript": "",
        "pstorageSetActions": {},
        "pstorageDeleteActions": [],
        "customAttributeSetActions": {},
        "customAttributeDeleteActions": [],
        "aiAgentInstructions": "",
        "flags": NETXMS_POLITICA_FLAGS,
        "alarmSeverity": NETXMS_ALARMA_SEVERIDAD,
        "alarmMessage": NETXMS_ALARMA_MENSAJE,
        "alarmImpact": "",
        "alarmKey": NETXMS_ALARMA_CLAVE,
        "alarmTimeout": 0,
        "alarmTimeoutEvent": 43,
        "incidentDelay": 0,
        "incidentTitle": "",
        "incidentDescription": "",
        "incidentAIAnalysisDepth": 0,
        "incidentAIPrompt": "",
    }


def _op_del_parser(api: str, parser) -> dict | None:
    """La escritura de la regla del parser, o nada si ya dice lo que el motor quiere.

    Se compara el contenido entero: cambiar la expresión con la que se lee una línea es
    cambiar la regla, y dejarla puesta por estar «ya presente» hacía que el motor dijera
    en verde sobre una regla vieja —el fallo que tuvo esta pieza—.
    """
    contenido = (parser or {}).get("content") or ""
    nuevo = _regla_del_parser(contenido)
    if nuevo == contenido:
        return None
    return _netxms_op(api, NETXMS_RUTA_PARSER_SYSLOG, "PUT", {"content": nuevo},
                      "la regla del parser que convierte la línea en evento")


def netxms_avisos_ops(plantillas, canales, acciones, parser, destinatario: str,
                      token: str, api: str) -> dict:
    """La plantilla del evento, el canal, la acción y la regla del parser: sólo la diferencia.

    Cada pieza se compara con lo que la vista ya tiene y se escribe **por el API** cuando
    falta o cuando no dice lo mismo. El token del bot no se imprime nunca: viaja en el cuerpo
    del canal, que va por la entrada estándar como los demás secretos.
    """
    ops = []
    plantilla = next((p for p in plantillas or [] if p.get("name") == NETXMS_EVENTO), None)
    if plantilla is None:
        ops.append(_netxms_op(api, NETXMS_RUTA_PLANTILLAS, "POST", {
            "name": NETXMS_EVENTO,
            "severity": 0,
            "flags": 1,
            "message": NETXMS_EVENTO_MENSAJE,
            "description": NETXMS_EVENTO_DESCRIPCION,
            "tags": [],
        }, f"la plantilla del evento {NETXMS_EVENTO}"))
    elif (plantilla.get("message") != NETXMS_EVENTO_MENSAJE
          or int(plantilla.get("severity", 0)) != 0):
        ops.append(_netxms_op(api, f"{NETXMS_RUTA_PLANTILLAS}/{int(plantilla['code'])}", "PUT", {
            "name": NETXMS_EVENTO,
            "severity": 0,
            "message": NETXMS_EVENTO_MENSAJE,
            "description": NETXMS_EVENTO_DESCRIPCION,
        }, "la plantilla del evento, que no decía lo mismo"))
    # Sin token en el sitio no hay a quién avisar: se deja la alarma, que no necesita bot, y
    # se dice en el plan en vez de dar de alta un canal que fallaría en cada envío (un token
    # vacío contesta 401 al bot). Un sitio sin móvil sigue teniendo sus alarmas.
    if not token:
        op = _op_del_parser(api, parser)
        if op:
            ops.append(op)
        return {"ops": ops, "efectos": [o["effect"] for o in ops]}
    # El canal va antes que la acción: una acción no puede apuntar a un canal que no existe.
    canal = next((c for c in canales or [] if c.get("name") == NETXMS_CANAL), None)
    configuracion = f"AuthToken={token}"
    if canal is None:
        ops.append(_netxms_op(api, NETXMS_RUTA_CANALES, "POST", {
            "name": NETXMS_CANAL,
            "description": NETXMS_CANAL_DESCRIPCION,
            "driverName": "Telegram",
            "configuration": configuracion,
        }, f"el canal {NETXMS_CANAL}"))
    elif (canal.get("configuration") or "").strip() != configuracion:
        ops.append(_netxms_op(api, f"{NETXMS_RUTA_CANALES}/{NETXMS_CANAL}", "PUT", {
            "configuration": configuracion,
        }, "el token del bot, que cambió"))
    accion = next((a for a in acciones or [] if a.get("name") == NETXMS_ACCION), None)
    if accion is None:
        ops.append(_netxms_op(api, NETXMS_RUTA_ACCIONES, "POST", {
            "name": NETXMS_ACCION,
            "type": 3,
            "recipientAddress": str(destinatario),
            "message": NETXMS_ACCION_MENSAJE,
            "notificationChannelName": NETXMS_CANAL,
        }, f"la acción {NETXMS_ACCION}"))
    else:
        quiere = {
            "type": 3,
            "recipientAddress": str(destinatario),
            "message": NETXMS_ACCION_MENSAJE,
            "notificationChannelName": NETXMS_CANAL,
        }
        tiene = {
            "type": int(accion.get("type", 0)),
            "recipientAddress": str(accion.get("recipientAddress") or ""),
            "message": str(accion.get("message") or ""),
            "notificationChannelName": str(accion.get("notificationChannelName") or ""),
        }
        if tiene != quiere:
            ops.append(_netxms_op(api, f"{NETXMS_RUTA_ACCIONES}/{int(accion['id'])}", "PUT",
                                  quiere, f"la acción {NETXMS_ACCION}, que no decía lo mismo"))
    op = _op_del_parser(api, parser)
    if op:
        ops.append(op)
    return {"ops": ops, "efectos": [o["effect"] for o in ops]}


def netxms_regla_ops(cadena, plantillas, acciones, api: str) -> dict:
    """La regla de la política que eleva el evento a alarma, con su silencio por equipo.

    Se lee la cadena entera y se devuelve **entera** otra vez con nuestra regla dentro: el API
    reemplaza la lista, no la mezcla, así que escribir sólo la nuestra se llevaría por delante
    las demás. Se compara sin `ruleNumber` ni `errors`, que el servicio calcula él.
    """
    plantilla = next((p for p in plantillas or [] if p.get("name") == NETXMS_EVENTO), None)
    accion = next((a for a in acciones or [] if a.get("name") == NETXMS_ACCION), None)
    if plantilla is None:
        # Sin plantilla no hay evento que elevar: la plantilla se da de alta en el mismo apply,
        # y su código sólo se conoce después de leer.
        return {"ops": [], "efectos": [], "esperando": True}
    quiere = _regla_de_la_politica(int(plantilla["code"]),
                                   int(accion["id"]) if accion is not None else 0)
    reglas = list((cadena or {}).get("rules") or [])
    actual = next((r for r in reglas if r.get("guid") == NETXMS_GUID_POLITICA), None)
    if actual is not None:
        # Se comparan sólo los campos que el motor escribe: el servicio añade los suyos
        # (`chainId`, `ruleNumber`, `errors`) y compararlos enteros haría que la regla se
        # reescribiera en cada pasada sin haber cambiado nada.
        if all(actual.get(k) == v for k, v in quiere.items()):
            return {"ops": [], "efectos": [], "esperando": False}
        reglas = [quiere if r.get("guid") == NETXMS_GUID_POLITICA else r for r in reglas]
    else:
        reglas.append(quiere)
    cuerpo = {"version": (cadena or {}).get("version"),
              "rules": [{k: v for k, v in r.items() if k not in ("ruleNumber", "errors")}
                        for r in reglas]}
    return {
        "ops": [_netxms_op(api, NETXMS_RUTA_CADENA + "/rules", "PUT", cuerpo,
                           "la regla de la política que eleva el rechazo a alarma")],
        "efectos": ["la regla de la política que eleva el rechazo a alarma"],
        "esperando": False,
    }


def netxms_registro_puerto(declarado: dict | None) -> int:
    """El puerto en el que la vista escucha los registros: el declarado, o el de fábrica.

    Es la **misma** resolución que usa el emisor (`identity.destino_de_registro`): el puerto
    explícito del sitio manda, y sin él los dos extremos se quedan en el de fábrica. Resolverlo
    aquí a partir de lo que la vista tuviera guardado —como se hacía— dejaba pasar un `apply`
    entero con los equipos mandando a 514 y la escucha en 1514: nada en la vista, y las dos
    mitades convencidas de estar de acuerdo.
    """
    puerto = (declarado or {}).get("puerto")
    return int(puerto) if puerto is not None else REGISTRO_PUERTO_POR_DEFECTO


def netxms_registro_ops(declarado: dict | None, actuales: list | None, api: str,
                        escuchando: bool | None = None) -> dict:
    """Lo que hay que escribir para que la vista recoja los registros como el entorno declara.

    `actuales` es lo que devolvió `GET /server-config` —la lista entera, que es una lectura y no
    una por variable—. `escuchando` es si hay algo escuchando de verdad el puerto declarado, que
    lo mide quien llama (la variable no lo dice). Devuelve `{"ops": [...], "reiniciar": bool}`.

    El reinicio no se adivina: cada variable dice si su cambio lo exige (`needServerRestart`),
    así que sólo se reinicia cuando de verdad se ha escrito algo que lo pide, y nunca por una
    escritura que no cambió nada. Si la variable no aparece en la lectura —no está o no es
    visible—, se da por hecho que el cambio exige reinicio: ante la duda, que el cambio surta
    efecto, porque lo contrario es dejarlo apagado creyendo que está encendido.

    Pero el valor escrito **no es la escucha en pie**, y la vista no tiene ningún campo que diga
    «esto está escrito y todavía no en vigor» —medido: la lectura sólo trae el valor—: una pasada
    que escriba y se corte antes de reiniciar dejaría el valor correcto y la escucha apagada, y la
    siguiente pasada, al ver el valor correcto, no reiniciaría jamás. Por eso, cuando se declaró
    encendida y **no hay nadie escuchando el puerto**, se reinicia aunque no hubiera nada que
    escribir. Sin poder medirlo (`escuchando is None`) no se reinicia: un reinicio a ciegas en cada
    pasada sería peor que el problema.

    Sin declaración no se toca nada: encender una escucha que nadie ha pedido es una decisión del
    entorno, no del motor (ADR 0019). El laboratorio no declara esto —ni sus equipos—: el qué se
    mira es del mundo.
    """
    if not declarado:
        return {"ops": [], "reiniciar": False}
    por_nombre = {v.get("name"): v for v in (actuales or []) if isinstance(v, dict)}
    encender = bool(declarado.get("recoger"))
    deseado = {NETXMS_REGISTRO_ESCUCHA: "1" if encender else "0"}
    if encender or declarado.get("puerto") is not None:
        # El puerto se escribe también cuando el entorno no lo declara: el efectivo es el de
        # fábrica, el mismo al que el plan manda los registros de los equipos. Dejarlo «como
        # esté» era la mitad que faltaba para que un `apply` en verde no dejara una línea.
        deseado[NETXMS_REGISTRO_PUERTO] = str(netxms_registro_puerto(declarado))
    ops: list[dict] = []
    reiniciar = False
    for nombre, valor in deseado.items():
        actual = por_nombre.get(nombre)
        if actual is not None and str(actual.get("value", "")) == valor:
            continue
        if nombre == NETXMS_REGISTRO_ESCUCHA:
            efecto = ("que la vista escuche los registros de los equipos"
                      if valor == "1" else "que la vista deje de escuchar registros de los equipos")
        else:
            efecto = f"que la vista escuche los registros en el puerto {valor}"
        ops.append({"cmd": netxms_config_cmd(api, nombre),
                    "cuerpo": json.dumps({"value": valor}),
                    "effect": efecto})
        # Desconocida o presente: si no se pudo leer, se reinicia por si acaso.
        reiniciar = reiniciar or bool((actual or {}).get("needServerRestart", True))
    # El valor dice lo que está escrito; la escucha dice lo que pasa. Si se declaró encendida y no
    # hay nadie escuchando, falta el reinicio —lo escriba esta pasada o una anterior que se cortó—.
    if encender and escuchando is False:
        reiniciar = True
    return {"ops": ops, "reiniciar": reiniciar}


def netxms_reinicio_cmd() -> list:
    """Reiniciar el servicio de la vista, y decirlo.

    Va por la puerta del invitado (`interior_ssh.yml`) porque no es una llamada a su API sino un
    servicio de dentro. Imprime `CAMBIO:1` para que el motor pueda distinguir «se reinició» de
    «se intentó»: la puerta no da por bueno lo que no puede comprobar.
    """
    return _sh("systemctl restart netxms-server && echo CAMBIO:1")


# El puerto por defecto de cada esquema: el que un cliente HTTP usaría cuando la dirección no lo
# escribe. Sin esto, una dirección válida como `http://127.0.0.1/v1` se quedaría sin puerto que
# leer y el `apply` se pararía, o la espera aceptaría cualquier puerto abierto.
NETXMS_PUERTO_POR_ESQUEMA = {"http": 80, "https": 443}


def netxms_puerto_api(api: str) -> int:
    """El puerto por el que atiende el servicio de gestión, leído de su dirección.

    La dirección del API es la única que sabe por dónde se entra, así que el puerto no se
    escribe a mano: se lee de ella con un analizador de URL, que entiende lo que partir la
    cadena no —una dirección sin puerto (`http://127.0.0.1/v1`) y una IPv6 entre corchetes
    (`http://[::1]:8000/v1`)—. Sin puerto explícito manda el del esquema, que es lo que haría
    un cliente HTTP. Una dirección que el analizador no sepa leer para el `apply` en vez de
    inventarse un puerto, que sería dejar la espera mirando donde nadie escucha.
    """
    partes = urlsplit(api)
    try:
        puerto = partes.port
    except ValueError as exc:
        raise LabError(
            f"la dirección del API de gestión no trae un puerto válido: {api}") from exc
    if puerto is not None:
        return puerto
    return NETXMS_PUERTO_POR_ESQUEMA.get(partes.scheme.lower(), 80)


def netxms_espera_cmd(puerto: int) -> list:
    """El guion que espera a que el servicio vuelva a atender, y sólo entonces lo dice.

    Sondea con un tope en vez de esperar a ciegas, y mira las escuchas TCP filtrando por el
    puerto **entero** —`ss ... sport = :<puerto>`—: una coincidencia parcial (`:80` dentro de
    `:8080`) daría por vuelto un servicio que todavía no atiende, y el `apply` acabaría en
    verde con la vista muerta. El guion viaja entrecomillado entero (ver `_sh`).
    """
    vueltas = " ".join(str(vuelta) for vuelta in range(1, 61))
    return _sh(
        f"for i in {vueltas}; do "
        f"ss -Hltn sport = :{int(puerto)} | grep -q LISTEN && echo LISTO && exit 0; "
        f"sleep 3; done; exit 1"
    )


def _identidad_para_la_vista(identidad: dict | None) -> dict | None:
    """La identidad resuelta del entorno, dicha como la dice la vista.

    Una sola identidad se declara una vez y cada sistema la escribe a su manera: RouterOS
    llama `AES` a lo que la vista llama `AES-128`, y la comunidad de v2c se llama aquí
    `authName` porque para SNMP v1/v2c el nombre de la comunidad **es** el nombre con el
    que se autentica. Sin identidad declarada no hay nada que poner: quien la necesite lo
    dice (el equipo que la encienda lo comprueba en `_snmp_ops`).
    """
    if identidad is None:
        return None
    if identidad["version"] == 2:
        return {"version": "2c", "authName": identidad["comunidad"], "authMethod": "NONE",
                "authPassword": "", "privMethod": "NONE", "privPassword": ""}
    return {
        "version": "3",
        "authName": identidad["usuario"],
        "authMethod": identidad["autenticacion"],
        "authPassword": identidad["clave_autenticacion"],
        "privMethod": NETXMS_CIFRADO_DESDE_ROUTEROS.get(identidad["cifrado"], identidad["cifrado"]),
        "privPassword": identidad["clave_cifrado"],
    }


def _cambios_del_grupo(actual: dict, deseado: dict) -> dict:
    """Los campos del grupo SNMP que hay que escribir, comparando de verdad.

    La vista aplica un `PATCH` de fusión —sólo lo que se le manda— y devuelve las claves al
    leerlas (medido), así que la comparación es real: si ya coinciden, no hay llamada y un
    `apply` repetido no escribe. Se manda la versión siempre que cambie, porque es la que
    elige el modelo de seguridad: un usuario v3 escrito sobre un equipo en v2c se guardaría
    como comunidad, y las claves viajarían en claro sin que nadie se enterara.
    """
    return {clave: valor for clave, valor in deseado.items()
            if str(actual.get(clave, "")) != str(valor)}



def _direccion_de(node: dict) -> str:
    """La dirección con la que la vista conoce a este nodo, o vacío si aún no tiene.

    Un equipo de red se registra por su pata de gestión (`mgmt_address`), que no está
    en su topología. Un nodo final —servidor o puesto— no tiene pata de gestión: se
    registra por la dirección de su única interfaz cuando es estática, o por la que el
    servidor DHCP le reservó. Un `dhcp` sin reserva no es una dirección: no hay nada
    que registrar, y fingir una sería dibujar un nodo que no es.
    """
    if node.get("netxms_address"):
        return str(node["netxms_address"])
    if node.get("reserve"):
        return str(node["reserve"])
    if node.get("mgmt_address"):
        return str(node["mgmt_address"])
    if node.get("type") not in ("server", "workstation"):
        return ""
    for iface in node.get("interfaces") or []:
        direccion = str(iface.get("address") or "").strip()
        if not direccion or direccion == "dhcp":
            continue
        try:
            return str(ipaddress.ip_interface(direccion).ip)
        except ValueError:
            continue
    return ""


def linux_clave(_node: dict, secrets: dict | None = None) -> str:
    """La contraseña de root que el motor deja a los invitados Linux.

    Es una credencial del sitio, no del laboratorio: el laboratorio no lleva
    escritas claves, igual que no lleva la del RouterOS. Sin ella no se puede
    abrir una terminal desde la vista, así que su ausencia es un error y no un
    nodo a medias.
    """
    valor = (secrets or {}).get("linux_clave")
    if not isinstance(valor, str) or not valor:
        raise LabError(
            "no hay `linux_clave` en secrets.yml: es la contraseña con la que se abre "
            "la terminal de los invitados Linux desde la vista"
        )
    return valor


def _la_vista_sondea(node: dict) -> bool:
    """Si la vista mira a este equipo por SNMP: un equipo de red que enciende el área.

    Un puesto no habla SNMP —su salud va por ICMP— y un equipo sin el área no tiene el servicio
    encendido, así que la vista no tiene qué sondear en ninguno de los dos. Sin ninguno, el motor
    no resuelve la identidad de sondeo: no hace falta.
    """
    if node.get("type") in ("server", "workstation"):
        return False
    return bool(((node.get("configure") or {}).get("snmp") or {}).get("enabled"))


# La imagen con la que la vista dibuja un equipo. El mapa **no** la elige: el mapa sólo
# pide el icono de cada objeto, y la vista lo saca del propio objeto (`getMapImage()`) y,
# si el objeto no trae imagen, de la que ella da por la **clase**. Y ahí está el problema
# que esto arregla: un servidor y un puesto de trabajo son los dos un `Node` de Linux, sin
# ninguna capacidad SNMP que los distinga, así que la vista les pone el mismo dibujo; un
# router y un switch sí se separan porque sus capacidades (`isRouter`, `isBridge`) son
# distintas. Fijar la imagen del objeto por el **tipo** del equipo deja de depender de lo
# que la vista adivine y separa un servidor de un puesto aunque sean el mismo nodo genérico.
#
# Los identificadores son los de la biblioteca de imágenes que la vista ya trae —los que
# siembra su administrador de base de datos—, no inventados: un UUID que no exista deja al
# equipo sin dibujar. Y la imagen va en el **objeto**, no en el mapa, porque es de donde la
# vista la lee (`netxms_imagen_cmd`).
NETXMS_ICONO_POR_TIPO = {
    # Un router y un cortafuegos enrutan los dos y la biblioteca no trae un dibujo propio de
    # cortafuegos: comparten el de aparato de red en vez de fingir que hay uno distinto.
    "router": "bacde727-b183-4e6c-8dca-ab024c88b999",
    "firewall": "bacde727-b183-4e6c-8dca-ab024c88b999",
    "switch": "f9105c54-8dcf-483a-b387-b4587dfd3cba",
    "server": "ba6ab507-f62d-4b8f-824c-ca9d46f22375",
    "workstation": "904e7291-ee3f-41b7-8132-2bd29288ecc8",
    "control": "092e4b35-4e7c-42df-b9b7-d5805bfac64e",
}
# Un tipo que no esté en la tabla —uno que se añada mañana— no puede quedarse sin dibujar:
# cae en el nodo genérico, que es la imagen que la vista da a lo que no reconoce.
NETXMS_ICONO_POR_DEFECTO = "904e7291-ee3f-41b7-8132-2bd29288ecc8"

# La biblioteca de imágenes de la vista: es de la instalación, no del laboratorio, y por eso
# se lee cada vez en vez de suponerla. Trae un dibujo por tipo de aparato de red —router,
# switch, servidor, puesto— y **ninguno de cortafuegos**, que es el que un laboratorio de
# zonas necesita para que sus dos cortafuegos se lean como lo que son (ADR 0055).
NETXMS_RUTA_BIBLIOTECA = "/image-library"
NETXMS_ICONO_CORTAFUEGOS = "Cortafuegos"
NETXMS_ACTIVO_CORTAFUEGOS = (pathlib.Path(__file__).resolve().parent.parent
                             / "instalacion" / "cortafuegos.png")
# El dibujo que la vista guardó no se supone: se lee su huella. Sin esto, cambiar el PNG
# del repositorio no cambiaba nada en la vista —el nombre ya estaba y el motor no tocaba
# más—, y el mapa seguía enseñando el dibujo viejo sin que nadie lo dijera (ADR 0055,
# adenda).
NETXMS_RUTA_BIBLIOTECA_DATOS = "/image-library/{guid}/data"


def netxms_biblioteca_huella() -> str:
    """La huella del dibujo que va en el repositorio."""
    return hashlib.sha256(NETXMS_ACTIVO_CORTAFUEGOS.read_bytes()).hexdigest()


def netxms_biblioteca_huella_cmd(api: str, guid: str) -> list:
    """Leer la huella del dibujo que la vista tiene guardado con ese identificador.

    La descarga va a un fichero y **se mira si terminó** antes de calcular la huella. Sin
    eso, un `404`, un `403` o un corte de conexión llegaba igual al `sha256sum` —el estado
    de una tubería es el del último eslabón— y salía la huella del cuerpo del error, que
    no es la del repositorio: el plan lo leía como «el dibujo guardado no es el mío» y
    sustituía el que estaba bien en cada pasada. Sin descarga no hay huella: queda vacía,
    y con la huella vacía el plan no sustituye nada —no saber qué hay no es motivo para
    tocarlo—.
    """
    return _sh(
        "IFS= read -r t; exec 3<<EOF\n"
        "Authorization: Bearer $t\n"
        "EOF\n"
        # El fichero es temporal porque el dibujo es binario: por una variable de shell
        # pasaría mutilado —el shell se come los bytes nulos— y su huella no sería la suya.
        "f=$(mktemp) || exit 0\n"
        f"curl -sS {NETXMS_TOPE} --fail-with-body -o \"$f\" -X GET -H @/dev/fd/3 "
        f"'{api}{NETXMS_RUTA_BIBLIOTECA_DATOS.format(guid=guid)}' "
        "|| { rm -f \"$f\"; exit 0; }\n"
        "h=$(sha256sum \"$f\" | cut -d' ' -f1)\n"
        "rm -f \"$f\"\n"
        "printf '%s\\n' \"$h\""
    )


def netxms_biblioteca_guid(biblioteca: list | None) -> str:
    """El identificador que la vista le dio al dibujo, o vacío si todavía no lo tiene."""
    for imagen in biblioteca or []:
        if str(imagen.get("name") or "") == NETXMS_ICONO_CORTAFUEGOS:
            return str(imagen.get("guid") or "")
    return ""


def netxms_biblioteca_cmd(api: str) -> list:
    """Leer la biblioteca de imágenes de la vista. Sólo el testigo: es una lectura."""
    return _sh(
        "IFS= read -r t; exec 3<<EOF\n"
        "Authorization: Bearer $t\n"
        "EOF\n"
        f"curl -sS {NETXMS_TOPE} --fail-with-body -X GET -H @/dev/fd/3 "
        f"{api}{NETXMS_RUTA_BIBLIOTECA}"
    )


def netxms_biblioteca_poner_cmd(api: str, guid: str = "") -> list:
    """Poner el dibujo del cortafuegos en la biblioteca, o sustituirlo donde ya está.

    El API de esta versión no acepta el PNG en un JSON —medido: contesta 415— sino como
    cuerpo binario con el nombre y la categoría en la ruta. El dibujo va en el repositorio
    y viaja al invitado en el propio guion, para que no dependa de un fichero a mano.

    Con un `guid` la imagen se sustituye **en su sitio** (`PUT /image-library/{guid}`, con
    el PNG como cuerpo): conserva su identificador, y los equipos de los demás
    laboratorios —que llevan ese identificador en su `mapImage`— siguen dibujándose.
    Retirarla y volver a subirla —un segundo alta con el mismo nombre contesta 500— daba
    un identificador nuevo y los dejaba mirando a un dibujo que ya no existía hasta que
    volvieran a pasar por el motor.
    """
    datos = base64.b64encode(NETXMS_ACTIVO_CORTAFUEGOS.read_bytes()).decode("ascii")
    if guid:
        metodo = "PUT"
        ruta = f"'{api}{NETXMS_RUTA_BIBLIOTECA}/{guid}'"
    else:
        metodo = "POST"
        ruta = (f"'{api}{NETXMS_RUTA_BIBLIOTECA}?name={NETXMS_ICONO_CORTAFUEGOS}"
                "&category=Network%20Objects'")
    return _sh(
        "IFS= read -r t; exec 3<<EOF\n"
        "Authorization: Bearer $t\n"
        "EOF\n"
        # El `%s` va solo: con un carácter de más, el texto se decodifica con una cola
        # suelta y el PNG llega truncado sin que nadie lo diga. Y si el base64 falla, se
        # para antes de subir: un fichero a medias en la biblioteca es peor que no tenerlo.
        f"printf '%s' '{datos}' | base64 -d > /tmp/netlabs-cortafuegos.png "
        "|| { echo 'el dibujo no se pudo decodificar: comprueba que base64 este instalado "
        "y que /tmp exista, tenga espacio y se pueda escribir; corrige lo que falte y "
        "vuelve a lanzar el apply' >&2; exit 1; }\n"
        f"curl -sS {NETXMS_TOPE} --fail-with-body -X {metodo} -H @/dev/fd/3 "
        "-H 'Content-Type: image/png' --data-binary @/tmp/netlabs-cortafuegos.png "
        f"{ruta}"
    )


def netxms_biblioteca_ops(biblioteca: list | None, huella_remota: str | None = None) -> dict:
    """Lo que falta en la biblioteca para que el cortafuegos tenga su dibujo.

    Falta de dos maneras y las dos se ven: no hay ninguna imagen con nuestro nombre, o la
    que hay no es el dibujo del repositorio. Lo segundo importa porque el nombre es
    estable y la vista se queda con el PNG que le dieron la primera vez: cambiar el
    dibujo en el repositorio sin esto no cambiaba nada en el mapa, y el mapa seguía
    enseñando el viejo sin decirlo (ADR 0055, adenda). La huella remota no se inventa: si
    no se ha leído —una vista que no deja bajar la imagen— sólo se escribe cuando falta,
    que es lo que se sabía antes.

    Cuando hay que sustituir, `sustituir` lleva el identificador de la imagen que se
    sobrescribe: se cambia **en su sitio**, no se retira. La biblioteca es de toda la
    instalación, y un equipo de otro laboratorio guarda ese identificador en su
    `mapImage`: retirarlo lo dejaba apuntando a un dibujo que ya no existía.
    """
    if not netxms_biblioteca_guid(biblioteca):
        return {
            "escribir": True,
            "sustituir": "",
            "effect": f"poner en la biblioteca de la vista el dibujo «{NETXMS_ICONO_CORTAFUEGOS}»",
        }
    if huella_remota and huella_remota != netxms_biblioteca_huella():
        return {
            "escribir": True,
            "sustituir": netxms_biblioteca_guid(biblioteca),
            "effect": (f"sustituir el dibujo «{NETXMS_ICONO_CORTAFUEGOS}» de la vista: "
                       "el guardado no es el del repositorio"),
        }
    return {
        "escribir": False,
        "sustituir": "",
        "effect": f"poner en la biblioteca de la vista el dibujo «{NETXMS_ICONO_CORTAFUEGOS}»",
    }


def netxms_icono_de(nodo: dict, biblioteca: list | None = None) -> str:
    """La imagen con la que la vista dibuja este equipo.

    Un cortafuegos lleva el dibujo propio si la biblioteca lo tiene (`biblioteca` es la
    lectura de `GET /image-library`); si no está, cae en el del aparato de red, que es lo
    que hacía antes de que existiera: es mejor un router dibujado que ningún dibujo.
    """
    if str(nodo.get("type")) == "firewall":
        for imagen in biblioteca or []:
            if str(imagen.get("name") or "") == NETXMS_ICONO_CORTAFUEGOS:
                return str(imagen.get("guid"))
    return NETXMS_ICONO_POR_TIPO.get(str(nodo.get("type")), NETXMS_ICONO_POR_DEFECTO)


# El agente de la vista en un nodo final Linux (P2, ADR 0019). El paquete lo pone el
# motor —el laboratorio sólo enciende el área—, y quien lo detecta es el **poll de
# configuración** de la vista, cuya cadencia NO se supone: se lee de la propia vista
# (`Objects.ConfigurationPollingInterval`). Medido en la vista real: 3600 s —una hora—,
# no los ~30 s que se creía; con el tope de 300 s que salía de esa creencia, la espera
# agotaba siempre el tope antes de que el sondeo llegara. El tope se **deriva** del
# intervalo leído más un colchón, y agotarlo es un fallo que se dice, no un aviso que se
# tapa. El API de esta versión no tiene sondeo forzado (`POST /objects/{id}/poll/{tipo}`
# responde 404: medido en el P0, ADR 0019), así que lo único que se puede hacer es esperar
# lo que el propio intervalo pide.
NETXMS_SONDEO_INTERVALO = "Objects.ConfigurationPollingInterval"
# El de fábrica del servicio, medido: una hora. Si la lectura no lo trae —una versión que
# no lo exponga—, se espera por el defecto del servicio, que es la única cadencia que
# consta, y no por una cifra inventada.
NETXMS_SONDEO_INTERVALO_POR_DEFECTO = 3600
NETXMS_AGENTE_ESPERA = 15        # cada cuánto se mira si la vista ya lo ve
# El ayudante que suelta la huella del agente cuando la vista se quedó con la vieja. Vive
# en el invitado de gestión, que es el que tiene delante el registro de eventos y el
# servicio que hay que parar para escribir la ficha.
NETXMS_SUELTA_HUELLA = "/usr/local/sbin/netlabs-netxms-suelta-huella"
# El certificado con el que el agente se presenta. Se lee del propio invitado, por el
# camino autenticado del motor (SSH con su clave), porque es el único sitio donde consta
# qué certificado tiene de verdad: la vista sólo guarda el que fijó y el que le ofrecieron.
# Medido el 29-nov-2026 contra los nodos reales de la vista: su columna
# `agent_cert_fingerprint` es el SHA-256 de este fichero en mayúsculas y sin dos puntos,
# que es lo que da `openssl x509 -fingerprint -sha256`.
NETXMS_AGENTE_CERT = "/var/lib/netxms/certificates/listener.crt"
# Los dos estados con los que la vista dice que un equipo está mal: MAJOR y CRITICAL. Un
# nodo con agente que la vista da por bueno no se mira siquiera.
NETXMS_ESTADOS_MALOS = (3, 4)
# El colchón sobre un intervalo: el sondeo tarda un poco en terminar tras su turno, y sin
# él una espera de justo un intervalo podría rendirse en el mismo instante en que la vista
# empieza a mirar. No inventa cadencia: sólo cubre que un sondeo ya disparado acabe.
NETXMS_AGENTE_MARGEN = 60


def netxms_sondeo_intervalo(actuales: list | None) -> int:
    """Cada cuántos segundos sondea la vista la configuración de un objeto.

    No se supone: se lee de la configuración del servicio (`GET /server-config`, la misma
    lectura que hace el motor para la escucha de registros), donde vive como
    `Objects.ConfigurationPollingInterval`. Sin lectura válida se devuelve el defecto del
    servicio, que es la única cadencia que consta.
    """
    for variable in actuales or []:
        if not isinstance(variable, dict) or variable.get("name") != NETXMS_SONDEO_INTERVALO:
            continue
        try:
            return max(1, int(str(variable.get("value"))))
        except (TypeError, ValueError):
            break
    return NETXMS_SONDEO_INTERVALO_POR_DEFECTO


def _la_vista_mira_por_dentro(node: dict) -> bool:
    """Si un nodo final declara el agente de la vista: se le mira por dentro, no por ICMP."""
    if node.get("type") not in ("server", "workstation"):
        return False
    return bool(((node.get("configure") or {}).get("agente") or {}).get("enabled"))


def netxms_agente_nodos(nodes: list[dict]) -> list[dict]:
    """Los nodos del laboratorio que declaran el agente: se les mira por dentro."""
    return [n for n in nodes or [] if _la_vista_mira_por_dentro(n)]


def netxms_agente_cmd(api: str, id_objeto, intervalo: int,
                      espera: int = NETXMS_AGENTE_ESPERA) -> list:
    """Sondear con tope hasta que la vista vea el agente del equipo; agotarlo es fallar.

    Las capacidades de un equipo las detecta el **poll de configuración** de la vista, y
    el API de esta versión no tiene sondeo forzado (`POST /objects/{id}/poll/{tipo}`
    responde 404: medido en el P0, ADR 0019). Así que no se pide un sondeo: se **espera**
    a que la vista lo haya hecho, mirando su ficha hasta que deje de decir que no hay
    agente. El tope sale del intervalo **leído de la vista** (`intervalo`) más un colchón:
    suponerlo corto —se creía que sondaba cada ~30 s cuando sondea cada hora— rendía la
    espera antes que el sondeo. El tope es una **hora límite**: se fija el instante de fin
    y la pausa se recorta a lo que de él quede, y cada consulta al **menor** entre su propio
    tope y lo que reste —una petición aceptada que no responde no se lleva la espera entera,
    porque entonces el bucle no volvería a mirar—, de modo que el tiempo total no supere el
    anunciado. Sale en el instante en que lo ve, y si el tope se agota sale con error —el
    fallo se dice, no se tapa—, que es lo que hace fallar a la tarea que lo ejecuta.
    """
    idn = int(id_objeto)
    segundos_intervalo = max(1, int(intervalo))
    tope = segundos_intervalo + NETXMS_AGENTE_MARGEN
    pausa = max(1, int(espera))
    # El descriptor del testigo se prepara **dentro de cada vuelta**: un heredoc se
    # consume al leerlo —en el `sh` de Debian es una tubería—, así que el que se prepara
    # una sola vez deja a las vueltas siguientes sin `Authorization` y un agente que
    # aparezca después de la primera consulta no se puede comprobar. El testigo se lee
    # una vez de la entrada y viaja por el descriptor, nunca en la línea de órdenes.
    #
    # El tope se cuenta con reloj (`date +%s`), no por número de vueltas: contar vueltas
    # limita las pausas, no el tiempo total, y una API que acepta la conexión pero no
    # responde se lleva su `--max-time` en cada consulta —las 244 vueltas del intervalo de
    # una hora enhebrarían unas cinco horas aunque se anunciaran 3660 s—. Se fija el instante
    # de fin; la pausa se recorta a lo que quede y cada consulta al **menor** entre su propio
    # tope y lo que reste: con sólo el resto, una petición que no responde ocupa toda la
    # espera y el bucle ya no vuelve a consultar aunque el agente hubiera aparecido.
    script = (
        "IFS= read -r t || true\n"
        f"fin=$(( $(date +%s) + {tope} ))\n"
        "while [ \"$(date +%s)\" -lt \"$fin\" ]; do\n"
        "resto=$(( fin - $(date +%s) ))\n"
        "  [ \"$resto\" -lt 1 ] && resto=1\n"
        f"consulta=$(( resto < {NETXMS_CONSULTA_TOPE} ? resto : {NETXMS_CONSULTA_TOPE} ))\n"
        "exec 3<<EOF\n"
        "Authorization: Bearer $t\n"
        "EOF\n"
        f"  if curl -sS --connect-timeout {NETXMS_CONECTA_TOPE} --max-time \"$consulta\" "
        f"--fail-with-body -X GET -H @/dev/fd/3 "
        f"{api}/objects/{idn} | grep -q '\"isNativeAgent\": *true'; then\n"
        "    echo \"la vista sondea el equipo "
        f"{idn} como agente: CPU, memoria, disco y procesos\"\n"
        "    exit 0\n"
        "  fi\n"
        "resto=$(( fin - $(date +%s) ))\n"
        f"pausa={pausa}\n"
        "  [ \"$pausa\" -gt \"$resto\" ] && pausa=$resto\n"
        "  [ \"$pausa\" -lt 1 ] && pausa=1\n"
        "  sleep \"$pausa\"\n"
        "done\n"
        f"echo \"la vista no ha visto el agente del equipo {idn} en "
        f"{tope} s (sondea cada {segundos_intervalo} s)\" >&2\n"
        "exit 1"
    )
    return _sh(script)


def _objetos_por_direccion(encontrados: list | None) -> dict:
    """Nombre → {dirección: id de objeto} de lo que hay hoy en la vista."""
    direccion_de: dict = {}
    for objeto in encontrados or []:
        nombre = str(objeto.get("name") or "").strip()
        if nombre:
            direccion_de.setdefault(nombre, {})[
                str((objeto.get("ipAddress") or {}).get("address") or "")] = objeto.get("id")
    return direccion_de


def _fichas_por_id(detalles: list | None) -> dict:
    """Las fichas leídas, por número de objeto."""
    return {int(d["id"]): d for d in detalles or []
            if isinstance(d, dict) and d.get("id") is not None}


def netxms_huella_nodos(nodes: list[dict], encontrados: list | None,
                        detalles: list | None) -> list[dict]:
    """Los nodos a los que hay que mirarles el certificado del agente en la vista.

    La vista fija (TOFU) la huella del certificado del agente en su primer contacto. Si el
    agente se reinstala —o el invitado se rehace— el certificado es otro, la vista rechaza
    el canal y el equipo se queda en MAJOR con el evento `SYS_AGENT_TLS_CERT_MISMATCH`,
    ciego y **sin que el `apply` se entere**: la ficha sigue diciendo `isNativeAgent`, que
    es lo único que miraba el motor, y así un nodo muerto pasaba por bueno. Pasó el
    29-nov-2026: dos invitados se rehicieron y sus equipos se quedaron ciegos en la vista
    sin que ninguna pasada lo dijera.

    Aquí sólo se decide **a quién mirar**: los nodos finales con agente cuya ficha la vista
    da por mala (`MAJOR` o `CRITICAL`). Se devuelve también su dirección porque el
    certificado que hay que fijar se lee **del propio invitado**, por el camino autenticado
    del motor: la vista guarda el que fijó y el que le ofrecieron, y ninguno de los dos
    sirve para decidir a quién se le acepta. Un nodo sano no produce ninguna entrada.
    """
    direccion_de = _objetos_por_direccion(encontrados)
    leidos = _fichas_por_id(detalles)
    nodos: list[dict] = []
    for node in nodes or []:
        if not _la_vista_mira_por_dentro(node):
            continue
        direccion = _direccion_de(node)
        nombre = str(node.get("name") or node.get("role"))
        id_objeto = (direccion_de.get(nombre) or {}).get(str(direccion))
        if id_objeto is None:
            continue
        ficha = leidos.get(int(id_objeto)) or {}
        if not (ficha.get("capabilities") or {}).get("isNativeAgent"):
            continue
        if int(ficha.get("status") or 0) not in NETXMS_ESTADOS_MALOS:
            continue
        nodos.append({"id": int(id_objeto), "nombre": nombre, "direccion": str(direccion)})
    return nodos


def netxms_huella_cmd() -> list:
    """El guion que lee, dentro del invitado, la huella del certificado de su agente.

    Es la pieza que hace que el cambio de confianza no dependa de quien hable primero: la
    huella que el motor fija es la del certificado que **el invitado** tiene, leída por SSH
    con la clave del motor, y no la que presentó quien provocó el fallo. Si el agente no
    está —o su certificado no existe—, la orden falla y quien la pide lo dice: no se fija
    una huella que no se ha leído.
    """
    return _sh(f"openssl x509 -in {NETXMS_AGENTE_CERT} -noout -fingerprint -sha256"
               " | tr -d : | cut -d= -f2")


def netxms_huella_ops(nodos: list[dict], huellas: dict | None) -> list[dict]:
    """La orden única que **fija** la huella de esos nodos a la del certificado leído.

    `huellas` va por número de objeto (`{"750": "9A5B..."}`), tal y como lo devolvió la
    lectura del invitado. Lo que se escribe es esa huella y no un borrado: soltar la
    fijación deja que la vista acepte al primero que se presente en la dirección del
    equipo, y eso es exactamente lo que un certificado interceptado consigue. Con la
    huella leída del invitado, la vista sólo acepta el certificado que el motor vio dentro
    de la máquina que administra.

    Un nodo sin huella leída se queda fuera de la orden: sin el certificado que el invitado
    tiene de verdad no hay nada que fijar, y adivinarlo no es una opción.

    Los nodos van en **una sola** orden aunque sean varios: el ayudante para y arranca el
    servicio una vez, no una por nodo.
    """
    pares: list[str] = []
    nombres: list[str] = []
    for nodo in nodos or []:
        id_objeto = int(nodo.get("id") or 0)
        huella = str((huellas or {}).get(str(id_objeto)) or "").strip().upper()
        if not id_objeto or not huella:
            continue
        pares.append(f"{id_objeto}:{huella}")
        nombres.append(str(nodo.get("nombre") or id_objeto))
    if not pares:
        return []
    return [{
        "cmd": _sh(NETXMS_SUELTA_HUELLA + " " + " ".join(pares)),
        "effect": ("fijar la huella del agente de " + ", ".join(nombres) +
                   " a la del certificado que tiene su invitado"),
    }]


def netxms_agente_ops(nodes: list[dict], encontrados: list | None, detalles: list | None,
                      api: str, intervalo: int,
                      espera: int = NETXMS_AGENTE_ESPERA) -> list[dict]:
    """Lo que falta para que la vista mire **por dentro** a los nodos finales del laboratorio.

    Un nodo final que declara el agente, ya está en la vista y cuya ficha todavía no dice
    que lo tenga produce una operación: esperar con tope a que el poll de configuración
    lo vea. Uno que ya lo tiene no produce ninguna —el segundo `apply` no escribe—, y uno
    que aún no está registrado tampoco: lo dio de alta esta misma pasada, y su ficha se
    lee en la siguiente, que es cuando el agente del invitado ya existe.
    """
    if not any(_la_vista_mira_por_dentro(n) for n in nodes or []):
        return []
    direccion_de = _objetos_por_direccion(encontrados)
    leidos = _fichas_por_id(detalles)
    ops: list[dict] = []
    for node in nodes or []:
        if not _la_vista_mira_por_dentro(node):
            continue
        direccion = _direccion_de(node)
        nombre = str(node.get("name") or node.get("role"))
        id_objeto = (direccion_de.get(nombre) or {}).get(str(direccion))
        if id_objeto is None:
            continue
        ficha = leidos.get(int(id_objeto)) or {}
        if (ficha.get("capabilities") or {}).get("isNativeAgent"):
            continue
        ops.append({
            "cmd": netxms_agente_cmd(api, id_objeto, intervalo, espera),
            "effect": (f"esperar a que la vista sondee {nombre} ({direccion}) como agente: "
                       "CPU, memoria, disco y procesos"),
        })
    return ops


def netxms_ops(nodes: list[dict], encontrados: list | None, detalles: list | None,
               api: str, secrets: dict | None = None,
               puerto: int = NETXMS_PUERTO_SSH, vivas: list | None = None,
               propias: list | None = None, observabilidad: dict | None = None,
               rehechos: list | None = None, biblioteca: list | None = None) -> dict:
    """Qué equipos del laboratorio faltan en la vista, y cuáles están a medias.

    `encontrados` es el censo que devuelve la búsqueda (resúmenes, sin credenciales);
    `detalles`, las fichas de los que ya están (que sí las traen, y por eso se piden).
    El resultado lleva dos listas: `ops` (lo que hay que escribir) y `pendientes` (lo
    que no se puede arreglar por el API y se dice).

    **La identidad de un equipo en la vista es su nombre, no su dirección.** La
    dirección de gestión se deriva del vmid, y el vmid cambia cuando el invitado se
    rehace: atada a la dirección, cada despliegue daba de alta un equipo nuevo con el
    mismo nombre y el viejo se quedaba apuntando a la máquina de otro —abrir un router
    en la consola llevaba al switch de otra sede—. Por eso se busca por nombre y se comprueba la
    dirección: si el equipo con ese nombre no lleva su dirección, se retira y se vuelve
    a dar de alta. El API de esta versión no deja corregirla (ver `netxms_borrar_cmd`).

    `vivas` son las direcciones que hoy tiene algún invitado del clúster, y `propias` las
    de los invitados de **este** laboratorio. Un equipo con el mismo nombre y una
    dirección viva que no es de este laboratorio es de **otro** laboratorio en marcha, y
    no se toca aunque su registro lleve nuestra marca. Con una dirección de este
    laboratorio, o con una que ya no tiene nadie, decide la marca que el motor escribe al
    dar de alta: con ella el registro es un resto de este laboratorio —la máquina que fue
    antes de que el plano lo moviera de red, o el homónimo de una pasada anterior— y se
    retira; sin ella no hay prueba de quién lo creó —el asignador reutiliza vmids y
    direcciones, y el homónimo de un laboratorio ya destruido deja lo mismo—, así que no
    se borra: sale como pendiente y lo retira una persona. Lo que va en `propias` son las
    direcciones de los invitados del laboratorio, no las de sus equipos: así se distingue
    «suya y con otra máquina» de «de nadie» a la hora de decir cuál de las dos se informa.

    Un equipo que ya está como debe no produce ninguna llamada —eso es lo que hace que
    el segundo `apply` no escriba— y uno que ya está con otras credenciales sale como
    pendiente, porque el API de esta versión sólo las acepta al crear el equipo.

    La identidad con la que la vista **sondea** un equipo va aparte y sí se corrige: se
    le dice en el alta y, si el equipo ya estaba registrado con otra —o sondéandose en
    claro—, con un `PATCH` de su grupo SNMP. Es la misma identidad que el entorno declara
    una sola vez (ADR 0019); aquí sólo se traduce a como la escribe la vista.

    Un aparato que el motor acaba de **rehacer** (`rehechos`, por su nombre) es otro
    aparato con el mismo nombre y la misma dirección: su ficha en la vista es del
    anterior —sus interfaces, sus índices, su agente— y la vista lo pinta en rojo aunque
    el nuevo conteste a SNMP. Esa ficha se retira y se vuelve a dar de alta, porque el
    API de esta versión no deja refrescarla; sólo se toca si lleva la marca de este
    laboratorio, como todo lo demás.

    La imagen con la que la vista **dibuja** a un equipo también va aparte y se corrige:
    se fija en el alta y, en uno que ya estaba registrado sin ella, con un `PATCH` del
    objeto. Sale del **tipo** del equipo —un dato que lleva el rol, derivado del nombre— y
    no de una lista de equipos de un laboratorio, así que vale para cualquier laboratorio;
    sin ella, un servidor y un puesto —los dos un `Node` de Linux— salen con el mismo
    dibujo (ver `netxms_icono_de`).
    """
    por_nombre: dict = {}
    por_ip: dict = {}
    for objeto in encontrados or []:
        nombre_visto = str(objeto.get("name") or "").strip()
        if nombre_visto:
            por_nombre.setdefault(nombre_visto, []).append(objeto)
        suya = str((objeto.get("ipAddress") or {}).get("address") or "")
        if suya:
            por_ip.setdefault(suya, []).append(objeto)
    leidos: dict = {}
    for detalle in detalles or []:
        if isinstance(detalle, dict) and detalle.get("id") is not None:
            leidos[int(detalle["id"])] = detalle

    vivas_set = {str(d) for d in (vivas or [])}
    rehechos_set = {str(n) for n in (rehechos or [])}
    # Las de este laboratorio: las de sus invitados, no sólo las de los equipos que se
    # registran (una estación de trabajo no se registra, pero su dirección es de aquí, y
    # un resto apuntando ahí es un resto de este laboratorio).
    direcciones_del_lab = ({str(d) for d in propias} if propias
                           else {_direccion_de(n) for n in nodes or []
                                 if _direccion_de(n)})

    def marca_de(node: dict) -> str:
        """La marca que el motor escribe en el comentario del equipo, si es suya.

        Compartir nombre y que la dirección la tenga hoy un invitado de este laboratorio
        no demuestra quién creó el registro: el asignador puede reutilizar un vmid y su
        dirección para un puesto de otro laboratorio, y entonces el histórico de aquél
        cae dentro de lo que parece de éste. La marca que se escribe al crear el equipo
        sí lo dice, y sin ella el registro se conserva y se informa.
        """
        descripcion = str(node.get("description") or "")
        return descripcion if descripcion.startswith("netlabs lab=") else ""

    # Las retiradas van ANTES que las altas, todas juntas: un equipo viejo puede estar
    # ocupando la dirección del que hay que dar de alta —el API contesta 409 si la
    # dirección ya es de otro—, y las retiradas se descubren al recorrer los equipos,
    # así que en un solo recorrido la del último llegaría después del alta del primero.
    #
    # Se hace en dos pasadas —primero las retiradas, después las altas— por la misma
    # razón llevada al plan: la segunda pasada sabe qué direcciones va a liberar la
    # primera y no toma por ocupada una que este mismo `apply` deja libre.
    borrados: list[dict] = []
    retirados: set[int] = set()
    pendientes: list[str] = []
    equipos: list[tuple[dict, list[dict], dict | None]] = []
    for node in nodes or []:
        direccion = _direccion_de(node)
        if not direccion:
            continue
        nombre = node.get("name") or node.get("role")
        candidatos = por_nombre.get(str(nombre), [])
        objeto = next(
            (o for o in candidatos
             if str((o.get("ipAddress") or {}).get("address")) == str(direccion)), None)
        equipos.append((node, candidatos, objeto))

        # Los que llevan el mismo nombre y no son este equipo: o son restos de este
        # laboratorio —una máquina suya que ya no es la que dicen—, o son de otro
        # laboratorio. Compartir nombre no basta para saberlo: se retira lo que se puede
        # demostrar de aquí, y lo que lo demuestra es **la marca** que el motor escribe
        # al dar de alta. Con ella, el registro es de este laboratorio aunque su
        # dirección no la tenga hoy ningún invitado: es el resto de una pasada anterior
        # —el equipo que fue antes de que el plano lo moviera de red— y se retira. Sin
        # la marca no hay prueba y no se toca (AGENTS.md §3.6): se dice, y lo retira una
        # persona si resulta ser un resto.
        for sobrante in candidatos:
            if sobrante is objeto:
                continue
            suya = str((sobrante.get("ipAddress") or {}).get("address") or "")
            ficha = leidos.get(int(sobrante["id"])) or {}
            suya_de_aqui = (marca_de(node)
                            and marca_de(node) in str(ficha.get("comments") or ""))
            # Con la marca de este laboratorio y una dirección que ya no tiene ningún
            # invitado del clúster, el registro es un resto de este mismo laboratorio: el
            # equipo que fue antes de que el plano lo moviera a otra red. Antes sólo se
            # retiraba si la dirección era hoy de un invitado suyo, así que los restos de
            # una pasada anterior se quedaban: dos equipos con el mismo nombre en la
            # vista, uno de ellos en rojo y sin aparato detrás, y el mapa enseñando los
            # dos. La marca es la prueba de quién lo puso; que la dirección esté libre es
            # la prueba de que ya no representa a nadie.
            resto_de_aqui = suya_de_aqui and suya not in vivas_set
            if suya_de_aqui and (suya in direcciones_del_lab or resto_de_aqui):
                borrados.append({
                    "cmd": netxms_borrar_cmd(api, sobrante["id"]),
                    "cuerpo": "",
                    "effect": (f"retirar {nombre}, que apuntaba a {suya} "
                               f"y ya no es esa máquina"),
                })
                if sobrante.get("id") is not None:
                    retirados.add(int(sobrante["id"]))
            elif suya not in vivas_set:
                pendientes.append(
                    f"{nombre}: hay un equipo con ese nombre apuntando a {suya or 'ninguna dirección'}, "
                    "y ningún invitado de este laboratorio tiene esa dirección: no consta que sea "
                    "suyo, así que no se retira para no borrar el histórico de otro laboratorio. "
                    "Si es un resto de este, retíralo a mano en la consola"
                )
            elif suya in direcciones_del_lab:
                # La dirección es de aquí, pero el registro no lleva la marca de este
                # laboratorio: pudo crearlo otro sobre una máquina que hoy es nuestra.
                # No hay prueba, así que no se borra; se dice para que alguien decida.
                pendientes.append(
                    f"{nombre}: hay un equipo con ese nombre apuntando a {suya}, que hoy es "
                    "de este laboratorio, pero su registro no lleva la marca de aquí: no "
                    "consta que sea suyo y no se retira. Si es un resto, retíralo a mano"
                )

    altas: list[dict] = []
    identidades: list[dict] = []
    imagenes: list[dict] = []
    # La identidad de sondeo sólo se resuelve si algún equipo la pide: un laboratorio sin SNMP
    # no exige la credencial —no hay nada que sondear—, y resolverla antes hacía que faltara un
    # secreto que nadie iba a usar. Se resuelve una vez y se reutiliza en cada alta y en cada
    # PATCH del grupo SNMP.
    de_la_vista = (_identidad_para_la_vista(observabilidad_de(observabilidad, secrets))
                   if any(_la_vista_sondea(n) for n in nodes or []) else None)
    for node, _candidatos, objeto in equipos:
        direccion = _direccion_de(node)
        nombre = node.get("name") or node.get("role")
        # Un nodo final no habla RouterOS: su terminal se abre con la cuenta de los
        # invitados Linux. Hasta ahora se registraba sin credenciales y la consola
        # no sabía abrirle nada; ahora se registra con root y la clave del sitio,
        # igual que un equipo de red se registra con la suya.
        es_final = node.get("type") in ("server", "workstation")
        usuario = "root" if es_final else (_declared_user(node) or "admin")
        clave = linux_clave(node, secrets) if es_final else ros_clave(node, secrets or {})
        # La identidad con la que la vista sondea un equipo se pone donde hay algo que
        # sondear: sólo en quien enciende SNMP. Sin el área, el motor no toca el servicio
        # en el equipo (ver `_snmp_ops`), así que tampoco tiene sentido decirle a la vista
        # que lo sondee; y un nodo final no habla SNMP —su salud se mira por ICMP—, así
        # que la identidad es de los equipos de red.
        grupo = de_la_vista if _la_vista_sondea(node) else None
        # Un nodo final que ya está registrado sin credenciales (o con otras) no se
        # puede arreglar con PATCH: el API de esta versión las ignora. Se rehace una
        # vez —se retira y se vuelve a dar de alta— para que su terminal abra sola;
        # su histórico de ping es lo único que se pierde y se repuebla en el sondeo.
        # Un aparato rehecho conserva nombre y dirección, así que la vista lo da por
        # conocido: la ficha que tiene es la del aparato anterior. Mientras no se retire,
        # la vista sondea interfaces que ya no existen y lo enseña en crítico aunque el
        # nuevo conteste —medido: cuatro aparatos rehechos, cuatro en rojo—. Se retira la
        # ficha y se da de alta otra vez, que es la única manera de que nazca con el
        # aparato que hay.
        rehecho = objeto is not None and str(nombre) in rehechos_set
        if rehecho:
            actual = leidos.get(int(objeto["id"])) or {}
            suyo_de_aqui = (marca_de(node)
                            and marca_de(node) in str(actual.get("comments") or ""))
            if suyo_de_aqui:
                borrados.append({
                    "cmd": netxms_borrar_cmd(api, objeto["id"]),
                    "cuerpo": "",
                    "effect": (f"retirar la ficha de {nombre} ({direccion}), que se ha "
                               f"rehecho: la que hay es del aparato anterior"),
                })
                retirados.add(int(objeto["id"]))
            else:
                pendientes.append(
                    f"{nombre} ({direccion}): se ha rehecho su aparato, pero su registro "
                    "no lleva la marca de este laboratorio: no consta que sea suyo y no se "
                    "retira para no borrar el histórico de otro. Si es un resto, retíralo a "
                    "mano en la consola"
                )
                rehecho = False

        rehacer = (rehecho or (objeto is not None and es_final
                               and int(objeto.get("id") or 0) in retirados))
        if objeto is not None and es_final and not rehacer:
            actual = leidos.get(int(objeto["id"])) or {}
            if (str(actual.get("sshLogin") or "") == usuario
                    and str(actual.get("sshPassword") or "") == clave
                    and int(actual.get("sshPort") or 0) == int(puerto)):
                continue
            # Compartir nombre y dirección no demuestra quién creó el registro: el
            # asignador puede reutilizar la dirección para un puesto de otro
            # laboratorio. La marca del comentario es la prueba; sin ella no se
            # rehace, porque borraría el histórico de otro (AGENTS.md §3.6).
            suyo_de_aqui = (marca_de(node)
                            and marca_de(node) in str(actual.get("comments") or ""))
            if not suyo_de_aqui:
                pendientes.append(
                    f"{nombre} ({direccion}): ya está en la vista con otras credenciales "
                    f"(usuario {actual.get('sshLogin') or 'ninguno'}), y su registro no "
                    "lleva la marca de este laboratorio: no consta que sea suyo y no se "
                    "rehace para no borrar el histórico de otro. Si es un resto, "
                    "retíralo a mano en la consola"
                )
                continue
            borrados.append({
                "cmd": netxms_borrar_cmd(api, objeto["id"]),
                "cuerpo": "",
                "effect": (f"rehacer {nombre} ({direccion}) para que su terminal "
                           f"abra como {usuario}"),
            })
            retirados.add(int(objeto["id"]))
            rehacer = True

        if objeto is None or rehacer:
            # El API contesta 409 si la dirección ya es de otro equipo. Se mira antes,
            # para decirlo con su nombre y su id en vez de dejar que el play se pare a
            # mitad con un cuerpo de error; y se para igual, porque un alta obligatoria
            # que no se hace no puede pasar por un laboratorio desplegado.
            ocupantes = [o for o in por_ip.get(str(direccion), [])
                         if o.get("id") is None or int(o["id"]) not in retirados]
            if ocupantes:
                otro = ocupantes[0]
                # No es un aviso: sin el alta, el equipo no está en la vista y el
                # laboratorio no está desplegado. Un `pendientes` aquí dejaba que
                # `netxms.yml` anunciara el laboratorio como desplegado sin haberlo
                # registrado, y el 409 que antes paraba el play ya no llegaba a verse.
                raise LabError(
                    f"{nombre}: la dirección {direccion} ya la ocupa el equipo "
                    f"{otro.get('name') or '(sin nombre)'} (id {otro.get('id')}), que no "
                    "consta como retirada en este plan: el API rechazaría el alta con 409 "
                    "y no hay manera de registrar el equipo. Retíralo a mano si es un resto"
                )
            cuerpo = {
                "class": "Node",
                "name": nombre,
                "ipAddress": str(direccion),
                # La marca de propiedad: sin ella, mañana no se puede demostrar que este
                # registro lo creó este laboratorio y su histórico no se puede retirar.
                "comments": node.get("description") or "",
                "sshLogin": usuario,
                "sshPassword": clave,
                "sshPort": int(puerto),
                # La imagen con la que la vista dibuja el equipo: va en el alta para que
                # un servidor y un puesto no salgan los dos con el mismo dibujo genérico
                # (ver `netxms_icono_de`). Es una propiedad del objeto, no del mapa.
                "mapImage": netxms_icono_de(node, biblioteca),
            }
            # Las credenciales SSH sólo se aceptan al crear; las de SNMP sí se pueden
            # corregir después, pero van en el mismo alta cuando se sabe con antelación:
            # un equipo que naciera sondeándose en claro y se arreglara en el mismo
            # `apply` habría pasado un rato con las claves a la vista de la red.
            if grupo:
                cuerpo["snmp"] = grupo
            altas.append({
                "cmd": netxms_crear_cmd(api),
                "cuerpo": json.dumps(cuerpo),
                "effect": f"registrar {nombre} ({direccion}) en la vista, como {usuario}",
            })
            continue

        # Un equipo de red ya registrado con otras credenciales no se rehace: borrarlo
        # perdería lo recolectado y su identidad; se dice para que lo cambie una
        # persona. Los nodos finales sí se rehacen arriba, porque su terminal es el
        # único uso de esas credenciales.
        actual = leidos.get(int(objeto["id"])) or {}
        # La identidad de sondeo va aparte de la terminal y se arregla aunque la terminal
        # esté como debe: son dos cosas independientes, y un equipo que ya tiene bien sus
        # credenciales SSH puede seguir contestando en claro por SNMP.
        if grupo and objeto.get("id") is not None:
            cambios = _cambios_del_grupo(actual.get("snmp") or {}, grupo)
            if cambios:
                identidades.append({
                    "cmd": netxms_snmp_cmd(api, objeto["id"]),
                    "cuerpo": json.dumps(cambios),
                    "effect": (f"decirle a la vista con qué identidad sondea a {nombre} "
                               f"({direccion}): SNMP v{grupo['version']}"),
                })
        if (str(actual.get("sshLogin") or "") == usuario
                and str(actual.get("sshPassword") or "") == clave
                and int(actual.get("sshPort") or 0) == int(puerto)):
            continue
        pendientes.append(
            f"{nombre} ({direccion}): ya está en la vista con otras credenciales "
            f"(usuario {actual.get('sshLogin') or 'ninguno'}), y el API de esta versión "
            "sólo las acepta al crear el equipo: cámbialas a mano en su consola"
        )

    # La imagen de un equipo que ya estaba registrado se corrige en su propia pasada, no en
    # el alta: la corrección va al objeto que **existe** —uno que se acaba de crear o
    # recrear ya la lleva en el cuerpo— y no toca el que se retira para rehacerlo, que la
    # recibirá al volver a nacer. Va aparte de las credenciales por la misma razón que la
    # identidad de sondeo: es una propiedad independiente, y un equipo con la terminal bien
    # puede seguir saliendo con el dibujo genérico de antes de que el motor fijara la imagen.
    #
    # Y sólo se le cambia la imagen a un equipo que **consta que es de este laboratorio**: la
    # marca del comentario es la misma prueba que gobierna el borrado, y un objeto con el
    # nombre y la dirección de un equipo pero sin la marca —uno manual, o el resto de otro
    # laboratorio que ocupa esa dirección— no se toca, ni para dibujarlo.
    for node, _candidatos, objeto in equipos:
        if objeto is None or int(objeto["id"]) in retirados:
            continue
        actual = leidos.get(int(objeto["id"])) or {}
        suyo_de_aqui = (marca_de(node)
                        and marca_de(node) in str(actual.get("comments") or ""))
        if not suyo_de_aqui:
            continue
        imagen = netxms_icono_de(node, biblioteca)
        if str(actual.get("mapImage") or "") == imagen:
            continue
        direccion = _direccion_de(node)
        nombre = node.get("name") or node.get("role")
        imagenes.append({
            "cmd": netxms_imagen_cmd(api, objeto["id"]),
            "cuerpo": json.dumps({"mapImage": imagen}),
            "effect": f"decirle a la vista con qué imagen dibuja a {nombre} ({direccion})",
        })
    return {"ops": borrados + altas + identidades + imagenes, "pendientes": pendientes}


def netxms_ids(nodes: list[dict], encontrados: list | None) -> list:
    """Los identificadores de los equipos de este laboratorio que ya están en la vista.

    La búsqueda devuelve resúmenes sin credenciales, así que la ficha hay que pedirla:
    se pide **de una vez** por los que interesan, y no la de todo el censo — que sería
    leer lo de todos los laboratorios para escribir lo de uno—.
    """
    # Se piden las fichas de dos clases de objeto, y ninguna más: los equipos que ya
    # están **con su nombre y su dirección**, cuyo estado hay que mirar; y los que llevan
    # el nombre de un equipo del laboratorio aunque apunten a otra dirección, porque su
    # ficha es la única prueba de quién los creó —la marca del comentario— y sin ella un
    # resto no se puede retirar sin arriesgar el histórico de otro laboratorio.
    claves = {(str(n.get("name") or n.get("role")), _direccion_de(n))
              for n in nodes or [] if _direccion_de(n)}
    nombres = {str(n.get("name") or n.get("role")) for n in nodes or []}
    ids = []
    for objeto in encontrados or []:
        direccion = (objeto.get("ipAddress") or {}).get("address")
        nombre = str(objeto.get("name") or "").strip()
        clave = (nombre, str(direccion or ""))
        if direccion and (clave in claves or nombre in nombres) and objeto.get("id") is not None:
            ids.append(int(objeto["id"]))
    return sorted(ids)

# --- el mapa del laboratorio en la vista ------------------------------------
# El mapa que la vista dibuja sola —su topología por direcciones— no se parece a nada de
# lo que dibuja el plano. Aquí se deriva el mapa **a medida**: las áreas del plano como
# cajas, cada equipo de red en el sitio donde el plano lo pone —a caballo de sus redes— y
# cada cable del laboratorio entre los dos equipos que une.

NETXMS_RUTA_RAICES = "/objects"
NETXMS_CLASE_RAICES_DE_MAPA = "NetworkMapRoot"
NETXMS_CLASE_MAPA = "NetworkMap"
NETXMS_CLASE_INTERFAZ = "Interface"
# La subred no la crea el motor: la crea la propia vista al aprender la dirección de
# un equipo (topología IP). Por eso no puede nacer marcada en su cuerpo de alta como
# un equipo; se marca en cuanto aparece, y la retirada la reconoce además por el
# espacio de direcciones del laboratorio. Medido contra la instalación (7.0.4): el
# objeto se llama `Subnet` en `/objects/search` y su red viene en `ipAddress` como
# `{address, prefixLength}` —no en `ipNetMask`, que es nulo—, aunque su `name` ya
# sea el CIDR. Se aceptan las dos formas.
NETXMS_CLASE_SUBRED = "Subnet"


def netxms_raices_cmd(api: str) -> list:
    """Las raíces de la vista: ahí está la de mapas, con su número."""
    return netxms_cmd(api, NETXMS_RUTA_RAICES, metodo="GET")


def netxms_hijos_cmd(api: str, id_objeto) -> list:
    """Lo que cuelga de un objeto: los mapas cuelgan de la raíz de mapas."""
    return netxms_cmd(api, f"/objects/{int(id_objeto)}/children", metodo="GET")


def netxms_mapa_crear_cmd(api: str) -> list:
    """Dar de alta el mapa del laboratorio, colgando de la raíz de mapas."""
    return netxms_cmd(api, NETXMS_RUTA_CREAR)


def netxms_mapa_leer_cmd(api: str, id_mapa) -> list:
    """Lo que el mapa tiene dibujado ahora mismo."""
    return netxms_cmd(api, f"/objects/{int(id_mapa)}/map", metodo="GET")


def netxms_mapa_escribir_cmd(api: str, id_mapa) -> list:
    """Escribir el contenido del mapa. Es `PUT`: reemplaza el dibujo entero."""
    return netxms_cmd(api, f"/objects/{int(id_mapa)}/map", metodo="PUT")


# --- lo que el laboratorio deja en la vista ---------------------------------
# `destroy` desmonta lo que el laboratorio declaró, y la vista es uno de los sitios donde
# lo declarado dejó rastro: sus equipos registrados y su mapa. Un laboratorio destruido no
# puede seguir apareciendo en la consola —equipos que ya no existen, en rojo, y un mapa que
# enseña una red que se apagó—, porque entonces «destruido» no se distingue de «desplegado».
#
# Ni aquí ni en Proxmox se borra «lo que sobra» ni «lo que está caído»: eso se llevaría por
# delante el de otro laboratorio que hoy no está desplegado. Se borra **lo que lleva la
# marca** que el motor escribe al dar de alta cada cosa (`netlabs lab=<lab>`), y el mapa por
# su nombre, que es el del laboratorio y la raíz no admite dos iguales.

NETXMS_MARCA = "netlabs lab="


def netxms_marca_de(lab: str) -> str:
    """La marca de propiedad de este laboratorio, tal y como se escribe al registrar."""
    return f"{NETXMS_MARCA}{lab}"


HUELLA_EN_EL_MAPA = "plano="


def netxms_huella_guardada(comentarios: str) -> str:
    """La huella del plano que el motor dejó escrita en el mapa, si dejó alguna.

    Se busca como palabra entera y no como trozo: una huella copiada a mano en medio de
    otra cosa no es la marca del motor, y creer que sí dejaría el mapa congelado.
    """
    for trozo in str(comentarios or "").split():
        if trozo.startswith(HUELLA_EN_EL_MAPA):
            return trozo[len(HUELLA_EN_EL_MAPA):]
    return ""


def netxms_lab_de_marca(comentario: str) -> str:
    """El laboratorio que nombra la marca de un comentario; vacío si no lleva ninguna.

    Se lee el valor **entero** de `lab=`, hasta el espacio, y se compara por igualdad, no
    como subcadena: `netlabs lab=x_uno` es prefijo de `netlabs lab=x_uno_dos`, y tomarlos
    por el mismo haría que destruir el primero se llevara por delante el histórico del
    segundo, sin comprobar nombre ni dirección (AGENTS.md §3.6). Se reutiliza el reconocedor
    de la identidad (`identity.lab_from_comment`), que ya valida ese patrón: el nombre de un
    laboratorio se escribe una sola vez.
    """
    return lab_from_comment(comentario or "") or ""



def netxms_restos_de(nodos: list | dict | None, lab: str, equipos: list | None = None,
                     espacios: list | None = None) -> dict:
    """Qué equipos de la vista son de este laboratorio, y cuáles lo parecen sin serlo.

    Los primeros son los que llevan la marca de este laboratorio en su comentario: de ésos
    consta que los registró el motor y se retiran con él. Los segundos son los que se
    llaman como un equipo del laboratorio y **además** tienen su dirección en un espacio que
    el laboratorio declaraba —donde estaría de verdad un resto suyo— pero no llevan su
    marca: no se tocan, se dicen, para que una persona decida. Un nombre no demuestra quién
    creó un registro y el asignador reutiliza direcciones (AGENTS.md §3.6); por eso el
    nombre solo no basta para señalar a nadie: hace falta que la dirección caiga en las
    redes que este laboratorio declaraba.

    Se le pasa lo que devuelve `/objects/details`, no el censo: el censo —`/objects/search`—
    **no trae los comentarios**, y sin ellos no hay marca que leer. Acepta el sobre tal cual
    (`{"objects": [...]}`) o la lista de objetos.
    """
    if isinstance(nodos, dict):
        nodos = nodos.get("objects") or []
    nombres = {str(n) for n in (equipos or [])}
    suyos, dudosos = [], []
    for nodo in nodos or []:
        comentario = str(nodo.get("comments") or "")
        ficha = {
            "id": int(nodo["id"]),
            "name": str(nodo.get("name") or ""),
            "address": str((nodo.get("ipAddress") or {}).get("address") or ""),
        }
        if netxms_lab_de_marca(comentario) == lab:
            suyos.append(ficha)
        elif ficha["name"] in nombres and _es_del_laboratorio(ficha["address"], espacios):
            dudosos.append(ficha)
    return {"suyos": suyos, "dudosos": dudosos}


def _es_del_laboratorio(direccion: str, espacios: list | None) -> bool:
    """¿Cae esta dirección en alguna de las redes que el laboratorio declaraba?

    Sin espacios declarados no se señala a nadie: señalar por el nombre solo llevaría a
    decir que los equipos de otros laboratorios —que comparten nombres— son restos.
    """
    if not direccion or not espacios:
        return False
    try:
        red = ipaddress.ip_network(direccion + "/32", strict=False)
    except ValueError:
        return False
    return _en_mis_espacios(red, espacios)


def _red_de_subred(objeto: dict):
    """La red que representa un objeto `Subnet`, leída de la vista.

    Medido en la instalación: la trae en `ipAddress` como `{address, prefixLength}`
    (y `ipNetMask` viene nulo); en el nombre va el mismo CIDR. Se aceptan las dos
    formas porque el nombre es presentación y los campos son el dato, y una subred
    sin red legible no se toca: no se puede demostrar de quién es.
    """
    direccion = objeto.get("ipAddress") or {}
    if isinstance(direccion, dict) and direccion.get("address"):
        prefijo = direccion.get("prefixLength")
        if prefijo is None and direccion.get("mask"):
            try:
                prefijo = ipaddress.ip_network(f"0.0.0.0/{direccion['mask']}").prefixlen
            except ValueError:
                prefijo = None
        if prefijo is not None:
            try:
                return ipaddress.ip_network(f"{direccion['address']}/{int(prefijo)}",
                                            strict=False)
            except (ValueError, TypeError):
                pass
    nombre = str(objeto.get("name") or "")
    if "/" in nombre:
        try:
            return ipaddress.ip_network(nombre, strict=False)
        except ValueError:
            return None
    return None


def _en_el_espacio(red, espacios: list | None) -> bool:
    for espacio in espacios or []:
        try:
            casa = ipaddress.ip_network(espacio, strict=False)
        except ValueError:
            continue
        if red.version != casa.version:
            continue
        if red.subnet_of(casa):
            return True
    return False


def netxms_subredes_de(objetos: list | None, espacios: list | None,
                       lab: str = "") -> dict:
    """Qué subredes de la vista son de este laboratorio, y cuáles lo ocupan sin serlo.

    Una subred no se parece a un equipo: no lleva nombre de rol ni lo crea el motor,
    la crea la vista al aprender la dirección de un equipo. Por eso su propiedad se
    demuestra de dos maneras, y se aceptan las dos:

    - **por la marca**, que el `apply` escribe en cuanto la subred aparece;
    - **por el espacio de direcciones**, para las que nacieron antes de que el motor
      marcara: si su red cae dentro de `address_spaces`, es de este laboratorio. Los
      espacios son exclusivos por contrato (`identity.validate`), así que no se pisa
      el de nadie.

    Una subred dentro de nuestros espacios que lleve la marca **de otro** laboratorio
    no se toca: sale en `ajenas` para que el destroy la diga y pare, en vez de borrar
    el rastro de otro. Una subred fuera de nuestros espacios no se mira siquiera: la
    red de gestión y la salida del sitio viven ahí y no son de ningún laboratorio.
    """
    suyos, ajenas = [], []
    if not objetos:
        return {"suyos": suyos, "ajenas": ajenas}
    for objeto in objetos:
        if not isinstance(objeto, dict):
            continue
        if str(objeto.get("class") or "") != NETXMS_CLASE_SUBRED:
            continue
        red = _red_de_subred(objeto)
        comentario = str(objeto.get("comments") or "")
        marca = netxms_lab_de_marca(comentario)
        # La marca manda: una subred marcada es del laboratorio aunque su red no se
        # pueda leer —se retira igual, y contarla es lo honesto—. El espacio sólo
        # decide cuando no hay marca; una subred sin red legible y sin marca no se
        # toca, porque no se puede demostrar de quién es.
        if marca == lab:
            dentro = True
        else:
            dentro = red is not None and _en_el_espacio(red, espacios)
        if not dentro:
            continue
        ficha = {
            "id": int(objeto["id"]),
            "name": str(objeto.get("name") or (str(red) if red else f"subred {objeto['id']}")),
            "network": str(red) if red else "",
            "comentario": comentario,
        }
        if marca and marca != lab:
            ficha["motivo"] = f"está en el espacio del laboratorio y lleva la marca de {marca}"
            ajenas.append(ficha)
        else:
            ficha["marcada"] = marca == lab
            suyos.append(ficha)
    return {"suyos": suyos, "ajenas": ajenas}


def netxms_comentario_marcado(actual: str | None, lab: str) -> str:
    """El comentario que deja la marca sin borrar lo que ya hubiera escrito.

    La subred puede traer una nota de una persona; se conserva y se le añade la
    marca. Si ya lleva la de este laboratorio, se devuelve igual: el segundo `apply`
    no escribe.
    """
    actual = str(actual or "").strip()
    if netxms_lab_de_marca(actual) == lab:
        return actual
    return f"{actual} {netxms_marca_de(lab)}".strip()


def netxms_subredes_con_fichas(censo: list | None, fichas: list | None) -> list:
    """Las subredes del censo con el comentario que trae su ficha.

    El censo (`POST /objects/search`) devuelve `comments: null` aunque el objeto lo
    tenga —medido en la 7.0.4, con la marca puesta y `GET /objects/{id}` devolviéndola—.
    Leer la marca del censo hacía que una subred ya marcada se viera sin marca: el
    `apply` la volvía a marcar en cada pasada (siete escrituras por pasada, medidas) y el
    `destroy` no distinguía la marca de otro laboratorio de la ausencia de marca, que es
    justo la que no se puede tocar. La ficha sí trae el comentario; el censo se queda con
    lo que sólo él sabe (id, nombre, clase) y la marca la pone la ficha.
    """
    por_id = {}
    for ficha in fichas or []:
        if not isinstance(ficha, dict) or ficha.get("id") is None:
            continue
        if ficha.get("comments"):
            por_id[int(ficha["id"])] = ficha["comments"]
    subredes = []
    for subred in censo or []:
        if not isinstance(subred, dict):
            continue
        if subred.get("id") is not None and int(subred["id"]) in por_id:
            subred = {**subred, "comments": por_id[int(subred["id"])]}
        subredes.append(subred)
    return subredes


def netxms_subredes_ops(objetos: list | None, espacios: list | None, lab: str,
                        api: str) -> dict:
    """Lo que hay que escribir para que las subredes del laboratorio lleven su marca.

    Sólo las que están en sus espacios y no llevan marca todavía; las que ya la
    llevan no producen ninguna llamada, y las de otro laboratorio no se tocan (salen
    en `ajenas`). El resultado es `{"ops": [...], "ajenas": [...]}`.
    """
    vistas = netxms_subredes_de(objetos, espacios, lab)
    ops = []
    for subred in vistas["suyos"]:
        if subred.get("marcada"):
            continue
        comentario = netxms_comentario_marcado(subred["comentario"], lab)
        ops.append({
            "cmd": netxms_marca_cmd(api, subred["id"]),
            "cuerpo": netxms_marca_cuerpo(comentario),
            "effect": f"marcar la subred {subred['name']} (id {subred['id']}) como de {lab}",
        })
    return {"ops": ops, "ajenas": vistas["ajenas"]}


def netxms_subredes_borrar_ops(objetos: list | None, espacios: list | None, lab: str,
                               api: str) -> dict:
    """Las subredes que el destroy retira: las del laboratorio, por marca o por espacio.

    Las que llevan la marca de otro no entran: se dicen en `ajenas` y las decide una
    persona. El destroy no las borra aunque caigan en un espacio que este laboratorio
    declaraba —borrar el rastro de otro es justo lo que la marca evita.
    """
    vistas = netxms_subredes_de(objetos, espacios, lab)
    ops = [{
        "cmd": netxms_borrar_cmd(api, subred["id"]),
        "cuerpo": "",
        "effect": (f"retirar la subred {subred['name']} (id {subred['id']})"
                   + (" por su marca" if subred.get("marcada") else " por su espacio")),
    } for subred in vistas["suyos"]]
    return {"ops": ops, "suyos": vistas["suyos"], "ajenas": vistas["ajenas"]}


def netxms_vestigios(fichas_nodos: list | dict | None, subredes: list | None,
                     mapa: dict | None, lab: str, equipos: list | None = None,
                     espacios: list | None = None) -> list[dict]:
    """TODO lo que la vista sigue guardando de este laboratorio, con su número.

    Es la cuenta que decide si un destroy está limpio, y por eso es ancha a
    propósito: equipos con la marca, subredes por marca **o por espacio de
    direcciones**, y el mapa. Antes sólo miraba equipos y mapa, y declaró limpio un
    destroy que había dejado dos subredes vivas: un check que dice «limpio» cuando no
    lo está es peor que no tenerlo.

    Una subred que ocupa el espacio del laboratorio pero lleva la marca de otro no es
    suya y no se retira; también sale aquí —con su motivo— porque un destroy no puede
    declararse limpio dejando en el espacio del laboratorio algo que no es del
    laboratorio. Lo decide una persona.
    """
    vestigios: list[dict] = []
    for nodo in netxms_restos_de(fichas_nodos, lab, equipos, espacios)["suyos"]:
        vestigios.append({"tipo": "equipo", "id": nodo["id"], "nombre": nodo["name"],
                          "motivo": "lleva la marca del laboratorio"})
    vistas = netxms_subredes_de(subredes, espacios, lab)
    for subred in vistas["suyos"]:
        vestigios.append({
            "tipo": "subred", "id": subred["id"], "nombre": subred["name"],
            "motivo": ("lleva la marca del laboratorio" if subred.get("marcada")
                       else "está en el espacio de direcciones del laboratorio"),
        })
    for subred in vistas["ajenas"]:
        vestigios.append({"tipo": "subred", "id": subred["id"], "nombre": subred["name"],
                          "motivo": subred["motivo"]})
    mapa = mapa or {}
    if int(mapa.get("id") or 0) != 0:
        vestigios.append({"tipo": "mapa", "id": int(mapa["id"]),
                          "nombre": str(mapa.get("nombre") or lab),
                          "motivo": "se llama como el laboratorio"})
    return vestigios


def netxms_mapa_del_lab(hijos: list | None, lab: str, nombre: str | None = None) -> dict:
    """El mapa de este laboratorio entre los que cuelgan de la raíz de mapas.

    Se reconoce por su nombre —el del laboratorio— y devuelve `{"id", "nombre", "ajeno",
    "comentario"}`: `id` vale 0 si no hay ninguno, y `ajeno` dice que el que se llama así
    lleva la marca de **otro** laboratorio; entonces no es suyo y no se retira: se para y se
    dice. El comentario viaja con la ficha porque es donde el motor deja la huella de lo que
    escribió: sin él no se puede distinguir un mapa que alguien ha ajustado a mano de uno
    que ha quedado como el plano, y el `apply` escribiría encima del trabajo de una persona.
    """
    nombre = str(nombre or lab)
    for objeto in hijos or []:
        if str(objeto.get("class") or "") != NETXMS_CLASE_MAPA:
            continue
        if str(objeto.get("name") or "") != nombre:
            continue
        marca = str(objeto.get("comments") or "")
        # `ajeno` es «lleva la marca EXPLÍCITA de OTRO laboratorio»: una nota suelta
        # —«revisar el lunes»— no demuestra que el mapa sea de otro y no puede bloquear
        # el propio, que se llama como el laboratorio y la raíz no admite dos iguales.
        lab_del_mapa = netxms_lab_de_marca(marca)
        return {"id": int(objeto["id"]), "nombre": nombre, "comentario": marca,
                "ajeno": bool(lab_del_mapa) and lab_del_mapa != lab}
    return {"id": 0, "nombre": nombre, "comentario": "", "ajeno": False}


def netxms_mapa_crear_cuerpo(lab: str, raiz) -> str:
    """El cuerpo con el que nace el mapa del laboratorio, con su marca de propiedad.

    La misma marca que llevan los equipos: es lo que deja demostrar mañana que este mapa lo
    creó este laboratorio y que se puede retirar sin rozar el de otro.
    """
    return json.dumps({
        "class": NETXMS_CLASE_MAPA,
        "parentId": int(raiz),
        "name": lab,
        "comments": netxms_marca_de(lab),
    })


# --- el marcador limpio -----------------------------------------------------
# La vista no resuelve sola sus alarmas. Una que saltó **una vez** —una MAC que cambió al
# volver a crear los invitados, una MAC que dos nodos compartieron un instante— se queda
# viva para siempre, y con ella el equipo en amarillo: el mapa enseña un mal que ya no
# está. Aquí se dan por resueltas las de los equipos de este laboratorio al converger. Si
# el mal sigue de verdad, la vista la vuelve a levantar en su siguiente vuelta: resolver no
# es esconder, es dejar de repetir lo que ya pasó.

NETXMS_RUTA_ALARMAS = "/alarms"
NETXMS_ALARMA_VIVA = 0            # la vista: 0 viva, 1 reconocida, 2 resuelta
NETXMS_AVISO = 1                  # severidad: por debajo de aviso no hay nada que mirar


def netxms_alarmas_cmd(api: str) -> list:
    """El registro de alarmas de la vista, entero.

    El listado no filtra por equipo —`?objectId=` lo ignora, comprobado—, así que se pide
    todo y se separa aquí, por el `source` que cada alarma sí trae.
    """
    return netxms_cmd(api, NETXMS_RUTA_ALARMAS, metodo="GET")


def _puntas_cableadas(lab: dict, nodes: list | None, censo: list | None,
                      fichas: list | None, interfaces: list | None) -> list[tuple]:
    """Cada punta de un cable del plano, con la interfaz que la vista le conoce (o 0).

    El puerto se traduce con la regla del mapa (`mapa.interfaz_de`), y por eso las bocas de
    los equipos que la vista ya conoce y las que aún no comparten una sola traducción: dos
    reglas distintas discreparían justo en el caso que este dato viene a arreglar.

    Una punta cuyo equipo no es de los que la vista mira (`nodes`, que son los que tienen
    dirección de observación) no entra: su boca no es asunto del motor, ni va a aparecer
    por esperar. Las demás entran todas, resueltas o no, para que quien llama pueda decir
    cuáles faltan en vez de perderlas en silencio — y con la cuarta pieza, si esa boca es
    de las que la vista **puede** descubrir: la de un invitado Linux sin agente no la va a
    publicar nadie, y esperarla sería esperar para siempre a algo que no viene.
    """
    por_equipo = netxms_interfaces_de(nodes or [], censo, fichas, interfaces)
    # El aparato se resuelve con el laboratorio **normalizado** —`por_defecto` es quien pone
    # el modelo, y sin modelo la boca se llama `etherether1` en vez de `ether1`— y la
    # dirección con lo que trae el **plan**, que es quien la deriva. Se juntan por su rol.
    del_lab = {str(n.get("role") or ""): n
               for n in (normalizar(lab or {}) or {}).get("nodes") or []}
    nodo_de = {}
    for n in nodes or []:
        rol = str(n.get("role") or "")
        nodo_de[rol] = {**(del_lab.get(rol) or {}), **n}
    salida = []
    declarado = normalizar(lab or {}) or {}
    for enlace in declarado.get("cables") or []:
        for punta in ("a", "z"):
            extremo = enlace.get(punta) or {}
            rol = str(extremo.get("node") or "")
            nodo = nodo_de.get(rol)
            if not nodo:
                continue
            numero = mapa.interfaz_de(por_equipo, nodo, extremo.get("port"))
            # Un aparato de red publica sus bocas por SNMP; un invitado Linux, sólo si el
            # laboratorio le declara el agente. Sin agente, la vista no verá esa boca nunca.
            descubrible = (nodo.get("type") in TIPOS_DE_RED
                           or _la_vista_mira_por_dentro(nodo))
            salida.append((rol, extremo.get("port"), int(numero or 0), descubrible))
    return salida


def netxms_bocas_de(lab: dict, nodes: list | None, censo: list | None,
                    fichas: list | None, interfaces: list | None) -> list[int]:
    """Las interfaces de la vista que son punta de un cable que el laboratorio declara.

    Es la lista de las bocas que el motor **sabe** cableadas: las que un enlace del plano
    usa. Se sacan del cruce que ya se hacía para atar los cables del mapa
    (`netxms_interfaces_de`), no de otra lectura, y el puerto del plano se traduce al
    nombre de la interfaz con la misma regla que el mapa.

    Sólo éstas: una boca que ningún cable toca no la ha declarado nadie, y su estado
    esperado no es asunto del motor.
    """
    return sorted({numero for _, _, numero, _ in
                   _puntas_cableadas(lab, nodes, censo, fichas, interfaces) if numero})


def netxms_bocas_pendientes_de(lab: dict, nodes: list | None, censo: list | None,
                               fichas: list | None, interfaces: list | None) -> list[str]:
    """Las puntas cableadas que la vista todavía no ha descubierto, nombradas.

    La vista descubre las interfaces de un equipo después de darlo de alta, y una punta que
    aún no conoce se quedaba fuera de `netxms_bocas` sin decir nada: el `apply` terminaba en
    verde con esa boca sin su estado esperado y no había forma de saber cuál faltaba. Aquí
    se nombran (`equipo:puerto`) para que quien espera pueda volver a mirar y, si el tope se
    agota, decir qué boca no apareció en vez de callarla.

    Sólo las que la vista **puede** descubrir: la boca de un invitado Linux al que el
    laboratorio no le declara el agente no la publica nadie, y contarla aquí haría fallar un
    `apply` correcto por una interfaz que no va a llegar nunca.
    """
    return [f"{rol}:{_nombre_de_punta(puerto)}"
            for rol, puerto, numero, descubrible in
            _puntas_cableadas(lab, nodes, censo, fichas, interfaces)
            if not numero and descubrible]


def _nombre_de_punta(puerto) -> str:
    """Cómo se nombra la boca de una punta en un aviso: la del aparato, o `p<N>`.

    Es la misma forma con la que el plano la rotula, para que el aviso diga algo que se
    pueda buscar en el YAML y en el dibujo.
    """
    return puerto if isinstance(puerto, str) else f"p{puerto}"


def netxms_boca_espera_cmd(api: str, ids: list | None) -> list:
    """Dejar las bocas cableadas con su estado esperado en **arriba**.

    La vista aprende el estado esperado de una interfaz **cuando la descubre**, y en un
    despliegue la descubre mientras el invitado de enfrente todavía está arrancando: la
    boca entra como «esperada abajo» y, cuando el cable sube de verdad, el cambio se
    cuenta como inesperado y el equipo entero se pinta en crítico. Medido en `j`: el
    puerto del servidor de una zona con el enlace en `link-ok`, admin y oper en UP, y el
    equipo en rojo.

    El laboratorio ya dice qué bocas llevan cable —los enlaces del plano—, así que el
    motor no tiene por qué dejar que la vista lo adivine: se lo dice. Sólo se escribe la
    diferencia (una boca que ya está en «arriba» no se toca) y el script marca `CAMBIO:1`
    cuando de verdad escribió, que es lo que hace que el segundo `apply` no escriba.
    """
    numeros = " ".join(str(int(i)) for i in ids or [])
    if not numeros:
        return _sh(":")
    guion = (PLANTILLA_ESPERA.replace("__IDS__", numeros)
             .replace("__TOPE__", NETXMS_TOPE)
             .replace("__API__", api))
    return _sh(guion)


def netxms_alarma_resolver_cmd(api: str, id_alarma) -> list:
    """Dar por resuelta una alarma. Es lo que la vista acepta: `DELETE` contesta 405."""
    return netxms_cmd(api, f"{NETXMS_RUTA_ALARMAS}/{int(id_alarma)}/resolve", metodo="POST")


def netxms_alarmas_propias(alarmas: list | None, ids: list | None) -> list:
    """Las alarmas vivas y con algo que decir de los equipos de ESTE laboratorio.

    Sólo las de sus equipos (`source`, que es el número del objeto): las de otro
    laboratorio no se tocan. Y sólo de aviso para arriba: por debajo está el ruido que la
    vista apunta sola —un paquete instalado— y eso no se resuelve ni hace falta.
    """
    mios = {int(i) for i in ids or []}
    return [a for a in (alarmas or [])
            if int(a.get("source") or 0) in mios
            and int(a.get("state") or 0) == NETXMS_ALARMA_VIVA
            and int(a.get("severity") or 0) >= NETXMS_AVISO]


def netxms_raiz_de_mapas(raices: list | None) -> int | None:
    """El número de la raíz de mapas, que no se supone: se lee de la vista."""
    for objeto in raices or []:
        if str(objeto.get("class") or "") == NETXMS_CLASE_RAICES_DE_MAPA:
            return int(objeto["id"])
    return None


def netxms_objetos_de(nodes: list[dict], censo: list | None) -> tuple[dict, list]:
    """Qué número tiene en la vista cada equipo de red del laboratorio.

    Se empareja por nombre **y** dirección, como el registro: dos laboratorios pueden
    tener cada uno su equipo de red con el mismo nombre —el nombre es del laboratorio, no
    de la vista— y el que se dibuja en este mapa es el que apunta a la máquina de este
    laboratorio. Un equipo que no está en la vista devuelve su nombre en la segunda
    lista: sin objeto detrás, un elemento del mapa no lo acepta la vista, así que no se
    dibuja y se dice.
    """
    objetos, faltan = {}, []
    for node in nodes or []:
        nombre = str(node.get("name") or node.get("role") or "")
        direccion = _direccion_de(node)
        if not nombre or not direccion:
            continue
        cual = next((o for o in censo or []
                     if str(o.get("name") or "") == nombre
                     and str((o.get("ipAddress") or {}).get("address") or "") == direccion), None)
        if cual is None:
            faltan.append(nombre)
            continue
        objetos[str(node.get("role") or nombre)] = int(cual["id"])
    return objetos, sorted(faltan)


def netxms_propios_de(nodes: list[dict], censo: list | None) -> list:
    """Los números de los equipos de ESTE laboratorio en la vista, por nombre **y** dirección.

    `netxms_ids` devuelve también los homónimos que llevan el nombre de un equipo de aquí
    apuntando a otra máquina: la ficha de ésos hace falta para saber quién los creó, porque
    sin la marca no se puede retirar un resto sin arriesgar el histórico de otro
    laboratorio. Pero un homónimo es de otro y sus alarmas no se miran: con sus números, el
    marcador daría por resueltas las de un laboratorio ajeno. Aquí sólo quedan los que están
    con la dirección que este laboratorio les deriva, que es el mismo emparejamiento con el
    que el mapa los dibuja.
    """
    objetos, _ = netxms_objetos_de(nodes, censo)
    return sorted({int(numero) for numero in objetos.values()})


def netxms_interfaces_de(nodes: list[dict], censo: list | None, fichas: list | None,
                         interfaces: list | None) -> dict:
    """Qué número tiene en la vista cada interfaz de cada equipo del laboratorio.

    En la vista una interfaz se llama como la llama su equipo —`ether1`, `ether2`…—, que es
    el mismo nombre con el que el motor conecta cada pata: el puerto `p3` del plano es la
    `ether3` del equipo. El número hace falta para que el cable del mapa quede atado a la
    interfaz por la que sale, en vez de unir dos iconos sin decir por dónde va.

    Se cruzan dos lecturas que ya se hacían: el censo de interfaces dice el nombre de cada
    número, y la ficha de cada equipo dice cuáles son sus hijos —sus interfaces—. El censo
    por sí solo no basta: no dice de quién es cada interfaz.
    """
    objetos, _ = netxms_objetos_de(nodes, censo)
    nombre_de = {int(o["id"]): str(o.get("name") or "")
                 for o in interfaces or [] if o.get("id") is not None}
    hijos_de = _hijos_por_equipo(fichas)
    salida = {}
    for node in nodes or []:
        rol = str(node.get("role") or node.get("name") or "")
        suyo = objetos.get(rol)
        if not suyo:
            continue
        suyas = {nombre_de[i]: i for i in hijos_de.get(int(suyo), [])
                 if nombre_de.get(i)}
        if suyas:
            salida[rol] = dict(sorted(suyas.items()))
    return salida


def _hijos_por_equipo(fichas: list | None) -> dict:
    """Los números de objeto de los hijos —las interfaces— de cada equipo, por su número.

    La ficha de un equipo trae la lista de sus hijos; unos llegan como número y otros como
    objeto con `id`. Es la única lectura que dice de quién es cada interfaz: el censo de
    interfaces, solo, no lo dice.
    """
    hijos_de = {}
    for ficha in fichas or []:
        if ficha.get("id") is None:
            continue
        hijos = []
        for hijo in ficha.get("children") or []:
            if isinstance(hijo, dict) and hijo.get("id") is not None:
                hijos.append(int(hijo["id"]))
            elif isinstance(hijo, int):
                hijos.append(hijo)
        hijos_de[int(ficha["id"])] = hijos
    return hijos_de


def observabilidad_contrasta_topologia(bloque: dict | None) -> bool:
    """Si el entorno pide contrastar la capa 2 de la vista con el plano (ADR 0019, P1).

    Se declara en el entorno (`observabilidad.topologia.contrastar`) y no en el laboratorio:
    mirar no es cosa de un laboratorio, igual que no elige con qué identidad se le sondea. Sin
    la declaración, el motor no lee vecindad ninguna y no gasta llamadas al API.
    """
    return bool(((bloque or {}).get("topologia") or {}).get("contrastar", False))


def netxms_interfaces_ids_de(nodes: list[dict], censo: list | None, fichas: list | None,
                             interfaces: list | None) -> list:
    """Los números de objeto de las interfaces de los equipos de este laboratorio.

    Es lo que hace falta para pedir su detalle de una vez (`/objects/details`), que es donde
    la vista dice quién cuelga de cada puerto. Se apoya en el cruce de `netxms_interfaces_de`
    —el censo y la ficha—, no en otro.
    """
    por_equipo = netxms_interfaces_de(nodes, censo, fichas, interfaces)
    return sorted({int(numero) for suyas in por_equipo.values() for numero in suyas.values()})


def _es_equipo_de_red(node: dict | None) -> bool:
    """Un equipo al que la vista mira por SNMP y que, por eso, siempre está hablando.

    Un router, un switch o un firewall se sondean y cruzan tramas entre ellos; un nodo final
    —un puesto, un servidor— sólo aparece en la tabla del puente cuando habla.
    """
    return str((node or {}).get("type") or "") in ("router", "switch", "firewall")


def netxms_topologia_contraste(lab: dict, nodes: list | None, censo: list | None,
                               fichas: list | None, interfaces: list | None,
                               detalles: list | None) -> dict:
    """El contraste entre la capa 2 que ve la vista y los cables que declara el plano.

    La vista descubre la capa 2 por la tabla de reenvío del puente (FDB), no por LLDP
    (ADR 0019): lo que aprende de cada puerto lo guarda en la interfaz como su vecina
    —`peerNodeId`/`peerInterfaceId`— y dice con qué lo supo (`peerDiscoveryProtocol`). Aquí se
    lee esa vecindad —la interfaz vecina la traduce el censo, el equipo vecino lo traduce el
    registro— y se cruza con los cables del plano.

    Cada cable del plano cuenta por separado, y lo que la vista ve se cuenta por el par de
    **interfaces** de cada enlace, no por el par de equipos: la declaración permite unir los
    mismos dos equipos por varios puertos de la misma red, y dos cables así son dos enlaces
    distintos que la vista ve por sus puntas. Contarlos por el equipo los confundiría en uno y
    el que falta pasaría por visto; contar los vistos por su par de puntas mantiene la
    distinción sin tener que traducir el puerto del plano a la interfaz de la vista (que un
    nodo final Linux no comparte con el equipo: se llama a sí mismo, no `etherN`).

    El juicio de quién discrepa sale de cómo ve la vista: **no inventa enlaces** —los aprende
    del puente—, así que un enlace que ve y el plano no declara es del plano la falta
    (`sobran`). Y un cable que el plano declara y la vista no ve **sólo la delata cuando sus
    dos puntas son equipos de red que la vista sondea y ya están en ella**, que siempre hablan
    y por tanto dejan rastro en el puente: si una punta es un nodo final, no está en la vista,
    o el equipo no enciende su sondeo, no consta que debiera hablar, y entonces no se concluye
    (`sin_concluir`) en vez de culpar a quien no consta.
    """
    objetos, fuera = netxms_objetos_de(nodes, censo)
    rol_de = {int(numero): rol for rol, numero in objetos.items()}
    detalle_de = {int(d["id"]): d for d in detalles or [] if d.get("id") is not None}
    tipo_de = {str(n.get("role") or n.get("name") or ""): n for n in nodes or []}
    hijos_de = _hijos_por_equipo(fichas)

    # Lo que ve la vista: por cada equipo del plano presente en ella, cada interfaz suya con
    # su vecina. El enlace se guarda por el par de puntas ordenado —para que valga lo mismo
    # mirado desde una que desde la otra y no se cuente dos veces—, con qué lo supo la vista,
    # y de qué par de equipos es.
    vistos, soporte_de, nodo_de = set(), {}, {}
    for node in nodes or []:
        rol = str(node.get("role") or node.get("name") or "")
        suyo = objetos.get(rol)
        if not suyo:
            continue
        for numero in hijos_de.get(int(suyo), []):
            detalle = detalle_de.get(int(numero))
            if not detalle:
                continue
            vecino = rol_de.get(int(detalle.get("peerNodeId") or 0))
            if not vecino or vecino == rol:
                # Su vecina no es un equipo de este laboratorio (o es ella misma): no es un
                # hueco del plano y no se cuenta.
                continue
            suya = (rol, int(numero))
            vecina = (vecino, int(detalle.get("peerInterfaceId") or 0))
            par = (suya, vecina) if suya <= vecina else (vecina, suya)
            vistos.add(par)
            soporte_de.setdefault(par, int(detalle.get("peerDiscoveryProtocol") or 0))
            nodo_de[par] = (rol, vecino) if rol <= vecino else (vecino, rol)

    # Los cables declarados, cada uno contado por separado y por el par de equipos que une.
    declarados = []
    for cable in (normalizar(lab or {}) or {}).get("cables") or []:
        a = str((cable.get("a") or {}).get("node") or "")
        z = str((cable.get("z") or {}).get("node") or "")
        if a and z:
            declarados.append((a, z) if a <= z else (z, a))
    declarados.sort()

    # Los enlaces vistos por par de equipos: uno por cada par de puntas distinto, así que dos
    # cables paralelos cuentan como dos. Se guarda cada par de puntas —con el soporte que la
    # vista le dio— hasta el final, porque dos cables paralelos pueden haberse aprendido con
    # protocolos distintos y atribuir a los dos el del primero sería inventar el soporte de uno.
    vistos_de_nodo = {}
    for par in sorted(vistos):
        vistos_de_nodo.setdefault(nodo_de[par], []).append(par)

    confirmados, faltan = [], {"la_vista": [], "sin_concluir": []}
    for nodo_par in declarados:
        casados = vistos_de_nodo.get(nodo_par)
        if casados:
            vistos_de_nodo[nodo_par] = casados[1:]
            confirmados.append(list(nodo_par))
            continue
        # No se ve el cable: sólo se le achaca a la vista cuando sus dos puntas son equipos
        # que ella sondea y ya están en ella.
        if all(_es_equipo_de_red(tipo_de.get(p))
               and _la_vista_sondea(tipo_de.get(p) or {})
               and p in objetos for p in nodo_par):
            faltan["la_vista"].append(list(nodo_par))
        else:
            faltan["sin_concluir"].append(list(nodo_par))
    # Lo que la vista ve y el plano no declara (o declara de menos): los enlaces que sobran,
    # uno por cada par de puntas visto que quedó sin casar, con el soporte que la vista le dio a
    # ese par y no al del primero de ellos.
    sobran = []
    for nodo_par in sorted(vistos_de_nodo):
        for par in vistos_de_nodo[nodo_par]:
            soporte = soporte_de.get(par)
            nombre = NETXMS_PROTOCOLO_NOMBRES.get(soporte, str(soporte or "")) if soporte else ""
            sobran.append({"cable": list(nodo_par), "soporte": nombre})

    return {
        "equipos_en_la_vista": len(objetos),
        "cables_declarados": len(declarados),
        "cables_vistos": len(vistos),
        "confirmados": confirmados,
        "faltan": faltan,
        "sobran": sobran,
        "fuera_de_la_vista": list(fuera),
        "coincide": not sobran and not faltan["la_vista"] and not faltan["sin_concluir"],
    }



BANDERAS_QUE_EL_MAPA_ENSENA = ("showStatusIcon", "showStatusFrame", "showStatusBackground")


def netxms_mapa_banderas(objeto: dict | None) -> dict | None:
    """El cuerpo que enciende el marco y el fondo de estado, o None si ya están puestos.

    Las banderas viajan con nombre y apellido (`showStatusFrame`), no como número: el
    `PATCH` del API reemplaza el objeto de banderas entero, así que se devuelven todas
    las que el mapa tiene —las que trae de fábrica uno recién hecho, si todavía no hay
    ninguna— con las tres encendidas. Sólo se manda cuando alguna está apagada, para que
    el `apply` siga sin tocar nada la segunda vez.
    """
    vivas = dict((objeto or {}).get("flags") or {})
    if not vivas:
        vivas = {"showStatusIcon": True}
    if all(vivas.get(b) is True for b in BANDERAS_QUE_EL_MAPA_ENSENA):
        return None
    for b in BANDERAS_QUE_EL_MAPA_ENSENA:
        vivas[b] = True
    return {"flags": vivas}


def netxms_mapa_ops(lab: dict, nodes: list[dict], censo: list | None, actual: dict | None,
                    api: str, id_mapa, fichas: list | None = None,
                    interfaces: list | None = None, svg: str | None = None,
                    comentarios: str = "", objeto: dict | None = None,
                    forzar: bool = False) -> dict:
    """Lo que hay que escribir para que el mapa de la vista sea el plano del laboratorio.

    Sólo se escribe si el mapa que hay no es ya el que el plano pide: la segunda pasada no
    toca nada. Los equipos del plano que la vista no conoce no se dibujan (y sus cables
    tampoco) y salen en `pendientes`, que es lo que se dice en voz alta.

    `fichas` e `interfaces` son las dos lecturas con las que cada cable queda atado a la
    interfaz por la que sale (`netxms_interfaces_de`); sin ellas el mapa se dibuja igual,
    pero sus cables unen dos iconos y no dicen por dónde van. `comentarios` es el comentario
    del objeto tal y como lo tiene la vista: ahí viaja la huella de lo que el motor escribió
    la última vez, que es lo que distingue un ajuste a mano de un cambio del plano.
    """
    objetos, faltan = netxms_objetos_de(nodes, censo)
    if svg is None:
        svg = plano.plano(lab, "topologia")
    atadas = netxms_interfaces_de(nodes, censo, fichas, interfaces)
    deseado = mapa.contenido(lab, svg, objetos, atadas)
    # Las interfaces que de verdad quedaron atadas: cuántas puntas de los cables generados
    # traen la interfaz de la que salen. Contar las interfaces que la vista le ha descubierto
    # a cada equipo diría de más —entran `lo`, la de gestión y las de puertos cuyos cables no
    # salen en el mapa— y no diría cuántas puntas quedaron atadas, que es lo que se comprueba.
    cuantas = sum(1 for enlace in deseado["links"] for punta in ("interface1", "interface2")
                  if int(enlace.get(punta) or 0))
    # Las áreas son las cajas del plano y los rótulos, las cajas de texto: la ficha de cada
    # equipo y el nombre y el bloque de cada zona. Contar por todo lo que no es un equipo y
    # llamarlo «áreas» es contar mal lo que se está mirando.
    cajas = sum(1 for e in deseado["elements"] if int(e.get("type") or 0) == mapa.ELEMENTO_ADORNO)
    rotulos = sum(1 for e in deseado["elements"] if int(e.get("type") or 0) == mapa.ELEMENTO_TEXTO)
    # La vista sabe qué objetos existen: sin eso, un equipo que alguien colocó a mano en el
    # mapa no se distingue de un resto de un objeto borrado, y el siguiente `apply` lo barría.
    vivos = {int(o["id"]) for o in censo or [] if (o or {}).get("id")}
    cuenta = {"equipos": len(objetos), "interfaces": cuantas, "cables": len(deseado["links"]),
              "areas": cajas, "rotulos": rotulos,
              "ajenos": mapa.iconos_ajenos(actual, deseado, vivos)}
    escribir = mapa.que_escribir(actual, deseado, netxms_huella_guardada(comentarios),
                                 vivos, forzar=forzar)
    banderas = netxms_mapa_banderas(objeto)
    if not escribir["dibujo"] and not escribir["huella"] and banderas is None:
        return {"ops": [], "pendientes": faltan, "motivo": escribir["motivo"], **cuenta}
    ops = []
    if escribir["dibujo"]:
        ops.append({
            "cmd": netxms_mapa_escribir_cmd(api, id_mapa),
            "cuerpo": mapa.cuerpo(deseado),
            "effect": (f"colocar el mapa {lab.get('lab')} como el plano: "
                       f"{len(objetos)} equipos, {len(deseado['links'])} cables y "
                       f"{cajas} áreas"),
        })
    if escribir["huella"]:
        # Va en su propia petición porque el API no admite el comentario en el `PUT` del
        # dibujo; cuando el dibujo ya es el del plano, es la única que se manda.
        #
        # `PATCH` y no `PUT`: el API documenta el `PUT` para tocar un objeto, pero el
        # servicio en pie responde 405 y no escribe nada —ni el comentario ni las
        # banderas—. Comprobado contra el servicio de verdad, con el mapa del laboratorio.
        ops.append({
            "cmd": netxms_cmd(api, f"/objects/{int(id_mapa)}", "PATCH"),
            "cuerpo": json.dumps({"comments": f"{netxms_marca_de(str(lab.get('lab') or ''))} "
                                             f"{HUELLA_EN_EL_MAPA}{mapa.huella(deseado)}"}),
            "effect": "dejar en el mapa la huella de lo que el motor escribió",
        })
    if banderas is not None:
        ops.append({
            "cmd": netxms_cmd(api, f"/objects/{int(id_mapa)}", "PATCH"),
            "cuerpo": json.dumps(banderas),
            "effect": "encender en el mapa el marco y el fondo de estado",
        })
    return {
        "motivo": ("encender el marco y el fondo de estado"
                   if not escribir["dibujo"] and not escribir["huella"] else escribir["motivo"]),
        "ops": ops,
        "pendientes": faltan, **cuenta,
    }
