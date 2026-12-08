# PROPÓSITO:   el ayudante que deja la alarma del cortafuegos en la vista, ejecutado tal cual
#              contra una base de pruebas: qué considera que falta, qué escribe y con qué
#              severidad, que es lo que pinta el nodo en el mapa.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio. El ayudante se saca
#              de la declaración de `a_bootstrap`, no de una copia: lo que se prueba es lo que se
#              ejecuta en el invitado.
# VER:         labs/a_bootstrap/a_bootstrap.yml, docs/decisiones/0062-la-linea-se-eleva-a-alarma.md

import pathlib
import sqlite3
import subprocess
import tempfile
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parents[2]

AYUDANTE = "/usr/local/sbin/netlabs-netxms-alarma"
EVENTO = 100200


class LaAlarmaDelCortafuegos(unittest.TestCase):
    """El evento, la regla del parser y la regla de la política."""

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
            create table event_cfg (event_code integer primary key, event_name text, guid text,
                                    severity integer, flags integer, message text,
                                    description text, tags text);
            create table event_policy (chain_id integer, rule_id integer, rule_guid text,
                                       flags integer, comments text, filter_script text,
                                       alarm_message text, alarm_impact text,
                                       alarm_severity integer, alarm_key text,
                                       alarm_timeout integer, alarm_timeout_event integer,
                                       downtime_tag text, rca_script_name text,
                                       alarm_category_script text, action_script text,
                                       ai_instructions text, incident_delay integer,
                                       incident_title text, incident_description text,
                                       incident_ai_depth integer, incident_ai_prompt text,
                                       modified_by_guid text, modified_by_name text,
                                       modification_time integer);
            create table policy_event_list (chain_id integer, rule_id integer, event_code integer);
            create table config_clob (var_name text primary key, var_value text);
        """)
        # Un parser con la forma que el ayudante espera: sólo las reglas de la casa.
        con.execute("insert into config_clob values ('SyslogParser', ?)",
                    ("<parser>\n\t<rules>\n\t</rules>\n</parser>",))
        con.commit()
        con.close()
        self.ayudante = base / "alarma"
        self.ayudante.write_text(self.texto)
        self.ayudante.chmod(0o755)
        self.registro = base / "systemctl.log"
        self.systemctl = base / "systemctl"
        self.systemctl.write_text(f'#!/bin/sh\necho "$1 $2" >> {self.registro}\n')
        self.systemctl.chmod(0o755)

    def tearDown(self):
        self.dir.cleanup()

    def _ejecuta(self):
        return subprocess.run(
            ["python3", str(self.ayudante)], capture_output=True, text=True, timeout=60,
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

    def test_lo_deja_con_severidad_informativa(self):
        """Una alarma activa pinta su nodo con su severidad: un rechazo suelto no tiñe el mapa."""
        r = self._ejecuta()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("CAMBIO:1", r.stdout)
        self.assertEqual(self._valor("select severity from event_cfg where event_code = ?",
                                     EVENTO), 0)
        self.assertEqual(self._valor("select alarm_severity from event_policy"), 0)
        self.assertIn("^firewall,info", self._valor("select var_value from config_clob"))
        self.assertEqual(self._paradas(), ["stop netxms-server", "start netxms-server"])

    def test_repetir_no_escribe_ni_para_el_servicio(self):
        self.assertEqual(self._ejecuta().returncode, 0)
        antes = self._paradas()
        r = self._ejecuta()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ya está puesta", r.stdout)
        self.assertNotIn("CAMBIO:1", r.stdout)
        self.assertEqual(self._paradas(), antes)
        self.assertEqual(self._valor("select count(*) from event_policy"), 1)

    def test_una_severidad_vieja_de_mayor_se_reescribe(self):
        """El sitio que ya tenía la alarma en 3 —mayor— no puede quedarse pintando el mapa."""
        self.assertEqual(self._ejecuta().returncode, 0)
        con = sqlite3.connect(self.db)
        con.execute("update event_cfg set severity = 3")
        con.execute("update event_policy set alarm_severity = 3")
        con.commit()
        con.close()
        r = self._ejecuta()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("severidad del evento", r.stdout)
        self.assertIn("severidad de la alarma", r.stdout)
        self.assertIn("CAMBIO:1", r.stdout)
        self.assertEqual(self._valor("select severity from event_cfg where event_code = ?",
                                     EVENTO), 0)
        self.assertEqual(self._valor("select alarm_severity from event_policy"), 0)


if __name__ == "__main__":
    unittest.main()
