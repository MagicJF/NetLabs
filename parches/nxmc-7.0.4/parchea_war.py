#!/usr/bin/env python3
"""Reescribe el WAR de la consola con las clases parcheadas, y sólo con ellas.

Uso: parchea_war.py <war de entrada> <war de salida> <dir con las clases>
Las clases se buscan por su ruta dentro del WAR, bajo WEB-INF/classes/.
Se copia todo lo demás tal cual (mismo orden y misma compresión), así que el WAR
de salida se diferencia del original exactamente en esas entradas.
"""
import os
import sys
import zipfile

PREFIJO = "WEB-INF/classes/org/netxms/nxmc/modules/agentmanagement/views/"
NOMBRES = ["AgentExplorer.class", "AgentExplorer$2.class", "AgentExplorer$4.class"]


def main() -> int:
    entrada, salida, directorio = sys.argv[1], sys.argv[2], sys.argv[3]
    clases = {}
    for nombre in NOMBRES:
        with open(os.path.join(directorio, nombre), "rb") as f:
            clases[PREFIJO + nombre] = f.read()
    cambiadas = 0
    with zipfile.ZipFile(entrada) as origen, zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as destino:
        for dato in origen.infolist():
            contenido = clases.get(dato.filename)
            if contenido is not None:
                cambiadas += 1
            elif dato.filename in clases:
                raise SystemExit(f"falta {dato.filename}")
            else:
                contenido = origen.read(dato.filename)
            nuevo = zipfile.ZipInfo(dato.filename, date_time=dato.date_time)
            nuevo.compress_type = dato.compress_type
            nuevo.external_attr = dato.external_attr
            nuevo.internal_attr = dato.internal_attr
            nuevo.create_system = dato.create_system
            destino.writestr(nuevo, contenido)
    if cambiadas != len(clases):
        raise SystemExit(f"esperaba reemplazar {len(clases)} clases y reemplacé {cambiadas}")
    print(f"{salida}: {cambiadas} clases reemplazadas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
