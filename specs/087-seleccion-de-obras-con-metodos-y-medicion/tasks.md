# Tareas — Spec 087

Lee: `specs/087-seleccion-de-obras-con-metodos-y-medicion/spec.md` y `plan.md`.

- [x] T1. Parada bayesiana pura: posterior, decisión de parar y resumen. (RF-7, RF-8, RF-9)
      Hecho cuando: `pytest -q tests/test_seleccion_bayesiana.py` en verde.
- [x] T2. La parada bayesiana en la evaluación con sorteos de `tools/obras_pf.py`. (RF-8, RF-9)
      Hecho cuando: `pytest -q tests/test_seleccion_bayesiana.py tests/test_obras_pf_guion_042.py` en verde.
- [x] T15. Base de «Sin proyecto» una vez por trabajo. (RF-28)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py` en verde.
- [x] T3. Tandas por oráculo en la escalera por alimentador, con caída a DIgSILENT. (RF-1, RF-2, RF-3, RF-4, RF-6)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py` en verde.
- [x] T4. El oráculo con los tramos sobrecargados. (RF-5)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py` en verde.
- [x] T5. Optuna, Pareto, menor costo y pérdidas con Markov en esa selección. (RF-10, RF-11, RF-12, RF-13)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py` en verde.
- [x] T16. Margen de demanda con el oráculo e interruptor del método. (RF-29, RF-30)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py tests/test_planeamiento_etapas.py` en verde.
- [x] T6. Árbol de decisión y proceso de decisión de Markov por etapas. (RF-14, RF-15, RF-16)
      Hecho cuando: `pytest -q tests/test_planeamiento_etapas.py` en verde.
- [x] T7. Conjunto de variantes medidas y clasificador con su puerta. (RF-17, RF-18, RF-19, RF-20)
      Hecho cuando: `pytest -q tests/test_modelo_obras.py` en verde.
- [x] T8. Fila de medición de cada «Con proyecto», con recursos y resultados. (RF-21, RF-22)
      Hecho cuando: `pytest -q tests/test_medicion_obras.py` en verde.
- [x] T9. Comprobación de normas de diseño de cada obra. (RF-23, RF-24)
      Hecho cuando: `pytest -q tests/test_medicion_obras.py` en verde.
- [x] T10. Contraste entre versiones y métodos, con `tools/medir_mejora.py`. (RF-25, RF-26, RF-27)
      Hecho cuando: `pytest -q tests/test_medicion_obras.py tests/test_inventario.py` en verde.
- [x] T11. Los módulos nuevos en `CODIGO_FUENTE.md`, el manual y la tabla de `CLAUDE.md`. (Todos)
      Hecho cuando: `pytest -q tests/test_inventario.py tests/test_trazabilidad_specs.py` en verde.
- [x] T21. Solo las cumplidoras del oráculo y una tanda de cercanas; si no cumplen, a la obra integral. (RF-39, RF-40)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py` en verde.
- [x] T22. Lo que el oráculo no calcula (paso a 22,9 kV) lo mide DIgSILENT antes de transferir. (RF-41)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T23. Ninguna variante deja barras aisladas. (RF-42)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T24. La memoria del oráculo acotada. (RF-43)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T25. La obra elegida se aplica siempre. (RF-44)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T26. Confirmación conjunta del sistema y obra rehecha solo donde falla. (RF-45, RF-46, RF-47)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T27. [DIgSILENT] Pisco entero confirmado junto, con su resultado anotado. (RF-45)
      Hecho cuando: la confirmación conjunta de Pisco queda en el informe del trabajo.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T28. El déficit previo también pasa por el oráculo. (RF-48)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T29. La regla de la máxima solo cerca del criterio de los sorteos. (RF-49)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_integrales.py` en verde.
- [x] T30. Sin reutilizar evaluaciones de otro código o con errores. (RF-50)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T31. Pérdidas sin doble cuenta, red releída tras una variante y sin elegir lo que dio error. (RF-51)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T32. La transferencia desde la barra más cercana a cada vecino. (RF-52)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T33. Solo vecinos que operan. (RF-53)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T34. Zona pequeña sola a alimentador nuevo, y obra integral directa. (RF-54)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T35. Bancos candidatos en todas las barras de media del alimentador, filtradas por el oráculo. (RF-55, RF-56, RF-57)
      Hecho cuando: `pytest -q tests/test_optimizacion_oraculo.py tests/test_seleccion_por_oraculo.py tests/test_obras_pf_guion.py` en verde.
      Hecho el 2026-11-06: 145 aprobadas. Falta verlo en DIgSILENT con AL299 y Cemento Cliente K (T13 cubre la medida).
- [x] T17. Transferencia y traslado como escalones de la escalera, reutilizando `construir_enlace` y `construir_migracion`. (RF-31, RF-32, RF-33)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T18. Alimentador nuevo con su celda en DIgSILENT, a partir de `construir_expreso`. (RF-34, RF-35)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T19. Costos de celda y de km desde los módulos del libro CAPEX, con su fila citada o por confirmar. (RF-36, RF-37)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T20. Área propuesta de cada alimentador nuevo. (RF-38)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py` en verde.
- [x] T12. [DIgSILENT] Escalera de referencia en Pisco, con su fila de medición. (RF-21, RF-22, RF-23)
      Hecho cuando: hay fila con método escalera y su resultado por alimentador.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T13. [DIgSILENT] Pisco con el oráculo, sobre el mismo estado, y contraste con T12. (RF-1, RF-25)
      Hecho cuando: `tools/medir_mejora.py` da las diferencias de tiempo, obras y normas.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T14. [DIgSILENT] Un sistema de otra empresa con el método nuevo. (RF-1, RF-24)
      Hecho cuando: cada alimentador con cargas nuevas termina con obra medida o «ya cumple».
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T36. El avance de la selección con el oráculo y su cancelación. (RF-58)
      Hecho cuando: `seleccion_por_alimentador` da una línea por alimentador y por bloque, y el aviso puede cortar.
      Cerrada el 2026-11-25: rojo válido por aserción y verde en `tests/test_seleccion_por_oraculo.py`.
- [x] T37. El oráculo y DIgSILENT en paralelo: cada alimentador se confirma en cuanto se elige. (RF-59)
      Hecho cuando: `_SeleccionEnCurso` entrega cada alimentador a la escalera mientras el oráculo sigue, y el
      oráculo se usa por turno.
      Cerrada el 2026-11-25: rojo válido por aserción y verde en `tests/test_seleccion_por_oraculo.py`.
- [x] T38. DIgSILENT confirma cada alimentador con las cargas nuevas de todos activas. (RF-60)
      Hecho cuando: `escalera_por_alimentador` pasa todas las cargas aplicadas a cada confirmación y aplicación.
      Cerrada el 2026-11-25: rojo válido por aserción y verde en `tests/test_seleccion_por_oraculo.py`.
- [x] T39. Verificar las obras antes de la conjunta, no retirar la aprobada y no repetir una ronda igual. (RF-61)
      Hecho cuando: `confirmar_conjunto` dice qué falta, la ronda la vuelve a aplicar y para con la misma respuesta.
      Cerrada el 2026-11-25: rojo válido y verde en sus pruebas.
- [x] T40. La etiqueta factible del modelo de obras, los bancos una sola vez, la corrección desde la fuente con la
      carga de las líneas, y la tensión mínima de las barras juzgadas. (RF-62, RF-63, RF-64, RF-65, RF-66, RF-67, RF-68, RF-69)
      Hecho cuando: `pytest -q tests/test_oraculo_precision_087.py tests/test_modelo_obras.py tests/test_seleccion_por_oraculo.py`
      en verde, con el rojo de cada aserción guardado antes.
      Cerrada el 2026-12-03: rojo por aserción y verde en `tests/test_oraculo_precision_087.py` (registros fuera de git,
      `rojo_A..D.log` y `verde_A..D.log` de la card oraculo-precision-087). En el grafo de Pisco el sesgo medio del oráculo
      sin corregir pasa de +0,0351 a +0,0222 p.u. con RF-66; con RF-67, 2 613 barras por proporción y 705 por diferencia,
      sin tope (antes 487 corregidas y 349 en el tope).
- [x] T41. [DIgSILENT] El acuerdo del oráculo con DIgSILENT en «factible», por sistema. (RF-62, RF-66, RF-67, RF-68)
      Hecho cuando: en el «Con proyecto» de al menos un sistema, por la web, el oráculo y DIgSILENT coinciden en
      «factible» en al menos el 95 % de las variantes medidas, contado con las filas nuevas de `variantes_medidas.jsonl`.
      Cerrada el 2026-12-06 en Pisco «Con proyecto» por la web (trabajo 39bf4183b453, rc=0): las 19 filas nuevas (161 a
      179) coinciden, 100 % (Wilson inferior 0,83), sin falsos factibles; las 19 las rechazan los dos. Evidencia fuera
      de git: `087_T41.md` con el registro de la corrida.
- [x] T42. La conjunta que no converge aísla sus cargas, y la ronda va solo a sus alimentadores o pide corregir la
      carga. (RF-70, RF-71, RF-72)
      Hecho cuando: `pytest -q tests/test_conjunto_no_converge.py` en verde con su rojo por aserción.
      Cerrada el 2026-12-03: rojo por aserción y verde (registros fuera de git, `rojo_087.log` y `verde_nuevas.log` de
      la card cargas-ubicacion-y-conjunto, en `D:/csg/PM_IMPL/UBICACION/`).
- [x] T43. Solo la confirmación conjunta, desde la web y desde `tools/sistema_web.py`. (RF-73)
      Hecho cuando: `pytest -q tests/test_conjunto_no_converge.py -k rf73` en verde con su rojo por aserción.
      Cerrada el 2026-12-03: rojo por aserción y verde (los mismos registros de T42).
- [x] T44. El oráculo se lee sin la obra que la escalera aparta. (RF-74)
      Hecho cuando: `pytest -q tests/test_optimizacion_oraculo.py tests/test_seleccion_por_oraculo.py -k rf74` en verde
      con su rojo por aserción.
      Cerrada el 2026-12-05: rojo por aserción sin el arreglo (la obra vieja activa al leer el grafo; `comparar` no
      llega al oráculo) y verde con él; los dos ficheros enteros en verde (25 y 34). Diagnóstico con lo guardado de la
      corrida de PA217 del 03-12 (`oraculo_datos` con `Obra_terna_PA217` activa; `escalera_evaluar` con ella apartada y
      «la carga nueva en NODE_T_SU-443… queda a 0,932 p.u.»). T41 sigue abierta: hace falta la corrida nueva.

- [x] T45. Cada tanda medida se guarda al medirse, no al final del trabajo. (RF-75)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k guardado_aunque` falla por aserción sin el
      arreglo y pasa con él, y `tests/test_seleccion_por_oraculo.py` y `tests/test_modelo_obras.py` siguen en verde.
      Cerrada el 2026-12-06: rojo por aserción (0 filas en disco tras caer en la segunda tanda) y verde (41 passed),
      `datos/registros/puertas/puertas_0612/medidas/{rojo,verde}_087_rf75.log`.
