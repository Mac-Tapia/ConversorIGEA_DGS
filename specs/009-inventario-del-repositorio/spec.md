# Spec 009 — Inventario del repositorio: cada fichero con su módulo y su spec

Estado: cumplida (2026-10-14, verificación RF por RF); aprobada el 2026-10-10 · Fecha: 2026-10-10 · Origen: revisión pedida por el usuario el 2026-10-10

## Contexto y objetivo

El usuario pide el 2026-10-10 que todas las specs estén al día y completas, que cada
fichero del proyecto pertenezca a un módulo y a una spec, que no haya ficheros
duplicados ni sueltos, y que la documentación esté actualizada. La revisión de ese día
encontró:

- 16 herramientas de `tools/` que nada llama, sin pruebas ni documentación. De ellas,
  10 eran de campañas pasadas: la «production readiness» del 2026-09-21, tres auditorías
  de ternas del 2026-09-11 que solo arrancaban con `tests/` en el `PYTHONPATH`, y un
  guion que subía el árbol por la API REST de GitHub.
- `CODIGO_FUENTE.md`, el índice del código, nombraba 12 de los más de 100 módulos.
- Ningún documento de uso explicaba la calibración a la máxima, la verificación de la
  convergencia ni el perfil de empresa.
- La spec 004 tenía su validación sin marcar, con todos sus RF ya cubiertos.
- `config/line_type_aliases.json`, con alias de códigos de Empresa A, estaba en git.
- 17 funciones y clases de `src/` que nada usaba, y dos herramientas con un alimentador o
  rutas de Empresa A fijados.

Nada impedía que volviera a pasar: un fichero nuevo sin índice ni prueba no rompía nada.

## Usuarios / actores

- Desarrollador del proyecto, que necesita saber qué hace cada fichero y qué lo rige.
- Ingeniero de planificación, que lee el README y el manual de órdenes.

## Historias de usuario

- H1: Como desarrollador quiero un índice completo del código, con la spec de cada
  módulo, para saber dónde tocar y qué requisito respeto.
- H2: Como desarrollador quiero que la suite falle si aparece un fichero suelto, para
  que el repositorio no vuelva a acumularlos.

## Requisitos funcionales (EARS)

Índice

- RF-1: EL SISTEMA tendrá en `CODIGO_FUENTE.md` un índice que liste cada módulo Python
  versionado de `src/` y cada herramienta de `tools/`, con lo que hace y la spec que lo
  rige.
- RF-2: SI un módulo de `src/` o una herramienta de `tools/` versionados no figuran en el
  índice, ENTONCES la suite fallará nombrándolos.
- RF-3: SI el índice nombra un fichero que no existe, ENTONCES la suite fallará
  nombrándolo.

Herramientas

- RF-4: EL SISTEMA retirará las herramientas de campañas pasadas que nada usa:
  `_enrich_production_readiness_retry.py`, `_publish_to_github.py`, `_retry_pf_gaps.py`,
  `_retry_pf_timeouts.py`, `_run_production_pf_batch.py`, `_write_production_readiness.py`,
  `prod_readiness_sample.py`, `audit_ternas_backbone.py`, `audit_ternas_classify.py` y
  `audit_ternas_ug.py`.
- RF-5: SI una herramienta de `tools/` importa de `tests/`, ENTONCES la suite fallará.
- RF-6: EL SISTEMA dará a cada herramienta de `tools/` un docstring que diga, en español,
  para qué sirve y cómo se invoca.
- RF-7: CUANDO se ejecuta una herramienta de `tools/` con `--help`, EL SISTEMA terminará
  con el código 0 sin necesitar DIgSILENT ni datos de la distribuidora.
- RF-8: EL SISTEMA no fijará en una herramienta las rutas de los datos de la
  distribuidora: las recibirá por argumentos.
- Aclaración de RF-8 (2026-11-14, rebase de la evaluación final 2.A sobre 00d30651): tampoco el código de `src/` ni
  el de `tools/`, docstrings incluidos, nombrará carpetas de la máquina del desarrollo (las de trabajo de la unidad o el
  perfil de un usuario): el docstring de una herramienta es su `--help`, y un ejemplo con una de esas carpetas manda al
  usuario a una ruta que en su equipo no existe.

Specs

- RF-9: SI una spec dice «cumplida» y tiene tareas sin marcar, ENTONCES la suite fallará.
- RF-10: SI una prueba cita un `NNN:RF-n` que la spec `NNN` no define, ENTONCES la suite
  fallará.
- RF-11: SI una spec tiene marcadas todas sus tareas, salvo las que hace el usuario en
  DIgSILENT, y un RF suyo no lo cita ninguna prueba, ENTONCES la suite fallará
  nombrándolo.

Documentación

- RF-12: EL SISTEMA describirá en `docs/MANUAL_COMANDOS.md` cada orden del CLI
  `convertersmartgrid` y cada herramienta de `tools/`.
- RF-13: EL SISTEMA describirá en el README la pestaña «Cargas en DIgSILENT» con sus tres
  pasos y el perfil de empresa.

Configuración

- RF-14: EL SISTEMA no versionará en `config/` ficheros con datos de una distribuidora:
  se versionan los `*.example.*`, los perfiles genéricos y los perfiles de empresa de
  `config/perfiles/`, que solo llevan convenciones (spec 002, RF-35); el resto queda en local.

Código

- RF-15: SI una función o clase de nivel superior de `src/` no la usa nada (ni su
  módulo, ni otro módulo, ni `tools/`, ni las pruebas, ni el front), ENTONCES la suite
  fallará nombrándola. Las rutas de FastAPI cuentan como usadas.
- RF-16: EL SISTEMA no tendrá en `docs/` ningún fichero versionado que no alcance algo vivo (el código, una prueba, una
  spec, un manual, una configuración o lo que el código lee por carpeta), directamente o por una cadena de citas. Con la
  auditoría de limpieza del 2026-11-24 se retiraron 47 documentos históricos (sus citas apuntan a git) y se fundieron en
  `docs/MANUAL_COMANDOS.md` los dos procedimientos que seguían vigentes.
- RF-17: EL SISTEMA guardará cada conjunto, calibración o medición de una evaluación en `docs/evaluaciones/<spec>/`,
  con `<spec>` el número de la spec que la mide, y cada candado `*_LOCK.json` en `docs/candados/`. Caso real
  (2026-12-06): 37 JSON de evaluación y de candados estaban en la raíz de `docs/`, mezclados con los manuales.
- RF-18: SI la raíz de `docs/` tiene un JSON versionado que ningún fichero sellado de `docs/evaluaciones/` cita por su
  ruta, ENTONCES la suite fallará nombrándolo. Un sellado no se reescribe, así que lo que cita por su ruta se queda donde
  lo cita (`docs/CONJUNTO_MAESTRO_CALIBRACION_077.json`, que nombra la calibración sellada del 077).
- RF-19: SI un módulo de `src/` no se alcanza por importación desde ningún punto de entrada (la web, la CLI, un
  entry-point de `pyproject.toml`, una herramienta de `tools/`, el cuaderno de Colab o una herramienta que lo lee como
  fichero), ENTONCES la suite fallará nombrándolo. Un módulo que solo importan las pruebas es un flujo suelto: se engancha
  al flujo que lo pide su spec o se retira. El 2026-12-09 había 31 así, con sus pruebas en verde (orden del usuario: «nada
  debe quedar sin flujo, suelto, huérfano; todo operativo, hilado»).
- RF-20: CUANDO un módulo lea lo que deja otro según el registro de vínculos (`config/modulos/vinculos.json`), EL
  SISTEMA lo declarará también como entrada de su contrato (`dominio/contratos_modulos.py`), y SI un vínculo no tiene
  su entrada, ENTONCES la suite fallará nombrándolo.
- RF-21: SI un módulo de `src/` solo se alcanza desde una herramienta de `tools/` que la web no lanza, ENTONCES la
  suite fallará nombrándolo; las herramientas que la web no lanza se declaran una a una como de desarrollo, con su
  motivo, y la lista no tendrá ninguna que la web sí lance.
- RF-22: SI un fichero JSON que escribe `src/` no lo lee ningún otro fichero (de `src/`, `tools/`, el frontend, Colab o
  los cuadernos), ENTONCES la suite fallará nombrándolo, salvo que esté declarado con su motivo (una salida para el
  operador o para otra máquina).

## Casos límite

- Un `__init__.py` vacío: cuenta como el paquete, se lista por su carpeta.
- Un `.bat` de `tools/`: se lista, pero no se ejecuta con `--help`.
- Una spec sin `tasks.md` (la 002 hasta tener plan): no se le aplica RF-11.
- Documentos históricos (`docs/superpowers/`, `docs/DIAGNOSTICO_*`): se listan como
  históricos y no se actualizan.
- Los Markdown de la raíz de `docs/` con fecha en el nombre (`AUDITORIA_RAIZ_2026-11-03.md`,
  `DIAGNOSTICO_BACKEND_FRONTEND_2026-09-22.md`) se quedan en la raíz: el corpus del asistente lee `docs/*.md` (077:RF-1)
  y los marca como históricos por estar ahí con su fecha (077:RF-7); en una subcarpeta saldrían del corpus medido.

## Fuera de alcance

- Mover los módulos a capas: es la spec 002.
- Los skills de terceros de `.claude/skills/`, que no son del proyecto.
- Reescribir los documentos históricos.

## Criterios de finalización

- `grep -rnoE "009:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-15.
- Suite completa en verde con las tres variables `CSG_*`.
