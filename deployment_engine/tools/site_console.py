# PROPÓSITO:   abrir el camino la primera vez y refrescarlo después: entrar por la
#              consola de la API al invitado de gestión y dejarlo con un túnel inverso
#              hacia el nodo de control, como servicio que se levanta solo. Se vuelve a
#              usar para reescribir el guion cuando el entorno gana un puerto; el
#              invitado sólo reinicia el servicio si el guion cambió. Aquí vive también
#              el guion del túnel como función pura del entorno (`contenido_de_tunel`),
#              para que `apply --site` lo deje al día por el camino ya abierto sin
#              volver a la consola.
# INVARIANTES: la clave privada del túnel va en el script y no se imprime nunca.
#              El script se ejecuta en UNA línea (base64) para que la consola no tenga
#              que interpretar heredocs línea a línea.
#              No se instala nada que necesite red para llegar hasta aquí: el túnel es
#              lo primero que se abre.
# LÍMITES:     el invitado de gestión tiene que existir ya y su consola estar viva: aquí no
#              se crea —eso es `apply --site` y su site.yml—. Si el invitado no tiene salida
#              hacia el nodo de control, el túnel no sube y no hay nada que esta vía pueda
#              hacer; y sólo refresca el guion, no reinicia el servicio si no cambió.
# VER:         docs/decisiones/0002-arranque-del-servicio-de-gestion.md

from __future__ import annotations

import base64
import json
import pathlib
import shlex
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import console  # noqa: E402
import converge  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent

# La ruta la nombran las dos puertas: la consola la escribe y `site.yml` la declara
# como fichero del invitado. Una sola constante evita que el recibo de la recarga se
# calcule para una ruta y se escriba en otra.
TUNEL = "/etc/netlabs/tunnel.sh"


def contenido_de_tunel(env: dict, secrets: dict) -> str:
    """El `/etc/netlabs/tunnel.sh` declarado: los tres reenvíos del invitado de gestión.

    La consola web (el WAR) la sirve el conector HTTP de Tomcat, en el `8080` del
    invitado: en su `443` NO escucha nadie. Publicar el `443` dejaba el reenvío del
    nodo apuntando a un puerto muerto —el puerto escuchaba pero cada visita moría
    con «connection reset by peer»—. El destino es el puerto REAL de la consola;
    `local_web_port` sigue siendo el puerto que se publica en el nodo de control.
    El protocolo de la vista (NXCP) va en su propio `-R`: por aquí conecta el cliente
    de escritorio mientras el Agent Explorer de la consola web siga roto (ADR 0029).

    Es función pura del entorno: la usa la consola al abrir el camino la primera vez
    y `apply --site` para dejar al día un túnel que ya estaba abierto.
    """
    tunel = env["management"]["tunnel"]
    ssh_port = tunel["local_ssh_port"]
    web_port = tunel["local_web_port"]
    puerto_nxcp = tunel["local_nxcp_port"]
    destino = f"{secrets['pve_tunnel_usuario']}@{secrets['pve_tunnel_salida_host']}"
    # De fábrica el túnel escucha sólo en el `localhost` del nodo de control, que es lo
    # prudente. Un sitio que quiera publicar esos puertos a una máquina de su red —un
    # proxy que pone el nombre— declara `bind: <su dirección>` y el reenvío escucha ahí;
    # eso exige `GatewayPorts clientspecified` en el sshd que recibe el túnel, y por eso
    # NO es lo de fábrica.
    enlace = str(tunel.get("bind") or "").strip()
    def publicar(puerto: int) -> str:
        return f"{enlace}:{puerto}" if enlace else str(puerto)
    return f"""#!/bin/sh
exec ssh -N -T -i /root/.ssh/netlabs_tunnel \\
  -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \\
  -o ExitOnForwardFailure=yes -o ServerAliveInterval=20 -o ServerAliveCountMax=3 \\
  -o TCPKeepAlive=yes \\
  -R {publicar(ssh_port)}:localhost:22 -R {publicar(web_port)}:localhost:8080 \\
  -R {publicar(puerto_nxcp)}:localhost:4701 \\
  -p {secrets['pve_tunnel_salida_puerto']} {destino}
"""


def script(env: dict, secrets: dict, clave_privada: str) -> str:
    """El guion que la consola escribe en el invitado la PRIMERA vez.

    Deja la clave del túnel, la autoriza para su propio `sshd`, escribe su guion como
    servicio y lo levanta. Se ejecuta cuando el camino aún no está abierto; después no
    se vuelve a la consola: el guion se deja al día por el propio camino. Si se repite,
    escribe el guion junto al que corre y sólo reinicia el servicio si cambió, y cuando
    el servicio quedó en pie deja la marca de la recarga: sin ella, la pasada siguiente
    vería el fichero al día y la recarga sin cumplir, y cortaría un túnel sano.
    """
    contenido = contenido_de_tunel(env, secrets)
    # El recibo de la recarga se pide a quien lo define (`converge`): el sondeo del
    # interior compara esta misma ruta y esta misma huella. Escribirlo aquí a mano
    # sería una segunda definición del formato, y la primera que se desviara dejaría
    # el túnel reiniciándose en cada pasada.
    marca = shlex.quote(converge._marca_recarga(TUNEL))
    huella = shlex.quote(converge._sha256(contenido))
    return f"""mkdir -p /root/.ssh /etc/netlabs
cat > /root/.ssh/netlabs_tunnel <<'NETLABSKEY'
{clave_privada.rstrip()}
NETLABSKEY
chmod 700 /root/.ssh
chmod 600 /root/.ssh/netlabs_tunnel
ssh-keygen -y -f /root/.ssh/netlabs_tunnel > /root/.ssh/netlabs_tunnel.pub
chmod 644 /root/.ssh/netlabs_tunnel.pub
if ! grep -q '^netlabs-tunnel' /root/.ssh/authorized_keys 2>/dev/null; then
  cat /root/.ssh/netlabs_tunnel.pub | sed 's/^/netlabs-tunnel /' >> /root/.ssh/authorized_keys || true
fi
cat > {TUNEL}.nuevo <<'NETLABSSH'
{contenido}NETLABSSH
chmod 755 {TUNEL}.nuevo
# El guion se reescribe en cada `apply --site`, pero el servicio no se reinicia si
# no cambió: al añadir un puerto al entorno (el 4701 de NXCP, por ejemplo), el
# invitado tiene que enterarse; al repetir el mismo entorno, el túnel no se corta.
cambiado=0
if ! cmp -s {TUNEL}.nuevo {TUNEL}; then
  mv {TUNEL}.nuevo {TUNEL}
  cambiado=1
else
  rm -f {TUNEL}.nuevo
fi
cat > /etc/systemd/system/netlabs-tunnel.service.nuevo <<'NETLABSUNIT'
[Unit]
Description=netlabs: camino hacia el nodo de control
After=network-online.target
Wants=network-online.target
[Service]
ExecStart=/etc/netlabs/tunnel.sh
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
NETLABSUNIT
if ! cmp -s /etc/systemd/system/netlabs-tunnel.service.nuevo /etc/systemd/system/netlabs-tunnel.service; then
  mv /etc/systemd/system/netlabs-tunnel.service.nuevo /etc/systemd/system/netlabs-tunnel.service
  cambiado=1
else
  rm -f /etc/systemd/system/netlabs-tunnel.service.nuevo
fi
systemctl daemon-reload
systemctl enable netlabs-tunnel >/dev/null 2>&1
if [ "$cambiado" = 1 ] || ! systemctl is-active --quiet netlabs-tunnel; then
  systemctl restart netlabs-tunnel
fi
# Se sondea la unidad, no se duerme a ciegas: el arranque de un servicio que se cae
# en bucle también contesta «active» un instante, así que se le da un tope y se
# repite la pregunta; agotado el tope, es un fallo.
for i in 1 2 3 4 5 6 7 8 9 10; do
  systemctl is-active --quiet netlabs-tunnel && break
  sleep 1
done
if ! systemctl is-active --quiet netlabs-tunnel; then
  echo "netlabs: el túnel no quedó en pie; el servicio netlabs-tunnel no está activo" >&2
  exit 1
fi
# La marca es el único recibo de que la unidad ya corre con el guion declarado. Sin
# ella, el `apply --site` siguiente vería el fichero al día y la recarga sin cumplir,
# y reiniciaría —cortando el acceso— un túnel que esta misma pasada acaba de dejar
# bien (AGENTS.md §5: la segunda pasada no escribe nada). Se escribe aquí, y sólo
# aquí: detrás de la comprobación de que el servicio quedó activo, para no dar por
# cumplido un reinicio que falló.
install -d "$(dirname {marca})"
printf '%s' {huella} > {marca}
echo NETLABS-TUNEL-LISTO
"""


def main(sitio_json: str, sitio_dir: str | None = None) -> int:
    # El sitio puede no ser el del repositorio: `./netlabs --sitio <carpeta>` despliega
    # contra otro hipervisor y esta puerta tiene que escribir en SU invitado el túnel
    # hacia SU nodo de control. Leyendo siempre el `netlabs.yml` del repositorio, un
    # sitio apuntaba a otro y la consola abría el túnel del que no era —sin decirlo—.
    base = pathlib.Path(sitio_dir).expanduser() if sitio_dir else RAIZ
    env = __import__("yaml").safe_load((base / "netlabs.yml").read_text())
    secrets = __import__("yaml").safe_load((base / "secrets.yml").read_text())
    sitio = json.loads(pathlib.Path(sitio_json).read_text())
    clave = pathlib.Path(env["management"]["tunnel"]["key"]).expanduser().read_text()
    apis = console.Apis(
        secrets["pve_nodo"], secrets["pve_puerto"], secrets["pve_nombre_nodo"],
        secrets["pve_token_id"], secrets["pve_token_secreto"],
    )
    orden = "echo " + base64.b64encode(script(env, secrets, clave).encode()).decode() + " | base64 -d | sh"
    salida = console.run(apis, int(sitio["vmid"]), [orden], timeout=180)
    print(salida[-1200:])
    return 0 if "NETLABS-TUNEL-LISTO" in salida else 1


if __name__ == "__main__":
    # El segundo argumento es la carpeta del sitio: sin pasarla, esta puerta leía
    # siempre el `netlabs.yml` del repositorio y abría el túnel del sitio equivocado.
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
