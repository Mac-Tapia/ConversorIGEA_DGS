# Tareas 101

- [x] T1. Selección de las SED que se cambian solas, sin repetir lo aplicado. (RF-1, RF-4, RF-6, RF-12)
      Hecho cuando: `pytest -q tests/test_transformadores_automaticos.py` en verde.
- [x] T2. Rondas de cambio y recalibración dentro de la calibración aplicada, con su Registro y su resultado. (RF-2, RF-3,
      RF-5, RF-7, RF-8, RF-9, RF-10, RF-11, RF-13)
      Hecho cuando: `pytest -q tests/test_transformadores_automaticos.py` en verde.
- [x] T3. [DIgSILENT] Calibración de CA191 + CHN192 desde la web: termina válida y sin `iopt_lev`, sin pulsar ningún
      botón. (RF-2, RF-3)
      Hecho cuando: el informe de la última ronda da `cuadrado` y la relectura de las cargas cuadra.
      Evidencia (2026-11-10), proyecto de prueba nuevo `20261110-213621_CSG_TXT_2c220c91_1_CHN10` (espacio de prueba
      3a975e2f78834bb4, misma entrega de octubre que el del operador), por la web con `tools/sistema_web.py`: con los
      transformadores del archivo (SE20701 de 50 kVA con 1 506 kVA de cliente), la calibración puso en «Sin proyecto» los 6
      de la ficha NTP 370.400 (SE20701 3 × 630 kVA, SE20730 400 kVA…), sin pulsar nada; CA191 +0,39 % y CHN192 +0,36 %,
      VALIDO, `cuadrado`, sin remedios ni `iopt_lev`; las 194 cargas consumen lo escrito. El «Caso base» conserva los
      50 kVA y «Sin proyecto» los tiene en la variación `SED_NTP_` (sonda de solo lectura sobre el proyecto de prueba
      anterior, `20261110-211207_…`, con la misma calibración). Al hacerlo apareció RF-14: el cambio no quedaba en el informe (T4).
- [x] T4. Los transformadores de la primera pasada quedan en el informe que vale. (RF-14)
      Hecho cuando: `pytest -q tests/test_transformadores_automaticos.py` en verde y el informe de la T3 los lista con su
      aviso (083:RF-31).
- [x] T5. MEJ10-FIJAS (orden del usuario del 20-11): la propuesta de la ficha parte de los kVA de la fuente del grupo y anota la reconstrucción. (RF-15)
      Hecho cuando: rojo por aserción sobre 2f9de358 y verde con `tests/test_ajuste_cabecera_guion.py -k rf15`; la corrida en DIgSILENT la decide d8.
      Hecho el 2026-11-20 (d8, cierre de la fila gSIG por orden del usuario «nada abierto»): rojo D:/csg/PM_IMPL/MEJ10_FIJAS/rojo.log (test_101_rf15_la_propuesta_parte_de_los_kva_del_grupo_de_la_fuente); verde ídem; verde integrado del hueco de MEJ567 sobre c4326366 (D:/csg/PM_IMPL/MEJ567/verde_20261120_163024.log, 2423 passed, rc=0;
      npm_test_20261120_163024.log y e2e_20261120_163024.log) y la puerta gSIG que integra esta casilla (0 fallidas, 0 omitidas).
- [x] T6 TRANSFORMADORES-DEL-ARCHIVO (27-11). Recalibrar sin los transformadores de una calibración anterior. (RF-16)
      Hecho cuando: `tests/test_ajuste_cabecera_guion.py` y `tests/test_ajuste_cabecera_web.py` (101:RF-16) en verde
      con su rojo por aserción, y LL202 y LL203 recalibrados desde la web con la casilla. Hecho el 2026-11-27
      (evidencia en el commit que lo integra).
- [x] T7 SISTEMA-WEB-PROYECTO-EXISTENTE (27-11). `--proyecto` y `--transformadores-del-archivo` en `sistema_web.py`. (RF-17)
      Hecho cuando: `tests/test_sistema_web.py` (101:RF-17) en verde con su rojo por aserción. Hecho el 2026-11-27
      (evidencia en el commit que lo integra).
- [x] T8 RETIRADA-SELECTIVA (27-11). Lo del operador dentro de SED_NTP_ se conserva. (RF-18)
      Hecho cuando: `tests/test_ajuste_cabecera_guion.py` (101:RF-18) en verde con su rojo por aserción, y LL203
      recalibrado conservando su regulador. Hecho el 2026-11-27 (evidencia en el commit que lo integra).
- [x] T9 AGRANDADOS-AUTOMATICO [DIgSILENT] (27-11). Se detectan solos y se restituyen comprobando los kVA. (RF-19, RF-18)
      Hecho cuando: `tests/test_ajuste_cabecera_guion.py` (101:RF-18, RF-19) en verde con su rojo por aserción, y LL203
      recalibrado en DIgSILENT con sus transformadores en los kVA del archivo y su regulador conservado.
      Hecho el 2026-11-27 en DIgSILENT (20261126-082314_CSG_TXT_LL203, informe ajuste_cabecera_aplicacion_f9c157515b8e):
      VALIDO con desvío −0,33 %; pérdidas de 1 072 a 659 kW y factor de escala de 0,034 a 0,089; solo el grupo de
      SE80083 queda sobre el kVA del archivo (2 × 630 kVA por SED, su ficha); el regulador sigue en SED_NTP_.
- [x] T10 LOS-QUE-NO-SE-CALIBRAN (07-12). Tras restituir los transformadores de todo el proyecto, los alimentadores que
      no se calibran toman el de su ficha donde su demanda no cabe. (RF-20)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_guion.py -k rf20` en verde. Hecho el 2026-12-07: verde; sin la
      función, la prueba falla.
- [x] T11 RECALIBRACION-SIN-CAMBIOS-FISICOS (07-12). La recalibración solo escala demandas. (RF-21)
      Hecho cuando: `pytest -q tests/test_recalibracion_sin_cambios_fisicos.py` en verde con su rojo. Hecho el
      2026-12-07: rojo sobre 36f7f003 (sin `sin_cambios_fisicos`) y verde (registros fuera de git en el scratchpad).
- [ ] T12 [DIgSILENT] Pisco recalibrado con las máximas actualizadas sin cambiar transformadores ni bancos. (RF-21)
      Hecho cuando: la corrida de `tools/sistema_web.py` deja la variación `SED_NTP_` y los bancos como estaban (sonda
      antes y después) y su informe dice «solo se escalan las demandas».
      Avance (09-12, con la evidencia existente; no se vuelve a correr): la recalibración de Pisco del 07-12
      (`datos/registros/puertas/puertas_0612/sistema_pisco_0712_pampa.log`) existe, pero no hay sonda de transformadores
      y bancos antes y después, y su registro no dice «solo se escalan las demandas». Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún informe de calibración de los
      espacios de Pisco y de los sistemas lleva `sin_cambios_fisicos` ni el aviso «Recalibración: solo se escalan las
      demandas …» que escribe `tools/ajuste_cabecera_pf.py` (101:RF-21), y no hay sonda de transformadores y bancos
      antes y después. No se cierra.
