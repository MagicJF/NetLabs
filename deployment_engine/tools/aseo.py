# PROPÓSITO:   el aseo del repositorio local: retirar los worktrees que ya no hacen
#              falta y borrar las ramas que ya están dentro de `main`. Existe porque
#              cada agente que trabaja aquí se crea su worktree y, al terminar, se va
#              sin recogerlo; el desorden es local, no del remoto.
# INVARIANTES: sólo borra ramas con `git branch -d` (nunca `-D`): una rama con
#              commits sin mezclar no se borra ni aunque se pida.
#              No retira un worktree sucio, ni con su propio `secrets.yml`, ni con
#              commits propios que no estén ya en `main` o en origin, ni cuando git no
#              puede comprobar si lo están (un error no es un cero), ni uno recién
#              creado (puede estar en uso). Lo que no toca se dice, con su motivo.
#              `--simular` no escribe: ni siquiera poda el remoto.
# LÍMITES:     no habla con GitHub ni con el hipervisor; decide con lo que hay en
#              `git` (refs, worktrees, estado del árbol). No toca el checkout
#              principal. No instala nada.
# VER:         AGENTS.md §6; ./netlabs limpia; systemd/netlabs-limpia.timer

from __future__ import annotations

import pathlib
import subprocess
import sys
import time
from dataclasses import dataclass, field

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent

# Un worktree recién creado puede ser de un agente que todavía está trabajando: el
# aseo no debe arrebatárselo a mitad. Una hora es de sobra para un `apply`. Esta
# gracia es lo que permite asear justo después de cada mezcla sin llevarse por
# delante el worktree del agente que está corrigiendo el PR siguiente.
GRACIA_MINUTOS = 60


@dataclass
class Movimiento:
    clase: str          # "worktree" o "rama"
    objeto: str         # ruta o nombre
    motivo: str
    rama: str = ""      # la rama que ocupa ese worktree, si la hay


@dataclass
class Plan:
    acciones: list[Movimiento] = field(default_factory=list)
    conservados: list[Movimiento] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    ramas: int = 0
    worktrees: int = 0
    podado: str = ""


def _git(*args: str, cwd: pathlib.Path = RAIZ, comprobar: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True,
                          timeout=30, check=comprobar)


def _salida(*args: str, cwd: pathlib.Path = RAIZ) -> str:
    proceso = _git(*args, cwd=cwd, comprobar=False)
    return proceso.stdout.strip() if proceso.returncode == 0 else ""


def worktrees(raiz: pathlib.Path = RAIZ) -> list[dict]:
    """Los worktrees tal y como los cuenta git, con su rama y su HEAD."""
    texto = _salida("worktree", "list", "--porcelain", cwd=raiz)
    resultado: list[dict] = []
    actual: dict = {}
    for linea in texto.splitlines() + [""]:
        if not linea:
            if actual:
                resultado.append(actual)
                actual = {}
            continue
        clave, _, valor = linea.partition(" ")
        if clave == "worktree":
            actual["ruta"] = valor
        elif clave == "HEAD":
            actual["head"] = valor
        elif clave == "branch":
            actual["rama"] = valor.removeprefix("refs/heads/")
        elif clave == "detached":
            actual["rama"] = None
        elif clave == "prunable":
            actual["podable"] = valor or "sí"
    return resultado


def ramas_locales(raiz: pathlib.Path = RAIZ) -> list[str]:
    texto = _salida("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=raiz)
    return [linea for linea in texto.splitlines() if linea]


def fusionada_en_main(rama: str, raiz: pathlib.Path = RAIZ) -> bool:
    # `merge-base --is-ancestor` contesta exactamente la pregunta que importa: ¿sus
    # commits ya están dentro de main? Comparar nombres o fechas no lo contesta.
    return _git("merge-base", "--is-ancestor", rama, "main", cwd=raiz,
                comprobar=False).returncode == 0


def publicada(rama: str, raiz: pathlib.Path = RAIZ, commit: str | None = None) -> bool:
    """¿Su trabajo está en origen? Una rama publicada se puede volver a bajar.

    Con `commit`, la pregunta es la que de verdad importa al retirar un worktree:
    no que la rama exista en el remoto, sino que el remoto ya contenga ese HEAD.
    Un agente que publicó y siguió commiteando tiene una rama «publicada» cuyo
    trabajo nuevo sólo vive en su carpeta; darla por guardada es perderlo.
    """
    remota = f"refs/remotes/origin/{rama}"
    if _git("rev-parse", "--verify", "-q", remota, cwd=raiz, comprobar=False).returncode != 0:
        return False
    if commit is None:
        return True
    return _git("merge-base", "--is-ancestor", commit, remota, cwd=raiz,
                comprobar=False).returncode == 0


def _commits_fuera_de_main(ruta: pathlib.Path) -> int | None:
    """Cuántos commits de HEAD no están en main, o None si git no lo puede decir.

    La diferencia entre «cero commits» y «no lo sé» es la diferencia entre
    retirar un worktree y borrar trabajo: si falta `main` —o el worktree está
    roto—, `rev-list` falla, y un cero de consuelo se lleva por delante commits
    únicos que nadie volverá a tener.
    """
    proceso = _git("rev-list", "--count", "main..HEAD", cwd=ruta, comprobar=False)
    texto = proceso.stdout.strip()
    if proceso.returncode != 0 or not texto.isdigit():
        return None
    return int(texto)


def _credenciales(ruta: pathlib.Path) -> bool:
    # `secrets.yml` está en .gitignore, así que un worktree que lo lleve lo lleva
    # porque alguien lo escribió a mano ahí: para git es invisible, para su dueño
    # son sus credenciales. Retirar la carpeta se las lleva con ella.
    return (ruta / "secrets.yml").is_file()


def _sucio(ruta: pathlib.Path) -> bool:
    # Los ignorados no cuentan (logs/ y __pycache__ no son trabajo pendiente), pero
    # un fichero sin seguimiento sí: puede ser justo lo que el agente aún no guardó.
    proceso = _git("status", "--porcelain", "--untracked-files=normal", cwd=ruta,
                   comprobar=False)
    if proceso.returncode != 0:
        return True
    return bool(proceso.stdout.strip())


def _reciente(ruta: pathlib.Path, ahora: float) -> bool:
    try:
        return ahora - ruta.stat().st_mtime < GRACIA_MINUTOS * 60
    except OSError:
        return False


def planificar(raiz: pathlib.Path = RAIZ, ahora: float | None = None) -> Plan:
    """Decide qué se toca y qué se conserva. No modifica nada."""
    ahora = time.time() if ahora is None else ahora
    plan = Plan()
    arboles = worktrees(raiz)
    plan.worktrees = max(len(arboles) - 1, 0)
    plan.ramas = len(ramas_locales(raiz))

    # El primer worktree del listado es el checkout principal y no se toca nunca:
    # ahí vive `main` y es desde donde se lanza el aseo.
    principal = pathlib.Path(arboles[0]["ruta"]).resolve() if arboles else raiz.resolve()
    ocupadas: set[str] = set()
    for arbol in arboles:
        ruta = pathlib.Path(arbol["ruta"])
        if arbol.get("rama"):
            ocupadas.add(arbol["rama"])
        if ruta.resolve() == principal:
            continue

        rama = arbol.get("rama")
        if arbol.get("podable") or not ruta.exists():
            plan.acciones.append(Movimiento("worktree", str(ruta),
                                            "su carpeta ya no existe: sólo queda el registro",
                                            rama=rama or ""))
            continue
        if _sucio(ruta):
            plan.conservados.append(Movimiento("worktree", str(ruta),
                                               "tiene cambios sin commitear"))
            continue
        if _credenciales(ruta):
            plan.conservados.append(Movimiento(
                "worktree", str(ruta),
                "tiene su propio secrets.yml: son credenciales escritas a mano"))
            continue
        if _reciente(ruta, ahora):
            plan.conservados.append(Movimiento(
                "worktree", str(ruta),
                f"se creó hace menos de {GRACIA_MINUTOS} minutos: puede estar en uso"))
            continue
        if rama is None:
            fuera = _commits_fuera_de_main(ruta)
            if fuera is None:
                plan.conservados.append(Movimiento(
                    "worktree", str(ruta),
                    "no se pudo comparar su HEAD con main: no se retira a ciegas"))
            elif fuera:
                plan.conservados.append(Movimiento(
                    "worktree", str(ruta),
                    f"{fuera} commit(s) en HEAD suelto que no están en main"))
            else:
                plan.acciones.append(Movimiento(
                    "worktree", str(ruta), "HEAD suelto ya contenido en main"))
            continue
        if not fusionada_en_main(rama, raiz) and not publicada(rama, raiz, arbol.get("head")):
            plan.conservados.append(Movimiento(
                "worktree", str(ruta),
                f"la rama {rama} tiene commits sin mezclar que no están todos en origin"))
            continue
        causa = ("fusionada en main" if fusionada_en_main(rama, raiz)
                 else "publicada en origin")
        plan.acciones.append(Movimiento("worktree", str(ruta),
                                        f"limpio; rama {rama} {causa}", rama=rama))

    for rama in ramas_locales(raiz):
        if rama == "main":
            continue
        retirado = any(m.clase == "worktree" and m.rama == rama for m in plan.acciones)
        if rama in ocupadas and not retirado:
            plan.conservados.append(Movimiento(
                "rama", rama, "está en un worktree que se conserva"))
            continue
        if publicada(rama, raiz):
            # No se borra: su rama remota puede ser la cabeza de un PR abierto, y el
            # aseo no habla con GitHub para preguntarlo.
            plan.conservados.append(Movimiento(
                "rama", rama, "sigue en origin (puede ser un PR abierto)"))
            continue
        if not fusionada_en_main(rama, raiz):
            plan.conservados.append(Movimiento(
                "rama", rama, "tiene commits sin mezclar: no se borra con -d"))
            continue
        plan.acciones.append(Movimiento("rama", rama, "fusionada en main y ya no está en origin"))

    return plan


def _podar(raiz: pathlib.Path) -> str:
    """Trae las refs del remoto y quita las que ya no existen allí.

    Sin esto, una rama fusionada cuyo remoto se borró al mezclar el PR sigue
    pareciendo «publicada» y se conserva para siempre.
    """
    try:
        proceso = _git("fetch", "--prune", "origin", cwd=raiz, comprobar=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"no se pudo podar el remoto: {exc}"
    if proceso.returncode != 0:
        detalle = (proceso.stderr or "").strip().splitlines()
        return f"no se pudo podar el remoto: {detalle[-1] if detalle else 'error de git'}"
    return ""


def ejecutar(simular: bool = False, raiz: pathlib.Path = RAIZ, flujo=None) -> int:
    salida = flujo or sys.stdout
    try:
        plan = planificar(raiz)
        if not simular:
            podado = _podar(raiz)
            # Tras podar pueden caer refs remotas: se vuelve a decidir con el mapa
            # nuevo, no con el de antes del fetch.
            plan = planificar(raiz)
            plan.podado = podado
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"no se pudo leer el repositorio: {exc}", file=salida)
        return 1

    print(f"aseo de {raiz}", file=salida)
    print(f"  ramas locales: {plan.ramas}   worktrees además del principal: {plan.worktrees}",
          file=salida)
    if plan.podado:
        print(f"  aviso: {plan.podado}", file=salida)
    if simular:
        print("  SIMULACIÓN: no se toca nada; esto es lo que haría.", file=salida)

    if not plan.acciones and not plan.errores:
        print("  nada que retirar ni borrar.", file=salida)

    for movimiento in plan.acciones:
        if simular:
            print(f"  haría  {movimiento.clase:<8} {movimiento.objeto}  ({movimiento.motivo})",
                  file=salida)
            continue
        if movimiento.clase == "worktree":
            if not pathlib.Path(movimiento.objeto).exists():
                # Sólo queda el registro en .git/worktrees: se poda, no se retira.
                proceso = _git("worktree", "prune", cwd=raiz, comprobar=False)
            else:
                proceso = _git("worktree", "remove", movimiento.objeto, cwd=raiz,
                               comprobar=False)
            if proceso.returncode != 0:
                detalle = (proceso.stderr or "").strip().splitlines()
                plan.errores.append(f"worktree {movimiento.objeto}: "
                                    f"{detalle[-1] if detalle else 'git lo rechazó'}")
                continue
        else:
            # `-d`, nunca `-D`: si git no ve la rama fusionada, no se borra.
            proceso = _git("branch", "-d", movimiento.objeto, cwd=raiz, comprobar=False)
            if proceso.returncode != 0:
                detalle = (proceso.stderr or "").strip().splitlines()
                plan.errores.append(f"rama {movimiento.objeto}: "
                                    f"{detalle[-1] if detalle else 'git lo rechazó'}")
                continue
        print(f"  hecho  {movimiento.clase:<8} {movimiento.objeto}  ({movimiento.motivo})",
              file=salida)

    if plan.conservados:
        print("  conservado:", file=salida)
        for movimiento in plan.conservados:
            print(f"    {movimiento.clase:<8} {movimiento.objeto}  ({movimiento.motivo})",
                  file=salida)

    if plan.errores:
        print("\nno se pudo terminar:", file=salida)
        for error in plan.errores:
            print(f"  - {error}", file=salida)
        return 1

    hechos = len(plan.acciones)
    if simular:
        print(f"\nsimulación: {hechos} movimiento(s), {len(plan.conservados)} conservado(s).",
              file=salida)
    else:
        print(f"\nnetlabs limpia: {hechos} movimiento(s), {len(plan.conservados)} conservado(s).",
              file=salida)
    return 0


def sobrantes(raiz: pathlib.Path = RAIZ) -> tuple[list[str], list[str]]:
    """Lo que `check` puede avisar sin tocar nada ni consultar la red.

    Se separa de `planificar` porque aquí no hay gracia ni motivos: un worktree de
    más o una rama fusionada que sigue ahí son una señal, no una decisión.
    """
    try:
        arboles = worktrees(raiz)
        ocupadas = {a["rama"] for a in arboles if a.get("rama")}
        extra = [str(pathlib.Path(a["ruta"])) for a in arboles[1:]]
        viejas = [r for r in ramas_locales(raiz)
                  if r != "main" and r not in ocupadas
                  and fusionada_en_main(r, raiz) and not publicada(r, raiz)]
        return extra, viejas
    except (OSError, subprocess.SubprocessError):
        # `check` corre también en CI, a veces sin historia ni remoto: si git no
        # puede contestar, esto no es un fallo del repositorio.
        return [], []
