# Plan — Spec 065

Ejecución de producción del 2026-11-07, P01: `tools/fijar_entorno.py` aplica los mínimos
de `config/entrega.json` antes de emitir constraints; los mínimos se comprueban contra
el cierre solicitado, sin exigir extras ajenos. Las versiones corregidas se conservan
en el lock del candidato y la auditoría CVE sigue siendo una puerta independiente.

P03: `tools/verificar_entrega_integral.py` consume el runner existente para `tests/`
y añade frontend test/typecheck/build, auditorías y `tests_ml` en edición completa.
Las pruebas usan procesos reales, TAP/JUnit y negativos de omisión/timeout. La salida
mantiene aceptación eléctrica, científica y operativa pendientes hasta sus evidencias.

La orden del usuario autoriza implementar el plan integral sin pausas entre fases.
Contrato: spec.md, constitución y specs enlazadas. Base inicial: f5c9c89d;
worktree propio codex/mejoras-auditoria-integral. Evidencias voluminosas fuera del código.

| Fase | Implementación | RF | Verificación |
| --- | --- | --- | --- |
| M0 | Registro en .agents/coordination/ACTIVE.md y ledger por este plan | 1 | candidato, propietario, interfaces, hashes y cambios ajenos preservados |
| M1 | run_gui.bat, web/runtime.py, publicación de frontend | 2–4 | batch real aislado; recursos faltantes; build interrumpido |
| M2 | web/services.py y contrato de conversión/reconstrucción | 5–7 | individuales/grupos positivos y negativos; paridad efectiva; fallo cerrado |
| M3 | frontend/package*.json y pruebas de rutas | 8–9 | npm ci, npm audit, test y build con/sin espacios |
| M4 | política común de rutas, workspace, subidas y staging | 10–13,19 | rutas externas, propiedad, cancelación/crash, publicación y protección de referencias |
| M5 | runtime por capacidades, manifiestos Python y lock de instalación | 14–15 | faltantes por capacidad, versión y entorno limpio |
| M6 | guarda AST de arquitectura, contratos API y generación de tipos | 16–17 | violación deliberada falla; esquema y tipos no divergen |
| M7 | JobManager para llamadas lentas y ZIP | 18–19 | admisión, progreso, cancelación y cuotas sin dejar parciales |
| M8 | lector de specs, matriz de trazabilidad y documentación canónica | 20–21 | referencias reales, citas vacías, semántica y evidencia de ejecución |
| M9 | aceptación nativa por proyecto y evaluación/gobierno del LLM y equipo | 21–23 | no mezclar sistemas ni sustituir evidencia científica; herramientas y decisiones auditables |
| M10 | combinación, instalación, regresión y arranque del candidato | 24 | evidencia del mismo código, hash, build y proceso |

Rutas y staging se acuerdan antes de cambiar consumidores. Los agentes escriben en
superficies separadas; el integrador actualiza pyproject, índice y specs generadas.
El motor nativo sigue serializado. Las tareas se cierran con resultados, no con número
de citas ni con ausencia de error. Los estados parciales quedan visibles en el ledger.

Corrección Windows (2026-11-08, RF-24): `verificar_candidato` admite `--trabajo-root`
externo y crea una raíz corta propia automáticamente para la suite completa en Windows;
la evidencia permanece en `--output-dir`. El registro enlaza ambas ubicaciones y conserva
su propietario. La consulta de Python tiene plazo y termina solo su árbol propio, con
identidad de creación; la salida binaria conserva bytes nativos no UTF-8. Las cachés
generadas se marcan para reconfigurarlas sin desplazar los datos de la ejecución ni
los overrides manuales. Los avisos del puerto ocupado también conservan esa salida
binaria. Verificaciones enfocadas en `test_verificar_candidato`, `test_runtime_paths`
y `test_lanzador_web`; la regresión completa sigue siendo una puerta independiente.

Cobertura de la huella (2026-11-08, RF-1/20/24): se observan los requisitos y locks
de todas las capacidades declaradas en la raíz, el instalador, las licencias
entregadas y las dos referencias de comparación TXT/MDB. Cambiar o retirar
cualquiera invalida la observación anterior. Las demás salidas, modelos y cachés
siguen fuera de esa selección. Una regresión por mutación reproduce diez omisiones
con la selección anterior; ambos módulos de trazabilidad/verificador pasan 81
pruebas en el entorno integral Python3.12.16. Es comprobación enfocada, sin cerrar
M10 ni sustituir el instalador, la suite completa o la aceptación del dominio.

La misma selección incluye `tests_ml/` y los catálogos `docs/candados/*_LOCK.json`, que
consume la edición completa. Se reprodujeron otras tres omisiones por mutación;
trazabilidad, verificador y entrega integral pasan 110 pruebas enfocadas.

Integración P23 (2026-11-08, RF-24 y 002:RF-19): las dos ediciones ejecutan
también el lint de fronteras del frontend. Un cruce real entre features debe
rechazar la comprobación y la entrega, aunque tipos y compilación sean correctos.
La prueba invoca el linter real mediante el mismo comando del plan; conserva
un caso positivo y el stderr/código 1 de la violación. No sustituye la revisión
visual ni la regresión backend completa.

## Raíz de datos por tipos (RF-27 a RF-33, 2026-12-06)

### Disposición final

```
<CSG_DATOS>                      por defecto <runtime>/data (en desarrollo, D:/converter/.convertersmartgrid-runtime/<id>/data;
                                  instalado, %LOCALAPPDATA%/ConverterSmartGrid/datos/runtime/data)
  espacios/<id>/                 <- <runtime>/data/web/<id> (y output/web/<id> si lo hubiera)
  bases_de_datos/
    gemelo/                      <- _digital_twin/{episodios.sqlite3, objetos/}
    vinculos_pf.json             <- <runtime>/data/web/vinculos_pf.json (el de output/web queda como heredado, 018:RF-24)
    empresa/                     <- _empresa
    vnr_catalogo/                <- _vnr_catalog
  datasets/
    aprendizaje/                 <- _asistente/aprendizaje
    asistente/                   <- _asistente/dataset
    maestro_real/                <- _asistente/maestro_real
    pide_dataset/                <- output/pide_dataset
    vnr_salidas/                 <- _vnr_output
  pronosticos/                   (reservado: hoy los pronósticos van con su espacio, 089)
  rag/
    indice/ normativa/ redaccion/ conocimiento/   <- _asistente/…
    corpus_llm/                  <- <runtime>/data/corpus_llm
  modelos/
    model_registry/              <- _asistente/model_registry
    asistente/                   <- _asistente/modelos
    colab/                       <- _asistente/colab (con traidos/: nunca se borra)
    gemelo/ gemelo_temporal/     <- _digital_twin/modelos, _digital_twin/modelos_temporales
    agente_masac/                <- _agente_masac
  registros/
    asistente/                   <- el resto de _asistente: *.jsonl, *.json, observacion/, conversion_outbox/, training/
    trabajos/ mantenimiento/ aceptacion/   <- _trabajos, _mantenimiento, _aceptacion
    migracion_datos/             informes de tools/migrar_datos_por_tipo.py
  tmp/                           temporales administrados (CSG_TEMP_HOME por defecto) y vnr_subidas/ (<- _vnr_uploads)
```

### Módulos (RF-27, RF-28, RF-29)

`dominio/runtime_paths.py` es el único sitio: `raiz_datos()` (CSG_DATOS, CSG_WEB_DATA o `<runtime>/data`),
`ruta_datos(tipo, *partes)`, la tabla `DISPOSICION` (componente de antes y subcarpeta → tipo y ruta),
`ruta_componente(componente, *partes)` (variable del componente, disposición nueva o heredada),
`ruta_vecina(base, origen, destino)` y `junto_a_espacios(raiz, componente)` para quien recibe una carpeta y deriva otra
(antes `registro.raiz.parent / 'aprendizaje'`, `almacen.raiz().parent`, `store.root / '_trabajos'`), y
`plan_de_migracion()`. Encima, sin lógica propia: `almacen.ruta(*partes)`, `buffer.ruta_gemelo(*partes)`,
`conjuntos_aprendizaje.carpeta_aprendizaje(registro)`, `workspace.registro_vinculos(raiz)` y
`services.espacios_del_asistente()`. Los consumidores (app, services, copia_datos, retención, sello de aceptación,
VNR, oráculo, destilación, índice, maestro real, transformer, entrenamiento remoto y los guiones de `tools/`) llaman a
estas funciones; `tests/test_datos_por_tipo.py` busca en `src/` y `tools/` las composiciones de antes y falla si
reaparece una.

Decisiones, con la alternativa descartada:

- **Raíz por defecto `<runtime>/data`**, no `<runtime>/data/web`: ya era la carpeta de datos (tenía `web/` y
  `corpus_llm/`) y deja los espacios como un tipo más. Descartado crear otra raíz nueva: obligaría a mover entre
  carpetas madre sin necesidad.
- **`CSG_WEB_DATA` convive**: sigue fijando los espacios; si es la única variable, los tipos van dentro de ella, como
  antes `_asistente`. Así las entregas y pruebas que la fijan no cambian de sitio. Descartado retirarla: rompería las
  instalaciones que la usan (Twelve-Factor: la configuración es del entorno, no del código).
- **Carpeta de componente fijada = disposición de antes** (Aclaración de RF-29): con `CSG_ASISTENTE_DATA`,
  `CSG_TWIN_DATA`… o una carpeta pasada como argumento, todo va dentro de ella. Las ~90 pruebas y las herramientas
  que trabajan sobre una copia (`--almacen`, `--raiz`) siguen igual. Descartado reescribirlas: sin ganancia y con riesgo.
- **Herencia por pieza** (RF-29): la nueva si existe; si no, la de antes si existe; si no, la nueva. Una pieza que
  nunca existió nace ya en su tipo. Es la misma regla que RF-12 aplicó a `output/web` frente a la carpeta de ejecución.
- **`objetos/` con `episodios.sqlite3` en `bases_de_datos/gemelo`**: el índice SQLite y sus objetos son una sola base
  (el búfer comprueba el uno contra los otros); separarlos rompería su consistencia. Los modelos del gemelo, en cambio,
  van a `modelos/`.
- **Los `.jsonl` del asistente en `registros/asistente`**, también `ejemplos.jsonl` y `ordenes_maestro.jsonl`: son
  registros de solo añadir (026:RF-28); los datasets que se construyen con ellos van a `datasets/`.
- **`colab/` entero en `modelos/colab`**: `traidos/` son candidatos de modelo y sus registros de preparados y rechazados
  los describen; separarlos haría que la puerta local (113) los buscase en dos sitios.
- **`aprendizaje/` en `datasets/`** (por la orden del usuario): guarda el plan, las preparaciones y los ciclos, que son
  los conjuntos con los que se entrena.
- **`pronosticos/` reservado**: el pronóstico de cada alimentador depende de la medición de su espacio (089) y se queda
  en él; el tipo existe para los pronósticos de sistema.
- **Temporales en `tmp/`**: `CSG_TEMP_HOME` por defecto es `<raíz>/tmp`; los restos de `<runtime>/tmp` se siguen
  reconciliando (RF-13) hasta vaciarse.
- **Vínculos**: `bases_de_datos/vinculos_pf.json`; el de `output/web` y el de `<runtime>/data/web` siguen siendo
  registros heredados que 018:RF-24 lee y vacía en el actual.

### Migración (RF-30)

`tools/migrar_datos_por_tipo.py` lee `plan_de_migracion()` y mueve con `os.rename` solo dentro del mismo volumen; nunca
copia ni borra. Si el destino existe, fusiona carpeta a carpeta; un fichero en los dos lados se queda y se anota como
conflicto. `--simular` (por defecto) no toca nada y lleva en memoria los destinos que ocuparía; `--aplicar` exige la web
parada (nada escucha en su puerto) y deja el informe en `registros/migracion_datos/`. Cuenta los ficheros de
`colab/traidos` en orígenes y destinos antes y después: si no cuadran, sale con 3. Repetirla solo anota ausentes y los
conflictos que queden. Descartado copiar y borrar: duplicaría 21,6 GiB y abriría una ventana de pérdida.

### Buenas prácticas de repositorio y despliegue (RF-31 a RF-33)

- **Solo código, configuración de ejemplo, docs y pruebas en el repositorio, con el diseño `src/`** que ya existe. La
  guía de empaquetado de Python explica que el diseño `src/` evita importar por accidente el árbol de trabajo en vez
  del paquete instalado y separa lo que se distribuye
  (https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/). Comprobación: la guarda de capas
  (RF-16) y `tests/test_inventario.py` (spec 009).
- **Datos, modelos, datasets, índices y bases fuera de git, en la raíz por tipos.** Cookiecutter Data Science separa
  `data/` y `models/` del código y los deja fuera del control de versiones porque son grandes, cambian por ejecución
  y se reconstruyen desde la fuente (https://cookiecutter-data-science.drivendata.org/opinions/). Comprobación:
  `test_la_raiz_de_datos_nunca_dentro_del_codigo` (RF-32) y `test_cada_pieza_sale_de_runtime_paths` (RF-28).
- **`.gitignore` cubre cualquier resto local** (`output/`, `/data/`, `/models/`, `/modelos/`, las carpetas de los
  tipos en la raíz, `*.sqlite3`, `*.sqlite`, `*.db`) **sin ocultar ficheros versionados**: los patrones de carpeta van
  anclados a la raíz (`/models/`), porque `models/` a secas taparía `src/…/entrada/vnr/models/`. GitHub documenta que
  un patrón ignora también lo ya existente en subcarpetas y que `git ls-files -ci` muestra lo versionado que coincide
  (https://docs.github.com/en/get-started/getting-started-with-git/ignoring-files). Comprobación:
  `test_gitignore_cubre_los_restos_sin_ocultar_versionados` (RF-33), con `git check-ignore --no-index` y
  `git ls-files -ci -x <patrón>` vacío para cada patrón del bloque.
- **Configuración por variables** (`CSG_DATOS`, `CSG_WEB_DATA`, `CSG_TEMP_HOME`…), nunca rutas fijas en el código:
  The Twelve-Factor App, factor III, guarda en el entorno lo que cambia entre despliegues
  (https://12factor.net/config). Comprobación: `test_una_raiz_con_una_carpeta_por_tipo` y
  `test_por_defecto_la_carpeta_de_datos_de_la_ejecucion` (RF-27).
- **La versión instalada usa la carpeta de datos del usuario, nunca la del programa**: `runtime_paths.raiz_local` ya
  resuelve `CSG_DATOS_HOME` o `%LOCALAPPDATA%/ConverterSmartGrid/datos` (`$XDG_DATA_HOME` fuera de Windows), el mismo
  criterio que `platformdirs.user_data_dir` (https://platformdirs.readthedocs.io/) y la especificación XDG Base
  Directory (https://specifications.freedesktop.org/basedir-spec/latest/); no se añade la dependencia porque el
  equivalente ya existe y lo usa 086:RF-38. Comprobación: `test_instalado_usa_la_carpeta_de_datos_del_usuario` (RF-32).
- **La suite no lee los datos del usuario**: `tests/conftest.py` fija `CSG_DATOS` en la carpeta de la sesión aunque el
  entorno trajera la del usuario, y los heredados de `output/` del checkout real son la carpeta vacía de la sesión
  (106:RF-17). Comprobación: `test_durante_la_suite_la_raiz_de_datos_es_de_la_sesion` (RF-31).

### Pruebas

`tests/test_datos_por_tipo.py`, todas sobre `tmp_path` y sin datos reales: rojo por aserción contra el índice de
`trabajo/datos-0612` (13 fallidas) y verde con el cambio. Además las afectadas con las variables reales de
`config/suite_completa.json` y `-rs`.
