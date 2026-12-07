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
- [ ] T11. Un alimentador, una subred con la fuente equivalente de su SET, evaluada por lotes, en menos de 60 s con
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
- [ ] T12. PIT, VAD, PIDE y estudios: el gemelo por el mismo punto de flujo, y las lecturas de DIgSILENT con la suma de las
      fases y la tensión mínima por fase. (RF-28, RF-29)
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
- [ ] T13. [DIgSILENT] Selección de obras de un sistema con ramas de una y dos fases por la web, con la concordancia y los
      segundos por alimentador medidos. (RF-30)
      Hecho cuando: la concordancia de RF-18 se cumple con las variantes medidas y cada alimentador tarda menos de 60 s en
      el oráculo, con su evidencia.
      Avance del 2026-12-06: 19 variantes medidas desde el arreglo del oráculo (087:RF-74, Pisco), todas de
      acuerdo, Wilson 0,83; las anteriores eran de un oráculo sin ese arreglo. Medición de Nasca, Ica y Chincha por la
      web en curso; hasta que la concordancia pase, su prueba real tiene la excepción de la 102:RF-57.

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
      el oráculo de la escalera en `motor_oraculo: dss`, sobre una **copia** del proyecto, y comparar los veredictos de
      «factible» de las variantes con los de DIgSILENT (087:RF-17). (RF-104, RF-105)
      Hecho cuando: el informe queda fuera de git y dice, por motor, cuántas variantes coinciden con DIgSILENT; si
      OpenDSS acierta más, RF-105 se revisa.
