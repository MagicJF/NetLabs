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
            if direccion == puerta["address"] and mascara == puerta["netmask"]:
                anota(BIEN, f"{gestion['bridge']} tiene la puerta "
                            f"{puerta['address']}/{puerta['netmask']}")
            else:
                anota(MAL, f"{gestion['bridge']} no tiene la puerta "
                           f"{puerta['address']}/{puerta['netmask']}",
                      f"address: {direccion or 'ninguna'}, "
                      f"netmask: {mascara or 'ninguna'}",
                      "la pone `./netlabs apply --site` al crear el puente")

    if env.get("salida", {}).get("uplink"):
        salida = env["salida"]["uplink"]
        if salida in redes:
            anota(BIEN, f"la pata pública declarada existe: {salida}")
        else:
            anota(AVISO, f"la pata pública {salida} no aparece en las redes del nodo",
                  ", ".join(sorted(redes)), "revísalo si el laboratorio declara salida")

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
