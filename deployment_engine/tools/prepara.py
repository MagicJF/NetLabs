# PROPÓSITO:   decir, ANTES de desplegar nada, si el nodo señalado puede hospedar
#              netlabs: que la API responde con el token, que el nodo y los depósitos
#              son los declarados, que están las dos imágenes, que la red de gestión
#              tiene su dirección y que el camino del túnel tiene a dónde llegar.
#              Es la mitad barata de «lo que no se demuestra, no se ha hecho» aplicada
#              al sitio: un nodo recién instalado falla en el `apply` veinte minutos
#              más tarde por algo que se ve en dos segundos.
# INVARIANTES: sólo habla por la API (AGENTS.md §3.1); no escribe nada en el hipervisor
#              salvo cuando se le pide `--arregla` (contenido de los depósitos y plantilla
#              por `aplinfo`) o `--acceso` (usuario, token y ACL del motor, por el API de
#              acceso con una sesión de superusuario). El token NO se crea por SSH ni con
#              `pveum`: el API sabe hacerlo con `POST /access/ticket`.
#              No es un sexto camino: es el mismo `tasks/pve.yml` en modo lectura, con
#              `urllib` y sin Ansible para poder correr sin playbook.
# LÍMITES:     no puede comprobar el NAT del puente (no hay API para él): dice dónde
#              se pone y quién lo pone (`instalacion/prepara-nodo.sh`).
# VER:         docs/instalacion.md; deployment_engine/instalacion/prepara-nodo.sh

from __future__ import annotations

import ipaddress
import json
import pathlib
import secrets as _azar
import socket
import ssl
import time
import urllib.error
import urllib.request

import identity

MARCA = "netlabs site=management"

BIEN = "bien"
MAL = "falla"
AVISO = "aviso"


# La decisión de comprobar el certificado es del SITIO, no de cada llamada: guardada
# aquí la respetan todas —antes sólo la miraba `/version` y las demás desactivaban la
# comprobación aunque el sitio la exigiera, viajando el token sin verificar.
_TLS = {"verify": False}


def _api(secrets: dict, ruta: str, metodo: str = "GET", cuerpo: dict | None = None,
         verify_tls: bool | None = None):
    """Una llamada al API del nodo, con el mismo idioma que `tasks/pve.yml`."""
    base = f"https://{secrets['pve_nodo']}:{secrets['pve_puerto']}/api2/json"
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    peticion = urllib.request.Request(base + ruta, data=datos, method=metodo)
    peticion.add_header(
        "Authorization",
        f"PVEAPIToken={secrets['pve_token_id']}={secrets['pve_token_secreto']}")
    if datos is not None:
        peticion.add_header("Content-Type", "application/json")
    verificar = _TLS["verify"] if verify_tls is None else verify_tls
    contexto = None if verificar else ssl._create_unverified_context()
    with urllib.request.urlopen(peticion, timeout=15, context=contexto) as respuesta:
        return json.loads(respuesta.read().decode()).get("data")


def _api_sesion(secrets: dict, ruta: str, metodo: str = "GET", cuerpo: dict | None = None,
                sesion: dict | None = None):
    """Una llamada con sesión (`ticket`), para lo que sólo un superusuario puede hacer.

    El token del motor no sirve para crearse a sí mismo: la primera vez no hay token.
    Lo que sí hay en un nodo recién instalado es la cuenta con la que entró quien lo
    instaló, y el API la acepta con `POST /access/ticket`.
    """
    base = f"https://{secrets['pve_nodo']}:{secrets['pve_puerto']}/api2/json"
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    peticion = urllib.request.Request(base + ruta, data=datos, method=metodo)
    if sesion:
        peticion.add_header("Cookie", f"PVEAuthCookie={sesion['ticket']}")
        if metodo != "GET":
            peticion.add_header("CSRFPreventionToken", sesion["csrf"])
    if datos is not None:
        peticion.add_header("Content-Type", "application/json")
    contexto = None if _TLS["verify"] else ssl._create_unverified_context()
    with urllib.request.urlopen(peticion, timeout=20, context=contexto) as respuesta:
        return json.loads(respuesta.read().decode()).get("data")


def _sesion(secrets: dict) -> dict:
    """La sesión de superusuario que autoriza crear el acceso del motor."""
    datos = _api_sesion(secrets, "/access/ticket", "POST",
                        {"username": secrets["pve_super_usuario"],
                         "password": secrets["pve_super_clave"]})
    return {"ticket": datos["ticket"], "csrf": datos["CSRFPreventionToken"]}


def _secreto_nuevo() -> str:
    return _azar.token_urlsafe(24)


def asegura_acceso(secrets: dict) -> str:
    """Deja el usuario, el token y la ACL del motor, y devuelve el secreto del token.

    Es idempotente de la manera en que puede serlo: si el usuario ya existe no se
    vuelve a crear, y si el token existe se ROTA (el API no devuelve el secreto de un
    token ya creado, así que la única forma de tener uno que valga es emitir otro).
    """
    sesion = _sesion(secrets)
    usuario = secrets["pve_token_id"].split("!", 1)[0]
    nombre_token = secrets["pve_token_id"].split("!", 1)[1]
    usuarios = {u.get("userid") for u in _api_sesion(secrets, "/access/users", sesion=sesion) or []}
    if usuario not in usuarios:
        print(f"creando el usuario {usuario}")
        _api_sesion(secrets, "/access/users", "POST",
                    {"userid": usuario, "password": _secreto_nuevo(), "enable": 1,
                     "comment": "netlabs: el motor"}, sesion=sesion)
    tokens = _api_sesion(secrets, f"/access/users/{usuario}/token", sesion=sesion) or []
    if any(t.get("tokenid") == nombre_token for t in tokens):
        print(f"rotando el token {usuario}!{nombre_token}")
        _api_sesion(secrets, f"/access/users/{usuario}/token/{nombre_token}", "DELETE",
                    sesion=sesion)
    print(f"creando el token {usuario}!{nombre_token} (hereda los permisos del usuario)")
    datos = _api_sesion(secrets, f"/access/users/{usuario}/token/{nombre_token}", "POST",
                        {"privsep": 0, "comment": "netlabs: el motor"}, sesion=sesion)
    print(f"dando Administrator en / a {usuario}")
    _api_sesion(secrets, "/access/acl", "PUT",
                {"path": "/", "roles": "Administrator", "users": usuario, "propagate": 1},
                sesion=sesion)
    return datos["value"]


def _apunta(anfitrion: str, puerto) -> bool:
    try:
        with socket.create_connection((anfitrion, int(puerto)), timeout=5):
            return True
    except OSError:
        return False


def version_suficiente(instalada: str, minima: str) -> bool:
    """¿La versión del nodo sirve para el motor? Se comparan números, no textos.

    Se exige al menos `mayor.menor`: el motor usa `/nodes/<nodo>/network` con cuerpo
    JSON y tareas, y `aplinfo`, que están desde la 8.0. Comparar cadenas daría
    «8.10» < «8.9», que es justo el error que se quiere evitar.
    """
    def trozos(texto: str) -> tuple[int, int]:
        partes = str(texto).strip().split(".")
        try:
            return int(partes[0]), int(partes[1] if len(partes) > 1 else 0)
        except (ValueError, IndexError):
            return (0, 0)

    return trozos(instalada) >= trozos(minima)


def _mascara_en_puntos(mascara: str) -> str:
    """'16' o '255.255.0.0' → '255.255.0.0'. Lo que no se entiende, se deja igual."""
    texto = str(mascara).strip()
    if texto.isdigit():
        try:
            return str(ipaddress.ip_network(f"0.0.0.0/{int(texto)}").netmask)
        except ValueError:
            return texto
    return texto


def desvio_de_hora(reloj_del_nodo: float, reloj_local: float) -> float:
    """Cuántos segundos se separan los dos relojes, en valor absoluto."""
    return abs(float(reloj_del_nodo) - float(reloj_local))


def es_pool_ausente(exc: BaseException) -> bool:
    """¿El fallo al leer el pool dice que no está, o dice otra cosa?

    Sólo el 404 es inexistencia. Un 403 es un permiso que falta —y AGENTS.md §7 manda
    decir la ruta y parar, no presentarlo como un pool que aún no se ha creado—, y una
    caída de red tampoco es lo mismo: contarlos todos como «no existe» dejaba el parte
    en verde con el token sin permiso.
    """
    return isinstance(exc, urllib.error.HTTPError) and exc.code == 404


def invitados_del_pool(miembros) -> list[int]:
    """Los vmid de los INVITADOS del pool, en orden y sin duplicados.

    Un pool admite almacenes entre sus miembros y ésos no tienen `vmid`: pasarlos a
    entero reventaba el parte antes de pintarlo, con una traza en vez del diagnóstico.
    También se aceptan vmid sueltos, porque el API no siempre contesta lo mismo.
    """
    vistos: list[int] = []
    for miembro in miembros or []:
        vmid = miembro.get("vmid") if isinstance(miembro, dict) else miembro
        if vmid is None:
            continue
        try:
            numero = int(vmid)
        except (TypeError, ValueError):
            continue
        if numero not in vistos:
            vistos.append(numero)
    return vistos


def _volumenes(secrets: dict, nodo: str, deposito: str, tipo: str) -> list[str]:
    datos = _api(secrets, f"/nodes/{nodo}/storage/{deposito}/content?content={tipo}")
    return [item.get("volid", "") for item in datos or []]


def comprobaciones(env: dict, secrets: dict) -> list[dict]:
    """El parte, en orden: cada línea dice qué se miró y qué se encontró."""
    proxmox = env["proxmox"]
    gestion = env["management"]
    fuera: list[dict] = []

    def anota(estado: str, que: str, detalle: str = "", arreglo: str = "") -> None:
        fuera.append({"estado": estado, "que": que, "detalle": detalle, "arreglo": arreglo})

    for clave in ("pve_nodo", "pve_puerto", "pve_token_id", "pve_token_secreto"):
        if not secrets.get(clave):
            return [{"estado": MAL, "que": f"secrets.yml: falta {clave}",
                     "detalle": "", "arreglo": "rellena la sección del hipervisor"}]

    try:
        version = _api(secrets, "/version", verify_tls=proxmox.get("verify_tls", False))
        anota(BIEN, f"API en https://{secrets['pve_nodo']}:{secrets['pve_puerto']}",
              f"Proxmox VE {version.get('version')} ({version.get('release')})")
        minima = str(proxmox.get("min_version", "8.0"))
        if not version_suficiente(version.get("version", ""), minima):
            anota(MAL, f"el nodo es {version.get('version')} y el motor pide {minima} o más",
                  "las llamadas que usa (red con cuerpo JSON, aplinfo) existen desde la 8.0",
                  "actualiza el nodo antes de desplegar")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        anota(MAL, "la API del nodo no responde con este token", str(exc),
              "revisa pve_nodo/pve_puerto y el token (PVEAdmin en /)")
        return fuera

    nombres = [n["node"] for n in _api(secrets, "/nodes") or []]
    if proxmox["node"] in nombres:
        anota(BIEN, f"el nodo declarado existe: {proxmox['node']}", ", ".join(nombres))
    else:
        anota(MAL, f"netlabs.yml dice que el nodo es «{proxmox['node']}»",
              f"la API sólo conoce {', '.join(nombres)}",
              f"pon `node: {nombres[0]}`" if nombres else "el clúster no tiene nodos")
        return fuera
    nodo = proxmox["node"]

    depositos = {s["storage"]: s.get("content", "") for s in _api(secrets, "/storage") or []}

    # Las dos imágenes: la plantilla LXC y el disco del CHR. El motor no las inventa.
    plantilla = str(proxmox["template_lxc"])
    deposito_plantilla, _, ruta_plantilla = plantilla.partition(":")
    if deposito_plantilla in depositos and "vztmpl" in depositos[deposito_plantilla]:
        presentes = _volumenes(secrets, nodo, deposito_plantilla, "vztmpl")
        if plantilla in presentes:
            anota(BIEN, f"plantilla LXC presente: {plantilla}")
        else:
            anota(MAL, f"falta la plantilla LXC {plantilla}",
                  f"hay {len(presentes)} plantillas en {deposito_plantilla}",
                  "descárgala con «./netlabs prepara --arregla»")
    else:
        anota(MAL, f"el depósito {deposito_plantilla} no admite plantillas (vztmpl)",
              f"contenidos: {depositos.get(deposito_plantilla, 'no existe')}",
              "cambia `proxmox.template_lxc` o habilita el contenido en ese almacén")

    deposito_imagen = proxmox["storage"]
    if deposito_imagen in depositos:
        presentes = _volumenes(secrets, nodo, deposito_imagen, "import")
        esperado = f"{deposito_imagen}:import/{proxmox['template_router']}"
        if esperado in presentes:
            anota(BIEN, f"imagen del router presente: {esperado}")
        else:
            anota(MAL, f"falta la imagen del router {esperado}",
                  "el API no sabe descomprimir el .zip de MikroTik",
                  "ejecuta prepara-nodo.sh en el nodo (o deja el .raw en "
                  f"/var/lib/vz/import/{proxmox['template_router']})")
    else:
        anota(MAL, f"el depósito {deposito_imagen} no existe")

    contenidos_invitados = str(depositos.get(proxmox["storage_guests"], ""))
    if proxmox["storage_guests"] in depositos and (
            "rootdir" in contenidos_invitados or "images" in contenidos_invitados):
        anota(BIEN, f"discos de invitados en {proxmox['storage_guests']}")
    else:
        anota(MAL, f"el depósito {proxmox['storage_guests']} no admite discos",
              f"contenidos: {contenidos_invitados or 'no existe'}",
              "cambia `proxmox.storage_guests` o habilita rootdir/images en él")

    # La red de gestión: el puente tiene que existir, llevar NUESTRA marca y tener la
    # dirección que sus invitados van a usar como puerta.
    redes = {r["iface"]: r for r in _api(secrets, f"/nodes/{nodo}/network") or []}
    puente = redes.get(gestion["bridge"])
    if not puente:
        anota(MAL, f"no existe el puente {gestion['bridge']}",
              f"redes: {', '.join(sorted(redes))}",
              "lo crea `./netlabs apply --site` (con su dirección, por el API); "
              "el NAT lo pone prepara-nodo.sh")
    else:
        comentario = puente.get("comments") or ""
        if MARCA in comentario:
            anota(BIEN, f"el puente {gestion['bridge']} lleva la marca del sitio")
        else:
            anota(MAL, f"el puente {gestion['bridge']} existe y no lleva «{MARCA}»",
                  comentario or "sin comentario",
                  "es de otro: elige otro puente o retíralo a mano")
        # La puerta del puente es la que el sitio DECLARA, no la primera del tramo: es la
        # misma que el plan da a los invitados, y una distinta los dejaría sin salida.
        # Se comparan dirección Y máscara: con la dirección bien y la máscara corta, el
        # nodo no tiene vuelta hacia los invitados que no caen en ese tramo.
        try:
            puerta = identity.puerta_de_gestion(gestion)
        except identity.LabError as exc:
            anota(MAL, "netlabs.yml: la puerta de gestión no vale", str(exc),
                  "corrige `management.gateway` para que sea una dirección de equipo "
                  "de `management.address_space`")
        else:
            direccion = str(puente.get("address") or "")
            mascara = str(puente.get("netmask") or "")
            # El API devuelve la máscara en bits ('16'); `puerta` la lleva en puntos.
            if direccion == puerta["address"] and _mascara_en_puntos(mascara) == puerta["netmask"]:
                anota(BIEN, f"{gestion['bridge']} tiene la puerta "
                            f"{puerta['address']}/{puerta['netmask']}")
            else:
                anota(MAL, f"{gestion['bridge']} no tiene la puerta "
                           f"{puerta['address']}/{puerta['netmask']}",
                      f"address: {direccion or 'ninguna'}, "
                      f"netmask: {mascara or 'ninguna'}",
                      "la pone `./netlabs apply --site` al crear el puente")

    # La hora del nodo: un reloj desviado caduca los testigos del API y descoloca las
    # marcas de tiempo de los informes, y el síntoma no se parece a «la hora».
    try:
        reloj = _api(secrets, f"/nodes/{nodo}/time") or {}
        desvio = desvio_de_hora(reloj.get("time", 0), time.time())
        if desvio > 120:
            anota(MAL, f"la hora del nodo va {int(desvio)} s desviada",
                  f"{reloj.get('localtime', '?')} ({reloj.get('timezone') or 'sin zona'})",
                  "pon en hora el nodo (chrony/systemd-timesyncd) antes de desplegar")
        elif not (reloj.get("timezone") or "").strip():
            anota(AVISO, "el nodo no declara zona horaria",
                  reloj.get("localtime", ""), "no impide desplegar; los informes salen en UTC")
        else:
            anota(BIEN, f"la hora del nodo cuadra (desvío {int(desvio)} s)",
                  f"{reloj.get('localtime', '')} {reloj.get('timezone', '')}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        anota(AVISO, "no se pudo leer la hora del nodo", str(exc))

    if env.get("salida", {}).get("uplink"):
        salida = env["salida"]["uplink"]
        if salida in redes:
            # Una pata sin puerta declarada no enruta nada: el NAT se queda sin salida y
            # el invitado de gestión no alcanza el nodo de control. Es el fallo que más
            # caro sale, porque el mensaje que aparece luego habla de internet, no de esto.
            # El API del nodo no publica la puerta de una interfaz (medido: `vmbr0` sale
            # sin `gateway` aunque la tenga), así que aquí no se puede demostrar. Se dice
            # lo que sí consta y se avisa de lo que queda por confirmar, en vez de dar por
            # bueno un NAT que puede no tener salida.
            if (redes[salida].get("gateway") or "").strip():
                anota(BIEN, f"la pata pública declarada existe: {salida}",
                      f"puerta {redes[salida]['gateway']}")
            else:
                anota(AVISO, f"la pata pública declarada existe: {salida}",
                      "su puerta no la publica el API: el NAT no se puede confirmar por aquí",
                      "si el invitado de gestión no sale a internet, mira la puerta de esa pata")
        else:
            anota(AVISO, f"la pata pública {salida} no aparece en las redes del nodo",
                  ", ".join(sorted(redes)), "revísalo si el laboratorio declara salida")

    # La traducción de los DOS espacios es del nodo y no se puede leer por el API —no hay
    # API para `iptables`—, así que aquí no se da por buena: se dice qué tiene que haber y
    # que lo pone el guion del nodo, y el apply lo prueba saliendo de verdad desde el router
    # de cada sede. Un nodo preparado a medias (sólo la gestión) despliega laboratorios que
    # no resuelven un nombre, y el síntoma no se parece a su causa.
    espacios_nat = [gestion["address_space"]]
    if env.get("salida", {}).get("address_space"):
        espacios_nat.append(env["salida"]["address_space"])
    anota(AVISO, "el NAT de los dos espacios no se comprueba por el API",
          f"espacios: {', '.join(espacios_nat)}",
          "los pone `deployment_engine/instalacion/prepara-nodo.sh` en el nodo, en la misma "
          "unidad; el apply prueba la salida desde el router de cada sede (plan.salidas)")

    # El filtro que separa la salida de la casa tampoco se lee por el API, y es la mitad
    # del ADR 0018 que no se puede dar por hecha porque el NAT esté puesto: sin él el
    # laboratorio alcanza la red de gestión y la LAN del nodo. Lo pone el mismo guion.
    if env.get("salida", {}).get("address_space"):
        anota(AVISO, "el filtro de la salida no se comprueba por el API",
              f"espacio aislado: {env['salida']['address_space']}",
              "lo pone el mismo `prepara-nodo.sh` en la unidad `netlabs-nat.service`; si "
              "alguien reescribe la unidad a mano, la salida vuelve a la casa")

    # El destino del sondeo de salida lo declara el sitio (no se deriva de `dns.servers`):
    # sin él no hay paquete con el que demostrar que una sede sale, y el `check` lo
    # rechaza antes de que nadie despliegue.
    if env.get("salida") and not env["salida"].get("prueba"):
        anota(AVISO, "el sitio declara salida y no declara su destino de sondeo",
              "falta `salida.prueba` en netlabs.yml",
              "una dirección pública que conteste a ICMP por la pata de salida; el apply "
              "pregunta por la calle a ese destino y sin él una sede no se puede probar")

    # El camino del túnel: la clave la crea el primer `apply --site`; lo que se
    # comprueba aquí es que hay a dónde llegar y que la entrada está instalada.
    tunel = gestion["tunnel"]
    clave = pathlib.Path(tunel["key"]).expanduser()
    if clave.exists() and clave.with_suffix(".pub").exists():
        anota(BIEN, f"clave del túnel: {clave}")
    else:
        anota(AVISO, f"la clave del túnel aún no existe ({clave})",
              "la crea `./netlabs apply --site` la primera vez")
    anfitrion = secrets.get("pve_tunnel_salida_host")
    puerto = secrets.get("pve_tunnel_salida_puerto")
    if anfitrion and _apunta(anfitrion, puerto):
        anota(BIEN, f"la salida del túnel escucha en {anfitrion}:{puerto}")
    else:
        anota(MAL, f"no hay quien escuche en {anfitrion}:{puerto} (la salida del túnel)",
              "el invitado de gestión abre ahí su túnel inverso",
              "revisa pve_tunnel_salida_host/puerto y que el sshd de esa máquina acepte "
              "la clave del túnel")

    # El pool del sitio es del sitio: si hay dentro invitados que no son su invitado de
    # gestión, es que alguien metió algo a mano y el motor no debe borrarlo ni contarlo.
    pool = gestion.get("pool")
    if pool:
        ruta_pool = f"/pools/{pool}"
        # `/pools/<pool>` contesta un objeto con `members` (no una lista), 404 si el pool
        # aún no existe y 403 si al token le falta el permiso. Sólo el 404 es ausencia:
        # los demás se dicen con su ruta y paran, porque un parte que llama «inexistente»
        # a lo que no pudo leer recomienda la reparación equivocada.
        datos_pool = None
        ausente = False
        try:
            datos_pool = _api(secrets, ruta_pool)
        except urllib.error.HTTPError as exc:
            if es_pool_ausente(exc):
                ausente = True
            else:
                anota(MAL, f"no se pudo leer el pool {pool}: {exc}", ruta_pool,
                      f"da al token el privilegio Pool.Audit sobre {ruta_pool}; "
                      "un permiso que falta no se rodea")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            anota(MAL, f"no se pudo leer el pool {pool}", str(exc),
                  "revisa la conexión con el nodo antes de desplegar")
        if ausente:
            anota(AVISO, f"el pool {pool} aún no existe",
                  f"{ruta_pool} contesta 404",
                  "lo crea `./netlabs apply --site`")
        elif datos_pool is not None:
            miembros = (datos_pool.get("members") if isinstance(datos_pool, dict)
                        else datos_pool) or []
            # Sólo los invitados tienen nombre en `/cluster/resources`; un almacén del
            # pool no aparece ahí y su vmid no existe.
            vmids = invitados_del_pool(miembros)
            nombres = {g["vmid"]: g["name"] for g in
                       (_api(secrets, "/cluster/resources?type=vm") or [])}
            ajenos = sorted(nombres.get(v, str(v)) for v in vmids
                            if nombres.get(v) != gestion["guest"])
            if ajenos:
                anota(AVISO, f"el pool {pool} tiene invitados que no son del motor",
                      ", ".join(ajenos),
                      "se dejan como están; el motor no borra lo que no declaró")
            elif vmids:
                anota(BIEN, f"el pool {pool} sólo tiene su invitado de gestión")
            else:
                anota(AVISO, f"el pool {pool} existe y está vacío",
                      "no hay ningún invitado dentro",
                      "lo llena `./netlabs apply --site`, no hace falta crearlo")

    credencial = (secrets.get("credenciales") or {}).get(gestion["guest"]) or {}
    if isinstance(credencial, str):
        # La forma corta del motor: la clave a secas, y el usuario es `admin` —el mismo
        # defecto que aplica `netxms_entrar.yml`—. Un MAPA sin `usuario` no vale: allí
        # se busca `credenciales[<invitado>].usuario` y el despliegue se para.
        credencial = {"usuario": "admin", "clave": credencial} if credencial else {}
    if credencial.get("usuario") and credencial.get("clave"):
        anota(BIEN, f"credencial del servicio de gestión ({gestion['guest']}) declarada")
    else:
        anota(MAL, f"secrets.yml no tiene credenciales.{gestion['guest']} completa",
              "hace falta `usuario` y `clave`",
              "añádela (o escríbela en forma corta: `credenciales: {"
              f"{gestion['guest']}: «la clave»}}`), que usa `admin`")

    return fuera


def _pintar(parte: list[dict]) -> int:
    simbolo = {BIEN: "✔", MAL: "✘", AVISO: "·"}
    for item in parte:
        linea = f" {simbolo[item['estado']]} {item['que']}"
        if item.get("detalle"):
            linea += f"  —  {item['detalle']}"
        print(linea)
        if item["estado"] != BIEN and item.get("arreglo"):
            print(f"     → {item['arreglo']}")
    fallos = sum(1 for i in parte if i["estado"] == MAL)
    avisos = sum(1 for i in parte if i["estado"] == AVISO)
    print()
    if fallos:
        print(f"{fallos} cosa(s) que impiden desplegar"
              + (f", {avisos} aviso(s)" if avisos else ""))
    else:
        print("el nodo está en condiciones de hospedar laboratorios"
              + (f" ({avisos} aviso(s))" if avisos else ""))
    return 1 if fallos else 0


def _arreglos(env: dict, secrets: dict) -> None:
    """Lo que el API SÍ sabe preparar: el contenido de los depósitos y la plantilla."""
    proxmox = env["proxmox"]
    depositos = {s["storage"]: s for s in _api(secrets, "/storage") or []}
    deseado: dict[str, set[str]] = {}
    for deposito, tipo in ((str(proxmox["template_lxc"]).split(":", 1)[0], "vztmpl"),
                           (proxmox["storage"], "import")):
        # El mismo almacén puede hacer de los dos (es lo normal: `local`): se SUMAN los
        # contenidos que necesita, no se pisa el primero con el segundo.
        deseado.setdefault(deposito, set()).add(tipo)
    for deposito, tipos in deseado.items():
        actual = depositos.get(deposito)
        if not actual:
            continue
        contenido = [c for c in str(actual.get("content", "")).split(",") if c]
        falta = sorted(t for t in tipos if t not in contenido)
        if not falta:
            continue
        nuevo = ",".join(sorted(set(contenido + list(tipos))))
        print(f"habilitando {', '.join(falta)} en el depósito {deposito} (queda: {nuevo})")
        _api(secrets, f"/storage/{deposito}", "PUT", {"content": nuevo},
             verify_tls=proxmox.get("verify_tls", False))


def _descargar_plantilla(env: dict, secrets: dict) -> None:
    proxmox = env["proxmox"]
    deposito, _, fichero = str(proxmox["template_lxc"]).partition(":")
    # `aplinfo` quiere el NOMBRE del fichero, no el volumen con su tipo delante: con
    # `vztmpl/…` contesta 400 y la reparación deja el nodo sin plantilla.
    fichero = pathlib.PurePosixPath(fichero).name
    print(f"descargando {fichero} en {deposito} por el API (aplinfo)…")
    upid = _api(secrets, f"/nodes/{proxmox['node']}/aplinfo", "POST",
                {"storage": deposito, "template": fichero})
    # El API contesta con una TAREA: sin esperarla, la comprobación que viene detrás
    # dice «falta la plantilla» mientras la descarga va por la mitad y el parte sale en
    # rojo sobre una reparación que está funcionando. Se sondea con tope, no se duerme.
    final = time.time() + 300
    while upid and time.time() < final:
        estado = _api(secrets, f"/nodes/{proxmox['node']}/tasks/{upid}/status") or {}
        if estado.get("status") == "stopped":
            if estado.get("exitstatus") != "OK":
                raise RuntimeError(f"la descarga no terminó bien: {estado.get('exitstatus')}")
            print(f"plantilla descargada: {fichero}")
            return
        time.sleep(3)
    raise RuntimeError("la descarga de la plantilla no terminó en cinco minutos")


def ejecutar(env: dict, secrets: dict, arregla: bool = False,
             acceso: bool = False) -> int:
    print(f"sitio: {env['management']['bridge']} · "
          f"{env['management']['address_space']} · hipervisor {secrets['pve_nodo']}\n")
    secrets = dict(secrets)
    # La comprobación del certificado la declara el sitio una vez y vale para todo.
    _TLS["verify"] = bool(env.get("proxmox", {}).get("verify_tls", False))
    if acceso:
        faltan = [c for c in ("pve_super_usuario", "pve_super_clave") if not secrets.get(c)]
        if faltan:
            print(f"para crear el acceso hacen falta en secrets.yml: {', '.join(faltan)}")
            return 1
        try:
            valor = asegura_acceso(secrets)
        except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
            print(f"no se pudo crear el acceso por el API: {exc}")
            return 1
        # El token que acaba de nacer es el que vale: comprobar con el viejo es comprobar
        # con una credencial que ya no existe (en un nodo nuevo, con una que nunca existió).
        secrets["pve_token_secreto"] = valor
        print(f"\nel secreto del token (el API no lo vuelve a enseñar). Guárdalo en "
              f"secrets.yml:\n\n  pve_token_secreto: {valor}\n")

    try:
        parte = comprobaciones(env, secrets)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        # Una consulta que revienta es un diagnóstico, no un rastro de pila: sin esto,
        # un token sin permiso para `/storage` acababa en excepción y sin decir cuál.
        parte = [{"estado": MAL, "que": "una consulta del parte falló", "detalle": str(exc),
                  "arreglo": "revisa el token y los permisos del nodo"}]

    if arregla:
        try:
            _arreglos(env, secrets)
            # Se vuelve a mirar DESPUÉS de habilitar los contenidos y es ese parte el que
            # decide si hay que descargar: el anterior puede decir «no admite plantillas»
            # y entonces la descarga no se haría nunca en el primer intento.
            parte = comprobaciones(env, secrets)
            if any("plantilla LXC" in i["que"] and i["estado"] == MAL for i in parte):
                _descargar_plantilla(env, secrets)
        except (urllib.error.URLError, OSError, ValueError, RuntimeError) as exc:
            print(f"el arreglo por el API no salió: {exc}")
        try:
            parte = comprobaciones(env, secrets)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            parte = [{"estado": MAL, "que": "una consulta del parte falló", "detalle": str(exc),
                      "arreglo": "revisa el token y los permisos del nodo"}]
        if all(i["estado"] == BIEN for i in parte):
            print("nada quedaba que arreglar por el API; lo demás es del nodo "
                  "(instalacion/prepara-nodo.sh)\n")
    return _pintar(parte)
