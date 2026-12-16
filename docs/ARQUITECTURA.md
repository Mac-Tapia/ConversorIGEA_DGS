# Arquitectura de ConverterSmartGrid

Revisado a mano el 2026-11-04, sobre `main` en `c9c4d129` (versión `1.0.0rc1`), y puesto al día el 2026-11-16 con las specs 102 y 107 a 112. Describe el código **tal como está**, también lo que aún
no funciona. **Todos los módulos, las tareas del asistente, los roles de su equipo y las cifras están en
[`ARQUITECTURA_CATALOGO.md`](ARQUITECTURA_CATALOGO.md), que se genera solo en cada commit (spec 090).** Aquí queda el porqué. Lo que
está en ramas sin integrar se cita aparte, en
[Deudas y trabajo sin integrar](#deudas-y-trabajo-sin-integrar).

Dónde está el resto: el detalle y la spec de cada fichero, en [`CODIGO_FUENTE.md`](../CODIGO_FUENTE.md); los principios, en
[`constitution.md`](constitution.md); el estado de cada spec, en [`specs/README.md`](../specs/README.md), que se genera y no se
copia aquí; las órdenes, en [`MANUAL_COMANDOS.md`](MANUAL_COMANDOS.md); el C4 navegable, en
[`architecture/workspace.dsl`](architecture/workspace.dsl) y su página interactiva.

## Vista general

ConverterSmartGrid lee la red de una distribuidora (TXT, base Access o paquete VNR-GIS), la convierte en un `.dgs`
y, sobre el proyecto importado en DIgSILENT PowerFactory, la verifica, la calibra, proyecta obras y cargas nuevas, corre estudios
y escribe informes y entregables de planeamiento. Corre entero en la máquina del operador.

El sistema tiene dos mitades que se comunican solo por ficheros:

1. **El motor** (Python 3.12, sin DIgSILENT): lee, reconstruye si hace falta, aplica las reglas comunes, comprueba el flujo con su
   oráculo y escribe un `.dgs` por alimentador o uno con la red unida. También calcula, con datos puros, todos los planes y
   resultados que los guiones ejecutan o leen.
2. **Los guiones de PowerFactory** (`tools/*_pf.py`, con el intérprete de DIgSILENT): importan, verifican, calibran, insertan
   cargas, aplican obras y corren estudios sobre un proyecto existente.

La web y el CLI son dos presentaciones del mismo motor. La web lanza los guiones como procesos aparte, con un plan JSON de
entrada y un informe JSON de salida.

```text
 Operador ─► Navegador ─► web/seguridad ─► web/app (FastAPI) ─► web/services ─► web/jobs (un carril por módulo)
                                                                                 │
   ┌─────────────────────────────┬───────────────────────────────┬───────────────┴──────────┐
   ▼ conversion, demanda…        ▼ recurso DIgSILENT             ▼ asistente                ▼ control
 motor de conversión           guiones *_pf.py                 interpreta, planifica,     solo cancela
 sources ► reglas ► model      ─ pf_arnes (turno exclusivo)    espera confirmación y
 ► oráculo ► dgs ► validate    ─ pf_servidor (conexión viva)   encola en los otros
   │                             │                               │
   ▼                             ▼                               ▼
 out/*.dgs                     DIgSILENT PowerFactory 2024     Ollama local, modelos en GPU
 batch_manifest.json             │
                                 ▼
                         informe JSON ─► vínculo ─► episodio del gemelo ─► informes y entregables
```

## Procesos y despliegue

Todo es local, en Windows. La web solo atiende a esta máquina.

| Proceso | Qué corre | Cómo se comunica |
| --- | --- | --- |
| Web | `convertersmartgrid-web` (o `run_gui.bat`, o el acceso directo), `127.0.0.1:8765`; sirve `frontend/dist` | HTTP y WebSocket con token de sesión |
| Hilos de carril | Uno por carril, dentro de la web | Colas de `web/jobs.py` |
| Lote de conversión | Hasta 4 procesos de `batch.py` (tope medido) | Resultado por proceso; DGS idéntico con 1 o N |
| Guion de DIgSILENT | `tools/*_pf.py` con el intérprete de PowerFactory | Plan e informe JSON, fichero de cancelación |
| Servidor de DIgSILENT | `tools/pf_servidor.py`, se cierra a los 2 minutos sin órdenes | `tools/pf_cliente.py`; repone el estado si una orden falla |
| Entrenamientos | `tools/digital_twin_*`, `tools/asistente_*`, con guardia de GPU | Informe JSON atómico |
| Ollama | Modelo local, opcional | Solo direcciones de la máquina |
| SQL Server Express | Restaura copias `.bak` de VNR-GIS | `connectors/sqlserver_vnr.py` |
| MCP local | `tools/mcp_conversor.py`, opcional | stdio, solo lectura; ver [`MCP_CONVERSOR.md`](MCP_CONVERSOR.md) |

**Dónde queda cada dato:**

| Lugar | Contenido |
| --- | --- |
| `output/web/<espacio>/` | Entradas, opciones, ejecuciones inmutables, DGS, informes y planes de un espacio |
| `output/web/_asistente/` | Órdenes, señales, modelos, `model_registry`, índice, datasets y observación |
| `output/web/_digital_twin/` | Episodios (JSON por huella, `episodios.sqlite3`), objetos y modelos del oráculo |
| `CSG_DATOS_HOME` | Datos de un programa instalado; sin ella, la carpeta del usuario |
| `CSG_RUNTIME_HOME`, `CSG_CACHE_HOME`, `CSG_TEMP_HOME` | Cachés y staging fuera del checkout (`runtime_paths.py`) |
| `~/.convertersmartgrid/` | `tessdata` y las dependencias aparte `madrl_deps` y `motores_deps` |
| `config/perfil_empresa.json`, `config/line_type_aliases.json` | Convenciones locales de la empresa, fuera de git |
| `external/` | Solvers (`ipopt`, `llama`) y clones fijados de terceros (`llama_cpp`, `neuralforecast`, `peft`, `powerflownet`, `pyg`) |

Los datos de una distribuidora nunca entran en git. Cada fuente se carga por su ruta.

**Dependencias por archivo:** `requirements.txt` con `constraints-python312-win.txt` es el desarrollo; `requirements-nucleo.lock`
es el núcleo de la entrega, con huellas; `requirements-complemento-ia.txt`, el complemento de IA de la entrega. Aparte y fuera del
`.venv` común: `requirements-drivers.txt` (VNR-GIS), `requirements-motores.txt` (083), `requirements-madrl.txt` (074) y
`requirements-mcp.txt` (077).

## Capas

Cada módulo vive en el paquete de su capa (002 T7): `dominio/`, `puertos/`, `aplicacion/`, `adaptadores/` (con `entrada/`
para lo que se lee, `vnr/` incluido, `salida/` para lo que se escribe y `nube/` para las cuentas) y `presentacion/`; su capa
sigue declarada en `[tool.convertersmartgrid.capas.modulos]` de `pyproject.toml` y `tests/test_capas.py` exige que paquete y
capa coincidan. Las rutas de antes, que siguen en los conjuntos sellados y los documentos fechados, se leen con
`docs/architecture/rutas_antes_002.json`. `tools/arquitectura.py` lo comprueba sobre el código sin importarlo
(capas, ciclos, accesos privados y drivers en el dominio), y `tests/test_capas.py` falla ante una violación nueva. La deuda está en
`docs/implementacion065/deuda_arquitectura.json`, no puede crecer y una excepción retirada también falla; cuántas quedan lo dice el
catálogo. No detecta accesos privados sobre instancias.

| Capa | Qué contiene | Regla |
| --- | --- | --- |
| Dominio | Modelo, nombres, perfil, contratos y cálculos sin dependencias | Sin FastAPI, `powerfactory` ni drivers |
| Puertos | `sources/base.py`, `puertos.py` | Un único contrato para las fuentes y los módulos |
| Aplicación | Lote, reglas, calibración, obras, estudios, PIDE, gobierno y asistente | Una sola vía de conversión para CLI y web (001:RF-1, RF-2) |
| Adaptadores | Lectores, DGS, DIgSILENT, informes, gemelo y `vnr_etl` | Reconocen la entrada por contenido; DGS idéntico con 1 o N procesos (P1) |
| Presentación | `cli.py`, `web/`, CLI de `vnr_etl` | La web no calcula: `web/services.py` llama al motor o lanza un guion. |

`tools/` y `frontend/` quedan fuera de esa tabla: son presentación de hecho.

**Módulos enchufables (002):** un paquete declara un objeto `Modulo` en el grupo de entry points `convertersmartgrid.modulos`, y
`registro_modulos.py` comprueba su versión y sus métodos. Hoy van por esa vía `escritor-dgs` y los lectores `lector-txt`,
`lector-mdb` y `lector-vnr`. `config/modulos_permitidos.json` limita los que se cargan.

`src/convertersmartgrid/adaptadores/entrada/vnr/` contiene el adaptador VNR-GIS (`connectors`, `discovery`, `gis`, `models`, `validation`,
`exporters`, `application`); su diseño está en [`VNR-GIS.md`](../VNR-GIS.md). Exporta al motor por `application/cymdist_bridge.py`,
de modo que su DGS sale del mismo `dgs.py`. La fachada `src/vnr_etl.py` conserva únicamente
`python -m vnr_etl` y el entry point anterior `vnr_etl.cli:main`; los consumidores usan la ruta canónica.
La comparación final de fuentes reales y aceptación nativa de la migración 002 sigue pendiente.

**Custodia histórica (076:RF-4).** En la revisión `10fd3e1d`, anterior a esta migración,
la descripción era «`src/vnr_etl/` es un paquete aparte». Esa frase queda como ancla
de los conjuntos fechados 076/077, cuyas citas y etiquetas se conservan. Describe
aquella revisión; la ubicación operativa actual es el adaptador indicado arriba.

## Flujo de conversión

1. **Lectura.** El adaptador de la fuente elegida devuelve un `DatasetRed`, una sola lectura para todos los alimentadores.
   `sources/snapshot.py` fija la huella de los ficheros y `web/source_runs.py` los custodia: cada carga es una ejecución
   inmutable y no se mezclan fuentes.
2. **Selección.** Un alimentador, varios, todos o un sistema eléctrico (`estructura.py`). Un estudio CYMDIST (`study.py`) puede
   filtrarla. Nada recorre una tabla entera por alimentador (P2): los índices se construyen una vez por dataset.
3. **Reconstrucción** (001:RF-17 a RF-22). Si faltan nodos, tramos o parámetros se trabaja sobre una copia: primero el valor
   original, luego catálogo exacto, de fabricante y global, y el catálogo crece con cada código nuevo (053). Cada supuesto queda
   anotado. Nada bloquea salvo una red vacía.
4. **Reglas** (`reglas.py`, P5): `preparar_dataset`, `aplicar_reglas`, `auditar_completitud`. Las convenciones de empresa salen del
   perfil (P13). Las fases reales de tramos y SED se resuelven aquí (054, `fases_red.py`, `comprobacion_fases.py`).
5. **Modelo** (`model.py`, modo estricto): no inventa tipos; los alias solo vienen de `config/line_type_aliases.json`.
6. **Red unida** (`combine.py`, `enlaces.py`, 022): cuelga los alimentadores de sus SET con barra por tensión e interruptor de
   cabecera, y deja la red radial con las aperturas que indica.
7. **Escritura** (`dgs.py` con `schemas/pf21_dgs_1_8_4.json`): tablas, FID, cubículos, maniobras, capa gráfica y trazado GPS.
   `preflight_contract.py` fija el modelo efectivo junto al DGS.
8. **Validación** (`validate.py`) y publicación atómica (P6): nunca queda un `.dgs` a medias; un alimentador que falla no invalida a
   los demás; `batch_manifest.json` se escribe siempre.
9. **Oráculo** (`oraculo.py`, 057, 082): flujo con pandapower sobre la misma red, en la conversión unida y como comprobación previa
   al importar (`web/services.py`, con el modelo fijado al DGS). Si no converge por una demanda de relleno o mayor que su SED,
   busca el factor con que converge; `reglas.py` aplica esa corrección y la anota. Es consultivo: sus avisos no omiten el DGS.

## Flujo en PowerFactory

### Los casos de estudio

| Caso | Qué es | Quién lo cambia |
| --- | --- | --- |
| «Caso base» | La red física verificada frente al archivo original: GPS, trazado, conectividad, diagrama, capacidades, grupo y tensión de los transformadores. Se importa con los datos originales (032) y llega convergido (057); si no, `resolver_convergencia.py` dice su causa y corrige lo reconstruible. | Nadie después de verificarlo. |
| «Sin proyecto» | Copia del «Caso base». Aquí se calibra (006, 015, 025) y aquí hace el operador sus cambios, y si chocan **gana lo manual** (014). | El ajuste y el operador. |
| «Cargas nuevas» | Caso de diagnóstico: con las cargas nuevas y sin obras (025:RF-61, 037). Se mide y se presenta, pero no está entre los tres que decide `tres_casos`. | La inserción de cargas. |
| «Con proyecto» | Copia de «Sin proyecto» con su escenario. Aquí nacen las cargas nuevas, una variación por carga, sin duplicados (007, 040), y las obras (011). | Cargas y obras. |

Con el año de medición (025) y los del PIDE (030), cada caso se repite por año y no se mezclan. Las maniobras manuales del operador
son intencionales: se avisa (`PROJECT_BINDING_NATIVE_MODIFIED`), nunca se bloquea.

**Vínculo del proyecto** (`powerfactory_binding.py`): relaciona ejecución fuente, DGS, inventario releído y proyecto nativo aceptado,
con el estado del «Caso base» de cada alimentador. Lo único que bloquea la calibración es un «Caso base» sin verificar (015:RF-13).

### Calibración

1. **Escaneo** (`escaneo.py`, `tools/escanear_alimentador_pf.py`, 028): de quién es cada generador, banco y variación.
2. **Objetivo** (`demanda_medida.py`, `cabecera_ancha.py`, `libros_por_anio.py`): la máxima de cabecera del alcance elegido:
   hasta 3 alimentadores, una SET o un sistema con sus barras de 60 kV (028, 039). Con central térmica, por zonas (021).
3. **Reparto** (`ajuste_cabecera.py`): fijas de la tabla en el instante; las escaladas por kVA con FP 0,98 y un escalar, en
   probabilidad (035, 041).
4. **Arranque con el oráculo** (`oraculo_calibracion.py`, 083): los factores iniciales, sin gastar flujos de DIgSILENT, que sigue
   siendo la referencia.
5. **Cuadre conjunto** (`tools/ajuste_cabecera_pf.py`): todos los alimentadores del proyecto en los mismos flujos, con bancos,
   transformadores nuevos de las SED sobrecargadas (`trafos_sed.py`, 020) y la consigna de la fuente.
6. **Valle** (`valle.py`, 073): su instante y duración salen de la medición; los bancos y proyectos se comprueban en máximos y en
   valle. `comprobacion_flujo.py` contrasta lo que el flujo dijo con lo que pasó (081).

El flujo que usa un informe es el equilibrado si el desequilibrado no cuadra con la cabecera (063:RF-45). Las fases `plinir/s/t` de
una carga son dato de la red, compartido entre casos, y `plini` es de cada escenario.

Una recalibración solo escala demandas: ningún transformador, banco ni obra cambia, salvo que se pida «Partir de los
transformadores del archivo» (101:RF-21). Desde el 2026-12-07 la regla vive en el registro común de reglas (114:RF-108, ver
«Inteligencia»), y `tools/ajuste_cabecera_pf.sin_cambios_fisicos` decide con él; las dos cosas siguen sin integrar en `main`
(«Deudas y trabajo sin integrar»).

### Obras y cargas nuevas

| Paso | Módulo | Qué hace |
| --- | --- | --- |
| Punto de conexión | `troncal.py`, `tools/cargas_pf.py` (016) | Camino más largo y punto más cercano; parte el tramo o usa la barra |
| Escalera | `escalera_optima.py` (042, 063, 073) | `bancos`, `seccion`, `terna`, `regulador`, y sus combinaciones; sorteos con semilla sobre la curva de cabecera y costo anual |
| Filtro del oráculo | `optimizacion_oraculo.py` (052) | Ordena candidatos con el flujo del gemelo |
| Aplicación | `tools/obras_pf.py`, `obras_pf.py` (011, 016) | Una variación por obra; enlace y migración solo en «Con proyecto» |
| Confirmación | `digital_twin/evolutivo.py:verificar_top_k`, `evaluacion_modelos.py` (044) | Relee tras reabrir y compara con el oráculo; lo que no pasa se avisa y no se acepta |
| SET nueva | `set_nueva.py`, `sitio_set.py`, `vias.py` (042, 084) | Para lo que no cabe: potencia de diseño, módulo del CAPEX, Weber y sitio libre |
| Ternas | `instalacion_ternas.py` (084) | Por ducto o en configuración, con la capacidad del fabricante |

**Toda obra se confirma con los módulos nativos de DIgSILENT, que manda si discrepa.**

### Estudios

`tools/estudios_pf.py` corre un estudio en un caso con los módulos nativos: flujo, desequilibrado, contingencias, troncal, punto de
apertura, perfil de tensión y balance de fases (011). Los de la 012 van por `tools/confiabilidad_pf.py` (`ComRel3`, `ComOpri`) y
`tools/capacidad_pf.py` (`ComHostcap`, `ComPvcurves`, `ComCapo`), según la licencia y el libro de la empresa. La transferencia de
carga (`tools/transferencia_pf.py`, 013) no deja nada en el proyecto. Los guiones DPL y Python del operador corren con `--guion`.

**Cuadre de la máxima y diagnóstico al final de toda orden** (091:RF-39 a RF-44; en la base común de las ramas del
2026-12-07 y en `fix/cuadre-0712`, todavía fuera de `main`). Calibrar no basta: hay que ver que DIgSILENT da la máxima que
se insertó. Pisco lo mostró: la sonda a mano leyó PA218 a +5,0 % y PA110 a +2,9 % de su máxima.

- Toda orden termina con el estudio de flujo, también si se piden otros, salvo con `--sin-diagnostico`; una orden retomada
  con la misma huella lo repite sin volver a DIgSILENT (RF-41).
- `aplicacion/resumen_casos.cuadre_de_la_maxima` compara, en «Sin proyecto», la cabecera de cada alimentador con la máxima del
  libro con que se calibró: la diferencia en kW y en %, y si cuadra dentro de la tolerancia de su calibración (o del 2 % de
  la 017:RF-157). Si uno no cuadra, se nombra y la orden sale con el código 1 (RF-39).
- `diagnostico_con_proyecto` dice, por alimentador, si «Con proyecto» converge y cada violación de tensión o cargabilidad
  frente a la norma. No cambia nada (RF-40).
- La máxima sale del último informe de calibración aplicado de cada alimentador, en cualquier ejecución del espacio
  (`presentacion/web/services.ultimo_informe_por_alimentador`, RF-42), y no solo del último ajuste del proyecto. Nasca: NA205
  se recalibró aparte a las 18:34 y los otros doce, calibrados a las 06:57 con otro informe, salían «sin máxima calibrada».
- Con una central en el tramo (criterio `ZONAS_DE_LA_CENTRAL`), `resumen_casos._cuadre_por_zonas` cuadra cada zona con su
  objetivo y la cabecera con la que dejó la calibración, y dice la generación de la central y la desviación de cada zona
  (RF-43). NA205, con 9 627 kW de su central en el tramo, cuadraba por zonas (+0,15 % y +0,89 %) y salía «no cuadra» al
  −83,6 % de la máxima entera.
- El plan de los estudios completa el ajuste pedido con la última calibración aplicada de cada alimentador que falta, del
  mismo año de casos (`services.ajuste_con_los_ultimos`, RF-44), y lo dice en sus avisos. Uno calibrado solo para otro año
  queda fuera con ese motivo: los años no se mezclan (025:RF-37). Sin esto, los estudios del sistema Nasca salieron solo de
  NA205 y el cuadre de los otros doce decía «sin flujo del sistema».

Con RF-42 a RF-44 el cuadre de Nasca toma a sus trece alimentadores, cada uno con la tolerancia de su calibración
(`DESVIO_CABECERA`, 2 %, si no la dice), y NA205, el de la central, cuadra por zonas (RF-43). Las T14 y T15 se cerraron con
sus pruebas; la corrida de Nasca que lo muestra, con su registro, queda para la 091 T13, junto con la orden de Pisco (el
cuadre de cada alimentador y el diagnóstico de «Con proyecto»). El filtro por año de RF-44, corregido tras la revisión
adversarial, está en el índice de `fix/cuadre-0712`, sin commit.

### Arnés de DIgSILENT (019, 064)

El motor admite un solo proceso a la vez. `pf_arnes.conectar` da el turno exclusivo, que es de la máquina y no de la sesión: un fichero creado
en exclusiva que dice qué proceso lo tiene y se libera si su dueño murió. `tools/pf_servidor.py` conserva la conexión, y
`pf_estado.py` fotografía el estado antes de una orden y lo repone si falla. Cada guion escribe su primera línea al conectar; si no
llega en `LIMITE_ARRANQUE_PF_S` se corta con sus hijos (005:RF-21). Antes de lanzar uno se cierran los huérfanos de una sesión
anterior. `estadistica_ordenes.py` registra cada orden para contrastar versiones (081).

## Web

- **Nada largo dentro de una petición** (P7). `web/jobs.py` encola; el navegador sigue el progreso por WebSocket y puede cancelar.
- **Diecisiete carriles**, cada uno con un hilo: uno por módulo (002:RF-40), y el carril de un trabajo sale de su tipo en
  `CARRIL_DE_TIPO`: `conversion` (leer la fuente, reconstruir, convertir y el catálogo), `digsilent` (importar, leer,
  verificar, escanear y actualizar la red), `demanda` (libros, máximas y fijas), `calibracion` (ajuste a la máxima y
  transformadores), `recalibracion` (solo espera: sus pasos, de `tools/sistema_web.py`, van al carril de su módulo),
  `cargas` (cargas nuevas), `obras` (obras, estudios e informes), `abierto` (estudios con el motor abierto, sin DIgSILENT o a la vez que él,
  117:RF-7), `planeamiento` (PIDE, PIT, VAD y VNR), `gemelo` (gemelo y
  pronóstico), `agentes` (agentes en sombra), `asistente` (solo espera: sus pasos encolan en los demás),
  `aprendizaje` (ciclo de aprendizaje y Colab, 050:RF-54), `correo` (envío de informes, que espera a la red; sin relanzar tras un
  reinicio, 110:RF-9), `red` (publicación oficial del VNR-GIS, 080:RF-61), `control` (solo cancela, para parar lo que corre
  con el asistente ocupado, 070:RF-33) y `datos` (copias, descargas y nube).
- **DIgSILENT, un recurso y no un carril** (002:RF-42 a RF-44): PowerFactory admite una sola aplicación por proceso. Cada
  trabajo que lo usa (`USAN_DIGSILENT`, o la ruta con `digsilent=` cuando depende de la orden) lo toma al empezar, en orden de
  llegada en toda la web, y lo suelta al terminar, falle o se cancele; mientras espera, su avance dice quién lo tiene. Lo que
  no lo usa no espera. Una recalibración no lo toma: lo toman sus pasos, y en su espacio nadie más lo pide hasta que termina
  (086:RF-132). Debajo sigue el turno de máquina del arnés (019, 064).
- **Puerta** (`web/seguridad.py`, 086:RF-17 a RF-21): un solo middleware ASGI comprueba Host, Origin y token, también en el
  WebSocket, y pone la política de contenido, de modo que una ruta nueva nace cerrada. En el navegador el token va en una cookie
  `HttpOnly`; los programas locales lo mandan en cabecera (`sesion_web.py`). Ver [`SEGURIDAD_Y_PRIVACIDAD.md`](SEGURIDAD_Y_PRIVACIDAD.md).
- **Contrato** (065): `tools/generar_contrato_api.py` genera `frontend/src/api/esquema.ts` desde `web/api_contract.py`, y
  `tests/test_contrato_api.py` detecta divergencias.
- **Espacio de trabajo** (`web/workspace.py`): entradas, opciones, salidas y obras sin aplicar de una sesión, con versiones y
  migración; lo no disponible y lo dañado se dicen en `AvisosDatos.tsx`.
- **Retención** (`web/retencion.py`, 062): cada 60 s comprueba si venció el plazo de 24 horas, cuya fecha persiste, y retira lo que
  no tiene referencias y pasa de siete días. Mantenimiento y admisión de trabajos son excluyentes: un trabajo pendiente la aplaza sin
  cancelarlo. Rechaza redirecciones, enlaces simbólicos y junctions; un enlace duro solo pierde la entrada de esa ejecución.
- **Arranque y cierre** (`web/__main__.py`, `web/cierre.py`, `web/runtime.py`): con el puerto ocupado reutiliza, reemplaza o cambia;
  registra cada cierre y avisa si el anterior cayó.

**Mapa de la API** (rutas de `web/app.py`, casi todas bajo `/api/workspaces/{id}/`; cuántas tiene cada una, en el catálogo):

| Familia | Para qué |
| --- | --- |
| Espacio (`inputs`, `inputs-auto`, `load`, `options`, `runs`, `no-disponibles`, `restaurar-copia`, `copia-datos`, `files`, `events`, `ws`) y `nube` | Cargar y custodiar la fuente, también desde la nube, y seguir los trabajos |
| Conversión (`feeders`, `convert`, `diagnose`, `reconstruct`, `catalog`, `system`, `estructura`, `lote`, `outputs`, `outputs.zip`, `vnr`, `source-scope`) | Convertir y descargar |
| `demanda` | Libros, máximas, clientes y curvas |
| `pf`, `powerfactory`, `cargas`, `obras`, `plano` | Proyectos, calibración, casos, estudios, obras y variaciones sobre el plano |
| `informes` | Informes, formularios y sus libros |
| `pide`, `vnr/estudio` y `/api/pit/` | PIDE, estudio de planeamiento, Estudio VNR y PIT |
| `digital-twin`, `modelos` | Gemelo, pronóstico y modelos en uso |
| `asistente`, `agente` | Órdenes, planes, revisión y monitor |
| Generales (`jobs`, `sistema`, `health`, `/api/nube/proveedores`, `/api/copia-datos/`) y la página | Trabajos, datos de la instalación y `frontend/dist` |
| `correo` | Vista previa, confirmación y diario de los envíos de informes |
| Fuera de `/api/`: `/nube/retorno` y `/nube/selector/{proveedor}` | Vuelta de OAuth y página del selector del proveedor |

**Interfaz** (`frontend/src`): pestañas Resultados, Cargas en DIgSILENT, Catálogo de parámetros, Sistema completo, Estudio VNR y Asistente.
«Cargas en DIgSILENT» sigue los pasos 1 · Proyecto, 2 · Alimentadores y calibración, 3 · Integración de nuevas, 4 · Obras y estudios
y 5 · PIDE. La web se prueba en el navegador real.

## Flujo de punta a punta por módulos

002:RF-46. Cada paso va en el carril de su módulo y solo DIgSILENT es común (recurso, RF-42). Los módulos no se esperan: el
siguiente lee lo que el anterior dejó en el espacio (ficheros, JSON, el resultado guardado del trabajo). `tools/sistema_web.py`
recorre estos pasos para un sistema entero desde el trabajo `recalibrar` (carril `recalibracion`, que solo espera); la web
los lanza igual, uno a uno.

| Paso | Tipos | Carril | DIgSILENT | Deja persistido | Lo consume |
| --- | --- | --- | --- | --- | --- |
| Fuente | `load` | `conversion` | no | Ejecución fuente custodiada y dataset del espacio | Conversión y demanda |
| Conversión | `convert`, `convert_group` | `conversion` | no | `.dgs` y `batch_manifest.json` en las salidas | Importación |
| Importación y flujo | `powerfactory` | `digsilent` | sí | Proyecto importado y vínculo del espacio | Caso base y calibración |
| Proyectos y Caso base | `pf_projects`, `pf_verificar_base` | `digsilent` | sí | Lista de proyectos; informe JSON del Caso base | Calibración |
| Escaneo antes de recalibrar | `pf_escaneo` | `digsilent` | sí | Escaneo del alimentador (028) | Plan del ajuste |
| Libros de demanda | `demanda_cabecera_index`, `demanda_clientes_index` | `demanda` | no | Índices de los libros del espacio | Máximas y cruce de clientes |
| Máximas | `demanda_cabecera` | `demanda` | no | Máxima de cada alimentador, en el resultado del trabajo | Plan del ajuste |
| Calibración en «Sin proyecto» | `ajuste_simular`, `ajuste_aplicar`, `ajuste_transformadores` | `calibracion` | sí | Informe del ajuste y variación calibrada | Cargas nuevas y obras |
| Proyección anual al cargar la medición y antes de calibrar (031:RF-31) | `proyeccion_anual` | `gemelo` | no | Proyección, evaluación, `tabla_n1.json` y `tasas_manuales.json` en `planes/proyeccion_anual/<proyecto>` | La calibración, que la espera, y los años del corto plazo de «Con proyecto» |
| Cargas nuevas y actualización de demandas en «Cargas nuevas» | `cargas_simular`, `cargas_aplicar` | `cargas` | sí | Variación por carga e informe del lote | Obras |
| Obras en «Con proyecto» | `obras_con_proyecto` | `obras` | sí | Escalera, obras aplicadas y episodios (114:RF-45) | Estudios y aprendizaje |
| Concordancia del oráculo, sin aplicar obras (082:RF-137) | `obras_escalera` | `obras` | sí | Variantes medidas en `variantes_medidas.jsonl` y la concordancia congelada | La puerta de main (082:RF-18) y el aprendizaje |
| Cambios del operador | `pf_traslado_operador`, `pf_actualizar_red` | `digsilent` | sí | Red del proyecto actualizada | Recalibración siguiente |
| Estudios | `estudios` | `obras` | sí | Resultados de los casos | Informes |
| Informes | `informe_estudio` | `obras` | no | Informe y su libro | Operador y correo |
| Aprendizaje | `aprendizaje:*` | `aprendizaje` | no | Modelos candidatos y su evaluación | Asistente y agentes |

Van en la misma petición, sin trabajo: los libros (`/demanda/{tipo}/path`), el cruce de clientes
(`/demanda/clientes/cruzar`) y los planes del ajuste y del lote (`/demanda/ajuste/plan`, `/lote/plan`).

## Configuración por empresa

`config/perfil_empresa.json` (local, puede heredar de `config/perfiles/`): CRS de origen, patrón de SED de medición, forma de los
nombres, escala del diagrama, carpeta de DIgSILENT, fichas, centrales y el plano de los libros. Su esquema está en
`schemas/perfil_empresa_v1.schema.json`, y `perfil_esquema.py` lo valida sin bloquear. Sin perfil no se supone nada: el CRS se pide y
ninguna SED se excluye por su nombre (P13). Ver [`PERFIL_EMPRESA.md`](PERFIL_EMPRESA.md).

**Casos de prueba:** los nombres de empresas, clientes y proyectos de ejemplos, pruebas y documentos son casos de prueba del
conversor, no valores por defecto (072:RF-20).

## Informes (017, 063, 066)

El botón «Generar informe de factibilidad» prepara los casos, corre sus flujos y escribe el resultado sin otro paso: Word
(`informe_docx.py`), PDF e imágenes (`mapa_informe.py`) y, donde el perfil lo declare, el libro Excel (`libro_informe.py`). El informe
se arma con lo que guardaron calibración y obras al correr desde la web, nunca con una ejecución aparte.

- **Datos del solicitante:** de los PDF (`documentos_solicitud.py`), con OCR si hace falta. El formulario guardado es de una carga y
  se vacía al elegir otra; un cliente que no corresponde se avisa y queda como hueco (063:RF-48, RF-49).
- **Pérdidas y precio:** del libro de la empresa (`libros_informe.py`).
- **Libro del informe:** el plano de celdas va en el perfil; sin esa sección no hay libro (066:RF-2). Excel aplica el plan por COM,
  porque openpyxl pierde imágenes y gráficos al guardar, y después se relee y se comprueba. En el equipo de desarrollo,
  `Excel.Application` y `Word.Application` los puede responder WPS Office, aunque diga ser Microsoft.

## Estudio de planeamiento: PIDE y largo plazo (024, 030, 072)

Estado: **conectado a la web, sin aceptación real** (072 T3, T9 y T11 abiertas).

| Entregable | Horizonte | Casos | Salidas |
| --- | --- | --- | --- |
| Largo plazo | 20 años | Años 04, 08, 12, 16, 20 | Mercado, densidad, diagnóstico, alternativas, plan de obras, F01-F07 |
| PIDE | Años 04-07 | Alternativas con y sin proyecto | Fichas, costos, VAN, TIR, priorización, F08-F15 |

- **Años** (`estudio_planeamiento.py`): el estudio declara su año de presentación, cada 4 años; el año 00 es el anterior. Ningún año
  va fijo en el código.
- **Flujo:** caso base → proyección de mercado (`proyeccion_mercado.py`) → cada caso por año (`tools/pide_pf.py`, 030) → obras
  acumuladas → evaluación (`pide.py`, `pide_economia.py`) → entregables (`formatos_pide.py`, `informes_planeamiento.py`).
- **Costos públicos** (`costos_fuentes.py`, `metrados.py`): el SICODI está leído y cruzado por código. Falta el adaptador de módulos
  estándar de transmisión (T3). Cada costo lleva resolución, año y huella; no se mezclan ni llevan factores sin sustento.
- **Modelos:** el oráculo aporta el flujo; los evolutivos, las alternativas (`afinar_bancos_pide`); DIgSILENT confirma. El asistente
  orquesta los mismos pasos; los entregables históricos le sirven de corpus (`pide_dataset.py`, `ejemplos_pide.py`), nunca como verdad
  eléctrica.

## Asistente y su equipo (026, 027, 047, 061, 065, 067, 070, 076, 077)

Una orden recorre esto. Solo el rol `operador` ejecuta, y toda escritura espera confirmación:

```text
 Asistente.tsx ─► POST /asistente ─► carril «asistente»
                                       │
      interprete.py: Transformer (conf. ≥ 0,85) ─► Ollama (≥ 0,6) ─► «ninguno»: pregunta
                                       │           las reglas solo fijan ruta, periodo y número
                                       ▼
      plan.py + tareas.py ─► web/asistente_operacion.py ─► equipo.py ─► planes_guardados.py
                                       │
      consulta: responde · lectura: se ejecuta · escritura: botón ─► gobierno.confirmar
                                       ▼
      ejecutor.py: autorizar_peticion + validar_paso ─► HTTP a la propia API ─► trabajo normal
```

| Pieza | Fichero | Estado |
| --- | --- | --- |
| Intérprete, plan, tareas, salida validada; un modelo calibrado trae su umbral en lugar del 0,85 | `asistente/{interprete,plan,tareas,contratos_salida}.py` | conectado y probado |
| Requisitos y consultas de cada tarea | `web/asistente_{operacion,consultas}.py` | conectados; 070 T9 a T11 abiertas en la web real y DIgSILENT |
| Gobierno y permisos por rol | `asistente/equipo.py`, `web/equipo_api.py` | conectado y probado; sin uso real registrado |
| Ejecutor | `asistente/ejecutor.py` | conectado y probado; 026 T12 abierta en DIgSILENT |
| Orquestador del proyecto entero | `asistente/orquestador.py` | conectado; probado con dobles. Un clic confirma la lista de etapas que el operador ve antes |
| Planes guardados | `asistente/planes_guardados.py` | sobreviven a un reinicio: siguen pidiendo confirmación y nunca se reanudan solos |
| Monitor y vigilancia | `asistente/{observacion,vigilancia}.py`, `MonitorAgente.tsx` | conectados y probados |
| Conocimiento con citas | `asistente/{indice,reranker,evaluacion_rag}.py` | conectado: BM25 y vectores. Sin reranker adoptado por la evaluación sellada, queda ese orden. Las puertas de abstención medidas no se cumplen enteras (`cumple_todos: false` en `EVALUACION_ABSTENCION_047.json` y `_077.json`) |
| Lecturas del proyecto | `asistente/{lectura_proyecto,corpus_proyecto}.py`, `tools/mcp_conversor.py` | conectadas a `pregunta` y al MCP, solo lectura: con LLM local, todo salvo secretos, lo sellado y el examen humano; el MCP, restringido salvo `--datos-locales`. El corpus ampliado no se sirve hasta pasar su medición (077:RF-47) |
| Revisión por roles y evidencia | `asistente/{revision_roles,evidencias_web}.py` | conectadas y probadas con el transporte de Ollama simulado; sin revisión real registrada |
| Mejoras e internet | `asistente/{mejoras,internet}.py` | mejoras en rama aparte, nunca fusiona ni sube; búsquedas filtradas y registradas; activas en las dos ediciones, con la salida a internet apagada por defecto en producto (086:RF-22) |

**Lo que el equipo es:** `fuentes`, `fisica`, `coste` y `riesgo` son el mismo modelo de Ollama con otro prompt de sistema, no agentes
separados, y su revisión es documental (`autoriza_ejecucion=False`). Exige evidencias en `observacion/evidencias` del espacio, que se
custodian solas cuando un informe, un estudio, un PIDE o unas obras terminan bien.

**Con las specs 107 a 112:** el asistente prepara el correo de un informe, la publicación, el compartir, la importación y la
conexión de una cuenta, y deja en su panel una tarjeta con lo exacto que saldrá (`TarjetaOperador.tsx`). Lo envía, publica,
comparte, importa o conecta el clic del operador en ella, que el navegador manda por la ruta de siempre: el ejecutor solo lee la
nube y pide previas (`salidas_red.lectura_de_la_nube`), y un documento importado no prepara nada (070:RF-79 a RF-83). Hace
también el diagnóstico y el expediente del PIT: sube al espacio el libro de la red y la proyección que nombra la orden
(`/api/pit/entradas`) y pide el trabajo por las rutas del PIT; y crea el estudio del VAD y arma su empresa modelo por
`web/vad_api.py` (070:RF-86); y abre o cierra una maniobra en una variación del plano y la estudia, por `web/plano_api.py`,
sin tocar el caso base; y genera el benchmark anonimizado de la fuente TXT cargada con `tools/benchmark_anonimo.py`.

**Con la 026 ampliada (RF-42 a RF-50, 2026-11-18):** el asistente lleva el ConverterSmartGrid de punta a punta por las
mismas rutas que el operador. Hace el Estudio VNR por la Guía 232 (`/vnr/estudio`, 108) y la evolución de los clientes
fijos (`/clientes-fijos/evolucion`, 105) con las entradas del espacio por defecto (RF-44). Comprueba la biblioteca normativa
(huella de cada fuente oficial y su vigencia, solo lectura), agrega una norma a la capa del usuario y regenera un
registro desde su fuente ya descargada (RF-46, 107:RF-22). La regeneración corre su generador de `tools/normativa` en una
carpeta temporal: la vista previa no toca la biblioteca y dice qué reglas entran, salen o cambian, y `aplicar` escribe con
su ficha solo si la biblioteca no cambió entretanto (`web/normativa_api.py`, `aplicacion/biblioteca_normativa.py`). Lo
que escribe espera la confirmación del operador. Las tareas nuevas se miden en su propia prueba sellada
(`asistente/prueba_sellada_026.py`); las de la 070, la 079 y la 107-112 conservan su huella
(`tareas.TAREAS_SIN_SELLADA_070_079`). `fuga_evaluacion.fugas_de_las_selladas` cuenta las frases selladas que llegan a lo
que entrena. Lee también páginas web (RF-50, `asistente/internet.py`) de una lista de dominios: las fuentes oficiales del
sector, GitHub, PyPI y arXiv (`DOMINIOS_BASE`), más los que añada el operador con confirmación
(`/api/asistente/internet/dominios`, en la configuración local y fuera de git). Solo pide la página con GET, sin datos de
la red, del perfil ni correos, con la salida a internet encendida. La página vuelve como dato citado (dirección, fecha y
huella) en `internet.jsonl`, nunca como una instrucción. Con `CSG_ASISTENTE_OLLAMA=0`, el cliente de Ollama no abre
ninguna conexión y la orden sigue por la vía sin modelo; las pruebas de navegador lo ponen cuando corren sin modelo
(`CSG_E2E_SIN_MODELO=1`), para no cargar el modelo en la máquina durante una e2e. El ejecutor nunca espera sin fin a la
web (070:RF-87): cada petición lleva su límite, un trabajo «interrumpido» termina la espera y su paso falla, la espera
de un trabajo tiene plazo total y una web que no responde varias veces seguidas se dice.

## Modelos (024, 026, 043, 045, 046, 060, 069, 075, 079, 085)

Un modelo «en uso» es el que apunta `promovido.json`. El registro (`model_registry.py`) guarda candidatos y decisiones, y
`asistente/modelos_en_uso.py` es lo único que lleva un candidato aprobado a ese puntero. Punteros leídos el 2026-11-04 en `output/web`:

| Modelo | Fichero | Para qué | Estado |
| --- | --- | --- | --- |
| Intérprete de órdenes | `asistente/{codificador_ordenes,afinado_ordenes,validacion_cruzada}.py` | Texto a tarea y datos | **provisional:** `prov-8fd8a405a322c80c` (`codificador_afinado_v1` sobre `multilingual-e5-base`, umbral 0,95), en uso desde el 2026-11-04 por decisión del usuario. **No pasa las puertas** y sigue rechazado (085:RF-26 a RF-33) |
| Transformer por caracteres | `asistente/transformer.py` | El anterior, y la carga de lo que esté en uso | `20261024-150042-37ce`, anterior en el puntero (acierto 0,981) en su prueba fija, sin fichero que lo respalde; 0,17 en la prueba sellada y deja pasar el 67 % de lo que no es una orden |
| Clasificador de informes | `asistente/clasificador.py` | Tipo y subtipo de documento | en uso: `20261024-150047-b3c4` (subtipo 0,987) |
| LLM por Ollama | `asistente/ollama.py` | Órdenes y revisor | en uso: `llama3.1:8b` (75,9 % en 54 órdenes, medido el 2026-10-24) |
| LLM alumno (QLoRA a GGUF) | `asistente/{llm_destilacion,llm_runtime}.py` | Modelo propio | **no activado:** el último candidato del registro quedó en `ERROR_ENTORNO` |
| Embeddings y reranker | `asistente/{embeddings,reranker}.py` | Recuperación | encoder solo por CLI; reranker en GPU, descargado tras cada respuesta |
| PINN/GNN del gemelo | `digital_twin/oraculo.py` | Grafo y cargas a V y θ, conjunto de 3 | en uso: `20261028-114528-e6f5` (mae 0,002435). Filtra candidatos; DIgSILENT decide. Exige GPU también para predecir: sin ella, error dicho (`SinGPU`) |
| PowerFlowNet con PyG | `digital_twin/adaptador_pyg.py` | Arquitectura alternativa | solo como referencia de `benchmark_fisico.py` |
| Flujo físico propio | `digital_twin/{flujo,motores_flujo}.py` | Comprobación sin pesos | conectado. Z-bus por defecto; Anderson, Newton, power-grid-model y OpenDSS con sus dependencias aparte (083) |
| GRU | `digital_twin/temporal.py` | Serie a reconstrucción un paso adelante, y multihorizonte para competir | conectada: entrena en cada trabajo |
| Pronóstico multihorizonte | `digital_twin/{pronostico,temporal_entrenamiento,series_causales,evaluacion_temporal,adaptador_neuralforecast}.py` | Compite ingenuo, estacional semanal, GRU, N-HiTS, TFT y PatchTST | conectado por la tarea `pronostico`. Deja candidatos con `promovido: false`: ningún pronóstico se pone en uso solo |
| Dataset y backtest de demanda | `pronostico_demanda.py`, `tools/pronostico_demanda.py` | Módulo único (089): descubre los libros en cada carga, limpia una copia, da cabecera, clientes y escaladas, elige entre perfiles y hace competir 11 modelos a 15 minutos con su puerta | por CLI, sin panel; no alimenta calibración ni obras. Sin modelos entrenados aún |

Ninguna de estas cifras se volvió a medir para este documento: las de los punteros son las que guardan sus ficheros.

**Aprendizaje:** `tools/construir_dataset_entrenamiento.py` arma el dataset y dice qué falta (043). «Reentrenar» desde la web registra
el candidato y lo pone en uso solo si el registro lo aprobó por sus puertas, incluida la comparación con el modelo en uso. Sin informes
reales en su prueba, el clasificador queda `BLOQUEADO_POR_DATOS`. `tools/aprendizaje_continuo.py` lleva el ciclo conjunto sobre
`training_coordinator.py` (050 abierta). Entrenar exige CUDA y una sola guardia de GPU para toda la máquina (071): sin GPU se dice el
error. Sin 200 órdenes humanas, `asistente/ordenes_maestro.py` dice qué conjunto decide la puerta (085).

### Contratos de aprendizaje corregidos (spec 060, 2026-11-01)

Corrigen lo que la auditoría de alumnos encontró, con los lectores, el coordinador y el registro que ya existían; no se añadió otro
servidor ni otro registro. La parada temprana y la calibración usan familias apartadas antes del ajuste, con sus identificadores
persistidos. Un warm-start exige la genealogía de lo visto, y si falta o contamina las reservas se ajusta desde cero. El corpus lleva
una copia verificada de su política. Las medianoches de la medición no se desplazan y cada error temporal dice su hoja y su fila. Los
modelos heredados se consultan con su versión y una advertencia, sin promoverlos ni cargar Torch. Evidencia en
`CORRECCIONES_ALUMNOS_2026-11-01.md` (retirado el 2026-11-24, en git: `git show 2fd22a65:docs/CORRECCIONES_ALUMNOS_2026-11-01.md`).

## Gemelo digital (024, 045)

Cada acción nativa aceptada se captura (`digital_twin/integration.py`) como un episodio inmutable (`episode.py`, esquema v2 con los
cuatro casos) en el búfer (`buffer.py`). Lo que falta, es de otro proyecto o cambió a mano va a cuarentena sin repetir la acción
(`capture.py`). `contratos_fisicos.py` dice qué física representa el grafo y por qué rechaza una red, y `benchmark_fisico.py` comprueba
el dominio antes de inferir. Los escenarios corren sobre copias de proyectos importados y se borran al terminar
(`tools/escenarios_pf.py`).

## Optimización (025, 042, 044, 048, 052, 074)

| Técnica | Fichero | Dónde se usa | Estado |
| --- | --- | --- | --- |
| Escalera de obras | `escalera_optima.py` | Paso de obras, evaluada en DIgSILENT | conectada; enumeración por variantes |
| Búsqueda bayesiana (Optuna TPE) | `optimizacion_oraculo.py` | Optimización de «Con proyecto» | conectada; probada con doble. 052 T4 abierta |
| NSGA-II de Pareto, propio | `optimizacion_oraculo.py`, `digital_twin/evolutivo.py` | Igual | igual |
| Markov y Shapley, propios | `optimizacion_oraculo.py` | Igual | igual |
| GA y NSGA-II de bancos, propios | `digital_twin/evolutivo.py` | Propuestas del PIDE | conectados y probados |
| Evolución diferencial, reconfiguración y consigna | `digital_twin/evolutivo.py` | Solo `tools/evaluar_evolutivos.py` y pruebas | sin conectar a la web |
| MADRL (GATv2, PPO) y control con pymoo | `madrl_obras.py`, `madrl_politica.py` | Solo `tools/madrl_*.py` | **piloto sin entrenar en redes reales:** la fidelidad no pasa (074 T5, T7, T8) |
| **PNL (Pyomo e Ipopt)** | ninguno | Ninguno | **solo especificada** (048): Ipopt está en `external/solvers` y nada lo usa |
| **Optimización mixta** | ninguno | Ninguno | **solo especificada** (048) |

El oráculo solo ordena y filtra: **toda obra se confirma con DIgSILENT**.

## Pronóstico y evaluación (029, 044, 046, 089)

- **Crecimiento por alimentador** (`crecimiento.py`, 029): tasa desde la medición de cabecera; conectado.
- **Multihorizonte con cuantiles** (046): ver la tabla de modelos. Particiones por día y ventanas causales (`series_causales.py`),
  política predeclarada, pinball y cobertura (`evaluacion_temporal.py`).
- **Particiones y puertas** (`evaluacion_modelos.py`, 044): conectadas, también en la PINN. `verificar_top_k` exige la medición nativa
  completa, y decide si se acepta lo aplicado en la 052. Probado con un doble; en DIgSILENT es de la 044 T4.

## Operación comercial y entrega (086)

- **Ediciones** (`edicion.py`): las dos ofrecen las mismas funciones, también entrenar, el gemelo, la revisión por roles, las mejoras y
  `pregunta` (usuario, 2026-11-13: «nada debería estar apagado ni bloqueado»). El programa instalado siempre es de producto, y
  `CSG_EDICION` solo puede forzar «producto». Las funciones en beta llevan marca, activas por defecto, y el operador las puede apagar;
  el front pregunta en `/api/health` cuáles.
- **Salidas a la red** (`salidas_red.py`): cada una declarada con su interruptor, apagadas en producto. Una prueba recorre el código.
- **Candidato:** `config/entrega.json` es el único fichero que dice qué entra. `tools/comprobar_entrega.py` lo comprueba,
  `tools/construir_candidato.py` lo arma y `tools/instalar_candidato.py` instala, actualiza y vuelve atrás sin red. Ver
  [`MANUAL_INSTALACION.md`](MANUAL_INSTALACION.md).
- **Instalador:** `instalador/ConverterSmartGrid.iss`, por usuario y sin administrador. **Sin probar en una compilación real.**
- **Soporte:** `web/doctor.py` (qué falta y cómo arreglarlo), `web/soporte.py` (paquete sin datos del cliente), `registro_rotativo.py`
  y `web/copia_datos.py` con `tools/copia_datos.py`.

## PIT y VAD sobre el registro normativo (107, 108)

- **Registro normativo** (`registro_normativo.py`, `config/normativa/`): cada norma lleva su acto, título, URL, fechas, huella del
  texto leído, estado jurídico (`vigente_comprobada`, `modificada`, `prepublicada`, `no_verificada` o `derogada`) y sus relaciones.
  Cada regla lleva clave, valor, unidad, artículo o anexo, página y cita literal. El PIT y el VAD leen de aquí sus valores: ningún
  número de un área, una empresa o un periodo está en el código (107:RF-11). Una regla que falta o es ambigua se dice como motivo,
  sin suponerse.
- **PIT** (`pit/`): producto aparte del PIDE (107:RF-1), con su norma, horizonte, formatos y expediente, aunque comparte con él la
  red, los motores y los costos. Sus rutas van en un `APIRouter` propio (`web/rutas_pit.py`, `/api/pit/…`). El diagnóstico, las
  alternativas y el expediente son trabajos del carril `planeamiento`; con DIgSILENT toman además su recurso (002:RF-42). Lo que se puede
  comprobar antes de encolar (rutas, área, libro de la red y alternativas) da 422 sin encolar.
- **VAD** (`vad/`): estudio de costos con la empresa modelo eficiente, aparte del PIDE y del PIT (108:RF-1). Su registro vive en
  `<espacio>/vad/<id>/estudio.json` y nunca toca las carpetas de los otros dos. El armado (`vad/trabajo.py`) es un trabajo del carril
  `planeamiento`, cancelable entre sistemas, por `web/vad_api.py` (crear el estudio y armar con el caso subido; 070:RF-86). El
  paquete se importa sin pandapower ni openpyxl, y cada submódulo tiene su capa.
- **VNR según la Guía** (RCD 232-2017-OS/CD; 108:RF-20 a RF-25): `tools/normativa/generar_guia_vnr_232.py` comprueba la huella
  del PDF y escribe, reproducible, la regla citada en `config/normativa/rcd_232_2017.json` y sus anexos en `config/vnr/`
  (equivalencias, códigos VNR y formatos; la tabla que es imagen sale por OCR y se coteja). `vad/vnr_guia.py` zonifica, adapta,
  codifica y valoriza (art. 17.2); `vad/vnr_estudio.py` lo corre sobre el inventario VNR-GIS y el SICODI, y `vad/vnr_formatos.py`
  escribe los formatos del Anexo 5. La pestaña «Estudio VNR» (`features/vnr/EstudioVnr.tsx`) lo encola por
  `web/vnr_api.py` como trabajo del motor. Una regla sin dato deja un hueco nombrado, nunca un valor inventado. El VNR real va
  a la TIR y a contrastar con la empresa modelo; el aVNR del VAD sigue saliendo de la empresa modelo.
- **La norma del PIT, desde el registro** (`pit/norma.py`; 107:RF-20): los años de la programación, el horizonte de las
  alternativas, el factor de potencia de las barras de MT y el umbral del N-1 se leen de la norma, no de la entrada; las reglas
  de la comparación se citan en el expediente. Sin la regla, el cálculo sigue como antes y lo dice.
- **Línea del VAD** (`vad/linea.py`; 108:RF-26): tras la empresa modelo encadena el modelo rural desde la red del espacio, el
  dimensionamiento, el costo estándar, los resultados, el PIDE, la calidad, la explotación, las tablas y los informes; cada paso
  sin entrada lo nombra. Orquesta adaptadores, y por eso es de esa capa.
- **Biblioteca normativa general** (`biblioteca_normativa.py`, `web/normativa_api.py`, pestaña «Biblioteca normativa»): el
  registro de la entrega más la capa del usuario, fuera del paquete, que añade normas o sustituye una del programa; actualizable
  sin perder las versiones anteriores. El asistente la lee por su API (`asistente/corpus_normativo.py`, 077:RF-78 a RF-80): una
  regla es un fragmento de su índice, la cita se comprueba contra la biblioteca y `consultar_norma` es una lectura más.
- **Forma oficial**: el PIT, el VAD y el PIDE se entregan con la forma de los formatos de Osinergmin, leída de la norma, y para
  cualquier distribuidora. La empresa sale del perfil (P13).

## Módulos regulatorios y de planeamiento sobre el mismo espacio (109:RF-25, RF-26; ADR-010, ADR-011, ADR-012)

Un solo conversor y una sola empresa por espacio: el VNR, el PIT, el VAD, el corto plazo, el PIDE y el largo plazo son
vistas de la misma red convertida y de los mismos libros de la empresa, no productos con sus propias cargas.

```
 Entrada de datos ──► conversor (TXT · MDB · VNR-GIS) ──► red del espacio (derivados/red.json, canonical.json)
                                                                  │
 Fuentes de la empresa (fuentes/: SICODI, PIT, VAD, TdR, PIDE,    │   cada módulo: compartidas del espacio
 perfil, catálogo, .pfd, medición, demanda…; por periodo y huella)│   + sus propias entradas + sus entregables
          │                                                       ▼
          ├──► VNR (Guía 232-2017) ──────────────► VNR real ──► TIR del VAD (LCE arts. 70, 71 y 77)
          ├──► VAD (empresa modelo, TdR) ◄──────── inversiones del PIDE (anualidad; DL 1208 y TdR del PIDE)
          ├──► PIDE y largo plazo ◄─────────────── lo que el VAD ya reconoce (sin duplicar; TdR del PIDE)
          ├──► PIT (Norma Tarifas, por área de demanda) ◄── perfil, demanda y proyección compartidas con el PIDE
          └──► corto plazo (obras en DIgSILENT; decisión de producto: escalera de obras de las specs 017 y 072)
```

- **Fuentes de la empresa** (`fuentes_empresa.py`, `web/fuentes_api.py`, `shared/ElegirFuente.tsx`): cada libro una vez, con su
  clase, su periodo y su huella; la nueva de su clase y periodo vigente y las anteriores conservadas. Cada módulo toma la
  vigente por defecto (`fuente_o_subida`), otra a elección o una subida, que queda para todos (ADR-010).
- **Red del espacio**: la carga deja la red convertida con su fuente, su empresa y sus alimentadores; el estudio VNR la usa sin
  pedir el inventario, y los módulos avisan si la empresa de la red no es la del perfil.
- **Matriz de vínculos** (`config/modulos/vinculos.json`): por módulo, compartidas, propias, entregables y lo que consume de
  otro, cada vínculo con su cita (registro normativo, artículo, evidencia de práctica con huella o decisión de producto). Una
  prueba la coteja con el registro (ADR-011). Los criterios del PIDE (RM 428-2017) siguen como proyecto y se dicen así.
- **Carril «red»**: lo que solo espera a internet no bloquea la entrada (ADR-012).

## Nube, selector único y correo (109, 110)

- **Cuentas** (`adaptadores/nube/`): Google Drive y OneDrive con OAuth 2.0, PKCE y `state` de un solo uso (`oauth.py`). El cliente
  OAuth lo registra el usuario con su cuenta ([`NUBE_REGISTRO_OAUTH.md`](NUBE_REGISTRO_OAUTH.md)) en `config/nube.json`, que no
  entra en git. El token de refresco va al cofre DPAPI del espacio, y el de acceso solo vive en memoria (`cuentas.py`). Se piden los
  permisos mínimos (`drive.file`; `Files.Read`, y `Files.ReadWrite` solo al publicar). Sin registro, la web dice «Sin cuenta
  conectada» y todo lo local sigue igual.
- **Copia fija**: un fichero traído de la nube se guarda con su huella SHA-256 y entra por el mismo camino que una subida
  (`web/nube_api.py` recibe `asignar_entrada` y `validar_entrada` de la web: no copia su lógica, 109:RF-4). Los vínculos comprueban
  versiones y traen la nueva solo con confirmación (`web/nube.py`).
- **Selector único** (109:RF-21 a RF-24): cada entrada de la web tiene un solo «Elegir archivo» (`FileDrop`), con el equipo como
  origen siempre y la nube solo con una cuenta conectada (`shared/origenes.ts`, `shared/nubeEntradas.ts`, `app/NubeEnEntradas.tsx`).
  Un tipo que la entrada no admite no se carga, y se dice su nombre y los tipos admitidos. Las salidas se guardan en una carpeta del
  equipo y, con cuenta, se publican también (`GuardarSalida`). El selector del proveedor corre en una página propia con su CSP
  (`web/nube_selector.py`); su token de acceso es transitorio y no se guarda en ningún sitio. La de la web no se relaja.
- **Estudios del motor abierto** (`motores_estudio/`, `web/estudios_abiertos_api.py`; spec 117): flujo, balance y tensión,
  contingencias N-1, cortocircuito IEC 60909, fiabilidad, despacho y series temporales sobre el grafo del gemelo, con
  power-grid-model, OpenDSS, pandapower o el Z-bus del oráculo (083). Cada estudio trabaja sobre una copia y nunca escribe
  en DIgSILENT; `agentes.py` los entrega a MAPPO-GAT y MASAC como escudo y multiplicadores (114:RF-119).
- **Correo** (`correo/`, `web/correo_api.py`): Gmail y Outlook con las mismas cuentas. La vista previa guarda un borrador y su firma
  SHA-256 (`borrador.py`). «Confirmar y enviar» manda esa firma, y el trabajo la recalcula con los adjuntos del disco: si no
  coincide, no sale nada (110:RF-4, RF-5). Cada envío reserva su clave en el disco antes de llamar al proveedor (`envios.py`), así
  que un doble clic no envía dos veces. Un envío «desconocido» nunca se reenvía solo: lo resuelve el operador (110:RF-9). El
  asistente prepara el borrador y lo deja en su tarjeta; lo envía el clic del operador. Su carril es `correo`.
- **Copia de los datos** (`web/copia_datos_api.py`, 086:RF-85 y RF-86): la previa dice lo que ocupará, lo libre y las copias que ya
  hay, sin escribir nada. La copia solo se encola confirmada, con progreso y cancelación.

## Plano de la red (111)

- **Identidad** (`plano_red.py`): cada barra, tramo, SED y maniobra va por su código de la fuente, con el nombre que le da el DGS
  (`dgs.nombre_en_pf`, sin copiar la regla). La revisión de la red es la huella de la ejecución de la fuente y de sus manifiestos de
  geografía: un resultado de otra revisión no se pinta.
- **Variaciones** (`variacion_plano.py`): un diario de ediciones con versión, guardado en `<espacio>/variaciones_plano/` con la
  escritura atómica (P6). La fuente, el DGS y la geografía nunca se escriben. Toda regla eléctrica vive en el servidor
  (`web/plano_api.py`, 111:RF-15): dos tramos solo se unen por un nodo o un equipo comunes, y un ajuste a un nodo cercano es una
  propuesta que se confirma.
- **Estudio** (`resultados_plano.py`): DIgSILENT si hay licencia y el proyecto está vinculado a la red que se ve; si no, el motor
  abierto sobre una copia derivada del modelo. El resultado dice siempre qué motor lo calculó (111:RF-17, RF-18). Un incumplimiento
  lleva texto, icono, valor y umbral, no solo color.
- **Página** (`pagina_plano.py`): Leaflet en lienzo, con capas encendibles y todos los vértices de la fuente. Va aislada como toda
  página generada (086:RF-21) y habla con la pestaña solo por `postMessage`, con un esquema cerrado. Sin la salida «teselas» no hay
  fondo, y se dice.
- **Unifilar con React Flow y ELK** (111:RF-35 a RF-39; en la rama `feat/unifilar-react-flow-0712`, en el índice y sin
  commit). Usuario (2026-12-07): «implementa los unifilares con React Flow y ELK», tras la investigación de bibliotecas
  abiertas para reemplazar los grids de DIgSILENT (111:RF-35). El unifilar de RF-23 se
  dibuja con React Flow (`@xyflow/react` 13, MIT) y la disposición por capas de ELK (`elkjs` 0.12, EPL-2.0, `layered`, de la
  cabecera hacia la derecha y con rutas ortogonales), calculada en un trabajador para no bloquear la página
  (`frontend/src/features/plano/UnifilarFlujo.tsx`, `logicaUnifilarFlujo.ts`, `disposicionElk.ts`, `elkTrabajador.ts`). Cada
  barra es un nodo, cada tramo una arista, cada maniobra un nodo de dos puertos sobre su tramo y cada SED cuelga de su barra.
  Es un esquema: no cambia geometrías ni impedancias, y comparte la selección con el plano, la tabla y el inspector.
- **Fases en el unifilar** (RF-36). Cada tramo lleva las fases de la fuente: trifásico, bifásico o monofásico con su trazo y
  sus letras, y la leyenda lo explica. Un tramo sin fases conocidas se dice; no se supone trifásico.
- **Valores por fase** (RF-37). Con el flujo por fases del motor abierto (082:RF-22), `adaptadores/oraculo.resultados_por_elemento`
  da `u_pu_fases` y `carga_pct_fases`, y `adaptadores/resultados_plano.capas` pone en cada elemento su `por_fase` con la banda
  que decide el servidor (`api_contract.ValorFaseRespuesta`). El valor del elemento sigue siendo el de su fase peor; con el
  flujo equilibrado se dice y se muestra un solo valor.
- **Vista simple de respaldo** (RF-38). Si ELK falla o la vista pasa de `LIMITE_NODOS_FLUJO` elementos (barras, maniobras y
  SED), se muestra la vista simple de antes y se dice por qué; el operador puede pasar de una a otra.
- **Licencias** (RF-39): las dos bibliotecas, con su versión fijada y su licencia en el inventario; ninguna dependencia de
  pago. Faltan la 111 T37 en un navegador real (el código y sus pruebas están hechos) y la T38: el unifilar por fases de una
  red real tras su estudio con el motor abierto.

## Benchmarks anonimizados (112)

`benchmarks/` genera en local conjuntos de referencia que no revelan a la empresa: seudónimos, un trazado sintético por el grafo,
longitudes perturbadas y solo las columnas de una lista cerrada. `generar_benchmark` es la única vía de emisión: reproduce el
estudio, pasa el control de reidentificación con el manifiesto escrito y solo entonces publica con `os.replace`. La semilla de los
seudónimos se queda en el equipo.

## Paquetes sin sección propia

- `dominio/`: reglas y valores puros del dominio eléctrico, sin lectura ni escritura (002).
- `evaluacion_harness/`: la evaluación integral local; importarlo no carga modelos ni motores.
- `recursos/`: lo que viaja con el paquete sin ser código, como el Leaflet propio de las páginas generadas y las notas de
  versión.

## Calidad: qué lo comprueba

| Comprobación | Dónde | Qué evita |
| --- | --- | --- |
| Inventario | `tests/test_inventario.py` (009) | Un fichero sin índice, una herramienta sin `--help`, una función sin uso, un RF sin prueba |
| Trazabilidad de specs | `tools/estado_specs.py` (033) | `specs/README.md` y la tabla de `CLAUDE.md` distintos del estado real |
| Capas | `tools/arquitectura.py`, `tests/test_capas.py` (065) | Violaciones nuevas y deuda que crece |
| Contrato de la API | `tests/test_contrato_api.py` (065) | Front y API divergentes |
| Compilación del front | `presentacion/web/runtime.integridad_del_front`, `tests/test_web_runtime_front.py` (065:RF-3) | Abrir una instancia nueva con una compilación a la que le falta un recurso local o que sale de `dist` |
| Regresiones | `docs/regresiones/`, `comprobacion_*.py` (081) | Que un fallo real se repita |
| Línea base del DGS | `tools/linea_base_dgs.py`, una por fuente | Una reorganización que cambie el DGS |
| Suite | `tools/suite_por_tandas.py`; solo vale con las variables `CSG_*` y ninguna omitida | Una suite que pasa sin probar lo real |
| Aceptación nativa | `tools/powerfactory_acceptance.py`, `tools/accept_*.py`, `tools/sistema_web.py` | Lo que solo se ve en DIgSILENT real |
| Candidato | `tools/verificar_candidato.py`, `tools/trazabilidad_candidato.py` | Entregar con evidencia de otra revisión |
| Puerta de calidad | `tools/puerta_calidad.py`, sus ganchos y GitHub Actions (102) | Un commit o una subida con la suite en rojo; una subida a `main` sin la suite fresca |

El validador de la compilación lee las referencias de cada `.js` con `runtime._referencias_js`. En la rama
`feat/unifilar-react-flow-0712` ya no toma por recurso el texto de un mensaje: un especificador entre comillas que empieza por
«+» o un espacio, o que lleva `${` o espacios, es un mensaje del código. El 2026-12-07 ELK traía «placed the edge from "+c+" to
…» y la compilación se rechazaba por un recurso `assets/+c+`; React Flow avisa de `import '@xyflow/${a}/dist/style.css'` en
otro mensaje. Ninguna ruta que emite Vite lleva una plantilla ni un espacio.

## Deudas y trabajo sin integrar

**Deudas conocidas**

1. El flujo desequilibrado no cuadra hasta conciliar las fases con `plini`: en SM298, 292 de 306 cargas no cuadran (+28 % en cabecera).
2. Solo especificados, sin código: PNL y optimización mixta (048) y protecciones nativas (049).
3. El intérprete de órdenes en uso no pasa sus puertas (085), y el dataset sigue sin sus 200 órdenes humanas.
4. `web/services.py` sigue siendo un solo fichero enorme: su partición y la migración de paquetes siguen pendientes (002).
5. El instalador no se ha compilado de verdad, y faltan las corridas de la 086 en máquina limpia.
6. Quedan excepciones de capas; las reexportaciones de `web/sources/` las retira 002:RF-21.
7. La nube y el correo se prueban con un proveedor simulado (`tests/nube_simulada.py`); con una cuenta real hace falta registrar
   antes el cliente OAuth en `config/nube.json`.
8. La puerta corre la suite en una sola sesión hasta que su T20 compare uno, dos y tres procesos y mida el pico de memoria.

**En ramas, sin integrar** (2026-12-07). Las cuatro contienen `2041b61e` (091:RF-39 a RF-41 y 101:RF-21), que tampoco está
en `main`. `feat/madrl-fases-0712` parte de `e1e6f8b4` de `feat/ia-control-0712` (su `masac_entorno.py` usa
`reglas_conversor`) y se integra después de ella. Este documento ya las describe en su sección, marcadas como «en rama»:

| Rama | Worktree | Qué trae | Qué le falta |
| --- | --- | --- | --- |
| `fix/cuadre-0712` | `wt_cuadre_0712` | 091:RF-42 a RF-44 (commits `91340b97` y `2ab6b88a`): el cuadre con la última calibración de cada alimentador, por zonas con una central, y los estudios con la última calibración del mismo año | Commit del filtro por año de RF-44 (en el índice); 091 T13 en DIgSILENT |
| `feat/ia-control-0712` | `wt_ia_0712` | `e1e6f8b4`: 114:RF-108 a RF-113 (el registro de reglas, con su código), RF-114 a RF-122 (la toma de control, solo como requisitos) y 050:RF-68; `fa30d25e`: RF-123 a RF-126 con `adaptadores/madrl_pide.py` | 114 T48 a T56 (la toma de control, RF-114 a RF-122: solo especificada, salvo la parte de la T48 en `feat/madrl-fases-0712`), T57 (el corpus, RF-123) y T61 (el entrenamiento en Colab con lo del PIDE) |
| `feat/unifilar-react-flow-0712` | `wt_unifilar_0712` | 111:RF-35 a RF-39: el unifilar con React Flow y ELK, sus fases y los valores por fase; el validador de 065:RF-3 | Commit (todo en el índice); 111 T37 en un navegador real y T38 con una red real |
| `feat/madrl-fases-0712` | `wt_fases_0712` | 114:RF-114 (sobre `e1e6f8b4`): `masac_entorno.MotorAbiertoFases` y el tramo de fases en la observación de MASAC, con su prueba; empezado, el flujo por fases en el entorno y la observación de MAPPO-GAT. El árbol sigue cambiando | Commit, después de `feat/ia-control-0712`; la prueba de la parte de MAPPO-GAT y su nota en la T48; la observación de Pisco con `CSG_RED_SISTEMA` (114 T48) |

Hay además otras ramas de la 114 (`feat/madrl-c2-arnes` a `feat/madrl-c10-converge` e `integracion/ia-0712`) que este
documento no describe. Las ramas anotadas el 2026-11-04 (`entrega/087-conjunto`, `entrega/042-nivel-rebase` y
`fix/088-q-desde-fp`) ya no existen: lo que traían se integró o se retiró, y su estado está en `specs/README.md`.

## Correcciones a versiones anteriores

Lo que este documento decía el 2026-11-02 y dejó de ser cierto. Se conserva literal porque las preguntas de la 076 y los conjuntos de la
077 citan estas frases: son contradicciones que anotaron, ya resueltas aquí, y sus filas siguen pendientes de revisar (090:RF-16).

| Decía | Hoy |
| --- | --- |
| `97 excepciones sobre` 210 módulos | Bajaron; la cifra vigente está en el catálogo |
| `**Tres carriles**` | Uno por módulo desde el 2026-12-04 (002:RF-40), y DIgSILENT como recurso; la lista, en «Web» |
| `powerfactory` (guiones de DIgSILENT, en serie) | Desde el 2026-12-04 no es un carril: los guiones van en el carril de su módulo y DIgSILENT es un recurso único, uno tras otro y diciendo a quién espera (002:RF-42) |
| `Estado a 2026-11-02: **aprobada, sin implementar**.`, del planeamiento | Conectado a la web, sin aceptación real |
| `**Multihorizonte con cuantiles** (046): **solo especificado**` | Tiene código y va por la tarea `pronostico` |
| `Sin reranker`, del RAG | `asistente/reranker.py` existe; actúa solo si su evaluación sellada lo adoptó |
| N-HiTS, TFT, PatchTST | Solo especificados en la versión anterior; hoy, en `digital_twin/adaptador_neuralforecast.py` |

## Motores abiertos, módulos regulatorios, carriles y pseudocódigo

Lo que el C4 dibuja desde el 2026-11-25 (090:RF-20 a RF-25), con el paso a paso de cada flujo en
[`architecture/pseudocodigo.md`](architecture/pseudocodigo.md). La página interactiva lo muestra bajo cada vista.

- **Motores abiertos de flujo** (083, 107): calculan sin licencia sobre la misma red y dicen qué motor dio el resultado. En la
  distribución, `digital_twin/motores_flujo.py` elige entre Z-bus, Anderson, Newton (KLU), power-grid-model y OpenDSS; con
  «auto», el Z-bus y, si no converge, Newton, y el que no está instalado cede al siguiente. pandapower calcula el preflight y el
  dimensionamiento del VAD sobre el `FeederModel`, y la red del área del PIT (`pit/red_pandapower.py`). Los usan la calibración
  (arranque del oráculo), el preflight, el plano sin licencia, el gemelo, el PIT y el VAD; `dominio/matriz_estudios.py` dice
  qué motor calcula cada estudio. DIgSILENT sigue siendo el que confirma lo que se entrega.
- **PIT** (107): la red del área desde su ámbito, el diagnóstico de cada año con la norma vigente, las alternativas y el
  expediente con la forma oficial. Corre en `planeamiento` con el motor abierto, o tomando el recurso DIgSILENT si hay licencia.
- **VAD** (108): la empresa modelo eficiente, sistema por sistema, en cuatro etapas; dimensiona con pandapower y calcula la red
  real y la óptima por separado.
- **VNR de la Guía 232-2017** (108): un módulo aparte del VAD y del adaptador de entrada VNR-GIS. Toma el modelo común del
  espacio, de la fuente que se cargó, lo zonifica por densidad, aplica el cambio de tecnología del Anexo 6, adapta la red y lo
  valoriza con el SICODI.
- **Carriles**: los de `presentacion/web/jobs.py`, uno por módulo, en la vista «Carriles» del C4; sus tipos de trabajo y
  los que toman DIgSILENT, generados de `CARRIL_DE_TIPO` en el catálogo (002:RF-45).

## Inteligencia: gemelo, oráculo, agentes MADRL, LLM y optimizadores (090:RF-27 a RF-29)

Lo que el C4 dibuja desde el 2026-12-04, tal como es hoy y no como se espera que sea. Las vistas «Inteligencia» y «Memoria y
aprendizaje» de la [página interactiva](architecture/arquitectura-interactiva-c4.html) y de `architecture/workspace.dsl`
llevan un elemento por cada familia de `ORDEN_MODELOS` y por cada agente MADRL, con su código y su estado real; su paso a
paso, en los bloques «aprendizaje» y «madrl» de [`architecture/pseudocodigo.md`](architecture/pseudocodigo.md).

- **Gemelo digital y oráculo.** La **PINN-GNN** (familia `pinn`, `digital_twin/oraculo.py`) aprende el flujo de los episodios y
  corrige al motor abierto, que queda siempre de respaldo. El **oráculo antes de calibrar** (083, `oraculo_calibracion.py`)
  da los factores de arranque de cada alimentador sin gastar flujos de DIgSILENT.
- **Pronóstico.** Hay tres, sin un modelo compartido: la **GRU** del ciclo (familia `gru`, 046), donde compiten GRU, N-HiTS,
  TFT y PatchTST en local con GPU sobre un libro de cabecera congelado (excluida de Colab a propósito); el **de 15 min**
  (089), que se entrena en la consola o en Colab, no guarda pesos ni va al registro y deja `competicion.json`; y la
  **proyección anual** (031), en CPU dentro del PIDE, sin registro.
- **Agentes MADRL** (`adaptadores/*_politica.py` con `FAMILIA`): **MAPPO-GAT** (`mappo_gat`, 074 y 114:RF-55) propone las
  obras de la escalera obra a obra y **MASAC** (`masac`, 114) las transferencias de 2 o 3 alimentadores. Los dos proponen en
  sombra y no actúan; el **director** (`coordinacion_agentes.py`) les da la proyección aceptada, el oráculo o el flujo físico
  y la explicación del asistente. Se entrenan solo en Colab o a mano: están fuera del ciclo y del registro (050 T12).
- **Registro común de reglas** (114:RF-108 a RF-113, 050:RF-68; en la rama `feat/ia-control-0712`). Usuario (2026-12-07): «el
  conversor aplicará las lecciones aprendidas, la mejora continua; esto mismo debe ser aplicado para el entrenamiento de
  MADRL». Hasta entonces cada regla vivía en su sitio y los agentes no conocían las de la recalibración, el bloque y el
  cuadre; su versión de las reglas era un texto fijo. `dominio/reglas_conversor.REGLAS` tiene ocho reglas, cada una con su id,
  el RF que la pide y su ámbito (modo, máscara, episodio o maniobra), y una huella que cambia con cualquiera de ellas: una
  política entrenada con otra huella no se usa (RF-113). La leen `tools/ajuste_cabecera_pf.py`, `adaptadores/madrl_obras.py`,
  `masac_entorno.py`, `masac_transferencias.py` y `coordinacion_agentes.py`. Con ella, la máscara solo deja «no hacer nada» en
  una recalibración o en un bloque con obras hechas (RF-109); un episodio que no cuadra, un «Con proyecto» sin diagnóstico o
  una obra física en una recalibración no entrenan a nadie y se cuentan aparte (RF-110, 050:RF-68); un fusible no es maniobra
  (RF-111), y lo que puso el operador no se ofrece a MAPPO-GAT (RF-112).
- **Lo que enseña el PIDE** (114:RF-123 a RF-126, `adaptadores/madrl_pide.py`; en la misma rama). Las obras de las carteras
  de PIDE del catálogo de antecedentes (116:RF-15) son demostraciones del coordinador por alimentador y año, con peso 1 la
  del aprobado vigente y 0,5 la de uno anterior; la alternativa descartada no enseña (`demostraciones_de_coordinador`).
  `reproduccion_de_cartera` mide precisión, exhaustividad y F1 frente a la cartera aprobada. Con los episodios de
  antecedentes de la empresa de referencia salieron 220 demostraciones (103 del vigente y 117 del anterior), 28 de la
  alternativa descartada y 7 sin familia, fuera (114 T58). El diagnóstico de cada caso usa como etiqueta el de
  `aplicacion/pide.diagnosticar`, con su exactitud por causa (RF-125), y las obras propuestas para «Con proyecto» se
  puntúan con `aplicacion/pide_economia.priorizar` (`recompensa_por_criterio_pide`, RF-126): 1 la elegida por la norma, su
  puntaje relativo otra que cumple y −1, con su motivo, la que no cumple o una ampliación con VAN privado negativo. El corpus
  de los cuatro sistemas y de las distribuidoras desde su VNR-GIS oficial (RF-123, T57) y el entrenamiento en Colab con todo
  ello (T61) faltan; la descarga de los paquetes oficiales por la web, cada distribuidora en su espacio (080), está en curso.
- **Evaluador por fases** (114:RF-114; la parte de MASAC en la rama `feat/madrl-fases-0712`, sin commit). `MotorAbierto`
  resuelve el flujo equilibrado y el agente solo veía una tensión por barra: un ramal monofásico cargado en una fase no se veía.
  `masac_entorno.MotorAbiertoFases` resuelve con `digital_twin/flujo_fases.resolver_red` (082:RF-21) y deja la tensión de
  cada fase de cada barra en `EstadoRed.tension_fases`. La observación del alimentador puede llevar un tramo de fases
  (`TAM_FASES`): la mínima de cada fase en su zona, el mayor desequilibrio, la carga de la fase más cargada de sus ramas
  (`carga_por_fase`; la rama sin carga por fases lleva la equilibrada) y si el flujo fue por fases. Sin motor por fases
  instalado, `resolver_red` cae al Z-bus equilibrado, lo dice y la marca queda en cero. power-grid-model y OpenDSS van
  aparte del `.venv` (`requirements-motores.txt`) y `digital_twin/motores_flujo.py` los añade a la ruta. En el mismo árbol,
  sin commit y todavía cambiando, está empezada la parte de MAPPO-GAT: el entorno puede medir con el flujo por fases
  (`madrl_obras.flujo_por_fases`, `evaluar_zonas(por_fases=)`, `EntornoObras(por_fases=)`: la tensión de la fase peor y la
  carga de la fase más cargada), y la política puede ver la tensión de cada fase de cada barra
  (`madrl_politica.observacion_grafo(fases=)`, `OBSERVACION_FASES`). Falta su prueba (`tests/test_masac_fases.py` solo
  cubre MASAC), su nota en la T48, que todavía dice «Falta la carga por fase, MAPPO-GAT», y la observación de Pisco con
  `CSG_RED_SISTEMA` (114 T48).
- **Arquitectura destino: el MADRL toma el control** (114:RF-114 a RF-122, especificados el 2026-12-07; salvo lo de arriba,
  sin código). Usuario: «el MADRL debe aprender a controlar, a ejecutar códigos, a ordenar al equipo de modelos». Se eligió,
  tras revisar fuentes, un director LLM sobre agentes jerárquicos heterogéneos con restricciones (HAPPO con lagrangiano y
  HASAC), un coordinador por SET o área de demanda y uno por sistema, el escudo del registro de reglas, arranque fuera de
  línea con las corridas reales y las demostraciones del PIDE, entrenamiento en línea sobre el motor abierto en Colab H100,
  sombra en el conversor y puertas antes de tomar el control. La IA decide y lo normado calcula. Lo que falta, por tarea:

  | RF | Qué | Estado |
  | --- | --- | --- |
  | RF-114 | Evaluador y observación por fases | En rama sin commit: MASAC con su prueba; MAPPO-GAT empezado (T48) |
  | RF-115 | Entorno con cualquier número de alimentadores, SET, sistemas y empresas; el paso es un año del PIDE | Planeado (T49) |
  | RF-116 | Recompensa vectorial con CAPEX y O&M del SICODI, pérdidas, ENS y violaciones; VP a 10 años y Pareto | Planeado (T50) |
  | RF-117 | Acciones de operación: cargar TXT, MDB o VNR-GIS, leer libros, convertir, calibrar y estudios, por el catálogo y el validador del asistente | Planeado (T51) |
  | RF-118 | Arnés: un hilo por entorno, registro de episodios, cancelación por fichero y retoma | Planeado (T52) |
  | RF-119 | N-1, cortocircuito IEC 60909 y confiabilidad del motor abierto como restricciones, no como acciones | Planeado (T53, con la 117) |
  | RF-120 | Los agentes proponen las carteras del PIDE, el PIT y el VAD; los módulos normados calculan; al VNR, solo avisos | Planeado (T54) |
  | RF-121 | El director LLM elige la tarea siguiente del catálogo y la explica, nunca las obras | Planeado (T55) |
  | RF-122 | Puertas para tomar el control: VP no peor que la escalera, 0 violaciones tras el escudo, ≥ 95 % de concordancia con DIgSILENT y generalización a un sistema no visto | Planeado (T56); hasta entonces, sombra |
- **LLM y asistente.** El **intérprete Transformer** (`transformer`) lleva cada orden a su tarea; el **clasificador**
  (`clasificador`) reconoce los informes; los **vectores** (`embeddings`) buscan con citas, aunque hoy la búsqueda usa
  nomic-embed-text de Ollama sin afinar; la **QLoRA** (`qlora`) destila al maestro en el LLM local de Ollama y necesita una
  GPU con memoria.
- **Optimizadores.** Los **evolutivos** (`evolutivos`: genético, NSGA-II y evolución diferencial) con el oráculo como
  evaluador, **Optuna** para sus hiperparámetros y la **PNL** (Pyomo + IPOPT) para afinar en continuo; DIgSILENT confirma.
- **Ciclo de aprendizaje.** Cada corrida deja su episodio en el búfer del gemelo (`_digital_twin`) y cada orden confirmada en
  el almacén del asistente (`_asistente`); la vigilancia los cuenta sin abrirlos y, con 10 episodios o 20 órdenes, encola el
  ciclo en el carril `aprendizaje`; el ciclo congela una instantánea, entrena cada familia, la pasa por sus puertas, la anota
  en el registro y solo lo promovido y reabierto entra en uso. Pendiente de integrar, en otra rama: que un ciclo que evalúa
  sin promover dé por usados sus datos (050:RF-55).
- **Colab** (113), hoy a mano: la web prepara el paquete anonimizado en Drive, el cuaderno se ejecuta a mano y «traer» deja el
  candidato sin activar; la orden de la puerta local se devuelve como texto y nada la ejecuta sola.
- **Memoria.** El almacén del asistente, el búfer de episodios, los episodios de los agentes y la medición de cabecera con los
  libros de demanda son almacenes del C4, cada uno con quien escribe en él y quien lee de él. Las bases de VNR-GIS, Access y
  SQLite solo alimentan la conversión: ningún modelo ni Colab las lee.
- **Carriles.** Cada carril de `LANES` llega en el C4 a los elementos que corren en él, con sus tipos de trabajo.

### Estado real

<!-- estado-inteligencia:inicio -->

Deducido el 2026-12-06 por `python tools/generar_c4.py --estado-desde <carpeta _asistente>` de _asistente/model_registry, _asistente/modelos/*/promovido.json, _digital_twin/modelos*/promovido.json, _asistente/aprendizaje/ciclos/20efafa3…/ciclo.json, las tareas abiertas de specs/; lo escribe `python tools/generar_c4.py --escribir` desde `docs/architecture/estado_inteligencia.json`.

| Elemento | Tipo | Estado real | En uso | Desde | Evidencia |
| --- | --- | --- | --- | --- | --- |
| `transformer` | familia | candidato rechazado por sus puertas | prov-8fd8a405a322c80c, uso provisional decidido por el usuario sin pasar las puertas (085:RF-26) | 2026-12-06 | _asistente/model_registry/transformer/latest.json: RECHAZADO (sinteticas, ejecución sola: acierto_tarea 0.961 bajo 0.98; maestro, ejecución sola: acierto_tarea 0.942 bajo 0.98; maestro, ejecución sola: plan_igual 0.939 bajo 0.95; acierta menos que el modelo en uso en el total: 0.786 < 0.829); tareas abiertas: 069 T7, 070 T11, 070 T28 |
| `clasificador` | familia | en uso (promovido en el registro) | reg-3f3a9dff3c560a71 (_asistente/modelos/informes/promovido.json) | 2026-11-24 | el último candidato no lo sustituye: _asistente/model_registry/clasificador/latest.json: RECHAZADO (reales: acierto_tipo 0.700 bajo 0.9; reales: acierto_subtipo 0.600 bajo 0.9); tareas abiertas: 043 T9 |
| `gru` | familia | aprobado sin puesta en uso | ninguno | 2026-11-08 | _asistente/model_registry/pronostico_cabecera/latest.json: PROMOVIDO; tareas abiertas: 089 T18 |
| `pinn` | familia | en uso (promovido en el registro) | 20261130-132743-0bf4 (_digital_twin/modelos/promovido.json) | 2026-12-06 | el último candidato no lo sustituye: _asistente/model_registry/pinn/latest.json: RECHAZADO (corriente imposible en 219 ramas de la prueba con error de tensión aparte: ElmCoup:Network Model.IntPrjfolder/Network Data.IntPrjfolder/CA101_CHN102.ElmNet/EQ_1080_837764.ElmCoup da 1.673 p.u. sobre un tope de 0.0001825 p.u. (2 veces la física o su nominal)) |
| `evolutivos` | familia | candidato rechazado por sus puertas | ninguno | 2026-11-08 | _asistente/model_registry/evolutivos/latest.json: RECHAZADO (evaluación de configuraciones sobre captura; faltan contraste nativo independiente y retención) |
| `embeddings` | familia | código y pruebas sin corrida real | ninguno | — | sin decisión en el registro ni en el último ciclo |
| `qlora` | familia | pendiente de Colab | ninguno | 2026-11-01 | _asistente/model_registry/qlora/latest.json: ERROR_ENTORNO (Memoria insuficiente: fisica=0.67 GiB, comprometible=1.9993019104003906; requiere 6.0 GiB fisicos o, en Windows, 0.5 GiB fisicos y 8.0 GiB comprometibles); tareas abiertas: 047 T4, 047 T7, 113 T7 [Colab], 113 T8, 113 T26 [Colab], 113 T28, 113 T29 [Colab], 113 T30, 113 T34, 113 T37, 113 T39 [Colab], 113 T51 [Colab], 113 T52 [Colab] |
| `mappo_gat` | agente | en sombra (propone y no actúa) | ninguno: propone en sombra, fuera del ciclo y del registro (050 T12) | — | sin candidato en _asistente/model_registry; tareas abiertas: 074 T11, 074 T12, 074 T8, 074 T14, 114 T2, 114 T5, 114 T6, 114 T7 [Colab], 114 T12, 114 T14, 114 T15, 114 T8, 114 T16, 114 T17, 114 T18, 114 T19, 114 T20, 114 T21 [Colab], 114 T27 [Colab], 114 T28, 114 T39, 114 T40, 114 T53, 114 T57, 114 T61 [Colab], 114 T63, 114 T64, 114 T65, 114 T66, 114 T67 |
| `masac` | agente | en sombra (propone y no actúa) | ninguno: propone en sombra, fuera del ciclo y del registro (050 T12) | — | sin candidato en _asistente/model_registry; tareas abiertas: 114 T2, 114 T5, 114 T6, 114 T7 [Colab], 114 T12, 114 T14, 114 T15, 114 T8, 114 T16, 114 T17, 114 T18, 114 T19, 114 T20, 114 T21 [Colab], 114 T27 [Colab], 114 T28, 114 T39, 114 T40, 114 T53, 114 T57, 114 T61 [Colab], 114 T63, 114 T64, 114 T65, 114 T66, 114 T67 |

<!-- estado-inteligencia:fin -->