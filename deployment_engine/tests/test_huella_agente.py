"""La huella del agente que la vista se quedó vieja, y cómo se suelta.

Dos cosas se prueban aquí, y por separado a propósito:

- **a quién se mira** — lo decide el motor, en `converge.netxms_huella_ops`, y es lo único
  que el plan necesita saber: un nodo final con agente que la vista da por MAJOR o CRITICAL;
- **a quién se le suelta de verdad** — lo decide el ayudante del invitado de gestión, que es
  el que ve el registro de eventos. Suelta la huella sólo si el último fallo de huella es
  más nuevo que la última comunicación buena: un agente parado no ha fallado en la huella, y
  soltarle la fijación por si acaso sería abrir la puerta a cualquiera.

El ayudante va declarado en `labs/a_bootstrap/a_bootstrap.yml` —como el de la clave— y se
prueba aquí tal cual, sacado de la declaración: lo que se ejecuta en el invitado es lo que
se prueba, no una copia.
"""
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import converge  # noqa: E402
AYUDANTE = "/usr/local/sbin/netlabs-netxms-suelta-huella"


def nodo(nombre="wsp2", direccion="10.50.55.51", agente=True):
    return {"type": "workstation", "name": nombre, "reserve": direccion,
            "configure": {"agente": {"enabled": agente}}}


def encontrado(nombre="wsp2", direccion="10.50.55.51", idn=750):
    return {"id": idn, "name": nombre, "ipAddress": {"address": direccion}}


def ficha(idn=750, estado=3, agente=True):
    return {"id": idn, "status": estado, "capabilities": {"isNativeAgent": agente}}


class AQuienSeMira(unittest.TestCase):
    """El plan del motor: a quién se le va a mirar la huella."""

    def test_un_nodo_sano_no_produce_ninguna_operacion(self):
        self.assertEqual(
            converge.netxms_huella_ops([nodo()], [encontrado()], [ficha(estado=0)]), [])

    def test_un_nodo_en_major_produce_la_operacion_y_nombra_sus_ids(self):
        ops = converge.netxms_huella_ops([nodo()], [encontrado()], [ficha(estado=3)])
        self.assertEqual(len(ops), 1)
        self.assertIn("wsp2", ops[0]["effect"])
        # El guion va entrecomillado entero (ssh junta los argumentos con espacios).
        self.assertEqual(ops[0]["cmd"][0:2], ["sh", "-c"])
        self.assertIn(AYUDANTE, ops[0]["cmd"][2])
        self.assertIn("750", ops[0]["cmd"][2])

    def test_tambien_critical(self):
        self.assertEqual(
            len(converge.netxms_huella_ops([nodo()], [encontrado()], [ficha(estado=4)])), 1)

    def test_sin_agente_en_la_ficha_no_se_toca(self):
        """Un equipo que la vista sondea por ICMP no tiene huella que soltar."""
        self.assertEqual(
            converge.netxms_huella_ops([nodo()], [encontrado()],
                                       [ficha(estado=3, agente=False)]), [])

    def test_un_nodo_que_no_declara_agente_no_se_mira(self):
        self.assertEqual(
            converge.netxms_huella_ops([nodo(agente=False)], [encontrado()],
                                       [ficha(estado=3)]), [])

    def test_un_nodo_que_no_esta_en_la_vista_no_se_mira(self):
        self.assertEqual(converge.netxms_huella_ops([nodo()], [], []), [])

    def test_el_invitado_rehecho_se_mira_aunque_la_ficha_este_en_verde(self):
        """El caso que se escapaba: en NORMAL, agente en marcha y el canal rechazado.

        Cuatro puestos del laboratorio estuvieron así desde el mediodía. Mirar sólo el estado
        no los ve; saber que su invitado se acaba de rehacer, sí.
        """
        puesto = dict(nodo(), vmid=164)
        ops = converge.netxms_huella_ops([puesto], [encontrado()], [ficha(estado=0)],
                                         recien_hechos=[164])
        self.assertEqual(len(ops), 1)
        self.assertIn("750", ops[0]["cmd"][2])

    def test_el_rehecho_que_no_declara_agente_tampoco_se_mira(self):
        self.assertEqual(
            converge.netxms_huella_ops([dict(nodo(agente=False), vmid=164)], [encontrado()],
                                       [ficha(estado=0)], recien_hechos=[164]), [])

    def test_un_vmid_que_no_es_el_suyo_no_basta(self):
        ops = converge.netxms_huella_ops([dict(nodo(), vmid=164)], [encontrado()],
                                         [ficha(estado=0)], recien_hechos=[999])
        self.assertEqual(ops, [])

    def test_los_dos_nodos_van_en_una_sola_operacion(self):
        """Una pasada del servidor, no una por nodo: se para y se arranca una vez."""
        ops = converge.netxms_huella_ops(
            [nodo(), nodo("svs2", "10.50.66.10")],
            [encontrado(), encontrado("svs2", "10.50.66.10", 779)],
            [ficha(), ficha(779)])
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["cmd"][2].count(AYUDANTE), 1)
        self.assertIn("750 779", ops[0]["cmd"][2])


class ElAyudanteDentroDelInvitado(unittest.TestCase):
    """El ayudante, ejecutado tal cual contra una base de pruebas."""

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
            create table nodes (id integer primary key, agent_cert_fingerprint text,
                                last_agent_comm_time integer);
            create table event_log (event_source integer, event_code integer,
                                    event_timestamp integer);
        """)
        con.commit()
        con.close()
        self.ayudante = base / "suelta"
        self.ayudante.write_text(self.texto)
        self.ayudante.chmod(0o755)
        self.registro = base / "systemctl.log"
        self.systemctl = base / "systemctl"
        self.systemctl.write_text(f'#!/bin/sh\necho "$1 $2" >> {self.registro}\n')
        self.systemctl.chmod(0o755)

    def tearDown(self):
        self.dir.cleanup()

    def _siembra(self, idn, huella, ultima, fallo):
        con = sqlite3.connect(self.db)
        con.execute("insert into nodes values (?, ?, ?)", (idn, huella, ultima))
        if fallo is not None:
            con.execute("insert into event_log values (?, 185, ?)", (idn, fallo))
        con.commit()
        con.close()

    def _ejecuta(self, *ids):
        return subprocess.run(
            ["python3", str(self.ayudante), *[str(i) for i in ids]],
            capture_output=True, text=True, timeout=60,
            env={"NETLABS_NETXMS_DB": str(self.db),
                 "NETLABS_SYSTEMCTL": str(self.systemctl),
                 "PATH": "/usr/bin:/bin"})

    def _huella(self, idn):
        con = sqlite3.connect(self.db)
        try:
            return con.execute("select agent_cert_fingerprint from nodes where id = ?",
                               (idn,)).fetchone()[0]
        finally:
            con.close()

    def _paradas(self):
        return self.registro.read_text().splitlines() if self.registro.exists() else []

    def test_suelta_la_huella_y_para_el_servicio_para_escribirla(self):
        """El caso del 29-nov: huella fijada, el agente se rehizo y no habla desde entonces."""
        self._siembra(750, "7FD6FC1615D4", ultima=100, fallo=200)
        r = self._ejecuta(750)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._huella(750), "")
        self.assertIn("suelto la huella de: 750", r.stdout)
        self.assertEqual(self._paradas(), ["stop netxms-server", "start netxms-server"])

    def test_un_agente_parado_no_se_toca(self):
        """Sin fallo de huella no hay certificado nuevo: es una máquina caída, no una impostora."""
        self._siembra(750, "7FD6FC1615D4", ultima=100, fallo=None)
        r = self._ejecuta(750)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._huella(750), "7FD6FC1615D4")
        self.assertIn("nada que soltar", r.stdout)
        self.assertEqual(self._paradas(), [])

    def test_si_el_fallo_es_mas_viejo_que_la_ultima_comunicacion_tampoco(self):
        """Ya se recuperó solo: la comunicación buena es posterior al fallo."""
        self._siembra(750, "7FD6FC1615D4", ultima=300, fallo=200)
        r = self._ejecuta(750)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._huella(750), "7FD6FC1615D4")
        self.assertEqual(self._paradas(), [])

    def test_sin_huella_fijada_no_hay_nada_que_soltar(self):
        self._siembra(750, "", ultima=100, fallo=200)
        r = self._ejecuta(750)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nada que soltar", r.stdout)
        self.assertEqual(self._paradas(), [])

    def test_sin_ids_no_hace_nada_y_no_es_un_error(self):
        r = self._ejecuta()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sin nodos que mirar", r.stdout)
        self.assertEqual(self._paradas(), [])


if __name__ == "__main__":
    unittest.main()
