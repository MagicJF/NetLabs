# PROPÓSITO:   las pruebas del barrido acotado: el rango que recorre, el contraste con
#              sus cuatro cuentas y lo que no se inventa cuando una dirección no consta.
#              Sin red y sin hipervisor: todo se inventa, como la identidad.
# INVARIANTES: cada prueba dice por qué el caso importa, no sólo que pasa. Los bordes del
#              rango y el «no sale del plano» se prueban con casos que fallarían si el
#              acotamiento fuese una costumbre en vez de una decisión.
# VER:         deployment_engine/tools/barrido.py;
#              docs/decisiones/0048-el-barrido-acotado-del-plano-de-gestion.md

import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import barrido  # noqa: E402
import identity  # noqa: E402


def entorno(minimo=100, maximo=110, espacio="10.30.0.0/16"):
    return {
        "vmids": {"min": minimo, "max": maximo},
        "management": {"address_space": espacio},
    }


class Candidatos(unittest.TestCase):
    def test_el_rango_es_cerrado_y_los_bordes_entran(self):
        # El borde es justo lo que se olvida con un `range` mal cerrado: si el último
        # vmid del sitio no se sondea, su dirección es invisible y el barrido miente.
        direcciones = barrido.candidatos(entorno(100, 110))
        self.assertEqual(len(direcciones), 11)
        self.assertEqual(direcciones[0], str(identity.derive_management(100, "10.30.0.0/16")))
        self.assertEqual(direcciones[-1], str(identity.derive_management(110, "10.30.0.0/16")))
        self.assertNotIn(str(identity.derive_management(99, "10.30.0.0/16")), direcciones)
        self.assertNotIn(str(identity.derive_management(111, "10.30.0.0/16")), direcciones)

    def test_no_recorre_el_slash_16_entero(self):
        # Un /16 son 65 536 direcciones; el rango del sitio es lo que las acota. Si esta
        # prueba se rompe, el barrido pasó de acotado a abierto sin que nadie lo decidiera.
        direcciones = barrido.candidatos(entorno(100, 9999))
        self.assertEqual(len(direcciones), 9900)
        self.assertLess(len(direcciones), 65536)
        self.assertEqual(len(set(direcciones)), len(direcciones))

    def test_un_vmid_que_no_cabe_en_el_plano_no_se_sondea(self):
        # El rango puede declararse más alto que el /16; esos vmids no tienen dirección
        # derivada y el barrido los salta en vez de reventar con el primero.
        tope = identity.VMID_MAXIMO_MANAGEMENT
        direcciones = barrido.candidatos(entorno(tope, tope + 2))
        self.assertEqual(direcciones, [str(identity.derive_management(tope, "10.30.0.0/16"))])


class Declarados(unittest.TestCase):
    """Lo que la ficha declara no se adivina: sale del plan, y del plano sólo lo que cae en él."""

    def plan(self):
        return {"nodes": [
            # Un equipo de red: su pata de gestión está en el /16.
            {"role": "rtr1", "name": "rtr1", "mgmt_address": "10.30.0.7",
             "netxms_address": "10.30.0.7"},
            # El invitado de control: también está en el /16, pero no lo registra el motor.
            {"role": "vigia", "name": "vigia", "mgmt_address": "10.30.0.9",
             "control": True},
            # Un nodo final con dirección fija: vive en la red de su laboratorio, no en la OOB.
            {"role": "svs1", "name": "svs1", "mgmt_address": None,
             "netxms_address": "10.44.1.10"},
            # Un nodo final que pide DHCP sin reserva: no hay dirección que contrastar.
            {"role": "wsp1", "name": "wsp1", "mgmt_address": None, "netxms_address": None},
        ]}

    def test_solo_entra_lo_que_tiene_direccion_en_el_plano(self):
        declarados = barrido.declarados_de(self.plan(), entorno())
        self.assertEqual([d["address"] for d in declarados], ["10.30.0.7", "10.30.0.9"])
        self.assertTrue(declarados[1]["servicio"])
        self.assertNotIn("servicio", declarados[0])

    def test_un_dhcp_sin_reserva_no_se_inventa_una_direccion(self):
        # Es la trampa fácil: rellenar la ausencia con «la que le tocaría». Un DHCP no
        # tiene dirección declarada, y el contraste no puede inventarla para luego decir
        # que no responde.
        declarados = barrido.declarados_de(self.plan(), entorno())
        self.assertNotIn("wsp1", [d["role"] for d in declarados])

    def test_un_nodo_final_con_direccion_fija_no_es_del_plano_de_gestion(self):
        # Su dirección es de la red del laboratorio (10.44.1.10), fuera del /16: este
        # barrido no puede verla y no la declara, o contaría como «no responde» siempre.
        declarados = barrido.declarados_de(self.plan(), entorno())
        self.assertNotIn("svs1", [d["role"] for d in declarados])

    def test_una_direccion_repetida_en_el_plan_entra_una_vez(self):
        plan = {"nodes": [
            {"role": "a", "name": "a", "mgmt_address": "10.30.0.7"},
            {"role": "b", "name": "b", "mgmt_address": "10.30.0.7"},
        ]}
        self.assertEqual(len(barrido.declarados_de(plan, entorno())), 1)


class Contraste(unittest.TestCase):
    DECLARADOS = [
        {"role": "rtr1", "name": "rtr1", "address": "10.30.0.7"},
        {"role": "swc1", "name": "swc1", "address": "10.30.0.8"},
        {"role": "vigia", "name": "vigia", "address": "10.30.0.9", "servicio": True},
    ]

    def test_limpio_da_cero_en_las_cuatro_cuentas(self):
        encontrados = [
            {"address": "10.30.0.7", "name": "rtr1", "marked": True, "declared": True,
             "responde": True},
            {"address": "10.30.0.8", "name": "swc1", "marked": True, "declared": True,
             "responde": True},
            # El servicio del sitio contesta y no lleva marca de ningún laboratorio: es
            # lo que ADR 0020 midió, y no es un hallazgo.
            {"address": "10.30.0.9", "name": "vigia", "marked": False, "declared": True,
             "responde": True},
        ]
        informe = barrido.contrasta(self.DECLARADOS, encontrados)
        self.assertEqual(informe["hallazgos"], 0)
        for clave in ("sin_declarar", "nombres_repetidos", "sin_marca", "no_responde"):
            self.assertEqual(informe[clave], [], clave)

    def test_a_contesta_y_no_esta_declarado(self):
        encontrados = [
            {"address": "10.30.0.40", "name": "rtr9", "marked": True, "declared": False,
             "responde": True},
        ]
        informe = barrido.contrasta(self.DECLARADOS, encontrados)
        self.assertEqual(informe["sin_declarar"],
                         [{"address": "10.30.0.40", "name": "rtr9", "lab": None}])

    def test_a_lo_que_es_de_otro_laboratorio_se_nombra_con_su_marca(self):
        # El plano es compartido: lo que contesta y no está en esta ficha puede ser de otro
        # laboratorio del sitio, y decirlo cambia lo que hay que hacer con ello.
        encontrados = [
            {"address": "10.30.0.30", "name": "rte1", "marked": True,
             "lab": "x_otro", "declared": False, "responde": True},
        ]
        informe = barrido.contrasta([], encontrados)
        self.assertEqual(informe["sin_declarar"][0]["lab"], "x_otro")
        texto = barrido.formatea(informe, espacio="10.30.0.0/16", vmid_min=100,
                                 vmid_max=110, candidatas=11, sondeadas=11)
        self.assertIn("lleva la marca de lab=x_otro", texto)

    def test_b_dos_que_contestan_con_el_mismo_nombre(self):
        # La vista confunde dos equipos entre sí; el nombre no basta para decir cuál es.
        encontrados = [
            {"address": "10.30.0.20", "name": "rtr1", "marked": True, "declared": False,
             "responde": True},
            {"address": "10.30.0.7", "name": "rtr1", "marked": True, "declared": True,
             "responde": True},
        ]
        informe = barrido.contrasta(self.DECLARADOS, encontrados)
        self.assertEqual(informe["nombres_repetidos"],
                         [{"name": "rtr1", "addresses": ["10.30.0.7", "10.30.0.20"]}])

    def test_c_existe_sin_la_marca_del_motor(self):
        encontrados = [
            {"address": "10.30.0.50", "name": "caja", "marked": False, "declared": False,
             "responde": True},
        ]
        informe = barrido.contrasta([], encontrados)
        self.assertEqual(informe["sin_marca"], [{"address": "10.30.0.50", "name": "caja"}])

    def test_c_una_marca_desconocida_no_cuenta_como_falsa(self):
        # Sin la vista no se sabe si lleva marca; contarlo como «sin marca» convertiría
        # cada invitado en un hallazgo por no haberlo mirado.
        encontrados = [
            {"address": "10.30.0.50", "name": None, "marked": None, "declared": False,
             "responde": True},
        ]
        self.assertEqual(barrido.contrasta([], encontrados)["sin_marca"], [])

    def test_d_declarado_que_no_responde(self):
        encontrados = [
            {"address": "10.30.0.7", "name": "rtr1", "marked": True, "declared": True,
             "responde": True},
            # swc1 y vigia no contestan
        ]
        informe = barrido.contrasta(self.DECLARADOS, encontrados)
        self.assertEqual([d["role"] for d in informe["no_responde"]], ["swc1", "vigia"])

    def test_una_direccion_que_no_es_de_la_ficha_sin_contestar_no_es_hallazgo(self):
        # Lo que la vista conoce y no responde, si está declarado, ya sale en (d); si no
        # está declarado y calla tampoco es «contesta y no está declarado» —no contestó—.
        encontrados = [
            {"address": "10.30.0.60", "name": "muerto", "marked": True, "declared": False,
             "responde": False},
        ]
        informe = barrido.contrasta([], encontrados)
        self.assertEqual(informe["sin_declarar"], [])
        self.assertEqual(informe["hallazgos"], 0)


class Encontrados(unittest.TestCase):
    def test_une_lo_que_contesta_con_lo_que_la_vista_conoce(self):
        respuestas = ["10.30.0.7", "10.30.0.40"]
        vista = [
            {"address": "10.30.0.7", "name": "rtr1", "marked": True},
            {"address": "10.30.0.60", "name": "callado", "marked": False},
        ]
        declarados = [{"role": "rtr1", "name": "rtr1", "address": "10.30.0.7"}]
        encontrados = barrido.encontrados_de(respuestas, vista, declarados)
        por_direccion = {e["address"]: e for e in encontrados}
        self.assertTrue(por_direccion["10.30.0.7"]["responde"])
        self.assertTrue(por_direccion["10.30.0.7"]["declared"])
        self.assertEqual(por_direccion["10.30.0.7"]["name"], "rtr1")
        # Contesta y la vista no lo tiene: el nombre y la marca quedan sin saber.
        self.assertIsNone(por_direccion["10.30.0.40"]["name"])
        self.assertIsNone(por_direccion["10.30.0.40"]["marked"])
        self.assertFalse(por_direccion["10.30.0.40"]["declared"])
        # La vista lo conoce y no contesta: existe, pero no es «lo que contestó».
        self.assertFalse(por_direccion["10.30.0.60"]["responde"])


class Vista(unittest.TestCase):
    def test_solo_entra_lo_que_cae_en_el_plano_y_con_tres_campos(self):
        fichas = [
            {"id": 1, "name": "rtr1", "comments": "netlabs lab=x_uno role=rtr1",
             "ipAddress": {"address": "10.30.0.7"}, "sshPassword": "no-debe-salir"},
            {"id": 2, "name": "svs1", "comments": "",
             "ipAddress": {"address": "10.44.1.10"}},
            {"id": 3, "name": "caja", "comments": "de alguien",
             "ipAddress": {"address": "10.30.0.50"}},
        ]
        vista = barrido.vista_de(fichas, "10.30.0.0/16")
        self.assertEqual(vista, [
            {"address": "10.30.0.7", "name": "rtr1", "marked": True, "lab": "x_uno"},
            {"address": "10.30.0.50", "name": "caja", "marked": False, "lab": None},
        ])

    def test_el_censo_se_lee_con_o_sin_envoltorio(self):
        objetos = [{"id": 4}, {"id": 2}, {"id": 4}]
        self.assertEqual(barrido.ids_de(objetos), [2, 4])
        self.assertEqual(barrido.ids_de({"objects": objetos}), [2, 4])
        self.assertEqual(barrido.ids_de([]), [])


class Informe(unittest.TestCase):
    def test_dice_cuantas_se_sondearon_y_cuantas_quedaron_fuera(self):
        # Un barrido cortado que no lo dice se lee como un barrido limpio: el aviso y la
        # cuenta sin sondear tienen que estar en la prosa.
        informe = barrido.contrasta([], [])
        texto = barrido.formatea(informe, espacio="10.30.0.0/16", vmid_min=100,
                                 vmid_max=9999, candidatas=9900, sondeadas=4000,
                                 sin_sondear=5900, cortado=True)
        self.assertIn("9900", texto)
        self.assertIn("sondeadas 4000; sin sondear 5900", texto)
        self.assertIn("tope de tiempo se agotó", texto)
        self.assertIn("NO da cero", texto)

    def test_sin_hallazgos_lo_dice(self):
        informe = barrido.contrasta([], [])
        texto = barrido.formatea(informe, espacio="10.30.0.0/16", vmid_min=100,
                                 vmid_max=110, candidatas=11, sondeadas=11)
        self.assertIn("Las cuatro cuentas dan cero", texto)

    def test_sin_la_vista_lo_limpio_no_se_certifica(self):
        # (c) no se pudo mirar: decir «las cuatro dan cero» sería vender una garantía que
        # no existe. El texto tiene que decirlo.
        informe = barrido.contrasta([], [])
        texto = barrido.formatea(informe, espacio="10.30.0.0/16", vmid_min=100,
                                 vmid_max=110, candidatas=11, sondeadas=11,
                                 vista_error="el API no contestó")
        self.assertIn("quedó sin juzgar", texto)
        self.assertNotIn("Las cuatro cuentas dan cero", texto)

    def test_cada_cuenta_se_nombra_aparte(self):
        informe = barrido.contrasta(
            [{"role": "rtr1", "name": "rtr1", "address": "10.30.0.7"}],
            [{"address": "10.30.0.40", "name": "rtr9", "marked": False,
              "declared": False, "responde": True}],
        )
        texto = barrido.formatea(informe, espacio="10.30.0.0/16", vmid_min=100,
                                 vmid_max=110, candidatas=11, sondeadas=11)
        for titulo in ("a) contesta y no está declarado",
                       "b) contesta con un nombre repetido",
                       "c) existe sin la marca del motor",
                       "d) declarado que no responde"):
            self.assertIn(titulo, texto)


if __name__ == "__main__":
    unittest.main()
