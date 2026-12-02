# El registro se llenaba de «invalid value encountered in divide» del oráculo

## Síntoma
Al calibrar, el Registro mostraba avisos de NumPy («invalid value encountered in divide») del flujo previo del oráculo, sin decir de dónde venían.

## Causa
En un flujo que diverge, las barras sin tensión dan divisiones entre cero en el cálculo de pandapower; los avisos numéricos salían al Registro aunque el resultado ya se descartaba por no converger.

## Comprobación permanente
`oraculo.sin_avisos_numericos()` envuelve cada flujo del oráculo y del PIT (057:RF-7): el resultado de un flujo que no converge se juzga por su convergencia, no por avisos sueltos.

## Prueba
- `tests/test_oraculo_corrige.py::test_057_rf7_el_flujo_que_diverge_no_deja_avisos_numericos`
