# Spec 108 — Estudio de costos del VAD con la empresa modelo eficiente

Estado: cumplida (2026-12-09: todas sus tareas cerradas; T67 con la pestaña «Estudio VNR» por la web; T83 cerrada por funcionalidad, el VNR total con las partidas sin costo en el SICODI vigente declaradas, RF-156 a RF-160 con T87 a T91; RF-151 a RF-155 con T81, T82 y T84 a T86) · (2026-12-06: el procedimiento del TdR desde el espacio, RF-35 a RF-47 con T39 a T45; T38, la conexión con el motor por año de la 030, cerrada el 2026-12-09) · (2026-12-05: RF-27 y RF-28 con T33 y T34; las obras del PIDE con su año de entrada, RF-29 a RF-34) · antes cumplida (2026-11-28: todas sus tareas cerradas; la T13, opcional por orden del usuario) · Fecha: 2026-11-14 · Origen: Plan Maestro v1.6, BP-18, y orden del usuario del 2026-11-14:
«haz nuevos spec». G0: `D:/csg/G0_PLAN_MAESTRO/D/D_FILAS_BP.md` y `MATRIZ_PIDE_NORMA_FORMULA_VARIABLE.md`.

## Contexto y objetivo
Osinergmin fija el VAD por grupos de empresas: grupo 1, 2026–2030; grupo 2, 2027–2031. Los términos de referencia
están en la RCD 174-2025-OS/CD y la 033-2026-OS/CD. El estudio se hace en cuatro etapas: recopilación, empresa modelo
eficiente, cargos adicionales y VAD. Sus anexos piden la caracterización de la carga (anexo 4), el modelo geométrico
urbano (anexo 5) y el modelo georreferenciado rural, que **conserva la traza real de MT/BT** y las SED reales (anexo 6).
G0 encontró que el conversor solo lee el VNR (RCD 184-2026) y cita el TdR en comentarios: no hay ningún flujo VAD. El
conversor ya tiene lo que el anexo 6 necesita (trazas reales, SED y demanda medida), pero **VNR real ≠ red óptima de la
empresa modelo**: esta spec crea ese cálculo separado.

## Usuarios / actores
- Equipo de regulación de la concesionaria que prepara su estudio de costos.
- Revisor que reproduce los libros.

## Historias de usuario
- H1: Como regulación, quiero armar la empresa modelo de un sistema típico desde el inventario VNR y la demanda
  medida, conservando las trazas reales en el modelo rural, para sustentar los costos del estudio.
- H2: Como revisor, quiero cada tabla del estudio con la fuente, la versión del TdR y la fórmula de cada celda.

## Requisitos funcionales (EARS)
- RF-1: EL SISTEMA guardará el estudio VAD aparte del PIDE y del PIT, con su grupo, su periodo y su empresa.
- RF-2: CUANDO el operador cargue el inventario VNR, las tablas técnicas, comerciales y contables y los costos de un
  sistema, EL SISTEMA validará cada tabla contra el formato del anexo 2 vigente, con sus unidades y su periodo.
- RF-3: SI una tabla obligatoria falta o trae unidades distintas de las del anexo, ENTONCES EL SISTEMA lo dirá por
  tabla y campo, sin rellenarla.
- RF-4: EL SISTEMA caracterizará la carga del sistema (factor de carga, simultaneidad y curvas MT/BT) desde la
  medición del conversor, según el anexo 4.
- RF-5: CUANDO se arme el modelo georreferenciado rural, EL SISTEMA usará las trazas MT/BT, las longitudes y las SED
  reales del VNR sin alterar ningún vértice, y distinguirá la troncal de las derivaciones.
- RF-6: CUANDO se arme el modelo geométrico urbano, EL SISTEMA elegirá la red adaptada por densidad de carga según el
  anexo 5.
- RF-7: EL SISTEMA dimensionará la red de la empresa modelo (conductor, transformación y pérdidas) con el motor
  físico, y nunca dará como costo estándar el costo real del VNR sin ese cálculo.
- RF-8: EL SISTEMA calculará el COyM técnico (anexo 7), las pérdidas estándar y el balance de potencia y energía por
  sistema y tensión.
- RF-9: EL SISTEMA guardará con cada fórmula y cada parámetro el anexo, la versión del TdR, su estado jurídico y la
  moneda, con el IGV incluido o excluido según lo exija el anexo.
- RF-10: SI el TdR aplicable al grupo o al periodo no está registrado como vigente, ENTONCES EL SISTEMA no emitirá
  el estudio como conforme.
- RF-11: CUANDO se emitan los entregables, EL SISTEMA generará las tablas A y B en Excel con sus fórmulas, los mapas
  de densidad (anexo 9) y el manifiesto de fuentes con sus huellas.
- Aclaración de RF-11 (2026-11-14): entre los entregables están las Tablas de Resultados que liste el TdR registrado
  (numeral 9), una hoja por tabla, en el orden y con el título del registro y con las filas por sistema eléctrico. El
  número de tablas no está fijado: lo da el registro (el TdR del periodo 2026-2030 lista 16). Una tabla sin datos se
  entrega como hueco nombrado, nunca vacía en silencio. Absorbe el RF-16 propuesto en el inventario de entregables de
  Osinergmin (veredicto 7e del 2026-11-14).
- Aclaración de RF-11 (2026-11-15, T9 y T10): las «tablas A y B» son los Formatos A y Formatos B del anexo 2: el informe
  del estudio incluye «los Formatos del Anexo N° 2 (Formatos A y Formatos B)» (numeral 9 del anexo de los TdR
  registrado, línea 3418 de la copia de texto de sha256 48ea8cf4…), con el prefijo «A» para la información de la
  empresa y el «B» para la empresa modelo (líneas 2741-2745). Cada celda calculada lleva la fórmula de Excel traducida
  de la fórmula transcrita del anexo 2; un total sin fórmula transcrita, o una fórmula que no se traduce sin suponer,
  queda como hueco nombrado, sin valor. El TdR publica los formatos dentro del PDF, sin libro Excel modelo. El
  anexo 9 fija las entidades y sus campos (nombre, orden, tipo, ancho y decimales), no nombres de carpetas ni de
  ficheros: cada entidad se entrega en un fichero con su nombre.
- RF-12: EL SISTEMA registrará las observaciones del regulador con su respuesta y la tabla o el cálculo al que
  afectan.
- Aclaración de RF-12 (2026-11-14): con las observaciones respondidas, EL SISTEMA generará el Informe Definitivo con
  los documentos que liste el TdR registrado (numeral 9.2), y en el informe de respuestas cada respuesta llevará su
  sustento y la tabla o el cálculo que cambió. Absorbe el RF-20 propuesto en el inventario (veredicto 7e).
- RF-13: EL SISTEMA no tendrá valores de una empresa, de un sistema típico ni de un periodo en el código (P13).
- RF-14: EL SISTEMA generará el Informe de Resultados Relevantes con los apartados del anexo 3 del TdR registrado.
- RF-15: EL SISTEMA generará el Informe del Estudio con la estructura del numeral 9 del TdR registrado, en Word y en
  un PDF integrado.
- RF-16: EL SISTEMA calculará el cargo fijo y el VAD de cada nivel de tensión, con las variantes, las fórmulas y los
  coeficientes del numeral 8 del TdR registrado, y también el factor de economía de escala y la fórmula de reajuste.
- RF-17: DONDE el estudio declare la empresa dentro del ámbito del FONAFE, EL SISTEMA incorporará al VAD la inversión,
  el COyM y la demanda del PIDE aprobado que le entregue la spec 072, con la fórmula del TdR registrado.
- RF-18: EL SISTEMA verificará la calidad de servicio de la empresa modelo con los indicadores y los límites del
  registro normativo, y dirá qué indicador no cumple.
- RF-19: EL SISTEMA dimensionará el VNR no eléctrico y los costos comerciales, indirectos y adicionales de la empresa
  modelo por los rubros del TdR registrado, y el costo real solo entrará como referencia rotulada.
- RF-20: EL SISTEMA registrará la «Guía de Elaboración del VNR de las Instalaciones de Distribución Eléctrica» (RCD
  232-2017-OS/CD) con su vigencia según su art. 2, y cada regla del cálculo del VNR citará su artículo o anexo; las
  tablas de equivalencia del Anexo 6 saldrán del texto oficial con su huella, nunca escritas a mano.
- RF-21: CUANDO el operador pida la zonificación de una concesión, EL SISTEMA calculará la densidad de carga por
  cuadrículas UTM de 1000, 500 y 250 m con la máxima demanda de las SED del año previo, asignará las zonas de la Tabla
  N° 1 del art. 22, aplicará la zona predominante a la cuadrícula aislada, eliminará las de densidad cero y dará un
  mapa de MT (todas las SED) y otro de BT (las SED de uso no industrial).
- RF-22: EL SISTEMA adaptará el metrado de cada instalación eléctrica con los criterios de su sector típico, su zona y
  su ambiente (arts. 23 a 44), y con las tablas del Anexo 6 para el cambio de tensión y de tecnología; cada tramo
  conservará su metrado existente junto al adaptado y la regla que lo cambió.
- RF-23: EL SISTEMA calculará el VNR al 31 de diciembre del año que corresponda como VNR = MIE × CEIE + MINE × CINE
  (art. 17.2), con los costos estándar de inversión de la última fijación (art. 12.1) tomados del libro SICODI
  registrado (`CSG_SICODI`); una instalación sin costo estándar quedará como hueco nombrado, nunca como cero.
- RF-24: EL SISTEMA entregará el VNR en los formatos de valorización y metrados del Anexo 5 (A1, B1, C1 y D1). El VNR
  adaptado de las instalaciones reales es la entrada de la verificación de la TIR de la empresa (arts. 70 y 71 de la
  LCE, citados por la RCD 232-2017) y se contrasta con el costo estándar de la empresa modelo con su anualidad
  calculada con los mismos factores del VAD; el aVNR del VAD sigue saliendo de la empresa modelo, nunca del VNR real.
- RF-25: CUANDO el operador cargue dos inventarios VNR consecutivos de una empresa, EL SISTEMA determinará las altas y
  bajas del año (art. 18) por instalación y su efecto en el VNR.
- RF-26: EL SISTEMA ofrecerá el estudio del VAD en su pestaña de la web, «Estudio VAD», como el VNR y el PIT: crear el
  estudio, subir el caso y armar la empresa modelo como trabajo con el estado de cada sistema, registrar y responder las
  observaciones del regulador, armar el Informe Definitivo como trabajo con cada documento sin fuente nombrado como
  hueco, y descargar las salidas del estudio. Cada ruta de la web del VAD tendrá su control en la pantalla. Sin estudios,
  la pestaña no enseña una lista vacía y dice qué falta para crear el primero.
- RF-27: (prueba con otras empresas del 2026-12-05: el estudio VNR de una red VNR-GIS se cortaba entero con «Anexo 6 (MT)
  sin equivalencia de n2xsy 185 mm2 en NA2XSY», porque la tabla trae ese material en 150 y 240 mm2 y no en 185) SI la
  sección de un tramo no tiene fila en las tablas del Anexo 6 de su material, ENTONCES EL SISTEMA lo adaptará con la fila
  de la sección normalizada inmediata superior de ese material (la mayor si ninguna la supera) y lo dirá en la regla del
  tramo; un material que el Anexo 6 no trae seguirá siendo un error con su nombre.
- RF-28: (prueba con otras empresas del 2026-12-05: el estudio VNR se cortaba entero con «Anexo 6 (MT) sin equivalencia
  de aa protegido 120 mm2 en AA Desnudo»: el Anexo 2 codifica el AA protegido y el Anexo 6 no trae su fila) SI un tramo
  no tiene equivalencia en el Anexo 6, ENTONCES EL SISTEMA lo conservará con lo instalado («siempre y cuando exista la
  equivalencia respectiva», art. 23.6), lo valorizará con su código del Anexo 2, lo nombrará en los huecos del estudio y
  seguirá con los demás tramos.
- RF-29: CUANDO el PIDE aprobado llegue con sus obras (contrato `pide_vad_v2`), EL SISTEMA leerá de cada obra su
  nombre, su año de entrada, su costo, su nivel de tensión y su alimentador o sistema, y rechazará nombrando el campo la
  obra sin año base del plan, con un año negativo, un costo negativo o un nivel que el PIDE no trae.
- RF-30: EL SISTEMA sumará cada obra a la anualidad del VNR adicional solo desde su año de entrada y mientras dure su
  vida útil, nunca en los años anteriores.
- RF-31: EL SISTEMA calculará la anualidad de cada obra con la tasa y la vida útil del registro normativo, y SI alguna
  falta o no obliga, ENTONCES no dará anualidad y nombrará la regla.
- RF-32: EL SISTEMA no sumará a la anualidad del PIDE la obra que el estudio declara reconocida en el VAD de la empresa
  modelo ni la que entra hasta el corte del VNR, y rechazará la misma obra dos veces.
- RF-33: CUANDO el estudio declare el corte del VNR, EL SISTEMA nombrará en el informe, con su año, cada obra del PIDE
  que entra después de ese corte y que por eso no está en el VNR, sin cambiar el VNR.
- RF-34: EL SISTEMA dará, para la TIR, la inversión de cada año con el costo de las obras que entran ese año y, con el VNR
  real, el VNR de cada año con las obras en servicio.
- RF-35: CUANDO el operador cree un estudio, EL SISTEMA tomará su periodo de la regla del grupo (`vad.grupo.N.periodo`)
  del TdR elegido en la biblioteca normativa, sin que el operador lo escriba.
- RF-36: SI el periodo que se da no es el que el TdR registra para el grupo, o el TdR no registra el grupo, ENTONCES EL
  SISTEMA rechazará el estudio nombrando la regla del grupo y, si existe, el periodo registrado.
- RF-37: EL SISTEMA ofrecerá como TdR del estudio solo las normas de la biblioteca normativa que registran grupos de
  fijación del VAD, cada una con su acto, su versión, su estado jurídico, si obliga en la fecha y el periodo de cada
  grupo con su cita.
- RF-38: EL SISTEMA leerá el TdR del VAD, sus grupos, sus etapas y sus anexos de la biblioteca normativa del conversor
  (la base que viaja con el programa y la capa del usuario), de modo que una norma que el usuario añade o actualiza en
  la biblioteca la use el estudio sin cambiar el código.
- RF-39: EL SISTEMA tendrá registradas las cuatro etapas del estudio (numeral 4.1 del TdR: recopilación de la
  información, empresa modelo eficiente, cargos adicionales y determinación del VAD) con el alcance de cada una y su cita,
  y SI la biblioteca no trae esa regla, ENTONCES el procedimiento la nombrará como hueco, sin suponer las etapas.
- RF-40: CUANDO el operador arme la empresa modelo desde el espacio, EL SISTEMA armará el caso con los sistemas
  eléctricos de la red convertida del espacio y con las fuentes vinculadas del VAD de `config/modulos/vinculos.json`, y
  el caso empaquetado en zip quedará como alternativa.
- RF-41: EL SISTEMA dirá, por cada formato del Anexo 2 y por cada paso de la empresa modelo, de qué fuente vinculada del
  espacio sale y si está, y nombrará como hueco el que no tiene fuente vinculada o cuya fuente falta, sin rellenarlo.
- RF-42: SI el espacio no tiene su red convertida con sistemas eléctricos, ENTONCES EL SISTEMA rechazará el armado desde
  el espacio antes de encolarlo, nombrando lo que falta.
- RF-43: EL SISTEMA enseñará en la pestaña «Estudio VAD» las cuatro etapas del TdR en su orden, cada una con su estado
  (sin empezar, incompleta o completa) y lo que le falta, sacado del armado, de la línea y de las fuentes del espacio.
- RF-44: CUANDO lleguen las obras del motor por año de la spec 030, EL SISTEMA armará con ellas el PIDE `pide_vad_v2`
  solo si cada obra trae su costo y su nivel de tensión, y SI alguna no los trae, ENTONCES nombrará la obra y el campo
  que falta, sin inventarlo.
- RF-45: CUANDO el asistente responda cómo se elabora el VAD, EL SISTEMA seguirá las cuatro etapas de la regla
  `vad.etapas` de la biblioteca, en su orden, cada paso con su numeral del TdR y la cita de esa regla, que la biblioteca
  verifica; el corpus normativo del asistente contendrá ese fragmento con sus numerales, y SI la regla falta, ENTONCES
  la metodología lo dirá como hueco.
- RF-46: EL SISTEMA tendrá registrada en la biblioteca la norma de los Sectores de Distribución Típicos de las fijaciones
  del VAD de los años 2026 y 2027, con su estado, vigencia y huella, y cada artículo que el VAD usa (sectores, SER,
  calificación, indicadores y niveles del Anexo) como una regla con su texto literal y su cita.
- RF-47: CUANDO el espacio tenga el inventario del expediente VNR-GIS de la empresa (contrato `inventario_vnr_v1`: por
  sistema típico y elemento, su código VNR, cantidad, unidad y traza, con la huella del expediente y el VNR de
  referencia), EL SISTEMA armará el caso del VAD desde el espacio con sus sistemas y su inventario, y el inventario del
  Anexo 2 y el modelo rural georreferenciado lo tendrán por fuente; SI no lo tiene, ENTONCES lo dirá como fuente que
  falta, y SI el inventario no cumple el contrato, ENTONCES lo rechazará nombrando el sistema, el elemento y la clave,
  sin rellenar nada.

- RF-48 a RF-59: no se usan; la ampliación del VAD (2026-12-06) llegó hasta el RF-47 y la del VNR empieza en RF-60.
- RF-60: EL SISTEMA tendrá en la biblioteca normativa, con su cita literal, las reglas del procedimiento de la Guía que
  usa el estudio VNR: identificadores (art. 9.3), datos de altas y bajas (art. 9.5), zonas UTM (art. 9.6), validación
  previa (art. 11.2), etapas (art. 14), etapas de altas y bajas (art. 18), fecha de corte y plazo (art. 19.2) y formatos
  (art. 20.2); SI falta una, ENTONCES el paso que la usa será un hueco que la nombra.
- RF-61: EL SISTEMA mostrará en la pestaña «Estudio VNR» la secuencia de la Guía, paso a paso con su numeral y su estado
  (hecho, falta, hueco o del regulador), según lo que el espacio tiene.
- RF-62: CUANDO el operador dé el año de remisión, EL SISTEMA sacará de él la fecha de corte (31 de diciembre del año
  anterior), el plazo (último día hábil de febrero) y el periodo de altas y bajas, según el art. 19.2.
- RF-63: EL SISTEMA tomará del espacio, sin pedirlos a mano, la red, el SICODI vigente con su resolución, el sector típico
  que declara el inventario y, en el segundo estudio, la moneda del primero; SI el inventario no declara un solo sector
  del SICODI, ENTONCES lo pedirá nombrando los dos.
- RF-64: ANTES de calcular, EL SISTEMA validará el inventario con los arts. 9.3 (identificadores únicos) y 9.6 (una sola
  zona UTM 17, 18 o 19) y entregará sus incidencias con el estudio.
- RF-65: CUANDO haya un inventario anterior, EL SISTEMA determinará las altas, bajas y modificaciones del año por
  instalación (art. 18) con la misma tabla de costos y entregará su libro.
- RF-66: EL SISTEMA entregará los cuatro formatos del art. 20.2 (A1, B1, C1 y D1); sin los costos de la empresa, las filas
  del D1 serán huecos que citan el art. 12.1.
- RF-67: EL SISTEMA comparará el VNR calculado con el VNR aprobado vigente registrado como antecedente (spec 116).
- RF-68: EL SISTEMA archivará el inventario de cada estudio por su fecha de corte y su huella, uno por corte, para las
  altas y bajas del año siguiente.
- RF-69: EL SISTEMA tendrá en la biblioteca normativa la Guía entera artículo por artículo (sus 49 artículos y las
  disposiciones transitorias) con su texto literal, numeral, vigencia y huella, generada desde el texto oficial; SI los
  números de los artículos no van seguidos, ENTONCES el generador parará.
- RF-70: EL SISTEMA dará al asistente (corpus y metodología del entregable) los artículos de la Guía y la secuencia del
  VNR, y a «¿Cómo se elabora el VNR según la normativa vigente?» responderá con los pasos de la Guía, cada uno con la
  clave de su regla y su numeral.
- RF-71: (orden del usuario del 2026-12-06: «el estudio de VNR se debe hacer con las redes de VNR-GIS … con el expediente
  completo») EL SISTEMA leerá el expediente VNR-GIS completo, la base de la red y la de parámetros, cada elemento de su
  tabla buscada por sus campos: red MT y BT con sus neutros y su alumbrado, SED, estructuras, equipos, luminarias, control
  del alumbrado y suministros, con su código VNR, cantidad, unidad, estado y la traza a su tabla y fila, y lo dejará en el
  espacio para el estudio VNR y el VAD; lo proyectado y lo retirado no se valorizan (arts. 9.5 y 18).
- RF-72: EL SISTEMA reconocerá cada código con la base de parámetros del expediente (`admCodigosNorma` y sus
  subcomponentes) y con el Anexo 2: un código del Anexo 2 sin material y sección que adaptar se valorizará con su código,
  y uno que no esté en ninguno de los dos será un hueco con su tabla y sus filas.
- RF-73: EL SISTEMA dirá qué tablas de cada base lee y cuáles no, y cotejará lo que suma por subcomponente con el metrado
  que consolidó el propio VNR-GIS (`vnrMetradoPreIE`).
- RF-74: CUANDO el espacio tenga el expediente, EL SISTEMA hará el estudio VNR con él (la red del simulador queda para la
  validación) y valorizará también las estructuras, los equipos, el alumbrado y los suministros; un equipo sin regla de
  adaptación para su sector se conservará con su código (art. 23.6). El resultado dirá de dónde salió el inventario.
- RF-75: EL SISTEMA leerá el `.bak` por la primera vía disponible (la instancia de SQL Server, SQL Server Express LocalDB
  o la copia abierta en SQLite con la huella del `.bak`, que deja cada lectura con motor), con la misma salida por las
  tres, y dirá la vía; SI no hay ninguna, ENTONCES dirá qué instalar, sin instalar nada.
- RF-76: EL SISTEMA expondrá al VAD el inventario del expediente por sistema y elemento, con código, cantidad, unidad,
  traza y huella, y el VNR con el SICODI de todo el expediente o de los sistemas pedidos.
- RF-77: EL SISTEMA tomará la franja costera del ambiente corrosivo (art. 22.1) del perfil de la empresa
  (`vnr.franja_costera`: línea de costa, departamento y provincia); sin ella no supondrá ninguna costa y lo dirá como
  hueco.
- RF-78: CUANDO se estudie el VNR con el expediente VNR-GIS completo, EL SISTEMA dejará en el espacio el inventario en el
  contrato que lee el VAD (RF-47): por sistema con su sector típico, cada elemento con su código VNR, cantidad, unidad
  y traza, los tramos con su LineString, y el VNR total del estudio; un tramo sin traza no pasa y se cuenta como hueco.
  Las dos tarjetas del 2026-12-06 escribían `expediente_vnr_v1` y leían `inventario_vnr_v1`: el VAD nunca veía el
  expediente.
- RF-79: EL SISTEMA no valorizará lo que el expediente marca como de terceros (`Propiedad` «T») en la red MT y BT, las
  SED, las estructuras, los equipos y el alumbrado; lo contará como excluido por su propiedad. Entre tablas con los
  mismos campos leerá la que tiene filas (RF-73). Expediente real de la empresa de prueba (2026-12-07): con lo de
  terceros, la red aérea MT (1101) daba 3 934,6 km frente a 2 703,1 km de `vnrMetradoPreIE`; sin ello, lo mismo en
  1101, 1201, 1301 a 1304, 1401, 2101 a 2501 y la red BT. El suministro no se filtra: sus 276 235 filas son «T» y el
  metrado no trae su subcomponente con que cotejarlo.

### La Guía del VNR y los TdR del VAD completos, unidad por unidad (2026-12-08)

Usuario, 2026-12-08, tras pedir lo mismo para el PIDE y el PIT: «haz lo mismo para VNR y VAD». La biblioteca tenía 95
reglas sueltas de la Guía del VNR y las de los anexos de los TdR que el código usa; nada decía qué parte quedaba fuera.

- RF-80: EL SISTEMA tendrá en la biblioteca normativa, completas y con su texto literal, sus líneas y su página: la Guía
  de Elaboración del VNR (RCD 232-2017-OS/CD: cada artículo, numeral, enumeración, literal, disposición transitoria,
  anexo con sus numerales y formato) y el Anexo de los TdR del Estudio de Costos del VAD vigente (cada sección con la
  numeración de su índice, literal, enumeración y anexo), generadas desde la copia de texto registrada y comprobada su
  huella; la relación de empresas de los TdR no se copia (la declara cada perfil). SI la copia no es la registrada o
  falta una unidad que la norma enumera, ENTONCES no se regenerarán y dirá por qué.
- RF-81: EL SISTEMA tendrá, para cada una de las dos, una matriz de cobertura con una fila por unidad de RF-80, con los
  mismos estados y la misma comprobación que la 072:RF-121 (las tareas de lo que falta, en esta spec).
- RF-82: CUANDO se abre un estudio del VAD, EL SISTEMA dirá las fechas límite del numeral 10 de los TdR, de la regla
  `vad.plazos.entrega` con su cita: el Informe del Estudio, el primer día útil de mayo del año de su grupo; el Informe
  Definitivo, el décimo día útil desde la recepción de las observaciones registradas (sin observaciones, «sin fecha:
  falta la recepción de las observaciones»). Sin calendario de feriados registrado, día útil es de lunes a viernes, y
  se dice.
- RF-83: CUANDO el expediente VNR-GIS declare el sector típico de cada sistema eléctrico (`CodSectorTipico`), EL
  SISTEMA adaptará cada sistema con los criterios del capítulo de la Guía de su sector (arts. 23 a 42) y lo valorizará
  con ese sector del SICODI, sin pedir uno solo al operador; el capítulo saldrá de la norma de sectores típicos vigente
  al corte (`vad.sectores_tipicos`, por su descripción). SI un sistema no declara sector, el SICODI no trae el suyo o la
  norma no lo describe, ENTONCES ese sistema no se adaptará ni se valorizará, quedará como hueco con su nombre y el VNR
  de la empresa no tendrá total. Revisión de la Guía del 2026-12-08: la web pedía un sector para todo el inventario.
- RF-84: EL SISTEMA medirá el tope de red subterránea del sector urbano de media y baja densidad, 14 % en MT (art.
  28.7) y 2 % en BT (art. 31.3), sobre los tramos de cada sistema eléctrico por separado, no sobre toda la empresa.
- RF-85: EL SISTEMA escribirá en el libro de formatos el A1 de la empresa, un B1 por cada sector típico con lo de sus
  sistemas y un C1 por cada sistema eléctrico con lo suyo (art. 20.2 y Anexo 5), cada uno con su ámbito.
- RF-86: EL SISTEMA zonificará (art. 22) con las SED de todos los sistemas del área de concesión y con las de terceros
  (`Propiedad` «T»), con su punto y su máxima demanda (arts. 22.4 y 22.8 num. 1), aunque estas no se valoricen (RF-79).
- RF-87: CUANDO el estudio VNR se lance desde la web con el expediente que declara el sector de cada sistema, EL
  SISTEMA no pedirá el sector típico y dirá en el resultado cada sistema con su sector típico, el del SICODI, su
  capítulo de la Guía con la cita de la norma, su VNR y sus tramos; las altas y bajas (art. 18) irán por sistema, con
  el sector de cada uno.
- RF-88: EL SISTEMA tendrá en la biblioteca normativa, con su cita literal, su página y sus líneas de los TdR, cada
  número de los cargos adicionales de la etapa III: la tasa (remisión a la del art. 79 de la LCE), el tope de la
  innovación (1 % de los ingresos del año anterior), sus 4 años, las fórmulas del VPRA y del cargo, el contenido de la
  memoria técnica, el tope del 5 % del VADMT, el valor unitario de la ENS, el seguimiento desde el tercer año, el
  horizonte de 30 años y la vida de 15 años del medidor, la fórmula del B/C, el cronograma de 8 años y el
  reconocimiento del SMI. SI falta una o no obliga, ENTONCES el rubro que la usa quedará sin calcular con un hueco que
  la nombra.
- RF-89: CUANDO el estudio trae, por sistema eléctrico, el SAIFI y el SAIDI reales del año anterior, sus valores
  objetivo de cada año del periodo, la inversión del Cuadro N° 22, el COyM del Cuadro N° 23 y la remuneración anual del
  VADMT, EL SISTEMA propondrá el factor de reajuste FR = 1 + C/R, con C la anualidad de la inversión (tasa y vida útil
  del registro) más el COyM y R esa remuneración, y dirá que lo determina Osinergmin.
- RF-90: SI los valores objetivo no son uno por año del periodo, alguno es peor que el real, el del último año no
  mejora ni el SAIFI ni el SAIDI, o C supera el tope registrado del VADMT, ENTONCES EL SISTEMA no dará factor para ese
  sistema y nombrará el motivo; sin la propuesta de calidad, el rubro será un hueco nombrado.
- RF-91: DONDE el estudio declara la energía anual del sistema, EL SISTEMA valorará la ENS evitada (reducción del SAIDI
  por la energía entre 8760 h) con el valor unitario registrado; DONDE la empresa está en el ámbito del FONAFE, listará
  los proyectos del PIDE que la propuesta de calidad declara para retirarlos de la anualidad del PIDE.
- RF-92: CUANDO el estudio trae el plan SMI con sus zonas de despliegue (código, lista de SED, cronograma de medidores
  de hasta 8 años y Cuadros N° 4, 5 y 6), EL SISTEMA calculará el B/C a 30 años de cada zona y de la concesión con la
  tasa registrada, reponiendo los medidores a su vida útil, priorizará las zonas por B/C y nombrará como no conveniente
  la de B/C menor que 1; una zona sin SED o con un cronograma más largo no se evaluará y dirá por qué.
- RF-93: EL SISTEMA propondrá el costo anual por medidor de cada zona (inversión por el FRC a la vida del medidor más
  su OyM) y lo reconocido de cada año solo por los medidores de zonas convenientes que la empresa declara en operación
  comercial con conformidad; sin ninguno, cero con su motivo; más medidores en operación que instalados se rechazan.
- RF-94: CUANDO el estudio trae los proyectos de innovación tecnológica y/o eficiencia energética, EL SISTEMA validará
  la memoria técnica de cada uno (y en los de eficiencia, la reducción de los costos de generación), calculará su VPRA
  con la fórmula registrada, los ordenará por TIR y VAN en la hoja consolidada, reconocerá hasta el tope de los
  ingresos del año anterior y dará el cargo por nivel de tensión (VPRA / POT_NT-0), propuesto y el de los aprobados; SI
  a un proyecto le falta un campo, no cabe en el tope o está también en el PIDE de una empresa del FONAFE, ENTONCES no
  entrará y se dirá por qué.
- RF-95: CUANDO el caso trae los cargos adicionales del estudio, EL SISTEMA los calculará como paso de la línea del VAD,
  dejará su resultado y sus cifras en el apartado del VAD adicional por proyectos del Informe de Resultados Relevantes,
  y el procedimiento del TdR dejará de nombrar como pendiente cada rubro calculado; el que no, seguirá con su hueco.

Adaptación de las instalaciones por la Guía del VNR (T73; arts. 22 a 44 y Anexos 4 y 6 de la RCD 232-2017-OS/CD):

- RF-110: CUANDO se zonifica con el expediente VNR-GIS, EL SISTEMA tomará como demanda de cada SED su máxima del
  diagrama de carga o, sin él, la del servicio particular (``MaxDemSP``) más la del alumbrado de sus luminarias con el
  factor registrado (o ``MaxDemAP`` sin luminarias), y solo sin ninguna de ellas la total, nombrando cuál usó (art. 22.3).
- RF-111: CUANDO el expediente trae el diagrama de carga de una SED (``DiagramaCargaSed``) del año anterior al de la
  fijación (``empEmpresa.AnhoFijacion``) con días completos de 96 lecturas, EL SISTEMA usará su máxima como máxima
  demanda de la SED para la zonificación y el kVA adaptado; SI no lo trae, ENTONCES usará la del expediente y la
  nombrará «sin sustento» como hueco (arts. 22.4, 25.2, 30.2, 35.2 y 40.2).
- RF-112: EL SISTEMA dejará fuera del mapa de densidad de BT la demanda de las SED de uso industrial o de terceros
  (``CodTipoUsoSED``), que sí cuenta en el de MT (art. 22.8).
- RF-113: EL SISTEMA entregará los mapas de densidad de MT y BT de cada estudio en GeoJSON, con el origen, el lado, la
  zona, la densidad, la demanda y las SED de cada cuadrícula, y la web los ofrecerá para descargar junto con la lista de
  sistemas del estudio con su sector y su VNR (art. 22.7).
- RF-114: EL SISTEMA aplicará la tabla de adaptación de las SED con el tipo existente (monoposte, biposte, compacta
  pedestal o bóveda, convencional) y las fases que dice la descripción de su código, y no con un tipo genérico y tres
  fases (arts. 25.4, 25.5, 30.4, 35.4 y 40.4).
- RF-115: EL SISTEMA adaptará la red BT de cada SED después de la SED, con el tipo adaptado de esta, y la pasará a la
  tensión de la regla de su sector cuando la regla la fija, contando las porciones que cambian (arts. 26.1, 26.3 y 26.4).
- RF-116: EL SISTEMA valorizará las estructuras de MT y BT con el material de postes de la regla de su sector
  (concreto o madera, Tabla 10 del Anexo 3) y las estructuras de los tramos subterráneos sin poste; la tensión de la
  red de MT la adapta RF-146 (arts. 23.1, 26.5, 28.9, 31.5, 33.6, 36.3, 38.6 y 41.3).
- RF-117: EL SISTEMA leerá la tecnología, la potencia y el número de lámparas de cada luminaria de la descripción de su
  código y la adaptará al par de potencia de la Tabla 11 del Anexo 6 (el exacto o, sin él, el superior) con los topes
  de potencia del sector, buscando su código adaptado en el Anexo 2; SI no hay par ni código, ENTONCES conservará la
  existente y lo dirá (arts. 27, 32, 37 y 42; Anexo 6).
- RF-118: EL SISTEMA adaptará el pastoral de cada luminaria según la regla del sector (metálico o el reportado, con el
  mismo número de brazos y la longitud más cercana, Tabla 12 del Anexo 3), repartirá el control del alumbrado por mayor
  resto, contará los postes exclusivos de alumbrado por el vano de la regla y dejará como reportadas las luminarias de
  túneles que declara el perfil de la empresa (arts. 26.6, 27.3, 27.5 a 27.7, 32.3, 32.5, 32.6, 37.3 y 42.3).
- RF-119: EL SISTEMA dará a cada equipo de protección y maniobra de MT su función (enlace, cliente MT, transformación,
  troncal o lateral) por su tramo, el árbol de tramos (``CodTramoMTPadre``) y su estado de operación, reconocerá solo los
  que la Guía admite para esa función y calidad (tipo de mando e instalación), los subterráneos alojados en su SED y los
  pararrayos solo en la región y el nivel isoceráunico que declara el perfil; SI falta el padre de los tramos o la
  región, ENTONCES conservará los reportados y lo dirá (arts. 24.2, 24.4, 24.5, 29.2, 29.4, 29.5, 34.2, 34.4 y 39.2 a
  39.4).
- RF-120: CUANDO un tramo o una SED está dentro de una zona monumental del expediente (``catZonaMonumental`` y sus
  vértices) o sobre una vía de ancho declarado no mayor que el de la regla (``catTramoVia.AnchoVia``), EL SISTEMA lo
  adaptará con el art. 43 o el 44, y una instalación subterránea allí seguirá subterránea; una vía sin ancho no contará
  y se dirá cuántas hay (arts. 43 y 44).
- RF-121: EL SISTEMA dejará las tablas N° 44 a 52 del Anexo 4 con las instalaciones adaptadas, una fila por porción de
  tramo con su secuencia, con los códigos de tensión, red, estructura y zona de la Tabla 30 del Anexo 3, y la web las
  ofrecerá para descargar (Anexo 4, num. 4).

### Cobertura completa de los TdR del VAD (T75 a T77, 2026-12-08)

La matriz de cobertura (RF-81) dejó 119 unidades de los TdR en «parcial» o «falta». Cada número de la norma sale del
registro con su cita; lo que solo da la empresa llega declarado en el caso; lo que falta es un hueco con su motivo.

- RF-122: CUANDO se calculan los plazos del numeral 10, EL SISTEMA contará como días útiles los de lunes a viernes que
  no son feriados de la regla registrada `feriados.nacionales` (la norma que los fija, con su cita; Jueves y Viernes
  Santo por la Pascua de cada año) y dirá en la nota de qué norma salen; sin la regla, de lunes a viernes y lo dirá.
- RF-123: CUANDO el caso trae la información de la empresa del numeral 5 (personal y organigrama, terceros,
  técnico-comercial, costos comerciales, alumbrado público, zonas históricas o monumentales, SER existentes y
  procedimientos que generan costos), EL SISTEMA validará cada rubro con sus columnas y su fuente, exigirá que los datos
  sean del año previo al periodo y el inventario al 31-12 de ese año, comprobará que el organigrama es un árbol con
  todas las áreas de la plantilla y, si la empresa hace su propio estudio, la consolidación de los formatos II a IV con
  su desglose directo, supervisión directa e indirecto; cada rubro que no llega queda con su numeral.
- RF-124: CUANDO el caso trae las compras (5.4), EL SISTEMA separará las de materiales y equipos eléctricos de las demás,
  exigirá el formato del SICODI por código, los doce meses del año previo y el sustento de cada compra.
- RF-125: CUANDO el caso trae los contratos de obra o servicio y el reporte salarial del contratista (5.7), EL SISTEMA
  calculará el costo hora-hombre del personal externo por cuadrilla y rendimiento, tomará el menor del contrato y del
  reporte y calculará la hora-máquina de cada equipo (su costo anual entre sus horas de uso, Anexo 7.17).
- RF-126: CUANDO el caso trae los armados, sus materiales y el análisis de costos por componente (6.7), EL SISTEMA
  elaborará el costo unitario de cada instalación desde sus armados y rechazará la que use un armado sin análisis.
- RF-127: CUANDO el caso trae las actividades del COyM (Anexo 7), EL SISTEMA validará su proceso, clase, tarea y
  naturaleza contra las reglas registradas, admitirá holguras solo por indivisibilidad, aplicará las economías de escala
  y la fórmula polinomial de indexación con sus ponderadores y el índice de cada naturaleza, exigirá la referencia de
  cada actividad, dejará fuera la tercerizada sin contrato y el correctivo sin tasa de averías objetivo, y presentará
  los totales por proceso, naturaleza, destino y clase.
- RF-128: CUANDO el COyM por actividades está calculado y el caso trae los clientes por cargo, EL SISTEMA armará el
  Cuadro N° 28 (directos por destino e indirectos en proporción) y el Cuadro N° 29 (costo por cliente de cada cargo).
- RF-129: CUANDO el caso trae la organización de la empresa modelo (6.13 a 6.15), EL SISTEMA armará los Cuadros N° 24
  a 27 con el tipo de cambio al 31-12 y el capital de trabajo con la tasa anual registrada.
- RF-130: CUANDO el caso trae las pérdidas estándar por etapa (8.5), EL SISTEMA dará los factores de expansión de
  pérdidas de cada etapa registrada (redes MT, SED, redes BT, acometidas y medidores) como componente del resultado.
- RF-131: CUANDO el caso trae la simulación de sensibilidad del FEE (8.6), EL SISTEMA dará las proporciones Pfc y Pvc
  con la fórmula registrada del FEE.
- RF-132: CUANDO el caso trae la estructura de costos por sector típico (8.7), EL SISTEMA calculará la incidencia de
  cada parámetro registrado de la fórmula de reajuste (mano de obra, productos nacionales, importados, cobre y
  aluminio) y exigirá que sumen uno.
- RF-133: CUANDO el caso trae la población de clientes y sus mediciones (Anexo 4), EL SISTEMA calculará el tamaño de la
  muestra, la seleccionará de forma sistemática y reproducible, validará la medición histórica, agrupará los diagramas,
  dará el perfil neto BT5B con el mínimo registrado, el alumbrado público y las horas de uso, y tratará aparte a los
  clientes libres propios y de terceros.
- RF-134: CUANDO el caso trae los pilotos SMI y de innovación aprobados antes (7.4, 5.14), EL SISTEMA exigirá los
  documentos registrados de acreditación de cada tipo y dirá qué proyecto queda acreditado y cuál no, y por qué.
- RF-135: CUANDO el caso trae los SAIFI y SAIDI reales desde el año registrado del periodo (7.3), EL SISTEMA dirá si cada
  sistema cumple sus objetivos y, si no, la devolución de lo otorgado capitalizada con la tasa registrada; DONDE un
  proyecto de innovación declara costos remanentes (7.1), se sumarán a su inversión y se informarán.
- RF-136: CUANDO el caso trae el plan SMI, EL SISTEMA exigirá cada contenido registrado del plan, el B/C de cada opción
  tarifaria y que los pilotos que lo sustentan estén acreditados.
- RF-137: CUANDO el caso trae el VAD adicional por proyectos y, para el FONAFE, la inversión, el COyM y la PDM año a año,
  EL SISTEMA armará el cuadro del Anexo 3.12 con el ajuste anual del VAD de MT y BT por las fórmulas registradas y el
  FRC, y las tablas del Anexo 3.8 desde los cargos adicionales calculados.
- RF-138: CUANDO el caso propone nuevas tecnologías para el COyM (Anexo 7.6), EL SISTEMA exigirá su norma y aceptará
  solo las de VAN no negativo con la tasa registrada.
- RF-139: CUANDO el caso trae la modalidad y las partes del estudio, EL SISTEMA comprobará la modalidad por el umbral
  registrado de suministros (3), cada etapa del SEA (6.4) por las partes calculadas, cada característica de la empresa
  modelo (6.1) con su evidencia y las restricciones de la empresa de referencia (6.2), y los plazos del numeral 10.
- RF-140: CUANDO el caso trae los clientes y las manzanas de una ciudad, EL SISTEMA zonificará con las cuadrículas, los
  rangos de densidad del Cuadro N° 10 y el tipo de red MT y BT del Cuadro N° 11 registrados, y rechazará la demanda
  contratada como origen de la densidad.
- RF-141: CUANDO el caso trae alternativas de la red adaptada (nivel de tensión, conexión del neutro, transformadores,
  circuitos, tecnología), EL SISTEMA calculará el costo total a 30 años de cada una con las fórmulas registradas del
  Anexo 5 y la tasa registrada, nombrará los símbolos que falten y elegirá la de mínimo costo.
- RF-142: CUANDO el caso trae la red adaptada por secciones con sus protecciones y las tasas objetivo (6.11), EL SISTEMA
  calculará la confiabilidad obtenible por cliente (avería, mantenimiento y reposición) y la comparará con los límites
  registrados de calidad en el Cuadro N° 21.
- RF-143: CUANDO el caso trae los alimentadores rurales (Anexo 6), EL SISTEMA los caracterizará según la regla
  registrada, colocará reconectadores, seccionalizadores y cut-out con sus pruebas económicas y exigirá los entregables
  registrados.
- RF-144: CUANDO el caso trae las instalaciones no eléctricas y las conexiones rurales, EL SISTEMA armará el Cuadro
  N° 18 con su lista detallada y valorizará las conexiones eléctricas rurales.
- RF-145: CUANDO el caso trae «estudio.complementos_tdr», EL SISTEMA evaluará las partes de RF-123 a RF-144 como paso de
  la línea del VAD, dejará cada una con su resultado o su hueco y la cita de cada unidad de los TdR, y llenará los
  capítulos 5 a 8 del Informe del Estudio con el factor de reajuste y su devolución, la innovación, el plan SMI y el
  ajuste del FONAFE; una parte que falla no tumba las demás.

### El expediente VNR-GIS entero según la Guía (2026-12-08, matriz de cobertura del VNR, T72 y T74)

La matriz de cobertura de la Guía del VNR (``config/cobertura_normativa/vnr.json``) halló que el estudio leía la red,
pero no la organización de la empresa, las INE, el catastro, las conexiones ni la generación distribuida; que la
validación miraba el modelo del simulador y no el expediente; que las altas y bajas salían solo de comparar dos
inventarios; que el metrado existente no se valorizaba, y que el D1 de las INE salía siempre en huecos. Las tablas de la
Guía que hacen falta (Anexos 1, 3 y 4, arts. 19.1 y 45 a 49) las genera ``tools/normativa/generar_vnr_anexo3_ine.py``
del texto oficial, con cada cifra comprobada en su cita.

- RF-96: CUANDO el expediente trae la empresa, los centros de transformación y de generación, las unidades de gestión y
  orgánicas, los recursos humanos, la generación distribuida, el nodo de enlace, la acometida, el punto de conexión, el
  suministro no convencional, los predios y el equipamiento de INE, las vías, los tramos de vía, los parques, las
  manzanas, las zonas monumentales y la zona de concesión (Anexo 4, Tablas N° 1 a 43), EL SISTEMA los leerá con sus
  fechas y su punto, separará el suministro no convencional (4 A2) del convencional, contará la generación distribuida
  como fuera del VNR (sin subcomponente en el Anexo 3) y tomará las zonas monumentales y los tramos de vía de una sola
  lectura, la misma con la que RF-120 adapta por los arts. 43 y 44 cada tramo en zona histórica o calle angosta.
- RF-97: CUANDO se lee el expediente, EL SISTEMA validará (art. 11.2), con la cita de cada regla: que ningún número
  tenga más de dos decimales (9.2); que cada identificador sea único en su tabla, alfanumérico y no más largo que el
  campo 1 de su tabla del Anexo 4 (9.3); que haya fecha de puesta en servicio y que la de retiro vaya solo en lo
  eliminado (9.5); un solo datum y una zona UTM registrada, con cada coordenada dentro de la proyección (5.3 y 9.6); y
  que cada código de tipo, tensión, estado o región sea uno de su tabla del Anexo 3. Lo que no puede comprobar quedará
  como hueco con su motivo.
- RF-98: CUANDO el expediente trae geometría, EL SISTEMA comprobará, con la tolerancia del Anexo 1 (2.2), que los
  vértices empiecen en cero sin saltos (2.3 y Anexo 4), cerrará el polígono abierto y lo dirá (2.4), y dirá la salida MT
  a más de 50 m de su centro salvo las AS y SER (2.7), el equipo fuera de su tramo MT (2.9), el nodo de enlace a más de 5
  m de su SED (2.10), la salida BT a más de 6 m de su SED (2.12), la acometida que no arranca en su tramo BT (2.14), el
  punto de conexión fuera del final de su acometida (2.15), la luminaria a más de 2 m de su tramo BT (2.16) y la SED
  fuera de la zona de concesión (art. 8).
- RF-99: EL SISTEMA dirá como doble inclusión (Anexo 1, num. 1.1) el mismo suministro como convencional y no
  convencional, dos tramos con la misma polilínea y dos estructuras en el mismo punto; asignará cada estructura a MT, SP
  o AP en ese orden (num. 1.2) y la estructura BT en el punto de una MT quedará solo en MT (num. 1.3).
- RF-100: CUANDO el expediente declara su año de fijación, EL SISTEMA dará las altas y bajas del año de corte por el
  estado y las fechas de cada elemento (art. 9.5; Anexo 1, num. 3.6): alta lo nuevo o puesto en servicio en el año, baja
  lo eliminado con retiro en el año; no contará como alta ni baja el reemplazo de un elemento por otro del mismo código
  en el mismo sitio (3.4) ni la transferencia a otro alimentador, SED o salida (3.5); y con el expediente anterior dirá
  las transiciones de estado inválidas (3.8).
- RF-101: CUANDO se estudia el expediente, EL SISTEMA valorizará también el metrado existente tal como está, cada
  elemento con su código y el mismo SICODI (art. 12.2), y lo entregará como «A1 existente» con el tipo de metrado
  «existente» del Anexo 5, sin que entre en la comparación con el VNR vigente.
- RF-102: EL SISTEMA pondrá en cada formato la cabecera del Anexo 5 (código y nombre de la empresa, máxima demanda total
  y del alumbrado, y tipo de metrado; en el B1 su sector y en el C1 su sistema con su máxima demanda) con lo que trae la
  tabla de la empresa; lo que no trae quedará vacío. Las estructuras sin costo propio (1 D1, 3 A6.x) y las conexiones (4
  A1 y A2, en el grupo «C») tendrán su fila.
- RF-103: CUANDO el expediente trae predios o equipamiento de INE (Anexo 4, Tablas N° 30 y 32), EL SISTEMA sumará lo
  reportado por unidad de gestión y subcomponente, con su valor y su costo medio, sin lo de terceros ni lo proyectado o
  retirado; sin costo unitario, el costo medio quedará vacío, nunca en cero.
- RF-104: EL SISTEMA dimensionará las INE de cada unidad de gestión con sus clientes (los suministros de sus SED) y sus
  trabajadores por cargo, con las Tablas N° 19 a 36 (arts. 46 a 49), tomará por lo reportado lo que la Guía reconoce así
  (45.2, 48.4, 49.2 y 49.4) y nunca pasará lo reportado en el mismo subcomponente (45.1); cada lectura de una tabla sin
  fórmula cerrada quedará escrita como nota.
- RF-105: CUANDO hay INE, EL SISTEMA entregará un D1 por unidad de gestión con los rubros A a H de lo adaptado y su
  valor al costo medio reportado, llevará su grupo 4 al A1 y su valor al VNR; un rubro con un subcomponente sin costo
  quedará como hueco y el VNR total quedará sin cifra mientras lo haya. Sin INE, el D1 seguirá en huecos con su cita.
- RF-106: EL SISTEMA repartirá lo adaptado de cada subcomponente entre sus predios y equipos reportados, en el orden de
  su identificador y hasta lo de cada uno, como las Tablas N° 53 y 54 del Anexo 4.
- RF-107: CUANDO una SED del expediente tiene un código del 2 B1 o 2 B2 del Anexo 2, EL SISTEMA la tratará como
  subestación elevadora o de seccionamiento: no la adaptará como SED de distribución, irá a su fila B1 o B2 del Formato
  N° 1, y como todo subcomponente con unidad de costo «-» en el Anexo 3 se medirá sin valorizar, sin hueco.
- RF-108: EL SISTEMA dará, para el año de fijación, el corte al 31 de diciembre del año anterior y el plazo hasta el
  último día hábil de febrero del año de fijación (art. 19.1), y dirá si el año de fijación que declara el expediente es
  otro o falta.
- RF-109: no se usa (2026-12-08: reservado para el expediente VNR-GIS de T72 y T74, que quedó cubierto con
  RF-96 a RF-108; RF-110 en adelante ya eran de la adaptación de T73).
Tensión de la red de MT y distancias mínimas de seguridad (T73; arts. 23.1 y 44.1 de la RCD 232-2017-OS/CD):

- RF-146: CUANDO un tramo de MT tiene una tensión que su sector no admite (la regla ``tensiones_kv``: 10 kV y 22,9 kV
  en el urbano de alta densidad), EL SISTEMA lo adaptará a la admitida más próxima, con su letra de la Tabla 9 del
  Anexo 3; 2,3 kV y 5,8 kV con las tablas 1 a 3 del Anexo 6, y las demás (13,2 kV) con la sección a potencia constante
  y la normalizada más próxima del material en el Anexo 6, el método de esas tablas, anotándolo como deducido en el
  tramo y en los criterios del estudio (art. 23.1).
- RF-147: CUANDO una instalación está sobre una vía de ancho declarado no mayor de 12 m, EL SISTEMA solo la adaptará
  con el art. 44 si lo que queda hasta la fachada (medio ancho menos su distancia al eje de la vía) es menor que la
  distancia horizontal de seguridad de MT a edificaciones del CNE-Suministro 2011 (Tabla 234-1, registrada con su texto
  y su huella), y dirá cuántas la cumplen; SI el registro no trae esa distancia, ENTONCES lo dirá y aplicará el art. 44
  sin comprobarla (art. 44.1).
- RF-148: SI el caso del VAD no trae el PIDE por año, ENTONCES EL SISTEMA tomará el de la última corrida del PIDE por
  año que dejó la web en los planes del espacio, sin duplicar lo que el VAD ya reconoce, y lo dirá.
- RF-149: MIENTRAS corra el estudio VNR desde la web, EL SISTEMA dirá su avance por etapas (validación, SICODI,
  estudio y formatos) y atenderá la cancelación entre una y otra.
- RF-150: EL SISTEMA asignará a cada estructura de la red BT y a cada equipo de control del AP el subcomponente de la red
  en que está, como lo consolida VNR-GIS: la estructura de un tramo subterráneo, a la red subterránea de AP (3206); la de
  un tramo aéreo que solo lleva alumbrado, a la red aérea de AP (3107); las demás, a la red aérea de servicio particular
  (3106); el control de la red subterránea (`CodTipoRed` «S»), a 3205, y el de la aérea, a 3105. Expediente real de la
  empresa de prueba (2026-12-09): todas iban a 3106 y a 3105 (+8,3 % y +2,4 % frente a `vnrMetradoPreIE`); con el
  reparto, los cinco cuadran sin diferencia (T70). Y en los formatos, cada partida va en la fila del Anexo 2 de ese
  subcomponente: un código que el Anexo 2 pone en varias filas (PX0801 en 1 D1, 3 A6.1, 3 A6.2 y 3 B6; FC001 en 3 A5 y
  3 B5) toma la de su grupo y componente (301 → 3 A, 302 → 3 B) y, si quedan varias, la de su descripción. Estudio por
  la web (2026-12-09): se tomaba la primera, y 131 651 estructuras BT salían en la fila 1 D1 de MT, con A6.1 y A6.2 en 0.
- RF-151: CUANDO una partida del VNR no tenga su clave exacta en el SICODI (código, letra de tensión de la Tabla N.° 9,
  secundario y sector), EL SISTEMA la valorizará con la única letra que el SICODI da a su código en ese sector dentro de
  su mismo nivel (X, Y y Z de la BT; las de la MT entre sí), y con el único secundario sin estructura propia («E», «I»,
  «X») que le da con esa letra, y anotará en la línea la clave usada; con dos o más letras o secundarios, con un
  material de estructura distinto (Tabla N.° 11) o con la letra de otro nivel, la partida seguirá como hueco nombrado,
  nunca con el costo más parecido ni con 0. Expediente real de la empresa de prueba (2026-12-09): el SICODI de la RR VAD
  2023-2027 da la BT de 1 039 códigos solo con X, y el expediente la declara con Y y Z; los equipos de la MT, con un
  secundario sin estructura o con una sola tensión de MT por sector (SE040002311, «22.9 kV», solo con D en ST2): de
  1 520 partidas sin costo quedan 325. Las que quedan tienen nombre: 96 conductores de MT (AA) en tramos con letra de
  BT, que ni el SICODI ni el Anexo 6 tienen en la BT; equipos cuyo código no está en el SICODI (bancos de
  condensadores, pararrayos, reconectadores y seccionadores adaptados por el art. 29) o no está en su sector; 48
  luminarias con estructura de concreto que el SICODI da solo en madera; 14 cables sin código en el Anexo 2, y 91
  conexiones, cuyo costo es el de la fijación de los costos de conexión (Guía, art. 16.4.4) y que el VAD excluye fuera
  de los SER (TdR, num. 6.3).
- RF-152: CUANDO se arme el VAD desde el espacio y el VAD vigente esté registrado con sus libros de entrada (116:RF-22),
  EL SISTEMA dará a cada sistema del caso sus «resultados»: la anualidad del VNR de la MT, la SED y la BT con el VNR por
  nivel del estudio del espacio (108:RF-78, por el grupo del Anexo 2 de cada partida) más el VNR no eléctrico del
  vigente repartido en proporción al eléctrico, por el FRC del registro; y el COyM por nivel, las demandas máximas de
  MT y BT, el costo comercial y el número de clientes de los libros «Inputs VAD» del vigente, leídos por la cabecera de
  sus columnas y por el código del sistema. Lo que falta (el VNR por nivel, un libro, una hoja, una columna o un sistema)
  deja su concepto como hueco del VAD, nunca 0. Sin sistemas en la red convertida, tomará los del expediente VNR-GIS
  que la red cita. Espacio de prueba (2026-12-09): el caso no traía «resultados» y el VAD salía «sin entrada»; la red de
  VNR-GIS no trae sistemas y el armado respondía 422.
- RF-153: (2026-12-09, decisión del integrador con la norma) CUANDO una partida del VNR sea una conexión (suministro
  convencional o no convencional del expediente, Anexo 2 «4 CONEXIONES») y su sector típico no sea el SER, EL SISTEMA la
  dejará fuera del VNR del VAD como «excluida por norma»: medida, con su cantidad y su motivo (Guía RCD 232-2017, art.
  16.4, num. 4: se costea en la fijación de los costos de conexión; TdR del VAD, num. 6.3: la atención de nuevos
  suministros no entra en el VAD), sin valor (nunca cero), listada aparte y sin contar como hueco. En el SER, cuyo
  VADBT incluye los costos de conexión (TdR 8.4.2), seguirá siendo una partida que pide su costo. Caso real: 91
  conexiones del expediente de prueba sin costo en el SICODI dejaban el VNR sin total.
- RF-154: CUANDO un tramo de la red de BT (art. 6.3: tabla de tramos BT) con letra de BT (Tabla 9 del Anexo 3: X, Y o Z)
  declare un conductor desnudo con el código de la red aérea MT del Anexo 2 («AA o símil» o cobre), EL SISTEMA lo
  adaptará como tramo BT desnudo de su material («AL o símil» o cobre, el origen de la Tabla 7 del Anexo 6) y dirá en
  los criterios cuántos tramos pasan así. El nivel lo dan su red y su letra, no la familia del código. Un tramo de la
  red MT, o con letra de MT, no cambia. Caso real: 96 partidas de AA01603 a AA12003 con letra X, Y o Z se adaptaban
  como MT y no tenían clave en el SICODI.
- RF-155: CUANDO el concepto de la empresa sea un hueco porque algunos sistemas no tienen dato, EL SISTEMA lo dejará como
  hueco y dará además su parcial: el ponderado con la misma variable del registro (`vad.ponderacion`) sobre los sistemas
  con dato y peso válido, con su motivo («ponderado por NCL con 16 de 22 sistemas; sin dato: …»), y el mensual de los
  VAD con los mismos pesos. Sin ningún sistema con dato, no hay parcial. Caso real: el CF de la empresa de prueba quedaba
  sin cifra por 6 sistemas sin clientes en el vigente.
- RF-156: (2026-12-09, la norma revisada para la T83) CUANDO un tramo adaptado no tenga código en el Anexo 2 cargado para
  su material, sus conductores y su sección, y la familia del Anexo 2 (mismo subcomponente, raíz y conductores, con la
  sección en las cifras 3 a 5 del código) dé un código que el SICODI de la fijación sí trae, EL SISTEMA lo valorizará
  con ese código y el costo de la fijación en su sector, anotado con el hermano del que se deduce y las citas (Guía RCD
  232-2017, art. 9.4: los códigos VNR identifican las características físicas y los nuevos los crea Osinergmin; art.
  12.1: se valoriza con los costos de la última fijación), y tomará su fila del formato del hermano. Si la fijación no
  trae el código, la partida seguirá siendo el hueco «sin código» de siempre; nunca el más parecido. Caso real:
  NA2XSY 3x25 y 3x35 mm2 (NA02503, NA03503) y NA2XY 3x50 mm2 (ND05013) están en el SICODI de la RR VAD 2023-2027 y no
  en el Anexo 2 cargado.
- RF-157: CUANDO el Anexo 2 dé varios códigos para un tramo (NA2XY «1x10» casa con «2-1x10» y «3-1x10») y el SICODI de la
  fijación les dé el mismo costo en el sector, la tensión y el secundario de la partida, EL SISTEMA la valorizará con ese
  costo, anotando los códigos y que la valorización no depende de cuál aplique (arts. 12.1 y 17.2); con costos
  distintos o alguno sin costo, seguirá siendo hueco. Caso real: ND01012/ND01013 y ND01612/ND01613 con el mismo costo en
  ST2.
- RF-158: CUANDO una partida con código (del Anexo 2 o de la fijación, RF-156) no tenga costo en el SICODI vigente para
  su sector típico, tensión y secundario, ni costo cargado por la empresa (RF-159), EL SISTEMA la declarará «sin costo
  estándar en el SICODI vigente» con lo que puede hacer el operador (cargar su costo con su sustento, art. 16.3, o pedir
  el código o su costo a Osinergmin, art. 9.4), la listará en el resultado y en la hoja «Sin costo SICODI» del libro con
  su clave y su cantidad, y dará el VNR total con esas partidas declaradas (medidas, sin valor, nunca cero), marcado
  como tal, que pasa al VAD con la lista. El total estricto (sin huecos) no cambia; con cualquier otro hueco (sin código,
  sistema sin sector) no hay total. La norma revisada (Guía arts. 9.4, 12.1, 16.2, 16.3, 17.2, Anexos 2, 3 y 6; TdR del
  VAD 2026) no da regla para valorizar con el costo de otro sector, de otro pastoral o del elemento más parecido. Caso
  real: luminarias LU04006 y LU06006 con pastoral C, y equipos RE, PA, SE, BC, IN, SF y N2 que la fijación no costea en
  su sector.
- RF-159: CUANDO el operador cargue desde la web el costo de una partida sin costo en el SICODI vigente con su clave
  (código, tensión, secundario y sector típico), un valor positivo y su sustento (órdenes de compra, contratos, facturas
  o estudios; Guía art. 16.3), EL SISTEMA lo guardará en el espacio y el estudio siguiente valorizará esa partida con él,
  anotada como «costo de la empresa (art. 16.3)» con su sustento, solo donde el SICODI no da costo. Sin sustento o con un
  valor no positivo, la carga se rechaza diciendo qué falta.
- RF-160: CUANDO el expediente traiga un elemento sin código VNR, EL SISTEMA no lo pasará al inventario del VAD
  (`inventario_vnr.json`, RF-78) y lo contará en sus huecos por sistema, como un tramo sin traza: sin código no hay
  costo y el VAD no lo inventa. Caso real (web de prueba, 2026-12-09): 9 147 tramos BT sin código pasaban con
  «codigo_vnr» vacío y el VAD no se armaba («SE0043 · tramo_bt: falta «codigo_vnr»»).

## Requisitos no funcionales
- Fidelidad geométrica: el hash de los vértices de cada tramo del modelo rural coincide con el del VNR.
- El armado de la empresa modelo es un trabajo en cola, cancelable (P7).
- Universal: las pruebas usan al menos dos empresas sintéticas.

## Casos límite
- Un sistema con zonas urbanas y rurales a la vez.
- Un VNR sin la geometría de parte de la BT.
- Un cambio del TdR a mitad del estudio.
- Una SED sin medición.

## Fuera de alcance
- La fijación tarifaria.
- (Retirado el 2026-12-08.) El plan SMI (anexo 8), los cargos adicionales de innovación y el factor de reajuste por
  calidad estaban fuera de alcance; desde la matriz de cobertura (RF-81) entran, con la tarea T75: los TdR se cubren
  enteros, sin excepción.
- Copiar resultados de estudios anteriores: solo se aprende su estructura.
- Declarar el estudio «aprobado».
- Escribir en la spec 072: el contrato 072 → 108 de RF-17 lo redacta la tarjeta que lleva la 072.
- Cambiar el motor por año de la spec 030, recalcular el VNR con las obras del PIDE y calcular la TIR de los arts. 70 y
  71 de la LCE (RF-34 solo deja sus entradas).

## Criterios de finalización
Cada RF citado por una prueba (`grep "108:RF-"`). El modelo rural conserva el hash de los vértices del VNR. Un libro
de un estudio publicado se reproduce en su estructura con una empresa autorizada, y un revisor coteja una muestra de
celdas.

## Decisiones (2026-11-14)
Tomadas por delegación del usuario («debes hacer lo recomendado, piensa como un humano»), en
`D:/csg/G0_PLAN_MAESTRO/G1_DECISIONES_RECOMENDADAS.md`, punto 3.
- Primer caso: una empresa del grupo de fijación vigente, **solo como caso de prueba**. Su nombre, su grupo y su
  sistema típico van en el perfil local, nunca en la spec, el código ni las pruebas (P13; usuario, 2026-11-14: «VAD,
  PIT y PIDE siguen siendo universales; los archivos reales son de prueba»). Su grupo se deduce de la resolución
  vigente que publica la agrupación y se comprueba en su anexo.
- Primera iteración: el anexo 6 rural, que reutiliza las trazas reales. El anexo 5 urbano (RF-6) viene después, en
  una tarea propia.
- Costos estándar: los del catálogo SICODI con `valorar_obra`, con la fuente anotada en cada elemento.

## Enmienda del 2026-11-14 (inventario de entregables de Osinergmin)
Origen: `D:/csg/PM_IMPL/OSINERGMIN_ENTREGABLES/INVENTARIO.md`, sección 4, y el veredicto de 7e
(`D:/csg/AUDITORIA/VEREDICTO_INVENTARIO_OSINERGMIN_7e.md`, con su corrección de las 20:20). La numeración vigente no
se toca: los RF aceptados toman los siguientes números libres y los que se absorbieron como aclaración nunca se
definieron.

| Propuesto en el inventario | Aquí |
| --- | --- |
| RF-14, Resultados Relevantes (anexo 3) | RF-14 |
| RF-15, Informe del Estudio (numeral 9) | RF-15 |
| RF-16, las Tablas de Resultados | Aclaración de RF-11 |
| RF-17, CF, VAD, variantes, FEE y reajuste (numeral 8) | RF-16 |
| RF-18, incorporación del PIDE (numeral 7.5) | RF-17 |
| RF-19, calidad de servicio (numeral 6.11) | RF-18 |
| RF-20, Informe Definitivo (numeral 9.2) | Aclaración de RF-12 |
| RF-21, VNR no eléctrico y costos de explotación (6.8.3, 6.13 a 6.15) | RF-19 |

Las listas (tablas, apartados, estructura, conceptos, variantes, indicadores y rubros), las fórmulas y los
coeficientes salen del registro normativo (RF-9, RF-13): un periodo nuevo cambia el registro, no el código. Lo que el
TdR no da en forma cerrada (la fórmula de reajuste) o remite a otra norma sin transcribir (los límites de la NTCSE y
la NTCSER) queda como hueco nombrado con su cita.

## Enmienda del 2026-11-16 (VNR según la Guía, RCD 232-2017-OS/CD)
Orden del usuario: «debe haber ese módulo, porque es parte y está vinculado al cálculo del VAD». Hasta hoy el conversor
solo leía el VNR que fija Osinergmin (inventario VNR-GIS, RCD 184-2026-OS/CD) y valoraba la red de la empresa modelo
con el SICODI; no calculaba el VNR de las instalaciones reales adaptadas. La Guía (texto oficial en
`CSG_FUENTES_NORMATIVAS`, «OSINERGMIN No.232-2017-OS-CD.pdf», sha256/16 c2236182c2032033) fija la fórmula del art. 17.2,
la zonificación del art. 22, los criterios de adaptación por sector típico (capítulos sexto a décimo primero) y los
anexos 2 (códigos VNR), 4 (estructura de datos), 5 (formatos A1, B1, C1 y D1) y 6 (tablas de equivalencia). RF-20 a
RF-25 amplían esta spec en vez de abrir otra: el VNR adaptado de la empresa real es la entrada de la TIR que decide si
el VAD es definitivo (arts. 70 y 71 de la LCE); el aVNR del VAD sigue saliendo de la empresa modelo. El VNR que fija
Osinergmin sirve de referencia para contrastar el cálculo.

## Enmienda del 2026-12-05 (el planeamiento año a año)
Orden del usuario: todo el planeamiento vinculado año a año. El motor por año de la spec 030 calibra el año 0 con su
máxima medida, recalibra cada año siguiente con la máxima pronosticada, las cargas en bloque acumuladas y las fijas de
ese año, y corre la escalera de obras año a año heredando las anteriores, con el **año de entrada** de cada obra; lo
usan el corto plazo, el PIDE y el PIT (107). Hasta hoy el VAD recibía la inversión del PIDE por nivel y por año de gasto
(contrato `pide_vad_v1`, DL 1208): no sabía qué obra era ni desde cuándo estaba en servicio. RF-29 a RF-34 amplían esta
spec en vez de abrir otra (el usuario: «modificar lo que existe»).
- aΔVNR(n) del numeral 7.5 («anualidad del VNR adicional aprobada del año n») se lee como la anualidad de las obras **en
  servicio** el año n: una obra del año 1 sigue pagando su anualidad en los años 2 a 4. El `v1` queda como estaba.
- «Lo que el VAD ya reconoce» es el vínculo «pide consume de vad» de `config/modulos/vinculos.json`: «evitar
  duplicación de inversiones». Son dos cosas: las obras que el estudio declara reconocidas en la empresa modelo, y las
  que entran hasta el corte del VNR (31 de diciembre, RF-23), que ya están en el aVNR.
- El VNR (Guía 232-2017) valora la red existente a su corte y no cambia: las obras que entran después se nombran.
- La TIR de los arts. 70 y 71 de la LCE no la calcula todavía el conversor: RF-34 deja sus entradas año a año.

## Enmienda del 2026-12-06 (el procedimiento del TdR desde el espacio)
Orden del usuario: «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus normativas», y cada módulo lee su norma de
la biblioteca normativa del conversor, no de memoria ni con valores en el código. La pestaña pedía el periodo y la
versión del TdR como texto libre, y la empresa modelo solo se armaba con un zip, aunque el espacio ya tenía la red
convertida, la medición, el SICODI y las interrupciones que `vinculos.json` vincula al VAD. RF-35 a RF-44 amplían esta
spec en vez de abrir otra (el usuario: «modificar lo que existe»).
- El periodo sale del Cuadro N° 1 del TdR (grupo 1, del 01-11-2026 al 31-10-2030; grupo 2, del 01-11-2027 al
  31-10-2031), registrado como `vad.grupo.N.periodo` con su cita: el operador elige el grupo y el TdR.
- Las etapas son las del numeral 4.1 del anexo de los TdR vigente (texto modificado por la RCD 033-2026-OS/CD, págs. 13
  a 17): I, requerimiento de información (formatos A del Anexo 2, numeral 4.1.1); II, creación de la empresa modelo
  eficiente (formatos B, numeral 4.1.2); III, evaluación de cargos adicionales (numeral 4.1.3); IV, determinación del VAD
  (numeral 4.1.4). Se registran como `vad.etapas` con el alcance literal de cada una.
- Qué formato del Anexo 2 sale de qué fuente es una decisión del producto, anotada en el plan: el inventario VNR (A-I)
  de la red convertida y el SICODI; la información técnica (A-VI) de la medición; la contable, la comercial y la de
  costos no las trae ninguna fuente del espacio y quedan como huecos con nombre hasta que llegue el caso de la empresa.
- De la etapa III, el plan SMI, la innovación y el factor de reajuste por calidad se nombran por ahora como huecos en el
  procedimiento, no se ocultan; entran con la T75 (RF-81).
- La T38 sigue abierta: la rama de la 030 no está integrada. RF-44 deja el contrato que su salida tiene que cumplir.
- Ampliación del mismo día («el VAD también tiene su norma de metodología y procedimientos»): los TdR vigentes ya
  estaban registrados (`config/vad/tdr_vad_2026.json`: la RCD 174-2025-OS/CD, modificada por la RCD 033-2026-OS/CD,
  y el anexo con el texto modificado, que es el que se cita). La metodología de sectores típicos que propuso
  Osinergmin la aprobó el MINEM con la RD 204-2025-MINEM/DGE (El Peruano, 16-11-2025; vigente desde el día siguiente,
  art. 5), que sustituye al proyecto prepublicado: se registra la aprobada (RF-46). El asistente explica la elaboración
  del VAD con las etapas de la biblioteca (RF-45), por `metodologia_de` y el corpus normativo, que son las vías de esta
  rama para que el RAG lea la norma.
- Orden del usuario del mismo día: el VAD se hace a partir del expediente VNR-GIS completo de la empresa (la red con
  MT, BT, SED, estructuras y equipos con su código VNR, y sus parámetros). El inventario del Anexo 2 sale de ese
  expediente, el modelo georreferenciado rural del Anexo 6 conserva su traza real de MT y BT y sus SED reales, y el VNR
  real con el SICODI (Guía, RCD 232-2017-OS/CD) es la referencia de la empresa modelo. La lectura del expediente es de
  la tarjeta del VNR; esta spec fija el contrato que el VAD consume (RF-47) y lo vincula por la clase `red_convertida`
  de `vinculos.json`, que es «la red del VNR-GIS convertida».

## Enmienda del 2026-12-06 (el procedimiento de la Guía y el expediente VNR-GIS completo)
Órdenes del usuario del 2026-12-06: cada módulo lee su norma desde la biblioteca normativa, y la norma de metodología es
la base del módulo y del corpus del asistente; «el estudio de VNR se debe hacer con las redes de VNR-GIS», «con el
expediente completo» (las dos bases, la de la red y la de parámetros), y «debería tener otro lector de SQL». RF-60 a
RF-77 amplían esta spec (el usuario: «modificar lo que existe»); la ampliación del VAD hecha a la vez usa RF-35 a RF-59.
- Diagnóstico con fichero y línea: `datos/registros/puertas/puertas_0612/norma/vnr/DIAGNOSTICO.md` (fuera de git).
- La carga para el simulador lee solo la red MT y convierte cada SED en una carga sin su código: el estudio VNR no la usa
  si el espacio tiene el expediente.
- La tabla de correspondencia de los sectores típicos no está en el texto oficial del Anexo 3: el sector del SICODI sale
  del inventario si coincide; si no, se pide.
- Los feriados no están en la norma: el último día hábil es el último de lunes a viernes, y se dice.
- La segunda vía del `.bak`: SQL Server Express LocalDB es el mismo motor sin servicio y es de Microsoft; no hay una
  biblioteca abierta y mantenida que lea las páginas de datos de una copia de SQL Server, así que la vía sin motor es la
  copia abierta en SQLite con la huella del `.bak`, que deja cada lectura con motor.
