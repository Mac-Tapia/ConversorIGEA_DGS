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
- [ ] T41. [DIgSILENT] El acuerdo del oráculo con DIgSILENT en «factible», por sistema. (RF-62, RF-66, RF-67, RF-68)
      Hecho cuando: en el «Con proyecto» de al menos un sistema, por la web, el oráculo y DIgSILENT coinciden en
      «factible» en al menos el 95 % de las variantes medidas, contado con las filas nuevas de `variantes_medidas.jsonl`.
      Cerrada el 2026-12-06 en Pisco «Con proyecto» por la web (trabajo 39bf4183b453, rc=0): las 19 filas nuevas (161 a
      179) coinciden, 100 % (Wilson inferior 0,83), sin falsos factibles; las 19 las rechazan los dos. Evidencia fuera
      de git: `087_T41.md` con el registro de la corrida.
      Reabierta (09-12, relectura de `variantes_medidas.jsonl` de la cola de DIgSILENT, 466 filas, sin correr nada): las
      19 filas del cierre eran todas «no factible» para los dos, así que no medían el acuerdo en «factible». Con todas
      las filas nuevas desde el arreglo (087:RF-74): Pisco, filas 161 a 333, 153 de 173 de acuerdo (88,4 %, Wilson
      inferior 0,83), ninguna variante factible para los dos, 1 falso factible y 19 que DIgSILENT da por factibles y el
      oráculo no; Nasca, filas 334 a 459, 24 de 126 (19,0 %, Wilson 0,13), 102 falsos factibles; Ica, filas 460 a 466,
      4 de 7. El conjunto entero, 294 de 466 (63,1 %), 140 falsos factibles. Ningún sistema llega al 95 %.
      Falta (09-12): que el oráculo corregido (082:RF-18, bancos con sección o terna) llegue al 95 % en las filas nuevas
      de un sistema, con variantes factibles para los dos; lo daría un «Con proyecto» de Pisco o Nasca por la web tras
      integrar ese arreglo.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): depende de 082:RF-18, la concordancia del
      oráculo con sección o terna, que lleva otro agente: sin ese arreglo ningún sistema llega al 95 % en las filas
      nuevas. Fuera de este encargo; se cierra con aquella.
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

- [ ] T46. [DIgSILENT] «Con proyecto» llega convergido a la escalera: el oráculo predice qué cargas nuevas no caben y por qué,
      DIgSILENT lo confirma o las aísla, sus alimentadores suben primero la escalera (corrección física, sin ajustes del
      flujo), las que no corrige ninguna obra van a la SET nueva, las ajenas se apartan solo para medir y se devuelven con
      relectura, y lo que no puede validarse no se mide ni se da por terminado. (RF-76, RF-77, RF-78, RF-79, RF-80,
      RF-81, RF-82)
      Hecho cuando: `pytest -q tests/test_escalera_partida_no_converge.py` falla por aserción sin el arreglo y pasa con
      él, `tests/test_conjunto_no_converge.py` y `tests/test_casos_por_anio.py -k escalera` siguen en verde, y en
      DIgSILENT, por la web, el «Con proyecto» de Ica deja en el Registro las cargas que no caben y su elemento antes de la
      primera variante, sus alimentadores suben primero, ninguna variante sale «no aplicada … no converge» por cargas
      ajenas, todas vuelven activas al terminar y la confirmación conjunta converge con todas.
      Código y pruebas: 2026-12-08 (rojo y verde fuera de git, `ica_partida_rojo.log` e `ica_partida_verde.log`). Falta
      la corrida real en DIgSILENT (la hace el integrador).
      Avance (09-12, con la evidencia existente; no se vuelve a correr): las corridas de Ica del 08 y 09-12
      (`datos/registros/puertas/puertas_0612/sistema_ica_0812_cargas.log`, `sistema_ica_0912_cargas.log` y
      `sistema_ica_0912b_cargas.log`) lanzan su «Con proyecto» pero se cortaron o cancelaron antes de terminar (trabajo
      4ea682a2f54a cancelado) y no dejan en el Registro las cargas que no caben con su elemento. Falta la corrida con la
      web reiniciada.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): el último «Con proyecto» de Ica
      (`sistema_ica_0912b_cargas.log`) se cortó a las 09:35 del 09-12 en la escalera de IN113 (12 de 25), sin las
      cargas que no caben con su elemento y sin confirmación conjunta. No se cierra.

- [x] T47. [DIgSILENT] El transformador de la SED es obra de la escalera: la SED que las cargas nuevas pasan del umbral
      se propone con su ficha NTP 370.400 (≤ 80 % en máxima), compite por costo en el primer escalón, se calcula en el
      oráculo, que lo nombra como remedio de la carga que no cabe, y se aplica en DIgSILENT con su tipo y sus unidades en
      su variación; ninguna carga va a la SET nueva si una obra más barata la corrige. (RF-83, RF-84, RF-85, RF-86, RF-87)
      Hecho cuando: `pytest -q tests/test_escalera_transformador_sed.py` falla por aserción sin el arreglo y pasa con él,
      las pruebas de la escalera, las obras y el oráculo siguen en verde, y en DIgSILENT, por la web, la SED de Ica que
      no cabía queda con su transformador de ficha en «Con proyecto» y su carga no va a la SET nueva.
      Código y pruebas: 2026-12-08 (rojo y verde fuera de git, `ica_trafo_rojo.log` e `ica_trafo_verde.log`). Falta la
      corrida real en DIgSILENT (la hace el integrador).
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente: la SED de Ica con su
      transformador de ficha no consta en ningún registro. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): esa corrida de Ica no llegó a ninguna SED
      con su transformador de ficha. No se cierra.
      Cerrada el 2026-12-16 con la evidencia existente: en Ica, el cambio de transformador de las SED sobrecargadas
      entra en la escalera de SL143 e IN113.

- [x] T48. [DIgSILENT] El oráculo vuelve tras aislar DIgSILENT lo que impide converger. (RF-88)
      Hecho cuando: `pytest -q tests/test_escalera_partida_no_converge.py -k rf88` falla por aserción sin el arreglo y
      pasa con él, y en DIgSILENT un «Con proyecto» con una carga de otra corrida que no deja converger elige con el
      oráculo y confirma por tandas.
      2026-12-09: código y pruebas hechos (3 pasan); falta la corrida en DIgSILENT con la web reiniciada.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente con la web reiniciada
      (el único «confirma por tandas» es un trabajo de noviembre, anterior a RF-88). Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ninguna corrida con la web reiniciada
      después de RF-88. No se cierra.
      Cerrada el 2026-12-16 con la evidencia existente: el oráculo elige y DIgSILENT confirma cada alimentador
      (Chincha, 12-15).

- [x] T49. Revisión física en el oráculo y corrección en «Con proyecto» antes de la escalera. (RF-89, RF-90)
      Hecho cuando: `pytest -q tests/test_revision_fisica_oraculo.py -k "rf89 or rf90"` falla por aserción sin el arreglo
      y pasa con él, y `tests/test_escalera_partida_no_converge.py`, `tests/test_conjunto_no_converge.py` y
      `tests/test_optimizacion_oraculo.py` siguen en verde.
      Cerrada el 2026-12-09: rojo por aserción (7 de 7 sin el arreglo) y verde (7 de 7) en el worktree de la tarjeta
      fisico_0912; registros fuera de git, `rojo.log` y `verde.log` de la tarjeta.
- [x] T50. Una carga que impide converger y es de un alimentador con sus obras conservadas reabre su escalera o va a la
      SET nueva. (RF-91)
      Hecho cuando: `pytest -q tests/test_revision_fisica_oraculo.py -k rf91` falla por aserción sin el arreglo y pasa
      con él.
      Cerrada el 2026-12-09: con los registros de T49.
- [x] T52. Regulador y bancos en su ubicación óptima de la troncal con el oráculo, valle barra por barra, y el oráculo
      dice hasta dónde llegó su escalera. (RF-92, RF-93, RF-94)
      Hecho cuando: `pytest -q tests/test_oraculo_ubicacion_optima.py` pasa con el arreglo (sin él no existen la búsqueda del regulador ni el valle por barra),
      y `tests/test_optimizacion_oraculo.py`, `tests/test_valle.py` y `tests/test_escalera_optima.py` siguen en verde.
- [x] T57. Con una carga que no cabe, el «ninguna cumple» del oráculo en los escalones de conductor no se mide en
      DIgSILENT. (RF-100)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf100` pasa y las de la escalera y el oráculo
      Cerrada el 2026-12-12: 2 de 2 con `-k "rf96 or rf95"` (hoy RF-100); 338 de 338 en las de selección, escalera, oráculo,
- [x] T58. [DIgSILENT] Ica en la web reiniciada: la carga que no cabe pasa a la transferencia, el nivel o la SET nueva
      sin medir sus escalones de conductor. (RF-100)
      Hecho cuando: el Registro de «Con proyecto» de Ica dice, para la carga que el oráculo da por «no cabe», que
      no se miden sus escalones de conductor y sigue con la transferencia, el nivel o la SET nueva.
      Cerrada el 2026-12-12 con Ica, trabajo f49d62ae1109 (`datos/registros/trabajos`):
      l. 1374-1376 «IN112: escalón … el oráculo da sus … candidatas sin cumplir con Carga_RDP_HHUU_Lom_IN112_…, que no
      cabe en la red de hoy; DIgSILENT no las mide y la escalera sigue con la transferencia, el cambio de nivel o la SET
      nueva», y l. 1577 se elige el paso a 22,9 kV.
- [x] T54. La escalera deja de medir tandas de conductor cuando todas fallan solo por sobretensión en los sorteos.
      (RF-95)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py tests/test_escalera_optima.py -k rf95` falla por
      aserción sin el arreglo y pasa con él.
      Cerrada el 2026-12-09: con `solo_sobretension` anulada, la de la web cae por aserción (mide las tres tandas de
      terna); con ella, 36 de 36 y 147 de 147. La corrida de Nasca en curso es anterior: la web se reinicia para usarla.
- [x] T53. [DIgSILENT] En la web reiniciada, el «Con proyecto» de un alimentador con tensión baja deja en el Registro
      el regulador probado en los tramos de su troncal y los bancos en barras de la troncal, y DIgSILENT confirma la
      elegida. (RF-92, RF-93, RF-94)
      Hecho cuando: el Registro de esa corrida dice «regulador probado con el oráculo en N tramos de la troncal» y «el
      valle, barra por barra, admite bancos en …», y la elegida o la escalera de DIgSILENT acaba en cumple o en la SET nueva.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente dice «regulador
      probado con el oráculo» ni «admite bancos». Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún registro dice «regulador probado
      con el oráculo» ni «admite bancos». No se cierra.
      Cerrada el 2026-12-16 con la evidencia existente: los bancos y el regulador se prueban con el oráculo y siguen
      la escalera en Ica SM117 y TA121.
- [ ] T51. [DIgSILENT] La red de partida se corrige en físico y ninguna carga queda sin dueño. (RF-89, RF-90, RF-91)
      Hecho cuando: en DIgSILENT, por la web reiniciada, el «Con proyecto» de Ica deja en el Registro la revisión física
      del oráculo antes de la primera variante; si halla correcciones, quedan como obras con su variación en «Con
      proyecto» y DIgSILENT converge con ellas; la carga de otra corrida que impedía converger reabre la escalera de su
      alimentador (o va a la SET nueva) y la confirmación conjunta converge con todas las cargas activas.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente: la revisión física
      es del 09-12 y la web que corrió Ica no la tenía. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): la corrida de Ica del 09-12 no trae la
      revisión física del oráculo (es posterior a esa web). No se cierra.
- [x] T55. Los transformadores iguales en paralelo de una SED sobrecargada se cambian cada uno por la ficha de su parte.
      (RF-96)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_escalera_transformador_sed.py -k rf96` pasa. Hecho
      el 2026-12-12.
- [x] T56. [DIgSILENT] En Pisco, PA217 queda en norma con sus transformadores cambiados, o dice por qué no, por la web.
      (RF-96)
      Hecho cuando: el diagnóstico de «Con proyecto» de Pisco da PA217 en norma o su motivo, y el cierre lo dice.
      Cerrada el 2026-12-12 con Pisco, cadena de las 11:34 del 12-12 (`20261201-204727_CSG_TXT_SISTEMA_PISCO`, corrida
      20261212T113443-0d46808dadd8, registro `pisco_1212_cierre2.log`): l. 360 «PA217: en norma» y el cierre de l. 372.
- [x] T59. El flujo de «Con proyecto» que no converge al leer los vecinos no deja la escalera sin vecinos. (RF-97)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py -k los_vecinos_se_leen_de_una_pasada` pasa. Hecho el 2026-12-12.
- [x] T60. El «ya cumple sin obra» del oráculo con obras activas en «Con proyecto» se confirma en DIgSILENT. (RF-98)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf98` pasa. Hecho el 2026-12-12.
- [x] T61. La máxima de cada alimentador para el oráculo y los vecinos, de su última calibración. (RF-99)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py -k rf99` pasa. Hecho el 2026-12-12: IC107 de Ica tenía solo
      a IN112 e IN114 como vecinos (los del último ajuste); con la última calibración de cada uno aparece «transferencia
      … a SM220 (22.9 kV) con enlace de 4.52 km».
- [ ] T62. [DIgSILENT] IC107 de Ica ve a sus vecinos de 22,9 kV y prueba su traspaso. (RF-97, RF-98, RF-99)
      Hecho cuando: el Registro de «Con proyecto» de Ica muestra la transferencia de IC107 a SM220 o TA225 medida en
      DIgSILENT, con su resultado.
- [x] T63. El escalón que el oráculo da sin ninguna buena no se mide en DIgSILENT, haya o no carga que no cabe. (RF-101)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k "rf100 or rf101"` pasa. Hecho el 2026-12-13.
- [x] T64. [DIgSILENT] Un alimentador de cualquier sistema con escalones sin ninguna buena del oráculo pasa sin medirlos. (RF-101)
      Hecho cuando: el Registro de «Con proyecto» dice «por debajo de la tensión mínima… DIgSILENT no las mide» y la escalera sigue
      con la transferencia, el nivel o la SET nueva.
      Cerrada el 2026-12-16 con la evidencia existente: las alternativas lejanas no se miden y se sigue al escalón
      siguiente (Ica SM218, 12-13).
- [x] T65. Cada variante medida con su escalón y el problema de su alimentador; el escalón que falló en los parecidos no se mide. (RF-102)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf102` pasa. Hecho el 2026-12-13.
- [ ] T66. [DIgSILENT] Un alimentador de cualquier sistema salta un escalón por sus antecedentes parecidos. (RF-102)
      Hecho cuando: el Registro de «Con proyecto» dice «con un problema parecido… no se mide» y la escalera sigue con el
      siguiente escalón.
- [x] T67. Sin carga que no cabe, el escalón sin buenas del oráculo se salta solo si todas quedan lejos de la tensión mínima. (RF-103)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k "rf100 or rf103"` pasa. Hecho el 2026-12-13.
- [x] T68. [DIgSILENT] Un alimentador con la mejor del oráculo cerca del límite mide una tanda de las más cercanas. (RF-103)
      Hecho cuando: el Registro de «Con proyecto» muestra medido en DIgSILENT un escalón de conductor cuyo oráculo no daba
      ninguna buena, con su resultado.
      Cerrada el 2026-12-16 con la evidencia existente: DIgSILENT mide lo que el oráculo no descarta (Ica SM218).
- [x] T69. La ronda de la confirmación conjunta mide solo lo que el oráculo ya eligió. (RF-104)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf104` pasa. Hecho el 2026-12-13.
- [x] T70. [DIgSILENT] La ronda de un alimentador de cualquier sistema mide solo las variantes elegidas por el oráculo. (RF-104)
      Hecho cuando: el Registro de «Con proyecto» dice «DIgSILENT mide solo las N variantes que el oráculo ya eligió».
      Cerrada el 2026-12-16 con la evidencia existente: DIgSILENT mide solo las variantes que eligió el oráculo (Ica y
      Chincha).
- [x] T71. En el proyecto nuevo (042:RF-192), DIgSILENT valida solo las buenas del oráculo y el escalón sin buenas no se mide aunque esté cerca del límite; el existente, como antes. (RF-105)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k "rf105 or cumplidoras or rf100 or no_cumplen"` pasa. Hecho el 2026-12-13: en verde.
- [x] T72. [DIgSILENT] Un proyecto convertido desde cero de cualquier sistema mide en DIgSILENT solo las variantes que el oráculo da por buenas. (RF-105)
      Hecho cuando: en el Registro de su «Con proyecto», cada escalón medido dice «descartó» todas las que el oráculo no
      da por buenas, y los escalones sin ninguna buena, «sin cumplir; DIgSILENT no las mide».
      Cerrada el 2026-12-16 con la evidencia existente: el conteo dio, descartó y midió en Chincha (12-13).
- [x] T73. El que ya cumple con lo que tiene puesto juzga sus variantes solo con la máxima. (RF-106)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf106` pasa. Hecho el 2026-12-13: en verde.
- [x] T74. El aviso de «ninguna variante cumple» dice los motivos de la más cercana. (RF-107)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf107` pasa. Hecho el 2026-12-13: en verde.
- [x] T75. En el proyecto nuevo, DIgSILENT confirma las alternativas del oráculo con la máxima y el valle, sin sorteos. (RF-108)
      Hecho cuando: `pytest -q tests/test_valle.py -k rf108` pasa. Hecho el 2026-12-13: en verde.
- [x] T76. En el proyecto nuevo, las cargas que no caben las da el oráculo; DIgSILENT no repite su diagnóstico. (RF-109)
      Hecho cuando: `pytest -q tests/test_valle.py -k rf109` pasa. Hecho el 2026-12-13: en verde.
- [x] T77. En el proyecto nuevo, el oráculo mide también la transferencia con enlace nuevo, el traslado y la línea nueva; DIgSILENT solo confirma. (RF-110)
      Hecho cuando: `pytest -q tests/test_oraculo_fases_gemelo.py tests/test_obras_integrales.py -k rf110` pasa. Hecho el 2026-12-13: en verde.
- [x] T78. La del oráculo en bloque, todos los vecinos con margen para el oráculo y el frente juzgado con los sorteos.
      (RF-111, RF-112, RF-113)
      Hecho cuando: `pytest -q tests/test_troncal_y_seccion_escalonada.py -k rf198`, `pytest -q
      tests/test_obras_integrales.py -k rf112` y `pytest -q tests/test_optimizacion_oraculo.py -k rf113` pasan. Hecho el
      2026-12-15: en verde (`services._la_del_oraculo_en_bloque`, `obras_integrales.variantes` con `max_vecinos=None`,
      `optimizacion_oraculo` con el frente en la tabla).
- [x] T79. [DIgSILENT] Chincha por la web: la confirmación en bloque de las del oráculo en un solo flujo del sistema, y
      CA101 con todos sus vecinos con margen juzgados. (RF-111, RF-112, RF-113)
      Hecho cuando: el registro del «Con proyecto» de Chincha dice «DIgSILENT la confirma con el sistema entero en un
      solo flujo» y la transferencia de CA101 a CHN101 entre las juzgadas.
      Cerrada el 2026-12-16 con la evidencia existente: confirmación en un solo flujo y transferencias medidas por el
      oráculo (Chincha).
- [x] T80. El oráculo elige y DIgSILENT solo confirma en el déficit previo: las buenas hasta las alternativas y una
      tanda de reserva; las cercanas, solo sin ninguna buena. (RF-114)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py -k "rf114 or deficit_previo or toda_la_media"` pasa. Hecho
      el 2026-12-17: en verde (`services._previas_con_oraculo`).
- [ ] T81. [DIgSILENT] La cadena del PIDE de Pisco con el déficit previo confirmado por DIgSILENT sin medir todas las
      buenas del oráculo. (RF-114)
      Hecho cuando: el registro de la cadena de cualquier sistema dice «elige N; DIgSILENT confirma M» con M no mayor que
      las alternativas más la tanda de reserva y las que el oráculo no calcula.
