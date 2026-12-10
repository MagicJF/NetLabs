# PROPÓSITO:   las pruebas de la capa pura del arranque: qué interfaz se llama qué
#              cuando el router nace. Se inventan el nodo y el entorno, sin hipervisor.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio.
#              Cada caso fija el MOTIVO: la pata de gestión es la que no tiene red.
# VER:         deployment_engine/tools/converge.py

import json
import base64
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import converge  # noqa: E402
import identity  # noqa: E402
import mapa  # noqa: E402
from identity import LabError  # noqa: E402


def entorno():
    return yaml.safe_load((RAIZ / "netlabs.yml").read_text())


def mundo():
    """El mundo vacío: un clúster sin invitados, para planificar sin hipervisor."""
    return {"node": "Proxmox", "used_vmids": [], "invitados": [], "bridges": [],
            "pools": []}


def router(dos_redes=True):
    """Un nodo de red con sus patas: las de laboratorio y la de gestión, la última."""
    interfaces = []
    if dos_redes:
        interfaces = [
            {"index": 0, "network": "lan1", "bridge": "b_rte1p1_wsp1p1"},
            {"index": 1, "network": "lan2", "bridge": "b_rte1p2_wsp2p1"},
        ]
    interfaces.append({"index": len(interfaces), "network": None, "bridge": "vmbr30"})
    return {
        "role": "rte1",
        "name": "rte1",
        "type": "router",
        "mgmt_address": "10.30.0.111",
        "interfaces": interfaces,
        "networks": [i["network"] for i in interfaces if i["network"] is not None],
    }


class Interfaces(unittest.TestCase):
    def test_la_pata_de_gestion_es_la_ultima_creada(self):
        # Con dos redes de laboratorio el motor crea net0, net1 y net2; la de
        # gestión es net2, o sea ether3. Contar `networks` daría ether2 y la
        # dirección acabaría en una red de laboratorio.
        self.assertEqual(converge.management_interface(router()), "ether3")

    def test_una_sola_red_de_laboratorio_da_ether2(self):
        self.assertEqual(converge.management_interface(router(dos_redes=False)), "ether1")

    def test_sin_pata_de_gestion_se_para(self):
        nodo = router()
        nodo["interfaces"] = [i for i in nodo["interfaces"] if i["network"] is not None]
        with self.assertRaises(converge.LabError):
            converge.management_interface(nodo)

    def test_el_script_pone_la_direccion_en_la_pata_de_gestion(self):
        # La dirección va a la pata de gestión —la última, ether3— y no a una de
        # laboratorio (ether2). Se localiza por su `default-name`, no por el nombre
        # actual, para que valga también tras la renombrada (ADR 0032).
        script = converge.bootstrap_script(router(), entorno(), "clave")
        self.assertIn("interface=$pata", script)
        self.assertIn('default-name="ether3"', script)
        self.assertNotIn('default-name="ether2"', script)

    def test_el_arranque_recupera_la_direccion_de_una_tarjeta_ya_mgmt(self):
        # Recuperación: un router que pierde su dirección de gestión con la tarjeta ya
        # renombrada a `mgmt` la recupera en el siguiente arranque. El script no clava
        # `ether3` —que ya dejó de ser su nombre—: resuelve la tarjeta por su
        # `default-name`, la marca que sobrevive a la renombrada (ADR 0032), así que la
        # encuentra igual con el nombre que tenga.
        script = converge.bootstrap_script(router(), entorno(), "clave")
        self.assertNotIn("interface=ether3", script)
        self.assertIn('default-name="ether3"', script)
        self.assertIn("interface=$pata", script)

    def test_el_arranque_espera_a_que_la_pata_aparezca(self):
        # Un invitado de 26 tarjetas puede tardar en enumerarlas: el arranque espera a que
        # la boca de gestión exista en vez de escribir en ninguna parte y terminar «done».
        script = converge.bootstrap_script(router(), entorno(), "clave")
        self.assertIn(":while", script)
        self.assertIn(":delay 2s", script)
        self.assertIn("/ip address add", script)

    def test_el_arranque_busca_la_pata_por_su_nombre_de_fabrica(self):
        # Con `bocas: cableadas` la pata de gestión conserva el nombre de su boca
        # (`ether5`) pero RouterOS la creó en el segundo sitio (`ether2`). El script la
        # busca por el nombre de FÁBRICA: buscar `ether5` no encontraría nada y el equipo
        # se quedaría sin dirección de gestión.
        nodo = router()
        gestion = [i for i in nodo["interfaces"] if i.get("network") is None][-1]
        gestion["name"] = "ether5"
        gestion["default_name"] = "ether2"
        script = converge.bootstrap_script(nodo, entorno(), "clave")
        self.assertIn('default-name="ether2"', script)
        self.assertNotIn('default-name="ether5"', script)

    def test_una_red_de_laboratorio_se_nombra_desde_uno(self):
        # `net0` de la API es `ether1` del router. Contar desde cero daría ether0,
        # que no existe y hace que la dirección se escriba en ninguna interfaz.
        self.assertEqual(converge.interface_of(router(), "lan1"), "ether1")
        self.assertEqual(converge.interface_of(router(), "lan2"), "ether2")

    def test_una_red_que_el_nodo_no_tiene_no_inventa_pata(self):
        self.assertIsNone(converge.interface_of(router(), "lan3"))


class LasBocasEnSuSitio(unittest.TestCase):
    """Bocas corridas y bocas que faltan: se separan porque no pesan igual."""

    def aparato(self, *nombres, gestion=True):
        tarjetas = [{"index": k, "name": n, "network": "lan"} for k, n in enumerate(nombres)]
        if gestion:
            tarjetas.append({"index": len(tarjetas), "name": "mgmt", "network": None,
                             "management": True})
        return {"role": "swa2", "name": "swa2", "interfaces": tarjetas}

    def leido(self, *pares):
        """La lectura de `/rest/interface`: nombre, `default-name` y, si se da, el `.id`.

        Sin `.id` se numera por el orden en que llegan, que es lo que hace el aparato al
        crearlas.
        """
        fichas = []
        for puesto, par in enumerate(pares, start=1):
            nombre, fabrica = par[0], par[1]
            ident = par[2] if len(par) > 2 else f"*{puesto:X}"
            fichas.append({"type": "ether", "name": nombre, "default-name": fabrica,
                           ".id": ident})
        return fichas

    def test_el_aparato_que_enumera_en_orden_no_dice_nada(self):
        aparato = self.aparato("ether1", "ether2", "ether3")
        self.assertEqual(converge.bocas_descolocadas(aparato, self.leido(
            ("ether1", "ether1"), ("ether2", "ether2"), ("ether3", "ether3"),
            ("mgmt", "ether4"))), {"faltan": [], "corridas": []})

    def test_un_aparato_recien_nacido_no_canta_sus_sfp_sin_renombrar(self):
        # La comprobación corre ANTES de renombrar: los SFP todavía se llaman
        # `ether25`/`ether26` y su boca final no existe aún. Mirar el nombre puesto acusaba
        # al aparato de tener las bocas corridas sin tenerlas (medido).
        aparato = self.aparato("ether1", "ether2", "sfp-sfpplus1")
        self.assertEqual(converge.bocas_descolocadas(aparato, self.leido(
            ("ether1", "ether1"), ("ether2", "ether2"), ("ether3", "ether3"),
            ("mgmt", "ether4"))), {"faltan": [], "corridas": []})

    def test_una_boca_que_llega_la_ultima_deja_las_demas_corridas(self):
        aparato = self.aparato("ether1", "ether2", "ether3")
        dicho = converge.bocas_descolocadas(aparato, self.leido(
            ("ether1", "ether1"), ("ether3", "ether3"), ("ether2", "ether2"),
            ("mgmt", "ether4")))
        self.assertEqual(dicho["faltan"], [])
        self.assertEqual(dicho["corridas"], [
            "la boca 2 la numera ether3 y su aparato la llama ether2",
            "la boca 3 la numera ether2 y su aparato la llama ether3",
        ])

    def test_la_lista_por_nombre_no_es_el_orden_de_creacion(self):
        # Medido en un router del hipervisor: `/rest/interface` devuelve `ether1..ether8, mgmt, sfp-sfpplus1`
        # —ordena por nombre— y el orden de creación era el bueno. Comparar la lista tal
        # cual acusaba al aparato de tener la boca 9 corrida sin tenerla.
        aparato = self.aparato("ether1", "ether2", "sfp-sfpplus1")
        dicho = converge.bocas_descolocadas(aparato, self.leido(
            ("ether1", "ether1", "*2"), ("ether2", "ether2", "*3"),
            ("mgmt", "ether4", "*5"), ("sfp-sfpplus1", "ether3", "*4")))
        self.assertEqual(dicho, {"faltan": [], "corridas": []})

    def test_el_orden_es_numerico_cruzando_el_salto_de_la_letra(self):
        # El `.id` es hexadecimal: `*9`, `*A`, `*B`, `*10`. Ordenado como texto, `*10` se
        # colaría el primero y un switch de 27 tarjetas —que cruza ese salto— quedaría con
        # las bocas corridas sin estarlo.
        aparato = self.aparato("ether1", "ether2", "ether3")
        dicho = converge.bocas_descolocadas(aparato, self.leido(
            ("mgmt", "ether4", "*10"), ("ether1", "ether1", "*9"),
            ("ether3", "ether3", "*B"), ("ether2", "ether2", "*A")))
        self.assertEqual(dicho, {"faltan": [], "corridas": []})

    def test_una_boca_de_menos_se_nombra(self):
        aparato = self.aparato("ether1", "ether2", "ether3")
        dicho = converge.bocas_descolocadas(aparato, self.leido(
            ("ether1", "ether1"), ("ether2", "ether2")))
        # Faltan dos: la tercera boca y la de gestión, que también es una tarjeta del
        # aparato desde ADR 0042 y en esta lectura no ha llegado.
        self.assertEqual(dicho["faltan"], ["ether3", "mgmt"])
        self.assertEqual(dicho["corridas"], [])

    def test_falta_la_ultima_tarjeta_del_panel(self):
        # La última tarjeta es la de gestión, y también es una boca del aparato (ADR
        # 0042): si no llega, el panel está incompleto y se dice. Antes se saltaba por
        # llevar la marca de gestión y el `apply` aceptaba un aparato con una boca menos.
        aparato = self.aparato("ether1", "ether2", "ether3")
        dicho = converge.bocas_descolocadas(aparato, self.leido(
            ("ether1", "ether1"), ("ether2", "ether2"), ("ether3", "ether3")))
        self.assertEqual(dicho["faltan"], ["mgmt"])
        self.assertEqual(dicho["corridas"], [])

    def test_una_boca_que_falta_en_medio_se_nombra_aunque_la_lista_no_encoga(self):
        # La tarjeta de gestión ocupa un sitio en la lista: con `ether2` ausente y la de
        # gestión presente hay tantas tarjetas como bocas, y contar por longitud decía
        # «no falta ninguna» —el apply seguía y reventaba al añadir `ether2` al puente—.
        aparato = self.aparato("ether1", "ether2", "ether3")
        dicho = converge.bocas_descolocadas(aparato, self.leido(
            ("ether1", "ether1"), ("ether3", "ether3"), ("mgmt", "ether4")))
        self.assertEqual(dicho["faltan"], ["ether2"])
        # La boca que no está no se cuenta ADEMÁS como corrida: un defecto, un aviso. La 3
        # sí lo está y su tarjeta es la del cuarto sitio de fábrica, así que se dice.
        self.assertEqual(dicho["corridas"],
                         ["la boca 3 la numera ether4 y su aparato la llama ether3"])


class ElRemedioDeLasBocas(unittest.TestCase):
    """Qué se hace con un aparato que numera mal: rehacerlo o pararlo, nunca destruirlo a ciegas."""

    corridas = {"corridas": ["la boca 2 la numera ether3 y su aparato la llama ether2"],
                "faltan": []}

    def test_un_aparato_que_ya_existia_no_se_destruye(self):
        # Rehacer un invitado que ya existía se lleva por delante su configuración, incluidas
        # las áreas que el laboratorio no declara. Se para y se dice; no se toca.
        dicho = converge.remedio_de_bocas(self.corridas, recien_nacido=False, intentos=0, tope=3)
        self.assertEqual(dicho["accion"], "parar_existente")
        self.assertIn("la boca 2", dicho["motivo"])

    def test_un_aparato_recien_nacido_se_rehace_hasta_el_tope(self):
        self.assertEqual(
            converge.remedio_de_bocas(self.corridas, True, 0, 3)["accion"], "rehacer")
        # Con dos recreaciones hechas aún cabe la tercera; con tres, el tope está agotado.
        self.assertEqual(
            converge.remedio_de_bocas(self.corridas, True, 2, 3)["accion"], "rehacer")
        self.assertEqual(
            converge.remedio_de_bocas(self.corridas, True, 3, 3)["accion"], "parar_agotado")

    def test_sin_bocas_fuera_de_sitio_no_se_hace_nada(self):
        dicho = converge.remedio_de_bocas({"corridas": [], "faltan": []}, recien_nacido=True,
                                          intentos=0, tope=3)
        self.assertEqual(dicho["accion"], "nada")
        self.assertEqual(dicho["motivo"], "")

    def test_una_boca_que_falta_tambien_se_remedia(self):
        # Un aparato al que le falta una tarjeta no es el declarado: cuenta igual que una
        # boca corrida, y el motivo la nombra.
        dicho = converge.remedio_de_bocas({"corridas": [], "faltan": ["ether7"]},
                                          recien_nacido=True, intentos=0, tope=3)
        self.assertEqual(dicho["accion"], "rehacer")
        self.assertIn("ether7", dicho["motivo"])


class LaPataDeGestionConservaSuNombre(unittest.TestCase):
    """La pata de gestión se llama como el panel y se marca en el `comment` (ADR 0049).

    Se reconoce por su `default-name` —el nombre de fábrica del CHR, que sobrevive a
    cualquier renombrada—, no por su nombre actual: así la segunda pasada no vuelve a
    escribir nada. La marca va en el `comment`, no en el nombre: un nombre, no dos.
    """

    def test_una_pata_renombrada_vuelve_a_su_nombre_de_panel_y_se_marca(self):
        # `router()` con dos redes crea net0, net1 y net2; la de gestión es net2, o sea
        # ether3. Un apply viejo la dejó en `mgmt`: se devuelve a su nombre y se marca.
        actual = {"identity": {"name": "rte1"}, "addresses": [],
                  "interfaces": [{".id": "*1", "name": "lo"},
                                 {".id": "*2", "name": "ether1", "default-name": "ether1"},
                                 {".id": "*3", "name": "ether2", "default-name": "ether2"},
                                 {".id": "*4", "name": "mgmt", "default-name": "ether3"}]}
        ops = converge.ros_ops(nodo_router(), actual, "clave")
        # Dos llamadas sobre la misma tarjeta: la marca y —en la pasada de las bocas, que
        # ordena todas las renombradas juntas— la vuelta a su nombre de panel.
        self.assertEqual([(o["method"], o["path"], o["body"]) for o in ops],
                         [("PATCH", "/rest/interface/*4",
                           {"comment": f"e3 {converge.MARCA_DE_GESTION}"}),
                          ("PATCH", "/rest/interface/*4", {"name": "ether3"})])
        self.assertIn("gestión", ops[0]["effect"].replace("gestion", "gestión"))
        self.assertIn("ether3", ops[1]["effect"])

    def test_con_su_nombre_solo_se_escribe_la_marca(self):
        actual = {"identity": {"name": "rte1"}, "addresses": [],
                  "interfaces": [{".id": "*4", "name": "ether3", "default-name": "ether3"}]}
        ops = converge.ros_ops(nodo_router(), actual, "clave")
        self.assertEqual([(o["method"], o["path"], o["body"]) for o in ops],
                         [("PATCH", "/rest/interface/*4",
                           {"comment": f"e3 {converge.MARCA_DE_GESTION}"})])

    def test_ya_marcada_y_con_su_nombre_no_reescribe_nada(self):
        actual = {"identity": {"name": "rte1"}, "addresses": [],
                  "interfaces": [{".id": "*4", "name": "ether3", "default-name": "ether3",
                                  "comment": f"e3 {converge.MARCA_DE_GESTION}"}]}
        self.assertEqual(converge.ros_ops(nodo_router(), actual, "clave"), [])

    def test_se_marca_aunque_el_equipo_no_declare_areas(self):
        # Un switch nace con `configure: {}` y también tiene pata de gestión (la última).
        nodo = {"role": "swc1", "name": "swc1", "type": "switch",
                "networks": [{"name": "lan"}],
                "interfaces": [{"index": 0, "network": "lan"},
                               {"index": 1, "network": None}],
                "configure": {}}
        actual = {"identity": {"name": "swc1"},
                  "bridges": [{"name": "netlabs-lan"}],
                  "bridge_ports": [{".id": "*1", "bridge": "netlabs-lan",
                                    "interface": "ether1"}],
                  "interfaces": [{".id": "*9", "name": "ether2", "default-name": "ether2"}]}
        ops = converge.ros_ops(nodo, actual, "clave", {}, None)
        self.assertEqual([(o["method"], o["path"], o["body"]) for o in ops],
                         [("PATCH", "/rest/interface/*9",
                           {"comment": f"e2 {converge.MARCA_DE_GESTION}"})])

    def test_una_lectura_sin_default_name_no_adivina(self):
        # Sin la marca que sobrevive a la renombrada no se marca nada a ciegas: el nombre
        # actual de una boca no demuestra que sea la de gestión.
        actual = {"identity": {"name": "rte1"}, "addresses": [],
                  "interfaces": [{".id": "*4", "name": "ether3"}]}
        self.assertEqual(converge.ros_ops(nodo_router(), actual, "clave"), [])


def nodo_router(dos_redes=True):
    return router(dos_redes)


class LaDiferencia(unittest.TestCase):
    def test_una_direccion_que_falta_se_escribe_en_su_pata(self):
        nodo = nodo_router()
        nodo["configure"] = {"addresses": [{"network": "lan1", "address": "10.44.1.1/24"}]}
        ops = converge.ros_ops(nodo, {"addresses": []}, "clave")
        direcciones = [o for o in ops if o["path"] == "/rest/ip/address"]
        self.assertEqual(len(direcciones), 1)
        self.assertEqual(direcciones[0]["method"], "PUT")
        self.assertEqual(direcciones[0]["body"]["interface"], "ether1")

    def test_un_servicio_que_no_existe_se_dice_y_no_se_inventa(self):
        nodo = nodo_router()
        nodo["configure"] = {"services": {"wsss": True}}
        with self.assertRaisesRegex(converge.LabError, "wsss"):
            converge.ros_ops(nodo, {"services": [{"name": "www", ".id": "*1"}]}, "clave")

    def test_un_servicio_apagado_se_enciende_por_su_id(self):
        nodo = nodo_router()
        nodo["configure"] = {"services": {"www": True}}
        ops = converge.ros_ops(nodo, {"identity": {"name": "rte1"},
                                      "services": [{"name": "www", ".id": "*2", "disabled": "true"}]}, "clave")
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["method"], "PATCH")
        self.assertEqual(ops[0]["path"], "/rest/ip/service/*2")


class ElFiltroDelCortafuegos(unittest.TestCase):
    """El filtro es una política ordenada, y rehacerlo es la única forma de que no quede a medias."""

    def nodo(self):
        nodo = router()
        nodo["type"] = "firewall"
        nodo["configure"] = {"firewall": {
            "input": [
                {"action": "accept", "connection_state": ["established", "related"],
                 "comment": "respuestas de lo que salió"},
                {"action": "accept", "protocol": "icmp", "comment": "diagnóstico"},
                {"action": "drop", "log": True, "comment": "lo demás"},
            ],
            "forward": [
                {"action": "accept", "in_interface": "lan1", "protocol": "tcp",
                 "dst_port": 443, "comment": "la web desde dentro"},
                {"action": "drop", "comment": "nada más atraviesa"},
            ],
        }}
        return nodo

    @staticmethod
    def gestion(cadena):
        """La regla de la pata de gestión: la escribe el motor, no el laboratorio (ADR 0053)."""
        return {".id": f"*g{cadena}", "chain": cadena, "action": "accept",
                "in-interface": "ether3",
                "comment": "netlabs-la gestión del sitio entra por su pata"}

    @staticmethod
    def regla(cadena, accion, comentario, **extra):
        regla = {".id": f"*{abs(hash((cadena, comentario))) % 900 + 10}",
                 "chain": cadena, "action": accion,
                 "comment": f"netlabs-{comentario}"}
        regla.update(extra)
        # Lo que el equipo devuelve tras el primer apply: la regla que registra lleva su
        # nombre en cada línea, y sin él la comparación la daría por distinta para siempre.
        if str(regla.get("log", "")).lower() in ("true", "yes"):
            regla["log-prefix"] = converge._prefijo_de_regla(
                {"log": True, "comment": comentario}, cadena, 0)
        return regla

    def test_un_equipo_sin_reglas_las_escribe_en_el_orden_declarado(self):
        ops = converge.ros_ops(self.nodo(), {"identity": {"name": "rte1"}}, "clave")
        reglas = [o["body"] for o in ops if o["path"] == "/rest/ip/firewall/filter"]
        self.assertEqual([(r["chain"], r["action"]) for r in reglas],
                         [("input", "accept"), ("input", "accept"), ("input", "accept"),
                          ("input", "drop"),
                          ("forward", "accept"), ("forward", "accept"), ("forward", "drop")])
        # La primera de cada cadena es la de la pata de gestión: sin ella, el `drop`
        # dejaría el equipo donde sólo se llega por consola.
        self.assertEqual([r["in-interface"] for r in reglas[:1]], ["ether3"])
        self.assertEqual(reglas[4]["in-interface"], "ether3")
        # Las redes se citan por su nombre en el laboratorio y se escriben por su pata.
        self.assertEqual(reglas[4]["in-interface"], "ether3")
        self.assertEqual(reglas[5]["dst-port"], "443")
        self.assertEqual(reglas[3]["log"], "yes")

    def test_la_segunda_pasada_no_escribe_nada(self):
        actual = {"identity": {"name": "rte1"}, "firewall_filter": [
            self.gestion("input"),
            self.regla("input", "accept", "respuestas de lo que salió",
                       **{"connection-state": "established,related"}),
            self.regla("input", "accept", "diagnóstico", protocol="icmp"),
            self.regla("input", "drop", "lo demás", log="true"),
            self.regla("forward", "accept", "la web desde dentro", protocol="tcp",
                       **{"in-interface": "ether1", "dst-port": "443"}),
            self.regla("forward", "drop", "nada más atraviesa"),
        ]}
        actual["firewall_filter"].insert(3, self.gestion("forward"))
        self.assertEqual(converge.ros_ops(self.nodo(), actual, "clave"), [])

    def las_declaradas(self):
        """Las reglas del nodo tal y como las devolvería RouterOS tras el primer apply."""
        return [
            self.gestion("input"),
            self.regla("input", "accept", "respuestas de lo que salió",
                       **{"connection-state": "established,related"}),
            self.regla("input", "accept", "diagnóstico", protocol="icmp"),
            self.regla("input", "drop", "lo demás", log="true"),
            self.gestion("forward"),
            self.regla("forward", "accept", "la web desde dentro", protocol="tcp",
                       **{"in-interface": "ether1", "dst-port": "443"}),
            self.regla("forward", "drop", "nada más atraviesa"),
        ]

    def ops_de_filtro(self, actual, nodo=None):
        return [o for o in converge.ros_ops(nodo or self.nodo(), actual, "clave")
                if o["path"].startswith("/rest/ip/firewall/filter")]

    def test_la_gestion_del_sitio_va_delante_de_cualquier_drop(self):
        """La pata de gestión no la filtra el laboratorio (ADR 0053).

        Demuestra que el `drop` declarado no puede dejar el equipo sin la puerta por la
        que entran el motor y lo que observa el sitio: la regla de gestión se escribe
        antes que la primera regla del laboratorio, en las dos cadenas.
        """
        ops = self.ops_de_filtro({"identity": {"name": "rte1"}})
        primeras = {}
        for op in ops:
            if op["method"] != "PUT":
                continue
            cadena = op["body"]["chain"]
            primeras.setdefault(cadena, op["body"])
        for cadena in ("input", "forward"):
            self.assertEqual(primeras[cadena]["action"], "accept")
            self.assertEqual(primeras[cadena]["in-interface"], "ether3")

    def test_una_regla_ajena_delante_obliga_a_rehacer_el_tramo(self):
        """Una regla ajena por delante puede saltarse el `drop`: la cadena no se da por buena.

        Demuestra que la comprobación no se queda en el contenido de las reglas propias:
        si una regla de otro ocupa la primera posición de la cadena, el motor rehace su
        tramo delante de ella aunque las firmas propias coincidan con lo declarado.
        """
        ajeno = {".id": "*1", "chain": "input", "action": "accept", "comment": "puesta a mano"}
        actual = {"identity": {"name": "rte1"},
                  "firewall_filter": [ajeno] + self.las_declaradas()}
        ops = self.ops_de_filtro(actual)
        self.assertEqual([o["method"] for o in ops if not o.get("tras_restricciones")],
                         ["PUT"] * 4)
        self.assertEqual([o["method"] for o in ops if o.get("tras_restricciones")],
                         ["DELETE"] * 4)
        self.assertTrue(all(o["body"].get("place-before") == "*1"
                            for o in ops if o["method"] == "PUT"))

    def test_una_condicion_extra_en_una_regla_propia_la_rehace(self):
        """Un `src-port` añadido a mano cambia lo que la regla hace y no puede ignorarse.

        Demuestra que la firma compara también las condiciones que el motor no escribe:
        sin ellas, la regla se daría por buena y dejaría de aceptar el tráfico declarado.
        """
        actual = {"identity": {"name": "rte1"}, "firewall_filter": self.las_declaradas()}
        actual["firewall_filter"][1]["src-port"] = "22"
        ops = self.ops_de_filtro(actual)
        self.assertIn("PUT", [o["method"] for o in ops])
        self.assertIn("DELETE", [o["method"] for o in ops])

    def test_un_cambio_de_mayusculas_en_el_comentario_se_escribe(self):
        """El comentario se compara tal cual: `Diagnóstico` no es `diagnóstico`.

        Demuestra que cambiar sólo las mayúsculas de un comentario propio llega al equipo,
        en vez de quedarse en la lectura como si ya estuviera puesto.
        """
        actual = {"identity": {"name": "rte1"}, "firewall_filter": self.las_declaradas()}
        actual["firewall_filter"][1]["comment"] = "netlabs-Diagnóstico"
        ops = self.ops_de_filtro(actual)
        self.assertIn("PUT", [o["method"] for o in ops])
        self.assertIn("DELETE", [o["method"] for o in ops])

    def test_renombrar_una_boca_no_rehace_el_filtro(self):
        """La lectura es anterior a la renombrada: el filtro se compara con el nombre nuevo.

        Demuestra que el plan no borra y recrea un tramo que RouterOS ya habrá dejado
        correcto cuando la misma pasada devuelva la boca a su nombre.
        """
        nodo = self.nodo()
        nodo["interfaces"][0]["name"] = "lan-uno"
        nodo["interfaces"][0]["default_name"] = "ether1"
        actual = {"identity": {"name": "rte1"},
                  "interfaces": [{"default-name": "ether1", "name": "ether1", ".id": "*1"},
                                 {"default-name": "ether3", "name": "ether3", ".id": "*3"}],
                  "firewall_filter": self.las_declaradas()}
        self.assertEqual(self.ops_de_filtro(actual, nodo), [])

    def test_una_regla_de_otro_no_se_toca_y_las_nuestras_van_delante(self):
        ajeno = {".id": "*1", "chain": "input", "action": "accept", "comment": "puesta a mano"}
        ops = converge.ros_ops(self.nodo(), {"identity": {"name": "rte1"},
                                             "firewall_filter": [ajeno]}, "clave")
        self.assertEqual([o["method"] for o in ops if o["path"].startswith("/rest/ip/firewall/filter")],
                         ["PUT"] * 7)
        # La cadena `input` tiene una regla ajena: las nuestras van delante de ella. La
        # `forward` no tiene ninguna, así que se añaden al final.
        entrada = [o for o in ops if o["path"] == "/rest/ip/firewall/filter"
                   and o["body"]["chain"] == "input"]
        self.assertTrue(all(o["body"]["place-before"] == "*1" for o in entrada))
        salida = [o for o in ops if o["path"] == "/rest/ip/firewall/filter"
                  and o["body"]["chain"] == "forward"]
        self.assertTrue(all("place-before" not in o["body"] for o in salida))

    def test_una_regla_propia_apagada_se_vuelve_a_poner(self):
        actual = {"identity": {"name": "rte1"}, "firewall_filter": [
            self.regla("input", "accept", "respuestas de lo que salió",
                       **{"connection-state": "established,related", "disabled": "true"}),
        ]}
        ops = self.ops_de_filtro(actual)
        # Las nuevas entran primero; la vieja se retira en la segunda oleada, para que un
        # fallo al rehacer no deje la cadena sin política.
        self.assertEqual([o["method"] for o in ops if not o.get("tras_restricciones")],
                         ["PUT"] * 7)
        self.assertEqual([o["method"] for o in ops if o.get("tras_restricciones")],
                         ["DELETE"])

    def test_filtrar_por_una_red_que_no_es_suya_se_dice(self):
        nodo = self.nodo()
        nodo["configure"]["firewall"]["forward"][0]["in_interface"] = "lan9"
        with self.assertRaisesRegex(converge.LabError, "lan9"):
            converge.ros_ops(nodo, {"identity": {"name": "rte1"}}, "clave")

    def test_cambiar_el_orden_rehace_el_tramo_entero(self):
        actual = {"identity": {"name": "rte1"}, "firewall_filter": [
            self.regla("input", "drop", "lo demás", log="true"),
            self.regla("input", "accept", "diagnóstico", protocol="icmp"),
            self.regla("input", "accept", "respuestas de lo que salió",
                       **{"connection-state": "established,related"}),
        ]}
        ops = self.ops_de_filtro(actual)
        self.assertEqual(sum(1 for o in ops if o["method"] == "DELETE"), 3)
        self.assertEqual([o["body"]["comment"] for o in ops if o["method"] == "PUT"][:4],
                         ["netlabs-la gestión del sitio entra por su pata",
                          "netlabs-respuestas de lo que salió", "netlabs-diagnóstico",
                          "netlabs-lo demás"])
        # Primero se escriben las nuevas y sólo después se retiran las viejas: el tramo
        # nunca se queda sin política entre las dos versiones.
        self.assertEqual([o["method"] for o in ops if not o.get("tras_restricciones")],
                         ["PUT"] * 7)
        self.assertEqual([o["method"] for o in ops if o.get("tras_restricciones")],
                         ["DELETE"] * 3)



class LaDireccionSueltaSeGuardaSinMascara(unittest.TestCase):
    """RouterOS no guarda el `/32`: una regla con él se rehacía en cada pasada.

    Medido en `fwe1`: las siete reglas de `forward` estaban escritas, en su orden y con
    su comentario, y el motor las daba por ausentes porque comparaba `10.90.0.10/32` con
    el `10.90.0.10` que el aparato devuelve. Como la comparación de una cadena es
    posicional, una sola regla con `/32` mandaba rehacer las siete.
    """

    def test_la_firma_ignora_la_mascara_de_una_sola_direccion(self):
        escrito = converge._firma_de_regla({"chain": "forward", "action": "accept",
                                           "dst-address": "10.90.0.10/32"})
        leido = converge._firma_de_regla({"chain": "forward", "action": "accept",
                                          "dst-address": "10.90.0.10"})
        self.assertEqual(escrito, leido)

    def test_la_red_con_su_mascara_no_se_toca(self):
        a = converge._firma_de_regla({"dst-address": "10.82.0.0/16"})
        b = converge._firma_de_regla({"dst-address": "10.82.0.0/16"})
        self.assertEqual(a, b)
        self.assertNotEqual(a, converge._firma_de_regla({"dst-address": "10.82.0.0"}))

    def test_lo_que_se_escribe_va_sin_la_mascara_de_una(self):
        cuerpo, _ = converge._regla_de_filtro({"name": "fwe1", "networks": {}},
                                              "forward",
                                              {"action": "accept",
                                               "dst_address": "10.90.0.10/32"},
                                              1)
        self.assertEqual(cuerpo["dst-address"], "10.90.0.10")

class ElNombreDeLaReglaAlRegistrar(unittest.TestCase):
    """Lo que el equipo escribe en cada línea: el nombre de la regla que la tiró.

    Sin él, el aviso dice de dónde a dónde iba el paquete pero no por qué se rechazó, y
    quien lo lee tiene que ir a mirar el filtro. El aparato corta en 31 caracteres y no
    avisa (medido), así que se corta aquí y en un guion.
    """

    def test_se_deriva_del_comentario_del_laboratorio(self):
        self.assertEqual(
            converge._prefijo_de_regla(
                {"log": True, "comment": "nor does the world"}, "input", 2),
            "nor-does-the-world")

    def test_un_nombre_declarado_manda(self):
        self.assertEqual(
            converge._prefijo_de_regla(
                {"log": True, "name": "sala-no-oficina", "comment": "lo que sea"}, "forward", 4),
            "sala-no-oficina")

    def test_cabe_en_lo_que_admite_el_aparato_y_corta_en_un_guion(self):
        largo = converge._prefijo_de_regla(
            {"log": True, "comment": "the server does not reach into the office"}, "forward", 4)
        self.assertLessEqual(len(largo), converge.NOMBRE_DE_REGLA_MAX)
        self.assertFalse(largo.endswith("-"))
        self.assertEqual(largo, "the-server-does-not-reach")

    def test_una_regla_sin_log_no_lleva_nombre(self):
        self.assertEqual(converge._prefijo_de_regla({"comment": "acepta"}, "forward", 1), "")

    def test_un_nombre_declarado_que_el_aparato_no_admite_se_dice(self):
        with self.assertRaisesRegex(converge.LabError, "minúsculas"):
            converge._prefijo_de_regla({"log": True, "name": "Sala No Oficina"}, "forward", 4)

    def test_la_regla_escrita_lleva_su_nombre(self):
        cuerpo, _ = converge._regla_de_filtro(
            {"name": "fwe1", "networks": {}}, "forward",
            {"action": "drop", "log": True, "comment": "the world does not come in"}, 5)
        self.assertEqual(cuerpo["log"], "yes")
        self.assertEqual(cuerpo["log-prefix"], "the-world-does-not-come-in")

    def test_un_nombre_declarado_en_el_yaml_llega_al_cuerpo_del_aparato(self):
        """El camino completo: YAML del laboratorio → plan → cuerpo REST.

        Demuestra que lo que el laboratorio declara se escribe tal cual en `log-prefix`.
        Greptile señala que `identity` no admitía `name`: el campo moría en la validación
        antes de llegar a esta rama, así que esta prueba fija que la puerta de la
        declaración y la del aparato hablan del mismo nombre.
        """
        lab = yaml.safe_load((RAIZ / "labs" / "b_router_dos_puestos"
                              / "b_router_dos_puestos.yml").read_text())
        nodo_lab = next(n for n in lab["nodes"] if n["role"] == "rte1")
        # Sin SNMP ni servicios: este caso mira el filtro, y la observabilidad del sitio no
        # está en el entorno de la prueba (ADR 0019), ni el aparato tiene servicios que
        # encender en una lectura vacía.
        for area in ("snmp", "services"):
            nodo_lab["configure"].pop(area, None)
        nodo_lab["configure"]["firewall"] = {
            "forward": [{"action": "drop", "log": True, "name": "sala-no-oficina",
                         "comment": "la sala no sale"}]}
        plan = identity.plan(mundo(), identity.normalizar(lab), entorno())
        nodo = next(n for n in plan["nodes"] if n["role"] == "rte1")
        cuerpos = [o["body"] for o in
                   converge.ros_ops(nodo, {"identity": {"name": "rte1"}}, "clave")
                   if o["path"] == "/rest/ip/firewall/filter"]
        self.assertEqual([c["log-prefix"] for c in cuerpos if c.get("log") == "yes"],
                         ["sala-no-oficina"])


class LasReservasDeLosNodosFinales(unittest.TestCase):
    def nodo(self):
        return {
            "role": "rte1", "name": "rte1", "type": "router",
            "interfaces": [{"index": 0, "network": "lan1",
                            "bridge": "b_rte1p1_wsp1p1"}],
            "networks": [{"name": "lan1", "address": "10.44.1.0/24"}],
            "configure": {"dhcp_server": [{
                "network": "lan1", "pool": "10.44.1.100-10.44.1.199",
                "gateway": "10.44.1.1",
                "leases": [{"address": "10.44.1.50", "role": "wsp1",
                            "mac": "BC:24:11:00:00:01"}],
            }]},
        }

    def test_una_reserva_que_falta_se_crea_en_el_servidor(self):
        ops = converge.ros_ops(self.nodo(), {"pools": [], "dhcp_servers": [],
                                             "dhcp_networks": [], "dhcp_leases": []}, "clave")
        reservas = [o for o in ops if o["path"] == "/rest/ip/dhcp-server/lease"]
        self.assertEqual(len(reservas), 1)
        self.assertEqual(reservas[0]["method"], "PUT")
        self.assertEqual(reservas[0]["body"]["address"], "10.44.1.50")
        self.assertEqual(reservas[0]["body"]["mac-address"], "BC:24:11:00:00:01")
        self.assertEqual(reservas[0]["body"]["server"], "netlabs-lan1")
        self.assertIn("reserva 10.44.1.50", reservas[0]["effect"])

    def test_una_reserva_que_ya_esta_no_se_reescribe(self):
        current = {
            "identity": {"name": "rte1"},
            "pools": [{"name": "netlabs-lan1", "ranges": "10.44.1.100-10.44.1.199"}],
            "dhcp_servers": [{"name": "netlabs-lan1", "interface": "ether1",
                              "address-pool": "netlabs-lan1", ".id": "*1"}],
            "dhcp_networks": [{"address": "10.44.1.0/24", "gateway": "10.44.1.1", ".id": "*2"}],
            "dhcp_leases": [{"address": "10.44.1.50", "mac-address": "BC:24:11:00:00:01",
                             "server": "netlabs-lan1", "comment": "netlabs-reserva-wsp1",
                             ".id": "*3"}],
        }
        self.assertEqual(converge.ros_ops(self.nodo(), current, "clave"), [])

    def test_una_reserva_que_sobra_se_retira(self):
        current = {
            "pools": [], "dhcp_servers": [], "dhcp_networks": [],
            "dhcp_leases": [{"address": "10.44.1.99", "comment": "netlabs-reserva-wsp9",
                             ".id": "*4"}],
        }
        nodo = self.nodo()
        nodo["configure"]["dhcp_server"][0].pop("leases")
        ops = converge.ros_ops(nodo, current, "clave")
        borradas = [o for o in ops if o["path"] == "/rest/ip/dhcp-server/lease/*4"]
        self.assertEqual(len(borradas), 1)
        self.assertEqual(borradas[0]["method"], "DELETE")


class LaPuertaQueAnunciaElServidor(unittest.TestCase):
    def test_la_puerta_es_la_del_router_aunque_el_servidor_no_la_repita(self):
        # El router vive en .254 y su servidor DHCP no repite la puerta. Anunciar
        # .1 por defecto entregaría como salida una dirección que no enruta: el
        # cliente no puede salir por la dirección de otro. La puerta se deriva de
        # la dirección que el router declara en esa red.
        nodo = {
            "role": "rte1", "name": "rte1", "type": "router",
            "interfaces": [{"index": 0, "network": "lan1", "bridge": "b_rte1p1_wsp1p1"}],
            "networks": [{"name": "lan1", "address": "10.44.1.0/24"}],
            "configure": {
                "addresses": [{"network": "lan1", "address": "10.44.1.254/24"}],
                "dhcp_server": [{"network": "lan1",
                                 "pool": "10.44.1.100-10.44.1.199"}],
            },
        }
        ops = converge.ros_ops(nodo, {"pools": [], "dhcp_servers": [],
                                      "dhcp_networks": [], "dhcp_leases": []}, "clave")
        red = next(o for o in ops if o["path"] == "/rest/ip/dhcp-server/network")
        self.assertEqual(red["body"]["gateway"], "10.44.1.254")


class ElInteriorLinux(unittest.TestCase):
    """Un nodo de control declara su interior: repos, paquetes, ficheros, servicios."""

    def nodo(self, **configure):
        return {"role": "netxms", "name": "netxms", "type": "control", "configure": configure}

    def test_un_fichero_que_coincide_no_se_escribe(self):
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "a=1\n"}])
        huella = converge._sha256("a=1\n")
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "files": {"/etc/x.conf": huella}})
        self.assertEqual(ops, [])

    def test_un_fichero_que_falta_se_escribe(self):
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "a=1\n"}])
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "files": {"/etc/x.conf": "-"}})
        self.assertEqual(len(ops), 1)
        self.assertIn("/etc/x.conf", ops[0]["effect"])
        # El contenido viaja en base64: un `$` o un apóstrofo no rompen el comando.
        self.assertIn("base64 -d", ops[0]["cmd"][2])

    def test_un_fichero_con_credencial_viaja_por_la_entrada(self):
        # Una clave no se escribe en el laboratorio: el fichero deja la marca y el motor la
        # sustituye al escribir. La orden no la lleva —acabaría en `ps` y en el informe—,
        # así que el contenido va por la entrada estándar, en base64.
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "Token = %NETLABS_SECRETO%\n",
                                 "content_secret": "ia"}])
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "files": {"/etc/x.conf": "-"}},
                                 {"ia": "sk-secreto"})
        self.assertEqual(len(ops), 1)
        self.assertNotIn("sk-secreto", json.dumps(ops[0]["cmd"]))
        self.assertIn("base64 -d", ops[0]["cmd"][2])
        self.assertEqual(base64.b64decode(ops[0]["contenido"]).decode("utf-8"),
                         "Token = sk-secreto\n")

    def test_un_fichero_con_credencial_ya_escrito_no_se_toca(self):
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "Token = %NETLABS_SECRETO%\n",
                                 "content_secret": "ia"}])
        huella = converge._sha256("Token = sk-secreto\n")
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "files": {"/etc/x.conf": huella}},
                                 {"ia": "sk-secreto"})
        self.assertEqual(ops, [])

    def test_una_credencial_declarada_que_no_esta_se_dice(self):
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "Token = %NETLABS_SECRETO%\n",
                                 "content_secret": "ia"}])
        with self.assertRaises(LabError):
            converge.linux_ops(nodo, {"hostname": "netxms", "files": {"/etc/x.conf": "-"}}, {})

    def test_un_paquete_se_instala_y_se_comprueba_el_efecto(self):
        # No basta con que `apt-get` salga 0: si el killer por memoria del invitado se llevó
        # un **hijo** suyo (`dpkg`, un script de maintainer), el paquete queda a medias y el
        # código de salida no lo dice (medido: un hijo muerto por señal y el padre saliendo 0
        # dan `rc=0`). La orden comprueba el **efecto** —el mismo `install ok installed` que
        # mira el sondeo— y un paquete que no llegó a estar falla la tarea.
        nodo = self.nodo(packages=["netxms-agent"])
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "packages": {}})
        self.assertEqual(len(ops), 1)
        self.assertIn("apt-get install", ops[0]["cmd"][2])
        self.assertIn("dpkg-query", ops[0]["cmd"][2])
        self.assertIn("install ok installed", ops[0]["cmd"][2])
        self.assertIn("exit 1", ops[0]["cmd"][2])
        # Y no debilita el fallo de `apt-get`: su código de salida sigue saliendo.
        self.assertIn("exit $?", ops[0]["cmd"][2])
        self.assertEqual(ops[0]["effect"], "paquetes: netxms-agent")

    def test_un_paquete_ya_instalado_no_se_toca(self):
        nodo = self.nodo(packages=["netxms-agent"])
        self.assertEqual(
            converge.linux_ops(nodo, {"hostname": "netxms",
                                      "packages": {"netxms-agent": "7.0.5-1+trixie"}}), [])

    def test_un_paquete_con_version_fijada_se_comprueba_por_su_nombre(self):
        # El laboratorio puede fijar la versión (`curl=8.14.1-2`): es lo que entiende
        # `apt-get`, pero `dpkg-query` sólo conoce **nombres**, y preguntarle por la
        # petición entera diría siempre que no está. La comprobación del efecto separa el
        # nombre de la versión, y la clave sigue siendo la petición, que es lo que cambia
        # al cambiar la versión fijada.
        nodo = self.nodo(packages=["curl=8.14.1-2"])
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "packages": {}})
        self.assertEqual(len(ops), 1)
        self.assertIn("apt-get install", ops[0]["cmd"][2])
        self.assertIn("curl=8.14.1-2", ops[0]["cmd"][2])
        # No se le pregunta a `dpkg` por la petición literal, sino por su nombre.
        self.assertIn("${p%%=*}", ops[0]["cmd"][2])
        self.assertNotIn('"$p"', ops[0]["cmd"][2])
        self.assertEqual(ops[0]["effect"], "paquetes: curl=8.14.1-2")

    def test_un_paquete_con_version_fijada_instalado_no_se_toca(self):
        # Si el paquete ya está **con la versión pedida**, el segundo `apply` no reinstala:
        # la clave es la petición entera y el sondeo la lee igual.
        nodo = self.nodo(packages=["curl=8.14.1-2"])
        self.assertEqual(
            converge.linux_ops(nodo, {"hostname": "netxms",
                                      "packages": {"curl=8.14.1-2": "8.14.1-2"}}), [])

    def test_un_paquete_con_otra_version_instalada_se_reinstala(self):
        # El sondeo guarda la versión **instalada**: si no coincide con la que fija la
        # declaración, la petición no está satisfecha y se reinstala. Mirar sólo la
        # presencia daba el `apply` por bueno dejando una versión distinta de la declarada.
        nodo = self.nodo(packages=["curl=8.14.1-2"])
        ops = converge.linux_ops(nodo, {"hostname": "netxms",
                                        "packages": {"curl=8.14.1-2": "8.0.0-1"}})
        self.assertEqual(len(ops), 1)
        self.assertIn("apt-get install", ops[0]["cmd"][2])
        self.assertIn("curl=8.14.1-2", ops[0]["cmd"][2])

    def test_el_sondeo_pregunta_por_el_nombre_del_paquete_declarado(self):
        # El sondeo guarda la petición entera como clave —para que un cambio de versión
        # fijada cuente como diferencia— pero pregunta a `dpkg` por el nombre.
        nodo = self.nodo(packages=["curl=8.14.1-2"])
        sondeo = converge.linux_probe(nodo)
        self.assertIn("for p in curl=8.14.1-2; do", sondeo)
        self.assertIn('dpkg-query -W -f=\'${Status}\' "${p%%=*}"', sondeo)
        # Y guarda la versión **instalada** como valor, no un simple sí/no: la declaración
        # sólo está satisfecha si coincide con la que hay dentro. El campo va tras un
        # tabulador, que la petición no lleva ni siquiera con época (`curl=1:8.14.1-2`).
        self.assertIn("printf 'PKG:%s\\t%s\\n' \"$p\"", sondeo)
        self.assertIn("dpkg-query -W -f='${Version}'", sondeo)

    def test_el_sondeo_pregunta_por_los_ficheros_declarados(self):
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "a=1\n"}])
        self.assertIn("/etc/x.conf", converge.linux_probe(nodo))

    def test_el_estado_lee_la_huella_de_cada_fichero(self):
        texto = "FILE:/etc/x.conf:abc123\nFILE:/etc/y.conf:-\n"
        estado = converge.linux_state(texto)
        self.assertEqual(estado["files"]["/etc/x.conf"], "abc123")
        self.assertEqual(estado["files"]["/etc/y.conf"], "-")

    def test_una_carpeta_con_el_modo_y_dueno_declarados_no_se_toca(self):
        # Lo que el laboratorio declara —dueño y permisos— ya está: el segundo apply
        # no llama a `chmod` ni a `chown`.
        nodo = self.nodo(directories=[{"path": "/srv/shared", "owner": "nobody",
                                       "group": "nogroup", "mode": "0775"}])
        actual = {"hostname": "netxms", "dirs": {
            "/srv/shared": {"mode": "775", "owner": "nobody", "group": "nogroup"}}}
        self.assertEqual(converge.linux_ops(nodo, actual), [])

    def test_una_carpeta_que_ya_existe_con_otros_permisos_se_corrige(self):
        # `install -d` no cambia el modo de una carpeta que ya está: el caso que dejaba
        # a los invitados de Samba sin poder escribir era una carpeta vieja con
        # `root:root 0755`. Se corrige igual, sin depender de `creates` ni de la umask.
        nodo = self.nodo(directories=[{"path": "/srv/shared", "owner": "nobody",
                                       "group": "nogroup", "mode": "0775"}])
        actual = {"hostname": "netxms", "dirs": {
            "/srv/shared": {"mode": "755", "owner": "root", "group": "root"}}}
        ops = converge.linux_ops(nodo, actual)
        self.assertEqual(len(ops), 1)
        self.assertIn("chmod 0775 /srv/shared", ops[0]["cmd"][2])
        self.assertIn("chown nobody:nogroup /srv/shared", ops[0]["cmd"][2])
        self.assertEqual(ops[0]["effect"], "directorio /srv/shared")

    def test_una_carpeta_que_no_existe_se_crea_con_su_modo(self):
        nodo = self.nodo(directories=[{"path": "/srv/shared", "mode": "0775"}])
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "dirs": {}})
        self.assertEqual(len(ops), 1)
        self.assertIn("install -d /srv/shared", ops[0]["cmd"][2])

    def test_la_carpeta_va_antes_que_el_fichero_que_contiene(self):
        # Un fichero declarado dentro crea su carpeta con los permisos de fábrica; si
        # la carpeta se declaró con otros, el orden decide quién manda. Primero el
        # sitio, después lo que va en él.
        nodo = self.nodo(
            directories=[{"path": "/srv/shared", "mode": "0775"}],
            files=[{"path": "/srv/shared/README.txt", "content": "hola\n"}],
        )
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "dirs": {}, "files": {}})
        self.assertEqual([o["effect"].split()[0] for o in ops], ["directorio", "fichero"])

    def test_el_sondeo_pregunta_por_las_carpetas_declaradas(self):
        nodo = self.nodo(directories=[{"path": "/srv/shared", "mode": "0775"}])
        self.assertIn("for d in /srv/shared; do", converge.linux_probe(nodo))

    def test_el_estado_lee_modo_y_dueno_de_cada_carpeta(self):
        texto = "DIR:/srv/shared:775:nobody:nogroup\nDIR:/srv/otra:-\n"
        estado = converge.linux_state(texto)
        self.assertEqual(estado["dirs"]["/srv/shared"],
                         {"mode": "775", "owner": "nobody", "group": "nogroup"})
        # Una carpeta que no existe no entra en el estado: se crea, no se compara.
        self.assertNotIn("/srv/otra", estado["dirs"])

    def test_la_puerta_de_root_no_lleva_la_contrasena_en_el_comando(self):
        argv = converge.linux_access_cmd("ssh-ed25519 AAAA prueba", "s3cr3t")
        self.assertEqual(argv[:2], ["sh", "-c"])
        self.assertNotIn("s3cr3t", argv[2])
        self.assertIn('CAMBIO:$cambio', argv[2])
        self.assertIn("PermitRootLogin yes", argv[2])
        self.assertIn("ssh-ed25519 AAAA prueba", argv[2])

    def test_la_puerta_se_niega_sin_contrasena(self):
        with self.assertRaises(converge.LabError):
            converge.linux_access_cmd("ssh-ed25519 AAAA prueba", "")

    def test_el_sondeo_pregunta_solo_por_las_fuentes_declaradas(self):
        # Mirar `/etc/apt/sources.list.d/*.list` leería del huésped fuentes que no son
        # del motor: una con credenciales en la URL viaja en base64, que no la esconde.
        nodo = self.nodo(repositories=[{"name": "netxms", "url": "https://x/y",
                                        "suite": "stable", "components": "main"}])
        sondeo = converge.linux_probe(nodo)
        # Sólo las declaradas: la lista del bucle sale de la declaración.
        self.assertIn("for r in netxms", sondeo)
        self.assertIn("/etc/apt/sources.list.d/$r.list", sondeo)
        self.assertIn("REPO:$r", sondeo)
        self.assertNotIn("sources.list.d/*.list", sondeo)

    def test_una_ruta_con_espacios_va_entrecomillada_en_el_sondeo(self):
        # Sin comillas, el shell parte la ruta en dos palabras, el sondeo no la encuentra
        # y el estado no tiene su clave: cada apply volvería a escribir el fichero.
        nodo = self.nodo(files=[{"path": "/etc/x y/z.conf", "content": "a=1\n"}])
        self.assertIn("'/etc/x y/z.conf'", converge.linux_probe(nodo))

    def test_una_fuente_escrita_sin_indice_actualizado_se_reintenta(self):
        # El `.list` bien escrito no basta: sin el `apt-get update` terminado, un paquete
        # que sólo está en esa fuente no existe para apt. La marca de índice completado es
        # lo que distingue las dos cosas, y sin ella el reintento no ocurriría nunca.
        nodo = self.nodo(repositories=[{"name": "netxms", "url": "https://x/y",
                                        "suite": "stable", "components": "main"}])
        linea = converge._repo_line(nodo["configure"]["repositories"][0])
        actual = {"hostname": "netxms", "repositories": {"netxms": linea + "\n"},
                  "repos_ok": {}}
        ops = converge.linux_ops(nodo, actual)
        self.assertEqual(len(ops), 1)
        self.assertIn("apt-get update", ops[0]["cmd"][2])
        self.assertIn(converge._marca_repo("netxms"), ops[0]["cmd"][2])

    def test_el_indice_que_se_refresca_es_el_del_repositorio_nuevo(self):
        """Un `apt-get update` completo por equipo duplicaba el trabajo más caro.

        Medido desplegando dieciséis invitados: cuatro fuentes y decenas de megabytes de
        metadatos, refrescados enteros cada vez. El índice que hace falta es el del
        repositorio que se acaba de escribir; el completo sólo cuando no hay ninguno.
        """
        nodo = self.nodo(repositories=[{"name": "netxms", "url": "https://x/y",
                                        "suite": "stable", "components": "main"}])
        actual = {"hostname": "netxms", "repositories": {}, "repos_ok": {}}
        guion = converge.linux_ops(nodo, actual)[0]["cmd"][2]
        self.assertIn("Dir::Etc::sourcelist=/etc/apt/sources.list.d/netxms.list", guion)
        self.assertIn("Dir::Etc::sourceparts=-", guion)
        # El completo queda detrás de la condición de no tener índices, no suelto.
        lineas = [l.strip() for l in guion.splitlines()]
        # Sin ningún índice —o con sólo los comprimidos, que el glob `*_Packages` no
        # ve—, el bootstrap refresca antes de instalar.
        self.assertIn("ls /var/lib/apt/lists/*_Packages >/dev/null 2>&1 || apt-get update -qq",
                      lineas)
        # Con índices, el refresco es el del repositorio recién escrito...
        self.assertIn("apt-get update -qq -o Dir::Etc::sourcelist=/etc/apt/sources.list.d/"
                      "netxms.list -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0",
                      lineas)
        # ...y el completo, sólo en la rama `else` de esa misma condición: la prueba mira
        # la condición entera de cada rama, no el final de la línea —un `false ||` la
        # habría pasado igual—.
        self.assertIn("if ls /var/lib/apt/lists/*_Packages >/dev/null 2>&1; then", lineas)
        donde = lineas.index("else")
        self.assertEqual(lineas[donde + 1], "apt-get update -qq")
        self.assertEqual(lineas[donde + 2], "fi")
        # Y el `install` del bootstrap tiene su reintento con los índices refrescados: un
        # índice viejo no es un índice.
        arranque = lineas.index("if ! apt-get install -y -qq --no-install-recommends "
                                "curl ca-certificates gnupg; then")
        self.assertEqual(lineas[arranque + 1], "apt-get update -qq")
        self.assertEqual(lineas[arranque + 2],
                         "apt-get install -y -qq --no-install-recommends "
                         "curl ca-certificates gnupg")

    def test_los_paquetes_se_reintentan_con_los_indices_refrescados(self):
        """Un índice caducado no puede dejar `apply` fallando en cada pasada.

        Demuestra que la instalación de los paquetes declarados tiene una segunda
        oportunidad después de refrescar los índices —la dependencia de Debian que pide
        una versión que el espejo retiró— y que el fallo del segundo intento se propaga
        en vez de darse por bueno.
        """
        nodo = self.nodo(packages=["curl"])
        # El guion viaja entrecomillado para `sh -c`: se deshace la comilla para leerlo.
        guion = shlex.split(converge.linux_ops(nodo, {})[0]["cmd"][2])[0]
        lineas = [l.strip() for l in guion.splitlines()]
        primera = "apt-get install -y -qq --no-install-recommends curl"
        self.assertEqual(lineas[0], "export DEBIAN_FRONTEND=noninteractive")
        self.assertEqual(lineas[1], f"if ! {primera}; then")
        self.assertEqual(lineas[2], "apt-get update -qq")
        self.assertEqual(lineas[3], f"{primera} || exit $?")
        self.assertEqual(lineas[4], "fi")

    def test_una_fuente_escrita_y_con_el_indice_al_dia_no_se_toca(self):
        nodo = self.nodo(repositories=[{"name": "netxms", "url": "https://x/y",
                                        "suite": "stable", "components": "main"}])
        linea = converge._repo_line(nodo["configure"]["repositories"][0])
        actual = {"hostname": "netxms", "repositories": {"netxms": linea + "\n"},
                  "repos_ok": {"netxms": converge._sha256(linea)}}
        self.assertEqual(converge.linux_ops(nodo, actual), [])

    def test_el_estado_lee_la_marca_de_indice_del_repositorio(self):
        estado = converge.linux_state("REPO:netxms:-\nREPO_OK:netxms:abc\n")
        self.assertEqual(estado["repos_ok"]["netxms"], "abc")

    def test_una_recarga_pendiente_se_reintenta_aunque_el_fichero_coincida(self):
        # Haber escrito el fichero no es que el servicio lo haya releído: si la conexión
        # se cortó antes de `try-restart`, el fichero ya coincide en la pasada siguiente y
        # la unidad se quedaría con la configuración vieja para siempre.
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "a=1\n",
                                 "restart": "x.service"}])
        huella = converge._sha256("a=1\n")
        actual = {"hostname": "netxms", "files": {"/etc/x.conf": huella}, "reloads": {}}
        ops = converge.linux_ops(nodo, actual)
        self.assertEqual(len(ops), 1)
        self.assertIn("try-restart x.service", ops[0]["cmd"][2])
        self.assertIn(converge._marca_recarga("/etc/x.conf"), ops[0]["cmd"][2])
        # Y no se desprende: la tarea espera al reinicio y dice si la unidad no existe.
        self.assertNotIn("systemd-run", ops[0]["cmd"][2])

    def test_una_recarga_desprendida_la_ejecuta_systemd_y_no_el_cliente(self):
        # El túnel que lleva hasta el invitado **es** el servicio que se reinicia: un
        # cliente que lo reinicia desde dentro muere antes de escribir la marca, y la
        # tarea vería la conexión caída aunque el túnel vuelva. Desprendida, la recarga
        # la ejecuta systemd —sin cliente que se corte— y la marca la escribe quien la
        # cumple.
        nodo = self.nodo(files=[{"path": "/etc/tunnel.sh", "content": "a=1\n",
                                 "restart": "netlabs-tunnel", "desprende": True}])
        huella = converge._sha256("a=1\n")
        actual = {"hostname": "netxms", "files": {"/etc/tunnel.sh": huella}, "reloads": {}}
        ops = converge.linux_ops(nodo, actual)
        self.assertEqual(len(ops), 1)
        self.assertIn("systemd-run", ops[0]["cmd"][2])
        self.assertIn("try-restart netlabs-tunnel", ops[0]["cmd"][2])
        self.assertIn(converge._marca_recarga("/etc/tunnel.sh"), ops[0]["cmd"][2])

    def test_una_marca_anterior_no_confirma_la_recarga_pendiente(self):
        """La marca de una pasada anterior no da por hecho un reinicio que aún no ocurrió.

        Demuestra que, cuando el fichero se tocó a mano y el servicio conservaba la marca
        con la huella de lo declarado, la recarga pendiente borra esa marca antes de
        encolarla —y desde el cliente, no desde la unidad desprendida— para que la espera
        no la acepte como recibo del reinicio que está por venir.
        """
        nodo = self.nodo(files=[{"path": "/etc/tunnel.sh", "content": "a=1\n",
                                 "restart": "netlabs-tunnel", "desprende": True}])
        huella = converge._sha256("a=1\n")
        # El fichero no coincide —alguien lo cambió a mano— pero la marca sí: es justo la
        # situación en la que la espera pasaría sin que el reinicio nuevo haya ocurrido.
        actual = {"hostname": "netxms",
                  "files": {"/etc/tunnel.sh": converge._sha256("a=2\n")},
                  "reloads": {"/etc/tunnel.sh": huella}}
        recargas = [op for op in converge.linux_ops(nodo, actual)
                    if "releer" in op["effect"]]
        self.assertEqual(len(recargas), 1)
        guion = recargas[0]["cmd"][2]
        self.assertIn(f"rm -f {converge._marca_recarga('/etc/tunnel.sh')}", guion)
        # El borrado va antes de encolar la recarga: dentro de la unidad, el sondeo podría
        # leer la marca vieja en el hueco entre `systemd-run` y el arranque de la unidad.
        self.assertLess(guion.index("rm -f"), guion.index("systemd-run"))

    def test_una_recarga_desprendida_deja_su_marca_para_esperarla(self):
        """Una recarga desprendida se confirma reentrando: deja su marca y su huella.

        Demuestra que la recarga que el cliente no puede ver —la que systemd ejecuta
        después de que él vuelva— queda descrita por la marca que hay que esperar y la
        huella que debe llevar, para que quien la pidió vuelva a entrar a comprobarla.
        Sin esa señal, un `try-restart` que falló deja el servicio con la configuración
        vieja y el apply anuncia un sitio listo que no lo está.
        """
        nodo = self.nodo(files=[{"path": "/etc/tunnel.sh", "content": "a=1\n",
                                 "restart": "netlabs-tunnel", "desprende": True}])
        recargas = converge.recargas_desprendidas(nodo)
        self.assertEqual(len(recargas), 1)
        self.assertEqual(recargas[0]["ruta"], "/etc/tunnel.sh")
        self.assertEqual(recargas[0]["marca"], converge._marca_recarga("/etc/tunnel.sh"))
        self.assertEqual(recargas[0]["huella"], converge._sha256("a=1\n"))

    def test_una_recarga_no_desprendida_no_deja_marca_que_esperar(self):
        # La tarea espera al reinicio en línea y dice si la unidad no existe: no hay marca
        # que sondear después, así que no se reentra a esperarla.
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "a=1\n",
                                 "restart": "x.service"}])
        self.assertEqual(converge.recargas_desprendidas(nodo), [])

    def test_el_sondeo_de_la_recarga_desprendida_espera_la_marca_con_tope(self):
        # Con tope —intentos y espera— y con un `exit` que dice si la marca apareció: un
        # tope agotado es un fallo, no un verde.
        cmd = converge.espera_recarga_cmd(
            {"marca": "/var/lib/netlabs/reload/abc.ok", "huella": "deadbeef"},
            intentos=4, espera=1)
        self.assertEqual(cmd[:2], ["sh", "-c"])
        self.assertIn("seq 1 4", cmd[2])
        self.assertIn("/var/lib/netlabs/reload/abc.ok", cmd[2])
        self.assertIn("deadbeef", cmd[2])
        self.assertIn("sleep 1", cmd[2])
        self.assertTrue(cmd[2].rstrip("'\n").endswith("exit 1"))

    def test_una_recarga_ya_hecha_no_escribe(self):
        nodo = self.nodo(files=[{"path": "/etc/x.conf", "content": "a=1\n",
                                 "restart": "x.service"}])
        huella = converge._sha256("a=1\n")
        actual = {"hostname": "netxms", "files": {"/etc/x.conf": huella},
                  "reloads": {"/etc/x.conf": huella}}
        self.assertEqual(converge.linux_ops(nodo, actual), [])

    def test_los_ficheros_van_antes_que_los_servicios(self):
        nodo = self.nodo(
            files=[{"path": "/etc/x.conf", "content": "a=1\n"}],
            services={"x": True},
        )
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "files": {}, "services": {"x": "inactive"}})
        self.assertEqual(len(ops), 2)
        self.assertIn("fichero", ops[0]["effect"])
        self.assertIn("servicio", ops[1]["effect"])

    def test_un_comando_sin_marca_se_ejecuta_y_con_marca_no(self):
        nodo = self.nodo(commands=[{"run": "x init", "creates": "/var/lib/x/stamp"}])
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "commands": {}})
        self.assertEqual(len(ops), 1)
        self.assertIn("comando", ops[0]["effect"])
        self.assertEqual(converge.linux_ops(nodo, {"hostname": "netxms", "commands": {"/var/lib/x/stamp": True}}), [])

    def test_el_fichero_va_antes_que_el_comando(self):
        # Un comando de inicialización lee su configuración: si el fichero aún no
        # está escrito, arranca con la vieja o falla. El orden no es cosmético.
        nodo = self.nodo(
            files=[{"path": "/etc/x.conf", "content": "a=1\n"}],
            commands=[{"run": "x init", "creates": "/var/lib/x/stamp"}],
        )
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "files": {}, "commands": {}})
        self.assertEqual([o["effect"].split()[0] for o in ops], ["fichero", "comando:"])

    def test_el_comando_va_antes_que_el_servicio(self):
        nodo = self.nodo(
            commands=[{"run": "x init", "creates": "/var/lib/x/stamp"}],
            services={"x": True},
        )
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "commands": {}, "services": {"x": "inactive"}})
        self.assertEqual([o["effect"].split()[0] for o in ops], ["comando:", "servicio"])

    def test_una_credencial_se_converge_por_la_huella_de_la_clave_y_del_comando(self):
        # La clave nunca viaja en el comando: se lee de secrets.yml por su
        # nombre y lo que se compara con la marca es su sha256 junto al de la
        # línea de órdenes, que es lo otro que el comando declara.
        comando = {"run": "cambiar admin", "stamp": "/var/lib/x/clave", "secret": "netxms"}
        nodo = self.nodo(commands=[comando])
        credenciales = {"netxms": {"usuario": "admin", "clave": "s3cr3t"}}
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "stamps": {}}, credenciales)
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["secret"], "netxms")
        self.assertIn("credencial netxms", ops[0]["effect"])
        # La marca cubre las dos partes: la clave y la línea, separadas por NUL.
        self.assertNotIn("s3cr3t", ops[0]["cmd"][2])
        huella = __import__("hashlib").sha256(b"cambiar admin\x00s3cr3t").hexdigest()
        self.assertIn(huella, ops[0]["cmd"][2])

    def test_la_credencial_ya_aplicada_no_escribe(self):
        comando = {"run": "cambiar admin", "stamp": "/var/lib/x/clave", "secret": "netxms"}
        nodo = self.nodo(commands=[comando])
        huella = __import__("hashlib").sha256(b"cambiar admin\x00s3cr3t").hexdigest()
        credenciales = {"netxms": {"usuario": "admin", "clave": "s3cr3t"}}
        self.assertEqual(
            converge.linux_ops(nodo, {"hostname": "netxms", "stamps": {"/var/lib/x/clave": huella}}, credenciales),
            [],
        )

    def test_cambiar_el_argumento_del_comando_lo_vuelve_a_ejecutar(self):
        """Mismo token y otra línea de órdenes: el apply no puede saltarse el comando.

        La huella cubría sólo la clave, así que cambiar el destinatario —un argumento
        de la línea— dejaba la marca buena: el comando no se ejecutaba y el mundo se
        quedaba avisando al destinatario anterior.
        """
        credenciales = {"netxms_telegram": "token"}
        antes = {"run": "avisa 111", "stamp": "/var/lib/x/avisa", "secret": "netxms_telegram"}
        despues = {"run": "avisa 222", "stamp": "/var/lib/x/avisa", "secret": "netxms_telegram"}
        ops = converge.linux_ops(self.nodo(commands=[antes]),
                                 {"hostname": "netxms", "stamps": {}}, credenciales)
        marca = re.search(r"([0-9a-f]{64})", ops[0]["cmd"][2])
        if marca is None:
            self.fail("la orden no escribe la marca de la credencial")
        marca = marca.group(1)
        # Con la marca que dejó el comando anterior no queda nada por hacer.
        self.assertEqual(
            converge.linux_ops(self.nodo(commands=[antes]),
                               {"hostname": "netxms", "stamps": {"/var/lib/x/avisa": marca}},
                               credenciales),
            [])
        # Y con el destinatario cambiado, la misma marca ya no vale.
        self.assertEqual(
            len(converge.linux_ops(self.nodo(commands=[despues]),
                                   {"hostname": "netxms", "stamps": {"/var/lib/x/avisa": marca}},
                                   credenciales)),
            1)

    def test_una_credencial_que_no_esta_en_secrets_es_un_fallo(self):
        nodo = self.nodo(commands=[{
            "run": "cambiar admin", "stamp": "/var/lib/x/clave", "secret": "netxms",
        }])
        with self.assertRaises(converge.LabError):
            converge.linux_ops(nodo, {"hostname": "netxms", "stamps": {}}, {})

    def test_un_servicio_que_arranca_se_reinicia_no_solo_se_arranca(self):
        nodo = self.nodo(services={"x": True})
        ops = converge.linux_ops(nodo, {"hostname": "netxms", "services": {"x": "activating"}})
        self.assertEqual(len(ops), 1)
        # `restart` relee la configuración; `start` no, y el servicio se queda
        # en bucle de reinicio con la configuración vieja.
        self.assertIn("systemctl restart x", ops[0]["cmd"][2])

    def test_el_contenido_igual_con_los_permisos_cambiados_se_corrige(self):
        # El contenido y el modo son cosas distintas: un fichero con el texto bueno
        # pero sin el bit de ejecución estaba "bien" y nunca se corregía.
        nodo = self.nodo(files=[{"path": "/usr/local/bin/x", "content": "#!/bin/sh\n", "mode": "0755"}])
        huella = converge._sha256("#!/bin/sh\n")
        ops = converge.linux_ops(nodo, {"hostname": "netxms",
                                        "files": {"/usr/local/bin/x": huella},
                                        "modes": {"/usr/local/bin/x": "644"}})
        self.assertEqual(len(ops), 1)
        self.assertIn("chmod 0755", ops[0]["cmd"][2])

    def test_el_mismo_contenido_y_los_mismos_permisos_no_escriben(self):
        nodo = self.nodo(files=[{"path": "/usr/local/bin/x", "content": "#!/bin/sh\n", "mode": "0755"}])
        huella = converge._sha256("#!/bin/sh\n")
        self.assertEqual(
            converge.linux_ops(nodo, {"hostname": "netxms",
                                      "files": {"/usr/local/bin/x": huella},
                                      "modes": {"/usr/local/bin/x": "755"}}),
            [],
        )

    def test_el_estado_lee_los_permisos_de_cada_fichero(self):
        estado = converge.linux_state("MODE:/usr/local/bin/x:755\n")
        self.assertEqual(estado["modes"]["/usr/local/bin/x"], "755")

    def test_el_estado_lee_si_el_servicio_arranca_al_iniciar(self):
        estado = converge.linux_state("SVC:x:active\nSVC_ENABLED:x:enabled\n")
        self.assertEqual(estado["services"]["x"], "active")
        self.assertEqual(estado["enabled"]["x"], "enabled")

    def test_un_servicio_activo_pero_deshabilitado_se_habilita(self):
        # Activo y arranca-al-iniciar son dos cosas: sin mirar la segunda, un
        # servicio activo pero deshabilitado nunca recibía `enable`.
        nodo = self.nodo(services={"x": True})
        ops = converge.linux_ops(nodo, {"hostname": "netxms",
                                        "services": {"x": "active"},
                                        "enabled": {"x": "disabled"}})
        self.assertEqual(len(ops), 1)
        self.assertIn("systemctl enable x", ops[0]["cmd"][2])

    def test_un_servicio_que_ya_arranca_y_esta_habilitado_no_se_toca(self):
        nodo = self.nodo(services={"x": True})
        self.assertEqual(
            converge.linux_ops(nodo, {"hostname": "netxms",
                                      "services": {"x": "active"},
                                      "enabled": {"x": "enabled"}}),
            [],
        )


class LaClaveDelRepositorioNoLaEligeElEspejo(unittest.TestCase):
    """La clave de un repositorio se comprueba por su huella antes de dejarla puesta.

    El repositorio del agente se sirve por un espejo del sitio —el original está detrás
    de un bloqueo— y quien sirve el fichero elegiría qué firma acepta APT si la clave se
    diera por buena al llegar: bastaría con entregar su propia clave y sus paquetes
    firmados con ella. El motor la descarga al lado, compara su huella OpenPGP con la
    declarada y sólo entonces la pone donde APT la lee.
    """

    HUELLA = "C72F55498B31A527181D91D9179C0A80CDFADDB1"

    def repo(self, **cambios):
        base = {"name": "netxms", "url": "https://espejo/7.x/debian", "suite": "trixie",
                "components": "main", "key": "https://espejo/netxms-keyring.gpg",
                "huella": self.HUELLA}
        base.update(cambios)
        return base

    def test_la_huella_declarada_se_comprueba_en_el_invitado(self):
        guion = converge._repo_script(self.repo())
        # La huella se lee de la clave que se acaba de bajar, con gpg, no del nombre del
        # fichero ni de la URL: es lo único que dice qué clave es.
        self.assertIn("--show-keys", guion)
        self.assertIn(self.HUELLA, guion)
        self.assertIn("exit 1", guion)

    def test_la_clave_se_mueve_a_su_sitio_solo_si_pasa(self):
        guion = converge._repo_script(self.repo())
        # Se baja a `.nueva` y el `mv` va DESPUÉS de la comparación: una clave que no casa
        # no llega a estar donde APT la lee ni un instante.
        self.assertIn("/etc/apt/keyrings/netxms.gpg.nueva", guion)
        self.assertLess(guion.index("--show-keys"), guion.index("mv -f"))
        # Y el `signed-by` sigue apuntando a la clave buena, no a la que se acaba de bajar.
        self.assertIn("signed-by=/etc/apt/keyrings/netxms.gpg]", guion)

    def test_sin_clave_no_se_pide_gpg_ni_se_habla_de_huellas(self):
        guion = converge._repo_script({"name": "debian", "url": "https://x",
                                       "suite": "trixie", "components": "main"})
        self.assertNotIn("--show-keys", guion)
        self.assertNotIn("command -v gpg", guion)
        self.assertIn("deb https://x trixie main", guion)

    def _huella_que_lee_el_guion(self, repo, salida_de_gpg):
        """Ejercita el `awk` del guion sobre una salida de `gpg --with-colons`.

        El guion corre en el invitado, así que lo que se prueba aquí es su pieza
        aritmética: dada la salida que dejaría `--show-keys`, qué huella acepta.
        """
        guion = converge._repo_script(repo)
        programa = re.search(r"\| awk -F: '(?P<programa>[^']*)'\)", guion)
        self.assertIsNotNone(programa, "el guion ya no lee la huella con awk")
        assert programa is not None
        salida = subprocess.run(["awk", "-F:", programa.group("programa")],
                                input=salida_de_gpg, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(salida.returncode, 0, salida.stderr)
        return salida.stdout.strip()

    def test_una_segunda_clave_primaria_en_el_fichero_no_se_cuela_por_la_primera(self):
        """Un fichero con la clave declarada y otra detrás sería aceptado por APT.

        No basta con mirar la primera huella: `signed-by` apunta al fichero entero, así
        que la segunda clave firmaría paquetes que nadie declaró. El guion cuenta las
        claves primarias y, si no hay exactamente una, no da huella y se para antes del
        `mv`: el fichero no llega a donde APT lo lee.
        """
        dos = ("pub:-:4096:1:AAA:1700000000:::-:\n"
               "fpr:::::::::C72F55498B31A527181D91D9179C0A80CDFADDB1:\n"
               "uid:-::::1700000000::X::NetXMS <x@y>:\n"
               "pub:-:4096:1:BBB:1700000000:::-:\n"
               "fpr:::::::::1111111111111111111111111111111111111111:\n")
        guion = converge._repo_script(self.repo())
        self.assertEqual(self._huella_que_lee_el_guion(self.repo(), dos), "")
        self.assertLess(guion.index("--show-keys"), guion.index("mv -f"))

    def test_una_clave_con_subclaves_sigue_dando_la_de_su_primaria(self):
        """Las subclaves son parte de la misma clave: no cuentan como otra primaria."""
        una = ("pub:-:4096:1:AAA:1700000000:::-:\n"
               "fpr:::::::::C72F55498B31A527181D91D9179C0A80CDFADDB1:\n"
               "uid:-::::1700000000::X::NetXMS <x@y>:\n"
               "sub:-:4096:1:CCC:1700000000::::::\n"
               "fpr:::::::::2222222222222222222222222222222222222222:\n")
        self.assertEqual(self._huella_que_lee_el_guion(self.repo(), una), self.HUELLA)

    def test_la_marca_del_indice_cae_antes_de_poner_la_clave_nueva(self):
        """Si el `update` falla tras rotar la clave, la marca vieja no puede sobrevivir.

        Dejarla puesta hace que una restauración en la declaración —de B a A— coincida
        con la marca y el repositorio no se vuelva a tocar, aunque dentro siga B.
        """
        guion = converge._repo_script(self.repo())
        self.assertLess(guion.index(f"rm -f {converge._marca_repo('netxms')}"),
                        guion.index("mv -f"))

    def nodo(self, repo):
        return {"role": "netxms", "name": "netxms", "type": "control",
                "configure": {"repositories": [repo]}}

    def test_una_clave_que_nadie_comprobo_se_vuelve_a_bajar(self):
        # La marca del índice guarda también la huella de la clave: un invitado que puso
        # el repositorio antes de que el motor comprobara las claves tiene una marca que
        # ya no casa, así que el guion se ejecuta otra vez y comprueba la que hay, en vez
        # de quedarse para siempre con una clave que nadie miró.
        repo = self.repo()
        actual = {"hostname": "netxms",
                  "repositories": {"netxms": converge._repo_line(repo) + "\n"},
                  "repos_ok": {"netxms": converge._sha256(converge._repo_line(repo))}}
        ops = converge.linux_ops(self.nodo(repo), actual)
        self.assertEqual(len(ops), 1)
        self.assertIn("--show-keys", ops[0]["cmd"][2])

    def test_una_clave_ya_comprobada_no_se_vuelve_a_tocar(self):
        repo = self.repo()
        actual = {"hostname": "netxms",
                  "repositories": {"netxms": converge._repo_line(repo) + "\n"},
                  "repos_ok": {"netxms": converge._marca_de_lo_puesto(repo)}}
        self.assertEqual(converge.linux_ops(self.nodo(repo), actual), [])


class LaClaveDelRouter(unittest.TestCase):
    """El laboratorio nombra la credencial; el valor vive en secrets.yml."""

    def nodo(self, password_from="secrets.clave_del_router"):
        nodo = router()
        nodo["configure"] = {"users": [{"name": "admin", "password_from": password_from}]}
        return nodo

    def test_la_clave_sale_del_nombre_que_declara_el_laboratorio(self):
        # El alias declarado es distinto del predeterminado del sitio, y su valor también:
        # si `ros_clave` ignorara `password_from` y tomara siempre `routeros_clave`,
        # devolvería el del sitio y esta prueba pasaría sin comprobar nada.
        self.assertEqual(
            converge.ros_clave(self.nodo(), {"clave_del_router": "del_lab",
                                             "routeros_clave": "del_sitio"}),
            "del_lab",
        )

    def test_sin_usuarios_declarados_se_usa_la_clave_del_sitio(self):
        self.assertEqual(converge.ros_clave(router(), {"routeros_clave": "s3cr3t"}), "s3cr3t")

    def test_un_nombre_que_no_esta_en_secrets_es_un_fallo_con_el_nombre_delante(self):
        with self.assertRaisesRegex(converge.LabError, "clave_del_router"):
            converge.ros_clave(self.nodo(), {"otra_cosa": "x"})

    def test_una_clave_vacia_no_se_toma_por_buena(self):
        with self.assertRaisesRegex(converge.LabError, "clave_del_router"):
            converge.ros_clave(self.nodo(), {"clave_del_router": ""})


class LaObservabilidadDelRouter(unittest.TestCase):
    """El área `snmp` es del laboratorio: si no está, el motor no toca el servicio.

    Con qué se mira **no** lo es: eso lo declara el entorno, y esta clase prueba la rama
    v2c (la que el P0 deja atrás). La rama v3 tiene su propia clase, `LaIdentidadV3`.
    """

    CIDR = "10.30.0.0/16"
    SECRETOS = {"snmp_comunidad": "lab-ro"}
    OBS = {"snmp": {"version": 2, "credencial_from": "secrets.snmp_comunidad"}}
    AREA = {"enabled": True}

    def nodo(self, area=None):
        nodo = router()
        nodo["configure"] = {} if area is None else {"snmp": area}
        return nodo

    def actual(self, enabled="false", comunidades=None):
        return {
            "identity": {"name": "rte1"},
            "snmp": {"enabled": enabled},
            "snmp_community": comunidades if comunidades is not None else [
                {".id": "*0", "name": "public", "addresses": "::/0",
                 "read-access": "true", "write-access": "false",
                 "authentication-protocol": "MD5", "encryption-protocol": "DES",
                 "security": "none"},
            ],
        }

    def test_sin_area_snmp_el_motor_no_toca_el_servicio(self):
        self.assertEqual(
            converge.ros_ops(self.nodo(), self.actual(), "clave", self.SECRETOS, self.CIDR, self.OBS), []
        )

    def test_enciende_snmp_y_sustituye_la_comunidad_abierta(self):
        ops = converge.ros_ops(self.nodo(self.AREA), self.actual(), "clave",
                               self.SECRETOS, self.CIDR, self.OBS)
        caminos = [(o["method"], o["path"]) for o in ops]
        self.assertIn(("POST", "/rest/snmp/set"), caminos)
        self.assertIn(("PUT", "/rest/snmp/community"), caminos)
        self.assertIn(("PATCH", "/rest/snmp/community/*0"), caminos)
        creada = next(o for o in ops if o["path"] == "/rest/snmp/community")
        self.assertEqual(creada["body"]["addresses"], self.CIDR)
        self.assertEqual(creada["body"]["read-access"], "yes")
        self.assertEqual(creada["body"]["write-access"], "no")
        # La comunidad es v2c: en RouterOS lo decide `security`, no los protocolos de v3.
        self.assertEqual(creada["body"]["security"], "none")
        # Y la de fábrica no se apaga: se acota igual que la del laboratorio, para que quien
        # use la de siempre (NetXMS, `snmpwalk`) entre sin que nadie configure nada.
        acotada = next(o for o in ops if o["path"] == "/rest/snmp/community/*0")
        self.assertEqual(acotada["body"], {"addresses": self.CIDR})
        self.assertNotIn("disabled", acotada["body"])

    def test_la_comunidad_de_fabrica_apagada_se_vuelve_a_encender(self):
        """Un `public` apagado por una configuración anterior deja al cliente ciego."""
        actual = self.actual(enabled="true", comunidades=[
            {".id": "*0", "name": "public", "addresses": "::/0", "disabled": "true",
             "read-access": "true", "write-access": "false", "security": "none"},
        ])
        ops = converge.ros_ops(self.nodo(self.AREA), actual, "clave", self.SECRETOS, self.CIDR, self.OBS)
        acotada = next(o for o in ops if o["path"] == "/rest/snmp/community/*0")
        self.assertEqual(acotada["body"]["disabled"], "no")
        self.assertEqual(acotada["body"]["addresses"], self.CIDR)

    def test_una_comunidad_apagada_a_mano_se_respeta(self):
        """Apagar una comunidad propia es una decisión; el motor no la deshace."""
        actual = self.actual(enabled="true", comunidades=[
            {".id": "*0", "name": "public", "addresses": self.CIDR,
             "read-access": "true", "write-access": "false", "security": "none"},
            {".id": "*2", "name": "clientes", "addresses": "::/0", "disabled": "true",
             "read-access": "true", "write-access": "false", "security": "none"},
        ])
        ops = converge.ros_ops(self.nodo(self.AREA), actual, "clave", self.SECRETOS, self.CIDR, self.OBS)
        self.assertEqual([o["path"] for o in ops if o["path"].startswith("/rest/snmp/community/")],
                         [])

    def test_si_ya_esta_no_escribe_nada(self):
        actual = self.actual(enabled="true", comunidades=[
            {".id": "*1", "name": "lab-ro", "addresses": self.CIDR,
             "read-access": "true", "write-access": "false",
             "authentication-protocol": "MD5", "encryption-protocol": "DES",
             "security": "none"},
        ])
        self.assertEqual(
            converge.ros_ops(self.nodo(self.AREA), actual, "clave", self.SECRETOS, self.CIDR, self.OBS), []
        )

    def test_una_comunidad_abierta_en_v3_se_baja_a_v2c(self):
        """Con `security` distinto de none, RouterOS no atiende la comunidad por v2c."""
        actual = self.actual(enabled="true", comunidades=[
            {".id": "*1", "name": "lab-ro", "addresses": self.CIDR,
             "read-access": "true", "write-access": "false",
             "authentication-protocol": "MD5", "encryption-protocol": "DES",
             "security": "authorized"},
        ])
        ops = converge.ros_ops(self.nodo(self.AREA), actual, "clave", self.SECRETOS, self.CIDR, self.OBS)
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["method"], "PATCH")
        self.assertEqual(ops[0]["body"], {"security": "none"})

    def test_una_comunidad_propia_abierta_se_restringe(self):
        actual = self.actual(enabled="true", comunidades=[
            {".id": "*1", "name": "lab-ro", "addresses": "::/0",
             "read-access": "true", "write-access": "true",
             "authentication-protocol": "MD5", "encryption-protocol": "DES",
             "security": "none"},
        ])
        ops = converge.ros_ops(self.nodo(self.AREA), actual, "clave", self.SECRETOS, self.CIDR, self.OBS)
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["method"], "PATCH")
        self.assertEqual(ops[0]["body"], {"addresses": self.CIDR, "write-access": "no"})

    def test_el_lab_puede_declararlo_apagado(self):
        ops = converge.ros_ops(self.nodo({"enabled": False}), self.actual(enabled="true"),
                               "clave", self.SECRETOS, self.CIDR, self.OBS)
        self.assertEqual([(o["method"], o["body"]) for o in ops],
                         [("POST", {"enabled": "no"})])

    def test_apagar_snmp_no_exige_la_credencial(self):
        """Apagar el servicio no necesita la identidad: retirarla o dejarla a medias no lo impide."""
        ops = converge.ros_ops(self.nodo({"enabled": False}), self.actual(enabled="true"),
                               "clave", {}, self.CIDR, self.OBS)
        self.assertEqual([(o["method"], o["body"]) for o in ops],
                         [("POST", {"enabled": "no"})])

    def test_sin_red_de_gestion_no_se_inventa_una_comunidad_abierta(self):
        with self.assertRaisesRegex(converge.LabError, "red de gestión"):
            converge.ros_ops(self.nodo(self.AREA), self.actual(), "clave", self.SECRETOS, None, self.OBS)

    def test_una_comunidad_que_no_esta_en_secrets_es_un_fallo(self):
        with self.assertRaisesRegex(converge.LabError, "snmp_comunidad"):
            converge.ros_ops(self.nodo(self.AREA), self.actual(), "clave", {}, self.CIDR, self.OBS)

    def test_el_encendido_va_marcado_para_su_propio_paso(self):
        # Encender antes de acotar deja el servicio expuesto mientras se acota. Y no
        # basta con ponerlo el último: una llamada que falla dentro del bucle no detiene
        # los elementos siguientes, así que el encendido llegaría igual con una comunidad
        # abierta. La marca es lo que `ros.yml` usa para partirlo en dos pasos.
        ops = converge.ros_ops(self.nodo(self.AREA), self.actual(), "clave",
                               self.SECRETOS, self.CIDR, self.OBS)
        self.assertEqual((ops[-1]["method"], ops[-1]["path"]), ("POST", "/rest/snmp/set"))
        self.assertTrue(ops[-1]["tras_restricciones"])
        for op in ops[:-1]:
            self.assertNotIn("tras_restricciones", op)

    def test_el_encendido_solo_sale_cuando_hace_falta(self):
        # Con SNMP ya encendido no hay marca ninguna: el paso propio del encendido se
        # queda sin elementos y el segundo apply no escribe.
        ops = converge.ros_ops(self.nodo(self.AREA), self.actual(enabled="true"),
                               "clave", self.SECRETOS, self.CIDR, self.OBS)
        self.assertEqual([o for o in ops if o.get("tras_restricciones")], [])

    def test_el_efecto_de_acotar_una_comunidad_no_lleva_su_nombre(self):
        # El nombre de una comunidad es su valor secreto y el efecto se imprime antes de
        # escribir: se nombra por su id interno, que no es secreto.
        ops = converge.ros_ops(self.nodo(self.AREA), self.actual(), "clave",
                               self.SECRETOS, self.CIDR, self.OBS)
        patch = next(o for o in ops if o["method"] == "PATCH")
        self.assertNotIn("public", patch["effect"])
        self.assertIn("*0", patch["effect"])

    def test_una_comunidad_declarada_apagada_se_vuelve_a_encender(self):
        # La propia es la que el laboratorio declara, y declararla es quererla viva: una
        # rotación, o alguien que la apagó a mano, no la deja fuera para siempre.
        actual = self.actual(enabled="true", comunidades=[
            {".id": "*1", "name": "lab-ro", "addresses": self.CIDR,
             "read-access": "true", "write-access": "false",
             "authentication-protocol": "MD5", "encryption-protocol": "DES",
             "security": "none", "disabled": "true"},
        ])
        ops = converge.ros_ops(self.nodo(self.AREA), actual, "clave", self.SECRETOS, self.CIDR, self.OBS)
        self.assertEqual([(o["method"], o["body"]) for o in ops],
                         [("PATCH", {"disabled": "no"})])


class LaIdentidadV3(unittest.TestCase):
    """Con SNMP v3 declarado en el entorno, el equipo deja de contestar en claro.

    Medido contra un CHR 7.25 desplegado, no deducido de la documentación: en RouterOS la
    identidad v3 **es** una entrada de `/snmp/community` con `security=private` cuyo
    nombre es el usuario de SNMP v3, con `security=none` el equipo sigue contestando por
    v2c, y las claves vuelven al leerlas —por eso la comparación es real y un `apply`
    repetido no escribe.
    """

    CIDR = "10.30.0.0/16"
    V3 = {"usuario": "netlabs-ro", "autenticacion": "SHA256",
          "clave_autenticacion": "clave-de-autenticacion", "cifrado": "AES",
          "clave_cifrado": "clave-de-cifrado"}
    SECRETOS = {"snmp_v3": V3}
    OBS = {"snmp": {"version": 3, "credencial_from": "secrets.snmp_v3"}}
    AREA = {"enabled": True}

    def nodo(self, area=AREA):
        nodo = router()
        nodo["configure"] = {} if area is None else {"snmp": area}
        return nodo

    def actual(self, enabled="false", comunidades=None):
        return {
            "identity": {"name": "rte1"},
            "snmp": {"enabled": enabled},
            "snmp_community": comunidades if comunidades is not None else [
                {".id": "*0", "name": "public", "addresses": "::/0",
                 "read-access": "true", "write-access": "false", "security": "none"},
                {".id": "*1", "name": "netlabs-ro-3feba0cb", "addresses": self.CIDR,
                 "read-access": "true", "write-access": "false", "security": "none"},
            ],
        }

    def la_mia(self, **cambios):
        entrada = {".id": "*2", "name": self.V3["usuario"], "addresses": self.CIDR,
                   "read-access": "true", "write-access": "false", "security": "private",
                   "authentication-protocol": self.V3["autenticacion"],
                   "authentication-password": self.V3["clave_autenticacion"],
                   "encryption-protocol": self.V3["cifrado"],
                   "encryption-password": self.V3["clave_cifrado"]}
        entrada.update(cambios)
        return entrada

    def ops(self, actual=None, secretos=None, area=AREA, cidr=CIDR):
        return converge.ros_ops(self.nodo(area), actual or self.actual(), "clave",
                                self.SECRETOS if secretos is None else secretos, cidr, self.OBS)

    def test_crea_la_identidad_v3_y_apaga_el_claro(self):
        ops = self.ops()
        caminos = [(o["method"], o["path"]) for o in ops]
        self.assertIn(("PUT", "/rest/snmp/community"), caminos)
        # Las dos v2c se apagan: la de fábrica y la que quedó de la etapa anterior.
        self.assertEqual([o["path"] for o in ops if o["method"] == "PATCH"],
                         ["/rest/snmp/community/*0", "/rest/snmp/community/*1"])
        for op in ops:
            if op["method"] == "PATCH":
                self.assertEqual(op["body"], {"disabled": "yes"})
        creada = next(o for o in ops if o["path"] == "/rest/snmp/community")
        self.assertEqual(creada["body"]["name"], self.V3["usuario"])
        self.assertEqual(creada["body"]["security"], "private")
        self.assertEqual(creada["body"]["authentication-protocol"], "SHA256")
        self.assertEqual(creada["body"]["encryption-protocol"], "AES")
        self.assertEqual(creada["body"]["authentication-password"], self.V3["clave_autenticacion"])
        self.assertEqual(creada["body"]["encryption-password"], self.V3["clave_cifrado"])
        self.assertEqual(creada["body"]["addresses"], self.CIDR)
        self.assertEqual(creada["body"]["write-access"], "no")
        self.assertEqual((ops[-1]["method"], ops[-1]["path"]), ("POST", "/rest/snmp/set"))
        self.assertTrue(ops[-1]["tras_restricciones"])

    def test_con_v3_puesto_y_las_v2c_apagadas_no_escribe_nada(self):
        actual = self.actual(enabled="true", comunidades=[
            self.la_mia(),
            {".id": "*0", "name": "public", "addresses": self.CIDR, "disabled": "true",
             "read-access": "true", "write-access": "false", "security": "none"},
        ])
        self.assertEqual(self.ops(actual), [])

    def test_al_rotar_una_clave_solo_cambia_esa_clave(self):
        actual = self.actual(enabled="true", comunidades=[
            self.la_mia(**{"authentication-password": "la-vieja-y-mas-larga"}),
        ])
        ops = self.ops(actual)
        self.assertEqual([(o["method"], o["body"]) for o in ops],
                         [("PATCH", {"authentication-password": self.V3["clave_autenticacion"]})])

    def test_una_entrada_sin_cifrado_se_completa(self):
        """Una identidad con autenticación pero sin cifrado (`authorized`) sube a `private`."""
        actual = self.actual(enabled="true", comunidades=[
            self.la_mia(**{"security": "authorized", "encryption-protocol": "DES",
                           "encryption-password": ""}),
        ])
        ops = self.ops(actual)
        self.assertEqual(ops[0]["method"], "PATCH")
        self.assertEqual(ops[0]["body"]["security"], "private")
        self.assertEqual(ops[0]["body"]["encryption-password"], self.V3["clave_cifrado"])
        self.assertEqual(ops[0]["body"]["encryption-protocol"], "AES")

    def test_sin_observabilidad_en_el_entorno_se_dice(self):
        with self.assertRaisesRegex(converge.LabError, "observabilidad.snmp"):
            converge.ros_ops(self.nodo(self.AREA), self.actual(), "clave",
                             self.SECRETOS, self.CIDR, None)

    def test_un_protocolo_que_el_equipo_no_admite_se_dice(self):
        for campo, valor, en_el_mensaje in (("autenticacion", "SHA999", "SHA256"),
                                            ("cifrado", "AES256", "AES")):
            with self.assertRaisesRegex(converge.LabError, en_el_mensaje):
                self.ops(secretos={"snmp_v3": {**self.V3, campo: valor}})

    def test_una_clave_de_menos_de_ocho_caracteres_se_dice(self):
        with self.assertRaisesRegex(converge.LabError, "8 caracteres"):
            self.ops(secretos={"snmp_v3": {**self.V3, "clave_cifrado": "corta"}})

    def test_sin_la_credencial_en_secrets_es_un_fallo(self):
        with self.assertRaisesRegex(converge.LabError, "snmp_v3"):
            self.ops(secretos={})

    def test_el_lab_puede_declararlo_apagado_tambien_con_v3(self):
        ops = self.ops(actual=self.actual(enabled="true"), area={"enabled": False})
        self.assertEqual([(o["method"], o["body"]) for o in ops],
                         [("POST", {"enabled": "no"})])

    def test_apagar_snmp_no_necesita_las_claves_del_sitio(self):
        """`snmp: {enabled: false}` apaga el servicio aunque `secrets.snmp_v3` falte.

        La identidad de sondeo sólo se resuelve cuando un equipo la declara encendida:
        apagar no puede exigir las claves del sitio, o no se podría retirar SNMP de un
        laboratorio cuyo secreto ya no vale (ADR 0019).
        """
        ops = converge.ros_ops(self.nodo({"enabled": False}), self.actual(enabled="true"),
                               "clave", {}, self.CIDR, self.OBS)
        self.assertEqual([(o["method"], o["body"]) for o in ops],
                         [("POST", {"enabled": "no"})])

    def test_el_efecto_no_lleva_el_nombre_de_la_entrada_ni_las_claves(self):
        # El efecto se imprime antes de escribir: ni el nombre (que es el usuario) ni las
        # claves pueden aparecer en él.
        for op in self.ops():
            efecto = op["effect"]
            self.assertNotIn(self.V3["clave_autenticacion"], efecto)
            self.assertNotIn(self.V3["clave_cifrado"], efecto)


class ElSwitchConmuta(unittest.TestCase):
    """El switch mete sus patas de laboratorio en un puente y deja fuera la de gestión."""

    def nodo(self):
        return {
            "role": "swc1", "name": "swc1", "type": "switch",
            "networks": [{"name": "lan"}, {"name": "lan"}],
            "interfaces": [
                {"index": 0, "network": "lan"},
                {"index": 1, "network": "lan"},
                {"index": 2, "network": None},
            ],
            "configure": {},
        }

    def test_crea_el_puente_y_mete_solo_las_patas_de_laboratorio(self):
        ops = converge.ros_ops(self.nodo(), {"identity": {"name": "swc1"},
                                            "bridges": [], "bridge_ports": []}, "clave", {}, None)
        self.assertEqual([(o["method"], o["path"]) for o in ops], [
            ("PUT", "/rest/interface/bridge"),
            ("PUT", "/rest/interface/bridge/port"),
            ("PUT", "/rest/interface/bridge/port"),
        ])
        self.assertEqual({o["body"]["interface"] for o in ops[1:]}, {"ether1", "ether2"})
        self.assertEqual(ops[0]["body"]["name"], "netlabs-lan")

    def test_si_ya_esta_no_escribe_nada(self):
        actual = {
            "identity": {"name": "swc1"},
            "bridges": [{"name": "netlabs-lan"}],
            "bridge_ports": [
                {".id": "*1", "bridge": "netlabs-lan", "interface": "ether1"},
                {".id": "*2", "bridge": "netlabs-lan", "interface": "ether2"},
            ],
        }
        self.assertEqual(converge.ros_ops(self.nodo(), actual, "clave", {}, None), [])

    def test_una_pata_de_gestion_metida_en_el_puente_se_saca(self):
        actual = {
            "bridges": [{"name": "netlabs-lan"}],
            "bridge_ports": [
                {".id": "*1", "bridge": "netlabs-lan", "interface": "ether1"},
                {".id": "*2", "bridge": "netlabs-lan", "interface": "ether2"},
                {".id": "*3", "bridge": "netlabs-lan", "interface": "ether3"},
            ],
        }
        actual["identity"] = {"name": "swc1"}
        ops = converge.ros_ops(self.nodo(), actual, "clave", {}, None)
        self.assertEqual([(o["method"], o["path"]) for o in ops],
                         [("DELETE", "/rest/interface/bridge/port/*3")])

    def test_renombrar_una_boca_no_duplica_ni_borra_su_puerto_de_puente(self):
        """Una boca que vuelve a su nombre de aparato conserva su puerto.

        Demuestra que el puente se compara con el nombre que la tarjeta tendrá cuando
        corra la renombrada de este mismo plan: comparándolo con el nombre de fábrica se
        programaba un alta que ya existe y una baja por `.id` del puerto sano, y el
        switch se quedaba sin esa pata.
        """
        nodo = self.nodo()
        nodo["interfaces"] = [
            {"index": 0, "network": "lan", "name": "sfp-sfpplus1", "default_name": "ether1"},
            {"index": 1, "network": "lan", "name": "ether2", "default_name": "ether2"},
            {"index": 2, "network": None, "name": "ether3", "default_name": "ether3",
             "management": True},
        ]
        actual = {
            "identity": {"name": "swc1"},
            "interfaces": [
                {".id": "*1", "default-name": "ether1", "name": "ether1"},
                {".id": "*2", "default-name": "ether2", "name": "ether2"},
                {".id": "*3", "default-name": "ether3", "name": "ether3"},
            ],
            "bridges": [{"name": "netlabs-lan"}],
            "bridge_ports": [
                {".id": "*a", "bridge": "netlabs-lan", "interface": "ether1"},
                {".id": "*b", "bridge": "netlabs-lan", "interface": "ether2"},
            ],
        }
        ops = converge.ros_ops(nodo, actual, "clave", {}, None)
        # Sólo la renombrada: ni un alta que ya estaba, ni una baja del puerto válido.
        # (La boca libre que queda apagada es otra área y se prueba en test_modelos.)
        renombradas = [(o["method"], o["path"]) for o in ops if "name" in (o["body"] or {})]
        self.assertEqual(renombradas, [("PATCH", "/rest/interface/*1")])
        boca = next(o for o in ops if o["path"] == "/rest/interface/*1"
                    and "name" in (o["body"] or {}))
        self.assertEqual(boca["body"], {"name": "sfp-sfpplus1"})


class CadaBocaSePresentaPorSuDesignador(unittest.TestCase):
    """El alias de cada boca es su designador del panel; el de gestión, además, su marca."""

    @staticmethod
    def nodo():
        lab = identity.normalizar(yaml.safe_load(
            (RAIZ / "labs" / "k_small_business" / "k_small_business.yml").read_text()))
        switch = next(n for n in lab["nodes"] if n["role"] == "swc1")
        # Lo que el plan ya le ha puesto encima: una tarjeta por boca del aparato, y la
        # última de cobre marcada como la de gestión (ADR 0049).
        interfaces = []
        for i, boca in enumerate(identity.bocas_de(switch)):
            pata = {"index": i, "network": None,
                    "name": boca["name"], "default_name": boca["name"]}
            if boca["name"] == "ether8":
                pata["management"] = True
            interfaces.append(pata)
        return {**switch, "interfaces": interfaces}

    @staticmethod
    def lectura(comentarios=None):
        bocas = ["ether1", "ether2", "ether3", "ether4", "ether5", "ether6", "ether7",
                 "ether8", "sfp-sfpplus1", "sfp-sfpplus2"]
        comentarios = comentarios or {}
        return [{"." + "id": f"*{i}", "name": b, "default-name": b,
                 **({"comment": comentarios[b]} if b in comentarios else {})}
                for i, b in enumerate(bocas)]

    def test_cada_boca_lleva_su_designador_y_la_de_gestion_su_marca(self):
        ops = converge._marcas_de_boca_ops(self.nodo(), self.lectura())
        marcas = {o["body"]["comment"] for o in ops}
        # Las ocho de cobre, las dos jaulas: el nombre corto con el que se leen en el
        # plano, el mapa y el nombre de su cable. La de gestión lleva además su marca.
        self.assertIn("e3", marcas)
        self.assertIn("s1", marcas)
        self.assertIn("s2", marcas)
        self.assertIn(f"e8 {converge.MARCA_DE_GESTION}", marcas)
        self.assertEqual(len(ops), 10)

    def test_una_boca_ya_poblada_no_se_vuelve_a_escribir(self):
        todas = {b: converge.modelos.designador_de_boca(b)
                 for b in ["ether1", "ether2", "ether3", "ether4", "ether5", "ether6",
                           "ether7", "sfp-sfpplus1", "sfp-sfpplus2"]}
        todas["ether8"] = f"e8 {converge.MARCA_DE_GESTION}"
        self.assertEqual(converge._marcas_de_boca_ops(self.nodo(), self.lectura(todas)), [])

    def test_una_boca_fuera_del_panel_no_lleva_alias_inventado(self):
        actuales = self.lectura() + [{"." + "id": "*lo", "name": "lo", "default-name": "lo"}]
        ops = converge._marcas_de_boca_ops(self.nodo(), actuales)
        self.assertNotIn("/rest/interface/*lo", [o["path"] for o in ops])


class LaLecturaYaLlevaElNombreTrasRenombrar(unittest.TestCase):
    """Lo que se lee del equipo se compara con el nombre que tendrá al ejecutarse.

    La lectura es ANTERIOR a la renombrada del mismo plan y renombrar no cambia el `.id`
    de la tarjeta: si las áreas comparan contra el nombre viejo, vuelven a escribir lo
    que ya estará hecho. Una dirección repetida la rechaza RouterOS y para el despliegue;
    un puerto de puente o una traducción se dan de alta con el nombre nuevo antes de dar
    de baja el viejo, que era el bueno.
    """

    @staticmethod
    def nodo(configure=None):
        return {
            "role": "rte1", "name": "rte1", "type": "router",
            "mgmt_address": "10.30.0.111",
            "networks": [{"name": "lan1", "address": "10.44.1.0/24"}],
            "interfaces": [
                {"index": 0, "network": "lan1", "bridge": "b_rte1p1_wsp1p1",
                 "name": "sfp-sfpplus1", "default_name": "ether1"},
                {"index": 1, "network": None, "bridge": "vmbr30",
                 "default_name": "ether2"},
            ],
            "configure": configure or {},
        }

    @staticmethod
    def lectura(**areas):
        """La lectura cruda: la boca aún se llama `ether1` y la gestión `ether2`."""
        return {
            "identity": {"name": "rte1"},
            "interfaces": [
                {".id": "*1", "default-name": "ether1", "name": "ether1"},
                {".id": "*2", "default-name": "ether2", "name": "ether2"},
            ],
            **areas,
        }

    @staticmethod
    def renombradas(ops):
        """Sólo las llamadas de renombrada, en el orden en que se van a ejecutar."""
        return [(o["path"], o["body"]["name"]) for o in ops
                if o["path"].startswith("/rest/interface/") and "/bridge" not in o["path"]
                and "name" in (o["body"] or {})]

    def test_renombrar_una_boca_no_repite_la_direccion_que_ya_lleva(self):
        """La dirección que ya vive en `ether1` no se vuelve a dar de alta en `sfp1`.

        Demuestra el hallazgo de la revisión: comparando con la lectura cruda el plan
        programaba un `PUT` de una dirección que ya estará puesta tras la renombrada, y
        RouterOS para el despliegue por alta repetida.
        """
        nodo = self.nodo({"addresses": [{"network": "lan1", "address": "10.44.1.1/24"}]})
        actual = self.lectura(addresses=[
            {".id": "*a", "interface": "ether1", "address": "10.44.1.1/24"}])
        ops = converge.ros_ops(nodo, actual, "clave")
        self.assertEqual([o["path"] for o in ops if o["path"].startswith("/rest/ip")], [])
        # La de gestión no cambia de nombre (ya es `ether2`): sólo se marca.
        self.assertEqual(self.renombradas(ops), [("/rest/interface/*1", "sfp-sfpplus1")])

    def test_renombrar_una_boca_no_duplica_la_traduccion_que_ya_lleva(self):
        """La traducción que ya sale por `ether1` no se da de alta otra vez en `sfp1`."""
        nodo = self.nodo({"nat": [{"out": "lan1"}]})
        actual = self.lectura(nat=[{".id": "*n", "comment": "netlabs-salida",
                                    "chain": "srcnat", "action": "masquerade",
                                    "out-interface": "ether1"}])
        ops = converge.ros_ops(nodo, actual, "clave")
        self.assertEqual([o["path"] for o in ops if "/firewall" in o["path"]], [])

    def test_renombrar_una_boca_no_duplica_la_publicacion_que_ya_lleva(self):
        """La publicación que ya entra por `ether1` no se da de alta otra vez en `sfp1`.

        Demuestra el hallazgo de la revisión: la lectura tras la renombrada sólo
        actualizaba `out-interface`, así que una publicación que entraba por la boca
        renombrada se veía distinta y el plan borraba y creaba una regla sana.
        """
        nodo = self.nodo({"nat": [{"in": "lan1", "protocol": "tcp", "dst_port": 443,
                                   "to": "10.44.1.10"}]})
        actual = self.lectura(nat=[{
            ".id": "*n", "comment": "netlabs-publica tcp/443", "chain": "dstnat",
            "action": "dst-nat", "in-interface": "ether1", "protocol": "tcp",
            "dst-port": "443", "to-addresses": "10.44.1.10"}])
        ops = converge.ros_ops(nodo, actual, "clave")
        self.assertEqual([o["path"] for o in ops if "/firewall" in o["path"]], [])

    def test_renombrar_una_boca_no_reescribe_su_servidor_de_direcciones(self):
        """El servidor DHCP que ya vive en `ether1` no se reprograma sobre `sfp1`."""
        nodo = self.nodo({
            "addresses": [{"network": "lan1", "address": "10.44.1.1/24"}],
            "dhcp_server": [{"network": "lan1", "pool": "10.44.1.100-10.44.1.199"}],
        })
        actual = self.lectura(
            pools=[{"name": "netlabs-lan1", "ranges": "10.44.1.100-10.44.1.199",
                    ".id": "*p"}],
            dhcp_networks=[{"address": "10.44.1.0/24", "gateway": "10.44.1.1",
                            ".id": "*r"}],
            dhcp_servers=[{"name": "netlabs-lan1", "interface": "ether1",
                           "address-pool": "netlabs-lan1", ".id": "*s"}])
        ops = converge.ros_ops(nodo, actual, "clave")
        self.assertEqual([o["path"] for o in ops if "dhcp" in o["path"]], [])

    def test_una_boca_que_vuelve_al_nombre_de_fabrica_se_renombra(self):
        """La tarjeta renombrada antes a `ether2` vuelve a `ether1` si ése es su nombre.

        Demuestra el hallazgo de la revisión: el plan omitía la renombrada cuando el
        nombre deseado coincidía con el de fábrica, así que la tarjeta se quedaba como
        `ether2` y la dirección se programaba sobre una `ether1` inexistente —RouterOS
        la rechaza y el despliegue se para—.
        """
        nodo = self.nodo({"addresses": [{"network": "lan1", "address": "10.44.1.1/24"}]})
        nodo["interfaces"][0]["name"] = "ether1"
        actual = self.lectura(addresses=[
            {".id": "*a", "interface": "ether2", "address": "10.44.1.1/24"}])
        actual["interfaces"][0]["name"] = "ether2"
        actual["interfaces"][1]["name"] = "mgmt"
        ops = converge.ros_ops(nodo, actual, "clave")
        # Primero la de gestión vuelve a su nombre de panel (`ether2`), que es el que la
        # boca quiere para sí: renombrarla después chocaría con esa tarjeta.
        # Primero la boca que libera `ether2`, y sólo después la gestión lo toma: al
        # revés, RouterOS rechaza la renombrada por nombre repetido.
        self.assertEqual(self.renombradas(ops),
                         [("/rest/interface/*1", "ether1"),
                          ("/rest/interface/*2", "ether2")])
        self.assertEqual([o["path"] for o in ops if o["path"].startswith("/rest/ip")], [])

    def test_dos_bocas_que_vuelven_a_sus_nombres_de_fabrica_no_se_pisan(self):
        """La cadena que baja de ordinal deja libre el nombre antes de usarlo.

        El mismo `bocas: cableadas` que sube los nombres (`ether1→ether2, ether2→ether3`)
        los baja al volver a las bocas de fábrica (`ether2→ether1, ether3→ether2`). Si se
        aplicaran en el orden equivocado, la segunda renombrada chocaría con la tarjeta
        que aún se llama `ether2`: se demuestra que la que libera el nombre va primero.
        """
        nodo = self.nodo({"addresses": [
            {"network": "lan1", "address": "10.44.1.1/24"},
            {"network": "lan2", "address": "10.44.2.1/24"},
        ]})
        nodo["interfaces"] = [
            {"index": 0, "network": "lan1", "name": "ether1", "default_name": "ether1"},
            {"index": 1, "network": "lan2", "name": "ether2", "default_name": "ether2"},
            {"index": 2, "network": None, "name": "ether3", "default_name": "ether3",
             "management": True},
        ]
        actual = {
            "identity": {"name": "rte1"},
            "interfaces": [
                {".id": "*1", "default-name": "ether1", "name": "ether2"},
                {".id": "*2", "default-name": "ether2", "name": "ether3"},
                {".id": "*3", "default-name": "ether3", "name": "ether3"},
            ],
            "addresses": [
                {".id": "*a", "interface": "ether2", "address": "10.44.1.1/24"},
                {".id": "*b", "interface": "ether3", "address": "10.44.2.1/24"},
            ],
        }
        ops = converge.ros_ops(nodo, actual, "clave")
        self.assertEqual(self.renombradas(ops),
                         [("/rest/interface/*1", "ether1"),
                          ("/rest/interface/*2", "ether2")])
        self.assertEqual([o["path"] for o in ops if o["path"].startswith("/rest/ip")], [])

    def test_devolver_la_gestion_al_panel_no_se_lleva_su_direccion(self):
        """La pata de gestión vuelve a su nombre de panel sin perder su dirección.

        Con `bocas: cableadas` la tarjeta de gestión nace con un nombre de fábrica que
        una boca de laboratorio quiere para sí (`ether2`). Devolverla primero a su panel
        (`ether3`) libera ese nombre; lo que no puede pasar es que su dirección de
        gestión se lea como sobrante de la boca y el plan la borre: el siguiente `apply`
        cortaría el acceso al router.
        """
        nodo = {
            "role": "rte1", "name": "rte1", "type": "router",
            "mgmt_address": "10.30.0.111",
            "networks": [{"name": "lan1", "address": "10.44.1.0/24"}],
            "interfaces": [
                {"index": 0, "network": "lan1", "bridge": "b_rte1p1_wsp1p1",
                 "name": "ether2", "default_name": "ether1"},
                {"index": 1, "network": None, "bridge": "vmbr30", "name": "ether3",
                 "default_name": "ether2", "management": True},
            ],
            "configure": {"addresses": [{"network": "lan1", "address": "10.44.1.1/24"}]},
        }
        actual = {
            "identity": {"name": "rte1"},
            "interfaces": [
                {".id": "*1", "default-name": "ether1", "name": "ether1"},
                {".id": "*2", "default-name": "ether2", "name": "ether2"},
            ],
            "addresses": [{".id": "*m", "interface": "ether2",
                           "address": "10.30.0.111/16"}],
        }
        ops = converge.ros_ops(nodo, actual, "clave")
        self.assertEqual(self.renombradas(ops),
                         [("/rest/interface/*2", "ether3"),
                          ("/rest/interface/*1", "ether2")])
        self.assertEqual([o for o in ops if o["method"] == "DELETE"], [],
                         "el plan borra la dirección de gestión")
        # La dirección de gestión no se toca; la del laboratorio se da de alta una vez.
        self.assertEqual([o["body"] for o in ops if o["path"] == "/rest/ip/address"],
                         [{"address": "10.44.1.1/24", "interface": "ether2"}])


class LasRutasEstaticasDelRouter(unittest.TestCase):
    """El área `routes` de un RouterOS: lo declarado se pone y lo marcado que sobra se quita.

    La marca es el comentario `netlabs-`: una ruta puesta a mano no es del motor y no
    se toca, aunque su destino caiga en una red del laboratorio.
    """

    RUTAS = [{"destination": "10.40.0.0/16", "gateway": "10.99.0.2"}]

    def test_una_ruta_que_falta_se_crea_con_su_marca(self):
        ops = converge.ros_ops(
            {**router(), "configure": {"routes": self.RUTAS}},
            {"identity": {"name": "rte1"}, "addresses": [], "routes": []}, "clave", {}, None)
        self.assertEqual([(o["method"], o["path"]) for o in ops], [("PUT", "/rest/ip/route")])
        self.assertEqual(ops[0]["body"], {"dst-address": "10.40.0.0/16",
                                          "gateway": "10.99.0.2",
                                          "comment": "netlabs-ruta"})

    def test_la_ruta_ya_puesta_no_escribe(self):
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*1"}]
        self.assertEqual(converge._route_ops(self.RUTAS, actual), [])

    def test_el_salto_con_la_pata_pegada_cuenta_igual(self):
        # RouterOS devuelve el salto como `10.99.0.2%ether1` cuando la pata está fija.
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2%ether1",
                   "comment": "netlabs-ruta", ".id": "*1"}]
        self.assertEqual(converge._route_ops(self.RUTAS, actual), [])

    def test_una_ruta_dinamica_no_cuenta_como_puesta(self):
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "dynamic": "true", ".id": "*1"}]
        self.assertEqual([o["method"] for o in converge._route_ops(self.RUTAS, actual)], ["PUT"])

    def test_el_mismo_destino_con_otro_salto_se_corrige(self):
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                   "comment": "netlabs-ruta", ".id": "*7"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual([(o["method"], o["path"]) for o in ops], [("PATCH", "/rest/ip/route/*7")])
        self.assertEqual(ops[0]["body"], {"gateway": "10.99.0.2"})

    def test_una_ruta_propia_apagada_se_vuelve_a_encender(self):
        """Declarar una ruta es quererla en uso: una apagada a mano no lleva tráfico.

        Demuestra que una ruta del motor con el destino y el salto buenos no cuenta como
        puesta si está en `disabled=true`: se enciende, en vez de dejarla apagada para
        siempre mientras el laboratorio la siga declarando.
        """
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", "disabled": "true", ".id": "*3"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual([(o["method"], o["path"], o["body"]) for o in ops],
                         [("PATCH", "/rest/ip/route/*3", {"disabled": "no"})])

    def test_una_ruta_corregida_que_estaba_apagada_se_enciende_tambien(self):
        """Cambiar el salto no basta si la entrada sigue apagada."""
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                   "comment": "netlabs-ruta", "disabled": "true", ".id": "*4"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual(ops[0]["body"], {"gateway": "10.99.0.2", "disabled": "no"})

    def test_dos_destinos_iguales_con_saltos_distintos_convergen(self):
        """Dos rutas al mismo destino son dos rutas, no una.

        Demuestra que cada entrada declarada reclama una entrada propia distinta: si las
        dos se llevaran la misma, cada pasada le cambiaría el salto a la otra y la tabla
        no tendría nunca las dos rutas que el laboratorio pide.
        """
        rutas = [{"destination": "10.40.0.0/16", "gateway": "10.99.0.2"},
                 {"destination": "10.40.0.0/16", "gateway": "10.99.0.9"}]
        ops = converge._route_ops(rutas, [])
        self.assertEqual([(o["method"], o["body"]) for o in ops], [
            ("PUT", {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                     "comment": "netlabs-ruta"}),
            ("PUT", {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                     "comment": "netlabs-ruta"}),
        ])
        # La segunda pasada no escribe nada: las dos están ya en la tabla.
        actual = [{"dst-address": "10.40.0.0/16", "gateway": via,
                   "comment": "netlabs-ruta", ".id": f"*{i}"}
                  for i, via in enumerate(("10.99.0.2", "10.99.0.9"), 1)]
        self.assertEqual(converge._route_ops(rutas, actual), [])

    def test_una_entrada_corregida_no_se_lleva_el_salto_de_la_otra(self):
        """Con una sola entrada propia, la segunda ruta declarada se crea aparte.

        Demuestra que la entrada que ya se corrigió para una entrada declarada no vuelve
        a reclamarse para la siguiente del mismo destino: ésa se crea, y no se reescribe
        el salto de la anterior.
        """
        rutas = [{"destination": "10.40.0.0/16", "gateway": "10.99.0.2"},
                 {"destination": "10.40.0.0/16", "gateway": "10.99.0.9"}]
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.7",
                   "comment": "netlabs-ruta", ".id": "*5"}]
        ops = converge._route_ops(rutas, actual)
        self.assertEqual([(o["method"], o["body"]) for o in ops], [
            ("PATCH", {"gateway": "10.99.0.2"}),
            ("PUT", {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                     "comment": "netlabs-ruta"}),
        ])

    def test_una_ruta_propia_del_mismo_destino_que_no_se_declara_se_retira(self):
        """Lo declarado ya tiene su entrada: la otra del mismo destino es un resto."""
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*1"},
                  {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.7",
                   "comment": "netlabs-ruta", ".id": "*2"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual([(o["method"], o["path"]) for o in ops], [("DELETE", "/rest/ip/route/*2")])

    def test_lo_que_sobra_marcado_se_retira(self):
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*1"},
                  {"dst-address": "10.41.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*2"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual([(o["method"], o["path"]) for o in ops], [("DELETE", "/rest/ip/route/*2")])

    def test_una_ruta_sin_marca_no_se_toca(self):
        # La ajena se queda donde está; lo que falta de lo declarado se pone.
        actual = [{"dst-address": "10.55.0.0/16", "gateway": "10.99.0.9",
                   "comment": "puesta a mano", ".id": "*1"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual([(o["method"], o["body"]["dst-address"]) for o in ops],
                         [("PUT", "10.40.0.0/16")])

    def test_una_ruta_ajena_que_ya_cubre_el_destino_no_se_duplica(self):
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "puesta a mano", ".id": "*1"}]
        self.assertEqual(converge._route_ops(self.RUTAS, actual), [])

    def test_una_ruta_ajena_apagada_no_sustituye_a_la_propia(self):
        """Una ruta ajena apagada no lleva tráfico: no puede hacer de la declarada.

        Demuestra que una ruta del motor activa se conserva cuando fuera hay otra al mismo
        destino y salto pero apagada: dada por puesta con la apagada, el barrido final
        borraba la propia y dejaba el camino cortado. La ajena no se toca.
        """
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*1"},
                  {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "puesta a mano", "disabled": "true", ".id": "*9"}]
        self.assertEqual(converge._route_ops(self.RUTAS, actual), [])

    def test_una_ruta_propia_apagada_junto_a_una_ajena_apagada_se_enciende(self):
        """La propia apagada se enciende aunque fuera haya otra igual, también apagada.

        Demuestra que el motor reclama su ruta y la pone en uso, en vez de darla por
        puesta con la de fuera —que no lleva tráfico— y dejar la suya sin encender.
        """
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", "disabled": "true", ".id": "*1"},
                  {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "puesta a mano", "disabled": "true", ".id": "*9"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual([(o["method"], o["path"], o["body"]) for o in ops],
                         [("PATCH", "/rest/ip/route/*1", {"disabled": "no"})])

    def test_una_ruta_ajena_apagada_con_otro_salto_no_bloquea(self):
        """Una ruta ajena apagada no ocupa el destino: no impide poner la declarada.

        Demuestra que el motor no se para ante una ruta de fuera apagada con el mismo
        destino y otro salto: no está en uso, así que la ruta del laboratorio se pone.
        """
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                   "comment": "puesta a mano", "disabled": "true", ".id": "*9"}]
        ops = converge._route_ops(self.RUTAS, actual)
        self.assertEqual([(o["method"], o["body"]) for o in ops], [
            ("PUT", {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                     "comment": "netlabs-ruta"}),
        ])

    def test_una_ruta_de_otra_tabla_no_cuenta_ni_bloquea(self):
        """El área administra `main`: una ruta de otra tabla no la consulta este tráfico.

        Demuestra que una ruta ajena al mismo destino y salto declarado pero en la tabla
        `backup` no se toma por la puesta —dejaría la declarada sin crear— y una con otro
        salto no se lee como conflicto: no compite por el camino que este router usa.
        """
        rutas = [{"destination": "10.40.0.0/16", "gateway": "10.99.0.2"}]
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "puesta a mano", "routing-table": "backup", ".id": "*1"},
                  {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                   "comment": "puesta a mano", "routing-table": "backup", ".id": "*2"}]
        ops = converge._route_ops(rutas, actual)
        self.assertEqual([(o["method"], o["body"]) for o in ops], [
            ("PUT", {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                     "comment": "netlabs-ruta"}),
        ])

    def test_la_coincidencia_exacta_se_reserva_antes_de_corregir_otra(self):
        """Con una entrada propia exacta, la otra declarada se crea: no se reescribe aquélla.

        Demuestra el orden que evita el ida y vuelta: corregir en el orden declarado tomaba
        la entrada de la segunda ruta para la primera y luego volvía a crear la segunda, con
        un PATCH y un PUT donde basta un PUT —y si el PUT falla, la segunda pierde su salto.
        """
        rutas = [{"destination": "10.40.0.0/16", "gateway": "10.99.0.9"},
                 {"destination": "10.40.0.0/16", "gateway": "10.99.0.2"}]
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*1"}]
        ops = converge._route_ops(rutas, actual)
        self.assertEqual([(o["method"], o["body"]) for o in ops], [
            ("PUT", {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                     "comment": "netlabs-ruta"}),
        ])

    def test_un_destino_ajeno_con_otro_salto_se_dice(self):
        # El motor no puede cumplir lo declarado sin tocar lo que no es suyo: se para
        # con el destino delante en vez de dejar una ruta que no es la declarada.
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                   "comment": "puesta a mano", ".id": "*1"}]
        with self.assertRaises(converge.LabError):
            converge._route_ops(self.RUTAS, actual)

    def test_un_destino_ajeno_encendido_se_dice_aunque_la_propia_este_puesta(self):
        """La ajena encendida compite con la declarada aunque la del motor ya esté puesta.

        Demuestra que tener la propia en su sitio no esconde el conflicto: la de fuera va
        al mismo destino por otro salto, se lleva el tráfico si tiene menos distancia y el
        motor no puede retirarla, así que se dice en vez de dar por convergido un camino
        que puede estar saliendo por donde el laboratorio no declara.
        """
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*1"},
                  {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.9",
                   "comment": "puesta a mano", ".id": "*9"}]
        with self.assertRaises(converge.LabError):
            converge._route_ops(self.RUTAS, actual)

    def test_una_ruta_ajena_encendida_con_el_mismo_salto_no_estorba(self):
        """La ajena que sale por el salto declarado no compite: no hay nada que decir.

        Demuestra la frontera de la comprobación anterior —sólo se dice la ajena que
        ofrece otro camino— y que la propia se sigue conservando cuando las dos coinciden.
        """
        actual = [{"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "netlabs-ruta", ".id": "*1"},
                  {"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                   "comment": "puesta a mano", ".id": "*9"}]
        self.assertEqual(converge._route_ops(self.RUTAS, actual), [])

    def test_una_ruta_ajena_por_un_salto_declarado_no_estorba_al_otro(self):
        """Dos rutas al mismo destino, y una ajena por uno de sus saltos declarados.

        Demuestra que la ajena no se toma por un intruso al revisar el otro salto: la
        declaración ya pide un camino por ése, así que la de fuera no ofrece nada que el
        laboratorio no declare, y el `apply` no se para con el laboratorio correcto.
        """
        rutas = [{"destination": "10.40.0.0/16", "gateway": "10.99.0.2"},
                 {"destination": "10.40.0.0/16", "gateway": "10.99.0.9"}]
        actual = [{"dst-address": "10.40.0.0/16", "gateway": via,
                   "comment": "netlabs-ruta", ".id": f"*{i}"}
                  for i, via in enumerate(("10.99.0.2", "10.99.0.9"), 1)]
        actual.append({"dst-address": "10.40.0.0/16", "gateway": "10.99.0.2",
                       "comment": "puesta a mano", ".id": "*9"})
        self.assertEqual(converge._route_ops(rutas, actual), [])

    def test_una_ruta_ajena_por_un_salto_no_declarado_se_dice_tambien(self):
        """La ajena que sale por un camino que nadie declara sí compite, y se dice.

        Demuestra la otra frontera: con dos rutas declaradas al mismo destino, la que va
        por un tercer salto se lleva el tráfico si tiene menos distancia, y el motor no la
        puede retirar.
        """
        rutas = [{"destination": "10.40.0.0/16", "gateway": "10.99.0.2"},
                 {"destination": "10.40.0.0/16", "gateway": "10.99.0.9"}]
        actual = [{"dst-address": "10.40.0.0/16", "gateway": via,
                   "comment": "netlabs-ruta", ".id": f"*{i}"}
                  for i, via in enumerate(("10.99.0.2", "10.99.0.9"), 1)]
        actual.append({"dst-address": "10.40.0.0/16", "gateway": "10.99.0.7",
                       "comment": "puesta a mano", ".id": "*9"})
        with self.assertRaises(converge.LabError):
            converge._route_ops(rutas, actual)


class LasRutasDelLaboratorio(unittest.TestCase):
    """La diferencia entre las rutas declaradas y las que tiene el invitado de gestión.

    Dentro de los espacios del laboratorio se quita lo que sobra; fuera no se entra:
    la ruta por defecto y la de la red de gestión también están en la tabla y no son
    suyas.
    """

    ESPACIOS = ["10.44.0.0/16"]
    DESEADAS = [{"space": "10.44.0.0/16", "via": "10.30.0.104", "role": "rte1",
                 "prueba": "10.44.1.1"}]

    def test_si_ya_esta_no_se_escribe_nada(self):
        actual = [{"dst": "default", "gateway": "10.30.0.1", "dev": "eth0"},
                  {"dst": "10.30.0.0/16", "dev": "eth0", "protocol": "kernel"},
                  {"dst": "10.44.0.0/16", "gateway": "10.30.0.104", "dev": "eth0"}]
        self.assertEqual(converge.rutas_ops(actual, self.DESEADAS, self.ESPACIOS), [])

    def test_una_ruta_que_falta_se_pone(self):
        ops = converge.rutas_ops([{"dst": "default", "gateway": "10.30.0.1"}],
                                 self.DESEADAS, self.ESPACIOS)
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["cmd"],
                         converge._sh("ip route add 10.44.0.0/16 via 10.30.0.104"))
        self.assertIn("10.44.0.0/16", ops[0]["effect"])

    def test_una_ruta_con_otro_salto_se_corrige(self):
        # Un router que ya no está: la ruta existe con el salto viejo. Se retira el salto
        # viejo y se pone el declarado —una ruta que ya existe no se puede añadir—.
        actual = [{"dst": "10.44.0.0/16", "gateway": "10.30.0.199"}]
        ops = converge.rutas_ops(actual, self.DESEADAS, self.ESPACIOS)
        self.assertEqual([o["cmd"] for o in ops],
                         [converge._sh("ip route del 10.44.0.0/16 via 10.30.0.199"),
                          converge._sh("ip route replace 10.44.0.0/16 via 10.30.0.104")])

    def test_lo_que_sobra_dentro_de_mis_espacios_se_retira(self):
        actual = [{"dst": "10.44.0.0/16", "gateway": "10.30.0.104"},
                  {"dst": "10.44.1.0/24", "gateway": "10.30.0.104"}]
        ops = converge.rutas_ops(actual, self.DESEADAS, self.ESPACIOS)
        # La que está bien no se toca; la que sobra —una más concreta que ya nadie
        # declara— se retira.
        self.assertEqual([o["cmd"] for o in ops],
                         [converge._sh("ip route del 10.44.1.0/24")])

    def test_fuera_de_mis_espacios_no_se_entra(self):
        actual = [{"dst": "default", "gateway": "10.30.0.1"},
                  {"dst": "10.30.0.0/16", "dev": "eth0"},
                  {"dst": "10.46.0.0/16", "gateway": "10.30.0.108"}]
        self.assertEqual(converge.rutas_ops(actual, [], self.ESPACIOS), [])

    def test_dos_rutas_al_mismo_prefijo_se_retiran_las_dos(self):
        # Dos entradas con métricas distintas son dos rutas distintas: quedarse con una
        # dejaba la otra dentro del espacio para siempre, porque el `del` se emitía una
        # sola vez y `ip route del <prefijo>` quita una de las que encajan.
        actual = [{"dst": "10.44.0.0/16", "gateway": "10.30.0.104", "metric": 100},
                  {"dst": "10.44.0.0/16", "gateway": "10.30.0.120", "metric": 200}]
        ops = converge.rutas_ops(actual, [], self.ESPACIOS)
        self.assertEqual([o["cmd"] for o in ops],
                         [converge._sh("ip route del 10.44.0.0/16")] * 2)

    def test_una_ruta_declarada_con_otra_metrica_no_se_toca(self):
        # Lo que decide si la ruta declarada está puesta es su salto, no su métrica.
        actual = [{"dst": "10.44.0.0/16", "gateway": "10.30.0.104", "metric": 100}]
        self.assertEqual(converge.rutas_ops(actual, self.DESEADAS, self.ESPACIOS), [])

    def test_el_salto_viejo_con_menos_metrica_no_deja_la_ruta_por_puesta(self):
        """Tener nuestro salto en la tabla no es que el tráfico salga por él.

        Demuestra que la ruta no se da por puesta sólo porque exista una entrada con el
        salto declarado: con el salto viejo y menos métrica por delante, el tráfico sigue
        saliendo por el router que ya no está, así que se retira el viejo.
        """
        actual = [{"dst": "10.44.0.0/16", "gateway": "10.30.0.104", "metric": 200},
                  {"dst": "10.44.0.0/16", "gateway": "10.30.0.199", "metric": 100}]
        ops = converge.rutas_ops(actual, self.DESEADAS, self.ESPACIOS)
        self.assertEqual([o["cmd"] for o in ops],
                         [converge._sh("ip route del 10.44.0.0/16 via 10.30.0.199 metric 100")])

    def test_a_metricas_iguales_se_retira_el_salto_viejo(self):
        """Con la misma métrica el tráfico se reparte entre los dos saltos.

        Demuestra que la ruta declarada no se da por puesta cuando el salto viejo tiene
        su misma métrica: `ip route` monta multipath y la mitad del tráfico sale por un
        router que el laboratorio ya no declara. La métrica por defecto no se nombra al
        retirar, porque es como la llama la tabla.
        """
        actual = [{"dst": "10.44.0.0/16", "gateway": "10.30.0.104"},
                  {"dst": "10.44.0.0/16", "gateway": "10.30.0.199"}]
        ops = converge.rutas_ops(actual, self.DESEADAS, self.ESPACIOS)
        self.assertEqual([o["cmd"] for o in ops],
                         [converge._sh("ip route del 10.44.0.0/16 via 10.30.0.199")])

    def test_una_ruta_conectada_no_se_retira(self):
        """Una ruta sin salto no es un salto viejo.

        Demuestra que la frontera se respeta también aquí: retirar una ruta conectada se
        llevaría por delante una interfaz, y no es lo que el laboratorio declara.
        """
        actual = [{"dst": "10.44.0.0/16", "dev": "eth0", "protocol": "kernel"},
                  {"dst": "10.44.0.0/16", "gateway": "10.30.0.104", "dev": "eth0"}]
        self.assertEqual(converge.rutas_ops(actual, self.DESEADAS, self.ESPACIOS), [])

    def test_destroy_retira_lo_que_declaro_y_solo_eso(self):
        actual = [{"dst": "default", "gateway": "10.30.0.1"},
                  {"dst": "10.30.0.0/16", "dev": "eth0"},
                  {"dst": "10.44.0.0/16", "gateway": "10.30.0.104"},
                  {"dst": "10.46.0.0/16", "gateway": "10.30.0.108"}]
        ops = converge.rutas_ops(actual, [], self.ESPACIOS)
        self.assertEqual([o["cmd"] for o in ops],
                         [converge._sh("ip route del 10.44.0.0/16")])

    def test_el_cruce_se_sondea_con_tope(self):
        # El tope va dentro del script porque `until` no vale sobre un include: si no
        # responde en N intentos, sale con error y el que llama lo dice.
        cmd = converge.cruce_cmd({"prueba": "10.44.1.1"}, intentos=4, espera=1)
        self.assertEqual(cmd[:2], ["sh", "-c"])
        self.assertIn("seq 1 4", cmd[2])
        self.assertIn("ping -c1 -W1 10.44.1.1", cmd[2])
        self.assertIn("sleep 1", cmd[2])
        self.assertTrue(cmd[2].rstrip("'\n").endswith("exit 1"))


class ElRegistroEnLaVista(unittest.TestCase):
    """La quinta vía: registrar los equipos de red en lo que observa el sitio.

    El motor crea con credenciales los que faltan y a los ya descubiertos con otras
    credenciales los reporta como pendientes: su API sólo acepta las credenciales al
    crear el equipo. Todo esto es capa pura —(lo declarado, lo leído) → diferencia—, así
    que se prueba con un censo inventado, sin servicio.
    """

    API = "http://127.0.0.1:8000/v1"
    SECRETS = {"routeros_clave": "s3cr3t", "linux_clave": "l1nux"}

    def equipo(self, role="rte1", address="10.30.0.101", usuario="admin"):
        return {
            "role": role, "name": role, "type": "router", "mgmt_address": address,
            # La marca que el motor pone en el invitado y copia al registro de la vista:
            # sin ella no se puede demostrar que un resto es de este laboratorio.
            "description": f"netlabs lab=b_prueba role={role}",
            "configure": {"users": [{"name": usuario, "password_from": "secrets.routeros_clave"}]},
        }

    def test_un_aparato_que_ya_esta_y_no_se_ha_rehecho_no_escribe_nada(self):
        encontrados = [{"id": 900, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}}]
        detalles = [{"id": 900, "comments": "netlabs lab=b_prueba role=rte1"}]
        plan = converge.netxms_ops([self.equipo()], encontrados, detalles,
                                   self.API, self.SECRETS)
        # Lo único que puede escribir es la imagen con la que se dibuja (la ficha del
        # ejemplo no la trae); lo que no puede haber es retirada ni alta.
        self.assertEqual([o for o in plan["ops"] if not o["effect"].startswith("decirle")],
                         [], plan["ops"])

    def test_un_aparato_rehecho_retira_su_ficha_y_vuelve_a_entrar(self):
        """Rehecho es otro aparato con el mismo nombre: su ficha es del anterior.

        Medido: cuatro aparatos rehechos, cuatro en rojo en la vista aunque contestaban a
        SNMP, porque la ficha seguía sondeando las interfaces del que ya no estaba. Se
        retira y se da de alta otra vez, en ese orden.
        """
        encontrados = [{"id": 900, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}}]
        detalles = [{"id": 900, "comments": "netlabs lab=b_prueba role=rte1"}]
        plan = converge.netxms_ops([self.equipo()], encontrados, detalles,
                                   self.API, self.SECRETS, rehechos=["rte1"])
        efectos = [o["effect"] for o in plan["ops"]]
        self.assertEqual(len(efectos), 2, efectos)
        self.assertTrue(efectos[0].startswith("retirar la ficha de rte1"), efectos[0])
        self.assertTrue(efectos[1].startswith("registrar rte1"), efectos[1])

    def test_un_aparato_rehecho_sin_marca_no_se_le_retira_la_ficha(self):
        """Sin la marca no consta que la ficha sea de este laboratorio, y no se borra."""
        encontrados = [{"id": 900, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}}]
        detalles = [{"id": 900, "comments": "otra cosa"}]
        plan = converge.netxms_ops([self.equipo()], encontrados, detalles,
                                   self.API, self.SECRETS, rehechos=["rte1"])
        self.assertEqual(plan["ops"], [])
        self.assertTrue(any("se ha rehecho su aparato" in p for p in plan["pendientes"]),
                        plan["pendientes"])

    def test_un_equipo_que_falta_se_da_de_alta_con_su_credencial(self):
        plan = converge.netxms_ops([self.equipo()], [], [], self.API, self.SECRETS)
        self.assertEqual(len(plan["ops"]), 1)
        cuerpo = json.loads(plan["ops"][0]["cuerpo"])
        self.assertEqual(cuerpo["class"], "Node")
        self.assertEqual(cuerpo["ipAddress"], "10.30.0.101")
        self.assertEqual(cuerpo["sshLogin"], "admin")
        self.assertEqual(cuerpo["sshPassword"], "s3cr3t")
        self.assertEqual(cuerpo["sshPort"], 22)
        self.assertEqual(plan["pendientes"], [])

    def servidor(self, address="10.20.66.10/24"):
        return {
            "role": "svs1", "name": "svs1", "type": "server",
            "description": "netlabs lab=d_prueba role=svs1",
            "interfaces": [{"index": 0, "network": "ny_ingenieria", "address": address}],
            "configure": {},
        }

    def test_un_servidor_con_direccion_estatica_se_registra_con_su_terminal(self):
        # Un nodo final no tiene la clave del RouterOS ni una pata de gestión, pero
        # sí una terminal: se registra por su dirección estática con la cuenta de
        # root de los invitados Linux, para que la consola de la vista pueda abrirla.
        plan = converge.netxms_ops([self.servidor()], [], [], self.API, self.SECRETS)
        self.assertEqual(len(plan["ops"]), 1)
        cuerpo = json.loads(plan["ops"][0]["cuerpo"])
        self.assertEqual(cuerpo["ipAddress"], "10.20.66.10")
        self.assertEqual(cuerpo["sshLogin"], "root")
        self.assertEqual(cuerpo["sshPassword"], "l1nux")
        self.assertEqual(cuerpo["sshPort"], 22)

    def test_un_servidor_ya_registrado_sin_terminal_se_rehace(self):
        # El API no deja poner credenciales a un nodo que ya existe, así que un nodo
        # final registrado antes de que hubiera terminal se retira y se vuelve a dar
        # de alta. Sin ese rehacer, su consola seguiría sin saber entrar. La marca
        # del comentario demuestra que el registro es de este laboratorio: sin ella
        # no se podría borrar (AGENTS.md §3.6).
        encontrados = [{"id": 494, "name": "svs1", "ipAddress": {"address": "10.20.66.10"}}]
        detalles = [{"id": 494, "comments": "netlabs lab=d_prueba role=svs1",
                     "sshLogin": "", "sshPassword": "", "sshPort": 22}]
        plan = converge.netxms_ops([self.servidor()], encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual([o["effect"].split()[0] for o in plan["ops"]], ["rehacer", "registrar"])
        self.assertIn("/494", plan["ops"][0]["cmd"][-1])
        self.assertEqual(json.loads(plan["ops"][1]["cuerpo"])["sshLogin"], "root")

    def test_un_servidor_ajeno_con_otras_credenciales_no_se_rehace(self):
        """La marca manda: sin ella, el registro no consta de este laboratorio.

        Demuestra que un nodo final homónimo de otro laboratorio, que ocupa la misma
        dirección y tiene otras credenciales, no se borra para rehacerlo: se perdería
        su histórico. Se dice como pendiente y lo decide una persona.
        """
        encontrados = [{"id": 494, "name": "svs1", "ipAddress": {"address": "10.20.66.10"}}]
        detalles = [{"id": 494, "comments": "netlabs lab=otro role=svs1",
                     "sshLogin": "otro", "sshPassword": "ajena", "sshPort": 22}]
        plan = converge.netxms_ops([self.servidor()], encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual(plan["ops"], [])
        self.assertEqual(len(plan["pendientes"]), 1)
        self.assertIn("no lleva la marca", plan["pendientes"][0])

    def test_un_servidor_ya_registrado_con_su_terminal_no_se_toca(self):
        encontrados = [{"id": 494, "name": "svs1", "ipAddress": {"address": "10.20.66.10"}}]
        detalles = [{"id": 494, "sshLogin": "root", "sshPassword": "l1nux", "sshPort": 22}]
        plan = converge.netxms_ops([self.servidor()], encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual(plan["ops"], [])
        self.assertEqual(plan["pendientes"], [])

    def test_un_nodo_final_por_dhcp_no_se_inventa_una_direccion(self):
        # Sin reserva no hay dirección que registrar: el mapa no puede dibujar un nodo
        # en una dirección que aún no existe. Se queda fuera hasta que tenga una.
        plan = converge.netxms_ops([self.servidor(address="dhcp")], [], [], self.API, self.SECRETS)
        self.assertEqual(plan["ops"], [])
        self.assertEqual(plan["pendientes"], [])

    def test_el_mapa_encuentra_un_nodo_final_por_su_direccion_estatica(self):
        censo = [{"id": 494, "name": "svs1", "ipAddress": {"address": "10.20.66.10"}}]
        objetos, faltan = converge.netxms_objetos_de([self.servidor()], censo)
        self.assertEqual(objetos, {"svs1": 494})
        self.assertEqual(faltan, [])

    def test_un_equipo_que_ya_esta_como_debe_no_escribe_nada(self):
        # Idempotencia: un equipo que ya está con las credenciales puestas no produce
        # ninguna llamada, y por eso el segundo `apply` no escribe.
        encontrados = [{"id": 7, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}}]
        detalles = [{"id": 7, "sshLogin": "admin", "sshPassword": "s3cr3t", "sshPort": 22}]
        plan = converge.netxms_ops([self.equipo()], encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual(plan["ops"], [])
        self.assertEqual(plan["pendientes"], [])

    def test_un_equipo_ya_descubierto_con_otras_credenciales_se_reporta_y_no_se_toca(self):
        # El API de esta versión sólo acepta las credenciales al crear el equipo: uno ya
        # descubierto sin ellas no se borra para rehacerlo —se perdería lo recolectado—,
        # se dice en voz alta y lo cambia una persona en la consola.
        encontrados = [{"id": 7, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}}]
        detalles = [{"id": 7, "sshLogin": "", "sshPassword": "", "sshPort": 22}]
        plan = converge.netxms_ops([self.equipo()], encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual(plan["ops"], [])
        self.assertEqual(len(plan["pendientes"]), 1)
        self.assertIn("10.30.0.101", plan["pendientes"][0])
        self.assertIn("otras credenciales", plan["pendientes"][0])

    def test_sin_usuario_declarado_se_registra_como_administrador(self):
        equipo = {"role": "rte1", "name": "rte1", "mgmt_address": "10.30.0.101", "configure": {}}
        plan = converge.netxms_ops([equipo], [], [], self.API, self.SECRETS)
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"])["sshLogin"], "admin")

    def test_la_clave_del_equipo_no_viaja_en_la_linea_de_ordenes(self):
        # La clave va en el cuerpo, que entra por la entrada estándar; en la orden —donde
        # la vería `ps` dentro del invitado de gestión— no aparece.
        op = converge.netxms_ops([self.equipo()], [], [], self.API, self.SECRETS)["ops"][0]
        self.assertNotIn("s3cr3t", " ".join(op["cmd"]))
        self.assertIn("s3cr3t", op["cuerpo"])

    def test_el_testigo_no_se_expande_en_la_orden_y_el_error_http_falla(self):
        # El testigo se lee de la entrada y llega a `curl` por una cabecera leída de
        # un descriptor (`-H @/dev/fd/3`): si se expandiera en `-H`, acabaría en los
        # argumentos de `curl` y `ps` lo vería. Y `--fail-with-body` hace que un
        # 403/409/500 no se dé por bueno: una alta rechazada no puede parecer correcta.
        cmd = converge.netxms_censo_cmd(self.API)
        self.assertEqual(cmd[:2], ["sh", "-c"])
        self.assertIn("IFS= read -r t", cmd[2])
        self.assertIn("-H @/dev/fd/3", cmd[2])
        self.assertIn("--fail-with-body", cmd[2])
        # La cabecera se lee de un descriptor, no se entrecomilla como argumento.
        self.assertNotIn('Bearer "', cmd[2])
        self.assertIn("/objects/search", cmd[2])

    def test_la_lectura_del_objeto_lleva_el_testigo_leido_de_la_entrada(self):
        """`netxms_objeto_cmd` arma su propia cabecera: el testigo va en `$t`, no fijo.

        La lectura del objeto —el mapa y sus banderas— es una llamada más al API, así que
        lleva el mismo testigo que las demás. Si en su sitio queda un texto literal, el
        API rechaza la lectura, `--fail-with-body` la cuenta como fallo y el `apply` se
        para antes de escribir el mapa, su huella y sus banderas.
        """
        cmd = converge.netxms_objeto_cmd(self.API, 7)
        self.assertEqual(cmd[:2], ["sh", "-c"])
        self.assertIn("IFS= read -r t", cmd[2])
        self.assertIn("Authorization: Bearer $t", cmd[2])
        self.assertIn("-H @/dev/fd/3", cmd[2])
        self.assertIn("/objects/7", cmd[2])

    def test_la_lectura_de_la_configuracion_lleva_el_testigo_leido_de_la_entrada(self):
        """`netxms_configs_cmd` arma su cabecera como las demás: el testigo va en `$t`, no fijo.

        Si en su sitio queda un texto literal, el API rechaza la lectura, `--fail-with-body` la
        cuenta como fallo y el `apply` se para antes de dejar puesta la escucha de registros.
        """
        cmd = converge.netxms_configs_cmd(self.API)
        self.assertEqual(cmd[:2], ["sh", "-c"])
        self.assertIn("IFS= read -r t", cmd[2])
        self.assertIn("$t", cmd[2])
        self.assertNotIn("***", cmd[2])
        self.assertIn("-H @/dev/fd/3", cmd[2])
        self.assertIn("/server-config", cmd[2])

    def test_el_censo_pregunta_solo_por_equipos(self):
        self.assertEqual(json.loads(converge.netxms_censo_cuerpo()), {"class": ["Node"]})

    def test_el_login_va_a_su_ruta_y_el_cuerpo_lleva_usuario_y_clave(self):
        self.assertIn("/login", converge.netxms_login_cmd(self.API)[2])
        cuerpo = json.loads(converge.netxms_login_cuerpo("admin", "clave"))
        self.assertEqual(cuerpo, {"username": "admin", "password": "clave"})

    def test_las_llamadas_al_api_llevan_tope_de_tiempo(self):
        # Un servicio que escucha pero no contesta dejaría el `curl` colgado para siempre
        # y el `apply` con él: un fallo se dice en vez de esperar a ciegas.
        self.assertIn("--max-time", converge.netxms_censo_cmd(self.API)[2])
        self.assertIn("--max-time", converge.netxms_login_cmd(self.API)[2])
        self.assertIn("--connect-timeout", converge.netxms_login_cmd(self.API)[2])

    def test_un_equipo_que_apunta_a_la_maquina_de_otro_se_retira_y_se_rehace(self):
        """La dirección de gestión se deriva del vmid, y el vmid cambia al rehacer.

        Atada la identidad a la dirección, cada despliegue dejaba en la vista un equipo
        con el nombre bueno apuntando a la máquina de otro: abrir `rta6` llevaba a
        `swa2`. Se busca por nombre; si no lleva su dirección, se retira y se da de alta.
        """
        sobrante = {"id": 269, "name": "rta6", "ipAddress": {"address": "10.30.0.116"}}
        bueno_swa2 = {"id": 271, "name": "swa2", "ipAddress": {"address": "10.30.0.116"}}
        equipo = self.equipo(role="rta6", address="10.30.0.114")
        # .116 es de un equipo de ESTE laboratorio (swa2): el `rta6` que apunta ahí es
        # un resto, no un equipo ajeno.
        swa2 = self.equipo(role="swa2", address="10.30.0.116")
        detalles = [{"id": 269, "comments": "netlabs lab=b_prueba role=rta6"}]
        plan = converge.netxms_ops([equipo, swa2], [sobrante, bueno_swa2], detalles, self.API,
                                   self.SECRETS, vivas=["10.30.0.114", "10.30.0.116"])
        efectos = [op["effect"] for op in plan["ops"]]
        self.assertEqual(len(efectos), 2)
        self.assertIn("retirar rta6", efectos[0])
        self.assertIn("10.30.0.116", efectos[0])
        self.assertIn("/objects/269", plan["ops"][0]["cmd"][2])
        self.assertIn("registrar rta6 (10.30.0.114)", efectos[1])

    def test_con_el_bueno_delante_se_retiran_los_sobrantes_y_no_se_rehace(self):
        censo = [
            {"id": 269, "name": "rta6", "ipAddress": {"address": "10.30.0.120"}},
            {"id": 326, "name": "rta6", "ipAddress": {"address": "10.30.0.114"}},
            {"id": 272, "name": "swa4", "ipAddress": {"address": "10.30.0.120"}},
        ]
        detalles = [{"id": 326, "sshLogin": "admin", "sshPassword": "s3cr3t", "sshPort": 22},
                    {"id": 269, "comments": "netlabs lab=b_prueba role=rta6"}]
        plan = converge.netxms_ops([self.equipo(role="rta6", address="10.30.0.114"),
                                    self.equipo(role="swa4", address="10.30.0.120")],
                                   censo, detalles, self.API, self.SECRETS,
                                   vivas=["10.30.0.114", "10.30.0.120"])
        self.assertEqual([op["effect"][:7] for op in plan["ops"]], ["retirar"])
        self.assertIn("/objects/269", plan["ops"][0]["cmd"][2])

    def test_el_equipo_de_otro_laboratorio_con_el_mismo_nombre_no_se_toca(self):
        """Dos laboratorios pueden tener un `rte1` cada uno: si su dirección es de una
        máquina viva y no es de este laboratorio, el equipo es del otro y se deja."""
        ajeno = {"id": 500, "name": "rte1", "ipAddress": {"address": "10.30.0.140"}}
        plan = converge.netxms_ops([self.equipo()], [ajeno], [], self.API, self.SECRETS,
                                   vivas=["10.30.0.140"])
        self.assertEqual(len(plan["ops"]), 1)
        self.assertIn("registrar rte1 (10.30.0.101)", plan["ops"][0]["effect"])

    def test_las_retiradas_van_antes_que_las_altas(self):
        """Un equipo viejo puede estar ocupando la dirección del que hay que dar de alta.

        El API contesta 409 si la dirección ya es de otro equipo, y las retiradas se
        descubren al recorrer los equipos: en un solo recorrido, la del último llegaba
        después del alta del primero y el apply se paraba a medias.
        """
        censo = [
            {"id": 234, "name": "swa1", "ipAddress": {"address": "10.30.0.107"}},
            {"id": 208, "name": "swc1", "ipAddress": {"address": "10.30.0.109"}},
        ]
        nodes = [self.equipo(role="swc1", address="10.30.0.107"),
                 self.equipo(role="swa1", address="10.30.0.115")]
        plan = converge.netxms_ops(nodes, censo,
                                   [{"id": 234, "comments": "netlabs lab=b_prueba role=swa1"}],
                                   self.API, self.SECRETS,
                                   vivas=["10.30.0.107", "10.30.0.109", "10.30.0.115"])
        efectos = [op["effect"].split()[0] for op in plan["ops"]]
        self.assertEqual(efectos, ["retirar", "registrar", "registrar"])
        self.assertIn("/objects/234", plan["ops"][0]["cmd"][2])

    def test_un_resto_propio_que_apunta_a_un_puesto_del_laboratorio_se_retira(self):
        """La dirección de un puesto es de este laboratorio, aunque el puesto no se registre.

        Demuestra que la retirada no depende de que la dirección sea la de un equipo de red
        declarado: un puesto no se registra y no está en los equipos, así que lo único que
        demuestra que ese `rte1` viejo apuntaba a una máquina de aquí es la lista de
        direcciones de los invitados de este laboratorio. Sin ella, el registro no se
        retira —está vivo, y vivo y ajeno no es un resto— y el equipo se quedaría con la
        dirección de la máquina equivocada.
        """
        resto = {"id": 411, "name": "rte1", "ipAddress": {"address": "10.30.0.150"}}
        plan = converge.netxms_ops([self.equipo()], [resto],
                                   [{"id": 411, "comments": "netlabs lab=b_prueba role=rte1"}],
                                   self.API, self.SECRETS,
                                   vivas=["10.30.0.101", "10.30.0.150"],
                                   propias=["10.30.0.150"])
        self.assertEqual([op["effect"].split()[0] for op in plan["ops"]],
                         ["retirar", "registrar"])
        self.assertIn("/objects/411", plan["ops"][0]["cmd"][2])
        self.assertIn("registrar rte1 (10.30.0.101)", plan["ops"][1]["effect"])
        self.assertEqual(plan["pendientes"], [])

    def test_un_resto_con_nuestra_marca_y_una_direccion_de_nadie_se_retira(self):
        """Con la marca, un registro que apunta a una dirección vacía es un resto nuestro.

        Es el caso del equipo que el plano movió de red: queda el registro viejo, con el
        mismo nombre, apuntando a una dirección que ya no tiene ninguna máquina. Antes se
        dejaba —«no consta que sea suyo»— y la vista enseñaba dos equipos con el mismo
        nombre, uno de ellos en rojo y sin aparato detrás. La marca dice quién lo puso y
        la dirección vacía dice que ya no representa a nadie: se retira.
        """
        resto = {"id": 700, "name": "rte1", "ipAddress": {"address": "10.30.0.107"}}
        plan = converge.netxms_ops([self.equipo()], [resto],
                                   [{"id": 700, "comments": "netlabs lab=b_prueba role=rte1"}],
                                   self.API, self.SECRETS,
                                   vivas=["10.30.0.101"])
        self.assertEqual([op["effect"].split()[0] for op in plan["ops"]],
                         ["retirar", "registrar"])
        self.assertIn("/objects/700", plan["ops"][0]["cmd"][2])
        self.assertEqual(plan["pendientes"], [])

    def test_un_resto_que_no_consta_de_este_laboratorio_no_se_borra(self):
        """Compartir nombre y que la dirección no sea de nadie no demuestra propiedad.

        Demuestra que el histórico de otro laboratorio —un `rte1` homónimo cuyo invitado
        ya se destruyó, así que su dirección no la tiene hoy nadie— no se retira al
        aplicar éste: se dice, y lo retira una persona si resulta ser un resto.
        """
        resto = {"id": 300, "name": "rte1", "ipAddress": {"address": "10.30.0.140"}}
        plan = converge.netxms_ops([self.equipo()], [resto], [], self.API, self.SECRETS,
                                   vivas=[])
        self.assertEqual(len(plan["ops"]), 1)
        self.assertIn("/objects", plan["ops"][0]["cmd"][2])
        self.assertNotIn("DELETE", plan["ops"][0]["cmd"][2])
        self.assertEqual(len(plan["pendientes"]), 1)
        self.assertIn("10.30.0.140", plan["pendientes"][0])
        self.assertIn("no se retira", plan["pendientes"][0])

    def test_un_resto_sin_la_marca_no_se_borra_aunque_la_direccion_sea_de_aqui(self):
        """La dirección de hoy no demuestra quién creó el registro: manda la marca.

        Demuestra el caso que se lleva el histórico de otro laboratorio: el asignador
        reutiliza un vmid y su dirección para un puesto de éste, y el `rte1` del otro cae
        dentro de lo que parece de aquí. Sin la marca en su ficha no se retira; se dice.
        """
        resto = {"id": 500, "name": "rte1", "ipAddress": {"address": "10.30.0.150"}}
        plan = converge.netxms_ops([self.equipo()], [resto],
                                   [{"id": 500, "comments": "netlabs lab=otro role=rte1"}],
                                   self.API, self.SECRETS,
                                   vivas=["10.30.0.101", "10.30.0.150"],
                                   propias=["10.30.0.150"])
        efectos = [op["effect"] for op in plan["ops"]]
        self.assertEqual(len(efectos), 1)
        self.assertIn("registrar rte1", efectos[0])
        self.assertEqual(len(plan["pendientes"]), 1)
        self.assertIn("no lleva la marca", plan["pendientes"][0])

    def test_la_direccion_que_ocupa_otro_equipo_para_el_alta(self):
        """El API contesta 409 si la dirección ya es de otro: el alta no se finge.

        Demuestra que un objeto con otra máquina en la dirección del alta se dice con
        su nombre y su identificador y el plan termina en error, no en una nota: sin el
        alta, el equipo no queda en la vista y `apply` no puede anunciar el laboratorio
        como desplegado. La retirada del plan sí libera la dirección (ver
        `test_las_retiradas_van_antes_que_las_altas`).
        """
        ocupante = {"id": 77, "name": "maquina-suelta", "ipAddress": {"address": "10.30.0.101"}}
        with self.assertRaisesRegex(LabError, "409"):
            converge.netxms_ops([self.equipo()], [ocupante], [], self.API, self.SECRETS,
                                vivas=["10.30.0.101"])

    def test_las_fichas_se_piden_por_los_equipos_y_por_sus_homonimos(self):
        # La búsqueda devuelve resúmenes sin credenciales: la ficha hay que pedirla, y se
        # pide de una vez por los equipos que ya están con su dirección —su estado— y por
        # los homónimos que apuntan a otra —su marca de propiedad, sin la cual un resto no
        # se puede retirar—. La de un nombre que no es de este laboratorio no se pide:
        # leer la de todos para escribir uno sería leer de más.
        encontrados = [
            {"id": 7, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}},  # de este
            {"id": 9, "name": "rte1", "ipAddress": {"address": "10.30.0.108"}},  # homónimo
            {"id": 5, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}},  # de este
            {"id": 4, "name": "swx9", "ipAddress": {"address": "10.30.0.199"}},  # de nadie
        ]
        ids = converge.netxms_ids([self.equipo()], encontrados)
        self.assertEqual(ids, [5, 7, 9])
        self.assertEqual(json.loads(converge.netxms_fichas_cuerpo(ids)), {"ids": [5, 7, 9]})


class LasFichasSePidenPorTandas(unittest.TestCase):
    """La lectura de fichas cabe en lo que el API admite por petición.

    Demuestra que un sitio con más objetos que el tope no deja al motor sin las fichas: los
    identificadores se parten en tandas de como mucho 500 —lo que `/objects/details` admite
    de una vez (ADR 0003)— sin perder ni reordenar ninguno, y cada tanda se pide en su
    propia petición. Sin esto, un laboratorio pequeño fallaba en un sitio grande, porque la
    marca de cada subred se lee de su ficha y la lectura entera se caía con ella.
    """

    def test_parte_en_tandas_del_tope_y_no_pierde_ninguno(self):
        ids = list(range(1, 1202))
        tandas = converge.netxms_fichas_tandas(ids)
        self.assertEqual([len(tanda) for tanda in tandas], [500, 500, 201])
        self.assertEqual([numero for tanda in tandas for numero in tanda], ids)
        for tanda in tandas:
            self.assertLessEqual(len(json.loads(converge.netxms_fichas_cuerpo(tanda))["ids"]), 500)

    def test_pasarse_del_tope_por_uno_ya_es_otra_tanda(self):
        """501 identificadores son dos tandas: el tope es 500, no «hasta 501»."""
        tandas = converge.netxms_fichas_tandas(list(range(1, 502)))
        self.assertEqual([len(tanda) for tanda in tandas], [500, 1])

    def test_sin_nada_que_leer_no_hay_ninguna_peticion(self):
        """La lista vacía da cero tandas: sin objetos no se gasta ni una llamada al API."""
        self.assertEqual(converge.netxms_fichas_tandas([]), [])
        self.assertEqual(converge.netxms_fichas_tandas(None), [])

    def test_un_identificador_repetido_se_pide_una_vez(self):
        """El mismo objeto nombrado dos veces no gasta dos sitios de la tanda."""
        self.assertEqual(converge.netxms_fichas_tandas([9, 5, 9, "5"]), [[9, 5]])


# Un `curl` de mentira recibe el fichero de salida en `-o`, igual que el de verdad, y hace
# con él lo que diga `cuerpo`; `estado` imita el código de salida de `--fail-with-body`.
# Se define aquí porque no es de un caso: lo usan la descarga que falla y la que funciona.
CURL_DE_MENTIRA = (
    "#!/bin/sh\n"
    "while [ $# -gt 0 ]; do\n"
    "  if [ \"$1\" = -o ]; then shift; salida=$1; fi\n"
    "  shift\n"
    "done\n"
    "{cuerpo}\n"
    "exit {estado}\n"
)


class ElIconoQueLaVistaDibuja(unittest.TestCase):
    """La imagen con la que la vista dibuja cada equipo, y de dónde sale ese dato.

    Un servidor y un puesto de trabajo son los dos un `Node` de Linux y no tienen ninguna
    capacidad SNMP que los separe, así que la vista, por sí sola, les pone el mismo dibujo
    genérico; un router y un switch sí se separan porque sus capacidades son distintas. El
    motor fija la imagen del objeto según el **tipo** del rol —no una lista de equipos de un
    laboratorio— y la corrige con un `PATCH` en uno que ya estaba registrado sin ella. Es
    capa pura: se prueba con un censo inventado, sin servicio.
    """

    API = "http://127.0.0.1:8000/v1"
    SECRETS = {"routeros_clave": "s3cr3t", "linux_clave": "l1nux"}

    def equipo(self, rol, tipo, direccion):
        return {
            "role": rol, "name": rol, "type": tipo,
            "description": f"netlabs lab=b_prueba role={rol}",
            "interfaces": [{"index": 0, "network": "ny", "address": direccion}],
            "configure": {},
        }

    def test_un_servidor_y_un_puesto_llevan_imagenes_distintas(self):
        # El problema de origen: los dos son `Node` de Linux y la vista les daba el mismo
        # dibujo. El tipo del rol los separa.
        servidor = converge.netxms_icono_de({"type": "server"})
        puesto = converge.netxms_icono_de({"type": "workstation"})
        self.assertNotEqual(servidor, puesto)

    def test_cada_tipo_del_vocabulario_saca_su_imagen(self):
        # Router y switch ya salían distintos por sus capacidades; los cuatro tipos del
        # vocabulario de topología tienen, además, una imagen propia y declarada.
        router = converge.netxms_icono_de({"type": "router"})
        switch = converge.netxms_icono_de({"type": "switch"})
        servidor = converge.netxms_icono_de({"type": "server"})
        puesto = converge.netxms_icono_de({"type": "workstation"})
        self.assertEqual(len({router, switch, servidor, puesto}), 4)

    def test_el_cortafuegos_lleva_su_dibujo_cuando_la_biblioteca_lo_tiene(self):
        # La biblioteca de la vista no trae dibujo de cortafuegos: el motor lo pone y usa
        # el identificador que la vista le devuelve, que es suyo y no se supone.
        biblioteca = [{"guid": "11111111-2222-3333-4444-555555555555",
                       "name": converge.NETXMS_ICONO_CORTAFUEGOS},
                      {"guid": "99999999-8888-7777-6666-555555555555", "name": "Router"}]
        self.assertEqual(converge.netxms_icono_de({"type": "firewall"}, biblioteca),
                         "11111111-2222-3333-4444-555555555555")
        # Sin el dibujo en la biblioteca sigue saliendo el del router: mejor eso que nada.
        self.assertEqual(converge.netxms_icono_de({"type": "firewall"}, []),
                         converge.netxms_icono_de({"type": "router"}))

    def test_la_llamada_a_la_biblioteca_cierra_el_heredoc(self):
        """El testigo va por el descriptor y el heredoc se cierra: si no, no hay cabecera.

        Ya pasó: sin la línea `EOF` el `curl` se comía el resto del guion y la lectura
        volvía vacía —y el motor ponía el dibujo del router creyendo que no había—.
        """
        for guion in (converge.netxms_biblioteca_cmd("http://x")[2],
                      converge.netxms_biblioteca_poner_cmd("http://x")[2]):
            lineas = guion.splitlines()
            self.assertEqual(lineas[0].lstrip("'"), "IFS= read -r t; exec 3<<EOF")
            self.assertEqual(lineas[2], "EOF", lineas)
            self.assertIn("$t", lineas[1])

    def test_el_png_se_decodifica_sin_un_caracter_de_mas(self):
        """`printf '%ss'` añadía una `s` al base64 y `base64 -d` se quejaba.

        Demuestra que el guion decodifica el dibujo tal cual: se ejecuta la orden del
        guion —sin su redirección— y los bytes que salen son los del PNG del repositorio.
        Con el `%ss` sobrante, `base64 -d` devuelve error aunque deje el fichero escrito,
        y el error engañoso aparece justo en la ejecución que se mira sin censura.
        """
        # El guion viaja entrecomillado para `sh -c`; la orden se lee ya deshecha.
        guion = shlex.split(converge.netxms_biblioteca_poner_cmd("http://x")[2])[0]
        self.assertNotIn("%ss", guion)
        orden = next(l for l in guion.splitlines() if l.startswith("printf "))
        salida = subprocess.run(["sh", "-c", orden.split(">")[0]],
                                capture_output=True, check=True).stdout
        self.assertEqual(salida, converge.NETXMS_ACTIVO_CORTAFUEGOS.read_bytes())
        # Y si la decodificación falla, no se sube nada: un PNG a medias en la
        # biblioteca es peor que no tenerlo.
        self.assertIn("exit 1", guion, "un fallo al decodificar tiene que parar la subida")
        # Y el mensaje dice qué comprobar y cómo reintentar: un paso que no puede
        # cumplirse para y explica qué falta, no sólo que algo falló.
        # Se mira el aviso de la rama de fallo, no el guion entero: `base64` y `/tmp`
        # también aparecen en las órdenes que decodifican y suben, así que buscarlos
        # por todo el guion pasaría aunque el aviso se quedara sin decir qué arreglar.
        aviso = re.search(r"echo '([^']*)' >&2", guion)
        if aviso is None:
            self.fail("el fallo al decodificar no dice qué comprobar")
        for termino in ("base64", "/tmp", "vuelve a lanzar"):
            self.assertIn(termino, aviso.group(1))

    def test_el_dibujo_del_cortafuegos_se_pone_una_sola_vez(self):
        # Idempotencia: si ya está y es el mismo dibujo, no se toca.
        self.assertTrue(converge.netxms_biblioteca_ops([])["escribir"])
        guardada = [{"guid": "x", "name": converge.NETXMS_ICONO_CORTAFUEGOS}]
        self.assertFalse(converge.netxms_biblioteca_ops(guardada)["escribir"])
        self.assertFalse(converge.netxms_biblioteca_ops(
            guardada, converge.netxms_biblioteca_huella())["escribir"])
        # Y el activo que se sube es un PNG de verdad, no un fichero vacío o truncado.
        datos = converge.NETXMS_ACTIVO_CORTAFUEGOS.read_bytes()
        self.assertTrue(datos.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(datos), 100)

    def test_el_dibujo_guardado_que_no_es_el_del_repositorio_se_sustituye(self):
        """Cambiar el PNG llega a la vista sin retirar la imagen que otros equipos usan.

        La sustitución es **en su sitio** (`PUT /image-library/{guid}`): la biblioteca es
        de toda la instalación y un equipo de otro laboratorio lleva ese identificador en
        su `mapImage`. Retirarla y volver a subirla —un segundo alta con el mismo nombre
        contesta 500— le daba otro identificador y lo dejaba mirando a un dibujo que ya no
        existía hasta que volviera a pasar por el motor.
        """
        guardada = [{"guid": "x", "name": converge.NETXMS_ICONO_CORTAFUEGOS}]
        plan = converge.netxms_biblioteca_ops(guardada, "0" * 64)
        self.assertTrue(plan["escribir"])
        self.assertIn("sustituir", plan["effect"])
        # La imagen se sobrescribe por el identificador que ya tiene, y ese se conserva.
        self.assertEqual(plan["sustituir"], "x")
        self.assertEqual(converge.netxms_biblioteca_ops([])["sustituir"], "")
        puesta = " ".join(converge.netxms_biblioteca_poner_cmd("https://api", "x"))
        self.assertIn("-X PUT", puesta)
        self.assertIn("/image-library/x'", puesta)
        self.assertNotIn("-X DELETE", puesta)
        # Sin identificador no hay nada que sustituir: es un alta con su nombre.
        alta = " ".join(converge.netxms_biblioteca_poner_cmd("https://api"))
        self.assertIn("-X POST", alta)
        self.assertIn("?name=", alta)
        # La huella no se inventa: si no se pudo leer, se mantiene lo que ya se sabía.
        self.assertFalse(converge.netxms_biblioteca_ops(guardada, "")["escribir"])
        self.assertFalse(converge.netxms_biblioteca_ops(guardada, None)["escribir"])

    def _huella_con_un_curl_de_mentira(self, guion_curl: str) -> str:
        """Ejecuta el guion de la huella con un `curl` que hace lo que diga `guion_curl`.

        El de verdad no se puede provocar aquí: no hay servicio al que pedirle un 403.
        """
        with tempfile.TemporaryDirectory() as caja:
            falso = pathlib.Path(caja, "curl")
            falso.write_text(guion_curl)
            falso.chmod(0o755)
            guion = shlex.split(
                converge.netxms_biblioteca_huella_cmd("http://x", "bbb")[2])[0]
            salida = subprocess.run(["sh", "-c", guion], input=b"testigo\n",
                                    capture_output=True,
                                    env={"PATH": f"{caja}:/usr/bin:/bin"})
        return salida.stdout.decode().strip()

    def test_una_descarga_fallida_no_produce_huella(self):
        """Un 403 no puede llegar al plan como «el dibujo guardado no es el mío».

        Con la tubería directa de antes, el cuerpo del error pasaba por `sha256sum` y
        devolvía una huella que no era la del fichero: el plan mandaba sustituir el
        dibujo en cada pasada. Ahora la descarga se mira antes de calcular nada, y sin
        descarga la huella queda vacía —y con la huella vacía no se toca nada—.
        """
        guion = CURL_DE_MENTIRA.format(
            cuerpo="printf '%s' '403 Forbidden' > \"$salida\"", estado=22)
        self.assertEqual(self._huella_con_un_curl_de_mentira(guion), "")
        plan = converge.netxms_biblioteca_ops(
            [{"guid": "x", "name": converge.NETXMS_ICONO_CORTAFUEGOS}], "")
        self.assertFalse(plan["escribir"])
        self.assertEqual(plan["sustituir"], "")

    def test_una_descarga_buena_da_la_huella_del_dibujo(self):
        """Con la descarga entera, la huella es la del PNG del repositorio, byte a byte.

        Es la otra mitad de la prueba anterior: si el guion se quedara sin leer nada, una
        huella vacía también la dejaría pasar, y significaría que nunca se compara el
        dibujo guardado con el del repositorio.
        """
        guion = CURL_DE_MENTIRA.format(
            cuerpo=(f"cat {shlex.quote(str(converge.NETXMS_ACTIVO_CORTAFUEGOS))} "
                    "> \"$salida\""), estado=0)
        self.assertEqual(self._huella_con_un_curl_de_mentira(guion),
                         converge.netxms_biblioteca_huella())

    def test_la_imagen_guardada_se_busca_por_su_nombre_y_se_sustituye_por_su_guid(self):
        biblioteca = [{"guid": "aaa", "name": "Router"},
                      {"guid": "bbb", "name": converge.NETXMS_ICONO_CORTAFUEGOS}]
        self.assertEqual(converge.netxms_biblioteca_guid(biblioteca), "bbb")
        self.assertEqual(converge.netxms_biblioteca_guid(biblioteca[:1]), "")
        guion = " ".join(converge.netxms_biblioteca_huella_cmd("https://api", "bbb"))
        self.assertIn("/image-library/bbb/data", guion)
        self.assertIn("sha256sum", guion)

    def test_un_tipo_desconocido_cae_en_la_imagen_por_defecto(self):
        # Un rol de un tipo que hoy no existe no puede dejar al equipo sin dibujar: cae en
        # el nodo genérico, que es la imagen que la vista da a lo que no reconoce.
        self.assertEqual(converge.netxms_icono_de({"type": "inventado"}),
                         converge.NETXMS_ICONO_POR_DEFECTO)

    def test_el_alta_lleva_la_imagen_del_tipo(self):
        # La imagen va en el cuerpo del alta: es una propiedad del objeto, que es de donde
        # la vista la lee, no del mapa.
        plan = converge.netxms_ops([self.equipo("svs1", "server", "10.20.66.10/24")],
                                   [], [], self.API, self.SECRETS)
        cuerpo = json.loads(plan["ops"][0]["cuerpo"])
        self.assertEqual(cuerpo["mapImage"], converge.netxms_icono_de({"type": "server"}))
        self.assertNotEqual(cuerpo["mapImage"],
                            converge.netxms_icono_de({"type": "workstation"}))

    def test_un_equipo_ya_registrado_sin_imagen_se_corrige(self):
        # Un servidor registrado antes de que el motor fijara la imagen sigue saliendo con
        # el dibujo genérico. Su terminal está bien, así que la corrección no puede colgar
        # de las credenciales: es un `PATCH` del objeto, aparte.
        encontrados = [{"id": 494, "name": "svs1", "ipAddress": {"address": "10.20.66.10"}}]
        detalles = [{"id": 494, "comments": "netlabs lab=b_prueba role=svs1",
                     "sshLogin": "root", "sshPassword": "l1nux", "sshPort": 22,
                     "mapImage": "00000000-0000-0000-0000-000000000000"}]
        plan = converge.netxms_ops([self.equipo("svs1", "server", "10.20.66.10/24")],
                                   encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual(plan["pendientes"], [])
        self.assertEqual(len(plan["ops"]), 1)
        op = plan["ops"][0]
        self.assertEqual(op["cmd"], converge.netxms_imagen_cmd(self.API, 494))
        self.assertIn(f"{self.API}/objects/494", op["cmd"][2])
        self.assertEqual(json.loads(op["cuerpo"]),
                         {"mapImage": converge.netxms_icono_de({"type": "server"})})

    def test_un_equipo_que_ya_lleva_su_imagen_no_escribe(self):
        # Idempotencia: con la imagen ya puesta, el segundo `apply` no escribe. La ficha
        # lleva la marca de este laboratorio —si no, el equipo no constaría como suyo y el
        # motor ni lo miraría—.
        encontrados = [{"id": 7, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}}]
        detalles = [{"id": 7, "comments": "netlabs lab=b_prueba role=rte1",
                     "sshLogin": "admin", "sshPassword": "s3cr3t", "sshPort": 22,
                     "mapImage": converge.netxms_icono_de({"type": "router"})}]
        plan = converge.netxms_ops([self.equipo("rte1", "router", "10.30.0.101")],
                                   encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual(plan["ops"], [])
        self.assertEqual(plan["pendientes"], [])

    def test_a_un_equipo_sin_la_marca_no_se_le_cambia_la_imagen(self):
        # La marca del comentario es la prueba de propiedad, la misma que gobierna el
        # borrado: un objeto con el nombre y la dirección de un equipo pero sin la marca no
        # consta que sea de este laboratorio, así que no se le toca ni el dibujo.
        encontrados = [{"id": 494, "name": "svs1", "ipAddress": {"address": "10.20.66.10"}}]
        detalles = [{"id": 494, "sshLogin": "root", "sshPassword": "l1nux", "sshPort": 22,
                     "mapImage": "00000000-0000-0000-0000-000000000000"}]
        plan = converge.netxms_ops([self.equipo("svs1", "server", "10.20.66.10/24")],
                                   encontrados, detalles, self.API, self.SECRETS)
        self.assertEqual(plan["ops"], [])

    def test_un_equipo_que_se_rehace_recibe_su_imagen_en_el_alta(self):
        # Un nodo final con otras credenciales se retira y se vuelve a dar de alta: la
        # imagen la recibe el objeto nuevo, en el cuerpo del alta, y no se intenta corregir
        # —un `PATCH`— el que se va a borrar.
        encontrados = [{"id": 494, "name": "svs1", "ipAddress": {"address": "10.20.66.10"}}]
        detalles = [{"id": 494, "comments": "netlabs lab=b_prueba role=svs1",
                     "sshLogin": "", "sshPassword": "", "sshPort": 22}]
        plan = converge.netxms_ops([self.equipo("svs1", "server", "10.20.66.10/24")],
                                   encontrados, detalles, self.API, self.SECRETS)
        efectos = [o["effect"].split()[0] for o in plan["ops"]]
        self.assertEqual(efectos, ["rehacer", "registrar"])
        self.assertEqual(json.loads(plan["ops"][1]["cuerpo"])["mapImage"],
                         converge.netxms_icono_de({"type": "server"}))


class ElMapaAtaCadaCableASuInterfaz(unittest.TestCase):
    """El otro extremo del cable: la interfaz por la que sale cada punta.

    El censo de la vista no dice de quién es cada interfaz —no trae el padre—, pero la ficha
    de un equipo trae la lista de sus hijos, que son justo sus interfaces, y el censo de
    interfaces dice el nombre de cada número. Cruzando las dos lecturas que ya se hacían, el
    puerto `p3` del plano queda atado a la `ether3` del equipo y no a un cable anónimo.
    """

    NODOS = [
        {"role": "rta1", "name": "rta1", "mgmt_address": "10.30.0.101"},
        {"role": "swc1", "name": "swc1", "mgmt_address": "10.30.0.102"},
        {"role": "rta9", "name": "rta9", "mgmt_address": "10.30.0.109"},  # no está en la vista
    ]
    CENSO = [
        {"id": 420, "name": "rta1", "ipAddress": {"address": "10.30.0.101"}},
        {"id": 421, "name": "swc1", "ipAddress": {"address": "10.30.0.102"}},
    ]
    FICHAS = [
        {"id": 420, "class": "Node", "children": [436, 437, 438]},
        {"id": 421, "class": "Node", "children": [501, 502]},
    ]
    INTERFACES = [
        {"id": 436, "class": "Interface", "name": "lo"},
        {"id": 437, "class": "Interface", "name": "ether1"},
        {"id": 438, "class": "Interface", "name": "ether2"},
        {"id": 501, "class": "Interface", "name": "ether1"},
        {"id": 502, "class": "Interface", "name": "ether2"},
        {"id": 999, "class": "Interface", "name": "ether9"},  # de otro laboratorio
    ]

    def test_cada_equipo_se_queda_con_sus_interfaces_y_no_con_las_de_otro(self):
        atadas = converge.netxms_interfaces_de(self.NODOS, self.CENSO, self.FICHAS,
                                               self.INTERFACES)
        self.assertEqual(atadas, {
            "rta1": {"ether1": 437, "ether2": 438, "lo": 436},
            "swc1": {"ether1": 501, "ether2": 502},
        })

    def test_un_equipo_que_no_esta_en_la_vista_no_ata_nada(self):
        # Y no se le cuelga la interfaz de otro: `ether9` no es de nadie de este laboratorio.
        atadas = converge.netxms_interfaces_de(self.NODOS, self.CENSO, self.FICHAS,
                                               self.INTERFACES)
        self.assertNotIn("rta9", atadas)
        self.assertNotIn(999, [n for nombres in atadas.values() for n in nombres.values()])

    def test_sin_las_dos_lecturas_no_se_ata_nada_y_el_mapa_se_dibuja_igual(self):
        self.assertEqual(converge.netxms_interfaces_de(self.NODOS, self.CENSO, [], []), {})
        self.assertEqual(json.loads(converge.netxms_interfaces_cuerpo()),
                         {"class": ["Interface"]})
        self.assertIn("/objects/search", converge.netxms_interfaces_cmd("http://x/v1")[2])


class LasBocasCableadasSeEsperanArriba(unittest.TestCase):
    """El estado esperado de una boca es lo que la vista aprendió al descubrirla.

    En un despliegue la descubre a medio arrancar, así que la boca del invitado de enfrente
    entra como «esperada abajo»; cuando el cable sube de verdad, la vista lo cuenta como
    cambio inesperado y pinta el equipo entero en crítico. El laboratorio ya dice qué bocas
    lleva cableadas, así que el motor se lo dice a la vista en vez de dejarlo al azar del
    momento en que cada invitado arranque.
    """

    NODOS = [
        {"role": "rta1", "name": "rta1", "type": "router", "model": "hEX",
         "mgmt_address": "10.30.0.101"},
        {"role": "wsp1", "name": "wsp1", "type": "workstation", "mgmt_address": "10.30.0.102",
         "configure": {"agente": {"enabled": True}}},
    ]
    CENSO = [
        {"id": 420, "name": "rta1", "ipAddress": {"address": "10.30.0.101"}},
        {"id": 421, "name": "wsp1", "ipAddress": {"address": "10.30.0.102"}},
    ]
    FICHAS = [
        {"id": 420, "class": "Node", "children": [436, 437, 438]},
        {"id": 421, "class": "Node", "children": [501, 502]},
    ]
    INTERFACES = [
        {"id": 436, "class": "Interface", "name": "ether1"},
        {"id": 437, "class": "Interface", "name": "ether2"},
        {"id": 438, "class": "Interface", "name": "ether8"},
        {"id": 501, "class": "Interface", "name": "lo"},
        {"id": 502, "class": "Interface", "name": "eth0"},
    ]

    def test_solo_las_bocas_que_un_cable_declara(self):
        lab = {"cables": [
            "rta1:ether2 -> wsp1:1",
        ]}
        bocas = converge.netxms_bocas_de(lab, self.NODOS, self.CENSO, self.FICHAS,
                                         self.INTERFACES)
        # La `ether2` del router y la `eth0` del invitado Linux —cableada como `p1`—,
        # y ni la `ether1`, ni la `ether8` de gestión, ni la `lo`: ningún cable las toca.
        self.assertEqual(bocas, [437, 502])

    def test_el_modelo_lo_dice_el_laboratorio_y_la_direccion_el_plan(self):
        """El nodo del plan no trae modelo y el del YAML no trae dirección: se juntan.

        Medido en `j`: con sólo el nodo del plan no se resolvía ni una boca de RouterOS —la
        boca se llamaba `etherether1`— y sólo salían las cinco de los invitados Linux.
        """
        lab = {"por_defecto": {"router": {"model": "hEX"}}, "nodes": [
            {"role": "rta1", "name": "rta1", "type": "router"},
            {"role": "wsp1", "name": "wsp1", "type": "workstation"},
        ], "cables": [
            "rta1:ether2 -> wsp1:1",
        ]}
        del_plan = [{k: v for k, v in n.items() if k != "model"} for n in self.NODOS]
        bocas = converge.netxms_bocas_de(lab, del_plan, self.CENSO, self.FICHAS,
                                         self.INTERFACES)
        self.assertEqual(bocas, [437, 502])

    def test_sin_enlaces_no_hay_bocas_que_esperar(self):
        self.assertEqual(converge.netxms_bocas_de({"cables": []}, self.NODOS, self.CENSO,
                                                  self.FICHAS, self.INTERFACES), [])

    def test_el_guion_escribe_solo_la_diferencia_y_lo_declara(self):
        guion = converge.netxms_boca_espera_cmd("http://127.0.0.1:8000/v1", [437, 502])[2]
        self.assertIn("for id in 437 502", guion)
        self.assertIn('"expectedState":0', guion)
        # `[ "$ahora" = "0" ] && continue` no: se salta la que ya está bien sin escribirla.
        self.assertIn('[ "$ahora" != "0" ]', guion)
        # Y lo que de verdad escribió se dice, que es lo que hace que el segundo apply calle.
        self.assertIn("CAMBIO:1", guion)

    def test_el_guion_para_cuando_una_peticion_falla(self):
        """Una lectura o una escritura que falla no puede terminar en `CAMBIO:1`.

        El guion se ejecutaba hasta el final aunque el `PATCH` devolviera 403, y `apply`
        informaba la boca como actualizada: la tubería del `GET` escondía su fallo y
        `cambio=1` no esperaba a la escritura. Ahora la lectura se recoge primero —su
        código de salida es el del `curl`— y la marca va después del `PATCH` que respondió.
        """
        guion = converge.netxms_boca_espera_cmd("http://x/v1", [437])[2]
        self.assertLess(guion.index("-X PATCH"), guion.index("cambio=1"))
        self.assertLess(guion.index("respuesta=$(curl"), guion.index("ahora=$("))
        # Una lectura que no trae el estado, o una escritura rechazada, paran el guion.
        self.assertIn("exit 1", guion)
        self.assertIn("la lectura no trae su estado esperado", guion)
        self.assertIn("no se pudo escribir su estado esperado", guion)

    def test_una_boca_que_la_vista_aun_no_descubrio_se_nombra(self):
        """Una punta sin interfaz no se pierde: se nombra para esperarla con tope.

        La vista descubre las interfaces después de dar de alta el equipo, y una boca que
        aparece entre dos lecturas se quedaba fuera del mapa en silencio: el `apply`
        terminaba en verde con esa boca sin su estado esperado.
        """
        fichas = [{"id": 420, "class": "Node", "children": [436, 438]},
                  {"id": 421, "class": "Node", "children": [501]}]
        lab = {"cables": [
            "rta1:ether2 -> wsp1:1",
        ]}
        self.assertEqual(converge.netxms_bocas_de(lab, self.NODOS, self.CENSO, fichas,
                                                  self.INTERFACES), [])
        self.assertEqual(converge.netxms_bocas_pendientes_de(lab, self.NODOS, self.CENSO,
                                                             fichas, self.INTERFACES),
                         ["rta1:ether2", "wsp1:p1"])

    def test_sin_puntas_pendientes_la_espera_no_tiene_nada_que_nombrar(self):
        lab = {"cables": [
            "rta1:ether2 -> wsp1:1",
        ]}
        self.assertEqual(converge.netxms_bocas_pendientes_de(lab, self.NODOS, self.CENSO,
                                                             self.FICHAS, self.INTERFACES), [])

    def test_un_equipo_que_la_vista_no_mira_no_es_una_boca_pendiente(self):
        """La boca de un equipo sin dirección de observación no la espera nadie.

        La vista sólo mira los equipos que el plan le da con dirección; esperar la boca de
        otro sería esperar para siempre a una interfaz que nadie va a descubrir.
        """
        lab = {"cables": [
            "rta1:ether2 -> wsp1:1",
        ]}
        sin_wsp = [n for n in self.NODOS if n["role"] != "wsp1"]
        self.assertEqual(converge.netxms_bocas_pendientes_de(lab, sin_wsp, self.CENSO,
                                                             self.FICHAS, self.INTERFACES), [])

    def test_la_boca_de_un_invitado_sin_agente_no_se_espera(self):
        """Sin agente, la vista no publica las bocas de un invitado Linux: nunca llegarían.

        Esperarlas hacía fallar un `apply` correcto por una interfaz que nadie va a
        descubrir —un nodo que sólo se mira por ICMP—, que es confundir «no la veo todavía»
        con «no la va a ver nadie».
        """
        lab = {"cables": [
            "rta1:ether2 -> wsp1:1",
        ]}
        sin_agente = [{**n, "configure": {}} for n in self.NODOS]
        fichas = [{"id": 420, "class": "Node", "children": [436, 438]},
                  {"id": 421, "class": "Node", "children": []}]
        self.assertEqual(converge.netxms_bocas_pendientes_de(lab, sin_agente, self.CENSO,
                                                             fichas, self.INTERFACES),
                         ["rta1:ether2"])

    def test_sin_bocas_no_se_entra_siquiera(self):
        self.assertEqual(converge.netxms_boca_espera_cmd("http://x/v1", [])[2], ":")


class ElContrasteDeLaTopologiaDeCapa2(unittest.TestCase):
    """La capa 2 que la vista descubre por el puente, contra los cables que declara el plano.

    Demuestra el juicio: la vista **no inventa enlaces** —los aprende de la tabla de reenvío
    del puente—, así que un enlace que ve y el plano no declara es del plano la falta; y un
    cable que el plano declara y la vista no ve **sólo la delata cuando sus dos puntas son
    equipos que la vista sondea**, porque un nodo final sólo aparece en el puente cuando habla.
    """

    NODOS = [
        {"role": "rta1", "name": "rta1", "type": "router", "mgmt_address": "10.30.0.101",
         "configure": {"snmp": {"enabled": True}}},
        {"role": "swc1", "name": "swc1", "type": "switch", "mgmt_address": "10.30.0.102",
         "configure": {"snmp": {"enabled": True}}},
        {"role": "wsp1", "name": "wsp1", "type": "workstation", "mgmt_address": "10.30.0.103"},
        {"role": "wsp2", "name": "wsp2", "type": "workstation", "mgmt_address": "10.30.0.104"},
    ]
    CENSO = [
        {"id": 420, "name": "rta1", "ipAddress": {"address": "10.30.0.101"}},
        {"id": 421, "name": "swc1", "ipAddress": {"address": "10.30.0.102"}},
        {"id": 422, "name": "wsp1", "ipAddress": {"address": "10.30.0.103"}},
        {"id": 423, "name": "wsp2", "ipAddress": {"address": "10.30.0.104"}},
    ]
    FICHAS = [
        {"id": 420, "class": "Node", "children": [436, 437]},
        {"id": 421, "class": "Node", "children": [501, 502, 503]},
        {"id": 422, "class": "Node", "children": [601]},
        {"id": 423, "class": "Node", "children": [602]},
    ]
    INTERFACES = [
        {"id": 436, "class": "Interface", "name": "ether1"},
        {"id": 437, "class": "Interface", "name": "ether2"},
        {"id": 501, "class": "Interface", "name": "ether1"},
        {"id": 502, "class": "Interface", "name": "ether2"},
        {"id": 503, "class": "Interface", "name": "ether3"},
        {"id": 601, "class": "Interface", "name": "unknown"},
        {"id": 602, "class": "Interface", "name": "unknown"},
        {"id": 999, "class": "Interface", "name": "ether9"},  # de otro laboratorio
    ]
    LAB = {"cables": [
        "rta1:1 -> swc1:1",
        "swc1:2 -> wsp1:1",
        "swc1:3 -> wsp2:1",
    ]}
    # Lo que la vista ha aprendido del puente: rta1 con swc1, y swc1 con wsp1 (FDB). El cable
    # swc1-wsp2 no lo ha visto (nadie lo declara aún como visto).
    VISTOS = [
        {"id": 436, "peerNodeId": 421, "peerInterfaceId": 501, "peerDiscoveryProtocol": 1},
        {"id": 501, "peerNodeId": 420, "peerInterfaceId": 436, "peerDiscoveryProtocol": 1},
        {"id": 502, "peerNodeId": 422, "peerInterfaceId": 601, "peerDiscoveryProtocol": 1},
        {"id": 601, "peerNodeId": 421, "peerInterfaceId": 502, "peerDiscoveryProtocol": 1},
    ]

    def con_vista(self, detalles=None, lab=None):
        return converge.netxms_topologia_contraste(
            lab or self.LAB, self.NODOS, self.CENSO, self.FICHAS, self.INTERFACES,
            self.VISTOS if detalles is None else detalles)

    def test_confirma_los_cables_que_la_vista_ve_y_no_cuenta_los_que_le_faltan(self):
        c = self.con_vista()
        self.assertEqual(c["confirmados"], [["rta1", "swc1"], ["swc1", "wsp1"]])
        self.assertEqual(c["cables_vistos"], 2)
        self.assertEqual(c["cables_declarados"], 3)
        self.assertFalse(c["coincide"])

    def test_un_cable_entre_dos_equipos_que_la_vista_sondea_y_no_ve_lo_delata_a_la_vista(self):
        # rta1 y swc1 son router y switch: la vista los sondea y siempre hablan, así que no
        # verlos unidos sólo puede ser del descubrimiento por el puente (o de que no están).
        c = self.con_vista(detalles=[d for d in self.VISTOS if d["id"] in (502, 601)])
        self.assertEqual(c["faltan"]["la_vista"], [["rta1", "swc1"]])
        self.assertEqual(c["faltan"]["sin_concluir"], [["swc1", "wsp2"]])

    def test_un_cable_con_un_nodo_final_que_no_habla_no_se_concluye(self):
        # wsp2 es un puesto: sólo aparece en la tabla del puente cuando habla. Que la vista no
        # lo vea no prueba que el cable falte, así que no se culpa a nadie.
        c = self.con_vista()
        self.assertEqual(c["faltan"]["sin_concluir"], [["swc1", "wsp2"]])
        self.assertEqual(c["faltan"]["la_vista"], [])

    def test_un_cable_entre_equipos_sin_sondeo_no_se_le_achaca_a_la_vista(self):
        # rta1 y swc1 son equipos de red, pero si el laboratorio no enciende su sondeo
        # (`configure.snmp`) la vista no los mira: que no vea su cable no prueba un fallo de
        # descubrimiento, así que se deja sin concluir en vez de culparla.
        nodos = [{k: v for k, v in n.items() if k != "configure"} for n in self.NODOS]
        c = converge.netxms_topologia_contraste(
            self.LAB, nodos, self.CENSO, self.FICHAS, self.INTERFACES,
            [d for d in self.VISTOS if d["id"] in (502, 601)])
        self.assertEqual(c["faltan"]["la_vista"], [])
        self.assertEqual(c["faltan"]["sin_concluir"], [["rta1", "swc1"], ["swc1", "wsp2"]])

    def test_un_cable_cuya_punta_no_esta_en_la_vista_no_se_le_achaca_a_la_vista(self):
        # Un equipo que la vista aún no conoce no puede dejar rastro en el puente: su ausencia
        # ya se dice en `fuera_de_la_vista`, así que el cable no se le achaca al descubrimiento.
        lab = {"cables": ["rta1:1 -> swc1:1"]}
        nodos = [n for n in self.NODOS if n["role"] in ("rta1", "swc1")]
        censo = [o for o in self.CENSO if o["name"] != "swc1"]
        c = converge.netxms_topologia_contraste(
            lab, nodos, censo, self.FICHAS, self.INTERFACES, [])
        self.assertEqual(c["faltan"]["la_vista"], [])
        self.assertEqual(c["faltan"]["sin_concluir"], [["rta1", "swc1"]])
        self.assertEqual(c["fuera_de_la_vista"], ["swc1"])

    def test_dos_cables_entre_los_mismos_equipos_cuentan_como_dos(self):
        # La declaración permite unir los mismos dos switches por varios puertos de la misma
        # red. Son dos cables, no uno: si la vista sólo ve uno, el otro sigue faltando y el
        # contraste no puede dar por bueno el par.
        lab = {"cables": [
            "swc1:1 -> rta1:1",
            "swc1:2 -> rta1:2",
        ]}
        detalles = [d for d in self.VISTOS if d["id"] in (436, 501)]
        c = self.con_vista(detalles=detalles, lab=lab)
        self.assertEqual(c["cables_declarados"], 2)
        self.assertEqual(c["confirmados"], [["rta1", "swc1"]])
        self.assertEqual(c["faltan"]["la_vista"], [["rta1", "swc1"]])
        self.assertFalse(c["coincide"])

    def test_dos_cables_paralelos_que_la_vista_ve_se_confirman_los_dos(self):
        # La vista ve cada cable por el par de interfaces que une: dos cables entre los mismos
        # equipos son dos enlaces distintos, y el contraste los cuenta como dos.
        lab = {"cables": [
            "swc1:1 -> rta1:1",
            "swc1:2 -> rta1:2",
        ]}
        detalles = [
            {"id": 436, "peerNodeId": 421, "peerInterfaceId": 501, "peerDiscoveryProtocol": 1},
            {"id": 501, "peerNodeId": 420, "peerInterfaceId": 436, "peerDiscoveryProtocol": 1},
            {"id": 437, "peerNodeId": 421, "peerInterfaceId": 502, "peerDiscoveryProtocol": 1},
            {"id": 502, "peerNodeId": 420, "peerInterfaceId": 437, "peerDiscoveryProtocol": 1},
        ]
        c = self.con_vista(detalles=detalles, lab=lab)
        self.assertEqual(c["cables_declarados"], 2)
        self.assertEqual(c["cables_vistos"], 2)
        self.assertEqual(c["confirmados"], [["rta1", "swc1"], ["rta1", "swc1"]])
        self.assertEqual(c["faltan"], {"la_vista": [], "sin_concluir": []})
        self.assertTrue(c["coincide"])

    def test_dos_cables_paralelos_con_soportes_distintos_no_los_atribuye_al_primero(self):
        # Dos cables entre los mismos equipos pueden haberse aprendido con protocolos distintos.
        # El soporte es la evidencia de cada hallazgo, así que viaja con su par de puntas y no se
        # copia el del primero a todos los cables de ese par.
        detalles = [
            {"id": 436, "peerNodeId": 421, "peerInterfaceId": 501, "peerDiscoveryProtocol": 1},
            {"id": 437, "peerNodeId": 421, "peerInterfaceId": 502, "peerDiscoveryProtocol": 2},
        ]
        c = self.con_vista(detalles=detalles, lab={"cables": []})
        self.assertEqual(c["cables_vistos"], 2)
        self.assertEqual(c["sobran"], [
            {"cable": ["rta1", "swc1"], "soporte": "FDB"},
            {"cable": ["rta1", "swc1"], "soporte": "2"},
        ])
        self.assertFalse(c["coincide"])

    def test_un_cable_que_la_vista_ve_y_el_plano_no_declara_es_del_plano_la_falta(self):
        # La vista no inventa enlaces: si ve rta1 unido a wsp1 y el plano no lo declara, al
        # plano le sobra un cable por dibujar. El soporte viaja con el hallazgo —la vista lo
        # supo por la tabla de reenvío del puente—.
        detalles = self.VISTOS + [
            {"id": 437, "peerNodeId": 422, "peerInterfaceId": 601, "peerDiscoveryProtocol": 1},
        ]
        c = self.con_vista(detalles=detalles)
        self.assertEqual(c["sobran"], [{"cable": ["rta1", "wsp1"], "soporte": "FDB"}])
        self.assertFalse(c["coincide"])

    def test_una_vecina_que_no_es_de_un_equipo_del_laboratorio_no_cuenta(self):
        # La interfaz 999 es de otro laboratorio (no está en el censo de éste): un enlace con
        # ella no es un hueco de este plano y no se cuenta como visto.
        detalles = self.VISTOS + [
            {"id": 503, "peerNodeId": 999, "peerInterfaceId": 999, "peerDiscoveryProtocol": 1},
        ]
        c = self.con_vista(detalles=detalles)
        self.assertEqual(c["cables_vistos"], 2)
        self.assertEqual(c["sobran"], [])

    def test_cuando_la_vista_y_el_plano_dicen_lo_mismo_no_hay_discrepancia(self):
        lab = {"cables": [
            "rta1:1 -> swc1:1",
            "swc1:2 -> wsp1:1",
        ]}
        c = self.con_vista(lab=lab)
        self.assertEqual(c["confirmados"], [["rta1", "swc1"], ["swc1", "wsp1"]])
        self.assertEqual(c["faltan"], {"la_vista": [], "sin_concluir": []})
        self.assertEqual(c["sobran"], [])
        self.assertTrue(c["coincide"])

    def test_solo_se_piden_las_interfaces_de_los_equipos_del_laboratorio(self):
        # Ni `lo` ni la de gestión ni la de otro laboratorio: sólo las interfaces de los
        # equipos del plano, que son las que la ficha de cada uno declara como hijas.
        self.assertEqual(converge.netxms_interfaces_ids_de(
            self.NODOS, self.CENSO, self.FICHAS, self.INTERFACES),
            [436, 437, 501, 502, 503, 601, 602])

    def test_el_entorno_es_quien_declara_si_se_contrasta(self):
        self.assertTrue(converge.observabilidad_contrasta_topologia(
            {"topologia": {"contrastar": True}}))
        self.assertFalse(converge.observabilidad_contrasta_topologia({}))
        self.assertFalse(converge.observabilidad_contrasta_topologia({"topologia": {}}))
        self.assertFalse(converge.observabilidad_contrasta_topologia(
            {"topologia": {"contrastar": False}}))


class LaCuentaDelMapa(unittest.TestCase):
    """Lo que el mapa dice de sí mismo al escribirse: cuántas puntas quedaron atadas.

    El debug del apply presenta ese número como «interfaces puestas en sus puntas». Contar
    todas las interfaces que la vista le ha descubierto a cada equipo —`lo`, la de gestión,
    las de puertos cuyos cables no salen en el mapa— diría de más y no diría cuántas puntas
    quedaron atadas, que es lo que hay que poder comprobar.
    """

    API = "http://127.0.0.1:8000/v1"
    NODOS = [
        {"role": "rte1", "name": "rte1", "type": "router", "mgmt_address": "10.30.0.101",
         "networks": ["lan1"]},
        {"role": "rta1", "name": "rta1", "type": "router", "mgmt_address": "10.30.0.102",
         "networks": ["lan1"]},
    ]
    CENSO = [
        {"id": 100, "name": "rte1", "ipAddress": {"address": "10.30.0.101"}},
        {"id": 101, "name": "rta1", "ipAddress": {"address": "10.30.0.102"}},
    ]
    # Cada equipo tiene su `lo` y su `ether1`: contar las interfaces descubiertas daría
    # cuatro; sólo dos puntas —una por extremo del único cable— quedan atadas.
    FICHAS = [
        {"id": 100, "class": "Node", "children": [1, 2]},
        {"id": 101, "class": "Node", "children": [3, 4]},
    ]
    INTERFACES = [
        {"id": 1, "class": "Interface", "name": "lo"},
        {"id": 2, "class": "Interface", "name": "ether1"},
        {"id": 3, "class": "Interface", "name": "lo"},
        {"id": 4, "class": "Interface", "name": "ether1"},
    ]
    LAB = {
        "lab": "z_prueba",
        "networks": [{"name": "lan1", "address": "10.20.0.0/24"}],
        "nodes": [
            {"role": "rte1", "name": "rte1", "type": "router", "networks": ["lan1"]},
            {"role": "rta1", "name": "rta1", "type": "router", "networks": ["lan1"]},
        ],
        "cables": ["rte1:1 -> rta1:1"],
    }
    SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
           '<g data-area="Núcleo" data-x="10" data-y="10" data-ancho="180" data-alto="120" '
           'data-subred="10.20.0.0/24" data-nube="0"/>'
           '<g data-rol="rte1" data-x="60.0" data-y="60.0"/>'
           '<g data-rol="rta1" data-x="120.0" data-y="60.0"/></svg>')

    def test_la_cuenta_suma_las_puntas_atadas_y_no_todas_las_interfaces(self):
        plan = converge.netxms_mapa_ops(self.LAB, self.NODOS, self.CENSO, None, self.API,
                                        "7", self.FICHAS, self.INTERFACES, self.SVG)
        self.assertEqual(plan["equipos"], 2)
        self.assertEqual(plan["cables"], 1)
        # Dos puntas atadas —una por extremo—, no las cuatro interfaces descubiertas.
        self.assertEqual(plan["interfaces"], 2)

    def test_sin_interfaces_descubiertas_la_cuenta_es_cero_y_el_mapa_se_dibuja(self):
        plan = converge.netxms_mapa_ops(self.LAB, self.NODOS, self.CENSO, None, self.API,
                                        "7", [], [], self.SVG)
        self.assertEqual(plan["interfaces"], 0)
        self.assertEqual(plan["cables"], 1)


class ElMapaQueAlguienAjusta(unittest.TestCase):
    """Qué se escribe del mapa —el dibujo, su huella o nada— y con qué comentario.

    El dibujo y su huella viajan en dos peticiones del API, así que el motor tiene que poder
    mandar sólo una: dejar la huella sola cuando el dibujo ya es el del plano —un mapa de
    antes de esta regla, o un `apply` cortado entre las dos—, y no mandar ninguna cuando ya
    está todo. El comentario del objeto es el otro extremo del recorrido: sin él, la huella
    no se comprueba y un ajuste a mano se borra.
    """

    API = "http://127.0.0.1:8000/v1"
    LAB = {
        "lab": "z_prueba",
        "networks": [{"name": "lan1", "address": "10.20.0.0/24"}],
        "nodes": [
            {"role": "rte1", "name": "rte1", "type": "router", "mgmt_address": "10.20.0.11",
             "networks": ["lan1"]},
            {"role": "rta1", "name": "rta1", "type": "router", "mgmt_address": "10.20.0.12",
             "networks": ["lan1"]},
        ],
        "cables": ["rte1:1 -> rta1:1"],
    }
    NODOS = LAB["nodes"]
    CENSO = [
        {"id": 100, "name": "rte1", "ipAddress": {"address": "10.20.0.11"}},
        {"id": 101, "name": "rta1", "ipAddress": {"address": "10.20.0.12"}},
    ]
    FICHAS = [
        {"id": 100, "class": "Node", "children": [1]},
        {"id": 101, "class": "Node", "children": [2]},
    ]
    INTERFACES = [
        {"id": 1, "class": "Interface", "name": "ether1"},
        {"id": 2, "class": "Interface", "name": "ether1"},
    ]
    SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
           '<g data-area="Núcleo" data-x="10" data-y="10" data-ancho="180" data-alto="120" '
           'data-subred="10.20.0.0/24" data-nube="0"/>'
           '<g data-rol="rte1" data-x="60.0" data-y="60.0"/>'
           '<g data-rol="rta1" data-x="120.0" data-y="60.0"/></svg>')

    def dibujo_del_plano(self):
        """El mapa que el plano pide, derivado como lo deriva el motor."""
        objetos, _ = converge.netxms_objetos_de(self.NODOS, self.CENSO)
        atadas = converge.netxms_interfaces_de(self.NODOS, self.CENSO, self.FICHAS,
                                              self.INTERFACES)
        return mapa.contenido(self.LAB, self.SVG, objetos, atadas)

    def comentario_con(self, huella: str) -> str:
        """El comentario que el motor deja en el mapa: su marca y la huella del dibujo."""
        return f"{converge.netxms_marca_de('z_prueba')} {converge.HUELLA_EN_EL_MAPA}{huella}"

    def plan(self, actual, comentarios="", objeto=None):
        """El plan del mapa. Por defecto, un objeto cuyas banderas ya están encendidas:

        las pruebas de aquí van del dibujo y de su huella, no de las banderas, y sin esto
        todas ellas verían además la operación de las banderas.
        """
        if objeto is None:
            objeto = {"flags": {b: True for b in converge.BANDERAS_QUE_EL_MAPA_ENSENA}}
        return converge.netxms_mapa_ops(self.LAB, self.NODOS, self.CENSO, actual, self.API,
                                        "7", self.FICHAS, self.INTERFACES, self.SVG,
                                        comentarios, objeto)

    def banderas_del_plan(self, plan):
        """La operación de banderas del plan, si la hay."""
        for op in plan["ops"]:
            cuerpo = json.loads(op["cuerpo"]) if op.get("cuerpo") else {}
            if "flags" in cuerpo:
                return cuerpo["flags"]
        return None

    def test_el_mapa_nace_con_el_marco_y_el_fondo_de_estado(self):
        """Un mapa recién hecho trae las banderas apagadas: se encienden al colocarlo."""
        plan = self.plan(None, "", objeto={})
        banderas = self.banderas_del_plan(plan)
        self.assertIsNotNone(banderas, "el mapa no enciende el marco ni el fondo")
        for b in converge.BANDERAS_QUE_EL_MAPA_ENSENA:
            self.assertIs(banderas.get(b), True)

    def test_las_banderas_ya_encendidas_no_se_tocan(self):
        """Idempotencia: con el dibujo al día y las banderas puestas, no hay operación."""
        dibujo = self.dibujo_del_plano()
        plan = self.plan(dibujo, self.comentario_con(mapa.huella(dibujo)))
        self.assertEqual(plan["ops"], [])

    def test_las_banderas_se_encienden_sin_pisar_las_demas(self):
        """El `PATCH` reemplaza el objeto entero: las demás banderas vuelven tal cual."""

        plan = self.plan(None, "", objeto={"flags": {"calculateStatus": True,
                                                    "showStatusFrame": False}})
        banderas = self.banderas_del_plan(plan)
        self.assertIs(banderas.get("calculateStatus"), True, "se ha pisado otra bandera")
        self.assertIs(banderas.get("showStatusIcon"), True)
        self.assertIs(banderas.get("showStatusFrame"), True)
        self.assertIs(banderas.get("showStatusBackground"), True)

    def test_la_huella_se_escribe_con_patch(self):
        """El servicio no acepta `PUT` para tocar un objeto —responde 405—, sino `PATCH`."""
        plan = self.plan(self.dibujo_del_plano(), "")
        sello = [op for op in plan["ops"] if "comments" in (op.get("cuerpo") or "")]
        self.assertEqual(len(sello), 1)
        self.assertIn("-X PATCH", " ".join(sello[0]["cmd"]),
                      "la huella se escribe con un método que el servicio rechaza")

    def test_el_mapa_que_nace_se_escribe_y_se_sella(self):
        """Las dos peticiones: el dibujo del plano y, detrás, su huella en el comentario."""
        plan = self.plan(None)
        self.assertEqual(plan["motivo"], "no hay mapa todavía")
        self.assertEqual(len(plan["ops"]), 2, "el mapa nuevo no se sella")
        sello = json.loads(plan["ops"][1]["cuerpo"])["comments"]
        self.assertEqual(converge.netxms_lab_de_marca(sello), "z_prueba")
        self.assertEqual(converge.netxms_huella_guardada(sello),
                         mapa.huella(self.dibujo_del_plano()))

    def test_la_segunda_pasada_no_escribe_nada(self):
        """Idempotencia: el dibujo del plano con su huella no produce ninguna operación."""
        dibujo = self.dibujo_del_plano()
        plan = self.plan(dibujo, self.comentario_con(mapa.huella(dibujo)))
        self.assertEqual(plan["ops"], [])
        self.assertEqual(plan["motivo"], "ya es el del plano")

    def test_un_mapa_de_antes_de_la_huella_recibe_solo_su_huella(self):
        """Ya coincide con el plano y no lleva huella: se le pone, sin reescribir el dibujo."""
        plan = self.plan(self.dibujo_del_plano(), "")
        self.assertEqual(len(plan["ops"]), 1,
                         "se ha reescrito un dibujo que ya era el del plano")
        self.assertIn("/objects/7", " ".join(plan["ops"][0]["cmd"]))
        self.assertEqual(converge.netxms_huella_guardada(
            json.loads(plan["ops"][0]["cuerpo"])["comments"]),
            mapa.huella(self.dibujo_del_plano()))
        self.assertEqual(plan["motivo"], "faltaba la huella")

    def test_un_apply_cortado_entre_el_dibujo_y_la_huella_se_repara(self):
        """El dibujo del plano con una huella que no cuadra es un corte, no un ajuste.

        Demuestra que no se lee como «ajustado a mano» —lo que dejaría el mapa congelado
        para siempre— sino que se vuelve a dejar la huella del dibujo que hay.
        """
        plan = self.plan(self.dibujo_del_plano(), self.comentario_con("0" * 40))
        self.assertEqual(len(plan["ops"]), 1)
        self.assertEqual(plan["motivo"], "la huella no cuadraba")

    def test_un_mapa_ajustado_a_mano_no_se_toca(self):
        """La huella no cuadra y el dibujo no es el del plano: manda quien lo movió."""
        movido = json.loads(json.dumps(self.dibujo_del_plano()))
        movido["elements"][0]["posX"] = movido["elements"][0]["posX"] + 40
        plan = self.plan(movido, self.comentario_con(mapa.huella(self.dibujo_del_plano())))
        self.assertEqual(plan["ops"], [], "el apply ha pisado el mapa que alguien movió")
        self.assertEqual(plan["motivo"], "ajustado a mano")


class ElMarcadorLimpio(unittest.TestCase):
    """Qué alarmas de la vista se dan por resueltas al converger un laboratorio.

    La vista no resuelve sola una alarma que saltó una vez —la MAC de un invitado que
    cambió al volver a crearlo—, y con ella el equipo se queda en amarillo aunque el mal
    ya no esté. Se resuelven las del laboratorio, y sólo las suyas.
    """

    MIOS = [526, 527, 528]

    def alarma(self, source, severity=3, state=0, message="Duplicate MAC address found",
               id=1):
        return {"id": id, "source": source, "severity": severity, "state": state,
                "message": message}

    def test_una_alarma_viva_de_un_equipo_del_laboratorio_se_resuelve(self):
        propias = converge.netxms_alarmas_propias([self.alarma(526)], self.MIOS)
        self.assertEqual([a["id"] for a in propias], [1])

    def test_la_alarma_de_otro_laboratorio_no_se_toca(self):
        # Los números de otro laboratorio no están entre los míos: no se mira su marcador.
        self.assertEqual(converge.netxms_alarmas_propias([self.alarma(900)], self.MIOS), [])

    def test_una_alarma_ya_resuelta_no_se_vuelve_a_resolver(self):
        # `state` 2 es resuelta: volver a resolverla no cambia nada y ensucia el registro.
        self.assertEqual(
            converge.netxms_alarmas_propias([self.alarma(526, state=2)], self.MIOS), [])

    def test_el_ruido_de_severidad_normal_no_se_resuelve(self):
        # Severidad 0 es lo que la vista apunta sola (un paquete instalado): no es un mal.
        self.assertEqual(
            converge.netxms_alarmas_propias([self.alarma(526, severity=0)], self.MIOS), [])

    def test_una_alarma_de_aviso_para_arriba_si_se_resuelve(self):
        propias = converge.netxms_alarmas_propias(
            [self.alarma(527, severity=1), self.alarma(528, severity=2, id=2)], self.MIOS)
        self.assertEqual([a["id"] for a in propias], [1, 2])

    def test_sin_alarmas_no_hay_nada_que_resolver(self):
        self.assertEqual(converge.netxms_alarmas_propias([], self.MIOS), [])
        self.assertEqual(converge.netxms_alarmas_propias(None, self.MIOS), [])

    NODOS = [{"role": "rta1", "name": "rta1", "mgmt_address": "10.30.0.101"}]

    def test_el_homonimo_de_otro_laboratorio_no_entra_en_la_limpieza(self):
        """Dos `rta1` con distinta dirección: sólo el de aquí se resuelve.

        Demuestra el caso que se lleva por delante el marcador de otro laboratorio: el
        nombre es del laboratorio, no de la vista, así que dos laboratorios pueden tener
        cada uno su `rta1` apuntando a máquinas distintas. Los números propios se emparejan
        por nombre Y dirección, y con ellos la alarma del homónimo queda fuera. La lectura
        de fichas sigue viendo los dos, que es lo que hace falta para saber quién creó el
        resto.
        """
        censo = [
            {"id": 526, "name": "rta1", "ipAddress": {"address": "10.30.0.101"}},  # de este
            {"id": 901, "name": "rta1", "ipAddress": {"address": "10.40.0.101"}},  # homónimo
        ]
        propios = converge.netxms_propios_de(self.NODOS, censo)
        self.assertEqual(propios, [526])
        propias = converge.netxms_alarmas_propias(
            [self.alarma(526), self.alarma(901, id=2)], propios)
        self.assertEqual([a["id"] for a in propias], [1])
        # La ficha del homónimo se sigue leyendo en el registro: sin ella no se sabe quién
        # lo creó y un resto no se puede retirar sin arriesgar el histórico de otro.
        self.assertEqual(converge.netxms_ids(self.NODOS, censo), [526, 901])


class LoQueElDestroyRetiraDeLaVista(unittest.TestCase):
    """La vista también se desmonta: por la marca, nunca por parecerse.

    Un destroy que deja equipos en rojo y el mapa de una red apagada no distingue
    «destruido» de «desplegado». Pero borrar es irreversible: sólo se retira lo que
    consta como de este laboratorio.
    """

    LAB = "b_router_dos_puestos"

    def nodo(self, id, name, address, marca=None):
        return {"id": id, "name": name, "ipAddress": {"address": address},
                "comments": f"netlabs lab={marca} role={name}" if marca else ""}

    def test_la_marca_es_la_que_escribe_el_motor_al_registrar(self):
        self.assertEqual(converge.netxms_marca_de(self.LAB),
                         "netlabs lab=b_router_dos_puestos")

    def test_solo_se_retira_lo_que_lleva_la_marca_de_este_laboratorio(self):
        censo = [
            self.nodo(1, "rta1", "10.30.0.101", marca=self.LAB),
            self.nodo(2, "rta1", "10.40.0.101", marca="otro_lab"),
            self.nodo(3, "swc1", "10.30.0.102", marca="otro_lab"),
        ]
        restos = converge.netxms_restos_de(censo, self.LAB)
        self.assertEqual([r["id"] for r in restos["suyos"]], [1])
        self.assertEqual([r["address"] for r in restos["suyos"]], ["10.30.0.101"])
        self.assertEqual(restos["dudosos"], [])

    def test_un_nombre_que_empieza_como_el_de_este_laboratorio_no_es_un_resto_suyo(self):
        """El nombre del laboratorio se compara ENTERO, no como prefijo de la marca.

        Demuestra el caso que se lleva por delante el histórico de otro laboratorio: un
        laboratorio cuyo nombre empieza por el de éste —`d_acme` y `d_acme_dos_sedes`—
        comparte el prefijo de la marca, y leerla como subcadena tomaba sus registros por
        restos de éste y pasaba sus números al borrado sin comprobar nombre ni dirección
        (AGENTS.md §3.6).
        """
        censo = [self.nodo(1, "rte1", "10.30.0.101", marca="d_acme_dos_sedes")]
        restos = converge.netxms_restos_de(censo, "d_acme")
        self.assertEqual(restos["suyos"], [])

    def test_un_registro_con_el_nombre_del_laboratorio_y_sin_marca_no_se_toca(self):
        """El nombre no demuestra quién lo creó: se dice, no se borra (AGENTS.md §3.6)."""
        restos = converge.netxms_restos_de([self.nodo(9, "wsp1", "10.30.0.150")],
                                           self.LAB, ["wsp1", "wsp2"], ["10.30.0.0/24"])
        self.assertEqual(restos["suyos"], [])
        self.assertEqual([r["id"] for r in restos["dudosos"]], [9])

    def test_un_registro_sin_marca_que_no_está_en_sus_redes_no_se_señala(self):
        """Señalar por el nombre solo acusaría a los equipos de otros laboratorios.

        Todos los laboratorios tienen un `wsp1` y un `rte1`: si bastara el nombre, cada
        destroy diría que los equipos ajenos son restos suyos.
        """
        censo = [self.nodo(9, "wsp1", "10.44.0.150", marca="otro_lab")]
        restos = converge.netxms_restos_de(censo, self.LAB, ["wsp1"], ["10.53.0.0/16"])
        self.assertEqual((restos["suyos"], restos["dudosos"]), ([], []))

    def test_sin_espacios_declarados_no_se_señala_a_nadie(self):
        restos = converge.netxms_restos_de([self.nodo(9, "wsp1", "10.30.0.150")],
                                           self.LAB, ["wsp1"])
        self.assertEqual((restos["suyos"], restos["dudosos"]), ([], []))
        restos = converge.netxms_restos_de([self.nodo(9, "wsp1", "no-es-una-ip")],
                                           self.LAB, ["wsp1"], ["10.30.0.0/24"])
        self.assertEqual(restos["dudosos"], [])

    def test_un_registro_sin_marca_que_no_es_del_laboratorio_no_se_nombra(self):
        restos = converge.netxms_restos_de([self.nodo(5, "netxms", "10.30.0.10")],
                                           self.LAB, ["wsp1"])
        self.assertEqual((restos["suyos"], restos["dudosos"]), ([], []))

    def test_sin_censo_no_hay_nada_que_retirar(self):
        restos = converge.netxms_restos_de(None, self.LAB)
        self.assertEqual((restos["suyos"], restos["dudosos"]), ([], []))

    def test_se_le_pasan_las_fichas_y_no_el_censo(self):
        """El censo no trae los comentarios; las fichas sí.

        Pasarle el censo al retirar daría «no queda nada» siempre —sin comentarios no hay
        marca que leer—, y el destroy daría por limpio un laboratorio que sigue en la vista.
        Por eso se le pasan las fichas, y por eso esto se prueba.
        """
        fichas = {"objects": [self.nodo(1, "rta1", "10.30.0.101", marca=self.LAB)]}
        self.assertEqual([r["id"] for r in
                          converge.netxms_restos_de(fichas, self.LAB)["suyos"]], [1])
        censo = [{"id": 1, "name": "rta1", "ipAddress": {"address": "10.30.0.101"}}]
        self.assertEqual(converge.netxms_restos_de(censo, self.LAB)["suyos"], [])

    def test_el_mapa_del_laboratorio_se_encuentra_por_su_nombre(self):
        hijos = [
            {"id": 3, "class": "NetworkMap", "name": "otro_lab",
             "comments": "netlabs lab=otro_lab"},
            {"id": 7, "class": "NetworkMap", "name": self.LAB, "comments": ""},
        ]
        self.assertEqual(converge.netxms_mapa_del_lab(hijos, self.LAB),
                         {"id": 7, "nombre": self.LAB, "comentario": "", "ajeno": False})

    def test_un_mapa_ajeno_con_el_mismo_nombre_no_se_retira(self):
        hijos = [{"id": 7, "class": "NetworkMap", "name": self.LAB,
                  "comments": "netlabs lab=otro_lab"}]
        self.assertTrue(converge.netxms_mapa_del_lab(hijos, self.LAB)["ajeno"])

    def test_un_mapa_con_una_nota_sin_marca_no_se_toma_por_ajeno(self):
        """Un comentario no vacío sin marca no demuestra que el mapa sea de otro.

        Demuestra que `ajeno` sólo lo activa la marca EXPLÍCITA de otro laboratorio: antes
        cualquier comentario lo hacía, y una nota como «revisar el lunes» bloqueaba tanto
        `apply` como `destroy` del propio mapa, que se llama como el laboratorio.
        """
        hijos = [{"id": 7, "class": "NetworkMap", "name": self.LAB,
                  "comments": "revisar el lunes"}]
        self.assertFalse(converge.netxms_mapa_del_lab(hijos, self.LAB)["ajeno"])

    def test_un_mapa_de_otro_cuyo_nombre_empieza_como_este_se_toma_por_ajeno(self):
        """La marca del mapa se compara entera: el prefijo de `b_router` no es `b_router_dos_puestos`.

        Demuestra que un mapa de otro laboratorio cuyo nombre empieza por el de éste no se
        reconoce como propio —lo que dejaría retirar su dibujo—: se toma por ajeno y se para.
        """
        hijos = [{"id": 7, "class": "NetworkMap", "name": self.LAB,
                  "comments": "netlabs lab=b_router"}]
        self.assertTrue(converge.netxms_mapa_del_lab(hijos, self.LAB)["ajeno"])

    def test_sin_mapa_no_hay_nada_que_retirar(self):
        self.assertEqual(converge.netxms_mapa_del_lab([], self.LAB)["id"], 0)
        self.assertEqual(converge.netxms_mapa_del_lab(None, self.LAB)["id"], 0)
        # Lo que cuelga de la raíz y se llama como el laboratorio pero no es un mapa
        # no se confunde con el suyo.
        self.assertEqual(converge.netxms_mapa_del_lab(
            [{"id": 2, "class": "Container", "name": self.LAB}], self.LAB)["id"], 0)

    def test_el_mapa_nace_con_su_marca_y_se_reconoce_como_suyo(self):
        cuerpo = json.loads(converge.netxms_mapa_crear_cuerpo(self.LAB, 4))
        self.assertEqual(cuerpo, {"class": "NetworkMap", "parentId": 4, "name": self.LAB,
                                  "comments": "netlabs lab=b_router_dos_puestos"})
        nacido = dict(cuerpo, id=11)
        self.assertEqual(converge.netxms_mapa_del_lab([nacido], self.LAB),
                         {"id": 11, "nombre": self.LAB,
                          "comentario": "netlabs lab=b_router_dos_puestos", "ajeno": False})


class LaIdentidadConLaQueSondeaLaVista(unittest.TestCase):
    """Con qué identidad sondea la vista a cada equipo: una sola, la del entorno (ADR 0019).

    El motor le dice a la vista lo mismo que le dijo al equipo, cada uno en su idioma: la
    vista llama `AES-128` a lo que RouterOS llama `AES` —medido contra la instalación, que
    contesta 400 a un `AES` a secas—, y a la comunidad de v2c la llama `authName`, porque
    para v1/v2c el nombre de la comunidad **es** con lo que se autentica. Como el grupo
    devuelve las claves al leerlo, la comparación es real y un `apply` repetido no escribe.
    """

    API = "http://127.0.0.1:8000/v1"
    V3 = {"usuario": "netlabs-ro", "autenticacion": "SHA256",
          "clave_autenticacion": "clave-de-autenticacion", "cifrado": "AES",
          "clave_cifrado": "clave-de-cifrado"}
    SECRETS = {"routeros_clave": "s3cr3t", "linux_clave": "l1nux", "snmp_v3": V3}
    OBS = {"snmp": {"version": 3, "credencial_from": "secrets.snmp_v3"}}
    AREA = {"enabled": True}
    PUESTO = {"version": "2c", "authName": "public", "authMethod": "NONE",
              "authPassword": "", "privMethod": "NONE", "privPassword": ""}

    def equipo(self, role="rte1", address="10.30.0.101", area=AREA):
        return {
            "role": role, "name": role, "type": "router", "mgmt_address": address,
            "description": f"netlabs lab=b_prueba role={role}",
            "configure": {"users": [{"name": "admin", "password_from": "secrets.routeros_clave"}],
                          **({"snmp": area} if area is not None else {})},
        }

    def censo(self, role="rte1", address="10.30.0.101", id_objeto=7):
        return [{"id": id_objeto, "name": role, "ipAddress": {"address": address}}]

    def ficha(self, role="rte1", address="10.30.0.101", id_objeto=7, snmp=None, **extra):
        return dict({
            "id": id_objeto, "name": role, "ipAddress": {"address": address},
            "sshLogin": "admin", "sshPassword": "s3cr3t", "sshPort": 22,
            "comments": f"netlabs lab=b_prueba role={role}",
            # La imagen que el motor ya le puso al equipo (es un router): sin esto, la ficha
            # describiría un equipo que aún no lleva su imagen y la corrección saldría como
            # una escritura de más que estas pruebas —de la identidad de sondeo— no esperan.
            "mapImage": converge.netxms_icono_de({"type": "router"}),
            "snmp": dict(snmp if snmp is not None else self.PUESTO),
        }, **extra)

    def plan(self, equipo=None, censo=None, fichas=None, **extra):
        return converge.netxms_ops(equipo if equipo is not None else [self.equipo()],
                                   censo, fichas, self.API, self.SECRETS,
                                   observabilidad=self.OBS, **extra)

    def test_el_alta_lleva_la_identidad_dicha_como_la_dice_la_vista(self):
        """Un equipo nace sabiendo ya con qué se le sondea: no hay un rato en claro."""
        op = self.plan()["ops"][0]
        cuerpo = json.loads(op["cuerpo"])
        self.assertEqual(cuerpo["snmp"], {
            "version": "3", "authName": "netlabs-ro", "authMethod": "SHA256",
            "authPassword": "clave-de-autenticacion",
            # `AES` en el idioma de RouterOS es `AES-128` en el de la vista.
            "privMethod": "AES-128", "privPassword": "clave-de-cifrado",
        })

    def test_un_equipo_que_sondea_en_claro_se_pone_al_dia(self):
        plan = self.plan(censo=self.censo(), fichas=[self.ficha()])
        self.assertEqual(len(plan["ops"]), 1)
        self.assertIn("/objects/7/snmp", " ".join(plan["ops"][0]["cmd"]))
        self.assertIn("PATCH", " ".join(plan["ops"][0]["cmd"]))
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"]), {
            "version": "3", "authName": "netlabs-ro", "authMethod": "SHA256",
            "authPassword": "clave-de-autenticacion",
            "privMethod": "AES-128", "privPassword": "clave-de-cifrado",
        })

    def test_un_equipo_que_ya_sondea_como_debe_no_produce_ninguna_llamada(self):
        ya = {"version": "3", "authName": "netlabs-ro", "authMethod": "SHA256",
              "authPassword": "clave-de-autenticacion", "privMethod": "AES-128",
              "privPassword": "clave-de-cifrado"}
        self.assertEqual(self.plan(censo=self.censo(), fichas=[self.ficha(snmp=ya)])["ops"], [])

    def test_al_rotar_una_clave_se_reescribe_solo_esa_clave(self):
        """El `PATCH` es de fusión: lo que ya coincide no se vuelve a mandar."""
        ya = {"version": "3", "authName": "netlabs-ro", "authMethod": "SHA256",
              "authPassword": "la-vieja", "privMethod": "AES-128",
              "privPassword": "clave-de-cifrado"}
        plan = self.plan(censo=self.censo(), fichas=[self.ficha(snmp=ya)])
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"]),
                         {"authPassword": "clave-de-autenticacion"})

    def test_un_equipo_sin_el_area_no_lleva_identidad_en_su_alta(self):
        """Sin el área, el motor no toca SNMP en el equipo: la vista no tiene qué sondear."""
        op = self.plan([self.equipo(area=None)])["ops"][0]
        self.assertNotIn("snmp", json.loads(op["cuerpo"]))

    def test_un_equipo_sin_el_area_ya_registrado_no_se_toca(self):
        self.assertEqual(self.plan([self.equipo(area=None)], censo=self.censo(),
                                   fichas=[self.ficha()])["ops"], [])

    def test_un_laboratorio_sin_snmp_no_exige_la_identidad(self):
        """Si ningún equipo enciende SNMP, la credencial de sondeo no hace falta: no se resuelve."""
        equipo = self.equipo(area={"enabled": False})
        sin_v3 = {"routeros_clave": "s3cr3t"}  # la credencial de sondeo no está: no se usa
        op = converge.netxms_ops([equipo], [], [], self.API, sin_v3,
                                 observabilidad=self.OBS)["ops"][0]
        self.assertNotIn("snmp", json.loads(op["cuerpo"]))

    def test_sin_identidad_declarada_en_el_entorno_no_se_toca_el_sondeo(self):
        op = converge.netxms_ops([self.equipo()], [], [], self.API, self.SECRETS,
                                 observabilidad={})["ops"][0]
        self.assertNotIn("snmp", json.loads(op["cuerpo"]))

    def test_un_laboratorio_sin_snmp_no_exige_las_claves_del_sitio(self):
        """Registrar equipos sin SNMP no necesita la credencial: no se resuelve si nadie la usa.

        Con el entorno declarando v3 pero ningún equipo encendiendo SNMP, `secrets` puede no
        traer `snmp_v3`: registrar el equipo no debe fallar por una identidad que no se usa.
        """
        plan = converge.netxms_ops([self.equipo(area=None)], [], [], self.API,
                                   {"routeros_clave": "s3cr3t"}, observabilidad=self.OBS)
        self.assertEqual(len(plan["ops"]), 1)
        self.assertNotIn("snmp", json.loads(plan["ops"][0]["cuerpo"]))

    def test_con_v2c_declarado_a_la_vista_se_le_dice_la_comunidad_del_entorno(self):
        """La comunidad es el `authName` de la vista: cambiarla es lo único que cambia."""
        secretos = dict(self.SECRETS, snmp_comunidad="lab-ro")
        obs = {"snmp": {"version": 2, "credencial_from": "secrets.snmp_comunidad"}}
        plan = converge.netxms_ops([self.equipo()], self.censo(), [self.ficha()],
                                   self.API, secretos, observabilidad=obs)
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"]), {"authName": "lab-ro"})

    def test_el_nombre_del_equipo_lo_dice_la_vista_con_su_identidad_no_con_sus_claves(self):
        """Lo que se imprime al aplicar no lleva material de clave."""
        plan = self.plan(censo=self.censo(), fichas=[self.ficha()])
        dicho = " ".join(o["effect"] for o in plan["ops"])
        self.assertIn("rte1", dicho)
        self.assertIn("SNMP v3", dicho)
        for secreto in self.V3.values():
            self.assertNotIn(secreto, dicho)

    def test_un_nodo_final_no_lleva_la_identidad_de_los_equipos_de_red(self):
        """Un puesto no habla SNMP: su salud se mira por ICMP, no por el grupo SNMP."""
        servidor = {"role": "svs1", "name": "svs1", "type": "server",
                    "description": "netlabs lab=b_prueba role=svs1",
                    "interfaces": [{"index": 0, "address": "10.20.66.10/24"}],
                    "configure": {"snmp": self.AREA}}
        op = self.plan([servidor])["ops"][0]
        self.assertNotIn("snmp", json.loads(op["cuerpo"]))


class LaTraduccionDeLaSalida(unittest.TestCase):
    """Lo que un router escribe cuando sale de verdad: traduce y resuelve.

    La traducción sale por la pata de la salida y sólo se reconoce como propia la
    que lleva el comentario del motor: una regla puesta a mano no se toca ni se pisa.
    """

    @staticmethod
    def nodo():
        return {"name": "rte1", "role": "rte1", "type": "router",
                "interfaces": [{"network": "lan", "index": 0},
                               {"network": "salida", "index": 1}]}

    def test_se_traduce_por_la_pata_de_la_salida(self):
        self.assertEqual(
            converge._nat_ops(self.nodo(), [{"out": "salida"}], []),
            [{"method": "PUT", "path": "/rest/ip/firewall/nat",
              "body": {"chain": "srcnat", "action": "masquerade",
                       "out-interface": "ether2", "comment": "netlabs-salida"},
              "effect": "traducir la salida por ether2 (masquerade)"}])

    def test_lo_ya_escrito_no_se_vuelve_a_escribir(self):
        actual = [{"chain": "srcnat", "action": "masquerade", "out-interface": "ether2",
                   "comment": "netlabs-salida", ".id": "*1"}]
        self.assertEqual(converge._nat_ops(self.nodo(), [{"out": "salida"}], actual), [])

    def test_una_regla_apagada_se_vuelve_a_encender(self):
        """Una regla propia apagada con `disabled: true` no traduce: hay que encenderla.

        Coincidir en interfaz, acción y cadena no basta si alguien la apagó: sin
        traducir, lo de dentro no vuelve del mundo, y el plan tiene que verlo.
        """
        actual = [{"chain": "srcnat", "action": "masquerade", "out-interface": "ether2",
                   "comment": "netlabs-salida", "disabled": "true", ".id": "*1"}]
        self.assertEqual(
            converge._nat_ops(self.nodo(), [{"out": "salida"}], actual),
            [{"method": "PATCH", "path": "/rest/ip/firewall/nat/*1",
              "body": {"disabled": "no"},
              "effect": "encender la traducción por ether2 (masquerade)"}])

    def test_lo_que_sobra_se_retira_y_lo_ajeno_no(self):
        actual = [{"chain": "srcnat", "action": "masquerade", "out-interface": "ether1",
                   "comment": "netlabs-salida", ".id": "*1"},
                  {"chain": "srcnat", "action": "masquerade", "out-interface": "ether1",
                   "comment": "puesta a mano", ".id": "*2"}]
        ops = converge._nat_ops(self.nodo(), [{"out": "salida"}], actual)
        self.assertEqual([o["method"] for o in ops], ["PUT", "DELETE"])
        self.assertEqual(ops[1]["path"], "/rest/ip/firewall/nat/*1")

    def test_una_salida_que_no_es_una_pata_se_rechaza(self):
        with self.assertRaises(LabError) as ctx:
            converge._nat_ops(self.nodo(), [{"out": "otra"}], [])
        self.assertIn("no es una red suya", str(ctx.exception))

    def test_una_regla_con_una_condicion_de_mas_se_reemplaza(self):
        """Una regla propia con una condición de más no traduce lo declarado: se reemplaza.

        Coincidir en interfaz, acción y cadena no basta si además trae un `src-address`:
        esa regla sólo traduce el tráfico de ese origen, y los clientes que salen por
        otra dirección se quedarían sin traducir sin que el plan lo dijera.
        """
        actual = [{"chain": "srcnat", "action": "masquerade", "out-interface": "ether2",
                   "src-address": "192.0.2.0/24", "comment": "netlabs-salida", ".id": "*1"}]
        ops = converge._nat_ops(self.nodo(), [{"out": "salida"}], actual)
        self.assertEqual([o["method"] for o in ops], ["PUT", "DELETE"])
        self.assertEqual(ops[1]["path"], "/rest/ip/firewall/nat/*1")

    def test_una_publicacion_bien_escrita_no_se_vuelve_a_escribir(self):
        """La publicación que ya hace lo declarado no se toca: es la idempotencia del `apply`."""
        actual = [{"chain": "dstnat", "action": "dst-nat", "in-interface": "ether1",
                   "protocol": "tcp", "dst-port": "443", "to-addresses": "10.20.66.10",
                   "comment": "netlabs-publica tcp/443", ".id": "*1"}]
        self.assertEqual(
            converge._nat_ops(self.nodo(),
                              [{"in": "lan", "protocol": "tcp", "dst_port": 443,
                                "to": "10.20.66.10"}], actual),
            [])

    def test_una_publicacion_con_una_condicion_de_mas_se_reemplaza(self):
        """Una condición que la declaración no pide limita el acceso y se retira.

        Demuestra el hallazgo de la revisión: una regla propia con un `src-address`
        coincidía en pata, protocolo y puerto y se daba por buena, así que el servicio
        quedaba accesible sólo desde ese origen y el `apply` terminaba sin repararlo.
        """
        actual = [{"chain": "dstnat", "action": "dst-nat", "in-interface": "ether1",
                   "protocol": "tcp", "dst-port": "443", "to-addresses": "10.20.66.10",
                   "src-address": "192.0.2.0/24", "comment": "netlabs-publica tcp/443",
                   ".id": "*1"}]
        ops = converge._nat_ops(self.nodo(),
                                [{"in": "lan", "protocol": "tcp", "dst_port": 443,
                                  "to": "10.20.66.10"}], actual)
        self.assertEqual([o["method"] for o in ops], ["PUT", "DELETE"])
        self.assertEqual(ops[1]["path"], "/rest/ip/firewall/nat/*1")

    def test_el_resolutor_se_escribe_solo_si_cambia(self):
        """El resolutor sale del entorno y sólo se escribe cuando difiere (ADR 0024).

        Lo que faltaba se escribe; lo que ya está —una segunda pasada con lo mismo que se
        acaba de escribir— no se vuelve a escribir: es la idempotencia que el `apply` promete.
        """
        entorno = {"servers": ["9.9.9.9", "1.1.1.1"]}
        ops = converge._dns_ops(
            {"enabled": True}, {"servers": "", "allow-remote-requests": "false"}, entorno)
        self.assertEqual([o["body"] for o in ops],
                         [{"servers": "9.9.9.9,1.1.1.1"}, {"allow-remote-requests": "yes"}])
        self.assertEqual(
            converge._dns_ops({"enabled": True},
                              {"servers": "9.9.9.9,1.1.1.1", "allow-remote-requests": "true"},
                              entorno),
            [])

    def test_un_router_que_resuelve_y_el_entorno_no_tiene_resolutor_se_dice(self):
        """Si el laboratorio resuelve y el entorno no declara `dns.servers`, es un fallo.

        Inventar una dirección sería mentir sobre con qué resuelve el sitio: el motor para
        y lo dice en vez de dejar a los routers preguntando al vacío (ADR 0024).
        """
        with self.assertRaises(converge.LabError) as ctx:
            converge._dns_ops({"enabled": True}, {}, None)
        self.assertIn("no declara `dns.servers`", str(ctx.exception))


class ElResolutorQueDaLaRed(unittest.TestCase):
    """El router que resuelve anuncia al propio router por DHCP: el invitado no se toca.

    Un puesto que aprende su dirección del router aprende también, en la opción de
    servidor DNS de la red servida, a quién preguntar. Es el router el que reenvía por la
    salida de la sede, así que el invitado queda resuelto sin escribirle nada dentro
    (ADR 0024).
    """

    @staticmethod
    def nodo(resuelve=True):
        configure: dict[str, object] = {
            "addresses": [{"network": "lan", "address": "10.0.0.1/24"}],
            "dhcp_server": [{"network": "lan", "pool": "10.0.0.100-10.0.0.199",
                             "gateway": "10.0.0.1"}],
        }
        if resuelve:
            configure["dns"] = {"enabled": True}
        return {"name": "rta1", "role": "rta1", "type": "router",
                "interfaces": [{"network": "lan", "index": 0}],
                "networks": [{"name": "lan", "address": "10.0.0.0/24"}],
                "configure": configure}

    def test_la_red_servida_anuncia_al_router_cuando_resuelve(self):
        nodo = self.nodo()
        ops = converge._dhcp_ops(nodo, nodo["configure"]["dhcp_server"], {})
        red = next(o for o in ops if o["path"] == "/rest/ip/dhcp-server/network")
        self.assertEqual(red["body"]["dns-server"], "10.0.0.1")

    def test_un_router_que_no_resuelve_no_anuncia_resolutor(self):
        """Sin `dns`, la red servida no anuncia servidor de nombres: no se inventa uno.

        Anunciar un resolutor que no atiende dejaría a los puestos preguntando al vacío;
        el motor sólo lo anuncia cuando el router resuelve (ADR 0024).
        """
        nodo = self.nodo(resuelve=False)
        ops = converge._dhcp_ops(nodo, nodo["configure"]["dhcp_server"], {})
        red = next(o for o in ops if o["path"] == "/rest/ip/dhcp-server/network")
        self.assertNotIn("dns-server", red["body"])

    def test_lo_ya_anunciado_no_se_vuelve_a_escribir(self):
        """Con la red servida ya anunciando al router, la segunda pasada no escribe nada.

        El anuncio ya puesto se compara —sin espacios de más— y, si coincide, no se toca.
        """
        nodo = self.nodo()
        actual = {"dhcp_networks": [
            {"address": "10.0.0.0/24", "gateway": "10.0.0.1", "dns-server": "10.0.0.1",
             ".id": "*1"}],
            "dhcp_servers": [{"name": "netlabs-lan", "interface": "ether1",
                              "address-pool": "netlabs-lan", ".id": "*2"}],
            "pools": [{"name": "netlabs-lan", "ranges": "10.0.0.100-10.0.0.199", ".id": "*3"}]}
        self.assertEqual(
            converge._dhcp_ops(nodo, nodo["configure"]["dhcp_server"], actual), [])

    def test_el_anuncio_es_la_direccion_del_router_y_no_la_puerta(self):
        """El DHCP anuncia al router que resuelve, no a la puerta si es de otro equipo.

        Con `gateway: 10.0.0.1` y el router en `10.0.0.2`, anunciar la puerta mandaría
        a los puestos a preguntar a un equipo que no atiende DNS: el motor anuncia la
        dirección del propio router en esa red.
        """
        nodo = self.nodo()
        nodo["configure"]["addresses"] = [{"network": "lan", "address": "10.0.0.2/24"}]
        nodo["configure"]["dhcp_server"][0]["gateway"] = "10.0.0.1"
        ops = converge._dhcp_ops(nodo, nodo["configure"]["dhcp_server"], {})
        red = next(o for o in ops if o["path"] == "/rest/ip/dhcp-server/network")
        self.assertEqual(red["body"]["gateway"], "10.0.0.1")
        self.assertEqual(red["body"]["dns-server"], "10.0.0.2")

    def test_apagar_el_dns_retira_el_anuncio_aunque_cambie_la_puerta(self):
        """Sin `dns`, el anuncio viejo se retira aunque la puerta nueva sea otra.

        Comparar el anuncio sólo con la puerta nueva dejaba puesto un resolutor que ya
        no responde cuando las dos cosas cambiaban en la misma declaración.
        """
        nodo = self.nodo(resuelve=False)
        nodo["configure"]["dhcp_server"][0]["gateway"] = "10.0.0.2"
        actual = {"dhcp_networks": [
            {"address": "10.0.0.0/24", "gateway": "10.0.0.1", "dns-server": "10.0.0.1",
             ".id": "*1"}]}
        ops = converge._dhcp_ops(nodo, nodo["configure"]["dhcp_server"], actual)
        red = next(o for o in ops if o["path"] == "/rest/ip/dhcp-server/network/*1")
        self.assertEqual(red["body"], {"gateway": "10.0.0.2", "dns-server": ""})

    def test_apagar_el_dns_sin_anuncio_previo_no_escribe_nada(self):
        """Si no hay anuncio que retirar, apagar el DNS no produce ninguna escritura."""
        nodo = self.nodo(resuelve=False)
        actual = {"dhcp_networks": [
            {"address": "10.0.0.0/24", "gateway": "10.0.0.1", ".id": "*1"}],
            "dhcp_servers": [{"name": "netlabs-lan", "interface": "ether1",
                              "address-pool": "netlabs-lan", ".id": "*2"}],
            "pools": [{"name": "netlabs-lan", "ranges": "10.0.0.100-10.0.0.199", ".id": "*3"}]}
        self.assertEqual(
            converge._dhcp_ops(nodo, nodo["configure"]["dhcp_server"], actual), [])


class LaEscuchaDeLosRegistros(unittest.TestCase):
    """La vista escucha los registros de los equipos, y sólo se toca lo que cambió.

    La variable que lo enciende se lee con el resto de la configuración del servicio, y cada
    variable dice si su cambio exige reiniciarlo: el motor no lleva su propia lista de nombres
    que reinician, se lo pregunta a quien lo sabe (ADR 0021).
    """

    API = "http://127.0.0.1:8000/v1"
    DECLARADO = {"recoger": True, "puerto": 514}

    @staticmethod
    def configs(escucha="0", puerto="514", reinicio=True):
        return [{"name": "Syslog.EnableListener", "value": escucha, "needServerRestart": reinicio},
                {"name": "Syslog.ListenPort", "value": puerto, "needServerRestart": reinicio}]

    def plan(self, declarado=None, actuales=None, escuchando=None):
        return converge.netxms_registro_ops(
            self.DECLARADO if declarado is None else declarado, actuales, self.API, escuchando)

    def test_una_escucha_apagada_se_enciende_y_pide_reinicio(self):
        plan = self.plan(actuales=self.configs(escucha="0"))
        self.assertEqual([o["effect"] for o in plan["ops"]],
                         ["que la vista escuche los registros de los equipos"])
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"]), {"value": "1"})
        self.assertIn("/server-config/Syslog.EnableListener", " ".join(plan["ops"][0]["cmd"]))
        self.assertIn("PUT", " ".join(plan["ops"][0]["cmd"]))
        self.assertTrue(plan["reiniciar"])

    def test_una_escucha_ya_encendida_no_produce_ni_llamada_ni_reinicio(self):
        plan = self.plan(actuales=self.configs(escucha="1"))
        self.assertEqual(plan["ops"], [])
        self.assertFalse(plan["reiniciar"])

    def test_el_valor_correcto_con_la_escucha_apagada_reinicia(self):
        """El agujero que se midió: escribir el valor y cortarse antes de reiniciar.

        La vista no tiene ningún campo que diga «esto está escrito y todavía no en vigor», así que
        el valor correcto no demuestra nada: manda que haya alguien escuchando el puerto. Sin esto,
        la pasada siguiente vería el valor correcto y no reiniciaría jamás.
        """
        plan = self.plan(actuales=self.configs(escucha="1"), escuchando=False)
        self.assertEqual(plan["ops"], [])
        self.assertTrue(plan["reiniciar"])

    def test_el_valor_correcto_con_la_escucha_en_pie_no_toca_nada(self):
        plan = self.plan(actuales=self.configs(escucha="1"), escuchando=True)
        self.assertEqual(plan["ops"], [])
        self.assertFalse(plan["reiniciar"])

    def test_sin_poder_medir_la_escucha_no_se_reinicia_a_ciegas(self):
        """Un `ss` que no está o que falla no es excusa para reiniciar el servicio en cada pasada."""
        plan = self.plan(actuales=self.configs(escucha="1"), escuchando=None)
        self.assertEqual(plan["ops"], [])
        self.assertFalse(plan["reiniciar"])

    def test_apagada_y_sin_escucha_no_reinicia_por_la_medida(self):
        """La medida sólo empuja a reiniciar cuando el entorno pidió escuchar, no cuando pidió callar."""
        plan = self.plan(declarado={"recoger": False}, actuales=self.configs(escucha="0"),
                         escuchando=False)
        self.assertEqual(plan["ops"], [])
        self.assertFalse(plan["reiniciar"])

    def test_el_puerto_efectivo_es_el_declarado(self):
        """Con puerto declarado se mide ese: es el que el plan escribe, y el que la vista usará."""
        self.assertEqual(converge.netxms_registro_puerto({"puerto": 1514}), 1514)

    def test_sin_puerto_declarado_los_dos_extremos_usan_el_de_fabrica(self):
        """Sin puerto en el entorno, emisor y receptor coinciden en el de fábrica.

        Es la diferencia que se colaba: el plan mandaba los registros a 514 mientras la
        escucha se medía —y se dejaba— en el puerto que la vista tuviera guardado. El `apply`
        quedaba en verde y no llegaba una línea.
        """
        self.assertEqual(converge.netxms_registro_puerto({}), 514)
        self.assertEqual(identity.destino_de_registro(
            {"invitados": [{"vmid": 102, "name": "svc1"}]},
            {"management": {"guest": "svc1", "address_space": "10.30.0.0/16"},
             "observabilidad": {"registro": {"recoger": True}}})["puerto"], 514)

    def test_sin_puerto_declarado_se_escribe_el_de_fabrica_en_la_vista(self):
        """El receptor converge al mismo puerto al que manda el emisor, no al que tuviera.

        Una vista guardada en 1514 con el entorno sin puerto es una escucha que el emisor no
        usa: se corrige en vez de darla por buena.
        """
        plan = self.plan(declarado={"recoger": True},
                         actuales=self.configs(escucha="1", puerto="1514"))
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"]), {"value": "514"})
        self.assertIn("Syslog.ListenPort", " ".join(plan["ops"][0]["cmd"]))
        self.assertTrue(plan["reiniciar"])

    def test_sin_puerto_declarado_y_la_vista_en_el_de_fabrica_no_escribe_nada(self):
        plan = self.plan(declarado={"recoger": True},
                         actuales=self.configs(escucha="1", puerto="514"), escuchando=True)
        self.assertEqual(plan["ops"], [])
        self.assertFalse(plan["reiniciar"])

    def test_un_puerto_distinto_se_corrige(self):
        plan = self.plan(actuales=self.configs(escucha="1", puerto="1514"))
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"]), {"value": "514"})
        self.assertIn("Syslog.ListenPort", " ".join(plan["ops"][0]["cmd"]))

    def test_el_puerto_del_api_sale_de_su_direccion_con_un_analizador(self):
        """El puerto no se parte a mano: una dirección sin puerto y una IPv6 entre corchetes son válidas.

        Demuestra que `http://127.0.0.1/v1` no deja el puerto sin leer —`split(':')[1]` no existía
        y paraba cualquier `apply` con registro— y que `http://[::1]:8000/v1` da 8000 en vez de una
        cadena vacía: sin puerto explícito manda el del esquema, como haría un cliente HTTP.
        """
        self.assertEqual(converge.netxms_puerto_api("http://127.0.0.1:8000/v1"), 8000)
        self.assertEqual(converge.netxms_puerto_api("http://127.0.0.1/v1"), 80)
        self.assertEqual(converge.netxms_puerto_api("https://127.0.0.1/v1"), 443)
        self.assertEqual(converge.netxms_puerto_api("http://[::1]:8000/v1"), 8000)

    def test_la_espera_compara_el_puerto_entero(self):
        """`:80` no puede dar por bueno un `:8080`: la espera filtra por el puerto completo.

        Demuestra que la comprobación de vuelta no acepta una coincidencia parcial —otro servicio
        escuchando en `8000` o `8080` haría imprimir `LISTO` con el API todavía sin atender, y el
        `apply` acabaría en verde con la vista muerta—.
        """
        guion = " ".join(converge.netxms_espera_cmd(80))
        self.assertIn("sport = :80", guion)
        self.assertNotIn("grep -q :80", guion)

    def test_una_variable_que_no_exige_reinicio_no_reinicia(self):
        plan = self.plan(actuales=self.configs(escucha="0", reinicio=False))
        self.assertEqual(len(plan["ops"]), 1)
        self.assertFalse(plan["reiniciar"])

    def test_una_variable_que_no_se_pudo_leer_se_reinicia_por_si_acaso(self):
        """Ante la duda, que el cambio surta efecto: creer encendido lo que está apagado engaña."""
        plan = self.plan(actuales=[])
        self.assertEqual(len(plan["ops"]), 2)
        self.assertTrue(plan["reiniciar"])

    def test_apagarla_tambien_es_converger(self):
        plan = self.plan(declarado={"recoger": False}, actuales=self.configs(escucha="1"))
        self.assertEqual(json.loads(plan["ops"][0]["cuerpo"]), {"value": "0"})
        self.assertIn("deje de escuchar", plan["ops"][0]["effect"])

    def test_sin_declaracion_no_se_toca_nada(self):
        self.assertEqual(self.plan(declarado={}, actuales=self.configs()),
                         {"ops": [], "reiniciar": False})

    def test_el_reinicio_dice_que_cambio(self):
        # La unidad es la que el sitio instala y administra (`a_bootstrap`), no un alias que
        # el paquete pueda no traer: reiniciar otra deja el cambio guardado sin entrar en vigor.
        cmd = " ".join(converge.netxms_reinicio_cmd())
        self.assertIn("systemctl restart netxms-server", cmd)
        self.assertIn("CAMBIO:1", cmd)


class LosGuionesQueSeLlevanElTestigo(unittest.TestCase):
    """Todo guion que entrega el testigo por el descriptor 3 tiene que cerrar su heredoc.

    Medido: al `EOF` que cierra le faltaba su salto de línea —quedó pegado a la cabecera— y el
    heredoc se lo tragó todo: la llamada de dentro no llegaba a ejecutarse y el guion terminaba
    con éxito y sin salida. El motor leía «nada» de la vista y volvía a escribir en cada pasada
    creyendo que aún no estaba escrito, sin que nada fallara. Por eso se mira el guion.
    """

    API = "http://127.0.0.1:8000/v1"

    def guiones(self):
        """Los guiones que hablan con la vista llevándose el testigo por dentro."""
        return {
            "leer la configuración del servicio": converge.netxms_configs_cmd(self.API),
            "escribir una variable del servicio": converge.netxms_config_cmd(
                self.API, converge.NETXMS_REGISTRO_ESCUCHA
            ),
            "leer un objeto": converge.netxms_objeto_cmd(self.API, 7),
            "dar de alta un equipo": converge.netxms_crear_cmd(self.API),
            "esperar al agente en un nodo final": converge.netxms_agente_cmd(
                self.API, 7, 30, espera=1
            ),
        }

    def test_la_cabecera_entrega_el_testigo_leido_de_la_entrada(self):
        for nombre, cmd in self.guiones().items():
            with self.subTest(guion=nombre):
                lineas = cmd[2].strip("'").split("\n")
                self.assertTrue(any(l.startswith("IFS= read -r t") for l in lineas),
                                f"{nombre}: el testigo ya no se lee de la entrada")
                self.assertIn("Authorization: Bearer $t", lineas,
                              f"{nombre}: la cabecera no entrega lo que se leyó")

    def test_el_heredoc_se_cierra_solo_en_su_linea_y_antes_de_la_llamada(self):
        for nombre, cmd in self.guiones().items():
            with self.subTest(guion=nombre):
                lineas = cmd[2].strip("'").split("\n")
                abren = [i for i, linea in enumerate(lineas) if "<<EOF" in linea]
                self.assertTrue(abren, f"{nombre}: no lleva testigo por descriptor")
                # El cierre va solo en su línea —si no, el heredoc se traga la llamada— y la
                # llamada queda justo detrás. Se busca el heredoc en vez de contar líneas
                # desde el principio: un guion que reintenta lo prepara dentro de su vuelta.
                for i in abren:
                    self.assertEqual(lineas[i + 2], "EOF",
                                     f"{nombre}: el cierre no está solo, así que el heredoc "
                                     "traga la llamada")
                    self.assertIn("curl", lineas[i + 3],
                                  f"{nombre}: la llamada no queda detrás del cierre")

    def test_el_testigo_se_vuelve_a_preparar_en_cada_vuelta(self):
        """Un descriptor preparado una sola vez deja sin cabecera a las vueltas siguientes.

        Medido: el heredoc del descriptor se consume al leerlo —en el `sh` de Debian es una
        tubería—, así que la primera consulta se lleva el `Authorization` y las siguientes
        salen sin él. Un guion que reintenta tiene que preparar el descriptor **dentro** de
        la vuelta, o el agente que aparezca después de la primera no se puede comprobar.
        """
        for nombre, cmd in self.guiones().items():
            with self.subTest(guion=nombre):
                lineas = cmd[2].strip("'").split("\n")
                vueltas = [i for i, linea in enumerate(lineas) if linea.startswith("while ")]
                if not vueltas:
                    continue
                preparado = next(i for i, linea in enumerate(lineas) if "<<EOF" in linea)
                self.assertGreater(preparado, vueltas[0],
                                   f"{nombre}: el descriptor se prepara una sola vez, así que "
                                   "las vueltas siguientes consultan sin Authorization")


class LaVistaMiraPorDentroAlNodoFinal(unittest.TestCase):
    """P2 de la observabilidad (ADR 0019): el agente de la vista en el nodo final Linux.

    El motor no fuerza el sondeo —el API de esta versión no lo tiene: `POST
    /objects/{id}/poll/{tipo}` responde 404, medido en el P0—, así que **espera con
    tope** a que el poll de configuración de la vista vea el agente, y agotar el tope es
    un fallo que se dice. Un nodo cuya ficha ya lo dice no produce ninguna llamada: el
    segundo `apply` no escribe.
    """

    def nodo(self, role="wsp1", tipo="workstation"):
        return {"role": role, "name": role, "type": tipo, "netxms_address": "10.50.55.50",
                "configure": {"agente": {"enabled": True}}}

    def censo(self, role="wsp1", id_objeto=7, direccion="10.50.55.50"):
        return [{"id": id_objeto, "name": role, "ipAddress": {"address": direccion}}]

    def ficha(self, id_objeto=7, agente=False):
        return [{"id": id_objeto, "capabilities": {"isNativeAgent": agente}}]

    def test_sin_el_area_encendida_no_hay_nada_que_esperar(self):
        nodo = self.nodo()
        nodo["configure"] = {}
        self.assertEqual(
            converge.netxms_agente_ops([nodo], self.censo(), [], "http://vista/api/v1", 30), [])

    def test_un_equipo_de_red_no_lleva_agente(self):
        # El agente es de los nodos finales Linux: en un equipo de red no hay nada que
        # activar (ADR 0019), y por eso el tipo lo deja fuera.
        self.assertEqual(
            converge.netxms_agente_ops([self.nodo(tipo="router")], self.censo(), [],
                                       "http://vista/api/v1", 30), [])

    def test_un_nodo_que_la_vista_ya_ve_no_pide_nada(self):
        self.assertEqual(
            converge.netxms_agente_ops([self.nodo()], self.censo(), self.ficha(agente=True),
                                       "http://vista/api/v1", 30), [])

    def test_un_nodo_que_la_vista_no_ve_pide_esperar_con_tope(self):
        ops = converge.netxms_agente_ops([self.nodo()], self.censo(), self.ficha(),
                                         "http://vista/api/v1", 30)
        self.assertEqual(len(ops), 1)
        # La orden dice qué se espera y de quién, y mira la ficha del objeto correcto.
        self.assertIn("wsp1", ops[0]["effect"])
        self.assertIn("10.50.55.50", ops[0]["effect"])
        self.assertIn("CPU, memoria, disco y procesos", ops[0]["effect"])
        self.assertIn("/objects/7", ops[0]["cmd"][2])
        self.assertIn("isNativeAgent", ops[0]["cmd"][2])

    def test_el_sondeo_del_agente_agota_el_tope_y_lo_dice(self):
        # Agotar el tope es un fallo, no un aviso: el sondeo sale con error y con el
        # motivo delante —el equipo, el tiempo esperado y el intervalo del que salió—, y
        # quien lo ejecuta falla. El tope es una **hora límite** —se fija el instante de
        # fin (intervalo + colchón = 30 + 60) y se sondea hasta él—, no un número fijo de
        # vueltas que dejaría crecer el tiempo total con el de cada consulta.
        script = converge.netxms_agente_cmd("http://vista/api/v1", 7, 30, espera=1)[2]
        self.assertIn("fin=$(( $(date +%s) + 90 ))", script)
        self.assertIn('while [ "$(date +%s)" -lt "$fin" ]', script)
        self.assertIn("no ha visto el agente", script)
        self.assertIn("en 90 s (sondea cada 30 s)", script)
        self.assertIn("exit 1", script)
        # Y no espera a ciegas: se sale en el instante en que la ficha lo dice.
        self.assertIn("exit 0", script)
        # Cada consulta se limita al **menor** entre su propio tope y lo que reste: con
        # sólo el resto, una petición aceptada que no responde se llevaría la espera entera
        # y el bucle ya no volvería a consultar. La pausa se recorta a lo que reste.
        tope_consulta = converge.NETXMS_CONSULTA_TOPE
        self.assertIn(f"consulta=$(( resto < {tope_consulta} ? resto : {tope_consulta} ))",
                      script)
        self.assertIn('--max-time "$consulta"', script)
        self.assertNotIn('--max-time "$resto"', script)
        self.assertIn('sleep "$pausa"', script)

    def test_el_tope_se_deriva_del_intervalo_leido(self):
        # El tope es el intervalo **más el colchón**, no el intervalo a secas ni una cifra
        # fija: la creencia de que la vista sondeaba cada ~30 s dejaba el tope por debajo
        # del intervalo real (una hora) y la espera fallaba siempre. Con otro intervalo, el
        # tope cambia con él.
        for intervalo in (60, 600, 3600):
            with self.subTest(intervalo=intervalo):
                script = converge.netxms_agente_cmd("http://vista/api/v1", 7, intervalo,
                                                    espera=15)[2]
                self.assertIn(f"fin=$(( $(date +%s) + {intervalo + 60} ))", script)
                self.assertIn(f"(sondea cada {intervalo} s)", script)

    def test_sin_lectura_valida_el_intervalo_cae_al_defecto_del_servicio(self):
        # Si la vista no expone la variable, se espera por el defecto del servicio (una
        # hora, medido), no por una cifra inventada ni por los ~30 s que se creían.
        for actuales in (None, [], [{"name": "Otra.Variable", "value": "5"}],
                         [{"name": converge.NETXMS_SONDEO_INTERVALO, "value": "no-es-un-numero"}]):
            with self.subTest(actuales=actuales):
                self.assertEqual(converge.netxms_sondeo_intervalo(actuales),
                                 converge.NETXMS_SONDEO_INTERVALO_POR_DEFECTO)

    def test_el_intervalo_se_lee_de_la_configuracion_de_la_vista(self):
        # El intervalo no se supone: se lee de la configuración del servicio, de la misma
        # lectura que devuelve las demás variables.
        actuales = [
            {"name": "Syslog.EnableListener", "value": "true"},
            {"name": converge.NETXMS_SONDEO_INTERVALO, "value": "3600"},
        ]
        self.assertEqual(converge.netxms_sondeo_intervalo(actuales), 3600)

    def test_un_nodo_que_todavia_no_esta_en_la_vista_no_pide_nada(self):
        # Su alta la hizo esta misma pasada: su ficha no existe todavía, y pedir el
        # sondeo de un objeto que no está sería errar por adelantado.
        self.assertEqual(
            converge.netxms_agente_ops([self.nodo()], [], [], "http://vista/api/v1", 30), [])

    def test_la_segunda_pasada_no_escribe(self):
        # El poll de configuración ya lo ha visto y la ficha lo dice: el motor no vuelve
        # a pedir nada. La primera pasada, con la ficha mintiendo, sí pedía esperar.
        primera = converge.netxms_agente_ops([self.nodo()], self.censo(), self.ficha(),
                                             "http://vista/api/v1", 30)
        segunda = converge.netxms_agente_ops([self.nodo()], self.censo(), self.ficha(agente=True),
                                             "http://vista/api/v1", 30)
        self.assertEqual(len(primera), 1)
        self.assertEqual(segunda, [])


class ElAgenteSeExpandeYNoSeRepite(unittest.TestCase):
    """El área `agente` de un nodo final, expandida y convergida dos veces seguidas.

    Demuestra las dos mitades de la idempotencia de P2: la primera pasada pide escribir
    —el repositorio del sitio, el paquete, su configuración y su servicio—, y la segunda,
    con lo declarado ya dentro del invitado, **no pide nada**. El motor no estrena una vía
    de escritura: el agente se converge con los mismos verbos que cualquier Linux.
    """

    def test_la_segunda_pasada_no_pide_escribir_nada(self):
        env = entorno()
        configure = {"agente": {"enabled": True}}
        identity._expandir_agente(configure, env)
        # El área declarada sigue viéndose en la ficha del nodo; lo que se expande son
        # las otras cuatro, no se sustituye lo que declaró el laboratorio.
        self.assertEqual(configure["agente"], {"enabled": True})
        repo = configure["repositories"][0]
        fichero = configure["files"][0]
        self.assertEqual(repo["name"], "netxms")
        self.assertEqual(fichero["path"], identity.NXAGENTE_CONF)
        nodo = {"role": "wsp1", "name": "wsp1", "type": "workstation",
                "configure": configure}

        primera = converge.linux_ops(nodo, {"hostname": "wsp1"})
        self.assertTrue(primera)
        efectos = " · ".join(op["effect"] for op in primera)
        self.assertIn("repositorio netxms", efectos)
        self.assertIn("netxms-agent", efectos)
        self.assertIn(identity.NXAGENTE_CONF, efectos)

        estado = {
            "hostname": "wsp1",
            "repositories": {"netxms": converge._repo_line(repo) + "\n"},
            "repos_ok": {"netxms": converge._marca_de_lo_puesto(repo)},
            "packages": {"netxms-agent": "7.0.5-1+trixie"},
            "files": {fichero["path"]: converge._sha256(fichero["content"])},
            "modes": {fichero["path"]: "644"},
            # El sondeo de una segunda pasada ya convergida trae dos hechos más, y los dos
            # hacen falta para que el estado no mienta. El servicio quedó `enabled` (lo dejó
            # su propia alta) y su configuración quedó **releída**: la unidad sólo vuelve a
            # leer el fichero con el `try-restart`, y haberlo escrito no es que lo haya
            # releído. Por eso el motor guarda aparte la marca de la recarga completada, y
            # un fichero que coincide **sin** su marca no es «ya convergido»: es una pasada
            # que se cortó antes de reiniciar, y entonces el motor debe volver a pedirlo
            # (el valor escrito no demuestra el efecto — ADR 0021). Sin estas dos claves el
            # `estado` describiría un interior a medias, no uno limpio.
            "reloads": {fichero["path"]: converge._sha256(fichero["content"])},
            "enabled": {"netxms-agent": "enabled"},
            "services": {"netxms-agent": "active"},
        }
        self.assertEqual(converge.linux_ops(nodo, estado), [])


class ApagarElAgenteDeLaVista(unittest.TestCase):
    """El área `agente` apagada no es lo mismo que no declararla: es darlo de baja.

    Un nodo que lo tenía encendido de una declaración anterior se quedaría con el servicio
    activo y habilitado para siempre —la vista seguiría leyéndole las métricas— porque el
    área apagada no se expandía a nada. La diferencia se declara (el servicio de baja) y se
    converge con el mismo verbo que cualquier Linux; y no se vuelve a instalar el paquete ni
    a escribir la configuración, que apagar no necesita.
    """

    def _nodo(self):
        configure = {"agente": {"enabled": False}}
        identity._expandir_agente(configure, entorno())
        return {"role": "wsp1", "name": "wsp1", "type": "workstation", "configure": configure}

    def test_el_area_apagada_solo_declara_el_servicio_de_baja(self):
        configure = {"agente": {"enabled": False}}
        identity._expandir_agente(configure, entorno())
        # El área declarada sigue viéndose, y lo único que añade es el servicio apagado.
        self.assertEqual(configure["agente"], {"enabled": False})
        self.assertEqual(configure["services"], {identity.NXAGENTE_SERVICIO: False})
        for area in ("repositories", "packages", "files"):
            self.assertNotIn(area, configure)

    def test_un_agente_en_pie_se_da_de_baja(self):
        ops = converge.linux_ops(self._nodo(), {"hostname": "wsp1",
                                                "services": {"netxms-agent": "active"},
                                                "enabled": {"netxms-agent": "enabled"}})
        self.assertEqual(len(ops), 1)
        self.assertIn("netxms-agent", ops[0]["effect"])
        self.assertIn("de baja", ops[0]["effect"])
        self.assertIn("disable --now netxms-agent", ops[0]["cmd"][2])

    def test_un_agente_que_ya_esta_apagado_no_pide_nada(self):
        # La segunda pasada del mismo plan no escribe: es lo que hace que apagar converja.
        self.assertEqual(
            converge.linux_ops(self._nodo(), {"hostname": "wsp1",
                                              "services": {"netxms-agent": "inactive"},
                                              "enabled": {"netxms-agent": "disabled"}}), [])

    def test_un_servicio_que_no_llego_a_instalarse_no_se_manda_apagar(self):
        """Una unidad que no existe no está habilitada: `is-enabled` la llama `not-found`.

        Medido en Debian 13: sin esto, un nodo que declara `agente: {enabled: false}` y
        nunca tuvo el paquete generaba un `systemctl disable --now` que sale con error por
        apagar lo que no está, y el `apply` se paraba en un nodo ya como debía estar.
        """
        self.assertEqual(
            converge.linux_ops(self._nodo(), {"hostname": "wsp1",
                                              "services": {"netxms-agent": "inactive"},
                                              "enabled": {"netxms-agent": "not-found"}}), [])


class ElRouterCuentaLoQuePasa(unittest.TestCase):
    """El área `logging`: el equipo manda sus registros al servicio de gestión (ADR 0061).

    El laboratorio dice **si** cuenta lo que pasa; a dónde y por qué puerto lo declara el
    sitio. El destino es la dirección de gestión del invitado del servicio, derivada de su
    vmid: no hay ninguna dirección escrita en un YAML.
    """

    @staticmethod
    def registro():
        return {"destino": "10.30.0.103", "puerto": 514}

    @staticmethod
    def accion(destino="10.30.0.103", puerto="514"):
        return [{"name": "netlabsSyslog", "target": "remote", "remote": destino,
                 "remote-port": puerto, ".id": "*1"}]

    @staticmethod
    def reglas(temas=converge.LOGGING_TEMAS, action="netlabsSyslog", **extra):
        return [{"topics": t, "action": action, ".id": f"*{i + 2}", **extra}
                for i, t in enumerate(temas)]

    def test_sin_el_area_el_motor_no_toca_el_registro(self):
        # La frontera: no declarar `logging` no es mandar los registros a la memoria.
        self.assertEqual(converge._logging_ops({}, self.registro(), [], []), [])

    def test_la_primera_pasada_crea_el_destino_y_una_regla_por_tema(self):
        ops = converge._logging_ops({"enabled": True}, self.registro(), [], [])
        self.assertEqual([o["method"] for o in ops], ["POST"] * 5)
        self.assertEqual(ops[0]["path"], "/rest/system/logging/action/add")
        self.assertEqual(ops[0]["body"],
                         {"name": "netlabsSyslog", "target": "remote",
                          "remote": "10.30.0.103", "remote-port": "514"})
        for op, tema in zip(ops[1:], converge.LOGGING_TEMAS):
            self.assertEqual(op["path"], "/rest/system/logging/add")
            self.assertEqual(op["body"], {"topics": tema, "action": "netlabsSyslog"})

    def test_la_segunda_pasada_con_lo_escrito_no_escribe_nada(self):
        self.assertEqual(
            converge._logging_ops({"enabled": True}, self.registro(),
                                  self.reglas(), self.accion()), [])

    def test_el_orden_de_las_reglas_no_es_un_cambio(self):
        desordenadas = self.reglas()[-1:] + self.reglas()[:-1]
        self.assertEqual(
            converge._logging_ops({"enabled": True}, self.registro(),
                                  desordenadas, self.accion()), [])

    def test_cambiar_el_destino_reescribe_la_accion(self):
        ops = converge._logging_ops({"enabled": True}, self.registro(),
                                    self.reglas(), self.accion(destino="10.30.0.9"))
        self.assertEqual([o["method"] for o in ops], ["PATCH"])
        self.assertEqual(ops[0]["body"],
                         {"target": "remote", "remote": "10.30.0.103", "remote-port": "514"})

    def test_un_destino_que_guarda_en_memoria_se_devuelve_al_sitio(self):
        # `target=memory` deja los registros dentro del equipo: la dirección y el puerto son
        # correctos y aun así no sale una línea. La acción se converge entera.
        memoria = self.accion()
        memoria[0]["target"] = "memory"
        ops = converge._logging_ops({"enabled": True}, self.registro(),
                                    self.reglas(), memoria)
        self.assertEqual([o["method"] for o in ops], ["PATCH"])
        self.assertEqual(ops[0]["body"]["target"], "remote")

    def test_una_regla_con_regex_no_es_una_regla_que_cuente(self):
        # RouterOS no ejecuta la acción para un mensaje que no casa con el `regex`: la regla
        # existe, dice `firewall` y no manda nada. Se reescribe sin el filtro.
        filtrada = ([r for r in self.reglas() if r["topics"] != "firewall"]
                    + [{"topics": "firewall", "action": "netlabsSyslog", ".id": "*9",
                        "regex": "^NO_COINCIDE$"}])
        ops = converge._logging_ops({"enabled": True}, self.registro(),
                                    filtrada, self.accion())
        self.assertEqual([(o["method"], o["path"]) for o in ops][0],
                         ("DELETE", "/rest/system/logging/*9"))
        creadas = [o for o in ops if o["method"] == "POST"]
        self.assertEqual(len(creadas), 1)
        self.assertEqual(creadas[0]["body"], {"topics": "firewall", "action": "netlabsSyslog"})

    def test_un_regex_vacio_no_es_un_filtro(self):
        # El API devuelve la regla escrita sin `regex` con el campo vacío: eso no es una
        # restricción, y reescribirla en cada pasada rompería la idempotencia.
        sin_filtro = self.reglas()
        sin_filtro[0]["regex"] = ""
        self.assertEqual(
            converge._logging_ops({"enabled": True}, self.registro(),
                                  sin_filtro, self.accion()), [])

    def test_una_regla_con_un_tema_de_mas_se_retira(self):
        # Dentro de lo declarado, lo que sobra se quita: una regla de `debug` mandaría a
        # la vista lo que nadie pidió y el registro dejaría de ser legible.
        con_debug = self.reglas() + [{"topics": "debug", "action": "netlabsSyslog",
                                      ".id": "*9"}]
        ops = converge._logging_ops({"enabled": True}, self.registro(),
                                    con_debug, self.accion())
        self.assertEqual([(o["method"], o["path"]) for o in ops],
                         [("DELETE", "/rest/system/logging/*9")])

    def test_una_regla_con_varios_temas_se_reescribe_por_temas(self):
        # Medido en RouterOS: una regla con cinco temas no recibe una línea que sólo
        # lleva dos, así que la regla con varios temas es una que no manda nada.
        ops = converge._logging_ops({"enabled": True}, self.registro(),
                                    [{"topics": "error,warning",
                                      "action": "netlabsSyslog", ".id": "*9"}],
                                    self.accion())
        self.assertEqual([o["method"] for o in ops], ["DELETE"] + ["POST"] * 4)

    def test_una_segunda_regla_para_el_mismo_tema_se_retira(self):
        repetidas = self.reglas() + [{"topics": "error", "action": "netlabsSyslog",
                                      ".id": "*9"}]
        ops = converge._logging_ops({"enabled": True}, self.registro(),
                                    repetidas, self.accion())
        self.assertEqual([(o["method"], o["path"]) for o in ops],
                         [("DELETE", "/rest/system/logging/*9")])

    def test_una_regla_apagada_se_vuelve_a_escribir(self):
        apagada = [{"topics": "firewall", "action": "netlabsSyslog", ".id": "*9",
                    "disabled": "true"}]
        ops = converge._logging_ops({"enabled": True}, self.registro(),
                                    apagada, self.accion())
        self.assertEqual(ops[0]["method"], "DELETE")
        self.assertEqual(sum(o["method"] == "POST" for o in ops), 4)

    def test_una_regla_ajena_no_se_toca(self):
        ajenas = [{"topics": "info", "action": "memory", ".id": "*9"}]
        self.assertEqual(
            converge._logging_ops({"enabled": True}, self.registro(),
                                  ajenas + self.reglas(), self.accion()), [])

    def test_apagar_el_area_retira_sus_reglas_y_su_destino(self):
        # Un destino se retira después de las reglas que lo citan: al revés RouterOS
        # puede negarse a borrar una acción que alguien usa.
        ops = converge._logging_ops({"enabled": False}, None,
                                    self.reglas(), self.accion())
        self.assertEqual([(o["method"], o["path"]) for o in ops],
                         [("DELETE", f"/rest/system/logging/*{i}") for i in range(2, 6)]
                         + [("DELETE", "/rest/system/logging/action/*1")])

    def test_apagar_un_area_que_no_estaba_no_escribe_nada(self):
        self.assertEqual(converge._logging_ops({"enabled": False}, None, [], []), [])

    def test_encender_sin_destino_del_sitio_se_dice_y_no_se_inventa(self):
        with self.assertRaises(converge.LabError) as ctx:
            converge._logging_ops({"enabled": True}, None, [], [])
        self.assertIn("observabilidad.registro.recoger", str(ctx.exception))

    def test_el_destino_es_la_direccion_de_gestion_del_invitado_del_servicio(self):
        env = entorno()
        world = {"invitados": [{"vmid": 102, "name": env["management"]["guest"]}]}
        destino = identity.destino_de_registro(world, env)
        self.assertEqual(destino, {
            "destino": str(identity.derive_management(102, env["management"]["address_space"])),
            "puerto": env["observabilidad"]["registro"]["puerto"],
        })

    def test_sin_el_invitado_del_servicio_no_hay_destino(self):
        # La primera vez que se despliega el sitio no hay a quién mandar: se dice antes
        # de desplegar, en vez de escribir una dirección que nadie escucha.
        self.assertIsNone(identity.destino_de_registro({"invitados": []}, entorno()))

    def test_si_el_sitio_no_escucha_no_hay_destino(self):
        env = entorno()
        env["observabilidad"]["registro"]["recoger"] = False
        world = {"invitados": [{"vmid": 102, "name": env["management"]["guest"]}]}
        self.assertIsNone(identity.destino_de_registro(world, env))

    def test_el_area_solo_admite_el_interruptor(self):
        identity._validate_area("rte1", "logging", {"enabled": True}, set(), set(), set())
        with self.assertRaises(identity.LabError) as ctx:
            identity._validate_area("rte1", "logging", {"enabled": True, "port": 514},
                                    set(), set(), set())
        self.assertIn("observabilidad.registro", str(ctx.exception))
        with self.assertRaises(identity.LabError):
            identity._validate_area("rte1", "logging", {"enabled": "si"}, set(), set(), set())


if __name__ == "__main__":
    unittest.main()
