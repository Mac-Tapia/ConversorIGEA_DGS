# Spec 113 — Entrenamiento remoto en Colab con evaluación local

Estado: aprobada (2026-12-09: RF-173 a RF-175, «Abrir en Colab» sube de una vez todo lo recomendado y nada más, T57; RF-165 a RF-172, un solo botón «Abrir en Colab», el orden de dependencias en el cuaderno y el panel sin releer lo que no cambió, T56; 2026-12-08: RF-133 a RF-136, el dataset regulatorio en los paquetes, T42, y RF-137, las órdenes de las obras con todo su paquete, T43; RF-129 a RF-132, un solo botón que sube el paquete con su cuaderno y abre Colab, T40; 2026-12-07: RF-118 a RF-128, el paquete del MADRL con la huella de las reglas, el corpus de sistemas y empresas y lo del PIDE, T36 a T39; 2026-12-06: RF-94 a RF-116, cuándo se reentrena y solo en la H100, y la auditoría del ciclo, T34) · Fecha: 2026-11-26 · Origen: orden del usuario del 2026-11-26 («crear un notebook […] clonar este
proyecto […] con el mismo nombre del proyecto […] entrenar desde VS Code con la extensión de Colab […] con todos los
datasets reales […] y regresar el modelo para que se integre en su operación»).

## Contexto y objetivo

Los modelos del conversor se entrenan hoy en la GPU del equipo (RTX 4060, 8 GB) y compiten por la RAM con la web y
DIgSILENT. Colab Pro da más GPU y CPU. El objetivo es un circuito único: los datasets se preparan en local, el
entrenamiento corre en Colab desde un cuaderno del propio proyecto y el candidato vuelve al equipo, donde lo examinan las
puertas de siempre frente a los conjuntos sellados, que nunca salen. Vale para todo lo que aprende el conversor:
asistente (intérprete y redacción PIDE, destilación maestro → alumno), RAG, oráculo PINN y gemelo GRU, pronóstico
(transformers de series y boosting), MADRL/MASAC (spec 114) y la búsqueda de hiperparámetros.

## Usuarios / actores

El operador desde la web o desde VS Code con la extensión de Colab; Colab Pro; Google Drive del operador; las puertas de
modelos (043, 047, 070, 071, 089).

## Requisitos funcionales (EARS)

- RF-1: EL SISTEMA tendrá el cuaderno `notebooks/ConverterSmartGrid.ipynb` en el repositorio, sin celdas ejecutadas, sin
  datos y sin credenciales; una prueba impedirá integrarlo con salidas.
- RF-2: CUANDO el cuaderno arranque, clonará el repositorio y la revisión que lleva escritos el manifiesto de su
  paquete (el repositorio, del remoto `origin` del clon que lo preparó) y comprobará que es esa; con el repositorio privado, el token se leerá de los secretos de Colab, nunca del cuaderno.
- RF-3: EL SISTEMA instalará en Colab las versiones fijadas del proyecto (con su huella) y lo dirá si alguna falta.
- RF-4: CUANDO el operador pulse «Entrenar en Colab» en la web, EL SISTEMA comprobará que el árbol no tiene cambios sin
  commit (si los tiene, avisará: Colab no los vería), preparará los datasets elegidos con su manifiesto (huellas, origen,
  revisión, qué contiene), le dirá qué sube y a dónde, y solo con su confirmación los dejará en una carpeta privada de su
  Google Drive (spec 109); luego abrirá Colab con el cuaderno de esa revisión.
- RF-5: EL SISTEMA anonimizará cada dataset según su tipo antes de subirlo (nombres de clientes, SED y empresas, como la
  072:RF-49) salvo lo que el modelo necesite tal cual (la red y las curvas), y lo dirá en el manifiesto.
- RF-6: EL SISTEMA no subirá nunca los conjuntos sellados de evaluación ni los datos crudos de la distribuidora (TXT, MDB,
  `.bak`, libros); una prueba lo comprobará sobre el manifiesto.
- RF-7: CUANDO el cuaderno entrene, EL SISTEMA guardará puntos de control en Drive y retomará desde el último si Colab
  corta la sesión.
- RF-8: DONDE la familia lo admita, EL SISTEMA buscará hiperparámetros con un presupuesto fijo (Optuna) y registrará
  todas las pruebas, no solo la ganadora.
- RF-9: AL terminar, EL SISTEMA dejará en Drive cada candidato con su manifiesto: revisión, huellas de los datasets,
  semilla, entorno (versiones y GPU), hiperparámetros y métricas de entrenamiento.
- RF-10: CUANDO el operador pulse «Traer los candidatos de Colab» (o lo pida desde VS Code), EL SISTEMA los descargará,
  comprobará sus huellas, su revisión y las de sus datasets, y rechazará con su motivo el que no cuadre.
- RF-11: EL SISTEMA registrará el candidato sin activarlo y lo pasará por las puertas locales de su familia frente a los
  conjuntos sellados; solo si las pasa moverá el puntero del modelo en uso, de forma atómica, conservando el anterior
  para volver atrás (043, 071).
- RF-12: SI un candidato no pasa, ENTONCES EL SISTEMA dejará su diagnóstico (por qué no pasó y qué cambiar en la
  siguiente corrida) y el modelo en uso no cambiará.
- RF-13: CUANDO haya datos nuevos suficientes para una familia (aprendizaje continuo, 050), EL SISTEMA lo avisará en la
  web y propondrá reentrenarla por este circuito.
- RF-14: EL SISTEMA permitirá ejecutar el mismo cuaderno desde VS Code con un núcleo de Colab, con el mismo resultado que
  abierto desde la web.
- RF-15: EL SISTEMA podrá preparar como datasets los paquetes VNR-GIS públicos de las distribuidoras (080), cada red en
  su entorno, sin mezclar fuentes ni empresas.

- RF-16: Colab será siempre una opción y nunca una condición, como ordenó el usuario el 2026-11-26 («todo lo que se
  está haciendo para Google Colab debe ser una opción, que no limite ni impida el entrenamiento local»): EL SISTEMA
  ofrecerá entrenar «En este equipo» o «En Colab Pro» con el mismo dataset y la misma orden de `tools/`; lo entrenado en
  Colab pasará por las mismas puertas locales que lo entrenado aquí; y sin carpeta de Drive ni cuaderno, el entrenamiento
  y la evaluación locales funcionarán igual, sin error ni aviso que los bloquee. Aclaración (usuario, 2026-12-06): «En
  este equipo» queda solo como orden explícita del operador; nada automático entrena en el equipo (RF-94).
- RF-17: (usuario, 2026-11-27: «debe haber un vínculo directo a Colab desde el notebook») EL cuaderno llevará al
  principio un enlace «Abrir en Colab» al cuaderno de la rama principal en GitHub; la revisión con la que entrena
  sigue siendo la de su paquete (RF-2).
- RF-18: (orden del usuario del 2026-11-27: las corridas largas del intérprete, 069 T7 y 070 T28, deben poder ir a
  Colab) CUANDO el operador prepare el intérprete de órdenes para Colab, EL SISTEMA construirá en el equipo el mismo
  corpus de la vía integral y sacará de él solo las particiones de entrenamiento y selección, con los proyectos, SED,
  SET, casos, estudios y rutas cambiados por un seudónimo estable de la misma forma (con una sal que no sale del
  equipo), el texto libre por `sin_nombres` (072:RF-49), los datos de cada frase en su sitio y la huella del corpus
  completo en su manifiesto; la calibración, la prueba (selladas y órdenes humanas) y los mensajes reservados se
  quedarán en el equipo.
- RF-19: CUANDO Colab entrene el intérprete, EL SISTEMA entrenará y elegirá el candidato por la selección con el mismo
  código que en el equipo, sin calibrar, medir pruebas, registrar ni poner nada en uso, bajará el codificador con su
  revisión fija si falta en la caché, y rechazará antes de entrenar un corpus que traiga otra partición.
- RF-20: CUANDO se examine en el equipo un candidato del intérprete traído de Colab, EL SISTEMA lo calibrará, lo medirá
  y lo registrará con el corpus completo del que salió su paquete y con las mismas puertas que uno entrenado aquí, y solo
  lo pondrá en uso si las pasa; SI el corpus dado no es aquel, ENTONCES lo rechazará con su motivo.
- RF-21: (excepción a RF-6; usuario, 2026-11-27: «sí, autorizo que salgan anonimizadas a Colab», sobre la validación
  cruzada de la 070 T28) DONDE el operador pida la validación cruzada del intérprete (075:RF-35) en Colab, EL SISTEMA
  sacará en el paquete, además de lo de RF-18, solo las órdenes humanas confirmadas que usa esa validación, con los
  mismos seudónimos estables de RF-18 (la sal no sale) y con lo que entrena de cada una ya decidido en el equipo frente
  a lo que mide (075:RF-28), de modo que ningún texto de las pruebas selladas, de la calibración ni de los mensajes
  reservados salga; Colab hará las vueltas y el modelo final con la misma orden que en el equipo, y la puerta final
  seguirá en el equipo con lo sellado, leyendo la medida fuera de grupo de Colab con los valores reales.
- RF-22: (revisión del paquete del intérprete con el usuario, 2026-11-28) EL SISTEMA ocultará en todo lo que sale a
  Colab el nombre de un lugar que sigue a su clase (fundo, hacienda, predio, caserío, centro poblado, urbanización,
  asentamiento, anexo, calle, jirón, avenida, pasaje, comunidad, parcela, lote…), con sus artículos y enlaces, hasta una
  palabra de enlace, una cifra o un nombre de la red, y conservará la clase («fundo ‹lugar›»). (Una orden confirmada real
  decía «…para 800 kW en el fundo Santa Rosa» y salía entera: el catálogo solo conoce los nombres de la red.)
- RF-23: (revisión del paquete de MADRL con el usuario, 2026-11-28) EL SISTEMA sacará a Colab el grafo de una red
  con cada ruta de objeto de DIgSILENT cambiada por un seudónimo estable de su misma clase, con la sal de RF-18, y con su
  topología y sus valores eléctricos tal cual. (El grafo de LL203 llevaba la estructura del proyecto, los códigos de SED y
  el nombre de un cliente en una barra; el modelo aprende de la red, no de los nombres.)
- Aclaración de RF-6 (2026-11-28): los nombres de los libros de la distribuidora tampoco salen dentro de los metadatos
  de cada serie ni en la lista de lo apartado del dataset del pronóstico, y el dataset que sale se sigue abriendo con su
  huella (antes se quitaba la lista de libros entera y la lectura del dataset en Colab la pedía).

### Desde la web, sin rutas (orden del usuario del 2026-11-28)

El usuario, al ver el panel que pedía escribir la familia y la ruta de un dataset, y el cuaderno que pedía elegir la GPU
y escribir el paquete: «debería ya estar listo y deberían ya servir esos botones para escoger y ejecutar desde ahí».

- RF-24: EL panel «Entrenar en Colab Pro» de la web mostrará una fila por cada familia que entrena en Colab, con el
  dataset que el sistema resuelve desde lo que ya tiene el equipo, sin pedir al operador ninguna ruta.
- RF-25: EL SISTEMA resolverá el dataset del intérprete de órdenes desde el almacén del asistente y el vocabulario del
  espacio, con la preparación de RF-18 y, en su familia con validación cruzada, la de RF-21.
- RF-26: EL SISTEMA resolverá el dataset de la política MADRL de obras desde la red que el gemelo capturó del proyecto que
  el operador elija en una lista de los proyectos con red en el búfer de episodios.
- RF-27: EL SISTEMA resolverá el dataset del pronóstico desde la medición de cabecera y la tabla de medidores cargadas en
  el espacio, solo con las curvas de cabecera.
- RF-28: SI una familia no tiene de dónde resolver su dataset, ENTONCES su fila dirá qué falta y su botón de preparar
  quedará desactivado.
- RF-29: CUANDO el operador pulse «Preparar y subir a Drive» en una fila, EL SISTEMA tomará ese clic como la confirmación
  de un solo uso de RF-4 y preparará el dataset y su paquete en un trabajo en segundo plano, con su avance en el Registro.
- RF-30: CUANDO termine ese trabajo, EL SISTEMA dirá en la fila el nombre del paquete, cuántos ficheros lleva y qué se
  anonimizó.
- RF-31: EL SISTEMA dará en cada fila, antes de subir y sin subir nada, la previa corta de qué sale y qué no sale del
  equipo.
- RF-32: EL panel tendrá «Abrir Colab», que abre el cuaderno en la revisión de este equipo cuando está en GitHub (si no,
  dice que falta subirla), y conservará «Traer los candidatos».
- RF-33: EL cuaderno pedirá a Colab, al abrirse, una GPU H100 con RAM alta, y cada tarea de entrenamiento (RF-91) dirá la
  H100. Usuario, 2026-12-06: «todos deberían lanzarse en H100»; hasta entonces pedía la A100.
- RF-34: SI `PAQUETE` queda vacío, ENTONCES el cuaderno entrenará uno tras otro, en la misma ejecución, todos los
  paquetes de Drive que aún tengan una semilla sin candidato, cada uno con el código de la revisión de su paquete; con
  `PAQUETE` escrito, solo ese, como hasta ahora.

### Estudio completo de cada corrida (orden del usuario del 2026-11-28)

El usuario: «en el cuaderno deben estar todos los modelos de pronósticos, las pruebas estadísticas descriptivas e
inferenciales, todas las métricas, gráficas, el benchmark y todo lo necesario para precisión, y las pruebas comerciales
y validaciones».

- RF-35: CUANDO el cuaderno termine su cola, EL SISTEMA dejará en Drive, junto a los candidatos, `informe_colab.json`
  con las cifras del estudio e `informe_colab.html` con esas cifras y sus gráficas, con la revisión del código que lo
  calculó y solo los candidatos de los paquetes de esa cola.
- RF-36: EL SISTEMA calculará el estudio con el mismo módulo del proyecto en Colab y en el equipo, y el equipo podrá
  recalcularlo con los candidatos traídos y sus paquetes, con las mismas cifras para la misma semilla.
- RF-37: EL estudio dará de cada dataset su estadística descriptiva: tamaño, particiones, reparto por clase o por serie,
  faltantes y atípicos (más de 1,5 rangos intercuartílicos fuera de los cuartiles) de cada campo numérico, sin repetir
  ningún texto del corpus; y de las series, su estacionalidad (autocorrelación a 1 día y a 7 días).
- RF-38: EL estudio del pronóstico tomará del informe de la competición de la 089 cada modelo, el conjunto, los perfiles
  y el ingenuo estacional, con todas las medidas de 089:RF-120 y los tiempos de 089:RF-121, sin volver a calcularlas.
- RF-39: EL estudio del pronóstico dará el intervalo al 95 % de MAE, RMSE, WAPE, sMAPE, sesgo, R² y mejora sobre el
  perfil de cada método por bootstrap que remuestrea series enteras, con una semilla fija.
- RF-40: EL estudio del pronóstico contrastará con Diebold–Mariano (corrección de Harvey, Leybourne y Newbold, h = 7
  días) sobre el error absoluto diario cada modelo frente al perfil elegido y frente al ingenuo estacional, y cada par
  de modelos, con los valores p ajustados por Holm.
- RF-41: EL estudio del intérprete dará sobre la selección la exactitud con su intervalo de Wilson, la precisión, la
  exhaustividad y el F1 de cada clase con el macro-F1, la matriz de confusión, la abstención (clase «ninguna» y órdenes
  que se traga) y la calibración (error de calibración esperado en diez tramos, Brier y curva de fiabilidad).
- RF-42: EL estudio del intérprete contrastará con McNemar exacto el candidato elegido con cada otro candidato sobre las
  mismas filas, con Holm.
- RF-43: EL estudio de obras (MADRL y MASAC) dará de cada control (el aprendido, la escalera, NSGA-II y, si están, la
  PPO de la 074 y el azar) si queda en norma, su costo de obras, su tensión mínima, su retorno y la curva de aprendizaje
  del aprendido; y entre semillas, la media de su costo con su intervalo y Wilcoxon frente a NSGA-II.
- RF-44: EL estudio de la PINN dará los errores de tensión y de residuo frente a DIgSILENT, en conjunto y por familia,
  frente a la física y al modelo en uso, como los da su puerta; el del QLoRA, su curva de pérdida por época.
- RF-45: EL estudio tendrá en PNG, según lo que deje cada familia, las curvas de aprendizaje, los residuos, lo predicho
  frente a lo real, las comparativas entre modelos y las matrices de confusión; SI falta matplotlib, ENTONCES dejará las
  cifras sin gráficas y lo dirá en el informe.
- RF-46: EL estudio tendrá por familia una tabla única de benchmark con cada candidato frente a sus referencias y, DONDE
  el paquete traiga el modelo en uso (`en_uso.json` en su carpeta `datos`), frente a él; si no lo trae, lo dirá.
- RF-47: EL estudio dará por candidato un veredicto de uso comercial con las puertas que el equipo exige a su familia
  (precisión mínima, significancia frente a la línea base, robustez entre semillas: todas pasan) y dirá cuáles solo se
  pueden medir en el equipo.
- RF-48: EL veredicto del estudio será informativo: no activará ni moverá nada, y la puerta que activa seguirá en el
  equipo (RF-11).
- RF-49: EL cuaderno tendrá una celda final que calcula el estudio de la corrida con ese módulo y lo muestra.
- RF-50: CUANDO Colab entrene el intérprete, EL SISTEMA dejará de cada candidato lo que predijo en cada fila de la
  selección (identificador, tarea real, tarea predicha y confianza), sin el texto; y el entrenamiento de MADRL dejará en
  su resultado la curva de aprendizaje que ya calcula.
### Sin rutas del equipo (implementador, 2026-11-28)

El corpus de redacción sellado sale byte a byte (RF-5) y cada ejemplo llevaba la ruta absoluta de los fragmentos de los
que salió: el nombre de la empresa de referencia y la estructura de carpetas del equipo habrían salido con él.

- RF-51: EL SISTEMA no sacará nunca la procedencia local de un corpus sellado (`.procedencia_local.json`, 072:RF-70): el
  paquete la deja fuera y su manifiesto lo dice.
- RF-52: SI un corpus de redacción sellado lleva rutas del equipo (sellado antes de 072:RF-69), ENTONCES EL SISTEMA no lo
  empaquetará y dirá que hay que volver a sellarlo; no lo limpia, porque cambiar sus fuentes cambiaría la huella de cada
  ejemplo y la del corpus.

### El corpus de redacción entrena en Colab (coordinador, 2026-11-28)

El sellado entero no puede salir: lleva la prueba y la calibración (RF-6) y la custodia de sus fragmentos, que solo
existe en el equipo. Como el intérprete (RF-18 a RF-20), sale una exportación con lo que entrena.

- RF-53: CUANDO se prepare para Colab un corpus de redacción sellado, EL SISTEMA dejará en una carpeta nueva solo sus
  particiones de entrenamiento y selección, con un manifiesto propio que lleva la huella de cada fichero y de sus
  ejemplos, la del sellado del que salen y su prompt, sin rutas, sin la procedencia local y sin el corpus de auditoría.
- RF-54: EL SISTEMA dejará en cada ejemplo exportado solo la instrucción, la respuesta, su uso, su partición, su grupo,
  el identificador del ejemplo sellado y el origen de su revisión, sin el nombre del revisor ni la fuente.
- RF-55: CUANDO `tools/asistente_qlora.py entrenar` reciba esa exportación, EL SISTEMA la auditará por sus huellas y
  su anonimato y entrenará sin pedir la custodia de los fragmentos.
- RF-56: CUANDO la puerta local examine un candidato de redacción, EL SISTEMA comprobará la custodia del sellado,
  examinará con su selección y su prueba, y SI el candidato no se entrenó con ese sellado ni con la exportación para
  Colab que sale de él, ENTONCES no lo examinará.
- RF-57: EL panel preparará el paquete del asistente de redacción desde la exportación para Colab del último corpus
  sellado, y no desde el sellado.

### Un solo entrenamiento completo (orden del usuario del 2026-11-28)

El usuario: «todo lo referido al entrenamiento será cerrado con entrenamiento con Colab» y «el entrenamiento tiene que ser
uno solo completo».

- RF-58: EL SISTEMA ofrecerá en Colab cada familia que aprende el conversor, de modo que una sola ejecución del cuaderno
  con `PAQUETE` vacío (RF-34) entrene todos sus paquetes; la GRU temporal del gemelo queda fuera porque lee los libros de
  medición, que no salen (RF-6), y porque la GRU ya compite en Colab dentro del pronóstico de demanda.
- RF-59: CUANDO el operador prepare el oráculo PINN para Colab, EL SISTEMA sacará del búfer del gemelo solo los
  episodios de entrenamiento, validación y calibración del reparto de custodia de siempre, con cada ruta de objeto de sus
  grafos y de sus tensiones cambiada por el seudónimo de RF-23 y su familia por un seudónimo; la prueba, el proyecto, la
  sal y el reparto completo se quedarán en el equipo.
- RF-60: CUANDO Colab entrene la PINN, EL SISTEMA ajustará sus miembros con el mismo código que en el equipo y dejará el
  candidato en la carpeta de salida, sin medir ninguna prueba, sin registrarlo y sin promover nada; SI el paquete trae una
  partición de prueba, ENTONCES lo rechazará antes de entrenar.
- RF-61: CUANDO se examine en el equipo una PINN traída de Colab, EL SISTEMA la pasará por las mismas puertas que una
  entrenada aquí, con la prueba del búfer local, y solo la promoverá si las pasa; SI un episodio que vio Colab está aquí en
  otra partición, en la prueba o ya no está, ENTONCES la rechazará con su motivo sin promover nada.
- RF-62: EL SISTEMA resolverá el dataset de la PINN desde el búfer del gemelo del equipo, y su fila dirá qué falta si el
  búfer no tiene ninguna red capturada.
- RF-63: EL SISTEMA resolverá el dataset del agente MASAC (spec 114) desde la red que el gemelo capturó del proyecto
  elegido, como RF-26, junto con los límites y costos con que lo usa su modo sombra en la web, para que la política que
  vuelva sirva en esa misma red.

### El intérprete sale sin la empresa, sus proyectos ni sus carpetas (revisión del 2026-11-28)

El 2026-11-28, al revisar los paquetes del intérprete ya subidos a Drive, su texto libre llevaba el nombre de la empresa
(«…en carpeta referencia y subcarpeta ‹empresa› VNRGIS»), nombres de proyectos de DIgSILENT del conversor y el nombre
de una carpeta de datos: el catálogo con que se ocultaba el texto era solo el del vocabulario del intérprete, sin la
empresa del perfil ni lo que el sellado de la redacción ya ocultaba. El usuario autorizó que las órdenes salieran
«anonimizadas».

- RF-64: CUANDO se prepare para Colab el corpus del intérprete, EL SISTEMA ocultará en su texto libre los nombres del
  catálogo del espacio construido como el de la redacción (072:RF-73: la empresa del perfil activo y el vocabulario del
  espacio, salvo el sistema, la zonal y los alimentadores, que salen tal cual como en RF-18), además de los de RF-21.
- RF-65: EL SISTEMA ocultará en el texto libre que sale a Colab el nombre de un proyecto de DIgSILENT con la forma con
  que los nombra el conversor (fecha y hora, guion bajo y el resto), por «‹proyecto›».
- RF-66: EL SISTEMA ocultará en el texto libre que sale a Colab hasta cuatro palabras tras «carpeta», «subcarpeta»,
  «sub carpeta» o «directorio», hasta una palabra de enlace o una cifra, por «‹carpeta›», conservando la palabra que las
  nombra.

### El cuaderno instala en el Python de Colab (2026-11-28)

El 2026-11-28 la cola se paró en su primer paquete: Colab usa Python 3.13 en Linux y `pip` no instalaba
`requirements.txt`, que exige Python 3.12 y lleva las restricciones fijadas para Windows por la API de DIgSILENT, que en
Colab no existe.

- RF-67: CUANDO el cuaderno instale el código de un paquete, EL SISTEMA instalará los mismos requisitos sin las
  restricciones de Windows y sin exigir la versión de Python del equipo, y seguirá diciendo qué versiones fijadas
  quedaron distintas (RF-3).
- RF-68: SI un paquete de la cola falla al instalarse o al entrenar, ENTONCES el cuaderno dejará en Drive su traza
  junto a los candidatos, seguirá con el siguiente paquete y al final dirá cuáles fallaron y por qué.
- RF-69: EL cuaderno mostrará en vivo la salida de cada orden de entrenamiento, la dejará entera en Drive junto a su
  candidato (`registro.txt`) y, SI la orden falla, ENTONCES su error dirá las últimas líneas de esa salida.
- RF-70: EL cuaderno hará que cada orden escriba en el disco de Colab y copiará a Drive lo que deje, también si
  falla, y traerá antes lo que ya estuviera en Drive para retomar: el programa publica cada fichero moviéndolo de un
  paso desde su carpeta de trabajo, y en Colab Drive es otro disco.
- RF-71: EL cuaderno dejará de cada semilla sus tiempos (inicio, fin, segundos y código de salida) y un CSV de sus
  métricas, y de la corrida un CSV con una fila por paquete y semilla, para analizar los resultados (usuario, 2026-11-28).

### El entrenamiento oficial completo en una GPU grande (2026-11-29)

El 2026-11-29 la sesión de Colab se cortó a mitad del pronóstico sin dejar nada en Drive, las semillas entrenaban una tras
otra en una GPU de 95 GiB, el intérprete y el pronóstico usaban los lotes de la GPU de 8 GiB del equipo, y el perfil
anunciaba tres épocas que solo recibía el asistente de redacción, cuyo experimento admite dos. El usuario: «estamos en
entrenamiento oficial completo con todas las épocas para llegar a convergencia».

- RF-72: MIENTRAS una orden entrena, EL cuaderno llevará su salida a Drive, dirá en `candidatos/en_curso.json` qué
  paquete y semilla entrenan, desde cuándo y por qué línea van, y copiará a Drive lo hecho cada diez minutos para
  retomar si la sesión se corta.
- RF-73: EL cuaderno entrenará a la vez las semillas pendientes de cada paquete, cada una en su proceso y con su carpeta,
  y lo que escriben juntas (el resumen de la corrida y `en_curso.json`) irá bajo un cerrojo.
- RF-74: CUANDO la GPU tenga 38 GiB o más, EL cuaderno añadirá a la orden de cada familia los lotes que esa GPU permite
  y hará que los productos de matrices usen TF32 en una GPU Ampere o posterior, y lo anotará en cada candidato.
- RF-75: CUANDO la GPU tenga 38 GiB o más, EL cuaderno dará a cada familia el presupuesto para converger: el tope de las
  que paran por su paciencia subirá para que paren por ella, el de las que no la tienen subirá con el tiempo medido en
  la red del paquete, y SI una familia admite menos épocas que las del perfil, ENTONCES recibirá su máximo.
- RF-76: EL cuaderno traerá de Drive a la carpeta de trabajo solo un punto de control para retomar, creará esa carpeta
  solo SI la orden no la recibe entera, y dejará el registro de la orden junto a ella. El 2026-11-29 el asistente de
  redacción no entrenó ninguna semilla («salida existente conservada»): su orden no escribe en una carpeta que ya existe.
- RF-77: EL SISTEMA declarará en cada familia sus variantes (en el pronóstico, cada clase y magnitud) y EL cuaderno
  entrenará cada variante con cada semilla como una unidad con su carpeta, su turno de GPU y su fila del resumen, a la
  vez hasta el tope que da el código.
- RF-78: CUANDO prepare el pronóstico, EL SISTEMA pondrá a cada cliente fijo un seudónimo estable (el mismo en kW y en
  kVAR) en lugar de su código de suministro, y el dataset se abrirá en Colab con su huella y las de sus exógenas.
- RF-79: CUANDO examine una PINN traída de Colab, LA puerta abrirá la carpeta que da «traer» (con el modelo en su
  `modelo`) y, SI no hay modelo, ENTONCES dirá qué fichero falta y dónde.
- RF-80: EL cuaderno tendrá una celda por grupo de familias (pronóstico, gemelo, lenguaje y obras), con el grupo de
  cada familia en el código, y una última para lo que ninguna tomó; cada celda se podrá relanzar sola y un fallo no la
  detendrá. Orden del usuario del 2026-11-29: el pronóstico en su propia celda, para no volver a entrenar todo si una
  familia falla.
- RF-81: CUANDO varias unidades entrenen a la vez, EL cuaderno lanzará a la vez solo las que dejen a cada una sus
  núcleos de CPU mínimos (del código) y repartirá los núcleos de la máquina entre ellas en cada orden
  (`OMP_NUM_THREADS` y afines); un ajuste que la revisión del paquete aún no traiga lo tomará del fichero de ajustes de
  Drive. El 2026-11-30 nueve unidades del pronóstico, cada una con todos los núcleos, dejaron N-HiTS en 2645 s por
  origen frente a 107 s con tres en la misma A100: la corrida no habría terminado en una sesión de Colab.
- RF-82: CUANDO se interrumpa la celda que entrena, EL cuaderno cancelará las unidades pendientes y cerrará las órdenes
  en marcha, de modo que ninguna siga entrenando después. El 2026-11-30 se interrumpió la celda del pronóstico y sus
  hilos siguieron lanzando las unidades pendientes junto a la corrida relanzada: la A100 quedó con 0,6 GB libres.
- RF-83: DONDE se preparen solo algunas variantes de una familia, EL paquete las llevará en su manifiesto y en su
  huella, EL sistema rechazará la variante que la familia no tenga, y EL cuaderno entrenará solo las del manifiesto. El
  2026-11-30 la cabecera en kVAR pedía otra competición (089:RF-129) y la de kW ya estaba entrenada en Colab.
- RF-84: MIENTRAS el cuaderno entrene, dejará en Drive cada minuto el uso de la GPU (porcentaje y memoria), la carga de
  la CPU, sus núcleos y las unidades en curso. El 2026-11-30 el usuario preguntó si se aprovechaba la GPU de Colab: con
  LightGBM, que corre en la CPU de 12 núcleos, la A100 esperaba, y no había cifras para decidirlo.
- RF-85: CUANDO la orden del asistente de redacción lleve `--descargar-base` (la de Colab y la del equipo la llevan),
  EL sistema bajará antes su base NF4 fijada, con su revisión, solo si falta en la caché y si la salida a Hugging Face
  está permitida, y entrenará después sin red como siempre. El 2026-11-30 las tres semillas fallaron en Colab en 9 s:
  «couldn't connect to 'https://huggingface.co' … couldn't find them in the cached files».
- RF-86: CUANDO el cuaderno complete sus ajustes con el fichero de Drive (RF-81), la cola de cada grupo entrenará con
  esos ajustes y no con los del paquete. El 2026-11-30 la cola los leía en una variable local: MASAC salió con 200
  episodios, sin llegar a la norma, y MADRL con 40 iteraciones, en vez de los de GPU grande.
- RF-87: EL SISTEMA buscará el paquete de cada candidato por su familia y su huella, para que dos familias preparadas con
  los mismos datos no se confundan. El 2026-11-30 MADRL y MASAC salieron con el mismo grafo y la misma huella, y «traer»
  rechazó los tres candidatos de MADRL con «familia madrl_obras con un paquete de masac_obras».
- RF-88: MIENTRAS la web esté abierta y el reentreno automático no esté parado (`CSG_AUTOENTRENAMIENTO=0`), CUANDO la
  carpeta de Drive tenga resultados de Colab que aún no estén entre los traídos, EL SISTEMA los traerá solo, con las
  mismas comprobaciones de «traer» (RF-10, RF-11) y sin activar nada, y la puerta local del ciclo de aprendizaje (050)
  los examinará en ese mismo ciclo; nunca traerá dos veces el mismo, nunca sobrescribirá ni borrará lo ya traído ni
  borrará nada en Drive, un resultado que no cuadre quedará con su motivo sin parar a los demás y no se volverá a mirar
  mientras su carpeta no cambie, y el informe del ciclo dirá qué se trajo y su veredicto. Usuario, 2026-12-05: el
  entrenamiento de Colab debe cerrar «de forma automática sin que participes»; hasta entonces lo de Drive solo llegaba
  al equipo si alguien pulsaba «Traer».

### Todo listo para que el usuario lance el entrenamiento (orden del usuario del 2026-12-05)

El usuario: «deja lo final, si existe, para GPU; todo debe estar listo para el entrenamiento y lo lanzaré yo; y verifica
que el notebook esté actualizado». El cuaderno no cambiaba desde el 01-12 y al revisarlo contra el código se encontró que
sellaba `candidato.json` y después pisaba el `metricas.csv` que MADRL y MASAC escriben (su huella ya no cuadraba y
«traer» lo habría rechazado), que lo escribía de forma que la traída automática podía leerlo a medias, que el paquete de
MAPPO-GAT no llevaba los episodios que la 114 T27 imita, y que ninguna celda decía qué tarea abierta cerraba.

- RF-89: CUANDO se prepare para Colab la política MAPPO-GAT de obras de un proyecto, EL SISTEMA pondrá en su paquete los
  episodios de la escalera de ese proyecto con obra medida en DIgSILENT, con solo la clase y el elemento de cada obra que
  el entorno modela y con el elemento bajo el mismo seudónimo que su red (RF-23); el proyecto, el alimentador, la
  distribuidora, el cliente y la obra cuyo elemento no está en la red no saldrán.
- RF-90: SI el paquete de MAPPO-GAT no trae episodios con obra medida, ENTONCES la política entrenará solo con PPO y lo
  dirá en su salida, en vez de fallar.
- RF-91: EL cuaderno tendrá una celda por cada tarea de entrenamiento abierta que se cierra en Colab, que dirá qué
  entrena, con qué datos del paquete, la GPU recomendada, el tiempo medido o estimado, lo que hace falta antes y lo que
  deja en Drive para que la web lo traiga, y entrenará solo los paquetes pendientes y las variantes de esa tarea; esos
  datos vivirán en el código y no en el cuaderno (RF-58).
- RF-92: EL SISTEMA comprobará en la CPU, sin GPU ni Drive, que cada módulo que importa el cuaderno existe, que cada
  función que llama existe con esos argumentos, que cada opción que llega a una orden de `tools/` la acepta su guion,
  que cada familia tiene su celda y que las carpetas de Drive del cuaderno son las que escribe y lee el equipo.
- RF-93: EL cuaderno escribirá `candidato.json` lo último y de un solo paso, con las huellas de todo lo que deja la
  unidad, y SI la familia ya dejó su propio `metricas.csv`, ENTONCES el CSV plano de las métricas irá a
  `metricas_colab.csv` sin pisarlo.

### Cuándo se reentrena, y solo en la H100 (orden del usuario del 2026-12-06)

El usuario: «todos deberían lanzarse en H100»; «cuándo se debería reentrenar no debería ser cada vez que le da la gana:
debe haber un requisito y criterios para reentrenar»; «si existe un dataset ya, lo necesario es nuevo; con el mismo, de
nada servirá reentrenar». Hasta entonces el ciclo automático de la 050 entrenaba en la GPU del equipo en cuanto la
vigilancia contaba datos nuevos (071:RF-6, 13-11), y el único criterio era la cuenta: el 06-12 a las 04:26 entrenó el
PINN en la RTX 4060 con 45 órdenes que el operador había confirmado todas, y de 04:25 a 04:27 la cuenta de candidatos de
Colab que bajaba (24, 23, 22) pidió un ciclo por minuto.

- RF-94: EL ciclo automático de aprendizaje (050) nunca entrenará en la GPU ni en la CPU del equipo salvo la orden
  explícita `CSG_ENTRENAR_EN_EQUIPO=1`; sin ella, decidirá con RF-95 qué familia conviene reentrenar en Colab, lo
  anotará (RF-96) y seguirá examinando con sus puertas locales lo que vuelve de Colab (RF-88). `CSG_AUTOENTRENAMIENTO=0`
  sigue parándolo todo (071:RF-6). Tampoco entrenará en el equipo la web a petición, sin esa orden: el reentreno de
  la PINN, el de aprender del caso y las redes del pronóstico bajo petición dirán que se entrenan en Colab, y el
  pronóstico bajo petición comparará solo las referencias que no entrenan (auditoría del 2026-12-08).
- RF-95: EL SISTEMA recomendará reentrenar una familia solo cuando se cumplan a la vez: (1) volumen: datos nuevos
  válidos desde su último entrenamiento de al menos su mínimo y, si ya entrenó con datos, de al menos su fracción de
  esos (intérprete: 50 órdenes y un 20 %; gemelo y agentes de obras: 10 episodios y un 20 %; pronóstico: un libro de
  cabecera nuevo o cambiado); (2) necesidad: no hay modelo en uso, o el modelo en uso falla en lo nuevo según la medida
  de su familia (intérprete: un 10 % o más de las órdenes nuevas corregidas por el operador; gemelo: un 10 % o más de
  los episodios nuevos fuera de su dominio, 027:RF-22), o tiene 180 días o más; (3) espera: pasaron 7 días desde que la
  familia se preparó para Colab, salvo que no haya modelo en uso. Con volumen y sin necesidad, los datos se acumulan.
- RF-96: EL SISTEMA dará cada decisión con sus tres criterios, su valor y si se cumplen, en el panel «Entrenar en Colab
  Pro» (`recomendaciones`) y en `aprendizaje/reentreno.jsonl`, con una línea solo cuando alguna decisión cambie.
- RF-97: SI el paquete de una familia tuviera la misma huella de datos y la misma revisión que el último preparado de esa
  familia, ENTONCES EL SISTEMA no lo subirá y dirá que con el mismo dataset reentrenar no aprende nada; con el mismo
  dataset y otro código (el diagnóstico de un candidato rechazado, RF-12) sí saldrá.
- RF-98: CUANDO la vigilancia cuente datos nuevos de una familia, EL SISTEMA no tomará como nueva una cuenta igual o menor
  que otra ya vista de esa familia; solo la que crece pide el ciclo.
- RF-99: EL SISTEMA ofrecerá reentrenar en Colab (H100) y en este equipo, con Colab por defecto cuando haya carpeta de
  Drive (sin ella, este equipo); y un entrenamiento en este equipo irá en el carril de aprendizaje (también «reentrenar
  la PINN»), uno a la vez, con la mitad de los núcleos en sus bibliotecas de cálculo (salvo lo que fije el operador) y
  con prioridad baja, para que la web, DIgSILENT y la puerta de calidad sigan respondiendo. Usuario, 2026-12-06: «debe
  haber dos opciones de reentrenar, local y Colab, pero por defecto debe ser por Colab; ajusta bien los carriles y los
  hilos; para ambos debe estar bien configurado por los caminos y flujos».
- RF-100: EL SISTEMA dará a cada destino su propio presupuesto según sus recursos, en el código y a la vista en su
  opción del panel: Colab, la H100 de 80 GiB con los ajustes de GPU grande (RF-74), tres épocas, tres semillas y hasta
  9 unidades a la vez con 2 núcleos cada una (RF-77, RF-81); este equipo, los lotes de la RTX 4060 (intérprete 32,
  pronóstico 64), una semilla y una unidad, la mitad de los núcleos con prioridad baja (RF-99) y, en lo que entrena
  aquí (no al preparar un paquete ni al examinar lo que vuelve de Colab), un tope de 6 h y, para empezar, 4 GiB de RAM
  libre (el operador puede fijar otro mínimo con `CSG_ENTRENAR_RAM_MIN_GIB`); SI no los hay, ENTONCES el entrenamiento local no empezará y dirá cuánta hay y que Colab
  (H100) es la opción por defecto. Usuario, 2026-12-06: «cada uno con su propio presupuesto, con sus ajustes y
  configuraciones de acuerdo a los recursos: local en este equipo y la H100».
- RF-101: EL SISTEMA aceptará al traer un candidato entrenado con la revisión de la web o con una antecesora suya en su
  repositorio; la puerta local de su familia lo examinará con el código de hoy. Auditoría del 06-12: exigir la misma
  revisión tiraba todos los candidatos que volvían tras un commit en el árbol de la web, después de horas de H100.
- RF-102: EL SISTEMA conservará lo preparado de cada paquete de una familia por su huella, y la puerta local de un
  candidato traído usará el de su paquete, sea el último o uno anterior. Auditoría del 06-12: solo se conocía el último,
  y con los cuatro sistemas de MASAC de la 114 T21 los candidatos de los tres primeros volvían «sin dato local».
- RF-103: CUANDO la web lance un guion de DIgSILENT y cierre los guiones huérfanos de una sesión anterior, EL SISTEMA
  cerrará solo los que conectan con DIgSILENT (los que atiende el servidor, los que corren en su proceso y su cliente);
  nunca la suite nocturna, la cadena de `sistema_web.py`, el ciclo de aprendizaje ni la preparación de Colab, que viven
  sin su padre a propósito. Auditoría del 06-12: la suite «interrumpida» el 01, 02 y 03-12 en el mismo minuto que una
  conexión de DIgSILENT.
- RF-104: CUANDO la web no admita un ciclo de aprendizaje, EL SISTEMA lo pedirá de nuevo en la vuelta siguiente con los
  mismos motivos sin anotar otra vez su aviso; y CUANDO la cuenta de órdenes o de episodios del gemelo baje de su mínimo,
  lo siguiente que llegue será nuevo. Auditoría del 06-12: «asistente:45» quedó una vez por minuto (3160 avisos desde
  el 29-11), y tras un ciclo que consumía 45 órdenes, las 30 siguientes callaban.
- RF-105: EL SISTEMA tomará el modelo en uso de cada familia, y su fecha, del registro común y de sus punteros propios (el
  `promovido.json` del gemelo y del intérprete, la carpeta de las políticas de obras), con la fecha que guarda el
  puntero; y SI no hay corte de lo ya usado, ENTONCES contará como nuevo lo posterior al modelo en uso. Auditoría del
  06-12: el gemelo daba siempre 0 episodios nuevos con 801, y el PINN, el intérprete y las políticas salían «sin modelo
  en uso».
- RF-106: SI el registro del paquete anterior de una familia no guarda su revisión, ENTONCES un paquete con el mismo
  dataset saldrá: no se sabe si el código es el mismo (RF-97). Auditoría del 06-12: bloqueaba la redacción del 30-11,
  que nunca dio candidato.
- RF-107: SI la puerta local de un candidato traído no llega a decidir (la GPU de otro, sin GPU, un fallo sin decisión,
  una ejecución anterior en su destino), ENTONCES el candidato quedará pendiente, sin registro ni marca, y el ciclo
  siguiente lo examinará; y la puerta del intérprete anotará la decisión, su candidato y sus fallos tal como los deja
  su herramienta. Auditoría del 06-12: un PINN con la GPU ocupada quedaba «RECHAZADO» sin motivos para siempre y el
  intérprete salía siempre «RECHAZADO» sin motivos.
- RF-108: SI el PINN falla al predecir un paso (un error de CUDA o sin memoria), ENTONCES ese paso lo medirá el flujo
  físico y dirá por qué, sin tumbar el trabajo. Auditoría del 06-12.
- RF-109: EL SISTEMA leerá, cambiará y escribirá bajo candado, entre hilos y entre procesos, el corte de lo ya usado
  (`vigilancia.json`) y los punteros de cada modelo del registro (`active.json`, `previous.json`), y añadirá cada
  episodio de los agentes comprobando que no está, de una vez; y SI una línea de un registro JSONL de los agentes está
  rota, ENTONCES la saltará. Auditoría del 06-12: dos escrituras a la vez perdían una, y una línea rota daba un 500.
- RF-110: CUANDO se cancele un trabajo, EL SISTEMA decidirá si aún no empezó con el mismo candado con que su carril lo
  pasa a en curso, y un trabajo cancelado antes de empezar no correrá; y el reintento de un guion conservará su forma de
  ceder el carril. Auditoría del 06-12.
- RF-111: MIENTRAS no se entrene en el equipo (RF-94), EL SISTEMA encolará el ciclo de aprendizaje aunque haya
  trabajos del operador o la GPU sea de otro, y no le hará ceder el carril: solo anota y examina lo que vuelve de Colab.
  Auditoría del 06-12: el ciclo se rechazaba cada minuto mientras el operador trabajaba y lo de Colab no se examinaba.
- RF-112: EL SISTEMA tomará los hilos que fijó el operador al abrir la web, no los que haya en ese momento en su
  entorno: un entrenamiento local lanzado mientras una conversión reparte (con un hilo por proceso, 065:RF-25) usará la
  mitad de los núcleos (RF-99). Auditoría del 06-12.
- RF-113: CUANDO se libere el turno de DIgSILENT de un dueño muerto, EL SISTEMA lo comparará y lo borrará bajo la guardia
  del sistema, como el de la GPU; y SI otro proceso tiene la guardia, ENTONCES no borrará nada y volverá a mirar.
  Auditoría del 06-12: dos procesos en espera podían borrar el turno que uno de ellos acababa de tomar.
- RF-114: CUANDO un trabajo de ajuste (simular, aplicar o transformadores nuevos) empiece, EL SISTEMA correrá sin tomar
  DIgSILENT sus pasos que no lo usan (proyectar la demanda, preparar la calibración) y lo tomará en su primera orden a
  DIgSILENT, hasta terminar. Auditoría del 06-12: lo tenía desde el principio y los demás trabajos con DIgSILENT
  esperaban durante esos pasos.
- RF-115: CUANDO un trabajo vaya a arrancar su proceso aparte, EL SISTEMA reservará su límite de memoria en un
  presupuesto común (por defecto el 60 % de la RAM, `CSG_PRESUPUESTO_MEMORIA_MB`); si no cabe, esperará diciendo en su
  Registro qué trabajos la tienen, se podrá cancelar mientras espera y uno solo arrancará siempre. Auditoría del 06-12
  (E5): cada proceso tenía su límite, pero varios carriles a la vez podían agotar la memoria del equipo.
- RF-116: CUANDO la competencia de modelos de demanda de Colab tenga ganador, EL SISTEMA lo ajustará con toda la
  historia y dejará junto a su `competicion.json` un `pronostico.json` con la máxima de cada objetivo en el día siguiente al
  último dato (`conjunto`, la media de sus miembros; `combinado`, con el peso de su primer tramo). Auditoría del 06-12
  (entrega de vínculos): un modelo de Colab vuelve sin pesos y, sin su emisión, la proyección local partía de lo medido
  (089:RF-135, RF-137).
- RF-117: (2026-12-06) EL SISTEMA dejará fuera del manifiesto de un candidato, de lo que trae de Drive y de lo que exige al
  verificarlo las carpetas intermedias del entrenamiento (la caché del prefijo del afinado, 070:RF-94); lo del modelo se
  seguirá exigiendo entero. (Los candidatos del intérprete traídos de Colab ocupaban 15 GiB en el equipo, 13,7 de ellos la
  caché que nunca debía conservarse.)
- Aclaración de RF-3 y RF-91 (auditoría del 06-12): el cuaderno compara también las versiones fijadas del extra `[ml]`;
  una celda de tarea sin paquetes ni tareas lo dice y no corta «Ejecutar todo»; y un paquete que ya falló en la sesión no
  se vuelve a entrenar en otra celda.

### El paquete del MADRL para Colab (2026-12-07)

El usuario, 2026-12-07: «los MADRL deben entrenar con 4 sistemas eléctricos y si es posible con todo el sistema de
empresas distribuidoras» y con las obras de los PIDE ya aprobados. La 114 tiene desde ese día el registro común de las
reglas del conversor con su huella (114:RF-108 a RF-113) y, en `adaptadores/madrl_pide.py`, las demostraciones del
coordinador, los ejemplos de diagnóstico y la recompensa del PIDE (114:RF-124 a RF-126). Nada de eso viajaba a Colab: el
paquete de las familias de obras llevaba una sola red y, como mucho, los episodios de la escalera de su proyecto
(RF-89), y una política que vuelve no decía con qué reglas aprendió.

- RF-118: EL SISTEMA escribirá en el manifiesto de cada paquete de las familias de agentes de obras (`madrl_obras` y
  `masac_obras`) la huella del registro de reglas del conversor con que se preparó y la lista de sus reglas (id y RF que
  la pide) (114:RF-108, RF-113).
- RF-119: CUANDO la puerta local examine un candidato de esas familias, SI la huella de reglas de su paquete no es la del
  código que lo examina, ENTONCES EL SISTEMA no lo traerá (114:RF-113) y dirá en su motivo qué reglas son nuevas,
  cuáles se retiraron y cuáles cambiaron desde que aprendió; sin la lista de RF-118, todas cuentan como cambiadas.
  Aclaración del 2026-12-09: examinarlo con las reglas de hoy no servía, porque la web y la puerta rechazan al cargarla
  una política con otra huella (114:RF-113); lo útil es saber qué cambió para decidir si se reentrena.
- RF-120: DONDE el operador prepare el corpus de varios sistemas, EL SISTEMA pondrá en el paquete el grafo del gemelo de
  cada uno de los cuatro sistemas de la empresa de prueba (Pisco, Nasca, Ica y Chincha) con su huella, cada red en su
  carpeta (114:RF-123).
- RF-121: DONDE haya distribuidoras convertidas desde su paquete VNR-GIS oficial (080), EL SISTEMA pondrá en el corpus la
  red de cada una en su carpeta, una fuente por empresa y sin mezclarlas en un mismo grafo (RF-15).
- RF-122: EL SISTEMA sacará cada red del corpus con los seudónimos de RF-23 y pondrá a cada sistema y a cada empresa un
  seudónimo estable con la sal de RF-18, que no sale del equipo.
- RF-123: EL SISTEMA dirá en el manifiesto qué redes del corpus entrenan y cuál se reserva como sistema no visto para la
  puerta local (114:RF-122), y la red reservada no saldrá a Colab, como los conjuntos sellados (RF-6).
- RF-124: CUANDO se prepare el paquete de una familia de agentes de obras, EL SISTEMA pondrá en él las demostraciones del
  coordinador sacadas de las carteras del PIDE (114:RF-124), con su año, sus familias de obra, su inversión, sus causas
  y su peso, el alimentador bajo el mismo seudónimo que su red, y sin el nombre de la empresa, del PIDE ni del proyecto.
- RF-125: EL SISTEMA pondrá en el paquete los ejemplos de diagnóstico de los tres casos (114:RF-125), cada uno con su
  caso, la lectura de su flujo y su etiqueta de causas, con las barras bajo el seudónimo de su red.
- RF-126: EL SISTEMA pondrá en el paquete las candidatas de cada alimentador con su evaluación del art. 14 que la
  recompensa del PIDE necesita (114:RF-126), para que Colab la calcule con el mismo código que el equipo.
- RF-127: SI faltan las demostraciones, los ejemplos de diagnóstico o las candidatas del PIDE, ENTONCES el paquete saldrá
  sin esa parte, lo dirá en su manifiesto y en su fila del panel (RF-30), y la política entrenará sin ella, como en
  RF-90.
- RF-128: EL SISTEMA dirá en el manifiesto cuántas demostraciones, episodios y ejemplos dejó fuera y por qué: los que el
  registro de reglas no admite (114:RF-110), los de la alternativa descartada y los que no tienen alimentador, año o
  familia (114:RF-124).

### Un solo botón: entrenar en Colab (orden del usuario del 2026-12-08)

El usuario, el 2026-12-08: «desde la web debería lanzar directo a Colab» y «un solo botón entrenar en Colab, todo debe
estar actualizado el Colab con los dataset completo». Hasta hoy eran tres pasos (previa, subir a Drive y abrir Colab
aparte) y una familia de obras subía la red de un solo proyecto.

- RF-129: CUANDO el operador pulse «Entrenar en Colab» en una fila, EL SISTEMA hará en el mismo clic la previa (RF-31),
  preparará y subirá el paquete a Drive en un trabajo (RF-29) y, cuando ese trabajo termine, llevará al cuaderno de Colab
  la pestaña que abrió el clic; la confirmación sigue siendo del operador y del navegador (RF-32), nunca de un programa.
- RF-130: CUANDO el operador pulse «Entrenar todo en Colab», EL SISTEMA preparará el paquete de cada familia lista con
  su dataset completo y, en las familias que entrenan sobre la red del gemelo, con la red unida de cada sistema
  eléctrico en el mismo paquete: la importación más reciente de cada sistema, de la fuente de la importación más
  reciente, sin pruebas, alimentadores sueltos ni la misma red desde otra fuente (RF-15, RF-120, 114:RF-123); sin ninguna
  red de sistema, la red del proyecto más reciente. Abrirá Colab cuando terminen todos y dirá cuáles no se subieron.
- RF-131: SI uno de los demás proyectos pedidos no tiene red en el gemelo, o la familia no entrena con varias redes,
  ENTONCES EL SISTEMA rechazará la previa sin subir nada, y la confirmación de una previa no valdrá para otra lista de
  proyectos.
- RF-132: CUANDO EL SISTEMA suba un paquete a Drive, dejará en la carpeta de Colab de Drive el cuaderno de la misma
  revisión que el paquete, para que el cuaderno abierto desde Drive no entrene con celdas de otra versión; SI no puede
  leerlo, ENTONCES lo dirá en los avisos del trabajo (usuario, 2026-12-08: «el cuaderno del local debe estar
  actualizado»).

### El dataset regulatorio en los paquetes (orden del usuario del 2026-12-08)

El usuario, el 2026-12-08, pidió meter el dataset regulatorio de la 116 (RF-18, RF-19: cumplimiento del PIT y factores
de frenaje de la supervisión de Osinergmin, con las concesionarias en seudónimo y partidas por empresa) en los paquetes de
Colab y darle un consumidor real. Hasta hoy se construía en el equipo y nadie lo usaba.

- RF-133: CUANDO EL SISTEMA prepare el paquete de las obras (MADRL o MASAC) o el del conocimiento del asistente, llevará
  las particiones de entrenamiento y de validación del dataset regulatorio vigente: el más reciente e íntegro de la
  carpeta que digan `CSG_DATASET_REGULATORIO` o `CSG_FUENTES_NORMATIVAS`, nunca una ruta escrita en el código. La
  partición de prueba se queda en el equipo; cada fila se comprueba contra su huella, su seudónimo y sus campos, ninguna
  empresa está en dos particiones, y el seudónimo de una empresa que no sale y aparece en el texto de otra se cambia por
  uno genérico.
- RF-134: CUANDO el paquete del conocimiento lleve el dataset regulatorio, EL SISTEMA convertirá cada factor de frenaje
  en un fragmento citable (la supervisión del PIT con sus cortes) de una fuente opcional, que se parte por empresa como
  las demás; SI un fragmento casi repite otro de una partición más reservada, ENTONCES va con ella.
- RF-135: EL SISTEMA dirá en el manifiesto del paquete (`opcionales`) y en la fila del panel si lleva el dataset
  regulatorio, con sus filas y empresas por partición; SI no hay dataset en el equipo, ENTONCES el paquete sale igual y
  lo dice, sin cambiar la huella del paquete.
- RF-136: EL SISTEMA solo sacará del equipo el texto de los factores de frenaje de un dataset construido sin nombres
  (concesionarias en seudónimo, instalaciones en clave y sin el resto del cuadro del PDF); SI el dataset es anterior,
  ENTONCES sale solo el cumplimiento y el manifiesto dice que hay que construirlo otra vez.
- RF-137: CUANDO EL SISTEMA prepare el paquete de MASAC, llevará como el de MAPPO-GAT los episodios de la escalera de
  cada red y las demostraciones del coordinador, Y la orden de las dos familias pasará `sistemas.json` y la carpeta del
  coordinador, y la de MASAC además sus episodios; SI el paquete no los trae, ENTONCES el guion lo dirá y entrenará con
  la red de arriba (auditoría del 2026-12-08: el paquete los llevaba desde la 114:RF-123 y RF-124 y ninguna orden los
  pasaba).

## Requisitos no funcionales

- Reproducible: misma revisión, mismos datasets y misma semilla dan el mismo candidato (salvo el no determinismo de la GPU,
  que se declara).
- Nada de datos ni salidas en el repositorio público (constitución, MEJ7-NOMBRES).
- La web sigue funcionando con el modelo en uso mientras se entrena fuera.

## Requisitos funcionales: las familias que faltaban en Colab (2026-12-08)

Usuario, 2026-12-08: «sí, crea las familias que falten en Colab, además cómo se vincula con la destilación de local». El
clasificador de informes, el alumno generativo de órdenes y la PINN por fases solo entrenaban en el equipo, y la
vigilancia no tenía criterio para la redacción ni para el conocimiento.

- RF-138 a RF-139: no se usan (este bloque se numeró desde RF-140 mientras RF-133 a RF-137 se escribían en otra rama;
  ningún árbol los definió, revisado el 2026-12-09).
- RF-140: CUANDO el operador prepare el clasificador de informes para Colab, EL SISTEMA exportará solo los informes de
  entrenamiento, con los nombres del espacio ocultos y el grupo con seudónimo, y las plantillas sin textos de la prueba;
  la prueba y los grupos reales que entrenaron se quedarán en el equipo, junto a la exportación.
- RF-141: EL SISTEMA entrenará en Colab el clasificador por vectores solo con una exportación cuyas huellas coincidan con
  su manifiesto, y aplicará al candidato que vuelva las mismas puertas, reapertura y registro que al entrenado aquí.
- RF-142: CUANDO la puerta local examine un clasificador traído de Colab, EL SISTEMA comprobará que entrenó con la
  exportación que salió del equipo y apartará de la prueba los informes de un grupo que entrenó allí; SI no quedan
  informes reales en la prueba, ENTONCES no lo examinará. La etapa de las familias vinculadas la lanzará sola.
- RF-143: EL SISTEMA recomendará reentrenar el clasificador de informes con al menos 20 informes nuevos y el 20 % de los
  de su último entrenamiento, CUANDO la fracción de los nuevos que el operador corrigió llegue al 10 %, no haya modelo
  en uso o el modelo en uso pase su edad máxima.
- RF-144: EL SISTEMA entrenará el clasificador en Colab con la orden `asistente_entrenar.py --solo informes
  --arquitectura vectores --solo-entrenar`, con el codificador fijado descargado, y lo examinará aquí con
  `--examinar-colab`.
- RF-145: CUANDO el operador prepare el alumno generativo de órdenes, EL SISTEMA exportará del corpus v7 sellado más
  reciente del almacén del asistente solo entrenamiento y selección, sin las fuentes de cada fila ni contexto, con el
  prompt de su perfil; SI no hay corpus v7 sellado, ENTONCES la fila dirá qué falta y no estará lista.
- RF-146: EL SISTEMA leerá la exportación v7 en Colab comprobada por sus huellas, su prompt y sin fugas entre
  particiones, y se negará a dar la prueba o la calibración, que se quedan en el equipo.
- RF-147: ANTES de publicar y examinar un alumno traído de Colab, EL SISTEMA comprobará que su punto de control entrenó
  con el corpus v7 sellado de este equipo o con su exportación, con el mismo prompt; su puerta la lanza el operador.
- RF-148: EL SISTEMA entrenará el alumno en Colab con la orden local `asistente_qlora.py entrenar`, el experimento
  autorizado 047-T7 y como máximo dos épocas.
- RF-149: CUANDO el operador prepare la PINN por fases, EL SISTEMA preparará los episodios del gemelo con
  `--arquitectura csg3f`, la entrenará con esa arquitectura y la examinará con la puerta de la PINN; SI el búfer no tiene
  ningún episodio desequilibrado con la tensión de cada fase, ENTONCES la fila dirá qué falta y no estará lista.
- RF-150: EL SISTEMA recomendará reentrenar el alumno de órdenes y el asistente de redacción con un corpus sellado nuevo,
  el asistente de conocimiento CUANDO cambie la huella de la biblioteca normativa o de los antecedentes vigentes desde
  su último paquete, y la PINN por fases con 10 episodios nuevos que le enseñen.
- RF-151: EL SISTEMA dirá, para cada familia del ciclo de aprendizaje, sus familias de Colab o por qué no entrena allí.

### Resultados en Drive, en el equipo solo lo que se usa (usuario, 2026-12-09)

«Esos resultados de forma automática deben estar vinculados con el local, con sus modelos o módulos, para traer lo que
solo se requiere del entrenamiento; todo debe ser automático»; «organizado por carpetas según el módulo o modelo que le
corresponde y guardado en Drive; nada debe estar en el local o disco D». Ese día había 1 GiB de candidatos traídos de
Colab en el disco del equipo y las carpetas de Drive vacías.

- RF-152: MIENTRAS Drive para escritorio esté en el equipo, EL SISTEMA guardará lo traído de Colab y sus exámenes en la
  carpeta `modelos` del proyecto en Drive, una carpeta por familia; con `CSG_RESULTADOS_ENTRENAMIENTO`, en la carpeta
  que diga; SI no hay Drive ni variable, ENTONCES en la raíz de datos. La sal de los seudónimos, el registro de lo
  preparado y el de rechazados se quedan en el equipo.
- RF-153: EL SISTEMA dejará en el equipo solo el registro de modelos con lo que la puerta pone en uso (activo, anterior y
  último) y los datasets con sus conjuntos sellados, que nunca van a Drive; MIENTRAS corra la suite, nada irá a Drive.
- RF-154: La carpeta de Colab (`paquetes` y `candidatos`) y la de los resultados colgarán del mismo proyecto de Drive.

### Reentrenar solo con un dataset más amplio, y nunca en el equipo (usuario, 2026-12-09)

«Para el reentrenamiento ya se debe tener un dataset más amplio del que se entrenó; el dataset se debe actualizar cada
vez que se ejecute el conversor y, cuando ya se tenga uno suficiente, se reentrena; no con el mismo dataset, de nada
serviría»; «el reentrenamiento no es solo para el asistente, es para todos los modelos de inteligencia artificial de la
arquitectura»; «se supone que se ha entrenado en Colab, ¿por qué debería reentrenar en local?». Hasta ese día el mismo
dataset volvía a salir con cualquier commit nuevo (RF-97 aceptaba otra revisión del código), uno con una fila más
también salía, y el botón «Reentrenar» del asistente entrenaba el intérprete y el clasificador en este equipo.

- RF-155: CUANDO se prepare el paquete de Colab de cualquier familia, EL SISTEMA exigirá un dataset más amplio que el
  último con que se entrenó: otra huella y, al menos, los datos nuevos mínimos de su familia y su fracción de los ya
  entrenados (RF-95); SI es el mismo dataset, aunque cambie el código, o no creció lo bastante, ENTONCES no sube nada y
  dice cuántos datos nuevos hay y cuántos faltan. Las familias cuyo dato es un corpus entero crecen con otra huella.
- RF-156: SI no hay la orden expresa de entrenar en el equipo (RF-94), ENTONCES ningún botón ni orden de la web
  entrenará un modelo en este equipo, tampoco «Reentrenar» del asistente: remite a «Entrenar en Colab».

### Las familias de lenguaje con su puerta local y su modelo en uso (09-12)

Auditoría del 2026-12-09: el alumno de redacción del PIDE, el que conoce las normas y los estudios y el alumno generativo
de órdenes volvían de Colab y quedaban «bloqueados por datos» hasta que el operador lanzara su puerta a mano
(`asistente_qlora.py evaluar`, `corpus_conocimiento.py examinar`, `llm_destilar.py origen-colab`, `publicar` y `evaluar
--parte prueba`); y un aprobado no lo usaba nadie: no había puntero del conocimiento ni consumidor del alumno de órdenes, y
el redactor de la 072 no lo llamaba nadie.

- RF-157: CUANDO la etapa de las familias vinculadas encuentre un candidato traído de Colab de `asistente_redaccion`,
  `asistente_conocimiento` o `asistente_ordenes_llm`, EL SISTEMA correrá sin el operador la misma puerta que se lanzaba a
  mano: comprobar que salió del corpus sellado del equipo o de su exportación, publicarlo en el Ollama del equipo como
  `csg-alumno:*` y examinarlo con lo que no salió del equipo (la redacción con su evaluación sellada, el conocimiento con
  el examen de la metodología, el alumno de órdenes con la selección frente al modelo que reemplazaría y la prueba
  sellada), con el turno de la GPU de siempre.
- RF-158: SI falta algo para medir (Ollama no responde, el corpus sellado del paquete no está en el equipo, la GPU es de
  otro, la publicación o la evaluación no terminan), ENTONCES EL SISTEMA dejará el candidato pendiente con su motivo, sin
  registrarlo, y lo examinará otra vez en el ciclo siguiente.
- RF-159: CUANDO el registro promueva un candidato de una de esas familias, EL SISTEMA lo pondrá en uso con el puntero de
  su familia, escrito de una vez, con el modelo, su huella en Ollama, el candidato y el examen que lo aprobó, y guardará
  en él el modelo que estaba en uso.
- RF-160: CUANDO se pida volver al modelo anterior de una de esas familias, EL SISTEMA pondrá en uso el anterior de su
  puntero; SI no hay anterior, ENTONCES quitará el puntero y la familia responderá como antes de tener modelo propio.
- RF-161: EL SISTEMA usará el modelo de un puntero solo si sigue en Ollama con la huella aprobada; SI no, ENTONCES
  responderá el de siempre y la traza dirá por qué.
- RF-162: CADA uso de un modelo propio de esas familias dejará en el registro del asistente la familia, el modelo, su
  huella y el candidato que respondió, o por qué respondió el de siempre.

- RF-163: CUANDO el operador pulse «Construir el dataset regulatorio», o al preparar el paquete de Colab sin dataset
  regulatorio vigente y con los informes de la supervisión del PIT en el equipo, EL SISTEMA lo construirá como
  trabajo de la web, en una carpeta nueva junto a los anteriores, con su informe local fuera del dataset.
- RF-164: SI no hay dataset regulatorio, o el que hay no puede salir, ENTONCES el aviso nombrará la acción de la web
  que lo construye, sin una orden de la consola.

### Un botón en la web; el orden de ejecución, en el cuaderno (usuario, 2026-12-09)

El usuario, viendo el panel «Entrenar en Colab Pro» con una fila por familia (cada una con «Qué sale» y su botón) y abajo
«Abrir Colab» y «Traer los candidatos»: «cuál es el orden de ejecución; todo esto debería estar en el cuaderno y en la
web solo debería estar el botón Open in Colab». Ese día, con un espacio real, `GET /api/workspaces/{id}/entrenamiento/colab`
tardó más de 60 s: releía en cada vista los `workspace.json` de todos los espacios (285 MB en 60), unos 2500 JSON de
resultados y los 140 episodios del gemelo, que no habían cambiado. Los datos siguen saliendo solo con el clic del
operador (RF-4, RF-29), sin la sal ni los conjuntos sellados (RF-6), y nada se quita de la web.

- RF-165: EL SISTEMA mostrará en el panel «Entrenar en Colab Pro» un único botón principal, «Abrir en Colab»; las filas
  de cada familia con «Qué sale» y su botón, «Solo abrir el cuaderno», «Traer los candidatos», «Construir el dataset
  regulatorio», las opciones de dónde se entrena y las recomendaciones de reentreno seguirán, plegadas, en el
  desplegable «Detalle por familia».
- RF-166: CUANDO el operador pulse «Abrir en Colab», EL SISTEMA tomará ese clic como su confirmación (RF-29), subirá a
  Drive el paquete de cada familia lista con su dataset completo (RF-130) y llevará la pestaña que abrió el clic al
  cuaderno en la revisión del programa.
- RF-167: SI una familia no está lista o su paquete no llega a Drive, ENTONCES EL SISTEMA subirá igual las demás; SI no
  llega ninguno, ENTONCES abrirá el cuaderno de la revisión del programa, que entrena lo que ya está en Drive, y lo dirá.
- RF-168: EL SISTEMA mostrará junto al botón qué familias sube y, de cada una que no está lista, por qué, sin rutas
  (RF-24).
- RF-169: EL SISTEMA fijará en el código, y no en el cuaderno (RF-58), el orden de entrenamiento por lo que cada familia
  consume de las anteriores, con su porqué, y lo llevará en los ajustes de Colab (RF-75): pronóstico de demanda, oráculo
  PINN del gemelo, PINN por fases, MAPPO-GAT de obras, MASAC de transferencias, intérprete de órdenes, intérprete con
  validación cruzada, clasificador de informes, alumno generativo de órdenes, asistente de redacción y asistente que
  conoce normas y estudios. El dataset regulatorio no se entrena: la web lo construye antes de armar los paquetes que
  lo llevan (RF-163).
- RF-170: CUANDO se ejecute la celda «Ejecutar todo, en el orden de dependencias» del cuaderno, EL SISTEMA entrenará los
  paquetes pendientes familia a familia en el orden de RF-169; SI una familia no tiene paquete en Drive o ya tiene sus
  candidatos, ENTONCES la saltará diciendo por qué y seguirá; las celdas por grupo (RF-80) y por tarea abierta (RF-91)
  quedan como anexo y no repetirán un paquete que esa celda ya entrenó bien.
- RF-171: EL SISTEMA escribirá en el texto del cuaderno el orden de RF-169 con el mismo porqué que da el código.
- RF-172: EL SISTEMA no volverá a leer, al dar el panel, un fichero cuya ruta, tamaño y fecha no cambiaron desde la vista
  anterior, también tras reiniciar la web; con el espacio real del 2026-12-09, `GET
  /api/workspaces/{id}/entrenamiento/colab` responderá en menos de 10 s.
- RF-173: CUANDO el operador pulse «Abrir en Colab», EL SISTEMA subirá a Drive en ese mismo clic todas las familias
  listas que el criterio de reentreno recomienda (RF-95, con el dataset más amplio de RF-155), y ninguna otra; la
  validación cruzada del intérprete sigue la decisión del intérprete. Usuario, 2026-12-09: el botón subía todas las
  listas, también las que no tenían datos nuevos que enseñar, y «debo entrenar todo de una vez, nada por partes».
- RF-174: EL SISTEMA dejará el entrenamiento en un único paso del operador: el clic de RF-173, un solo «Ejecutar todo»
  del cuaderno, que entrena todas las familias subidas en el orden de RF-170, y un solo «Traer los candidatos», que trae
  los de todas juntas (RF-10, RF-88); el manual del operador lo describirá así.
- RF-175: EL SISTEMA dirá junto al botón, de cada familia lista que no sube, por qué: el motivo del criterio de
  reentreno o que no tiene criterio, sin rutas (RF-24).
- RF-176: (usuario, 2026-12-09: «nada debe estar en el local o disco D»; «no debes llenar el almacenamiento») CUANDO el
  mantenimiento diario de la web corra con Drive para escritorio (o con `CSG_RESULTADOS_ENTRENAMIENTO`), EL SISTEMA
  llevará a esa carpeta, con la misma ruta, cada fichero de los resultados de entrenamiento que aún esté en el disco
  (`modelos/colab/traidos`): lo copiará si falta o es distinto, comprobará su huella en el destino y solo entonces lo
  borrará del equipo, con las carpetas que queden vacías; la sal de los seudónimos y los preparados se quedan; durante
  la suite o sin Drive no moverá nada.
- RF-177: (usuario, 2026-12-14: «diagnostica qué hueco existe… para entrenar los MADRL») EL SISTEMA contará los
  episodios nuevos de MAPPO-GAT y de MASAC desde los que tenía el último candidato entrenado de cada familia (su
  `dataset_vigente`, aprobado o rechazado), fichero por fichero, y sin candidato todos serán nuevos; nunca desde el
  corte de `vigilancia.json`, que avanza cada vez que el ciclo anota el dataset aunque no se entrene (cambia RF-95
  para estas dos familias). Caso real: 288 episodios de cuatro sistemas daban «0 nuevos, de los 288 con que entrenó».
- RF-178: (2026-12-19: con el espacio abierto, el panel no respondía en 80 s y la web pasaba de 4,7 GB) EL SISTEMA
  abrirá entero, de los informes de flujo, los episodios del gemelo y los datasets preparados, solo el que enseña; de
  los demás usará lo que guardó al leerlos una vez (RF-172).
- RF-179: (21-12: el clic de «Abrir en Colab» lanzó las ocho familias juntas; la web admite un trabajo por carril y
  espacio, siete volvieron con 409 y la pestaña de Colab se quedó en blanco) EL SISTEMA lanzará las familias de un clic
  una tras otra, cada una cuando acaba el trabajo de la anterior, y abrirá Colab cuando acabe la última.
- RF-180: (21-12) EL SISTEMA no volverá a preparar con «Abrir en Colab» una familia cuyo paquete llegó a Drive en las
  últimas 12 horas.
- RF-181: (21-12: una recarga de la página perdió la cola tras el primer paquete) CUANDO la página se recargue con
  familias aún por subir, EL SISTEMA retomará la cola y dará el enlace de Colab al terminar.
- RF-182: (21-12: el corpus de redacción no salió a Colab porque sus fuentes selladas apuntaban a `output/`, mudado a
  `datos/` el 06-12) SI la ruta sellada de una fuente ya no existe, ENTONCES EL SISTEMA la buscará en su sitio de `datos/`
  y exigirá la misma huella.
- RF-183: (21-12: el alumno de órdenes no salió a Colab, «archivo de otra particion»: el corpus v7 se selló donde se
  construyó y se copió a su sitio de datos, con la carpeta original aún en el disco) EL SISTEMA aceptará como partición el
  fichero del propio corpus cuando sus bytes sean los sellados, y la rechazará con otros bytes.
- RF-184: (21-12: el paquete de multitarea, con el mismo dataset ya entrenado, salía en rojo como «Falló») CUANDO el
  dataset de una familia sea el mismo con que ya se entrenó, EL SISTEMA terminará el trabajo sin error, dirá que no hay
  datos nuevos y no subirá nada.
- RF-185: (22-12: el aviso daba «525 episodios nuevos» de la PINN del gemelo y su paquete salía con los mismos 76 del
  28-11) CUANDO EL SISTEMA cuente los datos nuevos de la PINN del gemelo o de la PINN por fases, contará solo los
  episodios que enseñan a ese modelo, desde su modelo en uso; cada episodio se lee una vez, con un tope de tiempo por
  vista, y MIENTRAS queden episodios por revisar el aviso dirá que la cuenta es parcial. Cambia RF-105 y RF-150 en lo que
  cuentan estas dos familias.
- RF-186: (27-12: siete paquetes del 19 al 21-12 sin ningún candidato impedían preparar los nuevos; el de obras exigía 98
  episodios más que los de un paquete que nunca se entrenó) EL SISTEMA comparará el dataset nuevo con el del último
  paquete de la familia que dejó un candidato o que Colab empezó, no con el último preparado; sin ninguno, el paquete
  sale. Cambia, en RF-97 y RF-155, el paquete con que se compara.
- RF-187: (30-12, usuario: «construye el agente de operación con esos límites») EL SISTEMA ofrecerá en Colab la familia
  del agente que opera el conversor (114:RF-177 a RF-186), con su simulador en el código y un paquete que solo lleva la
  duración y el final de cada trabajo de la web, sin nombres.

## Casos límite

- Colab corta la sesión: se retoma desde el punto de control (RF-7).
- El candidato se entrenó con otra revisión del código: se rechaza (RF-10).
- Drive aún baja un resultado a medias: se rechaza con su motivo y se mira otra vez cuando su carpeta cambia (RF-88).
- Drive sin espacio o sin permiso: se dice y no se sube nada.
- Ningún candidato mejora al vigente: no se activa nada (RF-12).

## Fuera de alcance

Entrenar en otra nube que no sea Colab; subir datos sin la confirmación del operador; activar un modelo sin puertas;
decidir la activación con el veredicto del estudio de Colab (RF-48); las medidas con que la puerta local examina al MADRL
(reproducción de la cartera aprobada, exactitud del diagnóstico y recompensa frente a la escalera en un sistema no visto),
que son de la 114 (T56 y T61); descargar los paquetes VNR-GIS oficiales, que es de la 080 (RF-121 solo empaqueta los ya
convertidos).
