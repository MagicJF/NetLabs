# PROPÓSITO:   la puerta de `./netlabs`: una bandera mal escrita se rechaza antes
#              de actuar. Existe porque `limpia --simulr` es una errata que, si se
#              ignorase, ejecutaría el borrado que el usuario quería simular.
# INVARIANTES: la prueba no toca el repositorio real ni llama al aseo de verdad:
#              sustituye `aseo.ejecutar` por un centinela y comprueba que ni se llama.
# VER:         netlabs (BANDERAS, main); AGENTS.md §6

import importlib.machinery
import importlib.util
import io
import pathlib
import sys
import unittest
from contextlib import redirect_stdout

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent


def cargar_netlabs():
    # Sin bytecode: `netlabs` vive en la raíz, y un `__pycache__` ahí sería una
    # carpeta fuera de la estructura declarada que `./netlabs check` debe cazar.
    anterior = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        cargador = importlib.machinery.SourceFileLoader("netlabs_cli", str(RAIZ / "netlabs"))
        especificacion = importlib.util.spec_from_loader("netlabs_cli", cargador)
        assert especificacion is not None
        modulo = importlib.util.module_from_spec(especificacion)
        cargador.exec_module(modulo)
    finally:
        sys.dont_write_bytecode = anterior
    return modulo


class LaOrdenDeLimpia(unittest.TestCase):
    def setUp(self):
        self.netlabs = cargar_netlabs()
        self.llamadas = []

        def centinela(**argumentos):
            self.llamadas.append(argumentos)
            return 0

        original = self.netlabs.aseo.ejecutar
        self.netlabs.aseo.ejecutar = centinela
        self.addCleanup(setattr, self.netlabs.aseo, "ejecutar", original)

    def correr(self, *argumentos):
        salida = io.StringIO()
        with redirect_stdout(salida):
            codigo = self.netlabs.main(["netlabs", *argumentos])
        return codigo, salida.getvalue()

    def test_una_bandera_mal_escrita_no_llega_a_borrar(self):
        codigo, salida = self.correr("limpia", "--simulr")
        self.assertEqual(codigo, 2, salida)
        self.assertIn("desconocido", salida)
        self.assertEqual(self.llamadas, [], "una errata no puede ejecutar el borrado real")

    def test_simular_sigue_pasando_el_testigo(self):
        codigo, salida = self.correr("limpia", "--simular")
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(self.llamadas, [{"simular": True}])

    def test_check_no_admite_argumentos(self):
        original = self.netlabs.verbo_check
        setattr(self.netlabs, "verbo_check",
                lambda: self.llamadas.append({"verbo": "check"}) or 0)
        self.addCleanup(setattr, self.netlabs, "verbo_check", original)

        codigo, salida = self.correr("check", "basura")
        self.assertEqual(codigo, 2, salida)
        self.assertEqual(self.llamadas, [], "check no se ejecuta con un argumento que no anuncia")


if __name__ == "__main__":
    unittest.main()