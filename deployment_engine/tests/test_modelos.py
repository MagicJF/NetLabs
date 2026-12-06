# PROPÓSITO:   las pruebas del aparato que un equipo declara (`model`): que el catálogo
#              cubra el rango de aparatos de verdad —pequeños, medianos y grandes, routers
#              y switches— con SUS bocas en orden, que un cable a una boca que el aparato
#              no tiene sea un error, que un aparato que no cabe entero en un invitado lo
#              diga, y que el motor nombre cada tarjeta como su aparato la llama y emule el
#              aparato COMPLETO —las bocas sin cable caídas—.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio; corren con la
#              biblioteca estándar (unittest), sin instalar nada.
#              Cada rechazo probado comprueba el MOTIVO, no sólo que falle.
# VER:         deployment_engine/tools/modelos.py, identity.py, converge.py

import copy
import pathlib
import sys
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import converge  # noqa: E402
import identity  # noqa: E402
import modelos  # noqa: E402
import plano  # noqa: E402

DEMO = "f_acme_cuatro_departamentos"


def entorno():
    return yaml.safe_load((RAIZ / "netlabs.yml").read_text())


def laboratorio(nombre=DEMO):
    # Como en el motor: el laboratorio llega con lo derivable ya derivado (tipo, valores
    # de fábrica, dirección del equipo final).
    return identity.normalizar(yaml.safe_load((RAIZ / "labs" / nombre / f"{nombre}.yml").read_text()))


def crudo(nombre=DEMO):
    """El YAML tal y como está escrito, sin derivar nada: lo que lee el normalizador."""
    return yaml.safe_load((RAIZ / "labs" / nombre / f"{nombre}.yml").read_text())


def mundo(invitados=None, bridges=None, pools=None, used=None):
    return {
        "node": "Proxmox",
        "used_vmids": used if used is not None else [g["vmid"] for g in (invitados or [])],
        "invitados": invitados or [],
        "bridges": bridges or [],
        "pools": pools or [],
    }


def nodo(lab, rol):
    return next(n for n in lab["nodes"] if n["role"] == rol)


def construido(lab, rol):
    plan = identity.plan(mundo(), lab, entorno())
    return next(n for n in plan["nodes"] if n["role"] == rol), plan


def bocas(ficha):
    return [b["name"] for b in ficha["ports"]]


class ElCatalogoDeAparatos(unittest.TestCase):
    """El vocabulario cerrado: qué aparatos se pueden emular y con qué bocas."""

    def test_barre_el_rango_pequenos_medianos_y_grandes(self):
        # No hay un aparato único: el catálogo existe para ELEGIR el del tamaño que el
        # equipo necesita, así que tiene que haber de dónde elegir en todo el rango.
        switches = [f for f in identity.CATALOGO.values() if f["type"] == "switch"]
        routers = [f for f in identity.CATALOGO.values() if f["type"] == "router"]
        self.assertGreaterEqual(len(switches), 4)
        self.assertGreaterEqual(len(routers), 4)
        # Un switch de bolsillo (cuatro jaulas y una boca de cobre) y uno de armario grande.
        self.assertTrue([f for f in switches if len(f["ports"]) <= 6])
        self.assertTrue([f for f in switches if len(f["ports"]) >= 40])
        # Un router de puesto (sólo cobre) y uno de operador (fibra de sobra).
        self.assertTrue([f for f in routers if len(f["ports"]) <= 6])
        self.assertTrue([f for f in routers if len(f["ports"]) >= 12])

    def test_cada_ficha_tiene_bocas_ordenadas_sin_repetir(self):
        tipos = set(identity.TIPOS_DE_PUERTO)
        for nombre, ficha in identity.CATALOGO.items():
            with self.subTest(modelo=nombre):
                self.assertIn(ficha["type"], ("switch", "router"))
                self.assertTrue(ficha["ports"], f"{nombre} sin bocas")
                vistas = bocas(ficha)
                self.assertEqual(len(vistas), len(set(vistas)), f"{nombre} repite boca")
                for b in ficha["ports"]:
                    self.assertTrue(b["name"])
                    self.assertIn(b["type"], tipos,
                                  f"{nombre}: tipo de boca desconocido {b['type']!r}")

    def test_las_fichas_son_las_de_los_aparatos_de_verdad(self):
        # El reparto de bocas fijado a mano desde la ficha del fabricante: si alguien
        # «arregla» el catálogo de memoria, esto lo caza. Los nombres son los de RouterOS.
        esperado = {
            "hEX": (["ether1", "ether2", "ether3", "ether4", "ether5"], "router"),
            "hEX S": (["ether1", "ether2", "ether3", "ether4", "ether5", "sfp1"], "router"),
            "RB4011iGS+RM": (["ether1", "ether2", "ether3", "ether4", "ether5", "ether6",
                              "ether7", "ether8", "ether9", "ether10", "sfp-sfpplus1"],
                             "router"),
            "CRS305-1G-4S+IN": (["ether1", "sfp-sfpplus1", "sfp-sfpplus2",
                                 "sfp-sfpplus3", "sfp-sfpplus4"], "switch"),
            "CRS310-8G+2S+IN": (["ether1", "ether2", "ether3", "ether4", "ether5",
                                 "ether6", "ether7", "ether8", "sfp-sfpplus1",
                                 "sfp-sfpplus2"], "switch"),
            "CRS326-24G-2S+RM": ([f"ether{i}" for i in range(1, 25)]
                                 + ["sfp-sfpplus1", "sfp-sfpplus2"], "switch"),
            "CRS354-48G-4S+2Q+RM": ([f"ether{i}" for i in range(1, 49)]
                                    + ["sfp-sfpplus1", "sfp-sfpplus2", "sfp-sfpplus3",
                                       "sfp-sfpplus4"]
                                    + [f"qsfpplus{i}-{canal}" for i in (1, 2)
                                       for canal in range(1, 5)], "switch"),
        }
        for nombre, (puertos, tipo) in esperado.items():
            with self.subTest(modelo=nombre):
                ficha = identity.CATALOGO[nombre]
                self.assertEqual(bocas(ficha), puertos)
                self.assertEqual(ficha["type"], tipo)


class LoQueSePuedeDerivar(unittest.TestCase):
    """El laboratorio no repite lo que se sabe: tipo, valores de fábrica y dirección.

    Cada prueba comprueba que lo derivado es lo que el nodo habría escrito, y que lo
    declarado sigue mandando: un defecto que se come un valor del nodo es peor que
    escribir diez líneas de más.
    """

    def test_el_tipo_sale_de_las_dos_letras_del_nombre(self):
        lab = crudo()
        for nodo_ in lab["nodes"]:
            nodo_.pop("type", None)
        identity.validate(lab, entorno())
        normal = identity.normalizar(lab)
        tipos = {n["role"]: n.get("type") for n in normal["nodes"]}
        self.assertEqual(tipos["swa1"], "switch")
        self.assertEqual(tipos["rta1"], "router")
        self.assertEqual(tipos["wsp1"], "workstation")
        self.assertEqual(tipos["svs1"], "server")

    def test_un_nombre_que_no_dice_su_tipo_se_sigue_pidiendo(self):
        lab = crudo()
        nodo(lab, "swa1")["role"] = "cosa1"
        for enlace in lab["links"]:
            for punta in ("a", "b"):
                if punta in enlace and enlace[punta].get("node") == "swa1":
                    enlace[punta]["node"] = "cosa1"
        nodo_ = nodo(lab, "cosa1")
        nodo_.pop("type", None)
        with self.assertRaisesRegex(identity.LabError, "type"):
            identity.validate(lab, entorno())

    def test_por_defecto_rellena_lo_que_el_nodo_no_dice(self):
        lab = crudo()
        lab.pop("por_defecto", None)
        # `swa1` no dice su aparato; `swa2` dice otro: el defecto rellena uno y respeta el otro.
        nodo(lab, "swa2")["model"] = "CRS326-24G-2S+RM"
        lab["por_defecto"] = {"switch": {"model": "CRS310-8G+2S+IN"}}
        identity.validate(lab, entorno())
        normal = identity.normalizar(lab)
        self.assertEqual(nodo(normal, "swa1")["model"], "CRS310-8G+2S+IN")
        self.assertEqual(nodo(normal, "swa2")["model"], "CRS326-24G-2S+RM")

    def test_lo_que_dice_el_nodo_manda_sobre_el_defecto(self):
        lab = crudo()
        lab.pop("por_defecto", None)
        nodo(lab, "swa1")["configure"] = {
            "users": [{"name": "admin", "password_from": "secrets.routeros_clave"}],
            "snmp": {"enabled": True},
        }
        lab["por_defecto"] = {"switch": {"configure": {
            "users": [{"name": "admin", "password_from": "secrets.routeros_clave"}],
            "snmp": {"enabled": False}}}}
        normal = identity.normalizar(lab)
        # `swa1` declara su propio snmp: el defecto no lo pisa, y sí aporta los usuarios.
        self.assertIs(nodo(normal, "swa1")["configure"]["snmp"]["enabled"], True)
        self.assertIn("users", nodo(normal, "swa1")["configure"])
        # Y a `swa2`, que no dice nada, le llega el defecto entero.
        self.assertIs(nodo(normal, "swa2")["configure"]["snmp"]["enabled"], False)

    def test_un_equipo_final_pide_direccion_si_no_dice_nada(self):
        lab = crudo()
        nodo(lab, "wsp1").pop("address", None)
        identity.validate(lab, entorno())
        normal = identity.normalizar(lab)
        self.assertEqual(nodo(normal, "wsp1")["address"], "dhcp")
        # Y el que declara una fija la conserva: el defecto no se la come.
        fija = nodo(lab, "svs1").get("address")
        self.assertEqual(nodo(normal, "svs1")["address"], fija)

    def test_un_equipo_de_red_no_se_inventa_direccion(self):
        lab = crudo()
        normal = identity.normalizar(lab)
        self.assertNotIn("address", nodo(normal, "swa1"))

    def test_por_defecto_con_un_tipo_que_no_existe_se_dice(self):
        lab = crudo()
        lab["por_defecto"] = {"impresora": {"model": "CRS310-8G+2S+IN"}}
        with self.assertRaisesRegex(identity.LabError, "impresora.*no existe"):
            identity.validate(lab, entorno())

    def test_por_defecto_no_repite_el_nombre_ni_el_tipo(self):
        lab = crudo()
        lab["por_defecto"] = {"switch": {"type": "switch"}}
        with self.assertRaisesRegex(identity.LabError, "no puede declarar 'type'"):
            identity.validate(lab, entorno())

    def test_por_defecto_no_entiende_una_clave_de_nodo(self):
        lab = crudo()
        lab["por_defecto"] = {"switch": {"color": "azul"}}
        with self.assertRaisesRegex(identity.LabError, "color"):
            identity.validate(lab, entorno())

class ElAparatoSeValida(unittest.TestCase):
    """Un aparato inventado, mal emparentado o que no cabe: errores con motivo."""

    def test_un_modelo_que_no_esta_en_el_catalogo_es_un_error(self):
        lab = copy.deepcopy(laboratorio())
        nodo(lab, "swc3")["model"] = "CRS9999-48G"
        with self.assertRaisesRegex(identity.LabError, "no está en el catálogo"):
            identity.validate(lab, entorno())

    def test_un_switch_no_puede_declarar_el_aparato_de_un_router(self):
        lab = copy.deepcopy(laboratorio())
        nodo(lab, "swc1")["model"] = "hEX"
        with self.assertRaisesRegex(identity.LabError, "es un 'router'"):
            identity.validate(lab, entorno())

    def test_un_cable_a_una_boca_que_el_aparato_no_tiene_es_un_error(self):
        lab = copy.deepcopy(laboratorio())
        lab["links"][0]["a"]["port"] = "ether99"
        with self.assertRaisesRegex(identity.LabError, "no\\s+existe en su aparato"):
            identity.validate(lab, entorno())

    def test_un_cable_a_una_boca_del_aparato_sin_declarar_es_un_error(self):
        # `ether5` existe en el hEX de rta1, pero el equipo sólo declara cables en ether1 y
        # ether2: cablear por una boca que el equipo no declaró sería un cable que el motor
        # no sabe de dónde sale.
        lab = copy.deepcopy(laboratorio())
        lab["links"][0]["a"]["port"] = "ether20"       # swc3 (CRS310) no tiene ether20
        with self.assertRaisesRegex(identity.LabError, "no\\s+existe en su aparato"):
            identity.validate(lab, entorno())
        lab = copy.deepcopy(laboratorio())
        lab["links"][0]["a"]["port"] = "ether5"        # swc3 sí la tiene, sin declarar
        with self.assertRaisesRegex(identity.LabError, "sólo las bocas declaradas llevan cable"):
            identity.validate(lab, entorno())

    def test_un_modelo_de_26_bocas_cabe_entero(self):
        # El switch arquetípico —24 bocas de cobre y 2 de fibra (26)— cabe ENTERO: es lo
        # que cubre el tope. Se emula con sus 26 bocas, y las libres quedan caídas.
        lab = copy.deepcopy(laboratorio())
        swa1 = nodo(lab, "swa1")
        swa1["model"] = "CRS326-24G-2S+RM"
        identity.validate(lab, entorno())    # 26 <= EMULACION_MAX_BOCAS: pasa
        self.assertEqual(len(identity.tarjetas_de(swa1)), 26)
        nombres = [t["name"] for t in identity.tarjetas_de(swa1)]
        self.assertEqual(nombres[:3], ["ether1", "ether2", "ether3"])
        self.assertIn("ether24", nombres)
        self.assertIn("sfp-sfpplus2", nombres)

    def test_un_aparato_que_no_cabe_entero_lo_dice_y_admite_solo_las_cableadas(self):
        # Un armario de 48 bocas de cobre, 4 jaulas SFP+ y 2 QSFP+ (que RouterOS desdobla
        # en 8 canales: 60 bocas) no cabe entero en un invitado: no se cuela en silencio,
        # y el equipo puede declarar `bocas: cableadas`.
        lab = copy.deepcopy(laboratorio())
        swa1 = nodo(lab, "swa1")
        swa1["model"] = "CRS354-48G-4S+2Q+RM"
        with self.assertRaisesRegex(identity.LabError, "no cabe entero"):
            identity.validate(lab, entorno())
        self.assertEqual(len(identity.tarjetas_de(swa1)), 60)
        swa1["bocas"] = "cableadas"
        identity.validate(lab, entorno())    # ya pasa
        emuladas = [t["name"] for t in identity.tarjetas_de(swa1)]
        # Las patas cableadas, más la última boca de cobre: ésa lleva el cable de gestión
        # aunque el laboratorio no la cablee.
        self.assertEqual(emuladas, ["ether1", "ether2", "ether3", "ether48", "sfp-sfpplus1"])

    def test_cablear_la_boca_de_gestion_se_dice_en_voz_alta(self):
        """La última boca de cobre es la de gestión: no es una boca del laboratorio.

        Demuestra que el motor no deja que un cable del laboratorio y el cable de gestión
        se peleen por el mismo puerto: en el `CRS310` de `swa1` la de gestión es `ether8`,
        y un laboratorio que cablea ahí oye el motivo en vez de un aparato a medias.
        """
        lab = copy.deepcopy(laboratorio())
        swa1 = nodo(lab, "swa1")
        enlace = next(l for l in lab["links"]
                      if l["a"]["node"] == "swa1" and l["a"]["port"] == "ether1")
        enlace["a"]["port"] = "ether8"
        swa1["networks"]["ether8"] = swa1["networks"].pop("ether1")
        with self.assertRaisesRegex(identity.LabError, "es la de gestión"):
            identity.validate(lab, entorno())

    def test_bocas_solo_admite_completas_o_cableadas(self):
        lab = copy.deepcopy(laboratorio())
        nodo(lab, "swa1")["bocas"] = "un poco de cada"
        with self.assertRaisesRegex(identity.LabError, "tiene que ser uno de"):
            identity.validate(lab, entorno())


class ElAparatoSeEmulaEntero(unittest.TestCase):
    """El equipo emulado tiene las bocas del aparato, con su nombre, y las libres caídas."""

    def test_el_aparato_entero_se_emula_con_sus_bocas_libres_caidas(self):
        lab = laboratorio()
        swa1 = nodo(lab, "swa1")                      # CRS310-8G+2S+IN: 10 bocas, 4 cableadas
        self.assertEqual(len(identity.bocas_de(swa1)), 10)
        self.assertEqual([b for b, _ in identity.patas_declaradas(swa1)],
                         ["ether1", "ether2", "ether3", "sfp-sfpplus1"])
        self.assertEqual(identity.bocas_libres(swa1),
                         ["ether4", "ether5", "ether6", "ether7", "sfp-sfpplus2"])
        built, plan = construido(lab, "swa1")
        # El aparato entero, sin tarjeta de más: la de gestión es su última boca de cobre.
        self.assertEqual(len(built["interfaces"]), 10)
        self.assertEqual(converge.management_interface(built), "ether8")
        caidas = [i["name"] for i in built["interfaces"] if i["dummy"]]
        self.assertEqual(caidas, ["ether4", "ether5", "ether6", "ether7", "sfp-sfpplus2"])
        # Y se dice en el informe: una boca libre no puede ser invisible.
        notas = [e for e in plan["effects"]
                 if e.startswith("el aparato de 'swa1'")]
        self.assertEqual(len(notas), 1, plan["effects"])
        self.assertIn("10 bocas, 4 cableadas, 5 libres que se emulan caídas", notas[0])

    def test_el_informe_dice_las_bocas_libres_en_su_numero(self):
        # Una boca libre y dos no se dicen igual: «1 libre que se emula caída» y «2 libres
        # que se emulan caídas». El informe lo lee una persona, y la concordancia es parte
        # de que se entienda de un vistazo.
        _, plan = construido(laboratorio(), "swc3")   # 10 bocas, 3 cableadas, 6 libres
        notas = [e for e in plan["effects"] if e.startswith("el aparato de 'swc3'")]
        self.assertEqual(len(notas), 1, plan["effects"])
        self.assertIn("10 bocas, 3 cableadas, 6 libres que se emulan caídas", notas[0])

    def test_las_bocas_libres_de_un_aparato_cuelgan_de_su_propio_puente_aislado(self):
        # Dos aparatos no pueden quedar unidos por sus bocas libres: eso sería un cable
        # que nadie declaró. Cada equipo cuelga sus bocas sin cable de SU puente ciego.
        cables = identity.cables(laboratorio())
        self.assertIn("swa1", cables["ciegos"])
        self.assertIn("swa2", cables["ciegos"])
        self.assertNotEqual(cables["ciegos"]["swa1"], cables["ciegos"]["swa2"])
        built, _ = construido(laboratorio(), "swa1")
        for iface in built["interfaces"]:
            if iface["dummy"]:
                self.assertEqual(iface["bridge"], cables["ciegos"]["swa1"])

    def test_cada_tarjeta_sabe_su_nombre_de_fabrica_y_su_nombre_de_aparato(self):
        lab = laboratorio()
        built, _ = construido(lab, "swa1")
        rte1_built, _ = construido(lab, "rte1")
        por_boca = {i["name"]: i for i in built["interfaces"]}
        # La tarjeta 9 nace `ether9` en RouterOS y su aparato la llama `sfp-sfpplus1`
        # (las ocho bocas de cobre van antes que las dos jaulas del CRS310).
        self.assertEqual(por_boca["sfp-sfpplus1"]["default_name"], "ether9")
        self.assertEqual(identity.nombre_de_routeros(nodo(laboratorio(), "swa1"),
                                                    "sfp-sfpplus1"), "sfp-sfpplus1")
        self.assertEqual(converge.interface_of(rte1_built, "transito"), "sfp1")
        self.assertEqual([i["name"] for i in built["interfaces"]],
                         ["ether1", "ether2", "ether3", "ether4", "ether5", "ether6",
                          "ether7", "ether8", "sfp-sfpplus1", "sfp-sfpplus2"])
        self.assertEqual(converge.management_interface(built), "ether8")

    def test_el_motor_renombra_la_tarjeta_al_nombre_de_su_boca(self):
        # RouterOS auto-nombra `ether1..etherN`; el motor mapea cada tarjeta a su boca por
        # el `default-name` —que sobrevive al renombrado— y le pone el nombre del aparato.
        built, _ = construido(laboratorio(), "swa1")
        de_fabrica = [{".id": f"*{boca['index'] + 1}", "default-name": boca["default_name"],
                       "name": boca["default_name"]}
                      for boca in built["interfaces"]]
        ops = converge._renombrado_de_bocas(built, de_fabrica)
        cambios = {op["path"]: op["body"]["name"] for op in ops}
        self.assertEqual(cambios.get("/rest/interface/*9"), "sfp-sfpplus1")
        self.assertEqual(cambios.get("/rest/interface/*10"), "sfp-sfpplus2")
        efectos = " ".join(op["effect"] for op in ops)
        self.assertIn("ether9 pasa a llamarse sfp-sfpplus1", efectos)
        # Es idempotente: ya renombradas, la segunda pasada no escribe nada.
        ya = [{".id": f"*{boca['index'] + 1}", "default-name": boca["default_name"],
               "name": boca["name"]} for boca in built["interfaces"]]
        self.assertEqual(converge._renombrado_de_bocas(built, ya), [])

    def test_un_equipo_sin_aparato_no_se_renombra_nunca(self):
        # Un laboratorio sin `model` se comporta exactamente como hoy: sus tarjetas son
        # `ether{N}` y no hay nada que renombrar.
        built, plan = construido(laboratorio("b_router_dos_puestos"), "rte1")
        self.assertFalse(any(i["dummy"] for i in built["interfaces"]))
        self.assertEqual([i["name"] for i in built["interfaces"]][:-1],
                         [i["default_name"] for i in built["interfaces"]][:-1])
        self.assertEqual(converge._renombrado_de_bocas(built, []), [])
        self.assertFalse([e for e in plan["effects"] if "aparato de" in e])


class ElPlanoYElMapaDibujanLaBoca(unittest.TestCase):
    """El rótulo de la boca es su designador del panel, el mismo que lleva el puente."""

    def test_el_plano_rotula_la_boca_con_el_designador_del_panel(self):
        svg = plano.plano(laboratorio(), "topologia")
        # La jaula del switch de acceso sale rotulada `s1` —la letra de la familia en
        # RouterOS y el número de la boca—, que es lo mismo que dice su puente
        # `f_...s1_...s1` y lo que cabe junto a sus hermanas. El nombre largo
        # (`sfp-sfpplus1`) se queda donde hay que decirle algo al aparato.
        self.assertIn(">s1</text>", svg)
        self.assertNotIn(">sfp+1</text>", svg)
        self.assertIn('data-pa=', svg)
        self.assertNotIn(">p4</text>", svg)   # ya no se rotula por posición

    def test_el_plano_no_monta_ningun_rotulo_de_boca(self):
        # Con nombres de boca de verdad los rótulos son más anchos: el plano los coloca
        # apartándose de lo ya escrito. Se comprueba la caja de cada rótulo contra los
        # nombres de equipo y las direcciones —el mismo fallo que se vio en `f_acme`: un
        # `ether1` de boca escribiéndose encima del `10.50.0.11/28` de al lado—.
        import re
        svg = plano.plano(laboratorio(), "topologia")
        grupo = re.search(r'<g transform="translate\(([\d.-]+),([\d.-]+)\)">', svg)
        dx, dy = (float(grupo.group(1)), float(grupo.group(2))) if grupo else (0, 0)
        cabe = grupo.start() if grupo else len(svg)
        cajas = []
        for m in re.finditer(r'<text x="([\d.-]+)" y="([\d.-]+)"([^>]*)>([^<]*)</text>', svg):
            x, y, attrs, texto = (float(m.group(1)), float(m.group(2)),
                                  m.group(3), m.group(4))
            if m.start() > cabe:
                x, y = x + dx, y + dy
            if not texto.strip():
                continue
            tam = float(re.search(r'font-size="([\d.]+)"', attrs).group(1)) \
                if "font-size" in attrs else 11.0
            ancho = len(texto) * tam * 0.52
            if 'text-anchor="middle"' in attrs:
                x0 = x - ancho / 2
            elif 'text-anchor="end"' in attrs:
                x0 = x - ancho
            else:
                x0 = x
            cajas.append((x0, y - tam * 0.8, x0 + ancho, y + tam * 0.25, texto))
        choques = []
        for n, uno in enumerate(cajas):
            for otro in cajas[n + 1:]:
                if uno[0] < otro[2] and otro[0] < uno[2] and uno[1] < otro[3] and otro[1] < uno[3]:
                    choques.append((uno[4], otro[4]))
        self.assertEqual(choques, [], f"rótulos montados: {choques}")
        self.assertGreater(len(cajas), 60)   # y no por dibujar de menos


def laboratorio_cableadas(boca):
    """Un laboratorio mínimo para las bocas cableadas: un router de aparato y su puesto.

    El aparato es un `hEX S` (cinco bocas de cobre y una jaula SFP) y sólo una de sus
    bocas lleva cable: es el caso en que la tarjeta de laboratorio y la de gestión nacen
    con nombres que se pisan. Se declara en un YAML de verdad para que `plan` lo valide.
    """
    return {
        "lab": "z_bocas",
        "kind": "topology",
        "address_spaces": ["10.99.0.0/24"],
        "networks": [{"name": "lan1", "address": "10.99.0.0/24"}],
        "nodes": [
            {"role": "rta1", "type": "router", "stage": 1, "model": "hEX S",
             "bocas": "cableadas", "networks": {boca: "lan1"}, "configure": {}},
            {"role": "wsp1", "type": "workstation", "stage": 2, "networks": ["lan1"],
             "address": "10.99.0.50/24", "configure": {}},
        ],
        "links": [{"a": {"node": "rta1", "port": boca}, "z": {"node": "wsp1", "port": 1}}],
    }


class LasBocasCableadasNoSePisan(unittest.TestCase):
    """`bocas: cableadas` renombra sin chocar con la gestión ni consigo mismo."""

    def test_la_gestion_libera_su_nombre_antes_de_que_una_boca_lo_tome(self):
        """La renombrada de gestión va primero, para que la boca herede un nombre libre.

        Demuestra que un `hEX S` con sólo `ether2` cableada termina de configurarse: su
        única tarjeta nace `ether1` y quiere llamarse `ether2`, y `ether2` es el nombre de
        fábrica de la pata de gestión. Si se renombrara la boca primero, chocaría con una
        tarjeta que aún se llama así y el equipo se quedaría a medias.
        """
        built, _ = construido(laboratorio_cableadas("ether2"), "rta1")
        self.assertEqual([(i["name"], i["default_name"], i["management"])
                          for i in built["interfaces"]],
                         [("ether2", "ether1", False), ("ether5", "ether2", True)])
        actuales = [{".id": f"*{n + 1}", "default-name": i["default_name"],
                     "name": i["default_name"]}
                    for n, i in enumerate(built["interfaces"])]
        ops = converge.ros_ops(built, {"identity": {"name": built["name"]},
                                       "interfaces": actuales}, "clave")
        renombres = [o for o in ops if o["method"] == "PATCH" and "name" in o["body"]]
        self.assertEqual([o["body"]["name"] for o in renombres], ["ether5", "ether2"])
        # Aplicadas en ese orden, ninguna pisa un nombre que ya esté puesto.
        nombres = {a[".id"]: a["name"] for a in actuales}
        for op in renombres:
            self.assertNotIn(op["body"]["name"], nombres.values(),
                             f"{op['body']['name']} ya estaba ocupado")
            nombres[op["path"].rsplit("/", 1)[1]] = op["body"]["name"]

    def test_una_cadena_de_renombradas_se_recorre_desde_el_final(self):
        """Dos bocas cableadas se renombran sin pisarse: la de más atrás, primero.

        Demuestra que la cadena `ether1->ether2, ether2->ether3` se recorre al revés: la
        tarjeta que aún ocupa `ether2` se va a `ether3` antes de que la primera tome
        `ether2`. Al revés, RouterOS rechaza la renombrada por nombre repetido.
        """
        nodo = {"role": "rta1", "name": "rta1", "type": "router",
                "interfaces": [
                    {"index": 0, "name": "ether2", "default_name": "ether1"},
                    {"index": 1, "name": "ether3", "default_name": "ether2"},
                    {"index": 2, "name": "ether4", "default_name": "ether3",
                     "management": True},
                ]}
        actuales = [{".id": f"*{n + 1}", "default-name": i["default_name"],
                     "name": i["default_name"]}
                    for n, i in enumerate(nodo["interfaces"])]
        ops = (converge._marcas_de_boca_ops(nodo, actuales)
               + converge._renombrado_de_bocas(nodo, actuales))
        con_nombre = [o for o in ops if "name" in o["body"]]
        self.assertEqual([o["body"]["name"] for o in con_nombre], ["ether4", "ether3", "ether2"])
        nombres = {a[".id"]: a["name"] for a in actuales}
        for op in con_nombre:
            self.assertNotIn(op["body"]["name"], nombres.values())
            nombres[op["path"].rsplit("/", 1)[1]] = op["body"]["name"]


class LaBocaSeNombraComoElPanel(unittest.TestCase):
    """El puente y la ficha nombran la boca como la numera el aparato, no por su orden.

    El cobre va numerado 1..N en el plástico; las jaulas no llevan número impreso y se
    nombran como RouterOS. Antes la punta era el ordinal entre las bocas CABLEADAS, así
    que un `sfp-sfpplus1` cableado salía como `p2` o `p8` —un puerto que en el aparato es
    otro, y que además está caído—.
    """

    def test_el_cobre_lleva_su_numero_y_la_jaula_su_jaula(self):
        self.assertEqual(modelos.designador_de_boca("ether3"), "e3")
        self.assertEqual(modelos.rotulo_de_boca("ether3"), "3")
        self.assertEqual(modelos.designador_de_boca("sfp-sfpplus1"), "s1")
        self.assertEqual(modelos.rotulo_de_boca("sfp-sfpplus1"), "SFP+1")
        self.assertEqual(modelos.designador_de_boca("sfp1"), "s1")
        self.assertEqual(modelos.rotulo_de_boca("sfp1"), "SFP1")
        self.assertEqual(modelos.designador_de_boca("sfp28-2"), "x2")
        self.assertEqual(modelos.rotulo_de_boca("sfp28-2"), "SFP28-2")
        self.assertEqual(modelos.designador_de_boca("ether13"), "13")

    def test_toda_boca_del_catalogo_tiene_rotulo_y_cabe_en_la_punta(self):
        for nombre, entrada in modelos.CATALOGO.items():
            for boca in entrada["ports"]:
                with self.subTest(modelo=nombre, boca=boca["name"]):
                    self.assertTrue(modelos.rotulo_de_boca(boca["name"]))
                    self.assertLessEqual(len(modelos.designador_de_boca(boca["name"])), 3)

    def test_el_cable_a_una_jaula_se_llama_por_la_jaula(self):
        cables = identity.cables(laboratorio())
        cable = next(c for c in cables["links"]
                     if c["a_boca"] == "sfp-sfpplus1" and c["z_boca"] == "sfp1")
        self.assertEqual(cable["name"], "f_swc3s1_rte1s1")
        self.assertLessEqual(len(cable["name"]), 15)
        self.assertNotIn("f_swc3p2_rte1p2", [c["name"] for c in cables["links"]])

    def test_la_ultima_boca_de_cobre_es_la_de_gestion_en_todos_los_aparatos(self):
        for nombre, entrada in modelos.CATALOGO.items():
            cobre = [b["name"] for b in entrada["ports"] if b["type"] == "rj45"]
            if not cobre:
                continue
            with self.subTest(modelo=nombre):
                aparato = {"role": "rte1", "type": entrada["type"], "model": nombre}
                self.assertEqual(identity.boca_de_gestion(aparato), cobre[-1])

    def test_dos_bocas_que_pierden_su_letra_no_comparten_punta(self):
        # Un aparato con cobre 10 y jaula 10 —hoy no hay ninguno en el catálogo, y por eso
        # se inventa aquí— produciría dos puntas `10`: dos puentes pedirían el mismo
        # nombre. Se para con las dos bocas en el mensaje.
        modelos.CATALOGO["XX-FALSO"] = {
            "family": "XX", "type": "switch", "ficha": "prueba",
            "ports": [{"name": "ether10", "type": "rj45"},
                      {"name": "sfp-sfpplus10", "type": "sfp+"}]}
        self.addCleanup(modelos.CATALOGO.pop, "XX-FALSO", None)
        lab = {"lab": "x_colision", "networks": [{"name": "n1", "address": "10.9.1.0/24"}],
               "nodes": [{"role": "swx1", "type": "switch", "model": "XX-FALSO",
                          "networks": {"ether10": "n1", "sfp-sfpplus10": "n1"}},
                         {"role": "wsp1", "type": "host", "networks": ["n1"]},
                         {"role": "wsp2", "type": "host", "networks": ["n1"]}],
               "links": [{"a": {"node": "swx1", "port": "ether10"},
                          "z": {"node": "wsp1", "port": 1}},
                         {"a": {"node": "swx1", "port": "sfp-sfpplus10"},
                          "z": {"node": "wsp2", "port": 1}}]}
        with self.assertRaises(identity.LabError) as ctx:
            identity.cables(lab)
        self.assertIn("se llaman igual", str(ctx.exception))
        self.assertIn("ether10", str(ctx.exception))
        self.assertIn("sfp-sfpplus10", str(ctx.exception))


    def test_un_canal_qsfp_cableado_se_rechaza_con_el_motivo(self):
        """Un canal de jaula QSFP+ no cabe en el nombre del puente, y se dice.

        Demuestra que el tope de dos caracteres de la punta no se relaja porque el
        catálogo sepa rotular la boca: `qsfpplus1-1` es un canal real del `CRS354`, su
        designador es `q11`, y con las dos puntas no cabe en 15 caracteres. `cables()`
        se para nombrando la boca en vez de inventar una abreviatura que el aparato no
        tiene.
        """
        lab = {"lab": "q_cuarenta", "networks": [{"name": "n1", "address": "10.90.1.0/24"}],
               "nodes": [{"role": "swq1", "type": "switch", "model": "CRS354-48G-4S+2Q+RM",
                          "networks": {"qsfpplus1-1": "n1"}},
                         {"role": "wsp1", "type": "host", "networks": ["n1"]}],
               "links": [{"a": {"node": "swq1", "port": "qsfpplus1-1"},
                          "z": {"node": "wsp1", "port": 1}}]}
        with self.assertRaises(identity.LabError) as ctx:
            identity.cables(lab)
        self.assertIn("qsfpplus1-1", str(ctx.exception))
        self.assertIn("QSFP+", str(ctx.exception))


class ElAparatoNoSeInventaBocas(unittest.TestCase):
    """El plano y el aviso dicen lo que el aparato emula de verdad."""

    def test_el_sfp_de_un_aparato_sigue_siendo_sfp(self):
        """La abreviatura conserva el `+` sólo donde el aparato lo tiene.

        Demuestra que el SFP de un `hEX S` se rotula `sfp1` y no `sfp+1`: son jaulas
        distintas y el catálogo las separa; escribir el `+` de más inventaría en el plano
        una boca que el aparato no lleva.
        """
        self.assertEqual(identity.nombre_abreviado_de_boca("sfp1"), "sfp1")
        self.assertEqual(identity.nombre_abreviado_de_boca("sfp-sfpplus1"), "sfp+1")
        self.assertEqual(identity.nombre_abreviado_de_boca("qsfpplus1"), "qsfp+1")
        self.assertEqual(identity.nombre_abreviado_de_boca("ether7"), "ether7")

    def test_el_aviso_no_promete_bocas_que_no_se_emulan(self):
        """Con `bocas: cableadas` no hay bocas libres y el aviso dice el recorte.

        Demuestra que el plan no anuncia «libres que se emulan caídas» cuando el
        invitado no lleva tarjeta para ellas: esas bocas no existen en el hipervisor y
        prometerlas era justo lo que impedía que se dijera el recorte de verdad.
        """
        lab = laboratorio_cableadas("ether2")
        _, plan = construido(lab, "rta1")
        self.assertEqual(identity.bocas_libres(nodo(lab, "rta1")), [])
        nota = next(e for e in plan["effects"] if e.startswith("el aparato de 'rta1'"))
        self.assertIn("se emulan sólo las cableadas", nota)
        self.assertNotIn("libres que se emulan caídas", nota)


class ElCatalogoNoCambiaElInvitado(unittest.TestCase):
    """El aparato elige la FORMA de la máquina, no su tamaño ni su silicio."""

    def test_los_recursos_siguen_siendo_los_declarados(self):
        lab = laboratorio()
        for n in lab["nodes"]:
            with self.subTest(nodo=n["role"]):
                self.assertIn("resources", n)
        plan = identity.plan(mundo(), lab, entorno())
        for built in plan["nodes"]:
            original = next(n for n in lab["nodes"] if n["role"] == built["role"])
            self.assertEqual(int(built["cores"]), original["resources"]["cores"])
            self.assertEqual(int(built["memory"]), original["resources"]["memory"])

    def test_declarar_un_aparato_no_inventa_ni_quita_cables(self):
        # El cableado es el que es: declarar un aparato no inventa ni quita cables.
        lab = laboratorio()
        cables = identity.cables(lab)
        self.assertEqual(len(cables["links"]), len(lab["links"]))
        # Cada boca declarada —salvo las salidas, que tienen una sola punta— cae en un
        # cable y en uno solo: el aparato de catálogo no añade ni pierde patas.
        cableadas = []
        for nodo_lab in lab["nodes"]:
            for boca, red in identity.patas_declaradas(nodo_lab):
                if red in ("ny_salida", "tk_salida"):
                    continue
                cableadas.append((nodo_lab["role"], boca))
        puntas = [x for l in cables["links"] for x in (l["a"], l["z"])]
        self.assertEqual(len(cableadas), len(puntas))


if __name__ == "__main__":
    unittest.main()


class ElEstadoDeCadaBoca(unittest.TestCase):
    """El estado administrativo de cada boca: se deriva del cable, y se puede declarar.

    Un aparato real no deja sus bocas libres anunciando enlace: el administrador las apaga.
    Aquí se apagan solas porque el cable dice cuál lleva algo, y el laboratorio puede decir
    lo contrario boca a boca cuando quiere una boca de reserva encendida.
    """

    def test_el_cable_dice_el_estado_de_cada_boca(self):
        estado = identity.estado_de_bocas(nodo(laboratorio(), "swa1"))
        self.assertEqual(estado["ether1"], "up")            # lleva cable
        self.assertEqual(estado["ether8"], "up")            # es la de gestión: lleva el suyo
        self.assertEqual(estado["sfp-sfpplus2"], "down")    # boca libre

    def test_el_plan_desplegado_tambien_dice_el_estado_de_sus_tarjetas(self):
        # El nodo que llega a la convergencia no trae `model`: el aparato ya está
        # resuelto en sus tarjetas. Ahí una boca libre es una tarjeta sin red, y el
        # estado tiene que salir igual —si no, la convergencia no apaga nada y el plan
        # dice que todo está bien—.
        built, _ = construido(laboratorio(), "swa1")
        estado = identity.estado_de_bocas(built)
        self.assertEqual(estado["ether1"], "up")
        self.assertEqual(estado["sfp-sfpplus2"], "down")
        self.assertEqual(sum(1 for v in estado.values() if v == "down"), 5)

    def test_la_convergencia_apaga_la_boca_libre_que_el_plan_desplega(self):
        # El camino entero: la declaración pasa por `identity.plan` y el nodo que sale de
        # ahí es el que ve `ros_ops`. Si el plan perdiera las bocas resueltas, la jaula
        # vacía seguiría encendida y el `apply` dejaría un aparato distinto del prometido.
        built, _ = construido(laboratorio(), "swa1")
        # La lectura del equipo ya con los nombres que tendrá tras la renombrada: el
        # aparato entero, con todas sus bocas encendidas de fábrica.
        nombres = ["ether1", "ether2", "ether3", "ether4", "ether5", "ether6", "ether7",
                   "mgmt", "sfp-sfpplus1", "sfp-sfpplus2"]
        actuales = [{"name": nombre, ".id": f"*{n + 1}", "default-name": f"ether{n + 1}",
                     "disabled": "false"} for n, nombre in enumerate(nombres)]
        ops = converge.ros_ops(built, {"identity": {"name": "swa1"}, "interfaces": actuales},
                               "clave", {"snmp_comunidad": "lab-ro"}, "10.30.0.0/16",
                               {"snmp": {"version": 2,
                                         "credencial_from": "secrets.snmp_comunidad"}})
        apagadas = [o for o in ops if o["method"] == "PATCH"
                    and o.get("body", {}).get("disabled") == "yes"]
        # Se apagan las cinco que no llevan cable: cuatro bocas de cobre y la segunda jaula.
        self.assertEqual(sorted(o["path"] for o in apagadas),
                         ["/rest/interface/*10", "/rest/interface/*4", "/rest/interface/*5",
                          "/rest/interface/*6", "/rest/interface/*7"])
        self.assertIn("sin cable", apagadas[0]["effect"])
        # Y la de gestión no se apaga: su cable va al puente de gestión.
        self.assertNotIn("/rest/interface/*8", [o["path"] for o in apagadas])

    def test_el_laboratorio_puede_dejar_encendida_una_boca_libre(self):
        lab = laboratorio()
        nodo(lab, "swa1")["puertos"] = {"sfp-sfpplus2": "up"}
        identity.validate(lab, entorno())
        self.assertEqual(identity.estado_de_bocas(nodo(lab, "swa1"))["sfp-sfpplus2"], "up")

    def test_apagar_una_boca_cableada_se_dice_en_voz_alta(self):
        # Un cable a un puerto apagado no lleva tráfico: el laboratorio estaría diciendo
        # dos cosas opuestas, y el motor no elige por él.
        lab = laboratorio()
        nodo(lab, "swa1")["puertos"] = {"ether1": "down"}
        with self.assertRaisesRegex(identity.LabError, "lleva cable"):
            identity.validate(lab, entorno())

    def test_una_boca_que_el_aparato_no_tiene_se_dice_en_voz_alta(self):
        lab = laboratorio()
        nodo(lab, "swa1")["puertos"] = {"ether99": "up"}
        with self.assertRaisesRegex(identity.LabError, "no tiene esa boca"):
            identity.validate(lab, entorno())

    def test_un_estado_que_no_es_up_ni_down_se_dice(self):
        lab = laboratorio()
        nodo(lab, "swa1")["puertos"] = {"ether1": "medio"}
        with self.assertRaisesRegex(identity.LabError, "tiene que ser uno de"):
            identity.validate(lab, entorno())

    def test_un_estado_que_no_es_texto_conserva_el_mensaje(self):
        # Una lista o un mapa de YAML no es un estado inválido: es un valor que ni
        # siquiera se puede buscar en el vocabulario. El usuario tiene que ver el mismo
        # mensaje que nombra la boca y los valores admitidos, no un TypeError.
        for dicho in (["up"], {"estado": "up"}):
            with self.subTest(dicho=dicho):
                lab = laboratorio()
                nodo(lab, "swa1")["puertos"] = {"ether1": dicho}
                with self.assertRaisesRegex(identity.LabError, "tiene que ser uno de"):
                    identity.validate(lab, entorno())

    def test_una_boca_no_emulada_no_admite_estado(self):
        # Con `bocas: cableadas` el invitado no tiene tarjeta para una boca libre:
        # aceptar su estado sería prometer una reserva encendida que nunca se escribe.
        lab = laboratorio()
        swa1 = nodo(lab, "swa1")
        swa1["bocas"] = "cableadas"
        swa1["puertos"] = {"sfp-sfpplus2": "up"}
        with self.assertRaisesRegex(identity.LabError, "emula sólo las bocas cableadas"):
            identity.validate(lab, entorno())

    def test_puertos_sin_modelo_se_dice(self):
        lab = laboratorio()
        wsp = next(n for n in lab["nodes"] if not n.get("model"))
        wsp["puertos"] = {"ether1": "up"}
        with self.assertRaisesRegex(identity.LabError, "y no declara 'model'"):
            identity.validate(lab, entorno())

    def test_solo_se_escribe_la_boca_que_esta_al_reves(self):
        swa1 = nodo(laboratorio(), "swa1")
        actuales = [{"name": "ether1", ".id": "*1", "disabled": "false"},
                    {"name": "sfp-sfpplus2", ".id": "*10", "disabled": "false"}]
        ops = converge._bocas_apagadas_ops(swa1, actuales)
        self.assertEqual([o["body"] for o in ops], [{"disabled": "yes"}])
        self.assertEqual(ops[0]["path"], "/rest/interface/*10")
        self.assertIn("apagada", ops[0]["effect"])
        # Y con el aparato ya como se declara, la segunda pasada no escribe nada.
        actuales[1]["disabled"] = "true"
        self.assertEqual(converge._bocas_apagadas_ops(swa1, actuales), [])
