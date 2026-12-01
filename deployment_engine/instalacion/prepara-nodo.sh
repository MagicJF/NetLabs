#!/usr/bin/env bash
# PROPÓSITO:   dejar un Proxmox recién instalado en condiciones de hospedar netlabs:
#              la red de gestión con su dirección y su NAT, y las dos imágenes que el
#              motor espera (la plantilla LXC y el disco del CHR).
# INVARIANTES: es idempotente —repetirlo no cambia nada— y no toca ninguna otra red
#              del nodo: sólo su bloque marcado dentro de /etc/network/interfaces (PVE no
#              lee las interfaces declaradas en interfaces.d, así que el bloque va ahí).
#              El puente lleva la marca `netlabs site=management` porque es la misma
#              que escribe `apply --site`; si no la llevara, el motor creería que el
#              puente es de otro y se pararía antes de desplegar nada.
# LÍMITES:     lo ejecuta una persona con root en el nodo, UNA vez. No es una sexta vía
#              del motor: el motor sigue hablando sólo por la API (AGENTS.md §3.1). Lo
#              que la API no puede hacer —dar dirección y NAT a un puente— vive aquí.
# VER:         docs/instalacion.md; docs/decisiones/0001

set -euo pipefail

PUENTE=vmbr30
CIDR=10.30.0.0/16
SALIDA=vmbr0
NAT=1
CHR=7.25.1
PLANTILLA=debian-13-standard_13.6-1_amd64.tar.zst
FICHERO=/etc/network/interfaces.d/netlabs-gestion
MARCA="netlabs site=management"

while [ $# -gt 0 ]; do
    case "$1" in
        --puente) PUENTE=$2; shift 2 ;;
        --cidr) CIDR=$2; shift 2 ;;
        --salida) SALIDA=$2; shift 2 ;;
        --sin-nat) NAT=0; shift ;;
        --chr) CHR=$2; shift 2 ;;
        --plantilla) PLANTILLA=$2; shift 2 ;;
        -h|--ayuda) sed -n '2,16p' "$0"; exit 0 ;;
        *) echo "argumento desconocido: $1" >&2; exit 2 ;;
    esac
done

[ "$(id -u)" -eq 0 ] || { echo "hay que ejecutarlo como root, en el nodo" >&2; exit 1; }
command -v pveversion >/dev/null || { echo "esto no parece un nodo Proxmox" >&2; exit 1; }

# La dirección del puente es la puerta del espacio de gestión: la primera del tramo.
leer() { python3 - "$1" <<'PY'
import ipaddress, sys
red = ipaddress.ip_network(sys.argv[1], strict=False)
print(red[1])
print(red.netmask)
PY
}
DIRECCION=$(leer "$CIDR" | sed -n 1p)
MASCARA=$(leer "$CIDR" | sed -n 2p)

echo "== red de gestión =="
# Si el puente ya está declarado y no es nuestro bloque, es de otro: adoptarlo sería
# llevarse por delante una red que no pedimos. Se dice y se para.
nuestro_bloque() { grep -qs "BEGIN netlabs" /etc/network/interfaces; }
declarado() { grep -rqsE "^iface[[:space:]]+$PUENTE[[:space:]]" /etc/network/interfaces \
                  /etc/network/interfaces.d/ 2>/dev/null; }
if ! nuestro_bloque && { declarado || ip link show "$PUENTE" >/dev/null 2>&1; }; then
    echo "  $PUENTE ya está declarado en este nodo y no es de netlabs." >&2
    echo "  Elige otro puente (--puente) o retíralo a mano; no se toca una red ajena." >&2
    exit 1
fi
# El bloque va en el fichero PRINCIPAL y no en interfaces.d: Proxmox lo dice en su
# cabecera —«PVE ... will NOT read its network configuration from sourced files»— y
# una interfaz declarada en interfaces.d no la ve ni `ifup` ni su propia API. El bloque
# se reemplaza entero entre sus dos marcas, así que repetir la orden no lo duplica.
python3 - "$PUENTE" "$DIRECCION" "$MASCARA" "$CIDR" "$SALIDA" "$NAT" "$MARCA" <<'PY'
import pathlib, re, sys
puente, direccion, mascara, cidr, salida, nat, marca = sys.argv[1:8]
lineas = [
    "# BEGIN netlabs — red de gestión. Generado por prepara-nodo.sh; no editar a mano.",
    f"auto {puente}",
    f"iface {puente} inet static",
    f"    address {direccion}",
    f"    netmask {mascara}",
    "    bridge-ports none",
    "    bridge-stp off",
    "    bridge-fd 0",
    # El reenvío va SIEMPRE, también con `--sin-nat`: si el nodo enruta sin NAT, sin
    # esta orden los invitados pierden la salida en el primer reinicio.
    "    post-up echo 1 > /proc/sys/net/ipv4/ip_forward",
]
if nat == "1":
    lineas += [
        f"    post-up sh -c 'iptables -t nat -C POSTROUTING -s {cidr} -o {salida} -j MASQUERADE "
        f"2>/dev/null || iptables -t nat -A POSTROUTING -s {cidr} -o {salida} -j MASQUERADE'",
        f"    post-down sh -c 'iptables -t nat -D POSTROUTING -s {cidr} -o {salida} -j MASQUERADE "
        "2>/dev/null || true'",
    ]
lineas += [f"# {marca}", "# END netlabs"]
bloque = "\n".join(lineas) + "\n"
ruta = pathlib.Path("/etc/network/interfaces")
texto = ruta.read_text()
patron = re.compile(r"# BEGIN netlabs .*?# END netlabs\n", re.S)
texto = patron.sub(bloque, texto, count=1) if patron.search(texto) else texto.rstrip("\n") + "\n\n" + bloque
ruta.write_text(texto)
PY
if ip link show "$PUENTE" >/dev/null 2>&1; then
    echo "  $PUENTE ya existe; se deja como está (el NAT se asegura abajo)"
else
    ifup "$PUENTE"
fi
# Nunca `ifreload -a`: recargar todas las interfaces de un nodo en producción puede
# tumbar el puente por el que estás entrando. Sólo se toca el puente de gestión.
if ! ip -4 addr show dev "$PUENTE" | grep -q "inet $DIRECCION/"; then
    ip addr add "$DIRECCION/$MASCARA" dev "$PUENTE" 2>/dev/null || true
fi
echo 1 > /proc/sys/net/ipv4/ip_forward
if [ "$NAT" -eq 1 ]; then
    iptables -t nat -C POSTROUTING -s "$CIDR" -o "$SALIDA" -j MASQUERADE 2>/dev/null ||
        iptables -t nat -A POSTROUTING -s "$CIDR" -o "$SALIDA" -j MASQUERADE
fi
echo "  $PUENTE = $DIRECCION/$MASCARA, NAT por $SALIDA -> $([ "$NAT" -eq 1 ] && echo sí || echo no)"

echo "== plantilla LXC =="
CACHE=/var/lib/vz/template/cache
mkdir -p "$CACHE"
if [ -s "$CACHE/$PLANTILLA" ]; then
    echo "  $PLANTILLA ya está"
else
    PARTE=$(mktemp "$CACHE/.netlabs-plantilla.XXXXXX")
    curl -fsSL --retry 3 -o "$PARTE" \
        "https://download.proxmox.com/images/system/$PLANTILLA"
    mv "$PARTE" "$CACHE/$PLANTILLA"
    echo "  $PLANTILLA descargada"
fi

echo "== disco del CHR =="
IMPORT=/var/lib/vz/import
mkdir -p "$IMPORT"
if [ -s "$IMPORT/chr-$CHR.raw" ]; then
    echo "  chr-$CHR.raw ya está"
else
    TRABAJO=$(mktemp -d)   # un directorio por ejecución: dos personas a la vez no se pisan
    trap 'rm -rf "$TRABAJO"' EXIT
    curl -fsSL --retry 3 -o "$TRABAJO/chr.zip" "https://download.mikrotik.com/routeros/$CHR/chr-$CHR.img.zip"
    unzip -o -q "$TRABAJO/chr.zip" -d "$TRABAJO/extrae"
    # El zip trae el .img; el motor lo busca con el nombre .raw, que es lo que es.
    mv "$TRABAJO/extrae/chr-$CHR.img" "$IMPORT/chr-$CHR.raw"
    rm -rf "$TRABAJO"
    trap - EXIT
    echo "  chr-$CHR.raw importado"
fi

echo
echo "nodo listo. Lo que falta por API lo comprueba: ./netlabs prepara"
