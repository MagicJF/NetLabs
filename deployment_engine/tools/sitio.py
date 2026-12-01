# PROPÓSITO:   decidir contra qué sitio se despliega y sacar esa decisión de los
#              argumentos del punto de entrada. Un sitio es una carpeta con SU
#              `netlabs.yml` y SU `secrets.yml`; los laboratorios son siempre los del
#              repositorio (ADR 0038).
# INVARIANTES: es una función pura sobre el texto de los argumentos y el sistema de
#              ficheros: misma entrada, mismo resultado. No toca el hipervisor ni lee
#              ningún YAML.
# LÍMITES:     no valida lo que hay DENTRO de los dos ficheros; eso es de quien los lee.
# VER:         netlabs (`--sitio`, `NETLABS_SITIO`); docs/instalacion.md

from __future__ import annotations

import pathlib


def directorio(argumento: str | None, raiz: pathlib.Path,
               entorno: dict | None = None) -> pathlib.Path:
    """La carpeta del sitio, comprobada. Sin argumento, el repositorio mismo."""
    if argumento is None:
        return raiz
    if argumento == "":
        raise SystemExit("--sitio necesita una carpeta (no una cadena vacía)")
    ruta = pathlib.Path(argumento).expanduser().resolve()
    if not (ruta / "netlabs.yml").is_file():
        raise SystemExit(f"{ruta}: no hay netlabs.yml ahí; un sitio es una carpeta con "
                         "netlabs.yml y secrets.yml")
    if not (ruta / "secrets.yml").is_file():
        raise SystemExit(f"{ruta}: falta secrets.yml; sin credenciales no se despliega")
    return ruta


def saca_sitio(argv: list[str], raiz: pathlib.Path,
               entorno: dict | None = None) -> tuple[list[str], pathlib.Path]:
    """Separa `--sitio <carpeta>` (o `--sitio=<carpeta>`) del resto de los argumentos.

    Se acepta en cualquier posición porque es una opción del ENTORNO, no de un verbo:
    `./netlabs apply b_x --sitio ~/sitios/pve` y `./netlabs --sitio … apply b_x` dicen
    lo mismo. `NETLABS_SITIO` sirve para no repetirlo; `--sitio` manda sobre ella.
    """
    import os

    resto: list[str] = []
    argumento = None
    i = 0
    while i < len(argv):
        trozo = argv[i]
        if trozo == "--sitio":
            if i + 1 >= len(argv):
                raise SystemExit("--sitio necesita una carpeta")
            argumento = argv[i + 1]
            i += 2
            continue
        if trozo.startswith("--sitio="):
            argumento = trozo.split("=", 1)[1]
            i += 1
            continue
        resto.append(trozo)
        i += 1
    if argumento is None:
        # `entorno={}` significa «no hay entorno», no «usa el del proceso»: colar
        # `os.environ` por un diccionario vacío hacía que una prueba sin entorno
        # leyera el NETLABS_SITIO de la máquina y desplegara contra otro hipervisor.
        fuente = os.environ if entorno is None else entorno
        argumento = fuente.get("NETLABS_SITIO") or None
    return resto, directorio(argumento, raiz, entorno)
