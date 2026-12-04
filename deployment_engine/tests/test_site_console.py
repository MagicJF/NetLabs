# PROPÓSITO:   las pruebas de lo que abre y publica el túnel del invitado de gestión:
#              el guion que deja escrito `site_console` (los `-R`) y la línea de
#              `authorized_keys` que autoriza esos puertos en el nodo de control. Los
#              dos salen del entorno y tienen que decir lo MISMO: un puerto publicado
#              sin `permitlisten` lo rechaza el `sshd` del nodo y el túnel sube sin él.
# INVARIANTES: ninguna prueba habla con la API ni toca el repositorio; corren con la
#              biblioteca estándar (unittest). La derivación se mide con puertos
#              inventados —distintos de los de verdad— para que una constante escondida
#              se caiga; la declaración de verdad se lee del entorno.
# VER:         deployment_engine/tools/site_console.py; netlabs (línea_autorizada)

import importlib.util
import pathlib
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from importlib.machinery import SourceFileLoader

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import site_console  # noqa: E402


def _cargar_netlabs():
    """El punto de entrada no acaba en `.py`, así que no se importa: se carga por ruta.

    Sin extensión, `spec_from_file_location` no deduce cargador; se le da uno de fuente
    explícito, que es lo que el fichero es.
    """
    ruta = RAIZ / "netlabs"
    cargador = SourceFileLoader("netlabs_entry", str(ruta))
    especificacion = importlib.util.spec_from_loader("netlabs_entry", cargador)
    modulo = importlib.util.module_from_spec(especificacion)
    # El cargador de fuente cachea el bytecode junto al fichero, y el fichero está en
    # la RAÍZ: dejaría un `__pycache__` que `check` lee como un fichero fuera de sitio.
    # Se le dice que no escriba mientras carga el punto de entrada, y se restaura.
    anterior = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        cargador.exec_module(modulo)
    finally:
        sys.dont_write_bytecode = anterior
    return modulo


netlabs = _cargar_netlabs()


def entorno():
    return yaml.safe_load((RAIZ / "netlabs.yml").read_text())


def _entorno_inventado(ssh=2231, web=8453, nxcp=4741):
    return {"management": {"tunnel": {"local_ssh_port": ssh, "local_web_port": web,
                                      "local_nxcp_port": nxcp, "key": "~/.ssh/netlabs_tunnel"}}}


SECRETOS = {"pve_tunnel_usuario": "tunel", "pve_tunnel_salida_host": "salida.example",
            "pve_tunnel_salida_puerto": "443"}
CLAVE = "-----BEGIN OPENSSH PRIVATE KEY-----\nx\n-----END OPENSSH PRIVATE KEY-----"


class ElGuionQuePublicaLosPuertos(unittest.TestCase):
    """`site_console.script`: los `-R` que dejan al invitado publicar sus servicios."""

    def test_publica_los_tres_puertos_del_entorno(self):
        guion = site_console.script(_entorno_inventado(), SECRETOS, CLAVE)
        for esperado in ("-R 2231:localhost:22", "-R 8453:localhost:8080",
                         "-R 4741:localhost:4701"):
            self.assertIn(esperado, guion)

    def test_el_puerto_nxcp_no_es_una_constante(self):
        """Cambiar el entorno cambia el `-R`: el puerto se deriva, no se escribe a mano."""
        guion = site_console.script(_entorno_inventado(nxcp=9999), SECRETOS, CLAVE)
        self.assertIn("-R 9999:localhost:4701", guion)
        self.assertNotIn("-R 4741:localhost:4701", guion)

    def test_el_destino_del_servicio_nxcp_es_el_4701(self):
        """El `-R` publica el 4701 del invitado —el protocolo de la vista—, no otro."""
        guion = site_console.script(_entorno_inventado(), SECRETOS, CLAVE)
        self.assertIn("-R 4741:localhost:4701", guion)

    def test_la_clave_no_se_imprime_en_el_guion_de_arranque(self):
        """La clave privada va al fichero del invitado, pero el `tunnel.sh` no la lleva."""
        guion = site_console.script(_entorno_inventado(), SECRETOS, CLAVE)
        arranque = guion.split("cat > /etc/netlabs/tunnel.sh", 1)[1]
        self.assertNotIn("BEGIN OPENSSH PRIVATE KEY", arranque)


class LaAutorizacionDelNodoDeControl(unittest.TestCase):
    """`netlabs.linea_autorizada`: qué puertos deja escuchar el `sshd` del nodo."""

    def test_autoriza_los_tres_puertos_del_entorno(self):
        linea = netlabs.linea_autorizada(_entorno_inventado(), "ssh-ed25519 AAAA clave")
        for puerto in (2231, 8453, 4741):
            self.assertIn(f'permitlisten="{puerto}"', linea)
        self.assertTrue(linea.startswith("restrict,port-forwarding,"))
        self.assertTrue(linea.endswith("ssh-ed25519 AAAA clave"))

    def test_autoriza_justo_los_puertos_que_publica_el_guion(self):
        """La lista del nodo y los `-R` del invitado tienen que ser los MISMOS puertos.

        Es la invariante que se paga cara: un puerto publicado sin `permitlisten`
        lo rechaza el `sshd` del nodo y, con `ExitOnForwardFailure`, se cae el
        túnel entero; un `permitlisten` de más no publica nada. Se comparan los
        conjuntos, no la cadena, para no atar la prueba al orden.
        """
        env = _entorno_inventado()
        guion = site_console.script(env, SECRETOS, CLAVE)
        autorizados = {
            int(puerto)
            for puerto in re.findall(r'permitlisten="(\d+)"',
                                     netlabs.linea_autorizada(env, "clave"))
        }
        publicados = {int(puerto) for puerto in re.findall(r"-R (\d+):localhost:", guion)}
        self.assertEqual(autorizados, publicados)


class LaDeclaracionDeVerdad(unittest.TestCase):
    """El `netlabs.yml` del repositorio declara los tres puertos que se publican."""

    def test_declara_los_tres_y_son_distintos(self):
        tunel = entorno()["management"]["tunnel"]
        puertos = [tunel["local_ssh_port"], tunel["local_web_port"], tunel["local_nxcp_port"]]
        self.assertEqual(len(set(puertos)), 3)

    def test_el_nxcp_no_se_publica_en_el_de_otro_sitio(self):
        """El puerto local del NXCP es del sitio y no puede ser el de la máquina ajena.

        Los tres puertos del túnel aterrizan en la misma máquina de casa, así que un
        puerto repetido entre sitios es un choque que nadie ve hasta el segundo túnel.
        El de dentro —4701, el del protocolo NXCP— es el mismo en todas partes; el de
        fuera lo declara el sitio.
        """
        tunel = entorno()["management"]["tunnel"]
        self.assertNotEqual(tunel["local_nxcp_port"], 4701,
                            "el puerto local no puede ser el del invitado")
        self.assertNotIn(tunel["local_nxcp_port"],
                         [tunel["local_ssh_port"], tunel["local_web_port"]])

    def test_el_guion_de_verdad_publica_el_4701_en_el_invitado(self):
        """El env real, por el camino real, publica el 4701 del invitado en su puerto."""
        tunel = entorno()["management"]["tunnel"]
        guion = site_console.script(entorno(), SECRETOS, CLAVE)
        self.assertIn(f":{tunel['local_nxcp_port']}:localhost:4701", guion)
        self.assertIn(f":{tunel['local_ssh_port']}:localhost:22", guion)


class LaEntradaDelTunelSeReescribe(unittest.TestCase):
    """`netlabs.autorizadas_con_tunel`: la entrada del túnel se pone al día, no se duplica.

    Al añadir un puerto al túnel, la línea vieja del `authorized_keys` sigue autorizando
    la MISMA clave con los puertos de antes, y el `sshd` usa la primera que casa: añadir
    la nueva dejaría el túnel con los puertos viejos para siempre.
    """

    PUBLICA = "ssh-ed25519 AAAAC3NzaTUNEL netlabs-tunnel"
    OTRA = "ssh-ed25519 AAAAC3NzaOTRA hermes_proxmox_access"
    VIEJA = 'restrict,port-forwarding,permitlisten="2210",permitlisten="8443" ' + PUBLICA

    def test_una_linea_vieja_del_tunel_se_reemplaza(self):
        nueva = netlabs.linea_autorizada(_entorno_inventado(), self.PUBLICA)
        resultado = netlabs.autorizadas_con_tunel(self.VIEJA + "\n", self.PUBLICA, nueva)
        self.assertIn(nueva, resultado)
        self.assertNotIn(self.VIEJA, resultado)
        self.assertNotIn('permitlisten="2210"', resultado)

    def test_las_demas_claves_no_se_tocan(self):
        nueva = netlabs.linea_autorizada(_entorno_inventado(), self.PUBLICA)
        resultado = netlabs.autorizadas_con_tunel(self.OTRA + "\n" + self.VIEJA + "\n",
                                                  self.PUBLICA, nueva)
        self.assertEqual(resultado.count(self.OTRA), 1)
        self.assertIn(self.OTRA, resultado)
        self.assertNotIn(self.VIEJA, resultado)

    def test_una_entrada_repetida_del_tunel_se_colapsa(self):
        nueva = netlabs.linea_autorizada(_entorno_inventado(), self.PUBLICA)
        resultado = netlabs.autorizadas_con_tunel(self.VIEJA + "\n" + self.VIEJA + "\n",
                                                  self.PUBLICA, nueva)
        self.assertEqual(resultado.count("AAAAC3NzaTUNEL"), 1)

    def test_es_idempotente(self):
        nueva = netlabs.linea_autorizada(_entorno_inventado(), self.PUBLICA)
        una = netlabs.autorizadas_con_tunel(self.VIEJA + "\n", self.PUBLICA, nueva)
        dos = netlabs.autorizadas_con_tunel(una, self.PUBLICA, nueva)
        self.assertEqual(una, dos)


class ElGuionSoloSeReiniciaSiCambia(unittest.TestCase):
    """`site_console.script`: el guion se reescribe, pero el servicio no se corta si no cambió.

    Un `apply --site` repetido sobre un sitio ya desplegado no puede tumbar el túnel
    que está sirviendo; pero si el entorno ganó un puerto, el invitado tiene que
    recibir el guion nuevo y reiniciar una vez.
    """

    def test_escribe_el_guion_nuevo_junto_al_que_corre_y_los_compara(self):
        guion = site_console.script(_entorno_inventado(), SECRETOS, CLAVE)
        self.assertIn("cat > /etc/netlabs/tunnel.sh.nuevo <<'NETLABSSH'", guion)
        self.assertIn("cmp -s /etc/netlabs/tunnel.sh.nuevo /etc/netlabs/tunnel.sh", guion)
        self.assertNotIn("cat > /etc/netlabs/tunnel.sh <<", guion)

    def test_el_reinicio_queda_condicionado_a_que_cambie(self):
        guion = site_console.script(_entorno_inventado(), SECRETOS, CLAVE)
        self.assertIn('if [ "$cambiado" = 1 ] || ! systemctl is-active --quiet netlabs-tunnel; then', guion)
        self.assertEqual(guion.count("systemctl restart netlabs-tunnel"), 1)


class LaEscrituraDeLasClavesAutorizadas(unittest.TestCase):
    """`netlabs._escribir_autorizadas`: reemplaza el fichero entero, nunca lo vacía.

    El fichero lleva claves ajenas al túnel; una escritura interrumpida no puede
    dejarlas perdidas ni dejar el fichero a medias.
    """

    def setUp(self):
        self.carpeta = pathlib.Path(tempfile.mkdtemp())
        self.ruta = self.carpeta / "authorized_keys"

    def tearDown(self):
        shutil.rmtree(self.carpeta)

    def test_reemplaza_el_contenido_y_conserva_las_claves_ajenas(self):
        self.ruta.write_text("ssh-ed25519 AAAA ajena\n")
        netlabs._escribir_autorizadas(self.ruta, "ssh-ed25519 AAAA ajena\nssh-ed25519 BBBB tunel\n")
        self.assertEqual(self.ruta.read_text(),
                         "ssh-ed25519 AAAA ajena\nssh-ed25519 BBBB tunel\n")

    def test_el_fichero_queda_legible_solo_por_su_dueno(self):
        netlabs._escribir_autorizadas(self.ruta, "clave\n")
        self.assertEqual(self.ruta.stat().st_mode & 0o777, 0o600)

    def test_no_deja_ficheros_temporales(self):
        netlabs._escribir_autorizadas(self.ruta, "clave\n")
        self.assertEqual([p.name for p in self.carpeta.iterdir()], ["authorized_keys"])

    def test_si_falla_el_reemplazo_el_original_sigue_entero(self):
        self.ruta.write_text("original\n")
        with unittest.mock.patch.object(netlabs.os, "replace", side_effect=OSError("fallo")):
            with self.assertRaises(OSError):
                netlabs._escribir_autorizadas(self.ruta, "nuevo\n")
        self.assertEqual(self.ruta.read_text(), "original\n")
        self.assertEqual([p.name for p in self.carpeta.iterdir()], ["authorized_keys"])


if __name__ == "__main__":
    unittest.main()
