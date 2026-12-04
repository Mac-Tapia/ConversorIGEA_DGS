# Dos o tres alimentadores dejaban a su sistema entero sin validar y sin «Con proyecto»

## Síntoma
Al calibrar tres sistemas enteros, el resultado fue «0 válidos, 30 con fallos», «0 válidos, 23 con fallos» y «0 válidos, 17 con fallos». En cada uno, dos o tres alimentadores estaban en `FALLO_VALIDACION_NATIVA` y todos los demás en `FALLO_VALIDACION_NATIVA_EN_EL_PROYECTO`; la orden terminó con código 1 y no pasó a «Con proyecto».

## Causa
Los que fallaban tenían las escaladas casi en cero (015:RF-71) o todas sus SED fijas con su flujo fuera de la tolerancia: alimentadores dedicados a sus clientes, cuyas fijas llenaban la cabecera, y otros con la máxima marcada por los industriales. La regla de 015:RF-49, pensada para una carga que no consume lo escrito (un defecto del flujo común), invalidaba a todo el proyecto también por un defecto del reparto de un solo alimentador. Además, cuatro de esos «dedicados» tenían un medidor de cabecera que medía al cliente y no la salida del alimentador.

## Comprobación permanente
El alimentador de solo fijas con sus fijas en la banda de dedicado vale con la diferencia de medidores dicha (039:RF-40); con las fijas coincidentes en el 90 % o más de su cabecera, sus escaladas al mínimo se avisan sin invalidar (039:RF-41); el fallo del reparto de un alimentador no invalida a los demás y la calibración del sistema pasa a «Con proyecto» con los que valen, diciendo los que no (039:RF-41). El cliente que pasa su cabecera en muchos registros es una equivalencia dudosa y no se calibra con esa medida (039:RF-42).

## Prueba
- `tests/test_fijas_imposibles.py::test_039_rf40_el_de_solo_fijas_vale_con_la_diferencia_de_medidores_dicha`
- `tests/test_fijas_imposibles.py::test_039_rf40_el_dedicado_con_escaladas_al_minimo_no_se_invalida_por_ellas`
- `tests/test_fijas_imposibles.py::test_039_rf41_desde_el_90_por_ciento_de_fijas_es_dedicado_y_vale`
- `tests/test_fijas_imposibles.py::test_039_rf41_el_fallo_del_reparto_no_invalida_a_los_demas`
- `tests/test_sistema_web.py::test_039_rf41_el_sistema_sigue_a_con_proyecto_sin_los_que_no_valen`
- `tests/test_ajuste_proyecto_guion.py::test_081_rf19_el_motivo_es_el_fallo_de_su_alimentador_y_no_el_primer_aviso_comun`
- `tests/test_fijas_imposibles.py::test_039_rf42_el_cliente_que_pasa_su_cabecera_en_muchos_registros_se_calibra_como_dedicado`
