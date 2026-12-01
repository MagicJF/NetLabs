#!/usr/bin/env bash
# PROPÓSITO:   dejar un Proxmox recién instalado en condiciones de hospedar netlabs:
#              la salida hacia internet de la red de gestión **y la del espacio de salida**
#              (NAT, reenvío y el filtro que separa la salida de la casa) y las dos imágenes
#              que el motor espera (la plantilla LXC y el disco del CHR).
# INVARIANTES: es idempotente —repetirlo no cambia nada— y no toca ninguna otra red del
#              nodo: escribe UN fichero propio de systemd, marcado, y lo reemplaza entero.
#              Sus reglas viven en cadenas propias (`NETLABS-NAT`, `NETLABS-FWD`,
#              `NETLABS-IN`), que la unidad SUSTITUYE enteras en cada arranque —y sin
#              dejar de filtrar mientras lo hace—: cambiar `--aislado`, `--cidr` o
#              `--sin-nat` y repetir el guion retira de verdad lo anterior, en vez de
#              sumar un bloque nuevo al que ya cortaba otro espacio.
#              No crea el puente ni le pone dirección: eso lo hace `apply --site` por el
#              API, que sí sabe (medido: `POST /nodes/<nodo>/network` con address/netmask).
#              Los DOS espacios van en la misma unidad y no en dos pasadas: una unidad por
#              espacio se pisa al escribir la segunda y el nodo se queda con una sola.
#              El espacio de salida va SIEMPRE aislado, traduzca o no: por la salida no se
#              vuelve a casa, y eso no es una propiedad del NAT sino del espacio (ADR 0018).
# LÍMITES:     lo ejecuta una persona con root en el nodo, UNA vez. No es una sexta vía
#              del motor: el motor sigue hablando sólo por la API (AGENTS.md §3.1). Lo que
#              la API no sabe hacer es NAT —ni descomprimir el .zip de MikroTik— y eso
#              vive aquí. El puente puede no existir todavía: las reglas van por subred,
#              no por interfaz, así que se pueden poner antes de crearlo.
#              El filtro decide por subred y por cadena, no por tramo: al gateway del
#              propio tramo se le puede hacer ping —y a cualquier dirección del espacio de
#              salida, porque este guion no sabe cuál es el tramo de cada laboratorio antes
#              de que `apply --site` cree su puente—, pero a la casa no se entra por
#              ningún servicio. Lo que este guion no puede distinguir lo dice el ADR 0018:
#              la salida es frontera, no un atajo hacia dentro. Los espacios los declara
#              quien lo ejecuta: de fábrica traduce y aísla la salida de fábrica, y en
#              cuanto hay un `--cidr` propio el aislado también se declara —no puede
#              adivinar cuál de los traducidos es la salida y cuál la gestión—.
# VER:         docs/instalacion.md; docs/decisiones/0001, 0018, 0039

set -euo pipefail

# Los dos espacios de todo sitio, en el orden en que se leen: el de la gestión (por donde
# entran el motor y la vista) y el de salida (por donde los laboratorios se asoman a la
# calle). Salen del `netlabs.yml` del sitio; aquí están sus valores de fábrica, porque
# este guion se ejecuta a mano y en el nodo no hay repositorio que leer.
CIDRS=()
CIDRS_DECLARADOS=0
# Los espacios que por la salida no pueden volver a casa (ADR 0018). Se separan de los
# traducidos porque son dos preguntas distintas: un nodo que ya rutea ese espacio por otra
# vía (con `--sin-nat`) sigue teniendo algo que separar. Empiezan vacíos y el de fábrica
# sólo se pone más abajo, cuando de verdad es el de este sitio.
AISLADOS=()
SALIDA=vmbr0
NAT=1
CHR=7.25.1
PLANTILLA=debian-13-standard_13.6-1_amd64.tar.zst
UNIDAD=/etc/systemd/system/netlabs-nat.service

while [ $# -gt 0 ]; do
    case "$1" in
        # Repetible: cada `--cidr` añade un espacio a la misma unidad.
        --cidr) CIDRS+=("$2"); CIDRS_DECLARADOS=1; shift 2 ;;
        # Repetible: cada `--aislado` añade un espacio que no puede volver a la casa.
        --aislado) AISLADOS+=("$2"); shift 2 ;;
        --salida) SALIDA=$2; shift 2 ;;
        --sin-nat) NAT=0; shift ;;
        --chr) CHR=$2; shift 2 ;;
        --plantilla) PLANTILLA=$2; shift 2 ;;
        -h|--ayuda) sed -n '2,/^# VER:/p' "$0"; exit 0 ;;
        *) echo "argumento desconocido: $1" >&2; exit 2 ;;
    esac
done

# Sin `--cidr`, los dos de fábrica. No se deja fuera el espacio de salida: un laboratorio
# con `exit: true` se despliega entero y no resuelve un nombre, y el síntoma no se parece
# a «falta el NAT del nodo» —se parece a que el DNS del laboratorio no funciona—.
if [ ${#CIDRS[@]} -eq 0 ]; then
    CIDRS=(10.30.0.0/16 172.30.0.0/16)
fi

# El espacio aislado de fábrica es el de salida de fábrica, y sólo entonces. En cuanto el
# sitio trae sus propios `--cidr`, este guion no puede saber cuál de ellos es la salida
# —uno de ellos es la gestión, y por la gestión SÍ se vuelve a casa—, así que quedarse con
# el de fábrica es cómo se rompe una de las dos mitades: o el laboratorio entra en una LAN
# que vive en `172.30.0.0/16`, o una salida en otro rango se traduce sin filtro. Se pregunta
# en vez de suponer (ADR 0018: por la salida no se vuelve a casa).
if [ ${#AISLADOS[@]} -eq 0 ]; then
    if [ "$CIDRS_DECLARADOS" -eq 1 ]; then
        echo "con --cidr hay que declarar también --aislado: cuál de los espacios que se" >&2
        echo "traducen es la salida, y por tanto no vuelve a casa. El de fábrica" >&2
        echo "(172.30.0.0/16) puede ser la LAN de este sitio, y la gestión se traduce sin" >&2
        echo "aislarse. Di el espacio de salida con --aislado (ADR 0018)." >&2
        exit 2
    fi
    AISLADOS=(172.30.0.0/16)
fi

[ "$(id -u)" -eq 0 ] || { echo "hay que ejecutarlo como root, en el nodo" >&2; exit 1; }
command -v pveversion >/dev/null || { echo "esto no parece un nodo Proxmox" >&2; exit 1; }

echo "== salida de la red de gestión y del espacio de salida =="
# El reenvío y el NAT viven en una unidad de systemd y no en `post-up` de una interfaz:
# el puente ya no lo crea este guion, y una regla que cuelga de una interfaz que otro
# crea después no se ejecutaría nunca. Por subred, en cambio, vale aunque el puente no
# exista todavía: los invitados salen en cuanto el motor lo levanta.
#
# Cada orden comprueba antes de escribir (`-C ... || -A ...`): repetir el guion no cambia
# el nodo, y una unidad activa que se reinicia tampoco duplica reglas.
# Cada familia tiene SU cadena (`NETLABS-*`). Es lo que hace que sustituir la
# configuración —otro `--aislado`, otro `--cidr`, `--sin-nat`— no deje vivo el filtro
# anterior: una regla escrita a pelo en `FORWARD`/`INPUT`/`POSTROUTING` sobrevive a la
# unidad y sigue cortando un espacio que ya nadie ha declarado, y este guion no podría
# distinguirla de las del cortafuegos del nodo para retirarla. La cadena es toda nuestra,
# así que se sustituye entera.
#
# Y se sustituye sin vaciarla: la cadena nueva se construye aparte, entra delante de la
# vigente con un solo salto y sólo entonces se retira la anterior. Vaciar la activa y
# rellenarla después dejaba al nodo sin filtro entre las dos órdenes —y con `MASQUERADE`
# puesto, a la casa se entra justo por ahí—; y lo que se colara en ese hueco seguiría
# pasando luego, porque lo ya establecido se acepta antes de mirar el destino.
CADENA_NAT=NETLABS-NAT
CADENA_FWD=NETLABS-FWD
CADENA_IN=NETLABS-IN
NUEVA=-NUEVA
ANTERIOR=-ANTERIOR

arranque() {
    # Una orden del arranque de la unidad. El salto llega DELANTE por la misma razón que
    # en `regla`: la substitución de órdenes se come los del final y dos órdenes
    # acabarían pegadas en una sola.
    printf "\nExecStart=/bin/sh -c '%s'" "$*"
}

abrir() {
    # Deja una cadena temporal vacía lista para recibir las reglas, sin tocar la que está
    # filtrando. Retira primero el resto de un arranque interrumpido: una cadena anterior
    # a medio retirar ocuparía el nombre que la nueva necesita y el cambio se perdería en
    # silencio.
    local tabla=$1 enganche=$2 cadena=$3
    arranque "iptables -t $tabla -D $enganche -j $cadena$ANTERIOR 2>/dev/null || true; \
iptables -t $tabla -F $cadena$ANTERIOR 2>/dev/null || true; \
iptables -t $tabla -X $cadena$ANTERIOR 2>/dev/null || true; \
iptables -t $tabla -N $cadena$NUEVA 2>/dev/null || iptables -t $tabla -F $cadena$NUEVA"
}

cerrar() {
    # El cambio, en el único orden que no deja el nodo a la vista: la vigente cede el
    # nombre —su salto la sigue, así que sigue filtrando—, la nueva toma el nombre
    # estable, se engancha la primera y sólo entonces se retira la anterior. Hay un
    # instante con dos saltos y ninguno con el enganche apuntando a una cadena vacía.
    local tabla=$1 enganche=$2 cadena=$3
    arranque "iptables -t $tabla -E $cadena $cadena$ANTERIOR 2>/dev/null || true"
    arranque "iptables -t $tabla -E $cadena$NUEVA $cadena"
    arranque "iptables -t $tabla -I $enganche 1 -j $cadena"
    arranque "iptables -t $tabla -D $enganche -j $cadena$ANTERIOR 2>/dev/null || true; \
iptables -t $tabla -F $cadena$ANTERIOR 2>/dev/null || true; \
iptables -t $tabla -X $cadena$ANTERIOR 2>/dev/null || true"
}

regla() {
    # tabla, cadena y regla -> una línea más de la unidad. La cadena es nueva y está
    # vacía, así que la regla se añade sin preguntar: comprobar antes (`-C`) no diría
    # nada de lo que ya hubiera en el nodo, porque la cadena que se rellena no es la que
    # está filtrando. La línea llega con su salto DELANTE porque la substitución de
    # órdenes se come los saltos del final y dos reglas acabarían pegadas en una sola.
    local tabla=$1 cadena=$2
    shift 2
    printf "\nExecStart=/bin/sh -c 'iptables -t %s -A %s %s'" "$tabla" "$cadena" "$*"
}

# Las nuevas se abren antes de escribir la primera regla y se cierran después de la
# última: en medio, la vigente sigue puesta y filtrando.
NAT_ABRE=$(abrir nat POSTROUTING "$CADENA_NAT")
FWD_ABRE=$(abrir filter FORWARD "$CADENA_FWD")
IN_ABRE=$(abrir filter INPUT "$CADENA_IN")

REGLAS=""
for CIDR in "${CIDRS[@]}"; do
    if [ "$NAT" -eq 1 ]; then
        REGLAS+=$(regla nat "$CADENA_NAT$NUEVA" -s "$CIDR" -o "$SALIDA" -j MASQUERADE)
    else
        # Con `--sin-nat` la regla se RETIRA, no se deja: la cadena nueva se construye
        # sin ella, pero un nodo preparado por una versión anterior escribía la regla
        # directa en `POSTROUTING`, y esas no las retira nadie.
        REGLAS+=$(printf "\nExecStart=/bin/sh -c 'iptables -t nat -D POSTROUTING -s %s -o %s -j MASQUERADE 2>/dev/null || true'" \
            "$CIDR" "$SALIDA")
    fi
done

# El filtro de la salida, que es la otra mitad del ADR 0018: por la salida no se vuelve a
# casa. Sin él, `MASQUERADE` pone la dirección del nodo al tráfico del laboratorio y el
# alumno alcanza la LAN del hipervisor, la red de gestión y los otros laboratorios —todos
# viven en rangos privados detrás del mismo nodo—. Va después del NAT y por las mismas
# subredes: la cadena se recorre por orden, así que se acepta antes lo que vuelve de una
# conexión que el propio laboratorio abrió (si no, su tráfico de retorno moriría).
#
# Al gateway del propio tramo se le puede hacer ping (ADR 0018): se acepta ICMP con
# destino dentro del espacio de salida. El guion no sabe cuál es el tramo de cada
# laboratorio —lo reparte `apply --site`—, así que la excepción es el espacio entero y sólo
# para ping; ningún servicio de la casa queda a tiro.
FILTROS=""
for CIDR in "${AISLADOS[@]}"; do
    FILTROS+=$(regla filter "$CADENA_FWD$NUEVA" -s "$CIDR" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT)
    for PRIVADO in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16; do
        FILTROS+=$(regla filter "$CADENA_FWD$NUEVA" -s "$CIDR" -d "$PRIVADO" -j DROP)
    done
    # Y lo que va al propio nodo —la puerta del puente, la gestión, el hipervisor— se
    # decide en INPUT, que es otra cadena: sin esto, `MASQUERADE` sólo cierra el camino a
    # través del nodo, no el camino hacia él.
    FILTROS+=$(regla filter "$CADENA_IN$NUEVA" -s "$CIDR" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT)
    FILTROS+=$(regla filter "$CADENA_IN$NUEVA" -s "$CIDR" -d "$CIDR" -p icmp --icmp-type echo-request -j ACCEPT)
    FILTROS+=$(regla filter "$CADENA_IN$NUEVA" -s "$CIDR" -j DROP)
done

# El cambio de turno. Las tres cadenas cambian de manos en el mismo arranque, con la
# vigente delante hasta que la nueva está entera.
NAT_CIERRA=$(cerrar nat POSTROUTING "$CADENA_NAT")
FWD_CIERRA=$(cerrar filter FORWARD "$CADENA_FWD")
IN_CIERRA=$(cerrar filter INPUT "$CADENA_IN")
ESPACIOS="${CIDRS[*]}"
AISLADOS_TEXTO="${AISLADOS[*]}"
cat > "$UNIDAD" <<EOF
# netlabs — salida de la red de gestión y del espacio de salida, con la salida separada
# de la casa. Generado por prepara-nodo.sh; no editar a mano.
[Unit]
Description=netlabs: reenvío, NAT ($ESPACIOS) y filtro de la salida
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'echo 1 > /proc/sys/net/ipv4/ip_forward'
$NAT_ABRE
$FWD_ABRE
$IN_ABRE
$REGLAS
$FILTROS
$NAT_CIERRA
$FWD_CIERRA
$IN_CIERRA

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
echo "  NAT por $SALIDA para $ESPACIOS -> $([ "$NAT" -eq 1 ] && echo sí || echo no) (netlabs-nat.service)"
echo "  la salida no vuelve a casa: $AISLADOS_TEXTO separados de los rangos privados (netlabs-nat.service)"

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
