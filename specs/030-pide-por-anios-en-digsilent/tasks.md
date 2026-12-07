# Tareas — Spec 030

Estado: pedida por el usuario el 2026-10-28.

Plan: en `tools/pide_pf.py`, con `casos_por_anio` (la web lo pide siempre), por cada año: la carpeta
«PIDE/Año NN» en casos y en escenarios; los casos «Sin proyecto», «Cargas nuevas» y «Con proyecto»
que existan, copiados con `AddCopy` y marcados `pide_NN_<rol>`; su escenario, copia del del caso de
origen, activo, con el `scale0` de cada carga por el factor de su alimentador; el diagnóstico en el
«Sin proyecto» del año. Lo anterior del mismo nombre se borra antes (renovar).

- [x] T1. Casos y escenarios por año en `pide_pf.py` y en el plan de la web. (RF-1 a RF-8)
      Hecho cuando: prueba con `fake_pf` en verde (carpetas, tres casos, escenarios con la
      demanda del año, renovación sin duplicar, casos del proyecto intactos).
- [x] T2. PIDE de Chincha en DIgSILENT con sus carpetas por año.
      Hecho cuando: el proyecto tiene «PIDE/Año 00…20» con sus casos y escenarios.
      Hecho el 2026-10-28 en DIgSILENT (mismo PIDE de Chincha, a las 11:56, tras T1): «PIDE/Año 00»
      a «PIDE/Año 20» con su «Sin proyecto» y su escenario cada uno; el proyecto no tenía «Cargas
      nuevas» ni «Con proyecto». Cerrada el 2026-10-29 con esa evidencia.
- [x] T3. Cargas nuevas constantes, con su año de ingreso o fraccionadas por años: columnas del
      libro, plan de la web y potencia acumulada por año en los escenarios del PIDE. (RF-9 a RF-15)
      Hecho cuando: pruebas en verde (lectura de la columna, carga nueva sin escalar, fuera de
      servicio antes de su año y en servicio desde él).
- [ ] T4. Todos los casos en cada año del corto plazo, en sus carpetas, con su escenario y sus variaciones. (RF-16 a RF-20)
      Hecho cuando: pruebas en verde del plan por año (años 0 a 4, cargas por la fracción de cada año, obras fechadas
      desde su año) y, en DIgSILENT, Pisco con sus carpetas «Año 00» a «Año 04».
      Código y pruebas (2026-12-05, rama `feat/030-casos-por-anio-corto-plazo`): el plan por año en
      `aplicacion/pide_corto_plazo.py`; `tools/pide_pf.py` lo aplica con `corto_plazo` (mismas carpetas que el largo
      plazo, renovadas) y diagnostica los tres casos de cada año; la web lo lanza sola al terminar «Con proyecto»
      (`services.pide_corto_plazo_por_anios`). `tests/test_pide_corto_plazo.py`: 9 pruebas, rojo por aserción con el
      código anterior (4 fallidas: `assert 2 == 0` del guion sin `corto_plazo` y `assert [] == ['pide_pf.py']` de la
      web) y en verde con el nuevo; con `tests/test_pide_pf.py`, 19 passed. Falta la parte de DIgSILENT: Pisco con
      «Año 00» a «Año 04» por `tools/sistema_web.py --con-proyecto`.
- [x] T5. Recalibrar por año desde la web: la proyección por año, generarla y el trabajo `recalibrar_anios` con los años,
      casos y alimentadores pedidos, las fijas con su proyección y los `informes` por año y caso. (RF-21 a RF-27)
      Hecho cuando: `pytest -q tests/test_recalibrar_por_anio.py` en verde con su rojo, `tests/test_pide_corto_plazo.py` y
      `tests/test_pide_pf.py` sin regresiones, y las pruebas de la pantalla (086 T124, T125) en verde contra estas rutas.
- [x] T6. Los años del corto plazo con el mismo factor que la escalera. (RF-28)
      Hecho cuando: `pytest -q tests/test_pide_corto_plazo.py -k rf28` en rojo con el `services.py` anterior y en verde
      con el nuevo. Hecho el 2026-12-07: rojo `assert 'tasa_del_alimentador' == 'sin_validar'` con HEAD y verde; con
      las de PIDE, proyección y escalera, 695 passed y 5 omitidas.
