# «Con proyecto» de un sistema sin cargas nuevas terminaba «fallido» sin decir la causa

## Síntoma
Tras calibrar un sistema entero sin cargas nuevas, «Con proyecto» terminó con «Ningún alimentador marcado tiene cargas nuevas aplicadas: no hay escalera que hacer.» Las 17 órdenes de `obras_pf.py --escalera-datos` y la de `transferencia_operador_pf.py` habían terminado con código 2: «falta «Con proyecto»».

## Causa
Tres defectos encadenados. El caso «Con proyecto» solo lo creaban las cargas nuevas o los estudios, y un sistema que va de la calibración a «Con proyecto» no pasa por ninguno. `_bajas_sin_cargas` anotaba cada lectura fallida en el Registro y seguía como si el alimentador cumpliera. Y la preparación común de la confirmación del sistema entero (`obras_escalera(..., solo_comun=True)`) pedía cargas nuevas y lanzaba el error que vio el operador.

## Comprobación permanente
`casos_pf.con_o_copia` crea «Con proyecto» como copia de «Sin proyecto» cuando falta, y lo dice; la usan todas las lecturas de obras y la transferencia del operador (098:RF-53). Sin ninguna lectura, el trabajo para con el error que devolvió DIgSILENT (098:RF-54). La preparación común no pide cargas nuevas (098:RF-55). En DIgSILENT, la T29 de la spec 098.

## Prueba
- `tests/test_con_proyecto_sin_cargas.py::test_098_rf53_con_proyecto_se_crea_si_falta_y_la_escalera_lo_lee`
- `tests/test_con_proyecto_sin_cargas.py::test_098_rf54_sin_ninguna_lectura_el_trabajo_para_con_la_causa`
- `tests/test_con_proyecto_sin_cargas.py::test_098_rf55_la_preparacion_comun_no_pide_cargas_nuevas`
