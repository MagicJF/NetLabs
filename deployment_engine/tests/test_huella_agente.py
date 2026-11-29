"""La huella del agente que la vista se quedó vieja, y cómo se fija.

Dos cosas se prueban aquí, y por separado a propósito:

- **a quién se lee el certificado** — lo decide el motor, en `converge.netxms_huella_nodos`,
  y es lo único que el plan necesita saber: un nodo final con agente que la vista da por
  MAJOR o CRITICAL;
- **qué huella se escribe** — la del certificado que el motor leyó **dentro del invitado**,
  por el camino autenticado, nunca la que presentó quien provocó el fallo ni un borrado de
  la fijación: borrarla dejaría que la vista aceptara al primero que se presente en la
  dirección del equipo. El ayudante que la escribe vive en el invitado de gestión, que es
  el que ve el registro de eventos y el que puede parar el servidor.

El ayudante va declarado en `labs/a_bootstrap/a_bootstrap.yml` —como el de la clave— y se
prueba aquí tal cual, sacado de la declaración: lo que se ejecuta en el invitado es lo que
se prueba, no una copia.
"""
import pathlib
import re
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
HUELLA = "9A5B4208F3CD0925B354ACB4E9C7D17209710C3592CA9C37AE558DD806B85CB8"
VIEJA = "7FD6FC1615D4A1B2C3D4E5F60718293A4B5C6D7E8F90A1B2C3D4E5F60718293A"


def nodo(nombre="wsp2", direccion="10.50.55.51", agente=True):
    return {"type": "workstation", "name": nombre, "reserve": direccion,
            "configure": {"agente": {"enabled": agente}}}


def encontrado(nombre="wsp2", direccion="10.50.55.51", idn=750):
    return {"id": idn, "name": nombre, "ipAddress": {"address": direccion}}


def ficha(idn=750, estado=3, agente=True):
    return {"id": idn, "status": estado, "capabilities": {"isNativeAgent": agente}}


class AQuienSeMira(unittest.TestCase):
    """Los nodos a los que se les lee el certificado: sólo los que la vista da por malos."""

    def test_un_nodo_sano_no_se_mira(self):
        self.assertEqual(
            converge.netxms_huella_nodos([nodo()], [encontrado()], [ficha(estado=0)]), [])

    def test_un_nodo_en_major_entra_con_su_numero_su_nombre_y_su_direccion(self):
        """La dirección hace falta: el certificado se lee dentro del invitado, no en la vista."""
        self.assertEqual(
            converge.netxms_huella_nodos([nodo()], [encontrado()], [ficha(estado=3)]),
            [{"id": 750, "nombre": "wsp2", "direccion": "10.50.55.51"}])

    def test_tambien_critical(self):
        self.assertEqual(
            len(converge.netxms_huella_nodos([nodo()], [encontrado()], [ficha(estado=4)])), 1)

    def test_sin_agente_en_la_ficha_no_se_toca(self):
        """Un equipo que la vista sondea por ICMP no tiene huella que fijar."""
        self.assertEqual(
            converge.netxms_huella_nodos([nodo()], [encontrado()],
                                         [ficha(estado=3, agente=False)]), [])

    def test_un_nodo_que_no_declara_agente_no_se_mira(self):
        self.assertEqual(
            converge.netxms_huella_nodos([nodo(agente=False)], [encontrado()],
                                         [ficha(estado=3)]), [])

    def test_un_nodo_que_no_esta_en_la_vista_no_se_mira(self):
        self.assertEqual(converge.netxms_huella_nodos([nodo()], [], []), [])


class LaOrdenQueFija(unittest.TestCase):
    """La orden que se le manda al ayudante: qué huella, de quién, y en cuántas pasadas."""

    def _nodos(self, **extra):
        return converge.netxms_huella_nodos([nodo(**extra)], [encontrado()], [ficha()])

    def test_escribe_la_huella_leida_del_invitado_y_no_la_suelta(self):
        """El borrado es el hallazgo: la huella fijada tiene que ser la del invitado."""
        ops = converge.netxms_huella_ops(self._nodos(), {"750": HUELLA})
        self.assertEqual(len(ops), 1)
        self.assertIn("wsp2", ops[0]["effect"])
        # El guion va entrecomillado entero (ssh junta los argumentos con espacios).
        self.assertEqual(ops[0]["cmd"][0:2], ["sh", "-c"])
        self.assertIn(AYUDANTE, ops[0]["cmd"][2])
        self.assertIn("750:" + HUELLA, ops[0]["cmd"][2])

    def test_un_nodo_sin_huella_leida_no_entra_en_la_orden(self):
        """Sin el certificado de dentro no hay a quién autorizar: no se suelta a ciegas."""
        self.assertEqual(converge.netxms_huella_ops(self._nodos(), {}), [])
        self.assertEqual(converge.netxms_huella_ops(self._nodos(), {"750": ""}), [])

    def test_la_huella_se_normaliza_como_la_escribe_la_vista(self):
        ops = converge.netxms_huella_ops(self._nodos(), {"750": HUELLA.lower()})
        self.assertIn("750:" + HUELLA, ops[0]["cmd"][2])

    def test_los_dos_nodos_van_en_una_sola_operacion(self):
        """Una pasada del servidor, no una por nodo: se para y se arranca una vez."""
        nodos = converge.netxms_huella_nodos(
            [nodo(), nodo("svs2", "10.50.66.10")],
            [encontrado(), encontrado("svs2", "10.50.66.10", 779)],
            [ficha(), ficha(779)])
        ops = converge.netxms_huella_ops(nodos, {"750": HUELLA, "779": VIEJA})
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["cmd"][2].count(AYUDANTE), 1)
        self.assertIn("750:" + HUELLA + " 779:" + VIEJA, ops[0]["cmd"][2])

    def test_la_huella_se_lee_del_certificado_del_agente_dentro_del_invitado(self):
        """La lectura va al certificado que el agente tiene, con el resumen que usa la vista."""
        cmd = converge.netxms_huella_cmd()
        self.assertEqual(cmd[0:2], ["sh", "-c"])
        self.assertIn("/var/lib/netxms/certificates/listener.crt", cmd[2])
        self.assertIn("-fingerprint -sha256", cmd[2])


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

    def _rompe_la_escritura(self):
        """Una base que se deja leer y no se deja escribir: el disco lleno, sin disco."""
        con = sqlite3.connect(self.db)
        con.execute("create trigger no_escribe before update on nodes "
                    "begin select raise(abort, 'disco lleno'); end;")
        con.commit()
        con.close()

    def _ejecuta(self, *argumentos):
        return subprocess.run(
            ["python3", str(self.ayudante), *[str(a) for a in argumentos]],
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

    def test_fija_la_huella_leida_del_invitado_y_para_el_servicio_para_escribirla(self):
        """El caso del 29-nov: huella fijada, el agente se rehizo y no habla desde entonces."""
        self._siembra(750, VIEJA, ultima=100, fallo=200)
        r = self._ejecuta(f"750:{HUELLA}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._huella(750), HUELLA)
        self.assertIn("fijo la huella de: 750", r.stdout)
        self.assertEqual(self._paradas(), ["stop netxms-server", "start netxms-server"])

    def test_la_reparacion_dice_que_cambio(self):
        """La marca que lee el motor: sin ella un apply que escribió se anuncia sin cambios."""
        self._siembra(750, VIEJA, ultima=100, fallo=200)
        r = self._ejecuta(f"750:{HUELLA}")
        self.assertIn("CAMBIO:1", r.stdout)

    def test_no_toca_la_huella_del_certificado_que_el_invitado_ya_tiene(self):
        """Un fallo con la huella buena es de otro que se pone en la dirección: no se acepta."""
        self._siembra(750, HUELLA, ultima=100, fallo=200)
        r = self._ejecuta(f"750:{HUELLA}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._huella(750), HUELLA)
        self.assertIn("nada que soltar", r.stdout)
        self.assertNotIn("CAMBIO:1", r.stdout)
        self.assertEqual(self._paradas(), [])

    def test_un_agente_parado_no_se_toca(self):
        """Sin fallo de huella no hay certificado nuevo: es una máquina caída, no una impostora."""
        self._siembra(750, VIEJA, ultima=100, fallo=None)
        r = self._ejecuta(f"750:{HUELLA}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._huella(750), VIEJA)
        self.assertIn("nada que soltar", r.stdout)
        self.assertEqual(self._paradas(), [])

    def test_si_el_fallo_es_mas_viejo_que_la_ultima_comunicacion_tampoco(self):
        """Ya se recuperó solo: la comunicación buena es posterior al fallo."""
        self._siembra(750, VIEJA, ultima=300, fallo=200)
        r = self._ejecuta(f"750:{HUELLA}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._huella(750), VIEJA)
        self.assertEqual(self._paradas(), [])

    def test_sin_huella_fijada_no_hay_nada_que_soltar(self):
        self._siembra(750, "", ultima=100, fallo=200)
        r = self._ejecuta(f"750:{HUELLA}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nada que soltar", r.stdout)
        self.assertEqual(self._paradas(), [])

    def test_sin_ids_no_hace_nada_y_no_es_un_error(self):
        r = self._ejecuta()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sin nodos que mirar", r.stdout)
        self.assertEqual(self._paradas(), [])

    def test_un_id_sin_huella_verificada_no_se_toca(self):
        """Sin el certificado de dentro no se autoriza nada, y no se finge que se hizo."""
        self._siembra(750, VIEJA, ultima=100, fallo=200)
        r = self._ejecuta(750)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("sin huella verificada", r.stderr)
        self.assertEqual(self._huella(750), VIEJA)
        self.assertEqual(self._paradas(), [])

    def test_si_la_base_falla_al_escribir_el_servicio_se_arranca_igual(self):
        """Una base de sólo lectura no puede dejar la vista apagada para todos los laboratorios."""
        self._siembra(750, VIEJA, ultima=100, fallo=200)
        self._rompe_la_escritura()
        r = self._ejecuta(f"750:{HUELLA}")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("disco lleno", r.stderr)          # el fallo que lo provocó, no otro
        self.assertEqual(self._huella(750), VIEJA)
        self.assertEqual(self._paradas(), ["stop netxms-server", "start netxms-server"])


class LasTareasPidenElFiltroPorLaTuberia(unittest.TestCase):
    """Un `netlabs_*` escrito como variable no existe: el motor sólo los registra como filtros.

    Se recorren las tareas de verdad y no una lista escrita a mano: el fallo que se corrigió
    —`comando: "{{ netlabs_netxms_huella_cmd }}"`— no lo ve ni el chequeo de YAML ni una prueba
    que sólo mire el motor, porque el nombre es correcto y lo que falta es la tubería. Se lee
    como variable, Ansible para el `apply` antes de ejecutar el guion, y el nodo se queda con la
    huella vieja sin que nada lo diga.
    """

    def test_ningun_filtro_del_motor_se_escribe_como_variable(self):
        sueltos = []
        for fichero in sorted((RAIZ / "deployment_engine" / "tasks").glob("*.yml")):
            texto = "\n".join(linea for linea in fichero.read_text().splitlines()
                              if not linea.lstrip().startswith("#"))
            for expresion in re.findall(r"\{\{(.*?)\}\}", texto, re.S):
                for nombre in re.finditer(r"netlabs_[a-z0-9_]+", expresion):
                    if not expresion[:nombre.start()].rstrip().endswith("|"):
                        sueltos.append(f"{fichero.name}: {expresion.strip()}")
        self.assertEqual(sueltos, [], "hay filtros del motor escritos como variable")


if __name__ == "__main__":
    unittest.main()