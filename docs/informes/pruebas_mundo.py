#!/usr/bin/env python3
# PROPÓSITO: las pruebas «desde el mundo» del informe `dos-labs-una-frontera.md`: lo que
#            alcanza el router del proveedor (`rtp1`), que es el aparato que mira a
#            internet, hacia dentro de cada laboratorio.
# USO:       python3 docs/informes/pruebas_mundo.py i   (o `j`)
# REQUIERE:  los dos laboratorios desplegados; la clave del túnel del motor; `secrets.yml`
#            en la raíz del repositorio con la clave de RouterOS.
#
# El túnel se abre en un puerto propio (31900) y se cierra en la misma llamada. No se usa
# el rango del motor (20000-29999): ocupar su puerto hace que hable con el aparato
# equivocado sin ningún error.
import json
import os
import subprocess
import sys
import tempfile
import time
import yaml

LLAVE = "/home/hermes/.ssh/netlabs_tunnel_pve"
SALTO = "root@192.168.1.155"
PUERTO_SALTO = "2211"
PUERTO_LOCAL = 31900

# La pata de gestión de cada `rtp1`, tal como la deriva el plan (10.30.0.<vmid+1>).
RTP1 = {"i": "10.30.0.132", "j": "10.30.0.148"}

# Lo que se pregunta desde el mundo, por su nombre y no por su dirección: la misma
# pregunta se hace a dos ciudades con calles distintas.
DESTINOS = {
    "i": [("10.82.55.10", "un servidor interno"),
          ("10.82.55.50", "un puesto de trabajo"),
          ("10.90.0.10", "la web publicada"),
          ("10.82.0.11", "un router de departamento")],
    "j": [("10.92.55.10", "un servidor interno"),
          ("10.92.55.50", "un puesto de trabajo"),
          ("10.92.55.20", "la web publicada"),
          ("10.92.0.11", "un router de departamento")],
}


def clave_ros(sitio="."):
    d = yaml.safe_load(open(os.path.join(sitio, "secrets.yml")))
    return d.get("routeros_clave") or d["credenciales"]["routeros"]["clave"]


def con_tunel(mgmt, orden, clave):
    tunel = subprocess.Popen(
        ["ssh", "-i", LLAVE, "-p", PUERTO_SALTO, "-o", "StrictHostKeyChecking=no",
         "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-N",
         "-L", f"127.0.0.1:{PUERTO_LOCAL}:{mgmt}:80", SALTO])
    ruta = None
    try:
        for _ in range(20):
            time.sleep(0.3)
            if f":{PUERTO_LOCAL}" in subprocess.run(["ss", "-ltn"], capture_output=True,
                                                    text=True).stdout:
                break
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write(f"admin:{clave}")
            ruta = f.name
        # La credencial viaja en un fichero temporal y se lee en la propia orden: no aparece
        # en `ps` ni en ninguna salida de este guion.
        orden = orden.replace("URL", f"http://127.0.0.1:{PUERTO_LOCAL}").replace("CRED", ruta)
        r = subprocess.run(["bash", "-c", orden], capture_output=True, text=True, timeout=40)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    finally:
        tunel.terminate()
        tunel.wait(timeout=10)
        if ruta:
            try:
                os.unlink(ruta)
            except OSError:
                pass


def ping_desde_el_mundo(mgmt, destino, clave):
    orden = ('curl -sk -u "$(cat CRED)" -H "Content-Type: application/json" -X POST '
             'URL/rest/tool/ping -d \'{"address":"%s","count":"3","interval":"0.3s"}\''
             % destino)
    rc, out, err = con_tunel(mgmt, orden, clave)
    if not out:
        return False, err[:90] or "sin salida"
    try:
        d = json.loads(out)[0] if out.startswith("[") else json.loads(out)
        ok = d.get("received") not in ("0", 0, None)
        return ok, f"received={d.get('received')} sent={d.get('sent')} loss={d.get('packet-loss')}"
    except Exception:
        return False, out[:90]


if __name__ == "__main__":
    for lab in (sys.argv[1:] or ["i", "j"]):
        clave = clave_ros()
        print(f"== mundo -> lab {lab}")
        for destino, texto in DESTINOS[lab]:
            ok, salida = ping_desde_el_mundo(RTP1[lab], destino, clave)
            print(f"rtp1 -> {destino:12} {texto:30} {'OK' if ok else 'NO'} | {salida}")
