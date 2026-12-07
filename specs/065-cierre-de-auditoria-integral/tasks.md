# Tareas — Spec 065

- [x] T1 Candidato aislado y coordinación de M0. (RF-1)
  Hecho cuando: registro, base y fronteras de escritura comprobados.
  Evidencia (2026-11-03): `pytest -q tests/test_trazabilidad_candidato.py` (registro por fase en `docs/implementacion065/progreso.md`).
- [x] T2 Propagación de códigos de salida del lanzador. (RF-2)
  Hecho cuando: batch real conserva 0/1/2/3 en pruebas aisladas.
  Evidencia (2026-11-03): `pytest -q tests/test_lanzador_exitcode.py` (0/1/2/3 con el batch real).
- [x] T3 Integridad y publicación completa del frontend. (RF-3, RF-4)
  Hecho cuando: faltantes y compilación fallida no publican un frontend incompleto.
  Evidencia (2026-11-03): `pytest -q tests/test_web_runtime_front.py` y `npm test` (`buildPreservado.test.mjs`).
- [x] T4 Bloqueo de grupos y paridad del modelo del control previo. (RF-5, RF-6, RF-7)
  Hecho cuando: pruebas negativas/positivas y reproducción de auditoría están verdes.
  Evidencia (2026-11-03): `pytest -q tests/test_preflight_contract.py tests/test_oraculo_corrige.py tests/test_powerfactory_fresh_report.py`; el bloqueo pasó a aviso por 081:RF-57 (aclaración de RF-5 y RF-7).
- [x] T5 Dependencias frontend y rutas con espacios. (RF-8, RF-9)
  Hecho cuando: ci/audit/test/build pasan con lock y Node/npm declarados.
  Evidencia (2026-11-03): `npm ci`, `npm audit` (0 vulnerabilidades), `npm run typecheck` y `pytest -q tests/test_frontend_rutas.py`.
- [x] T6 Raíces externas, staging y ciclo de vida de temporales. (RF-10, RF-11, RF-12, RF-13)
  Hecho cuando: import/pruebas/build/trabajos no crean temporales administrados bajo el checkout y protegen datos durables.
  Evidencia (2026-11-03): `pytest -q tests/test_runtime_paths.py tests/test_batch_staging_externo.py tests/test_publicacion_externa.py tests/test_workspace_runtime.py`.
- [x] T7 Capacidades runtime e instalación reproducible. (RF-14, RF-15)
  Hecho cuando: faltantes se diagnostican y un entorno limpio arranca con dependencias coherentes.
  Evidencia (2026-11-03): `pytest -q tests/test_web_runtime_dependencies.py tests/test_fijar_entorno.py`; venv nuevo de CPython 3.12.10 con `pip install -r requirements.txt -c constraints-python312-win.txt`, `pip check` sin conflictos, las diez capacidades disponibles y `/api/health` 200 en un puerto propio (`cierre_20261103/instalacion/` de la evidencia externa).
- [x] T8 Guardas de arquitectura y contrato API/frontend. (RF-16, RF-17)
  Hecho cuando: negativas deliberadas fallan y contratos positivos pasan.
  Evidencia (2026-11-03): `pytest -q tests/test_capas.py tests/test_contrato_api.py` y `tools/generar_contrato_api.py --check`.
- [x] T9 Trabajos prolongados y presupuestos de almacenamiento. (RF-18, RF-19)
  Hecho cuando: progreso, cancelación, cuotas y limpieza se verifican.
  Evidencia (2026-11-03): `pytest -q tests/test_operaciones_en_cola.py tests/test_descarga_cancelable.py`.
- [x] T10 Trazabilidad íntegra de RF y evidencia pendiente. (RF-20, RF-21)
  Hecho cuando: matriz enlaza fuentes/pruebas/resultados y no cierra aceptaciones ausentes.
  Evidencia (2026-11-03): `pytest -q tests/test_trazabilidad_candidato.py -k matriz_real`.
- [x] T11 Herramientas y equipo del asistente LLM verificados. (RF-22, RF-23)
  Hecho cuando: capacidades, permisos, roles, decisiones y concurrencia tienen pruebas positivas y negativas.
  Evidencia (2026-11-03): `pytest -q tests/test_asistente_equipo.py tests/test_asistente_equipo_web.py tests/test_asistente_web.py`.
- T12. Retirada el 2026-11-08 por orden del usuario, sin hacer: pasó a ser el conjunto R1 a R5 de la 086. Era: [DIgSILENT] Aceptaciones del plan por proyecto y caso. (RF-21)
- [x] T13 Regresión, instalación y arranque final del candidato. (RF-24)
  Hecho cuando: evidencia integrada conserva resultados y pendientes sin omisiones ocultas.
      Evidencia: suite completa del 2026-11-12 sobre 6306cc65 con las doce variables de datos reales y `-rs`: 8 682 aprobadas, 0 fallidas, 0 omitidas (59 min; `.git/puerta_calidad/6306cc65….json`). Candidato 1.0.0rc5 de esa revisión aceptado por `comprobar_entrega`; instalado con su `setup.exe` (Inno Setup, 171 s, PATH solo de System32) y doctor «listo para trabajar», y la QA actualizada de rc4 a rc5 con copia de datos.
- [x] T14 Un hilo de cálculo por proceso en el reparto. (RF-25)
  Hecho cuando: `pytest -q tests/test_batch_hilos.py` y `pytest -q tests/test_linea_base_001.py -k cuatro_procesos` en verde.
- [x] T15 Los espacios guardados se abren con el contrato de la API. (RF-26)
  Hecho cuando: `pytest -q tests/test_contrato_api.py tests/test_libros_por_anio_web.py` en verde y todos los `workspace.json` reales validan contra `EspacioRespuesta`.
- [x] T16 El cierre de dependencias rechaza versiones bajo la política de seguridad de la entrega. (RF-15, RF-24)
  Hecho cuando: `tests/test_fijar_entorno.py` prueba negativos y positivos, un entorno candidato cumple los mínimos y su auditoría actual queda documentada.
  Evidencia (2026-11-07): 26 pruebas de fijación sin omitidas; núcleo instalado offline desde 58 ruedas con hashes en entorno externo; constraints regenerados idénticos; pip check correcto y pip-audit actual de 58 dependencias sin vulnerabilidades conocidas. Evidencia externa `implementacion/p01_audit.json` del diagnóstico de producción.
- [x] T17 Puerta integral que conserva los ámbitos de backend, frontend y ML y sus fallos reales. (RF-24)
  Hecho cuando: `tests/test_verificar_entrega_integral.py` sin omitidas; las regresiones reales conservan sus registros y ninguna sustituye aceptación de dominio.
  Evidencia (2026-11-08): en c7e7216ca500e1ad6a05613d4933e7f7f4b00d8c, el módulo aporta 28 casos dentro de 297 aprobados, sin fallos, errores ni omitidos, en 118,68 s. Recibo externo `implementacion/p25_estatica_postg2_20261108/junit.xml`, SHA-256 b7a4279872298b754a0a3797a1d74a4cae4e76e97c44012b6757593bc78d835d. Las puertas mantienen backend/frontend/ML y propagan fallos. G2 c6ec permanece RECHAZADO con registros, XML e inventarios antes/después conservados; este cierre local no cierra T12/T13, G3, 086:T31 ni aceptación nativa/científica.
- [x] T18 Una raíz de datos por tipos y la ruta de cada pieza desde runtime_paths. (RF-27, RF-28, RF-29)
  Hecho cuando: `pytest -q tests/test_datos_por_tipo.py -k "tipo or runtime_paths or antigua or mano or defecto"` en verde y ningún módulo de `src/` ni `tools/` compone las rutas de antes (`test_nadie_mas_compone_las_rutas_de_los_datos`).
  Evidencia (2026-12-06): rojo por aserción contra el índice de `trabajo/datos-0612` y verde en el worktree (`<repositorio>/datos/registros/puertas/puertas_0512/datos/rojo.txt`; verde con las variables reales en `<repositorio>/datos/registros/puertas/puertas_0512/escalera/verde_reorg1.log`).
- [x] T19 Herramienta de migración idempotente por renombrado. (RF-30)
  Hecho cuando: `pytest -q tests/test_datos_por_tipo.py -k "migracion or ayuda or web_en_marcha"` en verde: simular no toca nada; aplicar mueve las catorce piezas del árbol de prueba, conserva `colab/traidos`, no sobrescribe, deja el informe y repetirla no mueve nada.
  Evidencia (2026-12-06): ídem, `<repositorio>/datos/registros/puertas/puertas_0512/escalera/verde_reorg1.log`.
- [x] T20 La suite con su propia raíz de datos y la raíz nunca dentro del código ni del programa. (RF-31, RF-32)
  Hecho cuando: `pytest -q tests/test_datos_por_tipo.py -k "suite or codigo or instalado"` en verde.
- [x] T21 `.gitignore` cubre los restos locales sin tapar ficheros versionados. (RF-33)
  Hecho cuando: `pytest -q tests/test_datos_por_tipo.py -k gitignore` en verde.
- [ ] T22 Migración real de los datos de esta máquina, con la web parada. (RF-30)
  Hecho cuando: `python tools/migrar_datos_por_tipo.py --simular` desde el checkout principal sin conflictos inesperados, `--aplicar` con salida 0 o con solo el conflicto del registro de vínculos de `output/web`, el mismo número de ficheros en `colab/traidos` antes y después, `CSG_ASISTENTE_REAL` apuntando a `<datos>/registros/asistente`, la web arrancada abre sus espacios y la suite completa sin omitidas.
  Avance (2026-12-06, 14:35, con la web parada): `--aplicar` movió 77 piezas a `bases_de_datos/`, `datasets/`,
  `espacios/`, `modelos/`, `rag/`, `registros/` y `tmp/`; `colab/traidos` con 402 ficheros antes y después; salida 2 por
  dos conflictos que se quedan en `output/web`: el registro de vínculos (018:RF-24, ya migrado al actual) y un
  `_mantenimiento/retencion.json` del 19-11, superado por el del 05-12 de la raíz nueva. `CSG_ASISTENTE_REAL` apunta a
  `<datos>/registros/asistente`. Informes: `<repositorio>/datos/registros/puertas/puertas_0512/datos/migracion_simulada.json` y
  `migracion_aplicada.json`.
  Avance (2026-12-06, tarde, RF-34, con la web parada): `--aplicar` llevó las 58 piezas de la raíz anterior a
  `<repositorio>/datos/<tipo>` (20,4 GB; la raíz anterior va primero en el plan para que los restos
  viejos de `output/web` no le quiten el sitio); salida 2 solo por esos dos restos; `colab/traidos` con 402 ficheros
  antes y después (`registros/puertas/puertas_0512/datos/migracion_raiz_aplicada.json`). A la vez, por orden del
  usuario, lo del conversor que estaba suelto en `D:/converter` entró en la misma raíz: la evidencia nativa
  (`registros/evidencia_nativa`, con `CSG_EVIDENCIA_NATIVA` actualizada), los registros de las puertas
  (`registros/puertas`), los diagnósticos, el archivo de worktrees y los libros de cargas distribuidas
  (`bases_de_datos/cargas_distribuidas`). Fuera quedan solo el código ajeno (otro repositorio, una librería
  externa), el intérprete del MCP, los worktrees y los temporales de la ejecución.
  Avance (2026-12-06, noche, RF-35, RF-36): la raíz quedó comprimida en NTFS y los registros con estado (lo preparado
  para Colab y los libros de demanda vigilados) reubicados (rojo y verde: `registros/puertas/puertas_0512/datos/rojo_065_rf35.log`, `verde_065_rf35.log` y `verde_065_rf36.log`). La web, arrancada con el código de este cambio,
  abrió los 35 espacios y todas sus pestañas sin errores de consola ni respuestas 404 o 500
  (`registros/puertas/puertas_0512/datos/auditoria_web_35.json`). La auditoría del mismo día tras la mudanza encontró y
  corrigió, cada una con su prueba en rojo y en verde: la retención diaria, que se paraba sin retirar nada (062 T6);
  la salida de una ejecución en otro espacio (017:RF-154), que se buscaba junto al registro de vínculos y no entre
  los espacios (`rojo_017_rf154_tipos.log`, `verde_017_rf154_tipos.log`); y la recalibración, que pasaba a la cadena
  solo la carpeta común de los libros y no cada uno por su tipo (028:RF-23, `rojo_028_libros_por_tipo.log`,
  `verde_028_libros_por_tipo.log`). Falta: la suite completa sin omitidas y abrir la web desde el acceso directo
  con el código integrado.
