# Tareas — Spec 082

- [x] T1. Nada fuera de la red: tramos imposibles, nodos sin definir, maniobras, bancos y recuento. (RF-1, RF-2, RF-3, RF-4, RF-12)
      Hecho cuando: `pytest tests/test_oraculo_por_fases.py tests/test_oraculo.py` pasa.
- [x] T2. Veredicto por fases, comparación y convergencia falsa, también en la red unida y la corrección. (RF-5, RF-6, RF-7, RF-8, RF-9, RF-10, RF-11)
      Hecho cuando: `pytest tests/test_oraculo_por_fases.py tests/test_oraculo_corrige.py` pasa.
- [x] T3. Comprobación permanente en `docs/regresiones/` al rebasar sobre `integracion/065`. (RF-13)
      Hecho cuando: `pytest tests/test_regresiones.py tests/test_oraculo_por_fases.py` pasa con la ficha.
- [x] T4. [DIgSILENT] Contraste con el flujo desequilibrado y Caso base de TI09 y C+æ02 reimportados. (RF-14)
      Hecho cuando: el error medio de tensión es de 0,5 puntos o menos en los dos, con evidencia en `D:/BaseDatosVNRGIS/evidencia`.
      Medido el 2026-11-03: TI09 cumple (+0,00 puntos; 6,472 frente a 6,473 MW). C+æ02 no: +0,92 puntos con su demanda nueva, Vmin 0,789 en DIgSILENT y 0,804 aquí. Causa medida en DIgSILENT: los 3 reguladores consumen 0,23 Mvar y 24 kW con la impedancia que DIgSILENT da por defecto a su `TypVoltreg`, y el oráculo los calcula sin impedancia (transformadores: 0,443 frente a 0,447 Mvar; cabecera: 1,44 frente a 1,13 Mvar). Corregido con la T6. Medida final, reimportado: C+æ02 −0,00 puntos de media (7,563 frente a 7,562 MW), máximo 4,8 puntos en la BT de una SED bifásica, Vmin 0,7987 en DIgSILENT y 0,8023 aquí. TI09, sin reguladores ni cambio de demanda, +0,00.
- [x] T6. Reguladores con su impedancia serie en el oráculo, sin cambiar el DGS. (RF-15)
      Hecho cuando: `pytest tests/test_oraculo_por_fases.py` pasa.

Ampliación del 2026-12-03 (el gemelo por fases). Registros rojo y verde de cada una en `D:/csg/PM_IMPL/FASES_082/`.

- [x] T7. Concordancia con DIgSILENT: conjunto congelado, Wilson y falsos factibles aparte; la prueba con la evidencia real
      va por `CSG_CONCORDANCIA_OBRAS`. (RF-17, RF-18)
      Hecho cuando: `pytest tests/test_concordancia_oraculo.py` pasa. El 2026-12-03 no hay en disco ninguna
      `variantes_medidas.jsonl`: la prueba real se omite hasta que la web mida variantes con el oráculo.
- [x] T8. Contador de flujos y segundos por etapa en la selección de obras de cada alimentador. (RF-16)
      Hecho cuando: `pytest tests/test_oraculo_fases_gemelo.py -k rf16` pasa. Cumplido el 2026-12-03 (`contador` con
      `flujos`, `segundos` por etapa y `total_s`; los flujos de `_con_solo` y `con_set_nueva` también cuentan).
- [x] T9. Grafo con fases: letras desde las barras trifásicas, Z0 de las líneas, conexión de los transformadores, carga por
      fase y aviso con un grafo sin letras. (RF-19, RF-20)
      Hecho cuando: `pytest tests/test_oraculo_fases_gemelo.py -k "rf19 or rf20" tests/test_digital_twin_snapshot_pf.py` pasa.
- [x] T10. Motor por fases del gemelo (power-grid-model, `symmetric=False`) con la mínima por fase y la fase más cargada;
      caída analítica de un tramo monofásico y paridad con OpenDSS. (RF-21, RF-22, RF-23)
      Hecho cuando: `pytest tests/test_oraculo_fases_gemelo.py -k "rf21 or rf22 or rf23"` pasa.
- [x] T11. Un alimentador, una subred con la fuente equivalente de su SET, evaluada por lotes, en menos de 60 s con
      `CSG_RED_SISTEMA`, igual con cualquier número de hilos, y la corrección de 098:RF-30 con el mismo flujo. (RF-24 a RF-27)
      Hecho cuando: `pytest tests/test_oraculo_fases_gemelo.py -k "rf24 or rf25 or rf26 or rf27"` pasa.
      Avance del 2026-12-03: `Oraculo.medir` resuelve por fases (`resolver_red`) y los sorteos van en un lote de
      power-grid-model (`pgm_fases_lote`, `Oraculo.medir_lote`); RF-26 y RF-27 con su prueba. En Pisco entero, con letras
      sintéticas, 16 demandas en lote: 0,30–0,50 s con todos los núcleos frente a 0,9–1,0 s una a una, sin diferencia de
      tensión (`F3_medicion_pisco_oraculo_lote.log`). Falta la subred con su fuente equivalente (RF-24) y medir los
      segundos de un alimentador con sus variantes reales (RF-25).
      Avance del 2026-12-06 (con la T20): el corte en la barra de la SET con su fuente equivalente ya existe
      (`digital_twin/subred.py`, RF-64) y se midió en la CPU con `CSG_RED_SISTEMA` (Pisco, 21 alimentadores, un banco de
      300 kvar en hasta 30 barras de cada uno): con la red entera, 0,018–0,030 s por variante y 0,04–0,90 s por
      alimentador; con su subred, 0,000–0,004 s por variante y 0,00–0,11 s por alimentador, con 3·10⁻¹¹ p.u. de diferencia
      (`<repositorio>/datos/registros/puertas/puertas_0512/pinn_subred/segundos_por_alimentador.log`). El flujo no explica los 800–1 300 s por
      alimentador de Pisco: es el número de flujos de la bayesiana, el frente, Markov y el valle (RF-16). Falta que
      `seleccion_por_alimentador` mida cada alimentador en su subred con la tensión de su SET en cada demanda, con las
      cargas nuevas de los demás (RF-24), y medir una selección real por debajo de 60 s (RF-25).
      Avance del 2026-12-09: `OraculoDeAlimentador` (`optimizacion_oraculo.py`) resuelve el alimentador en su subred con
      la fuente equivalente en la barra de su SET, a la tensión que da el sistema entero con la misma demanda y las cargas
      nuevas de todos (un flujo del sistema por demanda, compartido por todas sus variantes); lo que no cabe en la subred
      (una maniobra con otro alimentador) se mide con el sistema entero, y la corrección de 098:RF-30 se calcula en la
      subred con su propio flujo. `seleccion_por_alimentador` lo usa por defecto (`por_subred`) y dice `subred` en cada
      elección. Pruebas `test_082_rf24_*` (sintéticas) y `test_082_rf25_*` (con `CSG_RED_SISTEMA`).
      Hecho el 2026-12-09: `tests/test_oraculo_fases_gemelo.py` entero, con `CSG_RED_SISTEMA` (Pisco) y `-rs`, en la
      tanda «274 passed in 144.68s», sin omitidas (registro `lote3.log` de la entrega de varios_0912). Límite conocido:
      la tensión de la SET es la del sistema con la demanda y las cargas nuevas, no la que deja la obra del propio
      alimentador (en la prueba sintética, menos del 30 % del efecto del banco en la barra de la SET).
- [x] T12. PIT, VAD, PIDE y estudios: el gemelo por el mismo punto de flujo, y las lecturas de DIgSILENT con la suma de las
      fases y la tensión mínima por fase. (RF-28, RF-29)
      Avance (2026-12-08): su familia de Colab (pinn_fases) y su celda del cuaderno (113:RF-140 a RF-151); la corrida de
      Colab del candidato `csg3f` es la T24.
      Hecho cuando: `pytest tests/test_oraculo_fases_gemelo.py -k "rf28 or rf29"` pasa.
      Avance del 2026-12-03: el gemelo entero por `resolver_red` (oráculo de obras, bancos, maniobras y consigna de
      `evolutivo`); el PIT (`red_pandapower`, transmisión equilibrada) no usa el gemelo y el VAD ya va por fases con el
      oráculo de la conversión. Ninguna lectura `m:P`/`m:Q` de un extremo en tools/ ni src/ (prueba estática); la tensión de
      la peor fase (`cargas_pf.u_minima_de_fases`) en `flujo_de_carga`, la escalera y la verificación de `obras_pf`,
      `estudios_pf`, `pide_pf` y `transferencia_pf`. Falta la tensión por fase en `ajuste_cabecera_pf` (la calibración:
      se cambia con su corrida en DIgSILENT), `confiabilidad_pf`, `set_nueva_operacion_pf`, `pit_pf` (equilibrado: `m:u`
      vale) y las herramientas de diagnóstico (`build_system_grid`, `prueba_representacion`, `run_one_study`,
      `informe_casos_guardados`, `convertir_grupos_mdb`, `powerfactory_acceptance`).
      Avance del 2026-12-06 (T21): la instantánea del gemelo (`digital_twin_snapshot_pf.resultados`) guarda la tensión de
      cada fase (`m:u:A/B/C`, 082:RF-76) y la PINN `csg3f` aprende y se examina con la mínima de sus fases. Lo demás de
      arriba sigue en DIgSILENT.
      Hecho el 2026-12-09 (subagente g_fases, sin commit): la tensión de una barra se lee en un solo sitio,
      `dominio/lectura_fases_pf` (`u_minima_de_fases`: la mínima de `m:u:A/B/C`, `m:u` sin fases;
      `u_minima_de_registro` para lo ya guardado), que `cargas_pf` reexporta; lo usan ahora `ajuste_cabecera_pf`
      (diagnóstico, bancos, banda, perfil y tensión de la carga), `confiabilidad_pf`, `set_nueva_operacion_pf`,
      `escanear_alimentador_pf` y los de diagnóstico (`build_system_grid`, `prueba_representacion`, `run_one_study`,
      `informe_casos_guardados`, `convertir_grupos_mdb`, `powerfactory_acceptance`). Solo quedan `'m:u'` el respaldo del
      sitio común, el atributo que se pide junto a sus fases (`set_nueva_operacion_pf`), el catálogo de variables de la
      web, la instantánea del gemelo, que guarda la de siempre junto a cada fase (RF-76, RF-77), y el PIT (`pit_pf`,
      `pit_modelo_area_pf`): transmisión en flujo equilibrado emparejada con el motor abierto en secuencia positiva
      (107:RF-25; la consigna con estatismo y los filtros, 107:RF-34, RF-40, RF-42, son de secuencia positiva), según la
      revisión del integrador del 09-12. Pruebas nuevas
      `test_082_rf29_toda_tension_de_barra_leida_de_digsilent_es_la_de_su_peor_fase` y
      `test_082_rf29_el_sitio_comun_da_la_peor_fase_tambien_de_lo_ya_leido`: rojo por aserción («2 failed, 3 passed»:
      13 ficheros leían `m:u` y `cargas_pf` tenía su propia función) y verde
      `pytest tests/test_oraculo_fases_gemelo.py -k "rf28 or rf29"` «5 passed». La calibración con la peor fase se ve
      en la próxima corrida de DIgSILENT por la web (no es parte de este «Hecho cuando»).
- [ ] T13. [DIgSILENT] Selección de obras de un sistema con ramas de una y dos fases por la web, con la concordancia y los
      segundos por alimentador medidos. (RF-30)
      Hecho cuando: la concordancia de RF-18 se cumple con las variantes medidas y cada alimentador tarda menos de 60 s en
      el oráculo, con su evidencia.
      Avance del 2026-12-09 (subagente de los hilos de los agentes, sin commit): tras cada tanda que la escalera mide en
      DIgSILENT y añade a `variantes_medidas.jsonl`, `services.concordancia_del_oraculo` congela la concordancia en
      `concordancia_congelada.json` junto a la cola, y la puerta de control de los agentes la lee al instalar una
      política (114:RF-122); verde con `pytest -q tests/test_agente_sombra_web.py -k rf122`. Falta lo de DIgSILENT.
      Avance del 2026-12-06: 19 variantes medidas desde el arreglo del oráculo (087:RF-74, Pisco), todas de
      acuerdo, Wilson 0,83; las anteriores eran de un oráculo sin ese arreglo. Medición de Nasca, Ica y Chincha por la
      web en curso; hasta que la concordancia pase, su prueba real tiene la excepción de la 102:RF-57.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): en el espacio de los sistemas (f6b40a93…) la
      web sigue midiendo variantes (`medidas_por_variante.jsonl`, 09-12), pero no hay `concordancia_congelada.json` ni
      medida de los segundos por alimentador. Falta.
      Relectura (09-12, sin correr nada): los segundos sí están medidos, fuera de DIgSILENT, en Pisco (21 alimentadores,
      `segundos_por_alimentador.log` del 06-12 en los registros de la puerta de la subred: máximo 0,90 s por alimentador
      con la red entera y 0,11 s con la subred, todos por debajo de 60 s). La concordancia no: en
      `variantes_medidas.jsonl` (466 filas) las filas nuevas de Pisco dan 88,4 % (153 de 173, ninguna factible para los
      dos), las de Nasca 19,0 % (24 de 126, 102 falsos factibles) y el conjunto 63,1 % (294 de 466).
      Falta (09-12): la concordancia de RF-18 en las filas nuevas de un sistema con ramas de una y dos fases, tras el
      arreglo de bancos con sección o terna; lo daría un «Con proyecto» de Nasca o Pisco por la web.

- [x] T14. La puerta de corriente imposible sin acopladores. (RF-31)
      Hecho cuando: `pytest -q tests/test_adversarial_081.py -k 082_rf31` en verde, con su rojo por aserción, y
      `tests/test_adversarial_081.py` entero en verde.
      Hecho el 2026-12-06: rojo por aserción en <repositorio>/datos/registros/puertas/puertas_0512/vinculos/rojo.log y verde en
      <repositorio>/datos/registros/puertas/puertas_0512/vinculos/verde.log, con las pruebas de sus ficheros enteros en verde_ficheros.log.

Ampliación del 2026-12-06 (lo que aprende la PINN, P3 y P4 de la investigación del 06-12). Registros rojo y verde en `<repositorio>/datos/registros/puertas/puertas_0512/pinn/`.

- [x] T15. La física de entrenamiento de la PINN con el shunt entero, igual que la de su puerta. (RF-32)
      Hecho cuando: `pytest -q tests/test_pinn_fisica_y_fronteras.py -k parte_activa` en verde, con su rojo por
      aserción (<repositorio>/datos/registros/puertas/puertas_0512/pinn/rojo_p1.log: 1,2e-09 frente a 4,2e-04).
- [x] T16. Entrenamiento por minilotes, objetivo normalizado guardado en el modelo y peso de la física adaptativo (Wang,
      Teng y Perdikaris, 2021), con los modelos anteriores como estaban; los ajustes de la GPU grande, con opciones que
      `tools/digital_twin_entrenar.py` admite. (RF-33, RF-34, RF-35, RF-36, RF-37, RF-38)
      Hecho cuando: `pytest tests/test_pinn_entrenamiento_lotes.py tests/test_cuaderno_colab_coherencia.py` pasa.
- [x] T17. Arquitectura `csg2` con los rasgos eléctricos del grafo y de las fichas (las del perfil y, de respaldo, la
      NTP 370.400), «sin dato» donde no los hay, las fichas guardadas en el modelo, los atributos del tipo en el grafo y los
      modelos `csg` anteriores abiertos y prediciendo igual. (RF-39, RF-40, RF-41, RF-42, RF-43, RF-44, RF-45, RF-46)
      Hecho cuando: `pytest tests/test_pinn_rasgos_csg2.py tests/test_digital_twin_snapshot_pf.py` pasa.
- [ ] T18. [Colab] Candidato `csg2` con los ajustes de la GPU grande, examinado en la puerta local sobre la misma prueba
      de otra red. (RF-33, RF-34, RF-36, RF-39, RF-40)
      Hecho cuando: el candidato pasa las puertas de siempre (045, 071, 044 por familia y 081:RF-96) y mejora al modelo en
      uso en la prueba; si no, su diagnóstico queda en esta tarea con la corrida, sin bajar ninguna puerta.

Ampliación del 2026-12-06 (el control Volt/VAR en el gemelo, P6 de la investigación del 06-12). Registros rojo y verde en
`<repositorio>/datos/registros/puertas/puertas_0512/pinn_tomas/`. T19 a T21 y T23 y T24 son de las otras ampliaciones del mismo día.

- [x] T22. La lectura deja la toma efectiva de transformadores y reguladores y el escalón efectivo de los bancos; el
      regulador es rama con su relación efectiva; la física calcula con la efectiva y desbloquea esos episodios; grafo de
      la versión 4 con los de la 3 leídos y entrenados igual. (RF-80, RF-81, RF-82, RF-83, RF-84, RF-85, RF-86, RF-87)
      Hecho cuando: `pytest tests/test_gemelo_volt_var.py tests/test_gemelo_contratos_v2.py tests/test_digital_twin_snapshot_pf.py`
      pasa con `CSG_RED_SISTEMA`, con su rojo por aserción (8 fallidas en <repositorio>/datos/registros/puertas/puertas_0512/pinn_tomas/rojo.log).
- [ ] T25. [DIgSILENT] Episodios reales con tomas automáticas, bancos conmutables y un regulador, capturados por la web
      con `iopt_at` e `iopt_asht`. (RF-80, RF-81, RF-82, RF-84)
      Hecho cuando: en un alimentador con regulador, la lectura trae `posicion_efectiva` y `escalon_efectivo` leídos del
      flujo (se confirman los nombres `c:nntap`, `c:nntap1` y `c:ncapa`, o se corrigen en `tools/digital_twin_snapshot_pf.py`
      con la sonda), el episodio enseña y la física del gemelo da la tensión aguas abajo del regulador con un error medio
      no mayor que el de la versión 3 en las barras sin regulador, con su evidencia.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente: ninguna captura del
      gemelo trae `posicion_efectiva` ni `escalon_efectivo` (`output/web/_digital_twin` vacío; el grafo del sistema real
      es del 01-12). Falta.

Ampliación del 2026-12-06 (la PINN por alimentador, P8 de la investigación del 06-12). Registros rojo y verde en
`<repositorio>/datos/registros/puertas/puertas_0512/pinn_subred/`.

- [x] T20. La PINN aprende por alimentador: el corte en la barra de su SET con la tensión de DIgSILENT, cada alimentador
      su familia, el reparto por episodio antes de cortar, la red entera predicha por sus subredes, los modelos anteriores
      por sistema, la opción en los ajustes de la H100 y el contraste en una red real. (RF-56, RF-57, RF-58, RF-59, RF-60,
      RF-61, RF-62, RF-63, RF-64)
      Hecho cuando: `pytest -rs tests/test_pinn_subred.py` pasa sin omitidas con `CSG_RED_SISTEMA`, con su rojo por
      aserción.
      Hecho el 2026-12-06: rojo por aserción (13 fallidas: «falta el módulo digital_twin.subred») en
      <repositorio>/datos/registros/puertas/puertas_0512/pinn_subred/rojo.log; verde en <repositorio>/datos/registros/puertas/puertas_0512/pinn_subred/verde.log.

Ampliación del 2026-12-06 (más familias reales para la PINN, P2). Registros rojo y verde en `<repositorio>/datos/registros/puertas/puertas_0512/pinn_familias/`.

- [x] T23. Matriz de familias del gemelo (`adaptadores/digital_twin/matriz_familias.py`): demanda del hipercubo sobre cada
      estado, N-1 solo en acopladores e interruptores de cubículo (los lista la copia de `tools/escenarios_pf.py`), obras de
      la escalera construidas con `obras_pf.aplicar` en su propia copia, familia con la huella de la variante y la versión
      del reparto sin cambiar la del caso base, y preselección con el oráculo en uso o el flujo por fases en lote; la web la
      usa en el aprendizaje activo. (RF-90, RF-91, RF-92, RF-93, RF-94, RF-95, RF-96, RF-97, RF-98)
      Hecho cuando: `pytest -rs tests/test_pinn_familias_matriz.py tests/test_digital_twin_escenarios.py` en verde y sin
      omitidas con `CSG_RED_SISTEMA`, con su rojo por aserción.
      Hecho el 2026-12-06: rojo en <repositorio>/datos/registros/puertas/puertas_0512/pinn_familias/rojo.log (10 fallidas por aserción) y verde en
      <repositorio>/datos/registros/puertas/puertas_0512/pinn_familias/verde.log. Sobre el grafo de la red real de `CSG_RED_SISTEMA` (VNR-GIS, 4 583
      barras), solo contando: 22 familias (la intacta y 21 acopladores cerrados) y 176 escenarios con 8 puntos de demanda,
      las 22 con carga con tensión. Los seccionadores de cubículo no van en ese grafo (spec 021): los lista la copia en
      DIgSILENT y suman sus familias, igual que las obras de la escalera de cada alimentador.
- [ ] T26. [DIgSILENT] La matriz de familias corrida por la web («Gemelo: aprender», `gemelo_aprender`) sobre al menos 5
      redes importadas, con sus episodios capturados en el búfer. (RF-90, RF-91, RF-92, RF-97)
      Hecho cuando: el búfer tiene más de 150 familias de al menos 5 redes, con 18 o más en validación (g ≥ 9 de
      calibración), cada episodio con el resultado de DIgSILENT, y la puerta conforme publica su cobertura sin cambiar el
      umbral; si no se llega, el recuento por red y por clase queda en esta tarea.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente de «Gemelo: aprender»
      sobre 5 redes. Falta.

Ampliación del 2026-12-06 (cómo se examina la PINN, P10 y P5 de la investigación del 06-12). Registros rojo y verde en
`<repositorio>/datos/registros/puertas/puertas_0512/pinn_examen/`.

- [x] T19. Examen por familia con la cola (percentil 95 y máximo de |ΔV|), la tensión mínima y la cargabilidad con dato, el
      percentil 95 comparado con la física y el modelo en uso en cada familia, y el intervalo conforme por familias, publicable
      solo con g ≥ 9; los dos esquemas en la versión 2 y los de la 1 leídos como estaban. (RF-47, RF-48, RF-49, RF-50,
      RF-51, RF-52, RF-53, RF-54, RF-55)
      Hecho cuando: `pytest tests/test_pinn_examen_familias.py tests/test_calibracion_independiente.py` pasa, con su rojo
      por aserción (<repositorio>/datos/registros/puertas/puertas_0512/pinn_examen/rojo.log: 12 fallidas con los esqueletos de la interfaz) y el
      verde con las variables reales en <repositorio>/datos/registros/puertas/puertas_0512/pinn_examen/verde.log.

Ampliación del 2026-12-06 (la PINN por fases, P7 de la investigación del 06-12). Registros rojo y verde en
`<repositorio>/datos/registros/puertas/puertas_0512/pinn_fases/`.

- [x] T21. Arquitectura `csg3f` aparte (`adaptadores/digital_twin/pinn_fases.py`): base de `flujo_fases.resolver_red`, tres
      tensiones por barra con la máscara de sus fases, datos y balance por fase con la secuencia cero, la mínima de sus
      fases en las puertas, los episodios desequilibrados con letras y tensión de cada fase solo para `csg3f`, la lectura de
      `m:u:A/B/C` en la instantánea y el paquete de Colab que no admite otra arquitectura; `csg` y `csg2` como estaban.
      (RF-69, RF-70, RF-71, RF-72, RF-73, RF-74, RF-75, RF-76, RF-77, RF-78, RF-79)
      Hecho cuando: `pytest tests/test_pinn_fases_csg3f.py` en verde, con su rojo por aserción
      (<repositorio>/datos/registros/puertas/puertas_0512/pinn_fases/rojo.log) y el verde con las pruebas del gemelo, de Colab, del inventario y de
      la trazabilidad, y la muestra desequilibrada de la red real con su base por fases
      (<repositorio>/datos/registros/puertas/puertas_0512/pinn_fases/verde.log).
- [ ] T24. [Colab] Candidato `csg3f` con su propio paquete (`tools/digital_twin_entrenar.py --preparar-colab --arquitectura
      csg3f`), examinado en la puerta local con la mínima de sus fases. (RF-69 a RF-78)
      Hecho cuando: hay episodios desequilibrados con `m:u:A/B/C` leídos en DIgSILENT (comprobar allí que la fase local k
      de un terminal de una o dos fases es la k-ésima letra de su barra), el cuaderno tiene su familia o variante `csg3f`
      (los ajustes de la GPU grande fijan `csg2`, y el paquete por fases rechaza otra arquitectura, RF-78) y el candidato
      pasa las puertas de siempre (045, 071, 044 por familia y 081:RF-96); si no, su diagnóstico queda aquí sin bajar
      ninguna puerta.

Ampliación del 2026-12-06: OpenDSS también resuelve por fases (orden del usuario: «los motores de código abierto no
están operativos y se supone que ellos también calculan»). Registros en
`<repositorio>/datos/registros/puertas/puertas_0612/norma/motores/`.

- [x] T27. `dss_fases` y `dss_fases_lote` en `flujo_fases.py`, con la misma entrada y la misma `Solucion` que `pgm_fases`:
      cada rama solo con sus fases (`DatosFases.ramas`) y la matriz de fases de Kersting, cargas fase-tierra con su
      modelo por el exponente, lo que va a tierra como estrella más triángulo, un contexto por hilo y el lote que cambia
      kW y kvar sin rearmar el circuito. (RF-99, RF-100)
      Hecho cuando: `pytest tests/test_oraculo_fases_dss.py` en verde (OpenDSS frente a su propia solución y a
      power-grid-model en 1e-6 en una red trifásica, la vuelta de una rama de una fase con el doble de impedancia, y el
      lote igual a los flujos sueltos), con su rojo por aserción (rojo.log: 16 fallidas) y el verde (verde.log).
- [x] T28. `motor_por_fases`, `resolver_red` y `resolver_red_lote` con `motor` (pedido, `CSG_MOTOR_FLUJO` o
      `escalera.motor_oraculo`), el paso al otro motor y al Z-bus con su aviso, `auto`, y `Solucion.motor` y
      `Medida.motor`; el oráculo de obras y la escalera de la web lo llevan. (RF-101, RF-102, RF-103, RF-105)
      Hecho cuando: `pytest tests/test_oraculo_fases_dss.py tests/test_seleccion_por_oraculo.py` y las vecinas del
      oráculo en verde (vecinas.log).
- [x] T29. `tools/comparar_motores_fases.py` y la medición en redes reales. (RF-104, RF-105)
      Hecho cuando: el informe queda fuera de git (pisco_lectura_0612.json, nasca_lectura_0612.json y
      pisco_grafo_sistema_0612.json, con sus registros). Resultado del 2026-12-06, misma demanda del oráculo y tres
      repeticiones de cada medida:
      - Pisco, lectura del gemelo del 2026-12-04 («Con proyecto», 19 alimentadores, 5233 barras, 810 ramas de una o
        dos fases): power-grid-model 0,057 s por flujo y 0,045 s por escenario en el lote de 8;
        OpenDSS 0,664 s y 0,152 s; los dos convergen en los 8. OpenDSS − power-grid-model en 11 183
        fases de media tensión: máxima 0,0124 p.u., media 0,00019 p.u. Frente a las tensiones por fase de DIgSILENT
        en 11 104 fases: power-grid-model máxima 0,0346 y media 0,00322 p.u.; OpenDSS máxima 0,0347 y media 0,00306
        p.u. La misma rama sobre el 100 % con los dos, ninguna solo con uno; pérdidas 4175 y 4167 kW.
      - Nasca, lectura del 2026-12-01 (1255 ramas de una o dos fases): power-grid-model 0,043 s por flujo y 0,040 s por
        escenario; OpenDSS 0,507 s y 0,134 s; los dos convergen en 6 de los 8 escenarios del lote. Diferencia máxima
        0,0042 p.u., media 0,00025 p.u.; frente a DIgSILENT, media 0,00334 (power-grid-model) y 0,00322 p.u.
        (OpenDSS). Las mismas 41 ramas sobre el 100 % con los dos.
      - El grafo de `CSG_RED_SISTEMA` (Pisco, 2026-12-01) no trae las letras de sus 1057 ramas de menos de tres fases:
        la herramienta lo dice y no lo resuelve por fases.
      Decisión (RF-105): OpenDSS da la misma respuesta (un 5 % menos de desviación media frente a DIgSILENT, la misma
      máxima y las mismas ramas sobrecargadas), pero es de 3 a 4 veces más lento por escenario y 12 por flujo suelto: el
      motor por defecto sigue siendo power-grid-model; OpenDSS se elige en el perfil o con `CSG_MOTOR_FLUJO`.
- [ ] T30. [DIgSILENT] Repetir la medición con una lectura del gemelo de Pisco hecha después de esta ampliación y con
      el oráculo de la escalera en `motor_oraculo: dss`, en el proyecto vinculado de Pisco por la escalera de la web (sin
      copias, orden del 11-12; la escalera borra sus variantes al medir), y comparar los veredictos de
      «factible» de las variantes con los de DIgSILENT (087:RF-17). (RF-104, RF-105)
      Hecho cuando: el informe queda fuera de git y dice, por motor, cuántas variantes coinciden con DIgSILENT; si
      OpenDSS acierta más, RF-105 se revisa.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente con `motor_oraculo:
      dss`. Falta. Texto corregido el 2026-12-21: sin la copia que pedía antes.

Ampliación del 2026-12-09: la PINN equilibrada y la por fases, cada una en su ranura.

- [x] T31. Ranuras «pinn» y «pinn_fases» en `oraculo.py` (`ranura_de`, `cargar(..., ranura=)`, `cargar_para`,
      `promover`, `retirar_a_fisica` y `volver_al_anterior` por ranura, `promovido_fases.json` con su historial, la
      decisión en el registro de su ranura y la lectura del puntero común de antes con su escritura en la primera
      promoción o retirada); el oráculo de «Con proyecto», el agente en sombra y el arranque de la calibración piden la
      de su red; la web cuenta cada una en los criterios de reentreno. (RF-106 a RF-109)
      Hecho cuando: `pytest tests/test_pinn_ranuras.py` en verde, con las vecinas del gemelo, el registro, los criterios
      y el aprendizaje continuo.

Ampliación del 2026-12-09 (b): concordancia con DIgSILENT (RF-18) por debajo de 0,95.

- [x] T32. La mitad de un tramo partido por la conexión de una carga nueva se juzga con la ficha de su tramo y no se
      refuerza (`Oraculo._mitades_partidas`, `MITAD_PARTIDA` de `obras_pf`); lo que el oráculo no puede aplicar (rama o
      tramo fuera del grafo, sección sin datos, aviso del transformador) no cumple y lo dice (`no_modelado`, clase
      «no_modelada»); cada medida de la web guarda lo que midió DIgSILENT (máxima, carga, tensiones, fracción), la
      versión del oráculo (`VERSION_ORACULO`) y la fecha, `obras_pf.py` mide también la tensión máxima de media, la
      concordancia se da por versión, y las filas sin sorteo de una corrida cancelada no se guardan. (RF-110 a RF-113)
      Hecho cuando: `pytest tests/test_oraculo_concordancia_082.py` en verde tras verlo en rojo con el código de antes
      (4 fallidas por RF-110 a RF-112 y 1 por RF-113), con las vecinas del oráculo y de la escalera.
      Evidencia (09-12): la reevaluación fuera de git de las variantes que DIgSILENT midió en NA203, con el grafo de su
      corrida, pasa de 34/136 coincidencias a 136/136: las 102 «factibles» del oráculo que DIgSILENT rechazó eran la
      mitad `(1)` del tramo partido, que pasaba al 190 % sin refuerzo. Las 466 filas guardadas siguen en 0,604: no se
      cambian ni se quitan (151 son de la etiqueta de antes, «elegida»; 3 de una corrida cancelada).
- [x] T33. [DIgSILENT] Volver a medir la escalera con la versión vigente del oráculo (`2026-12-09.5` desde T38) y leer
      la concordancia de esa versión (`por_version`). (RF-18, RF-112, RF-118)
      Hecho cuando: con `CSG_CONCORDANCIA_OBRAS`, la versión nueva tiene al menos 200 filas y su cota inferior de Wilson
      llega a 0,95; si no, cada desacuerdo queda clasificado con lo que guardó DIgSILENT.
      Cerrada (21-12) por su rama «si no», con `C:/Users/…/AppData/Local/ConverterSmartGrid/variantes_medidas.jsonl`: la
      versión 2026-12-09.5 tiene 244 filas y Wilson 0,683. Sus 62 falsos factibles, por lo que guardó DIgSILENT
      (`motivo_digsilent`): sorteos 38, tensión de la carga nueva 11, cargabilidad 6, otro 6, tensión fuera 3 y tensión que
      sube más 1. Su único falso infactible (CHI201 de Pisco, 12-12, l. 653 a 655): el oráculo dio «tension_fuera» por su
      `v_min` 0,911 p.u., que es de una barra que no se juzga; en las juzgadas da 0,958 y DIgSILENT 0,954 (el modo de las
      barras de otro alimentador, T35 y RF-116). Detalle en `D:/converter/auditoria_pf_2112/concordancia.txt`.
- [x] T34. [DIgSILENT] `obras_pf.py` aplica la obra en la red con las cargas apartadas y lleva `X(1)` a `X`: la mitad
      partida nunca recibe la obra, y en NA203 ninguna de las 147 variantes llegó a la máxima. Decidir si la obra del
      tramo se aplica también a su mitad (y el oráculo la refuerza con ella) o si la escalera la propone aparte. (RF-110)
      Hecho cuando: una variante de NA203 con la mitad reforzada llega a la máxima en DIgSILENT y el oráculo dice lo
      mismo.
      Decisión (09-12, del integrador): la obra se aplica también a la mitad, que es el mismo tramo físico partido por la
      carga (RF-114); el código va en T36 y aquí queda la comprobación en DIgSILENT.
      Cerrada (21-12): `variantes_medidas.jsonl` l. 537 a 542, NA203 con el oráculo 2026-12-09.5 (desde T36 la obra
      del tramo va también a su mitad, RF-114): «oraculo_cumple» 1,0 y DIgSILENT «maxima» true, cargabilidad máxima
      59,2 %, u_min de media 0,9724 y sorteos 1,0, con 28,3 km de sección y 43,4 km de terna.
- [ ] T35. Clasificar los desacuerdos que quedan en la reevaluación (PA217, AL209, LL202, CHI201, IN111 a IN113,
      IC107, CA101, CHN102, NA205): DIgSILENT da «?» en la tensión de la carga nueva o deja barras aisladas (AL209, PA217)
      y el oráculo no; el oráculo da «sale de los límites» en barras de otro alimentador del sistema. La reevaluación
      fuera de git no reproduce aún las correcciones físicas ni las cargas que no caben (087:RF-76, RF-89, RF-90), así
      que estos desacuerdos se confirman con las filas de T33. (RF-18, RF-111)
      Hecho cuando: cada modo tiene su causa con evidencia y, si es del oráculo, su prueba en rojo y en verde.
      Avance (09-12, fuera de git, con el grafo, el plan y lo que guardó DIgSILENT en cada corrida, solo las filas que la
      web cuenta: sin las no aplicadas, las cumplidoras sin sortear, las que el oráculo no modela ni las tandas sin
      oráculo): 935 filas de 9 corridas, 861 iguales con el oráculo `2026-12-09.1` (Wilson 0,902) y 864 con el de T36 sin
      RF-114 (Wilson 0,905; RF-114 cambia también DIgSILENT y solo T33 lo mide). Del oráculo y corregidas en T36: el
      regulador de NA205 escalado en el lado de la fuente (RF-115; NA205 pasa de 24/27 a 27/27), barras de otro
      alimentador en la red unida (RF-116) y barras que crea la carga nueva juzgadas contra «Sin proyecto» (RF-117).
      Del lector del grafo, ya corregido en RF-82 (lector v4 del 06-12): PA217 y AL209 del 04-12 con la isla sin
      ElmVoltreg («queda a ? p.u.», 7 filas). De DIgSILENT o de su corrida: las 377 barras aisladas del 03-12 (las mismas
      en AL209, CHI201, PA217 y SI213 con obras que no las tocan, 19 filas), 16 aisladas al construir un regulador en
      PA217 (04-12, 2), y filas sin motivo ni medida de la herramienta de noviembre (5). Quedan del oráculo, sin corregir:
      diferencias de magnitud junto al límite (LL202 0,93-0,95 p.u., CHI201 7923 a 0,948 frente a 0,965, IC107 al 104 %
      frente al 92 %, el regulador de CHI201 en 8172, PA217 de 03-12 con 0,935 frente a 0,975; unas 38 filas): el flujo
      por fases y la aproximación del regulador (082:RF-12, T12). Falta.

Ampliación del 2026-12-09 (c): las causas del oráculo que deja T35 y la decisión de T34.

- [x] T36. La obra de un tramo partido va también a su mitad: `obras_pf.py` la graba en «X(n)» con la variación de la
      carga que la creó y el oráculo refuerza las dos mitades; el regulador del oráculo regula el lado sin fuente; el
      oráculo juzga solo lo que mide DIgSILENT si tiene las barras de cada alimentador (`barras_alimentador`), que la web
      le pasa; las barras y los tramos que crea una carga nueva no se juzgan contra «Sin proyecto»; `VERSION_ORACULO` sube
      a `2026-12-09.2`. (RF-114 a RF-117)
      Hecho cuando: `pytest tests/test_oraculo_concordancia_082.py` en verde tras verlo en rojo con el código de antes,
      con las vecinas del oráculo, de la escalera y de `obras_pf.py`.
      Evidencia (09-12): rojo con el código de antes (6 fallidas por RF-114 a RF-116, y las de RF-117); verde con las
      vecinas, 950 pasadas; la única fallida es la de RF-18 con las filas guardadas, que decide T33.
- [x] T37. La comprobación de RF-18 decide con la versión vigente del oráculo (`concordancia_oraculo.juicio_vigente`):
      200 filas como mínimo y Wilson de 0,95 o más; las versiones anteriores se informan sin decidir y, con menos filas,
      falla y dice cuántas faltan. (RF-118)
      Hecho cuando: `pytest tests/test_concordancia_oraculo.py` con la prueba nueva en rojo y luego en verde, y la de
      RF-18 diciendo cuántas filas le faltan a la versión vigente.
      Evidencia (09-12): rojo, 2 fallidas (sin `juicio_vigente`); verde, 3 pasadas, y la de RF-18 falla con «la versión
      2026-12-09.2 del oráculo tiene 0 filas medidas en DIgSILENT: faltan 200 filas para las 200» (las 396 guardadas son
      «sin versión», 0,604, Wilson 0,555). La cierra T33.
- [x] T38. Las causas de los falsos factibles de NA203 medidos con el oráculo `2026-12-09.2` (3 de 59 iguales): ternas
      apiladas sobre el mismo tramo, la barra propia de la carga nueva, el regulador sin tomas, la susceptancia y el
      conductor de las ternas sin `cambia_tipo`; `VERSION_ORACULO` pasa a `2026-12-09.3`, `.4` y `.5`. (RF-119 a RF-123)
      Hecho cuando: cada causa con su prueba en rojo y en verde en `tests/test_oraculo_concordancia_082.py`, con las
      vecinas del oráculo y de la escalera.
      Evidencia (09-12): rojo y verde de RF-119, RF-120, RF-121 y RF-122/123; 255 pasadas con las vecinas (oráculo,
      ubicación, selección, concordancia, fases y escalera). Reevaluación de las 71 variantes de NA203 que midió
      DIgSILENT el 09-12: 21 iguales con `.3`, 48 con `.4` y `.5` (23 falsos factibles, 0 infactibles). Lo que queda: con
      R y X iguales a las del ElmLne releído en los 51 tramos de la obra aplicada, el oráculo da 0,0006 a 0,0023 p.u. más
      en todo el alimentador y unos 20 kW menos de pérdidas; los 23 quedan entre 0,9500 y 0,9517 frente a 0,944 a
      0,9493. La causa sigue abierta en T33.
- [x] T39. La clase de cada medida de DIgSILENT en la concordancia: «no aplicada» y «carga nueva sin tensión» como
      etiquetas negativas, y el error al crear la obra fuera. (RF-124)
      Hecho cuando: `pytest -q tests/test_lecciones_ia_1212.py -k rf124` en verde, con su rojo en la base sin el cambio.
      Pendiente (2026-12-12): el cambio toca `concordancia_oraculo.py`, y la puerta corre entonces la concordancia
      real (082:RF-18), que no pasa: 150 filas de la versión 2026-12-09.5, 65 % de acuerdo y Wilson 0,57. Entra con ella.
      Código del 2026-12-12 (subagente de IA, `wt_1212_ia`, sin commit): `concordancia_oraculo.fila` con la `medida` y su
      `clase`, y `concordancia` con `por_clase`; el dataset de la escalera (114:RF-156) lleva la misma etiqueta. Falta
      que la escalera escriba las filas con el veredicto del oráculo y la medida juntos (`variantes_medidas.jsonl`, que
      el 12-12 no existía en ningún espacio): lo cierra la T33 con DIgSILENT.
      Hecho (2026-12-19): las que no juzgan la obra van a `variantes_sin_juicio.jsonl` con su clase (087:RF-63: el modelo
      de obras y los agentes no las aprenden) y la concordancia las cuenta; la que no se pudo crear no entra. 2 passed.

Ampliación del 2026-12-13: los sorteos del oráculo, como los de DIgSILENT.

- [x] T40. El oráculo escala cada carga por el factor de su alimentador en cada sorteo (solo el evaluado y los de sus
      obras; las demás en su máxima) y no escala las centrales; la barra de baja de una carga nueva se juzga con la de
      media de su SED (042:RF-191); la fracción sigue la regla de dos etapas y dice los sorteos usados y los que fallan;
      `VERSION_ORACULO` pasa a `2026-12-13.1`. (RF-125, RF-126, RF-127)
      Hecho cuando: `pytest -q tests/test_oraculo_sorteos_como_digsilent.py` pasa, con las de
      `tests/test_optimizacion_oraculo.py`, `tests/test_oraculo_precision_087.py` y `tests/test_inventario.py`.
      Hecho el 2026-12-13: en verde (6 pasadas; las 6 en rojo con el código de antes). Causa, de
      `variantes_medidas.jsonl`: de los 64 falsos factibles de la versión 2026-12-09.5, 39 por sorteos (35 de NA205,
      con los fallos de DIgSILENT en factores propios de -0,09 a -0,19 y sus cargas nuevas a 1,050-1,054 p.u.). Falta
      que la web pase al oráculo los sorteos de DIgSILENT con el factor de cada alimentador (`services.py`, hoy la media
      de los de la cadena de Markov): sin eso el oráculo sigue recibiendo un número por sorteo. Hecho el mismo día en
      `_preparar_oraculo` (los `factores` de `comun['sorteos']`).
- [x] T41. El oráculo juzga con el criterio del plan de DIgSILENT (la parada bayesiana y `objetivo_absoluto`, que la
      web le pasa por `_preparar_oraculo` y `_seleccion_por_oraculo`), y `variantes_medidas.jsonl` guarda `cumple` con
      el criterio de hoy, `factible` y `definitiva` aparte y el primer motivo de cada lado con su valor;
      `VERSION_ORACULO` pasa a `2026-12-13.2`. (RF-128, RF-129, RF-130, RF-131)
      Hecho cuando: `pytest -q tests/test_oraculo_sorteos_como_digsilent.py -k "rf128 or rf129 or rf130"` pasa, con
      las de `tests/test_optimizacion_oraculo.py`, `tests/test_oraculo_concordancia_082.py` y `tests/test_inventario.py`.
      Hecho el 2026-12-13: en verde (4 pasadas). Los transformadores de la SET en el criterio del oráculo (042:RF-28 en
      DIgSILENT) quedan fuera: piden identificar la barra de cabecera en el grafo.
- [x] T42. La tensión de la SET de la subred sale de un flujo del sistema compartido por todos sus alimentadores, con la
      misma demanda y las mismas cargas nuevas. (RF-132)
      Hecho cuando: `pytest -q tests/test_oraculo_fases_gemelo.py -k rf132` pasa, con las de
      `tests/test_seleccion_por_oraculo.py` y `tests/test_pinn_subred.py`.
      Hecho el 2026-12-13: en verde; el segundo alimentador de la SET no repite el flujo del sistema y da la misma
      tensión.
- [x] T43. El oráculo juzga lo que cumple en el peor caso de su error y lo marca «dudosa»; el regulador, con su carga; la
      fila medida guarda la duda y la concordancia la cuenta aparte. `VERSION_ORACULO` pasa a `2026-12-15.1`.
      (RF-133, RF-134, RF-135, RF-136)
      Hecho cuando: `pytest -q tests/test_oraculo_dudosa_082.py` pasa, con las de `tests/test_optimizacion_oraculo.py`,
      `tests/test_seleccion_por_oraculo.py` y `tests/test_concordancia_oraculo.py`.
      Hecho (2026-12-19): 105 passed y 1 omitida (la evidencia real, sin su variable) en las cuatro.
- [x] T44. [DIgSILENT] Una escalera por la web con la versión `2026-12-15.1` mide sus variantes y la concordancia de RF-18,
      sin las dudosas, no tiene falsos factibles; se anota la tasa de dudosas. (RF-133 a RF-136)
      Hecho cuando: `concordancia_oraculo.por_version_y_motivo` sobre `variantes_medidas.jsonl` da para `2026-12-15.1`
      cero falsos factibles entre las decididas.
      Cerrada el 2026-12-21 con las versiones que la siguieron, aceptado por el usuario: la `2026-12-15.1` no llegó a
      medirse (0 filas); las que la reemplazaron, con las mismas reglas de RF-133 a RF-136, sí: `2026-12-16.1`, 30 filas,
      0 falsos factibles y 3 falsos infactibles; `2026-12-17.1`, 12 filas, 0 y 0. Tasa de dudosas: 0 en las dos.
- [x] T45. Medir la concordancia sin aplicar obras: `medir_concordancia`, su ruta de la web y `--medir-concordancia` de
      `sistema_web.py`. (RF-137)
      Hecho cuando: `pytest -q tests/test_concordancia_oraculo.py -k rf137` en verde.
- [x] T46. [DIgSILENT] Las 200 variantes del oráculo vigente medidas con `--medir-concordancia 200` y su concordancia
      leída. (RF-137, RF-118)
      Hecho cuando: `tests/test_concordancia_oraculo.py::test_082_rf18_concordancia_con_la_evidencia_real` pasa con
      `CSG_CONCORDANCIA_OBRAS`, o el informe dice en qué falla el oráculo.
      Cerrada (29-12): la versión 2026-12-29.1 tiene 200 variantes sin dudas de 11 alimentadores (164 rechazos y 36
      obras que cumplen), 200 aciertos, Wilson 0,981 y ningún falso factible; 30 dudosas, aparte. Las últimas 29, medidas
      en un proyecto existente, que quedó con las mismas variaciones activas en todos sus casos. La prueba real, en verde.
- [x] T47. El oráculo juzga en el valle solo lo que lleva bancos, con versión nueva, y sus elecciones guardadas caducan con
      ella. (RF-138)
      Hecho cuando: `pytest -q tests/test_valle.py tests/test_concordancia_oraculo.py` en verde.
- [x] T48. Medir para la concordancia no guarda alternativas elegidas. (RF-139)
      Hecho cuando: `pytest -q tests/test_concordancia_oraculo.py -k rf139` en verde.
- [x] T49. Los sorteos del oráculo en lote y la red sin obras medida una vez. (RF-140)
      Hecho cuando: `pytest -q tests/test_sorteos_criterio_118.py -k rf140` en verde.
- [x] T50. La medida de la concordancia sin paradas y en órdenes de 15. (RF-141)
      Hecho cuando: `pytest -q tests/test_concordancia_oraculo.py -k "rf137 or rf141"` en verde.
- [x] T51. Los sorteos del oráculo, juzgados como la máxima. (RF-142)
      Hecho cuando: `pytest -q tests/test_sorteos_criterio_118.py -k rf142` en verde (19-12).
- [x] T52. Las muestras del oráculo, leídas episodio a episodio. (RF-143)
      Hecho cuando: `pytest -q tests/test_pinn_fases_csg3f.py -k rf143` en verde, en rojo sin el cambio.
- [x] T53. Lo que no cabe en la subred, juzgado por el sistema con una sola red. (RF-144)
      Hecho cuando: `pytest -q tests/test_oraculo_fases_gemelo.py -k rf144` en verde, en rojo sin el cambio.
- [x] T54. La carga del regulador, en la medida de DIgSILENT. (RF-145)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py -k rf145` en verde.
- [x] T55. Lo que el oráculo no puede aplicar, dicho y decidido por DIgSILENT. (RF-146)
      Hecho cuando: `pytest -q tests/test_oraculo_fases_gemelo.py -k rf146` en verde.
- [x] T56. Lo ya medido, rejuzgado con el oráculo vigente antes de medir más. (RF-147)
      Hecho cuando: `pytest -q tests/test_rejuicio_oraculo.py tests/test_concordancia_oraculo.py` en verde.
- [x] T57. Las aprobaciones guardadas sin la carga del regulador, medidas otra vez. (RF-148)
      Hecho cuando: `pytest -q tests/test_rejuicio_oraculo.py -k rf148` en verde.
- [x] T58. La red del oráculo, leída siempre con el flujo de su caso. (RF-149)
      Hecho cuando: `pytest -q tests/test_optimizacion_oraculo.py -k rf149` en verde.
- [x] T59. La carga a escala 0, sin demanda en el oráculo ni en los guiones. (RF-150)
      Hecho cuando: `pytest -q tests/test_optimizacion_oraculo.py -k rf150` en verde.
- [x] T60. La corriente de las ramas con toma en los dos motores por fases. (RF-151)
      Hecho cuando: `pytest tests/test_entorno_obras_completo.py -k rf151` pasa.
