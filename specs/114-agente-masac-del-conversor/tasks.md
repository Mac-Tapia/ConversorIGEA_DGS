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
- [ ] T2. Escenarios desde VNR-GIS públicos con demanda generada desde las curvas propias. (RF-5)
      Hecho cuando: prueba 114:RF-5 en verde con un paquete sintético; ensayo con dos distribuidoras reales.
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
- [ ] T7. [Colab] Entrenamiento de la fase 1 por el circuito de la 113. (RF-6, RF-12)
      Hecho cuando: candidato traído y examinado por sus puertas, con su evidencia aquí.
      Avance del 2026-11-28: el circuito está (T9) y ensayado en el equipo con una red sintética, en CPU y en CUDA, desde
      su paquete (`D:/csg/PM_IMPL/familias_colab/ensayo_masac_*.log`); falta la corrida en Colab con la red de un proyecto
      calibrado y su puerta local.
      Avance del 2026-12-03: las corridas de Pisco en Colab (bdb72a42 y b3f3d3aa) dejaron MASAC fuera de norma en 0 de 3
      semillas y MAPPO-GAT en norma en 3 de 3: el candidato de obras de la fase 1 es la MAPPO-GAT con la imitación de
      la T27 (RF-55, RF-56); MASAC se entrena para las transferencias (T26, T28).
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
- [ ] T14. Campaña de BenchMARL, flujo por subred, currículo y atención de AC-MASAC. (RF-40 a RF-43)
      Hecho cuando: pruebas -k "rf40 or rf41 or rf42 or rf43" en verde con su rojo, y una corrida de Pisco en Colab con
      su paquete factible que llega a norma en las etapas que la escalera resuelve. Desde el 2026-12-03 la corrida es la
      de MASAC en las transferencias de un sistema real (T28), no la de las obras (RF-55, RF-59).
- [ ] T15. El control en los módulos del conversor, en sombra. (RF-44)
      Hecho cuando: cada módulo (a) a (d) tiene su entorno factible, su puerta frente al método actual y su prueba.
      El módulo (c), las transferencias, tiene su entorno desde la T26 (RF-59 a RF-62); falta su puerta frente a la
      escalera en un sistema real (T28).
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
- [ ] T19. El asistente explica, traduce órdenes y registra correcciones; el director coordina. (RF-49, RF-50)
      Hecho cuando: una propuesta del agente en sombra se explica en la web con lo que la confirmó y una corrección del
      operador queda como episodio, con las pruebas 114:RF-49 y RF-50 en verde.
      Avance del 2026-12-03: la web pide la propuesta al `Director` (pronóstico, oráculo, agente, DIgSILENT pendiente y
      asistente); cada decisión dice con qué se midió, que DIgSILENT aún no la confirma y sus versiones; el trabajo deja
      la explicación en su registro; deshacer o confirmar deja un episodio de corrección separado por la fuente. Pruebas
      114:RF-49 y RF-50 (y la de la web) en verde con su rojo por aserción. Falta: `tarea_del_agente` en el catálogo de
      tareas del asistente (070) y la confirmación de DIgSILENT en la explicación tras una corrida real.
- [x] T22. Contrato de versiones común a los agentes y a los modelos que los alimentan. (RF-53, RF-54)
      Hecho cuando: pruebas 114:RF-53 y RF-54 en verde con su rojo por aserción, y cada propuesta en sombra de la web
      queda registrada con sus versiones.
      Hecho el 2026-12-03: `ContratoVersiones`, `conflictos`, `publicable` y el aviso de la proyección emitida con otro
      ganador del ciclo común; la prueba de la web comprueba las versiones en el registro de experiencia. Rojo por
      aserción en D:/csg/PM_IMPL/114/rojos_coordinacion_20261203.log.
- [ ] T20. Las tareas de RF-51 (a) a (d), cada una con su puerta frente al método actual. (RF-51)
      Hecho cuando: cada tarea en sombra en un sistema real con su puerta y su prueba 114:RF-51.
      Desde el 2026-12-03 la (a), las transferencias con las fallas del histórico, se entrena con MASAC en el entorno de
      la T26.
- [ ] T21. [Colab] Un ciclo completo con los episodios de los cuatro sistemas. (RF-52)
      Hecho cuando: la 050 abre el ciclo con los episodios nuevos, el candidato vuelve de Colab, pasa o pierde la puerta
      local con su diagnóstico, y nada se publica sin ella. El candidato de obras es la MAPPO-GAT (RF-55, RF-56); el de
      las transferencias, MASAC (RF-59).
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
- [ ] T28. MASAC en las transferencias de un sistema real, frente a la referencia y a la escalera. (RF-59, RF-62)
      Hecho cuando: `tools/masac_agente.py transferencias` en 2 alimentadores de un sistema y en 2 de sistemas distintos
      de una red real (`CSG_RED_SISTEMA`) acierta o empata con la referencia, con su informe.
