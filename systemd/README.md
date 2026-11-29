# systemd/ — el aseo del repositorio

Unidades de **usuario** (no de sistema) para asear este repositorio: retirar los worktrees que
dejan los agentes al terminar y borrar las ramas que ya están dentro de `main`. El criterio de
qué se toca y qué se conserva vive en `deployment_engine/tools/aseo.py` (`./netlabs limpia`), no
aquí: estas unidades sólo deciden **cuándo**.

| Unidad | Qué hace |
| --- | --- |
| `netlabs-limpia.service` | `./netlabs limpia` en el checkout principal. Tarea que termina; no vigila nada. |
| `netlabs-limpia.timer` | Lo lanza **a diario** a las 04:00 con `Persistent=true`. Red de seguridad. |

## Cuándo corre el aseo, y por qué así

El desorden de este repositorio no lo crea el paso del tiempo: lo crean **las mezclas y los
agentes que trabajan**. En una semana hay decenas de cambios, así que un aseo semanal llegaba
tarde y, peor, llegaba en el momento equivocado. Por eso el aseo corre en dos sitios:

1. **Después de cada mezcla con éxito, dentro del vigilante de PRs.** `puerta.py`
   (unidad `puerta-netlabs.service`) es el bucle que revisa y mezcla los PRs; tras cada `gh pr
   merge` correcto lanza `./netlabs limpia` sobre el checkout principal. Es el momento exacto en
   que una rama acaba de caer en `main` y su worktree pasa a ser basura. El enganche está
   envuelto en `try/except` con tiempo máximo: si el aseo falla, tarda o no está, la mezcla y el
   bucle siguen; el resultado se apunta en `cache/puerta-netlabs/aseo.log` y en el log del
   vigilante. **El aseo nunca puede romper ni bloquear la puerta.**
2. **A diario, como red de seguridad.** Cubre lo que la mezcla no ve: un agente que murió sin
   recoger su worktree, una mezcla hecha a mano desde GitHub, un cambio de rama. A las 04:00 con
   retardo de hasta 15 minutos y `Persistent=true` por si la máquina estaba apagada.

Las dos vías pueden solaparse sin daño: `limpia` es idempotente y no toca un worktree **sucio**,
con su `secrets.yml`, con commits fuera de `main`/`origin`, o **creado hace menos de 60 minutos**
(`GRACIA_MINUTOS`). Esa gracia es justo lo que permite asear tras cada mezcla sin quitarle el
worktree al agente que está corrigiendo el PR siguiente.

## Instalación

Se versionan aquí y no se instalan solas. En la máquina, una vez:

```sh
systemctl --user link ~/repos/netlabs/systemd/netlabs-limpia.service \
                       ~/repos/netlabs/systemd/netlabs-limpia.timer
systemctl --user daemon-reload
systemctl --user enable --now netlabs-limpia.timer
systemd-analyze --user verify ~/repos/netlabs/systemd/netlabs-limpia.service \
                                ~/repos/netlabs/systemd/netlabs-limpia.timer  # sin quejas
systemctl --user list-timers netlabs-limpia.timer --no-pager     # NEXT = mañana 04:0x
```

Al estar enlazadas (no copiadas), un cambio en este directorio se recoge con `daemon-reload`:
no hay dos versiones del `.timer` que se puedan desincronizar.

### El enganche tras cada mezcla se instala aparte

Estos pasos instalan **sólo el aseo diario**. El que corre tras cada mezcla no está en este
directorio y no se puede enlazar desde aquí: `puerta.py` y su unidad `puerta-netlabs.service` son
del vigilante de PRs, no del repositorio —el motor despliega laboratorios, no vigila PRs—, y su
unidad se instala **copiada** en `~/.config/systemd/user/` porque se actualiza a su ritmo y no al
del repositorio. En una máquina sin ese vigilante, esta instalación deja el temporizador
funcionando y el aseo tras la mezcla simplemente no ocurre: no se rompe nada, hay una pasada de
menos.

Dónde vive el script no lo dice esta guía —lo dice la unidad, que es la que lo arranca—, así que
se comprueba en ella:

```sh
systemctl --user cat puerta-netlabs.service        # ExecStart = el puerta.py que corre
systemctl --user is-active puerta-netlabs.service  # active = el enganche está vivo
```

El enganche, en el script que nombre ese `ExecStart`, es una llamada a `./netlabs limpia` envuelta
en `try/except` con tiempo máximo, y deja una línea por mezcla con el resultado en
`cache/puerta-netlabs/aseo.log` del perfil del agente.

## Comprobarlo a mano

```sh
systemctl --user start netlabs-limpia.service      # una pasada ya
journalctl --user -u netlabs-limpia.service -n 40  # lo que hizo
./netlabs limpia --simular                         # qué haría, sin tocar nada
```
