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
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida real existente con la política
      MAPPO-GAT en un proyecto de prueba. Falta.
- [ ] T6. Comparación con MARLlib (MAPPO, MADDPG) en su entorno aparte. (RF-3)
      Hecho cuando: informe de la comparación en los mismos casos, con sus semillas.
      Nota del 2026-12-05 (L14): no tiene código que hacer en el conversor sin el entorno aparte: MARLlib pide Python 3.9
      y sus dependencias de entonces (ray, gym), que en este equipo no están (solo un CPython 3.9 suelto); la comparación
      es un entrenamiento, que va por Colab (113) y no en este lote.
- [x] T7. [Colab] Entrenamiento de la fase 1 por el circuito de la 113. (RF-6, RF-12)
      Hecho cuando: candidato traído y examinado por sus puertas, con su evidencia aquí.
      Avance del 2026-11-28: el circuito está (T9) y ensayado en el equipo con una red sintética, en CPU y en CUDA, desde
      su paquete (`D:/csg/PM_IMPL/familias_colab/ensayo_masac_*.log`); falta la corrida en Colab con la red de un proyecto
      calibrado y su puerta local.
      Avance del 2026-12-03: las corridas de Pisco en Colab (bdb72a42 y b3f3d3aa) dejaron MASAC fuera de norma en 0 de 3
      semillas y MAPPO-GAT en norma en 3 de 3: el candidato de obras de la fase 1 es la MAPPO-GAT con la imitación de
      la T27 (RF-55, RF-56); MASAC se entrena para las transferencias (T26, T28).
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «114 T7» del cuaderno, 113:RF-91).
      Cerrada el 2026-12-16 con la evidencia existente: los candidatos de Colab de bdb72a42 (red de Pisco calibrada)
      volvieron y pasaron por sus puertas: MAPPO-GAT archivado en la GPU el 01-12 (1 de 2 redes no vistas en norma,
      `D:/csg/PM_IMPL/madrl_puerta_20261201`) y MASAC rechazado el 06-12; la imitación sigue en la T27.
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
      Avance del 2026-12-09: (a), (b) y (d) con su entorno, su factibilidad, su puerta y sus pruebas, en
      `adaptadores/masac_horario.py` (`EntornoHorario`, 24 pasos por caso con la curva del día de máxima de cada
      alimentador, `curvas_del_dia` y `curvas_de_registros`, sobre el motor abierto) y la orden
      `tools/masac_agente.py horario`. Agentes: `alimentador:` conmuta sus bancos existentes y nuevos, `set:` mueve la
      toma declarada de su transformador y `sistema:` la consigna de su fuente; el perfil (d) los junta en «Sin
      proyecto» y «Con proyecto», con pérdidas y violaciones por hora. La factibilidad (RF-34, `factibilidad_horaria`)
      usa la vara de la escalera frente al método de cada hora (RF-101) y dice la hora y la violación sin acción. La
      puerta en sombra (`puerta_horaria`, RF-7: nada se aplica) llama sin reescribirlo al método actual: bancos fijos y
      horas de valle de `valle.valle_de_alcance` (073:RF-42) con `escalera_optima.cumple` y `cumple_en_valle`
      (073:RF-17) para (a); la toma de la red y la consigna de `demanda_medida.consigna_de_la_fuente` (021:RF-79) con
      `cumple` para (b); `perfil_tension.perfil` y `comparar` (094:RF-13, RF-14) para (d). `politica_de_referencia`
      (todas las combinaciones de cada hora hasta 256, RF-62) es la referencia de un agente entrenado, que se entrena
      solo en Colab.
      Evidencia (árbol de `tarea/0912-horario`, con `CSG_RED_SISTEMA` de un sistema real):
      `pytest tests/test_masac_horario.py` rojo antes (18 fallidas por aserción, sin el módulo) y verde después (18
      pasadas, la de la red real incluida). En la red real, el alimentador con 6 bancos (101 barras con su camino a la
      fuente, curva de forma tipo con el factor de valle medido del proyecto): los tres módulos factibles; la referencia
      horaria gana al método con 0 horas fuera de norma en los dos y 969,9 → 688,0 kWh (a), 969,9 → 963,6 kWh (b) y
      969,9 → 674,4 kWh (d). Falta para cerrar la T15: la puerta de la (c) frente a la escalera en un sistema real
      (T28) y la curva medida de cada alimentador del sistema real en lugar de la forma tipo (la carpeta de
      `CSG_RED_SISTEMA` no la trae; `curvas_de_registros` la saca de la medición de cabecera).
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
      Avance (09-12, con la evidencia existente; no se vuelve a correr): los cuatro sistemas no han terminado su «Con
      proyecto» por la web (Nasca e Ica interrumpidos o cancelados, Chincha sin proyecto vinculado), así que no hay
      episodios de los cuatro. Falta.
- [ ] T17. La política ordena la escalera en sombra y la puerta mide el ahorro sin cambiar la obra. (RF-46)
      Hecho cuando: en los alimentadores apartados de un sistema real, la misma obra elegida que la escalera con menos
      variantes medidas en DIgSILENT, y la prueba 114:RF-46 en verde.
      Avance del 2026-12-03: `orden_de_la_politica`, `puerta_del_orden` (misma obra elegida, variantes y minutos que se
      ahorran; sin pasar si su orden llega a una variante sin medir) y `puerta_del_orden_en_episodios`, que se corre
      sobre los episodios de la T16. Prueba 114:RF-46 en verde con su rojo por aserción. Falta correrla con los
      episodios de los alimentadores apartados de un sistema real medido en DIgSILENT, con la política MAPPO-GAT de
      obras (RF-55) que deje la T27.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): sin los episodios de la T16 no hay sobre qué
      correrla. Falta.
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
      Nota del 2026-12-09: darla de alta exige su clase en el intérprete y sus órdenes del maestro selladas (las
      pruebas de la 070 cuentan una por tarea del catálogo, `test_asistente_revisadas_maestro.py`), que es el
      currículo de la 068/069; falta eso y la confirmación de DIgSILENT tras una corrida real.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna explicación en la web con la
      confirmación de DIgSILENT tras una corrida real. Falta, con lo de la 070.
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
      Nota del 2026-12-09: la energía no suministrada de la (a) la mide el N-1 del motor abierto (las barras sin
      alimentar de `n1_motor_abierto`, T53, de otro responsable); falta conectarla a la (a) cuando la T53 cierre, la
      (d) y las puertas de las cuatro en un sistema real.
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
      En el flujo (2026-12-09): sin alternativas del operador, `por_anio._buscar_obras` sube `escalera_pit` (con
      `candidatas` y `parametros_pit`) con el catálogo de `pit.modulos_obra` que le pasa `armado`; las obras de años
      anteriores y las aprobadas van como vinculantes; `rutas_pit` lleva `confirmacion_en_digsilent` de cada escalera al
      plan de `tools/pit_pf.py`. Pruebas: `test_pit_por_anio.py -k rf78`, `test_pit_armado.py -k rf78` y
      `test_pit_web.py -k rf85`. La confirmación real sigue en la T40.
- [x] T36. Las cargas concentradas del PIT desde el F-100, una celda que cambia el diagnóstico y sin red de MT. (RF-82 a
      RF-84)
      Hecho cuando: `pytest tests/test_pit_escalera_f100.py -k "rf82 or rf83 or rf84"` en verde con su rojo en la base.
      Hecho el 2026-12-03: `adaptadores/pit/demanda_f100.py`. Enganche para el integrador: `diagnostico.diagnosticar`
      (tarjeta de fases) debe aceptar `demanda=` ya armada para las redes con varias barras de carga por SET (el .pfd).
- [x] T37. Las obras del PIT aprobado por módulo, su costo y como vinculantes. (RF-85 a RF-87)
      Hecho cuando: `pytest tests/test_pit_escalera_f100.py -k "rf86 or rf79"` en verde con su rojo en la base.
      Hecho el 2026-12-03: `adaptadores/pit/obras_aprobadas.py`.
      En el flujo (2026-12-09): `rutas_pit` lee el F-305 (el nombrado o el F-300 junto al F-100) y `por_anio` lo usa
      como vinculantes (`vinculantes_del_plan`, `red_con_vinculantes`); ver la 042 T112b.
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
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente de
      `tools/pit_modelo_area_pf.py --leer` sobre una copia del AD08. Falta.
      Relectura (09-12): el único registro del AD08 posterior es una tabla de transformadores por SET con su potencia de
      2026 (08-12, en los registros de datos), que no es la salida de la sonda: no lista barras, cargas por barra ni
      casos, ni corre el flujo por año. Falta (09-12): la sonda `--leer` y el plan de cargas del F-121 sobre una copia
      del proyecto del AD08, con `cambios` vacío y la copia borrada.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): solo la tabla de transformadores del AD08
      del 08-12; ninguna salida de `--leer`. No se cierra.
- [ ] T40. [DIgSILENT] La elegida de la escalera del PIT del AD08 confirmada en DIgSILENT. (RF-80)
      Hecho cuando: la lista de `confirmacion_en_digsilent` se aplica en una copia del modelo del AD08 y DIgSILENT
      confirma (o no, con su mensaje) que cumple en cada año; la copia se borra al terminar.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente. Falta, tras la T39.
      Relectura (09-12): sin la T39 no hay copia del AD08 en la que aplicar `confirmacion_en_digsilent`. Falta (09-12):
      la elegida aplicada en la copia y el veredicto de DIgSILENT por año.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): sin la T39 no hay copia en la que
      aplicarla. No se cierra.
- [x] T41. Reproducción del PIT aprobado del AD08: la escalera llega a sus obras o explica cada diferencia. (RF-78, RF-85
      a RF-87, RF-141)
      Hecho cuando: una prueba con los libros del expediente (variable `CSG_PIT_AD08_DIR`, fuera de git: F-100, F-300_400
      y las alternativas de mínimo costo por SET) compara la elegida de la escalera con las obras del F-305 aprobado y con
      sus Alt1/Alt2, y explica cada diferencia con su causa; sus episodios quedan con origen `pit_aprobado`.
      Hecho (2026-12-09, rama `tarea/0912-g-vad`): `adaptadores/pit/obras_aprobadas.py` lee el F-205 de cada análisis
      (alternativas con inversión, OyM, pérdidas y costo total; seleccionada; tasa, horizonte y año base que declara), el
      F-305 con costos de cada libro (las hojas F-305 sin costos son plantillas y se avisan; un libro de la Alt2 con su hoja
      rotulada «Alt1» se toma y se avisa) y sus componentes (ME, MN, aluminio, cobre); `reproducir_pit_aprobado` elige con
      `escalera_optima.elegir` (las alternativas, excluyentes, en un solo grupo por su costo total), comprueba la inversión
      de cada una (su F-305 al año base) y compara la elegida obra a obra con el plan, con causa o «sin causa»;
      `episodios_de_la_reproduccion` da un `obras_pit` por análisis con origen `pit_aprobado`. Corrida real con el
      expediente del AD08 (`CSG_PIT_AD08_DIR` o, sin ella, la carpeta del expediente de `CSG_PIT_F100`): 3 análisis de
      mínimo costo; en los 3, la elegida de la escalera es la Alt1, la seleccionada del F-205 y la que lleva el plan; la
      inversión de las 6 alternativas coincide con su F-305 al año base 2025 y la tasa 0,12 del F-205; de las 39 obras
      del plan, 19 se comparan con las elegidas (10 iguales) y 20 quedan como vinculantes sin análisis; 10 diferencias, 9
      con causa (una variante del módulo del transformador; 8 costos explicados por sus componentes: la MN y el cobre en
      las celdas, un factor común en dos líneas) y 1 «sin causa» (la longitud de una línea: 46,0 km en el análisis y
      46,6 km en el plan); 6 avisos (5 hojas plantilla, 1 hoja mal rotulada); 3 episodios guardados. Pruebas:
      `pytest -q tests/test_pit_escalera_f100.py -k rf141`, 3 verdes (la real con los libros del expediente); rojo con el
      `src` del índice: `ImportError: cannot import name 'expediente_del_f100'`. Limitación, dicha en el resultado: sin la
      red del área en el motor abierto (el .pfd lo lee la T39 en DIgSILENT), la escalera elige entre las alternativas del
      expediente y no propone obras propias; el F-300_400 del expediente es el de la propuesta que se toma como plan
      (como `rutas_pit._obras_aprobadas`).
- [x] T42. Integración de los enganches en los ficheros de la tarjeta de fases y en la web. (RF-73, RF-75, RF-76, RF-83)
      Hecho cuando: el integrador une `diagnosticar(demanda=)`, el registro en `limites_combinados` de `services.py`,
      `parametros_con_la_norma` en `optimizacion_oraculo.py` y `parametros_obras_de_la_norma` en
      `agente_sombra.parametros_de_red`, con sus pruebas en verde.
      Evidencia (2026-12-09, árbol de la integración del 09-12, con `CSG_RED_SISTEMA` de Pisco): la web pasa la
      demanda del F-100 por barra a `diagnosticar` (`rutas_pit`), `_limites_de_la_red` con el registro por nivel,
      el optimizador con la metodología si se pide y la sombra con `obras_con_la_norma`;
      `test_enganches_norma_agentes`, `test_pit_escalera_f100` y `test_pit_procedimiento -k t42` en verde (pytest
      del PIT: 46 passed, 1 skipped por `CSG_PIT_F100`).
- [x] T43. Los criterios de desempeño del PIT y las observaciones de Osinergmin como reglas citadas. (RF-69, RF-70)
      Hecho cuando: los criterios N-1 (±10 % de tensión, sobrecarga hasta 120 %: pág. 101 de la propuesta del AD08) y las
      lecciones de los Informes Técnicos 595 a 601-2026-GRT entran en la biblioteca solo con la norma que los da (texto de
      la RCD 217-2013 en `D:/csg/NORMATIVA_OSINERGMIN/PIT_NORMA/`, hoy ausente) o como referencia rotulada, nunca como
      constante.
      Nota del 2026-12-09: la RCD 217-2013 ya está en `config/normativa/rcd_217_2013*.json` y la RM 129-2009-MEM/DM da
      los criterios de desempeño del Área de Demanda 15 (`pit.area15.criterios_desempeno`: emergencia 0,90–1,10 p.u.
      desde 220 kV y 0,90–1,05 p.u. hasta 138 kV, sin sobrecargas), con su cita. Falta registrar como referencia
      rotulada los de la propuesta del AD08 (pág. 101, con la huella del documento) y las lecciones de los Informes
      Técnicos 595 a 601-2026-GRT leídas de su texto; su consumidor es el N-1 del motor abierto (T53).
      Hecho el 2026-12-09 (rama `tarea/0912-familias`): `config/normativa/rcd_217_2013_criterios_n1.json` registra la
      propuesta del AD08 como referencia rotulada (`solo_referencia`, pág. 101 del PDF, líneas 5406-5412 de su copia de
      texto, con `sha256` y `sha256_texto`: ±10 % de la tensión operativa y hasta 120 %) y los cuatro Informes Técnicos
      595, 597, 599 y 601-2026-GRT (vigentes con su RCD, `solo_referencia`), con ocho lecciones
      `pit.leccion_osinergmin.*`, cada una con su página, sus líneas, su cita y a qué se aplica (titulares como
      «[titular]»). `metodologia_entregables.criterios_n1` da los límites del N-1 por kV (Área 15: RM 129-2009, obliga;
      fuera: la referencia rotulada; sin regla: hueco nombrado), la demanda de la redundancia y las lecciones del N-1
      (`lecciones_osinergmin`); `n1_motor_abierto.EstudioN1Abierto(criterios=...)` juzga cada contingencia con ellos y
      deja en su registro el origen, las fuentes, los huecos y si la redundancia es exigible. Pruebas
      `tests/test_criterios_n1.py` (8, 114:RF-69 y RF-70): rojo por `TypeError` del consumidor
      (`D:/csg/PM_IMPL/T8_0912_familias/rojo_114_t43_criterios_n1.log`, 2 fallidas) y verde con
      `tests/test_n1_motor_abierto.py` (`verde_114_t43_criterios_n1.log`, 22 pasadas).
- [x] T44. La tarjeta del agente en sombra pide el tamaño del banco cuando el perfil no lo da para la tensión de la red. (RF-97)
  Cerrada (09-12) con la e2e completa sobre la integración de la 1.0: `npx playwright test -c test/e2e/playwright.config.mjs` 37 pasadas, 0 fallidas, 0 omitidas (`sin_omitidas.mjs` sale con 0); `f14_obras.e2e.mjs` (agente en sombra) propone con el perfil de la ficticia sin banco de 10 kV: la tarjeta pide «Banco (kvar)», no deja pedir la propuesta sin él y el operador confirma (el 422 de la proyección por año, corregido en el servidor).
      Hecho cuando: la e2e F14 propone con el perfil de la ficticia sin su banco de 10 kV, escribiendo el banco en la tarjeta.
- [x] T45. Los agentes de obras con los escalones, los costos y la vara de la escalera del conversor. (RF-98 a RF-103)
      Hecho cuando: `madrl_obras.escalones_de` da las obras de bancos, sección, terna y regulador con las funciones de
      `escalera_optima` y sus motivos; MASAC y MAPPO-GAT no tienen `automatico` ni `costo_banco_automatico`;
      `agente_sombra.costos_de_red` usa `costos_de_alternativas`; los bancos van por módulo de su tensión con tope de
      valle; la factibilidad de las dos familias con `CSG_RED_SISTEMA` de Pisco da `factible: True` o la violación que
      queda; una política sin `acciones: escalera-v1` se rechaza; pruebas 114:RF-98 a RF-103 en verde, y el humo de
      `madrl_entrenar.py` y `masac_agente.py entrenar` en CPU con esa red termina con 0. Queda fuera de este fichero y
      pendiente del integrador: `masac_sombra.medir_obras` (módulos por `x.q_mvar`), `adaptadores/madrl_puerta.obra_de`
      (`q_kvar` del módulo y la sección y el regulador) y `madrl_politica.observacion_grafo` (tipo de la sección y del
      regulador), y el ajuste de `test_entrenamiento_remoto.py` (113) que esperaba el rechazo de Pisco.
      Comprobado el 2026-12-09 (rama `tarea/0912-familias`, con la integración aplicada), punto por punto: lo del
      integrador está en el código (`medir_obras` por `agregados`, `obra_de` con `q_kvar`, sección y regulador, la
      observación con su tipo, y `test_113_rf34` espera `factible: True`); con `CSG_RED_SISTEMA` de Pisco,
      `test_agentes_escalera.py`, `test_madrl_obras.py`, `test_madrl_puerta.py`, `test_mappo_sombra.py`,
      `test_masac_agente.py`, `test_masac_ajustes.py` y `test_madrl_observacion_escalera.py`: «111 passed, 1 warning in
      710.81s», ninguna omitida, con la factibilidad de la red real (`test_114_rf102_la_red_real_es_factible_con_la_escalera`)
      y el humo de `madrl_entrenar.py` y `masac_agente.py entrenar` en CPU con esa red.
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
- [x] T48. Evaluador por fases del motor abierto en los agentes. (RF-114)
      Hecho cuando: un `MotorAbiertoFases` sobre `flujo_fases.resolver_red` da la tensión y la carga por fase a MAPPO-GAT
      y MASAC; con `CSG_RED_SISTEMA` la observación de Pisco trae las tres fases y un tramo monofásico desequilibrado se ve.
      Avance (2026-12-09, subagente motor0912, sin commit): `MotorAbiertoFases.predecir` da por el contrato de la 117
      el estudio, el motor, su versión y su estado, la carga de cada fase de cada tramo y transformador con 0 en la fase
      ausente y, sin fases, `por_fases` en falso con su motivo (117 T14, `-k "agentes and fases"` en verde). Falta:
      la red de Pisco de `CSG_RED_SISTEMA` (2026-11-28) no trae letras de fase en ninguna de sus 4 588 ramas, así que
      llega equilibrada con su motivo; se cierra con un grafo del gemelo capturado con sus fases.
      Avance (2026-12-09, subagente g_fases, sin commit): las letras salen, sin DIgSILENT, del DGS de la misma
      conversión VNR-GIS con que se importó ese proyecto (`digital_twin/fases_del_dgs.con_letras_del_dgs` y
      `tools/fases_del_grafo.py`: `phtech` de cada barra, `it2p` de cada cubículo, `nlnph`/`nt2ph` de cada tipo, con
      `dominio.fases_grafo.letras_de_barras`, la misma deducción que el lector de DIgSILENT). En Pisco se emparejan las
      4 583 barras y las 4 588 ramas por su nombre, 0 sin pareja ni sin letras, 975 ramas de menos de tres fases; el
      flujo por fases (pgm) converge en 0,5 s, un tramo de una fase lleva el 76,8 % en su fase y 0 en las otras, y el
      mayor desequilibrio entre fases de una barra es 0,16 p.u. Pruebas: `tests/test_masac_fases.py -k t48` (tres, con
      la red real `test_114_rf114_t48_la_red_real_trae_sus_tres_fases_y_se_ve_el_ramal_monofasico`): rojo por aserción
      con el módulo sin implementar (3 failed) y `tests/test_masac_fases.py` entero «19 passed» con
      `CSG_RED_SISTEMA` = copia de la carpeta de Pisco más su DGS. Falta: poner el DGS de la conversión
      (`SISTEMA_PISCO.dgs` de la ejecución VNR-GIS del 2026-11-28 14:55, sha256 ba212256…) en la carpeta de
      `CSG_RED_SISTEMA` con su línea en el `LEEME.txt` (al subagente se le denegó escribir fuera de su árbol); sin él la
      prueba de la red real se omite.
      Comprobado (2026-12-09): con la orden del usuario, `SISTEMA_PISCO.dgs` (sha256 ba212256…) va en la carpeta de
      `CSG_RED_SISTEMA` con su línea en el `LEEME.txt`; `tests/test_masac_fases.py` entero «19 passed», sin
      omitidas, con la red real de Pisco y sus tres fases.
- [x] T49. Entorno de sistemas y empresas con el año del PIDE como paso. (RF-115)
      Hecho cuando: un entorno con dos sistemas y dos empresas sintéticas y con la red real forma sus agentes y
      coordinadores sin tamaños fijos, y cada paso es un año con las obras heredadas con su año de entrada.
      Evidencia (2026-12-09, árbol de la integración del 09-12, con `CSG_RED_SISTEMA` de Pisco):
      `test_madrl_anios` entero en verde, `rf115_la_red_real_junto_a_otra_empresa_juega_por_anios` incluida.
- [x] T50. Recompensa vectorial con CAPEX/SICODI, pérdidas, ENS y violaciones; valor presente y Pareto. (RF-116)
      Hecho cuando: la recompensa sale con sus cuatro componentes y su VP a 10 años de la cadena de costos de la
      escalera; sin un costo, el entorno dice cuál falta; el frente de Pareto se guarda con la política.
      Evidencia (2026-12-09, árbol de la integración del 09-12, con `CSG_RED_SISTEMA` de Pisco):
      `madrl_recompensa.recompensa_del_episodio` y `guardar_frente`; `test_madrl_recompensa` (tres rf116) en
      verde.
- [x] T51. Acciones de operación del conversor (cargar TXT, MDB, VNR-GIS, leer libros, convertir, calibrar, estudios)
      por el catálogo y el validador del asistente. (RF-117)
      Hecho cuando: un agente carga una fuente de cada clase y lee los libros de un espacio de prueba por el catálogo de
      tareas; una tarea fuera del catálogo o rechazada no se ejecuta y su motivo entra en la observación.
      Evidencia (2026-12-09, árbol de la integración del 09-12, con `CSG_RED_SISTEMA` de Pisco):
      `acciones_conversor.ejecutor_web` y las lecturas con su frase; `test_acciones_conversor` en verde, con
      `rf117_t51_el_agente_carga_y_lee_por_la_web_real`.
- [x] T52. Arnés de hilos de los agentes: registro, cancelación por fichero y retoma. (RF-118)
      Hecho cuando: dos entornos corren en hilos a la vez con su registro de episodios; uno se cancela por su fichero y
      al retomarlo sigue desde su último episodio, sin tomar DIgSILENT ni la GPU fuera de turno.
      Evidencia (2026-12-09, árbol de la integración del 09-12, con `CSG_RED_SISTEMA` de Pisco):
      `test_arnes_agentes` (dieciséis rf118) en verde.
- [ ] T53. Estudios del motor abierto como restricciones de los agentes (spec 117 T5 a T9). (RF-119)
      Hecho cuando: N-1, cortocircuito IEC 60909 y confiabilidad del motor abierto entran como escudo y multiplicadores, y
      su paridad con DIgSILENT en Pisco queda en la tolerancia de la 117.
      Avance (2026-12-09, subagente motor0912, sin commit): `motores_estudio.agentes.restricciones_para_agente`,
      `penalidad_restricciones` y `escudo_restricciones` dan N-1, cortocircuito y fiabilidad con su margen al
      lagrangiano y al escudo (117 T15, `-k "agentes and restricciones"` en verde). Falta la paridad con DIgSILENT en
      Pisco (117 T16).
      Avance (09-12, con la evidencia existente; no se vuelve a correr): la paridad con DIgSILENT en Pisco (117 T16) no
      se ha corrido. Falta.
- [x] T54. Agentes en los módulos PIDE, PIT y VAD; avisos al VNR. (RF-120)
      Hecho cuando: las carteras propuestas por los agentes pasan por los módulos normados y sus cifras se recalculan; el
      VNR recibe solo avisos.
      Evidencia (2026-12-09, árbol de la integración del 09-12, con `CSG_RED_SISTEMA` de Pisco):
      `test_madrl_modulos` (cuatro rf120) en verde; el `costo` de un cambio del PIT es su módulo oficial y ya no
      se quita como cifra del agente.
- [x] T55. Director LLM sobre el catálogo de tareas, con el RAG y el asistente. (RF-121)
      Hecho cuando: el director elige la tarea siguiente con su explicación, un plan inválido se corrige una vez o sigue
      la secuencia determinista, y en ≥ 99 % de los planes de prueba la tarea es válida.
      Nota del 2026-12-09: con un LLM falso las tres condiciones están en `tests/test_director_agentes.py` (rf121, el
      lote al 99 %). Falta lo que dice el título: el director no tiene aún quien lo llame en la web con el Ollama local
      (`llm_ollama`) y el RAG de normas del asistente, ni la medida de `medir_planes` con ese LLM real.
      Cerrada el 2026-12-09: la web llama al director por `POST /api/workspaces/{wid}/asistente/director`
      (`services.asistente_director`) con el Ollama local del asistente (`llm_ollama`) y su índice con la abstención
      (`rag_de`), por inyección; con Ollama caído, o con un modelo que no carga y no responde a nada, sigue la secuencia
      del conversor y lo dice en sus avisos. `tools/medir_director.py` deja su informe duradero con el detalle de cada
      estado (`medir_planes(..., detalle=)`). Evidencia: `pytest -q tests/test_director_agentes.py` 25 pasadas (las
      tres nuevas, rojas antes); medida real con `qwen3:8b` y el RAG del asistente sobre los 20 estados del lote
      (`estados_de_medida`, 5 puntos del flujo × 4 modos), 204,9 s, huella de reglas 551ab95f1f14a7ed: 8 válidos a la
      primera, 12 tras corregir, 0 por la secuencia, 0 sin respuesta, 0 obras rechazadas; tasa de tareas válidas 1,0
      (20/20) y salida 0. Lo que se corrigió: 11 de 12 primeras respuestas adelantaban «con_proyecto» y una traía un
      campo no admitido. Para mejorar (no es criterio de la T55): con tres etapas hechas el modelo elige
      `cargas_nuevas` y con cuatro `resultados_pide`, tareas válidas del catálogo pero no la etapa siguiente del flujo
      («con proyecto», informe); el lote es de 20 estados, así que el 99 % exige 20/20.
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
- [x] T56. Puertas de toma de control y sombra. (RF-122)
      Hecho cuando: una política que no pasa VP, violaciones, concordancia o generalización se queda en sombra con su
      motivo, y una que pasa queda registrada en control con su evidencia.
      Evidencia (2026-12-09, árbol de la integración del 09-12, con `CSG_RED_SISTEMA` de Pisco):
      `test_puerta_control` y `test_registro_control` en verde.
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
      Avance (09-12, con la evidencia existente; no se vuelve a correr): el grafo del gemelo del sistema real existente
      (01-12) no trae `uso` en sus ElmCoup. Falta una captura nueva.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún grafo del gemelo escrito después
      del 03-12 en la raíz de datos; el del sistema real del 01-12 no trae `uso`. No se cierra.
- [ ] T64. El retraso de las obras aprobadas: distribución aprendida de la supervisión del PIT, medida con las empresas de
      validación y sorteada por episodio en el entorno por años; los entrenamientos de MAPPO-GAT y MASAC la reciben del
      paquete. (RF-130, RF-131; con la 113 RF-133 y T42)
      Hecho cuando: `pytest -q tests/test_dataset_regulatorio_colab.py -k "rf130 or rf131"` en verde, y una corrida de
      Colab devuelve el candidato con `retraso_obras` medido en su manifiesto. Avance del 2026-12-08: código y pruebas en
      CPU; con el dataset real del equipo (12 empresas de entrenamiento, 4 de validación) la distancia de KS es 0,21 y el
      error del retraso medio 0,75 años. Falta que los rollouts de la GPU usen el entorno por años, que hoy solo usan sus
      pruebas, y la corrida de Colab.
      Avance (09-12, subagente PIT-IA, sin commit): los rollouts de los dos entrenamientos ya juegan el entorno por
      años con `--rollouts-por-anios` (T68). Falta la corrida de Colab, y que el paquete escriba el `anios_pide.json`
      con las obras aprobadas resueltas a elementos de la red (interfaz por acordar con la 107: una lista
      `{anio, tipo, elemento}` por proyecto).
- [ ] T65. Los entrenamientos de MAPPO-GAT y MASAC con todo su paquete: las redes de todos los sistemas por episodio,
      el coordinador antes de imitar y, en MASAC, la escalera en su memoria. (RF-132 a RF-134; con la 113 RF-137 y T43)
      Hecho cuando: `pytest -q tests/test_agentes_varios_sistemas.py -k "rf132 or rf133 or rf134"` en verde, y una
      corrida de Colab con el paquete de los cuatro sistemas devuelve candidatos con `sistemas`, `imitacion`,
      `coordinador` y, en MASAC, `transiciones_previas` en su manifiesto. Avance del 2026-12-08: código y pruebas en CPU
      con redes sintéticas; falta la corrida de Colab.
- [ ] T66. La disposición de las acciones de MASAC con su huella: el manifiesto y el paquete la llevan, la puerta no mide
      una política de otra disposición y el mismo dataset se reempaqueta si cambió. (RF-135 a RF-137)
      Hecho cuando: `pytest -q tests/test_agente_en_la_escalera.py -k "rf135 or rf136 or rf137"` en verde, y una corrida
      de Colab con el dataset de MASAC reempaquetado devuelve un candidato que su puerta mide en la red.
- [ ] T67. El agente de obras promovido entra en la escalera como una alternativa más: el oráculo la mide, DIgSILENT
      confirma la elegida con su procedencia y lo descartado queda como episodio. (RF-138 a RF-140)
      Hecho cuando: `pytest -q tests/test_agente_en_la_escalera.py -k "rf138 or rf139 or rf140"` en verde, y en DIgSILENT
      un «Con proyecto» de prueba con una política MAPPO-GAT promovida mide su variante con las de la regla.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente con una política
      promovida en la escalera. Falta.
      Avance (09-12, subagente PIT-IA, copia `wt_0912_pit_ia`, sin commit): en el PIT la propuesta del agente también
      entra por la escalera, con su modelo hasta la confirmación en DIgSILENT (RF-145, T69). Sigue faltando la corrida
      de DIgSILENT con una política promovida, que espera el candidato de Colab.
- [x] T68. Los rollouts de MASAC y MAPPO-GAT en el entorno por años, con el retraso de las aprobadas sorteado por
      episodio. (RF-142, RF-143)
      Hecho cuando: `pytest -q tests/test_rollouts_por_anios.py` en verde con su rojo, y las dos órdenes dejan los años,
      las aprobadas y la cuenta del retraso en el resultado y en el manifiesto.
      Hecho el 2026-12-09 (subagente PIT-IA, sin commit): `adaptadores/rollouts_por_anios.py` (`leer_anios_pide`,
      `entorno_por_anios`, `resumen_masac`, `PlanosPorAnio`), `madrl_anios.EntornoAnios.cuenta_retraso`, `presupuesto` y
      `resultado()` con costo y violación; `masac_agente.py entrenar` y `madrl_entrenar.py` con `--anios-pide` y
      `--rollouts-por-anios`. Cinco pruebas rf142 y rf143 en verde; en la base sin el cambio fallan al importar el
      módulo. Cierra la parte de código de la T64 («los rollouts de la GPU usen el entorno por años»); la T64 sigue por
      la corrida de Colab.
- [x] T69. Los agentes conocen el flujo del PIT y su propuesta solo entra por la escalera, tras el diagnóstico y con su
      modelo. (RF-144, RF-145)
      Hecho cuando: `pytest -q tests/test_flujo_pit_agentes.py tests/test_pit_escalera_f100.py -k "rf144 or rf145"` en
      verde con su rojo.
      Hecho el 2026-12-09 (subagente PIT-IA, sin commit): `adaptadores/flujo_pit_agentes.py` (`ETAPAS`,
      `estado_del_flujo` sobre `procedimiento()` o `pfd_pit.estado_del_flujo`, `admitir_propuesta`,
      `propuestas_admitidas`, `como_texto`) y `escalera_pit(flujo=)`, que deja fuera con su aviso la del agente que no
      entra; `candidatas` y `confirmacion_en_digsilent` llevan el `modelo`.
- [x] T70. Aplazamiento al año en que hace falta y aviso de menos de tres alternativas en la escalera del PIT.
      (RF-146, RF-147)
      Hecho cuando: `pytest -q tests/test_pit_escalera_f100.py -k "rf146 or rf147"` en verde con su rojo.
      Hecho el 2026-12-09 (subagente PIT-IA, sin commit): `escalera.aplazamientos` y `aviso_de_alternativas`; la
      aplazada lleva `anio_entrada` hasta la confirmación. Límite: las pérdidas de los años antes de su entrada se cuentan
      como con la obra (la red sin ella no se valora aparte) y se dice en sus motivos.
- [x] T71. Terna, sección y regulador de la escalera en la imitación y en el paquete de Colab. (RF-148)
      Hecho cuando: `pytest -q tests/test_cuaderno_colab_coherencia.py -k rf148` en verde con su rojo.
      Hecho el 2026-12-15: `madrl_politica.elementos_de_obra` y `obra_casa_con`, usados por el paquete
      (`coordinacion_agentes.episodios_obras_para_colab`), la imitación de MAPPO-GAT y las transiciones de MASAC.
- [x] T72. Transferencia y cambio de tensión de las carteras de PIDE en el reparto del coordinador. (RF-149)
      Hecho cuando: `pytest -q tests/test_agentes_varios_sistemas.py -k rf149` en verde con su rojo.
      Hecho el 2026-12-15: `madrl_pide.TIPO_DE_FAMILIA`; las carteras de PIDE 2026 y 2021 registradas en el almacén
      de los agentes con `tools/antecedentes.py --episodios` (255 episodios).

- [x] T73. La tupla del conversor desde el código y su comprobación contra él: agentes de módulo con macroacciones,
      agentes de operación con primitivas, fallos, norma como C_k, recompensa y las tareas del PIT, los estudios y las
      transferencias. (RF-150 a RF-153, RF-155)
      Hecho cuando: `pytest -q tests/test_dec_pomdp_conversor.py -k "rf150 or rf151 or rf152 or rf153 or rf155"` en
      verde con su rojo.
      Hecho (2026-12-17): 24 agentes de módulo y 4 de operación, 145 peticiones, sin desfase con el código; rojo: `ImportError: cannot import name 'dec_pomdp_conversor' from 'convertersmartgrid.dominio'` al recoger `tests/test_dec_pomdp_conversor.py` sobre HEAD b168d0339; verde: `tests/test_dec_pomdp_conversor.py` 10 passed; con la lista enfocada (116, inventario, piezas sueltas, trazabilidad, capas, contratos de los módulos y piezas enganchadas) 319 passed y 2 ajenas o por git (`test_commits_feat_nombran_su_spec` y `test_sin_definiciones_que_nada_use`, que no ve los ficheros nuevos).

- [x] T74. Las familias de apoyo y `docs/DEC_POMDP_CONVERSOR.md` generado con sus fuentes. (RF-154, RF-156)
      Hecho cuando: `pytest -q tests/test_dec_pomdp_conversor.py -k "rf154 or rf156"` en verde con su rojo.
      Hecho (2026-12-17): `docs/DEC_POMDP_CONVERSOR.md` generado y `--comprobar` en 0; rojo: `ImportError: cannot import name 'dec_pomdp_conversor' from 'convertersmartgrid.dominio'` al recoger `tests/test_dec_pomdp_conversor.py` sobre HEAD b168d0339; verde: `tests/test_dec_pomdp_conversor.py` 10 passed; con la lista enfocada (116, inventario, piezas sueltas, trazabilidad, capas, contratos de los módulos y piezas enganchadas) 319 passed y 2 ajenas o por git (`test_commits_feat_nombran_su_spec` y `test_sin_definiciones_que_nada_use`, que no ve los ficheros nuevos).

- [x] T75. Los términos pendientes de la recompensa: contar los flujos y el tiempo de DIgSILENT por paso y penalizar
      medir dos veces lo ya medido (087:RF-48, 098:RF-32). (RF-153)
      Hecho cuando: los tres términos tienen `en_codigo` en `dec_pomdp_conversor.TERMINOS` y su prueba.
      Hecho (2026-12-19): `coordinacion_agentes.costo_de_medir`; `tests/test_dec_pomdp_conversor.py` en verde.

Avance del 2026-12-07 (rama integracion/ia-0712, código y pruebas en CPU; cada tarea sigue abierta hasta su «Hecho cuando»):
- T48: MotorAbiertoFases con la tensión y la carga de cada fase en MASAC y MAPPO-GAT (gatv2-escalera-fases-v1), reguladores
  y subred por fases (tests/test_masac_fases.py); falta releer el grafo real con sus letras de fase (082:RF-19).
- T49: adaptadores/madrl_anios.py (redes unidas y entorno por años); falta la red real.
- T50: dominio/recompensa_vectorial.py; falta conectarla al entorno con la cadena de costos real.
- T51: adaptadores/acciones_conversor.py; falta el ejecutor real de la web.
- T52: adaptadores/arnes_agentes.py.
- T53: adaptadores/n1_motor_abierto.py (N-1); faltan cortocircuito y confiabilidad.
- T55: aplicacion/director_agentes.py, la ruta de la web y tools/medir_director.py; medido con el Ollama local (09-12).
- T56: dominio/puerta_control.py y adaptadores/registro_control.py.
- T57 y T61: el paquete de Colab con varias redes, la huella de las reglas y las demostraciones del PIDE
  (tests/test_colab_madrl_corpus.py); faltan la API y la pantalla para elegir proyectos, el cuaderno y la conversión
  de las 25 distribuidoras descargadas desde su VNR-GIS oficial.
- La regla «flujo_que_converge» (orden del usuario: no converger es un error que se corrige) y
  adaptadores/correcciones_convergencia.py; falta llevar sus demostraciones al almacén de episodios.

Avance del 2026-12-09 (subagente de los hilos de los agentes, copia `wt_hilos_agentes`, sin commit; código y pruebas en
CPU, ninguna tarea cambia de estado porque a todas les falta DIgSILENT, Colab o la red real):
- RF-110: al terminar la calibración de la web (`services.AL_TERMINAR_CALIBRACION`, que apunta la API del agente),
  `agente_sombra.guardar_demostraciones` guarda las correcciones de convergencia como episodios
  `demostracion_convergencia` del almacén, con la fuente firmada del proyecto y sin repetir
  (`tests/test_correcciones_convergencia.py -k rf110`). `masac_agente.py entrenar --penalidad-convergencia` entrena con
  `EntornoQueConverge`. Cierra la nota de arriba sobre las demostraciones.
- RF-118 (T52) y RF-123: `masac_agente.py entrenar` examina la política recién guardada en cada red del paquete con el
  arnés de hilos (`PoliticaDeNiveles`, versión por la huella de sus pesos, registro en `<modelo>/arnes`).
- RF-115, RF-116, RF-120 (T49, T50, T54): `madrl_modulos.evaluar_por_anios` juega por años la política y la escalera en el
  arnés, con la recompensa vectorial si se dan los costos (si no, lo dice) y el frente junto a la política;
  `masac_agente.py entrenar --anios-pide` la usa, y con varias redes la escalera juega la red unida de todos los
  sistemas (`unir_redes`, `factores_por_red`). En la web, el PIDE llama a `agente_sombra.cartera_del_agente_en_el_pide`
  (`services.PROPUESTA_DEL_AGENTE_EN_EL_PIDE`): la política MASAC instalada juega los años de la proyección aceptada y su
  cartera pasa por los criterios del PIDE y llega al VNR como aviso, sin aplicar nada (`tests/test_madrl_modulos.py`).
  Falta: MAPPO-GAT por años (su entorno no es el de MASAC), el PIT y el VAD desde la web (piden su registro, tablas y
  catálogo) y la orden de Colab con `--anios-pide` (el paquete aún no escribe ese JSON).
- RF-93, RF-94: `--patron-curvas` da a las redes sin medición del paquete el escenario del patrón de las curvas medidas.
- RF-95, RF-96: la sombra busca las transferencias sin declarar de cada SET con los umbrales del perfil
  (`agentes.cambios_perfil`) y las dice en el registro del trabajo (`agente_sombra.transferencias_sin_declarar`); no
  entran en la observación de la política instalada, que cambiaría de tamaño.
- RF-119 (T53): la propuesta en sombra de MAPPO-GAT lleva el juicio del motor abierto (flujo y escudo de cortocircuito y
  fiabilidad, `mappo_sombra.juez_del_motor_abierto`); falta la paridad con DIgSILENT (117 T16).
- RF-117, RF-121 (T51, T55): el director de la web dice si la tarea que propone está entre las acciones de un agente en
  el espacio y si pasaría hoy sus puertas (`services._el_agente_ante_la_tarea`). Los planes del director siguen
  ejecutándose por el ejecutor del asistente tras la confirmación del operador; con el Ollama local y el RAG del asistente (T55, 09-12).
- RF-122 (T56): al instalar una política (`madrl_puerta.py`, `aprendizaje_continuo.py`) se registra su puerta de control
  con la evaluación por sistema que traiga (`evidencia_control.json`) y la concordancia congelada; la tarjeta y
  `decidir` dicen el modo. La evaluación por sistema no vista sale de Colab: sin ella, la política se queda en sombra.
- [ ] T76. Las nueve reglas de las lecciones del 12-12 en `reglas_conversor.REGLAS`. Entran después de traer los candidatos
      de Colab del 19-12: cambian la huella del registro y una política entrenada con otra no se usa (RF-113). El código y
      sus pruebas, sin integrar, están en la copia `wt_1212_ia` y en su respaldo. (RF-157)
      Hecho cuando: cada regla está en `REGLAS` con una prueba que la nombra por su id.
- [x] T77. La red elegida que no llega a norma se aparta y entrena como principal la siguiente. (RF-158)
      Hecho cuando: `pytest tests/test_colab_madrl_corpus.py -k rf158` pasa, en rojo sin el cambio.
- [x] T78. El entorno de los agentes de obras, completo: horizonte, secciones, caminos, reguladores, retiro de lo que crea
      sobretensión, sistema por maniobras y paciencia. Medido el 30-12 en cuatro sistemas reales con MASAC y MAPPO-GAT: la
      escalera llega a norma en los cuatro (antes, en uno con MASAC y en dos con MAPPO-GAT). (RF-159 a RF-169)
      El aprendizaje de MASAC, sin colapso: escala de las entradas, transiciones entre decisiones, temperatura, mérito de
      cada zona, transferencias que empeoran al vecino, carga por subred y espera sin fin. Ensayo corto en CPU del 30-12,
      episodios en norma mientras aprende: de 13 de 60 a 49 de 60 en el sistema de 25 agentes y 50 de 50 en el menor.
      (RF-170 a RF-176)
      Hecho cuando: `pytest tests/test_entorno_obras_completo.py` pasa.
- [x] T79. El simulador del conversor: tareas, dependencias, fallos, correcciones, recompensa y combinaciones reservadas.
      (RF-177, RF-178, RF-179, RF-181, RF-182)
      Hecho cuando: `pytest tests/test_agente_operacion.py` pasa.
- [x] T80. MASAC sobre el simulador, con los datos de los trabajos sin nombres. (RF-180, RF-183)
      Hecho cuando: `pytest tests/test_agente_operacion.py -k "rf180 or rf183"` pasa.
- [x] T81. La puerta local, en encargos que no entrenó y frente a dos reglas. (RF-184)
      Hecho cuando: `pytest tests/test_agente_operacion.py -k rf184` pasa.
- [x] T82. La propuesta en la web, en prueba y como plan que confirma el operador. (RF-185)
      Hecho cuando: `pytest tests/test_agente_operacion_web.py -k rf185` pasa.
- [x] T83. El arreglo del código de un trabajo fallido, en su rama y con una prueba que reproduce el fallo. (RF-186)
      Hecho cuando: `pytest tests/test_agente_operacion_web.py -k rf186` pasa.
- [ ] T84. (Colab) El agente de operación entrenado en la H100 y examinado aquí. (RF-180, RF-184)
      Hecho cuando: su candidato traído de Colab tiene la decisión de su puerta local en el registro de modelos.
