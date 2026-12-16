# Tareas — Spec 050

- [x] T1. Contrato de la instantánea común: copia verificada, identidad por contenido, contexto 043 y bloqueo anotado. (RF-1, RF-2, RF-8)
      Hecho cuando: `tests/test_aprendizaje_continuo.py` prueba copia e idempotencia, otro contexto u otras versiones, fuente ausente o vacía, cambio durante la copia y copia tocada después.
      Hecho el 2026-11-03: `congelar_instantanea` y `verificar_instantanea` en `src/convertersmartgrid/aplicacion/aprendizaje_continuo.py`; `tools/aprendizaje_continuo.py congelar`.
- [x] T1b. Instantánea real con los datos locales: dataset v2, vocabulario, búfer del gemelo, libro de cabeceras y corpus generativo sellado. (RF-1, RF-2, RF-8)
      Hecho cuando: existe el manifiesto local con copias verificadas de todos los datos requeridos y su `snapshot_id`, anotado aquí.
      Avance 2026-11-07: contexto multiproyecto con mapa de huellas 043 e identidad común implementado y probado. Falta preparar sus manifiestos reales y correr
      `CUDA_VISIBLE_DEVICES=-1 PYTHONPATH=src .venv/Scripts/python.exe tools/aprendizaje_continuo.py congelar --contexto <ExperimentoSpec.json> --fuente dataset=<almacén>/dataset --fuente vocabulario=<almacén>/vocabulario.json --fuente twin=<búfer> --fuente cabeceras=<libro> --fuente llm_dataset=<corpus de 047 T7>`.
      Hecho el 2026-11-08: instantánea real `a9e0b09c5851e75c872f72d665b3694a164ed244601e1d3810a7771a728591e9` con sus copias verificadas, fuera de git. Identidades 043 del complemento declaradas por el integrador, no capturadas.
- [x] T2. Contrato de las vistas por familia: partición por observación, cuarentena de etiquetas no nativas, replay sin fuga y propuestas con contraste. (RF-2, RF-3, RF-6, RF-9)
      Hecho cuando: las pruebas rechazan una partición distinta entre familias, una muestra de otra instantánea, una etiqueta del LLM, del maestro o de una predicción en PINN y GRU, un replay que mete una prueba vigente, y una propuesta sin contraste independiente o con autorrecompensa, conservando las rechazadas.
      Hecho el 2026-11-03: `Muestra`, `preparar_vistas` y `validar_propuestas`.
- [x] T2b. Preparación real sobre la instantánea de T1b, con los productores de cada familia emitiendo `Muestra`. (RF-2, RF-3, RF-6, RF-9)
      Hecho cuando: la preparación real contrasta fuentes y etiquetas, y su resumen por familia, cuarentena y replay constan aquí.
      Falta: que `dataset_entrenamiento.py`, `temporal_entrenamiento.py` y el búfer del gemelo emitan un `observacion_id` común; hoy cada uno agrupa por su cuenta.
      Hecho el 2026-11-08 sobre esa instantánea, particiones `faba33e4…`: transformer 33/5/7; clasificador 669/89/73; GRU 71 136/18 180/12 132/19 908; PINN 63/3/5/14; evolutivos 1/–/–/2; embeddings 1 599/–/–/50; QLoRA 1 862/58/58/214 (entrenamiento, selección, calibración, prueba). Cuarentena de muestras 0, replay 0, 38 series apartadas con motivo; retención de la PINN no acreditada (`sin_modelo_previo`).
- [x] T3. Contrato del ciclo único sobre el coordinador y la vigilancia: idempotencia, presupuestos, prioridad del operador, cancelación y aportes por versión. (RF-4, RF-5, RF-8, RF-31)
      Hecho cuando: las pruebas dan un ciclo por instantánea, posponen con trabajos del operador, bloquean sin memoria, con licencia nativa, con tiempo agotado, con una etapa sin candidato o con una promoción individual, cancelan entre etapas, y la vigilancia une gemelo y asistente en un solo ciclo.
      Hecho el 2026-11-03: `ejecutar_ciclo`, `cancelar_ciclo`, `decidir_ciclo`, `registrar_aportes` y `Vigilante.ciclo`; `tools/aprendizaje_continuo.py ciclo` usa las etapas de `tools/reentrenar_modelos.py` sobre las copias.
- [x] T3b. Un cambio de datos real inicia el ciclo desde la web y las etapas no promueven por separado. (RF-4, RF-5, RF-8)
      Hecho cuando: sin ninguna variable (aclaración de RF-4 del 2026-11-13) un dato nuevo real lanza un ciclo único y cancelable, y ningún trabajador cambia el modelo en uso durante él.
      Cambio del 2026-11-13: el permiso de empezar desaparece; `CSG_AUTOENTRENAMIENTO=0` lo para. Pruebas de contrato: `tests/test_aprendizaje_cola.py::test_sin_ninguna_variable_el_ciclo_arranca_con_el_plan_del_equipo`, `test_con_la_orden_de_parar_no_arranca` y `test_vigilancia_comun_activa_por_defecto_y_sin_plan_bloquea`.
      Avance 2026-11-07: GRU/PINN disponen de registro sin publicación individual y salida aislada; lenguaje v2 registra candidatos con puertas y reapertura sin activar. Comparación temporal conectada al conjunto por clase. Contratos verificados, sin acreditar una campaña real. Falta pasar `ciclo=` a `Vigilante` en `web/app.py`, conectar productores y ejecutar el cambio de datos real. Orden, con la GPU libre y RAM suficiente:
      `PYTHONPATH=src .venv/Scripts/python.exe tools/aprendizaje_continuo.py ciclo --contexto <ExperimentoSpec.json> --familias transformer,clasificador,gru,pinn,evolutivos,embeddings,qlora --politica-hash <huella 044> --tiempo-s 21600 --memoria-gib 12 --fuente ...` (las fuentes de T1b).
      Fuga entre familias, 2026-11-24 (d8, N10): el ensayo del 23-11 con el fichero de casos fijo del 08-11 dio el episodio
      03bd0 como entrenamiento en la PINN y prueba en evolutivos, porque `preparar_casos` aceptaba la partición del fichero
      sin contrastarla con el reparto del gemelo (los casos generados ya la heredaban). Ahora `preparar_casos` recibe los
      episodios que enseñan y aparta, con el motivo «fuga entre familias», el caso cuya partición no es la de su episodio
      (o cuyo episodio no tiene partición), sin reasignarlo en silencio (RF-2). Prueba:
      `tests/test_preparar_ciclo_aprendizaje.py::test_050_rf2_caso_evolutivo_con_otra_particion_que_su_episodio_es_fuga`.
      Lo que falta para la T3b: preparar de nuevo con esta corrección y correr el ciclo en seco y el real.
      Avance 2026-11-27 (T9): la vigilancia ya prepara sola el plan cuando falta y encola el ciclo con las familias
      que tienen datos. Falta reiniciar la web con este código (orden del usuario) y ver un ciclo real lanzado por un
      dato nuevo, cancelable y sin promover fuera de sus puertas.
      Cerrada el 2026-12-16 con la evidencia existente: la web lanzó sola 39 ciclos con los datos nuevos (28-11 a
      06-12); el e5747286 del 04-12 entrenó el transformer, sus puertas lo rechazaron y el operador lo canceló desde
      la web sin que cambiara ningún modelo en uso.
- [x] T4. Contrato de retención y publicación del conjunto: retención por contexto, evaluación conjunta sin empate, puntero único con anterior y relectura. (RF-5, RF-6, RF-7)
      Hecho cuando: las pruebas rechazan un contexto que retrocede o falta, un empate o un deterioro, un miembro sin puertas, sin reapertura o sin retención, un ciclo no terminado y un conjunto manipulado; y publicar, volver al anterior y `version_del_conjunto` se comprueban al releer sin tocar el registro individual.
      Hecho el 2026-11-03: `evaluar_retencion`, `evaluar_conjunto`, `publicar_conjunto`, `revertir_conjunto`, `conjunto_activo` y `version_del_conjunto`.
- [ ] T4b. Modelos reales entrenados en el ciclo de T3b, reabiertos y publicados como conjunto; los consumidores resuelven su versión desde él. (RF-5, RF-6, RF-7)
      Hecho cuando: modelos reales entrenados y reabiertos superan puertas individuales y conjuntas, y promoción y reversión se verifican por relectura.
      Avance 2026-11-07: lenguaje/PINN resuelven miembros verificados del conjunto; la competición multihorizonte de `temporal_entrenamiento.py` también compara contra su miembro GRU exacto, bloquea otra clase/familia ausente/corrupción y la publicación individual bajo conjunto. La reconstrucción de un paso en `temporal.py` no consume el artefacto multihorizonte de 046 y no se presenta como pronóstico. Contratos focales 153/153 en p19_temporal_conjunto_final2.xml. Faltan ciclo real completo, retención/evaluación conjunta con modelos auténticos, publicación/reversión por relectura y aceptación; esta tarea permanece abierta.
      Listo para Colab: lo lanza el usuario (2026-12-05, celda «050 T4b» del cuaderno, 113:RF-91).
- [x] T5. Contrato del estado visible por CLI: las siete fases con versiones y motivos. (RF-10)
      Hecho cuando: `estado_aprendizaje` y `tools/aprendizaje_continuo.py estado` distinguen preparación, entrenamiento, selección, evaluación rechazada, publicación, activación y aceptación nativa pendiente.
      Hecho el 2026-11-03.
- [ ] T5b. Verificar el ciclo automático completo y sus estados en la web con una segunda captura real. (RF-4, RF-8, RF-9, RF-10)
      Hecho cuando: una segunda captura real demuestra deduplicación y actualización, con evidencia sin skips de funcionamiento y rechazo de regresiones, y la web muestra las fases en el navegador.
      Avance 2026-11-08: GET tipado `/api/asistente/aprendizaje` y panel adicional en la consola de desarrollo con las siete fases, motivos, versiones y bloqueos. POST tipado de cancelación compartido con la CLI: SHA canónico, marcador atómico, solicitud distinguida de terminación y diario publicado antes de trabajar. Integración del ciclo activo y cancelación durante la última etapa comprobadas con etapas ligeras de contrato. Datos corruptos se muestran como bloqueo y se conservan. Falta: T1b a T4b, cola automática cancelable, segunda captura real y comprobación en navegador; representación/API no cierran esta tarea. Se deriva interrupción ante propietario muerto/ausente y bloqueo ante marcador inválido, conservando el diario; relectura real rc73 y regresiones de representación verificadas. La creación del propietario y la campaña integral siguen pendientes.
- [x] T6. Generar los manifiestos reales de procedencia por registro y contexto del ciclo, con cuarentena motivada, para que T1b y T2b se puedan ejecutar. (RF-11, RF-12, RF-13, RF-14, RF-15, RF-16, RF-17, RF-18, RF-19, RF-20, RF-21)
      Hecho cuando: `pytest -q tests/test_preparar_ciclo_aprendizaje.py` pasa, y el ensayo de solo lectura `tools/preparar_ciclo_aprendizaje.py` seguido de `aprendizaje_continuo.py ciclo --solo-preparar` deja el preflight real por familia con sus motivos textuales. No acredita T1b ni T2b.
      Hecho el 2026-11-08: `tests/test_preparar_ciclo_aprendizaje.py` en verde y preflight real por familia con motivos, en 6450ef65.
- [x] T7. Decisiones del integrador para las siete familias: criterio único de cabeceras, identidad en la captura, dataset único, consultas reservadas del maestro, casos desde escaleras y huella de política. (RF-22, RF-23, RF-24, RF-25, RF-26, RF-27, RF-28, RF-29, RF-30)
      Hecho cuando: `pytest -q tests/test_preparar_ciclo_aprendizaje.py` pasa y el preflight real de las siete familias consta con sus motivos. No acredita T1b ni T2b.
      Hecho el 2026-11-08: pruebas en verde y preflight real de las siete familias en `preparado`, tras regenerar los manifiestos en el árbol principal, donde está el perfil local.
- [x] T8. Plan del ciclo con esquema validado, preparado desde el almacén con `--solo-preparar` y con la matriz por familia de la auditoría de datasets del 2026-11-18 (D1, D7). (RF-32, RF-33, RF-34, RF-35)
      Hecho cuando: `pytest -q tests/test_plan_ciclo_aprendizaje.py tests/test_aprendizaje_cola.py tests/test_arquitectura_aprendizaje.py tests/test_preparar_ciclo_aprendizaje.py` pasa, y el plan real generado por el integrador en `output/web/_asistente/aprendizaje/plan.json` carga con `cargar_plan_ciclo`, `validar_plan_ciclo` no devuelve faltas y la matriz de las siete familias consta con sus motivos. No acredita T3b, T4b ni T5b.
      Avance 2026-11-19 (MEJ-050-PLAN): esquema, validador, `--solo-preparar` y matriz implementados con ocho pruebas sobre un almacén sintético en `tmp_path`, rojas por aserción sobre el árbol faf67626. Ensayo de solo lectura sobre el almacén real, con salida fuera de él: las siete familias en `bloqueado_por_datos` (dataset por defecto v1, sin `--cabeceras`, `--llm-dataset` ni casos, búfer sin identidad 043 completa) y ningún plan escrito; falta la declaración del operador (espacio, presupuesto, fuentes) y la puerta pytest.
      Hecho el 2026-11-19 (d8, fila MEJ2): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ2/rojo.log) y verde en el
      hueco de MEJ2 (D:/csg/PM_IMPL/MEJ2/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T9. Plan del ciclo preparado solo por la vigilancia cuando falta, con las familias sin datos omitidas y sus motivos, bloqueos anotados solo al cambiar y las puertas intactas. (RF-36, RF-37, RF-38, RF-39, RF-40, RF-41, RF-42, RF-43, RF-44, RF-45, RF-46)
      Hecho cuando: `pytest -q tests/test_plan_automatico_aprendizaje.py tests/test_aprendizaje_cola.py tests/test_plan_ciclo_aprendizaje.py` pasa, con sus pruebas rojas por aserción antes del código, y el ensayo en seco de `tools/preparar_ciclo_aprendizaje.py --automatico` con el almacén real (salidas fuera de `output/web`) escribe un plan sin bloqueo total, con las familias omitidas y su motivo. No acredita T3b: falta el ciclo real lanzado desde la web.
      Hecho el 2026-11-27 (rama `agente/050-t3b`, sin commit): rojo por aserción de las cinco pruebas sobre 7d9f260e
      (D:/csg/PM_IMPL/050_T3b/rojo.log) y verde (verde_1.log a verde_3.log: 5, 88 y 106 pruebas). Ensayo en seco con el
      almacén real (D:/csg/PM_IMPL/050_T3b/ensayo_informe.json): plan escrito y validado con transformer, pinn,
      evolutivos y embeddings, 4 h, 6 GiB y GPU; omitidas clasificador (el dataset no trae informes), gru (la cabecera
      del espacio es una carpeta de 5 libros) y qlora (sin corpus en el almacén); el almacén y el búfer, sin tocar.
- [x] T10. El ciclo automático no se encola con la GPU de otro, cede el carril a otro trabajo o a otro dueño de la GPU sin darse por fallido y nunca elige un espacio de la aceptación. (RF-47, RF-48, RF-49, RF-50)
      Hecho cuando: `pytest -q tests/test_plan_automatico_aprendizaje.py tests/test_aprendizaje_cola.py` en verde, con el rojo por aserción de las pruebas nuevas sobre 1ec36ff5.
      Hecho el 2026-11-28 (rama `agente/validar-y-ciclo`, entregado por parche): rojo por aserción sobre 1ec36ff5 y verde en D:/csg/PM_IMPL/validar_y_ciclo.

## Evidencia y límites actuales

2026-11-08, U0 de 002/050: la guarda AST real reproduce 38 violaciones nuevas
(4 de capa, 32 aristas cíclicas y 2 accesos privados) antes de separar contratos,
lector de conjunto y productores inyectados. Después quedan exactamente las 37
excepciones históricas, con su fichero de deuda y las clasificaciones anteriores
intactos. CLI ciclo, etapas y plan usado por vigilancia componen productores reales;
pruebas CPU enfocadas: 250 aprobadas, 0 omitidas, evidencia externa
`p23_u0_arq_20261108/final1.xml`. La comparación AST contra 36fa2a7 conserva los
cuerpos extraídos salvo nombres de helpers y las guardias del coordinador.
Esto corrige la regresión de fronteras; no cierra 002 T7/T9/T12 ni 050 T1b–T5b,
no ejecuta la campaña y no acredita aceptación física/científica.

2026-11-08, P19 paralelo: productores y contraste obligatorios conectados antes de
construir etapas (dataset v2, consultas de embeddings, ventanas GRU, objetos PINN,
corpus generativo sellado y casos evolutivos declarados). Contexto documental separado
y con digests custodiados; contextos043 intactos. Vigilancia usa un plan declarativo
con hash y una solicitud común en JobManager, cancelación cooperativa y autoentrenamiento
apagado por defecto. Ausencia de plan no consume los avisos ni dispara modelos sueltos.
No se cierra T1b–T5b: el preflight de metadatos locales confirma faltantes de contexto,
procedencia050 y consultas reservadas; las nueve etiquetas humanas de informes conservan
7 train/0 validation/2 test y las 45 órdenes humanas 33/5/7. Sin reentrenar, copiar pesos/datasets,
GPU ni PowerFactory. El informe externo de entrega P19 identifica revisión, comandos,
pruebas enfocadas y pendientes; no representa aceptación científica/nativa ni producción.

2026-11-01: inspeccionados búfer/captura, oráculo, series, vigilancia, registro y
coordinador. Existen piezas de aprendizaje; no hay evidencia de aceptación de un
ciclo sincronizado integral. En 047 T7 se auditó el corpus real, pero el primer
ajuste generativo falló con error Windows 1455; no se produjeron pesos entrenados.
Estas observaciones justifican mantener todas las tareas abiertas.

2026-11-03: contrato del ciclo común en `aprendizaje_continuo.py` (T1 a T5), con 30 pruebas sin GPU
ni DIgSILENT. No hay entrenamiento real: las tareas «b» siguen abiertas y dicen qué falta y con qué orden.
- [x] T11 MOTIVO-DE-ETAPA (29-11). Una etapa bloqueada del ciclo dice su motivo con la clave que use su orden. (RF-51)
      Hecho cuando: `test_050_rf51_una_etapa_bloqueada_dice_su_motivo_en_el_ciclo` en verde con su rojo por aserción.
      Hecho el 2026-11-29: rojo en D:/csg/PM_IMPL/rf51_rojo.log (el ciclo daba «pinn: ») y verde con las 51 pruebas de
      tests/test_aprendizaje_continuo.py; el primer ciclo real del 28-11 quedó bloqueado con ese motivo vacío.
- [ ] T12. Los episodios de los agentes abren el ciclo y la cooperación se evalúa en conjunto. (RF-52, RF-53)
      Hecho cuando: los episodios de una corrida real cuentan como datos nuevos del ciclo, que incluye a MASAC y
      MAPPO-GAT, y una versión que empeora el conjunto no se publica, con las pruebas 050:RF-52 y RF-53 en verde.
      Avance 2026-12-04 (rama `aprendizaje/datos-de-pronostico-y-madrl`): el código de RF-52 y RF-53 está con T15 a T18
      (los episodios de los agentes cuentan para la vigilancia por fuente y empresa, el ciclo los anota en 043 de MASAC y
      MAPPO-GAT, y la puerta local de un candidato traído no lo publica si empeora la medida del miembro activo). Pruebas
      `test_050_rf52_*` y `test_050_rf53_*` de `tests/test_vinculos_aprendizaje.py`. Falta la corrida real: episodios de
      una escalera por la web que abren el ciclo y la evaluación conjunta de pronóstico, oráculo y LLM sobre ella.
- [x] T13. El ciclo de aprendizaje en su carril propio: ninguna orden del conversor espera ni se rechaza por él. (RF-54)
      Hecho cuando: `pytest -q tests/test_aprendizaje_cola.py tests/test_plan_automatico_aprendizaje.py tests/test_sistema_web.py -k "rf54 or aprendizaje"` en verde.
- [x] T14. Un ciclo que evaluó sin promover da por usados sus datos y el siguiente espera a datos nuevos. (RF-55)
      Hecho cuando: `pytest -q tests/test_plan_automatico_aprendizaje.py -k rf55` en verde, con su rojo antes del
      cambio. Motivo: el 04-12 el ciclo de las 15:53 se relanzaba con las mismas 45 órdenes en cada vuelta.
- [x] T15. La vigilancia cuenta los episodios de los agentes, los libros de cabecera y los candidatos traídos, con
      umbrales con nombre, y el corte avanza solo cuando su etapa termina bien. (RF-52, RF-56, RF-57, RF-58)
      Hecho cuando: `pytest -q tests/test_vinculos_aprendizaje.py -k "rf52 or rf56 or rf57 or rf58"` en verde, con su
      rojo por aserción antes del código.
      Hecho el 2026-12-04: rojo por aserción de las 14 pruebas en D:/csg/PM_IMPL/vinculos_20261204/rojo.log y verde en
      D:/csg/PM_IMPL/vinculos_20261204/verde_sin_turno.log y verde_con_turno.log, con tests/test_capas.py y
      tests/test_inventario.py.
- [x] T16. El ciclo anota en 043 de MASAC y MAPPO-GAT el dataset de episodios de su próximo entrenamiento en Colab.
      (RF-52, RF-59)
      Hecho cuando: `pytest -q tests/test_vinculos_aprendizaje.py -k rf59` en verde, con su rojo por aserción.
      Hecho el 2026-12-04: rojo por aserción de las 14 pruebas en D:/csg/PM_IMPL/vinculos_20261204/rojo.log y verde en
      D:/csg/PM_IMPL/vinculos_20261204/verde_sin_turno.log y verde_con_turno.log, con tests/test_capas.py y
      tests/test_inventario.py.
- [x] T17. El pronóstico 089 con un único candidato registrado por espacio, clase y magnitud: el método de perfil
      ganador medido en la CPU, con sus huellas, promovido solo si gana a la referencia ingenua. (RF-60, RF-61)
      Hecho cuando: `pytest -q tests/test_vinculos_aprendizaje.py -k "rf60 or rf61"` en verde, con su rojo por aserción.
      Hecho el 2026-12-04: rojo por aserción de las 14 pruebas en D:/csg/PM_IMPL/vinculos_20261204/rojo.log y verde en
      D:/csg/PM_IMPL/vinculos_20261204/verde_sin_turno.log y verde_con_turno.log, con tests/test_capas.py y
      tests/test_inventario.py.
- [x] T18. El candidato traído de Colab pasa solo su puerta local en el ciclo, queda en 043 con su decisión y su
      diagnóstico y se promueve solo si pasa la individual y la conjunta. (RF-53, RF-62, RF-63, RF-64, RF-65, RF-66)
      Hecho cuando: `pytest -q tests/test_vinculos_aprendizaje.py -k "rf53 or rf62 or rf63 or rf64 or rf65 or rf66"` en
      verde, con su rojo por aserción.
      Hecho el 2026-12-04: rojo por aserción de las 14 pruebas en D:/csg/PM_IMPL/vinculos_20261204/rojo.log y verde en
      D:/csg/PM_IMPL/vinculos_20261204/verde_sin_turno.log y verde_con_turno.log, con tests/test_capas.py y
      tests/test_inventario.py.
- [x] T19. El intérprete con validación cruzada pasa su puerta local solo. (RF-67)
      Hecho cuando: `pytest -q tests/test_vinculos_aprendizaje.py -k 050_rf67` en verde, con su rojo por aserción.
      Hecho el 2026-12-06: rojo por aserción en <repositorio>/datos/registros/puertas/puertas_0512/vinculos/rojo.log y verde en
      <repositorio>/datos/registros/puertas/puertas_0512/vinculos/verde.log, con las pruebas de sus ficheros enteros en verde_ficheros.log.
- [x] T20. El aprendizaje descarta los episodios que el conversor no da por bueno, con las reglas de la 114. (RF-68)
      Hecho cuando: `pytest -q tests/test_cuaderno_colab_coherencia.py -k 114_rf110` en verde, con su rojo por aserción.
      Hecho el 2026-12-07: rojo en <repositorio>/datos/registros/puertas/puertas_0612/ia_0712/rojo.log y verde en
      <repositorio>/datos/registros/puertas/puertas_0612/ia_0712/verde.log (114 T47).
- [x] T21. El MASAC promovido por el aprendizaje continuo queda en la sombra de la web; el que no pasa la puerta
      conjunta no desplaza al instalado. (RF-69)
      Hecho cuando: `pytest -q tests/test_agentes_varios_sistemas.py -k 050_rf69` en verde.
- [x] T22. El dataset v2 al día con sus fuentes y cada familia del ciclo con su familia de Colab. (RF-70, RF-71)
      Hecho cuando: `pytest -q tests/test_entrenamiento_remoto.py -k "050_rf70 or 050_rf71"` en verde.
