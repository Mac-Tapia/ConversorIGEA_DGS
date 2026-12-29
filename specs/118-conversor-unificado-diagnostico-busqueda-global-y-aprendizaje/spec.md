# Spec 118 — Conversor unificado: diagnóstico que decide, búsqueda global de obras, aprendizaje de lo medido y tiempo por etapa

Estado: aprobada · Fecha: 2026-12-15 · Origen: órdenes del usuario del 2026-12-15 (Chincha)

## Contexto y objetivo

El usuario, 2026-12-15: «el conversor debe ser super rápido, muy eficaz, muy eficiente»; «robusto, estable, confiable»;
«adaptable, modular, flexible, optimizador del tiempo de ejecución: si hacemos una empresa total, un análisis de un área
completa, cómo demoraría si en un par de alimentadores se está demorando»; «con todas las herramientas que tenemos, si
las sincronizas, las unes, las integras, las coordinas o cooperan, debería ser súper poderoso»; «debe adaptarse de
acuerdo al diagnóstico a los problemas que surgen en cada caso, lo que le corresponde»; «el motor abierto debería tener
el mismo poder que DIgSILENT o más»; «si falta algo, ve a la web, GitHub, artículos científicos aplicativos, y su
solución robusta complementa».

Lo que se midió el 2026-12-15:

- **La escalera es el cuello de botella.** Sube escalón por escalón y alimentador por alimentador, y cuando el oráculo no
  puede, DIgSILENT mide variantes una a una (unos 10 minutos cada una con su alcance). En Chincha, tres alimentadores
  llevaron horas.
- **El oráculo y DIgSILENT no juzgan igual.** De 842 variantes medidas en DIgSILENT en esta máquina, el oráculo acertó
  545 (65 %): 262 falsos factibles y 35 falsos no factibles. Por versión: 63 % (sin versión), 17 % (09-12.2), 77 %
  (09-12.5) y 92 % (13-12.2, 12 variantes). En la versión 09-12.5, 39 de sus 64 falsos factibles los rechazó DIgSILENT
  por sus **sorteos**; la tensión que ve el oráculo es entre +0,006 y +0,03 p.u. más alta que la de DIgSILENT según la
  clase de obra.
- **Una carga que no se queda se leía como red existente.** En Chincha, la carga nueva de TM105 (cuya escalera guardada
  terminó en la SET nueva) seguía activa en «Con proyecto» y el oráculo la contaba como demanda existente: «no converge
  ni sin las cargas nuevas», y DIgSILENT tuvo que medir variante a variante.
- **Lo que existe no se usa.** El inventario del 2026-12-15 halló instalados y fuera del flujo: pymoo y la optimización
  no lineal de la 048 (solo en pruebas comparativas), HiGHS y Pyomo, el lote de power-grid-model, el pronóstico y la
  tasa de cabecera (no llegan a la calibración del existente, que usa una tasa manual) y lo medido en DIgSILENT (no
  vuelve al oráculo). Y hay duplicados: tres oráculos, tres redes en pandapower, dos calibraciones, dos optimizadores
  evolutivos y seis módulos de pronóstico.
- **La investigación del 2026-12-15** (código abierto 2022–2026 con licencia compatible): power-grid-model (lote y
  estimación de estado asimétrica), OpenDSS AllocateLoads (reparto por SED con la cabecera), pymoo (NSGA-II/III con
  reparación), HiGHS y PowerModelsDistribution (cota exacta), Nixtla y MAPIE (pronóstico con cuantiles conformes),
  `scipy.stats.qmc` (Sobol e hipercubo latino) y el banco de casos límite PFΔ.

El objetivo: el diagnóstico de cada alimentador decide qué obras se buscan; una sola búsqueda elige en bloque las obras
de todo el sistema con el oráculo como aptitud; DIgSILENT solo confirma la élite; lo que mide vuelve al oráculo; y cada
etapa tiene su tiempo medido. Vale para cualquier red, sistema o empresa (constitución P13) y para los dos flujos de la
004 (RF-158): proyecto existente y proyecto nuevo.

## Usuarios / actores

Ingeniero de planeamiento de cualquier distribuidora, desde la web o la consola; el revisor que coteja el oráculo con
DIgSILENT.

## Historias de usuario

- Como ingeniero, quiero que el análisis de un sistema entero tarde minutos y no horas, para poder hacer una empresa
  completa.
- Como ingeniero, quiero que cada alimentador reciba las obras que corresponden a su problema, no todas en el mismo
  orden.
- Como revisor, quiero que el oráculo diga lo mismo que DIgSILENT, y saber cuánto coinciden hoy.

## Requisitos (EARS)

### Lo medido corrige al oráculo

- RF-1: EL SISTEMA medirá la concordancia del oráculo con DIgSILENT por versión del oráculo y por motivo de rechazo, con
  las variantes medidas en la máquina, y la dirá en el registro y en la puerta (082:RF-18).
- RF-2: EL SISTEMA juzgará los sorteos en el oráculo con el mismo criterio que DIgSILENT: la misma fracción mínima de
  sorteos que cumplen, la misma demanda de cada sorteo y las mismas barras.
- RF-3: EL SISTEMA aprenderá de las variantes medidas el sesgo de la tensión mínima del oráculo frente a DIgSILENT por
  clase de obra, y lo restará antes de juzgar «factible», con un margen que cubra el 95 % de lo medido.
- RF-4: EL SISTEMA validará esa corrección dejando fuera cada sistema medido (validación por grupos), y solo la usará
  si la concordancia validada sube frente a la del oráculo sin corregir.
- RF-5: CUANDO DIgSILENT no confirme la elegida del oráculo, EL SISTEMA guardará su medida como variante medida y la
  usará en la siguiente elección, sin medir otras variantes una a una.

### Diagnóstico que decide

- RF-6: ANTES de buscar obras, EL SISTEMA diagnosticará cada alimentador con el flujo del oráculo en una de estas
  clases: no converge; tensión baja con reactivo alto; tensión baja por caída en la troncal; sobrecarga de un tramo;
  sobrecarga de una SED; sin margen con un vecino holgado; carga nueva lejos de la red; sin problema.
- RF-7: EL SISTEMA buscará para cada alimentador solo las obras que corresponden a su diagnóstico (bancos para el
  reactivo; sección o terna en los tramos de mayor caída; terna o sección en el tramo sobrecargado; transformador de la
  ficha en la SED sobrecargada; transferencia en un punto de maniobra con el vecino holgado; troncal nueva desde su
  celda y, como último recurso, la SET nueva para la carga lejana).
- RF-8: CUANDO el diagnóstico sea «no converge», EL SISTEMA aplicará primero la revisión física (087:RF-89) y apartará las
  cargas nuevas que no se quedan en esa conexión antes de culpar a otra.
- RF-9: CUANDO la escalera guardada de un alimentador no haya cumplido (va al alimentador nuevo o a la SET nueva), EL
  SISTEMA apartará sus cargas nuevas de la lectura de «Con proyecto» del oráculo y de la escalera de los demás desde el
  principio del trabajo.

### Búsqueda global en bloque

- RF-10: EL SISTEMA elegirá en una sola búsqueda las obras de todos los alimentadores del sistema que las necesitan, con
  un algoritmo genético multiobjetivo (costo anual, pérdidas y tensión) y el oráculo como aptitud.
- RF-11: EL SISTEMA reparará cada individuo que viole una regla de las obras (una sección y una terna en el mismo tramo,
  una transferencia fuera de un punto de maniobra) en lugar de descartarlo.
- RF-12: EL SISTEMA evaluará cada generación en lote, sin reconstruir la red por individuo.
- RF-13: EL SISTEMA dará la elegida como hoy: alternativas ordenadas, la más barata que cumple hoy y la definitiva al
  horizonte del PIDE, con su costo (042), para que el operador vea lo mismo.
- RF-14: DONDE el problema de un alimentador se pueda escribir como programa entero mixto (bancos y transferencias),
  EL SISTEMA calculará su cota con HiGHS y dirá si la elegida está a más del 5 % de ella.
- RF-15: MIENTRAS la concordancia validada del oráculo (RF-4) sea menor que el 95 %, EL SISTEMA seguirá con la escalera
  de hoy y la búsqueda global correrá en sombra, comparando sus elegidas con las de la escalera.

### DIgSILENT solo confirma

- RF-16: EL SISTEMA llevará a DIgSILENT solo la elegida de cada alimentador y una confirmación conjunta del sistema.

### Sorteos y crecimiento

- RF-17: EL SISTEMA sorteará la demanda con una secuencia de baja discrepancia (Sobol) en lugar de sorteos aleatorios
  simples, con la misma semilla para el mismo trabajo.
- RF-18: DONDE el proyecto existente se recalibre sin una tasa manual, EL SISTEMA tomará el crecimiento de cada
  alimentador de la proyección (031) o, sin ella, de la tasa medida desde la cabecera (029), y lo dirá en el registro.
- RF-19: EL SISTEMA dará con el crecimiento de cada alimentador su banda del 10 % al 90 %, y los sorteos usarán esa
  banda.

### Tiempo por etapa

- RF-20: EL SISTEMA registrará cuánto tarda cada etapa de «Con proyecto» por alimentador (lectura, oráculo, búsqueda,
  DIgSILENT) y lo dirá al final del trabajo.
- RF-21: SI una etapa pasa del presupuesto de tiempo por alimentador del perfil de la empresa, ENTONCES EL SISTEMA lo
  dirá con la etapa y el alimentador.

### Unificación

- RF-22: EL SISTEMA tendrá un solo punto de entrada por capacidad (oráculo, calibración abierta, pronóstico,
  optimizador evolutivo), con su contrato en `dominio/contratos_modulos.py` (002:RF-62).

- RF-24: (usuario, 2026-12-15: «este motor lo usan todos los módulos: corto plazo, PIDE, largo plazo, PIT, VAD, VNR»)
  EL SISTEMA servirá el oráculo corregido (RF-3), el diagnóstico (RF-6), la búsqueda global (RF-10), los sorteos (RF-17),
  el crecimiento con banda (RF-19) y el tiempo por etapa (RF-20) a «Con proyecto» de corto plazo, al PIDE, al largo plazo,
  al PIT, al VAD y al VNR por el mismo punto de entrada, sin copias propias en cada módulo.
- RF-26: (Chincha, 2026-12-15: el expreso de TM105 desde su celda no convergía ni con 120 ni con 240 mm², porque la rama
  que se lleva tiene unos 8 km de conductor de 0,663 Ω/km hasta el predio de 1,75 MW, y la zona saltaba a la SET nueva)
  SI el alimentador nuevo de una zona no la deja en norma por tensión o por no converger, ENTONCES EL SISTEMA cambiará al
  conductor de la troncal nueva los tramos de línea de la rama trasladada que van del nodo del expreso a cada carga nueva
  de la zona y tienen más resistencia por kilómetro que ese conductor, y medirá otra vez, antes de proponer la SET nueva.
- RF-27: (usuario, 2026-12-15: «en «Con proyecto» opera el alimentador existente más el nuevo; entonces no entiendo
  que no converja»; Chincha: el expreso de TM105 llegaba a la entrada de una rama con carga existente y dejaba las cargas
  nuevas colgando de su conductor viejo; con el motor abierto, la misma troncal de 240 mm² desde la barra hasta las
  cargas nuevas converge y las deja en 0,945 p.u.) EL SISTEMA llevará la troncal nueva desde una celda de la barra de
  la SET hasta las barras de media de las cargas nuevas de la zona, abriendo su derivación de la red existente, y el
  alimentador existente seguirá con su carga de hoy; la rama con carga existente pasa al nuevo solo si así lo pide el
  diagnóstico del existente.
- RF-28: SI el alimentador existente ya está fuera de norma en «Sin proyecto», ENTONCES EL SISTEMA lo corregirá con su
  propia escalera sin las cargas nuevas, y medirá la zona con el existente corregido y la troncal nueva juntos antes de
  proponer la SET nueva.
- RF-25: (usuario, 2026-12-15: «esos módulos trabajan en proyectos existentes de DIgSILENT, en su carpeta según el
  módulo y el tipo de estudio, y sus casos») CUANDO un módulo (corto plazo, PIDE, largo plazo, PIT, VAD o VNR) use el
  motor sobre un proyecto existente, EL SISTEMA leerá y escribirá en la carpeta de DIgSILENT que corresponde a ese
  módulo y a ese tipo de estudio, y en los casos de estudio de ese proyecto, con el flujo de proyecto existente (RF-201
  de la 042: lo hecho por el operador es la base), sin crear copias ni mezclarlo con el flujo de proyecto nuevo.
- RF-29: (usuario, 2026-12-15: «ambos deben calcular en lo mismo, si equilibrado y desbalanceado») EL SISTEMA
  calculará el flujo del motor abierto en el modo del ComLdf del proyecto leído: equilibrado si su `iopt_net` es 0 y
  por fases si es 1; sin ese dato, por fases cuando el grafo trae las letras de sus barras.
- RF-30: (usuario, 2026-12-15: «el oráculo ya le entrega todo resuelto; DIgSILENT solo valida y corre el flujo») CUANDO
  una zona vaya al alimentador nuevo, EL SISTEMA medirá en el oráculo cada forma de la troncal con cada conductor,
  juzgando solo los alimentadores de la zona, y DIgSILENT construirá y confirmará solo las que el oráculo dé por buenas,
  de la más barata a la más cara.
- RF-31: EL SISTEMA leerá el largo de cada rama del grafo leído de DIgSILENT (`km`) igual que el de sus líneas nuevas
  (`largo_km`), para que la sección y la terna se midan en las redes reales.
- RF-32: SI la troncal nueva sola no deja la zona en norma en el oráculo, ENTONCES EL SISTEMA hallará en el oráculo su
  refuerzo (sección con el conductor de la troncal donde lleve más corriente, terna donde no y en el camino a la barra
  más baja, y bancos al final) y DIgSILENT lo construirá con la troncal y solo lo confirmará.
- RF-33: (usuario, TM105 de Chincha, 2026-12-15: «el existente sigue operando en 10 kV; el que va a cambiar es el
  nuevo troncal con su propia celda») DONDE la troncal nueva lleve una tensión de destino, EL SISTEMA la sacará de la
  barra de esa tensión de la SET, o de una barra nueva con su transformador desde la alta si la SET no la tiene, y
  pasará a esa tensión la rama que alimenta (sus barras, sus tramos, la alta de sus SED y lo que crearon en ella las
  cargas nuevas), todo en la variación de la troncal, mientras el alimentador existente sigue en la suya.
- RF-34: (usuario, 2026-12-15: «debe haber una base de datos de todas las obras que puede la escalera, para el
  conversor y no para un sistema, de donde cada vez que se usa un sistema o alimentador saque esos datos y ponga las
  obras según el flujo de la escalera») EL SISTEMA guardará un catálogo único de obras del conversor, fuera de git
  y común a todos los espacios y sistemas de la empresa, con cada obra posible por clase y tensión (bancos por
  módulo, conductores de sección y terna, reguladores, transformadores de SED y de SET, troncal nueva con su tensión,
  migración, transferencia y SET nueva), sus datos eléctricos y su costo unitario con la fuente que lo da.
- RF-35: CUANDO la escalera, el oráculo o la troncal nueva busquen obras para cualquier alimentador o sistema, EL
  SISTEMA las tomará de ese catálogo, filtradas por la tensión y los datos del alimentador, y en el orden de la
  escalera (bancos, sección, terna, transferencia, nivel, regulador, troncal nueva y SET nueva al final).
- RF-36: CUANDO una corrida lea en DIgSILENT o en el libro de costos una obra, un tipo o un costo que el catálogo no
  tiene, EL SISTEMA lo añadirá al catálogo con su origen (proyecto, biblioteca, libro y fecha), como crecen las
  fichas (053), sin borrar ni cambiar lo que ya está.
- RF-37: EL SISTEMA mostrará el catálogo en la web y lo dará como libro Excel, con cada obra, sus datos, su costo,
  su fuente y en qué sistemas y alimentadores se midió en DIgSILENT y con qué resultado (`variantes_medidas.jsonl`).
- Aclaración de RF-34 (usuario, 2026-12-15: «puede usar MongoDB si se puede, u otro»): el catálogo es una base SQLite
  en la carpeta de bases de datos de la raíz de datos; MongoDB pediría un servidor y una dependencia más en cada
  instalación de cada empresa, y el catálogo lo escribe un solo conversor por equipo.
- RF-38: (usuario, 2026-12-15: «intégralo en una sola base de datos: todas las obras que ya se aplicaron en los cuatro
  sistemas») CUANDO la escalera de un alimentador elija una alternativa, EL SISTEMA guardará en el catálogo la obra
  aplicada con su sistema, alimentador, plan completo, inversión, tensión mínima de media, plazo, resultado y huella
  de la red, sin cambiar las de otras corridas.
- RF-39: (usuario, 2026-12-15: «se debe conectar el oráculo para el caso con proyecto para poner las obras») CUANDO el
  oráculo prepare «Con proyecto» de un alimentador, EL SISTEMA pondrá la obra aplicada que cumplió con la misma huella
  sin rehacer la escalera, y, si no la hay, probará primero las que cumplieron en otros sistemas con las mismas clases
  de obra y la misma tensión.
- RF-40: (usuario, 2026-12-15: «extraer todas las obras que hay en Drive a esa base de datos para que la cartera sea
  más amplia») EL SISTEMA añadirá al catálogo, como cartera de antecedentes, cada obra de las carteras del PIDE y de
  los F-305 de los F-300/400 del PIT del corpus regulatorio (sueltos, en zip o en rar), con su clase de obra, costo,
  año, empresa, proceso y origen, una sola vez por libro aunque esté copiado en varias carpetas.
- RF-41: (usuario, 2026-12-15: «cada vez que aparezca una obra nueva debe almacenarse en la base de datos, y eso mismo
  debe servir para entrenar los MADRL») EL SISTEMA exportará del catálogo el conjunto de entrenamiento de los MADRL de
  obras, un ejemplo por obra, con más peso para lo medido en DIgSILENT que para la cartera, y sin nombres de clientes.
- RF-42: (usuario, 2026-12-15: «debes separar lo que es PIDE de PIT») EL SISTEMA guardará cada obra de cartera con su
  entregable y usará solo la del PIDE y las aplicadas por la escalera en el oráculo y el MADRL de distribución, y solo
  la del PIT en los de transmisión.
- RF-43: (usuario, 2026-12-15: «hacer todas las combinaciones según el diagnóstico de caso sin cargas y caso con
  cargas») CUANDO el oráculo prepare «Con proyecto» de un alimentador, EL SISTEMA separará los problemas del
  diagnóstico en los que ya tenía la red sin cargas y los que provocaron las cargas nuevas, por tipo (tensión baja,
  sobrecarga de línea, sobrecarga de transformador).
- RF-44: (usuario, 2026-12-15: «el oráculo debe conectarse a la base de datos, usarla como lo hacía: comenzar con el
  más barato, combinar») EL SISTEMA dará al oráculo todas las combinaciones de obras del catálogo, a la tensión del
  alimentador, que juntas corrigen cada tipo de problema de los dos casos, ordenadas de la más barata a la más cara
  y, a igual costo, primero la que cumplió en otro sistema; la SET nueva solo si ninguna cumple.
- RF-45: (usuario, 2026-12-15: «la base de datos debe ser organizada y estructurada para que sirva en el entrenamiento
  del MADRL según lo que necesite el entorno») EL SISTEMA guardará el catálogo en tablas con los campos y unidades del
  entorno de obras (conductores con kV, r, x e inom; módulo de banco por tensión; costo de cada escalón; cada obra
  aplicada con su acción del contrato de acciones de los agentes y sus elementos de la red) y exportará de ella, para
  Colab, los parámetros del entorno, la distribución inicial de las acciones y un ejemplo por obra.
- RF-46: (usuario, 2026-12-15: «por qué no está en la escalera la migración a 22,9 kV, la transferencia de carga, el
  traslado de carga, nuevos alimentadores, nuevas troncales, el cambio de sección desde el actual al superior, un
  conductor más por fase») EL SISTEMA tendrá en el catálogo, cada una con su nombre, la clase que la construye en
  DIgSILENT, su acción del entorno, lo que corrige y su plazo, todas las obras que pone el conversor: banco, cambio de
  sección al calibre superior al del tramo, un conductor más por fase, transferencia de carga, traslado de carga,
  regulador, cambio del transformador de la SED, migración a 22,9 kV, alimentador nuevo, troncal nueva y SET nueva.
- RF-47: (usuario, 2026-12-15: «el oráculo se debe conectar a la base de datos a través de un solo código; no debe
  haber varios códigos dispersos: eliminarlos o integrarlos») EL SISTEMA obtendrá los conductores, bancos, reguladores,
  costos y combinaciones de obras de la escalera, del oráculo, de la troncal nueva, de la evaluación de conexión y de
  los agentes de obras por una sola función del catálogo, que antes guarda en la base lo que leyó la corrida, y ningún
  otro código armará esas candidatas por su cuenta.

### Universal

- RF-54: (TM102 de Chincha, 2026-12-15: el diagnóstico se tomó de la corrida de la SET nueva ya retirada y la vuelta
  siguiente quitó el expreso que dejaba TM102 en norma) CUANDO «Con proyecto» termine con otro expreso, otra SET nueva o en
  otro trabajo, EL SISTEMA correrá los estudios otra vez en vez de tomar los de la corrida anterior.
- RF-56: (Chincha, 2026-12-15: la orden de dos alimentadores dejó «Cargas nuevas» con 4 de las 18 cargas del sistema)
  CUANDO prepare los casos de parte de los alimentadores de un proyecto, EL SISTEMA conservará en «Cargas nuevas» las
  cargas de los demás que estaban activas en ese caso o en «Con proyecto», una a una y con su flujo, como las propias.
- RF-55: (TM102 de Chincha, 2026-12-15: el oráculo daba por bueno un expreso AA120 que DIgSILENT midió al 125 %,
  porque la carga de las líneas nuevas de la obra nunca se juzgaba) EL SISTEMA juzgará la carga de cada línea nueva
  de la obra en el oráculo (el expreso, el enlace del traslado y la línea de la SET nueva) contra su límite, como la
  de los tramos existentes.
- RF-53: (TM102 de Chincha, 2026-12-15: la carga de 6,9 MW colgaba de un solo circuito de su línea propia, al 120 %, y
  ninguna obra podía reforzarlo) CUANDO reponga en «Con proyecto» o reutilice una carga del bloque con línea propia que
  no lleve su demanda, EL SISTEMA le pondrá, en su variación y con el mismo conductor, los circuitos en paralelo que la
  dejan bajo el límite de carga, y lo dirá en los avisos.
- RF-52: (TM102 de Chincha, 2026-12-15: el expreso desde su celda se rechazaba por barras de CA101 y de otra SET que
  DIgSILENT no mide para TM102) CUANDO el oráculo lea la red, EL SISTEMA le dará las barras de media de todos los
  alimentadores del proyecto, y el oráculo juzgará de cada alimentador solo lo que DIgSILENT mide de él.
- RF-51: (TM102 de Chincha, 2026-12-15: la SET nueva para una carga de 6,9 MW quedó con su línea y el tramo de la carga
  al 110 %, y la escalera la repetía igual) CUANDO construya una SET nueva, EL SISTEMA medirá la carga de sus líneas y de
  los tramos de la rama que pasa a ella y pondrá a cada uno que pase del límite los circuitos en paralelo que lo dejan
  en él, medidos otra vez en DIgSILENT y dichos en los avisos de la obra.
- RF-57: (usuario, 2026-12-16: «en las coordenadas que te dije ahí irá una nueva SET») DONDE el operador dé el punto de la
  SET nueva como fijo, EL SISTEMA la creará y la medirá solo en esas coordenadas, sin acercarla a las cargas ni apartarla
  de la red; las barras que queden fuera de los límites se dirán.
- RF-58: (usuario, 2026-12-16: «se debe dejar como máximo al 80 % de cargabilidad, lo demás debe seguir asumiendo los
  alimentadores de la zona») DONDE el operador dé la carga máxima del transformador de la SET nueva, EL SISTEMA comparará
  con ella la carga medida en DIgSILENT con el caso completo, cargas nuevas incluidas, y, si la supera, dirá cuánto y no dará la obra por cumplida.
- RF-59: DONDE la rama que pasa a la SET nueva se dé como ALIMENTADOR/NODO@BARRA, EL SISTEMA abrirá la entrada del nodo y
  llevará la línea nueva a la barra, que tiene que estar en esa rama. (La SET del 2026-12-16 está a 78 m de una troncal
  cuya rama se abre 3 km antes: hasta el nodo se tendería una línea en paralelo con la que ya hay.)
- RF-60: CUANDO cree una SET nueva o un alimentador expreso, EL SISTEMA pondrá sus alimentadores en la carpeta de
  alimentadores del proyecto y la SET nueva como una subestación propia de la red, en su punto y con su símbolo en el
  diagrama. (Nasca, 2026-12-16: quedaban dentro de la SET existente, los alimentadores sin ningún elemento y la SET sin
  símbolo.)
- RF-61: DONDE la SET nueva no traiga conductor, EL SISTEMA dará a cada línea el del tramo de entrada de su rama, que ya
  llevaba esa carga, y solo si no es una línea trifásica el de la troncal. (NA203, 2026-12-16: 70 mm² al 114 %.)
- RF-62: CUANDO se retire una obra, EL SISTEMA quitará de los diagramas los símbolos que se queden sin su elemento, y
  ninguno que ya estuviera suelto.
- RF-63: MIENTRAS la descripción de la variación de una obra diga que se apartó en un replanteo, EL SISTEMA la conservará
  en el proyecto y no la reactivará en «Con proyecto». (Nasca, 2026-12-16: «replantea las obras considerando la SET»;
  sobraban refuerzos que 042:RF-173 habría vuelto a activar.)
- RF-64: SI la variación de una obra guarda elementos que no son de esa obra, ENTONCES EL SISTEMA lo dirá en el informe
  con la variación y los elementos. (Usuario, 2026-12-16: «cada obra siempre en su variación»; en Nasca, la obra de un
  transformador guardaba el acoplador de otro alimentador y una terna, 319 cargas.)
- RF-65: CUANDO cree una carga nueva con cable, EL SISTEMA terminará el cable en la barra de media de dentro de su SED, con
  el interruptor en ese cubículo, como en las SED del DGS. (Usuario, 2026-12-16: «deben ser iguales las conexiones como lo
  que ya viene del DGS, unido a los cables».)
- RF-66: EL SISTEMA pondrá el símbolo de la SED de una carga nueva al final de su cable o, sin cable, sobre su nodo, y
  llevará allí el que ya esté dibujado aparte.
- RF-67: CUANDO aplique cargas en un proyecto con cargas nuevas ya creadas con un nodo y un acoplador aparte, EL SISTEMA
  las pasará a la conexión de RF-65 en su misma variación, salvo que de ese nodo cuelgue algo más, que lo dirá.
- RF-68: CUANDO actualice la red de un proyecto, EL SISTEMA llevará la cabecera de cada alimentador a la barra de SET del
  archivo en la red base, sin escribir en la variación de otra obra, con la consigna de su fuente en cada caso, y dejará fuera de servicio la fuente que ya no alimente nada.
  (Usuario, 2026-12-16, un alimentador añadido en Pisco: «debe ser igual que el TXT y tiene su fuente».)
- RF-69: CUANDO actualice la red de un proyecto, EL SISTEMA pondrá las barras de esos alimentadores en la red de sus tramos
  y asignará a cada red su diagrama.
- RF-72: CUANDO la evaluación de una obra copie el escenario de operación de un caso, EL SISTEMA guardará antes sus
  cambios, no lo desactivará sin tener la copia y guardará en él lo que restituya al retirar la obra. (Chincha,
  2026-12-16: DIgSILENT no copia un escenario con cambios sin guardar; al probar una transferencia, «Con proyecto» quedó
  con la cabecera abierta y 79 cargas sin servicio.)
- Aclaración de RF-72 (Chincha, 2026-12-17): un escenario sin cambios pendientes ya está guardado; DIgSILENT responde
  entonces lo mismo que en un fallo, y no para el trabajo.
- RF-73: SI «Con proyecto» tiene barras de media sin servicio que «Sin proyecto» no tiene antes de probar ninguna obra,
  ENTONCES EL SISTEMA dirá cuáles y no medirá ninguna obra sobre esa red.
- RF-70: CUANDO adelante las etapas fechadas después de la hora de un caso, EL SISTEMA conservará entre ellas el orden que
  tenían. (Chincha, 2026-12-16: las cargas nuevas quedaron después de las obras que cambian su tensión y «Con proyecto» dejó
  de calcular.)
- RF-71: SI un guion de DIgSILENT se corta con un error inesperado, ENTONCES EL SISTEMA dirá el fichero y la línea donde
  ocurrió.
- RF-50: (usuario, 2026-12-15: «TM105 ya debió cerrar si ya cumple, ¿para qué sigue saliendo que falta?») CUANDO
  el flujo de «Con proyecto» en DIgSILENT deje un alimentador convergido y sin ninguna violación, con obras suyas activas
  en ese caso, y su escalera guardada no terminara en «cumple», EL SISTEMA guardará su escalera como «cumple», con la
  corrida que lo midió, y la orden siguiente no la volverá a evaluar.
- RF-49: (usuario, 2026-12-15: «¿están bien estructurados, limpios, guardados de forma correcta para aprender?»)
  CUANDO exporte la base de obras para el entrenamiento, EL SISTEMA dejará solo las obras que son una acción del
  entorno, una vez cada una, y guardará junto a ellas cuántas no entran por cada motivo (programa sin acción de red, tipo
  que el contrato de acciones aún no tiene, repetida); el paquete de MADRL de Colab llevará esa exportación.
- Aclaración de RF-49: la cartera del PIT (transmisión) no se filtra por acción, porque se exporta aparte (RF-42); una
  base sin ninguna obra no sale en el paquete y el registro lo dice; cada aplicada entra con la tensión nominal de su
  alimentador, tomada del inventario del espacio.
- RF-48: (usuario, 2026-12-15: «usa algoritmos avanzados o genéticos de optimización» y «ahora solo debe trabajar con
  la base de datos el oráculo») EL SISTEMA buscará las obras de «Con proyecto» con la búsqueda global (NSGA-II con
  búsqueda local, RF-10 a RF-13) sobre las familias que pide el diagnóstico de los dos casos (RF-43), con candidatas
  tomadas solo de la base, de la más barata a la más cara, sembrada con la más barata de cada familia y con los
  precedentes que cumplieron (RF-39), y con la SET nueva solo si ninguna otra combinación cumple.
- RF-74: (usuario, 2026-12-17: «cuando hay cambios manuales en físico en DIgSILENT, el conversor solo debe correr los
  flujos; no le interesa si las obras puestas cuestan más o menos, solo ver si están dentro de normativa y punto») DONDE
  «Con proyecto» tenga variaciones puestas a mano por el operador en un alimentador, EL SISTEMA correrá el flujo y dirá
  si el alimentador cumple la norma, sin proponer, costear, cambiar ni retirar ninguna obra suya, salvo que el operador
  pida rehacer las obras, una carga por su nombre o la SET nueva. Lo que está también en «Sin proyecto» es la red de
  partida y no cuenta; lo que aplicó el conversor, tampoco.
- RF-75: SI DIgSILENT no puede leer lo puesto a mano, ENTONCES EL SISTEMA parará el trabajo con su motivo, sin abrir la
  escalera.
- RF-76: CUANDO se midan variantes para la concordancia del oráculo, EL SISTEMA no probará ninguna obra en un alimentador
  con variaciones puestas a mano por el operador y lo dirá (medir pone y borra variaciones en «Con proyecto»).
- RF-77: (usuario, 2026-12-17: «las cargas fijas de la tabla cruzada deben estar cada una en su SED»; cambia 015:RF-74 y
  deja sin efecto 095:RF-9) EL SISTEMA pondrá la demanda medida de cada cliente fijo entera en la SED que le da la tabla
  cruzada, a escala 1, dejará en cero sus SED hermanas «<sed>-n» sin cliente propio y comparará esa demanda con los kVA
  de esa SED, no con los del grupo, para proponer su transformador del catálogo en «Sin proyecto».
- RF-78: (usuario, 2026-12-17: «que haga lo que has hecho con los archivos; estos archivos serán cargados más adelante
  para los demás sistemas») CUANDO el operador dé en «Demandas por SED» de la recalibración un archivo o una carpeta con
  perfiles de medición por SED, EL SISTEMA los guardará por proyecto, en lugar de los anteriores.
- RF-79: DONDE un registro de los perfiles traiga la lectura del medidor sin sus kW, EL SISTEMA los calculará con el
  último factor de esa SED.
- RF-80: CUANDO calibre un alimentador con perfiles, EL SISTEMA pondrá en cada SED medida, por su código, la P y la Q
  medias de la hora de la máxima de su cabecera, fijas a escala 1, y escalará solo las SED sin medición hasta cuadrar
  con esa máxima.
- RF-81: SI una SED medida no tiene registro a esa hora o marca cero, ENTONCES EL SISTEMA pondrá el máximo del mes de la
  máxima y, si ese mes no se midió, el del último mes medido.
- RF-82: SI la medición de una SED no es creíble (tres veces sus kVA, un pico suelto, siempre cero o dos archivos que
  difieren en más del doble), ENTONCES EL SISTEMA la dejará escalada y la nombrará con su motivo.
- RF-83: EL SISTEMA entregará un libro con el valor puesto en cada SED, su alimentador, su fecha, su archivo y su
  cargabilidad, y otro con las que quedan por revisar.
- RF-84: CUANDO cambien las mediciones de alguna SED de un alimentador, EL SISTEMA no lo dará por calibrado aunque su
  máxima de cabecera sea la misma.
- RF-85: (usuario, 2026-12-17: «la potencia instalada de las SED escaladas que se están actualizando debe ser la misma
  de los TXT, sin cambio, para saber la cargabilidad real») EL SISTEMA no propondrá ni pondrá otro transformador en una
  SED con su propia medición, aunque pase del 100 %.
- RF-86: (usuario, 2026-12-17: «hay que revisar las potencias instaladas en las SED del TXT de octubre») EL SISTEMA no
  propondrá ni pondrá otro transformador en una SED escalada: conserva la potencia instalada de su archivo, y su
  sobrecarga se lista. El de catálogo queda para las fijas. Cambia 032:RF-20 y 101:RF-12 en lo que toca a las escaladas.
- RF-87: (usuario, 2026-12-17: «revisa ese PIDE porque no converge, hazlo converger») SI la potencia entra a un regulador
  en automático por su lado de carga, ENTONCES EL SISTEMA dirá al escanear que está conectado al revés.
- RF-88: CUANDO calibre un caso o prepare el de un año con un regulador en servicio y en automático, EL SISTEMA activará el ajuste de tomas del
  flujo si estaba apagado, y lo dirá.
- RF-89: CUANDO reutilice el caso de un año, EL SISTEMA le sumará las variaciones que su caso de origen tenga de más, con
  una hora de estudio en la que sus etapas se apliquen, y dirá cuáles.
- RF-90: (usuario, 2026-12-17: «el caso con carga es copia del con proyecto del anterior, y pasa como copia al con
  proyecto, donde se implementa la obra necesaria; así hasta el horizonte») CUANDO se encadenen los años del PIDE, EL
  SISTEMA partirá en cada «Cargas nuevas» del «Con proyecto» del año anterior y en cada «Con proyecto» de ella.
- RF-91: (usuario, 2026-12-17: «solo obras necesarias sobre lo que ya tiene») EL SISTEMA añadirá obras en «Con proyecto»
- Aclaración de RF-91 (Pisco, 2026-12-17): el alimentador fuera de servicio por no tener medición de cabecera válida (022:RF-112) no sube la escalera ni figura entre los que siguen fuera de norma; se dice aparte, una vez.
- RF-92: (usuario, 2026-12-17: «si se plantea una obra, ya debería cubrir por lo menos 4 años, a no ser que entre una
  carga nueva grande que requiera una obra») CUANDO la escalera elija una obra en los casos de un año del PIDE, EL SISTEMA
  exigirá que aguante los años del periodo de corto plazo que siguen, con el crecimiento de la demanda relativo a ese año
  y sin las cargas nuevas de años posteriores, y la medirá en la máxima proyectada del año, sin sorteos.
  Fundamento: la Norma «Criterios y Metodología de Planificación para la Elaboración del Plan de Inversión en Distribución
  Eléctrica» (prepublicada), Anexo: el diagnóstico es con la máxima demanda de cada año (arts. 7 y 8) y las alternativas
  se plantean en los cortes de los años 04, 08, 12, 16 y 20 (art. 9), cada una para llegar al corte siguiente. Usuario,
  2026-12-17: «el PIDE debe seguir su norma y metodología; no hay otra cosa que hacer».
  de un año solo al alimentador que no cumple la norma, sobre lo existente, sin retirar ni rehacer ninguna obra.
- RF-23: EL SISTEMA aplicará todo lo anterior a cualquier red, sistema o empresa, sin nombres de alimentadores,
  sistemas ni empresas en el código ni en las pruebas.

### Un modelo para varias tareas que se adapta a una red nueva

Pedido por el usuario el 2026-12-18 («sí quiero como módulo del conversor»), que aprobó ese día el umbral de RF-99 y
empezar el examen con los cuatro sistemas que hay. Hoy cada modelo se
entrena por separado y una red nueva empieza sin nada aprendido de las anteriores.

- RF-93: EL SISTEMA tratará cada alimentador calibrado y confirmado en DIgSILENT como una tarea de aprendizaje, con su red,
  sus mediciones y sus resultados.
- RF-94: EL SISTEMA no tomará como tarea una calibración que no cuadre, que no converja o que esté marcada por revisar.
- RF-95: EL SISTEMA predecirá con un solo modelo la tensión de las barras de media, la carga de los tramos, las pérdidas y
  la demanda de las SED sin medición de un alimentador.
- RF-96: CUANDO llegue un alimentador que el modelo no vio, EL SISTEMA lo adaptará con las mediciones de ese alimentador y
  dirá cuántas usó.
- RF-97: EL SISTEMA examinará el modelo en un sistema eléctrico completo que no haya entrado en el entrenamiento ni en la
  elección de sus parámetros, y repetirá el examen apartando cada sistema.
- RF-98: EL SISTEMA comparará en ese examen el modelo con los modelos en uso, con los mismos alimentadores y las mismas
  mediciones, por el error de cada magnitud de RF-95 y por el tiempo de respuesta.
- RF-99: SI el modelo no reduce al menos un 10 % el error medio de los modelos en uso, o lo aumenta en algún sistema apartado, ENTONCES EL SISTEMA no lo
  usará y guardará el motivo.
- RF-100: CUANDO el modelo proponga un resultado que se vaya a escribir en el proyecto, EL SISTEMA lo confirmará antes en
  DIgSILENT.
- RF-101: SI la red nueva queda fuera de lo que el modelo conoce, ENTONCES EL SISTEMA usará el cálculo físico y lo dirá.
- RF-102: EL SISTEMA guardará con cada versión del modelo las tareas con que se entrenó, sus huellas y el resultado de su
  examen, sin nombres de la empresa ni de sus clientes.

- RF-103: CUANDO haya calibraciones de otra empresa, EL SISTEMA repetirá el examen de RF-97 con ellas apartadas.
- RF-106: CUANDO llegue un modelo entrenado fuera de este equipo, EL SISTEMA repetirá aquí su examen con los modelos que
  apartaron cada sistema y con las tareas de este equipo, y decidirá con ese resultado, no con el que trae.
- RF-107: SI un modelo del examen entrenó con algún alimentador del grupo en que se examina, ENTONCES EL SISTEMA rechazará
  la versión entera.
- RF-108: (Colab, 2026-12-19) CUANDO el operador prepare desde el panel cualquier familia que el panel ofrece, EL SISTEMA
  dejará su paquete en Drive.
- RF-109: CUANDO se verifique «Con proyecto» y una obra haya cambiado la tensión de una zona, EL SISTEMA llevará a esa
  tensión, en la etapa de la obra, las barras, los tramos, las SED y los bancos añadidos después en la zona, sin tocar los
  demás casos; SI lo añadido llega a otra fuente, ENTONCES lo dirá sin cambiar nada.
- RF-110: CUANDO un tramo cambiado por una obra se haya partido después, EL SISTEMA dará a cada trozo, en la etapa de la
  obra, su longitud de ahora, el conductor y las ternas de la obra.
- RF-111: CUANDO ponga al día el caso de un año, EL SISTEMA retirará de él las obras elegidas para «Con proyecto» que este
  ya no usa, y conservará las elegidas para ese año; las demás que el año
  tenga de más se quedan y se dicen.
- RF-112: DONDE se pida solo igualar los años, EL SISTEMA pondrá en el «Con proyecto» de cada uno las obras del de hoy sin
  elegir obras nuevas, y devolverá a como estaba el año que deje de converger o de cumplir la norma, diciéndolo.
- RF-113: CUANDO se dé su demanda al caso de un año, exista ya o no, EL SISTEMA partirá de la P, la Q y la escala que tiene
  hoy el caso del proyecto del mismo papel y les aplicará el factor de ese año, sin cambiar la demanda de los casos del
  proyecto. La carga que en el año no cuelgue de ningún alimentador crecerá con el que tiene en «Sin proyecto».
- RF-114: EL SISTEMA tratará como carga nueva solo la que «Sin proyecto» no tiene, la reconocerá aunque DIgSILENT le haya
  cambiado el número del nombre, y no contará como nuevas las SED anteriores que guarde la etapa de su variación.
- RF-115: DONDE se pida solo la demanda de los años, EL SISTEMA la pondrá al día en los casos que ya existen sin tocar
  variaciones, obras, maniobras ni tensiones de fuente, dejará el año 00 como el caso de hoy, y dirá qué alimentadores
  salen de la norma en cada caso y qué más lo separa del de hoy.
- RF-116: CUANDO iguale los años (RF-112), EL SISTEMA dará a los tres casos de cada uno la tensión de las fuentes, las
  maniobras y las variaciones que les falten del caso de hoy del mismo papel, y después su demanda (RF-115). «Cargas nuevas»
  de un año con obras parte del «Con proyecto» de hoy (RF-90) y solo pierde las que este ya no usa. Un alimentador que sale
  de la norma por la tensión o las maniobras de hoy no devuelve el año a como estaba.
- Aclaración de RF-89: el caso reutilizado toma siempre la tensión de las fuentes de su origen, le falten o no variaciones.
- RF-117: CUANDO iguale «Cargas nuevas» de un año posterior al 00, EL SISTEMA le dará todas las obras del «Con proyecto» de
  hoy, tenga ya alguna o ninguna (RF-90); la del año 00 sigue a la «Cargas nuevas» de hoy.
- RF-104: (Ica, 2026-12-18) CUANDO se preparen los casos de una orden cuyos alimentadores no tienen cargas nuevas y el
  sistema sí las tenga, EL SISTEMA renovará «Cargas nuevas» desde «Sin proyecto» con las cargas de los demás.
- RF-105: (amplía RF-70; Pisco, 2026-12-18) SI no quedan fechas libres entre la última etapa anterior a la hora de un caso y
  esa hora, ENTONCES EL SISTEMA adelantará también las anteriores, lo justo, y todas conservarán su orden.

## Fuera de alcance

- Sustituir DIgSILENT: sigue confirmando la élite (spec 117 lleva la paridad estudio por estudio).
- Entrenar modelos en la GPU local: todo entrenamiento va a Colab (113).
- Cambiar los dos flujos de la 004 (RF-158 a RF-163): esta spec los usa.
- Código de terceros copiado en el repositorio: se usan por sus paquetes, con su licencia.
