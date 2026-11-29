# Consola de NetXMS 7.0.4, con el Agent Explorer arreglado

El error que esto quita es el del ADR 0029: al abrir el explorador de agentes de la consola
**web**, sale `Cannot load agent data: The parameter 'display' must not be null` y el árbol se
queda vacío. No es del laboratorio ni del agente —el agente contesta bien—, sino de
`AgentExplorer.java`, que pide la sesión dentro de un `Job` (hilo de trabajo) y en la consola
web `Registry.getSession()` la resuelve **por el `Display`** de RWT. Un hilo de trabajo no
tiene ninguno.

El ADR 0029 concluyó, con razón, que eso no se podía arreglar desde el motor: la única salida
era esperar al autor. El dueño pidió que se arreglara igualmente, y la adenda de ese ADR
recoge la decisión y su precio. Esto es lo que hay aquí.

## Qué hay en este directorio

- `AgentExplorer.java` — la fuente de `nxmc-7.0.4` con **un solo cambio de fondo** (y sus
  comentarios del porqué): la sesión se toma en el hilo de interfaz, antes de crear el `Job`,
  y se usa dentro. Es el patrón que el propio NetXMS ya emplea en `ObjectsPerspective`.
- `parchea_war.py` — reescribe el WAR sustituyendo **sólo** las tres clases que cambian
  (`AgentExplorer.class`, `$2` y `$4`, que son los dos `Job` anónimos). Todo lo demás se
  copia tal cual.
- `construye.sh` — la receta completa: comprobar el WAR oficial, compilar la fuente contra
  sus propias librerías, reescribir el WAR y **verificar la huella** del resultado.
- `HUELLAS` — la huella del WAR oficial, la del parcheado y la de las tres clases.

## Cómo se rehace

```sh
./construye.sh nxmc-7.0.4.war salida.war      # necesita javac 21, python3 y unzip
```

Si sale la huella de `HUELLAS`, el artefacto es el mismo que sirve el laboratorio.

## Cómo lo instala el laboratorio

`labs/a_bootstrap` declara la descarga del WAR **parcheado** —está publicado como adjunto de
la versión `nxmc-7.0.4-parche-1` de este repositorio— y comprueba su `sha256` antes de moverlo
a su sitio. No comprueba «si falta» sino «si no es el nuestro»: una consola ya desplegada con
el WAR oficial converge a la parcheada en el `apply` siguiente, y una que ya lo tiene no se
toca.

## El precio, dicho claro

Es un **parche binario de un artefacto ajeno**, y eso tiene consecuencias que conviene no
olvidar:

- **Está atado a la 7.0.4.** Al subir de versión de NetXMS hay que rehacerlo con su fuente y
  sus librerías, o retirarlo si el arreglo ya viene de origen.
- Si el proyecto publica su propio arreglo, este directorio y el adjunto sobran: se apunta
  `a_bootstrap` al WAR oficial nuevo, se borra esto y la adenda del ADR 0029 se cierra.
- El WAR se sirve desde este repositorio, no desde NetXMS: quien despliegue el laboratorio
  se fía de esta huella, no de la del fabricante. Por eso el WAR oficial se sigue verificando
  en `construye.sh` como paso previo, y la procedencia queda escrita aquí.
