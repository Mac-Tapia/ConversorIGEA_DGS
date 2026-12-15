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
- [x] T4. Todos los casos en cada año del corto plazo, en sus carpetas, con su escenario y sus variaciones. (RF-16 a RF-20)
      Hecho cuando: pruebas en verde del plan por año (años 0 a 4, cargas por la fracción de cada año, obras fechadas
      desde su año). La parte de DIgSILENT pasa a la T4b (2026-12-09).
      Código y pruebas (2026-12-05, rama `feat/030-casos-por-anio-corto-plazo`): el plan por año en
      `aplicacion/pide_corto_plazo.py`; `tools/pide_pf.py` lo aplica con `corto_plazo` (mismas carpetas que el largo
      plazo, renovadas) y diagnostica los tres casos de cada año; la web lo lanza sola al terminar «Con proyecto»
      (`services.pide_corto_plazo_por_anios`). `tests/test_pide_corto_plazo.py`: 9 pruebas, rojo por aserción con el
      código anterior (4 fallidas: `assert 2 == 0` del guion sin `corto_plazo` y `assert [] == ['pide_pf.py']` de la
      web) y en verde con el nuevo; con `tests/test_pide_pf.py`, 19 passed.
- [x] T4b. [DIgSILENT] Pisco con sus carpetas «Año 00» a «Año 04», cada una con sus tres casos, sus escenarios y sus
      variaciones, por `tools/sistema_web.py --con-proyecto`. (RF-16 a RF-20)
      Hecho cuando: la relectura del proyecto lista las cinco carpetas y los tres casos de cada una convergen o dicen
      por qué no.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente: el espacio de Pisco
      (18fad584…) y el de los sistemas (f6b40a93…) solo tienen el año 2026 en `anios_casos`, sin carpetas «Año 00» a
      «Año 04». Falta la corrida con `--con-proyecto` por años.
      Cerrada (2026-12-09, con evidencia de la corrida de `tools/sistema_web.py --con-proyecto` de Pisco del 07-12,
      trabajo 4779cafae15c «done» a las 06:13, registro `datos/registros/puertas/puertas_0612/digsilent/c8_pisco.json`
      y su `.log`, fuera de git): su `pide_por_anios` da los años 0 a 4 con quince casos, «PIDE/Año 00» a
      «PIDE/Año 04», cada uno con «Sin proyecto», «Cargas nuevas» y «Con proyecto» y su escenario del mismo nombre. Cada
      caso es el flujo de DIgSILENT con el caso y su escenario activos (RF-20): los quince convergen y dicen por qué no
      cumplen (p. ej. «Año 04 · Cargas nuevas»: 12848 a 0.846 p.u., límite 0.940, y 1 100 más). El «Con proyecto» de
      cada año lleva sus variaciones (`Obra_enlace_SI213_SI112`, `Obra_migracion_SI112`, ninguna sin aplicar) y la
      cabecera de SI112 crece con el factor del año (1,0000 a 1,0732): de 2 335,8 a 2 517,8 kW en «Sin proyecto», de
      3 929,2 a 4 383,3 kW en «Cargas nuevas» y de 600,4 a 646,3 kW en «Con proyecto». Las corridas c4 a c6 del
      06 y 07-12 dejan las mismas quince. La revisión anterior buscó en `anios_casos` de los espacios; la corrida está en el registro
      del trabajo. Lo que la integración añade después a `pide_pf.py` (072:RF-160 a RF-163, RF-180, RF-181; 113:RF-125)
      son estudios y lecturas aparte que no cambian las carpetas, los casos ni los escenarios de RF-16 a RF-20.
- [x] T5. Recalibrar por año desde la web: la proyección por año, generarla y el trabajo `recalibrar_anios` con los años,
      casos y alimentadores pedidos, las fijas con su proyección y los `informes` por año y caso. (RF-21 a RF-27)
      Hecho cuando: `pytest -q tests/test_recalibrar_por_anio.py` en verde con su rojo, `tests/test_pide_corto_plazo.py` y
      `tests/test_pide_pf.py` sin regresiones, y las pruebas de la pantalla (086 T124, T125) en verde contra estas rutas.
- [x] T6. Los años del corto plazo con el mismo factor que la escalera. (RF-28)
      Hecho cuando: `pytest -q tests/test_pide_corto_plazo.py -k rf28` en rojo con el `services.py` anterior y en verde
      con el nuevo. Hecho el 2026-12-07: rojo `assert 'tasa_del_alimentador' == 'sin_validar'` con HEAD y verde; con
      las de PIDE, proyección y escalera, 695 passed y 5 omitidas.
- [x] T7 CARGAS-POR-PARTE-ANUAL (10-12). Nombres cortos, una carga por parte y año, y las partes de una misma fila sin
      tomarse por duplicadas ni por ampliación. (RF-29, RF-30, RF-31)
      Hecho cuando: `pytest -q tests/test_cargas_por_parte_anual.py tests/test_sistema_web.py` en verde. Hecho el
      2026-12-11: en verde, y las 51 cargas de Nasca(1) con sus partes por año (registro solo_cargas_NA1_20261211b).
