#!/usr/bin/env python3
# PROPÓSITO: las pruebas «desde el mundo» del informe `dos-labs-una-frontera.md`: lo que
#            alcanza el router del proveedor (`rtp1`), que es el aparato que mira a
#            internet, hacia dentro de cada laboratorio.
# USO:       python3 docs/informes/pruebas_mundo.py i   (o `j`)
# REQUIERE:  los laboratorios desplegados; `netlabs.yml` y `secrets.yml` en la raíz del
#            repositorio, y el motor (`./netlabs`) para preguntarle dónde está cada aparato.
#
# Aquí no hay ni una dirección escrita a mano. La de gestión de `rtp1` sale del **plan**, que
# es quien la deriva (`./netlabs plan <lab>`), y las de dentro salen de la ficha del
# laboratorio (`address` o `reserve`). Una tabla fija sobrevive a un `destroy` y a un
# `apply` nuevo sin avisar, y entonces mide otra máquina —o ninguna— creyendo que mide esta.
#
# El túnel se abre en un puerto libre que se comprueba **suyo**: se espera a que escuche y se
# mira que el que escucha sea el `ssh` que lanzamos. Aceptar un puerto ajeno era aceptar la
# escucha de otro proceso y mandarle, por HTTP, la clave de administración del router.
# No se usa el rango del motor (20000-29999): ocupar su puerto hace que hable con el aparato
# equivocado sin ningún error.
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

import yaml

RAIZ = pathlib.Path(__file__).resolve().parents[2]


def sitio():
    """Túnel y clave del sitio, tal y como los declara `netlabs.yml`."""
    env = yaml.safe_load((RAIZ / "netlabs.yml").read_text())
    tunel = env["management"]["tunnel"]
    # Sin `bind` el túnel escucha sólo en el `localhost` del nodo de control, que es lo de
    # fábrica (`site_console.publicar`); un sitio que publique el puerto a su red lo declara
    # y ahí hay que ir a esa dirección. Suponer la clave y reventar con `KeyError` es negarse
    # a leer un sitio perfectamente válido.
    enlace = str(tunel.get("bind") or "").strip() or "127.0.0.1"
    return {
        "salto": f"root@{enlace}",
        "puerto": str(tunel["local_ssh_port"]),
        "llave": os.path.expanduser(tunel["key"]),
    }


def clave_ros():
    d = yaml.safe_load((RAIZ / "secrets.yml").read_text())
    return d.get("routeros_clave") or d["credenciales"]["routeros"]["clave"]


def carpeta(letra):
    return next((RAIZ / "labs").glob(f"{letra}_*"))


def direcciones(letra):
    """Lo que el laboratorio declara: nombre de equipo -> dirección."""
    c = carpeta(letra)
    lab = yaml.safe_load((c / f"{c.name}.yml").read_text())
    salida = {}
    for nodo in lab["nodes"]:
        direccion = nodo.get("reserve")
        if not direccion and nodo.get("address") and nodo["address"] != "dhcp":
            direccion = str(nodo["address"]).split("/")[0]
        if direccion:
            salida[nodo["role"]] = direccion
    return salida


def gestion_de_rtp1(letra):
    """La pata de gestión de `rtp1`, leída del plan del motor y no de una tabla.

    El plan la imprime en su línea de cada equipo (`net7=oob(10.30.0.132)`), que es la
    misma que usa el apply para hablar con él. Si el plan no la trae, se para: sin
    dirección no hay prueba, y suponerla es medir otra cosa.
    """
    nombre = carpeta(letra).name
    r = subprocess.run([str(RAIZ / "netlabs"), "plan", nombre], cwd=RAIZ,
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise SystemExit(f"el plan de {nombre} no salió: {(r.stderr or r.stdout)[-300:]}")
    for linea in (r.stdout + r.stderr).splitlines():
        trozos = linea.strip().strip('",').split()
        if trozos and trozos[0] == "rtp1" and "oob(" in linea:
            return linea.split("oob(", 1)[1].split(")", 1)[0]
    raise SystemExit(f"el plan de {nombre} no dice la dirección de gestión de rtp1")


def puerto_libre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def escucha_es_nuestra(puerto, pid):
    """¿El puerto lo escucha el `ssh` que lanzamos, y no otro proceso cualquiera?"""
    r = subprocess.run(["ss", "-ltnpH", f"sport = :{puerto}"], capture_output=True, text=True)
    return f"pid={pid}" in r.stdout


def con_tunel(conf, mgmt, orden, clave):
    """Abre el túnel, comprueba que es suyo, ejecuta la orden y lo cierra."""
    puerto = puerto_libre()
    # La clave del salto se acepta la PRIMERA vez y se rechaza si cambia (`accept-new`
    # sobre el `known_hosts` del usuario). Aceptar cualquier clave en cada conexión —lo que
    # hace el motor en sus cinco vías— deja que quien suplante el salto reciba la clave del
    # router en la primera petición que se le reenvía. Es una decisión del motor, no de este
    # guion: aquí no se abre esa puerta.
    tunel = subprocess.Popen(
        ["ssh", "-i", conf["llave"], "-p", conf["puerto"],
         "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
         "-o", "ExitOnForwardFailure=yes", "-N",
         "-L", f"127.0.0.1:{puerto}:{mgmt}:80", conf["salto"]])
    ruta = None
    try:
        for _ in range(30):
            time.sleep(0.3)
            if escucha_es_nuestra(puerto, tunel.pid):
                break
        else:
            if tunel.poll() is not None:
                raise SystemExit("el túnel no abrió su puerto: revisa la clave y el salto")
            raise SystemExit(f"el puerto {puerto} lo ocupa otro proceso; no se le manda nada")
        # La credencial va en un fichero de configuración de `curl` (`-K`), no en `-u`: con
        # `-u "$(cat fichero)"` la expande bash antes de arrancar y queda en los argumentos.
        # La clave va entre comillas para `curl`, así que sus barras y sus comillas se
        # escapan: sin eso, una clave con `"` o con `\t` se leería cambiada y la medición
        # fallaría por la clave en vez de por la red.
        segura = clave.replace("\\", "\\\\").replace('"', '\\"')
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write(f'user = "admin:{segura}"\n')
            ruta = f.name
        os.chmod(ruta, 0o600)
        orden = orden.replace("__API__", f"http://127.0.0.1:{puerto}")
        r = subprocess.run(["bash", "-c", orden], capture_output=True, text=True, timeout=40,
                           env={**os.environ, "CURL_CONFIG": ruta})
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    finally:
        tunel.terminate()
        tunel.wait(timeout=10)
        if ruta:
            try:
                os.unlink(ruta)
            except OSError:
                pass


def ping_desde_el_mundo(conf, mgmt, destino, clave):
    """Pregunta al router del proveedor si alcanza una dirección, y cuenta TODAS las filas.

    RouterOS devuelve una fila por paquete: leer sólo la primera convierte «llegó el segundo»
    en «no llegó ninguno». Y un fallo de conexión o del API no es un bloqueo: se dice ERROR.
    """
    orden = ('curl -sk -K "$CURL_CONFIG" -H "Content-Type: application/json" -X POST '
             '__API__/rest/tool/ping -d \'{"address":"%s","count":"3","interval":"0.3s"}\'' % destino)
    codigo, salida, error = con_tunel(conf, mgmt, orden, clave)
    if not salida:
        return "ERROR", (error or "sin salida")[:90]
    try:
        filas = json.loads(salida)
    except ValueError:
        return "ERROR", salida[:90]
    if not isinstance(filas, list):
        filas = [filas]
    recibidos = sum(1 for f in filas if str(f.get("received")) not in ("0", "None"))
    perdidos = sum(1 for f in filas if str(f.get("received")) in ("0", "None"))
    estado = "OK" if recibidos else "NO"
    return estado, f"recibidos={recibidos} perdidos={perdidos}"


if __name__ == "__main__":
    conf = sitio()
    clave = clave_ros()
    for letra in (sys.argv[1:] or ["i", "j"]):
        dirs = direcciones(letra)
        rtp1 = gestion_de_rtp1(letra)
        print(f"== mundo -> lab {letra} (desde rtp1 {rtp1})")
        for papel, texto in (("svs1", "un servidor interno"), ("wsp1", "un puesto de trabajo"),
                             ("svd1", "la web publicada"), ("rta1", "un router de departamento")):
            destino = dirs.get(papel)
            if not destino:
                print(f"rtp1 -> {papel:5} {texto:30} ERROR | sin dirección declarada")
                continue
            estado, salida = ping_desde_el_mundo(conf, rtp1, destino, clave)
            print(f"rtp1 -> {destino:12} {texto:30} {estado:5} | {salida}")
