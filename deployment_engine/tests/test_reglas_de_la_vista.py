# PROPÓSITO:   la diferencia que el motor escribe en la vista para que un rechazo del cortafuegos
#              llegue a alarma y, si hay a quién avisar, al móvil: qué considera que falta, qué
#              vuelve a escribir cuando no dice lo mismo, y qué NO toca cuando ya está.
# INVARIANTES: ninguna prueba habla con la API ni con la base: son funciones puras, como manda
#              AGENTS §4 —(lo que hay en el mundo, lo que se pide) → escrituras—. La cadena de la
#              política se reescribe entera, así que la prueba comprueba que las reglas de otros
#              vuelven tal cual y en el mismo orden: perderlas sería llevarse por delante la
#              monitorización de todo el sitio.
# VER:         deployment_engine/tasks/netxms_reglas.yml,
#              docs/decisiones/0064-la-vista-se-configura-por-su-api.md

import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import converge  # noqa: E402

API = "http://127.0.0.1:8000/v1"
TOKEN = "123:AAA"

PARSER_VACIO = {"type": "syslog",
                "content": "<parser>\n\t<macros />\n\t<rules>\n\t</rules>\n</parser>\n"}


def plantilla(**extra):
    base = {"name": converge.NETXMS_EVENTO, "code": 100200,
            "message": converge.NETXMS_EVENTO_MENSAJE, "severity": 0, "flags": 1}
    base.update(extra)
    return base


def canal(configuracion="AuthToken=" + TOKEN):
    return {"name": converge.NETXMS_CANAL, "driverName": "Telegram",
            "configuration": configuracion}


def accion(**extra):
    base = {"id": 1, "name": converge.NETXMS_ACCION, "type": 3,
            "recipientAddress": "1611009098", "message": converge.NETXMS_ACCION_MENSAJE,
            "notificationChannelName": converge.NETXMS_CANAL}
    base.update(extra)
    return base


def regla(codigo=100200, id_accion=1, snnoze=None, clave=None):
    r = converge._regla_de_la_politica(codigo, id_accion)
    if snnoze is not None:
        r["actions"][0]["snoozeTime"] = snnoze
    if clave is not None:
        r["alarmKey"] = clave
    return r


def cadena(*reglas, version=7):
    return {"id": 0, "version": version,
            "rules": [dict(r, ruleNumber=i + 1, errors=None) for i, r in enumerate(reglas)]}


class ElAvisoDelRechazo(unittest.TestCase):
    """Plantilla del evento, canal, acción y parser: sólo la diferencia."""

    def test_todo_puesto_no_escribe_nada(self):
        plan = converge.netxms_avisos_ops([plantilla()], [canal()], [accion()],
                                          {"content": converge._regla_del_parser(
                                              PARSER_VACIO["content"])},
                                          "1611009098", TOKEN, API)
        self.assertEqual(plan["ops"], [])

    def test_sin_plantilla_la_da_de_alta(self):
        plan = converge.netxms_avisos_ops([], [canal()], [accion()], PARSER_VACIO,
                                          "1611009098", TOKEN, API)
        rutas = [(o["metodo"], o["ruta"]) for o in plan["ops"]]
        self.assertIn(("POST", "/event-templates"), rutas)

    def test_un_token_nuevo_reescribe_el_canal(self):
        plan = converge.netxms_avisos_ops([plantilla()], [canal("AuthToken=VIEJO")], [accion()],
                                          {"content": converge._regla_del_parser(
                                              PARSER_VACIO["content"])},
                                          "1611009098", TOKEN, API)
        self.assertEqual([(o["metodo"], o["ruta"]) for o in plan["ops"]],
                         [("PUT", "/notification-channels/netlabs-telegram")])
        self.assertIn(TOKEN, plan["ops"][0]["cuerpo"])

    def test_otro_destinatario_reescribe_la_accion(self):
        plan = converge.netxms_avisos_ops([plantilla()], [canal()],
                                          [accion(recipientAddress="999")],
                                          {"content": converge._regla_del_parser(
                                              PARSER_VACIO["content"])},
                                          "1611009098", TOKEN, API)
        self.assertEqual([(o["metodo"], o["ruta"]) for o in plan["ops"]],
                         [("PUT", "/server-actions/1")])

    def test_sin_token_deja_la_alarma_y_no_inventa_canal(self):
        plan = converge.netxms_avisos_ops([plantilla()], [], [], PARSER_VACIO,
                                          "1611009098", "", API)
        self.assertEqual([o["ruta"] for o in plan["ops"]], ["/log-parsers/syslog"])

    def test_el_parser_conserva_lo_que_ya_tenia(self):
        otro = ('<parser>\n\t<macros />\n\t<rules>\n'
                '\t\t<rule guid="aaaa" name="de la casa">\n\t\t\t<match>^x</match>\n'
                '\t\t</rule>\n\t</rules>\n</parser>\n')
        plan = converge.netxms_avisos_ops([plantilla()], [canal()], [accion()],
                                          {"content": otro}, "1611009098", TOKEN, API)
        self.assertEqual(len(plan["ops"]), 1)
        contenido = converge.json.loads(plan["ops"][0]["cuerpo"])["content"]
        self.assertIn(converge.NETXMS_GUID_PARSER, contenido)
        self.assertIn('guid="aaaa"', contenido)
        self.assertLess(contenido.index('guid="aaaa"'), contenido.index(converge.NETXMS_GUID_PARSER))

    def test_una_regla_que_ya_estaba_se_cambia_por_la_que_dice_el_motor(self):
        """Cambiar la expresión tiene que llegar al servicio, o el verde es mentira.

        La regla se reconoce por su guid, no por su sitio: si el motor cambia la forma de
        leer una línea, la que había se sustituye; y repetirlo no escribe nada.
        """
        vieja = ('<parser>\n\t<rules>\n'
                 f'\t\t<rule guid="{converge.NETXMS_GUID_PARSER}" name="netlabs — rechazo del cortafuegos">\n'
                 '\t\t\t<match repeatInterval="0" reset="false">^firewall,info (.+)$</match>\n'
                 f'\t\t\t<event>{converge.NETXMS_EVENTO}</event>\n'
                 '\t\t</rule>\n'
                 '\t</rules>\n</parser>')
        nueva = converge._regla_del_parser(vieja)
        self.assertIn(converge.NETXMS_PARSER_MATCH, nueva)
        self.assertNotIn("^firewall,info (.+)$", nueva)
        self.assertEqual(nueva.count(converge.NETXMS_GUID_PARSER), 1)
        self.assertEqual(converge._regla_del_parser(nueva), nueva)

    def test_una_regla_que_no_estaba_se_añade_antes_de_cerrar_la_lista(self):
        nueva = converge._regla_del_parser('<parser>\n\t<rules>\n\t</rules>\n</parser>')
        self.assertIn(converge.NETXMS_PARSER_MATCH, nueva)
        self.assertLess(nueva.index(converge.NETXMS_GUID_PARSER), nueva.index("</rules>"))

    def test_el_parser_parte_la_linea_en_los_campos_que_el_mensaje_usa(self):
        """El mensaje y la expresión hablan del mismo número de campos, o no se lee.

        Un `%5` sin su grupo deja el aviso con un hueco; un grupo de más es un campo que
        nadie lee. Se comprueba sobre una línea de verdad, la que dejó `fwe1` al rechazar
        el ping de `svs1`.
        """
        import re
        linea = ("firewall,info srv-no-oficina forward: in:ether2 out:sfp-sfpplus1, "
                 "connection-state:new src-mac BC:24:11:00:82:00, proto ICMP (type 8, code 0), "
                 "10.112.0.11->10.111.10.21, len 84")
        grupos = re.match(converge.NETXMS_PARSER_MATCH, linea).groups()
        self.assertEqual(grupos[0], "srv-no-oficina")     # el nombre de la regla
        self.assertEqual(grupos[1], "forward")
        self.assertEqual((grupos[2], grupos[3]), ("ether2", "sfp-sfpplus1"))
        self.assertEqual(grupos[4], "new")                 # estado de la conexión
        self.assertEqual(grupos[5], "BC:24:11:00:82:00")   # MAC de origen
        self.assertEqual(grupos[6], "ICMP (type 8, code 0)")
        self.assertEqual(grupos[7], "10.112.0.11->10.111.10.21")
        self.assertEqual(grupos[8], "84")
        # Cada `%n` del mensaje tiene que existir como grupo; un `%n` de más deja el aviso
        # con un hueco. No se exige usarlos todos: la MAC y el estado de la conexión se
        # leen en el registro y no se mandan al móvil.
        usados = {int(n) for n in re.findall(r"%(\d)", converge.NETXMS_EVENTO_MENSAJE)}
        self.assertLessEqual(usados, set(range(1, len(grupos) + 1)))
        self.assertIn(1, usados)

    def test_una_linea_sin_nombre_de_regla_no_se_rompe(self):
        """Los registros de antes de `log-prefix` siguen entrando: sin nombre, y se ve."""
        import re
        linea = ("firewall,info input: in:ether2 out:(unknown 0), connection-state:new, "
                 "proto UDP, 1.2.3.4:53->5.6.7.8:9, len 120")
        grupos = re.match(converge.NETXMS_PARSER_MATCH, linea).groups()
        self.assertIsNone(grupos[0])
        self.assertIsNone(grupos[5])                       # sin MAC, y no se rompe
        self.assertEqual((grupos[1], grupos[8]), ("input", "120"))

    def test_un_parser_sin_forma_esperada_se_para(self):
        with self.assertRaises(ValueError):
            converge.netxms_avisos_ops([plantilla()], [canal()], [accion()],
                                       {"content": "<parser><rules></rules></parser>"},
                                       "1611009098", TOKEN, API)


class LaReglaDeLaPolitica(unittest.TestCase):
    """La cadena entera vuelve con nuestra regla dentro, y las demás intactas."""

    def test_ya_puesta_no_escribe(self):
        plan = converge.netxms_regla_ops(cadena(regla()), [plantilla()], [accion()], API)
        self.assertEqual(plan["ops"], [])

    def test_sin_regla_la_anade_al_final_y_conserva_las_demas(self):
        de_la_casa = converge._regla_de_la_politica(1, 1)
        de_la_casa["guid"] = "otra"
        plan = converge.netxms_regla_ops(cadena(de_la_casa), [plantilla()], [accion()], API)
        self.assertEqual(len(plan["ops"]), 1)
        cuerpo = converge.json.loads(plan["ops"][0]["cuerpo"])
        self.assertEqual(len(cuerpo["rules"]), 2)
        self.assertEqual(cuerpo["rules"][0]["guid"], "otra")
        self.assertEqual(cuerpo["rules"][1]["guid"], converge.NETXMS_GUID_POLITICA)
        self.assertEqual(cuerpo["version"], 7)
        self.assertNotIn("ruleNumber", cuerpo["rules"][0])

    def test_un_silencio_distinto_reescribe_la_cadena(self):
        plan = converge.netxms_regla_ops(cadena(regla(snnoze="60")), [plantilla()], [accion()], API)
        self.assertEqual(len(plan["ops"]), 1)
        cuerpo = converge.json.loads(plan["ops"][0]["cuerpo"])
        self.assertEqual(cuerpo["rules"][0]["actions"][0]["snoozeTime"], converge.NETXMS_SNOOZE)

    def test_sin_accion_la_alarma_se_eleva_igual(self):
        plan = converge.netxms_regla_ops(cadena(), [plantilla()], [], API)
        cuerpo = converge.json.loads(plan["ops"][0]["cuerpo"])
        self.assertEqual(cuerpo["rules"][0]["actions"], [])
        self.assertEqual(cuerpo["rules"][0]["alarmKey"], converge.NETXMS_ALARMA_CLAVE)

    def test_sin_plantilla_espera_al_siguiente_apply(self):
        plan = converge.netxms_regla_ops(cadena(), [], [accion()], API)
        self.assertEqual(plan["ops"], [])
        self.assertTrue(plan["esperando"])


if __name__ == "__main__":
    unittest.main()
