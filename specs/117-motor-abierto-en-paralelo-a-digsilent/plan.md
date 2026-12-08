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

## Lo que piden los agentes (RF-26 a RF-31; 2026-12-07)

Los agentes de la 114 son un cliente del mismo contrato, no un camino aparte. Lo que ya hay en ramas sin integrar el
2026-12-07, y lo que falta:

- Flujo por fases (RF-26, RF-28): `adaptadores/masac_entorno.MotorAbiertoFases` (rama `feat/madrl-fases-0712`, sin
  commit) llama a `digital_twin/flujo_fases.resolver_red` (082:RF-21) y devuelve `v_fases`. Con fases y sin motor por
  fases instalado, `resolver_red` cae al Z-bus equilibrado y lo dice en `avisos`. Con la red sin fases (`sis.fases` en
  `None`), resuelve el Z-bus con `motor='zbus'` sin aviso; `MotorAbiertoFases` solo añade el de 082:RF-20 cuando el
  grafo trae ramas de menos de tres fases sin sus letras (la red de Pisco del 2026-11-28 traía 1057). En los dos casos
  `por_fases` queda en falso. Por hacer (RF-28): el motivo también cuando la red no trae fases y no hay ramas así. Por
  hacer: que el adaptador de power-grid-model de `motores_estudio/` dé ese mismo resultado como `ResultadoEstudio` y que
  `MotorAbiertoFases` lo tome de allí, con el motor y su versión (RF-31). Los motores por fases se instalan aparte
  (`requirements-motores.txt`) y `digital_twin/motores_flujo` los añade a la ruta.
- Carga por fase (RF-27): `flujo_fases.resolver_red` da hoy en `Solucion.i_ramas` (082:RF-22) solo la corriente de la
  fase más cargada de cada arista, en p.u. de la corriente de fase base (`I_BASE_A`), por power-grid-model y por
  OpenDSS; no la de cada fase. En la rama `feat/madrl-fases-0712` (sin commit), `adaptadores/madrl_obras.carga_por_fase`
  la pasa a la carga (%) de la fase más cargada de cada rama con su Inom: la usan `flujo_por_fases` para la vara de
  MAPPO-GAT y `MotorAbiertoFases`, que la da al agente en `carga_fases`. Falta la carga de cada fase, no solo la de la
  peor, con 0 en la que el elemento no tiene, y la de los transformadores.
  En la rama del unifilar (`feat/unifilar-react-flow-0712`), `adaptadores/oraculo.resultados_por_elemento` saca de
  pandapower `u_pu_fases` de las barras y `carga_pct_fases` de los tramos para el plano (111:RF-35 a RF-39). Tiene tres
  límites: las SED y sus transformadores llevan solo `carga_pct`, sin fases; `_por_fase` omite la fase que el elemento
  no tiene, mientras que RF-27 pide 0; y trabaja por alimentador sobre el `FeederModel` convertido, y rechaza la red
  unida. Los agentes evalúan el grafo del gemelo (`MotorAbiertoFases.predecir(grafo)`), a veces de un sistema entero.
  Decisión: la carga por fase de los tramos del oráculo sirve para el plano y para la paridad por alimentador, sin
  escribir otra. Para los agentes, la carga por fase sale de `flujo_fases`, sobre el mismo grafo y en la red unida:
  ampliar `i_ramas` a cada fase y añadir los transformadores (T14). Descartado: estimar la carga por fase desde la
  tensión, que no es la física del tramo.
- Restricciones (RF-29, RF-30): por hacer en `aplicacion/estudios_abiertos.py`, sobre los estudios de las T5 (cortocircuito),
  T6 (N-1) y T9 (fiabilidad): una lista de violaciones por elemento con su límite y su margen. El estado de cada
  estudio sale de `dominio/motor_estudios.ESTADO_ABIERTO`, de donde la matriz toma su columna abierta
  (`matriz_estudios._con_motor_abierto`, RF-2): hoy el cortocircuito está en piloto con pandapower (107:RF-61), y N-1
  (`contingencias`) y fiabilidad están pendientes de T6 y T9. Cómo entran en el escudo y en los multiplicadores es de la 114 (T53).
- Evidencia (RF-31): el motor, su versión y el estado van con el resultado, y el arnés de los agentes los registra en
  cada episodio (114:RF-118).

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
- Agentes (T14, T15): en `tests/test_estudios_abiertos.py`, una red sintética con un ramal monofásico cargado en una
  fase (la tensión y la carga de esa fase se ven, con 0 en las otras dos; sin motor por fases sale como estudio `flujo`
  con `por_fases` en falso y su motivo, y el `flujo_desequilibrado` bloqueado según RF-4) y una red con una
  violación conocida de N-1 y de cortocircuito; con `CSG_RED_SISTEMA`, la observación de Pisco (T16 en DIgSILENT).

## Riesgos

- Memoria (15,7 GB): el carril abierto corre un alimentador por vez y libera la red al terminar.
- Licencias: pandapower (BSD), power-grid-model (MPL-2.0), DSS-Python (BSD), lightsim2grid (MPL-2.0): se citan en las
  notas de la versión; no se copia código.
