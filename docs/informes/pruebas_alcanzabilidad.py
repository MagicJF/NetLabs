#!/usr/bin/env python3
# PROPÓSITO: las pruebas de alcanzabilidad del informe `dos-labs-una-frontera.md`, medidas
#            desde dentro de cada invitado. Cada fila es un comando real: `ping`, `curl` o
#            un connect TCP por /dev/tcp. No sabe qué debería responder: dice lo que pasó.
# USO:       python3 docs/informes/pruebas_alcanzabilidad.py i   (o `j`, o los dos)
# REQUIERE:  los dos laboratorios desplegados en el sitio `pve-lan` y la clave del túnel
#            del motor en ~/.ssh/netlabs_tunnel_pve.
import subprocess
import sys

LLAVE = "/home/hermes/.ssh/netlabs_tunnel_pve"
SALTO = "root@192.168.1.155"
PROXY = (f"ssh -i {LLAVE} -p 2211 -o StrictHostKeyChecking=no "
         f"-o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -W %h:%p {SALTO}")

# Las direcciones son las que declara cada laboratorio; no se derivan aquí a propósito:
# si el laboratorio cambia, esta tabla deja de valer y la prueba falla en voz alta.
DIRS = {
    "i": {"wsp1": "10.82.55.50", "wsp2": "10.82.66.50", "web": "10.90.0.10",
          "svs1": "10.82.55.10", "svs2": "10.82.66.10"},
    "j": {"wsp1": "10.92.55.50", "wsp2": "10.92.66.50", "web": "10.92.55.20",
          "svs1": "10.92.55.10", "svs2": "10.92.66.10"},
}


def ssh(direccion, orden, tope=30):
    r = subprocess.run(
        ["ssh", "-i", LLAVE, "-o", f"ProxyCommand={PROXY}", "-o", "StrictHostKeyChecking=no",
         "-o", "ConnectTimeout=10", f"root@{direccion}", orden],
        capture_output=True, text=True, timeout=tope)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def ping(origen, destino):
    rc, out, _ = ssh(origen, f"ping -c 3 -W 2 {destino}")
    bien = rc == 0 and "100% packet loss" not in out
    ultima = [l for l in out.splitlines() if "packet loss" in l]
    return bien, (ultima[-1] if ultima else out.splitlines()[-1] if out else "sin salida")


def puerto(origen, destino, p):
    rc, out, _ = ssh(origen, f"timeout 5 bash -c '</dev/tcp/{destino}/{p}' 2>/dev/null "
                             f"&& echo abierto || echo cerrado")
    return out.strip() == "abierto", out.strip().splitlines()[-1] if out else "sin salida"


def web(origen, destino):
    rc, out, _ = ssh(origen,
                     f"curl -sk --max-time 8 -o /dev/null -w '%{{http_code}} %{{size_download}}B' "
                     f"https://{destino}/")
    return out.startswith("200"), out.splitlines()[-1] if out else "sin salida"


# Las once pruebas. Se nombran por lo que prueban, no por el equipo: así el informe puede
# citarlas sin traducir dos veces.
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


def corre(lab):
    d = DIRS[lab]
    print(f"== lab {lab}")
    filas = []
    for num, origen, destino, tipo, texto in PRUEBAS:
        o = d[origen]
        destino_ip = d.get(destino, destino)
        try:
            if tipo == "ping":
                bien, salida = ping(o, destino_ip)
            elif tipo == "tcp22":
                bien, salida = puerto(o, destino_ip, 22)
            else:
                bien, salida = web(o, destino_ip)
        except subprocess.TimeoutExpired:
            bien, salida = False, "tiempo agotado"
        filas.append((num, origen, destino, tipo, texto, bien, salida))
        print(f"{num:>2} {'OK ' if bien else 'NO '} {origen:5} -> {destino:6} {tipo:5} "
              f"{texto[:52]:52} | {salida[:70]}")
    return filas


if __name__ == "__main__":
    for etiqueta in (sys.argv[1:] or ["i", "j"]):
        corre(etiqueta)
