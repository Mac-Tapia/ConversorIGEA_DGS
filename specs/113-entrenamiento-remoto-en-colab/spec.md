# Spec 113 — Entrenamiento remoto en Colab con evaluación local

Estado: aprobada (2026-12-05: RF-89 a RF-93, todo listo para que el usuario lance el entrenamiento, T33) · Fecha: 2026-11-26 · Origen: orden del usuario del 2026-11-26 («crear un notebook […] clonar este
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
  y la evaluación locales funcionarán igual, sin error ni aviso que los bloquee.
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
- RF-33: EL cuaderno pedirá a Colab, al abrirse, una GPU A100 con RAM alta.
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

## Requisitos no funcionales

- Reproducible: misma revisión, mismos datasets y misma semilla dan el mismo candidato (salvo el no determinismo de la GPU,
  que se declara).
- Nada de datos ni salidas en el repositorio público (constitución, MEJ7-NOMBRES).
- La web sigue funcionando con el modelo en uso mientras se entrena fuera.

## Casos límite

- Colab corta la sesión: se retoma desde el punto de control (RF-7).
- El candidato se entrenó con otra revisión del código: se rechaza (RF-10).
- Drive aún baja un resultado a medias: se rechaza con su motivo y se mira otra vez cuando su carpeta cambia (RF-88).
- Drive sin espacio o sin permiso: se dice y no se sube nada.
- Ningún candidato mejora al vigente: no se activa nada (RF-12).

## Fuera de alcance

Entrenar en otra nube que no sea Colab; subir datos sin la confirmación del operador; activar un modelo sin puertas;
decidir la activación con el veredicto del estudio de Colab (RF-48).
