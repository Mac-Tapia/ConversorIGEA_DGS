# La conversión desde VNR-GIS fallaba en la completitud tras quitar el relleno de medición, y decía «ERROR: None»

## Síntoma
Con varios alimentadores: «completitud: cargas: entrada 240 ≠ ElmLod 195 + trafomix de 0 kW 0; completitud: kW: entrada 14,308.2 ≠ DGS 13,858.2». Con uno solo, la orden decía únicamente «ERROR: None».

## Causa
Al quitar la carga de relleno de las SED de medición con su SED debajo (021:RF-86), `auditar_completitud` seguía contándolas como entrada: 45 cargas y 450 kW que se quitaron a propósito parecían perdidas. Con un solo alimentador, la causa iba en el manifiesto por alimentador y la web no la devolvía en el resultado del trabajo.

## Comprobación permanente
`aplicar_reglas` pasa a la auditoría lo que quitó (`medidas_aguas_abajo`, en número, kW y kvar), y la auditoría lo descuenta (021:RF-86, commit 028e5c66). La web devuelve la causa de cada alimentador que no se convirtió y `sistema_web.py` la escribe (086:RF-142).

## Prueba
- `tests/test_puentes.py::test_021_rf86_la_completitud_descuenta_la_carga_del_trafomix_con_sed_debajo`
- `tests/test_puentes.py::test_021_rf86_las_reglas_pasan_a_la_completitud_la_carga_del_trafomix_quitada`
- `tests/test_sistema_web.py::test_086_rf142_la_conversion_fallida_dice_su_causa`
- `tests/test_sistema_web.py::test_086_rf142_la_web_devuelve_la_causa_de_cada_alimentador`
