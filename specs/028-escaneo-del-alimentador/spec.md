# Spec 028 — Escaneo del alimentador antes de recalibrar

Estado: cumplida (2026-12-19: T25 cerrada con la corrida de Ica del 18-12) · antes aprobada (2026-12-05: RF-52 a RF-55, la lectura y la variación de operación en el escaneo, pedidas al aplicar la calibración, y el escaneo cancelable y retomable; T26 hecha, falta T24 y T25 en DIgSILENT) · antes aprobada (2026-12-03: RF-50 con sus reglas en código; falta T24, la lectura en el escaneo y la variación de operación) · antes cumplida (2026-11-27: T20, el regulador de LL203 leído en DIgSILENT por el escaneo) · antes implementada (reabierta el 2026-11-27 por RF-46) · antes cumplida (reabierta el 2026-11-20 con MEJ11-MAXIMA por orden del usuario: RF-43, RF-44, T17) · antes cumplida (2026-11-08: tareas cerradas por orden del usuario, sin corrida propia; su aceptación pasa a la spec 100) (revisión 033 del 2026-10-29) · pedida por el usuario el 2026-10-28 («en el interfaz debe tener un campo donde escanea · en wt_1012: aprobada (2026-12-12, noche: RF-63 a RF-65 con su código y sus pruebas, T35 a T37, y T38 cerrada con Ica) · antes aprobada (2026-12-12: RF-61 y RF-62 con su código y sus pruebas, T33 y T34; sigue faltando T24, T25, T27 y T28) · antes aprobada (2026-12-05: RF-52 a RF-55, la lectura y la variación de operación en el escaneo, pedidas al aplicar la calibración, y el escaneo cancelable y retomable; T26 hecha, falta T24 y T25 en DIgSILENT) · antes aprobada (2026-12-03: RF-50 con sus reglas en código; falta T24, la lectura en el escaneo y la variación de operación) · antes cumplida (2026-11-27: T20, el regulador de LL203 leído en DIgSILENT por el escaneo) · antes implementada (reabierta el 2026-11-27 por RF-46) · antes cumplida (reabierta el 2026-11-20 con MEJ11-MAXIMA por orden del usuario: RF-43, RF-44, T17) · antes cumplida (2026-11-08: tareas cerradas por orden del usuario, sin corrida propia; su aceptación pasa a la spec 100) (revisión 033 del 2026-10-29) · pedida por el usuario el 2026-10-28 («en el interfaz debe tener un campo donde escanea
al alimentador para hacer la recalibración donde identifique los cambios y centrales térmicas
en cualquier alimentador; recuerda que este proyecto es universal, general, nada debe estar
fijo»), tras decir que las centrales y los bancos de NA295 los pone él a mano en DIgSILENT.

## Por qué

La recalibración de un sistema solo sabía de una central si el perfil de la empresa la traía
con su barra (la de Nasca en NA295, `nodo` 1720). Lo que el operador cambia a mano en
DIgSILENT (un generador, un banco, una variación propia) no se veía hasta que la calibración
fallaba: en Nasca (2026-10-28) la cabecera de NA295 mide la demanda menos la generación de su
central y la calibración subía el factor de escala 30 flujos sin cuadrar, y los bancos de
calibración se acumulaban entre corridas (8 en NA295). Ningún nombre de empresa, central o
alimentador puede estar fijo: el escaneo vale para cualquier alimentador de cualquier
distribuidora.

## Requisitos

Escaneo

- RF-1: CUANDO el operador pida escanear alimentadores de un proyecto de DIgSILENT, EL SISTEMA
  leerá cada uno en el caso «Sin proyecto» (el de su año, si lo hay) sin escribir nada en el
  proyecto. Única salvedad (083:RF-36): antes de leer enciende las variaciones del conversor que
  una orden cortada dejó apagadas, y lo dice.
- Aclaración de RF-1 (26-11): si el proyecto no tiene el «Sin proyecto» del año elegido, se escanea el «Sin proyecto»
  que tenga (primero el sin año, luego el de otro año) y se dice; el «Caso base» solo si no hay ninguno. PA217 se
  escaneaba en «Caso base» y no veía los tramos, cargas, bancos y maniobras que el operador cambió en «Sin proyecto».
- RF-2: EL SISTEMA listará los generadores de cada alimentador (`ElmGenstat`, `ElmSym`,
  `ElmPvsys`, `ElmAsm`) con su barra, su tensión, su P y Q y si está en servicio.
- RF-3: EL SISTEMA dirá de cada generador si lo creó el conversor (en su variación de central)
  o el operador.
- RF-4: EL SISTEMA listará los bancos de condensadores de cada alimentador con su barra, sus
  kvar y si está en servicio, y dirá si lo puso la calibración o el operador.
- RF-5: EL SISTEMA listará las variaciones de red del proyecto que no creó el conversor, con
  si están activas y cuántos objetos cambian.
- RF-6: DONDE haya una calibración anterior del alimentador, EL SISTEMA listará las cargas cuya
  demanda difiere de la que dejó (014:RF-10). Las que dejó a medias una orden interrumpida salen
  aparte y no como cambiadas (083:RF-35).
- RF-7: EL SISTEMA reconocerá lo que creó el conversor solo por sus propios prefijos (variación
  de central, banco de calibración, obras, cargas nuevas), nunca por nombres de una empresa.
- RF-8: SI DIgSILENT no está disponible o el alimentador no está en el proyecto, ENTONCES EL
  SISTEMA lo dirá por alimentador sin detener el escaneo de los demás.

En la web

- RF-9: EL SISTEMA tendrá en el paso de calibración un botón «Escanear en DIgSILENT» que lance
  el escaneo de los alimentadores marcados como trabajo del carril de DIgSILENT.
- RF-10: EL SISTEMA mostrará por alimentador los generadores, bancos, variaciones y cargas
  cambiadas que encontró.
- RF-11: CUANDO el escaneo encuentre un generador en un alimentador sin central declarada, EL
  SISTEMA declarará su central con la barra del generador, y el operador elegirá sus medidores
  de generación, llegada y salida.
- RF-12: DONDE la central declarada no tenga barra, EL SISTEMA tomará la del generador que
  encontró el escaneo en ese alimentador.

En la calibración

- RF-13: SI en la barra de la central hay un generador en servicio que puso el operador,
  ENTONCES EL SISTEMA lo usará con la P y Q medidas en el instante de la calibración, sin crear
  otro, y lo dirá en los avisos.
- RF-14: SI el alimentador ya tiene bancos de calibración, ENTONCES EL SISTEMA no pondrá más y
  lo dirá: los cuenta el flujo y lo demás lo decide el operador.
- RF-15: CUANDO `tools/sistema_web.py` calibre un sistema, EL SISTEMA escaneará antes sus
  alimentadores y usará la barra del generador encontrado para la central del perfil que no la
  traiga.

Recalibrar sin bloqueos (usuario, 2026-10-28: «en el caso base se debe ejecutar tal como está;
ahora en el Sin proyecto se calibra con datos máximos según la metodología con las instalaciones
que están; en la recalibración ya debe observar, escanear los nuevos tramos, centrales térmicas,
bancos y otros cambios; en base de eso debe recalibrar sin ningún bloqueo, solo se recalibra»)

- RF-16: CUANDO se simule o aplique una calibración desde la web, EL SISTEMA escaneará antes sus
  alimentadores sin que el operador lo pida, y si el escaneo falla lo dirá y calibrará igual.
- RF-17: EL SISTEMA listará en el escaneo los tramos del alimentador que no venían en el DGS
  aceptado del proyecto (tramos nuevos), con sus barras y su longitud.
- RF-18: SI un alimentador tiene un generador en servicio que puso el operador y no tiene central
  declarada, ENTONCES EL SISTEMA lo calibrará con el generador tal como está (su P y Q en el
  flujo, la cabecera medida es la demanda menos su generación) y lo dirá, sin pedir medidores.
- RF-19: SI una central declarada no tiene barra ni generador en el escaneo, ENTONCES EL SISTEMA
  calibrará el alimentador sin ella y lo dirá, sin detener el plan.
- RF-20: EL SISTEMA no tocará el «Caso base» al recalibrar: se ejecuta tal como está (015:RF-19).
- RF-21: EL SISTEMA tendrá en la web un botón «Recalibrar», aparte de la calibración inicial, que
  sobre el proyecto ya importado escanee, busque la máxima del periodo y recalibre «Sin
  proyecto» de su sistema eléctrico, sin reconvertir ni volver a importar (usuario, 2026-10-28:
  «tiene que haber un botón para recalibrar en la web, así evitar confundir con la calibración
  inicial»).
- RF-22: EL SISTEMA tomará para recalibrar el sistema eléctrico del nombre del proyecto y la
  carpeta de los libros de demanda que ya tiene el espacio, y el operador podrá cambiarlos.
- RF-23: SI el proyecto no es de un sistema eléctrico ni de alimentadores convertidos en el
  espacio, o el espacio no tiene libros de demanda, ENTONCES EL SISTEMA lo dirá antes de empezar
  (cambiado el 2026-10-28 por RF-24: antes solo valía un sistema eléctrico).
- RF-24: EL SISTEMA recalibrará también el proyecto de un alimentador o de varios unidos, con los
  alimentadores que el espacio guardó para él y la máxima de cada uno, sin la de su barra
  (usuario, 2026-10-28: «otras conversiones, ya sea de un alimentador o dos, hasta su
  recalibración y generación de los informes»).
- RF-25: EL SISTEMA dará al operador una herramienta que convierta, importe y calibre por la web
  uno o varios alimentadores, unidos en un proyecto si son varios, igual que un sistema eléctrico.
- RF-26: CUANDO escanea, EL SISTEMA listará por alimentador cada tramo que venía en el DGS
  aceptado y que graba una variación que no es del conversor (el operador le cambió el tipo, la
  longitud o el estado), con su variación, su tipo y su longitud de ahora, y lo mostrará en la
  tabla del escaneo junto a los tramos nuevos. Usuario, 2026-10-28: «todas esas modificaciones
  manuales debe reconocerlas al momento de recalibrar» (tramos actualizados y ternas nuevas,
  según las instalaciones en campo); los tramos y ternas nuevos ya los da RF-17.

Instante según el tipo de proyecto y selección al detectar (usuario, 2026-11-02: «si se analiza por
alimentador debe ser como la A, pero si analiza por sistema se considera por barra; son cosas
diferentes que no se deben mezclar»; «estas selecciones de centrales térmicas estén para ingresar de
la web y se activen una vez se detecte en la recalibración bancos y centrales, en cualquier
alimentador o barra de cabecera»)

- RF-27: EL SISTEMA dará en la web un selector con tres tipos de análisis, que no se mezclan: alimentadores (uno a tres
  juntos, RF-28), SET (máxima de su barra, 022:RF-37) y sistema eléctrico (RF-31). Propondrá sistema eléctrico si el proyecto
  es de un sistema y alimentadores en otro caso, y el operador podrá cambiarlo. Con más de tres alimentadores no
  buscará como «alimentadores» y lo dirá. Cambiado el 2026-11-02 por el usuario: «esto debe venir desde la web, la
  selección de qué análisis se va a hacer»; solo para proyectos futuros: NA293_NA295 no se recalibra.
- RF-28: DONDE un proyecto tenga dos o más alimentadores, EL SISTEMA los calibrará en un único instante:
  el de la mayor demanda coincidente de todos, sumando en cada alimentador con central sus dos zonas
  (021:RF-31) y descartando los registros que no pasen los filtros de esa central (021:RF-30, RF-32).
  SI los medidores de una central no cuadran, ENTONCES ese alimentador cuenta por su cabecera y lo dirá.
- RF-29: CUANDO escanea, EL SISTEMA listará también los generadores y los bancos conectados en la barra de
  cabecera de cada alimentador, aparte de los del alimentador.
- RF-30: CUANDO haya un escaneo del proyecto, también el automático de una calibración o recalibración,
  EL SISTEMA activará en la web la selección de medidores de cada central hallada y avisará de lo
  detectado en cada alimentador y barra de cabecera, sin que el operador tenga que escanear otra vez.

- RF-31: DONDE el análisis sea de sistema eléctrico, EL SISTEMA calibrará todas sus SET en un único instante: el de la mayor
  suma coincidente de sus barras de 60 kV; una SET sin medidor de 60 kV no fija el instante, se calibra en él y lo avisará.
  Una barra con huecos cuenta donde tiene registro y no descarta las demás fechas; SI no tiene el registro del instante,
  ENTONCES no suma y lo avisará. Un alimentador sin registro en el instante sigue RF-38. SI ninguna SET tiene barra de 60 kV, ENTONCES lo dirá y no buscará.
- RF-32: DONDE el análisis sea de dos o tres alimentadores, EL SISTEMA buscará por defecto el instante común de RF-28 y dará
  un desplegable con la máxima de la cabecera de cada seleccionado; CUANDO el operador elija una, TODOS los medidores se
  leerán en ese instante, y podrá volver al de por defecto. Usuario, 2026-11-02: «esto debería ser manual desde la cabecera
  con la selección desplegable, pero por defecto está bien así».
- RF-33: DONDE el análisis sea de sistema eléctrico, EL SISTEMA leerá del libro de medidores las líneas LT de 60 kV: la
  fila con sufijo «_L» o «-L» en su código o su SET es la llegada a las barras, y «_S» o «-S» la salida de la línea; su SET
  sale de la columna SET sin el prefijo «LT» ni el sufijo (LTSET65_L → SET 65). Usuario, 2026-11-03: «los que comienzan con
  s son de mediciones de la línea LT salidas y l son llegada a las barras».
- RF-34: SI una SET del sistema no tiene medidor de barra de 60 kV y sí LT de llegada, ENTONCES EL SISTEMA obtendrá su
  aporte por balance: sus llegadas menos sus salidas, menos sus clientes de alta; y, si el libro no da otras salidas que las
  mismas llegadas, menos además las barras de 60 kV de las demás SET del sistema, porque esa línea es la entrada de todo el
  sistema y sumarla entera contaría dos veces lo de ellas. Una fecha sin registro de alguno de esos medidores no se usa.
  Usuario, 2026-11-03: «si hazlo por balance».
- RF-35: EL SISTEMA leerá los clientes de alta de cada SET de `clientes_alta_por_set` en el perfil local (el repositorio es público) o de la estructura de la empresa (`clientes_alta`), porque el
  libro no dice de qué SET son; no mueven el instante del sistema, que es el de la red de sus alimentadores.
- RF-36: EL SISTEMA sumará al instante del sistema, en cada fecha, la generación coincidente de sus centrales térmicas,
  de barra o de tramo, porque la barra de 60 kV mide lo neto; un hueco de una central no descarta la fecha. Usuario,
  2026-11-03: «debe incluir las coincidentes para las centrales térmicas».
- RF-37: EL SISTEMA hará todo lo anterior para cualquier sistema eléctrico y cualquier empresa, al calibrar y al
  recalibrar, sin nombres de medidores ni de SET en el código. SI dos SET de un sistema necesitan balance y ninguna tiene
  salidas propias, ENTONCES no se puede repartir: lo dirá y esas SET no fijarán el instante.
- RF-38: SI en el análisis de sistema eléctrico un alimentador no tiene medida positiva en el instante del sistema, y solo
  entonces, EL SISTEMA tomará su máxima del mes de ese instante y, si ese mes tampoco la tiene, la de su periodo; lo nombrará
  con la fecha tomada, y sin ninguna medida en el periodo lo dirá. Usuario, 2026-11-03: «debe buscar en el mes de máxima
  medición de los que no tienen, solo cuando ocurre eso» y «nada de quedar sin carga». Cambia lo dicho en RF-31.
- RF-39: DONDE el análisis sea de sistema eléctrico, EL SISTEMA no fijará el instante en un registro de maniobra: el que tenga
  algún alimentador a más de 3 rangos intercuartílicos de sus cuartiles (021:RF-32), porque es una transferencia de carga y no su
  demanda. Dirá cuántos descartó; SI quedaran todos fuera, ENTONCES no filtrará. Pisco (2026-11-03): la máxima cruda del año, el
  10-abr 12:00, tenía a PA190 en 3 408 kW con su red para 885 kW y a PA298 en 2 864 kW, y los dos quedaban sin calibrar. Usuario:
  «deben entrar todos, analizar las mediciones y corregirlos».
- RF-40: DONDE el proyecto sea de un sistema eléctrico, EL SISTEMA dejará elegir en «Recalibrar» de la web qué alimentadores
  del sistema se recalibran, y sin elegir ninguno los recalibrará todos. Usuario, 2026-11-05, tras recalibrar solo AL299 y
  PA297 de Pisco con `tools/sistema_web.py --alimentadores`: «ese modo de recalibración debe estar implementado en la web;
  haz que la web haga lo mismo que tú haces».
- RF-41: CUANDO se recalibran solo unos alimentadores del sistema, EL SISTEMA tomará el instante del sistema igual que con
  todos, y no escribirá las cargas de los demás: conservan las que dejó su última calibración.
- RF-42: SI un alimentador elegido no es del sistema del proyecto, ENTONCES EL SISTEMA lo dirá antes de empezar y no recalibrará.

Tabla de la máxima según el ámbito (orden del usuario del 20-11, MEJ11-MAXIMA). En una captura con el ámbito «Sistema
eléctrico», cada alimentador mostraba su propia fecha: cuatro fechas distintas. El servidor ya daba un único instante
al sistema (RF-31), pero la tabla seguía siendo la de una búsqueda anterior con otro ámbito sin decirlo, y no se veía
qué instante era común. «Son cosas diferentes, no se debe mezclar».

- RF-43: EL SISTEMA dirá con cada resultado de la máxima su ámbito: alimentador, coincidente (RF-28), no coincidente
  (086:RF-126), instante elegido a mano (RF-32), SET o sistema eléctrico (RF-31); SI la tabla mostrada es de otro ámbito
  que el elegido, ENTONCES la web lo dirá y pedirá volver a buscar.
- RF-44: DONDE el ámbito sea coincidente o de sistema eléctrico, EL SISTEMA mostrará el instante común sobre la tabla y,
  en las columnas de cada alimentador (fecha y hora, kW, kVAR, kVA, FP y V), sus valores en ese mismo instante, que son los
  que se cargan en DIgSILENT; la máxima sostenida propia de cada uno y su pico de 15 minutos irán solo como referencia en
  columnas aparte (004:RF-115). DONDE sea no coincidente, cada alimentador mostrará y cargará su propia máxima sostenida
  con su fecha y hora. El objetivo de la calibración, las fijas coincidentes y la cabecera serán exactamente esas filas
  (006:RF-1); un alimentador sin medida en el instante (RF-38) se señala en su fecha.
- RF-45: (orden del usuario del 26-11) CUANDO escanee un alimentador con «Sin proyecto» y «Caso base», EL SISTEMA
  comparará los dos casos y mostrará las obras del operador en «Sin proyecto» (el estado actual; «Con proyecto» no se
  lee): tramos nuevos o quitados, tramos con otra sección (conductor) o una terna más, bancos nuevos o cambiados, SED
  nuevas o con otro transformador y maniobras abiertas o cerradas, con su antes y su después. No muestra lo que graban
  las variaciones del conversor (fichas, `SED_NTP_`, obras de «Con proyecto») ni la actualización de parámetros de los
  conductores; las cargas cambiadas a mano siguen saliendo frente a la última calibración (014:RF-10). (PA217 y SM218,
  26-11: el escaneo decía «ninguno», y en su primera versión mostraba cientos de cambios de ficha y bancos repetidos.)
- RF-46: (usuario, 2026-11-27: «actualicé con un regulador en LL203… cuando se escanee, este existente debe
  reconocerlo») EL SISTEMA listará en el escaneo los reguladores de tensión de cada alimentador (sus barras, su
  configuración, la tensión y la corriente nominales de sus unidades y si regula), con su origen (operador o
  conversor), y dirá lo que no cuadra: tensión por unidad igual a la de línea en estrella (debe ser la de línea entre
  √3), una barra de otra tensión, una corriente nominal más de cinco veces la de la carga y el control desactivado.
  (LL203: 22,9 kV por unidad en estrella y 2 000 A para unos 85 A; el flujo no convergía.)

- RF-47: (usuario, 2026-12-01: «en nada se debe hacer doble trabajo… debe ser óptimo, robusto, escalable; no debería
  hacer trabajo por hacer») CUANDO se pida la calibración de un proyecto de varios alimentadores, EL SISTEMA no
  recalibrará el que ya tiene en esos casos una calibración cuadrada hecha con la misma huella (su medidor, su máxima en
  kW, kvar y fecha, el criterio de las fijas, los clientes fijos marcados a su máxima del mes si hay alguno y las
  correcciones vigentes de su cabecera y de los clientes): conserva la
  suya (RF-41) y se dice. Si ninguno queda por calibrar, no es un error: la calibración está al día y `sistema_web.py`
  sigue a «Con proyecto». `--recalibrar-todo` (y en la API `recalibrar_todo`) los recalibra igual. Esa noche se
  recalibraron enteros tres sistemas ya calibrados, a unos 25 minutos cada uno. El proyecto de varios alimentadores
  es el del sistema, aunque la orden pida uno solo (Nasca, 2026-12-10: la orden de solo NA205 lo recalibró con la
  misma huella y relanzó «Con proyecto» de los trece).
- RF-48: EL SISTEMA contará como del conversor solo el paso del tipo de un tramo a su propia ficha (032), y nada más;
  otro calibre, más o menos cables en paralelo, otro largo o el servicio serán del operador aunque los grabe la
  variación de fichas, y el escaneo los dirá con sus cables en paralelo. Usuario, 2026-12-02, PA217 (Pisco): «en
  cantidad de cables en la troncal se puso 2 en paralelo»; los 26 tramos quedaron grabados en «Fichas_» y no salían.
- RF-49: CUANDO un proyecto de la misma red se reconvierte (un archivo más nuevo), EL SISTEMA llevará a su «Sin proyecto»,
  en una variación del operador y antes de calibrar, los bancos del operador del proyecto anterior en la misma barra,
  con sus kvar, sus escalones y su servicio, y sus tramos cambiados con su tipo, sus cables en paralelo, su largo y su
  servicio; lo que no esté en el proyecto nuevo, y lo que no se traslada solo (generadores, reguladores, tramos nuevos
  o quitados), se dice para hacerlo a mano; repetirlo no duplica nada. En la web, `POST
  /api/workspaces/{id}/powerfactory/trasladar-operador`; en `sistema_web.py`, `--trasladar-operador` con el escaneo
  del proyecto anterior. Usuario, 2026-12-02: «en Pisco hice las modificaciones manuales; quiero que lo copies en los
  mismos nodos: los bancos, las secciones de cables en PA217».
- RF-50: (usuario, 2026-12-03: «el conversor debe revisar los elementos integrados manualmente en DIgSILENT, que estén
  bien operativos; si no están, debe corregirlos y ponerlos en operación, como los bancos, reguladores; todos los
  cambios hechos deben ser aplicados de forma universal para cualquier alimentador, SET, sistema y cualquier empresa»)
  CUANDO escanee «Sin proyecto», EL SISTEMA comprobará que cada equipo del operador (bancos, reguladores, generadores,
  tramos, transformadores y seccionadores) esté en servicio, unido a sus barras en servicio, con los interruptores de
  sus celdas cerrados, el banco con escalones en servicio y el regulador con el control de tomas, y que tenga tensión
  tras el flujo. Lo que se puede corregir lo corregirá, antes de calibrar, en una variación propia (`Operacion_…`)
  activa en «Sin proyecto», sin tocar las del operador, y lo dirá equipo a equipo; lo que no (un equipo sin barra, una
  isla sin fuente) lo dirá con su motivo. Sin nombres de equipos, alimentadores ni empresas en el código.
- RF-51: (usuario, 2026-12-04, al cancelar Ica para que Nasca fuera primero: «debe validar que lo de Ica no se pierda
  nada al retornar; eso debería ser para cualquier alimentador, sistema o empresa, cada vez que se interrumpe o se pasa a
  otro proyecto») CUANDO una calibración termine sin quedar calibrada, por cancelación o por no cuadrar, EL SISTEMA
  guardará por alimentador el factor de su último flujo bueno con la firma de su medida (RF-47); la siguiente
  calibración con la misma medida arrancará de él, también sobre el arranque del oráculo, y la que quede calibrada lo
  borrará. Lo ya calibrado no se repite (RF-47).
- RF-52: (usuario, 2026-12-05: «todo tiene que fluir sin tu intervención; el conversor operativo para cualquier alimentador, sistema y empresa; automático cada vez que se ejecute cualquier módulo») CUANDO se aplique una calibración (no al simularla), EL SISTEMA pedirá al escaneo que la precede que
  ponga en operación los equipos del operador (RF-50): el guion lee cada equipo grabado por una variación del operador, o
  cada tramo que no venía en el DGS, aplica las correcciones de `revisar_operacion` en `Operacion_<sello>`, corre el flujo
  y devuelve la grabación a la etapa en que estaba; sin pedirlo, solo avisa, y sin «Sin proyecto» no corrige. Los
  corregidos y lo que no tiene arreglo van al informe del escaneo y al registro del trabajo.
- RF-53: SI un tramo o un seccionador del operador está abierto o fuera de servicio, ENTONCES EL SISTEMA lo dirá sin
  corregirlo: puede ser un punto de apertura o una transferencia del operador (098).
- RF-54: CUANDO se cancele el escaneo, EL SISTEMA parará entre dos alimentadores, guardará lo leído con los alimentadores
  pendientes y el trabajo quedará cancelado. El escaneo que precede a una calibración no se corta: la cancelación la
  recoge la calibración, que termina con el informe de cada alimentador (021:RF-58).
- RF-55: CUANDO se escanee de nuevo tras un escaneo cortado con el mismo plan (su huella, 002:RF-48), EL SISTEMA no
  volverá a leer los alimentadores ya leídos; un escaneo terminado se repite entero, porque es el que ve lo que el operador
  cambió después.

- RF-56: (L7, 2026-12-05, recorrido e2e f12) CUANDO el operador cancele un escaneo, EL SISTEMA lo detendrá con el fichero
  de cancelación del guion, como los demás trabajos de DIgSILENT, en vez de terminar el proceso; y el resultado del
  escaneo nombrará su informe para descargarlo desde la pestaña (hoy solo está entre las salidas del espacio).
- RF-57: (L7, 2026-12-05, recorrido e2e f11) CUANDO una calibración arranque del factor guardado de RF-51, EL SISTEMA lo
  dirá en el paso 2.4 junto al alimentador, y ofrecerá descargar las entradas de la calibración y su informe desde el
  resultado del ajuste.
- RF-58: CUANDO un banco del operador tenga como tensión nominal la fase-neutro de sus unidades (115:RF-9), EL SISTEMA
  la pondrá en la de línea en la variación de operación (RF-50, RF-52) y dirá en el informe cuántas veces sus kvar
  entregaba. EBCPA1_1 de PA111 (Pisco, 2026-12-07): 6 kV en una barra de 10 kV, 960 kvar que daban 3 070; la cabecera
  salía capacitiva (−2 508 kvar) y 70 barras de «Sin proyecto» quedaban sobre 1,06 p.u.
- RF-59: CUANDO un equipo de «Sin proyecto» no esté en el «Caso base» y sea de origen operador (RF-45), EL SISTEMA lo
  revisará en la operación (RF-50, RF-52) aunque ninguna variación lo grabe. EBCPA1_1 de PA111 (Pisco, 2026-12-07):
  puesto a mano, el escaneo lo daba «nuevo frente al Caso base», pero la revisión no lo miraba (``revisados: 0``) y
  su tensión fase-neutro (RF-58) quedaba sin corregir. Uno del conversor (``BC_CAL_``) no pasa a ser del operador.
- RF-60: (Pisco, 2026-12-07: AL209 y PA217 en el máximo del mes no convergieron con sus cargas y transformadores ya
  cambiados; al volver a las fijas coincidentes, la huella de la mañana los dio por calibrados) CUANDO un intento de
  calibración escriba en DIgSILENT y no quede, EL SISTEMA quitará la huella (RF-47) de la calibración guardada de ese
  alimentador, para que la siguiente no se la salte.
- RF-63: (Ica, 2026-12-12) CUANDO el escaneo halle en «Sin proyecto» un dato mal escrito de un equipo del operador (la
  tensión fase-neutro de un banco, RF-58), EL SISTEMA lo corregirá en su variación también en una recalibración, sin
  deshacer nada de lo que el operador hizo a mano y sin cambiar lo que él decide (servicio, celdas, escalones; 101:RF-21),
  que solo dirá; y ese alimentador se recalibrará en P y Q aunque su huella (RF-47) sea la misma. (EBCIN114_1 y
  EBCIN114_2(1), con 6 kV en barras de 10 kV, entregaban 2,8 veces sus 450 kvar; el escaneo lo veía, la recalibración no
  lo corregía y la Q de IN112 e IN114 seguía calibrada con ese error. Usuario: «todas las modificaciones se hacen en el
  caso sin proyecto; eso debe considerarse sin deshacer nada; sobre eso se hace la recalibración de P y Q».)
- RF-64: (Ica, 2026-12-12) CUANDO la tensión nominal de un banco se aparte más de un 1 % de la de su barra (la fase-neutro
  de RF-58, la de 6·√3 o cualquier otra), EL SISTEMA le pondrá la tensión nominal de su barra con sus mismos kvar, y lo
  mismo hará el conversor con el banco fase-neutro de la fuente (115:RF-9). (El escaneo dejó EBCIN114_1 y EBCIN114_2(1)
  a 10,39 kV en barras de 10 kV y daban el 93 % de sus 450 kvar. Usuario: «los bancos deben tener 10 kV, no 10,39 kV».)
- RF-65: (Ica, 2026-12-12) CUANDO el escaneo corrija un equipo que graba una etapa activa del operador, EL SISTEMA lo
  corregirá en esa etapa y no en una variación propia; un equipo de la red base, que ninguna etapa graba, irá a la etapa
  en que el operador graba sus cambios de «Sin proyecto» si es suya y vale a la hora del caso; y retirará las variaciones
  ``Operacion_`` que solo graben equipos así corregidos. Lo que ninguna etapa del operador deje grabar irá a la
  variación propia, fechada dos ventanas
  (2 × 10⁶ s) antes de la hora más temprana de los casos con variaciones, para que ninguna recalibración (que adelanta
  10⁶ s la hora de sus casos, 081:RF-100) ni la reposición de una orden cancelada la deje después de la hora de un caso.
  (EBCIN114, en la red base, se corrigieron cuatro veces en etapas fechadas un segundo antes de la hora del momento; la
  hora de «Sin proyecto» pasó del 28-10 al 16-10, las etapas quedaron después y los bancos seguían en 6 kV, también en
  la calibración de IN112 e IN114.)
## Fuera de alcance

- Crear centrales o bancos desde el escaneo: solo se leen; los crea el operador o la
  calibración (spec 021).
- Emparejar de forma automática un generador con sus medidores CT por el nombre: lo elige el
  operador en la web (o el perfil, si los trae).
- Comparar el proyecto con el DGS original (lo hace la verificación del «Caso base», spec 015).



















- RF-61: (Nasca, 2026-12-12) CUANDO una calibración guardada tenga la misma huella (RF-47) pero no valga con las reglas
  de hoy, EL SISTEMA la rehará: una fija liberada por un motivo que ya no libera (039:RF-58) o la cabecera de una
  central sin la tasa en sus zonas (021:RF-91). LL202 había liberado su fija de 0 kW y NA205 cuadraba sin el 5 %; los
  dos se saltaban por la huella.
- RF-62: (Nasca, 2026-12-12) CUANDO el escaneo compare «Sin proyecto» con el «Caso base», EL SISTEMA no contará como
  tramos nuevos del operador los que puso el conversor: la conexión de su central y los cortes de la variación de
  fichas. NA205, sin incremento en el TXT, salía con «tramos nuevos».

