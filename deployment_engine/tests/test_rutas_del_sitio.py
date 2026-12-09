# PROPÓSITO:   las pruebas de la tabla de rutas del sitio: qué laboratorio pide ruta y
#              cuál no, sin hipervisor. Un reinicio del invitado de gestión se lleva las
#              rutas; esto fija que reponerlas es sumar los que existen, y nada más.
# INVARIANTES: ninguna prueba habla con la API; corren con la biblioteca estándar.
# VER:         deployment_engine/tools/identity.py (rutas_suma), tasks/rutas_del_sitio.yml

import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import converge  # noqa: E402
import identity  # noqa: E402
from test_identity import entorno, laboratorio, mundo  # noqa: E402


class LaTablaDelSitio(unittest.TestCase):
    def test_un_laboratorio_que_no_existe_no_pide_ruta(self):
        # El mundo no tiene invitados con su pool: no está desplegado. Un laboratorio
        # que ya no está no manda sobre la tabla —ni ruta, ni espacio.
        tabla = identity.rutas_suma({}, mundo(), entorno(), laboratorio())
        self.assertEqual(tabla, {"rutas": [], "espacios": []})

    def test_un_laboratorio_desplegado_pide_su_ruta_y_su_espacio(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        invitados = [{"vmid": n["vmid"], "name": n["name"], "type": "qemu",
                      "pool": plan["pool"]} for n in plan["nodes"]]
        tabla = identity.rutas_suma({}, mundo(invitados=invitados), entorno(), laboratorio())
        self.assertEqual([r["space"] for r in tabla["rutas"]],
                         [r["space"] for r in plan["rutas"]])
        self.assertEqual(sorted(tabla["espacios"]), sorted(laboratorio()["address_spaces"]))

    def test_dos_laboratorios_suman_y_no_se_pisan(self):
        uno, otro = laboratorio("b_router_dos_puestos"), laboratorio("c_enrutar_y_conmutar")
        # Los dos desplegados, cada uno en su pool, con los vmids que ya tienen.
        invitados = []
        for nombre in ("b_router_dos_puestos", "c_enrutar_y_conmutar"):
            lab = laboratorio(nombre)
            for nodo in lab["nodes"]:
                invitados.append({"vmid": 100 + len(invitados), "name": nodo["role"],
                                  "type": "qemu", "pool": nombre})
        tabla = identity.rutas_suma({}, mundo(invitados=invitados), entorno(), uno)
        tabla = identity.rutas_suma(tabla, mundo(invitados=invitados), entorno(), otro)
        espacios = [r["space"] for r in tabla["rutas"]]
        self.assertEqual(len(espacios), len(set(espacios)))
        self.assertTrue(set(uno["address_spaces"]) <= set(tabla["espacios"]))
        self.assertTrue(set(otro["address_spaces"]) <= set(tabla["espacios"]))

    def test_sumar_dos_veces_el_mismo_laboratorio_no_duplica(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        invitados = [{"vmid": n["vmid"], "name": n["name"], "type": "qemu",
                      "pool": plan["pool"]} for n in plan["nodes"]]
        tabla = identity.rutas_suma({}, mundo(invitados=invitados), entorno(), laboratorio())
        otra = identity.rutas_suma(tabla, mundo(invitados=invitados), entorno(), laboratorio())
        self.assertEqual(otra, tabla)

    def test_un_laboratorio_sin_nombre_es_un_fallo_y_no_una_tabla_vacia(self):
        with self.assertRaisesRegex(identity.LabError, "nombre"):
            identity.rutas_suma({}, mundo(), entorno(), {"nodes": []})


class LasRutasQueSeReponen(unittest.TestCase):
    """Lo que la tarea escribe: la diferencia entre la tabla y lo que el invitado tiene."""

    def test_una_ruta_que_falta_se_pone_con_su_salto(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        invitados = [{"vmid": n["vmid"], "name": n["name"], "type": "qemu",
                      "pool": plan["pool"]} for n in plan["nodes"]]
        tabla = identity.rutas_suma({}, mundo(invitados=invitados), entorno(), laboratorio())
        ops = converge.rutas_ops([], tabla["rutas"], tabla["espacios"])
        self.assertEqual(len(ops), 1)
        # El salto se escribe a mano: es la dirección que la gestión del sitio deriva
        # del primer vmid libre (100) en 10.30.0.0/16. Tomarla de `tabla` sería
        # comparar el cálculo consigo mismo y la prueba seguiría verde con un salto
        # equivocado.
        self.assertIn("ip route add 10.44.0.0/16 via 10.30.0.101", ops[0]["cmd"][2])

    def test_reponer_rutas_no_necesita_un_vmid_libre(self):
        # rte1 ya vive y wsp1 sigue declarado sin desplegar. Con el rango de vmids
        # lleno, pedirle una identidad al plan tumbaba `apply --site` antes de reponer
        # una sola ruta; reponer no despliega a nadie.
        lab = laboratorio()
        env = dict(entorno())
        env["vmids"] = dict(env["vmids"], min=100, max=100)
        invitados = [{"vmid": 100, "name": "rte1", "type": "qemu", "pool": lab["lab"]}]
        tabla = identity.rutas_suma({}, mundo(invitados=invitados), env, lab)
        self.assertEqual([r["space"] for r in tabla["rutas"]], ["10.44.0.0/16"])

    def test_el_salto_es_un_router_que_existe_y_no_uno_que_el_plan_crearia(self):
        # rta1 se declara antes que rta2, pero no está desplegado: no contesta, así que
        # no puede ser el salto. El que existe es rta2, y su dirección de gestión sale
        # de su vmid (100), no de uno que el plan reservaría para rta1.
        lab = laboratorio("e_tres_routers")
        invitados = [{"vmid": 100, "name": "rta2", "type": "qemu", "pool": lab["lab"]}]
        tabla = identity.rutas_suma({}, mundo(invitados=invitados), entorno(), lab)
        self.assertEqual([(r["role"], r["via"]) for r in tabla["rutas"]],
                         [("rta2", "10.30.0.101")])

    def test_con_las_rutas_puestas_no_se_escribe_nada(self):
        plan = identity.plan(mundo(), laboratorio(), entorno())
        invitados = [{"vmid": n["vmid"], "name": n["name"], "type": "qemu",
                      "pool": plan["pool"]} for n in plan["nodes"]]
        tabla = identity.rutas_suma({}, mundo(invitados=invitados), entorno(), laboratorio())
        actuales = [{"dst": r["space"], "gateway": r["via"]} for r in tabla["rutas"]]
        self.assertEqual(converge.rutas_ops(actuales, tabla["rutas"], tabla["espacios"]), [])


if __name__ == "__main__":
    unittest.main()
