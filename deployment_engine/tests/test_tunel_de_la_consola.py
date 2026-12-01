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

import yaml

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


class ElTunelEscuchaDondeDiceElSitio(unittest.TestCase):
    """De fábrica sólo en `localhost`; si el sitio declara `bind`, ahí."""

    def test_sin_bind_el_reenvio_es_loopback(self):
        guion = site_console.contenido_de_tunel(_entorno(), SECRETOS)
        self.assertIn("-R 2231:localhost:22", guion)
        self.assertIn("-R 8453:localhost:8080", guion)
        self.assertIn("-R 4741:localhost:4701", guion)

    def test_con_bind_el_reenvio_escucha_en_esa_direccion(self):
        env = _entorno()
        env["management"]["tunnel"]["bind"] = "192.0.2.10"
        guion = site_console.contenido_de_tunel(env, SECRETOS)
        self.assertIn("-R 192.0.2.10:8453:localhost:8080", guion)
        self.assertNotIn("-R 8453:localhost:8080", guion)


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


class LaConsolaDejaElTunelYaReleido(unittest.TestCase):
    """`site_console.script`: el recibo de que el servicio arrancó con el guion declarado."""

    def test_el_guion_de_la_consola_escribe_la_marca_de_la_recarga(self):
        """La consola no sólo arranca el servicio: deja la misma marca que el sondeo
        del interior compara con la huella del fichero. Sin ella, el `apply --site`
        siguiente daría por pendiente un reinicio que la consola ya hizo."""
        guion = site_console.script(_entorno(), SECRETOS, CLAVE)
        al_dia = site_console.contenido_de_tunel(_entorno(), SECRETOS)
        self.assertIn(converge._marca_recarga(TUNEL), guion)
        self.assertIn(converge._sha256(al_dia), guion)

    def test_tras_la_consola_el_segundo_apply_no_escribe_nada(self):
        """El estado que deja la consola —fichero con la huella declarada y su marca de
        recarga— no produce ninguna operación: la segunda pasada no reinicia el túnel
        (AGENTS.md §5). Es la prueba de que la marca no es decorativa."""
        al_dia = site_console.contenido_de_tunel(_entorno(), SECRETOS)
        huella = converge._sha256(al_dia)
        actual = {"hostname": "netxms", "files": {TUNEL: huella}, "modes": {TUNEL: "755"},
                  "reloads": {TUNEL: huella}}
        self.assertEqual(converge.linux_ops(_nodo(), actual), [])

    def test_la_marca_va_detras_de_confirmar_el_servicio(self):
        """La marca no se escribe antes de saber que el servicio quedó en pie: un
        `restart` que falla tiene que salir con error, no dejar un recibo falso ni
        anunciar el túnel listo."""
        guion = site_console.script(_entorno(), SECRETOS, CLAVE)
        comprobacion = guion.index("if ! systemctl is-active --quiet netlabs-tunnel")
        self.assertLess(comprobacion, guion.index(converge._marca_recarga(TUNEL)))
        self.assertIn("exit 1", guion)
        self.assertLess(guion.index("exit 1"), guion.index("NETLABS-TUNEL-LISTO"))


def _tarea(playbook: str, nombre: str) -> dict:
    """La tarea con ese nombre, leída del playbook tal y como está escrito.

    Estas pruebas miran lo que el fichero declara —el argumento de una orden, dónde se
    espera una marca— porque lo que se demuestra es que el flujo **no** perdió la
    comprobación, y eso no lo dice una función pura.
    """
    raiz = RAIZ / "deployment_engine"
    for carpeta in ("playbooks", "tasks"):
        ruta = raiz / carpeta / playbook
        if ruta.is_file():
            break
    else:
        raise AssertionError(f"no existe {playbook}")
    documento = yaml.safe_load(ruta.read_text())
    # Un playbook es una lista de plays y una tarea incluida es ya una lista de tareas.
    tareas = documento[0]["tasks"] if "tasks" in documento[0] else documento
    # Una tarea puede vivir dentro de un `block` (el que captura el fallo para decirlo
    # sin la credencial): buscar sólo en el primer nivel dejaría las suyas fuera.
    pendientes = list(tareas)
    encontradas = []
    while pendientes:
        tarea = pendientes.pop(0)
        if tarea.get("name") == nombre:
            encontradas.append(tarea)
        pendientes.extend(tarea.get("block") or [])
    # El `block` que envuelve una tarea repite su nombre para que el informe lo enseñe;
    # lo que se comprueba es la tarea de dentro, que es la que lleva las claves.
    for tarea in encontradas:
        if "block" not in tarea:
            return tarea
    if encontradas:
        return encontradas[0]
    raise AssertionError(f"{playbook}: no hay ninguna tarea llamada {nombre!r}")


class ElTunelSeConfirmaAntesDeAnunciarlo(unittest.TestCase):
    """`site.yml` y `interior_ssh.yml`: la prueba del camino y la espera de la recarga."""

    def test_la_prueba_del_camino_ejecuta_el_comando_true(self):
        """El último argumento del `ssh` es la cadena `true`, no el booleano que YAML
        fabrica con `true` a secas: Ansible lo mandaría como `True`, que en el invitado
        no es un comando, y la prueba rechazaría un túnel sano como si la clave no
        valiera."""
        tarea = _tarea("site.yml", "sitio · ¿deja entrar el camino?")
        final = tarea["ansible.builtin.command"]["argv"][-1]
        self.assertIsInstance(final, str)
        self.assertEqual(final, "true")

    def test_la_recarga_desprendida_se_confirma_en_el_flujo_compartido(self):
        """Todo interior que declare `desprende` espera la marca de su recarga en
        `linux_interior.yml` —el flujo que comparten `apply --site` y los laboratorios—,
        así que un `try-restart` fallido no puede pasar por bueno en un `apply` normal.
        Quien sabe que la recarga corta la misma puerta por la que entra lo desactiva
        allí y la espera él, reentrando (`site.yml`, sobre el túnel)."""
        tarea = _tarea("linux_interior.yml", "interior · la recarga desprendida dejó su marca")
        self.assertIn("netlabs_recargas_desprendidas", tarea["loop"])
        self.assertIn("netlabs_espera_recarga_cmd", tarea["vars"]["comando"])
        self.assertIn("default(true)", tarea["when"])
        camino = _tarea("site.yml", "sitio · el túnel de la consola, al día por el camino abierto")
        self.assertIs(camino["vars"]["linux_confirma_recargas"], False)

    def test_el_sondeo_del_tunel_reintenta_la_conexion_con_tope(self):
        """La recarga que se espera reinicia la puerta por la que se entra: el sondeo de
        `site.yml` repite el intento entero —conexión incluida— un número acotado de
        veces, en vez de abortar el apply al primer corte, y quien no lo pide sigue con
        un solo intento."""
        tarea = _tarea("site.yml", "sitio · la recarga del túnel dejó su marca")
        self.assertGreater(int(tarea["vars"]["interior_reintentos"]), 1)
        ssh = _tarea("interior_ssh.yml", "SSH · {{ interior_descripcion | default(objetivo) }}")
        self.assertIn("interior_reintentos", ssh["retries"])
        self.assertIn("interior_reintentos", ssh["until"])
        self.assertIn("default(1)", ssh["until"])


if __name__ == "__main__":
    unittest.main()
