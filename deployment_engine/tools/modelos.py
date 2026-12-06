# PROPÓSITO:   el catálogo curado de aparatos reales de MikroTik que un equipo del
#              laboratorio puede declarar con `model`. De él el motor deriva la FORMA
#              del aparato: cuántas bocas tiene, cómo se llama cada una y de qué tipo
#              es, para que la máquina emulada tenga el juego completo de bocas —y no
#              sólo las que llevan cable— con los nombres que RouterOS usa de verdad.
# INVARIANTES: los datos van escritos aquí, fijos; nada de consultar internet en tiempo
#              de ejecución. Es un vocabulario cerrado: un `model` que no esté aquí es
#              un error de la declaración, no un aparato que se inventa.
# LÍMITES:     el catálogo describe la FORMA del aparato —sus bocas, nombres y tipos—,
#              NO su silicio. Los núcleos, la memoria y el disco del invitado NO salen
#              de aquí: se quedan como los declare el equipo en su `resources`, porque
#              así lo decidió el dueño. No se emula conmutación en hardware, ni PoE, ni
#              semántica de fibra, ni caudal: un cable a una boca `sfp+` no es fibra.
# VER:         docs/decisiones/0034-*.md; docs/diseno.md §2; deployment_engine/tools/identity.py
#
# FUENTE: las fichas de producto y los manuales de MikroTik —`mikrotik.com/product/<código>`
# y `help.mikrotik.com/docs/...`—, consultados en noviembre de 2026. Los nombres de
# puerto son los que RouterOS usa de verdad en cada aparato (no los que nos gustaría):
# por eso los SFP+ se llaman `sfp-sfpplus1..`, los SFP28 `sfp28-1..` y las jaulas QSFP+
# se desdoblan en sus canales `qsfpplus1-1..4`. Cada `ficha:` anota los números reales
# del aparato sólo para que quien lea sepa qué aparato es; no se usan para dimensionar.

from __future__ import annotations

import re

# Las clases de puerto que el catálogo admite. Un tipo fuera de aquí es una errata, no
# una boca: se rechaza al validar la declaración.
TIPOS_DE_PUERTO = {"rj45", "sfp", "sfp+", "sfp28", "qsfp+"}
# Clases de aparato admitidas; tienen que casar con el `type` del nodo que lo declara.
TIPOS_DE_APARATO = {"router", "switch"}


def _ethernet(cuantas: int) -> list[dict]:
    """`ether1..etherN`, todas de cobre."""
    return [{"name": f"ether{i}", "type": "rj45"} for i in range(1, cuantas + 1)]


def _serie(prefijo: str, cuantas: int, tipo: str) -> list[dict]:
    """Una serie de bocas de fibra con el nombre real de RouterOS."""
    return [{"name": f"{prefijo}{i}", "type": tipo} for i in range(1, cuantas + 1)]


# Cómo se nombra una boca FUERA de la ficha: en el panel del aparato y en el nombre de
# un puente de Linux. Las dos cosas se derivan del nombre de RouterOS, que es el que el
# aparato usa de verdad, y no de un ordinal nuestro: el cobre va numerado 1..N en el
# plástico —`ether3` es la boca 3 del panel— y las jaulas no llevan número impreso, así
# que se nombran como las nombra RouterOS (`sfp-sfpplus1` es la jaula 1). El ordinal
# entre las bocas cableadas no se usa para nada: decir `p2` de un `sfp-sfpplus1` porque
# es la segunda boca con cable inventaba un puerto 2 que en el aparato es otro. La letra
# es la de la familia en RouterOS (`e` de ether, `s` de sfp, `x` de sfp28), no una
# abreviatura de «puerto»: una jaula también es un puerto y no es una `e`.
_FAMILIAS = (
    (re.compile(r"^sfp-sfpplus(\d+)$"), "sfp+", "s"),
    (re.compile(r"^sfpplus(\d+)$"), "sfp+", "s"),
    (re.compile(r"^sfp28-(\d+)$"), "sfp28", "x"),
    (re.compile(r"^sfp(\d+)$"), "sfp", "s"),
    (re.compile(r"^ether(\d+)$"), "rj45", "e"),
)
_QSFP = re.compile(r"^qsfpplus(\d+)-(\d+)$")


def rotulo_de_boca(nombre: str) -> str:
    """Cómo se lee esa boca en el panel: `3`, `SFP+1`, `SFP28-2`, `QSFP+1-3`.

    Es lo que se dicta por teléfono al que va a cablear y lo que se escribe en la
    documentación del laboratorio. Para el cobre es el número del plástico; para una
    jaula, familia y número, que es como la llama RouterOS y como la rotulan sus fichas.
    """
    for patron, familia, _corta in _FAMILIAS:
        casado = patron.match(nombre)
        if casado:
            numero = casado.group(1)
            if familia == "rj45":
                return numero
            if familia == "sfp28":
                return f"SFP28-{numero}"
            return f"{familia.upper()}{numero}"
    casado = _QSFP.match(nombre)
    if casado:
        return f"QSFP+{casado.group(1)}-{casado.group(2)}"
    raise ValueError(f"la boca {nombre!r} no tiene rótulo conocido: no es de ninguna familia")


def designador_de_boca(nombre: str) -> str:
    """La boca en el nombre de un puente: `e3` (cobre) o `s1` (jaula), nunca el ordinal.

    Dos caracteres como mucho, que es lo que deja el nombre de 15 con dos roles de
    cuatro: `k_rte1s1_swc1s1` se lee como «la jaula 1 del router contra la jaula 1 del
    switch», y `k_swc1e2_wsp2e1` como la boca de cobre 2 contra la 1. La letra es la de
    la familia en RouterOS —`e` de ether, `s` de sfp, `x` de sfp28—, así que la punta se
    lee como el nombre de la interfaz, sólo que corto. Un número de dos cifras pierde la
    letra (`e10` no cabe) y queda el número solo, igual que ya pasaba con el cobre.
    """
    for patron, _familia, corta in _FAMILIAS:
        casado = patron.match(nombre)
        if casado:
            numero = int(casado.group(1))
            return f"{corta}{numero}" if numero <= 9 else str(numero)
    casado = _QSFP.match(nombre)
    if casado:
        # Un canal de una jaula QSFP+ necesita tres caracteres (`q11`) y el puente no
        # los tiene: se dice con el designador largo y `cables()` se para con el aviso.
        return f"q{casado.group(1)}{casado.group(2)}"
    raise ValueError(f"la boca {nombre!r} no tiene designador conocido: no es de ninguna familia")


# El catálogo: identificador -> familia, clase y la lista ORDENADA de sus bocas. El
# orden es el real del aparato y es también el orden en que el motor crea las tarjetas:
# la tarjeta N nace como `ether<N+1>` y el motor la renombra al nombre de su boca.
CATALOGO = {
    "hEX": {
        "family": "hEX",
        "type": "router",
        "ficha": "RB750Gr3 — 5×GbE, CPU dual-core 880 MHz, 256 MB RAM, 16 MB flash",
        "ports": _ethernet(5),
    },
    "hEX S": {
        "family": "hEX",
        "type": "router",
        "ficha": "RB760iGS — 5×GbE + 1×SFP (1.25G), CPU dual-core 880 MHz, 256 MB RAM",
        "ports": _ethernet(5) + [{"name": "sfp1", "type": "sfp"}],
    },
    "RB4011iGS+RM": {
        "family": "RB",
        "type": "router",
        "ficha": "RB4011iGS+RM — 10×GbE + 1×SFP+, CPU quad-core ARM 1.4 GHz, 1 GB RAM",
        "ports": _ethernet(10) + _serie("sfp-sfpplus", 1, "sfp+"),
    },
    "RB5009UG+S+IN": {
        "family": "RB",
        "type": "router",
        # En RouterOS la 2.5G es `ether8` y la jaula de 10G es `sfp-sfpplus1`.
        "ficha": "RB5009UG+S+IN — 7×1G + 1×2.5G + 1×10G SFP+, CPU quad-core ARM 1.4 GHz, 1 GB RAM",
        "ports": _ethernet(8) + _serie("sfp-sfpplus", 1, "sfp+"),
    },
    "CCR2004-1G-12S+2XS": {
        "family": "CCR",
        "type": "router",
        # Los nombres los confirma la tabla de MTU de RouterOS: `ether1`, `sfp-sfpplus1..12`, `sfp28-1..2`.
        "ficha": "CCR2004-1G-12S+2XS — 1×GbE + 12×10G SFP+ + 2×25G SFP28, CPU ARM64",
        "ports": ([{"name": "ether1", "type": "rj45"}]
                  + _serie("sfp-sfpplus", 12, "sfp+")
                  + _serie("sfp28-", 2, "sfp28")),
    },
    "CRS305-1G-4S+IN": {
        "family": "CRS",
        "type": "switch",
        # La puerta de cobre es `ether1` y va delante de las jaulas.
        "ficha": "CRS305-1G-4S+IN — 1×GbE + 4×10G SFP+, chip Marvell 98DX3236, sin ventilador",
        "ports": [{"name": "ether1", "type": "rj45"}] + _serie("sfp-sfpplus", 4, "sfp+"),
    },
    "CRS310-8G+2S+IN": {
        "family": "CRS",
        "type": "switch",
        "ficha": "CRS310-8G+2S+IN — 8×2.5G + 2×10G SFP+, chip Marvell 98DX226S, 256 MB RAM",
        "ports": _ethernet(8) + _serie("sfp-sfpplus", 2, "sfp+"),
    },
    "CRS326-24G-2S+RM": {
        "family": "CRS",
        "type": "switch",
        "ficha": "CRS326-24G-2S+RM — 24×GbE + 2×10G SFP+, chip Marvell 98DX3236, 512 MB RAM",
        "ports": _ethernet(24) + _serie("sfp-sfpplus", 2, "sfp+"),
    },
    "CRS354-48G-4S+2Q+RM": {
        "family": "CRS",
        "type": "switch",
        # En RouterOS cada jaula QSFP+ se desdobla en cuatro canales (`qsfpplus1-1..4`,
        # `qsfpplus2-1..4`) y ésos son los nombres reales de `/interface`. El aparato
        # tiene además un puerto `ether49` de 100M colgado del procesador, fuera del chip
        # de conmutación: no se modela porque no es una boca del conmutador, es su consola.
        "ficha": "CRS354-48G-4S+2Q+RM — 48×GbE + 4×10G SFP+ + 2×40G QSFP+, chip Marvell 98DX3257",
        "ports": (_ethernet(48)
                  + _serie("sfp-sfpplus", 4, "sfp+")
                  + _serie("qsfpplus1-", 4, "qsfp+")
                  + _serie("qsfpplus2-", 4, "qsfp+")),
    },
}

# Cuántas bocas admite un invitado emulado ENTERO antes de que el aparato deje de ser
# razonable para el hipervisor. NO es un límite del hipervisor, y tampoco lo es de la MAC
# derivada (`derive_mac` da un campo de dos dígitos hexadecimales a la tarjeta: 256), sino
# una elección nuestra, y su motivo: cada boca emulada es UNA tarjeta de red y cada cable
# UN puente, así que el coste real lo pone el hipervisor. El tope está en 32 porque cubre
# entero el aparato arquetípico —un switch de 24 bocas de cobre y 2 de fibra (26), con
# holgura— y deja fuera, a propósito, el armario de 48 bocas entero: 48 tarjetas más la de
# gestión ya es un invitado que pesa, y varios de ésos se llevan el hipervisor por delante.
# Un aparato de más bocas no se cuela: se declara `bocas: cableadas` (la válvula), que
# emula sólo las patas cableadas. Medido contra `derive_mac`, no supuesto.
EMULACION_MAX_BOCAS = 32


def ficha(model: str) -> dict | None:
    """La entrada del catálogo para un modelo, o `None` si no existe."""
    return CATALOGO.get(model)


def bocas(model: str) -> list[dict]:
    """Las bocas ordenadas de un modelo, o una lista vacía si no está en el catálogo."""
    entrada = CATALOGO.get(model)
    return entrada["ports"] if entrada else []


def modelos() -> list[str]:
    """Los identificadores del catálogo, ordenados, para un mensaje de error útil."""
    return sorted(CATALOGO)
