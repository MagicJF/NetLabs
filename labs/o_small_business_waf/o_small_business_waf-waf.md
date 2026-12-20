# `o_small_business_waf` — las cuatro pruebas del WAF, con su comando

Estas pruebas ya se corrieron una vez, **a mano, sobre una copia de `m_small_business_secured`**
que no es este laboratorio: pool `x_small_business_secured`, VMIDs 9121-9140, puentes 911-913,
921-926, 930 y 940, CT 9140 `x-waf1` en `10.113.0.11`. Esa copia la construyó una persona, vive
fuera del motor y sus números no significan nada aquí: **este laboratorio los deriva** —DMZ
`10.114.0.0/24`, WAF `svw1` en `10.114.0.11`, cable `o_fwe1e3_svw1e1`—.

Por eso la tabla del final tiene dos columnas. La primera dice lo que la copia a mano enseñó. La
segunda está vacía a propósito: **hay que repetir las cuatro sobre el laboratorio declarado,
después de su primer `apply` y con aprobación**, porque una copia hecha a mano prueba que la idea
funciona, y no prueba que el motor la despliegue. Lo que no se ha medido en este laboratorio no
se escribe como medido aquí.

## Dónde se ejecuta cada cosa

- **Pruebas 1, 2, 3 y 5**: desde un puesto de la oficina, `wsp1` (`10.114.10.21`). Es el cliente
  que la política describe: si algo funciona desde el firewall y no desde aquí, no funciona.
- **Prueba 4**: desde dentro del propio WAF, `svw1` (`10.114.0.11`). Se entra por la consola de
  la vista (NetXMS, terminal del nodo) o por el túnel del motor; no se entra desde la oficina,
  porque la oficina no habla con la DMZ más que en el 80.

`curl` está declarado en los puestos y en el WAF, así que ninguna prueba pide instalar nada.

## 1. La página llega — a través del WAF

```
curl -s -o /dev/null -w '%{http_code}\n' http://10.114.0.11/
```

**Esperado en este laboratorio:** `200`. Y el cuerpo, si se mira, es la página de la intranet de
`svs1`.
**Medido en la copia a mano:** `200` contra `10.113.0.11`.
**Por qué prueba algo:** la petición salió del puesto, cruzó `fwe1` por la pata de la DMZ, la
contestó `svw1` y `svw1` la reenvió a `10.115.0.11`. Tres dispositivos, un `200`.
**Cómo se rompe:** sin la regla `oficina -> dmz 80` sale un `000` con «Connection timed out»; con
el `proxy_pass` apuntando a otro sitio, un `502` del WAF.

## 2. La petición con intención no llega — la para el motor de reglas

```
curl -s -o /dev/null -w '%{http_code}\n' 'http://10.114.0.11/?q=<script>alert(1)</script>'
curl -s -o /dev/null -w '%{http_code}\n' "http://10.114.0.11/?id=1'%20OR%20'1'='1"
curl -s -o /dev/null -w '%{http_code}\n' --path-as-is 'http://10.114.0.11/../../etc/passwd'
```

**Esperado en este laboratorio:** `403` en las tres (XSS, inyección SQL y salto de ruta). El
`--path-as-is` es lo que impide que `curl` normalice el `../` antes de enviarlo: sin él se prueba
otra cosa.
**Medido en la copia a mano:** `403` en las tres.
**Por qué prueba algo:** el `403` lo emite ModSecurity, no el servidor — el `svs1` de este
laboratorio no tiene nada que devuelva 403. Y una petición bloqueada **no llega** a `svs1`: se
comprueba en su `access.log` (prueba 5), que no debe tener esa línea.
**Cómo se rompe:** un `200` significa que el motor está en modo detección o que la ruta de las
reglas del CRS está mal escrita (`/etc/modsecurity/crs` y `/usr/share/modsecurity-crs/rules` son
dos raíces distintas y no intercambiables).

## 3. El servidor ya no se alcanza — salvo por donde se debe

```
curl -m 5 -s -o /dev/null -w '%{http_code}\n' http://10.115.0.11/    # esperado: 000 (timeout)
smbclient -L //10.115.0.11 -N                                        # esperado: lista el recurso
```

**Esperado en este laboratorio:** el primer comando **no** da `200` — no hay regla
`oficina -> sala_servidores` en el 80, así que el paquete se cae en `fw-no-cross` y `curl` sale
con el código de error 28 (`000` en el `-w`). El segundo funciona: el 445 sigue abierto y
directo, porque un WAF es HTTP y el recurso compartido no pasa por él.
**Medido en la copia a mano:** `svs1:80` bloqueado desde el puesto y `svs1:445` abierto.
**Por qué prueba algo:** es la prueba que distingue «hay un WAF» de «el WAF está en el camino».
Si el primer comando devolviera `200`, el WAF sería decorativo: la oficina seguiría teniendo la
vía directa y las pruebas 1 y 2 seguirían pasando sin él.
**Cómo se rompe:** si el `200` aparece, la regla `445,80` de `m` sobrevivió en la declaración y lo
que se está probando es `m`, no este laboratorio.

## 4. El WAF no entra en la oficina

Desde dentro de `svw1`:

```
curl -m 5 -s -o /dev/null -w '%{http_code}\n' http://10.114.10.21/   # esperado: 000 (timeout)
```

**Esperado en este laboratorio:** `000`. Y del otro lado, en la vista (NetXMS), una entrada del
equipo `fwe1` con el nombre `dmz-no-office`: el rechazo se registra, que es lo que convierte «no
puede» en «no puede y se sabe».
**Medido en la copia a mano:** el WAF no alcanzó ningún puesto de la oficina.
**Por qué prueba algo:** la zona más expuesta del laboratorio no alcanza ni un puesto ni el
conmutador. Es la mitad que casi nunca se prueba: todo el mundo comprueba que el WAF deja pasar
lo bueno, y casi nadie que no deja salir lo malo.
**Cómo se rompe:** un `200`, o un `dmz-no-office` que no aparece cuando sí se intentó (la regla
de registro estaría puesta en otro sitio del orden).

## 5. `nginx -t` en el WAF, después del primer `apply`

```
# dentro de svw1
nginx -t
grep -c '' /var/log/nginx/modsec_audit.log
grep -c '' /var/log/nginx/access.log
```

**Esperado en este laboratorio:** `syntax is ok` y `test is successful`. El `access.log` del WAF
tiene **una línea por petición que llegó**; el de `svs1`, **una por petición que pasó el filtro**.
Compararlos es la forma barata de ver la diferencia entre «llegó» y «pasó».
**Medido en la copia a mano:** la configuración que hoy se declara es la que esa copia cargó sin
quejarse, pero `nginx -t` **no se ejecutó** allí como comprobación aparte, y es justo lo que puede
cambiar al pasar de una máquina montada a mano a diez declaradas.
**Por qué prueba algo:** el motor escribe ficheros, no adivina si encajan. Un `apply` verde con
`nginx -t` rojo sería un laboratorio que se despliega y no sirve.

## Resultados

| prueba | qué se mide | copia a mano (9121-9140) | este laboratorio |
| --- | --- | --- | --- |
| 1 | `200` a través del WAF | `200` | pendiente del primer `apply` |
| 2 | `403` a XSS, SQLi y salto de ruta | `403` en las tres | pendiente del primer `apply` |
| 3 | `svs1:80` inalcanzable, `:445` abierto | bloqueado / abierto | pendiente del primer `apply` |
| 4 | el WAF no alcanza la oficina | no alcanzó ningún puesto | pendiente del primer `apply` |
| 5 | `nginx -t` y los dos `access.log` | no se ejecutó | pendiente del primer `apply` |

La columna de la copia a mano es lo que su autor observó ejecutándola; no es una medida del
motor. La de este laboratorio se rellena con la salida pegada, nunca con lo que se esperaba:
mientras diga «pendiente», este informe no afirma nada sobre lo que el motor despliega.
