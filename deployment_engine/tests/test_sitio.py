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
import time
import unittest
import unittest.mock
import urllib.error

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


class ElPoolDelSitioNoRompeElParte(unittest.TestCase):
    """El pool se lee por el API: ausencia, vacío y almacenes no son lo mismo.

    Se prueba con la API fingida —se sustituye `prepara._api` por una tabla de
    respuestas— porque lo que se demuestra es qué escribe el parte y con qué código
    sale, no la red.
    """

    def entorno(self, **management):
        gestion = {"bridge": "vmbr30", "address_space": "10.30.0.0/16",
                   "gateway": "10.30.0.1", "pool": "a_bootstrap", "guest": "netxms",
                   "tunnel": {"key": "~/.ssh/netlabs_tunnel_no_existe"}}
        gestion.update(management)
        return {"proxmox": {"node": "Proxmox", "verify_tls": False, "storage": "local",
                            "storage_guests": "local-zfs",
                            "template_lxc": "local:vztmpl/debian-13.tar.zst",
                            "template_router": "chr.raw", "min_version": "8.0"},
                "management": gestion, "salida": {}}

    def api_fingida(self, pool):
        ahora = time.time()

        def respuestas(_secrets, ruta, *_argumentos, **_claves):
            if isinstance(pool, BaseException):
                if ruta.startswith("/pools/"):
                    raise pool
                pool_respuesta = {}
            else:
                pool_respuesta = pool
            tabla = {
                "/version": {"version": "8.4.21", "release": "8.4"},
                "/nodes": [{"node": "Proxmox"}],
                "/storage": [{"storage": "local", "content": "vztmpl,import"},
                            {"storage": "local-zfs", "content": "rootdir,images"}],
                "/nodes/Proxmox/storage/local/content?content=vztmpl":
                    [{"volid": "local:vztmpl/debian-13.tar.zst"}],
                "/nodes/Proxmox/storage/local/content?content=import":
                    [{"volid": "local:import/chr.raw"}],
                "/nodes/Proxmox/network":
                    [{"iface": "vmbr30", "comments": "netlabs site=management",
                      "address": "10.30.0.1", "netmask": "16"},
                     {"iface": "vmbr0"}],
                "/nodes/Proxmox/time": {"time": ahora, "localtime": "hoy",
                                        "timezone": "Europe/Madrid"},
                "/cluster/resources?type=vm": [{"vmid": 101, "name": "netxms"}],
            }
            if ruta.startswith("/pools/"):
                return pool_respuesta
            return tabla[ruta]
        return respuestas

    def parte(self, pool):
        with unittest.mock.patch.object(prepara, "_api", self.api_fingida(pool)), \
                unittest.mock.patch.object(prepara, "_apunta", return_value=True):
            return prepara.comprobaciones(self.entorno(),
                                          {"pve_nodo": "127.0.0.1", "pve_puerto": "8006",
                                           "pve_token_id": "motor@pve!t",
                                           "pve_token_secreto": "x",
                                           "credenciales": {"netxms": "clave"}})

    def linea(self, parte, trozo):
        return [i for i in parte if trozo in i["que"]]

    def test_un_almacen_dentro_del_pool_no_revienta_el_parte(self):
        """Un pool admite almacenes y ésos no tienen vmid: el parte sale, no una traza."""
        parte = self.parte({"members": [{"vmid": 101, "type": "lxc", "name": "netxms"},
                                        {"id": "local", "type": "storage",
                                         "storage": "local"}]})
        bien = self.linea(parte, "sólo tiene su invitado de gestión")
        self.assertEqual(len(bien), 1, parte)
        self.assertEqual(bien[0]["estado"], prepara.BIEN)

    def test_un_pool_que_existe_y_esta_vacio_no_se_dice_inexistente(self):
        """`members: []` es un pool que ya está: recomendar crearlo sería el arreglo falso."""
        parte = self.parte({"members": []})
        self.assertEqual(self.linea(parte, "el pool a_bootstrap aún no existe"), [])
        vacio = self.linea(parte, "existe y está vacío")
        self.assertEqual(len(vacio), 1, parte)
        self.assertEqual(vacio[0]["estado"], prepara.AVISO)

    def test_solo_el_404_es_ausencia(self):
        """El 403 no se cuenta como inexistencia: es un permiso que falta y se dice."""
        causa = urllib.error.HTTPError(
            "https://nodo:8006/api2/json/pools/a_bootstrap", 403,
            "Permission check failed (/pools/a_bootstrap, Pool.Audit)", None, None)
        parte = self.parte(causa)
        self.assertEqual(self.linea(parte, "el pool a_bootstrap aún no existe"), [])
        fallo = self.linea(parte, "no se pudo leer el pool a_bootstrap")
        self.assertEqual(len(fallo), 1, parte)
        self.assertEqual(fallo[0]["estado"], prepara.MAL)
        self.assertIn("/pools/a_bootstrap", fallo[0]["detalle"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(prepara._pintar(parte), 1)

    def test_un_404_si_es_el_pool_que_falta(self):
        """Y con el pool que no está, 404, el parte avisa de que lo crea `apply --site`."""
        causa = urllib.error.HTTPError(
            "https://nodo:8006/api2/json/pools/a_bootstrap", 404, "no such pool", None, None)
        parte = self.parte(causa)
        ausente = self.linea(parte, "el pool a_bootstrap aún no existe")
        self.assertEqual(len(ausente), 1, parte)
        self.assertEqual(ausente[0]["estado"], prepara.AVISO)
        self.assertIn("apply --site", ausente[0]["arreglo"])

    def test_los_miembros_se_cuentan_sin_almacenes_ni_repeticiones(self):
        """Mezcla de objetos, vmid sueltos y almacenes: quedan los invitados, una vez."""
        self.assertEqual(
            prepara.invitados_del_pool([{"vmid": 101}, {"id": "local", "type": "storage"},
                                        "101", {"vmid": "102"}, {"vmid": None}, "basura"]),
            [101, 102])
        self.assertEqual(prepara.invitados_del_pool(None), [])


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
