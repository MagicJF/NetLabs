# Poner netlabs en un Proxmox recién instalado

El motor no supone nada del hipervisor: pregunta. De un Proxmox de fábrica le faltan un
**token**, un almacén con **import**, los **contenidos** de los depósitos, el puente de
gestión y las dos **imágenes** (la plantilla LXC y el disco del CHR). Todas esas cosas las
pone el propio motor por el API —token incluido—, salvo dos que el API no sabe hacer: el
**NAT** de la red de gestión y **descomprimir** el `.zip` del CHR. Para eso está el guion
`deployment_engine/instalacion/prepara-nodo.sh`, que se ejecuta una vez con `root`.

> Lo que el motor **no** hace: entrar por SSH al nodo. Sigue hablando sólo por la API
> (AGENTS.md §3.1). El guion es de la persona que instala el nodo; el motor no lo llama
> nunca. Y el puente **sí** lo crea el motor: el API acepta `address` y `netmask` en
> `/nodes/<nodo>/network` (medido).

## 1. El token del motor

El propio API lo crea, con la cuenta que instaló el nodo (normalmente `root@pam`): se le dan las
credenciales en `secrets.yml` una sola vez y `prepara` hace el resto —usuario, token y ACL— sin
entrar por SSH ni usar `pveum`.

```
# secrets.yml, sólo mientras se crea el acceso
pve_super_usuario: root@pam
pve_super_clave: <la de root>

./netlabs --sitio ~/sitios/<nombre> prepara --acceso
```

Imprime el secreto del token (el API no lo vuelve a enseñar: si se pierde, se rota con otra pasada)
y se guarda en `secrets.yml`:

```
pve_token_id: netlabs@pve!motor
pve_token_secreto: <lo que imprimió>
```

Hecho eso, **bórranse `pve_super_usuario` y `pve_super_clave`**: el motor no los necesita para nada
más, y una credencial de superusuario guardada sin uso es una llave de más.

La alternativa a mano, si se prefiere no dejar pasar la contraseña, es la de siempre:

```
pveum user add netlabs@pve --comment "motor netlabs"
pveum acl modify / --users netlabs@pve --roles Administrator
pveum user token add netlabs@pve motor --privsep 0
```

`Administrator` en `/` es lo que el motor necesita: crear y borrar invitados, puentes, pools y
leer el clúster. **`PVEAdmin` no basta**: crea invitados y pools, pero no incluye `Sys.Modify`, que
es el privilegio con el que se crea un puente —y el motor crea uno por cable del laboratorio—.
El síntoma es un `403 Permission check failed (/nodes/<nodo>, Sys.Modify)` en el primer puente, no
al empezar. No hace falta `root@pam`.

## 2. Lo que el API no sabe: el guion del nodo

```
scp deployment_engine/instalacion/prepara-nodo.sh root@<nodo>:/root/
ssh root@<nodo> bash /root/prepara-nodo.sh
```

Es idempotente y escribe un solo fichero propio, marcado: la unidad
`netlabs-nat.service`. Nada más del nodo se toca.

- enciende `ip_forward` y el `MASQUERADE` de **los dos espacios del sitio** hacia la pata
  pública (`vmbr0` por defecto): el de la gestión, por donde los invitados instalan sus
  paquetes, y el de **salida** (`salida.address_space`), por donde un laboratorio con
  `exit: true` se asoma a la calle. Los dos van en la misma unidad y en la misma pasada:
  una unidad por espacio se pisa al escribir la segunda, y el nodo se quedaba con una.
  Medido, y el síntoma no se parece a su causa: el laboratorio se despliega entero y no
  resuelve ni un nombre;
- **separa la salida de la casa**, que es la otra mitad del ADR 0018: el tráfico del
  espacio de salida no entra en ningún rango privado —ni la red de gestión, ni la LAN del
  nodo, ni otro laboratorio—, y al propio nodo no le llega nada suyo que no sea un ping a
  una dirección de ese espacio. Sin ese filtro, el `MASQUERADE` pone la dirección del nodo
  al tráfico del alumno y el laboratorio alcanza la casa del hipervisor. Va en la misma
  unidad y por subred, como el NAT;
- deja `debian-13-standard_13.6-1_amd64.tar.zst` en `/var/lib/vz/template/cache`;
- baja el CHR de MikroTik, lo descomprime y lo deja en `/var/lib/vz/import/chr-7.25.1.raw`
  (el API importa `local:import/…`, y no sabe descomprimir).

No crea el puente ni le pone dirección: eso lo hace `apply --site`, y el NAT va por subred,
así que puede estar puesto antes de que el puente exista. El puente lleva la dirección que el
sitio declara en `management.gateway` —la misma que reciben como puerta sus invitados— y la
máscara de `management.address_space`; si un puente anterior tiene otra dirección u otra
máscara, `apply --site` se las corrige. Repetir el guion sí reaplica las reglas de NAT (la
unidad se reinicia), de modo que pasar de `--sin-nat` a NAT —o al revés— se nota en el nodo.
Las reglas viven en cadenas propias (`NETLABS-NAT`, `NETLABS-FWD`, `NETLABS-IN`) que la
unidad sustituye enteras en cada arranque: la nueva se construye aparte y entra delante de
la vigente con un solo salto, y la anterior se retira después. Cambiar `--aislado` retira
el filtro anterior en vez de dejar dos, uno de ellos cortando un espacio que ya nadie
declara, y el nodo no se queda sin filtrar en el cambio: vaciar la cadena activa y
rellenarla después abría, entre las dos órdenes, justo el acceso que el filtro cierra.

Opciones: `--cidr` (**repetible**: cada uno añade un espacio a la misma unidad; sin ninguno,
los dos de fábrica, `10.30.0.0/16` y `172.30.0.0/16`), `--aislado` (**repetible**: cada uno
añade un espacio que no puede volver a la casa; sin ninguno, y sólo si no se ha pasado ningún
`--cidr`, `172.30.0.0/16`), `--salida`, `--chr`, `--plantilla`,
`--sin-nat` (para un nodo que ya rutea esos espacios por otra vía: retira la traducción, no
el filtro).

Los dos espacios se declaran a la vez o ninguno: en cuanto se pasan `--cidr` propios, el
guion no puede saber cuál de ellos es la salida —la gestión se traduce y sí vuelve a casa—,
así que exige el `--aislado` que lo dice en vez de quedarse con el de fábrica. Quedarse con
él rompe una de las dos mitades: o una LAN que viva en `172.30.0.0/16` pierde el acceso al
hipervisor, o una salida en otro rango se traduce sin filtro y el laboratorio entra en la
casa. Si el sitio cambia `salida.address_space`, se declara con `--aislado` junto a los dos
`--cidr`.

El NAT vive en `netlabs-nat.service`. Si alguien borra el puente de gestión a mano, la regla
puede caerse con él: se re-ejecuta la unidad (`systemctl restart netlabs-nat`) antes de
volver a desplegar. `destroy` de un laboratorio nunca toca el puente.

## 3. El sitio: una carpeta con dos ficheros

El repositorio no guarda el sitio de nadie: guarda el motor. El sitio es una carpeta con
**su** `netlabs.yml` y **su** `secrets.yml`:

```
mkdir -p ~/sitios/<nombre>
cp netlabs.yml secrets.yml ~/sitios/<nombre>/
$EDITOR ~/sitios/<nombre>/netlabs.yml      # nodo, almacenes, puertos del túnel
$EDITOR ~/sitios/<nombre>/secrets.yml      # pve_*, credenciales, tunnel_salida_*
chmod 600 ~/sitios/<nombre>/secrets.yml
```

Lo que cambia de un nodo a otro, y por eso vive ahí y no en el repositorio:

| Clave | Qué decir |
| --- | --- |
| `proxmox.node` | el nombre del nodo en el clúster (`hostname` del nodo, no su IP) |
| `proxmox.storage` / `storage_guests` | los almacenes reales (`local`, `local-zfs`, …) |
| `proxmox.template_lxc` / `template_router` | las dos imágenes, con el nombre que tengan |
| `management.bridge` / `address_space` / `gateway` | la red de gestión de ese sitio |
| `management.tunnel.*` | los tres puertos publicados y la clave del túnel |
| `secrets.pve_nodo` / `pve_token_*` | a quién y con qué se le habla |
| `secrets.pve_tunnel_salida_*` | dónde aterriza el túnel inverso del invitado de gestión |

**Dos sitios en la misma máquina de casa no pueden usar los mismos puertos de túnel**
(2210/8443/4701 por defecto) ni la misma clave: el túnel los abre en el mismo `localhost`.
El segundo sitio usa otros —2211/8444/4702— y su propia clave.

## 4. Comprobarlo antes de desplegar

```
./netlabs --sitio ~/sitios/<nombre> prepara            # ¿puede este nodo?
./netlabs --sitio ~/sitios/<nombre> prepara --arregla  # lo que el API sí sabe arreglar
```

`prepara` recorre: API y token, nodo declarado, almacenes y su contenido, las dos imágenes,
el puente con su marca y su puerta, la pata pública, la clave del túnel y su salida, y la
credencial del servicio de gestión. Sale en rojo si algo impide desplegar y dice qué
ejecutar. `--arregla` habilita el contenido que falte en un almacén (`import`, `vztmpl`) y
descarga la plantilla LXC por el API oficial. El `.raw` del CHR sólo lo pone el guion del
nodo.

`--sitio` también se puede fijar una vez por sesión con `NETLABS_SITIO=<carpeta>`.

## 5. El servicio de gestión y un laboratorio

```
./netlabs --sitio ~/sitios/<nombre> apply --site
./netlabs --sitio ~/sitios/<nombre> plan  b_router_dos_puestos
./netlabs --sitio ~/sitios/<nombre> apply b_router_dos_puestos
```

`apply --site` crea (si falta) el puente, el pool y el invitado de gestión, instala NetXMS
dentro con su consola, y abre el túnel inverso hacia `pve_tunnel_salida_*` con tres puertos
en esa máquina: SSH (2210), consola web (8443) y NXCP (4701) —o los que declare el sitio—.

La **publicación por nombre** de la consola no la hace el motor: es del sitio. Una vez el
túnel escucha, un proxy delante de esos puertos publica la consola:

```
netxms2.matadepera.eu {
    reverse_proxy 192.168.1.155:8444
}
```

Y un registro DNS `A` de ese nombre a la dirección del proxy. Si el proxy no vive en la misma
máquina donde aterriza el túnel, el sitio declara `management.tunnel.bind: <su dirección>` para que
los puertos escuchen en la LAN y no sólo en `localhost`; eso exige `GatewayPorts clientspecified`
en el `sshd` que recibe el túnel:

```
# /etc/ssh/sshd_config.d/10-netlabs-gatewayports.conf
GatewayPorts clientspecified
``` En el sitio del VPS la consola
la sirve un Caddy de dentro del hipervisor apuntando al invitado (`10.30.0.103:8080`); en el
de casa, el túnel aterriza en la misma máquina que hace de proxy. Las dos son la misma
decisión: **el motor publica el puerto, el sitio pone el nombre**.

## 6. Retirar

```
./netlabs --sitio ~/sitios/<nombre> destroy <laboratorio>
```

No toca el puente de gestión, el pool del sitio ni el invitado de gestión: sobreviven a
todos los laboratorios. Para deshacer el nodo entero, el bloque `# BEGIN netlabs … # END
netlabs` de `/etc/network/interfaces` y los invitados que llevan la marca del sitio.
