# Tareas — Spec 028

Estado: pedida por el usuario el 2026-10-28; T1 a T5 hechas el mismo día (`tests/test_escaneo.py`,
`test_ajuste_proyecto_guion.py -k segunda`, `test_sistema_web.py -k escanea`); falta T6 en DIgSILENT,
cuando el usuario ponga a mano la central de NA295.

- [x] T1. `escaneo.py`: origen por los prefijos del conversor, resumen y barra de la central.
      (RF-3, RF-4, RF-5, RF-7, RF-11, RF-12)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k reglas` en verde con nombres sorteados.
- [x] T2. `tools/escanear_alimentador_pf.py`, de solo lectura, con `--help` sin DIgSILENT.
      (RF-1, RF-2, RF-4, RF-5, RF-6, RF-8)
      Hecho cuando: prueba con `fake_pf` en verde: generadores, bancos, variaciones y un
      alimentador que no está.
- [x] T3. Servicio, ruta y botón en la web; la central sin barra toma la del escaneo.
      (RF-9 a RF-12)
      Hecho cuando: prueba de la API y del front compilado en verde.
- [x] T4. Generador del operador en la barra de la central y sin bancos repetidos. (RF-13, RF-14)
      Hecho cuando: pruebas con `fake_pf` en verde.
- [x] T5. `tools/sistema_web.py` escanea antes de calibrar. (RF-15)
      Hecho cuando: prueba de `sistema_web` en verde.
- T6. Retirada el 2026-11-08 por orden del usuario, sin hacer: dependía de una central puesta a mano que el proyecto no tiene; sin ella no hay nada real que escanear. Era: [DIgSILENT] Prueba en DIgSILENT: escanear Nasca con la central de NA295 puesta a mano por el
- [x] T7. Recalibrar sin bloqueos: escaneo automático al simular y aplicar, tramos nuevos frente al
      DGS aceptado, generador del operador sin central y central sin barra que no detiene.
      (RF-16 a RF-20)
      Hecho cuando: pruebas con `fake_pf` y de la web en verde, y el escaneo de Chincha en
      DIgSILENT con sus tramos nuevos.
      Hecho el 2026-10-28: pruebas en verde; en DIgSILENT, el escaneo de Chincha compara con los
      3358 tramos de su DGS aceptado (0 nuevos en el proyecto recién importado) y ve los bancos de
      calibración de TM196 y PN197; la calibración desde la web escanea antes y no se detiene.
- [x] T8. Botón «Recalibrar» con su ruta, que corre `tools/sistema_web.py` sin reconvertir.
      (RF-21 a RF-23)
      Hecho cuando: prueba de la API y del front en verde y una recalibración de Chincha desde el
      botón.
      Hecho el 2026-10-28: pruebas en verde; en la web, «Recalibrar» sobre
      20261028-103442_CSG_SISTEMA_CHINCHA con 2026-07: 26 válidos y 0 con fallos en 261 s. La
      primera vez se esperaba a sí mismo (`sistema_web.py` esperaba al trabajo que lo lanzó):
      arreglado con `CSG_TRABAJO_PROPIO`, también para el asistente y el agente.
- [x] T9. Recalibrar el proyecto de uno o varios alimentadores: ruta, botón y `sistema_web.py
      --red`. (RF-23 a RF-25)
      Hecho cuando: pruebas de la API y de la herramienta en verde, y en DIgSILENT, desde la web,
      un alimentador y dos unidos convertidos, calibrados, recalibrados y con su informe de estudio.
      Continuación 2026-10-28: CLI, API y botón implementados; la selección guardada manda sobre
      el nombre del proyecto, el grupo usa el mismo nombre seguro que la conversión y cada red
      usa máximas individuales. Se detiene ante trabajos fallidos, conversiones individuales
      omitidas/incompletas y ausencia de validación nativa. Verificación: 147 pruebas aprobadas
      en `test_sistema_web.py`, `test_escaneo.py`, `test_ajuste_cabecera_web.py`,
      `test_central_termica_front.py` y `test_demanda_medida_web.py`; `npm run build` aprobado;
      `git diff --check` sin errores. Las pruebas usan dobles del motor: no prueban aceptación
      eléctrica. La API local respondió a la consulta de lectura del espacio 5f11283a33c94ea5:
      fuente sin cargar y sin trabajos activos; no se ejecutó el recorrido nativo ni informes
      en esta continuación. T9 sigue abierta hasta obtener esa evidencia. Sustento: `research.md`.
      2026-10-29: un alimentador convertido, calibrado y recalibrado desde la web con `--red` (SM298 y
      CA191 de la entrega 231026, VÁLIDOS); dos unidos, IN191 + TA295 calibrados en DIgSILENT (025).
      Falta su informe de estudio: espera las cargas nuevas que el usuario sube en bloque (3.3).
      Código cerrado el 2026-10-29 (033): CLI, API y botón con sus pruebas en verde (028:RF-23 a RF-25); la prueba en DIgSILENT pasa a T11.
- [x] T10. Tramos cambiados a mano en el escaneo: los del DGS aceptado que graba una variación
      del operador, con su variación, tipo y longitud; resumen y columna en la tabla. (RF-26)
      Hecho cuando: `pytest -q tests/test_escaneo.py` en verde y en DIgSILENT el escaneo de CA191
      nombra la variación del operador.
      Hecho el 2026-10-28: suite del escaneo en verde; en DIgSILENT el escaneo de CA191 nombró
      «Prueba_operador_032» como del operador (vacía: sin tramos que listar).
- [x] T11. [DIgSILENT] Desde la web, un alimentador y dos unidos convertidos, calibrados,
      recalibrados y con su informe de estudio (sigue a T9). (RF-23 a RF-25)
      Hecho cuando: los dos proyectos válidos tras recalibrar y con su informe.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T16. «Recalibrar» de la web con la elección de los alimentadores del sistema: la ruta los valida y los pasa a
      `sistema_web.py --alimentadores`; el front los lista para marcar. (RF-40, RF-41, RF-42)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k recalibrar` en verde y la elección comprobada en el navegador real.
      Hecho el 2026-11-05: 19 pruebas de `test_escaneo.py` en verde; en el navegador, Pisco con AL299 y PA297 marcados
      lanzó «Recalibrar AL299 + PA297» con `--alimentadores` y la máxima con todo el sistema.
- [x] T15. [DIgSILENT] Pisco desde cero: instante con barras, balance de LT y centrales, y calibración válida. (RF-33, RF-34, RF-35, RF-36, RF-37, RF-38, RF-39)
      Hecho cuando: el proyecto calibrado por la web converge con ese instante en «Sin proyecto».
      Hecho el 2026-11-07 (sesión 63935039): `tools/sistema_web.py --espacio 35ff5dab8b2b46a6 --zonal Pisco --periodo 2026-07`,
      proyecto de prueba nuevo `20261107-043049_CSG_TXT_SISTEMA_PISCO` convertido e importado desde el TXT. Instante del
      sistema 2026-07-14 18:30 por las barras de 60 kV (SET 71, 32 y 33); SEIN sin barra de 60 kV, por el balance de
      L-6605 + L-6606 (4 135,6 kW, RF-34); centrales CT_PEDREG, CT_LUREN y CT_BH4 NA; 112 registros en maniobra fuera del
      instante (RF-39); AL197, PI191 y SI194 sin medida positiva quedan con la demanda del archivo (RF-38). Calibración:
      17 válidos y 0 con fallos, 2 flujos cada uno, desvío de −0,39 % a +0,94 %, validación nativa VALIDO; 5 sin medidor
      (AL197, PA298, PI191, SC215, SI194) en los mismos flujos (022:RF-53).
- [x] T14. Desplegable con la máxima de la cabecera de cada alimentador, y por defecto el instante común. (RF-32)
      Hecho cuando: `pytest -q tests/test_demanda_medida_web.py -k desplegable` en verde.
- [x] T13. Selector de los tres tipos de análisis e instante común de las barras de 60 kV. (RF-27, RF-31)
      Hecho cuando: `pytest -q tests/test_demanda_medida.py tests/test_demanda_medida_web.py tests/test_escaneo.py -k "sesenta or selector"`
      en verde, y el selector comprobado en el navegador real.
- [x] T12. El tipo de proyecto decide el instante y lo detectado activa la selección. (RF-27, RF-28, RF-29, RF-30)
      Hecho cuando: `pytest -q tests/test_demanda_medida.py tests/test_demanda_medida_web.py tests/test_escaneo.py
      -k "coincidente or barra_de_cabecera or detectado"` en verde, y comprobado en el navegador real.
      Hecho el 2026-11-02: con NA293_NA295 en el navegador, «Detectado en DIgSILENT» y el formulario de la central
      salen del escaneo guardado, sin casilla de barra y sin errores en la consola; la búsqueda por la web da
      2026-09-25 12:00 y 19 641,5 kW, con 651 registros de maniobra descartados.
- [x] T17. MEJ11-MAXIMA (orden del usuario del 20-11): el resultado de la máxima dice su ámbito; la tabla de 2.2 da en el
      coincidente el instante común en las columnas de todos y la máxima propia y el pico aparte, en el no coincidente
      la máxima de cada uno, y avisa si es de otro ámbito; el plan del ajuste toma esas mismas filas. (RF-43, RF-44)
      Hecho cuando: rojo por aserción sobre d6582a8e y verde con `pytest -q tests/test_maxima_sostenida.py -k modo` y
      `node --test test/tablaMaxima.test.mjs`; la comprobación con datos reales en DIgSILENT la decide d8.
      Hecho el 2026-11-20 (d8, cierre de la fila gSIG por orden del usuario «nada abierto»): rojo D:/csg/PM_IMPL/MEJ11_MAXIMA/rojo_py.log y rojo_front.log sobre d6582a8e; verde D:/csg/PM_IMPL/MEJ11_MAXIMA/verde_npm_test.log; verde integrado del hueco de MEJ567 sobre c4326366 (D:/csg/PM_IMPL/MEJ567/verde_20261120_163024.log, 2423 passed, rc=0;
      npm_test_20261120_163024.log y e2e_20261120_163024.log) y la puerta gSIG que integra esta casilla (0 fallidas, 0 omitidas).
- [x] T18. Sin el «Sin proyecto» del año, el escaneo lee el que hay y lo dice. (RF-1)
      Hecho cuando: `tests/test_escaneo.py` (028:RF-1) en verde con su rojo por aserción.
      Hecho el 2026-11-26: rojo `D:/csg/PM_IMPL/ESCANEO_SIN/rojo.log` («Caso base», como en la web con PA217), verde
      22 passed (`verde.log`).
- [x] T19. El escaneo compara «Sin proyecto» con el «Caso base» y muestra cada cambio. (RF-45)
      Hecho cuando: `tests/test_escaneo.py` (028:RF-45) en verde con su rojo por aserción; columna «Maniobras» en la
      tabla, con `tsc` y `npm run build`.
      Hecho el 2026-11-26: rojo `D:/csg/PM_IMPL/ESCANEO_BASE/rojo.log`, verde (`verde.log`). La comprobación real es
      volver a escanear PA217 desde la web.
- [x] T20 [DIgSILENT] REGULADORES-EN-EL-ESCANEO (27-11): leer en DIgSILENT los nombres de la tensión y la corriente nominales y de las barras de ElmVoltreg y TypVoltreg, y llevarlos al escaneo. Los reguladores existentes en el escaneo, con su revisión. (RF-46)
      Hecho cuando: `tests/test_escaneo.py` (028:RF-46) en verde con su rojo por aserción, y el escaneo real de LL203
      lista su regulador con los atributos leídos en DIgSILENT (nombres de ElmVoltreg y TypVoltreg comprobados).
      Hecho el 2026-11-27 en DIgSILENT: el escaneo por la web de LL203 (20261126-082314_CSG_TXT_LL203) lista
      Regulator01 del operador, SEPALMAR → Terminal (22,9 kV), en estrella (`config` 2), 13,2 kV y 130 A por unidad
      (`Un`, `In` del tipo), 5 148 kVA de paso (`Snom`), 2 735 kW al 65 % (`m:Psum:busl`), control activo y sin avisos.
      Los nombres se leyeron con una sonda de solo lectura: el regulador no tiene `bus1`/`bus2` (barra S con `GetNode(0)`,
      lado de carga `busl`) y `Sn` del tipo ya está en kVA.
- [x] T21. Lo calibrado con la misma huella no se repite, y todo al día sigue a «Con proyecto». (RF-47)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py tests/test_sistema_web.py -k rf47` en verde con su
      rojo por aserción en la base.
      Cerrada el 2026-12-01: rojo por aserción y verde.
- [x] T22. Los cables en paralelo y los calibres que graba la variación de fichas son del operador. (RF-48)
      Hecho cuando: `pytest -q tests/test_traslado_operador.py -k rf48` en verde con su rojo por aserción en la base.
      Cerrada el 2026-12-02: rojo por aserción y verde.
- [x] T23. Los cambios del operador pasan a un proyecto reconvertido de la misma red, antes de calibrar. (RF-49)
      Hecho cuando: `pytest -q tests/test_traslado_operador.py -k rf49` en verde con su rojo en la base, y en DIgSILENT
      los bancos y los tramos de Pisco en el proyecto reconvertido con el archivo del 23-10-2026.
      Cerrada el 2026-12-02 en código: rojo y verde; la corrida de Pisco queda en el registro de la sesión.
- [x] T24. [DIgSILENT] Los equipos del operador, revisados y puestos en operación antes de calibrar. (RF-50, RF-52)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k rf50` en verde (hecho el 2026-12-03: `revisar_operacion`) y, en
      DIgSILENT, el escaneo lee el estado de cada banco, regulador y tramo del operador y la variación `Operacion_<sello>`
      corrige lo que no opera en «Sin proyecto» de Pisco antes de su calibración.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): el escaneo de las corridas de Pisco e Ica lee
      los bancos de cada alimentador (`datos/registros/puertas/puertas_0612/sistema_pisco_0712_pampa.log`,
      `datos/registros/puertas/puertas_0612/sistema_ica_0812.log`: «escaneo …: N bancos, … tramos cambiados a mano por
      el operador»), pero ningún registro existente muestra la variación `Operacion_<sello>` en «Sin proyecto» ni el
      estado de reguladores y tramos. Falta esa parte en Pisco.
      Falta (09-12, revisado de nuevo en los informes del escaneo): la lectura sí está. La recalibración de Pisco del
      07-12 pidió la operación (`planes/escaneo_24878e402f37.json` del espacio 18fad584…, `poner_en_operacion: true`) y
      su informe (`runs/20261207T113247-6c90ad5780a8/salida/escaneo_24878e402f37.json`) revisa 15 equipos del operador
      con 0 por corregir y sin variación (`operacion.variacion: null`), igual que las otras 15 lecturas de Pisco del 07-12
      y las de Nasca (17 revisados, 0 por corregir). La única con algo que corregir es Ica del 08-12
      (`runs/20261208T140928-f8edd5440aec/salida/escaneo_1e88492b0ef5.json` del espacio f6b40a93…): 80 revisados y 2 por
      corregir (dos bancos de IN112 e IN114 con su tensión nominal fase-neutro en una barra de 10 kV), pero sin pedir la
      operación, así que no se creó `Operacion_<sello>`. Ningún proyecto tiene esa variación: Pisco no tiene nada que no
      opere. Lo daría: recalibrar Ica por la web con «poner en operación» y ver `Operacion_<sello>` en su «Sin proyecto»
      con esos dos bancos corregidos antes de calibrar (el criterio debería nombrar Ica en vez de Pisco).
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún registro ni informe del escaneo
      nombra una variación `Operacion_…`; la lectura de Ica del 08-12, con 2 equipos por corregir y sin pedir la
      operación, sigue siendo la única con algo que corregir. No se cierra.
      Cerrada el 2026-12-12 con Ica (evidencia universal): corrida 20261212T163604-74a918fdb78a,
      `escaneo_1c4b96576292.json` en «Sin proyecto» corrige EBCIN114_1 y EBCIN114_2(1) en `Operacion_20261212_170041`
      con el flujo convergido, antes de calibrar IN112 («en operación antes de calibrar (Operacion_20261212_170041):
      EBCIN114_…», `ica_1212_rf63.log` l. 77-79).
- [x] T25. La calibración interrumpida se retoma desde su último flujo bueno. (RF-51)
      Hecho cuando: `pytest -q tests/test_retoma_calibracion.py -k 028` en verde (hecho el 2026-12-04) y, en DIgSILENT,
      Ica, cancelada el 04-12 para que Nasca fuera primero, vuelve sin repetir lo calibrado ni empezar de nuevo lo demás.
      Código y pruebas hechos (también por la web: 028:RF-57, T28); falta solo la corrida de Ica en DIgSILENT.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): Ica vuelve sin repetir lo calibrado: el 08-12
      SM119, SM220 y TA124 «ya está calibrado con la misma medida, criterio y correcciones … no se repite»
      (`datos/registros/puertas/puertas_0612/sistema_ica_0812.log`) y el 09-12 «Todos los alimentadores con medidor
      tienen una calibración válida … no se recalibra» (`sistema_ica_0912.log`). No consta la retoma de un alimentador
      desde su último flujo bueno (RF-51): las calibraciones que faltaban se completaron el 04-12 sin registro de esa
      retoma. Falta ver la retoma de una calibración cortada a mitad.
      Falta (09-12, revisado de nuevo): ningún registro de las cadenas, de los trabajos ni de la cola de DIgSILENT dice
      «se retoma la calibración interrumpida desde su factor …» (lo que escribe `_desde_la_retoma` de
      `tools/ajuste_cabecera_pf.py`), y las `retomas` guardadas de los espacios están vacías. Lo daría: una calibración
      de Ica por la web cancelada a mitad, después de algún flujo bueno, y relanzada con la misma medida, cuyo Registro
      diga la retoma de ese alimentador y no repita los ya calibrados.
      Hecho (2026-12-18, Ica por la web, trabajo 76a1d69df630): 11 alimentadores con «se retoma la calibración interrumpida
      desde su factor …»; 10 quedaron válidos y SL143 no, por SED fijas sobre su potencia y no por la retoma. También
      c6cd69af3305 (Pisco, 5 alimentadores).
- [x] T26. La lectura de la operación en el escaneo, su variación pedida al aplicar, y el escaneo cancelable y retomable.
      (RF-52, RF-53, RF-54, RF-55)
      Hecho cuando: `pytest -q tests/test_sistema_web_cadena.py -k "operacion or escaneo"` en verde: un banco fuera de
      servicio, sin escalones y con la celda abierta se corrige en su variación solo si se pide; un tramo abierto se dice;
      el escaneo cancelado deja sus pendientes y el siguiente del mismo plan no relee lo leído; la web pide la operación y
      pasa `--retomar`. Hecho el 2026-12-05 (lote L6); la corrida en DIgSILENT es T24.
- [x] T27. El escaneo con `--cancel-file` (`services.py`, `escanear_alimentador`: hoy `cancelable=False`) y el nombre de
  Cerrada (09-12) con la e2e completa sobre la integración de la 1.0: `npx playwright test -c test/e2e/playwright.config.mjs` 37 pasadas, 0 fallidas, 0 omitidas (`sin_omitidas.mjs` sale con 0); `f12_escaneo.e2e.mjs` cancela el escaneo por su fichero y descarga su informe desde la pestaña.
      su informe en el resultado, con su enlace en `DemandaMedida.tsx`. (RF-56)
      Hecho cuando: `frontend/test/e2e/f12_escaneo.e2e.mjs` cancela por el fichero (el guion simulado lo atiende) y
      descarga el informe desde la pestaña.
      Avance del 2026-12-09: el escaneo ya era cancelable por su fichero (`escanear_alimentadores`, `cancelable=True`
      salvo el que precede a la calibración); la pestaña enlaza su informe (`EscaneoTabla`, también el del cancelado,
      con los alimentadores que faltan), el guion simulado de `tests/e2e_web_pf_simulado.py` atiende el fichero y para
      con sus pendientes, y `f12` cancela con el guion conectado (`canceladoPorFichero`) y descarga los dos informes
      desde la pestaña. Falta correr `f12` en el navegador (Playwright).
- [x] T28. La retoma desde el factor guardado se ve en 2.4, y las entradas de la calibración y su informe se descargan
  Cerrada (09-12) con la e2e completa sobre la integración de la 1.0: `npx playwright test -c test/e2e/playwright.config.mjs` 37 pasadas, 0 fallidas, 0 omitidas (`sin_omitidas.mjs` sale con 0); `f11_calibracion.e2e.mjs` cancela un ajuste, lo relanza, ve la retoma desde su factor en 2.4 y descarga sus entradas (antes fallaba por el formato del número y por los PUT de opciones fuera de orden, corregidos en `guardadoOrdenado.ts`).
      desde el resultado del ajuste (`AjusteCabecera.tsx`). (RF-57)
      Hecho cuando: `frontend/test/e2e/f11_calibracion.e2e.mjs` cancela un ajuste, lo vuelve a lanzar, ve la retoma y
      descarga sus entradas.
      Avance del 2026-12-09: el plan lleva la retoma de cada alimentador (`ajustes[].retoma`) y 2.4 la dice junto a él;
      el resultado del ajuste nombra el libro de entradas (`entradas`, `nombre_libro_de_entradas`) y la caja ofrece
      descargarlo con los informes. `pytest -q tests/test_ajuste_cabecera_web.py -k 028_rf57` (cancelar, retomar con el
      factor guardado y descargar las entradas) y `f11` reescrito (cancela por el fichero, relanza, ve «Sigue desde el
      factor de escala 1,25» y descarga entradas e informe). Falta correr `f11` en el navegador (Playwright).
- [x] T29. El banco del operador en fase-neutro, a su tensión de línea en la variación de operación. (RF-58)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k rf58` en verde con 10; 13,8; 22,9 y 33 kV. Hecho el 2026-12-07:
      rojo con HEAD (sin corrección) y verde; en DIgSILENT entra con la recalibración de PA111 (T24).
- [x] T30. El equipo del operador nuevo frente al «Caso base» se revisa aunque no tenga variación propia. (RF-59)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k rf59` en verde. Hecho el 2026-12-07: rojo sin la lectura
      frente al «Caso base» (``revisados: 0``) y verde.
- [x] T31. Un intento de calibración que tocó DIgSILENT y no quedó quita la huella de la guardada. (RF-60)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py -k rf60` en verde. Hecho el 2026-12-07: verde; sin el
      arreglo la huella se quedaba y AL209 y PA217 se saltaban («ya está calibrado… no se repite»).
- [x] T32. La orden de un solo alimentador de un sistema tampoco recalibra lo que tiene la misma huella. (RF-47)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py -k rf47` en verde. Hecho el 2026-12-10:
      `_varios_en_el_proyecto` en `services.py`; antes miraba cuántos pedía la orden y Nasca recalibró NA205.
- [x] T33. La calibración de antes de las reglas de hoy no está al día aunque tenga la misma huella. (RF-61)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf61` en verde. Hecho el 2026-12-12: `calibracion_vigente`
      y `fijas_liberadas_en_disco` en `services.py`; en DIgSILENT, la recalibración de Nasca del 12-12 (corrida
      20261212T051318) rehízo LL202 y NA205 y las 13 calibraciones quedaron al día en el trabajo f8b0303aee57.
- [x] T34. Los tramos del conversor no cuentan como del operador en el escaneo. (RF-62)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k rf62` en verde. Hecho el 2026-12-12.
- [x] T35. El dato mal escrito de un equipo del operador se corrige en una recalibración, y el alimentador se
      recalibra aunque su huella sea la misma. (RF-63)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k rf63` pasa. Hecho el 2026-12-12.
- [x] T36. El banco con tensión nominal distinta de la de su barra se pone a la de su barra. (RF-64)
      Hecho cuando: `pytest -q tests/test_escaneo.py tests/test_capacitor_canonical.py -k rf64` pasa. Hecho el 2026-12-12.
- [x] T37. El equipo de una etapa del operador se corrige en ella, y las `Operacion_` sin efecto se retiran. (RF-65)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k rf65` pasa. Hecho el 2026-12-12.
- [x] T38. [DIgSILENT] Ica: los bancos EBCIN114 en 6 kV corregidos a 10 kV y bien grabados. (RF-63, RF-64, RF-65)
      Hecho cuando: el escaneo de Ica corrige EBCIN114 y los escaneos siguientes ya no hallan nada que corregir.
      Cerrada el 2026-12-12 con Ica (espacio f6b40a93fb374062, `datos/espacios/f6b40a93fb374062/runs`): en la corrida 20261212T163604-74a918fdb78a,
      `escaneo_1c4b96576292.json` corrige EBCIN114_1 y EBCIN114_2(1) («6 kV … fase-neutro … se pone la de su barra,
      10 kV») e IN112 recalibra «OK, 5 flujos, desvío +0.03%, validación VALIDO»; en la 20261212T184326-f306d615e426,
      `escaneo_20b15f99ece3.json` los corrige en la etapa «EBC» del operador y retira `Operacion_20261212_170041`, y
      `escaneo_6b2a07a70299.json` (IN112, IN114) y el de la corrida 20261212T215028-448799149276 ya no corrigen nada.
