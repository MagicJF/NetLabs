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
import urllib.error
import urllib.request

MARCA = "netlabs site=management"

BIEN = "bien"
MAL = "falla"
AVISO = "aviso"


def _api(secrets: dict, ruta: str, metodo: str = "GET", cuerpo: dict | None = None,
         verify_tls: bool = False):
    """Una llamada al API del nodo, con el mismo idioma que `tasks/pve.yml`."""
    base = f"https://{secrets['pve_nodo']}:{secrets['pve_puerto']}/api2/json"
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    peticion = urllib.request.Request(base + ruta, data=datos, method=metodo)
    peticion.add_header(
        "Authorization",
        f"PVEAPIToken={secrets['pve_token_id']}={secrets['pve_token_secreto']}")
    if datos is not None:
        peticion.add_header("Content-Type", "application/json")
    contexto = None if verify_tls else ssl._create_unverified_context()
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
    with urllib.request.urlopen(peticion, timeout=20,
                                context=ssl._create_unverified_context()) as respuesta:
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


def _apunta(host: str, puerto) -> bool:
    try:
        with socket.create_connection((host, int(puerto)), timeout=5):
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

    if proxmox["storage_guests"] in depositos:
        anota(BIEN, f"discos de invitados en {proxmox['storage_guests']}")
    else:
        anota(MAL, f"el depósito {proxmox['storage_guests']} no existe",
              ", ".join(sorted(depositos)), "cambia `proxmox.storage_guests`")

    # La red de gestión: el puente tiene que existir, llevar NUESTRA marca y tener la
    # dirección que sus invitados van a usar como puerta.
    redes = {r["iface"]: r for r in _api(secrets, f"/nodes/{nodo}/network") or []}
    puente = redes.get(gestion["bridge"])
    if not puente:
        anota(MAL, f"no existe el puente {gestion['bridge']}",
              f"redes: {', '.join(sorted(redes))}",
              "lo crea `./netlabs apply --site`, pero con dirección y NAT lo deja "
              "prepara-nodo.sh (el API no sabe dárselos)")
    else:
        comentario = puente.get("comments") or ""
        if MARCA in comentario:
            anota(BIEN, f"el puente {gestion['bridge']} lleva la marca del sitio")
        else:
            anota(MAL, f"el puente {gestion['bridge']} existe y no lleva «{MARCA}»",
                  comentario or "sin comentario",
                  "es de otro: elige otro puente o retíralo a mano")
        puerta = ipaddress.ip_network(gestion["address_space"], strict=False)[1]
        if str(puente.get("address") or "").startswith(str(puerta)):
            anota(BIEN, f"{gestion['bridge']} tiene la puerta {puerta}")
        else:
            anota(MAL, f"{gestion['bridge']} no tiene la puerta {puerta}",
                  f"address: {puente.get('address') or 'ninguna'}",
                  "la pone prepara-nodo.sh en el nodo (el API no da dirección a un puente)")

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
    host = secrets.get("pve_tunnel_salida_host")
    puerto = secrets.get("pve_tunnel_salida_puerto")
    if host and _apunta(host, puerto):
        anota(BIEN, f"la salida del túnel escucha en {host}:{puerto}")
    else:
        anota(MAL, f"no hay quien escuche en {host}:{puerto} (la salida del túnel)",
              "el invitado de gestión abre ahí su túnel inverso",
              "revisa pve_tunnel_salida_host/puerto y que el sshd de esa máquina acepte "
              "la clave del túnel")

    credencial = (secrets.get("credenciales") or {}).get(gestion["guest"]) or {}
    if credencial.get("usuario") and credencial.get("clave"):
        anota(BIEN, f"credencial del servicio de gestión ({gestion['guest']}) declarada")
    else:
        anota(MAL, f"secrets.yml no tiene credenciales.{gestion['guest']}",
              "", "añádela; la quinta vía la necesita para entrar en su API")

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
    deseado = {
        str(proxmox["template_lxc"]).split(":", 1)[0]: ["vztmpl"],
        proxmox["storage"]: ["import"],
    }
    for deposito, tipos in deseado.items():
        actual = depositos.get(deposito)
        if not actual:
            continue
        contenido = [c for c in str(actual.get("content", "")).split(",") if c]
        falta = [t for t in tipos if t not in contenido]
        if not falta:
            continue
        nuevo = ",".join(sorted(set(contenido + tipos)))
        print(f"habilitando {', '.join(falta)} en el depósito {deposito} (queda: {nuevo})")
        _api(secrets, f"/storage/{deposito}", "PUT", {"content": nuevo},
             verify_tls=proxmox.get("verify_tls", False))


def _descargar_plantilla(env: dict, secrets: dict) -> None:
    proxmox = env["proxmox"]
    deposito, _, fichero = str(proxmox["template_lxc"]).partition(":")
    print(f"descargando {fichero} en {deposito} por el API (aplinfo)…")
    _api(secrets, f"/nodes/{proxmox['node']}/aplinfo", "POST",
         {"storage": deposito, "template": fichero},
         verify_tls=proxmox.get("verify_tls", False))


def ejecutar(env: dict, secrets: dict, arregla: bool = False,
             acceso: bool = False) -> int:
    print(f"sitio: {env['management']['bridge']} · "
          f"{env['management']['address_space']} · hipervisor {secrets['pve_nodo']}\n")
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
        print(f"\nel secreto del token (el API no lo vuelve a enseñar). Guárdalo en "
              f"secrets.yml:\n\n  {secrets['pve_token_id']}: {valor}\n")
    parte = comprobaciones(env, secrets)
    if arregla:
        try:
            _arreglos(env, secrets)
            if any("falta la plantilla LXC" in i["que"] for i in parte):
                _descargar_plantilla(env, secrets)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"el arreglo por el API no salió: {exc}")
        parte = comprobaciones(env, secrets)
        if all(i["estado"] == BIEN for i in parte):
            print("nada quedaba que arreglar por el API; lo demás es del nodo "
                  "(instalacion/prepara-nodo.sh)\n")
    return _pintar(parte)
