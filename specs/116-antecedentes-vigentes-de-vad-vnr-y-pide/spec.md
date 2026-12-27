# Spec 116 — Antecedentes vigentes: el VAD, el VNR y el PIDE nuevos parten del aprobado

Estado: aprobada (2026-12-09: T5 y T6 cerradas, las comparaciones con el VAD y el VNR vigentes: CF, VADMT, VADBT y VADSED emparejados con su causa; falta T7b y T8, el corpus y el dataset de lo publicado) · Fecha: 2026-12-03 · Origen: orden del usuario del 2026-12-03

## Contexto y objetivo

El usuario, 2026-12-03: «también el VAD existe actual, como el VNR; en base de eso, al trabajar uno nuevo se debe tomar
como referencia los cálculos y los archivos; y el PIDE también existe: existen dos PIDE de [la empresa de referencia],
eso debes usar, busca las obras».

Hasta hoy cada estudio (VAD de la spec 108, VNR de la Guía, 108:RF-20 a RF-25, y PIDE de la 072) se calculaba desde
cero. El conversor guardaba las fuentes de la empresa por clase, periodo y huella (`fuentes_empresa`, memoria «ficheros
reemplazables por periodo»), pero no sabía cuál de ellas era el estudio **aprobado** del que parte el siguiente, ni lo
comparaba con él. La 108 lo excluía expresamente («copiar resultados de estudios anteriores: solo se aprende su
estructura»); esta spec no copia: toma el vigente como **referencia rotulada** y obliga a que cada diferencia con él tenga
su causa. La 108 está cumplida y no crece; esta spec la cita.

El inventario de lo que hay en disco (fuera de git, `D:/csg/PM_IMPL/ANTECEDENTES/inventario.md`) halló: las carteras de
obras de los dos PIDE de la empresa de referencia (el de 2021 y el de 2026), el inventario VNR de la última fijación como
base de datos VNR-GIS, y que los libros de cálculo del VAD vigente de esa empresa no están descargados (sí los de otra
empresa del mismo proceso, que valen como plantilla de estructura). Las obras del PIDE como vinculantes y su
reproducción son de la 072 (072:RF-77 a RF-86); esta spec da el catálogo de antecedentes que las alimenta.

## Usuarios / actores

Ingeniero de planificación o de regulación de cualquier distribuidora, desde la web o el CLI; el asistente y los agentes,
que leen los antecedentes con su cita; el revisor que coteja un estudio nuevo con el aprobado.

## Requisitos funcionales (EARS)

### Catálogo de antecedentes

- RF-1: EL SISTEMA guardará cada antecedente de un entregable (PIDE, VAD o VNR) con su entregable, su periodo, la empresa
  de su procedencia, su rol (aprobado, anterior o referencia), su sha256 y la ruta configurada en el equipo, en el
  registro de fuentes del espacio, fuera de git.
- RF-2: CUANDO se registre un antecedente, EL SISTEMA calculará el sha256 de los bytes leídos y no copiará el fichero al
  espacio.
- RF-3: SI un antecedente registrado ya no está en su ruta o su sha256 cambió, ENTONCES EL SISTEMA lo dirá con su ruta y
  su huella registrada, y no lo usará como referencia.
- RF-4: CUANDO se registre un antecedente aprobado de un entregable y una empresa, EL SISTEMA lo marcará vigente y dejará
  el aprobado de un periodo anterior como antecedente no vigente, sin borrarlo.
- RF-5: CUANDO se pida la referencia de un entregable y una empresa, EL SISTEMA dará el aprobado vigente; SI no hay
  ninguno, ENTONCES lo dirá y el estudio seguirá sin referencia.
- RF-6: EL SISTEMA registrará los antecedentes desde un fichero de configuración local con una herramienta de línea de
  órdenes, y el ejemplo versionado de ese fichero no tendrá datos de ninguna empresa.

### Comparación con el vigente

- RF-7: CUANDO se compare un cálculo nuevo con el archivo de cálculo vigente, EL SISTEMA leerá las celdas de resultado
  declaradas en el antecedente y dará de cada una el valor vigente, el nuevo, la diferencia y su estado: igual, con causa
  o sin causa.
- RF-8: EL SISTEMA dará por igual una cifra cuya diferencia relativa no pase la tolerancia declarada, y sin tolerancia
  declarada, 1e-6.
- RF-9: SI una diferencia no tiene causa declarada, ENTONCES EL SISTEMA la marcará «sin causa» y la comparación no dirá
  que el cálculo reproduce el vigente.
- RF-10: EL SISTEMA dará nombradas las cifras del vigente que el cálculo nuevo no tiene y las del nuevo sin pareja en el
  vigente, nunca como cero.
- RF-11: CUANDO se arme la tabla de módulos y costos de un VAD nuevo, EL SISTEMA partirá de los del VAD vigente y aceptará
  un módulo o un costo distinto solo con su causa (nueva resolución de costos, nuevo inventario, cambio de sector
  típico o de norma); sin causa, se queda el vigente y se dice.
- RF-12: EL SISTEMA convertirá el resultado del VAD (por sistema y concepto) y los formatos del VNR (por formato e ítem)
  en cifras con la misma clave que las celdas declaradas del vigente.
- RF-13: CUANDO se emita la comparación de un VAD o un VNR nuevo con su vigente, EL SISTEMA escribirá un libro con cada
  cifra, su diferencia y su causa, y un resumen con cuántas son iguales, con causa y sin causa, y lo dará también como
  cifras del informe del estudio, cada una con su origen.
- RF-14: EL SISTEMA rotulará cada cifra que se tome del vigente con su origen («antecedente», el entregable, el periodo y
  la huella del archivo).

### Agentes y asistente

- RF-15: EL SISTEMA dará a los agentes las obras de cada PIDE registrado como episodios de su almacén, separados por
  fuente y empresa, con la procedencia «pide_aprobado» o «pide_anterior» y sin la etiqueta del motor nativo, para que
  sirvan de casos de reproducción y no entrenen como medida de DIgSILENT.
- RF-16: EL SISTEMA dará al asistente cada antecedente y cada obra de un PIDE registrado como fragmento citable con su
  entregable, su periodo, su empresa, su fichero, su hoja y su fila.
- RF-17: EL SISTEMA no tendrá en el código, en las pruebas ni en la configuración versionada el nombre, el periodo ni las
  rutas de los antecedentes de una empresa (constitución P13, MEJ7-NOMBRES).
- RF-18: (usuario, 2026-12-08: «descarga las resoluciones de sanción con sus multas y los cálculos de las multas; de todas
  las empresas del PIT, VNR y VAD, para hacer un dataset sólido con datos históricos para entrenar todos los componentes
  de la arquitectura de inteligencia artificial»; «para todas las empresas distribuidoras: el conversor es universal y los
  de inteligencia artificial deben operar para todas las empresas») EL SISTEMA reunirá, para todas las distribuidoras y
  todos los periodos, el corpus regulatorio público de Osinergmin: los procesos del PIT (aprobaciones, modificaciones,
  formatos F-100 a F-400), su supervisión (estado de cada elemento por mes: en servicio, concluido sin acta, en ejecución,
  sin avance, y los factores de demora), las liquidaciones anuales (actas de alta y de baja), los procesos del VAD y del
  VNR (VNR-GIS por empresa), y las resoluciones de sanción de la supervisión y del TASTEM con su multa, su fórmula y su
  memoria de cálculo. Cada fichero con su URL, fecha, tamaño y huella, sin descargarlo dos veces; un fichero a la vez y
  sin enviar nada del usuario. De él armará un dataset tabular por empresa, área de demanda, periodo y elemento (obra,
  módulo, año previsto, año real, retraso, estado, sanción) que alimenta a todos los componentes de IA (agentes, oráculo,
  pronóstico, asistente), anonimizado para Colab (113:RF-6).
- Aclaración de RF-18 (usuario, 2026-12-09, permiso de descarga de la web pública del regulador; T7b): el catálogo de lo
  publicado se arma recorriendo el sitio del regulador desde sus páginas índice (procesos del VAD y del PIT, liquidaciones
  y altas y bajas, ciclos del VNR, supervisión mensual del PIT), más las semillas que ninguna página enlaza ya y que el
  sitio confirma; solo a los hosts oficiales del descubrimiento del VNR (080), por https, con la salida `vnr_oficial`
  encendida y cada redirección mirada antes de seguirla. La empresa sale de lo publicado (carpeta o rótulo numerado,
  recurso, nombre del fichero), nunca del código; lo común de un proceso va con la empresa `general`. Con un tope de
  bytes, entra primero el fichero más pequeño de cada clase, empresa y periodo, y lo que no cabe queda contado. Lo que
  otro descargador ya dejó en su ruta no se baja otra vez: se adopta con su huella.
- RF-19: Ningún componente de IA se entrena ni se valida con una sola empresa: el dataset de RF-18 se parte por empresa
  (las de prueba fuera del entrenamiento) para medir que la política vale para cualquier distribuidora.
- RF-20: (2026-12-09, la comparación real del VNR de la empresa de prueba) CUANDO una celda de resultado declarada del
  vigente traiga «suma» (una lista de celdas de su hoja) en vez de «celda», o un «factor», EL SISTEMA tomará como valor
  del vigente la suma de esas celdas multiplicada por el factor, y su cita nombrará todas las celdas y el factor. Caso
  real: el VNR vigente da el de cada sistema eléctrico en tres celdas (MT, BT y SED) y en USD, y el conversor da el
  total del formato C1 en miles.
- RF-21: CUANDO `tools/antecedentes.py --comparar` reciba el libro de formatos del VNR del conversor
  (`vnr/formatos_vnr.xlsx`) o su resultado (`vnr/resultado_vnr.json`), EL SISTEMA sacará de él las cifras del cálculo
  nuevo sin pasarlas a mano: del libro, cada fila con su cantidad («hoja|grupo ítem|cantidad») y su subtotal en miles
  («hoja|grupo ítem|miles»), y el total de cada formato («hoja|total»); del resultado, el total de cada formato. El
  grupo va en la clave porque el ítem se repite entre grupos (A1 es la red aérea MT y la SED monoposte).
- RF-22: (2026-12-09, el VAD vigente de la empresa de prueba) CUANDO un antecedente se registre con sus libros de
  entrada («insumos»: clase y ruta, como los «Inputs VAD» de capex, demanda y OPEX), EL SISTEMA registrará cada uno con
  la huella de sus bytes y sin copiarlo, rechazará el que no esté en disco, y la verificación del antecedente (RF-3)
  dirá cuál cambió o falta, de modo que no sirva de referencia con un insumo distinto del registrado.
- RF-23: CUANDO `tools/antecedentes.py --comparar` reciba el `resultados_vad.json` de la línea del VAD, EL SISTEMA sacará
  de él cada concepto por «sistema|concepto» y «empresa|concepto», y su valor mensual en «…|mensual» (el VAD con la
  anualidad por el factor mensual y el OyM entre 12; el cargo fijo entre 12), porque el vigente publica USD/kW-mes y
  USD/cliente-mes; un concepto sin valor sigue sin valor, nunca cero.
- RF-24: (2026-12-09) CUANDO el concepto de la empresa del `resultados_vad.json` sea un hueco con su parcial ponderado
  (108:RF-155), EL SISTEMA comparará el parcial con la celda del vigente y pondrá su motivo (qué sistemas entran y cuáles
  faltan) como causa declarada de la diferencia; un concepto sin parcial seguirá sin valor y su motivo irá como causa de
  la cifra «solo en el vigente». Las causas de `--causas` se suman y mandan sobre estas.

### Expediente publicado del PIDE vigente

- RF-25: CUANDO se dé el expediente publicado de un PIDE (sus carpetas o sus ZIP), EL SISTEMA leerá en solo lectura sus
  formatos F01 a F15 por el nombre de su fichero, su cartera de obras y sus modelos de DIgSILENT por su huella sin
  abrirlos, y dará la huella del material leído.
- RF-26: SI el expediente no trae un formato, o su libro no se puede abrir o no tiene datos, ENTONCES EL SISTEMA lo dará
  como hueco con su motivo, nunca supuesto ni como cero.
- RF-27: CUANDO se prepare un paquete de los agentes con el coordinador, EL SISTEMA pasará antes al almacén de los
  agentes las carteras de PIDE registradas en el espacio (116:RF-15), sin repetir las ya guardadas, y dirá en el registro
  cuántas entraron y qué fichero ya no está en su ruta.
- RF-28: CUANDO construya el dataset de RF-18 con las siglas del corpus regulatorio, EL SISTEMA unirá cada escritura de
  una empresa en los informes (su sigla, su razón social o su nombre anterior) en una sola empresa con un solo seudónimo.
  (Usuario, 2026-12-15: «¿están bien estructurados, limpios, guardados de forma correcta para aprender?». Los informes
  escribían 25 concesionarias de 30 maneras y una misma podía quedar en entrenamiento y en validación.)
- RF-29: EL SISTEMA guardará una sola fila por cada factor de frenaje de una misma empresa y corte, y dirá en el resumen
  cuántos repetidos quitó.
- RF-30: CUANDO las siglas del corpus nombren empresas de prueba, EL SISTEMA las pondrá en la partición de prueba, y SI
  ninguna empresa queda en ella, ENTONCES lo avisará al construir.

### Los expedientes del corpus, como ejemplos para aprender a hacer un PIT, un VAD, un PIDE y un VNR

Usuario, 2026-12-17: «el fin de la descarga regulatoria es crear el dataset para que se entrenen los MADRL y todas las
familias, para que aprendan a hacer un PIT, VAD, PIDE, VNR; ese es su fin; si no, qué sentido tiene descargarlo». El
corpus tenía 306 comprimidos (85,7 GB) de propuestas, modificaciones y levantamientos de observaciones de todas las
empresas, y el dataset solo leía los 53 informes de supervisión del PIT: ninguno se abría.

- RF-31: CUANDO se construya el dataset regulatorio, EL SISTEMA abrirá cada comprimido (.zip, .rar) del corpus indexado en
  una carpeta temporal fuera de la nube y tomará su entregable (PIT, VAD, PIDE o VNR), empresa y periodo del índice.
- RF-32: EL SISTEMA pasará cada expediente abierto por el lector de su entregable que ya tiene el conversor (los formatos
  del PIT, los F01 a F15 del PIDE, los formatos del VAD, el expediente del VNR) y guardará una fila por obra o elemento
  con su tipo, nivel de tensión, metrado, costo, año de entrada y estado ante el regulador cuando el expediente los trae.
- RF-33: SI un comprimido tiene contraseña, está dañado o no trae ningún formato legible, ENTONCES EL SISTEMA lo dirá en el
  informe del dataset con su dirección de origen y su causa, y seguirá con los demás.
- RF-34: Las filas de RF-32 entrarán en el dataset partidas por empresa como en RF-19, con seudónimo, en una tabla propia
  por entregable, y el paquete de cada familia de IA para Colab las llevará.
- RF-35: CUANDO todas las filas de un comprimido estén en un dataset verificado, EL SISTEMA lo marcará como extraído en el
  índice del corpus con la huella de ese dataset; nunca lo borrará por su cuenta.
- RF-36: EL SISTEMA no volverá a abrir un comprimido marcado como extraído cuya huella no haya cambiado.
- RF-37: CUANDO la web arme un paquete de Colab, EL SISTEMA encontrará el dataset regulatorio vigente sin que el operador
  defina una variable de entorno, en la carpeta de fuentes normativas de su perfil o en la de datos del conversor.

Usuario, 2026-12-17 (ampliación): «los archivos del PIT se han descargado desde el inicio del PIT, de todas las
empresas; todos se deben usar; se debe crear un dataset completo y robusto para que los MADRL y las familias aprendan»
y «el lector debe leer archivo por archivo sin omitir ninguno, porque esos mismos archivos va a tener que hacer el
MADRL y las familias, y el RAG, para el siguiente PIT, PIDE, VAD, VNR». El corpus tenía 3 731 ficheros en disco (PDF,
libros, Word, presentaciones, .pfd, .mpp, planos y capas GIS, bases .bak) y 640 en su índice.

- RF-38: CUANDO se extraiga el corpus, EL SISTEMA recorrerá cada fichero del índice y cada fichero suelto de la carpeta
  del corpus (con su empresa por su carpeta `empresas/<empresa>/`), y cada fichero dentro de cada comprimido, también
  los comprimidos dentro de comprimidos, y dejará de cada uno un registro: leído (con su lector y lo extraído), de
  referencia (un modelo de DIgSILENT, una capa GIS o una base VNR-GIS, con su huella) o no leído con su causa concreta.
  El informe dará la cobertura contada sobre el total, y SI un fichero queda sin registro, ENTONCES la construcción
  fallará diciendo cuál.
- RF-39: EL SISTEMA guardará una sola fila por obra o elemento, enlazada por empresa, entregable, periodo y código, con
  la etapa del expediente (propuesta, observaciones, absolución, prepublicación, aprobación, modificación, liquidación),
  la última etapa y las etapas vistas, y el costo de la primera para medir el ajuste del regulador; con tipos y
  unidades normalizados (año entero, tensión en kV, longitud en km, costo con su moneda) y validada contra el esquema de
  su tabla: la fila que no lo cumple se descarta con su motivo. El informe de calidad dará la cobertura por empresa,
  entregable, periodo y etapa y los nulos por campo.
- RF-40: EL SISTEMA guardará cada fichero leído como documento para el RAG: su texto por página u hoja con su
  entregable, empresa (seudónimo al salir del equipo), periodo, etapa, tipo de documento (formato, informe, anexo,
  plano, modelo, cronograma) y su ruta de origen con seudónimo; y el corpus de conocimiento del asistente (072:RF-89)
  los tomará como fuente opcional, por la partición de su empresa (RF-19).
- RF-41: EL SISTEMA guardará la estructura de cada expediente (qué formatos, secciones y anexos trae y en qué orden,
  con su tipo y su número de páginas u hojas) como ejemplo de cómo se hace un PIT, un PIDE, un VAD o un VNR.
- RF-42: Las tablas de RF-39 a RF-41 saldrán en el paquete de Colab de cada familia con las mismas particiones y
  seudónimos (RF-34), con la huella del dataset en su manifiesto; lo entrenado vuelve al equipo por la vía de la 113
  para ejecutarse en local, y nada se entrena en el equipo.

Usuario, 2026-12-17: «no se debería guardar en Excel, CSV, SQL…», «esa base de datos debe ser incrementable: cada vez
que se creen nuevos módulos para periodos futuros se debe actualizar o incrementar ese dataset para volver a entrenarlo»,
y «debe ser adecuada para que los MADRL, el RAG y las familias la usen en el entrenamiento, con todas las acciones y
observaciones según la tupla del POMDP; además debe pasar la normalización, limpieza y calidad de datos antes de
ingresar a los MADRL».

- RF-43: EL SISTEMA guardará el dataset regulatorio en UNA base SQLite viva (`dataset_regulatorio.sqlite`) en la carpeta
  fija del dataset (RF-37): una tabla por entregable y tipo, columnas con su tipo, la partición y el origen como
  columnas, una clave primaria, la clave natural única e índices por empresa, periodo, entregable, etapa y partición.
- RF-44: CUANDO se actualice la base, EL SISTEMA exportará su versión en una carpeta propia con el Parquet de cada
  tabla y partición (lo que lleva el paquete de Colab), el CSV de cada tabla y los JSONL que leen `leer` y los guiones
  de Colab, y su manifiesto con la huella SHA-256 de cada exportación, que `verificar` comprueba.
- RF-45: EL SISTEMA solo escribirá en Excel el informe de calidad y los resúmenes; una hoja que pase del límite de
  Excel es un error.
- RF-46: CUANDO se construya el dataset otra vez, EL SISTEMA insertará lo nuevo y actualizará lo cambiado por la clave
  natural y la huella de cada fila, marcará de baja lo que ya no trae una tabla suministrada sin borrarlo, y registrará
  la versión con su fecha, lo nuevo, lo cambiado, lo dado de baja, los conteos y la huella; `verificar` comprueba que
  la versión exportada está en la base con esa huella.
- RF-47: Los estudios que el conversor elabora desde la web (`estudios_elaborados`) entrarán solos con `origen =
  conversor`, frente a `origen = regulador` de lo publicado, con seudónimo y sin los nombres que declaran.
- RF-48: La actualización irá en una sola transacción: SI se corta, la base queda en su versión anterior íntegra. EL
  SISTEMA propondrá reentrenar una familia solo cuando la versión traiga filas nuevas o cambiadas desde la del modelo
  en uso, con la regla de 113:RF-95 (`criterios_reentreno`).
- RF-49: ANTES de exportar, EL SISTEMA validará cada fila contra el esquema de su tabla (campos, seudónimo, partición)
  y sus unidades normalizadas (kV, km, USD o PEN declarados).
- RF-50: SI una fila está fuera de su rango físico, trae una fecha imposible, un texto roto por OCR o no pasa el
  esquema, ENTONCES EL SISTEMA la dejará en la tabla `cuarentena` con su causa y no entrará al entrenamiento.
- RF-51: EL SISTEMA calculará las estadísticas de normalización de cada característica (n, media, desviación, mínimo y
  máximo) solo con la partición de entrenamiento, las guardará con la versión y las llevará al paquete de Colab para
  que la carga de los agentes aplique las mismas.
- RF-52: EL SISTEMA dará por versión el informe de calidad (cobertura, nulos, cuarentena y deriva respecto de la
  versión anterior) con su puerta; SI la puerta está en rojo, ENTONCES el paquete de Colab no sale.
- RF-53: EL SISTEMA convertirá las carteras de obras de los expedientes en episodios de decisión (`episodios`, `pasos`)
  con la tupla del coordinador de la 114 (114:RF-124): observación, acción (familias de obra y su escalón), recompensa
  con sus términos (costo y aprobación del regulador), transición al año siguiente y fin; cada episodio con su tarea,
  su agente y su marca (expediente, elaborado por el conversor, medido en DIgSILENT u oráculo), y lo que el expediente
  no trae como faltante, nunca inventado.
- RF-54: EL SISTEMA convertirá en episodios con la tupla del conversor (114:RF-150) cada corrida de la web (su
  macroacción, lo que dejó y cómo terminó) y cada estudio eléctrico que elaboró, con su tarea, su agente y la marca
  «elaborado por el conversor».
- RF-55: EL SISTEMA convertirá en episodios las variantes medidas de la escalera y de las transferencias
  (`variantes_medidas.jsonl`, 087:RF-17) y las correcciones de lo que no converge, con la marca «medido en DIgSILENT» o
  «del oráculo» y el acierto del oráculo como término.
- RF-56: Todo texto de un episodio que no sea una categoría del conversor saldrá con seudónimo; y cada fuente de
  episodios que hoy no deja registros en disco quedará declarada (`episodios_conversor.FUENTES_DE_EPISODIOS`), no
  inventada.
- RF-57: SI el lector de un libro del corpus termina el proceso (un aborto nativo, como una asignación de memoria que
  falla) o no acaba en su plazo, ENTONCES EL SISTEMA registrará ese fichero como no leído con esa causa y seguirá con
  el siguiente, en vez de detener la lectura del corpus. (Corpus real, 2026-12-18: un libro dentro de un comprimido
  pidió 18 GB al lector y la corrida entera murió.)
- RF-58: CUANDO se lea el corpus con OCR, EL SISTEMA reabrirá solo los ficheros cuya lectura guardada tiene un PDF
  escaneado leído sin OCR, y dará por leídos los demás. (Corpus real, 2026-12-18: con OCR página a página la corrida
  leía 135 de 3 731 ficheros en 8 horas; se lee primero sin OCR y luego se vuelve solo sobre los escaneados.)
- RF-59: MIENTRAS se lee el corpus, EL SISTEMA guardará en disco las huellas calculadas cada 25 nuevas, para que una
  corrida cortada sin llegar a su final no obligue a bajar otra vez de la nube todo el corpus. (Corpus real,
  2026-12-18: dos corridas cortadas obligaron a recalcular las huellas de 125 GB.)
- RF-60: DONDE se dé un periodo de prueba, EL SISTEMA pondrá en la prueba las filas de ese periodo de todas las empresas
  por igual, y en el entrenamiento o la validación (por bloques empresa-periodo) las de los periodos anteriores, sin
  apartar a ninguna empresa; y `leer` rechazará una fila de ese periodo fuera de la prueba. (Usuario, 2026-12-18: un PIT
  nuevo se propone aprendiendo de los anteriores de las mismas empresas, y el conversor, MADRL, las familias y el RAG
  son universales: no distinguen empresa ni sistema. Aclara RF-19 en ese modo.)
- RF-61: SI el texto leído de un fichero trae un carácter que UTF-8 no puede escribir, ENTONCES EL SISTEMA guardará su
  lectura con ese carácter cambiado por «?», en vez de abortar la corrida entera. (2026-12-18: un sustituto suelto en el
  texto de un PDF del corpus tumbó la lectura de 3 731 ficheros al guardar.)
- RF-62: DONDE se dé la carpeta de la historia de los planes, EL SISTEMA añadirá al dataset una fila por alternativa (tipos
  de obra, tensión, potencia, longitud, años, costo y si se eligió) y una por observación (temas y conclusión), con la
  tarea a la que pertenecen (PIT o VAD). (Usuario, 2026-12-24: lo extraído de los PIT no llegaba al entrenamiento.)
- RF-63: SI el documento no dice qué alternativa se eligió, ENTONCES EL SISTEMA dejará vacía la elección de todo su grupo,
  en vez de contarlas como rechazadas; y ninguna fila llevará el texto del documento.
- RF-64: CUANDO se actualice la base solo con la historia, EL SISTEMA no dará de baja las filas de las demás tablas.
- RF-65: SI un documento no nombra empresa y sí su área de demanda, ENTONCES EL SISTEMA guardará sus filas a nombre del
  área. (2026-12-24: 162 de 406 alternativas venían de informes del regulador sobre un área entera y se perdían.)
- RF-66: CUANDO se arme el corpus del asistente de conocimiento, EL SISTEMA llevará las observaciones por tema, por periodo y por
  empresa, y cada comparación de alternativas cuya elegida conste, con la partición de su dataset.
- RF-67: CUANDO se lea un informe de absolución del VAD, EL SISTEMA dará cada observación con lo que pide, su análisis y su
  conclusión, aunque el informe no numere sus observaciones, y con el periodo que nombra el propio informe.

## Requisitos no funcionales

Universal: cualquier distribuidora, cualquier periodo; las pruebas usan empresas y cifras inventadas, y las de datos
reales leen la configuración local por `CSG_ANTECEDENTES` (y los expedientes PIDE, por `CSG_EXPEDIENTES_PIDE`). Ningún fichero de una distribuidora entra en git.

## Casos límite

Un antecedente movido de carpeta (otra huella o ninguna). Dos aprobados del mismo entregable y periodo (el último
registrado es el vigente). Un vigente sin celdas de resultado declaradas (la comparación lo dice y no compara). Un VAD
cuyo archivo de cálculo vigente no está descargado (sin referencia, y se dice).

## Fuera de alcance

Descargar de la página del regulador los archivos de un proceso (se registran cuando están en disco). Declarar un
estudio «aprobado». Restaurar bases VNR-GIS: lo hace la vía de las specs 023 y 080. El código de los agentes
(`coordinacion_agentes`), de la card de los agentes: esta spec solo usa su interfaz pública.

## Criterios de finalización

Cada RF citado por una prueba (`grep "116:RF-"`), y la comparación real de un VAD y un VNR con sus vigentes registrados.
