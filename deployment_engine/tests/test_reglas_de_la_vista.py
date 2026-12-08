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
