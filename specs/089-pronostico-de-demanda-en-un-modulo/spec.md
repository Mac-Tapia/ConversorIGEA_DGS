# Spec 089 — Pronóstico de demanda en un módulo: datos vivos, limpieza, tres clases y backtest por método

Estado: aprobada (2026-12-05: RF-131 a RF-134, iTransformer en la cabecera por Colab, con el paso en el informe, alimentadores con seudónimo y turno de GPU también para LightGBM, T18; 2026-11-28: RF-122, RF-123, pares de prueba e ingenuo estacional para el estudio de Colab, T20; 2026-11-23: RF-119 a RF-121, paso de ventanas de un multivariante que no cabe, medidas y tiempos, T18, T19; 2026-11-19: RF-116 a RF-118, trazabilidad de la evaluación, T15 a T17; 2026-11-18: RF-115, objetivos ausentes fuera de la pérdida de la GRU, T14) · Fecha: 2026-11-05

## Contexto y objetivo

El usuario, el 2026-11-05: todo lo referido al pronóstico en una sola spec y un solo módulo, con la arquitectura moderna; se trabaja con 2026, y esos datos crecen cada mes con el registro de cabecera y de clientes fijos. Corrigió además los signos en la limpieza para entrenar y pidió usar el histórico 2023–2025 solo como apoyo.

El diagnóstico medido el mismo día: la cabecera no usaba el libro alimentador–medidor; los libros `.xlsb` de clientes daban cero curvas; las escaladas no tenían serie; no había limpieza de medidores congelados ni de atípicos, y el horizonte llegaba a 1 día. Un proyecto anterior de la empresa midió a 28 días un WAPE mediano de 32,7 % con ML recursivo, frente a 21,0 % de un perfil anclado y 17,0 % del semanal: un modelo bueno a un paso pierde el nivel en pocos días.

Cita la 046, la 029 y la 088. La 046 está cumplida y no crece: sus modelos y puertas se usan sin cambios.

## Requisitos funcionales (EARS)

Datos vivos

- RF-1: CUANDO se arme el dataset, EL SISTEMA descubrirá los libros recorriendo las carpetas de cabecera y de clientes.
- RF-2: CUANDO aparezca en la carpeta el libro de un mes nuevo, EL SISTEMA lo incluirá sin ningún cambio de código ni de configuración.
- RF-3: EL SISTEMA obtendrá el rango de fechas de cada serie de sus datos.
- RF-4: CUANDO se arme el dataset, EL SISTEMA dirá los libros leídos con su tamaño y su fecha de modificación.
- RF-5: CUANDO se arme el dataset, EL SISTEMA dirá el último instante con dato de cada clase.

Equivalencia

- RF-6: EL SISTEMA tomará el medidor de cada alimentador del libro alimentador–medidor.
- RF-7: EL SISTEMA clasificará como barra la fila cuyo código empiece por «Barra».
- RF-8: EL SISTEMA clasificará como alimentador la fila de media tensión, hasta 35 kV, que no sea una barra.
- RF-9: EL SISTEMA clasificará como transmisión la fila de más de 35 kV que no sea una barra.
- RF-10: SI una fila no dice su tensión o su medidor, ENTONCES EL SISTEMA la apartará diciendo el motivo.
- RF-11: EL SISTEMA tomará como objetivos de cabecera solo las filas de la clase alimentador.
- RF-12: CUANDO un alimentador tenga varios medidores, EL SISTEMA sumará sus curvas en los instantes comunes.
- RF-13: DONDE el perfil declare la central de un alimentador, EL SISTEMA usará la demanda con la central descontada.

Clientes fijos

- RF-14: EL SISTEMA leerá las hojas de clientes con la disposición «día, hora», con el mes de su libro.
- RF-15: EL SISTEMA leerá la hora «24:00» como las 00:00 del día siguiente.
- RF-16: DONDE el libro de suministros renumere un cliente, EL SISTEMA unirá sus dos códigos en una sola serie con el código actual.
- RF-17: EL SISTEMA asignará cada cliente a su alimentador con el libro de suministros.

Limpieza

- RF-18: CUANDO una serie de cabecera tenga kW negativo en el 95 % o más de sus registros distintos de cero, EL SISTEMA invertirá su kW y su kVAR.
- RF-19: CUANDO se invierta una serie, EL SISTEMA lo anotará en su procedencia.
- RF-20: SI una serie de cabecera tiene kW negativo en más del 5 % y menos del 95 % de sus registros distintos de cero, ENTONCES EL SISTEMA la apartará diciendo el motivo.
- RF-21: EL SISTEMA juzgará el sentido sobre la demanda con la central descontada, si la hay.
- RF-22: EL SISTEMA quitará de la serie para entrenar los tramos de 16 o más registros idénticos y distintos de cero.
- RF-23: EL SISTEMA quitará de las series de cabecera para entrenar los registros con kW cero, porque un corte no es demanda.
- RF-24: EL SISTEMA quitará de la serie para entrenar los atípicos aislados a más de 6 desviaciones robustas de la mediana móvil de los 7 días anteriores.
- RF-25: SI una serie de cabecera tiene más de la mitad de sus registros en cero o sin dato, ENTONCES EL SISTEMA la apartará como no operativa.
- RF-26: EL SISTEMA no rellenará ningún registro quitado.
- RF-27: CUANDO limpie una serie, EL SISTEMA contará en su procedencia los registros quitados por cada causa.
- RF-28: EL SISTEMA no cambiará la curva que usan la calibración y las obras por ninguna regla de limpieza de esta spec.

Clases

- RF-29: EL SISTEMA dará objetivos de kW y kVAR de tres clases: cabecera, cliente y escaladas.
- RF-30: EL SISTEMA calculará la P de las escaladas de un alimentador como su cabecera menos sus clientes fijos en cada instante.
- RF-31: SI ese resto de P es negativo, ENTONCES EL SISTEMA lo dejará en cero.
- RF-32: SI un cliente no tiene dato en un instante posterior a su primer dato, ENTONCES EL SISTEMA dejará ese instante sin dato de escaladas.
- RF-33: EL SISTEMA anotará que la Q de las escaladas incluye los bancos de la red.
- RF-34: CUANDO el cambio de la cabecera y el de la suma de fijas se correlacionen al menos 0,2 mejor con otro desfase, y alcancen 0,5, EL SISTEMA dirá ese desfase sin corregirlo.

Apoyo

- RF-35: DONDE se declare una carpeta de apoyo, EL SISTEMA usará sus registros solo en los instantes anteriores al primer dato de la serie base.
- RF-36: SI la serie de apoyo difiere de la base más de un 2 % en mediana en sus instantes comunes, ENTONCES EL SISTEMA no la usará y lo dirá.
- RF-37: EL SISTEMA no evaluará ningún método sobre instantes de apoyo.

Métodos y backtest

- RF-38: EL SISTEMA hará competir los métodos semanal, perfil calendario y perfil anclado en orígenes sucesivos, con un horizonte de 28 días por defecto.
- RF-39: CUANDO prediga desde un origen, EL SISTEMA usará solo lo observado antes de ese origen.
- RF-40: EL SISTEMA evaluará cada método sobre los registros observados del horizonte, con WAPE, RMSE relativo y sesgo.
- RF-41: EL SISTEMA elegirá el método de cada objetivo en los orígenes anteriores al último.
- RF-42: EL SISTEMA informará el error del método elegido en el último origen, que no intervino al elegirlo.
- RF-43: SI una serie no llega a dos orígenes completos, ENTONCES EL SISTEMA la apartará como historia insuficiente.

Exógenas

- RF-44: DONDE se declare una carpeta de exógenas, EL SISTEMA tratará los días no laborables como domingos en los perfiles.
- RF-45: EL SISTEMA dirá los no laborables de su archivo que no citen una norma.
- RF-46: CUANDO haya temperatura, EL SISTEMA ajustará el residuo del perfil anclado con lo anterior al origen, como un método aparte.
- RF-47: CUANDO prediga con temperatura, EL SISTEMA usará en el futuro su climatología por mes y hora anterior al origen.
- RF-48: EL SISTEMA usará el método con temperatura solo si mejora el WAPE del perfil anclado al menos un 1 % en los mismos orígenes.
- RF-49: CUANDO la temperatura no entre en un objetivo, EL SISTEMA dirá el resultado de esa comparación.

Salida

- RF-50: CUANDO emita un pronóstico, EL SISTEMA dará q05, q50 y q95 de cada instante con el error de los orígenes de elección.
- RF-51: EL SISTEMA marcará cada fila emitida como `pronostico`, con su objetivo, clase, unidad, emisión, horizonte y método.
- RF-52: EL SISTEMA no llevará ningún medidor, alimentador, libro, mes ni año de una empresa en el código.
- RF-55: DONDE se declare una carpeta de apoyo de clientes, EL SISTEMA usará sus registros solo antes del primer dato de la serie base de cada cliente.

Modelos

- RF-56: EL SISTEMA hará competir N-HiTS, NBEATSx, PatchTST, TFT, iTransformer, TimesNet, TiDE, TSMixerx, BiTCN, GRU y LightGBM directo con los perfiles.
- RF-57: EL SISTEMA entrenará cada modelo sobre el resto de la demanda frente al perfil anclado, con los registros de 15 minutos y sin rellenar los que faltan.
- RF-58: EL SISTEMA dará a los modelos como futuro conocido el reloj, los no laborables y la climatología anterior al origen.
- RF-59: CUANDO ajuste un modelo para un origen, EL SISTEMA usará solo lo anterior a ese origen.
- RF-60: EL SISTEMA medirá modelos y perfiles en los mismos orígenes y registros.
- RF-61: SI un modelo falla al ajustar o predecir, ENTONCES EL SISTEMA lo dejará en `ERROR_ENTORNO` con su motivo y seguirá con los demás.
- RF-62: EL SISTEMA entrenará las redes solo en CUDA, sin pasar a la CPU.
- RF-63: EL SISTEMA exigirá para promover un modelo un WAPE ponderado de prueba al menos un 2 % mejor que el del mejor perfil de elección. El origen de prueba es la retención que decide la promoción; entre los modelos que pasan la puerta, el ganador se elige solo con el WAPE de los orígenes de elección.
- RF-64: EL SISTEMA exigirá que su error mediano de la máxima no sea peor que el de ese perfil.
- RF-65: EL SISTEMA exigirá que la cobertura de su intervalo q05–q95 en prueba esté entre 0,85 y 0,95.
- RF-66: SI ningún modelo pasa la puerta, ENTONCES EL SISTEMA dejará el perfil y lo dirá.
- RF-67: EL SISTEMA informará el error de cada método a 1 día, a 7 días y al horizonte.
- RF-68: EL SISTEMA guardará el dataset limpio con su huella y lo reabrirá para entrenar sin volver a leer los libros.
- RF-70: EL SISTEMA guardará las curvas de los objetivos en arreglos, con 16 bytes o menos por registro.
- RF-71: EL SISTEMA calculará la forma del perfil anclado sin sus últimos 28 días, y anclará sumando donde el cociente no sea estable.
- RF-72: SI un cliente lleva más de 45 días sin dato frente al último de todos los clientes, ENTONCES EL SISTEMA lo tomará como dado de baja.
- RF-73: SI faltan los clientes o el libro de suministros, ENTONCES EL SISTEMA no dará escaladas.
- RF-74: EL SISTEMA restará de las escaladas a un cliente apartado como objetivo.
- RF-75: SI un libro no se puede abrir o no se usa, ENTONCES EL SISTEMA lo dirá en los avisos del dataset.
- RF-76: CUANDO la suma de los medidores de un alimentador acabe antes que alguno de ellos, EL SISTEMA dirá hasta dónde llega.
- RF-77: CUANDO el mismo medidor cambie de nombre de canal entre libros, EL SISTEMA unirá sus registros.
- RF-78: SI el balance de la central no cuadra, ENTONCES EL SISTEMA apartará el alimentador diciendo el motivo.
- RF-79: SI una hoja de clientes repite un registro, ENTONCES EL SISTEMA lo quitará y lo contará.
- RF-80: EL SISTEMA elegirá el método sin los orígenes que no tengan datos con que medir.
- RF-81: SI un alimentador tiene clientes fijos, ENTONCES EL SISTEMA no dará escaladas en los instantes anteriores al primer dato de todos los libros de clientes.
- RF-82: SI la cabecera sube menos de la mitad del consumo de un cliente en los 14 días siguientes a su primer dato, ENTONCES EL SISTEMA no dará escaladas de ese alimentador antes de ese dato.
- RF-83: SI la cabecera sube la mitad o más del consumo de un cliente en los 14 días siguientes a su primer dato, ENTONCES EL SISTEMA conservará las escaladas anteriores a ese dato.
- RF-84: SI un cliente consume menos del 20 % de la cabecera en los 14 días siguientes a su primer dato, ENTONCES EL SISTEMA conservará las escaladas anteriores a ese dato.
- RF-85: EL SISTEMA informará el MASE de cada método, con el error de repetir lo de hace una semana como escala, emparejado por fecha.
- RF-86: SI la escala del MASE es cero o no se puede medir, ENTONCES EL SISTEMA dirá que ese objetivo no tiene MASE.
- RF-87: EL SISTEMA calculará la escala del MASE de cada origen solo con los datos anteriores a ese origen.
- RF-88: EL SISTEMA dará en el resumen la mediana del MASE por clase, magnitud y método.
- RF-69: CUANDO haya dos o más modelos evaluados, EL SISTEMA hará competir la media de los tres mejores en elección, con la misma puerta.

- RF-54: EL SISTEMA juzgará el sentido de una serie por sus últimos 60 días, quitará los registros anteriores de sentido contrario y los contará en su procedencia.
- RF-53: CUANDO resuma el backtest por clase, EL SISTEMA dará también el WAPE ponderado por la energía de cada objetivo.

- RF-89: CUANDO se pida entrenar por alimentador (`tools/entrenar_alimentadores_gpu.py`), EL SISTEMA entrenará uno tras otro, en la GPU, los alimentadores pedidos o todos los del libro de equivalencia, con los libros que se le den por argumento y sin rutas fijas; liberará la memoria de la GPU entre uno y otro y retomará los ya entrenados con el mismo modelo. (2026-11-10: el guion de otra sesión fijaba las rutas de los libros de la distribuidora.)
- RF-90: SI un alimentador falla al entrenar, ENTONCES EL SISTEMA seguirá con los demás, lo dirá en el resumen y terminará con código 1; uno sin historia suficiente queda `SIN_HISTORIA` con su motivo. No elige ni promociona modelos: eso es de la competición con su puerta.
- RF-91: CUANDO entrene una red de neuralforecast, EL SISTEMA tomará como mucho una ventana de entrenamiento por día (un paso de 96 registros de 15 minutos) para que las ventanas que la librería copia en la GPU quepan en una tarjeta de 8 GB. (2026-11-12: N-HiTS con 28 días de contexto y de horizonte, una ventana por registro, pidió 285 GiB en la cabecera.)
- RF-92: DONDE una red no quepa en la GPU con el lote pedido, EL SISTEMA le pondrá su tope de lote y lo dirá en el código, en vez de dejarla en `ERROR_ENTORNO` en cada corrida. (2026-11-12: TFT, con 28 días de contexto y de horizonte, no cupo en 4,8 GB ni con lote 4; con lote 1 entrena con 3 GiB.)
- RF-93: CUANDO entrene iTransformer, EL SISTEMA lo hará sin el escalado de la librería, porque el resto ya va dividido por la escala de su objetivo. (2026-11-12: con el escalado robusto, las series sin datos en la ventana dieron «Loss is NaN».)

- RF-94 a RF-106: no se usan en esta rama: los define la T10 de la rama `trabajo/pronostico-reanudable` (d020d13b); al
  fusionarla, esta línea se quita.

### Libros de clientes de formas nuevas (2026-11-13)

El dataset de 2026-11-12 apartó «0225 Pulso e.xlsx» y «0625 Pulso.xlsx» con «sin maestro_lib ni hojas con SUMINISTRO,
FECHA, HORA y EA». Al guardarse perdieron todo su texto: su tabla de textos compartidos solo conserva los títulos de
«resumen»; en las hojas de cada cliente no quedan «día, hora» ni «EA, ERI, ERC, Pot», y la hora vale 0. Los números
sí: el día, la energía de lectura y por su factor, y Pot = 4 × EA. El lector solo reconocía las columnas por su nombre
exacto. El mes ya lo daban la carpeta del año y el nombre (104:RF-27); el traspaso del 2026-11-12 lo daba por fallo.

- RF-107: SI una hoja de un cliente no trae títulos, ENTONCES EL SISTEMA reconocerá sus columnas por su contenido: el
  día, la columna de enteros desde 1 en tramos iguales que parten el día; EA y Pot, el par con Pot = (registros por hora)
  × EA en el 95 % de los registros con energía; y la hora, una columna con horas o, si no la hay, la posición del
  registro en su día.
- RF-108: EL SISTEMA reconocerá las columnas de las hojas de un cliente (suministro, fecha, hora, día, EA, ERI y Pot) por
  sus sinónimos: los genéricos y, delante, los del fichero de alias de la empresa.
- RF-109: CUANDO lee hojas por su contenido o no reconoce su formato, EL SISTEMA lo dirá una vez por libro y formato,
  con el número de hojas, lo reconocido, lo que falta y la huella del formato; una hoja sin ninguna medida se dice como
  sin energía.
- RF-110: CUANDO el operador confirma las columnas de un formato, EL SISTEMA guardará la regla con su huella en la fuente
  de clientes del espacio y la aplicará a todo libro con esa huella sin volver a preguntar.
- RF-111: SI el nombre de un libro no da su mes, ENTONCES EL SISTEMA lo tomará de sus fechas y, si no las trae, del
  nombre de sus hojas dentro del año de su carpeta.
- RF-112: SI las fechas de un libro son de otro mes que el de su nombre, ENTONCES EL SISTEMA usará el de las fechas y lo
  dirá, con los dos meses.
- RF-113: SI un libro «día, hora» trae energía en más días de los que tiene el mes de su nombre, ENTONCES EL SISTEMA lo
  apartará con ese motivo y pedirá su mes.
- RF-114: MIENTRAS lee las curvas de cabecera de una carpeta, EL SISTEMA abrirá cada libro una sola vez para todos
  los alimentadores y sus centrales y lo cerrará antes de abrir el siguiente, de modo que nunca haya más de un libro
  abierto y la memoria no crezca con el número de libros; las curvas, procedencias, avisos y apartados serán los
  mismos que leyendo cada alimentador por separado, con los libros del modificado antes al modificado después. Un
  .xls se lee entero al abrirlo (unas tres veces su tamaño): con una `Cabecera` abierta por libro, cuatro copias de un
  libro de 173 MB pasaban de 2,3 GB (2026-11-15).
- RF-115: (diagnóstico del 2026-11-18, H17, tarjeta C10; Plan Maestro BP-06) MIENTRAS ajusta la GRU de pronóstico, EL
  SISTEMA no contará un objetivo ausente como un dato: los huecos de la serie irán a cero solo en la entrada, y en la
  pérdida un objetivo sin medida no contará (máscara), de modo que un lote sin ningún objetivo medido no ajuste nada.
  No cambia la arquitectura de la red ni obliga a reentrenar o promover modelos.
- RF-116: (auditoría del Plan Maestro PM-02 a PM-05, tarjeta MEJ-089) CUANDO evalúa por orígenes una serie orientada,
  EL SISTEMA dirá en la evaluación que el sentido se decide con los últimos 60 días hasta el último dato y nombrará las
  series y los orígenes en que el sentido juzgado con lo anterior a cada origen, en cortes de 7 días sobre la curva sin
  orientar, es otro. La serie se sigue orientando una sola vez al armar el dataset, como en la emisión, y ninguna cifra
  del backtest ni de la competición cambia. Orientar en cada origen exigiría guardar la curva sin orientar y rehacer la
  limpieza y las escaladas por origen: los registros contrarios ya no están en el dataset guardado.
- RF-117: (MEJ-089) CUANDO guarda el dataset o escribe una evaluación, EL SISTEMA anotará la huella SHA-256 del
  calendario, la del clima y la del registro de series anuales (PBI y población) con que se armó o midió, o vacía si no
  hubo, junto a la huella del dataset: el manifiesto `dataset.json`, el backtest, la competición de modelos y el
  `evaluacion.json` de la proyección anual las llevan.
- RF-118: (MEJ-089) CUANDO ajusta un modelo multivariante de neuralforecast, EL SISTEMA anotará en lo que el ajuste
  devuelve para el registro las exógenas quitadas, las usadas y el motivo «exógenas quitadas en multivariante» (fallo de
  escala de neuralforecast 3.3); un univariante anotará las exógenas que usa.
- RF-119: SI las ventanas de un modelo multivariante no caben en la memoria libre de la GPU con su paso, ENTONCES EL
  SISTEMA usará el menor múltiplo de ese paso, hasta siete veces, con el que caben, y anotará en lo que el ajuste devuelve
  el paso original y el usado; solo si ni así caben dirá que la red no cabe, con la cuenta. Con la 089 T7 (2026-11-23),
  iTransformer y las 84 series de la cabecera pedían 6,69 GiB y quedaban 6,68: sus series no se parten (046:RF-26).
- RF-120: EL SISTEMA informará de cada modelo y de cada perfil, en la prueba y a cada horizonte medido, el MAE y el RMSE en
  la unidad de la serie, el WAPE, el sMAPE, el RMSE relativo al desvío, el sesgo en valor y en porcentaje, el R², el error
  y el desfase en horas de la máxima, la mejora sobre el perfil elegido en los mismos instantes (1 − MAE / MAE del perfil)
  y, con su banda q05–q95, la cobertura, el ancho relativo y la pérdida pinball de cada cuantil. Solo se informan: la
  puerta sigue siendo la de RF-63. Pedido del operador del 2026-11-23: ver todo lo que dice si el pronóstico es verdadero.
- RF-121: EL SISTEMA medirá en cada origen cuánto tarda cada modelo en aprender y cuánto en pronosticar ya entrenado, y
  los perfiles en pronosticar, y los informará por origen, con su mediana y con la del pronóstico por objetivo. Pedido del
  operador del 2026-11-23: en cuánto tiempo pronostica un modelo una vez entrenado.
- RF-122: (113:RF-39, RF-40; orden del usuario del 2026-11-28) CUANDO compita modelos, EL SISTEMA dejará junto a su
  informe, en `<informe>_pares.npz`, lo ocurrido y lo pronosticado en el origen de prueba por cada modelo, el conjunto,
  cada perfil y el ingenuo estacional, serie a serie, y anotará en el informe su nombre y su huella.
- RF-123: EL SISTEMA informará el ingenuo estacional (lo de hace siete días, instante con instante, repitiendo la última
  semana observada) como referencia, con las medidas de RF-120 en la prueba; no entrará en la elección, en el conjunto
  ni en la puerta de RF-63.
- RF-124: (113:RF-77; orden del usuario del 2026-11-29) CUANDO se prepare el pronóstico para Colab, EL SISTEMA armará su
  dataset con la cabecera, los medidores y, si el espacio los tiene, los clientes fijos y sus suministros, y la familia
  competirá cada clase (cabecera, cliente y escaladas) en kW y en kVAR, cada una con su candidato. El 2026-11-29 la
  corrida de Colab solo compitió la cabecera en kW.
- RF-125: SI el perfil declara `calendario_feriados` (el código de su país), ENTONCES EL SISTEMA usará como exógena el
  calendario público de `config/calendarios/<país>/`, con su fuente por fila; sin la clave no supondrá ninguno (P13).
- RF-126: SI el perfil declara `clima` (latitud, longitud, lugar y primer día), ENTONCES EL SISTEMA traerá la
  temperatura horaria de ese punto del archivo público de Open-Meteo (`tools/clima_publico.py`) mientras la salida
  `clima_publico` esté encendida (086:RF-66), la volverá a pedir solo si la que tiene pasa de un día, y SI el servicio no
  responde, ENTONCES seguirá con la ya traída o sin temperatura y lo dirá.
- RF-127: (031:RF-19; orden del usuario del 2026-11-29, «las proyecciones deben ser iguales ya sea para corto y largo
  plazo con las mismas variables exógenas») EL SISTEMA usará las mismas exógenas para el pronóstico de 15 minutos y
  para la proyección anual del PIDE: una carpeta por espacio con el calendario y la temperatura, y el registro de PBI y
  población que declara el perfil en `exogenas_anuales` (`config/exogenas/<registro>/registro_anual.xlsx` y su región),
  con sus huellas en el dataset de cada una. PBI y población entran solo en los métodos anuales (031,
  `RESOLUCION_EXOGENAS`); el calendario y la temperatura, en los de 15 minutos.
- RF-128: EL SISTEMA normalizará el resto de cada serie con una escala que no baje de un cuarto del percentil 95 de su
  magnitud, para que una serie casi siempre en cero (la Q con bancos) no dé restos enormes que desvíen al modelo común
  de todas las series. El 2026-11-29 unas escaladas en kVAR tenían escala nula y LightGBM predijo millones de kVAR.
- RF-129: EL SISTEMA competirá también el conjunto combinado con el perfil elegido, con un peso por tramo del horizonte
  (el primer día, la primera semana y el resto) elegido por su menor WAPE en los orígenes de elección, nunca en el de
  prueba; competirá y pasará la puerta como los demás modelos, e informará sus miembros y sus pesos. El 2026-11-30, en la
  cabecera en kVAR, el conjunto de las redes ganaba al perfil semanal a un día (WAPE 0,145 frente a 0,213) y perdía a 28
  (0,256 frente a 0,241), y ningún modelo pasaba la puerta. Es la combinación de pronósticos de Bates y Granger (1969),
  y las combinaciones estuvieron entre los mejores métodos de la competición M4 (Makridakis et al., 2020).
- RF-130: DONDE se pida `--lightgbm-gpu`, LightGBM entrenará en la GPU por OpenCL con
  los mismos parámetros y, SI la GPU no está disponible, ENTONCES entrenará en la CPU y lo dirá en el registro; la opción
  no llegará a las redes. El 2026-11-30 LightGBM tardaba 500 s por origen con los clientes en los 12 núcleos de Colab
  mientras la A100 esperaba; la rueda de Linux de LightGBM 4.6 trae el aprendiz de GPU por OpenCL. Medido el mismo día
  en el equipo, en la GPU aprende un origen en 113 s frente a 43 s en la CPU, con el mismo WAPE: es una opción y la GPU
  grande de Colab no la pide.
- RF-131: (113:RF-77, RF-83) CUANDO se prepare el pronóstico de la cabecera para Colab, EL SISTEMA competirá
  iTransformer en kW y en kVAR junto a N-HiTS, PatchTST, TFT, GRU y LightGBM, en los mismos orígenes y con las mismas
  medidas, el mismo conjunto y la misma puerta (RF-60, RF-63 a RF-65, RF-69, RF-120, RF-129). Con la 089 T7
  (2026-11-23) iTransformer no cupo en la GPU del equipo y la corrida de Colab del 2026-11-29 no lo llevó; los clientes,
  cientos de series que un multivariante ve a la vez, siguen sin él.
- RF-132: EL SISTEMA anotará en el informe de la competición, por modelo y por origen, lo que su ajuste devolvió para el
  registro: el paso de ventanas con que entrenó y, si se espació (RF-119), el original; las series por lote, la VRAM libre
  y los reintentos, también del modelo que no cupo. Hasta el 2026-12-05 esa cuenta solo quedaba en memoria y el informe
  de la T7 no decía con qué paso se midió una red.
- RF-133: (113:RF-6, RF-23, RF-78; MEJ7-NOMBRES) CUANDO se prepare el pronóstico para Colab, EL SISTEMA dará a cada
  alimentador un seudónimo estable con la sal de este equipo, el mismo en su cabecera, en sus escaladas y en el
  alimentador de cada cliente, y el paquete no llevará el nombre de ningún alimentador ni de la empresa. La puerta local
  (050:RF-65) mide con los pares que trae el candidato sobre el mismo dataset con seudónimos y no necesita deshacerlos.
  Hasta el 2026-12-05 solo los clientes iban con seudónimo y el código de cada alimentador salía tal cual.
- RF-134: (106:RF-2, RF-3, RF-21) DONDE una competición local use la GPU, sea una red o LightGBM con `--lightgbm-gpu`
  (RF-130), EL SISTEMA tomará el turno de GPU de la 106 antes de entrenar; SI corre entera en la CPU, ENTONCES no lo
  tomará. Hasta el 2026-12-05 LightGBM en la GPU entrenaba sin turno, a la vez que la suite o que otro entrenamiento.
- RF-135: (031:RF-10, 050:RF-60, 113:RF-94; auditoría del 2026-12-06) MIENTRAS el ciclo común (050) no tenga un
  conjunto publicado, EL SISTEMA anclará el año base de la proyección de un espacio en el pronóstico activo de ese
  espacio en el registro 043, por clase y magnitud: la emisión que traiga su candidato o, si su método es un perfil de
  esta spec, la máxima del día siguiente a su último dato emitida en la CPU, sin entrenar nada. Hasta el 2026-12-06 la
  proyección solo leía el conjunto del 050, que con 113:RF-94 ya no se publica en el equipo, y lo aprobado de cada
  espacio no lo usaba nadie.
- RF-136: SI el pronóstico activo de un grupo es un modelo sin su emisión ni pesos que reabrir en el equipo, o el espacio
  no tiene ninguno, ENTONCES EL SISTEMA dejará ese grupo con lo medido y dirá por qué en la evaluación; nunca lo
  reentrenará en el equipo para emitirlo (113:RF-94).
- RF-137: CUANDO un pronóstico de Colab pase su puerta local (050:RF-65) y traiga su emisión con las máximas, EL SISTEMA
  la guardará en 043 con su candidato, para que la proyección la use (RF-135).
- RF-138: (113:RF-155; usuario, 2026-12-09: «se va a volver a entrenar todos los modelos en Colab y se debe reemplazar
  por el mejor si existe otro mejor que el actual») CUANDO se prepare el pronóstico para Colab, EL SISTEMA competirá
  todos los candidatos de esta spec: las redes univariantes y LightGBM en las tres clases, y además las multivariantes
  (iTransformer y TSMixerx) en la cabecera; los candidatos irán en la huella del paquete, de modo que el mismo dataset
  con candidatos que nunca compitieron sea otra competición y con los mismos no salga. El ganador entra en uso solo si
  baja el WAPE de prueba del pronóstico activo de su grupo (050:RF-63); si no, sigue el actual. Hasta ese día competían
  cinco de once.
- RF-139: (21-12: un libro de clientes de abril copiado a medias tumbó el paquete de Colab del pronóstico) SI un libro
  de clientes no se puede abrir, ENTONCES EL SISTEMA lo apartará con su motivo en los avisos y armará el dataset con los
  demás libros.

## Fuera de alcance

La proyección a años con variables exógenas, que necesita al menos un año completo y sigue en la 031; las curvas propias de fijas y escaladas en los sorteos de obras, que tocan `obras_pf` y `entrega-087q`; descargar temperatura; corregir el desfase de relojes; PBI y población; panel en la web. Los umbrales de RF-18, RF-20, RF-22, RF-24, RF-34 y RF-36 son propuesta, sin confirmar por el usuario.

## Criterios de finalización

Cada RF citado por una prueba `089:RF-n` y en verde; backtest real de 2026 con `CSG_DEMANDA_DIR`, con sus resultados anotados en las tareas sin datos de la distribuidora.
