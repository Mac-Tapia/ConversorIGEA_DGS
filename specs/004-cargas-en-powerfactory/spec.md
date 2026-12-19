# Spec 004 — Cargas en un proyecto existente de DIgSILENT

Estado: implementada (2026-12-11: RF-128 y RF-129, la tasa en la web y la recalibración en cadena por un rango de tasas, T43 y T44 hechas; RF-130 a RF-136, el carril de cualquier proyecto de DIgSILENT desde la web y el guion, T45 y T46 hechas; falta T47 en DIgSILENT) · antes cumplida (2026-12-03: RF-119 a RF-121, la zona por alimentador en una red unida, con su código y sus pruebas, T40. 2026-11-22: T30 aceptada por el usuario desde la web; todas sus tareas cerradas) · antes implementada (reabierta el 2026-11-20 con MEJ10-FIJAS por orden del usuario: RF-111; y con MEJ11-MAXIMA: RF-112 a RF-116) · antes implementada (2026-11-17: código cerrado; queda T30 en DIgSILENT); antes aprobada (2026-11-14: RF-81 a RF-107, importar y diagnosticar un .pfd, T27 a T31; cumplida el 2026-11-12: RF-72 a RF-80, la ubicación de la carga nueva antes de conectarla; 2026-11-08: T20 en DIgSILENT, un alimentador de prueba con dos cargas nuevas y su transformador al 81 %, aceptado por el usuario; 2026-11-06: faltaba T20, RF-68 y RF-69 del transformador de ficha; antes cumplida el 2026-10-14, verificación RF por RF; RF-58 a RF-61 el 2026-10-21); aprobada el 2026-10-08; cambio «Demanda medida» (RF-22 a RF-41) aprobado el 2026-10-08 · Fecha: 2026-10-08 · Origen: revisión del módulo de cargas del 2026-10-08 · en wt_1012: implementada (2026-12-12, noche: RF-149 a RF-152 con su código y sus pruebas, T58, T60, T61 y T63; T59 cerrada con Ica; falta T62 y T64 en DIgSILENT) · antes implementada (2026-12-11: RF-128 y RF-129, la tasa en la web y la recalibración en cadena por un rango de tasas, T43 y T44 hechas; RF-130 a RF-136, el carril de cualquier proyecto de DIgSILENT desde la web y el guion, T45 y T46 hechas; falta T47 en DIgSILENT) · antes cumplida (2026-12-03: RF-119 a RF-121, la zona por alimentador en una red unida, con su código y sus pruebas, T40. 2026-11-22: T30 aceptada por el usuario desde la web; todas sus tareas cerradas) · antes implementada (reabierta el 2026-11-20 con MEJ10-FIJAS por orden del usuario: RF-111; y con MEJ11-MAXIMA: RF-112 a RF-116) · antes implementada (2026-11-17: código cerrado; queda T30 en DIgSILENT); antes aprobada (2026-11-14: RF-81 a RF-107, importar y diagnosticar un .pfd, T27 a T31; cumplida el 2026-11-12: RF-72 a RF-80, la ubicación de la carga nueva antes de conectarla; 2026-11-08: T20 en DIgSILENT, un alimentador de prueba con dos cargas nuevas y su transformador al 81 %, aceptado por el usuario; 2026-11-06: faltaba T20, RF-68 y RF-69 del transformador de ficha; antes cumplida el 2026-10-14, verificación RF por RF; RF-58 a RF-61 el 2026-10-21); aprobada el 2026-10-08; cambio «Demanda medida» (RF-22 a RF-41) aprobado el 2026-10-08 · Fecha: 2026-10-08 · Origen: revisión del módulo de cargas del 2026-10-08

## Contexto y objetivo

El módulo de cargas actualiza demandas por SED y crea cargas nuevas en un proyecto de
DIgSILENT que **ya existe**, importado antes desde un DGS. Hoy depende de la conversión:
arma cada plan con el modelo del TXT o la MDB cargado en la web, y no se puede usar si el
alimentador no está en las entradas de ese espacio. El usuario lo aclara: es un módulo
aparte, que no tiene nada que ver con la conversión ni con la reconstrucción. Trabaja
sobre el proyecto de DIgSILENT y los Excel del operador; una demanda se actualiza si la
SED existe y, si no existe, se omite.

La revisión del 2026-10-08 encontró además fallos que este rediseño corrige:

- La línea de enlace de una carga nueva se creaba con R y X a cero si su tipo no estaba
  en el proyecto.
- La carga nueva se escribía con P, Q, cos φ y S a la vez, que en modo P–cos φ hace que
  DIgSILENT recalcule P y pierda el valor; sin releer y sin el signo de Q.
- El lote dejaba un escenario por alimentador, que nunca pueden estar activos a la vez, y
  creaba las cargas nuevas con ese escenario activo.
- El flujo de un alimentador escribía en la red base, sin variación ni vuelta atrás.
- Cancelar mataba el proceso a mitad de un alimentador.
- Nombres de 40 caracteres con la hora al minuto: se repetían, y deshacer buscaba por
  nombre y podía borrar el trabajo de otra ejecución.
- 22,9 kV, 0,22 kV y 60 Hz como valores por defecto de una empresa (constitución P13).

## Usuarios / actores

- Ingeniero de planificación que, desde la web, actualiza demandas o conecta cargas
  nuevas en un proyecto de DIgSILENT, en uno o en varios alimentadores.
- DIgSILENT PowerFactory 2024, por su API de Python, en el carril `powerfactory`.

## Historias de usuario

- H1: Como ingeniero quiero actualizar en bloque las demandas por SED de los
  alimentadores que elija de un proyecto de DIgSILENT, para estudiar la red con la
  demanda nueva sin volver a convertir.
- H2: Como ingeniero quiero conectar cargas nuevas en ese proyecto, una o muchas, para
  evaluar su efecto en la red existente.
- H3: Como ingeniero quiero que todo quede en una variación nueva, para activarla,
  compararla o borrarla sin tocar la red base.

## Requisitos funcionales (EARS)

Proyecto

- RF-1: EL SISTEMA trabajará sobre un proyecto existente de DIgSILENT que elige el
  operador, sin necesitar entradas cargadas ni convertidas en la web.
- RF-2: CUANDO el operador lee los proyectos, EL SISTEMA listará los proyectos de
  DIgSILENT y, de cada uno, sus alimentadores.
  *Cambio del 2026-10-09:* sustituido por la spec 005, RF-11 a RF-16: se listan solo los
  proyectos de la carpeta de importación.
- RF-3: CUANDO se aplican cambios, EL SISTEMA los grabará en una variación nueva del
  proyecto, con una etapa propia que graba, sin escribir en la red base.
- RF-4: EL SISTEMA dará a cada variación un nombre que no exista ya en el proyecto.
- RF-5: EL SISTEMA aplicará igual un alimentador que varios: un alimentador es un lote
  de uno.

Actualización de demandas

- RF-6: CUANDO una fila de demanda coincide con una sola carga de SED del alimentador
  elegido, EL SISTEMA actualizará su demanda.
- RF-7: SI una fila no coincide con ninguna carga del alimentador, ENTONCES EL SISTEMA la
  omitirá, la listará en el informe y seguirá con las demás.
- RF-8: SI un código coincide con más de una carga del mismo alimentador, ENTONCES EL
  SISTEMA la omitirá como ambigua y lo informará.
- RF-9: CUANDO escribe una demanda, EL SISTEMA escribirá solo los datos de entrada del
  modo de la carga, con el signo de Q, y releerá el valor efectivo.

Carga nueva

- RF-10: CUANDO una fila de carga nueva indica una barra del alimentador, EL SISTEMA la
  conectará a esa barra.
- RF-11: SI la fila no indica barra, ENTONCES EL SISTEMA la conectará a la barra del
  alimentador más cercana a sus coordenadas, según la posición GPS de las barras del
  proyecto.
- RF-12: EL SISTEMA usará para la línea de enlace el tipo de línea de la fila si existe en
  el proyecto y, si no, el tipo de una línea que llega a la barra de conexión.
- RF-13: EL SISTEMA tomará la tensión de media de la barra de conexión, la de baja de la
  fila o de un transformador de SED del mismo alimentador, y la frecuencia del proyecto.
- RF-14: CUANDO crea la carga, EL SISTEMA la escribirá como una demanda (RF-9) y la
  dibujará en el diagrama del alimentador si la barra de conexión está dibujada.
- RF-15: SI la carga nueva ya existe en el alimentador, ENTONCES EL SISTEMA no la creará
  otra vez y lo informará.
- RF-16: SI una carga nueva no se puede conectar, ENTONCES EL SISTEMA la omitirá con el
  motivo y seguirá con las demás.

Ejecución e informe

- RF-17: CUANDO el operador pide simular, EL SISTEMA informará qué coincide, qué se
  omitiría y dónde se conectaría cada carga nueva, sin escribir en el proyecto.
- RF-18: CUANDO termina de aplicar, EL SISTEMA ejecutará el flujo de carga con la
  variación activa e informará si converge y las tensiones extremas.
- RF-19: SI se cancela, ENTONCES EL SISTEMA terminará el alimentador en curso y no
  empezará otro.
- RF-20: EL SISTEMA dejará un informe por alimentador con las demandas actualizadas
  (antes y después), las omitidas y ambiguas, las cargas creadas y las no creadas.
- RF-21: SI un alimentador falla, ENTONCES EL SISTEMA seguirá con los demás.

Demanda medida (cambio aprobado el 2026-10-08)

El operador prepara las demandas con cuatro libros del área comercial y de medición:
medidor por alimentador, medición de cabecera (una hoja por medidor, exportación de los
medidores con registros cada 15 min), suministros (código actual, anterior, SED y
radial) y clientes importantes del mes (hoja resumen). Hoy los cruza a mano. La demanda
medida es una parte más del mismo módulo, junto a las que ya tiene: conectar una carga
nueva, conectar cargas nuevas en bloque y actualizar demandas en bloque (RF-1 a RF-21),
que no cambian. En esta iteración la demanda medida se extrae, se muestra y se descarga;
todavía no rellena el libro de demandas.

- RF-40: EL SISTEMA ofrecerá la demanda medida en la misma pestaña que la carga nueva,
  las cargas nuevas en bloque y la actualización de demandas en bloque.
- RF-41: EL SISTEMA mantendrá la carga nueva, las cargas nuevas en bloque y la
  actualización de demandas en bloque como las definen RF-1 a RF-21, con o sin demanda
  medida.

- RF-22: CUANDO el operador escribe un código de alimentador, EL SISTEMA mostrará cada
  código de medidor que le asigna el libro de medidores por alimentador.
- RF-23: SI el alimentador no figura en el libro de medidores, ENTONCES EL SISTEMA lo
  dirá y dejará escribir el código de medidor a mano.
- RF-24: CUANDO hay un código de medidor, EL SISTEMA buscará su hoja en todos los libros
  de medición de cabecera indicados, comparando el código sin distinguir mayúsculas,
  espacios ni separadores.
- RF-25: SI un medidor está repartido en varias hojas, una por magnitud, ENTONCES EL
  SISTEMA unirá sus registros por la fecha y hora de cada uno.
- RF-26: EL SISTEMA reconocerá las columnas de la medición por su nombre, en cualquier
  posición y con sus variantes (`kW tot`, `kW tot mean`, `PF sign tot us`, `PF lag
  mean`, `Pot Aparente`…).
- RF-27: EL SISTEMA dará, por cada medidor, el kW máximo y la fecha y hora en que
  ocurrió.
- RF-28: EL SISTEMA dará el kVAR, el kVA y el FP del mismo registro que el kW máximo, sin
  buscar sus propios máximos.
- RF-29: SI el alimentador tiene varios medidores, ENTONCES EL SISTEMA dará el resultado
  de cada medidor por separado, sin sumarlos.
- RF-30: SI el registro del máximo no trae kVA o FP, ENTONCES EL SISTEMA los calculará
  con su kW y su kVAR y los marcará como calculados.
- RF-31: EL SISTEMA no tomará como máximo un registro cuyo kW esté vacío o no sea un
  número.
- RF-32: SI un medidor no está en ningún libro de cabecera, o su hoja no tiene columna de
  kW, ENTONCES EL SISTEMA lo dirá, con el libro y la hoja si los hay, y seguirá con los
  demás medidores.
- RF-33: CUANDO el operador elige un libro de suministros, EL SISTEMA leerá de cada
  suministro el código actual (`Suministro Act`), el anterior (`Suministro`), la SED y
  el radial.
- RF-34: CUANDO el operador elige un libro de clientes importantes, EL SISTEMA leerá su
  hoja resumen encontrando la fila de cabecera y las columnas por nombre, en los dos
  formatos conocidos (`Nis`, `EA`, `ERI`, `Pot` y `SUMINISTRO`, `EA_TOTAL`, `ERI_TOTAL`,
  `POT_MAX`).
- RF-35: EL SISTEMA cruzará cada cliente importante con el libro de suministros por el
  código actual y, si no coincide, por el anterior, e indicará por cuál cruzó.
- RF-36: EL SISTEMA dará de cada cliente cruzado su SED, su radial, EA, ERI y potencia
  máxima. (Cambiado el 2026-10-09: el filtro por alimentador lo fija RF-43.)
- RF-37: SI un cliente importante no cruza con ningún suministro, o cruza sin SED,
  ENTONCES EL SISTEMA lo listará aparte con el motivo.
- RF-38: CUANDO el operador lo pide, EL SISTEMA descargará en un libro Excel la máxima
  demanda de cabecera y los clientes cruzados y no cruzados.
- RF-39: EL SISTEMA aceptará los libros por subida o, en local, por ruta del servidor; los
  de cabecera también como carpeta, de la que leerá todos los `.xls`, `.xlsx` y `.xlsb`.

Cambio del 2026-10-09, pedido por el operador al usarla con los libros reales:

- RF-42: CUANDO hay libro de medidores, EL SISTEMA ofrecerá en el código de alimentador
  una lista desplegable con sus alimentadores, sin repetir, en la que se puede escribir
  para buscar.
- RF-43: CUANDO el operador cruza los clientes después de buscar una máxima, EL SISTEMA
  mostrará solo los clientes cuyo suministro tiene por radial el alimentador de esa
  máxima, dirá cuántos de otros alimentadores no muestra y dejará aparte los que no
  están en el libro de suministros, porque no se sabe de qué alimentador son.

Cambio del 2026-10-09, visto con el alimentador IN191 de Ica: su libro de medidores da
«IN191_V18 Y IN191_V119»; en el libro de cabecera `IN191_V18` es solo el kW, `IN191_V19`
el kVAR y `IN191_V20` el kVA (canales del medidor `IN191`), y `IN191_V119` no existe.

- RF-44: SI la hoja de un medidor trae el kW pero le falta el kVAR o el kVA, ENTONCES EL
  SISTEMA los tomará, por la fecha y hora del registro del kW máximo, de las hojas de una
  sola magnitud del mismo medidor (`<medidor>_<sufijo>`) o de sus canales hermanos
  (`<base>_<sufijo>`, con la base con algún dígito), y nombrará esas hojas.
- RF-45: SI un medidor no tiene hoja pero es un canal de un medidor que sí la tiene, y otro
  medidor del mismo alimentador ya da ese medidor, ENTONCES EL SISTEMA dará un solo
  resultado, con un aviso que nombre el canal que no está.
- Aclaración de RF-45 (26-11): también una hoja de una sola magnitud sin kW (el kVAR de «IN111_V18 Y IN111_V19») que
  otro medidor pedido del mismo alimentador ya toma por RF-44 se junta con él y se dice; antes salía como error «sin
  columna de kW».

Cambio del 2026-10-12, pedido por el operador al escribir una carga nueva a mano: el
formulario pedía a la vez kW, kVAR, kVA y FP, y la barra antes que las coordenadas.
Además, en un proyecto convertido la barra de BT de cada SED tiene el GPS de su nodo de
MT, así que la «barra más cercana» podía ser una de 0,38 kV; y la SED nueva quedaba sin
GPS, fuera de su sitio en el diagrama geográfico.

- RF-46: EL SISTEMA pedirá en el formulario de una carga nueva la demanda como potencia
  activa (kW) y factor de potencia; el kVAR y el kVA quedan solo en el libro.
- RF-47: EL SISTEMA pedirá en el formulario la ubicación por coordenadas (Lat/Lon o
  CoordX/CoordY) y dejará la barra, el alimentador, el tipo de línea y la tensión de baja
  como opciones que se despliegan.
- RF-48: CUANDO busca la barra más cercana a una carga nueva, EL SISTEMA considerará solo
  barras de más de 1 kV y, a igual distancia, preferirá la de la red a la interna de una
  SED.
- RF-49: CUANDO crea una carga nueva, EL SISTEMA escribirá en su SED, sus barras y su
  carga el GPS de la fila o, si la fila no lo trae, el de la barra de conexión.

Cambio del 2026-10-12, con un libro de planificación de cargas nuevas de SI293 (hoja
«DemandaNUEVA»): cabecera `DESCRIPCION`, `DEM PROY (KW)`, `TRONCAL`, `BARRA`, `SISTEMA`,
`SUBESTACIÓN`, `COORDENADAS UTM (X)`, `COORDENADAS UTM (Y)`. Sin columna SED la hoja
entera se rechazaba; tampoco trae el kVA del transformador, y su «BARRA» es la de la
subestación, no una barra del proyecto.

- RF-50: SI la barra indicada en la fila no está, o está en varios, de los alimentadores
  elegidos y la fila trae coordenadas, ENTONCES EL SISTEMA conectará la carga a la barra
  más cercana por GPS y lo anotará en la carga creada; sin coordenadas, no la creará.
- RF-51: EL SISTEMA reconocerá en el libro de cargas nuevas, además de los alias, las
  columnas cuyo nombre termine en kW o kVAR como demanda, las que contengan «UTM» o
  empiecen por «coord» y terminen en X/Este o Y/Norte como CoordX/CoordY, y «TRONCAL»
  como alimentador.
  (2026-11-25) La llamada de nota pegada a la unidad («DEM PROY (KW)2») no impide reconocerla; y si ninguna
  columna es la demanda, EL SISTEMA lo dirá una vez con la cabecera leída, no una vez por carga.
- RF-52: SI una carga nueva no trae kVA_instalado, ENTONCES EL SISTEMA tomará la menor
  potencia normalizada (IEC 60076-1, serie R10) que cubra su demanda y lo anotará en los
  avisos del plan.
- RF-53: SI el libro no trae columna SED, ENTONCES EL SISTEMA nombrará cada carga por su
  descripción (`DESCRIPCION`, `nombre`, `proyecto`, `cliente`) y, si tampoco la tiene, por
  su hoja y su fila, con un aviso.

Cambio del 2026-10-12 (spec 006, RF-27): con el escenario de operación activo, la
potencia de las cargas que manda es la del escenario, no la de la variación; las
demandas grabadas solo en la variación no se veían en la cabecera.

- RF-54: CUANDO actualiza demandas, EL SISTEMA las grabará también en el escenario de
  operación del caso en que escribe, si lo tiene.
- RF-55: MIENTRAS existan los tres casos de la spec 011, EL SISTEMA grabará las demandas
  también en el escenario de «Con proyecto» y no en el del «Caso base».

Nombre del cliente en el cruce (usuario, 2026-10-17: «en la tabla matriz cruzada debe
integrar una columna de nombre del cliente»)

- RF-56: EL SISTEMA leerá el nombre del cliente de la columna «Cliente» (o «Nombre»,
  «Razón social») de la hoja resumen de clientes importantes, si la tiene.
- RF-57: EL SISTEMA mostrará el nombre del cliente en la tabla del cruce de la web y en su
  Excel; SI el libro no trae nombre, ENTONCES la celda quedará vacía.

Descubrimiento universal del libro de suministros (usuario, 2026-10-21: «nada debe estar
fijado como el anterior; debe ser flexible y adaptable»)

- RF-58: CUANDO el operador indique una carpeta de suministros, EL SISTEMA identificará los
  libros compatibles por su contenido y extensión, sin depender del nombre del archivo.
- RF-59: SI la carpeta contiene varios libros compatibles, ENTONCES EL SISTEMA elegirá sin
  bloquear el que tenga más suministros actuales; en empate, más registros y el más reciente.
- RF-60: DONDE el operador indique un libro de suministros explícito, EL SISTEMA usará ese
  libro durante toda la operación, incluidas las reconstrucciones recursivas.
- RF-61: EL SISTEMA aplicará la misma regla de descubrimiento en el núcleo, la API web, la
  interfaz y el guion de calibración por sistema.

Cada libro en su hueco (usuario, 2026-10-22: los libros de clientes importantes de mayo a
septiembre, subidos en «Suministros», se tomaban por libros de suministros porque una de sus
hojas trae SUMINISTRO y SED, y el cruce elegía uno de ellos como tabla de suministros)

- RF-62: EL SISTEMA reconocerá como libro de clientes importantes el que tenga una hoja
  «resumen» con la columna del código del cliente, y no lo tomará como libro de suministros
  aunque tenga columnas de suministro y SED.
- RF-63: SI una carpeta o una subida de suministros contiene libros de clientes importantes,
  ENTONCES EL SISTEMA los dejará fuera de los candidatos y lo dirá en el hueco de
  suministros, nombrándolos y diciendo que van en «Clientes importantes».
- RF-64: SI en el hueco de suministros no queda ningún libro de suministros (solo de
  clientes, o uno que no se puede leer), ENTONCES EL SISTEMA no rechazará la subida ni la
  ruta: guardará el hueco sin libro elegido, con el aviso, y lo tratará como si faltaran los
  suministros (las SED se escalan con el factor de escala). Usuario, 2026-10-22: «no
  debería rechazar por nada».
- RF-65: SI en la fuente de clientes importantes hay un libro cuyo mes no sale del nombre y
  que no tiene hoja «resumen», ENTONCES EL SISTEMA no lo activará para ningún mes y lo dirá
  en su fila del índice; los libros cuyo mes sale del nombre siguen sin abrirse (013:RF-2).
- RF-66: CUANDO el libro de clientes importantes traiga las hojas de 15 minutos de sus
  clientes (hoja «maestro_lib»: número de suministro → hoja, con FECHA, HORA, EA, ERI y
  POT), EL SISTEMA buscará en la hoja de cada cliente cruzado el registro en que se dio su
  POT y escribirá su kVAR con el ERI de ese mismo registro (ERI × 4), y dirá la fecha y
  hora; sin hoja o sin ese registro, su kVAR sigue con el ERI/EA del mes (RF-6). Con su
  registro, el FP de la SED fija es el de la EA y el ERI de esa fecha y hora, sin llevarlo
  al mínimo de 015:RF-62, que solo vale para el cociente del mes; las escaladas siguen con
  el FP del perfil (0,98 en Empresa A, 015:RF-54) (usuario, 2026-10-28).
- RF-67: CUANDO el objetivo del alimentador tenga su fecha y hora (el instante de su barra de
  60 kV, 022:RF-84, o su propia máxima), EL SISTEMA tomará de la hoja de 15 minutos de cada
  cliente fijo el registro de ese mismo instante, con su kW (EA × 4) y su kVAR (ERI × 4), en vez
  de su POT del mes: sumar la POT de cada cliente, cada una de un día, dio en NA293 9 261 kW de
  fijas frente a 7 876 medidos y Nasca dejó de cuadrar (DIgSILENT, 2026-10-28). Sin ese
  registro, RF-66.
- Aclaración de RF-52 (2026-11-06): la serie R10 que cubre la demanda al 100 % solo vale sin
  fichas de transformadores en el perfil. En PE192 dejó el transformador del Vivero Los Viñeros
  (233 kW, 245,5 kVA) en 250 kVA, al 102,9 % en DIgSILENT, y el informe de estudio concluyó «se
  requieren obras adicionales» por un transformador del cliente; con fichas manda RF-68.
- RF-68: SI una carga nueva no trae kVA_instalado y el perfil trae fichas de transformadores
  (`calibracion.transformadores_sed`), ENTONCES EL SISTEMA le pondrá, al crearla en DIgSILENT,
  el transformador de la misma regla que las SED sobrecargadas (020:RF-6, RF-7): la menor
  potencia de la tabla de su tensión primaria con la máxima en el umbral del perfil o por
  debajo y, por encima de la mayor de la tabla, unidades iguales en paralelo; y lo dirá en el
  informe de la carga con su potencia, sus unidades y su carga prevista.
- RF-69: CUANDO el conversor cree el tipo del transformador de una carga nueva y la tabla de
  fichas del perfil para su tensión primaria tenga esa potencia, EL SISTEMA escribirá en el
  tipo los Po, Pc, Io y uk de la ficha, con el nombre de los tipos de ficha (020:RF-21), en
  vez de copiar otro tipo del alimentador y escalar sus pérdidas; sin ficha para esa
  potencia, o con menos de tres fases, se hace como antes y se avisa.
- Aclaración de RF-68 (2026-11-06): la máxima del umbral se cuenta con la corriente a la tensión
  mínima de los estudios del perfil (`estudios.tension_min_pu`, la más baja de las normas de sus
  alimentadores), porque DIgSILENT mide la cargabilidad por corriente. En PE192 los transformadores
  elegidos al 80 % a tensión nominal quedaron al 83,5 % (PTAR, 4 × 630) y al 81,3 % (vivero, 315)
  con la baja a 0,96 p.u.; sin ese límite en el perfil, se cuenta a la nominal y se avisa.
- RF-70: SI una carga nueva trae kW y no trae kVAR ni FP, ENTONCES EL SISTEMA le dará el FP del perfil de la empresa
  (`calibracion.factor_potencia_cargas`) y lo dirá en un aviso con la Q que resulta; sin ese FP en el perfil, la Q queda en
  cero y también se avisa. Usuario (2026-11-07): con Q = 0 las tensiones de una carga nueva salían optimistas; ningún FP
  se supone sin perfil (constitución, P13).
- RF-71: CUANDO la hoja resumen del libro de clientes no traiga el nombre del cliente, EL SISTEMA tomará el de la columna
  del nombre del cliente del libro de suministros (`nombre_cliente`) del suministro con que cruzó; el del libro mensual, si
  lo trae, manda. Cambia RF-57: la celda queda vacía solo si ninguno de los dos lo trae. (Usuario, 2026-11-12: la tabla
  cruzada de PA297 mostraba «—» en «Cliente».)

La ubicación se comprueba antes de conectar (web del usuario, 2026-11-12): en «3.2 · Una carga nueva» se escribió SE0001
de PA297 (1 500 kW) con Y = 476 517, un dígito de menos (la real, hacia 8 476 517). El punto pasó a GPS cerca del Polo
Sur, se conectó «al nodo de media más cercano» con una línea de miles de km, el flujo de «Cargas nuevas» no convergió y,
al volver a aplicar, la carga mal puesta se reutilizó por su nombre (014:RF-24).

- RF-72: CUANDO una carga nueva trae coordenadas, EL SISTEMA medirá, antes de crear ni conectar nada, la distancia de su
  punto al nodo de media más cercano de su alimentador con las coordenadas de la red convertida, y la dará en la web y en
  el informe («a N m del nodo X»).
- RF-73: SI ese punto queda más lejos de su nodo más cercano que el radio del propio alimentador (la mayor distancia de
  sus nodos a su centro) más otro radio de margen, o que el tope del perfil (`cargas_nuevas.distancia_max_al_nodo_m`),
  que manda, ENTONCES EL SISTEMA rechazará la fila con un error que diga a cuánto queda y de qué alimentador, sin
  ninguna distancia fija de una empresa (P13).
- RF-74: CUANDO rechaza una fila por RF-73, EL SISTEMA propondrá en el error la corrección que deja el punto dentro de la
  zona y más cerca de un nodo —un dígito de más o de menos en X o en Y, X e Y intercambiadas, o Lat y Lon
  intercambiadas— con la distancia y el nodo que quedarían, y no la aplicará sin el operador.
- RF-75: SI la red convertida no da la geografía del alimentador de una fila con alimentador (TRONCAL), ENTONCES EL
  SISTEMA hará la comprobación de RF-72 y RF-73 en DIgSILENT, con las barras de media con GPS de ese alimentador, antes
  de crear la carga; sin TRONCAL manda 007:RF-31.
- RF-76: SI una carga nueva ya creada en una variación de carga nueva difiere de la fila en sus coordenadas, su kW o
  kVAR, su kVA o su barra, ENTONCES EL SISTEMA eliminará esa variación, con la carga y la línea de conexión anteriores,
  creará la carga de nuevo y lo dirá en el informe («SE0001: cambió su ubicación; se reemplaza la carga anterior»).
  Cambia 014:RF-24 y RF-28, que la reutilizaban y solo avisaban de la diferencia. Una carga creada antes de este cambio
  no guarda la fila con que se creó: en ella solo cuenta la ubicación, y la diferencia de potencia se sigue avisando.
- RF-77: MIENTRAS la carga ya creada coincida con la fila en todo lo que cuenta RF-76, EL SISTEMA la reutilizará como
  dice 014:RF-24.
- RF-78: CUANDO crea o simularía la línea de conexión de una carga nueva, EL SISTEMA dará su longitud en el informe.
- RF-79: SI esa línea es más larga que la mitad del radio del alimentador, ENTONCES EL SISTEMA lo avisará con su longitud
  y el radio.
- RF-80: EL SISTEMA mostrará en la web el error de RF-73 con su propuesta junto a la fila —en «3.2 · Una carga nueva»,
  con un botón para usarla, y en el plan del libro de cargas nuevas— y, tras simular o aplicar, la distancia al nodo de
  conexión y la longitud de la línea de cada carga.

Importar y diagnosticar un `.pfd` (usuario, 2026-11-14): «para importar a DIgSILENT los PIT u otro estudio con la
extensión PFD, y diagnosticar ese archivo: cómo está hecho, sus casos de estudio, sus escenarios de operación, sus
cargas»; y «en ese mismo .pfd se hacen los estudios y los nuevos proyectos del PIT según sus escenarios de estudio». El
diagnóstico muestra, de cada variación o etapa, qué da de alta, de baja o cambia, con su año, y en qué escenario y caso
se estudia. Vale para cualquier distribuidora y cualquier proyecto de DIgSILENT, convertido o no por el conversor: los
casos, escenarios, variaciones y clases se leen de lo que traiga el proyecto, sin listas fijas. Los `.pfd` se
reemplazan cada cierto periodo: cada uno se identifica por su huella (sha256), no por su nombre.

- RF-81: CUANDO se pida importar un fichero `.pfd`, EL SISTEMA lo importará con `ComPfdimport` en un proyecto nuevo de
  la carpeta de proyectos del conversor, con un nombre que lleve la huella del fichero.
- RF-82: SI en la carpeta ya hay un proyecto importado con la misma huella y sin cambios desde que se importó, ENTONCES
  EL SISTEMA lo reutilizará y no importará el fichero otra vez.
- RF-83: SI el proyecto importado con la misma huella cambió en DIgSILENT después de importarlo, ENTONCES EL SISTEMA lo
  avisará y no importará encima de él.
- RF-84: CUANDO el operador pida reimportar un `.pfd`, EL SISTEMA lo importará siempre en un proyecto nuevo, con el
  sufijo libre de la carpeta, sin tocar los anteriores.
- RF-85: EL SISTEMA diagnosticará el proyecto en solo lectura, sin escribir en él ni ejecutar cálculos.
- RF-86: EL SISTEMA dará las redes (`ElmNet`) del proyecto con sus alimentadores (`ElmFeeder`).
- RF-87: EL SISTEMA dará cada caso de estudio con su escenario de operación, sus variaciones activas y su hora de estudio.
- RF-88: EL SISTEMA dirá qué caso de estudio estaba activo en el proyecto al empezar el diagnóstico.
- RF-89: EL SISTEMA dará cada escenario de operación con los casos de estudio que lo tienen activo.
- RF-90: EL SISTEMA dará cada variación con sus etapas y la fecha de activación de cada etapa.
- RF-91: EL SISTEMA dirá de cada etapa lo que da de alta, de baja o cambia, con la clase y el nombre de cada elemento y
  el año de la etapa.
- RF-92: EL SISTEMA dirá de cada etapa en qué casos de estudio está vigente y con qué escenario de operación se estudia
  en cada uno.
- RF-93: EL SISTEMA dará, para cada caso de estudio, sus cargas con su P, su Q, su escala, su característica y su
  alimentador.
- RF-94: EL SISTEMA dará los totales de P y Q de las cargas de cada caso de estudio, por alimentador y del proyecto.
- RF-95: EL SISTEMA dará las cargas cuya P, Q o presencia difieren entre cada caso de estudio y el caso de referencia.
- RF-96: EL SISTEMA dará el recuento de los elementos de red y de los tipos (`Typ*`) del proyecto, por clase.
- RF-97: SI el proyecto trae un solo caso de estudio, ningún escenario de operación y ninguna variación, ENTONCES EL
  SISTEMA avisará de que puede venir de una exportación reducida y de lo que no trae, sin inventarlo.
- RF-98: EL SISTEMA entregará el diagnóstico como un JSON de la corrida y un informe de texto legible, sacados de lo que
  leyó la corrida.
- RF-99: SI una llamada a DIgSILENT falla o el proceso revienta, ENTONCES EL SISTEMA guardará el JSON y el informe con lo
  leído hasta ese punto y el mensaje del error (008:RF-17).
- RF-100: CUANDO termine el diagnóstico, también tras un error, EL SISTEMA dejará activos el proyecto y el caso de
  estudio que lo estaban antes.
- RF-101: SI llega un `.pfd` con el mismo nombre de fichero que uno ya importado y otra huella, ENTONCES EL SISTEMA lo
  importará como versión nueva en un proyecto nuevo, sin importar encima del de la versión anterior.
- RF-102: CUANDO importe una versión nueva de un `.pfd`, EL SISTEMA dirá qué cambió frente a la versión anterior en los
  casos de estudio, los escenarios, las variaciones, los totales de cargas por alimentador y el recuento por clase.

El proyecto de la versión anterior se renombra (usuario, 2026-11-14, por 3e: «el proyecto anterior, al reimportar un
.pfd, se RENOMBRA»). 005:RF-22, eliminar los duplicados obsoletos, sigue valiendo para los proyectos que la web importa
desde un DGS; los `.pfd` versionados se renombran y se conservan.

- RF-103: CUANDO se importe una versión nueva de un `.pfd` ya importado, EL SISTEMA renombrará el proyecto de la versión
  anterior con el sufijo «_anterior_<sha10>_<AAAAMMDD-HHMMSS>», con la huella de esa versión, y lo conservará.
- RF-104: CUANDO se importe una versión nueva de un `.pfd`, EL SISTEMA dará al proyecto nuevo el nombre base de RF-81,
  sin sufijo.
- RF-105: EL SISTEMA nunca borrará ni sobrescribirá el proyecto de una versión anterior de un `.pfd`.
- RF-106: SI el proyecto de la versión anterior está activo, ENTONCES EL SISTEMA lo desactivará antes de renombrarlo y lo
  dirá en el informe.
- RF-107: EL SISTEMA nombrará en el informe el proyecto de la versión nueva y el de la anterior, con el nombre que tenía
  y el que tiene ahora.
- RF-108: MIENTRAS busca las máximas de cabecera, EL SISTEMA no tendrá abiertos a la vez más libros de los que quepan
  en un tope de tamaño de fichero (el libro en uso, siempre), leerá los medidores agrupados por libro y guardará la curva
  y las tensiones de cada resultado en arreglos de 64 bytes o menos por registro, de modo que la memoria no crezca con el
  número de libros de la carpeta y crezca con el de medidores solo en lo compacto; los resultados serán los mismos que
  con todos los libros abiertos y en el orden pedido. Un .xls se lee entero al abrirlo (unas tres veces su tamaño): con
  los cuatro de un caso real abiertos y las curvas en tuplas, buscar sus 233 medidores pasaba de 5 GB (2026-11-15).
- RF-109: EL SISTEMA vinculará el proyecto de un `.pfd` con los ficheros de su expediente cuando su contenido nombre
  sus casos, escenarios, variaciones, alimentadores, SET o el propio proyecto, como palabra entera y sin distinguir
  mayúsculas ni tildes (T28, texto acordado en el plan).
  Aclaración (auditoría D.3, 2026-11-24): la carpeta del expediente la indica el operador al importar el `.pfd` desde la
  web (una ruta de este equipo, solo con la web en local, como el libro de pérdidas de 017:RF-93); el `.pfd` subido se
  guarda aparte, con otros `.pfd`, y su carpeta no es su expediente. Sin carpeta indicada no hay vínculos. Los vínculos
  van en el resultado del trabajo y la web los enseña con su evidencia, lo que ningún fichero nombra y lo que no se
  pudo leer.
- RF-110: EL SISTEMA guardará con cada vínculo su evidencia (el fichero con su huella, la hoja o la página y el texto
  que lo nombra); el nombre de un fichero parecido no bastará, y un fichero que no se pueda leer se dirá aparte con
  su motivo, nunca vinculado por suposición.
- RF-111: (orden del usuario del 20-11, verificación de las fijas) CUANDO lee el libro de clientes de un mes y el
  del mes anterior traen «maestro_lib», EL SISTEMA comparará el factor de multiplicación (`fm`) y el número del medidor
  de cada cliente; SI el FM cambia y la energía del primer día del mes frente a la del último día del mes anterior salta
  en la razón de los FM (± 20 %), ENTONCES EL SISTEMA avisará `FM_CAMBIADO` en la tabla cruzada con los dos FM, el salto
  y el factor que devuelve el FM anterior, sin corregir solo ni bloquear: la corrección la registra el operador
  (039:RF-23). Un cliente real pasó de FM 545,4545 a 1818,1818 con el cambio de medidor y su fija subió ×3,33 sin que su
  cabecera subiera.

Máxima sostenida y tabla «Buscar la máxima» (orden del usuario del 20-11, MEJ11-MAXIMA). «Las máximas no deben ser los
picos de 15 minutos»: un registro suelto por una transferencia o una maniobra fijaba la máxima de diseño y el instante con
que se calibra. Criterio elegido y su fuente: la normativa define la máxima demanda como la potencia media integrada en el
intervalo de 15 minutos de mayor demanda (glosario de los procedimientos técnicos del COES, «Máxima demanda mensual a
nivel de generación»), y la NTCSE (D.S. 020-97-EM) registra por intervalos de 15 minutos; ese valor es el de las
transacciones y la facturación y aquí se conserva como el «pico de 15 min». Para planeamiento, los Criterios y
Metodología del Plan de Transmisión (R.M. 129-2009-MEM-DM, numeral 14.9 b) piden la máxima demanda con su factor de
carga. Ninguna de las specs 006, 013, 021, 025, 028 y 039 define una ventana de integración para la máxima de cabecera:
021:RF-32 y 028:RF-39 ya descartan registros de maniobra por rango intercuartílico, y esta ventana los completa sin
contradecirlos. Cambia RF-27 y RF-28: el «kW máximo» pasa a ser la media de la hora, y kVAR, kVA, FP y tensión son de
esa misma hora, no de un registro.

- RF-112: EL SISTEMA tomará como máxima de cada medidor la mayor media de una hora seguida de registros (4 de 15 minutos,
  o los que dé el intervalo del libro, 1 si es horario), con la fecha y hora de su último registro; kVAR, kVA, FP y la
  tensión serán la media de esa misma hora. SI el periodo no tiene ninguna hora seguida (huecos), ENTONCES tomará el
  mayor registro y lo dirá. El mayor registro del periodo (el pico de 15 minutos) irá aparte, con su fecha y hora, solo
  como referencia. El instante común de varios alimentadores (028:RF-28), la máxima de una barra de SET (022:RF-39) y
  el instante del sistema eléctrico (028:RF-31) serán también el final de la mayor hora seguida de su suma, y el valor
  de una barra en un instante (022:RF-84), la media de esa hora. La calibración a valle (073:RF-16), que elige su
  instante registro a registro, sigue con el registro de ese instante.
- RF-113: EL SISTEMA dará por cada medidor el promedio de los registros del periodo analizado, sin los registros en cero
  ni los vacíos, y cuántos entraron.
- RF-114: EL SISTEMA dará el factor de carga de cada medidor, el promedio (RF-113) entre la máxima sostenida (RF-112),
  con tres decimales, y el del pico de 15 minutos solo como referencia en el detalle de la celda.
- RF-115: CUANDO la máxima se pide en un instante dado (021:RF-50, 028:RF-28, RF-31), EL SISTEMA dará en las columnas de
  cada medidor la media de la hora que termina en ese instante y, aparte y solo como referencia, su máxima sostenida
  propia del periodo y su pico de 15 minutos.
- RF-116: EL SISTEMA mostrará la tabla «Buscar la máxima» con cada dato en su columna, en una línea: fecha y hora, kW,
  kVAR, kVA, FP, V (kV), V (pu), la máxima propia cuando no es la que se carga, el pico de 15 minutos y su fecha, el
  promedio, el factor de carga y, con un mes elegido, la máxima del periodo entero (013:RF-14) en su propia columna. El
  aviso de tensión irá en un icono con su texto al pasar el puntero, sin ocupar las columnas de tensión. No se quita
  ningún dato de los que ya mostraba (línea base de la web).

Hallazgos de la prueba de dos `.pfd` en DIgSILENT (004 T30, bloque del 2026-11-20, MEJ23): la web no tenía la ruta
para importarlos (T29 se dio por hecha sin ella) y los avisos se repetían (819 de 1 188 en uno de ellos, por casos con
el mismo nombre en carpetas distintas).

- RF-117: EL SISTEMA dará los avisos del diagnóstico de un `.pfd` agrupados: cada aviso igual una vez con cuántas veces
  salió, y el empate de etapas (RF-92) una vez con todos los casos que lo tienen, nombrando la carpeta de cada caso
  cuyo nombre se repite; la lista entera de avisos y el empate de cada caso seguirán en el JSON de la corrida.
- RF-118: CUANDO el operador suba un `.pfd` en la web, EL SISTEMA lo guardará en el espacio, lo importará y
  diagnosticará (RF-81 a RF-107) en la carpeta de DIgSILENT de la empresa del espacio como trabajo del carril de
  DIgSILENT, con la opción de importarlo en un proyecto nuevo (RF-84), y mostrará el resumen de cada proyecto, los
  avisos agrupados (RF-117) y el informe para descargar; un fichero que no es `.pfd` se rechaza al subirlo.

La zona de RF-73 es la del alimentador, también en una red unida (Nasca, 2026-12-03): una ampliación del libro de
solicitudes llegó con un punto a unos 127 km de su alimentador y se conectó con una línea de 55 288 m, porque la zona se
armó con todos los nodos del sistema (radio de 172 km, tope de 345 km). «Con proyecto» dejó de converger en todos los
alimentadores: la barra de esa carga quedaba en 0,565 p.u. y sus tramos al 239 %.

- RF-119: CUANDO el proyecto sale de una red unida, EL SISTEMA armará la zona de cada alimentador (RF-73) solo con los
  nodos de ese alimentador, nunca con los de todo el sistema.
- RF-120: EL SISTEMA escribirá en la geografía de una red unida a qué alimentador pertenece cada nodo; SI una geografía
  unida de antes no lo trae, ENTONCES lo deducirá del DGS de la misma conversión, desde la cabecera de cada alimentador
  por sus tramos y acopladores cerrados, sin pasar por la barra de una SET ni por la cabecera de otro; y si tampoco se
  puede, la ubicación la medirá el guion con las barras de ese alimentador en DIgSILENT (RF-75).
- RF-121: SI una fila se rechaza por su ubicación (RF-73) y una aplicación anterior ya le creó una variación de carga
  nueva, ENTONCES EL SISTEMA desactivará y eliminará esa variación como 040:RF-6 y lo dirá en el informe: la carga mal
  puesta no se queda en «Con proyecto».
- RF-122: CUANDO termina una simulación o una aplicación de cargas, LA WEB ofrecerá descargar su informe completo junto a
  su resultado. (2026-12-05, L7: el recorrido de cargas en el navegador encontró que solo se nombraba el fichero «en
  «Resultados»», sin enlace.)
- RF-123: CUANDO el guion crea la SED de una carga nueva, EL GUION nombrará su barra de media `<SED>_MT`, como la de baja
  `<SED>_BT`, para que la carga sea el único objeto de la SED con el nombre de la carga nueva. (2026-12-10, Pisco(1):
  DIgSILENT no admite dos objetos con el mismo nombre en una carpeta, aunque sean de clases distintas, y las 22 cargas
  del bloque quedaron «FE_SI213_27(1)».)
- RF-124: CUANDO `tools/sistema_web.py` reciba `--solo-cargas` con `--cargas-nuevas`, EL GUION calibrará «Sin proyecto»,
  aplicará el bloque del libro en todos los alimentadores calibrados del proyecto, con `--una-carga-por-parte` cada parte
  como su propia carga (030:RF-29), y terminará sin «Con proyecto». (Usuario, 2026-12-10: «solo hazlo hasta caso con
  cargas en los 4 sistemas».)
- RF-125: CUANDO se ejecute `tools/crecimiento_caso_pf.py` sobre un caso con escenario de operación activo, EL GUION
  multiplicará por el factor pedido el `scale0` de todas las cargas del caso salvo las del bloque que se le nombren,
  guardará antes el `scale0` de cada una para poder deshacerlo, y dirá si el flujo converge antes y después; sin
  escenario activo no escribirá nada. (Usuario, 2026-12-10: «Todas las cargas × 1,07» en el caso con cargas.)

## Requisitos no funcionales

- RF-126: (Pisco(1), 2026-12-11) AL aplicar la tasa de crecimiento al caso, EL SISTEMA no escalará las cargas sin tensión
  (las de los alimentadores fuera de servicio, con su cabecera abierta) y dirá cuántas son. (AL107 y SI114 crecían ×1,07.)
- RF-127: (Pisco(1), 2026-12-11) CUANDO la calibración se pida con una tasa de crecimiento, EL SISTEMA multiplicará por
  (1 + tasa) la máxima de cada cabecera (P y Q) antes de calibrar, dejará sus fijas con su registro, fijas y constantes
  (sin tasa), repartirá el resto entre las escaladas como siempre (041) y validará contra esa máxima; las cargas del
  bloque, en la copia, entran con su potencia. (Usuario, 2026-12-11: «las cargas fijas no deben tener tasa de
  crecimiento: son fijas y constantes».)
  (Usuario: «las mediciones de las cabeceras y luego se aplica la tasa de crecimiento, en este caso 7 %; luego la tabla
  cruzada de los fijos… las fijas con escala 1 en sus SED y las que no están en la tabla, escaladas con probabilidades;
  terminado, se hace la copia de «Sin proyecto» para conectar las cargas del bloque».)
- RF-128: (Pisco, 2026-12-11) DONDE la web calibre o recalibre «Sin proyecto» (paso 2.4 y «Escanear y recalibrar»),
  EL SISTEMA mostrará un campo «Crecimiento (%)» que acepta cualquier tasa de 0 % a 100 % y la llevará a la calibración
  (RF-127: la máxima de cabecera × (1 + tasa), las fijas sin tasa); vacío, sin crecimiento. (Usuario, 2026-12-11: «la
  recalibración se debe hacer con cualquier porcentaje de tasa de crecimiento; debe haber un campo para ello en la web».)
- RF-129: (Pisco, 2026-12-11) CUANDO se pida la recalibración con un rango de tasas (desde, hasta y paso), EL
  SISTEMA recalibrará «Sin proyecto» con cada tasa en orden, solo demandas (101:RF-21), dirá de cada una si valida o qué
  alimentadores no, se parará en la primera que no valida y dejará «Sin proyecto» calibrado con la última que validó.
  (Usuario, 2026-12-11: «tiene que haber la opción de correr en cadena hasta un rango de porcentaje la recalibración».)

Carril de cualquier proyecto (usuario, 2026-12-11: «debe haber otro carril u otra opción de actualización de demandas en
DIgSILENT de cualquier proyecto; … puede venir de otro conversor; este conversor lo lee, escanea, ve si converge y si no
converge corrige y recalibra, coloca las cargas en su caso, si no existe lo crea, sin necesidad de exigir procedencia o
igual a los archivos de entrada TXT, MDB y VNR-GIS»; y «también en la nueva línea debe tener la opción de carga en bloque y
actualizar las demandas en bloques según SED en las no escaladas»). Lo que ya existía y se reutiliza: los alimentadores de
un proyecto sin vínculo leídos de DIgSILENT (018:RF-25), la calibración sin «Caso base» verificado (015:RF-70), solo en
demandas (101:RF-23, RF-28) y corrigiendo solo lo que no deja converger (101:RF-29), el escaneo (028), las demandas por SED
fijas de 3.1 (041:RF-9) y el bloque sin «Con proyecto» (RF-124). Lo que lo impedía desde la web: «Escanear y recalibrar»
rechazaba todo proyecto no convertido en el espacio («conviértalos e impórtelos antes») y solo se activaba tras una
calibración; la orden no llevaba `--proyecto`; la cadena exigía cargar la fuente del espacio; el libro de cargas nuevas
solo iba con «Con proyecto»; el plan de cargas pedía el «Caso base» verificado de un proyecto que no lo puede tener; y las
demandas por SED se filtraban con la lista de SED de la fuente, vacía en un proyecto sin ella.

- RF-130: CUANDO se pida recalibrar desde la web un proyecto de la lista leída de DIgSILENT que no tiene vínculo con ninguna
  conversión, EL SISTEMA lo aceptará con los alimentadores leídos de DIgSILENT, sin exigir que se convierta ni que el espacio
  tenga una red TXT, MDB o VNR-GIS cargada, y la web activará «Escanear y recalibrar» aunque no tenga calibración anterior.
- RF-131: CUANDO se recalibre un proyecto de RF-130, EL SISTEMA lanzará la cadena sobre ese proyecto (`--proyecto`), con un
  rótulo sacado de su nombre y la máxima propia de cada alimentador; SI se pide la máxima común del sistema, ENTONCES lo
  rechazará antes de encolar, porque sin conversión no hay estructura de barras y SET.
- RF-132: SI el proyecto pedido no está en la lista leída de DIgSILENT, o está vinculado a una conversión de otro espacio,
  ENTONCES EL SISTEMA no lo tratará como proyecto sin conversión y dirá que se convierta o que se lea otra vez la lista.
- RF-133: DONDE la recalibración lleve un libro de cargas nuevas sin alimentadores de «Con proyecto», EL SISTEMA calibrará
  y pondrá las cargas en su caso («Cargas nuevas», creado si no existe) sin obras (RF-124).
- RF-134: CUANDO se arme el plan de cargas de un proyecto sin conversión vinculada, EL SISTEMA no exigirá el «Caso base»
  verificado para crear sus casos (015:RF-70) y lo dirá en los avisos del plan.
- RF-135: DONDE la recalibración lleve un libro de demandas por SED (la plantilla de 3.1), EL SISTEMA guardará cada SED con
  su P y Q como demanda medida (041:RF-9), que entra fija a escala 1 y sin tasa de crecimiento (RF-127), y escalará solo
  las demás; sin la lista de SED de la fuente, pasará todas y el guion tomará las del alimentador; SI el libro no trae
  ninguna fila válida, ENTONCES no reemplazará el anterior y no lanzará la recalibración.
- RF-136: CUANDO `tools/sistema_web.py` reciba un proyecto sin conversión (`--proyecto`, 018:RF-25), EL GUION no cargará la
  fuente del espacio ni reconstruirá por medida, que reconvierte e importa.
- RF-137: (Pisco, 2026-12-11) CUANDO se calibre con una tasa de crecimiento (RF-127), EL SISTEMA juzgará la capacidad
  de la red (022:RF-55, RF-95) con la máxima medida, no con la crecida; SI la crecida no cabe, ENTONCES calibrará igual y
  dirá que lo que no cabe va al diagnóstico de «Con proyecto». (PA218 calibraba al 0 % y con el 5 % pedía 188 kW frente
  a 183 kW de su red: se quedaba sin calibrar.)
- RF-138: (Pisco, 2026-12-11) CUANDO se recalibre un proyecto sin dar libro de cargas nuevas ni alimentadores de «Con
  proyecto», y su cadena guarde el libro de la última orden y ese libro exista, EL SISTEMA seguirá la cadena entera con ese
  libro y esos alimentadores (los de la última orden con «Con proyecto», o los del libro): cargas otra vez activas y
  verificadas sin duplicar (RF-76), «Con proyecto» recalibrado y diagnosticado frente a la norma, y obras solo donde no
  cumple (042:RF-153 a RF-155); y lo dirá. SI la cadena no guarda libro o ya no existe, recalibrará solo lo pedido.
  (Usuario: «una vez terminado el recalibrado se activan las cargas, luego se verifica y recalibra el caso con proyecto si
  existe… se diagnostica qué alimentadores están dentro de la normativa».)
- RF-139: (Pisco, 2026-12-12) CUANDO termine la recalibración con un libro de cargas nuevas, EL SISTEMA comprobará en
  DIgSILENT, alimentador por alimentador y sin escribir nada, que cada fila del libro aplicada es en «Cargas nuevas» y en
  «Con proyecto» una carga activa, una sola vez, con tensión tras el flujo y con la P y la Q del libro, y que ninguna está
  activa en «Sin proyecto»; SI algo no cuadra, ENTONCES dirá en qué alimentador, caso y carga, y la cadena no seguirá a
  las obras. (La relectura al escribir cada carga no basta: el 11-12 «Con proyecto» quedó sin las cargas de AL209 por la
  hora del caso, y la escalera midió dos horas sobre esa red.)
- RF-140: (Pisco, 2026-12-12) EN la misma comprobación, EL SISTEMA verificará que la calibración de cada alimentador
  lleva la tasa pedida, que su cabecera en «Sin proyecto» da el objetivo de su plan (la máxima medida con la tasa) dentro
  de su tolerancia, y que cada fija tiene la P de su registro, sin la tasa (RF-127). (Usuario: «que esos valores estén en
  DIgSILENT físico, alimentador por alimentador».)
- RF-141: (Pisco, 2026-12-12) CUANDO una orden traiga la tasa de crecimiento, EL SISTEMA la guardará en la cadena del
  proyecto; CUANDO una recalibración no la traiga, retomará la de la última orden y lo dirá. (Sin ella, una recalibración
  sin tasa calibraba al 0 % lo que estaba al 5 %. Usuario: «5 % para todos los sistemas».)
- RF-142: (Pisco, 2026-12-12) SI el libro de cargas nuevas de una orden no existe, ENTONCES EL SISTEMA parará antes de
  empezar y lo dirá, sin calibrar ni tocar DIgSILENT. (Dos corridas apuntaban a un libro retirado y terminaron «parcial»
  tras calibrar todo el sistema.)
- RF-143: (Pisco, 2026-12-12; usuario: «solo debía comparar por ubicación UTM, descripción y otra columna; si está, no se
  hace nada y si no está se agrega»; «y actualizar las potencias instaladas o demandas según el nuevo libro») CUANDO una
  carga del libro ya esté en DIgSILENT en el mismo punto, EL SISTEMA no contará su barra como cambio; SI solo cambian su
  kW, su kvar o sus kVA, ENTONCES actualizará su potencia y su huella en la misma carga, sin borrarla ni crearla otra vez,
  y lo dirá («se actualiza su potencia»). (La corrida c1adf2583a39 borró 15 cargas y creó 16 por «cambió su barra».)
- RF-144: (Pisco, 2026-12-12) CUANDO la auditoría (RF-139) busque una carga del libro, EL SISTEMA la encontrará también
  en el caso aunque su alimentador no la devuelva, y por su nombre recortado a 40 caracteres con el sufijo de la copia de
  la etapa («(2)»). (6 cargas salían «no está en DIgSILENT» y estaban.)
- RF-145: (Pisco, 2026-12-12) CUANDO una fija se reparta entre las SED de su grupo (SE30320, SE30320-2, SE30320-3), EL
  SISTEMA la auditará con la suma del grupo. (Salían fijas a ×0,137 y ×0,5 que estaban bien.)
- RF-146: (Pisco, 2026-12-12) SI la auditoría falla solo en algunos alimentadores, ENTONCES EL SISTEMA dejará esos fuera
  de «Con proyecto», dirá cuáles y seguirá con los demás; parará solo si falla la auditoría entera o todos los marcados.
  (PA219 y PO101 frenaban a los otros 20.)
- RF-147: (Pisco, 2026-12-12) CUANDO un alimentador tenga solo fijas (dedicado, 039:RF-38), EL SISTEMA no le exigirá la
  tasa en la auditoría: valdrá si su cabecera está entre el 90 % y el 105 % de su máxima medida. (PA219, un cliente de
  4 442 kW, salía «no cuadra» al +2,5 %, lo mismo que dio por bueno su calibración.)
- RF-148: (Nasca, 2026-12-12) CUANDO la auditoría busque una carga del libro en DIgSILENT, EL SISTEMA la comparará por su
  nombre base, sin el «(n)» de su etapa ni los «_» del final, que DIgSILENT no guarda. («Electrificación del Predio
  “Líneas”» daba «…L_neas_» y en DIgSILENT está «…L_neas»: NA203 salía con una carga «que no está».)
- RF-149: (Ica y Chincha, 2026-12-12) CUANDO una orden de un sistema, recalibración o proyecto nuevo, no traiga libro de
  cargas nuevas ni lista de «Con proyecto» y su cadena no guarde un libro que exista, EL SISTEMA tomará el libro más
  reciente que el espacio haya cargado en la web para cualquiera de sus proyectos, lo aplicará por el mismo campo de la
  web y seguirá con «Con proyecto» de todos los alimentadores del sistema con medición. (Usuario: «el libro no se guarda
  para el sistema, se carga en la web y eso sirve para cualquier sistema o alimentador»; la recalibración de Ica pasaba a
  los estudios sin aplicar el bloque que el mismo espacio había aplicado a Nasca esa mañana.)
- RF-150: (Ica, 2026-12-12) CUANDO la auditoría del bloque compare las fijas con su registro, EL SISTEMA dejará fuera las
  que liberó la calibración vigente (039:RF-25), que van con las escaladas por su kVA, según el informe de aplicación de
  cada plan. (SL142: SE4096A a SE4096D liberadas salían como cuatro errores, ×2 a ×5, con el alimentador cuadrando en
  2 551,8 de 2 553,9 kW.)
- RF-151: (Ica, 2026-12-12) CUANDO «Cargas nuevas» deje inactiva una carga del libro porque con ella el flujo no
  converge (025:RF-66), EL SISTEMA no la dará en la auditoría del bloque como una carga que no está en DIgSILENT: es la que
  resuelve la escalera de «Con proyecto» (042:RF-161, 087:RF-96). (IN112: la RDP Lomas de Carhuas salía como «no está»
  resuelve la escalera de «Con proyecto» (042:RF-161, 087:RF-100). (IN112: la RDP Lomas de Carhuas salía como «no está»
  estando en su variación.)
- RF-152: (Ica, 2026-12-12) CUANDO un caso de la auditoría del bloque no converja, EL SISTEMA comprobará igual en
  DIgSILENT que ninguna carga del libro esté más de una vez en él, porque contarlas no pide flujo; solo los incrementos
  van junto a la carga de su cliente (040:RF-3). (Usuario: «debe corregir y verificar en físico en DIgSILENT: nada de
  cargas debe duplicarse»; «Con proyecto» de Ica no convergía y su caso se saltaba entero.)
- RF-153: (Ica, 2026-12-12) CUANDO el punto de una carga nueva quede fuera de la zona de su alimentador (RF-73) pero a
  menos de 30 km de su nodo más cercano, y el perfil no fije un tope, EL SISTEMA lo tomará como un punto real y conectará
  la carga con un tramo nuevo desde ese nodo, con un aviso, en lugar de rechazarla; más lejos, o con el tope del perfil,
  la rechaza con su propuesta (RF-74). (Fundo los Brujos, 4,3 MW de SL201, quedaba fuera con la propuesta «Y = 48 435
  084», que no es ninguna coordenada, y «Con proyecto» iba sin ella. Usuario: «con proyecto tiene que ser con todas las
  cargas, sin excepción».)
- RF-154: (Chincha, 2026-12-13) CUANDO «Cargas nuevas» o «Con proyecto» no converjan en la auditoría del bloque, EL
  SISTEMA lo dirá como aviso y seguirá con «Con proyecto», cuya escalera empieza por la carga que impide converger;
  solo «Sin proyecto» sin flujo será un error de la auditoría. (Una carga de TM105, sola, impedía converger; la
  auditoría lo daba como error general, la orden no llegaba a «Con proyecto» y el cierre relanzaba los 26
  alimentadores «desde sus obras».)
- RF-155: (Chincha, 2026-12-13) CUANDO el punto de una carga nueva quede fuera del radio de acción de su alimentador,
  5 km si el perfil no fija otro (RF-153), y una sola posición de la coma de X, de Y o de las dos lo deje dentro, EL
  SISTEMA tomará ese punto y lo dirá; con varias posibles, solo lo propone (RF-74). (CABLES BRANDE S.A.C., de PE106,
  traía Y = 851 269 934, a 2 945 km: la coma de 8 512 699,34 se perdió. Usuario: «debe estar en las coordenadas del
  radio de acción de su alimentador; corrige esa coordenada» y «debe poner a 5 km de radio».)
- RF-156: CUANDO la orden retome un sistema cuyo bloque de cargas nuevas ya se aplicó y verificó en el mismo proyecto, con el mismo libro (por su contenido), la misma calibración y al menos los mismos alimentadores, el sistema NO DEBE aplicarlo ni verificarlo otra vez y DEBE pasar a «Con proyecto» con lo verificado entonces. Usuario (Chincha, 2026-12-13): «las cargas ya están correctas en el caso con cargas; en "Con proyecto" solo se ponen las obras».
- RF-157: MIENTRAS «Con proyecto» vaya por el camino del proyecto nuevo (042:RF-192), CUANDO la orden retome un sistema cuya cadena, escrita antes de RF-156, diga que el paso de cargas nuevas terminó con el mismo libro y al menos los mismos alimentadores, el sistema NO DEBE aplicarlo otra vez y DEBE dejar en la cadena la huella del libro; un paso interrumpido sí se aplica, porque su carga puede faltar. Chincha (2026-12-13): dos retomas seguidas repitieron el paso entero, con la copia del caso, 18 cargas reutilizadas y un guion colgado 180 s.
- Universal (P13): ninguna tensión, frecuencia ni CRS de una empresa como valor fijo.
- Demanda medida: los nombres de columna y de hoja reconocidos (RF-26, RF-33, RF-34)
  son variantes genéricas; las propias de una empresa se añaden en su perfil (P13).
- Demanda medida: buscar la cabecera abre libros de cientos de MB (1 GB entre los cuatro
  del caso de prueba): es un trabajo en cola, con progreso y cancelable (P7), y solo
  convierte a filas las hojas del medidor buscado.
- Demanda medida (P9): los libros son datos de la distribuidora; las pruebas usan libros
  sintéticos y, con datos reales, una variable de entorno que apunta a ellos.
- Escala: cualquier número de alimentadores y de filas; nada fijo en código ni pruebas.
- `.pfd`: cualquier versión de DIgSILENT de la spec 103; el guion se importa en el Python 3.9 (103:RF-5).
- `.pfd`: nunca `GetContents(…, 1)` sobre el usuario; nunca se activa el primer caso a ciegas; nunca se desactiva un
  escenario (sin argumento, `Deactivate` descarta).
- Idioma y estilo del proyecto (P10). Nada largo en una petición HTTP (P7).
- RF-158: (Ica, 2026-12-18) CUANDO se pida una tasa de crecimiento solo para los casos con cargas, EL SISTEMA dejará
  «Sin proyecto» con la máxima medida y en el caso pedido («Cargas nuevas» o «Con proyecto») multiplicará las cargas
  escaladas de cada alimentador por el factor que hace crecer su cabecera esa tasa, sin tocar sus fijas, las cargas del
  bloque ni los demás casos; SI un alimentador no tiene escaladas, o su factor llegaría a 2, ENTONCES lo dirá. Escalada es
  toda SED que no sea de un cliente fijo, con medición propia o sin ella; DONDE la calibración ya lleve una tasa, EL
  SISTEMA la descontará, para que el caso quede en la pedida sobre lo medido.
  (Usuario: «en caso sin proyecto no lo consideres el 5 %; ese porcentaje de crecimiento adicional que vaya en caso con
  carga»; «si en caso con carga va el 5 %, también tiene que ir en caso con proyecto».)
- RF-159: (Ica, 2026-12-18) DONDE el perfil fije `calibracion.ventana_maxima_min`, EL SISTEMA tomará como máxima de cada
  medidor, y de las fijas y SED en su instante, la media de esa ventana en vez de la de una hora (RF-112); con 15, la
  máxima es el mayor registro de 15 minutos. SI el valor no es un número de 1 a 1440, ENTONCES lo rechazará nombrando la
  clave.
- RF-160: (Ica, 2026-12-18) DONDE el perfil declare días atípicos de un alimentador en `calibracion.dias_atipicos`, EL
  SISTEMA no tomará de ellos su máxima propia y lo dirá en sus avisos. SI una fecha no se lee, ENTONCES lo rechazará
  nombrando la clave y el alimentador.
- RF-161: (amplía 118:RF-80; Ica, 2026-12-18) SI los clientes fijos de un alimentador y sus SED medidas suman su máxima de
  cabecera o más, ENTONCES EL SISTEMA repartirá con las escaladas las SED medidas que no tienen dato en el instante de esa
  máxima y las nombrará en los avisos. Los clientes fijos y las SED medidas en ese instante conservan su valor.
- RF-162: (Ica, 2026-12-18) SI con la tasa de RF-158 el flujo del caso no converge, ENTONCES EL SISTEMA pondrá la tasa
  entera en los alimentadores que la admiten, en cada uno de los demás la mayor parte con que converge, y dirá cuáles y
  cuánto. Nunca guardará un caso que no converge. (IN111, con sus cargas nuevas y sin obras, estaba a 0,561 p.u.)
- RF-163: (Pisco, 2026-12-18) EL SISTEMA no contará los días declarados atípicos (RF-160) para saber qué demanda es normal
  en un medidor (086:RF-143). (PO101 recibió 4 MW para siempre en noviembre y su máxima de hoy, 6 177 kW, salía atípica.)
- RF-164: (acota 086:RF-143; Pisco, 2026-12-18) SI un alimentador alcanza un nivel de demanda, al menos en su 90 %, en tres
  de cada cuatro de sus meses medidos y tiene seis o más, ENTONCES EL SISTEMA lo contará como demanda propia. (CHI201
  daba 1 120 kW en vez de 1 184, que repite casi cada mes a las 19:30.)
- RF-165: (acota 086:RF-143; Nasca, 2026-12-18) SI ninguno de los registros que se descartan por atípicos sin que el
  operador los declare pasa en más del 5 % de la máxima que queda sin ellos, ENTONCES EL SISTEMA los contará como demanda
  propia del alimentador.

## Casos límite

- Libro con filas de varios alimentadores, o de uno que no se eligió.
- La misma SED en dos alimentadores de una red unida: se busca solo en el elegido.
- Alimentador sin `ElmFeeder` en el proyecto: se busca en todo el proyecto y se avisa.
- Barra sin GPS o alimentador sin ninguna barra con GPS: la carga sin barra indicada no
  se puede conectar (RF-16).
- Tipo de línea indicado que no existe en el proyecto, o barra sin línea que llegue.
- Cancelar durante el primer alimentador, o entre dos.
- Demanda medida: un medidor cuyo código casa por prefijo con varias hojas que no son
  magnitudes de él (p. ej. `X1` y `X10`): se compara el código entero; un sufijo solo
  vale si la hoja tiene una sola magnitud.
- Demanda medida: dos registros con el mismo kW máximo: se da el primero en el tiempo.
- Demanda medida: hoja con columnas sin nombre al final, o con registros vacíos.
- Demanda medida: cliente importante repetido en la hoja resumen.
- Demanda medida: códigos de suministro escritos como número en un libro y como texto
  en otro (`1234.0` frente a `1234`).

## Fuera de alcance

- Demanda medida: repartir la máxima demanda de cabecera entre las SED, descontar los
  clientes importantes o rellenar con ello el libro de demandas; sumar medidores.

- Conversión, reconstrucción y catálogo de parámetros de la conversión.
- Plantilla rellenada con las cargas que ya tiene el proyecto: la plantilla es vacía.
- Borrar o mover cargas existentes.
- Cambios en la evaluación técnico-económica (`ComTececo`): se conserva tal cual, ahora
  sobre la variación del lote.
- `.pfd` (RF-81 a RF-107): el diagnóstico solo lee. Los estudios y los proyectos nuevos del PIT que se hagan en ese
  mismo `.pfd` usan, sobre el proyecto importado, los flujos que ya existen: la calibración (specs 006, 014 y 025), las
  obras y los estudios (spec 011) y la factibilidad de una carga nueva (specs 017 y 063). El diagnóstico no crea
  casos, escenarios ni variaciones, no ejecuta flujos y, de la versión anterior, solo cambia el nombre (RF-103).
- `.pfd`: el vínculo con los ficheros del expediente (libros, Word, PDF, planos y cronogramas), que se hará por su
  contenido, y la subida del `.pfd` y el informe en la web van en las tareas T28 y T29, con sus RF.

## Criterios de finalización

- `grep -rnoE "004:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-61.
- Suite completa en verde y RF-14 de la spec 001 sin cambios.
- `npx tsc --noEmit -p .` (en `frontend/`) y `npm run build` correctos.
- Prueba real en DIgSILENT, a cargo del usuario.

## Dudas resueltas (2026-10-08)

- Conexión de una carga nueva: la barra indicada o, si no hay, la más cercana por GPS.
- Dónde quedan los cambios: una variación nueva por aplicación, para todo.
- Conductor del enlace: el de la fila si existe en el proyecto o el de la red.
- Una SED sin coincidencia se omite y se informa; no es un error ni deshace nada.
- Demanda medida: se muestra y se descarga; el reparto entre SED queda para otro cambio.
- Demanda medida: varios medidores de un alimentador son unidades distintas: un
  resultado por medidor, sin sumar; solo el kW es un máximo, el resto es del mismo
  registro.
- Demanda medida: «Pot» del formato nuevo de clientes importantes es `POT_MAX`.
- Demanda medida: los clientes importantes no se filtran por el alimentador.
- Demanda medida: el cruce por código anterior sale de los datos: en los libros de enero
  a abril el `Nis` casa con `Suministro` y no con `Suministro Act`; en los de mayo a julio,
  al revés.

## Cambios de la spec 014 (2026-10-14)

- Aclaración de RF-15: «la carga nueva ya existe» no se busca solo en la red activa: se busca en todas
  las variaciones del proyecto, activas o no, y en la red de «Con proyecto», por su nombre
  en el alimentador (014:RF-23, RF-27). Si ya existe no se crea otra vez; si difiere del
  libro, se avisa de cada diferencia (014:RF-24 a RF-26, RF-28).
