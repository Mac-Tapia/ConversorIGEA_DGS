# Tareas 113 — Entrenamiento remoto en Colab con evaluación local

Aprobada por el usuario el 2026-11-26 («Aprobada, impléméntala»), con dos órdenes del mismo día: Colab es una opción que
nunca limita lo local (RF-16) y debe aprovechar Colab Pro («si no, de nada serviría usar Colab»).

- [x] T1. Manifiesto de paquetes y de candidatos, con huellas, revisión y origen. (RF-9, RF-10)
      Hecho cuando: lo de abajo; evidencia: `aplicacion/entrenamiento_remoto.py`; `tests/test_entrenamiento_remoto.py` (113:RF-9, RF-10) en verde.
- [x] T2. Empaquetado con anonimización por familia; los sellados y los crudos nunca entran. (RF-5, RF-6)
      Hecho cuando: lo de abajo; evidencia: modos «texto», «en_origen» (el corpus de redacción, que ya llega anonimizado y lleva sus huellas) y
      «tal_cual»; pruebas con nombres sintéticos de RF-5 y RF-6 en verde.
- [x] T3. `notebooks/ConverterSmartGrid.ipynb`: revisión del paquete, versiones fijadas, Drive, paquete verificado,
      perfil de Colab Pro por GPU, puntos de control y un candidato por semilla. Sin salidas en git.
      (RF-1, RF-2, RF-3, RF-7, RF-8, RF-9, RF-14) Hecho cuando: pruebas del cuaderno; evidencia: pruebas del cuaderno en verde.
- [x] T4. Web: panel «Entrenar en Colab Pro» (previa, confirmación de un solo uso, subida a Drive, enlace de Colab) y
      «Traer los candidatos». (RF-4, RF-10, RF-11, RF-16) Hecho cuando: API y frontend en verde; evidencia: pruebas de API, `typecheck`, `lint`, `npm test` y
      `npm run build` en verde.
- [x] T5. `tools/entrenamiento_remoto.py` para VS Code, con su fila en MANUAL_COMANDOS. (RF-10, RF-14)
      Hecho cuando: lo de abajo; evidencia: `--help` y `opciones` probados; índices al día.
- [x] T6. Aviso de datos nuevos en la web para reentrenar. (RF-13) Hecho cuando: la web lo avisa al crecer el dataset
      preparado; evidencia: `registrar_preparado` anota en el almacén del asistente (`colab/preparados.json`) la carpeta
      y los ejemplos de cada paquete (web y `tools/entrenamiento_remoto.py preparar`), `avisos_de_reentreno` los vuelve
      a contar y `GET /api/entrenamiento/colab` los da en `reentrenar`; el panel «Entrenar en Colab Pro» lo enseña;
      `test_el_registro_avisa_cuando_el_dataset_crecio` y `test_la_web_prepara_solo_con_la_confirmacion_del_operador`.
      Límite: cuenta la carpeta que se empaquetó; un corpus reconstruido en otra carpeta se prepara como paquete nuevo.
- [x] T7. [Colab] Ensayo real: el corpus de redacción de la 072 en una A100, tiempos medidos y candidato traído por su
      puerta local (`asistente_qlora.py evaluar`). (RF-4 a RF-12) Hecho cuando: la evidencia consta aquí.
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «113 T7» del cuaderno, RF-91).
      Cerrada el 2026-12-16 con la evidencia existente: las tres semillas de la redacción entrenaron en Colab con la
      exportación sellada (s11: 994,6 s y 6,06 GB de pico en CUDA) y su puerta local del 01-12 (`asistente_qlora.py
      evaluar`) las aprobó sin promoverlas, con la pérdida de prueba de 3,32 a 1,99–2,01
      (`D:/csg/PM_IMPL/eval_redaccion_20261201`).
- [ ] T8. Las demás familias (intérprete, PINN y gemelo, pronóstico, MADRL/MASAC), cada una con su orden comprobada
      con un ensayo corto antes de entrar en `FAMILIAS`, y los paquetes VNR-GIS públicos (RF-15). Hecho cuando: cada
      familia tiene su prueba y su ensayo corto.
      Avance del 2026-11-27: entran `pronostico_demanda` (089, `tools/pronostico_demanda.py --dataset`, tal cual) y
      `madrl_obras` (074, GATv2 de `tools/madrl_entrenar.py`, tal cual, puerta `tools/madrl_puerta.py aplicar`), cada
      una ensayada como en Colab: datos sintéticos empaquetados con `preparar_paquete`, la orden de `FAMILIAS` desde la
      carpeta `datos` del paquete, el paquete intacto tras entrenar y el candidato traído sin activarse (MADRL en CUDA
      con su turno, 252 s; pronóstico con `--pasos 10 --lote 16` añadidos solo al ensayo, los cinco modelos
      EVALUADO); el cuaderno añade `--experimento-autorizado` solo a la familia que lo declara (`autorizar`), porque los
      demás guiones lo rechazarían. Pruebas `test_cada_familia_entrena_con_una_orden_de_tools_y_su_puerta_local`,
      `test_la_orden_de_cada_familia_lleva_sus_datos_su_salida_y_su_semilla`, `test_las_ordenes_son_las_ensayadas` y
      `test_solo_el_qlora_pide_su_experimento_autorizado`. Falta, porque su guion no entrena desde un paquete: el
      intérprete (`asistente_entrenar.py` lee el almacén o un dataset v2 que exige `test.jsonl`, sellado por RF-6:
      necesita un modo «solo entrenar» y una puerta local sobre la prueba sellada); la PINN (`digital_twin_entrenar.py`
      escribe modelos e índice dentro del búfer y su partición de prueba viaja con él: necesita una salida de modelos
      aparte y la prueba fuera del paquete); la GRU temporal (`digital_twin_temporal_entrenar.py` lee libros crudos; la
      GRU ya compite dentro de `pronostico_demanda`); MASAC (114, en borrador, sin guion); y los paquetes VNR-GIS (RF-15).
      Avance del 2026-11-27 (noche, rama `agente/colab-113-t8b`): entra `interprete_ordenes` (069/079, RF-18 a RF-20,
      `en_origen`). `asistente_entrenar.py --preparar-colab` construye en el equipo el corpus integral de siempre y saca
      solo entrenamiento y selección, con proyectos, SED, SET, casos, estudios y rutas seudonimizados (misma forma,
      sal en el almacén) y el texto libre por `sin_nombres`; `--solo-entrenar` entrena y elige en Colab con
      `--afinar`; `--examinar-colab CANDIDATO --corpus CORPUS` es la puerta local. `entrenar_destilacion` se partió en
      `_entrenar_y_elegir` y `_examinar` sin cambiar lo que hace (138 pruebas vecinas en verde). Pruebas:
      `test_el_interprete_entrena_en_colab_y_se_examina_aqui`, `test_colab_no_entrena_con_la_prueba`,
      `test_el_seudonimo_guarda_la_forma_y_no_el_nombre`, `test_la_fila_sin_nombres_conserva_sus_datos`,
      `test_los_modos_de_colab_del_interprete_van_solos_y_su_puerta_decide_aqui` y
      `test_entran_en_colab_las_familias_ensayadas`. Ensayo corto, fase sin GPU, desde un almacén sintético: corpus
      completo de 67 048 filas, salen 60 434 (entrenamiento y selección), 20 204 proyectos seudonimizados, paquete
      verificado y releído por `leer_corpus`. Falta la fase con GPU del ensayo (`--solo-entrenar` desde `datos` y
      `--examinar-colab`), lista en `D:/csg/PM_IMPL/T8b_113/ensayo_interprete.py entrenar`, para cuando haya turno.
      Validación cruzada (RF-21, excepción a RF-6 autorizada por el usuario el 2026-11-27): entra
      `interprete_ordenes_cruzada`. `--preparar-colab --validacion-cruzada` añade `confirmadas.json` con las órdenes
      humanas sin nombres y lo que entrena de cada una ya filtrado aquí frente a lo que mide
      (`validacion_cruzada.preparar_confirmadas`); Colab hace las vueltas y el modelo final (`--solo-entrenar
      --validacion-cruzada`) y deja `validacion_colab.json`; `--examinar-colab` lee la medida fuera de grupo con la
      sal de aquí (`FueraDeGrupoColab`). Pruebas `test_la_validacion_cruzada_va_a_colab_solo_con_las_confirmadas_sin_nombres`
      y `test_sin_pedirla_ninguna_orden_humana_sale`. El primer ensayo sin GPU encontró dos fugas en el texto libre de
      las confirmadas: «Zafiro», palabra de un proyecto, fuera de los datos de su frase, y «Inventado SA», razón social
      sin puntos; ahora se ocultan con un catálogo local (`catalogo_colab`: vocabulario, datos de las humanas y sus
      palabras, guardado junto al corpus completo, que no sale) y con la razón social sin puntos
      (`test_la_razon_social_sin_puntos_no_sale`, rojo por aserción y verde). Ensayo sin GPU repetido
      (`D:/csg/PM_IMPL/T8b_113/ensayo_interprete_vc.log`): 7 confirmadas salen (4 entrenan, 64 variantes), ningún nombre
      inventado sale y ninguna de las 6 739 filas de calibración y prueba entra en el paquete. Falta su fase con GPU.
      Siguen fuera: la PINN (hace falta `--preparar-colab` con los episodios de entrenamiento, validación y
      calibración de `muestras_y_particiones`, `--solo-entrenar` con una carpeta de modelos aparte y `--examinar-colab`
      con las puertas de `oraculo.entrenar` sacadas a una función; no se hizo porque esas puertas solo se prueban en
      CUDA, y la GPU no estaba libre); la GRU temporal (su red es pequeña y cabe en el equipo, lee libros crudos, y la GRU
      de la 089 ya va a Colab dentro de `pronostico_demanda`): se queda fuera con ese motivo; y MASAC (114, borrador).
      Avance del 2026-11-28 (rama `agente/wt_familias`; orden del usuario: «el entrenamiento tiene que ser uno solo
      completo»): entran `masac_obras` (T20) y `pinn_gemelo` (T19), cada una con su prueba y su ensayo corto como en
      Colab (datos sintéticos fuera del repositorio, `preparar_paquete`, la orden de `FAMILIAS` desde `datos`, el
      candidato sellado y traído sin activarse y su puerta local): la PINN en CUDA con el turno (preparar 1,9 s; ajuste de
      los tres miembros con `--epocas 1` añadido solo al ensayo, 13,9 s; puerta 10,7 s: no se promueve porque no mejora a la
      física, que en el ensayo es la propia etiqueta), y MASAC en CPU y en CUDA con `--episodios 2` (puerta: pierde frente
      a la escalera, nada se instala). Registros en `D:/csg/PM_IMPL/familias_colab/ensayo_*.log`. La GRU temporal queda
      fuera con su motivo (RF-58). Sigue abierta por la fase con GPU del ensayo del intérprete
      (`D:/csg/PM_IMPL/T8b_113/ensayo_interprete.py entrenar`) y por los paquetes VNR-GIS públicos (RF-15).
      Avance del 2026-12-09 (rama `tarea/0912-familias`, con la integración aplicada; registros en
      `D:/csg/PM_IMPL/T8_0912_familias/`): las tres familias siguen en `FAMILIAS` y se repitió su ensayo corto sobre esta
      revisión, con datos sintéticos fuera del repositorio. MASAC en CPU (`ensayo_masac_cpu.log`): paquete
      `masac_obras_58ebc37e_75d74266` sin nombres sintéticos, entrenamiento rc=0 en 4,2 s, candidato traído aceptado y
      sin activar, puerta rc=4 (pierde frente a la escalera, nada se instala). PINN (`ensayo_pinn_cpu.log`): 59/6/7
      episodios salen y los 24 de prueba se quedan, entrenamiento rc=0 en 11,4 s, traído sin activar, puerta rc=0 sin
      promover («no mejora al flujo físico»); pese al nombre del registro, ese ajuste corrió en CUDA (Windows descarta
      `CUDA_VISIBLE_DEVICES` vacío; el del intérprete ya va con `-1`). Intérprete: `--preparar-colab` (`ensayo_interprete_preparar.log`) saca 58 737
      filas de entrenamiento y 1 696 de selección y seudonimiza 20 204 proyectos; la orden de `FAMILIAS` llega desde
      `datos` del paquete y el guion se niega a entrenar sin CUDA (`ERROR_ENTORNO`, «nunca en la CPU»; el turno de GPU lo
      tenía la suite de otra sesión y el entrenamiento local no se autoriza): esa fase queda para Colab; el paquete
      sigue intacto (`verificar_paquete` con sus dos huellas). El ensayo encontró una fuga real (113:RF-23): la
      `factibilidad` del manifiesto de las familias de obras llevaba las rutas de DIgSILENT con los nombres del
      alimentador; `entrenamiento_remoto.factibilidad_sin_nombres` las saca con el seudónimo de su grafo
      (`test_113_rf23_la_factibilidad_del_manifiesto_sale_con_los_seudonimos_de_su_red`, rojo
      `rojo_113_rf23_factibilidad.log` y verde `verde_113_rf23_factibilidad.log`). Sigue abierta por la fase con GPU del
      intérprete (en Colab) y por RF-15: preparar un paquete VNR-GIS público pide primero convertirlo (080/023, con su
      copia de SQL Server) y capturar su red en el gemelo, lo mismo que falta para RF-121; sin una red así en el equipo
      no hay código que probar con datos reales y no se descargó nada.
- [x] T9. Enlace directo a Colab en el cuaderno. (RF-17) Hecho cuando: el cuaderno lleva el enlace «Abrir en Colab» y
      `test_el_cuaderno_tiene_su_enlace_directo_a_colab` lo comprueba; evidencia: esa prueba en verde el 2026-11-27. El
      enlace abre el cuaderno de `main`: funciona en cuanto la rama esté integrada.
- [x] T10 LUGARES-SIN-NOMBRE (28-11). El nombre de un lugar tras su clase no sale a Colab. (RF-22)
      Hecho cuando: `tests/test_interprete_codificador.py` (113:RF-22) en verde con su rojo por aserción, y el paquete del
      intérprete preparado con las órdenes reales sin ningún nombre de lugar. Hecho el 2026-11-28 (evidencia en el commit
      que lo integra).
- [x] T11 GRAFOS-SIN-NOMBRES (28-11). El grafo de MADRL sale con seudónimos y la misma red. (RF-23)
      Hecho cuando: `tests/test_entrenamiento_remoto.py` (113:RF-23) en verde con su rojo por aserción, y el paquete
      `madrl_obras` de LL203 sin ningún nombre (comprobado: ni el cliente de la barra ni la estructura del proyecto) y con
      677 nodos, 680 ramas y 22 zonas como el original. Hecho el 2026-11-28.
- [x] T14 PRONOSTICO-SIN-LIBROS (28-11). El dataset del pronóstico sale sin nombres de libros y se sigue abriendo
      con su huella; el grafo de MADRL, con seudónimos estables (lo mismo que la T11). (Aclaración de RF-6, RF-23)
      Hecho cuando: `test_el_grafo_de_madrl_sale_con_seudonimos_estables` y
      `test_el_dataset_del_pronostico_sale_sin_libros_y_se_abre_con_su_huella` (113:RF-23, 113:RF-6) en verde con su rojo
      por aserción.
- [x] T12 COLAB-DESDE-LA-WEB (28-11). Una fila por familia con su dataset resuelto, su previa y «Preparar y subir a
      Drive» como trabajo; «Abrir Colab» y «Traer los candidatos». (RF-24 a RF-32)
      Hecho cuando: las pruebas de API de `tests/test_entrenamiento_remoto.py` (113:RF-24 a RF-32) y
      `frontend/test/entrenarEnColab.test.mjs` en verde con su rojo por aserción, `tsc`, `npm run build` y
      `tools/generar_contrato_api.py --check` correctos.
- [x] T13 CUADERNO-EN-COLA (28-11). El cuaderno pide la A100 al abrirse y, sin `PAQUETE`, entrena en cola los pendientes,
      cada uno en la revisión de su paquete. (RF-33, RF-34)
      Hecho cuando: `test_el_cuaderno_pide_la_a100_al_abrirse` y `test_sin_paquete_el_cuaderno_entrena_en_cola_los_pendientes`
      (113:RF-33, RF-34) en verde con su rojo por aserción. La corrida real en Colab va con la T7.
- [x] T15 ESTUDIO-COLAB (28-11). Estudio completo de cada corrida: descriptiva, métricas, contrastes, gráficas,
      benchmark y veredicto informativo, con el mismo módulo en Colab y en el equipo, y su celda final del cuaderno.
      (RF-35 a RF-50) Hecho cuando: `tests/test_informe_colab.py` y
      `test_la_celda_final_del_cuaderno_calcula_y_muestra_el_estudio` (113:RF-35 a RF-50) en verde con su rojo por
      aserción; evidencia en `D:/csg/PM_IMPL/informe_colab/`. La corrida real en Colab va con la T7.
- [x] T17 SELLADO-SIN-RUTAS (28-11). El paquete deja fuera la procedencia local del corpus sellado y rechaza, con su
      motivo, un corpus de redacción sellado con rutas del equipo. (RF-51, RF-52)
      Hecho cuando: `tests/test_entrenamiento_remoto.py` (113:RF-51, RF-52) en verde con su rojo por aserción: ningún
      fichero del paquete de un corpus sellado sintético lleva la ruta del equipo ni el nombre de la carpeta de origen.
      Hecho el 2026-11-28 (agente sellado-sin-rutas, entregado por parche a d8): rojo por aserción en
      D:/csg/PM_IMPL/sellado_sin_rutas/rojo.log y rojo2.log; verde en verde2.log y, renumerado, verde3_renumerado.log.
- [x] T18 REDACCION-EN-COLAB (28-11). `asistente_qlora.py preparar-colab` deja la exportación para Colab de un corpus de
      redacción sellado, `entrenar` la acepta allí sin la custodia, `evaluar` comprueba aquí que el candidato salió de
      ella y el panel empaqueta la exportación. (RF-53, RF-54, RF-55, RF-56, RF-57)
      Hecho cuando: `tests/test_entrenamiento_remoto.py` y `tests/test_asistente_qlora.py` (113:RF-53 a RF-57) en verde
      con su rojo por aserción, sin GPU; la corrida real en Colab va con la T7.
      Hecho el 2026-11-28 (agente sellado-sin-rutas, entregado por parche a d8): rojo por aserción en
      D:/csg/PM_IMPL/sellado_sin_rutas/rojo.log y rojo2.log; verde en verde2.log y, renumerado, verde3_renumerado.log.
- [x] T19 PINN-EN-COLAB (28-11). La PINN del gemelo sale sin la prueba y con seudónimos, Colab ajusta sus miembros con
      el código de aquí y la puerta local la examina con la prueba del equipo. (RF-59, RF-60, RF-61, RF-62)
      Hecho cuando: `tests/test_pinn_colab.py` (113:RF-59 a RF-61) y las pruebas de la web de
      `tests/test_entrenamiento_remoto.py` (113:RF-62) en verde con su rojo por aserción, y el ensayo en CUDA desde un
      paquete. Hecho el 2026-11-28: `tools/digital_twin_entrenar.py --preparar-colab`, `--solo-entrenar` y
      `--examinar-colab` (`oraculo.preparar_colab`, `entrenar_colab`, `examinar_colab`); rojo por mutación de cada RF
      (`D:/csg/PM_IMPL/familias_colab/rojo_mutaciones.log`) y ensayo (`ensayo_pinn.log`).
- [x] T20 MASAC-EN-COLAB (28-11). El agente MASAC entra en Colab con la red del gemelo y los límites de su modo sombra.
      (RF-63; 114:RF-24 a RF-27)
      Hecho cuando: las pruebas 113:RF-63 de `tests/test_entrenamiento_remoto.py` y 114:RF-24 a RF-27 de
      `tests/test_masac_agente.py` en verde con su rojo por aserción, y el ensayo desde un paquete. Hecho el 2026-11-28
      (`rojo_mutaciones.log`, `ensayo_masac_cpu.log`, `ensayo_masac_cuda.log` en `D:/csg/PM_IMPL/familias_colab/`).
- [x] T21 UN-SOLO-ENTRENAMIENTO (28-11). Todas las familias que aprende el conversor en `FAMILIAS`, la GRU temporal
      fuera con su motivo, y el cuaderno y el panel sin nombrar ninguna. (RF-58)
      Hecho cuando: `test_un_solo_entrenamiento_completo_cubre_todas_las_familias` (113:RF-58) y la prueba 113:RF-58 de
      `frontend/test/entrenarEnColab.test.mjs` en verde con su rojo por aserción. Hecho el 2026-11-28.
- [x] T22 INTERPRETE-SIN-EMPRESA (28-11). El texto libre del intérprete sale sin la empresa del perfil, sin nombres de
      proyectos del conversor y sin nombres de carpetas. (RF-64, RF-65, RF-66)
      Hecho cuando: `test_113_rf64_*`, `test_113_rf65_*` y `test_113_rf66_*` de `tests/test_interprete_codificador.py`
      en verde con su rojo por aserción, y los paquetes del intérprete preparados otra vez desde la web sin ningún
      nombre del catálogo del espacio en su texto (escaneo fuera del repositorio).
      Hecho el 2026-11-28: rojo por aserción (D:/csg/PM_IMPL/rf64_rojo.log) y verde (rf64_verde.log); los dos paquetes
      del intérprete preparados otra vez desde la web en e8946200 y escaneados con el catálogo del espacio sin ningún
      nombre real (evidencia en D:/csg/PM_IMPL/rf64_evidencia.md; los anteriores, retirados de Drive).
- [x] T23 CUADERNO-PY313 (28-11). El cuaderno instala el código en el Python de Colab y un paquete que falla no para la
      cola. (RF-67, RF-68, RF-69, RF-70, RF-71)
      Hecho cuando: `test_113_rf67_el_cuaderno_instala_sin_las_ataduras_del_equipo` `test_113_rf68_un_paquete_que_falla_no_para_la_cola` y
      `test_113_rf69_la_salida_de_cada_orden_se_ve_y_queda_en_drive` y
      `test_113_rf70_cada_orden_escribe_en_el_disco_de_colab_y_se_copia_a_drive` y
      `test_113_rf71_cada_semilla_deja_sus_tiempos_y_csv_para_el_analisis` en verde con su rojo por
      aserción. Hecho el 2026-11-28 (rojo de las tres en D:/csg/PM_IMPL/rf67_69_rojo.log); la corrida en Colab va con la T7.
- [x] T24 ENTRENAMIENTO-OFICIAL (29-11). Seguimiento desde Drive, semillas a la vez, lotes y TF32 de una GPU grande
      y presupuesto para converger, con el tope de épocas de cada familia. (RF-72, RF-73, RF-74, RF-75)
      Hecho cuando: `test_113_rf72_*` a `test_113_rf75_*` de `tests/test_entrenamiento_remoto.py` en verde con su
      rojo por aserción, y la cola simulada con tres semillas que tardan 6 s cada una termina en menos de 15 s.
      Hecho el 2026-11-29: rojo en D:/csg/PM_IMPL/rf72_74_rojo.log (RF-72 a RF-74 contra el cuaderno de 0edb269a);
      la simulación tardó 7,9 s frente a 18 s en serie; las opciones añadidas existen en las revisiones de los
      paquetes (87f2094b, e8946200); presupuesto de MADRL medido en Pisco (dos iteraciones y NSGA-II, 491 s).
- [x] T25 CORRIDA-OFICIAL-COMPLETA (29-11). Carpeta de la orden, variantes como unidades, clientes con seudónimo,
      puerta de la PINN con la carpeta traída y una celda por grupo. (RF-76, RF-77, RF-78, RF-79, RF-80)
      Hecho cuando: `test_113_rf76_*` a `test_113_rf80_*` en verde con su rojo en la base, y la cola simulada con dos
      variantes y tres semillas de 6 s cada una termina el grupo en menos de 15 s. Hecho el 2026-11-29: rojo sobre
      1be9b938 en D:/csg/PM_IMPL/rf76_80_rojo.log; las seis unidades en 6,3 s frente a 36 s en serie, la celda de lo
      demás tomó el otro paquete y el resumen trae nueve filas (D:/csg/PM_IMPL/simular_grupos.log).
- [ ] T26 NUCLEOS-POR-UNIDAD (30-11). Las unidades a la vez se reparten la CPU de Colab, e interrumpir la celda corta
      toda la cola. (RF-81, RF-82)
      Hecho cuando: `test_113_rf81_*` en verde con su rojo por aserción en la base, y la celda del pronóstico
      relanzada en Colab dice cuántas van a la vez y con cuántos hilos; `test_113_rf82_*` en verde, con su rojo
      (seis unidades arrancan tras interrumpir) sobre el cuaderno de la RF-81, y el primer origen de N-HiTS en Colab
      tarda menos de la mitad de los 2645 s de la corrida sin reparto.
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «113 T26» del cuaderno, RF-91).
- [x] T27 SOLO-ALGUNAS-VARIANTES (30-11). Un paquete con solo las variantes pedidas. (RF-83)
      Hecho cuando: `test_113_rf83_*` en verde con su rojo por aserción en la base, y el paquete de kVAR preparado
      desde el equipo lleva solo sus variantes.
      Hecho el 2026-11-30: rojo por aserción sobre 5d70d5f6 (D:/csg/PM_IMPL/kvar/rojo/rojo.log); el paquete
      pronostico_demanda_040932b3_b8b487a6, preparado desde el equipo con los datos ya anonimizados del paquete de
      76c93c2a, lleva solo cabecera_kVAR, cliente_kVAR y escaladas_kVAR en su manifiesto y en su huella.
- [ ] T28 USO-DE-RECURSOS (30-11). El uso de la GPU y de la CPU en Drive mientras entrena. (RF-84)
      Hecho cuando: `test_113_rf84_*` en verde con su rojo por aserción en la base, y la corrida de Colab deja su
      `uso_recursos.csv` con una fila por minuto.
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «113 T28» del cuaderno, RF-91).
- [x] T29 BASE-DEL-ASISTENTE-EN-COLAB (30-11). La base NF4 fijada, en la caché antes de entrenar. (RF-85)
      Hecho cuando: `test_113_rf85_*` en verde con su rojo por aserción en la base, y en Colab las semillas del
      asistente de redacción pasan de cargar la base y entrenan.
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «113 T29» del cuaderno, RF-91).
      Cerrada el 2026-12-16 con la evidencia existente: rojo por aserción en `D:/csg/PM_IMPL/redaccion_rojo/rojo.log`,
      `test_113_rf85_*` en verde, y en Colab las tres semillas de redacción cargaron la base fijada y entrenaron
      (`training_completed`, examinadas el 01-12).
- [ ] T30 AJUSTES-DE-DRIVE-EN-LA-COLA (30-11). La cola entrena con los ajustes de Drive. (RF-86)
      Hecho cuando: `test_113_rf86_*` en verde con su rojo por aserción en la base, y la corrida de Colab de MASAC
      registra los episodios de GPU grande.
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «113 T30» del cuaderno, RF-91).
- [x] T31 PAQUETE-POR-FAMILIA (30-11). Dos familias con los mismos datos no se confunden al traer. (RF-87)
      Hecho cuando: `test_113_rf87_*` en verde con su rojo por aserción en la base. Hecho el 2026-11-30 (evidencia en el
      commit que lo integra).
- [x] T32 TRAER-DE-COLAB-SOLO (05-12). La web trae sola de Drive lo nuevo de Colab y la puerta local lo examina en el
      mismo ciclo de aprendizaje, sin traer dos veces, sin tocar lo traído ni Drive. (RF-88)
      Hecho cuando: `test_113_rf88_*` de `tests/test_colab_traer_solo.py` en verde con su rojo por aserción sobre esbozos
      vacíos en la base: resultado nuevo traído una vez y examinado en la etapa vinculada, segunda pasada sin nada, lo
      que no cuadra con su motivo sin parar a los demás, sin Drive nada, con `CSG_AUTOENTRENAMIENTO=0` nada, y la
      vigilancia pide otro ciclo con el siguiente resultado. Hecho el 2026-12-05: rojo en D:/csg/PM_IMPL/rf88/rojo.log
      (3 fallidas por aserción, 3 en verde que son las de «no hace nada»); verde en D:/csg/PM_IMPL/rf88/verde.log.
- [x] T33 COLAB-LISTO-PARA-ENTRENAR (05-12). Episodios de MAPPO-GAT en su paquete, una celda por tarea abierta, el
      candidato sellado al final y la prueba de coherencia del cuaderno con el código. (RF-89, RF-90, RF-91, RF-92,
      RF-93) Hecho cuando: `tests/test_cuaderno_colab_coherencia.py` (113:RF-89 a RF-93) en verde con su rojo contra el
      cuaderno del 01-12, y `docs/runbooks/colab-entrenamientos.md` con una línea por tarea. Hecho el 2026-12-05: rojo en
      D:/csg/PM_IMPL/colab_listo/rojo_cuaderno_viejo.log y verde en D:/csg/PM_IMPL/colab_listo/verde.log.
- [ ] T34 REENTRENO-CON-CRITERIOS-EN-H100 (06-12). El cuaderno pide la H100; el ciclo automático no entrena en el equipo y
      recomienda reentrenar en Colab solo con volumen, necesidad y espera; un paquete con el mismo dataset y código no
      sale; la cuenta que baja no relanza el ciclo; Colab por defecto y lo local en su carril con la mitad de los hilos y
      prioridad baja; cada destino con su presupuesto; la vuelta de Colab no se pierde por un commit ni por varios paquetes de una
      familia; la auditoría del 06-12: el cierre de huérfanos respeta la suite y las cadenas, la vigilancia no repite
      avisos, los criterios ven los modelos en uso reales, un paquete sin revisión anterior sale, lo que la puerta no
      examinó vuelve a examinarse, el PINN que falla cae al flujo físico, las escrituras concurrentes van con candado, la
      cancelación no corre lo cancelado y el ciclo de Colab no espera al operador. (RF-33, RF-94 a RF-116)
      Hecho cuando: `tests/test_criterios_reentreno.py` (113:RF-94 a RF-106, RF-109 a RF-116) en verde con su rojo por aserción en la base,
      `test_el_cuaderno_pide_la_h100_al_abrirse`, las de 113:RF-103 (`test_carpeta_pf.py`), 113:RF-107
      (`test_vinculos_aprendizaje.py`) y 113:RF-108 (`test_coordinacion_agentes.py`) en verde.
      Avance del 2026-12-09: el verde está, con `test_criterios_reentreno.py`, `test_cuaderno_colab_coherencia.py`,
      `test_carpeta_pf.py`, `test_vinculos_aprendizaje.py` y `test_coordinacion_agentes.py` en la tanda «3 failed, 664
      passed» (las tres fallidas son citas de la base en `test_textos_sin_requisitos.py`; registro `lote4.log` de la
      entrega de varios_0912). Falta el rojo por aserción en la base, anterior al código de RF-94 a RF-116, que no se
      guardó.
- [x] T35 SIN-CACHE-DEL-ENTRENAMIENTO (06-12). El manifiesto, el «traer» y la verificación dejan fuera la caché del
      prefijo. (RF-117)
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k rf117` en verde con su rojo por aserción en la base.
      Hecho el 2026-12-06: rojo por aserción (<repositorio>/datos/registros/puertas/puertas_0512/escalera/rojo_113_rf117.log); verde en
      <repositorio>/datos/registros/puertas/puertas_0512/escalera/verde_113_rf117.log. Las cachés ya traídas se retiran al migrar los datos.
- [x] T36 REGLAS-EN-EL-PAQUETE (07-12). El manifiesto de `madrl_obras` y `masac_obras` lleva la huella y la lista del
      registro de reglas, y la puerta local dice qué reglas cambiaron si no es la de hoy. (RF-118, RF-119; 114:RF-113)
      Avance (2026-12-07, rama `feat/ia-control-0712`): `dominio/reglas_conversor.huella()` y `resumen()` existen, y
      `coordinacion_agentes.episodios_obras_para_colab` ya deja fuera los episodios que el registro no admite (114 T47);
      el manifiesto aún no lleva la huella.
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k "rf118 or rf119"` en verde con su rojo por aserción
      en la base.
      Hecho el 2026-12-09: `reglas_conversor.lista()` y `cambios_desde()`; el manifiesto lleva `reglas_lista` y el motivo
      del rechazo nombra las reglas nuevas, retiradas y cambiadas (RF-119 aclarado: el candidato con otra huella sigue
      sin traerse, porque su política no se cargaría). En la base, `reglas_lista` no estaba en el manifiesto y el motivo
      no nombraba reglas; con el cambio, «6 passed, 125 deselected in 15.73s» (`-k "rf118 or rf119 or rf113"` sobre
      `test_entrenamiento_remoto.py`, `test_colab_madrl_corpus.py` y `test_reglas_conversor.py`).
- [ ] T37 CORPUS-DE-SISTEMAS-Y-EMPRESAS (07-12). Los cuatro sistemas y las distribuidoras convertidas desde su VNR-GIS, cada
      red en su carpeta con su huella y sus seudónimos, y el sistema no visto fuera del paquete. (RF-120 a RF-123;
      114:RF-123) Depende de la 114 T57 (las redes) y de la 080 (los paquetes descargados).
      Avance (2026-12-09):
      - RF-120 y RF-122 ya los da la 114:RF-123: cada otro proyecto en `sistemas/<seudónimo>/`, con su huella.
      - RF-123: con cuatro sistemas, el último de los otros se reserva como no visto. Su red y lo de su PIDE no salen;
        el índice da su seudónimo y su huella, y el proyecto queda en `reservado.json`, fuera del paquete.
      - Prueba: `tests/test_colab_madrl_corpus.py -k rf123`, «123 passed, 1 skipped» con `test_entrenamiento_remoto.py`.
      - Falta la RF-121: las redes de otras distribuidoras desde su VNR-GIS oficial, que primero hay que convertir y
        capturar en el gemelo (080). Falta también el escaneo de un paquete real.
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k "rf120 or rf121 or rf122 or rf123"` en verde con su
      rojo por aserción en la base, y un paquete preparado desde la web con los grafos reales escaneado sin ningún nombre
      de sistema, empresa, proyecto ni SED (escaneo fuera del repositorio).
- [x] T38 PIDE-EN-EL-PAQUETE (07-12). Las demostraciones del coordinador, los ejemplos de diagnóstico y las candidatas de
      la recompensa del PIDE en el paquete, con seudónimos, lo que falta dicho y lo descartado contado. (RF-124 a RF-128;
      114:RF-124 a RF-126)
      Avance (2026-12-07, rama `feat/ia-control-0712`): `adaptadores/madrl_pide.py` da `demostraciones_de_coordinador`,
      `ejemplo_de_diagnostico` y `recompensa_por_criterio_pide` (114 T58 a T60 cerradas); el empaquetado no los usa aún.
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k "rf124 or rf125 or rf126 or rf127 or rf128"` en verde
      con su rojo por aserción en la base, y `tests/test_cuaderno_colab_coherencia.py` (RF-92) en verde con las opciones
      nuevas de la orden de cada familia.
      Hecho el 2026-12-09:
      - `tools/pide_pf.py` deja la lectura compacta de cada caso (sin nombres de barra ni balance por alimentador) en el
        fichero que pide la web.
      - `services.pide_ejecutar` la guarda, con las candidatas del art. 14 y los pesos del art. 15.3, en
        `<almacén de los agentes>/pide/<proyecto>/<fecha>`.
      - `entrenar_colab` lleva al paquete la última corrida de cada proyecto cuya red sale: los ejemplos con la etiqueta
        sobre las mismas rutas del grafo (un solo seudónimo al empaquetar), y las candidatas con el alimentador y el
        código seudonimizados. Lo que falta se dice en el registro, en la fila del panel y en el manifiesto
        (`opcionales`); lo que no entra se cuenta.
      - Las órdenes de `madrl_obras` y `masac_obras` llevan `--pide {datos}/pide`. Los dos guiones aprenden los límites
        del diagnóstico, miden su F1 en los ejemplos apartados y dejan la elegida por `priorizar` de cada problema
        (`madrl_pide.lo_del_pide_del_paquete`).
      - Las pruebas están en `tests/test_colab_madrl_corpus.py` (`-k "rf125 or rf126 or rf127"`), no en
        `test_entrenamiento_remoto.py`: ese fichero ya tiene el entorno del paquete de MADRL.
      - En la base, el paquete no tenía `pide/` y las órdenes no llevaban `--pide`.
      - Con el cambio: «229 passed, 1 skipped in 138.59s» en `test_colab_madrl_corpus`, `test_madrl_pide`,
        `test_cuaderno_colab_coherencia`, `test_entrenamiento_remoto`, `test_dataset_regulatorio_colab`,
        `test_reglas_conversor`, `test_pide_web`, `test_pide` y `test_pide_estudios_por_anio`. La omitida pide
        `CSG_RED_SISTEMA`.
      - La lectura real de DIgSILENT queda para la T39.
- [ ] T39 [Colab] MADRL-CON-EL-PAQUETE-COMPLETO (07-12). La corrida de las familias de obras en la H100 con el corpus de
      sistemas y lo del PIDE, y su vuelta por la puerta local. (RF-118 a RF-128; cierra con la 114 T61)
      Hecho cuando: los candidatos vuelven con la huella de reglas de su paquete y la puerta local de la 114 los examina
      sobre el sistema no visto; la evidencia consta aquí. Lo lanza el usuario, con su celda del cuaderno (RF-91).
- [x] T40 UN-SOLO-BOTON (08-12). «Entrenar en Colab» por fila y «Entrenar todo en Colab» en el panel: previa, paquete
      en Drive y Colab abierto en un clic, con las redes de todos los proyectos calibrados en las familias de obras.
      (RF-129 a RF-132)
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k "rf129 or rf130 or rf131 or rf132"` y
      `node --test frontend/test/entrenarEnColab.test.mjs` en verde.
- [x] T41 SIN-ENTRENAR-EN-EL-EQUIPO (08-12). La auditoría de la arquitectura de IA encontró tres vías de la web que
      entrenaban en la GPU del equipo (reentreno de la PINN, aprender del caso y las redes del pronóstico bajo petición),
      y la medida del ingenuo estacional con huecos que rechazaba todos los pronósticos de cabecera. (RF-94; 089:RF-123)
      Hecho cuando: `pytest -q tests/test_motores_web_mej4.py -k "rf94 or rf131" tests/test_informe_colab.py -k 089` en
      verde.
- [x] T42 DATASET-REGULATORIO-EN-EL-PAQUETE (08-12). El dataset regulatorio de la 116 en los paquetes de las obras y del
      conocimiento: entrenamiento y validación salen, la prueba se queda; los factores de frenaje como fragmentos
      citables; el manifiesto y el panel dicen si va; el frenaje sale solo de un dataset construido sin nombres.
      (RF-133 a RF-136; el consumidor de las obras es la 114 T64)
      Hecho cuando: `pytest -q tests/test_dataset_regulatorio_colab.py -k "rf133 or rf134 or rf135 or rf136"` y
      `tests/test_cuaderno_colab_coherencia.py` en verde. Límite: el dataset real del equipo es anterior a la limpieza de
      nombres; hasta construirlo otra vez con `tools/dataset_regulatorio.py`, sale solo su cumplimiento.
- [x] T43 ORDENES-CON-TODO-EL-PAQUETE (08-12). Las órdenes de MAPPO-GAT y MASAC pasan las redes de los sistemas, el
      coordinador y, en MASAC, sus episodios; la web prepara el paquete de MASAC con episodios y coordinador. (RF-137; el
      uso en los guiones es la 114 T65)
      Hecho cuando: `pytest -q tests/test_agentes_varios_sistemas.py -k rf137`, `tests/test_cuaderno_colab_coherencia.py`
      y `tests/test_entrenamiento_remoto.py -k las_ordenes_son_las_ensayadas` en verde.
- [x] T50 FAMILIAS-QUE-FALTABAN (08-12). El clasificador de informes, el alumno generativo de órdenes y la PINN por
      fases, con su exportación, su orden, su fila del panel, su celda del cuaderno, su puerta local y su criterio de
      reentreno; los criterios de la redacción y el conocimiento. (RF-140 a RF-151)
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k "rf14 or rf15 or 050_rf70 or 050_rf71"`,
      `tests/test_asistente_clasificador_vectores.py -k 113`, `tests/test_corpus_contrato_llm.py -k 113` y
      `tests/test_cuaderno_colab_coherencia.py` en verde.
- [ ] T51 [Colab] LAS-TRES-FAMILIAS-EN-LA-H100. La corrida del alumno de órdenes (047 T7), del clasificador (043 T13) y de
      la PINN por fases (082 T12) en Colab, y su vuelta por la puerta local. (RF-141, RF-147, RF-149)
      Hecho cuando: los candidatos vuelven y su puerta local los registra en 043; falta la corrida de Colab.
- [x] T52 RESULTADOS-EN-DRIVE (09-12). Lo traído de Colab y sus exámenes van a `modelos` del proyecto en
      Drive, por familia; en el equipo queda solo el registro con lo que está en uso; lo que ya estaba en el disco se lleva
      a Drive con su huella. (RF-152 a RF-154, RF-176)
      Hecho cuando: `pytest -q tests/test_modelos_en_drive.py` en verde, la web integrada trae a Drive y la carpeta
      `datos/modelos/colab` del equipo queda vacía con su contenido verificado en Drive.
      Avance (09-12): `runtime_paths.llevar_resultados_a_drive` (RF-176) lo hace en el mantenimiento diario de la web
      (`retencion.py`), con su huella y sin tocar la sal ni los preparados; `tests/test_modelos_en_drive.py` en verde.
      Falta: la web integrada en marcha y su primera revisión diaria, que deja `traidos` vacío en el equipo.
      Cerrada el 2026-12-16 con la evidencia existente: `test_modelos_en_drive.py` en verde, `traidos` vacío en el
      equipo y su contenido en `modelos/colab/traidos` de Drive, comprobado por huella, y el mantenimiento diario de
      la web corre el paso (`retencion.json` del 16-12 sin errores); la sal y `preparados.json` se quedan por RF-176.
- [x] T53 DATASET-MAS-AMPLIO (09-12). El paquete de cualquier familia sale solo con un dataset más amplio que el último
      entrenado, según el volumen de su familia; ni el mismo dataset con otro código. «Reentrenar» del asistente ya no
      entrena en el equipo sin la orden expresa. (RF-155, RF-156)
      Hecho cuando: `test_criterios_reentreno.py` (RF-155 por familia, por fracción y por corpus; RF-156 sin lanzar
      proceso) pasa con las del asistente y de Colab. Hecho el 2026-12-09: 211 pasan, 1 omitida.
- [x] T54 PUERTA-Y-USO-DE-LENGUAJE (09-12). La redacción, el conocimiento y el alumno de órdenes traídos de Colab pasan
      su puerta solos en la etapa vinculada, quedan pendientes si falta con qué medir, y el aprobado queda en uso con su
      puntero y su anterior. (RF-157 a RF-162)
      Hecho cuando: `pytest -q tests/test_lenguaje_en_uso.py` en verde, con dobles de Ollama y de las herramientas.
- [x] T55. El dataset regulatorio desde la web: botón, trabajo en el carril del aprendizaje y construcción antes del
  paquete si falta. (RF-163, RF-164)
      Hecho cuando: `pytest -q tests/test_piezas_enganchadas.py -k 113` en verde.
- [x] T56 UN-BOTON-Y-EL-ORDEN-EN-EL-CUADERNO (09-12). «Abrir en Colab» como único botón principal, que sube cada familia
      lista y abre el cuaderno; lo de cada familia en «Detalle por familia»; el orden de dependencias en el código
      (`entrenamiento_remoto.ORDEN_COLAB`) y la celda 4.0 del cuaderno que lo sigue y salta lo que no tiene paquete; el
      panel sin releer lo que no cambió (`MemoPorFichero`). (RF-165 a RF-172)
      Hecho cuando: `pytest -q tests/test_colab_orden_y_rapidez.py tests/test_entrenamiento_remoto.py
      tests/test_cuaderno_colab_coherencia.py`, `node --test frontend/test/entrenarEnColab.test.mjs` y `npm run build`
      en verde, y el panel del espacio real medido con un cliente de solo lectura en menos de 10 s.
- [x] T57 TODO-DE-UNA-VEZ (09-12). «Abrir en Colab» sube en un clic todas las familias listas que el criterio de
      reentreno recomienda, y ninguna otra; de las listas que no suben, el motivo junto al botón; el manual del operador
      da el entrenamiento como un único paso (clic, «Ejecutar todo», «Traer los candidatos»). (RF-173 a RF-175)
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k "rf173 or rf174"`, `node --test
      frontend/test/entrenarEnColab.test.mjs` y `npx tsc --noEmit -p frontend` en verde.
- [x] T58 AGENTES-DESDE-SU-CANDIDATO (14-12). El criterio de reentreno de MAPPO-GAT y MASAC cuenta los episodios
      nuevos desde el `dataset_vigente` de su último candidato, no desde el corte del ciclo. (RF-177)
      Hecho cuando: `pytest -q tests/test_criterios_reentreno.py -k rf177` en verde.
- [x] T59 LISTAS-SIN-RELEER (19-12). La lista del gemelo, los flujos de los estudios y las cuentas de los datasets se
      indexan por fichero y la web no los carga enteros en cada vista. (RF-178)
      Hecho cuando: `pytest -q tests/test_colab_orden_y_rapidez.py -k rf178` en verde y el panel del espacio real
      responde en menos de 10 s con la página abierta (medido el 19-12: 4,5 s; la web, de 4,8 a 0,7 GB).
- [x] T60 FAMILIAS-EN-TURNO (21-12). RF-179. «Abrir en Colab» lanza las familias una a una y espera a cada trabajo
  antes de la siguiente; la previa se pide en su turno. Hecho cuando: `node --test test/entrenarEnColab.test.mjs` pasa
  con la prueba de RF-179, en rojo sin el cambio.
- [x] T61 COLA-QUE-SOBREVIVE (21-12). RF-180, RF-181. El botón principal salta lo subido en 12 h y la cola se guarda en
  la sesión del navegador. Hecho cuando: `node --test test/entrenarEnColab.test.mjs` pasa con la prueba de RF-180 y
  RF-181, en rojo sin el cambio.
- [x] T62 FUENTES-MUDADAS (21-12). RF-182. La custodia del corpus lee la fuente en `datos/` si su ruta sellada era de
  `output/`. Hecho cuando: `pytest tests/test_llm_destilacion.py -k rf182` pasa, en rojo sin el cambio.
- [x] T63 CORPUS-COPIADO (21-12). RF-183. La partición del corpus v7 se lee de su sitio de datos si su huella es la
  sellada. Hecho cuando: `pytest tests/test_corpus_contrato_llm.py -k rf183` pasa, en rojo sin el cambio.
- [x] T64 SIN-DATOS-NUEVOS (21-12). RF-184. El mismo dataset termina bien, sin subir, en vez de «Falló». Hecho cuando:
  `pytest tests/test_criterios_reentreno.py -k rf184` pasa, en rojo sin el cambio.
- [x] T65 EPISODIOS-QUE-ENSENAN (22-12). RF-185. El aviso de reentreno de las dos PINN cuenta los episodios que enseñan a
  cada una, no los ficheros. Hecho cuando: `pytest tests/test_criterios_reentreno.py -k rf185` pasa, en rojo sin el cambio.
- [x] T66 COMPARAR-CON-LO-ENTRENADO (27-12). RF-186. Un paquete preparado que nunca se entrenó no impide preparar otro.
  Hecho cuando: `pytest tests/test_criterios_reentreno.py -k rf186` pasa, en rojo sin el cambio.
- [x] T67 AGENTE-DE-OPERACION (30-12). RF-187. La familia del agente que opera el conversor, en el panel, el cuaderno, la
  puerta local y los criterios. Hecho cuando: `pytest tests/test_agente_operacion.py -k rf187` pasa.
