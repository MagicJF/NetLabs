#!/usr/bin/env python3
# PROPÓSITO: las pruebas de alcanzabilidad del informe `dos-labs-una-frontera.md`, medidas
#            desde dentro de cada invitado. Cada fila es un comando real: `ping`, `curl` o
#            un connect TCP por /dev/tcp. No sabe qué debería responder: dice lo que pasó.
# USO:       python3 docs/informes/pruebas_alcanzabilidad.py i   (o `j`, o los dos)
# REQUIERE:  los laboratorios desplegados en el sitio de `netlabs.yml` y la clave del túnel
#            que ese sitio declara ahí.
#
# Las direcciones NO se escriben aquí: se leen del propio laboratorio (`labs/…yml`), que es
# donde están declaradas —su `address` o su `reserve`—, y el salto, el puerto y la clave
# salen de `netlabs.yml` (`management.tunnel`). Una tabla fija miente en cuanto el motor
# reparte otras máquinas, y entonces la prueba mide otro laboratorio sin decirlo.
#
# Y una prueba que no llegó a correr NO es una prueba que dijo «no»: `ERROR` y `NO` se
# cuentan aparte, porque un fallo de SSH disfrazado de bloqueo es la forma más barata de
# escribir un informe que se cree a sí mismo.
import os
import pathlib
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

import yaml  # noqa: E402


def entorno():
    """El sitio tal y como lo declara el repositorio: túnel, puerto y clave."""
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


def direcciones(letra):
    """Las direcciones que el laboratorio declara, por nombre de equipo.

    Sólo entran los equipos que tienen una dirección puesta: los que la reciben por DHCP
    llevan su `reserve`, que es la que el motor entrega. Un equipo sin ninguna de las dos
    no se puede sondear y no se inventa: se queda fuera y la prueba lo dice.
    """
    carpeta = next((RAIZ / "labs").glob(f"{letra}_*"))
    lab = yaml.safe_load((carpeta / f"{carpeta.name}.yml").read_text())
    salida = {}
    for nodo in lab["nodes"]:
        direccion = nodo.get("reserve")
        if not direccion and nodo.get("address") and nodo["address"] != "dhcp":
            direccion = str(nodo["address"]).split("/")[0]
        if direccion:
            salida[nodo["role"]] = direccion
    return salida


def ssh(piezas, orden, tope=30):
    """Ejecuta una orden dentro de un invitado; devuelve (código, salida, error).

    El error va aparte a propósito: quien llama tiene que poder distinguir «no llegué» de
    «llegué y no hay respuesta».
    """
    r = subprocess.run(piezas + [orden], capture_output=True, text=True, timeout=tope)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def fallo_de_acceso(codigo, error):
    """¿El comando no llegó a ejecutarse? Un 255 de SSH es no haber entrado."""
    return codigo == 255 or "Permission denied" in error or "Connection refused" in error


def camino(sitio, direccion):
    """Cómo se llega a un invitado: por el túnel del sitio, que es la quinta vía."""
    return ["ssh", "-i", sitio["llave"],
            "-o", (f"ProxyCommand=ssh -i {sitio['llave']} -p {sitio['puerto']} "
                   f"-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "
                   f"-o LogLevel=ERROR -W %h:%p {sitio['salto']}"),
            "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=10", f"root@{direccion}"]


def ping(sitio, origen, destino):
    codigo, salida, error = ssh(camino(sitio, origen), f"ping -c 3 -W 2 {destino}")
    if fallo_de_acceso(codigo, error):
        return "ERROR", (error or "no se pudo entrar").replace("\n", " ")[:70]
    resumen = [l for l in salida.splitlines() if "packet loss" in l]
    bien = codigo == 0 and "100% packet loss" not in salida and bool(resumen)
    return ("OK" if bien else "NO"), (resumen[-1] if resumen else salida[:70] or "sin salida")


def puerto(sitio, origen, destino, p):
    orden = (f"timeout 5 bash -c '</dev/tcp/{destino}/{p}' 2>/dev/null "
             "&& echo abierto || echo cerrado")
    codigo, salida, error = ssh(camino(sitio, origen), orden)
    if fallo_de_acceso(codigo, error):
        return "ERROR", (error or "no se pudo entrar").replace("\n", " ")[:70]
    return ("OK" if salida.strip() == "abierto" else "NO"), (salida.strip() or "sin salida")


def web(sitio, origen, destino):
    codigo, salida, error = ssh(
        camino(sitio, origen),
        f"curl -sk --max-time 8 -o /dev/null -w '%{{http_code}} %{{size_download}}B' "
        f"https://{destino}/")
    if fallo_de_acceso(codigo, error):
        return "ERROR", (error or "no se pudo entrar").replace("\n", " ")[:70]
    return ("OK" if salida.startswith("200") else "NO"), (salida or "sin salida")


# Las once pruebas. Se nombran por lo que preguntan, no por el equipo: así el informe puede
# citarlas sin traducir dos veces. `web` es el servidor que cada laboratorio declara como
# tal en su ficha (ADR 0055 lo dibuja, y es el que la política publica).
PRUEBAS = [
    ("1", "wsp1", "web", "https", "la sede ve la web publicada"),
    ("2", "wsp1", "1.1.1.1", "ping", "la sede sale al mundo"),
    ("3", "wsp1", "svs2", "ping", "un puesto alcanza al servidor del otro departamento"),
    ("4", "web", "wsp1", "ping", "la web alcanza un puesto de la sede"),
    ("5", "web", "svs1", "tcp22", "la web abre SSH en un servidor interno"),
    ("6", "web", "svs1", "ping", "la web alcanza un servidor interno"),
    ("7", "wsp1", "web", "tcp22", "la sede administra la web por SSH"),
    ("8", "svs1", "web", "ping", "un servidor interno alcanza la web"),
    ("9", "svs1", "web", "https", "un servidor interno ve la web"),
    ("10", "svs2", "wsp1", "ping", "el otro departamento alcanza a un puesto de ventas"),
    ("11", "wsp2", "svs1", "ping", "ingeniería alcanza al servidor de ventas"),
]


def corre(letra):
    sitio = entorno()
    dirs = direcciones(letra)
    # El servidor web es el que el laboratorio publica: se busca por su nombre en la ficha
    # —`svd1` en los dos— y no por su dirección, que cambia con el sitio.
    dirs["web"] = dirs.get("svd1", "")
    print(f"== lab {letra}")
    filas = []
    for num, origen, destino, tipo, texto in PRUEBAS:
        o = dirs.get(origen)
        d = dirs.get(destino) or (destino if destino.count(".") == 3 else "")
        if not o or not d:
            estado, salida = "ERROR", "sin dirección declarada"
        else:
            try:
                if tipo == "ping":
                    estado, salida = ping(sitio, o, d)
                elif tipo == "tcp22":
                    estado, salida = puerto(sitio, o, d, 22)
                else:
                    estado, salida = web(sitio, o, d)
            except subprocess.TimeoutExpired:
                estado, salida = "ERROR", "tiempo agotado"
        filas.append((num, origen, destino, tipo, texto, estado, salida))
        print(f"{num:>2} {estado:5} {origen:5} -> {destino:6} {tipo:5} {texto[:52]:52} | "
              f"{salida[:70]}")
    si = sum(1 for f in filas if f[5] == "OK")
    no = sum(1 for f in filas if f[5] == "NO")
    err = sum(1 for f in filas if f[5] == "ERROR")
    print(f"-- {si} responden, {no} no responden, {err} no se pudieron medir")
    return filas


if __name__ == "__main__":
    for etiqueta in (sys.argv[1:] or ["i", "j"]):
        corre(etiqueta)
