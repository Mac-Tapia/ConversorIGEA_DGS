# Tareas 095

Lee: `specs/095-escaladas-proporcionales-a-su-kva/spec.md` y `plan.md`.

- [x] T1. Pendiente 0 desde las fijas y desde el perfil; dispersión alrededor de la media. (RF-1, RF-2, RF-3)
      Hecho cuando: `pytest -q tests/test_reparto_probabilistico.py tests/test_ajuste_cabecera_guion.py` en verde.
- [x] T2. [DIgSILENT] AL299 recalibrado: cada escalada con la misma utilización esperada de su kVA. (RF-1)
      Hecho cuando: el informe de la recalibración da pendiente 0 y ninguna escalada pequeña con utilización muy por
      debajo de la media.
      Hecho el 2026-11-06: recalibración de `20261106-124315_CSG_TXT_AL299` (informe ajuste_cabecera_aplicacion_ee3df7a035a1):
      pendiente 0, dispersión 0,44 de 5 fijas; las 69 escaladas entre 9,6 y 11,6 % de su kVA, mínima 0,50 kW (5 kVA),
      P y Q cuadradas (+0,09 %, +0,38 %), validación nativa VÁLIDA.
- [x] T3 REPARTO-POR-LA-FUENTE (27-11). El kVA de la fuente para el reparto de las escaladas. (RF-4)
      Hecho cuando: `tests/test_ajuste_cabecera_guion.py` (095:RF-4) en verde con su rojo por aserción.
      Hecho el 2026-11-27 (evidencia en el commit que lo integra).
- [x] T4 PISO-DE-LAS-ESCALADAS (03-12). Un piso de 1 kW por escalada con potencia instalada dentro del reparto, por
      kVA y probabilístico; sin aplicarlo si no alcanza; la validación no cuenta las levantadas; el guion escribe el
      factor de escala de cada una. (RF-5, RF-6, RF-7, RF-8)
      Hecho cuando: `pytest -q tests/test_piso_escaladas.py tests/test_ajuste_cabecera.py tests/test_ajuste_cabecera_guion.py
      tests/test_reparto_probabilistico.py tests/test_fijas_imposibles.py` en verde, con el rojo por aserción de
      `tests/test_piso_escaladas.py` antes del cambio.
      Hecho el 2026-12-03: rojo 5 fallidas por aserción, verde 5 de 5 (evidencia en el commit que lo integra).
- [x] T5 GRUPO-POR-SUS-TRANSFORMADORES (04-12). La fija de un grupo se reparte por los kVA de DIgSILENT, en la
      calibración con y sin central; la entrada guardada del oráculo lleva su origen y sus kVA (083:RF-24). (RF-9)
      Hecho cuando: `tests/test_ajuste_cabecera.py` (095:RF-9) y `tests/test_oraculo_calibracion.py` en verde, con su
      rojo antes del cambio, y la entrada del oráculo de Chincha converge con los grupos repartidos así.
      Hecho el 2026-12-04: rojo 1 fallida por TypeError y 1 por aserción; verde 288 de 288 en las seis pruebas de la
      calibración; la entrada del oráculo de Chincha del 04-12, sin DIgSILENT: no convergía y converge con los grupos
      por sus transformadores (CA101 solo, v mínima 0,87).
