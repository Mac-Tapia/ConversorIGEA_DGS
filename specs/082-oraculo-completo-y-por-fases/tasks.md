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
- [ ] T13. [DIgSILENT] Selección de obras de un sistema con ramas de una y dos fases por la web, con la concordancia y los
      segundos por alimentador medidos. (RF-30)
      Hecho cuando: la concordancia de RF-18 se cumple con las variantes medidas y cada alimentador tarda menos de 60 s en
      el oráculo, con su evidencia.
