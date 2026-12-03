# Plan 115 — Elementos y tipos de DIgSILENT según su manual

Estado: aprobado (2026-12-03)

## Módulos

- `src/convertersmartgrid/recursos/pf_catalogo.json` (RF-1): el catálogo, escrito a partir de los extractos de la
  documentación (fuera de git: `dgs_atributos.json`, `techref_elementos.json`, `manual_modelo_datos.json`), solo con las
  clases que usa el conversor, cada dato con su referencia.
- `src/convertersmartgrid/dominio/catalogo_pf.py` (RF-1): lo lee y da las clases de red, los atributos de operación,
  las barras de cada elemento, su tipo y las variables de resultado con su unidad. Va en dominio: no depende de
  DIgSILENT.
- `aplicacion/actualizacion_red.py` (RF-2, RF-3) y `tools/actualizar_red_pf.py` (RF-3 a RF-5): toman las listas del
  catálogo; el emparejamiento por red y nombre; el alimentador en su carpeta; el aviso de lo que tapa una etapa.
- `adaptadores/dgs.py` y el esquema `schemas/pf21_dgs_1_8_4.json` (RF-6), con las líneas base de la 001 regeneradas.
- `adaptadores/digital_twin/motores_flujo.py` y `flujo.py` (RF-7): el motor abierto, con sus pruebas contra los valores
  de las ecuaciones del TechRef y contra un flujo de DIgSILENT ya guardado (084:RF-21, sin conectar desde pytest).
- `frontend/` y `presentacion/web/` (RF-8): los nombres y unidades de los resultados desde el catálogo, servidos por
  la API.

## Orden

1. T1 catálogo y módulo; 2. T2 y T3 actualizador; 3. T5 motor abierto (aparte, en su worktree); 4. T4 DGS con sus
líneas base; 5. T6 web y mapas; 6. T7 en DIgSILENT con Pisco.
