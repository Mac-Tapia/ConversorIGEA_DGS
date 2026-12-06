# Tareas — Spec 057

- [x] T1. Detección de la demanda de relleno o fuera de escala y su corrección por kVA. (RF-2, RF-3)
      Hecho cuando: las pruebas que citan 057:RF-2 y 057:RF-3 pasan.
- [x] T2. El oráculo busca el factor y `aplicar_reglas` lo aplica e informa. (RF-1, RF-4)
      Hecho cuando: las pruebas que citan 057:RF-1 y 057:RF-4 pasan y el DGS es el mismo con
      `workers=1` y `workers>1`.
- [x] T3. La importación deja fuera lo que el oráculo no logra converger. (RF-5, RF-6)
      Hecho cuando: las pruebas que citan 057:RF-5 y 057:RF-6 pasan.
- [x] T4. [DIgSILENT] NJA292 de Empresa B por la web con el «Caso base» convergido. (Todos)
      Hecho cuando: se cumple su criterio de finalización.
      Hecho el 2026-11-01: NJA292 por la web; el oráculo corrigió la demanda de relleno (33 111 →
      6 921 kW) y el «Caso base» quedó VERIFICADO con su flujo; también 0205.
- [x] T5. Los flujos del oráculo sin avisos numéricos de pandapower. (RF-7)
      Hecho cuando: `pytest -q tests/test_oraculo_corrige.py -k rf7` en verde con su rojo por aserción en la base, y la
      conversión real de IC107 sin esos avisos en su registro y con la misma corrección.
      Hecho el 2026-12-01: rojo por aserción en la base con los TXT reales (matriz singular y divisiones inválidas) en
      D:/csg/PM_IMPL/057_rf7_rojo.log; verde las 578 del oráculo y el PIT. El registro de la web al convertir el sistema
      Ica pasó de 45 avisos (D:/csg/PM_IMPL/web_rf94.log) a 0 (D:/csg/PM_IMPL/web_rf94b.log), con la misma corrección.
- [x] T6. Sin memoria no es «no converge»: el error se propaga y el factor no cambia. (RF-8)
      Hecho cuando: `pytest -q tests/test_oraculo_corrige.py -k rf8` en verde con su rojo por aserción en la base.
      Hecho el 2026-12-05: rojo con el oráculo de la base («DID NOT RAISE MemoryError»,
      D:/csg/multiempresa_runtime/rojo_057_rf8_b.log); verde las 11 de tests/test_oraculo_corrige.py.
