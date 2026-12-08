# PROPÓSITO:   el ayudante que deja el aviso al móvil en la vista, ejecutado tal cual contra
#              una base de pruebas: qué considera que falta y qué escribe cuando falta.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio. El ayudante se
#              saca de la declaración de `a_bootstrap`, no de una copia: lo que se prueba es
#              lo que se ejecuta en el invitado.
# VER:         labs/a_bootstrap/a_bootstrap.yml, docs/decisiones/0062-la-linea-se-eleva-a-alarma.md

import pathlib
import sqlite3
import subprocess
import tempfile
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parents[2]

AYUDANTE = "/usr/local/sbin/netlabs-netxms-avisa"
CANAL = "netlabs-telegram"
ACCION = "netlabs-avisa-telegram"
REGLA = 1274


class ElAvisoAlMovil(unittest.TestCase):
    """El canal de Telegram y la acción que cuelga de la regla de alarma."""

    @classmethod
    def setUpClass(cls):
        lab = yaml.safe_load((RAIZ / "labs/a_bootstrap/a_bootstrap.yml").read_text())
        textos = [f.get("content") for n in lab["nodes"]
                  for f in ((n.get("configure") or {}).get("files") or [])
                  if f.get("path") == AYUDANTE]
        assert len(textos) == 1, "el ayudante no está declarado una sola vez"
        cls.texto = textos[0]

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        base = pathlib.Path(self.dir.name)
        self.db = base / "netxms.db"
        con = sqlite3.connect(self.db)
        con.executescript("""
            create table notification_channels (name text, driver_name text,
                                                description text, configuration text);
            create table actions (action_id integer primary key, guid text, action_name text,
                                  action_type integer, is_disabled integer, rcpt_addr text,
                                  email_subject text, action_data text, channel_name text,
                                  is_markdown integer, send_geolocation integer);
            create table event_policy (rule_id integer, chain_id integer, alarm_key text);
            create table policy_action_list (chain_id integer, record_id integer, rule_id integer,
                                             action_id integer, timer_delay integer,
                                             timer_key text, blocking_timer_key text,
                                             snooze_time integer, active integer);
        """)
        con.execute("insert into event_policy values (?, 0, 'NETLABS_FW_%i')", (REGLA,))
        con.commit()
        con.close()
        self.ayudante = base / "avisa"
        self.ayudante.write_text(self.texto)
        self.ayudante.chmod(0o755)
        self.registro = base / "systemctl.log"
        self.systemctl = base / "systemctl"
        self.systemctl.write_text(f'#!/bin/sh\necho "$1 $2" >> {self.registro}\n')
        self.systemctl.chmod(0o755)

    def tearDown(self):
        self.dir.cleanup()

    def _siembra(self, token, destinatario):
        """Lo que el ayudante dejó la vez anterior: canal, acción y enlace a la regla."""
        con = sqlite3.connect(self.db)
        con.execute("insert into notification_channels values (?, 'Telegram', ?, ?)",
                    (CANAL, "netlabs — avisos al móvil", f"AuthToken={token}"))
        con.execute("insert into actions values (1, 'guid', ?, 3, 0, ?, '', '%n — %m', ?, 0, 0)",
                    (ACCION, destinatario, CANAL))
        con.execute("insert into policy_action_list values (0, 1, ?, 1, 0, '', 'netlabs_fw_%i', "
                    "900, 1)", (REGLA,))
        con.commit()
        con.close()

    def _ejecuta(self, destinatario, token="tok"):
        return subprocess.run(
            ["python3", str(self.ayudante), str(destinatario)],
            input=token + "\n", capture_output=True, text=True, timeout=60,
            env={"NETLABS_NETXMS_DB": str(self.db),
                 "NETLABS_SYSTEMCTL": str(self.systemctl),
                 "PATH": "/usr/bin:/bin"})

    def _valor(self, consulta, *parametros):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(consulta, parametros).fetchone()[0]
        finally:
            con.close()

    def _paradas(self):
        return self.registro.read_text().splitlines() if self.registro.exists() else []

    def test_el_mismo_token_con_otro_chat_reejecuta_y_cambia_el_destinatario(self):
        """El chat es parte de lo declarado: cambiarlo no puede dejar el aviso en el viejo."""
        self._siembra("tok", "111")
        r = self._ejecuta("222")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._valor("select rcpt_addr from actions"), "222")
        self.assertIn("falta: destinatario", r.stdout)
        self.assertIn("CAMBIO:1", r.stdout)

    def test_si_el_canal_la_accion_y_el_enlace_coinciden_no_escribe(self):
        """Repetir el apply no para el servicio ni reescribe la base."""
        self._siembra("tok", "111")
        r = self._ejecuta("111")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ya está puesto", r.stdout)
        self.assertNotIn("CAMBIO:1", r.stdout)
        self.assertEqual(self._paradas(), [])

    def test_un_token_nuevo_actualiza_el_canal(self):
        """La sentencia de actualización tiene tantos valores como marcas `?`."""
        self._siembra("viejo", "111")
        r = self._ejecuta("111", token="nuevo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("CAMBIO:1", r.stdout)
        self.assertIn("AuthToken=nuevo",
                      self._valor("select configuration from notification_channels"))
        self.assertEqual(self._valor("select rcpt_addr from actions"), "111")

    def test_un_enlace_sin_bloqueo_se_reescribe(self):
        """Un enlace viejo, sin clave de bloqueo, no pasa por bueno: el aviso repetiría."""
        self._siembra("tok", "111")
        con = sqlite3.connect(self.db)
        con.execute("update policy_action_list set snooze_time = 0, blocking_timer_key = ''")
        con.commit()
        con.close()
        r = self._ejecuta("111")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("falta: enlace", r.stdout)
        self.assertIn("CAMBIO:1", r.stdout)
        self.assertEqual(self._valor("select snooze_time from policy_action_list"), 900)
        self.assertEqual(self._valor("select blocking_timer_key from policy_action_list"),
                         "netlabs_fw_%i")

    def test_sin_la_regla_de_alarma_el_servicio_se_arranca_igual(self):
        """Un ayudante que no puede colgar la acción no puede dejar la vista apagada."""
        self._siembra("tok", "111")
        con = sqlite3.connect(self.db)
        con.execute("delete from event_policy")
        con.commit()
        con.close()
        r = self._ejecuta("222")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no está la regla de alarma", r.stderr)
        self.assertEqual(self._paradas(), ["stop netxms-server", "start netxms-server"])


if __name__ == "__main__":
    unittest.main()
