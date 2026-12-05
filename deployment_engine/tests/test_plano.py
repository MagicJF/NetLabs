# PROPÓSITO:   las pruebas del plano de topología. Un dibujo no se puede probar a ojo:
#              se comprueba la geometría —cada caja dentro de su caja, cada equipo dentro
#              de la suya, ninguna etiqueta encima de otra— para que el plano no vuelva a
#              salir con las áreas desbordadas ni con los nombres amontonados.
# INVARIANTES: ninguna prueba habla con la API ni escribe en el repositorio; corren con
#              la biblioteca estándar (unittest), sin instalar nada.
# VER:         deployment_engine/tools/plano.py

import pathlib
import re
import sys
import ipaddress
import math
import unittest
import xml.etree.ElementTree

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import identity  # noqa: E402
import plano  # noqa: E402

LAB = "d_acme_dos_sedes"


def laboratorio(nombre=LAB):
    # Lo derivado va derivado, como en el motor: el tipo sale del nombre del equipo.
    return identity.normalizar(yaml.safe_load((RAIZ / "labs" / nombre / f"{nombre}.yml").read_text()))


def todos_los_laboratorios():
    """Cada laboratorio del repositorio que declare redes, que es donde hay plano."""
    return sorted(p.parent.name for p in (RAIZ / "labs").glob("*/*.yml")
                  if "networks" in yaml.safe_load(p.read_text()))


def montar(lab):
    """Deja el árbol medido y repartido, como lo deja el dibujo, y devuelve lo necesario.

    Se reutiliza el mismo camino que el plano de verdad: si la maqueta cambia, la prueba
    cambia con ella.
    """
    raiz = plano._arbol(lab)
    por_red = {r.nombre: r for r in plano._todas(raiz)
               if not r.nombre.startswith("espacio:")}
    plano._servicios(lab, por_red)
    casa_de, cruces, patas = {}, {}, {}
    for nodo in lab["nodes"]:
        patas[nodo["role"]] = [por_red[n] for n in plano._redes_de(nodo) if n in por_red]
        casa, grupos = plano._casa(nodo, por_red)
        if casa is None:
            continue
        casa_de[nodo["role"]] = casa
        if len(grupos) == 1:
            casa.nodos.append(nodo["role"])
            if nodo["type"] == "switch" and casa.enchufe is None:
                casa.enchufe = nodo["role"]
            continue
        cruces[nodo["role"]] = grupos
        if all(g in casa.hijas for g in grupos[:2]):
            casa.pasillos.append((grupos[0], grupos[1], nodo["role"]))
    plano._marcar_pasillos(raiz, cruces)
    plano._medir(raiz)
    plano._repartir(raiz, 0.0, 0.0)
    return raiz, casa_de, cruces, patas, por_red


def cabe(hija, madre) -> bool:
    return (hija.x >= madre.x - 0.5 and hija.y >= madre.y - 0.5
            and hija.x + hija.ancho <= madre.x + madre.ancho + 0.5
            and hija.y + hija.alto <= madre.y + madre.alto + 0.5)


def se_pisan(una, otra) -> bool:
    """Dos cajas del plano se pisan cuando sus rectángulos tienen área en común.

    Se mide la caja del símbolo —lo que ocupa el equipo en el dibujo— y no la del texto
    de su nombre: el nombre puede colocarse a cualquiera de los cuatro lados (§ la
    colocación de etiquetas), así que dos routers dibujados en el mismo punto pueden
    tener los rótulos repartidos alrededor y la comparación de textos los daría por
    buenos dejando pasar justo la superposición que se quiere evitar.
    """
    ax0, ay0, ax1, ay1 = una
    bx0, by0, bx1, by1 = otra
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


def texto_del_svg(svg):
    """Las etiquetas del plano con la caja que ocupan, estimada por su tamaño de letra.

    El dibujo va dentro de un `g` con su traslación: sin sumarla, dos textos de
    coordenadas parecidas salen «montados» cuando en el plano están lejísimos.
    """
    trasladar = re.search(r'<g transform="translate\(([\d.-]+),([\d.-]+)\)">', svg)
    dx, dy = (float(trasladar.group(1)), float(trasladar.group(2))) if trasladar else (0, 0)
    cabeza = trasladar.start() if trasladar else len(svg)
    salida = []
    for m in re.finditer(r'<text x="([\d.-]+)" y="([\d.-]+)"([^>]*)>([^<]*)</text>', svg):
        x, y, attrs, texto = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
        if m.start() > cabeza:
            x, y = x + dx, y + dy
        if not texto.strip():
            continue
        tam = float(re.search(r'font-size="([\d.]+)"', attrs).group(1)) \
            if "font-size" in attrs else 11.0
        ancho = len(texto) * tam * 0.52
        if 'text-anchor="middle"' in attrs:
            x0 = x - ancho / 2
        elif 'text-anchor="end"' in attrs:
            x0 = x - ancho
        else:
            x0 = x
        salida.append((x0, y - tam * 0.8, x0 + ancho, y + tam * 0.25, texto))
    return salida


class TestPlanoAnidado(unittest.TestCase):
    def test_cada_area_cabe_dentro_de_la_suya(self):
        """Un área que se sale de su madre convierte el plano en un amasijo de cajas."""
        for lab in todos_los_laboratorios():
            raiz, _, _, _, _ = montar(laboratorio(lab))
            for region in plano._todas(raiz):
                for hija in region.hijas:
                    with self.subTest(laboratorio=lab, hija=hija.nombre, madre=region.nombre):
                        self.assertTrue(cabe(hija, region),
                                        f"{hija.nombre} se sale de {region.nombre}")

    def test_cada_equipo_cabe_dentro_de_su_area(self):
        """Un equipo dibujado fuera de su área dice que pertenece a otra red."""
        for lab in todos_los_laboratorios():
            declaracion = laboratorio(lab)
            raiz, casa_de, cruces, _, _ = montar(declaracion)
            for region in plano._todas(raiz):
                for rol, (x, y) in region.dentro.items():
                    if rol in cruces:
                        continue  # los routers van a caballo: se salen a propósito
                    # No basta con el centro: el símbolo tiene su tamaño y, si se sale, el
                    # plano dice que ese equipo está fuera de su red.
                    ancho, alto = plano.SIMBOLO.get(
                        next(n["type"] for n in declaracion["nodes"] if n["role"] == rol),
                        (40, 40))
                    with self.subTest(laboratorio=lab, equipo=rol, area=region.nombre):
                        self.assertGreaterEqual(x - ancho / 2, region.x - 0.5)
                        self.assertLessEqual(x + ancho / 2, region.x + region.ancho + 0.5)
                        self.assertGreaterEqual(y - alto / 2, region.y - 0.5)
                        self.assertLessEqual(y + alto / 2, region.y + region.alto + 0.5)

    def test_la_nube_queda_fuera_de_la_empresa(self):
        """Internet es el exterior: dentro de la caja de ACME no puede estar."""
        for lab in todos_los_laboratorios():
            raiz, _, _, _, _ = montar(laboratorio(lab))
            nubes = [r for r in plano._todas(raiz) if r.nube]
            if not nubes:
                continue  # un laboratorio sin exterior no tiene nube que comprobar
            for nube in nubes:
                for area in plano._todas(raiz):
                    if area is nube or area.sintetica or not area.hijas:
                        continue
                    solapan = (nube.x < area.x + area.ancho and area.x < nube.x + nube.ancho
                               and nube.y < area.y + area.alto and area.y < nube.y + nube.alto)
                    with self.subTest(laboratorio=lab, nube=nube.nombre, area=area.nombre):
                        self.assertFalse(solapan, f"la nube pisa el área {area.nombre}")

    def test_los_puertos_de_un_router_entre_areas_no_se_escriben_uno_sobre_otro(self):
        """Un router con pata en tres LAN saca sus cables por el mismo punto del símbolo.

        Demuestra que el rótulo del puerto se ancla donde el cable ya va por su carril y
        no en la salida compartida: anclado en la salida, los tres números caen en la
        misma coordenada y el plano deja de decir qué puerto va a qué área (Greptile lo
        vio en un laboratorio de tres LAN apiladas; ninguno del repositorio las tiene, así
        que el caso se inventa aquí).
        """
        lab = {
            "lab": "tres_lan",
            "address_spaces": ["10.0.0.0/8"],
            "networks": [
                {"name": "lan1", "address": "10.1.0.0/24", "title": "Sede uno"},
                {"name": "lan2", "address": "10.2.0.0/24", "title": "Sede dos"},
                {"name": "lan3", "address": "10.3.0.0/24", "title": "Sede tres"},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "networks": ["lan1", "lan2", "lan3"]},
                {"role": "pst1", "type": "workstation", "networks": ["lan1"]},
                {"role": "pst2", "type": "workstation", "networks": ["lan2"]},
                {"role": "pst3", "type": "workstation", "networks": ["lan3"]},
            ],
            "links": [
                {"a": {"node": "rte1", "port": 2}, "z": {"node": "pst1", "port": 1}},
                {"a": {"node": "rte1", "port": 3}, "z": {"node": "pst2", "port": 1}},
                {"a": {"node": "rte1", "port": 4}, "z": {"node": "pst3", "port": 1}},
            ],
        }
        svg = plano.plano(lab, "topologia")
        puertos = [(float(m.group(1)), float(m.group(2)), m.group(3)) for m in re.finditer(
            r'<text x="([\d.-]+)" y="([\d.-]+)"[^>]*>(p\d+)</text>', svg)]
        self.assertGreaterEqual(len(puertos), 4, "faltan rótulos de puerto")
        choques = [(uno[2], otro[2]) for i, uno in enumerate(puertos)
                   for otro in puertos[i + 1:]
                   if abs(uno[0] - otro[0]) < 8 and abs(uno[1] - otro[1]) < 8]
        self.assertEqual(choques, [], f"puertos escritos uno sobre otro: {choques}")

    def test_ninguna_etiqueta_se_monta_sobre_otra(self):
        """Dos nombres encima del mismo punto no se leen: es lo que hace ilegible un plano."""
        for lab in todos_los_laboratorios():
            cajas = texto_del_svg(plano.plano(laboratorio(lab), "topologia"))
            choques = []
            for i, uno in enumerate(cajas):
                for otro in cajas[i + 1:]:
                    if uno[0] < otro[2] and otro[0] < uno[2] and \
                            uno[1] < otro[3] and otro[1] < uno[3]:
                        choques.append(f"{uno[4]} / {otro[4]}")
            with self.subTest(laboratorio=lab):
                self.assertEqual(choques, [], f"etiquetas montadas: {choques}")

    def test_cada_sede_tiene_su_salida_a_internet(self):
        """Con dos sedes y una sola nube, los dos routers no pueden acabar apilados.

        Se comparan las cajas de los símbolos —lo que ocupa cada equipo— y no el texto de
        sus nombres: el nombre se coloca a un lado del símbolo, así que medir el rótulo
        deja pasar dos routers dibujados en el mismo punto cuyas etiquetas se reparten
        alrededor, que es justo la superposición que esta prueba debe cazar.
        """
        declaracion = laboratorio()
        svg = plano.plano(declaracion, "topologia")
        _, _, cruces, _, _ = montar(declaracion)
        bordes = [rol for rol, grupos in cruces.items() if any(g.nube for g in grupos)]
        self.assertGreaterEqual(len(bordes), 2, "faltan routers de borde")
        simbolos = cajas_de_los_simbolos(svg, declaracion)
        cajas = {}
        for rol in bordes:
            self.assertIn(rol, simbolos, f"{rol} no aparece en el plano")
            cajas[rol] = simbolos[rol]
        for i, (rol, caja) in enumerate(cajas.items()):
            for otro, otra in list(cajas.items())[i + 1:]:
                self.assertFalse(se_pisan(caja, otra),
                                 f"{rol} y {otro} se dibujan uno encima del otro")

    def test_tres_sedes_apiladas_no_tapan_sus_routers_de_borde(self):
        """Tres sedes hermanas de la misma anchura salen por la misma nube y se apilan.

        Apiladas, sus centros caen en la misma vertical y los tres routers de borde
        apuntaban al mismo punto: se dibujaban uno encima de otro y sus cables parecían
        salir de un solo equipo. Se demuestra que el plano los reparte sobre la frontera
        que comparten —el techo de la compañía bajo la nube— y que ninguno queda debajo
        de otro. Greptile lo vio con tres sedes; ningún laboratorio del repositorio las
        tiene, así que el caso se inventa aquí.
        """
        lab = {
            "lab": "tres_sedes",
            "networks": [
                {"name": "transito", "address": "203.0.113.0/24", "title": "Internet",
                 "shape": "cloud"},
                {"name": "ny", "address": "10.20.0.0/16", "title": "Nueva York"},
                {"name": "tk", "address": "10.40.0.0/16", "title": "Tokio"},
                {"name": "bs", "address": "10.60.0.0/16", "title": "Buenos Aires"},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "networks": ["transito", "ny"]},
                {"role": "rte2", "type": "router", "networks": ["transito", "tk"]},
                {"role": "rte3", "type": "router", "networks": ["transito", "bs"]},
                {"role": "pst1", "type": "workstation", "networks": ["ny"]},
                {"role": "pst2", "type": "workstation", "networks": ["tk"]},
                {"role": "pst3", "type": "workstation", "networks": ["bs"]},
            ],
            "links": [
                {"a": {"node": "rte1", "port": 2}, "z": {"node": "pst1", "port": 1}},
                {"a": {"node": "rte2", "port": 2}, "z": {"node": "pst2", "port": 1}},
                {"a": {"node": "rte3", "port": 2}, "z": {"node": "pst3", "port": 1}},
            ],
        }
        svg = plano.plano(lab, "topologia")
        simbolos = cajas_de_los_simbolos(svg, lab)
        cajas = {}
        for rol in ("rte1", "rte2", "rte3"):
            self.assertIn(rol, simbolos, f"{rol} no aparece en el plano")
            cajas[rol] = simbolos[rol]
        for i, (rol, caja) in enumerate(cajas.items()):
            for otro, otra in list(cajas.items())[i + 1:]:
                self.assertFalse(se_pisan(caja, otra),
                                 f"{rol} y {otro} se dibujan uno encima del otro")

    def test_tres_sedes_con_salidas_distintas_no_tapan_sus_routers_de_borde(self):
        """Tres sedes hermanas apiladas salen cada una por su cuenta y sin taparse.

        Con una salida distinta por sede —tres `exit`—, los tres routers comparten el techo
        de la compañía y el centro horizontal de las sedes, y los tres símbolos acaban en el
        mismo punto. Se demuestra que el plano los reparte a lo largo del techo y que cada
        salida se dibuja como el enlace rótulado de SU router hasta la única nube. Greptile
        lo vio así; ningún laboratorio del repositorio tiene tres sedes, así que el caso se
        inventa aquí.
        """
        lab = {
            "lab": "tres_sedes_salidas",
            "networks": [
                {"name": "transito", "address": "203.0.113.0/24", "title": "Transito",
                 "shape": "cloud"},
                {"name": "ny_salida", "address": "172.30.10.0/24", "title": "Salida NY",
                 "shape": "cloud", "exit": True},
                {"name": "tk_salida", "address": "172.30.20.0/24", "title": "Salida TK",
                 "shape": "cloud", "exit": True},
                {"name": "bs_salida", "address": "172.30.30.0/24", "title": "Salida BS",
                 "shape": "cloud", "exit": True},
                {"name": "ny", "address": "10.20.0.0/16", "title": "Nueva York"},
                {"name": "tk", "address": "10.40.0.0/16", "title": "Tokio"},
                {"name": "bs", "address": "10.60.0.0/16", "title": "Buenos Aires"},
            ],
            "nodes": [
                {"role": "swc3", "type": "switch", "networks": ["transito"] * 3},
                {"role": "rte1", "type": "router", "networks": ["transito", "ny", "ny_salida"]},
                {"role": "rte2", "type": "router", "networks": ["transito", "tk", "tk_salida"]},
                {"role": "rte3", "type": "router", "networks": ["transito", "bs", "bs_salida"]},
                {"role": "pst1", "type": "workstation", "networks": ["ny"]},
                {"role": "pst2", "type": "workstation", "networks": ["tk"]},
                {"role": "pst3", "type": "workstation", "networks": ["bs"]},
            ],
            "links": [
                {"a": {"node": "swc3", "port": 1}, "z": {"node": "rte1", "port": 1}},
                {"a": {"node": "swc3", "port": 2}, "z": {"node": "rte2", "port": 1}},
                {"a": {"node": "swc3", "port": 3}, "z": {"node": "rte3", "port": 1}},
                {"a": {"node": "rte1", "port": 2}, "z": {"node": "pst1", "port": 1}},
                {"a": {"node": "rte2", "port": 2}, "z": {"node": "pst2", "port": 1}},
                {"a": {"node": "rte3", "port": 2}, "z": {"node": "pst3", "port": 1}},
            ],
        }
        svg = plano.plano(lab, "topologia")
        simbolos = cajas_de_los_simbolos(svg, lab)
        cajas = {}
        for rol in ("rte1", "rte2", "rte3"):
            self.assertIn(rol, simbolos, f"{rol} no aparece en el plano")
            cajas[rol] = simbolos[rol]
        for i, (rol, caja) in enumerate(cajas.items()):
            for otro, otra in list(cajas.items())[i + 1:]:
                self.assertFalse(se_pisan(caja, otra),
                                 f"{rol} y {otro} se dibujan uno encima del otro")
        # Y cada salida se dibuja como el enlace rótulado de SU router: tres salidas, tres
        # patas discontinuas desde el techo hasta la base de la nube —una sola—, cada una
        # con su nombre escrito, y las tres entrando por sitios distintos para que se lean
        # como tres salidas y no como una sola repetida.
        patas = patas_de_salida(svg)
        self.assertEqual(len(patas), 3, f"no hay una pata por salida: {patas}")
        entradas = sorted(round(pata[-1][1][0], 1) for pata in patas)
        self.assertEqual(len(set(entradas)), 3,
                         f"las salidas entran por el mismo punto: {entradas}")
        for titulo in ("Salida NY", "Salida TK", "Salida BS"):
            self.assertIn(f">{titulo}</text>", svg, f"falta el rótulo «{titulo}»")
        for rol in ("rte1", "rte2", "rte3"):
            self.assertIn(round((cajas[rol][0] + cajas[rol][2]) / 2, 1),
                          [round(pata[0][0][0], 1) for pata in patas],
                          f"ninguna pata sale de {rol}")
        # Y cada pata arranca del TECHO de su router, no en el aire: cuando la banda de los
        # rótulos crece, los routers de borde bajan con el techo de la compañía, y un enlace
        # que se quedara con el arranque de antes flotaba por encima del símbolo.
        for rol in ("rte1", "rte2", "rte3"):
            arriba = cajas[rol][1] - 2
            suyas = [pata[0][0] for pata in patas
                     if abs(pata[0][0][0] - (cajas[rol][0] + cajas[rol][2]) / 2) < 0.5]
            self.assertTrue(suyas, f"ninguna pata sale de {rol}")
            self.assertAlmostEqual(suyas[0][1], arriba, delta=0.5,
                                   msg=f"la pata de {rol} arranca en el aire")
        # Y sus rótulos, que son mucho más anchos que los símbolos —el nombre de la
        # salida y su tramo—, se reparten en filas: los tres routers comparten techo y
        # los tres rótulos caían a la misma altura, a 86,5 píxeles unos de otros, con
        # más de doscientos de ancho. Sin filas se escriben uno encima de otro.
        rotulos = cajas_de_salida(svg)
        self.assertEqual(len(rotulos), 3, f"no hay una caja por salida: {rotulos}")
        alturas = {round(rotulo["y"], 1) for rotulo in rotulos}
        self.assertEqual(len(alturas), 3,
                         f"los tres rótulos caen a la misma altura: {sorted(alturas)}")
        for i, uno in enumerate(rotulos):
            for otro in rotulos[i + 1:]:
                self.assertFalse(
                    se_pisan((uno["x"], uno["y"], uno["x"] + uno["ancho"],
                              uno["y"] + uno["alto"]),
                             (otro["x"], otro["y"], otro["x"] + otro["ancho"],
                              otro["y"] + otro["alto"])),
                    f"«{uno['titulo']}» y «{otro['titulo']}» se escriben uno encima del otro")
            # Y la caja que declara es ancha y alta para su texto: es la que lee el mapa.
            for texto, fuente in ((uno["titulo"], 12.5), (uno["bloque"], 10.5)):
                self.assertLessEqual(len(texto) * fuente * 0.52, uno["ancho"],
                                     f"«{texto}» no cabe en su caja")
            self.assertLessEqual(2 * 24, uno["alto"], "la caja no cabe el nombre y el tramo")

    def test_ninguna_area_se_sale_del_lienzo(self):
        """Una salida a internet no puede quedar recortada por el borde del SVG.

        El lienzo cuenta la raíz y los equipos, pero el rótulo de una salida se escribe bajo
        la nube y, con una nube estrecha, el texto cae fuera de la raíz: su nombre acabaría
        fuera del `viewBox`. Se demuestra con dos sedes hoja, un puesto cada una, que cada
        área del plano cabe dentro del lienzo después de aplicar su traslación.
        """
        lab = {
            "lab": "dos_sedes_salidas",
            "networks": [
                {"name": "transito", "address": "203.0.113.0/24", "title": "Transito",
                 "shape": "cloud"},
                {"name": "izq_salida", "address": "172.30.10.0/24", "title": "Salida izquierda",
                 "shape": "cloud", "exit": True},
                {"name": "der_salida", "address": "172.30.20.0/24", "title": "Salida derecha",
                 "shape": "cloud", "exit": True},
                {"name": "izq", "address": "10.20.0.0/16", "title": "Izquierda"},
                {"name": "der", "address": "10.40.0.0/16", "title": "Derecha"},
            ],
            "nodes": [
                {"role": "swc3", "type": "switch", "networks": ["transito"] * 3},
                {"role": "rte1", "type": "router", "networks": ["transito", "izq", "izq_salida"]},
                {"role": "rte2", "type": "router", "networks": ["transito", "der", "der_salida"]},
                {"role": "pst1", "type": "workstation", "networks": ["izq"]},
                {"role": "pst2", "type": "workstation", "networks": ["der"]},
            ],
            "links": [
                {"a": {"node": "swc3", "port": 1}, "z": {"node": "rte1", "port": 1}},
                {"a": {"node": "swc3", "port": 2}, "z": {"node": "rte2", "port": 1}},
                {"a": {"node": "rte1", "port": 2}, "z": {"node": "pst1", "port": 1}},
                {"a": {"node": "rte2", "port": 2}, "z": {"node": "pst2", "port": 1}},
            ],
        }
        svg = plano.plano(lab, "topologia")
        caja = re.search(r'<svg[^>]*width="([0-9.]+)" height="([0-9.]+)"', svg)
        tr = re.search(r'<g transform="translate\(([0-9.-]+),([0-9.-]+)\)">', svg)
        self.assertIsNotNone(caja, "el SVG no declara su tamaño")
        self.assertIsNotNone(tr, "el SVG no declara su traslación")
        ancho, alto = float(caja.group(1)), float(caja.group(2))
        dx, dy = float(tr.group(1)), float(tr.group(2))
        areas, _ = cajas_y_equipos(svg)
        self.assertTrue(areas, "el plano no declara ninguna área")
        for area in areas:
            with self.subTest(area=area["titulo"]):
                self.assertGreaterEqual(area["x"] + dx, -0.5,
                                        f"«{area['titulo']}» se sale por la izquierda")
                self.assertGreaterEqual(area["y"] + dy, -0.5,
                                        f"«{area['titulo']}» se sale por arriba")
                self.assertLessEqual(area["x"] + area["ancho"] + dx, ancho + 0.5,
                                     f"«{area['titulo']}» se sale por la derecha")
                self.assertLessEqual(area["y"] + area["alto"] + dy, alto + 0.5,
                                     f"«{area['titulo']}» se sale por abajo")


def cajas_y_equipos(svg):
    """Lo que el SVG declara de sí mismo: cada área y cada equipo con su centro.

    El plano lleva estos datos para poder comprobarlo por programa: la alternativa era
    mirar el dibujo a ojo, que es como se colaron las cajas desbordadas.
    """
    areas = [
        {"titulo": m.group(1), "x": float(m.group(2)), "y": float(m.group(3)),
         "ancho": float(m.group(4)), "alto": float(m.group(5)), "subred": m.group(6),
         "lema": m.group(7), "nube": m.group(8) == "1",
         "pasillo": m.group(9) == "1", "hijas": int(m.group(10))}
        for m in re.finditer(
            r'<g data-area="([^"]*)" data-x="([\d.-]+)" data-y="([\d.-]+)" '
            r'data-ancho="([\d.-]+)" data-alto="([\d.-]+)" data-subred="([^"]*)" '
            r'data-lema="([^"]*)" data-nube="(\d)" data-pasillo="(\d)" '
            r'data-hijas="(\d+)"/>', svg)
    ]
    equipos = [
        {"rol": m.group(1), "x": float(m.group(2)), "y": float(m.group(3))}
        for m in re.finditer(r'<g data-rol="([^"]*)" data-x="([\d.-]+)" data-y="([\d.-]+)"', svg)
    ]
    return areas, equipos


def base_visible_de_la_nube(nube):
    """El tramo de la base que el contorno de la nube enseña, y a qué altura.

    La nube se dibuja escalando su silueta —normalizada a 100x60— lo mismo en los dos
    ejes y centrándola en su caja, así que su base visible no es el borde de la caja:
    es el tramo que va de un bulto al otro (de x=24 a x=80 del camino, a la altura
    y=58). Una pata que entre por fuera de él acaba en el blanco —dentro de la caja y
    fuera del dibujo—, que es lo que el plano hacía antes.
    """
    factor = min(nube["ancho"] / 100, nube["alto"] / 60)
    dx = nube["x"] + (nube["ancho"] - 100 * factor) / 2
    dy = nube["y"] + (nube["alto"] - 60 * factor) / 2
    return dx + 24 * factor, dx + 80 * factor, dy + 58 * factor


def cajas_de_salida(svg):
    """Las cajas que el plano declara para el rótulo de cada salida, con su nombre.

    Van en los `data-*` del grupo, como la caja de cada área, y son las mismas que lee
    el mapa de la vista para escribir el nombre de la salida y su tramo: sin ellas el
    mapa se quedaba sin las salidas, que es media topología del laboratorio.
    """
    return [
        {"titulo": m.group(1), "bloque": m.group(2), "x": float(m.group(3)),
         "y": float(m.group(4)), "ancho": float(m.group(5)), "alto": float(m.group(6))}
        for m in re.finditer(
            r'<g class="salida" data-salida="([^"]*)" data-bloque="([^"]*)" '
            r'data-x="([\d.-]+)" data-y="([\d.-]+)" data-ancho="([\d.-]+)" '
            r'data-alto="([\d.-]+)">', svg)
    ]


def tramos_de(svg):
    """Cada tramo recto de cada línea del plano, como sus dos puntos.

    Una línea del plano es una `polyline` en ángulo recto: sus vértices son los puntos
    por donde pasa, y cada par consecutivo es un tramo. Sirve para saber por dónde va
    una pata —si cruza una caja que no le toca— sin mirar el dibujo a ojo.
    """
    tramos = []
    for m in re.finditer(r'<polyline points="([^"]*)"', svg):
        puntos = [tuple(float(v) for v in par.split(",")) for par in m.group(1).split()]
        tramos += list(zip(puntos, puntos[1:]))
    return tramos


def patas_de_salida(svg):
    """Los enlaces de las salidas a internet, cada uno con sus tramos rectos.

    Un cable del laboratorio se dibuja con trazo entero; la salida a internet —que es una
    frontera, no un cable: no lleva par declarado— con el trazo partido. Es la única línea
    discontinua del plano, y así se distingue de un vistazo. El primer punto de cada pata
    es de donde sale (el techo de su router de borde) y el último donde entra (la base de
    la nube), que es lo que permite comprobar que cada sede sale por su cuenta.
    """
    salida = []
    for m in re.finditer(r'<polyline points="([^"]*)"[^>]*stroke-dasharray[^>]*/>', svg):
        puntos = [tuple(float(v) for v in par.split(",")) for par in m.group(1).split()]
        salida.append(list(zip(puntos, puntos[1:])))
    return salida


def _visible(tramo, cajas):
    """Cuánto de un tramo queda a la vista, es decir, fuera de todo símbolo.

    El trozo de cable que va por dentro de un símbolo no se ve: lo tapa el propio
    equipo. Para saber si dos cables se dibujan como uno hay que medir sólo lo que
    asoma, o el tramo que los dos comparten bajo el switch contaría como defecto.
    """
    (x1, y1), (x2, y2) = tramo
    largo = math.hypot(x2 - x1, y2 - y1)
    if not largo:
        return 0.0
    oculto = 0.0
    for caja in cajas:
        dentro = recorte(tramo, caja)
        if dentro:
            oculto += (dentro[1] - dentro[0]) * largo
    return max(0.0, largo - oculto)


def solape_a_la_vista(uno, otro, cajas):
    """El tramo que dos cables comparten a la vista: pegados, se leen como uno solo.

    Se buscan los tramos colineales de los dos —misma recta horizontal o vertical— y
    se mide cuánto se pisan fuera de los símbolos. Dos cables que salen del mismo
    switch por el mismo punto y a la misma altura comparten su tramo de salida y el
    plano enseña un bus que no existe: donde hay un cable por cliente, una línea que
    se ramifica.
    """
    total = 0.0
    for (ax1, ay1), (ax2, ay2) in uno:
        for (bx1, by1), (bx2, by2) in otro:
            if (abs(ax1 - ax2) < 1 and abs(bx1 - bx2) < 1
                    and abs(ax1 - bx1) < 1):
                lo = max(min(ay1, ay2), min(by1, by2))
                hi = min(max(ay1, ay2), max(by1, by2))
                if hi > lo:
                    total += _visible(((ax1, lo), (ax1, hi)), cajas)
            elif (abs(ay1 - ay2) < 1 and abs(by1 - by2) < 1
                    and abs(ay1 - by1) < 1):
                lo = max(min(ax1, ax2), min(bx1, bx2))
                hi = min(max(ax1, ax2), max(bx1, bx2))
                if hi > lo:
                    total += _visible(((lo, ay1), (hi, ay1)), cajas)
    return total


def tramos_de_los_cables(svg):
    """Cada cable del plano con sus dos puntas y los tramos rectos que dibuja.

    Un cable se escribe con `polyline` cuando dobla y con `line` cuando va recto, así
    que leer sólo uno de los dos deja cables sin mirar, y un cable que no se lee es un
    cable que puede tachar cualquier cosa sin que nadie se entere.
    """
    salida = []
    for m in re.finditer(r'<g class="cable" data-a="([^"]*)" data-pa="[^"]*" '
                         r'data-z="([^"]*)" data-pz="[^"]*">(.*?)</g>', svg):
        tramos = []
        for recorrido in re.findall(r'points="([^"]*)"', m.group(3)):
            puntos = [tuple(float(v) for v in par.split(",")) for par in recorrido.split()]
            tramos += list(zip(puntos, puntos[1:]))
        for x1, y1, x2, y2 in re.findall(
                r'x1="([\d.-]+)" y1="([\d.-]+)" x2="([\d.-]+)" y2="([\d.-]+)"', m.group(3)):
            tramos.append(((float(x1), float(y1)), (float(x2), float(y2))))
        # Un cable con puentes se escribe con `path`: el arco es una desviación de un
        # radio, así que para saber qué tapa sirve su cuerda —el tramo que hay debajo—.
        # Sin leerlos, cada puente dejaba un cable fuera de las comprobaciones.
        for trazo in re.findall(r'<path d="([^"]*)"', m.group(3)):
            puntos = []
            for orden, cuerpo in re.findall(r"([MLA])([^MLA]*)", trazo):
                numeros = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", cuerpo)]
                if orden in ("M", "L"):
                    puntos.append((numeros[0], numeros[1]))
                elif len(numeros) >= 2:
                    puntos.append((numeros[-2], numeros[-1]))
            tramos += list(zip(puntos, puntos[1:]))
        salida.append(((m.group(1), m.group(2)), tramos))
    return salida


def _tramos_en_recta(tramos):
    """Si todos los tramos de un cable caen sobre una misma recta.

    Un cable con puente se escribe con `path` y el arco añade un punto, pero ese
    punto sigue sobre la recta: la forma del cable no se adivina por la etiqueta del
    trazo, se mide. Así una recta con puente no se confunde con un rodeo.
    """
    puntos = [tramos[0][0]] + [t[1] for t in tramos] if tramos else []
    if len(puntos) < 2:
        return True
    (x0, y0), (x1, y1) = puntos[0], puntos[-1]
    largo = math.hypot(x1 - x0, y1 - y0)
    if largo == 0:
        return True
    return all(abs((x - x0) * (y1 - y0) - (y - y0) * (x1 - x0)) / largo < 0.5
               for x, y in puntos[1:-1])


def recorte(tramo, caja):
    """La parte del tramo que cae dentro de una caja, como intervalo de sus parámetros.

    Se recorta la recta contra el rectángulo en vez de muestrear puntos: un cable que
    roza una esquina también es un cable que tacha lo que hay en ella, y el muestreo se
    lo salta cuando el cruce es corto.
    """
    (ax, ay), (bx, by) = tramo
    x0, y0, x1, y1 = caja
    t0, t1 = 0.0, 1.0
    for p, q in ((-(bx - ax), ax - x0), (bx - ax, x1 - ax),
                 (-(by - ay), ay - y0), (by - ay, y1 - ay)):
        if p == 0:
            if q < 0:
                return None
            continue
        corte = q / p
        if p < 0:
            t0 = max(t0, corte)
        else:
            t1 = min(t1, corte)
        if t0 > t1:
            return None
    return t0, t1


def cajas_de_los_simbolos(svg, lab):
    """La caja que ocupa el símbolo de cada equipo, por rol."""
    tipos = {n["role"]: n["type"] for n in lab["nodes"]}
    salida = {}
    for m in re.finditer(r'<g data-rol="([^"]*)" data-x="([\d.-]+)" data-y="([\d.-]+)"', svg):
        ancho, alto = plano.SIMBOLO[tipos[m.group(1)]]
        x, y = float(m.group(2)), float(m.group(3))
        salida[m.group(1)] = (x - ancho / 2, y - alto / 2, x + ancho / 2, y + alto / 2)
    return salida


def cajas_de_los_rotulos(svg, cuerpo=12.5):
    """La caja del nombre de cada equipo y de cada área: el cuerpo grande del plano.

    Sólo el nombre. Es lo que se usa para saber qué se está mirando, y una línea que lo
    tacha deja el equipo sin identificar; las direcciones van en cuerpo menor y taparlas
    estrecha el dato, no el nombre. Con `cuerpo` se leen también esas direcciones, que es
    lo que hace falta cuando el plano las escribe como rótulo de un cable.

    Las coordenadas se dejan como vienen: todo lo que se compara aquí —nombres, bocas,
    símbolos y trazos— vive dentro del mismo `<g transform>`, así que están en el mismo
    marco y sumarle la traslación a unas y no a otras las apartaba justo lo suficiente
    para que ninguna comparación se tocase. Una comprobación que no puede fallar no
    comprueba nada.
    """
    salida = []
    for m in re.finditer(r'<text x="([\d.-]+)" y="([\d.-]+)"([^>]*)>([^<]*)</text>', svg):
        x, y, attrs, texto = float(m.group(1)), float(m.group(2)), m.group(3), m.group(4)
        tam = re.search(r'font-size="([\d.]+)"', attrs)
        if not texto.strip() or tam is None or float(tam.group(1)) != cuerpo:
            continue
        ancho = len(texto) * cuerpo * 0.52
        if 'text-anchor="middle"' in attrs:
            x0 = x - ancho / 2
        elif 'text-anchor="end"' in attrs:
            x0 = x - ancho
        else:
            x0 = x
        salida.append((x0, y - cuerpo * 0.8, x0 + ancho, y + cuerpo * 0.25, texto))
    return salida


def routers_de_borde(lab):
    """Los equipos con una pata en la nube, con el título de la caja de su sede.

    El título —y no el nombre interno— es lo que el plano escribe en su SVG, y la sede es
    la red de la pata terrestre: la única caja que ese router puede cabalgar.
    """
    # La pata terrestre es la red que declara el laboratorio, no el área que el reparto
    # acaba envolviendo al router: el plano lo apoya en el borde de la red que conecta.
    _, _, _, patas, _ = montar(laboratorio(lab))
    salida = []
    for nodo in laboratorio(lab)["nodes"]:
        redes = patas.get(nodo["role"]) or []
        tierra = [r for r in redes if not r.nube]
        if any(r.nube for r in redes) and tierra:
            salida.append((nodo["role"], tierra[0].titulo))
    return salida


class TestLoQueElPlanoDeclara(unittest.TestCase):
    def test_una_caja_con_diez_hijas_se_lee_igual_que_una_con_una(self):
        """El patrón pedía una sola cifra, y un área con diez hijas se caía de la lista.

        Demuestra que la lectura no pierde ninguna caja: lo que no se lee no existe para
        las pruebas que recorren las áreas, así que la que se perdía no fallaba —se
        esfumaba— y su geometría dejaba de comprobarse.
        """
        svg = ('<g data-area="sede" data-x="1.0" data-y="2.0" data-ancho="3.0" '
               'data-alto="4.0" data-subred="" data-lema="" data-nube="0" '
               'data-pasillo="0" data-hijas="10"/>')
        areas, _ = cajas_y_equipos(svg)
        self.assertEqual([a["hijas"] for a in areas], [10])


class TestConvenciones(unittest.TestCase):
    def test_toda_area_escribe_su_red_igual(self):
        """Misma notación en todas: `10.20.55.0 - 10.20.55.255 (/24)`.

        El bloque se lee de un golpe —de dónde a dónde llega— y el prefijo va al
        final. Antes se escribía `10.20.55.x/24`: dos áreas con prefijos distintos
        había que compararlas contando octetos, y el `x` no dice dónde acaba la red.
        """
        for lab in todos_los_laboratorios():
            areas, _ = cajas_y_equipos(plano.plano(laboratorio(lab), "topologia"))
            for area in areas:
                if not area["subred"]:
                    continue
                with self.subTest(laboratorio=lab, area=area["titulo"]):
                    detalle = f"{area['titulo']}: {area['subred']!r}"
                    if "/" not in area["subred"]:
                        # Una sola dirección: sin prefijo, que no dice nada.
                        ipaddress.ip_address(area["subred"])
                        continue
                    m = re.match(r"^(\d+\.\d+\.\d+\.\d+) - (\d+\.\d+\.\d+\.\d+) "
                                 r"\(/(\d+)\)$", area["subred"])
                    self.assertIsNotNone(m, f"no es el bloque de una red: {detalle}")
                    inicio, fin, prefijo = m.group(1), m.group(2), int(m.group(3))
                    red = ipaddress.ip_network(f"{inicio}/{prefijo}", strict=False)
                    self.assertEqual(str(red.network_address), inicio, detalle)
                    self.assertEqual(str(red.broadcast_address), fin, detalle)

    def test_el_router_de_borde_cabalga_la_frontera_de_la_empresa(self):
        """Una pata en la sede y otra en Internet: se apoya en el techo de la caja que
        envuelve a su sede —la frontera por la que se sale— y vive sobre ESA sede.

        Metido dentro de la caja parecía un equipo más de la red privada, que es justo lo
        que no es; y puesto en el techo de la sede, sin más, no se veía que fuese la salida.
        El router de borde es la puerta de su sede, así que se apoya sobre su vertical: es
        de donde sube su enlace a la nube. Centrado bajo la nube, todos los routers del
        laboratorio caerían en el mismo punto y ninguno diría de qué sede es.
        """
        for lab in todos_los_laboratorios():
            areas, equipos = cajas_y_equipos(plano.plano(laboratorio(lab), "topologia"))
            por_rol = {e["rol"]: e for e in equipos}
            for rol, sede in routers_de_borde(lab):
                with self.subTest(laboratorio=lab, equipo=rol):
                    # Sin símbolo no hay nada que comprobar, y saltárselo dejaba la prueba
                    # pasando por un router de borde que el plano no dibuja.
                    self.assertIn(rol, por_rol, f"{rol} no tiene símbolo en el plano")
                    e = por_rol[rol]
                    sede_caja = next((a for a in areas if a["titulo"] == sede), None)
                    self.assertIsNotNone(sede_caja, f"{sede} no es una caja del plano")
                    assert sede_caja is not None
                    # Las cajas que envuelven a su sede: la empresa, y lo que la envuelva.
                    madres = [a for a in areas if a is not sede_caja
                              and a["x"] < sede_caja["x"] + 1
                              and a["y"] < sede_caja["y"] - 1
                              and a["x"] + a["ancho"] > sede_caja["x"] + sede_caja["ancho"] - 1
                              and a["y"] + a["alto"] > sede_caja["y"] + sede_caja["alto"] - 1]
                    # La frontera es el techo de la caja más exterior: media pata dentro de
                    # la empresa y media fuera, que es donde está la salida a Internet.
                    techo = min([m["y"] for m in madres], default=sede_caja["y"])
                    self.assertAlmostEqual(e["y"], techo, delta=1.0,
                                           msg=f"{rol} no cabalga la frontera con Internet")
                    # Y se apoya sobre su sede, que es de donde sube su enlace a la nube.
                    self.assertTrue(
                        sede_caja["x"] <= e["x"] <= sede_caja["x"] + sede_caja["ancho"],
                        f"{rol} no está sobre la vertical de {sede}")

    def test_el_pie_del_plano_queda_a_plomo(self):
        """Las redes de un mismo plano miden lo mismo: con altos distintos, el pie se descose."""
        for lab in todos_los_laboratorios():
            areas, equipos = cajas_y_equipos(plano.plano(laboratorio(lab), "topologia"))
            # Sólo las redes CON equipos: un pasillo —el tramo declarado entre el borde y
            # su cortafuegos, que no tiene nada dentro— se dibuja como banda de lado a
            # lado del área que lo contiene, y pedirle el ancho de una red de clientes es
            # pedirle que deje de ser un pasillo.
            con_equipos = [a for a in areas
                           if any(a["x"] <= e["x"] <= a["x"] + a["ancho"]
                                  and a["y"] <= e["y"] <= a["y"] + a["alto"]
                                  for e in equipos)]
            # Y las ATRAVESADAS, tampoco: una caja con un aparato apoyado en su borde —la
            # DMZ entre el cortafuegos exterior y el interior— es un tramo entre dos, no un
            # departamento. Mide lo que mide el tramo, y pedirle el ancho de una red de
            # clientes es pedirle que deje de estar entre los dos.
            def cruces(a, equipos=equipos):
                """Los aparatos que de verdad cruzan el borde de ESTA área.

                El aparato tiene que caer dentro de su ancho: uno de otra área que esté
                cerca del mismo borde no la atraviesa, y excluirla por él dejaba la prueba
                con menos hojas de las que tiene el plano.
                """
                return [e for e in equipos
                        if a["x"] <= e["x"] <= a["x"] + a["ancho"]
                        and (abs(e["y"] - a["y"]) < 26
                             or abs(e["y"] - (a["y"] + a["alto"])) < 26)]

            redes = [a for a in con_equipos
                     if not a["hijas"] and not a["nube"] and not a["pasillo"]]
            hojas = [a for a in redes if not cruces(a)]
            if not redes:
                continue
            # Una red sólo sale de la comparación si un aparato la cruza de verdad: sin
            # esta comprobación, una exclusión de más encogía la lista y la prueba se la
            # saltaba sin decir nada.
            for red in redes:
                if red not in hojas:
                    self.assertTrue(cruces(red),
                                    f"{red['titulo']} se excluye sin un equipo que la cruce")
            # El alto es común a TODAS las redes, cruzadas o no: `_medir` iguala el pie
            # del plano, y eso se demuestra aunque sólo haya una red sin cruce.
            altos = {round(a["alto"], 1) for a in redes}
            with self.subTest(laboratorio=lab):
                self.assertEqual(len(altos), 1, f"redes de altos distintos: {sorted(altos)}")
            if len(hojas) < 2:
                continue
            anchos = {round(a["ancho"], 1) for a in hojas}
            with self.subTest(laboratorio=lab):
                self.assertEqual(len(anchos), 1, f"redes de anchos distintos: {sorted(anchos)}")

    def test_en_una_banda_el_lateral_es_el_ultimo_lado(self):
        """Demuestra que el nombre de un equipo de una banda no se va al costado.

        En una banda los cables entran por la horizontal, así que un nombre a la derecha
        o a la izquierda se escribe encima de ellos: `_lado` sólo devuelve un vertical, y
        cuando ninguno cabe el resto se prueban con los laterales al final. Fuera de una
        banda se mantiene el orden de lectura.
        """
        en_banda = plano._orden_de_lados(True)
        for vertical in ("abajo", "arriba"):
            for lateral in ("derecha", "izquierda"):
                self.assertLess(en_banda.index(vertical), en_banda.index(lateral))
        self.assertEqual(plano._orden_de_lados(False),
                         ("abajo", "derecha", "izquierda", "arriba"))


class TestElPasilloNoEsUnaRed(unittest.TestCase):
    """Un `/30` entre dos aparatos se dibuja como lo que es: una banda con un nombre."""

    def test_un_pasillo_se_dibuja_estrecho_y_ancho(self):
        """Demuestra que el pasillo no vuelve a medir como una red de clientes.

        Medido como red, el tránsito de un laboratorio con dos cortafuegos ocupaba dos
        bandas de 1000x430: media pantalla para dos cables, y una caja grande alrededor
        de un cable se lee como si dentro viviera algo.
        """
        vistos = []
        for lab in todos_los_laboratorios():
            areas, _ = cajas_y_equipos(plano.plano(laboratorio(lab), "topologia"))
            for area in areas:
                if not area["pasillo"]:
                    continue
                vistos.append(lab)
                with self.subTest(laboratorio=lab, area=area["titulo"]):
                    self.assertLessEqual(area["alto"], 90, "el pasillo mide como una sala")
                    self.assertGreater(area["ancho"], area["alto"] * 3,
                                       "un pasillo es una banda, no una caja")
                    self.assertFalse(area["hijas"], "un pasillo no contiene áreas")
        self.assertTrue(vistos, "ningún laboratorio declara un pasillo: la prueba no prueba nada")

    def test_el_rango_de_un_pasillo_se_escribe_junto_al_cable(self):
        """Un pasillo sin caja no es un pasillo sin datos: lo que reparte va con él.

        Demuestra que el rango DHCP de un `/30` sin equipos —que la validación admite—
        llega al dibujo, y que sus direcciones no quedan escritas sobre la línea: se leen
        al lado, apartadas del cable que el pasillo dibuja.
        """
        caja = plano.Caja("paso", "Paso", "10.89.0.4 - 10.89.0.7 (/30)")
        caja.x, caja.y, caja.ancho, caja.alto = 40.0, 372.0, 670.0, 71.0
        caja.pasillo = True
        caja.cidr = ipaddress.ip_network("10.89.0.4/30")
        centro = caja.y + caja.alto / 2
        svg = plano._area(caja, ["dhcp 10.89.0.4-7"])
        for texto, x, y in plano._rotulos_del_pasillo(caja, ["dhcp 10.89.0.4-7"]):
            self.assertIn(texto, svg, f"{texto!r} no llega al dibujo del pasillo")
            # La caja del texto no toca la línea del cable, que va por `centro`.
            self.assertTrue(y + 10.5 * 0.25 <= centro or y - 10.5 * 0.8 >= centro,
                            f"{texto!r} se escribe encima del cable")
            # Y el rótulo se dibuja donde el registro dice que está: el trazado evita esa
            # caja, y si la geometría se separara, el cable volvería a tacharlo.
            self.assertIn(f'<text x="{x:.1f}" y="{y:.1f}"', svg)

    def test_ningun_cable_tacha_las_direcciones_de_un_pasillo(self):
        """El registro de obstáculos está para que el cable rodee lo escrito.

        Demuestra que ninguna línea pasa por encima de la subred que un pasillo escribe:
        antes iba centrada en el punto por el que baja el cable que une sus dos puntas, y
        el texto quedaba tachado.
        """
        revisados = 0
        for lab in todos_los_laboratorios():
            declaracion = laboratorio(lab)
            svg = plano.plano(declaracion, "topologia")
            areas, _ = cajas_y_equipos(svg)
            subredes = {a["subred"] for a in areas if a["pasillo"] and a["subred"]}
            if not subredes:
                continue
            etiquetas = [r for r in cajas_de_los_rotulos(svg, cuerpo=10.5)
                         if r[4] in subredes]
            revisados += len(etiquetas)
            for (a, z), tramos in tramos_de_los_cables(svg):
                for tramo in tramos:
                    for x0, y0, x1, y1, texto in etiquetas:
                        with self.subTest(laboratorio=lab, cable=f"{a}-{z}", rotulo=texto):
                            self.assertIsNone(recorte(tramo, (x0, y0, x1, y1)),
                                              f"el cable {a}-{z} tacha {texto!r}")
        self.assertTrue(revisados, "ningún pasillo con subred: la prueba no prueba nada")


class TestLosCablesNoTachanElPlano(unittest.TestCase):
    def test_ningun_cable_atraviesa_un_simbolo_ajeno_ni_un_nombre(self):
        """Un cable que cruza un símbolo o un nombre dibuja un enlace que no existe.

        Demuestra que ningún cable pasa por encima del equipo de al lado ni tacha ningún
        nombre. Lo segundo es lo que hacía la pata de la nube: al no tener borde propio
        por arriba subía hasta el final del lienzo, atravesaba el switch que la sacaba y
        su rótulo, y bajaba luego por la misma coordenada —una línea encima del nombre y
        el plano deja de decir qué equipo es cuál—. El símbolo de la propia punta es el
        único sitio por donde un cable pasa por dentro, y va tapado por el símbolo.
        """
        for lab in todos_los_laboratorios():
            declaracion = laboratorio(lab)
            svg = plano.plano(declaracion, "topologia")
            simbolos = cajas_de_los_simbolos(svg, declaracion)
            rotulos = cajas_de_los_rotulos(svg)
            for (a, z), tramos in tramos_de_los_cables(svg):
                with self.subTest(laboratorio=lab, cable=f"{a}-{z}"):
                    for tramo in tramos:
                        for rol, caja in simbolos.items():
                            if rol in (a, z):
                                continue
                            self.assertIsNone(recorte(tramo, caja),
                                              f"el cable {a}-{z} pasa por el símbolo de {rol}")
                        for x0, y0, x1, y1, texto in rotulos:
                            self.assertIsNone(recorte(tramo, (x0, y0, x1, y1)),
                                              f"el cable {a}-{z} tacha el nombre {texto!r}")

    def test_los_cables_de_un_mismo_equipo_no_se_dibujan_como_uno(self):
        """Los cables que salen de un switch salen cada uno por su sitio.

        El switch de un departamento lleva un cable por cliente. Si todos salen del
        mismo punto y a la misma altura, el trozo que asoma se dibuja una sola vez y
        el plano enseña una línea que se ramifica donde hay tres cables. Se mide lo
        que queda a la vista: el tramo que va por dentro del símbolo no cuenta, que
        lo tapa el propio equipo.
        """
        for lab in todos_los_laboratorios():
            declaracion = laboratorio(lab)
            svg = plano.plano(declaracion, "topologia")
            cajas = list(cajas_de_los_simbolos(svg, declaracion).values())
            por_equipo: dict[str, list] = {}
            for (a, z), tramos in tramos_de_los_cables(svg):
                por_equipo.setdefault(a, []).append(((a, z), tramos))
                if z != a:
                    por_equipo.setdefault(z, []).append(((a, z), tramos))
            for rol, suyos in por_equipo.items():
                for i, ((a, z), unos) in enumerate(suyos):
                    for (b, w), otros in suyos[i + 1:]:
                        if (a, z) == (b, w):
                            continue          # el mismo cable, contado por su otra punta
                        solape = solape_a_la_vista(unos, otros, cajas)
                        with self.subTest(laboratorio=lab, cables=f"{a}-{z} y {b}-{w}"):
                            self.assertLess(
                                solape, 12,
                                f"los cables {a}-{z} y {b}-{w} salen de {rol} pegados: "
                                f"{solape:.1f} px dibujados como una sola línea")


class ElCableVaPorLaRecta(unittest.TestCase):
    """Un cable sin nada en medio se dibuja de punta a punta, no en escuadra (ADR 0056)."""

    def test_el_cable_entre_dos_areas_es_una_recta(self):
        """El cortafuegos y su switch se ven de un vistazo: una sola línea, sin codos.

        Rodeando, ese enlace daba la vuelta al plano —medido antes: 2,4 veces la
        distancia recta—, y el ojo leía un camino que el cable no hace. No basta con
        que haya un `<line`: se mide la geometría, un solo tramo y sin codo, y se
        comprueba que la recta no tacha ni un símbolo ajeno ni un nombre, que es
        justo lo que la escuadra estaba evitando.
        """
        lab = laboratorio("i_acme_zonas_y_cortafuegos")
        svg = plano.plano(lab, "topologia")
        simbolos = cajas_de_los_simbolos(svg, lab)
        nombres = cajas_de_los_rotulos(svg)
        cortafuegos = [((a, z), tramos) for (a, z), tramos in tramos_de_los_cables(svg)
                       if "fwe1" in (a, z) or "fwi2" in (a, z)]
        self.assertGreaterEqual(len(cortafuegos), 4, "faltan cables de los cortafuegos")
        for (a, z), tramos in cortafuegos:
            with self.subTest(cable=f"{a}-{z}"):
                self.assertEqual(1, len(tramos), f"el cable {a}-{z} sale con codos")
                self.assertTrue(_tramos_en_recta(tramos),
                                f"el cable {a}-{z} no va en línea recta")
                for tramo in tramos:
                    for rol, caja in simbolos.items():
                        if rol in (a, z):
                            continue
                        self.assertIsNone(recorte(tramo, caja),
                                          f"la recta {a}-{z} tacha el símbolo de {rol}")
                    for x0, y0, x1, y1, texto in nombres:
                        self.assertIsNone(recorte(tramo, (x0, y0, x1, y1)),
                                          f"la recta {a}-{z} tacha el nombre {texto!r}")

    def test_ningun_cable_recto_tacha_nada(self):
        """La recta se elige sólo cuando el camino está libre; si no, se mide un fallo.

        Una recta que atraviesa un símbolo o un nombre no es un atajo: es un cable que
        pasa por dentro de un equipo y un nombre que deja de leerse. Se compara cada
        tramo recto con las cajas de los símbolos ajenos y de los nombres de todo el
        plano, no con su propia punta: el cable nace en ella y tocarla no tacha nada.
        """
        for lab in todos_los_laboratorios():
            declaracion = laboratorio(lab)
            svg = plano.plano(declaracion, "topologia")
            simbolos = cajas_de_los_simbolos(svg, declaracion)
            nombres = cajas_de_los_rotulos(svg)
            for (a, z), tramos in tramos_de_los_cables(svg):
                if not _tramos_en_recta(tramos):
                    continue
                for tramo in tramos:
                    for rol, caja in simbolos.items():
                        if rol in (a, z):
                            continue
                        with self.subTest(laboratorio=lab, cable=f"{a}-{z}", equipo=rol):
                            self.assertIsNone(recorte(tramo, caja),
                                              f"la recta {a}-{z} tacha el símbolo de {rol}")
                    for x0, y0, x1, y1, texto in nombres:
                        with self.subTest(laboratorio=lab, cable=f"{a}-{z}", nombre=texto):
                            self.assertIsNone(recorte(tramo, (x0, y0, x1, y1)),
                                              f"la recta {a}-{z} tacha el nombre {texto!r}")

    def test_la_escuadra_sigue_para_esquivar(self):
        """La recta no se impone: si hay algo en medio, el cable sigue rodeando.

        La forma no se adivina por la etiqueta del trazo: un cable recto con puente
        también se escribe con `path`, y contarlo como rodeo dejaba pasar justo el
        caso que esta prueba promete cubrir. Se mira la geometría —si sus tramos
        siguen una sola recta— y se exige que convivan rectas y escuadras: la recta
        tacha lo que hay en medio, y el rodeo lo esquiva conservando el ángulo recto
        (ADR 0056).
        """
        svg = plano.plano(laboratorio("i_acme_zonas_y_cortafuegos"), "topologia")
        formas = ["recta" if _tramos_en_recta(tramos) else "rodeo"
                  for _, tramos in tramos_de_los_cables(svg)]
        self.assertIn("recta", formas, "ningún cable salió recto")
        self.assertIn("rodeo", formas,
                      "todos los cables salieron rectos: la recta tacha lo que hay en medio")

    def test_un_cable_recto_con_puente_sigue_siendo_recto(self):
        """El arco de un cruce no convierte una recta en un rodeo.

        Se escribe con `path`, y clasificar por la etiqueta la tomaba por una
        escuadra: así la prueba anterior podía dar por buenos rodeos que no existían.
        """
        ajeno = plano._tramos_de([(0.0, 0.0), (100.0, 0.0)])
        dibujo = plano._con_puentes([(50.0, -40.0), (50.0, 40.0)], ajeno)
        self.assertIn("A4.5,4.5", dibujo)
        grupo = f'<g class="cable" data-a="a" data-pa="1" data-z="z" data-pz="2">{dibujo}</g>'
        tramos = tramos_de_los_cables(grupo)[0][1]
        self.assertTrue(_tramos_en_recta(tramos),
                        "un puente hizo parecer rodeo a una recta")


class ElLectorDeCablesLeeLosPuentes(unittest.TestCase):
    """Las pruebas de solapes tienen que ver también los cables dibujados con `path`."""

    def test_un_cable_con_puente_entrega_sus_tramos(self):
        svg = ('<g class="cable" data-a="rta1" data-pa="1" data-z="swa1" data-pz="2">'
               '<path d="M0,0 L10,0 A4.5,4.5 0 0 1 20,0 L20,20" fill="none"/></g>')
        cables = tramos_de_los_cables(svg)
        self.assertEqual(1, len(cables))
        self.assertEqual(3, len(cables[0][1]))
        self.assertEqual(((0.0, 0.0), (10.0, 0.0)), cables[0][1][0])

    def test_el_lector_mide_rectas_codos_y_puentes(self):
        """Las tres formas con que se dibuja un cable entregan sus tramos.

        Demuestra que la colocación de los rótulos ve a los demás cables sea cual
        sea su trazo: si un `line`, un `polyline` o el `path` de un cable con puente
        se quedaran fuera, el rótulo se colocaría sobre una línea que nadie mira.
        """
        recta = '<line x1="0.0" y1="0.0" x2="10.0" y2="0.0"/>'
        codo = '<polyline points="0.0,0.0 10.0,0.0 10.0,5.0"/>'
        puente = '<path d="M0.0,0.0 L10.0,0.0 A4.5,4.5 0 0 1 19.0,0.0 L19.0,5.0"/>'
        self.assertEqual([((0.0, 0.0), (10.0, 0.0))], plano._tramos_del_dibujo(recta))
        self.assertEqual([((0.0, 0.0), (10.0, 0.0)), ((10.0, 0.0), (10.0, 5.0))],
                         plano._tramos_del_dibujo(codo))
        self.assertEqual([((0.0, 0.0), (10.0, 0.0)), ((10.0, 0.0), (19.0, 0.0)),
                          ((19.0, 0.0), (19.0, 5.0))],
                         plano._tramos_del_dibujo(puente))


class TestLosCablesSeCruzanConPuentecito(unittest.TestCase):
    """Dos cables que se cruzan no se empalman: el de arriba salta con un arco.

    Un cruce dibujado como una cruz se lee como un empalme, y un plano de cableado dice
    lo contrario: por ahí pasan dos cables, no uno que gira. El puente es la marca que
    lo distingue sin escribir nada.
    """

    def test_el_cable_de_arriba_salta_sobre_el_de_abajo(self):
        abajo = plano._tramos_de([(0.0, 0.0), (100.0, 0.0)])
        dibujo = plano._con_puentes([(50.0, -40.0), (50.0, 40.0)], abajo)
        self.assertIn("A4.5,4.5", dibujo, "el cruce no lleva puente")
        # El arco empieza y acaba a un radio del cruce, no en él: si no, el puente se
        # dibuja encima del otro cable y sigue pareciendo un empalme.
        self.assertIn("L50.0,-4.5", dibujo)
        self.assertIn("50.0,4.5", dibujo)

    def test_una_ruta_en_u_no_puentea_su_cruce_dos_veces(self):
        """El cruce de la ida no se dibuja también en la vuelta.

        Con una ruta en U, la coordenada del cruce se proyecta sobre los dos tramos
        horizontales: uno pasa por el cruce y el otro no. Sólo el primero lleva puente.
        """
        otro = plano._tramos_de([(50.0, -20.0), (50.0, 20.0)])
        dibujo = plano._con_puentes(
            [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)], otro)
        self.assertEqual(1, dibujo.count("A4.5,4.5"))

    def test_dos_rectas_que_se_cruzan_llevan_su_puente(self):
        """Un cruce entre cables rectos es un cruce: se dibuja el arco.

        Con la recta por defecto (ADR 0056) los cruces ya no son sólo
        horizontal-con-vertical, y reconocer únicamente ése dejaba sin puente los que el
        dibujo nuevo produce más. Se comprueba con dos diagonales que se cortan.
        """
        uno = [((0.0, 0.0), (100.0, 100.0))]
        otro = [((0.0, 100.0), (100.0, 0.0))]
        self.assertEqual([(50.0, 50.0)], plano._cruces(uno, otro))
        # Y dos que comparten punta no se cruzan: se tocan.
        self.assertEqual([], plano._cruces(uno, [((100.0, 100.0), (200.0, 0.0))]))

    def test_un_cruce_de_rectas_se_ve_en_el_plano(self):
        """En el laboratorio de tres routers, el cruce que antes no se marcaba, se marca."""
        lab = laboratorio("e_tres_routers")
        svg = plano.plano(lab, "topologia")
        cables = re.findall(r'<g class="cable" data-a="([^"]+)"[^>]*>(.*?)</g>', svg, re.S)
        con_puente = [a for a, c in cables if "A4.5,4.5" in c]
        self.assertTrue(con_puente, "ningún cable recto salió con su puente")

    def test_dos_cruces_juntos_comparten_un_solo_puente(self):
        """Dos cruces a menos de un puente se saltan con un arco que cubre el grupo.

        Saltar el segundo lo dejaba dibujado como una cruz normal, y quien sigue el
        cable lo confundía con un empalme. El arco tiene que abarcar los dos cruces:
        empieza un radio antes del primero y acaba uno después del último.
        """
        ajenos = plano._tramos_de([(50.0, -40.0), (50.0, 40.0),
                                   (56.0, -40.0), (56.0, 40.0)])
        dibujo = plano._con_puentes([(0.0, 0.0), (100.0, 0.0)], ajenos)
        self.assertEqual(1, dibujo.count("A4.5,4.5"),
                         "los dos cruces juntos llevan un solo puente, no uno solo")
        self.assertIn("L45.5,0.0", dibujo)
        self.assertIn("60.5,0.0", dibujo,
                      "el puente no abarca hasta el segundo cruce del grupo")

    def test_el_modo_cableado_puentea_sus_cables(self):
        """El plano de cableado también marca los cruces.

        `_cable` escribía la línea y sus rótulos sin grupo `cable`, así que el
        transformador no veía ningún cable y los cruces quedaban como empalmes. Se
        comprueba que el modo deja grupos legibles y que, con dos cables que se
        cruzan, el de arriba salta (ADR 0056).
        """
        svg = plano.plano(laboratorio("e_tres_routers"), "cableado")
        grupos = re.findall(r'<g class="cable" data-a="[^"]+"[^>]*>(.*?)</g>', svg, re.S)
        self.assertTrue(grupos, "el cableado no dibuja ningún cable como grupo")
        for grupo in grupos:
            trazos = re.findall(r"<(?:line|path|polyline)\b", grupo)
            self.assertEqual(1, len(trazos), "un cable del cableado quedó con dos trazos")
        uno = plano._cable((0.0, 0.0), (100.0, 0.0), (20, 20), (20, 20), 1, 2)
        dos = plano._cable((50.0, -40.0), (50.0, 40.0), (20, 20), (20, 20), 1, 2)
        salida = plano._puentes_de_cables([
            f'<g class="cable" data-a="a" data-pa="1" data-z="b" data-pz="2">{uno}</g>',
            f'<g class="cable" data-a="c" data-pa="1" data-z="d" data-pz="2">{dos}</g>'])
        self.assertIn("A4.5,4.5", salida[1],
                      "el cruce de dos cables del cableado no lleva puente")

    def test_dos_cables_que_comparten_punta_no_se_puentean(self):
        # Los dos salen del mismo switch: se tocan en la punta, no se cruzan.
        salida = plano._tramos_de([(0.0, 0.0), (100.0, 0.0)])
        dibujo = plano._con_puentes([(0.0, 0.0), (0.0, 100.0)], salida)
        self.assertEqual("", dibujo)

    def test_un_cable_solo_no_lleva_puentes(self):
        self.assertEqual("", plano._con_puentes([(0.0, 0.0), (10.0, 0.0)], []))

    def test_un_cable_recto_cuenta_como_ajeno_para_los_posteriores(self):
        """Un cable dibujado con `line` también se cruza y hay que puentearlo.

        Demuestra que `_puentes_de_cables` guarda los tramos de un cable recto: si no,
        el cable que lo cruza después no lo ve y el plano deja un empalme donde hay dos
        cables que pasan.
        """
        recto = ('<g class="cable" data-a="rta1" data-pa="1" data-z="swa1" data-pz="2">'
                 '<line x1="0.0" y1="0.0" x2="100.0" y2="0.0" stroke="#000" '
                 'stroke-width="1.6" stroke-linecap="round"/></g>')
        vertical = ('<g class="cable" data-a="rta2" data-pa="1" data-z="swa2" data-pz="2">'
                    '<polyline points="50.0,-40.0 50.0,40.0" fill="none"/></g>')
        salida = plano._puentes_de_cables([recto, vertical])
        self.assertEqual(recto, salida[0], "el cable recto no tenía por qué cambiar")
        self.assertIn("A4.5,4.5", salida[1], "el cruce sobre un cable recto no lleva puente")

    def test_un_cable_recto_posterior_se_puentea_y_conserva_sus_rotulos(self):
        """El `line` posterior se sustituye por un `path` sin perder los rótulos del grupo.

        Demuestra las dos mitades del arreglo: un cable recto que cruza a otro se
        puentea igual que un `polyline`, y los `<text>` que comparten su grupo —los
        rótulos de boca cuando no hay modelos de catálogo— siguen en el dibujo.
        """
        vertical = ('<g class="cable" data-a="rta1" data-pa="1" data-z="swa1" data-pz="2">'
                    '<polyline points="50.0,-40.0 50.0,40.0" fill="none"/></g>')
        recto = ('<g class="cable" data-a="rta2" data-pa="1" data-z="swa2" data-pz="2">'
                 '<line x1="0.0" y1="0.0" x2="100.0" y2="0.0" stroke="#000" '
                 'stroke-width="1.6" stroke-linecap="round"/>'
                 '<text x="12.0" y="3.0" font-size="9">p1</text></g>')
        salida = plano._puentes_de_cables([vertical, recto])
        self.assertIn("<path", salida[1])
        self.assertIn("A4.5,4.5", salida[1])
        self.assertIn(">p1</text>", salida[1], "el rótulo del cable se perdió al puentearlo")

    def test_el_plano_del_laboratorio_sigue_siendo_svg_valido(self):
        # El puente cambia `<polyline>` por `<path>`: el dibujo tiene que seguir siendo
        # un SVG que se abre, y con los mismos cables que antes.
        svg = plano.plano(laboratorio(), modo="topologia")
        arbol = xml.etree.ElementTree.fromstring(svg)
        self.assertEqual("svg", arbol.tag.split("}")[-1])
        cables = [g for g in arbol.iter()
                  if (g.get("class") or "") == "cable"]
        self.assertTrue(cables)
        for g in cables:
            # Un cable es un trazo —recto o con puentes—, y sus rótulos al lado.
            trazos = [c for c in g if c.tag.split("}")[-1] in ("polyline", "path", "line")]
            self.assertEqual(1, len(trazos), "un cable quedó con dos trazos")


class TestLosRotulosDeBocaNoLosTachaUnCable(unittest.TestCase):
    """El nombre de una boca se lee aunque un cable pase al lado."""

    def test_ningun_cable_tacha_un_rotulo_de_boca(self):
        """Ningún cable —ni el propio ni el de al lado— parte el nombre de una boca.

        El rótulo se escribe al lado del cable, y con un margen fijo una palabra
        ancha (`ether2`) quedaba partida justo por el cable que la nombraba. Con los
        cables en recta (ADR 0056), el que tacha casi siempre es OTRO: el hermano que
        baja en paralelo, o la diagonal que pasa por el hueco de la derecha. Se mide
        la caja de cada rótulo contra todos los tramos del plano —rectas, codos y
        puentes—, no sólo contra las verticales: un `p3` atravesado por una diagonal
        se lee como un `p8`, y el plano deja de decir qué boca es cuál.
        """
        for lab in todos_los_laboratorios():
            svg = plano.plano(laboratorio(lab), "topologia")
            tramos = [tramo for _, unos in tramos_de_los_cables(svg) for tramo in unos]
            rotulos = cajas_de_los_rotulos(svg, cuerpo=9)
            self.assertTrue(rotulos, f"{lab}: el plano no escribe ningún rótulo de boca")
            for tramo in tramos:
                for x0, y0, x1, y1, texto in rotulos:
                    with self.subTest(laboratorio=lab, rotulo=texto):
                        self.assertIsNone(
                            recorte(tramo, (x0, y0, x1, y1)),
                            f"un cable tacha el rótulo {texto!r}")

    def test_el_rotulo_de_una_boca_no_se_aparta_al_otro_lado_de_su_equipo(self):
        """Un rótulo que se aparta se queda junto a su punta, no sobre el equipo.

        En `e_tres_routers` los tres cables de `swc1` salen hacia abajo. Cuando la
        búsqueda agotaba todos los desplazamientos de un costado antes de mirar el
        otro, `p2` se iba 60 px hacia arriba —por encima del nombre del switch— con un
        hueco limpio a 11 px de costado: el equipo quedaba entre el número y su cable,
        y sin la tabla no se sabía qué boca era. Se exige que los tres rótulos de ese
        switch caigan por debajo del símbolo, del mismo lado por el que sale el cable.
        """
        lab = laboratorio("e_tres_routers")
        svg = plano.plano(lab, "topologia")
        x0, _, x1, abajo = cajas_de_los_simbolos(svg, lab)["swc1"]
        suyos = [caja for caja in cajas_de_los_rotulos(svg, cuerpo=9)
                 if x0 <= (caja[0] + caja[2]) / 2 <= x1 and caja[1] < 220]
        self.assertEqual(3, len(suyos), f"swc1 tiene tres bocas: {suyos}")
        for caja in suyos:
            self.assertGreaterEqual(caja[1], abajo,
                                    f"el rótulo {caja[4]!r} se fue por encima de swc1")

    def test_ningun_rotulo_de_boca_queda_dentro_de_un_simbolo(self):
        """El número de una boca no se esconde bajo el dibujo de un equipo.

        Los símbolos se pintan DESPUÉS de los rótulos y con fondo blanco: uno que cae
        dentro de una caja queda tapado y esa punta se queda sin identificar. Vale para
        el símbolo del propio equipo —el sitio natural del rótulo suele caer dentro— y
        para el del vecino, que es al que llega el cable del otro lado.
        """
        for lab in todos_los_laboratorios():
            declaracion = laboratorio(lab)
            svg = plano.plano(declaracion, "topologia")
            simbolos = cajas_de_los_simbolos(svg, declaracion)
            for caja in cajas_de_los_rotulos(svg, cuerpo=9):
                texto = caja[4]
                for rol, simbolo in simbolos.items():
                    with self.subTest(laboratorio=lab, rotulo=texto, equipo=rol):
                        self.assertFalse(se_pisan(caja[:4], simbolo),
                                         f"el símbolo de {rol} tapa la boca {texto!r}")


class ElPlanoSueltoAlLadoDeLaPagina(unittest.TestCase):
    """El plano va, además, como fichero `.svg` al lado de la página del laboratorio.

    Los dos salen del mismo dibujo —el que produce `plano.plano(lab, "topologia")`— en la
    misma pasada de `./netlabs docs`, así que un fichero distinto del dibujo de hoy es un
    plano viejo, y eso se ve aquí sin abrir la página.
    """

    def test_el_fichero_de_cada_laboratorio_es_su_plano(self):
        for nombre in todos_los_laboratorios():
            fichero = RAIZ / "labs" / nombre / f"{nombre}-topologia.svg"
            esperado = plano.plano(laboratorio(nombre), "topologia").rstrip("\n") + "\n"
            self.assertTrue(fichero.exists(), f"{nombre}: no tiene plano suelto")
            self.assertEqual(fichero.read_text(), esperado, f"{nombre}: plano viejo")

    def test_un_laboratorio_sin_redes_no_tiene_plano_suelto(self):
        # El de control no declara redes: no hay nada que dibujar, y un `.svg` vacío al
        # lado sería un fichero que dice que hay un plano que no existe.
        for carpeta in (RAIZ / "labs").iterdir():
            if carpeta.name in todos_los_laboratorios():
                continue
            self.assertFalse((carpeta / f"{carpeta.name}-topologia.svg").exists())

    def test_el_fichero_lleva_el_mismo_dibujo_que_la_pagina(self):
        for nombre in todos_los_laboratorios():
            pagina = (RAIZ / "labs" / nombre / f"{nombre}.md").read_text()
            dentro = pagina.split("<svg", 1)[1].split("</svg>", 1)[0]
            fichero = (RAIZ / "labs" / nombre / f"{nombre}-topologia.svg").read_text()
            self.assertEqual("<svg" + dentro + "</svg>", fichero.rstrip("\n"), nombre)


class LasSalidasDeCadaSede(unittest.TestCase):
    """Cada sede sale por su cuenta, y el enlace lo dice sin dibujar una nube por sede.

    Las redes con `exit: true` no llevan cable declarado (tienen una sola punta, ADR 0018)
    y tampoco son áreas del plano: dentro de ellas no hay nada que numerar ni que contener.
    Se dibujan como la pata rótulada del router de borde que las alcanza hasta la nube del
    exterior —una sola, la del tránsito del proveedor—, con su nombre y su tramo escritos
    en el enlace. Si el plano no las dibujara, la sede parecería no salir; y si dibujara
    una nube por sede, tres nubes se leerían como tres internets.
    """

    def test_la_salida_del_que_vive_en_la_nube_no_se_dibuja(self):
        # El router del proveedor tiene su pata al mundo DENTRO de la nube: una línea de la
        # nube a la nube no dice nada, y su rótulo caía sobre el cable del tránsito. En `h`
        # la salida cuelga de él, así que no hay enlace de salida que dibujar; en `f` cuelga
        # de los routers de borde, que están fuera, y se dibuja como siempre.
        svg = plano.plano(laboratorio("h_acme_aparatos_de_verdad"), "topologia")
        self.assertEqual(patas_de_salida(svg), [],
                         "la salida del proveedor se dibuja de la nube a la nube")
        self.assertNotIn("Salida a internet", svg)
        self.assertGreaterEqual(len(patas_de_salida(
            plano.plano(laboratorio("f_acme_cuatro_departamentos"), "topologia"))), 2,
            "las salidas de los routers de borde han dejado de dibujarse")

    def test_cada_salida_tiene_su_pata_y_no_cruza_la_de_otra(self):
        lab = laboratorio("f_acme_cuatro_departamentos")
        svg = plano.plano(lab, "topologia")
        areas, equipos = cajas_y_equipos(svg)
        patas = patas_de_salida(svg)
        self.assertGreaterEqual(len(patas), 2, "el laboratorio no tiene dos salidas")
        nube = next(a for a in areas if a["nube"])
        izquierda, derecha, base = base_visible_de_la_nube(nube)
        for tramos in patas:
            arranque, entrada = tramos[0][0], tramos[-1][1]
            with self.subTest(pata=arranque):
                # Entra por la base visible de la nube —el tramo de su contorno, no el
                # borde de su caja: por fuera de él la pata acaba en el blanco—...
                self.assertAlmostEqual(entrada[1], base, delta=1.0,
                                       msg="la pata no entra por la base de la nube")
                self.assertTrue(izquierda <= entrada[0] <= derecha,
                                "la pata no entra por el tramo que la nube enseña por abajo")
                # ...y arranca del techo de un router de borde, por encima de su centro.
                self.assertTrue(
                    any(abs(arranque[0] - e["x"]) < 1.0 and arranque[1] < e["y"]
                        for e in equipos),
                    f"la pata no sale del techo de ningún router: {arranque}")
        # Ni dos salidas entran por el mismo punto: se leerían como una sola repetida.
        entradas = sorted(round(tramos[-1][1][0], 1) for tramos in patas)
        self.assertEqual(len(set(entradas)), len(entradas),
                         f"las salidas entran por el mismo punto: {entradas}")
        # Y la nube es una sola: la información de cada salida vive en su enlace, no en una
        # nube propia; tres nubes se leerían como tres internets.
        self.assertEqual(len([a for a in areas if a["nube"]]), 1,
                         "el plano dibuja más de una nube")

    def test_cada_salida_lleva_su_rotulo_en_el_enlace_de_su_router(self):
        """La salida de una sede no cuelga del centro: va escrita en su enlace.

        El router de borde que se asoma a la salida tiene también una pata en su sede, y eso
        es lo que ata el enlace a su sitio. Se demuestra que cada salida escribe su nombre y
        su tramo en el plano, que el enlace sale del router de ESA sede, y que el tránsito
        del proveedor sigue siendo la única nube, centrada por encima de la empresa.
        """
        lab = laboratorio("f_acme_cuatro_departamentos")
        svg = plano.plano(lab, "topologia")
        areas, equipos = cajas_y_equipos(svg)
        xy = {e["rol"]: (e["x"], e["y"]) for e in equipos}
        # Qué router se asoma a cada salida: el que declara la red de la salida entre sus
        # bocas. Se lee por `patas_declaradas`, que es la única lectura de `networks` que
        # vale para las dos formas: la lista de siempre y el mapa boca->red de un equipo
        # con `model` (iterar ese mapa daría nombres de boca, no redes).
        salidas = {n["name"]: n for n in lab["networks"] if n.get("exit")}
        router_de_salida: dict[str, str] = {}
        for nodo in lab["nodes"]:
            for _boca, nombre in identity.patas_declaradas(nodo):
                if nombre in salidas:
                    router_de_salida[nombre] = nodo["role"]
        self.assertEqual(len(salidas), 2, "el laboratorio no tiene dos salidas")
        arranques = [round(tramos[0][0][0], 1) for tramos in patas_de_salida(svg)]
        for nombre, red in salidas.items():
            rol = router_de_salida[nombre]
            with self.subTest(salida=nombre):
                self.assertIn(f'>{red.get("title") or nombre}</text>', svg,
                              f"falta el rótulo de «{nombre}»")
                self.assertIn(f'>{plano._bloque(red["address"])}</text>', svg,
                              f"falta el tramo de «{nombre}»")
                self.assertIn(rol, xy, f"{rol} no tiene símbolo en el plano")
                self.assertIn(round(xy[rol][0], 1), arranques,
                              f"el enlace de «{nombre}» no sale de {rol}")

        # El tránsito es la única nube y sigue centrado y por encima de la empresa: la
        # banda del techo, por donde se cruzan las dos sedes.
        self.assertEqual(len([a for a in areas if a["nube"]]), 1,
                         "el plano dibuja más de una nube")
        transito = next(a for a in areas if a["nube"])
        empresa = min((a for a in areas if not a["nube"] and a["hijas"]),
                      key=lambda a: a["y"])
        self.assertAlmostEqual(transito["x"] + transito["ancho"] / 2,
                               empresa["x"] + empresa["ancho"] / 2, delta=1.0,
                               msg="el tránsito ya no está centrado sobre la empresa")
        self.assertLessEqual(transito["y"] + transito["alto"], empresa["y"] + 0.5,
                             "el tránsito ya no es una banda por encima de la empresa")

    def test_una_salida_sin_transito_se_dibuja_igual(self):
        """Una sede puede salir a internet sin que el laboratorio declare al proveedor.

        Es el caso de un laboratorio con una sola LAN y su salida: no hay nube a la que
        subir la pata, y sin una vuelta que dibuje el enlace la salida declarada —una red
        válida— desaparecía del plano. Se demuestra que el enlace se dibuja igual, con su
        rótulo, y que el lienzo crece para no recortarlo por el borde.
        """
        lab = {
            "lab": "una_sede_y_su_salida",
            "address_spaces": ["10.0.0.0/8"],
            "networks": [
                {"name": "sede", "address": "10.1.0.0/16", "title": "Sede"},
                {"name": "salida", "address": "172.30.10.0/24", "title": "Salida",
                 "exit": True},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "networks": ["sede", "salida"]},
                {"role": "pst1", "type": "workstation", "networks": ["sede"]},
            ],
            "links": [
                {"a": {"node": "rte1", "port": 1}, "z": {"node": "pst1", "port": 1}},
            ],
        }
        svg = plano.plano(lab, "topologia")
        areas, _ = cajas_y_equipos(svg)
        self.assertFalse([a for a in areas if a["nube"]],
                         "el laboratorio no declara tránsito: no hay nube que dibujar")
        self.assertIn(">Salida</text>", svg, "la salida no se dibuja sin tránsito")
        self.assertIn(f'>{plano._bloque("172.30.10.0/24")}</text>', svg,
                      "falta el tramo de la salida")
        patas = patas_de_salida(svg)
        self.assertEqual(len(patas), 1, f"no hay una pata para la salida: {patas}")
        # Sin nube, la pata sube por encima de la empresa —no hay base por la que entrar—
        # y el lienzo la cuenta: sin contarla, el SVG la recortaría por el borde.
        empresa = min(a["y"] for a in areas if a["hijas"])
        self.assertLess(patas[0][-1][1][1], empresa,
                        "la salida no sube por encima de la empresa")
        caja = re.search(r'<svg[^>]*width="([0-9.]+)" height="([0-9.]+)"', svg)
        tr = re.search(r'<g transform="translate\(([0-9.-]+),([0-9.-]+)\)">', svg)
        self.assertIsNotNone(caja, "el SVG no declara su tamaño")
        self.assertIsNotNone(tr, "el SVG no declara su traslación")
        ancho, alto = float(caja.group(1)), float(caja.group(2))
        dx, dy = float(tr.group(1)), float(tr.group(2))
        rotulos = cajas_de_salida(svg)
        self.assertEqual(len(rotulos), 1, "falta la caja de la salida")
        for rotulo in rotulos:
            self.assertGreaterEqual(rotulo["x"] + dx, -0.5,
                                    "el rótulo de la salida se sale por la izquierda")
            self.assertGreaterEqual(rotulo["y"] + dy, -0.5,
                                    "el rótulo de la salida se sale por arriba")
            self.assertLessEqual(rotulo["x"] + rotulo["ancho"] + dx, ancho + 0.5,
                                 "el rótulo de la salida se sale por la derecha")
            self.assertLessEqual(rotulo["y"] + rotulo["alto"] + dy, alto + 0.5,
                                 "el rótulo de la salida se sale por abajo")

    def test_un_transito_sin_equipos_se_alcanza_con_su_pata(self):
        """Una nube sin equipos nuestros no tiene a qué atar un cable: se entra por su base.

        Es el caso de un tránsito declarado entre dos sedes —el proveedor no está dentro,
        pero las dos se ven por ahí—: sin la pata, la nube quedaba suelta y el plano dejaba
        de decir que esas dos sedes se hablan. Se comprueba que cada router que se asoma
        entra por la base de la nube, y que no hay dos que entren por el mismo punto.
        """
        lab = {
            "lab": "transito_entre_dos_sedes",
            "address_spaces": ["10.0.0.0/8"],
            "networks": [
                {"name": "transito", "address": "203.0.113.0/24", "title": "Transito",
                 "shape": "cloud"},
                {"name": "uno", "address": "10.1.0.0/16", "title": "Sede uno"},
                {"name": "dos", "address": "10.2.0.0/16", "title": "Sede dos"},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "networks": ["uno", "transito"]},
                {"role": "rte2", "type": "router", "networks": ["dos", "transito"]},
                {"role": "pst1", "type": "workstation", "networks": ["uno"]},
                {"role": "pst2", "type": "workstation", "networks": ["dos"]},
            ],
            "links": [
                {"a": {"node": "rte1", "port": 1}, "z": {"node": "pst1", "port": 1}},
                {"a": {"node": "rte2", "port": 1}, "z": {"node": "pst2", "port": 1}},
            ],
        }
        raiz, _, _, _, _ = montar(lab)
        nubes = [r for r in plano._todas(raiz) if r.nube]
        self.assertEqual(len(nubes), 1, "falta la nube del tránsito")
        self.assertFalse(plano._equipos_de(nubes[0]),
                         "el tránsito no debería llevar equipos dentro")
        svg = plano.plano(lab, "topologia")
        areas, equipos = cajas_y_equipos(svg)
        nube = next(a for a in areas if a["nube"])
        izquierda, derecha, base = base_visible_de_la_nube(nube)
        patas = [[(float(a), float(b)) for a, b in
                  (punto.split(",") for punto in m.group(1).split())]
                 for m in re.finditer(r'<polyline points="([^"]*)"', svg)]
        entradas = sorted(round(p[-1][0], 1) for p in patas
                          if abs(p[-1][1] - base) < 0.5 and izquierda <= p[-1][0] <= derecha)
        self.assertEqual(len(entradas), 2, f"faltan patas a la nube: {entradas}")
        self.assertEqual(len(set(entradas)), len(entradas),
                         "dos routers entran en la nube por el mismo punto")
        for rol in ("rte1", "rte2"):
            x = next(e["x"] for e in equipos if e["rol"] == rol)
            # La pata sale del techo del equipo —es suya, no de otro— y entra en la nube
            # en vertical, por el tramo que el contorno enseña por abajo: si el equipo cae
            # fuera de ese tramo, se corre por el carril hasta el borde visible en vez de
            # entrar en el blanco de la caja.
            suya = [p for p in patas
                    if abs(p[0][0] - x) < 0.5 and abs(p[-1][1] - base) < 0.5]
            self.assertEqual(len(suya), 1, f"la pata de {rol} no va de su techo a la nube")
            self.assertTrue(izquierda <= suya[0][-1][0] <= derecha,
                            f"la pata de {rol} no entra por la base visible de la nube")

    def test_un_router_que_solo_tiene_salida_se_dibuja_en_el_techo(self):
        """Un equipo cuya única pata es una salida no vive en ningún área, y se dibuja igual.

        Es válido —un segundo router de la sede que comparte su salida, que es como un
        laboratorio reparte la salida entre dos routers— y el plano se caía al ir a dibujar
        su enlace: no había caja que lo contuviera, así que no tenía posición. Se le da una
        por debajo del techo del dibujo —el exterior—, entera dentro del lienzo: con el
        tránsito declarado la raíz empieza en cero y un símbolo a caballo del techo caía en
        la mitad de arriba, que el mapa cortaba.
        """
        lab = {
            "lab": "router_que_solo_sale",
            "address_spaces": ["10.44.0.0/16"],
            "networks": [
                {"name": "transito", "address": "198.51.100.0/24", "title": "Transito",
                 "shape": "cloud"},
                {"name": "lan", "address": "10.44.1.0/24", "title": "LAN"},
                {"name": "salida", "address": "172.30.10.0/24", "title": "Salida",
                 "exit": True},
            ],
            "nodes": [
                {"role": "swc3", "type": "switch", "networks": ["transito"]},
                {"role": "rte1", "type": "router", "networks": ["transito", "lan", "salida"]},
                {"role": "wsp1", "type": "workstation", "networks": ["lan"]},
                {"role": "rte2", "type": "router", "networks": ["salida"]},
            ],
            "links": [
                {"a": {"node": "rte1", "port": 1}, "z": {"node": "swc3", "port": 1}},
                {"a": {"node": "rte1", "port": 2}, "z": {"node": "wsp1", "port": 1}},
            ],
        }
        svg = plano.plano(lab, "topologia")
        areas, equipos = cajas_y_equipos(svg)
        xy = {e["rol"]: (e["x"], e["y"]) for e in equipos}
        self.assertIn("rte2", xy, "el router que sólo sale no se dibuja")
        lan = next(a for a in areas if a["titulo"] == "LAN")
        self.assertLess(xy["rte2"][1], lan["y"],
                        "el router que sólo sale no se asoma al techo del dibujo")
        # Y entero dentro del lienzo: su caja no puede empezar por encima del cero, que es
        # donde empieza el dibujo (y lo que el mapa dibuja sin trasladar).
        cajas = cajas_de_los_simbolos(svg, lab)
        self.assertGreaterEqual(cajas["rte2"][1], 0.0,
                                "el router que sólo sale se corta por arriba")
        # Y su enlace sale de él: dos patas, una por router, cada una desde su techo.
        patas = patas_de_salida(svg)
        self.assertEqual(len(patas), 2, f"no hay una pata por router: {patas}")
        for rol in ("rte1", "rte2"):
            self.assertTrue(
                any(abs(pata[0][0][0] - xy[rol][0]) < 0.5 for pata in patas),
                f"la pata de {rol} no sale de su símbolo")

    def test_un_aparato_que_solo_tiene_salida_se_dibuja_en_el_techo(self):
        """Un aparato de catálogo cuya única pata es una salida también tiene posición.

        Demuestra el hallazgo de la revisión: la búsqueda de equipos sin área recorría
        las CLAVES de `networks`, que en un aparato es el mapa boca->red, así que buscaba
        `ether1` entre las salidas y no colocaba el router. El plano se caía con un
        `KeyError` al ir a dibujar su enlace, y con él sus documentos y el mapa de NetXMS.
        """
        lab = {
            "lab": "aparato_que_solo_sale",
            "address_spaces": ["10.44.0.0/16"],
            "networks": [
                {"name": "lan", "address": "10.44.1.0/24", "title": "LAN"},
                {"name": "salida", "address": "172.30.10.0/24", "title": "Salida",
                 "exit": True},
            ],
            "nodes": [
                {"role": "rte1", "type": "router", "model": "hEX",
                 "networks": {"ether1": "lan", "ether2": "salida"}},
                {"role": "wsp1", "type": "workstation", "networks": ["lan"]},
                {"role": "rte2", "type": "router", "model": "hEX",
                 "networks": {"ether1": "salida"}},
            ],
            "links": [
                {"a": {"node": "rte1", "port": "ether1"}, "z": {"node": "wsp1", "port": 1}},
            ],
        }
        svg = plano.plano(lab, "topologia")
        areas, equipos = cajas_y_equipos(svg)
        xy = {e["rol"]: (e["x"], e["y"]) for e in equipos}
        self.assertIn("rte2", xy, "el aparato que sólo sale no se dibuja")
        lan = next(a for a in areas if a["titulo"] == "LAN")
        self.assertLess(xy["rte2"][1], lan["y"],
                        "el aparato que sólo sale no se asoma al techo del dibujo")
        # Y su salida se dibuja desde él: una pata por router, la suya incluida.
        patas = patas_de_salida(svg)
        self.assertEqual(len(patas), 2, f"no hay una pata por router: {patas}")
        for rol in ("rte1", "rte2"):
            self.assertTrue(
                any(abs(pata[0][0][0] - xy[rol][0]) < 0.5 for pata in patas),
                f"la pata de {rol} no sale de su símbolo")

    def test_dos_salidas_que_piden_el_mismo_punto_entran_por_puntos_distintos(self):
        """Dos salidas que comparten exterior no pueden entrar por el mismo punto.

        Si los dos routers caen fuera del tramo del exterior, el recorte los manda al mismo
        borde: sus patas se dibujan sobre la misma vertical y sus rótulos en el mismo carril,
        y el plano lee dos veces la misma salida. Se demuestra sobre la geometría pura, con
        el caso extremo —dos salidas pidiendo el mismo punto— y con el tramo tan estrecho
        que no da ni para separarlas.
        """
        enlaces = [{"destino": 100.0, "izquierda": 0.0, "derecha": 200.0},
                   {"destino": 100.0, "izquierda": 0.0, "derecha": 200.0}]
        plano._repartir_entradas(enlaces)
        self.assertNotEqual(enlaces[0]["destino"], enlaces[1]["destino"],
                            "las dos salidas entran por el mismo punto")
        for enlace in enlaces:
            self.assertTrue(0.0 <= enlace["destino"] <= 200.0,
                            "una salida entra fuera del tramo del exterior")

        estrechos = [{"destino": 30.0, "izquierda": 0.0, "derecha": 30.0} for _ in range(3)]
        plano._repartir_entradas(estrechos)
        puntos = sorted(enlace["destino"] for enlace in estrechos)
        self.assertEqual(len(set(puntos)), 3, f"dos salidas comparten punto: {puntos}")
        self.assertGreaterEqual(puntos[0], 0.0, "una salida entra fuera del tramo")
        self.assertLessEqual(puntos[-1], 30.0, "una salida entra fuera del tramo")

    def test_una_pata_a_la_nube_no_atraviesa_otra_nube(self):
        """Una pata que sube a su nube no puede cruzar la caja de otra nube.

        Con dos tránsitos apilados —uno encima del otro, los dos sin equipos dentro—, la
        pata del equipo que se asoma al de arriba subía en vertical por dentro del de abajo,
        y el plano decía que ese equipo está en una red que no es la suya. Se demuestra
        sobre la geometría que dibuja: ningún tramo de la pata entra en la nube que estorba,
        y la pata acaba en la base visible de la suya.
        """
        arriba = plano.Region("respaldo", "Respaldo", "198.51.100.0/24",
                              ipaddress.ip_network("198.51.100.0/24"))
        arriba.nube = True
        arriba.x, arriba.y, arriba.ancho, arriba.alto = 0.0, 0.0, 420.0, 210.0
        abajo = plano.Region("transito", "Transito", "203.0.113.0/24",
                             ipaddress.ip_network("203.0.113.0/24"))
        abajo.nube = True
        abajo.x, abajo.y, abajo.ancho, abajo.alto = 0.0, 240.0, 420.0, 210.0
        # Un router centrado bajo las dos: su vertical sube por el medio de la de abajo.
        dibujo = plano._pata_a_la_nube((210.0, 560.0), arriba, (38.0, 38.0), 2, (abajo,))
        recorrido = re.search(r'points="([^"]*)"', dibujo)
        if recorrido is None:
            self.fail("la pata no se dibuja")
        puntos = [tuple(float(v) for v in par.split(",")) for par in recorrido.group(1).split()]
        self.assertGreater(len(puntos), 4, f"la pata no rodea la nube de abajo: {puntos}")
        for tramo in zip(puntos, puntos[1:]):
            self.assertIsNone(recorte(tramo, (abajo.x, abajo.y,
                                              abajo.x + abajo.ancho, abajo.y + abajo.alto)),
                              f"la pata atraviesa la nube de abajo: {tramo}")
        izquierda, derecha, base = plano._base_de_la_nube(arriba)
        self.assertAlmostEqual(puntos[-1][1], base, delta=0.5,
                               msg="la pata no acaba en la base de su nube")
        self.assertTrue(izquierda <= puntos[-1][0] <= derecha,
                        "la pata entra por fuera de la base visible de su nube")


class CadaCableRotulaSusDosBocas(unittest.TestCase):
    """Cada punta de cable escribe su boca una vez, aunque el primer trazado se descarte."""

    def test_no_quedan_rotulos_de_un_recorrido_descartado(self):
        """El plano no dibuja rótulos de boca de un trazado que luego se cambió.

        Demuestra que se piden los rótulos DESPUÉS de elegir el recorrido: cuando el
        pasillo lateral no estaba libre y se rehacía el cable por otro carril, los del
        trazado perdido se quedaban aparcados y el plano los escribía junto a los buenos,
        como una boca duplicada de un cable que no se dibuja. Cada cable rotula sus dos
        puntas, así que el número de rótulos es exactamente el doble de cables.
        """
        lab = yaml.safe_load((RAIZ / "labs" / "f_acme_cuatro_departamentos" /
                              "f_acme_cuatro_departamentos.yml").read_text())
        svg = plano.plano(lab, "topologia")
        rotulos = re.findall(r'font-size="9" fill="%s"' % re.escape(plano.TENUE), svg)
        # Cada cable rotula sus dos puntas; cada salida a internet, su pata única.
        salidas = [red for red in lab["networks"] if red.get("exit")]
        self.assertEqual(len(rotulos), 2 * len(lab["links"]) + len(salidas),
                         "el plano rotula bocas que no son las de un cable dibujado")


if __name__ == "__main__":
    # Al final del fichero: en mitad, `unittest.main()` arrancaba la ejecución directa
    # antes de definir las clases de debajo y las dejaba sin correr sin que nada lo dijera.
    unittest.main()
