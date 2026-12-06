# Plan — Spec 030

Estado: cumplida (2026-10-29) · Spec: [spec.md](spec.md)

Escrito el 2026-10-29 (revisión 033) a partir de lo implementado (T1) y probado en DIgSILENT
(T2).

| Parte | Ficheros | RF |
| --- | --- | --- |
| Carpeta «PIDE/Año NN» en los casos y en los escenarios de operación, con «Sin proyecto», «Cargas nuevas» y «Con proyecto» de cada año y la demanda del año en su escenario | `tools/pide_pf.py` | RF-1 a RF-9, RF-11, RF-12, RF-15 |
| Plan del PIDE por años desde la web y cargas del año | `src/convertersmartgrid/presentacion/web/services.py`, `src/convertersmartgrid/aplicacion/cargas_pf.py` | RF-10, RF-13, RF-14 |
| Plan del corto plazo año a año, sin DIgSILENT: años 00 al del periodo, factor de cada alimentador (proyección aceptada, tasa de su cabecera o del perfil), potencia acumulada de cada carga nueva, obras de la escalera desde su año y resumen del diagnóstico | `src/convertersmartgrid/aplicacion/pide_corto_plazo.py` | RF-16 a RF-20 |
| Los años del corto plazo en DIgSILENT: `corto_plazo` en el plan de `pide_pf.py` (mismas carpetas «PIDE/Año NN» que el largo plazo, renovadas), los tres casos de cada año diagnosticados, y el enganche al terminar «Con proyecto» de la web (`pide_corto_plazo_por_anios`) | `tools/pide_pf.py`, `src/convertersmartgrid/presentacion/web/services.py` | RF-16 a RF-20 |
| Recalibrar por año desde la web: la proyección por año (`proyeccion_por_anio`), generarla, validar lo pedido (`seleccion_por_anio`) y el trabajo `recalibrar_anios` (`recalibrar_por_anios`); el reparto del año entre fijas, SED medidas y escaladas (`demanda_por_carga`) y los `informes` por año y caso (`informes_por_anio`); en el guion, solo los años y casos pedidos, el factor propio de cada SED fija, la cabecera de cada caso y la cancelación entre años | `src/convertersmartgrid/presentacion/web/services.py`, `src/convertersmartgrid/presentacion/web/app.py`, `src/convertersmartgrid/presentacion/web/api_contract.py`, `src/convertersmartgrid/aplicacion/pide_corto_plazo.py`, `tools/pide_pf.py` | RF-21 a RF-27 |

Decisión (2026-12-05, RF-19): la obra de cada año se activa o se aparta en la copia anual de «Con proyecto» (como
072:RF-12); no se cambia la fecha de la etapa de su variación, que es del proyecto y la vería también el «Con proyecto»
de siempre. La siguiente alternativa que la escalera no dejó aplicada se nombra sin inventar su variación.

Pruebas: `tests/test_pide_pf.py`, `tests/test_pide_corto_plazo.py` (RF-16 a RF-20), `tests/test_recalibrar_por_anio.py` (RF-21 a RF-27) y `tests/test_cargas_pf.py` con `fake_pf`; Chincha con
«PIDE/Año 00…20» en DIgSILENT (T2).
