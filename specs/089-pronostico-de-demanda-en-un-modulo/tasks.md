# Tareas — Spec 089

- [x] T1. Datos vivos, equivalencia y lector de clientes. (RF-1 a RF-17)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_pronostico_demanda.py` en verde.
- [x] T2. Limpieza y sentido de las series. (RF-18 a RF-28, RF-54)
      Hecho cuando: `tests/test_pronostico_demanda.py` en verde.
- [x] T3. Las tres clases y el apoyo. (RF-29 a RF-37, RF-55)
      Hecho cuando: `tests/test_pronostico_demanda.py` en verde.
- [x] T4. Métodos, backtest, exógenas y salida. (RF-38 a RF-53)
      Hecho cuando: `tests/test_pronostico_demanda.py` en verde.
- [x] T5. Backtest real de 2026 con la herramienta. (RF-38 a RF-43)
      Hecho cuando: el informe está fuera de git y sus cifras, sin datos de la distribuidora, anotadas aquí.
      Evidencia: 2026-11-12, sobre 6306cc65, `tools/pronostico_demanda.py` con cabecera, equivalencia, clientes, suministros y apoyo 2025 reales, sin exógenas; informe fuera de git (`D:/csg/pronostico_089_t5/backtest_t5.json`, dataset 003bf7b0ed34). 994 objetivos, 28 días, 3 orígenes. WAPE de prueba del método elegido, mediano/ponderado: cabecera kW 0,109/0,120, cabecera kVAR 0,234/0,258, cliente kW 0,265/0,259, cliente kVAR 0,328/0,317, escaladas kW 0,109/0,108, escaladas kVAR 0,285/0,248; el perfil semanal es el mejor en las seis. Historia insuficiente en 97 objetivos (91 clientes en cero) y 19 series apartadas. LightGBM en cabecera kW: WAPE 0,097, no pasa la puerta por el error en la máxima (0,115 frente a 0,098). Sin exógenas, `anclado_temperatura` no se evaluó; las redes en GPU son la T7.
- [x] T6. Modelos, conjunto y puerta. (RF-56 a RF-88)
      Hecho cuando: `tests/test_pronostico_demanda.py` en verde, en la GPU.
- [x] T8. Entrenamiento por alimentador en la GPU, sin rutas fijas. (RF-89, RF-90)
      Hecho cuando: `tests/test_entrenar_alimentadores_gpu.py` en verde y `--help` responde.
- [x] T9. Una ventana de entrenamiento por día en las redes, tope de lote de TFT e iTransformer sin escalado. (RF-91, RF-92, RF-93)
      Hecho cuando: `tests/test_pronostico_demanda.py::test_las_redes_toman_una_ventana_por_dia` y `::test_tope_de_lote_y_escalado_por_red` en verde, en la GPU.
- [x] T11. Lector de clientes adaptable: columnas por contenido y por sinónimos, aviso por formato, regla confirmada,
      mes por los datos y libro «día, hora» con más días que su mes. (RF-107 a RF-113)
      Hecho cuando: `tests/test_libros_formas.py` y `tests/test_libros_nuevos_web.py -k apartado_y_formato` fallan sin
      el arreglo y pasan con él (registros `D:/csg/D_todo_rojo_9063b8af.log` y `D:/csg/D_todo_verde.log`).
- [x] T12. Regenerar el dataset con los libros reales y repetir su perfil: «0225 Pulso e» y «0625 Pulso» entran.
      (RF-107, RF-109)
      Hecho cuando: el perfil del dataset regenerado fuera de git ya no aparta esos dos libros y sus cifras, sin datos de
      la distribuidora, están anotadas aquí. Lo hace quien tiene la orden de regenerar (no esta tarea de código).
      Hecho el 2026-11-19 (ce): el perfil del dataset regenerado ya no aparta «0225 Pulso e» ni «0625 Pulso»
      (20 apartados, ninguno de ellos): sus hojas sin títulos se leen por su contenido (RF-107) y las que no traen energía
      en el mes se dicen una vez por libro (RF-109). 27 libros; 1002 objetivos (cabecera 89 kW / 87 kVAR, clientes 325 / 325,
      escaladas 89 / 87). WAPE de prueba del perfil elegido: cabecera kW 0,108, kVAR 0,234; clientes kW 0,270, kVAR 0,316;
      escaladas kW 0,118, kVAR 0,299. Evidencia fuera de git: `D:/csg/PM_IMPL/TURNOS_GPU/089_T12/`.
- [x] T7. Corrida larga real de todos los modelos.
      Hecho cuando: cada clase, magnitud y horizonte tiene su informe fuera de git, con la decisión y sus cifras anotadas aquí.
      Cerrada el 2026-12-05 con la corrida de Colab del 29-11 (A100, revisión 76c93c2a): 18 competiciones, tres semillas
      (11, 12, 13) por clase y magnitud, seis modelos (conjunto, GRU, LightGBM, N-HiTS, PatchTST, TFT) y el perfil
      semanal, en `output/web/_asistente/colab/traidos/pronostico_demanda/*_e3_s*/competicion.json` (fuera de git).
      WAPE a 1, 7 y 28 días, media de las semillas (perfil semanal | mejor modelo):
      cabecera kW: PatchTST gana en s12 y s13; perfil 0,094 / 0,095 / 0,111 | conjunto 0,068 / 0,090 / 0,103.
      cabecera kVAR: se queda el perfil; 0,213 / 0,219 / 0,241 | conjunto 0,145 / 0,228 / 0,258.
      cliente kW: perfil; 0,316 / 0,276 / 0,282 | GRU 0,310 / 0,276 / 0,284.
      cliente kVAR: perfil; 0,343 / 0,309 / 0,334 | GRU 0,335 / 0,309 / 0,332.
      escaladas kW: perfil; 0,094 / 0,093 / 0,104 | LightGBM 0,059 / 0,078 / 0,092.
      escaladas kVAR: perfil; 0,229 / 0,232 / 0,254 | conjunto 0,172 / 0,240 / 0,267.
- [x] T13. La lectura de cabecera del pronóstico libro a libro: un libro abierto a la vez, para todos los
      alimentadores y sus centrales, con el mismo resultado. (RF-114)
      Hecho cuando: `pytest -q tests/test_pronostico_demanda.py -k "memoria_de_la_cabecera or no_deja_abiertos or libro_a_libro"` (089:RF-114) en verde.
- [x] T14. La GRU no cuenta los objetivos ausentes en la pérdida (C10 del diagnóstico del 18-11, H17): huecos a cero
      solo en la entrada y máscara en el objetivo, sin reentrenar ni promover. (RF-115)
      Hecho cuando: `pytest -q tests/test_pronostico_gru_huecos.py` en verde en CPU, con su rojo por aserción en la base
      (la sonda H17 de D:/csg/INTEGRA_54/auditoria_c0 reproduce lo mismo).
- [x] T15. La evaluación dice que la orientación usa el último dato y nombra las series y los orígenes con otro sentido
      anterior, sin cambiar cifras; aclaración de la puerta de RF-63. (RF-116, RF-63)
      Hecho cuando: rojo por aserción y verde con su prueba: `pytest -q tests/test_pronostico_demanda.py -k "sentido_sale_del_ultimo_dato or no_cambia_de_sentido_no_se_nombra or competicion_de_modelos_dice_la_orientacion"`.
      Hecho el 2026-11-19 (d8, fila MEJ1): rojo por aserción sobre 908f0fa9 (las 14 pruebas nuevas, 14 F por
      AssertionError, D:/csg/PM_IMPL/MEJ1/rojo.log) y verde en el hueco de MEJ1 (D:/csg/PM_IMPL/MEJ1/estado.txt:
      fase 1, verde_nuevas y seleccion_gpu).
- [x] T16. Huellas del calendario, del clima y de las series anuales en el manifiesto del dataset y en las evaluaciones. (RF-117)
      Hecho cuando: rojo por aserción y verde con su prueba: `pytest -q tests/test_pronostico_demanda.py -k huellas_de_las_exogenas`.
      Hecho el 2026-11-19 (d8, fila MEJ1): rojo por aserción sobre 908f0fa9 (las 14 pruebas nuevas, 14 F por
      AssertionError, D:/csg/PM_IMPL/MEJ1/rojo.log) y verde en el hueco de MEJ1 (D:/csg/PM_IMPL/MEJ1/estado.txt:
      fase 1, verde_nuevas y seleccion_gpu).
- [x] T17. El registro del ajuste dice las exógenas quitadas en multivariante, con su motivo. (RF-118)
      Hecho cuando: rojo por aserción y verde con su prueba, en CPU: `pytest -q tests/test_pronostico_demanda.py -k exogenas_quitadas_en_multivariante`.
      Hecho el 2026-11-19 (d8, fila MEJ1): rojo por aserción sobre 908f0fa9 (las 14 pruebas nuevas, 14 F por
      AssertionError, D:/csg/PM_IMPL/MEJ1/rojo.log) y verde en el hueco de MEJ1 (D:/csg/PM_IMPL/MEJ1/estado.txt:
      fase 1, verde_nuevas y seleccion_gpu).
- [ ] T18. Un multivariante que no cabe en la GPU espacia sus ventanas antes de quedarse sin medir; iTransformer compite
      en la cabecera por Colab con el paso en su informe. (RF-119, RF-131, RF-132, RF-133, RF-134)
      Hecho cuando: `pytest -q tests/test_pronostico_paso_multivariante.py tests/test_pronostico_itransformer_colab.py`
      en verde con su rojo por aserción en la base, y la corrida de Colab de las variantes `cabecera_kW` y
      `cabecera_kVAR` mide iTransformer con el paso anotado en su informe y pasa por la puerta local.
      2026-12-05: código y prueba de la tubería en CPU (adaptador, backtest, paquete con seudónimos y traída simulada);
      falta la corrida en Colab.
- [x] T19. Todas las medidas de precisión y los tiempos de aprender y de pronosticar en la evaluación. (RF-120, RF-121)
      Hecho cuando: `pytest -q tests/test_pronostico_metricas_tiempos.py` en verde con su rojo por aserción en la base, y
      el informe de la T7 trae `metricas` y `tiempos` de cada red y de cada perfil.
      Cerrada el 2026-12-05: la prueba en verde (con la de T18, 6 pasan) y las 18 competiciones de la T7 traen
      `metricas` y `tiempos` en cada uno de los seis modelos y `metricas` en cada perfil.
- [x] T20. Los pares de prueba de cada método y el ingenuo estacional como referencia informada. (RF-122, RF-123)
      Hecho cuando: `pytest -q tests/test_informe_colab.py -k 089` en verde con su rojo por aserción en la base, en CPU.
      Hecho el 2026-11-28 (evidencia en `D:/csg/PM_IMPL/informe_colab/`).
- [x] T21. El pronóstico completo con sus exógenas, las mismas para el corto y el largo plazo. (RF-124, RF-125, RF-126,
      RF-127, RF-128)
      Hecho cuando: `pytest -q tests/test_exogenas_compartidas.py` en verde con su rojo en la base, la temperatura real
      traída del archivo público y la proyección anual con el registro de PBI y población. Hecho el 2026-11-29: rojo
      sobre 1be9b938 en D:/csg/PM_IMPL/rf76_80_rojo.log (las funciones y la clave `variantes` aún no existían); la
      temperatura de Ica del 2024-12-01 al 2026-11-27 (17 448 horas, D:/csg/PM_IMPL/clima_ensayo/); la proyección
      anual con el registro en D:/csg/PM_IMPL/ensayo_031/. La competición entera va con la T7, en Colab. RF-128: el
      ensayo de escaladas kVAR con LightGBM predijo 3,66 millones de kVAR en una serie de media 255 (escala 0,000 en
      otra, resto 7,9e9; D:/csg/PM_IMPL/ensayo_variante/); con el piso, el resto queda acotado.
- [x] T22. El conjunto combinado con el perfil, con su peso por tramo del horizonte. (RF-129)
      Hecho cuando: `pytest -q tests/test_exogenas_compartidas.py -k rf129` en verde con su rojo por aserción en la base,
      y el ensayo real de la cabecera en kVAR compite el combinado con sus pesos, elegidos en los orígenes de elección.
      Hecho el 2026-11-30: rojo por aserción sobre 5d70d5f6 (D:/csg/PM_IMPL/kvar/rojo/rojo.log); ensayo real en el
      equipo con LightGBM, cabecera en kVAR, seis orígenes, semilla 12 (D:/csg/PM_IMPL/kvar/competicion_lgbm.json): el
      combinado eligió los pesos 0,7, 0,7 y 0,5 y dio WAPE 0,238 a 28 días frente a 0,262 de LightGBM y 0,241 del
      perfil semanal; no pasa la puerta (pide 0,236 y su máxima, 0,269, es peor que la del perfil, 0,261). La
      competición con las cinco redes va con la T7, en Colab.
- [x] T23. LightGBM en la GPU, de vuelta a la CPU sin ella. (RF-130)
      Hecho cuando: `pytest -q tests/test_exogenas_compartidas.py -k rf130` en verde con su rojo por aserción en la base,
      y un ensayo real en el equipo mide el tiempo de un origen en la GPU frente a la CPU con el mismo resultado.
      Hecho el 2026-11-30: rojo por aserción sobre 0ee6a491 (D:/csg/PM_IMPL/obras_rojo/rojo.log); cabecera en kW, dos
      orígenes, semilla 11 (D:/csg/PM_IMPL/lgbm_gpu/): CPU 43 s, CPU con dos hilos 44 s y GPU 113 s por origen, WAPE
      0,1042 en los tres. La GPU no compensa con estas ~25 columnas: queda como opción.
- [x] T24. La proyección con el pronóstico activo del espacio sin conjunto del 050, y la emisión de Colab al registro.
      (RF-135, RF-136, RF-137)
      Hecho cuando: `pytest -q tests/test_proyeccion_anual.py -k "089_rf135 or 089_rf136"` y
      `pytest -q tests/test_vinculos_aprendizaje.py -k 089_rf137` en verde, con su rojo por aserción.
      Hecho el 2026-12-06: rojo por aserción en <repositorio>/datos/registros/puertas/puertas_0512/vinculos/rojo.log (RF-137, en rojo_rf137.log) y verde en
      <repositorio>/datos/registros/puertas/puertas_0512/vinculos/verde.log, con las pruebas de sus ficheros enteros en verde_ficheros.log.

- [x] T25. El paquete del pronóstico lleva todos los modelos candidatos, con los candidatos en su huella; el ganador entra
      solo si baja el WAPE del que está en uso. (RF-138)
      Hecho cuando: `pytest -q tests/test_pronostico_todos_los_modelos.py tests/test_entrenamiento_remoto.py` en verde.
      Hecho el 2026-12-09: 146 pasan y 1 omitida con las pruebas de criterios y de entrenamiento remoto; la corrida en
      Colab la lanza el operador (T18).
- [x] T26. RF-139. Un libro de clientes que no abre se aparta y el dataset sigue con los demás. Hecho cuando:
  `pytest tests/test_pronostico_demanda.py -k rf139` pasa, en rojo sin el cambio.
