# Cierre verificable de la auditoría integral

Estado: aprobada (2026-12-06: ampliada con la raíz de datos por tipos, RF-27 a RF-33; falta T22, la migración real de esta máquina. Antes, cumplida el 2026-11-12: T13 con la suite completa y el candidato rc5 instalado; implementación integral solicitada por el usuario el 2026-11-02)

## Motivo

La auditoría del 2 de noviembre encontró fallos de arranque, de control previo por grupos,
de almacenamiento temporal y de trazabilidad. El usuario autorizó ejecutar todo el plan
M0–M10 y confirmó que incluye el asistente LLM y su equipo. Esta spec enlaza las
correcciones y guardas; no amplía silenciosamente specs ya cumplidas.

## Requisitos

- RF-1: EL SISTEMA conservará un registro de candidato, propietarios, cambios, dependencias y evidencia por fase del plan M0–M10.
- RF-2: CUANDO termine el proceso web iniciado por el lanzador, EL SISTEMA devolverá su código de salida real.
- RF-3: SI falta un recurso local referenciado por la compilación web, ENTONCES EL SISTEMA rechazará esa compilación antes de abrir una instancia nueva.
- RF-4: SI falla una compilación, ENTONCES EL SISTEMA conservará la compilación completa publicada anteriormente.
- RF-5: SI un miembro de un grupo no supera el control previo requerido, ENTONCES EL SISTEMA impedirá solicitar la importación del grupo.
- RF-6: EL SISTEMA comprobará antes de importar el mismo modelo efectivo que produjo el DGS, con el mismo perfil y los mismos alias.
- RF-7: SI falla el cálculo del control previo requerido, ENTONCES EL SISTEMA bloqueará la importación e informará el motivo.
- RF-8: EL SISTEMA instalará el frontend desde su lock verificado y declarará las versiones compatibles de Node y npm.
- RF-9: EL SISTEMA ejecutará las pruebas frontend en rutas con espacios y sin espacios con el mismo resultado.
- RF-10: EL SISTEMA dirigirá sus cachés y temporales administrados a raíces externas al checkout, separadas por proyecto y ejecución.
- RF-11: CUANDO publique un artefacto de forma atómica, EL SISTEMA preparará su staging en el volumen de destino.
- RF-12: CUANDO termine o cancele un trabajo, EL SISTEMA eliminará solamente sus temporales administrados sin retirar fuentes originales, modelos, informes ni evidencia durable.
- RF-13: CUANDO revise restos tras una interrupción, EL SISTEMA seleccionará exclusivamente temporales con propietario, estado terminal y ninguna referencia vigente.
- RF-14: EL SISTEMA comprobará las dependencias y los drivers por capacidad antes de anunciarla disponible.
- RF-15: EL SISTEMA verificará Python 3.12 y mantendrá coherencia entre la instalación principal y los extras requeridos para arrancar.
- RF-16: EL SISTEMA detectará nuevas violaciones de capas, ciclos e importaciones privadas mediante una guarda reproducible con excepciones explícitas que no puedan crecer sin revisión.
- RF-17: EL SISTEMA detectará divergencias entre el esquema público de la API y los tipos de respuesta consumidos por el frontend.
- RF-18: CUANDO solicite una operación remota, inferencia, indexado o compresión prolongada, EL SISTEMA la tramitará como trabajo con progreso y cancelación.
- RF-19: EL SISTEMA limitará el almacenamiento temporal de cargas y descargas mediante presupuestos configurables por trabajo.
- RF-20: EL SISTEMA generará una matriz requisito → implementación → prueba → ejecución → pendiente sin considerar una cita vacía como evidencia.
- RF-21: SI falta evidencia eléctrica o científica de una spec, ENTONCES EL SISTEMA conservará su aceptación pendiente sin sustituirla por pruebas con dobles.
- RF-22: EL SISTEMA registrará las herramientas, roles y permisos efectivos del asistente LLM sin conceder capacidades por la mera presencia de un modelo.
- RF-23: CUANDO coordine el equipo del asistente, EL SISTEMA vinculará cada acción con su responsable, entradas, salida, decisión de revisión y límites de concurrencia.
- RF-24: EL SISTEMA verificará el candidato integrado mediante instalación reproducible, regresión, build y arranque aislado, conservando los fallos y las exclusiones.
- RF-25: CUANDO reparta alimentadores entre procesos, EL SISTEMA limitará cada proceso a un hilo de cálculo numérico, salvo que el operador haya fijado otro valor.
- RF-26: SI un espacio guardado trae campos propios de una obra ya aplicada o su índice de cabecera, ENTONCES EL SISTEMA lo abrirá sin error y conservará esos campos en la respuesta.
- Aclaración de RF-5 y RF-7 (081:RF-57, decisión del usuario del 2026-11-03): el fallo de un miembro o del cálculo se propaga al grupo y se informa con su motivo, pero ya no impide importar; para únicamente la red vacía o la copia que no se pudo fijar (081:RF-59, 081:RF-60). Lo que resolvía el hallazgo ARQ-01, que el fallo de un miembro se perdía al comprobar el nombre del grupo, sigue exigido.

### Ampliación del 2026-12-06: una raíz de datos por tipos

Orden del usuario del 2026-12-06: los datos estaban repartidos y mezclados. En `output/web` del checkout había
21,6 GiB, con `_asistente` mezclando el registro de modelos, los modelos, los candidatos traídos de Colab
(15 GiB), el ciclo de aprendizaje, los datasets, los índices y la normativa del RAG y sus registros `.jsonl`;
`_digital_twin` juntaba modelos y la base de episodios; y la carpeta de datos de la ejecución
(`<runtime>/data/web` y `<runtime>/data/corpus_llm`) tenía los espacios junto a la cola, los vínculos, el
catálogo VNR y el agente MASAC. Cada módulo componía su subcarpeta desde la raíz del asistente. Recomendación
aceptada: una raíz fuera del código, fijada por una variable que conviva con `CSG_WEB_DATA` y, por defecto, la
carpeta de datos de hoy, con una carpeta por tipo.

- RF-27: EL SISTEMA guardará sus datos bajo una sola raíz, fijada por `CSG_DATOS` y, sin ella, la carpeta de datos de la ejecución, con una carpeta por tipo: `datasets`, `bases_de_datos`, `pronosticos`, `rag`, `modelos`, `espacios`, `registros` y `tmp`.
- RF-28: EL SISTEMA resolverá la ruta de cada tipo y de cada pieza de los datos en un único módulo, y ningún otro módulo ni guion compondrá esas rutas por su cuenta.
- RF-29: SI existe la disposición de antes de una pieza y no la de su tipo, ENTONCES EL SISTEMA leerá y escribirá la de antes hasta que se migre.
- Aclaración de RF-29: una carpeta de componente fijada a mano (`CSG_ASISTENTE_DATA`, `CSG_TWIN_DATA`, `CSG_AGENTE_DATA`, `CSG_EMPRESA_DATA`, `CSG_WEB_DATA`, o la que una herramienta o una prueba pasa como argumento) conserva su disposición interna de antes; una pieza que no existía nace ya en su tipo.
- RF-30: CUANDO el operador migre los datos, EL SISTEMA moverá cada pieza a su tipo solo por renombrado dentro del mismo disco, con un modo de simulación que no toca nada, sin borrar nunca `colab/traidos`, sin sobrescribir ningún destino, sin cambiar nada al repetirse y dejando un informe de cada movimiento.
- RF-31: MIENTRAS corre la suite de pruebas, EL SISTEMA usará una raíz de datos de la sesión y no leerá los datos del usuario (106:RF-17).
- RF-32: SI la raíz de datos queda dentro del checkout, de su repositorio principal o de la carpeta del programa instalado, ENTONCES EL SISTEMA la rechazará, y la versión instalada usará la carpeta de datos del usuario.
- RF-33: EL SISTEMA excluirá de git los restos locales de datos (`output/`, `data/`, `models/`, `*.sqlite3`…) sin ocultar ningún fichero versionado.
- RF-34: (2026-12-06, acota RF-27 y RF-32) MIENTRAS corra desde un árbol de desarrollo sin `CSG_DATOS`, EL SISTEMA usará como raíz de datos la carpeta `datos` de la raíz del repositorio principal, excluida de git, sin el identificador de la instalación en la ruta; los temporales seguirán fuera del repositorio. Esa carpeta es la única de dentro del repositorio que RF-32 admite; instalado, la raíz sigue en la carpeta de datos del usuario. (Usuario, 2026-12-06, al ver la raíz en `.convertersmartgrid-runtime/2b84792fb03419aa/data`: «¿a eso llamas reorganizar?, que salga a la raíz lo que corresponde».)
- RF-35: (2026-12-06) CUANDO el operador aplique la migración en Windows, EL SISTEMA dejará la raíz de datos con la compresión del sistema de ficheros, para lo que ya contiene y lo que se escriba después, e informará si el volumen no la admite. (Usuario, 2026-12-06, ante los 20,9 GB de la raíz: «no me parece correcto que ocupe tanto almacenamiento»; el 70 % era JSON, que comprime a un 6–12 %.)
- RF-36: (2026-12-06) CUANDO la migración mueva una pieza, EL SISTEMA rehará las rutas absolutas que apuntaban a ella en los registros con estado que la web vuelve a leer (lo preparado para Colab y los libros de demanda vigilados), siguiendo en orden los traslados de todas las migraciones anteriores, y no tocará los manifiestos con huella ni las custodias selladas. (Auditoría del 2026-12-06 tras la mudanza: `preparados.json` seguía apuntando a `<runtime>/data/web/<espacio>/runs/…`, y los candidatos traídos de Colab habrían vuelto «sin dato local».)

## Relación con specs existentes

036: arranque; 057: bloqueo antes de importar; 062: retención de siete días; 002:
arquitectura y contrato; 027 y 043–050: asistente, evaluación y gobierno; 061:
operación; 064: exclusión del motor nativo. Sus RF siguen vigentes y no se cierran
por aprobar esta spec. Las tareas nativas y científicas requieren su propia evidencia.

Ampliación del 2026-12-06: 018 (registro de vínculos, que sigue leyendo el de `output/web` como heredado, RF-18 y
RF-24), 047 (custodia del corpus LLM, que se reubica con `tools/reubicar_corpus_llm.py`), 086:RF-38 (datos de la
instalación fuera del programa), 106:RF-17 (la suite no lee los datos del usuario) y 113 (`colab/traidos`).

## Fuera de alcance

No se borran datos originales ni se declaran obsoletos archivos por nombre/tamaño/hash.
No se publican datos empresariales ni se invocan LLM externos con esos datos. No se
emite certificación acreditada ni se inventan resultados eléctricos o científicos.
Ampliación del 2026-12-06: no se migran los datos reales desde las pruebas ni desde un worktree (lo hace el
integrador con la web parada, T22); no se reorganiza el interior de cada espacio ni de cada pieza; no se copian
datos entre discos; las plantillas de informe de `output/modelos`, la evidencia de `output/e2e` y
`output/normativa_pide_*` no son datos de la web y no entran en la migración.

## Fundamento

Thomas (2017), tesis de maestría RWTH: https://swc-rwth.de/theses/software-architecture-conformance-analysis-large-scale-industrial-case-study/

De Silva (2014), tesis doctoral St Andrews: https://research-repository.st-andrews.ac.uk/handle/10023/5220

Li, Liang, Soliman y Avgeriou (2022), artículo en Journal of Software: Evolution and
Process: https://doi.org/10.1002/smr.2423

Justifican combinar conformidad estática, comportamiento observable y control de
deriva; no certifican este producto ni sus modelos. Consulta web: 2026-11-02.

Ampliación del 2026-12-06 (RF-27 a RF-33): la disposición sigue prácticas públicas de repositorios y despliegue,
citadas en el plan con lo que justifica cada una: Cookiecutter Data Science (datos y modelos fuera del control de
versiones, carpetas por tipo), la guía de empaquetado de Python sobre el diseño `src/`, The Twelve-Factor App
(configuración por variables de entorno), platformdirs y la especificación XDG (datos del usuario fuera de la
carpeta del programa) y la documentación de GitHub sobre `.gitignore`. Consulta web: 2026-12-06.
