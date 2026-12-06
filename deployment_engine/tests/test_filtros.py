# PROPÓSITO:   las pruebas de los filtros que unen Ansible con la capa pura. Se prueban
#              con datos inventados, sin hipervisor: lo que se demuestra es que un
#              invitado ajeno al motor no puede tumbar la lectura del clúster.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio; corren con
#              la biblioteca estándar (unittest).
# VER:         deployment_engine/filter_plugins/netlabs.py, tools/identity.py

import importlib.util
import json
import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
_spec = importlib.util.spec_from_file_location(
    "netlabs_filtros", RAIZ / "deployment_engine" / "filter_plugins" / "netlabs.py")
filtros = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(filtros)

sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))
import converge  # noqa: E402
import identity  # noqa: E402
import mapa  # noqa: E402


class LasDireccionesVivas(unittest.TestCase):
    def test_deriva_las_de_los_invitados_del_motor(self):
        invitados = [{"vmid": 100}, {"vmid": 200}]
        self.assertEqual(
            filtros.netlabs_direcciones_vivas(invitados, "10.30.0.0/16"),
            [str(identity.derive_management(100, "10.30.0.0/16")),
             str(identity.derive_management(200, "10.30.0.0/16"))])

    def test_un_invitado_ajeno_que_no_cabe_en_el_plano_se_salta(self):
        """Un invitado con un vmid que no cabe no puede bloquear el registro.

        Demuestra que sólo se derivan las direcciones de los invitados que pueden tener
        una del motor: un `vmid` 70000 en el clúster lanzaba `LabError` y dejaba el
        laboratorio sin registrar en la vista.
        """
        invitados = [{"vmid": 100}, {"vmid": 70000}]
        self.assertEqual(filtros.netlabs_direcciones_vivas(invitados, "10.30.0.0/16"),
                         [str(identity.derive_management(100, "10.30.0.0/16"))])

    def test_un_plano_mal_declarado_se_sigue_diciendo(self):
        with self.assertRaisesRegex(identity.LabError, "/16"):
            filtros.netlabs_direcciones_vivas([{"vmid": 100}], "10.30.0.0/24")


class LasRespuestasDelSondeoDeSalida(unittest.TestCase):
    """El sondeo cuenta lo que contó RouterOS en toda su lista, no sólo en la primera fila.

    `/tool/ping` contesta una fila por paquete y el contador de recibidos va en cada una:
    si el primer paquete se pierde y los siguientes vuelven, mirar sólo la primera fila
    paraba un laboratorio cuya salida funcionaba, diciendo que no había vuelto ninguno.
    """

    def test_un_primer_paquete_perdido_no_esconde_los_que_vuelven(self):
        respuesta = [{"seq": 0, "received": 0}, {"seq": 1, "received": 1},
                     {"seq": 2, "received": 3, "sent": 3}]
        self.assertEqual(filtros.netlabs_ping_recibidos(respuesta), 3)

    def test_sin_filas_ni_con_el_error_del_api_hay_respuestas(self):
        # Un sondeo agotado deja la respuesta sin la lista, y el API puede contestar con
        # un mapa de error: las dos cosas son «no volvió ninguno», no una excepción que
        # tape el mensaje del play.
        self.assertEqual(filtros.netlabs_ping_recibidos(None), 0)
        self.assertEqual(filtros.netlabs_ping_recibidos([]), 0)
        self.assertEqual(
            filtros.netlabs_ping_recibidos({"error": 400, "message": "no such host"}), 0)
        self.assertEqual(filtros.netlabs_ping_recibidos([{"seq": 0}]), 0)


class LosRecursosEscritos(unittest.TestCase):
    def test_pega_el_config_leido_y_respeta_el_que_no_lo_tiene(self):
        mundo = {"invitados": [{"vmid": 100, "cores": 1}, {"vmid": 101, "cores": 4}]}
        salida = filtros.netlabs_con_config(mundo, {"100": {"cores": 2, "memory": 2048}})
        self.assertEqual(salida["invitados"][0]["config_cores"], 2)
        self.assertEqual(salida["invitados"][0]["config_memory"], 2048)
        # El que no tiene config leído se queda con lo que dijo el clúster.
        self.assertNotIn("config_cores", salida["invitados"][1])
        self.assertNotIn("config_memory", salida["invitados"][1])

    def test_pega_las_tarjetas_del_config_sin_inventarlas(self):
        """Las tarjetas viajan con el config leído; sin config no se inventan.

        Demuestra que la diferencia puede comparar las tarjetas de un invitado que ya
        existe, y que un invitado sin config no se da por cambiado por la espalda.
        """
        mundo = {"invitados": [{"vmid": 100, "cores": 1}]}
        salida = filtros.netlabs_con_config(mundo, {
            "100": {"cores": 2, "memory": 2048,
                    "net": {"net0": "virtio=BC:24:00:00:00:00,bridge=vmbr0"}}})
        self.assertEqual(salida["invitados"][0]["config_interfaces"],
                         {"net0": "virtio=BC:24:00:00:00:00,bridge=vmbr0"})
        salida = filtros.netlabs_con_config(mundo, {"100": {"cores": 2, "memory": 2048}})
        self.assertNotIn("config_interfaces", salida["invitados"][0])


class LaHuellaDelMapaPorElFiltro(unittest.TestCase):
    """El comentario del mapa llega entero al motor: ahí viaja la huella de lo que escribió.

    Demuestra que el filtro no se queda el argumento: con la huella del dibujo que el plano
    pide, el mapa no se toca; con otra, se le vuelve a dejar la suya. Si el filtro se quedara
    el comentario, los dos casos saldrían iguales y un `apply` borraría el dibujo que alguien
    hubiera ajustado a mano, que es justo lo que la huella evita.
    """

    API = "http://127.0.0.1:8000/v1"
    LAB = {
        "lab": "z_prueba",
        "networks": [{"name": "lan1", "address": "10.20.0.0/24"}],
        "nodes": [{"role": "rte1", "name": "rte1", "type": "router",
                   "mgmt_address": "10.20.0.11", "networks": ["lan1"]}],
        "cables": [],
    }
    NODOS = LAB["nodes"]
    CENSO = [{"id": 100, "name": "rte1", "ipAddress": {"address": "10.20.0.11"}}]
    SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
           '<g data-area="Núcleo" data-x="10" data-y="10" data-ancho="180" data-alto="120" '
           'data-subred="10.20.0.0/24" data-nube="0"/>'
           '<g data-rol="rte1" data-x="60.0" data-y="60.0"/></svg>')

    def plan(self, actual, comentarios="", objeto=None):
        # El filtro, tal y como Ansible lo ve: lo que se comprueba es que el comentario del
        # mapa llega al motor y no se queda en el camino. El objeto va con sus banderas ya
        # encendidas —como el de un mapa que ya pasó por el motor— porque lo que se mira
        # aquí es la huella, no el marco de estado.
        if objeto is None:
            objeto = {"flags": {b: True for b in converge.BANDERAS_QUE_EL_MAPA_ENSENA}}
        cual = filtros.FilterModule().filters()["netlabs_netxms_mapa_ops"]
        return cual(self.LAB, self.NODOS, self.CENSO, actual,
                    self.API, "7", [], [], comentarios, objeto)

    def test_la_huella_del_dibujo_que_ya_esta_deja_el_mapa_quieto(self):
        dibujo = json.loads(self.plan(None)["ops"][0]["cuerpo"])
        comentario = f"netlabs lab=z_prueba plano={mapa.huella(dibujo)}"
        plan = self.plan(dibujo, comentario)
        self.assertEqual(plan["ops"], [], "el filtro no ha reenviado el comentario del mapa")
        self.assertEqual(plan["motivo"], "ya es el del plano")

    def test_una_huella_que_no_cuadra_hace_volver_a_dejarla(self):
        dibujo = json.loads(self.plan(None)["ops"][0]["cuerpo"])
        plan = self.plan(dibujo, f"netlabs lab=z_prueba plano={'0' * 40}")
        self.assertEqual(len(plan["ops"]), 1, "la huella vieja se ha quedado sin corregir")
        self.assertEqual(plan["motivo"], "la huella no cuadraba")


class LasBocasSinCableNacenCaidas(unittest.TestCase):
    """Una boca libre nace con el enlace bajado, no sólo colgada de un puente ciego."""

    def test_la_boca_sin_cable_lleva_link_down_y_las_demas_no(self):
        """La tarjeta de una boca libre se crea con `link_down=1`; las demás, no.

        Demuestra que una boca sin cable no queda en marcha dentro del hipervisor: el
        puente ciego la aísla de las otras tarjetas, pero sin bajar el enlace el invitado
        la ve conectada y el plano dice que hay un cable que nadie declaró.
        """
        nodo = {
            "vmid": 100, "cores": 1, "memory": 256, "disk": 1,
            "guest": "qemu", "name": "swa1", "description": "netlabs lab=z_bocas role=swa1",
            "image": "chr-7.25.1.raw",
            "interfaces": [
                {"index": 0, "mac": "BC:24:11:00:64:00", "bridge": "z_swa1p1_swc1p1",
                 "dummy": False, "network": "lan1"},
                {"index": 1, "mac": "BC:24:11:00:64:01", "bridge": "z_swa1libres",
                 "dummy": True, "network": None},
                {"index": 2, "mac": "BC:24:11:00:64:02", "bridge": "vmbr30",
                 "dummy": False, "management": True, "network": None},
            ],
        }
        entorno = {"proxmox": {"storage_guests": "local", "storage": "local",
                               "template_lxc": "local:vztmpl/debian"}}
        cuerpo = filtros.FilterModule().filters()["netlabs_create_body"](
            nodo, entorno, "z_bocas")
        self.assertEqual(cuerpo["net1"],
                         "virtio=BC:24:11:00:64:01,bridge=z_swa1libres,link_down=1")
        self.assertNotIn("link_down", cuerpo["net0"])
        self.assertNotIn("link_down", cuerpo["net2"])


class LaPuertaDeGestion(unittest.TestCase):
    """El puente lleva la puerta DECLARADA por el sitio, con la máscara de su espacio.

    La dirección es la misma que el plan da como puerta a los invitados: si el puente
    llevara la primera del tramo y el sitio declarara otra, los invitados saldrían por
    una puerta que no existe.
    """

    def puerta(self, gestion):
        return filtros.FilterModule().filters()["netlabs_puerta_de_gestion"](gestion)

    def test_un_slash_16(self):
        self.assertEqual(self.puerta({"address_space": "10.30.0.0/16",
                                      "gateway": "10.30.0.1"}),
                         {"address": "10.30.0.1", "netmask": "255.255.0.0"})

    def test_una_puerta_que_no_es_la_primera_del_tramo_se_respeta(self):
        """Demuestra que no se cambia una puerta válida por la primera del espacio.

        Con `gateway: 10.30.0.254`, el puente tiene que llevar esa misma dirección: los
        invitados la reciben como puerta, y ponerles la primera del tramo los dejaba sin
        salida.
        """
        self.assertEqual(self.puerta({"address_space": "10.30.0.0/16",
                                      "gateway": "10.30.0.254"}),
                         {"address": "10.30.0.254", "netmask": "255.255.0.0"})

    def test_un_slash_16_con_base_sin_ceros(self):
        self.assertEqual(self.puerta({"address_space": "172.20.0.0/16",
                                      "gateway": "172.20.0.1"}),
                         {"address": "172.20.0.1", "netmask": "255.255.0.0"})

    def test_un_espacio_que_no_es_un_slash_16_se_rechaza(self):
        """El plano de gestión es un /16: de él sale la dirección de cada equipo.

        Demuestra que el puente no acepta una máscara que el resto del motor no sabe
        interpretar, en vez de escribirla y descubrirlo al derivar la primera dirección.
        """
        with self.assertRaisesRegex(identity.LabError, "/16"):
            self.puerta({"address_space": "192.168.50.0/24",
                         "gateway": "192.168.50.1"})

    def test_una_puerta_fuera_del_espacio_se_rechaza(self):
        with self.assertRaises(identity.LabError):
            self.puerta({"address_space": "10.30.0.0/16", "gateway": "10.31.0.1"})



class ElOrdenDelApply(unittest.TestCase):
    """El mapa se dibuja antes de esperar al agente, y el orden no se toca sin querer.

    La espera del agente mira el poll de configuración de la vista, que va por horas: con
    ella delante, un laboratorio con nodos finales enseña en su mapa los aparatos de red de
    la pasada anterior y ninguno de los nodos finales —medido en un laboratorio de cinco
    nodos finales: ocho equipos dibujados, cinco ausentes con la ficha ya dada de alta—, y
    si la espera agota su tope el apply muere sin dibujar nada.
    """

    def test_el_mapa_va_antes_de_la_espera_del_agente(self):
        apply_yml = (RAIZ / "deployment_engine" / "playbooks" / "apply.yml").read_text()
        mapa_en = apply_yml.index("netxms_mapa.yml")
        agente_en = apply_yml.index("netxms_agente.yml")
        self.assertLess(mapa_en, agente_en,
                        "la espera del agente ha vuelto a ponerse delante del mapa")

    def test_el_mapa_no_espera_a_que_la_vista_sondee(self):
        """La orden de redibujar sale del plan de la biblioteca, no de la espera del agente."""
        apply_yml = (RAIZ / "deployment_engine" / "playbooks" / "apply.yml").read_text()
        self.assertIn("netxms_biblioteca_plan.sustituir", apply_yml)
        self.assertNotIn("netxms_biblioteca_plan.retirar", apply_yml,
                         "la biblioteca habla de `sustituir`; `retirar` no lo devuelve nadie")


if __name__ == "__main__":
    unittest.main()