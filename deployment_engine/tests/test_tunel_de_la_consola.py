# PROPÓSITO:   que el túnel del invitado de gestión publique la consola web en el puerto
#              donde de verdad escucha y no en uno muerto. El WAR lo sirve el conector
#              HTTP de Tomcat, en el 8080; el 443 del invitado no tiene a nadie
#              escuchando, así que publicar ESE puerto dejaba el reenvío del nodo
#              apuntando al vacío (cada visita moría con «connection reset by peer»).
#              Y que un túnel abierto ANTES de ese cambio no se conserve: el guion que
#              ya tiene el invitado se compara con el declarado y sólo se reescribe si
#              difieren. Esta prueba mide el `-R` de la consola y esa comparación con
#              puertos INVENTADOS, para que una constante escondida se caiga.
# INVARIANTES: no habla con el hipervisor ni toca el repositorio; biblioteca estándar
#              (unittest). El destino es el puerto REAL de la consola, no `local_web_port`.
# VER:         deployment_engine/tools/site_console.py; `apply --site` en ./netlabs

import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import site_console  # noqa: E402


def _entorno(ssh=2231, web=8453):
    return {"management": {"tunnel": {"local_ssh_port": ssh, "local_web_port": web,
                                      "key": "~/.ssh/netlabs_tunnel"}}}


SECRETOS = {"pve_tunnel_usuario": "tunel", "pve_tunnel_salida_host": "salida.example",
            "pve_tunnel_salida_puerto": "443"}
CLAVE = "[CLAVE PRIVADA DE PRUEBA — NO ES UNA CLAVE]"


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


class ElTunelAbiertoSeActualiza(unittest.TestCase):
    """`site_console.cambios_del_tunel`: un túnel ya abierto, ¿hay que reescribirlo?"""

    def test_un_tunel_que_publicaba_el_443_muerto_se_actualiza(self):
        # Un invitado que quedó con el guion viejo (`-R ...:localhost:443`) tiene que
        # corregirse al repetir `apply --site`: el destino declarado es el 8080.
        viejo = site_console.contenido_de_tunel(_entorno(), SECRETOS).replace(
            "localhost:8080", "localhost:443")
        cambia, deseado = site_console.cambios_del_tunel(viejo, _entorno(), SECRETOS)
        self.assertTrue(cambia)
        self.assertIn("-R 8453:localhost:8080", deseado)

    def test_un_tunel_ya_al_dia_no_se_toca(self):
        # El segundo `apply --site` no escribe: si el invitado ya publica el destino
        # declarado, no hay cambio y no se reinicia el servicio (§2.7).
        al_dia = site_console.contenido_de_tunel(_entorno(), SECRETOS)
        cambia, _ = site_console.cambios_del_tunel(al_dia, _entorno(), SECRETOS)
        self.assertFalse(cambia)

    def test_un_invitado_sin_guion_cuenta_como_desactualizado(self):
        # Si no se pudo leer el guion (invitado sin camino, lectura fallida), hay que
        # escribirlo: no se da por bueno lo que no se ha leído.
        cambia, deseado = site_console.cambios_del_tunel(None, _entorno(), SECRETOS)
        self.assertTrue(cambia)
        self.assertIn("-R 8453:localhost:8080", deseado)


if __name__ == "__main__":
    unittest.main()
