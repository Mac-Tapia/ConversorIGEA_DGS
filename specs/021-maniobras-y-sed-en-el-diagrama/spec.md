# Spec 021 — Maniobras en el extremo de la línea, SED unidas a su barra, curvas de todos los alimentadores y central térmica en la calibración

Estado: implementada (2026-12-22: RF-96 y RF-97, la fuente con la tensión de su barra de media y solo los medidores que llevan carga, T38; falta T38b en DIgSILENT) · antes cumplida (2026-12-12: RF-91 a RF-94 con su código y sus pruebas, T32 y T34; falta T33 y T35 en DIgSILENT) · antes cumplida (2026-11-19: T25 comprobada en DIgSILENT por la web con un proyecto de prueba, 1,0278 pu en los cuatro casos) · implementada (RF-71 a RF-85, 2026-11-12) · cumplida (revisión 033 del 2026-10-29) · aprobada (2026-10-17; RF-50 a RF-53 añadidos el mismo día) · Fecha: 2026-10-17

## Contexto y objetivo

En el diagrama de `20261016-160231_CSG_NA293_NA295` (vía Access, 260924.mdb) aparecen
grupos de tres y cuatro puntos negros en menos de 1 m donde en campo hay una derivación
con fusibles. La causa no es un hueco del archivo: CYMDIST cuelga cada seccionador o
fusible de un tramo puente `DEFAULT` de unos 2 m, y el conversor funde el tramo pero deja
el equipo como `ElmCoup` entre dos barras (`puentes.py`). En EQ_1080_320414/15/16 eso da
línea → barra 432 → EQ_320415 → barra 431 → EQ_320416 → barra 433 → línea, y de la 431
sale EQ_320414 hacia la barra 1004 del trafomix M50226, que se excluye y deja la barra
sin nada. En el DGS de NA293 + NA295 hay 550 `ElmCoup` así: 464 extremos caen en una
barra que solo tiene una línea más, 88 en una barra sin nada y 119 barras están hechas
solo de acopladores. PowerFactory modela un seccionador en el extremo de una línea como
`StaSwitch` en su cubículo, sin barra propia: el cable queda corrido y la maniobra sigue
ahí.

En la misma red, la SED SE50195 se dibuja como triángulo (`SecSubProd`) sobre su barra
exterior NODE_2010_330217_SE50195, pero sin ninguna conexión dibujada entre los dos: al
mover la SED a mano en DIgSILENT, la barra y el fusible EQ_1080_875778 se quedan donde
estaban y el cable queda suelto. Pasa en toda SED, porque `dgs.py` escribe el triángulo
sin `IntGrfcon`.

Por último, en la web, el ajuste a la máxima con dos o más alimentadores dibuja la curva
del medidor de cabecera de uno solo y obliga a cambiarla en un desplegable: no se ve si
las máximas coinciden en el tiempo.

NA295 tiene una central térmica en serie en su troncal (en DIgSILENT, «NA293 NA295v1»:
GENERADOR NASCA, 9,9 MVA, en una barra de 22,9 kV con «Llegada de C. G.» desde la SET y
«Salida de C. G.» hacia la carga). El libro de medidores la trae como tres «alimentadores»
que no son de la red: CTBarra (CT_BH4 NA, la generación), CTLADOSET (CTNA_BH2, la
llegada) y CTLADOCARGA (CTNA_BH1, la salida). En sus registros de 2026 se cumple
BH4 = BH1 + BH2 (mediana −5 kW), y cabecera NA295 + BH2 da la demanda entre la SET y la
central (mediana 849 kW). Hoy el ajuste toma la máxima de cabecera de NA295 (2026-08-21
00:15, 10 585 kW) con la central parada (BH4 = −111 kW); la máxima demanda real es la del
2026-08-20 16:45, 10 753 kW, con la central dando 9 605 kW y solo 1 123 kW por la
cabecera. Los archivos de la distribuidora no traen la central: los proyectos que crea el conversor
no la tienen.

El objetivo es un diagrama sin barras de relleno, con las SED unidas a su barra, una
curva por alimentador en la misma gráfica y una calibración que tenga en cuenta la
central de un alimentador, con sus curvas a la vista.

## Usuarios / actores

Ingeniero de planificación que importa el DGS en DIgSILENT PowerFactory 2024 y trabaja
sobre su diagrama; el mismo ingeniero en la web, en el ajuste a la máxima (spec 006, 015).

## Historias de usuario

- H1: Como ingeniero quiero que un fusible o seccionador en el extremo de una línea no
  añada barras, para que el diagrama muestre el cable corrido como en campo.
- H2: Como ingeniero quiero que la SED quede unida a su barra en el diagrama, para poder
  moverla sin que el cable quede suelto.
- H3: Como ingeniero quiero ver juntas las curvas de cabecera de todos los alimentadores
  que calibro, para saber si sus máximas coinciden.
- H4: Como ingeniero quiero declarar la central térmica de un alimentador con sus tres
  medidores, para que la calibración use la demanda real y no solo lo que pasa por la
  cabecera.
- H5: Como ingeniero quiero ver las curvas de la central junto a la de cabecera, para
  saber cuándo genera y qué instante se calibra.

## Requisitos funcionales (EARS)

Maniobras de los tramos puente

- RF-1: CUANDO funde un tramo puente con un equipo de maniobra y uno de sus extremos es
  una barra a la que solo llega otra línea, EL SISTEMA escribirá el equipo como
  `StaSwitch` en el cubículo de esa línea del lado de la barra, en vez de como `ElmCoup`.
- RF-2: CUANDO aplica RF-1, EL SISTEMA fundirá en una sola las dos barras del tramo puente.
- RF-3: EL SISTEMA conservará en el `StaSwitch` el nombre, el estado normal (abierto o
  cerrado) y el uso (interruptor, seccionador, fusible) que tenía el equipo en la base.
- RF-4: SI el cubículo de la línea ya lleva un equipo de maniobra, ENTONCES EL SISTEMA
  dejará el equipo del puente como `ElmCoup`, como hasta ahora.
- RF-5: SI los dos extremos del puente cumplen RF-1, ENTONCES EL SISTEMA pondrá el equipo
  en la línea del lado de aguas arriba (el `FromNode` del puente).
- RF-6: MIENTRAS una barra está hecha solo de acopladores y cada uno de ellos cumple RF-1
  por su otro extremo, EL SISTEMA dejará un solo punto donde antes había varias barras
  (el caso EQ_1080_320415/16).
- RF-7: CUANDO la exclusión del trafomix deja una barra a la que solo llega un
  `ElmCoup`, EL SISTEMA no escribirá ni esa barra ni ese `ElmCoup`.
- RF-8: CUANDO aplica RF-7, EL SISTEMA contará cada equipo quitado en el informe de la
  exclusión del trafomix, con su nombre.
- RF-9: EL SISTEMA mantendrá el control de completitud: las maniobras de entrada son la
  suma de `StaSwitch`, `ElmCoup` de red y equipos quitados por RF-7.
- RF-10: EL SISTEMA aplicará RF-1 a RF-9 desde las reglas del proyecto, en toda
  conversión (TXT, MDB, VNR-GIS; un alimentador o la red unida).
- RF-11: DONDE las reglas son `SIN_REGLAS`, EL SISTEMA escribirá los puentes como hasta
  ahora.

SED unidas a su barra

- RF-12: EL SISTEMA dibujará cada SED unida en el diagrama a la barra de la que cuelga,
  de modo que al moverla en DIgSILENT la conexión la siga.
- RF-13: EL SISTEMA no cambiará con RF-12 la red eléctrica de la SED: el mismo
  transformador, las mismas barras de MT y BT y la misma carga.
- RF-14: CUANDO una SED cuelga de un fusible de derivación que cumple RF-1, EL SISTEMA
  dejará línea, fusible y SED como un solo trazo continuo hasta el triángulo (el caso
  SE50195 con EQ_1080_875778).

Estudios que leen las maniobras

- RF-15: EL SISTEMA seguirá reconociendo como punto de maniobra en la transferencia de
  carga (011:RF-112 a RF-118) a un seccionador escrito como `StaSwitch` por RF-1.
- RF-16: EL SISTEMA seguirá contando un seccionador escrito por RF-1 en el trecho del
  conductor del informe de estudio (017) y en el oráculo del «Caso base» (015).

Curvas de cabecera de varios alimentadores

- RF-17: MIENTRAS el ajuste a la máxima tiene dos o más alimentadores con máxima, EL
  SISTEMA dibujará en una sola gráfica la curva del medidor de cabecera de cada uno, con
  el mismo eje de tiempo.
- RF-18: EL SISTEMA dará a cada alimentador un color distinto y una leyenda con su nombre
  y su medidor.
- RF-19: EL SISTEMA marcará la máxima de cada alimentador con un punto de su color.
- RF-20: CUANDO el operador arrastra sobre la gráfica, EL SISTEMA ampliará ese tramo en
  todas las curvas a la vez.
- RF-21: CUANDO el operador pulsa un alimentador en la leyenda, EL SISTEMA ocultará o
  mostrará su curva, sin pedirla de nuevo al servidor.
- RF-22: MIENTRAS un alimentador tiene varios medidores, EL SISTEMA dibujará el que el
  operador eligió como cabecera, o el primero mientras no elija.
- RF-23: SI la curva de un alimentador no se puede leer, ENTONCES EL SISTEMA dibujará las
  demás y dirá en la leyenda cuál falta y por qué.
- RF-24: MIENTRAS hay un solo alimentador, EL SISTEMA mostrará la gráfica como hasta ahora
  (006:RF-32 a RF-38).

Central térmica en un tramo: declaración y medidas

- RF-25: DONDE el operador declara una central en un alimentador, EL SISTEMA le pedirá tres
  medidores (generación, llegada desde la SET y salida hacia la carga) y el nodo del
  troncal donde está la barra de la central.
  Cambiado el 2026-10-28 por 028:RF-19: sin barra ni generador ya no se pide; se calibra sin la
  central y se avisa.
- RF-26: EL SISTEMA ofrecerá como medidores de la central los del libro de medidores cuyo
  alimentador no es ninguno de la red, sin suponer nada por su nombre.
- RF-27: DONDE el perfil de empresa guarda la central de un alimentador, EL SISTEMA la
  propondrá ya rellena, y el operador podrá cambiarla.
- RF-28: EL SISTEMA comprobará en cada registro el balance de la barra de la central:
  generación = salida + llegada.
- RF-29: EL SISTEMA deducirá el signo de la llegada y de la salida como la combinación que
  deja la menor mediana de desbalance de RF-28.
- RF-30: SI la mediana del desbalance de RF-29 supera el 5 % de la generación máxima,
  ENTONCES EL SISTEMA avisará con esa mediana y no calibrará con la central.
- RF-31: EL SISTEMA calculará en cada registro la demanda de la zona aguas arriba como
  cabecera + llegada, y la de aguas abajo como la salida, con los signos de RF-29.
- RF-32: SI la zona aguas arriba de un registro queda a más de 3 rangos intercuartílicos de
  su mediana, ENTONCES EL SISTEMA no usará ese registro para la máxima y contará cuántos
  descartó (en NA295, 532 de 23 751: maniobras o transferencias).
- RF-33: no se usa (retirado el 2026-12-10 por orden del usuario; lo sustituye RF-90, el registro de la máxima de la
  cabecera con la central como medía entonces). Decía: con central, el objetivo es el registro de mayor demanda (aguas
  arriba + aguas abajo), no el de mayor kW de cabecera.
- RF-34: EL SISTEMA mostrará en la máxima de un alimentador con central: fecha, demanda,
  cada zona, generación, cabecera y la máxima de cabecera que se usaba antes.

Central térmica en la calibración

- RF-35: CUANDO calibra un alimentador con central, EL SISTEMA creará en «Sin proyecto» un
  generador estático en el nodo declarado, con la P y Q de la generación del registro
  objetivo.
- RF-36: SI en ese nodo ya está el generador que creó el sistema, ENTONCES EL SISTEMA solo
  le escribirá la P y Q, sin crear otro.
- RF-37: EL SISTEMA no tocará el «Caso base»: la central pasa a «Con proyecto» como parte de
  su copia (014).
- RF-38: SI el nodo declarado no está en el alimentador en DIgSILENT, ENTONCES EL SISTEMA
  rechazará el plan nombrando el nodo y el alimentador; SI está pero fuera del camino más
  largo (la troncal), ENTONCES lo dirá y calibrará por zonas con lo de aguas abajo de su
  barra. (Cambiado el 2026-10-18: en el NA295 del TXT la central 1720 queda en serie en otra
  rama que la del camino más largo.)
- RF-39: EL SISTEMA separará las cargas del alimentador en las de aguas arriba y las de
  aguas abajo del nodo de la central.
- RF-40: EL SISTEMA ajustará las cargas escaladas de aguas abajo con un factor de escala
  propio hasta que el flujo en la salida dé la medida de la salida.
- RF-41: EL SISTEMA ajustará las cargas escaladas de aguas arriba con otro factor de escala
  hasta que el flujo de cabecera + llegada dé la medida de la zona aguas arriba.
- RF-42: EL SISTEMA mantendrá las cargas fijas (clientes importantes) con su P y Q en la
  zona en la que estén (015).
- RF-43: EL SISTEMA dará la calibración por cuadrada solo si las dos zonas quedan dentro de
  la tolerancia.
- RF-44: EL SISTEMA dirá en el informe de la calibración: P y Q escritas en la central, lo
  que da en el flujo, el factor de cada zona y la cabecera calculada frente a la medida.
- RF-45: SI una zona no tiene cargas escaladas, ENTONCES EL SISTEMA dejará sus fijas como
  están y avisará de que esa zona no se puede ajustar.
- RF-46: MIENTRAS un alimentador no tiene central declarada, EL SISTEMA calibrará como hasta
  ahora (006, 015).

Curvas de la central en la web

- RF-47: DONDE un alimentador tiene central, EL SISTEMA dibujará en la gráfica de RF-17,
  además de la cabecera, la generación, la llegada, la salida y la demanda calculada.
- RF-48: EL SISTEMA marcará en la gráfica la máxima de demanda (el objetivo) y la máxima de
  cabecera, con su fecha.
- RF-49: EL SISTEMA aplicará a las curvas de la central el mismo tramo ampliado (RF-20) y la
  misma leyenda para ocultar o mostrar (RF-21).

Instante coincidente (añadido el 2026-10-17 a petición del usuario)

- RF-50: CUANDO el operador elige un instante coincidente, EL SISTEMA tomará como objetivo de
  cada alimentador marcado su registro en esa fecha y hora, no su máxima.
- RF-51: MIENTRAS haya instante coincidente, EL SISTEMA tomará las zonas y la generación de
  la central de ese mismo registro, y avisará si ese registro tiene la zona aguas arriba
  fuera de lo normal.
- RF-52: EL SISTEMA ofrecerá como instante coincidente la fecha y hora de la máxima de cada
  alimentador marcado.
- RF-53: SI un medidor no tiene registro en ese instante, ENTONCES EL SISTEMA lo dirá y ese
  alimentador no tendrá objetivo.

Calibración por proyecto (añadido el 2026-10-17; usuario, al ir a aplicar NA293 y luego
NA295: «la calibración se debe hacer por proyecto en DIgSILENT; si es un alimentador se
hace de ese y dos o más se hacen de todas según el proyecto, no de forma independiente»)

- RF-54: CUANDO el operador aplica el ajuste de dos o más alimentadores de un mismo
  proyecto, EL SISTEMA los calibrará en una sola ejecución de DIgSILENT, todos en los
  mismos flujos de carga de «Sin proyecto» (cambia 008:RF-12).
- RF-55: EL SISTEMA moverá en cada flujo el factor de escala de cada alimentador, o de cada
  zona si tiene central (RF-40), con lo medido en su cabecera o en su zona, y dará la
  calibración por cuadrada solo cuando todos cumplan la tolerancia en el mismo flujo.
- RF-56: SI el flujo no converge, ENTONCES EL SISTEMA aplicará los remedios de 006:RF-16 una
  vez para todo el proyecto y, si no cuadra, dejará todos los alimentadores con el último
  reparto común que convergió.
- RF-57: SI un alimentador no se puede preparar (sin cabecera, sin demanda que escalar),
  ENTONCES EL SISTEMA lo dirá en su informe y calibrará juntos los demás (cambia 008:RF-14).
- RF-58: SI el operador cancela, ENTONCES EL SISTEMA terminará el flujo en curso y dejará
  todos los alimentadores con el último reparto común que convergió (cambia 008:RF-15).
- RF-59: EL SISTEMA dará un informe por alimentador con lo medido en el flujo final común y
  dirá con qué alimentadores se calibró.
- RF-60: MIENTRAS el ajuste sea de un solo alimentador, EL SISTEMA lo calibrará como hasta
  ahora.

Tensión en la fuente (usuario, 2026-10-17, NA293 y NA295: «ambos alimentadores son de 22,9
kV, puede enviar desde la fuente con 1,05 pu»)

- RF-61: DONDE el operador indica una tensión en la fuente, en pu, EL SISTEMA la escribirá
  como consigna de cada red externa del proyecto en los escenarios de «Sin proyecto» y
  «Con proyecto», antes de calibrar.
- RF-62: EL SISTEMA reportará cada consigna cambiada en la tabla de cambios en la red, con
  la original y la nueva (020:RF-60).
- RF-63: SI el operador no indica tensión, ENTONCES EL SISTEMA dejará la fuente como está.

Bancos que faltan (usuario, 2026-10-17, NA293 y NA295: «coloca los bancos necesarios en
cada alimentador»; NA293 no tenía ninguno y la red daba 2 645 kVAR frente a 1 560 medidos)

- RF-64: DONDE el operador marca «Poner los bancos que falten», EL SISTEMA calculará, tras
  un cuadre del proyecto, el déficit reactivo de cada alimentador: el kVAR de la red en su
  cabecera (o en sus dos zonas, con central) menos el medido en el registro objetivo.
- RF-65: EL SISTEMA pondrá en cada alimentador tantos bancos como el déficit entre el
  tamaño de banco de su tensión en el perfil de empresa (`calibracion.bancos_kvar_por_tension`),
  redondeado; SI el perfil no trae tamaño para esa tensión, ENTONCES no pondrá ninguno y lo
  dirá.
- RF-66: EL SISTEMA colocará los n bancos de un alimentador en las barras de su troncal más
  cercanas a 2k/(2n+1) de su largo, k = 1…n.
- RF-67: EL SISTEMA creará cada banco en la red, en servicio en los escenarios de «Sin
  proyecto» y «Con proyecto» y fuera de servicio en el del «Caso base».
- RF-68: Después de poner los bancos, EL SISTEMA recalibrará el proyecto en la misma
  ejecución, con los ajustes del flujo restituidos.
- RF-69: EL SISTEMA reportará cada banco nuevo en la tabla de cambios en la red: original
  «no existe», 0 kvar; nuevo, el banco con sus kvar (020:RF-60).
- RF-70: SI la primera pasada de la calibración necesitó remedios del flujo, ENTONCES EL
  SISTEMA no usará el kVAR de la red, que no es el de las cargas escritas (Chincha,
  2026-10-18: 36 bancos con una calibración que no convergía), y calculará los bancos que
  faltan con la Q escrita de las cargas frente a la medida, que no depende del flujo
  (CA191: 5 316 kW con 13 kVAR medidos y ningún banco en la base: sin ellos no converge).

Tensión medida en la fuente (usuario, 2026-11-12, con la tabla «2.2 · Máxima de cabecera» de PA297:
«quiero que en esta tabla se extraiga la tensión del mismo instante de la columna VLL avg mean y esa
tensión se suba a la fuente en pu en DIgSILENT»)

- RF-71: EL SISTEMA leerá la tensión de línea del mismo registro que el kW máximo (o que el instante
  de la calibración): la de la columna de tensión media de línea y, si la hoja no la trae, el promedio
  de las tensiones de línea de ese registro.
- RF-72: EL SISTEMA reconocerá las columnas de tensión por los alias genéricos del lector de cabecera
  («Vll avg mean», «Vll avg», «Vll ab», «Vll bc», «Vll ca», con «mean» o sin él) y por los que dé la
  empresa en su JSON de alias, sin suponer el libro de ninguna empresa (P13).
- RF-73: SI la hoja no trae ninguna columna de tensión o el registro la tiene vacía, ENTONCES EL
  SISTEMA dejará ese medidor sin tensión y dirá por qué.
- RF-74: EL SISTEMA dará la tensión en kV según la nominal del alimentador: un valor de 500 a 1 500
  veces la nominal en kV está en V y uno de 0,5 a 1,5 veces, en kV; SI no casa con ninguno (el
  secundario del transformador de tensión, 380 en B-PA2T2), ENTONCES no la tomará y lo dirá; sin
  nominal, un valor de 1 000 o más está en V.
- RF-75: EL SISTEMA tomará como tensión nominal del pu la de la barra de la fuente del alimentador: la
  de la conversión en la web y la de la barra de su red externa en DIgSILENT.
- RF-76: SI no se conoce la tensión nominal del alimentador, ENTONCES EL SISTEMA dará la tensión en kV
  sin pu y lo dirá.
- RF-77: EL SISTEMA mostrará la tensión del mismo instante en kV y en pu como columnas «V (kV)» y
  «V (pu)» de la tabla «2.2 · Máxima de cabecera», del Excel «Descargar máxima y clientes» y del
  resultado de la API de la máxima.
- RF-78: EN el análisis por SET y por sistema, EL SISTEMA dará la tensión de cada barra con medidor en
  la fecha y hora de su máxima coincidente, como la media de los medidores de esa barra que la miden.
- Aclaración de RF-78 (26-11): también en el ámbito de alimentadores, la máxima cuya hoja no trae tensión toma la de
  los medidores de la barra de su SET y su nivel (10 o 22,9 kV) en el mismo registro, y lo dice; la que trae la suya no
  cambia. (LL202 y LL203: V (kV) y V (pu) en «—»; con la barra de 22,9 kV de la SET 52, 23,673 y 23,773 kV.)
- RF-79: CUANDO el operador prepara el ajuste en 2.4 o recalibra «Sin proyecto», EL SISTEMA tomará
  por defecto como consigna de la fuente de cada alimentador su tensión medida en pu, y el campo
  «Tensión en la fuente» la mostrará con «medida a las <fecha y hora> en <medidor>».
- RF-80: SI el operador escribe otra tensión en ese campo o lo deja vacío, ENTONCES EL SISTEMA usará
  la suya o dejará la fuente como está.
- RF-81: MIENTRAS el análisis junte alimentadores con fuentes distintas, EL SISTEMA escribirá en cada
  red externa la consigna de los alimentadores que salen de su barra; SI una fuente es de varios con
  medidas distintas, ENTONCES pondrá su promedio y lo dirá. Una medida es de la barra de su SET: la
  fuente que no es de ningún alimentador calibrado queda como está y se dice, aunque se recalibre uno
  solo (Pisco, 2026-12-07: la de PA111 en la SET 32 fue a la fuente de la SET 35 de PO101).
- RF-82: SI la tensión medida da menos de 0,90 o más de 1,10 pu, ENTONCES EL SISTEMA no la aplicará
  sola: lo avisará y el operador la escribe en el campo si la confirma.
- RF-83: EL SISTEMA dirá en el informe de la calibración y en la tabla de cambios en la red qué
  tensión puso en cada fuente y de dónde salió: la medida, con su fecha, medidor y columna, o la del
  operador.
- RF-84: SI no hay tensión medida, ENTONCES EL SISTEMA hará lo de RF-61 a RF-63.
- RF-85: EN el análisis por SET y por sistema, EL SISTEMA tomará para la fuente de un alimentador la
  tensión de la barra de media de su SET, donde está su red externa, si la mide; si no, la de su
  cabecera.
- RF-86: SI una SED de medición (trafomix, RF-1) trae carga Y tiene alguna SED aguas abajo desde la fuente, ENTONCES
  EL SISTEMA quitará su carga y la nombrará en el informe de la conversión (`trafomix.medidas_aguas_abajo`), porque lo
  que mide es la demanda de esas SED; sin SED aguas abajo, la conservará como carga de MT, como hasta ahora. Se decide
  por la red, no por el nombre (P13). (26-11, VNR-GIS: 1 304 de las 1 306 «M…» traían 10 kW de relleno de
  `MaxDemTotal`, 15 en SM115 y unos 13 MW en el paquete, que no existen.)
- RF-87: SI la barra de la central es de otra tensión que su alimentador y la une a él su transformador, ENTONCES EL
  SISTEMA contará sus zonas desde la barra de media de ese transformador. NA205 (Nasca, 2026-12-02): el usuario puso el
  generador en CT_B10KV con un transformador de 12,5 MVA 10/22,9 kV y la calibración decía «el nodo CT_B10KV no está en
  el alimentador o no tiene camino cerrado desde su cabecera».
- RF-88: CUANDO la central es un generador que puso el operador, EL SISTEMA le escribirá la P y la Q medidas con la Q
  fija (``constq``) y dirá su control anterior. El de NA205 controlaba la tensión, ignoraba la Q escrita (−0,6 Mvar
  medidos) y pedía 7,4 Mvar: el flujo de todo el sistema Nasca no convergía y la calibración acababa en la adaptación
  automática del modelo, que la validación rechaza.
- RF-89: CUANDO la barra de la central no tenga la línea de su entrada y solo la una a la red un transformador (la
  central tras el suyo), EL SISTEMA medirá las zonas en la barra del otro lado de ese transformador, sin contar la
  inyección de la central como salida. NA205 (Nasca, 2026-12-03): con la central en CT_B10KV y su transformador de
  12,5 MVA a 22,9 kV, «aguas abajo» medía siempre lo que genera la central (9 655 kW frente a 9 114 medidos), sus 61
  escaladas quedaban en cero y no se calibraba ningún alimentador del sistema.
- RF-90: (usuario, 2026-12-10: «se debe cambiar con la máxima de cabecera del alimentador NA205 y la barra de la
  central en el instante del máximo de NA205 … la central tiene 9,9 MW, de dónde va a sacar más») CUANDO un alimentador
  con central se calibre con su máxima propia, EL SISTEMA tomará como objetivo el registro del instante de la máxima de
  su cabecera (la que dio su búsqueda o, sin ella, su mayor registro en el periodo), con la generación, la llegada y la
  salida de la central medidas en ese mismo registro; SI ese registro está fuera de lo normal aguas arriba (RF-32), se
  usará igual y se dirá. Con un instante pedido (coincidente o por barra, RF-50, 022:RF-40) manda ese instante. NA205 (Nasca, 2026): se calibraba el 23-10 a
  las 09:00 con la central generando 9 627 kW; su máxima de cabecera es el 14-10 a las 05:00, 10 782 kW, con la central
  parada.
- RF-91: (Nasca, 2026-12-12; usuario: «en el alimentador NA205, que tiene su central térmica, se recalibró bien»)
  CUANDO un alimentador con central se calibre con una tasa de crecimiento (004:RF-127), EL SISTEMA hará crecer con la
  tasa el objetivo de cada zona (aguas arriba y aguas abajo, P y Q), igual que el de un alimentador sin central; la
  central queda con lo que medía. NA205 se calibraba por zonas con 1 097,5 + 9 679,3 = 10 776,8 kW, la máxima sin el
  5 % (11 315,7 kW con él), y el cierre lo daba por cuadrado.
- Aclaración de RF-86 (26-11): la auditoría de completitud (RF-9) descuenta esas cargas en número, kW y kvar y lo dice
  («+ trafomix con su SED debajo N»); sin ello la aceptación de SM115 desde VNR-GIS paraba en «cargas: entrada 89 ≠ ElmLod
  74» y «kW: 3 665 ≠ 3 515».

## Requisitos no funcionales

- Determinismo: el DGS sigue idéntico byte a byte con `workers=1` y `workers>1`.
- Escala: ninguna regla depende del número de alimentadores; las curvas se piden una vez
  por alimentador, no una vez por punto.
- Universal (constitución 13): nada depende del patrón de nombres de Empresa A; el
  trafomix de RF-7 es el que define el perfil.
- Idioma: español.

## Casos límite

- Puente con equipo cuyos dos extremos tienen dos o más líneas: queda `ElmCoup` (no hay
  un cubículo único donde ponerlo).
- Puente con equipo entre la fuente y la primera línea: la barra de la fuente nunca se
  funde.
- Dos puentes con equipo que acaban en la misma línea por el mismo lado: el primero por
  orden de tramo va al cubículo y el segundo queda `ElmCoup` (RF-4).
- Disposición reducida y completa del TXT: el resultado es el mismo.
- Red unida: los enlaces entre alimentadores siguen siendo `ElmCoup` abiertos.
- Un alimentador sin máxima en el ajuste no aparece en la gráfica.
- Central parada en el registro objetivo (generación ≤ 0): se escribe lo medido (sus
  servicios auxiliares) y la calibración sigue con las dos zonas.
- Un medidor de la central sin hoja en los libros de cabecera: se avisa y se calibra sin la
  central (RF-46).
- Registros de los medidores de la central con fechas que no casan con los de la cabecera:
  solo se usan los registros comunes a los cuatro.
- Una central declarada en un alimentador que no está entre los marcados: no se usa.
- Hoja de barra con solo «Vll ab», «Vll bc» y «Vll ca» (B-PA2T2): el promedio de las tres (RF-71).
- Tensión del secundario (380 con 22,9 kV nominales): no se toma (RF-74).
- Una fuente compartida por dos alimentadores de la misma barra de SET: el promedio (RF-81).
- Libro ancho de cabecera (spec 051), con una columna de kW por alimentador: no trae tensión.

## Fuera de alcance

- Los proyectos ya importados en DIgSILENT no se modifican: hay que reimportar el DGS.
- Los acopladores internos de cada SED (`SW_SE…`) no cambian.
- Las curvas de otros pasos de la web (estudios, informes).
- Mover o redibujar las SED que el operador ya movió a mano.
- Más de una central por alimentador, y una central entre dos alimentadores.
- El modelo dinámico de la central (máquina síncrona, regulación de tensión, despacho):
  entra como generador estático con P y Q fijas.
- Leer la central de los archivos de la distribuidora: no la traen.
- La tensión de un medidor partido en hojas cuya tensión va en una hoja aparte, sin kW (RF-71).
- Ajustar la toma de los transformadores de la SET con la tensión medida: solo la consigna de la
  red externa.

## Criterios de finalización

Cada RF citado por al menos una prueba (`grep -rnoE "021:RF-[0-9]+" tests`), suite en verde
con los datos reales (TXT y MDB), DGS idéntico con `workers=1` y `workers>1`, y NA293 +
NA295 reimportado en DIgSILENT: sin grupos de puntos en las derivaciones, SE50195 movida a
mano con el cable unido, flujo de «Caso base» igual que antes y transferencia con los
mismos seccionadores. NA295 calibrado con su central en DIgSILENT en el registro del
2026-08-20 16:45, con las dos zonas dentro de la tolerancia.

## Dudas abiertas

- Resuelta el 2026-10-17 (T6): en el NA295 que exporta PowerFactory el `SecSubProd` no
  tiene conectores propios y la línea entra en la barra de MT de dentro de la SED (131
  SED). RF-12 se cumple así: la barra de la que cuelga una SED sola pasa a ser su barra
  de MT, dentro del `ElmSubstat`, con su nombre y sin el acoplador `SW_SE…`. Probado en
  DIgSILENT con NA293 + NA295: al mover SE50195 el cable la sigue.




































- RF-92: (usuario, 2026-12-12: «toda central debe estar en servicio en todos los casos, sin excepción») CUANDO la
  calibración trate un alimentador con central, EL SISTEMA pondrá en servicio su generador en el caso activo, también
  el que estaba fuera de servicio, y no creará otro encima: el que está fuera de servicio es el suyo.
- RF-93: (Nasca, 2026-12-12: «Con proyecto» tenía activas ``Central_NA205`` y ``Central_NA205_2`` del conversor junto
  al generador del operador, tres inyecciones) CUANDO el alimentador tenga la central del operador, EL SISTEMA dejará
  inactivas las variaciones de central que creó antes el conversor (``Central_<alimentador>`` y las que DIgSILENT o el
  conversor numeraron), sin borrarlas; las demás variaciones no se tocan.
- RF-94: CUANDO se vuelva a activar lo apartado por 025:RF-88, EL SISTEMA reactivará las obras de «Con proyecto» y no
  las centrales viejas del conversor que RF-93 apartó. (Nasca, 2026-12-12: la lista de centrales borraba la de
  025:RF-88 y las 10 obras de «Con proyecto» no volvían.)
- RF-95: (usuario, 2026-12-16: «tiene que ser el registro del mismo instante de los libros … la central térmica despacha
  9 MW») CUANDO un alimentador con central se calibre con su máxima propia y la central haya despachado en el periodo,
  EL SISTEMA tomará como objetivo el registro de mayor demanda (las dos zonas) con la central generando al menos la mitad
  de su máximo, con los cuatro medidores de ese mismo instante. SI no despachó en el periodo, ENTONCES vale RF-90; con un
  instante pedido (coincidente o por barra) manda ese instante. NA205 (Nasca, 2026): el 14-10 a las 05:00 la central
  estaba parada y quedaba en −0,02 MW en todos los casos; es el 23-10 a las 09:00, con 9 627 kW.
- RF-96: (usuario, 2026-12-21: «cuando se filtra la máxima demanda, en ese instante debe ser la tensión de barra a la
  fuente; no se debe improvisar») CUANDO la barra de media de la SET de un alimentador tenga medidores con tensión en el
  registro de su máxima, EL SISTEMA dará a su fuente la de esa barra (RF-78, la media de sus medidores) aunque la hoja del
  alimentador traiga la suya, y lo dirá; la del alimentador solo vale si su barra no tiene medidor con tensión en ese
  registro. Enmienda la aclaración de RF-78 del 26-11 («la que trae la suya no cambia»). CA101 (Chincha, 25-03-2026
  10:45): la fuente tomó 10,527 kV de L-CA131; la barra de 10 kV de la SET 21 la mide CAB1T2, 10,396 kV (RF-97).
- RF-97: (usuario, 2026-12-21: «revisa profundamente los libros, no estés inventando») CUANDO un medidor de la barra no
  lleve carga en el registro y otro de la misma barra sí, EL SISTEMA dejará fuera de la tensión de la barra (RF-78) al
  que no la lleva, y lo dirá; si ninguno la lleva, la media de todos. SET 21 (Chincha): T1 (B-CA1T1) va con 0 kW y 0 A
  todo 2026 y marca unos 52 V más que T2 (CAB1T2), que lleva la barra; la media daba 10,475 kV y la barra estaba en
  10,396 kV el 25-03 a las 10:45.










