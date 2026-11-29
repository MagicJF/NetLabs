# 0036 — El arranque lento no aborta el apply, y el error de un paso con `no_log` se ve

- **Fecha:** 2026-11-29
- **Estado:** aceptada
- **Contexto:** dos defectos del motor medidos en el hipervisor del sitio.

## El arranque lento

Arrancar un invitado con once tarjetas de red tardó **~96 s** y la tarea `qmstart` del
hipervisor devolvió `got timeout`, pero **el invitado acabó arrancando**. El motor leía
esa tarea muerta, la interpretaba como fallo y **abortaba el `apply`**: el laboratorio se
quedaba a medio converger y el motivo no era real. Pasó varias veces en una sola sesión y
fue la causa de casi todas las idas y venidas.

Una tarea del hipervisor es un **informe** de lo que el hipervisor creyó; el estado del
invitado es el **hecho**. Cuando los dos discrepan, manda el hecho.

**Decisión.** Cuando la tarea al arrancar no dice `OK`, el motor lee el estado real del
invitado (`.../status/current`) con un margen acotado —`pve_arranque_intentos`, 15
sondeos de 2 s por defecto, sin bucle infinito— y decide:

- invitado `running` → **se sigue** con un **aviso visible** que nombra la tarea caducada,
  el invitado y su estado. No es un fallo: el arranque ocurrió.
- invitado no `running` (o estado ilegible) → **se falla** diciendo lo que dijo la tarea
  (`got timeout`, …) y lo que dice el invitado (`stopped`, `desconocido`). Nunca un
  «timeout genérico».
- la tarea dijo `OK` → manda la tarea; no se consulta nada más.

La decisión vive en `deployment_engine/tools/arranque.py` (función pura, probada) y la
usan `tasks/wait_task.yml`, `tasks/start_guest.yml` y `tasks/create_guest.yml`. El sondeo
del invitado atraviesa la misma puerta (`tasks/pve.yml`), que gana `pve_tolera_fallo`
para poder **leer** el resultado aunque el tope se agote: el fallo se decide después, con
el motivo, no con «Retries exceeded». Esa tolerancia es explícita y por llamada; por
defecto la puerta sigue fallando igual.

## El `no_log` que esconde el motivo

Un paso del despliegue falló y el informe sólo dijo:

```
the output has been hidden due to the fact that 'no_log: true' was specified for this result
```

`no_log` protege el **valor**, y se estaba llevando también el **motivo**. Un error oculto
tarda el doble en verse; fue parte de por qué el «acceso denegado» de NetXMS tardó tanto
en diagnosticarse.

**Decisión.** No se quita `no_log` de un paso que lleva credenciales. Se aplica un
criterio caso por caso:

1. **El resultado no lleva credenciales** (censos, números de objeto, listas de cambios,
   banderas, topología): se **quita** `no_log`. Si su cálculo falla, el motivo se ve.
2. **El resultado sí lleva credenciales** (fichas con `sshPassword`, cuerpos de alta con
   la clave, testigos de sesión, `ros_current`/`ros_ops`): se **mantiene** `no_log`, y la
   tarea se envuelve en `block`/`rescue`. El `rescue` vuelve a parar con
   `ansible_failed_result.msg` pasado por **`netlabs_saneado(secrets)`**
   (`deployment_engine/tools/fallos.py`): sustituye por `***` todo valor de `secrets.yml`
   cuya **clave** nombre una credencial (`clave`, `secreto`, `token`, `password`,
   `contraseña`, `comunidad`, `autenticación`, `cifrado`). Los nombres de usuario y las
   direcciones **no** se tapan: no son el secreto y el diagnóstico los necesita.

El rescate no imprime el cuerpo de la operación ni la entrada estándar; imprime qué
tarea falló, su mensaje y su `stderr` saneados. En `tasks/interior_ssh.yml` el mismo
rescate cubre todos los pasos que reciben una credencial por la entrada estándar, de modo
que el arreglo no depende de que cada llamante se acuerde de envolver su include.

## Pruebas

`deployment_engine/tests/test_arranque.py`:

- capa pura: tarea caducada + invitado en pie → sigue y avisa; + invitado parado → falla
  con los dos hechos; estado ilegible → falla diciéndolo; `OK` manda; aviso ≠ fallo.
- motor real: se ejecutan `start_guest.yml` y `ros.yml` de verdad contra un hipervisor de
  mentira por HTTPS que caduca la tarea a propósito. (a) invitado en pie → `apply` sigue
  y el aviso se ve; (b) invitado parado → falla con `got timeout` y `stopped`; (c) un
  paso con `no_log` falla → el mensaje saneado se ve y la credencial no aparece en él.

Se comprobó que cada prueba falla al revertir su comprobación (quitando el veredicto, o
el rescate), y pasa con ella.

## Demostración en el hipervisor

En el VPS del sitio, una sola pasada: se creó un invitado de prueba con **11 tarjetas de
red** (VMID 999, 256 MB, sin sistema operativo), se paró y se arrancó con las tareas del
motor. La API devolvió la orden de QEMU entera acabada en `failed: got timeout` a los
**96 s**, y `qm status` decía `running`. El `apply` **siguió**: `AVISO — arranque lento`
en el informe, `failed=0`, invitado en pie. El aviso recorta el informe del hipervisor por
la cola (220 caracteres) porque PVE incluye ahí la orden de QEMU completa y lo útil —el
motivo— está al final. El invitado de prueba se destruyó al terminar.

## Consecuencias

- Un `apply` ya no muere por un arranque lento; el aviso queda en el informe.
- Un invitado que de verdad no arranca sigue parando el `apply`, con el motivo real.
- Los errores de pasos con credenciales son legibles sin volcar la credencial.
- El criterio es explícito: si un resultado nuevo lleva secreto, se envuelve; si no, no se
  calla. La lista de palabras de `fallos.py` es la frontera y está probada.
