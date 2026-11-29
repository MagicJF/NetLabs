# PROPÓSITO:   que el túnel del invitado de gestión publique la consola web en el puerto
#              donde de verdad escucha y no en uno muerto. El WAR lo sirve el conector
#              HTTP de Tomcat, en el 8080; el 443 del invitado no tiene a nadie
#              escuchando, así que publicar ESE puerto dejaba el reenvío del nodo
#              apuntando al vacío (cada visita moría con «connection reset by peer»).
#              Y que un invitado que quedó con el guion viejo no se conserve: el fichero
#              `/etc/netlabs/tunnel.sh` que declara `apply --site` se compara con el que
#              hay y, si difiere, se reescribe y se pide el reinicio de su servicio. Esta
#              prueba mide el `-R` de la consola y esa convergencia con puertos
#              INVENTADOS, para que una constante escondida se caiga.
# INVARIANTES: no habla con el hipervisor ni toca el repositorio; biblioteca estándar
#              (unittest). El destino es el puerto REAL de la consola, no `local_web_port`.
# VER:         deployment_engine/tools/site_console.py, deployment_engine/playbooks/site.yml

import importlib.util
import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import converge  # noqa: E402
import site_console  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "netlabs_filtros", RAIZ / "deployment_engine" / "filter_plugins" / "netlabs.py")
filtros = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(filtros)

TUNEL = "/etc/netlabs/tunnel.sh"


def _entorno(ssh=2231, web=8453, nxcp=4741):
    # El guion del túnel deriva los TRES puertos del entorno (ADR 0030); el de NXCP
    # no se mira aquí, pero tiene que estar o el guion no se construye.
    return {"management": {"tunnel": {"local_ssh_port": ssh, "local_web_port": web,
                                      "local_nxcp_port": nxcp,
                                      "key": "~/.ssh/netlabs_tunnel"}}}


SECRETOS = {"pve_tunnel_usuario": "tunel", "pve_tunnel_salida_host": "salida.example",
            "pve_tunnel_salida_puerto": "443"}
CLAVE = "[CLAVE PRIVADA DE PRUEBA — NO ES UNA CLAVE]"


def _nodo(env=None):
    """El nodo que `site.yml` converge: el invitado de gestión con su guion declarado."""
    return {"name": "netxms", "configure": {"files": [
        {"path": TUNEL, "mode": "0755", "restart": "netlabs-tunnel", "desprende": True,
         "content": site_console.contenido_de_tunel(env or _entorno(), SECRETOS)}]}}


class LaConsolaSePublicaEnSuPuertoReal(unittest.TestCase):
    """`site_console.script`: el destino del reenvío de la consola."""

    def test_la_consola_se_publica_en_el_8080_del_invitado(self):
        guion = site_console.script(_entorno(), SECRETOS, CLAVE)
        self.assertIn("-R 8453:localhost:8080", guion)

    def test_no_se_publica_el_443_muerto_del_invitado(self):
        # El 443 del invitado no escucha: publicarlo era el defecto. Que no aparezca
        # el reenvío al 443 evita que vuelva por copia.
        guion = site_console.script(_entorno(), SECRETOS, CLAVE)
        self.assertNotIn("localhost:443", guion)

    def test_el_ssh_sigue_publicandose_en_su_puerto(self):
        guion = site_console.script(_entorno(), SECRETOS, CLAVE)
        self.assertIn("-R 2231:localhost:22", guion)

    def test_el_filtro_devuelve_el_mismo_guion_que_la_consola(self):
        # `site.yml` no copia la plantilla: la pide por el filtro, que llama a la misma
        # función que la consola. Una sola definición del guion.
        self.assertEqual(
            filtros.netlabs_tunel_de_la_consola(_entorno(), SECRETOS),
            site_console.contenido_de_tunel(_entorno(), SECRETOS))
        self.assertIn("-R 8453:localhost:8080",
                      filtros.netlabs_tunel_de_la_consola(_entorno(), SECRETOS))


class ElTunelDelInvitadoSeConvergePorElCamino(unittest.TestCase):
    """El fichero declarado, por la maquinaria de siempre (`converge.linux_ops`)."""

    def test_un_invitado_con_el_443_muerto_se_reescribe_y_se_relanza_desprendido(self):
        # Un invitado que quedó publicando el 443 muerto tiene que corregirse: la
        # convergencia escribe el fichero declarado (el 8080) y pide la recarga, que es lo
        # que hace que el servicio lo relea. Sin la recarga, el fichero nuevo no cambia
        # nada. Y la recarga va desprendida: el servicio que se reinicia es el propio
        # túnel por el que se ha entrado, así que la ejecuta systemd y no el cliente, que
        # moriría antes de dejar su marca.
        viejo = site_console.contenido_de_tunel(_entorno(), SECRETOS).replace(
            "localhost:8080", "localhost:443")
        actual = {"hostname": "netxms", "files": {TUNEL: converge._sha256(viejo)}}
        ops = converge.linux_ops(_nodo(), actual)
        self.assertIn(f"fichero {TUNEL}", [op["effect"] for op in ops])
        recarga = [op for op in ops if "try-restart" in op["cmd"][2]]
        self.assertEqual(len(recarga), 1,
                         "un fichero que es la configuración del servicio tiene que releerse")
        self.assertIn("systemd-run", recarga[0]["cmd"][2])

    def test_un_invitado_ya_al_dia_no_se_toca(self):
        # El segundo apply no escribe: si el invitado ya tiene el fichero declarado y su
        # servicio ya lo releyó, no hay ni una operación (§2.7).
        al_dia = site_console.contenido_de_tunel(_entorno(), SECRETOS)
        huella = converge._sha256(al_dia)
        actual = {"hostname": "netxms", "files": {TUNEL: huella}, "modes": {TUNEL: "755"},
                  "reloads": {TUNEL: huella}}
        self.assertEqual(converge.linux_ops(_nodo(), actual), [])

    def test_una_recarga_que_quedó_a_medias_se_reintenta(self):
        # Si el apply se cortó tras escribir el fichero y antes de reiniciar, el fichero
        # ya coincide pero la recarga no: la siguiente pasada la recupera en vez de darse
        # por buena.
        al_dia = site_console.contenido_de_tunel(_entorno(), SECRETOS)
        huella = converge._sha256(al_dia)
        actual = {"hostname": "netxms", "files": {TUNEL: huella}, "modes": {TUNEL: "755"},
                  "reloads": {}}
        ops = converge.linux_ops(_nodo(), actual)
        self.assertTrue(any("try-restart netlabs-tunnel" in op["cmd"][2] for op in ops))

    def test_la_recarga_desprendida_del_tunel_deja_su_marca_para_esperarla(self):
        # El túnel es el caso real del `desprende`: su recarga la ejecuta systemd y el
        # cliente vuelve antes de que termine, así que el puerto que escucha puede ser el
        # túnel VIEJO. La marca que escribe quien cumple la recarga —y la huella que debe
        # llevar— es lo que el apply vuelve a entrar a esperar antes de darse por listo.
        al_dia = site_console.contenido_de_tunel(_entorno(), SECRETOS)
        recargas = converge.recargas_desprendidas(_nodo())
        self.assertEqual(len(recargas), 1)
        self.assertEqual(recargas[0]["marca"], converge._marca_recarga(TUNEL))
        self.assertEqual(recargas[0]["huella"], converge._sha256(al_dia))
        # Y el sondeo de esa marca lleva tope: un tope agotado es un fallo, no un verde.
        cmd = converge.espera_recarga_cmd(recargas[0])
        self.assertIn(converge._marca_recarga(TUNEL), cmd[2])
        self.assertIn(converge._sha256(al_dia), cmd[2])
        self.assertTrue(cmd[2].rstrip("'\n").endswith("exit 1"))


if __name__ == "__main__":
    unittest.main()
