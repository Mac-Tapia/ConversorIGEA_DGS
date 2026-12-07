# Spec 108 — Estudio de costos del VAD con la empresa modelo eficiente

Estado: aprobada (2026-12-06: el procedimiento del TdR desde el espacio, RF-35 a RF-47 con T39 a T45; falta T38, la conexión con el motor por año de la 030) · (2026-12-05: RF-27 y RF-28 con T33 y T34; las obras del PIDE con su año de entrada, RF-29 a RF-34) · antes cumplida (2026-11-28: todas sus tareas cerradas; la T13, opcional por orden del usuario) · Fecha: 2026-11-14 · Origen: Plan Maestro v1.6, BP-18, y orden del usuario del 2026-11-14:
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
- El plan SMI (anexo 8) y los cargos adicionales de innovación, que se tratan en una iteración posterior.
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
- De la etapa III, el plan SMI y la innovación siguen fuera de alcance (ver «Fuera de alcance») y el factor de reajuste
  por calidad no lo calcula el conversor: se nombran como huecos en el procedimiento, no se ocultan.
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
