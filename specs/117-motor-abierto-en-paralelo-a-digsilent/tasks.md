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
- [ ] T3. Caso abierto: modelo convertido con la demanda calibrada, las cargas nuevas con su variación y su año, y las
      obras con su año; el caso de un año. (RF-10, RF-11, RF-25)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k caso`.
- [ ] T4. Flujo equilibrado y por fases, perfil, cargabilidad y pérdidas en las columnas de los estudios, con pandapower,
      power-grid-model y OpenDSS. (RF-13)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k flujo`.
- [ ] T5. Cortocircuito IEC 60909 trifásico, bifásico, bifásico a tierra y monofásico, máximo y mínimo. (RF-14)
      Avance (2026-12-07): la Ik″ máxima trifásica con pandapower ya está (107:RF-61); el estudio queda en piloto.
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k cortocircuito`.
- [ ] T6. Contingencias N-1 con transferencia por maniobras; troncal, punto de apertura y transferencia. (RF-15, RF-18)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "contingencias or apertura"`.
- [ ] T7. Balance de fases con reasignación; condensadores y perfil de tensión en máxima y valle. (RF-16, RF-17)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "balance or condensadores"`.
- [ ] T8. Series temporales cuasi-estáticas, curvas PV y capacidad de alojamiento. (RF-19)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "temporal or pv or alojamiento"`.
- [ ] T9. Fiabilidad con algoritmo propio sobre la topología y las tasas del libro. (RF-20)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k fiabilidad`.
- [ ] T10. Calibración abierta a la máxima de cabecera con la forma de la de DIgSILENT. (RF-12)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k calibracion`.
- [ ] T11. Despacho en paralelo en la web: carril abierto aparte, sin DIgSILENT solo el abierto, fallo de uno sin tirar
      el otro; la web muestra motor, estado y comparación; informes con el motor de cada tabla. (RF-5, RF-7, RF-8, RF-22,
      RF-23, RF-24)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "paralelo or web or informe"`.
- [ ] T12. [DIgSILENT] Por la web, Pisco con cada estudio implementado en los dos motores en paralelo, y la comparación
      por barra y fase dentro de su tolerancia o con su causa. (RF-5, RF-6)
      Hecho cuando: la web deja `comparacion.json` de cada estudio de Pisco con su máximo y RMSE de la diferencia.
- [ ] T13. Sin DIgSILENT: la web en un equipo sin la API de DIgSILENT convierte, calibra y estudia Pisco con el motor
      abierto, comprobado en el navegador. (RF-7, RF-12, RF-22)
      Hecho cuando: recorrido en el navegador con la variable que oculta DIgSILENT, con su captura y el informe.
- [ ] T14. Flujo por fases para los agentes: la tensión de cada fase de cada barra y la carga de cada fase de cada tramo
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
- [ ] T15. Restricciones para los agentes: N-1, cortocircuito IEC 60909 y fiabilidad del motor abierto con cada violación,
      su elemento, su límite y su margen; un estudio no implementado llega con su estado y su motivo, sin contar como
      cumplido. (RF-29, RF-30, RF-31) Depende de T5, T6 y T9.
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_estudios_abiertos.py -k "agentes and restricciones"`.
- [ ] T16. [DIgSILENT] Paridad en Pisco de lo que reciben los agentes: tensión por fase y restricciones del motor abierto
      frente a DIgSILENT dentro de la tolerancia de RF-6, o con su causa. (RF-26, RF-29, RF-31; cierra con la 114 T53)
      Hecho cuando: la web deja `comparacion.json` de Pisco para el flujo por fases y para cada estudio de restricción
      implementado, con su máximo y RMSE de la diferencia.
