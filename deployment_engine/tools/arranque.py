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
