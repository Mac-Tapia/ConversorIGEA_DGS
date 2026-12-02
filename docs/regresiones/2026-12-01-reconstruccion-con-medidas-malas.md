# La red se reconstruía sola por medidas de cabecera que estaban mal

## Síntoma
Al calibrar un sistema, cuatro alimentadores de una misma SET cuya medida no cabía en su red se reconstruyeron automáticamente. La medida que no cabía era la de medidores mal registrados (factor o valor absoluto), no una red incompleta.

## Causa
La reconstrucción automática (022:RF-96) se disparaba con que la medida no cupiera en la red, sin comprobar que hubiera de dónde sacar la carga que falta: un vecino de la misma SET con clientes que midieran más que su propia cabecera.

## Comprobación permanente
Solo se reconstruye si hay un donante de la misma SET (`donantes_de_la_red`, `FRACCION_DONANTE`); sin él, se dice «no se reconstruye: revise su medidor» y el alimentador queda con la demanda del archivo. Las medidas corregidas salen del registro común de la empresa (039:RF-39). La sobrecarga cíclica real hasta `SOBRECARGA_CICLICA` se calibra (022:RF-95).

## Prueba
- `tests/test_ajuste_cabecera_web.py::test_022_rf96_solo_se_reconstruye_con_un_donante_de_su_misma_set`
- `tests/test_ajuste_cabecera_web.py::test_022_rf96_el_plan_dice_que_red_no_puede_dar_su_medida`
- `tests/test_ajuste_cabecera_web.py::test_022_rf95_la_sobrecarga_real_se_calibra_y_el_dato_roto_no`
- `tests/test_sistema_web.py::test_022_rf96_la_red_insuficiente_se_reconstruye_sola_una_vez`
