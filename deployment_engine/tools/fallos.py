# PROPÓSITO:   hacer visible un error de un paso con `no_log` sin dejar salir la
#              credencial que ese paso tocaba. `no_log` protege el valor, pero hoy se
#              lleva por delante también el MOTIVO del fallo: el informe sólo dice «the
#              output has been hidden due to the fact that 'no_log: true' was specified».
#              Un error oculto tarda el doble en verse y fue parte de por qué el «acceso
#              denegado» de NetXMS tardó tanto en diagnosticarse.
# INVARIANTES: no se quita `no_log` de un paso que lleva credenciales. Se captura el
#              fallo y se vuelve a lanzar con el mensaje saneado: se sustituye por `***`
#              todo valor que viva en `secrets.yml` bajo una clave que nombre una
#              credencial (clave, secreto, token, contraseña, comunidad, autenticación,
#              cifrado). Los nombres de usuario y las direcciones NO se tapan: no son el
#              secreto y el diagnóstico los necesita.
# LÍMITES:     no adivina secretos que no estén en `secrets.yml`; su contrato es el
#              fichero de secretos del sitio, que es donde el motor los lee. Tampoco
#              sanea la salida normal de un paso: sólo el mensaje de error que se
#              re-lanza o el resumen de un bucle que falló.
# VER:         deployment_engine/tasks/interior_ssh.yml, tasks/ros.yml;
#              docs/decisiones/0036-el-arranque-lento-no-aborta-el-apply.md

from __future__ import annotations

OCULTO = "***"

# Una clave se considera credencial si su nombre contiene alguna de estas palabras. Se
# mira el NOMBRE y no la forma del valor: `pve_token_id`, `snmp_v3.clave_cifrado` y
# `credenciales.netxms.clave` no se parecen en nada salvo en que su nombre dice qué son.
_PALABRAS = ("clave", "secreto", "token", "password", "contrasena", "contraseña",
             "comunidad", "autenticacion", "autenticación", "cifrado")


def _es_credencial(nombre: str) -> bool:
    minusculas = str(nombre).lower()
    return any(palabra in minusculas for palabra in _PALABRAS)


def valores_sensibles(datos, _nombre: str = "", _corta: bool = False) -> set[str]:
    """Los valores de `secrets.yml` que nombran una credencial, en cualquier profundidad.

    Se recorren mapas y listas porque la identidad SNMP v3 vive en un mapa y la
    credencial del servicio, en otro. Los valores no textuales se convierten a texto
    porque es así como aparecerían dentro de un mensaje de error.

    `_corta` marca que se está justo dentro de `credenciales`, donde el fichero admite la
    forma abreviada `credenciales: {netxms: 'una-clave'}`: ahí el nombre no dice «clave»
    —es el del servicio— y toda hoja escalar es la credencial. La marca no baja al
    siguiente mapa para que `credenciales.netxms.usuario`, en la forma larga, siga sin
    taparse: el usuario no es el secreto.
    """
    valores: set[str] = set()
    if isinstance(datos, dict):
        for nombre, valor in datos.items():
            ruta = f"{_nombre}.{nombre}" if _nombre else str(nombre)
            if (_es_credencial(nombre) or _corta) and not isinstance(valor, (dict, list)):
                texto = "" if valor is None else str(valor)
                if texto:
                    valores.add(texto)
            else:
                valores |= valores_sensibles(valor, ruta, str(nombre).lower() == "credenciales")
    elif isinstance(datos, list):
        for indice, valor in enumerate(datos):
            valores |= valores_sensibles(valor, f"{_nombre}[{indice}]")
    return valores


def saneado(texto, secretos=None) -> str:
    """El mensaje con cada credencial conocida sustituida por `***`.

    Se sustituyen primero los valores más largos: si una clave contiene a otra, tapar la
    corta antes dejaría un trozo de la larga a la vista. Un mensaje sin secretos sale
    intacto; uno que los traiga sigue diciendo qué pasó, pero no con qué se entraba.
    """
    salida = "" if texto is None else str(texto)
    for valor in sorted(valores_sensibles(secretos or {}), key=len, reverse=True):
        if valor and valor in salida:
            salida = salida.replace(valor, OCULTO)
    return salida


def resumen_de_fallos(resultado, secretos=None, por_defecto: str = "escritura") -> str:
    """Qué elementos de un bucle fallaron, con su operación, su estado y su motivo.

    El `ansible_failed_result` de una tarea con `loop` es el resultado del BUCLE, no el
    de una petición: el `status` vive en cada elemento de `results`, y en el nivel de
    arriba sólo hay un «One or more items failed». Leerlo como si fuera una sola
    respuesta convertía un 403 en «sin respuesta» y tapaba el motivo. Aquí se recorren
    los elementos fallidos y se publica cada uno; el motivo pasa por `saneado`, porque
    el resultado crudo puede traer la credencial aunque la tarea lleve `no_log`.

    Cuando el fallo no vino de un elemento —una plantilla rota, por ejemplo— no hay
    `results` y se publica el mensaje de arriba, también saneado.
    """
    if not isinstance(resultado, dict):
        return saneado(resultado, secretos)
    elementos = [elemento for elemento in resultado.get("results") or []
                 if isinstance(elemento, dict) and elemento.get("failed")]
    if not elementos:
        return saneado(resultado.get("msg", "sin detalle"), secretos)
    trozos = []
    for elemento in elementos:
        operacion = elemento.get("ros_op") or elemento.get("item") or {}
        if not isinstance(operacion, dict):
            operacion = {}
        efecto = operacion.get("effect") or operacion.get("path") or por_defecto
        estado = elemento.get("status")
        estado = "sin respuesta" if estado is None else estado
        trozos.append(f"«{efecto}» estado {estado}: "
                      f"{saneado(elemento.get('msg', 'sin detalle'), secretos)}")
    return "; ".join(trozos)
