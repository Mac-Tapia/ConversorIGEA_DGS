# Plan — Spec 082

## Módulos

- `src/convertersmartgrid/adaptadores/oraculo.py` (RF-1 a RF-11): `red_pandapower(..., por_fases=)` deja de saltarse
  elementos, añade los bancos y prepara las secuencias; `tiene_fases`, `_ejecutar`, `_tensiones`,
  `_p_fuente`, `_carga_lineas` y `_carga_trafos` reúnen la diferencia entre los dos flujos, para que
  `validar`, `validar_unida` y la corrección usen la misma lógica.
- `tests/test_oraculo_por_fases.py` (RF-1 a RF-13).
- `docs/regresiones/` (RF-13): la ficha entra al rebasar sobre `integracion/065`, donde nace esa carpeta (spec 081).

## Decisiones

- **`runpp_3ph` de pandapower**, no un barrido por fases propio: ya es dependencia y, medido en TI09 y
  C+æ02, queda cerca de DIgSILENT. Descartado el propio porque duplicaría un motor y su mantenimiento.
- **Todos los tramos son trifásicos en pandapower**, que no tiene conductores ausentes. Un tramo
  monofásico solo lleva corriente en su fase: la caída sale de la impedancia propia, (Z0 + 2·Z1)/3.
  El contraste de RF-14 lo mide.
- **Una SED de n fases, YNyn de 3/n su potencia**: pandapower solo tiene trafos de tres columnas. Así
  cada fase conserva su potencia y su corriente nominal, y pasa la secuencia cero. Descartado colgar la
  carga en media tensión, porque omitiría el transformador (RF-6).
- **Un tramo imposible, conexión con error**: se calcula el resto y el error impide el OK. Antes, un
  solo tramo así dejaba sin calcular todo el alimentador.
- **`validar(comparar=False)` en la bisección**: el flujo de comparación no decide nada allí (RF-8).
- **El equilibrado sigue siendo el flujo de la red toda trifásica**: da lo mismo y es más rápido.

## Ampliación del 2026-12-03: el gemelo por fases (RF-16 a RF-30)

- `dominio/concordancia_oraculo.py` (RF-17, RF-18): filas de 087:RF-17, conjunto congelado con huella, Wilson y falsos
  factibles por alimentador. Prueba real con `CSG_CONCORDANCIA_OBRAS` (fichero congelado o carpeta con
  `variantes_medidas.jsonl`); sin ella se omite.
- `dominio/fases_grafo.py` y `tools/digital_twin_snapshot_pf.py` (RF-19, RF-29): las letras salen de `ElmTerm.phtech` y de
  `StaCubic.it2p1..3` (los mismos atributos que escribe `dgs.py`, 054:RF-3), desde las barras trifásicas; Z0 de
  `TypLne.rline0/xline0`; conexión de `TypTr2.tr2cn_h/l`; carga por fase de `plinir/s/t` con `i_sym`, o `plini` repartida.
  Las potencias medidas pasan a `m:Psum`/`m:Qsum` y `u_medida` a la mínima de `m:u:A/B/C`. La versión del grafo no cambia:
  un grafo sin letras sigue enseñando al PINN y se calcula equilibrado con aviso (RF-20).
- `adaptadores/digital_twin/flujo_fases.py` (RF-21 a RF-23): `DatosFases` en la `Muestra`, `pgm_fases` y `resolver_red`,
  el único punto que elige el flujo del gemelo. Cada arista dirigida es una línea de PGM con el doble de su impedancia (las
  dos de la rama dan la suya sin emparejarlas) y su relación como el π de `SistemaMallado`; la secuencia cero pasa por las
  líneas y por las estrella-estrella, y una D-YN la pone a tierra en su baja.
  Descartado: OpenDSS como motor (más lento y un proceso por circuito); queda como referencia exacta en las pruebas.
- RF-24 a RF-28: `adaptadores/optimizacion_oraculo.py` (`Oraculo.medir`, la corrección de 098:RF-30 y la subred por
  alimentador), tras integrar `oraculo/precision-087`; `digital_twin/evolutivo.py` (bancos del PIDE).
  Hecho el 2026-12-03: `medir` = `_pedido` (red y demanda; la existente sigue el reparto de fases leído y lo nuevo va por
  igual en las fases de su barra) + `resolver_red` + `_medida` (la carga de cada línea con `i_ramas`, la fase más cargada);
  `medir_lote` agrupa los pedidos por red y los resuelve con `pgm_fases_lote` (un modelo, `update_data` de las cargas,
  `threading`; un escenario que no converge sale sin converger y los demás siguen). La `k` de 098:RF-30 se calcula con
  `medir`, así que con fases sale del mismo flujo (RF-27). Con fases, la PINN no sustituye la tensión (aprendió del
  equilibrado). `evolutivo` (bancos, maniobras, consigna, con su `consigna` también por fases) por `resolver_red`.
- RF-29 en tools/: `cargas_pf.u_minima_de_fases` y `tensiones_de_fases` (la mínima y la máxima por fase; sin `m:u:A/B/C`,
  `m:u`), y `m:Qsum` en `obras_pf` (la Q de la troncal que ubica los bancos) y `pit_pf`.

## Ampliación del 2026-12-06: lo que aprende la PINN (RF-33 a RF-46)

- `adaptadores/digital_twin/oraculo.py` (RF-33 a RF-37, RF-44 a RF-46): campos nuevos de `Entrenamiento` (`lote`,
  `normalizar_objetivo`, `objetivo_media`, `objetivo_desviacion`, `peso_adaptativo`, `alfa_peso`, `cada_peso`,
  `fichas_sed`) con los valores de antes por defecto, para que un `modelo.json` sin ellos se abra y se reproduzca como se
  entrenó (RF-37). El lote es la unión disjunta de sus grafos (`juntar_lote`, como el `Batch` de PyG) y sus términos son la
  media por grafo (`terminos_del_lote`): con un grafo por lote el bucle es el de antes. El objetivo normalizado divide el
  término de datos por la varianza de V_DIgSILENT − V_física del entrenamiento (`normalizacion_objetivo`); la media se
  guarda con la desviación, pero en el cuadrado de una diferencia se cancela. La red sigue siendo física + 0,1·tanh(·):
  la corrección nula sigue siendo la física (045:RF-15). El peso adaptativo (`peso_adaptativo`) es el algoritmo 1 de
  Wang, Teng y Perdikaris (2021) con el término de datos como el que no se pondera.
  Descartado: normalizar la salida de la red (v = base + μ + σ·salida), porque la corrección nula dejaría de ser la física.
- `adaptadores/digital_twin/rasgos.py` (RF-39 a RF-42, RF-44): los rasgos de `csg2` (17 por nodo, 11 por rama), con su
  indicador de «sin dato»; la SED es la barra de baja tensión (≤ 1 kV, IEC 60038) de un transformador; su potencia sale de
  `strn` del tipo o de la corriente nominal y la tensión de alta de la rama; sus pérdidas, de `pfe` y `pcutr` del tipo o de
  las fichas (`fichas_del_perfil`: las del perfil antes que las de la NTP del conversor, interpoladas en log-log entre dos
  potencias de la tabla y nunca fuera de ella). Las fichas viajan en `Entrenamiento.fichas_sed`: Colab no tiene el perfil.
  Descartado: leer el perfil al predecir, porque el mismo modelo daría otros rasgos en otro equipo.
- `tools/digital_twin_snapshot_pf.py` (RF-43): `tipo` en cada `ElmTr2` y `ElmLne` con los atributos del catálogo de la
  115 que se leen. La versión del grafo no cambia: un grafo sin `tipo` saca la potencia de la corriente nominal y las
  pérdidas de las fichas.
- `tools/digital_twin_entrenar.py` y `aplicacion/entrenamiento_remoto.py` (RF-38): `--lote`, `--normalizar-objetivo`,
  `--peso-adaptativo` y `--arquitectura` con `--solo-entrenar`; la GPU grande los pide en `AJUSTES_GPU_GRANDE`.
- Pruebas en la CPU, con grafos sintéticos pequeños y sin entrenar: `tests/test_pinn_entrenamiento_lotes.py` y
  `tests/test_pinn_rasgos_csg2.py`; el modelo `csg` de RF-46 está congelado en
  `tests/fixtures/digital_twin/pinn_csg_anterior.json`, generado con el código de `ee217769`.

## Ampliación del 2026-12-06: el control Volt/VAR en el gemelo (RF-80 a RF-87)

- `tools/digital_twin_snapshot_pf.py` (RF-80 a RF-82): `posicion_efectiva` en la `toma` de cada `ElmTr2` (`c:nntap`) y
  de cada `ElmVoltreg` (`c:nntap1`), `escalon_efectivo` (`c:ncapa`) y `q_efectiva_mvar` en cada banco, y la barra con
  la Q de ese escalón. Sin el control en el flujo (`ntrcn`, `iopt_at`, `iopt_asht` apagados) lo escrito es lo efectivo;
  con él y sin resultado legible, `None`. El regulador con tipo es rama: barras por `GetNode` o por sus cubículos
  (`bush`/`busl`, como `tools/escanear_alimentador_pf.py`), X = uk·Un/In por fase con el `uk` por defecto del oráculo
  de la conversión (082:RF-15), R = pcu/In², toma en el lado de carga con paso `pcReg/(ntapmax − nntap0)`. Sin tipo, sigue
  «no representado». Los nombres de los atributos de resultado los confirma T25.
- `contratos_fisicos.py` (RF-83 a RF-87): `VERSION_GRAFO = 4` y `VERSIONES_GRAFO = (3, 4)`; el bloqueo de `iopt_at` y
  `iopt_asht` solo para lo que no trae su estado efectivo; `posicion_de_toma`, `mover_toma`, `controles_volt_var` y
  `version_compatible`. Descartado: invalidar la 3 al subir la versión, como se hizo con la 2. La 4 solo añade campos y
  la campaña del 06-12 se capturó con la 3.
- `oraculo.py`, lo mínimo: `_factor_toma` calcula con `posicion_de_toma`. `Muestra.volt_var` cuenta lo que la 3 no veía y
  viaja en el grafo rehecho. `por_que_no_ensena` admite las dos versiones y `motivos_de_dominio` usa `version_compatible`:
  el modelo en uso (versión 3) sigue juzgando las redes de la 4 sin control Volt/VAR.
- `masac_entorno.py` (RF-87): las acciones de toma mueven la posición efectiva con `mover_toma`.
- Pruebas: `tests/test_gemelo_volt_var.py` con el doble de DIgSILENT (`fake_pf`), grafos sintéticos y, con
  `CSG_RED_SISTEMA`, el grafo real de la versión 3 con la misma muestra que su copia en la 4.

## Ampliación del 2026-12-06: la PINN por alimentador (RF-56 a RF-64)

- `adaptadores/digital_twin/subred.py` (RF-56 a RF-59, RF-64): `cortes` reconoce los alimentadores con
  `madrl_obras.zonas_por_alimentador` (el primer acoplador al bajar desde la fuente, 074:RF-11) o, en un grafo rehecho de
  una muestra, con los cortes que lleva en `alimentadores`; `subred` deja las barras del alimentador y la de su SET como
  fuente equivalente, sin lo que inyecta el sistema en ella; `muestras_por_alimentador` da una muestra por alimentador con
  la tensión de DIgSILENT en su SET, su familia (la del episodio con la cabecera) y la huella del sistema en `Muestra.red`,
  y el motivo de los que no entran. Descartado: la fuente a 1,0 p.u. o con la consigna del sistema, que no es un dato del
  episodio; y el camino hasta la fuente (`madrl_obras.subred`), que no da tamaños parecidos entre redes.
- `adaptadores/digital_twin/oraculo.py` (RF-60 a RF-63): `Entrenamiento.muestra` (`sistema` por defecto); el reparto de
  siempre por episodio y, después, `_expandir` corta entrenamiento, validación y calibración en `entrenar`, `reproducir`,
  `examinar_colab` y `entrenar_colab`; la prueba sigue entera. Descartado: repartir por alimentador, que en un sistema
  con su propia prueba (027:RF-68) dejaba alimentadores del mismo flujo de DIgSILENT en entrenamiento y en prueba.
  `OraculoPINN.predecir` de un modelo por alimentador predice cada subred con la tensión de la física en su SET y deja la
  física en las barras de ningún alimentador; `muestra_de_episodio` guarda los cortes para el grafo rehecho de la prueba.
- `aplicacion/entrenamiento_remoto.py` y `tools/digital_twin_entrenar.py` (RF-63): `--muestra alimentador` en los
  ajustes de la H100, con lotes de 32.
- Pruebas: `tests/test_pinn_subred.py`, sintéticas en la CPU sin entrenar, y la de RF-64 con `CSG_RED_SISTEMA`.

## Ampliación del 2026-12-06: más familias reales para la PINN (RF-90 a RF-98)

- `adaptadores/digital_twin/matriz_familias.py` (RF-90 a RF-98): `matriz_familias` arma los estados (intacto, cada
  maniobra cerrada de `maniobras_del_grafo` y cada obra de `obras_de_la_escalera`) por los factores del hipercubo de la
  027:RF-4; `Variante.escenario()` es lo que viaja en el plan y queda en `accion.escenario`; `huella_de_variante` lleva
  `VERSION_REPARTO` y es `None` sin maniobra ni obra; `preseleccionar` usa `oraculo.incertidumbre_de_escenarios` sobre el
  estado de cada familia o, sin modelo, `flujo_fases.resolver_red_lote` (082:RF-25) con la demanda lineal en el factor
  (dos muestras por estado), y reparte por rondas, una variante por familia en cada ronda; `contar_red` cuenta sin flujo.
  Descartado: añadir campos a `escenarios.Escenario`, porque otro trabajo cambia ese módulo y su `clave` es la de los
  episodios guardados.
- `adaptadores/digital_twin/escenarios.py` (RF-94, RF-95): `familia` añade la huella de la variante solo si la hay; la de
  un episodio sin ella es la de antes, así que `herencia_independiente` sigue acreditando los modelos anteriores.
  Descartado: cambiar la familia de todos los episodios a la versión 2, porque los modelos anteriores perderían la
  genealogía y se ajustarían desde cero.
- `tools/escenarios_pf.py` (RF-91, RF-92): con `solo_tramos` devuelve también `maniobras` (interruptores de cubículo de
  los tramos y acopladores de los alimentadores, que el grafo no trae); un escenario abre sus `maniobras_abiertas` por
  `on_off` y las restituye; uno con `obra` va en su propia copia, donde `obras_pf.aplicar` la construye con `evaluando`
  en el caso de los escenarios. Descartado: deshacer la obra en la misma copia, porque el regulador mueve cubículos y
  la copia aparte ya es lo que garantiza que el proyecto del operador no se toca.
- `presentacion/web/services.py` (`gemelo_aprender`): la matriz con las maniobras de la copia y las obras del espacio de
  esos alimentadores, preseleccionada, en lugar de `escenarios.matriz` (que abría tramos).
- Pruebas: `tests/test_pinn_familias_matriz.py`, puras, contra `fake_pf` y con el grafo real de `CSG_RED_SISTEMA`.

### Examen por familia y conforme por familias (RF-47 a RF-55, T19)

- `adaptadores/digital_twin/oraculo.py`: `metricas_extendidas` predice una vez cada episodio con cada modelo (candidato,
  física y modelo en uso) y da, en el conjunto y por familia, `p95_*`, `max_*`, `vmin_*` y `carga_*` (RF-47 a RF-49);
  `metricas_por_familia` y `metricas_de_prueba` las añaden a las de antes. La cargabilidad de DIgSILENT viaja en
  `Muestra.cargabilidad` (`cargabilidad_de_flujo`), y la del modelo se calcula como en `estado_electrico`. La evaluación
  guardada es la versión 2 (`ESQUEMA_EVALUACION`); `leer_evaluacion` lee la 1 con lo nuevo a `None` (RF-51).
- `aplicacion/evaluacion_modelos.py` (RF-50): `PoliticaDeError.comparaciones`, triples (métrica, referencia,
  obligatoria) con la tolerancia del error medio; `politica_pinn` pide `p95_v` frente a `p95_fisica` (obligatoria) y
  `p95_activo`. Sin comparaciones, la huella de la política es la de antes.
  Descartado: exigir una mejora estricta del percentil 95 frente a la física, porque la del error medio por familia es con
  la tolerancia de 1,05; la cola se juzga con la misma regla para que «también» signifique lo mismo.
- `informe_conforme` (RF-52 a RF-55): `puntuaciones_por_familia` (el máximo de |e|/(σ+ε) de cada familia, Dunn,
  Wasserman y Ramdas, 2023) y su cuantil (`cuantil_familia`); publicable solo con ⌈(g+1)·cobertura⌉ ≤ g. El cuantil de las
  barras se queda para negar (027:RF-13). `semiancho_conforme` da el intervalo de la familia si la cobertura es
  publicable; `leer_conforme` abre un modelo de la versión 1 como estaba.
  Descartado: jackknife+ o CV+ por familias en la puerta, porque reajustan la red por pliegue (ver «Fuera de alcance»).

## Ampliación del 2026-12-06: la PINN por fases, `csg3f` (RF-69 a RF-79)

- `adaptadores/digital_twin/pinn_fases.py` (RF-69 a RF-75, RF-78, RF-79): la arquitectura aparte, para no tocar `csg` ni
  `csg2`. Base: `flujo_fases.resolver_red` en el grafo de la muestra; si no converge, la equilibrada repetida en las tres
  fases, y si tampoco, el `ModeloMallado` de siempre. 20 rasgos por nodo (los 5 de `csg`, la base de las tres tensiones y
  ángulos, la presencia de cada fase y su P y Q) y 6 por rama (Z1, Z0, corriente nominal y paso de la secuencia cero);
  seis salidas por barra (|V| y θ de cada fase, θ relativo a 0, −120° y +120°), la corrección multiplicada por la presencia
  y la capa final a cero (la corrección nula es la base por fases, 045:RF-15). La física por fase es
  `Y_abc = y1·I + (y0 − y1)/3·J` por rama, con la secuencia cero sin la relación de tomas como en power-grid-model, y el
  balance por fase multiplicado por 3, para que en una red equilibrada sea el `residuo` de siempre (RF-71). La etiqueta de
  la puerta es la mínima de las fases presentes y solo cuenta si todas tienen su medida (RF-72, RF-74).
- `adaptadores/digital_twin/oraculo.py`: solo enganches por `ARQUITECTURA_FASES` (`_parametros`, `_red`, `_tensores_de`,
  `_item`, los términos de la física, `predecir`, `_muestras`, `_preparar_ajuste`, `leer_paquete_colab`,
  `entrenar_colab`, `examinar_colab`) y dos campos nuevos al final de `Muestra` (`v_fases`, `base_fases`) con `None` por
  defecto; `preparar_colab` añade `tensiones_fases` a la fila. `fallos_de_corriente` usa la corriente de la fase más
  cargada cuando la predicción la trae.
- `adaptadores/digital_twin/flujo.py` y `flujo_fases.py`: `Solucion.theta_fases`, el ángulo de cada fase.
- `tools/digital_twin_snapshot_pf.py` (RF-76): `m:u:A/B/C` de cada terminal en `tensiones['fases']`, en el orden local
  del terminal; la fase local k se toma como la k-ésima letra de la barra (por comprobar en DIgSILENT, T24).
- `tools/digital_twin_entrenar.py`: `--arquitectura csg3f` y `--preparar-colab` con la arquitectura pedida (RF-78).
- Descartado: una variante `csg3f` en `aplicacion/entrenamiento_remoto.py`, porque `AJUSTES_GPU_GRANDE` fija `csg2`, el
  paquete por fases tiene otros episodios y particiones, y una familia nueva pide su celda en el cuaderno (T24).
  Descartado: el multigrafo de fases en el paso de mensajes (un nodo por fase, PowerFlowMultiNet): con tres salidas
  enmascaradas por barra el grafo es el mismo de `csg` y los lotes también.
- Límites conocidos: «mejora al flujo físico» de la puerta compara con el `ModeloMallado` equilibrado sobre el grafo
  rehecho, y `elegir_exponente` sigue con la física equilibrada.

## Ampliación del 2026-12-06: OpenDSS por fases y la elección del motor (RF-99 a RF-105)

- `adaptadores/digital_twin/flujo_fases.py` (RF-99, RF-100): `dss_fases` y `dss_fases_lote`, con la misma entrada y la
  misma `Solucion` que `pgm_fases`. Los dos motores arman la misma red con `_pi_de_aristas` (sacado de `_modelo`, sin
  cambiar lo que ve power-grid-model): cada arista dirigida es una línea con el doble de su impedancia y su π exacto. La
  diferencia es la que pidió el usuario: en OpenDSS cada rama lleva solo sus fases (`DatosFases.ramas`, de las letras de
  la rama, RF-19, o las comunes de sus dos barras), con la matriz de fases de Kersting (propia (2·Z1 + Z0)/3, mutua
  (Z0 − Z1)/3); con `r1`/`x1` OpenDSS deja fuera la vuelta por tierra de una línea de una fase (RF-23). Las cargas van
  fase-tierra en su fase (modelo 1, 5 o 2 por el exponente, `vminpu` 0,05 para que la potencia constante no pase a
  impedancia a 0,95 p.u.); lo que va a tierra de una barra trifásica, como estrella (Y0) más triángulo (Y1 − Y0), la
  misma secuencia que el `shunt` de power-grid-model; en una de una o dos fases, un tercio de Y1 por fase. Base de 1 kV
  y 1 MVA, como `pgm_fases`: la corriente de fase base es `I_BASE_A`. Una fase que la barra no tiene es `nan` en
  `v_fases`, y `v` es la peor de las presentes. Un contexto de OpenDSS por hilo (`DSS.NewContext`), porque la web
  resuelve en varios hilos. El lote arma el circuito una vez con las cargas de todos los escenarios y cambia sus kW y
  kvar por `Loads.idx`.
  Descartado: los transformadores como `Transformer` de OpenDSS (con sus conexiones D-YN): la diferencia medida dejaría
  de ser solo la de las fases de las ramas, y power-grid-model no los tiene (issue 1691).
- `resolver_red` y `resolver_red_lote` (RF-101 a RF-103): `motor_por_fases(pedido)`: el pedido (el perfil), si no
  `CSG_MOTOR_FLUJO` cuando nombra un motor por fases (`pgm`, `dss`, `auto`; `newton` o `zbus` son de `resolver_con` y
  aquí no cuentan) y si no `MOTOR_POR_DEFECTO` (`pgm`, RF-105). Un pedido desconocido es un `ValueError`. Sin el motor
  pedido, el otro, y sin ninguno el Z-bus, con su aviso; `auto` pasa también a OpenDSS si power-grid-model no converge.
  `Solucion.motor` y `Medida.motor` dicen quién resolvió (RF-102). `Oraculo.motor_fases` lo lleva a `medir`,
  `medir_lote` y `con_set_nueva`; la escalera de la web lo toma de `escalera.motor_oraculo`.
  Descartado: que el de por defecto sea `auto` con paso a OpenDSS cuando power-grid-model no converge: en la escalera
  «no converge» es una respuesta (la variante no cabe), y cambiaría veredictos sin la medición de RF-104.
- `tools/comparar_motores_fases.py` (RF-104): con un `grafo.json` o una lectura del gemelo (`gemelo_lectura_*.json`,
  que trae `flujo.tensiones.fases` de DIgSILENT). La demanda es la del oráculo de obras (087:RF-66); la carga de las
  ramas, la de `Oraculo.medir` sin la corrección con lo medido (098:RF-30), que se calcula con el propio motor y borraría
  la diferencia. El grafo de `CSG_RED_SISTEMA` (Pisco, del 2026-12-01) no trae letras de fase: la herramienta lo dice y la
  medición se hace con la lectura del gemelo de Pisco del 2026-12-06, que sí las trae.
- Medición en Pisco (2026-12-06): ver `tasks.md`, T29, y el informe en
  `<repositorio>/datos/registros/puertas/puertas_0612/norma/motores/`.

## Pruebas

- Sintéticas con `ExportSpec` sorteado y las dos disposiciones (`reducido`, `completo`).
- Modelos reales de cada empresa contra el flujo desequilibrado de DIgSILENT (RF-14), por la web y el arnés.
