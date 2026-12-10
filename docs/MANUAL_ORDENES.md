# Manual de órdenes del programa instalado

Para el operador y para la TI del cliente. Todo lo que se hace con el programa se hace desde la web; estas órdenes son para
comprobar la instalación, preparar el soporte, hacer copias y volver atrás. Se escriben en una ventana de órdenes (`cmd`) y están en
la carpeta del programa, por defecto `%LOCALAPPDATA%\Programs\ConverterSmartGrid`. Cada una responde a `--help`. Las órdenes
que se escriben al asistente de la web están al final, en «Órdenes del asistente».

Solo se describe lo que trae el programa instalado. Las herramientas de desarrollo y de construcción no se entregan.

## Abrir el programa

| Orden | Qué hace |
| --- | --- |
| `ConverterSmartGrid.cmd` | Lo que abre el acceso directo: arranca el servidor en una ventana negra y abre la web en `http://127.0.0.1:8765` |
| `csg.cmd web` | Lo mismo, desde una ventana de órdenes |

Al cerrar la ventana negra se cierra el programa.

## Comprobar la instalación

| Orden | Qué hace |
| --- | --- |
| `csg.cmd doctor` | Dice qué falta, qué función afecta y cómo arreglarlo: Python, librerías, la web, la carpeta de datos, DIgSILENT, el perfil, el complemento de IA, la GPU, Tesseract y Excel o WPS. `--json` da lo mismo en JSON |
| `csg.cmd version` | La versión instalada y sus notas |
| `csg.cmd validar-perfil` | Comprueba el perfil de empresa activo: qué falta y qué función afecta. Con `--ruta FICHERO`, uno antes de cargarlo |

## Soporte

| Orden | Qué hace |
| --- | --- |
| `csg.cmd soporte` | Deja en la carpeta de datos un `.zip` con el diagnóstico, las versiones y los registros anonimizados, sin redes, cargas ni informes. Dice lo que lleva en `LEAME.txt`; mírelo antes de enviarlo |

Los registros están en `runtime\registros\` de la carpeta de datos.

## Convertir sin la web

La web hace lo mismo con más ayuda; estas órdenes sirven para un lote desde un guion.

| Orden | Qué hace |
| --- | --- |
| `csg.cmd list --red RED.txt --loads CARGA.txt --equipment EQUIPO.txt` | Lista los alimentadores de la entrada y su inventario |
| `csg.cmd convert --red RED.txt --loads CARGA.txt --equipment EQUIPO.txt --all --out-dir SALIDA` | Convierte todos los alimentadores a DGS; `--workers 0` usa los procesos que convenga |

## Copias de los datos

Con el programa cerrado y sin trabajos en curso:

| Orden | Qué hace |
| --- | --- |
| `copia_datos.cmd crear --destino CARPETA` | Crea una copia `csg-copia-…` con su manifiesto y la huella de cada fichero |
| `copia_datos.cmd estado` | Cuándo fue la última copia |
| `copia_datos.cmd verificar --copia CARPETA` | Comprueba las huellas de una copia sin tocar nada |
| `copia_datos.cmd restaurar --copia CARPETA` | Restaura una copia; lo que hubiera se aparta, sin borrarlo |

## Volver a la versión anterior

| Orden | Qué hace |
| --- | --- |
| `volver_atras.cmd` | Vuelve a la versión anterior y a los datos de la copia que se hizo al actualizar; `--sin-restaurar` deja los datos de ahora |

## Órdenes del asistente

En la pestaña «Asistente» se escribe lo que se quiere hacer, en español corriente, y **Enviar**. El asistente muestra su plan:
la tarea que entendió, los datos que tomó y lo que falta. Las consultas se responden al momento; lo que escribe en DIgSILENT o en
disco espera **Confirmar y ejecutar**. **Rechazar** dice que no era eso; en «¿Otra tarea?» se escribe el nombre correcto de la
tabla (la primera columna) y **Corregir**. Todo se interpreta en este equipo. Es una función en beta: revise cada plan.

Los datos se nombran como en la web: el proyecto de DIgSILENT, los alimentadores (o «todos»), el sistema eléctrico, la SET, la
SED, el mes `AAAA-MM` o el año `AAAA` y la ruta de un fichero.

### Consultas: responden sin escribir nada

| Tarea | Qué hace | Ejemplo |
| --- | --- | --- |
| `estado` | Qué hay cargado en el espacio, sus trabajos y salidas | «qué hay cargado» |
| `proyectos` | Los proyectos de DIgSILENT que la web ya conoce | «qué proyectos hay en DIgSILENT» |
| `consultar_datos` | Alimentadores, SED, medidores, clientes fijos, máximas buscadas, años de medición, catálogo, variaciones y última calibración | «qué SED tiene el alimentador X» |
| `pregunta` | Cómo funciona el programa, con cita de la fuente | «¿cómo se calibra una barra sin medidor?» |
| `clasificar_informe` | A qué tipo de estudio corresponde un informe o un pedido | «qué tipo de estudio es …» |
| `no_disponible` | Por qué un estudio no está en esta versión (cortocircuito, protecciones, optimización no lineal…) | «corre el cortocircuito del proyecto P» |
| `resultados_pide` | Obras, prioridades y formatos del último PIDE | «qué obras propuso el PIDE» |
| `episodios` | Lo que guardó el gemelo digital, por clase y caso | «cuántos episodios tiene el gemelo» |
| `normativa_comprobar` | Comprueba la huella y la vigencia de las fuentes de la biblioteca normativa | «revisa la biblioteca normativa» |
| `buscar_internet` | Busca librerías o artículos, sin datos de la red; con la salida a internet apagada, no busca | «busca librerías de flujo de carga» |

### Trabajos que solo leen

| Tarea | Qué hace | Ejemplo |
| --- | --- | --- |
| `leer_proyectos` | Vuelve a leer de DIgSILENT la lista de proyectos | «actualiza la lista de proyectos» |
| `escanear` | Lee del proyecto generadores, bancos y lo cambiado a mano | «escanea X del proyecto P» |
| `verificar_convergencia` | Corre el flujo con lo activo, sin grabar | «¿converge el proyecto P?» |
| `buscar_maxima` | La máxima de alimentadores, de una SET o de un sistema | «búscame la máxima coincidente de X en 2026-07» |
| `cruzar_clientes` | Qué clientes quedan fijos en la máxima ya buscada | «cruza los clientes de X» |
| `evaluar_gemelo` | Cuánto se aparta el gemelo de DIgSILENT | «evalúa el gemelo» |
| `descargar_resultados` | Prepara el `.zip` de resultados o los entregables de un módulo | «pásame los resultados en zip» |
| `enviar_informe` | Prepara el correo de un informe; solo sale con su clic en «Confirmar y enviar» | «envía el informe por correo» |
| `publicar_nube` | Deja listo publicar una salida en la nube; se publica con su clic | «sube los resultados a Drive» |
| `compartir_nube` | Deja listo compartir lo publicado, solo lectura | «comparte el expediente publicado» |
| `importar_nube` | Abre el selector de la nube para traer un fichero | «trae un fichero de la nube» |
| `conectar_nube` | Deja listo conectar la cuenta; la contraseña se escribe en la página del proveedor | «conecta mi cuenta de Google» |

### Trabajos que escriben: piden confirmación

| Tarea | Qué hace | Ejemplo |
| --- | --- | --- |
| `cargar_fuente` | Carga la fuente asignada al espacio | «carga la fuente» |
| `asignar_entrada` | Pone un fichero de este equipo en una casilla de entrada | «asigna R a la casilla de la red» |
| `subir_fuente_empresa` | Sube un libro de la empresa (demanda, SICODI, interrupciones, catálogo…) a su año | «registra el libro de demanda R del 2025» |
| `convertir` | Convierte alimentadores a DGS, uno por fichero | «convierte X» |
| `unir` | Varios alimentadores en una red unida | «une X e Y» |
| `convertir_sistema` | Un DGS por sistema eléctrico | «convierte el sistema S» |
| `convertir_set` | Una SET sola, con sus alimentadores | «convierte la SET T» |
| `flujo` | Importa en DIgSILENT y corre el flujo | «corre el flujo de X» |
| `verificar_caso_base` | Verifica el «Caso base» frente al archivo original | «verifica el caso base de P» |
| `alimentadores_completo` | Alimentadores de punta a punta: convertir, importar y calibrar | «convierte y calibra X para 2026» |
| `set_completo` | Una SET de punta a punta, con la máxima de su barra | «calibra la SET T con 2026» |
| `sistema_completo` | Un sistema de punta a punta | «calibra el sistema S con 2026-07» |
| `proyecto_entero` | El proyecto entero de un sistema, etapa por etapa, con la lista a la vista | «proyecto entero de S para 2026» |
| `calibrar` | Calibra con la última máxima buscada | «ajusta P a su máxima» |
| `simular_calibracion` | La calibración sin aplicarla | «simula la calibración de P» |
| `recalibrar` | Recalibra un proyecto ya importado, sin reconvertir | «recalibra P con 2026» |
| `cargas_nuevas` | Integra las cargas nuevas de un Excel en «Con proyecto» | «integra las cargas nuevas de R en P X» |
| `carga_nueva_sola` | Conecta una sola carga nueva | «conecta la SED E en X de P» |
| `evaluar_carga_nueva` | Una carga nueva de una vez: diagnóstico, carga, informe y obras solo si hacen falta | «¿se puede conectar E en X de P?» |
| `obras_escalera` | La escalera de obras hasta dejar la red en norma | «escalera de obras de P X» |
| `optimizar_con_proyecto` | «Con proyecto» carga a carga, con SET nueva para las que no caben | «optimiza con proyecto de X en P» |
| `obras` | Aplica las obras pendientes del espacio | «aplica las obras de X del proyecto P» |
| `estudios` | Los estudios del catálogo en los casos del proyecto | «corre los estudios de X en P» |
| `transferencia` | Transferencia de carga entre dos alimentadores | «transfiere carga entre X e Y en P» |
| `informe_estudio` | Informe de estudio eléctrico | «genera el informe de estudio de X en P» |
| `informe_factibilidad` | Informe de factibilidad de una carga nueva | «informe de factibilidad de la SED E en X de P» |
| `leer_solicitud` | Lee los PDF del solicitante y propone sus datos | «lee los PDF del solicitante en R» |
| `pide` | El PIDE o el largo plazo: diagnóstico, obras y formatos | «haz el PIDE de P X» |
| `pit_diagnostico` | Diagnóstico del PIT de un área, año por año | «diagnóstico del PIT con R» |
| `pit_expediente` | Expediente del PIT de un área | «arma el expediente del PIT con R» |
| `vad_crear_estudio` | Crea el estudio de costos del VAD | «crea el estudio del VAD» |
| `vad_empresa_modelo` | Arma la empresa modelo del VAD | «arma la empresa modelo con R» |
| `vnr_estudio` | Estudio VNR por la Guía, con el SICODI | «calcula el VNR de la red» |
| `clientes_fijos_evolucion` | Evolución mes a mes de los clientes fijos | «evolución de los clientes fijos de X» |
| `plano_maniobra` | Abre o cierra una maniobra en una variación del plano y la estudia | «abre el seccionador de X en el plano» |
| `normativa_agregar` | Agrega una norma a la biblioteca del usuario | «agrega la norma R» |
| `normativa_regenerar` | Regenera un registro de la biblioteca desde su fuente oficial | «regenera la guía VNR» |
| `pronostico` | Pronóstico de demanda de cabecera o de clientes fijos; es un pronóstico, no una medición | «pronostica la cabecera de X con el libro R» |
| `gemelo_aprender` | Escenarios del gemelo en una copia del proyecto | «simula 20 escenarios de P X» |
| `gemelo_temporal` | El mes con las curvas de la última máxima | «reproduce el mes de X» |
| `gemelo_entrenar` | Remite a «Entrenar en Colab»: el oráculo no se entrena en este equipo | «reentrena el gemelo» |
| `entrenar_asistente` | Remite a «Entrenar en Colab»: el intérprete no se entrena en este equipo | «reentrena el asistente» |
| `benchmark_anonimo` | Un conjunto de referencia anonimizado de la red TXT cargada, en local | «genera el benchmark anonimizado» |
| `cancelar_trabajo` | Cancela los trabajos en curso, nombrándolos antes | «cancela lo que está corriendo» |
| `repetir_trabajo` | Repite el último trabajo que falló, con sus mismos datos | «repite el último trabajo que falló» |

## Instalar sin preguntas

La instalación silenciosa para la TI está en el manual de instalación, apartado «Instalación silenciosa, para la TI del cliente».
