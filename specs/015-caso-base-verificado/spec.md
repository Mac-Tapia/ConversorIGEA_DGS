# Spec 015 — «Caso base» verificado de una vez; «Sin proyecto» solo calibra cargas

Estado: cumplida (reabierta el 2026-11-20 con MEJ10-FIJAS por orden del usuario: RF-73 a RF-75) · antes cumplida (reabierta y cerrada el 2026-11-19 con MEJ3-CALIB por orden del usuario; su corrida en DIgSILENT va en 086 T105) · aprobada (2026-10-14) · Fecha: 2026-10-14 · Origen: revisión de la aceptación de CA191 del 2026-10-14

## Contexto y objetivo

La aceptación de CA191 del 2026-10-13 adoptó el proyecto existente sin comprobar la red:
0 de 0 barras con GPS comparado, 0 de 0 líneas con conectividad comprobada, sin diagrama,
y el flujo de carga sin converger. El vínculo quedó como
`IDENTIDAD_VERIFICADA_PENDIENTE_CONVERGENCIA`, y fue el ajuste a la máxima en
«Sin proyecto» el que lo promovió a `VERIFICADO_PERSISTENCIA`, con la relectura de los
bancos incluida. La calibración hacía así de última parte de la aceptación del modelo
físico. Para que convergiera, el operador corrigió el tipo de cuatro transformadores
grabando en una variación del ajuste (spec 014).

El usuario fija el reparto el 2026-10-14:

- **«Caso base»**: el modelo físico completo y correcto en DIgSILENT. Se verifica una
  vez y entero: georreferencia frente al archivo original, capacidades, grupo de
  conexión y tensión de baja de los transformadores de SED, conectividad, diagrama y
  convergencia. Si algo falla, el operador lo corrige aquí, en DIgSILENT, y se
  vuelve a verificar. Una vez copiado a «Sin proyecto», no se vuelve a tocar.
- **«Sin proyecto»**: un caso distinto, con su propio escenario de operación. La
  aplicación solo calibra en él las cargas (SED fijas por sus clientes importantes y el
  resto escaladas) y no vuelve a comprobar topología, elementos ni capacidades. Las
  modificaciones manuales del operador se hacen aquí y se graban directamente en la red,
  sin crear variaciones.
- **«Con proyecto»**: copia de «Sin proyecto» con su propio escenario de operación, creada
  antes de insertar cargas nuevas. Cada inserción, de una carga o en bloque, crea sus
  variaciones, una por carga (specs 007 y 014).

En DIgSILENT un caso copiado solo es independiente en los datos de operación, que guarda
su escenario: demanda, estado de interruptores y líneas, despacho (manual de PowerFactory
2024, cap. 15). Elementos, tipos y conexiones son de la red, que comparten todos los
casos. Por decisión del usuario, una modificación física hecha en «Sin proyecto» se graba
en esa red sin variación, y por eso también se ve desde el «Caso base».

El orden es fijo: (1) verificar el «Caso base» y corregirlo hasta que pase y converja;
(2) solo entonces se copia a «Sin proyecto», y el «Caso base» queda cerrado; (3) en
«Sin proyecto» la aplicación calibra la demanda y el operador hace sus modificaciones.

## Usuarios / actores

- Ingeniero de planificación que, desde la web, acepta un proyecto de DIgSILENT y lo calibra.
- DIgSILENT PowerFactory 2024, por su API de Python.

## Historias de usuario

- H1: Como ingeniero quiero saber al aceptar el «Caso base» si el modelo físico es
  correcto y completo, para corregirlo antes de calibrar.
- H2: Como ingeniero quiero que la calibración solo toque la demanda, para que su
  resultado dependa de las máximas y de los clientes, y no de revisiones de la red.

## Requisitos funcionales (EARS)

Verificación del «Caso base»

- RF-1: CUANDO se acepta un proyecto, nuevo o existente, EL SISTEMA verificará el
  «Caso base» con todas las comprobaciones de RF-2 a RF-8, RF-32 y RF-33.
- RF-2: EL SISTEMA comparará la posición GPS de cada barra con la del archivo original.
- RF-3: EL SISTEMA comparará el trazado GPS de cada línea con el del archivo original
  (spec 010).
- RF-4: EL SISTEMA comprobará que cada línea y cada carga están conectadas a sus barras.
- RF-5: EL SISTEMA comprobará que el diagrama geográfico existe. (2026-10-15: la curva de
  cada línea en el unifilar frente al mapa se avisa y no bloquea; un diagrama que falla dice
  por qué. Caso CA191: 296 curvas del unifilar de un DGS anterior, con el GPS perfecto.)
- RF-6: EL SISTEMA comprobará que cada transformador, línea y banco de condensadores tiene
  definida su capacidad: potencia nominal, corriente nominal y potencia por paso.
- RF-7: EL SISTEMA comparará la capacidad de cada transformador, línea y banco de
  condensadores con la del archivo original.
- RF-8: CUANDO importa el DGS, EL SISTEMA ejecutará el flujo de carga del «Caso base» con
  las cargas del archivo original (MDB, TXT o VNR-GIS) y comprobará que converge.
- RF-9: CUANDO termina la verificación, EL SISTEMA informará por alimentador el resultado
  de cada comprobación de RF-2 a RF-8, RF-32 y RF-33, con los elementos que fallan.

Qué bloquea y qué se avisa

- RF-10: SI falla una comprobación de RF-2 a RF-6, ENTONCES EL SISTEMA no dará el
  «Caso base» de ese alimentador por verificado. El flujo (RF-8) no bloquea (RF-38 a RF-40).
- RF-11: SI una capacidad difiere de la del archivo original (RF-7), ENTONCES EL SISTEMA
  lo avisará con el valor de DIgSILENT y el del archivo, y no bloqueará: es una
  corrección del operador.
- RF-12: SI el archivo original no trae coordenadas de un elemento, ENTONCES EL SISTEMA no
  comparará su GPS y lo listará en un aviso.
- RF-13: MIENTRAS el «Caso base» de un alimentador no esté verificado, EL SISTEMA no
  calibrará ese alimentador y dirá qué comprobación falla.
- RF-14: MIENTRAS «Sin proyecto» no exista, CUANDO el operador corrige el «Caso base» en
  DIgSILENT, EL SISTEMA permitirá volver a verificarlo sin reconvertir ni volver a
  importar.
- RF-15: SI en un lote de varios alimentadores uno no está verificado, ENTONCES EL SISTEMA
  calibrará los demás e informará del que no se calibró (como 008:RF-14).

«Sin proyecto»: copia del «Caso base» verificado

- RF-16: EL SISTEMA creará «Sin proyecto» como copia del «Caso base» solo después de que
  el «Caso base» esté verificado.
- RF-17: SI el «Caso base» no está verificado, ENTONCES EL SISTEMA no creará «Sin proyecto»
  ni «Con proyecto» y dirá qué comprobación falla.
- RF-18: CUANDO crea «Sin proyecto», EL SISTEMA lo creará con una copia del escenario de
  operación del «Caso base».
- RF-19: MIENTRAS «Sin proyecto» exista, EL SISTEMA no escribirá nada en el «Caso base» ni
  en su escenario de operación, salvo la marca fija o escalable de RF-37.

«Sin proyecto»: solo cargas

- RF-20: CUANDO calibra en «Sin proyecto», EL SISTEMA solo cambiará la demanda, el factor
  de escala y el estado de servicio de las cargas del alimentador.
- RF-21: CUANDO calibra, EL SISTEMA no comprobará georreferencia, conectividad, diagrama,
  capacidades ni el inventario de elementos de la red.
- RF-22: EL SISTEMA no cambiará el estado de verificación del «Caso base» por el resultado
  de una calibración.
- RF-23: EL SISTEMA tomará la potencia de cada SED para escalar de los transformadores del
  modelo, ya verificados en el «Caso base».
- RF-24: SI el flujo de la calibración no converge, ENTONCES EL SISTEMA lo informará con el
  diagnóstico de la spec 006 sin dar por no verificado el «Caso base».
- RF-25: EL SISTEMA no tratará como fallo un cambio manual del operador en la red de
  «Sin proyecto»: lo avisa (014:RF-17) y calibra igual.

Modificaciones manuales y variaciones

- RF-26: EL SISTEMA grabará la calibración en el escenario de operación de «Sin proyecto»,
  sin crear una variación de ajuste.
- RF-27: EL SISTEMA no creará ni dejará grabando ninguna variación en «Sin proyecto», para
  que las modificaciones manuales del operador se graben directamente en la red.
- RF-28: ANTES de insertar cargas nuevas, EL SISTEMA tendrá creado «Con proyecto» como
  copia de «Sin proyecto», con su propio escenario de operación (014:RF-18).
- RF-29: CUANDO inserta cargas nuevas, una o en bloque, EL SISTEMA creará en «Con
  proyecto» una variación por cada carga nueva (spec 007), y en ningún otro caso.
- RF-30: SI la red física cambia después de verificar el «Caso base», también por una
  modificación hecha desde «Sin proyecto», ENTONCES EL SISTEMA listará lo cambiado en un
  aviso, sin deshacerlo ni bloquear.
- RF-31: SI el «Caso base» tiene activa alguna variación, ENTONCES EL SISTEMA la nombrará
  en un aviso, sin desactivarla ni borrarla.

Transformadores de SED

- RF-32: EL SISTEMA comprobará que el grupo de conexión de cada transformador de SED es
  el del archivo original.
- RF-33: EL SISTEMA comprobará que la tensión nominal de baja de cada transformador de SED
  es la del archivo original (en las entregas de 2026, 220 V o 380 V).
- RF-34: SI el grupo de conexión o la tensión de baja de un transformador de SED falta o
  difiere del archivo original, ENTONCES EL SISTEMA lo corregirá en el «Caso base» con el
  valor del archivo original, antes del flujo de RF-8, y no bloqueará por ello.
- RF-35: CUANDO corrige un transformador por RF-34, EL SISTEMA lo informará con el valor
  que tenía y el que deja.
- RF-36: SI un transformador de SED que hay que corregir comparte su tipo con otros que no
  lo necesitan, ENTONCES EL SISTEMA corregirá solo ese transformador, sin cambiar a los
  demás.

Marca fija o escalable

- RF-37: CUANDO calibra, EL SISTEMA escribirá en cada carga del alimentador la marca fija
  o escalable (006:RF-18), aunque DIgSILENT la guarde en la red que comparten los casos y
  el «Caso base» la vea también.
- Aclaración de RF-37 (26-11): la marca escrita se comprueba con el escenario activo; la que el escenario de operación
  tapa con un valor de una calibración anterior se reescribe en él y se guarda, y lo que siga mal se nombra. (SM218:
  hermanas de SE40812 y SE40852 con i_scale=1 en «Sin proyecto» y 0 en el «Caso base», sin variación que las grabara.)

Convergencia del «Caso base»

- RF-38: SI el flujo del «Caso base» no converge, ENTONCES EL SISTEMA reducirá por igual la
  demanda de sus cargas hasta el mayor factor con el que converge, la grabará en su
  escenario de operación y lo informará con el factor, sin bloquear.
- RF-39: CUANDO verifica un proyecto ya importado, EL SISTEMA no ejecutará el flujo ni
  modificará cargas: la convergencia se comprueba al importar (RF-8, RF-38). Si además
  «Sin proyecto» ya existe, el «Caso base» no se toca (RF-19).
- RF-40: SI el flujo no converge ni con el menor factor, ENTONCES EL SISTEMA lo avisará con
  el diagnóstico y no bloqueará.
- RF-41: ANTES de importar el DGS, EL SISTEMA comprobará con el oráculo (pandapower) que la
  red del alimentador converge con las cargas del archivo original, e informará el
  resultado con la importación.

Fijas y escaladas con el factor de escala de DIgSILENT

- RF-42: EL SISTEMA tratará las cargas como de potencia constante (PQ): la calibración no
  activará la dependencia de la tensión de las cargas para converger.
- RF-43: CUANDO calibra, EL SISTEMA escribirá en cada SED fija (clientes importantes) su P y
  su Q, y dejará su factor de escala en 1.
- RF-44: CUANDO calibra, EL SISTEMA escribirá en cada SED escalada una P base igual a su
  potencia instalada (kVA de sus transformadores) por el factor de potencia de RF-54, y
  cambiará solo su factor de escala (``scale0``), el mismo en todas, hasta cuadrar la
  cabecera con la máxima. (Cambiado el 2026-10-15: antes conservaba la P y la Q del
  archivo original; en CA191, 98 de las 160 escaladas, con 11 057 kVA instalados, tenían
  demanda cero en el archivo y los 6 MW caían en 62 SED con 3132 kVA.)
- RF-45: SI una SED escalada no tiene potencia instalada conocida, ni en DIgSILENT ni en el
  archivo original, ENTONCES EL SISTEMA la dejará en cero y la listará en un aviso.
  (Cambiado el 2026-10-15: antes, la SED sin demanda en el archivo.)
- RF-46: SI la calibración en «Sin proyecto» cuadra con ajustes del flujo de carga (los
  remedios de la spec 006), ENTONCES EL SISTEMA los dejará en el flujo de «Sin proyecto» y
  en el de «Con proyecto», para que queden convergiendo, y los nombrará en el informe.
- Aclaración de RF-46 (Chincha, 2026-12-18): en la calibración de varios alimentadores a la vez basta con que uno valga:
  su demanda ya está escrita y el caso la necesita converger. Si solo uno no cuadra, los ajustes no se restituyen.

Demanda física: lo que las cargas consumen en el flujo (cambio del 2026-10-15)

- RF-47: CUANDO valida la calibración, EL SISTEMA comparará la P y la Q que cada SED fija
  consume en el flujo de carga de DIgSILENT con su P y su Q escritas.
- RF-48: CUANDO valida la calibración, EL SISTEMA comparará la P que cada SED escalada
  consume en el flujo con su P escrita multiplicada por su factor de escala.
- RF-49: SI una carga consume en el flujo una P o una Q que difiere de la escrita en más
  del 0,1 % y de 0,01 kW (o kvar), ENTONCES EL SISTEMA no dará la calibración por válida y
  nombrará la carga con lo escrito, lo consumido y la tensión de su barra.
- RF-50: CUANDO valida la calibración, EL SISTEMA informará el balance de la cabecera: P
  de la cabecera, P consumida por las fijas, P consumida por las escaladas, pérdidas (la
  cabecera menos lo consumido) y P escrita de todas las cargas.
- RF-51: SI alguna carga consume distinto de lo escrito y el flujo tiene activa la
  adaptación automática del modelo o la dependencia de la tensión de las cargas,
  ENTONCES EL SISTEMA nombrará ese ajuste del flujo como la causa probable.
- RF-52: SI el flujo convergió y no publica la P consumida de una carga, ENTONCES EL
  SISTEMA no dará esa carga por verificada y no dará la calibración por válida.

Factor de potencia de las cargas (cambio del 2026-10-15)

- RF-53: EL SISTEMA escribirá en cada SED fija la Q que da el factor de potencia de su
  energía activa (EA) y reactiva (ERI) de la tabla cruzada de clientes, también cuando el
  perfil de empresa fije un factor de potencia para las escaladas.
- RF-54: DONDE el perfil de empresa fija el factor de potencia de las SED escaladas, EL
  SISTEMA dará a cada una la Q que da su P base (RF-44) con ese factor, y la escalará con
  el mismo factor de escala que su P.
  Con bancos en servicio, el FP de las escaladas sale del cuadre de la Q (035:RF-6, RF-12).
- RF-55: MIENTRAS el perfil de empresa no fije el factor de potencia de las escaladas, EL
  SISTEMA usará para ellas el factor de potencia de la máxima de cabecera.
- RF-56: EL SISTEMA dirá en el informe de la calibración de dónde sale el factor de
  potencia de las fijas y cuál es el de las escaladas, con su origen (perfil o archivo).
- RF-57: SI el factor de potencia del perfil no está entre 0 (sin incluirlo) y 1, ENTONCES
  EL SISTEMA no preparará la calibración y nombrará el valor y el perfil.
- RF-58: EL SISTEMA no cambiará con RF-53 y RF-54 la demanda de una carga cambiada a mano
  por el operador (014:RF-10).

Clientes y bancos del propio proyecto (cambio del 2026-10-15)

- RF-59: SI la demanda de una SED fija supera la potencia instalada de su SED, ENTONCES EL
  SISTEMA lo avisará con la SED, sus clientes, la demanda, los kVA y el porcentaje, y
  seguirá calibrando.
- RF-60: CUANDO calibra, EL SISTEMA listará en el informe los bancos de condensadores del
  alimentador que ya están instalados en el proyecto, con su barra, sus kvar nominales, los
  que entregan en el flujo y su estado.
- RF-61: EL SISTEMA no creará bancos al calibrar ni tomará bancos, cargas ni otros datos de
  otro proyecto o de otro alimentador.

Compensación propia de los clientes fijos (cambio del 2026-10-15)

- RF-62: DONDE el perfil de empresa fija un factor de potencia mínimo para las SED fijas,
  SI el factor de potencia de la EA y la ERI de un cliente es menor, ENTONCES EL SISTEMA
  escribirá su Q con ese factor mínimo, como compensado por un banco propio del cliente.
- RF-63: CUANDO aplica RF-62, EL SISTEMA lo dirá en el informe de la calibración y en la web,
  por cliente: su SED, el factor de potencia de su EA/ERI, el escrito y la Q antes y después.
- RF-64: EL SISTEMA no cambiará con RF-62 el factor de potencia de un cliente que ya es igual
  o mayor que el mínimo.
- RF-65: EL SISTEMA pondrá en el informe de estudio (spec 017), en el estado actual, cada
  cliente fijo de la última calibración con su factor de potencia real (de su EA/ERI) y el
  corregido con que se escribió, y dirá cuáles se suponen compensados por su banco propio.
- RF-66: CUANDO calibra, EL SISTEMA pondrá cada banco de condensadores existente del
  alimentador con todos sus escalones conectados y en servicio, para que trabaje a su
  máxima capacidad, y dirá en el informe los que cambió. (Usuario, 2026-10-15.) Lo que
  entrega un banco sigue siendo su potencia por el cuadrado de la tensión de su barra.
- RF-67: CUANDO valida la calibración, EL SISTEMA comprobará que cada SED escalada con
  demanda tiene, escrito y consumido en el flujo, el factor de potencia de las escaladas
  (RF-54, RF-55), con un margen de 0,001, y SI alguna no lo tiene, ENTONCES no dará la
  calibración por válida y la nombrará. (Usuario, 2026-10-15: «debes asegurar que las cargas
  escaladas de las SED todas tengan un factor de potencia de 0,98».)
- RF-68: CUANDO valida la calibración, EL SISTEMA dirá en el informe de cada alimentador
  cuántas cargas son fijas y cuántas escaladas, cuántas escaladas llevan el factor de escala,
  cuántas tienen potencia instalada y cuántas consumen en el flujo, con el factor común y el
  nombre de cada escalada sin potencia instalada (RF-45). (Usuario, 2026-10-28: «todos los
  trafos o SED no fijos deben ser escalados y participar en la distribución de carga».)
- RF-69: SI la validación física no da la calibración por válida (RF-49, RF-67), ENTONCES EL
  SISTEMA dejará grabado en «Sin proyecto» el reparto que cuadró, con cada SED no fija con su
  parte y los ajustes del flujo con que convergió, sin volver a la demanda del archivo, y dirá
  que no es válida y por qué. Antes se revertía y las SED escaladas quedaban en cero, que es lo
  que trae el archivo (SL194 + SM197, 2026-10-28; usuario: «en cualquier alimentador todas las
  SED no fijas se deben escalar y distribuir sus cargas, no debe haber ninguna SED con carga
  cero»).
- RF-70: SI el proyecto no tiene ninguna conversión vinculada, ENTONCES EL SISTEMA lo calibrará con los datos del
  propio proyecto de DIgSILENT, sin exigir un «Caso base» verificado contra un DGS, y lo dirá en sus avisos. (Regla
  del usuario, 2026-11-13: se calibra cualquier proyecto que esté en DIgSILENT, convertido o no por el conversor.)
- RF-71: (regla del usuario del 2026-11-06, AL299, y orden del 19-11; amplía RF-68) CUANDO valida la calibración, EL
  SISTEMA contará por alimentador las escaladas con potencia instalada que consumen menos de 1 kW
  (`ESCALADA_CASI_CERO_KW`, antes 10 W) y comprobará el factor común de las escaladas; SI alguna queda bajo 1 kW o el
  factor es menor que 0,05 (`FACTOR_ESCALADAS_ANORMAL`), ENTONCES EL SISTEMA lo dirá en un aviso con las SED, el factor y
  la suma de las fijas frente a la cabecera, y con el factor por debajo de 0,05 no dará la calibración por válida
  (`ESCALADAS_CASI_CERO`; RF-69 deja grabado el reparto). Una SED pequeña bajo 1 kW con el factor normal se avisa sin
  invalidar. AL299 con las fijas del máximo de cada mes daba un factor de 0,0097 y 39 SED bajo 1 kW como válida. (enmienda del 2026-11-24) El factor bajo invalida solo si son las fijas las que lo hunden: SI el factor que darían las escaladas con la cabecera sola, sin restar las fijas, también queda por debajo de 0,05, ENTONCES el alimentador está poco cargado en ese instante frente a su potencia instalada y EL SISTEMA lo avisará con esa causa sin invalidar la calibración (un sistema entero de 17 alimentadores quedó sin validar por dos con 18,8 y 55,2 kW en su cabecera, sin fijas, frente a varios MVA instalados).
- RF-72: (regla del usuario del 2026-10-15 y orden del 19-11; amplía RF-66) CUANDO calibra un alimentador con central en
  su tramo, solo o en el proyecto, EL SISTEMA pondrá también sus bancos existentes a su máxima capacidad antes de medir,
  fuera de la etapa de la central, y dirá en el informe los que cambió.
- RF-73: (orden del usuario del 20-11; enmienda RF-69 y amplía RF-71; la parada la enmienda 039:RF-25 el 21-11: la fija
  imposible se diagnostica, 039:RF-24, y se libera sin parar el alimentador) ANTES del primer flujo y de cambiar ningún
  transformador, EL SISTEMA comprobará la plausibilidad de cada fija con cliente: (a) su cliente mide más que la
  cabecera de su alimentador en algún registro del mes con la cabecera > 0; (b) pide más de 4 veces los kVA de su grupo
  en la fuente (RF-75) cuando la media de su mes sí cabe en ellos; (c) las fijas pasan del 90 % de la cabecera y dejan a
  las escaladas un factor inicial menor que 0,05 (la fija con cliente que más pesa). SI alguna falla, ENTONCES EL
  SISTEMA dará la fija por a revisar (`FIJA_A_REVISAR`) con su evidencia, no ejecutará flujos ni grabará el reparto de
  ese alimentador —RF-69 no se aplica y queda la calibración anterior— y seguirá con los demás del proyecto. SI la media
  del mes no cabe en los kVA del grupo, el dudoso es el kVA de la fuente: se anota (`KVA_FUENTE_INCOHERENTE`, 020:RF-64)
  sin parar. Las fijas sin cliente (cambios manuales, demandas medidas de la SED) no se ponen en duda. Una distribuidora
  real grabó 70 SED casi en cero (factor 0,0008) por una fija inflada por el FM de su medidor.
- RF-74: (orden del usuario del 20-11; amplía RF-43 y RF-44) Las SED «<fija>-n» del mismo alimentador (y, si la fuente
  trae su energía, con 0 kWh) son de la instalación del cliente: EL SISTEMA repartirá la P y la Q de la fija en el grupo
  por kVA y no las escalará aparte, y su kVA contará para la carga del cliente (RF-59). Antes cada hermana se escalaba y
  el grupo cargaba de más.
- RF-75: (orden del usuario del 20-11; amplía RF-68) EL SISTEMA dirá en cada SED del informe de la calibración, además de
  `kva` y `kva_de`, `kva_fuente` (DGS o TXT, sin las variaciones de DIgSILENT) y `kva_grupo` (la SED y sus hermanas
  «<sed>-n» en la fuente). Con `SED_NTP_` encendida el informe decía 3 150 kVA y ocultaba los 100 kVA de la fuente.
- RF-76: SI una SED escalada tiene su barra sin tensión por la red (`ElmTerm.IsEnergized` a 0 tras un cálculo: una
  maniobra abierta la deja sin camino a la fuente), ENTONCES EL SISTEMA la dejará en 0 kW y fuera del reparto, como una
  escalada sin potencia instalada (RF-45), y lo dirá en el informe (`escaladas_sin_servicio`) y en un aviso; las fijas
  no cambian. (26-11, SM116_SM117 desde VNR-GIS: SE42162, de 160 kVA, cuelga del tramo 313492 con su seccionador
  abierto; VNR-GIS le pone 136 kW nominales, no los consumía y la validación física invalidaba la calibración; desde
  TXT y MDB trae 0 kW.)
- RF-77: (usuario, 2026-11-27: «avanza con lo que no necesita DIgSILENT», PN106) CUANDO la media medida de
  la cabecera de un alimentador supere el 60 % del kVA instalado de sus SED (el de la fuente si se conoce), EL SISTEMA
  lo dirá en el informe de la calibración: falta carga en la red convertida o el medidor incluye otra red; no parará.
  (PN106: 2 410 kW de media con 3 725 kVA, el 65 %; sus vecinos, del 25 al 33 %.)

- RF-78: (Pisco(1), Nasca(1) e Ica(1), 2026-12-10) SI el proyecto ya tiene «Sin proyecto», ENTONCES EL SISTEMA lo
  usará tal cual para «Con proyecto» y las cargas nuevas sin exigir el «Caso base» verificado (RF-17), que solo
  protege la creación de «Sin proyecto» desde él. Así el conversor se adecua a cualquier proyecto de DIgSILENT, no
  solo a los convertidos desde un TXT: una copia hecha a mano, ya calibrada y sin conversión con que comparar su
  GPS, sigue el flujo. (Usuario: «no necesariamente debe ser proyecto de TXT… el conversor debe adecuarse sin
  discriminación».)
- RF-79: (Pisco, 2026-12-11) CUANDO se recalibre un proyecto que ya existe en DIgSILENT (`--proyecto`, «Escanear y
  recalibrar»), EL SISTEMA no verificará su «Caso base» contra el DGS de la última conversión del espacio, lo calibrará con
  la red que tiene en DIgSILENT (solo demandas, 101:RF-21), no le llevará la red del archivo por diferencias ni limitará
  la recalibración a los alimentadores que cambiaron (la huella de 028:RF-47 dice cuáles ya están al día) y lo dirá en
  un aviso. (El de Pisco, importado del TXT de
  agosto, quedaba sin calibrar por «gps_barras» frente al DGS de octubre. Usuario: «sin necesidad de exigir procedencia o
  igual a los archivos de entrada TXT, MDB y VNR-GIS».) También la cadena de `tools/sistema_web.py` con la marca de
  recalibración: Nasca (2026-12-11) pedía la verificación, que fallaba sin los DGS del espacio («Faltan: CO101.dgs…»), y
  Pisco la hacía en cada orden con un «sin verificar» falso.

## Requisitos que esta spec cambia

| Requisito | Antes | Ahora |
| --- | --- | --- |
| 011:RF-3 | «Caso base» es la red tal como vino | Es la red física verificada, con las correcciones del operador hechas antes de la copia; después no se toca (RF-1, RF-14, RF-19) |
| 014, contexto | El operador hace sus cambios en «Sin proyecto», grabados en la variación que estuviera grabando | Las correcciones para aceptar el modelo van al «Caso base» antes de la copia; después, en «Sin proyecto», directas en la red y sin variaciones (RF-14, RF-27) |
| Aceptación de un proyecto existente | Solo el flujo; sin GPS, conectividad ni diagrama; se vincula pendiente de convergencia | Todas las comprobaciones de RF-2 a RF-8 (RF-1, RF-10) |
| Vínculo tras el ajuste | El ajuste promueve el vínculo a verificado | El vínculo solo lo verifica la aceptación del «Caso base» (RF-22) |
| 006:RF-10, RF-24 | Las SED repartidas reciben P y Q proporcionales a su kVA; sin kVA no se ajusta | P base proporcional a su kVA y un mismo factor de escala de DIgSILENT; sin kVA, en cero con aviso (RF-44, RF-45; el 2026-10-14 se cambió a la P del archivo y el 2026-10-15 se volvió al kVA) |
| 006:RF-16 | Un remedio activa las cargas dependientes de la tensión; al terminar se restituyen todos | Las cargas son PQ: ese ajuste no se usa (RF-42); en «Sin» y «Con proyecto», casos del sistema, se conservan si la calibración cuadra (RF-46) |
| 014:RF-5 | Si faltan los tres casos, el ajuste los prepara desde el caso activo | Solo se preparan desde un «Caso base» verificado; si no lo está, no se calibra (RF-16, RF-17) |
| 006:RF-19 | El ajuste graba las demandas en una variación nueva, y también en el escenario | En el escenario de operación de «Sin proyecto», sin variación de ajuste (RF-26) |
| 011:RF-7 | «Sin proyecto» activa la variación del ajuste | No hay variación del ajuste: la calibración está en su escenario (RF-26) |
| 015:RF-44 | La Q de las escaladas, la del archivo | La de su P base con el factor del perfil o, sin él, el de la máxima de cabecera; las fijas siguen con su EA/ERI (RF-53 a RF-55) |
| 006:RF-42, RF-44 | Las fijas se comprueban con su P/Q escrita; las pérdidas, con lo consumido | Las fijas y las escaladas también tienen que consumir en el flujo lo escrito; si no, la calibración no es válida (RF-47 a RF-52) |

## Requisitos no funcionales

- Universal (P13): las comprobaciones comparan con el archivo original de cualquier fuente
  (TXT, MDB, VNR-GIS); ningún nombre de alimentador, SED ni CRS de una empresa como valor
  fijo.
- Escala: la verificación recorre cada alimentador una vez; ninguna comprobación recorre la
  red entera por alimentador.
- Nada se borra ni se corrige solo: la verificación lee y compara, salvo el grupo de
  conexión y la tensión de baja de los transformadores de SED, que corrige (RF-34).

## Casos límite

- Proyecto existente adoptado sin manifiesto de geografía (CA191 del 2026-10-13): no se
  puede verificar el GPS y no queda verificado (RF-1, RF-10).
- Transformador con su tipo cambiado a mano en el «Caso base»: aviso, no bloqueo (RF-11).
- Fuente sin coordenadas en parte de la red (RF-12).
- Un transformador de 380 V importado con un tipo de 220 V, o con otro grupo de conexión:
  se corrige con el valor del archivo original y se informa; no bloquea (RF-34, RF-35).
- Un tipo de transformador compartido por SED de 220 V y de 380 V: se corrigen solo las
  que lo necesitan (RF-36).
- El «Caso base» converge pero la calibración no (RF-24).
- CA191 (2026-10-14): su «Caso base» no convergía con las cargas del archivo. Al importar
  se reduce la demanda hasta que converja (RF-38); al verificar el proyecto ya importado no
  se corre el flujo (RF-39), y «Sin proyecto» calibra con su propio escenario.
- Lote con un alimentador sin verificar (RF-15).
- Calibrar sin que existan los casos y con el «Caso base» sin verificar: no se crea
  «Sin proyecto» ni se calibra (RF-17).
- El operador cambia el «Caso base» después de crear «Sin proyecto»: aviso con lo
  cambiado (RF-30).
- El operador cambia el tipo de un transformador en «Sin proyecto»: se graba en la red,
  sin variación; lo ven los tres casos, y se avisa de que la red ya no es la verificada
  (RF-27, RF-30).
- El operador abre un interruptor en «Sin proyecto»: queda en su escenario y el «Caso
  base» no cambia.
- Proyectos de antes de esta spec (CA191, `Ajuste_CA191_20261013_203247_3` con cuatro
  transformadores): sus variaciones no se tocan (014:RF-3); si alguna está activa en el
  «Caso base», se avisa (RF-31).
- Proyecto con el vínculo `IDENTIDAD_VERIFICADA_PENDIENTE_CONVERGENCIA` de antes de esta
  spec: hay que volver a verificarlo (RF-13, RF-14).

## Fuera de alcance

- Corregir el modelo de forma automática: lo corrige el operador en DIgSILENT. Desde el
  2026-10-16, los transformadores de las SED fijas sobrecargadas se cambian desde la web
  con la confirmación del operador (spec 020).
- La verificación de convergencia de la pestaña (008:RF-18), que mide lo que esté activo y
  sigue igual.
- Las cargas nuevas de «Con proyecto» (specs 007 y 014).

## Criterios de finalización

- Cada RF citado por al menos una prueba (`grep -rnoE "015:RF-[0-9]+" tests`).
- Suite en verde con los datos reales (variables `CSG_*`).
- Prueba en DIgSILENT con CA191: la verificación del «Caso base» lista lo que falla;
  corregido en DIgSILENT, pasa; la calibración en «Sin proyecto» solo cambia cargas.

## Dudas resueltas

1. Si el «Caso base» no converge con las cargas del archivo original, no se bloquea: se
   modifica la carga hasta que converja (usuario, 2026-10-14, que cambió su primera
   respuesta: «nada iba a bloquear el flujo»; RF-38 a RF-40). Bloquean solo las
   comprobaciones físicas de RF-2 a RF-6.
2. Se verifica en el «Caso base» todo lo que antes se comprobaba al calibrar en
   «Sin proyecto» (usuario, 2026-10-14; RF-2 a RF-8, RF-21).
3. El modelo físico se corrige en el «Caso base», en DIgSILENT, antes de la copia
   (usuario, 2026-10-14; RF-14).
4. Orden fijo: el «Caso base» terminado, corregido y convergente; después la copia a
   «Sin proyecto»; después la calibración, solo de la demanda (usuario, 2026-10-14;
   RF-16 a RF-20).
5. Una vez hecha la copia, la aplicación no vuelve a tocar el «Caso base»: son casos
   distintos, con escenarios distintos. Las modificaciones manuales se hacen en
   «Sin proyecto» y se graban directamente en la red, sin crear variaciones; la
   calibración solo cambia cargas (usuario, 2026-10-14; RF-19, RF-26, RF-27). Se le
   explicó que un cambio físico grabado así se ve también desde el «Caso base»
   (manual de PowerFactory 2024, cap. 15), y lo mantuvo.
6. Las variaciones solo nacen en «Con proyecto», creado antes como copia de
   «Sin proyecto» con su escenario: una por carga nueva, en cada inserción, de una carga
   o en bloque (usuario, 2026-10-14; RF-28, RF-29).
7. Tolerancia del GPS: la de la spec 010, 1e-7 grados para barras y líneas (usuario,
   2026-10-14; RF-2, RF-3).
8. Al importar el DGS se verifican el grupo de conexión y la tensión de baja de los
   transformadores de SED; no tienen que ver con las cargas. Si faltan o difieren del
   archivo original no se bloquea: se corrigen, y ningún flujo queda bloqueado por el
   grupo de una SED (usuario, 2026-10-14; RF-32 a RF-36). Los niveles se toman del
   archivo original, no se fijan en el código (P13).
9. La marca fija o escalable no la guarda el escenario (T1). Se escribe igual: el «Caso
   base» conserva su demanda porque en él no se calibra ni se escala nada (usuario,
   2026-10-14; RF-19, RF-37).
10. La convergencia se prueba solo al importar el DGS; antes, el oráculo ya debe converger
    con las cargas del archivo original (MDB, TXT o VNR-GIS) (usuario, 2026-10-14; RF-8,
    RF-39, RF-41).
11. Las cargas son PQ, no dependen de la tensión. Las fijas reciben su P y Q; las escaladas
    conservan las suyas y suben con el factor de escala de DIgSILENT (normalmente 1) hasta
    cuadrar con la máxima (usuario, 2026-10-14; RF-42 a RF-45).
12. «Sin proyecto» tiene que quedar convergiendo: los ajustes del flujo que necesitó la
    calibración se quedan en él y en «Con proyecto» (usuario, 2026-10-14; RF-46).
13. La validación es física, en DIgSILENT: las fijas tienen que estar cargadas en sus SED
    y, con las escaladas, sumar a la cabecera de «Sin proyecto» con lo que consumen en el
    flujo, no con lo escrito (usuario, 2026-10-15; RF-47 a RF-52). Motivo, medido en
    DIgSILENT con CA191 ese día: con la adaptación automática del modelo (`iopt_lev`) que
    dejó RF-46, cada carga consumía lo escrito por u²; las 9 fijas escribían 3677 kW y
    consumían 2686 kW (SE20701, 1582 kW escritos, 984 kW a 0,788 pu), y la validación decía
    «válido» porque solo releía lo escrito. Sin ese ajuste, «Sin proyecto» no converge.
14. Factor de potencia: las fijas, el de su EA y ERI de la tabla cruzada; las escaladas,
    0,98 (usuario, 2026-10-15, que corrigió un primer «todas a 0,98»; RF-53 a RF-58). El
    0,98 va en el perfil de empresa (P13), no en el código. Medido ese día en una copia de
    CA191 con cargas PQ: tal cual no converge; con todas a 0,98 converge a 6002 kW
    (+0,04 %), aún con 0,73 pu en SE20701.
15. Las escaladas se reparten según la potencia instalada de cada SED (usuario, 2026-10-15;
    RF-44, RF-45), no según su demanda del archivo, que dejaba sin carga 98 de las 160
    escaladas de CA191. En la misma copia, por kVA y con 0,98 convergía a 6029 kW con
    menos pérdidas (770 kW frente a 827) y mejor tensión mínima (0,749 frente a 0,733 pu).
16. Los bancos del proyecto que se analiza ya están instalados y valen tal cual; no se
    extrae nada de otro alimentador ni de otro proyecto (usuario, 2026-10-15; RF-60,
    RF-61). En CA191 son tres de 300 kvar en 10 kV, dos en la barra «Terminal» (que parte
    el tramo SEC_1091_1082263) y uno en «Terminal(1)». El cliente que pide más que su
    transformador se avisa (RF-59): en CA191, SE20859 (496 %) y SE21082 (201 %).
17. Los clientes fijos con factor de potencia por debajo de 0,98 se suponen compensados por
    sus propios bancos hasta 0,98, y el informe lo dice (usuario, 2026-10-15; RF-62 a
    RF-64). Medido ese día en una copia de CA191: con las fijas en su EA/ERI la cabecera da
    3036 kvar frente a 302 medidos; con las nueve a 0,98, 1537 kvar; para llegar a 302 harían
    falta 0,994 capacitivo. El 0,98 va en el perfil de empresa (P13).

## Para el plan

- Qué atributos de la carga guarda el escenario de operación (potencia, escala, fuera de
  servicio, `i_scale`). Lo que no guarde, escrito sin variación, cambiaría también el
  «Caso base» y rompería RF-19: el plan tiene que decir qué se hace con él.
- Cómo se distingue en RF-30 un cambio del operador de uno de la propia aplicación.
- El cuadre se mide hoy con el escenario apagado y la variación activa; sin variación,
  se mide con el escenario de «Sin proyecto» activo.
