# PROPÓSITO:   las pruebas del mapa de la vista. Un mapa no se puede probar a ojo: se
#              comprueba que cada equipo queda donde el plano lo dibuja, que cada red es
#              la caja que el plano enseña y que los cables son los del laboratorio; y que
#              un mapa ya escrito no se vuelve a escribir.
# INVARIANTES: ninguna prueba habla con el API ni escribe en el repositorio; corren con
#              la biblioteca estándar (unittest), sin instalar nada.
# VER:         deployment_engine/tools/mapa.py

import ipaddress
import json
import pathlib
import sys
import unittest

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ / "deployment_engine" / "tools"))

import identity  # noqa: E402
import mapa  # noqa: E402
import plano  # noqa: E402

LAB = "e_tres_routers"


def laboratorio(nombre=LAB):
    # Lo derivado va derivado, como en el motor: el tipo sale del nombre del equipo.
    return identity.normalizar(yaml.safe_load((RAIZ / "labs" / nombre / f"{nombre}.yml").read_text()))


def todos_los_laboratorios():
    return sorted(p.parent.name for p in (RAIZ / "labs").glob("*/*.yml")
                  if "networks" in yaml.safe_load(p.read_text()))


def con_vista(lab, cuantos=None):
    """El laboratorio con los equipos de red ya en la vista: rol → número de objeto."""
    donde = mapa.disposicion(plano.plano(lab, "topologia"))
    equipos = [rol for rol in sorted(donde["equipos"])
               if any(n["role"] == rol and n["type"] in ("router", "switch", "firewall")
                      for n in lab["nodes"])]
    return {rol: 300 + i for i, rol in enumerate(equipos[:cuantos])}


def con_vista_toda(lab):
    """El laboratorio con TODOS sus equipos en la vista: también los puestos y servidores.

    Los de red no bastan para comprobar el reparto: el hueco que se comía el bloque de
    direcciones de un área era el de un puesto.
    """
    donde = mapa.disposicion(plano.plano(lab, "topologia"))
    return {rol: 300 + i for i, rol in enumerate(sorted(donde["equipos"]))}


class ElMapaDelLaboratorio(unittest.TestCase):
    def test_un_pasillo_no_se_dibuja_como_un_compartimento(self):
        """El /30 de tránsito es un cable con nombre, no una zona: sin caja en el mapa.

        El plano lo dibuja como banda estrecha y sin equipos; la vista, si le pone una
        caja, dice que ahí cabe una red donde no vive nadie. Se comprueba con el
        laboratorio que tiene pasillos: su caja no está, y su nombre sí se lee.
        """
        nombre = "i_acme_zonas_y_cortafuegos"
        lab = laboratorio(nombre)
        svg = plano.plano(lab, "topologia")
        areas = mapa.disposicion(svg)["areas"]
        pasillos = [a for a in areas if a["pasillo"] and not a["caja"]]
        self.assertTrue(pasillos, "el laboratorio de zonas no tiene pasillos")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        cajas = [e for e in contenido["elements"]
                 if e["type"] == mapa.ELEMENTO_ADORNO and e["decorationType"] == mapa.ADORNO_CAJA]
        # La caja va en todas las áreas menos en los pasillos que el plano dibujó sin
        # rectángulo. Una red vacía más ancha que un /30 conserva la suya: el mapa
        # dibuja la caja que hay en el plano, no la que el nombre del área sugiere.
        self.assertEqual(len(areas) - len(pasillos), len(cajas),
                         "el número de cajas del mapa no es el de áreas sin pasillo")
        textos = [json.loads(mapa.texto_de(e))["text"]
                  for e in contenido["elements"] if e["type"] == mapa.ELEMENTO_TEXTO]
        for pasillo in pasillos:
            self.assertTrue(any(pasillo["titulo"] in t for t in textos),
                            f"el pasillo «{pasillo['titulo']}» se quedó sin nombre")

    def test_una_red_vacia_de_otro_tamano_conserva_su_caja(self):
        """El pasillo de un /24 no es un cable: el plano le dibuja caja y la vista también.

        `pasillo` marca toda área que un router de dos redes deja sin equipos, pero el
        plano sólo deja de encajonar los de dos direcciones: una red vacía de otro tamaño
        sigue siendo un sitio sin nadie todavía. Quitar la caja por el nombre del pasillo
        le habría quitado a la vista el borde que el plano sí dibuja, y ningún laboratorio
        del repositorio declara un pasillo tan ancho, así que sin esta prueba el caso
        quedaría sin mirar hasta que alguien lo escribiera.
        """
        for cidr, sin_caja in (("10.9.0.0/30", True), ("10.9.0.0/24", False)):
            area = plano.Caja("red", "Red del laboratorio",
                              f"10.9.0.0 - 10.9.0.x (/{cidr.split('/')[-1]})")
            area.pasillo = True
            area.cidr = ipaddress.ip_network(cidr)
            area.ancho, area.alto = 300.0, 71.0
            svg = '<svg width="400" height="200">' + plano._area(area) + "</svg>"
            with self.subTest(cidr=cidr):
                self.assertEqual(not sin_caja, mapa.disposicion(svg)["areas"][0]["caja"])
                cajas = [e for e in mapa.contenido(laboratorio(), svg, {})["elements"]
                         if e["type"] == mapa.ELEMENTO_ADORNO]
                self.assertEqual(0 if sin_caja else 1, len(cajas))

    def test_el_mapa_no_necesita_que_el_laboratorio_venga_derivado(self):
        # El mapa recibe el YAML tal y como lo lee Ansible: sin `type` ni `model` en cada
        # nodo, que los pone `por_defecto`. Dibujarlo no puede depender de que alguien lo
        # derive antes —si lo hiciera, llamaría `pether1` a lo que RouterOS llama `ether1`.
        # `f` es el que menos dice: sus nodos no llevan `type` ni `model`, y sus cables van a
        # bocas que sólo se nombran bien sabiendo el aparato.
        crudo = yaml.safe_load((RAIZ / "labs" / "f_acme_cuatro_departamentos"
                                / "f_acme_cuatro_departamentos.yml").read_text())
        derivado = identity.normalizar(crudo)
        svg = plano.plano(derivado, "topologia")
        self.assertEqual(mapa.contenido(crudo, svg, con_vista(derivado)),
                         mapa.contenido(derivado, svg, con_vista(derivado)))

    def test_cada_area_del_plano_es_una_caja_del_mapa(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        donde = mapa.disposicion(svg)
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        cajas = [e for e in contenido["elements"] if e["type"] == mapa.ELEMENTO_ADORNO]
        self.assertEqual(len(cajas), len(donde["areas"]))
        for caja, area in zip(cajas, donde["areas"]):
            self.assertEqual(caja["decorationType"], mapa.ADORNO_CAJA)
            self.assertEqual((caja["posX"], caja["posY"]),
                             (round(area["x"]), round(area["y"])))
            self.assertEqual((caja["width"], caja["height"]),
                             (round(area["ancho"]), round(area["alto"])))
            # La caja va sin rótulo: el nombre y el bloque van en una caja de texto, que es
            # la única que se puede poner donde no pasen los cables.
            self.assertEqual(caja["title"], "")

    def test_cada_area_lleva_su_nombre_y_su_bloque_en_una_caja_de_texto(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        leidos = [json.loads(mapa.texto_de(e))["text"] for e in contenido["elements"]
                  if e["type"] == mapa.ELEMENTO_TEXTO]
        areas = mapa.disposicion(svg)["areas"]
        esperados = [texto for area in areas for texto in mapa.rotulos_de(area)[0]]
        self.assertEqual(sorted(leidos), sorted(esperados))
        # Cada área enseña su nombre y el bloque de direcciones entero, con su prefijo: era
        # lo que no se leía por culpa de los cables.
        for area in areas:
            textos = " · ".join(mapa.renglones(area))
            self.assertIn(area["titulo"], textos)
            if area["subred"] and area["subred"] != area["titulo"]:
                rango, _, prefijo = area["subred"].partition(" (")
                self.assertIn(rango, textos)
                self.assertIn(prefijo.rstrip(")"), textos)

    def test_cada_equipo_de_la_vista_queda_donde_el_plano_lo_pone(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        donde = mapa.disposicion(svg)
        objetos = con_vista(lab)
        contenido = mapa.contenido(lab, svg, objetos)
        equipos = [e for e in contenido["elements"] if e["type"] == mapa.ELEMENTO_OBJETO]
        self.assertEqual(len(equipos), len(objetos))
        for elemento in equipos:
            rol = [r for r, i in objetos.items() if i == elemento["objectId"]][0]
            cx, cy = donde["equipos"][rol]
            ancho, alto = mapa.hueco_de(donde, rol)
            self.assertEqual((elemento["posX"], elemento["posY"]),
                             (round(cx - ancho / 2), round(cy - alto / 2)))
            # Y el hueco es el del símbolo del plano: el de 100 llegaba hasta el bloque de
            # direcciones de su área y se lo comía.
            self.assertEqual((elemento["width"], elemento["height"]), (round(ancho), round(alto)))

    def test_un_equipo_sin_vista_no_se_dibuja_y_sus_cables_tampoco(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        completo = mapa.contenido(lab, svg, con_vista(lab))
        corto = mapa.contenido(lab, svg, con_vista(lab, cuantos=1))
        self.assertLess(len(corto["elements"]), len(completo["elements"]))
        self.assertLess(len(corto["links"]), len(completo["links"]))
        self.assertNotIn("wsp1", [e.get("title") for e in corto["elements"] if e["type"] == mapa.ELEMENTO_ADORNO])

    def test_los_cables_del_mapa_son_los_del_laboratorio(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        objetos = con_vista(lab)
        contenido = mapa.contenido(lab, svg, objetos)
        # Cada cable del laboratorio cuyos dos extremos están en la vista sale una vez.
        elemento_de = {e["objectId"]: e["id"] for e in contenido["elements"]
                       if e["type"] == mapa.ELEMENTO_OBJETO}
        esperados = set()
        for cable in lab["links"]:
            una, otra = cable["a"]["node"], cable["z"]["node"]
            if una in objetos and otra in objetos:
                esperados.add(tuple(sorted((elemento_de[objetos[una]], elemento_de[objetos[otra]]))))
        vistos = {tuple(sorted((l["element1"], l["element2"]))) for l in contenido["links"]}
        self.assertEqual(vistos, esperados)
        self.assertGreater(len(vistos), 0)

    def test_un_mapa_ya_escrito_no_se_vuelve_a_escribir(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        self.assertTrue(mapa.esta_al_dia(contenido, contenido))

    def test_el_mapa_se_reescribe_si_algo_se_movio_o_falta(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))

        movido = json.loads(json.dumps(contenido))
        movido["elements"][0]["posX"] += 40
        self.assertFalse(mapa.esta_al_dia(movido, contenido))

        sin_cable = json.loads(json.dumps(contenido))
        sin_cable["links"] = sin_cable["links"][1:]
        self.assertFalse(mapa.esta_al_dia(sin_cable, contenido))

        sin_equipo = json.loads(json.dumps(contenido))
        sin_equipo["elements"] = [e for e in sin_equipo["elements"] if e["id"] != 6]
        self.assertFalse(mapa.esta_al_dia(sin_equipo, contenido))

    def test_el_mapa_ya_esta_al_dia_aunque_la_vista_numere_a_su_manera(self):
        """La vista reparte los números de enlace: eso no puede hacer reescribir el mapa."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        suyo = json.loads(json.dumps(contenido))
        for desplazamiento, enlace in enumerate(suyo["links"], start=1):
            enlace["element1"] += 0  # los elementos son los mismos
            enlace["element2"] += 0
        suyo["elements"] = list(reversed(suyo["elements"]))
        for elemento in suyo["elements"]:
            elemento["id"] += 1000
        for enlace in suyo["links"]:
            enlace["element1"] += 1000
            enlace["element2"] += 1000
        self.assertTrue(mapa.esta_al_dia(suyo, contenido))

    def test_las_posiciones_y_tamanos_viajan_como_enteros(self):
        """La vista lee la posición con `json_object_get_int32`: un decimal le llega como cero.

        Costó verlo: el mapa se escribía con las cajas de texto en «70.0» y la vista las
        dejaba todas en la esquina (0,0), otra vez debajo de los cables. `json.dumps` escribe
        los enteros como enteros, así que basta con que el contenido no lleve decimales.
        """
        for nombre in todos_los_laboratorios():
            contenido = mapa.contenido(laboratorio(nombre),
                                       plano.plano(laboratorio(nombre), "topologia"),
                                       con_vista(laboratorio(nombre)))
            cuerpo = mapa.cuerpo(contenido)
            for entero in (contenido["width"], contenido["height"]):
                self.assertIsInstance(entero, int)
            for elemento in contenido["elements"]:
                for clave in ("id", "type", "flags", "posX", "posY", "width", "height"):
                    if clave in elemento:
                        self.assertIsInstance(elemento[clave], int, f"{nombre}: {clave} de {elemento}")
            # Y el JSON que se escribe tampoco lleva un solo decimal en esas claves.
            for elemento in json.loads(cuerpo)["elements"]:
                for clave in ("posX", "posY", "width", "height"):
                    if clave in elemento:
                        self.assertNotIn(".", repr(elemento[clave]), f"{nombre}: {clave} decimal")

    def test_el_cuerpo_lleva_solo_lo_que_la_vista_acepta_escribir(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        cuerpo = json.loads(mapa.cuerpo(mapa.contenido(lab, svg, con_vista(lab))))
        self.assertEqual(sorted(cuerpo), ["defaultLinkColor", "defaultLinkColorSource",
                                          "defaultLinkRouting", "defaultLinkStyle",
                                          "defaultLinkWidth", "elements", "height",
                                          "links", "objectDisplayMode", "width"])
        for prohibida in ("filter", "linkScript", "background", "mapType", "layout"):
            self.assertNotIn(prohibida, cuerpo)
        self.assertTrue(all(v is not None for v in cuerpo.values()))

    def test_el_mapa_dice_como_quiere_sus_cables(self):
        """Sin esto la vista dibuja los cables a su criterio y se pierden en el fondo."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        cuerpo = json.loads(mapa.cuerpo(contenido))
        self.assertEqual(cuerpo["defaultLinkColor"], mapa.AZUL_PIZARRA)
        self.assertEqual(cuerpo["defaultLinkColorSource"], 0)
        self.assertEqual(cuerpo["defaultLinkWidth"], mapa.TRAZO_CABLE)
        self.assertEqual(cuerpo["defaultLinkStyle"], mapa.ESTILO_CABLE)
        self.assertEqual(cuerpo["defaultLinkRouting"], mapa.ENRUTADO_CABLE)
        # El trazo es más fino que el que la vista pone por defecto (0 = el suyo).
        self.assertLess(mapa.TRAZO_CABLE, 4)

    def test_los_equipos_se_dibujan_como_iconos(self):
        """Una ficha de nombre e IP por equipo tapa el dibujo y los cables que pasan debajo."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        cuerpo = json.loads(mapa.cuerpo(mapa.contenido(lab, svg, con_vista(lab))))
        self.assertEqual(cuerpo["objectDisplayMode"], mapa.MODO_ICONO)
        # Los números son los de la vista (`MapObjectDisplayMode`), no se eligen a ojo.
        self.assertEqual(mapa.MODO_ICONO, 0, "0 es el icono; 2 es la ficha grande")

    def test_el_mapa_se_reescribe_si_cambia_el_color_o_el_trazo_de_los_cables(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        for clave, valor in (("defaultLinkColor", 0x111111), ("defaultLinkWidth", 9),
                             ("defaultLinkStyle", 3), ("defaultLinkRouting", 2)):
            otro = json.loads(json.dumps(contenido))
            otro[clave] = valor
            self.assertFalse(mapa.esta_al_dia(otro, contenido), clave)

    def test_un_rotulo_que_cambia_de_texto_hace_reescribir_el_mapa(self):
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        otro = json.loads(json.dumps(contenido))
        caja = [e for e in otro["elements"] if e["type"] == mapa.ELEMENTO_TEXTO][0]
        dentro = json.loads(caja["TextBox"])
        dentro["text"] += " (y algo más)"
        caja["TextBox"] = json.dumps(dentro)
        self.assertFalse(mapa.esta_al_dia(otro, contenido))

    def test_un_mapa_ajustado_a_mano_no_se_pisa(self):
        """Manda quien lo ha movido: el reparto del plano no borra su trabajo."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        sello = mapa.huella(deseado)
        movido = json.loads(json.dumps(deseado))
        movido["elements"][0]["posX"] = movido["elements"][0]["posX"] + 40
        escribir = mapa.que_escribir(movido, deseado, sello)
        self.assertFalse(escribir["dibujo"], "el mapa ajustado a mano se ha reescrito")
        self.assertFalse(escribir["huella"], "se ha sellado un dibujo que no es del motor")
        self.assertEqual(escribir["motivo"], "ajustado a mano")

    def test_la_orden_de_redibujar_no_pisa_lo_que_puso_una_persona(self):
        """Un equipo vivo que el plano no declara manda sobre la orden de redibujar.

        El `PUT` del mapa reemplaza el dibujo entero: si el motor redibujara con la excusa
        de su propia imagen sustituida, se llevaría por delante un equipo que alguien dio
        de alta en la vista y colocó a mano. La orden es del motor y no alcanza a un ajeno.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        sello = mapa.huella(deseado)
        ajeno = json.loads(json.dumps(deseado))
        ajeno["elements"][0]["posX"] = ajeno["elements"][0]["posX"] + 40
        iconos = [e for e in ajeno["elements"] if e.get("type") == 1]
        sobra = {"id": iconos[0]["id"] + 1000, "type": 1, "objectId": 999999,
                 "posX": 10, "posY": 10}
        ajeno["elements"].append(sobra)

        # El censo de vivos es el del laboratorio más el equipo que alguien puso: sin los
        # del plano, el motor los tomaría por restos y la prueba diría otra cosa.
        vivos = {int(e.get("objectId") or 0) for e in deseado["elements"]
                 if int(e.get("type") or 0) == 1} | {999999}
        plan = mapa.que_escribir(ajeno, deseado, sello, vivos=vivos, forzar=True)
        self.assertFalse(plan["dibujo"], "la orden de redibujar ha borrado un equipo ajeno")
        self.assertIn("no declara", plan["motivo"])

    def test_quien_sustituye_el_dibujo_redibuja_el_mapa(self):
        """Un mapa al que le faltan equipos porque la vista se llevó sus iconos se rehace.

        Medido en un laboratorio con cortafuegos: al sustituir el PNG del cortafuegos en la
        biblioteca de la vista, desaparecieron los dos cortafuegos del mapa y cinco cables,
        la huella dejó de cuadrar y el motor lo llamó «ajustado a mano» —su propio destrozo,
        acusando a una persona—. Cuando el motor sabe que sustituyó el dibujo, no pregunta:
        vuelve a dibujar.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        sello = mapa.huella(deseado)
        sin_equipo = json.loads(json.dumps(deseado))
        fuera = [e for e in sin_equipo["elements"] if e.get("type") == 1][0]
        sin_equipo["elements"] = [e for e in sin_equipo["elements"] if e.get("id") != fuera["id"]]
        sin_equipo["links"] = [l for l in sin_equipo["links"]
                               if l.get("element1") != fuera["id"] and l.get("element2") != fuera["id"]]
        sin_equipo["elements"][0]["posX"] = sin_equipo["elements"][0]["posX"] + 40

        sin_forzar = mapa.que_escribir(sin_equipo, deseado, sello)
        self.assertFalse(sin_forzar["dibujo"], "sin orden de redibujar se ha pisado el ajuste")
        self.assertEqual(sin_forzar["motivo"], "ajustado a mano")

        forzado = mapa.que_escribir(sin_equipo, deseado, sello, forzar=True)
        self.assertTrue(forzado["dibujo"], "el motor no ha rehecho el mapa que rompió")
        self.assertIn("imagen que el motor sustituyó", forzado["motivo"])

    def test_un_mapa_con_iconos_de_objetos_que_ya_no_existen_se_redibuja(self):
        """Un resto no es un ajuste: lo dejó la vista al desaparecer el objeto del aparato.

        Medido: al retirar la ficha de cuatro equipos y volver a darla de alta, la vista dejó
        sus cuatro iconos apuntando a objetos borrados y se llevó por delante sus diez cables;
        la huella dejó de cuadrar, el motor concluyó «ajustado a mano» y el mapa se quedó
        congelado con el hueco. El `apply` decía `changed=0`.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        sello = mapa.huella(deseado)
        roto = json.loads(json.dumps(deseado))
        icono = [e for e in roto["elements"] if e.get("type") == 1][0]
        # El aparato renació con otro objeto: el icono sigue apuntando al que ya no está.
        icono["objectId"] = 999999
        roto["links"] = [l for l in roto["links"]
                         if icono["id"] not in (l.get("element1"), l.get("element2"))]
        escribir = mapa.que_escribir(roto, deseado, sello)
        self.assertTrue(escribir["dibujo"], "el mapa con restos se ha quedado congelado")
        self.assertEqual(escribir["motivo"],
                         "el mapa conserva iconos de equipos que ya no existen")

    def test_anadir_un_equipo_no_borra_el_mapa_ajustado_a_mano(self):
        """Añadir un equipo al plano no es un resto: manda quien movió los iconos.

        El equipo nuevo entra cuando el mapa se redibuje por otra razón (el plano cambió o
        nadie lo había tocado); redibujar por su llegada borraría el reparto de una persona.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        con_vista = con_vista_toda(lab)
        deseado = mapa.contenido(lab, svg, con_vista)
        sello = mapa.huella(deseado)
        viejo = json.loads(json.dumps(deseado))
        # Un mapa de antes: le falta el equipo recién añadido al plano y está movido a mano.
        fuera = [e for e in viejo["elements"] if e.get("type") == 1][0]
        viejo["elements"] = [e for e in viejo["elements"] if e.get("id") != fuera["id"]]
        viejo["elements"][0]["posX"] = viejo["elements"][0]["posX"] + 40
        escribir = mapa.que_escribir(viejo, deseado, sello)
        self.assertFalse(escribir["dibujo"], "se ha pisado el mapa de una persona")
        self.assertEqual(escribir["motivo"], "ajustado a mano")

    def test_sin_ajuste_el_mapa_sigue_al_plano(self):
        """La huella guardada distingue «lo tocó una persona» de «cambió el plano»."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        escribir = mapa.que_escribir(None, deseado)
        self.assertTrue(escribir["dibujo"], "sin mapa no se escribe")
        self.assertTrue(escribir["huella"], "el mapa que nace se queda sin su huella")
        escribir = mapa.que_escribir(deseado, deseado, mapa.huella(deseado))
        self.assertFalse(escribir["dibujo"])
        self.assertFalse(escribir["huella"])
        self.assertEqual(escribir["motivo"], "ya es el del plano")
        otro = json.loads(json.dumps(deseado))
        otro["elements"][0]["posX"] = otro["elements"][0]["posX"] + 40
        escribir = mapa.que_escribir(deseado, otro, mapa.huella(deseado))
        self.assertTrue(escribir["dibujo"], "el plano ha cambiado y no se escribe")
        self.assertTrue(escribir["huella"], "el dibujo nuevo se queda con la huella vieja")
        self.assertEqual(escribir["motivo"], "el plano ha cambiado")

    def test_un_mapa_que_ya_es_el_del_plano_sin_huella_recibe_solo_su_huella(self):
        """Un mapa de antes de la huella ya no se queda sin proteger.

        Demuestra que un mapa antiguo que ya coincide con el plano recibe su primera huella:
        antes sólo se sellaba junto con un cambio del dibujo, así que la pasada siguiente al
        actualizar el motor salía sin operaciones y el primer ajuste manual que viniera
        después se borraba como si el mapa siguiera siendo antiguo.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        escribir = mapa.que_escribir(deseado, deseado, "")
        self.assertFalse(escribir["dibujo"], "se ha reescrito un mapa que ya es el del plano")
        self.assertTrue(escribir["huella"], "el mapa sigue sin su huella")
        self.assertEqual(escribir["motivo"], "faltaba la huella")

    def test_una_escritura_cortada_entre_el_dibujo_y_la_huella_no_congela_el_mapa(self):
        """El dibujo y su huella van en dos peticiones: un corte entre ellas es reparable.

        Demuestra que un `apply` interrumpido después de escribir el dibujo no se lee como
        un ajuste a mano: el dibujo ya es el del plano, así que se vuelve a dejar sólo la
        huella en vez de dar el mapa por ajeno y no tocarlo nunca más.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        escribir = mapa.que_escribir(deseado, deseado, mapa.huella(deseado) + "vieja")
        self.assertFalse(escribir["dibujo"], "un corte se ha leído como un ajuste a mano")
        self.assertTrue(escribir["huella"], "el mapa se queda con la huella vieja")
        self.assertEqual(escribir["motivo"], "la huella no cuadraba")
        # Y lo que sí es un ajuste a mano se sigue sin tocar, aunque el corte se parezca.
        otro = json.loads(json.dumps(deseado))
        otro["links"][0]["color"] = 0xFF0000
        escribir = mapa.que_escribir(otro, deseado, mapa.huella(deseado))
        self.assertFalse(escribir["dibujo"])
        self.assertFalse(escribir["huella"])
        self.assertEqual(escribir["motivo"], "ajustado a mano")

    def test_el_color_de_un_cable_cuenta_en_la_huella_y_en_la_comparacion(self):
        """El color propio de un enlace es un ajuste: cambiarlo protege el mapa.

        Demuestra que `colorSource`, `color` y `colorProvider` —los tres que `contenido`
        escribe en cada enlace— entran en la huella y en la comparación con el plano: sin
        ellos, cambiar el color de un cable a mano dejaba la huella cuadrando y el siguiente
        cambio del plano borraba ese ajuste.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        for clave, valor in (("color", 0xFF0000), ("colorSource", 1), ("colorProvider", "manual")):
            otro = json.loads(json.dumps(deseado))
            otro["links"][0][clave] = valor
            with self.subTest(clave=clave):
                self.assertNotEqual(mapa.huella(otro), mapa.huella(deseado), clave)
                self.assertFalse(mapa.esta_al_dia(otro, deseado), clave)
        # Y el color que el plano escribe no hace reescribir el mapa en cada pasada: lo que
        # se lee de vuelta —el cuerpo que viaja al API— sigue coincidiendo con lo deseado.
        self.assertTrue(mapa.esta_al_dia(json.loads(mapa.cuerpo(deseado)), deseado))

    def test_un_equipo_que_alguien_puso_a_mano_en_el_mapa_no_se_borra(self):
        """Un icono de un objeto VIVO que el plano no declara es un equipo ajeno, no un resto.

        Demuestra la diferencia en la que se apoya `que_escribir`: con la lista de objetos vivos
        de la vista, un equipo dado de alta y colocado a mano sobrevive al `apply` —el `PUT`
        reemplaza el dibujo entero, así que redibujar lo borraría— y se dice cuántos hay. El
        mismo icono apuntando a un objeto que ya no existe sigue siendo un resto: se redibuja.
        """
        lab = laboratorio()
        deseado = mapa.contenido(lab, plano.plano(lab, "topologia"), con_vista_toda(lab))
        otro = json.loads(json.dumps(deseado))
        base = next(e for e in deseado["elements"]
                    if int(e.get("type") or 0) == mapa.ELEMENTO_OBJETO)
        ajeno = json.loads(json.dumps(base))
        ajeno["objectId"], ajeno["id"] = 4242, 9000
        otro["elements"].append(ajeno)
        viven = {int(e["objectId"]) for e in deseado["elements"] if e.get("objectId")} | {4242}
        self.assertEqual(mapa.iconos_ajenos(otro, deseado, viven), 1)
        escribir = mapa.que_escribir(otro, deseado, mapa.huella(deseado), viven)
        self.assertFalse(escribir["dibujo"],
                         "el apply se llevaría por delante el equipo puesto a mano")
        self.assertIn("no declara", escribir["motivo"])
        # El mismo icono, con su objeto ya fuera de la vista, es un resto y no un ajeno.
        escribir = mapa.que_escribir(otro, deseado, mapa.huella(deseado), viven - {4242})
        self.assertTrue(escribir["dibujo"], "un icono de un objeto borrado deja el hueco")

    def test_un_lienzo_cambiado_a_mano_no_hace_reescribir_el_comentario(self):
        """Un mapa al que sólo le cambian el lienzo es un ajuste a mano, no un sello roto.

        Demuestra que el tamaño del lienzo entra en la comparación con el plano: sin él,
        `esta_al_dia` daba por bueno un mapa con otro `width` o `height`, la huella del
        deseado no cuadraba con la guardada y la rama de reparar la huella escribía el
        comentario en cada `apply` sin que el dibujo cambiara nunca —el sello no llegaba a
        coincidir, porque esa rama no toca el lienzo—. Con el lienzo dentro, ese cambio se
        lee por lo que es y el mapa se respeta.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        deseado = mapa.contenido(lab, svg, con_vista_toda(lab))
        for clave in ("width", "height"):
            otro = json.loads(json.dumps(deseado))
            otro[clave] = deseado[clave] + 100
            with self.subTest(clave=clave):
                self.assertNotEqual(mapa.huella(otro), mapa.huella(deseado), clave)
                self.assertFalse(mapa.esta_al_dia(otro, deseado), clave)
                escribir = mapa.que_escribir(otro, deseado, mapa.huella(deseado))
                self.assertFalse(escribir["dibujo"], "se ha pisado el lienzo ajustado a mano")
                self.assertFalse(escribir["huella"], "el comentario se reescribe en cada pasada")
                self.assertEqual(escribir["motivo"], "ajustado a mano")

    def test_ningun_equipo_se_queda_debajo_de_un_rotulo_de_area(self):
        """Un icono encima de la cabecera de su red la tapa: eso sí que no se lee.

        Un cable fino que cruce el texto se admite —la alternativa era arrinconar la
        cabecera al fondo del área—, pero un equipo no: tapa la letra y además miente,
        porque parece dentro de esa red y lo está de la de al lado.
        """
        for nombre in todos_los_laboratorios():
            lab = laboratorio(nombre)
            svg = plano.plano(lab, "topologia")
            donde = mapa.disposicion(svg)
            objetos = con_vista_toda(lab)
            contenido = mapa.contenido(lab, svg, objetos)
            equipos = []
            for rol, (cx, cy) in donde["equipos"].items():
                if rol not in objetos:
                    continue
                ancho, alto = mapa.hueco_de(donde, rol)
                equipos.append((round(cx - ancho / 2), round(cy - alto / 2), round(ancho), round(alto)))
            cajas = [e for e in contenido["elements"] if e["type"] == mapa.ELEMENTO_TEXTO]
            por_area, i = [], 0
            for area in donde["areas"]:
                textos = mapa.rotulos_de(area)[0]
                cajas_area = cajas[i:i + len(textos)]
                i += len(textos)
                # La cabecera es un bloque —título y rango—: sus renglones van pegados a
                # propósito, así que se compara el bloque entero contra los demás.
                x0 = min(c["posX"] for c in cajas_area)
                y0 = min(c["posY"] for c in cajas_area)
                x1 = max(c["posX"] + mapa.tamano_de_rotulo(json.loads(mapa.texto_de(c))["text"])[0]
                         for c in cajas_area)
                y1 = max(c["posY"] + mapa.ETIQUETA_ALTO for c in cajas_area)
                rect = (x0, y0, x1 - x0, y1 - y0)
                for hueco in equipos:
                    self.assertFalse(mapa.solapan(rect, hueco),
                                     f"{nombre}: un equipo tapa «{area['titulo']}»")
                for otro, quien in por_area:
                    self.assertFalse(mapa.solapan(rect, otro),
                                     f"{nombre}: «{area['titulo']}» y «{quien}» se montan")
                por_area.append((rect, area["titulo"]))

    def test_el_rotulo_cae_dentro_del_area_que_rotula(self):
        """El rótulo de un área cae siempre dentro de su área: nunca en la de al lado.

        El de una salida a internet —que no es un área— cae dentro de la banda que el
        plano le declara bajo la nube, y se comprueba con la misma medida: si el mapa
        escribe el nombre de la salida fuera de su banda, acaba encima de la compañía o
        de la propia nube.
        """
        for nombre in todos_los_laboratorios():
            lab = laboratorio(nombre)
            svg = plano.plano(lab, "topologia")
            areas = mapa.disposicion(svg)["areas"]
            objetos = con_vista(lab)
            contenido = mapa.contenido(lab, svg, objetos)
            etiquetas = [e for e in contenido["elements"] if e["type"] == mapa.ELEMENTO_TEXTO]
            esperadas = [(area, texto) for area in areas for texto in mapa.rotulos_de(area)[0]]
            salidas = contenido["salidas"]
            self.assertEqual(len(etiquetas), len(esperadas) + 2 * len(salidas), nombre)
            for caja, (area, texto) in zip(etiquetas, esperadas):
                self.assertEqual(json.loads(mapa.texto_de(caja))["text"], texto, nombre)
                ancho, alto = mapa.tamano_de_rotulo(texto)
                self.assertGreaterEqual(caja["posX"], area["x"], nombre)
                self.assertLessEqual(caja["posX"] + ancho, area["x"] + area["ancho"], nombre)
                self.assertGreaterEqual(caja["posY"], area["y"], nombre)
                self.assertLessEqual(caja["posY"] + alto, area["y"] + area["alto"], nombre)
            # Los rótulos de las salidas van después de los de las áreas, en el mismo
            # orden en que el plano los declara. La vista redondea la posición —un
            # decimal no lo lee—, así que se admite el píxel que puede bailar la caja.
            for i, salida in enumerate(salidas):
                for caja, texto in zip(etiquetas[len(esperadas) + 2 * i:],
                                       (salida["titulo"], salida["bloque"])):
                    self.assertEqual(json.loads(mapa.texto_de(caja))["text"], texto, nombre)
                    ancho, alto = mapa.tamano_de_rotulo(texto)
                    self.assertGreaterEqual(caja["posX"] + 1, salida["x"], nombre)
                    self.assertLessEqual(caja["posX"] + ancho, salida["x"] + salida["ancho"] + 1,
                                         nombre)
                    self.assertGreaterEqual(caja["posY"] + 1, salida["y"], nombre)
                    self.assertLessEqual(caja["posY"] + alto, salida["y"] + salida["alto"] + 1,
                                         nombre)

    def test_dos_rotulos_de_salida_no_se_escriben_uno_sobre_otro(self):
        """Con tres sedes hermanas apiladas, los tres rótulos de salida caen al mismo sitio.

        Los tres routers de borde comparten el techo de la compañía con ochenta píxeles
        entre ellos, y el rótulo de una salida —su nombre y su tramo— mide más de
        doscientos: a la misma altura se escribían uno encima de otro. El plano los
        reparte en filas y el mapa los escribe donde el plano los dibuja; lo que se
        comprueba es que las cajas del mapa no se pisen. Ningún laboratorio del
        repositorio apila tres sedes hermanas, así que el caso se inventa aquí.
        """
        lab = {
            "lab": "tres_sedes_con_salida",
            "address_spaces": ["10.0.0.0/8"],
            "networks": [
                {"name": "transito", "address": "203.0.113.0/24", "title": "Transito",
                 "shape": "cloud"},
                {"name": "ny_salida", "address": "172.30.10.0/24", "title": "Salida NY",
                 "exit": True},
                {"name": "tk_salida", "address": "172.30.20.0/24", "title": "Salida TK",
                 "exit": True},
                {"name": "bs_salida", "address": "172.30.30.0/24", "title": "Salida BS",
                 "exit": True},
                {"name": "ny", "address": "10.20.0.0/16", "title": "Nueva York"},
                {"name": "tk", "address": "10.40.0.0/16", "title": "Tokio"},
                {"name": "bs", "address": "10.60.0.0/16", "title": "Buenos Aires"},
            ],
            "nodes": [
                {"role": "swc3", "type": "switch", "networks": ["transito"] * 3},
                {"role": "rte1", "type": "router",
                 "networks": ["transito", "ny", "ny_salida"]},
                {"role": "rte2", "type": "router",
                 "networks": ["transito", "tk", "tk_salida"]},
                {"role": "rte3", "type": "router",
                 "networks": ["transito", "bs", "bs_salida"]},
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
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        salidas = contenido["salidas"]
        self.assertEqual(len(salidas), 3, "faltan salidas en el mapa")
        # Las cajas que dibujará la vista, no las que el plano declara: lo que se
        # comprueba es que dos rótulos de salida no acaben escritos en el mismo sitio.
        areas = mapa.disposicion(svg)["areas"]
        primeras = sum(len(mapa.rotulos_de(area)[0]) for area in areas)
        cajas = []
        for caja in [e for e in contenido["elements"]
                     if e["type"] == mapa.ELEMENTO_TEXTO][primeras:]:
            texto = json.loads(mapa.texto_de(caja))["text"]
            ancho, alto = mapa.tamano_de_rotulo(texto)
            cajas.append((texto, (caja["posX"], caja["posY"], ancho, alto)))
        self.assertEqual(len(cajas), 2 * len(salidas), "faltan rótulos de salida")
        for indice, (texto, rect) in enumerate(cajas):
            for otro_texto, otro_rect in cajas[indice + 1:]:
                self.assertFalse(mapa.solapan(rect, otro_rect),
                                 f"«{texto}» se escribe sobre «{otro_texto}»")

    def test_el_rotulo_de_una_salida_sin_transito_cae_dentro_del_lienzo(self):
        """El rótulo de una salida sin tránsito se escribe dentro del mapa, no fuera.

        Sin nube declarada, el plano sube el enlace de la salida hasta el borde del dibujo
        y el mapa lee las coordenadas del plano sin aplicarle la traslación con la que se
        escribe el SVG: con el rótulo por encima de la raíz, su `y` era negativa y la vista
        lo dibujaba fuera del lienzo. Se demuestra que toda caja de texto del mapa cabe en
        el lienzo por los cuatro lados, que es lo que la vista no puede corregir sola.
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
        self.assertEqual(len(mapa.disposicion(svg)["salidas"]), 1,
                         "el mapa no ve la salida del plano")
        contenido = mapa.contenido(lab, svg, con_vista_toda(lab))
        cajas = [e for e in contenido["elements"] if e["type"] == mapa.ELEMENTO_TEXTO]
        textos = [json.loads(mapa.texto_de(caja))["text"] for caja in cajas]
        self.assertIn("Salida", textos, "el mapa no escribe el nombre de la salida")
        self.assertIn("172.30.10.0 - 172.30.10.255 (/24)", textos,
                      "el mapa no escribe el tramo de la salida")
        for caja, texto in zip(cajas, textos):
            ancho, alto = mapa.tamano_de_rotulo(texto)
            with self.subTest(texto=texto):
                self.assertGreaterEqual(caja["posX"], 0, f"«{texto}» se sale por la izquierda")
                self.assertGreaterEqual(caja["posY"], 0, f"«{texto}» se sale por arriba")
                self.assertLessEqual(caja["posX"] + ancho, contenido["width"],
                                     f"«{texto}» se sale por la derecha")
                self.assertLessEqual(caja["posY"] + alto, contenido["height"],
                                     f"«{texto}» se sale por abajo")

    def test_el_rotulo_de_cada_area_va_en_su_esquina(self):
        """La cabecera de un área se lee arriba a la izquierda, como la de la primera.

        Antes se probaba la rejilla entera del área y, en cuanto un cable rozaba la esquina,
        el rótulo se iba al otro extremo: la cabecera de una sede aparecía abajo y no había
        forma de saber por qué. Si la esquina está ocupada, se corre por el mismo borde.
        """
        for nombre in todos_los_laboratorios():
            lab = laboratorio(nombre)
            svg = plano.plano(lab, "topologia")
            donde = mapa.disposicion(svg)
            cajas = [e for e in mapa.contenido(lab, svg, con_vista_toda(lab))["elements"]
                     if e["type"] == mapa.ELEMENTO_TEXTO]
            i = 0
            for area in donde["areas"]:
                ancho, _ = mapa.tamano_de_rotulo(mapa.rotulos_de(area)[0][0])
                self.assertLessEqual(cajas[i]["posY"], round(area["y"] + area["alto"] / 2),
                                     f"{nombre}: «{area['titulo']}» se fue a la mitad de abajo")
                self.assertLessEqual(cajas[i]["posX"] + ancho, area["x"] + area["ancho"],
                                     f"{nombre}: «{area['titulo']}» no cabe en su área")
                # Y en la banda de la izquierda: si un cable o un equipo tapan la esquina,
                # el rótulo baja por su borde izquierdo o se corre a lo sumo al centro del
                # área, nunca al otro lado —que es lo que hacía parecer que cada cabecera
                # se colocase donde le daba la gana.
                self.assertLessEqual(cajas[i]["posX"], round(area["x"] + area["ancho"] / 2),
                                     f"{nombre}: «{area['titulo']}» se fue al otro lado")
                i += len(mapa.rotulos_de(area)[0])

    def test_la_unica_nube_es_el_exterior_y_lleva_su_bloque(self):
        """La nube que se dibuja es el exterior, y se identifica con su bloque.

        La nube del proveedor llevaba un lema —«salida a la red pública»— cuando la salida
        a internet era una nube más de la vista (ADR 0015). Desde el ADR 0022 una salida no
        es un área: es el enlace rótulado de su router de borde hasta la nube, así que la
        única nube que se dibuja es el tránsito del proveedor —con sus equipos dentro— y
        ésa sí conserva su bloque, que es su tramo y la identifica. Ninguna salida aparece
        como área, y ninguna área lleva ya leyenda.
        """
        for nombre in todos_los_laboratorios():
            redes = laboratorio(nombre)["networks"]
            titulos_de_salida = {n["title"] for n in redes if n.get("exit")}
            areas = mapa.disposicion(plano.plano(laboratorio(nombre), "topologia"))["areas"]
            for area in [a for a in areas if a["nube"]]:
                with self.subTest(laboratorio=nombre, area=area["titulo"]):
                    self.assertNotIn(area["titulo"], titulos_de_salida,
                                     f"{nombre}: una salida a internet no es un área")
                    self.assertNotEqual(area["subred"], "",
                                        f"{nombre}: «{area['titulo']}» sin bloque")
                    self.assertEqual(area["lema"], "", f"{nombre}: «{area['titulo']}»")

    def test_un_rotulo_mas_ancho_que_su_area_se_parte(self):
        """Si el texto no cabe a lo ancho, se parte y el grupo sigue cabiendo entero."""
        area = {"titulo": "Ventas", "subred": "10.44.1.0 - 10.44.1.255 (/24)",
                "x": 0.0, "y": 0.0, "ancho": 60.0, "alto": 600.0}
        textos, ancho, alto = mapa.rotulos_de(area)
        self.assertLessEqual(ancho, area["ancho"])
        self.assertLessEqual(alto, area["alto"])
        self.assertGreater(len(textos), 2)
        for texto in textos:
            self.assertLessEqual(mapa.tamano_de_rotulo(texto)[0], area["ancho"])

    def test_un_rotulo_que_no_cabe_para_el_mapa(self):
        """Si no cabe ni partido, se para y se dice: no se dibuja fuera de su área."""
        area = {"titulo": "Ventas", "subred": "10.44.1.0 - 10.44.1.255 (/24)",
                "x": 0.0, "y": 0.0, "ancho": 60.0, "alto": 100.0}
        with self.assertRaises(ValueError) as fallo:
            mapa.rotulos_de(area)
        self.assertIn("Ventas", str(fallo.exception))
        self.assertIn("no cabe", str(fallo.exception))

    def test_dos_cajas_de_texto_no_se_pisan(self):
        """Los rótulos se esquivan también entre sí: un título encima de otro no se lee.

        Cada rótulo se apartaba de los cables y de los equipos, pero no de los demás
        rótulos: el título del laboratorio caía sobre el de una sede y ninguna prueba lo
        veía, porque todas comparaban texto contra cable o contra equipo, nunca caja de
        texto contra caja de texto. Se comparan aquí todas entre sí —los títulos de las
        áreas— sobre todos los laboratorios del repositorio.
        """
        for nombre in todos_los_laboratorios():
            lab = laboratorio(nombre)
            svg = plano.plano(lab, "topologia")
            contenido = mapa.contenido(lab, svg, con_vista(lab))
            cajas = []
            for caja in [e for e in contenido["elements"] if e["type"] == mapa.ELEMENTO_TEXTO]:
                texto = json.loads(mapa.texto_de(caja))["text"]
                ancho, alto = mapa.tamano_de_rotulo(texto)
                cajas.append((texto, (caja["posX"], caja["posY"], ancho, alto)))
            self.assertGreater(len(cajas), 1, nombre)
            for indice, (texto, rect) in enumerate(cajas):
                for otro_texto, otro_rect in cajas[indice + 1:]:
                    self.assertFalse(mapa.solapan(rect, otro_rect),
                                     f"{nombre}: «{texto}» se pisa con «{otro_texto}»")

    def test_cada_cable_se_llama_como_en_el_laboratorio_y_dice_sus_dos_puertos(self):
        """El nombre de un cable es el de su puente y sus puntas dicen su puerto.

        El nombre no se inventa aquí: lo deriva `identity`, que es quien también nombra los
        puentes del hipervisor, así que el nombre que se lee en el mapa es el del cable que
        de verdad existe. Y el plano dibuja exactamente los mismos cables, con los mismos
        puertos en las mismas puntas, que es de donde el mapa los lee.
        """
        for nombre in todos_los_laboratorios():
            lab = laboratorio(nombre)
            svg = plano.plano(lab, "topologia")
            objetos = con_vista(lab)
            contenido = mapa.contenido(lab, svg, objetos)
            nombres = identity.cables(lab)["per_port"]
            # Sólo los cables que unen dos equipos que la vista conoce: uno que salga de un
            # equipo sin objeto detrás no se puede dibujar, y el mapa lo deja fuera.
            en_la_vista = [c for c in lab["links"]
                           if c["a"]["node"] in objetos and c["z"]["node"] in objetos]
            self.assertEqual(len(contenido["links"]), len(en_la_vista), nombre)
            por_rol = {n["role"]: n for n in lab["nodes"]}
            for enlace, cable in zip(contenido["links"], en_la_vista):
                una, punta_a = cable["a"]["node"], cable["a"]["port"]
                otra, punta_z = cable["z"]["node"], cable["z"]["port"]
                # El nombre no se dibuja —la vista lo pone en el centro y tapa el cable—
                # pero queda informado en la configuración del enlace.
                self.assertEqual(enlace["name"], "", nombre)
                self.assertEqual(json.loads(enlace["config"])["cableName"],
                                 nombres[una][punta_a], nombre)
                self.assertEqual(json.loads(enlace["config"])["cableName"],
                                 nombres[otra][punta_z], nombre)
                # El rótulo del puerto es el nombre real de la boca en un aparato de
                # catálogo, o `p{N}` en un equipo sin modelo: el mapa lee lo que el plano
                # dibuja, y en el laboratorio migrado ya no dice `p1` donde RouterOS dice
                # `ether1`.
                self.assertEqual(enlace["connectorName1"],
                                 identity.etiqueta_de_pata(por_rol[una], punta_a), nombre)
                self.assertEqual(enlace["connectorName2"],
                                 identity.etiqueta_de_pata(por_rol[otra], punta_z), nombre)

    def test_el_cable_queda_atado_a_la_interfaz_de_la_que_sale(self):
        """Sin esto el cable sólo une dos iconos: no dice por dónde sale ni se puede medir."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        objetos = con_vista(lab)
        interfaces = {rol: {f"ether{n}": 900 + n for n in range(1, 9)} for rol in objetos}
        contenido = mapa.contenido(lab, svg, objetos, interfaces)
        for enlace, cable in zip(contenido["links"], lab["links"]):
            self.assertEqual(enlace["interface1"], 900 + int(cable["a"]["port"]))
            self.assertEqual(enlace["interface2"], 900 + int(cable["z"]["port"]))
        # Y sin interfaces descubiertas el mapa se dibuja igual, pero sin atar.
        sin = mapa.contenido(lab, svg, objetos)
        self.assertTrue(all(e["interface1"] == 0 for e in sin["links"]))

    def test_el_cable_a_un_invitado_linux_se_ata_a_su_eth(self):
        """El invitado llama `eth0` a su primera tarjeta y el plano la rotula `p1`.

        Buscar `ether1` en un nodo final daba 0 y el cable quedaba sin atar: la vista lo
        dibuja pero no puede sondearlo. Medido en `j`: los cinco cables a nodos finales,
        sin atar, con el invitado contestando.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        objetos = con_vista_toda(lab)
        por_rol = {n["role"]: n for n in lab["nodes"]}
        finales = {"workstation", "server"}
        interfaces = {rol: {f"ether{n}": 900 + n for n in range(1, 9)} for rol in objetos}
        for rol, nodo in por_rol.items():
            if nodo["type"] in finales:
                interfaces[rol] = {"eth0": 700 + len(rol), "lo": 1}
        contenido = mapa.contenido(lab, svg, objetos, interfaces)
        atados = []
        for enlace, cable in zip(contenido["links"], lab["links"]):
            for punta, nodo, numero in ((cable["a"], por_rol[cable["a"]["node"]], "interface1"),
                                        (cable["z"], por_rol[cable["z"]["node"]], "interface2")):
                if nodo["type"] in finales:
                    self.assertGreater(enlace[numero], 0, f"{nodo['role']} quedó sin atar")
                    atados.append(nodo["role"])
        self.assertTrue(atados, "el laboratorio de la prueba no tiene nodos finales")

    def test_cambiar_el_nombre_o_la_interfaz_de_un_cable_hace_reescribir_el_mapa(self):
        """Lo que se lee en el mapa cuenta: si no, el nombre no llegaría nunca a la vista."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        objetos = con_vista(lab)
        interfaces = {rol: {f"ether{n}": 900 + n for n in range(1, 9)} for rol in objetos}
        contenido = mapa.contenido(lab, svg, objetos, interfaces)
        self.assertTrue(mapa.esta_al_dia(contenido, contenido))
        for clave, valor in (("name", "e_otro_cable"), ("interface1", 0), ("connectorName2", "p9")):
            otro = json.loads(json.dumps(contenido))
            otro["links"][0][clave] = valor
            self.assertFalse(mapa.esta_al_dia(otro, contenido), clave)
        # Y la vista puede devolver el cable con las puntas cambiadas: es el mismo cable.
        vuelta = json.loads(json.dumps(contenido))
        for enlace in vuelta["links"]:
            enlace["element1"], enlace["element2"] = enlace["element2"], enlace["element1"]
            enlace["interface1"], enlace["interface2"] = enlace["interface2"], enlace["interface1"]
            enlace["connectorName1"], enlace["connectorName2"] = (enlace["connectorName2"],
                                                                  enlace["connectorName1"])
        self.assertTrue(mapa.esta_al_dia(vuelta, contenido))

    def test_un_nombre_de_cable_borrado_o_cambiado_en_la_vista_hace_reescribir_el_mapa(self):
        """El nombre vive en la configuración del enlace: si la vista lo pierde, se repone.

        El nombre no viaja en `name` —va vacío a propósito, para que la vista no lo dibuje
        encima del cable— sino en la configuración. Comparar sólo `name` daba por bueno un
        cable anónimo y el nombre no volvía nunca; aquí se cambia sólo ese campo y el mapa
        tiene que reescribirse.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        for nombre_cable, caso in (("", "borrado"), ("e_otro_cable", "cambiado")):
            otro = json.loads(json.dumps(contenido))
            dentro = json.loads(otro["links"][0]["config"])
            dentro["cableName"] = nombre_cable
            otro["links"][0]["config"] = json.dumps(dentro)
            self.assertFalse(mapa.esta_al_dia(otro, contenido), caso)
        # Y la vista puede devolver la configuración con sus claves en otro orden: es la
        # misma, así que no puede hacer reescribir el mapa en cada pasada.
        vuelta = json.loads(json.dumps(contenido))
        for enlace in vuelta["links"]:
            dentro = json.loads(enlace["config"])
            enlace["config"] = json.dumps(dict(reversed(list(dentro.items()))), ensure_ascii=False)
        self.assertTrue(mapa.esta_al_dia(vuelta, contenido))

    def test_la_punta_del_cable_dice_su_puerto(self):
        """La punta dice el puerto —`p1`, `p2`— y no la interfaz: cuatro juntas se pisaban.

        La interfaz no se pierde: viaja en el número de interfaz del enlace, que es lo que
        la vista necesita para atar la punta al equipo.
        """
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        objetos = con_vista(lab)
        interfaces = {rol: {f"ether{n}": 900 + n for n in range(1, 9)} for rol in objetos}
        contenido = mapa.contenido(lab, svg, objetos, interfaces)
        for enlace, cable in zip(contenido["links"], lab["links"]):
            self.assertEqual(enlace["connectorName1"], f"p{cable['a']['port']}")
            self.assertEqual(enlace["connectorName2"], f"p{cable['z']['port']}")
            self.assertEqual(enlace["interface1"],
                             interfaces[cable["a"]["node"]][f"ether{cable['a']['port']}"])
            self.assertEqual(enlace["interface2"],
                             interfaces[cable["z"]["node"]][f"ether{cable['z']['port']}"])

    def test_la_vista_devuelve_el_rotulo_con_otro_nombre_y_no_por_eso_reescribe(self):
        """Al escribirla viaja en `TextBox`; al leerla vuelve en `config`, como un texto."""
        lab = laboratorio()
        svg = plano.plano(lab, "topologia")
        contenido = mapa.contenido(lab, svg, con_vista(lab))
        suyo = json.loads(json.dumps(contenido))
        for elemento in suyo["elements"]:
            if elemento["type"] == mapa.ELEMENTO_TEXTO:
                elemento["config"] = elemento.pop("TextBox")
                elemento.pop("width", None)
                elemento.pop("height", None)
        self.assertTrue(mapa.esta_al_dia(suyo, contenido))

    def test_un_cable_que_pasa_por_al_lado_no_cuenta_como_que_la_tapa(self):
        rect = (100, 100, 200, 24)
        self.assertTrue(mapa.corta(rect, (0, 112), (400, 112)))       # lo cruza
        self.assertTrue(mapa.corta(rect, (150, 0), (150, 400)))       # lo cruza de arriba abajo
        self.assertTrue(mapa.corta(rect, (120, 110), (180, 118)))     # nace dentro
        self.assertFalse(mapa.corta(rect, (0, 40), (400, 40)))        # pasa por encima
        self.assertFalse(mapa.corta(rect, (0, 300), (400, 300)))      # pasa por debajo
        self.assertFalse(mapa.corta(rect, (0, 0), (60, 200)))         # pasa por fuera

    def test_dos_rectangulos_se_solapan(self):
        self.assertTrue(mapa.solapan((0, 0, 10, 10), (5, 5, 10, 10)))
        self.assertTrue(mapa.solapan((0, 0, 10, 10), (0, 0, 10, 10)))
        self.assertFalse(mapa.solapan((0, 0, 10, 10), (10, 0, 10, 10)))   # se tocan, no se pisan
        self.assertFalse(mapa.solapan((0, 0, 10, 10), (0, 20, 10, 10)))

    def test_todos_los_laboratorios_del_repositorio_tienen_mapa(self):
        for nombre in todos_los_laboratorios():
            lab = laboratorio(nombre)
            svg = plano.plano(lab, "topologia")
            contenido = mapa.contenido(lab, svg, con_vista(lab))
            self.assertTrue(contenido["elements"], f"{nombre} no da ni un elemento de mapa")
            self.assertTrue(mapa.esta_al_dia(contenido, contenido), nombre)

    def test_un_rotulo_con_ampersand_se_lee_sin_el_escape_del_plano(self):
        """El plano escapa `&`, `<` y `>` al escribir; la vista tiene que leerlos tal cual.

        Un área «Ventas & almacén» viaja en el SVG como `Ventas &amp; almacén`. Copiada
        cruda, el mapa enseñaría los caracteres del escape; leída con el lector XML de la
        biblioteca estándar, se lee el nombre de verdad. Se comprueba sobre un SVG pequeño
        hecho a mano, que es la única forma de tener un `&` en un rótulo.
        """
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
               '<g data-area="Ventas &amp; almacén" data-x="10" data-y="10" '
               'data-ancho="80" data-alto="60" data-subred="10.0.0.0/24" data-nube="0"/>'
               '<g data-rol="rte1" data-x="30.0" data-y="30.0"/>'
               '<g class="cable" data-a="rte1" data-pa="1" data-z="rta1" data-pz="1"/>'
               '</svg>')
        donde = mapa.disposicion(svg)
        self.assertEqual(donde["ancho"], 200)
        self.assertEqual(donde["alto"], 100)
        self.assertEqual(donde["areas"][0]["titulo"], "Ventas & almacén")
        self.assertEqual(donde["areas"][0]["subred"], "10.0.0.0/24")
        self.assertEqual(donde["equipos"], {"rte1": (30.0, 30.0)})
        self.assertEqual(donde["cables"], [{"a": "rte1", "pa": 1, "z": "rta1", "pz": 1}])


if __name__ == "__main__":
    unittest.main()
