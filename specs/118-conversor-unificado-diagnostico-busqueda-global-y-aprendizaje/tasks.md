# Tareas — Spec 118

- [x] T1. Concordancia por versión del oráculo y por motivo de rechazo de DIgSILENT. (RF-1)
      Hecho cuando: `pytest -q tests/test_correccion_oraculo_118.py` en verde (15-12: con las 842 medidas, la versión
      13-12.2 acierta 11 de 12; la 09-12.5, 228 de 295, con 39 falsos factibles por «sorteos»).
- [x] T2. Diagnóstico por alimentador y familias de obra que le corresponden. (RF-6, RF-7, RF-23)
      Hecho cuando: `pytest -q tests/test_diagnostico_obras_118.py` en verde (15-12: 134 pasan; falta conectarlo en T10).
- [x] T3. Corrección aprendida del oráculo con validación dejando fuera cada sistema. (RF-3, RF-4)
      Hecho cuando: `pytest -q tests/test_correccion_oraculo_118.py` en verde (15-12: dejando fuera cada sistema sube de
      545 a 641 de 842, pero baja en las dos últimas versiones; `vale(r, version)` la deja apagada para el oráculo vigente).
- [x] T19. Cada variante medida guarda la fracción, los sorteos usados, la secuencia y la semilla del oráculo; la certeza
      y la `u_max_mt` de DIgSILENT; las clases de los sorteos fallidos y la procedencia del factor. (RF-1, RF-2)
      Hecho cuando: `pytest -q tests/test_sorteos_criterio_118.py -k guarda` en verde (19-12).
- [x] T16. Cada variante medida guarda la tensión de DIgSILENT en las mismas barras que juzga el oráculo (las de sus
      cargas nuevas), para que el residuo compare la misma magnitud (hoy `u_min_mt` es la mínima de toda la media). (RF-3)
      Hecho cuando: `pytest -q tests/test_correccion_oraculo_118.py -k barras` en verde (19-12).
- [x] T4. Búsqueda global con pymoo: genes por familia y alimentador, reparación y evaluación en lote. (RF-10 a RF-13)
      Hecho cuando: `pytest -q tests/test_busqueda_global_obras_118.py` en verde (15-12: 17 pasan; en 80 redes sorteadas, con
      el refinado local, el óptimo exacto de la fuerza bruta).
- [x] T5. Cota con HiGHS para bancos y transferencias. (RF-14)
      Hecho cuando: `pytest -q tests/test_busqueda_global_obras_118.py -k highs` en verde (15-12).
- [x] T17. El oráculo evalúa en un lote las variantes de una generación: agrupa las que comparten red (solo bancos) y
      resuelve cada grupo de una vez, con el «cumple» de la escalera. (RF-12)
      Hecho cuando: `pytest -q tests/test_oraculo_lote_118.py` en verde (15-12: 11 pasan; igual que `evaluar` uno a uno).
- [x] T18. Las candidatas de cada familia salen de la escalera (`escalera_optima.variantes`) filtradas por el diagnóstico,
      y la búsqueda corre en `services` junto a la escalera, en sombra. (RF-7, RF-15)
      Hecho cuando: `pytest -q tests/test_busqueda_global_obras_118.py -k sombra` en verde (19-12).
- [x] T6. Tiempo por etapa y presupuesto del perfil. (RF-20, RF-21)
      Hecho cuando: `pytest -q tests/test_tiempos_etapa_118.py` en verde (15-12: 7 pasan).
- [x] T7. Sorteos con Sobol y semilla del trabajo. (RF-17)
      Hecho cuando: `pytest -q tests/test_sorteos_sobol_118.py tests/test_optimizacion_oraculo.py` en verde (15-12: 34 pasan).
- [x] T8. Las cargas de una escalera guardada sin «cumple» se apartan desde el principio. (RF-8, RF-9)
      Hecho cuando: `pytest -q tests/test_conversor_unificado_118.py -k "rf8 or rf9"` en verde.
- [x] T9. Sorteos del oráculo con el criterio de DIgSILENT. (RF-2) (15-12: `tests/test_sorteos_criterio_118.py`, 8 pasan;
      la diferencia de regla e instantes explica 0,34 de los 39 falsos factibles por «sorteos»: el resto es la demanda
      de cada sorteo, que el oráculo escalaba con la media de todos los alimentadores, y los sorteos que no se armaban;
      se conecta en T10; 15-12 noche: `Oraculo.evaluar` ya juzga con `sorteos_como_digsilent` los sorteos con el
      factor de cada alimentador)
      Hecho cuando: `pytest -q tests/test_conversor_unificado_118.py -k rf2` en verde y la concordancia de la versión
      nueva, recalculada con las variantes congeladas, sin falsos factibles por «sorteos».
- [x] T10. La corrección y la búsqueda en el flujo: en sombra hasta el 95 %, DIgSILENT solo la élite. (RF-5, RF-15, RF-16)
      Hecho cuando: `pytest -q tests/test_conversor_unificado_118.py -k "rf5 or rf15 or rf16"` en verde.
- [x] T11. Crecimiento del existente desde la proyección o la cabecera, con banda. (RF-18, RF-19) (15-12:
      `tests/test_crecimiento_existente_118.py`, 25 pasan; se conecta en T10, también donde services pasa hoy la tasa
      bruta de cabecera: `pide_corto_plazo_por_anios`, `pide_ejecutar`, `_tasa_del_alimentador`, `set_nueva_proponer`)
      Hecho cuando: `pytest -q tests/test_conversor_unificado_118.py -k "rf18 or rf19"` en verde.
- [x] T12. Un punto de entrada por capacidad en los contratos, el mismo para corto plazo, PIDE, largo plazo, PIT, VAD y VNR. (RF-22, RF-24)
      Hecho cuando: `pytest -q tests/test_contratos_modulos.py tests/test_conversor_unificado_118.py -k rf22` en verde.
- [x] T15. Cada módulo sobre un proyecto existente: su carpeta de DIgSILENT por módulo y tipo de estudio, y sus casos, con el flujo existente. (RF-25)
      Hecho cuando: `pytest -q tests/test_carpetas_estudio_118.py tests/test_seis_reglas.py` en verde (15-12: la regla, sin
      `Delete` en PIDE ni PIT y el largo plazo aparte; falta que `services.pide_ejecutar` pase `tipo_estudio`, en T10).
      Cerrada el 2026-12-16: `pide_ejecutar` pone `'tipo_estudio': plazo or 'pide'` en el plan de `pide_pf.py` y el largo
      plazo va a su carpeta; `test_carpetas_estudio_118.py`, `test_seis_reglas.py` y las del PIDE pasan (82).
- [x] T20. Si el expreso no deja la zona en norma por tensión o por no converger, se refuerza con el conductor de la troncal
      el camino de la rama trasladada hasta cada carga nueva y se mide otra vez antes de la SET nueva. (RF-26)
      Hecho cuando: `pytest -q tests/test_refuerzo_rama_expreso_118.py` en verde (15-12: la función, 8 pasan) y
      `_probar_un_expreso` la llama (prueba en `tests/test_troncal_y_seccion_escalonada.py -k rf26`; 19-12, en verde).
- [x] T22. El motor abierto calcula en el modo del ComLdf del proyecto (equilibrado con `iopt_net` = 0, por fases con
      1), en `muestra_radial.sistema_de`, por donde pasa todo flujo del gemelo. (RF-29)
      Hecho cuando: `pytest -q tests/test_modo_flujo_118.py tests/test_oraculo_fases_gemelo.py` en verde.
- [x] T23. La troncal nueva sale de una celda de la barra de la SET hasta las barras de media de las cargas nuevas de
      la zona, con su derivación abierta; el existente conserva su carga. (RF-27)
      Hecho cuando: una prueba sobre una red sorteada comprueba que la troncal llega a cada barra de carga nueva, que
      solo esas derivaciones se abren y que la carga del existente no cambia.
- [x] T24. Si el existente está fuera de norma en «Sin proyecto», su escalera sin las cargas nuevas va primero, y la
      zona se mide con el existente corregido y la troncal juntos antes de la SET nueva. (RF-28)
      Hecho cuando: una prueba con un existente fuera de norma comprueba ese orden y que la SET nueva no se propone si
      la combinación cumple.
- [ ] T21. [DIgSILENT] Chincha: TM105 con el expreso y el refuerzo de su rama, en norma sin SET nueva. (RF-26)
      Hecho cuando: el registro del trabajo dice que el alimentador nuevo, con el refuerzo, deja TM105 en norma.
- [ ] T13. [DIgSILENT] Un sistema entero por la web con la búsqueda en sombra y el tiempo por etapa, frente a la
      escalera. (RF-15, RF-20)
      Hecho cuando: el registro del trabajo da el tiempo por etapa y alimentador y la comparación de elegidas.
- [x] T14. Validación: cada RF citado por al menos una prueba y en verde. (Todos)
      Hecho cuando: `grep -rnoE "118:RF-[0-9]+" tests | sort -u` lista todos los RF.
- [x] T25. El oráculo mide cada forma de la troncal con cada conductor, juzgando solo los alimentadores de la zona, y
      DIgSILENT construye solo las que da por buenas (`services._expreso_con_oraculo`). (RF-30)
      Hecho cuando: `pytest -q tests/test_refuerzo_troncal_oraculo.py tests/test_set_nueva.py` en verde.
- [x] T26. `optimizacion_oraculo.largo_de_rama` lee `largo_km` o `km`; la sección y la terna lo usan. (RF-31)
      Hecho cuando: `pytest -q tests/test_refuerzo_troncal_oraculo.py` en verde.
- [x] T27. `optimizacion_oraculo.refuerzo_hasta_cumplir` halla la sección, la terna y los bancos de la troncal; la web
      los construye con ella antes de medir (`services._probar_un_expreso`). (RF-32)
      Hecho cuando: `pytest -q tests/test_refuerzo_troncal_oraculo.py` en verde.
- [x] T28. [DIgSILENT] TM105 de Chincha con la troncal y el refuerzo del oráculo, confirmada en DIgSILENT. (RF-30, RF-32)
      Hecho cuando: la corrida por la web deja la zona en norma sin SET nueva, o dice por qué DIgSILENT no la confirma.
      Cerrada el 2026-12-16 con la evidencia existente: estudio 50ba68c97173 (15-12 20:37), TM105 con la troncal y la
      sección del refuerzo del oráculo converge en «Con proyecto» con 0,9552 p.u., 81,7 % y 0 violaciones, sin SET
      nueva.
- [x] T29. La obra `expreso` acepta `kv_destino`, `transformador_set_mva` y `kv_alta`; `tools/obras_pf.construir_expreso`
      saca la troncal de la barra de esa tensión (`_barra_de_set_a`, compartida con la migración) y pasa la rama
      recorrida en el modelo, y `_tension_en_las_cargas_nuevas` lo que crearon en ella las cargas nuevas. (RF-33)
      Hecho cuando: `pytest -q tests/test_refuerzo_troncal_oraculo.py tests/test_obras_aperturas.py` en verde.
- [ ] T30. [DIgSILENT] TM105 de Chincha con la troncal nueva en 22,9 kV, por la web. (RF-33)
      Hecho cuando: la corrida por la web deja TM105 y la rama en 22,9 kV en norma. Evidencia previa (2026-12-15,
      `obras_pf.py` directo, sin la web): converge, TM105 al 58 % con 0,962 p.u., la troncal al 18 %, el transformador
      de 60/22,9 kV al 24 % y 0,983 p.u. en 22,9 kV; el escenario del caso tuvo que guardarse a mano para conservar
      la apertura de la entrada.
- [x] T31. `aplicacion/catalogo_obras.py`: el catálogo único (base SQLite de la raíz de datos, fuera de git) con cada
      obra por clase y tensión, sus datos y su costo con la fuente; se construye con los tipos de DIgSILENT
      (proyecto y biblioteca), el perfil y el libro de costos, y solo añade. (RF-34, RF-36)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py` en verde, con dos sistemas sintéticos que comparten el
      catálogo y una corrida que añade un tipo nuevo sin cambiar los anteriores.
      Cerrada el 2026-12-16 con la evidencia existente: `tests/test_catalogo_obras.py` pasa (22), con dos sistemas que
      comparten la base y un tipo nuevo que no cambia lo anterior; la base real tiene 2006 conductores y 11 tipos de
      obra.
- [x] T32. La escalera, el oráculo y la troncal nueva toman sus candidatas del catálogo, filtradas por la tensión,
      en el orden de la escalera. (RF-35)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py tests/test_escalera_optima.py` en verde.
      Cerrada el 2026-12-16 con la evidencia existente: `test_catalogo_obras` (22) y `test_escalera_optima` (151)
      pasan; la escalera y la troncal nueva toman las candidatas de la base (`preparar_escalera`,
      `costos_de_la_base`).
- [x] T33. El catálogo en la web y como libro Excel, con lo medido en DIgSILENT de cada obra. (RF-37)
      Hecho cuando: `pytest -q tests/test_web_api.py -k catalogo` en verde y el libro abre con una fila por obra.
- [x] T34. Las obras aplicadas: la elegida de cada alimentador entra en el catálogo al terminar la escalera, y
      ``tools/catalogo_obras.py --importar`` trae las de los índices de todos los espacios. (RF-38)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k rf38` en verde y la base tiene las aplicadas de los
      sistemas ya corridos.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf38` pasa (2) y la base tiene las 15 aplicadas que hay en
      los índices de los espacios (Ica 7, Chincha 5, Nasca 3; el índice de Pisco no tiene elegidas).
- [x] T35. El oráculo de «Con proyecto» repone la aplicada con la misma huella y prueba antes los precedentes de otros
      sistemas. (RF-39)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k rf39` y la prueba del oráculo que lo usa, en verde.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf39` pasa (2): la aplicada con la misma huella se repone
      y los precedentes de otros sistemas entran primero.
- [x] T36. La cartera de antecedentes: los CSV del PIDE y los F-305 del corpus regulatorio, con
      ``tools/catalogo_obras.py --cartera <carpeta>``. (RF-40)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k rf40` en verde y la base tiene la cartera del corpus.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf40` pasa (2) y la base tiene la cartera del corpus: 885
      obras del PIDE y 4017 del PIT.
- [x] T37. El conjunto del MADRL de obras sale de la base con ``tools/catalogo_obras.py --madrl <destino>`` y se sube
      a Colab con los demás. (RF-41)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k rf41` en verde.
- [x] T38. PIDE y PIT separados en la cartera, el oráculo y el MADRL. (RF-42)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k rf42` en verde.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf42` pasa y la base real separa la cartera del PIDE (885)
      de la del PIT (4017).
- [x] T39. El oráculo de «Con proyecto» prueba las combinaciones del catálogo según el diagnóstico de los dos casos,
      de la más barata a la más cara, y elige la más barata que cumple. (RF-43, RF-44)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k "rf43 or rf44"` y la prueba del oráculo que las
      recorre, en verde.
      Cerrada el 2026-12-16 con la evidencia existente: `-k "rf43 or rf44"` (2), el diagnóstico de los dos casos (16)
      y la prueba de la sombra del oráculo pasan.
- [ ] T40. [DIgSILENT] Un alimentador de cualquier sistema con «Con proyecto» desde el catálogo por la web: la
      combinación elegida por el oráculo cumple en DIgSILENT. (RF-39, RF-44)
      Hecho cuando: la corrida por la web deja el alimentador en norma con la combinación del oráculo.
- [x] T41. Las tablas del catálogo con los campos del entorno de obras, y ``tools/catalogo_obras.py --madrl <carpeta>``
      con los parámetros, la distribución inicial de las acciones y los ejemplos para Colab. (RF-45)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k rf45` en verde, con ``ParametrosObras`` armado desde la
      base.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf45` pasa (2), con `ParametrosObras` armado desde la base
      y la exportación para Colab.
- [x] T42. Los once tipos de obra del conversor en el catálogo y en las combinaciones del oráculo. (RF-46)
      Hecho cuando: `pytest -q tests/test_catalogo_obras.py -k rf46` en verde.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf46` pasa (2) y la base real tiene los 11 tipos de obra.
- [x] T43. Una sola vía: la escalera y el oráculo de «Con proyecto» (``services``, ``catalogo_obras.preparar_escalera``),
      la troncal nueva y los agentes (``catalogo_obras.costos_de_la_base``), y el agente en sombra y
      ``tools/preparar_ciclo_aprendizaje.py`` (``catalogo_obras.bancos_de_la_base``) toman tipos, costos y bancos de la
      base; la cadena ``costos_de_alternativas`` solo se llama dentro de ``catalogo_obras`` y ``escalera_optima``. Los
      bancos de la calibración y del PIDE siguen saliendo del perfil: no son obras de «Con proyecto». (RF-47)
      Hecho cuando: ``test_118_rf47_una_sola_via_sin_codigos_dispersos`` falla si una de esas vías se salta el
      catálogo, y las pruebas de la escalera, el oráculo, el agente en sombra y la web siguen en verde.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf47` pasa (3) y siguen en verde la escalera (151), el
      oráculo y el agente en sombra (132) y la web (63).
- [x] T44. El oráculo de «Con proyecto» con el genético y solo la base: el diagnóstico pide también migración,
      traslado, alimentador y troncal nuevos (``diagnostico_obras``), los dos casos se unen
      (``obras_de_los_dos_casos``) y ``catalogo_obras.buscar`` arma los genes con la base y llama a
      ``busqueda_global_obras.buscar``; ``preparar`` devuelve solo lo de la base, con costos y bancos de la misma
      empresa. (RF-43, RF-44, RF-46, RF-48)
      Hecho cuando: ``tests/test_catalogo_obras.py`` y ``tests/test_diagnostico_obras_118.py`` en verde.
      Cerrada el 2026-12-16 con la evidencia existente: `test_catalogo_obras` (22) y `test_diagnostico_obras_118` (16)
      pasan; `catalogo_obras.buscar` usa el genético con la base.
- [x] T45. La base de obras sale a Colab solo con lo que el entorno aprende, sin repetidas y con el resumen de lo que no
      entra, en el paquete de MADRL. (RF-49)
      Hecho cuando: ``pytest -q tests/test_catalogo_obras.py -k rf49`` y ``tests/test_entrenamiento_remoto.py`` en verde,
      y la exportación de la base real dice cuántas entran y por qué no las demás.
      Cerrada el 2026-12-16 con la evidencia existente: `-k rf49` (2) y `test_entrenamiento_remoto` (113) pasan; la
      exportación de la base real del 15-12 dice 269 de 917 entran (465 sin acción de red, 111 tipo sin acción, 72
      repetidas).
- [x] T46. Lo medido en «Con proyecto» cierra la escalera que no cumplía, si el alimentador queda en norma con sus obras.
      (RF-50)
      Hecho cuando: ``pytest -q tests/test_escalera_cumple_medido_118.py`` en verde.
- [x] T47. [DIgSILENT] El flujo de «Con proyecto» de Chincha deja TM105 resuelto sin volver a evaluarlo. (RF-50)
      Hecho cuando: tras el estudio de flujo, la escalera de TM105 dice «cumple» con su corrida.
      (15-12 20:37: corrida 50ba68c97173 de Chincha; TM105 pasó de «a_set_nueva» a «cumple»)
- [x] T48. La SET nueva refuerza por carga sus tramos y los de la rama que pasa a ella, y lo mide otra vez. (RF-51)
      (15-12: 3 pasan)
      Hecho cuando: `pytest -q tests/test_escalera_cumple_medido_118.py -k rf51` en verde.
- [ ] T49. [DIgSILENT] TM102 de Chincha con la SET nueva en norma por carga en «Con proyecto». (RF-51)
      Hecho cuando: el diagnóstico de «Con proyecto» de TM102 sale sin sobrecargas.
- [x] T50. El oráculo recibe las barras de media de todos los alimentadores y no juzga las de otro. (RF-52) (15-12: 3 pasan)
      Hecho cuando: `pytest -q tests/test_escalera_cumple_medido_118.py -k rf52` en verde.
- [x] T51. [DIgSILENT] El expreso de TM102 juzgado por el oráculo solo con las barras de TM102. (RF-52)
      Hecho cuando: el registro del expreso de TM102 no cita barras de otro alimentador.
      (15-12 22:10: las troncales AA120 y AA240 de TM102 «cumple» en el oráculo, sin barras de CA101)
- [x] T52. La línea propia de la carga del bloque lleva su demanda, en su variación. (RF-53) (15-12: 3 pasan)
      Hecho cuando: `pytest -q tests/test_escalera_cumple_medido_118.py -k rf53` en verde.
- [x] T53. [DIgSILENT] La línea propia de la carga de TM102 con sus circuitos y TM102 en norma en «Con proyecto». (RF-53)
      Hecho cuando: el diagnóstico de «Con proyecto» de TM102 sale sin sobrecargas.
      (15-12 23:25: LNE de la carga de 1 a 2 circuitos, expreso AA240; corrida 5ba44b6f45bc: «TM102: en norma»)
- [x] T54. La huella de los estudios lleva el expreso o la SET nueva de la zona y el trabajo de «Con proyecto». (RF-54)
      Hecho cuando: `pytest -q tests/test_escalera_cumple_medido_118.py -k rf54` en verde.
- [x] T55. El oráculo juzga la carga de las líneas nuevas de la obra; versión 2026-12-16.1. (RF-55)
      Hecho cuando: `pytest -q tests/test_refuerzo_troncal_oraculo.py -k rf55` en verde (16-12: pasa; sin el arreglo, la
      línea nueva no aparecía en la carga y la prueba fallaba).
- [x] T56. Preparar los casos de un alimentador no quita las cargas de los demás (`casos_pf._cargas_de_los_demas`). (RF-56)
      Hecho cuando: `pytest -q tests/test_casos_pf.py -k rf56` en verde y «Cargas nuevas» de Chincha con las 18 cargas
      converge en DIgSILENT.
      Hecho el 2026-12-16 en 20261213-144037: activadas las 14 que faltaban, una a una; las 18 convergen.
- [x] T57. La SET nueva en el punto fijo del operador, con la carga máxima de su transformador y la barra de conexión de
      cada rama, como subestación propia y con sus alimentadores en su carpeta. (RF-57, RF-58, RF-59, RF-60, RF-61)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k "rf57 or rf58 or rf59 or rf60 or rf61"` en verde.
- [x] T59. La obra retirada se lleva sus símbolos y la apartada en un replanteo no se reactiva. (RF-62, RF-63)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k "rf62 or rf63"` en verde.
- [x] T60. El informe de las obras dice qué variación guarda elementos que no son de su obra. (RF-64)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf64` en verde.
- [x] T61. La SED de una carga nueva se conecta y se dibuja como las del DGS, y las ya creadas pasan a esa forma.
      (RF-65, RF-66, RF-67)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_016.py tests/test_fases_de_lo_nuevo.py` en verde.
- [x] T65. El escenario se guarda antes de copiarlo y al restituir, y no se prueban obras sobre una red con barras sin
      servicio. (RF-72, RF-73)
      Hecho cuando: `pytest -q tests/test_valle.py -k "118_rf72 or 118_rf73"` en verde.
- [x] T64. Las etapas adelantadas conservan su orden, y un error inesperado dice dónde fue. (RF-70, RF-71)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_guion.py tests/test_cargas_pf_guion.py -k "rf70 or error_inesperado"`
      en verde.
- [x] T63. La cabecera, las barras y la hoja de un alimentador añadido, como en el archivo. (RF-68, RF-69)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k rf68` en verde.
- [x] T62. [DIgSILENT] Las SED de las cargas nuevas de los proyectos existentes, todas dibujadas y unidas a su cable.
      (RF-66, RF-67)
      Hecho cuando: la relectura no da ninguna SED de carga nueva sin símbolo ni separada de su cable o nodo, y cada caso
      da el mismo flujo que antes. Hecho el 2026-12-16 en Chincha, Pisco, Nasca e Ica: 94 SED unidas a su cable, 9 de
      Ica dibujadas, ninguna sin símbolo ni separada en la relectura y el mismo flujo en los 16 casos. Una de Chincha
      conserva su nodo y su acoplador: su cable está reconectado en la variación de otra carga (RF-67), y se dice.
- [x] T58. [DIgSILENT] La SET ordenada por el operador en «Con proyecto», en su punto, bajo su carga máxima, y las obras
      de sus alimentadores replanteadas con ella. (RF-57, RF-58, RF-59)
      Hecho cuando: la relectura da la SET en sus coordenadas, su transformador bajo el máximo pedido, «Con proyecto»
      converge en norma y las obras que ya no hacen falta quedan inactivas. Hecho el 2026-12-16 en Nasca: la SET a 0,0 m de
      su punto, su transformador al 78,56 % (máximo pedido, 80 %), tensión de 0,951 a 1,047 p.u., línea máxima al 91,4 % y
      siete obras inactivas.
- [x] T66. Lo puesto a mano en «Con proyecto» solo se verifica: ni escalera ni obras nuevas. (RF-74, RF-75)
      Hecho cuando: `pytest -q tests/test_cambios_a_mano.py` en verde.
- [x] T67. [DIgSILENT] La misma regla en un proyecto existente con obras del operador. (RF-74)
      Hecho cuando: el trabajo «Con proyecto» de un alimentador con obras del operador termina sin medir ninguna variante,
      con su veredicto de norma, y la relectura da las mismas variaciones activas que antes. Hecho el 2026-12-17 en
      Chincha por la web: de 35 alimentadores solo uno tiene obras del operador; un flujo, ninguna variante medida, 90 s,
      su veredicto (fuera de norma, con su motivo) y las mismas variaciones activas en «Sin proyecto» y «Con proyecto».
- [x] T68. La medición de la concordancia deja fuera los alimentadores cambiados a mano. (RF-76)
      Hecho cuando: `pytest -q tests/test_cambios_a_mano.py tests/test_concordancia_oraculo.py` en verde.
- [x] T69. Cada fija entera en la SED de la tabla cruzada y su transformador según el catálogo. (RF-77)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera.py tests/test_ajuste_cabecera_guion.py` en verde.
- [x] T70. Los perfiles de medición por SED: leerlos, tomar el valor en la máxima de su cabecera y calibrar con él. (RF-78,
      RF-79, RF-80, RF-81, RF-82, RF-83, RF-84)
      Hecho cuando: `pytest -q tests/test_perfiles_sed.py` en verde.
- [x] T71. Una SED medida conserva su potencia instalada. (RF-85)
      Hecho cuando: `pytest -q tests/test_perfiles_sed.py tests/test_reparto_probabilistico.py` en verde.
- [x] T73. Una SED escalada conserva su potencia instalada. (RF-86)
      Hecho cuando: `pytest -q tests/test_perfiles_sed.py tests/test_transformadores_automaticos.py
      tests/test_ajuste_cabecera_guion.py` en verde.
- [x] T74. El regulador al revés o parado y los casos de los años al día con su origen. (RF-87, RF-88, RF-89)
      Hecho cuando: `pytest -q tests/test_casos_convergen_118.py tests/test_escaneo.py` en verde.
- [x] T75. Los años del PIDE en cadena, con obras solo donde no se cumple. (RF-90, RF-91)
      Hecho cuando: `pytest -q tests/test_casos_convergen_118.py` en verde.
- [ ] T76. [DIgSILENT] La cadena de años de un sistema por la web. (RF-90, RF-91)
      Hecho cuando: todos los años de un sistema convergen y cada alimentador cumple o se dice por qué no.
- [x] T72. [DIgSILENT] La recalibración por la web con una carpeta de perfiles. (RF-78, RF-80, RF-85)
      Hecho cuando: un alimentador recalibrado así queda cuadrado con su máxima, con cada SED medida en su valor del libro
      y con los mismos transformadores que antes.
      Cerrada (21-12): recalibración de Ica del 18-12 por `tools/sistema_web.py` con la carpeta de perfiles por SED
      indexada (`datos/registros/ica_maximas_nov_20261218/indexar_sed.log`, 945 SED); `orden_10_29alimentadores.log`
      l. 2 «Solo recalibrar: la red del proyecto no se toca; solo demandas», l. 54 «IC105: 22 SED con su medición en la
      máxima del 07/12/2026 18:45 … conservan su potencia instalada» y l. 162 «IC105: máxima 2,093.8 kW, DIgSILENT
      2,094.0 kW (+0.01 %): cuadra». El valor del libro de cada SED medida es el máximo de su mes (orden del usuario del
      18-12).

- [x] T77. La obra de un año del PIDE aguanta los 4 años siguientes y se mide en la máxima del año. (RF-92)
      Hecho cuando: `pytest -q tests/test_casos_por_anio.py -k cuatro_anios` en verde con su rojo.
      Hecho (2026-12-17): `services._corto_plazo_del_anio` y la máxima sin sorteos en los casos del año; rojo antes:
      el plan de evaluar llevaba 20 sorteos y ningún horizonte. Corrida real en DIgSILENT: la T76.

- [x] T79. «Cargas nuevas» se renueva aunque la orden no traiga cargas nuevas (`casos_pf.preparar`). (RF-104)
      Hecho cuando: `pytest -q tests/test_casos_pf.py -k rf104` en verde con su rojo.
- [x] T80. Las etapas adelantadas conservan su orden aunque no queden segundos libres (`cargas_pf._adelantar_en_orden`). (RF-105)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_guion.py -k rf105` en verde con su rojo. Hecho el 2026-12-18.

- [x] T78. Plan del modelo de varias tareas, con el umbral y los sistemas del examen aprobados el 18-12. (RF-93 a RF-103)
      Hecho cuando: `plan.md` dice qué módulos cubren cada RF y el usuario lo aprueba. Hecho (2026-12-18): el usuario pidió
      ese día el plan y el código.
- [x] T81. El modelo de varias tareas, sus datos y su examen. (RF-93 a RF-99, RF-101, RF-102, RF-103)
      Hecho cuando: `pytest -q tests/test_multitarea.py` en verde.
- [x] T86. (RF-95, RF-98) La energía y los clientes de cada SED como dato de entrada, y el examen solo con lo medido: una SED
  sin medición no se esconde ni se da por sabida al entrenar ni al examinar. Hecho cuando: `pytest -q tests/test_multitarea.py`
  en verde (2026-12-18, 18 pruebas). Ensayo en CPU entre alimentadores apartados de un sistema: error medio al 81 % del de lo
  que hay en uso (demanda 65 a 80 %); no autoriza el uso (RF-97, T82).
- [x] T87. (RF-106, RF-107) La familia `multitarea_red` en el paquete único de Colab, con su celda, su criterio de reentreno y
  su puerta local (`tools/multitarea.py colab` y `comprobar`). Hecho cuando: `pytest -q tests/test_multitarea.py
  tests/test_entrenamiento_remoto.py tests/test_cuaderno_colab_coherencia.py` en verde (2026-12-19).
- [x] T88. (RF-108) El botón del panel prepara las cuatro familias nuevas: su dataset existía y nadie lo pedía, y el trabajo
  acababa en «aún no se prepara desde la web». Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k 118_rf108` en
  verde (2026-12-19).
- [ ] T82. Entrenado en Colab con los cuatro sistemas calibrados y examinado apartando cada uno. (RF-97, RF-98, RF-99)
      Hecho cuando: el examen dice, sistema por sistema, el error frente a lo que hay en uso, también frente al PINN vigente.
- [x] T83. La propuesta del modelo en la calibración de la web, en sombra hasta pasar su examen. (RF-96, RF-100, RF-101)
      Hecho cuando: el informe de calibración de un alimentador trae la demanda propuesta, con cuántas mediciones se adaptó.
      (19-12: `pytest -q tests/test_multitarea.py -k propuesta`; la versión traída se instala al examinarla en este equipo.)
- [ ] T84. [DIgSILENT] La propuesta confirmada en un alimentador antes de escribirla. (RF-100)
      Hecho cuando: un alimentador converge en DIgSILENT con las demandas propuestas y las cuatro magnitudes se comparan.
- [ ] T85. El examen con otra empresa apartada. (RF-103)
      Hecho cuando: hay calibraciones de otra empresa y `tools/multitarea.py examinar --por empresa` deja su resultado.
- [x] T89. Las obras ya hechas, extendidas a lo que se añade después en su zona. (RF-109, RF-110)
      Hecho cuando: `pytest -q tests/test_obras_al_dia_118.py -k "zona or fuente or operador"` en verde.
- [x] T90. Los años sin las obras que «Con proyecto» ya no usa, y la orden de solo igualarlos. (RF-111, RF-112)
      Hecho cuando: `pytest -q tests/test_obras_al_dia_118.py -k "anio or igualar"` en verde.
- [x] T91. [DIgSILENT] Las dos correcciones en proyectos existentes. (RF-109 a RF-112)
      Hecho cuando: un «Con proyecto» que no se calculaba por lo añadido en una zona migrada converge en todos sus casos, y
      los años de otro proyecto quedan con las obras de hoy o dicen por qué no.
      Cerrada (29-12), en dos proyectos existentes: en uno, los seis «Con proyecto» que DIgSILENT no ejecutaba convergen, con
      tres tramos partidos corregidos y las mismas variaciones activas; en el otro, los años 00 a 04 quedan con las obras de
      hoy, sin el regulador al 109 % del año 00 y sin ningún alimentador nuevo fuera de norma.
- [x] T92. La demanda de los años desde la última calibración, por las dos vías, y las cargas nuevas bien reconocidas.
      (RF-113, RF-114, RF-115) Hecho cuando: `pytest -q tests/test_demanda_de_los_anios_118.py tests/test_pide_corto_plazo.py`
      en verde.
- [x] T93. [DIgSILENT] La demanda de los años puesta al día en proyectos existentes. (RF-113 a RF-115)
      Hecho cuando: releídos los casos, la P y la Q de cada carga de los años son las del caso de hoy por el factor del año y
      los casos de hoy no cambian.
      Cerrada (29-12) en dos proyectos existentes, años 00 a 04 y sus tres casos: releídas todas las cargas, ninguna difiere;
      las nuevas entran con su año y no crecen; los treinta casos convergen y los de hoy, su red y sus obras quedan iguales.
- [x] T94. Los tres casos de cada año con la tensión, las maniobras y las variaciones de los de hoy. (RF-116)
      Hecho cuando: `pytest -q tests/test_obras_al_dia_118.py` en verde.
- [x] T95. [DIgSILENT] Los años igualados en proyectos existentes. (RF-116)
      Hecho cuando: releídos los casos, ninguna fuente, interruptor ni variación de los años difiere sin decirse, su demanda
      es la de RF-113 y los casos de hoy no cambian.
      Cerrada (29-12) en dos proyectos existentes, años 00 a 04 y sus tres casos: releídos, 29 de los 30 no difieren en nada y
      los de hoy no cambian. El «Cargas nuevas» del año 04 de uno volvió a como estaba, y se dice: sin obras y con una carga
      nueva más, deja de converger (en el año 03 esa zona ya está a 0,61 p.u.).
- [x] T96. «Cargas nuevas» de los años 01 en adelante con las obras de «Con proyecto», aunque no tuviera ninguna. (RF-117)
      Hecho cuando: `pytest -q tests/test_obras_al_dia_118.py` en verde.
