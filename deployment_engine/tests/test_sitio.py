# PROPÓSITO:   las pruebas de la elección de sitio y del parte de `./netlabs prepara`.
#              Se prueban con datos inventados y un directorio temporal, sin hipervisor:
#              lo que se demuestra es que un sitio mal señalado se para con su nombre y
#              que el parte distingue lo que impide desplegar de lo que sólo se avisa.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio.
# VER:         deployment_engine/tools/sitio.py, tools/prepara.py; docs/instalacion.md

import contextlib
import io
import pathlib
import sys
import tempfile
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))
import prepara  # noqa: E402
import sitio  # noqa: E402


class ElSitioSeSenala(unittest.TestCase):
    def test_sin_argumento_es_el_repositorio(self):
        resto, elegido = sitio.saca_sitio(["apply", "b_x"], RAIZ, entorno={})
        self.assertEqual(resto, ["apply", "b_x"])
        self.assertEqual(elegido, RAIZ)

    def test_la_bandera_sale_de_los_argumentos_y_vale_en_cualquier_posicion(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = pathlib.Path(carpeta)
            (ruta / "netlabs.yml").write_text("management: {}\n")
            (ruta / "secrets.yml").write_text("pve_nodo: 127.0.0.1\n")
            for argumentos in (["--sitio", carpeta, "apply", "b_x"],
                               ["apply", "b_x", f"--sitio={carpeta}"]):
                resto, elegido = sitio.saca_sitio(argumentos, RAIZ, entorno={})
                self.assertEqual(resto, ["apply", "b_x"])
                self.assertEqual(elegido, ruta)

    def test_el_entorno_vale_si_no_hay_bandera_y_la_bandera_manda(self):
        with tempfile.TemporaryDirectory() as uno, tempfile.TemporaryDirectory() as dos:
            for carpeta in (uno, dos):
                (pathlib.Path(carpeta) / "netlabs.yml").write_text("management: {}\n")
                (pathlib.Path(carpeta) / "secrets.yml").write_text("pve_nodo: x\n")
            _, elegido = sitio.saca_sitio([], RAIZ, entorno={"NETLABS_SITIO": uno})
            self.assertEqual(elegido, pathlib.Path(uno))
            _, elegido = sitio.saca_sitio(["--sitio", dos], RAIZ,
                                          entorno={"NETLABS_SITIO": uno})
            self.assertEqual(elegido, pathlib.Path(dos))

    def test_una_carpeta_sin_sus_dos_ficheros_se_para_diciendo_cual_falta(self):
        with tempfile.TemporaryDirectory() as carpeta:
            with self.assertRaises(SystemExit) as fallo:
                sitio.saca_sitio(["--sitio", carpeta], RAIZ, entorno={})
            self.assertIn("netlabs.yml", str(fallo.exception))
            (pathlib.Path(carpeta) / "netlabs.yml").write_text("management: {}\n")
            with self.assertRaises(SystemExit) as fallo:
                sitio.saca_sitio(["--sitio", carpeta], RAIZ, entorno={})
            self.assertIn("secrets.yml", str(fallo.exception))

    def test_sitio_sin_carpeta_es_un_error_y_no_una_ejecucion(self):
        with self.assertRaises(SystemExit):
            sitio.saca_sitio(["--sitio"], RAIZ, entorno={})


class ElParteDistingueLoQueImpideDesplegar(unittest.TestCase):
    """`_pintar` es la mitad que decide el código de salida: se prueba sola."""

    def parte(self, *estados):
        return [{"estado": e, "que": f"cosa {i}", "detalle": "", "arreglo": ""}
                for i, e in enumerate(estados)]

    def pintar(self, parte):
        with contextlib.redirect_stdout(io.StringIO()) as salida:
            codigo = prepara._pintar(parte)
        return codigo, salida.getvalue()

    def test_todo_bien_sale_con_cero(self):
        codigo, texto = self.pintar(self.parte(prepara.BIEN, prepara.BIEN))
        self.assertEqual(codigo, 0)
        self.assertIn("en condiciones", texto)

    def test_un_aviso_no_impide_desplegar(self):
        codigo, texto = self.pintar(self.parte(prepara.BIEN, prepara.AVISO))
        self.assertEqual(codigo, 0)
        self.assertIn("aviso", texto)

    def test_un_fallo_sale_con_uno_y_nombra_el_arreglo(self):
        parte = self.parte(prepara.BIEN)
        parte.append({"estado": prepara.MAL, "que": "falta la imagen del router",
                      "detalle": "", "arreglo": "ejecuta prepara-nodo.sh"})
        codigo, texto = self.pintar(parte)
        self.assertEqual(codigo, 1)
        self.assertIn("prepara-nodo.sh", texto)


class LoQuePreparaMide(unittest.TestCase):
    """Las cuentas del parte, con números inventados: sin hipervisor."""

    def test_la_version_se_compara_por_numeros(self):
        self.assertTrue(prepara.version_suficiente("8.4.21", "8.0"))
        self.assertTrue(prepara.version_suficiente("8.0.0", "8.0"))
        # Comparar texto daría «8.10» < «8.9», que es el error que esto evita.
        self.assertTrue(prepara.version_suficiente("8.10.1", "8.9"))
        self.assertFalse(prepara.version_suficiente("7.4-6", "8.0"))
        self.assertFalse(prepara.version_suficiente("", "8.0"))

    def test_el_desvio_de_hora_se_mide_en_segundos(self):
        self.assertEqual(prepara.desvio_de_hora(1000, 1000), 0)
        self.assertEqual(prepara.desvio_de_hora(1000, 1300), 300)
        self.assertEqual(prepara.desvio_de_hora(1300, 1000), 300)

    def test_la_mascara_en_bits_se_dice_en_puntos(self):
        self.assertEqual(prepara._mascara_en_puntos("16"), "255.255.0.0")
        self.assertEqual(prepara._mascara_en_puntos("24"), "255.255.255.0")
        self.assertEqual(prepara._mascara_en_puntos("255.255.0.0"), "255.255.0.0")
        self.assertEqual(prepara._mascara_en_puntos(""), "")


class ElAccesoSePideConLoQueHay(unittest.TestCase):
    """Sin credenciales de superusuario no se intenta crear nada: se dice qué falta."""

    def test_sin_credenciales_de_superusuario_se_para_y_lo_nombra(self):
        with contextlib.redirect_stdout(io.StringIO()) as salida:
            codigo = prepara.ejecutar({"management": {"bridge": "vmbrX",
                                                      "address_space": "10.0.0.0/16"}},
                                      {"pve_nodo": "127.0.0.1", "pve_puerto": "8006"}, acceso=True)
        self.assertEqual(codigo, 1)
        self.assertIn("pve_super_clave", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
