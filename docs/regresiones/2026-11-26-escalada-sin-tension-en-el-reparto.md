# Una SED sin tensión por un seccionador abierto invalidaba la calibración

## Síntoma
«IMPORTADO_CON_CARGAS_SIN_SERVIR …: 1 barra de baja con carga a 0 p.u. y 1 carga que no consume aunque el flujo convergió», y después `FALLO_VALIDACION_NATIVA … REQUIERE_DISTRIBUCION`; el otro alimentador del proyecto cayó por arrastre.

## Causa
Una SED de 160 kVA cuelga de un tramo con su seccionador abierto; la fuente le da potencia nominal y la calibración la metía en el reparto. `_preparar_alimentador` no miraba si la barra de cada escalada tenía tensión.

## Comprobación permanente
`escaladas_sin_servicio` lee en DIgSILENT qué barras no tienen camino a la fuente, y `_preparar_alimentador` marca esas escaladas «sin servicio» antes de repartir: quedan en 0 kW y lo dice; el kVA de la fuente no las devuelve al reparto (015:RF-76, 095:RF-4). Commit 3bb179f3.

## Prueba
- `tests/test_ajuste_cabecera_guion.py::test_la_escalada_sin_tension_por_una_maniobra_abierta_no_entra_al_reparto`
- `tests/test_ajuste_cabecera_guion.py::test_015_rf76_la_escalada_sin_servicio_queda_fuera_del_reparto_aunque_la_fuente_tenga_kva`
