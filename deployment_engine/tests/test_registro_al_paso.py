# PROPÓSITO:   el informe de una ejecución se escribe AL PASO, no al cerrar. Existe
#              porque un `apply` de verdad siguió avanzando veinte minutos mientras su
#              fichero no crecía ni un byte: quien lo miraba con `tail -f` lo daba por
#              colgado y se puso a buscar un fallo que no había.
# INVARIANTES: no se lanza Ansible. Se pone delante un `ansible-playbook` de mentira
#              que imprime y se para hasta que la prueba le da la señal de seguir: la
#              primera línea tiene que estar EN EL FICHERO mientras ese proceso sigue
#              vivo. Sin `buffering=1` el fichero sigue vacío hasta el cierre y la
#              prueba muerde.
# VER:         netlabs (ansible); docs/diseno.md §2.9

import io
import os
import pathlib
import stat
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

# El cargador de `./netlabs` ya está resuelto en la prueba de la puerta: se reutiliza
# en vez de copiarlo, para que sólo haya una forma de cargar el guion.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_limpia_argumentos import cargar_netlabs  # noqa: E402

# El fichero cuya aparición es la señal de seguir. El hijo lo recibe por el entorno
# porque es la única vía por la que `ansible()` le habla sin que el motor sepa que
# existe una prueba detrás.
SENAL = "NETLABS_PRUEBA_LIBERA"

# El que se para a la espera: si esperase un tiempo fijo, el plazo de la prueba
# competiría con el arranque de la shell y una máquina cargada la pondría en rojo sin
# que el motor tuviera nada roto. Esperando la señal, el único plazo de la prueba es
# el que tarda en escribirse la línea, que es justo lo que se quiere medir.
FALSO_ANSIBLE = (
    "#!/bin/sh\n"
    'echo "TASK [la primera] ***"\n'
    f'while [ ! -e "${SENAL}" ]; do sleep 1; done\n'
    'echo "TASK [la segunda] ***"\n'
)

# Tope de la espera de la primera línea. No es una medida del arranque del hijo —que no
# puede avanzar sin la señal— sino la red que evita que la prueba se cuelgue para
# siempre si algún día el informe dejara de escribirse al paso.
TOPE_SEGUNDOS = 10.0


class ElRegistroSeVeAlPasar(unittest.TestCase):
    def setUp(self):
        self.netlabs = cargar_netlabs()

    def _esperar(self, fichero: pathlib.Path, texto: str, segundos: float) -> bool:
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            try:
                if texto in fichero.read_text():
                    return True
            except FileNotFoundError:
                pass
            time.sleep(0.05)
        return False

    def test_la_primera_linea_esta_en_el_fichero_mientras_el_proceso_corre(self):
        with tempfile.TemporaryDirectory() as casa:
            binario = pathlib.Path(casa) / "ansible-playbook"
            binario.write_text(FALSO_ANSIBLE)
            binario.chmod(binario.stat().st_mode | stat.S_IXUSR)
            registro = pathlib.Path(casa) / "apply.log"
            libera = pathlib.Path(casa) / "libera"
            entorno = {
                "PATH": f"{casa}:{os.environ.get('PATH', '')}",
                SENAL: str(libera),
            }
            with mock.patch.dict(os.environ, entorno):
                with redirect_stdout(io.StringIO()):
                    hilo = threading.Thread(
                        target=self.netlabs.ansible, args=("plan.yml", {}, registro))
                    hilo.start()
                    try:
                        visto = self._esperar(registro, "TASK [la primera]", TOPE_SEGUNDOS)
                    finally:
                        # El hijo no termina solo: se le libera también cuando la
                        # comprobación falla, para que el fallo se lea como una
                        # aserción y no como una prueba colgada.
                        libera.write_text("")
                        hilo.join(30)
            self.assertFalse(
                hilo.is_alive(),
                "el proceso de mentira no terminó ni después de liberarlo")
            self.assertTrue(
                visto,
                "la primera línea no estaba en el fichero mientras corría: el informe "
                "se está escribiendo al cerrar, y quien lo mire en vivo no verá nada")
            # Y al terminar no falta nada: lo que se escribe al paso se escribe entero.
            self.assertIn("TASK [la segunda]", registro.read_text())

    def test_el_sitio_que_pide_los_cuerpos_pone_la_verbosidad_en_la_orden(self):
        """La opción del sitio llega a la línea de órdenes, no se queda en el libro.

        Demuestra que `log_sin_censura: true` hace que `ansible()` lance el libro con `-v`:
        sin ella, Ansible no imprime el cuerpo de las tareas que salieron bien y el
        informe seguiría sin enseñar lo que la opción promete.
        """
        with tempfile.TemporaryDirectory() as casa:
            binario = pathlib.Path(casa) / "ansible-playbook"
            binario.write_text("#!/bin/sh\nexit 0\n")
            binario.chmod(binario.stat().st_mode | stat.S_IXUSR)
            sitio = pathlib.Path(casa) / "sitio"
            sitio.mkdir()
            (sitio / "secrets.yml").write_text("log_sin_censura: true\n")
            registro = pathlib.Path(casa) / "apply.log"
            anterior = self.netlabs.SITIO
            setattr(self.netlabs, "SITIO", sitio)
            self.addCleanup(setattr, self.netlabs, "SITIO", anterior)
            entorno = {"PATH": f"{casa}:{os.environ.get('PATH', '')}"}
            with mock.patch.dict(os.environ, entorno):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(self.netlabs.ansible("apply.yml", {}, registro), 0)
            self.assertIn(" -v ", registro.read_text().splitlines()[0])


if __name__ == "__main__":
    unittest.main()