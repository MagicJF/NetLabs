# 0044 — El laboratorio dice qué quiere; el motor deriva lo que ya sabe

## Qué se decidió

Tres cosas dejan de escribirse en cada nodo, porque se pueden saber sin preguntarlas:

- **El `type`** sale de las dos primeras letras del nombre del equipo —`sw…` es un switch—.
  Ya estaba escrito en el nombre, y `_check_device_name` ya comprobaba que los dos contaran lo
  mismo; ahora lo deriva el motor y, si el nodo lo declara, sigue comprobando que coincidan.
- **Lo que comparten los equipos de una clase** se dice una vez, en un bloque `por_defecto` del
  laboratorio: el aparato (`model`) y su configuración mínima (`users` + `snmp`, o `agente`).
  Lo que declare el nodo manda; los mapas se mezclan, así que un router que ya declara sus
  rutas y su NAT no repite los usuarios.
- **La dirección de un equipo final** es `dhcp` si no dice otra cosa. El que la quiere fija, la
  declara; el equipo de red no la declara nunca, porque su gestión se deriva del vmid.

## Por qué

Porque un laboratorio tenía 26 bloques de `configure` y sólo 9 distintos, 26 `type` que su
nombre ya decía y 14 `model` que sólo tomaban dos valores. Todo eso no es una decisión del
laboratorio: es la misma decisión repetida, que es donde aparecen las contradicciones —un switch
con `type: router` y su nombre diciendo `sw`, o un nodo con un `model` distinto del que su clase
usa en todo el resto del fichero—. El motor ya tiene las dos verdades; el laboratorio sólo
necesita la que no se puede derivar.

Medido sobre los laboratorios del repositorio, con el `plan` calculado antes y después:

| laboratorio | antes | después |
| --- | --- | --- |
| `f_acme_cuatro_departamentos` | 607 | 515 |
| `h_acme_aparatos_de_verdad` | 589 | 491 |
| `d_acme_dos_sedes` | 477 | 396 |
| `e_tres_routers` | 249 | 220 |
| `c_enrutar_y_conmutar` | 95 | 90 |

**Y el `plan` es idéntico**, nodo a nodo y paso a paso, en los cinco: mismo vmid, misma MAC,
misma dirección de gestión, mismas bocas. Lo que cambia es cuántas líneas hay que leer para
saberlo.

## Lo que NO se deriva

`networks` (a qué red va cada boca no sale del cable: dos bocas unidas por un cable pueden estar
en la red del cable o en otra), `reserve`, las direcciones fijas y el orden de arranque
(`stage`/`after`). El orden sí es derivable del cableado —un puesto va después del router que le
da DHCP—, pero cambia cuándo crea y cuándo configura el motor: va en su propia rama y con su
propio ADR, no de polizón en éste. Ya está: **ADR 0047**.

## Alternativa descartada

**Un fichero de valores por defecto del motor, fuera del laboratorio.** Rechazada: qué aparato
es cada clase de equipo es una decisión del laboratorio, no del motor —el motor no sabe de
ningún laboratorio concreto—, y ponerla en el código la haría invisible para quien lee el
laboratorio.
