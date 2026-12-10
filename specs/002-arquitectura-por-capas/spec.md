# Spec 002 — Arquitectura por capas y módulos enchufables

Estado: aprobada (2026-12-05: RF-48 a RF-52, la cadena de `tools/sistema_web.py` retoma por su huella, se cancela, deja su error escrito y recibe de la web las opciones de la consola; T19 hecha, falta T20 en la web real, y T16; RF-53 a RF-64 y T21, el contrato de cada módulo en un registro, generado y comprobado, y T22, su lista cerrada al integrar el lote 2; T18 hecha, la preparación de la calibración por alimentador en paralelo, RF-47; 2026-12-04: RF-40 a RF-47, un carril por módulo, DIgSILENT como recurso y el flujo de punta a punta por módulos; T15 y T17 hechas, falta T16 en la web real) · antes cumplida (2026-11-17, T7, T9 y T12 con CAPAS-002: cada módulo en su capa y la línea base de la 001 idéntica) · aprobada (2026-10-08) · Fecha: 2026-10-08 · Depende de: spec 001 cumplida

## Contexto y objetivo

El conversor va a crecer con módulos nuevos: otras entradas, otras salidas, estudios
(flujo de carga, cortocircuito, pérdidas) y automatización de PowerFactory. Hoy no está
preparado para ello. `convertersmartgrid` son 40 módulos planos sin fronteras, y `convertersmartgrid` y
`vnr_etl` se importan en ciclo: `vnr_etl` usa `dataset`, `schema` y `validate`, y
`convertersmartgrid.presentacion.web` usa `vnr_etl`. Además, `reglas.py` depende de `powerfactory_env`,
`web/services.py` importa 22 módulos y `web/source_scope.py` usa funciones privadas de
`vnr_etl.pipeline`. Con esta forma, cada módulo nuevo toca a los demás. El objetivo es
la forma de CYME, PowerFactory o ETAP: un núcleo con un único modelo de red, módulos
alrededor que se enchufan por interfaces fijas, y una regla de dependencias que una
herramienta comprueba en cada ejecución de la suite. Todo ello **sin cambiar ningún DGS
que hoy sea correcto**.

La spec 001 va antes: deja cada responsabilidad en un solo sitio, y esta spec las coloca
en su capa.

El conversor es universal: carga TXT, MDB y VNR-GIS de cualquier distribuidora
(constitución P13). Los datos de Empresa A son un caso de prueba y de aceptación
antes de producción, no el diseño. Hoy hay tres convenciones suyas fijadas en el motor:
el CRS `EPSG:32718` por defecto (`batch.py`, `geography.py`, `cli.py`, `web/services.py`),
la exclusión de SED `M…` activada por defecto (`reglas.py`) y la escala del diagrama de
NA295 (`dgs.py`). Esta spec las lleva a un perfil de empresa.

## Usuarios / actores

- Desarrollador del proyecto, que añade módulos y mantiene el núcleo.
- Autor de un módulo externo, instalado como paquete aparte.
- Ingeniero de planificación (web) y usuario del CLI: no deben notar el cambio.

## Historias de usuario

- H1: Como desarrollador quiero añadir un lector, un escritor o un estudio sin tocar el
  núcleo, para que cada módulo nuevo no arriesgue los que ya funcionan.
- H2: Como desarrollador quiero que la suite falle si alguien rompe la dirección de las
  dependencias, para que la arquitectura no se degrade con el tiempo.
- H3: Como autor de un módulo quiero instalarlo con `pip install` y que el conversor lo
  descubra, para distribuirlo sin modificar este repositorio.
- H4: Como desarrollador del frontend quiero que un cambio en la API rompa la compilación
  del front, y no la pantalla del usuario en producción.

## Requisitos funcionales (EARS)

Capas (backend)

- RF-1: EL SISTEMA organizará el código Python en un único paquete `convertersmartgrid` con las
  capas `dominio`, `puertos`, `aplicacion`, `adaptadores` y `presentacion`, en ese orden
  de abajo arriba: los casos de uso de `aplicacion` usan los puertos, y los adaptadores
  los implementan.
- RF-2: SI un módulo importa de una capa superior a la suya, ENTONCES la comprobación de
  capas fallará y dejará la suite en rojo.
- RF-3: SI la capa `dominio` importa FastAPI, Tkinter, `powerfactory`, un driver de base
  de datos o cualquier módulo de `adaptadores` o `presentacion`, ENTONCES la comprobación
  de capas fallará.
- RF-4: SI dos módulos de `convertersmartgrid` se importan en ciclo, directa o indirectamente,
  ENTONCES la comprobación de capas fallará.
- RF-5: SI un módulo de `convertersmartgrid` importa un nombre privado (con prefijo `_`) de otro
  módulo, ENTONCES la comprobación de capas fallará. Las pruebas de `tests/` quedan
  fuera: pueden probar funciones privadas.
- RF-6: EL SISTEMA integrará `vnr_etl` dentro de `convertersmartgrid` como adaptador de entrada
  VNR-GIS y su descubrimiento de publicaciones, sin un paquete de nivel superior aparte.

Puertos y módulos

- RF-7: EL SISTEMA definirá en `puertos` las interfaces `LectorDeRed`, `EscritorDeRed`,
  `Estudio` y `SesionPowerFactory`.
- RF-8: CUANDO un paquete instalado declara un módulo en el grupo de entry points
  `convertersmartgrid.modulos`, EL SISTEMA lo descubrirá sin cambiar el código del núcleo.
- RF-9: EL SISTEMA registrará sus propios lectores (TXT, MDB, VNR-GIS) y su escritor DGS
  por la misma vía de entry points que un módulo externo.
- RF-10: EL SISTEMA cargará los módulos ordenados por su nombre declarado, de modo que el
  resultado no dependa del orden de instalación.
- RF-11: SI un módulo no cumple la interfaz de su puerto o falla al importarse, ENTONCES
  EL SISTEMA lo excluirá, lo nombrará en el diagnóstico y seguirá con los demás.
- RF-12: SI dos módulos declaran el mismo nombre, ENTONCES EL SISTEMA rechazará los dos
  con un error que nombre ambos paquetes.
- RF-13: CUANDO un `EscritorDeRed` genera una salida, EL SISTEMA le entregará el modelo
  ya pasado por `preparar_dataset`, `aplicar_reglas` y `auditar_completitud`.
- RF-14: MIENTRAS un `Estudio` o una `SesionPowerFactory` usan PowerFactory, EL SISTEMA
  los ejecutará en el carril único en serie de PowerFactory.
- RF-15: EL SISTEMA no instalará ni cargará módulos subidos desde la web: solo los
  instalados en el entorno de Python del servidor.
- RF-23: SI un módulo externo instalado no figura en la lista de módulos permitidos,
  ENTONCES EL SISTEMA no lo importará y lo nombrará en el diagnóstico.
- RF-24: EL SISTEMA no ofrecerá ninguna vía web para modificar la lista de módulos
  permitidos.
- RF-25: SI la versión mayor del puerto que declara un módulo es distinta de la del
  núcleo, ENTONCES EL SISTEMA lo excluirá y nombrará las dos versiones en el diagnóstico.
- RF-26: SI una dependencia de un módulo externo no está instalada, ENTONCES EL SISTEMA
  excluirá ese módulo y arrancará igual.
- RF-27: EL SISTEMA tratará como internos los módulos que declara la distribución
  `convertersmartgrid`, que no necesitan figurar en la lista de módulos permitidos; cualquier otro
  es externo.
- RF-28: SI los entry points instalados no coinciden con los que declara
  `pyproject.toml`, ENTONCES la suite fallará con un mensaje que pida reinstalar con
  `pip install -e .`.
- RF-29: CUANDO se convierte con `workers>1`, EL SISTEMA resolverá los módulos y la lista
  de permitidos en el proceso principal y pasará ese resultado a cada proceso hijo.
- RF-30: CUANDO se lanza un `Estudio`, EL SISTEMA lo ejecutará como un trabajo en cola,
  con progreso por WebSocket y cancelable, use o no PowerFactory.

Universalidad (constitución P13)

- RF-31: EL SISTEMA reunirá en un perfil de empresa las convenciones propias de una
  distribuidora: CRS de origen, patrón de las SED de medición, forma de los nombres de
  alimentador y escala del diagrama.
- RF-32: SI ni la entrada ni el perfil de empresa declaran el CRS de origen, ENTONCES EL
  SISTEMA pedirá elegirlo antes de convertir, en vez de suponer uno.
- RF-33: DONDE el perfil de empresa no define un patrón de SED de medición, EL SISTEMA no
  excluirá ninguna SED por su nombre.
- RF-34: SI un módulo de `dominio`, `puertos` o `aplicacion` contiene, fuera de
  comentarios, un código de alimentador, un CRS o un prefijo de nombre de una empresa
  concreta, ENTONCES la comprobación de universalidad fallará.
- RF-35: EL SISTEMA incluirá el perfil de Empresa A como un perfil más, y con él
  reproducirá los DGS de la línea base (RF-20).
- RF-36: CUANDO se ejecuta la suite, las pruebas sintéticas convertirán la misma red con
  al menos dos perfiles de empresa distintos.
- RF-37: CUANDO se convierte, EL SISTEMA registrará en el manifiesto del lote el perfil de
  empresa usado y sus valores.
- RF-38: EL SISTEMA dará a cada ruta de /api que devuelve JSON su modelo de respuesta, salvo las de una lista de
  excepciones que solo puede bajar; SI aparece una ruta nueva sin modelo, ENTONCES la prueba fallará (H13, auditoría del
  2026-11-14: T10 se cerró con 7 de 133 rutas sin modelo y el 2026-11-14 eran unas 84 de 180).
- Aclaración de RF-38 (2026-11-14, auditor ca): la cifra de rutas sin modelo la da la lista generada
  `docs/architecture/rutas_sin_modelo.json`, no un número fijo del texto; la de «unas 84 de 180» no se reproduce, y la
  herramienta midió 5 sobre 00d30651 con H10 y H13. EL SISTEMA comprobará que la lista coincide con lo que la
  herramienta mide en ese momento sobre el código, que su número no sube de esa base de 5 y que cada ruta lleva su
  motivo; SI al reescribirla aparece una ruta nueva sin modelo, ENTONCES no la añadirá y lo dirá, porque la lista solo
  baja.

Contrato API ↔ frontend

- RF-16: EL SISTEMA generará los tipos TypeScript del frontend a partir del esquema
  OpenAPI que publica la API.
- RF-17: SI los tipos generados no coinciden con el esquema OpenAPI actual, ENTONCES la
  comprobación de contrato fallará.

Frontend

- RF-18: EL SISTEMA organizará `frontend/src` en `api/` (cliente y tipos generados),
  `shared/`, `features/<funcionalidad>/` y `app/`.
- RF-19: SI una carpeta de `features/` importa de otra carpeta de `features/`, ENTONCES
  el lint del frontend fallará.

Compatibilidad

- RF-20: EL SISTEMA producirá, para la misma entrada, perfil y alias, los mismos DGS byte
  a byte que antes de esta spec.
- RF-21: EL SISTEMA no conservará, al cumplirse esta spec, reexportaciones desde las
  rutas de importación antiguas (`convertersmartgrid.aplicacion.batch`, `vnr_etl.*`…); `tools/` y las pruebas
  usarán las nuevas.
- RF-22: EL SISTEMA mantendrá los comandos `convertersmartgrid`, `convertersmartgrid-web` y `vnr-etl` con
  los mismos argumentos (`vnr-etl-web` lo retira la spec 001).
- RF-39: (amplía RF-21) EL SISTEMA comprobará que cada guion de `tools/` que nombran las pruebas
  (`cargar_herramienta`, `spec_from_file_location`) y la aplicación (`_script`, `guion_pf` y las listas de guiones del
  arnés de DIgSILENT) existe en `tools/`; SI uno no existe, ENTONCES la prueba fallará con la lista de los que faltan
  (CAPAS-002 v5, 17-11: 116 nombres de guiones reescritos como módulos de su capa).

Un carril por módulo (usuario, 2026-12-04: «el conversor debe ser independiente, seguir su flujo sin atraso, sin
depender de nada»; «cada módulo también tiene que tener su propio carril; no deberían mezclarse; deben ser
independientes; pueden compartir trabajos y archivos, pero cada uno con su propio carril; debe estar separado,
organizado, modular»; «la actualización de demandas debería tener su propio carril, no debería mezclarse con el flujo
de una conversión nueva». Esa madrugada un ciclo de aprendizaje en `engine` detuvo la recalibración de Pisco, y una
conversión, una carga de libros o un estudio esperaban unos detrás de otros en los dos carriles comunes):

- RF-40: EL SISTEMA asignará a cada módulo de la web su propio carril, con su cola y su hilo: conversión, DIgSILENT
  (importar, leer, verificar, escanear y actualizar la red), demanda (libros, máximas y cruce de clientes), calibración
  (ajuste, recalibración y transformadores), cargas nuevas, obras y estudios, planeamiento (PIDE, PIT, VAD y VNR),
  gemelo, agentes, asistente, aprendizaje, correo, red, control y datos (copias y descargas). El carril de un trabajo se
  deducirá de su tipo en una sola tabla, sin que cada ruta lo escriba.
- RF-41: CUANDO un módulo reciba una orden mientras otro módulo trabaja, EL SISTEMA la ejecutará sin esperarlo ni
  rechazarla; SI su propio carril está ocupado, ENTONCES la rechazará con 409 diciendo qué trabajo del mismo carril
  la ocupa, como hasta ahora.
- RF-42: EL SISTEMA tratará DIgSILENT como un recurso único, no como un carril: todo trabajo que lo use lo pedirá al
  empezar y lo soltará al terminar, en orden de llegada, y mientras espera dirá en su avance qué trabajo lo tiene. Los
  pasos que no usan DIgSILENT de otros módulos seguirán en paralelo.
- RF-43: CUANDO se cancele un trabajo que espera DIgSILENT, EL SISTEMA lo terminará sin haberlo tomado; y si el que lo
  tiene termina, falla o se cancela, lo soltará siempre.
- RF-44: EL SISTEMA mantendrá la reserva de DIgSILENT de una recalibración por pasos (086:RF-132): entre dos pasos
  de `tools/sistema_web.py` ningún otro trabajo tomará DIgSILENT en su espacio.
- RF-45: EL SISTEMA listará en la arquitectura (090:RF-22, RF-25) cada carril con sus tipos de trabajo, generados de
  la tabla de RF-40, y el recurso DIgSILENT con quién lo usa.
- Aclaración de RF-40 (2026-12-04, T15): la recalibración tiene un carril propio, `recalibracion`, aparte del de
  calibración: solo espera a sus pasos de `tools/sistema_web.py`, que entran por la web en los carriles de cada módulo, y
  en el de calibración se esperaría a sí misma (su paso `ajuste_aplicar` quedaría en cola detrás de ella). Por lo mismo,
  el asistente y los agentes llevan los suyos.

Flujo de punta a punta por módulos (usuario, 2026-12-04: «actualiza todo el flujo de trabajo de punta a punta del
conversor según la arquitectura moderna»):

- RF-46: EL SISTEMA documentará y probará el flujo de punta a punta (fuente → conversión → importación y Caso base →
  demanda y máximas → calibración en «Sin proyecto» y actualización de demandas en «Con proyecto» y «Cargas nuevas»
  (025:RF-88) → cargas nuevas → obras en «Con proyecto» → estudios e informes → aprendizaje) con cada paso en el carril de
  su módulo, diciendo cuáles toman el recurso DIgSILENT; los módulos se comunicarán por sus resultados guardados en el
  espacio (ficheros, JSON, el resultado del trabajo), sin esperarse unos a otros.

Calibración por alimentador en paralelo (usuario, 2026-12-04: «¿cuál es la limitación para que haga la recalibración en
bloque o varios alimentadores en paralelo?». DIgSILENT sigue siendo uno por proceso, con su base local monousuario y el
turno del arnés, 019 y 064: eso no cambia):

- RF-47: EL SISTEMA calculará por alimentador en paralelo la preparación de la calibración que no usa DIgSILENT (máximas,
  fijas en su instante y plan del ajuste), con el mismo plan, byte a byte, con uno o con varios procesos; y la preparación
  de un sistema correrá en su carril mientras otro sistema tiene DIgSILENT, de modo que llegue listo para aplicar.
- Aclaración de RF-47 (2026-12-05, T18): la preparación de un alimentador sale solo de su plan del ajuste
  (`dominio/ajuste_cabecera.preparar_alimentador`): sus fijas en el instante de la máxima (con las SED medidas de la
  041:RF-9), el reparto previsto sobre las SED de la fuente con su kVA (095:RF-4) y el sorteo de la 041 sobre él (por
  escalada, kW en P5, P50 y P95 y probabilidad de pasar de su kVA). `preparar_calibracion` la calcula de todos los planes
  por procesos (en automático, en serie con menos de 24 alimentadores, donde arrancar los procesos cuesta más que lo que
  ahorran, y con 4 procesos como mucho, el tope de la conversión), en el orden de los planes, y la web la escribe en
  cada plan (`preparacion`) al prepararlo, fuera del turno de DIgSILENT. El guion sigue cuadrando con las cargas que lee de DIgSILENT: la preparación anticipa lo que no lo necesita.

- RF-48: (usuario, 2026-12-05: «todo tiene que fluir sin tu intervención; el conversor operativo para cualquier alimentador, sistema y empresa; automático cada vez que se ejecute cualquier módulo») CUANDO un guion de DIgSILENT (`estudios_pf.py`, `escanear_alimentador_pf.py`) o un paso de la cadena
  de `tools/sistema_web.py` reciba lo mismo que una vez anterior terminó bien, EL SISTEMA no lo repetirá: la huella es la
  del plan sin su sello (`pf_arnes.huella_del_plan`), el informe anterior vale si tiene la misma huella y no trae error,
  cancelación ni corte (`informe_que_vale`), y la web reutiliza los estudios ya terminados de una corrida cortada del
  mismo proyecto; los de una corrida terminada no, porque el operador pudo cambiar DIgSILENT después.
- RF-49: CUANDO se cancele la cadena o uno de sus pasos, EL SISTEMA lo hará entre dos unidades de trabajo (alimentador,
  contingencia, alternativa o paso), nunca a mitad de una: el trabajo de la web avisa a su guion por `--cancel-file`,
  `sistema_web.py` cancela por la web el trabajo en curso, no lanza otro y sale con el código 4, que la web da por
  cancelado y no por fallo; lo hecho se conserva y la orden siguiente lo retoma (RF-48).
- RF-50: EL SISTEMA dejará de cada paso de la cadena (conversión, escaneo, calibración, cargas nuevas, «Con proyecto»,
  estudios e informe) su estado, su huella, su trabajo y su error en un registro por espacio y proyecto
  (`<datos de la web>/<espacio>/cadena/<grupo>.json` o `--registro-cadena`), con una copia en `--resumen-json` que no
  borra lo que escribió otro paso, y la web lo devolverá en el resultado del trabajo.
- RF-51: EL SISTEMA hará cada paso de la cadena por las rutas de la web, en el carril de su módulo y con la reserva de
  DIgSILENT de su trabajo (086:RF-132, 019, 064): ningún paso abre DIgSILENT por su cuenta.
- RF-52: EL SISTEMA aceptará desde la web, en la recalibración, las opciones que antes solo daba la consola de
  `sistema_web.py` (máxima, recalibrar todo, correcciones de cabecera, transformadores del archivo, traslado del operador
  desde el escaneo guardado de otro proyecto, «Con proyecto» con cargas nuevas, CAPEX, tipo de cambio, rehacer, obra
  integral, solo conjunto, estudios e informe), y las pasará tal cual como argumentos de la orden.

Contrato de los módulos generado y comprobado (auditoría del Plan Maestro del 2026-12-05, L18: `config/modulos/vinculos.json`
solo describía seis módulos; nadie decía qué necesita, qué escribe y dónde cada uno de los demás, y la matriz, la tabla de
carriles, `docs/ARQUITECTURA.md` y el código se contradecían: la proyección se escribía en `planes/proyeccion_anual/`
mientras la matriz la daba por cargada en `fuentes/`):

- RF-53: EL SISTEMA declarará en un solo registro el contrato de cada módulo de la web: sus entradas (ruta, clase de fuente
  de la empresa y origen), sus salidas (ruta, formato y si es entregable), sus tipos de trabajo y los recursos que toma.
- RF-54: SI un tipo de trabajo de la tabla de carriles (RF-40) no pertenece a ningún módulo del registro, o pertenece a
  más de uno, ENTONCES la comprobación de contratos fallará nombrando el tipo.
- RF-55: SI un módulo de la matriz de vínculos no está en el registro, o un módulo del registro no está en la matriz,
  ENTONCES la comprobación de contratos fallará nombrando el módulo.
- RF-56: SI el código de la web o de la aplicación escribe en el espacio una ruta que ningún módulo declara (un nombre
  tras `plans_dir`, `inputs_dir` o `root`, o el plan de un guion de DIgSILENT), ENTONCES la comprobación de contratos
  fallará con el fichero, la línea y la ruta, leyendo el código con `ast` y sin importarlo.
- RF-57: SI una clase de fuente de la empresa no la declara como entrada ningún módulo, o un módulo declara una clase que
  no existe, ENTONCES la comprobación de contratos fallará nombrando la clase.
- RF-58: CUANDO un flujo de prueba sube, carga y convierte por la web, EL SISTEMA comprobará que cada fichero que dejó en
  el espacio y en la carpeta común lo declara el registro, y nombrará los que no.
- RF-59: EL SISTEMA generará el documento de los contratos desde el registro, leído sin importar el producto, y lo
  regenerará en cada commit y fusión junto con el catálogo de la arquitectura (090:RF-11, RF-13).
- RF-60: SI el documento de los contratos no está al día con el registro y la tabla de carriles, ENTONCES la suite fallará
  con la orden que lo regenera.
- RF-61: EL SISTEMA declarará el recurso DIgSILENT en un módulo si y solo si alguno de sus tipos lo usa según la tabla de
  carriles (RF-42); si no coinciden, la comprobación de contratos fallará nombrando el módulo.
- RF-62: SI la matriz de vínculos dice que un módulo comparte o tiene como propia una clase de fuente de la empresa y su
  contrato no la declara como entrada, ENTONCES la comprobación de contratos fallará nombrando el módulo y la clase.
- RF-63: SI una entrada dice que viene de otro módulo y ese módulo no está en el registro, ENTONCES la comprobación de
  contratos fallará nombrando los dos.
- RF-64: DONDE se dé la carpeta de un espacio real, la herramienta de los contratos listará sus ficheros que no declara
  ningún módulo, sin escribir en ella.
- RF-65: EL SISTEMA declarará en el contrato de cada módulo lo que de verdad lee de otro (el VAD del PIDE, el PIDE de
  las obras y del largo plazo, el largo plazo del PIDE, la proyección de la calibración y el gemelo de la calibración
  y de las obras), y el registro de vínculos no tendrá consumos que el código no hace.

## Requisitos no funcionales

- Determinismo: DGS idéntico con `workers=1` y con `workers>1`, antes y después (P1).
- Escala: ningún paso introduce recorridos completos de tablas por alimentador (P2).
- Cada fase deja la suite en verde y se puede publicar sola.
- La comprobación de capas tarda menos de 10 s, para que se ejecute en cada `pytest -q`.

## Casos límite

- Módulo externo con el mismo nombre que uno interno (RF-12).
- Módulo instalado y no permitido (RF-23); módulo permitido pero no instalado.
- Módulo con versión de puerto 2.x frente a un núcleo 1.x, y 1.3 frente a 1.1 (RF-25).
- Módulo externo cuya dependencia no se pudo instalar (RF-26).
- Módulo externo que importa bien pero no implementa un método del puerto (RF-11).
- Módulo instalado cuyo paquete se desinstaló a medias: entry point que no importa (RF-11).
- Estudio lanzado mientras otro trabajo usa PowerFactory (RF-14).
- Disposición de export reducida y completa al mover los lectores (RF-9, RF-20).
- Herramientas de `tools/` que importan rutas antiguas (RF-21).
- Ejecución en paralelo con `workers>1`: los procesos hijos usan los mismos módulos, en
  el mismo orden y con la misma lista de permitidos, que el principal (RF-10, RF-29).
- Código actualizado con `git pull` sin reinstalar: entry points desfasados (RF-28).
- Estudio largo que no usa PowerFactory, cancelado a mitad (RF-30).
- Empresa nueva sin perfil: entrada sin CRS (RF-32) y SED cuyo nombre empieza por `M`
  que son subestaciones reales (RF-33).
- Entrada de una empresa en el hemisferio norte o en otra zona UTM (RF-32).
- Una rama integrada que añade un tipo de trabajo, un módulo de la matriz o una carpeta del espacio sin su contrato: la
  prueba nombra lo que falta para que el integrador lo complete en la misma fusión (RF-54 a RF-57).
- Un nombre de plan compuesto entero en tiempo de ejecución (`f'{nombre}_{token}.json'`): se comprueba por los nombres
  literales que recibe `guion_pf`, y el flujo de prueba y la herramienta sobre un espacio real cubren el resto (RF-56,
  RF-58, RF-64).

## Fuera de alcance

- Recuperar de la rama `feat/integracion-web-retiro-gui` la red unida en paralelo
  (`cd411caa`), el inventario de cargas (`6716f73b`, `2ae18fe0`, `d1cea923`), el mapa
  nombre→alimentador (`1ee0b022`), las herramientas de aceptación con PowerFactory real
  (`a67cdd99`, `19eb14b0`, `d8015dde`, `c45f3007`, `f5bc2fd4`) y las pruebas e2e con
  Playwright (`0e16321c`): van en la spec 003, ya sobre las capas. El resto de esa rama
  ya está aquí o lo reemplaza una implementación posterior (revisión del 2026-10-08).
- Módulos nuevos (cortocircuito, OpenDSS…): esta spec crea los puertos, no los módulos.
- Lint y tipado generales (`ruff`, `pyright`, ESLint completo, CI): van en otra spec.
  Aquí solo entran la comprobación de capas y la regla de fronteras del frontend.
- Cambios en el formato DGS o en el perfil de esquema.
- Versionado del puerto para módulos de terceros más allá de lo que pida RF-11.

## Criterios de finalización

- Cada RF lo cita al menos una prueba: `grep -rnoE "002:RF-[0-9]+" tests frontend | sort -u`
  lista RF-1 a RF-37.
- Suite en verde con las tres variables `CSG_*`, y la comprobación de capas incluida en
  `pytest -q`.
- RF-20 comprobado contra la línea base de DGS de la spec 001 (T1).
- `npx tsc --noEmit -p frontend`, `npm run build` y el lint del frontend correctos.

## Dudas resueltas (2026-10-08)

- P8: se cambió la constitución. Un módulo externo declara sus dependencias en su propio
  paquete, y ninguna puede ser necesaria para el núcleo (RF-26).
- P9: se cambió la constitución. Hace falta una lista de módulos permitidos, que no se
  edita desde la web (RF-23, RF-24).
- Versión del puerto: una versión mayor distinta excluye el módulo (RF-25). Una versión
  menor distinta se acepta, porque una versión menor solo añade y no rompe.
