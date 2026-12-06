# PROPÓSITO:   dibujar el plano de un laboratorio como un plano de red de verdad: las
#              redes son áreas translúcidas, cada clase de equipo tiene su símbolo
#              (router, switch, cortafuegos, servidor, puesto) y el router se sienta en
#              el cruce de las redes que une, no colgando de ellas.
# INVARIANTES: sale entero de la declaración (redes, nodos, cables) y no se pinta a
#              mano; el SVG se escribe dentro de la página y `./netlabs docs --check`
#              lo compara con lo que la declaración produce hoy, así que no se queda viejo.
#              Nada de números derivados: ni vmid, ni MAC, ni dirección de gestión.
#              Cada salida a internet (`exit: true`) se dibuja como el enlace rótulado de
#              su router de borde a la nube del exterior —una sola, la del tránsito del
#              proveedor—, con su nombre y su tramo escritos en el enlace: un router de
#              borde tiene dos patas (al tránsito y a su salida) y quitarlas o dibujar una
#              nube por sede convertiría la distinción real en tres internets.
# LÍMITES:     es puro texto: no enlaza imágenes, no pide fuentes, no ejecuta nada.
# VER:         deployment_engine/tools/docs.py; docs/diseno.md §4

from __future__ import annotations

import ipaddress
import math
import re
from collections.abc import Callable

# Todo el plano usa una sola paleta: el color dice qué es cada cosa (red, equipo,
# cortafuegos, borde), no qué laboratorio es.
TINTA = "#0f172a"
TENUE = "#475569"
LINEA = "#94a3b8"
RED_TRAZO = "#93b4f5"
RED_RELLENO = "#3b82f6"
EQUIPO_TRAZO = "#1b5fa8"      # el trazo de los equipos, un solo azul de plano
EQUIPO_RELLENO = "#ffffff"
EQUIPO_CARA = "#eef5fb"
# El color de acento dice la familia, como en los juegos de iconos de AWS: la red en
# morado, la seguridad en rojo, lo que atiende el usuario en gris.
RED_TRAZO_EQ = "#7c4dff"      # router, switch
SEG_TRAZO_EQ = "#d93f4c"      # cortafuegos
FIN_TRAZO_EQ = "#5b7793"      # servidor, puesto, gestión
FUEGO_TRAZO = SEG_TRAZO_EQ
FUEGO_RELLENO = "#fdf0f1"
BORDE_TRAZO = "#5b7793"
BORDE_RELLENO = "#f4f7fa"
FUENTE = "'Inter','Segoe UI',Helvetica,Arial,sans-serif"

# Cada símbolo ocupa una caja de este tamaño: sirve para centrar la etiqueta debajo
# y para saber por dónde sale una arista sin que cruce el dibujo.
SIMBOLO = {
    "router": (38, 38),
    "switch": (52, 24),
    "firewall": (48, 28),
    "server": (26, 38),
    "workstation": (32, 28),
    "control": (42, 24),
    "internet": (74, 42),
}
CELDA_ANCHO = 130      # hueco de un equipo dentro de su red: símbolo + etiqueta
CELDA_HUECO = 84       # alto de ese hueco
CELDA_MARGEN = 16      # aire entre el borde del área y sus equipos
CABECERA_AREA = 54     # nombre y subred de la red, dentro de su área
HUECO_PATAS = 6        # el borde del área pasa POR DEBAJO del símbolo del equipo
MARGEN = 24
CABECERA = 52          # título del plano


def _esc(texto: str) -> str:
    return (str(texto).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


# ---------------------------------------------------------------- símbolos ----
# Los símbolos son los de un plano de red, dibujados aquí a la manera de los de Cisco
# —el router es un cilindro con cuatro flechas en la cara de arriba, el switch una
# placa en perspectiva con sus flechas cruzadas, el cortafuegos el muro de ladrillos,
# el servidor una torre de bahías, el puesto una pantalla con su peana— y en su azul.
# Se dibujan con vectores y no se copian de su pack de iconos: esos son suyos y su
# licencia no permite redistribuirlos, y este plano se genera y se versiona entero.


def _flecha(x1: float, y1: float, x2: float, y2: float, color: str = EQUIPO_TRAZO,
            grosor: float = 1.5, largo: float = 4.0, ancho: float = 2.4) -> str:
    """Una flecha de verdad: línea y punta, para que se lea el sentido."""
    angulo = math.atan2(y2 - y1, x2 - x1)
    px, py = x2 - largo * math.cos(angulo), y2 - largo * math.sin(angulo)
    izq = (px - ancho * math.sin(angulo), py + ancho * math.cos(angulo))
    der = (px + ancho * math.sin(angulo), py - ancho * math.cos(angulo))
    return (f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2 - 1.2:.1f}" y2="{y2 - 1.2:.1f}" '
            f'stroke="{color}" stroke-width="{grosor}" stroke-linecap="round"/>'
            f'<polygon points="{x2:g},{y2:g} {izq[0]:.1f},{izq[1]:.1f} '
            f'{der[0]:.1f},{der[1]:.1f}" fill="{color}"/>')


def _engranaje(cx: float, cy: float, radio: float) -> str:
    """Una rueda dentada de verdad: disco, dientes y eje. Un asterisco no es un engranaje."""
    dientes = "".join(
        f'<rect x="{cx + radio - 0.6:.1f}" y="{cy - 1.5:.1f}" width="{radio * 0.55:.1f}" '
        f'height="3" rx="0.6" fill="{EQUIPO_TRAZO}" '
        f'transform="rotate({k * 45:.0f} {cx:.1f} {cy:.1f})"/>'
        for k in range(8))
    return "".join([
        dientes,
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radio:.1f}" fill="{EQUIPO_CARA}" '
        f'stroke="{EQUIPO_TRAZO}" stroke-width="1.6"/>',
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radio * 0.42:.1f}" fill="#ffffff" '
        f'stroke="{EQUIPO_TRAZO}" stroke-width="1.3"/>',
    ])


def _simbolo_cisco(tipo: str) -> str:
    """El dibujo de esa clase, centrado en el origen."""
    azul, relleno, cara = FIN_TRAZO_EQ, EQUIPO_RELLENO, EQUIPO_CARA
    if tipo == "router":
        # Plano, sin volumen: el círculo y las cuatro direcciones que encamina.
        return "".join([
            f'<circle r="15.5" fill="{relleno}" stroke="{RED_TRAZO_EQ}" stroke-width="2"/>',
            _flecha(-3, 0, -11.5, 0, color=RED_TRAZO_EQ, largo=3.4, ancho=2.2),
            _flecha(3, 0, 11.5, 0, color=RED_TRAZO_EQ, largo=3.4, ancho=2.2),
            _flecha(0, -3, 0, -11.5, color=RED_TRAZO_EQ, largo=3.4, ancho=2.2),
            _flecha(0, 3, 0, 11.5, color=RED_TRAZO_EQ, largo=3.4, ancho=2.2),
        ])
    if tipo == "switch":
        # Plano también: la caja de frente y, dentro, las dos flechas cruzadas que
        # dicen «esto conmuta», con la fila de puertos marcada abajo.
        return "".join([
            f'<rect x="-24" y="-10" width="48" height="20" rx="3" fill="{relleno}" '
            f'stroke="{RED_TRAZO_EQ}" stroke-width="2"/>',
            _flecha(-14, -3, 10, -3, color=RED_TRAZO_EQ, largo=3.2, ancho=2.0),
            _flecha(14, 3, -10, 3, color=RED_TRAZO_EQ, largo=3.2, ancho=2.0),
            f'<path d="M-16 10v3M-8 10v3M0 10v3M8 10v3M16 10v3" stroke="{RED_TRAZO_EQ}" '
            f'stroke-width="1.4"/>',
        ])
    if tipo == "firewall":
        # El muro de ladrillos, con las hiladas trabadas.
        return "".join([
            f'<rect x="-23" y="-13" width="46" height="26" rx="2" fill="{FUEGO_RELLENO}" '
            f'stroke="{FUEGO_TRAZO}" stroke-width="1.8"/>',
            f'<path d="M-23 -4.3H23M-23 4.3H23" stroke="{FUEGO_TRAZO}" stroke-width="1.4"/>',
            f'<path d="M-7.7 -13V-4.3M7.7 -13V-4.3M0 -4.3V4.3M-15.3 4.3V13M15.3 4.3V13" '
            f'stroke="{FUEGO_TRAZO}" stroke-width="1.4"/>',
        ])
    if tipo == "server":
        # Torre de bahías: tres alturas, cada una con su indicador.
        return "".join([
            f'<rect x="-12" y="-18" width="24" height="36" rx="2.5" fill="#ffffff" '
            f'stroke="{azul}" stroke-width="1.8"/>',
            f'<path d="M-12 -10H12M-12 -2H12M-12 6H12" stroke="{azul}" stroke-width="1.2"/>',
            '<circle cx="-7" cy="-14" r="1.7" fill="#16a34a"/>'
            '<circle cx="-7" cy="-6" r="1.7" fill="#16a34a"/>'
            f'<circle cx="-7" cy="2" r="1.7" fill="{azul}"/>',
        ])
    if tipo == "workstation":
        # Pantalla con su peana: el puesto de trabajo de siempre.
        return "".join([
            f'<rect x="-15" y="-13" width="30" height="21" rx="2" fill="#ffffff" '
            f'stroke="{azul}" stroke-width="1.8"/>',
            f'<rect x="-11.5" y="-9.5" width="23" height="14" rx="1" fill="{cara}"/>',
            f'<path d="M-4 8v5h8V8" fill="none" stroke="{azul}" stroke-width="1.6"/>',
            f'<rect x="-9" y="13" width="18" height="2.4" rx="1.2" fill="{azul}"/>',
        ])
    if tipo == "control":
        # Puesto de gestión: una pantalla con su traza y, al lado, la rueda dentada.
        return "".join([
            f'<rect x="-21" y="-11" width="28" height="22" rx="3" fill="#ffffff" '
            f'stroke="{azul}" stroke-width="1.8"/>',
            f'<path d="M-17 5l5-7 4 4 5-8 4 6" fill="none" stroke="{azul}" '
            f'stroke-width="1.5" stroke-linejoin="round"/>',
            _engranaje(13, 0, 5.2),
        ])
    if tipo == "internet":
        return (f'<path d="M-30 8c-6 0-11-5-11-11s5-11 11-11c2-8 9-13 17-13 9 0 16 6 18 14 '
                f'7 0 12 5 12 11s-5 10-12 10z" fill="{BORDE_RELLENO}" '
                f'stroke="{BORDE_TRAZO}" stroke-width="1.8" transform="translate(3,6)"/>')
    return f'<circle r="14" fill="{relleno}" stroke="{azul}" stroke-width="1.8"/>'


def _simbolo(tipo: str, cx: float, cy: float, escala: float = 1.0,
             rol: str = "") -> str:
    """El símbolo de esa clase, centrado en (cx, cy).

    Lleva su papel y su centro en atributos `data-*`: son la única forma de
    comprobar por programa que un router quedó a caballo de la red que le toca, sin
    leer el plano a ojo.
    """
    quien = f' data-rol="{_esc(rol)}"' if rol else ""
    # El símbolo dice lo que ocupa: la vista dibuja el equipo en un hueco de ese tamaño
    # —y no en uno de 100 como antes, que tocaba la cabecera de su área—.
    ancho, alto = SIMBOLO.get(tipo) or (40, 40)
    return (f'<g{quien} data-x="{cx:.1f}" data-y="{cy:.1f}" '
            f'data-ancho="{ancho * escala:.1f}" data-alto="{alto * escala:.1f}" '
            f'transform="translate({cx:.1f},{cy:.1f}) scale({escala})">'
            f'{_simbolo_cisco(tipo)}</g>')


# ------------------------------------------------------------------ layout ----

class Caja:
    """Una red dibujada como área: su rectángulo y los equipos que viven dentro."""

    def __init__(self, nombre: str, titulo: str, subred: str):
        self.nombre = nombre
        self.titulo = titulo
        self.subred = subred
        self.ancho = 0.0
        self.alto = 0.0
        self.x = 0.0          # esquina superior izquierda
        self.y = 0.0
        self.rel: dict[str, tuple[float, float]] = {}
        self.dentro: dict[str, tuple[float, float]] = {}

    @property
    def centro(self) -> tuple[float, float]:
        return self.x + self.ancho / 2, self.y + self.alto / 2

    def asentar(self, x: float | None = None, y: float | None = None) -> None:
        """Fija el área en el plano y lleva sus equipos de relativo a absoluto."""
        if x is not None:
            self.x = x
        if y is not None:
            self.y = y
        self.dentro = {rol: (self.x + dx, self.y + dy) for rol, (dx, dy) in self.rel.items()}


def _ancho_etiqueta(textos: list[str], tam: float = 12) -> float:
    # Ancho aproximado de una fuente de palo seco: mejor que recortar la etiqueta.
    return max((len(t) * tam * 0.58 for t in textos), default=0.0)


def _niveles(nodos: list[dict], profundidad: dict[str, int]) -> dict[int, list[dict]]:
    niveles: dict[int, list[dict]] = {}
    for nodo in nodos:
        niveles.setdefault(profundidad[nodo["role"]], []).append(nodo)
    for nivel in niveles.values():
        nivel.sort(key=lambda n: n["role"])
    return dict(sorted(niveles.items()))


def _colocar_dentro(caja: Caja, nodos: list[dict], profundidad: dict[str, int],
                    eje: str, etiqueta) -> None:
    """Reparte los equipos de la red en columnas o filas por profundidad.

    `eje` dice por dónde entra la red al plano: con `h` el router queda a un lado y
    las profundidades avanzan en horizontal; con `v` el router queda encima y
    avanzan en vertical. El primer nivel —lo que cuelga de la puerta— queda siempre
    pegado al lado del router, para que la pata sea corta y no cruce el área.

    Mide el área y guarda las posiciones **relativas a su esquina**; asentarlas es
    trabajo de `Caja.asentar`, cuando el área ya sabe dónde va.
    """
    niveles = _niveles(nodos, profundidad)
    etiquetas = {n["role"]: etiqueta(n) for n in nodos}
    ancho_celda = max([CELDA_ANCHO] + [max(_ancho_etiqueta(t) + 18, 96) for t in etiquetas.values()])
    alto_celda = CELDA_HUECO
    filas = max(len(v) for v in niveles.values())

    if eje == "h":
        # Niveles en columnas; dentro de cada nivel, equipos en fila vertical.
        caja.ancho = 2 * CELDA_MARGEN + ancho_celda * len(niveles)
        caja.alto = 2 * CELDA_MARGEN + CABECERA_AREA + alto_celda * filas
        for columna, miembros in enumerate(niveles.values()):
            x = CELDA_MARGEN + ancho_celda * (columna + 0.5)
            y0 = caja.alto / 2 - alto_celda * len(miembros) / 2
            for fila, nodo in enumerate(miembros):
                caja.rel[nodo["role"]] = (x, y0 + alto_celda * (fila + 0.5))
    else:
        caja.alto = 2 * CELDA_MARGEN + CABECERA_AREA + alto_celda * len(niveles)
        caja.ancho = 2 * CELDA_MARGEN + ancho_celda * filas
        for fila, miembros in enumerate(niveles.values()):
            y = CELDA_MARGEN + CABECERA_AREA + alto_celda * (fila + 0.5)
            x0 = caja.ancho / 2 - ancho_celda * len(miembros) / 2
            for columna, nodo in enumerate(miembros):
                caja.rel[nodo["role"]] = (x0 + ancho_celda * (columna + 0.5), y)


def _borde(caja_simbolo: tuple[float, float], hacia: tuple[float, float],
           tam: tuple[float, float]) -> tuple[float, float]:
    """El punto por el que sale una arista del símbolo, mirando hacia el otro extremo.

    Se recorta contra la caja del símbolo: una línea que nace en el centro de un
    router lo atravesaría, y un plano no se dibuja así.
    """
    cx, cy = caja_simbolo
    dx, dy = hacia[0] - cx, hacia[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    hx, hy = tam[0] / 2 + 3, tam[1] / 2 + 3
    factor = min(hx / abs(dx) if dx else math.inf, hy / abs(dy) if dy else math.inf)
    return cx + dx * factor, cy + dy * factor

def _cadena(salidas: list[dict]) -> list[dict]:
    """Ordena las puertas de salida de fuera hacia dentro, por sus propios `after`."""
    por_rol = {n["role"]: n for n in salidas}
    orden: list[dict] = []
    vistos: set[str] = set()

    def visita(nodo: dict) -> None:
        if nodo["role"] in vistos:
            return
        vistos.add(nodo["role"])
        for padre in nodo.get("after") or []:
            if padre in por_rol:
                visita(por_rol[padre])
        orden.append(nodo)

    for nodo in sorted(salidas, key=lambda n: n["role"]):
        visita(nodo)
    return orden


def _direccion(texto: str) -> str:
    """La dirección de un equipo, sin `/32`: una sola IP no lleva prefijo que leer."""
    return texto[:-3] if str(texto).endswith("/32") else str(texto)


def _redes_de(nodo: dict) -> list[str]:
    """Las redes que declara un equipo, como lista —también si declara un aparato.

    Con `model`, `networks` es un mapa boca->red: iterarlo daría los nombres de boca y el
    plano se quedaría sin saber en qué áreas vive el equipo. Aquí se devuelven las redes,
    en el orden en que las declara.
    """
    nets = nodo.get("networks")
    return list(nets.values()) if isinstance(nets, dict) else list(nets or [])


def _direccion_de(nodo: dict, red: str | None = None) -> str:
    """La dirección con la que ese equipo se asoma a esa red (o a la primera)."""
    for pata in (nodo.get("configure") or {}).get("addresses") or []:
        if red is None or pata.get("network") == red:
            return _direccion(pata["address"])
    if red is not None and len(_redes_de(nodo)) > 1:
        # Una dirección suelta no dice a cuál de sus redes se asoma: escribirla en la
        # cabecera de todas sería inventar una puerta donde no la hay.
        return ""
    if nodo.get("address") and nodo["address"] != "dhcp":
        return _direccion(nodo["address"])
    return "dhcp" if nodo.get("address") == "dhcp" else ""


# ------------------------------------------------------- planos anidados ----
# La numeración de un sitio no es una lista de redes sueltas: es una muñeca rusa.
# Un /24 vive DENTRO de un /16, que vive dentro de un /8, y el plano tiene que
# enseñar eso con áreas dentro de áreas, no con cajas hermanas. El anidamiento no
# se declara: sale de las direcciones, que ya lo dicen.
#
# La colocación de cada área es la de un árbol: las hijas en fila, y la que hace de
# pasillo —la que un equipo de dentro cruza para hablar con dos hermanas, que es lo
# que hace el tránsito entre dos sedes— encima y de lado a lado, para que las patas
# bajen rectas a cada sitio en vez de cruzar las áreas de los demás.

M_REG = 20            # aire entre el borde de un área y lo que contiene
HUECO_REG = 30        # aire entre dos áreas hermanas
HUECO_NUBE = 34       # aire entre la nube y la caja de la empresa
ALTO_SALIDA = 64      # sitio bajo la nube para el rótulo de las salidas de cada sede
ALTO_FILA = 58        # lo que baja una fila de rótulos de salida cuando dos no caben juntos
LETRA_ROTULO = 6.6    # ancho estimado de una letra del rótulo de una salida
RELLENO_ROTULO = 24   # el aire de su caja
ALTO_ROTULO = 50      # el alto de esa caja: el nombre de la salida y su tramo, debajo
SEPARACION_ENTRADAS = 28   # lo que se apartan dos salidas que entran por el mismo exterior
HUECO_PASILLO = 108   # hueco entre dos áreas que une un equipo: ahí cabe su símbolo
BANDA_PASILLO = 150   # pasillo lateral: por ahí bajan los cables, sin pisar cajas
ALTO_EQUIPO = 84      # la fila de equipos dentro de un área
PASO_CLIENTES = 84    # aire vertical entre dos clientes de la misma área
MARGEN_ARRIBA = 16

# La nube se dibuja con la silueta de siempre —bultos redondos—, escalada al área que
# le toca: una caja redondeada diría «segmento del cliente», y la red del proveedor no
# lo es. El camino está normalizado a 100x60 y se estira con una transformación. Su base
# visible —por donde entran las patas— es el tramo que va de un bulto al otro, no el
# borde de la caja que la contiene: se mide con estas mismas cifras.
_NUBE = ("M24,58 C10,58 2,50 2,41 C2,33 9,26 17,26 C16,13 26,5 38,6 "
         "C47,6 54,11 57,18 C61,10 70,7 77,10 C86,13 90,21 88,27 "
         "C96,28 100,34 100,40 C100,50 92,58 80,58 Z")
_NUBE_ANCHO = 100.0
_NUBE_ALTO = 60.0
_NUBE_BASE = (24.0, 80.0)   # el tramo de la base, de su bulto izquierdo al derecho
_NUBE_BASE_ALTO = 58.0


def _bloque(texto: str) -> str:
    """Cómo se lee una red en un plano: de dónde a dónde llega, y su prefijo.

    `10.20.55.0 - 10.20.55.255 (/24)`, `10.20.0.0 - 10.20.255.255 (/16)`,
    `203.0.113.0 - 203.0.113.3 (/30)`. Una sola convención para todas las áreas y en
    cualquier prefijo: la primera y la última dirección del bloque se leen de un
    golpe, y con la máscara al final no hay que contar octetos para saber el tamaño.

    Una sola dirección no es un bloque: `_direccion` la deja sin el `/32`, que no
    añade nada a quien ya ve la dirección entera.
    """
    red = ipaddress.ip_network(texto, strict=False)
    if red.prefixlen == 32 or red.num_addresses == 1:
        return str(red.network_address)
    return (f"{red.network_address} - {red.broadcast_address} "
            f"(/{red.prefixlen})")


class Region(Caja):
    """Una porción de la numeración: su rectángulo, lo que cuelga de ella y quién vive dentro.

    Una red declarada es una región hoja; un espacio de direcciones, la región que
    las contiene. La raíz —`10.x.x.x`— no se declara: se deduce de que todo lo
    declarado cabe en ella.
    """

    def __init__(self, nombre: str, titulo: str, subred: str, cidr) -> None:
        super().__init__(nombre, titulo, subred)
        self.cidr = cidr
        self.hijas: list[Region] = []
        self.alto_min = 0.0     # suelo que le pone la medida común de todas las redes
        self.ancho_min = 0.0
        self.padre: Region | None = None
        self.nodos: list[str] = []
        self.pasillos: list[tuple[Region, Region, str]] = []
        self.espina = False
        # Un pasillo es un área sin equipos que sólo existe para dar nombre a un cable
        # entre dos aparatos (un /30 de tránsito). Se dibuja estrecha: medida como una
        # red de clientes, dos pasillos se comían media pantalla y el dibujo parecía
        # decir que el tránsito ocupa todo ese ancho.
        self.pasillo = False
        self.cabecera = 40.0
        self.servicios: list[str] = []
        # La leyenda de un área que no es una red del cliente: ocupa el renglón del bloque
        # y dice qué es, en vez de un rango que no lo es. La vista la lee (ADR 0015) y
        # ninguna área la usa hoy —la salida a internet dejó de ser un área (ADR 0022)—,
        # pero el rótulo de un área sigue siendo esto: nombre y, debajo, bloque o leyenda.
        self.lema = ""
        # Una nube no es un área del cliente: es la red del proveedor y se dibuja como
        # tal. Y `enchufe` es el equipo que reparte dentro del área —el switch de
        # acceso—, que va en su propia fila arriba para que los cables entren por él.
        self.nube = False
        # El aire extra que hay que dejar bajo una banda del techo para que quepa el
        # rótulo de las salidas a internet que suben de los routers de borde a la nube.
        self.banda_salidas = 0.0
        self.enchufe: str | None = None
        # A qué lado de esta área corre el pasillo por el que bajan los cables: por
        # ahí se asoman los routers de sus departamentos, así que sus cajas se
        # apartan al lado contrario y el pasillo queda libre.
        self.corredor: str | None = None
        # Una raíz sintética es el lienzo, no un área: si no comparten caja, no se pinta.
        self.sintetica = False

    @property
    def prefijo(self) -> int:
        return self.cidr.prefixlen


def _mide_cabecera(region: Region) -> float:
    """El alto del encabezado: nombre, subred y, en una red, lo que tiene montado."""
    alto = 22.0
    if region.subred or region.lema:
        alto += 15.0
    alto += 14.0 * len(region.servicios)
    return max(alto, 32.0)


def _contiene(region: Region, hoja: Region | None) -> bool:
    """Si `hoja` es `region` o cuelga de ella."""
    while hoja is not None:
        if hoja is region:
            return True
        hoja = hoja.padre
    return False


def _arbol(lab: dict) -> Region:
    """El árbol de la numeración declarada, con su raíz deducida si hace falta."""
    import identity  # noqa: PLC0415

    regiones: list[Region] = []
    por_red: dict[str, Region] = {}
    for net in lab["networks"]:
        if net.get("exit"):
            # Una salida a internet no es un área del plano: dentro de ella no hay nada
            # que numerar ni que contener, sólo la frontera por la que su sede se asoma
            # al exterior. Se dibuja como el enlace rótulado de su router de borde
            # (`_enlace_de_salida`), no como una caja: tres nubes —el tránsito del
            # proveedor y la salida de cada sede— se leerían como tres internets. La
            # única nube del plano es el tránsito, que sí lleva sus equipos dentro.
            continue
        region = Region(net["name"], net.get("title") or net["name"],
                        _bloque(net["address"]),
                        ipaddress.ip_network(net["address"], strict=False))
        # `shape: cloud` es una decisión de dibujo: la red se pinta como nube porque no
        # es un segmento del cliente, no porque el despliegue sea distinto.
        region.nube = net.get("shape") == "cloud"
        # Dos redes con la misma dirección se toman la una a la otra como padre y
        # ninguna queda como raíz: el árbol se construye recurriendo y el plano se cae
        # con un error interno. La validación del laboratorio ya lo rechaza; aquí se
        # repite porque el plano se dibuja también desde las pruebas con un laboratorio
        # sin validar, y un IndexError no dice qué red está mal.
        if any(r.cidr == region.cidr for r in regiones):
            raise identity.LabError(
                f"la red {net['name']!r} repite el CIDR {region.cidr}: dos áreas con la "
                "misma dirección no se pueden anidar"
            )
        regiones.append(region)
        por_red[net["name"]] = region
    for espacio in lab.get("address_spaces") or []:
        red = ipaddress.ip_network(espacio, strict=False)
        if any(red == r.cidr for r in regiones):
            # Un espacio que ya es una red declarada se dibuja una vez: la red manda,
            # que es la que tiene equipos y puerta.
            continue
        # La caja del espacio se rotula como cualquier otra red —con `x` en los
        # octetos de host—, no con el `.0` de la dirección de red, que se lee como si
        # fuera la dirección de un equipo.
        regiones.append(Region("espacio:" + str(red), _bloque(str(red)),
                               _bloque(str(red)), red))

    for region in regiones:
        candidatos = [p for p in regiones
                      if p is not region and region.cidr.subnet_of(p.cidr)]
        if candidatos:
            region.padre = min(candidatos, key=lambda p: -p.prefijo)
            region.padre.hijas.append(region)

    raices = [r for r in regiones if r.padre is None]
    if len(raices) > 1:
        # Las raíces que comparten caja se agrupan: dos sedes bajo el mismo /8 son una
        # empresa, y la caja que las envuelve es ACME. La nube no entra nunca en esa
        # caja: representa el exterior, así que se queda fuera, al lado.
        tierra = [r for r in raices if not r.nube]
        nubes = [r for r in raices if r.nube]
        caja = None
        if len(tierra) > 1:
            for prefijo in range(min(r.prefijo for r in tierra) - 1, 7, -1):
                prueba = ipaddress.ip_network(
                    f"{tierra[0].cidr.network_address}/{prefijo}", strict=False)
                if all(r.cidr.subnet_of(prueba) for r in tierra):
                    caja = Region("espacio:" + str(prueba), _bloque(str(prueba)), "", prueba)
                    caja.hijas = sorted(tierra, key=lambda r: (int(r.cidr.network_address),
                                                              r.prefijo))
                    for hija in caja.hijas:
                        hija.padre = caja
                    break
        nuevas = ([caja] if caja else tierra) + nubes
        if len(nuevas) == 1:
            nuevas[0].hijas.sort(key=lambda r: (int(r.cidr.network_address), r.prefijo))
            return nuevas[0]
        # Todavía quedan raíces que no comparten caja: la raíz es el mundo, y el mundo
        # no se dibuja —el exterior no está dentro de ninguna de sus áreas.
        raiz = Region("espacio:0.0.0.0/0", "", "", ipaddress.ip_network("0.0.0.0/0"))
        raiz.sintetica = True
        raiz.hijas = sorted(nuevas, key=lambda r: (int(r.cidr.network_address), r.prefijo))
        for hija in raiz.hijas:
            hija.padre = raiz
        return raiz
    raiz = raices[0]
    raiz.hijas.sort(key=lambda r: (int(r.cidr.network_address), r.prefijo))
    return raiz


def _casa(node: dict, por_red: dict[str, Region]) -> tuple[Region | None, list[Region]]:
    """Dónde vive un equipo y por dónde se asoma.

    Vive en el área más estrecha que contiene TODAS sus patas; y devuelve, por cada
    pata, la hija de esa área por la que entra. Un router de borde tiene dos —la nube
    y la sede— y por eso no se dibuja dentro de ninguna de las dos: se dibuja a
    caballo de las dos, que es lo que hace un router.
    """
    patas = [por_red[n] for n in _redes_de(node) if n in por_red]
    unicas = list(dict.fromkeys(patas))
    if not unicas:
        return None, []
    casa = unicas[0]
    while casa.padre and not all(_contiene(casa, otra) for otra in unicas):
        casa = casa.padre
    grupos: list[Region] = []
    for pata in unicas:
        if pata is casa:
            hija = casa
        else:
            hija = pata
            while hija.padre is not None and hija.padre is not casa:
                hija = hija.padre
        if hija not in grupos:
            grupos.append(hija)
    return casa, grupos


def _entre(una: Region, otra: Region) -> tuple[float, float]:
    """El punto donde dos áreas se tocan: ahí se dibuja el equipo que las une.

    Un router no está dentro de la red que conecta, está en el borde: media caja en
    cada lado. Se busca el tramo en el que las dos áreas se miran —el solape de sus
    rectángulos— y se pone en su mitad.
    """
    if _contiene(una, otra) or _contiene(otra, una):
        # Una dentro de otra: no hay «aire entre medias» donde ponerlo. Se pone en el
        # borde de la de dentro que mira al exterior —arriba, que es donde el área
        # grande tiene su cabecera—, así que el router se apoya en la frontera de las
        # dos y no en mitad de ninguna.
        dentro = otra if _contiene(una, otra) else una
        return dentro.x + dentro.ancho / 2, dentro.y
    x0, x1 = max(una.x, otra.x), min(una.x + una.ancho, otra.x + otra.ancho)
    y0, y1 = max(una.y, otra.y), min(una.y + una.alto, otra.y + otra.alto)
    if una.y + una.alto <= otra.y or otra.y + otra.alto <= una.y:
        # Una encima de otra: el corte es horizontal, en la mitad del aire que las
        # separa —del borde de la de arriba al de la de abajo—, y no dentro de una de
        # ellas. Así el símbolo queda a caballo de la frontera, media caja en cada lado,
        # que es donde se lee como la puerta entre las dos; metido en una, parecería un
        # equipo suyo, y el hueco es simétrico, así que su mitad es su centro.
        arriba, abajo = sorted((una, otra), key=lambda r: r.y)
        corte = (arriba.y + arriba.alto + abajo.y) / 2
        if x1 > x0:
            return (x0 + x1) / 2, corte
        return (arriba.x + arriba.ancho + abajo.x) / 2, corte
    # Una al lado de otra: el corte es vertical.
    izquierda, derecha = sorted((una, otra), key=lambda r: r.x)
    corte = (izquierda.x + izquierda.ancho + derecha.x) / 2
    if y1 > y0:
        return corte, (y0 + y1) / 2
    return corte, (izquierda.y + izquierda.alto + derecha.y) / 2


def _centro_de_lo_suyo(rol: str, patas: dict[str, list[Region]],
                       por_red: dict[str, Region]) -> float:
    """Por dónde cae un equipo: el centro de sus áreas, sin contar la nube.

    Sirve para ordenar dos equipos que comparten frontera: el que mira a la izquierda
    se dibuja a la izquierda, aunque la frontera sea la misma.
    """
    centros = [p.x + p.ancho / 2 for p in patas.get(rol) or [] if not p.nube]
    return sum(centros) / len(centros) if centros else 0.0


def _equipos_de(region: Region) -> list[str]:
    """Los equipos que viven en esa área o en lo que contiene."""
    dentro = list(region.nodos)
    for hija in region.hijas:
        dentro += _equipos_de(hija)
    return dentro


def _nube_de(punto: tuple[float, float], regiones: list[Region]) -> Region | None:
    """La nube que contiene ese punto, si la hay.

    Un cable que nace o muere dentro de la nube tiene que salir por su base —la única
    frontera que la nube enseña— y no por el borde del lienzo: la nube se dibuja como
    banda del techo y por fuera de ella no hay más que la raíz sintética, que no tiene
    borde propio.
    """
    for region in regiones:
        if (region.nube and region.x <= punto[0] <= region.x + region.ancho
                and region.y <= punto[1] <= region.y + region.alto):
            return region
    return None


def _base_de_la_nube(nube: Caja) -> tuple[float, float, float]:
    """El tramo por el que se puede entrar en la nube, y a qué altura.

    La nube no es un rectángulo: su base visible es el tramo de la silueta —de un bulto
    al otro—, y una pata que entre por fuera de él acaba en el blanco, dentro de la caja
    pero fuera del dibujo. Se mide con la misma escala con la que se dibuja la silueta,
    que se estira lo mismo en los dos ejes y se centra en su caja.
    """
    factor = min(nube.ancho / _NUBE_ANCHO, nube.alto / _NUBE_ALTO)
    dx = nube.x + (nube.ancho - _NUBE_ANCHO * factor) / 2
    dy = nube.y + (nube.alto - _NUBE_ALTO * factor) / 2
    return (dx + _NUBE_BASE[0] * factor, dx + _NUBE_BASE[1] * factor,
            dy + _NUBE_BASE_ALTO * factor)


def _marcar_pasillos(raiz: Region, cruces: dict[str, list[Region]]) -> None:
    """Marca las áreas que se dibujan como banda arriba, con lo demás debajo.

    Dos casos. La nube del proveedor, siempre: no cuelga de las sedes, las sedes
    cuelgan de ella. Y el área que varios equipos cruzan hacia hermanas distintas —el
    core de una sede, al que se asoman los tres routers de departamento—, porque si se
    dibujara al lado de los departamentos sólo uno de los tres routers quedaría en su
    frontera y los otros dos tendrían que cruzar el área del vecino.
    """
    for region in _todas(raiz):
        for hija in region.hijas:
            if hija.nube:
                hija.espina = True
                continue
            # Un tramo sin nada dentro —el cable entre el borde y su cortafuegos— no es
            # un área donde vivir: es el pasillo por el que se sale. Dibujado como caja
            # en la fila de abajo, el cortafuegos que lo cruza cae al pie del dibujo y su
            # cable hasta la sede atraviesa la sede entera. Como banda, queda arriba,
            # pegado al techo del que sale, y el cable baja recto.
            # Dos equipos distintos, cada uno asomándose a otra hermana: es un reparto
            # —el core de una sede—. Un solo equipo que toca tres áreas a la vez es un
            # firewall, y ese se dibuja en medio de las tres, no como banda.
            quienes: set[str] = set()
            hermanas: set[int] = set()
            for rol, grupos in cruces.items():
                if hija not in grupos:
                    continue
                for otro in grupos:
                    # Una salida al exterior no es una hermana del dibujo: los routers
                    # de borde cruzan la caja de la empresa para llegar a su nube, y
                    # contarla como hermana convertía la empresa en una banda más, que
                    # es justo lo que no es. Sólo las sedes cuentan.
                    if otro is not hija and otro in region.hijas and not otro.nube:
                        quienes.add(rol)
                        hermanas.add(id(otro))
            if len(quienes) >= 2 and len(hermanas) >= 2:
                hija.espina = True
            if not hija.nodos and not hija.hijas and any(hija in g for g in cruces.values()):
                hija.espina = True
                hija.pasillo = True


def _servicios(lab: dict, por_red: dict[str, Region]) -> None:
    """El rango que cada red reparte, escrito en la cabecera de su área."""
    import identity  # noqa: PLC0415

    for nodo in lab["nodes"]:
        for srv in (nodo.get("configure") or {}).get("dhcp_server") or []:
            region = por_red.get(srv.get("network") or "")
            if region is None:
                continue
            rango = rango_corto(srv.get("pool") or "", str(region.cidr))
            if rango:
                region.servicios.append(f"dhcp {rango}")


def _medir(region: Region) -> None:
    """Mide el árbol y deja todas las redes del mismo tamaño.

    Dos redes con el mismo contenido pero de sitios distintos deben salir iguales: si
    una sede apila tres departamentos altos y la otra tres bajos, las dos cajas de sede
    acaban a la misma altura pero la última red de una queda muy por encima de la de al
    lado —el pie del plano, descosido—. Con un suelo común, todas las redes miden lo
    mismo y el pie queda a plomo.
    """
    _medir_region(region)
    hojas = [r for r in _todas(region) if not r.hijas and not r.nube]
    if not hojas:
        return
    alto = max(r.alto for r in hojas)
    ancho = max(r.ancho for r in hojas)
    if any(abs(r.alto - alto) > 0.5 or abs(r.ancho - ancho) > 0.5 for r in hojas):
        for hoja in hojas:
            hoja.alto_min, hoja.ancho_min = alto, ancho
        _medir_region(region)


def _medir_region(region: Region) -> None:
    """Mide el área desde dentro hacia fuera: primero lo que contiene, luego ella."""
    region.cabecera = 0.0 if region.sintetica else _mide_cabecera(region)
    en_fila = [h for h in region.hijas if not h.espina]
    for i, hija in enumerate(en_fila):
        # El pasillo de una sede va por el lado que mira al centro del dibujo: las
        # cajas se arriman al borde de fuera y los cables bajan por dentro, que es por
        # donde va el router que las une.
        hija.corredor = "derecha" if i < len(en_fila) / 2 else "izquierda"
    for hija in region.hijas:
        _medir_region(hija)
    if not region.hijas:
        # El equipo que reparte va en su propia fila: los cables del exterior entran
        # por él y no por debajo de los demás equipos del área.
        fila = [r for r in region.nodos if r != region.enchufe]
        ancho_celda = CELDA_ANCHO
        if fila:
            ancho_celda = max(ancho_celda, max(
                len(r) * 12.5 * 0.58 + 24 for r in fila))
        if region.enchufe and fila:
            # Con switch, la caja tiene dos columnas: él a un lado y los clientes en
            # columna al otro. Medida como una fila de todos, sobraba ancho y faltaba
            # alto: el último cliente se salía por el suelo del área.
            region.ancho = 2 * M_REG + ancho_celda * 2
            region.alto = (region.cabecera + MARGEN_ARRIBA
                           + max(ALTO_EQUIPO, PASO_CLIENTES * (len(fila) - 1) + ALTO_EQUIPO)
                           + 26)
        else:
            region.ancho = 2 * M_REG + ancho_celda * max(len(region.nodos), 1)
            # Una sola fila de equipos: el switch a un extremo y los clientes al otro.
            region.alto = region.cabecera + MARGEN_ARRIBA + ALTO_EQUIPO + 26
        if region.nube:
            # La nube es el exterior y puede llevar dentro al proveedor y su switch: si
            # es estrecha, su rótulo y los equipos se pisan.
            region.alto = max(region.alto, 210.0)
            region.ancho = max(region.ancho, 420.0)
        if region.pasillo:
            # El pasillo sólo tiene que caber su cabecera y la mitad del aparato que se
            # apoya en su borde: es el nombre de un cable, no una sala.
            region.alto = region.cabecera + 34
            region.alto_min = 0.0
        region.alto = max(region.alto, region.alto_min)
        region.ancho = max(region.ancho, region.ancho_min)
        return
    fila, espina = _fila(region)
    if len(fila) >= 3:
        # Tres áreas hermanas o más se apilan: puestas de lado a lado, tres
        # departamentos caben en cajas estrechas donde los nombres se pelean, y la
        # sede sale apaisada como un cartel. Apiladas, cada una es una banda ancha y
        # se lee de arriba abajo, que es como se lee una sede.
        for hija in fila:
            hija.ancho = max(h.ancho for h in fila)
            # Y del mismo alto: apiladas con altos distintos, la última de una sede
            # acaba más abajo que la de al lado y el pie del plano queda descosido.
            hija.alto = max(h.alto for h in fila)
        ancho = max([h.ancho for h in fila] + [h.ancho for h in espina] + [0])
        if region.corredor:
            ancho += BANDA_PASILLO
    else:
        # El alto se iguala entre REDES —hojas con equipos—, no con un área que contiene
        # otras: la sede crece por lo que lleva dentro y estirar con ella a la DMZ de al
        # lado dejaba dos cajas de altura distinta a la regla y una DMZ con el doble de
        # aire del que necesita.
        redes = [h for h in fila if not h.hijas and not h.pasillo]
        if len(redes) > 1:
            alto_comun = max(h.alto for h in redes)
            for hija in redes:
                hija.alto = alto_comun
        ancho = max([sum(h.ancho for h in fila) + _huecos(region, fila)] +
                    [h.ancho for h in espina] + [0])
    alto = region.cabecera + MARGEN_ARRIBA
    if region.nodos:
        # El switch de núcleo del área va en su propia fila, encima de las áreas que
        # dependen de ella. Si el alto no la cuenta, esas áreas se salen por el suelo
        # y el dibujo acaba siendo un amasijo de cajas encajadas a la fuerza.
        alto += ALTO_EQUIPO + 12
    if espina:
        for caja in espina:
            # La nube es el exterior: se dibuja separada de la caja de la empresa y con
            # aire, para que se lea que está FUERA. Pegada al borde, la nube parece una
            # sala más de la casa y los routers de borde quedan metidos en la red
            # privada, que es justo lo que no son.
            alto += caja.alto + _hueco_espina(region, caja)
    if len(fila) >= 3:
        alto += sum(h.alto for h in fila) + HUECO_REG * (len(fila) - 1)
    else:
        alto += max([h.alto for h in fila] + [0])
    region.ancho = 2 * M_REG + ancho
    region.alto = alto + M_REG


def _fila(region: Region) -> tuple[list[Region], list[Region]]:
    espina = [h for h in region.hijas if h.espina]
    fila = [h for h in region.hijas if not h.espina]
    return fila, espina


def _hueco_espina(region: Region, caja: Region) -> float:
    """El aire que se deja entre una banda del techo y lo que va debajo.

    Una nube deja más aire que un área normal —el exterior se lee separado de la
    empresa— y, cuando el laboratorio tiene salidas a internet, ese hueco crece: por
    ahí sube el enlace rótulado de cada router de borde hasta la nube, y su rótulo
    necesita su sitio. Medir y repartir lo piden igual, así que sale de un solo sitio.
    """
    if not caja.nube:
        return HUECO_REG
    return HUECO_NUBE + region.banda_salidas


def _huecos(region: Region, fila: list[Region]) -> float:
    """El aire entre las áreas de la fila: más ancho donde un equipo cruza de una a otra."""
    total = 0.0
    for i, hija in enumerate(fila[:-1]):
        cruza = any({una, otra} == {hija, fila[i + 1]}
                    for una, otra, _ in region.pasillos)
        total += HUECO_PASILLO if cruza else HUECO_REG
    return total


def _repartir(region: Region, x: float, y: float) -> None:
    """Asienta el área y todo lo que contiene, ya con su tamaño definitivo."""
    region.asentar(x, y)
    if not region.hijas:
        _repartir_equipos(region)
        return
    fila, espina = _fila(region)
    alto = y + region.cabecera + MARGEN_ARRIBA
    if region.nodos:
        hueco = region.ancho / (len(region.nodos) + 1)
        for i, rol in enumerate(region.nodos):
            region.dentro[rol] = (x + hueco * (i + 1), alto + ALTO_EQUIPO / 2)
        alto += ALTO_EQUIPO + 12
    if espina:
        # Las bandas se apilan de arriba abajo; si hubiera más de una, comparten el
        # ancho del área y ninguna tapa a la de al lado.
        for caja in espina:
            if caja.nube:
                # La nube es el exterior, no una banda del dibujo: se queda pequeña y
                # centrada. Estirada de lado a lado dejaría de parecer una nube.
                _repartir(caja, x + (region.ancho - caja.ancho) / 2, alto)
            else:
                # El pasillo ocupa todo el ancho: es el eje del dibujo, no una caja más.
                _estirar(caja, x + M_REG, alto, region.ancho - 2 * M_REG)
            alto += caja.alto + _hueco_espina(region, caja)
    # La fila se centra en el área: un área más ancha que sus hijas no las deja
    # arrimadas a la izquierda, que se leería como si faltara algo a la derecha.
    if len(fila) >= 3:
        banda = BANDA_PASILLO if region.corredor else 0
        borde = x + M_REG + (0 if region.corredor == "derecha" else banda)
        for hija in fila:
            _repartir(hija, borde, alto)
            alto += hija.alto + HUECO_REG
    else:
        ancho_fila = sum(h.ancho for h in fila) + _huecos(region, fila)
        cursor = x + (region.ancho - ancho_fila) / 2
        for i, hija in enumerate(fila):
            _repartir(hija, cursor, alto)
            cursor += hija.ancho
            if i < len(fila) - 1:
                cursor += HUECO_PASILLO if any(
                    {una, otra} == {hija, fila[i + 1]} for una, otra, _ in region.pasillos
                ) else HUECO_REG


def _estirar(region: Region, x: float, y: float, ancho: float) -> None:
    """Un área de lado a lado, con sus equipos repartidos por ese ancho."""
    region.ancho = max(ancho, region.ancho)
    region.asentar(x, y)
    if not region.hijas:
        _repartir_equipos(region)
    else:
        _repartir(region, x, y)


def _repartir_equipos(region: Region) -> None:
    """Los equipos del área, en una fila: el switch al extremo que mira a su router.

    El switch de acceso es la puerta del área, y el cable que le llega viene del
    router que está a caballo del borde. Ponerlo en el extremo de ese borde deja el
    cable corto y sin cruzarse con los clientes, que se quedan al otro lado.
    """
    if not region.nodos:
        return
    fila = list(region.nodos)
    if region.enchufe:
        # El corredor de la casa dice por dónde entra el cable: el switch va a ese
        # lado, no al que le toque por orden de declaración.
        lado = getattr(region.padre, "corredor", None) if region.padre else None
        if lado == "derecha":
            fila = [r for r in fila if r != region.enchufe] + [region.enchufe]
        else:
            fila = [region.enchufe] + [r for r in fila if r != region.enchufe]
    if not region.enchufe:
        y = region.y + region.cabecera + MARGEN_ARRIBA + ALTO_EQUIPO / 2
        hueco = (region.ancho - 2 * M_REG) / len(fila)
        for i, rol in enumerate(fila):
            region.dentro[rol] = (region.x + M_REG + hueco * (i + 0.5), y)
        return
    # Con switch en el área, los clientes van en columna a su lado: en fila, el cable
    # del switch al cliente del fondo pasa POR ENCIMA del cliente de en medio y el
    # plano dibuja una cadena de equipos donde hay una estrella.
    lado = getattr(region.padre, "corredor", None) if region.padre else None
    fila = [r for r in fila if r != region.enchufe]
    ancho_celda = (region.ancho - 2 * M_REG) / 2
    x_switch = region.x + region.ancho - M_REG - ancho_celda / 2 if lado == "derecha" \
        else region.x + M_REG + ancho_celda / 2
    x_clientes = region.x + M_REG + ancho_celda / 2 if lado == "derecha" \
        else region.x + region.ancho - M_REG - ancho_celda / 2
    medio = region.y + region.cabecera + MARGEN_ARRIBA + (region.alto - region.cabecera
                                                          - MARGEN_ARRIBA - 26) / 2
    region.dentro[region.enchufe] = (x_switch, medio)
    paso = PASO_CLIENTES
    alto_fila = paso * (len(fila) - 1)
    for i, rol in enumerate(fila):
        region.dentro[rol] = (x_clientes, medio - alto_fila / 2 + paso * i)


def _repartir_asomados(borde: list[tuple[str, Region, Region, float]],
                       casa_de: dict[str, Region]) -> None:
    """Reparte los routers de borde que comparten techo sobre su frontera común.

    Con tres sedes hermanas de la misma anchura apiladas bajo la misma compañía, la caja
    que las envuelve no es más ancha que una sola sede y sus centros caen en la misma
    vertical: los tres routers de borde apuntan al mismo punto, se dibujan uno encima de
    otro y sus cables parecen salir de un solo equipo. Se reparten a lo largo del tramo
    que el techo de la compañía y la nube del exterior tienen en común —la frontera por
    la que todos salen— sin repetir posiciones.

    Cada entrada del borde es (rol, caja, nube, ancho): el techo que pisa, la nube que
    alcanza y el ancho de su símbolo, que manda sobre la separación mínima. Con sedes
    distintas, cada router cae en la vertical de la suya y ninguno se mueve: el reparto
    sólo actúa cuando comparten frontera de verdad.
    """
    if len(borde) < 2:
        return
    # El símbolo más ancho manda: dos centros más cerca que eso se tapan (§2.10).
    minimo = max(ancho for *_, ancho in borde) + 2
    previas = [casa_de[rol].dentro[rol][0] for rol, *_ in borde]
    if all(abs(a - b) >= minimo
           for i, a in enumerate(previas) for b in previas[i + 1:]):
        # Cada uno en la vertical de su sede, y ninguna coincide: ya no se tapan y
        # moverlos los despegaba de la sede que salen, que es lo que los identifica.
        return
    _, caja, _, _ = borde[0]
    guarda = max(SIMBOLO["internet"][0], 2 * HUECO_NUBE) / 2
    # El tramo común: lo que el techo de la compañía y la nube del exterior comparten. Si
    # no se solapan —la nube cae fuera de la caja—, se reparten sobre el propio techo, que
    # es lo que de verdad comparten: la frontera por la que todos se asoman.
    x0 = max([caja.x] + [n.x + guarda for *_, n, _ in borde])
    x1 = min([caja.x + caja.ancho] + [n.x + n.ancho - guarda for *_, n, _ in borde])
    if x1 <= x0:
        x0, x1 = caja.x, caja.x + caja.ancho
    paso = (x1 - x0) / (len(borde) + 1)
    if paso < minimo:
        # El tramo no da para un diámetro por equipo: se usa el mínimo imprescindible y
        # el reparto se centra en él. Un símbolo tapado es peor que uno que sobresale.
        centro = (x0 + x1) / 2
        xs = [centro + minimo * (i - (len(borde) - 1) / 2) for i in range(len(borde))]
    else:
        xs = [x0 + paso * (i + 1) for i in range(len(borde))]
    for (rol, caja, nube, _), x in zip(borde, xs):
        casa_de[rol].dentro[rol] = (x, caja.y)


def _plano_anidado(lab: dict) -> str:
    """El plano de topología: áreas dentro de áreas, y cada equipo a caballo de las suyas."""
    raiz = _arbol(lab)
    por_red = {r.nombre: r for r in _todas(raiz) if not r.nombre.startswith("espacio:")}
    # Las redes marcadas `exit: true` (ADR 0018): no son áreas del plano, son la frontera
    # por la que cada sede se asoma al exterior. Se guardan aquí —fuera del árbol— para
    # dibujar su enlace rótulado desde el router de borde que las alcanza.
    salidas_a_internet = {n["name"]: n for n in lab["networks"] if n.get("exit")}
    por_nodo = {n["role"]: n for n in lab["nodes"]}
    _servicios(lab, por_red)
    regiones = _todas(raiz)
    nube_del_exterior = next((r for r in regiones if r.nube), None)

    patas: dict[str, list[Region]] = {}
    casa_de: dict[str, Region] = {}
    cruces: dict[str, list[Region]] = {}
    for nodo in lab["nodes"]:
        patas[nodo["role"]] = [por_red[n] for n in _redes_de(nodo) if n in por_red]
        casa, grupos = _casa(nodo, por_red)
        if casa is None:
            continue
        casa_de[nodo["role"]] = casa
        if len(grupos) == 1:
            casa.nodos.append(nodo["role"])
            if nodo["type"] == "switch" and casa.enchufe is None:
                # El switch de acceso es la puerta del área: los cables entran por él.
                casa.enchufe = nodo["role"]
            continue
        # A caballo: el router no vive en ninguna de las dos áreas, vive en su borde.
        cruces[nodo["role"]] = grupos
        if all(g in casa.hijas for g in grupos[:2]):
            # Dos hermanas en la misma fila: se separan para que quepa el símbolo.
            casa.pasillos.append((grupos[0], grupos[1], nodo["role"]))
    # Un equipo cuya única pata es una salida no vive en ningún área: la salida no es una
    # caja. Es válido —un segundo router de la sede que comparte su salida— y sin posición
    # el plano se caía con un KeyError al ir a dibujar su enlace. Se pregunta por sus REDES
    # (`_redes_de`), no por las claves de `networks`: en un aparato de catálogo ese mapa es
    # boca->red, y recorrerlo buscaba `ether1` entre las salidas en vez de la salida.
    huerfanos = sorted(n["role"] for n in lab["nodes"]
                       if n["role"] not in casa_de
                       and any(nombre in salidas_a_internet
                               for nombre in _redes_de(n)))
    _marcar_pasillos(raiz, cruces)
    # Las salidas a internet se dibujan como enlaces rótulados que suben de cada router
    # de borde a la nube del exterior, así que su rótulo necesita sitio entre la caja de
    # la empresa y la nube. Se reserva esa banda antes de medir, una sola vez: sin ella
    # el texto caía encima de la empresa o de la propia nube.
    if salidas_a_internet:
        raiz.banda_salidas = ALTO_SALIDA
    _medir(raiz)
    _repartir(raiz, 0.0, _aire_del_exterior(nube_del_exterior, raiz.banda_salidas))
    def asentar_cruces() -> None:
        """Coloca los equipos a caballo de dos áreas y reparte los de borde.

        Se puede repetir. Medir y repartir otra vez no cambia ningún ancho —la banda de
        los rótulos es aire vertical—, así que los routers siguen en la misma vertical de
        su sede; pero sí cambia el techo de la compañía cuando esa banda crece, y con él
        bajan los routers de borde. Es lo que permite reservar la banda que los rótulos de
        las salidas necesitan sin saber de antemano dónde van a caer, y por eso los
        enlaces de salida se vuelven a asentar después de la última llamada.
        """
        # Dos equipos pueden compartir frontera —los dos routers de borde, sin ir más
        # lejos—: se reparten a lo largo de ella en vez de dibujarse uno encima del otro.
        por_frontera: dict[tuple[int, int], list[str]] = {}
        # Los routers que se asoman desde el mismo techo se reparten juntos, aunque cada uno
        # salga por una nube distinta: el reparto se hace al final, porque uno solo no sabe
        # con quién comparte la frontera.
        asomados: dict[int, list[tuple[str, Region, Region, float]]] = {}
        for rol, grupos in cruces.items():
            clave = tuple(sorted((id(grupos[0]), id(grupos[1]))))
            por_frontera.setdefault(clave, []).append(rol)
        for rol, grupos in cruces.items():
            # Un equipo se dibuja a caballo de dos áreas; con tres o más patas se elige la
            # primera pareja —el símbolo no puede estar en tres bordes a la vez— y las
            # demás se alcanzan por su cable, que es lo que de verdad las une.
            una, otra = grupos[0], grupos[1]
            casa = casa_de[rol]
            if any(g.nube for g in grupos):
                # El router de borde vive EN la frontera entre Internet y la empresa: se apoya
                # en el techo de la caja que contiene a su sede —la empresa— y se asoma a la
                # nube, que es su salida. Metido en la caja parecía un equipo más de la red
                # privada, que es justo lo que no es; y cada uno vive sobre su sede, así que
                # los dos routers de borde no pueden acabar en el mismo punto del borde.
                nube = next(g for g in grupos if g.nube)
                dentro = next((g for g in grupos if not g.nube), nube)
                suya = [q for q in patas.get(rol) or [] if not q.nube]
                caja = suya[0] if suya else dentro
                while caja.padre is not None and not caja.padre.sintetica:
                    caja = caja.padre
                # El asomo se arrima a la vertical de SU sede, sin salirse de la empresa: el
                # router de borde es la puerta de su sede —vive en su techo— y desde ahí sube
                # su enlace a la nube. Bajo el centro de la nube se apilarían todos los
                # routers del laboratorio, que es lo que se quiere evitar.
                centro = (suya[0].x + suya[0].ancho / 2) if suya else dentro.x + dentro.ancho / 2
                guarda = max(SIMBOLO["internet"][0], 2 * HUECO_NUBE) / 2
                izquierda, derecha = caja.x + guarda, caja.x + caja.ancho - guarda
                x = min(max(centro, izquierda), derecha) if derecha >= izquierda else centro
                # Posición provisional: la definitiva la fija el reparto de los que comparten
                # techo, que sólo puede hacerse cuando se conocen todos.
                asomados.setdefault(id(caja), []).append(
                    (rol, caja, nube, max(SIMBOLO[por_nodo[rol]["type"]])))
                casa_de[rol].dentro[rol] = (x, caja.y)
                continue
            elif _contiene(una, otra) or _contiene(otra, una):
                # Una dentro de otra: el router se apoya en el costado de la de dentro que
                # mira al pasillo de la casa. En el techo chocaría con su cabecera, y ahí
                # arriba está el switch de núcleo.
                dentro = otra if _contiene(una, otra) else una
                lado = casa.corredor
                x = (dentro.x + dentro.ancho) if lado == "derecha" else dentro.x
                y = dentro.y + dentro.alto / 2
                repartible = False
            else:
                x, y = _entre(una, otra)
                repartible = True
                # Dos áreas apiladas comparten una frontera horizontal: el equipo que
                # las une baja desde ella hasta la de abajo y su cable atraviesa toda
                # la columna de equipos que queden en la misma vertical. Antes de
                # quedarse en el centro, se busca un hueco de esa frontera cuya
                # vertical esté despejada.
                comun = (max(una.x, otra.x), min(una.x + una.ancho, otra.x + otra.ancho))
                arriba, abajo = sorted((una, otra), key=lambda r: r.y)
                if comun[1] - comun[0] > 60 and abs(y - abajo.y) <= abs(y - (arriba.y + arriba.alto)):
                    ocupadas = [(p[0], p[1], max(SIMBOLO[por_nodo[rol]["type"]]) / 2 + 6)
                                for r in regiones for rol, p in r.dentro.items()]
                    franja = (arriba.y + arriba.alto - 1, abajo.y + 1)
                    estorban_columna = [o for o in ocupadas
                                        if franja[0] <= o[1] <= franja[1]]
                    # La cabecera del área de abajo —su nombre y su subred— ocupa la
                    # esquina: un equipo apoyado en la frontera justo encima de ella
                    # escribe su nombre encima del de la red.
                    estorban_columna.append((abajo.x + 70, abajo.y + 20, 90.0))

                    def despeje(candidata: float) -> int:
                        return sum(1 for (ox, oy, radio) in estorban_columna
                                   if abs(ox - candidata) < radio + 22)

                    if despeje(x):
                        hueco = (comun[1] - comun[0]) / 8
                        mejores = [comun[0] + hueco * i for i in range(1, 8)]
                        x = min(mejores, key=lambda c: (despeje(c), abs(c - x)))
            hermanos = por_frontera[tuple(sorted((id(una), id(otra))))]
            # Sólo se reparten los que se colocaron en mitad del aire entre dos áreas: los
            # que se apoyan en una frontera ya saben dónde van —cada sede tiene la suya— y
            # repartirlos los amontonaría en el centro del dibujo.
            if repartible and len(hermanos) > 1:
                # El orden es el de la red que hay debajo de cada uno: izquierda y derecha
                # salen donde uno espera encontrarlas.
                hermanos = sorted(hermanos, key=lambda r: _centro_de_lo_suyo(r, patas, por_red))
                # El símbolo más ancho manda: dos centros más cerca que eso se tapan, y el
                # plano deja de enseñar un equipo por símbolo (§2.10).
                minimo = max(max(SIMBOLO[por_nodo[r]["type"]]) for r in hermanos) + 2

                def reparto(inicio: float, fin: float, indice: int) -> float:
                    """Separa los hermanos a lo largo de un tramo, sin que se tapen.

                    Si el tramo común de las dos áreas no da para un diámetro por equipo, se
                    usa el mínimo imprescindible y el reparto se centra en ese tramo: los
                    símbolos pueden sobresalir del borde compartido, pero se ven todos. Un
                    símbolo tapado es peor que uno apoyado un poco más allá de la frontera.
                    """
                    paso = (fin - inicio) / (len(hermanos) + 1)
                    if paso < minimo:
                        centro = (inicio + fin) / 2
                        return centro + minimo * (indice - (len(hermanos) - 1) / 2)
                    return inicio + paso * (indice + 1)

                comun = (max(una.x, otra.x), min(una.x + una.ancho, otra.x + otra.ancho))
                if comun[1] > comun[0]:
                    x = reparto(comun[0], comun[1], hermanos.index(rol))
                else:
                    comun = (max(una.y, otra.y), min(una.y + una.alto, otra.y + otra.alto))
                    y = reparto(comun[0], comun[1], hermanos.index(rol))
            casa_de[rol].dentro[rol] = (x, y)
        for borde in asomados.values():
            _repartir_asomados(borde, casa_de)
        # Los que sólo tienen salidas no viven en ningún área, y su enlace necesita un sitio
        # del que salir: se ponen justo por debajo del techo del dibujo, repartidos a lo
        # ancho. Dentro y no a caballo —como los routers de borde—: por arriba no hay caja
        # que los recoja, y su mitad de arriba caía en el lienzo negativo (y sobre la nube
        # del tránsito, si la hay), así que el mapa los cortaba por la mitad.
        for indice, rol in enumerate(huerfanos):
            hueco = raiz.ancho / (len(huerfanos) + 1)
            alto = SIMBOLO[por_nodo[rol]["type"]][1]
            raiz.dentro[rol] = (raiz.x + hueco * (indice + 1), raiz.y + alto / 2 + 4)

    asentar_cruces()

    def punto_de(rol: str) -> tuple[float, float]:
        for region in regiones:
            if rol in region.dentro:
                return region.dentro[rol]
        raise KeyError(rol)

    # --- los cables -----------------------------------------------------------
    # Cada cable es un cable: une dos puertos y dice cuáles. Lo único que no se dibuja
    # así es la nube, que no es un equipo: cada router se asoma a ella por su cuenta,
    # y por eso entre las dos sedes no hay una línea, hay dos patas a Internet.
    tipos = {n["role"]: n["type"] for n in lab["nodes"]}
    # El rótulo de cada boca tal y como se dibuja: el nombre real del aparato
    # (`sfp-sfpplus1`) si el equipo declara modelo, o `p{N}` si no. Es lo que hace que el
    # plano deje de decir `p1` mientras RouterOS dice `ether1`.
    import identity  # noqa: PLC0415  (los módulos viven en tools/)
    etiqueta_de = {}
    # El número de pata de cada boca —su sitio en el aparato, no su nombre— es lo que
    # ordena los cables hermanos y lo que el mapa lee como ordinal. Se guarda aparte
    # porque el nombre de boca puede ser un texto largo (`sfp-sfpplus1`) que no sirve
    # para contar.
    ordinal_de = {}
    for nodo in lab["nodes"]:
        for numero, (boca, _) in enumerate(identity.patas_declaradas(nodo), start=1):
            etiqueta_de[(nodo["role"], boca)] = identity.etiqueta_de_pata(nodo, boca)
            ordinal_de[(nodo["role"], boca)] = numero

    def _rotulo(rol: str, puerto) -> str:
        # La boca se dibuja abreviada si es una jaula (`sfp-sfpplus1` -> `sfp+1`): el
        # nombre completo no cabe junto a sus hermanas y se montaba con ellas. El nombre
        # real sigue en el mapa, en la ficha y en RouterOS.
        return identity.nombre_abreviado_de_boca(
            etiqueta_de.get((rol, puerto), f"p{puerto}"))

    cables: list[tuple[str, int, str, int]] = []
    for link in lab.get("cables") or []:
        a, z = link["a"], link["z"]
        red = por_red.get(identity.red_de_pata(por_nodo[a["node"]], a["port"]))
        if red is not None and red.nube and not _equipos_de(red):
            # No es un cable: la nube sin equipos no tiene a qué atar la línea.
            continue
        cables.append((a["node"], a["port"], z["node"], z["port"]))

    # --- las salidas a internet -----------------------------------------------
    # Una salida (`exit: true`) no es un área del plano: es la frontera por la que su
    # sede se asoma al exterior, y se dibuja como la pata rótulada de su router de
    # borde hasta la nube del tránsito del proveedor. El rótulo —el nombre de la
    # salida y su tramo— es mucho más ancho que el símbolo de su router, y el de tres
    # sedes hermanas apiladas se escribía encima de los otros dos: se reparten en
    # filas, y la banda que piden se reserva antes de medir, que es lo único que una
    # fila necesita para saber dónde va a caer.
    enlaces_de_salida = _salidas_a_internet(lab, raiz, nube_del_exterior, punto_de,
                                            tipos, salidas_a_internet)
    filas_de_salida = _filas_de_los_rotulos(enlaces_de_salida)
    if len(filas_de_salida) > 1:
        raiz.banda_salidas = ALTO_SALIDA + (len(filas_de_salida) - 1) * ALTO_FILA
        # La banda es aire vertical —no cambia ningún ancho—, así que volver a medir y a
        # repartir deja a los routers en la misma vertical y el reparto de filas sigue
        # valiendo; lo que se mueve es el techo de la compañía, que baja lo justo para que
        # las filas de rótulos quepan entre la nube y el primer router. Y con el techo
        # bajan los routers de borde: los enlaces se vuelven a asentar sobre ellos o sus
        # patas arrancarían en el aire, donde estaban antes de bajar.
        _medir(raiz)
        _repartir(raiz, 0.0, _aire_del_exterior(nube_del_exterior, raiz.banda_salidas))
        asentar_cruces()
        _asentar_salidas(enlaces_de_salida, punto_de, tipos)
    for fila, rotulos in enumerate(filas_de_salida):
        for enlace in rotulos:
            enlace["fila"] = fila

    piezas: list[str] = []
    for region in regiones:
        piezas.append(_area(region, region.servicios, suave=bool(region.hijas)))

    # El cable que baja de un área a otra corre por el pasillo que queda sobre las
    # áreas de destino, no en diagonal: una diagonal cruza las áreas que haya en medio
    # y el plano acabaría diciendo que ese cable pasa por dentro de otro departamento.
    corredores: dict[int, int] = {}
    salidas: dict[str, list[int]] = {}
    for rol_a, puerto_a, _z, _pz in cables:
        salidas.setdefault(rol_a, []).append(puerto_a)

    # --- lo que un cable no puede tachar --------------------------------------
    # El plano se comprueba leyendo sus formas: un cable que pasa por encima de un
    # símbolo ajeno o de un nombre deja el dibujo mintiendo —dice que ese equipo está
    # en medio de la línea—, y hay rutas que lo evitan. Para poder elegir una hay que
    # saber antes dónde va cada cosa: el nombre de cada equipo se coloca como lo
    # colocará su etiqueta, y el rótulo de cada área está en su cabecera.
    cables_planos = [(pa, pz) for pa, _, pz, _ in cables]
    rotulos: list[tuple[float, float, float, float]] = []
    for region in regiones:
        if region.sintetica:
            continue
        if _es_pasillo_de_dos(region):
            # Un pasillo /30 no escribe cabecera: sus direcciones van pegadas al cable, y
            # ésas —no un título ni un segundo renglón que no se dibujan— son las cajas que
            # un cable no puede tachar. Se registran con la misma geometría con la que
            # `_area` las escribe, que es la única forma de que el trazado las evite.
            for texto, x, y in _rotulos_del_pasillo(region, region.servicios):
                ancho = len(texto) * 10.5 * 0.52
                rotulos.append((x, y - 10.5 * 0.8, x + ancho, y + 10.5 * 0.25))
            continue
        x0, y0 = region.x + 16, region.y + 21
        rotulos.append((x0, y0 - 12.5 * 0.8, x0 + len(region.titulo) * 12.5 * 0.52,
                        y0 + 12.5 * 0.25))
        # La cabecera tiene dos renglones —el nombre y el bloque de direcciones—, y el
        # segundo también ocupa: un equipo apoyado en la frontera escribía su dirección
        # justo encima de la de la red.
        segundo = region.subred or getattr(region, "lema", "")
        if segundo:
            y1 = region.y + 36
            rotulos.append((x0, y1 - 10.5 * 0.8, x0 + len(segundo) * 10.5 * 0.52,
                            y1 + 10.5 * 0.25))
    simbolos: dict[str, tuple[float, float, float, float]] = {}
    for region in regiones:
        for rol, (cx, cy) in region.dentro.items():
            ancho, alto = SIMBOLO[tipos[rol]]
            simbolos[rol] = (cx - ancho / 2, cy - alto / 2, cx + ancho / 2, cy + alto / 2)

    # --- dónde va cada nombre --------------------------------------------------
    # El lado que más aire tiene se elige mirando las conexiones del equipo, y con eso
    # solo no basta: una etiqueta de router son tres renglones —nombre y sus dos
    # direcciones—, y el vecino tiene el suyo al lado. Se colocan una a una sabiendo
    # qué hay ya puesto, y sólo cuando ningún lado queda libre se respeta el que pedía
    # el aire. Es lo que evita que la dirección de un router acabe escrita encima del
    # nombre del puesto del departamento de al lado.
    lados: dict[str, str] = {}
    deslices: dict[str, tuple[float, float]] = {}
    nombres: dict[str, tuple[float, float, float, float]] = {}
    # La boca de cada cable: ahí mismo, pegado a su equipo, se escribe el número del puerto.
    # Esa banda no entraba en el modelo de obstáculos —el número lo pone el cable, que se
    # dibuja después— y el nombre del equipo acababa escrito encima del «p1».
    bocas: list[tuple[float, float, float, float]] = []
    for a, _, z, _ in cables:
        for rol, otro in ((a, z), (z, a)):
            try:
                (cx, cy), (ox, oy) = punto_de(rol), punto_de(otro)
            except KeyError:
                continue
            ancho, alto = SIMBOLO[tipos[rol]]
            if abs(oy - cy) >= abs(ox - cx):
                boca = (cx, cy + (alto / 2 + 9) * (1 if oy >= cy else -1))
            else:
                boca = (cx + (ancho / 2 + 9) * (1 if ox >= cx else -1), cy)
            bocas.append((boca[0] - 36, boca[1] - 9, boca[0] + 36, boca[1] + 9))
    # El cable también ocupa sitio. Un nombre escrito sobre su propio cable deja al
    # equipo sin identificar —el plano enseña una raya donde había un nombre—, y el
    # cable no estaba en la lista de lo ocupado: sólo se miraban los símbolos, los
    # rótulos de boca y las bocas. Se añaden los tramos rectos, que son los que un
    # nombre puede tachar sin darse cuenta.
    tramos_rectos: list[tuple[float, float, float, float]] = []
    for rol_a, _, rol_z, _ in cables:
        try:
            (ax, ay), (zx, zy) = punto_de(rol_a), punto_de(rol_z)
        except KeyError:
            continue
        if abs(ax - zx) <= 6 or abs(ay - zy) <= 6:
            tramos_rectos.append((min(ax, zx) - 4, min(ay, zy) - 2,
                                  max(ax, zx) + 4, max(ay, zy) + 2))
    ocupado: list[tuple[float, float, float, float]] = (list(simbolos.values())
                                                        + list(rotulos) + bocas
                                                        + tramos_rectos)
    for region in regiones:
        for rol, (cx, cy) in region.dentro.items():
            lineas = _que_dice(por_nodo[rol])
            # En qué orden se prueban los lados: primero el que pide el aire, y luego
            # los demás de arriba abajo, que es el orden en que se leen.
            en_banda = bool(getattr(region, "espina", False)
                            or (region.ancho > 2.2 * region.alto))
            pide = _lado(rol, punto_de, cables_planos,
                         caja=region if not region.sintetica else None,
                         ancho_etiqueta=_ancho_etiqueta(lineas),
                         banda=en_banda)
            # Cada lado se prueba tal cual y luego apartándose a un lado y a otro: con
            # los vecinos tan cerca, lo que no cabe centrado cabe un poco desviado, y
            # eso es mejor que cambiar el nombre de costado. Los pasos van de uno en
            # uno para que la etiqueta quede lo más cerca posible de su equipo.
            # En una banda los cables entran por la horizontal, así que el lateral es
            # el último recurso: arriba y abajo se prueban antes, como pide `_lado`.
            candidatos: list[tuple[str, tuple[float, float]]] = []
            for lado in [pide] + [l for l in _orden_de_lados(en_banda) if l != pide]:
                apartes = [(paso, 0.0) if lado in ("abajo", "arriba") else (0.0, paso)
                           for paso in (0, 6, -6, 12, -12, 18, -18, 24, -24)]
                if lado in ("abajo", "arriba"):
                    # Y, si lo que estorba es la boca de los cables —justo debajo—, un poco
                    # más allá: el nombre no puede escribirse encima del número del puerto.
                    signo = 1.0 if lado == "abajo" else -1.0
                    apartes += [(0.0, signo * hueco) for hueco in (18.0, 30.0)]
                for aparte in apartes:
                    candidatos.append((lado, aparte))
            elegido, desliz = pide, (0.0, 0.0)
            bloque = _caja_de_la_etiqueta(cx, cy, lineas, pide, tipos[rol])
            menos_malo: tuple | None = None
            for lado, aparte in candidatos:
                prueba = _caja_de_la_etiqueta(cx, cy, lineas, lado, tipos[rol], aparte)
                if not region.sintetica and not _dentro_de(prueba, region):
                    continue
                estorbo = sum(1 for caja in ocupado if _se_tocan(prueba, caja))
                if estorbo == 0:
                    elegido, desliz, bloque = lado, aparte, prueba
                    break
                # Si no hay ni un sitio limpio —en una sede apretada no lo hay—, el rótulo
                # se pone donde menos estorba y no de vuelta al lado pedido: devolverlo al
                # lado pedido lo escribía encima del «p1» de su propio cable.
                if menos_malo is None or estorbo < menos_malo[0]:
                    menos_malo = (estorbo, lado, aparte, prueba)
            else:
                if menos_malo is not None:
                    _, elegido, desliz, bloque = menos_malo
            lados[rol] = elegido
            deslices[rol] = desliz
            nombres[rol] = _caja_del_nombre(cx, cy, lineas, elegido, tipos[rol], desliz)
            ocupado.append(bloque)

    def estorban(rol_a: str, rol_z: str) -> list[tuple[float, float, float, float]]:
        """Lo que hay en el plano y no es el símbolo de las dos puntas del cable.

        Los símbolos de los extremos no estorban —el cable nace en ellos—, pero sus
        nombres sí: un cable que cruza el nombre de su propio switch lo deja sin
        identificar igual que si cruzara el de cualquier otro. Y el rótulo de un
        área, también: es lo que dice de qué red es cada caja.
        """
        fuera = list(rotulos)
        for rol, caja in simbolos.items():
            if rol not in (rol_a, rol_z):
                fuera.append(caja)
        fuera += list(nombres.values())
        # Y los rótulos de las salidas a Internet: el nombre de la salida («Salida de
        # Nueva York») es tan de un sitio como el de un área, y una diagonal que lo
        # atraviesa deja al plano sin decir por dónde sale esa sede.
        fuera += cajas_de_salidas
        return fuera

    # Los rótulos de boca de los cables se juntan y se colocan al final, uno a uno y contra
    # todo lo que ya hay escrito: con nombres de boca de verdad (`ether2`, `sfp+1`) —más
    # anchos que un `p1`—, dos rótulos vecinos, o uno y el nombre del equipo de al lado, se
    # montaban. Se aparta cada uno a lo largo de su propio carril, con pasos cortos.
    rotulos_de_boca: list[list] = []

    def _pide_rotulo(x: float, y: float, numero, arriba: bool) -> str:
        """Aparca un rótulo de boca para colocarlo después, con lo demás ya en su sitio.

        Todos pasan por ahí, también los `p{N}` de un equipo sin modelo: colocados sobre
        la marcha, dos cables que salen casi en la misma dirección escribían sus dos
        bocas en el mismo punto, y el plano decía `p3` donde hay `p3` y `p4`.
        """
        rotulos_de_boca.append([x, y, numero, arriba])
        return ""

    def cable_entre(rol_a, puerto_a, rol_z, puerto_z) -> str:
        pa, pz = punto_de(rol_a), punto_de(rol_z)
        ta, tz = SIMBOLO[tipos[rol_a]], SIMBOLO[tipos[rol_z]]
        casa_a, casa_z = casa_de[rol_a], casa_de[rol_z]
        # El rótulo que se escribe junto a cada punta: el nombre real de la boca en un
        # aparato de catálogo, o `p{N}` en un equipo sin modelo. La geometría sigue
        # contando por el número de puerto —es lo que ordena los cables hermanos—, así
        # que lo único que cambia con el modelo es lo que se lee.
        la, lz = _rotulo(rol_a, puerto_a), _rotulo(rol_z, puerto_z)
        # La recta primero: si el cable no tacha nada por el camino —ni un símbolo, ni
        # un nombre, ni el rótulo de un área—, se dibuja de punta a punta. Los
        # recorridos en escuadra están para esquivar, no de adorno: cuando no hay nada
        # en medio, la diagonal es más corta, se lee de un vistazo y no finge un camino
        # que nadie ha tendido. Sólo cuando la recta tacha algo se busca el rodeo.
        if _libre([pa, pz], estorban(rol_a, rol_z)):
            return _linea(pa, pz, ta, tz, la, lz,
                          rotulos=rotulos_de_boca)
        # Cada cable de un mismo equipo sale por un punto distinto: compartiendo salida,
        # varios cables se dibujan como uno solo que se ramifica, y el plano diría que
        # hay un bus donde hay un cable por cliente.
        suyos = sorted(salidas.get(rol_a) or [puerto_a])
        desvio = (suyos.index(puerto_a) - (len(suyos) - 1) / 2) * 13
        if casa_a is casa_z:
            casa = casa_a
            # Si el cable va en recta y hay otro equipo del área en medio, la recta lo
            # atraviesa y el plano dibuja una cadena donde hay dos cables al switch: se
            # rodea por el lado que queda libre.
            if not casa.hijas:
                otros = [casa.dentro[r] for r in casa.nodos
                         if r not in (rol_a, rol_z) and r in casa.dentro]
                x0, x1 = sorted((pa[0], pz[0]))
                y0, y1 = sorted((pa[1], pz[1]))
                en_medio = [q for q in otros
                            if x0 - 20 <= q[0] <= x1 + 20 and y0 - 20 <= q[1] <= y1 + 20]
                if en_medio:
                    centro = casa.dentro.get(casa.enchufe) if casa.enchufe else None
                    # El carril natural de un área con switch es el hueco que queda
                    # entre sus dos columnas —los clientes a un lado y él al otro—:
                    # por ahí llega el cable a cualquier cliente sin pasar por encima
                    # de los que están en medio. Los demás carriles son los rodeos de
                    # siempre, por si el hueco bueno resulta ser otro. Cada cable lleva
                    # su propio carril, apartado del de sus hermanos.
                    carriles = [(pa[0] + pz[0]) / 2 + desvio]
                    if abs(pa[0] - pz[0]) < abs(pa[1] - pz[1]):
                        lado = -1 if (centro and centro[0] < pa[0]) else 1
                        carriles += [pa[0] + 40 * lado + desvio, pa[0] - 40 * lado + desvio]
                    else:
                        carriles += [pa[0] - 40 + desvio, pa[0] + 40 + desvio]
                    carriles.append(pa[0] + desvio)

                    def dentro_del_area(x: float) -> float:
                        """El carril, sin salirse por los costados del área."""
                        return min(max(x, casa.x + 25), casa.x + casa.ancho - 25)

                    # Y cada cable sale del switch por su altura, no todos por la misma:
                    # compartiendo el tramo de salida, los tres se dibujan uno encima de
                    # otro y el plano enseña un bus donde hay un cable por cliente.
                    salida_y = pa[1] + desvio
                    candidatos = [
                        [(pa[0], pa[1]), (dentro_del_area(x), salida_y),
                         (dentro_del_area(x), pz[1]), (pz[0], pz[1])]
                        for x in carriles]
                    # Y por último los rodeos de siempre: por debajo, que el techo lo
                    # ocupa la cabecera, y por encima.
                    for py in (min(pa[1] + 40 + desvio, casa.y + casa.alto - 26),
                               max(pa[1] - 40 + desvio, casa.y + casa.cabecera + MARGEN_ARRIBA)):
                        candidatos.append([(pa[0], pa[1]), (pa[0], py),
                                           (pz[0], py), (pz[0], pz[1])])
                    pliego = estorban(rol_a, rol_z)
                    puntos = next((c for c in candidatos if _libre(c, pliego)),
                                  candidatos[0])
                    return "".join([
                        _codo(puntos),
                        _pide_rotulo(puntos[1][0], puntos[1][1] + 12, la, arriba=False),
                        _pide_rotulo(puntos[-2][0], puntos[-2][1] - 12, lz, arriba=True),
                    ])
            # Dos equipos de la misma área pero en plantas distintas —el switch de
            # núcleo arriba y un router en el borde de un departamento— se unen por el
            # pasillo: en diagonal, el cable atravesaría el departamento que hay en
            # medio y el plano diría que ese cable pasa por dentro de otra red.
            if (casa.corredor and casa.hijas
                    and abs(pa[0] - pz[0]) > 8 and abs(pa[1] - pz[1]) > 8):
                # El carril va por el borde exterior del pasillo: los nombres de los
                # routers se quedan entre su símbolo y el carril, y no los tacha nadie.
                lane = (casa.x + casa.ancho - 18 if casa.corredor == "derecha"
                        else casa.x + 18)
                # Cada cable baja por su propio carril y sale del switch por su altura:
                # compartiendo carril, tres cables se dibujan como uno solo que se
                # ramifica, y un plano dice que hay tres enlaces, no un bus.
                lane += desvio
                # Se sale por el lado que mira al pasillo: por el otro, el puerto se
                # escribe encima del nombre del propio switch.
                salida_x = (pa[0] + ta[0] / 2 + 3 if casa.corredor == "derecha"
                            else pa[0] - ta[0] / 2 - 3)
                y_salida = pa[1] + desvio
                puntos = [(pa[0], pa[1]), (salida_x, pa[1]),
                          (salida_x + 12, y_salida), (lane, y_salida),
                          (lane, pz[1]), (pz[0], pz[1])]
                # Los rótulos se piden cuando el recorrido ya está elegido. Pedirlos al
                # probar uno que luego se descarta deja en `rotulos_de_boca` los del
                # trazado perdido junto a los del bueno, y el plano escribe la boca dos
                # veces: una en un cable que no se dibuja.
                sitio_a = (salida_x + 6, y_salida)
                sitio_z = (lane, pz[1] - 4)
                pliego = estorban(rol_a, rol_z)
                if not _libre(puntos, pliego):
                    # Con los departamentos de una sede dibujados uno al lado del otro,
                    # los routers de ambos quedan a la misma altura y el pasillo lateral
                    # pasa justo por encima del hermano. Se baja por un carril libre —la
                    # vertical del propio switch, la del router, o el hueco que queda
                    # entre dos áreas— y se entra al router de costado.
                    hermanas = sorted(casa.hijas, key=lambda r: r.x)
                    huecos = [pa[0], pz[0], casa.x + 18, casa.x + casa.ancho - 18]
                    huecos += [(una.x + una.ancho + otra.x) / 2
                               for una, otra in zip(hermanas, hermanas[1:])]
                    # Y el hueco entre la columna del switch y la de sus clientes. Con
                    # tres clientes apilados, los carriles de los dos costados obligan a
                    # pasar por delante del primero para llegar al último, y el plano
                    # tachaba un equipo con el cable de otro: medido en un laboratorio de
                    # tres clientes en el núcleo, el cable al último cruzaba el símbolo
                    # del primero.
                    vecinos = sorted(casa.dentro[r][0] for r in casa.nodos
                                     if r not in (rol_a, rol_z) and r in casa.dentro)
                    if vecinos:
                        huecos += [(pa[0] + vecinos[0]) / 2]
                        huecos += [(a + b) / 2 for a, b in zip(vecinos, vecinos[1:])]
                    for hueco in huecos:
                        prueba = [(pa[0], pa[1]), (hueco + desvio, pa[1]),
                                  (hueco + desvio, pz[1]), (pz[0], pz[1])]
                        prueba = [p for i, p in enumerate(prueba)
                                  if i == 0 or p != prueba[i - 1]]
                        if _libre(prueba, pliego):
                            puntos = prueba
                            sitio_a = (prueba[1][0], prueba[1][1] + 12)
                            sitio_z = (prueba[-2][0], prueba[-2][1] - 4)
                            break
                return "".join([_codo(puntos),
                                _pide_rotulo(*sitio_a, la, arriba=False),
                                _pide_rotulo(*sitio_z, lz, arriba=True)])
            return _linea(pa, pz, ta, tz, la, lz,
                          rotulos=rotulos_de_boca)
        if abs(pz[1] - pa[1]) < 40:
            return _linea(pa, pz, ta, tz, la, lz,
                          rotulos=rotulos_de_boca)
        abajo = pz[1] > pa[1]

        def mas_honda(punto: tuple[float, float]) -> "Region | None":
            """El área más pequeña que contiene un punto.

            El corredor de un cable se abre sobre el borde del área de destino, y una
            punta a caballo —un cortafuegos— no vive en ninguna: su «casa» es la caja
            que envuelve a todas sus zonas. Con esa caja, el corredor se abría en el
            techo de la empresa y el cable bajaba después por la columna de todos los
            equipos. Se usa la caja de verdad, la que se ve en el dibujo.
            """
            dentro_de = [r for r in regiones
                         if r.x <= punto[0] <= r.x + r.ancho
                         and r.y <= punto[1] <= r.y + r.alto]
            return max(dentro_de, key=lambda r: r.prefijo) if dentro_de else None

        caja = (mas_honda(pz) if abajo else mas_honda(pa)) or (casa_z if abajo else casa_a)
        # Cuando una punta vive en la nube, la frontera que hay que rodear es la base de
        # la nube y no el borde del lienzo: la nube es el techo del dibujo, y la raíz
        # sintética que la envuelve no tiene borde propio, así que el corredor caía por
        # encima de ella y el cable subía desde el switch atravesando su símbolo y su
        # nombre para volver a bajar por la misma coordenada.
        nube = _nube_de(pa, regiones) or _nube_de(pz, regiones)
        if nube is not None:
            caja = nube
        corredor = corredores.get(id(caja), 0)
        corredores[id(caja)] = corredor + 1
        # Al bajar, el corredor va justo encima de la caja de destino; al salir de la
        # nube, debajo de su base. Cada corredor se aparta del anterior para que dos
        # cables no se dibujen como uno.
        if nube is not None or not abajo:
            y = caja.y + caja.alto + 10 + 7 * corredor
        else:
            y = caja.y - 10 - 7 * corredor
        salida = pa[1] + (ta[1] / 2 + 2) * (1 if abajo else -1)
        entrada = pz[1] - (tz[1] / 2 + 2) * (1 if abajo else -1)
        # Las bajadas de un mismo equipo salen por puntos distintos: si salieran todas
        # del mismo, el plano dibujaría un solo cable donde hay tres.
        # Cada bajada sale por su punto: la primera por la izquierda, la última por la
        # derecha. Si salieran todas del centro, el plano dibujaría un cable donde hay
        # tres y no se sabría qué puerto va a qué departamento.
        suyos = sorted(salidas.get(rol_a) or [puerto_a])
        centro = (len(suyos) - 1) / 2
        desvio = (suyos.index(puerto_a) - centro) * 26
        # El cable nace EN el contorno del símbolo y se separa un poco más abajo: con el
        # desplazamiento aplicado ya en la salida, el primero y el último arrancaban a 26
        # unidades del centro, fuera del círculo de 16,5, y el puerto quedaba en el aire.
        arranque = salida + (10 if abajo else -10)

        def dentro(region: Region, punto: tuple[float, float]) -> bool:
            return (region.x <= punto[0] <= region.x + region.ancho
                    and region.y <= punto[1] <= region.y + region.alto)

        # ¿Hay un área intermedia en la vertical que baja hasta el pasillo? Bajar desde
        # un router con una pata en cada una de tres LAN atraviesa la segunda, y el plano
        # diría que ese cable pasa por dentro de una red que no es la suya. Se detecta y
        # se rodea por un pasillo lateral.
        x_via = pa[0] + desvio
        # Un pasillo no se rodea: se cruza. Un pasillo es el hueco sin equipos que sólo
        # existe para nombrar un cable —un /30 de tránsito, el borde entre dos zonas—,
        # así que un cable que baja por él va por donde tiene que ir. Rodeándolo, el
        # enlace de un cortafuegos a su switch en la zona de al lado daba la vuelta al
        # plano entero: nacía en el aparato, se iba al borde del lienzo, bajaba 90
        # unidades y volvía andando por el pasillo hasta ponerse encima del destino.
        mediadoras = [r for r in regiones
                      if not r.pasillo
                      and not dentro(r, pa) and not dentro(r, pz)
                      and r.x - 2 <= x_via <= r.x + r.ancho + 2
                      and min(salida, y) < r.y + r.alto and max(salida, y) > r.y]
        if mediadoras:
            izquierda = min(r.x for r in mediadoras) - 16
            derecha = max(r.x + r.ancho for r in mediadoras) + 16
            # Por el lado que quede dentro del lienzo y más cerca.
            borde = (izquierda if (izquierda - raiz.x) < (raiz.x + raiz.ancho - derecha)
                     else derecha)
            borde = min(max(borde, raiz.x + 8), raiz.x + raiz.ancho - 8)
            # Hay dos entradas al destino: por su vertical, bajando del pasillo, y de
            # costado, a su altura. La primera es la de siempre y no siempre vale —si el
            # equipo está en una columna de áreas apiladas, la vertical atraviesa a los
            # que tenga encima—; la segunda rodea más, pero llega de lado. Se prueba la
            # de siempre y, si tacha algo, la de costado.
            en_cuarto = [(pa[0], salida), (pa[0], arranque), (borde, arranque),
                         (borde, y), (pz[0], y), (pz[0], entrada)]
            de_lado = [(pa[0], salida), (pa[0], arranque), (borde, arranque),
                       (borde, pz[1]), (pz[0], pz[1])]
            pliego = estorban(rol_a, rol_z)
            if _libre(en_cuarto, pliego):
                puntos, donde_entra = en_cuarto, y
            else:
                puntos, donde_entra = de_lado, pz[1]
            return "".join([
                _codo(puntos),
                # El punto de salida es el mismo para las tres bajadas de un router entre
                # áreas, así que el rótulo va donde el cable ya va por su carril: con la
                # coordenada de salida, tres puertos se escribían uno encima de otro.
                _pide_rotulo(x_via, arranque, la, arriba=not abajo),
                _pide_rotulo(pz[0] + (12 if borde > pz[0] else -12), donde_entra, lz,
                             arriba=abajo),
            ])
        # `estorban` devuelve los símbolos y los nombres que un cable no puede tachar.
        # Se consulta aquí también: bajar entre dos áreas no basta con rodear las cajas
        # que haya en medio —un cable puede pasar por dentro de una caja vacía sin
        # tachar nada y, sin embargo, cruzar el símbolo y el nombre del equipo que vive
        # en ella, que es lo que hace ilegible el plano—.
        pliego = estorban(rol_a, rol_z)

        def ruta(xv: float) -> list[tuple[float, float]]:
            """El recorrido de siempre: baja por `xv` y entra de costado."""
            return [(pa[0], salida), (pa[0], arranque), (xv, arranque),
                    (xv, y), (pz[0], y), (pz[0], entrada)]

        elegido, x_rotulo = None, x_via
        # Primero el carril natural y sus vecinos: un equipo que estorba en la vertical
        # se esquiva moviendo el tramo lo justo, sin dar la vuelta al dibujo.
        for xv in (x_via, x_via - 34, x_via + 34, x_via - 68, x_via + 68):
            if _libre(ruta(xv), pliego):
                elegido, x_rotulo = ruta(xv), xv
                break
        if elegido is None:
            # Y si la vertical entera está ocupada —una columna de áreas apiladas—, se
            # rodea por fuera de lo que estorba, por el costado que quede más cerca.
            choques = [c for c in pliego if _cruza(((x_via, arranque), (x_via, y)), c)]
            if choques:
                para_bordes = (min(c[0] for c in choques) - 18,
                               max(c[2] for c in choques) + 18)
                para_bordes = tuple(min(max(b, raiz.x + 8), raiz.x + raiz.ancho - 8)
                                    for b in para_bordes)
                for borde in para_bordes:
                    prueba = ruta(borde)
                    if _libre(prueba, pliego):
                        elegido, x_rotulo = prueba, borde
                        break
        puntos = elegido or ruta(x_via)
        return "".join([
            _codo(puntos),
            # Igual que arriba: el rótulo sigue a su carril, no al punto común de salida.
            _pide_rotulo(x_rotulo, arranque, la, arriba=not abajo),
            _pide_rotulo(pz[0], entrada, lz, arriba=abajo),
        ])

    # Las cajas de los rótulos de salida, de una vez: el trazado de cada cable las
    # consulta para no tacharlas, y calcularlas dentro del bucle sería repetir el mismo
    # cálculo una vez por cable.
    cajas_de_salidas = [_enlace_de_salida(enlace, nube_del_exterior, raiz,
                                          raiz.banda_salidas)[1]
                        for enlace in enlaces_de_salida]

    # Los tramos de todos los cables dibujados. Los rótulos de boca se colocan
    # después contra ellos: un rótulo que se aparta de los nombres pero se queda sobre
    # el cable de al lado sigue sin poder leerse.
    trazos_de_los_cables: list = []
    for rol_a, puerto_a, rol_z, puerto_z in cables:
        # El cable lleva sus dos puntas y sus dos puertos en atributos `data-*`: es lo que
        # permite al mapa de la vista atar cada cable al puerto del que sale —y nombrarlo
        # como se llama en el laboratorio— sin recalcular nada por su cuenta.
        dibujo = cable_entre(rol_a, puerto_a, rol_z, puerto_z)
        piezas.append(
            f'<g class="cable" data-a="{_esc(rol_a)}" '
            f'data-pa="{ordinal_de.get((rol_a, puerto_a), puerto_a)}" '
            f'data-z="{_esc(rol_z)}" data-pz="{ordinal_de.get((rol_z, puerto_z), puerto_z)}">'
            f"{dibujo}</g>"
        )
        trazos_de_los_cables.extend(_tramos_del_dibujo(dibujo))

    # Los rótulos de boca se colocan al final, ya con todo lo demás escrito: contra los
    # nombres de los equipos, los rótulos de las áreas y los de las otras bocas. Con
    # nombres de boca de verdad (`ether2`, `sfp+1`) —más anchos que un `p1`—, dos rótulos
    # vecinos, o uno y el nombre del equipo de al lado, se montaban; cada uno se aparta a
    # lo largo de su propio carril, con pasos cortos, hasta encontrar un hueco limpio.
    ya_escrito = list(rotulos)
    for rol in nombres:
        # Renglón a renglón: el nombre va en cuerpo grande y las direcciones en
        # pequeño, y el rótulo de una boca se montaba con la dirección del equipo de
        # al lado —la caja del nombre, sola, no cubría esos renglones. Vale también
        # para un equipo sin modelo: su nombre ocupa igual, y un rótulo escrito encima
        # deja el plano sin decir qué equipo es cuál.
        (cx, cy) = punto_de(rol)
        ya_escrito += _cajas_de_la_etiqueta(cx, cy, _que_dice(por_nodo[rol]),
                                            lados[rol], tipos[rol], deslices[rol])
    # El símbolo también ocupa, y se dibuja DESPUÉS de los rótulos de boca: uno que cae
    # dentro de su equipo queda tapado por su fondo blanco y esa punta se queda sin
    # identificar. Se cuenta el de todos —también el de la propia punta, que es donde el
    # primer sitio natural suele caer— para que el rótulo salga a leer su número.
    ya_escrito += list(simbolos.values())
    for rotulo in rotulos_de_boca:
        x, y, numero, arriba = rotulo
        texto = numero if isinstance(numero, str) else f"p{numero}"
        ancho = len(texto) * 9 * 0.52
        # Primero se prueba a lo largo del carril, del sitio natural hacia ambos lados;
        # y luego al otro lado del cable. Un cable hermano que baja en paralelo deja el
        # hueco de la derecha demasiado estrecho, y el rótulo se metía en él: escrito a
        # la izquierda se lee sin apartarlo de su boca. Los dos costados se prueban en
        # cada paso —no sólo a la altura natural— porque un cable VERTICAL deja su
        # carril libre de arriba abajo: apartarse sólo en `y` no lo saca de la línea, y
        # el rótulo seguía partido por su propio cable.
        pasos = (0, -11, 11, -22, 22, -33, 33, -44, 44, -55, 55, -66, 66, -77, 77)
        # Cerca manda sobre el lado: se prueban los dos costados en cada paso. Agotar
        # todos los desplazamientos verticales de un lado antes de mirar el otro mandaba
        # el rótulo a 60 px de su boca —por encima del nombre del equipo, que quedaba
        # entre el número y su cable— habiendo un hueco limpio a 11 px de costado.
        huecos = [(dx, paso) for paso in pasos
                  for dx in (0.0, -ancho - 9, ancho + 9)]
        for dx, paso in huecos:
            caja = _caja_del_rotulo(x + dx, y + paso, numero, arriba)
            if any(_se_tocan(caja, otra) for otra in ya_escrito):
                continue
            # Tampoco un cable: la caja del rótulo puede estar libre de textos y aun
            # así quedar partida por una línea, que es lo que lo hace ilegible. Cuenta
            # también el propio cuando el hueco se busca a lo largo de su carril: un
            # rótulo que se aparta de un nombre y se mete en su cable sigue sin leerse.
            if any(_cruza(tramo, caja) for tramo in trazos_de_los_cables):
                continue
            x += dx
            y += paso
            break
        rotulo[0], rotulo[1] = x, y
        ya_escrito.append(_caja_del_rotulo(x, y, numero, arriba))
    if rotulos_de_boca:
        piezas.append("".join(_puerto(x, y, numero, arriba=arriba)
                              for x, y, numero, arriba in rotulos_de_boca))

    # Cada salida a internet es la pata rótulada de su router de borde hasta la nube del
    # exterior. El router la declara en sus interfaces y NO lleva cable (ADR 0018): sin
    # esta vuelta no habría dónde dibujarla, y el plano dejaría de decir por dónde sale
    # cada sede. La única nube del plano es el tránsito del proveedor.
    ocupado_por_salidas: list[tuple[float, float, float, float]] = []
    for enlace in enlaces_de_salida:
        dibujo, ocupada = _enlace_de_salida(enlace, nube_del_exterior, raiz,
                                           raiz.banda_salidas, trazos_de_los_cables)
        piezas.append(dibujo)
        ocupado_por_salidas.append(ocupada)

    # Una nube sin equipos nuestros no tiene a qué atar la línea: se entra por su base.
    # Es el caso de un tránsito declarado entre dos sedes —el proveedor no está dentro,
    # pero las dos se ven por ahí—: sin esta pata el tránsito quedaba suelto y el plano
    # dejaba de decir que esas dos sedes se hablan.
    for nodo in lab["nodes"]:
        for boca, nombre in identity.patas_declaradas(nodo):
            nube = por_red.get(nombre)
            if nube is None or not nube.nube or _equipos_de(nube):
                continue
            if nodo["role"] in nube.dentro:
                continue
            piezas.append(_pata_a_la_nube(punto_de(nodo["role"]), nube,
                                          SIMBOLO[tipos[nodo["role"]]],
                                          identity.nombre_abreviado_de_boca(
                                              identity.etiqueta_de_pata(nodo, boca)),
                                          tuple(r for r in regiones
                                                if r.nube and r is not nube)))

    # Una red sin equipos nuestros se alcanza con una pata hasta su borde: dentro no
    # hay a qué atar la línea.
    for rol, suyas in patas.items():
        for pata in suyas:
            if rol in pata.dentro or pata.nube:
                continue
            px, py = punto_de(rol)
            if pata.x <= px <= pata.x + pata.ancho and pata.y <= py <= pata.y + pata.alto:
                # El equipo ya está dentro del área: la pata no hay que dibujarla.
                continue
            if not _equipos_de(pata):
                piezas.append(_pata_de_area((px, py), pata, SIMBOLO[tipos[rol]]))

    textos: list[str] = []
    puntos: list[tuple[float, float]] = [(0.0, 0.0), (raiz.ancho, raiz.alto)]
    # El lienzo cuenta también las cajas: el rótulo de una salida a internet se escribe
    # bajo la nube —y con dos filas baja hasta el techo de la compañía—, y sin contarlo
    # el SVG lo recortaría por el borde. La raíz sola no basta.
    for region in regiones:
        puntos += [(region.x, region.y),
                   (region.x + region.ancho, region.y + region.alto)]
    for x0, y0, x1, y1 in ocupado_por_salidas:
        puntos += [(x0, y0), (x1, y1)]
    for region in regiones:
        for rol, (cx, cy) in region.dentro.items():
            piezas.append(_simbolo(tipos[rol], cx, cy, rol=rol))
            lineas = _que_dice(por_nodo[rol])
            textos.append(_etiqueta(cx, cy, lineas, clase=tipos[rol], lado=lados[rol],
                                    desliz=deslices[rol]))
            # El nombre va al costado del símbolo y puede salirse del área: el lienzo
            # tiene que contarlo, o la última letra se corta en el borde del dibujo.
            puntos += [(cx - 96, cy - 34), (cx + 96, cy + 66)]

    xs = [p[0] for p in puntos]
    ys = [p[1] for p in puntos]
    minx, miny = min(xs), min(ys)
    ancho = max(xs) - minx + 2 * MARGEN
    alto = max(ys) - miny + 2 * MARGEN + CABECERA
    dx, dy = MARGEN - minx, MARGEN + CABECERA - miny
    return ("\n".join([
        (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho:.0f}" height="{alto:.0f}" '
         f'viewBox="0 0 {ancho:.0f} {alto:.0f}" role="img" '
         f'aria-label="Plano de {_esc(lab["lab"])}">'),
        f'<rect width="{ancho:.0f}" height="{alto:.0f}" fill="#ffffff"/>',
        (f'<text x="{ancho / 2:.1f}" y="28" text-anchor="middle" font-family="{FUENTE}" '
         f'font-size="15" font-weight="650" fill="{TINTA}">{_esc(lab["lab"])}</text>'),
        (f'<text x="{ancho / 2:.1f}" y="45" text-anchor="middle" font-family="{FUENTE}" '
         f'font-size="11.5" fill="{TENUE}">'
         f'{_esc(" · ".join(_bloque(s) for s in lab.get("address_spaces") or []))}</text>'),
        f'<g transform="translate({dx:.1f},{dy:.1f})">',
        *_puentes_de_cables(piezas),
        *textos,
        "</g>",
        "</svg>",
        "",
    ]))


def _todas(raiz: Region) -> list[Region]:
    """La raíz y todo lo que cuelga de ella, en orden de dibujo: de fuera hacia dentro."""
    salida = [raiz]
    for hija in raiz.hijas:
        salida += _todas(hija)
    return salida


def _que_dice(nodo: dict) -> list[str]:
    """El nombre y sus direcciones, una por pata: lo que no cambia no se esconde."""
    direcciones: list[str] = []
    for red in _redes_de(nodo):
        direccion = _direccion_de(nodo, red if len(_redes_de(nodo)) > 1 else None)
        if direccion and direccion not in direcciones:
            direcciones.append(direccion)
    if not direcciones:
        direccion = _direccion_de(nodo)
        if direccion:
            direcciones.append(direccion)
    return [nodo["role"], *direcciones]


def _orden_de_lados(banda: bool) -> tuple[str, ...]:
    """En qué orden se prueban los lados cuando el que pide el aire no cabe.

    En una banda los cables entran por la horizontal, así que un nombre a la derecha o
    a la izquierda se escribe encima de ellos: el lateral sólo se prueba cuando ni
    arriba ni abajo queda sitio. Fuera de una banda manda el orden de lectura.
    """
    if banda:
        return ("abajo", "arriba", "derecha", "izquierda")
    return ("abajo", "derecha", "izquierda", "arriba")


def _lado(rol: str, punto_de, cables: list[tuple[str, str]],
          caja: Region | None = None, ancho_etiqueta: float = 96.0,
          banda: bool = False) -> str:
    """De qué lado cabe el nombre: el que más lejos queda de sus conexiones.

    `caja` es el área donde vive el equipo: un lado que deja el nombre fuera de su
    caja no vale, por mucho aire que tenga. Era lo que pasaba con la dirección de un
    servidor en la columna de la derecha, escrita cruzando el borde del departamento.
    """
    cx, cy = punto_de(rol)

    def dentro_del_lado(lado: str) -> bool:
        if caja is None:
            return True
        if lado == "derecha":
            return cx + 33 + ancho_etiqueta <= caja.x + caja.ancho
        if lado == "izquierda":
            return cx - 33 - ancho_etiqueta >= caja.x
        if lado == "abajo":
            return cy + 37 + 12 <= caja.y + caja.alto
        return cy - 37 - 12 >= caja.y

    rumbos = []
    for a, z in cables:
        if a != rol and z != rol:
            continue
        otro = z if a == rol else a
        if otro.startswith("red:"):
            continue
        try:
            ox, oy = punto_de(otro)
        except KeyError:
            continue
        dx, dy = ox - cx, oy - cy
        largo = math.hypot(dx, dy)
        if largo > 1:
            rumbos.append((dx / largo, dy / largo))
    if not rumbos:
        return "abajo"
    mejor, aire = "abajo", -10.0
    # En una banda —un tramo horizontal entre dos aparatos— los cables llegan al
    # símbolo por la horizontal, y un nombre escrito al lado se cruza con ellos. Sólo
    # quedan arriba y abajo; si ninguno cabe, el llamante prueba el resto de lados.
    if banda:
        rumbos_de_lado = (("arriba", (0, -1)), ("abajo", (0, 1)))
    else:
        rumbos_de_lado = (("abajo", (0, 1)), ("derecha", (1, 0)),
                          ("izquierda", (-1, 0)), ("arriba", (0, -1)))
    for candidato, (ux, uy) in rumbos_de_lado:
        hueco = min(1 - (ux * ex + uy * ey) for ex, ey in rumbos)
        if not dentro_del_lado(candidato):
            hueco -= 10.0   # sacar el nombre de su caja es peor que pisar un cable
        if hueco > aire + 1e-9:
            mejor, aire = candidato, hueco
    return mejor


def _pata_de_area(inicio: tuple[float, float], region: Region,
                  tam: tuple[float, float]) -> str:
    """La pata de un equipo al área que toca, por el pasillo y sin cruzar cajas.

    Una diagonal del router al rincón de un área atraviesa las áreas que haya en
    medio —y el plano acabaría diciendo que ese cable pasa por dentro de otro
    departamento—, así que la pata baja primero, corre por el pasillo que queda
    sobre las áreas y entra por el techo de la suya. Es como se cablea de verdad.
    """
    cx, cy = inicio
    x0, y0 = region.x, region.y
    x1, y1 = region.x + region.ancho, region.y + region.alto
    mitad = region.x + region.ancho / 2
    arriba = cy < y0
    if arriba or cy > y1:
        pasillo = y0 - 10 if arriba else y1 + 10
        salida = cy + tam[1] / 2 + 2 if arriba else cy - tam[1] / 2 - 2
        borde = y0 if arriba else y1
        return _codo([(cx, salida), (cx, pasillo), (mitad, pasillo), (mitad, borde)])
    # A la altura del área: se entra por el costado que mira al equipo.
    x = x0 if cx < x0 else x1
    y = min(max(cy, y0 + 26), y1 - 26)
    return _linea(inicio, (x, y), tam, (1.0, 1.0))


def _caja_del_rotulo(x: float, y: float, numero, arriba: bool) -> tuple:
    """La caja que ocupa un rótulo de boca: la cuenta que usa el plano para no montarlos.

    Se cuenta igual que `_puerto` lo dibuja —a 6 px de la boca, 9 px de letra— y con el
    mismo ancho estimado que la prueba de legibilidad, para que lo que aquí se da por
    libre sea de verdad hueco.
    """
    texto = numero if isinstance(numero, str) else f"p{numero}"
    x0 = x + 6
    y0 = y + (-3 if arriba else 4)
    return (x0, y0 - 9 * 0.8, x0 + len(texto) * 9 * 0.52, y0 + 9 * 0.25)


def _sitio_del_puerto(x: float, y: float, numero,
                      ajenos=()) -> tuple[float, float]:
    """Dónde escribir un rótulo de boca sin que lo tache un cable ajeno.

    El rótulo nace a un lado de su boca; si otro cable pasa justo por ahí, se prueba a
    lo largo y al otro lado del cable, que es donde una línea paralela deja hueco. Sin
    esto, el puerto de una salida a Internet quedaba partido por el cable del router de
    al lado y se leía como otro número.
    """
    texto = numero if isinstance(numero, str) else f"p{numero}"
    ancho = len(texto) * 9 * 0.52
    huecos = [(0.0, paso) for paso in (0, -11, 11, -22, 22, -33, 33)]
    huecos += [(-ancho - 9, paso) for paso in (0, -11, 11, -22, 22)]
    for dx, paso in huecos:
        caja = _caja_del_rotulo(x + dx, y + paso, numero, True)
        if not any(_cruza(tramo, caja) for tramo in ajenos):
            return x + dx, y + paso
    return x, y


def _puerto(x: float, y: float, numero, arriba: bool = True) -> str:
    """El rótulo de una boca, junto al cable y pegado a su equipo.

    Sin esto un switch es una caja con líneas: no se sabe por dónde entra cada cable,
    y el plano deja de servir para cablear. Va a dos o tres píxeles de la boca: más
    adentro se escribía encima del nombre y de las direcciones del propio equipo.

    `numero` es la etiqueta ya resuelta: el nombre real de la boca (`sfp-sfpplus1`) en un
    aparato de catálogo, o `p{N}` en un equipo sin modelo. Se admite un entero por
    comodidad —se rotula `p{N}`— para no tocar los sitios que aún pasan el número.
    """
    texto = numero if isinstance(numero, str) else f"p{numero}"
    dy = -3 if arriba else 4
    return (f'<text x="{x + 6:.1f}" y="{y + dy:.1f}" font-family="{FUENTE}" '
            f'font-size="9" fill="{TENUE}">{texto}</text>')


def _pata_a_la_nube(inicio: tuple[float, float], nube: Region,
                    tam: tuple[float, float], numero,
                    otras: tuple[Region, ...] = ()) -> str:
    """La pata de un equipo a una nube que no tiene equipos nuestros dentro.

    Una nube sin equipos —el tránsito del proveedor declarado entre dos sedes, sin nada
    dentro— no tiene a qué atar un cable, pero sí una base por la que entrar: sin esta
    pata el tránsito se quedaba suelto y el plano dejaba de decir que esas dos sedes se
    ven. Entra por la base VISIBLE de la nube —el tramo de su contorno, no el borde de
    su caja—, por el lado del equipo, y su puerto va en el tramo horizontal: pegado al
    equipo, el número caía bajo su propio nombre y sus direcciones.

    Si entre el equipo y esa base hay otra nube, sube por fuera de ella: en vertical
    atravesaría la de en medio y el plano diría que ese equipo se asoma a una red que
    no es la suya.
    """
    cx, cy = inicio
    arranque = cy - tam[1] / 2 - 2
    izquierda, derecha, base = _base_de_la_nube(nube)
    destino = min(max(cx, izquierda), derecha)
    estorbo = [otra for otra in otras
               if _cruza(((destino, arranque), (destino, base)),
                         (otra.x, otra.y, otra.x + otra.ancho, otra.y + otra.alto))]
    if estorbo:
        # Por el costado de la pila que queda más cerca del equipo, y se corre a la
        # altura del aire que queda entre la nube de destino y la que estorba: por ahí
        # no hay ninguna caja, y la pata entra por el bulto de la base que mira a ese lado.
        x0 = min(otra.x for otra in estorbo) - 18
        x1 = max(otra.x + otra.ancho for otra in estorbo) + 18
        carril = x0 if abs(cx - x0) <= abs(x1 - cx) else x1
        paso = (min(otra.y for otra in estorbo) + base) / 2
        dentro = izquierda if carril < cx else derecha
        return "".join([
            _codo([(cx, arranque), (carril, arranque), (carril, paso),
                   (dentro, paso), (dentro, base)]),
            _puerto((cx + carril) / 2, arranque - 4, numero),
        ])
    carril = base + max(10.0, (arranque - base) / 2)
    return "".join([
        _codo([(cx, arranque), (cx, carril), (destino, carril), (destino, base)]),
        _puerto(cx + (destino - cx) * 0.5, carril - 2, numero),
    ])


def _entrada_del_exterior(nube: Region | None, raiz: Region) -> tuple[float, float]:
    """El tramo por el que se entra en el exterior, de izquierda a derecha.

    Con nube del proveedor se entra por su base visible —el tramo de la silueta, no el
    borde de su caja: por fuera de él la pata acaba en el blanco—; sin ella el exterior
    no tiene caja —el laboratorio no declara tránsito— y la salida entra por el mismo
    sitio por el que saldría la raíz, que es el borde del dibujo.
    """
    if nube is None:
        return raiz.x + 30, raiz.x + raiz.ancho - 30
    izquierda, derecha, _ = _base_de_la_nube(nube)
    return izquierda, derecha


def _base_del_exterior(nube: Region | None, raiz: Region, banda: float) -> float:
    """La altura por la que una salida entra en el exterior.

    Sin nube, esa altura es la banda que se reserva sobre la raíz —el aire que le queda al
    exterior cuando no se dibuja—, así que la banda entra en la cuenta: la salida no puede
    entrar por debajo de su propio rótulo.
    """
    if nube is not None:
        return _base_de_la_nube(nube)[2]
    return raiz.y - HUECO_NUBE - banda - 8


def _aire_del_exterior(nube: Region | None, banda: float) -> float:
    """Lo que el dibujo deja por encima de su raíz cuando el exterior no tiene nube.

    Sin tránsito declarado no hay caja a la que subir el enlace: la salida entra por el
    borde del dibujo, y ese borde tiene que caer DENTRO del lienzo. Con la raíz en cero,
    el enlace y su rótulo quedaban en coordenadas negativas —el SVG los enseñaba porque
    se traslada al escribir, pero el mapa lee las mismas coordenadas antes de trasladar
    y los dibujaba fuera de su lienzo—. Se reserva, pues, la banda del exterior; y sólo
    cuando hay salidas que la pidan: un laboratorio sin exterior no deja aire de más.
    """
    if nube is not None or not banda:
        return 0.0
    return HUECO_NUBE + banda + 8


def _ancho_del_rotulo_de_salida(titulo: str, subred: str) -> float:
    """Lo que se estima que ocupa de ancho el rótulo de una salida, con holgura.

    Se mide de sobra a propósito: la vista dibuja sus cajas de texto con su propia regla
    —`mapa.tamano_de_rotulo`, 6.4 por letra— y, si esta midiera menos, dos rótulos que
    aquí caben en la misma fila se pisarían en el mapa sin que ninguna prueba lo viera.
    """
    return max(len(titulo), len(subred)) * LETRA_ROTULO + RELLENO_ROTULO


def _tramo_del_rotulo(salida: dict) -> tuple[float, float]:
    """De dónde a dónde llega a lo ancho el rótulo de una salida."""
    return salida["medio"] - salida["ancho"] / 2, salida["medio"] + salida["ancho"] / 2


def _filas_de_los_rotulos(salidas: list[dict]) -> list[list[dict]]:
    """Reparte los rótulos de las salidas en filas, para que ninguno pise a otro.

    El rótulo de una salida —su nombre y su tramo— es mucho más ancho que el símbolo de su
    router, y los routers de borde de tres sedes hermanas apiladas comparten el techo de
    la compañía con ochenta píxeles entre ellos: a la misma altura, los tres rótulos se
    escribían uno encima de otro. El primero que cabe en una fila entra en ella y el que
    no abre una nueva, de izquierda a derecha. Devuelve las filas, de arriba abajo.
    """
    filas: list[list[dict]] = []
    for salida in sorted(salidas, key=lambda s: s["medio"]):
        izquierda, derecha = _tramo_del_rotulo(salida)
        for fila in filas:
            if all(izquierda >= _tramo_del_rotulo(otra)[1]
                   or _tramo_del_rotulo(otra)[0] >= derecha for otra in fila):
                fila.append(salida)
                break
        else:
            filas.append([salida])
    return filas


def _repartir_entradas(enlaces: list[dict]) -> None:
    """Da a cada salida un punto de entrada distinto de los de las demás.

    Dos routers que comparten techo pueden pedir el mismo punto: si los dos caen a un
    lado del tramo del exterior, el recorte los manda al mismo borde, sus patas se
    dibujan sobre la misma vertical y sus rótulos comparten carril —se leen como una
    salida repetida—. Se separan en el orden en que entran y sin salirse del tramo; si
    no caben separadas, se reparten a lo ancho de él.
    """
    if len(enlaces) < 2:
        return
    izquierda, derecha = enlaces[0]["izquierda"], enlaces[0]["derecha"]
    orden = sorted(range(len(enlaces)), key=lambda i: enlaces[i]["destino"])
    xs = [enlaces[i]["destino"] for i in orden]
    paso = min(SEPARACION_ENTRADAS, (derecha - izquierda) / (len(enlaces) + 1))
    for i in range(1, len(xs)):
        xs[i] = max(xs[i], xs[i - 1] + paso)
    if xs[-1] > derecha + 1e-9:
        hueco = (derecha - izquierda) / (len(enlaces) + 1)
        xs = [izquierda + hueco * (k + 1) for k in range(len(enlaces))]
    for i, x in zip(orden, xs):
        enlaces[i]["destino"] = x


def _asentar_salidas(enlaces: list[dict], punto_de: Callable[[str], tuple[float, float]],
                     tipos: dict[str, str]) -> None:
    """Recoloca los enlaces sobre sus routers y reparte sus puntos de entrada.

    Se llama dos veces: la segunda, cuando la banda de los rótulos ha crecido y los
    routers de borde han bajado con el techo de su empresa. Un enlace que se quedara con
    el arranque de la primera colocación flotaba —su pata empezaba decenas de píxeles por
    encima del símbolo del que sale—, que es justo lo que la pata no puede hacer.
    """
    for enlace in enlaces:
        cx, cy = punto_de(enlace["rol"])
        enlace["cx"] = cx
        enlace["arranque"] = cy - SIMBOLO[tipos[enlace["rol"]]][1] / 2 - 2
        enlace["destino"] = min(max(cx, enlace["izquierda"]), enlace["derecha"])
    _repartir_entradas(enlaces)
    for enlace in enlaces:
        ancho = SIMBOLO[tipos[enlace["rol"]]][0]
        # El enlace sale del equipo por su costado, no por su centro: por el centro baja
        # el cable de tránsito hasta el propio router, y dos líneas sobre la misma
        # vertical se leen como una sola. Se aparta hacia el lado por el que va a entrar.
        enlace["salida_x"] = enlace["cx"] + (ancho / 2 + 6) * (
            1 if enlace["destino"] >= enlace["cx"] else -1)
        # El rótulo cuelga del carril, centrado en él: el nombre de la salida en cuerpo
        # de cabecera y su tramo debajo, como el rótulo de un área.
        enlace["medio"] = (enlace["cx"] + enlace["destino"]) / 2


def _salidas_a_internet(lab: dict, raiz: Region, nube: Region | None,
                        punto_de: Callable[[str], tuple[float, float]],
                        tipos: dict[str, str], salidas: dict[str, dict]) -> list[dict]:
    """Los enlaces de las salidas a internet: de qué equipo sale cada una y por dónde entra.

    Una salida (`exit: true`) no es un área del plano —dentro de ella no hay nada que
    numerar—: es la frontera por la que su sede se asoma al exterior, y su enlace se dibuja
    desde el equipo que la declara. Aquí se decide lo que no depende de la altura —por
    dónde sale del equipo, por dónde entra en la nube y cuánto ocupa su rótulo—, que es
    justo lo que hace falta para saber en cuántas filas caben sus rótulos antes de
    reservarles la banda que piden.

    El puerto sale de `identity.patas_declaradas`: en un aparato de catálogo `networks` es
    un mapa boca->red y recorrerlo por posición rotularía la salida con un `p{N}` que no
    es la boca que la lleva —el rótulo tiene que decir `ether2` o `sfp1`, como el cable—.
    """
    import identity  # noqa: PLC0415  (el módulo se importa desde tools/)
    izquierda, derecha = _entrada_del_exterior(nube, raiz)
    nubes_del_lab = {red["name"] for red in lab.get("networks") or []
                     if red.get("shape") == "cloud"}
    enlaces = []
    for nodo in lab["nodes"]:
        patas = list(identity.patas_declaradas(nodo))
        # Un equipo metido en una nube y sin otra pata fuera de ella no tiene salida que
        # dibujar: su pata al mundo nace de la nube misma, y una línea de la nube a la
        # nube no dice nada. Es el router del proveedor cuando es él quien traduce y sale
        # (ADR 0045). Un router de borde también pisa la nube, pero tiene su sede fuera:
        # su salida se dibuja como siempre, y un equipo que sólo tiene la salida —sin
        # nube— sigue dibujándose en el techo.
        nombres = [pata if isinstance(pata, str) else (pata or {}).get("name")
                   for _, pata in patas]
        dentro_de_la_nube = (
            any(n in nubes_del_lab for n in nombres)
            and not any(n and n not in nubes_del_lab and n not in salidas
                        for n in nombres))
        for boca, nombre in patas:
            if dentro_de_la_nube:
                continue
            salida = salidas.get(nombre)
            if salida is None:
                continue
            titulo = salida.get("title") or salida["name"]
            subred = _bloque(salida["address"])
            enlaces.append({
                "rol": nodo["role"],
                "puerto": identity.nombre_abreviado_de_boca(
                    identity.etiqueta_de_pata(nodo, boca)),
                "titulo": titulo, "subred": subred,
                "izquierda": izquierda, "derecha": derecha,
                "ancho": _ancho_del_rotulo_de_salida(titulo, subred),
            })
    _asentar_salidas(enlaces, punto_de, tipos)
    return enlaces


def _enlace_de_salida(enlace: dict, nube: Region | None, raiz: Region,
                      banda: float, ajenos=()) -> tuple[str, tuple]:
    """El enlace de una salida: la pata discontinua, su rótulo y la caja que ocupa.

    Una salida (`exit: true`) no es un área del plano —dentro de ella no hay nada que
    numerar—: es la frontera por la que su sede se asoma al exterior. Se dibuja como una
    pata DISCONTINUA que sube del router de borde al exterior, con su puerto pegado al
    router y su rótulo colgado del carril. Así se lee que ESA sede sale por ahí sin dibujar
    una nube por sede: tres nubes se leerían como tres internets, y la única nube del plano
    es el tránsito del proveedor, que lleva sus equipos dentro.

    La caja del rótulo viaja en los `data-*` del grupo —como la de cada área— para que el
    mapa de la vista escriba el nombre y el tramo de la salida donde el plano los dibuja.
    Y se devuelve además la caja que ocupa el enlace entero —el rótulo y la pata—, que es
    lo que el lienzo tiene que contar para no recortar el dibujo.
    """
    titulo, subred, medio = enlace["titulo"], enlace["subred"], enlace["medio"]
    base = _base_del_exterior(nube, raiz, banda)
    carril = base + min(ALTO_SALIDA - 22, max(12.0, (enlace["arranque"] - base) / 2))
    # El rótulo baja una fila por cada rótulo de al lado que no le dejaba sitio: dos
    # salidas cuyos equipos comparten techo caen a la misma altura y a la misma distancia.
    y = carril + 4 + enlace["fila"] * ALTO_FILA
    # El rótulo no se sale del dibujo por el costado: si su carril cae tan a la izquierda
    # o tan a la derecha que la caja asomaría, se arrima al borde. El SVG lo salvaría con
    # su margen —se dibuja trasladado—, pero el mapa lee estas mismas coordenadas sin
    # trasladar y dibujaba el rótulo recortado.
    hueco = max(0.0, raiz.ancho - enlace["ancho"])
    izquierda = min(max(medio - enlace["ancho"] / 2, raiz.x), raiz.x + hueco)
    centro = izquierda + enlace["ancho"] / 2
    caja = (izquierda, y, enlace["ancho"], ALTO_ROTULO)
    pata = [(enlace["cx"], enlace["arranque"]), (enlace["salida_x"], enlace["arranque"]),
            (enlace["salida_x"], carril), (enlace["destino"], carril),
            (enlace["destino"], base)]
    dibujo = "".join([
        (f'<g class="salida" data-salida="{_esc(titulo)}" data-bloque="{_esc(subred)}" '
         f'data-x="{caja[0]:.1f}" data-y="{caja[1]:.1f}" data-ancho="{caja[2]:.1f}" '
         f'data-alto="{caja[3]:.1f}">'),
        _codo(pata, discontinua=True),
        # El puerto es de quien sale: va sobre el tramo vertical propio, por encima del
        # carril, para no caer bajo el rótulo de su propia salida. Se aparta, además, de
        # los cables ya dibujados: el de al lado baja justo por donde iría el número.
        _puerto(*_sitio_del_puerto(enlace["salida_x"], carril - 4, enlace["puerto"],
                                   ajenos), enlace["puerto"]),
        (f'<text x="{centro:.1f}" y="{y + 11:.1f}" text-anchor="middle" '
         f'font-family="{FUENTE}" font-size="12.5" font-weight="650" fill="{EQUIPO_TRAZO}" '
         f'paint-order="stroke" stroke="#ffffff" stroke-width="3.2">{_esc(titulo)}</text>'),
        (f'<text x="{centro:.1f}" y="{y + 25:.1f}" text-anchor="middle" '
         f'font-family="{FUENTE}" font-size="10.5" fill="{TENUE}" '
         f'paint-order="stroke" stroke="#ffffff" stroke-width="3">{_esc(subred)}</text>'),
        "</g>",
    ])
    xs = [caja[0], caja[0] + caja[2]] + [p[0] for p in pata]
    ys = [caja[1], caja[1] + caja[3]] + [p[1] for p in pata]
    return dibujo, (min(xs), min(ys), max(xs), max(ys))


def _codo(puntos: list[tuple[float, float]], discontinua: bool = False) -> str:
    """Una línea de varios tramos, en ángulo recto.

    `discontinua` marca lo que no es un cable del laboratorio —la salida a internet—:
    con el trazo partido se distingue de un vistazo de los cables que sí lo son.
    """
    trazo = " ".join(f"{x:.1f},{y:.1f}" for x, y in puntos)
    guion = ' stroke-dasharray="5 4"' if discontinua else ''
    return (f'<polyline points="{trazo}" fill="none" stroke="{LINEA}" '
            f'stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"{guion}/>')


# Un cable no se empalma con otro: pasan por el mismo sitio, no se tocan. Donde dos
# cables se cruzan se dibuja un puentecito —el de arriba salta al de abajo—, que es como
# se lee un plano de cableado y como se distingue un cruce de un empalme. Sin él, dos
# cables que se cruzan en ángulo recto parecen uno solo que gira.
_PUENTE_RADIO = 4.5
# Un cable es SIEMPRE un grupo `cable`, pero su trazo no siempre es un `polyline`:
# `cable_entre` escribe `line` cuando el cable va recto y añade los rótulos de boca
# dentro del grupo cuando no hay modelos de catálogo. Exigir un `polyline` exclusivo
# dejaba esos cables sin mirar —y, peor, sin guardar en `vistas`—, así que los
# posteriores no veían sus cruces y quedaban como posibles empalmes. Se lee el grupo
# entero y se sustituye SÓLO su trazo, para no perder los rótulos que lo acompañan.
_CABLE_RX = re.compile(r'(<g class="cable"[^>]*>)(.*?)(</g>)', re.S)
_TRAZO_RX = re.compile(
    r'<polyline points="([^"]*)"[^>]*/>'
    r'|<line x1="([\d.eE+-]+)" y1="([\d.eE+-]+)" x2="([\d.eE+-]+)" y2="([\d.eE+-]+)"[^>]*/>')


def _tramos_de(puntos: list[tuple[float, float]]):
    """Los tramos rectos de un recorrido, en pares de punta a punta."""
    return [(puntos[i], puntos[i + 1]) for i in range(len(puntos) - 1)
            if puntos[i] != puntos[i + 1]]


def _cruce_de(uno, otro):
    """El punto donde dos segmentos se cortan por dentro, o `None`.

    Vale cualquier ángulo: con los cables en recta (ADR 0056) la mayoría de los cruces
    ya no son perpendicular-horizontal-con-vertical, y reconocer sólo ése dejaba sin
    puente justo los cruces que el dibujo nuevo produce más.
    """
    (ax, ay), (bx, by) = uno
    (cx, cy), (dx, dy) = otro
    r, sz = (bx - ax, by - ay), (dx - cx, dy - cy)
    den = r[0] * sz[1] - r[1] * sz[0]
    if abs(den) < 1e-9:
        return None
    t = ((cx - ax) * sz[1] - (cy - ay) * sz[0]) / den
    u = ((cx - ax) * r[1] - (cy - ay) * r[0]) / den
    if not (0.0 <= t <= 1.0 and 0.0 <= u <= 1.0):
        return None
    return (ax + r[0] * t, ay + r[1] * t)


def _cruces(propios, ajenos, radio: float = _PUENTE_RADIO):
    """Dónde un cable se cruza de verdad con otro ya dibujado.

    El cruce tiene que caer por dentro de los dos tramos y lejos de sus puntas: dos
    cables que comparten un extremo —los dos que salen del mismo switch— se tocan, no
    se cruzan, y un puente ahí sería un bulto que no dice nada.
    """
    cruces = []
    for (a0, a1) in propios:
        for (b0, b1) in ajenos:
            punto = _cruce_de((a0, a1), (b0, b1))
            if punto is None:
                continue
            if any(math.hypot(punto[0] - p[0], punto[1] - p[1]) <= radio
                   for p in (a0, a1, b0, b1)):
                continue
            cruces.append(punto)
    return cruces


def _con_puentes(puntos: list[tuple[float, float]], ajenos) -> str:
    """El recorrido, con un arco en cada cruce con los cables que ya estaban."""
    if not ajenos:
        return ""
    cruces = _cruces(_tramos_de(puntos), ajenos)
    if not cruces:
        return ""
    r = _PUENTE_RADIO
    partes = [f"M{puntos[0][0]:.1f},{puntos[0][1]:.1f}"]
    for (ini, fin) in _tramos_de(puntos):
        # Euclídea: con la suma de catetos, el radio del arco se medía en una escala
        # que no es la del dibujo y en un tramo diagonal el puente salía descentrado.
        largo = math.hypot(fin[0] - ini[0], fin[1] - ini[1])
        if largo == 0:
            continue
        ux = (fin[0] - ini[0]) / largo
        uy = (fin[1] - ini[1]) / largo
        # Los cruces de este tramo, en el orden en que se recorren.
        en_tramo = []
        for (x, y) in cruces:
            # El cruce tiene que estar EN este tramo, no sólo a la altura de este tramo:
            # en una ruta en U, el cruce de la ida se proyectaba también sobre la vuelta
            # y salía un puente donde no pasa nada. La distancia al eje del tramo —el
            # producto vectorial— lo dice sin cuentas de ángulos.
            d = (x - ini[0]) * ux + (y - ini[1]) * uy
            eje = abs((x - ini[0]) * uy - (y - ini[1]) * ux)
            if 0 < d < largo and eje < 0.5:
                en_tramo.append((d, x, y))
        en_tramo.sort()
        # Los cruces que caen a menos de dos radios se puentean con UN arco que abarca
        # todo el grupo: saltar el segundo lo dejaba dibujado como una cruz normal, y
        # quien sigue el cable lo leía como un empalme. El arco de un grupo nunca
        # vuelve a empezar antes de que acabe el anterior.
        i = 0
        while i < len(en_tramo):
            j = i
            while (j + 1 < len(en_tramo)
                   and en_tramo[j + 1][0] - en_tramo[j][0] < 2 * r):
                j += 1
            d0, d1 = en_tramo[i][0], en_tramo[j][0]
            partes.append(f"L{ini[0] + ux * (d0 - r):.1f},{ini[1] + uy * (d0 - r):.1f}")
            partes.append(f"A{r},{r} 0 0 1 {ini[0] + ux * (d1 + r):.1f},{ini[1] + uy * (d1 + r):.1f}")
            i = j + 1
        partes.append(f"L{fin[0]:.1f},{fin[1]:.1f}")
    return (f'<path d="{" ".join(partes)}" fill="none" stroke="{LINEA}" stroke-width="1.6" '
            'stroke-linejoin="round" stroke-linecap="round"/>')


def _puntos_del_trazo(trazo: re.Match) -> list[tuple[float, float]]:
    """Las puntas de un cable, ya sea `polyline` o `line`."""
    if trazo.group(1) is not None:
        return [(float(par.split(",")[0]), float(par.split(",")[1]))
                for par in trazo.group(1).split()]
    return [(float(trazo.group(2)), float(trazo.group(3))),
            (float(trazo.group(4)), float(trazo.group(5)))]


def _tramos_del_dibujo(dibujo: str):
    """Los tramos rectos que dibuja un cable, sea `line`, `polyline` o `path`.

    La colocación de los rótulos de boca necesita saber por dónde pasan los DEMÁS
    cables: un rótulo que se aparta de los nombres pero se queda sobre otro cable
    sigue sin poder leerse. Se mide lo dibujado —también el `path` de un cable con
    puentes— y no lo que se quiso dibujar, para que ningún trazo quede fuera de la
    cuenta.
    """
    tramos = []
    for recorrido in re.findall(r'points="([^"]*)"', dibujo):
        puntos = [tuple(float(v) for v in par.split(",")) for par in recorrido.split()]
        tramos += list(zip(puntos, puntos[1:]))
    for x1, y1, x2, y2 in re.findall(
            r'<line x1="([\d.eE+-]+)" y1="([\d.eE+-]+)" '
            r'x2="([\d.eE+-]+)" y2="([\d.eE+-]+)"', dibujo):
        tramos.append(((float(x1), float(y1)), (float(x2), float(y2))))
    for trazo in re.findall(r'<path d="([^"]*)"', dibujo):
        puntos = []
        for orden, cuerpo in re.findall(r"([MLA])([^MLA]*)", trazo):
            numeros = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", cuerpo)]
            if orden in ("M", "L"):
                puntos.append((numeros[0], numeros[1]))
            elif len(numeros) >= 2:
                puntos.append((numeros[-2], numeros[-1]))
        tramos += list(zip(puntos, puntos[1:]))
    return tramos


def _puentes_de_cables(piezas: list[str]) -> list[str]:
    """Cambia el trazo de los cables que se cruzan por uno que salta en cada cruce."""
    vistas: list = []
    salida = []
    for pieza in piezas:
        m = _CABLE_RX.search(pieza)
        if m is None:
            salida.append(pieza)
            continue
        cuerpo = m.group(2)
        trazo = _TRAZO_RX.search(cuerpo)
        if trazo is None:
            salida.append(pieza)
            continue
        puntos = _puntos_del_trazo(trazo)
        tramos = _tramos_de(puntos)
        puente = _con_puentes(puntos, vistas)
        if puente:
            # Se sustituye sólo el trazo: los rótulos de boca que viajan dentro del
            # grupo se quedan donde estaban.
            cuerpo = cuerpo[:trazo.start()] + puente + cuerpo[trazo.end():]
        salida.append(m.group(1) + cuerpo + m.group(3))
        # Un cable que no se guarda en `vistas` es un cable que los posteriores no ven:
        # sus cruces quedan sin puente y parecen empalmes.
        vistas.extend(tramos)
    return salida


def _cruza(tramo: tuple[tuple[float, float], tuple[float, float]],
           caja: tuple[float, float, float, float]) -> bool:
    """Si un tramo recto pasa por dentro de una caja, aunque sólo sea por una esquina.

    Se recorta la recta contra el rectángulo en vez de muestrear puntos: un cable que
    roza una esquina también tacha lo que hay en ella, y el muestreo se lo salta
    cuando el cruce es corto.
    """
    (ax, ay), (bx, by) = tramo
    x0, y0, x1, y1 = caja
    t0, t1 = 0.0, 1.0
    for p, q in ((-(bx - ax), ax - x0), (bx - ax, x1 - ax),
                 (-(by - ay), ay - y0), (by - ay, y1 - ay)):
        if p == 0:
            if q < 0:
                return False
            continue
        corte = q / p
        if p < 0:
            t0 = max(t0, corte)
        else:
            t1 = min(t1, corte)
        if t0 > t1:
            return False
    return True


def _libre(puntos: list[tuple[float, float]],
           prohibidas: list[tuple[float, float, float, float]]) -> bool:
    """Si un recorrido en ángulo recto no tacha nada de lo que hay en la lista."""
    return all(not _cruza((puntos[i], puntos[i + 1]), caja)
               for i in range(len(puntos) - 1) for caja in prohibidas)


def _caja_del_nombre(cx: float, cy: float, lineas: list[str], lado: str,
                     tipo: str,
                     desliz: tuple[float, float] = (0.0, 0.0)
                     ) -> tuple[float, float, float, float]:
    """La caja del nombre de un equipo, medida igual que la escribe `_etiqueta`.

    Un cable que pasa por encima de un nombre deja al equipo sin identificar —el
    plano dice que hay una línea donde hay un rótulo—, así que para poder apartarlo
    hay que saber de antemano dónde va a caer ese nombre. Se mide aquí con la misma
    geometría y el mismo ancho aproximado que usa el dibujo.
    """
    cajas = _cajas_de_la_etiqueta(cx, cy, lineas, lado, tipo, desliz)
    return cajas[0]


def _cajas_de_la_etiqueta(cx: float, cy: float, lineas: list[str], lado: str,
                          tipo: str,
                          desliz: tuple[float, float] = (0.0, 0.0)
                          ) -> list[tuple[float, float, float, float]]:
    """La caja de cada renglón de una etiqueta, renglón a renglón.

    El nombre va en cuerpo grande y las direcciones en pequeño, cada una en su línea:
    se miden por separado para poder decir que una etiqueta cabe donde no cabe otra.
    `desliz` aparta la etiqueta de su sitio sin despegarla del símbolo, que es como se
    resuelven los últimos centímetros de un plano.
    """
    ancho, alto = SIMBOLO.get(tipo) or (40, 40)
    corrimiento_x, corrimiento_y = desliz
    salida = []
    for i, texto in enumerate(lineas):
        tam = 12.5 if i == 0 else 10.5
        largo = len(texto) * tam * 0.52
        if lado == "derecha":
            x0, y = cx + ancho / 2 + 9, cy + 4 + (i - (len(lineas) - 1) / 2) * 12
        elif lado == "izquierda":
            x0, y = cx - ancho / 2 - 9 - largo, cy + 4 + (i - (len(lineas) - 1) / 2) * 12
        elif lado == "arriba":
            x0 = cx - largo / 2
            y = cy - alto / 2 - 16 - (len(lineas) - 1 - i) * 12
        else:
            x0 = cx - largo / 2
            y = cy + alto / 2 + 13 + i * 12
        x0, y = x0 + corrimiento_x, y + corrimiento_y
        salida.append((x0, y - tam * 0.8, x0 + largo, y + tam * 0.25))
    return salida


def _caja_de_la_etiqueta(cx: float, cy: float, lineas: list[str], lado: str,
                         tipo: str,
                         desliz: tuple[float, float] = (0.0, 0.0)
                         ) -> tuple[float, float, float, float]:
    """Todo lo que ocupa una etiqueta: de su primer renglón al último.

    Se coloca por bloques y no por líneas: dos etiquetas se estorban si se toca
    cualquiera de sus renglones, aunque los nombres queden lejos.
    """
    cajas = _cajas_de_la_etiqueta(cx, cy, lineas, lado, tipo, desliz)
    return (min(c[0] for c in cajas), min(c[1] for c in cajas),
            max(c[2] for c in cajas), max(c[3] for c in cajas))


def _se_tocan(una: tuple[float, float, float, float],
              otra: tuple[float, float, float, float]) -> bool:
    """Si dos cajas se pisan."""
    return (una[0] < otra[2] and otra[0] < una[2]
            and una[1] < otra[3] and otra[1] < una[3])


def _dentro_de(caja: tuple[float, float, float, float], region: "Region") -> bool:
    """Si una caja cabe entera dentro de un área."""
    return (caja[0] >= region.x and caja[1] >= region.y
            and caja[2] <= region.x + region.ancho
            and caja[3] <= region.y + region.alto)


def plano(lab: dict, modo: str = "topologia") -> str:
    """El SVG del plano. `modo` elige qué une cada línea: la jerarquía o el cable."""
    import identity  # noqa: PLC0415  (el módulo se importa desde tools/)

    # El dibujo se hace sobre el laboratorio ya derivado: un nodo sin `type` escrito a
    # mano lo tiene por su nombre, y el plano no pregunta lo que se puede saber.
    lab = identity.normalizar(lab)
    if modo == "topologia" and (lab.get("networks") or []):
        # La topología enseña la numeración como lo que es: áreas dentro de áreas.
        return _plano_anidado(lab)

    import identity  # noqa: PLC0415  (el módulo se importa desde tools/)

    profundidad = identity._profundidad(lab)
    principal = identity._principal(lab)
    nodos = lab["nodes"]
    por_rol = {n["role"]: n for n in nodos}
    salidas = [n for n in nodos if profundidad[n["role"]] == 0]

    def etiqueta(nodo: dict) -> list[str]:
        """Lo que se lee bajo el símbolo: el nombre y, si cabe, su dirección.

        Un equipo con pata en varias redes no lleva sus direcciones debajo —se
        amontonarían—: cada dirección vive en la cabecera del área que abre. En el
        cableado el nombre va solo: los puertos los dice cada punta de su cable.
        """
        # Lo que no cambia se escribe en los dos planos: un cableado con los equipos
        # mudos obliga a saltar al otro dibujo para saber quién es quién por dentro.
        # Lo que no cambia se escribe: una línea por pata con dirección. Un equipo con
        # varias redes lleva una por red, en el orden en que las declara; el que sale
        # por DHCP lo dice con esa palabra, que también es información.
        direcciones: list[str] = []
        for red in _redes_de(nodo):
            direccion = _direccion_de(nodo, red if len(_redes_de(nodo)) > 1 else None)
            if direccion and direccion not in direcciones:
                direcciones.append(direccion)
        if not direcciones:
            direccion = _direccion_de(nodo)
            if direccion:
                direcciones.append(direccion)
        return [nodo["role"], *direcciones]

    # --- las redes, como áreas -------------------------------------------------
    cajas: dict[str, Caja] = {}
    for net in lab["networks"]:
        cajas[net["name"]] = Caja(net["name"], net.get("title") or net["name"],
                                  _bloque(net["address"]))
    dentro = [n for n in nodos if profundidad[n["role"]] > 0 and principal.get(n["role"]) in cajas]
    for net in lab["networks"]:
        suyos = [n for n in dentro if principal[n["role"]] == net["name"]]
        eje = "v" if len(lab["networks"]) == 1 else "h"
        if suyos:
            _colocar_dentro(cajas[net["name"]], suyos, profundidad, eje, etiqueta)
        else:
            caja = cajas[net["name"]]
            caja.ancho = CELDA_ANCHO + 2 * CELDA_MARGEN
            caja.alto = CELDA_HUECO + CABECERA_AREA + 2 * CELDA_MARGEN

    # --- el eje: internet, las puertas y las áreas alrededor del router --------
    # El router no cuelga de las redes: se sienta donde se tocan. Con dos redes, una
    # a cada lado; con una, la red debajo y la salida arriba; con más, en abanico.
    cadena = _cadena(salidas)
    separacion = 104
    posiciones: dict[str, tuple[float, float]] = {}
    y = 0.0
    for nodo in cadena:
        posiciones[nodo["role"]] = (0.0, y)
        y += separacion
    router = cadena[-1]["role"] if cadena else None
    origen = posiciones[router] if router else (0.0, 0.0)

    y_internet = (posiciones[cadena[0]["role"]][1] - separacion) if cadena else -separacion
    internet_xy = (0.0, y_internet)

    redes = [cajas[n["name"]] for n in lab["networks"]]
    if len(redes) == 1:
        caja = redes[0]
        caja.asentar(origen[0] - caja.ancho / 2, origen[1] + HUECO_PATAS)
    elif len(redes) == 2:
        izquierda, derecha = redes
        izquierda.asentar(origen[0] - HUECO_PATAS - izquierda.ancho,
                          origen[1] - izquierda.alto / 2)
        derecha.asentar(origen[0] + HUECO_PATAS, origen[1] - derecha.alto / 2)
    else:
        # Con tres o más redes, el equipo de varias patas se rodea: una a cada lado y
        # el resto debajo, de modo que su símbolo quede en el cruce de las tres áreas
        # y no colgado encima de una fila de cajas.
        izquierda, derecha, resto = redes[0], redes[1], redes[2:]
        izquierda.asentar(origen[0] - HUECO_PATAS - izquierda.ancho,
                          origen[1] - izquierda.alto / 2)
        derecha.asentar(origen[0] + HUECO_PATAS, origen[1] - derecha.alto / 2)
        total = sum(c.ancho for c in resto) + 40 * (len(resto) - 1)
        x = origen[0] - total / 2
        # La fila de abajo arranca por debajo de las áreas de los lados: dos redes no
        # pueden solaparse en el dibujo, que se leerían como una sola.
        techo = max((origen[1] + c.alto / 2 for c in (izquierda, derecha)),
                    default=origen[1])
        for caja in resto:
            caja.asentar(x, max(origen[1] + HUECO_PATAS, techo + 26))
            x += caja.ancho + 40

    def punto_de(rol: str) -> tuple[float, float]:
        if rol == "internet":
            return internet_xy
        if rol in posiciones:
            return posiciones[rol]
        for caja in cajas.values():
            if rol in caja.dentro:
                return caja.dentro[rol]
        raise KeyError(rol)

    # --- las líneas -----------------------------------------------------------
    # Cada arista es (a, z). Sin flechas: un plano dice quién toca a quién, no por
    # dónde va el tráfico, y lo que hay que leer de una conexión ya vive en su equipo
    # o en la cabecera de su red.
    aristas: list[tuple[str, str]] = []
    cables: list[tuple[str, int, str, int]] = []
    if modo == "cableado":
        cables = [(link["a"]["node"], link["a"]["port"], link["z"]["node"], link["z"]["port"])
                  for link in lab.get("cables") or []]
    else:
        if cadena:
            aristas.append(("internet", cadena[0]["role"]))
        # Las conexiones son los cables DECLARADOS (`links`). `after` dice el orden de
        # arranque, no quién está cableado con quién: dibujar por `after` inventaba
        # líneas entre equipos que no comparten ningún cable. `after` se sigue usando
        # para colocar —la cadena de salidas y las áreas—, pero no para conectar.
        for link in lab.get("cables") or []:
            aristas.append((link["a"]["node"], link["z"]["node"]))
        # Una red cuyos equipos no cuelgan de la puerta declarada sigue tocando el
        # router: la pata se dibuja hasta el borde del área, que es lo que hay.
        for red in lab["networks"]:
            caja = cajas[red["name"]]
            tocada = any(a in caja.dentro or z in caja.dentro
                         for a, z in aristas
                         if not (a.startswith("red:") or z.startswith("red:")))
            if not tocada and router and red["name"] in _redes_de(por_rol[router]):
                aristas.append((router, f"red:{red['name']}"))

    # --- geometría a SVG ------------------------------------------------------
    pasarelas: dict[str, list[str]] = {}
    for rol, (cx, cy) in posiciones.items():
        for red in _redes_de(por_rol[rol]):
            direccion = _direccion_de(por_rol[rol], red)
            # Sólo una dirección de verdad es una puerta; «dhcp» es cómo la consigue
            # el equipo, no una dirección que se pueda escribir en un plano.
            if re.fullmatch(r"[0-9.]+/[0-9]+", direccion or ""):
                if direccion not in pasarelas.setdefault(red, []):
                    pasarelas[red].append(direccion)

    # Servicios fijos que cada red tiene declarados: el rango que sirve su DHCP.
    servicios: dict[str, list[str]] = {}
    for nodo in nodos:
        for srv in (nodo.get("configure") or {}).get("dhcp_server") or []:
            red = srv.get("network")
            if not red or red not in cajas:
                continue
            cidr = next((n["address"] for n in (lab.get("networks") or [])
                         if n.get("name") == red), "")
            rango = rango_corto(srv.get("pool") or "", cidr)
            if rango:
                servicios.setdefault(red, []).append(f"dhcp {rango}")

    def lado(rol: str) -> str:
        """De qué lado cabe el nombre: el que más lejos queda de sus conexiones.

        Un nombre pegado a un cable se lee como si el cable lo atravesara, así que se
        elige el costado con más aire. Empate: abajo primero, que es donde se busca el
        nombre de un equipo.
        """
        if rol == "internet":
            return "arriba"
        cx, cy = punto_de(rol)
        vecinos = [z for a, _, z, _ in cables if a == rol]
        vecinos += [a for a, _, z, _ in cables if z == rol]
        for a, z in aristas:
            if a == rol:
                vecinos.append(z[4:] if z.startswith("red:") else z)
            elif z == rol:
                vecinos.append(a[4:] if a.startswith("red:") else a)
        rumbos = []
        for otro in vecinos:
            if otro not in por_rol and otro != "internet":
                continue  # una red sin equipos: el rumbo lo da su área, no un equipo
            ox, oy = punto_de(otro)
            dx, dy = ox - cx, oy - cy
            largo = math.hypot(dx, dy)
            if largo > 1:
                rumbos.append((dx / largo, dy / largo))
        if not rumbos:
            return "abajo"
        mejor, aire = "abajo", -1.0
        for candidato, (ux, uy) in (("abajo", (0, 1)), ("derecha", (1, 0)),
                                    ("izquierda", (-1, 0)), ("arriba", (0, -1))):
            hueco = min(1 - (ux * ex + uy * ey) for ex, ey in rumbos)
            if hueco > aire + 1e-9:
                mejor, aire = candidato, hueco
        return mejor

    piezas: list[str] = []
    textos: list[str] = []
    puntos: list[tuple[float, float]] = [internet_xy]
    for caja in cajas.values():
        piezas.append(_area(caja, servicios.get(caja.nombre, [])))
        puntos += [(caja.x, caja.y), (caja.x + caja.ancho, caja.y + caja.alto)]

    for caja in cajas.values():
        for rol, (cx, cy) in caja.dentro.items():
            nodo = por_rol[rol]
            piezas.append(_simbolo(nodo["type"], cx, cy, rol=nodo["role"]))
            textos.append(_etiqueta(cx, cy, etiqueta(nodo), clase=nodo["type"],
                                    lado=lado(rol)))
            puntos += [(cx - 70, cy - 30), (cx + 70, cy + 56)]

    for rol, (cx, cy) in posiciones.items():
        piezas.append(_simbolo(por_rol[rol]["type"], cx, cy, rol=rol))
        textos.append(_etiqueta(cx, cy, etiqueta(por_rol[rol]),
                                clase=por_rol[rol]["type"], lado=lado(rol)))
        puntos += [(cx - 70, cy - 30), (cx + 70, cy + 56)]
    if modo == "topologia":
        # El cableado no dibuja la salida a Internet: no hay cable declarado que la
        # una, y una nube sin línea no es un plano de cableado, es un adorno.
        piezas.append(_simbolo("internet", *internet_xy))
        textos.append(_etiqueta(*internet_xy, ["Internet"], clase="internet", lado="arriba"))
        puntos += [(internet_xy[0] - 44, internet_xy[1] - 26),
                   (internet_xy[0] + 44, internet_xy[1] + 60)]

    for a, a_puerto, z, z_puerto in cables:
        tipo_a = por_rol[a]["type"] if a in por_rol else "internet"
        tipo_z = por_rol[z]["type"] if z in por_rol else "internet"
        piezas.append(
            # El grupo `cable` es lo que permite a `_puentes_de_cables` leer el trazo:
            # sin él, un cableado en recta se cruzaba con otro y el plano lo dejaba
            # como una cruz normal, que se lee como un empalme.
            f'<g class="cable" data-a="{_esc(a)}" data-pa="{a_puerto}" '
            f'data-z="{_esc(z)}" data-pz="{z_puerto}">'
            f"{_cable(punto_de(a), punto_de(z), SIMBOLO[tipo_a], SIMBOLO[tipo_z], a_puerto, z_puerto)}"
            "</g>")

    for a, z in aristas:
        if a.startswith("red:") or z.startswith("red:"):
            # La pata llega hasta el borde del área, que es todo lo que se puede
            # dibujar: dentro de ella no hay ningún equipo declarado al que atar.
            caja = cajas[(a if a.startswith("red:") else z)[4:]]
            inicio = posiciones[router]
            # Qué borde del área mira al equipo: el lado o el techo/suelo, según por
            # dónde caiga. Una red a la izquierda se toca por su borde derecho.
            dx = abs(caja.centro[0] - inicio[0]) / max(caja.ancho, 1)
            dy = abs(caja.centro[1] - inicio[1]) / max(caja.alto, 1)
            if dx > dy:
                x = caja.x + caja.ancho if caja.centro[0] > inicio[0] else caja.x
                fin = (x, min(max(inicio[1], caja.y + 24), caja.y + caja.alto - 24))
            else:
                y = caja.y if caja.centro[1] > inicio[1] else caja.y + caja.alto
                fin = (min(max(inicio[0], caja.x + 24), caja.x + caja.ancho - 24), y)
            if math.hypot(fin[0] - inicio[0], fin[1] - inicio[1]) > \
                    max(SIMBOLO[por_rol[router]["type"]]) / 2 + 2:
                # Si el borde del área ya pasa por debajo del símbolo, el equipo está
                # tocándola: una pata de dos píxeles sólo añadiría tinta.
                piezas.append(_linea(inicio, fin, SIMBOLO[por_rol[router]["type"]]))
            continue
        pa, pz = punto_de(a), punto_de(z)
        tipo_a = "internet" if a == "internet" else por_rol[a]["type"]
        tipo_z = "internet" if z == "internet" else por_rol[z]["type"]
        piezas.append(_linea(pa, pz, SIMBOLO[tipo_a], SIMBOLO[tipo_z],
                             discontinua="internet" in (a, z)))

    # --- normalizar y componer ------------------------------------------------
    xs = [p[0] for p in puntos]
    ys = [p[1] for p in puntos]
    minx, miny = min(xs), min(ys)
    ancho = max(xs) - minx + 2 * MARGEN
    alto = max(ys) - miny + 2 * MARGEN + CABECERA
    dx, dy = MARGEN - minx, MARGEN + CABECERA - miny

    espacios = ", ".join(_bloque(s) for s in lab["address_spaces"])
    # El pie de figura dice lo que un plano no debe dejar adivinar: qué es cada área.
    return "\n".join([
        # Cada cadena va entre paréntesis: dentro de una lista, dos literales pegados
        # en líneas distintas se leen como una coma que falta, no como una frase
        # partida (ISC004 en ruff). El SVG del plano no cambia.
        (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho:.0f}" height="{alto:.0f}" '
         f'viewBox="0 0 {ancho:.0f} {alto:.0f}" role="img" '
         f'aria-label="Plano de {_esc(lab["lab"])}">'),
        f'<rect width="{ancho:.0f}" height="{alto:.0f}" fill="#ffffff"/>',
        (f'<text x="{ancho / 2:.1f}" y="28" text-anchor="middle" font-family="{FUENTE}" '
         f'font-size="15" font-weight="650" fill="{TINTA}">{_esc(lab["lab"])}</text>'),
        (f'<text x="{ancho / 2:.1f}" y="45" text-anchor="middle" font-family="{FUENTE}" '
         f'font-size="11.5" fill="{TENUE}">{_esc(espacios)}</text>'),
        f'<g transform="translate({dx:.1f},{dy:.1f})">',
        *_puentes_de_cables(piezas),
        *textos,
        "</g>",
        "</svg>",
        "",
    ])


def _etiqueta(cx: float, cy: float, lineas: list[str], clase: str = "equipo",
              lado: str = "abajo", desliz: tuple[float, float] = (0.0, 0.0)) -> str:
    """El nombre del equipo junto a su símbolo, y sus direcciones si las tiene.

    `lado` no es capricho: un nombre centrado bajo el símbolo queda tachado por el
    cable que sale de él hacia abajo, así que ahí el nombre se pone al costado. El
    halo blanco remata el trabajo cuando una línea roza una letra. `desliz` es el
    último centímetro: aparta la etiqueta de su sitio —sin despegarla del símbolo—
    cuando el sitio justo lo ocupa el nombre del vecino.
    """
    ancho, alto = SIMBOLO.get(clase) or (40, 40)
    corrimiento_x, corrimiento_y = desliz
    partes = []
    for i, texto in enumerate(lineas):
        tam = 12.5 if i == 0 else 10.5
        peso = 600 if i == 0 else 400
        color = TINTA if i == 0 else TENUE
        if lado == "derecha":
            x, ancla = cx + ancho / 2 + 9, "start"
            y = cy + 4 + (i - (len(lineas) - 1) / 2) * 12
        elif lado == "izquierda":
            x, ancla = cx - ancho / 2 - 9, "end"
            y = cy + 4 + (i - (len(lineas) - 1) / 2) * 12
        elif lado == "arriba":
            x, ancla = cx, "middle"
            # Con 10 px de aire, el último renglón quedaba a la altura del puerto del
            # cable que sale hacia arriba y se escribían uno sobre otro.
            y = cy - alto / 2 - 16 - (len(lineas) - 1 - i) * 12
        else:
            x, ancla = cx, "middle"
            y = cy + alto / 2 + 13 + i * 12
        x, y = x + corrimiento_x, y + corrimiento_y
        partes.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{ancla}" '
                      f'font-family="{FUENTE}" font-size="{tam}" font-weight="{peso}" '
                      f'fill="{color}" stroke="#ffffff" stroke-width="3.5" '
                      f'paint-order="stroke">{_esc(texto)}</text>')
    return "".join(partes)


def rango_corto(rango: str, cidr: str) -> str:
    """El rango DHCP sin repetir lo que ya dice la subred: `10.44.1.100-199`."""
    desde, _, hasta = str(rango).partition("-")
    prefijo = str(ipaddress.ip_network(cidr, strict=False).network_address).rsplit(".", 1)[0] + "."
    if hasta.startswith(prefijo) and desde.startswith(prefijo):
        return f"{desde}-{hasta[len(prefijo):]}"
    return str(rango)


def _es_pasillo_de_dos(caja: "Caja") -> bool:
    """¿El área se dibuja como el cable de un /30, en vez de como una red?

    Un área sin equipos y de dos direcciones no es un sitio: es el cable que las une. Una
    red vacía de otro tamaño sigue siendo un sitio sin nadie todavía, y ésa se dibuja como
    área: quitarle la caja diría que es un enlace.
    """
    cidr = getattr(caja, "cidr", None)
    return bool(getattr(caja, "pasillo", False)) and cidr is not None and cidr.prefixlen >= 30


def _rotulos_del_pasillo(caja: "Caja",
                         servicios: list[str] | None = None) -> list[tuple[str, float, float]]:
    """Las direcciones que un pasillo escribe junto a su cable, con su sitio exacto.

    Se devuelven en vez de dibujarse aquí porque las lee también el registro de
    obstáculos del trazado: un rótulo que el trazado no conoce es un cable que lo tacha.
    Y van pegadas a la cabecera y apartadas de la línea —arriba la subred, abajo lo que
    la red reparte—: un texto centrado sobre el cable se lee mal, y en un pasillo el
    cable es justo lo que hay que ver.
    """
    centro = caja.y + caja.alto / 2
    x = caja.x + 16
    salida = [(caja.subred, x, centro - 7)] if caja.subred else []
    salida += [(linea, x, centro + 16 + i * 14) for i, linea in enumerate(servicios or [])]
    return salida


def _area(caja: Caja, servicios: list[str] | None = None, suave: bool = False) -> str:
    """Una red: área translúcida con su nombre, su subred y quién le da puerta.

    La dirección con la que el router se asoma a la red se escribe aquí, en la
    cabecera del área, y no encima del cable: sobre la línea quedaba tapando el
    borde del área, que es justo lo que hay que ver.

    `suave` distingue un área que CONTIENE otras —un espacio de direcciones— de una
    red con equipos dentro: trazo discontinuo para la caja de fuera, para que se lea
    de un vistazo qué es un sitio y qué es una red.
    """
    textos = [
        f'<g data-area="{_esc(caja.titulo)}" data-x="{caja.x:.1f}" data-y="{caja.y:.1f}" '
        f'data-ancho="{caja.ancho:.1f}" data-alto="{caja.alto:.1f}" data-subred="{_esc(caja.subred)}" '
        f'data-lema="{_esc(getattr(caja, "lema", ""))}" '
        f'data-nube="{int(getattr(caja, "nube", False))}" '
        f'data-pasillo="{int(getattr(caja, "pasillo", False))}" '
        f'data-hijas="{len(getattr(caja, "hijas", []))}"/>',
        f'<text x="{caja.x + 16:.1f}" y="{caja.y + 21:.1f}" font-family="{FUENTE}" '
        f'font-size="12.5" font-weight="650" fill="{EQUIPO_TRAZO}" '
        f'paint-order="stroke" stroke="#ffffff" stroke-width="3.2">{_esc(caja.titulo)}</text>',
    ]
    # El segundo renglón de la cabecera es el bloque de direcciones de la red o, si la
    # caja no es una red del cliente —la nube de Internet—, la leyenda que dice qué es.
    segundo = caja.subred or getattr(caja, "lema", "")
    if segundo:
        textos.append(
            f'<text x="{caja.x + 16:.1f}" y="{caja.y + 36:.1f}" font-family="{FUENTE}" '
            f'font-size="10.5" fill="{TENUE}" paint-order="stroke" stroke="#ffffff" '
            f'stroke-width="3">{_esc(segundo)}</text>')
    # Lo que la red tiene montado de forma permanente —el rango que reparte— se escribe
    # en su cabecera. La puerta no: esa es la dirección del equipo que la toca, y va
    # escrita en el equipo, que es su dueño; repetirla aquí sólo añadiría ruido.
    fijos = list(servicios or [])
    for i, linea in enumerate(fijos):
        textos.append(f'<text x="{caja.x + 16:.1f}" y="{caja.y + 51 + i * 14:.1f}" '
                      f'font-family="{FUENTE}" font-size="10.5" fill="{EQUIPO_TRAZO}" '
                      f'paint-order="stroke" stroke="#ffffff" stroke-width="3">'
                      f'{_esc(linea)}</text>')
    if getattr(caja, "sintetica", False):
        return ""
    if _es_pasillo_de_dos(caja):
        # Se dibuja el cable, con sus direcciones escritas al lado; la marca del área se
        # queda —el plano y la vista la leen—, pero sin rectángulo. Y lo que la red
        # reparte se escribe aquí también: un pasillo sin caja no es un pasillo sin
        # datos, y dejarlos fuera dibujaba un cable que no decía qué repartía.
        centro = caja.y + caja.alto / 2
        trazos = [
            textos[0],
            f'<line x1="{caja.x + 6:.1f}" y1="{centro:.1f}" '
            f'x2="{caja.x + caja.ancho - 6:.1f}" y2="{centro:.1f}" '
            f'stroke="{RED_TRAZO}" stroke-width="1.5" stroke-dasharray="7 5"/>',
        ]
        for texto, x, y in _rotulos_del_pasillo(caja, servicios):
            trazos.append(
                f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FUENTE}" font-size="10.5" '
                f'fill="{TENUE}" paint-order="stroke" stroke="#ffffff" stroke-width="3">'
                f'{_esc(texto)}</text>')
        return "".join(trazos)
    if getattr(caja, "nube", False):
        return _silueta_nube(caja) + "".join(textos)
    trazo = ' stroke-dasharray="7 5"' if suave else ''
    return "".join([
        (f'<rect x="{caja.x:.1f}" y="{caja.y:.1f}" width="{caja.ancho:.1f}" '
         f'height="{caja.alto:.1f}" rx="14" fill="{RED_RELLENO}" '
         f'fill-opacity="{0.03 if suave else 0.06}" '
         f'stroke="{RED_TRAZO}" stroke-width="1.4"{trazo}/>'),
        *textos,
    ])


# La nube se dibuja con la silueta de siempre —bultos redondos—, escalada al área que
# le toca: una caja redondeada diría «segmento del cliente», y la red del proveedor no
# lo es. El camino está normalizado a `_NUBE_ANCHO` x `_NUBE_ALTO` y se estira con una
# transformación; su base visible la mide `_base_de_la_nube`, con las mismas cifras.
def _silueta_nube(caja: Caja) -> str:
    """La caja del área, dibujada como una nube.

    Se escala lo mismo en los dos ejes y se centra: estirar sólo un eje convierte la
    nube en una mancha alargada, y el dibujo deja de decir «esto es Internet».
    """
    factor = min(caja.ancho / _NUBE_ANCHO, caja.alto / _NUBE_ALTO)
    dx = caja.x + (caja.ancho - _NUBE_ANCHO * factor) / 2
    dy = caja.y + (caja.alto - _NUBE_ALTO * factor) / 2
    escala = f"translate({dx:.1f},{dy:.1f}) scale({factor:.4f})"
    return (f'<path d="{_NUBE}" transform="{escala}" fill="{RED_RELLENO}" '
            f'fill-opacity="0.07" stroke="{RED_TRAZO}" stroke-width="{1.2 / factor:.2f}"/>')


def _cable(a: tuple[float, float], z: tuple[float, float],
           tam_a: tuple[float, float], tam_z: tuple[float, float],
           puerto_a: int, puerto_z: int) -> str:
    """Un cable: la línea y, en cada punta, el puerto que ocupa.

    El puerto se escribe pegado al equipo del que sale —una regleta se lee en su
    aparato, no en mitad del cable—, así que un switch con tres cables enseña tres
    etiquetas cortas en vez de tres frases largas que se pisan entre sí.
    """
    inicio = _borde(a, z, tam_a)
    fin = _borde(z, a, tam_z)
    largo = math.hypot(fin[0] - inicio[0], fin[1] - inicio[1]) or 1
    ux, uy = (fin[0] - inicio[0]) / largo, (fin[1] - inicio[1]) / largo
    piezas = [(f'<line x1="{inicio[0]:.1f}" y1="{inicio[1]:.1f}" x2="{fin[0]:.1f}" '
               f'y2="{fin[1]:.1f}" stroke="{LINEA}" stroke-width="1.6" '
               f'stroke-linecap="round"/>')]
    # El paso con el que la etiqueta se separa del símbolo se acorta en cables cortos:
    # con 18 fijos, un cable de 46 px dejaba las dos etiquetas a 10 px del centro cada
    # una —20 de ancho— y se solapaban justo donde hay que leerlas. Se pide que los dos
    # centros queden a más de lo que mide una etiqueta (22 px, con holgura), y un mínimo
    # para que no se metan dentro del símbolo.
    paso = min(18.0, max(6.0, (largo - 22) / 2))
    for (px, py), (dx, dy), puerto in ((inicio, (ux, uy), puerto_a),
                                       (fin, (-ux, -uy), puerto_z)):
        # El puerto va SOBRE el cable, a un paso del símbolo: ahí no lo tapa el nombre
        # del equipo (que el plano aparta del rumbo de sus cables) ni la cabecera del
        # área, y se ve de qué punta del cable es sin leer nada más.
        tx, ty = px + dx * paso, py + dy * paso
        piezas += [
            (f'<rect x="{tx - 10:.1f}" y="{ty - 8:.1f}" width="20" height="16" rx="5" '
             f'fill="#ffffff" stroke="{EQUIPO_TRAZO}" stroke-width="1.1"/>'),
            (f'<text x="{tx:.1f}" y="{ty + 3.5:.1f}" text-anchor="middle" '
             f'font-family="{FUENTE}" font-size="10" font-weight="600" '
             f'fill="{EQUIPO_TRAZO}">p{puerto}</text>'),
        ]
    return "".join(piezas)


def _linea(a: tuple[float, float], z: tuple[float, float],
           tam_a: tuple[float, float] = (20, 20),
           tam_z: tuple[float, float] = (20, 20),
           puerto_a: int | str | None = None, puerto_z: int | str | None = None,
           discontinua: bool = False,
           rotulos: list | None = None) -> str:
    """Una conexión entre dos símbolos, sin flecha y sin etiqueta en el cable.

    `discontinua` marca la salida a Internet, que no es un cable del laboratorio. Nada
    más se escribe encima: cada dato vive en su equipo o en la cabecera de su red.

    Con `rotulos` no se escriben aquí los rótulos de boca: se aparcan en esa lista, con la
    pata que le toca a cada uno, para que el plano los coloque todos de una vez contra lo
    que ya hay escrito. Sin la lista se escriben aquí mismo, como siempre.
    """
    inicio = _borde(a, z, tam_a)
    fin = _borde(z, a, tam_z)
    largo_cable = math.hypot(fin[0] - inicio[0], fin[1] - inicio[1]) or 1
    guion = ' stroke-dasharray="5 4"' if discontinua else ''
    linea = (f'<line x1="{inicio[0]:.1f}" y1="{inicio[1]:.1f}" x2="{fin[0]:.1f}" '
             f'y2="{fin[1]:.1f}" stroke="{LINEA}" stroke-width="1.6" '
             f'stroke-linecap="round"{guion}/>')
    etiquetas = ""
    # El paso se acorta en cables cortos y se alarga en los largos: a 16 px fijos, dos
    # equipos separados por un palmo veían sus dos puertos escritos uno sobre otro, y a
    # 26 px el rótulo se metía debajo del nombre del equipo.
    paso = min(26.0, max(7.0, (largo_cable - 26) / 2))
    for punto, numero, hacia in ((inicio, puerto_a, fin), (fin, puerto_z, inicio)):
        if numero is None:
            continue
        dx, dy = hacia[0] - punto[0], hacia[1] - punto[1]
        largo = math.hypot(dx, dy) or 1
        texto = numero if isinstance(numero, str) else f"p{numero}"
        x, y = _sitio_del_rotulo((punto[0] + dx / largo * paso,
                                  punto[1] + dy / largo * paso),
                                 (inicio, fin), texto)
        if rotulos is not None:
            # Se aparca con la pata hacia la que ya se dibuja: `_puerto` vuelve a aplicar
            # ese ajuste, así que se deshace aquí para no contarlo dos veces.
            rotulos.append([x - 6, y + 3, texto, True])
        else:
            etiquetas += (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FUENTE}" '
                          f'font-size="9" fill="{TENUE}">{texto}</text>')
    return linea + etiquetas


def _sitio_del_rotulo(punto: tuple[float, float],
                      recta: tuple[tuple[float, float], tuple[float, float]],
                      texto: str) -> tuple[float, float]:
    """Dónde escribir el rótulo de una boca sin que su propio cable lo tache.

    El rótulo se prueba arriba, abajo y a los dos lados —desplazado lo que mide el
    texto— y se queda el primer sitio que no pisa el cable entero, no sólo el tramo
    que sale del puerto: la línea sigue por detrás del punto y también parte la
    palabra. Con un desplazamiento fijo, una boca ancha (`ether2`) en un cable
    vertical se partía por la mitad, y en una diagonal la línea entraba por una
    esquina: el plano escribía un nombre que no se podía leer.
    """
    ancho = len(texto) * 9 * 0.52
    for dx, dy in ((0.0, -8.0), (0.0, 10.0), (-ancho - 6.0, -8.0),
                   (-ancho - 6.0, 6.0), (6.0, -8.0), (6.0, 6.0),
                   (-ancho / 2, -13.0), (-ancho / 2, 13.0)):
        x, y = punto[0] + dx, punto[1] + dy
        caja = (x, y - 7.2, x + ancho, y + 2.25)
        if not _cruza(recta, caja):
            return x, y
    return punto[0], punto[1] - 8.0
