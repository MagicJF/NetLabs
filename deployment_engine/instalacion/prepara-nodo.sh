#!/usr/bin/env bash
# PROPÓSITO:   dejar un Proxmox recién instalado en condiciones de hospedar netlabs:
#              la salida hacia internet de la red de gestión (NAT y reenvío) y las dos
#              imágenes que el motor espera (la plantilla LXC y el disco del CHR).
# INVARIANTES: es idempotente —repetirlo no cambia nada— y no toca ninguna otra red del
#              nodo: escribe UN fichero propio de systemd, marcado, y lo reemplaza entero.
#              No crea el puente ni le pone dirección: eso lo hace `apply --site` por el
#              API, que sí sabe (medido: `POST /nodes/<nodo>/network` con address/netmask).
# LÍMITES:     lo ejecuta una persona con root en el nodo, UNA vez. No es una sexta vía
#              del motor: el motor sigue hablando sólo por la API (AGENTS.md §3.1). Lo que
#              la API no sabe hacer es NAT —ni descomprimir el .zip de MikroTik— y eso
#              vive aquí. El puente puede no existir todavía: la regla de NAT va por
#              subred, no por interfaz, así que se puede poner antes de crearlo.
# VER:         docs/instalacion.md; docs/decisiones/0001, 0039

set -euo pipefail

CIDR=10.30.0.0/16
SALIDA=vmbr0
NAT=1
CHR=7.25.1
PLANTILLA=debian-13-standard_13.6-1_amd64.tar.zst
UNIDAD=/etc/systemd/system/netlabs-nat.service

while [ $# -gt 0 ]; do
    case "$1" in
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

echo "== salida de la red de gestión =="
# El reenvío y el NAT viven en una unidad de systemd y no en `post-up` de una interfaz:
# el puente ya no lo crea este guion, y una regla que cuelga de una interfaz que otro
# crea después no se ejecutaría nunca. Por subred, en cambio, vale aunque el puente no
# exista todavía: los invitados salen en cuanto el motor lo levanta.
REGLAS=""
if [ "$NAT" -eq 1 ]; then
    REGLAS="ExecStart=/bin/sh -c 'iptables -t nat -C POSTROUTING -s $CIDR -o $SALIDA -j MASQUERADE 2>/dev/null || iptables -t nat -A POSTROUTING -s $CIDR -o $SALIDA -j MASQUERADE'"
else
    # Con `--sin-nat` la regla se RETIRA, no se deja: si una ejecución anterior la puso,
    # quedarse con ella haría mentira el «no» que anuncia la última línea.
    REGLAS="ExecStart=/bin/sh -c 'iptables -t nat -D POSTROUTING -s $CIDR -o $SALIDA -j MASQUERADE 2>/dev/null || true'"
fi
cat > "$UNIDAD" <<EOF
# netlabs — salida de la red de gestión. Generado por prepara-nodo.sh; no editar a mano.
[Unit]
Description=netlabs: reenvío y NAT de la red de gestión ($CIDR)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'echo 1 > /proc/sys/net/ipv4/ip_forward'
$REGLAS

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable netlabs-nat.service >/dev/null
# `enable --now` no basta: con `RemainAfterExit=yes` la unidad queda activa y no vuelve a
# ejecutar sus `ExecStart`, así que un cambio de reglas —o pasar de `--sin-nat` a NAT—
# no se aplicaría nunca. Se reinicia siempre; sus órdenes comprueban antes de tocar nada,
# de modo que repetir el guion no cambia el nodo.
systemctl restart netlabs-nat.service
echo "  NAT por $SALIDA para $CIDR -> $([ "$NAT" -eq 1 ] && echo sí || echo no) (netlabs-nat.service)"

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
echo "nodo listo. El puente y su dirección los pone: ./netlabs --sitio <carpeta> apply --site"
echo "lo demás lo comprueba: ./netlabs --sitio <carpeta> prepara"
