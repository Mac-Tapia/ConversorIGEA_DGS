# Spec 091 — De la calibración al estudio, en su orden y sin avisos que engañen

Estado: implementada (2026-12-22: RF-60, la tensión de la fuente del propio flujo en el diagnóstico, T31; T32 cerrada el mismo día con Pisco) · antes implementada (2026-12-07: RF-44, los estudios con la última calibración de cada alimentador, T15; RF-42 y RF-43, la máxima de la última calibración de cada alimentador y el cuadre por zonas de la central, T14; RF-39 a RF-41, cuadre de la máxima y diagnóstico de «Con proyecto» al final de toda orden, T12; falta T13 en DIgSILENT; 2026-12-05: RF-36 a RF-38, la cadena sigue hasta los estudios y el informe; T10 hecha, falta T11 en DIgSILENT) · antes cumplida (2026-11-08: tareas cerradas por orden del usuario, sin corrida propia; su aceptación pasa a la spec 100) · Fecha: 2026-11-05 · Origen: orden del usuario · Integrada en main: 2026-11-07 · en wt_1012: implementada (2026-12-12 por la noche: RF-59, la elección del oráculo hecha en la misma red no se repite, T29; T13 y T26 cerradas con el cierre de Pisco; falta T28 y T30 en DIgSILENT) · antes implementada (2026-12-12: RF-53 a RF-58 con su código y sus pruebas) · antes implementada (2026-12-07: RF-44, los estudios con la última calibración de cada alimentador, T15; RF-42 y RF-43, la máxima de la última calibración de cada alimentador y el cuadre por zonas de la central, T14; RF-39 a RF-41, cuadre de la máxima y diagnóstico de «Con proyecto» al final de toda orden, T12; falta T13 en DIgSILENT; 2026-12-05: RF-36 a RF-38, la cadena sigue hasta los estudios y el informe; T10 hecha, falta T11 en DIgSILENT) · antes cumplida (2026-11-08: tareas cerradas por orden del usuario, sin corrida propia; su aceptación pasa a la spec 100) · Fecha: 2026-11-05 · Origen: orden del usuario · Integrada en main: 2026-11-07

Sustituye a la reserva del número 091 (rama `fix/091-flujo-calibracion`). Al integrarla, el integrador de `main`
cambió tres cosas según las reglas del proyecto («Reconstruir, no bloquear» y «Cada fallo, una comprobación»): el
estudio sin recalibrar se avisa y no se rechaza (RF-20 a RF-22), la RF-33 se retira porque ya la cubre 086:RF-22, y
la RF-19 cambia 025:RF-10.

## Contexto y objetivo

El usuario, el 2026-11-05, tras una comprobación real de la web con TM192: «no puede hacer lo que tú quieres, debe
hacer lo correcto según el flujo correcto, trabajar con los archivos originales»; «verifica que siga el flujo:
calibración, después recalibración y [el] caso de estudio»; y «corrige los fallos, debe estar bien hecho, no debe haber
fallos para que puedan hacer estudios».

Lo que la comprobación encontró, reproducido en el navegador sobre TM192:

- Con DIgSILENT abierto a mano, la web decía «Ábralo y reintente» (el arnés exige lo contrario, 019:RF-13), y el aviso
  previo a importar lo pedía «preferiblemente abierto». El Registro solo decía «terminó al arrancar (código ?)».
- Al cambiar de pestaña se perdía el proyecto elegido y lo hecho en los pasos.
- 65 clientes del libro de febrero de 2026 no estaban en el libro de suministros (el de septiembre) y quedaban fuera de
  la tabla cruzada: su SED se escalaba en vez de quedar fija, aunque la hoja de cada uno dice su alimentador y su SED.
- En un proyecto recién importado, «Ajustar» estaba activo antes de buscar la máxima: tomaba la última del espacio, de
  otro proyecto.
- Con «Todo 2026» no se podía cruzar y el ajuste cruzaba por dentro: se calibraba sin ver la tabla.
- «Preparar los estudios» se activaba tras la calibración, sin la recalibración.
- El informe decía «cuadrado» y «el kVAR es informativo» en una recalibración cuya Q no cuadró.

## Requisitos

DIgSILENT abierto o sin conexión

- RF-1: SI una acción no puede usar DIgSILENT porque está abierto a mano, ENTONCES EL SISTEMA dirá que hay que cerrarlo, con su número de proceso.
- RF-2: SI una acción no puede usar DIgSILENT por otra causa, ENTONCES EL SISTEMA dirá la causa que registró el arnés.
- RF-3: EL SISTEMA no pedirá en ningún mensaje que se abra DIgSILENT para una acción de la web.
- RF-4: CUANDO el proceso de DIgSILENT termina al arrancar, EL SISTEMA escribirá en el Registro la última causa que dejó en su registro, sin un código desconocido.
- RF-5: EL SISTEMA avisará antes de importar que DIgSILENT debe estar cerrado.
- RF-6: EL SISTEMA retirará las marcas de conexión de los procesos que ya no viven.

Lo hecho en una pestaña

- RF-7: CUANDO el operador cambia de pestaña, EL SISTEMA conservará el proyecto elegido y lo hecho en la pestaña que deja.
- RF-8: CUANDO se abre otro espacio de trabajo, EL SISTEMA empezará las pestañas sin lo del espacio anterior.

Clientes que no están en el libro de suministros

- RF-9: SI un cliente del libro no está en el libro de suministros y una celda de la cabecera de su hoja es una SED de la red cargada, ENTONCES EL SISTEMA lo cruzará con esa SED.
- RF-10: EL SISTEMA dirá en la fila de ese cliente que su SED sale de su hoja y que no está en el libro de suministros.
- RF-11: SI la cabecera de la hoja nombra dos o más SED de la red, ENTONCES EL SISTEMA dejará al cliente aparte, con ese motivo, sin elegir una.
- RF-12: SI el cliente no tiene hoja, o su hoja no nombra ninguna SED de la red, ENTONCES EL SISTEMA lo dejará aparte y dirá cuál de las dos cosas le falta.
- RF-13: EL SISTEMA leerá la cabecera de las hojas de un libro una sola vez mientras el libro no cambie.

La máxima de cada proyecto

- RF-14: CUANDO la web busca una máxima, EL SISTEMA guardará con ella el proyecto para el que se buscó.
- RF-15: SI la máxima elegida para un plan de ajuste se buscó para otro proyecto, ENTONCES EL SISTEMA rechazará el plan y dirá de qué proyecto es.
- RF-16: EL SISTEMA solo ofrecerá en la web, para ajustar, una máxima del proyecto elegido y del año elegido.

La tabla cruzada antes de ajustar

- RF-17: MIENTRAS haya libros de suministros y de clientes y la tabla cruzada de la máxima no esté a la vista, EL SISTEMA no ofrecerá simular ni ajustar, y dirá que falta cruzar.
- RF-18: CUANDO se busca otra máxima, EL SISTEMA dejará de dar por vista la tabla cruzada anterior.
- RF-19: MIENTRAS esté elegido el año entero y haya máxima, EL SISTEMA permitirá cruzar, cada alimentador con el libro del mes de su máxima.
- Aclaración de RF-19: cambia 025:RF-10. Ese requisito cruzaba con el año entero solo dentro del ajuste (2.4), y el
  paso 2.3 pedía elegir un mes para ver la tabla; con la RF-17 el ajuste escribe lo que la tabla muestra, así que el
  cruce por el mes de cada máxima se hace y se ve en el paso 2.3.
- Aclaración de RF-19 (26-11): la API del cruce y la de comparar los criterios de las fijas aceptan el año entero
  (`AAAA`) además del mes (`AAAA-MM`); solo comprobaba el botón, y «Todo 2026» devolvía «String should match pattern».

El estudio, después de la recalibración

- RF-20: SI un alimentador pedido para un estudio solo tiene la calibración, ENTONCES EL SISTEMA preparará el plan del estudio con un aviso que nombre el alimentador y diga que falta recalibrar.
- RF-21: MIENTRAS el ajuste base del proyecto no sea una recalibración, EL SISTEMA dirá en la web, junto a «Preparar los estudios» y sin apagarlo, que falta recalibrar.
- RF-22: SI un ajuste anterior a esta spec no dice su tipo, ENTONCES EL SISTEMA preparará el estudio con un aviso de que no consta su recalibración.
- Aclaración de RF-20 a RF-22: la rama original rechazaba el plan y apagaba el botón. Nada bloquea salvo la red
  vacía (memoria «Reconstruir, no bloquear»): el estudio se prepara, el aviso llega al plan y a la pantalla, y el
  operador decide.
- RF-23: EL SISTEMA solo mostrará como último ajuste y como último estudio los del proyecto elegido.

Lo que se informa

- RF-24: CUANDO termina una recalibración, EL SISTEMA dirá en su informe si la Q quedó cuadrada.
- RF-25: SI la Q de una recalibración no quedó cuadrada, ENTONCES EL SISTEMA dirá en pantalla que solo cuadró la P y por qué, sin llamar informativo al kVAR.
- RF-26: SI otro registro del periodo da el mismo kW máximo que el elegido, ENTONCES EL SISTEMA avisará junto a la máxima de qué registro es y cuál eligió.
- RF-27: EL SISTEMA describirá en el paso 2.4 el reparto de las escaladas por potencia instalada, sin decir que conservan la P y Q del archivo.
- RF-28: EL SISTEMA dirá en el informe que el FP de una fija es el de su registro del instante cuando lo tiene, y que el mínimo se aplica al cociente EA/ERI del mes.
- RF-29: EL SISTEMA dirá en el resumen de la carga cuántos alimentadores tienen tramos y cuántos no, sin llamar convertibles a los que no los tienen.
- RF-30: EL SISTEMA redactará el rechazo de un fichero de demanda con el nombre de su casilla, sin artículo fijo.
- RF-31: CUANDO se pulsa Intro en una ruta de los libros de medición, EL SISTEMA la aplicará igual que «Usar ruta».
- RF-32: EL SISTEMA dirá en el diagnóstico que Tesseract está disponible si lo encuentra en las rutas que usa para leer documentos.
- RF-33: no se usa (lo superó 086:RF-22: preparar_entorno_sin_red decide HF_HUB_OFFLINE).
- RF-34: SI la foto del gemelo tras una acción no se puede hacer, ENTONCES EL SISTEMA dirá su motivo en el Registro de esa acción.
- RF-35: SI el proceso de DIgSILENT que atendía una orden murió a mitad en los últimos 15 minutos, ENTONCES EL SISTEMA dirá que murió a mitad y que suele ser falta de memoria del equipo, y no que se compruebe la licencia (el 2026-11-24 el ajuste de un sistema entero falló así con el pronóstico en la GPU y la web dijo «compruebe su licencia»).

- RF-36: (usuario, 2026-12-05: «todo tiene que fluir sin tu intervención; el conversor operativo para cualquier alimentador, sistema y empresa; automático cada vez que se ejecute cualquier módulo») CUANDO la orden de `tools/sistema_web.py` (o la recalibración de la web) pida estudios, EL SISTEMA, tras
  la calibración o «Con proyecto», preparará y ejecutará esos estudios sobre la última calibración del proyecto y, si se
  pide el informe, hará el resumen ejecutivo de esa corrida (017:RF-142), en ese orden y sin pasos a mano; un alimentador
  sin validar no impide estudiar los demás.
- RF-37: SI los estudios ya se hicieron con la misma huella (proyecto, alimentadores, estudios, la calibración y las obras
  de «Con proyecto»), ENTONCES EL SISTEMA no los repetirá, ni el resumen de la misma corrida.
- RF-38: SI un estudio falla, ENTONCES EL SISTEMA lo dejará escrito en su paso con su motivo, sin huella para que la orden
  siguiente lo repita, conservará lo escrito por los pasos anteriores y la orden saldrá con el código 1.
- RF-39: CUANDO termine una orden de `tools/sistema_web.py`, EL SISTEMA comparará, con el flujo del sistema entero en
  «Sin proyecto», la cabecera de cada alimentador marcado (o de todos los calibrados) con la máxima del libro con que se
  calibró, y dirá la diferencia en kW y en % y si cuadra dentro de la tolerancia de su calibración (o del 2 % de la
  017:RF-157 si no la dice); SI alguno no cuadra, ENTONCES lo nombrará y la orden saldrá con el código 1. Usuario
  (2026-12-07): «la verificación y contrastación del cuadre con la ejecución total de flujo con máximas demandas también
  debe estar implementada, para ver si realmente se insertó la máxima del alimentador seleccionado de los libros; en las
  simulaciones de flujo en DIgSILENT debería salir el mismo valor, cero la diferencia o con el error de calibración».
  Pisco: la sonda a mano leyó PA218 a +5,0 % y PA110 a +2,9 % de su máxima.
- RF-40: CUANDO termine una orden, EL SISTEMA dirá, por alimentador, si «Con proyecto» converge y si queda en norma o
  fuera de ella, con cada violación de tensión o cargabilidad del estudio de flujo frente a los límites de la norma, sin
  cambiar nada. Usuario (2026-12-07): «al final se debe hacer un diagnóstico para ver si con proyecto no existen
  problemas o están fuera de los límites de la normativa». La tensión se juzga solo en las barras de media, como la
  escalera; las de baja de las SED no son violación (usuario, 2026-12-10: «solo en media tensión, no metas para nada
  barra de baja tensión»).
- RF-41: EL SISTEMA terminará toda orden con el estudio de flujo para RF-39 y RF-40, también si se piden otros estudios,
  salvo con `--sin-diagnostico`; el cuadre y el diagnóstico quedan en el paso de los estudios y una orden retomada con
  la misma huella (RF-37) los dice otra vez sin volver a DIgSILENT.
- RF-42: EL SISTEMA tomará para el cuadre (RF-39) la máxima del último informe de calibración aplicado de cada
  alimentador del proyecto, en cualquier ejecución del espacio, de los casos de siempre (los de «Sin proyecto», con que
  compara RF-39), y no solo los del último ajuste del proyecto. Un intento de calibración que terminó con error, revertido
  o sin empezar no es aplicado: no tapa al anterior. Nasca (2026-12-07): NA205 se recalibró aparte a las 18:34 y los otros
  doce, calibrados a las 06:57 con otro informe, salían «sin máxima calibrada».
- RF-43: CUANDO un alimentador se haya calibrado por las zonas de su central (criterio `ZONAS_DE_LA_CENTRAL`), EL SISTEMA
  dirá que cuadra si cada zona quedó en su objetivo dentro de la tolerancia y si la cabecera del flujo del sistema es la
  que dejó la calibración, y dirá la generación de la central y la desviación de cada zona; no comparará la cabecera con
  la máxima entera. Solo deciden las zonas que la calibración ajustó (`zonas_ajustadas`); la zona quieta, de solo clientes
  fijos (021:RF-45), se dice y no decide. Nasca (2026-12-07): NA205, con 9 627 kW de su central en el tramo, cuadraba por
  zonas (+0,15 % y +0,89 %) con 1 858,2 kW en cabecera, y salía «no cuadra» al −83,6 % de la máxima entera.
- RF-44: CUANDO se planeen los estudios de un proyecto con un ajuste que no tiene a todos los alimentadores pedidos, EL
  SISTEMA tomará para cada uno de ellos su última calibración aplicada en cualquier ejecución del espacio, del mismo año
  de casos, y lo dirá en los avisos del plan («de otra calibración del proyecto»); uno sin calibración aplicada o de otro
  año quedará fuera con su motivo. Sin alimentadores pedidos (la orden de un sistema entero), los pedidos son todos los
  calibrados del proyecto en ese año. Nasca (2026-12-07): con el ajuste de NA205, recalibrado aparte, los estudios del
  sistema salieron solo de NA205 y el cuadre de los otros doce alimentadores decía «sin flujo del sistema».
- RF-45: CUANDO se busque el último ajuste aplicado, la calibración vigente o la última calibración de cada alimentador
  (RF-42, RF-44; 007:RF-40), EL SISTEMA elegirá con un índice de los informes de calibración del espacio, guardado en él y
  rehecho solo para los informes nuevos o cambiados (fecha y tamaño), y leerá enteros únicamente los informes elegidos.
  Nasca (2026-12-08): la web leía y guardaba en memoria los 467 informes del espacio (124 MiB) en cada consulta y murió
  con MemoryError al terminar una escalera de 4 h; con miles de ejecuciones y de empresas, cada consulta crecía sin tope.
- RF-46: CUANDO algún estudio de la orden falle (por ejemplo, «Con proyecto» sin converger), EL SISTEMA calculará igual
  el cuadre de la máxima (RF-39) y el diagnóstico (RF-40) con los estudios que sí terminaron, los dirá y los guardará
  con los fallidos, que siguen sin huella para que la orden siguiente los repita (RF-38). Ica (2026-12-08): «Con
  proyecto» no convergió y la orden terminó sin el cuadre de «Sin proyecto», que sí tenía su flujo.
- RF-47: CUANDO el último cuadre (RF-39) de un proyecto diga «no cuadra» para un alimentador con una calibración que,
  por lo demás, vale, EL SISTEMA lo recalibrará en la orden siguiente (solo demandas, 101:RF-21), sin repetir los que
  cuadran; y SI ya se recalibró por ese motivo y su cuadre sigue sin cuadrar, no lo recalibrará otra vez: lo dirá como
  calibración por revisar. Ica (2026-12-08): SM220 (+7,55 %), TA124 (+3,09 %) y SM119 (+1,47 %) no cuadraban y la
  orden siguiente dijo «todos con una calibración válida: no se recalibra».
- RF-48: CUANDO un alimentador sin escaladas que calibrar (sus clientes son fijos) llegue al cuadre con una calibración que
  anotó diferencia de medidores (sus fijas a escala 1 más sus pérdidas pasan su máxima más allá de la tolerancia de
  medida), EL SISTEMA lo juzgará con la cabecera que dejó esa calibración y dirá «diferencia de medidores» con el aviso
  de revisar el medidor del cliente o el de la cabecera, sin mandarlo a recalibrar (RF-47); SI el flujo no da esa
  cabecera, dirá «no cuadra». Ica (2026-12-08): SM220, TA124 y SM119 tienen un solo cliente fijo; la recalibración de
  RF-47 la saltaba la huella de la 028 con la misma medida y el «no cuadra» volvía en cada orden.
- RF-49: CUANDO una orden retome unos estudios ya hechos con la misma huella (RF-37), EL SISTEMA rehará las violaciones,
  el cuadre y el diagnóstico con el criterio vigente sobre las medidas guardadas de ese trabajo, sin repetir ningún flujo
  en DIgSILENT, y los anotará en su paso; SI el trabajo o sus medidas ya no están, dirá lo guardado (RF-41). Nasca
  (usuario, 2026-12-10): los estudios hechos antes de que la baja de las SED dejara de juzgarse (042:RF-155) retomaban
  su diagnóstico viejo, y hubo que quitar el paso a mano; «el conversor debe ser adaptable, acomodarse en algo ya hecho…
  que cumple sobre la normativa y debe continuar».
- RF-50: CUANDO un alimentador sin escaladas que calibrar (sus clientes son fijos) llegue al cuadre con una calibración que
  lo dio por válido dentro de la tolerancia de medida más sus pérdidas (039:RF-38), EL SISTEMA lo juzgará con esa misma
  tolerancia frente a su máxima, y además con la de la calibración frente a la cabecera que dejó; SI el flujo no da esa
  cabecera, dirá «no cuadra». Pisco (2026-12-11): PA219, solo fijas, validado a −2,3 % (6,1 % de medida más pérdidas),
  salía «no cuadra» con el 1 % y «calibración por revisar» en cada orden, aunque recalibrar daba lo mismo.
- RF-51: (Pisco, 2026-12-12; usuario: «después debe entrar un resumen ejecutivo de resultados de obras por alimentador»)
  EL SISTEMA ofrecerá en «Más opciones» de la recalibración la casilla «Resumen ejecutivo al final», que pide en la misma
  orden el flujo del sistema (RF-39, RF-40) y el resumen ejecutivo (RF-36); sin marcarla, la petición es la de siempre.
- RF-52: (Pisco, 2026-12-12: SI114, fuera de servicio por no tener cargas, salía en el cuadre «el flujo no converge»)
  SI el flujo del sistema converge y la cabecera de un alimentador no lleva potencia, ENTONCES EL SISTEMA dirá en el cuadre
  que está fuera de servicio, no que el flujo no converge.

## Fuera de alcance

- Botones para `digital-twin/entrenar`, `evaluar` y `temporal` y para `asistente/mejoras`: entrenar sigue con su propia
  puerta (spec 071).
- Avisar de la recalibración en las cargas nuevas y en las obras: solo se avisa en los estudios, que es lo que ordenó el usuario.
- Rechazar o apagar el estudio sin recalibrar: se avisa (RF-20 a RF-22).
- `HF_HUB_OFFLINE` en el arranque de la web: lo decide `preparar_entorno_sin_red` (086:RF-22).
- Explicar la Q de cabecera de un medidor concreto: se dice que no cuadra y por qué, sin cambiar la medición.
- Cambiar el libro de suministros de cada empresa o pedir uno por mes.

## Criterio de aceptación

Por la web, sobre un proyecto de prueba importado de los TXT originales: calibración, recalibración y estudio, en ese
orden, con el ajuste apagado y explicado hasta que hay máxima del proyecto y tabla cruzada, y el estudio avisado hasta
la recalibración; y con DIgSILENT abierto a mano, el mensaje que pide cerrarlo.






















- RF-53: (PO101, 2026-12-12) CUANDO la cadena anote un paso otra vez, EL SISTEMA no conservará el error ni los
  fallidos de la vez anterior: solo los de quien lo anota ahora.
- RF-54: (usuario, 2026-12-12: «el conversor debió ver esos errores y fallos y lo que falta, no tú») CUANDO termine
  una orden con «Con proyecto», EL SISTEMA revisará su cuadre y su diagnóstico y dirá, alimentador por alimentador, lo
  que impide cerrar el sistema (no cuadra, fuera de norma, sin flujo de «Con proyecto»); solo sin nada pendiente dirá
  que está cerrado, y con algo pendiente la orden no terminará bien.
- RF-55: SI tras RF-54 un alimentador queda fuera de norma, ENTONCES EL SISTEMA lo devolverá una vez por orden a su
  escalera desde sus obras (042:RF-154), estudiará otra vez y aplicará RF-54 al resultado.
- RF-56: (Pisco, 2026-12-12: AL107 y PI101, fuera de servicio por no tener medición de cabecera válida, 022:RF-112,
  salían en el cierre «sin flujo de “Con proyecto”» y el sistema no cerraba) CUANDO RF-54 revise el cierre, EL SISTEMA
  no contará los alimentadores fuera de servicio sin medición: los dirá aparte y juzgará el cierre con los que están en
  servicio.
- RF-57: (usuario, 2026-12-12: la cargabilidad de los transformadores de las SED solo informa) CUANDO el diagnóstico
  de «Con proyecto» halle un transformador de SED sobre su límite, EL SISTEMA lo dirá en ``informativas`` y no lo
  contará para el fuera de norma ni para el cierre; la sobrecarga de un tramo sigue decidiendo. (PA217 de Pisco,
  TR_SE30642 al 102,5 %.)
- RF-58: (usuario, 2026-12-12: «la tensión de barra se toma según la medición coincidente con el tiempo de máxima»)
  CUANDO la tensión alta de un alimentador no pase la de su fuente, medida en la máxima, más una tolerancia de
  redondeo, EL SISTEMA la tendrá por de la barra de la SET: se dice aparte y no decide el fuera de norma ni el cierre.
  (AL209 de Pisco: la SET a 1,0585 p.u.)
- RF-59: (usuario, 2026-12-12: «no debe rehacer nada, debe adaptarse y continuar con lo que falta»; «debe retomar en lo
  que se dejó la última vez, nada de trabajos duplicados») CUANDO la selección de obras con el oráculo de un alimentador
  ya se hizo en la misma red (el mismo proyecto, la misma calibración, las mismas cargas nuevas, las mismas obras en
  «Con proyecto», las mismas variantes y la misma semilla) dentro de la vigencia de las evaluaciones, EL SISTEMA
  reutilizará esa elección, lo dirá en el Registro y pasará a confirmarla en DIgSILENT sin elegirla otra vez; si algo de
  eso cambió, la elegirá de nuevo. (Ica, 2026-12-12: DIgSILENT se cerró a mitad del «Con proyecto» y la vuelta del
  cierre volvió a elegir con el oráculo los 13 alimentadores desde el principio.)
- RF-60: (Pisco, 2026-12-22) CUANDO el diagnóstico de «Con proyecto» juzgue la tensión alta de un alimentador, EL SISTEMA
  tomará como tensión de su fuente la de su barra de cabecera en ese mismo flujo, la que mira la escalera (042:RF-177),
  y solo sin ella la medida en su calibración (RF-58). (PI102, PI103 y PI116 salen de la misma barra de 10 kV de la SET;
  calibrados cada uno en su máxima a 1,0594, 1,0399 y 1,0466 p.u., la barra quedó en el flujo a 1,0594: la escalera
  los daba por buenos y el diagnóstico, fuera de norma, y cada cierre los devolvía a una escalera sin obra que proponer.)




