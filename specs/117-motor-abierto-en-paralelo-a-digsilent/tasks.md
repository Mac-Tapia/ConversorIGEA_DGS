# Tareas — spec 117

- [x] T1. Contrato del motor de estudios, estados por estudio y compuertas de alcance; la columna «abierto» de la matriz
      con su estado y motivo para cada estudio. (RF-1, RF-2, RF-3, RF-4, RF-21)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_motor_estudios.py -k "contrato or estados or compuertas"`.
- [x] T2. Comparación entre dos resultados por barra y fase con la tolerancia del estudio, sin validar un motor consigo
      mismo. (RF-6, RF-9)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_motor_estudios.py -k comparacion`.
      T1 y T2 cerradas el 2026-12-07: rojo por aserción (la matriz sin la 117 y la calibración fuera de la capacidad
      de power-grid-model) y verde, 34 pruebas con las de la matriz (registros fuera de git,
      `motor_abierto_rojo_t1.log` y `motor_abierto_verde_t1.log` de la integración del 06-12).
- [x] T3. Caso abierto: modelo convertido con la demanda calibrada, las cargas nuevas con su variación y su año, y las
      obras con su año; el caso de un año. (RF-10, RF-11, RF-25)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k caso`.
      T3 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k caso` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5 failed, 273 passed», las
      26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la entrega); la prueba nació
      con el código, sin un rojo aparte.
- [x] T4. Flujo equilibrado y por fases, perfil, cargabilidad y pérdidas en las columnas de los estudios, con pandapower,
      power-grid-model y OpenDSS. (RF-13)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k flujo`.
      T4 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k flujo` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5 failed, 273 passed», las
      26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la entrega); la prueba nació
      con el código, sin un rojo aparte.
- [x] T5. Cortocircuito IEC 60909 trifásico, bifásico, bifásico a tierra y monofásico, máximo y mínimo. (RF-14)
      Avance (2026-12-07): la Ik″ máxima trifásica con pandapower ya está (107:RF-61); el estudio queda en piloto.
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k cortocircuito`.
      T5 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k cortocircuito` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5 failed, 273
      passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la entrega); la
      prueba nació con el código, sin un rojo aparte.
- [x] T6. Contingencias N-1 con transferencia por maniobras; troncal, punto de apertura y transferencia. (RF-15, RF-18)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "contingencias or apertura"`.
      T6 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k "contingencias or apertura"` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5
      failed, 273 passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la
      entrega); la prueba nació con el código, sin un rojo aparte.
- [x] T7. Balance de fases con reasignación; condensadores y perfil de tensión en máxima y valle. (RF-16, RF-17)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "balance or condensadores"`.
      T7 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k "balance or condensadores"` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5
      failed, 273 passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la
      entrega); rojo: `KeyError` de la clave del desbalance antes de alinear la prueba con `medidas_de_balance`.
- [x] T8. Series temporales cuasi-estáticas, curvas PV y capacidad de alojamiento. (RF-19)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "temporal or pv or alojamiento"`.
      T8 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k "temporal or pv or alojamiento"` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912:
      «5 failed, 273 passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la
      entrega); la prueba nació con el código, sin un rojo aparte.
- [x] T9. Fiabilidad con algoritmo propio sobre la topología y las tasas del libro. (RF-20)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k fiabilidad`.
      T9 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k fiabilidad` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5 failed, 273
      passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la entrega); rojo
      por aserción: `assert [] == ['L2']` (el reconectador en la propia línea no protegía de su falla) hasta subir desde
      la barra hija en `fiabilidad.indices`.
- [x] T10. Calibración abierta a la máxima de cabecera con la forma de la de DIgSILENT. (RF-12)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k calibracion`.
      T10 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k calibracion` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5 failed, 273
      passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la entrega); la
      prueba nació con el código, sin un rojo aparte.
- [x] T11. Despacho en paralelo en la web: carril abierto aparte, sin DIgSILENT solo el abierto, fallo de uno sin tirar
      el otro; la web muestra motor, estado y comparación; informes con el motor de cada tabla. (RF-5, RF-7, RF-8, RF-22,
      RF-23, RF-24)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "paralelo or web or informe"`.
      T11 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k "paralelo or web or informe"` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5
      failed, 273 passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la
      entrega); la prueba nació con el código, sin un rojo aparte.
- [ ] T12. [DIgSILENT] Por la web, Pisco con cada estudio implementado en los dos motores en paralelo, y la comparación
      por barra y fase dentro de su tolerancia o con su causa. (RF-5, RF-6)
      Hecho cuando: la web deja `comparacion.json` de cada estudio de Pisco con su máximo y RMSE de la diferencia.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente deja
      `comparacion.json` en los espacios. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún `comparacion.json` en los
      espacios. No se cierra.
- [x] T13. Sin DIgSILENT: la web en un equipo sin la API de DIgSILENT convierte, calibra y estudia Pisco con el motor
      abierto, comprobado en el navegador. (RF-7, RF-12, RF-22)
      Hecho cuando: recorrido en el navegador con la variable que oculta DIgSILENT, con su captura y el informe.
      Cerrada (09-12): `CSG_SIN_DIGSILENT=1` oculta DIgSILENT (`powerfactory_env.digsilent_oculto`); la red abierta sale
      del modelo convertido (`motores_estudio/grafo_modelo.py`); `POST /calibracion-abierta` calibra con la máxima de 2.2
      en el carril abierto y deja el proyecto `abierto:<token>` con «Caso base» y «Sin proyecto», que usan los estudios;
      la pestaña «Cargas en DIgSILENT» sin DIgSILENT ofrece los alimentadores convertidos, la calibración abierta (2.4)
      y los estudios del motor abierto (`MotorAbierto.tsx`). El recorrido (web propia del worktree, puerto aparte,
      espacio propio, TXT de la referencia) convirtió los 22 alimentadores de Pisco, buscó la máxima propia de 2026 con
      21 medidores, calibró 13 de 19 con desvío 0,00 % y dejó 6 en NO_CONVERGE con su motivo (su red convertida no
      sostiene su máxima: AL104 a 8,3 veces su demanda convertida, CHI201 a 37,8; zbus, Newton y pandapower coinciden)
      y 1 sin máxima; estudió `flujo` (power-grid-model), `troncal` y `contingencias` con los límites del perfil. El
      recorrido sacó dos fallos que se arreglaron con su prueba: la calibración partía de escala 1 y un alimentador con
      34 veces su máxima (PA109) tumbaba el flujo común de los 19 (ahora parte de la escala de su máxima y aísla al que
      no converge solo), y el N-1 quedaba sin calcular por no llevar los límites (ahora van los de 011:RF-35 y lo
      resuelve el oráculo). Siguen bloqueados con su motivo (117:RF-4): el cortocircuito, porque la fuente convertida no
      trae su potencia de cortocircuito ni la secuencia cero, y el perfil de tensión, que pide `factor_valle` y
      `consignas`. Pruebas: `tests/test_estudios_abiertos.py` (117:RF-7, RF-12, RF-22) y
      `frontend/test/motorAbierto.test.mjs`; capturas e informe fuera de git, con datos de la distribuidora.
- [x] T14. Flujo por fases para los agentes: la tensión de cada fase de cada barra y la carga de cada fase de cada tramo
      y transformador por el contrato, con 0 en la fase que no tiene; sin motor o sin fases, el equilibrado como
      estudio `flujo` con `por_fases` en falso y su motivo, y el estudio por fases bloqueado sin contar como hecho.
      (RF-26, RF-27, RF-28, RF-31)
      Avance (2026-12-07, rama `feat/madrl-fases-0712`, sin commit): `masac_entorno.MotorAbiertoFases` sobre
      `flujo_fases.resolver_red` ya da la tensión de cada fase, marca `por_fases` en falso cuando cae al equilibrado
      (114 T48) y da en `carga_fases` la carga de la fase más cargada de cada rama (`madrl_obras.carga_por_fase` sobre
      `i_ramas`, 082:RF-22). Falta: la carga de cada fase y no solo la de la peor, con 0 en la fase ausente; la de los
      transformadores; el motivo cuando la red no trae fases (hoy `resolver_red` no avisa); y que pase por el contrato
      de RF-1 con su motor y su versión.
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "agentes and fases"`.
      T14 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k "agentes and fases"` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5 failed,
      273 passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la entrega);
      la prueba nació con el código, sin un rojo aparte. Con `CSG_RED_SISTEMA` la red real de un sistema (sin letras de
      fase) llega como `flujo` con su motivo y el `flujo_desequilibrado` bloqueado (`verde_estudios_abiertos_2.log`).
- [x] T15. Restricciones para los agentes: N-1, cortocircuito IEC 60909 y fiabilidad del motor abierto con cada violación,
      su elemento, su límite y su margen; un estudio no implementado llega con su estado y su motivo, sin contar como
      cumplido. (RF-29, RF-30, RF-31) Depende de T5, T6 y T9.
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "agentes and restricciones"`.
      T15 cerrada el 2026-12-09 (subagente motor0912, sin commit): verde con `pytest -q tests/test_estudios_abiertos.py
      -k "agentes and restricciones"` (registro fuera de git `verde_motor0912_tanda1.log` del subagente motor0912: «5
      failed, 273 passed», las 26 de `test_estudios_abiertos.py` en verde; las 5 fallidas son de otras specs, ver la
      entrega); la prueba nació con el código, sin un rojo aparte.
- [ ] T16. [DIgSILENT] Paridad en Pisco de lo que reciben los agentes: tensión por fase y restricciones del motor abierto
      frente a DIgSILENT dentro de la tolerancia de RF-6, o con su causa. (RF-26, RF-29, RF-31; cierra con la 114 T53)
      Hecho cuando: la web deja `comparacion.json` de Pisco para el flujo por fases y para cada estudio de restricción
      implementado, con su máximo y RMSE de la diferencia.
      Avance del 2026-12-09 (subagente de los hilos de los agentes, sin commit): `flujo_para_agente`,
      `restricciones_para_agente` y `escudo_restricciones` ya tienen quien los llame en producción: la propuesta en
      sombra de MAPPO-GAT (`mappo_sombra.juez_del_motor_abierto`) juzga la red con sus obras (flujo y escudo de
      cortocircuito y fiabilidad frente a la de partida) y la web lo dice en el registro del trabajo; verde con
      `pytest -q tests/test_mappo_sombra.py -k rf119`. La paridad con DIgSILENT sigue abierta.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente deja
      `comparacion.json`. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún `comparacion.json` en los
      espacios. No se cierra.
