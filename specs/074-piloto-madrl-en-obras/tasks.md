# Tareas — Spec 074

- [x] T1 Entorno, máscara y penalidades. (RF-1, RF-2, RF-3, RF-4)
      Hecho cuando: pruebas de la máscara, del grafo intacto y de los multiplicadores.
- [x] T2 Controles y puerta. (RF-5, RF-6)
      Hecho cuando: NSGA-II iguala a la fuerza bruta en una red pequeña y la puerta rechaza lo barato fuera de norma.
- [x] T3 Fidelidad contra DIgSILENT. (RF-7)
      Hecho cuando: se mide en episodios reales.
      Medido el 2026-11-02 sobre 5 redes del búfer: ninguna con problemas pasa. NJA292 tiene 0,047 p.u. de error medio; CA191 y SM298
      pasan en tensión media, pero su peor rama falla (150 y 245 puntos); `0205` pasa, y no tiene problemas que resolver.
      En esas redes, solo con bancos, ni la escalera ni NSGA-II llegan a norma.
- [x] T4 Captura de transformadores en paralelo y largo de cada tramo. (RF-8)
      Hecho cuando: la prueba con el simulador los recoge.
      El error de carga estaba en los transformadores, casi siempre del doble en SM298: el grafo ignoraba `ntnum`.
- [x] T9 Todos los alimentadores de un sistema. (RF-11, RF-12)
      Hecho cuando: el entorno y NSGA-II trabajan sobre un sistema real con un agente por alimentador.
      Medido el 2026-11-02 en los grafos guardados, solo leyendo: Nasca da 18 alimentadores y Chincha 30, los de sus proyectos.
      Con hasta 3 bancos por alimentador, NSGA-II deja 15 de 18 y 21 de 30 en norma, en 15 y 33 s; la escalera, lo mismo con menos
      obras. Ninguno de los dos pasa la fidelidad por la peor rama (133 y 3 727 puntos), que apunta otra vez a `ntnum` (T5).
- [x] T5 Volver a capturar y a medir. (RF-5, RF-7)
      Hecho cuando: en DIgSILENT se confirma `ntnum` y al menos una red con problemas pasa la fidelidad. Requiere turno de DIgSILENT
      sobre proyectos de prueba. Los episodios ya guardados conservan el grafo antiguo.
      Avance del 2026-11-19 (59): captura nueva en DIgSILENT del proyecto de prueba importado el 2026-11-19 con
      digital_twin_snapshot_pf.py (2 órdenes, 0 % fallidas) en la corrida «Con proyecto» (D:/csg/INTEGRA_54/cierre_tareas/digsilent/, corrida C2c). Falta confirmar
      `ntnum` en esa captura y pasar la fidelidad en una red con problemas: sigue abierta.
      Hecho el 2026-11-21 (d8, bloque GPU, sobre la captura en DIgSILENT C2c del 2026-11-19): `ntnum` confirmado en el
      grafo v3 de la captura (D:/csg/PM_IMPL/GPU_BLOQUE/074_T5/ntnum_confirmado.txt: sin proyecto 387 transformadores
      de 1 unidad y 2 de 2; con proyecto, además 1 de 3) y la red con problemas (SM298 sin proyecto, fuera de norma,
      mínima 0,9634 p.u.) reproduce lo medido: tensión media 0,0031 y máx. 0,0064 p.u., carga media 0,5 % y máx. 18,6
      % (D:/csg/PM_IMPL/GPU_BLOQUE/074_T5/fidelidad_sin_proyecto.log, fidelidad_resumen.txt, grafo_sm298.json).
- [x] T6 Dependencias del aprendizaje en un entorno aparte. (RF-9)
      Hecho cuando: TorchRL y `sb3_contrib` corren con la versión de PyTorch del proyecto sin cambiar el `.venv` compartido.
      Verificado el 2026-11-02 con `requirements-madrl.txt` en `~/.convertersmartgrid/madrl_deps`: importan con torch 2.14.1 y GATv2
      responde. MaskablePPO, en CPU, 8 192 pasos y 3 semillas, llega a los 5 bancos de NSGA-II en una red sintética. Es la misma red
      de entrenamiento y solo prueba el montaje. Antes aprendió a no hacer nada, porque rendirse salía más barato: de ahí RF-4.
- [x] T7 Entrenar, con su control. (RF-4, RF-9)
      Escrita la política GATv2 con crítico central (`madrl_politica.py`), probada en CPU el 2026-11-02 con redes sintéticas: aprende
      (retorno de -9,3 a -4,9) pero, en 3 redes que no vio, paga un banco más que NSGA-II en dos y en la tercera nadie llega a
      norma; la puerta la rechaza (67 %). Falta entrenarla en GPU sobre redes reales que pasen T5.
      Hecho cuando: GATv2 con crítico central y MaskablePPO entrenan con turno de GPU sobre redes que pasen T5. Antes de los modelos
      sanos de la auditoría no se entrena.
      Hecho el 2026-11-21 (d8, bloque GPU): GATv2 con crítico central (40 iteraciones) y MaskablePPO (20 000 pasos), 3
      semillas cada una, entrenan en CUDA con turno de GPU (rc=0 todas) sobre la red con problemas que pasa la
      fidelidad de la T5, ya cerrada; evidencia en D:/csg/PM_IMPL/GPU_BLOQUE/074_T7/. Ninguna de las dos propone obras
      en esa red y ningún método llega a norma (la mínima ya está en 0,963 p.u.): la puerta de la T8 necesita una red
      cuyo incumplimiento esté dentro del espacio de acciones.
- [x] T10 Límites del perfil, PPO de referencia y parada temprana. (RF-15, RF-16, RF-17)
      Hecho cuando: `pytest -q tests/test_madrl_ajustes.py` en verde con su rojo en la base. Hecho el 2026-11-29: rojo
      sobre 76c93c2a en D:/csg/PM_IMPL/rf_obras_rojo.log; las fuentes de los valores, leídas en el código de MAPPO
      (onpolicy/config.py) y de Stable-Baselines3 (ppo.py).
- [x] T11 LA-NORMA-DE-LA-ESCALERA (30-11). El entorno mide lo que la escalera corrige, las ternas empiezan por los tramos
      sobrecargados, la puerta comprueba la separación con la red local y cada alimentador es uno entero. (RF-18 a RF-21)
      Hecho cuando: `tests/test_madrl_obras.py -k "rf18 or rf19 or rf21"` y `tests/test_madrl_puerta.py -k rf20` en verde con su
      rojo por aserción en la base, y la puerta, aplicada en la GPU con la red de entrenamiento local, mide redes no
      vistas cuyo incumplimiento está dentro de las obras.
      Cerrada el 2026-12-16 con la evidencia existente: pruebas de RF-18 a RF-21 en verde, su rojo por aserción contra
      el padre de 85b2916f (4 fallidas, `D:/csg/PM_IMPL/cierre_1612/rojo_074_t11_base_85b2916f_padre.log`), y la puerta en la GPU del 01-12 con la red local de entrenamiento midió dos
      redes no vistas cuya falla se corrige con sus obras (referencia en norma en las dos; el aprendido, en una:
      archivar).
- [ ] T12 LA-ESCALERA-EN-PISCO (01-12). El nombre del método, un solo proyecto y una sola fuente, todas las obras de la
      escalera, los escenarios del PIDE ordenados por escalón y la factibilidad antes de Colab. (RF-22 a RF-27)
      Hecho cuando: `tests/test_madrl_obras.py -k "rf22 or rf23 or rf24 or rf25 or rf26 or rf27"` y
      `tests/test_madrl_puerta.py -k rf23` en verde con su rojo por aserción en la base, y un paquete nuevo del Sistema
      Pisco (VNR-GIS), entrenado en Colab, se examina en alimentadores de Pisco apartados, con escenarios en los que la
      escalera pide más de un escalón.
      Corrida del 2026-12-01 (b3f3d3aa): tres semillas en 8 000 con un banco, igual que la escalera; su puerta en
      CA101_CHN102 y SM218 (otro proyecto, TXT) no vale como medida y no se repite.
- [ ] T8 Puerta y confirmación. (RF-6, RF-10, RF-13, RF-14)
      Hecho cuando: la puerta se aplica en alimentadores no vistos y lo elegido se confirma en DIgSILENT. Si no pasa, el piloto se
      archiva con su medida, sin integrarlo en el flujo.
      Avance del 2026-11-21: `tools/madrl_puerta.py aplicar` sella la separación antes de medir, mide NSGA-II y la política
      GATv2 que guarda `madrl_entrenar.py --modelo-salida` en cada red no vista y decide «pasa» o «archivar»; `confirmar` lleva
      lo que pasa por la web (obras, simular y aplicar) a un proyecto «PRUEBA…». Probado en CPU con redes sintéticas. Falta la
      aplicación real en GPU sobre redes que pasen T5 y T7, y la confirmación en DIgSILENT: sigue abierta.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente: sin aplicación de la
      puerta en GPU ni confirmación en DIgSILENT. Falta.
- [x] T13 MAPPO-AJUSTES (03-12). Minilotes, valor normalizado, recompensa escalada, GAT de 128 con 4 cabezas en Colab,
      multiplicadores con tope en la observación y `metricas.csv`. (RF-28 a RF-33)
      Hecho cuando: `tests/test_madrl_ajustes.py -k "rf28 or rf29 or rf30 or rf31 or rf32"` en verde con su rojo por
      aserción en la base 65d90b5e; la corrida de Colab con estos ajustes es la de 114 T27.
      Hecho el 2026-12-03: rojo en la base en D:/csg/PM_IMPL/114/mappo_masac_20261203_rojo.log, rojo por aserción de
      cada RF con una mutación en D:/csg/PM_IMPL/114/mappo_masac_20261203_rojo_mutaciones.log y verde en
      D:/csg/PM_IMPL/114/mappo_masac_20261203_verde.log.
- [ ] T14 LA-PUERTA-SOLA (09-12). El sistema apartado del paquete queda sellado en el equipo y la puerta de MAPPO-GAT
      corre sola en el ciclo de aprendizaje; sin redes selladas o sin GPU, queda pendiente con su motivo. (RF-34, RF-35)
      Hecho cuando: `pytest -q tests/test_agente_en_la_escalera.py -k "rf34 or rf35"` y
      `tests/test_colab_madrl_corpus.py -k rf123` en verde, y un candidato MAPPO-GAT de Colab pasa por su puerta local en
      la GPU sin que nadie la lance.
