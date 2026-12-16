# Spec 022 — Red unida por zonal y SET

Estado: implementada (2026-12-13: RF-137, la cola de sistemas en la orden, T61; falta T62 en DIgSILENT) · antes implementada (2026-12-12: RF-133 a RF-136, la red al día en su variación solo con una fuente más reciente, T59; falta T60 en DIgSILENT) · antes implementada (2026-12-09: T33 cerrada con la calibración de Nasca del 04-12 y su cadena del 07-12; falta T47 en DIgSILENT) · antes implementada (2026-12-05: T23 cerrada con Chincha e Ica en DIgSILENT; falta T33 · RF-119 y T28, T31, T32 y T42 cerradas; 2026-12-03: RF-103 a RF-109 en código) · cumplida (revisión 033 del 2026-10-29) · Fecha: 2026-10-17

## Contexto y objetivo

Hoy la red unida pone una red externa por alimentador: cada uno es una isla con su fuente.
En NA293 + NA295 (2026-10-17) cada «External Grid» alimentaba su isla, y la calibración por
proyecto (021:RF-54) no tenía nada que acoplar. Los alimentadores de una misma SET comparten
su barra de media tensión, y la empresa los agrupa en zonales y sistemas eléctricos con su
sector típico y su norma (NTCSE, NTCSER). El usuario, el 2026-10-17, con la tabla pública
«Sistemas eléctricos EmpresaA» (4 zonales: Chincha, Pisco, Ica y Nasca; cada SET con sus
alimentadores): «propón la conversión por sistema eléctrico y SET en un solo DGS unido por
sistemas eléctricos y SET». El objetivo es un DGS con todos los alimentadores de la entrega
colgados de la barra de su SET y agrupados por zonal y sistema eléctrico, sin suponer nada
de una empresa en el código (constitución 13).

## Usuarios / actores

- Ingeniero de planificación desde la web: convierte la entrega entera y la importa en
  DIgSILENT como un proyecto.
- CLI en lote: la misma conversión.
- Los guiones de DIgSILENT (cargas, ajuste, obras, estudios) sobre ese proyecto.

## Historias de usuario

- H1: Como planificador quiero un solo DGS con todos los alimentadores en su SET y su zonal
  para estudiar la red como la opera la empresa.
- H2: Como planificador quiero que los alimentadores de una SET compartan su barra para que
  la calibración y las transferencias vean su acople.
- H3: Como planificador quiero agrupar resultados por sistema eléctrico para leer pérdidas y
  tensiones con su norma.
- H4: Como planificador quiero actualizar la tabla de la empresa cuando cambie sin tocar
  código.

## Requisitos funcionales (EARS)

Estructura de la empresa

- RF-1: DONDE el perfil de empresa trae una estructura, EL SISTEMA la leerá como zonales,
  cada zonal con sus SET, cada SET con sus alimentadores.
- RF-2: EL SISTEMA leerá de cada alimentador de la estructura su código, su SET, su
  sistema eléctrico (código y nombre), su sector típico y su norma.
- RF-3: El perfil de Empresa A traerá la estructura de la tabla pública «Sistemas
  eléctricos EmpresaA» (zonales Chincha, Pisco, Ica y Nasca).
- RF-4: CUANDO el operador sube en la web la tabla de la estructura en Excel, EL SISTEMA la
  usará en lugar de la del perfil para ese espacio.
- RF-5: SI la tabla subida tiene un alimentador sin SET, una SET sin zonal o un código
  repetido, ENTONCES EL SISTEMA la rechazará nombrando la fila.
- RF-6: MIENTRAS no haya estructura, EL SISTEMA convertirá la red unida como hasta ahora,
  con una red externa por alimentador.

Conversión unida por zonal y SET

- RF-7: DONDE hay estructura, EL SISTEMA escribirá en un solo DGS todos los alimentadores
  de la entrega.
- RF-8: EL SISTEMA pondrá una red (`ElmNet`) por zonal, con las SET y los alimentadores de
  ese zonal.
- RF-9: EL SISTEMA escribirá cada SET como una subestación con su código y su nombre («SET
  21 El Carmen»).
- RF-10: EL SISTEMA pondrá en cada SET una barra por cada tensión de media de sus
  alimentadores en la entrega (10 kV y 22,9 kV en Empresa A).
- RF-11: EL SISTEMA pondrá una red externa por barra de SET, con la consigna de tensión del
  perfil o 1,0 pu sin ella.
- RF-12: EL SISTEMA unirá la cabecera de cada alimentador a la barra de su SET y tensión
  con un interruptor de cabecera, en lugar de su red externa propia.
- RF-13: EL SISTEMA integrará en servicio, con su interruptor de cabecera cerrado, todo
  alimentador de la entrega, también los que la tabla marca «fuera de servicio» (usuario,
  2026-10-17: «no deberían estar fuera de servicio, tienes que integrarlo»).
- RF-14: EL SISTEMA definirá cada `ElmFeeder` en el cubículo de su interruptor de
  cabecera, hacia el alimentador.
- RF-15: EL SISTEMA escribirá cada sistema eléctrico como una zona de DIgSILENT con su
  código y su nombre, y asignará a ella los elementos de sus alimentadores.
- RF-16: EL SISTEMA guardará en cada zona su sector típico y su norma.
- RF-17: EL SISTEMA dibujará la cabecera de cada alimentador en sus coordenadas UTM de la
  entrega, en el mapa y en el diagrama.
- RF-18: EL SISTEMA situará la barra de cada tensión de una SET en las coordenadas de las
  cabeceras que cuelgan de ella, que coinciden (usuario, 2026-10-17: «cada cabecera
  coincide con la barra de 10 kV y 22,9 kV de la misma SET»).
- RF-18b: SI las cabeceras de una misma barra de SET no tienen las mismas coordenadas,
  ENTONCES EL SISTEMA pondrá la barra en las de la cabecera de menor código y lo avisará
  nombrando la SET.

Lo que no casa

- RF-19: SI un alimentador de la entrega no está en la estructura, ENTONCES EL SISTEMA lo
  pondrá en un grupo «Sin SET» con su red externa propia y lo avisará, sin bloquear.
- RF-20: SI un alimentador de la estructura no está en la entrega, ENTONCES EL SISTEMA lo
  listará en el informe de la conversión.
- RF-21: SI la tensión de la cabecera de un alimentador no casa con ninguna barra de su
  SET, ENTONCES EL SISTEMA creará la barra de esa tensión en la SET y lo avisará.

Medida por alimentador en la barra compartida

- RF-22: MIENTRAS varios alimentadores cuelgan de la misma barra de SET, EL SISTEMA medirá
  lo que entra en cada uno en su interruptor de cabecera, no en la red externa de la barra.
- RF-23: EL SISTEMA aplicará la medida de RF-22 en el ajuste a la máxima, en las cargas,
  en las obras y en los estudios.
- RF-24: CUANDO el operador calibra un proyecto unido por SET, EL SISTEMA calibrará juntos
  los alimentadores marcados (021:RF-54), con la consigna de tensión en la red externa de
  cada barra de SET (021:RF-61).

Puntos de enlace y oráculo de la red unida (usuario, 2026-10-17: «lo que debe identificar
son los puntos de enlace y abrirlos para ejecutar el flujo de potencia; ahí debe trabajar el
oráculo»)

- RF-26: EL SISTEMA identificará los puntos de enlace de la red unida: los nodos que
  comparten alimentadores distintos, de la misma SET o de SET distintas.
- RF-27: EL SISTEMA escribirá cada punto de enlace como un interruptor abierto entre los dos
  alimentadores, con su nombre, los dos alimentadores y sus dos SET.
- RF-28: CUANDO la red unida está armada, EL SISTEMA ejecutará el oráculo sobre ella entera
  (barras de SET, redes externas, interruptores de cabecera y enlaces abiertos) antes de
  escribir el DGS.
- RF-29: EL oráculo comprobará que cada barra alimentada lo está desde una sola barra de SET
  por los tramos y maniobras cerrados.
- RF-30: SI el oráculo encuentra un camino cerrado entre dos barras de SET, entre dos
  alimentadores o dentro de un mismo alimentador (un anillo), ENTONCES EL SISTEMA abrirá el
  punto de enlace de ese camino y lo dirá (usuario, 2026-10-17: los anillos «debe
  abrirlos»).
- RF-31: SI el camino cerrado de RF-30 no pasa por ningún punto de enlace, ENTONCES EL
  SISTEMA abrirá la maniobra o el tramo del camino más lejano de la barra de SET (el
  límite entre los dos alimentadores, o el punto del anillo más alejado de su cabecera) y
  lo dirá con su nombre.
- RF-32: EL oráculo calculará el flujo de potencia de la red unida con los enlaces abiertos
  y dará su veredicto por SET y por zonal.
- RF-33: SI el flujo del oráculo no converge, ENTONCES EL SISTEMA nombrará la SET cuya isla
  no converge y la barra de mayor error, y no lo dará por bueno.
- RF-34: EL SISTEMA dejará en el informe de la conversión cada punto de enlace abierto, con
  su motivo (RF-27, RF-30 o RF-31).

Calibración del sistema por barra de SET (usuario, 2026-10-17: «para hacer la calibración
de los sistemas se debe usar el máximo valor del Excel medidoralimentador en la columna
código alimentador Barra, con su medidor, su nivel de tensión y siglas: AL es Alto la Luna;
por ejemplo, la barra B-PA2T1, 22,9, PA, es la barra de 22,9 kV de la SET Paracas»)

- RF-35 a RF-36: no se usan (nunca se definieron: los requisitos de las barras de SET
  empezaron en RF-37).
- RF-37: EL SISTEMA leerá del libro de medidores por alimentador las filas de barra: las
  que en «código alimentador» dicen «Barra», con su medidor, su nivel de tensión y sus
  siglas.
- RF-38: EL SISTEMA asignará cada medidor de barra a la barra de la SET de sus siglas y su
  nivel de tensión, con las siglas de cada SET de la estructura del perfil (AL → SET 73 Alto
  la Luna, PA → SET 72 Paracas…).
- RF-39: CUANDO el operador calibra un proyecto unido por SET, EL SISTEMA tomará como
  objetivo de cada barra de SET con medidor la máxima, registro a registro, de la suma de
  sus medidores de esa tensión (los de cada transformador, T1 y T2).
- RF-40: EL SISTEMA tomará la fecha y hora del registro de RF-39 como el instante
  coincidente de todos los alimentadores de esa barra.
- RF-41: CUANDO se identifica la máxima de una barra de SET, EL SISTEMA calibrará cada
  alimentador de esa barra con su propio medidor en la misma fecha y hora de esa máxima,
  coincidente con el medidor de barra (021:RF-50), cada uno con su factor de escala y sus
  fijas con su EA/ERI (usuario, 2026-10-17: «los alimentadores de la misma barra se deben
  calibrar con la misma fecha del medidor de barra, con fecha coincidente»).
- RF-41b: EL SISTEMA dará en el informe, por barra de SET, lo que entra desde su red externa
  frente al medidor de barra en ese registro.
- RF-41c: SI un alimentador de la barra no tiene registro en esa fecha y hora, ENTONCES EL
  SISTEMA lo dirá y no lo calibrará (021:RF-53).
- RF-42: SI una barra de SET no tiene medidor de barra, ENTONCES EL SISTEMA calibrará cada
  alimentador de esa barra con la máxima de su propio medidor, como hasta ahora.
- RF-43: EL SISTEMA no usará los medidores de barra de 220 kV: la SET entra sin su
  transformador de potencia. (Cambiado por RF-84 el 2026-10-27: los de 60 kV sí se usan.)
- RF-44: DONDE un medidor de barra es de una central («Barra CT», «CTBarra»: CT_PEDREG en la
  barra de 10 kV de Pedregal), EL SISTEMA pondrá la central en esa barra con la P y Q
  medidas en el registro objetivo de la barra, como la central de 021:RF-35.
- RF-45: SI unas siglas del libro no están en la estructura, ENTONCES EL SISTEMA las tomará
  como una barra suelta propia (alimentadores nuevos: CHN, PO y Chiribamba en Empresa A
  , usuario 2026-10-17), con su red externa, a la que colgarán los alimentadores de la
  entrega con esas siglas, calibrada con su medidor, y lo dirá.
- RF-46: La estructura del perfil de Empresa A dará a SEIN las siglas SI (B-SI1T1 es su
  barra de 10 kV).

Una opción propia, sin mezclas (usuario, 2026-10-18: «este es otra opción, por sistema
eléctrico la conversión unida; dos o más son otras opciones de conversión en DGS; no debe
ser mezclado para nada los proyectos de conversión»)

- RF-47: EL SISTEMA ofrecerá la conversión por sistema eléctrico como una opción propia, aparte
  de unir dos o más alimentadores y de convertir por alimentador.
- RF-48: CUANDO el operador convierte por sistema eléctrico, elegirá un zonal o todos, y EL
  SISTEMA convertirá todos los alimentadores de la entrega de ese zonal (con todos, también
  los «Sin SET»).
- RF-49: EL SISTEMA nombrará el DGS por sistema eléctrico «SISTEMA_<zonal>», o
  «SISTEMA_ELECTRICO» con todos, y lo registrará como de tipo «sistema».
- RF-50: MIENTRAS el operador une dos o más alimentadores, EL SISTEMA no usará la estructura:
  la red unida queda como antes (RF-6).
- RF-51: EL SISTEMA no mezclará un DGS ni un proyecto de DIgSILENT por sistema eléctrico con
  los de unir ni con los de un alimentador: su nombre, su registro y su proyecto son propios.

Calibración por sistema eléctrico (usuario, 2026-10-18: «la calibración debe hacerse por
sistema eléctrico»)

- RF-52: CUANDO el operador calibra un proyecto por sistema eléctrico, EL SISTEMA calibrará
  a la vez, en los mismos flujos, todos los alimentadores del sistema que tengan medidor
  (021:RF-54), con la máxima de barra y su instante coincidente donde la barra tenga
  medidor (RF-39 a RF-46).
- RF-53: SI un alimentador del sistema no tiene medidor de alimentador ni de barra,
  ENTONCES EL SISTEMA lo dirá en el plan y en el resultado, y lo dejará con la demanda del
  archivo en los mismos flujos (Nasca, 2026-10-18: 15 de sus 17 alimentadores sin medidor).
- RF-54: CUANDO el operador elige un proyecto por sistema eléctrico en la calibración, EL
  SISTEMA propondrá todos los alimentadores del sistema y la máxima por barra de SET.
- RF-55: SI la demanda medida de un alimentador supera lo que su red puede dar (sus fijas
  más la potencia instalada de sus escaladas por el factor de potencia del perfil),
  ENTONCES EL SISTEMA no lo calibrará, lo dirá con las dos cifras y calibrará los demás
  (Chincha, 2026-10-18: TM196 medía 3 133 kW con unos 230 kVA instalados; su factor 13,7
  impedía converger al sistema entero).
- RF-56: EL SISTEMA dará una herramienta de línea de órdenes que, por la API de la web,
  convertirá, importará y calibrará un sistema eléctrico entero, retomará lo que el espacio
  ya tenga hecho y reintentará cuando la web corte una consulta mientras trabaja.

Reconstrucción por medida (usuario, 2026-10-18: «revisa en los archivos originales los tres
alimentadores; deberían estar completos; si no, debe reconstruirlos y activarlo». TM196 trae 4
tramos y mide 3 133 kW: su red está en la de TM194, a 78 m y sin el tramo que los une; TM191,
fuera de servicio y sin medidor, a 15 m de TM195)

- RF-57: DONDE el operador pide reconstruir un alimentador al convertir por sistema
  eléctrico, EL SISTEMA buscará el nodo de otro alimentador de la misma tensión más cercano
  a su red, hasta 100 m, y añadirá el tramo que falta entre los dos, anotado como
  reconstrucción.
- RF-58: CUANDO la medida del alimentador reconstruido es mayor que cero, EL SISTEMA abrirá,
  en el camino de la cabecera del otro al nodo de unión, el punto que deja aguas abajo la
  parte de su potencia instalada en la proporción de las dos medidas, y pasará lo de aguas
  abajo al reconstruido.
- RF-58b: SI el donante tiene medida, ENTONCES EL SISTEMA no le quitará toda su red: cuando
  ningún corte del camino deja la proporción, partirá su cabecera, de modo que el donante
  conserve con su interruptor las ramas de la cabecera cuya potencia instalada se acerque a
  su parte y el reconstruido reciba las demás (usuario, 2026-10-18: «TM194 sí existe, tiene
  su medidor; no puede quedar afuera para nada»; TM194 mide 31 kW, máxima propia 224 kW).
- RF-59: SI el alimentador reconstruido no tiene medidor, ENTONCES su medida será la máxima
  de su barra de SET menos las de los demás alimentadores de la barra en ese instante, y con
  cero o menos el tramo nuevo quedará abierto: activado sin carga pasada.
- RF-60: SI no hay nodo de otro alimentador de su tensión a menos de 100 m, ENTONCES EL
  SISTEMA lo dirá y convertirá el alimentador como está.
- RF-61: EL SISTEMA aceptará las reconstrucciones en la conversión por sistema de la web y
  la herramienta de RF-56 las pedirá con sus medidas.
- RF-63: MIENTRAS un alimentador esté reconstruido por medida, EL SISTEMA calibrará con el
  kVA de las SED que le asigna el DGS reconstruido, y no con el de la entrada original
  (TM196 seguía con sus 339 kW de la entrada y no se calibraba).
- RF-62: CUANDO se implementan los transformadores de las fijas sobrecargadas de varios
  alimentadores de un proyecto (020:RF-15), EL SISTEMA los cambiará todos y recalibrará el
  proyecto una sola vez (Chincha, 2026-10-18: CA191, PE192 y PN193 no convergían por sus
  fijas sobre transformadores pequeños; uno a uno, cada uno recalibraba el sistema).

Una red por SET en un zonal grande (usuario, 2026-10-23: «el sistema eléctrico Nasca hay que
dividirlo por sus SET; la hoja en DIgSILENT no alcanza; mejor por SET». El zonal Nasca va de
la costa a la sierra, de SET 91 Nasca a SET 96, y su diagrama único no cabe en la hoja)

- RF-64: DONDE la estructura marca un zonal como dividido por SET, EL SISTEMA pondrá en ese
  zonal una red (`ElmNet`) por cada SET con alimentadores en la entrega, en lugar de la red
  del zonal de RF-8.
- RF-65: EL SISTEMA dará a cada red de RF-64 su propio diagrama, con la hoja a la medida de
  esa SET y sus alimentadores.
- RF-66: EL SISTEMA nombrará cada red de RF-64 con su zonal y su SET («Nasca SET 92
  Llipata»).
- RF-67: MIENTRAS un zonal no esté marcado como dividido por SET, EL SISTEMA mantendrá una
  sola red para todo el zonal (RF-8).
- RF-68: EL SISTEMA pondrá cada punto de enlace entre dos SET de un zonal dividido en la red
  de la SET de menor código, abierto (RF-27) y dibujado en su diagrama.
- RF-69: EL SISTEMA importará, verificará el «Caso base» y calibrará por sistema eléctrico un
  proyecto con redes por SET igual que uno con una red por zonal.
- RF-70: La estructura del perfil de Empresa A marcará el zonal Nasca como dividido por
  SET.

SET y alimentadores nuevos de la entrega (usuario, 2026-10-23: «en los TXT cargados existe
una nueva SET que no está en el sistema eléctrico y no carga para conversión, SET Chincha
Nueva (CHN); sus alimentadores deben considerarse, y otros que existan, cada vez que se
cargan archivos nuevos, TXT, MDB y VNR-GIS». La entrega RED_231026 trae 101 alimentadores y
siete no estaban en la tabla de la empresa: CN191, CN192, CN193 y CN291, de la SET nueva;
PA219, junto a las cabeceras de Paracas; COH191 y SC215. Quedaban «Sin SET» y la conversión
por zonal los dejaba fuera)

- RF-71: CUANDO un alimentador de la entrega no está en la estructura y sus siglas (las
  letras de su código antes del número: «PA» de PA219) son las de una SET de la estructura,
  EL SISTEMA lo pondrá en esa SET.
- RF-72: CUANDO un alimentador de la entrega no está en la estructura y sus siglas son las
  de alimentadores de la estructura que están todos en una misma SET, EL SISTEMA lo pondrá
  en esa SET.
- RF-73: SI las siglas de un alimentador nuevo no llevan a ninguna SET (RF-71, RF-72),
  ENTONCES EL SISTEMA creará una SET deducida, con código «SET» y sus siglas, que reúna a
  todos los alimentadores nuevos con esas siglas.
- RF-74: EL SISTEMA pondrá cada SET deducida de RF-73 en el zonal del alimentador de la
  estructura cuya cabecera esté más cerca de la de alguno de sus alimentadores.
- RF-75: SI ningún alimentador de una SET deducida tiene coordenadas en su cabecera,
  ENTONCES EL SISTEMA lo dejará «Sin SET» (RF-19).
- RF-76: EL SISTEMA dará a un alimentador colocado por RF-71 o RF-72 el sistema eléctrico
  que comparten los alimentadores de su SET, y ninguno si no comparten uno; a los de una
  SET deducida, ninguno.
- RF-77: EL SISTEMA aplicará RF-71 a RF-75 a toda entrega que se cargue, sea TXT, MDB o
  VNR-GIS, y con la estructura del perfil o la subida en Excel, en la web y en el CLI.
- RF-78: EL SISTEMA avisará de cada alimentador colocado por RF-71 a RF-74, con su SET, su
  zonal y la regla que lo colocó, en el resumen de la estructura y en el informe de la
  conversión, sin bloquear.
- RF-79: La estructura del perfil de Empresa A tendrá la SET Chincha Nueva (siglas CN),
  en el zonal Chincha, con CN191, CN192, CN193 y CN291 en el sistema eléctrico SE0043
  Chincha (usuario, 2026-10-23).
- RF-80: La estructura del perfil de Empresa A pondrá PO191, de la SET 75 Pampa de
  Ocas, en el sistema eléctrico SE0046 Pisco (usuario, 2026-10-23).
- RF-81: CUANDO una SET de la estructura declare varias siglas, EL SISTEMA tratará como el
  mismo alimentador los códigos que solo difieren en esas siglas: en la estructura, en el
  libro de medidores (sus medidores y si es de la red) y en la barra de su SET. La SET
  nueva Chincha Nueva viene en RED_231026 como CN191 a CN291 y en los libros de la empresa
  como CHN191 a CHN291, con el medidor de barra CHNB1T1; en la web sus alimentadores no
  encontraban medidor y su barra quedaba suelta (usuario, 2026-10-27). El perfil de
  Empresa A da a la SET QHN las siglas CN y CHN; sin siglas declaradas no se casa nada.
- RF-82: La web tendrá, junto a «Convertir sistema», un desplegable con las SET de la
  entrega (las del sistema elegido, o todas), cada una con sus alimentadores, y un botón
  «Convertir SET» que convierte solo esa SET como en su sistema: su red, sus barras y la
  red externa de cada barra (usuario, 2026-10-27: «debe haber botón para conversión por
  sistema y SET»). La API (`/convert/sistema`) aceptará `sets` y rechazará una SET que
  no esté en la estructura.
- RF-83: La web pedirá la estructura al cargar la entrega, no al enfocar un desplegable:
  el de sistemas estaba desactivado sin ella, nunca recibía el foco y no aparecía ningún
  sistema ni la SET nueva Chincha Nueva (usuario, 2026-10-27).
- RF-84: CUANDO el libro de medidores traiga filas de barra de 60 kV (columna ALIMENTADOR
  «Barra…», MEDIDOR, nivel de tensión y SET), EL SISTEMA calibrará cada sistema eléctrico
  con la máxima de la barra de 60 kV de cada SET: la suma, registro a registro, de sus
  medidores de 60 kV, y todos los alimentadores de esa SET, de cualquier tensión, en esa
  fecha y hora (usuario, 2026-10-27: «la calibración de cualquier sistema eléctrico debe
  ser con el máximo valor de barras en 60 kV, emparejando la columna alimentador, que ahí
  dice barra de 60 kV, MEDIDOR y columna SET»). Prevalece sobre la barra de media de RF-38.
- RF-85: EL SISTEMA reconocerá la columna «SET» del libro de medidores como la de las
  siglas, y su valor por las siglas de la SET, su código («SET 61») o su nombre.
- RF-86: SI una SET no tiene medidor de barra de 60 kV, ENTONCES EL SISTEMA seguirá con su
  barra de media (RF-38 a RF-42); SI un medidor de 60 kV no es de ninguna SET de la
  estructura, ENTONCES lo dirá y no lo usará, sin barra suelta; los de 220 kV no se usan.
  SI un medidor de una barra no tiene registros en el periodo (B-PA6T1 en julio de 2026),
  ENTONCES EL SISTEMA lo dirá y sumará la barra con los demás. Una columna SET vacía se
  deduce del nombre del medidor (TMB6T2 → SET 62), y un medidor en dos SET se avisa.
- RF-87: Una SET tiene 1, 2 o 3 transformadores (T1, T2, T3 en el rótulo «Barra60KV_T2» o
  en el medidor, B-PA6T2, TA6TR2). EL SISTEMA sumará, registro a registro, los medidores
  de todos sus transformadores en cada barra (la de 60 kV y cada una de media), dirá de
  qué transformador es cada medidor en el resultado y el Registro, y avisará si los
  transformadores medidos en 60 kV no son los mismos que en media (usuario, 2026-10-27).
- RF-88: Los medidores que empiezan por CT son centrales térmicas. La web listará las del
  libro con su SET y su nivel, y el operador dirá si cada una está en la barra de su SET
  (CT_PEDREG, en la de 10 kV de Pedregal) o en un tramo de media de un alimentador (la de
  Nasca, CT_BH4 NA, en la troncal de 22,9 kV de NA295); la propuesta sale de
  `centrales_termicas` del perfil. EL SISTEMA pondrá la de barra como generador en esa
  barra con su medida en el instante de la barra de 60 kV, y la de tramo no la pondrá en
  la barra: la medirá con su alimentador, en ese mismo instante (021:RF-28) (usuario,
  2026-10-27).
- RF-89: SI la barra de 60 kV de una SET marca, en su instante, menos de la mitad de lo
  que dan sus barras de media menos la generación de sus centrales, ENTONCES EL SISTEMA lo
  dirá (otra unidad o un medidor mal configurado: CHNB6T1 de Chincha Nueva, 8,3 frente a
  ~3 300 kW, en DIgSILENT el 2026-10-28) y usará igual su instante, que no cambia con la
  unidad.
- RF-90: CUANDO una SET de la estructura declare varias siglas, la primera será la
  canónica, y EL SISTEMA nombrará con ella al alimentador desde la carga de la fuente
  (inventario, DGS, web y calibración): la red de RED_231026 trae CN191 a CN291 y la SET
  Chincha Nueva se declara `["CHN", "CN"]`, así que son CHN191 a CHN291 (usuario,
  2026-10-28: «debes corregirlo con los CHN desde la carga de los TXT en la web»). Sin
  perfil, el nombre de la red tal cual.
- RF-91: EL SISTEMA buscará la máxima de la barra de 60 kV solo entre los registros que
  tienen también todos los medidores de los alimentadores de su SET, para que el instante
  coincida en todos; si la máxima sin esa condición cae en un registro que falta en alguno,
  lo dirá con las dos fechas (CHNB6T1 dio el 2026-07-24 11:45 y CHN191, CHN192 y CHN291 no
  tenían ese registro y quedaban sin calibrar, DIgSILENT, 2026-10-28).
- RF-92: no se usa (nunca se definió: la herramienta de las hojas entró como RF-93).
- RF-93: EL SISTEMA dará una herramienta de solo lectura que compare en DIgSILENT la hoja de
  cada diagrama con sus gráficos y conectores y diga, por diagrama, su formato, su
  orientación y si todo cae dentro. Usuario, 2026-10-29: no había ninguna en `tools/`
  (`prueba_representacion.py` mira el DGS). Medido ese día en Nasca por SET: DIgSILENT crea
  la hoja a la medida y la orienta él (vertical la SET 92, la 53 y la 56, más altas que
  anchas); los vectores de los conectores traen −1 en los puntos sin usar, que no son del
  dibujo. No hace falta orientar las hojas al importar.

Todos los sistemas por SET (usuario, 2026-12-01: «debe ser todos los sistemas como sistema
Nasca, sí o sí separado o dividido por su SET y cada SET en su Grid individual en DIgSILENT,
como se hizo en Nasca». Ese día el DGS del sistema Pisco salía con una sola red, «Pisco»,
porque solo el perfil de Empresa A marcaba Nasca como dividido; cualquier otro sistema, de
cualquier empresa o fuente, quedaba en una red por zonal)

- RF-94: EL SISTEMA pondrá siempre una red (`ElmNet`) por cada SET con alimentadores en la
  entrega, en todos los zonales y sistemas eléctricos, de cualquier empresa y de cualquier
  fuente (TXT, MDB o VNR-GIS, con la estructura del perfil o la deducida de la fuente), con
  su diagrama (RF-65), su nombre de zonal y SET (RF-66) y los enlaces entre SET como en
  RF-68. No dependerá de ninguna marca del perfil.
- Aclaración de RF-64, RF-67 y RF-70 (2026-12-01): sustituidos por RF-94. La marca
  `dividir_por_set` de un perfil ya no cambia nada; una red por zonal no se genera nunca.

Sobrecarga real frente a dato roto (2026-12-01, sistema Ica: SL146 medía 2 087 kW, una punta de la tarde que se repite
en julio (mediana de los máximos diarios 1 886 kW), y su red daba 1 838 kW con sus SED a su placa; RF-55 lo dejaba sin
calibrar con un factor de 1,14, cuando la misma conversión mostraba SED reales al 480 %)

- RF-95: EL SISTEMA aplicará RF-55 solo cuando la demanda medida pase de las fijas más 1,5 veces la potencia instalada
  de las escaladas por el FP, la carga cíclica normal de un transformador de distribución (IEC 60076-7); entre su placa
  y ese límite calibrará el alimentador y dirá el factor con que sus escaladas pasan de su placa.

La red de un alimentador en otro, sin que nadie la pida (usuario, 2026-12-01: «sí, corrige lo de TM104 y TM106 en el
conversor». En la entrega TXT, TM106 tiene 4 tramos y una SED, y mide 3 420 kW; TM104 tiene 538 tramos y 101 SED, y dos de
sus clientes miden el 476 % y el 6 066 % de su cabecera: el GIS no recoge que TM106 alimenta parte de lo que pone en
TM104. Es el caso de TM196 y TM194 (RF-57 a RF-59), que el operador tenía que pedir con --reconstruir)

- RF-96: CUANDO la calibración de un sistema eléctrico halle un alimentador cuya medida pase de lo que su red puede dar
  (RF-55 con RF-95) Y un alimentador de su misma SET tenga un cliente fijo cuya energía pase de la de su cabecera (el
  donante), EL SISTEMA lo reconstruirá por medida con la red vecina (RF-57 a RF-59) sin que se pida, una vez por
  alimentador, lo dirá y calibrará de nuevo el sistema; si no hay red vecina a menos de 100 m, seguirá RF-60. Sin
  donante, no tocará su red y dirá que revise su medidor. Nasca, 2026-12-01: sin esa segunda condición se reconstruyeron
  LL101, LL202, LL203 y LL204 porque sus medidores daban de 5 a 30 MW (LL203, una mediana de 24,5 MW en todo julio y
  2 300 registros desbordados), y la corrida se canceló antes de importar.

Informe

- RF-97: (usuario, 2026-12-01: «los que no tienen medidor no deberían tener fuente; esos alimentadores no deberían
  entrar a la conversión») CUANDO se convierta un sistema y el espacio tenga la tabla de equivalencias de los medidores
  de cabecera, EL SISTEMA dejará fuera de la conversión los alimentadores que la tabla no asocia a ningún medidor: están
  fuera de servicio; lo dirá con sus nombres. Sin tabla, o si la tabla no asocia a ninguno del sistema, entran todos.
  `tools/sistema_web.py` cargará la tabla antes de convertir. Ese día, 7 de Nasca, 3 de Chincha y 5 de Pisco sin medidor
  entraban en los flujos con la demanda del archivo.
- RF-98: (usuario, 2026-12-03: «si existe nuevas SED, tramos se actualiza en todos los casos… sin necesidad de
  reconvertir todo en bloque») EL SISTEMA reconocerá como la misma barra la del archivo nuevo que esté en el mismo
  sitio (menos de 5 m) y a la misma tensión que una del proyecto, tenga o no el mismo nombre. El mismo nombre en otro
  sitio es otra barra: el TXT de Pisco del 23-10 reusó números de nodo (su 19952 era el 20592 anterior). Entre varias
  candidatas gana la más cercana, en todo el sistema a la vez.
- RF-99: EL SISTEMA comparará el DGS con que se creó el proyecto con el del archivo nuevo, de la misma fuente, y dirá
  los alimentadores, fuentes, SED, tramos, seccionadores y barras nuevos, cambiados y quitados, por su nombre.
- RF-100: CUANDO el proyecto de DIgSILENT del sistema ya exista, EL SISTEMA no lo reconvertirá: llevará a su red base,
  con el «Caso base» activo y sin variaciones grabando, solo lo nuevo, cada elemento unido en su nodo exacto (su barra
  del proyecto o la copiada con su GPS), las SED y las SET nuevas con su subestación entera y los alimentadores nuevos
  con su cabecera; las variaciones del operador y del conversor («Sin proyecto», con cargas, «Con proyecto») no se
  tocan.
- RF-101: EL SISTEMA no borrará lo quitado en el archivo nuevo (puede tener encima trabajo del operador): lo dirá.
  Tras actualizar, dirá si el flujo del «Caso base» converge y borrará el proyecto temporal de la importación.
- RF-102: (Pisco, 2026-12-03: SE30302 pasó de monofásica a trifásica y DIgSILENT rechazaba el flujo, «the no. of
  phases (3)… must be less than or equal to the no. of phases (1) of the terminal»; SEC_1091_1062826 se partió y acaba
  en un nodo nuevo) De lo que ya existe y cambió, EL SISTEMA llevará a la red base sus atributos, su tipo, las fases de
  sus barras (`phtech`) y de sus cubículos (`it2p1`..`it2p3`) y el nodo de cada extremo; una barra renumerada en el
  mismo sitio no es otro extremo.
- RF-103: (usuario, 2026-12-03: «si el proyecto ya existe en DIgSILENT no se reconvierte… el conversor decide solo») CON
  un proyecto ya importado y otra conversión de la misma fuente en el espacio, EL SISTEMA actualizará su red por
  diferencias antes de calibrar (`POST /powerfactory/actualizar-red`, y `tools/sistema_web.py` sin `--reconvertir`),
  tomará el DGS de la ejecución más reciente de esa fuente que tenga la red convertida, saltará lo que ya está en la red
  base (una segunda actualización no duplica nada ni rehace un cubículo que ya está en su barra) y, solo si el flujo del
  «Caso base» converge, pasará el vínculo a la fuente nueva con los alimentadores nuevos; si no, el vínculo sigue con la
  anterior y se dice por qué.
- RF-104: (usuario, 2026-12-03: «si no había ninguna modificación al hacer la comparación de algún alimentador del
  sistema, ya no se toca, se mantiene y continúa con el flujo que le falta, o si está completo hasta con proyecto se
  mantiene… debe evitar hacer doble trabajo») EL SISTEMA repartirá lo nuevo, lo cambiado y lo quitado entre los
  alimentadores por la topología del DGS (desde su cubículo de cabecera, sin volver a la barra de la SET ni cruzar un
  seccionador abierto) y recalibrará solo los que cambian; la P y la Q de una carga en el archivo no cuentan como cambio
  de la red (la calibración reparte la medida de cabecera, 041) y un alimentador que el archivo ya no trae se conserva
  sin recalibrar. Pisco (2026-12-03): cambian 8 de 22 (AL105, AL108, PA111, PA217, PI102, PO101 nuevo, SI112; SC215
  quitado) y 380 cargas solo en su Q.
- RF-105: (usuario, 2026-12-03: «se escaneó todo el sistema y no había nuevas SED y nuevos tramos, verdad, según los
  nuevos TXT»; «esto que te dije debe ser parte del flujo del conversor, implementado, no solo en tu memoria») CUANDO
  actualice un proyecto por diferencias, EL SISTEMA dirá, alimentador por alimentador, cuántas SED, tramos,
  seccionadores y barras trae nuevos, cambia o quita el archivo, la lista de las SED nuevas y quitadas, y cuántos de
  ellos ya estaban en DIgSILENT (no se duplican) frente a los que copia; el escaneo dirá que sus tramos nuevos y
  cambiados son los del operador. Pisco: 7 SED y 18 tramos nuevos que ya estaban.
- RF-106: (Pisco, 2026-12-03: el archivo nuevo trae la red «Pisco SET 35 Pampa de Ocas» y ya no «Pisco SET SC»; la
  verificación decía «No está la red SISTEMA_PISCO en el proyecto» y la calibración no tenía ningún alimentador
  verificado) SI el proyecto no tiene alguna de las redes del archivo pero sí otra de ellas, ENTONCES EL SISTEMA
  verificará el «Caso base» con todas las redes del proyecto y dirá en un aviso las que faltan; nada se bloquea.
- RF-107: (Pisco, 2026-12-03: la calibración se cortó tras actualizar y, al retomar, la red ya estaba al día y se habría
  recalibrado todo el sistema) EL SISTEMA guardará los alimentadores que cambió la última actualización y, mientras el
  vínculo siga en esa fuente, los devolverá como pendientes para recalibrar solo esos al retomar.
- RF-108: (Pisco, 2026-12-03: 8 tramos SEC_1091_* con otro extremo y otro largo conservaban el trazado viejo; la
  verificación del «Caso base» los daba «sin su trazado GPS» y no verificaba ningún alimentador) CUANDO actualice un
  proyecto por diferencias, EL SISTEMA pondrá el trazado de cada tramo y el punto de cada barra que estén en el proyecto
  y en el archivo como los da el archivo, sin tocar lo que el operador añadió y el archivo no trae; un proyecto
  actualizado antes de este requisito lo recibe una vez al retomar.
- RF-109: (usuario, 2026-12-03: «los elementos y tipos según el manual de DIgSILENT deben estar implementados en el
  conversor para que haga las correcciones y actualizaciones en físico en DIgSILENT»; Pisco: los elementos de la SET
  nueva «Pisco SET 35 Pampa de Ocas» se copiaron en la red con más barras) SI el archivo trae una red que el proyecto no
  tiene, ENTONCES EL SISTEMA la creará en Network Data, la activará en cada caso de estudio (UserManual §4.5.5, §8.3,
  §12.3; PythonReference p. 115) y moverá a ella sus subestaciones, barras y tramos con `Move` (PythonReference p. 76),
  sin tocar las redes que el proyecto ya tiene; la verificación cuenta solo las redes activas en el caso.
- RF-110: (Pisco, 2026-12-03: tras crear PO101, sus 88 cargas seguían con la extensión de datos `p:alimentador` = AL108;
  la calibración, que une la topología y esa etiqueta, daba a AL108 112 cargas y −1 089 kW de pérdidas) CUANDO actualice
  por diferencias, EL SISTEMA pondrá en la extensión de datos `p:alimentador` de cada elemento del archivo (UserManual
  §19.3: atributo guardado del proyecto, con prefijo `p`) el alimentador que le da el archivo nuevo, si es uno solo y
  distinto del que tiene, y lo dirá; lo que el archivo no trae (lo del operador) y los proyectos sin esa extensión no se
  tocan. Se repara también en un proyecto ya al día, una vez.
- RF-111: (Pisco, 2026-12-03: la recalibración del 03-12 tomó solo los 7 alimentadores que cambiaban. PA110, sin validar
  el 01-12, y AL107, SI114, PA218 y PI101, nunca calibrados, se quedaron así, rotulados «sin medidor». Usuario: «no se
  debe hacer dos veces el mismo trabajo que ya fue terminado») CUANDO recalibre un proyecto existente sin una lista de
  alimentadores, EL SISTEMA calibrará los que cambian más los que tienen medidor y no tienen una calibración aplicada
  válida (039:RF-47) en ningún espacio, dirá cuáles y por qué, y no repetirá los que ya valen. SI ninguno cambia y todos
  valen, ENTONCES no recalibrará (salvo `--recalibrar-todo`). CUANDO se pida «Con proyecto» de un alimentador sin
  calibración válida, EL SISTEMA lo calibrará antes, en la misma orden.
- RF-112: (usuario, 2026-12-03: «los que no tienen medición no deberían pasar, en este caso solo desactivarlos, y no es
  necesario calibrar si no tienen fuente»; Pisco: AL107 y SI114 sin kW positivo en su máxima, PA110 y PA218 con el
  medidor de un cliente, PI101 sin registro en el instante del sistema) SI un alimentador del proyecto no tiene una
  medición de cabecera válida (sin medidor en la tabla de equivalencias, 022:RF-97; una máxima que no se puede usar; o un
  medidor que no parece su cabecera, 039:RF-42), ENTONCES EL SISTEMA no lo calibrará, abrirá su cabecera (el interruptor
  del cubículo de su `ElmFeeder` o, sin él, la rama) en los escenarios de «Sin proyecto» y «Con proyecto», lo dejará fuera
  de «Con proyecto» y dirá su causa; no volverá a pedirlo como pendiente (RF-111) mientras no se calibre. Nunca se le
  supone sin medidor por no tener una calibración en el espacio (AL209 y CHI201, calibrados en otro espacio). Si los
  únicos por calibrar quedan fuera de servicio y nada falla, el sistema sigue con sus cargas nuevas y su «Con proyecto»
  (Nasca, 2026-12-04: «0 válidos, 0 con fallos» paraba antes de las cargas del V4).
  Enmienda (Pisco, 2026-12-11; usuario: «las fuentes que no tienen medición se desactivan; eso ya está definido»): vale
  también en un proyecto existente (101:RF-23 enmendado), y el medidor cuya máxima no se puede usar llega al plan aunque
  no se elijan alimentadores a mano: PI101, sin un kW en 2026, quedaba «sin medidor» y en servicio.
  En una recalibración, el alimentador sin medición válida (con error o sin un kW positivo) va al plan aunque la huella
  (028:RF-47) no lo elija. (Pisco, 2026-12-11: PI101, sin un kW en 2026, no estaba entre los elegidos y seguía en servicio.)
- RF-113: (usuario, 2026-12-04: «sí, hazlo», tras ver que las hojas PU2 y PU3 de PU202 y PU203, en Nasca, solo traen
  la tensión, mientras su barra de 22,9 kV en la SET 53, con el medidor B-PU2T1, mide kW y kVAR) SI ninguno de los
  alimentadores de una barra de media tiene potencia propia en su medición y su barra sí la mide en el instante, ENTONCES
  EL SISTEMA los calibrará con la de su barra, repartida por sus kVA instalados (a partes iguales si falta el de alguno),
  y lo dirá. SI alguno de esos alimentadores estaba fuera de servicio por RF-112, ENTONCES EL SISTEMA cerrará otra vez su
  cabecera en los mismos escenarios, lo sacará de los fuera de servicio y lo llevará a «Con proyecto». Un alimentador
  fuera de servicio se calibra otra vez cuando se pide por su nombre.
- RF-114: (Pisco, 2026-12-04: SI114 es un tramo de 127 m que sale de la barra y no llega a ninguna SED; su cabecera mide
  24 kW y −22 kVAR, y la recalibración lo daba como fallo, «No hay demanda que escalar», y paraba el sistema; regla
  deducida de «nada a medias» y «el conversor debe seguir su flujo sin depender de nada») SI un alimentador no tiene
  ninguna carga en la red del proyecto (ni SED ni cliente), ENTONCES EL SISTEMA lo dejará fuera de servicio como al que no
  tiene medición (RF-112), no lo calibrará, no lo contará como válido ni como fallido, dirá lo que mide su cabecera para
  revisar la fuente, y no lo volverá a pedir como pendiente (RF-111). (Enmendado el 2026-12-11; usuario: «lo que no tiene
  medición, o tramos y redes con solo fuente, también se deja sin servicio; luego no se hace nada en estos». Antes quedaba
  en servicio con solo su línea.)
- RF-115: (Chincha, 2026-12-04: el vínculo nombraba un proyecto que ya no estaba en DIgSILENT; la cola pasó a otro
  Chincha con `--proyecto` y este tomó por diferencias la red de la fuente, con una SET nueva y SED movidas, cuando
  solo se pedía recalibrar; su «Caso base» dejó de converger) SI el espacio tiene vinculado un proyecto para el
  sistema y la orden pide otro proyecto de ese mismo sistema, ENTONCES EL SISTEMA parará antes de actualizar la red,
  verificar o recalibrar, y dirá cuál está vinculado y que se vincule el que corresponde o se importe uno nuevo. Sin
  proyecto vinculado, el proyecto pedido se calibra como siempre (101:RF-17).
- RF-116: (Chincha, 2026-12-04: PE104 y PN106 tenían su máxima de 2026 en febrero, 5 912 y 6 589 kW, cuando aún llevaban
  parte de lo que hoy lleva la SET CHN Chincha Nueva, que empezó a medir el 27 de julio; su red en la fuente vigente da
  3 561 y 3 606 kW a su placa y no se calibraban; regla deducida de «la máxima de cada alimentador del año» y «todos
  deberían salir válidos») SI con la máxima propia un alimentador mide más de lo que su red puede dar (RF-55, RF-95) y
  ningún vecino de su SET lleva su red (RF-96), ENTONCES EL SISTEMA buscará otra vez, una sola vez, su máxima propia
  tras su último registro por encima de lo que su red da a su placa, si tras él queda al menos un mes medido; lo dirá
  con esa fecha, y si no queda un mes, el alimentador sigue sin calibrar con su aviso.
- RF-117: (Chincha, 2026-12-04: al recalibrar solo PE104 y PN106, ninguno cabía y el plan cortaba con «Ningún alimentador
  se puede calibrar» sin decir cuáles no cabían, y RF-116 no se repetía) CUANDO ningún alimentador pedido se puede
  calibrar y alguno no cabe en su red, EL SISTEMA devolverá el plan sin token con los que no caben, para su
  reconstrucción (RF-96) o su máxima con la red de hoy (RF-116); si tras eso tampoco queda ninguno, parará diciendo
  cuánto mide cada uno y cuánto da su red. Vale también con un solo alimentador pedido (Chincha, 2026-12-04: TM103
  solo daba error 400 y su ventana de RF-118 no se buscaba), y la web, con un plan sin token, no lanza el ajuste y
  deja a la vista sus avisos.
- RF-118: (Chincha, 2026-12-04: TM103 tomó en septiembre parte de la carga de TM105, que su red de la fuente no tiene, y
  en octubre aún medía 509 kW de mediana con 256 kW de red a su placa; ya reconstruido con la red de TM104 seguía sin
  caber) CUANDO aplica RF-116 y tras el último registro por encima no queda un mes, EL SISTEMA buscará la máxima en la
  ventana más reciente de al menos un mes sin registros por encima, y dirá sus dos fechas y que la red debe actualizarse
  con la de hoy; RF-116 se aplicará también al que ya se reconstruyó con la red de su vecino y sigue sin caber.
- RF-119: (Pisco, 2026-12-04: AL105, AL108, PA111, PA217, PI102, PO101 y SI112 se recalibraron válidos tras la
  actualización del 03-12 y cada corrida siguiente los volvía a dar como pendientes y los recalibraba) CUANDO un
  alimentador de los que cambió la última actualización (RF-107) tenga una calibración cuadrada posterior a ella, en
  cualquier año del proyecto, EL SISTEMA dejará de devolverlo como pendiente.
- RF-120: (un sistema real, 2026-12-05: los alimentadores sin potencia propia se calibraron con la de su barra y el
  informe de la calibración no lo decía; solo el Registro del trabajo que buscó la máxima, y T33 no tenía con qué
  evidenciarse) CUANDO un alimentador se calibre con la potencia de su barra (RF-113), EL SISTEMA lo dirá en los avisos
  del informe de su calibración, con la barra, sus medidores, su medida y la parte que le toca, también si la
  calibración falla antes de correr.
- RF-121: (Pisco, 2026-12-07: el usuario, «su SET es SET Pampa de Ocas, no 35»; con el nombre corregido en el perfil la
  red, la subestación, la barra y la fuente de PO101 salían como nuevas y las viejas como quitadas, y la actualización
  habría copiado una segunda fuente) CUANDO el archivo nuevo traiga con otro nombre una subestación cuyas barras son las
  de una sola del proyecto (por nombre o por su sitio, RF-98), una fuente en la misma barra o la red de una de ellas,
  EL SISTEMA las renombrará en el proyecto, con sus barras y el cubículo de la fuente, sin copiarlas ni darlas por
  quitadas, y lo dirá; lo que ya tiene el nombre nuevo no se toca.
- RF-122: (Pisco, 2026-12-07: el usuario buscó PO101 por sus coordenadas en DIgSILENT y no lo halló: la red de su SET no
  tenía diagrama y su barra y su fuente no estaban dibujadas en ninguno) CUANDO una red del proyecto no tenga diagrama
  y el archivo nuevo traiga el suyo, EL SISTEMA lo copiará con su red y cada gráfico apuntando al objeto del proyecto
  (la barra renumerada, por su pareja), quitará y dirá el de lo que el proyecto no tiene, y no tocará la red que ya
  tiene diagrama.
- RF-123: (Pisco, 2026-12-07: con el mismo TXT y la estructura del perfil corregida, la web decía «no hay nada que
  actualizar») CUANDO la misma fuente se haya convertido otra vez en otra ejecución que la del vínculo y su DGS sea
  distinto del vinculado, EL SISTEMA actualizará el proyecto por diferencias (RF-100); con el mismo DGS, seguirá al día.
- RF-124: (Pisco, 2026-12-07: `tools/sistema_web.py`, lanzado desde un worktree, importó el paquete del árbol principal,
  anterior a la migración de los datos; dio SI112 por «nunca calibrado» y lo recalibró otra vez) CUANDO se ejecute
  `tools/sistema_web.py`, EL SISTEMA usará el paquete de su propio árbol, con o sin `PYTHONPATH`.
- RF-125: (Pisco, 2026-12-07: reconvertir la misma fuente con el perfil de antes reescribió el DGS de la ejecución del
  vínculo; la actualización comparó el archivo nuevo consigo mismo, los nombres se quedaron en DIgSILENT y el «Caso base»
  dio PROJECT_BINDING_DGS_MISMATCH) CUANDO se acepte un vínculo, EL SISTEMA guardará una copia de cada DGS con su huella
  junto a su ejecución, que no se reescribe, y la actualización por diferencias comparará con ella, también si la
  ejecución del vínculo se convirtió otra vez.
- RF-126: (Pisco, 2026-12-07: devuelta la red de PO101 a «Pisco SET 35 Pampa de Ocas», su diagrama seguía llamándose
  «Pisco SET PAMPA DE OCAS») CUANDO se renombre una red (RF-121), EL SISTEMA renombrará también el diagrama de esa red.
- RF-127: (Pisco(1), 2026-12-11) CUANDO calibra, SI la mayoría de las cargas que alimenta la cabecera de un alimentador
  llevan en `p:alimentador` la etiqueta de otro (al menos dos), ENTONCES EL SISTEMA tendrá esas etiquetas por vencidas:
  esas cargas serán del alimentador que las alimenta y no del de su etiqueta. Una transferencia del operador (spec 098)
  se lleva solo una parte de la red y su etiqueta sigue mandando. (La copia de Pisco era anterior a la puesta al día de
  RF-110: PO101 alimentaba sus 88 cargas etiquetadas AL108, y AL108 sumaba 18 092 kW con 3 536 kW en su cabecera.)
- RF-128: (Pisco, 2026-12-11) CUANDO se pida la auditoría de un proyecto de DIgSILENT frente a un DGS de su sistema,
  EL SISTEMA leerá el «Caso base» sin cambiar nada y dirá, por clase (SED, tramos, fuentes, seccionadores, barras, bancos
  y reguladores) y por alimentador, lo que falta, sobra o cambia (tipo, fases, longitud), las barras movidas más de 5 m,
  lo que no está dibujado y, de las SED de las cargas nuevas, las que no tienen barra de media o de baja, las de un tipo
  fuera del catálogo y las que no están dibujadas. (Usuario, 2026-12-11: «valida que esté correctamente dibujado, en sus
  coordenadas, con sus códigos correctos, con todos los elementos y tipos según catálogos».)
- RF-129: (Chincha, 2026-12-11) CUANDO un alimentador de la estructura de una SET venga en el archivo solo con su
  fuente, sin tramos ni cargas, EL SISTEMA no lo dibujará vacío y lo dirá aparte en el manifiesto (`solo_fuente`) con un
  aviso que nombra la causa, en vez de dejarlo mezclado en «faltan» con los de otros sistemas. (PN208 y CHN103 en el TXT
  de octubre. Usuario: «nada debe faltar o estar vacío; debe estar bien separado por su SET en su grid».)
- RF-130: (Pisco, 2026-12-11) CUANDO la red base de un proyecto tenga un transformador con otras fases que el tipo con
  que lo sobrescribe la variación `SED_NTP_` del conversor, EL SISTEMA, antes de calibrar y con «Sin proyecto» activo,
  pondrá en esa variación un tipo con las fases de la red (el de la red si tiene la misma potencia, o una copia suya con
  la ficha de la etapa y el sufijo de fases) y lo dirá en un aviso. (La actualización por diferencias pasó SE30466 y
  SE30302 a trifásicas; su `TR_50kVA_1F` de la etapa dejaba la barra de baja sin secuencia positiva, sus cargas no
  consumían y AL105 y SI112 no validaron.)
- RF-131: (Pisco, 2026-12-11) CUANDO la red base tenga un tramo con otras fases o con otro largo que la copia que guarda
  la variación `Fichas_` del conversor, EL SISTEMA, antes de calibrar y con «Sin proyecto» activo, dejará en esa variación
  la ficha del conductor con las fases de la red y el largo de la red, y lo dirá; un tramo que la red une a otras barras
  que la etapa no se tocará y se dirá. (SEC_1091_903921 pasó a trifásico y la etapa lo dejaba con
  `AA05003D_10kV_FICHA_2F`: la fase C de SE30466 caía a 0,58 p.u. y AL105 no validaba.)
- RF-132: (Pisco, 2026-12-11) CUANDO, con las etapas de un caso en su orden, un elemento tenga más cubículos que extremos o
  una etapa activa escriba un cubículo sin elemento, EL SISTEMA dejará los de la etapa más nueva y quitará los demás de la
  etapa del conversor (`SED_NTP_`, `Fichas_`) que los añadió, borrándolos con esa etapa grabando, y lo dirá; si el
  cubículo de más o sin elemento no es de una etapa del conversor, no lo tocará y lo dirá. Nunca tocará la variación de
  una carga nueva ni la del operador. (La línea de la carga nueva SU FUNDO GINI quedó con tres cubículos para dos extremos:
  uno de `SED_NTP_`, de una corrida anterior; DIgSILENT respondió «Cubicle/Feeder … point to same Element» y ni «Cargas
  nuevas» ni «Con proyecto» calculaban.)
- RF-133: (usuario, 2026-12-12: «esos nuevos parches deben ir en su nueva variación en DIgSILENT sin afectar lo que ya
  existe») CUANDO la red del proyecto se ponga al día por diferencias con lo que agrega, cambia o renombra, EL SISTEMA lo
  grabará en una variación propia, `Red_<nombre del archivo de la fuente>`, creada o reutilizada, y buscará lo que ya
  está también en ella para no duplicarlo; solo las reparaciones van sin variación. Del proyecto solo borrará la carpeta
  temporal de una importación del conversor (`TMP_ACT_<fecha>`), nunca otra.
- RF-134: (usuario, 2026-12-12: «esas variaciones deben entrar en los demás casos, sin proyecto, con cargas y con
  proyecto, como actualización») CUANDO RF-133 cree o use la variación de la red, EL SISTEMA la activará en «Sin
  proyecto», «Cargas nuevas» y «Con proyecto», y comprobará el flujo en «Sin proyecto».
- RF-135: (usuario, 2026-12-12: «se hace la recalibración en los alimentadores afectados siempre cuando se haya hecho
  parche de muchos transformadores; si no hay cambios no debería recalibrar») CUANDO la red se ponga al día en una
  recalibración, EL SISTEMA recalibrará por la red solo los alimentadores cuyos kVA de SED nuevas, quitadas o cambiadas
  de tamaño pasen el 1 % de los que tienen instalados (`PARTE_QUE_RECALIBRA`), aunque su huella (028:RF-47) diga que
  están al día; los demás cambios (tramos, maniobras, trazado o pocas SED) se verifican sin recalibrar, y sin cambios
  no se recalibra nada por la red.
- RF-136: (usuario, 2026-12-12: «esto es solo cuando se insertan nuevos TXT, MDB o VNR-GIS con fechas más actuales; si es
  de la misma fecha no se hace nada, y una conversión desde cero sigue su flujo») CUANDO un proyecto ya importado se
  recalibre o se actualice, EL SISTEMA pondrá al día su red (RF-133) solo si la fuente cargada en el espacio es más
  reciente que la del proyecto (la fecha `DATE` del TXT o, sin ella, la del archivo); con la misma fecha o una anterior
  no tocará nada y lo dirá. Amplía 015:RF-79: la recalibración sigue tocando solo demandas salvo con una fuente más
  reciente.
- RF-137: (usuario, 2026-12-13: «por qué sigue dependiendo de ti») CUANDO la orden de un zonal traiga otros sistemas
  después (`--y-despues`), EL SISTEMA los correrá en serie con las mismas opciones generales, sin heredar lo de un
  sistema (su proyecto, sus alimentadores, su SET, su registro, ni reconvertir o recalibrar salvo que ese sistema lo
  pida) ni lo que el anterior dejó apuntado. Cada sistema es un estudio independiente (usuario, 2026-12-13: «cada
  sistema es individual; solo por avance se hace en cola, nada está encadenado»): uno que no cierre (091:RF-54) o caiga
  no parará a los siguientes; solo la cancelación del operador parará la cola. Al final dirá el código de cada sistema.
- RF-138: (Chincha, 2026-12-13: tres vueltas de toda la calibración, unos 20 minutos cada una) CUANDO el plan pida
  reconstruir por medida unos alimentadores (RF-96) y otros no quepan en su red sin vecino que la lleve (RF-116), EL
  SISTEMA hará la reconstrucción con los topes de estos últimos en la misma vuelta, sin una vuelta más para ellos.
- RF-139: (Chincha, 2026-12-13: la máxima de los 28 se buscaba otra vez solo para reconvertir) CUANDO el plan pida
  reconstruir por medida sin que lo pida el operador (RF-96), EL SISTEMA reconvertirá con las medidas de la máxima ya
  buscada para ese plan, y solo buscará la máxima otra vez para calibrar la red ya reconstruida.
- RF-140: (Chincha, 2026-12-13: cinco SED en TM103 y TM105 tras la reconstrucción, y el plan paró con
  ASIGNACION_SED_AMBIGUA) EL SISTEMA no cruzará, al recorrer cada alimentador del DGS desde su cabecera (RF-104), un
  cubículo con su seccionador (StaSwitch) abierto, igual que no cruza un acoplador abierto.
- RF-141: (Chincha, 2026-12-13: el plan dijo «TM103 en TM104», la reconstrucción unió TM103 al nodo más cercano, de
  TM105, le quitó sus SED y TM105 dejó de caber en su red) CUANDO la reconstrucción por medida la pida el plan con los
  vecinos de cada alimentador (RF-96), EL SISTEMA solo lo unirá a la red de uno de esos vecinos; sin ningún nodo suyo a
  la distancia máxima, lo dirá y lo convertirá como está.
- RF-142: (Chincha, 2026-12-13: la orden siguiente pedía reconstruir TM105 y su reconversión habría devuelto TM103 y
  TM106 a la red de la fuente) EL SISTEMA anotará en la cadena del sistema cada reconstrucción hecha, con su medida y su
  vecino, y toda reconversión posterior de ese sistema las incluirá sin pedirlas otra vez; una conversión desde la
  fuente las borra.
- RF-25b: EL SISTEMA omitirá una SET, un sistema eléctrico o un zonal de la estructura que
  no tenga ningún alimentador en la entrega, y escribirá todo el que tenga alguno
  (usuario, 2026-10-17: «si no existen, los SER deben omitirse, pero si tienen sus redes no
  se deben omitir»).
- RF-25: EL SISTEMA dará en el informe de la conversión, por zonal y SET, sus alimentadores
  convertidos, los que faltan y los que quedaron «Sin SET».

## Requisitos no funcionales

- Determinismo: el DGS es idéntico byte a byte con `workers=1` y `workers>1`; el orden de
  zonales, SET y alimentadores es el de sus códigos.
- Escala: ninguna regla depende del número de alimentadores, SET ni zonales; la estructura
  se indexa una vez, no se recorre por alimentador.
- Universal (constitución 13): zonales, SET, sistemas eléctricos y normas vienen del perfil
  o de la tabla subida; el código no conoce ningún nombre de Empresa A.
- Las fuentes son independientes: TXT, MDB y VNR-GIS se convierten igual con la estructura.
- Idioma: español.

## Casos límite

- Disposición reducida y completa del TXT: el resultado es el mismo.
- Una SET con alimentadores de 10 kV y de 22,9 kV: dos barras y dos redes externas.
- Un alimentador partido en varias redes en la base (PE194 en 260924.mdb): todas sus
  partes cuelgan de la misma barra.
- Una SET, un sistema eléctrico (SER Chincha, SER Nasca) o un zonal sin alimentadores en
  la entrega: no se escribe (RF-25b).
- Una entrega de un solo zonal: un solo `ElmNet`.
- Enlaces entre alimentadores (`ElmCoup` abiertos) entre SET o zonales distintos: siguen
  abiertos y se dibujan.
- Un alimentador que aparece con dos SET en la tabla: error de RF-5.
- Dos alimentadores de SET distintas unidos por un tramo cerrado en el GIS: el camino se
  abre en su punto de enlace (RF-30) y el flujo corre con cada SET por su lado.
- Un punto de enlace entre tensiones distintas (10 y 22,9 kV): abierto, como en 016.
- La central térmica de un alimentador (spec 021): sigue en su variación de «Sin proyecto».

## Fuera de alcance

- El transformador de potencia AT/MT de cada SET y la red de transmisión: la SET entra con
  barras de media y red externa (el usuario, 2026-10-17).
- Los clientes por alimentador de la tabla (columnas por fecha): no se usan en la red.
- Migrar los proyectos ya importados en DIgSILENT: hay que importar el DGS nuevo.
- Las transferencias entre SET o zonales distintos.
- Asignar cada alimentador al transformador T1 o T2 de su SET: la barra de cada tensión
  suma los medidores de sus transformadores (RF-39).
- Un DGS por zonal además del unido.
- Marcar un zonal como dividido por SET desde la tabla de Excel subida en la web: la marca
  va en la estructura del perfil.
- Dividir por SET el proyecto ya importado: hay que importar el DGS nuevo.
- Guardar en el perfil las SET deducidas (RF-73): se deducen de nuevo con cada entrega; la
  que se confirme se escribe a mano en la estructura, como Chincha Nueva (RF-79).
- Deducir el nombre o el sistema eléctrico de una SET deducida.

## Criterios de finalización

- Cada RF citado por al menos una prueba (`grep -rnoE "022:RF-[0-9]+" tests`).
- Suite en verde con los TXT, la MDB y VNR-GIS reales, y DGS idéntico con `workers=1` y
  `workers>1`.
- Probado en DIgSILENT: la entrega de Empresa A importada como un proyecto, con los
  cuatro zonales, sus SET y un flujo que converge; NA293 + NA295 calibrados juntos en SET
  51 Nasca.

## Dudas abiertas

Ninguna. Resueltas el 2026-10-17: los alimentadores «fuera de servicio» de la tabla se integran
(RF-13); los anillos se abren (RF-30); las cabeceras en sus coordenadas UTM y las barras de
SET en ellas (RF-17, RF-18); lo que no tiene redes se omite (RF-25b); siglas sin SET, barra suelta propia (RF-45); SI
es SEIN (RF-46).






































- RF-143: (Chincha, 2026-12-13: TM103 y TM106 tienen su red en TM104 y se unen a la misma rama de su final; el primero
  se la llevaba y el segundo quedaba sin ningún nodo de TM104 a menos de 100 m; repartida después por kVA, TM106 quedó
  con 93 kW para sus 4 665) CUANDO dos o más alimentadores de una misma orden se reconstruyan con el mismo vecino, EL
  SISTEMA reconstruirá primero el que más mide, que separará del vecino la parte de todos ellos; cada siguiente podrá
  unirse a esa parte ya pasada y la repartirá con su nuevo dueño; nunca abrirá el tramo nuevo de otro reconstruido ni
  se unirá a una cabecera de antes de la orden; y SI ningún corte deja a los dos dar su medida y no cortar deja menos
  demanda sin cubrir, ENTONCES dejará abierto su tramo nuevo, y ese alimentador se calibrará con la máxima de la ventana
  en que le basta su red (RF-118).
- RF-144: (Chincha, 2026-12-16: las SET 22, 23 y CHN se abrían en blanco en DIgSILENT con sus 1 074, 2 202 y 473
  símbolos completos; DIgSILENT había cortado a 40 caracteres el nombre de la hoja que crea a la medida, y el diagrama
  no la encontraba) CUANDO se importe un proyecto, o se pida la corrección de uno existente, EL SISTEMA dará a cada
  diagrama cuya hoja no exista o deje fuera sus gráficos la hoja hecha para él, con un nombre de hasta 40 caracteres
  que conserve su tamaño y en la orientación en que quepan; no cambiará símbolos, escala, red, cargas ni obras; no
  escribirá con una etapa de expansión grabando; y SI el proyecto no tiene esa hoja, ENTONCES lo dirá sin inventarla.
- RF-145: (Pisco, 2026-12-16: las hojas de los dos diagramas de Pampa de Ocas no estaban en el proyecto) SI la hoja
  que un diagrama nombra no existe y no hay otra hecha para él, ENTONCES EL SISTEMA la creará con el tamaño que dice
  ese nombre cuando en él quepan sus gráficos; si no caben o el nombre no dice tamaño, lo dirá sin crear ninguna.
- RF-146: (Chincha, 2026-12-16: cuatro SED nuevas con su nodo y su línea a la vista y sin su símbolo; usuario: «todo
  tiene que tener su símbolo, deben ser visibles en los grid, como los bancos») CUANDO complete el dibujo de la red
  (016:RF-89), EL SISTEMA dibujará también cada SED con transformador y carga y cada banco de condensadores que no
  tenga símbolo: la SED en su nodo y el banco junto a su barra.
- RF-147: (Chincha, 2026-12-16: la carga nueva de PE104, a 7,4 km, caía fuera de la hoja de su SET) SI un diagrama tiene
  su hoja y algún gráfico queda fuera, ENTONCES EL SISTEMA agrandará la hoja hasta contenerlo y, si queda en
  coordenadas negativas, correrá todo el dibujo lo mismo, sin cambiar su escala; si un símbolo no se deja mover,
  devolverá los demás a su sitio.
- RF-148: (Pisco, 2026-12-16: dos bancos de la calibración en la barra de media de un cliente, donde acaba la troncal;
  usuario: «los bancos deben ir en la red troncal, no en la barra del cliente») CUANDO ponga un banco de condensadores,
  de la calibración o de una obra, EL SISTEMA elegirá una barra de la troncal que no esté dentro de una SED.
- Aclaración de RF-144 (2026-12-16): los símbolos no cambian salvo el corrimiento conjunto de RF-147.
- Aclaración de RF-93 (2026-12-16): la herramienta solo lee salvo que se pida la corrección de RF-144, y el tamaño
  sale de la hoja que existe, no del «(ancho×alto)» del nombre, que daba «todo dentro» a una hoja que no estaba.










