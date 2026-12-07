# Plan 117 — Motor abierto en paralelo a DIgSILENT

Estado: aprobado (2026-12-06)

## Decisión de arquitectura

La red abierta sale del **mismo modelo convertido** que escribe el DGS: `adaptadores/oraculo.red_pandapower(model,
por_fases=...)` (spec 057) ya construye cada alimentador en pandapower con sus tramos, SED, transformadores, cargas y
maniobras. No hace falta extraerla de DIgSILENT, y por eso el camino abierto funciona sin DIgSILENT. Sobre esa red:

- pandapower: flujo equilibrado, flujo por fases (`runpp_3ph`), cortocircuito IEC 60909 (`shortcircuit.calc_sc`), N-1 y
  series temporales;
- power-grid-model: flujo simétrico y asimétrico rápido (el de la escalera, `flujo_fases`), y cortocircuito IEC 60909
  como segunda referencia;
- OpenDSS (DSS-Python): flujo por fases y series temporales cuasi-estáticas, capacidad de alojamiento.

El motor de cada estudio se elige por capacidad (RF-3) en una tabla declarada, no por `usa_powerfactory`.

## Módulos

- `src/convertersmartgrid/dominio/motor_estudios.py` (RF-1 a RF-4, RF-9): puro. `CapacidadMotor`, `PedidoEstudio`,
  `ResultadoEstudio` (barras y ramas por fase, diagnósticos, evidencia), los estados (implementado, piloto,
  experimental, no disponible), las compuertas de alcance (RF-4) y `comparar(a, b, tolerancias)` (RF-6, RF-9).
- `src/convertersmartgrid/dominio/matriz_estudios.py`: la columna «abierto» de cada estudio con su estado y su motivo
  (RF-2, RF-21); la prueba de gobierno falla si falta un estado.
- `src/convertersmartgrid/aplicacion/estudios_abiertos.py` (RF-5, RF-7, RF-8, RF-10, RF-11, RF-13 a RF-20, RF-25): el
  caso abierto (modelo convertido + demanda calibrada + cargas nuevas y obras con su año), el despacho por capacidad a
  cada motor, y los estudios del subconjunto de la V1 en las columnas de `estudios_pf.COLUMNAS_RESULTADOS`.
- `src/convertersmartgrid/adaptadores/motores_estudio/` (RF-13 a RF-20): un adaptador por motor (`pandapower_est.py`,
  `pgm_est.py`, `opendss_est.py`) que traduce la red abierta y devuelve `ResultadoEstudio`. Reutiliza
  `oraculo.red_pandapower`, `digital_twin/flujo_fases` y `digital_twin/motores_flujo`; no los duplica.
- `src/convertersmartgrid/aplicacion/calibracion_abierta.py` (RF-12): la calibración a la máxima de cabecera con el
  flujo abierto y la misma forma de informe que la de DIgSILENT.
- `src/convertersmartgrid/presentacion/web/services.py` y `app.py` (RF-5 a RF-8, RF-22, RF-23): el carril abierto en la
  cola de la web aparte del carril único de DIgSILENT (002:RF-42), y el despacho en paralelo.
- `frontend/src/` (RF-23): el motor, su estado y la comparación por estudio.
- Informes (RF-24): `adaptadores/informes.py` recibe el motor de cada tabla.

## Paralelo

`despachar(pedido)`: si `digsilent_disponible()` y la matriz da DIgSILENT implementado, encola el trabajo de DIgSILENT
en su carril y el abierto en el carril de CPU; cada uno escribe su resultado en
`<espacio>/estudios/<id>/{digsilent,abierto}.json`; cuando están los dos, `comparar` escribe `comparacion.json`. Si
DIgSILENT no está, solo el abierto. Un fallo de uno no tira el otro (RF-8).

## Pruebas

- `tests/test_motor_estudios.py` (dominio): contrato, estados, compuertas y comparación, con redes sintéticas pequeñas.
- `tests/test_estudios_abiertos.py`: cada estudio del subconjunto sobre una red IEEE de referencia (pandapower
  `networks`) contra su valor publicado o contra un segundo motor independiente (RF-9).
- Real (`CSG_RED_SISTEMA`, Pisco): el abierto en paralelo con DIgSILENT por la web (T12).

## Riesgos

- Memoria (15,7 GB): el carril abierto corre un alimentador por vez y libera la red al terminar.
- Licencias: pandapower (BSD), power-grid-model (MPL-2.0), DSS-Python (BSD), lightsim2grid (MPL-2.0): se citan en las
  notas de la versión; no se copia código.
