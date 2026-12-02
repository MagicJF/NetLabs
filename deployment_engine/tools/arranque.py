# PROPÓSITO:   decidir si una tarea del hipervisor que no dijo «OK» es un fallo real,
#              mirando el estado REAL del invitado en vez de fiarse sólo de la tarea.
#              Medido en el hipervisor del sitio: arrancar un invitado con once tarjetas
#              tarda ~96 s y la tarea `qmstart` contesta `got timeout` aunque el invitado
#              SÍ acaba arrancando. Leer esa tarea muerta como fallo abortaba el `apply`
#              entero sin motivo: el invitado estaba en pie y el laboratorio se quedaba a
#              medio converger. La tarea es un informe del hipervisor; el estado del
#              invitado es el hecho.
# INVARIANTES: la decisión es pura —entra lo que dijo la tarea y lo que dice el
#              invitado, sale un veredicto— y no habla con la red. No hay reintentos ni
#              bucles aquí: quien sondea acota los intentos; esto sólo interpreta la
#              última lectura. Un invitado que de verdad no está en pie sigue siendo un
#              fallo, y el motivo nombra la tarea y el estado real, nunca un timeout
#              genérico.
# LÍMITES:     sólo interpreta las lecturas recibidas; no comprueba que el servicio
#              dentro del invitado funcione ni consulta su estado por su cuenta.
# VER:         deployment_engine/tasks/wait_task.yml, tasks/start_guest.yml;
#              docs/decisiones/0036-el-arranque-lento-no-aborta-el-apply.md

from __future__ import annotations

RUNNING = "running"
# El hipervisor no siempre contesta una frase: cuando el arranque falla, `exitstatus`
# trae la orden entera de QEMU y al final el motivo. Volcarla en el aviso convierte el
# informe en un muro y esconde lo único que importa, que está en la cola. Se recorta por
# el final, que es donde PVE escribe «failed: got timeout».
_LARGO = 220

# Un arranque no cuesta lo mismo con dos tarjetas que con veintisiete. PVE cobra su tarea
# como `30 s + 5 s por tarjeta` y la corta al llegar ahí, pero en este nodo cada tarjeta
# cuesta ~9 s de verdad —medido en `g_bocas_del_aparato`: el `pve-bridge` que cablea cada
# tap tarda eso—, así que el arranque de un aparato grande sigue en marcha cuando la tarea
# ya caducó. Un tope fijo de 120 s se agota antes que cualquiera de los dos y el `apply` se
# corta a medio converger, con el laboratorio a medio configurar. Por eso los topes se
# derivan del aparato; y siguen siendo topes, porque una espera sin número es el `sleep`
# que el repositorio prohíbe (AGENTS.md §3.5).
SEGUNDOS_BASE = 30
SEGUNDOS_POR_TARJETA_DE_PVE = 5
SEGUNDOS_POR_TARJETA_MEDIDOS = 9
# El margen que se le da al invitado para estar en pie una vez cableadas sus tarjetas: el
# hipervisor cierra la tarea al cablear la última, y el sistema de dentro aún arranca.
MARGEN_DE_ARRANQUE = 30
# Los topes que ya había cuando la espera era una constante: un invitado pequeño no puede
# acabar esperando menos que antes por el hecho de que ahora se calcule.
INTENTOS_DE_TAREA_MINIMOS = 60
INTENTOS_DE_INVITADO_MINIMOS = 15


def espera_de_arranque(tarjetas: int, espera: int = 2) -> dict:
    """Los sondeos —de `espera` segundos cada uno— que cubren el arranque de N tarjetas.

    Devuelve dos topes porque un arranque se espera en dos tramos: `tarea` sondea la tarea
    del hipervisor hasta que se cierra, e `invitado` es el margen que queda para verlo en
    pie cuando la tarea caducó antes que el arranque. Entre los dos cubren el coste medido
    —9 s por tarjeta, más que los 5 que cobra PVE— más un margen, y ninguno es infinito.
    Se toma el mayor de los dos costes: el de PVE puede caducar la tarea antes de que el
    invitado esté en pie, y el medido puede quedarse corto en un nodo más rápido.
    """
    tarjetas = max(int(tarjetas or 0), 0)
    tope_de_pve = SEGUNDOS_BASE + SEGUNDOS_POR_TARJETA_DE_PVE * tarjetas
    coste = max(tope_de_pve, SEGUNDOS_POR_TARJETA_MEDIDOS * tarjetas)
    total = coste + MARGEN_DE_ARRANQUE
    de_tarea = max(INTENTOS_DE_TAREA_MINIMOS, -(-total // espera))
    # Lo que el primer sondeo no puede ver: la tarea ya se cerró y el invitado sigue
    # arrancando. Se mide desde el tope de PVE, que es cuando la tarea se cierra.
    restante = max(0, total - tope_de_pve)
    de_invitado = max(INTENTOS_DE_INVITADO_MINIMOS, -(-restante // espera))
    return {"tarea": de_tarea, "invitado": de_invitado}


def _corto(dicho: str) -> str:
    texto = " ".join(str(dicho).split())
    if len(texto) <= _LARGO:
        return texto
    return "…" + texto[-_LARGO:]


def veredicto(exit_tarea: str | None, estado_invitado: str | None,
              nombre: str, vmid, que: str = "arrancar") -> dict:
    """¿Se sigue o se para, y con qué se avisa o se falla?

    `exit_tarea` es el `exitstatus` con el que el hipervisor cerró su tarea —`got timeout`
    cuando el arranque tardó más de lo que la propia tarea espera—. `estado_invitado` es
    `status` de la lectura del invitado (`running`, `stopped`, …), o vacío si no se pudo
    leer. La tarea manda cuando dice `OK`: entonces no hay nada que interpretar. Cuando no
    lo dice, manda el invitado: si está `running`, el arranque ocurrió y sólo se avisa de
    que tardó; si no, se falla con los dos hechos delante para que se pueda diagnosticar.
    """
    dicho = _corto(exit_tarea or "")
    estado = (estado_invitado or "").strip()
    quien = f"{nombre} ({vmid})"

    if dicho == "OK":
        return {"sigue": True, "aviso": "", "fallo": ""}

    if estado == RUNNING:
        return {
            "sigue": True,
            "aviso": (
                f"AVISO — arranque lento: la tarea del hipervisor ({que}) para {quien} "
                f"terminó con «{dicho or 'sin estado'}», pero el invitado está corriendo "
                f"(«{estado}»). Se sigue: el estado real manda sobre la tarea caducada."
            ),
            "fallo": "",
        }

    real = estado or "desconocido (no se pudo leer su estado)"
    return {
        "sigue": False,
        "aviso": "",
        "fallo": (
            f"La tarea del hipervisor ({que}) para {quien} terminó con "
            f"«{dicho or 'sin estado'}» y el invitado NO está en pie: su estado real es "
            f"«{real}». No es un timeout genérico: el hipervisor dijo por qué cerró la "
            "tarea y el invitado dice en qué se quedó."
        ),
    }
