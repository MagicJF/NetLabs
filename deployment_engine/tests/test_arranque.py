# PROPÓSITO:   las pruebas de los dos defectos medidos en el hipervisor del sitio.
#              1) Un arranque lento —la tarea del hipervisor caduca con `got timeout` y el
#                 invitado SÍ está en pie— no puede abortar el `apply`; y un invitado que
#                 de verdad no arranca tiene que fallar con el motivo real, no con un
#                 timeout genérico.
#              2) Un paso con `no_log` que falla no puede llevarse el motivo por delante:
#                 el mensaje se ve y la credencial no.
#              3) El rescate de un bucle nombra el elemento que falló, con su estado HTTP
#                 —que vive en cada resultado, no en el del bucle—, no «alguno falló».
# INVARIANTES: la decisión y el saneado se prueban en frío (capa pura), y además se
#              ejecutan las TAREAS de verdad contra un hipervisor de mentira por HTTPS:
#              lo que se demuestra es el motor, no una imitación. Si no hay
#              `ansible-playbook` u `openssl`, las pruebas de motor se saltan y se dice;
#              las puras corren siempre.
# VER:         deployment_engine/tasks/wait_task.yml, tasks/start_guest.yml,
#              tasks/ros.yml; tools/arranque.py, tools/fallos.py

import json
import os
import pathlib
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
MOTOR = RAIZ / "deployment_engine"
TAREAS = MOTOR / "tasks"
FILTROS = MOTOR / "filter_plugins"
sys.path.insert(0, str(MOTOR / "tools"))

import arranque  # noqa: E402
import fallos  # noqa: E402

ANSIBLE = shutil.which("ansible-playbook")
OPENSSL = shutil.which("openssl")


class ElVeredictoDeUnArranque(unittest.TestCase):
    """Un `got timeout` no es un fallo si el invitado está en pie."""

    def test_la_tarea_caducada_con_el_invitado_en_pie_sigue_y_avisa(self):
        v = arranque.veredicto("got timeout", "running", "rte1", 100)
        self.assertTrue(v["sigue"])
        self.assertIn("AVISO", v["aviso"])
        self.assertIn("got timeout", v["aviso"])
        self.assertIn("corriendo", v["aviso"])
        self.assertIn("rte1 (100)", v["aviso"])
        self.assertEqual(v["fallo"], "")

    def test_la_tarea_caducada_con_el_invitado_parado_falla_con_el_motivo_real(self):
        v = arranque.veredicto("got timeout", "stopped", "rte1", 100)
        self.assertFalse(v["sigue"])
        # El motivo nombra las dos cosas: lo que dijo la tarea y lo que dice el invitado.
        self.assertIn("got timeout", v["fallo"])
        self.assertIn("stopped", v["fallo"])
        self.assertIn("rte1 (100)", v["fallo"])
        # El mensaje dice por qué se cerró la tarea; no se queda en «timeout».
        self.assertIn("No es un timeout genérico", v["fallo"])
        self.assertEqual(v["aviso"], "")

    def test_sin_poder_leer_el_estado_se_falla_diciendolo(self):
        v = arranque.veredicto("got timeout", "", "rte1", 100)
        self.assertFalse(v["sigue"])
        self.assertIn("desconocido", v["fallo"])

    def test_una_tarea_que_dijo_ok_manda_y_no_hay_aviso(self):
        # La tarea buena no se reinterpreta aunque el sondeo del invitado llegue tarde.
        v = arranque.veredicto("OK", "stopped", "rte1", 100)
        self.assertTrue(v["sigue"])
        self.assertEqual(v["aviso"], "")
        self.assertEqual(v["fallo"], "")

    def test_un_informe_largo_del_hipervisor_se_recorta_por_la_cola(self):
        # Medido: `exitstatus` puede traer la orden entera de QEMU y el motivo al final.
        # El aviso tiene que seguir siendo legible y conservar «got timeout».
        largo = ("start failed: command '/usr/bin/kvm -id 999 "
                 + "-netdev type=tap,id=net0 -device virtio-net-pci,mac=BC:24:11:00:00:01 "
                   * 8
                 + "' failed: got timeout")
        v = arranque.veredicto(largo, "running", "rte1", 100)
        self.assertTrue(v["sigue"])
        self.assertIn("got timeout", v["aviso"])
        self.assertNotIn("/usr/bin/kvm", v["aviso"])
        self.assertLess(len(v["aviso"]), 600)

    def test_el_aviso_y_el_fallo_son_distintos(self):
        # Un aviso que se pudiera confundir con un fallo volvería a abortar el apply.
        aviso = arranque.veredicto("got timeout", "running", "rte1", 100)
        fallo = arranque.veredicto("got timeout", "stopped", "rte1", 100)
        self.assertNotEqual(aviso["aviso"], fallo["fallo"])
        self.assertTrue(aviso["aviso"])


class LaEsperaDeUnArranque(unittest.TestCase):
    """El tope del sondeo se deriva del aparato, y sigue siendo un tope.

    Demuestra que un aparato de veintisiete tarjetas ya no se espera los 120 s fijos que
    se agotaban con la tarea del hipervisor todavía viva: la espera cubre lo que PVE cobra
    por su tarea y lo que cuesta de verdad cablear las tarjetas, sin volverse infinita.
    """

    def test_un_aparato_de_veintisiete_tarjetas_cubre_su_arranque_medido(self):
        e = arranque.espera_de_arranque(27)
        # PVE corta su tarea a los `30 + 5·27` = 165 s: el primer sondeo tiene que llegar.
        self.assertGreaterEqual(e["tarea"] * 2, 30 + 5 * 27)
        # Y el arranque medido cuesta ~9 s por tarjeta —243 s—: los dos tramos lo cubren.
        self.assertGreaterEqual(e["tarea"] * 2 + e["invitado"] * 2, 9 * 27)
        # Con el tope de antes (120 s) esto no se cumplía, y de ahí el `apply` cortado.
        self.assertGreater(e["tarea"] * 2, 120)

    def test_un_invitado_pequeno_no_espera_menos_que_antes(self):
        # Un invitado de dos tarjetas conserva los topes que había: calcular no puede
        # convertir una espera suficiente en una que se agote antes.
        e = arranque.espera_de_arranque(2)
        self.assertGreaterEqual(e["tarea"], 60)
        self.assertGreaterEqual(e["invitado"], 15)

    def test_la_espera_siempre_tiene_tope(self):
        # Ni infinito ni negativo: el tope crece con el aparato y se acaba.
        for tarjetas in (0, 1, 5, 27, 31):
            with self.subTest(tarjetas=tarjetas):
                e = arranque.espera_de_arranque(tarjetas)
                self.assertGreater(e["tarea"], 0)
                self.assertGreater(e["invitado"], 0)
                self.assertLess(e["tarea"] * 2, 600)
                self.assertLess(e["invitado"] * 2, 300)
        # Más tarjetas, más espera: el tope no es el mismo número con otro nombre.
        self.assertGreater(arranque.espera_de_arranque(27)["tarea"],
                           arranque.espera_de_arranque(6)["tarea"])

    def test_un_numero_que_no_es_un_numero_no_revienta(self):
        # El paso de un invitado sin interfaces llega como 0, y un valor vacío no puede
        # tumbar el apply justo cuando se está esperando a que arranque.
        for valor in (0, None, ""):
            with self.subTest(valor=valor):
                self.assertGreaterEqual(arranque.espera_de_arranque(valor)["tarea"], 60)


class ElSaneadoDeUnError(unittest.TestCase):
    """El error se ve; la credencial, no."""

    SECRETOS = {
        "pve_token_secreto": "TOKEN-PVE-QUE-NO-SE-VE",
        "routeros_clave": "CLAVE-DEL-ROUTER-LARGA",
        "snmp_v3": {"clave_autenticacion": "AUTENTICACION-SECRETA", "usuario": "snmpu"},
        "credenciales": {"netxms": {"clave": "CLAVE-NETXMS"}},
        "pve_nodo": "10.30.0.1",
    }

    def test_un_mensaje_con_credenciales_las_tapa(self):
        texto = ("falló con TOKEN-PVE-QUE-NO-SE-VE y CLAVE-NETXMS; "
                 "la de SNMP era AUTENTICACION-SECRETA")
        s = fallos.saneado(texto, self.SECRETOS)
        self.assertNotIn("TOKEN-PVE-QUE-NO-SE-VE", s)
        self.assertNotIn("CLAVE-NETXMS", s)
        self.assertNotIn("AUTENTICACION-SECRETA", s)
        self.assertIn(fallos.OCULTO, s)
        # El motivo sigue estando: se tapa el valor, no el diagnóstico.
        self.assertIn("falló con", s)

    def test_lo_que_no_es_credencial_no_se_tapa(self):
        # La dirección del nodo y el usuario no son el secreto, y el diagnóstico los
        # necesita: taparlos convertiría el mensaje en otro mensaje inútil.
        s = fallos.saneado("no hay camino a 10.30.0.1 como snmpu", self.SECRETOS)
        self.assertIn("10.30.0.1", s)
        self.assertIn("snmpu", s)

    def test_un_mensaje_sin_secretos_sale_intacto(self):
        self.assertEqual(fallos.saneado("no contestó la ruta /rest/ip", self.SECRETOS),
                         "no contestó la ruta /rest/ip")

    def test_sin_secretos_o_con_texto_vacio_no_revienta(self):
        self.assertEqual(fallos.saneado("algo", None), "algo")
        self.assertEqual(fallos.saneado(None, {}), "")
        self.assertEqual(fallos.saneado("algo", {"clave": ""}), "algo")

    def test_la_forma_corta_de_credenciales_tambien_se_tapa(self):
        # `credenciales: {netxms: 'una-clave'}` guarda la clave bajo el nombre del
        # servicio, que no dice «clave»; si no se reconoce, el mensaje la deja a la vista.
        secretos = {
            "credenciales": {"netxms": "CLAVE-CORTA-DEL-SERVICIO",
                             "otro": {"usuario": "admin", "clave": "CLAVE-LARGA"}},
        }
        s = fallos.saneado("403 con CLAVE-CORTA-DEL-SERVICIO y CLAVE-LARGA para admin",
                           secretos)
        self.assertNotIn("CLAVE-CORTA-DEL-SERVICIO", s)
        self.assertNotIn("CLAVE-LARGA", s)
        # El usuario de la forma larga no es el secreto y el diagnóstico lo necesita.
        self.assertIn("admin", s)


class ElResumenDeUnBucleQueFalla(unittest.TestCase):
    """El rescate nombra el elemento que falló, con su estado, no «alguno falló»."""

    SECRETOS = {"routeros_clave": "CLAVE-DEL-ROUTER-LARGA"}

    def test_se_nombra_cada_elemento_fallido_con_su_estado_y_su_motivo(self):
        resultado = {
            "failed": True,
            "msg": "One or more items failed",
            "results": [
                {"failed": False, "status": 201, "ros_op": {"effect": "alta de usuario"}},
                {"failed": True, "status": 403, "ros_op": {"effect": "alta de usuario"},
                 "msg": "HTTP Error 403: Forbidden"},
                {"failed": True, "status": 500, "ros_op": {"effect": "comunidad SNMP"},
                 "msg": "HTTP Error 500: con CLAVE-DEL-ROUTER-LARGA"},
            ],
        }
        resumen = fallos.resumen_de_fallos(resultado, self.SECRETOS)
        # El estado de cada petición, que es lo que el nivel de arriba no tiene.
        self.assertIn("403", resumen)
        self.assertIn("500", resumen)
        self.assertIn("alta de usuario", resumen)
        self.assertIn("comunidad SNMP", resumen)
        self.assertNotIn("sin respuesta", resumen)
        self.assertNotIn("CLAVE-DEL-ROUTER-LARGA", resumen)
        self.assertIn(fallos.OCULTO, resumen)
        # El elemento que fue bien no se anuncia como fallo.
        self.assertEqual(resumen.count("alta de usuario"), 1)

    def test_un_fallo_sin_bucle_publica_su_mensaje_saneado(self):
        resultado = {"failed": True, "msg": "no tiene CLAVE-DEL-ROUTER-LARGA"}
        resumen = fallos.resumen_de_fallos(resultado, self.SECRETOS, "encender SNMP")
        self.assertIn("no tiene", resumen)
        self.assertNotIn("CLAVE-DEL-ROUTER-LARGA", resumen)

    def test_un_elemento_sin_estado_lo_dice_en_vez_de_inventarlo(self):
        resultado = {"results": [{"failed": True, "ros_op": {"effect": "borrado"}}]}
        resumen = fallos.resumen_de_fallos(resultado)
        self.assertIn("sin respuesta", resumen)


def _servidor(estado: dict):
    """Un hipervisor de mentira: la tarea caduca y el invitado dice lo que `estado` diga."""

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args):  # el ruido del servidor no es parte de la prueba
            pass

        def _json(self, cuerpo, codigo=200):
            datos = json.dumps(cuerpo).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def do_POST(self):
            ruta = urlparse(self.path).path
            if ruta.endswith("/status/start"):
                self._json({"data": "UPID:pve:00000000:00000000:00000000:"
                                    "qmstart:100:root@pam:"})
            elif ruta.endswith("/status/stop"):
                self._json({"data": "UPID:pve:00000000:00000000:00000000:"
                                    "qmstop:100:root@pam:"})
            else:
                self._json({}, 404)

        def do_PUT(self):
            ruta = urlparse(self.path).path
            # El cuerpo se guarda para poder comprobar QUÉ se escribe, no sólo que la
            # llamada salga: una tarjeta movida de puente es un `netN` en este cuerpo.
            largo = int(self.headers.get("Content-Length") or 0)
            cuerpo = self.rfile.read(largo).decode() if largo else ""
            estado.setdefault("cuerpos", []).append((ruta, cuerpo))
            if ruta.endswith("/config"):
                self._json({"data": None})
            else:
                self._json({}, 404)

        def do_GET(self):
            ruta = unquote(urlparse(self.path).path)
            if "/tasks/" in ruta and ruta.endswith("/status"):
                # Sólo el arranque caduca; parar termina bien, como en el hipervisor.
                caduca = "qmstart" in ruta
                self._json({"data": {"status": "stopped",
                                     "exitstatus": estado["exit"] if caduca else "OK"}})
            elif ruta.endswith("/status/current"):
                self._json({"data": {"status": estado["invitado"]}})
            else:
                self._json({}, 404)

    return Manejador


@unittest.skipUnless(ANSIBLE and OPENSSL,
                     "sin ansible-playbook/openssl no se puede ejecutar el motor de verdad")
class ElMotorContraUnHipervisorDeMentira(unittest.TestCase):
    """Las tareas de verdad, contra una API HTTPS que caduca el arranque a propósito."""

    @classmethod
    def setUpClass(cls):
        cls.carpeta = tempfile.TemporaryDirectory(prefix="netlabs-arranque-")
        base = pathlib.Path(cls.carpeta.name)
        cls.cert = base / "cert.pem"
        cls.clave = base / "clave.pem"
        subprocess.run(
            [OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-keyout", str(cls.clave), "-out", str(cls.cert),
             "-subj", "/CN=127.0.0.1"],
            check=True, capture_output=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls.carpeta.cleanup()

    def setUp(self):
        self.estado = {"exit": "got timeout", "invitado": "running"}
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _servidor(self.estado))
        contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contexto.load_cert_chain(self.cert, self.clave)
        self.servidor.socket = contexto.wrap_socket(self.servidor.socket,
                                                    server_side=True)
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)
        self.hilo.start()
        self.puerto = self.servidor.server_address[1]

    def tearDown(self):
        self.servidor.shutdown()
        self.servidor.server_close()
        self.hilo.join(timeout=5)

    def _jugar(self, tarea: str, variables: dict):
        return self._jugar_tareas([{"include_tasks": str(TAREAS / tarea)}], variables)

    def _jugar_tareas(self, tareas: list, variables: dict):
        play = [{
            "hosts": "localhost",
            "gather_facts": False,
            "vars": variables,
            "tasks": tareas,
        }]
        ruta = pathlib.Path(self.carpeta.name) / "play.yml"
        ruta.write_text(json.dumps(play))
        entorno = os.environ.copy()
        entorno["ANSIBLE_FILTER_PLUGINS"] = str(FILTROS)
        entorno["ANSIBLE_LOCALHOST_WARNING"] = "False"
        entorno["ANSIBLE_INVENTORY_UNPARSED_WARNING"] = "False"
        entorno["ANSIBLE_NOCOLOR"] = "1"
        proceso = subprocess.run(
            [ANSIBLE, "-i", "localhost,", "-c", "local", str(ruta)],
            capture_output=True, text=True, env=entorno, timeout=120,
        )
        return proceso.returncode, proceso.stdout + proceso.stderr

    def _variables_de_arranque(self):
        return {
            "env": {"proxmox": {"node": "pve", "verify_tls": False}},
            "secrets": {"pve_nodo": "127.0.0.1", "pve_puerto": str(self.puerto),
                        "pve_token_id": "prueba", "pve_token_secreto": "no-es-real"},
            "guest": {"name": "rte1", "vmid": 100, "guest": "qemu"},
            # Un solo intento: la prueba no espera los 30 s de una espera agotada.
            "pve_arranque_intentos": 1,
        }

    def test_un_arranque_lento_con_el_invitado_en_pie_sigue_y_avisa(self):
        codigo, salida = self._jugar("start_guest.yml", self._variables_de_arranque())
        self.assertEqual(codigo, 0, salida)
        # La tarea del hipervisor dijo que no, pero el invitado está en pie.
        self.assertIn("got timeout", salida)
        self.assertIn("AVISO", salida)
        self.assertIn("corriendo", salida)
        # Un solo aviso con nombre propio: no se duplica el invitado en el mensaje.
        self.assertEqual(salida.count("AVISO — arranque lento"), 1, salida)
        self.assertNotIn("rte1 (100) rte1 (100)", salida)

    def test_un_invitado_que_de_verdad_no_arranca_falla_con_el_motivo(self):
        self.estado["invitado"] = "stopped"
        codigo, salida = self._jugar("start_guest.yml", self._variables_de_arranque())
        self.assertNotEqual(codigo, 0, salida)
        self.assertIn("got timeout", salida)
        self.assertIn("stopped", salida)
        self.assertIn("NO está en pie", salida)
        # El fallo real, no el «timeout genérico» que se le achacaba al invitado.
        self.assertNotIn("Retries exceeded", salida)

    def test_cambiar_recursos_no_aborta_por_un_arranque_lento(self):
        # Un invitado en marcha se para, se le reescriben los recursos y se vuelve a
        # arrancar. Ese arranque es el mismo riesgo que el del plan: si la tarea caduca
        # con el invitado ya en pie, se avisa y se sigue; antes abortaba el apply.
        variables = self._variables_de_arranque()
        # Los datos del invitado NO se pasan desde el play: los pone `guest_set` para
        # que el veredicto mire al invitado correcto.
        variables.pop("guest")
        variables["cambio"] = {"name": "rte1", "vmid": 100, "type": "qemu",
                               "cores": 2, "memory": 1024}
        codigo, salida = self._jugar("guest_set.yml", variables)
        self.assertEqual(codigo, 0, salida)
        self.assertIn("AVISO — arranque lento", salida)
        self.assertIn("corriendo", salida)

    def test_cambiar_de_puente_escribe_la_tarjeta_y_no_rehace_el_invitado(self):
        """Un cable renombrado llega al config como `netN`, sin pasar por `destroy`.

        Demuestra que `guest_set` escribe la MISMA tarjeta —índice y MAC— con el puente
        nuevo, junto a los recursos, en una sola escritura y sin retirar el invitado: el
        disco y lo que tiene dentro no se tocan. Era el agujero del renombrado, que
        mandaba el invitado a `guest_recreate` y lo borraba con `purge=1`.
        """
        variables = self._variables_de_arranque()
        variables.pop("guest")
        tarjeta = "virtio=BC:24:11:00:00:02,bridge=f_swc3s1_rte1s1"
        variables["cambio"] = {"name": "rte1", "vmid": 100, "type": "qemu",
                               "cores": 2, "memory": 1024, "redes": {"net2": tarjeta}}
        codigo, salida = self._jugar("guest_set.yml", variables)
        self.assertEqual(codigo, 0, salida)
        self.assertIn("mover a puente nuevo 1 tarjeta(s)", salida)
        cuerpo = next(json.loads(texto) for ruta, texto in self.estado["cuerpos"]
                      if ruta.endswith("/config"))
        self.assertEqual(cuerpo["net2"], tarjeta)
        self.assertEqual(cuerpo["cores"], 2)
        self.assertEqual(cuerpo["memory"], 1024)

    def test_el_tope_del_sondeo_sale_del_aparato_y_no_se_queda_pegado(self):
        """La espera de un arranque se deriva de sus tarjetas, y no contamina la siguiente.

        Demuestra dos cosas que la constante no distinguía: un switch de veintisiete
        tarjetas espera mucho más que los 120 s de antes —su tarea de arranque tarda más
        que eso en cerrarse—, y el tope largo no se queda pegado a la espera de una tarea
        que no es un arranque, que volvería a esperar minutos por nada.
        """
        variables = self._variables_de_arranque()
        variables["tarjetas"] = 27
        tareas = [
            {"include_tasks": str(TAREAS / "wait_task.yml"),
             "vars": {"upid": "UPID:pve:00000000:00000000:00000000:qmstart:100:root@pam:",
                      "pve_do": "arrancar swc1 (100)", "pve_arranque": True}},
            {"ansible.builtin.debug": {"var": "pve_espera_arranque"}},
            {"include_tasks": str(TAREAS / "wait_task.yml"),
             "vars": {"upid": "UPID:pve:00000000:00000000:00000000:nodo:100:root@pam:",
                      "pve_do": "aplicar las redes del nodo", "pve_tarea_intentos": 1}},
            {"ansible.builtin.debug": {"var": "pve_espera_arranque"}},
        ]
        codigo, salida = self._jugar_tareas(tareas, variables)
        self.assertEqual(codigo, 0, salida)
        # 27 tarjetas: 137 sondeos de 2 s cubren la tarea de PVE y 54 más el margen del
        # invitado. Ninguno de los dos es el 60 fijo de antes.
        self.assertIn("\"tarea\": 137", salida)
        self.assertIn("\"invitado\": 54", salida)
        # Y después de una espera que no es un arranque, el hecho queda vacío: el tope
        # del switch no se aplica a la red del nodo.
        self.assertIn("\"pve_espera_arranque\": {}", salida)

    def test_un_error_con_no_log_se_ve_y_no_lleva_la_credencial(self):
        # `ros.yml` resuelve la clave del router en un paso con `no_log`. Un nombre que
        # no existe hace fallar ese paso; el mensaje trae el nombre declarado, que aquí
        # es la propia clave, para demostrar que el saneado la tapa.
        secreto = "CLAVE-QUE-NO-DEBE-SALIR"
        variables = {
            "secrets": {"routeros_clave": secreto},
            "router": {"name": "rte1", "vmid": 100,
                       "configure": {"users": [{"password_from": "secrets." + secreto}]}},
        }
        codigo, salida = self._jugar("ros.yml", variables)
        self.assertNotEqual(codigo, 0, salida)
        # El motivo se ve en el mensaje del rescate (antes sólo se veía el fatal
        # censurado). Se mira ESA línea, no todo el informe: ansible-core reciente
        # imprime además su propio bloque de error de plantilla antes del rescate.
        fatales = [linea for linea in salida.splitlines() if linea.startswith("fatal:")]
        self.assertTrue(fatales, salida)
        mensaje = fatales[-1]
        self.assertIn("no tiene", mensaje, salida)
        # Y la credencial no aparece en el mensaje que publica el motor: sale saneada.
        self.assertNotIn(secreto, mensaje, salida)
        self.assertIn(fallos.OCULTO, mensaje, salida)


if __name__ == "__main__":
    unittest.main(verbosity=2)
