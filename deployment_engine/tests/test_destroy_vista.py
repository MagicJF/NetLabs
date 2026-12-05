# PROPÓSITO:   las pruebas del destroy de la vista, con dientes. Cubren los tres fallos
#              medidos en vivo al destruir `g_bocas_del_aparato`:
#              1) el destroy retiraba equipos y mapa, pero NO las subredes que la vista
#                 creó al aprender las direcciones del laboratorio;
#              2) la aserción final sólo miraba equipos y mapa, así que declaró limpio un
#                 destroy que dejó vivas `10.71.1.0/24` (id 849) y `10.71.2.0/24` (id 853);
#              3) un worktree sin `secrets.yml` fallaba de forma opaca.
# INVARIANTES: la prueba clave es que la aserción FALLA si una subred sobrevive: si se
#              debilita `netxms_vestigios` para que no mire subredes, estas pruebas se
#              ponen rojas. La puerta de `secrets.yml` se ejecuta de verdad con
#              `ansible-playbook` en un árbol temporal sin el fichero; si no hay Ansible,
#              se salta y se dice.
# VER:         deployment_engine/tasks/netxms_retirar.yml, tasks/netxms.yml,
#              tasks/puerta_de_secrets.yml, playbooks/destroy.yml,
#              tools/converge.py (netxms_subredes_de, netxms_subredes_ops,
#              netxms_subredes_borrar_ops, netxms_vestigios)

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
MOTOR = RAIZ / "deployment_engine"
TAREAS = MOTOR / "tasks"
sys.path.insert(0, str(MOTOR / "tools"))

import converge  # noqa: E402

ANSIBLE = shutil.which("ansible-playbook")

API = "http://127.0.0.1:8000/v1"
LAB = "g_bocas_del_aparato"
ESPACIOS = ["10.71.0.0/16"]


def subred(id_objeto, cidr, comentario=None, prefijo=True, clase="Subnet"):
    """Una subred como la devuelve la vista: clase, nombre y red en `ipAddress`."""
    direccion, _, largo = cidr.partition("/")
    ficha = {"id": id_objeto, "class": clase, "name": cidr, "comments": comentario}
    if prefijo:
        ficha["ipAddress"] = {"family": 2, "address": direccion, "prefixLength": int(largo)}
    return ficha


class LasSubredesDeLaVista(unittest.TestCase):
    """La subred la crea la vista; el motor la marca y la retira."""

    def test_una_vista_de_mentira_con_una_subred_del_laboratorio_la_retira(self):
        """El caso medido: `10.71.1.0/24` (id 849) sin marca, dentro del espacio."""
        vista = [subred(849, "10.71.1.0/24")]
        plan = converge.netxms_subredes_borrar_ops(vista, ESPACIOS, LAB, API)
        self.assertEqual([s["id"] for s in plan["suyos"]], [849])
        self.assertEqual(len(plan["ops"]), 1)
        self.assertIn("DELETE", plan["ops"][0]["cmd"][2])
        self.assertIn("/objects/849", plan["ops"][0]["cmd"][2])
        self.assertIn("10.71.1.0/24", plan["ops"][0]["effect"])

    def test_una_subred_del_laboratorio_sin_marca_se_marca_sin_borrar_lo_que_dice(self):
        vista = [subred(853, "10.71.2.0/24", comentario="revisar el lunes")]
        plan = converge.netxms_subredes_ops(vista, ESPACIOS, LAB, API)
        self.assertEqual(len(plan["ops"]), 1)
        cuerpo = json.loads(plan["ops"][0]["cuerpo"])
        # La nota de una persona se conserva; la marca se añade.
        self.assertEqual(cuerpo["comments"], f"revisar el lunes netlabs lab={LAB}")
        self.assertIn("PATCH", plan["ops"][0]["cmd"][2])
        self.assertIn("/objects/853", plan["ops"][0]["cmd"][2])

    def test_una_subred_ya_marcada_no_se_vuelve_a_marcar(self):
        vista = [subred(849, "10.71.1.0/24", comentario=f"netlabs lab={LAB}")]
        self.assertEqual(converge.netxms_subredes_ops(vista, ESPACIOS, LAB, API)["ops"], [])

    def test_se_reconoce_la_red_por_su_nombre_aunque_falte_ip_address(self):
        """El dato medido es `ipAddress`, pero el nombre también lleva el CIDR."""
        vista = [subred(849, "10.71.1.0/24", prefijo=False)]
        self.assertEqual([s["id"] for s in
                          converge.netxms_subredes_de(vista, ESPACIOS, LAB)["suyos"]], [849])

    def test_una_subred_de_un_espacio_ajeno_no_se_toca(self):
        """La red de gestión (10.30.0.0/16) y la salida (172.30.0.0/16) no son del lab."""
        vista = [subred(103, "10.30.0.0/16"), subred(802, "172.30.10.0/24")]
        plan = converge.netxms_subredes_borrar_ops(vista, ESPACIOS, LAB, API)
        self.assertEqual(plan["suyos"], [])
        self.assertEqual(plan["ops"], [])
        self.assertEqual(converge.netxms_subredes_ops(vista, ESPACIOS, LAB, API)["ops"], [])

    def test_una_subred_con_la_marca_de_otro_laboratorio_no_se_borra(self):
        """Compartir espacio no demuestra propiedad: manda la marca del otro."""
        vista = [subred(900, "10.71.9.0/24", comentario="netlabs lab=otro_lab")]
        plan = converge.netxms_subredes_borrar_ops(vista, ESPACIOS, LAB, API)
        self.assertEqual(plan["suyos"], [])
        self.assertEqual(plan["ops"], [])
        self.assertEqual([s["id"] for s in plan["ajenas"]], [900])
        self.assertIn("otro_lab", plan["ajenas"][0]["motivo"])

    def test_una_subred_marcada_se_retira_aunque_su_red_no_se_pueda_leer(self):
        """La marca manda: si consta que es nuestra, la red ilegible no la salva.

        Dejar de contarla sería volver a la aserción que mentía: una `Subnet` con
        nuestra marca y sin `ipAddress` legible seguiría viva y el destroy diría «limpio».
        """
        vista = [{"id": 950, "class": "Subnet", "name": "red-rara",
                  "comments": f"netlabs lab={LAB}"}]
        plan = converge.netxms_subredes_borrar_ops(vista, [], LAB, API)
        self.assertEqual([s["id"] for s in plan["suyos"]], [950])
        self.assertEqual(len(plan["ops"]), 1)
        self.assertEqual([(v["tipo"], v["id"]) for v in
                          converge.netxms_vestigios({}, vista, {"id": 0}, LAB, [], [])],
                         [("subred", 950)])

    def test_una_subred_sin_marca_y_sin_red_legible_no_se_toca(self):
        vista = [{"id": 951, "class": "Subnet", "name": "red-rara", "comments": None}]
        self.assertEqual(converge.netxms_subredes_de(vista, ESPACIOS, LAB)["suyos"], [])

    def test_una_subred_que_no_es_subred_no_cuenta(self):
        vista = [subred(7, "10.71.1.0/24", clase="Node")]
        self.assertEqual(converge.netxms_subredes_de(vista, ESPACIOS, LAB)["suyos"], [])

    def test_el_censo_de_subredes_pregunta_solo_por_subredes(self):
        self.assertEqual(json.loads(converge.netxms_subredes_cuerpo()), {"class": ["Subnet"]})


class LaAserccionDelDestroy(unittest.TestCase):
    """La cuenta final es ancha: si sobrevive cualquier objeto, no hay verde."""

    NODO = {"id": 1, "name": "rte1", "ipAddress": {"address": "10.71.1.1"},
            "comments": f"netlabs lab={LAB} role=rte1"}
    MAPA = {"id": 11, "nombre": LAB}

    def vestigios(self, subredes, nodos=(), mapa=None):
        return converge.netxms_vestigios(list(nodos), subredes, mapa or {"id": 0},
                                         LAB, ["rte1"], ESPACIOS)

    def test_una_subred_que_sobrevive_hace_fallar_la_aserccion(self):
        """Ésta es la prueba que muerde: revertir la mirada a subredes la pone roja."""
        quedan = self.vestigios([subred(849, "10.71.1.0/24")])
        self.assertEqual(len(quedan), 1)
        self.assertEqual(quedan[0]["tipo"], "subred")
        self.assertEqual(quedan[0]["id"], 849)
        self.assertIn("10.71.1.0/24", quedan[0]["nombre"])
        self.assertIn("espacio de direcciones", quedan[0]["motivo"])

    def test_una_subred_marcada_que_sobrevive_tambien_falla(self):
        quedan = self.vestigios([
            subred(853, "10.71.2.0/24", comentario=f"netlabs lab={LAB}")])
        self.assertEqual([(v["tipo"], v["id"]) for v in quedan], [("subred", 853)])

    def test_un_equipo_o_un_mapa_que_sobreviven_tambien_fallan(self):
        quedan = self.vestigios([], nodos=[self.NODO], mapa=self.MAPA)
        self.assertEqual({v["tipo"] for v in quedan}, {"equipo", "mapa"})

    def test_una_vista_limpia_no_deja_vestigios(self):
        """Sin esto, la aserción podría fallar siempre y pasar por «estricta»."""
        self.assertEqual(self.vestigios([]), [])
        # Una subred ajena, en un espacio que no es del laboratorio, no es un vestigio.
        self.assertEqual(self.vestigios([subred(103, "10.30.0.0/16")]), [])

    def test_una_subred_ajena_en_el_espacio_del_laboratorio_tambien_se_dice(self):
        """No se borra, pero el destroy no se declara limpio con ella dentro."""
        quedan = self.vestigios([
            subred(900, "10.71.9.0/24", comentario="netlabs lab=otro_lab")])
        self.assertEqual(len(quedan), 1)
        self.assertIn("marca de otro_lab", quedan[0]["motivo"])

    def test_el_mensaje_dice_que_y_con_que_numero(self):
        """El requisito es que el fallo sea legible: qué sobrevive y con qué id."""
        quedan = self.vestigios([subred(849, "10.71.1.0/24")])
        texto = ", ".join(f"{v['tipo']} {v['nombre']} (id {v['id']})" for v in quedan)
        self.assertEqual(texto, "subred 10.71.1.0/24 (id 849)")


@unittest.skipUnless(ANSIBLE, "sin ansible-playbook no se puede ejecutar la puerta")
class LaPuertaDeSecrets(unittest.TestCase):
    """Un worktree sin `secrets.yml` se para con un mensaje que dice qué hacer."""

    PLAYBOOK = """\
- name: prueba de la puerta
  hosts: localhost
  connection: local
  gather_facts: false
  vars:
    raiz: "{{ playbook_dir | dirname | dirname }}"
  tasks:
    - include_tasks: ../tasks/puerta_de_secrets.yml
"""

    def ejecutar(self, secrets: str = "fichero"):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = pathlib.Path(tmp)
            (raiz / "deployment_engine" / "playbooks").mkdir(parents=True)
            (raiz / "deployment_engine" / "tasks").mkdir(parents=True)
            (raiz / "deployment_engine" / "playbooks" / "prueba.yml").write_text(
                self.PLAYBOOK, encoding="utf-8")
            shutil.copy(TAREAS / "puerta_de_secrets.yml",
                        raiz / "deployment_engine" / "tasks" / "puerta_de_secrets.yml")
            if secrets == "fichero":
                (raiz / "secrets.yml").write_text("{}\n", encoding="utf-8")
            elif secrets == "enlace":
                # Un enlace al fichero compartido: `secrets.yml` no viaja con git, así que
                # compartirlo entre el checkout principal y un worktree es la forma normal.
                compartido = raiz / "secretos-del-sitio.yml"
                compartido.write_text("{}\n", encoding="utf-8")
                (raiz / "secrets.yml").symlink_to(compartido.name)
            return subprocess.run(
                [ANSIBLE, "-i", "localhost,", "deployment_engine/playbooks/prueba.yml"],
                cwd=raiz, capture_output=True, text=True, timeout=120)

    def test_sin_secrets_el_motor_dice_que_falta_y_de_donde_copiarlo(self):
        r = self.ejecutar(secrets="nada")
        salida = r.stdout + r.stderr
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("secrets.yml", salida)
        self.assertIn("copia", salida.lower())
        self.assertIn("<checkout-principal>", salida)

    def test_con_secrets_la_puerta_pasa(self):
        r = self.ejecutar(secrets="fichero")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_con_secrets_enlazado_la_puerta_pasa(self):
        """Un `secrets.yml` que es un enlace a un fichero regular se lee como cualquier otro.

        Demuestra que la puerta habla del fichero y no del enlace: `stat` sin `follow`
        describía el enlace, `isreg` salía falso y el motor se paraba en los cuatro libros
        aunque el destino se pudiera leer.
        """
        r = self.ejecutar(secrets="enlace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class LosAvisosDeAnsible(unittest.TestCase):
    """El `name` de un `include_tasks` dentro de un `loop` no se templa con `item`."""

    def test_destroy_no_templa_el_nombre_de_la_tarea_con_el_elemento_del_bucle(self):
        """Medido: `name: ... {{ item.name }}` avisa `'item' is undefined` en cada vuelta.

        Los bucles funcionaban, pero el aviso tapaba errores de verdad. El nombre de la
        tarea es estático y el elemento se muestra en `loop_control.label`.
        """
        lineas = (MOTOR / "playbooks" / "destroy.yml").read_text(encoding="utf-8").splitlines()
        culpables = [n for n, linea in enumerate(lineas, 1)
                     if linea.lstrip().startswith("- name:")
                     and "{{ item" in linea]
        self.assertEqual(culpables, [], f"names templados con item en destroy.yml: {culpables}")


class ElCensoTomaLaMarcaDeLaFicha(unittest.TestCase):
    """El censo no trae el comentario; la marca se lee de la ficha.

    Medido en la 7.0.4: `POST /objects/search` devuelve `comments: null` aunque la marca
    esté puesta, y `GET /objects/{id}` —la ficha— la devuelve. Leer la marca del censo
    hacía que el `apply` marcara las mismas siete subredes en cada pasada y que el
    `destroy` no viera la marca de otro laboratorio.
    """

    def test_una_subred_marcada_que_el_censo_da_sin_comentario_no_se_vuelve_a_marcar(self):
        censo = [subred(970, "10.71.0.0/28")]                       # comments: null
        fichas = [subred(970, "10.71.0.0/28", comentario=f"netlabs lab={LAB}")]
        leidas = converge.netxms_subredes_con_fichas(censo, fichas)
        self.assertEqual(leidas[0]["comments"], f"netlabs lab={LAB}")
        self.assertEqual(converge.netxms_subredes_ops(leidas, ESPACIOS, LAB, API)["ops"], [])

    def test_la_marca_de_otro_se_ve_aunque_el_censo_no_la_traiga(self):
        censo = [subred(900, "10.71.9.0/24")]
        fichas = [subred(900, "10.71.9.0/24", comentario="netlabs lab=otro_lab")]
        plan = converge.netxms_subredes_borrar_ops(
            converge.netxms_subredes_con_fichas(censo, fichas), ESPACIOS, LAB, API)
        self.assertEqual(plan["ops"], [])
        self.assertEqual([s["id"] for s in plan["ajenas"]], [900])

    def test_una_subred_sin_ficha_se_queda_como_la_dejó_el_censo(self):
        censo = [subred(970, "10.71.0.0/28")]
        self.assertIsNone(converge.netxms_subredes_con_fichas(censo, [])[0]["comments"])
        self.assertIsNone(converge.netxms_subredes_con_fichas(censo, None)[0]["comments"])

    def test_la_ficha_de_otro_objeto_no_pisa_la_subred(self):
        censo = [subred(970, "10.71.0.0/28")]
        fichas = [subred(971, "10.71.1.0/24", comentario="netlabs lab=otro_lab")]
        self.assertIsNone(converge.netxms_subredes_con_fichas(censo, fichas)[0]["comments"])

    def test_el_apply_y_el_destroy_leen_la_marca_de_la_ficha(self):
        """Las tres lecturas del censo pasan por el mismo fichero de tareas."""
        for fichero in ("netxms.yml", "netxms_retirar.yml"):
            texto = (TAREAS / fichero).read_text(encoding="utf-8")
            self.assertNotIn("netlabs_netxms_subredes_cmd", texto, fichero)
            self.assertIn("netxms_subredes_censo.yml", texto, fichero)


class LasLecturasDeFichasSeCallanSiempre(unittest.TestCase):
    """La ficha de un equipo trae su clave, y la lectura puede abarcar el censo entero.

    `log_sin_censura` levanta el silencio de lo que un laboratorio escribe, no el de las
    claves que la vista guarda de los demás. Callar sólo el `set_fact` dejaba la salida
    del `command` de la puerta —con las fichas enteras— en el informe detallado.
    """

    def tareas_de(self, fichero):
        """Todas las tareas del fichero, también las que van dentro de un `block`."""
        salida = []

        def recorrer(lista):
            for tarea in lista or []:
                salida.append(tarea)
                recorrer(tarea.get("block"))
                recorrer(tarea.get("rescue"))

        recorrer(yaml.safe_load((TAREAS / fichero).read_text(encoding="utf-8")))
        return salida

    def test_la_relectura_del_destroy_se_calla_siempre(self):
        # La relectura vive en `netxms_vestigios.yml`, que es lo que repite el destroy
        # hasta que la vista deja de acordarse de lo borrado.
        relectura = [t for t in self.tareas_de("netxms_vestigios.yml")
                     if "netxms_fichas_tras" in (t.get("ansible.builtin.set_fact") or {})]
        self.assertEqual(1, len(relectura), "el destroy no relee las fichas: la prueba no prueba nada")
        self.assertIs(True, relectura[0].get("no_log"),
                      "la relectura de fichas se imprime si el log va sin censura")

    def test_el_destroy_relee_hasta_que_la_vista_deja_de_acordarse(self):
        """El API contesta el borrado antes de olvidarlo: una sola lectura miente.

        Medido: 24 equipos, 7 subredes y el mapa retirados, y la relectura inmediata
        devolvía los 30 objetos; minutos después, esos números contestaban 404. La
        lectura va en un bucle acotado (`netxms_relectura_pasadas`) y el corte —no
        releer ni esperar cuando ya no queda nada— vive dentro de la pasada, porque en
        un `loop` el `when` del que incluye se resuelve para todas las vueltas antes de
        ejecutar lo incluido.
        """
        bucles = [t for t in self.tareas_de("netxms_retirar.yml")
                  if (t.get("include_tasks") or "").endswith("netxms_vestigios.yml")]
        self.assertEqual(1, len(bucles), "el destroy no relee la vista tras la retirada")
        self.assertIn("netxms_relectura_pasadas", str(bucles[0].get("loop")),
                      "la relectura no tiene tope: se lee una vez o para siempre")

        pasadas = [t for t in self.tareas_de("netxms_vestigios.yml") if t.get("block")]
        self.assertEqual(1, len(pasadas), "la relectura no va en una pasada con corte")
        self.assertIn("netxms_vestigios", str(pasadas[0].get("when")),
                      "la pasada no se salta cuando la vista ya está limpia")
        esperas = [t for t in pasadas[0]["block"] if (t.get("ansible.builtin.pause") or {})]
        self.assertEqual(1, len(esperas), "no hay espera acotada entre relecturas")

    def test_la_puerta_de_la_tanda_se_calla_aunque_el_log_vaya_sin_censura(self):
        tandas = self.tareas_de("netxms_fichas_tanda.yml")
        lecturas = [t for t in tandas if t.get("include_tasks") == "interior_ssh.yml"]
        self.assertEqual(1, len(lecturas))
        self.assertIs(True, lecturas[0]["vars"].get("interior_calla_siempre"),
                      "la puerta imprime la respuesta con las fichas que ha leído")
        reuniones = [t for t in tandas
                     if "netxms_fichas_detalle" in (t.get("ansible.builtin.set_fact") or {})]
        self.assertTrue(reuniones, "no hay tarea que reúna las fichas")
        for tarea in reuniones:
            self.assertIs(True, tarea.get("no_log"),
                          f"«{tarea.get('name')}» imprime las fichas que ha leído")


if __name__ == "__main__":
    unittest.main()
