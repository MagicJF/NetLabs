# 0051 — Lo que se publica tiene su regla, y se reconoce por lo que hace

## Qué se decidió

El área `nat` deja de ser sólo «lo que sale»: un laboratorio puede **publicar** un servicio de
dentro hacia fuera declarando la otra mitad, la que llega.

```yaml
configure:
  nat:
    - {out: salida}                                  # lo que sale, traducido (ya existía)
    - {in: wan, protocol: tcp, dst_port: 443,        # lo que entra, entregado
       to: 10.82.10.10, to_port: 443}
```

La primera forma se escribe en `srcnat` (`masquerade`); la segunda, en `dstnat` (`dst-nat`), con la
pata de entrada, el protocolo, el puerto, y el destino dentro del laboratorio. `to_port` es opcional:
sin él, el puerto de dentro es el de fuera.

El destino es una **dirección**, no un nombre: el motor no resuelve DNS por ti, y una publicación que
depende de un nombre falla el día que el nombre cambia, en mitad del `apply`.

## Por qué la publica el mismo que traduce

Porque en RouterOS son la misma tabla y la misma decisión: quién puede llegar a qué. Un laboratorio
que tuviera que declarar la salida en un sitio y la entrada en otro tendría dos verdades sobre la
misma frontera, y el día que se contradijeran el síntoma sería «no funciona» sin más pista.

Lo que **no** hace esta área: elegir qué se permite. Publicar abre la puerta del router; quien decide
si el paquete pasa es el filtro (`firewall`, ADR 0050), y por eso el ejemplo de este repositorio
publica el 443 y a la vez declara en `fwi1` qué se acepta. Publicar sin filtrar es una puerta abierta;
filtrar sin publicar es una puerta que no existe.

## Cómo se reconoce lo que ya está

Por lo que la regla **hace** —cadena, acción, pata de entrada, protocolo, puerto y destino—, no por
su identificador. Una publicación igual no se reescribe; una que alguien apagó a mano se vuelve a
encender; una que sobra se retira. La segunda pasada no escribe nada.

## El precio

- **Sólo `tcp` y `udp`.** Publicar ICMP no tiene sentido y publicar un rango de puertos no se admite:
  una regla por puerto, que es lo que se lee en el equipo.
- **Sin `to_port` el puerto se conserva**, que es lo que se quiere casi siempre; cuando no, se dice.
- **La dirección de destino no se comprueba contra el plan de direcciones del laboratorio.** El motor
  no sabe si ese equipo existe —puede ser una reserva DHCP que aún no ha nacido—; lo dirá la prueba,
  no el `apply`.
