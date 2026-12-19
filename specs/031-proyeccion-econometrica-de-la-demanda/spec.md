# Spec 031 — Proyección de la demanda para todos los años del PIDE, con el mejor modelo por métricas

Estado: cumplida (2026-12-16: T13 cerrada con la recalibración de Pisco del 12-12 por la web, la proyección antes de calibrar. 2026-12-05: RF-31 a RF-42, la proyección entra antes de calibrar con el modelo elegido, la tasa manual como opción, y el histórico de 10 años, la energía, la demanda y el factor de carga por sistema con su Tabla N.° 1 de la RM N.° 428-2017-MEM/DM, art. 7; T12 y T14 cerradas; falta T13 en DIgSILENT; 2026-11-23: T5 y T11 cerradas con la corrida en la GPU; RF-30, un año de contexto con relleno; 2026-11-20: RF-24 a RF-26, las redes caben en la GPU, T9; RF-27 a RF-29, horizonte largo en la serie diaria, T10) · Fecha: 2026-11-08 · Origen: usuario, 2026-10-28 (reserva) y 2026-11-08: «primero se deberían pronosticar y esos pronósticos deberían ser usados en cada año de estudio del PIDE» y «deben pronosticar todos los años requeridos en PIDE, pero debe hacer el mejor modelo con las métricas».

## Contexto y objetivo

El PIDE anual ya exige una proyección por carga y año, con huella y evaluación (072:RF-24), pero nada la producía: la 089 emite curvas a 28 días, las obras usan una tasa del perfil y el ciclo común solo hace competir a la GRU. Los pronósticos estaban aislados de los estudios. El objetivo es pronosticar primero, y que cada año del PIDE use lo pronosticado, con el modelo que gane por métricas medidas y nunca por elección fija.

## Requisitos

- RF-1: CUANDO se pida el PIDE de un estudio, EL SISTEMA pronosticará primero todos los años requeridos por ese estudio, antes de abrir sus casos anuales.
- RF-2: EL SISTEMA hará competir en cada clase y magnitud (cliente y escaladas; kW y kVAR) las referencias, los métodos anuales de `proyeccion_mercado`, los métodos de la 089 y los modelos neuronales disponibles, sobre los mismos datos y los mismos orígenes.
- RF-3: EL SISTEMA medirá cada candidato contra lo ocurrido, en orígenes sucesivos, con WAPE, RMSE relativo, sesgo y error de la máxima, cada uno a cada horizonte que los datos permitan.
- RF-4: EL SISTEMA elegirá al ganador por las métricas, con la regla declarada antes de medir, sin mirar la prueba para ajustar, y si ninguno mejora a la referencia ganará la referencia.
- RF-5: EL SISTEMA emitirá con el ganador P y Q de cada carga en cada año del horizonte, en valores absolutos, con su banda q05 a q95 obtenida de los errores medidos, y sin ninguna fila negativa ni imputada.
- RF-6: EL SISTEMA dirá en la evaluación el horizonte pronosticado y el horizonte validado contra lo ocurrido por separado; un año sin validar no se presentará como validado, ni en el informe del PIDE ni en la web.
- RF-7: EL SISTEMA dará por `aceptado` para planeamiento un pronóstico que el operador haya aceptado por orden expresa o que tenga validado todo su horizonte, y dirá en cuál de los dos casos está.
- RF-8: DONDE haya un histórico anual de la propia empresa (Formato 01), EL SISTEMA lo usará para medir el horizonte de varios años; nunca usará el histórico de otra empresa ni de otra fuente.
- RF-9: EL SISTEMA escribirá la proyección y su evaluación con el formato y las huellas que lee `leer_proyeccion_anual` (072:RF-24), sin debilitar ninguna comprobación de ese lector.
- RF-10: CUANDO el ciclo común (050) publique un ganador de pronóstico, EL SISTEMA usará esa versión como punto de partida del año base de la proyección y lo anotará en la evaluación.
- RF-11: EL SISTEMA usará la misma proyección aceptada para el alcance de las obras (042:RF-73) en lugar de la tasa del perfil, y SI no hay proyección aceptada, ENTONCES seguirá con la tasa del perfil y lo dirá.
- RF-12: SI una carga no tiene serie propia, ENTONCES EL SISTEMA la repartirá con la serie de su alimentador en proporción a su potencia instalada, y lo anotará en su fila.
- RF-13: EL SISTEMA aplicará el mismo procedimiento a cualquier distribuidora y fuente, sin nombres, años ni libros fijos en el código.
- RF-14: EL SISTEMA dará el mismo resultado con los mismos datos y semilla, y no escribirá en la calibración, el «Caso base» ni DIgSILENT.
- RF-15: SI la empresa no tiene Formato 01, ENTONCES EL SISTEMA lo construirá con las mediciones históricas de cabecera, por sistema y año, en el formato que lee `leer_formato_01`, con cada año marcado por sus meses medidos; un año incompleto no se presentará como año completo ni se extrapolará sin decirlo.
- RF-16: EL SISTEMA emitirá con el ganador solo los años que tenga validados, y como mínimo el primero; los siguientes crecerán desde ahí con la tasa de largo plazo del perfil (042:RF-86), y cada fila dirá de cuál de los dos viene. Pisco (2026-11-08): la tasa medida seguida 20 años daba 13 365 MW.
- RF-17: CUANDO se pida el pronóstico del PIDE en la GPU en un paso (`tools/lanzar_pronostico_pide_gpu.py`), EL SISTEMA hará competir las redes neuronales con la misma regla de RF-2 a RF-4, proyectará el quinquenio y el largo plazo (5 y 30 años si no se dicen otros) y no fijará ningún ganador. (2026-11-10: el guion de otra sesión ponía TiDE de ganador sin medir.)
- RF-18: SI no hay CUDA o memoria, o faltan los libros y el dataset, ENTONCES EL SISTEMA lo dirá antes de leer nada y no seguirá: ni series inventadas de demostración ni errores de la proyección escondidos.
- RF-19: DONDE el operador cargue un registro de PBI o de población, EL SISTEMA leerá de cada cifra su variable, región, año, valor, unidad, fuente y fecha de publicación, e identificará el registro por la huella sha256 de su contenido, nunca por el nombre del fichero ni por cifras escritas en el código. (Plan Maestro V1, F-06 / BP-07, 2026-11-14.)
- RF-20: EL SISTEMA usará en cada origen de la competición, y en la emisión, solo las cifras publicadas hasta ese corte, y de cada año la última publicada hasta entonces; SI una cifra se publicó después del corte, ENTONCES la rechazará en ese origen y lo anotará.
- RF-21: DONDE haya registro de PBI y población, EL SISTEMA hará competir con la regla de RF-4 un método anual de elasticidad de la demanda por habitante al PBI por habitante y su ablación con solo la población, y ninguno de los dos llevará esas cifras anuales a la malla de 15 minutos.
- RF-22: SI falta la cifra de un año, la región pedida no está en el registro, el registro está vacío o la unidad es desconocida, nominal, sin año base o mezcla años base, ENTONCES EL SISTEMA lo dirá con la variable, la región y el año, y no interpolará ni inventará la cifra.
- RF-23: EL SISTEMA escribirá en la evaluación la huella, las fuentes, el periodo, la región y el corte de publicación del registro usado, con las cifras rechazadas, y no emitirá con un ganador exógeno si el registro que recibe no tiene la huella con que compitió.
- RF-24: CUANDO entrene una red de neuralforecast para el PIDE, EL SISTEMA tomará el número de series por lote de la memoria libre medida en la GPU en ese momento, descontada la red con sus gradientes y Adam, con la cuenta de las ventanas que la librería copia (series × ventanas × (contexto + horizonte) × canales), sin bajar los pasos de entrenamiento ni las ventanas por paso, y soltará la red y la caché de la GPU entre un origen y el siguiente; la evaluación anotará, por origen, el lote usado, lo que pedía cada serie y lo libre. (2026-11-20: con un horizonte de un año a 15 minutos, 32 series por lote pidieron 9,51 GiB a N-HiTS y TiDE y 23,06 GiB en la emisión, en una tarjeta de 8 GiB, y las redes salieron «no disponible».)
- RF-25: SI una red se queda sin memoria en la GPU al entrenar, ENTONCES EL SISTEMA la liberará y reintentará con la mitad de series por lote, y SI no cabe ni con una, o la red sola con sus gradientes y Adam pide más que lo libre (y entonces no se entrena), ENTONCES la dejará `NO_DISPONIBLE` con la causa `memoria_gpu`, lo que pedía y la memoria libre, sin tomarlo por un origen sin historia. (2026-11-20: TFT pidió 24,69 GiB y PatchTST 6,09 GiB con una sola serie: su atención y su cabeza crecen con el horizonte.)
- RF-26: EL SISTEMA abrirá el dataset guardado sin un objeto por registro, dará a la red la tabla en float32, que es como la guarda la librería, y en la predicción solo el último contexto de cada serie, que es lo único que mira la red, para que la competición del PIDE no multiplique la memoria del proceso. (2026-11-20: la corrida ocupaba 7,7 GiB de RAM; abrir el dataset ya ocupaba unos 5.)
- RF-27: CUANDO una red de neuralforecast pronostique un horizonte de más de 31 días, EL SISTEMA la entrenará y la hará predecir sobre la serie diaria de cada objetivo, con el horizonte en días, una ventana por día y un contexto de 364 días o de la historia más larga del origen si es menor (nunca menos de 28 días); hasta 31 días seguirá a 15 minutos, como en la 089. En la competición del PIDE las redes usarán la serie diaria en todos los orígenes y en la emisión, de modo que cada red se mida con una sola resolución y las cuatro (N-HiTS, TFT, PatchTST y TiDE) con el mismo horizonte, el mismo contexto y las mismas series. (2026-11-20, contado con los parámetros de cada red: con un año a 15 minutos TiDE pide 22,69 GiB, PatchTST 24,37, N-HiTS 4,37 y NBEATSx 53,28 entre la red y el optimizador, sin las ventanas, en una tarjeta de 8 GiB; en la serie diaria, 0,26, 0,04, 0,10 y 0,14.)
- RF-28: EL SISTEMA dará a la red, por cada objetivo, dos series diarias: la media del resto de cada día sobre el perfil anclado y la máxima del día menos la del perfil, en la escala del objetivo, con los días de menos de la mitad de sus registros enmascarados; y reconstruirá la curva de 15 minutos del horizonte con el perfil anclado del propio objetivo, estirado en cada día alrededor de su media para que la media y la máxima del día sean las que predijo la red. Así la energía y la máxima de cada mes que lee el PIDE salen de la red, y la forma dentro del día, de la historia del objetivo.
- RF-29: EL SISTEMA anotará en la evaluación, por origen y por red, la resolución, la unidad del contexto y del horizonte, el horizonte en registros de 15 minutos y el número de parámetros de la red.
- RF-30: CUANDO una red entrene o pronostique con la serie diaria (RF-27), EL SISTEMA usará un año de contexto
  (`CONTEXTO_DIARIO_DIAS`) para todas las series, con el relleno inicial de la librería y la máscara de disponibles
  para las que tienen menos historia, y contará ese relleno en la memoria de las ventanas (RF-24). Con la 031 T5
  (2026-11-22) ninguna red emitió el PIDE: la serie más corta tenía 100 días y la red pedía 364. Meta del operador
  (2026-11-23): las series del PIDE, de un año.
- RF-31: CUANDO se carguen o indexen por la web los libros de demanda (cabecera o clientes) o se calculen sus máximas,
  EL SISTEMA encolará en un trabajo aparte, sin DIgSILENT, la proyección anual de cada proyecto del espacio que no la
  tenga para esa medición, con los mismos libros, exógenas, estructura y perfil que el PIDE (RF-1), el año de la
  medición como año base, el corto plazo del perfil y el fin del largo plazo del perfil (o de la metodología); y ANTES
  de calibrar (simular o aplicar el ajuste, los transformadores nuevos, recalibrar el sistema y `tools/sistema_web.py`,
  que pasa por ellos) la asegurará: SI falta, ENTONCES la hará primero y la calibración esperará a que termine. SI ya
  hay una emitida para la misma medición (huella de los libros de demanda, de esos años y de los alimentadores del
  proyecto, todos los que ha calibrado), ENTONCES no la repetirá, y dos pedidos a la vez no la hacen dos veces; y SI
  faltan los libros o el año de la medición, ENTONCES lo dirá: el año 00 se calibra con lo medido y los años siguientes
  irán con la tasa. La calibración y el «Caso base» siguen con lo medido (089:RF-28, RF-14). Usuario (2026-12-05), con
  Pisco calibrado y validado sin proyección anual: «¿de qué sirve que ingrese después de la calibración? Los pronósticos
  deben ingresar antes de la calibración, para cada año en cada caso». RM N.° 428-2017-MEM/DM (prepublicada), art. 7.2:
  el año 00 es el año base.
- RF-32: Los años del corto plazo (la escalera de «Con proyecto», sus casos por año, «Sin proyecto» de los años
  siguientes al «Caso base» y «Cargas nuevas») usarán el pronóstico del modelo elegido por métricas (RF-4), para cada
  alimentador y cliente fijo, aunque no esté aceptado: aceptada (RF-7), validada en todo el corto plazo o validada en
  menos años, y EL SISTEMA dirá cuál en `origen` y `aviso` («validada en N de M años»); la tasa medida en la cabecera
  (029) o la del perfil quedan solo para el alimentador que el modelo no pronosticó, y lo dirá. El largo plazo y el
  PIDE siguen exigiendo RF-7 (RF-11). Usuario (2026-12-05): «es una opción de manual, pero su flujo es usar los
  pronósticos que hizo el modelo elegido».
- RF-33: EL SISTEMA leerá la proyección sin aceptar del proyecto por la huella de su evaluación, con el mismo proyecto,
  modelo y dataset que la evaluación, y SI algo no coincide, ENTONCES no la usará.
- RF-34: EL SISTEMA dará, por alimentador y año del corto plazo, la máxima en kW con que se recalibra cada año: en el año
  0, la máxima medida con que se calibró; en los siguientes, esa máxima por el factor de RF-32 o de la tasa manual
  (RF-40), el mismo que lee la escalera, con su origen y su aviso. Usuario (2026-12-05): «el año base es con la máxima
  del mismo año base, pero los años siguientes se deben calibrar con las máximas de los pronósticos». Art. 7.4.
- RF-35: EL SISTEMA dará la P de cada cliente fijo de un alimentador en cada año del corto plazo: lo calibrado en el año
  0 por el factor de su serie propia; sin ella, por el de la serie de su alimentador; y SI no trae P calibrada, ENTONCES
  repartida con las escaladas de su alimentador en proporción a su potencia instalada (RF-12); sin pronóstico, con la
  tasa del perfil y lo dirá. Usuario (2026-12-05): los años siguientes, «con las cargas en bloque de esos años y las
  fijas también en ese año». Art. 7.3: los grandes consumidores se analizan aparte, cada uno con su serie.
- RF-36: CUANDO se lance «Con proyecto» y no haya proyección para la medición vigente, EL SISTEMA la generará primero,
  con la misma función que RF-31, en vez de caer a la tasa del perfil sin intentarlo.
- RF-37: EL SISTEMA dará la tasa anual de cada alimentador en cada año del corto plazo, con su origen (manual, del
  modelo elegido según RF-32, la medida en su cabecera (029) o la del perfil) y lo dirá; y un valor del año 0 crecerá en
  el año N como V × Π(1 + tasa_k) con la tasa de su propio alimentador. Con ella crecen las SED escaladas que el
  operador actualiza con el libro en bloque y las que reciben una medición nueva (calibradas en el año 0 con su valor
  coincidente en la máxima del alimentador). Usuario (2026-12-05): «una tasa determinada en la proyección de su
  alimentador». Art. 7.3: tasas de crecimiento por sistema.
- RF-38: CUANDO se construya el Formato 01 con la medición de cabecera para una proyección con año base, EL SISTEMA
  tomará como histórico solo los 10 años que terminan en el año base (año 00), ni anteriores ni posteriores. Art. 7.2.
- RF-39: CUANDO se emita una proyección con la estructura de sistemas, EL SISTEMA dará por sistema eléctrico, a nivel de
  lo que entra en media tensión, la energía (MW.h), la demanda máxima (MW) y el factor de carga del año 00 y de cada
  año 01 a 20: el año medido con lo medido en cabecera (máxima coincidente del sistema y su energía, solo de un año
  completo), y los siguientes llevados con la demanda proyectada de sus cargas frente a la medida de la que parten,
  con los factores de carga y de coincidencia medidos (art. 7.7), dichos y sin inventar otros; y la Tabla N.° 1 con
  los años 00, 04, 08, 12, 16 y 20 y su total. SI un sistema no tiene año completo medido, ENTONCES no tendrá fila y
  lo dirá. Art. 7.4 y 7.8.
- RF-40: DONDE el operador escriba en la web una tasa anual de crecimiento para un alimentador o un cliente fijo de un
  proyecto, EL SISTEMA la guardará con su autor y fecha, en fracción y solo entre -20 % y +50 % (SI no, ENTONCES la
  rechazará con 422 y dirá por qué, sin tocar las demás), y la usará en el corto plazo por encima del modelo, con
  origen `manual` y un aviso que muestre la del modelo; la de un cliente manda sobre su serie propia y la de su
  alimentador, y la de un alimentador sobre todo menos la serie propia de sus clientes; un valor nulo la borra y
  vuelve el modelo. Usuario (2026-12-05): «si las proyecciones no tienen todavía histórico sólido, debe haber la
  opción de ingresar en un campo de la web la tasa de crecimiento a mano […] y lo mismo en la tabla cruzada: una
  columna para ingresar las tasas de crecimiento por cliente; todo esto se debe hacer antes de recalibrar».
- RF-41: CUANDO el operador cambie una tasa manual, EL SISTEMA no recalibrará nada por sí solo; la recalibración por año
  tomará las tasas vigentes al lanzarse, con una huella de las tasas de cada alimentador (la suya y las de sus clientes
  fijos) que cambia solo en los alimentadores afectados, para que se recalibren solo esos.
- RF-42: EL SISTEMA dirá por alimentador si su histórico es sólido para el corto plazo (proyección aceptada o validada
  en todo el corto plazo que lo trae) y, si no, el motivo (sin proyección, pocos años o la validación no pasa), para
  que la web proponga la tasa manual; no cambia nada por sí solo.
- RF-43: (un sistema real, 2026-12-05: la proyección anual antes de «Con proyecto» devolvía al trabajo la evaluación
  entera, con la competencia de cada grupo, y el trabajo cayó sin resultado, 027:RF-79) EL SISTEMA devolverá de la
  proyección anual que corre en el proceso del trabajo su referencia y un resumen de su evaluación (estado, aceptación,
  modelo, ganadores, horizontes y años) con la ruta de la evaluación entera, que queda en disco.
- RF-44: SI la proyección anual previa a un estudio no vuelve de su proceso por un error de envío o de memoria, ENTONCES
  EL SISTEMA seguirá el estudio con la tasa, como sin datos (RF-1), y lo dirá con el mensaje que mandó el proceso.
- RF-45: CUANDO la proyección del proyecto deje la Tabla N.° 1, EL SISTEMA la llevará a los formatos y al informe del
  diagnóstico del PIDE; SI hay proyección y no trae la tabla, ENTONCES lo dirá en los avisos.
- RF-46: (Ica, 2026-12-18; modifica RF-31) SI la calibración es una recalibración o la de un proyecto existente, donde
  solo cambian demandas, ENTONCES EL SISTEMA no hará la proyección anual antes de calibrar y lo dirá; la proyección la
  hacen los casos por año y el PIDE, que la usan.
- RF-47: (Ica, 2026-12-18) SI al empezar una orden de sistema hay una proyección anual con la cancelación ya pedida, ENTONCES EL
  SISTEMA no la esperará: tarda en soltar sus libros (44 min) y no usa DIgSILENT.
- RF-48: (Pisco, 2026-12-18; modifica RF-31) SI la medición se carga o se busca para una recalibración de solo demandas,
  ENTONCES EL SISTEMA no encolará la proyección anual.

## Fuera de alcance

Sustituir la física de los estudios; las variables exógenas sin fuente real, que entran solo si el operador las carga; validar años para los que no existe medición.
