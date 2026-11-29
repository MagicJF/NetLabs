# PROPÓSITO:   el parche de la consola (ADR 0029, adenda) tiene una sola verdad escrita
#              dos veces: la huella que el laboratorio verifica y la que la receta
#              documenta. Y tiene una propiedad que se puede comprobar sin compilar:
#              la sesión se pide ANTES de crear el `Job`, nunca dentro.
# INVARIANTES: estas pruebas no descargan el WAR ni compilan nada. Leen la declaración
#              y la fuente. Si el laboratorio y `HUELLAS` dejan de contar lo mismo, o si
#              alguien devuelve la llamada a dentro del Job, muerden.
# VER:         labs/a_bootstrap/a_bootstrap.yml; parches/nxmc-7.0.4/

import pathlib
import re
import unittest

RAIZ = pathlib.Path(__file__).resolve().parents[2]
PARCHE = RAIZ / "parches" / "nxmc-7.0.4"
LABORATORIO = RAIZ / "labs" / "a_bootstrap" / "a_bootstrap.yml"
LLAMADA = "Registry.getSession()"


def lineas_de_huellas() -> list[list[str]]:
    """Las líneas útiles de HUELLAS, ya partidas: `clase <fichero> <huella>` o `<etiqueta> <huella>`."""
    return [linea.split() for linea in (PARCHE / "HUELLAS").read_text().splitlines()
            if linea.strip() and not linea.lstrip().startswith("#")]


def huellas() -> dict:
    """Las huellas declaradas en HUELLAS, por etiqueta (las de clase van aparte)."""
    return {trozos[0]: trozos[1] for trozos in lineas_de_huellas() if trozos[0] != "clase"}


class ElParcheDeLaConsola(unittest.TestCase):
    def test_el_laboratorio_verifica_la_misma_huella_que_la_receta(self):
        esperada = huellas()["parcheado"]
        declaracion = LABORATORIO.read_text()
        self.assertIn(esperada, declaracion,
                      "a_bootstrap no verifica la huella que documenta HUELLAS: el día que "
                      "se rehaga el parche, el laboratorio seguiría sirviendo el viejo")

    def test_la_huella_es_un_sha256_y_el_war_oficial_esta_registrado(self):
        dichas = huellas()
        for etiqueta in ("oficial", "parcheado"):
            self.assertRegex(dichas[etiqueta], r"^[0-9a-f]{64}$",
                             f"la huella {etiqueta!r} no es un sha256")
        self.assertNotEqual(dichas["oficial"], dichas["parcheado"],
                            "el WAR parcheado no puede ser el oficial: entonces no hay parche")

    def test_la_sesion_se_pide_antes_de_crear_el_job_nunca_dentro(self):
        lineas = (PARCHE / "AgentExplorer.java").read_text().splitlines()
        # Los comentarios hablan del fallo y nombran la llamada: no son código.
        codigo = [(i, l) for i, l in enumerate(lineas)
                  if not l.lstrip().startswith(("//", "*", "/*"))]
        llamadas = [i for i, l in codigo if LLAMADA in l]
        trabajos = [i for i, l in codigo if "new Job(" in l]
        self.assertEqual(len(llamadas), 2,
                         f"esperaba dos llamadas a {LLAMADA} (una por Job) y hay {len(llamadas)}")
        self.assertEqual(len(trabajos), 2,
                         f"esperaba dos `new Job(` y hay {len(trabajos)}")
        # La propiedad que arregla el fallo: la k-ésima llamada va ANTES del k-ésimo Job.
        # Al revés —como estaba— la sesión se pide dentro del hilo de trabajo, que es el
        # que no tiene `Display` en la consola web y revienta.
        for k, (llamada, trabajo) in enumerate(zip(llamadas, trabajos), start=1):
            self.assertLess(
                llamada, trabajo,
                f"la llamada {k} a {LLAMADA} está DENTRO del Job (línea {llamada + 1} "
                f"frente a {trabajo + 1}): así es como revienta el Agent Explorer")

    def test_las_clases_que_cambian_son_las_tres_que_la_receta_documenta(self):
        dichas = sorted(trozos[1] for trozos in lineas_de_huellas() if trozos[0] == "clase")
        en_el_guion = sorted(re.findall(r'"(AgentExplorer(?:\$\d+)?\.class)"',
                                        (PARCHE / "parchea_war.py").read_text()))
        self.assertEqual(dichas, en_el_guion,
                         "HUELLAS y parchea_war.py no hablan de las mismas clases")


if __name__ == "__main__":
    unittest.main()
