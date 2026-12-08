# Plan — Spec 111

Lee: `docs/constitution.md`, `specs/111-editor-electrico-sobre-el-plano-gis/spec.md` y sus «Decisiones (2026-11-14)».
El 2026-12-07 se añade el unifilar con React Flow y ELK (RF-35 a RF-39): sección «Unifilar con React Flow y ELK».
Contexto de la auditoría G0, que no se rehace: `D:/csg/G0_PLAN_MAESTRO/B/B_FILAS_BP.md` (BP-10, BP-11),
`A/G0_FRONTEND_AS_IS.md`, `A/G0_UX_RUTAS_Y_WIREFRAMES.md` (W1) y `A/G0_CONTRATOS_API_DATOS.md` §4 (identificadores).
Base leída: `trabajo/plan-maestro-specs@51895566`.

## Contexto técnico

Lo que ya existe y se reutiliza (comprobado en el código):

- **Vértices de la fuente.** `batch.py:172,200` escribe `<alimentador>_geography.json` con
  `geography.write_geography_manifest`; `geography.geography_to_dict` guarda por tramo `from_node`, `to_node` y `path`
  completo en WGS84, y por alimentador `source_crs` y `target_crs`. El DGS lleva el GPS entero (`dgs.py:1277-1299`);
  solo el conector del diagrama se recorta. Es la geometría que pinta el plano (RF-1).
- **Custodia de la fuente.** `web/source_runs.py` (`create_source_run`, `verify_source_files`): `run_id` inmutable y
  SHA-256 de cada fichero. Da la base de la revisión de la red y de la prueba «el hash de los vértices de la fuente
  coincide antes y después».
- **Nombre en DIgSILENT.** `dgs.py:97` `_loc_name` (privado; se usará su nombre público `dgs.nombre_en_pf`, T3) da el `loc_name` de cada barra (`node_id`) y tramo (`section_id`).
  El DGS no lleva el código de origen en otro campo (`chr_name=''`), así que el cruce código ↔ nombre se calcula con
  esa misma función, nunca con una copia.
- **Origen y calidad del dato.** `reconstruction.py` (`ReconstructionDecision`: valor original, valor aplicado,
  `EvidenceLevel`, regla, motivo, confianza), `geography.validate_geography` y `reglas.auditar_completitud` (RF-3).
- **Modelo.** `model.py` (`FeederModel`, `Line`, `SwitchingDevice.on_off`, `CapacitorBank`), construido siempre por
  `reglas.preparar_dataset` y `reglas.aplicar_reglas` (P5). `fases_red.py` da las fases de cada tramo.
- **Motor abierto.** `oraculo.py` (`red_pandapower`, pandapower ya en `requirements.txt`) calcula la misma red que el
  DGS, sin licencia. Hoy solo devuelve agregados (`InformeOraculo`); falta el resultado por elemento.
- **Resultados de DIgSILENT.** `tools/estudios_pf.py:306` `geografia()` guarda por barra `[nombre, lat, lon, u_pu, kv]`
  y por tramo `[nombre, [[lat, lon]…], carga_%, bus1, bus2, tipo, km]`; los lee `web/services.py`
  (`_ultimo_estudio`). `mapa_informe.py` los pinta en PNG con las bandas del perfil.
- **Límites.** `estudios_pf.limites_de_perfil`, `violaciones` y `diferencia` (011:RF-32 a RF-35): el umbral sale del
  perfil de empresa; sin perfil, ±5 % y 100 %, y se dice.
- **Mapa en la web.** `web/mapa_cargas_api.py` + `mapa_cargas.pagina_del_mapa` + `frontend/src/features/powerfactory/
  MapaCargas.tsx`: página Leaflet generada por el servidor, con el Leaflet propio de `recursos/leaflet/`
  (`preview._recurso_leaflet`, huellas en `preview.HUELLAS_LEAFLET`), servida con `preview.politica_pagina_generada()`
  (CSP `sandbox allow-scripts`, sin `connect-src`) en un `iframe sandbox`, y fondos solo con la salida `teselas`
  (`preview.guion_de_fondos`, `salidas_red.salida_permitida`). Es el patrón que se amplía (decisión 4 de G1).
- **Estudio en DIgSILENT sin dejar rastro.** 011:RF-136 en `tools/estudios_pf.py` (variación temporal del conversor con
  su marca, 086:RF-87, borrada al terminar), `pf_estado.py` (foto y restitución, 064), `tools/casos_pf.py` (casos por
  marca), `powerfactory_binding.py` (vínculo proyecto ↔ ejecución de la fuente) y el doble `tests/fake_pf.py`.
- **Cola y API.** `web/jobs.py` (carriles `engine` y `powerfactory`, WebSocket con `since`), módulos de rutas con
  `registrar_rutas_*` montados con dos líneas en `web/app.py` (como `mapa_cargas_api`, `evolucion_fijas_api`),
  contratos en `web/api_contract.py`, `tools/generar_contrato_api.py` y `frontend/src/api/esquema.ts`.

**No se tocan** (son del integrador f9 mientras corrige H1–H14): `web/services.py`, `pide_economia.py`,
`adaptadores/entrada/vnr/**` y `catalog_resolution.py`. **Corrección del implementador (2026-11-14):** el plano NO
importa nombres privados de otro módulo (`services._ultimo_estudio`, `services._guion_pf`). Lo prohíbe
`tests/test_capas.py::test_no_quedan_nombres_privados_entre_modulos`, y es justo el patrón de `mapa_cargas_api.py`
que tiene hoy la rama en rojo (G0, BP-30). Antes de T1 se pide a f9 que exponga en `web/services.py` dos funciones
públicas (`ultimo_estudio`, `guion_pf`), o que las mueva a un módulo de aplicación. Hasta entonces, el plano usa solo
`carpeta_de`, que es pública. El catálogo se lee con `catalog.py`.

## Diseño por partes

| Parte | Ficheros | Cubre |
| --- | --- | --- |
| Identidad y revisión de la red: cada elemento por su código de la fuente; cruce código ↔ `loc_name` con `dgs.nombre_en_pf` (función pública que añade la T3 en `dgs.py`, igual a `_loc_name` y sin cambiar ningún DGS; ningún módulo importa el nombre privado), con aviso si dos códigos dan el mismo nombre; huella de revisión = SHA-256 del `run_id` y de los `<alimentador>_geography.json` elegidos | nuevo `src/convertersmartgrid/adaptadores/plano_red.py` | RF-2, RF-11 |
| Vista del plano: por alimentador, todos los vértices de su fuente sin simplificar; por elemento, dato original, lo deducido con su regla y motivo (`ReconstructionDecision`) y su estado de calidad (`validate_geography`, `auditar_completitud`); dobles ternas como elementos distintos en el mismo trazo; alimentador sin coordenadas listado y sin pintar | `plano_red.py` | RF-1, RF-2, RF-3 |
| Variación del plano: maniobras, tramos nuevos (vértices tal como se dibujaron, longitud GIS geodésica con `pyproj.Geod` y longitud eléctrica aparte) y equipos insertados; diario de ediciones con versión, deshacer y rehacer hasta confirmar; guardado atómico (`util.write_json_atomic`) en `<espacio>/variaciones_plano/`; la revisión de la red de partida va dentro | nuevo `src/convertersmartgrid/aplicacion/variacion_plano.py` | RF-4, RF-5, RF-9, RF-15 |
| Reglas de la edición, en el servidor: dos tramos solo se unen por un nodo o un equipo comunes, nunca por cruzarse; ajuste de un extremo a un nodo cercano como propuesta con su distancia, aplicada solo al confirmar (radio `editor_ajuste_m` del perfil, en `perfil_esquema.py`; sin perfil, 5 m, y la propuesta lo dice); validación de tensión, fases y conexión de un equipo insertado, con la lista de lo que falta | `variacion_plano.py`; `perfil_esquema.py` (clave nueva) | RF-6, RF-7, RF-8 |
| Resultado por elemento con el motor abierto: función pública nueva `oraculo.resultados_por_elemento(model)` (tensión por barra, corriente y carga por tramo y estado de cada equipo, con los códigos de la fuente); la variación se aplica a una copia derivada del `FeederModel` (`dataclasses.replace`), nunca al dataset ni a la geografía | `oraculo.py` (función nueva); nuevo `src/convertersmartgrid/adaptadores/resultados_plano.py` | RF-10, RF-11, RF-17, RF-18 |
| Capas de resultados: magnitud, unidad, banda, umbral del perfil (`estudios_pf.limites_de_perfil`), caso, revisión y motor; un incumplimiento lleva texto, icono, valor y umbral además del color; los resultados de DIgSILENT de 4.2 se traducen por el cruce de identidad; nada se pinta si el caso no convergió o si la revisión no coincide, y se dice por qué con los mensajes del motor | `resultados_plano.py` | RF-10, RF-11, RF-13, RF-18 |
| Comparación de dos casos por elemento (valor A, valor B, diferencia y banda), con aviso si los motores son distintos | `resultados_plano.py` | RF-12, RF-19 |
| Guion de DIgSILENT: aplica la variación en una variación temporal del conversor con su marca dentro de una copia del caso elegido (y en una copia del escenario de operación si lo tiene activo), corre `ComLdf`, lee con `tools/estudios_pf.geografia`, borra lo temporal y compara la foto de `pf_estado` | nuevo `tools/variacion_plano_pf.py` | RF-4, RF-10, RF-17 |
| Elección del motor: DIgSILENT si hay licencia (`health.capabilities`) y el proyecto está vinculado a esta ejecución de la fuente (`powerfactory_binding`); si no, el motor abierto. El resultado guarda cuál fue | `resultados_plano.py` | RF-17, RF-18 |
| API: `GET …/plano` (vista), `GET …/plano/pagina` (HTML), `GET/POST/PATCH …/plano/variaciones[/{id}]` con versión (`409` si la versión o la revisión de la red cambiaron), `POST …/deshacer`, `…/rehacer`, `…/confirmar`, `POST …/estudiar` (trabajo en `engine` o en `powerfactory`), `GET …/plano/resultados` y `…/comparar`. Toda regla eléctrica vive aquí, no en el navegador | nuevo `src/convertersmartgrid/presentacion/web/plano_api.py` (`registrar_rutas_plano`); contratos en `web/api_contract.py`; **cableado mínimo, pactado con el integrador**: dos líneas en `web/app.py`, como `mapa_cargas_api` | RF-4, RF-9, RF-15, RF-17 |
| Página del plano generada por el servidor: Leaflet propio con lienzo (`preferCanvas`), capas por vista (tramos, SED, maniobras, cargas, resultados), nivel de detalle solo gráfico y reversible (`smoothFactor` al alejar; los datos siguen enteros), leyenda, tokens claro/oscuro con `prefers-color-scheme`, sin fondo si la salida de teselas está apagada; mensajes `postMessage` validados con el padre (seleccionar, resaltar, capa, propuesta) | nuevo `src/convertersmartgrid/adaptadores/pagina_plano.py` (reutiliza `preview._recurso_leaflet`, `politica_pagina_generada`, `guion_de_fondos`) | RF-1, RF-2, RF-10, RF-13, RF-14 |
| Pestaña «Plano de la red» en la web: plano en `iframe sandbox`, buscador por código, inspector, ediciones pendientes con deshacer y rehacer, tabla enlazada y virtualizada, capas, caso y comparación; anuncios `aria-live`; todo con teclado (trazar un tramo eligiendo nodo de origen y de destino y pegando los vértices; mover un extremo editando sus coordenadas o eligiendo la propuesta en una lista) | nuevos `frontend/src/api/plano.ts`, `frontend/src/features/plano/{PlanoRed,InspectorElemento,EdicionesPlano,TablaElementos,CapasResultados}.tsx`, `mensajesPlano.ts`, `textosPlano.ts`; `frontend/src/app/App.tsx` (una pestaña más en `TABS`) | RF-2, RF-3, RF-9, RF-13, RF-14, RF-15, RF-16 |
| Unifilar con React Flow y ELK (2026-12-07): nodos y aristas desde la vista del servidor, grafo de ELK con la cabecera primero, disposición en un trabajador guardada por vista, trazo por fases de la fuente, valores por fase de las capas y respaldo a la vista simple de RF-23. Ninguna regla eléctrica en el navegador; ver «Unifilar con React Flow y ELK» | nuevos `frontend/src/features/plano/{UnifilarFlujo.tsx,logicaUnifilarFlujo.ts,disposicionElk.ts,elkTrabajador.ts}`; `PlanoRed.tsx` (cambia `UnifilarRed` por `UnifilarFlujo`, que lo conserva dentro como respaldo); `textosPlano.ts`; `app/main.tsx` (estilos de React Flow); `frontend/src/shared/styles.css` (el contenedor del esquema, los trazos por fases y la leyenda); `frontend/package.json` y `frontend/package-lock.json` | RF-35, RF-36, RF-38, RF-39 |
| Valores por fase en el resultado y en las capas: `oraculo.resultados_por_elemento` añade `u_pu_fases` por barra y `carga_pct_fases` por tramo cuando el flujo fue por fases; `resultados_plano.capas` da `por_fase` (fase, valor, banda) con los mismos límites del elemento; contrato `api_contract.ValorFaseRespuesta` y `ElementoCapaRespuesta.por_fase` | `oraculo.py` (`_por_fase`), `resultados_plano.py` (`_con_fases`), `web/api_contract.py`, `frontend/src/api/esquema.ts` regenerado, `frontend/src/api/plano.ts` (el tipo `ValorFase`, que leen `logicaUnifilarFlujo.ts` y `UnifilarFlujo.tsx`) | RF-37 |
| Validador de la compilación: `runtime._referencias_js` ya no toma por recurso el texto de un mensaje del código | `presentacion/web/runtime.py` | 065:RF-3, 111:RF-39 |
| Arnés e2e en navegador real | recorridos en `frontend/e2e/` con la dependencia de desarrollo de T0c, sin paquete aparte (`playwright.config.ts`, `preparar.mjs`, `web_de_prueba.py`, `sin_red.ts`, `linea_base.spec.ts`, `medicion_plano.spec.ts`, `plano.spec.ts`); ver «Aclaración T1» | RF-1, RF-10, RF-12, RF-13, RF-14, RF-16 |

Cada fichero nuevo entra en `CODIGO_FUENTE.md` con la spec 111 y su subsistema en `docs/architecture/subsistemas.json`
en la misma tarea que lo crea (`tests/test_inventario.py`, spec 009 y 090); el guion responde a `--help` sin DIgSILENT.

## Decisiones

- **Se amplía el Leaflet de `MapaCargas`** (decisión 4 de G1): una página generada por el servidor con el Leaflet propio,
  en un `iframe sandbox`, igual que `mapa_cargas.pagina_del_mapa`. Descartado: el prototipo deck.gl de
  `D:/csg/s35772b80/agente_web/parte2/mapa_proto`, porque añade una dependencia y su licencia (086:RF-21), y sus
  149 ms con 220 alimentadores no se han medido aquí. Solo entra si la medición de T2 con todos los alimentadores de una
  entrega sorteada demuestra que Leaflet con lienzo no cumple el presupuesto; entonces se cambia la página, no la API.
- **El mapa no comparte origen con la web.** Los nombres vienen de la entrega: con `sandbox` sin `allow-same-origin` y
  sin `connect-src`, un nombre con código dentro no alcanza la API. La página y la pestaña hablan por `postMessage`; la
  pestaña acepta solo mensajes de `iframe.contentWindow` con un esquema cerrado (`mensajesPlano.ts`). Descartado:
  importar Leaflet como paquete de npm en la propia pestaña, que pondría los textos de la entrega en el origen con la
  cookie de sesión.
- **Pestaña nueva y no dentro del paso 4.** El plano sirve sin DIgSILENT (H1 y el motor abierto) y `CargasTab.tsx` ya
  tiene 1 516 líneas. La pestaña se añade a `TABS`, junto a «Resultados»; no se quita ni se mueve nada
  (memoria «web, línea base: no eliminar»). Descartado: el banco de trabajo W1 dentro del paso 4, que exigiría un
  proyecto de DIgSILENT para ver el plano. La regla de fronteras (002:RF-18) impide importar `features/plano` desde
  `features/powerfactory`; desde el paso 4 se llega con `?panel=` y el proyecto elegido.
- **El código de la fuente es el identificador.** Plano, tabla, inspector y resultados usan el `section_id`, el
  `node_id` o el código del equipo; el `loc_name` de DIgSILENT se calcula con `dgs.nombre_en_pf` (función pública que añade la T3 en `dgs.py`, igual a `_loc_name` y sin cambiar ningún DGS; ningún módulo importa el nombre privado). Descartado: unir por
  nombre como `mapa_informe.py` (G0 §4), porque un nombre recortado o repetido pinta el resultado en otro tramo; aquí
  una colisión deja ese elemento sin pintar y lo dice.
- **Revisión de la red = huella del `run_id` y de la geografía elegida.** Cada variación y cada resultado la llevan; un
  resultado de otra revisión no se pinta (RF-11) y una edición sobre una revisión cambiada devuelve `409` y se conserva
  marcada, sin estudiarse. Descartado: el `FID` del DGS, que cambia con el orden de escritura (G0 §4).
- **El motor según la licencia** (decisión 4 de G1): DIgSILENT si hay licencia y el proyecto está vinculado a la
  ejecución de la fuente; el motor abierto si no. Siempre se dice cuál (RF-17 a RF-19). Descartado: solo DIgSILENT,
  que deja sin estudio a quien no tiene licencia; y elegirlo en silencio, que mezcla cifras de motores distintos.
- **La variación vive en el espacio y no en DIgSILENT.** En DIgSILENT solo existe mientras dura el estudio, en una
  variación temporal del conversor dentro de una copia del caso, y se borra (011:RF-136, 086:RF-87). Descartado:
  grabarla como variación permanente del proyecto, que es escribir en el proyecto nativo sin carril, copia ni
  confirmación (fuera de alcance).
- **Longitud eléctrica aparte de la GIS.** La GIS se calcula de los vértices (geodésica); la eléctrica la da el operador
  y, mientras no la dé, vale la GIS y el inspector lo dice. Descartado: una sola longitud, que esconde las flechas y
  los recorridos por poste que la GIS no ve.
- **e2e con Playwright como dependencia de desarrollo del frontend**, no del núcleo (P8): no se instala con
  `requirements.txt` ni lo necesita la web para arrancar. Descartado: los recorridos de `D:/csg/AUD_ux/recorrido.cjs`,
  que viven fuera del repositorio y no se repiten en CI.
- **Tablas virtualizadas sin librería**: ventana de filas propia en `TablaElementos.tsx`, como el buscador propio de la
  105. Descartado: `react-window`, una dependencia más para una sola tabla.

- **Aclaración T1 (2026-11-15; modificada el 2026-11-16 por decisión del auditor): el arnés usa la dependencia de
  desarrollo de T0c, sin paquete aparte.** `@playwright/test` 1.62.1 y `@axe-core/playwright` 4.10.2 ya son
  `devDependencies` exactas de `frontend/package.json` (arnés `frontend/test/e2e` de T0c), con su lock: una sola versión de
  Playwright en el repositorio y solo de desarrollo, fuera de la entrega del cliente (el inventario del front de
  `tools/construir_candidato.py` salta lo que el lock marca `dev`). `frontend/e2e/` deja de ser un paquete propio (sin
  `package.json`); sus recorridos se corren desde `frontend/` con `npx playwright test -c e2e/playwright.config.ts`
  (`npx playwright install chromium` la primera vez, con red de desarrollo), con la web compilada en `frontend/dist`.
  `preparar.mjs` arranca `web_de_prueba.py` (seguridad real, carpeta temporal propia, sin GPU, semilla en el registro)
  y `sin_red.ts` sirve las teselas en local y aborta cualquier otra salida, que hace fallar la prueba. La línea base
  lee las pestañas de `TABS` y compara las acciones con `linea_base_acciones.json`, que fija la primera corrida con
  `CSG_E2E_FIJAR_LINEA_BASE=1`.

- **El unifilar con bibliotecas libres y fijadas (2026-12-07, RF-35, RF-39).** Orden del usuario: «implementa los
  unifilares con React Flow y ELK», tras investigar bibliotecas abiertas para reemplazar los grids de DIgSILENT.
  `@xyflow/react` 13.0.3 (MIT) y `elkjs` 0.12.2 (EPL-2.0) entran en `dependencies` con la versión exacta, sin `^`, y con
  su lock; la prueba lee la licencia del propio paquete instalado. Se deja la atribución de React Flow
  (`hideAttribution: false`): no se usa su versión de pago. Descartado: GoJS y JointJS+, de pago; la prueba falla si
  aparecen.
- **ELK fuera del hilo de la página (RF-35).** La disposición de un alimentador de cientos de barras no debe congelar la
  pestaña, así que `elkjs` corre en un trabajador (`elkTrabajador.ts`) y la página solo espera su respuesta. Algoritmo
  `layered` de la cabecera hacia la derecha, con rutas ortogonales y el orden del modelo (el nivel y el orden de RF-23
  que ya da el servidor), el enfoque por capas de los alimentadores casi radiales. Descartado: disponer en el hilo de
  la página, y una disposición propia, que ya es la vista simple.
- **Las fases desde la fuente (RF-36).** El trazo de cada tramo sale de `fases` de la vista, que viene de la fuente: un
  tramo sin fases se dibuja como «fases sin dato» y no se supone trifásico. La barra muestra las fases de los tramos que
  le llegan. Descartado: deducir las fases en el navegador, que sería una regla eléctrica fuera del servidor.
- **Las bandas por fase las decide el servidor (RF-37).** `resultados_plano._con_fases` pone la banda de cada fase con
  los mismos límites del perfil que el elemento; el navegador solo la lee. `valor` del elemento sigue siendo el de su
  fase peor, así que las capas, el plano y la comparación de antes no cambian. Sin flujo por fases no hay `por_fase`;
  con capas pintables, el unifilar dice «Flujo equilibrado: un valor por elemento», y sin resultado pintable no dice
  ni eso ni «Por fase». Descartado: mandar las tres fases siempre, porque pandapower da las tres
  columnas aunque el tramo sea monofásico, y la fase que no existe sale en cero o vacía y no es un resultado.
- **Respaldo a la vista simple (RF-38).** Con más de `LIMITE_NODOS_FLUJO` (1 500) barras, maniobras y SED, si el
  navegador no tiene trabajadores o si ELK falla, se muestra la vista simple de RF-23 (`UnifilarRed`, sin cambios) con
  el motivo en un `role="status"`, y el botón «Esquema» queda desactivado. Sin motivo, los botones «Esquema» y «Vista
  simple» pasan de una vista a la otra. Nada se quita de la web (memoria «web, línea base: no eliminar»).

## Unifilar con React Flow y ELK (RF-35 a RF-39, 2026-12-07)

Rama `feat/unifilar-react-flow-0712`, sin integrar todavía. Lo que sigue describe el código de esa rama.

**Componentes y flujo de datos.**

1. **Vista del servidor.** La misma `GET …/plano` de siempre: barras, tramos con sus `fases`, SED, maniobras y el bloque
   `unifilar` de RF-23 (`dominio/disposicion_unifilar.unifilar_de_vista`: cabecera, nivel y orden de cada barra y las
   barras sin alcanzar). El unifilar nuevo no pide nada más.
2. **`elementosUnifilar` (`logicaUnifilarFlujo.ts`).** Cada barra es un nodo `b:`; cada tramo, una arista `t:` con sus
   fases. Una maniobra sobre un tramo es un nodo `m:` de dos puertos que parte su tramo en dos aristas; la misma
   maniobra listada en los dos extremos del tramo se dibuja una sola vez. Una maniobra en una barra va en el título de
   la barra. Cada SED es un nodo `s:` colgado de su barra, o del extremo final de su tramo, con una arista de conexión
   que no es un tramo de la fuente. Un tramo o una SED sin sus extremos en la vista no se dibuja y se cuenta.
3. **`grafoElk`.** Arma el grafo de ELK con `OPCIONES_ELK` y la cabecera primero; las demás barras, por su nivel y su
   orden del servidor.
4. **Trabajador de ELK.** `disposicionElk.disponer(clave, grafo)` lo manda a `elkTrabajador.ts` y guarda el resultado por
   `claveDisposicion` (alimentador, revisión y número de elementos): volver al mismo alimentador no recalcula. Un fallo
   vuelve con su mensaje.
5. **Nodos y aristas de React Flow (`UnifilarFlujo.tsx`).** `posicionesDe` pasa las `x`, `y` de ELK a cada nodo. Tres
   tipos de nodo (barra, maniobra con su símbolo de abierta o cerrada, SED) y aristas `step` con la clase de sus fases;
   solo se rotulan con sus letras los tramos de una o dos fases, para no llenar el esquema. Zoom, desplazamiento,
   controles y minimapa de React Flow; nodos sin arrastre ni conexiones (es un esquema: RF-15). Pulsar un nodo o una
   arista llama a `onElegir` con el código de la fuente, la misma selección del plano, la tabla y el inspector.
6. **Por fase de las capas.** `valoresPorFase` lee `por_fase` de las capas `tension` y `cargabilidad`; `textoPorFase` lo
   escribe con coma decimal y la banda que no es normal, en el título de la barra y en la etiqueta accesible del tramo.
   Las bandas del elemento siguen saliendo de `logicaUnifilar.bandasPorCodigo`. La leyenda dice qué trazo es cada caso
   y, con capas pintables, si el flujo fue por fases («Por fase») o equilibrado («Flujo equilibrado: un valor por
   elemento»); sin resultado pintable no dice ninguna de las dos cosas.
7. **Respaldo.** `motivoVistaSimple` o el error de ELK llevan a `UnifilarRed` con el motivo en un `role="status"`, y el
   botón «Esquema» queda desactivado mientras haya motivo.

Los estilos de React Flow se importan en `main.tsx` desde el paquete local, antes de los propios, que mandan: nada se
pide de fuera (086:RF-21).

**Validador de la compilación (065:RF-3, 111:RF-39).** La primera compilación con ELK se rechazó por un recurso «assets/+c+»: el
validador tomaba por ruta el texto de un mensaje de ELK («placed the edge from "+c+" to …»), y React Flow trae otro
con una plantilla (`'@xyflow/${a}/dist/style.css'`). `runtime._referencias_js` exige ahora que el especificador empiece
como los que emite Vite y no lleve `${` ni espacios; uno sin empaquetar se sigue detectando.

**Pruebas.**

- `frontend/test/unifilarFlujo.test.mjs` (111:RF-35 a RF-39), sin navegador: fases de tramos y barras, la maniobra que
  parte su tramo y la SED colgada, la disposición con el mismo ELK del trabajador (de la cabecera hacia la derecha), los
  valores por fase y el flujo equilibrado, el respaldo por tamaño con su motivo y la clave por vista, y las versiones
  fijadas con su licencia.
- `tests/test_resultados_plano.py` (111:RF-37), una prueba en las dos disposiciones: la red trifásica equilibrada no da
  `u_pu_fases` ni `por_fase`. Con todas las cargas en la fase A y multiplicadas por 20, el flujo sale desequilibrado:
  las barras dan `u_pu_fases` y los tramos `carga_pct_fases`, y las capas de tensión y cargabilidad, `por_fase`. `u_pu`
  es el de la fase peor, y con un umbral estrecho solo la fase A queda en banda «baja», decidida por el servidor.
- `tests/test_web_runtime_front.py` (065:RF-3, 111:RF-39): los mensajes de ELK y de React Flow no son recursos; un
  módulo sin empaquetar (`import "react"`), un chunk o el trabajador que faltan siguen impidiendo el arranque.

**Lo que falta.**

- **T37, navegador real.** El código y las pruebas están (rojo 6 de 6 por aserción y verde 394 de 394 del frontend, con
  la compilación aceptada por el validador), pero falta ver en un navegador real el unifilar de un alimentador de
  prueba, elegir un elemento y pasar a la vista simple. Hasta entonces T37 sigue abierta.
- **T38, red real por fases.** Falta, en la web, el unifilar de un alimentador real con tramos monofásicos estudiado con
  el motor abierto, con la tensión de cada fase a la vista y la evidencia de la captura y del resultado.
- **El inspector por fase.** RF-37 pide la tensión y la cargabilidad de cada fase también en el inspector; en la rama solo
  las muestra el unifilar (`InspectorElemento.tsx` no lee `por_fase`). Se cierra con T38 o se dice en ella.
- **Escala del esquema.** `LIMITE_NODOS_FLUJO` = 1 500 sale de que React Flow aguanta del orden de mil nodos con
  fluidez (comentario de `logicaUnifilarFlujo.ts`), no de una medición en este equipo; T37 en el navegador real debe confirmarla con un alimentador grande o bajarla.

## Comprobación contra la constitución

- **P1 Determinismo.** El plano no cambia la conversión: el DGS y `<alimentador>_geography.json` son los mismos antes y
  después de editar y estudiar (prueba de huellas). El resultado del motor abierto, con la misma variación, es igual.
- **P2 Escala.** La vista se arma con un índice por alimentador (los manifiestos de geografía, uno por alimentador) y
  nunca recorre una tabla entera por alimentador. Las pruebas sortean el número de alimentadores; la medición de T2 usa
  una entrega sorteada grande y escribe el número que salió, sin fijarlo.
- **P3 Dos disposiciones.** No se toca el lector; aun así, la vista se prueba con `ExportSpec(layout='completo')` y la
  reducida, porque depende de los vértices que lee.
- **P5 Una sola vía.** El modelo de la variación sale de `reglas.preparar_dataset` y `aplicar_reglas`; el nombre en
  DIgSILENT, de `dgs.nombre_en_pf` (función pública que añade la T3 en `dgs.py`, igual a `_loc_name` y sin cambiar ningún DGS; ningún módulo importa el nombre privado); los límites, de `estudios_pf.limites_de_perfil`. Nada se copia.
- **P6 Atomicidad.** Cada variación y su diario se escriben con `write_json_atomic`; un estudio fallido no deja
  resultado a medias ni variación en DIgSILENT.
- **P7 Nada largo en una petición.** Estudiar es un trabajo (`engine` para el motor abierto, `powerfactory` para
  DIgSILENT), cancelable y con progreso por WebSocket; las ediciones son peticiones cortas.
- **P9 Datos de la distribuidora.** El plano no sale a la red salvo las teselas con su salida encendida; las pruebas
  usan exports sintéticos.
- **P12 La spec manda.** Los RF-17 a RF-19 entran con sus tareas; cada prueba cita `111:RF-n`.
- **P13 Universal.** Ningún código de empresa ni de alimentador en el código ni en las pruebas; el radio de ajuste y los
  umbrales vienen del perfil; las pruebas corren con dos perfiles sintéticos con CRS distintos.

## Estrategia de pruebas

- **Sintéticas sorteadas** (`tests/synthetic_export.py`, `ExportSpec(seed=…)`), con un número de alimentadores sorteado
  y las dos disposiciones, convertidas con dos perfiles sintéticos distintos (P13):
  - `tests/test_plano_red.py`: identidad, revisión, vértices completos, origen y calidad, doble terna, alimentador sin
    coordenadas, colisión de nombres.
  - `tests/test_variacion_plano.py`: maniobra, tramo nuevo, cruces, ajuste propuesto, equipo con lo que le falta,
    deshacer y rehacer, revisión cambiada, la geografía y el DGS intactos.
  - `tests/test_resultados_plano.py`: motor abierto por elemento, no converge, revisión distinta, umbrales del perfil y
    sin perfil, texto e icono junto al color, traducción de resultados de DIgSILENT, comparación y motores distintos.
  - `tests/test_variacion_plano_pf_guion.py`: el guion con `tests/fake_pf.py`: la variación temporal y la copia del
    escenario se borran, el caso del operador queda como estaba (foto de `pf_estado`), el caso base no se escribe.
  - `tests/test_plano_api.py`: rutas, `422` con el motivo, `409` por versión o revisión, trabajos en su carril, CSP de la
    página, las rutas de antes siguen (RF-16) y `tools/generar_contrato_api.py --check` sin deriva.
  - `tests/test_pagina_plano.py`: el HTML lleva el Leaflet propio con su huella, todos los vértices y el esquema de
    mensajes; sin teselas, sin fondo.
- **Frontend sin navegador**: `frontend/test/plano.test.mjs` (protocolo de mensajes, navegación con teclado, textos sin
  RF ni jerga, ninguna constante de umbral en `features/plano/`) con `npm test`; `npm run lint`, `typecheck` y `build`.
- **e2e en navegador real** (`npx playwright test` en `frontend/`), contra la web arrancada con un espacio sintético
  sorteado (`e2e/preparar.mjs` llama a `tests/synthetic_export.py`; la semilla sale en el registro):
  - `linea_base.spec.ts`: todas las pestañas y acciones de hoy siguen ahí (RF-16).
  - `medicion_plano.spec.ts`: tamaño de la página y tiempo hasta el primer dibujo con todos los alimentadores.
  - `plano.spec.ts`: maniobra → flujo con el motor abierto → resultados sobre el plano; comparación de dos casos; los
    dos recorridos solo con teclado; `@axe-core/playwright` sin fallos serios en claro y en oscuro; huellas de los
    vértices iguales antes y después.
- **DIgSILENT real**, solo por la web y sobre una copia de un proyecto de prueba (memorias «probar en DIgSILENT» y «no
  tocar proyectos trabajados»): el recorrido de la maniobra y del tramo nuevo estudiados en DIgSILENT.
- **Accesibilidad y microcopia a mano**, en navegador real: solo teclado, lector de pantalla y contraste en los dos
  modos (memoria «frontend sin exceso de texto»).
- Cada prueba cita su requisito: `"""111:RF-n — …"""`.

## Medición de la línea base (T2, 2026-11-16, 4d)

- `medicion_plano.spec.ts` en Chrome real (Playwright 1.62.1, claro y oscuro), semilla 20261116, 40 alimentadores
  (`CSG_E2E_ALIMENTADORES=40`), con la máquina cargada por una puerta en curso: página de 316 594 bytes; primer
  dibujo de la red unida en el marco, con su propia petición, de 6,0 a 8,6 s; la página pedida aparte, sin dibujar,
  tarda de 6,3 a 8,9 s en el servidor. Las dos cifras son del mismo orden: casi todo es el servidor y el dibujo en el
  navegador es despreciable. Con 3 alimentadores: 184 015 bytes y 3,1 s.
- Presupuesto (`PRESUPUESTO` de la prueba, que falla si se supera): página ≤ 2 MB y primer dibujo ≤ 12 s con 40
  alimentadores.
- Decisión: basta Leaflet con lienzo; deck.gl no entra. El coste está en el servidor (unos 0,15 a 0,2 s por
  alimentador), no en el dibujo: si una entrega mayor lo pide, se parte la geometría por alimentador visible.
- 2026-11-22 (MEJ36, RF-30): con la red de escala de la 112 (`spec_de_escala`, 200 alimentadores) el plano tardaba
  49,7 s de mediana. El perfil lo confirma: el servidor corría el flujo del oráculo (pandapower) en cada alimentador
  para enseñarlo, 0,5 s cada uno, y el navegador gastaba unos 0,1 s con 10. Ver el plano ya no lo corre (solo cambia la
  demanda, que la vista no lee) y la página lleva solo lo que dibuja (de 12,8 a 3,4 MB): 5,8 s de mediana y 6,6 s de p95 con 200. Sigue
  bastando Leaflet con lienzo; deck.gl (WebGL) se justifica con cientos de miles de objetos en pantalla, según su guía
  de rendimiento (https://deck.gl/docs/developer-guide/performance), y aquí el coste no estaba en el dibujo. Con
  200 alimentadores queda una parte que crece más que lineal (`dataset.resolve_feeder` recorre todos los alimentadores
  para cada uno, 1,6 de 3,2 s perfilados en el servidor); es el siguiente paso si la entrega crece.
- La medición encontró dos defectos, corregidos con su prueba: la ruta de la página no estaba entre las
  enmarcables (el marco salía en blanco; `seguridad.RUTAS_ENMARCABLES`) y el botón del control de capas plegado
  quedaba invisible (la política no deja cargar `images/layers.png`; icono `data:` en la página).

## Riesgos

- **Rendimiento con todos los alimentadores.** Si la página pesa demasiado o tarda en dibujar, se detecta en T2 antes de
  construir el editor; la salida es partir la geometría por alimentador visible o pasar a deck.gl solo en la página.
- **Llamadas a `web/services.py`.** Solo a funciones públicas (ver arriba): las dos que hoy son privadas se piden a f9
  como públicas antes de T1. `tests/test_plano_api.py` falla si cambian. El cableado en `web/app.py` se pacta con f9
  antes de integrar.
- **Resultados de DIgSILENT sin código de la fuente.** Si una red unida o reconstruida renombra elementos (puentes
  fundidos, `naming.py`), el cruce por `dgs.nombre_en_pf` deja huecos: esos elementos no se pintan y se cuentan; la prueba de
  colisiones lo vigila.
- **Escenario de operación en DIgSILENT.** Una maniobra se graba en el escenario activo y no en la variación; si la copia
  del escenario no se borra, el caso del operador cambia. Lo detecta la comparación de la foto de `pf_estado` en el
  guion y la prueba con `fake_pf`; la tarea [DIgSILENT] lo confirma en el proyecto. **Regla dura** (memorias del
  usuario: pruebas solo en copias; no tocar proyectos trabajados): toda maniobra o variación se estudia en una copia
  temporal del caso, que se borra siempre, también si el guion revienta. La foto de `pf_estado` de antes y de después del
  caso del operador tiene que ser idéntica; si no, el guion falla y lo informa.
- **Contrato OpenAPI.** Las rutas nuevas cambian la huella de `esquema.ts`; hay que regenerarlo en la misma tarea o
  `tests/test_contrato_api.py` falla.
- **Navegadores de Playwright en CI.** Su descarga es una salida a la red en la instalación de desarrollo, no en el
  producto; si GitHub Actions no la permite, los e2e corren en la puerta local y se dice en la entrega.
