# La calibración de un alimentador de VNR-GIS dejaba un tercio de sus SED escaladas por debajo de 1 kW

## Síntoma
«20 de 59 SED escaladas quedan por debajo de 1 kW con un factor de escala de 0.0397, anormalmente bajo», y la validación nativa en `FALLO_VALIDACION_NATIVA … REQUIERE_DISTRIBUCION`.

## Causa
Dos defectos. `reparto_p50` no conservaba la base total del reparto determinista: las medianas salían 1,354 veces mayores y DIgSILENT cuadraba con un factor de 0,0397 cuando la utilización real era 0,0537. Y `excluir_trafomix` conservaba como carga de media tensión los 10 kW de relleno que VNR-GIS pone a las SED de medición que tienen una SED debajo.

## Comprobación permanente
El p50 conserva la base total y su factor se compara con el del determinista (041:RF-5); la carga de una SED de medición con SED aguas abajo se quita con aviso, porque su medida es la de las SED que cuelgan de ella (021:RF-86). Commit 65647a92.

## Prueba
- `tests/test_reparto_probabilistico.py::test_el_p50_conserva_la_base_total_y_su_factor_se_compara_con_el_determinista`
- `tests/test_puentes.py::test_trafomix_con_su_sed_aguas_abajo_no_suma_su_carga`
