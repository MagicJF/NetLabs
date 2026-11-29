# PROPÓSITO:   las pruebas del aseo. Se montan repositorios git de verdad en un
#              directorio temporal —con su remoto, sus worktrees y sus ramas— y se
#              comprueba que `./netlabs limpia` borra lo que debe y NO toca lo que
#              no debe. Una prueba que sólo mira que el comando salga con 0 no
#              mordería: se comprueba también el motivo del que se conserva.
# INVARIANTES: ninguna prueba toca el repositorio real ni la red; git es local.
#              Cada caso se rompe a propósito al revertir su comprobación en
#              `aseo.py` y la prueba tiene que fallar (se hizo al añadirlo).
# VER:         deployment_engine/tools/aseo.py

import io
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import aseo  # noqa: E402

VIEJO = time.time() - (aseo.GRACIA_MINUTOS + 10) * 60


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                          text=True, check=True)


class RepoDeVerdad:
    """Un origin, un clon principal y worktrees de verdad."""

    def __init__(self, base: pathlib.Path):
        self.base = base
        self.origin = base / "origin.git"
        self.principal = base / "principal"
        git(base, "init", "--quiet", "--bare", str(self.origin))
        git(base, "clone", "--quiet", str(self.origin), str(self.principal))
        git(self.principal, "config", "user.email", "prueba@example.invalid")
        git(self.principal, "config", "user.name", "Prueba")
        (self.principal / "README.md").write_text("principal\n")
        # `secrets.yml` se ignora de verdad, como en el repositorio: es la mitad
        # del caso de las credenciales locales.
        (self.principal / ".gitignore").write_text("secrets.yml\n")
        git(self.principal, "add", "README.md", ".gitignore")
        git(self.principal, "commit", "--quiet", "-m", "primer commit")
        git(self.principal, "branch", "-M", "main")
        git(self.principal, "push", "--quiet", "-u", "origin", "main")

    def rama(self, nombre: str, commit: bool = False) -> None:
        git(self.principal, "branch", nombre, "main")
        if commit:
            git(self.principal, "checkout", "--quiet", nombre)
            (self.principal / f"{nombre}.txt").write_text(nombre + "\n")
            git(self.principal, "add", f"{nombre}.txt")
            git(self.principal, "commit", "--quiet", "-m", f"trabajo de {nombre}")
            git(self.principal, "checkout", "--quiet", "main")

    def worktree(self, nombre: str, rama: str, nueva: bool = False) -> pathlib.Path:
        ruta = self.base / nombre
        if nueva:
            git(self.principal, "worktree", "add", "--quiet", "-b", rama, str(ruta), "main")
        else:
            git(self.principal, "worktree", "add", "--quiet", str(ruta), rama)
        return ruta

    @staticmethod
    def envejecer(ruta: pathlib.Path) -> None:
        # El aseo respeta lo recién creado: en la prueba se finge que ya tiene vida.
        os.utime(ruta, (VIEJO, VIEJO))

    def ramas(self) -> set[str]:
        return set(aseo.ramas_locales(self.principal))

    def worktrees(self) -> set[str]:
        return {a["ruta"] for a in aseo.worktrees(self.principal)}


class ElAseo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = RepoDeVerdad(pathlib.Path(self._tmp.name))

    def correr(self, simular: bool = False, ahora: float = time.time()):
        flujo = io.StringIO()
        codigo = aseo.ejecutar(simular=simular, raiz=self.repo.principal, flujo=flujo)
        return codigo, flujo.getvalue()

    def motivos(self, plan):
        return {mov.objeto: mov.motivo for mov in plan.conservados}

    def test_no_borra_una_rama_con_commits_sin_mezclar(self):
        self.repo.rama("sin-mezclar", commit=True)
        plan = aseo.planificar(self.repo.principal)
        self.assertIn("sin-mezclar", self.repo.ramas())
        self.assertIn("sin mezclar", self.motivos(plan)["sin-mezclar"])

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertIn("sin-mezclar", self.repo.ramas(), "la rama con trabajo propio no se borra")
        self.assertIn("sin mezclar", salida)

    def test_no_retira_un_worktree_sucio(self):
        ruta = self.repo.worktree("sucio", "sucia", nueva=True)
        self.repo.envejecer(ruta)
        (ruta / "a-medias.txt").write_text("sin guardar\n")

        plan = aseo.planificar(self.repo.principal)
        self.assertIn("sin commitear", self.motivos(plan)[str(ruta)])

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue(ruta.exists(), "un worktree con cambios sin commitear no se retira")
        self.assertTrue((ruta / "a-medias.txt").exists())
        self.assertIn("sin commitear", salida)

    def test_no_retira_commits_propios_que_solo_viven_ahi(self):
        self.repo.rama("solo-local", commit=True)
        ruta = self.repo.worktree("solo-local", "solo-local")
        self.repo.envejecer(ruta)

        plan = aseo.planificar(self.repo.principal)
        self.assertIn("commits sin mezclar", self.motivos(plan)[str(ruta)])

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue(ruta.exists(), "no se retira un worktree cuyo trabajo no está en main ni en origin")
        self.assertIn("sin mezclar", salida)

    def test_no_retira_un_worktree_suelto_si_git_no_puede_compararlo(self):
        # Sin rama `main` local, `rev-list main..HEAD` falla. Un cero de consuelo
        # convertiría el fallo en «ya está integrado» y retiraría trabajo único.
        ruta = self.repo.base / "suelto"
        git(self.repo.principal, "worktree", "add", "--quiet", "--detach", str(ruta), "main")
        (ruta / "unico.txt").write_text("sólo vive aquí\n")
        git(ruta, "add", "unico.txt")
        git(ruta, "commit", "--quiet", "-m", "trabajo suelto")
        git(self.repo.principal, "checkout", "--quiet", "--detach", "HEAD")
        git(self.repo.principal, "branch", "-m", "main", "tronco")
        self.repo.envejecer(ruta)

        plan = aseo.planificar(self.repo.principal)
        self.assertIn("no se pudo comparar", self.motivos(plan)[str(ruta)])

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue(ruta.exists(), "si git no puede comprobarlo, el worktree se conserva")
        self.assertTrue((ruta / "unico.txt").exists())

    def test_no_retira_un_worktree_con_sus_propias_credenciales(self):
        # `secrets.yml` está ignorado por git: para el aseo sería invisible, y
        # retirar la carpeta se llevaría por delante las credenciales de su dueño.
        self.repo.rama("fusionada")
        ruta = self.repo.worktree("con-claves", "fusionada")
        (ruta / "secrets.yml").write_text("management:\n  password: local\n")
        self.repo.envejecer(ruta)

        plan = aseo.planificar(self.repo.principal)
        self.assertIn("credenciales", self.motivos(plan)[str(ruta)])

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue((ruta / "secrets.yml").exists(), "las credenciales locales no se borran")

    def test_no_retira_un_worktree_cuya_rama_crecio_despues_de_publicarse(self):
        # Publicar no es guardar: si la rama remota no contiene el HEAD local, los
        # commits nuevos sólo viven en la carpeta que se iba a retirar.
        self.repo.rama("publicada")
        git(self.repo.principal, "push", "--quiet", "origin", "publicada")
        ruta = self.repo.worktree("a-medias", "publicada")
        (ruta / "despues.txt").write_text("sin subir\n")
        git(ruta, "add", "despues.txt")
        git(ruta, "commit", "--quiet", "-m", "después de publicar")
        self.repo.envejecer(ruta)

        plan = aseo.planificar(self.repo.principal)
        self.assertIn("no están todos en origin", self.motivos(plan)[str(ruta)])

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue(ruta.exists(), "una rama publicada que ha crecido sigue sin guardar")
        self.assertTrue((ruta / "despues.txt").exists())

    def test_retira_un_worktree_cuya_rama_si_esta_entera_en_origin(self):
        # El otro lado del caso anterior: si origin ya contiene el HEAD, la carpeta
        # no guarda nada que no se pueda volver a bajar.
        self.repo.rama("entera", commit=True)
        git(self.repo.principal, "push", "--quiet", "origin", "entera")
        ruta = self.repo.worktree("publicada-entera", "entera")
        self.repo.envejecer(ruta)

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertFalse(ruta.exists(), "un worktree cuyo HEAD está en origin se retira")

    def test_simular_no_modifica_nada(self):
        self.repo.rama("fusionada")
        ruta = self.repo.worktree("viejo", "fusionada")
        self.repo.envejecer(ruta)
        antes_ramas = self.repo.ramas()
        antes_arboles = self.repo.worktrees()

        plan = aseo.planificar(self.repo.principal)
        self.assertTrue(plan.acciones, "el caso debe tener algo que hacer o la prueba no prueba nada")

        codigo, salida = self.correr(simular=True)
        self.assertEqual(codigo, 0, salida)
        self.assertIn("SIMULACIÓN", salida)
        self.assertTrue(ruta.exists(), "--simular no retira worktrees")
        self.assertEqual(antes_ramas, self.repo.ramas())
        self.assertEqual(antes_arboles, self.repo.worktrees())

    def test_retira_el_worktree_limpio_y_borra_la_rama_fusionada(self):
        self.repo.rama("fusionada")
        ruta = self.repo.worktree("viejo", "fusionada")
        self.repo.envejecer(ruta)

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertFalse(ruta.exists(), "un worktree limpio de una rama fusionada se retira")
        self.assertNotIn("fusionada", self.repo.ramas(), "la rama fusionada se borra con -d")

    def test_respeta_una_rama_que_sigue_en_origin(self):
        # La cabeza de un PR abierto vive en origin aunque sus commits ya estén en
        # main (un rebase local puede dejarla así): no se borra sin preguntar.
        self.repo.rama("de-un-pr")
        git(self.repo.principal, "push", "--quiet", "origin", "de-un-pr")
        git(self.repo.principal, "merge", "--quiet", "--ff-only", "de-un-pr")

        plan = aseo.planificar(self.repo.principal)
        self.assertIn("origin", self.motivos(plan)["de-un-pr"])

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertIn("de-un-pr", self.repo.ramas())
        self.assertIn("origin", salida)

    def test_no_toca_un_worktree_recien_creado(self):
        self.repo.rama("fusionada")
        ruta = self.repo.worktree("en-uso", "fusionada")  # sin envejecer: es nuevo

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue(ruta.exists(), "un worktree recién creado puede estar en uso")
        self.assertIn("puede estar en uso", salida)

    def test_poda_el_registro_de_un_worktree_que_ya_no_existe(self):
        self.repo.rama("fusionada")
        ruta = self.repo.worktree("borrado-a-mano", "fusionada")
        self.repo.envejecer(ruta)
        shutil.rmtree(ruta)

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertNotIn(str(ruta), self.repo.worktrees())

    def test_nunca_toca_el_checkout_principal(self):
        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertTrue(self.repo.principal.exists())
        self.assertIn("main", self.repo.ramas())

    def test_la_segunda_vez_no_hace_nada(self):
        self.repo.rama("fusionada")
        ruta = self.repo.worktree("viejo", "fusionada")
        self.repo.envejecer(ruta)
        self.correr()

        codigo, salida = self.correr()
        self.assertEqual(codigo, 0, salida)
        self.assertIn("nada que retirar ni borrar", salida)
        self.assertEqual(aseo.planificar(self.repo.principal).acciones, [])


if __name__ == "__main__":
    unittest.main()
