# Spec 039 — Fijas del máximo del mes o coincidentes con la cabecera, elegidas y comparadas en la web

Estado: cumplida (2026-12-23: RF-66 con su código y su prueba. 2026-12-16: T40 cerrada con la recalibración de LL202 del 14-12 por la web. 2026-12-15: T41 y T42 cerradas con la recalibración de LL202 en DIgSILENT del 2026-12-14; falta T40 en DIgSILENT) · antes implementada (2026-12-12: RF-58 corregido, la fija en 0 se queda en 0, y RF-59 y RF-60 con su código y sus pruebas; T36 cerrada con Nasca; falta T38 y T40 en DIgSILENT) · antes implementada (2026-12-09: T22 cerrada con la recalibración de Nasca del 04-12, L-LL122 y L-LL123 corregidos desde el registro común de la empresa; falta T36 en DIgSILENT) · antes aprobada (2026-12-05: T20 cerrada con Ica en DIgSILENT; falta T22) · antes aprobada (2026-12-01: RF-33 a RF-42; faltaban T22 y T20 en DIgSILENT) · antes cumplida (2026-11-21: T11 cerrada con la corrida real en DIgSILENT de MEJ27-FIJAS; todas sus tareas cerradas) · antes implementada (reabierta el 2026-11-21 con MEJ27-FIJAS por orden del usuario: RF-24, RF-25) · antes cumplida (reabierta el 2026-11-20 con MEJ10-FIJAS: RF-23) · antes cumplida (2026-11-08: tareas cerradas por orden del usuario, sin corrida propia; su aceptación pasa a la spec 100) · Fecha: 2026-10-31 · Origen: petición del usuario, 2026-10-31, tras auditar a
mano NA293 («implementa que exista opción para hacer análisis y estudios desde la web estas dos
opciones … los valores máximos de fijos del mes y coincidente en la misma fecha»)

## Contexto y objetivo

En la recalibración de NA293 (2026-10-31) la Q de cabecera no cuadraba. La auditoría a mano dio:
las 15 fijas suman 7 707,5 kW y 3 725,5 kvar, cada una la POT máxima de su hoja de 15 minutos (EA ×
4) con el ERI × 4 de ese registro y ERC = 0; el registro de cabecera del 03/10 11:00 (9 889 kW,
1 711 kvar) es coherente con su kVA; y en un mismo instante (26/09/2026 11:00) las fijas suman
6 681 kW y 3 061 kvar frente a 9 669 kW y 1 717 kvar en toda la cabecera. Cada criterio cambia lo que
pesan las fijas, y el operador quiere elegirlo y compararlo desde la web.

Amplía 035:RF-1, RF-17 y 022:RF-84: hoy el plan toma el registro del instante de la máxima si el
libro de clientes lo tiene y, si no, la POT del mes, sin que el operador lo elija ni lo vea.

## Requisitos funcionales (EARS)

- RF-1: EL SISTEMA dejará elegir en la tabla cruzada de la web, al cruzar los clientes, el
  criterio de todas las fijas, «máximo del mes» o «coincidente con la cabecera», y el mismo
  criterio pasará al plan de la calibración y de la recalibración.
- Aclaración de RF-1 (usuario, 2026-10-31): por defecto, «coincidente con la cabecera».
- RF-2: CON «máximo del mes», EL SISTEMA dará a cada fija la POT máxima de su hoja de 15 minutos
  (EA × 4) y la Q del ERI × 4 de ese mismo registro.
- RF-3: CON «coincidente con la cabecera», EL SISTEMA dará a cada fija la EA × 4 y el ERI × 4 de
  su registro en el instante de la máxima de cabecera del alimentador.
- RF-4: SI el libro de clientes no tiene ese instante, ENTONCES EL SISTEMA no tomará otro para esa
  fija: lo dirá, con el periodo que daría la misma fecha, y no aplicará la calibración hasta que el
  operador elija otro periodo o el «máximo del mes».
- RF-5: EL SISTEMA ofrecerá en la web «Comparar los criterios de las fijas», como trabajo que no
  abre DIgSILENT: por fija, los dos valores de P y Q con su registro; sus sumas; la cabecera medida
  en el instante de la máxima; y la Q de la red y de los bancos de la última simulación en
  DIgSILENT, con la Q que quedaría para las escaladas con cada criterio.
- RF-6: EL SISTEMA dirá en el informe de la calibración el criterio de las fijas que usó.
- RF-7: EL SISTEMA tendrá en la tabla cruzada un desplegable con los alimentadores de la máxima buscada, para marcar
  cuáles toman sus fijas con «máximo del mes»; los no marcados toman el criterio general del selector. Usuario,
  2026-11-05, Pisco: «¿podría hacerse un desplegable para seleccionar qué alimentadores se van a considerar en las
  máximas del mes en la tabla cruzada?», con el criterio por alimentador y todos calibrados juntos.
- RF-8: EL SISTEMA llevará el criterio de cada alimentador a la tabla, al plan de la calibración y de la recalibración,
  y al informe (RF-6), y dirá en la tabla el criterio de cada fila.

### Cliente a su máxima (usuario, 2026-11-07)

Motivo, por calidad de producto: «en la tabla cruzada un cliente entra con su máxima de operación y a veces no
coincide con la máxima de la cabecera». El valor coincidente de un cliente puede no representar su operación
crítica, y para estudiar la tensión el operador quiere subir ese cliente, uno por uno, a su máxima P y Q, y verlo,
cargarlo y recalibrar desde la web («no debería ser interno: debe tener un botón o selector manual»).

- RF-9: EL SISTEMA mostrará en cada fila de fija de la tabla cruzada, con la máxima de cabecera buscada, sus dos
  valores juntos: el coincidente (RF-3), con la fecha y hora del registro de la máxima de cabecera, y el de su máxima
  del mes (RF-2), con la fecha y hora de su registro.
- RF-10: EL SISTEMA mostrará en cada fila de fija la diferencia de P entre su máxima del mes y su valor coincidente,
  en kW y en % del coincidente.
- RF-11: EL SISTEMA dejará ordenar la tabla cruzada por esa diferencia y filtrarla por una diferencia mínima en %, y no
  marcará ningún cliente por su cuenta: la decisión es del operador.
- RF-12: EL SISTEMA tendrá en cada fila de fija una casilla «a su máxima»; el cliente marcado irá con la P y la Q de su
  máxima del mes (RF-2) y los demás, con el criterio de su alimentador (RF-7).
- RF-13: EL SISTEMA tendrá acciones para marcar y desmarcar cada cliente y para desmarcar todos a la vez.
- RF-14: EL SISTEMA dirá en cada fila el criterio con que va y, en la del cliente marcado, sus kW y sus kvar de máxima
  con la fecha y hora de su registro.
- RF-15: EL SISTEMA guardará la selección en el espacio de trabajo y la volverá a cargar al reabrir la web.
- RF-16: EL SISTEMA llevará la selección al plan de la calibración y de la recalibración; si la petición no trae una
  selección, la guardada en el espacio.
- RF-17: EL SISTEMA tendrá en el paso de la tabla cruzada un botón «Recalibrar con estos criterios» que lance la
  recalibración del proyecto por la vía de 028:RF-21, con el criterio general, los alimentadores con «máximo del mes»
  y los clientes a su máxima.
- Aclaración de RF-17 (usuario, 2026-12-03: «deben estar actualizados los botones en la web en su lugar; no debe haber
  dos botones repetidos»): la vía de 028:RF-21 tiene un solo botón, «Escanear y recalibrar», en «2.5 · Recalibrar «Sin
  proyecto»», tras la calibración de 2.4. Toma los criterios de la tabla cruzada: el criterio general, el mes de 2.3 si
  no se escribe otro, los alimentadores con «máximo del mes» de 2.3 mientras no se cambien allí, y los clientes a su
  máxima. El «Recalibrar con estos criterios» de 2.3 y el «Recalibrar» sobre 2.1 lanzaban la misma recalibración y se
  veían a la vez; se unieron en ese botón sin quitar nada de lo que hacía cada uno.
- RF-18: EL SISTEMA listará en el informe de la calibración (RF-6) los clientes a su máxima, cada uno con su registro,
  sus kW y sus kvar.
- RF-19: EL SISTEMA tratará al cliente a su máxima como una fija más: su subida se descuenta de las escaladas y la
  cabecera sigue cuadrando.
- RF-20: SI el cliente marcado no tiene hoja de 15 minutos, o su POT no está en ella, ENTONCES EL SISTEMA lo dirá y lo
  llevará con su POT y su EA/ERI del mes (004:RF-66), sin bloquear.
- RF-21: SI el cliente marcado no tiene el registro del instante de la máxima, ENTONCES EL SISTEMA no bloqueará por él
  (RF-4): va a su máxima.
- RF-22: EL SISTEMA reconocerá al cliente marcado por su código del libro de clientes, para cualquier fuente y
  distribuidora, sin nombres ni códigos fijos.
- RF-23: (orden del usuario del 20-11) EL SISTEMA permitirá registrar en el espacio una corrección fechada del factor
  del medidor de un cliente (código, factor, mes desde el que vale y motivo), sin tocar el libro original. DESDE ese mes,
  la tabla cruzada, el plan del ajuste y la plausibilidad de las fijas (015:RF-73) llevarán su EA, ERI, POT, registro y
  curva por ese factor, y su fila dirá la corrección. En la web, el aviso `FM_CAMBIADO` (004:RF-111) lleva el botón que
  registra el FM anterior, con poco texto.
- RF-24: (orden del usuario del 21-11, MEJ27-FIJAS) CUANDO el cliente de una fija mida más que la cabecera de su
  alimentador (015:RF-73 a), ANTES de dar la fija por imposible EL SISTEMA buscará su causa, en este orden:
  (a) su FM cambió entre el libro del mes y el anterior con un salto de energía igual a la razón de los FM entre días
  completos de cada mes (004:RF-111), la cabecera no saltó en esos días (± 20 % y menos de la mitad del salto) o no los
  tiene, y con el FM anterior el cliente cabe en su cabecera: registrará la corrección de RF-23 con origen
  `automatico`, su motivo y su evidencia (meses y días, FM y medidores antes y después, energía del cliente y de la
  cabecera, registros que pasaban), la aplicará a su fila y seguirá; (b) los registros que pasan son a lo sumo 4 o el
  1 % del mes y todos atípicos en el cliente o en la cabecera por el filtro de Hampel (mediana de 4 registros a cada lado,
  3,5 × 1,4826 × MAD): los excluirá como datos malos y, si la fija sale de uno de ellos, irá con la mediana local, dicho;
  (c) el cliente cabe siempre en la cabecera de otro alimentador del mismo trabajo (la misma SET o el mismo sistema):
  propondrá la reasignación con el margen mínimo, sin aplicarla; (d) si nada lo explica, dirá la hipótesis más probable
  con sus números (registros, exceso máximo, fracción de la energía de la cabecera y el factor con el que cabría). Una
  corrección ya registrada, también la anulación con factor 1, manda: con ella no se deduce otra. Lo deducido se ve en la
  web y se revierte con otra corrección.
- RF-25: (orden del usuario del 21-11; enmienda 015:RF-73 y 006:RF-47) UNA fija que siga siendo físicamente imposible
  tras RF-24 (mide más que su cabecera, o pide más de 4 veces los kVA de su grupo con la media del mes que sí cabe) NO
  parará su alimentador: EL SISTEMA la liberará (su SED se reparte con las escaladas por su potencia instalada), calibrará
  el alimentador con el resto y el informe dirá `fijas_liberadas` con sus motivos y su diagnóstico. La calibración de una
  SET o de un sistema nunca se detiene por un alimentador; nunca queda «no puede cuadrar» a secas. Una fija solo dudosa
  por el reparto (`FIJAS_DEJAN_SIN_ESCALADAS`) queda con su medida y se avisa.
- RF-26: (orden del usuario del 26-11) DONDE un medidor de cabecera registre mal (un factor o el signo), EL SISTEMA
  permitirá al operador registrar en el espacio su corrección (medidor, factor, valor absoluto y, si quiere, el mes
  desde el que vale, con su motivo); al leer la cabecera multiplicará P, Q y S de sus registros por el factor y, si lo
  pide, tomará su valor absoluto, antes de buscar la máxima, la curva o la máxima por barra; lo dirá en los avisos del
  medidor, y el libro no se tocará. (LL203, L-LL123: 31 078 kW de máxima en una cabecera de media tensión; el medidor
  registraba diez veces de más y con el signo cambiado.)
- RF-27: (usuario, 2026-11-27: «sí, hazlo», tras LL203 el 26-11 y LL202 el 27-11) CUANDO la máxima de un alimentador
  sea mayor que la de la barra de su SET que lo alimenta (la suma de sus medidores, con sus correcciones), EL SISTEMA
  lo dirá en los avisos del medidor y propondrá la escala de su hoja (0,1, 0,01 o 0,001, la mayor con la que cabe)
  con valor absoluto, desde el mes de su máxima, y un botón la registrará como la corrección de RF-26; desde el
  2026-12-03 la registra él mismo (RF-43). (LL202, L-LL122: 9 296 kW con la barra B-LL2T1 en 3 139 kW; sus 19,3 A a 24 kV son 805 kVA.)
- RF-28: (usuario, 2026-11-27, LL203) SI un cliente fijo pasa su cabecera solo en pocos registros (la hipótesis es que
  la cabecera no midió toda la carga en ellos, RF-24 d), ENTONCES EL SISTEMA no lo liberará, con cualquier parte de la
  energía (enmienda RF-25; PA217, 27-11: SE30940 con 1 registro y el 38 %): quedará fijo con su medida y lo dirá. (SE80083, 481000151: 15 registros
  de 2 976 y el 68 % de la energía de LL203; liberado, sus 2 180 kW se repartieron entre las demás SED.)
- RF-29: (usuario, 2026-11-27, PA217) EL SISTEMA no liberará a un cliente que el operador marcó «a su máxima» en la tabla
  cruzada (RF-12), y su máxima ganará a un cambio a mano de su SED (enmienda 014:RF-10): la marca es su decisión
  explícita; el informe dirá qué cambio a mano reemplaza. (SE30940, 700064806: escrita a mano en 3,8 MW para corregir
  la liberación a 1,2 MW.)
- RF-30: (usuario, 2026-11-27) CUANDO `tools/sistema_web.py` reciba `--corregir-cabecera MEDIDOR FACTOR`, EL SISTEMA
  registrará esa corrección (RF-26, con valor absoluto, desde enero del año del periodo) por la web antes de buscar la
  máxima, como el operador en 2.2. (LL202, L-LL122: su hoja en décimas de kW.)
- RF-31: (usuario, 2026-11-27, PA217: «ya no debería ser a mano sino buscar su máxima de todo el año») EL SISTEMA
  llevará al cliente marcado «a su máxima» (RF-12) con su máxima de todo el año de la máxima de cabecera, tomada de
  la evolución de los clientes fijos (105:RF-5): el mes de mayor P máxima, con su fecha y hora y la Q en ese
  instante, calculada cada vez que se llame el trabajo (o la guardada si sus libros no cambiaron), para cualquier
  cliente fijo; sin ella, con la del mes (RF-12), y lo dirá en los avisos. (Usuario: «se podría sacar de la
  evolución de demanda de los clientes fijos».)
- RF-32: (usuario, 2026-11-27: «debería ser la máxima del año y la máxima del mes donde coincide con la cabecera de su
  alimentador») EL SISTEMA mostrará en cada fila de fija de la tabla cruzada, junto a la coincidente y a su máxima del
  mes de la máxima de cabecera (RF-9), su máxima del año (RF-31) con su P, su Q y su fecha; la casilla «a su máxima»
  dirá que sube a la del año.

Fijas que «miden más que su cabecera» sin serlo (usuario, 2026-12-01: «asegúrate de que el cruce sea exacto, preciso en
la SED que le corresponde y que sean fijas a escala 1», tras ver en la calibración del sistema Ica seis clientes de cuatro
SET «propuestos» al mismo alimentador IN111 y sus fijas liberadas a las escaladas). Medido ese día con los libros de julio
de 2026: tres eran alimentadores dedicados (la cabecera sigue al cliente registro a registro, razón mediana 1,000 a 1,007,
y uno salía con «1 507 registros, hasta 0 kW» por una igualdad de coma flotante); tres eran maniobras en la cabecera (cae
de 1 500 a 1 kW, de 800 a 140 o de 1 000 a 135 durante horas mientras el cliente sigue), que el filtro de Hampel no ve
porque son escalones de horas y no registros sueltos; y la reasignación elegía el alimentador con más margen del
sistema, sin ninguna fuente que pusiera al cliente en él.

- RF-33: EL SISTEMA contará que un cliente mide más que su cabecera solo cuando la supere en más de la tolerancia de
  medida, un 2 % (dos medidores de clase 0,5 con sus transformadores de corriente); por debajo, es la misma medida.
- RF-34: EL SISTEMA no contará los registros en que la cabecera está en maniobra: los que bajan de la mitad de la
  mediana de la cabecera en las 12 horas a cada lado durante al menos dos registros seguidos. En ellos parte de su carga
  la lleva otro alimentador; un solo registro caído es un dato malo de RF-24 (b).
- RF-35: CUANDO la energía del cliente sea entre el 90 % y el 105 % de la de su cabecera en los mismos registros, EL
  SISTEMA tratará el alimentador como dedicado a ese cliente: su fija se queda con su medida a escala 1, no se libera ni
  se propone reasignar, y se dice.
- RF-36: EL SISTEMA propondrá reasignar un cliente a otro alimentador (RF-24 c) solo si alguna fuente del cruce lo pone en
  él (el veredicto de 105:RF-34 lo da como discrepancia) y cabe en su cabecera; nunca por el margen solo.
- Aclaración de RF-24 (2026-12-01): sus pasos (b) a (d) se aplican después de RF-33 a RF-35, y su paso (c) con RF-36.

La misma medida en el mismo instante, y el alimentador que es su cliente (2026-12-01, calibración de Ica en DIgSILENT:
27 de 30 válidos; los tres que fallaban eran dedicados a un cliente. La cabecera va con su máxima sostenida, la media de
la hora que termina en el instante (004:RF-112), y la fija con un solo registro de 15 minutos: en SM220 la cabecera daba
3 295 kW y la fija 3 019 kW, cuando la media del cliente en esa misma hora era 3 389 kW. Y un alimentador con todas sus
SED fijas no se calibraba: «no se puede repartir», o «no puede cuadrar» por sus pérdidas)

- RF-37: CUANDO la fija de un cliente se tome en el instante de la máxima de su alimentador (criterio «coincidente»), EL
  SISTEMA tomará su P y su Q como la media de los registros de la misma ventana que la máxima de la cabecera (la hora que
  termina en el instante, 004:RF-112); sin la ventana completa en su hoja, el registro del instante, como antes.
- RF-38: CUANDO todas las SED de un alimentador tengan clientes fijos, o sus fijas ya llenen su cabecera con las
  escaladas al mínimo (006:RF-46), EL SISTEMA lo calibrará con sus fijas a escala 1 y sin escaladas, y lo dará por válido si su flujo se aparta de la cabecera como mucho la tolerancia de medida (RF-33)
  más sus pérdidas; lo dirá con las dos cifras. Más allá, dirá la diferencia entre los medidores sin cambiar las fijas.
- RF-39: EL SISTEMA guardará cada corrección de un medidor (la de cabecera de RF-26 y la del factor de un cliente de
  RF-23) en un registro común de la empresa, además de en el espacio donde se registró, y toda calibración, de un
  alimentador, de una SET o de un sistema, en cualquier espacio, usará las de ese registro; con varias del mismo medidor,
  la última registrada (RF-26). Las ya registradas en los espacios entran en el registro la primera vez que se lee.
  Usuario, 2026-12-01: «lo que se hizo de forma individual en LL202 y LL203 y los demás, se debió aplicar el factor y
  valor absoluto; no entiendo por qué no lo estás haciendo igual en sistemas eléctricos». La calibración del sistema
  Nasca de ese día corrió en otro espacio y L-LL123 dio 30 474 kW en vez de 3 047 kW.
- RF-40: CUANDO todas las SED de un alimentador sean de clientes fijos (sin escaladas) y su flujo con las fijas a escala 1
  pase la tolerancia de RF-38 con lo que consumen sus fijas en la banda de dedicado de RF-35 (del 90 % al 105 % de su
  cabecera), EL SISTEMA lo dará por válido con la diferencia entre los medidores dicha con las dos
  cifras, sin cambiar las fijas: sin escaladas no hay nada que calibrar y el modelo es la medida de sus clientes. CUANDO
  un alimentador valga por RF-38 con sus escaladas al mínimo porque sus fijas llenan la cabecera, sus escaladas en cero
  se avisarán sin invalidar (015:RF-71). Con escaladas, o fuera de esa banda (falta o sobra carga), sigue sin
  valer: el error puede ser del cruce. Sistema Ica (2026-12-01): un alimentador de solo fijas (+7,0 %: 3 526,6 kW con 137,5 kW de pérdidas frente a
  3 295,0 kW) y otro con sus fijas llenando la cabecera (412,7 kW de 412,7 kW, válido con sus pérdidas, pero sus 5
  escaladas en cero) dejaron sin validar a los 30 del sistema (015:RF-49) y sin «Con proyecto».
- RF-41: (usuario, 2026-12-01, a la pregunta de qué hacer con los sistemas bloqueados) CUANDO las fijas de un
  alimentador, tomadas coincidentes con su máxima (RF-37), sean el 90 % o más de su cabecera (la banda de dedicado de
  RF-35), EL SISTEMA
  lo tratará como dedicado a sus clientes: sus escaladas al mínimo se avisan y la calibración vale (cambia, solo en esa
  banda, la regla de 015:RF-71 del 2026-11-06). Por debajo, las escaladas casi en cero siguen sin valer, pero ese fallo,
  que es del reparto de ese alimentador y no del flujo común, no invalidará a los demás del proyecto (015:RF-49 sigue
  para el consumo), y la calibración de un sistema pasará a «Con proyecto» con los que valen y dirá los que no, para
  revisarlos. En los sistemas de ese día, dos o tres alimentadores así (del 89 % al 100 %) dejaban sin validar a 17, 23
  y 30 alimentadores y sin «Con proyecto».
- RF-42: (usuario, 2026-12-01, «revisar la equivalencia») CUANDO un cliente mida entre el 90 % y el 105 % de la
  energía de su cabecera (RF-35) y la pase, más allá de la tolerancia de medida (RF-33), en el 5 % o más de los
  registros del mes, EL SISTEMA lo calibrará con su medidor de cabecera como alimentador dedicado a ese cliente (RF-35:
  la fija con su medida a escala 1) y lo dirá, con las dos cifras, para revisar la tabla de equivalencias. Desde el
  2026-12-04 (usuario: «la calibración es su máxima de cada alimentador y, si existen sus medidores, no debería haber
  esa respuesta»; Pisco: PA110 y PA218, con todo 2026 medido, quedaban fuera de servicio); antes no se calibraba con esa
  medida y quedaba fuera de servicio (022:RF-112) o con la demanda del archivo. Por el número del medidor no se decide:
  las cabeceras de LL202 y LL203 son L-LL122 y L-LL123. Ese día, en Chincha, Pisco e Ica, cuatro clientes con el 96,5 %
  al 101 % de la energía de su cabecera la pasaban en 292 a 1 260 registros.
- RF-43: (usuario, 2026-12-03: «esto debe ser para todos los medidores que presenten estos casos: hacer análisis y
  balances; no es posible que los alimentadores tengan una potencia como la que se veía en los medidores de los LL»; «se
  debe corregir antes de calibrar») CUANDO busque la máxima de cabecera, por alimentador, por barra o por sistema, EL
  SISTEMA hará el balance de cada medidor de alimentador antes de calibrar: con la barra de su SET (RF-27) y, sin barra
  que lo pruebe, con la potencia instalada de sus SED en la fuente (una media del periodo por encima de ella es
  imposible). Si el balance prueba que su hoja está en otra unidad, registrará él mismo la corrección de RF-26 (la mayor
  escala de 0,1, 0,01 o 0,001 que deja la media en el 60 % de su potencia instalada o menos, o con la que cabe en su
  barra, con valor absoluto) en el espacio y en el registro de la empresa (RF-39), con su motivo, lo dirá y leerá otra
  vez la máxima con ella. Un medidor que ya tiene una corrección y sigue sin cuadrar, o al que ninguna escala deja
  creíble, no se corrige encima: se dirá para revisarlo. (Nasca, 2026-12-03: L-LL121, de LL101, llevaba de media
  12 314 kW con 4 335 kVA de SED, el 284 %, sin barra con medidor; la calibración lo aceptó con un aviso, LL101 quedó
  con 5,2 MW de pérdidas y 0,68 p.u. y la escalera de «Con proyecto» buscó obras 45 minutos para una carga que no
  existe.)
- RF-44: (usuario, 2026-12-03: «se debe hacer todo esto después de que sirva») CUANDO calibre un alimentador cuyos
  bancos de una calibración anterior (`BC_CAL_<alimentador>_`, 021:RF-66) sumen más kvar que la potencia medida ahora en
  su cabecera (kW + |kvar|), EL SISTEMA los retirará con su cubículo antes de calibrar, con las variaciones apartadas y
  solo en ese proyecto, lo dirá en el informe, y la calibración decidirá de nuevo los que falten; cambia 021:RF-67 y
  035:RF-26 solo para esos bancos. Los del operador no se tocan. (Nasca, 2026-12-03: con el medidor de LL101 ya
  corregido, sus 45 bancos de 300 kvar, puestos con la medida diez veces alta, seguían en la red, 13,8 Mvar para
  0,6 MW, y ningún flujo del sistema convergía: «Newton algorithm stagnated».)
- RF-45: CUANDO busque la máxima sostenida de un mes (004:RF-112), EL SISTEMA solo tomará las horas enteras de ese
  mes: la hora que acaba el día 1 a las 00:00 es del mes anterior. (Nasca, 2026-12-03: la máxima de LL204 caía en la
  hora que acaba el 01/07 a las 00:00; el libro de clientes de julio no tiene ese registro, la calibración no se
  preparaba y LL204 seguía con la de su medidor sin corregir, 5 395 kW, el 148 % de sus kVA.)
- RF-46: (cambia RF-4; usuario, 2026-12-03: «si no está, pon su máxima donde tiene registro; nada debe ser cero, debe
  adaptarlos») CUANDO, con «coincidente», una fija tenga hoja pero no el registro del instante, EL SISTEMA la llevará con
  su máxima del mes (su POT y el ERI de ese registro), lo dirá y calibrará su alimentador; solo la fija sin ningún
  registro sigue diciéndose sin calibrar.
- RF-47: (cambia RF-41 y 015:RF-49; usuario, 2026-12-03: «por uno solo no debió invalidar los demás; solo debió quedar y
  corregir de forma inmediata el que está fallando; no se debe hacer dos veces el mismo trabajo que ya fue terminado»)
  EL SISTEMA validará cada alimentador de una calibración conjunta con su propia medida y su propia validación. SI uno
  falla, por su reparto o por lo que consumen sus cargas, ENTONCES solo ese quedará sin validar, con su causa, y los
  demás valdrán. Una calibración anterior que cayó solo por otro alimentador (`FALLO_VALIDACION_NATIVA_EN_EL_PROYECTO`,
  con su validación `VALIDO` y su desvío dentro de la tolerancia) se tendrá por válida y no se repetirá. Pisco, el 01-12,
  quedó con 0 válidos de 17 por AL108 y PA110; con esta regla valen 15.
- RF-48: CUANDO la calibración busque las fijas de varios alimentadores, cada uno en su propio instante (máxima propia),
  EL SISTEMA reconocerá las hojas de cada libro de clientes una sola vez por libro (su ruta, tamaño y fecha) y no una
  vez por alimentador; SI el libro cambia, ENTONCES lo leerá de nuevo. Pisco, 2026-12-04: con 22 alimentadores el plan
  del ajuste pasó más de 5 minutos leyendo las mismas hojas sin avanzar.

- RF-49: (Nasca, 2026-12-04: L-LL124, de LL204, tenía su corrección desde 2026-07 y la máxima propia de 2026 cayó el
  19-06, sin corregir: 5 348 kW en vez de ~535) CUANDO el balance de una máxima (RF-27, RF-43) falle en un medidor que ya
  tiene una corrección que no cubre el mes de esa máxima, EL SISTEMA extenderá esa corrección a toda la hoja, con su
  mismo factor, lo dirá y leerá la máxima otra vez. La escala que propone la barra (RF-27) es de toda la hoja.
- RF-50: (usuario, 2026-12-04: «si existe demanda de medición que un alimentador no podría llevar, no se debía calibrar
  con eso; para eso existe el balance») SI la máxima de un alimentador sigue sin pasar su balance después de corregirla,
  o ninguna escala la deja creíble, ENTONCES EL SISTEMA no la calibrará: con varios alimentadores lo dirá con su causa y
  calibrará los demás, y el apartado seguirá con la demanda que tiene; solo, se parará con esa causa.
- RF-51: (usuario, 2026-12-04: «un alimentador no debe parar un sistema; busca la manera de que continúe el sistema y a
  la vez se corrija»; Nasca: LL204 subió su factor a 1,73 y el flujo común dejó de converger para los 13) CUANDO un
  flujo común de varios alimentadores deje de converger y uno solo haya subido su factor más de 1,2 veces desde el
  último flujo bueno, EL SISTEMA apartará ese alimentador con su último reparto bueno y su causa, antes de las mitades y
  de los remedios que cambian la red de todos, y seguirá con los demás.
- RF-52: (cambia RF-35 y RF-42; Ica, 2026-12-04: SM119 es casi solo su cliente, el 99,9 % de la energía de su
  cabecera, y en el registro de su máxima la cabecera medía 704 kW y el cliente 78 kW; con la fija a escala 1 no podía
  cuadrar nunca) CUANDO un cliente sea su alimentador (RF-35, RF-42) y su registro del instante de la máxima no llegue a
  la mitad de lo que su parte de la energía dice que lleva, EL SISTEMA pondrá su fija en esa parte de la medida de
  cabecera, con su mismo factor de potencia, y lo dirá con su registro; si su registro la explica, su medida manda.
- RF-53: (amplía 086:RF-124; Ica, 2026-12-04: IC103, con +0,4 % en kW y su Q en tolerancia, y los otros 28 de la
  recalibración quedaron sin calibrar por SM119) CUANDO el cuadre conjunto pare porque solo quedan alimentadores que no
  pueden cuadrar, EL SISTEMA dará por cuadrada la Q de cada uno de los demás que la cumpla en ese mismo flujo, como al
  cuadrar todos, para que valgan por sí mismos (RF-47) y no se repitan (028:RF-47).
- RF-54: (Pisco, 2026-12-07: PA217 con sus fijas en el máximo del mes no convergió; en los libros .xlsb la fila de los
  títulos «día, hora» lleva los totales del mes y la POT máxima, y SE30045 tomó 498,7 kW con 502 452 kvar) CUANDO se
  busque el registro de la POT de una fija, EL SISTEMA solo tomará filas con su día o su fecha y su hora en cifras.
- RF-55: (Pisco, 2026-12-07: SE30480 pedía 1 816 856 kVA con su media del mes sobre los kVA de su grupo; la comprobación
  del grupo se saltaba y la calibración le puso 3 605 transformadores de 630 kVA) CUANDO la media del mes de una fija
  supere los kVA de su grupo (KVA_FUENTE_INCOHERENTE), EL SISTEMA comparará su potencia con cuatro veces la mayor de las
  dos y la liberará si la pasa (RF-25), sin dimensionar transformadores con ella.
- RF-63: (amplía RF-55; Ica, 2026-12-18: SE41303, con 468 kW medidos y 418 a 472 kW en casi todos los meses del año, se
  liberó porque sus 508 kVA se comparaban con cuatro veces su media en kW) CUANDO la referencia de RF-55 sea la media del
  mes, EL SISTEMA la tomará en kVA, con la EA y la ERI del mes del cliente.
- RF-64: (amplía RF-53; Pisco, 2026-12-18: seis alimentadores que daban su kW quedaron sin validar porque PA218 no podía
  cuadrar y la Q de su medidor no es alcanzable) CUANDO el cuadre conjunto pare por alimentadores que no pueden cuadrar, EL
  SISTEMA dará por válido a cada uno de los demás con el mismo criterio de Q que cuando cuadran todos.
- RF-65: (amplía RF-27; Pisco, 2026-12-18: AL209 quedó en la décima parte de su medida) CUANDO la máxima de un alimentador pase
  la máxima de su barra, EL SISTEMA la comparará con lo que la barra mide en ese mismo registro antes de corregir su hoja.
- RF-66: (amplía RF-34; Ica, 2026-12-23: SL142 pasó su carga a otros tres alimentadores del 3 al 10 de febrero y sus
  cuatro clientes fijos se repartían con las escaladas) EL SISTEMA contará también como maniobra los registros en que la
  cabecera baja de la mitad de la mediana de su misma hora en los 30 días a cada lado, con al menos 10 días medidos y
  durante al menos dos registros seguidos: una transferencia de varios días no libera ninguna fija.
- RF-56: (amplía RF-26 y RF-39; Nasca, 2026-12-08: la calibración usaba las correcciones de L-LL122, L-LL123, L-LL124 y
  B-LL1T1, de los alimentadores de Llipata, pero el pronóstico, el crecimiento, el valle y el instante del sistema leían
  sus hojas en crudo, diez veces más altas y con el signo cambiado; usuario: «se ha corregido más de tres veces») CUANDO
  cualquier camino lea la hoja de un medidor de cabecera, EL SISTEMA aplicará la corrección registrada de ese medidor en
  el registro de la empresa sin que el llamador la pase; solo una lista vacía explícita lee sin corregir, y ningún código
  del conversor la usa. Los medidores sin corrección registrada se leen tal cual. El dataset del pronóstico guarda la
  huella de las correcciones con que se leyó y, si cambian, queda desactualizado y se regenera en reposo.
- RF-57: (usuario, 2026-12-08: «por defecto los factores para todos los alimentadores deben ser 1, con excepción esta
  vez de los alimentadores que comienzan con LL, que llevan factor 0,1 y valor absoluto, y con esos factores se calibra
  y se recalibra; debe ser universal, nada fijado a una empresa o alimentador») CUANDO se lea la hoja de un medidor de
  cabecera, EL SISTEMA aplicará antes de buscar su máxima la regla del perfil de la empresa
  (`correcciones_por_alimentador`: prefijo del alimentador, factor, valor absoluto y mes desde) cuyo prefijo sea el más
  largo que case con su alimentador; sin regla que case, factor 1. Una corrección registrada de ese medidor (RF-26)
  manda sobre la regla. El código no nombra empresas ni alimentadores: las reglas viven en el perfil, y la web las
  muestra junto a la búsqueda de la máxima, en coincidente y no coincidente.
- RF-61: (LL202, 2026-12-14; usuario: «ninguna SED debe tener valor cero como demanda») EL SISTEMA tratará como fija en
  0 también la que no trae registro del instante y tiene 0 kW de potencia del mes; SI no vuelve a consumir en el año
  (sin máximo siguiente) y no está cortada (RF-62), ENTONCES dejará de ser fija y su SED irá al reparto de las escaladas
  por su potencia instalada, y se dirá.
- RF-62: (LL202, 2026-12-14; usuario: «está bien lo del cortado, sí debe ser cero») SI el libro de clientes da la fija
  por cortada, de baja, retirada o desconectada (su motivo u observación; 700090487: «<=== Cortado, según
  Facturación»), ENTONCES EL SISTEMA la dejará en 0 y lo dirá.

## Relación con otras specs

- Con «coincidente», RF-4 cambia 035:RF-19 y 004:RF-67: un libro de otro mes, o una hoja sin el
  registro del instante, ya no deja tomar el de la POT sin decirlo; el plan no se prepara. Con
  «máximo del mes», 035:RF-19 sigue igual: no bloquea.
- Un cliente sin hoja de 15 minutos va con su EA/ERI del mes con los dos criterios (004:RF-66) y
  no bloquea: ningún criterio le daría otro valor.

## Fuera de alcance

- Cambiar los valores de las hojas o de la red: la comparación solo lee.
- Marcar clientes «a su máxima» por una regla automática (RF-11): solo el operador los marca.
- Alimentadores con central (021): su cabecera es por zonas; se comparan sus fijas, no la cabecera.

## Criterios de finalización

- `grep -rnoE "039:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-25.
- RF-24 y RF-25 en DIgSILENT (T11): la corrida A del bloque del 20-11 repetida sin la corrección manual da los cuatro
  alimentadores válidos con la corrección automática del FM.
- CA191_CHN192 recalibrado desde la web con un cliente a su máxima: su P y su Q de máxima en el informe y la cabecera
  cuadrada.
- NA293 desde la web: «máximo del mes» da 7 707,5 kW y 3 725,5 kvar; «coincidente» con el periodo
  2026-09 da el registro de cada fija en el instante de su máxima de cabecera.














- RF-58: (Nasca, 2026-12-12; usuario: «las fijas como estén en la tabla cruzada»; corregido el mismo día: la fija en 0
  se queda en 0) CUANDO una fija tenga 0 kW en el instante de la máxima, EL SISTEMA la dejará en 0 como fija, sin
  pasarla a las escaladas, y la auditoría del bloque la comprobará en 0. Una fija con consumo queda con lo que dé la
  tabla cruzada en el instante. (SE70086 de LL202, liberada a las escaladas, salía con 245 kW.)
- RF-59: (usuario, Nasca, 2026-12-12: «o puede que tenga otro NIS; debe validar los valores cero de las fijas, o cambio
  de alimentador o SED») CUANDO una fija quede en 0 por RF-58, EL SISTEMA buscará en el mismo mes al cliente por su
  nombre con otro NIS que sí consuma y dirá su NIS, su SED y su alimentador; sin otro, dirá que no consume. La fija
  sigue en 0: lo hallado se informa.
- RF-60: (usuario, Nasca, 2026-12-12: si consume en los meses posteriores, fue un corte de ese momento) CUANDO el NIS
  de una fija en 0 vuelva a consumir en un mes posterior del año, EL SISTEMA la calibrará con el máximo del primer
  mes en que vuelve, tomado de la evolución de los clientes fijos (spec 105), y lo dirá con su mes; si no vuelve,
  queda en 0 (RF-58).






