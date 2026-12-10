# Tareas — Spec 043

Estado inicial: todas pendientes; este documento no acredita ejecución.
Leer [spec.md](spec.md), [plan.md](plan.md) y sus contratos dependientes antes de editar.
Cada tarea exige pruebas primero, evidencia y revisión del diff propio.

- [x] T1. Integrar registro y exclusión de GPU. (RF-1, RF-6)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_model_registry.py tests/test_training_coordinator.py` pasa
      y están guardadas las evidencias adicionales descritas en T1 del plan.

- [x] T2. Contrato común y custodia de datos. (RF-2, RF-3, RF-4)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_experimentos.py tests/test_asistente_dataset_entrenamiento.py tests/test_asistente_calidad_datos.py` pasa
      y están guardadas las evidencias adicionales descritas en T2 del plan.

- [x] T3. Runner, reanudación y promoción con reapertura. (RF-5, RF-7)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_experimentos_runner.py tests/test_reentrenamiento_integral.py` pasa
      y están guardadas las evidencias adicionales descritas en T3 del plan.

- [x] T4. Visibilidad y aceptación de integración. (RF-8)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_modelos_web.py tests/test_model_registry.py tests/test_training_coordinator.py tests/test_experimentos.py` pasa
      y están guardadas las evidencias adicionales descritas en T4 del plan.

- [x] T5. Preparar repositorios GitHub con URL, commit y licencia fijados, sin sobrescribir copias modificadas ni imponer dependencias al núcleo. (RF-9, RF-10, RF-11)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_upstream_ia.py` pasa y `tools/preparar_upstream_ia.py --verificar` valida las copias reales del catálogo.

- [ ] T9. Reapertura correcta en CUDA de cada familia y campaña integral con el coordinador. (RF-5, RF-7, RF-17)
      Hecho cuando: con la GPU libre, `tests/test_digital_twin_oraculo.py` pasa con la reapertura de la PINN en otro proceso; un candidato real de transformer, clasificador, pronóstico, PINN y QLoRA se reabre en otro proceso con `reabrir_en_subproceso` y su resultado consta en el registro; `tools/reentrenar_modelos.py run` recorre las siete familias y `verify --report RUTA --fail-on-incomplete` da su veredicto real sobre ese informe. T3 cierra el código; esto, que pide GPU y datos, queda aquí.

## Evidencia de ejecución

Cierre T1, T3 y T4, 2026-11-03, rama `feat/043-cierre` sobre `53434a43`, sin GPU real ni DIgSILENT (guardia en un
fichero temporal de ensayo); cifras por fichero en el commit que las cierra.

T1 (RF-1, RF-6): ya estaban registro, cuatro estados, publicación atómica, guardia del sistema operativo, `test_lock_ilegible_bloquea` y lo de la 071.
Añadido: la PINN también anota en el registro; `test_estados_terminales`; `test_todo_lanzador_de_entrenamiento_toma_la_guardia`, que
cierra el pendiente de lanzadores históricos recorriendo `tools/` (ninguno entrenaba fuera del turno) con `test_la_comprobacion_de_lanzadores_detecta_uno_sin_turno`
como control; `test_token_inventado_no_hereda_la_guardia` con procesos reales; repetir una promoción ya no pierde el anterior.
Límite: la rama POSIX de la guardia no se ha ejecutado en este equipo, que es Windows.

T3 (RF-5, RF-7): añadidos `_decidir_promocion` para la PINN (reapertura en otro proceso con `readback.json`, decisión en el registro, luego puntero),
`--reabrir-candidato`, rebaja de `PROMOVIDO` sin candidato, rechazo limpio con código 2 de otra configuración,
`test_smoke_fallido_no_promueve` con la orden real de PINN, GRU, transformer y clasificador sobre artefactos ilegibles,
`test_resume_otra_semilla_no_reutiliza_metricas`, `test_resume_compatible_preserva_las_terminales` y `test_etapa_temporal_conserva_alias_gru`.
Reapertura correcta real en otro proceso: solo el índice de embeddings, que no pide GPU. La de las demás familias pide CUDA y pasa a T9, igual que la campaña
que el plan de T7 ligaba a T3; por eso **la vía correcta de la PINN no se ha ejecutado aún**: su decisión se probó con una reapertura simulada y su fallo, con la real.

T4 (RF-8): añadidos `registros_de` (el pronóstico se ve en `gru`), candidato y algoritmo en la etapa, columna «Evidencia» de la tabla,
`test_los_cuatro_estados_con_su_evidencia`, `test_promovido_del_registro_sin_activar_no_se_muestra_promovido`, `test_el_pronostico_se_ve_en_la_familia_gru`,
`test_pinn_del_registro_en_uso_por_su_puntero` y `test_importar_nucleo_sin_adaptadores`. `npm run build` correcto. Navegador real (Chromium, web del worktree en
el puerto 8791 con registro de ensayo): la tabla muestra PROMOVIDO, RECHAZADO, BLOQUEADO_POR_DATOS, ERROR_ENTORNO y «Pendiente de evidencia», leídos del DOM;
la captura de imagen falló en el navegador, así que no hay revisión visual de la imagen. Ese ensayo mostró una ruta a un informe inexistente en las
filas pendientes, y se corrigió. Datos de ensayo, no modelos reales.

- [x] T7. Completar los cuatro trabajadores ausentes y sus contratos con el runner. (RF-5, RF-6, RF-7, RF-13)
      Hecho cuando: existen y pasan ayuda/validación los CLI temporal, evolutivo, embeddings y QLoRA; el runner solo envía opciones aceptadas; se prueban informes reales de bloqueo y operaciones disponibles, exclusión GPU heredada y preservación del activo. Crear archivos no acredita ajustes completos ni aceptación integral.

T7, 2026-11-01: cuatro entrypoints implementados, `--dataset-v2` funcional en el
trabajador del asistente, corpus generativo separado mediante `--llm-dataset`,
guardia padre/hijo verificada en procesos reales y reportes atómicos con motivos.
Regresión final de código: 94 aprobadas, cero fallos/errores/omisiones.
Benchmark real GA/NSGA-II/DE: 30 semillas por algoritmo. Con fuentes reales, QLoRA
rechaza la huella antigua, GRU detecta fecha/potencia ausente y embeddings encontró
memoria insuficiente; ningún bloqueo se presenta como entrenamiento completado.
Se corrigieron cuatro hallazgos de revisión con pruebas RED/GREEN. Detalles y
límites en trabajadores (retirado el 2026-11-24, en git: `git show 2fd22a65:docs/TRABAJADORES_COORDINADOR_2026-11-01.md`).
Este cierre solo acredita los trabajadores/contratos de T7, no T3, 047 T7 ni 050.

- [x] T6. Instalar y verificar bibliotecas y pesos faltantes del catálogo local. (RF-12)
      Hecho cuando: el catálogo fijado, las pruebas de preparación, las descargas completas y las operaciones reales de bibliotecas/modelos tienen informes; `pip check` pasa sin cambiar las versiones previas del núcleo. Descargar no cierra entrenamiento, integración o aceptación eléctrica.
- [x] T8. Orden que construye el dataset y dice si está completo. (RF-14, RF-15)
      Hecho cuando: `pytest -q tests/test_construir_dataset_entrenamiento.py` en verde.
- [x] T10. PRESUPUESTO-HARNESS (auditoría del 18-11, C6: H09): `aplicacion/evaluacion_harness/ejecucion.py` acota cada
  llamada al proveedor y la campaña, y `adaptadores/evaluacion_harness/integracion.py` pasa los topes del entorno a la
  etapa del coordinador. (RF-16)
      Hecho cuando: `tests/test_harness_presupuesto.py` (043:RF-16: proveedor bloqueado sin promoción, cancelación que
      conserva todos los casos programados, presupuesto agotado, cancelación durante la llamada, topes no válidos) en
      verde, con rojo previo por aserción, y las pruebas del harness sin regresión. Sin GPU ni modelo real: la
      evaluación runtime real sigue en T9. Evidencia: `D:/csg/INTEGRA_54/auditoria_c0/c6/`.
- [x] T11. Trazas del asistente (auditoría del 05-12, R1; lote L4): `aplicacion/asistente/trazas.py` (nuevo) con la
  traza, su registro por espacio, el saneado y la comprobación de entregables; `ejecutor.ejecutar` la abre, la publica
  tras cada paso y la cierra también con la orden cancelada o fallida; `orquestador.ejecutar_proyecto` deja la del
  proyecto con cada etapa como herramienta y por padre de las órdenes de sus etapas; `GobiernoEquipo` guarda lo que se
  pidió y con qué confianza se entendió; la revisión diaria (`presentacion/web/retencion.py`) recorre
  `asistente_trazas`. (RF-18 a RF-24)
      Hecho cuando: `tests/test_asistente_trazas.py` (043:RF-18 a RF-24) en verde con su rojo previo, y las pruebas del
      ejecutor, el orquestador y el equipo sin regresión.
- [x] T12. Las trazas en el harness: `aplicacion/evaluacion_harness/trazas.py` (nuevo) mide el éxito por tipo de orden
  con su intervalo de Wilson y los fallos repetidos, y convierte las trazas cerradas en episodios; la orden
  `python -m convertersmartgrid.presentacion.evaluacion_harness.cli trazas --entrada <web> --salida informe.json
  --episodios episodios.jsonl` publica el informe con su huella. (RF-25, RF-26)
      Hecho cuando: `tests/test_asistente_trazas.py -k "tasa or episodios or harness"` en verde.
- [x] T13. El ciclo de la 050 cuenta los episodios de las órdenes (`episodios.jsonl` de T12) como datos nuevos de la
      Avance (2026-12-08): su familia de Colab (clasificador_informes) y su celda del cuaderno (113:RF-140 a RF-151); falta la corrida de Colab.
  familia del asistente y los usa al reentrenarlo. (RF-26)
      Hecho cuando: una prueba de `aprendizaje_continuo` con episodios de órdenes nuevos dispara el ciclo del asistente y
      uno sin episodios nuevos no lo dispara. Fuera del lote L4: `aprendizaje_continuo.py` y `vigilancia.py` son de
      otros dueños (feat/113), y aquí solo se deja el productor.
      Hecho el 2026-12-09: `aprendizaje_continuo.trazas_cerradas` cuenta las órdenes cerradas de cada espacio como datos
      nuevos (`nuevos_vinculados`, clave `ordenes`); con 20, la vigilancia pide el reentreno del asistente, y su corte avanza
      al reentrenarlo; `dataset_entrenamiento.importar_episodios_ordenes` las lleva al corpus (la exitosa, plata
      determinista; la fallida o sellada, cuarentena). `pytest -q tests/test_asistente_trazas.py -k 043_rf26`: 2 passed;
      con las pruebas del ciclo y la vigilancia, «123 passed in 47.16s».

T5: siete pruebas con Git y subprocesos reales pasaron; se verificaron las nueve
copias públicas. Catálogo y reproducción en reutilización GitHub (retirado el 2026-11-24, en git: `git show 2fd22a65:docs/REUSO_GITHUB_IA_2026-10-31.md`).
La implementación de adaptadores y su aceptación permanecen en 045–048.

T6: 33 paquetes instalados, cero versiones previas del núcleo cambiadas,
`pip check` correcto; nueve ensayos de entorno/GPU y un ensayo real Ipopt pasaron.
Catálogos fijados y descargas reanudables implementados; cinco modelos completos
verificados por segunda auditoría. Informe (retirado el 2026-11-24, en git: `git show 2fd22a65:docs/ACEPTACION_INTEGRAL_AGENTE_2026-10-31.md`).

Continuación local: BGE completó descarga y verificación de archivos/hashes;
E5 y nomic están disponibles. Se fijó la base Instruct-2507 NF4 para PEFT y se
preservó la variante FP16 como experimento archivado. Las pruebas nuevas de carga
están en `tests_ml/test_pesos_ia.py`; E5/CUDA encontró error Windows 1455 y el control
previo de RAM informó el bloqueo sin omitirlo; se conservan esos informes históricos.

Descargas terminadas: el catálogo canónico completo pasó una segunda auditoría
con cinco modelos verificados y cero activaciones; informe
`output/aceptacion_200_20261031/catalogo_completo_verificado.json`.
Con los pesos completos, los tres ensayos E5/BGE/NF4 terminaron con error previo
de recursos (1,54 GiB libres; requieren 3/4/6 GiB), sin cargar pesos ni omitirlos;
evidencia histórica `pesos_completos_precondiciones.xml`.

Corrección y cierre: el control ahora distingue RAM física y memoria comprometible
Windows, y los trabajadores CUDA salen antes de arrancar el siguiente. La ejecución
conjunta `tests_ml/test_pesos_ia.py` terminó con **3 aprobadas, cero omisiones** en
146,80 s (`pesos_cuda_integrales.xml`): codificación E5, pares BGE y un paso LoRA
NF4 con reapertura real en otro proceso. Pico NF4 4.209.276.928 bytes; diferencia
máxima de logits tras recarga 0,0. Adaptador y JSON conservados en
`output/aceptacion_200_20261031/nf4_adaptador_verificado/`, sin activación.
Qwen3:8b completó selección real de 27 órdenes, totalmente en GPU, con digest
fijado; nomic produjo dos vectores locales. Se cierra preparación/operaciones,
sin cerrar entrenamiento del agente, calidad ni aceptación eléctrica por arrastre.

Anotar aquí, al ejecutar cada tarea, revisión, datos/contexto, comando,
resultado, informe y limitaciones; no marcar casillas por existir código o por una
simulación que solo converge.


Ejecución 2026-10-31: ver registro y pendientes (retirado el 2026-11-24, en git: `git show 2fd22a65:docs/EJECUCION_IA_2026-10-31.md`).

Las tareas abiertas pueden contener código parcial: el registro distingue implementación, datos reales, verificación y aceptación pendiente.
