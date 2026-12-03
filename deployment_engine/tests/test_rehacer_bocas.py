# PROPÓSITO:   que la recreación de un aparato se pare en cuanto la decisión deja de ser
#              «rehacer». YAML es el código del motor: con `loop`, Ansible programa las tres
#              vueltas del `include_tasks` antes de ejecutar ninguna (medido con Ansible 2.22),
#              así que un `when` sólo en ros.yml no cancela las que quedan, y la última vuelve
#              a destruir un aparato que la primera ya había dejado bien.
# INVARIANTES: la prueba lee el fichero de verdad —no una copia— y comprueba que la decisión
#              se vuelve a mirar DENTRO del bloque y antes de retirar el invitado. Ninguna
#              prueba toca la API ni el hipervisor; corre con PyYAML y unittest.
# VER:         deployment_engine/tasks/rehacer_bocas.yml, tasks/ros.yml; AGENTS.md §5

import pathlib
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
TAREAS = RAIZ / "deployment_engine" / "tasks"


class LaPuertaDeLaRecreacion(unittest.TestCase):
    """La decisión se mira en cada tarea del rehacer, no una vez al programar el bucle."""

    def test_la_decision_se_mira_dentro_del_bloque_y_antes_de_retirar(self):
        """Si el `when` volviera al include, las tres vueltas quedan programadas.

        Demuestra que la puerta vive en `rehacer_bocas.yml`: el primer nodo es un bloque con
        `when: ros_remedio.accion == 'rehacer'`, y la retirada del invitado está dentro, de
        modo que no hay ninguna tarea capaz de destruir antes de volver a mirar la decisión.
        """
        tareas = yaml.safe_load(
            (TAREAS / "rehacer_bocas.yml").read_text(encoding="utf-8"))
        self.assertIsInstance(tareas, list)
        primera = tareas[0]
        self.assertIn("block", primera)
        self.assertEqual(primera.get("when"), "ros_remedio.accion == 'rehacer'")
        dentro = [t for t in primera["block"] if isinstance(t, dict)]
        self.assertIn("destroy_guest.yml",
                      [t.get("include_tasks") for t in dentro])
