# PROPÓSITO:   las pruebas de la capa pura. Se inventan el mundo y la declaración y se
#              comprueba la identidad y la diferencia sin hipervisor: es lo que permite
#              saber que la derivación es una función y no una costumbre.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio; corren con
#              la biblioteca estándar (unittest), sin instalar nada.
#              Cada rechazo probado comprueba el MOTIVO, no sólo que falle.
# VER:         deployment_engine/tools/identity.py

import configparser
import copy
import pathlib
import re
import sys
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import identity  # noqa: E402
import plano  # noqa: E402


def entorno():
    return yaml.safe_load((RAIZ / "netlabs.yml").read_text())


def laboratorio(nombre="b_router_dos_puestos"):
    return identity.normalizar(yaml.safe_load((RAIZ / "labs" / nombre / f"{nombre}.yml").read_text()))


def mundo(invitados=None, bridges=None, pools=None, used=None):
    return {
        "node": "Proxmox",
        "used_vmids": used if used is not None else [g["vmid"] for g in (invitados or [])],
        "invitados": invitados or [],
        "bridges": bridges or [],
        "pools": pools or [],
    }


class Identidad(unittest.TestCase):
    def test_mac_es_estable_y_distingue_interfaces(self):
        self.assertEqual(identity.derive_mac(100), identity.derive_mac(100))
        self.assertNotEqual(identity.derive_mac(100), identity.derive_mac(100, 1))
        self.assertNotEqual(identity.derive_mac(100), identity.derive_mac(101))

    def test_mac_no_colisiona_en_un_rango_amplio(self):
        # El campo de la tarjeta son dos dígitos hexadecimales (0..255), no uno: por eso
        # aquí entran 256 tarjetas por vmid. Con 16 (el campo de un dígito de antes) esta
        # prueba no compila siquiera: `derive_mac` rechazaría la interfaz 16.
        vistas = {identity.derive_mac(vmid, i) for vmid in range(100, 600) for i in range(256)}
        self.assertEqual(len(vistas), 500 * 256)

    def test_mac_rechaza_un_vmid_que_no_cabe_en_dos_bytes(self):
        # El vmid ocupa dos bytes y la tarjeta otro: un vmid por encima de 65535 no cabe
        # y se dice, en vez de escribir una MAC recortada que chocaría con otra.
        with self.assertRaises(identity.LabError):
            identity.derive_mac(0x10000, 0)

    def test_mac_invalida_se_rechaza(self):
        for malo in (0, -1, "100", 1.5, True):
            with self.assertRaises(identity.LabError):
                identity.derive_mac(malo)

    def test_gestion_es_inyectiva_y_no_da_red_ni_broadcast(self):
        direcciones = [identity.derive_management(v, "10.30.0.0/16") for v in range(100, 3000)]
        self.assertEqual(len(set(direcciones)), len(direcciones))
        self.assertFalse([d for d in direcciones if str(d).split(".")[-1] in ("0", "255")])
        self.assertTrue(all(str(d).startswith("10.30.") for d in direcciones))

    def test_gestion_exige_un_slash_16(self):
        with self.assertRaisesRegex(identity.LabError, "/16"):
            identity.derive_management(100, "10.30.0.0/24")

    def test_un_vmid_que_no_cabe_en_el_plano_no_tiene_direccion(self):
        """Un invitado ajeno al motor no puede tumbar la lectura de las direcciones.

        Demuestra que se sabe de antemano qué vmids caben en el /16 antes de derivar: un
        invitado con `vmid` 70000 no tiene dirección de gestión del motor, y preguntársela
        lanzaba y dejaba el laboratorio sin registrar en la vista.
        """
        self.assertTrue(identity.cabe_management(identity.VMID_MAXIMO_MANAGEMENT, "10.30.0.0/16"))
        self.assertFalse(identity.cabe_management(70000, "10.30.0.0/16"))
        self.assertFalse(identity.cabe_management(0, "10.30.0.0/16"))

    def test_un_plano_mal_declarado_se_sigue_diciendo(self):
        with self.assertRaisesRegex(identity.LabError, "/16"):
            identity.cabe_management(100, "10.30.0.0/24")


class LaPuertaDelPuenteDeGestion(unittest.TestCase):
    """El puente de gestión lleva la puerta que el sitio declara, con la máscara del espacio.

    La dirección no se deriva: es la que el plan da a los invitados, y una distinta los
    dejaría sin salida aunque el puente respondiera.
    """

    def test_la_puerta_es_la_declarada_y_no_la_primera_del_tramo(self):
        self.assertEqual(
            identity.puerta_de_gestion({"address_space": "10.30.0.0/16",
                                        "gateway": "10.30.0.254"}),
            {"address": "10.30.0.254", "netmask": "255.255.0.0"})

    def test_la_mascara_sale_del_espacio(self):
        self.assertEqual(
            identity.puerta_de_gestion({"address_space": "10.30.0.0/16",
                                        "gateway": "10.30.0.1"})["netmask"],
            "255.255.0.0")

    def test_una_puerta_fuera_del_espacio_se_rechaza_por_su_motivo(self):
        with self.assertRaisesRegex(identity.LabError, "address_space"):
            identity.puerta_de_gestion({"address_space": "10.30.0.0/16",
                                        "gateway": "10.31.0.1"})

    def test_una_puerta_que_no_es_de_ningun_equipo_se_rechaza(self):
        for sin_equipo in ("10.30.0.0", "10.30.255.255"):
            with self.assertRaisesRegex(identity.LabError, "dirección de equipo"):
                identity.puerta_de_gestion({"address_space": "10.30.0.0/16",
                                            "gateway": sin_equipo})

    def test_sin_puerta_declarada_se_para_en_vez_de_inventarla(self):
        with self.assertRaisesRegex(identity.LabError, "management.gateway"):
            identity.puerta_de_gestion({"address_space": "10.30.0.0/16"})


class ElNombreCabeConDosCifras(unittest.TestCase):
    """El nombre del puente cabe en 15 aunque un puerto tenga dos cifras (ADR 0034 / §3.9).

    El rol mide SIEMPRE cuatro caracteres (dos de tipo, una de función, el ordinal), así
    que lo que sigue es la boca y se lee sin ambigüedad: `rte110` es `rte1` y la boca 10.
    Con una cifra la boca lleva su letra (`rte1e9`), y con dos la pierde (`rte110`), que
    es lo que mantiene la punta en seis caracteres y el nombre en 15.
    """

    def _lab(self):
        # Dos equipos con diez patas cada uno, cableadas una a una: los ordinales llegan
        # al 10 y, por tanto, a dos cifras.
        patas = [f"r{i}" for i in range(1, 11)]
        return {
            "lab": "x_diez_patas",
            "kind": "topology",
            "address_spaces": {},
            "networks": [{"name": f"r{i}", "address": f"10.44.{i}.0/24"} for i in range(1, 11)],
            "nodes": [
                {"role": "rte1", "type": "router", "stage": 1, "networks": patas,
                 "resources": {"cores": 1, "memory": 256, "disk": 1}},
                {"role": "swa1", "type": "switch", "stage": 1, "networks": patas,
                 "resources": {"cores": 1, "memory": 256, "disk": 1}},
            ],
            "cables": [f"rte1:{i} -> swa1:{i}"
                      for i in range(1, 11)],
        }

    def test_un_puerto_de_dos_cifras_no_rompe_el_nombre(self):
        nombres = [c["name"] for c in identity.cables(self._lab())["cables"]]
        self.assertEqual(len(nombres), 10)
        for nombre in nombres:
            self.assertLessEqual(len(nombre), 15)
        # La boca 10 se lee sin letra: `rte110`. La de una cifra la lleva (`rte1e1`).
        self.assertIn("x_rte110_swa110", nombres)
        self.assertIn("x_rte1e1_swa1e1", nombres)


class ElPlan(unittest.TestCase):
    def test_plan_reparte_los_vmids_libres_mas_bajos(self):
        plan = identity.plan(mundo(used=[100, 101, 105]), laboratorio(), entorno())
        self.assertEqual({n["role"]: n["vmid"] for n in plan["nodes"]},
                         {"rte1": 102, "wsp1": 103, "wsp2": 104})

    def test_plan_conserva_el_vmid_de_un_rol_que_ya_vive_en_el_pool(self):
        viejos = [{"vmid": 200, "name": "rte1", "type": "qemu", "pool": "b_router_dos_puestos",
                   "description": "netlabs lab=b_router_dos_puestos role=rte1", "status": "running"}]
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        self.assertEqual({n["role"]: n["vmid"] for n in plan["nodes"]}["rte1"], 200)
        self.assertEqual(len({n["vmid"] for n in plan["nodes"]}), 3)

    def test_plan_es_idempotente_cuando_el_mundo_ya_es_lo_declarado(self):
        primero = identity.plan(mundo(), laboratorio(), entorno())
        creados = [{"vmid": n["vmid"], "name": n["name"],
                    "type": "qemu" if n["guest"] == "qemu" else "lxc",
                    "pool": "b_router_dos_puestos", "description": n["description"], "status": "running"}
                   for n in primero["nodes"]]
        puentes = [{"iface": s["bridge"], "type": "bridge", "cidr": None, "comments": s["comment"]}
                   for s in primero["steps"] if s["op"] == "bridge_ensure"]
        segundo = identity.plan(mundo(invitados=creados, bridges=puentes, pools=["b_router_dos_puestos"]),
                                laboratorio(), entorno())
        self.assertEqual([s for s in segundo["steps"]
                          if s["op"] in ("guest_create", "pool_ensure", "bridge_ensure", "guest_start")], [])

    def test_plan_reconoce_sus_invitados_por_su_nombre(self):
        # El invitado se reconoce por su nombre —que es el del equipo— dentro del pool
        # del laboratorio. No hace falta ninguna marca más: el pool ya dice de quién es.
        viejos = [{"vmid": 210, "name": "rte1", "type": "qemu", "pool": "b_router_dos_puestos",
                   "status": "running"}]
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        self.assertEqual({n["role"]: n["vmid"] for n in plan["nodes"]}["rte1"], 210)
        # El router que ya vive no se vuelve a crear; los puestos que faltan, sí.
        self.assertEqual([s["guest"]["role"] for s in plan["steps"] if s["op"] == "guest_create"],
                         ["wsp1", "wsp2"])

    def test_un_mundo_ya_convergido_no_da_ningun_paso(self):
        # Si el plan emite "asegurar" para lo que ya está, el segundo apply nunca
        # puede decir "nada que hacer" y la cuenta deja de ser honesta. El mundo se
        # construye con la salida del propio motor: lo que el plan pide, ya hecho.
        lab, env = laboratorio(), entorno()
        primero = identity.plan(mundo(), lab, env)
        pool = primero["pool"]
        invitados = [{"vmid": n["vmid"], "name": n["name"], "type": n["guest"],
                   "pool": pool, "status": "running"}
                  for n in primero["nodes"]]
        bridges = [{"iface": s["bridge"], "comments": s["comment"]}
                   for s in primero["steps"] if s["op"] == "bridge_ensure"]
        plan = identity.plan(mundo(invitados=invitados, bridges=bridges, pools=[pool]), lab, env)
        # Lo único que queda son las tres cosas que viven FUERA del hipervisor —las
        # rutas, dentro del invitado de gestión; el registro de los equipos en lo que
        # observa el sitio; y el mapa de la red en esa vista—: el plan no puede leerlas
        # sin entrar, así que no puede callarlas. Decir "nada que hacer" con una ruta sin
        # poner o un equipo sin registrar sería la mentira que este caso evita.
        self.assertEqual(
            [s for s in plan["steps"]
             if s["op"] not in ("rutas_converge", "netxms_registro", "netxms_mapa")], []
        )
        # El paso dice qué equipos son: los de red, con su dirección de gestión.
        registro = next(s for s in plan["steps"] if s["op"] == "netxms_registro")
        self.assertEqual(registro["equipos"], [{"role": "rte1", "address": "10.30.0.101"}])
        self.assertEqual([e for e in plan["effects"] if e not in primero["effects"]], [])

    def test_plan_es_determinista(self):
        self.assertEqual(identity.plan(mundo(used=[100]), laboratorio(), entorno()),
                         identity.plan(mundo(used=[100]), laboratorio(), entorno()))

    def test_plan_marca_los_puentes_con_el_laboratorio(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        self.assertEqual({s["bridge"]: s["comment"] for s in plan["steps"] if s["op"] == "bridge_ensure"},
                         {"b_rte1e1_wsp1e1": "netlabs lab=b_router_dos_puestos space=10.44.1.0/24 cable=b_rte1e1_wsp1e1",
                          "b_rte1e2_wsp2e1": "netlabs lab=b_router_dos_puestos space=10.44.2.0/24 cable=b_rte1e2_wsp2e1"})

    def test_un_puente_es_un_cable_entre_dos_puntas_y_nada_mas(self):
        # El nombre del puente son sus dos puntas, y el puente no lleva ni CIDR,
        # ni puerta, ni MAC: es un cable tonto. Un puente con dirección sería un
        # switch, y el motor no crea switches.
        plan = identity.plan(mundo(), laboratorio(), entorno())
        puentes = [s for s in plan["steps"] if s["op"] == "bridge_ensure"]
        self.assertEqual([s["bridge"] for s in puentes], ["b_rte1e1_wsp1e1", "b_rte1e2_wsp2e1"])
        for step in puentes:
            # Ni `cidr`, ni `gateway`, ni `mac`: el puente es el cable y nada más.
            self.assertEqual(set(step), {"op", "bridge", "comment"})
        for node in plan["nodes"]:
            for iface in node["interfaces"]:
                if iface["network"] is not None:
                    self.assertLessEqual(len(iface["bridge"]), 15)
                    self.assertIn("_", iface["bridge"])

    def test_la_letra_separa_los_nombres_de_dos_laboratorios(self):
        # Dos laboratorios con la misma topología en el mismo hipervisor no comparten
        # un nombre de cable: la letra del laboratorio es la cabeza de cada puente.
        primero = identity.plan(mundo(), laboratorio(), entorno())
        otro = copy.deepcopy(laboratorio())
        otro["lab"] = "d_otra_cosa"
        segundo = identity.plan(mundo(), otro, entorno())
        cables_uno = {s["bridge"] for s in primero["steps"] if s["op"] == "bridge_ensure"}
        cables_otros = {s["bridge"] for s in segundo["steps"] if s["op"] == "bridge_ensure"}
        self.assertEqual(cables_uno & cables_otros, set())
        self.assertIn("d_rte1e1_wsp1e1", cables_otros)

    def test_el_router_nace_con_la_pata_de_gestion_la_ultima(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        rte1 = next(n for n in plan["nodes"] if n["role"] == "rte1")
        self.assertEqual([i["network"] for i in rte1["interfaces"]], ["lan1", "lan2", None])
        self.assertEqual(rte1["interfaces"][-1]["bridge"], "vmbr30")
        self.assertTrue(rte1["mgmt_address"].startswith("10.30."))

    def test_los_puestos_no_tienen_pata_de_gestion(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        for node in plan["nodes"]:
            if node["type"] == "workstation":
                self.assertIsNone(node["mgmt_address"])
                self.assertTrue(all(i["network"] is not None for i in node["interfaces"]))

    def test_un_puesto_estatico_lleva_su_direccion_a_la_vista(self):
        # Un nodo final no tiene pata de gestión, pero sí una dirección estática: esa
        # es la que se registra y la que permite dibujarlo en el mapa.
        lab = laboratorio()
        for node in lab["nodes"]:
            if node["type"] == "workstation":
                node["address"] = "10.44.1.50/24"
                break
        plan = identity.plan(mundo(), lab, entorno())
        puesto = next(n for n in plan["nodes"] if n["type"] == "workstation" and n["address"] != "dhcp")
        self.assertEqual(puesto["netxms_address"], "10.44.1.50")
        registro = next(s for s in plan["steps"] if s["op"] == "netxms_registro")
        self.assertIn({"role": puesto["role"], "address": "10.44.1.50"}, registro["equipos"])

    def test_un_puesto_con_reserva_sigue_pidiendo_dhcp_pero_tiene_direccion(self):
        # La reserva no convierte al puesto en estático: sigue pidiendo por DHCP, pero
        # el router siempre le da la misma dirección. Esa dirección es la que la vista
        # puede registrar y la que el mapa puede dibujar.
        lab = laboratorio()
        puesto = next(n for n in lab["nodes"] if n["type"] == "workstation")
        puesto["reserve"] = "10.44.1.50"
        plan = identity.plan(mundo(), lab, entorno())
        built = next(n for n in plan["nodes"] if n["role"] == puesto["role"])
        self.assertEqual(built["address"], "dhcp")
        self.assertEqual(built["reserve"], "10.44.1.50")
        self.assertEqual(built["netxms_address"], "10.44.1.50")
        router = next(n for n in plan["nodes"] if n["role"] == "rte1")
        reserva = next(l for d in router["configure"]["dhcp_server"] for l in d.get("leases", []))
        self.assertEqual(reserva["address"], "10.44.1.50")
        self.assertEqual(reserva["role"], puesto["role"])
        self.assertEqual(reserva["mac"], built["interfaces"][0]["mac"])
        registro = next(s for s in plan["steps"] if s["op"] == "netxms_registro")
        self.assertIn({"role": puesto["role"], "address": "10.44.1.50"}, registro["equipos"])

    def test_una_reserva_fuera_de_su_red_se_rechaza(self):
        lab = laboratorio()
        puesto = next(n for n in lab["nodes"] if n["type"] == "workstation")
        puesto["reserve"] = "10.99.1.50"
        with self.assertRaisesRegex(identity.LabError, "no cae en ninguna red"):
            identity.plan(mundo(), lab, entorno())

    def test_una_reserva_sin_dhcp_se_rechaza(self):
        lab = laboratorio()
        puesto = next(n for n in lab["nodes"] if n["type"] == "workstation")
        puesto["address"] = "10.44.1.60/24"
        puesto["reserve"] = "10.44.1.50"
        with self.assertRaisesRegex(identity.LabError, "sólo acompaña a 'address: dhcp'"):
            identity.plan(mundo(), lab, entorno())

    def test_dos_planes_con_la_misma_declaracion_no_se_pisan(self):
        # El plan no puede tocar la declaración que recibe: si al inyectar la reserva
        # le añadiera la concesión al `dhcp_server` del laboratorio, el segundo plan de
        # la misma declaración se rechazaría a sí mismo al validarla otra vez.
        lab = laboratorio()
        puesto = next(n for n in lab["nodes"] if n["type"] == "workstation")
        puesto["reserve"] = "10.44.1.50"
        primero = identity.plan(mundo(), lab, entorno())
        segundo = identity.plan(mundo(), lab, entorno())
        self.assertEqual(primero, segundo)
        # La declaración sigue sin la clave que el motor deriva para el router.
        self.assertNotIn("leases", lab["nodes"][0]["configure"]["dhcp_server"][0])

    def test_una_reserva_se_concede_en_la_red_que_la_contiene(self):
        """La concesión va al servidor y a la tarjeta de la red de la reserva.

        Un puesto con dos patas cuya reserva cae en la segunda no puede acabar
        reservado en el servidor de la primera con la MAC de la primera: la dirección
        se concedería por una tarjeta que no está en esa red y el puesto no la recibiría.
        """
        lab = {
            "lab": "z_dos_redes",
            "address_spaces": ["10.50.0.0/16"],
            "networks": [
                {"name": "lan1", "address": "10.50.1.0/24"},
                {"name": "lan2", "address": "10.50.2.0/24"},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "stage": 1,
                 "networks": ["lan1", "lan2"], "address": "10.50.1.1/24",
                 "configure": {
                     "addresses": [{"network": "lan1", "address": "10.50.1.1/24"},
                                   {"network": "lan2", "address": "10.50.2.1/24"}],
                     "dhcp_server": [
                         {"network": "lan1", "pool": "10.50.1.100-10.50.1.199",
                          "gateway": "10.50.1.1"},
                         {"network": "lan2", "pool": "10.50.2.100-10.50.2.199",
                          "gateway": "10.50.2.1"},
                     ]}},
                {"role": "swc1", "type": "switch", "stage": 2, "after": ["rte1"],
                 "networks": ["lan2", "lan2"]},
                {"role": "wsp1", "type": "workstation", "stage": 3, "after": ["swc1"],
                 "networks": ["lan1", "lan2"], "address": "dhcp", "reserve": "10.50.2.50"},
            ],
            "cables": [
                "rte1:1 -> wsp1:1",
                "rte1:2 -> swc1:1",
                "swc1:2 -> wsp1:2",
            ],
        }
        plan = identity.plan(mundo(), lab, entorno())
        router = next(n for n in plan["nodes"] if n["role"] == "rte1")
        lan1, lan2 = router["configure"]["dhcp_server"]
        self.assertNotIn("leases", lan1)
        puesto = next(n for n in plan["nodes"] if n["role"] == "wsp1")
        self.assertEqual(len(lan2["leases"]), 1)
        self.assertEqual(lan2["leases"][0]["address"], "10.50.2.50")
        # La MAC es la de la pata que está en lan2, no la de la primera.
        self.assertEqual(lan2["leases"][0]["mac"], puesto["interfaces"][1]["mac"])

    def test_una_reserva_que_pisa_una_direccion_declarada_se_rechaza(self):
        # svs1 ya declara 10.20.66.10: reservársela a wsp3 la entregaría dos veces.
        lab = laboratorio("d_acme_dos_sedes")
        wsp3 = next(n for n in lab["nodes"] if n["role"] == "wsp3")
        wsp3["reserve"] = "10.20.66.10"
        with self.assertRaisesRegex(identity.LabError, "ya es la dirección de 'svs1'"):
            identity.plan(mundo(), lab, entorno())

    def test_una_reserva_que_pisa_la_puerta_se_rechaza(self):
        # 10.44.1.1 es la puerta de lan1 (la dirección de rte1): reservarla dejaría al
        # puesto sin salida.
        lab = laboratorio()
        wsp1 = next(n for n in lab["nodes"] if n["role"] == "wsp1")
        wsp1["reserve"] = "10.44.1.1"
        with self.assertRaisesRegex(identity.LabError, "ya es la dirección de 'rte1'"):
            identity.plan(mundo(), lab, entorno())

    def test_una_reserva_en_la_primera_direccion_cuando_la_puerta_es_otra(self):
        # La primera del rango no es la puerta por defecto: si el router declara otra
        # (aquí .254), la dirección .1 está libre y se puede reservar.
        lab = laboratorio()
        rte1 = next(n for n in lab["nodes"] if n["role"] == "rte1")
        rte1["address"] = "10.44.1.254/24"
        rte1["configure"]["addresses"][0]["address"] = "10.44.1.254/24"
        rte1["configure"]["dhcp_server"][0]["gateway"] = "10.44.1.254"
        wsp1 = next(n for n in lab["nodes"] if n["role"] == "wsp1")
        wsp1["reserve"] = "10.44.1.1"
        plan = identity.plan(mundo(), lab, entorno())
        built = next(n for n in plan["nodes"] if n["role"] == "wsp1")
        self.assertEqual(built["reserve"], "10.44.1.1")

    def test_dos_reservas_iguales_se_rechazan(self):
        # wsp1 y wsp2 comparten ny_ventas: reservarles la misma dirección entregaría
        # una sola a dos equipos.
        lab = laboratorio("d_acme_dos_sedes")
        wsp1 = next(n for n in lab["nodes"] if n["role"] == "wsp1")
        wsp2 = next(n for n in lab["nodes"] if n["role"] == "wsp2")
        wsp1["reserve"] = "10.20.55.50"
        wsp2["reserve"] = "10.20.55.50"
        with self.assertRaisesRegex(identity.LabError, "declarada dos veces"):
            identity.plan(mundo(), lab, entorno())

    def test_los_recursos_se_ajustan_en_el_sitio_y_no_tirando_el_invitado(self):
        # Un invitado con otra memoria no se destruye: se le reescribe el config. Tirar
        # los veinticuatro equipos para cambiar ocho memorias era el precio de antes.
        vivos = [{"vmid": 210, "name": "rte1", "type": "qemu", "pool": "b_router_dos_puestos",
                  "status": "running", "cores": 1, "memory_bytes": 128 * 1024 * 1024,
                  # Lo ESCRITO en su config, que es lo que compara el plan: los valores del
                  # clúster son los de en marcha y no ven el cambio que aún no se aplicó.
                  "config_cores": 1, "config_memory": 128}]
        plan = identity.plan(mundo(invitados=vivos), laboratorio(), entorno())
        pasos = [s for s in plan["steps"] if s["op"] in ("guest_set", "guest_recreate", "guest_destroy")]
        self.assertEqual([(s["op"], s["vmid"]) for s in pasos], [("guest_set", 210)])
        declarado = next(n for n in plan["nodes"] if n["vmid"] == 210)["memory"]
        self.assertEqual(pasos[0]["memory"], declarado)
        self.assertEqual(pasos[0]["tenia"]["memory"], 128)
        # Los demás no aparecen: un plan que toca a todos cuando cambia uno es el que
        # obligaba a un destroy del laboratorio entero.
        self.assertFalse([s for s in plan["steps"]
                          if s["op"] == "guest_create" and s["guest"]["vmid"] == 210])
        self.assertTrue(any(f"memoria 128 -> {declarado} MB" in e for e in plan["effects"]),
                        plan["effects"])

        # Con la memoria ya convergida y los cores cortos: el arreglo va por los cores, y
        # por eso la memoria del config se pone en lo declarado —si el paso saliera por ella,
        # la prueba no estaría demostrando el caso de los cores.
        vivos[0]["cores"] = 0
        vivos[0]["config_cores"] = 0
        vivos[0]["config_memory"] = declarado
        plan = identity.plan(mundo(invitados=vivos), laboratorio(), entorno())
        declarado_cores = next(n for n in plan["nodes"] if n["vmid"] == 210)["cores"]
        paso = next(s for s in plan["steps"] if s["op"] == "guest_set")
        self.assertEqual(paso["cores"], declarado_cores)
        self.assertEqual(paso["tenia"]["cores"], 0)
        # El paso dice cuántas tarjetas tiene el invitado: el arranque que provoca se
        # espera con un tope derivado de ellas, y el paso no lleva su lista completa.
        self.assertEqual(paso["tarjetas"],
                         len(next(n for n in plan["nodes"] if n["vmid"] == 210)["interfaces"]))
        # El paso lleva siempre el estado deseado entero —cores y memoria—, que es lo
        # que se escribe en el config: mandar sólo la mitad deja la otra a expensas de
        # lo que hubiera, y el plan dejaría de decir a qué se converge.
        self.assertEqual(paso["memory"], declarado)

    def test_un_equipo_se_llama_igual_en_el_plan_y_en_sus_cables(self):
        # El nombre del equipo es el rol declarado: el mismo en el invitado, en su
        # descripción y en la punta de cada cable que lo toca. Uno, no tres.
        plan = identity.plan(mundo(), laboratorio(), entorno())
        rte1 = next(n for n in plan["nodes"] if n["role"] == "rte1")
        self.assertEqual(rte1["name"], "rte1")
        self.assertEqual(rte1["description"], "netlabs lab=b_router_dos_puestos role=rte1")
        self.assertEqual([i["bridge"] for i in rte1["interfaces"] if i["network"]],
                         ["b_rte1e1_wsp1e1", "b_rte1e2_wsp2e1"])


class LaSalidaDeUnaSede(unittest.TestCase):
    """La calle se prueba desde el router, y la prueba se anuncia en el plan.

    La traducción del espacio de salida vive en el nodo y no se puede leer por el API: si
    el plan no lo dice, el primer síntoma es un `apt` que no resuelve veinte minutos más
    abajo, y que nadie relaciona con el NAT del hipervisor.
    """

    def test_un_laboratorio_con_salida_produce_un_sondeo_por_router(self):
        env = entorno()
        plan = identity.plan(mundo(), laboratorio("f_acme_cuatro_departamentos"), env)
        salidas = plan["salidas"]
        self.assertEqual({s["red"] for s in salidas}, {"ny_salida", "tk_salida"})
        for salida in salidas:
            # Se sondea el destino que el sitio declara para esto, y no su resolutor: de un
            # resolutor sólo se promete que atiende consultas DNS por esa pata (ADR 0024), y
            # uno que las atienda y descarte ICMP pararía un laboratorio que sale bien.
            self.assertEqual(salida["prueba"], str(env["salida"]["prueba"]))
            self.assertTrue(salida["space"].startswith("172.30."))
            self.assertEqual(salida["role"], f"rte{1 if salida['red'].startswith('ny') else 2}")
        # Y el plan lo dice en voz alta, con su puerta de salida.
        self.assertTrue(any("la sede llega al mundo" in e for e in plan["effects"]))

    def test_el_destino_del_sondeo_lo_declara_el_sitio_y_no_sale_de_los_resolutores(self):
        """Un destino que no es ningún resolutor del sitio se usa tal cual.

        Demuestra de dónde sale la prueba: si el motor lo dedujera de `dns.servers`, un
        resolutor que descarta ICMP pararía un laboratorio que sale bien (ADR 0024 sólo
        promete que atiende consultas DNS por esa pata).
        """
        env = copy.deepcopy(entorno())
        env["salida"]["prueba"] = "8.8.4.4"
        self.assertNotIn("8.8.4.4", [str(s) for s in env["dns"]["servers"]])
        plan = identity.plan(mundo(), laboratorio("f_acme_cuatro_departamentos"), env)
        self.assertEqual({s["prueba"] for s in plan["salidas"]}, {"8.8.4.4"})

    def test_sin_salida_no_hay_nada_que_sonde(self):
        plan = identity.plan(mundo(), laboratorio("d_acme_dos_sedes"), entorno())
        self.assertEqual(plan["salidas"], [])
        self.assertFalse(any(e.startswith("salida ") for e in plan["effects"]))

    def test_una_salida_sin_destino_de_sondeo_no_se_declara(self):
        # Sin destino no hay paquete que demuestre nada, y una salida sin prueba es una
        # promesa: se para en la declaración en vez de desplegar y callar.
        env = copy.deepcopy(entorno())
        del env["salida"]["prueba"]
        with self.assertRaisesRegex(identity.LabError, "salida.prueba"):
            identity.validate(laboratorio("f_acme_cuatro_departamentos"), env)
        # Y sin destino no se anuncia un sondeo que no se podría hacer.
        lab = laboratorio("f_acme_cuatro_departamentos")
        plan = identity.plan(mundo(), lab, entorno())
        self.assertEqual(identity._salidas(lab, plan["nodes"], {}), [])

    def test_un_destino_de_sondeo_que_no_es_una_direccion_se_rechaza(self):
        # Un nombre no se puede pingear: el sondeo pregunta con `/tool/ping`, que quiere una
        # dirección, y el error aparece al desplegar si no se dice aquí.
        env = copy.deepcopy(entorno())
        env["salida"]["prueba"] = "un-nombre"
        with self.assertRaisesRegex(identity.LabError, "no es una dirección"):
            identity.validate(laboratorio("f_acme_cuatro_departamentos"), env)

    def test_un_destino_de_sondeo_de_casa_no_demuestra_la_salida(self):
        """El destino tiene que salir de casa, o el sondeo no prueba la traducción.

        Una dirección interna contesta aunque el nodo no traduzca nada: la puerta del
        tramo de salida responde al ping porque el filtro del nodo se lo permite a
        propósito (ADR 0018), y la gestión y la LAN del hipervisor están a un salto. Elegir
        una dejaría pasar el `apply` sin demostrar la salida que anuncia, que es justo lo
        que el sondeo existe para no hacer.
        """
        for interna in ("172.30.10.1", "172.30.0.1", "10.30.0.1", "192.168.1.1",
                        "127.0.0.1", "169.254.169.254", "100.64.0.1"):
            with self.subTest(destino=interna):
                env = copy.deepcopy(entorno())
                env["salida"]["prueba"] = interna
                with self.assertRaisesRegex(identity.LabError, "no es una dirección pública"):
                    identity.validate(laboratorio("f_acme_cuatro_departamentos"), env)

    def test_un_destino_de_sondeo_de_otra_familia_no_se_puede_alcanzar(self):
        """El destino tiene que ser IPv4, que es la única familia que el nodo traduce.

        Demuestra que el error se descubre al declarar y no al desplegar: el guion del
        nodo pone `MASQUERADE` y reenvío IPv4 y el motor escribe las rutas en
        `/rest/ip/route`, así que un destino IPv6 público pasaría la comprobación de
        «es pública» y se pararía más tarde culpando a la traducción del nodo.
        """
        env = copy.deepcopy(entorno())
        env["salida"]["prueba"] = "2606:4700:4700::1111"
        with self.assertRaisesRegex(identity.LabError, "es una dirección IPv6"):
            identity.validate(laboratorio("f_acme_cuatro_departamentos"), env)


class ElSwitch(unittest.TestCase):
    """Un switch reparte el cable dentro de UN dominio; no enruta ni lleva IP de laboratorio."""

    def test_sus_patas_de_laboratorio_van_a_un_solo_dominio(self):
        plan = identity.plan(mundo(), laboratorio("c_enrutar_y_conmutar"), entorno())
        switch = next(n for n in plan["nodes"] if n["role"] == "swc1")
        self.assertEqual([i["network"] for i in switch["interfaces"]], ["lan", "lan", None])
        self.assertIsNone(switch["address"])
        self.assertIsNone(switch["interfaces"][0]["address"])
        # La pata de gestión queda fuera del puente, pero se deriva como la del router.
        self.assertEqual(switch["interfaces"][-1]["bridge"], "vmbr30")
        self.assertTrue(switch["mgmt_address"].startswith("10.30."))


class ElVocabularioDeLosEquipos(unittest.TestCase):
    def test_un_router_proveedor_se_nombra_por_su_funcion(self):
        """`rtp1` es un router con función de proveedor; `rtq1` sigue siendo una errata.

        Demuestra que la función `p` añadida al vocabulario pasa la misma puerta que
        rechaza lo que no existe. Sin la prueba, la letra podía dejar de validarse —o
        validarse cualquier otra— y el nombre del equipo, que viaja al hostname del
        invitado y a las puntas de sus cables, dejaría de contar el tipo desplegado.
        """

        def renombrar(lab, de, a):
            for nodo in lab["nodes"]:
                if nodo["role"] == de:
                    nodo["role"] = a
                nodo["after"] = [a if rol == de else rol for rol in nodo.get("after") or []]
            for cable in lab["cables"]:
                for punta in ("a", "z"):
                    if cable[punta]["node"] == de:
                        cable[punta]["node"] = a

        lab = copy.deepcopy(laboratorio())
        renombrar(lab, "rte1", "rtp1")
        plan = identity.plan(mundo(), lab, entorno())
        self.assertIn("rtp1", [n["name"] for n in plan["nodes"]])
        # La misma puerta sigue parando la letra que no es una función de router.
        renombrar(lab, "rtp1", "rtq1")
        with self.assertRaisesRegex(identity.LabError, "no existe para un router"):
            identity.plan(mundo(), lab, entorno())


class ElWafEsUnServidorConLetraDeFuncion(unittest.TestCase):
    """`svw` es un servidor cuya función es ser WAF (ADR 0065).

    El motor no gana un tipo nuevo por cada aparato que alguien mete en una DMZ: gana
    una letra de función. La prueba comprueba las dos mitades —que la puerta del nombre
    la admite, y que el plan la despliega como el Linux que es, con su puerta sacada de
    la red y no escrita a mano— porque una letra que el nombre acepta y el plan no sabe
    colocar es una promesa que se rompe tres capas más abajo.
    """

    def test_la_letra_w_es_una_funcion_de_servidor_y_de_ningun_otro_tipo(self):
        self.assertIn("w", identity.TYPES["server"]["functions"])
        identity._check_device_name("svw1", "server")
        # El mismo nombre declarado como router es un nombre que miente sobre el aparato:
        # la puerta lo rechaza por el prefijo, antes de mirar la función.
        with self.assertRaisesRegex(identity.LabError, "el nombre y el tipo tienen que contar lo mismo"):
            identity._check_device_name("svw1", "router")

    def test_el_waf_del_laboratorio_es_un_lxc_y_su_puerta_sale_de_la_red(self):
        lab = copy.deepcopy(laboratorio("o_small_business_waf"))
        # El área `logging` del cortafuegos pide el sumidero del sitio (ADR 0019), que en
        # esta prueba no existe: se retira porque lo que se mide aquí es el nombre y la
        # colocación de un nodo, no quién guarda los registros.
        for nodo in lab["nodes"]:
            (nodo.get("configure") or {}).pop("logging", None)
        declarado = next(n for n in lab["nodes"] if n["role"] == "svw1")
        # La puerta no se declara: se deriva de la boca del firewall en esa red.
        self.assertNotIn("gateway", declarado)
        nodo = next(n for n in identity.plan(mundo(), lab, entorno())["nodes"]
                    if n["role"] == "svw1")
        self.assertEqual(nodo["type"], "server")
        self.assertEqual(nodo["guest"], "lxc")
        self.assertEqual(nodo["address"], "10.114.0.11/24")
        tarjeta = nodo["interfaces"][0]
        self.assertEqual(tarjeta["address"], "10.114.0.11/24")
        self.assertEqual(tarjeta["gateway"], "10.114.0.1")
        # Y su único cable es el de la DMZ: un WAF con dos patas dejaría de estar en una.
        self.assertEqual([n["name"] for n in nodo["networks"]], ["dmz"])


class ElCortafuegosEsUnRouterDeUnaSolaResponsabilidad(unittest.TestCase):
    """`fw` declara un cortafuegos, y un cortafuegos se emula con un router.

    No es otro aparato: es un router que sólo filtra, y por eso acepta los modelos de
    router y rechaza los de switch. Sin esta prueba, la excepción del modelo podía
    quedarse abierta a cualquier aparato —o cerrarse y dejar el tipo sin desplegar—.
    """

    @staticmethod
    def renombrar(lab, de, a):
        for nodo in lab["nodes"]:
            if nodo["role"] == de:
                nodo["role"] = a
            nodo["after"] = [a if rol == de else rol for rol in nodo.get("after") or []]
        for cable in lab["cables"]:
            for punta in ("a", "z"):
                if cable[punta]["node"] == de:
                    cable[punta]["node"] = a

    def test_un_cortafuegos_se_emula_con_un_router_y_no_con_un_switch(self):
        lab = copy.deepcopy(laboratorio())
        self.renombrar(lab, "rte1", "fwi1")
        nodo = next(n for n in lab["nodes"] if n["role"] == "fwi1")
        nodo["type"] = "firewall"
        nodo.pop("model", None)
        plan = identity.plan(mundo(), lab, entorno())
        self.assertIn("fwi1", [n["name"] for n in plan["nodes"]])
        # Y se despliega con la imagen de los aparatos de red: sin ella el invitado pedía
        # importar una imagen que no existe y el laboratorio no levantaba.
        self.assertEqual(next(n for n in plan["nodes"] if n["role"] == "fwi1")["image"],
                         entorno()["proxmox"]["template_router"])
        # El aparato de un switch no sirve: no enruta, y un cortafuegos decide rutas.
        nodo["model"] = "CRS326-24G-2S+RM"
        with self.assertRaisesRegex(identity.LabError, "el aparato y el tipo del nodo"):
            identity.plan(mundo(), lab, entorno())

    def test_un_cortafuegos_es_el_salto_de_su_zona(self):
        """Sin el cortafuegos como salto, su zona se queda sin ruta desde la gestión.

        Demuestra que el espacio que sólo toca un cortafuegos —la DMZ, o el tramo entre
        dos cortafuegos— tiene ruta: si no, el motor crea el servidor y no puede entrar
        a configurarlo, y el plan no lo dice.
        """
        lab = copy.deepcopy(laboratorio())
        self.renombrar(lab, "rte1", "fwi1")
        next(n for n in lab["nodes"] if n["role"] == "fwi1")["type"] = "firewall"
        plan = identity.plan(mundo(), lab, entorno())
        saltos = [r for r in plan["rutas"] if r["role"] == "fwi1"]
        self.assertTrue(saltos, "el plan no derivó la ruta de la zona del cortafuegos")
        self.assertTrue(saltos[0]["space"])
        self.assertTrue(saltos[0]["via"].startswith("10.30."))

    def test_un_router_puede_ser_concentrador_de_tuneles(self):
        """La función `v` —el concentrador de túneles— se acepta; `x` sigue siendo errata."""
        lab = copy.deepcopy(laboratorio())
        self.renombrar(lab, "rte1", "rtv1")
        plan = identity.plan(mundo(), lab, entorno())
        self.assertIn("rtv1", [n["name"] for n in plan["nodes"]])
        self.renombrar(lab, "rtv1", "rtx1")
        with self.assertRaisesRegex(identity.LabError, "no existe para un router"):
            identity.plan(mundo(), lab, entorno())


class Rechazos(unittest.TestCase):
    CASOS = [
        (lambda l: l.update(extra=1), "clave desconocida"),
        (lambda l: l["nodes"][0].update(type="hypervisor"), "no existe"),
        (lambda l: l["nodes"].append(copy.deepcopy(l["nodes"][1])), "dos veces"),
        (lambda l: l.update(address_spaces=["10.44.0.0/16", "10.44.1.0/24"]), "se pisan"),
        (lambda l: l.update(address_spaces=["10.30.1.0/24"]), "red de gestión"),
        (lambda l: l["networks"][0].update(address="10.99.1.0/24"), "no cabe en ningún espacio"),
        (lambda l: l["nodes"][1].update(networks=["lan9"]), "no está declarada"),
        (lambda l: l["nodes"][0].update(address="dhcp"), "no puede pedir dirección"),
        (lambda l: l["nodes"][0].update(address="10.77.1.1/24"), "no cae en ninguna red"),
        (lambda l: l["nodes"][1].update(stage=0), "entero >= 1"),
        (lambda l: l["nodes"][1].update(after=["fantasma"]), "no está declarado"),
        (lambda l: l["nodes"][1].update(configure={"routing": {}}), "no existe para su tipo"),
        (lambda l: l["nodes"][0]["configure"]["dhcp_server"][0].update(
            pool="10.44.1.250-10.44.1.10"), "no cae dentro"),
        (lambda l: l["nodes"][0]["configure"]["users"][0].update(
            password_from="secrets.otra"), "solo puede tomar la clave"),
        (lambda l: l["nodes"][0]["configure"]["addresses"][0].update(
            network="lan9"), "que no existe"),
        # Un router con dos patas en la misma red estaría conmutando; eso es un switch.
        (lambda l: l["nodes"][0].update(networks=["lan1", "lan1"]), "no conmuta"),
        (lambda l: l["nodes"][1].update(role="swa2", type="switch", networks=["lan1", "lan2"]),
         "un solo dominio de difusión"),
        (lambda l: l["nodes"][1].update(address=None), "no declara 'address'"),
        # El nombre del equipo lo dice todo, y el motor no admite uno que no encaje:
        # un nombre que no sigue el patrón, uno que dice un tipo que no es el suyo, una
        # función que no existe para su tipo y un ordinal fuera de 1-9.
        (lambda l: l["nodes"][0].update(role="rt1"), "dos letras de tipo, una de función"),
        (lambda l: l["nodes"][0].update(role="swc1"), "tienen que contar lo mismo"),
        (lambda l: l["nodes"][0].update(role="rtx1"), "no existe para un router"),
        (lambda l: l["nodes"][0].update(role="rte0"), "dos letras de tipo, una de función"),
        # El nombre del laboratorio es una letra y un título; la letra es la cabeza de
        # cada cable, así que no se admite un nombre sin ella.
        (lambda l: l.update(lab="router_dos_puestos"), "una letra y un título"),
        # Dos áreas con el mismo bloque se anidan la una en la otra y el plano se queda
        # sin raíz: se rechaza antes de dibujar nada.
        (lambda l: l["networks"][1].update(address=l["networks"][0]["address"]), "repite el CIDR"),
        # Un puerto de más de dos cifras no cabe en los 15 caracteres del nombre del cable.
        (lambda l: l["cables"][0]["a"].update(port=100), "un entero de 1 a 99"),
    ]

    def test_rechaza_lo_que_no_entiende(self):
        for cambio, motivo in self.CASOS:
            with self.subTest(motivo=motivo):
                lab = copy.deepcopy(laboratorio())
                cambio(lab)
                with self.assertRaisesRegex(identity.LabError, motivo):
                    identity.plan(mundo(), lab, entorno())

    def test_rechaza_una_ruta_ipv6_con_el_limite_del_area(self):
        """El área escribe en la tabla IPv4 y una ruta IPv6 no tiene operación que la ponga.

        Demuestra que el límite se dice al validar, con el área y la ruta delante, en vez
        de pasar la validación y llegar a `apply` sin camino para instalarla.
        """
        lab = copy.deepcopy(laboratorio("d_acme_dos_sedes"))
        router = next(n for n in lab["nodes"] if "routes" in (n.get("configure") or {}))
        router["configure"]["routes"][0]["destination"] = "2001:db8:2::/64"
        with self.assertRaisesRegex(identity.LabError, "no es IPv4"):
            identity.plan(mundo(), lab, entorno())

    def test_rechaza_un_ciclo_en_after(self):
        lab = copy.deepcopy(laboratorio())
        lab["nodes"][1]["after"] = ["wsp2"]
        lab["nodes"][2]["after"] = ["wsp1"]
        with self.assertRaisesRegex(identity.LabError, "ciclo"):
            identity.plan(mundo(), lab, entorno())

    def test_rechaza_pisar_el_espacio_de_otro_laboratorio_vivo(self):
        # El cable del otro laboratorio no lleva CIDR en el puente: el espacio
        # viaja en el comentario, que es lo único que se puede leer de un cable.
        puentes = [{"iface": "b_rte1e1_wsp1e1", "type": "bridge", "cidr": None,
                    "comments": "netlabs lab=otro space=10.44.1.0/24 cable=b_rte1e1_wsp1e1"}]
        with self.assertRaisesRegex(identity.LabError, "se pisa con el de 'otro'"):
            identity.plan(mundo(bridges=puentes), laboratorio(), entorno())

    def test_retira_un_cable_marcado_que_ya_no_se_declara(self):
        # La diferencia va en los dos sentidos también para los cables: un puente
        # con la marca de este laboratorio que ya no une nada es basura suya.
        puentes = [{"iface": "b_rte1e9_wsp1e9", "type": "bridge", "cidr": None,
                    "comments": "netlabs lab=b_router_dos_puestos space=10.44.9.0/24 cable=b_rte1e9_wsp1e9"}]
        plan = identity.plan(mundo(bridges=puentes), laboratorio(), entorno())
        retiros = [s for s in plan["steps"] if s["op"] == "bridge_destroy"]
        self.assertEqual([s["bridge"] for s in retiros], ["b_rte1e9_wsp1e9"])

    def test_no_toca_un_puente_sin_marca_aunque_sobre(self):
        # Un puente sin marca no es de este laboratorio: puede ser del hipervisor
        # o de otro. Retirarlo sería borrar lo que no está declarado.
        puentes = [{"iface": "vmbr30", "type": "bridge", "cidr": None, "comments": ""}]
        plan = identity.plan(mundo(bridges=puentes), laboratorio(), entorno())
        self.assertEqual([s for s in plan["steps"] if s["op"] == "bridge_destroy"], [])

    def test_rechaza_un_puente_ajeno_con_el_mismo_nombre(self):
        puentes = [{"iface": "b_rte1e1_wsp1e1", "type": "bridge", "cidr": None, "comments": ""}]
        with self.assertRaisesRegex(identity.LabError, "no es suyo"):
            identity.plan(mundo(bridges=puentes), laboratorio(), entorno())

    def test_rechaza_un_puerto_sin_cable(self):
        # Un puerto declarado sin cable no es una red: es un olvido. El plan lo
        # dice en vez de dejar la interfaz colgando de un puente que no existe.
        lab = copy.deepcopy(laboratorio())
        lab["cables"] = lab["cables"][:1]
        with self.assertRaisesRegex(identity.LabError, "no está en ningún cable"):
            identity.plan(mundo(), lab, entorno())

    def test_rechaza_un_cable_que_mezcla_dos_redes(self):
        lab = copy.deepcopy(laboratorio())
        lab["cables"][0]["z"] = {"node": "wsp2", "port": 1}
        with self.assertRaisesRegex(identity.LabError, "misma red"):
            identity.plan(mundo(), lab, entorno())

    def test_manda_lo_escrito_en_el_config_no_lo_que_esta_en_marcha(self):
        # `/cluster/resources` da la memoria viva: una máquina encendida a la que se le
        # cambia la memoria en el config sigue con la vieja hasta reiniciar. Si el plan
        # comparase contra la viva, no vería esa diferencia justo cuando existe.
        vivos = [{"vmid": 210, "name": "rte1", "type": "qemu", "pool": "b_router_dos_puestos",
                  "status": "running", "cores": 1, "memory_bytes": 256 * 1024 * 1024,
                  "config_cores": 1, "config_memory": 200}]
        plan = identity.plan(mundo(invitados=vivos), laboratorio(), entorno())
        paso = next(s for s in plan["steps"] if s["op"] == "guest_set")
        self.assertEqual(paso["tenia"]["memory"], 200)
        self.assertTrue(any("memoria 200 ->" in e for e in plan["effects"]), plan["effects"])

    def test_una_tarjeta_distinta_rehace_solo_ese_invitado(self):
        """Una tarjeta que no es la declarada rehace ese invitado y sólo ese.

        Demuestra que la diferencia mira las tarjetas del config: un router que ya
        existía con la gestión en otra pata conserva el acceso REST y se queda sin la
        salida nueva si el plan no lo dice. Con las tarjetas iguales no hay paso; con
        una cambiada, se rehace sólo ese invitado. Y con la MAC cambiada también: es lo
        que ata una reserva DHCP a su tarjeta, así que una tarjeta que conserva el puente
        y pierde su MAC deja la reserva apuntando a una tarjeta que ya no existe.
        """
        primero = identity.plan(mundo(), laboratorio(), entorno())
        built = next(n for n in primero["nodes"] if n["role"] == "rte1")
        viejos = [{
            "vmid": built["vmid"], "name": "rte1", "type": "qemu",
            "pool": "b_router_dos_puestos", "status": "running",
            "config_cores": built["cores"], "config_memory": built["memory"],
            "config_interfaces": {
                f"net{i['index']}": f"virtio={i['mac']},bridge={i['bridge']}"
                for i in built["interfaces"]
            },
        }]
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        self.assertEqual([s for s in plan["steps"] if s["op"] == "guest_recreate"], [])
        viejos[0]["config_interfaces"]["net2"] = "virtio=BC:24:00:00:00:00,bridge=vmbr_otro"
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        rehacer = [s for s in plan["steps"] if s["op"] == "guest_recreate"]
        self.assertEqual([s["vmid"] for s in rehacer], [built["vmid"]])
        self.assertIn("tarjetas", rehacer[0]["motivo"])

    def test_un_puente_renombrado_mueve_la_tarjeta_sin_rehacer_el_invitado(self):
        """Un cable que cambia de nombre no se lleva por delante al invitado ni su disco.

        Demuestra que la diferencia distingue «otra tarjeta» de «la misma tarjeta por
        otro cable»: con el mismo índice y la misma MAC y sólo el puente distinto, el
        plan pide un `guest_set` que reescribe la línea `netN` —no un `guest_recreate`,
        que retira el invitado con `purge=1` y se lleva lo que tuviera dentro—. Y con
        las tarjetas ya movidas, el plan siguiente no tiene nada que hacer.
        """
        primero = identity.plan(mundo(), laboratorio(), entorno())
        built = next(n for n in primero["nodes"] if n["role"] == "rte1")
        nuevos = {i["index"]: i["bridge"] for i in built["interfaces"]}
        viejos = [{
            "vmid": built["vmid"], "name": "rte1", "type": "qemu",
            "pool": "b_router_dos_puestos", "status": "running",
            "config_cores": built["cores"], "config_memory": built["memory"],
            "config_interfaces": {
                f"net{i['index']}": f"virtio={i['mac']},bridge=viejo_{i['index']}"
                for i in built["interfaces"]
            },
        }]
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        self.assertEqual([s for s in plan["steps"] if s["op"] == "guest_recreate"], [])
        paso = next(s for s in plan["steps"] if s["op"] == "guest_set")
        self.assertEqual(sorted(paso["redes"]), sorted(f"net{i}" for i in nuevos))
        self.assertIn(f"bridge={nuevos[0]}", paso["redes"]["net0"])
        # La MAC viaja intacta: es la misma tarjeta, no una nueva.
        self.assertIn(f"virtio={built['interfaces'][0]['mac']}", paso["redes"]["net0"])
        self.assertEqual(paso["movidas"][0],
                         {"index": 0, "antes": "viejo_0", "ahora": nuevos[0]})
        self.assertTrue(any(f"net0 viejo_0 -> {nuevos[0]}" in e for e in plan["effects"]),
                        plan["effects"])

        # Con el config ya movido, el segundo plan no tiene nada que hacer.
        for indice, linea in paso["redes"].items():
            viejos[0]["config_interfaces"][indice] = linea
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        self.assertEqual([s for s in plan["steps"]
                          if s["op"] in ("guest_set", "guest_recreate")], [])

    def test_una_tarjeta_sin_puente_se_reconecta_en_vez_de_reintentarse_siempre(self):
        """Una tarjeta desconectada a mano recupera su `bridge=` en el primer apply.

        Demuestra que la diferencia reescribe la línea `netN` aunque el par `bridge=`
        no exista: si sólo sustituyera un campo ya presente, el invitado se pararía y
        arrancaría en cada `apply` sin volver a conectarse nunca.
        """
        primero = identity.plan(mundo(), laboratorio(), entorno())
        built = next(n for n in primero["nodes"] if n["role"] == "rte1")
        viejos = [{
            "vmid": built["vmid"], "name": "rte1", "type": "qemu",
            "pool": "b_router_dos_puestos", "status": "running",
            "config_cores": built["cores"], "config_memory": built["memory"],
            "config_interfaces": {
                # La tarjeta 0 perdió su salida; el resto sigue como la dejó el motor.
                f"net{i['index']}": (f"virtio={i['mac']}" if i["index"] == 0 else
                                     f"virtio={i['mac']},bridge={i['bridge']}")
                for i in built["interfaces"]
            },
        }]
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        paso = next(s for s in plan["steps"] if s["op"] == "guest_set")
        self.assertIn(f"bridge={built['interfaces'][0]['bridge']}", paso["redes"]["net0"])
        self.assertIn(f"virtio={built['interfaces'][0]['mac']}", paso["redes"]["net0"])

        viejos[0]["config_interfaces"]["net0"] = paso["redes"]["net0"]
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        self.assertEqual([s for s in plan["steps"] if s["op"] == "guest_set"], [])

    def test_una_boca_que_se_cablea_deja_de_tener_el_enlace_bajado(self):
        """Cablear una boca libre retira `link_down=1`, o el enlace sigue caído.

        Demuestra que mover la tarjeta al puente del cable no basta: la boca nació
        caída porque no tenía cable, y al tenerlo hay que levantar el enlace en Proxmox
        —RouterOS no lo hace por su cuenta—. Y que una boca que se queda sin cable
        vuelve a nacer caída, para no dejar dos equipos unidos por un puente ciego.
        """
        antes = laboratorio("g_bocas_del_aparato")
        plan_antes = identity.plan(mundo(), antes, entorno())
        built_antes = next(n for n in plan_antes["nodes"] if n["role"] == "swc1")
        cableada = next(i for i in built_antes["interfaces"] if i["name"] == "ether3")
        self.assertTrue(cableada["dummy"])
        viejos = [{
            "vmid": built_antes["vmid"], "name": "swc1", "type": "qemu",
            "pool": "g_bocas_del_aparato", "status": "running",
            "config_cores": built_antes["cores"], "config_memory": built_antes["memory"],
            "config_interfaces": {
                f"net{i['index']}": f"virtio={i['mac']},bridge={i['bridge']}"
                                   + (",link_down=1" if i["dummy"] else "")
                for i in built_antes["interfaces"]
            },
        }]

        # La misma boca pasa a estar cableada a una segunda pata del puesto, en la
        # misma red que ya sirve el switch.
        despues = copy.deepcopy(antes)
        for n in despues["nodes"]:
            if n["role"] == "wsp1":
                n["networks"] = ["lan1", "lan1"]
            if n["role"] == "swc1":
                n["networks"]["ether3"] = "lan1"
        despues["cables"].append({"a": {"node": "wsp1", "port": 2},
                                  "z": {"node": "swc1", "port": "ether3"}})
        plan = identity.plan(mundo(invitados=viejos), despues, entorno())
        paso = next(s for s in plan["steps"] if s["op"] == "guest_set")
        linea = paso["redes"][f"net{cableada['index']}"]
        built_despues = next(n for n in plan["nodes"] if n["role"] == "swc1")
        cableada_despues = next(i for i in built_despues["interfaces"]
                                if i["name"] == "ether3")
        self.assertFalse(cableada_despues["dummy"])
        self.assertNotIn("link_down", linea)
        self.assertIn(f"bridge={cableada_despues['bridge']}", linea)

        # Y al revés: la boca que pierde su cable vuelve a quedar caída.
        viejos[0]["config_interfaces"][f"net{cableada['index']}"] = linea
        plan = identity.plan(mundo(invitados=viejos), antes, entorno())
        paso = next(s for s in plan["steps"] if s["op"] == "guest_set")
        self.assertIn("link_down=1",
                      paso["redes"][f"net{cableada['index']}"])

    def test_un_contenedor_que_cambia_de_red_escribe_su_direccion_nueva(self):
        """Un LXC que pasa a otra red arranca con la dirección y la puerta declaradas.

        Demuestra que mover la tarjeta no basta: si el contenedor conserva el `ip=` y
        el `gw=` viejos, arranca en la red nueva con la dirección de la anterior y deja
        de ser alcanzable en la que el laboratorio declara. Y que con la línea escrita
        el plan siguiente no vuelve a tocarlo.
        """
        antes = laboratorio()
        plan_antes = identity.plan(mundo(), antes, entorno())
        built_antes = next(n for n in plan_antes["nodes"] if n["role"] == "wsp1")
        viejos = [{
            "vmid": built_antes["vmid"], "name": "wsp1", "type": "lxc",
            "pool": "b_router_dos_puestos", "status": "running",
            "config_cores": built_antes["cores"], "config_memory": built_antes["memory"],
            "config_interfaces": {
                f"net{i['index']}": (f"name=eth{i['index']},bridge={i['bridge']},"
                                     f"hwaddr={i['mac']},ip=dhcp")
                for i in built_antes["interfaces"]
            },
        }]

        # El puesto pasa de DHCP a una dirección fija en su misma red: la tarjeta no
        # cambia de cable, pero la dirección escrita ya no es la declarada.
        despues = copy.deepcopy(antes)
        for n in despues["nodes"]:
            if n["role"] == "wsp1":
                n["address"] = "10.44.1.50/24"
        plan = identity.plan(mundo(invitados=viejos), despues, entorno())
        paso = next(s for s in plan["steps"] if s["op"] == "guest_set")
        linea = paso["redes"]["net0"]
        self.assertIn("ip=10.44.1.50/24", linea)
        self.assertIn("gw=10.44.1.1", linea)
        self.assertNotIn("ip=dhcp", linea)
        self.assertTrue(any("dirección" in e and "10.44.1.50/24" in e
                            for e in plan["effects"]), plan["effects"])

        viejos[0]["config_interfaces"]["net0"] = linea
        plan = identity.plan(mundo(invitados=viejos), despues, entorno())
        self.assertEqual([s for s in plan["steps"] if s["op"] == "guest_set"], [])

    def test_una_mac_distinta_rehace_el_invitado_y_su_reserva_juntos(self):
        """Una MAC que no es la derivada rehace el invitado, para que la reserva case.

        Demuestra que la diferencia mira la MAC escrita en la tarjeta y no sólo su
        puente: si la reserva DHCP se re-deriva y la tarjeta se queda con la vieja, el
        puesto pierde la dirección reservada en cuanto renueve. Rehacer el invitado pone
        la MAC derivada en la tarjeta y la reserva, que viaja en la configuración del
        router, se escribe en el mismo plan.
        """
        lab = laboratorio()
        for n in lab["nodes"]:
            if n["role"] == "wsp1":
                n["address"] = "dhcp"
                n["reserve"] = "10.44.1.150"
        primero = identity.plan(mundo(), lab, entorno())
        built = next(n for n in primero["nodes"] if n["role"] == "wsp1")
        viejos = [{
            "vmid": built["vmid"], "name": "wsp1", "type": "lxc",
            "pool": "b_router_dos_puestos", "status": "running",
            "config_cores": built["cores"], "config_memory": built["memory"],
            "config_interfaces": {
                # La primera tarjeta con la MAC de antes de la derivación nueva; el resto,
                # como las deja el motor.
                f"net{i['index']}": (f"name=eth{i['index']},bridge={i['bridge']},"
                                     f"hwaddr={'BC:24:00:00:00:00' if i['index'] == 0 else i['mac']}")
                for i in built["interfaces"]
            },
        }]
        plan = identity.plan(mundo(invitados=viejos), lab, entorno())
        rehacer = [s for s in plan["steps"] if s["op"] == "guest_recreate"]
        self.assertEqual([s["vmid"] for s in rehacer], [built["vmid"]])
        self.assertIn("tarjetas", rehacer[0]["motivo"])
        # Y la reserva DHCP lleva la MAC nueva, la misma que la tarjeta que se rehace.
        rte1 = next(n for n in plan["nodes"] if n["role"] == "rte1")
        concesiones = [c for s in rte1["configure"]["dhcp_server"]
                       for c in s.get("leases") or [] if c["role"] == "wsp1"]
        self.assertEqual([c["mac"] for c in concesiones], [built["interfaces"][0]["mac"]])

    def test_cambiar_de_contenedor_a_maquina_rehace_solo_ese_invitado(self):
        # Lo que no se cambia en caliente se rehace, pero rehacer no es destruir el
        # laboratorio: el paso lleva el vmid exacto y no arrastra a ningún otro.
        viejos = [{"vmid": 200, "name": "rte1", "type": "lxc", "pool": "b_router_dos_puestos",
                   "description": "netlabs lab=b_router_dos_puestos role=rte1", "status": "running"}]
        plan = identity.plan(mundo(invitados=viejos), laboratorio(), entorno())
        rehacer = [s for s in plan["steps"] if s["op"] == "guest_recreate"]
        self.assertEqual([s["vmid"] for s in rehacer], [200])
        self.assertIn("lxc", rehacer[0]["motivo"])
        self.assertEqual(rehacer[0]["built"]["vmid"], 200)


class LaPuertaDeLosVerbosQueBorran(unittest.TestCase):
    """`destroy` comprueba lo declarado como `plan`: también borra por espacio de direcciones.

    El destroy retira de la vista las subredes que caen en `address_spaces` y las rutas
    hacia esas redes. Si la única puerta fuera la del plan, una declaración copiada y
    ampliada a mano —sin plan de por medio— se llevaría por delante el rastro de otro
    laboratorio o rutas de la red de gestión.
    """

    PUENTE_AJENO = {"iface": "b_rte1e1_wsp1e1", "type": "bridge", "cidr": None,
                    "comments": "netlabs lab=otro space=10.44.1.0/24 cable=b_rte1e1_wsp1e1"}

    def test_un_espacio_que_pisa_el_de_otro_laboratorio_vivo_se_rechaza_sin_pasar_por_el_plan(self):
        with self.assertRaisesRegex(identity.LabError, "se pisa con el de 'otro'"):
            identity.validate_world(mundo(bridges=[self.PUENTE_AJENO]),
                                    laboratorio(), entorno())

    def test_un_espacio_que_pisa_la_red_de_gestion_se_rechaza_sin_pasar_por_el_plan(self):
        lab = copy.deepcopy(laboratorio())
        lab["address_spaces"] = ["10.30.1.0/24"]
        with self.assertRaisesRegex(identity.LabError, "red de gestión"):
            identity.validate_world(mundo(), lab, entorno())

    def test_un_mundo_limpio_pasa_la_puerta(self):
        """Sin esto, la puerta podría rechazarlo todo y pasar por «estricta»."""
        self.assertIsNone(identity.validate_world(mundo(), laboratorio(), entorno()))

    def test_el_destroy_abre_la_puerta_antes_de_tocar_la_vista(self):
        """Medido en el código: la comprobación va antes de `netxms_retirar.yml`.

        El orden es el requisito —«comprobar antes de tocar nada»—: si la puerta se
        incluyera después, las subredes ya estarían borradas cuando dijera que no.
        """
        lineas = (RAIZ / "deployment_engine" / "playbooks" / "destroy.yml").read_text(
            encoding="utf-8").splitlines()
        puerta = next(n for n, linea in enumerate(lineas, 1)
                      if "netlabs_validar_mundo" in linea)
        vista = next(n for n, linea in enumerate(lineas, 1)
                     if "tasks/netxms_retirar.yml" in linea)
        self.assertLess(puerta, vista)


class ElPlanDeControl(unittest.TestCase):
    """Un laboratorio de control adopta un invitado que ya existía; no lo crea."""

    def test_control_adopta_el_invitado_por_su_nombre_y_su_pool(self):
        viejos = [{"vmid": 102, "name": "netxms", "type": "lxc", "pool": "a_bootstrap",
                   "description": "netlabs lab=a_bootstrap role=netxms", "status": "running"}]
        plan = identity.plan(mundo(invitados=viejos, pools=["a_bootstrap"]),
                             laboratorio("a_bootstrap"), entorno())
        self.assertEqual(plan["pool"], "a_bootstrap")
        self.assertEqual([n["vmid"] for n in plan["nodes"]], [102])
        # Adoptar no es crear: ningún paso de creación ni de arranque.
        self.assertEqual([s["op"] for s in plan["steps"]], ["interior_converge"])

    def test_control_usa_los_recursos_que_declara_el_sitio(self):
        # El invitado de control ES el de gestión, que se declara en `netlabs.yml`: si el
        # laboratorio no dice otra cosa, sus recursos son los del sitio. Sin esto, el plan
        # pedía 1 core contra los 2 del invitado vivo y `plan`/`apply a_bootstrap` se paraba
        # diciendo que hacía falta destroy —un desacuerdo que no existe en la realidad—.
        env = entorno()
        vivos = [{"vmid": 102, "name": "netxms", "type": "lxc", "pool": "a_bootstrap",
                  "description": "netlabs lab=a_bootstrap role=netxms", "status": "running",
                  "cores": env["management"]["cores"],
                  "memory_bytes": env["management"]["memory"] * 1024 * 1024}]
        plan = identity.plan(mundo(invitados=vivos, pools=["a_bootstrap"]),
                             laboratorio("a_bootstrap"), entorno())
        self.assertEqual(plan["nodes"][0]["cores"], env["management"]["cores"])
        self.assertEqual(plan["nodes"][0]["memory"], env["management"]["memory"])

    def test_control_puede_sobreescribir_los_recursos_del_sitio(self):
        lab = laboratorio("a_bootstrap")
        lab["nodes"][0]["resources"] = {"cores": 4}
        plan = identity.plan(mundo(), lab, entorno())
        self.assertEqual(plan["nodes"][0]["cores"], 4)

    def test_un_aparato_de_red_sin_recursos_declarados_trae_su_tamano_de_fabrica(self):
        """Un core, 256 MB y 1 GB de disco: lo que se mide en un aparato de red desplegado.

        Medido: 61–74 MB y 0,6 % de CPU con sus bocas todas y el SNMP en marcha. El
        laboratorio no tiene que repetir ese tamaño en cada equipo para no llevarse 512.
        """
        lab = laboratorio("b_router_dos_puestos")
        for nodo in lab["nodes"]:
            nodo.pop("resources", None)
        plan = identity.plan(mundo(), lab, entorno())
        red = [n for n in plan["nodes"] if n["type"] in ("router", "switch", "firewall")]
        self.assertTrue(red, "el laboratorio de prueba no tiene aparatos de red")
        for nodo in red:
            self.assertEqual((nodo["cores"], nodo["memory"], nodo["disk"]), (1, 256, 1),
                             f"{nodo['name']} no trae el tamaño de fábrica")

    def test_un_nodo_final_sin_recursos_declarados_trae_dos_de_disco(self):
        """El puesto y el servidor sí necesitan disco: dos de fábrica, y el suyo si lo dice."""
        lab = laboratorio("b_router_dos_puestos")
        for nodo in lab["nodes"]:
            nodo.pop("resources", None)
        plan = identity.plan(mundo(), lab, entorno())
        finales = [n for n in plan["nodes"]
                   if n["type"] not in ("router", "switch", "firewall", "control")]
        self.assertTrue(finales, "el laboratorio de prueba no tiene nodos finales")
        for nodo in finales:
            self.assertEqual((nodo["cores"], nodo["memory"], nodo["disk"]), (1, 256, 2),
                             f"{nodo['name']} no trae el tamaño de fábrica")

    def test_lo_declarado_manda_sobre_el_tamano_de_fabrica(self):
        lab = laboratorio("b_router_dos_puestos")
        for nodo in lab["nodes"]:
            nodo["resources"] = {"cores": 4, "memory": 2048, "disk": 8}
        plan = identity.plan(mundo(), lab, entorno())
        for nodo in plan["nodes"]:
            self.assertEqual((nodo["cores"], nodo["memory"], nodo["disk"]), (4, 2048, 8))

    def test_control_sin_pool_ni_invitado_crea_el_que_falta(self):
        plan = identity.plan(mundo(), laboratorio("a_bootstrap"), entorno())
        self.assertEqual([s["op"] for s in plan["steps"]],
                         ["pool_ensure", "guest_create", "interior_converge"])

    def test_control_declara_la_convergencia_de_su_interior(self):
        # El plan no puede leer el interior sin entrar, así que lo declara como
        # paso pendiente: decir "nada que hacer" con un interior sin converger
        # sería una mentira, y el segundo apply no podría distinguirse del primero.
        plan = identity.plan(mundo(), laboratorio("a_bootstrap"), entorno())
        paso = next(s for s in plan["steps"] if s["op"] == "interior_converge")
        self.assertEqual(paso["role"], "netxms")
        # Mundo vacío: el menor vmid libre es el 100 y su dirección se deriva de él.
        self.assertEqual(paso["address"], "10.30.0.101")
        self.assertTrue([e for e in plan["effects"] if "converger el interior" in e])

    def test_control_no_dibuja_cables_ni_redes(self):
        plan = identity.plan(mundo(), laboratorio("a_bootstrap"), entorno())
        self.assertEqual(plan["tunnel_forwards"], [])
        self.assertFalse([s for s in plan["steps"] if s["op"].startswith("bridge")])
        self.assertEqual(plan["nodes"][0]["networks"], [])


class LasRutas(unittest.TestCase):
    """Una ruta por espacio declarado, con el router del laboratorio como salto.

    Las pone el invitado de gestión —por donde entra el SSH del motor y donde vive
    lo que observa—: sin ellas el laboratorio se despliega y no se ve.
    """

    @staticmethod
    def nodo(role, tipo, address, mgmt, management=True):
        return {"role": role, "type": tipo, "address": address,
                "mgmt_address": mgmt, "management": management}

    def test_una_ruta_por_espacio_con_el_router_como_salto(self):
        lab = {"address_spaces": ["10.44.0.0/16"]}
        nodes = [self.nodo("rte1", "router", "10.44.1.1/24", "10.30.0.104")]
        self.assertEqual(identity._rutas(lab, nodes),
                         [{"space": "10.44.0.0/16", "via": "10.30.0.104",
                           "role": "rte1", "prueba": "10.44.1.1", "alcance": "salto"}])
        # El salto es la dirección de gestión: por la del laboratorio no se llega
        # desde la red de gestión, que es de donde sale todo lo que observa.
        self.assertNotEqual(identity._rutas(lab, nodes)[0]["via"], "10.44.1.1")

    def test_el_salto_es_el_primer_router_declarado_dentro_del_espacio(self):
        lab = {"address_spaces": ["10.44.0.0/16"]}
        nodes = [self.nodo("swc1", "switch", None, "10.30.0.109"),
                 self.nodo("rte2", "router", "10.44.9.1/24", "10.30.0.108"),
                 self.nodo("rte1", "router", "10.44.1.1/24", "10.30.0.104")]
        # Un switch no enruta; entre dos routers decide el orden de la declaración.
        self.assertEqual(identity._rutas(lab, nodes)[0]["role"], "rte2")

    def test_un_router_sin_pata_de_gestion_no_puede_ser_el_salto(self):
        lab = {"address_spaces": ["10.44.0.0/16"]}
        nodes = [self.nodo("rte1", "router", "10.44.1.1/24", None, management=False)]
        self.assertEqual(identity._rutas(lab, nodes), [])

    def test_un_router_de_varias_patas_cuenta_por_cualquiera_de_ellas(self):
        # Un router que enruta entre varias redes declara sus direcciones en
        # `configure.addresses`. Mirando sólo `address` quedaría fuera de su propio
        # espacio —su primera pata está en otra red— y ese espacio se quedaría sin
        # ruta. El salto de prueba es la primera pata que cae dentro.
        lab = {"address_spaces": ["10.44.0.0/16"]}
        router = self.nodo("rte1", "router", "10.55.0.1/24", "10.30.0.104")
        router["configure"] = {"addresses": [
            {"address": "10.55.0.1/24"},
            {"address": "10.44.1.1/24"},
        ]}
        self.assertEqual(identity._rutas(lab, [router]),
                         [{"space": "10.44.0.0/16", "via": "10.30.0.104",
                           "role": "rte1", "prueba": "10.44.1.1", "alcance": "salto"}])

    def test_se_sondea_una_direccion_detras_del_router_cuando_se_declara(self):
        # El router contesta a su propia pata aunque no reenvíe hacia atrás. Si el
        # laboratorio declara una dirección **detrás** de él —otra pata, dentro del mismo
        # espacio—, esa es la que se sondea: es lo único que demuestra que reenvía.
        lab = {"address_spaces": ["10.44.0.0/16"]}
        router = self.nodo("rte1", "router", "10.44.1.1/24", "10.30.0.104")
        puesto = self.nodo("wsp1", "workstation", "10.44.1.50/24", None, management=False)
        self.assertEqual(identity._rutas(lab, [router, puesto]),
                         [{"space": "10.44.0.0/16", "via": "10.30.0.104", "role": "rte1",
                           "prueba": "10.44.1.50", "alcance": "red"}])

    def test_un_espacio_sin_router_no_inventa_salto(self):
        lab = {"address_spaces": ["10.44.0.0/16", "10.99.0.0/16"]}
        nodes = [self.nodo("rte1", "router", "10.44.1.1/24", "10.30.0.104")]
        self.assertEqual([r["space"] for r in identity._rutas(lab, nodes)], ["10.44.0.0/16"])

    def test_el_plan_del_laboratorio_lleva_sus_rutas_y_lo_dice(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        rte1 = next(n for n in plan["nodes"] if n["role"] == "rte1")
        self.assertEqual(plan["rutas"],
                         [{"space": "10.44.0.0/16", "via": rte1["mgmt_address"],
                           "role": "rte1", "prueba": "10.44.1.1", "alcance": "salto"}])
        self.assertTrue([e for e in plan["effects"] if "vista desde la gestión" in e])
        # El plan dice hasta dónde llega la comprobación: sin dirección detrás del
        # router, lo que se comprueba es el salto, no la red.
        self.assertTrue([e for e in plan["effects"] if "se comprueba el salto" in e])
        # Las rutas viven dentro del invitado de gestión: el plan no las puede leer
        # sin entrar, así que las declara como trabajo pendiente.
        self.assertEqual([s["op"] for s in plan["steps"] if s["op"] == "rutas_converge"],
                         ["rutas_converge"])

    def test_un_espacio_sin_router_se_dice_en_el_plan(self):
        lab = laboratorio()
        lab["address_spaces"].append("10.99.0.0/16")
        plan = identity.plan(mundo(), lab, entorno())
        self.assertEqual([r["space"] for r in plan["rutas"]], ["10.44.0.0/16"])
        self.assertTrue([e for e in plan["effects"]
                         if "10.99.0.0/16 no tiene ningún router dentro" in e])

    def test_el_plan_de_control_no_tiene_rutas(self):
        # El invitado de gestión no se observa a sí mismo: no declara espacios.
        plan = identity.plan(mundo(), laboratorio("a_bootstrap"), entorno())
        self.assertEqual(plan["rutas"], [])


class ElSitio(unittest.TestCase):
    """El invitado de gestión: se adopta el que ya corre, no se crea otro al lado."""

    def test_reconoce_al_invitado_por_su_nombre_aunque_cambie_el_pool(self):
        # Renombrar el laboratorio de control cambia el nombre de su pool: si el motor
        # reconociera su invitado por el pool, lo daría por ausente y crearía un segundo
        # servicio de observación junto al que ya está en pie.
        viejos = [{"vmid": 102, "name": "netxms", "type": "lxc", "pool": "lab-00_bootstrap",
                   "status": "running"}]
        sitio = identity.site(mundo(invitados=viejos), entorno())
        self.assertEqual(sitio["vmid"], 102)
        self.assertTrue(sitio["exists"])
        self.assertEqual(sitio["pool"], "a_bootstrap")
        self.assertEqual(sitio["pool_actual"], "lab-00_bootstrap")
        self.assertTrue(sitio["mover"])

    def test_sin_invitado_de_gestion_no_lo_da_por_existente(self):
        sitio = identity.site(mundo(), entorno())
        self.assertFalse(sitio["exists"])
        self.assertFalse(sitio["mover"])
        self.assertIsNone(sitio["pool_actual"])


class Documentacion(unittest.TestCase):
    def test_la_documentacion_generada_no_lleva_nada_derivado(self):
        texto = identity.render_docs(laboratorio(), entorno())
        self.assertIn("rte1", texto)
        self.assertIn("10.44.2.0/24", texto)
        self.assertNotIn("vmid", texto.lower())
        self.assertNotIn("BC:24:11", texto)

    def test_la_documentacion_generada_es_estable(self):
        self.assertEqual(identity.render_docs(laboratorio(), entorno()),
                         identity.render_docs(laboratorio(), entorno()))

    def test_la_pagina_lleva_el_plano_dentro(self):
        """El plano se ve en la página: apunta a su `.svg` suelto, escrito en la misma pasada.

        Estuvo escrito dentro, como SVG en texto, para que cupiera en el diff y para no
        dejar imágenes junto al `.md`. GitHub no pinta SVG en línea —lo sanea y lo
        borra—, así que la página se abría sin plano justo donde se lee el repositorio.
        Ahora apunta a su fichero, que ya existe, que sale del MISMO dibujo en la MISMA
        pasada (`docs.escribir_plano`) y que `docs --check` compara: no hay dos verdades
        y no hay una imagen que se pueda quedar vieja sin que la página también lo esté.
        """
        lab = laboratorio()
        texto = identity.render_docs(lab, entorno())
        # La página enseña el plano de su laboratorio, por su nombre, y no otro.
        self.assertIn(f"![Plano de {lab['lab']}]({lab['lab']}-topologia.svg)", texto)
        # Ni SVG en línea —que GitHub borra— ni una segunda imagen que discrepue.
        self.assertEqual(texto.count("<svg"), 0)
        self.assertNotIn("-topologia.png", texto)
        self.assertIn(">Topología<", texto.replace("### Topología", ">Topología<"))
        # Un solo dibujo: dos planos del mismo dato acababan discrepando entre sí.
        self.assertNotIn("Cableado (L2)", texto)
        # Nada de bloques de otro lenguaje de dibujo: una sola verdad, la del motor.
        self.assertNotIn("```mermaid", texto)
        self.assertNotIn("```", texto)
        self.assertNotIn("mermaid", texto)

    def test_los_planos_salen_enteros_de_la_declaracion(self):
        """Ni un equipo inventado ni uno olvidado: lo que no está en el YAML no se dibuja."""
        lab = laboratorio()
        topologia = plano.plano(lab, "topologia")
        cableado = plano.plano(lab, "cableado")

        # Cada equipo aparece con su nombre, y cada red con el suyo y su subred.
        for nodo in lab["nodes"]:
            self.assertIn(f">{nodo["role"]}<", topologia + cableado)
        for net in lab["networks"]:
            self.assertIn(plano._bloque(net["address"]), topologia)
            self.assertIn(f">{net["name"]}<", topologia)

        # La topología dibuja la jerarquía: la pata del equipo que cruza de un área a
        # otra, una por área que toca, más los cables entre equipos de la misma área.
        # El cableado dibuja los cables declarados, uno por línea. `after` sólo ordena
        # el arranque y la colocación, no dibuja líneas.
        def conexiones(svg):
            # El gris de línea es el de una conexión: los símbolos no lo usan.
            return svg.count('stroke="#94a3b8"')

        self.assertEqual(conexiones(topologia), 2)  # rte1: una pata a lan1 y otra a lan2
        self.assertEqual(conexiones(cableado), len(lab["cables"]))

        # La clase la dice el símbolo, plano y de línea: el router es el círculo con las
        # cuatro flechas y el switch la caja con las flechas cruzadas. Un laboratorio sin
        # switches no puede acabar con un símbolo de switch.
        self.assertIn('<circle r="15.5"', topologia)
        self.assertNotIn('<rect x="-24" y="-10" width="48" height="20"', topologia)

        # Y un laboratorio con switches los dibuja, con su clase en la clave.
        lab_c = laboratorio("c_enrutar_y_conmutar")
        svg_c = plano.plano(lab_c, "topologia")
        self.assertIn('<rect x="-24" y="-10" width="48" height="20"', svg_c)

    def test_el_plano_escribe_lo_que_no_cambia(self):
        """La dirección estática va en su equipo y el rango servido, en su red.

        Un plano que sólo dice «dhcp» esconde justo lo que hay que apuntar en un papel:
        qué dirección tiene cada equipo y qué rango reparte la red.
        """
        svg = plano.plano(laboratorio(), "topologia")

        # El router enseña una dirección por pata, no una sola ni ninguna.
        self.assertIn(">10.44.1.1/24<", svg)
        self.assertIn(">10.44.2.1/24<", svg)
        # El rango que sirve cada red, en la cabecera de su área y sin repetir la subred.
        self.assertIn(">dhcp 10.44.1.100-199<", svg)
        self.assertIn(">dhcp 10.44.2.100-199<", svg)
        # Un puesto que sale por DHCP lo dice, que también es un dato fijo del plano.
        self.assertIn(">dhcp<", svg)

    def test_un_equipo_en_tres_redes_se_rodea_de_ellas(self):
        """Un espacio de direcciones es una caja, y las redes que contiene van dentro.

        Las áreas hermanas no se pisan —dos redes solapadas se leen como una—, pero
        un área SÍ contiene a las suyas: eso es lo que dice la numeración.
        """
        lab = {"lab": "tres_redes", "address_spaces": ["10.70.0.0/16"],
               "networks": [{"name": "lan", "address": "10.70.1.0/24"},
                            {"name": "dmz", "address": "10.70.2.0/24"},
                            {"name": "wan", "address": "10.70.3.0/24"}],
               "nodes": [
                   {"role": "fwl1", "type": "firewall", "stage": 1,
                    "networks": ["wan", "dmz", "lan"], "address": "dhcp"},
                   {"role": "srv1", "type": "server", "stage": 2, "after": ["fwl1"],
                    "networks": ["dmz"], "address": "10.70.2.10/24"},
                   {"role": "swa1", "type": "switch", "stage": 2, "after": ["fwl1"],
                    "networks": ["lan"]},
                   {"role": "wsp1", "type": "workstation", "stage": 3, "after": ["swa1"],
                    "networks": ["lan"], "address": "dhcp"}],
               "cables": []}
        svg = plano.plano(lab, "topologia")

        cajas = [tuple(float(v) for v in c) for c in re.findall(
            r'<rect x="(-?[\d.]+)" y="(-?[\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="14"',
            svg)]
        # Tres redes declaradas y el espacio que las contiene: 10.70.x.x.
        self.assertEqual(len(cajas), 4)

        def dentro(pequena, grande):
            x1, y1, w1, h1 = pequena
            x2, y2, w2, h2 = grande
            return (x2 <= x1 and y2 <= y1 and x1 + w1 <= x2 + w2
                    and y1 + h1 <= y2 + h2)

        madres = [c for c in cajas if all(dentro(o, c) for o in cajas if o is not c)]
        self.assertEqual(len(madres), 1, "el espacio tiene que envolver a sus tres redes")
        redes = [c for c in cajas if c is not madres[0]]
        for i, (x1, y1, w1, h1) in enumerate(redes):
            for x2, y2, w2, h2 in redes[i + 1:]:
                # Dos redes hermanas que se solapan en el dibujo se leen como una sola.
                self.assertFalse(x1 < x2 + w2 and x2 < x1 + w1
                                 and y1 < y2 + h2 and y2 < y1 + h1,
                                 "dos áreas de red se solapan")
        for net in lab["networks"]:
            self.assertIn(f'>{net["name"]}<', svg)
        # Cada clase deja su forma: el muro del cortafuegos y la torre del servidor.
        self.assertIn('<rect x="-23" y="-13" width="46" height="26"', svg)
        self.assertIn('<rect x="-12" y="-18" width="24" height="36"', svg)

    def test_el_cableado_dice_los_puertos_de_cada_cable(self):
        lab = {"lab": "x", "address_spaces": ["10.9.0.0/16"],
               "networks": [{"name": "lan", "address": "10.9.0.0/24"}],
               "nodes": [{"role": "r", "type": "router", "stage": 1, "networks": ["lan"],
                          "address": "10.9.0.1/24"},
                         {"role": "s", "type": "switch", "stage": 2, "after": ["r"],
                          "networks": ["lan", "lan"]},
                         {"role": "h", "type": "workstation", "stage": 3, "after": ["s"],
                          "networks": ["lan"], "address": "dhcp"}],
               "cables": ["r:1 -> s:1",
                         "s:2 -> h:1"]}
        svg = plano.plano(lab, "cableado")
        # Un cable, una línea; y cada punta con su puerto, junto al equipo que lo ocupa.
        self.assertEqual(svg.count('stroke="#94a3b8"'), 2)
        self.assertEqual(re.findall(r">(p\d)<", svg), ["p1", "p1", "p2", "p1"])
        # El puerto va al costado del cable, no debajo del símbolo: ahí vive el nombre.
        self.assertIn(">s<", svg)
        # El cableado no dibuja la salida a Internet: no hay cable declarado que la una.
        self.assertNotIn("Internet", svg)


class ElRegistroDeLosEquipos(unittest.TestCase):
    """El plan declara el registro de los equipos de red en lo que observa el sitio.

    Es una de las dos cosas que viven fuera del hipervisor, así que el plan no puede
    saber si falta: la declara como trabajo y el apply escribe sólo la diferencia.
    """

    def test_el_plan_declara_el_registro_de_los_equipos_de_red(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        paso = next(s for s in plan["steps"] if s["op"] == "netxms_registro")
        # Sólo los equipos de red: los puestos no tienen credencial que registrar.
        self.assertEqual([e["role"] for e in paso["equipos"]], ["rte1"])
        self.assertTrue([e for e in plan["effects"] if "registrar en lo que observa" in e])

    def test_los_puestos_no_se_registran(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        registrados = {n["role"] for n in plan["nodes"] if n["management"]}
        declarados = {e["role"] for s in plan["steps"]
                      if s["op"] == "netxms_registro" for e in s["equipos"]}
        self.assertEqual(declarados, registrados)
        self.assertNotIn("wsp1", declarados)

    def test_un_laboratorio_de_control_no_registra_nada(self):
        # El nodo de control ES el servicio que observa: no se registra a sí mismo.
        plan = identity.plan(mundo(), laboratorio("a_bootstrap"), entorno())
        self.assertEqual([s for s in plan["steps"] if s["op"] == "netxms_registro"], [])
        self.assertEqual([s for s in plan["steps"] if s["op"] == "netxms_mapa"], [])


class ElMapaDeLaRedEnLaVista(unittest.TestCase):
    """El plan declara el mapa de la red en lo que observa el sitio, tras el registro.

    La vista dibuja su topología sola, y ese dibujo no se parece al plano: el mapa se
    coloca donde el plano lo pone, y para eso hacen falta los equipos ya registrados —
    un elemento del mapa se apoya en un equipo de la vista—, así que va después.
    """

    def test_el_plan_declara_el_mapa_tras_el_registro(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        ops = [s["op"] for s in plan["steps"]]
        self.assertIn("netxms_mapa", ops)
        self.assertLess(ops.index("netxms_registro"), ops.index("netxms_mapa"))
        self.assertTrue([e for e in plan["effects"] if "el mapa de la red" in e])

    def test_sin_equipos_de_red_no_hay_mapa(self):
        plan = identity.plan(mundo(), laboratorio("a_bootstrap"), entorno())
        self.assertEqual([s for s in plan["steps"] if s["op"] == "netxms_mapa"], [])


class ElReinicioDeUnFichero(unittest.TestCase):
    """`restart` en un fichero: la configuración de un servicio se relee al cambiarla."""

    def laboratorio_base(self):
        lab = laboratorio("a_bootstrap")
        return copy.deepcopy(lab)

    def test_un_fichero_puede_decir_qué_servicio_lo_relee(self):
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["files"][0]["restart"] = "netxms-server"
        identity.validate(lab, entorno())  # no levanta: la clave es válida

    def test_un_reinicio_que_no_es_un_nombre_de_unidad_se_rechaza(self):
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["files"][0]["restart"] = 7
        with self.assertRaises(identity.LabError):
            identity.validate(lab, entorno())

    def test_una_clave_de_mas_en_un_fichero_se_rechaza(self):
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["files"][0]["reiniciar"] = "netxms-server"
        with self.assertRaisesRegex(identity.LabError, "mode\\?, restart\\?"):
            identity.validate(lab, entorno())

    def test_una_recarga_se_puede_desprender_de_quien_la_pide(self):
        # Un servicio que reinicia `desprendido` es uno cuyo reinicio corta la conexión
        # por la que se le pide —el túnel que lleva a su invitado—: el reinicio lo ejecuta
        # systemd, no el cliente que se cortaría.
        lab = self.laboratorio_base()
        fichero = lab["nodes"][0]["configure"]["files"][0]
        fichero["restart"] = "netxms-server"
        fichero["desprende"] = True
        identity.validate(lab, entorno())  # no levanta: la clave es válida

    def test_desprender_sin_desprendido_no_tiene_sentido(self):
        lab = self.laboratorio_base()
        # El tercer fichero de la base no declara `restart`: no hay recarga que desprender.
        lab["nodes"][0]["configure"]["files"][2]["desprende"] = True
        with self.assertRaisesRegex(identity.LabError, "sin 'restart'"):
            identity.validate(lab, entorno())

    def test_un_desprender_que_no_es_booleano_se_rechaza(self):
        lab = self.laboratorio_base()
        fichero = lab["nodes"][0]["configure"]["files"][0]
        fichero["restart"] = "netxms-server"
        fichero["desprende"] = "sí"
        with self.assertRaisesRegex(identity.LabError, "verdadero o falso"):
            identity.validate(lab, entorno())


class LasCarpetasDeUnNodoLinux(unittest.TestCase):
    """Una carpeta declarada fija su dueño y sus permisos, y se corrige cada pasada.

    Crearla con un comando de una sola vez dejaba el modo a merced de la umask del
    invitado: los invitados de un recurso Samba podían leer pero no escribir.
    """

    def laboratorio_base(self):
        return copy.deepcopy(laboratorio("a_bootstrap"))

    def test_una_carpeta_con_modo_y_dueno_se_acepta(self):
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["directories"] = [
            {"path": "/srv/shared", "owner": "nobody", "group": "nogroup", "mode": "0775"}]
        identity.validate(lab, entorno())  # no levanta: la carpeta está bien declarada

    def test_un_modo_que_no_es_octal_se_rechaza(self):
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["directories"] = [
            {"path": "/srv/shared", "mode": "u+rwx"}]
        with self.assertRaisesRegex(identity.LabError, "octal"):
            identity.validate(lab, entorno())

    def test_un_dueno_con_dos_puntos_se_rechaza(self):
        # `chown` lee los dos puntos como separador entre dueño y grupo: un nombre que
        # los lleve dentro cambiaría el sentido de la orden.
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["directories"] = [
            {"path": "/srv/shared", "owner": "nobody:nogroup"}]
        with self.assertRaisesRegex(identity.LabError, "dos puntos"):
            identity.validate(lab, entorno())

    def test_una_carpeta_sin_nada_que_converger_se_rechaza(self):
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["directories"] = [{"path": "/srv/shared"}]
        with self.assertRaisesRegex(identity.LabError, "nada que converger"):
            identity.validate(lab, entorno())

    def test_una_clave_de_mas_en_una_carpeta_se_rechaza(self):
        lab = self.laboratorio_base()
        lab["nodes"][0]["configure"]["directories"] = [
            {"path": "/srv/shared", "mode": "0775", "recursivo": True}]
        with self.assertRaisesRegex(identity.LabError, "mode\\?, owner\\?, group\\?"):
            identity.validate(lab, entorno())


class LaEscuchaDeLosRegistrosSegunElEntorno(unittest.TestCase):
    """Que la vista escuche los registros se declara en el entorno y se revisa donde está escrito.

    Un equipo no elige quién le escucha, igual que no elige con qué se le sondea: si cada
    laboratorio lo declarase, el mismo sitio recogería registros de unas máquinas y de otras no
    (ADR 0021).
    """

    def test_el_entorno_de_verdad_declara_la_escucha(self):
        env = entorno()
        identity.validate_observabilidad(env)  # no levanta
        self.assertIs(env["observabilidad"]["registro"]["recoger"], True)

    def test_sin_registro_no_pasa_nada(self):
        """El bloque es opcional: sin él, el motor no toca la escucha de la vista."""
        env = entorno()
        del env["observabilidad"]["registro"]
        identity.validate_observabilidad(env)  # no levanta

    def test_una_clave_de_mas_se_rechaza(self):
        env = entorno()
        env["observabilidad"]["registro"]["formato"] = "rfc5424"
        with self.assertRaisesRegex(identity.LabError, "no entiende"):
            identity.validate_observabilidad(env)

    def test_recoger_es_verdadero_o_falso(self):
        env = entorno()
        env["observabilidad"]["registro"]["recoger"] = "si"
        with self.assertRaisesRegex(identity.LabError, "verdadero o falso"):
            identity.validate_observabilidad(env)

    def test_el_puerto_es_un_puerto(self):
        env = entorno()
        env["observabilidad"]["registro"]["puerto"] = 99999
        with self.assertRaisesRegex(identity.LabError, "1-65535"):
            identity.validate_observabilidad(env)

    def test_un_puerto_booleano_se_rechaza(self):
        """`true` no es un puerto: en Python un booleano también es `int`, así que se rechaza antes."""
        env = entorno()
        env["observabilidad"]["registro"]["puerto"] = True
        with self.assertRaisesRegex(identity.LabError, "1-65535"):
            identity.validate_observabilidad(env)

    def test_un_laboratorio_no_puede_declararlo(self):
        lab = laboratorio("f_acme_cuatro_departamentos")
        lab["registro"] = {"recoger": True}
        with self.assertRaisesRegex(identity.LabError, "clave desconocida"):
            identity.validate(lab, entorno())


class LaIdentidadConLaQueSeMira(unittest.TestCase):
    """`observabilidad` es del entorno: se nombra una vez y se comprueba donde está escrito.

    El laboratorio dice si se mira al equipo y nada más. Con qué —SNMP v3, o la comunidad
    v2c en claro— no lo elige un laboratorio, porque entonces cada equipo del mismo
    laboratorio podría mirarse de una manera (ADR 0019).
    """

    def test_el_entorno_de_verdad_declara_v3(self):
        env = entorno()
        identity.validate_observabilidad(env)  # no levanta
        self.assertEqual(env["observabilidad"]["snmp"]["version"], 3)
        self.assertEqual(env["observabilidad"]["snmp"]["credencial_from"], "secrets.snmp_v3")

    def test_un_entorno_sin_bloque_no_dice_nada(self):
        identity.validate_observabilidad({})  # no levanta: el bloque es opcional

    def test_una_version_que_no_existe_se_rechaza(self):
        with self.assertRaisesRegex(identity.LabError, "version"):
            identity.validate_observabilidad(
                {"observabilidad": {"snmp": {"version": 1, "credencial_from": "secrets.snmp_v3"}}}
            )

    def test_con_v3_la_credencial_es_la_de_v3_y_ninguna_otra(self):
        identity.validate_observabilidad(
            {"observabilidad": {"snmp": {"version": 3, "credencial_from": "secrets.snmp_v3"}}}
        )
        with self.assertRaisesRegex(identity.LabError, "snmp_v3"):
            identity.validate_observabilidad(
                {"observabilidad": {"snmp": {"version": 3, "credencial_from": "secrets.la_mia"}}}
            )

    def test_con_v2c_la_credencial_es_la_comunidad(self):
        identity.validate_observabilidad(
            {"observabilidad": {"snmp": {"version": 2, "credencial_from": "secrets.snmp_comunidad"}}}
        )

    def test_una_clave_de_mas_se_rechaza(self):
        with self.assertRaisesRegex(identity.LabError, "credencial_from"):
            identity.validate_observabilidad(
                {"observabilidad": {"snmp": {"version": 3, "credencial_from": "secrets.snmp_v3",
                                             "comunidad": "la-de-antes"}}}
            )

    def test_la_topologia_de_capa_2_se_declara_en_el_entorno(self):
        """El contraste de la capa 2 con el plano lo enciende el entorno, y sólo el entorno.

        Demuestra que un laboratorio que lo intente se lleva el error donde está escrito, y
        que el bloque admite sólo la llave que entiende (`contrastar`, que es booleana).
        """
        identity.validate_observabilidad(
            {"observabilidad": {"topologia": {"contrastar": True}}})  # no levanta
        identity.validate_observabilidad({"observabilidad": {"topologia": {}}})  # no levanta
        with self.assertRaisesRegex(identity.LabError, "contrastar"):
            identity.validate_observabilidad(
                {"observabilidad": {"topologia": {"fuerza": True}}})
        with self.assertRaisesRegex(identity.LabError, "verdadero o falso"):
            identity.validate_observabilidad(
                {"observabilidad": {"topologia": {"contrastar": "si"}}})

    def test_el_entorno_de_verdad_contrasta_la_topologia(self):
        env = entorno()
        identity.validate_observabilidad(env)  # no levanta
        self.assertIs(env["observabilidad"]["topologia"]["contrastar"], True)

    def test_el_laboratorio_no_elige_la_identidad(self):
        # `snmp: {enabled, community_from}` fue el contrato viejo: el laboratorio nombraba
        # la comunidad. Ahora eso vive en el entorno, y un laboratorio que lo intente lo lee.
        lab = laboratorio("b_router_dos_puestos")
        nodo = next(n for n in lab["nodes"] if "snmp" in (n.get("configure") or {}))
        nodo["configure"]["snmp"]["community_from"] = "secrets.snmp_comunidad"
        with self.assertRaisesRegex(identity.LabError, "observabilidad.snmp"):
            identity.validate(lab, entorno())


if __name__ == "__main__":
    unittest.main(verbosity=2)


class LaSalidaALaRedPublica(unittest.TestCase):
    """Una red con `exit: true` no es una red del laboratorio: es su frontera.

    No lleva cable —tiene una sola punta—, no cuenta en su plan de direcciones (cae
    dentro del espacio de salida del entorno, que es justo lo que se le pide) y su
    puente lo pone el entorno: uno por laboratorio y red, con la primera dirección de
    su tramo como puerta del hipervisor.
    """

    @staticmethod
    def lab(letra="x", salida="172.30.10.0/24", forma="cloud"):
        return {
            "lab": f"{letra}_prueba",
            "address_spaces": ["10.44.0.0/16"],
            "networks": [
                {"name": "lan", "address": "10.44.1.0/24", "title": "LAN"},
                {"name": "salida", "address": salida, "title": "Salida",
                 "shape": forma, "exit": True},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "stage": 1, "after": [],
                 "resources": {"cores": 1, "memory": 256, "disk": 1},
                 "networks": ["lan", "salida"], "address": "10.44.1.1/24"},
                {"role": "wsp1", "type": "workstation", "stage": 2, "after": ["rte1"],
                 "resources": {"cores": 1, "memory": 256, "disk": 1},
                 "networks": ["lan"], "address": "dhcp"},
            ],
            "cables": ["rte1:1 -> wsp1:1"],
        }

    @staticmethod
    def con_dos_routers():
        lab = LaSalidaALaRedPublica.lab()
        lab["nodes"].append({"role": "rte2", "type": "router", "stage": 1, "after": [],
                             "resources": {"cores": 1, "memory": 256, "disk": 1},
                             "networks": ["salida"], "address": "172.30.10.3/24"})
        return lab

    def test_la_salida_no_es_un_cable_y_da_puente_y_puerta(self):
        los_cables = identity.cables(self.lab())
        self.assertEqual([c["name"] for c in los_cables["cables"]], ["x_rte1e1_wsp1e1"])
        self.assertEqual(los_cables["exits"],
                         [{"name": "x_salida", "red": "salida", "space": "172.30.10.0/24",
                           "address": "172.30.10.1", "netmask": "255.255.255.0"}])

    def test_el_puerto_de_la_salida_lleva_su_puente(self):
        self.assertEqual(identity.cables(self.lab())["per_port"]["rte1"][2], "x_salida")

    def test_dos_laboratorios_con_la_misma_red_no_comparten_su_salida(self):
        self.assertNotEqual(identity.cables(self.lab("x"))["exits"][0]["name"],
                            identity.cables(self.lab("y"))["exits"][0]["name"])

    def test_dos_equipos_de_la_misma_sede_comparten_una_sola_salida(self):
        los_cables = identity.cables(self.con_dos_routers())
        self.assertEqual([s["name"] for s in los_cables["exits"]], ["x_salida"])
        self.assertEqual(los_cables["per_port"]["rte2"][1], "x_salida")

    def test_un_cable_sobre_una_salida_se_rechaza(self):
        lab = self.con_dos_routers()
        lab["cables"].append("rte1:2 -> rte2:1")
        with self.assertRaises(identity.LabError) as ctx:
            identity._validate_links(identity.normalizar(lab))
        self.assertIn("una salida tiene una sola punta", str(ctx.exception))

    def test_una_salida_fuera_del_espacio_del_entorno_se_rechaza(self):
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        next(n for n in lab["networks"] if n.get("exit"))["address"] = "172.31.10.0/24"
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        self.assertIn("no cabe en el espacio de salida", str(ctx.exception))

    def test_una_salida_que_no_se_dibuja_como_nube_se_rechaza(self):
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        next(n for n in lab["networks"] if n.get("exit"))["shape"] = "region"
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        # La forma se valida antes de mirar si es salida: la única que hay es la nube.
        self.assertIn("las formas son cloud", str(ctx.exception))

    def test_un_entorno_sin_salida_no_admite_redes_de_salida(self):
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        env = entorno()
        env.pop("salida", None)
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, env)
        self.assertIn("no tiene salida", str(ctx.exception))

    def test_el_plan_crea_el_puente_de_cada_salida_con_su_direccion(self):
        plan = identity.plan(mundo(), laboratorio("f_acme_cuatro_departamentos"), entorno())
        salidas = [s for s in plan["steps"]
                   if s.get("op") == "bridge_ensure" and s["bridge"].endswith("_salida")]
        self.assertEqual([s["bridge"] for s in salidas], ["f_ny_salida", "f_tk_salida"])
        self.assertEqual([s["address"] for s in salidas], ["172.30.10.1", "172.30.20.1"])

    def test_la_salida_que_ya_esta_no_se_crea_ni_se_retira(self):
        # El comentario del fichero del nodo lleva su salto de línea al final.
        bridges = [{"iface": "f_ny_salida", "address": "172.30.10.1",
                    "netmask": "255.255.255.0",
                    "comments": ("netlabs lab=f_acme_cuatro_departamentos "
                                 "space=172.30.10.0/24 salida=ny_salida\n")}]
        plan = identity.plan(mundo(bridges=bridges),
                             laboratorio("f_acme_cuatro_departamentos"), entorno())
        self.assertEqual([s for s in plan["steps"] if s.get("bridge") == "f_ny_salida"], [])

    def test_la_mascara_que_devuelve_la_api_no_hace_cambiar_la_salida(self):
        """Medido: la API devuelve la máscara como longitud («24») y el plano la declara punteada.

        Compararlas tal cual —que es como estaba— pedía «cambiar el tramo» de una salida que ya
        estaba bien, en cada pasada y para siempre.
        """
        bridges = [{"iface": "f_ny_salida", "address": "172.30.10.1", "netmask": "24",
                    "comments": ("netlabs lab=f_acme_cuatro_departamentos "
                                 "space=172.30.10.0/24 salida=ny_salida\n")}]
        plan = identity.plan(mundo(bridges=bridges),
                             laboratorio("f_acme_cuatro_departamentos"), entorno())
        self.assertEqual([s for s in plan["steps"] if s.get("bridge") == "f_ny_salida"], [])

    def test_una_mascara_distinta_si_manda_cambiar_la_salida(self):
        bridges = [{"iface": "f_ny_salida", "address": "172.30.10.1", "netmask": "16",
                    "comments": ("netlabs lab=f_acme_cuatro_departamentos "
                                 "space=172.30.10.0/24 salida=ny_salida\n")}]
        plan = identity.plan(mundo(bridges=bridges),
                             laboratorio("f_acme_cuatro_departamentos"), entorno())
        paso = next(s for s in plan["steps"] if s.get("bridge") == "f_ny_salida")
        self.assertEqual(paso["op"], "bridge_set")

    def test_una_salida_a_la_que_le_falta_la_mascara_se_repara(self):
        """Una salida sin máscara está rota: el plan la repara en vez de darla por buena."""
        bridges = [{"iface": "f_ny_salida", "address": "172.30.10.1",
                    "comments": ("netlabs lab=f_acme_cuatro_departamentos "
                                 "space=172.30.10.0/24 salida=ny_salida\n")}]
        plan = identity.plan(mundo(bridges=bridges),
                             laboratorio("f_acme_cuatro_departamentos"), entorno())
        paso = next(s for s in plan["steps"] if s.get("bridge") == "f_ny_salida")
        self.assertEqual(paso["op"], "bridge_set")

    def test_la_mascara_se_compara_por_lo_que_significa(self):
        self.assertTrue(identity._misma_mascara("255.255.255.0", "24"))
        self.assertTrue(identity._misma_mascara("24", "255.255.255.0"))
        self.assertTrue(identity._misma_mascara("255.255.0.0", "16"))
        self.assertFalse(identity._misma_mascara("255.255.255.0", "16"))
        self.assertFalse(identity._misma_mascara("24", ""))
        self.assertFalse(identity._misma_mascara("24", None))
        self.assertFalse(identity._misma_mascara("24", "lo que sea"))

    def test_cambiar_el_tramo_de_la_salida_reapunta_su_puerta(self):
        bridges = [{"iface": "f_ny_salida", "address": "172.30.9.1",
                    "netmask": "255.255.255.0",
                    "comments": ("netlabs lab=f_acme_cuatro_departamentos "
                                 "space=172.30.9.0/24 salida=ny_salida\n")}]
        plan = identity.plan(mundo(bridges=bridges),
                             laboratorio("f_acme_cuatro_departamentos"), entorno())
        paso = next(s for s in plan["steps"] if s.get("op") == "bridge_set")
        self.assertEqual((paso["bridge"], paso["address"]), ("f_ny_salida", "172.30.10.1"))

    def test_un_puente_de_salida_ajeno_no_se_toca(self):
        bridges = [{"iface": "f_ny_salida",
                    "comments": "netlabs lab=otro space=172.30.10.0/24 salida=ny_salida\n"}]
        with self.assertRaises(identity.LabError) as ctx:
            identity.plan(mundo(bridges=bridges),
                          laboratorio("f_acme_cuatro_departamentos"), entorno())
        self.assertIn("no es suyo", str(ctx.exception))

    def test_la_traduccion_solo_puede_salir_por_una_salida(self):
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        next(n for n in lab["nodes"] if n["role"] == "rte1")["configure"]["nat"] = [{"out": "ny"}]
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        self.assertIn("no es una salida", str(ctx.exception))

    def test_una_traduccion_que_no_es_masquerade_se_rechaza(self):
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        next(n for n in lab["nodes"] if n["role"] == "rte1")["configure"]["nat"] = [
            {"out": "ny_salida", "action": "src-nat"}]
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        self.assertIn("no vale", str(ctx.exception))

    def test_dos_salidas_que_se_solapan_se_rechazan(self):
        """Dos salidas que se pisan se rechazan antes de crear sus puentes.

        Un /24 y un /25 dentro de él no son bloques idénticos —que ya se rechazan— pero
        se solapan: el motor crearía dos puentes con dirección dentro del mismo rango y
        las respuestas del trozo compartido podrían volver por el puente equivocado.
        """
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        tk = next(n for n in lab["networks"] if n["name"] == "tk_salida")
        tk["address"] = "172.30.10.128/25"  # dentro del /24 de ny_salida
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        self.assertIn("se solapa con la salida", str(ctx.exception))

    def test_la_traduccion_solo_sale_por_una_red_del_propio_nodo(self):
        """Traducir por la salida de OTRO nodo se rechaza al validar, no al aplicar.

        `tk_salida` existe y es una salida, pero es una pata de rte2, no de rte1: si se
        admitiera, la validación pasaría y `_nat_ops` reventaría a mitad del `apply`,
        con los recursos ya escritos, por una red que el router no tiene.
        """
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        next(n for n in lab["nodes"] if n["role"] == "rte1")["configure"]["nat"] = [
            {"out": "tk_salida"}]
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        self.assertIn("no una red de este nodo", str(ctx.exception))

    def test_el_resolutor_no_lo_elige_el_laboratorio(self):
        """El resolutor aguas arriba es del entorno: un laboratorio que lo fije se rechaza.

        Igual que la identidad SNMP (ADR 0019), un sitio no elige con qué resuelve: la
        dirección tiene que ser alcanzable por la salida de SU sede, y eso lo sabe el
        entorno, no el laboratorio (ADR 0024). El laboratorio sólo dice si resuelve.
        """
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        next(n for n in lab["nodes"] if n["role"] == "rte1")["configure"]["dns"] = {
            "servers": ["9.9.9.9"]}
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        self.assertIn("resolutor aguas arriba vive en el entorno", str(ctx.exception))

    def test_el_resolutor_del_laboratorio_es_solo_encendido_o_apagado(self):
        """`dns` de un laboratorio es `{enabled}` y nada más, ni siquiera sin valer.

        El área declara si la sede resuelve; con qué lo hace no es suyo. Un `enabled` que
        no sea un booleano —el «sí» de la prisa— se rechaza al validar, no al aplicar.
        """
        lab = copy.deepcopy(laboratorio("f_acme_cuatro_departamentos"))
        next(n for n in lab["nodes"] if n["role"] == "rte1")["configure"]["dns"] = {
            "enabled": "sí"}
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate(lab, entorno())
        self.assertIn("declara 'enabled' sí o no", str(ctx.exception))

    def test_el_entorno_rechaza_un_resolutor_que_no_es_una_direccion(self):
        """`dns.servers` del entorno se comprueba donde está escrito: no vale cualquier cosa.

        Un resolutor mal escrito no se descubre al aplicar, sino aquí: la dirección a la
        que los routers reenvían tiene que ser una dirección de verdad (ADR 0024).
        """
        env = copy.deepcopy(entorno())
        env["dns"] = {"servers": ["uno"]}
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate_dns(env)
        self.assertIn("resolutor inválido", str(ctx.exception))

    def test_el_entorno_exige_al_menos_un_resolutor_si_declara_dns(self):
        """Un bloque `dns` vacío no resuelve nada: la lista tiene que traer una dirección.

        Sin al menos una dirección, los routers que resuelvan no tendrían a quién
        preguntar y el fallo no se vería hasta que un puesto pidiera un nombre (ADR 0024).
        """
        env = copy.deepcopy(entorno())
        env["dns"] = {"servers": []}
        with self.assertRaises(identity.LabError) as ctx:
            identity.validate_dns(env)
        self.assertIn("al menos una dirección", str(ctx.exception))

    def test_una_salida_a_la_que_le_falta_la_direccion_se_reapunta(self):
        """Si alguien quita la dirección del puente de una salida, el plan la repone.

        `_world` conserva ahora `address` y `netmask` del puente; sin dirección, la
        salida no es una puerta y el router no tendría por dónde asomarse. El plan lo
        ve como una diferencia y reapunta el puente (`bridge_set`).
        """
        bridges = [{"iface": "f_ny_salida", "netmask": "255.255.255.0",
                    "comments": ("netlabs lab=f_acme_cuatro_departamentos "
                                 "space=172.30.10.0/24 salida=ny_salida\n")}]
        plan = identity.plan(mundo(bridges=bridges),
                             laboratorio("f_acme_cuatro_departamentos"), entorno())
        paso = next(s for s in plan["steps"] if s.get("op") == "bridge_set")
        self.assertEqual((paso["bridge"], paso["address"]), ("f_ny_salida", "172.30.10.1"))

    def test_una_salida_con_la_mascara_cambiada_se_reapunta(self):
        """Una salida con la máscara cambiada deja de ser su tramo: se reapunta.

        La comparación no mira sólo la dirección: con la máscara vieja la puerta y la
        red no coinciden, y el plan tiene que corregirlo.
        """
        bridges = [{"iface": "f_ny_salida", "address": "172.30.10.1",
                    "netmask": "255.255.255.128",
                    "comments": ("netlabs lab=f_acme_cuatro_departamentos "
                                 "space=172.30.10.0/24 salida=ny_salida\n")}]
        plan = identity.plan(mundo(bridges=bridges),
                             laboratorio("f_acme_cuatro_departamentos"), entorno())
        paso = next(s for s in plan["steps"] if s.get("op") == "bridge_set")
        self.assertEqual((paso["bridge"], paso["netmask"]), ("f_ny_salida", "255.255.255.0"))

    def test_una_salida_que_choca_con_un_cable_se_rechaza(self):
        """Un nombre de red con forma de par de puntas no puede robarle el puente a un cable.

        La red `rte1e1_wsp1e1` produce el puente `x_rte1e1_wsp1e1`, igual que el cable
        entre esos dos puertos: el plan pediría crear el mismo puente dos veces y la
        segunda petición fallaría a mitad del despliegue.
        """
        lab = self.lab()
        lab["networks"][1]["name"] = "rte1e1_wsp1e1"
        lab["nodes"][0]["networks"][1] = "rte1e1_wsp1e1"
        with self.assertRaises(identity.LabError) as ctx:
            identity.cables(lab)
        self.assertIn("ya es el nombre de un cable", str(ctx.exception))


class ElAgenteDeLaVista(unittest.TestCase):
    """P2 de la observabilidad (ADR 0019): un nodo final Linux se mira por dentro.

    El laboratorio enciende el área `agente` de su nodo —`agente: {enabled: true}`, como
    enciende `snmp`— y el motor lo pone: el paquete del agente, con el repositorio que
    declara el **sitio** y no el laboratorio, su configuración —la vista y nadie más
    puede leerlo— y su servicio. La salud del invitado deja de ser un «responde».
    """

    def _lab_con_agente(self, role="wsp1"):
        lab = copy.deepcopy(laboratorio())
        nodo = next(n for n in lab["nodes"] if n["role"] == role)
        # El agente se instala y se comprueba por SSH contra la dirección del nodo, así que
        # el nodo tiene que tener una: un `dhcp` sin reserva todavía no la tiene, y el motor
        # lo rechaza al validar. Aquí se le da una fija, fuera del rango de DHCP del router.
        nodo["address"] = "10.44.1.50/24"
        nodo["configure"] = {"agente": {"enabled": True}}
        return lab

    def _nodo(self, plan, role):
        return next(n for n in plan["nodes"] if n["role"] == role)

    def test_un_nodo_con_el_area_encendida_lleva_el_paquete_y_su_servicio(self):
        env = entorno()
        plan = identity.plan(mundo(), self._lab_con_agente(), env)
        config = self._nodo(plan, "wsp1")["configure"]
        agente = env["observabilidad"]["agente"]
        self.assertIn(agente["paquete"], config["packages"])
        self.assertIn(agente["repositorio"], config["repositories"])
        self.assertIs(config["services"]["netxms-agent"], True)
        fichero = next(f for f in config["files"] if f["path"] == identity.NXAGENTE_CONF)
        # La vista y nadie más, como MAESTRA: leer la configuración del agente —lo que hace
        # la consola web al abrir su ficha— sólo lo concede la lista maestra, y no hay un
        # escalón de sólo lectura que la incluya (medido; ADR 0035). Se lee el fichero como
        # lo leería el agente —INI, no una cadena suelta— para comprobar el PERMISO por su
        # valor y no por cómo esté redactado el comentario de al lado: cambiar el espacio de
        # gestión o colar una lista más débil tiene que doler aquí.
        core = configparser.ConfigParser(interpolation=None)
        core.read_string(fichero["content"])
        self.assertIn("CORE", core)
        claves = {k.lower() for k in core["CORE"]}
        self.assertIn("masterservers", claves)
        maestras = [d.strip() for d in core["CORE"]["MasterServers"].split(",")]
        self.assertIn(env["management"]["address_space"], maestras)
        # `Servers` y `ControlServers` son escalones por debajo de la maestra: no dan la
        # lectura de la configuración, así que el motor no declara dos listas para el mismo
        # espacio. Si apareciera una, sería una segunda verdad y esta prueba la caza.
        self.assertNotIn("servers", claves)
        self.assertNotIn("controlservers", claves)
        # Escribir la configuración no es haberla releído: el fichero reinicia el servicio.
        self.assertEqual(fichero["restart"], "netxms-agent")
        # Y el área declarada sigue viéndose en la ficha: no se sustituye por las cuatro
        # áreas que produce en su lugar.
        self.assertEqual(config["agente"], {"enabled": True})

    def test_con_lo_que_el_sitio_no_declara_el_agente_no_se_inventa(self):
        env = copy.deepcopy(entorno())
        del env["observabilidad"]["agente"]
        with self.assertRaisesRegex(identity.LabError, "no declara"):
            identity.plan(mundo(), self._lab_con_agente(), env)

    def test_el_agente_no_es_de_un_equipo_de_red(self):
        # RouteOS no lleva agente (ADR 0019): declararlo en un router lo pararía en el
        # vocabulario, que es antes de desplegar nada.
        lab = copy.deepcopy(laboratorio())
        lab["nodes"][0]["configure"]["agente"] = {"enabled": True}
        with self.assertRaisesRegex(identity.LabError, "no existe para su tipo"):
            identity.plan(mundo(), lab, entorno())

    def test_el_agente_solo_entiende_si_esta_encendido(self):
        # Con qué se instala no lo elige el laboratorio: eso haría que la vista mirase a
        # cada nodo de una manera. La forma del área es una sola.
        lab = copy.deepcopy(laboratorio())
        lab["nodes"][1]["configure"] = {"agente": {"paquete": "otro"}}
        with self.assertRaisesRegex(identity.LabError, "no entiende paquete"):
            identity.plan(mundo(), lab, entorno())

    def test_el_agente_no_se_declara_en_el_invitado_de_gestion(self):
        # El invitado de gestión ya es la vista y ya lleva su agente: declararlo ahí lo
        # escribiría dos veces, en el mismo sitio donde corre el servicio.
        lab = copy.deepcopy(laboratorio("a_bootstrap"))
        lab["nodes"][0]["configure"] = {"agente": {"enabled": True}}
        with self.assertRaisesRegex(identity.LabError, "ya es la vista"):
            identity.plan(mundo(), lab, entorno())

    def test_dos_pasadas_dan_la_misma_orden_y_la_segunda_no_pide_nada(self):
        """Lo que el agente añade al interior no se escribe dos veces.

        La segunda pasada ve el mundo como lo dejó la primera —los invitados y los
        puentes ya creados—: su orden para el nodo es la MISMA, y no pide ningún paso que
        el hipervisor tenga que escribir. Sin esto, cada `apply` reinstalaría el agente
        aunque ya estuviera puesto.
        """
        lab, env = self._lab_con_agente(), entorno()
        primero = identity.plan(mundo(), lab, env)
        pool = primero["pool"]
        invitados = [{"vmid": n["vmid"], "name": n["name"], "type": n["guest"], "pool": pool,
                      "status": "running"} for n in primero["nodes"]]
        puentes = [{"iface": s["bridge"], "comments": s["comment"]}
                   for s in primero["steps"] if s["op"] == "bridge_ensure"]
        segundo = identity.plan(mundo(invitados=invitados, bridges=puentes, pools=[pool]), lab, env)
        self.assertEqual(self._nodo(segundo, "wsp1")["configure"],
                         self._nodo(primero, "wsp1")["configure"])
        self.assertEqual([s for s in segundo["steps"]
                          if s["op"] not in ("rutas_converge", "netxms_registro", "netxms_mapa")], [])

    def test_un_area_apagada_declara_el_servicio_de_baja(self):
        """`enabled: false` no es lo mismo que no declarar el área: es darlo de baja.

        El área ausente significa «este nodo no se mira por dentro» y no pide nada; el área
        apagada significa «deja de mirarlo», y eso es una diferencia que hay que escribir o
        el servicio se queda activo y habilitado para siempre. Se declara el servicio de
        baja —con el mismo verbo que cualquier Linux— y nada más: apagar no necesita el
        paquete ni la configuración.
        """
        lab = copy.deepcopy(laboratorio())
        nodo = next(n for n in lab["nodes"] if n["role"] == "wsp1")
        nodo["address"] = "10.44.1.50/24"
        nodo["configure"] = {"agente": {"enabled": False}}
        config = self._nodo(identity.plan(mundo(), lab, entorno()), "wsp1")["configure"]
        self.assertEqual(config["agente"], {"enabled": False})
        self.assertEqual(config["services"], {identity.NXAGENTE_SERVICIO: False})
        for area in ("repositories", "packages", "files"):
            self.assertNotIn(area, config)

    def test_un_nodo_sin_direccion_no_puede_declarar_el_agente(self):
        """El interior del invitado se converge por SSH contra su dirección.

        Un `dhcp` sin reserva todavía no tiene ninguna, así que la puerta del interior se
        abriría contra un nulo **después** de haber creado el invitado. Se rechaza al
        validar, que es gratis y antes de tocar el hipervisor.
        """
        lab = copy.deepcopy(laboratorio())
        # `wsp1` del laboratorio de verdad pide DHCP y no declara reserva.
        next(n for n in lab["nodes"] if n["role"] == "wsp1")["configure"] = {"agente": {"enabled": True}}
        with self.assertRaisesRegex(identity.LabError, "sin reserva"):
            identity.plan(mundo(), lab, entorno())

    def test_el_agente_no_pisa_lo_que_el_laboratorio_declara(self):
        """Dos entradas para el mismo ajuste se deshacen la una a la otra en cada pasada.

        `linux_ops` compara cada una contra la MISMA lectura del invitado: un repositorio
        `netxms` con otra `suite`, o un fichero en la ruta de la configuración del agente,
        no pueden coincidir los dos. Se rechaza antes de desplegar, con el ajuste que choca
        delante, en vez de elegir una de las dos en silencio.
        """
        env = entorno()
        choques = {
            "repositorio": {"repositories": [
                {"name": "netxms", "url": "https://otro.example/debian", "suite": "trixie",
                 "components": "main"}]},
            "fichero": {"files": [
                {"path": identity.NXAGENTE_CONF, "content": "lo mío", "mode": "0644"}]},
            "paquete": {"packages": ["netxms-agent"]},
            "servicio": {"services": {"netxms-agent": False}},
        }
        for ajuste, extra in choques.items():
            with self.subTest(ajuste=ajuste):
                lab = self._lab_con_agente()
                self._nodo_de(lab, "wsp1")["configure"].update(extra)
                with self.assertRaisesRegex(identity.LabError, "el agente lo pone el área"):
                    identity.plan(mundo(), lab, env)

    def test_el_agente_apagado_no_choca_con_lo_que_el_laboratorio_declara(self):
        # Apagado no expande ni repositorio ni fichero: no hay nada que pisar, y el nodo
        # puede declarar lo suyo sin que el motor se lo rechace.
        lab = copy.deepcopy(laboratorio())
        nodo = next(n for n in lab["nodes"] if n["role"] == "wsp1")
        nodo["address"] = "10.44.1.50/24"
        nodo["configure"] = {"agente": {"enabled": False},
                             "repositories": [{"name": "netxms", "url": "https://mio.example/debian",
                                               "suite": "trixie", "components": "main"}]}
        config = self._nodo(identity.plan(mundo(), lab, entorno()), "wsp1")["configure"]
        self.assertEqual([r["url"] for r in config["repositories"]], ["https://mio.example/debian"])

    def _nodo_de(self, lab, role):
        return next(n for n in lab["nodes"] if n["role"] == role)


class LaClaveDelRepositorioVaConSuHuella(unittest.TestCase):
    """Una clave sin huella es una clave que elige quien la sirve.

    El repositorio del agente se sirve por un espejo del sitio, así que la clave no se
    acepta por venir de ahí: el laboratorio o el entorno declaran también su huella
    OpenPGP, y el motor la comprueba en el invitado. Se rechaza al validar —con el nombre
    delante— una clave sin huella, una huella sin clave y una huella que no es la de gpg.
    """

    def repo(self, **cambios):
        base = {"name": "netxms", "url": "https://espejo/7.x/debian", "suite": "trixie",
                "components": "main", "key": "https://espejo/netxms-keyring.gpg",
                "huella": "C72F55498B31A527181D91D9179C0A80CDFADDB1"}
        base.update(cambios)
        return base

    def test_una_clave_con_su_huella_se_admite(self):
        identity._validate_repo("'prueba'", self.repo())

    def test_una_clave_sin_huella_se_rechaza(self):
        item = self.repo()
        del item["huella"]
        with self.assertRaisesRegex(identity.LabError, "'key' sin 'huella'"):
            identity._validate_repo("'prueba'", item)

    def test_una_huella_sin_clave_se_rechaza(self):
        item = self.repo()
        del item["key"]
        with self.assertRaisesRegex(identity.LabError, "'huella' sin 'key'"):
            identity._validate_repo("'prueba'", item)

    def test_una_huella_que_no_es_la_de_gpg_se_rechaza(self):
        # gpg la imprime en mayúsculas y con 40 dígitos: comparar en el invitado una
        # huella corta o en minúsculas sería un `apply` que se para sin decir por qué.
        for mala in ("C72F5549", "c72f55498b31a527181d91d9179c0a80cddaddb1", ""):
            with self.subTest(huella=mala):
                with self.assertRaisesRegex(identity.LabError, "40 dígitos hexadecimales"):
                    identity._validate_repo("'prueba'", self.repo(huella=mala))

    def test_una_clave_desconocida_numerica_se_nombra_en_el_error(self):
        """El YAML admite claves numéricas: el error las dice en vez de reventar.

        `sorted` sobre una clave entera y otra de texto lanza TypeError, y entonces el
        laboratorio no llega a tener su LabError: el mensaje que debía explicar qué sobra
        se convierte en un rastro de pila.
        """
        item: dict = dict(self.repo())
        item[7] = "x"
        with self.assertRaisesRegex(identity.LabError, "sobran 7"):
            identity._validate_repo("'prueba'", item)
        item = dict(self.repo())
        item[7] = "x"
        item["otra"] = "y"
        with self.assertRaisesRegex(identity.LabError, "sobran 7, otra"):
            identity._validate_repo("'prueba'", item)

    def test_el_plan_del_sitio_lleva_la_huella_al_nodo(self):
        # Lo que se declara en `netlabs.yml` llega al invitado tal cual: si el plan
        # perdiera la huella, el guion no tendría con qué comparar la clave bajada.
        env = entorno()
        repo = env["observabilidad"]["agente"]["repositorio"]
        self.assertTrue(repo.get("huella"), "el repositorio del sitio va sin huella")
        lab = copy.deepcopy(laboratorio())
        nodo = next(n for n in lab["nodes"] if n["role"] == "wsp1")
        nodo["address"] = "10.44.1.50/24"
        nodo["configure"] = {"agente": {"enabled": True}}
        plan = identity.plan(mundo(), lab, env)
        config = next(n for n in plan["nodes"] if n["role"] == "wsp1")["configure"]
        self.assertEqual(config["repositories"][0]["huella"], repo["huella"])


class ElVocabularioDelFiltro(unittest.TestCase):
    """Lo que el filtro no sabe decir se dice al validar, no a mitad del apply."""

    REDES = {"lan": {"name": "lan"}, "wan": {"name": "wan"}}

    def valida(self, cuerpo, redes=None):
        identity._validate_area("fwe1", "firewall", cuerpo, redes or self.REDES,
                                nodo_nets={"lan"})

    def test_una_regla_bien_escrita_pasa(self):
        self.valida({"input": [
            {"action": "accept", "connection_state": ["established", "related"],
             "comment": "respuestas"},
            {"action": "drop", "log": True},
        ]})

    def test_una_accion_que_no_existe_se_nombra(self):
        with self.assertRaisesRegex(identity.LabError, "block"):
            self.valida({"input": [{"action": "block"}]})

    def test_un_puerto_sin_protocolo_no_es_un_puerto(self):
        with self.assertRaisesRegex(identity.LabError, "protocol"):
            self.valida({"forward": [{"action": "accept", "dst_port": 443}]})

    def test_una_cadena_que_el_motor_no_escribe_se_rechaza(self):
        with self.assertRaisesRegex(identity.LabError, "mangle"):
            self.valida({"mangle": [{"action": "drop"}]})

    def test_una_cadena_sin_reglas_se_rechaza(self):
        with self.assertRaisesRegex(identity.LabError, "vacía"):
            self.valida({"input": []})

    def test_una_red_que_no_es_de_este_nodo_se_rechaza(self):
        with self.assertRaisesRegex(identity.LabError, "wan"):
            self.valida({"forward": [{"action": "accept", "in_interface": "wan"}]})

    def test_un_estado_de_conexion_inventado_se_rechaza(self):
        with self.assertRaisesRegex(identity.LabError, "flushed"):
            self.valida({"input": [{"action": "drop", "connection_state": ["flushed"]}]})

    def test_un_campo_de_mas_no_pasa_de_largo(self):
        with self.assertRaisesRegex(identity.LabError, "address_list"):
            self.valida({"input": [{"action": "drop", "address_list": "mala"}]})

    def test_un_puerto_fuera_de_rango_se_dice(self):
        with self.assertRaisesRegex(identity.LabError, "65536"):
            self.valida({"forward": [{"action": "drop", "protocol": "tcp",
                                      "dst_port": 65536}]})

    def test_una_lista_de_puertos_vacia_se_rechaza(self):
        """Una lista vacía se escribiría como `dst-port=""` y abriría todos los puertos.

        Demuestra que un `accept` con `dst_port: []` no se convierte en una regla que
        acepta todo el protocolo: se rechaza al planificar, con la cadena y la regla.
        """
        with self.assertRaisesRegex(identity.LabError, "vacío"):
            self.valida({"forward": [{"action": "accept", "protocol": "tcp",
                                      "dst_port": []}]})

    def test_un_puerto_booleano_no_es_un_puerto(self):
        """`True` es `int` en Python, pero no es un puerto válido.

        Demuestra que `dst_port: true` se rechaza con el mensaje del puerto en vez de
        colarse por el rango por ser también un entero.
        """
        with self.assertRaisesRegex(identity.LabError, "puerto"):
            self.valida({"forward": [{"action": "accept", "protocol": "tcp",
                                      "dst_port": True}]})

    def test_una_lista_de_direcciones_se_rechaza(self):
        """`src-address` es una sola red IPv4; una lista sería una address-list.

        Demuestra que dos subredes en `src_address` no llegan a escribirse en un campo
        que RouterOS no acepta como lista: se rechaza al planificar.
        """
        with self.assertRaisesRegex(identity.LabError, "una sola red"):
            self.valida({"input": [{"action": "drop",
                                    "src_address": ["10.0.0.0/24", "10.1.0.0/24"]}]})

    def test_una_direccion_ipv6_se_rechaza(self):
        """El área escribe en la tabla IPv4: una IPv6 no tiene operación que la instale.

        Demuestra que la validación dice el límite (`/ipv6/firewall/filter` no lo escribe
        este motor) en vez de aceptar el plan y fallar a mitad del `apply`.
        """
        with self.assertRaisesRegex(identity.LabError, "IPv4"):
            self.valida({"input": [{"action": "drop", "src_address": "2001:db8::/32"}]})

    def test_una_sola_red_ipv4_pasa(self):
        self.valida({"input": [{"action": "drop", "src_address": "10.0.0.0/24",
                                "dst_address": "10.20.0.0/24"}]})

    def test_una_interfaz_que_no_es_texto_se_rechaza_con_su_campo(self):
        """Una lista en `in_interface` no revienta con `TypeError`: se dice la regla y el campo.

        Demuestra que el error previsto llega al usuario en vez de perderse en una
        excepción de Python al consultar el diccionario de redes con una lista.
        """
        with self.assertRaisesRegex(identity.LabError, "in_interface"):
            self.valida({"forward": [{"action": "accept", "in_interface": ["lan"]}]})


class ElNombreDeLaReglaEnLaDeclaracion(unittest.TestCase):
    """`name` viaja desde el YAML del laboratorio, no sólo desde una llamada al helper.

    Greptile señala que el nombre corto de la regla —lo que el aviso escribe delante de
    cada línea— se leía en `converge` pero no se admitía en la declaración: un laboratorio
    que pusiera `log: true` y `name:` se topaba con «no se admite» antes de llegar a la
    rama que lo escribe. Aquí se comprueba desde un fichero de laboratorio, que es la
    forma en que se usa (`docs/diseno.md` §2.3: el YAML declarado es el estado deseado).
    """

    def declara(self, nombre=None):
        lab = yaml.safe_load(
            (RAIZ / "labs" / "b_router_dos_puestos"
             / "b_router_dos_puestos.yml").read_text())
        regla = {"action": "drop", "log": True, "comment": "la sala no sale"}
        if nombre is not None:
            regla["name"] = nombre
        next(n for n in lab["nodes"] if n["role"] == "rte1")["configure"]["firewall"] = {
            "forward": [regla]}
        return identity.plan(mundo(), identity.normalizar(lab), entorno())

    def test_un_nombre_declarado_llega_al_plan(self):
        plan = self.declara("sala-no-oficina")
        regla = next(n for n in plan["nodes"] if n["role"] == "rte1")["configure"][
            "firewall"]["forward"][0]
        self.assertEqual(regla["name"], "sala-no-oficina")

    def test_un_nombre_que_el_aparato_normalizaria_se_dice(self):
        """Mayúsculas, tildes o la marca del motor cambiarían lo que se lee en el aviso.

        Demuestra que no se admite un nombre que al escribir se recortaría o se
        normalizaría: el aviso diría una cosa y el laboratorio otra.
        """
        for malo, patron in (("Sala-no-oficina", "minúsculas"),
                             ("sala no oficina", "minúsculas"),
                             ("-sala", "minúsculas"), ("sala-", "minúsculas"),
                             ("sálida", "minúsculas"), (4, "minúsculas"),
                             ("netlabs-sala", "marca")):
            with self.subTest(nombre=malo), self.assertRaisesRegex(
                    identity.LabError, patron):
                self.declara(malo)

    def test_un_nombre_que_no_cabe_en_el_log_prefix_se_dice(self):
        with self.assertRaisesRegex(identity.LabError, "31"):
            self.declara("sala-de-juntas-que-no-deberia-salir-nunca")


class ElVocabularioDeLaPublicacion(unittest.TestCase):
    REDES = {"lan": {"name": "lan"}, "wan": {"name": "wan"}}

    def valida(self, item):
        identity._validate_area("rte1", "nat", [item], self.REDES, salidas={"wan"},
                                nodo_nets={"lan", "wan"})

    def test_una_publicacion_bien_escrita_pasa(self):
        self.valida({"in": "wan", "protocol": "tcp", "dst_port": 443,
                     "to": "10.82.10.10", "to_port": 8443})

    def test_un_destino_que_no_es_direccion_se_dice(self):
        with self.assertRaisesRegex(identity.LabError, "web.acme"):
            self.valida({"in": "wan", "protocol": "tcp", "dst_port": 443,
                         "to": "web.acme"})

    def test_publicar_sin_protocolo_se_rechaza(self):
        with self.assertRaisesRegex(identity.LabError, "protocol"):
            self.valida({"in": "wan", "dst_port": 443, "to": "10.82.10.10"})

    def test_publicar_sin_puerto_de_entrada_se_rechaza(self):
        """Sin `dst_port` no hay nada que publicar: se dice antes de crear invitados.

        Demuestra el hallazgo de la revisión: la validación dejaba pasar una publicación
        sin puerto de entrada y `_nat_ops` reventaba con un `KeyError` a mitad del
        `apply`, con los invitados ya creados. Sólo `to_port` es opcional.
        """
        with self.assertRaisesRegex(identity.LabError, "dst_port"):
            self.valida({"in": "wan", "protocol": "tcp", "to": "10.82.10.10"})

    def test_un_puerto_booleano_se_rechaza(self):
        """`dst_port: true` no es un puerto: sin rechazarlo RouterOS recibiría "True"."""
        with self.assertRaisesRegex(identity.LabError, "dst_port"):
            self.valida({"in": "wan", "protocol": "tcp", "dst_port": True,
                         "to": "10.82.10.10"})

    def test_un_destino_numerico_se_rechaza(self):
        """`to: 1234` no es la dirección escrita: `ipaddress` la leería como 0.0.4.210."""
        with self.assertRaisesRegex(identity.LabError, "texto"):
            self.valida({"in": "wan", "protocol": "tcp", "dst_port": 443, "to": 1234})

    def test_una_pata_de_entrada_que_no_es_texto_se_rechaza(self):
        """`in: [wan]` se dice, en vez de reventar con un `TypeError` al consultar redes."""
        with self.assertRaisesRegex(identity.LabError, "in:"):
            self.valida({"in": ["wan"], "protocol": "tcp", "dst_port": 443,
                         "to": "10.82.10.10"})

    def test_una_clave_de_mas_no_pasa(self):
        with self.assertRaisesRegex(identity.LabError, "chain"):
            self.valida({"in": "wan", "protocol": "tcp", "dst_port": 443,
                         "to": "10.82.10.10", "chain": "dstnat"})


class ElCableSeEscribeComoSeLee(unittest.TestCase):
    """Un cable es una línea: `equipo:boca -> equipo:boca`, de izquierda a derecha.

    La línea se parte en dos puntas y nada más; que el equipo exista, que la boca exista
    en su aparato y que las dos puntas estén en la misma red lo sigue diciendo
    `_validate_links`. Lo que se prueba aquí es que el troceado no adivina: un cable mal
    escrito se explica con el formato que se espera.
    """

    def test_una_linea_da_las_dos_puntas(self):
        cables = identity._cables_de_texto(["swc1:ether1 -> wsp1:1"])
        self.assertEqual(cables, [{"a": {"node": "swc1", "port": "ether1"},
                                   "z": {"node": "wsp1", "port": 1}}])

    def test_la_boca_de_un_puesto_es_un_numero_y_la_del_aparato_su_nombre(self):
        cables = identity._cables_de_texto(["rte1:sfp-sfpplus1 -> swc1:sfp-sfpplus1",
                                            "swc1:ether3 -> wsp2:1"])
        self.assertEqual([c["a"]["port"] for c in cables], ["sfp-sfpplus1", "ether3"])
        self.assertEqual([c["z"]["port"] for c in cables], ["sfp-sfpplus1", 1])
        self.assertIsInstance(cables[1]["z"]["port"], int)

    def test_los_espacios_de_alrededor_no_cuentan(self):
        cables = identity._cables_de_texto(["  swc1:ether1    ->   wsp1:1  "])
        self.assertEqual(cables[0]["a"], {"node": "swc1", "port": "ether1"})
        self.assertEqual(cables[0]["z"], {"node": "wsp1", "port": 1})

    def test_un_cable_sin_flecha_se_explica(self):
        with self.assertRaisesRegex(identity.LabError, "no dice sus dos puntas con una flecha"):
            identity._cables_de_texto(["swc1:ether1 wsp1:1"])

    def test_un_cable_con_dos_flechas_se_explica(self):
        with self.assertRaisesRegex(identity.LabError, "no dice sus dos puntas con una flecha"):
            identity._cables_de_texto(["swc1:ether1 -> wsp1:1 -> svs1:1"])

    def test_una_punta_sin_boca_se_explica(self):
        with self.assertRaisesRegex(identity.LabError, "la punta derecha del cable 2"):
            identity._cables_de_texto(["swc1:ether1 -> wsp1:1", "swc1:ether2 -> wsp2"])

    def test_una_punta_con_dos_dos_puntos_se_explica(self):
        with self.assertRaisesRegex(identity.LabError, "se escribe `equipo:boca`"):
            identity._cables_de_texto(["swc1:ether1:2 -> wsp1:1"])

    def test_un_cable_que_yaml_parte_en_un_mapa_se_explica(self):
        # `swc1: ether1` —con espacio— es un mapa para YAML, no un texto: el error lo
        # dice con el formato en vez de dejar que parezca un cable raro.
        with self.assertRaisesRegex(identity.LabError, "sin espacio después de los dos puntos"):
            identity._cables_de_texto([{"swc1": "ether1 -> wsp1:1"}])

    def test_sin_cables_no_hay_laboratorio(self):
        with self.assertRaisesRegex(identity.LabError, "'cables' tiene que ser una lista"):
            identity._cables_de_texto([])

    def test_el_formato_viejo_se_nombra_en_el_error(self):
        lab = copy.deepcopy(laboratorio("b_router_dos_puestos"))
        lab["links"] = [{"a": {"node": "rte1", "port": 1}, "z": {"node": "wsp1", "port": 1}}]
        lab.pop("cables")
        with self.assertRaisesRegex(identity.LabError, "los cables van en 'cables'"):
            identity.validate(lab, entorno())


class ElOrdenLoDiceElCable(unittest.TestCase):
    """Lo que el cable sabe del orden de arranque, sin preguntarlo (ADR 0047)."""

    def _lab(self):
        # El router de borde sale a la red pública, el switch cuelga de él y el puesto,
        # del switch. Ningún nodo declara etapa: es el caso de una ficha nueva.
        return {
            "lab": "x_orden",
            "kind": "topology",
            "address_spaces": ["10.47.0.0/16"],
            "networks": [
                {"name": "salida_wan", "address": "172.30.47.0/24", "shape": "cloud", "exit": True},
                {"name": "lan", "address": "10.47.1.0/24"},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "networks": ["salida_wan", "lan"],
                 "resources": {"cores": 1, "memory": 256, "disk": 1}},
                # Un switch sin aparato declara una pata por puerto, y todas en su único
                # dominio: es conmutación, no dos redes.
                {"role": "swc1", "type": "switch", "networks": ["lan", "lan"],
                 "resources": {"cores": 1, "memory": 256, "disk": 1}},
                {"role": "wsp1", "type": "workstation", "networks": ["lan"], "address": "dhcp",
                 "resources": {"cores": 1, "memory": 256, "disk": 1}},
            ],
            "cables": [
                "rte1:2 -> swc1:1",
                "swc1:2 -> wsp1:1",
            ],
        }

    def test_un_nodo_final_arranca_despues_del_equipo_de_red_que_le_da_la_red(self):
        by = {n["role"]: n for n in identity.normalizar(self._lab())["nodes"]}
        self.assertEqual(by["wsp1"]["stage"], 2)
        self.assertEqual(by["wsp1"]["after"], ["swc1"])
        # Entre dos equipos de red el cable no dice quién manda: son vecinos, no deudores.
        self.assertEqual(by["rte1"]["stage"], 1)
        self.assertEqual(by["swc1"]["stage"], 1)
        self.assertNotIn("after", by["swc1"])
        self.assertNotIn("after", by["rte1"])

    def test_lo_declarado_manda_y_puede_retrasar_un_nodo(self):
        lab = self._lab()
        lab["nodes"][2]["stage"] = 4
        by = {n["role"]: n for n in identity.normalizar(lab)["nodes"]}
        self.assertEqual(by["wsp1"]["stage"], 4)

    def test_declarar_una_etapa_antes_que_quien_le_da_la_red_se_rechaza(self):
        lab = self._lab()
        lab["nodes"][2]["stage"] = 1
        with self.assertRaisesRegex(identity.LabError, "wsp1.*swc1.*no puede arrancar antes"):
            identity.validate(lab, entorno())

    def test_un_cable_con_una_punta_sin_equipo_se_explica_y_no_revienta(self):
        """Una punta sin `equipo:boca` se explica con el formato que se espera.

        Antes de decirlo, el troceado dejaba una punta vacía y lo que se leía era un
        fallo de la derivación en vez de qué escribir.
        """
        lab = self._lab()
        lab["cables"][0] = "rte1 -> swc1:ether1"
        with self.assertRaisesRegex(identity.LabError, "la punta izquierda del cable 1"):
            identity.validate(lab, entorno())

    def test_un_rol_que_no_es_texto_se_explica_y_no_revienta(self):
        """El nombre del equipo es su identidad: una lista se rechaza con su motivo.

        El rol es la clave con la que se consulta el orden derivado del cable; usarlo
        tal cual reventaba antes de que `_validate_node` dijera qué corregir.
        """
        lab = self._lab()
        lab["nodes"][2]["role"] = ["wsp1"]
        lab["nodes"][2]["stage"] = 2
        with self.assertRaisesRegex(identity.LabError, "tiene que ser texto"):
            identity.validate(lab, entorno())

    def test_un_cable_al_que_le_falta_una_punta_se_explica_y_no_revienta(self):
        """Un cable sin su segunda punta se dice con el formato, no con un `KeyError`.

        La forma del cable se comprueba antes de derivar el orden, que es lo que lee
        las dos puntas.
        """
        lab = self._lab()
        lab["cables"][0] = "rte1:1"
        with self.assertRaisesRegex(identity.LabError, "no dice sus dos puntas con una flecha"):
            identity.validate(lab, entorno())
