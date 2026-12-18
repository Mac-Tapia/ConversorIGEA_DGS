# Spec 087 — Selección de obras con el oráculo, métodos probabilísticos y medición de la mejora

Estado: implementada (2026-12-13, noche: RF-106, el que ya cumple no sortea sus variantes, T73; RF-107, el aviso dice por qué no cumple, T74; RF-108, DIgSILENT confirma con la máxima, T75 · 2026-12-13, tarde: RF-105, en el camino del proyecto nuevo (042:RF-192), con su código y sus pruebas, T71; falta T64, T66, T68, T70 y T72 en DIgSILENT) · antes implementada (2026-12-13: RF-101 a RF-104 con su código y sus pruebas, T63, T65, T67 y T69; falta T64, T66, T68 y T70 en DIgSILENT) · antes implementada (2026-12-12, noche: RF-97 a RF-100 con su código y sus pruebas, T57, T59, T60 y T61; falta T58 y T62 en DIgSILENT) · antes implementada (2026-12-09: T41 reabierta, el acuerdo en «factible» no llega al 95 % en ningún sistema con todas sus filas nuevas; RF-89 a RF-91, revisión física en el oráculo y ninguna carga sin dueño, con su código y sus pruebas; falta T51 en DIgSILENT. 2026-12-08: RF-76 a RF-82, «Con proyecto» siempre convergido antes de la escalera, con correcciones físicas, con su código y sus pruebas; falta T46 en DIgSILENT. 2026-12-06: RF-75 y T45, lo medido se guarda tanda por tanda; T41 en DIgSILENT, Pisco 19 de 19; 2026-12-05: RF-74, el oráculo leído sin la obra que la escalera aparta; 2026-12-03: RF-62 a RF-69, la precisión del oráculo, y RF-70 a RF-73, la conjunta que no converge, con su código y sus pruebas. Antes, cumplida el 2026-11-08 por orden del usuario) · Fecha: 2026-11-04 · Origen: petición del usuario tras la corrida de Pisco

## Contexto y objetivo
Pisco (2026-11-04): la evaluación por alimentador (042:RF-24) prueba cada variante en DIgSILENT, a cerca de 1 min cada una, hasta 150 por
alimentador, y elige la primera que cumple. La búsqueda bayesiana, el frente de Pareto y la cadena de Markov de la spec 052 existen, pero ese
camino no los usa; tampoco hay manera de demostrar si una versión mejora a otra. Usuario (2026-11-04): «debes implementar todos los métodos e
integrarlo para su uso y funcionamiento en los siguientes análisis de otro o cualquier sistema […] debe medir en cuánto se mejora con estas
implementaciones: tiempo, recursos, soluciones, cantidad y calidad de obras, cumplimiento de normas, pruebas, normas de diseño».

## Usuarios / actores
Ingeniero de planificación, desde la web o con `tools/sistema_web.py`, para cualquier sistema y empresa. DIgSILENT confirma toda obra.

## Historias de usuario
- H1: Como planificador quiero la obra de menor costo que cumple, en minutos, para cualquier sistema.
- H2: Como planificador quiero saber con qué certeza cumple una obra.
- H3: Como responsable quiero demostrar con datos cuánto mejora una versión frente a otra.

## Requisitos funcionales (EARS)

Oráculo en la evaluación por alimentador
- RF-1: CUANDO la escalera por alimentador evalúa un alimentador, EL SISTEMA calculará con el oráculo todas sus variantes antes de abrir ninguna en DIgSILENT.
- RF-2: EL SISTEMA medirá en DIgSILENT primero las `escalera.confirmar_en_digsilent` variantes (3 si el perfil no lo da) que el oráculo da por cumplidoras, de menor a mayor costo.
- RF-3: SI ninguna de esa tanda cumple en DIgSILENT, ENTONCES EL SISTEMA medirá la tanda siguiente, hasta agotar las variantes.
- RF-4: SI el oráculo no se puede construir o falla, ENTONCES EL SISTEMA medirá las variantes en DIgSILENT como en 042:RF-24, y lo dirá con su motivo.
- RF-5: EL SISTEMA dará al oráculo los mismos tramos sobrecargados que a la escalera (042:RF-43).
- RF-6: EL SISTEMA dejará por variante medida lo que predijo el oráculo y lo que midió DIgSILENT, y mandará DIgSILENT si difieren.

Probabilidad bayesiana de cumplir
- RF-7: EL SISTEMA estimará la probabilidad de cumplimiento de una variante con una posterior Beta sobre los sorteos ya medidos.
- RF-8: CUANDO la posterior deja la probabilidad de alcanzar `escalera.cumplimiento` por debajo de 1 % o por encima de 99 %, EL SISTEMA dejará de sortear esa variante.
- RF-9: EL SISTEMA dirá de cada variante los sorteos usados, la fracción y la probabilidad de que alcance `escalera.cumplimiento`.

Selección
- RF-10: EL SISTEMA buscará con Optuna, para cada alimentador que no cumple, combinaciones de obras fuera de la lista de variantes, y probará primero las que el oráculo da por cumplidoras con menos costo.
- RF-11: EL SISTEMA dará el frente de Pareto de costo anual, pérdidas y tensión mínima de las variantes que cumplen en el oráculo.
- RF-12: EL SISTEMA elegirá, entre las medidas que cumplen en DIgSILENT, la de menor costo anual.
- RF-13: EL SISTEMA calculará las pérdidas de energía de la obra elegida con la cadena de Markov de la curva de cabecera, y dirá el resultado junto a su costo.

Planeamiento por etapas
- RF-14: DADAS las obras elegidas y sus costos, EL SISTEMA dará con un árbol de decisión, para escenarios de demanda baja, media y alta, si conviene construir cada obra ahora o diferirla, con su valor esperado.
- RF-15: EL SISTEMA dará con un proceso de decisión de Markov, resuelto por inducción hacia atrás, el año de construcción de cada obra en el horizonte del perfil.
- RF-16: EL SISTEMA dirá las probabilidades de transición y los escenarios usados en RF-14 y RF-15.
- RF-29: EL SISTEMA medirá con el oráculo cuánto puede crecer la demanda de un alimentador antes de incumplir, sin obra o con la elegida, y lo usará como margen en RF-14 y RF-15.
- RF-30: DONDE `escalera.usar_oraculo` sea falso, EL SISTEMA medirá las variantes como en 042:RF-24, para poder comparar los dos métodos.

Modelo aprendido
- RF-17: EL SISTEMA guardará cada variante medida en DIgSILENT con sus rasgos y su resultado, sin nombres de clientes.
- RF-18: DONDE haya evaluaciones de al menos `escalera.modelo_min_sistemas` sistemas (3 si el perfil no lo da), EL SISTEMA entrenará un clasificador de árboles que prediga si una variante cumple, y lo validará dejando fuera un sistema entero cada vez.
- RF-19: MIENTRAS el clasificador no supere al orden por costo en esa validación, EL SISTEMA no lo usará.
- RF-20: DONDE el clasificador pase RF-19, EL SISTEMA lo usará solo para decidir en qué tanda se mide cada variante: ni descarta una variante ni da una obra por buena sin DIgSILENT.

Medición de la mejora
- RF-21: CUANDO termina un «Con proyecto», EL SISTEMA añadirá a `corridas_obras.jsonl` el sistema, la revisión del código, el método, el tiempo total, el tiempo de oráculo y de DIgSILENT, los flujos, las órdenes y la memoria máxima.
- RF-22: EL SISTEMA añadirá a esa fila los alimentadores resueltos y sin resolver, las obras por clase, los km, la inversión, el costo anual, las pérdidas, la tensión mínima y la carga máxima.
- RF-23: EL SISTEMA añadirá a esa fila, por cada norma de RF-24, cuántas obras la cumplen y cuántas no.
- RF-24: EL SISTEMA comprobará de cada obra aplicada: tensión en los límites del perfil, carga bajo el límite de planeamiento, sección normalizada, banco admitido en valle, ternas con su configuración (084:RF-12 a RF-15), SET en área libre (084:RF-1 a RF-8) y coordenadas (042:RF-36).
- RF-25: DADAS dos versiones o dos métodos sobre el mismo sistema, EL SISTEMA contrastará con la prueba de 081:RF-73 el tiempo y las órdenes fallidas, y dará la diferencia de cada medida de RF-21 a RF-23.
- RF-26: EL SISTEMA dirá que no hay contraste de una medida si tiene menos de 5 corridas por grupo, en vez de declarar una mejora.
- RF-27: DONDE se le dé un informe JUnit de pytest, EL SISTEMA añadirá a la fila las pruebas aprobadas, fallidas y omitidas.

Coste de cada tanda
- RF-28: MIENTRAS dure un trabajo, EL SISTEMA medirá una sola vez los sorteos base de «Sin proyecto» de cada combinación de alimentadores y cargas apartadas. Pisco (2026-11-04): cada orden los repetía, 200 flujos, unos 10 min, antes de probar la primera variante.

Más obras en la escalera (usuario, 2026-11-04: «debe integrar como obra nuevos alimentadores, transferencias de cargas, traslado de cargas, las nuevas celdas, crearlas, pero sí debe estar en módulo PIT de CAPEX; proponer área o zonas para otro nuevo alimentador»)
- RF-31: SI ninguna variante de bancos, sección, terna y regulador cumple en un alimentador, ENTONCES EL SISTEMA probará, en este orden, transferir carga, trasladar carga, un alimentador nuevo y una SET nueva, y se parará en la primera que cumpla en DIgSILENT.
- RF-32: EL SISTEMA propondrá la transferencia con un enlace hacia el alimentador vecino más cercano que conserve margen de tensión y de carga.
- RF-33: EL SISTEMA propondrá el traslado de la rama con la carga nueva hacia otro alimentador, o a otra tensión si el vecino la tiene distinta.
- RF-34: EL SISTEMA propondrá para cada zona que lo necesite un alimentador nuevo, con su punto de salida en la barra de la SET, su trazado y su punto de llegada georreferenciados.
- RF-35: CUANDO una obra necesita una salida nueva en una SET, EL SISTEMA creará su celda en DIgSILENT como parte de la obra.
- RF-36: EL SISTEMA tomará el costo de cada celda y de cada km de alimentador nuevo de los módulos del libro CAPEX de la empresa (hojas de módulos PIT y de nuevos alimentadores), citando la fila usada.
- RF-37: SI el libro no trae ese módulo, ENTONCES EL SISTEMA usará el costo del más parecido y lo marcará por confirmar, como en 042:RF-33.
- RF-38: EL SISTEMA propondrá el área de cada alimentador nuevo: la zona que agrupa sus cargas, con su centro de carga, su demanda presente y a horizonte, sus coordenadas y las barras que pasarían a él.

No insistir en lo que no va a cumplir (usuario, 2026-11-04: «no hacer cálculo en vano, si no hay solución proponer obra más
integral, no insistir en algo que no va a solucionar»):
- RF-39: EL SISTEMA medirá en DIgSILENT, de cada alimentador, solo las variantes que el oráculo da por cumplidoras y una tanda de las más cercanas; sustituye a «hasta agotar las variantes» de RF-3.
- RF-40: SI ninguna de las variantes de RF-39 cumple en DIgSILENT, ENTONCES EL SISTEMA pasará el alimentador a la obra integral (alimentador nuevo o SET nueva, 042:RF-24) sin medir las demás, y dirá cuántas dejó sin medir.

El paso a 22,9 kV no se pierde (usuario, 2026-11-04: «verifica si está considerada la migración de alimentadores 10 kV a
22,9 kV»; la lista del oráculo se armaba sin el escalón de nivel de 042:RF-50):
- RF-41: EL SISTEMA medirá en DIgSILENT las variantes que el oráculo no sabe calcular (el paso a 22,9 kV por celda, por su fuente o con elevador, 042:RF-50 a RF-61) cuando las de RF-39 no cumplan, antes de transferir o trasladar.
- RF-42: EL SISTEMA no dará por buena una variante que deje sin servicio barras de media que lo tenían sin ella, en toda la red y no solo en los alimentadores medidos. Usuario (2026-11-04): «no debe haber separaciones o aislados».
- RF-43: EL SISTEMA guardará a la vez como mucho 64 redes factorizadas del oráculo, las de uso más reciente. Pisco entero (2026-11-04): sin tope, la web llegó a 6 GB y el trabajo cayó con MemoryError.
- RF-44: CUANDO se aplica la obra que eligió la evaluación, EL SISTEMA la aplicará sin volver a preguntar si «Con proyecto» ya cumple sin sorteos. Pisco (2026-11-04): CHI291 se dio por resuelto con su sección elegida y sin aplicarla.

El sistema entero, junto (usuario, 2026-11-04: «¿por qué DIgSILENT corre alimentador por alimentador y no todo el
sistema?»; «sí, implementa»):
- RF-45: CUANDO cada alimentador tiene su obra, EL SISTEMA confirmará en DIgSILENT el sistema entero, con todas las obras y todas las cargas nuevas activas, en un solo flujo por instante: con la máxima, en los sorteos y en valle, y sin barras aisladas (RF-42).
- RF-46: SI la confirmación conjunta no cumple, ENTONCES EL SISTEMA dirá de qué alimentadores son los motivos, con sus barras y tramos.
- RF-47: EL SISTEMA rehará la obra solo de los alimentadores de RF-46, con las cargas nuevas de los demás activas, y confirmará de nuevo, como mucho dos veces.
- RF-48: CUANDO se evalúa la obra del déficit previo (042:RF-64), EL SISTEMA leerá el grafo con la obra de la carga ya aplicada y medirá en DIgSILENT solo lo de RF-39 y RF-41. Pisco (2026-11-04): la de PA297 medía sus 55 variantes una a una.
- RF-49: EL SISTEMA aplicará 063:RF-33 solo a la obra cuyos sorteos lleguen a `escalera.sorteos_decide_no` (90 % si el perfil no lo da); por debajo, el alimentador seguirá con RF-41 y RF-31. Pisco (2026-11-04): CHI291 se daba por resuelto con el 60 % de sus sorteos; el usuario eligió «acotar la regla».
- RF-50: EL SISTEMA no reutilizará (025:RF-73) una evaluación medida con otro código de la escalera ni una con variantes que dieron error. Pisco (2026-11-04): corregido el traslado, se reutilizó el error de CHI291.
- RF-51: EL SISTEMA contará las pérdidas de varios alimentadores con cada carga una sola vez, volverá a leer la red tras borrar una variante que cambia la topología y no elegirá por 063:RF-33 una variante cuya medida dio error. Pisco (2026-11-04): la transferencia de CHI291 a SC215 salía con −37 151 al año y sin sorteos.
- RF-52: EL SISTEMA propondrá la transferencia, por cada vecino con margen, desde la barra de la troncal más cercana a él, entre las que van desde la que sale de límites hasta el final del camino de la carga. Pisco (2026-11-04): con un único nodo fijo, la de 189 m de CHI291 a SC215 dejaba de proponerse.
- RF-53: EL SISTEMA propondrá transferir o trasladar carga solo a un alimentador que opera: con demanda medida en su calibración. Pisco (2026-11-04): SC215 ya no opera y era el único vecino propuesto para CHI291.
- RF-54: EL SISTEMA propondrá un alimentador nuevo para la zona que no llega a `planificacion.set_nueva_desde_kw`, aunque sea la única zona, y dejará pedir la obra integral sin repetir la escalera ya hecha. Pisco (2026-11-04): los 0,66 MW de CHI291 iban a una SET nueva; usuario: «debería ir de frente a planteo de nuevos alimentadores».
- RF-55: CUANDO el oráculo busca dónde poner bancos en un alimentador con cargas nuevas, EL SISTEMA tomará como candidatas todas las barras de media del alimentador que existen sin las cargas nuevas, no solo la barra de cada carga. AL299 (2026-11-06), usuario: «la ubicación óptima de bancos se debe hacer en todo el alimentador AL299 […] usar los algoritmos avanzados»; la búsqueda bayesiana y el NSGA-II solo veían la barra de Cemento Cliente K.
- RF-56: SI las barras candidatas de un alimentador pasan de `escalera.candidatas_banco` (30 si el perfil no lo da), ENTONCES EL SISTEMA se quedará con las que más suben, según el oráculo con un módulo de banco en cada una, la tensión de las barras de sus cargas nuevas (y, a igualdad, las que más bajan las pérdidas), y conservará siempre la barra de banco de cada carga.
- RF-57: EL SISTEMA dirá en el registro del trabajo, por alimentador, cuántas barras de media tuvo, cuántas pasaron a la búsqueda y cuáles fueron.

## Requisitos no funcionales
- RF-58: MIENTRAS el oráculo elige las obras de varios alimentadores, EL SISTEMA dirá en el Registro cuándo empieza
  y cómo acaba cada uno, y el avance de sus variantes y de sus búsquedas por bloques, y atenderá la cancelación entre
  ellos. (2026-11-25: un sistema de 17 alimentadores pasó más de 40 minutos en la selección sin una línea y sin
  poder cancelarse.)
- RF-59: MIENTRAS el oráculo elige las obras de los alimentadores con cargas nuevas, EL SISTEMA hará en DIgSILENT
  los alimentadores sin cargas nuevas y confirmará cada alimentador con cargas en cuanto el oráculo lo elija, sin
  esperar a los demás: el oráculo corre en un hilo aparte (solo CPU) y lo que ambos comparten (el oráculo, para el
  año en que vuelven los problemas) se toma por turno. Si el oráculo falla a mitad, los que falten los mide
  DIgSILENT (RF-4). Usuario (2026-11-25), Pisco: «cuando el oráculo termina le pasa a DIgSILENT; así van avanzando
  casi en paralelo, ya son diferentes motores».
- RF-60: EL SISTEMA confirmará en DIgSILENT cada alimentador de «Con proyecto» con las cargas nuevas de todos los
  alimentadores activas, como las pone el oráculo, para que la confirmación conjunta (RF-45) cumpla a la primera
  cuando varios comparten su SET; y lo mismo el oráculo y la escalera de varios alimentadores a la vez,
  que eligen las obras de corto plazo de «Con proyecto», la factibilidad y las alternativas del PIDE, el
  largo plazo, el PIT y el VAD (lo que se le exige a cada uno sigue siendo de sus cargas). Cambia 025:RF-69. Usuario (2026-11-25), Pisco:
  con las de los demás apartadas el sistema entero no cumplía y hubo que rehacer obras por rondas («sí, aplica»).
- RF-61: ANTES de la confirmación conjunta, EL SISTEMA comprobará en la lectura de DIgSILENT que cada obra aplicada
  y la elegida de cada alimentador resuelto con obra estén activas en «Con proyecto»; SI falta alguna, ENTONCES la
  volverá a aplicar sin evaluar de nuevo sus variantes. Las rondas de RF-47 no retirarán una obra aprobada: buscarán
  lo que falte encima de ella. Y SI una ronda da la misma respuesta que la anterior, ENTONCES no se repetirá y se dirá.
  Pisco (2026-11-25): AL209 quedó sin obra en el proyecto y cada ronda daba lo mismo hasta los decimales; usuario:
  «lo ya hecho y definido debe cerrar: DIgSILENT verifica y corrige; no se debe volver a repetir».
- RF-70: SI la confirmación conjunta no converge (todos los alimentadores salen «no converge»), ENTONCES EL SISTEMA,
  antes de cualquier ronda de RF-47, aislará qué cargas nuevas lo rompen (025:RF-43: cada una sola y el caso sin cada
  una) y dará los mensajes de DIgSILENT del flujo que no convergió. Nasca (2026-12-03): cada alimentador cumplía por
  separado, la conjunta no convergía en ninguno y empezó a rehacer la escalera de los 17, 150 variantes cada uno; una
  sola carga, mal ubicada, lo rompía.
- RF-71: CUANDO RF-70 halla las cargas que lo rompen, EL SISTEMA hará la ronda solo para sus alimentadores; SI una de
  ellas queda fuera de la zona de su alimentador (004:RF-119) o es una ampliación por su nombre (040:RF-14) lejos de su
  cliente, ENTONCES lo dirá con la carga y el motivo, no hará la ronda de ese alimentador y pedirá corregir la carga
  (040:RF-16) en vez de buscar obras.
- RF-72: SI la aplicación de las cargas dejó una carga que sola tampoco converge (025:RF-43), ENTONCES EL SISTEMA
  empezará por ella la escalera de su alimentador y no dará por cumplido «Con proyecto» mientras la confirmación
  conjunta no converja.
- RF-73: EL SISTEMA dejará pedir solo la confirmación conjunta de «Con proyecto», con las obras aprobadas activas y sin
  evaluar de nuevo la escalera de ningún alimentador (RF-61), con las rondas de RF-70 y RF-71; y la orden de un sistema
  entero por la web (`tools/sistema_web.py`) lo pedirá tras volver a aplicar el libro de cargas nuevas.
- RF-74: CUANDO la escalera de un alimentador mida sin las obras de una corrida anterior (098:RF-36), EL SISTEMA leerá el
  grafo del oráculo en ese mismo estado: con esas obras y lo que abrieron o cerraron apartados, con un flujo hecho después
  de apartarlos para que la tensión con que se corrige (098:RF-30, RF-67) sea la de esa red, y con todo devuelto al
  terminar. Pisco (2026-12-03, PA217): leído con `Obra_terna_PA217`, `Obra_terna_PA217_2` y `Obra_seccion_PA217`
  activas, el oráculo daba 0,974 p.u. en la carga nueva SU-443 a cualquier variante y la llamaba factible; DIgSILENT,
  con ellas apartadas, medía de 0,932 a 0,937 y las rechazaba («la carga nueva en … queda a 0,93 p.u.»): 9 de 9 filas
  de esa corrida en desacuerdo, y el acuerdo del sistema en 71 %.
- RF-75: (usuario, 2026-12-06: medir con los proyectos ya calibrados) CUANDO DIgSILENT mida una tanda de variantes de
  «Con proyecto», EL SISTEMA guardará sus filas (RF-17) en ese momento, no al terminar el trabajo: una caída posterior no
  borra lo medido y la retoma no lo repite. Nasca (2026-12-06): la web cayó por falta de memoria en el alimentador 12 de
  14 y, como las filas se escribían al final, se perdió lo medido en los 12.
- Determinismo: con la misma semilla, misma red y mismo perfil, el oráculo, Optuna, Markov y el árbol dan el mismo resultado.
- Universal: nada de este método depende de una empresa, sistema o tensión (constitución 13).
- Escala: nada fijado al número de alimentadores (constitución 2).
- Objetivo a comprobar con T13, no a dar por hecho: el «Con proyecto» de un mismo sistema, en menos de la mitad del tiempo de la escalera, con obras que cumplen igual en DIgSILENT.

## Casos límite
Oráculo con discrepancias sistemáticas (RF-3 y RF-6); alimentador sin curva de cabecera (042:RF-42), que se evalúa sin Markov; variante con 0 sorteos porque no cumple en la máxima; cancelación a mitad, que deja la fila de RF-21 con estado cancelado; una sola corrida (RF-26).

## Fuera de alcance
Decidir una obra sin DIgSILENT. Entrenar el piloto MADRL de la spec 074, que sigue por su cuenta. Sustituir el oráculo físico por un modelo aprendido. Programación no lineal de la spec 048.

## Criterios de finalización
Cada RF citado por una prueba (`grep -rnoE "087:RF-[0-9]+" tests | sort -u`), suite en verde, T13 y T14 hechas en DIgSILENT.

## Dudas abiertas
Ninguna: los umbrales se dan en el perfil y sus valores por defecto se anotan como supuestos (042:RF-39).

## Precisión del oráculo (2026-12-03)
Usuario (2026-12-03): el oráculo tiene que ser tan preciso que entregue la obra ya estudiada y DIgSILENT solo la verifique.
Un diagnóstico de solo lectura del oráculo y del conjunto del modelo de obras, sobre el grafo de Pisco, halló cuatro
fallos. El desequilibrio, juzgar cada alimentador solo con sus cargas y el rendimiento quedan fuera de este bloque.

- RF-62: EL SISTEMA guardará como resultado de cada variante medida (RF-17) si DIgSILENT la dio por factible, no si fue la
  elegida. Pisco (2026-12-03): con dos factibles en una tanda, el modelo aprendía que la que no se eligió no cumplía.
- RF-63: EL SISTEMA no guardará como medida la variante que no se aplicó donde se mide, y guardará cada variante una sola
  vez por evaluación.
- RF-64: EL SISTEMA guardará con cada variante medida si fue la elegida y las clases de los motivos del oráculo y de
  DIgSILENT, sin nombres de barra, de tramo ni de variante.
- RF-65: MIENTRAS el conjunto solo tenga filas con la etiqueta anterior a RF-62, EL SISTEMA no usará el modelo de obras y
  lo dirá en el Registro del trabajo con el número de filas que no cuentan.
- RF-66: EL SISTEMA contará en el flujo del oráculo los bancos de cada nodo una sola vez, como admitancia, con la carga
  bruta del nodo escalada por la demanda y el banco sin escalar. Pisco (2026-12-03): la Q del grafo ya es neta de sus
  bancos (045:RF-3) y el resolvedor los volvía a poner; el sesgo de tensión frente a DIgSILENT era de +0,035 p.u. y
  contados una vez es de +0,022.
- RF-67: CUANDO el oráculo se corrige con la tensión medida en DIgSILENT (098:RF-30), EL SISTEMA tomará la caída de cada
  barra desde la tensión de su propia fuente, en proporción si la caída del oráculo llega a 0,002 p.u. y por diferencia
  si no, sin tope, y sin usar las barras sin tensión en DIgSILENT. Pisco (2026-12-03): con la caída desde 1,0 p.u. y
  fuentes entre 1,013 y 1,047, de 3 327 barras se corregían 487, y 349 de ellas se quedaban en el tope de 3,0.
- RF-68: CUANDO el oráculo se corrige con lo medido (RF-67), EL SISTEMA multiplicará la carga de cada línea por la
  proporción de la caída de su extremo de aguas abajo.
- RF-69: EL SISTEMA dará por variante, en la tabla del oráculo y en los rasgos del modelo de obras, la tensión mínima de
  las barras que juzga el criterio, además de la de todo el sistema.


## «Con proyecto» siempre convergido antes de la escalera (2026-12-08)
Ica (2026-12-08, paso 2): «Con proyecto», con las cargas nuevas de todos los alimentadores activas (RF-60) y la obra
vinculante del operador, no convergía antes de ninguna obra (`converge: false` en los catorce informes de la lectura de la
escalera; el oráculo tampoco convergía). La escalera de IN110 probó 19 variantes en más de dos horas y todas salieron
«no aplicada: … no converge» con el mismo mensaje de DIgSILENT, y lo habría repetido en los 24 alimentadores con cargas.
Usuario (2026-12-08): «no converge» no es una respuesta válida; es un error del conversor que se corrige con cambios
físicos en la red, y los ajustes del flujo no cuentan como corrección; apartar cargas solo sirve para aislar.

- RF-76: ANTES de la escalera de ningún alimentador, EL SISTEMA predirá con el oráculo si «Con proyecto» converge con
  todas las cargas nuevas y, si no, qué cargas no caben (las que solas tampoco convergen; si no hay, las que basta quitar;
  si ninguna basta, las mayores hasta que converja) y por qué: su potencia, la parte de ella que la red admite y el
  elemento que lo impide (la barra más baja y el tramo más cargado con esa parte). El oráculo elige las obras de lo
  demás sin ellas, y lo dice en el Registro en palabras del operador.
- RF-77: CUANDO el oráculo prediga que no converge, o la lectura de la escalera en DIgSILENT halle que «Con proyecto» no
  converge antes de ninguna obra, EL SISTEMA lo confirmará en DIgSILENT: sin las que dio el oráculo y, si aun así no
  converge, aislándolas en DIgSILENT (RF-70 y, si ninguna sola basta, las mayores hasta que converja), con lo que dice su
  flujo. El aislamiento se hace una vez por estado de «Con proyecto» en el trabajo. SI ni sin ninguna carga nueva
  converge, ENTONCES el error es de la red de partida y se dice así.
- RF-78: MIENTRAS haya cargas que no caben, EL SISTEMA subirá primero la escalera de sus alimentadores (de la mayor a la
  menor): esa escalera es la corrección física (bancos, sección, terna, transferencia en un punto de maniobra, cambio de
  nivel o regulador), de la más barata a la más cara entre las que convergen y cumplen, y DIgSILENT la valida con la carga
  activa. Las que no caben de otros alimentadores se apartan solo durante cada medida y aplicación (devueltas al terminar
  y comprobadas con una relectura, diciendo cuál no vuelve), y la escalera de los demás alimentadores mide así sobre un
  «Con proyecto» que converge.
- RF-79: SI la escalera de su alimentador no deja converger y en norma una carga que no cabe, ENTONCES EL SISTEMA la
  mandará a la SET nueva en área libre (042); ninguna queda apartada como resultado.
- RF-80: SI la red de partida no converge ni sin cargas nuevas, o no se halla qué carga lo impide, ENTONCES EL SISTEMA no
  medirá ninguna variante de ese alimentador ni de sus escalones siguientes, dirá lo que leyó DIgSILENT y que hay que
  corregir la red de partida, seguirá con el siguiente alimentador y no guardará ese resultado como terminado.
- RF-81: EL SISTEMA no contará como corrección, en la escalera ni al aplicar su obra, un flujo que converge solo con más
  iteraciones o con el paso automático: la obra vale si la red converge con ella tal cual.
- RF-82: AL terminar las escaleras, EL SISTEMA dirá de cada carga que no cabía qué la impedía (el elemento del oráculo y
  lo que dijo DIgSILENT) y el cambio físico que la corrigió (la obra de su alimentador o la SET nueva), en el Registro y
  en el resultado, antes de la confirmación conjunta (RF-45), que se hace con todas las cargas activas.

## El transformador de la SED, corrección física de la escalera (2026-12-08)
Ica (2026-12-08): la carga nueva de una SED de 50 kVA pedía unos 1 500 kVA y «Con proyecto» no convergía; la escalera no
tenía la obra que cambia el transformador de una SED, así que lo único que quedaba era la SET nueva. Usuario (2026-12-08,
por el coordinador): «no converge = error; se corrige en físico: transformador de SED, sección o terna, regulador, bancos,
transferencia en maniobra, alimentador nuevo, SET nueva». El regulador (042:RF-49, más de 15 km) y la transferencia en un
punto de maniobra (098:RF-21) ya son obras de la escalera con su constructor; faltaba el transformador.

- RF-83: EL SISTEMA tendrá en la escalera de cada alimentador (042) la obra «transformador»: el transformador de una SED
  por el de su ficha (101; 020:RF-6 a RF-12, NTP 370.400 del conversor si el perfil no trae la suya, 020:RF-63), con el
  menor kVA normalizado, y unidades en paralelo si ninguno basta, que deja la SED en el umbral del perfil
  (`calibracion.transformadores_sed.umbral_carga_pct`, 80 %) o por debajo en la máxima.
- RF-84: CUANDO la lectura de la escalera halle una SED del alimentador cuya demanda en «Con proyecto», con todas las
  cargas nuevas, pase de ese umbral y haya crecido con ellas o pase del 100 %, EL SISTEMA propondrá su transformador
  (RF-83) aunque «Con proyecto» no converja (la demanda se lee de las cargas, sin flujo): la primera variante será el cambio
  de esos transformadores solo, y las demás lo llevarán, como el refuerzo de los tramos (042:RF-43), salvo el paso de
  tensión, que ya cambia los de las SED. Una SED sin ficha, sin transformador o con varios no tiene obra y se dice por qué.
- RF-85: EL SISTEMA costeará el cambio de transformador por MVA instalado con la alternativa «cambio_transformador» del
  libro CAPEX, del SICODI vigente (`escalera.costos_osinergmin.codigos`) o del perfil (`escalera.costos_unitarios`), en ese
  orden; sin ninguno, con el MVA del elevador, por confirmar y dicho. Compite por costo en el primer escalón (098:RF-45),
  con los bancos: ninguna carga va a la SET nueva (RF-79) si un cambio de transformador, de sección, una terna, un
  regulador o una transferencia en un punto de maniobra la deja converger y en norma.
- RF-86: AL aplicar la obra en DIgSILENT, EL SISTEMA copiará el `TypTr2` del transformador con la potencia, las pérdidas,
  la corriente de vacío y la tensión de cortocircuito de la ficha (con el nombre de 020:RF-21) y lo asignará con `ntnum`
  igual a sus unidades, en la variación de la obra en «Con proyecto» (nunca en «Sin proyecto», que es de la calibración,
  101), una variación por SED; el informe la describe con la SED, el transformador y los kVA.
- RF-87: EL SISTEMA calculará el cambio de transformador también en el oráculo (su rama con la impedancia y la nominal de
  la ficha) y el oráculo dirá, de cada carga que no cabe (RF-76), el transformador más cargado; SI pasa de su nominal y de
  la carga del tramo más cargado, ENTONCES dirá que el primer remedio es el transformador de esa SED, en el Registro y en
  el resultado (RF-82). DIgSILENT valida la variante con la carga activa, como las demás.
- RF-88: CUANDO el oráculo no converja ni sin las cargas nuevas (RF-80) y DIgSILENT, al comprobar la partida (RF-77), aísle
  las cargas que impiden converger, sean o no de este trabajo, EL SISTEMA leerá otra vez la red para el oráculo sin ellas
  y el oráculo elegirá en su hilo mientras DIgSILENT confirma (RF-59), en vez de medir todas las variantes en DIgSILENT.
  Ica (2026-12-09): la carga de IN112 de una corrida anterior impedía converger; el oráculo la leía activa y las 25
  escaleras se midieron variante a variante en DIgSILENT.

## Revisión física en el oráculo y ninguna carga sin dueño (2026-12-09)
Ica (2026-12-09): «Con proyecto» de un sistema de 30 alimentadores no convergía antes de ninguna obra. El oráculo solo
sabía culpar a cargas nuevas (RF-76); si ni sin ellas convergía, se rendía (RF-80) y la web decía «hay que corregir la
red de partida (transformadores o calibración)», sin que nadie la corrigiera. DIgSILENT halló que lo impedía una carga de
una corrida anterior cuyo alimentador tenía sus obras conservadas (042:RF-153): se apartó solo para medir y nadie la
corrigió. Usuario (2026-12-09): «quién corrige en físico lo que no converge por algún elemento o tipo mal conectado, mal
puesto o de capacidad equivocada; el oráculo debe verlo todo» y «no cabe ninguna carga si existen tantas obras: nada
debe quedar apartado; nuevo alimentador, nueva terna, SET nueva».

- RF-89: CUANDO el oráculo prediga que «Con proyecto» no converge (RF-76), ANTES de culpar a ninguna carga nueva y también
  si ni sin ellas converge (RF-80), EL SISTEMA revisará elemento por elemento la red que lee el oráculo y dirá cada
  hallazgo con su corrección física: un tramo de línea con largo y sin impedancia o sin capacidad (por el tipo del
  catálogo que cubre la capacidad de sus vecinos), un transformador de SED cuya carga existente, sin las cargas nuevas
  del trabajo, pasa de su nominal (por el de su ficha, 020:RF-6 a RF-12), barras con carga sin camino a una fuente (la
  rama abierta que las une a una barra con tensión) y un tramo que une barras de distinta tensión (mal conectado, sin
  obra automática). Un acoplador o un puente sin largo, con z≈0 e inom 0, no es un hallazgo (082:RF-31); el
  transformador que pasa de su nominal por las cargas nuevas es obra de la escalera (RF-84).
- RF-90: CUANDO las correcciones de RF-89 dejen converger al oráculo con todas las cargas nuevas, o hagan converger sin
  ellas una red que sin ellas no convergía, EL SISTEMA las aplicará en «Con proyecto» antes de confirmar la partida
  (RF-77) y de ninguna escalera, como obras de corrección con su variación (como las de la escalera, sin ajustes del
  flujo, RF-81), buscará las cargas que no caben (RF-76) y elegirá las obras sobre la red corregida, y dirá en el
  Registro y en el resultado cada hallazgo, su corrección y si DIgSILENT la confirmó (activa en «Con proyecto» y
  convergida). SI nada físico lo explica, ENTONCES sigue el camino de las cargas (RF-76, RF-77) o el de la red de partida
  (RF-80), con los hallazgos dichos.
- RF-91: CUANDO una carga que impide converger sea de un alimentador que no está en el trabajo (sus obras se conservaron,
  042:RF-153), EL SISTEMA reabrirá la escalera de ese alimentador para ella, la primera (RF-78), desde sus obras, que
  siguen activas como vinculantes (042:RF-154), o la mandará a la SET nueva si ninguna obra basta (RF-79); ninguna queda
  apartada sin dueño, y el Registro y el resultado dicen qué alimentador se reabrió y qué cambio físico la corrigió (RF-82).
- RF-92: CUANDO un alimentador con cargas nuevas quede con tensión bajo el límite en el oráculo, EL SISTEMA probará con
  el oráculo un regulador en cada tramo de su troncal y de los caminos de sus cargas (salvo el de la cabecera), dejará en
  la escalera las ubicaciones que mejor lo dejan (las que cumplen primero, después la tensión mínima más alta) en lugar
  de los sitios fijos, y el regulador así medido competirá por costo aunque el camino no llegue a
  `escalera.regulador_min_km` (042:RF-49 sigue sin el oráculo). Ica (2026-12-09), SM218: camino de 14,8 km, sin
  regulador por 200 m. Usuario: «el oráculo debe aplicar la ubicación óptima de bancos en la troncal y de los
  reguladores de tensión en la troncal».
- RF-93: EL SISTEMA buscará los bancos en las barras trifásicas de la troncal y de los caminos de las cargas que existen
  sin las cargas nuevas (042:RF-128), y comprobará el valle con el banco solo en cada barra: la que no admite ningún
  módulo sale de la búsqueda sin dejar sin bancos a las demás, y la combinación se juzga en el valle entera (073:RF-21).
  Ica (2026-12-09), SM218: el valle con un banco en cada barra de las cargas a la vez no admitía ninguno y la búsqueda
  se quedó sin bancos en sus 30 barras candidatas.
- RF-94: SI ninguna variante cumple en el oráculo, ENTONCES EL SISTEMA dirá qué escalones probó, la más cercana con su
  tensión mínima y que la escalera sigue en DIgSILENT con la transferencia, el cambio de nivel, la obra integral, el
  alimentador nuevo o la SET nueva. Ica (2026-12-09): «SM218: ninguna variante cumple» parecía el final de la escalera.
- RF-95: CUANDO las variantes que DIgSILENT mide en una tanda de los escalones de sección o terna cumplan con la máxima,
  fallen en los sorteos solo por tensión sobre el máximo del perfil y al menos una no lleve bancos, EL SISTEMA dejará de
  medir tandas de conductor en ese alimentador, dirá en el Registro la sobretensión más alta y que hace falta el
  regulador, otro nivel o transferir carga, y seguirá con la transferencia, el nivel y el regulador. Nasca (2026-12-09),
  NA205: doce tandas de terna y sección en el 10-20 % de los sorteos, todas por las cargas nuevas a 1,05-1,12 p.u. en
  los instantes de factor negativo (flujo inverso); un conductor mayor baja la caída y sube la tensión.
- RF-96: (Pisco, 2026-12-12: SE30642 de PA217, con TR_SE30642 y TR_SE30642-2 al 102,5 %, quedaba sin obra con «no se
  sabe cuál cambiar», RF-84) CUANDO una SED sobrecargada tenga varios transformadores iguales en paralelo (misma
  potencia, unidades y tensión), EL SISTEMA propondrá para cada uno la ficha de su parte de la carga y la escalera los
  cambiará todos; con transformadores distintos seguirá sin obra y dirá por qué.
- RF-97: SI el flujo de «Con proyecto» no converge al leer los vecinos de un alimentador (RF-32), ENTONCES EL SISTEMA
  leerá su margen de tensión y de carga en «Sin proyecto», lo dirá, y medirá después cada transferencia o traslado con
  los dos alimentadores (098:RF-25). Ica (2026-12-12): con «Con proyecto» sin converger por la carga de IN112, todos los
  vecinos salían sin margen y ni IN112 ni IN111 tuvieron un traslado que medir; el usuario: «IN111 debe proponer
  traslado de carga a TA225».
- RF-98: CUANDO el oráculo dé un alimentador por cumplido sin obra nueva (RF-10) y «Con proyecto» tenga activas obras de
  corridas anteriores de ese alimentador, EL SISTEMA dirá que cumple con ellas y cuáles son, y las guardará con su
  elección; y SI la lectura de «Con proyecto» no converge y no deja tensiones medidas, dirá que el oráculo no se contrasta
  con DIgSILENT (098:RF-30) y que DIgSILENT confirma cada alimentador. Ica (2026-12-12): «IN111: ya cumple sin obra»
  con Obra_terna_IN111, Obra_terna_IN111_2 y Obra_seccion_IN111_2 activas en «Con proyecto», que el oráculo leyó con la
  red (la troncal con el doble de capacidad y la mitad de impedancia), mientras DIgSILENT medía en «Sin proyecto» 0,869
  p.u. y la troncal al 116 %; el usuario lo tomó por un fallo del oráculo. IC107, SL143 y SM115, con las suyas, igual.
- RF-99: EL SISTEMA tomará la máxima de cada alimentador, para el oráculo y para saber qué vecinos operan (RF-53), de
  su última calibración aplicada en cualquier ejecución del espacio (091:RF-42), y encima la del último ajuste. Ica
  (2026-12-12): el último ajuste solo traía IN112 e IN114, los recalibrados en esa corrida (los demás los saltó su huella,
  028:RF-47), y SM220, SL145, IC106 y TA225 salían «sin demanda medida, no operan»: IC107 no probó pasar un tramo a
  ningún vecino de 22,9 kV; el usuario: «no necesariamente todo el alimentador migra: pasa un tramo a un alimentador de
  22,9 kV cercano».
- RF-100: CUANDO un alimentador tenga una carga nueva que el oráculo dio por «no cabe» (RF-78) y el oráculo juzgue que
  ninguna candidata de un escalón de bancos, sección, terna, regulador o transformador cumple, EL SISTEMA no medirá ese
  escalón en DIgSILENT: lo dirá en el Registro y la escalera seguirá con la transferencia, el cambio de nivel, la obra
  integral, el alimentador nuevo o la SET nueva (042:RF-3). Sin carga que no cabe, se confirman como siempre (RF-39). Ica
  (2026-12-12), IN112 con la RDP Lomas de Carhuas (1,66 MW a 17 km): el oráculo daba sus 87 variantes sin cumplir y
  DIgSILENT pasó 40 minutos midiendo las más cercanas, todas sin converger; el oráculo yerra sobre todo dando por buenas
  obras que DIgSILENT rechaza (243 de los 266 desacuerdos en 637 variantes), casi nunca al revés.
- RF-101: CUANDO el oráculo juzgue que ninguna candidata de un escalón de bancos, sección, terna, regulador o
  transformador cumple, EL SISTEMA no medirá ese escalón en DIgSILENT, haya o no carga que no cabe (amplía RF-100 y acota
  RF-39): lo dirá en el Registro y la escalera seguirá con la transferencia, el cambio de nivel o la SET nueva. El
  escalón donde el oráculo da alguna buena se confirma como siempre, en el orden de lo aprendido de las medidas de los
  demás alimentadores (RF-18 a RF-20). Ica (2026-12-13): SM117 y SM218, con el oráculo dando sus 13 y 89 variantes sin
  cumplir, pasaron una hora cada uno midiendo las «más cercanas» de cada escalón, ninguna buena; el usuario: «el oráculo,
  según el diagnóstico, ve qué obra podría dar una solución; no debería estar probando con obras que no van a dar
  solución».
- RF-102: EL SISTEMA guardará con cada variante medida en DIgSILENT su escalón y el problema de su alimentador, en
  números y sin nombres (el margen de demanda sin obras que da el oráculo y los kW de sus cargas nuevas); CUANDO en al
  menos cinco variantes de un escalón medidas en otros alimentadores con un problema parecido (margen a no más de 0,10 y
  cargas nuevas entre la mitad y el doble), de al menos dos alimentadores, ninguna haya cumplido, EL SISTEMA no medirá ese escalón en DIgSILENT: lo dirá
  en el Registro y la escalera seguirá con el siguiente. Ica (2026-12-13), usuario: «el oráculo debe ser inteligente:
  usar los antecedentes, las obras puestas en problemas similares; no sirve estar comenzando desde cero con obras si ya
  ha solucionado problemas similares… si no da con la obra, pasa a la siguiente, pero se ahorra probar con todas».
  El búfer de esos antecedentes es uno por máquina, para cualquier alimentador, sistema y empresa, y vale igual en la
  actualización de un proyecto existente de DIgSILENT que en uno convertido desde cero (usuario, 2026-12-13: «el
  procedimiento de poner las obras es lo mismo»).
- RF-103: SIN una carga que no cabe, EL SISTEMA aplicará RF-101 solo CUANDO todas las candidatas del escalón queden, en
  las barras que juzga el oráculo, a más de 0,04 p.u. por debajo de la tensión mínima (ninguna de las 825 variantes medidas hasta el 2026-12-13 que DIgSILENT dio por buenas quedaba más lejos en el oráculo); una candidata sin tensión juzgada
  no cuenta como lejana. Si alguna queda más cerca, DIgSILENT medirá una tanda de las más cercanas (RF-39). Ica
  (2026-12-13), SM117: el oráculo dejaba su mejor variante a 0,942 p.u. y se saltaron los bancos y la terna; fue a la SET
  nueva, la confirmación conjunta dio 0,646 p.u. y en la ronda siguiente DIgSILENT dio por buenas los bancos de 2×450 y
  3×450 kvar con terna (0,954 y 0,964 p.u.).
- RF-104: CUANDO la confirmación conjunta no cumpla y un alimentador afectado tenga ya la elección del oráculo, EL
  SISTEMA medirá en su ronda solo las variantes que el oráculo eligió (las que da por buenas y una tanda de las más
  cercanas, RF-39), no todas; el que llegue sin elección (su escalera venía guardada, 042:RF-156) la pide al oráculo para
  él solo antes de medir. Ica (2026-12-13): la ronda de SM218 medía en DIgSILENT sus 150 variantes, una a una, tras dar
  el oráculo sus 89 sin cumplir; y retomada, con su escalera guardada, iba a medir 146.
- RF-105: MIENTRAS «Con proyecto» vaya por el camino del proyecto nuevo, convertido desde cero (042:RF-192), CUANDO el
  oráculo haya juzgado las candidatas de un alimentador o de un escalón, EL SISTEMA pasará a DIgSILENT solo las que el
  oráculo da por buenas (cumplen y tienen su costo anual), en el orden del oráculo, sin la tanda de las más cercanas
  (cambia RF-39, RF-103 y RF-104 en ese camino); CUANDO el oráculo no dé ninguna buena en un escalón de bancos, sección,
  terna, regulador o transformador por debajo de la transferencia, EL SISTEMA no medirá ese escalón en DIgSILENT, esté
  cerca o lejos de la tensión mínima y haya o no carga que no cabe (amplía RF-100 y RF-101), lo dirá en el Registro y la
  escalera seguirá con el siguiente. Sin tabla del oráculo (no juzgó ninguna), DIgSILENT medirá las primeras de la
  tanda, como antes. El proyecto existente y la actualización siguen con RF-39, RF-100, RF-101 y RF-103, sin cambios
  (usuario, 2026-12-13: «no modifiques el flujo del existente o actualización»). Usuario (2026-12-13): «DIgSILENT debe validar solo con las alternativas que le pasa
  el oráculo, nada más»; en Ica, SM117 con su mejor variante a 0,942 p.u. en el oráculo seguía midiendo en DIgSILENT la
  tanda de las más cercanas de cada escalón (RF-103).

- RF-106: CUANDO el alimentador ya cumpla en el oráculo con lo que «Con proyecto» tiene puesto, el sistema DEBE juzgar sus variantes solo con la máxima, sin los sorteos de cada una, y conservar su orden por si DIgSILENT no lo confirma. PE104 de Chincha (2026-12-13), con su banco repuesto, dijo «ya cumple sin obra» tras 12 167 flujos y 190 s.
- RF-107: CUANDO ninguna variante cumpla con el oráculo, el aviso DEBE decir, además de la tensión de la más cercana, los motivos que la dejan fuera. TM102 de Chincha (2026-12-13): «deja 1,013 p.u.» parecía en norma y la troncal quedaba al 130 %.
- RF-108: MIENTRAS «Con proyecto» vaya por el camino del proyecto nuevo (042:RF-192), CUANDO DIgSILENT confirme una tanda de alternativas del oráculo, el sistema DEBE medirla con un flujo en la máxima del año y en el valle, sin los sorteos, que ya hizo el oráculo. Usuario (Chincha, 2026-12-13): «DIgSILENT no debe sortear eso; solo correr flujos con las alternativas que le pasa el oráculo».
- RF-109: MIENTRAS «Con proyecto» vaya por el camino del proyecto nuevo (042:RF-192), CUANDO «Con proyecto» no converja con todas las cargas nuevas y el oráculo ya haya dicho cuáles no caben, el sistema DEBE tomar esas cargas como las que lo impiden, sin pedir a DIgSILENT el diagnóstico de cada carga sola y sin cada una (cambia RF-77 en ese camino). TM105 de Chincha (2026-12-13): más de 10 minutos de diagnóstico de 17 cargas en DIgSILENT, que se repetía en cada alimentador, cuando el oráculo ya había nombrado las dos que no caben.
- RF-110: MIENTRAS «Con proyecto» vaya por el camino del proyecto nuevo (042:RF-192), el oráculo DEBE medir, en el mismo bloque que los bancos, la sección y la terna de todos los alimentadores, también la transferencia con enlace nuevo y el traslado de cada uno a un vecino de su misma tensión: los vecinos de todos se leen de DIgSILENT una sola vez, y cada enlace y migración lleva para el oráculo la barra del vecino, el nodo, el conductor, el largo y el tramo que se abre; el oráculo mide también la línea nueva entre dos barras que abre los tramos que se le dan (alimentador nuevo y línea de la SET nueva). CUANDO el oráculo haya elegido las de ese escalón, DIgSILENT DEBE confirmarlas sin volver a leer los vecinos ni generar otras. La migración a otra tensión sigue midiéndola DIgSILENT. Usuario (Chincha, 2026-12-13): «el oráculo debió evaluar todas las obras de la escalera, todas»; TM105 y TM102 llegaban a la transferencia sin una sola medida del oráculo.
- RF-111: (usuario, Chincha, 2026-12-13: «el oráculo lo hace en bloque y también DIgSILENT en bloque») MIENTRAS «Con
  proyecto» vaya por el camino del proyecto nuevo (042:RF-192), EL SISTEMA aplicará a cada alimentador la variante más
  barata que el oráculo da por buena, con su costo anual, y DIgSILENT la confirmará con el sistema entero en un solo
  flujo, sin medirla variante por variante; el alimentador que DIgSILENT no confirme sigue con su escalera. Sin ninguna
  buena del oráculo, o si ya cumple sin obra (RF-106), no hay nada que aplicar en bloque.
- RF-112: (usuario, Chincha, 2026-12-14: CA101 tenía a CHN101 a 3,6 km con margen y su transferencia nunca se midió)
  CUANDO el oráculo juzgue las transferencias de un alimentador, EL SISTEMA le pasará todos los vecinos que conservan
  margen, sin el tope de los más cercanos (`max_vecinos`), porque el oráculo los mide todos en segundos; DIgSILENT
  sigue midiendo solo lo que el oráculo elige.
- RF-113: (CA101, Chincha, 2026-12-14: la bayesiana elegía la más barata con 0,951 p.u. en la máxima y el 75 % de los
  sorteos, y el frente tenía combinaciones de terna y sección por tramos con 0,96 a 0,99 que nunca se juzgaban) CUANDO
  el frente de Pareto traiga combinaciones medidas solo con la máxima, EL SISTEMA las juzgará como las de la escalera,
  con los sorteos, de la más barata a la más cara hasta la primera que cumple, y las pondrá en la tabla.
- RF-114: (Pisco, año 08 del PIDE, 2026-12-17: el oráculo daba por buenas 44 de 44 variantes del déficit previo de CHI201
  y 59 de 150 de AL209, DIgSILENT las medía todas, una por minuto, y la cadena no cerraba; usuario: «corrige que el oráculo
  elija y DIgSILENT solo confirme») CUANDO el oráculo juzgue las variantes del déficit previo (RF-48), EL SISTEMA enviará a
  DIgSILENT, de las que da por buenas y en el orden de la escalera, solo las alternativas que pide la escalera más una
  tanda de reserva (`TANDA_DIGSILENT`), y las más cercanas solo si ninguna es buena; las que el oráculo no calcula siguen
  yendo a DIgSILENT.
