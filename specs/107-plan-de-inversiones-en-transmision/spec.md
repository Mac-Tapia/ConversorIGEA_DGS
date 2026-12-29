# Spec 107 — Plan de Inversiones en Transmisión (PIT) del sistema secundario y complementario

Estado: aprobada (2026-12-27: RF-330 a RF-347, el F-100 actualizado con las cargas nuevas, sus barras y sus exógenas, T150 a T153 cerradas; faltan T142 a T149, que se cierran con el expediente real) · antes implementada (2026-12-26: RF-308 a RF-329, el plan vigente en la red del estudio, la reserva de transformadores calculada y el enlace abierto o cerrado por valor presente, T142 a T149; antes, RF-306 y RF-307, el calendario de obras del plan decidido de una vez y las alternativas que la mejora iguala, T140 y T141) · antes implementada (2026-12-24: RF-281 a RF-305, la escalera sin obras por síntoma ni sobrantes, el N-1 por enlace, la SET nueva con sus celdas y las pérdidas en la elección y los planes completos, T126 a T139) · antes implementada (2026-12-23: RF-242 a RF-280, el PIT sobre el `.pfd` del periodo anterior con el F-100 vigente, lo que dejaron los PIT anteriores en tres libros y la red de partida, por orden del usuario; T116 a T125) · antes implementada (2026-12-09: RF-210 a RF-237, el F-100 del periodo nuevo desde sus fuentes, T106 a T111 cerradas; quedan T65, T73 y T87 en DIgSILENT) · antes aprobada (2026-12-09: RF-210 a RF-235, T106 a T111 abiertas) · antes implementada (2026-12-09: RF-190 a RF-205, todas las hojas del expediente vigente, el diagnóstico que espera al F-121 y el flujo en el manual, T91 a T93 cerradas; quedan T65, T73 y T87 en DIgSILENT) · antes aprobada (2026-12-09: RF-161 a RF-189, el PIT sobre el .pfd de un periodo cargado desde la web, por orden del usuario; T80 a T90 con su código y las corridas T87 en DIgSILENT) · antes implementada (2026-12-06: RF-52 a RF-60, el procedimiento de la Norma Tarifas desde la biblioteca normativa, el F-100 como fuente de la demanda y la norma completa en el corpus del asistente, T66 a T69) · antes aprobada (2026-12-05: RF-44 a RF-51, el PIT año a año con la metodología de los estudios por año, por orden del usuario: «esta misma metodología es para PIT, solo que según normativa»; queda T64 y la corrida T65 en DIgSILENT) · antes cumplida (2026-11-24: T14 cerrada con la corrida real en DIgSILENT, 3 barras y 9 ramas fuera de tolerancia explicadas, y T62; todas sus tareas cerradas) · antes implementada (2026-11-19: el PIT con DIgSILENT desde la web, T42 y T43 cerradas; queda T14 en DIgSILENT) · Fecha: 2026-11-14 · Origen: Plan Maestro v1.6, BP-17, y orden del usuario del 2026-11-14:
«haz nuevos spec» para las brechas sin spec. G0: `D:/csg/G0_PLAN_MAESTRO/D/D_FILAS_BP.md`.

## Contexto y objetivo
El conversor estudia alimentadores de media tensión y arma el PIDE de distribución (072), pero no tiene nada para el PIT.
El PIT es el plan de inversiones de los sistemas secundario y complementario de transmisión (SST/SCT), que fija
Osinergmin por área de demanda: la norma de tarifas y compensaciones (RCD 217-2013-OS/CD) y el PIT 2025–2029 (RCD
112-2024 y 149-2024, con sus modificatorias). G0 comprobó que «PIT» solo aparece en el código como catálogo de módulos
del libro CAPEX (`set_nueva.py:113-140@51895566`). El PIT comparte con el PIDE la red, los motores, los costos y los
informes, pero **no** su método, su horizonte ni sus formatos. Esta spec crea el producto PIT separado y reutiliza lo
común.

## Usuarios / actores
- Ingeniero de planificación de transmisión de la concesionaria, desde la web.
- Revisor regulatorio que reproduce el expediente.

## Historias de usuario
- H1: Como planificador de transmisión, quiero diagnosticar las SET, los transformadores de potencia y las líneas de
  60 kV y superiores de un área de demanda para cada año del horizonte, y así saber qué elemento incumple y cuándo.
- H2: Como planificador, quiero comparar alternativas de transmisión mutuamente excluyentes por inversión, COyM,
  pérdidas y confiabilidad, para proponer el programa del área.
- H3: Como revisor, quiero que cada cifra del expediente cite la norma, la versión vigente, la fuente y el cálculo que
  la produjo.

## Requisitos funcionales (EARS)
- RF-1: EL SISTEMA tratará el PIT como un estudio distinto del PIDE: su norma, su horizonte, sus formatos y su
  registro se guardan aparte, aunque compartan la red y los costos.
- RF-2: CUANDO el operador elija un área de demanda y un periodo, EL SISTEMA reunirá las SET, los transformadores de
  potencia, las celdas, las líneas y la compensación de ese ámbito desde las fuentes ya importadas, sin mezclar áreas.
- RF-3: CUANDO se pida el diagnóstico, EL SISTEMA calculará para cada año del horizonte la cargabilidad, la tensión y
  el estado ante la contingencia de cada elemento, con la demanda proyectada del área.
- Aclaración de RF-3 y RF-4 (2026-11-15, f4/FIX-PUNTA; condiciones del auditor c3): la referencia del flujo es
  la barra de suministro que da la propia red, su red externa: la red equivalente de la SET de cabecera o el
  punto de entrega del COES. Nunca se elige una barra por su orden:
  - la red externa y la compensación que exporta DIgSILENT llevan la tensión nominal de su barra, para que el
    ámbito por tensión no las deje fuera de la red del área;
  - con una sola red externa, esa es la referencia; con varias, las que la red declara de referencia (tipo de
    barra SL, el `bustp` de DIgSILENT);
  - SI la red no trae ninguna red externa, o trae varias sin declarar su tipo de barra, o una se declara PV o PQ,
    ENTONCES el flujo no se calcula y el error nombra el área y las redes externas, en vez del error del motor.
- RF-4: SI un elemento necesario para el diagnóstico no tiene sus parámetros, ENTONCES EL SISTEMA lo listará con el
  dato que falta y no dará el diagnóstico de ese elemento como completo.
- Aclaración de RF-3 y RF-4 (2026-11-15, f4/PIT-TEN; condiciones del auditor 28): la tensión se diagnostica por
  barra, con el criterio que da la norma, no con un único par de límites:
  - la barra con entrega de suministro cumple la tolerancia de la NTCSE (5.1.2: ±5,0 %; ±7,5 % solo en la red
    secundaria, BT, de los servicios urbano-rurales o rurales) o, en un SER, la de la NTCSER (4.1.2: ±6 % en MT y
    ±7,5 % en BT), por la remisión de la RCD 217-2013, 12.2.1.a;
  - la barra de AT sin entrega no tiene límite propio: se comprueba que el rango de tomas de cada transformador AT/MT
    lleve su barra de MT a esa tolerancia (12.2.1.a);
  - en el Área de Demanda 15, la MAT y la AT sin entrega cumplen la RM 129-2009-MEM/DM (art. 10 y Primera), por la
    remisión del 12.3.2 en la redacción de la RCD 018-2018-OS/CD, sobre la tensión de operación del COES. El caso
    base y el N-1 van con el rango normal; el de emergencia solo si el estudio sustenta su importancia (nota 2 del
    art. 10) en `pit.emergencia_rm129` (`{"aplica": true, "sustento": "…"}`; true sin sustento es un error), con un
    aviso que cita el sustento y la nota. El «≥220 kV» y el «≤138 kV» son una decisión de interpretación con sus dos
    citas en el registro; entre 138 y 220 kV no hay rango de emergencia;
  - la MAT sin entrega de las demás áreas lleva la RM 129-2009 solo como referencia: un aviso visible por barra, con
    su tensión, su rango y su fuente, en el diagnóstico, el expediente y la web, que no cuenta como violación;
  - el nivel sale de la definición «Nivel de Tensión» de la 217-2013; la entrega, el tipo de red, la tensión de
    operación y las tomas, de la red del área o de `pit.barras` del perfil. Lo que falta es un hueco nombrado por
    barra o por transformador, que deja el diagnóstico incompleto y va a los pendientes del expediente, nunca un valor
    supuesto ni la nominal en lugar de la de operación;
  - una regla cuenta como violación si su norma obliga en el registro; si no, avisa. Cambiar el estado jurídico de la
    norma basta para pasar de una cosa a la otra;
  - `pit.limites` del perfil sigue valiendo como respaldo explícito de la barra a la que le falta un dato, con su
    origen y un aviso.
- Aclaración de RF-3 y RF-4 (2026-11-15, f4/FIX-PUNTA; condiciones del auditor c3): la referencia del flujo es
  la barra de suministro que da la propia red, su red externa: la red equivalente de la SET de cabecera o el
  punto de entrega del COES. Nunca se elige una barra por su orden:
  - la red externa y la compensación que exporta DIgSILENT llevan la tensión nominal de su barra, para que el
    ámbito por tensión no las deje fuera de la red del área;
  - con una sola red externa, esa es la referencia; con varias, las que la red declara de referencia (tipo de
    barra SL, el `bustp` de DIgSILENT, o la columna `tipo_barra` del libro de la red);
  - SI la red no trae ninguna red externa, o trae varias sin declarar su tipo de barra, o una se declara PV o PQ,
    ENTONCES el flujo no se calcula y el error nombra el área y las redes externas, en vez del error del motor.
- RF-5: CUANDO el operador defina alternativas, EL SISTEMA evaluará cada una por inversión, COyM, pérdidas y
  confiabilidad, con la misma demanda y el mismo motor.
- Aclaración de RF-5 (2026-11-15, f4/P10c; diseño conforme del auditor 28): las alternativas llegan en un JSON del
  espacio de trabajo, `{"alternativas": [{"nombre", "cambios": [...]}]}`. Cada cambio lleva:
  - `accion` (`alta` o `baja`);
  - `elemento`: en un alta, el elemento nuevo con su `id` y su `tipo`; en una baja, el `id` del que sale;
  - `costo` en un alta: `codigo`, `cantidad` mayor que cero y `unidad` del módulo estándar;
  - `anio` entero, `titular`, `instalacion` y `descripcion`.
  Del mismo JSON sale el programa de la elegida. Un JSON mal formado es un error que nombra el campo (422 en la web).
  Los costos salen de `pit.costos` del perfil, por ámbito y por vigencia (ficheros reemplazables por periodo). Cada
  fuente lleva su fichero, sus metadatos y su sha256, que se comprueba antes de leerla. Sin una fuente vigente, no hay
  comparación y se dice. Un expediente sin comparación o sin una alternativa elegida completa sale «DE DIAGNÓSTICO, no
  presentable a Osinergmin», en su resumen y en el resultado, con el pendiente que lo dice, y nunca como completo,
  aunque no le falte nada más.
- Aclaración de RF-5 (2026-11-15, f4/P-REG; condiciones del auditor 28): el COyM se calcula por elemento, como su
  costo de inversión por el porcentaje de la regla `pit.coym_pct` vigente en cada año del flujo:
  - si la regla da un cuadro (la RCD 163-2021-OS/CD, del 01-05-2021 al 30-04-2027), el porcentaje sale de la
    ubicación (costa, sierra o selva) y del nivel de tensión del elemento;
  - la ubicación es la del elemento (`ubicacion`) o, si no la trae, la del área en el perfil (`pit.areas[].ubicacion`),
    sin valor por defecto;
  - el nivel MT del cuadro vale solo para las celdas de alimentadores de MT dentro de las SET;
  - un transformador toma el nivel de su mayor tensión (Norma Tarifas, 17.3); si es elevador (`funcion`: `elevador`),
    donde la nota de la 163-2021 («lado primario») no coincide, se avisa de la discrepancia entre las dos normas;
  - un año sin porcentaje publicado durante todo el año (los posteriores a abril de 2027, y el propio 2027) toma desde
    el 2026-12-23 el vigente en la apertura del estudio (RF-279); si la apertura tampoco tiene cuadro, un
    elemento sin ubicación o un nivel que el cuadro no da son huecos nombrados: la alternativa queda incompleta, y el
    expediente sale «DE DIAGNÓSTICO» con cada hueco en sus pendientes. No se supone ningún porcentaje.
- RF-6: EL SISTEMA programará cada elemento por año de puesta en servicio, titular y área, con las bajas y los
  reemplazos.
- RF-7: EL SISTEMA guardará en el expediente, por cada regla aplicada, la norma, el artículo o anexo, su estado
  jurídico (vigente comprobada, modificada, prepublicada o no verificada) y su fecha de vigencia.
- RF-8: SI una regla está prepublicada o no verificada, ENTONCES EL SISTEMA no la usará como obligatoria y lo dirá
  en el expediente.
- Aclaración de RF-8 (2026-11-15, f4/P-REG): una regla del registro puede llevar, como dato y no en una nota, sus
  `pendientes` (lo que falta comprobar) y su `verificacion` (fecha, resultado y fuentes con su URL y su sha256). Una
  regla con pendientes se usa con un aviso que los nombra; la verificación va con la regla en la comparación y en
  `reglas_aplicadas.json`.
- RF-9: CUANDO se emita el expediente, EL SISTEMA generará los cuadros del periodo y del área aplicables, con la
  traza de cada celda a su fuente y a su cálculo.
- Aclaración de RF-9 (2026-11-14): los cuadros y formatos aplicables son los que lista la norma vigente del registro
  normativo con su definición transcrita; la lista no se escribe en la spec ni en el código, porque cambia con cada
  periodo y cada modificatoria. Un formato que la norma lista y el registro no transcribe se nombra en el expediente como
  no transcrito, sin inventar sus columnas, y una celda que se deriva de otro formato se escribe vinculada a la celda de
  la que sale (veredicto de 7e sobre el inventario de entregables de Osinergmin; la propuesta n.º 13 del inventario queda
  absorbida aquí).
- Aclaración de RF-9 (2026-11-14, auditor ca: dos potencias y cadena de ventas): los formatos de demanda (F-101 a F-124)
  se llenan con la cadena regulatoria de la norma vigente, no con la suma de la potencia de los alimentadores. De la
  medida del año representativo salen los factores (FC, FCP, FS, FPHMS y FPMWHS); de las ventas proyectadas, la energía
  por barra con las pérdidas estándar de la fijación del VAD vigente de la empresa (su factor de expansión, en cascada
  por nivel; sin fijación vigente, «no transcrita» y nunca la de otra empresa); y de ahí la potencia no coincidente, la
  coincidente con el sistema y la coincidente con el SEIN. La suma de alimentadores sigue siendo la potencia de
  diagnóstico de la red: las dos no se mezclan, y un aviso compara por SET y año la regulatoria con la de diagnóstico,
  con la diferencia en %, sin corregir ninguna. El horizonte de las series sale de la norma registrada.
- RF-10: EL SISTEMA registrará cada observación del regulador con su respuesta y el elemento, el caso o el cálculo
  al que afecta.
- Aclaración de RF-10 (2026-11-14): el registro de observaciones da también el documento de absolución, con cada
  observación, su objeto, su respuesta y la traza de lo que cambió en el expediente por ella (veredicto de 7e; la
  propuesta n.º 19 del inventario queda absorbida aquí).
- Aclaración de RF-9 y RF-10 (orden del usuario del 2026-11-19: «lo que no puede cerrar debe usar los archivos que descargaste de la página de Osinergmin del PIT, en los entregables; lo que publique o no Osinergmin u otras entidades no debería ser una limitación o exigencia para cierre»): la aceptación de los cuadros no espera «datos autorizados por la
  empresa». Se hace con un expediente PUBLICADO por el regulador y ya descargado: el conversor calcula con su propio código
  los cuadros que en el expediente se derivan de sus formatos de entrada (los resúmenes F-119 a F-122 desde F-109 a F-112 y
  F-115 a F-118 del mismo libro), los compara celda a celda con los publicados, deja la referencia con su huella y da la
  causa de cada diferencia; una diferencia sin causa no se emite. El cotejo de una muestra lo hace un revisor distinto del
  implementador (otro modelo o sesión), con su acta y origen «maestro/revisor independiente», y entra como observaciones
  por la vía de RF-10. Los datos reales se leen solo en la corrida de evidencia, fuera de git; las pruebas son sintéticas.
- RF-11: EL SISTEMA no tendrá ningún valor de un área, de una empresa ni de un periodo en el código: van en el
  perfil o en el registro normativo (P13).
- RF-12: CUANDO se lea el libro de la red, EL SISTEMA lo abrirá en cualquier formato de libro (.xlsx, .xlsm, .xls o
  .xlsb) con el lector común y recorrerá todas sus hojas, o solo las que declare el perfil, tomando las que traigan las
  columnas del contrato con la cabecera buscada por contenido, anotando en los avisos cada hoja que no las traiga y
  deteniéndose con las hojas y las cabeceras encontradas si ninguna las trae (orden del usuario del 2026-11-14).
- RF-13: CUANDO se emita el expediente, EL SISTEMA generará el resumen ejecutivo del estudio con la demanda del área,
  la alternativa elegida y la programación de inversiones, con cada cifra tomada del expediente.
- RF-14: CUANDO se emita el expediente, EL SISTEMA acompañará cada sección del estudio con su memoria (criterios,
  metodología, entradas y resultados) y con la relación de los documentos de sustento, cada uno con su descripción, su
  uso y su huella.
- Aclaración de RF-14 (2026-11-15, f4/P10; aceptada por el auditor 28): la relación sigue el num. 5.3 de la Norma
  Tarifas. Cada documento lleva su n.º, su fichero, su tipo, la descripción de su contenido, su aplicación y su volumen
  con sus folios, agrupada por volúmenes y con el foliado consecutivo del num. 5.5; la relación no tiene plantilla.
  La acompaña el «F-000», que no es una plantilla: es el nombre que el regulador da al grupo «Formatos de Información
  General», que la RCD 217-2013 (art. 30.1, Tabla 1 y art. 31) forma con F-001, F-002 y F-003. Se da por cumplido
  cuando el expediente trae los tres, y si falta alguno lleva el hueco «F-000 incompleto: falta F-00x». Se entrega
  como libro aparte, con el nombre que declara su alias en el mapeo de formatos, escrito sobre una copia de la
  plantilla oficial comprobada por su sha256. Si falta un formato, el libro sale con lo que hay y sigue el hueco: el
  regulador observa como incompleto un F-000 a medias, y uno no remitido deja la observación parcialmente subsanada.
  Lo que falta
  en un documento declarado (la descripción, el uso o aplicación, el volumen o los folios) es un hueco nombrado: no
  detiene la emisión, y el expediente sale «incompleto», con cada hueco en los pendientes de su resumen. Un documento
  que nadie declara sigue deteniendo la emisión.
- RF-15: CUANDO se emita el expediente, EL SISTEMA generará el diagrama unifilar de cada alternativa y de cada año, con
  el flujo de potencia de cada línea (F-212), en DXF, y además en DWG si está disponible el convertidor que declare la
  configuración, avisando de cómo obtener el DWG cuando no lo está.
- Aclaración de RF-15 (2026-11-14): decidido por e6 por orden del usuario, con criterio de planeamiento. El DXF es un
  formato abierto que leen AutoCAD y cualquier programa de CAD, y cumple lo que pide el entregable de «ficheros
  compatibles con AutoCAD»; el DWG es cerrado y solo se obtiene con un convertidor externo, por eso es un añadido
  cuando el convertidor está y nunca una condición para entregar. `ezdxf`, que escribe y lee el DXF, es dependencia
  obligatoria del conversor (auditor ca, 2026-11-14): sin ella el expediente quedaría incompleto. El conversor no tiene hoy ningún escritor de DXF (sus
  diagramas son imágenes de `mapa_informe`), así que el unifilar no duplica ninguno. Condiciones de 7e (2026-11-14): el
  convertidor se detecta y nunca se distribuye (su ruta sale del perfil o del PATH, nunca del código); el aviso de que
  falta dice cómo obtener el DWG y queda en el manifiesto del expediente; sin convertidor, o si falla, la entrega queda
  completa con el DXF y nunca sale un DWG vacío. Implementación (2026-11-15, f4): el convertidor se declara en el perfil
  como `pit.convertidor_dwg` o se busca en el PATH como `ODAFileConverter`. El contenido de cada hoja es el del F-212
  (217-2013, art. 37, pdf pág. 64), y el año de ingreso de cada elemento nuevo se marca con la convención de colores
  que esa norma pide «de preferencia», con su leyenda en la hoja; la norma no fija qué color corresponde a cada año.
- RF-16: CUANDO el área tenga transformadores de potencia, EL SISTEMA hará el análisis de los transformadores de
  reserva con el procedimiento vigente del registro normativo, y SI el registro no trae su regla, ENTONCES lo dirá
  nombrando la regla que falta, sin suponerla.
- RF-17: CUANDO el operador pida la modificación del plan de inversiones vigente, EL SISTEMA listará los elementos que
  se eliminan, cambian o agregan, cada uno con su razón, y rehará la demanda y las alternativas con los mismos criterios
  del plan vigente.
- RF-18: EL SISTEMA llenará el formato de fallas e índices de desempeño (F-208) con la estadística de fallas de las
  fuentes importadas, y nombrará el hueco cuando falte un dato.
- RF-19: EL SISTEMA tomará las entradas del PIT de las fuentes de la empresa del espacio (109:RF-25): el libro de la red
  del área, la proyección y las alternativas, sin pedir otra vez lo que la empresa ya cargó; lo que se suba quedará en la
  empresa para los demás módulos. Las alternativas solo entrarán si se nombran. La pestaña dirá de qué carga y de qué
  empresa es la red convertida del espacio, y avisará si no es la del perfil. Un perfil sin
  áreas del PIT no es un error: la lista de áreas sale vacía con su motivo, sin un 422.

  Con DIgSILENT, el libro de la red del área podrá salir de su proyecto de transmisión (`POST /api/pit/red/digsilent`):
  la red se exportará en una copia que se borra (RF-25), se escribirá con la hoja, la fila de cabecera y las columnas
  que declare el perfil (`pit.libro_red`) y quedará como fuente «red_area» de la empresa. Los lados abiertos de cada
  rama (`abierto_en`, RF-27) irán en su columna. Lo que el perfil no declare no se escribirá, y se dirá. Por qué: con
  DIgSILENT, el estudio por años pedía además un libro de la red hecho a mano, aunque la red ya estaba en el proyecto
  (107 T65).
- RF-20: EL SISTEMA leerá del registro normativo lo que la Norma Tarifas fija para el PIT, y no de la entrada: los años
  de la programación de la demanda (art. 5.9.4), con el año 1 en el primero pedido, y el horizonte de las alternativas
  (art. 3.14); el factor de potencia de las barras de MT de las SET (art. 12.1.8.c) para la Q de la demanda; el N-1
  solo en los elementos que atienden más de la demanda mínima de la norma en el caso base (art. 12.3.1); y el criterio
  de la comparación, el costo total, el método del COyM y la fuente de la tasa (5.9.3, 11.3, 17.2 y 24.2). Cada una se
  citará en las reglas aplicadas del expediente; lo pedido fuera de la norma se avisará, y sin la regla en el registro
  el cálculo seguirá como antes y lo dirá.
- RF-21: EL SISTEMA tendrá una sola biblioteca normativa, la del programa más una capa del usuario fuera del paquete,
  que añade normas o sustituye la versión de una (lo sustituido se dice, nada se borra), para cualquier empresa,
  estudio y módulo, y con una huella del conjunto que cambia con cualquier fichero. (Orden del usuario, 17-11.)
- RF-22: (amplía RF-21: «actualizable») EL SISTEMA regenerará un registro de la biblioteca desde su fuente oficial ya
  descargada en la carpeta de fuentes normativas, con su generador (la Guía VNR de la RCD 232-2017, los formatos y las
  sombreadas de la RCD 217-2013, el COES y las reconsideraciones): comprobará antes la huella de la fuente y, si no
  coincide, no regenerará y dirá por qué; leerá los libros oficiales solo en copia, nunca con COM; comparará el registro
  nuevo con el vigente y dirá qué reglas entran, salen o cambian antes de escribirlo; y tomará la vigencia del texto de
  la norma (su cláusula; el art. 109 solo si calla). Sin la fuente, dirá cuál falta y dónde ponerla; nunca la descargará.
- RF-23: (revisión de motores del 19-11, hallazgo 1; amplía RF-3, RF-5) CUANDO DIgSILENT esté disponible en el equipo
  (una instalación con su API y el Python que pide, la misma comprobación que la web usa para los demás estudios de
  DIgSILENT) y el operador lo pida, EL SISTEMA encolará `tools/pit_pf.py` en el carril `powerfactory` para el
  diagnóstico y el expediente, con el proyecto de transmisión del área y el caso de estudio de cada año (del pedido o de
  `pit.digsilent` del perfil), y leerá su informe de vuelta con el motor que lo dio; sin proyecto o sin el caso de un
  año, lo dirá antes de encolar. El expediente arma sus cuadros con el motor abierto y lleva al lado el estudio de
  DIgSILENT, y lo dice. La pestaña ofrecerá DIgSILENT cuando esté disponible.
- RF-24: (revisión de motores del 19-11, hallazgo 8; amplía 081:RF-17) SI el caso base de un año no converge, con el
  motor abierto o con DIgSILENT, ENTONCES EL SISTEMA terminará el diagnóstico con el estado «no converge» y su motivo;
  SI el diagnóstico queda incompleto, con el estado «parcial» y su motivo; un diagnóstico entero termina «hecho».
- RF-25: (corrida de 107 T14 del 20-11; amplía RF-2, RF-3 y su aclaración de la referencia) CUANDO `tools/pit_pf.py`
  exporte la red de un proyecto de transmisión, EL SISTEMA:
  - dará a cada elemento un id único, su ruta desde la red (`<red>.ElmNet/<subestación>.ElmSubstat/<barra>.ElmTerm`),
    con su nombre aparte, porque en transmisión las barras de cada subestación se llaman igual («1», «2», «3»…); las
    tensiones, las cargabilidades y el estado del estudio usarán las mismas claves, y los resultados de DIgSILENT y
    del motor abierto se emparejarán por id. SI dos barras quedan con el mismo id, ENTONCES la exportación lo dirá
    en vez de unirlas. Dos ramas con el mismo nombre en la misma red (DIgSILENT las admite: dos «Series Capacitor» y dos
    acopladores en el `.pfd` de una modificación real) no unen nada: la segunda y las siguientes llevan «#n» en su id;
  - exportará cada acoplamiento de barras (`ElmCoup`) como una unión con su estado, y el motor abierto unirá las dos
    barras de una unión cerrada; sin el estado, la unión queda en faltantes (RF-4);
  - exportará la máquina que DIgSILENT declara de referencia (`ip_ctrl`) como barra de suministro SL, con su consigna
    de tensión, y cada red externa con su consigna de potencia: una red externa PQ o PV que no es la referencia entra
    como inyección con su consigna. SI le falta la consigna, o la red no tiene ninguna referencia SL (red externa o
    máquina), ENTONCES el flujo no se calcula y el error las nombra.
- RF-26: (corrida de 107 T14 del 21-11; amplía RF-25) CUANDO `tools/pit_pf.py` exporte la red de un proyecto de
  transmisión, EL SISTEMA exportará cada condensador serie (`ElmScap`) y cada reactancia serie (`ElmSind`) en servicio
  como una rama serie entre sus dos barras, con su resistencia y su reactancia en ohmios (la del condensador, negativa),
  y el motor abierto la calculará como una impedancia. SI le falta la reactancia, ENTONCES la rama queda en faltantes
  (RF-4). (En la copia de transmisión, sin los condensadores serie de 500 kV el Sur quedaba sin suministro, con 1 499
  barras con tensión en DIgSILENT, y el flujo abierto no convergía.)

- RF-27: (corrida de 107 T14 del 22-11; amplía RF-25 y RF-26) CUANDO `tools/pit_pf.py` exporte la red, EL SISTEMA:
  - leerá la capacitancia de cada tipo de línea en la unidad que declara el proyecto (`GetAttributeUnit`) y llevará la
    frecuencia del tipo (`frnom`), con la que calcula el motor abierto;
  - exportará las unidades en paralelo de líneas y transformadores (`nlnum`, `ntnum`, `nt3nm`) y la toma de cada
    transformador (posición, escalón, neutro, límites y lado), y el motor abierto las aplicará;
  - exportará como abierto el lado de una rama cuyo interruptor de cubículo (`StaSwitch`) está abierto, y no exportará
    lo que DIgSILENT tiene fuera de servicio ni una compensación desconectada;
  - dará a cada compensación su Q real con sus escalones (`Qact`), inductiva si es una reactancia.
  (En la copia de transmisión la capacitancia venía en nF/km y salía 1 000 veces mayor; había trafos de hasta 67
  unidades en paralelo exportados como uno, 68 lados con el interruptor abierto exportados como conectados y 87
  reactancias, de hasta 120 Mvar, con Q 0.)
- RF-28: (corrida de 107 T14 del 22-11; amplía RF-25 y RF-27) CUANDO `tools/pit_pf.py` exporte la red, EL SISTEMA
  exportará cada SVC (`ElmSvs`) en servicio como un nudo PV sin potencia activa, con su consigna de tensión y sus límites
  de Q, y el desfase de cada transformador según su grupo de conexión (30° por hora, el de media y el de baja relativos al
  de alta); y el motor abierto calculará con ángulos cuando haya desfases. (En la copia de transmisión había 13 SVC, de
  hasta 315 Mvar, sin exportar, y grupos de 1, 5, 7 y 11 h.)

- RF-29: (corrida de 107 T14 del 22-11; amplía RF-25 a RF-28) CUANDO el motor abierto calcule una red en la que una
  línea, un acoplamiento o una rama serie une barras de tensión nominal distinta (220 y 221 kV, 60 y 62,4 kV), EL SISTEMA
  calculará cada zona galvánica con una nominal común (la más frecuente de la zona) y dará la tensión de cada barra en su
  nominal propia, como DIgSILENT; las consignas de las redes externas y de los nudos PV y la Q de las compensaciones se
  leerán en la nominal propia de su barra. (En la copia de transmisión había 275 líneas así: pandapower, en por unidad de
  cada barra, las calculaba como transformadores ideales 220/221 que no existen, con miles de Mvar, y no convergía.)
- RF-30: (corrida de 107 T14 del 22-11; amplía RF-27) CUANDO el tipo de un transformador de tres devanados tenga la
  impedancia dependiente de la toma, EL SISTEMA exportará las tensiones de cortocircuito de cada par (y su parte
  resistiva) en la toma en que está el trafo: las de la toma mínima o máxima del tipo en los extremos y, entre el
  neutro y cada extremo, la interpolación lineal; sin esa dependencia, las nominales. (Un trafo de tres devanados
  de prueba en la toma máxima de alta tenía vk de media-baja de 10,2 % en vez de 1,7 %: con las nominales el motor
  abierto ponía el punto estrella junto a media y no junto a alta, con ~460 MW de desajuste.) La parte resistiva
  de cada par saldrá de sus pérdidas en el cobre sobre la potencia del par (AT-MT en min(AT, MT), MT-BT en
  min(MT, BT), BT-AT en min(BT, AT)), como en DIgSILENT; con la de un solo devanado, la de MT-BT de un trafo de
  240/240/80 MVA salía tres veces menor.
- RF-31: (corrida de 107 T14 del 22-11; amplía RF-25 y RF-28) CUANDO el proyecto tenga máquinas con control de
  tensión o SVC, EL SISTEMA exportará cada máquina síncrona o estática con control de tensión como nudo PV con su
  consigna, su potencia (por el número de unidades) y sus límites de Q, y la de Q constante seguirá como inyección;
  cada SVC, como nudo PV que regula su nudo de control remoto con los límites de Q que resuelve DIgSILENT, o PQ con
  su Q si va con control de Q; y el motor abierto aplicará los límites de Q, moverá la consigna del PV hasta cumplir
  la del nudo remoto mientras no esté en su límite, y con dos consignas distintas en la misma barra tomará una y lo
  dirá. (Con las 255 máquinas como inyección fija el motor abierto no convergía desde arranque plano en la copia de
  transmisión; con ellas como PV, sí. Los SVC regulaban la barra de alta y siete estaban en su límite.)
- RF-32: (corrida de 107 T14 del 22-11; amplía RF-31) CUANDO una máquina con control de tensión dependa de un
  controlador de estación en servicio que regula tensión, EL SISTEMA exportará como su nudo de control y su consigna
  los del controlador (rembar, usetp), no los de la máquina, y el motor abierto repartirá entre las máquinas del
  mismo nudo el ajuste de su consigna. (En la copia de transmisión había 61 controladores; dos máquinas en paralelo
  con 1,000 y 1,002 dejaban su barra a 1,02, la del controlador.)
- RF-33: (corrida de 107 T14 del 22-11) CUANDO el flujo del motor abierto deje barras por debajo de 0,8 p.u., EL
  SISTEMA repetirá el flujo llevando la carga, la generación y las inyecciones de la mitad al total, cada paso desde
  la solución anterior, se quedará con esa solución si converge y su tensión mínima es mayor, y lo dirá en el
  mensaje; sin usar las tensiones de DIgSILENT. (En la copia de transmisión una radial larga de 60 kV tenía dos
  soluciones y desde arranque plano el flujo daba 0,50 p.u. donde DIgSILENT da 1,00.)
- RF-34: (corrida de 107 T14 del 22-11; decisión de d8) CUANDO un SVC regule su nudo con estatismo (i_droop 1 y
  ddroop > 0), EL SISTEMA exportará como consigna la tensión resuelta de ese nudo en el caso exportado y el motor
  abierto avisará de que el estatismo es aproximado: con otra carga el SVC no reparte por estatismo. (Dos SVC con
  estatismo del 2 % dejaban su nudo en 0,9947 con consigna 1,000; ninguna fórmula con sus atributos reproducía los
  siete casos medidos, y con la consigna el Sur quedaba +0,005 p.u.)
- RF-35: (corrida de 107 T14 del 22-11; amplía RF-27) CUANDO el tipo de una línea traiga conductancia (gline), EL
  SISTEMA la exportará en µS/km, desde la unidad que declare el proyecto, y el motor abierto la sumará a la línea.
  (En la copia de transmisión 67 tipos la traían; sin ella, con las mismas tensiones, las líneas disipaban 294 MW
  frente a 337 MW en DIgSILENT y la máquina de referencia generaba 110 MW menos.)
- RF-36: (corrida de 107 T14 del 22-11; amplía RF-27) EL SISTEMA exportará como corriente nominal de un circuito de
  la línea la del tipo por el factor de reducción del elemento (fline), como la usa DIgSILENT en su cargabilidad.
  (En la copia de transmisión 27 líneas tenían fline entre 0,19 y 1,4 y el motor abierto daba hasta 47 puntos menos
  de carga.)
- RF-37: (corrida de 107 T14 del 22-11) CUANDO un trafo de tres devanados tenga en el elemento una potencia nominal
  distinta de la del tipo (Snom_h/m/l), EL SISTEMA la exportará como potencia de referencia de su cargabilidad, y el
  motor abierto dará la corriente del devanado más cargado sobre la nominal de ese devanado con esa potencia; la
  impedancia sigue en la base del tipo. (En la copia de transmisión 20 trafos de tres devanados la tenían distinta,
  132 MVA frente a 80, y el motor abierto daba 70,5 % donde DIgSILENT da 42,7 %, con el mismo flujo.)
- RF-38: (corrida de 107 T14 del 22-11; amplía RF-30) CUANDO un trafo de tres devanados tenga la toma en el punto
  estrella (itapos = 0 en su tipo) y esté fuera del neutro, EL SISTEMA exportará sus vk y vkr con la rama de estrella
  del devanado con toma dividida por el cuadrado de la relación de la toma y las otras dos sin cambio, porque
  DIgSILENT deja esa rama en ohmios de su lado y pandapower, con la toma en el borne, la escala con la toma. (En la
  copia de transmisión dos trafos de 200/62,46 kV en la toma +2 de alta llevaban en el motor abierto, con las tensiones
  de DIgSILENT, 94,4 MW donde DIgSILENT da 116,5, y la red de 60 kV que alimentan quedaba descuadrada ±50 MW; los de
  la misma ficha con la toma en el borne ya cuadraban.)
- RF-39: (corrida de 107 T14 del 22-11; amplía RF-27 y RF-29) CUANDO una compensación en derivación tenga una tensión
  nominal propia (ushnm) distinta de la de su barra, EL SISTEMA exportará su Q referida a la nominal de la barra,
  Qact × (kV de la barra / ushnm)², porque DIgSILENT da Qact a ushnm y el motor abierto monta la compensación con la
  nominal de la barra. (En la copia de transmisión 22 compensaciones la tenían distinta; una reactancia de 10 Mvar a
  145 kV en una barra de 138 kV y condensadores de 11,25 Mvar a 11,5 kV en una de 10,5 kV dejaban la radial de Iberia
  0,012 p.u. por debajo de DIgSILENT y Dolorespata 0,0145 por encima; referidas a la barra, las barras fuera de
  0,005 p.u. bajan de 81 a 20 y esa radial queda por debajo de 0,001.)
- RF-40: (corrida de 107 T14 del 22-11; amplía RF-32 como RF-34 al SVC) CUANDO un controlador de estación regule
  su nudo con estatismo (i_droop 1 y ddroop mayor que 0), EL SISTEMA exportará como consigna de sus máquinas la
  tensión que resolvió DIgSILENT en ese nudo, marcada como aproximada, porque con estatismo el nudo no queda en la
  consigna. (En la copia de transmisión el STATCOM de Pucallpa, con 1 % sobre 80 Mvar, dejaba su nudo en 0,9927, y el
  motor abierto, con 1,000, subía 0,006 p.u. el grupo de Pucallpa; con las dos correcciones de RF-39 y RF-40 las barras
  fuera de 0,005 p.u. bajan de 81 a 12 y las ramas fuera del 1 %, de 20 a 13.)
- RF-41: (corrida de 107 T14 del 22-11; amplía RF-28 y RF-31) CUANDO un SVC con control de tensión esté en un
  controlador de estación que regula potencia reactiva (i_ctrl 1 del controlador, que lo nombra en psym o en c_pstac),
  EL SISTEMA lo exportará como inyección PQ con la Q que resolvió DIgSILENT (m:Q, en convenio de generación), marcada
  como resuelta, y no como nudo PV a su consigna. (En la copia de transmisión el SVC del horno de Aceros mantenía 0 Mvar
  en su cubículo de 220 kV absorbiendo 163,9 Mvar y dejaba su barra en 0,982; como PV a 1,000 el motor abierto la
  subía 0,018 p.u. Con RF-39 a RF-41 las barras fuera de 0,005 p.u. bajan de 81 a 6 y las ramas fuera del 1 %, de 20
  a 11.)
- RF-42: (corrida de 107 T14 del 22-11; amplía RF-39) CUANDO la exportación se haga con el flujo de DIgSILENT
  calculado (m:Q de la compensación y m:u de su barra), EL SISTEMA exportará la Q de cada compensación en la nominal de
  su barra como −m:Q/u², porque es una admitancia fija y así vale para cualquier tipo de filtro; sin resultados, la de
  RF-27 y RF-39. (En la copia de transmisión dos filtros amortiguados de 3,5.º armónico daban 11,19 Mvar a 1,0594 p.u.
  con una Qact que a esa tensión son 9,22, y su barra de 33 kV quedaba 0,006 p.u. baja; con RF-39 a RF-42 las barras
  fuera de 0,005 p.u. bajan de 81 a 3, dos de ellas internas de un SVC y un STATCOM, y las ramas fuera del 1 %, de 20 a 9.)
- RF-43: (corrida de 107 T14 del 24-11) ANTES de leer la red, EL SISTEMA calculará el flujo de carga del caso activo en
  DIgSILENT, porque los límites de Q de las máquinas y de los SVC (c:Qmin, c:Qmax), la Q resuelta de los controladores
  (RF-41) y la de la compensación (RF-42) son resultados del flujo. SI no converge, ENTONCES el SVC saldrá sin límites y
  marcado, nunca con sus nominales qmin y qmax, y el motor abierto lo avisará. (Copia AD08 recién activada, sin flujo:
  el SVC de Trujillo, un reactor de 50 Mvar, salía capacitivo [0, 50], su barra subía a 1,21 p.u. donde DIgSILENT da
  0,97, y 5 212 barras quedaban fuera de 0,005 p.u.; con el flujo primero, 3.)

### El PIT año a año (orden del usuario del 2026-12-05)

«Esta misma metodología es para PIT, solo que según normativa.» La metodología es la de los estudios por año del corto
plazo y del PIDE (spec 030, con la escalera de la 042): el año 1 con su demanda; cada año siguiente con la suya; las
obras decididas se heredan con su año de entrada; solo se buscan obras para lo que aún no cumple, y cada año deja sus
casos. En el PIT, los años, el horizonte, la demanda y los criterios son los de la norma (RF-20, RF-9, RF-5), sobre el
área de demanda del perfil (RF-2). Esta ampliación no crea otra spec porque es el mismo producto PIT (memoria
«Modificar lo que existe»), y el motor por año no se duplica: el PIT usa el de la 030.

- RF-44: EL SISTEMA estudiará el PIT año a año con el mismo motor por año que el corto plazo y el PIDE (spec 030):
  la misma regla de qué obras ve cada año, los mismos tres casos por año y la misma tabla de obras, y lo propio del
  PIT (años, demanda, comparación de alternativas y criterios) saldrá de la norma.
- RF-45: CUANDO se pida el estudio por años, EL SISTEMA recalibrará cada año del horizonte normativo con la demanda
  de ese año del estudio PIT (RF-9): cada barra de carga de cada SET con la potencia de diagnóstico de ese año, más
  las cargas nuevas que hayan entrado hasta él, y la regulatoria de cada SET al lado, sin mezclarlas, con el aviso de
  su diferencia en % por SET y año.
- RF-46: CUANDO el «Con proyecto» de un año no cumpla, EL SISTEMA buscará obras solo para lo que no cumple, entre las
  alternativas del estudio que atienden esos elementos, sobre la red con las obras ya heredadas, y elegirá la de menor
  valor presente en el horizonte de la norma (RF-5, art. 3.14) que deja cumplir el año.
- RF-47: EL SISTEMA dará al «Con proyecto» de cada año todas las obras con año de entrada hasta él y ninguna
  posterior, y dejará «Sin proyecto» y «Cargas nuevas» de cada año sin obras.
- RF-48: SI lo que no cumple en un año es de un elemento que atiende una obra heredada, ENTONCES EL SISTEMA dirá que
  esa obra dejó de aguantar en ese año, buscará entre las alternativas definitivas que la sustituyen, y la definitiva
  elegida entrará en ese año con la sustituida retirada desde él.
- RF-49: EL SISTEMA registrará el año de entrada de cada obra, y el programa (RF-6) y el unifilar (RF-15) lo usarán
  como año de puesta en servicio y de ingreso de cada uno de sus cambios.
- RF-50: EL SISTEMA dejará, por cada año, sus casos «Sin proyecto», «Cargas nuevas» y «Con proyecto» con su escenario
  en la carpeta de ese año, y la tabla obra → año de entrada → caso y escenario en el resultado del estudio.
- RF-51: EL SISTEMA tomará del registro normativo los años del estudio (art. 5.9.4, año 1 = primero pedido), el
  horizonte de la comparación (art. 3.14) y la demanda mínima del N-1 (art. 12.3.1), y SI el registro no trae los años
  o el horizonte, ENTONCES el estudio por años no correrá y nombrará la regla que falta, sin suponer años ni horizonte.
- Aclaración de RF-46 y RF-48 (2026-12-05): una alternativa del estudio (aclaración de RF-5) puede declarar, como dato,
  `atiende` (los ids de los elementos cuyo incumplimiento resuelve), `definitiva` (`true` en la de largo plazo) y
  `sustituye` (los nombres de las obras que retira al entrar). Una sin `atiende` cuenta para cualquier incumplimiento.
  SI ninguna alternativa deja cumplir el año, ENTONCES el año queda «no cumple» con lo que falta, y el siguiente sigue
  con lo heredado.

### El procedimiento de la Norma Tarifas desde la biblioteca normativa (2026-12-06, RF-52 a RF-60)
Orden del usuario del 2026-12-06: «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus normativas; ¿dónde está el
formato 100?», «para el PIT debe leer la normativa Tarifas ya descargada en la biblioteca de normas» y «la Norma Tarifas
es la base del PIT y del dataset del RAG». Hasta hoy la pestaña pedía a mano el periodo, los años, el libro de la red y
la proyección; `/api/pit/areas` salía vacía sin decir cómo declarar un área; y el libro de demanda del expediente
(«F-100»: los Formatos de Demanda F-101 a F-124 de la Tabla 1 del art. 30.1) no lo leía nadie.
- RF-52: EL SISTEMA tomará cada paso del estudio del PIT (secuencia del num. 5.9, `pit.plan.secuencia`), la lista de
  formatos exigidos (num. 5.7, `pit.plan.formatos_exigidos`), la duración del periodo (num. 5.7.6), el año 1 (nota 3
  del Formato F-121) y la estructura de cada formato F-xxx de la biblioteca normativa (la base del programa y la capa
  del usuario, la misma de la pestaña «Biblioteca normativa»), y SI una de esas reglas falta, ENTONCES lo dirá
  nombrando su clave, sin suponerla.
- RF-53: CUANDO se pidan las áreas del PIT, EL SISTEMA dará solo las del perfil cuyo código esté en el catálogo de
  Áreas de Demanda de la biblioteca (`pit.areas_de_demanda`; «8», «08», «AD08» y «Área de Demanda 8» son la misma), con
  su denominación oficial; las demás, aparte con su motivo; y SI no queda ninguna, ENTONCES dirá el motivo y cómo
  declararla (en el perfil o con el libro de demanda F-100).
- RF-54: SI el perfil no declara ningún área y el espacio tiene un libro de demanda F-100 (fuente de clase `pit`),
  ENTONCES EL SISTEMA propondrá el área de su cabecera («ÁREA DE DEMANDA: N», si está en el catálogo), con las SET de
  sus filas, el titular de la empresa del perfil y la menor tensión de AT o MAT del num. 12.1.1, marcada «deducida del
  F-100»; lo que no pueda deducir es un hueco con nombre.
- RF-55: EL SISTEMA dará los periodos del plan desde la biblioteca (el aprobado, `pit.periodo_plan`, y el siguiente,
  de la duración del num. 5.7.6), y para cada periodo el año 1 (primer año de vigencia, nota 3 del F-121), los años de
  la programación (num. 5.9.4) y los de los horizontes de demanda y de alternativas (num. 3.14); y CUANDO un pedido de
  diagnóstico o de expediente no traiga años ni periodo, EL SISTEMA usará esos, sin pedirlos a mano.
- RF-56: CUANDO el diagnóstico o el expediente no nombren una proyección y el espacio tenga un libro de demanda F-100,
  EL SISTEMA tomará la demanda de su Formato F-121 (cargas concentradas por barra y año, `demanda_f100`) con la traza
  de cada carga a su hoja, fila y columna; y SI el libro es de otra Área de Demanda, ENTONCES lo rechazará diciéndolo.
- RF-57: EL SISTEMA dirá de dónde sale la red del área: para DIgSILENT, el modelo oficial del área registrado (`.pfd`
  del periodo) o el proyecto del perfil (`pit.digsilent`); para el motor abierto, el libro de la red vigente; y SI no
  hay ninguno, ENTONCES nombrará lo que falta.
- RF-58: CUANDO se abra el estudio del PIT, EL SISTEMA mostrará los pasos en el orden de la norma (demanda F-100 → red
  → diagnóstico → alternativas → evaluación → programación → formatos), cada uno con su numeral, su estado en el
  espacio (hecho, listo o falta), lo que lo sustenta y lo que le falta, y los formatos exigidos con su título y si su
  plantilla está transcrita.
- RF-59: EL SISTEMA tendrá en la biblioteca normativa la Norma Tarifas completa, artículo por artículo y numeral por
  numeral, con su texto literal, su página y sus líneas en la copia de texto cuya huella está registrada, su vigencia
  y sus modificatorias (el texto modificado con la norma que lo modifica; el original como `.texto_original`), y SI
  una modificatoria no se pudo separar, ENTONCES el numeral lo dirá como pendiente con nombre.
- RF-60: EL SISTEMA meterá esas reglas en el corpus del asistente (una fuente `normativa:<acto>#<clave>` por regla), y
  CUANDO se pregunte cómo se elabora el PIT según la normativa, EL SISTEMA responderá con las etapas en el orden de la
  secuencia de la norma, cada una con su numeral y la cita verificable de su regla, sin el LLM.

### El motor abierto por capacidad (orden del usuario del 2026-12-06)

«Los motores de código abierto no están operativos y se supone que ellos también calculan». El Plan Maestro (§6) elige el
motor abierto por la capacidad del estudio: pandapower para el flujo equilibrado y el cortocircuito IEC 60909, OpenDSS
para la distribución por fases. Hasta hoy el cortocircuito del motor abierto estaba «no disponible» aunque pandapower lo
calcula, y el flujo desequilibrado no figuraba en la matriz.

- RF-61: DONDE la red del área traiga la potencia de cortocircuito máxima de cada red externa, EL SISTEMA calculará con el
  motor abierto la corriente inicial de cortocircuito trifásico máxima y su potencia en cada barra según IEC 60909.
- RF-62: SI falta la potencia de cortocircuito de alguna red externa, ENTONCES EL SISTEMA dejará el cortocircuito del
  motor abierto «no disponible» y nombrará cada red externa y el dato que le falta.
- RF-63: SI una red externa no trae su R/X, ENTONCES EL SISTEMA tomará la de IEC 60909-0 §6.2 (R = 0,1·X) y lo dirá.
- RF-64: EL SISTEMA declarará en la matriz de motores del PIT el flujo desequilibrado como no disponible con los dos
  motores para la red de transmisión, y nombrará OpenDSS como el motor abierto del flujo por fases de distribución.
- RF-65: CUANDO exporte la red del área desde DIgSILENT, EL SISTEMA llevará la potencia de cortocircuito máxima y la R/X
  de cada red externa.

### Toda la Norma Tarifas, unidad por unidad (2026-12-08)

Usuario, 2026-12-08, tras pedirlo para el PIDE: «igual el PIT debe cumplir». El registro de la RCD 217-2013-OS/CD ya
tenía cada artículo, numeral y formato (RF-59); faltaba decir cuál cumple el conversor y cuál no.

- RF-66: EL SISTEMA tendrá una matriz de cobertura con una fila por cada unidad del registro de RF-59 (con el texto
  vigente de las modificatorias leídas), con los mismos estados y la misma comprobación que la 072:RF-121 (las tareas
  de lo que falta, en esta spec).
- RF-67: CUANDO compare alternativas, EL SISTEMA calculará el flujo de cada año del horizonte de la comparación
  (`pit.horizonte_alternativas_anios`, art. 3.14) que tenga demanda proyectada, no solo los años del diagnóstico
  (art. 5.9.4), y contará sus pérdidas y su COyM en el valor presente.
- RF-68: SI un año del horizonte no tiene demanda proyectada y queda entre dos años con flujo, ENTONCES EL SISTEMA
  interpolará en línea recta sus pérdidas entre esos dos años y dirá de cuáles salen.
- RF-69: SI la proyección acaba antes del último año del horizonte, ENTONCES cada alternativa nombrará los años que
  faltan como huecos y la comparación lo avisará citando el art. 3.14, sin recortar el horizonte en silencio.
- RF-70: EL SISTEMA valorará las pérdidas de cada alternativa como la diferencia, en cada año, con las del primer año
  sin ninguna instalación (art. 11.3): la potencia con el precio de la potencia y la energía (pérdidas de potencia ×
  factor de pérdidas `pit.factor_perdidas` del art. 21.2 × horas del año) con el precio de la energía, ambos de la
  Barra de Referencia de Generación que declara el área (`pit.areas[].precios_barra_referencia`).
- RF-71: EL SISTEMA tomará el factor de carga de cada año de la energía y la máxima proyectadas (art. 21.3) y, sin la
  energía, del que declara el área (`pit.areas[].factor_carga`) con un aviso; SI falta el factor de carga, los precios
  en barra, la regla del factor de pérdidas o una moneda común con la inversión, ENTONCES las pérdidas se compararán en
  MW y la comparación nombrará el dato que falta.
- RF-72: EL SISTEMA llenará el F-205 con el valor presente al inicio del año 1 de la inversión por nivel (MAT, AT,
  MAT/AT y AT/MT), del COyM, de las pérdidas y del costo total de cada alternativa, con dos decimales, y con la
  alternativa de menor costo total; SI la comparación no está en US$, ENTONCES dejará los montos vacíos con su causa.

### Demanda y alternativas en el expediente (2026-12-08, T75 y T76)

Las filas de la matriz de RF-66 con las tareas T75 y T76: la demanda se calculaba en módulos sueltos que el armado no
llamaba, y la comparación de alternativas no verificaba el cumplimiento de las normas en cada año (art. 5.9.3) ni
valoraba las pérdidas con la demanda coincidente con la máxima del SEIN (art. 3.18).

- RF-73: CUANDO compare alternativas con los límites del estudio, EL SISTEMA verificará en cada año evaluado del
  horizonte, en operación normal y en cada contingencia N-1 de RF-46, que cada alternativa cumple los límites de
  tensión y de carga; la que no cumple en algún año quedará fuera de la comparación con los años y los casos que lo
  impiden (art. 5.9.3); SIN los límites, la comparación avisará de que el cumplimiento no se verificó.
- RF-74: CUANDO el área tenga la demanda coincidente con la máxima del SEIN de un año, EL SISTEMA calculará con ella
  las pérdidas de ese año (art. 3.18) y dirá de qué demanda salen las de cada año; SI no la tiene, ENTONCES las
  calculará con la demanda del flujo y la comparación avisará de que no son las coincidentes.
- RF-75: CUANDO haya comparación, EL SISTEMA dejará en el expediente el F-212 de cada alternativa completa: el año 10
  de todas y los años 1, 5, 10, 15, 20, 25 y 30 de la elegida, con las obras de cada una que entran hasta ese año y el
  flujo de su motor; un año sin demanda proyectada quedará pendiente con su causa.
- RF-76: CUANDO el área declare su estadística de fallas (`pit.areas[].fallas`), EL SISTEMA llenará con ella el F-208
  del expediente y nombrará el fichero y su huella; SI no la declara, ENTONCES el F-208 saldrá como plantilla con la
  causa en los pendientes.
- RF-77: EL SISTEMA tomará como Año Representativo el año anterior al de la presentación del estudio (art. 3.1) y lo
  citará con su página y sus líneas; SI el área declara otro, ENTONCES se detendrá con los dos años.
- RF-78: CUANDO tenga la historia de las ventas de un sistema eléctrico, EL SISTEMA ajustará los modelos tendenciales
  lineal, exponencial, logarítmico y potencial con su ecuación, su coeficiente de determinación con cuatro decimales y
  las pruebas t y F (art. 8.1.2.a), y con ellos llenará el F-106.
- RF-79: CUANDO tenga la historia de las ventas del área y de sus variables explicativas, EL SISTEMA ajustará el modelo
  econométrico con cada combinación de las variables, con su ecuación, su R², la prueba t de cada variable, la F, y
  las pruebas de autocorrelación (Durbin-Watson), normalidad (Jarque-Bera) y heterocedasticidad (Breusch-Pagan) que
  pide el F-107, y con ellos llenará el F-107.
- RF-80: SI la historia declara un año atípico de un sistema con su causa, ENTONCES EL SISTEMA lo sacará del ajuste de
  ese sistema y dejará la causa en el modelo (art. 8.1.2.a); SI lo declara sin causa, ENTONCES no lo sacará y lo
  avisará.
- RF-81: EL SISTEMA proyectará las ventas sin pérdidas de cada sistema por nivel de tensión para los años 0 a
  `pit.horizonte_demanda_anios` con el modelo que declara el área o, sin él, el de mayor R² ajustado entre los válidos
  (F y t significativos, residuos normales y homocedásticos), con las proporciones por nivel del Año Representativo;
  un año ya medido llevará su venta medida, y con el econométrico del área el total se repartirá entre los sistemas con
  su participación del Año Representativo (arts. 5.9.2, 6.1, 6.2.1 y 6.2.4).
- RF-82: CUANDO arme el expediente de un área que declara su demanda (`pit.areas[].demanda`), EL SISTEMA calculará con
  ella la demanda del Año Representativo, la proyección de las ventas, la cadena de la demanda, los usuarios, el
  resumen, la densidad y la generación medida, llenará con ellos sus formatos y dejará su sustento en el expediente;
  lo que no pueda calcular quedará en los pendientes con su causa.

#### Lo que faltaba de T75 y T76 (cobertura del 2026-12-08, cob3-pit-A)

Las filas que la matriz dejaba parciales o sin hacer: la fórmula de las pérdidas no era la literal del num. 8.1.3, los
precios de la Barra de Referencia los escribía el área sin resolución, la demanda nueva, la incorporada, la densidad por
año, la generación declarada y la concesión no se comprobaban, y el planeamiento (arts. 10 a 12) y sus formatos F-201 a
F-211 no existían. Cada valor de la norma sale de una regla citada del registro (`rcd_217_2013_planeamiento.json`).

- RF-83: CUANDO el operador cargue la transcripción de la resolución de Precios en Barra (`precios_barra_v1`, con el PDF
  y su sha256 junto a ella), EL SISTEMA tomará de ella, si está vigente en la fecha del estudio, los precios de la Barra
  de Referencia del área para valorar las pérdidas y las demandas nuevas que reconoce, cada una con su página y su cita;
  SI no la carga, no está vigente o no trae la barra, ENTONCES usará los precios del perfil con el motivo de que no
  tienen resolución citada, o ninguno con su hueco, y nunca descargará la resolución. CUANDO valide las demandas nuevas
  del estudio (num. 8.1.2.c), EL SISTEMA admitirá solo las sustentadas con factibilidad o con el documento de la
  institución, con su huella, y comparará su tasa con la del sistema o la de proyectos similares.
- RF-84: EL SISTEMA subirá las ventas de cada nivel a energía con el factor literal (1 + %p) del num. 8.1.3, con %p de
  MT el de la fijación del VAD vigente y el de BT la parte perdida de la cadena MT, SED y BT, citados del registro, en
  la cadena del F-108 y en los usuarios libres del F-115 (num. 8.1.2.d).
- RF-85: EL SISTEMA comprobará el código de cada barra del F-102 con la codificación de Osinergmin citada del registro;
  ajustará el F-108 a la proyección final con su regla; tomará del perfil (`sustento_usuarios`) los documentos que
  sustentan los F-113, F-114 y F-116, con su huella, y nombrará el que falte; Y CUANDO el área declare demandas
  incorporadas (num. 6.2.8), exigirá a cada una el documento de su magnitud y un cronograma hasta el año del horizonte.
- RF-86: EL SISTEMA llenará las filas «TOTAL MAT», «TOTAL AT», «TOTAL MT» y «TOTAL» de los F-120 a F-122 con la suma de
  las barras de cada nivel según las tensiones del registro (num. 8.1.2.f) y agregará las áreas del Área de Demanda 15
  con su regla (num. 8.1.5); una barra sin nivel quedará fuera con su motivo.
- RF-87: EL SISTEMA trazará el mapa de densidad del F-123 con la cuadrícula de la regla (num. 8.1.4) para cada año del
  horizonte, con la suma de cada año igual a la del F-120 de ese año, y dejará el radio de influencia de cada SET con
  las cuadrículas que atiende; SIN el F-120, avisará de que el mapa no se escaló.
- RF-88: CUANDO el área declare la generación de su ámbito, EL SISTEMA aceptará solo la que trae su sustento de la
  regla (Precios en Barra, conexión del COES, plan de expansión o proyecto del Estado, num. 7.1.1, 7.1.2 y 9.1.x) con su
  documento, calculará la capacidad requerida por año en el horizonte de generación del registro (num. 7.2 y 11.1) y la
  llevará al F-124 con su sección de sustento.
- RF-89: CUANDO el área declare su área de concesión (`pit.areas[].concesion`), EL SISTEMA ubicará cada obra de la
  alternativa elegida y nombrará como no admisible la que queda fuera sin el documento de la entidad que la promueve
  (num. 6.2.7); SIN el polígono, dirá que el alcance no se comprobó.
- RF-150: EL SISTEMA fijará los años del estudio desde el horizonte del registro, programará las obras hacia atrás
  desde la red objetivo del año 30 y partirá de la red inicial del Año Representativo (num. 3.14, 5.9.4 y 11.4); CUANDO
  haya un Sistema Eléctrico Aislado o un área con generación propia, hará su estudio con los criterios citados (num. 3.26
  y 10.4).
- RF-151: EL SISTEMA separará las obras que entran en operación comercial en el periodo tarifario del registro, tomará
  las del Plan de Transmisión vigente como existentes en su año y retirará las bajas de su año en adelante (num. 10.2,
  10.3, 11.2 y 11.7).
- RF-152: EL SISTEMA partirá cada línea en sus tramos por Módulo Estándar, rechazará una alternativa que usa un Módulo
  menor que el mínimo de su nivel y no reubicará una SET existente (num. 3.8, 11.6 y 12.1.3).
- RF-153: EL SISTEMA definirá la topología con el año representativo, dará a cada barra la configuración del registro
  según su nivel y resolverá un criterio no fijado por la norma con el orden de preferencia de las normas técnicas del
  registro (num. 12.1.2, 12.1.4, 12.1.7 y 12.1.8.g).
- RF-154: EL SISTEMA iterará el planeamiento hasta que la red no cambie entre dos vueltas, y elegirá la sección óptima
  de cada línea como la de menor valor presente de inversión, OyM y pérdidas en el horizonte del registro, entre las
  que cumplen la capacidad, y la llevará al F-207 (num. 10.1 y 12.1.8.b).
- RF-155: EL SISTEMA calculará la cargabilidad de cada transformador con la máxima demanda no coincidente de su SET por
  devanado y el primer año en que supera su capacidad (num. 11.5, F-202), y la capacidad óptima de las SET urbanas como
  el tamaño de Módulo Estándar de menor costo total (num. 12.1.8.e, F-201).
- RF-156: EL SISTEMA calculará por SET los alimentadores de MT necesarios y nuevos de cada año con la capacidad por
  alimentador del VAD vigente (num. 12.1.8.a, F-204), propondrá primero las transferencias entre alimentadores y las
  rotaciones de transformadores antes de una inversión (num. 12.1.8.d, F-203) y admitirá la compensación reactiva solo
  donde mejora la tensión o las pérdidas con su sustento (num. 12.1.8.f y 5.9.3.a).
- RF-157: EL SISTEMA calculará las interrupciones por punto de entrega frente a los límites de calidad del registro, los
  criterios de desempeño del Área de Demanda 15, la redundancia admisible por la demanda mínima del N-1, los sistemas
  críticos y las obras de seguridad pública, cada uno con su cita (num. 12.2.1, 12.2.1.b y 12.3.2 a 12.3.5).
- RF-158: CUANDO haya una alternativa elegida con su programa, EL SISTEMA llenará en su plantilla los formatos del
  Sistema Eléctrico a Remunerar: F-206 con los parámetros de cada alta, F-209 con cada equipo de cada SET en su fila
  («0» antes de su puesta en servicio y «1» desde ese año), F-210 con cada línea y su código modular en su año de
  entrada y F-211 con el resumen por año y nivel (la doble terna duplica la longitud); y F-201 a F-204 y F-207 con los
  cálculos del planeamiento que el área declare (`pit.areas[].ser`). Cada rótulo de la plantilla se comprobará antes de
  escribir; lo que no quepa se insertará en su sitio y lo que falte saldrá vacío con su causa.

### La presentación del estudio y de su modificación (2026-12-08, T79, RF-110 a RF-125)

Usuario, 2026-12-08: «el PIT debe cumplir la Norma Tarifas al 100 %». La matriz dejaba en «parcial» la forma de la
entrega (arts. 29 a 31, num. 5.4 a 5.6), la propuesta del Plan (5.7.2, 5.7.6) y la modificación (5.8). El contenido de
los formatos de demanda, SER, inversión, COyM y tarifas es de las tareas T75 a T78; esto es lo que los envuelve.

- RF-110: CUANDO arme el expediente, EL SISTEMA escribirá un libro por cada libro oficial de la Norma Tarifas (el
  `libro` y el `sha256_libro` de cada `pit.formato.*`), sobre una copia de su plantilla oficial comprobada antes y
  después, con cada formato llenado o como la hoja oficial con su causa nombrada (los F-501 a F-523, por el art. 29.1:
  los presenta el titular con su propuesta de tarifas), su versión impresa en PDF junto a él cuando el motor de hojas
  la exporte, y `libros.json` con el estado de cada formato; SI falta la plantilla o el motor, ENTONCES lo dirá por
  libro sin detener el expediente.
- RF-111: CUANDO una celda de un formato salga de otro formato, EL SISTEMA la escribirá como fórmula hacia su origen,
  también entre libros, solo si el Gráfico 2 del art. 30.2 (`pit.enlace_formatos`) enlaza sus grupos (o es el mismo) y
  el origen está llenado; SI no, ENTONCES será un error que nombre el vínculo.
- RF-112: CUANDO se dé la organización por volúmenes, EL SISTEMA imprimirá el expediente en un PDF por volumen, con
  el rótulo del volumen y el folio en cada hoja, consecutivo de un volumen al siguiente (`pit.presentacion.foliado`,
  num. 5.5), y la relación de sustento llevará los folios impresos; un documento electrónico (KMZ, DXF) o un libro sin
  su PDF será un hueco nombrado.
- RF-113: EL SISTEMA escribirá la memoria, el resumen ejecutivo y la modificación también en Word (`.docx`, num. 5.6),
  con el mismo contenido que su JSON y los mismos bytes con el mismo caso.
- RF-114: CUANDO la presentación declare el CRS de las UTM, EL SISTEMA escribirá las instalaciones en KMZ para Google
  Earth (num. 5.6): cada SET en su UTM del F-003 con sus equipos y cada línea del F-002 entre sus dos SET; SI no hay CRS
  o una SET no tiene UTM, ENTONCES lo nombrará como pendiente, y un CRS desconocido será un error antes de escribir.
- RF-115: EL SISTEMA escribirá en la memoria (num. 5.4) una sección por grupo de formatos con celdas (criterios con su
  regla y su norma, metodología de su traza, fuentes con su huella, motores y celdas vacías con su motivo), y la
  metodología de las alternativas dirá si las pérdidas se valoraron o se compararon en MW.
- RF-116: SI una SET tiene más de una coordenada UTM distinta en el F-003 (art. 31), ENTONCES EL SISTEMA dejará vacía
  su UTM con el motivo y la nombrará como hueco; la fila sin UTM de una SET con una sola la tomará de ella.
- RF-117: SI una línea del F-002 no declara su `planilla_conforme_obra` (art. 31), ENTONCES EL SISTEMA la nombrará como
  hueco del F-002; las que la declaran irán en sus documentos de sustento.
- RF-118: EL SISTEMA clasificará el nivel de tensión por los rangos del art. 29.2 (`pit.niveles_tension_rangos`: MAT
  las tensiones listadas, AT ≥ 30 y < 138 kV, MT > 1 y < 30 kV, BT ≤ 1 kV), redondeará cada valor a los decimales de su
  concepto (`pit.decimales_formatos`) con el redondeo en su traza, y contará el año 1 del período tarifario desde el mes
  de `pit.peajes.anio_1_desde_mes`.
- RF-119: CUANDO la presentación traiga las obras del plan aprobado, EL SISTEMA dará por existentes las que entran en
  operación hasta el mes de `pit.existentes.puesta_en_operacion_hasta_mes` del año de la fijación y nombrará como
  hueco cada una de las demás que vuelva al plan sin ser parte de la alternativa de mínimo costo de una comparación con
  otra completa (num. 5.7.2); y por cada Elemento SCTPT exigirá su concesión definitiva, su descripción y su plazo de
  puesta en operación entre los documentos de sustento (`pit.existentes.sctpt_sustento`).
- RF-120: CUANDO la presentación traiga el año de la fijación, EL SISTEMA escribirá la propuesta del Plan (num. 5.7.6):
  cada Elemento con su plazo de puesta en operación comercial (mes o, sin él, año con la precisión dicha) y su CMA
  preliminar (art. 24.2: @CI con `pit.tasa_actualizacion` y `pit.vida_util_anios` más el COyM), y las bajas del
  siguiente Período Tarifario aparte de las de después.
- RF-121: CUANDO emita una modificación del Plan, EL SISTEMA exigirá que la razón de cada cambio sea una causal de
  `pit.modificacion.causales` (num. VII del lit. d) del art. 139 del RLCE) con su sustento (num. 5.8.1 y 5.8.3.b); SI
  es texto libre, otra causal o va sin sustento, ENTONCES será un error que nombre el Elemento.
- RF-122: CUANDO la modificación declare obras en curso con uno de los hitos de `pit.modificacion.obras_en_curso`, EL
  SISTEMA sacará de los cambios la postergación de esas obras (solo el año, posterior) y la listará aparte, con la vía
  de la División de Supervisión y un aviso si ya agotó sus oportunidades del período sin fuerza mayor (num. 5.8.2).
- RF-123: EL SISTEMA escribirá en la modificación su resumen ejecutivo (num. 5.8.3.a): las celdas de demanda que
  cambian, la nueva alternativa con su valor presente y la reprogramación (elimina, cambia, agrega y postergaciones).
- RF-124: EL SISTEMA comparará cada celda de los formatos de demanda (F-101 a F-124) del plan vigente con la revisada
  (num. 5.8.3.c), con su diferencia y las que solo están en uno de los dos.
- RF-125: EL SISTEMA dirá de cada aspecto mínimo del num. 5.8.3 (`pit.modificacion.aspectos_minimos`) si está
  presente, no es relevante con su sustento o falta (pendiente del expediente), y CUANDO el pedido dé el año de la
  fijación vigente, la reprogramación (5.8.3.f) llevará el plazo de puesta en operación de cada alta y solo las bajas
  del Período Tarifario vigente.

Revisión de T79, 2026-12-08 (cob3-pit-C; usuario: «nada debe quedar parcial ni sin hacer»): los libros salían con los
formatos de tarifas como plantilla aunque llegara su estudio, un formato en varias hojas detenía su libro y nadie pasaba
vínculos al libro, aunque RF-111 sabía escribirlos.

- RF-126: CUANDO un formato vaya en más de una hoja (un sistema eléctrico, un año o un titular: F-106, F-108, F-123,
  F-302 a F-304, F-503, F-505), EL SISTEMA copiará en el libro la hoja oficial del formato con el nombre «F-xxx (n)»,
  antes de escribir, y escribirá cada copia; SI dos formatos piden la misma copia, ENTONCES será un error que la nombre.
- RF-127: CUANDO el armado reciba la entrada del Estudio de Tarifas, EL SISTEMA llevará sus formatos llenados (F-301 a
  F-306, F-401 y F-501 a F-523, con los decimales del art. 29.2) a los libros oficiales de Inversión, COyM y Tarifas, en
  lugar de su plantilla.
- RF-128: CUANDO un mapeador declare que una celda sale de otro formato (art. 30.2, Gráfico 2: en su código, o en
  `config/pit_mapeo_formatos.json` con el campo y los valores que identifican la fila de origen), EL SISTEMA la escribirá
  como fórmula hacia la celda de origen llenada, con el factor de unidades y la ruta de la entrega si está en otro libro,
  solo si el origen dice lo mismo con la tolerancia del redondeo; SI el origen no está llenado, no aparece o dice otra
  cosa, ENTONCES la celda conservará su valor y el armado lo nombrará como pendiente. Declarados: F-305 desde F-301,
  F-303 y F-304; F-513 desde F-511 y F-512; el CI y el COyM del F-514 desde el F-306 y el F-401 (Inversión y COyM →
  Tarifas); la energía del Área del F-503 desde el F-119 (Demanda → Tarifas).
- RF-129: EL SISTEMA calculará el CMA preliminar de la propuesta del Plan (RF-120) con el cálculo del Estudio de Tarifas
  (`tarifas.cma`, art. 24.2), sin otra fórmula.

Revisión de T79, 2026-12-08 (cob4-pit-C): con el SER ya en el armado (RF-158), quedaban parciales 30.1.3, 5.7, 5.8.3.d
y los arts. 30, 35, 36 y 37, porque ningún vínculo del Gráfico 2 entraba ni salía del SER y el aspecto 5.8.3.d se daba
por presente con dos alternativas, aunque el F-205 no trajera sus pérdidas valoradas.

- RF-130: CUANDO el SER y su origen estén llenados, EL SISTEMA vinculará las celdas del Gráfico 2 que entran y salen
  del SER (RF-128): la demanda de cada SET del F-204 (Demanda → SER) como la suma de sus barras en el F-120 del mismo
  año, sin decimales; y la longitud de cada línea nueva del F-301 y del F-305 (SER → Inversión) desde la del F-206 con
  el mismo código. Un origen podrá sumar varias filas (`suma`), redondear (`redondeo`, la fórmula queda como
  `ROUND(SUM(...),n)`) o ser opcional (`opcional`: sin el formato de origen o sin su fila, la celda conserva su valor y
  no hay pendiente); SI el origen no coincide, ENTONCES no se vinculará y el armado lo nombrará como pendiente. Los
  enlaces IG → SER y SER → COyM no copian celdas: el SER es de las altas y la IG de lo existente, y el F-401 es un
  agregado mensual.
- RF-131: EL SISTEMA dará por presente el aspecto 5.8.3.d solo CUANDO haya dos o más alternativas y el F-205 traiga
  de cada una sus pérdidas valoradas (num. 5.7.4) y su costo total en valor presente; SI falta alguna, ENTONCES el
  aspecto faltará con un pendiente que nombre la alternativa sin valorar.
- RF-132 a RF-149: no se usan (la presentación terminó en RF-131 y el planeamiento se numeró desde RF-150).

### Asignación de pago, costos y Estudio de Tarifas y Compensaciones (2026-12-08)

Usuario, 2026-12-08: «el PIT debe cumplir la Norma Tarifas al 100 %, cada artículo con sus numerales». La matriz de
RF-66 dejaba sin hacer los arts. 3, 4 y 13 a 28 (T77 y T78): a quién se asigna el pago de cada elemento, sus costos y
el estudio de Tarifas y Compensaciones que la norma pide al titular (5.10 y 5.11). Las reglas que usan van en
`config/normativa/rcd_217_2013_tarifas.json`, con su cita literal, su página y sus líneas.

- RF-90: EL SISTEMA clasificará cada elemento por su tipo de sistema del art. 4 (SSTD, SSTG, SSTGD, SSTL, SCTPT,
  SCTPI, SCTLN, ST059) con la lista de la regla `pit.tarifas.tipos_sistema`, y el SSTL contará como SSTD; SI un
  elemento declara un tipo fuera de la lista, ENTONCES EL SISTEMA lo rechazará nombrando el elemento y la lista.
- RF-91: EL SISTEMA conformará el SER de cada tipo según el art. 13.1 (SSTD existente al 23-07-2006 menos las bajas;
  SSTG, SSTGD y SCTLN, el SEA; SCTPT, el Plan de Transmisión; SCTPI, el Plan de Inversiones aprobado; ST059, su
  contrato), el SER del Área como unión de los de cada tipo con su origen (13.3, 3.25), y listará los elementos de
  SSTD y SCTPT, cuyo SER no se define con los arts. 10 a 12 (13.2).
- RF-92: EL SISTEMA dejará fuera del SER del Área, con su causa, las instalaciones usadas o pagadas en exclusiva por su
  Titular o por Usuarios Libres (3.2) y las subestaciones cuya mayor tensión es menor que la de
  `pit.tarifas.set_tension_min_kv` (30 kV: SED, 3.27 y 3.28).
- RF-93: EL SISTEMA dará a cada elemento a implementarse su porcentaje de pago a la demanda y a la generación (14.1):
  100 % a la demanda para el SCTPI de uso exclusivo de la demanda (14.3.1) y para la celda de acoplamiento del SCTPI
  (14.5.1), 100 % a la generación para el SCTPI de uso exclusivo de los generadores (14.3.2) y para la celda pedida
  por la generación (14.5.2), la proporción de las demás celdas de la SET para las otras celdas de acoplamiento
  (14.5.4), el del tipo cuando es fijo (art. 4) y, si no, el del estudio; SI falta, ENTONCES quedará como hueco.
- RF-94: EL SISTEMA valorará cada elemento como nuevo, sin factor de depreciación (15.5), con el Módulo Estándar de
  menor costo entre los que coinciden con su clima, altitud, terreno, espacio y zona (15.4), y un componente
  sustituido por otro de más capacidad, salvo el transformador, por la diferencia entre los dos módulos (15.6).
- RF-95: DONDE un SCT haya sido reasignado por el DS 018-2021-EM, EL SISTEMA aplicará el FAXC de su proceso a su costo
  de inversión (15.7), su COyM (17.5) y su CMA (24.11), y tomará la fórmula de actualización que dé ese proceso
  (28.6); SI falta el FAXC o la fórmula, ENTONCES el valor quedará como hueco con su causa.
- RF-96: EL SISTEMA prorrateará las obras comunes y servicios auxiliares (16.1.1) y el centro de control y las
  telecomunicaciones incrementales (16.1.3) entre los elementos nuevos de cada SET nueva del mismo año, en proporción
  a su costo, sin prorratear la celda de acoplamiento (16.1.2) ni nada en una SET existente; desagregará el costo de
  cada elemento en procedencia nacional, extranjera, aluminio y cobre (16.2); aplicará el factor del 16.5 a la línea
  preparada para doble terna con un circuito; y comparará por valor presente los dos circuitos subterráneos a la vez o
  desfasados (16.6).
- RF-97: EL SISTEMA calculará el COyM de cada elemento salvo el del SSTD (17.1), todo como procedencia nacional
  (17.4), junto a su costo de inversión en el mismo formato (18.1, 18.2), y su suma por responsable de pago, titular,
  parte y año (18.3), como la de la inversión (16.4).
- RF-98: EL SISTEMA calculará los FPMd por parte del sistema equivalente (MAT, MAT/AT, AT y AT/MT; 19.3, 19.5) con
  los retiros de cada parte desde las demandas DMT, DAT A, DAT B y DMAT B y las pérdidas de la parte aguas abajo
  (19.5), los transformadores agrupados por su relación (19.6), solo con los elementos asignados a la demanda (19.2) y
  sin los conectados entre dos barras con Precios en Barra ni los SSTG y SCTG (19.8); dará un valor único por parte
  ponderado por la demanda de los años (19.4) y de los sistemas del Área (19.7), y expandirá los precios desde la
  Barra de Referencia de menor precio reflejado (19.1, 3.4).
- RF-99: EL SISTEMA calculará el FPMdP = 1 + p/P de cada año con las pérdidas del flujo coincidente con la máxima del
  SEIN (20.1 a 20.3) y el FPMdE = 1 + p·fperd/fcarga con las del flujo de la máxima anual (21.1, 21.2) y el factor de
  carga Ei/(Pmaxi·T) de la proyección, descontadas las inyecciones de la generación aguas abajo (21.3).
- RF-100: EL SISTEMA calculará el Ingreso Tarifario mensual por potencia y por energía, y su total a fin de año con la
  tasa mensual, solo de los elementos de MAT o MAT/MAT asignados a la demanda y conectados entre dos barras con
  Precios en Barra (22.1, 3.15); a los demás no les dará IT y dirá por qué.
- RF-101: EL SISTEMA calculará los factores estacionales Feei = Ei/Eanual del Año Representativo, con el mes sin dato
  igual al siguiente y su suma igual a 1,00 (23.2), la energía mensual de cada año del periodo por parte (23.1) y su
  valor presente con la Tasa Mensual (1 + tasa)^(1/12) − 1 (23.3).
- RF-102: EL SISTEMA calculará el CMA = @CI + COyM de cada elemento distinto del SSTD con la vida útil y la tasa del
  registro (24.2, 3.5), lo marcará preliminar mientras no tenga su Acta (24.9), lo desagregará con los coeficientes
  de su fórmula (24.7) y lo pasará a soles con el tipo de cambio venta SBS que se declare (24.6); SI falta el tipo de
  cambio, ENTONCES el CMA quedará en US$ con su causa.
- RF-103: EL SISTEMA actualizará el CMA con el Factor de Actualización de su fórmula (24.3, 24.5), deducirá del CMA de
  cada titular el de sus bajas actualizado con la fórmula del SSTD (24.4, 24.1.7) y dará el CMA del Área con el SSTD
  y solo las altas y bajas validadas en la Liquidación Anual, más las del plan anterior en servicio y no liquidadas
  (24.8, 24.10).
- RF-104: EL SISTEMA calculará el peaje unitario de cada parte, del Área y de cada titular, como VP(CMA − IT anuales)
  entre VP(demandas mensuales) en el horizonte de `pit.tarifas.peaje_horizonte_anios`, en ctm S/./kWh (25.1, 25.2), y
  el peaje acumulado en el sentido del flujo (26.1).
- RF-105: EL SISTEMA calculará un único monto de compensación por grupo de instalaciones de un mismo grupo de
  generadores (27.1) como los pagos uniformes de `pit.tarifas.compensacion_meses` meses de la parte del CMA asignada a
  ellos (27.3), y lo repartirá con los porcentajes del Procedimiento de Asignación que se declaren (27.2); SI esos
  porcentajes no suman 100, ENTONCES lo rechazará.
- RF-106: EL SISTEMA dará una fórmula de actualización por Área para los SSTD, una por elemento SCT y una por generador
  para los SSTG (28.1), con los coeficientes a, b, c y d de cada componente entre el total (28.2, 28.4) y el Factor de
  Actualización con los índices TC, IPM, cobre y aluminio que se declaren (28.3); SI falta un índice, ENTONCES el FA
  quedará sin calcular y lo nombrará.
- RF-107: EL SISTEMA preparará el Estudio de Tarifas y Compensaciones de un Área en el orden del Gráfico 2 (5.11.1 a
  5.11.5) con lo que pide el 5.10 (resumen ejecutivo, asignación de pago, costos de inversión de las instalaciones con
  Acta de Alta validada, COyM, FPMd e IT, CMA, peajes, compensaciones y fórmulas), y cada paso al que le falte un dato
  dejará su hueco con la causa sin detener los demás.
- RF-108: EL SISTEMA dará el contenido de cada formato del Título IV del estudio (F-301 a F-306, F-401 y F-501 a
  F-523) como tabla con el artículo que lo pide; SI un formato no tiene datos de origen, ENTONCES lo dirá.
  CUANDO se arme el expediente con la entrada del estudio, EL SISTEMA escribirá cada uno de esos formatos celda a
  celda en su plantilla oficial transcrita: cada valor en la celda de su sección con su traza, una hoja por año o por
  titular cuando la plantilla lo pide, las filas que falten insertadas, los rótulos de ejemplo que sobren vaciados y
  las celdas sombreadas sin escribir; SI la plantilla ya no trae los rótulos que espera el mapeo, ENTONCES no
  escribirá y lo dirá; y SI falta un dato, ENTONCES la celda quedará vacía con su motivo y el formato con su hueco.
  El nivel de tensión de cada elemento es el de la definición 29.2 (MAT 500, 220 o 138 kV; AT de 30 kV a menos de
  138 kV; MT de más de 1 kV a menos de 30 kV; BT hasta 1 kV), no la lista de tensiones de diseño del 12.1.1.
- RF-109: CUANDO el motor abierto resuelva un flujo, EL SISTEMA dará las pérdidas de cada línea y transformador y la
  potencia en sus dos extremos, y sumará esas pérdidas por parte del sistema equivalente (20.1, 21.1, 22.1).
- RF-159: no se usa (el planeamiento terminó en RF-158 y la comprobación del Usuario Libre se numeró RF-160).
- RF-160: CUANDO el perfil declare un Usuario Libre (definición 3.31), EL SISTEMA comprobará su máxima demanda anual
  con el rango del art. 3 del Reglamento de Usuarios Libres (DS 022-2009-EM) del registro, con su cita y la huella de
  la copia oficial: de más de 200 a 2 500 kW será libre por elección (3.2) y de más de 2 500 kW, libre (3.3); SI
  no pasa de 200 kW, ENTONCES lo rechazará nombrándolo, porque es Usuario Regulado (3.1).

## El PIT sobre el .pfd de un periodo cargado desde la web (órdenes del usuario del 2026-12-09, RF-161 a RF-189)

Por qué. El usuario pidió que el módulo PIT de la web trabaje sobre el modelo de DIgSILENT del PIT: el `.pfd` se
importa como copia de trabajo, nunca sobre el original; sobre ella el conversor construye las obras del PIT con sus
fechas, la demanda de cada año del F-121, los casos y escenarios por año, y devuelve el `.pfd` resultante con los
formatos y la tabla obra → año → variación y etapa igual a lo creado en DIgSILENT. Después confirmó el alcance con el
`.pfd` de una fijación vigente como plantilla: el conversor analiza su estructura (diagnóstico por año, alternativas por
sistema, valorización con el horizonte largo, un escenario por caso, variaciones por carpeta de plan con la
reprogramación), la compara con el F-100 vigente y construye sobre el `.pfd` del periodo que declare el operador lo
mismo, con el F-121 en las cargas por la regla del vigente; y la web muestra cada paso con su numeral de la Norma
Tarifas (5.9, la secuencia de RF-58) y su estado. El periodo del `.pfd` es el que declara el operador, de cualquier
PIT; nunca se supone.

- RF-161: CUANDO el operador suba un `.pfd` o dé su ruta desde el módulo PIT con su Área de Demanda y el periodo que
  declara («AAAA-BBBB», cualquiera), EL SISTEMA lo registrará como fuente `pfd` del espacio con su huella SHA-256 y
  la clave `pit:<periodo>:<área>`, reemplazable por periodo y área como el SICODI, el F-100 o los TdR (el nuevo pasa a
  vigente y el anterior se conserva).
- RF-162: SI el fichero no es un `.pfd`, está vacío, o falta su periodo o su área, ENTONCES EL SISTEMA lo rechazará
  antes de copiar nada y dirá el motivo; un periodo que no es «AAAA-BBBB» con el año final después del inicial se
  rechaza, no se corrige.
- RF-163: EL SISTEMA dará el periodo que se elabora desde el periodo declarado del `.pfd`: el siguiente con la duración
  de la biblioteca (5.7.6, 107:RF-55), salvo que el operador pida otro; SI la biblioteca no trae la duración, ENTONCES
  lo dirá y no lo deducirá.
- RF-164: EL SISTEMA tomará la carpeta del PIT en DIgSILENT de `pit.carpeta_digsilent` del perfil de empresa, la
  mostrará en el módulo PIT e importará ahí el `.pfd`; SI el perfil no la declara, ENTONCES la pedirá y no supondrá
  ningún nombre.
- RF-165: EL SISTEMA trabajará siempre sobre una copia del modelo en esa carpeta, marcada como copia de trabajo en su
  descripción para que la reutilización por huella (004:RF-82) no la tome por el modelo; la copia de una lectura se
  borrará al terminar, y solo un proyecto con esa marca se borra.
- RF-166: CUANDO se construya una obra, EL SISTEMA creará una variación con una etapa en la fecha de entrada de la
  obra (el 1 de enero de su año, convención del conversor porque ni el F-305 ni la norma fijan el día; o la de la etapa
  del `.pfd` de referencia que se reproduce), grabando sus altas y sus bajas, con la hora del caso y las variaciones
  activas restituidas al terminar.
- RF-167: SI la variación de una obra ya está en el proyecto, ENTONCES EL SISTEMA no la duplicará: la dará como
  existente si su etapa tiene la misma fecha y como «otra fecha» con un aviso si no.
- RF-168: EL SISTEMA construirá las altas de barras, líneas, transformadores de dos devanados y compensaciones desde el
  contrato de la red del área y las bajas por su id; lo que no pueda construir quedará nombrado con su causa.
- RF-169: EL SISTEMA dejará cada año en su caso con la hora de estudio en ese año, con las obras del `.pfd` y las
  aprobadas activas en todos sus casos, y la demanda del F-121 de su año en las cargas del escenario del caso (nunca en
  los datos de red).
- RF-170: EL SISTEMA dará la tabla obra → año → variación → etapa → fecha → casos, en JSON y Excel, releída de
  DIgSILENT, y dirá si lo creado coincide con lo planeado y cada diferencia.
- RF-171: CUANDO se pida, EL SISTEMA exportará la copia a un `.pfd` con `ComPfdexport` (desactivándola, porque
  DIgSILENT no exporta un proyecto activo) y dará su huella.
- RF-172: EL SISTEMA mostrará en el módulo PIT cada paso de la secuencia de la Norma Tarifas (demanda F-100, red,
  diagnóstico, alternativas, evaluación, programación y formatos) con su numeral y el estado del flujo del `.pfd`
  (hecho, listo o falta).
- RF-173: EL SISTEMA listará los `.pfd` ya importados en la carpeta del PIT desde una relectura de esa carpeta, con su
  nombre, su huella si la marca de importación la trae y el periodo declarado (del registro con la misma huella o el
  que dio el operador); las copias de trabajo no se ofrecen.
- RF-174: CUANDO el operador elija un `.pfd` ya cargado como referencia o como base, EL SISTEMA no lo reimportará,
  guardará su periodo declarado y trabajará sobre una copia.
- RF-175: EL SISTEMA dará la matriz «pieza del expediente vigente → lo emite el conversor (sí, parcial o no) →
  generador, RF y tarea» leyendo las hojas de los libros del expediente vigente del área; cada pieza tendrá un
  generador que existe en el código o un hueco nombrado con su causa, y una hoja que el catálogo no nombre se dirá.
- RF-176: SI el espacio ya tiene el F-100 (clase `pit`), ENTONCES EL SISTEMA lo reutilizará y lo mostrará como «ya
  cargado» con su huella y el periodo que dice el propio libro (su cabecera o, si calla, su nombre); SI ese periodo no
  es el del `.pfd` de referencia, ENTONCES lo avisará con la cita de la duración del periodo, sin bloquear.
- RF-177: CUANDO se analice el `.pfd` de referencia, EL SISTEMA dará desde su diagnóstico (`csg-pfd-diagnostico-v1`)
  sus casos por carpeta y año, cada uno con su escenario, la carpeta de este y si su fecha de estudio cae en el año de
  su nombre; los escenarios por carpeta y los que no usa ningún caso; y sus variaciones por carpeta de plan, con el
  periodo que nombra la carpeta, el año aprobado (el del nombre o la subcarpeta del año) y el de cada etapa, marcando
  reprogramada la que no cae en el año aprobado y fuera del periodo la que cae fuera del periodo del plan.
- RF-178: EL SISTEMA comparará el F-121 del F-100 con las cargas de cada caso cuyo año trae el F-121, en las redes del
  área que dé el operador o, si no, las que deduzca por la densidad de coincidencias exactas por carga (una P a dos
  decimales se repite por azar en las redes grandes).
- RF-179: EL SISTEMA pondrá cada barra con demanda de cada caso en un grupo: en una carga (con tolerancia de redondeo a
  dos decimales), repartida en dos o tres cargas de su nombre con el total, con otro valor (diciendo cuál y la
  diferencia), fuera del área (una carga de otra red con su P y su nombre, diciendo la red) o sin carga (con las
  coincidencias por azar dichas aparte).
- RF-180: EL SISTEMA dará la regla de construcción del `.pfd` de referencia: las carpetas de casos que llevan el F-121
  (la mediana de sus casos con al menos un tercio de las barras en una carga o un reparto) y las que no, y por barra
  su grupo más frecuente, si fue estable, sus cargas con la parte de cada una en un reparto y, si no se reproduce, su
  causa.
- RF-181: CUANDO se construya sobre el `.pfd` base (el del periodo declarado por el operador), EL SISTEMA reproducirá
  en su copia la organización del de referencia: cada caso en su carpeta con su fecha de estudio y su escenario de su
  mismo nombre en su carpeta de escenarios; en las carpetas que llevan el F-121, la P de cada carga por la regla de su
  barra (una carga o el reparto con sus partes); lo que no se reproduzca (barras sin regla, años sin F-121, cargas que
  no están en la base) quedará nombrado con su causa. Las variaciones del de referencia que la base no tiene se
  cuentan y no se copian: el diagnóstico no trae sus equipos (enmendado el 2026-12-23, RF-244).
- RF-182: EL SISTEMA releerá la copia construida y la comparará con el de referencia: misma estructura sí o no, con
  cada diferencia (caso que falta o sobra, fecha de estudio, escenario, carpeta de plan que falta).
- RF-183: EL SISTEMA mostrará en el módulo PIT el resumen del análisis (recuentos, carpetas, reprogramadas, redes del
  área, grupos y huecos) con la descarga de su informe en JSON y Excel, y el resultado de la construcción con su
  comparación con el de referencia y la descarga del `.pfd`.
- RF-184: CUANDO la suite tenga el diagnóstico real de un `.pfd` de referencia (`CSG_PFD_DIAGNOSTICO`) y su F-100
  (`CSG_PIT_F100`), EL SISTEMA lo analizará en una prueba real; sin ellas, la prueba se omitirá y la suite no se dará
  por buena.
- RF-185: EL SISTEMA leerá en el diagnóstico de un `.pfd` todas sus variaciones (`IntScheme`), estén en la carpeta de
  variaciones del proyecto o en el esquema antiguo de DIgSILENT (`Network Model\Network Data\Variations\<plan>\<año>`),
  sin suponer la carpeta. Motivo: el `.pfd` del PIT anterior salía sin ninguna variación aunque cada caso tenía cientos
  activas.
- RF-186: CUANDO el `.pfd` base guarde sus obras por plan y año (`<plan aaaa-bbbb>\<año>\<obra>`), EL SISTEMA pondrá
  cada obra del plan que se elabora en la misma forma, con el periodo nuevo (`<plan del periodo nuevo>\<año>`); si la
  base no tiene esa forma, la obra quedará en la carpeta que traiga.
- RF-187: CUANDO el operador pida construir sobre el propio `.pfd` de referencia, EL SISTEMA trabajará en una copia
  marcada de este: le quitará las variaciones de las carpetas de plan del periodo (con cuatro o con dos cifras,
  «PIT 25-29») sin volver a crearlas vacías, y en los casos de las carpetas que llevan el F-121 (diagnóstico y
  alternativas) escribirá sus cargas desde el F-121 de su año, cada caso con el reparto que tiene en el de referencia y
  con sus propias variaciones, fecha y escenario. En un proyecto sin la marca de copia no quitará nada.
- RF-188: EL SISTEMA dirá de cada barra del F-121 por qué está en su grupo: una carga, la carga partida en dos o más,
  la carga de otra tensión de la misma SET, la carga de otra red, una barra de transmisión (60 kV o más) sin carga, que
  es un cliente libre o un nodo de transmisión, o una barra sin carga de distribución; y si cambia de grupo entre casos,
  en cuántos.
- RF-189: EL SISTEMA comparará lo construido con el original por caso, escenario, variación (carpeta, nombre, años de
  sus etapas y lo que da de alta, de baja o cambia en la red), variaciones activas de cada caso y carga del área (su P, ±
  el redondeo), y dejará el informe de diferencias en JSON y Excel para la web. Una variación creada vacía, o un caso con
  otras variaciones activas, no es «misma estructura». Motivo (2026-12-22): en la fijación real el plan volvía a crear 55
  obras sin ninguno de sus 720 cambios, y 80 casos con 29 conjuntos de variaciones activas copiados de uno solo, y la
  comparación por nombre, carpeta y año no lo veía.
- RF-210: CUANDO el operador cargue un F-100 vigente, EL SISTEMA clasificará cada hoja y cada columna sin nombres fijos.
  Una celda de entrada es una constante numérica, de fecha o booleana. Una celda de cálculo es una fórmula. Un parámetro
  es una constante única de su columna o una constante sobre la primera fila de años. También separará los rótulos de
  año y las columnas de índice. Cada hoja será de entrada, mixta, de cálculo, de parámetros o vacía.
- RF-211: EL SISTEMA dará, para cada hoja de cálculo, las hojas de origen que citan sus fórmulas. Las hojas se recorren
  en el orden de la cadena: una hoja va después de todas las que cita.
- RF-212: EL SISTEMA deducirá el año base del libro de sus fechas (la moda de los años) o, si no las tiene, del año que
  más series empieza. Leerá los años de cabecera de cada hoja: los rótulos de año y los textos de cabecera de sus
  columnas de entrada.
- RF-213: CUANDO se construya el F-100 del periodo nuevo, EL SISTEMA copiará la plantilla y correrá los años según la
  diferencia de años base, tanto los rótulos constantes como los textos de cabecera. Reescribirá solo las celdas de
  entrada, desde la fuente de su clase. SI una columna no tiene fuente o la fuente no la trae, ENTONCES la dejará vacía
  como hueco con su hoja, columna, cabecera, número de celdas y motivo. Nunca conservará el valor de otro año (el del mismo
  año, RF-330).
- RF-214: EL SISTEMA comprobará que las fórmulas de cada hoja son idénticas antes y después de construir, con su huella
  por hoja, y que la plantilla no cambia (sha256). SI difieren, ENTONCES no dejará el libro. Pondrá `fullCalcOnLoad`
  para que Excel recalcule al abrir, y dirá cuántos gráficos tenía la plantilla.
- RF-215: EL SISTEMA casará cada columna de entrada con la de su fuente por los términos que la distinguen dentro de su
  grupo de cabecera, y por similitud si hay empate. Casará las filas por su rótulo único («clave») o por orden
  («lista»). Las filas de la fuente que sobran o faltan quedan como hueco con su motivo.
- RF-216: EL SISTEMA calculará en Python las fórmulas de las hojas declaradas en la configuración (F-121 y F-122) sobre
  el libro construido, sin Excel. Contará los errores de cálculo por hoja y las funciones que no conoce. Sobre el F-100
  vigente sin cambios, el cálculo reproducirá los valores guardados por Excel.
- RF-217: no se usa.
- RF-218: CUANDO el libro tenga la historia de ventas (F-105), EL SISTEMA ajustará las seis tendencias del F-106
  (lineal, exponencial, logarítmica, polinomios de grado 2 y 3 y potencial) con sus coeficientes y su r², y las
  escribirá en la hoja. Sobre el F-105 de una modificación publicada, reproducirá su F-106.
- RF-219: CUANDO el libro declare en la cabecera del F-107 los modelos econométricos (TARIFA(-1), PBI,
  CLIENTES, AR(1), D2015…), EL SISTEMA ajustará cada modelo log-log con el motor de proyección de la 031 y la 089, y
  escribirá coeficientes y estadísticos. SI falta una variable, ENTONCES el modelo quedará como hueco con su motivo.
- RF-220: EL SISTEMA llenará «Tasas» con la proyección del modelo elegido en la 031, o con la tasa manual si
  el operador la fijó, y las pérdidas desde su fuente. SI faltan, ENTONCES serán un hueco con su motivo. Llenará el F-104
  con las exógenas de la 031 y el F-105 con las ventas del SICOM o comerciales.
- RF-221: EL SISTEMA cerrará el F-100 con una comprobación: ninguna celda de entrada sin fuente salvo los
  huecos declarados, y F-121 y F-122 calculados sin errores. Lo que falte lo dirá por hoja.
- RF-222: CUANDO el espacio de trabajo tenga el F-100 vigente entre sus fuentes, EL SISTEMA construirá el libro del
  periodo nuevo en `derivados/pit_f100/` con el nombre `<plantilla>_periodo_<año>.xlsx`. El año base será el que fije el
  operador o, si no lo fija, el de la medición.
- RF-223: EL SISTEMA guardará la huella de lo que entra (fuentes vigentes, año base y reglas) y no repetirá una
  construcción con la misma huella, salvo que el operador la fuerce.
- RF-224: EL SISTEMA marcará cada hoja de entrada como «actualizada», «sin fuente» o «sin cambios» (su fuente no cambió
  desde la construcción anterior). Para una fuente de otro módulo ya registrada en la empresa (la medición de la
  calibración, la proyección de la 031), tomará esa y dirá de qué clase sale.
- RF-225: CUANDO el operador suba o reemplace por la web una fuente del F-100 (el vigente, la medición, las exógenas, las
  ventas, la proyección, las cargas nuevas o la red del área), EL SISTEMA reconstruirá el libro en la cola de
  planeamiento sin que pulse nada, si la huella cambió.
- RF-226: EL SISTEMA mostrará en la pestaña «Estudio PIT» el panel «Datos de entrada del F-100». Habrá una fila por
  fuente: cargada (fichero, fecha, huella y origen) o «Falta», y en ambos casos se podrá subir. Debajo, el año base, el
  libro con su fecha y su huella, las celdas sin fuente y cada hoja de entrada con su estado. Sin texto de sobra y sin
  citar requisitos.
- RF-227: EL SISTEMA leerá de `config/pit_f100_fuentes.json` qué clase de fuente alimenta cada hoja (por patrón de
  nombre y de cabecera), qué hojas produce el conversor y cuáles se calculan. Cada clase será registrable en las fuentes
  de la empresa.
- RF-228: EL SISTEMA llenará «Registros» desde los libros de medición de cabecera del año
  (`2.-medicioncabecera/<año>`), por barra de SET. Usará el medidor del transformador si lo hay, y si no, la suma de los
  alimentadores de la barra por la red convertida. Tomará kWh = kW × 0,25 y kVARh = kVAR × 0,25. Comprobará medidor
  contra suma con la tolerancia de la regla de balance existente. Una barra sin datos será un hueco con su motivo. Los
  libros grandes se leerán con calamine por partes.
- RF-229: EL SISTEMA llenará el F-113 en sus dos bloques.
  - Usuarios con medición: saldrán de los libros mensuales de clientes importantes del año base (fuente «clientes»).
    El libro de suministros dará el alimentador y unirá el código renumerado. La máxima será la mayor POT del año y la
    energía la suma de las EA, solo con los doce meses. Las coincidentes serán su potencia en el instante de la máxima
    de su barra, de su SET y de su sistema (las curvas de «Registros») y en el de la máxima del SEIN que declare el
    operador en los ajustes.
  - Usuarios en AT que no están en esos libros: saldrán del perfil (`pit.usuarios_libres`, RF-9) con su máxima.
  - Demandas incorporadas: saldrán del bloque de cargas nuevas (specs 040 y 042) con lo que piden y los factores de la
    curva de su barra (FPHMS, FCP, FS y FC). Una ampliación entra como su propia fila, como en el formato entregado.

  Cada usuario se casará por su código y se ubicará por alimentador→SET→barra, nunca por nombre. Si no caben todos en
  las filas de la plantilla, entrarán primero los de mayor demanda del año y los demás se nombrarán. Lo que no se sepa
  quedará vacío con su motivo, y el informe `f113.json` quedará junto al libro.
- RF-230: EL SISTEMA llenará las tensiones del F-102 y del F-120 desde la red del área (RF-235).
- RF-231: EL SISTEMA leerá en cada cabecera de «Registros» la magnitud (kWh o kVARh), la SET y la tensión de su barra.
  Buscará la SET en la estructura de la empresa por su nombre, en palabras enteras y nunca por un trozo de otra
  palabra. La barra llevará el medidor de su transformador. Si no lo tiene, llevará la suma de sus alimentadores por la
  red convertida, solo si todos tienen medida: no escalará la parte que sí la tiene. Una SET que no esté en la estructura,
  un medidor que no traiga la medición o un intervalo sin registro quedarán vacíos con su motivo, nunca con el valor del
  periodo anterior ni rellenados. Sin estructura, toda la hoja quedará vacía con su motivo.
- RF-232: CUANDO una SET tenga en el formato dos barras de la misma tensión, EL SISTEMA no adivinará qué transformador
  es cada una. Las dos quedarán vacías, con los medidores candidatos en el motivo, hasta que el operador declare en los
  ajustes del F-100 qué medidores van a cada letra de columna. Una letra que no sea de la hoja se rechazará.
- RF-233: EL SISTEMA comparará el medidor de cada barra con la suma de sus alimentadores con la regla de balance de la
  calibración (spec 096). Dejará junto al libro el informe de «Registros» con el origen de cada columna, sus medidores o
  alimentadores, el balance y los motivos. La web guardará la declaración de RF-232 con el año base. Pasará a la
  construcción la estructura y el libro «medidor por alimentador» del espacio; sin estructura, el contexto quedará vacío
  sin fallar.
- RF-234: EL SISTEMA comparará el libro construido con uno de referencia del mismo año base, hoja a hoja y celda a
  celda, y dará la causa de cada diferencia:
  - en una celda de entrada vacía, el motivo del hueco que dejó la construcción;
  - en una celda escrita con otro valor, «el conversor escribe otro valor», con su celda;
  - en una celda de fórmula recalculada, el arrastre de las hojas de las que toma y que ya difieren. En una hoja mixta
    se cuentan también sus propias celdas de entrada.

  Solo una fórmula que da otro valor con los mismos datos de origen quedará «sin causa». La referencia se leerá en
  copia, sin escribir en ella.
- RF-235: EL SISTEMA tomará la tensión de cada fila del F-102 y del F-120 de su barra en la red del área, por su código y
  sin distinguir mayúsculas. Una barra que la red no traiga quedará vacía con su motivo y no se deducirá del código.
  Sin red del área, toda la columna será un hueco con su motivo.

  Cuando el libro de la red no traiga la barra y el espacio tenga analizado el `.pfd` de referencia (RF-177 a RF-180),
  la tensión será la de la barra del modelo de la carga con que el F-121 casa el código por su P (grupos «carga» y
  «reparto»). El diagnóstico del `.pfd` dará, por eso, la barra y la tensión nominal de cada carga. Un código cuyas
  cargas estén en barras de tensiones distintas quedará vacío con ese motivo. Por qué: en el modelo de la modificación
  2025 de un área real, ningún código del F-102 ni del F-120 nombra una barra (las barras se llaman «1» o «12(1)» en su
  subestación), y la carga de cada código sí está en el modelo.
- RF-236: EL SISTEMA estimará cada modelo econométrico del F-107 con la ecuación de su cabecera, sobre la historia del
  F-104 del libro nuevo y la muestra declarada en los ajustes del F-100 (desde y hasta, con desde menor que hasta). Los
  modelos sin AR saldrán por mínimos cuadrados; los AR(1), por máxima verosimilitud exacta, con la varianza del error
  contada como coeficiente también en el estadístico F. Dará su R², su F, sus coeficientes y sus t. Una proyección
  cuyas explicativas futuras no traiga la historia quedará vacía con su motivo, nunca extrapolada.
- RF-237: EL SISTEMA llenará la sección «tasas de crecimiento» de «Tasas» con la energía de cada sistema y año de la
  proyección por sistema de la 031 (`tabla_n1.json`) sobre la del año anterior. Esa proyección ya lleva la tasa manual
  del operador, así que no se aplica otra vez. Una fila AT, un sistema sin proyección o un año fuera de su horizonte
  quedarán vacíos con su motivo. En las demás secciones, las pérdidas equivalentes en AT valdrán 1 (sin pérdidas en AT,
  RF-84), y lo que ninguna fuente da quedará vacío con su motivo.
- RF-238: DONDE la red del área traiga máquinas síncronas o generadores estáticos en servicio, EL SISTEMA los tomará
  como fuentes del cortocircuito del motor abierto según IEC 60909: la síncrona con su reactancia subtransitoria, su
  tensión nominal y su factor de potencia, y el generador estático con su factor k. No pedirá la S″k de la red externa que
  representa a una máquina en el flujo, ni la de un compensador estático, y nombrará la máquina y el dato que le falte.
- RF-239: DONDE el tipo de una línea de DIgSILENT no dé su resistencia, su reactancia o su tensión (un tipo de torre,
  geométrico o de cable, o una línea por tramos sin tipo propio), EL SISTEMA la exportará con la impedancia, la
  susceptancia, la tensión y la corriente nominal que DIgSILENT calcula para el elemento, y una rama sin tensión propia
  tomará en el ámbito la de sus barras en vez de quedar fuera como «menor que la mínima».
- RF-240: CUANDO el PIT haga la copia de trabajo de un modelo de su carpeta, EL SISTEMA le dará un nombre que quepa en
  los 40 caracteres de DIgSILENT y seguirá con el nombre que DIgSILENT le dejó, para activarla, leerla y borrarla.
- RF-241: CUANDO se construya sobre el propio `.pfd` de referencia y el espacio tenga el estudio por años del conversor
  para esa área y periodo, EL SISTEMA creará en la copia las obras de ese estudio, cada una con sus altas y bajas, y
  dejará cada año en «PIT/Año NN» desde su caso de la carpeta del diagnóstico, con el flujo hecho por DIgSILENT. SI una
  obra no trae altas ni bajas, ENTONCES no construirá nada y lo dirá. Sin estudio, la copia será la red base sin las
  obras del periodo, y lo dirá. Motivo (2026-12-22): la demostración del PIT exige que las obras las decida el conversor;
  copiar del vigente su nombre y su fecha dejaba 55 variaciones vacías.
- RF-242: CUANDO se analice el `.pfd` base (el del periodo anterior), EL SISTEMA deducirá qué cargas suyas llevan cada
  barra del F-121 vigente con el F-100 del propio periodo de la base (basta que un caso identifique la carga por su P) y
  con lo que declare `pit.digsilent.cargas_f121` (código → cargas) o `barras_f121` (código → barra del modelo: las
  cargas conectadas a ella en el caso de origen) del perfil, que mandan. Una carga será de una sola barra; la barra sin
  carga quedará nombrada con su causa. Motivo (2026-12-23): los dos modelos del área de prueba nombran distinto todas
  las cargas, y con los nombres del vigente no se escribía ninguna demanda.
- RF-243: CUANDO la red del área se exporte de un proyecto con ese análisis, EL SISTEMA la tomará del caso de origen
  declarado, marcará la barra de cada carga del área con su código del F-121 (y su parte si se reparte) e incluirá como
  inyección las demás cargas del sistema y las máquinas de Q constante. La demanda del F-100 irá a la barra de su
  código antes que por SET y tensión. SI una carga del área no está una sola vez en el caso, ENTONCES lo dirá.
- RF-244: CUANDO se construya sobre el `.pfd` base, EL SISTEMA no quitará ninguna de sus obras ni copiará las del
  vigente: creará las del estudio por años con sus altas y bajas, sobre los casos del diagnóstico de esos años, copiados
  del caso de origen y con el F-121 vigente en las cargas de la base. Sin el análisis de RF-242 no construirá. Motivo
  (usuario, 2026-12-23): se trabaja en el modelo del periodo anterior con el F-100 vigente, y de ese formato salen las
  obras; el vigente queda para comparar.

- RF-245: CUANDO la red del área salga de un proyecto con todo el sistema, EL SISTEMA dejará en ella lo que se alcanza
  desde las barras del F-121 sin cruzar una barra de muy alta tensión (la menor de las MAT de `pit.niveles_tension_kv`),
  con sus barras de media tensión, y representará cada barra de la frontera como suministro con la tensión y el ángulo
  del flujo de DIgSILENT del caso; sin ese flujo lo dirá y no escribirá la red. El estudio avisará de que la frontera es
  la misma en todos los años. Motivo (2026-12-23): el sistema entero no convergía con el motor abierto (69 s por flujo) y
  el ámbito por tensión quitaba las barras donde va la demanda.

- RF-246: SI un año no converge con toda su demanda, ENTONCES EL SISTEMA buscará la mayor fracción con la que hay
  solución y tomará de ella las violaciones que la escalera tiene que resolver, diciendo la fracción; el año seguirá sin
  cumplir. Una candidata con algún caso que no converge no cumple. Motivo (2026-12-23): una SET al final de una línea
  larga dejaba el año sin solución y sin obra, y una candidata que no convergía se daba por buena.

- RF-247: EL SISTEMA armará una vez la red de cada estudio en el motor abierto y calculará cada caso (año, N-1, fracción
  de la demanda) sobre una copia, cambiando solo la demanda y lo que está fuera de servicio, con el mismo resultado que
  armándola entera. Motivo (2026-12-23): el 93 % de cada flujo era volver a armar la misma red (37 s en ocho casos del
  área de prueba; con la copia, 3,7 s y diferencia 0).

- RF-248: `pit.modulos_obra` admitirá por clase de obra un módulo o la lista de sus variantes, cada una con su tensión
  (`kv`), su potencia (`sn_mva`) y sus devanados (`devanados`), o su reactiva (`q_mvar`). EL SISTEMA tomará para cada
  equipo la de su tensión y devanados con la menor potencia que lo cubra; SI ninguna lo cubre, ENTONCES lo dirá y no
  planteará esa obra. Motivo (2026-12-23): con un módulo por clase, un transformador de 220 kV costaba como uno de 60.

- RF-249: SI ninguna obra suelta de la escalera deja en norma todos los años, ENTONCES EL SISTEMA armará conjuntos paso a
  paso: las obras del primer problema en el orden de la metodología (transformación, líneas, tensión), el diagnóstico
  otra vez con ellas, y así hasta cumplir o no tener con qué seguir. Habrá un conjunto que resuelva la baja tensión con
  compensación en las barras de carga y otro que refuerce las líneas que las alimentan; compiten por costo como las
  demás, y lo que quede sin resolver se dirá con su elemento. Motivo (2026-12-23): en el área de prueba los problemas
  pedían obras a la vez y ningún escalón por separado daba un flujo con solución.

- RF-250: MIENTRAS un año siga sin converger y la fracción de la demanda que sí tiene solución no deje nada fuera de
  norma, EL SISTEMA seguirá el conjunto por la barra de carga con menor tensión en esa fracción. Motivo (2026-12-23): en
  el último año del área de prueba, el conjunto con compensación se detenía con 13 obras y sin solución, porque ya no
  había ninguna violación que atender.

- RF-251: CUANDO un transformador del modelo tenga la toma automática con control de tensión, EL SISTEMA leerá de
  DIgSILENT el lado que regula, su barra si es remota y su banda, y el motor abierto moverá la toma en posiciones enteras
  hasta que esa barra entre en la banda o la toma llegue a su límite; si con las tomas de partida no hay solución, llegará
  a la demanda por pasos regulando en cada uno. El diagnóstico de la regulación partirá de la toma en que quedó. SI la
  toma automática no trae su banda o su barra no está en la red, ENTONCES quedará fija y se dirá. La impedancia del
  transformador es la de la toma exportada. Motivo (2026-12-23): 41 de los 45 transformadores del área de prueba salían
  con su toma fija en la neutra, y una SET al final de una línea larga pedía obras que su propio regulador evita.

- RF-252: EL SISTEMA extraerá de cada oficio e informe técnico del regulador las observaciones a una propuesta de PIT,
  con su documento, su página, la respuesta de la empresa, el análisis y la conclusión cuando el documento los trae.
  Motivo (2026-12-23, usuario): «un extracto y archivo unido de observaciones que hace Osinergmin de cada PIT ya
  entregado, desde su inicio».

- RF-253: EL SISTEMA contará las conclusiones que trae cada informe y las que extrajo, y escribirá los dos números en la
  lista de fuentes. Motivo: el primer corte, por numeración, perdía 51 de las 95 de un informe sin decirlo.

- RF-254: EL SISTEMA asignará a cada observación sus temas por reglas de palabras escritas en el propio libro; SI
  ninguna regla la reconoce, ENTONCES quedará «Sin clasificar».

- RF-255: EL SISTEMA dirá, por tema, a cuántas empresas se les observó en cada periodo, y por empresa, los temas
  observados en dos periodos o más. La misma empresa con otra razón social cuenta como una, por los alias de un fichero
  local, y el oficio cuyo informe ya trae la misma lista no se cuenta otra vez.

- RF-256: CUANDO un documento no se pueda leer o no se halle publicado, EL SISTEMA lo dejará en la lista de fuentes con
  su causa y seguirá con los demás.

- RF-257: EL SISTEMA leerá de cada F-100 los usuarios del F-116 (en los del primer PIT, el F-118 no coincidente) y las hojas de solicitudes con un cliente y un
  cronograma de años, con su libro, hoja y fila; el libro que declara otra área de demanda no se une. Motivo (2026-12-23, usuario): «unir todos los clientes libres,
  importantes, nuevos y existentes del formato 100 en un solo libro, en una sola columna, y en otras columnas los años».

- RF-258: EL SISTEMA unirá en una fila el mismo cliente de la misma barra entre documentos; los suministros que un mismo
  documento lista por separado se suman. SI un nombre se parece a varios, ENTONCES no los unirá y los listará aparte.

- RF-259: EL SISTEMA tomará cada año del plan más reciente cuyo F-116 lo cubre. SI ese plan ya no trae al cliente,
  ENTONCES su año quedará vacío. Motivo: un cliente mudado de barra saldría dos veces, en la vieja y en la nueva.

- Aclaración de RF-259 (2026-12-23): dentro de un plan, cada año de una barra sale de un solo documento, el último que
  trae esa barra; al que solo está en los anteriores se le dirá «propuesto, no recogido en el último F-100 de su plan».
  El último es el del titular principal y, entre los suyos, el guardado más tarde según el propio libro.
  Caso real: cada F-100 trae el área entera, y al sumar los de tres titulares el año 2025 daba 1 266 MW en vez de 779.

- RF-260: EL SISTEMA dirá si cada cliente es existente, existente con ampliación, nuevo, o si solo está en solicitudes,
  por su potencia en el año 0 del primer F-116 que lo trae; el agregado «Nuevos clientes» de una barra se dirá agregado.

- RF-261: EL SISTEMA escribirá lo que entra cada año como la diferencia entre años seguidos de un mismo documento; el
  salto entre dos planes no es un ingreso.

- RF-262: EL SISTEMA extraerá de las memorias e informes los grupos de alternativas excluyentes de un mismo problema, con
  su descripción, su costo y la elegida. Motivo (2026-12-23, usuario): «el listado de alternativas de cada periodo y sus
  modificatorias; eso debe ser insumo importante para el entrenamiento y las alternativas del PIT nuevo».

- RF-263: SI el documento no trae el costo o la elegida de un grupo, ENTONCES EL SISTEMA los dejará vacíos.

- RF-264: EL SISTEMA leerá de la descripción de cada alternativa sus tipos de obra, tensiones, potencias, longitudes y
  años.

- RF-265: EL SISTEMA escribirá los grupos con obra también en un `.jsonl`, uno por línea, y cuántas veces cada tipo de
  obra se planteó y se eligió. Un grupo es con obra si dos de sus alternativas la nombran con un dato o con su costo; el
  mismo grupo en dos versiones de una memoria cuenta una vez.

- RF-266: EL SISTEMA leerá la red de partida del estudio de una declaración local de obras ya aprobadas, cada una con su
  plan, su año, su titular y la página del documento que la prueba; SI le falta alguno, ENTONCES la rechazará
  nombrándola. Motivo (num. 5.7.2 de la Norma Tarifas): el estudio parte de lo existente más lo aprobado hasta abril
  del año de la fijación. Caso real (2026-12-23): el modelo del periodo anterior tenía 13 MVA en una SET donde el
  F-202 vigente declara 40.

- RF-267: EL SISTEMA completará la red con las obras que entran hasta el primer año del estudio y tratará las
  posteriores como vinculantes desde su año. SI una obra nombra un equipo que la red no tiene o que tiene repetido, o
  si al equipo nuevo le falta una barra o un parámetro, ENTONCES EL SISTEMA la dejará como hueco con su causa, sin
  detener a las demás.

- RF-268: DONDE la declaración diga a qué equipo del modelo se parece el nuevo, EL SISTEMA tomará de él sus parámetros
  y dirá de cuál. Con la misma potencia de alta conservará sus ohmios; con otra, su tensión de cortocircuito en %.

- RF-269: EL SISTEMA contrastará la potencia instalada en media tensión de cada SET de la red con la del F-202 en el
  primer año del estudio, y dirá si es igual, distinta o no se puede comparar.

- RF-270: EL SISTEMA guardará en el expediente las obras de la red de partida con su documento y el contraste, y llevará
  a los pendientes cada hueco y cada SET distinta.

- RF-271: MIENTRAS haya una red de partida declarada, EL SISTEMA no tomará por aprobado el F-300 que acompaña al F-100,
  salvo que el pedido lo nombre. Motivo: es el plan del mismo periodo que se estudia, el resultado que hay que justificar.
- RF-272: EL SISTEMA calculará las contingencias N-1 de un estado de la red repartidas entre procesos cuando la red tenga
  el tamaño que lo compensa, con el mismo resultado y el mismo orden que en serie, y diagnosticará una sola vez cada
  estado (red, demanda y año) del estudio por años. SI los procesos no arrancan, ENTONCES calculará en serie y lo dirá.
  (Por qué: el 23-12, en el área real, cada paso de la escalera tardaba cerca de un minuto y el estudio, más de una hora.)
- RF-273: CUANDO el operador cancele el estudio por años, EL SISTEMA lo atenderá entre contingencias, también dentro de la
  escalera, y entregará los años anteriores sin el que quedó a medias.
- RF-274: SI una barra queda sin tensión y tiene demanda, ENTONCES EL SISTEMA la contará como incumplimiento; sin demanda,
  la nombrará en el caso sin contarla.
- RF-275: DONDE el estudio declare su criterio de contingencia con documento y página, EL SISTEMA aplicará sus elementos,
  su cargabilidad y su desviación de tensión al N-1 del diagnóstico y de las alternativas, y lo citará; sin sustento lo
  rechazará. (Art. 12.3.1: la redundancia se exige salvo que se sustente de forma documentada; la falla de un
  transformador la cubre el procedimiento de reserva de la RCD 094-2022.)
- RF-276: CUANDO una contingencia deje demanda sin servicio o el flujo sin solución, EL SISTEMA propondrá la obra sobre el
  elemento que falló: otra terna para una línea y otro transformador para un transformador.
- RF-277: MIENTRAS el control de tomas del motor abierto mueva una sola toma por vuelta, EL SISTEMA moverá con ella, en el
  mismo sentido, las de los transformadores en paralelo con el suyo. (Por qué: con una sola, dos transformadores en
  paralelo acabaron en tomas distintas y la corriente que circulaba entre ellos se leía como sobrecarga.)
- RF-278: CUANDO varios transformadores en paralelo estén sobrecargados, EL SISTEMA propondrá en cada paso uno solo para el
  grupo, igual al de mayor potencia, y medirá otra vez.
- RF-279: SI un año del estudio no tiene porcentaje de COyM publicado todo el año, ENTONCES EL SISTEMA usará el cuadro
  vigente en la fecha de apertura del estudio con un aviso que nombra la norma, su vigencia y los años. (El art. 17.3 de
  la RCD 217-2013 pide el porcentaje por ubicación y tensión, no uno publicado por año futuro; el cuadro rige seis años
  y el valor presente mira diez. El 23-12 las obras que cumplían en siete años se descartaron por no tener costo.)
- RF-280: DONDE el perfil declare `pit.ubicacion`, EL SISTEMA la usará como ubicación del área deducida del F-100, sin
  valor por defecto.
- RF-281: CUANDO un conjunto de obras cumpla, EL SISTEMA retirará las obras sin las que el conjunto también cumple, con un
  aviso que las nombra. (Art. 5.9.3 de la RCD 217-2013: la alternativa es la de mínimo costo total.)
- RF-282: SI la sobrecarga de un transformador o de una línea queda dentro de su límite al multiplicarla por la tensión de
  su extremo fuera de norma en el mismo caso, ENTONCES EL SISTEMA resolverá antes la tensión, y propondrá la obra de
  capacidad solo cuando la tensión no tenga más obras. (Por qué: el 24-12 una SET cargada al 63 % de su placa salía al
  133 % porque su barra de 60 kV caía a 0,49 p.u., y la escalera proponía otro transformador.)
- RF-283: CUANDO una barra con baja tensión no reciba demanda, EL SISTEMA propondrá la compensación en las barras con
  demanda de los transformadores que cuelgan de ella. (Por qué: ninguna barra de 60 kV se podía compensar, porque la
  demanda está en la media tensión de su SET.)
- RF-284: EL SISTEMA contará, para exigir el N-1 de más de 30 MW, la demanda que atiende el enlace: la suma de los
  circuitos que unen las mismas subestaciones, con sus derivaciones. (Art. 12.3.1: «la transmisión que atienda una
  demanda superior a los 30 MW». El 24-12 una doble terna de 25,4 MW por circuito quedaba fuera.)
- RF-285: SI el caso base de un año no converge, ENTONCES EL SISTEMA avisará que su N-1 queda sin evaluar.
- RF-286: CUANDO una SET con sus SED ubicadas quede fuera de norma, EL SISTEMA planteará como alternativa una SET nueva en el
  punto que, con la existente fija, hace mínima la suma de la potencia de cada SED por su distancia a la SET más cercana.
- RF-287: EL SISTEMA alimentará la SET nueva desde la barra que hoy alimenta a la que se descarga, con la longitud de la recta
  por el desvío de la línea existente y el menor transformador que cubra la carga que toma en el peor año del estudio.
- RF-288: EL SISTEMA llevará a la SET nueva la parte de la demanda de sus SED en cada año, sin cambiar la demanda total.
- RF-289: EL SISTEMA costeará la SET nueva con sus líneas, su transformador, sus celdas y sus módulos comunes; SI falta el
  módulo de alguno, ENTONCES no la planteará y dirá cuál falta.
- RF-290: EL SISTEMA costeará cada transformador y cada terna que añada con sus celdas, y avisará de la que no tenga módulo.
- RF-291: EL SISTEMA aplicará a los bancos y a las celdas de media que no son de alimentador el COyM del nivel del lado
  primario de su SET, con un aviso que cite la nota (**) de la RCD 163-2021-OS/CD.
- RF-292: CUANDO una SET nueva pase a DIgSILENT, EL SISTEMA creará su carga y le dará en cada caso con la obra activa la parte
  de la demanda que toma, y nombrará las celdas como elementos de solo costo.
- RF-293: CUANDO la escalera pregunte solo si la red cumple sin una obra, EL SISTEMA parará el diagnóstico de esa red en su
  primera violación, y el estudio por años dirá el año que empieza. (24-12: en un área real, quitar las obras sobrantes repetía
  el N-1 entero de redes que ya fallaban en el caso base: 17 s por prueba en vez de 1,2 s.)
- RF-294: CUANDO el estudio por años compare obras, EL SISTEMA valorará sus pérdidas con los precios de la Barra de Referencia
  (art. 11.3), pasados a la moneda de la inversión con el tipo de cambio que la transcripción cita con su fecha y su fuente.
- RF-295: CUANDO la proyección no traiga energía, EL SISTEMA tomará la del F-119 del mismo libro en alta y media tensión, sin la
  muy alta, cuyos clientes no están en la demanda por SET del F-121.
- RF-296: CUANDO el operador no traiga alternativas, EL SISTEMA estudiará un plan de todos los años por cada estrategia (bancos,
  refuerzo de líneas y SET nueva), con sus obras heredadas de un año al siguiente. (24-12: en un área real los tres conjuntos
  de 2025 cumplían y ninguno se elegía, porque a la obra de 2025 se le pedía tener flujo hasta 2034 sin las posteriores.)
- RF-297: EL SISTEMA valorará cada plan al primer año con la inversión y el COyM de cada obra desde su año y las pérdidas de la
  red de cada año (art. 11.3), y nombrará lo que falte.
- RF-298: EL SISTEMA elegirá el plan de menor valor presente entre los que cumplen todos los años (art. 5.9.3); SI ninguno
  cumple, ENTONCES entregará el que menos deja fuera de norma, dicho como tal.
- RF-299: CUANDO haya una tensión fuera de norma, EL SISTEMA probará, antes de comprar una obra, a cerrar cada línea existente
  con un extremo abierto, y la cerrará sin inversión solo si quita problemas y no crea ninguno. (24-12: en un área real el plan
  ponía ocho bancos en una SET que tenía un enlace abierto de 11,5 km con la SET vecina.)
- RF-300: CUANDO un plan añada más de un transformador entre las mismas barras, EL SISTEMA probará una sola unidad de cada
  tamaño del catálogo hasta el que cubre la suma, sola o con un banco del plan adelantado, con la regla de RF-302. (24-12: en un área real una SET recibía 8,75 MVA en
  2025 y otros 8,75 en 2028.)
- RF-301: SI al mover las tomas automáticas el flujo deja de converger, ENTONCES EL SISTEMA volverá a la última solución
  hallada, sin calcular desde cero. (24-12: en un área real, un banco en una rama dejaba otra a 0,56 p.u.; era la solución de
  tensión baja del flujo, no su tensión.)
- RF-302: CUANDO un plan esté completo, EL SISTEMA probará a quitar, aplazar o adelantar cada equipo suyo, y aceptará el
  cambio solo si todos los años siguen en norma y baja el valor presente del plan (art. 5.9.3). (24-12: en un área real se
  ampliaba en 2026 un transformador de 220 kV al 101,9 % y se compraba en 2028 la línea que lo hacía innecesario; elegir la
  obra más barata de cada año dejaba 2028 sin solución.)
- RF-303: SI a un cambio de RF-302 solo le falta tensión en un año, y no más de 0,02 p.u., ENTONCES EL SISTEMA probará en ese año
  otro escalón de la consigna o de la toma del transformador que alimenta la barra, sin inversión, y después un banco; el remedio
  queda en el plan como obra o maniobra de ese año. (24-12: en un área real una sola unidad de 15 MVA ahorraba medio millón y la
  descartaba una barra a 1,051 p.u. con límite 1,05.)
- RF-304: CUANDO la escalera retire de un año una obra que sobra, EL SISTEMA la guardará y, con el plan completo, la probará en
  lugar de cada obra comprada, con la regla de RF-302. (24-12: en un área real sobraba en 2025 una línea que, puesta en 2026,
  evitaba ampliar un transformador de 220 kV y comprar otra línea y un banco.)
- RF-308: DONDE el área declare su plan vigente, EL SISTEMA armará en la red del estudio las obras de sus F-301, F-302 y F-305,
  cada una desde su año, y nombrará la que no pueda conectar en vez de suponerla.
- RF-309: EL SISTEMA estudiará el plan vigente con la demanda, los años, el N-1, las pérdidas y los costos de las alternativas, y
  lo mostrará junto a ellas como referencia, sin elegirlo. (26-12: comparar los montos de dos planes con costos de fechas
  distintas los hacía parecer iguales.)
- RF-310: SI el plan vigente no se arma entero, ENTONCES EL SISTEMA dirá que su valor presente no es comparable.
- RF-311: EL SISTEMA tomará lo que los formatos dicen solo en texto (carga que se traslada, transformador que rota o sale,
  conexión de una SET) de una declaración del área con su documento y su página.
- RF-312: EL SISTEMA dejará aparte del valor presente del plan vigente los transformadores de reserva, con su inversión, porque
  las alternativas no los llevan.
- RF-313: EL SISTEMA calculará la potencia no servida de cada transformador del área, en cada año del horizonte del registro, con
  dos flujos sobre la red del plan elegido, con él y sin él (art. 5.4 de la RCD 094-2022); SI sin él el flujo no converge, usará
  el balance de carga de sus barras y lo dirá.
- RF-314: EL SISTEMA calculará la energía que evita una reserva con la tasa de falla grave, las horas de reposición y de
  instalación y el costo de racionamiento que el área declara con su documento y su página, con el factor de carga de cada SET
  que el área declare (sin él, el del área) y con el tiempo en que la reserva ya está ocupada por otra falla del mismo grupo.
- RF-315: EL SISTEMA asignará a cada reserva los transformadores de sus mismos niveles de tensión y de igual o menor capacidad
  (art. 6.3), y descontará lo que ya cubren las reservas existentes declaradas.
- RF-316: EL SISTEMA añadirá reservas de una en una mientras superen el beneficio/costo del registro con los dos extremos de la
  tasa de falla; la que solo conviene con uno se nombra y no se elige.
- RF-317: DONDE el área declare la energía evitada de sus candidatos, EL SISTEMA usará la declarada en vez de calcularla.
- RF-319: CUANDO EL SISTEMA compare un enlace cerrado sobre un plan que lo dejaba abierto, completará con la escalera los años
  que dejen de cumplir y mejorará el plan resultante; y si el plan sin cerrar gana al que cerraba, lo cerrará en él y volverá a
  comparar. (26-12: en un área real el plan elegido perdía menos con el enlace cerrado e incumplía desde el cuarto año, y solo se
  había comparado con otro plan de obras distintas cuya búsqueda paró en su tope.)
- RF-320: SI mover una toma o aumentar la demanda lleva una barra de una tensión sana a la solución de tensión baja, ENTONCES EL
  SISTEMA volverá a la solución anterior y avanzará en pasos menores, y solo dirá que un año no converge cuando ni el paso menor
  tenga solución. (26-12: en un área real una barra pasaba de 0,89 a 0,47 p.u. con un 1 % más de demanda y dos años salían sin
  solución; los siete la tienen.)
- RF-321: CUANDO una SET del plan vigente nazca de un transformador que rota, EL SISTEMA tomará de su barra de mayor tensión el
  nivel de sus celdas y de sus obras comunes en el cuadro del COyM.
- RF-322: SI el plan vigente deja algún año fuera de norma, ENTONCES EL SISTEMA lo estudiará además completado con la estrategia del
  plan elegido, sin quitar, aplazar ni cambiar ninguna de sus obras, y comparará el valor presente de los dos planes que cumplen.
- RF-323: CUANDO el estudio por años compare planes completos y el operador no dé alternativas, EL SISTEMA emitirá la comparación, el
  programa de inversiones y los formatos de obras del expediente desde esos planes, con cada obra en su año y el plan vigente fuera
  de la comparación. (26-12: un expediente real con cuatro planes comparados y uno elegido salía de diagnóstico, «sin
  alternativas».)
- RF-324: SI nadie da la organización por volúmenes, ENTONCES EL SISTEMA la propondrá: los textos en Word y los PDF, impresos y
  foliados por volumen (num. 5.5), y los demás archivos en medio electrónico, sin folio (num. 5.6).
- RF-325: EL SISTEMA dibujará el F-212 de cada año con la red de ese año, incluidas las obras ya aprobadas que entran después del
  año base. (26-12: en un área real el año 10 se dibujaba sin ellas, con un flujo que no era el del estudio.)
- RF-326: SI el flujo no arranca a media carga con toda la compensación puesta, ENTONCES EL SISTEMA repetirá el camino llevando la
  compensación con la carga, antes de decir que la red no converge. (26-12: en un área real un tercer banco dejaba el año «sin
  converger» y la escalera lo descartaba; con él, el año cumplía entero.)
- RF-327: CUANDO el F-212 pida años posteriores a los del plan, EL SISTEMA buscará con la misma escalera, en estado normal, las obras
  indicativas de esos años, y las dibujará sin sumarlas al plan ni a su valor presente. (26-12: el año 30 se dibujaba con la red
  del año 10 y salía «no converge».)
- RF-328: DONDE la demanda del estudio salga de un F-100 publicado y el área no declare otras entradas, EL SISTEMA pondrá ese libro, sin
  cambios, como el libro de demanda del expediente, y tomará de él las hojas por SET. (26-12: el expediente salía con los formatos
  F-101 a F-124 vacíos teniendo el F-100 lleno.)
- RF-329: CUANDO falte el mismo dato en varios equipos, EL SISTEMA lo dirá una vez, con la lista de los equipos. (26-12: más de
  doscientos avisos de un expediente eran cinco causas.)
- RF-330: CUANDO se construya el F-100 en el espacio y ninguna fuente traiga una celda de entrada, EL SISTEMA conservará el valor
  que la plantilla ya publica para ese mismo año y esa misma serie, y contará por hoja cuántas celdas conserva. (26-12: al correr
  los años se borraba la historia de ventas ya publicada.)
- RF-331: DONDE los años de una hoja se repitan por bloques, EL SISTEMA casará cada fila con la fuente por su año y por el sistema
  de su bloque; SI más de una fila de la fuente vale, ENTONCES la dejará como hueco.
- RF-332: DONDE el libro de cargas nuevas dé etapas o año de ingreso, EL SISTEMA repartirá cada carga por año con su cronograma en
  lugar de la rampa común del formato, y anotará las fórmulas que cambia: es la única excepción a RF-214.
- RF-333: SI hay más cargas nuevas que filas de demandas incorporadas, ENTONCES EL SISTEMA usará las filas de reserva del formato y,
  si aún no caben, juntará las menores de una misma barra; nombrará las que junte y las que no quepan.
- RF-334: EL SISTEMA escribirá cada usuario del F-113 con el código de barra, el sistema y la SET con que las demás hojas suman.
  (26-12: con otro texto, el usuario se veía en su hoja y no llegaba al total.)
- RF-335: CUANDO el libro de cargas nuevas no traiga una demanda incorporada que la plantilla publicaba, EL SISTEMA la
  nombrará, por confirmar.
- RF-336: CUANDO la empresa declare sus ventas por departamento, su facturación y el IPC de cada ciudad, EL SISTEMA calculará el PBI, la
  población y la tarifa real del F-104 con los libros del INEI, ponderando cada año con las ventas de ese mismo año. (27-12: así salen
  iguales a un F-100 publicado; con los pesos de otro año, no.)
- RF-337: SI falta un dato de un año, ENTONCES EL SISTEMA dejará vacía esa variable en ese año y dirá qué dato falta.
- RF-338: EL SISTEMA dejará el resultado en un libro que entra como la fuente de exógenas del F-100, con el cálculo por departamento, la
  dirección y la huella de cada libro del INEI y qué cifras son preliminares.
- RF-339: DONDE los años de una hoja sean fórmulas («=A9+1»), EL SISTEMA casará sus filas por ese año. (27-12: las tomaba por filas sin
  año y escribía la fuente en orden.)
- RF-340: EL SISTEMA no correrá el año de una moneda o de un índice («S/. de 2007», «base 2009») al pasar de periodo.
- RF-341: SI la estructura no ubica la barra de un alimentador, ENTONCES EL SISTEMA usará la que declare el operador o la que el
  F-100 publicado da a la misma carga, con sus factores si son del mismo año base. (27-12: 20 de 113 cargas nuevas no llegaban a los
  totales porque su SET se llama distinto en el formato.)
- RF-342: EL SISTEMA dirá cuántas cargas nuevas, y con cuánta potencia, no suman en los totales por no tener barra.
- RF-343: SI ni la estructura ni una carga publicada ubican un alimentador, ENTONCES EL SISTEMA tomará la barra del formato cuya SET
  se llama como la suya, la que da nombre a su sistema o la única de su sistema, siempre a su tensión.
- RF-344: SI la barra no está en el formato, ENTONCES EL SISTEMA la dará por nueva, con su código y con los factores medios de las
  barras medidas de su SET, de su sistema o del área, y lo dirá. (27-12, el usuario: «lo que no está, es nuevo».)
- RF-345: EL SISTEMA añadirá una fila por barra nueva en todas las hojas por barra, con sus fórmulas, sin cambiar ningún otro total.
- RF-346: EL SISTEMA tratará como dato una cuenta escrita a mano sin referencias («=2.14*0»), y comprobará que la potencia de cada
  carga nueva llega al total de su barra; SI no llega, lo dirá con su nombre. (27-12: tres cargas quedaban en cero sin aviso.)
- RF-347: SI a la barra de una carga nueva, aunque esté en el formato, le falta un factor, ENTONCES EL SISTEMA usará el medio de
  las barras medidas de su SET, de su sistema o del área, y lo dirá.
- RF-348: CUANDO el estudio del plan tenga una alternativa elegida, EL SISTEMA llenará F-301 a F-306 y F-401 con sus elementos,
  su año, su módulo, su costo y su COyM. (27-12: los exige el 5.7.6 y el expediente los entregaba como plantilla vacía.)
- RF-349: EL SISTEMA dará los componentes del costo en moneda nacional, extranjera, aluminio y cobre del libro oficial de módulos,
  solo si suman el costo del módulo.
- RF-350: EL SISTEMA dará a cada elemento el nivel y la parte del sistema de la tensión nominal de sus barras, no la de su placa, y
  contará dos devanados del mismo nivel como uno.
- RF-351: DONDE los formatos sean del estudio del plan, EL SISTEMA presentará F-306 y F-401 por año del plan, y su acumulado será la
  suma de los elementos.
- RF-352: SI un formato exigido sale en blanco, ENTONCES EL SISTEMA lo dirá como pendiente y dejará el expediente «incompleto».
- RF-353: DONDE una hoja del libro de módulos traiga el costo de la línea por kilómetro sin IGV, EL SISTEMA valorará con él y no con su
  «TOTAL GENERAL», que es un subtotal. (27-12: las líneas salían un 16 % por debajo de lo que suman sus propios componentes, con
  los que valora un plan aprobado.)
- RF-354: CUANDO el estudio del plan tenga una alternativa elegida y la demanda no coincidente por barra (F-120), EL SISTEMA
  llenará el F-202 con la red y las obras ya aprobadas, y el F-203 con ellas y las obras del plan. (28-12: salían en blanco.)
- RF-355: EL SISTEMA dará a cada devanado de media tensión la demanda de su propia barra, repartida por potencia entre los
  devanados que la alimentan; dos barras con su acoplamiento cerrado son una.
- RF-356: EL SISTEMA contará cada transformador, en la potencia instalada y en el reparto, solo los años en que está en servicio.
- RF-357: EL SISTEMA dará al primario la suma de sus secundarios de media tensión; SI un secundario es de alta tensión, ENTONCES
  dejará vacía la demanda de los dos con su motivo, porque el F-120 no trae la que pasa a la red de alta.
- RF-358: SI una barra del F-120 no pasa por un devanado de media tensión de la red, ENTONCES EL SISTEMA la nombrará en los avisos
  del formato.
- RF-359: EL SISTEMA dejará fuera de las SET los transformadores elevadores de una central y los de media a media tensión, y lo dirá.
- RF-360: DONDE el área declare los alimentadores de cada SET y tensión con su capacidad, EL SISTEMA llenará el F-204; sin ellos, lo
  dirá como pendiente.
- RF-361: SI con las obras del plan un transformador pasa del factor de utilización máximo con la demanda no coincidente (11.5,
  12.1.6), ENTONCES EL SISTEMA lo dirá como pendiente, con su SET y sus años. (28-12: el flujo lleva la coincidente, y en un área
  real el plan que «cumplía» dejaba varios transformadores pasados de su potencia.)
- RF-362: DONDE la red o el plan trasladen carga de una barra a otra, EL SISTEMA la descontará de la primera y la sumará a la segunda
  desde su año en el F-203, con el mismo criterio que el flujo, y lo dirá en los comentarios.
- RF-363: DONDE el área tenga su demanda no coincidente por barra (F-120), EL SISTEMA contará como incumplimiento, en el diagnóstico, la
  escalera, la búsqueda de planes y la evaluación de cada alternativa, el transformador que pase con ella del factor de
  utilización máximo (11.5, 12.1.6).
- RF-364: CUANDO termine de escribir un libro con Excel, aunque falle, EL SISTEMA soltará el Excel que abrió, sin dejar su proceso
  en marcha y sin tocar uno que ya estuviera abierto. (28-12: tras armar un expediente quedaban dos, sin ventana.)
- RF-318: DONDE la red tenga líneas con un extremo abierto, EL SISTEMA comparará por valor presente el plan elegido con esos
  enlaces cerrados y sin cerrar, cada uno como plan completo. (26-12: en un área real el plan cerraba un enlace porque quitaba una
  baja tensión, y nadie había medido qué costaba dejarlo abierto.)
- RF-307: SI la mejora de RF-302 lleva dos estrategias a las mismas obras, ENTONCES EL SISTEMA comparará la segunda con su
  plan sin mejorar, y lo dirá.
- RF-306: CUANDO un plan esté completo, EL SISTEMA decidirá a la vez qué equipos suyos o retirados por la escalera entran, de
  qué tamaño y en qué año, por el menor valor presente con pérdidas, y aceptará el resultado solo si todos los años están
  comprobados en la red y baja el valor presente real. (25-12: en un área real el plan un 4 % más barato estaba a cinco
  cambios a la vez, y los dos primeros, solos, encarecían el plan.)
- RF-305: EL SISTEMA medirá la demanda que atiende un elemento, para los 30 MW del art. 12.3.1, en el extremo que entrega, sin las
  pérdidas del propio elemento. (25-12: en un área real una línea entregaba 27,7 MW y se le exigía el N-1 por los 30,004 MW
  de su salida; el año entero quedaba fuera de norma por añadir un banco.)

## Todas las hojas del expediente vigente y el diagnóstico que espera al F-121 (orden del usuario del 2026-12-09, RF-190 a RF-205)

Orden: «haz los spec e implementa sin dejar nada pendiente ni abierto». La matriz `config/pit_entregables.json` (RF-175)
tenía 6 piezas «no» y 11 «parcial» frente a las hojas del expediente vigente del área de prueba. Cada una sale ahora
de los datos que el conversor ya tiene (la demanda regulatoria, la cadena del F-100, la comparación de alternativas, la
tabla de módulos y la biblioteca de reglas) en `adaptadores/pit/hojas_vigente.py`, con un libro por grupo en
`hojas_vigente/` del expediente. Lo que no tiene dato no se inventa: queda como hueco de la hoja, con su causa.

- RF-190: EL SISTEMA dará la hoja «Registros» del F-100 con la potencia activa y reactiva de cada devanado de cada SET en
  los instantes comunes de sus registros, y nombrará los devanados sin registro.
- RF-191: EL SISTEMA dará la hoja «Tasas» del F-100 con las pérdidas equivalentes por nivel (AT, MT, BT) y las ventas de
  la cadena del F-108 por sistema y año.
- RF-192: EL SISTEMA dará las variantes por SET del F-110, F-116 y F-120 (una fila por SET, barra y devanado con su
  serie por año) y la variante «SER» del F-120 limitada a las SET del sistema a remunerar.
- RF-193: EL SISTEMA dará una hoja de factibilidades por titular con las demandas nuevas aceptadas del área.
- RF-194: EL SISTEMA dará una hoja por alternativa del F-205 («Alt1», «Alt2»…) con su inversión por año, su COyM, sus
  pérdidas y su valor presente desglosado.
- RF-195: EL SISTEMA dará la «Eval. de Mínimo Costo» del F-300 con el valor presente de cada alternativa y la elegida.
- RF-196: EL SISTEMA dará el cuadro «COYM» del F-300 con el porcentaje de la regla vigente `pit.coym_pct` y su cita.
- RF-197: EL SISTEMA dará el «RESUMEN MODULOS» del F-300 desde la tabla de módulos vigente, con su resolución, moneda y
  año.
- RF-198: EL SISTEMA copiará del libro de la tabla de módulos las hojas de indirectos, «Parametros OC» y las de cada
  código de módulo, con la huella del libro de origen.
- RF-199: EL SISTEMA dará la hoja «TRANSFORMADORES» de la plantilla de carga de datos de la reserva con la demanda de
  cada SET por año y su factor de carga.
- RF-200: EL SISTEMA escribirá un libro por grupo (F-100, F-200, F-205, F-300, plantilla) de forma atómica, con nombres de
  hoja válidos y sin repetir, y rechazará un grupo que no conoce.
- RF-201: CUANDO se arma el expediente, EL SISTEMA dejará esas hojas en el expediente, sus libros en las salidas y lo
  que falte en los pendientes.
- RF-202: EL SISTEMA llenará el F-123 con el mapeo de `config/pit_mapeo_formatos.json`, comprobando cada rótulo de la
  cabecera contra la plantilla oficial antes de escribir.
- RF-203: EL SISTEMA no tendrá en la matriz de entregables ninguna pieza «parcial» ni «no»; cada hoja del expediente
  vigente con su generador.
- RF-204: MIENTRAS el F-100 del espacio no traiga el F-121 con demanda por barra, EL SISTEMA marcará el diagnóstico
  (caso 20xx_D) «en espera» con el motivo, y el análisis y la construcción del `.pfd` responderán 422 con ese motivo sin
  encolar nada en DIgSILENT.
- RF-205: EL SISTEMA describirá en el manual del operador el flujo del PIT de punta a punta: el F-100 desde sus entradas,
  el `.pfd` vigente en una copia en la carpeta del PIT, el diagnóstico que espera al F-121, las alternativas (escalera del
  oráculo con tres o más, MADRL y diferimiento), las variaciones por periodo, año y obra, el 20xx_P confirmado en
  DIgSILENT y las salidas (F-200, F-300, el `.pfd` exportado y la comparación).
- RF-206 a RF-209: no se usan: el bloque del F-100 (RF-210 a RF-237) se numeró antes de que este bloque llegara a
  RF-205, y se juntaron el mismo día (2026-12-09).

## Requisitos no funcionales
- Universal: cualquier área de demanda y titular. Las pruebas usan al menos dos perfiles sintéticos.
- Determinismo: el mismo caso, con la misma norma y los mismos costos, da el mismo expediente.
- El diagnóstico de varios años es un trabajo en cola, cancelable (P7).

## Casos límite
- Un área con un solo titular y otra con varios.
- Una modificatoria publicada después de iniciar el expediente.
- Un elemento compartido entre dos áreas.
- Un año sin demanda proyectada.

## Fuera de alcance
- Fijar tarifas o peajes: los fija Osinergmin. El estudio que los propone el titular (5.10, RF-90 a RF-109) sí está
  dentro.
- La dinámica RMS y los transitorios EMT.
- Presentar el expediente al regulador: la presentación la hace la empresa.
- Declarar el expediente «aprobado por Osinergmin».

## Criterios de finalización
Cada RF citado por una prueba (`grep "107:RF-"`). Se reproduce un cuadro de un PIT publicado, autorizado por la
empresa, fila por fila, con sus diferencias explicadas. Un revisor independiente coteja una muestra de celdas.

## Decisiones (2026-11-14)
Tomadas por delegación del usuario (`D:/csg/G0_PLAN_MAESTRO/G1_DECISIONES_RECOMENDADAS.md`, punto 3):
- Primer caso real: el área de demanda de la primera empresa de prueba (sus datos, solo en su perfil local). El número de área y el titular van en su perfil, nunca en el
  código (P13); es un caso de prueba, no el diseño.
- Motor: el abierto (pandapower) por defecto y DIgSILENT si hay licencia, con la misma matriz de capacidades. Lo que un
  motor no puede calcular se dice, y cada resultado nombra el motor que lo dio. El PIT usa el modelo de transmisión del
  área, no el de MT.
- Ampliación del 2026-11-14 (veredicto de 7e, `VEREDICTO_INVENTARIO_OSINERGMIN_7e.md`, con su corrección de las
  20:20): de los RF propuestos en el inventario de entregables de Osinergmin, el 13 (formatos) y el 19 (absolución) se
  absorben como aclaraciones de RF-9 y RF-10; el 14, el 15, el 16 (unifilar, que sale de la espera por decisión de e6),
  el 17, el 18 y el 20 entran, en ese orden, como RF-13 a RF-18. La numeración vigente no cambia.
- RCD 199-2026: entra en el registro normativo como no verificada y sin reglas hasta que se pueda leer y transcribir
  (tarea T3 de `tasks.md`); mientras tanto no se usa como obligatoria (RF-8).
