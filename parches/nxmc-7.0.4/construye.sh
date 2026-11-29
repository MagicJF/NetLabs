#!/bin/sh
# Reconstruye el WAR parcheado de la consola a partir del WAR OFICIAL y de la fuente
# que está en este directorio. Lo que sale tiene que dar la huella de `HUELLAS`; si no
# la da, es que cambió la fuente, el compilador o el WAR de partida, y entonces la
# huella del laboratorio (`labs/a_bootstrap`) ya no vale y hay que publicar otro artefacto.
#
# Uso:   ./construye.sh <nxmc-7.0.4.war oficial> <salida.war>
# Hace falta: java/javac 21, python3, unzip.
#
# Por qué compilar contra las librerías DEL PROPIO WAR y no contra otra cosa: las clases
# parcheadas tienen que encajar con el resto del artefacto que se sirve. Compilar contra
# una versión distinta produce bytecode que carga, pero ata el parche a dos verdades.
set -eu

oficial=${1:?falta el WAR oficial}
salida=${2:?falta la ruta del WAR de salida}
aqui=$(cd "$(dirname "$0")" && pwd)
trabajo=$(mktemp -d)
trap 'rm -rf "$trabajo"' EXIT HUP INT TERM

echo "· comprobando el WAR de partida"
esperado=$(grep '^oficial ' "$aqui/HUELLAS" | cut -d' ' -f2)
obtenido=$(sha256sum "$oficial" | cut -d' ' -f1)
[ "$obtenido" = "$esperado" ] || {
  echo "el WAR de partida no es el oficial: $obtenido != $esperado" >&2
  exit 1
}

echo "· desplegando sus librerías para compilar"
unzip -q "$oficial" 'WEB-INF/lib/*' 'WEB-INF/classes/*' -d "$trabajo/war"

echo "· compilando AgentExplorer.java contra ellas"
ficheros=$(find "$trabajo/war/WEB-INF/lib" -name '*.jar' | tr '\n' ':')
javac -nowarn -encoding UTF-8 \
      -cp "$ficheros$trabajo/war/WEB-INF/classes" \
      -d "$trabajo/clases" "$aqui/AgentExplorer.java"

echo "· reescribiendo el WAR con las clases nuevas"
python3 "$aqui/parchea_war.py" "$oficial" "$salida" \
        "$trabajo/clases/org/netxms/nxmc/modules/agentmanagement/views"

esperada=$(grep '^parcheado ' "$aqui/HUELLAS" | cut -d' ' -f2)
conseguida=$(sha256sum "$salida" | cut -d' ' -f1)
if [ "$conseguida" = "$esperada" ]; then
  echo "· huella correcta: $conseguida"
else
  echo "· huella DISTINTA: $conseguida (se esperaba $esperada)" >&2
  echo "  si el cambio es querido, publica el WAR y actualiza HUELLAS y a_bootstrap" >&2
  exit 1
fi
