# Tareas 114 — Agente MASAC que aprende a operar el conversor

- [x] T1. Entorno PettingZoo de obras (Dec-POMDP: un agente en cada alimentador, en cada SET y en el sistema eléctrico (RF-13),
      observación parcial, acciones de banco,
      tap, transferencia y escalera, recompensa CNE + costo + pérdidas), con el oráculo y el motor abierto. (RF-1, RF-4, RF-10, RF-13,
      RF-15, RF-16, RF-17, RF-18, RF-20)
      Hecho cuando: pruebas 114:RF-1, RF-4, RF-10, RF-13, RF-15 a RF-18 y RF-20 en verde con redes sintéticas sorteadas.
      Hecho el 2026-11-27: `masac_entorno.py` (agentes formados de la red o de la estructura de la 055, pasos con el
      motor abierto, el barrido o una PINN, recompensa en máxima y valle) y `tests/test_masac_agente.py` en verde en CPU
      (D:/csg/PM_IMPL/114/verde_masac_y_074.log, con las de la 074); rojo por aserción de cada RF con una mutación
      (D:/csg/PM_IMPL/114/rojo_mutaciones_1.log); con PettingZoo 1.27.0 aparte pasa `parallel_api_test`
      (D:/csg/PM_IMPL/114/comprobar_api.log).
- [ ] T2. Escenarios desde VNR-GIS públicos con demanda generada desde las curvas propias. (RF-5, RF-93, RF-94, RF-95)
      Hecho cuando: prueba 114:RF-5 en verde con un paquete sintético; ensayo con dos distribuidoras reales.
      Avance del 2026-12-05 (lote L14, `feat/l14-codigo-114`): `masac_escenarios.patron_de_curvas` (tasas entre años
      consecutivos y valle por cuantil), `escenario_de_patron` (año, tasa y cargas nuevas sorteados, para
      `EntornoAgente(escenario=...)`, solo en su red) y `validar_con_medidos`; pruebas 114:RF-5 y RF-93 a RF-95 de
      `tests/test_masac_escenarios.py` en verde. Falta el ensayo con los paquetes de dos distribuidoras reales (sus
      grafos del gemelo y las curvas propias de la distribuidora de prueba).
- [x] T3. MASAC con BenchMARL y CTDE; inferencia local sin GPU. (RF-2, RF-3, RF-14)
      Hecho cuando: en un caso de juguete la política supera al azar y se compara con PPO (074), con semilla fija.
      Hecho el 2026-11-27 sin BenchMARL (RF-14: no importa con torchrl 0.14.1; D:/csg/PM_IMPL/114/deps_benchmarl.log),
      con `masac_politica.py` en PyTorch y en CPU. `tools/masac_agente.py juguete --semilla 1 --episodios 80`
      (D:/csg/PM_IMPL/114/juguete_semilla1.json): MASAC queda en norma con un banco, una toma y la consigna (obras 10,
      maniobras 2, retorno −1,19) frente al azar (−4,08, en norma el 74 % de los episodios); con solo obras, MASAC usa
      dos bancos (20), como la escalera y NSGA-II, y la PPO GATv2 de la 074 tres (30), todos en norma y medidos igual.
- [x] T4. Registro de experiencia y modo sombra en la web, con explicación. (RF-7, RF-9, RF-11, RF-19, RF-21, RF-22,
      RF-23)
      Hecho cuando: pruebas 114:RF-7, RF-9, RF-11, RF-19, RF-21 a RF-23 en verde; la web propone sin aplicar.
      Hecho el 2026-11-27: `masac_sombra.py` (registro JSONL de decisiones con confirmaciones y deshechas, que vuelven
      como castigo; propuesta en sombra junto a la escalera con su explicación; guarda de dónde se escribe),
      `tools/masac_agente.py sombra` y la web: `POST …/agente/sombra` (trabajo en CPU con la red del gemelo y el motor
      abierto, sin DIgSILENT), `GET …/agente/sombra?project=` (propuestas y marcador) y `POST
      …/agente/sombra/decisiones/{id}` (confirmar o deshacer, solo al registro), con el bloque «Propuesta del agente (en
      sombra, no se aplica)» junto a las obras automáticas. Pruebas: `tests/test_masac_agente.py`,
      `tests/test_agente_sombra_web.py` y `frontend/test/agenteSombra.test.mjs` en verde; `npm test`, `tsc` y
      `npm run build` en verde (registros en D:/csg/PM_IMPL/114/).
- [ ] T5. Puertas de la fase 1 frente a NSGA-II con el oráculo y confirmación con DIgSILENT. (RF-8, RF-12)
      Hecho cuando: prueba 114:RF-8 en verde y una corrida real en un proyecto de prueba.
      Desde el 2026-12-03 la política de obras es la MAPPO-GAT (RF-55): su puerta es la de la 074 (`madrl_puerta.py
      aplicar`, con `--instalar` de RF-58) y la corrida real se hace con ella.
- [ ] T6. Comparación con MARLlib (MAPPO, MADDPG) en su entorno aparte. (RF-3)
      Hecho cuando: informe de la comparación en los mismos casos, con sus semillas.
      Nota del 2026-12-05 (L14): no tiene código que hacer en el conversor sin el entorno aparte: MARLlib pide Python 3.9
      y sus dependencias de entonces (ray, gym), que en este equipo no están (solo un CPython 3.9 suelto); la comparación
      es un entrenamiento, que va por Colab (113) y no en este lote.
- [ ] T7. [Colab] Entrenamiento de la fase 1 por el circuito de la 113. (RF-6, RF-12)
      Hecho cuando: candidato traído y examinado por sus puertas, con su evidencia aquí.
      Avance del 2026-11-28: el circuito está (T9) y ensayado en el equipo con una red sintética, en CPU y en CUDA, desde
      su paquete (`D:/csg/PM_IMPL/familias_colab/ensayo_masac_*.log`); falta la corrida en Colab con la red de un proyecto
      calibrado y su puerta local.
      Avance del 2026-12-03: las corridas de Pisco en Colab (bdb72a42 y b3f3d3aa) dejaron MASAC fuera de norma en 0 de 3
      semillas y MAPPO-GAT en norma en 3 de 3: el candidato de obras de la fase 1 es la MAPPO-GAT con la imitación de
      la T27 (RF-55, RF-56); MASAC se entrena para las transferencias (T26, T28).
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «114 T7» del cuaderno, 113:RF-91).
- [ ] T12. La escalera en el nivel de alimentador, con Pisco solo. (RF-33)
      Hecho cuando: `tests/test_masac_agente.py -k rf33` en verde con su rojo por aserción en la base, con las obras y
      los escenarios que deje la 074 T12; la T7 se cierra con un paquete de Pisco que ya los lleve. Desde el 2026-12-03,
      el paquete es el de la MAPPO-GAT (RF-55).
- [x] T13. Factibilidad antes de Colab y los defectos de la auditoría del 2026-12-01. (RF-34 a RF-39)
      Hecho cuando: `tests/test_masac_agente.py -k "rf34 or rf35 or rf36 or rf37 or rf38 or rf39"` y
      `tests/test_entrenamiento_remoto.py -k rf34` en verde con su rojo por aserción en la base, y el paquete de Pisco
      del 2026-12-01 queda rechazado por la factibilidad con su motivo (sobretensión en valle sin acción).
      Hecho el 2026-12-01, con la red real (CSG_RED_SISTEMA, el Sistema Pisco VNR-GIS del paquete de ese día): rojo por
      aserción en la base en D:/csg/PM_IMPL/114_T13_rojo.log (RF-36: el agente de la SET de la barra del SEIN sin
      acciones; RF-38: transiciones con la máscara [True, False…]; RF-39: observación de 23 en vez de 39; 074:RF-27: la
      penalidad no cambia con el multiplicador; RF-34: el paquete salía sin comprobar); verde las 9 y las 136 de MASAC,
      sombra y Colab. En esa red la factibilidad dice «1 violación sin ninguna acción que la corrija» (sobretensión en
      valle) en 2 s; con el banco automático declarado la escalera llega a norma en máxima y en valle (un banco nuevo y
      uno existente hecho automático), y de 39 agentes quedan 21. El costo del banco automático no está en el perfil
      (`escalera.costos_unitarios.banco_automatico`): sin él la web no lo ofrece y la factibilidad lo pide.
- [ ] T14. Campaña de BenchMARL, flujo por subred, currículo y atención de AC-MASAC. (RF-40 a RF-43, RF-92)
      Hecho cuando: pruebas -k "rf40 or rf41 or rf42 or rf43" en verde con su rojo, y una corrida de Pisco en Colab con
      su paquete factible que llega a norma en las etapas que la escalera resuelve. Desde el 2026-12-03 la corrida es la
      de MASAC en las transferencias de un sistema real (T28), no la de las obras (RF-55, RF-59).
      Avance del 2026-12-05 (L14): RF-41 con RF-92: `EntornoAgente(por_subred=True)` y `--por-subred` en `entrenar` y
      `transferencias`; pruebas 114:RF-41 y RF-92 en verde. En la red real de la T13 el flujo entero tarda unos 0,1 s
      con Z-bus, así que ahí la subred no ahorra; sirve en sistemas mayores. Faltan RF-40, RF-42 y RF-43 y la corrida.
- [ ] T15. El control en los módulos del conversor, en sombra. (RF-44)
      Hecho cuando: cada módulo (a) a (d) tiene su entorno factible, su puerta frente al método actual y su prueba.
      El módulo (c), las transferencias, tiene su entorno desde la T26 (RF-59 a RF-62); falta su puerta frente a la
      escalera en un sistema real (T28).
      Nota del 2026-12-05 (L14): (a), (b) y (d) piden un entorno por hora (las 24 del día de máxima, con la curva de
      cada alimentador) y su regla de comparación de la 073, la 014 y la 094; no entran en este lote y quedan abiertas.
      Para la (c), `tools/masac_agente.py estudios` (RF-91) da los estudios que admite la red real (T28).
- [ ] T8. Fases siguientes (calibración, cargas nuevas, estudios, modelos, RAG, director): cada una con su ampliación de
      esta spec antes de implementarla. (RF-6)
      Hecho cuando: cada fase tiene sus RF y sus tareas en esta spec, aprobados por el usuario, y su puerta superada.
- [x] T10. Valle, terna y banco de la escalera, la mejor política, hiperparámetros de referencia y parada temprana.
      (RF-28, RF-29, RF-30, RF-31, RF-32)
      Hecho cuando: `pytest -q tests/test_masac_ajustes.py` en verde con su rojo en la base, y la configuración de
      referencia mejor que la anterior en la red de juguete. Hecho el 2026-11-29: rojo sobre 76c93c2a en
      D:/csg/PM_IMPL/rf_obras_rojo.log; comparación en D:/csg/PM_IMPL/masac_referencia/ (12 barras: 3 de 3 semillas en
      norma frente a 1 de 3; en Pisco, 40 agentes y unos 4,8 s por episodio en la GPU local).
- [x] T9. Entrenar desde ficheros, en CPU o CUDA, y la puerta local de lo que vuelve de Colab. (RF-24, RF-25, RF-26,
      RF-27)
      Hecho cuando: pruebas 114:RF-24 a RF-27 de `tests/test_masac_agente.py` en verde con su rojo por aserción.
      Hecho el 2026-11-28: `tools/masac_agente.py entrenar` y `examinar` (`masac_sombra.examinar_politica` e
      `instalar_politica`, `masac_entorno.parametros_de`, MASAC con su dispositivo); rojo por mutación en
      `D:/csg/PM_IMPL/familias_colab/rojo_mutaciones.log`.
- [ ] T16. Un episodio por alimentador al terminar sus obras en la web, con su procedencia. (RF-45)
      Hecho cuando: la corrida de los cuatro sistemas de la distribuidora deja sus episodios, uno por alimentador con obras
      o sin ellas, y la prueba 114:RF-45 en verde con su rojo por aserción.
      Avance del 2026-12-03 (rama agente/coordinacion-agentes-114): `coordinacion_agentes.episodios_de_escalera` y
      `AlmacenEpisodios` (un fichero por fuente y distribuidora, la red por su huella, la procedencia de la 050 y sin
      repetir la misma medida); la escalera de la web los guarda al terminar (`services.AL_TERMINAR_ESCALERA`, que
      registra `agente_sombra_api`). Prueba 114:RF-45 en verde, rojo por aserción en
      D:/csg/PM_IMPL/114/rojos_coordinacion_20261203.log. Falta la corrida de los cuatro sistemas en DIgSILENT.
- [ ] T17. La política ordena la escalera en sombra y la puerta mide el ahorro sin cambiar la obra. (RF-46)
      Hecho cuando: en los alimentadores apartados de un sistema real, la misma obra elegida que la escalera con menos
      variantes medidas en DIgSILENT, y la prueba 114:RF-46 en verde.
      Avance del 2026-12-03: `orden_de_la_politica`, `puerta_del_orden` (misma obra elegida, variantes y minutos que se
      ahorran; sin pasar si su orden llega a una variante sin medir) y `puerta_del_orden_en_episodios`, que se corre
      sobre los episodios de la T16. Prueba 114:RF-46 en verde con su rojo por aserción. Falta correrla con los
      episodios de los alimentadores apartados de un sistema real medido en DIgSILENT, con la política MAPPO-GAT de
      obras (RF-55) que deje la T27.
- [ ] T18. Pronóstico, crecimiento de fijos y oráculo físico en el entorno. (RF-47, RF-48)
      Hecho cuando: la observación lleva la demanda por año del pronóstico aceptado y el paso usa el PINN con su puerta
      aprobada o la subred, con las pruebas 114:RF-47 y RF-48 en verde.
      Avance del 2026-12-03: el entorno recibe `demanda` (la proyección aceptada de la 031 por año con su intervalo y el
      crecimiento de los fijos de la 105) en la observación del alimentador y sortea el año y el factor de cada episodio;
      MAPPO-GAT lo ve en sus barras con `grafo_del_anio`. El paso usa el PINN del conjunto publicado si su dominio vale
      para la red y, si no, el motor abierto, y lo dice (`elegir_evaluador`, `OraculoConRespaldo`). Pruebas 114:RF-47 y
      RF-48 en verde con su rojo por aserción. Falta: una política entrenada con el tramo de demanda (el paquete de
      Colab aún no lo lleva; la de la web propone sin él y lo dice) y el flujo por subred de RF-41 (T14).
      Avance del 2026-12-05 (L14): el flujo por subred está (RF-41, RF-92, en la T14) y las redes sin demanda medida ya
      tienen sus escenarios desde el patrón (RF-94, T2); queda la política entrenada con el tramo de demanda (Colab).
- [ ] T19. El asistente explica, traduce órdenes y registra correcciones; el director coordina. (RF-49, RF-50)
      Hecho cuando: una propuesta del agente en sombra se explica en la web con lo que la confirmó y una corrección del
      operador queda como episodio, con las pruebas 114:RF-49 y RF-50 en verde.
      Avance del 2026-12-03: la web pide la propuesta al `Director` (pronóstico, oráculo, agente, DIgSILENT pendiente y
      asistente); cada decisión dice con qué se midió, que DIgSILENT aún no la confirma y sus versiones; el trabajo deja
      la explicación en su registro; deshacer o confirmar deja un episodio de corrección separado por la fuente. Pruebas
      114:RF-49 y RF-50 (y la de la web) en verde con su rojo por aserción. Falta: `tarea_del_agente` en el catálogo de
      tareas del asistente (070) y la confirmación de DIgSILENT en la explicación tras una corrida real.
      Nota del 2026-12-05 (L14): `coordinacion_agentes.tarea_del_agente` ya traduce las órdenes; darla de alta en el
      catálogo de tareas del asistente es de `aplicacion/asistente/` (070), fuera de los ficheros de este lote.
- [x] T22. Contrato de versiones común a los agentes y a los modelos que los alimentan. (RF-53, RF-54)
      Hecho cuando: pruebas 114:RF-53 y RF-54 en verde con su rojo por aserción, y cada propuesta en sombra de la web
      queda registrada con sus versiones.
      Hecho el 2026-12-03: `ContratoVersiones`, `conflictos`, `publicable` y el aviso de la proyección emitida con otro
      ganador del ciclo común; la prueba de la web comprueba las versiones en el registro de experiencia. Rojo por
      aserción en D:/csg/PM_IMPL/114/rojos_coordinacion_20261203.log.
- [ ] T20. Las tareas de RF-51 (a) a (d), cada una con su puerta frente al método actual. (RF-51, RF-96)
      Hecho cuando: cada tarea en sombra en un sistema real con su puerta y su prueba 114:RF-51.
      Desde el 2026-12-03 la (a), las transferencias con las fallas del histórico, se entrena con MASAC en el entorno de
      la T26.
      Avance del 2026-12-05 (L14): la (c) tiene su código (RF-96): `masac_escenarios.transferencias_no_declaradas` y
      `cambios_por_set`, y la SET los ve con `EntornoAgente(cambios_perfil=...)`; pruebas 114:RF-96 en verde. La (b) son
      los escenarios del crecimiento de los fijos de RF-47 (`escenario_de_demanda` con `crecimiento_de_evolucion`). La
      (a) pide medir la energía no suministrada: con la falla, las barras sin fuente salen como isla y no como violación
      (spec 024), así que un escenario N-1 parecería en norma; queda con la (d) y las puertas en un sistema real.
- [ ] T21. [Colab] Un ciclo completo con los episodios de los cuatro sistemas. (RF-52)
      Hecho cuando: la 050 abre el ciclo con los episodios nuevos, el candidato vuelve de Colab, pasa o pierde la puerta
      local con su diagnóstico, y nada se publica sin ella. El candidato de obras es la MAPPO-GAT (RF-55, RF-56); el de
      las transferencias, MASAC (RF-59).
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «114 T21» del cuaderno, 113:RF-91).
- [x] T23. Las obras en sombra con MAPPO-GAT, sin entrenar en la web ni volver a MASAC. (RF-55, RF-57, RF-58)
      Hecho cuando: `pytest tests/test_mappo_sombra.py tests/test_agente_sombra_web.py` en verde con su rojo por aserción
      en la base 65d90b5e.
      Hecho el 2026-12-03: `mappo_sombra.proponer_mappo_en_sombra` (el director la usa si la política es MAPPO-GAT),
      `agente_sombra.politica_de_obras` y `exigir_politica_de_obras` (carpeta `modelo_mappo`; sin ella, 400 antes de
      encolar) y `madrl_puerta.py aplicar --instalar`. Rojo en la base 65d90b5e (las funciones no existían) en
      D:/csg/PM_IMPL/114/mappo_masac_20261203_rojo.log, rojo por aserción de cada RF de la T23 a la T26 con una
      mutación en D:/csg/PM_IMPL/114/mappo_masac_20261203_rojo_mutaciones.log (21 de 22 por aserción; la de RF-60
      entre sistemas, sin el agente común, no forma el entorno: RF-61) y verde en
      D:/csg/PM_IMPL/114/mappo_masac_20261203_verde.log.
- [x] T24. Imitación de la escalera antes de PPO. (RF-56)
      Hecho cuando: `pytest tests/test_mappo_sombra.py -k rf56` en verde con su rojo por aserción en la base, y
      `madrl_entrenar.py --episodios CARPETA` imita los episodios de la carpeta antes de PPO.
      Hecho el 2026-12-03: `demostraciones_de` y `preentrenar_por_imitacion` en `madrl_politica.py`; con las
      pruebas de la T23.
- [x] T25. MASAC con la recompensa escalada, los multiplicadores en el estado, memoria de 10⁵ y métricas. (RF-63 a
      RF-66)
      Hecho cuando: `pytest tests/test_masac_ajustes.py -k "rf63 or rf64 or rf65 or rf31"` en verde con su rojo por
      aserción en la base.
      Hecho el 2026-12-03, con las pruebas de la T23 (`tests/test_masac_ajustes.py`).
- [x] T26. Entorno de MASAC para las transferencias y los estudios de 2 o 3 alimentadores. (RF-59 a RF-62, RF-67)
      Hecho cuando: `pytest tests/test_masac_transferencias.py` en verde con su rojo en la base, y MASAC encuentra en la
      red sintética la transferencia que da la referencia, en un sistema y entre dos sistemas por su SET.
      Hecho el 2026-12-03: `masac_transferencias.py` y `tools/masac_agente.py transferencias`; MASAC la encuentra
      en 3 de 3 semillas en un sistema y entre dos (30 episodios). La máscara ya no deja dos transferencias con la
      misma maniobra: abrir los dos seccionadores aislaba las colas y la red parecía en norma. Con las pruebas de la T23.
- [ ] T27. [Colab] MAPPO-GAT de obras en Pisco con la imitación de sus episodios, y su puerta. (RF-55, RF-56, RF-58)
      Hecho cuando: el paquete de Colab lleva los episodios de la T16 con los mismos seudónimos que su red, el candidato
      vuelve con su `metricas.csv`, pasa o pierde la puerta de la 074 con su diagnóstico y, si pasa, queda instalado en
      sombra.
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «114 T27» del cuaderno, 113:RF-91); el paquete de MAPPO-GAT ya lleva los episodios de la escalera del proyecto con los seudónimos de su red (113:RF-89).
- [ ] T28. MASAC en las transferencias de un sistema real, frente a la referencia y a la escalera. (RF-59, RF-62, RF-91)
      Hecho cuando: `tools/masac_agente.py transferencias` en 2 alimentadores de un sistema y en 2 de sistemas distintos
      de una red real (`CSG_RED_SISTEMA`) acierta o empata con la referencia, con su informe.
      Avance del 2026-12-05 (L14): `tools/masac_agente.py estudios` (RF-91) da los pares de la red con su referencia,
      sin entrenar; prueba 114:RF-91 en verde, también con la red real. En el grafo del gemelo del sistema real de la T13
      (`CSG_RED_SISTEMA`) no hay ningún estudio: sus 21 `ElmCoup` son las cabeceras y ninguna de sus 22 líneas abiertas
      une dos alimentadores. Para correr la T28 hace falta un grafo que traiga los seccionadores de las líneas (el
      gemelo los lee de DIgSILENT, `tools/digital_twin_snapshot_pf.py`) u otro sistema con enlaces, y el entrenamiento.
- [x] T29. La metodología por entregable, sus huecos y los límites por nivel de tensión. (RF-68 a RF-70)
      Hecho cuando: `pytest tests/test_metodologia_agentes.py -k "rf68 or rf69 or rf70"` en verde con su rojo en la base.
      Hecho el 2026-12-03: `dominio/metodologia_entregables.py`; rojo en D:/csg/PM_IMPL/NORMA_AGENTES/rojo_1_sin_codigo.log (sin el módulo) y
      verde en D:/csg/PM_IMPL/NORMA_AGENTES/verde_1_nuevas.log.
- [x] T30. El catálogo de módulos estándar por clase de obra y el rechazo de lo que no está. (RF-71, RF-72)
      Hecho cuando: `pytest tests/test_metodologia_agentes.py -k "rf71 or rf72"` en verde con su rojo en la base.
      Hecho el 2026-12-03: `aplicacion/modulos_estandar.py`; con los registros de la T29.
- [x] T31. Los agentes de obras con el catálogo, los límites y el costo del PIT, y la norma en su resultado. (RF-73, RF-74)
      Hecho cuando: `pytest tests/test_metodologia_agentes.py -k "rf73 or rf74"` en verde con su rojo por aserción en la
      base, y `tests/test_madrl_obras.py` sigue en verde.
      Hecho el 2026-12-03: `ParametrosObras.modulos`, `entregable` y `citas`, `Accion.modulo` y el rechazo en
      `madrl_obras.aplicar`; `adaptadores/agentes_norma.py`. Rojo sin los cambios en los existentes en
      D:/csg/PM_IMPL/NORMA_AGENTES/rojo_2_sin_cambios_en_existentes.log; afectadas en D:/csg/PM_IMPL/NORMA_AGENTES/verde_2_afectadas.log.
- [x] T32. Los límites del gemelo y del PINN desde la norma por nivel. (RF-75)
      Hecho cuando: `pytest tests/test_metodologia_agentes.py -k rf75` en verde y las del gemelo siguen en verde.
      Hecho el 2026-12-03: `evaluacion.limites_de_la_norma` y `registro`/`kv` en `limites_del_sistema` y
      `integration.limites_combinados`. Enganche para el integrador: las llamadas de `services.py` a
      `limites_combinados` (hoy sin registro) pasan el registro del espacio y la tensión del sistema.
- [x] T33. Los optimizadores con la tasa, la vida y los límites de la metodología. (RF-76)
      Hecho cuando: `pytest tests/test_metodologia_agentes.py -k rf76` en verde.
      Hecho el 2026-12-03: `modulos_estandar.parametros_con_la_norma`. Enganche para el integrador:
      `optimizacion_oraculo.py` (de la tarjeta de fases) toma hoy sus límites de `escalera_optima.Parametros`; con esta
      función se los da la norma.
- [x] T34. El asistente contesta la metodología de cada entregable y la selección de módulos del PIT con citas. (RF-77)
      Hecho cuando: `pytest tests/test_metodologia_agentes.py -k rf77` en verde sobre la biblioteca de la entrega.
      Hecho el 2026-12-03: `corpus_normativo.metodologia_de`; sin entrenar nada en la GPU.
- [x] T35. La escalera del PIT con el flujo de distribución, sus vinculantes, su confirmación y sus episodios. (RF-78 a
      RF-81, RF-85)
      Hecho cuando: `pytest tests/test_pit_escalera_f100.py -k "rf78 or rf79 or rf80"` y
      `tests/test_metodologia_agentes.py -k rf81` en verde con su rojo en la base.
      Hecho el 2026-12-03: `adaptadores/pit/escalera.py`, `grupos` y `largo` en `escalera_optima.elegir` y el tipo
      `obras_pit` en `coordinacion_agentes`.
- [x] T36. Las cargas concentradas del PIT desde el F-100, una celda que cambia el diagnóstico y sin red de MT. (RF-82 a
      RF-84)
      Hecho cuando: `pytest tests/test_pit_escalera_f100.py -k "rf82 or rf83 or rf84"` en verde con su rojo en la base.
      Hecho el 2026-12-03: `adaptadores/pit/demanda_f100.py`. Enganche para el integrador: `diagnostico.diagnosticar`
      (tarjeta de fases) debe aceptar `demanda=` ya armada para las redes con varias barras de carga por SET (el .pfd).
- [x] T37. Las obras del PIT aprobado por módulo, su costo y como vinculantes. (RF-85 a RF-87)
      Hecho cuando: `pytest tests/test_pit_escalera_f100.py -k "rf86 or rf79"` en verde con su rojo en la base.
      Hecho el 2026-12-03: `adaptadores/pit/obras_aprobadas.py`.
- [x] T38. El modelo oficial del área registrado por periodo, sus casos por año y el plan de la sonda. (RF-88 a RF-90)
      Hecho cuando: `pytest tests/test_pit_escalera_f100.py -k "rf88 or rf89"` en verde y
      `tools/pit_modelo_area_pf.py --help` responde.
      Hecho el 2026-12-03: `aplicacion/pit/modelo_area.py` y la sonda `tools/pit_modelo_area_pf.py`.
- [ ] T39. [DIgSILENT] La sonda sobre una copia del modelo oficial del AD08: inventario y cargas del F-100 por año. (RF-89,
      RF-90)
      Hecho cuando: con DIgSILENT libre, `tools/pit_modelo_area_pf.py --leer` sobre una copia del proyecto importado del
      .pfd del AD08 lista sus barras, sus cargas por barra, sus transformadores de tres devanados y sus casos; el plan de
      `plan_de_cargas` con el F-121 del expediente corre el flujo de cada año y restituye el estado (`cambios` vacío);
      la copia se borra al terminar.
- [ ] T40. [DIgSILENT] La elegida de la escalera del PIT del AD08 confirmada en DIgSILENT. (RF-80)
      Hecho cuando: la lista de `confirmacion_en_digsilent` se aplica en una copia del modelo del AD08 y DIgSILENT
      confirma (o no, con su mensaje) que cumple en cada año; la copia se borra al terminar.
- [ ] T41. Reproducción del PIT aprobado del AD08: la escalera llega a sus obras o explica cada diferencia. (RF-78, RF-85
      a RF-87)
      Hecho cuando: una prueba con los libros del expediente (variable `CSG_PIT_AD08_DIR`, fuera de git: F-100, F-300_400
      y las alternativas de mínimo costo por SET) compara la elegida de la escalera con las obras del F-305 aprobado y con
      sus Alt1/Alt2, y explica cada diferencia con su causa; sus episodios quedan con origen `pit_aprobado`.
- [ ] T42. Integración de los enganches en los ficheros de la tarjeta de fases y en la web. (RF-73, RF-75, RF-76, RF-83)
      Hecho cuando: el integrador une `diagnosticar(demanda=)`, el registro en `limites_combinados` de `services.py`,
      `parametros_con_la_norma` en `optimizacion_oraculo.py` y `parametros_obras_de_la_norma` en
      `agente_sombra.parametros_de_red`, con sus pruebas en verde.
- [ ] T43. Los criterios de desempeño del PIT y las observaciones de Osinergmin como reglas citadas. (RF-69, RF-70)
      Hecho cuando: los criterios N-1 (±10 % de tensión, sobrecarga hasta 120 %: pág. 101 de la propuesta del AD08) y las
      lecciones de los Informes Técnicos 595 a 601-2026-GRT entran en la biblioteca solo con la norma que los da (texto de
      la RCD 217-2013 en `D:/csg/NORMATIVA_OSINERGMIN/PIT_NORMA/`, hoy ausente) o como referencia rotulada, nunca como
      constante.
- [ ] T44. La tarjeta del agente en sombra pide el tamaño del banco cuando el perfil no lo da para la tensión de la red. (RF-97)
      Hecho cuando: la e2e F14 propone con el perfil de la ficticia sin su banco de 10 kV, escribiendo el banco en la tarjeta.
- [ ] T45. Los agentes de obras con los escalones, los costos y la vara de la escalera del conversor. (RF-98 a RF-103)
      Hecho cuando: `madrl_obras.escalones_de` da las obras de bancos, sección, terna y regulador con las funciones de
      `escalera_optima` y sus motivos; MASAC y MAPPO-GAT no tienen `automatico` ni `costo_banco_automatico`;
      `agente_sombra.costos_de_red` usa `costos_de_alternativas`; los bancos van por módulo de su tensión con tope de
      valle; la factibilidad de las dos familias con `CSG_RED_SISTEMA` de Pisco da `factible: True` o la violación que
      queda; una política sin `acciones: escalera-v1` se rechaza; pruebas 114:RF-98 a RF-103 en verde, y el humo de
      `madrl_entrenar.py` y `masac_agente.py entrenar` en CPU con esa red termina con 0. Queda fuera de este fichero y
      pendiente del integrador: `masac_sombra.medir_obras` (módulos por `x.q_mvar`), `adaptadores/madrl_puerta.obra_de`
      (`q_kvar` del módulo y la sección y el regulador) y `madrl_politica.observacion_grafo` (tipo de la sección y del
      regulador), y el ajuste de `test_entrenamiento_remoto.py` (113) que esperaba el rechazo de Pisco.
- [x] T46. La política MAPPO-GAT ve el escalón de la escalera y las magnitudes de cada obra. (RF-104 a RF-107)
      Hecho cuando: `tests/test_madrl_observacion_escalera.py` en verde con su rojo por aserción en la base, también con
      `CSG_RED_SISTEMA` (la red real, sin omitidas): el one-hot con todos los tipos de la escalera, la sección y la
      terna del mismo tramo con logits distintos, las magnitudes acotadas y sin cambiar tras una obra, el PPO y la
      imitación con la dimensión nueva, y una política `gatv2-lagrange-v2` rechazada pidiendo reentrenarla.
      Hecho el 2026-12-06: `madrl_politica.TIPOS_OBRA`, `MAGNITUDES_OBRA`, `tipo_de_obra`, `magnitudes_de_obra` y
      `OBSERVACION = 'gatv2-escalera-v3'`, con los tipos y las magnitudes en el manifiesto. Rojo por aserción en la base
      (7 de 7, la sección y la terna del mismo tramo con el mismo logit) en
      <repositorio>/datos/registros/puertas/puertas_0512/madrl_obs/rojo.log; verde en <repositorio>/datos/registros/puertas/puertas_0512/madrl_obs/verde.log. Cierra la
      parte de `observacion_grafo` que la T45 dejaba al integrador. Las políticas MAPPO-GAT de Colab anteriores se
      reentrenan; las MASAC, no (su contrato de acciones sigue en `escalera-v1`).
- [x] T47. Las reglas del conversor en un registro común para la escalera y los agentes. (RF-108 a RF-113)
      Hecho cuando: `dominio/reglas_conversor.py` con sus ocho reglas y su huella; la calibración, MAPPO-GAT, MASAC, sus
      transferencias y el empaquetado de Colab las leen de allí; `tests/test_reglas_conversor.py` y las pruebas 114:RF-109
      a RF-112 de los agentes en verde con su rojo en la base.
      Hecho el 2026-12-07 en la rama `feat/ia-control-0712` (evidencia en
      <repositorio>/datos/registros/puertas/puertas_0612/ia_0712/).
- [ ] T48. Evaluador por fases del motor abierto en los agentes. (RF-114)
      Hecho cuando: un `MotorAbiertoFases` sobre `flujo_fases.resolver_red` da la tensión y la carga por fase a MAPPO-GAT
      y MASAC; con `CSG_RED_SISTEMA` la observación de Pisco trae las tres fases y un tramo monofásico desequilibrado se ve.
- [ ] T49. Entorno de sistemas y empresas con el año del PIDE como paso. (RF-115)
      Hecho cuando: un entorno con dos sistemas y dos empresas sintéticas y con la red real forma sus agentes y
      coordinadores sin tamaños fijos, y cada paso es un año con las obras heredadas con su año de entrada.
- [ ] T50. Recompensa vectorial con CAPEX/SICODI, pérdidas, ENS y violaciones; valor presente y Pareto. (RF-116)
      Hecho cuando: la recompensa sale con sus cuatro componentes y su VP a 10 años de la cadena de costos de la
      escalera; sin un costo, el entorno dice cuál falta; el frente de Pareto se guarda con la política.
- [ ] T51. Acciones de operación del conversor (cargar TXT, MDB, VNR-GIS, leer libros, convertir, calibrar, estudios)
      por el catálogo y el validador del asistente. (RF-117)
      Hecho cuando: un agente carga una fuente de cada clase y lee los libros de un espacio de prueba por el catálogo de
      tareas; una tarea fuera del catálogo o rechazada no se ejecuta y su motivo entra en la observación.
- [ ] T52. Arnés de hilos de los agentes: registro, cancelación por fichero y retoma. (RF-118)
      Hecho cuando: dos entornos corren en hilos a la vez con su registro de episodios; uno se cancela por su fichero y
      al retomarlo sigue desde su último episodio, sin tomar DIgSILENT ni la GPU fuera de turno.
- [ ] T53. Estudios del motor abierto como restricciones de los agentes (spec 117 T5 a T9). (RF-119)
      Hecho cuando: N-1, cortocircuito IEC 60909 y confiabilidad del motor abierto entran como escudo y multiplicadores, y
      su paridad con DIgSILENT en Pisco queda en la tolerancia de la 117.
- [ ] T54. Agentes en los módulos PIDE, PIT y VAD; avisos al VNR. (RF-120)
      Hecho cuando: las carteras propuestas por los agentes pasan por los módulos normados y sus cifras se recalculan; el
      VNR recibe solo avisos.
- [ ] T55. Director LLM sobre el catálogo de tareas, con el RAG y el asistente. (RF-121)
      Hecho cuando: el director elige la tarea siguiente con su explicación, un plan inválido se corrige una vez o sigue
      la secuencia determinista, y en ≥ 99 % de los planes de prueba la tarea es válida.
- [ ] T57. Las redes de los cuatro sistemas y de las distribuidoras desde su VNR-GIS oficial, para entrenar y examinar. (RF-123)
      Hecho cuando: el corpus tiene el grafo de Pisco, Nasca, Ica y Chincha con su huella, y el de al menos una
      distribuidora convertida desde su paquete oficial descargado desde la web con su tamaño a la vista; el paquete de
      Colab los lleva con seudónimos y el examen separa sistemas no vistos.
- [x] T58. Las carteras de PIDE como demostraciones del coordinador y la reproducción de la cartera aprobada. (RF-124)
      Hecho cuando: `pytest -q tests/test_madrl_pide.py -k rf124` en verde con su rojo; con los episodios de antecedentes
      reales de la empresa de referencia salen las demostraciones con su peso y la cuenta de lo que no entra.
      Hecho el 2026-12-07: `adaptadores/madrl_pide.demostraciones_de_coordinador` y `reproduccion_de_cartera`; con los
      255 episodios de antecedentes de la empresa de referencia, 220 demostraciones (103 del aprobado vigente, 117 del
      anterior), 28 de la alternativa descartada y 7 sin familia fuera. Evidencia en
      <repositorio>/datos/registros/puertas/puertas_0612/ia_0712b/.
- [x] T59. El diagnóstico del PIDE de los tres casos como etiqueta de los agentes, con su exactitud. (RF-125)
      Hecho cuando: `pytest -q tests/test_madrl_pide.py -k rf125` en verde con su rojo.
      Hecho el 2026-12-07: `lectura_del_flujo`, `ejemplo_de_diagnostico`, `etiquetas_de_diagnostico` y
      `exactitud_del_diagnostico` sobre `pide.diagnosticar`; evidencia en la misma carpeta que la T58.
- [x] T60. La recompensa de «Con proyecto» con los criterios de selección de alternativas del PIDE. (RF-126)
      Hecho cuando: `pytest -q tests/test_madrl_pide.py -k rf126` en verde con su rojo.
      Hecho el 2026-12-07: `recompensa_por_criterio_pide` sobre `pide_economia.priorizar`; evidencia en la misma carpeta.
- [ ] T61. El entrenamiento en Colab con las demostraciones del PIDE, el diagnóstico y la recompensa del PIDE sobre los
      cuatro sistemas. (RF-123 a RF-126)
      Hecho cuando: el paquete de Colab lleva las demostraciones, los ejemplos de diagnóstico y la recompensa; lo que
      vuelve pasa su puerta local con la reproducción de la cartera, la exactitud del diagnóstico y la recompensa
      media frente a la escalera, sobre un sistema no visto.
- [ ] T56. Puertas de toma de control y sombra. (RF-122)
      Hecho cuando: una política que no pasa VP, violaciones, concordancia o generalización se queda en sombra con su
      motivo, y una que pasa queda registrada en control con su evidencia.
- [x] T62. Las reglas del registro en producción: episodios con su cuadre, caso, diagnóstico y modo; modos y protegidos
      de la sombra en los dos entornos y en la regla; el uso de los acopladores en el gemelo. (RF-125, RF-127 a RF-129)
      Hecho cuando: `pytest -q tests/test_reglas_conversor.py tests/test_masac_transferencias.py tests/test_mappo_sombra.py
      tests/test_digital_twin_escenarios.py tests/test_madrl_pide.py -k "rf125 or rf127 or rf128 or rf129"` en verde, con
      su rojo sobre la revisión fa30d25e.
      Hecho el 2026-12-07 en la rama `feat/ia-control-0712`, con código y pruebas sintéticas; la lectura real del
      ``aUsage`` queda en la T63.
- [ ] T63. [DIgSILENT] El gemelo de un proyecto importado guarda el ``aUsage`` de sus acopladores y la sombra dice qué
      maniobras quedan sin uso. (RF-129)
      Hecho cuando: una captura del gemelo de un sistema real trae ``uso`` en sus ramas ElmCoup y una propuesta en sombra
      de ese sistema lista las maniobras sin uso. Límite conocido: el DGS del conversor escribe un fusible de tramo puente
      con el ``aUsage`` de un seccionador (``dgs.USO_POR_CLASE``); su uso no lo distingue.

Avance del 2026-12-07 (rama integracion/ia-0712, código y pruebas en CPU; cada tarea sigue abierta hasta su «Hecho cuando»):
- T48: MotorAbiertoFases con la tensión y la carga de cada fase en MASAC y MAPPO-GAT (gatv2-escalera-fases-v1), reguladores
  y subred por fases (tests/test_masac_fases.py); falta releer el grafo real con sus letras de fase (082:RF-19).
- T49: adaptadores/madrl_anios.py (redes unidas y entorno por años); falta la red real.
- T50: dominio/recompensa_vectorial.py; falta conectarla al entorno con la cadena de costos real.
- T51: adaptadores/acciones_conversor.py; falta el ejecutor real de la web.
- T52: adaptadores/arnes_agentes.py.
- T53: adaptadores/n1_motor_abierto.py (N-1); faltan cortocircuito y confiabilidad.
- T55: aplicacion/director_agentes.py; falta el LLM local real.
- T56: dominio/puerta_control.py y adaptadores/registro_control.py.
- T57 y T61: el paquete de Colab con varias redes, la huella de las reglas y las demostraciones del PIDE
  (tests/test_colab_madrl_corpus.py); faltan la API y la pantalla para elegir proyectos, el cuaderno y la conversión
  de las 25 distribuidoras descargadas desde su VNR-GIS oficial.
- La regla «flujo_que_converge» (orden del usuario: no converger es un error que se corrige) y
  adaptadores/correcciones_convergencia.py; falta llevar sus demostraciones al almacén de episodios.