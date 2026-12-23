# Tareas — Spec 039

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

- [x] T1. `criterio_fijas` en el plan del ajuste y en `demanda_clientes`; bloqueo sin el registro
      coincidente, con el periodo de la misma fecha; criterio en el informe. (RF-1 a RF-4, RF-6)
      Hecho cuando: `pytest -q tests/test_tabla_en_el_instante.py tests/test_ajuste_cabecera_web.py` en verde.
      Hecho el 2026-10-31: `solo_instante` en `registros_de_maxima` (hoja sin el instante → `None`),
      `criterio` en el cruce y `criterio_fijas` en el plan (`FIJAS_SIN_REGISTRO_COINCIDENTE`), en
      `recalibrar_sistema` y en el informe del guion; 57 + 8 + 16 pruebas en verde.
- [x] T2. `comparar_criterios_fijas` en el servicio, con su ruta. (RF-5)
      Hecho cuando: `pytest -q tests/test_tabla_en_el_instante.py` en verde con un libro sintético.
      Hecho el 2026-10-31: reutiliza la tabla (`_clientes_en_sus_maximas`) con los dos criterios;
      la calibración guardada lleva ahora la cabecera simulada y los kvar de los bancos, de donde
      sale la Q de la red; `POST /demanda/clientes/comparar` como trabajo del motor.
- [x] T3. Web: selector del criterio, botón y tablas de la comparación; `--criterio-fijas` en
      `tools/sistema_web.py`. (RF-1, RF-5)
      Hecho cuando: `npm run build` sin errores y la comparación de NA293 vista en el navegador real.
      Hecho el 2026-10-31: un solo `SelectorCriterio` (2.3 y «Recalibrar»), «coincidente» por
      defecto; `--criterio-fijas` en `sistema_web.py` y en la recalibración rápida. En el navegador,
      NA293 con septiembre de 2026 (máxima 29/09 15:30, 10 043 kW y 1 777 kvar): «máximo del mes»
      7 707,5 kW y 3 725,5 kvar; «coincidente» 6 505,9 kW y 2 906,1 kvar; red y bancos −278,1 kvar
      del último informe; quedan −851,1 y −1 670,4 kvar para las escaladas.
- [x] T5. Criterio por alimentador: `criterio_por_alimentador` en el cruce, en el plan y en `sistema_web.py`
      (`--maximo-mes COD…`), y el desplegable en 2.3 y en «Recalibrar». (RF-7, RF-8)
      Hecho cuando: `pytest -q tests/test_tabla_en_el_instante.py tests/test_ajuste_cabecera_web.py tests/test_escaneo.py`
      en verde, `npm run build` sin errores y el desplegable comprobado en el navegador real.
      Hecho el 2026-11-05: 88 pruebas en verde, `npm run build` sin errores; en el navegador, el desplegable en 2.3 y en
      «Recalibrar» de Pisco.
- [x] T6. Cliente a su máxima en el servidor: los dos valores y la diferencia en la tabla, la selección guardada en el
      espacio (`PUT /demanda/clientes/a-su-maxima`), `a_su_maxima` en el cruce, en el plan del ajuste, en
      `RecalibrarIn` y en `sistema_web.py --a-su-maxima`, y la lista en el informe del guion. (RF-9, RF-10, RF-12,
      RF-14 a RF-16, RF-18 a RF-22)
      Hecho cuando: `pytest -q tests/test_fijas_a_su_maxima.py tests/test_tabla_en_el_instante.py tests/test_ajuste_cabecera_web.py
      tests/test_q_con_bancos.py tests/test_sistema_web.py` en verde.
      Hecho el 2026-11-07: 11 pruebas nuevas, que fallan todas sin el cambio; 158 en verde con las de esos ficheros
      y `tests/test_escaneo.py`.
- [x] T7. Web: columnas de los dos valores y de la diferencia, orden y filtro por la diferencia, casilla «a su máxima»
      con «Desmarcar todos», y el botón «Recalibrar con estos criterios» en 2.3. (RF-9 a RF-14, RF-17)
      Hecho cuando: `npm run build` sin errores y `pytest -q tests/test_fijas_a_su_maxima.py` en verde.
      Hecho el 2026-11-07: `npm ci && npm run build` y `tsc --noEmit` sin errores; la vista en el navegador real
      queda con la prueba en DIgSILENT (T8).
- [x] T8. [DIgSILENT] CA191_CHN192 recalibrado desde la web con un cliente a su máxima. (RF-12, RF-17 a RF-19)
      Hecho cuando: el informe de la calibración lista ese cliente con su registro, sus kW y sus kvar de máxima, la
      cabecera cuadra dentro de la tolerancia y la tabla, vista en el navegador real, muestra sus dos valores.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T4. [DIgSILENT] NA293 recalibrado con los dos criterios desde la web. (Todos)
      Hecho cuando: «máximo del mes» da 7 707,5 kW y 3 725,5 kvar de fijas y «coincidente» con
      2026-09 el registro de cada fija en el instante de su máxima de cabecera.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T9. MEJ10-FIJAS (orden del usuario del 20-11): `correccion_vigente` y `aplicar_correccion` en `aplicacion/demanda_medida.py`; `Workspace.correcciones_medidor`, `registrar_correccion_medidor` y la ruta `correccion-medidor` (GET y PUT); la tabla, el plan y la evidencia de 015:RF-73 con la corrección; el botón de la fila en `DemandaMedida.tsx`. (RF-23)
      Hecho cuando: rojo por aserción sobre 2f9de358 y verde con `tests/test_demanda_medida.py -k rf23` y `tests/test_tabla_en_el_instante.py -k rf23`, `npm test` y `npm run typecheck`; la corrida en DIgSILENT la decide d8.
      Hecho el 2026-11-20 (d8, cierre de la fila gSIG por orden del usuario «nada abierto»): rojo D:/csg/PM_IMPL/MEJ10_FIJAS/rojo.log (2 F de rf23); npm y tipos en D:/csg/PM_IMPL/MEJ567/npm_test_20261120_163024.log y
      D:/csg/PM_IMPL/MEJ567/checklist.txt.tsc; verde integrado del hueco de MEJ567 sobre c4326366 (D:/csg/PM_IMPL/MEJ567/verde_20261120_163024.log, 2423 passed, rc=0;
      npm_test_20261120_163024.log y e2e_20261120_163024.log) y la puerta gSIG que integra esta casilla (0 fallidas, 0 omitidas).
- [x] T10. MEJ27-FIJAS (orden del usuario del 21-11): `_energia_de_un_dia` con días completos del mes; `registros_atipicos`, `cabecera_estable`, `diagnostico_fija_imposible` y `MOTIVOS_QUE_LIBERAN` en `dominio/ajuste_cabecera.py`; `_evidencia_fijas` con el diagnóstico, `_corregir_fila_automaticamente`, `_escalar_fila` y `_reparar_registro_excluido` en la web, y `registrar_correccion_medidor` con `origen` y `evidencia`; el guion libera las fijas imposibles y sigue. (RF-24, RF-25)
      Hecho cuando: rojo por aserción sobre e98f3f89 y verde con `tests/test_fijas_imposibles.py`, las vecinas y las de gobierno (D:/csg/PM_IMPL/MEJ27_FIJAS/).
- [x] T11. [DIgSILENT] La corrida A del bloque del 20-11 (cuatro alimentadores de dos SET, por `tools/sistema_web.py` sobre la copia del espacio) repetida sin la corrección manual del medidor: el conversor deduce solo el FM (origen `automatico`) y los cuatro quedan válidos con `VERIFICADO_PERSISTENCIA`. (RF-24, RF-25)
      Hecho cuando: el informe de la corrida dice la corrección automática con su evidencia y ningún alimentador con `FIJA_A_REVISAR` ni rc=2; la orden está en D:/csg/PM_IMPL/MEJ27_FIJAS/HANDOFF.md.
      Hecho el 2026-11-21 (implementador de d8, wt_d8_fijas27 = e98f3f89 + MEJ27, web propia 8794 sobre la copia del espacio del bloque DIgSILENT): la corrida A del 20-11 repetida sin ninguna corrección manual del medidor (las 4 retiradas de la copia, con respaldo). El conversor dedujo solo el FM (×0,3000, origen `automatico`, con su evidencia: FM 545,4545 → 1818,1818, energía ×3,82 y cabecera ×0,89) y los cuatro alimentadores quedaron válidos en 6 flujos con `VERIFICADO_PERSISTENCIA`, sin `FIJA_A_REVISAR` y rc=0. Evidencia: D:/csg/PM_IMPL/MEJ27_FIJAS/corrida_039_T11/.
- [x] T12. La corrección del medidor de cabecera, en el espacio y al leer la cabecera. (RF-26)
      Hecho cuando: `tests/test_demanda_medida.py` y `tests/test_tabla_en_el_instante.py` (039:RF-26) en verde con su
      rojo por aserción; el control «Corregir un medidor de cabecera» en 2.2, con `tsc` y `npm run build`.
      Hecho el 2026-11-26: rojo `D:/csg/PM_IMPL/CORRECCION_CABECERA/rojo.log`; verde 185 passed (`verde.log`).
- [x] T13. El alimentador que mide más que la barra de su SET: aviso y escala propuesta con su botón. (RF-27)
      Hecho cuando: `tests/test_demanda_medida.py` y `frontend/test/escalaPropuesta.test.mjs` (039:RF-27) en verde con su
      rojo por aserción, `tsc` y `npm run build`, y con el libro real de Llipata L-LL122 sale con la escala 0,1 propuesta.
      Hecho el 2026-11-27 (evidencia en el commit que lo integra).
- [x] T14. La fija que hace la mayor parte de la energía no se libera por pocos registros. (RF-28)
      Hecho cuando: `tests/test_ajuste_cabecera.py` (039:RF-28) en verde con su rojo por aserción. Hecho el
      2026-11-27 (evidencia en el commit que lo integra).
- [x] T15. La fija marcada «a su máxima» no se libera y gana al cambio a mano. (RF-29)
      Hecho cuando: `tests/test_fijas_imposibles.py` y `tests/test_ajuste_cabecera_guion.py` (039:RF-29) en verde con su
      rojo por aserción, y PA217 recalibrado desde la web con SE30940 a su máxima. Hecho el 2026-11-27 (evidencia en el
      commit que lo integra).
- [x] T16. `--corregir-cabecera` en `sistema_web.py`. (RF-30)
      Hecho cuando: `tests/test_sistema_web.py` (039:RF-30) en verde con su rojo por aserción. Hecho el 2026-11-27
      (evidencia en el commit que lo integra).
- [x] T17. «A su máxima» con la máxima de todo el año. (RF-31)
      Hecho cuando: `tests/test_tabla_en_el_instante.py` (039:RF-31) en verde con su rojo por aserción, y PA217
      recalibrado desde la web con SE30940 a su máxima del año. Hecho el 2026-11-27 (evidencia en el commit que lo integra).
- [x] T18. La máxima del año en su columna de la tabla cruzada. (RF-32)
      Hecho cuando: `tests/test_tabla_en_el_instante.py` y `frontend/test/obrasEstadoActual.test.mjs` (039:RF-32) en verde
      con su rojo por aserción, `tsc` y `npm run build`. Hecho el 2026-11-27 (evidencia en el commit que lo integra).
- [x] T19. Tolerancia de medida, registros de maniobra, alimentador dedicado y reasignación solo con una fuente.
      (RF-33, RF-34, RF-35, RF-36)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k "rf33 or rf34 or rf35 or rf36"` en verde con su rojo
      por aserción en la base, y las pruebas de la 039 en verde.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/039_rf33_36_rojo.log; verde las de la 039
      y las 563 del ajuste y la demanda medida. Con los libros reales de julio (D:/csg/PM_IMPL/039_ica_verde_real.log)
      los seis clientes de Ica que se «proponían» a otro alimentador quedan: tres sin exceso (tolerancia y maniobra), dos
      dedicados a escala 1 y uno fijo por RF-28; ninguna propuesta sin fuente.
- [x] T20. [DIgSILENT] El sistema Ica calibrado por la web sin fijas liberadas por estas causas. (RF-33 a RF-36)
      Hecho cuando: la calibración de Ica con la máxima de cada alimentador deja los clientes dedicados y los de maniobra
      a escala 1 en su SED, sin propuestas de reasignación sin fuente, con su evidencia cliente a cliente.
      Cerrada el 2026-12-05 con la calibración de Ica por la web del 04-12 (30 de 30 válidos, máxima propia de 2026,
      fijas coincidentes): 244 de 245 fijas a escala 1 (la otra, en 0 kW por su EA del mes en 0 kWh); los dedicados
      SM119 y SM220 con su medida a escala 1 (RF-35); 0 propuestas de reasignación. Las 4 fijas liberadas de SL142
      superan la cabecera en cientos de registros por decenas de kW: no son de tolerancia, maniobra ni dedicado (RF-33
      a RF-36), sino la hipótesis de un TC distinto, con su acción. Evidencia fuera de git (`039_T20.md`).
- [x] T21. La fija coincidente con la ventana de la cabecera y el alimentador con todas sus SED fijas. (RF-37, RF-38)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k "rf37 or rf38"` en verde con su rojo por aserción en la
      base, y en la T20 los alimentadores dedicados de Ica válidos con sus fijas a escala 1.
      Hecho el 2026-12-01: rojo por aserción en la base (3 019,2 kW, el registro, frente a 3 386,6 kW, la media de la
      hora) en D:/csg/PM_IMPL/039_rf37_38_rojo.log; verde las 1 243 del cuadre, el reparto, el guion y la demanda.
- [x] T22. Las correcciones de los medidores en un registro común de la empresa, leídas por toda calibración. (RF-39)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k rf39` en verde con su rojo por aserción en la base, y la
      calibración del sistema Nasca por la web con L-LL122 y L-LL123 corregidos.
      Código y prueba hechos (`dominio/correcciones_empresa.py`, con la regla del perfil y el factor 1 por defecto de
      RF-56 y RF-57, T34 y T35); falta solo la calibración de Nasca en DIgSILENT.
      Cerrada (09-12): la nota de avance anterior miraba solo las correcciones del espacio; las de L-LL122 y L-LL123
      (×0,1 en valor absoluto, desde 2026-01) están en el registro común de la empresa
      (`datos/bases_de_datos/empresa/<clave>_correcciones.json`, `correcciones_cabecera`, del 26-11 y 01-12), no en el
      espacio de los sistemas, que solo tiene las de L-LL124 y B-LL1T1. La recalibración de Nasca por la web del 04-12
      (n.º 1, 06:58, plan `ajuste_cabecera_9ca1b9e41c47_3` y `_4` del espacio f6b40a93…) las leyó: LL202 con L-LL122 a
      929,6 kW (el registro en bruto del libro, 9 341 kW, el 09-01 a las 20:30) y LL203 con L-LL123 a 3 255,5 kW (en
      bruto 32 763 kW, el 26-01 a las 15:30), los dos VÁLIDO en DIgSILENT con su cabecera en 930,2 y 3 269,3 kW
      (`runs/20261201T184605-831781befd8e/salida/ajuste_cabecera_aplicacion_9ca1b9e41c47_3.json` y `_4`); el cuadre del
      07-12 en DIgSILENT los da en 930,1 y 3 255,4 kW
      (`datos/registros/puertas/puertas_0612/sistema_nasca_0712c.log`). `pytest -q tests/test_fijas_imposibles.py -k
      rf39`: 1 pasada sobre el árbol de integración del 09-12.
- [x] T23. El alimentador de solo fijas vale con la diferencia de medidores dicha, y el dedicado con escaladas al
      mínimo no se invalida por ellas. (RF-40)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k rf40` en verde con su rojo por aserción en la base.
      Cerrada el 2026-12-01: rojo por aserción (imposible y ESCALADAS_CASI_CERO) y verde.
- [x] T24. Dedicado desde el 90 % de fijas; el fallo del reparto no invalida a los demás y el sistema sigue a «Con
      proyecto» sin los que no valen. (RF-41)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py tests/test_sistema_web.py -k rf41` en verde con su rojo
      por aserción en la base.
      Cerrada el 2026-12-01: rojo por aserción y verde.
- [x] T25. Equivalencia dudosa: el cliente dedicado que pasa su cabecera en muchos registros no calibra con esa medida.
      (RF-42)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k rf42` en verde con su rojo por aserción en la base.
      Cerrada el 2026-12-01: rojo por aserción y verde.
- [x] T26. El alimentador de la equivalencia dudosa se escribe con la demanda del archivo, no conserva la calibración de
      un intento anterior. (RF-42)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k rf42` en verde con su rojo por aserción en la base.
      Cerrada el 2026-12-01: rojo por aserción («conservan su última calibración») y verde.
- [x] T27. Un solo botón de recalibrar por la vía de 028:RF-21: «Escanear y recalibrar», en «2.5 · Recalibrar «Sin
      proyecto»», tras 2.4 y con los criterios de la tabla cruzada; se unen en él el de 2.3 y el de encima de 2.1, que
      lanzaban la misma recalibración y se veían a la vez. (RF-17, aclaración del 2026-12-03)
      Hecho cuando: `npm test` del frontend con `test/botonesSinRepetir.test.mjs` en verde y su rojo por aserción sobre
      la base, y `pytest -q tests/test_fijas_a_su_maxima.py` en verde.
      Cerrada el 2026-12-03: rojo por aserción sobre 8f7785fe («dos botones lanzaban la misma recalibración») y verde.
- [x] T28. El balance de cada medidor de cabecera antes de calibrar, y su corrección registrada sola; los bancos de una calibración con la medida errónea se retiran antes de calibrar; la máxima con horas enteras del mes; la fija sin registro del instante con su máxima del mes. (RF-43 a RF-46) Evidencia: Nasca el 2026-12-03 sobre su proyecto, 11 válidos de 11 (B-LL1T1 ×0,1 por balance, 45 bancos de LL101 retirados, LL204 recalibrado).
      Hecho cuando: `pytest -q tests/test_demanda_medida.py -k rf43` en verde y, por la web, Nasca con L-LL121 corregido
      en la máxima y LL101 recalibrado sin pérdidas imposibles.
      Avance el 2026-12-03: las dos pruebas pasan (el balance con las SED, la barra primero, sin corregir dos veces).
- [x] T29. Cada alimentador de una calibración conjunta vale por su propia validación; la anterior que cayó solo por
      otro se tiene por válida. (RF-47)
      Hecho cuando: `pytest -q tests/test_ajuste_proyecto_guion.py -k rf19` y `tests/test_comprobacion_flujo.py -k rf47`
      en verde. Hecho el 2026-12-03: rojo por aserción («FALLO_VALIDACION_NATIVA_EN_EL_PROYECTO» en F2 con un fallo de
      consumo en F1), verde con la regla; con los informes reales de Pisco del 01-12 valen 15 de 17 (fallan AL108 y PA110).
- [x] T30. Las hojas de cada libro de clientes se reconocen una vez por libro. (RF-48)
      Hecho cuando: `pytest -q tests/test_hojas_de_clientes_una_vez.py` en verde y en rojo sin el arreglo. Hecho el
      2026-12-04: rojo (2 failed) y verde con las 183 de la demanda y los clientes.
- [x] T31. La corrección que no cubre la máxima va a toda la hoja; la máxima que no pasa su balance no se calibra; el
      que rompe el flujo común se aparta y siguen los demás. (RF-49, RF-50, RF-51)
      Hecho cuando: `pytest -q tests/test_demanda_medida.py -k "rf27 or rf43 or rf49 or rf50"` y
      `pytest -q tests/test_retoma_calibracion.py -k 039` en verde. Hecho el 2026-12-04: verdes, con las 145 del cuadre.
- [x] T32. El cliente que es su alimentador toma su cabecera si su registro no la explica; parar por un imposible
      deja la Q cuadrada de los demás. (RF-52, RF-53)
      Hecho cuando: `pytest -q tests/test_sm119_dedicado.py` en verde, y la de RF-53 en rojo sin el arreglo. Hecho el
      2026-12-04: rojo (1 failed) con el código anterior y verde (3 passed), con las 101 del cuadre y la Q.
- [x] T33. El registro de la POT de una fija nunca es la fila de los títulos, y la fija imposible se libera aunque el
      kVA de su grupo sea dudoso. (RF-54, RF-55)
      Hecho cuando: `pytest -q tests/test_registro_maxima_sin_resumen.py` en verde y en rojo con el código anterior.
      Hecho el 2026-12-07: rojo con el código de la base («día día hora»; SE30480 sin liberar) y verde.
- [x] T34. Toda lectura de una hoja de medidor de cabecera aplica su corrección registrada en la empresa, sin que nadie se la pase; el pronóstico guarda su huella y se regenera si cambia. (RF-56)
      Hecho cuando: `pytest -q tests/test_correcciones_en_toda_lectura.py` en verde, con la prueba permanente de que ningún lector del conversor lee con una lista vacía.
      Hecho el 2026-12-08: `Cabecera` aplica por defecto el registro de la empresa (`dominio/correcciones_empresa.py`); el pronóstico, el crecimiento y el valle dejan de leer los LL en crudo; la web las muestra junto a la máxima y el `objetivo` del informe dice la corrección aplicada.
- [x] T35. La regla del perfil por prefijo de alimentador (por defecto factor 1), aplicada antes de la máxima y visible en la web. (RF-57)
      Hecho cuando: `pytest -q tests/test_correcciones_en_toda_lectura.py -k rf57` en verde.
      Hecho el 2026-12-08: `correcciones_por_alimentador` en el perfil de la empresa de referencia (prefijo LL, factor 0,1 y valor absoluto); el código no nombra empresas ni alimentadores.
- [x] T36. [DIgSILENT] Recalibrar un sistema con la regla del perfil y ver en el informe la corrección de cada medidor de los alimentadores con regla. (RF-56, RF-57)
      Hecho cuando: el `objetivo` de cada informe de calibración trae `correccion` y su kW es el corregido.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguno de los 29 informes de calibración del
      07 al 09-12 (`ajuste_cabecera_aplicacion_*.json` de las corridas 20261207T113247, 20261208T015139 y
      20261209T065149) ni de los 1140 planes recientes trae `correccion` en su `objetivo`. Falta recalibrar un sistema
      con la regla del perfil.
      Cerrada el 2026-12-12 con la recalibración de Nasca (corrida 20261212T051318, `ajuste_cabecera_aplicacion_deadbc7c513e_*.json`):
      LL101, LL202, LL203 y LL204 traen `correccion` («factor 0,1 y valor absoluto de P, Q y S», 28 704 registros) en su
      `objetivo`, con el kW corregido (1 983,8; 976,1; 3 418,3 y 571,5 kW con la tasa del 5 %), y cuadran en P y Q.
- [x] T41. [DIgSILENT] Recalibrar LL202 y ver sus escaladas con consumo y la cortada en 0. (RF-61, RF-62)
      Hecho cuando: la recalibración de LL202 en DIgSILENT deja todas las escaladas con consumo y su informe es VALIDO.
      Hecho el 2026-12-14 en DIgSILENT: LL202 con 80 escaladas que consumen, desvío -0,01 %, VALIDO (ajuste_cabecera_aplicacion_ed7c194f822f.json); SE70086 quedó en
      0 kW por cortada, como pide RF-62 (orden del usuario del 14-12).
- [x] T42. La fija sin consumo ni registro se reparte por su kVA como escalada, salvo la cortada, que queda en cero con
      su aviso. (RF-61, RF-62)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k cortada` en verde. Hecho el 2026-12-14: verde; en LL202
      SE70086 (cortada según la nota de facturación) quedó en 0 kW y las 80 escaladas consumen (ajuste_cabecera_aplicacion_ed7c194f822f.json).


- [x] T37. La fija en 0 se queda en 0 y se audita en 0. (RF-58)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py tests/test_auditoria_bloque.py -k rf58` en verde. Hecho el
      2026-12-12: el motivo `SIN_CONSUMO` ya no libera; la versión que liberaba (de la mañana) se retiró.
- [x] T38. [DIgSILENT] Recalibrar LL202 y ver SE70086 en 0 como fija, y su auditoría en 0. (RF-58)
      Hecho cuando: el informe de calibración de LL202 trae SE70086 entre las fijas con 0 kW y la auditoría del bloque
      no la da por fallo.
      Cerrada el 2026-12-12 con Nasca, LL202, trabajo aa7c26c4a9ac
      (`datos/registros/trabajos`): «fija 700090487 … en 0 kW en su SED SE70086: queda en
      0»; la validación final da SE70086 como fija con `correcta: true` y la auditoría del bloque
      (`cargas_pf_aplicacion_50f4839b01ee.json`) deja LL202 sin problemas.
- [x] T39. La fija en 0 se valida contra otro NIS del cliente y, si vuelve a consumir, va con su máximo siguiente.
      (RF-59, RF-60)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k "rf59 or rf60"` en verde. Hecho el 2026-12-12:
      `otro_nis_de_la_fija`, `texto_de_la_fija_en_cero`, `maximo_siguiente` y `maximo_siguiente_del_anio` en
      `aplicacion/demanda_medida.py`.
- [x] T40. [DIgSILENT] En una recalibración real, cada fija en 0 dice su otro NIS o su máximo siguiente. (RF-59, RF-60)
      Hecho cuando: el registro de la recalibración de un sistema dice, por cada fija en 0, el NIS hallado o «no
      consume», y las que vuelven a consumir quedan con su máximo siguiente y su mes.
      Cerrada el 2026-12-16 con la evidencia existente: la recalibración de LL202 del 14-12 por la web dice de su
      única fija en 0 que ningún otro NIS suyo consume y que queda en 0 (no vuelve a consumir en el año), y cuadra.
      Ninguna fija de esa corrida volvió a consumir, así que la rama del máximo siguiente no se usó.

- [x] T43. La media del mes de una fija se compara en kVA. (RF-63)
      Hecho cuando: `pytest -q tests/test_registro_maxima_sin_resumen.py -k rf63` pasa y SE41303 de Ica queda con sus
      468 kW en DIgSILENT. Hecho el 2026-12-18.

- [x] T44. El que cumple su kW vale aunque su Q medida no sea alcanzable y otro del proyecto no cuadre. (RF-64)
      Hecho cuando: `pytest -q tests/test_calibracion_imposible.py -k rf64` en verde con su rojo. Hecho el 2026-12-18.

- [x] T45. La barra se compara en el mismo registro que la máxima del alimentador. (RF-65)
      Hecho cuando: `pytest -q tests/test_demanda_medida.py -k rf65` en verde con su rojo. Hecho el 2026-12-18.

- [x] T46. Una transferencia de varios días no libera las fijas de su alimentador. (RF-66)
      Hecho cuando: `pytest -q tests/test_fijas_imposibles.py -k rf66` en verde con su rojo. Hecho el 2026-12-23.
