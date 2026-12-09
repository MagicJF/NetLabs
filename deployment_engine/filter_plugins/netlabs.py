# PROPÓSITO:   el puente entre Ansible y la capa pura. Un solo sitio donde el motor
#              expone lo calculado (plan, cuerpo de creación, llamadas REST) para que
#              las tareas no tengan lógica escondida en Jinja.
# INVARIANTES: ningún filtro habla con la red. Lo que hace es traducir datos.
# VER:         deployment_engine/tools/identity.py, deployment_engine/tools/converge.py

from __future__ import annotations

import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "tools"))

import barrido  # noqa: E402
import converge  # noqa: E402
import arranque  # noqa: E402
import fallos  # noqa: E402
import identity  # noqa: E402
import site_console  # noqa: E402


def netlabs_con_config(mundo: dict, configuraciones: dict) -> dict:
    """Pega a cada invitado los recursos ESCRITOS en su config.

    `configuraciones` viene de `tasks/guest_config.yml`: {vmid: {cores, memory(MB)}}. Un
    invitado sin config leído se queda con lo que dice el clúster, que para uno parado
    es lo mismo y para uno en marcha puede no serlo: por eso el plan prefiere
    `config_*` cuando está.
    """
    salida = dict(mundo)
    salida["invitados"] = []
    for invitado in mundo.get("invitados") or []:
        dato = (configuraciones or {}).get(str(invitado.get("vmid"))) or {}
        nuevo = dict(invitado)
        if dato:
            nuevo["config_cores"] = int(dato.get("cores") or invitado.get("cores") or 1)
            nuevo["config_memory"] = int(dato.get("memory") or 0)
            # Las tarjetas se leen del mismo config: sin ellas, un invitado que ya
            # existía conserva las de antes y la configuración nueva le habla a una
            # interfaz que no es la que cree. Sólo se pega lo que se leyó; un invitado
            # sin config no se inventa tarjetas.
            if "net" in dato:
                nuevo["config_interfaces"] = dato["net"]
        salida["invitados"].append(nuevo)
    return salida


def netlabs_puerta_de_gestion(management: dict) -> dict:
    """La dirección y la máscara que lleva el puente de gestión del sitio.

    La dirección es la DECLARADA en `management.gateway` —la misma que el plan da como
    puerta a cada invitado— y sólo la máscara se deriva del espacio. El API del
    hipervisor sí sabe ponerlas (`address`/`netmask` en `/nodes/<nodo>/network`, medido);
    lo que no sabe es el NAT, y eso vive en `instalacion/prepara-nodo.sh`.
    """
    return identity.puerta_de_gestion(management)


def netlabs_direcciones_vivas(invitados, espacio: str) -> list:
    """Las direcciones de gestión que hoy tienen los invitados del clúster.

    Sirve para distinguir un resto de un despliegue anterior —su dirección ya no la tiene
    nadie— de un equipo de otro laboratorio en marcha, que se llama igual y no se toca.

    Sólo se derivan las de los invitados que pueden tener dirección en este plano: el
    clúster puede tener máquinas que no son del motor (un `vmid` por encima de los que
    caben en el /16), y preguntarles la suya lanzaría y dejaría el laboratorio sin
    registrar por un invitado que no tiene nada que ver.
    """
    return [str(identity.derive_management(int(g["vmid"]), espacio))
            for g in invitados or []
            if g.get("vmid") and identity.cabe_management(int(g["vmid"]), espacio)]


def netlabs_ping_recibidos(respuesta) -> int:
    """Las respuestas que contó un `/tool/ping` de RouterOS, mirando toda su lista.

    El REST contesta una fila por paquete y el contador de recibidos vive en cada una: la
    primera fila todavía dice cero aunque los paquetes siguientes vuelvan, así que
    quedarse con ella paraba un laboratorio cuya salida funcionaba, con el mensaje de que
    no había vuelto ninguno. Se toma el mayor de todos los contadores —el último— y una
    respuesta sin filas, o el error con el que contesta el API, valen cero.
    """
    filas = respuesta if isinstance(respuesta, list) else []
    contadores = [int(fila["received"]) for fila in filas
                  if isinstance(fila, dict) and str(fila.get("received", "")).strip().isdigit()]
    return max(contadores, default=0)


def netlabs_tunel_de_la_consola(env: dict, secrets: dict) -> str:
    """El guion del túnel del invitado de gestión, tal y como se declara dentro.

    Es una sola definición (`site_console.contenido_de_tunel`): la consola lo escribe al
    abrir el camino la primera vez, y `site.yml` lo declara como fichero del invitado para
    dejarlo al día por el propio camino cuando ya está abierto. Sin dos plantillas, un
    cambio de destino no puede quedarse a medias entre las dos puertas.
    """
    return site_console.contenido_de_tunel(env, secrets)


def _world(resources, networks, pools):
    invitados = [
        {
            "vmid": int(item["vmid"]),
            "name": item.get("name"),
            "type": "lxc" if item.get("type") == "lxc" else "qemu",
            "pool": item.get("pool") or "",
            "status": item.get("status"),
            # Lo que el invitado tiene EN MARCHA. No es lo que hay escrito en su
            # config: a una máquina encendida se le cambia la memoria en el config y
            # sigue con la vieja hasta reiniciar. `netlabs_con_config` añade después los
            # valores escritos, que son los que compara el plan; esto queda de respaldo
            # para cuando el config no se pudo leer.
            "cores": item.get("maxcpu"),
            "memory_bytes": item.get("maxmem"),
            "node": item.get("node"),
        }
        for item in resources
        if item.get("type") in ("qemu", "lxc") and item.get("vmid") is not None
    ]
    bridges = [
        {
            "iface": item.get("iface"),
            "type": item.get("type"),
            "cidr": item.get("cidr"),
            # El puente de una salida lleva dirección y máscara —es la puerta que ve
            # el router desde su pata—: se conservan para que el plan pueda comprobar
            # que siguen siendo las suyas y reapuntarlas si el tramo cambió.
            "address": item.get("address"),
            "netmask": item.get("netmask"),
            "comments": item.get("comments") or "",
        }
        for item in networks
    ]
    return {
        "node": None,
        "used_vmids": sorted({g["vmid"] for g in invitados}),
        "invitados": invitados,
        "bridges": bridges,
        "pools": sorted(p.get("poolid") for p in pools if p.get("poolid")),
    }


def _create_body(node, env, pool, ssh_public_key=None):
    """El cuerpo de la API para hacer nacer un invitado, en un solo sitio.

    Se decide una vez y sólo al crear: el bus del disco, el agente y la consola
    serie no se cambian en caliente sin rehacer el invitado, así que fingir que se
    convergen sería mentir en el segundo `apply`.
    """
    body = {
        "vmid": node["vmid"],
        "cores": node["cores"],
        "memory": node["memory"],
        "description": node["description"],
        "pool": pool,
    }
    if node["guest"] == "lxc":
        body.update({
            "hostname": node["name"],
            "ostemplate": env["proxmox"]["template_lxc"],
            "rootfs": f"{env['proxmox']['storage_guests']}:{node['disk']}",
            "unprivileged": 1,
            "features": "nesting=1",
            "swap": 0,
            "cmode": "shell",
        })
        if ssh_public_key:
            body["ssh-public-keys"] = ssh_public_key
        for iface in node["interfaces"]:
            valor = f"name=eth{iface['index']},bridge={iface['bridge']},hwaddr={iface['mac']}"
            if iface.get("address"):
                valor += f",ip={iface['address']},gw={iface['gateway']}"
            else:
                valor += ",ip=dhcp"
            body[f"net{iface['index']}"] = valor
    else:
        body.update({
            "name": node["name"],
            "agent": 1,
            "serial0": "socket",
            "vga": "serial0",
            "ostype": "l26",
            "scsihw": "virtio-scsi-single",
            # El CHR no arranca con el disco en virtio-scsi (medido): SATA.
            "sata0": (f"{env['proxmox']['storage_guests']}:0,"
                      f"import-from={env['proxmox']['storage']}:import/{node['image']}"),
            "bootdisk": "sata0",
        })
        for iface in node["interfaces"]:
            valor = f"virtio={iface['mac']},bridge={iface['bridge']}"
            # Una boca sin cable nace con el enlace BAJADO. El puente ciego ya la separa
            # de las demás tarjetas, pero sin `link_down` el invitado la ve en marcha y
            # las bocas libres de dos equipos quedan unidas por un cable que nadie
            # declaró: la boca libre tiene que enseñarse caída, no sólo aislada.
            if iface.get("dummy"):
                valor += ",link_down=1"
            body[f"net{iface['index']}"] = valor
    return body


def _create_command(node, env):
    """El comando que ejecuta el arranque: la ruta del fichero, no su texto.

    Medido: el agente de un CHR ejecuta por RUTA. Un `command` con el script pegado
    no hace nada; el fichero escrito antes sí.
    """
    return f"/netlabs-boot-{node['vmid']}.rsc"


class FilterModule:
    def filters(self):
        return {
            "netlabs_world": _world,
            "netlabs_con_config": netlabs_con_config,
            # Un arranque que caduca no es un fallo si el invitado está en pie; y un
            # error de un paso con `no_log` se dice sin la credencial.
            "netlabs_arranque_veredicto": lambda dicho, estado, nombre, vmid, que="arrancar":
                arranque.veredicto(dicho, estado, nombre, vmid, que),
            # El tope del sondeo de un arranque se deriva del aparato: PVE cierra su
            # tarea mucho antes de que un aparato grande esté en pie.
            "netlabs_arranque_espera": lambda tarjetas, espera=2:
                arranque.espera_de_arranque(tarjetas, espera),
            "netlabs_saneado": lambda texto, secretos=None: fallos.saneado(texto, secretos),
            # El rescate de un bucle sabe qué elemento falló —operación, estado y
            # motivo—, no sólo que «alguno falló».
            "netlabs_resumen_de_fallos": lambda resultado, secretos=None, por_defecto="escritura":
                fallos.resumen_de_fallos(resultado, secretos, por_defecto),
            "netlabs_direcciones_vivas": netlabs_direcciones_vivas,
            # El contador de un `/tool/ping`: la lista trae una fila por paquete, y la
            # primera todavía no cuenta las respuestas de las siguientes.
            "netlabs_ping_recibidos": netlabs_ping_recibidos,
            "netlabs_puerta_de_gestion": netlabs_puerta_de_gestion,
            "netlabs_plan": lambda world, lab, env: identity.plan(world, lab, env),
            # La tabla del sitio: las rutas de todos los laboratorios que existen, sumadas
            # de uno en uno. Un reinicio del invitado de gestión se las lleva; `apply --site`
            # las repone sin tener que aplicar cada laboratorio a mano.
            "netlabs_rutas_suma": lambda acumulado, world, env, lab:
                identity.rutas_suma(acumulado, world, env, lab),
            # La misma puerta que abre `plan`, para los verbos que escriben o borran sin
            # pasar por él: `destroy` borra subredes por espacio de direcciones.
            "netlabs_validar_mundo": lambda world, lab, env: identity.validate_world(world, lab, env) or True,
            "netlabs_site": lambda world, env: identity.site(world, env),
            "netlabs_docs": lambda lab, env: identity.render_docs(lab, env),
            "netlabs_create_body": _create_body,
            "netlabs_bootstrap": lambda node, env, secret: converge.bootstrap_script(node, env, secret),
            "netlabs_bootstrap_path": lambda node: _create_command(node, None),
            "netlabs_ros_reads": lambda node: list(converge.ROS_READS),
            "netlabs_ros_clave": lambda node, secrets: converge.ros_clave(node, secrets),
            "netlabs_secreto": lambda secrets, nombre: converge.secreto(secrets, nombre),
            "netlabs_bocas_descolocadas": lambda node, interfaces=None: converge.bocas_descolocadas(node, interfaces),
            "netlabs_remedio_de_bocas": lambda bocas, recien_nacido=False, intentos=0, tope=3: converge.remedio_de_bocas(bocas, recien_nacido, intentos, tope),
            "netlabs_ros_ops": lambda node, current, secret, secrets=None, cidr=None, observabilidad=None, dns=None, registro=None: converge.ros_ops(node, current, secret, secrets, cidr, observabilidad, dns, registro),
            "netlabs_linux_ops": lambda node, current, credenciales=None: converge.linux_ops(node, current, credenciales),
            # Las recargas desprendidas de un nodo y el sondeo de su marca: el cliente que
            # las pidió vuelve antes de que terminen, así que hay que reentrar a esperarlas.
            "netlabs_recargas_desprendidas": lambda node: converge.recargas_desprendidas(node),
            "netlabs_espera_recarga_cmd": lambda recarga: converge.espera_recarga_cmd(recarga),
            "netlabs_linux_probe": lambda node: converge.linux_probe(node),
            "netlabs_linux_probe_cmd": lambda node: converge.linux_probe_cmd(node),
            "netlabs_linux_access_cmd": lambda publica, clave: converge.linux_access_cmd(publica, clave),
            "netlabs_linux_state": lambda text: converge.linux_state(text),
            "netlabs_rutas_ops": lambda actuales, deseadas, espacios: converge.rutas_ops(
                actuales, deseadas, espacios),
            "netlabs_cruce_cmd": lambda cruce: converge.cruce_cmd(cruce),
            "netlabs_tunnel_port": lambda vmid: identity.tunnel_port(int(vmid)),
            # El guion del túnel del invitado de gestión: la consola lo escribe al abrir
            # el camino la primera vez, y `site.yml` lo declara como fichero del invitado
            # para dejarlo al día por el propio camino cuando ya está abierto.
            "netlabs_tunel_de_la_consola": netlabs_tunel_de_la_consola,
            # La quinta vía: el registro de los equipos en lo que observa el sitio.
            "netlabs_netxms_login_cmd": lambda api: converge.netxms_login_cmd(api),
            "netlabs_netxms_login_cuerpo": lambda usuario, clave: converge.netxms_login_cuerpo(usuario, clave),
            "netlabs_netxms_censo_cmd": lambda api: converge.netxms_censo_cmd(api),
            "netlabs_netxms_censo_cuerpo": lambda api=None: converge.netxms_censo_cuerpo(),
            # La subred no nace del motor: la crea la vista. Se marca en cuanto aparece
            # y se retira por su marca o por el espacio de direcciones del laboratorio.
            "netlabs_netxms_subredes_cmd": lambda api: converge.netxms_subredes_cmd(api),
            "netlabs_netxms_subredes_cuerpo": lambda api=None: converge.netxms_subredes_cuerpo(),
            "netlabs_netxms_marca_cmd": lambda api, id_objeto: converge.netxms_marca_cmd(api, id_objeto),
            "netlabs_netxms_comentario_marcado": lambda actual, lab: converge.netxms_comentario_marcado(actual, lab),
            "netlabs_netxms_subredes_de": lambda objetos, espacios=None, lab="": converge.netxms_subredes_de(objetos, espacios, lab),
            "netlabs_netxms_subredes_con_fichas":
                lambda censo=None, fichas=None: converge.netxms_subredes_con_fichas(censo, fichas),
            "netlabs_netxms_subredes_ops": lambda objetos, espacios, lab, api: converge.netxms_subredes_ops(objetos, espacios, lab, api),
            "netlabs_netxms_subredes_borrar_ops": lambda objetos, espacios, lab, api: converge.netxms_subredes_borrar_ops(objetos, espacios, lab, api),
            "netlabs_netxms_vestigios": lambda fichas_nodos, subredes, mapa, lab, equipos=None, espacios=None: converge.netxms_vestigios(fichas_nodos, subredes, mapa, lab, equipos, espacios),
            "netlabs_netxms_fichas_cmd": lambda api: converge.netxms_fichas_cmd(api),
            "netlabs_netxms_fichas_cuerpo": lambda ids=None, api=None: converge.netxms_fichas_cuerpo(ids),
            "netlabs_netxms_fichas_tandas": lambda ids=None: converge.netxms_fichas_tandas(ids),
            "netlabs_netxms_ids": lambda nodes, encontrados: converge.netxms_ids(nodes, encontrados),
            # El barrido acotado del plano de gestión: qué direcciones pudo dar el sitio
            # y qué dice de ellas la vista. Sólo traduce; el sondeo lo hace la puerta.
            "netlabs_barrido_ids": lambda censo: barrido.ids_de(censo),
            "netlabs_barrido_vista": lambda fichas, espacio: barrido.vista_de(fichas, espacio),
            "netlabs_barrido_declarados": lambda plan, env: barrido.declarados_de(plan, env),
            # El tope de una tanda se acota con el reloj global que queda, y el sondeo
            # devuelve una línea por dirección visitada: lo que se miró, no lo que se quiso.
            "netlabs_barrido_tope": lambda direcciones, paralelo=barrido.PARALELO, restante=None:
                barrido.tope_de_tanda(len(direcciones or []), paralelo, restante),
            "netlabs_barrido_sondeos": lambda lineas: barrido.sondeos_de(lineas),
            # El agente de los nodos finales: el motor lo instala y espera con tope a que
            # la vista lo vea (ADR 0019, P2). El tope sale del intervalo de sondeo **leído
            # de la vista**, no de una cifra supuesta.
            "netlabs_netxms_agente_ops": lambda nodes, encontrados, detalles, api, intervalo:
                converge.netxms_agente_ops(nodes, encontrados, detalles, api, intervalo),
            # La huella del agente que la vista se quedó vieja: un invitado rehecho o un
            # agente reinstalado dejan el canal rechazado y el equipo en MAJOR, con la
            # ficha todavía diciendo que sí. El motor **fija** la huella a la del
            # certificado que lee del propio invitado por el camino autenticado —nunca la
            # borra, que sería dejar que la vista acepte al primero que se presente—.
            "netlabs_netxms_huella_nodos": lambda nodes, encontrados, detalles:
                converge.netxms_huella_nodos(nodes, encontrados, detalles),
            "netlabs_netxms_huella_cmd": lambda _=None: converge.netxms_huella_cmd(),
            "netlabs_netxms_huella_ops": lambda nodos, huellas: converge.netxms_huella_ops(
                nodos, huellas),
            "netlabs_netxms_agente_nodos": lambda nodes: converge.netxms_agente_nodos(nodes),
            "netlabs_netxms_sondeo_intervalo": lambda actuales: converge.netxms_sondeo_intervalo(actuales),
            "netlabs_netxms_ops": lambda nodes, encontrados, detalles, api, secrets=None,
                vivas=None, propias=None, observabilidad=None, rehechos=None, biblioteca=None:
                converge.netxms_ops(
                    nodes, encontrados, detalles, api, secrets, vivas=vivas, propias=propias,
                    observabilidad=observabilidad, rehechos=rehechos, biblioteca=biblioteca),
            "netlabs_netxms_biblioteca_cmd": lambda api: converge.netxms_biblioteca_cmd(api),
            "netlabs_netxms_biblioteca_poner_cmd": lambda api, guid="":
                converge.netxms_biblioteca_poner_cmd(api, guid),
            "netlabs_netxms_biblioteca_ops": lambda biblioteca, huella_remota=None:
                converge.netxms_biblioteca_ops(biblioteca, huella_remota),
            "netlabs_netxms_biblioteca_guid": lambda biblioteca:
                converge.netxms_biblioteca_guid(biblioteca),
            "netlabs_netxms_biblioteca_huella_cmd": lambda api, guid:
                converge.netxms_biblioteca_huella_cmd(api, guid),
            "netlabs_netxms_objeto_cmd": lambda api, id_objeto:
                converge.netxms_objeto_cmd(api, id_objeto),
            "netlabs_netxms_borrar_cmd": lambda api, id_objeto:
                converge.netxms_borrar_cmd(api, id_objeto),
            # La configuración del propio servicio: la escucha de registros se declara en el
            # entorno y el motor la deja puesta, reiniciando sólo si de verdad hace falta.
            "netlabs_netxms_configs_cmd": lambda api: converge.netxms_configs_cmd(api),
            # La vista se configura por su API: la plantilla del evento, el parser, la regla de
            # la política, el canal del bot y la acción que avisa. Cada pieza se compara con lo
            # que la vista tiene y sólo se escribe la diferencia (ADR 0064).
            "netlabs_netxms_leer_cmd": lambda api, ruta: converge.netxms_cmd(api, ruta, "GET"),
            "netlabs_netxms_avisos_ops": lambda plantillas, canales, acciones, parser,
                destinatario, token, api: converge.netxms_avisos_ops(
                    plantillas, canales, acciones, parser, destinatario, token, api),
            "netlabs_netxms_regla_ops": lambda cadena, plantillas, acciones, api:
                converge.netxms_regla_ops(cadena, plantillas, acciones, api),
            "netlabs_netxms_registro_puerto": lambda declarado:
                converge.netxms_registro_puerto(declarado),
            "netlabs_netxms_registro_ops": lambda declarado, actuales, api, escuchando=None:
                converge.netxms_registro_ops(declarado, actuales, api, escuchando),
            "netlabs_netxms_reinicio_cmd": lambda _=None: converge.netxms_reinicio_cmd(),
            "netlabs_netxms_puerto_api": lambda api: converge.netxms_puerto_api(api),
            "netlabs_netxms_espera_cmd": lambda puerto: converge.netxms_espera_cmd(puerto),
            # El mapa a medida: el del laboratorio, colocado como el plano.
            "netlabs_netxms_raices_cmd": lambda api: converge.netxms_raices_cmd(api),
            "netlabs_netxms_hijos_cmd": lambda api, id_objeto:
                converge.netxms_hijos_cmd(api, id_objeto),
            "netlabs_netxms_raiz_de_mapas": lambda raices: converge.netxms_raiz_de_mapas(raices),
            "netlabs_netxms_mapa_del_lab": lambda hijos, lab, nombre=None:
                converge.netxms_mapa_del_lab(hijos, lab, nombre),
            "netlabs_netxms_mapa_crear_cuerpo": lambda lab, raiz:
                converge.netxms_mapa_crear_cuerpo(lab, raiz),
            "netlabs_netxms_marca_de": lambda lab: converge.netxms_marca_de(lab),
            "netlabs_netxms_restos_de": lambda nodos, lab, equipos=None, espacios=None:
                converge.netxms_restos_de(nodos, lab, equipos, espacios),
            "netlabs_netxms_mapa_crear_cmd": lambda api: converge.netxms_mapa_crear_cmd(api),
            "netlabs_netxms_mapa_leer_cmd": lambda api, id_mapa:
                converge.netxms_mapa_leer_cmd(api, id_mapa),
            "netlabs_netxms_interfaces_cmd": lambda api: converge.netxms_interfaces_cmd(api),
            # Las bocas que el laboratorio declara cableadas y su estado esperado: la vista
            # lo aprende al descubrirlas, y en un despliegue las descubre a medio arrancar.
            "netlabs_netxms_bocas": lambda lab, nodes, censo, fichas=None, interfaces=None:
                converge.netxms_bocas_de(lab, nodes, censo, fichas, interfaces),
            # Las puntas cableadas que la vista aún no ha descubierto: se nombran para
            # esperarlas con tope en vez de perderlas sin decir nada.
            "netlabs_netxms_bocas_pendientes": lambda lab, nodes, censo, fichas=None, interfaces=None:
                converge.netxms_bocas_pendientes_de(lab, nodes, censo, fichas, interfaces),
            "netlabs_netxms_boca_espera_cmd": lambda api, ids: converge.netxms_boca_espera_cmd(api, ids),
            # El marcador limpio: las alarmas de los equipos del laboratorio, resueltas.
            "netlabs_netxms_alarmas_cmd": lambda api: converge.netxms_alarmas_cmd(api),
            "netlabs_netxms_alarmas_propias": lambda alarmas, ids:
                converge.netxms_alarmas_propias(alarmas, ids),
            "netlabs_netxms_propios": lambda nodes, censo:
                converge.netxms_propios_de(nodes, censo),
            "netlabs_netxms_alarma_resolver_cmd": lambda api, id_alarma:
                converge.netxms_alarma_resolver_cmd(api, id_alarma),
            "netlabs_netxms_interfaces_cuerpo": lambda api=None: converge.netxms_interfaces_cuerpo(),
            # La topología de capa 2: la vecindad que la vista descubre por el puente (FDB),
            # contrastada con los cables que declara el plano (ADR 0019, P1).
            "netlabs_observabilidad_contrasta_topologia": lambda observabilidad=None:
                converge.observabilidad_contrasta_topologia(observabilidad),
            "netlabs_netxms_interfaces_ids": lambda nodes, encontrados, fichas=None, interfaces=None:
                converge.netxms_interfaces_ids_de(nodes, encontrados, fichas, interfaces),
            "netlabs_netxms_topologia_contraste": lambda lab, nodes, encontrados, fichas=None,
                interfaces=None, detalles=None:
                converge.netxms_topologia_contraste(lab, nodes, encontrados, fichas,
                                                    interfaces, detalles),
            "netlabs_netxms_mapa_ops": lambda lab, nodes, encontrados, actual, api, id_mapa,
                fichas=None, interfaces=None, comentarios="", objeto=None,
                forzar=False: converge.netxms_mapa_ops(
                    lab, nodes, encontrados, actual, api, id_mapa, fichas, interfaces,
                    comentarios=comentarios, objeto=objeto, forzar=forzar),
        }
