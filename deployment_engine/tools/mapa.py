# PROPÓSITO:   el mapa del laboratorio en lo que observa el sitio (NetXMS), colocado como
#              el plano. La vista tiene su propia topología automática —los equipos
#              repartidos por un algoritmo suyo, que no se parece a nada de lo que
#              dibuja el motor—: aquí se manda un mapa **a medida** en el que cada
#              equipo está donde lo puso el plano y cada red es la caja que el plano
#              dibuja. Así el mapa de la vista y el plano de la documentación son el
#              mismo dibujo, no dos parecidos.
# INVARIANTES: la geometría sale del propio plano (`plano.plano(lab, "topologia")`), que
#              ya lleva la posición de cada cosa en atributos `data-*`: no se recalcula
#              nada aquí, para que no puedan discrepar. Nada de este módulo habla con el
#              API ni escribe: deriva el contenido del mapa y dice si el que hay ya
#              coincide.
#              La vista dibuja los cables **por encima** de todo lo demás, así que un
#              rótulo colocado donde pasa un cable se queda ilegible. Por eso el nombre y
#              el bloque de cada área no van en el rótulo de su caja —que la vista pega
#              arriba a la izquierda, justo donde cruzan los cables que bajan de la red
#              troncal— sino en una caja de texto que se coloca en el primer rincón de su
#              área por el que no pase ningún cable ni se apoye ningún equipo. La
#              colocación es de este módulo, y por eso se puede comprobar por programa
#              (test_mapa) en vez de a ojo.
#              Cada equipo se dibuja con su **icono** —la imagen del propio objeto, que
#              el motor le fija al registrarlo según el tipo de su rol
#              (`converge.netxms_icono_de`); el mapa no la elige, sólo pide el icono—,
#              no con la etiqueta grande de nombre e IP ni con un cartel de texto con sus
#              patas: con veintiséis equipos, una ficha por equipo tapa el dibujo y los
#              cables que pasan por debajo. Cada cable sí lleva sus **dos puertos**
#              —`p1 ether1`— y su nombre queda guardado en la configuración del enlace, sin
#              dibujarse encima del cable.
# LÍMITES:     el dibujo es el del plano, con su lienzo y sus posiciones: este módulo no
#              recalcula geometría ni inventa áreas, y el rótulo de un área se busca siempre
#              dentro de ella; si no cabe, se centra, pero nunca se va a la caja de al lado.
#              Reconoce interfaces por su
#              nombre (`ether<N>`) y equipos por su rol: un equipo cuya interfaz no siga
#              esa convención se dibuja igual pero sin atar, y uno que la vista no conozca
#              no se dibuja. Nada de aquí habla con el API, escribe ni espera.
# VER:         docs/diseno.md §3.4 (el mapa a medida);
#              docs/decisiones/0004-el-mapa-de-la-vista-lo-coloca-el-plano.md y
#              docs/decisiones/0005-el-mapa-dice-lo-que-dice-el-yaml.md

import hashlib
import json
import xml.etree.ElementTree as ET

from identity import cables     # el nombre de un cable se deriva en un solo sitio

# Cómo nombra la vista a las cosas del mapa. Son los números que viajan en el JSON del
# API: el tipo de elemento y, dentro de los adornos, la caja de grupo.
ELEMENTO_OBJETO = 1        # un equipo de la vista
ELEMENTO_ADORNO = 2        # una figura del mapa, no un equipo
ADORNO_CAJA = 0            # la caja de grupo: un rectángulo con su rótulo
ELEMENTO_TEXTO = 5         # una caja de texto: un rótulo suelto

TAMANO_EQUIPO = 100        # hueco de un equipo cuando el plano no dice cuánto ocupa su símbolo
HUECO_MINIMO = 24          # un hueco más pequeño que esto no se ve ni se pincha en la vista

# Cómo se ve el mapa. Los colores van en BGR —la vista los guarda así y los lee así— y
# son de la familia que se lee sobre un fondo claro: la vista pinta el relleno de una caja
# con el color del adorno muy rebajado y su borde entero, y el borde es lo que se ve.
BLANCO, NEGRO = 0xFFFFFF, 0x000000
GRIS_DEL_BORDE = 0x999999      # el filo del rótulo: dice dónde acaba el texto
AZUL_PIZARRA = 0x573B1F        # rgb(31, 59, 87): el cable, oscuro sobre el gris del fondo
TRAZO_CABLE = 2                # la vista pone 4 por defecto: con 2 el cable tapa menos
ESTILO_CABLE = 1               # continua, como el plano
ENRUTADO_CABLE = 1             # recto, como el plano
MODO_ICONO = 0                 # sólo el icono del equipo, sin ficha al lado (la vista: 0 icono, 1 etiqueta, 2 ficha grande)

# Lo que el mapa pide de sí mismo: el color y el trazo de sus cables y cómo se ven sus
# equipos. Sin esto la vista los dibuja con su criterio —un gris ancho y translúcido que se
# pierde en el fondo, y un icono sin dirección— y no hay forma de pedirlo desde fuera.
# El modo de dibujo es el número que la vista llama `MapObjectDisplayMode`: 0 icono, 1
# etiqueta pequeña, 2 etiqueta grande, 3 estado, 4 plano de planta (leído de su código, no
# supuesto). Se pide el **icono**: cada equipo ocupa su hueco del plano y nada más, que con
# veintiséis equipos una ficha por equipo tapa el dibujo y los cables que pasan por debajo.
AJUSTES_DEL_MAPA = {
    "defaultLinkColorSource": 0,          # color propio, no el del estado del enlace
    "defaultLinkColor": AZUL_PIZARRA,
    "defaultLinkWidth": TRAZO_CABLE,
    "defaultLinkStyle": ESTILO_CABLE,
    "defaultLinkRouting": ENRUTADO_CABLE,
    "objectDisplayMode": MODO_ICONO,      # el icono del equipo, sin ficha al lado
}

# Cuánto ocupa un rótulo. La vista mide el texto con la fuente que le digo, así que aquí
# se estima —ancho por letra más su relleno— y se guarda un margen: una estimación corta
# dejaría el rótulo pisando un cable sin que nadie se enterase.
ETIQUETA_FUENTE = 9            # puntos: se lee y deja sitio en áreas de 300 de ancho
ETIQUETA_LETRA = 6.4           # ancho estimado de una letra a esa fuente
ETIQUETA_RELLENO = 20          # el aire de la caja alrededor del texto
ETIQUETA_ALTO = 24
ETIQUETA_MARGEN = 8            # aire entre el rótulo y el borde de su área
ETIQUETA_GUARDA = 4            # de sobra, al comprobar si un cable lo pisa
ETIQUETA_APOYO = 2             # aire entre el nombre de un área y su bloque, debajo
CUADRICULA = 7                 # rincones que se prueban dentro del área, si el primero no vale


def disposicion(svg: str) -> dict:
    """Dónde queda cada cosa en el plano: el lienzo, las áreas y los equipos.

    Se lee de los atributos `data-*` que el propio plano lleva —los mismos que usan las
    pruebas del dibujo—, así que el mapa no puede colocarse en un sitio distinto del que
    el plano enseña. El SVG se lee con el lector XML de la biblioteca estándar y no con
    expresiones, porque el plano escapa al escribir —un rótulo «Ventas & almacén» viaja
    como `Ventas &amp; almacén`— y el lector XML devuelve el texto tal cual, que es lo que
    tiene que leerse en la vista; copiar el atributo crudo enseñaría el escape.
    """
    raiz = ET.fromstring(svg)
    ancho, alto = raiz.get("width"), raiz.get("height")
    if ancho is None or alto is None:
        raise ValueError("el plano no declara su tamaño: no hay mapa que colocar")
    areas, equipos, tamanos, cables_del_plano, salidas = [], {}, {}, [], []
    # Las cajas que el plano dibujó de verdad: una zona sin equipos más ancha que un /30
    # conserva su rectángulo aunque el plano la marque como pasillo, y el mapa tiene que
    # dibujar la misma caja. Se leen las esquinas para emparejarlas con su área.
    dibujadas = set()
    for rect in raiz.iter():
        if rect.tag.split("}")[-1] != "rect" or rect.get("rx") is None:
            continue
        try:
            dibujadas.add((round(float(rect.get("x", "0"))), round(float(rect.get("y", "0"))),
                           round(float(rect.get("width", "0"))),
                           round(float(rect.get("height", "0")))))
        except (TypeError, ValueError):
            continue
    for grupo in raiz.iter():
        atributos = grupo.attrib
        if "data-area" in atributos:
            areas.append({
                "titulo": atributos["data-area"],
                "subred": atributos.get("data-subred", ""),
                "lema": atributos.get("data-lema", ""),
                "x": float(atributos["data-x"]),
                "y": float(atributos["data-y"]),
                "ancho": float(atributos["data-ancho"]),
                "alto": float(atributos["data-alto"]),
                "nube": atributos.get("data-nube") == "1",
                # Un pasillo es el hueco sin equipos que sólo existe para nombrar un
                # cable: el plano lo dibuja como una banda estrecha y el mapa tiene que
                # dibujarlo igual, o los dos /30 del laboratorio vuelven a parecer
                # compartimentos donde no vive nadie.
                "pasillo": atributos.get("data-pasillo") == "1",
                # Si el plano le dibujó caja. Un pasillo estrecho va sin ella; una red
                # vacía que el plano sí encajona, la lleva.
                "caja": (round(float(atributos["data-x"])), round(float(atributos["data-y"])),
                         round(float(atributos["data-ancho"])),
                         round(float(atributos["data-alto"]))) in dibujadas,
            })
        elif "data-salida" in atributos:
            # El rótulo de una salida a internet (`exit: true`): no es un área —dentro
            # de ella no hay nada que numerar—, pero se lee como los demás rótulos,
            # con el nombre de la salida y su tramo, y la vista lo dibuja como una caja
            # de texto. Sin esto el mapa se quedaba sin las salidas, que es media
            # topología del laboratorio.
            salidas.append({
                "titulo": atributos["data-salida"],
                "bloque": atributos.get("data-bloque", ""),
                "x": float(atributos["data-x"]),
                "y": float(atributos["data-y"]),
                "ancho": float(atributos["data-ancho"]),
                "alto": float(atributos["data-alto"]),
            })
        elif "data-rol" in atributos:
            equipos[atributos["data-rol"]] = (float(atributos["data-x"]),
                                              float(atributos["data-y"]))
            # Lo que ocupa el símbolo en el plano: la vista dibuja el equipo en un hueco
            # de ese tamaño, no en uno de 100 que tocaba la cabecera de su área.
            tamanos[atributos["data-rol"]] = (float(atributos.get("data-ancho") or TAMANO_EQUIPO),
                                              float(atributos.get("data-alto") or TAMANO_EQUIPO))
        elif atributos.get("class") == "cable" and "data-a" in atributos:
            cables_del_plano.append({"a": atributos["data-a"], "pa": int(atributos["data-pa"]),
                                     "z": atributos["data-z"], "pz": int(atributos["data-pz"])})
    return {"ancho": float(ancho), "alto": float(alto), "areas": areas, "equipos": equipos,
            "tamanos": tamanos, "cables": cables_del_plano, "salidas": salidas}


def renglones(area: dict) -> list:
    """Los renglones que rotulan un área: el nombre con su prefijo y, debajo, el bloque.

    Van partidos así —y no «nombre» y «bloque entero»— porque manda el renglón más ancho:
    «10.20.55.0 - 10.20.55.255 (/24)» mide 218 px y hay cuatro áreas del repositorio —una
    por cada sede de un laboratorio, y la de un laboratorio pequeño— donde no cabe sin
    pisar un cable, mientras que sin el prefijo mide 167 y sí cabe. El prefijo se lee en el
    primer renglón, junto al nombre, que es donde no estorba.
    """
    if area.get("lema"):
        # Una caja que no es una red del cliente —la nube de Internet— no lleva bloque
        # de direcciones: lleva la leyenda que dice qué es. Un /24 ahí la hacía parecer
        # un segmento más de la casa, que es justo lo que no es.
        return [area["titulo"], area["lema"]]
    if not area["subred"] or area["subred"] == area["titulo"]:
        return [area["titulo"]]
    rango, _, prefijo = area["subred"].partition(" (")
    if not prefijo:
        return [area["titulo"], area["subred"]]
    return [f"{area['titulo']} ({prefijo.rstrip(')')})", rango]


def _partir(linea: str, ancho_max: float) -> list:
    """Parte un renglón por sus espacios hasta que quepa en el ancho del área.

    Un rótulo que no cabe se sale de su caja, y una cabecera fuera de su red miente. Se
    prefiere un renglón más —el bloque de direcciones partido en dos— a un texto que invade
    la red de al lado. Una palabra sola que no quepa no se puede partir: se deja y se avisa
    con el ancho que ocupa, que es lo único honesto que se puede hacer sin cambiar la letra.
    """
    if tamano_de_rotulo(linea)[0] <= ancho_max:
        return [linea]
    lineas, actual = [], ""
    for palabra in linea.split():
        if tamano_de_rotulo(palabra)[0] > ancho_max:
            # Una palabra sola más ancha que el área: se parte por letras. Es feo, pero un
            # texto que se sale de su caja es peor: deja de decir de qué red es.
            if actual:
                lineas.append(actual)
                actual = ""
            trozo = ""
            for letra in palabra:
                if trozo and tamano_de_rotulo(trozo + letra)[0] > ancho_max:
                    lineas.append(trozo)
                    trozo = letra
                else:
                    trozo += letra
            if trozo:
                lineas.append(trozo)
            continue
        prueba = f"{actual} {palabra}".strip()
        if actual and tamano_de_rotulo(prueba)[0] > ancho_max:
            lineas.append(actual)
            actual = palabra
        else:
            actual = prueba
    if actual:
        lineas.append(actual)
    return lineas


def rotulos_de(area: dict) -> tuple:
    """Los rótulos de un área y lo que ocupan juntos: el nombre y, debajo, su bloque.

    Se colocan como un solo bloque —el nombre arriba, el bloque debajo— porque así se leen;
    dos búsquedas por separado acababan con el nombre arriba del área y su bloque al otro
    extremo. Y se busca una sola vez porque lo que ocupa el grupo es lo que hay que
    esquivar: si el grupo cabe en un hueco, cada renglón cabe dentro del grupo. Si un
    renglón no cabe en el ancho del área, se parte antes de medir: el grupo crece a lo alto,
    pero no se sale por la derecha.
    """
    ancho_max = max(1.0, area["ancho"] - 2 * ETIQUETA_MARGEN)
    textos = [trozo for linea in renglones(area) for trozo in _partir(linea, ancho_max)]
    ancho, alto = tamano_del_grupo(textos)
    if ancho > area["ancho"] or alto > area["alto"]:
        # Un rótulo que no cabe no se dibuja a medias: se dice qué área y qué texto no
        # caben. Pintarlo recortado o fuera de su caja sería mentir en el mapa, que es
        # justo lo que estas cabeceras evitan.
        raise ValueError(
            f"el rótulo de «{area['titulo']}» no cabe en su área: mide {ancho}×{alto} "
            f"y el área {area['ancho']}×{area['alto']}"
        )
    return textos, ancho, alto


def tamano_de_rotulo(texto: str) -> tuple:
    """Lo que se estima que ocupa ese rótulo en el mapa: ancho y alto."""
    return round(len(texto) * ETIQUETA_LETRA + ETIQUETA_RELLENO), ETIQUETA_ALTO


def candidatos(area: dict, ancho: float, alto: float) -> list:
    """Dónde puede ir un rótulo: **siempre dentro del área que rotula**.

    Primero la esquina de arriba a la izquierda, que es donde el plano pone sus cabeceras,
    y luego una rejilla por toda el área: en un área grande y muy cableada las esquinas
    pueden quedar debajo de un cable. No se prueba fuera del área: un rótulo que dice de
    qué red es no puede caer en la caja de otra red, porque entonces miente.
    """
    holgura_x = max(0.0, area["ancho"] - ancho)
    if holgura_x >= 2 * ETIQUETA_MARGEN:
        izquierda = area["x"] + ETIQUETA_MARGEN
        derecha = area["x"] + area["ancho"] - ancho - ETIQUETA_MARGEN
    else:
        # El rótulo casi llena el área: se centra en vez de salirse por la derecha.
        izquierda = area["x"] + max(0.0, holgura_x / 2)
        derecha = izquierda
    holgura_y = area["alto"] - alto
    if holgura_y >= 2 * ETIQUETA_MARGEN:
        arriba = area["y"] + ETIQUETA_MARGEN
        abajo = area["y"] + area["alto"] - alto - ETIQUETA_MARGEN
    else:
        arriba = area["y"] + max(0.0, holgura_y / 2)
        abajo = arriba
    medio_y = max(arriba, min(abajo, area["y"] + (area["alto"] - alto) / 2))

    orden = [(izquierda, arriba), (izquierda, area["y"] + 2)]
    # Un rótulo se lee en su esquina: si la esquina está tapada —un switch pegado al borde o
    # el cable que sube a la frontera—, se corre hacia abajo por **el mismo borde
    # izquierdo** antes de cruzar el área. Así todas las cabeceras quedan pegadas a su
    # borde izquierdo y a la misma altura, que es como se leen de un vistazo.
    for paso in range(1, 9):
        orden.append((izquierda, round(arriba + (abajo - arriba) * paso / 9)))
    for paso in range(1, 7):
        orden.append((round(izquierda + (derecha - izquierda) * paso / 6), arriba))
    for fila in range(CUADRICULA):
        for columna in range(CUADRICULA):
            orden.append((round(izquierda + (derecha - izquierda) * columna / (CUADRICULA - 1)),
                          round(arriba + (abajo - arriba) * fila / (CUADRICULA - 1))))
    orden += [(izquierda, abajo), (derecha, abajo), (izquierda, medio_y), (derecha, medio_y)]

    sitios, vistos = [], set()
    for sitio in orden:
        if sitio not in vistos:
            vistos.add(sitio)
            sitios.append(sitio)
    return sitios


def _cuanto_pisa(rectangulo: tuple, cables: list, ocupado: list) -> tuple:
    """Cuánto estorba un rótulo ahí: cables que lo cruzan y área que le quitan.

    Se ordena por lo que más se nota: un cable que cruza el texto lo vuelve ilegible; un
    rótulo encima de otro o de un equipo se lee mal, pero se lee. El área compartida se
    suma para distinguir el sitio que pisa un equipo entero del que sólo roza un borde.
    """
    cruces = sum(1 for uno, otro in cables if corta(rectangulo, uno, otro))
    pisado = 0
    for x, y, ancho, alto in ocupado:
        cruce_x = max(0.0, min(rectangulo[0] + rectangulo[2], x + ancho) - max(rectangulo[0], x))
        cruce_y = max(0.0, min(rectangulo[1] + rectangulo[3], y + alto) - max(rectangulo[1], y))
        pisado += cruce_x * cruce_y
    return cruces, int(pisado)


def sitio_libre(area: dict, ancho: float, alto: float, cables: list, ocupado: list,
                lienzo: tuple | None = None) -> tuple:
    """El rincón del área donde el rótulo no queda tapado por un cable ni por un equipo.

    `cables` son los segmentos que dibuja la vista (`((x, y), (x, y))`) y `ocupado` los
    rectángulos que ya hay puestos. Si no queda ninguno libre se devuelve el que menos pisa
    —el que menos cables cruza y menos área ocupada toca—, no el primero: en una sede
    apretada el primer rincón es justo el que está debajo de un equipo, y devolverlo dejaba
    los títulos solapados. Los sitios fuera del lienzo se descartan.
    """
    sitios = candidatos(area, ancho, alto)
    if lienzo is not None:
        ancho_lienzo, alto_lienzo = lienzo
        sitios = [(x, y) for x, y in sitios
                  if x >= 0 and y >= 0 and x + ancho <= ancho_lienzo and y + alto <= alto_lienzo]
    # La esquina manda. Los cables de la vista son líneas finas y un rótulo se lee igual
    # por encima de una: lo que no se lee es una cabecera arrinconada al fondo del área
    # porque en su esquina pasaba un cable. Así que primero se busca el sitio más cercano
    # a la esquina que no tenga **equipos** encima, y sólo si no hay ninguno se pasa a
    # contar cables.
    for x, y in sitios:
        rectangulo = (x - ETIQUETA_GUARDA, y - ETIQUETA_GUARDA,
                      ancho + 2 * ETIQUETA_GUARDA, alto + 2 * ETIQUETA_GUARDA)
        if _cuanto_pisa(rectangulo, [], ocupado)[1] == 0:
            return x, y
    mejor, mejor_pisada = None, None
    for x, y in sitios:
        rectangulo = (x - ETIQUETA_GUARDA, y - ETIQUETA_GUARDA,
                      ancho + 2 * ETIQUETA_GUARDA, alto + 2 * ETIQUETA_GUARDA)
        pisada = _cuanto_pisa(rectangulo, cables, ocupado)
        if pisada == (0, 0):
            return x, y
        if mejor_pisada is None or pisada < mejor_pisada:
            mejor, mejor_pisada = (x, y), pisada
    if mejor is not None:
        return mejor
    return candidatos(area, ancho, alto)[0]


def hueco_de(donde: dict, rol: str) -> tuple:
    """Lo que ocupa un equipo en la vista: lo que ocupa su símbolo en el plano.

    El hueco era de 100×100 para todos, y el de un puesto llegaba hasta el bloque de
    direcciones de su área: el icono se comía el rótulo que dice qué red es.
    """
    ancho, alto = (donde.get("tamanos") or {}).get(rol) or (TAMANO_EQUIPO, TAMANO_EQUIPO)
    return max(ancho, HUECO_MINIMO), max(alto, HUECO_MINIMO)


def _interfaz(interfaces: dict, rol: str, nombre: str) -> int:
    """El número con el que la vista conoce la interfaz de esa boca, o 0 si no la tiene.

    La vista llama a las interfaces de un equipo como las llama el equipo, tras la
    renombrada del motor: `ether1`, `ether2`… en un equipo sin modelo, y el nombre real
    de la boca (`sfp-sfpplus1`) en un aparato de catálogo. Por eso se busca por **ese**
    nombre, no por un `ether{N}` de fábrica que ya no es su nombre. Una interfaz que la
    vista no haya descubierto —el equipo acaba de registrarse— llega como 0 y el cable se
    dibuja igual, sin atar.
    """
    return int((interfaces.get(rol) or {}).get(nombre) or 0)


def _interfaz_de(interfaces: dict, nodo: dict, punta) -> int:
    """El número de la interfaz de esa punta del cable, o 0 si la vista no la conoce.

    En un aparato RouterOS la boca se llama como la llama el aparato (`ether1`, o el
    nombre real del panel tras la renombrada). En un invitado Linux no: el sistema llama
    `eth0` a su primera tarjeta, y el plano la rotula `p1`, así que buscar `ether1` daba
    siempre 0 y el cable se quedaba sin atar —la vista lo marca y no puede sondearlo—.
    Medido en `j`: los cinco cables a nodos finales, sin atar, con el aparato contestando.

    Se prueban los nombres en orden y se devuelve el primero que la vista conozca; el 0
    sigue siendo un 0 cuando no hay ninguno (un equipo recién dado de alta).
    """
    import identity  # noqa: PLC0415  (los módulos viven en tools/)

    nombres = [identity.nombre_de_routeros(nodo, punta)]
    if not identity.tiene_modelo(nodo) and str(punta).isdigit():
        # tarjeta 1 → eth0, tarjeta 2 → eth1: el núcleo las numera desde cero
        nombres.append(f"eth{int(punta) - 1}")
    for nombre in nombres:
        oid = _interfaz(interfaces, nodo["role"], nombre)
        if oid:
            return oid
    return 0


def _puerto(puerto) -> str:
    """Cómo se rotula una punta del cable: el nombre de su boca, y nada más.

    En un aparato de catálogo es el nombre real (`sfp-sfpplus1`); en un equipo sin modelo
    es su número (`p1`). La interfaz de la vista sigue viajando con el cable —va en el
    número de interfaz del enlace—, pero en el rótulo no: cuatro cables que entran por un
    switch escribían «p1 ether1», «p2 ether2»… tan juntos que se pisaban. Lo que se lee
    es la boca, y es lo que ata el cable con el plano.
    """
    return puerto if isinstance(puerto, str) else f"p{puerto}"


def tamano_del_grupo(textos: list) -> tuple:
    """Lo que ocupa un grupo de renglones: manda el más ancho y el alto es su suma."""
    return (max(tamano_de_rotulo(texto)[0] for texto in textos),
            sum(tamano_de_rotulo(texto)[1] for texto in textos) + ETIQUETA_APOYO * (len(textos) - 1))


def cajas_de_texto(textos: list, x: float, y: float, primero: int) -> list:
    """Las cajas de texto de un grupo de renglones, desde el número de elemento `primero`.

    Enteros: la vista lee la posición con `json_object_get_int32` y un decimal —«70.0»— le
    llega como cero. La caja se queda en la esquina y vuelve a estar debajo de un cable,
    que es justo lo que se viene a arreglar.
    """
    cajas, renglon = [], 0
    for salto, texto in enumerate(textos):
        _, alto_texto = tamano_de_rotulo(texto)
        cajas.append({
            "id": primero + salto, "type": ELEMENTO_TEXTO, "flags": 0,
            "posX": round(x), "posY": round(y + renglon), "TextBox": config_de_rotulo(texto),
        })
        renglon += alto_texto + ETIQUETA_APOYO
    return cajas


def solapan(uno: tuple, otro: tuple) -> bool:
    """¿Se pisan dos rectángulos? (`(x, y, ancho, alto)`)."""
    return not (uno[0] + uno[2] <= otro[0] or otro[0] + otro[2] <= uno[0]
                or uno[1] + uno[3] <= otro[1] or otro[1] + otro[3] <= uno[1])


def corta(rectangulo: tuple, uno: tuple, otro: tuple) -> bool:
    """¿El segmento que va de `uno` a `otro` toca ese rectángulo?

    Recorte de Liang–Barsky: se acorta el segmento contra cada lado del rectángulo y si
    algo queda del segmento, lo toca.
    """
    x, y, ancho, alto = rectangulo
    izquierda, arriba, derecha, abajo = x, y, x + ancho, y + alto
    t0, t1 = 0.0, 1.0
    dx, dy = otro[0] - uno[0], otro[1] - uno[1]
    for avance, distancia in ((-dx, uno[0] - izquierda), (dx, derecha - uno[0]),
                              (-dy, uno[1] - arriba), (dy, abajo - uno[1])):
        if avance == 0:
            if distancia < 0:
                return False
            continue
        cruce = distancia / avance
        if avance < 0:
            if cruce > t1:
                return False
            t0 = max(t0, cruce)
        else:
            if cruce < t0:
                return False
            t1 = min(t1, cruce)
    return True


def config_de_rotulo(texto: str) -> str:
    """La caja de texto que la vista dibuja: el rótulo, con su fondo y su filo.

    La vista guarda esta configuración como un texto —un JSON dentro del JSON del mapa—,
    y es la parte del elemento que dice **qué se lee**.
    """
    return json.dumps({
        "text": texto,
        "backgroundColor": BLANCO, "textColor": NEGRO,
        "borderColor": GRIS_DEL_BORDE, "borderRequired": True,
        "fontSize": ETIQUETA_FUENTE, "drillDownObjectId": 0,
    }, ensure_ascii=False)


def contenido(lab: dict, svg: str, objetos: dict, interfaces: dict | None = None) -> dict:
    """El contenido del mapa: las áreas, los equipos y los cables, donde los pone el plano.

    `objetos` traduce el rol de cada equipo al número con el que la vista lo conoce, e
    `interfaces` trae, por equipo, el nombre de cada una de sus interfaces con el número de
    objeto que la vista le ha dado. Un equipo del plano que no esté en la vista no se dibuja
    —y los cables que salen de él tampoco—, porque un elemento del mapa sin objeto detrás no
    lo acepta la vista. Sin `interfaces` el mapa se dibuja igual, pero sus cables no quedan
    atados a la interfaz de la que salen.
    """
    import identity  # noqa: PLC0415  (los módulos viven en tools/)

    # El mapa se dibuja sobre el laboratorio derivado, como el plano: un nodo sin `type` ni
    # `model` escritos a mano los tiene por su nombre y por su clase, y la boca de un cable
    # se nombra por el nombre real del aparato. Sin esto, el mapa llamaría `pether1` a lo que
    # RouterOS llama `ether1`.
    lab = identity.normalizar(lab)
    donde = disposicion(svg)
    nombres = cables(lab)["per_port"]
    interfaces = interfaces or {}
    elementos, numero, elemento_de = [], 0, {}
    for area in donde["areas"]:
        if area["pasillo"] and not area["caja"]:
            # Un pasillo no lleva caja: en la vista, una caja es un compartimento donde
            # caben equipos, y ahí no hay ninguno. Su nombre se sigue leyendo —lo pone el
            # rótulo de las áreas, más abajo—, pero sin la caja alrededor.
            continue
        numero += 1
        elementos.append({
            "id": numero, "type": ELEMENTO_ADORNO, "decorationType": ADORNO_CAJA,
            "flags": 0, "title": "",
            "posX": round(area["x"]), "posY": round(area["y"]),
            "width": round(area["ancho"]), "height": round(area["alto"]),
        })

    en_donde = {rol: (cx, cy) for rol, (cx, cy) in donde["equipos"].items() if rol in objetos}

    for rol, (cx, cy) in sorted(en_donde.items()):
        ancho_hueco, alto_hueco = hueco_de(donde, rol)
        numero += 1
        elemento_de[rol] = numero
        elementos.append({
            "id": numero, "type": ELEMENTO_OBJETO, "flags": 0,
            "objectId": int(objetos[rol]),
            "posX": round(cx - ancho_hueco / 2), "posY": round(cy - alto_hueco / 2),
            "width": round(ancho_hueco), "height": round(alto_hueco),
        })

    enlaces, trazos = [], []
    import identity  # noqa: PLC0415  (los módulos viven en tools/)
    nodo_de = {n["role"]: n for n in lab["nodes"]}
    for cable in lab.get("links") or []:
        una, punta_a = cable["a"]["node"], cable["a"]["port"]
        otra, punta_z = cable["z"]["node"], cable["z"]["port"]
        if una not in elemento_de or otra not in elemento_de:
            continue
        trazos.append((en_donde[una], en_donde[otra]))
        # La boca con su nombre: el del aparato (`sfp-sfpplus1`) si el equipo declara
        # modelo, o `p{N}` si no. La interfaz que la vista conoce se busca por el nombre
        # de RouterOS de esa boca, que también es el real tras la renombrada del motor.
        boca_a = identity.etiqueta_de_pata(nodo_de[una], punta_a)
        boca_z = identity.etiqueta_de_pata(nodo_de[otra], punta_z)
        # El nombre del cable —`e_swc1p1_rta1p1`, el de su puente— no se dibuja en el mapa:
        # la vista lo pone en el centro del enlace y tapa el cable. Va en la configuración
        # del enlace, que es donde la vista lo guarda sin enseñarlo. Cada punta dice su
        # boca —`sfp-sfpplus1`, `p2`—: la interfaz viaja atada al enlace, sin rótulo, porque
        # en la punta se pisaba con las de al lado.
        nombre_cable = str(nombres.get(una, {}).get(punta_a) or "")
        enlaces.append({
            "element1": elemento_de[una], "element2": elemento_de[otra],
            "interface1": _interfaz_de(interfaces, nodo_de[una], punta_a),
            "interface2": _interfaz_de(interfaces, nodo_de[otra], punta_z),
            "type": 0, "flags": 0,
            "name": "",
            "connectorName1": _puerto(boca_a),
            "connectorName2": _puerto(boca_z),
            "colorSource": 0, "color": 0, "colorProvider": "",
            "config": json.dumps({"dciList": [], "cableName": nombre_cable}, ensure_ascii=False),
        })

    # Los equipos ocupan su hueco. No llevan cartel: la vista ya les pone su etiqueta
    # grande con el nombre y la IP, y un cartel con las patas y el reparto no aportaba y
    # se comía el sitio de las cabeceras de las áreas.
    ocupado = []
    for rol, (cx, cy) in en_donde.items():
        ancho_hueco, alto_hueco = hueco_de(donde, rol)
        ocupado.append((round(cx - ancho_hueco / 2), round(cy - alto_hueco / 2),
                        round(ancho_hueco), round(alto_hueco)))

    # Los rótulos se colocan de la zona más pequeña a la más grande: la pequeña —una sede
    # con su router y su switch, que es casi todo equipo y cable— no tiene dónde elegir, y
    # la grande que la envuelve sí. Al revés, el rótulo del laboratorio se ponía en el
    # primer hueco que encontraba —dentro de una sede— y dejaba a la sede sin sitio.
    puestos = {}
    for indice, area in sorted(enumerate(donde["areas"]), key=lambda par: par[1]["ancho"] * par[1]["alto"]):
        textos, ancho, alto = rotulos_de(area)
        x, y = sitio_libre(area, ancho, alto, trazos, ocupado, (donde["ancho"], donde["alto"]))
        # El rótulo también ocupa sitio: sin apuntarlo aquí, el de un área podía caer
        # encima del de otra —y los títulos se solapaban— porque cada uno sólo esquivaba
        # los cables y los equipos, no los rótulos ya puestos.
        ocupado.append((x, y, ancho, alto))
        puestos[indice] = (textos, x, y)

    for indice in range(len(donde["areas"])):
        textos, x, y = puestos[indice]
        cajas = cajas_de_texto(textos, x, y, numero + 1)
        elementos += cajas
        numero += len(cajas)

    # El rótulo de una salida a internet no rotula un área —no hay caja que rotular—,
    # pero se lee igual que los demás: el nombre de la salida y, debajo, su tramo. Va
    # donde el plano lo dibuja, en la banda que se reservó bajo la nube, y por eso el
    # plano declara su caja en los `data-*` como declara la de cada área.
    for salida in donde["salidas"]:
        cajas = cajas_de_texto([salida["titulo"], salida["bloque"]],
                               salida["x"], salida["y"], numero + 1)
        elementos += cajas
        numero += len(cajas)

    return {
        **AJUSTES_DEL_MAPA,
        "width": round(donde["ancho"]), "height": round(donde["alto"]),
        "elements": elementos, "links": enlaces, "salidas": donde["salidas"],
    }


def texto_de(elemento: dict) -> str:
    """La configuración de una caja de texto, la haya escrito quien la haya escrito.

    Al escribirla viaja en `TextBox` y al leerla vuelve en `config`: la vista no la
    devuelve con el mismo nombre con el que se le manda.
    """
    crudo = elemento.get("config") or elemento.get("TextBox") or ""
    return str(crudo)


def _resumen_elemento(elemento: dict) -> tuple:
    """Lo que de verdad distingue un elemento de otro: dónde y qué enseña.

    El número de elemento no entra —lo reparte quien escribe— y el lienzo tampoco: lo que
    importa es que cada cosa esté en su sitio y sea la que es.
    """
    donde = (elemento.get("type"), int(elemento.get("posX") or 0), int(elemento.get("posY") or 0),
             int(elemento.get("width") or 0), int(elemento.get("height") or 0))
    if int(elemento.get("type") or 0) == ELEMENTO_OBJETO:
        return donde + ("equipo", int(elemento.get("objectId") or 0))
    if int(elemento.get("type") or 0) == ELEMENTO_TEXTO:
        return donde + ("texto", _config_ordenada(elemento))
    return donde + ("adorno", int(elemento.get("decorationType") or 0), str(elemento.get("title") or ""))


def _config_ordenada(elemento: dict) -> str:
    """La configuración de una caja de texto, ordenada: para compararla, no para leerla.

    La vista devuelve el mismo texto que se le mandó, pero con sus claves en su orden y
    sus acentos escapados; ordenada, dos configuraciones iguales se comparan igual.
    """
    crudo = texto_de(elemento)
    if not crudo:
        return ""
    try:
        return json.dumps(json.loads(crudo), sort_keys=True, ensure_ascii=False)
    except ValueError:
        return crudo


def resumen_lienzo(mapa: dict) -> tuple:
    """El tamaño del lienzo, que es parte del dibujo como cualquier otra.

    El lienzo entra en la huella —un mapa con otro `width` o `height` es otro mapa—, así
    que tiene que entrar también en la comparación con el plano. Sin él, un mapa al que
    sólo le habían cambiado `width` o `height` se daba por al día: la huella del deseado
    no cuadraba con la de lo guardado y se tomaba por un sello roto —un `apply` cortado—,
    así que se reescribía el comentario en cada pasada sin que el dibujo llegara a cambiar
    nunca, porque la rama de reparar la huella no toca el lienzo. Con el lienzo dentro,
    ese cambio se lee por lo que es —un ajuste a mano— y el mapa se respeta.
    """
    return (int(mapa.get("width") or 0), int(mapa.get("height") or 0))


def huella(mapa: dict | None) -> str:
    """El dibujo reducido a un número, para saber si alguien lo ha tocado.

    Se calcula sobre lo que se ve —posiciones, tamaños, textos, cables y ajustes— y no
    sobre el texto del JSON: el orden de las claves es cosa de la vista y no inventa un
    cambio. La huella viaja en el comentario del mapa, que es donde el motor deja dicho
    lo que escribió la última vez.
    """
    if not mapa:
        return ""
    contenido = {
        "lienzo": resumen_lienzo(mapa),
        "elementos": sorted(_resumen_elemento(e) for e in mapa.get("elements") or []),
        "cables": _resumen_cableado(mapa),
        "ajustes": resumen_ajustes(mapa),
    }
    return hashlib.sha1(json.dumps(contenido, sort_keys=True, default=str).encode()).hexdigest()


def que_escribir(actual: dict | None, deseado: dict, huella_guardada: str = "",
                 vivos: set | None = None, forzar: bool = False) -> dict:
    """Qué hay que escribir del mapa —el dibujo, su huella o nada— y por qué.

    Manda quien lo ha ajustado a mano: si lo que la vista tiene dibujado no es lo que el
    motor escribió la última vez —su huella viaja en el comentario del mapa—, no se toca,
    porque el `PUT` reemplaza el dibujo entero y se llevaría por delante el trabajo de
    una persona. El reparto del plano se aplica mientras nadie lo haya hecho suyo.

    Devuelve `{"dibujo", "huella", "motivo"}`. Los dos primeros no siempre van juntos, y
    de ahí que la decisión no sea un sí o un no: **el dibujo y su huella se escriben en
    dos peticiones**, así que cualquier corte entre ellas deja el dibujo nuevo con la
    huella vieja —y creer que eso es un ajuste a mano dejaría el mapa congelado—. Por eso,
    cuando el dibujo ya es el del plano, no se reescribe: sólo se pone su huella. Y sin
    huella —un mapa de antes de esta regla— pasa lo mismo: está bien dibujado y le falta
    la marca del motor, que es lo único que falta para protegerlo.

    Un icono que apunta a un objeto que **ya no existe** es un resto, y el mapa se redibuja;
    uno que apunta a un objeto **vivo** que el plano no declara es un equipo ajeno, y ahí manda
    quien lo puso: no se redibuja y se dice cuántos son. Sin la lista de vivos (`censo`) los dos
    casos son indistinguibles y se sigue juzgando por el plano, como antes.
    """
    if not actual:
        return {"dibujo": True, "huella": True, "motivo": "no hay mapa todavía"}
    al_dia = esta_al_dia(actual, deseado)
    cuadra = bool(huella_guardada) and huella(actual) == huella_guardada
    if al_dia:
        if cuadra:
            return {"dibujo": False, "huella": False, "motivo": "ya es el del plano"}
        return {"dibujo": False, "huella": True,
                "motivo": "la huella no cuadraba" if huella_guardada else "faltaba la huella"}
    if _tiene_iconos_muertos(actual, deseado, vivos):
        # Un icono que apunta a un objeto que ya no existe no lo ha puesto nadie a mano: es un
        # resto. Pasa al retirar la ficha de un aparato y volver a darla de alta —la vista deja
        # el icono apuntando al objeto borrado y se lleva por delante sus cables—, y sin esta
        # salida la huella no cuadraría, el mapa se quedaría congelado con el hueco y el motor
        # acusaría a una persona de algo que hizo la propia vista.
        #
        # Se mira por referencias muertas y no por equipos que faltan: al AÑADIR un equipo al
        # plano también «falta» uno en el mapa, y ahí manda quien lo movió a mano —su reparto
        # se respeta y el equipo nuevo entra cuando el mapa se redibuje por otra razón—.
        return {"dibujo": True, "huella": True,
                "motivo": "el mapa conserva iconos de equipos que ya no existen"}
    ajenos = iconos_ajenos(actual, deseado, vivos)
    if ajenos:
        # Un icono que apunta a un objeto VIVO que el plano no declara no es un resto: es un
        # equipo que alguien dio de alta en la vista y colocó en el mapa a mano. Redibujar lo
        # borraría —el `PUT` reemplaza el dibujo entero—, así que manda quien lo puso, igual
        # que con cualquier otro ajuste, y se dice cuántos son.
        return {"dibujo": False, "huella": False,
                "motivo": f"el mapa tiene {ajenos} equipo(s) que este laboratorio no declara"}
    if forzar and not esta_al_dia(actual, deseado):
        # Quien rompe el dibujo, lo redibuja. Cambiar el dibujo de un equipo en la
        # biblioteca de la vista —lo hace el motor cuando el PNG del repositorio cambia
        # (ADR 0055)— deja el mapa sin los iconos que apuntaban al dibujo anterior **y sin
        # sus cables**, y lo deja incompleto sin que nadie lo haya tocado: la huella ya no
        # cuadra y, sin esta salida, el motor lo acusaba de «ajustado a mano» y no volvía a
        # dibujar. Medido en `i`: tras cambiar el dibujo del cortafuegos desaparecieron los
        # dos cortafuegos del mapa y cinco cables, con el `apply` en `changed=0`.
        #
        # Va DESPUÉS de los equipos ajenos: la orden de redibujar es del motor y no alcanza
        # a lo que puso una persona. Un icono vivo que el plano no declara sigue mandando,
        # porque el `PUT` reemplaza el dibujo entero y se lo llevaría por delante.
        return {"dibujo": True, "huella": True,
                "motivo": "la vista se llevó lo que dibujaba una imagen que el motor sustituyó"}
    if cuadra or not huella_guardada:
        # Sin huella no se puede acusar a nadie de haber tocado lo que nadie tocó.
        return {"dibujo": True, "huella": True, "motivo": "el plano ha cambiado"}
    return {"dibujo": False, "huella": False, "motivo": "ajustado a mano"}


def iconos_ajenos(actual: dict | None, deseado: dict | None,
                  vivos: set | None = None) -> int:
    """Cuántos equipos del mapa NO declara el plano y siguen existiendo en la vista.

    Sin la lista de objetos vivos no se puede distinguir un equipo ajeno de un resto, y se
    devuelve 0: el motor no acusa a nadie de lo que no puede saber.
    """
    if not actual or not deseado or vivos is None:
        return 0
    del_plano = {int(e.get("objectId") or 0) for e in deseado.get("elements") or []
                 if int(e.get("type") or 0) == ELEMENTO_OBJETO}
    return sum(1 for oid in _iconos_de_objeto(actual)
               if oid in vivos and oid not in del_plano)


def _iconos_de_objeto(mapa: dict | None) -> list[int]:
    """Los objetos a los que apunta cada icono del mapa, en el orden en que están."""
    return [int(e.get("objectId") or 0) for e in (mapa or {}).get("elements") or []
            if int(e.get("type") or 0) == ELEMENTO_OBJETO]


def _tiene_iconos_muertos(actual: dict | None, deseado: dict | None,
                          vivos: set | None = None) -> bool:
    """¿El mapa que hay conserva iconos de equipos que el plano ya no conoce?

    Se compara por el objeto al que apunta cada icono, no por su número ni por su posición:
    los números los reparte la vista y las posiciones se mueven a mano sin dejar de ser el
    mismo mapa. Un icono que apunta a un objeto que no está entre los equipos del plano es un
    resto de algo que ya no existe, y con él se fueron sus cables.
    """
    if not actual or not deseado:
        return False
    del_plano = {int(e.get("objectId") or 0) for e in deseado.get("elements") or []
                 if int(e.get("type") or 0) == ELEMENTO_OBJETO}
    # Con la lista de vivos, un icono de un equipo que el plano no declara pero que EXISTE en
    # la vista no es un resto: es uno que alguien dio de alta y colocó a mano. Se cuenta
    # aparte (`iconos_ajenos`) y el mapa no se toca. Sin esa lista sólo se puede juzgar por el
    # plano, que es lo que se hacía antes de saber quién está vivo.
    for oid in _iconos_de_objeto(actual):
        if vivos is None:
            if oid not in del_plano:
                return True
        elif oid not in set(vivos):
            return True
    return False


def esta_al_dia(actual: dict | None, deseado: dict) -> bool:
    """¿El mapa que hay ya es el que el plano pide?

    Los enlaces se comparan por los equipos que unen y no por su número: la vista reparte
    los suyos, así que el número de enlace cambia al escribirlos y no significa nada.
    """
    if not actual:
        return False
    if resumen_lienzo(actual) != resumen_lienzo(deseado):
        return False
    if resumen_ajustes(actual) != resumen_ajustes(deseado):
        return False
    if _resumen_elemento_de(actual) != _resumen_elemento_de(deseado):
        return False
    return _resumen_cableado(actual) == _resumen_cableado(deseado)


def resumen_ajustes(mapa: dict) -> tuple:
    """El color y el trazo de los cables: el mapa también cambia cuando cambian ellos."""
    return tuple(int(mapa.get(clave) or 0) for clave in sorted(AJUSTES_DEL_MAPA))


def _resumen_elemento_de(mapa: dict) -> list:
    return sorted(_resumen_elemento(e) for e in mapa.get("elements") or [])


def _nombre_del_cable(enlace: dict) -> str:
    """El nombre que el enlace lleva dentro de su configuración: el de su puente.

    El nombre no viaja en `name` —la vista lo dibuja en el centro del enlace y tapa el
    cable— sino en la configuración, y se lee de ahí: comparar el texto crudo de la
    configuración haría reescribir el mapa cada vez que la vista reordena sus claves.
    """
    crudo = enlace.get("config") or ""
    try:
        return str(json.loads(crudo).get("cableName") or "")
    except (AttributeError, ValueError):
        return str(crudo)


def _resumen_cableado(mapa: dict) -> list:
    """Los cables por lo que dicen: qué equipos unen, por qué interfaz y cómo se llaman.

    El número de enlace no entra —lo reparte la vista— pero sí todo lo que se lee en el
    mapa: sin esto, un mapa con los cables anónimos y con las puntas sueltas se daría por
    bueno y no habría forma de que el nombre del cable llegara a la vista nunca. El nombre
    se compara donde de verdad va —la configuración del enlace—, porque es lo único que
    hace que un nombre borrado o cambiado en la vista se reponga.
    """
    elementos = mapa.get("elements") or []
    nombre = {}
    for elemento in elementos:
        if int(elemento.get("type") or 0) == ELEMENTO_OBJETO:
            nombre[int(elemento.get("id") or 0)] = int(elemento.get("objectId") or 0)
        else:
            nombre[int(elemento.get("id") or 0)] = str(elemento.get("title") or "") or _config_ordenada(elemento)
    lazos = set()
    for enlace in mapa.get("links") or []:
        una = nombre.get(int(enlace.get("element1") or 0))
        otra = nombre.get(int(enlace.get("element2") or 0))
        if una is None or otra is None:
            continue
        # Cada punta viaja con su interfaz y su puerto, así que las dos puntas se ordenan
        # juntas —la vista puede devolver el cable con las puntas cambiadas— pero la
        # interfaz no se despega del equipo del que es: si se ordenaran por separado, un
        # cable con las puntas al revés parecería otro distinto y el mapa se reescribiría
        # en cada pasada.
        puntas = sorted(((str(una), int(enlace.get("interface1") or 0),
                          str(enlace.get("connectorName1") or "")),
                         (str(otra), int(enlace.get("interface2") or 0),
                          str(enlace.get("connectorName2") or ""))))
        # El color propio del cable es un ajuste como los demás: `contenido` escribe
        # `colorSource`, `color` y `colorProvider`, y alguien puede cambiarlos desde la
        # consola. Fuera de la huella, un cambio de color dejaba la huella cuadrando —el
        # siguiente cambio del plano lo borraba— y no se veía ni en la comparación con el
        # deseado, que es la otra mitad de la decisión.
        lazos.add((tuple(puntas), str(enlace.get("name") or ""), _nombre_del_cable(enlace),
                   int(enlace.get("colorSource") or 0), int(enlace.get("color") or 0),
                   str(enlace.get("colorProvider") or "")))
    return sorted(lazos)


def cuerpo(contenido_mapa: dict) -> str:
    """El cuerpo que se le manda a la vista: sólo lo que el API acepta escribir.

    La lectura devuelve claves que la escritura rechaza —`filter` y `linkScript` con nulo—,
    así que aquí sólo viajan las que definen el mapa: el lienzo, su contenido y cómo se
    dibujan sus cables.
    """
    return json.dumps({
        **{clave: contenido_mapa[clave] for clave in AJUSTES_DEL_MAPA},
        "width": contenido_mapa["width"],
        "height": contenido_mapa["height"],
        "elements": contenido_mapa["elements"],
        "links": contenido_mapa["links"],
    }, ensure_ascii=False)
