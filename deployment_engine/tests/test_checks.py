# PROPÓSITO:   las pruebas de las comprobaciones que no necesitan hipervisor. Se
#              inventan los laboratorios y se comprueba que `check` ve lo que tiene
#              que ver: sin esto, una comprobación que deja pasar lo que debe cazar
#              es una comprobación que no existe.
# INVARIANTES: ninguna prueba toca el repositorio ni la API; corren con la biblioteca
#              estándar (unittest) y sustituyen la lectura de `labs/` por datos
#              inventados, para poder romper el caso a propósito.
# VER:         deployment_engine/tools/checks.py

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import checks  # noqa: E402


def entorno():
    return {"management": {"address_space": "10.30.0.0/16", "gateway": "10.30.0.1"},
            "salida": {"address_space": "172.30.0.0/16"}}


def lab(nombre, espacios, redes):
    """Un laboratorio de mentira con sus espacios y sus redes (nombre, CIDR, claves)."""
    return {"lab": nombre, "address_spaces": list(espacios),
            "networks": [{"name": n, "address": a, **extra} for n, a, extra in redes]}


class LosEspaciosDeSalida(unittest.TestCase):
    """Dos laboratorios no pueden compartir el tramo de una salida a la red pública.

    Las salidas no son redes del laboratorio —caen dentro del espacio del entorno, y
    eso es lo que se les pide—, pero sus direcciones viven juntas en el mismo
    hipervisor: el mismo tramo en dos laboratorios son dos puentes con la misma
    puerta, y las respuestas salen por el puente equivocado.
    """

    def comprobar(self, labs):
        rutas = {nombre: (RAIZ / "labs" / nombre / f"{nombre}.yml", cuerpo)
                 for nombre, cuerpo in labs.items()}
        with mock.patch.object(checks, "laboratorios", return_value=rutas):
            return checks.comprobar_espacios(entorno())

    def test_dos_laboratorios_con_el_mismo_tramo_de_salida_se_rechazan(self):
        errores = self.comprobar({
            "x_uno": lab("x_uno", ["10.44.0.0/16"],
                         [("salida", "172.30.10.0/24", {"exit": True})]),
            "y_dos": lab("y_dos", ["10.45.0.0/16"],
                         [("salida", "172.30.10.0/24", {"exit": True})]),
        })
        self.assertTrue(any("se pisa" in e for e in errores), errores)

    def test_una_puerta_de_gestion_fuera_del_espacio_se_rechaza(self):
        """La puerta del puente es la de los invitados: fuera del espacio, no hay puente.

        Demuestra que `check` lo dice sin hipervisor, antes de que `apply --site` escriba
        una dirección que dejaría a los invitados sin salida.
        """
        entorno_malo = entorno()
        entorno_malo["management"]["gateway"] = "10.31.0.1"
        with mock.patch.object(checks, "laboratorios", return_value={}):
            errores = checks.comprobar_espacios(entorno_malo)
        self.assertTrue(any("management.gateway" in e for e in errores), errores)

    def test_dos_laboratorios_con_tramos_de_salida_distintos_pasan(self):
        # Y no se quejan de caer dentro del espacio de salida del entorno (172.30.0.0/16):
        # eso es justo lo que se le pide a una salida.
        errores = self.comprobar({
            "x_uno": lab("x_uno", ["10.44.0.0/16"],
                         [("salida", "172.30.10.0/24", {"exit": True})]),
            "y_dos": lab("y_dos", ["10.45.0.0/16"],
                         [("salida", "172.30.20.0/24", {"exit": True})]),
        })
        self.assertEqual(errores, [])

    def test_una_salida_no_pisa_la_red_interna_de_otro_laboratorio(self):
        errores = self.comprobar({
            "x_uno": lab("x_uno", ["10.44.0.0/16"],
                         [("salida", "172.30.10.0/24", {"exit": True})]),
            "y_dos": lab("y_dos", ["172.30.10.0/24"], []),
        })
        self.assertTrue(any("se pisa" in e for e in errores), errores)


class LosNumerosDeDecision(unittest.TestCase):
    """Dos ADR no pueden compartir número: el número es por lo que se citan.

    La comprobación mira el árbol que tiene delante, así que la prueba le da un
    directorio de verdad con ficheros de verdad: lo que se comprueba es el barrido,
    no una lista pasada a mano.
    """

    def comprobar(self, nombres):
        with tempfile.TemporaryDirectory() as temporal:
            carpeta = pathlib.Path(temporal)
            for nombre in nombres:
                (carpeta / nombre).write_text("# ADR\n")
            with mock.patch.object(checks, "DIR_DECISIONES", carpeta):
                return checks.comprobar_decisiones()

    def test_dos_ficheros_con_el_mismo_numero_se_rechazan(self):
        errores = self.comprobar([
            "0029-lo-uno.md",
            "0029-lo-otro.md",
            "0030-lo-tres.md",
        ])
        # El mensaje tiene que traer el número repetido y los ficheros que chocan, tal
        # cual, para que se vea de un golpe qué hay que renumerar.
        self.assertTrue(any("0029" in e for e in errores), errores)
        self.assertTrue(
            any("0029-lo-uno.md" in e and "0029-lo-otro.md" in e for e in errores),
            errores,
        )

    def test_numeros_distintos_pasan(self):
        errores = self.comprobar(["0001-uno.md", "0015-quince.md", "0028-veintiocho.md"])
        self.assertEqual(errores, [])

    def test_un_fichero_sin_prefijo_numerico_no_es_un_adr_y_se_ignora(self):
        # Un README o una nota sin número no es un ADR: no se le pide nada.
        errores = self.comprobar(["README.md", "0001-uno.md"])
        self.assertEqual(errores, [])

    def test_un_prefijo_mal_formado_se_avisa(self):
        # `29-` no son cuatro dígitos: en el directorio de ADR se avisa en vez de
        # ignorarlo, porque callarlo escondería un número mal escrito.
        errores = self.comprobar(["29-lo-uno.md", "0030-lo-tres.md"])
        self.assertTrue(any("29-lo-uno.md" in e for e in errores), errores)

    def test_un_prefijo_mal_formado_tambien_choca_por_su_numero(self):
        # `29-` choca con `0029-` por el VALOR del número aunque el prefijo esté mal:
        # quien corrija el formato debe ver la colisión en la misma ejecución, no en
        # una segunda pasada tras arreglar el guion que falta.
        errores = self.comprobar(["29-lo-uno.md", "0029-lo-otro.md"])
        self.assertTrue(any("29-lo-uno.md" in e for e in errores), errores)
        self.assertTrue(
            any("29-lo-uno.md" in e and "0029-lo-otro.md" in e for e in errores),
            errores,
        )


class LasDeclaracionesDeLosLaboratorios(unittest.TestCase):
    """La ficha que contradice su cableado se ve en `check`, sin leer `labs/` a mano.

    Cada laboratorio se valida contra el vocabulario cerrado —y contra el orden que el
    cable impone (ADR 0047)— en el chequeo global del repositorio, no en las pruebas del
    motor: `deployment_engine/` es el motor y no lee `labs/`.
    """

    def comprobar(self, etapa):
        rutas = {"x_orden": (RAIZ / "labs" / "x_orden" / "x_orden.yml",
                             self._lab(etapa))}
        with mock.patch.object(checks, "laboratorios", return_value=rutas):
            return checks.comprobar_declaraciones(entorno())

    @staticmethod
    def _lab(etapa):
        # El router da la red al puesto: declarar la misma etapa —o una anterior— es
        # declarar que arranca antes que quien le da la dirección.
        return {
            "lab": "x_orden",
            "address_spaces": ["10.44.0.0/16"],
            "networks": [{"name": "lan", "address": "10.44.1.0/24"}],
            "nodes": [
                {"role": "rte1", "type": "router", "stage": 1, "after": [],
                 "resources": {"cores": 1, "memory": 256, "disk": 1},
                 "networks": ["lan"], "address": "10.44.1.1/24"},
                {"role": "wsp1", "type": "workstation", "stage": etapa, "after": ["rte1"],
                 "resources": {"cores": 1, "memory": 256, "disk": 1},
                 "networks": ["lan"], "address": "dhcp"},
            ],
            "cables": ["rte1:1 -> wsp1:1"],
        }

    def test_un_nodo_que_arranca_antes_que_quien_le_da_la_red_se_rechaza(self):
        errores = self.comprobar(etapa=1)
        self.assertTrue(any("no puede arrancar antes" in e for e in errores), errores)

    def test_un_nodo_que_arranca_despues_de_quien_le_da_la_red_pasa(self):
        self.assertEqual(self.comprobar(etapa=2), [])


class ElResolutorDeUnHostEstatico(unittest.TestCase):
    """Un host estático escribe su resolutor a mano, y por eso se equivoca.

    Es el número que se queda pegado cuando un laboratorio se copia de otro: apunta a
    una dirección que ningún equipo del laboratorio tiene, la consulta sale por donde no
    hay nadie y la avería se lee como «no hay salida» tres capas más abajo. La prueba
    demuestra que `check` lo ve sin hipervisor, antes de que el despliegue lo esconda.
    """

    def comprobar(self, resolutor):
        lab = {
            "lab": "m_zona",
            "address_spaces": ["10.51.0.0/16", "10.52.0.0/24"],
            "networks": [{"name": "oficina", "address": "10.51.10.0/24"},
                         {"name": "sala", "address": "10.52.0.0/24"}],
            "nodes": [
                {"role": "fwe1", "type": "router", "stage": 1, "after": [],
                 "resources": {"cores": 1, "memory": 256, "disk": 1},
                 "networks": ["oficina", "sala"],
                 "configure": {"addresses": [{"network": "oficina", "address": "10.51.10.1/24"},
                                             {"network": "sala", "address": "10.52.0.1/24"}]}},
                {"role": "svs1", "type": "server", "stage": 2, "after": ["fwe1"],
                 "resources": {"cores": 1, "memory": 512, "disk": 4},
                 "networks": ["sala"], "address": "10.52.0.11/24",
                 "configure": {"files": [{"path": "/etc/resolv.conf",
                                          "content": f"nameserver {resolutor}\n"}]}},
            ],
            "cables": ["fwe1:2 -> svs1:1"],
        }
        rutas = {"m_zona": (RAIZ / "labs" / "m_zona" / "m_zona.yml", lab)}
        with mock.patch.object(checks, "laboratorios", return_value=rutas):
            return checks.comprobar_resolutores(entorno())

    def test_un_resolutor_que_no_es_la_puerta_de_la_red_del_nodo_se_rechaza(self):
        # 10.51.20.1 cae en el espacio del laboratorio y no es puerta de ninguna red de
        # svs1: es el número que quedó de copiar otro laboratorio.
        errores = self.comprobar("10.51.20.1")
        self.assertTrue(any("no es la puerta de ninguna de sus redes" in e for e in errores),
                        errores)

    def test_la_puerta_de_la_red_del_nodo_pasa(self):
        self.assertEqual(self.comprobar("10.52.0.1"), [])

    def test_la_puerta_de_otra_red_del_mismo_laboratorio_se_rechaza(self):
        # La puerta de la oficina existe, pero svs1 no está en la oficina: llegar a ella
        # no es resolver, y por eso no se acepta por el hecho de que sea una dirección viva.
        errores = self.comprobar("10.51.10.1")
        self.assertTrue(any("10.51.10.1" in e for e in errores), errores)

    def test_un_resolutor_de_fuera_del_laboratorio_se_deja_en_paz(self):
        # 1.1.1.1 no es del laboratorio: es de fuera, y ahí `check` no tiene nada que decir.
        self.assertEqual(self.comprobar("1.1.1.1"), [])


class LoQueUnaCarpetaDeLaboratorioDeclara(unittest.TestCase):
    """La carpeta de un laboratorio tiene un solo dueño, y sus ficheros se llaman como él.

    Un informe que se guarda en el repo se queda, pero con nombre: `<lab>-*.md`, igual que sus
    dibujos. Un `.md` suelto con otro nombre es o de otro laboratorio o de nadie, y las dos
    cosas ensucian una carpeta que se lee entera al abrir el laboratorio.
    """

    def setUp(self):
        self._previo = checks.RAIZ
        self.dir = tempfile.TemporaryDirectory()
        checks.RAIZ = pathlib.Path(self.dir.name)
        carpeta = checks.RAIZ / "labs" / "z_prueba"
        carpeta.mkdir(parents=True)
        (carpeta / "z_prueba.yml").write_text("lab: z_prueba\n")
        # El resto de la estructura (README, netlabs.yml, motor) no se toca: `check` recorre
        # lo que hay y lo que falta de primer nivel se declara aparte en sus pruebas.
        (checks.RAIZ / "README.md").write_text("x\n")

    def tearDown(self):
        checks.RAIZ = self._previo
        self.dir.cleanup()

    def errores(self):
        return [e for e in checks.comprobar_estructura() if "labs/z_prueba" in e]

    def test_un_informe_con_el_nombre_de_su_laboratorio_se_acepta(self):
        (checks.RAIZ / "labs" / "z_prueba" / "z_prueba-pentest-interno.md").write_text("informe\n")
        self.assertEqual(self.errores(), [])

    def test_un_markdown_con_otro_nombre_se_rechaza(self):
        (checks.RAIZ / "labs" / "z_prueba" / "pentest_report.md").write_text("informe\n")
        self.assertTrue(any("pentest_report.md" in e for e in self.errores()))

    def test_un_informe_de_otro_laboratorio_se_rechaza(self):
        (checks.RAIZ / "labs" / "z_prueba" / "y_otro-pentest.md").write_text("informe\n")
        self.assertTrue(any("y_otro-pentest.md" in e for e in self.errores()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
