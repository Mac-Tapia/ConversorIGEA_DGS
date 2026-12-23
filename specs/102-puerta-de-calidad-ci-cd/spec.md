# Spec 102 — Puerta de calidad: ningún commit ni subida con la suite en rojo

Estado: aprobada (2026-12-05: RF-49 a RF-55, T29, la puerta por diferencia; RF-44 a RF-48, T28, la GPU del commit en su propia sesión; 2026-11-14: RF-24 a RF-29, H13; 2026-11-15 ampliada por orden del usuario con RF-11 y RF-5 aclarados, T18 a T20: queda T20, la comparación de la suite entera repartida con la de una sola sesión; antes cumplida 2026-11-10: T4 con la suite completa sin omitidas y GitHub Actions en verde) · Fecha: 2026-11-09 · Origen: usuario, 2026-11-09: «debe tener o implementar CI/CD, no quiero ver más
fallas repetitivas; esas cosas ya se habían superado, pero veo que sigue fallando».

## Contexto y objetivo

El 2026-11-08 dos commits (`0764411e` y `c64ec087`) entraron en `main` con tres pruebas en rojo: el plan de la 013 citaba
un documento que no existe, la T12 de la 065 se retiró sin ajustar su prueba y el aprendizaje del gemelo leía una carpeta
que su prueba no tenía. Nada lo impedía: el repositorio no tenía CI y los ganchos de `.githooks/` solo regeneraban el
catálogo de la arquitectura (spec 090). El objetivo es que un commit no entre con pruebas en rojo, que una subida no salga
sin la suite completa en verde y sin omitidas, y que GitHub repita en cada subida la parte que puede correr allí.

## Usuarios / actores

Toda persona o agente que haga commit o suba `main` desde un clon con los ganchos activos, y GitHub Actions.

## Requisitos funcionales (EARS)

Antes del commit

- RF-1: CUANDO se hace un commit, EL SISTEMA correrá las pruebas de gobierno del repositorio: inventario, trazabilidad y
  estado de las specs, y auditoría de raíz.
- RF-2: CUANDO se hace un commit, EL SISTEMA correrá también las pruebas de los ficheros de prueba del commit y las que
  nombran un módulo de `src/` o una herramienta de `tools/` del commit.
- RF-3: SI alguna prueba de RF-1 o RF-2 falla, ENTONCES EL SISTEMA detendrá el commit y nombrará las pruebas que fallan.
- RF-4: CUANDO el commit solo trae ficheros que no son de código ni de specs, EL SISTEMA correrá solo las pruebas de RF-1.

Antes de subir

- RF-5: CUANDO se sube a la rama principal (`main`), EL SISTEMA correrá la suite completa con todas las variables de datos reales (ver RF-18).
  - Aclaración (2026-11-15, PUERTA-XDIST, encargo de c2 por orden del usuario): CUANDO la puerta corra la suite entera
    (la subida, `--ci`, `--arbol` o un commit que la pide) y estén instalados pytest-xdist y psutil, EL SISTEMA medirá la
    memoria libre al arrancar y la repartirá en N procesos de CPU: N = (libre − `RESERVA_GIB`) / `GIB_POR_PROCESO`, con
    el tope `PROCESOS_MAXIMOS` (`CSG_PUERTA_PROCESOS`) y el de CPU. Con N ≥ 2, lo que no admite paralelo (la GPU por su
    marca `gpu` y los ficheros de `EN_SERIE` de `tests/conftest.py`, marca `serie`) corre en una sesión «serie», una
    prueba tras otra, a la vez que el resto en «reparto» (`-n N−1 --dist loadfile` desde N = 3); después, «a_solas» (lo
    que mide tiempos o el árbol entero) sin nada más. Las tres juntas son la suite entera y el juicio suma sus junit. SI
    no está pytest-xdist, o no hay memoria para dos, ENTONCES N = 1, una sola sesión, la orden de siempre, y lo dice.
    No cambia nada más: el junit, las variables, «0 fallidas, 0 omitidas», el gancho y el pre-push.
- RF-6: EL SISTEMA leerá las variables de datos reales de un fichero local fuera de git, o del entorno.
- RF-7: SI falta una variable de datos reales o su ruta no existe, ENTONCES EL SISTEMA detendrá la subida y la nombrará.
- RF-8: SI alguna prueba falla, ENTONCES EL SISTEMA detendrá la subida y nombrará las pruebas que fallan.
- RF-9: SI alguna prueba se omite, ENTONCES EL SISTEMA detendrá la subida y nombrará cada omitida con su motivo.
- RF-10: CUANDO la suite completa pasa sin omitidas, EL SISTEMA guardará el resultado con la revisión que se probó.
- RF-11: CUANDO se sube una revisión que ya pasó RF-10 con el árbol limpio, EL SISTEMA no volverá a correr la suite.
  - Aclaración (2026-11-15, PUERTA-ESPECULATIVA, encargo de c2 por orden del usuario): vale también para un ÁRBOL. La
    suite entera corrida con `tools/puerta_calidad.py --arbol` fuera de wt_integra, sobre el árbol T del índice
    (`git write-tree`, con el disco igual al índice), con los datos reales, deja su veredicto en
    `.git/puerta_calidad/arbol_<T>.json`, publicado con la escritura atómica única (001:RF-5) y firmado con el sha256 de
    cada junit (copiado al lado), el de la puerta, las variables que vio pytest (las de la puerta y las del fichero
    local, nombre y valor), el entorno (Python, sha256 del lock de dependencias y de los paquetes instalados) y la hora.
    CUANDO el gancho del commit tenga ese mismo árbol en el índice y el veredicto valga, EL SISTEMA no repetirá la
    suite, lo citará en su salida y dará su línea de siempre («Puerta de calidad: N pruebas, 0 fallidas, 0 omitidas.»).
    SI hay cualquier duda (otro árbol, otra puerta, otras variables, otro lock, otro Python u otros paquetes, un junit
    que no cuadra con su sha256 o que releído no da el mismo total, un veredicto con fallidas u omitidas, sin fecha, del
    futuro o de hace más de `HORAS_VEREDICTO_ARBOL` horas, 12 por omisión, `CSG_PUERTA_HORAS_VEREDICTO`), ENTONCES EL
    SISTEMA correrá lo de siempre: la suite entera si el commit la pide. Si el árbol cambia durante la suite, no queda
    veredicto aprobado.
  - Condición (2026-11-15, v2, auditor 0d): la reutilización vale SOLO en la rama de trabajo
    (`trabajo/puerta-por-ramas`) y en la del integrador que se funde en ella por avance rápido
    (`trabajo/integra-capas-suite`), `RAMAS_CON_VEREDICTO_DE_ARBOL`. En `main`, en otra rama o sin rama, el gancho del
    commit corre la suite aunque el veredicto valga; y la subida a `main` (RF-5) nunca consulta un veredicto de árbol:
    «main exige la completa».

En GitHub

- RF-12: CUANDO se sube a GitHub o se abre una petición de fusión, GitHub Actions correrá la suite sintética en Windows con
  Python 3.12.
- RF-13: CUANDO se sube a GitHub o se abre una petición de fusión, GitHub Actions construirá el frontend y correrá sus
  pruebas.
- RF-14: SI una prueba sintética falla en GitHub, ENTONCES el flujo de GitHub quedará en rojo.
- RF-15: EL SISTEMA no llevará a GitHub ningún dato de la distribuidora ni el fichero de variables de RF-6. Las pruebas de
  datos reales solo corren en RF-5.

Instalación

- RF-16: EL SISTEMA dejará los ganchos activos con la misma orden que ya los instala (090:RF-11).
- RF-17: GitHub Actions correrá la suite sintética en un entorno como el de desarrollo: un `.venv`, `requirements.txt`, el
  extra `ml` y el `dev` (lo que solo usan las pruebas), las herramientas del frontend e Ipopt oficial comprobado por su SHA-256 (048 T3b). SI allí una prueba falla porque no hay GPU CUDA (`SinGPU`), ENTONCES quedará
  omitida con ese motivo; cualquier otro fallo seguirá en rojo, y en la máquina de desarrollo esa regla no se activa.
  (2026-11-10: el primer flujo instalaba solo `requirements.txt` y 71 pruebas fallaban solo en GitHub.)
- RF-18: CUANDO se sube a una rama de trabajo (cualquiera que no sea `main`), EL SISTEMA dejará subir sin la suite
  completa; GitHub Actions correrá allí la sintética (RF-12). La suite completa con los datos reales se exige una vez, al
  integrar en `main`. Usuario (2026-11-10): «cada vez que voy a hacer un trabajo voy a hacer commit, subir a GitHub y
  hacer la suite completa; eso no sería viable». Nada de esto toca la operación comercial: el operador no usa git.
- RF-19: CUANDO la puerta lance las pruebas desde un gancho de git, EL SISTEMA las lanzará sin las variables `GIT_*` que git
  pone al gancho. (2026-11-11: heredadas, el `git worktree add` de las pruebas del asistente usaba el índice de este
  repositorio y fallaba solo dentro de la puerta.)
- RF-20: CUANDO una prueba escriba variables de entorno del proceso o registre el cierre de la web, EL SISTEMA lo restituirá al terminar esa prueba,
  para que ninguna dependa del orden. (2026-11-11: `web.__main__.main` deja `CSG_WEB_HOST` y el puerto; en la puerta, con
  4 749 pruebas en un proceso, la ruta del libro de pérdidas y el cierre del lanzador fallaban y solas pasaban.)
- RF-21: EL SISTEMA correrá en cada commit la prueba de los procedimientos, que citan líneas de `src/`. (2026-11-11: al añadir
  el perfil en `services.py` se movieron cuatro citas y solo lo vio GitHub Actions.)
- RF-22: EL SISTEMA dará a cada prueba su propia guardia de GPU (`CSG_ML_GPU_LOCK`), no la de la máquina. (2026-11-11:
  con un entrenamiento real en marcha, 25 pruebas del oráculo fallaron en la puerta con «GPU ocupada».)
- RF-23: Toda variable `CSG_*` que una prueba nombre al omitirse, y toda la del ejemplo `config/suite_completa.example.json`,
  estará en la lista de la puerta; la puerta pasa a la suite solo las de esa lista. (2026-11-12: `CSG_PF_PYTHON_39`, de la
  spec 103, estaba en el fichero local y no en la lista, y la suite de la 086 T31 habría omitido dos pruebas.)
- RF-24: CUANDO un commit cambia algo de `frontend/`, o se sube a GitHub, la puerta y GitHub Actions pasarán también el lint de
  fronteras del frontend (`npm run lint`); SI no se puede pasar (sin node o sin sus dependencias), ENTONCES el commit se
  detendrá diciendo qué falta (H13, auditoría del 2026-11-14: RF-13 solo pedía el build y las pruebas).
- RF-25: GitHub Actions usará cada acción fijada por el SHA completo de su commit, con la etiqueta de la versión en un
  comentario, y nunca por una etiqueta que se pueda mover (H-CI1, auditoría del 2026-11-14).
- RF-26: EL SISTEMA dará al flujo de GitHub Actions solo permiso de lectura del repositorio (`contents: read`), declarado
  en lo más alto del flujo (H-CI2).
- RF-27: GitHub Actions descargará el repositorio sin guardar sus credenciales en la copia de trabajo (H-CI3).
- RF-28: CUANDO se sube a GitHub o se abre una petición de fusión, GitHub Actions pasará ruff con los errores de sintaxis
  y de nombres sin definir (`E9,F63,F7,F82`) antes de la suite sintética (H-CI4).
- RF-29: MIENTRAS una rama tenga abierta una petición de fusión, GitHub Actions dejará en marcha una sola corrida por
  revisión de esa rama, y la nueva cancelará la anterior (H-CI5: la subida y la petición se corrían dos veces).
- RF-30: EL SISTEMA dará a la suite sintética de GitHub Actions un tope de tiempo de al menos 1,5 veces su duración
  medida en el runner, para que una corrida sin fallos no quede cortada por el reloj. (17-11: la corrida de main
  a05dad95 se canceló al minuto 90 con la suite en verde.)
- RF-31: (auditoría del 18-11, H06) EL SISTEMA tendrá un solo punto de entrada de los recorridos en navegador,
  `npm run e2e:todo`, que corre los dos arneses (`frontend/test/e2e` y `frontend/e2e`) aunque el primero falle y
  sale en rojo si falla cualquiera; y GitHub Actions lo correrá en cada subida sobre el frontend compilado de la
  revisión, sin modelo de lenguaje (`CSG_E2E_SIN_MODELO=1`, `CSG_ASISTENTE_OLLAMA=0`) ni teselas de internet
  (`CSG_SALIDA_TESELAS=0`). Un recorrido omitido sigue dejando su arnés en rojo (086:RF-107). Los que necesitan un
  modelo real o DIgSILENT quedan para la aceptación aparte; esta corrida no los da por cubiertos.
- RF-32: (H07) `puerta_calidad --ci` conservará su JUnit con su sha256 y su `veredicto.json`, también si la suite
  falla, en `CSG_CI_EVIDENCIA` (por defecto `resultados_ci/`, fuera de git), y el flujo subirá esas evidencias y las de
  los dos arneses como artefacto con `if: always()`, `if-no-files-found: error` y 14 días de retención: sin JUnit la
  subida no pasa por buena.
- RF-33: (H14) GitHub Actions auditará las dependencias en cada subida: `npm audit --audit-level=high` sobre
  `package-lock.json` y `pip-audit` (versión fijada, 2.9.0) sobre el `.venv` del flujo, sin el paquete editable. Un
  aviso deja el flujo en rojo y se trata aquí (actualizar la dependencia o justificar la excepción con su id); la CI
  nunca actualiza paquetes sola para borrarlo. 18-11: en el equipo de desarrollo, `tornado 6.6` (dependencia de
  neuralforecast) tiene GHSA-5cjw-f85j-cv6r, corregido en 6.6.1; el flujo instala la versión corregida, y el `.venv`
  local se actualiza fuera de una puerta en marcha. 23-12: la justificación se escribe en
  `config/vulnerabilidades_justificadas.json`, el registro de la entrega (086:RF-39), con id, paquete, versión, motivo y
  fecha, y el flujo lo lee; cada una vale solo para la versión fijada, y al cambiarla la prueba falla hasta retirarla o
  reescribirla. Ese día cuatro avisos nuevos pusieron el flujo en rojo con la suite en verde: `pypdf` pasó a 7.4.2 y
  `lightgbm`, `pillow` y `transformers` quedaron justificados, sin uso de la función afectada.
- RF-34: (auditoría del 18-11, H10 y H11) EL SISTEMA dará al arnés de trabajo de Claude un aviso inmediato de
  sintaxis rota en todo el código del proyecto: el hook `.claude/hooks/check_py.py` rechazará (código 2) un .py
  inválido en `src/`, `tools/`, `tests/`, `tests_ml/` y `.claude/hooks/` del proyecto (no una carpeta `src` de otro),
  compilando en memoria sin escribir `__pycache__`; y las skills del proyecto y la constitución solo citarán rutas y
  capacidades que existen (las capas de la spec 002 y `frontend/src/{api,shared,app,features}`; P9 con las pruebas
  de 109 y 110). El hook no sustituye a la puerta de calidad.
- RF-35: EL SISTEMA correrá en cada commit, con las de gobierno, las pruebas que miran el árbol entero y que ningún
  fichero del commit elige: los textos de `src/` y `tools/` sin citas, el C4 al día con las specs, las fuentes de lo
  sellado y las fugas hacia los conjuntos sellados. (2026-11-25: la CI de 971caf65 falló en seis pruebas así.)
- Aclaración de RF-29 (auditor 3e, 2026-11-14): en `main` la corrida nueva NO cancelará la anterior, para que cada commit de `main` conserve su corrida entera como evidencia de la etiqueta.

### Métricas del harness (2026-12-05, Plan a producción PM-22)

El 05-12 seis puertas corrieron a la vez y varias murieron sin JUnit, con los códigos nativos 0xC00000FD, 0xC0000005 y 0xC0000409; nadie
lo supo hasta leer los registros a mano, uno por uno. Las puertas, los trabajos de la web y el turno de GPU ya dejan su
rastro; faltaba sumarlo por puerta y por tipo de trabajo.

- RF-36: CUANDO se pidan las métricas del harness, EL SISTEMA leerá solo lo que ya dejan las puertas y los trabajos (los veredictos guardados de la puerta, los registros de la cola de puertas, el diario de operaciones de cada espacio de la web y el registro del turno de GPU de la suite) sin correr pruebas ni escribir en ninguno de ellos.
- RF-37: EL SISTEMA dará, por tipo de puerta y por tipo de trabajo de la web, el número de corridas y su duración mediana y máxima, con las pruebas fallidas y omitidas de las puertas, y los trabajos fallidos, parciales y cancelados de la web.
- RF-38: SI pytest terminó sin dejar su resultado, ENTONCES EL SISTEMA contará esa corrida como caída sin resultado, aparte de las fallidas, con su código de salida en hexadecimal.
- RF-39: EL SISTEMA dará la espera de cada corrida antes de empezar: en las puertas, la de su plaza en la cola y la del turno de GPU; en los trabajos de la web, la de su carril.
- RF-40: EL SISTEMA contará como reintento cada corrida que sigue, sobre el mismo árbol de trabajo (en la web, el mismo espacio y tipo de trabajo), a una que no terminó bien.
- RF-41: EL SISTEMA dará el tiempo de rojo a verde de los veredictos guardados: de un veredicto no aprobado al siguiente aprobado.
- RF-42: CUANDO una puerta de la cola tenga su hora de inicio y de fin, EL SISTEMA dirá cuántas puertas corrían a la vez en algún momento de esa corrida.
- RF-43: SI una fuente no existe o no se puede leer, ENTONCES EL SISTEMA la nombrará en el informe y seguirá con las demás, sin dar por cero lo que no leyó.

### La GPU del commit en su propia sesión (2026-12-05)

- RF-44: CUANDO la puerta del commit corra una lista de ficheros de prueba (no la suite entera), EL SISTEMA los
  repartirá por fichero, con las marcas de `tests/conftest.py` (`SEÑALES_GPU` de 106:RF-6 y `EN_SERIE`), en una sesión
  «sin_gpu» con los que no llevan la marca `gpu` a la vez que una sesión «gpu» con los que la llevan (y delante, los de
  «serie», para que no corran a la vez que otro de su recurso), y después una sesión «a_solas» con los de a solas; una
  sesión sin ficheros no se lanza. (05-12: un commit con 116 ficheros los corría en una sesión que tuvo el turno de GPU
  desde las 06:52, y otras cuatro puertas esperaban en serie con la CPU y la memoria libres.)
- RF-45: EL SISTEMA hará que, en la puerta del commit, solo la sesión «gpu» lleve pruebas con la marca `gpu`, de modo
  que sea la única que pide el turno de la máquina, lo tenga solo mientras corren sus pruebas de GPU (106:RF-22) y, si
  espera, diga quién lo tiene (106:RF-3).
- RF-46: CUANDO terminen las sesiones de la puerta, EL SISTEMA dará un solo veredicto con la suma de sus junit:
  cualquier fallida (y, en la subida, cualquier omitida) de cualquier sesión la detiene, y una prueba exigida que
  corrió aprobada en una sesión no falta por no estar en las otras.
- RF-47: SI una sesión de la puerta termina sin junit legible (las caídas nativas 0xC00000FD, 0xC0000005 y 0xC0000409
  del 05-12, u otro código), ENTONCES EL SISTEMA la reintentará una sola vez, con sus mismos ficheros, lo dirá en la
  salida, y si vuelve a caer la puerta caerá con una fallida que nombra la sesión y sus códigos. Una sesión con su
  junit, aunque traiga fallidas, no se reintenta. Vale para todas las sesiones de la puerta, también la suite entera del
  pre-push, cuyo reparto (RF-5) no cambia.
- RF-48: EL SISTEMA lanzará cada sesión de pytest de la puerta con `PYTHONFAULTHANDLER=1`, para que una caída nativa
  deje en la salida la traza de sus hilos.

### La puerta por diferencia tras una suite que cayó (2026-12-05)

El usuario (05-12, 17:55): la puerta debe ser «adaptable y flexible»; no repetir toda la suite (~100 min) por un arreglo
pequeño tras una puerta que cayó en pocas pruebas. Hasta entonces, una suite entera con dos fallidas y un arreglo de una
línea costaban otra suite entera.

- RF-49: CUANDO la puerta del commit corra la suite entera de un árbol A (`git write-tree`) y caiga con fallidas, EL
  SISTEMA guardará el veredicto de A «con fallidas» en `<git-common-dir>/puerta_calidad/fallidas_<A>.json`: el árbol, la
  rama, la cabeza (HEAD), la lista exacta de las fallidas como nodeids de pytest sacados del junit, las omitidas, la
  firma de la puerta y de las variables y del entorno (las mismas de RF-11), la fecha, el número de pruebas y cuántas
  diferencias lleva encadenadas (cero).
- RF-50: CUANDO el commit siguiente de la misma rama, con la misma cabeza, encuentre ese veredicto dentro de su plazo
  (`HORAS_VEREDICTO_ARBOL`, contado desde la suite entera), dado por la misma puerta, con las mismas variables y el
  mismo entorno, EL SISTEMA correrá solo las fallidas de A, las pruebas que la selección normal (RF-1, RF-2, RF-4)
  elegiría para los ficheros del diff de A al árbol del índice B, y las de gobierno; una fallida cuyo fichero ya corre
  entero no se repite, y una cuyo fichero ya no existe en B no se corre. Si todo pasa, el commit sigue.
- RF-51: SI el diff de A a B cambia algo que ven todas las pruebas, ENTONCES EL SISTEMA no usará la diferencia y correrá
  la suite entera: un `conftest.py`, `pytest.ini`, `setup.cfg`, `tox.ini`, un `requirements*` o el lock de las
  dependencias, o en `pyproject.toml` las dependencias (`[project]` dependencies, optional-dependencies,
  requires-python, `[build-system]`) o la configuración de pytest (`[tool.pytest*]`). Otro cambio del `pyproject.toml`,
  como la tabla de capas, no la obliga: corre la diferencia con las estructurales de las capas. La propia puerta no
  necesita regla: otra puerta tiene otra firma (RF-50).
- RF-52: CUANDO la diferencia apruebe, EL SISTEMA dirá en la salida qué veredicto reutilizó (su fichero y la fecha de la
  suite entera), cuántas fallidas tenía, cuántas diferencias lleva encadenadas y cuántas pruebas corrió ahora.
- RF-53: SI la diferencia vuelve a caer, ENTONCES EL SISTEMA guardará el veredicto con fallidas de B, encadenado al de A
  (una más, con la fecha y el árbol de la suite entera de origen); como mucho `MAX_DIFERENCIAS_ENCADENADAS` (3)
  diferencias seguidas desde una suite entera, y la siguiente vuelve a ser la suite entera.
- RF-54: EL SISTEMA no dará nunca por aprobado un veredicto con fallidas: no vale como veredicto de árbol (RF-11), el
  mismo árbol sin cambios vuelve a correr sus fallidas, y ni la subida a `main` (RF-5 a RF-11) ni un commit en `main` o
  sin rama usan la diferencia.
- RF-55: SI la suite entera termina sin junit legible, con una sesión caída (RF-47), sin el turno de GPU o con una
  fallida que no es una prueba (106:RF-16), ENTONCES EL SISTEMA no guardará veredicto con fallidas: no hay una lista
  exacta que volver a correr.
- RF-56: (usuario, 2026-12-06: «nada debe omitirse, existen datos reales») DONDE haya fichero local de variables
  (`config/suite_completa.json` del árbol o, en un worktree sin el suyo, el del árbol principal), EL SISTEMA correrá
  la puerta del commit con esas variables y no la aprobará con omitidas: se nombran como las fallidas y el reintento
  (RF-50) las vuelve a correr. Sin fichero (la CI, otro clon), la puerta del commit tolera las omitidas como antes.
- RF-57: (usuario, 2026-12-06: «Sí, commit ya») DONDE una omitida tenga en la puerta su excepción fechada, con
  la condición que la retira, EL SISTEMA no la contará en la puerta del commit y la dirá con su excepción; las
  demás omitidas con los datos reales lo siguen deteniendo, y la subida a main no admite ninguna (RF-18). La
  primera: la concordancia de la 082:RF-18, hasta que pase con las variantes medidas de la 082 T13.
- RF-58: (2026-12-19: un commit de 572 ficheros de prueba cayó en una sola y su arreglo repitió las 2 h) CUANDO la
  puerta del commit corra una selección que no es la suite entera y caiga, EL SISTEMA guardará su veredicto con
  fallidas (RF-49) con la selección que pidió el commit; el commit siguiente correrá lo de RF-50 y, además, lo que él
  pida y esa selección no probó. Valen los mismos plazos, firmas, topes y prohibiciones de RF-50 a RF-55.

## Requisitos no funcionales

- Universal: el fichero de variables no supone ninguna empresa (constitución P13); su ejemplo usa rutas genéricas.
- El catálogo de la arquitectura se sigue regenerando antes de las pruebas del commit (090:RF-11).

## Casos límite

- Un commit de fusión sin cambios de código: solo RF-1.
- El fichero de variables trae una ruta que ya no existe: RF-7.
- SQL Server parado: la prueba de VNR-GIS se omite y RF-9 detiene la subida.

## Fuera de alcance

- Desplegar la web o publicar instaladores (la versión 1.0 es de la 086).
- Correr DIgSILENT desde la puerta: sus aceptaciones siguen en `tools/aceptacion_nativa.py` (084:RF-21).

## Criterios de finalización

Cada RF citado por una prueba (`grep -rnoE "102:RF-[0-9]+" tests`), los ganchos activos en este clon, una subida que
pasa la puerta completa y el flujo de GitHub en verde.
