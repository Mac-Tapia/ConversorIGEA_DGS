# La escalera de obras saltaba calibres y ponía los bancos fuera de la troncal

## Síntoma
En un alimentador con una carga nueva, las obras propuestas cambiaban la sección directamente al calibre mayor, la terna nueva no probaba los calibres intermedios, los bancos iban junto a la carga y no en la troncal, y se proponía una SET nueva sin haber medido un alimentador nuevo desde la SET existente.

## Causa
`_opciones_de_camino` daba solo los dos calibres mayores en caminos de varios tramos; la terna tenía un solo calibre; las barras de banco eran las de la carga; y el umbral de potencia llevaba directamente a la SET nueva. Además, 50 mm² se leía como 110,00000000000001 A frente a 110 A y quedaba descartado por redondeo.

## Comprobación permanente
La sección y la terna suben de calibre en calibre (042:RF-126, RF-127); los bancos van en la troncal donde más reducen las pérdidas, de uno a tres módulos con el tope del valle (RF-128); se mide primero el alimentador nuevo y la SET nueva solo si no basta (RF-130, RF-131); las comparaciones de corriente tienen tolerancia relativa. En DIgSILENT, la T87 de la spec 042.

## Prueba
- `tests/test_escalera_optima.py::test_042_rf126_en_varios_caminos_la_seccion_tambien_sube_de_calibre_en_calibre`
- `tests/test_escalera_optima.py::test_042_rf127_la_terna_nueva_sube_de_calibre_en_calibre`
- `tests/test_escalera_optima.py::test_042_rf128_el_banco_va_en_la_troncal_donde_mas_reduce_las_perdidas`
- `tests/test_escalera_optima.py::test_042_rf128_bancos_de_uno_a_tres_modulos_con_el_tope_del_valle`
- `tests/test_informe_factibilidad_un_paso.py::test_042_rf130_rf131_primero_el_alimentador_nuevo_y_la_set_nueva_solo_si_no_basta`
