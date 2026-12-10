# Spec 111 — Editor eléctrico sobre el plano GIS, con los resultados en el mismo trazo

Estado: cumplida (2026-12-09: T37 y T38 en el navegador, con el unifilar por fases de una red real) · antes aprobada (2026-12-07: RF-35 a RF-39, el unifilar con React Flow y ELK y sus fases; T36 a T38) · antes cumplida (2026-12-05: RF-33 y RF-34, T34 y T35) · antes cumplida (2026-11-22: T18 en DIgSILENT) · Fecha: 2026-11-14 · Origen: Plan Maestro v1.6, BP-32, BP-10 y BP-11, y orden del usuario del
2026-11-14: «haz nuevos spec». G0: `D:/csg/G0_PLAN_MAESTRO/G0_UX_RUTAS_Y_WIREFRAMES.md` y `B/B_FILAS_BP.md`.

## Contexto y objetivo
El conversor conserva los vértices GPS reales de cada línea (010). La web, en cambio, solo muestra los resultados en
tablas, y el mapa coloreado solo existe como imagen en el informe (017:RF-124). No hay ningún editor de topología ni de
equipos (G0: BP-10, BP-11 y BP-32). El operador quiere ver y operar la red sobre el plano real:
- ver la red;
- seleccionar un equipo por su código;
- proponer una maniobra o una obra;
- correr el estudio;
- ver la tensión, la corriente y la cargabilidad sobre la misma polilínea.

Todo esto sin tocar nunca el caso base ni la geometría de la fuente.

## Usuarios / actores
- El ingeniero de redes y el operador, en la web.
- El revisor, que compara dos casos.

## Historias de usuario
- H1: Como ingeniero, quiero ver el alimentador sobre su trazo real, seleccionar un tramo o una SED y ver sus datos de
  origen, lo que se dedujo y su estado.
- H2: Como operador, quiero abrir o cerrar un seccionador o proponer un tramo nuevo como variación, correr el flujo y
  ver los resultados pintados sobre el mismo trazo.
- H3: Como revisor, quiero comparar dos casos sobre el mismo plano.

## Requisitos funcionales (EARS)
- RF-1: EL SISTEMA mostrará en la web cada alimentador sobre la secuencia de vértices de su fuente, sin simplificar
  la geometría que se calcula. Un nivel de detalle solo gráfico se permite, y es reversible.
- RF-2: EL SISTEMA identificará cada elemento con el mismo código en el plano, la tabla, el inspector y los
  resultados.
- RF-3: CUANDO el operador seleccione un elemento, EL SISTEMA mostrará su dato original, lo que se dedujo y por qué,
  y su estado de calidad.
- RF-4: CUANDO el operador cambie el estado de un interruptor o de un seccionador, EL SISTEMA lo guardará como
  variación del escenario y nunca en el caso base.
- RF-5: CUANDO el operador trace un tramo nuevo, EL SISTEMA guardará sus vértices tal como los dibujó, como variación,
  con la longitud GIS y la longitud eléctrica por separado.
- RF-6: SI dos tramos se cruzan en el plano sin un nodo ni un equipo que los una, ENTONCES EL SISTEMA no los
  conectará.
- RF-7: CUANDO el operador ajuste un extremo a un nodo cercano, EL SISTEMA lo mostrará como propuesta, con la
  distancia de desplazamiento, y solo lo aplicará con su confirmación.
- RF-8: CUANDO el operador inserte un equipo, EL SISTEMA validará su tensión, sus fases y su conexión antes de
  aceptarlo, y dirá qué falta.
- RF-9: EL SISTEMA permitirá deshacer y rehacer las ediciones de una variación que aún no se ha confirmado.
- RF-10: CUANDO termine un estudio, EL SISTEMA pintará sobre las mismas polilíneas la tensión por barra, la corriente
  y la cargabilidad por tramo, y el estado de cada equipo, con su leyenda, sus unidades, su umbral y el caso.
- RF-11: EL SISTEMA solo pintará una magnitud que el motor haya calculado para ese caso y esa revisión de la red.
- RF-12: CUANDO el operador elija dos casos, EL SISTEMA mostrará sus diferencias sobre el mismo plano.
- RF-13: EL SISTEMA no comunicará un incumplimiento solo con color: también lo hará con texto, icono, valor y umbral.
- RF-14: EL SISTEMA permitirá todas las acciones del editor con el teclado, con una alternativa a arrastrar.
- RF-15: EL SISTEMA aplicará las ediciones a través de la API, que valida y versiona cada cambio. El navegador no
  calcula ninguna regla eléctrica.
- RF-16: EL SISTEMA no eliminará ninguna vista ni acción actual de la web: el editor se añade.
- RF-17: CUANDO el operador corra el estudio de una variación, EL SISTEMA lo correrá en DIgSILENT si hay licencia y el
  proyecto está vinculado a la red cargada, y con el motor abierto si no.
- RF-18: EL SISTEMA dirá, en la leyenda y junto a cada resultado pintado, qué motor lo calculó.
- RF-19: SI los dos casos comparados se calcularon con motores distintos, ENTONCES EL SISTEMA lo dirá junto a la
  diferencia.
- RF-20: CUANDO el operador seleccione un elemento en el plano, en una tabla de resultados o en el inspector, EL SISTEMA
  lo seleccionará en las otras vistas abiertas, con el mismo código (RF-2), y encuadrará el plano en él con un zoom que
  lo deja visible entero; la selección se puede quitar con el teclado (RF-14). (Plan Maestro v1.6, BP-20: «workspace de ingeniería, zoom, selección enlazada, informe explicable, accesibilidad y e2e por rol»; orden del usuario del 17-11.)
- RF-21: CUANDO el operador abra un hallazgo del informe o de una tabla (una barra fuera de su banda, un tramo
  sobrecargado, una obra propuesta), EL SISTEMA lo llevará al elemento en el plano y mostrará en el inspector el valor,
  el umbral, la norma que lo fija (de la biblioteca normativa, 107:RF-21) y el caso y el motor que lo calcularon (RF-18).
- RF-22: EL SISTEMA mantendrá el espacio de trabajo de ingeniería como una sola pantalla con el plano, la tabla de
  resultados y el inspector a la vez, redimensionables y recordados por espacio, sin quitar ninguna vista actual (RF-16).
- RF-23: (Plan Maestro §7.5, «Unifilar») EL SISTEMA ofrecerá, junto al plano, un diagrama unifilar automático del
  alimentador o de la red elegida, sincronizado con el plano, la tabla y el inspector (el mismo código, 111:RF-2): un
  esquema que no cambia las geometrías físicas ni las impedancias, y que pinta los mismos resultados del estudio
  (111:RF-10, RF-11). Elegir un elemento en uno lo elige en el otro.
- RF-24: (orden del usuario del 19-11: «debería poder seleccionar uno o más alimentadores a la vez para ver los puntos
  de transferencia con diferentes colores de layers») EL SISTEMA dejará ver en el plano, junto al alimentador principal
  (el de la variación y el unifilar), los alimentadores que el operador añada, cada uno con su color (en claro y en
  oscuro) y su capa encendible, con una leyenda que dice qué color es cada uno; con uno solo, el color de siempre.
- RF-25: CUANDO el plano tenga dos o más alimentadores, EL SISTEMA marcará sus puntos de transferencia: las barras de
  frontera que la fuente nombra igual en los alimentadores que se tocan en ellas (en un trecho común, sus bordes), con
  las maniobras de la fuente en esa barra y su estado. Una vista combinada (``A_B``) no se cruza con sus partes. Cada
  punto se lista en la pestaña y lleva a su barra en todas las vistas (RF-20). Ningún punto ni maniobra se inventa.
- RF-26: (orden del usuario del 19-11: «debería verse la opción de activar las etiquetas de potencia instalada de SED,
  código de SED y sección de cables en los tramos») EL SISTEMA ofrecerá en el selector de capas tres etiquetas que se
  encienden por separado: el código de la SED, su potencia instalada (kVA) y la sección del conductor de cada tramo
  (mm², del código del catálogo; si no se deduce, ninguna). Empiezan apagadas y, por debajo del zoom en que se
  taparían, no se dibujan y se dice que hay que acercarse.
- RF-27: (orden del usuario del 19-11, «corregir este error»: el fondo de calles salía como «403 Access blocked») EL
  SISTEMA pedirá cada tesela del fondo con el origen de la web como «Referer» (nunca la ruta ni sus parámetros), como
  pide la política de uso de las teselas de OpenStreetMap, aunque el resto de la web siga sin «Referer».
- Enmienda de RF-27 (26-11): una página aislada («sandbox allow-scripts») no manda «Referer» aunque la tesela lo pida
  (comprobado en un Chromium real), y OpenStreetMap seguía devolviendo «403 Access blocked» en el plano. Las calles las
  sirve la propia web en `/teselas/calles/{z}/{x}/{y}.png`: las pide a OpenStreetMap con el User-Agent del programa, las
  guarda 7 días, solo acepta teselas numeradas en rango, va sin sesión (la página aislada no lleva la cookie) y con la
  salida de teselas apagada no pide nada; la página las toma de `'self'`.
- RF-28: (revisión de motores del 19-11, hallazgo 8; amplía RF-17 y 081:RF-17) SI el flujo de una variación no
  converge, con el motor abierto o con DIgSILENT, ENTONCES EL SISTEMA terminará el estudio con el estado «no converge» y
  el motivo que dio el motor, y guardará el resultado igual; la web lo enseña junto al plano.
- RF-29: (revisión de motores del 19-11, hallazgo 7; amplía RF-17, RF-18) EL SISTEMA dejará al operador elegir el motor
  de cada estudio del plano (el abierto, DIgSILENT o la elección de siempre, que queda por defecto); pedir DIgSILENT
  cuando no se puede usar será un error con su motivo antes de encolar, nunca un cambio de motor callado. «DIgSILENT
  disponible» es una instalación con su API y el Python que pide, no solo un intérprete, y el motivo no lo llama
  licencia.
- RF-30: (MEJ36, medición de escala de la 112 del 21-11: el plano de la red unida con 200 alimentadores tardaba 49,7 s
  de mediana y 52,9 s de p95, muy por encima del presupuesto de 12 s; casi todo era el servidor, que corría el flujo del
  oráculo en cada alimentador cada vez que alguien miraba el plano) CUANDO el operador mire el plano (su vista o su
  página), EL SISTEMA construirá cada alimentador con las reglas del proyecto salvo la corrección del oráculo, que solo
  cambia la demanda de las cargas y que la vista del plano no lee: la vista y su revisión serán las mismas que con el
  modelo completo, que sigue siendo el que validan las ediciones y los estudios. La página llevará de cada vista solo lo
  que su guion dibuja; la tabla, el inspector y el unifilar siguen leyendo la vista entera de la API. Nada de lo que se
  ve en el plano se quita. Con la red de escala (`spec_de_escala`), el plano de 200 alimentadores se dibuja en
  navegador real en ≤ 12 s de p95, sin empeorar el de 10 ni el de 50.
- RF-31: (111 T18 del 22-11: tras recargar la fuente, el plano decía «el proyecto de DIgSILENT no está vinculado a la
  red cargada» y estudiar en DIgSILENT respondía 422, con el proyecto recién importado de esos mismos ficheros) CUANDO el
  plano decida si el proyecto está vinculado a la red que se ve (RF-17), EL SISTEMA lo dará por vinculado si su vínculo
  es de la ejecución de la fuente activa o si su huella de la fuente es la de la red cargada: cada «Cargar y listar
  alimentadores» crea una ejecución nueva aunque los ficheros no cambien. Con otra huella, o sin huella, no.

- RF-32: (111 T18 del 22-11: un alimentador de prueba, convertido desde VNR-GIS con su geografía, salía «Convierta el alimentador para
  verlo sobre su trazo» tras recargar la fuente; y un alimentador convertido en una red unida nunca salía con su trazo)
  CUANDO el plano busque la geografía de un alimentador (RF-1), EL SISTEMA usará la de la salida activa o, si no está,
  la de su conversión anterior o la de la red unida que lo contiene, siempre que sean de la misma huella de la fuente que
  la red cargada; y listará esos alimentadores. Con otra huella, no.

- RF-33: (prueba con otras empresas del 2026-12-05: tras convertir un sistema entero en la misma ejecución, el plano sin
  alimentadores pedidos respondía 400 «No se pudo construir SISTEMA_…: Feeder not found», porque la geografía de la red
  unida contaba como un alimentador más) CUANDO el plano liste los alimentadores con geografía (RF-32), EL SISTEMA no
  contará como alimentador la geografía de una red unida del espacio, y listará en su lugar los alimentadores que contiene.
- RF-34: (BP-33 del plan a producción del 05-12, lote L11: el plano de 200 alimentadores de la red de escala seguía en
  p50 9,0 s y p95 13,8 s en Edge con el equipo cargado; el perfil del navegador daba 3,5 de los 3,9 s de su guion al
  control de capas, que rehacía su lista entera cada vez que una de las 200 capas de alimentador entraba en el mapa al
  encuadrarlo) CUANDO la página del plano dibuje sus vistas, EL SISTEMA creará el control de capas con el mapa ya
  encuadrado y sus capas ya puestas, formateará los números con un formateador por número de decimales y escribirá sus
  datos sin espacios de más, con los mismos valores y todo lo que se ve hoy. Con la red de escala de 200 alimentadores
  (`spec_de_escala`), una prueba que corre en CPU, sin DIgSILENT ni GPU, medirá la construcción de las vistas y de la
  página y el dibujo en un Chromium sin cabeza, y fallará si el dibujo supera su umbral o si la suma supera los 12 s de
  RF-30.
- RF-35: (orden del usuario del 2026-12-07: «implementa los unifilares con React Flow y ELK», tras la investigación de
  bibliotecas abiertas para reemplazar los grids de DIgSILENT) EL SISTEMA dibujará el unifilar de RF-23 con React Flow
  (MIT) y la disposición por capas de ELK (`layered`, de la cabecera hacia la derecha, con rutas ortogonales), calculada
  fuera del hilo de la página: cada barra un nodo, cada tramo una arista, cada maniobra un nodo de dos puertos sobre su
  tramo con su símbolo y su estado, y cada SED colgada de su barra; con zoom, desplazamiento, minimapa y la misma
  selección del plano, la tabla y el inspector (RF-2, RF-20). Es un esquema: no cambia geometrías ni impedancias, y
  ninguna edición sale del navegador sin la API (RF-15).
- RF-36: EL SISTEMA dibujará cada tramo del unifilar con sus fases (las de la fuente, `fases` de la vista): trifásico,
  bifásico o monofásico con su trazo distinto y sus letras, y cada barra con las fases que le llegan; la leyenda dirá
  qué trazo es cada caso. Un tramo sin fases conocidas se dice, no se supone trifásico.
- RF-37: CUANDO el motor haya calculado el flujo por fases (desequilibrado, 082:RF-22), EL SISTEMA dará en cada capa,
  por elemento, el valor de cada fase con su banda decidida por el servidor (`por_fase`), y el unifilar y el inspector
  mostrarán la tensión de cada fase de la barra y la cargabilidad de cada fase del tramo; con el flujo equilibrado, lo
  dirán y mostrarán un solo valor. El valor del elemento sigue siendo el de su fase peor.
- RF-38: SI la disposición de ELK falla o la vista pasa de `LIMITE_NODOS_FLUJO` elementos, ENTONCES EL SISTEMA mostrará
  la vista simple de RF-23 (la que había) y dirá por qué; el operador podrá pasar de una a otra. La disposición se
  guarda por vista (alimentador y revisión) para no recalcularla al volver.
- RF-39: EL SISTEMA declarará en el inventario las bibliotecas del unifilar con su versión fijada y su licencia
  (React Flow, MIT; ELK, EPL-2.0), y el unifilar no tendrá dependencias de pago.
## Requisitos no funcionales
- Escala: un plano con todos los alimentadores de la entrega, sin bloquear la página mientras calcula, con capas por
  vista y tablas virtualizadas. El presupuesto de latencia se mide primero sobre la línea base.
- Accesibilidad WCAG 2.2 AA: foco visible y anuncios con `aria-live`.
- Modo claro y oscuro con tokens.
- Funciona sin mapa base ni conexión.

## Casos límite
- Una doble terna superpuesta.
- Dos alimentadores cruzados sin unión.
- Un tramo con CRS distinto.
- Un equipo sin parámetros.
- Un estudio que no converge.
- Una edición sobre una revisión de la red que ya cambió.

## Fuera de alcance
- Escribir en el proyecto nativo de DIgSILENT desde el editor sin pasar por el carril, la copia y la confirmación.
- Operar equipos reales de campo, SCADA o ADMS.

## Criterios de finalización
Cada RF citado por una prueba (`grep "111:RF-"`). Pruebas en navegador real (e2e) de dos recorridos: maniobra → flujo
→ resultados sobre el plano, y comparación de dos casos. El hash de los vértices de la fuente coincide antes y después.
Revisión de accesibilidad con herramienta y a mano.

## Decisiones (2026-11-14)
Tomadas por delegación del usuario (`D:/csg/G0_PLAN_MAESTRO/G1_DECISIONES_RECOMENDADAS.md`, punto 4).
- Se amplía el Leaflet de `MapaCargas`: la web no pierde nada. El prototipo deck.gl solo entra si la medición con
  todos los alimentadores de la entrega demuestra que Leaflet no alcanza el presupuesto de latencia, que se mide
  primero sobre la línea base (tarea T2 del plan).
- La variación se estudia en DIgSILENT cuando hay licencia y con el motor abierto (pandapower) cuando no la hay, y
  siempre se dice qué motor se usó: RF-17 a RF-19.
