"""La unidad del nodo cambia sus cadenas sin dejar de filtrar en ningún momento.

El hallazgo que esto cierra: vaciar la cadena activa y rellenarla en el sitio deja al nodo
sin filtro entre las dos órdenes, y con `MASQUERADE` puesto eso es la salida del
laboratorio entrando en la casa. Y no es un parpadeo inocuo: lo que se cuele en el hueco
sigue pasando después, porque `ESTABLISHED,RELATED` se acepta antes de mirar el destino.

La prueba no ejerce iptables —no hay kernel del que fiarse en CI—, sino la unidad que el
guion genera: dónde pone cada orden y en qué orden. Es ahí donde vive la propiedad.
"""

from __future__ import annotations

import pathlib
import shlex
import subprocess
import tempfile
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
GUION = RAIZ / "deployment_engine" / "instalacion" / "prepara-nodo.sh"

CADENAS = ("NETLABS-NAT", "NETLABS-FWD", "NETLABS-IN")
ENGANCHES = {"NETLABS-NAT": "POSTROUTING", "NETLABS-FWD": "FORWARD", "NETLABS-IN": "INPUT"}


class CambioDeReglasDelNodo(unittest.TestCase):
    """Demuestra que la cadena que filtra nunca se vacía y que el salto nuevo sólo entra
    cuando la cadena nueva ya tiene sus reglas."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporal = tempfile.TemporaryDirectory()
        base = pathlib.Path(cls.temporal.name)
        lineas = GUION.read_text().splitlines()
        # Sólo el trozo que escribe la unidad: lo que sigue baja imágenes y no hace falta
        # para saber cómo se sustituyen las reglas. Se corta en el cierre del heredoc.
        corte = lineas.index("EOF") + 1
        genera = base / "genera.sh"
        genera.write_text(
            "\n".join(lineas[:corte]).replace(
                "UNIDAD=/etc/systemd/system/netlabs-nat.service",
                f"UNIDAD={base / 'unidad.service'}",
            )
        )
        # El guion exige root y un nodo Proxmox porque es donde se ejecuta de verdad; aquí
        # se le dan esas respuestas para llegar a la generación.
        bin_dir = base / "bin"
        bin_dir.mkdir()
        for nombre, salida in (("id", "0"), ("pveversion", "pve-manager/9.0"), ("systemctl", "")):
            fichero = bin_dir / nombre
            fichero.write_text(f"#!/bin/sh\necho '{salida}'\n")
            fichero.chmod(0o755)
        entorno = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(base)}
        subprocess.run(
            ["bash", str(genera), "--cidr", "10.30.0.0/16", "--cidr", "172.30.0.0/16",
             "--aislado", "172.30.0.0/16"],
            check=True, capture_output=True, text=True, env=entorno,
        )
        cls.unidad = (base / "unidad.service").read_text()
        cls.ordenes = []
        for linea in cls.unidad.splitlines():
            if not linea.startswith("ExecStart="):
                continue
            partes = shlex.split(linea[len("ExecStart="):])
            cls.ordenes.append(partes[2] if len(partes) > 2 else "")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporal.cleanup()

    def indice(self, trozo: str) -> int:
        for posicion, orden in enumerate(self.ordenes):
            if trozo in orden:
                return posicion
        self.fail(f"la unidad no tiene ninguna orden con «{trozo}»")

    def ultimo_indice(self, trozo: str) -> int:
        # El barrido de las cadenas viejas también nombra `-ANTERIOR`, así que la retirada
        # que cuenta es la última: la que llega después del cambio de turno.
        for posicion in range(len(self.ordenes) - 1, -1, -1):
            if trozo in self.ordenes[posicion]:
                return posicion
        self.fail(f"la unidad no tiene ninguna orden con «{trozo}»")

    def test_ninguna_cadena_activa_se_vacia(self) -> None:
        for cadena in CADENAS:
            for orden in self.ordenes:
                # `-F NETLABS-FWD` sin sufijo es vaciar la cadena que está en uso.
                self.assertNotIn(f"-F {cadena} ", orden + " ", orden)
                self.assertNotIn(f"-F {cadena};", orden + ";", orden)

    def test_el_salto_entra_cuando_la_cadena_ya_tiene_reglas(self) -> None:
        for cadena, enganche in ENGANCHES.items():
            salto = self.indice(f"-I {enganche} 1 -j {cadena}")
            primera_regla = self.indice(f"-A {cadena}-NUEVA -s ")
            self.assertLess(primera_regla, salto, f"{cadena}: el salto llega antes que sus reglas")

    def test_la_anterior_se_retira_despues_del_salto(self) -> None:
        for cadena, enganche in ENGANCHES.items():
            salto = self.indice(f"-I {enganche} 1 -j {cadena}")
            retirada = self.ultimo_indice(f"-D {enganche} -j {cadena}-ANTERIOR")
            self.assertLess(salto, retirada, f"{cadena}: se retira sin haber entrado la nueva")

    def test_hay_un_solo_salto_por_enganche(self) -> None:
        for cadena, enganche in ENGANCHES.items():
            saltos = [o for o in self.ordenes if f"-I {enganche} 1 -j {cadena}" in o]
            self.assertEqual(len(saltos), 1, f"{cadena}: {len(saltos)} saltos en {enganche}")
