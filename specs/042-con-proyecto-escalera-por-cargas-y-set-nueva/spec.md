# Spec 042 — «Con proyecto»: escalera de obras carga a carga y SET nueva para las que no caben

Estado: aprobada (2026-12-13: RF-179 a RF-192 con su código y sus pruebas, T135 a T146 y T148 a T152; T137, T139 y T141 cerradas en DIgSILENT con el expreso de SM218 de Ica; falta T147 en DIgSILENT) · antes aprobada (2026-12-12, noche: RF-176 a RF-178 con su código y sus pruebas, T129, T131 y T133; falta T130, T132 y T134 en DIgSILENT) · antes aprobada (2026-12-12: RF-172 a RF-175 con su código y sus pruebas, T125, T127 y T128; falta T126 en DIgSILENT) · antes aprobada (2026-12-08: RF-157 a RF-159, la escalera con alternativas cortas y definitivas; el código de T110 a T112, el 2026-12-09; falta T110b a T112b) · implementada (2026-12-07: RF-154, con obras y fuera de norma tras el bloque la escalera sigue desde ellas, T106; falta T107 en DIgSILENT con Nasca; RF-152 y RF-153, actualizar el bloque de cargas sin rehacer las obras, T104; RF-150 y RF-151, cargas nuevas en azul y alimentadores oscuros, T102; RF-141 a RF-143 en código, T96; falta T97 en DIgSILENT con Pisco) · cumplida (2026-12-05: T82 y T87 cerradas con NJA202 y el sistema Pisco; 2026-12-01: RF-126 a RF-133 en código, RF-124 y RF-125; antes cumplida: RF-116 a RF-120 cerrados, T76 y T77 en DIgSILENT con LL202; T70 cerrada en DIgSILENT, el estilo de las obras en un proyecto real; antes, cumplida el 2026-11-08 por orden del usuario, con su aceptación en la spec 100) · Fecha: 2026-10-31 · Origen: petición del usuario, 2026-10-31, tras revisar
NA293 + NA295 en DIgSILENT («para con proyecto debe usar la optimización, de proponer nuevas obras
por variaciones por cierta cantidad de cargas nuevas hasta donde se puede hacer las mejoras de
infraestructura física existente, y si ya no se puede se proponen nuevas para lo que ya no están
en las obras anteriores: nuevos alimentadores, traspaso de alimentadores a una nueva SET con un
trafo nuevo, proponiendo un diseño para las cargas totales nuevas y factor de seguridad y factor
de crecimiento para 30 años; a ese trabajo se debe conectar los tramos de NA293 y NA295; esos
tramos deben ingresar a la potencia de diseño del nuevo trafo; la ubicación debe ser la óptima
tomando en cuenta las caídas y ubicación de cargas»).

Respuestas del usuario (2026-10-31): las cargas entran de mayor a menor potencia; la SET nueva se
alimenta como red externa con los datos de la SET actual; el crecimiento es el medido de cada
alimentador (spec 029) a 30 años y el factor de seguridad va en el perfil; la ubicación es el
centro de carga de lo existente y de las cargas nuevas en bloque, con probabilidad por zona según
la tendencia de crecimiento.

## Contexto y objetivo

En NA293 + NA295 (2026-10-31), las 37 cargas nuevas del libro suman unos 30 MW sobre 11 MW
calibrados. Cada una sola converge, pero juntas dejan la red a 0,63 pu en «Cargas nuevas», y en
«Con proyecto» el flujo cae a una solución sin sentido físico: el consumo baja 10,5 MW al entrar
KANTU. La escalera de la spec 025 (bancos, regulador, nueva terna, cambio de sección) busca una
sola obra para todas las cargas a la vez, y con tanta carga ninguna variante es factible: no
queda nada aplicado ni se dice qué hacer con lo que no cabe.

Esta spec reparte las cargas nuevas en dos destinos: las que la **red existente mejorada**
puede atender con la escalera, y las demás, que pasan con tramos de NA293 y NA295 a una **SET
nueva**, dimensionada a 30 años y situada donde menos caída y menos pérdidas da.

## Requisitos funcionales (EARS)

Red existente mejorada, carga a carga (amplía 025:RF-44 a RF-77)

- RF-1: CUANDO el operador pide la optimización de «Con proyecto», EL SISTEMA ordenará las
  cargas nuevas de los alimentadores marcados de mayor a menor potencia y las añadirá una a una,
  cada una con su variación (007:RF-9).
- RF-2: CON cada carga añadida, EL SISTEMA buscará con la escalera de la spec 025 (variantes de
  bancos, regulador, nueva terna y cambio de sección, sorteos y menor costo anual) la obra que
  cumple con esa carga y todas las ya aceptadas; si la hay, la carga queda aceptada en la red
  existente.
- RF-3: CUANDO ninguna variante cumple con una carga, ENTONCES EL SISTEMA la destinará, con
  todas las que siguen en la lista, a la SET nueva, y la red existente quedará con la obra de
  la última carga aceptada.
- RF-4: EL SISTEMA aplicará en «Con proyecto» solo las obras de la última solución factible,
  cada una en su variación (025:RF-54), y nada en «Sin proyecto» (025:RF-44b).

SET nueva para las que no caben

- RF-5: CUANDO quedan cargas para la SET nueva, EL SISTEMA propondrá una SET nueva con un
  transformador nuevo de la tensión de alta de la SET de cabecera de los alimentadores
  marcados a su tensión de media, alimentada como red externa en su barra de alta con la
  tensión y la potencia de cortocircuito de esa SET.
- RF-6: EL SISTEMA trasladará a la SET nueva los tramos de NA293 y NA295 donde se conectan las
  cargas de RF-3: cada rama que las contiene se abre del alimentador actual en el tramo donde
  sale de lo que se queda y pasa a un alimentador nuevo de la SET nueva, con una línea desde la
  SET hasta ese punto, cada alimentador nuevo en su variación.
- RF-7: EL SISTEMA calculará la potencia de diseño del transformador nuevo como (demanda
  calibrada de los tramos trasladados + cargas nuevas de RF-3) × (1 + g)^n × factor de
  seguridad: g la tasa de crecimiento de cada alimentador de la spec 029, ponderada por la
  demanda que traslada; n la vida útil del perfil (`planificacion.vida_util_anios`, 30); y el
  factor de seguridad del perfil. Elegirá la menor potencia normalizada del perfil que la cubra.
- Aclaración de RF-5 y RF-7 (usuario, 2026-10-31: «para la SET considera los módulos de PIT»):
  la SET nueva y su transformador se eligen entre los módulos del Plan de Inversiones en
  Transmisión (configuración, relación de tensiones, potencia y costo de módulo), el menor que
  cubre la potencia de diseño; su costo es el del módulo.
- Aclaración de RF-5, RF-7 y RF-9 (usuario, 2026-10-31): los módulos salen del libro CAPEX de la
  empresa (en Empresa A, hoja `PyOTx27` y obras PIT: transformadores 60/22,9/10 kV de 15, 25 y
  40 MVA y la SET nueva completa), leídos con la configuración del perfil; el factor de seguridad
  es 1,25, en el perfil; y la SET nueva de NA293 + NA295 es la SET Borealis que la empresa ya
  planifica en Nasca: se dimensiona y se ubica con RF-7 y RF-9, y se compara con la planificada.
- Aclaración de RF-7 (usuario, 2026-10-31: «la tasa es para mediciones registradas, ya sea fijas y
  medición de cabecera; las nuevas son fijas, no tienen tasa de crecimiento»): la potencia de
  diseño es (demanda trasladada × (1 + g)^n + cargas nuevas) × factor de seguridad. g es la de la
  cabecera (029) cuando hay dos años; si no, la de la POT registrada de las fijas del alimentador
  en los libros de clientes de dos años, con las fijas que tienen registro en los dos y su código
  anterior (tabla de suministros). Vale para cualquier proyecto, alimentador y empresa: NA293 +
  NA295 es el caso de prueba (usuario, 2026-10-31: «debe ser universal, no exclusivo de Nazca»).
- RF-8: SI falta en el perfil el factor de seguridad o la tabla de potencias normalizadas, o un
  alimentador no tiene tasa de la spec 029, ENTONCES EL SISTEMA dirá cuál falta y no supondrá un
  valor (P13).
- RF-9: EL SISTEMA situará la SET nueva en el punto que minimiza el valor esperado de Σ P·d:
  la demanda calibrada de las SED de los tramos trasladados, las cargas nuevas en bloque y,
  sorteada, la demanda futura por zonas, con más probabilidad de crecer donde se concentran las
  cargas nuevas del bloque (usuario, 2026-10-31: «centro de carga y la ubicación de nuevas cargas
  en bloque y hacer probabilidades a zona [donde] está la tendencia de crecimiento»).
- RF-10: EL SISTEMA comprobará en DIgSILENT, con la SET en ese punto, que las barras de media de
  los alimentadores nuevos y de los que quedan quedan entre los límites de tensión del perfil;
  SI no, ENTONCES acercará la SET a las barras que caen y volverá a comprobar, y SI ningún punto
  cumple, lo dirá con el que más se acerca.
- RF-11: EL SISTEMA creará la SET nueva, su transformador, la red externa, los alimentadores
  nuevos y las aperturas en variaciones propias, activas solo en «Con proyecto».

Informe y web

- RF-12: EL SISTEMA informará por carga nueva su destino (red existente con qué obra, o SET
  nueva); las obras de la red existente con su costo; y de la SET nueva: su punto (UTM y GPS),
  la potencia de diseño con cada término de RF-7, el transformador elegido, los alimentadores
  nuevos con sus tramos trasladados, la tensión mínima, las pérdidas y el costo si el libro
  CAPEX lo trae.
- RF-13: EL SISTEMA ofrecerá la optimización de «Con proyecto» en la web, en el paso de obras,
  como trabajo del carril de DIgSILENT, cancelable entre cargas.
- RF-14: CUANDO ningún módulo PIT cubra solo la potencia de diseño y el perfil admita
  transformadores en paralelo (`planificacion.transformador_set.unidades_en_paralelo_max`), EL
  SISTEMA elegirá el de menor costo con n unidades iguales (la SET una vez y n − 1 transformadores
  de su potencia) y creará la SET con esas n unidades; sin el dato del perfil, un solo
  transformador. (Usuario, 2026-10-31: NA293 + NA295 pedían 45,5 MVA y el mayor módulo de
  22,9 kV era de 40; «la a)», transformadores en paralelo.)
- RF-15: EL SISTEMA abrirá cada rama que pasa a la SET nueva en una barra de la red sin las cargas
  nuevas, la más cercana aguas arriba de las cargas que lleva, porque la obra se lee y se graba con
  esas cargas apartadas. (NA293 + NA295, 2026-11-01: la barra de CIMAS la crea la variación de su
  carga al partir un tramo, y la SET BOREALIS no se creaba con «no es del alimentador NA293».)
- RF-16: EL SISTEMA dejará el transformador de la SET nueva con el cambiador en carga regulando la
  barra de media a la consigna de la red externa de la cabecera actual, y en la toma fija que la
  deja más cerca de esa consigna, para que el flujo del caso la cumpla aunque no ajuste tomas.
  (NA293 + NA295, 2026-11-01: sin regular, 15 barras de media bajo 0,95 p.u. con la SET BOREALIS.)
- RF-17: CUANDO el operador pide la escalera primero, EL SISTEMA buscará carga a carga aunque las cargas pasen de `set_nueva_desde_kw` (063:RF-34); solo van a la SET nueva las que no quepan. Pisco (2026-11-03): 25,7 MW; el usuario eligió la escalera para saber qué resuelve cada obra.
- RF-18: CUANDO una carga que pasa a la SET nueva se conecta partiendo un tramo, EL SISTEMA tomará como barra de su rama el extremo más cercano de ese tramo, porque su nodo solo existe en la variación de la carga, apartada al leer la red. Pisco (2026-11-03): 6 de 13 cargas quedaban fuera de la SET con «no se halló su barra». Usuario: «debió entrar todo».
- RF-19: SI la obra de la SET nueva queda inactiva en un caso o falla al crearse, ENTONCES EL SISTEMA volverá a cerrar en ese caso los tramos y acopladores que abrió, y lo dirá: abrir es dato de operación y DIgSILENT lo guarda en el escenario, no en la variación de la obra. Pisco (2026-11-03): la obra quedó inactiva y sus 3 tramos abiertos dejaron 341 barras de AL299 sin tensión en «Con proyecto»; la corrida siguiente no halló camino desde la cabecera.
- RF-20: CUANDO las ramas que pasan a la SET nueva son de distintas tensiones de media, EL SISTEMA le pondrá una barra de media por tensión, cada una con su transformador desde la de alta y la potencia por devanado del módulo (el del CAPEX es 60/22,9/10 kV de 40/40/40 MVA); nunca une una rama a una barra de otra tensión. Pisco (2026-11-03): SI192, de 10 kV, quedaba en la barra de 22,9 kV.
- RF-21: ANTES de diseñar la SET nueva, EL SISTEMA agrupará las cargas que no caben por zona geográfica: ninguna a más de `planificacion.radio_zona_set_km` del centro de carga de su zona. Sin ese dato no se supone ninguno y se agrupan todas, como antes (P13). Pisco (2026-11-03): una sola SET para 13 cargas dejaba Salud Huaytará a 90 km y 120 km de líneas; usuario: «para el diseño debe tener en cuenta la ubicación geográfica».
- RF-22: SI una zona suma al menos `set_nueva_desde_kw`, ENTONCES EL SISTEMA le diseñará su SET nueva en su centro de carga; SI suma menos, ENTONCES la atenderá con un alimentador expreso desde la barra de media de la SET de su alimentador, con su tramo de entrada abierto y la ruta por las vías, y lo dirá por zona.
- RF-23: EL SISTEMA medirá «Con proyecto» con el plan completo: creará las obras de todas las zonas (primero los alimentadores expresos, después las SET nuevas) y hará un solo flujo con todas activas; SI converge, ENTONCES quedan todas; SI no, ENTONCES se apagan todas, se cierra lo que abrieron (RF-19) y se dice. Pisco (2026-11-03): cada expreso medido solo, con las cargas de las otras zonas sin resolver, no convergía nunca.
- RF-24: CUANDO el operador pide la escalera primero, EL SISTEMA la hará por alimentador, como siempre: cada alimentador con sus cargas nuevas, las de los demás apartadas, sube bancos, sección y terna; los que cumplen quedan con su obra en «Con proyecto» y las cargas de los que no cumplen pasan al alimentador nuevo o a la SET nueva por zona (RF-21 a RF-23). Usuario (2026-11-03): «las obras deben ser por alimentador como siempre: primero bancos, luego sección, ternas, nuevos alimentadores y si es necesario una SET nueva». La búsqueda de mayor a menor del conjunto (RF-2) paraba en la segunda carga y mandaba 13 de 14 a la SET.
- RF-25: EL SISTEMA dará a cada etapa nueva un segundo propio antes de la hora del estudio; SI ya no queda ninguno después de la última, ENTONCES tomará el libre más alto anterior, nunca uno usado. Pisco (2026-11-03): las 14 cargas nuevas y la etapa de fichas quedaron en el mismo segundo (hora − 1) y DIgSILENT no aplicaba las que parten un tramo: 5 de 14 no estaban en la red.
- RF-26: SI una fila está a 30 m o menos de una SED existente pero su demanda pasa de la potencia del transformador de esa SED, ENTONCES EL SISTEMA no la tomará como ampliación por distancia (040:RF-3) sino como SED nueva con su propio transformador, y lo dirá; por el nombre sigue siendo ampliación (040:RF-3, RF-5). Pisco (2026-11-03): SUREXPORT, 1 600 kW, quedó como ampliación de SE30380, de 100 kVA y 3 kW, y «Cargas nuevas» no convergía con ella.
- RF-27: DONDE el perfil dé `escalera.secciones_normalizadas`, EL SISTEMA solo propondrá cambio de sección a esos conductores, y de cada uno una sola variante (la de ficha si existe). Empresa A (usuario, 2026-11-03): aéreos AL 50, 120 y 240 mm² y subterráneo N2XSY 120 mm², los de su CAPEX y sus ratios; la escalera de Pisco probaba AA095, AA150 y CU070, y cada uno dos veces.
- RF-28: DONDE el perfil dé `escalera.cargabilidad_planeamiento_pct`, EL SISTEMA lo usará como límite de la escalera para los conductores de los alimentadores y para los transformadores de su SET, en la máxima con las cargas nuevas; si un alimentador no lo cumple con bancos, sección ni terna, pasa a alimentador nuevo (RF-22). Usuario (2026-11-03): «los alimentadores solo pueden cargar hasta 80 % de capacidad». Aclaración (2026-11-25, RF-107): ese límite es el de la definitiva de largo plazo; la de corto plazo va con el de los estudios.
- RF-29: CUANDO aplica la escalera por alimentador, EL SISTEMA aplicará en cada uno solo la obra que eligió su evaluación, sin volver a evaluar sus variantes, y nada en el que ya cumple. Pisco (2026-11-03): la aplicación repetía las 40 variantes de cada alimentador con 200 sorteos, 32 min por alimentador.
- RF-30: SI un conductor de `escalera.secciones_normalizadas` no está en ninguna biblioteca a la tensión de las cargas, ENTONCES EL SISTEMA creará su tipo en el proyecto biblioteca con los datos de su ficha (o deducidos, spec 053) y lo ofrecerá en la escalera; y la combinación de sección y terna solo irá sobre el mismo camino (la doble terna del conductor nuevo), antes que las demás combinaciones. Pisco (2026-11-03): el AL 240 mm² nunca se probó porque no había tipo en la red, y AL299 y SI192 no cumplían; usuario: «240 mm2 doble terna».
- RF-31: CUANDO se pide con `tools/sistema_web.py --con-proyecto` sobre un proyecto ya calibrado, EL SISTEMA esperará el «Con proyecto» de ese proyecto que ya corra o lo lanzará, dirá por alimentador si ya cumple, su obra o que ninguna cumple, dejará el resultado en `--resumen-json` y la estadística de sus órdenes de DIgSILENT (081:RF-71), sin que nadie lo vigile. Usuario (2026-11-03): «lanza en DIgSILENT lo que falta del sistema de Pisco de forma automática».
- RF-32: ANTES de la escalera por alimentador, EL SISTEMA activará en «Con proyecto» las variaciones de las cargas nuevas de esos alimentadores que estén desactivadas, y dirá cuáles. Pisco (2026-11-03): una caída de DIgSILENT a mitad de una evaluación dejó apartadas 6 de 14; AL299 y SI192 se midieron sin sus cargas y sus barras salían «a ? p.u.», así que ninguna variante cumplía aunque la red estuviera descargada.
- RF-33: SI no hay libro CAPEX, no se puede leer o ningún módulo cubre la potencia de diseño, ENTONCES EL SISTEMA creará la SET igual: con el menor transformador normalizado que la cubre y el costo por MVA del módulo más parecido del libro, o sin costo si no hay ninguno, y lo anotará como por confirmar. Sustituye a «no se crea» y a pedir el libro. Usuario (2026-11-04): «no se puede aceptar una respuesta que no se puede, no existe en el CAPEX […] si falta se creará nuevo».
- RF-34: EL SISTEMA creará en el proyecto biblioteca los tipos de regulador del catálogo a las tensiones de la escalera antes de evaluarla, activándolo si DIgSILENT no deja escribir en él sin activar. Pisco (2026-11-03): todas las variantes con regulador fallaban con «No está el tipo VR32_10kV_50A» y SI192 solo tenía esas.
- RF-35: SI el camino a una carga nueva alcanza `escalera.linea_larga_km` (10 km si el perfil no lo da), ENTONCES EL SISTEMA planteará el regulador de tensión solo, combinado con cada escalón y con la doble terna, antes que las demás combinaciones, para que el tope de variantes no lo deje fuera. Usuario (2026-11-04): «si es muy larga la línea debería plantearlo, lo posible, incluso los reguladores de tensión».
- RF-36: CUANDO aplica obras, EL SISTEMA dejará en el informe de cada una sus elementos con las coordenadas de sus barras, en latitud y longitud y en el CRS del perfil. Usuario (2026-11-04): «todas las obras tienen que tener una ubicación óptima y georreferenciada […] estos cambios serán aplicados para los siguientes análisis, no es solo para este sistema».
- RF-37: SI el camino a una carga nueva alcanza `escalera.linea_larga_km`, ENTONCES EL SISTEMA probará además los bancos en la barra existente a 2/3 del camino, el punto que más reduce las pérdidas en una línea con carga repartida, y se queda la que mide mejor.
- RF-38: EL SISTEMA combinará los escalones de bancos, sección, terna y regulador también de tres en tres y los cuatro juntos, con la sección y la terna sobre el mismo camino, sin repetir ninguna; `escalera.max_variantes` de Empresa A pasa de 40 a 150. Usuario (2026-11-04): «debe ampliarse la cantidad de variantes, deben integrarse todas las obras para las soluciones».
- RF-39: SI al perfil, o a una empresa sin perfil, le falta un criterio técnico de planeamiento (límites de estudio, parámetros de la escalera, vida útil, tasa, horizonte o factor de la SET), ENTONCES EL SISTEMA usará el valor técnico de referencia y lo dirá como supuesto; lo que la empresa da nunca se pisa. Las convenciones de la empresa (CRS, patrón de SED, carpeta) se siguen sin suponer. Aclaración expresa universal del usuario, 2026-11-08: capacidades de bancos y tensiones nuevas solo proceden del perfil o entrada real; si faltan, se omite únicamente esa alternativa con motivo, y un valor explícito inválido se rechaza antes de operar. Los valores de muestras no son referencias físicas predeterminadas. Usuario (2026-11-04): «que no se pueda proponer obras, que no se pueda converger en otro análisis de otro sistema de cualquier empresa, todo esto debe ser implementado de forma robusta, estable». Sustituye a 025:RF-57 y a 042:RF-8 en «Con proyecto».
- RF-40: EL SISTEMA creará los conductores normalizados y los reguladores a la tensión que lee de cada alimentador, no a una tabla; sin lista de la empresa, los AAAC de 50, 120 y 240 mm². Con 13,8 kV o 33 kV la escalera tiene las mismas obras que con 22,9 kV.
- RF-41: SI un alimentador no tiene tasa de crecimiento, ENTONCES EL SISTEMA diseñará la SET con la media de los demás o, sin ninguna, con la tasa de referencia, y lo dirá.
- RF-42: SI un alimentador no tiene máxima, medidor o curva del año, o ningún instante tiene a todos medidos, ENTONCES EL SISTEMA evaluará las obras igual, a su demanda calibrada en la máxima y sorteando solo los medidos, y lo dirá.
- RF-43: SI con las cargas nuevas un tramo del alimentador pasa del límite de carga, ENTONCES EL SISTEMA añadirá a cada variante las ternas que ese tramo necesita para quedar bajo el límite, descontando lo que ya le dé la propia variante, y probará también ese refuerzo solo. Pisco (2026-11-04): un alimentador con cinco cargas en varios ramales tenía un tramo al 141 %; cada variante reforzaba un solo camino, las tensiones cumplían (0,97 p.u.) y ninguna podía cumplir.
- RF-44: EL SISTEMA buscará el camino eléctrico de cada carga nueva pasando por los acopladores cerrados y los demás equipos en serie, y solo las líneas de ese camino recibirán obras. Pisco (2026-11-04): el camino se buscaba solo por líneas, se cortaba en cada maniobra y ningún alimentador lo tenía; las obras se colocaban por cercanía GPS, y SI192 reforzaba una rama de 36 A que no era la de su carga de 58 A.
- RF-45: SI no hay camino eléctrico hasta una carga nueva, ENTONCES EL SISTEMA dirá que coloca las obras por cercanía GPS.
- RF-46: EL SISTEMA encontrará los tipos del proyecto biblioteca por el nombre con que se piden, aunque el proyecto conserve su nombre anterior. Pisco (2026-11-04): la biblioteca conservaba su nombre anterior, la obra pedía `CSG_Biblioteca_tipos` y todas las variantes con regulador fallaban con «No está el tipo»: el regulador nunca se había medido.
- RF-47: DONDE la lectura dé la tensión de las barras, EL SISTEMA planteará el regulador sobre el camino de cada carga: en el último tramo con la tensión dentro del límite y a mitad de la caída hasta ese punto, con la unidad que lleva la corriente del tramo bajo el límite de planeamiento. Usuario (2026-11-04): «tienen que integrarse los reguladores en puntos óptimos cuando bancos y sección no solucionan la caída de tensión».
- RF-91: EL SISTEMA medirá el alcance de RF-73 a `planificacion.vida_util_anios`, la misma vida del costo anual. Sustituye a los 20 años de RF-73. Usuario (2026-11-04): «existe una solución que cubre para los 30 años».
- RF-92: CUANDO hay 3 alternativas y una es definitiva, EL SISTEMA dejará de probar variantes; con 3 y ninguna definitiva, seguirá buscando una hasta el tope de RF-90 y lo dirá. Usuario: «ya debería quedar y parar».
- RF-93: SI una alternativa definitiva no está entre las 3 más baratas, ENTONCES EL SISTEMA la presentará en lugar de la tercera.
- RF-90: CUANDO ya hay una alternativa que cumple, EL SISTEMA probará como mucho `escalera.variantes_tras_cumplir` más (25 si el perfil no lo da) buscando otras; sin ninguna, seguirá hasta agotarlas, y dirá en un aviso si paró antes. Usuario (2026-11-04): «lo que quiero es terminar ya con lo pendiente, pero con lo eficiente». Un alimentador de Pisco iba por más de 50 variantes con una sola alternativa.
- RF-89: CUANDO mide un sorteo, un punto de valle o un horizonte, EL SISTEMA leerá solo lo que juzga el criterio, sin extremos de todo el sistema ni pérdidas, comprobará las fases una vez por caso y dirá en el informe cuánto tardaron el flujo y la lectura. Usuario (2026-11-04): «las corridas de flujos son rápidas, por qué demora mucho».
- RF-87: EL SISTEMA sorteará primero `escalera.sorteos_etapa` flujos (50 si el perfil no lo da; 0 lo apaga) y solo seguirá hasta todos si la fracción queda entre `escalera.sorteos_decide_no` (0,90) y `escalera.sorteos_decide_si` (0,98). Usuario (2026-11-04): «un sistema con más alimentadores va a demorar mucho tiempo, debería ser más eficiente». En Pisco, 200 sorteos costaban unos 25 min por alimentador.
- RF-88: EL SISTEMA medirá la referencia sin obra de los sorteos solo cuando vaya a usarlos, y dirá en cada variante cuántos midió.
- RF-86: EL SISTEMA proyectará el alcance de RF-73 con `planificacion.crecimiento_demanda_anual`, o la tasa de referencia si el perfil no la da, y dirá la tasa medida en un aviso. Sustituye a la tasa del alimentador de RF-73: en AL299 salía 16,5 % al año, que a 20 años multiplica su demanda por 21. Usuario (2026-11-04): «haz la recomendación».
- RF-85: CUANDO una barra de un flujo de valle estaba en límites sin la obra y la obra la sube menos que `escalera.tolerancia_pu` sobre el máximo, EL SISTEMA no rechazará la obra por ello. Usuario (2026-11-04), a la pregunta de si se aplica esa tolerancia: «sí». Caso: una barra a 1,049 p.u. pasaba de 1,05 por milésimas, y la única obra que cumplía era una terna de 61 km.
- RF-79: CUANDO una pantalla de la web falla al dibujarse, EL SISTEMA dirá que falló y dejará recargar, en vez de quedar en blanco.
- RF-80: CUANDO las cargas van directo a la SET nueva, EL SISTEMA devolverá el mismo resultado que los demás flujos, para que la web lo muestre. Hasta ahora ese resultado no se veía.
- RF-81: EL SISTEMA ofrecerá las obras en escalera y «Con proyecto» siempre que haya una aplicación de cargas, converja o no: una red que converge con barras bajas también las necesita.
- RF-82: CUANDO un alimentador ya cumple, EL SISTEMA lo dirá en la web, en vez de «ninguna cumple».
- RF-83: EL SISTEMA mostrará en la web el diseño de cada zona de SET nueva y la variación creada con su error.
- RF-84: EL SISTEMA dejará escribir en la web el proyecto de transmisión que pide su mensaje de error, y el asistente mostrará el enlace del ZIP que anuncia.
- RF-76: EL SISTEMA dejará elegir en la web la evaluación por alimentador con sus alternativas, marcada por defecto, y rehacer las obras ya aplicadas, desmarcado por defecto. Hasta ahora solo se llegaba por la línea de órdenes: el botón corría el flujo anterior.
- RF-77: EL SISTEMA mostrará en la web, por alimentador, las alternativas con su costo, sorteos, valle, alcance y cuál se aplica, y aparte las del déficit previo y las sin comparación, avisando de que estas no están en «Con proyecto».
- RF-78: CUANDO la web abre un resultado del flujo por alimentador, EL SISTEMA lo mostrará sin exigir las pruebas por tandas, que ese flujo no tiene. Pisco: `e.pruebas.length` sobre un dato ausente rompía la página.
- RF-73: EL SISTEMA medirá cada alternativa de RF-55 con la demanda proyectada a `planificacion.horizonte_anios` (20 años si el perfil no lo da), con la tasa de crecimiento del alimentador, o con el factor de RF-70 si no la tiene; las cargas nuevas no crecen, porque su potencia es la solicitada. Usuario (2026-11-04): «sí me vale, sería para el horizonte de 20 años, su tiempo de vida útil de proyecto».
- RF-74: EL SISTEMA llamará definitiva a la alternativa con que, a ese horizonte, el flujo converge, todas las barras quedan en límites y ningún tramo pasa del límite de planeamiento; a la que no, temporal, con la mitad y la cuarta parte del horizonte medidas para decir cuántos años aguanta.
- RF-75: EL SISTEMA dirá el alcance de cada alternativa en el informe, sin cambiar su orden por costo ni la elección de RF-56. Usuario: «la más barata sería según los criterios de selección de priorización de alternativas».
- RF-71: EL SISTEMA dimensionará el regulador con el mismo factor que el elevador de RF-70, porque su corriente medida tampoco cuenta el crecimiento. Usuario (2026-11-04), por el integrador: «sí aplica para regulador 1.25» (086:RF-53).
- RF-72: CUANDO una alternativa lleva regulador o elevador, EL SISTEMA dirá en el informe el factor con que se dimensionó.
- RF-67: CUANDO presenta una obra de RF-64, EL SISTEMA dirá en el informe que no está en «Con proyecto» ni en sus flujos y que se midió con la máxima, sin sorteos.
- RF-68: EL SISTEMA evaluará aparte las barras sin tensión de comparación, rotuladas «sin comparación» y nunca «déficit previo».
- RF-69: EL SISTEMA dirá de cada alternativa si cumple en valle o si no se comprobó; la que no cumple en valle no se presenta (073:RF-40).
- RF-70: EL SISTEMA dimensionará el elevador de RF-61 con `planificacion.factor_seguridad_set_sin_tasa`, porque la corriente medida no cuenta el crecimiento (086:RF-51). Usuario (2026-11-04): «sí es 1.25 para transformador elevador».
- RF-64: SI tras la obra de la carga, o sin obra por cumplir ya, quedan barras bajo el límite que la carga no causa, ENTONCES EL SISTEMA evaluará una segunda escalera con esas barras como objetivo, sobre el camino a la más baja, y presentará hasta 3 alternativas. Usuario (2026-11-04): «si existe barra que ya estaba baja se presenta obra» (086:RF-52).
- RF-65: EL SISTEMA presentará esa obra aparte de la de la carga, con su propio costo, y no la aplicará en DIgSILENT: se mide con la máxima, sin sorteos, porque la máxima es el peor caso de tensión baja.
- RF-66: SI ninguna variante corrige esas barras, ENTONCES EL SISTEMA dirá la más cercana y lo que queda, con su motivo.
- RF-61: SI la SET no tiene barra a la tensión de destino y el alimentador comparte cabecera, ENTONCES EL SISTEMA planteará un transformador elevador dedicado en su salida, de la tensión de origen a la de destino, dimensionado para que la corriente del tramo de salida quede bajo el límite de planeamiento. Usuario (2026-11-04): en cabecera compartida se propone solución, no se deja sin obra. Aclara RF-53: el escalón se omite solo si RF-62 lo descarta.
- RF-62: SI el elevador pasa de 20 MVA o no se conoce el primer nodo de la salida, ENTONCES EL SISTEMA lo dirá con su motivo y seguirá hasta la SET nueva de RF-6.
- RF-63: CUANDO rechaza cambiar la tensión de un alimentador por compartir cabecera, EL SISTEMA dirá las obras que sí lo resuelven: celda nueva, elevador dedicado o SET nueva.
- RF-60: CUANDO el operador pide rehacer las obras, EL SISTEMA retirará de «Con proyecto» las variaciones `Obra_*` de los alimentadores marcados, solo esas, y los evaluará de nuevo; con el nombre de cada una en el informe. Pisco: las obras de tres alimentadores se eligieron por cercanía GPS, sin camino eléctrico (042:RF-44), y no había cómo repetirlas.
- RF-55: CUANDO la escalera por alimentador evalúa un alimentador, EL SISTEMA seguirá probando variantes hasta tener 3 alternativas de obras distintas que cumplan con la máxima, o hasta agotar las variantes. Usuario (2026-11-04): «debe presentar en el informe o PIDE por alternativas hasta 3 alternativas de solución por alimentador; el orden debe ser según el criterio de selección, evaluación económica, de menor a mayor».
- RF-56: EL SISTEMA elegirá para aplicar la alternativa de menor costo anual, salvo que los bancos solos basten (063:RF-22) y con el regulador solo si ninguna otra cumple (RF-49). Sustituye a 063:RF-22 entre los demás escalones.
- RF-57: EL SISTEMA sorteará las alternativas de menor a mayor costo hasta la primera que cumpla, y las demás quedarán marcadas sin sortear, para no gastar una medición entera en una obra que no se aplica.
- RF-58: EL SISTEMA dejará las alternativas de cada alimentador numeradas de menor a mayor costo anual, con su inversión, su costo anual y cuál se aplicó, en el informe de estudio, en el plan y en el PIDE.
- RF-59: CUANDO aplica la obra que la misma corrida acaba de sortear, EL SISTEMA no repetirá los sorteos. Pisco: 37 minutos por alimentador repetidos al aplicar.
- RF-50: DONDE el perfil o entrada real define el par válido `escalera.migrar_desde_kv` y `escalera.migrar_a_kv`, y el alimentador está a la tensión de origen, EL SISTEMA planteará pasarlo entero a la tensión de destino como escalón propio, después de los bancos y antes de la sección. Aclaración universal 2026-11-08: sin par explícito se omite solo este escalón con aviso; 10 → 22,9 kV es una configuración de muestra, no el valor por defecto. Usuario (2026-11-04): «en alimentadores de 10 kV se debe poner obras de cambios de nivel de tensión a 22,9 kV o migración a 22,9 kV».
- RF-51: SI la SET del alimentador tiene una barra a la tensión de destino a menos de 500 m de su cabecera, ENTONCES EL SISTEMA abrirá la salida actual, creará una celda nueva en esa barra hasta el primer nodo y pasará todo lo de aguas abajo, con los bancos, a la tensión de destino.
- RF-52: SI la SET no tiene esa barra y el alimentador no comparte cabecera, ENTONCES EL SISTEMA planteará el cambio de tensión del alimentador entero con su fuente.
- RF-53: SI la SET no tiene esa barra y el alimentador comparte cabecera, ENTONCES EL SISTEMA no planteará el escalón, lo dirá en un aviso y seguirá la escalera hasta la SET nueva de RF-6.
- RF-54: EL SISTEMA costeará el escalón por km del alimentador, por SED y por celda, con el libro o el perfil, y lo que falte se deducirá del cambio de sección o de un valor de referencia, y quedará marcado por confirmar.
- RF-49: EL SISTEMA planteará el regulador de tensión solo si el camino más largo a una carga nueva, o la troncal si no hay camino, pasa de `escalera.regulador_min_km` (15 km si el perfil no lo da). Usuario (2026-11-04): «los reguladores deben ser en casos extremos, en alimentadores largos mayores de 15 km». Aclara RF-35 y RF-47: dentro de ese largo sigue siendo el último escalón, y por debajo se dice en un aviso.
- RF-48: CUANDO la escalera por alimentador elige la obra de un alimentador, EL SISTEMA la aplicará en DIgSILENT antes de evaluar el siguiente. Usuario (2026-11-04): «una vez que termine un alimentador […] ya debería pasarlo por DIgSILENT y a la vez haciendo lo que continúa». Pisco: las obras se aplicaban todas al final, y una caída a mitad perdía lo ya resuelto.
- Aclaración de RF-10 (2026-11-01): de los puntos probados queda el mejor (converge, menos barras
  fuera, mayor tensión mínima); si un paso empeora, se vuelve al mejor y se acerca la mitad. Antes
  quedaba el último, sin medir, y la SET BOREALIS acabó a 18 km de las cargas con 460 barras fuera.

- Aclaración de RF-43 (2026-11-06): el refuerzo de un tramo aéreo sobrecargado sigue la escalera de
  RF-94; las ternas de RF-43 quedan para los cables y para los tramos que ninguna sección resuelve.
- RF-94: SI un tramo aéreo pasa del límite de carga con las cargas nuevas y la variante no le pone obra,
  ENTONCES EL SISTEMA lo reforzará con el menor conductor de `escalera.secciones_normalizadas` de su
  tensión que lo deja bajo el límite, y solo con ternas si ninguno basta. PE192 (2026-11-06): el refuerzo
  de cada variante era siempre una terna, y el usuario corrigió la obra del vivero a un cambio de sección
  de SEC_1091_314817 (AA070 a AA120, de 136,2 % a 93,6 %), dentro del escalón de sección hasta 240 mm².
- RF-95: CUANDO la escalera busca alternativas (RF-55), EL SISTEMA medirá las variantes de menor a mayor
  costo anual sin pérdidas, con las que no tienen costo al final y en el orden de la escalera entre
  iguales, para que las primeras que cumplen sean las más baratas y RF-92 pare antes. PE192
  (2026-11-06): se midieron 34 variantes en DIgSILENT; el usuario pidió «ordenar por costo y parar con
  las 3 más baratas que cumplen, más una definitiva».
- RF-96: EL SISTEMA guardará la POT que da cada libro de clientes para la tasa de las fijas (RF-7) con la
  huella del libro (ruta, tamaño y fecha de modificación), de los alias y del lector, y no volverá a leer
  un libro cuya huella no cambió. PE192 (2026-11-06): cada corrida de «Con proyecto» releía los 21 libros
  mensuales de clientes importantes, de 50 a 150 MB cada uno.

Decisión del usuario (2026-11-07), tras corregir en PE192 una terna por el cambio de sección AA070 →
AA120 de SEC_1091_314817: «siempre debes seguir el flujo del proyecto en selección de alternativas; la
nueva terna debe ser en 120 mm², ambas ternas; solo una terna debe ser 240 mm²; de 3 a 6 [alternativas]
según lo que recomiendas». Todo lo que sigue pasa por la misma escalera (RF-94, RF-95), el oráculo
(052, 087) y la confirmación en DIgSILENT: no hay un camino aparte.

- RF-97: EL SISTEMA propondrá el cambio de sección de un solo circuito (RF-27, RF-94) solo con los
  conductores de `escalera.secciones_normalizadas` de la tensión del alimentador, sin pasar del mayor de
  ellos, también en la búsqueda del oráculo (087:RF-11).
- RF-98: DONDE el perfil da `escalera.conductor_terna` (el código del conductor aéreo y el del cable de la
  terna), CUANDO la escalera añade una terna a un tramo cuyo conductor lleva menos corriente que el de la
  terna, EL SISTEMA cambiará el conductor existente al de la terna y añadirá la terna de ese mismo tipo.
- RF-99: SI el tramo ya tiene un conductor de igual o mayor corriente que el de `escalera.conductor_terna`,
  o no se sabe la del suyo, ENTONCES EL SISTEMA añadirá la terna de su mismo tipo y lo dirá en un aviso.
- RF-100: SI el perfil no da `escalera.conductor_terna`, o no da el conductor de la clase del tramo (aéreo o
  cable), o ese conductor no está en la biblioteca que lee la escalera, ENTONCES EL SISTEMA
  añadirá la terna del mismo tipo del tramo, como antes, y lo dirá en un aviso.
- RF-101: SI una obra de terna guardada no trae tipo, ENTONCES EL SISTEMA la abrirá y la aplicará igual que
  antes de RF-98, con una terna más del mismo tipo del tramo.
- RF-102: DONDE el perfil da `escalera.conductor_terna`, EL SISTEMA no propondrá una variante con un cambio
  de sección y una terna sobre el mismo tramo: el doble circuito es el de RF-98, y el conductor de 240 mm²
  va solo en un circuito.
- RF-103: EL SISTEMA costeará la terna de RF-98 con los km de la terna nueva más el cambio de sección de los
  tramos cuyo conductor cambia.
- RF-104: EL SISTEMA medirá en el oráculo la terna de RF-98 como dos circuitos del conductor de la terna en
  los tramos cuyo conductor cambia.
- RF-105: EL SISTEMA presentará por alimentador tantas alternativas como diga `escalera.alternativas`, de
  3 a 6, y 3 si el perfil no lo da.
- Aclaración de RF-55, RF-92 y RF-93 (2026-11-07): «3 alternativas» se lee como las de RF-105; la
  definitiva de RF-93 sustituye a la última de ellas.
- RF-106: SI `escalera.alternativas` no es un entero de 3 a 6, ENTONCES EL SISTEMA rechazará el perfil con
  un error que nombre la clave.

## Relación con otras specs

- RF-107: MIENTRAS la escalera elige y dimensiona la obra de corto plazo, mide los años que aguanta y el año en que
  vuelven los problemas, EL SISTEMA usará como límite de carga de los conductores y transformadores el de los
  estudios (`estudios.cargabilidad_max_pct`); el de planeamiento (`escalera.cargabilidad_planeamiento_pct`, RF-28)
  solo juzgará la definitiva de largo plazo, en el horizonte de su vida útil. Usuario (2026-11-25), Pisco: la obra
  de un alimentador «no cubría» por un tramo al 80 % en el año 5: «no cubre al corto plazo, se debe considerar al
  100 %».
- RF-108: EL SISTEMA dejará que el operador retire de «Con proyecto», por su nombre, las variaciones de obra
  aplicadas, también las suyas, y las quitará de lo aplicado (`POST …/pf/obras/retirar`). Pisco (2026-11-25): una SET
  nueva y un expreso quedaron aplicados sin la escalera y «rehacer obras» no los retira, porque protege las del operador.
- RF-109: CUANDO EL SISTEMA aplica obras en «Con proyecto», pondrá a cada variación de obra (`Obra_*`), también a las
  del operador, el color de las obras nuevas, y dejará el coloreado nativo de DIgSILENT «Modificaciones en
  variaciones» en las páginas de cálculo del estilo, para que lo que cada obra añade o cambia se vea de ese color en
  todos los diagramas de cualquier proyecto. Usuario (2026-11-25): «los achurados y coloreados deben ser como se hizo
  en NA205_NA203, esto debe ser universal para cualquier proyecto en DIgSILENT para identificar las nuevas obras».
- RF-110: DONDE el estilo da atributos de símbolo (`grafico`) o de trazo (`conector`), EL SISTEMA los escribirá en los
  símbolos de lo que graban las variaciones de obra, y devolverá a su valor sin obra (`normal`) el símbolo que lleve el
  estilo de obra sin ser ya de ninguna, también al retirar obras (RF-108).
- RF-111: EL SISTEMA tomará el estilo de las obras de `obras_graficas` del perfil y, sin ella, el valor por defecto
  documentado (el color 1 de la paleta de DIgSILENT, el de las obras de NA203_NA205, «Modificaciones en variaciones»,
  páginas de datos básicos y
  de flujo de carga, sin atributos de símbolo); SI un valor de `obras_graficas` es imposible, ENTONCES lo rechazará con
  un error que nombre la clave. El color es un índice de la paleta, como `icolor` de la variación e `iCol` del símbolo:
  en NA203_NA205 (sonda del 2026-11-25) las variaciones de obra llevan su color (1 y 4) y los símbolos de sus obras los
  mismos atributos que los demás; lo que distingue a las obras es el color de su variación. Aclaración (2026-11-29):
  el valor por defecto pasa del color 2 al 1; la T70 leyó las 49 obras de NA203_NA205 con el color 1 y el usuario pidió
  «usa el color 1 como en NA203_NA205».
- RF-112: SI la versión de DIgSILENT no tiene un atributo del estilo o el proyecto no tiene esquema de coloreado,
  ENTONCES EL SISTEMA lo omitirá con un aviso que lo nombre y marcará lo demás, sin perder las obras aplicadas.
- RF-113: (usuario, 2026-11-27: «no se puede cargar el libro CAPEX; cárgalo desde referencias, el CAPEX existente»)
  CON la casilla «Libro CAPEX» en blanco, EL SISTEMA costeará las obras con el libro CAPEX vigente: el del perfil
  local (`planificacion.capex.libro`) o, si no lo declara, el más reciente de las carpetas de referencias del espacio
  (las de los libros de demanda cargados) que tenga la hoja CAPEX del perfil, reconocido por su contenido. La casilla
  lo nombra; lo escrito por el operador manda. El botón «Proponer obras automáticamente» va en color.
- RF-114: (usuario, 2026-11-27, con la terna de SEN0001 aplicada en LL202 y 40 barras bajo el límite que la carga no
  causa: «sí, aplica» los bancos de «Obra aparte») CUANDO el operador pulse «Aplicar en «Con proyecto»» en una fila de
  «Obra aparte» (déficit previo o sin comparación), EL SISTEMA aplicará en «Con proyecto» exactamente las obras de esa
  variante tal como la midió la escalera (cada banco con su barra y sus kvar, del plan de su evaluación), como obra del
  operador, con la misma creación y comprobación de persistencia que cualquier obra; si esas obras ya no están en una
  evaluación del proyecto, lo dirá. En esas tablas la columna se llamará «Recomendada», no «Se aplica».
- RF-115: (usuario, 2026-11-27: «avanza con lo que no necesita DIgSILENT»; LL202) EL SISTEMA dará a la escalera el
  camino de una carga nueva cuya barra no existe sin las cargas nuevas solo hasta la última barra de la red existente
  (sin su línea de enlace `LNE_<SED>`): la obra se lee y se graba con las cargas apartadas. (LL202: toda sección y
  terna «hasta LNE_SEN0001» fallaba con «no es del alimentador» y no se midió ninguna.)
- RF-116: CUANDO «rehacer obras» retire obras de DIgSILENT, EL SISTEMA las quitará del registro del espacio y lo guardará
  en el acto. LL202 (2026-11-30): retiró `Obra_terna_LL202` y la escalera no puso otra, pero el espacio la siguió
  nombrando aplicada, porque el registro quedaba en memoria y otro paso del trabajo guardaba el espacio leído antes.
- RF-117: EL SISTEMA dimensionará el conductor de cada obra de línea (cambio de sección, terna nueva y enlace del
  alimentador nuevo) para llevar 1,2 veces su corriente (`escalera.factor_seguridad_obras` del perfil, 1,2 si no lo da);
  el cumplimiento de la red se seguirá midiendo con `estudios.cargabilidad_max_pct`. Usuario (2026-11-30): «cambio de
  sección, nueva terna, nuevo alimentador deben tener un margen de seguridad de 20 %».
- RF-118: EL SISTEMA informará en cada alternativa evaluada y en «ya cumple» los puntos más críticos: las cinco barras
  de media con la tensión más baja, con su caída en %, su tensión sin la obra y si queda dentro de los límites de la
  norma del perfil (usuario: «solo dentro de lo permitido de la norma»). Usuario (2026-11-30, LL202): las obras
  «tienen que ver las caídas de tensión en los puntos más críticos»; la escalera guardaba solo la mínima de media.
- RF-119: EL SISTEMA medirá cada carga nueva en la barra donde entra hoy en DIgSILENT su línea de enlace `LNE_<SED>`
  (el extremo que no es de su SED), también si el operador la cambió a mano; sin línea de enlace, en la del registro.
  LL202 (2026-11-30): el operador llevó SEN0001 de la barra 12703, a 8,7 km, a un nodo nuevo a mitad de un tramo
  trifásico, y la escalera la seguía midiendo en 12703 (0,916 p.u. en valle).
- RF-120: EL SISTEMA medirá en el valle solo las variantes con bancos (condensadores), que son las que pueden subir la
  tensión con poca demanda; el cambio de sección, la terna, el regulador y la migración se evaluarán con la máxima
  demanda. Usuario (2026-11-30, LL202): «solo debería ser del valle solo para bancos; lo de sección solo debe ser en su
  máxima demanda»; la escalera medía en el valle todas las variantes.
- RF-121: EL SISTEMA dará a cada variación de obra un color propio de `colores_obras` del perfil (en orden de nombre, el
  mismo en cada pasada), a las de cargas nuevas `color_cargas_nuevas` y a las demás variaciones del conversor (fichas
  de conductores, SED) el color normal; las variaciones del operador no se tocan. Usuario (2026-11-30, LL202): «debe
  haber un código general donde se achure con diferentes colores cada obra seleccionada o alternativa en el caso con
  proyecto»; todas estaban en el color 1 y la obra no se distinguía de las 211 fichas.
- RF-122: EL SISTEMA pondrá el banco de una carga nueva en la primera barra trifásica existente aguas arriba por su
  camino eléctrico, también si la barra de la carga existe pero no lleva las tres fases. LL202 (2026-11-30): la escalera
  midió dos bancos de 450 kvar en una barra de dos fases; al evaluarlo se adaptó a dos fases y cumplía (0,952 p.u.), al
  aplicarlo se llevó a una trifásica a 3,3 km y la carga quedó en 0,9489: lo que se evalúa tiene que ser lo que se aplica.
- RF-123: EL SISTEMA medirá, además de la barra donde entra la línea de enlace de cada carga nueva (RF-119), su barra
  propia (la de su SED y su nodo, al final del enlace), y la contará como causada por la carga si queda bajo el límite.
  LL202 (2026-11-30): la carga se medía en «Terminal» (0,952 p.u.) y su barra propia, a 0,933, quedaba «sin
  comparación» porque no existe sin la carga; la escalera aplicó un cambio de sección que dejaba la carga fuera de norma.
- RF-124: CUANDO la escalera aplique la obra elegida, EL SISTEMA aplicará la misma variante que midió y eligió, y si no
  la encuentra lo dirá y no aplicará otra en su lugar. LL202 (2026-11-30): el escalón del nivel y el regulador eligió
  «regulador 100 A en SEC_1091_316218»; al aplicarla, las variantes se generaron de nuevo sin ese escalón, el filtro
  volvió a todas y se aplicó una sección de 30 tramos (116 626 al año) que nadie había elegido, mientras la tabla de
  alternativas marcaba el regulador.
- RF-125: EL SISTEMA elegirá entre los escalones que cumplen con la misma regla que dentro de cada uno (098:RF-37): la
  que llega al año del periodo de corto plazo gana a otra más barata que no llega; solo si ninguna llega, la más barata.
  LL202 (2026-11-30): ganó el regulador (3 724 al año, no aguanta ningún año del periodo) frente a la sección de 29
  tramos (113 374 al año, aguanta los 4).

La escalera ajustada (usuario, 2026-12-01: «debes revisar el planteo de obras en escalera, no está bien ajustado: no hace
el cambio de sección de cables desde 50 mm², 70 mm², 120 mm², 240 mm², así mismo con la nueva terna, la ubicación óptima
de bancos, el trazo de nuevo alimentador; la propuesta de nueva SET está proponiendo por proponer, no hará otra manera de
mejorar, porque en LL202 ya propuso obras sin evaluación adecuada, exagerado» y «el banco tiene que ser en la troncal, no
me sirve donde la carga; estos bancos de la distribuidora deben ir en la troncal del alimentador en la ubicación
óptima». Revisado ese día en el código: con varios caminos la sección saltaba a los dos calibres mayores; el perfil no
tenía 70 mm²; la terna nueva iba siempre en 120 mm²; los bancos iban en la barra de cada carga nueva y, en línea larga,
a 2/3 del camino; con más de 10 MW de cargas nuevas se iba a la SET nueva sin escalera; y en LL202 se aplicó un regulador
que no aguantaba ningún año del periodo sin probar las secciones mayores ni la terna)

- RF-126: EL SISTEMA cambiará la sección subiendo por las secciones normalizadas de la empresa, de la inmediata superior
  a la existente hasta la mayor (en Empresa A, AAAC 50, 70, 120 y 240 mm²), en un camino y en varios a la vez, y se
  quedará con la menor que deja el camino en norma; nunca saltará a un calibre mayor sin haber medido los menores.
- RF-127: EL SISTEMA dará a la terna nueva la misma escalera de calibres que a la sección: los dos circuitos con el
  mismo conductor, del menor que lleva la corriente al mayor, y se quedará con el menor que cumple. Aclaración de RF-98
  y RF-102: `escalera.conductor_terna` es el conductor del cable subterráneo; en aéreo manda esta escalera.
- RF-128: EL SISTEMA pondrá los bancos de la distribuidora en la troncal del alimentador, nunca en la barra de una carga
  nueva, en la barra de la troncal donde más reducen las pérdidas con su potencia (la sensibilidad de las pérdidas al
  banco, con la resistencia, la reactancia y la reactiva de cada tramo del flujo); medirá los dos mejores puntos y se
  quedará con el que deja el alimentador en norma con menos pérdidas. Sustituye a RF-37 y a 063:RF-31.
- RF-129: CUANDO ninguna alternativa medida aguante un año del periodo de corto plazo, EL SISTEMA no aplicará ninguna
  mientras quede un escalón por medir (una sección o una terna de mayor calibre, la transferencia o el alimentador
  nuevo); al final aplicará la que aguanta más años y, a igualdad, la más barata, y lo dirá.
- RF-130: EL SISTEMA propondrá un alimentador nuevo, con su trazo por las calles desde la SET hasta la carga, solo cuando
  la escalera completa sobre la red existente no deje la carga en norma, y lo medirá como cualquier otra alternativa.
- RF-131: EL SISTEMA propondrá una SET nueva solo para las cargas que ni la escalera completa ni un alimentador nuevo
  dejan en norma; la suma de las cargas nuevas, por grande que sea, no lleva a la SET nueva sin pasar antes por la
  escalera. Sustituye a 063:RF-34 y a RF-17 en ese punto.
- RF-132: EL SISTEMA dirá, por alimentador, qué escalones midió, con qué calibre y con qué resultado, y por qué pasa al
  siguiente, para que el operador vea que la obra elegida es la menor que cumple.
- RF-133: EL SISTEMA medirá el corto plazo de cada alternativa en DIgSILENT año a año, del 1 al último del periodo (4 en
  Empresa A), cada año en su escenario con la demanda proyectada de cada carga del módulo de pronóstico aceptado (031:RF-5,
  RF-11) y cada carga nueva en servicio desde su año de ingreso, con sus partes acumuladas si es fraccionada (030:RF-10,
  RF-11, RF-15), y dirá que aguanta hasta el último año que cumple; sin proyección aceptada, con la tasa de su
  alimentador (029), y lo dirá. Usuario, 2026-12-01: «las cargas nuevas deben llevar su año en que se van a conectar o
  entrar en operación y se conectan en ese escenario del año». Usuario, 2026-12-01: «ya debe trabajarse para corto plazo con las demandas proyectadas en módulo pronósticos
  […] debería haber esos escenarios de solo 4 años en DIgSILENT; ¿cómo se sabe que en el año 4 no aguanta?». Hasta ese
  día el corto plazo se medía solo en el año 4, con toda la carga escalada por un único factor (1 + tasa)⁴. Los casos y
  escenarios de cada año van en carpetas por año en DIgSILENT, los mismos del PIDE (030:RF-1, RF-2: «PIDE/Año NN», con un
  caso por papel), como los del PIT: «en DIgSILENT se deben crear los casos de estudio en carpetas y esos deben estar por
  años, como se observa en el módulo de PIT» (usuario, 2026-12-01).
- RF-134: CUANDO ninguna alternativa tiene sorteos y se elige la que cumple con la máxima (063:RF-33), EL SISTEMA aplicará
  también ahí la regla de los años (RF-37, RF-129): la que llega al periodo y, si ninguna, la que aguanta más años; a
  igualdad, el escalón y el costo. AL105 (Pisco, 2026-12-02): se aplicaron unos bancos que aguantaban 0 años frente a la
  sección de 70 mm², que aguantaba 4 y era definitiva.
- RF-135: EL SISTEMA dejará de medir variantes de un alimentador en cuanto tenga las `escalera.alternativas` (3) más
  baratas que cumplen, variantes aunque sean del mismo tipo de obra, y ninguna de las que quedan pueda costar menos que la
  última de ellas por su costo sin pérdidas; SI ninguna aguanta el periodo, ENTONCES seguirá hasta la primera que lo
  aguanta y parará ahí. Las alternativas se desarrollan completas, cada una con su máxima, su valle si lleva bancos, los
  años que aguanta (primero el último año si la demanda no baja: si aguanta, aguanta los anteriores) y sus sorteos, y se
  presentan de menor a mayor costo; la elegida sigue la regla de los años (RF-37, RF-129, RF-134), no por fuerza la más
  barata. Sustituye a RF-55 (tres tipos de obra), a RF-57 (sortear solo hasta la primera) y, en el orden de los años, a
  RF-133. Usuario, 2026-12-02: «una vez llegado a la solución no es necesario que se haga toda la escalera; el objetivo
  es tener 3 alternativas… no se deben hacer cálculos por gusto»; «las alternativas se deben clasificar en orden de
  costos, no necesariamente se debe seleccionar la de menor costo, ya los tres se deben desarrollar»; «sí, sorteos a las
  tres». En Chincha (2026-12-02), 41 de los 56 min de DIgSILENT eran la evaluación de las variantes.
- RF-136: (usuario, 2026-12-03: «en caso con proyecto se debe trabajar y proponer nuevas obras como se hace en PIT con
  proyectos vinculantes; se debe usar la misma metodología del PIT»; decisión del mismo día: las del operador) EL
  SISTEMA tomará como vinculantes las obras que el operador puso a mano en DIgSILENT («Sin proyecto» o «Con proyecto»,
  028:RF-3 a RF-7, RF-50): entran en la red de partida de la escalera desde su año, no se proponen ni se costean de
  nuevo, y el informe las lista aparte, como la red real más lo comprometido de la Norma Tarifas (RCD 217-2013, 5.7.2,
  11.2, 11.4).
- RF-137: (mismo pedido; decisión: valor presente a 10 años) EL SISTEMA ordenará las alternativas que cumplen por su
  costo total en valor presente en el horizonte de comparación de la norma (10 años, 3.14): inversión en su año de
  entrada, COyM de cada año en servicio y pérdidas de cada año como la diferencia frente a las del año 1 sin la obra,
  descontados a la tasa del perfil (art. 79 de la LCE, 24.2) (RCD 217-2013, 11.3 y 5.9.3); el costo anual de un solo
  año (RF-53) queda solo como dato. Sustituye, en el orden de las alternativas, al costo anual de RF-135.
- RF-138: MIENTRAS corre «Con proyecto», EL SISTEMA dirá en la web el alimentador que se mide y cuántos van de los
  marcados, y al final la confirmación conjunta del sistema. Usuario, 2026-12-03: «corrige el avance por alimentador en
  la web»; Ica, 30 alimentadores y casi 2 h, solo decía «trabajando…».
- RF-139: MIENTRAS el oráculo elige en su hilo (087:RF-59), EL SISTEMA dará a DIgSILENT el primer alimentador que el
  oráculo entregue, sin esperar a otro que aún no tiene. Nasca, 2026-12-03: DIgSILENT recorría los alimentadores en
  orden alfabético y esperó a LL202 desde las 16:48, mientras el oráculo ya había entregado NA102, NA203 y NA205: más de
  una hora parado. Usuario: «el oráculo, cuando termina, pasa a DIgSILENT; así estaba hecho».
- RF-140: SI un tramo de la troncal o del camino de una carga es de una o dos fases (`nlnph` de su tipo), ENTONCES EL SISTEMA no
  le cambiará el tipo: la sección y el conductor de la terna del perfil solo pasan los tramos trifásicos a un conductor
  nuevo, y la terna se añade de su mismo tipo en los demás; la lectura de la escalera dirá las fases de cada tramo (`fases`)
  y, sin el dato, se supone trifásico. Además, una variante que no se pudo aplicar (su flujo no convergió) dirá en su
  motivo lo que informó DIgSILENT en lugar de «no cumple con la máxima: » vacío. NJA202 (otra empresa, 2026-12-04, 086
  T32): los 23 tramos monofásicos y los 3 bifásicos del camino de 98 km pasaban a un tipo trifásico y el flujo de «Con
  proyecto» no convergía (`rc` 1, ninguna tensión) en las 9 variantes, todas con sección; con solo los 309 trifásicos
  converge (0,568 → 0,939 p.u. de mínima, sin otra obra), y la escalera se quedó con «ninguna obra corrige».
- RF-141: CUANDO aplica el alimentador expreso o la SET nueva de una zona (RF-5 a RF-12, RF-22, RF-23, RF-130), EL SISTEMA
  la registrará con el origen de la escalera (098:RF-36), no con el del operador: es una decisión del flujo. Pisco
  (2026-12-07): los tres expresos de SI112 de tres corridas quedaron como del operador, nada los retiraba y cada corrida
  ponía otro encima (`Obra_expreso_SI112`, `_2`, `_3`, con el alimentador `EXP_SI112_13001(4)`).
- RF-142: CUANDO empieza «Con proyecto» de unos alimentadores, EL SISTEMA retirará de «Con proyecto» el expreso y la SET
  nueva de origen escalera de esos alimentadores antes de medir: el plan de las zonas se rehace con lo que la escalera
  deje esta vez, y la escalera no mide sobre ramas que una corrida anterior ya llevó a otro alimentador. Los del operador
  se conservan y se dicen (014:RF-3).
- RF-143: CUANDO una zona por debajo del umbral de la SET nueva va al alimentador expreso (RF-22), EL SISTEMA lo medirá en
  DIgSILENT como en RF-130 y, si no deja la zona en norma, lo retirará y la zona pasará a la SET nueva (RF-131). Pisco
  (2026-12-07): el expreso de SI112 quedaba aplicado con 0,852 p.u. en el plan medido.
- RF-144: CUANDO la SET nueva no converge en un punto (RF-10), EL SISTEMA guardará lo que dice DIgSILENT en ese
  intento, acercará el siguiente a la rama de la barra peor leída de la red y, si al final no converge, el aviso dirá lo
  que dijo DIgSILENT. Pisco (2026-12-07): la SET nueva de SI112 se probó en un solo punto y quedó inactiva sin causa.
- RF-145: EL SISTEMA reconocerá como obra de un alimentador también el enlace ``Obra_enlace_<recibe>_<cede>``, de los dos
  alimentadores, en el retiro y en el registro de la web; otro alimentador que solo se parece no entra. Pisco
  (2026-12-07): ``Obra_enlace_SI213_SI112`` no se retiraba y podía quedar apilado.
- RF-146: EL SISTEMA creará cada alimentador nuevo de la SET nueva con su celda: un interruptor cerrado en el cubículo
  de la barra de media de su línea, en la variación de la obra, como la salida del expreso (087:RF-35); si DIgSILENT
  no lo crea, el error dice lo que respondió. Antes la línea nueva quedaba unida a la barra sin nada que la maniobre ni
  la proteja (usuario, 2026-12-07: «la creación de seccionadores o interruptores correctos, aplicados y creados»).
- RF-147: CUANDO el flujo de la SET nueva no converge porque no converge el lazo externo con su cambiador regulando,
  EL SISTEMA dejará sus transformadores con toma fija, la que lleva la media a la consigna (RF-16), lo dirá en un aviso y
  volverá a medir. SI112 de Pisco (2026-12-07): «Outer loop did not converge» en los seis puntos y la SET quedó inactiva.
- RF-148: CUANDO una obra pase la barra de una carga nueva a otro alimentador (una transferencia o un enlace), EL
  SISTEMA la medirá en el alimentador que la tenga, buscándola en toda la red por su nombre, para el criterio de cada
  variante y la confirmación del sistema (087:RF-45). SI112 de Pisco (2026-12-07): con su barra ya en SI213, la
  confirmación decía «la carga nueva en NODE_T_SU_FUNDO_GINI queda a ? p.u.» y el conjunto no cumplía.
- RF-149: CUANDO la escalera de un alimentador vaya a apartar sus obras aprobadas para medir variantes (098:RF-36), EL
  SISTEMA medirá antes «Con proyecto» con ellas frente a «Sin proyecto»; SI cumple, no reabrirá la escalera y lo dirá
  con sus obras (los sorteos y el valle se miden en la confirmación del sistema, 087:RF-45); SI no, dirá por qué y
  seguirá. Pisco (2026-12-07): tras corregir solo el banco de PA111, AL209 y CHI201 apartaban sus obras ya
  confirmadas y volvían a probar variantes.
- RF-150: EL SISTEMA pondrá cada variación de carga nueva (`Carga_*`) en `color_cargas_nuevas` del perfil, por defecto
  el azul de la paleta de DIgSILENT (el 4), que ninguna obra usa (cambia el verde de RF-121), cada vez que aplique
  cargas nuevas, no solo al aplicar obras. Usuario (2026-12-07, Pisco): «las nuevas cargas deben ser de color azul,
  así para distinguir en DIgSILENT dónde se ha dibujado» y «no deben ser del mismo color del feeder»; se ven con el
  coloreado nativo «Modificaciones en variaciones», que elige el operador.
- RF-151: EL SISTEMA dará a cada alimentador (`ElmFeeder`) un color oscuro distinto de `colores_alimentadores` del
  perfil, en orden de nombre y sin tonos azules (los del mismo nombre, el mismo), escrito con el «Caso base» activo y
  sin etapa que grabe; SI graba alguna, ENTONCES no lo escribirá y lo dirá. Usuario (2026-12-07): «los feeders deben
  ser de diferentes colores para identificar; color oscuro debe ser». La sonda de Pisco leyó 18 de sus 30
  alimentadores con el mismo rojo oscuro y dos en azul.
- RF-152: CUANDO se aplique el libro de cargas nuevas sobre un proyecto, EL SISTEMA medirá «Con proyecto» con sus obras
  como están y el bloque recién aplicado, y dirá si converge (con los mensajes de DIgSILENT si no) y qué obras tiene cada
  alimentador marcado, sin escribir nada y dejando activo el caso que estaba. Pisco (2026-12-07): con el libro nuevo, el
  «Con proyecto» que seguía reabría la escalera sobre sus 11 obras ya hechas.
- RF-153: CUANDO, tras aplicar el bloque, un alimentador marcado ya tenga obras en «Con proyecto», EL SISTEMA no reabrirá
  su escalera ni cambiará sus obras: dirá si el caso converge; SI no converge y ningún alimentador marcado empieza de
  cero, ENTONCES lo dirá con los mensajes de DIgSILENT y terminará con error sin tocar nada. Los alimentadores sin obras
  (desde cero) seguirán la escalera normal; con --rehacer-obras, que lo pide el operador, todos. Usuario
  (2026-12-07): «en caso con proyecto déjalos los proyectos u obras, solo verifica si converge, ya no hagas cambios» y
  «cada vez que actualicemos las cargas nuevas en bloque así debe ser la metodología, pero si es desde cero continúa el
  flujo como está en el conversor con su escalera normal».
- RF-154: CUANDO, tras aplicar el bloque, «Con proyecto» converja y un alimentador marcado que ya tiene obras quede fuera
  de los límites de la norma del perfil (tensión de media fuera de su banda o una línea o un transformador sobre su
  cargabilidad máxima), EL SISTEMA lo dirá con su motivo y su escalera seguirá desde sus obras, sin rehacerlas,
  compararlas ni quitarlas, hasta cumplir; los que tienen obras y cumplen solo se verificarán (RF-153). Nasca
  (2026-12-07): con el libro nuevo, NA205 ya tenía obras y «Con proyecto» convergía, así que solo se verificó y quedó con
  una sobrecarga del 248 %. Regla deducida: tras el bloque nuevo decide cumplir la norma; converger no basta.
- RF-155: CUANDO, tras aplicar el bloque, «Con proyecto» converja y un alimentador marcado sin obras quede dentro de los
  límites de la norma del perfil, EL SISTEMA solo lo verificará y no subirá su escalera; la verificación del bloque mide
  la norma de todos los marcados en sus barras de media, como la escalera y el diagnóstico (091:RF-40); las de baja de
  las SED no se juzgan (usuario, 2026-12-10). Nasca (2026-12-08): la retoma relanzaba «desde cero» LL202, LL204, NA102 y NA101,
  medidos la noche anterior, y repetía horas de DIgSILENT.
- RF-156: CUANDO la escalera de un alimentador falle (el guion de DIgSILENT termina sin informe o lanza un error), EL
  SISTEMA lo dejará en `fallidos` con su motivo y seguirá con los demás, salvo que el operador cancele, el trabajo ceda
  el motor o DIgSILENT no responda; y guardará en el espacio el resultado de cada alimentador en cuanto termine, con la
  huella de sus cargas, las del proyecto, la calibración aplicada y las opciones, para que una orden con la misma huella
  no lo repita. Nasca (2026-12-07): NA203 falló tras 4 h y el trabajo entero terminó sin informe; la retoma volvió a
  lanzar LL202, LL204 y NA102, ya resueltos.
- RF-157: (usuario, 2026-12-08: «en la escalera deben seleccionar soluciones cortas y soluciones definitivas integrales;
  ahí plantear las alternativas, como mínimo 3, según el diagnóstico») CUANDO el diagnóstico de «Con proyecto» de un
  alimentador tenga problemas (sobrecarga, tensión fuera de banda o calidad de producto), EL SISTEMA planteará para cada
  uno como mínimo tres alternativas que lo corrijan, entre ellas soluciones de corto plazo (la más barata que cumple hoy)
  y soluciones definitivas integrales (alimentador nuevo, migración de nivel o SET nueva, que aguantan hasta el horizonte
  del PIDE), cada una con su costo, pérdidas, calidad y el año hasta el que aguanta, ordenadas por la priorización
  multiobjetivo del perfil; el oráculo por fases las evalúa todas y DIgSILENT valida las elegidas. Entre las obras de la
  escalera están también más conductores por fase y dos ternas en paralelo (usuario, 2026-12-08), además de sección,
  bancos, regulador, transferencia, alimentador nuevo, migración y SET nueva. Nasca (2026-12-08):
  NA203 recibía 16 MW de cargas nuevas, el refuerzo no bastaba y la escalera no llegaba a las definitivas.
- RF-158: (usuario, 2026-12-08: «interrupciones, todos los problemas técnicos según el diagnóstico; debe considerar el
  tiempo de vida útil, la capacidad, la ampacidad, la temperatura») EL SISTEMA diagnosticará cada alimentador con todos
  sus problemas técnicos, no solo sobrecarga y tensión: interrupciones y confiabilidad con el histórico de la empresa
  (spec 012), vida útil de cada equipo frente a la normativa, capacidad de transformadores y SED, y ampacidad de cada
  conductor corregida por la temperatura ambiente y de operación de la ficha o del perfil; y cada alternativa de RF-157
  dirá qué problemas resuelve y cuánto mejora cada indicador.
- RF-159: (usuario, 2026-12-08: «el último PIT vigente debería tener las capacidades de los transformadores de potencia;
  esas van a determinar implementar un transformador nuevo o una SET nueva») EL SISTEMA leerá la capacidad de los
  transformadores de potencia de cada SET del PIT vigente de la empresa (formatos F-200 y análisis de reserva
  compartida) y su potencia instalada de VNR-GIS (`CentroTransformacion`), las contrastará, y CUANDO la demanda de una
  SET con las cargas nuevas pase de su capacidad firme (con su reserva), la escalera planteará como definitivas un
  transformador nuevo, la ampliación de la SET o una SET nueva; las inversiones ya aprobadas del PIT (F-300/400) entran
  como vinculantes con su año. Los libros oficiales se leen solo en copia. La SET de la red casa con la del F-202 aunque
  no se escriban igual (sin lo que va entre paréntesis, o por su escritura cercana si es una sola), y cada carga nueva
  suma en la media tensión de la SET más cercana a la de su alimentador; si no casa, se dice. Nasca (2026-12-10):
  «Nasca» y «Llipata» frente a «SET AT/MT NAZCA» y «SET AT/MT LLIPATA(Palpa)», con 10 y 23 kV, dejaban fuera sus
  27,4 MVA de cargas nuevas.
- RF-160: (usuario, 2026-12-10: «esto debe aplicarse para cualquier alimentador con una central en intermedio de un
  alimentador») CUANDO un alimentador esté calibrado con una central en su troncal, EL SISTEMA sorteará la escalera
  (RF-51) con su demanda registro a registro, cabecera más central con los signos del balance (021:RF-47) y sin los
  registros de transferencia que no cuentan para su máxima (021:RF-32), y no con su cabecera sola, que es el flujo neto y
  sale negativa cuando la central exporta; SI faltan los medidores de su central o su demanda no se forma, se evaluará a
  su demanda calibrada y se dirá. Caso real: NA205 (Nasca, 2026), 131 de 200 sorteos con factor negativo volvían
  generadoras sus cargas y ninguna obra cumplía; con su demanda, 0 negativos. La base del factor es la demanda del
  registro con que se calibró (021:RF-90).
- RF-161: (Ica, 2026-12-11) SI «Con proyecto» no converge con el bloque nuevo y todos sus alimentadores ya tienen
  obras, ENTONCES EL SISTEMA no parará: conservará las obras (RF-153) y seguirá la escalera desde ellas, reabriendo la
  del alimentador cuya carga impide converger (087:RF-91), hasta que converja; solo añade obras, nunca las rehace ni las
  quita. (Antes decía «revíselo o relance con --rehacer-obras» y el caso quedaba sin converger. Usuario: «nada debe quedar
  parado ni sin converger; todo debe converger, dar solución».)
- RF-162: SI la barra de una carga nueva ya estaba sobre la tensión máxima en «Sin proyecto», por la tensión de su
  fuente, ENTONCES EL SISTEMA no culpará a la variante de esa sobretensión mientras no la suba más de la tolerancia.
- RF-163: (Pisco, 2026-12-12) CUANDO un alimentador vaya a subir la escalera sin ninguna obra aplicada y su escalera ya
  haya elegido antes una alternativa con obras, EL SISTEMA repondrá esas obras y la escalera seguirá desde ellas (RF-154):
  si cumplen, solo se verifican; si no, se buscan otras alternativas sobre lo que existe. SI no se pueden reponer en la
  red de hoy, ENTONCES lo dirá y la escalera empezará sin ellas. (Usuario: «nada debe comenzar de cero si ya existe; solo
  se prueba y, si no cumple, se plantean otras alternativas sobre lo que existe».)
- RF-164: (Pisco, 2026-12-12) CUANDO un banco que puso la escalera no esté en módulos del banco normalizado de la empresa
  (`calibracion.bancos_kvar_por_tension`), EL SISTEMA solo cambiará su capacidad por la normalizada más cercana, al
  menos un módulo, sin rehacer ninguna obra ni subir otra vez la escalera; lo mismo al reponer una elección (RF-163). SI el perfil da
  módulos distintos por tensión y la obra no dice la suya, ENTONCES no lo cambiará. Los bancos del operador no se tocan.
  (Usuario: «existen bancos normalizados en 10 y 22,9 kV; ambos deben ser de 450 kvar»; AL105 tenía 300 kvar.)
- RF-165: (Pisco, 2026-12-12, el usuario ante «284,550 al año»: «¿cuál es su unidad y qué representa?») CUANDO el
  Registro dé el costo de una alternativa de la escalera, EL SISTEMA dirá que es el costo anual equivalente, con la
  moneda del perfil, de qué se compone (anualidad de la inversión, COyM y pérdidas) y su inversión.
- RF-166: (Pisco, 2026-12-12; usuario: «DIgSILENT puede validar todo el sistema en una sola ejecución de flujos… y lo
  hace en segundos») MIENTRAS DIgSILENT evalúa las variantes de una orden, EL SISTEMA leerá una sola vez la red de sus
  alimentadores y los tipos de sus bibliotecas, y los reutilizará en las demás variantes de esa orden.
- RF-167: (Pisco, 2026-12-12: la sección de 61 km de CHI201 se creó tres veces; sus flujos de medida tardaban 2,6 s y la
  orden 159 s) CUANDO una variante cumpla con la máxima, EL SISTEMA medirá su alcance y su primera etapa de sorteos sin
  volver a crearla. La segunda etapa de sorteos y las variantes que no cumplen seguirán como antes.
- RF-168: (Pisco, 2026-12-12: la escalera leía la biblioteca 6 veces, unos 44 s cada una, con «0 creados, 7 ya
  estaban») EL SISTEMA leerá los tipos de las bibliotecas una sola vez por trabajo. Creará los tipos que falten una sola
  vez por cada tensión, salvo que en esa lectura se haya creado alguno.
- RF-169: (usuario, 2026-12-12: «DIgSILENT puede validar todo el sistema en una sola ejecución de flujos, no
  necesariamente por cada alimentador, y lo hace en segundos») CUANDO varios alimentadores del mismo trabajo tengan
  variantes por medir, EL SISTEMA medirá en una misma orden y en un mismo flujo del sistema una variante de cada uno, y
  juzgará cada variante con las barras y los tramos de su alimentador. Un alimentador cuya variante no se pueda juzgar
  así seguirá con su escalera propia. Las tres alternativas por problema y la elección por coste no cambian.
- RF-170: (Pisco, 2026-12-12: la terna de 15,82 km elegida para PA217 se canceló antes de aplicarse y la siguiente corrida
- RF-171: (Pisco, 2026-12-12: la barra de 22,9 kV de la SET de AL209 medida a 24,24 kV en su máxima, 1,0585 p.u.;
  ninguna obra de media la baja, RF-162, y el cierre lo daba fuera de norma) CUANDO la consigna de la red externa de la
  cabecera de un alimentador pase la tensión máxima del perfil, EL SISTEMA propondrá primero la consigna de cabecera
  (019:RF-12) dos tolerancias por debajo del máximo, como operación sin inversión (la toma del transformador de la SET), y
  no dará «ya cumple» mientras esa consigna esté ofrecida y alguna barra quede sobre el máximo; se elige solo si cumple
  con las demás barras dentro de los límites.
- RF-172: (Nasca y Pisco, 2026-12-12: LL204 salió con una sola alternativa porque los bancos bastaban; PI103 midió 8
  variantes que cumplían y quedó con una) CUANDO la escalera de un alimentador termine con menos de tres alternativas
  confirmadas por DIgSILENT, EL SISTEMA la completará hasta tres con las que el oráculo da por buenas y tienen costo,
  marcadas como medidas por el oráculo; la elegida sigue siendo la confirmada. La pasada que aplica la elegida no
  reescribe las alternativas, y el escalón del nivel no se poda por costo mientras no haya una definitiva integral.
- RF-173: (Nasca, 2026-12-12: las obras de LL203, NA203 y NA205 existían apagadas en «Con proyecto») CUANDO se
  verifique «Con proyecto», EL SISTEMA volverá a activar las obras de sus alimentadores que existen en el proyecto y no
  están activas, y lo dirá; no las rehará ni las duplicará.
- RF-174: CUANDO haya que saber de qué alimentador es una obra, EL SISTEMA lo leerá de su nombre completo: la obra de un
  equipo lleva su nombre al final (``Obra_transformador_NA203_SE50324`` es de NA203, y no de NA20 ni de NA2031).
- RF-175: (usuario, 2026-12-12: «las cargabilidades de los trafos o SED no deberían ser juzgatorias, solo
  informativas»; PU203 de Nasca, 1,063 p.u. desde su cabecera a 1,061 y un transformador al 233 %) CUANDO se
  decida qué alimentadores siguen fuera de norma tras el bloque, EL SISTEMA no contará la sobrecarga de los
  transformadores de las SED, que se dice aparte, ni la tensión alta que no pasa la de su cabecera más la
  tolerancia (091:RF-58).
- RF-176: (Pisco, 2026-12-12: CHI201 a 1,063 p.u. con su cabecera a 1,027 subía su escalera en cada corrida sin bajarla;
  el usuario: «si hay sobretensión en barra, solo desactiva el banco, corre el flujo y ve si cumple; ahí se cierra sin
  rehacer nada») CUANDO lo único que deje fuera de norma a un alimentador tras el bloque sea la tensión alta de una barra
  de media (ninguna bajo el mínimo y ningún tramo sobre su límite), EL SISTEMA dejará fuera de servicio sus bancos de
  condensadores en una variación de «Con proyecto» (`Obra_banco_fuera_<alimentador>`), correrá el flujo y, si cumple
  la norma, lo dejará así y lo dirá, sin subir su escalera; si no cumple, los bancos vuelven a servicio y la variación
  recién creada se quita.
- RF-177: (Ica, 2026-12-12: el paso de IN112 a 22,9 kV por una celda en la barra de 22,9 kV de su SET dejó en norma a
  todas sus cargas y se descartó porque sus barras de cabecera quedaban a 1,051-1,057 p.u., la tensión a la que ya trabaja
  esa barra con IN215 e IN216; el usuario: «no es apta esa respuesta») MIENTRAS una variante deje una barra de media sobre
  la tensión máxima sin pasar, más la tolerancia, de la tensión de la barra de la SET de donde sale el alimentador con la
  variante puesta, y esa barra de la SET ya esté sobre la máxima, EL SISTEMA no culpará a la variante de esa sobretensión:
  es la de su fuente y se informa aparte (RF-162). Vale para cualquier obra, también la que cambia el alimentador de barra,
  y también al juzgar los años del horizonte (RF-74).
- RF-178: (Ica, 2026-12-12: IC107 salía con un elevador dedicado de 10/22,9 kV de 20 MVA colgado de la barra de 10 kV de
  SEICA, que no tiene barra de 22,9 kV, y seguía cargando su transformador de 10 kV; el usuario: «para migrar a 22,9 kV
  se debe considerar si la SET tiene barra de 22,9 kV; si no, proponer un trafo de 60/22,9 kV») CUANDO el cambio de nivel
  de un alimentador no encuentre en su SET una barra de la tensión de destino y se conozca el primer nodo de su salida,
  EL SISTEMA propondrá un transformador nuevo de la tensión de alta de la SET (`planificacion.transformador_set.kv_alta`;
  sin ella, 60 kV supuesto y avisado) a la de destino, del menor MVA normalizado de la SET nueva que lleve la corriente de
  salida con el margen de RF-70 bajo la cargabilidad máxima, con su barra de destino y la celda de la salida en ella;
  costeado por MVA (sin costo propio, el del elevador, por confirmar) y de largo plazo. En DIgSILENT, la alta es la barra
  de esa tensión de la SET si el modelo la tiene; si la SET está modelada desde su media, se crea con una red externa de
  los datos de la de cabecera, y se avisa. Sustituye el cambio «con su fuente» de RF-52 y el elevador de RF-61 y RF-62;
  sin el primer nodo, sigue la escalera hasta la SET nueva (RF-53).
- RF-195: (usuario, Chincha, 2026-12-13: «elige obras para los alimentadores que faltan, sin repetir ni rehacer»)
  MIENTRAS «Con proyecto» vaya por el camino del proyecto nuevo (RF-192), CUANDO la huella de la escalera de un
  alimentador no coincida con la guardada, EL SISTEMA reutilizará su resultado «cumple» guardado si trae las mismas
  cargas propias (cuántas y sus kW) y sus obras siguen siendo solo las de su escalera. (Al recrear una carga de PE104
  cambió la huella de todos y CA101, CA105, CA206, PE102 y PE103, ya resueltos, volvían al oráculo y a DIgSILENT.)
- RF-196: (usuario, Chincha, 2026-12-13: «las troncales nuevas con celda deben ser de 120 y 240 mm²») CUANDO la
  escalera pruebe una troncal nueva desde su celda, EL SISTEMA la probará con cada conductor aéreo normalizado del perfil
  (`escalera.secciones_normalizadas`) desde 120 mm², de menor a mayor, y se quedará con el primero que deja la zona en
  norma; sin secciones en el perfil, con el tipo de la troncal. (El expreso tomaba el tipo que más longitud suma en la
  troncal vieja, que puede ser de 70 mm².)
- RF-197: (usuario, Chincha, 2026-12-13, CA101 hacia su cliente grande: «el oráculo debe probar con cambio de sección
  del cable hasta cierto tramo y luego con otra sección hasta otro tramo») CUANDO la escalera pruebe el cambio de sección
  en el camino de una carga nueva, EL SISTEMA probará también la sección escalonada: una sección mayor desde la cabecera
  hasta un tramo y otra menor desde allí hasta la carga, con el corte en un tercio y en dos tercios del camino por su km
  (`CORTES_ESCALONADA`).
- RF-198: (usuario, Chincha, 2026-12-13: «120 mm² hasta cierto tramo y luego otra sección menor, y si no cumple se debe
  plantear con banco con ubicación óptima») DONDE el perfil local ponga un alimentador en `seccion_antes_que_bancos`,
  EL SISTEMA elegirá la variante más barata sin bancos que cumpla; los bancos, en su mejor barra, solo si ninguna sin
  ellos llega a la norma. Sin la clave, la regla general (bancos, sección, terna) no cambia.
- RF-199: CUANDO la escalera salte la troncal nueva desde su celda por las zonas parecidas que no cumplieron (RF-190),
  EL SISTEMA contará solo las medidas con un conductor de la misma sección o mayor; lo que falló con 120 mm² no saltará
  la prueba con 240 mm².
- RF-200: CUANDO la ronda del conjunto encuentre un alimentador con obras propias aplicadas cuya escalera guardada
  terminó en la SET nueva, EL SISTEMA repetirá su escalera desde sus obras (una terna o una troncal nueva en otra
  troncal) antes del alimentador nuevo o la SET nueva; en ningún sistema irá a la SET nueva si una terna o troncal lo resuelve.
- RF-201: EL SISTEMA tomará lo que el operador decide como dado, sin validarlo ni rehacerlo: sus cambios a mano van en
  «Sin proyecto» (la red real, base de todos los casos) y las cargas nuevas que aparta (otro punto de diseño) se
  desactivan en los dos casos. Lo que «Con proyecto» tiene de más frente a «Sin proyecto» son las cargas y obras del
  propio conversor: no se leen como cambios del operador ni cambian la huella de la escalera. Recalibrar un proyecto
  existente (actualizar sus demandas) y seguir con su «Con proyecto» siguen su propio camino, sin pasos que no estén en
  él: lo ya hecho (obras aplicadas, escaleras que terminaron) se respeta sin confirmarlo ni rehacerlo, y solo se trabaja
  lo que falta para cerrar. Un proyecto nuevo desde cero y uno existente que se actualiza o se retoma son caminos
  distintos: lo de uno no se mezcla en el otro. Usuario (Chincha,
  2026-12-15): «todos los cambios hechos en caso sin proyecto son cambios manuales que el conversor no debe validar ni
  rehacer»; leer «Con proyecto» frente a «Sin proyecto» tomó 28 cambios de la terna de CA101 por manuales y reabrió su
  escalera.
- RF-202: CUANDO el alimentador tenga barras de media bajo el límite, EL SISTEMA probará la sección y la terna en
  toda su troncal además de los caminos de sus cargas nuevas. CA101 (Chincha, 2026-12-14): la barra de media del
  cliente fijo al final de la troncal quedaba en 0,893 p.u. y la escalera solo cambiaba la línea de las cargas nuevas.
- RF-203: CUANDO la confirmación conjunta lea «Con proyecto», EL SISTEMA reactivará antes las obras que el espacio da
  por aplicadas y están apagadas, sin rehacerlas ni medirlas, y lo dirá; nunca reactivará una sustituida. Chincha
  (2026-12-15): las de CA101 estaban apagadas, la conjunta no midió y la ronda rehízo su escalera (11 variantes, hora
  y media) para acabar en otra obra.
- RF-204: CUANDO haya cargas nuevas que impiden converger y siguen sin resolver (van a la troncal nueva desde su celda
  o a la SET nueva), EL SISTEMA hará la confirmación conjunta sin ellas y lo dirá; la ronda no reabrirá a los
  alimentadores que ya cumplían por una carga ajena. Chincha (2026-12-15): la de TM105, 1,75 MW al final de 14 km de
  AA 50 y 70 mm², dejaba la conjunta sin converger y CA101, ya confirmado, volvía a su escalera.
- RF-179: ANTES de que el oráculo elija las obras, EL SISTEMA mirará qué alimentadores ya tienen su escalera guardada con
  las mismas cargas (RF-156) y no los incluirá en la elección; sus cargas siguen activas en la red que lee el oráculo.
  Ica (2026-12-13): SM218 tuvo 5 minutos de oráculo (314 s) y luego «su escalera ya terminó con estas mismas cargas: no
  se repite».
- RF-180: CUANDO el alimentador expreso (RF-22) no traiga su tipo de línea, EL SISTEMA le pondrá el que más longitud
  suma en la troncal del alimentador, no el de su primer tramo. Ica (2026-12-13): el expreso de SM218 tomaba la salida
  de la celda (31 m de cable de 70 mm²) para una línea de unos 15 km; la troncal es de 120 mm² en casi toda su longitud.
- RF-181: CUANDO el alimentador expreso medido en DIgSILENT no cumpla solo por tramos sobrecargados, EL SISTEMA
  reforzará esos tramos con el conductor del expreso y lo medirá otra vez antes de retirarlo y pasar a la SET nueva;
  con una tensión fuera de norma, no. Ica (2026-12-13): el expreso de SM218 (17,5 km) solo fallaba por dos tramos de
  cobre de 10 mm² (128 m) junto a la SET, al 153 %, y la zona iba a una SET nueva.
- RF-182: DESPUÉS de construir el alimentador expreso y ANTES de medirlo, EL SISTEMA comprobará en DIgSILENT que
  la línea une la barra de la SET y el nodo de corte, que el interruptor de su celda está cerrado, que su conductor
  tiene la tensión de la barra y tres fases, y que el alimentador nuevo lleva todas las barras de media de la rama y
  ninguna de fuera; con un fallo, no se mide y se dice cuál. Usuario (Ica, 2026-12-13): la troncal nueva desde la celda
  tiene que estar bien modelada, conectada a las SED y tramos de su rama, sin fallos físicos.
- RF-183: EN la comprobación de RF-182, EL SISTEMA verificará que el tramo de entrada de la rama trasladada quedó
  abierto y que ningún otro tramo cerrado une la rama con el resto del alimentador viejo; con una doble conexión, el
  expreso no se mide y se dice por qué tramos. Usuario (Ica, 2026-12-13): la SED que pasa a la troncal nueva no puede
  seguir conectada por la que se traslada.
- RF-184: EN la huella de la escalera de un alimentador (RF-156), EL SISTEMA contará «desde sus obras» solo si el
  alimentador tiene obras propias aplicadas en «Con proyecto», sin el expreso ni la SET nueva, que se retiran antes de
  medir. Ica (2026-12-13): la retoma arrancó con «desde sus obras» por el expreso que dejó una corrida cancelada y la
  escalera de SM218, ya guardada, se repitió entera en DIgSILENT.
- RF-185: CUANDO la confirmación conjunta no cumpla y un alimentador afectado tenga su escalera guardada con la misma
  huella y terminada sin ninguna obra que cumpla (a la SET nueva), EL SISTEMA no lo llevará a las rondas: pasa al
  alimentador nuevo o a la SET nueva. Ica (2026-12-13): cada ronda de SM218 pedía al oráculo su elección (3 min) para
  reutilizar las mismas medidas y llegar a lo mismo.
- RF-186: CUANDO una zona vaya al alimentador expreso, EL SISTEMA probará primero una sola troncal por alimentador: la
  rama desde el ancestro común de sus cargas nuevas, con todas las SED y tramos que cuelgan de él, que pasan al
  alimentador nuevo y se liberan del viejo; solo si esa no deja la zona en norma probará las ramas partidas (RF-6). Usuario
  (Ica, 2026-12-13): SM218 es muy largo y la solución es partirlo con una troncal nueva desde una celda de la misma barra,
  que se lleve las SED de su recorrido y libere la mayor carga; el expreso salía en tres líneas de 15 km, una por carga
  nueva, hasta 2 o 3 barras sin ninguna SED.
- RF-187: ANTES de medir el expreso, EL SISTEMA recorrerá el modelo desde su llegada por lo que conduce (en servicio,
  acopladores cerrados, sin interruptor abierto en sus cubículos), sin cruzar la barra de la SET, y no lo medirá si falta
  una barra de la rama, si alcanza una barra del alimentador viejo fuera de la rama o la cabecera de otro alimentador;
  las SED y cargas que da son las que se trasladan. Ica (2026-12-13): la comprobación pedía las barras al alimentador
  recién creado, que vuelve vacío, y comparaba la rama consigo misma: no podía fallar.
- RF-188: AL medir el expreso de una zona, EL SISTEMA medirá también los alimentadores nuevos que creó y las barras de las
  cargas nuevas de la zona, estén en el alimentador que estén; una barra de carga nueva sin tensión no cumple, y un
  alimentador nuevo que no esté en «Con proyecto» es un error. Ica (2026-12-13): el expreso de SM218 se dio por bueno
  midiendo solo SM218, cuando las cargas nuevas y sus líneas de 15 km ya eran de los alimentadores nuevos.
- RF-189: CUANDO el expreso no se pueda construir (la comprobación de RF-187 lo rechace y se deshaga), EL SISTEMA no lo
  medirá: retira lo que haya quedado y pasa a la opción siguiente con su motivo. Ica (2026-12-13): la troncal de SM218
  rechazada se «midió» sin ella, con la misma tensión que sin obra.
- RF-190: (usuario, 2026-12-13: «los arreglos que se hacen en un sistema, para todos») EL SISTEMA guardará, por máquina y
  sin nombres, cada expreso medido en DIgSILENT (su forma, troncal única o ramas partidas, los kW de las cargas nuevas de
  su zona y si la dejó en norma), de cualquier sistema o empresa; CUANDO la troncal única no haya cumplido en zonas
  parecidas (entre la mitad y el doble de kW) de al menos dos alimentadores y en ninguna haya cumplido, la zona irá
  directamente a las ramas partidas y lo dirá. Lo que no se pudo plantear ni construir no cuenta. Ica: la troncal única
  de SM218 (4,8 MW) se construyó, verificó y midió para no cumplir; las ramas partidas sí.
- RF-191: (usuario, 2026-12-13: «la baja tensión es solo informativa; genera errores y faltas que dicen que no
  cumple») CUANDO la barra de una carga nueva sea de baja tensión (una ampliación colgada de la barra de baja de su SED),
  EL SISTEMA la juzgará en toda medida con la tensión de la barra de media de esa SED, y ninguna barra de baja entrará en
  el criterio. Solo la escalera la pasaba a la de media; la medida del expreso, la del año de problemas y la
  confirmación la dejaban sin tensión, y «queda a ? p.u.» la daba por no cumple.
- RF-192: (usuario, 2026-12-13: «no modifiques el flujo del existente o actualización; crea un nuevo flujo para este
  nuevo proyecto, pero no los mezcles: cada uno debe tener su propio camino») CUANDO la orden de un sistema convierta e
  importe su proyecto desde cero, o retome uno cuya conversión anterior, del mismo proyecto, ya fue así, EL SISTEMA
  anotará su conversión con origen «nuevo» y su «Con proyecto» irá por el camino del proyecto nuevo: DIgSILENT valida
  solo las alternativas buenas del oráculo (087:RF-105), el alimentador se cierra con una confirmada y las demás del
  oráculo (098:RF-65) y la troncal única sin éxito en zonas parecidas se salta (RF-190). El proyecto existente, la
  actualización por diferencias, la recalibración y el proyecto propio de DIgSILENT (018:RF-25) seguirán su camino de
  siempre, sin cambios (RF-190 apunta igual lo que mide); el camino se fija solo mientras dura ese «Con proyecto», aunque
  falle, y no pasa al siguiente sistema de la cola (022:RF-137).
- RF-193: (Chincha, 2026-12-13) CUANDO se retome «Con proyecto», EL SISTEMA dará por hecha la escalera guardada de un
  alimentador cuyo resultado «cumple» se guardó con la huella sin obras si las únicas obras que tiene son las que puso
  esa escalera hasta guardarlo; una obra de otro origen o puesta después repite la escalera. (Al aplicar su obra,
  «desde sus obras» pasaba a contar, RF-184, y la retoma habría repetido CA101, CA105, PE102 y PE103.)
- RF-194: (usuario, Chincha 2026-12-13: «que cada cosa se haga en el caso que le corresponde, no mezcles nada de nada»; «DIgSILENT solo prueba obras, nada más») MIENTRAS el proyecto vaya por su propio camino (RF-192), EL SISTEMA armará «Con cargas» como copia de «Sin proyecto» calibrado, con todas las cargas del bloque una sola vez, verificadas y sin duplicados, y «Con proyecto» como copia de «Con cargas»; en «Con proyecto» no repondrá cargas, no las verificará ni buscará la que no converge sola: solo pondrá y probará obras. El existente, la actualización y la recalibración siguen como hasta ahora.
- Amplía la escalera de la 025 (RF-44 a RF-77): allí una obra para todas las cargas; aquí carga a
  carga y, cuando ya no cabe, la SET nueva. Reutiliza sus variantes, sorteos y costos.
- Usa la tasa de crecimiento de la 029 y las cargas nuevas sin duplicados de la 040.
- Las aperturas reutilizan el enlace y el corte de tramos de la 016.

## Fuera de alcance

- La línea de alta hasta la SET nueva y la ampliación de la transmisión: la SET nueva es una red
  externa con los datos de la actual (usuario, 2026-10-31).
- Comprar el terreno: el punto es el óptimo eléctrico.

## Criterios de finalización

- `grep -rnoE "042:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-14.
- NA293 + NA295 desde la web: cada carga nueva con su destino; la red existente con obras que
  cumplen; la SET nueva con su punto, su potencia de diseño a 30 años y sus alimentadores, y
  «Con proyecto» convergiendo dentro de los límites de tensión.
