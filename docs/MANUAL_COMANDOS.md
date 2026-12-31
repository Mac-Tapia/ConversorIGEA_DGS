# Manual de comandos — pruebas, conversión e importación en DIgSILENT

Anexo del [Manual de uso](MANUAL_DE_USO.md), que explica la arquitectura, los flujos de trabajo
y los procedimientos; aquí van las órdenes exactas y sus opciones.

Cada cosa que hace la interfaz gráfica se puede lanzar también desde la consola. Este
manual empareja las dos vías: **lo que pulsa en la interfaz web** y **el comando equivalente**,
para poder automatizar, diagnosticar una incidencia o trabajar en una máquina sin pantalla.

Todos los comandos se ejecutan desde la raíz del checkout del proyecto
en **PowerShell** o **CMD** de Windows. El entorno virtual es `.venv`.

> Convención de este manual: `>` es el símbolo del sistema; no lo escriba.

## Verificación reproducible y custodia (spec 065)

El lanzador conserva el código real del servidor y usa `npm ci`. `npm run build`
prepara y valida la interfaz fuera del checkout antes de publicar; un fallo conserva
la publicación anterior. En Windows la sustitución de directorios necesita dos renombres,
con recuperación por diario; no se promete que los lectores vean una transición atómica.

```powershell
.venv/Scripts/python.exe -B tools/arquitectura.py --json
.venv/Scripts/python.exe -B tools/generar_contrato_api.py --check
.venv/Scripts/python.exe -B tools/fijar_entorno.py --requirements requirements.txt
.venv/Scripts/python.exe -B tools/trazabilidad_candidato.py --output-dir <evidencia_externa> --comprobar
.venv/Scripts/python.exe -B tools/verificar_candidato.py --output-dir <evidencia_externa>
.venv/Scripts/python.exe -B tools/verificar_entrega_integral.py --output-dir <evidencia_externa> --edicion completa
```

`arquitectura.py` rechaza módulos sin clasificar, violaciones nuevas y excepciones
obsoletas; las 97 excepciones iniciales son deuda pendiente, no conformidad integral.
`generar_contrato_api.py` sin `--check` regenera el tipo con la dependencia npm local.
`fijar_entorno.py` imprime las versiones del cierre principal; `--salida` publica una
propuesta que debe revisarse. El lock comprobado es de versiones para CPython3.12/Windows;
no es un lock de hashes de wheels ni una auditoría de vulnerabilidades Python.

`verificar_entrega_integral.py` prepara las puertas de backend, frontend (pruebas,
tipos y build), auditorías y ML. `--ejecutar` las corre en serie con el intérprete de
`--python`; `--edicion nucleo` declara el alcance sin ML y `completa` lo exige.
Conserva stdout/stderr, rechaza skips/xfail, timeouts y resultados incompletos y deja
lo no ejecutado como tal. Hace falta tener instaladas las herramientas de prueba y
`pip-audit` en ese intérprete. Su pase técnico mantiene la aceptación eléctrica,
científica y operativa pendiente: no equivale a una publicación ni a una licencia
verificada. Los temporales y el informe quedan en la raíz externa indicada.

`verificar_candidato.py` prepara por defecto; `--ejecutar --suite-completa` exige las
nueve variables reales documentadas en CLAUDE.md y rechaza fallos y omisiones. Cada
ejecución tiene UUID propio, caché y temporales externos, hashes del candidato antes
y después y JUnit enlazado. `--hash-datos` verifica criptográficamente las fuentes
antes y después; sin él se conserva inventario de tamaño/fecha, que no es una huella.
Una regresión no sustituye instalación limpia, arranque, evaluación científica ni
aceptación eléctrica. Véase verificación integrada (retirado el 2026-11-24, en git: `git show 2fd22a65:docs/implementacion065/verificacion_integrada.md`).

```powershell
.venv/Scripts/python.exe -B tools/aceptar_dominio.py --help
.venv/Scripts/python.exe -B tools/reubicar_corpus_llm.py --help
.venv/Scripts/python.exe -B tools/copia_datos.py --help
```

`copia_datos.py` hace la copia de los datos con su manifiesto (`crear --destino`), comprueba cada huella
(`verificar --copia`), los restaura apartando lo que hubiera (`restaurar --copia`, con la web parada), dice la edad de la
última copia (`estado`; `CSG_COPIA_MAX_DIAS` fija el máximo, siete días si no) y fija la identidad de la instalación antes
de renombrar su carpeta (`identidad --fijar`). Los ficheros de fuera de los datos no se copian: el manifiesto los lista.
Cada fichero físico se guarda una vez aunque tenga varios nombres (enlaces duros) o el mismo contenido, y al restaurar
vuelven todos sus nombres. `calcular --destino` dice cuánto ocupará y cuánto hay libre sin copiar nada; `crear` lo dice
antes de empezar y no empieza si no cabe. `--programa <carpeta>` copia los datos de otra instalación (otro árbol).
Un destino que sincroniza, como Google Drive, se escribe fichero a fichero con reintentos. La web lo hace también
con «Hacer una copia ahora» en su aviso.

`aceptar_dominio.py` verifica identidad y evidencia del caso sin abrir PowerFactory.
`reubicar_corpus_llm.py` requiere origen, destino nuevo y ambas raíces explícitas;
por defecto simula y con `--ejecutar` publica custodia externa nueva. No altera el
corpus anterior, ejemplos ni particiones; valida los hashes y la ausencia de fuga.
No entrena ni promueve un modelo. La revisión por roles del asistente se inicia
desde su consola y conserva confirmaciones, permisos por plan y citas verificables.

Los espacios nuevos usan una raíz externa. Los espacios, modelos y episodios
heredados siguen accesibles en su ubicación hasta una migración explícita; no se
eliminan por antigüedad. `CSG_RUNTIME_HOME`, `CSG_CACHE_HOME` y `CSG_TEMP_HOME` deben
quedar fuera del checkout; `CSG_WEB_DATA`, `CSG_ASISTENTE_DATA` y `CSG_TWIN_DATA`
permiten separar los datos durables. No basta cambiar TEMP para mover staging:
la publicación requiere el volumen del destino y dueño verificable.

Desde el 2026-12-06 los datos van en una sola raíz por tipos (065:RF-27 a RF-33): `datasets/`, `bases_de_datos/`,
`rag/`, `modelos/`, `espacios/`, `registros/` y `tmp/`, fuera del código y fijada con `CSG_DATOS`. La disposición de
antes (`output/web` del checkout y `<runtime>/data/web`) se pasa una vez, con la web parada:

```powershell
.venv/Scripts/python.exe -B tools/migrar_datos_por_tipo.py --simular
.venv/Scripts/python.exe -B tools/migrar_datos_por_tipo.py --aplicar
```

`migrar_datos_por_tipo.py` solo renombra dentro del mismo disco: no copia, no borra y no sobrescribe. Lo que existe en
los dos lados se queda donde está y sale como conflicto en el informe (`registros/migracion_datos/`). Repetirla no
cambia nada. Sale con 2 si quedan conflictos y con 3 si los candidatos de `colab/traidos` no cuadran tras mover.

---

## 0. Preparar el entorno (una sola vez por máquina)

### El entorno es Python 3.12. Ni más, ni menos.

`powerfactory.pyd`, la API de PowerFactory 2024, es una extensión binaria compilada
contra **CPython 3.12**. No carga en 3.11 ni en 3.13, y cuando falla lo hace con
`DLL load failed while importing powerfactory`, un mensaje que no menciona la versión de
Python y manda a buscar un problema de DLL que no existe.

Por eso `pyproject.toml` declara `requires-python = ">=3.12,<3.13"`: **el tope superior
es parte de la restricción**, no una formalidad. Un `>=3.12` abierto deja instalar 3.14 y
rompe la integración con DIgSILENT, que es la razón de ser del proyecto.

```bat
> py -3.12 -m venv .venv
> .venv\Scripts\activate
> python -m pip install -r requirements.txt
```

Ese único fichero trae todo: conversor, web, VNR-GIS y las herramientas de prueba.

Comprobar que quedó bien instalado:

```bat
> .venv\Scripts\python.exe -c "import convertersmartgrid, pyproj; print(convertersmartgrid.__version__)"
2.1.0
```

Y, lo que de verdad importa, que el entorno puede hablar con DIgSILENT **en su propio
proceso**:

```bat
> .venv\Scripts\python.exe -c "import sys; sys.path.insert(0, r'C:\Program Files\DIgSILENT\PowerFactory 2024\Python\3.12'); import powerfactory; print('API disponible')"
API disponible
```

Si eso funciona, el conversor no necesita saltar a otro intérprete para cada llamada a
la API, y desaparece toda una familia de fallos.

Las pruebas de `tests/test_python_version.py` lo verifican y fallan si el entorno se
desvía: la versión del intérprete, el tope de `pyproject.toml`, el `.python-version`, y
que el `.venv` de la raíz —si existe— sea el correcto y no uno olvidado.

Si aparece `ModuleNotFoundError: pyproj`, faltan las dependencias de georreferenciación:
repita `pip install -r requirements.txt`, o convierta con `--no-geography`.

---

## 1. Abrir la interfaz gráfica

| En la interfaz | Comando |
| --- | --- |
| Doble clic en `run_gui.bat` | `> .venv\Scripts\convertersmartgrid.exe web` (o `convertersmartgrid-web`) |

`run_gui.bat` prefiere el `.venv`, instala las dependencias de producción si faltan,
recompila el front si su código es más reciente que la compilación y abre el navegador
en `http://127.0.0.1:8765/`. El comando directo no instala nada: asume el entorno ya
preparado. La interfaz de escritorio Tkinter (`convertersmartgrid.gui`) se retiró (spec 001, RF-16).

### Las órdenes del CLI

| Orden | Para qué | Sección |
| --- | --- | --- |
| `convertersmartgrid list` | Listar alimentadores e inventario de la entrada (TXT, `.mdb` o VNR-GIS). | 3 |
| `convertersmartgrid convert` | Convertir uno, varios (`--feeder` repetido) o todos (`--all`). | 4 |
| `convertersmartgrid web` | Arrancar la interfaz web y abrir el navegador. | 1 |
| `convertersmartgrid validar-perfil` | Comprobar el perfil de empresa: qué falta, qué función afecta y qué valores son imposibles. Solo lee; ver `docs/PERFIL_EMPRESA.md`. | 1 si hay un valor imposible |
| `convertersmartgrid doctor [--json]` | Qué le falta a esta instalación, qué función afecta y cómo arreglarlo. Solo lee, y no gasta licencia. | 1 si falta algo imprescindible |
| `convertersmartgrid soporte [--destino DIR]` | Reúne un `.zip` para soporte, con lista cerrada y registros anonimizados, sin datos del cliente. No lo envía. | 0 |
| `convertersmartgrid version` | La versión del programa y sus notas. | 0 |
| `vnr-etl` | Módulo VNR-GIS: descubrir, validar y exportar paquetes (ver «Anexo: VNR-GIS en producción»). | — |

`convertersmartgrid` equivale a `python -m convertersmartgrid.presentacion.cli`; los ejemplos usan una u otra forma.

---

## 2. Pruebas

Verifican que la instalación está sana antes de convertir nada en producción. **La
interfaz no tiene botón de pruebas**: esto es solo de consola.

### 2.1 Pruebas rápidas, sin datos de la distribuidora

```bat
> .venv\Scripts\python.exe -m pytest -q
```

Las pruebas que necesitan TXT reales se marcan `skipped`; el resto debe pasar. Es la
comprobación mínima tras instalar o actualizar.

### 2.2 Suite completa, con sus TXT

```bat
> set CSG_RED=D:\datos\RED_030826(1).txt
> set CSG_LOADS=D:\datos\CARGA_030826(1).txt
> set CSG_EQUIPMENT=D:\datos\BD_Equipo_V261124 (1)(1).txt
> .venv\Scripts\python.exe -m pytest -q
```

En PowerShell:

```powershell
> $env:CSG_RED='D:\datos\RED_030826(1).txt'
> $env:CSG_LOADS='D:\datos\CARGA_030826(1).txt'
> $env:CSG_EQUIPMENT='D:\datos\BD_Equipo_V261124 (1)(1).txt'
> .venv\Scripts\python.exe -m pytest -q
```

Nota: los nombres con paréntesis **deben ir entre comillas** si los escribe sueltos.
`D:\datos` es un ejemplo, aquí y en el resto del manual: la carpeta donde tenga sus TXT. El
proyecto no trae datos de ninguna distribuidora desde el 2026-11-02.
La variable `CSG_TXT_DIR` que menciona el README no resuelve estos nombres; use las
tres variables individuales.

### 2.3 Solo un grupo concreto

```bat
rem Presupuesto de rendimiento (evita que vuelva el coste cuadrático)
> .venv\Scripts\python.exe -m pytest tests\test_performance_budget.py -v

rem Unidades del CRS de origen (defecto de escala silenciosa)
> .venv\Scripts\python.exe -m pytest tests\test_source_crs_units.py -v

rem Atomicidad, cancelación y alimentadores solo-cabecera
> .venv\Scripts\python.exe -m pytest tests\test_batch_robustness.py -v

rem Vínculo de la interfaz con el motor
> .venv\Scripts\python.exe -m pytest tests\test_gui_wiring.py -v
```

### 2.4 Cómo leer el resultado

| Salida | Significado |
| --- | --- |
| `N passed` | Todo correcto |
| `N skipped` | Faltan los TXT o `pyproj`; no es un fallo |
| `N failed` | **No convierta en producción** hasta resolverlo |

---

## 3. Listar alimentadores e inventario

| En la interfaz | Comando |
| --- | --- |
| **Cargar / listar alimentadores** | `convertersmartgrid.presentacion.cli list` |

```bat
> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli list ^
    --red "D:\datos\RED_030826(1).txt" ^
    --loads "D:\datos\CARGA_030826(1).txt" ^
    --equipment "D:\datos\BD_Equipo_V261124 (1)(1).txt" ^
    --inventory-json output\inventario.json
```

Imprime el inventario del export (nodos, tramos, cargas, maniobras, alimentadores) y
escribe el JSON si indica `--inventory-json`.

**Código de salida:** `0` sin errores de integridad, `2` con errores. Útil para encadenar.

---

## 3.bis Las dos alternativas de entrada

El conversor acepta la red por **dos vías**. Son excluyentes: se elige una.

| | Alternativa 1 — TXT | Alternativa 2 — base Access |
| --- | --- | --- |
| Qué se indica | `--red` `--loads` `--equipment` | `--mdb` (+ `--equipment-mdb` si el catálogo está aparte) |
| Requisitos | Ninguno especial | Windows, driver «Microsoft Access Driver» de 64 bits, `pip install "convertersmartgrid[access]"` |
| Ventaja | Portable; no necesita CYMDIST ni licencia; funciona en Linux | Evita el paso manual de exportar; **conserva el conductor real** allí donde el export TXT escribe `DEFAULT`; permite elegir el año del escenario de carga |
| Escenario de carga | El que trajera el export | `--load-year 2026`; por defecto el más reciente, igual que el TXT |

En un export real de 96 alimentadores, el TXT trae `DEFAULT` en el **59 %** de los tramos
mientras la base conserva el código real en todos menos el 5,4 %: **20.694 tramos
recuperan su conductor** leyendo la base en lugar del TXT.

### Leer desde la base

```bat
> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli list --mdb "D:\Ruta\BaseDatos.mdb"

> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli convert ^
    --mdb "D:\Ruta\BaseDatos.mdb" ^
    --all --source-crs EPSG:32718 --out-dir output\produccion
```

Si el catálogo de equipos vive en otra base —ocurre: hay bases de red con
`CYMEQOVERHEADLINE` vacía— indíquelo, o el motor lo dirá:

```bat
> ... --mdb "D:\Ruta\202603.mdb" --equipment-mdb "D:\Ruta\BaseDatos.mdb"
```

### El estudio o proyecto, opcional

Un `.zxst` de CYMDIST no contiene la red, pero sí **qué alimentadores forman parte del
estudio**. Con `--study` se convierte exactamente ese conjunto:

```bat
> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli convert ^
    --mdb "D:\Ruta\BaseDatos.mdb" ^
    --study "D:\Ruta\estudios\base2026.zxst" ^
    --all --source-crs EPSG:32718 --out-dir output\produccion
```

Imprime `Estudio «base2026»: 96 alimentadores.` y limita la lectura a esas redes.
Funciona también con la entrada por TXT, donde actúa como filtro de selección.

### En la interfaz

El panel **1 · Entrada de datos** tiene tres pestañas: *TXT*,
*Base Access (.mdb)* y *VNR-GIS*. Al cambiar, el panel de casillas se sustituye. Con la
base Access solo la base de red es obligatoria; la base de equipos y el estudio son
opcionales.

---

## 4. Conversión a DGS

| En la interfaz | Comando |
| --- | --- |
| **Convertir a DGS** (uno) | `convert --feeder NOMBRE` |
| **Convertir a DGS** (varios) | `convert --feeder A --feeder B` |
| Casilla **Convertir todos** | `convert --all` |

### 4.1 Un alimentador

```bat
> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli convert ^
    --red "D:\datos\RED_030826(1).txt" ^
    --loads "D:\datos\CARGA_030826(1).txt" ^
    --equipment "D:\datos\BD_Equipo_V261124 (1)(1).txt" ^
    --feeder IN191 ^
    --source-crs EPSG:32718 ^
    --out-dir output\produccion
```

### 4.2 Todos

```bat
> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli convert ^
    --red "D:\datos\RED_030826(1).txt" ^
    --loads "D:\datos\CARGA_030826(1).txt" ^
    --equipment "D:\datos\BD_Equipo_V261124 (1)(1).txt" ^
    --all ^
    --source-crs EPSG:32718 ^
    --out-dir output\produccion
```

### 4.3 Opciones, y su casilla equivalente

| Casilla en la interfaz | Opción | Qué hace |
| --- | --- | --- |
| Georreferenciación (GPS + diagrama) | *(activa por defecto)* / `--no-geography` | GPS en terminales, diagrama `IntGrf` y sidecar `_geography.json` |
| Modo estricto | *(activo por defecto)* / `--non-strict` | En estricto, una topología rota bloquea el alimentador |
| Excel multi-hoja | `--export-xlsx` | Requiere `pip install "convertersmartgrid[xlsx]"` |
| TSV por tabla | `--export-tsv` | Una carpeta `{alimentador}_dgs_tables/` |
| Vista previa | `--preview` | Mapa HTML + GeoJSON. Exige georreferenciación |
| CRS origen | `--source-crs EPSG:XXXXX` | El de **su** export. Sin él, el del perfil de empresa; sin perfil, se pide |
| Perfil de empresa | `--perfil NOMBRE` | Uno de `config/perfiles/` (CRS, SED de medición, escala). Sin él, `config/perfil_empresa.json` |
| Aliases de tipos | `--aliases ruta.json` | Equivalencias de códigos de conductor |

### 4.4 El CRS de origen: el punto que más caro sale equivocar

El conversor no supone ningún CRS (spec 002): lo toma de `--source-crs`, si no del perfil
de empresa (`crs_origen` en `config/perfil_empresa.json`, o el de `--perfil NOMBRE`), y si
ninguno lo da se niega a georreferenciar y dice cómo elegirlo. Para Empresa A, el
caso de prueba, basta con `config/perfil_empresa.json` = `{"perfil": "electro_dunas"}`.

`--source-crs` debe ser un sistema **proyectado en metros** (un UTM regional, por
ejemplo). Las longitudes eléctricas se miden sobre `CoordX/CoordY` y se escriben como
metros: un CRS en grados (`EPSG:4326`) daría longitudes ~100.000 veces menores y un
modelo eléctricamente falso.

El motor lo rechaza antes de escribir nada:

```
Error de conversión: CRS de origen 'EPSG:4326' usa unidades 'degree', no metros. …
```

Si no necesita GPS ni diagrama, convierta con `--no-geography` y el CRS deja de importar.

### 4.5 Qué se genera

Por cada alimentador, en `--out-dir`:

| Fichero | Contenido |
| --- | --- |
| `{alimentador}.dgs` | El modelo para PowerFactory |
| `{alimentador}_validation.json` / `.txt` | Informe de validación estricta |
| `{alimentador}_geography.json` | Coordenadas WGS84 (con georreferenciación) |
| `{alimentador}_geography_validation.txt` | Cobertura GPS |
| `batch_manifest.json` | Resumen del lote: qué se convirtió y con qué opciones |
| `dataset_inventory.json` | Inventario del export |

**Código de salida:** `0` si no falló ningún alimentador, `2` si falló alguno.

### 4.6 Garantías de integridad

- **Nada se publica a medias.** Cada alimentador se escribe en una carpeta temporal
  `.csg-stage-…` y solo se mueve a su sitio cuando está completo y validado. Un corte
  de luz o un cierre no pueden dejar un `.dgs` truncado que parezca válido.
- **Si un alimentador falla, no deja fichero** y el resultado bueno anterior se conserva.
- **El manifiesto se escribe siempre**, incluso si el lote se interrumpe.
- Si dos `NetworkID` distintos comparten nombre corto, solo los que chocan reciben un
  sufijo (`NA999__a1b2c3d4`); los demás conservan su nombre. El manifiesto lo registra
  en `disambiguated_output_names`.

### 4.7 Cancelar

En la interfaz: botón **Cancelar**, habilitado mientras convierte. No empieza ningún
alimentador más; el que está en marcha (o los que están en marcha, con `--workers`)
termina y se conserva junto con lo ya convertido. Ningún DGS queda a medias.

En consola: `Ctrl+C`. El manifiesto se escribe igualmente con lo procesado hasta ese
momento.

---

## 4.bis Caso de aceptación por alimentador: PA297

Ejemplo completo con un alimentador concreto por las **dos vías**, útil como
comprobación rápida tras instalar o actualizar.

```bat
rem Alternativa 1 — TXT
> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli convert ^
    --red "D:\datos\RED_030826(1).txt" ^
    --loads "D:\datos\CARGA_030826(1).txt" ^
    --equipment "D:\datos\BD_Equipo_V261124 (1)(1).txt" ^
    --feeder PA297 --source-crs EPSG:32718 --out-dir output\pa297_txt

rem Alternativa 2 — base Access
> .venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli convert ^
    --mdb "<DATOS>\BaseDatos.mdb" ^
    --feeder PA297 --source-crs EPSG:32718 --out-dir output\pa297_mdb
```

Resultado esperado por ambas vías (`NET_2030_179_PA297`, 22,9 kV):

| | Valor |
| --- | --- |
| Tramos → `ElmLne` | 1.324 |
| Cargas → `ElmLod` | 253 |
| Barras → `ElmTerm` | 1.830 |
| Maniobras → `StaSwitch` | 525 |
| SED → `ElmSubstat` / `ElmTr2` | 253 / 253 |
| Cubículos → `StaCubic` | 3.914 |
| Gráficos → `IntGrf` | 2.396 |
| Cobertura GPS | 100 % nodos y líneas |
| `errors_total` | 0 |

**Las dos vías dan la misma estructura pero no el mismo fichero**, y es correcto: de
los 1.324 tramos, el TXT trae `DEFAULT` en **784 (59,2 %)** mientras la base solo en
**79 (6,0 %)**. Leyendo la base, **705 tramos recuperan su conductor real** y con él sus
R/X/ampacidad verdaderos. Las fases coinciden exactamente (1.316 ABC + 8 AB).

Las pruebas automáticas de este caso están en `tests/test_feeder_pa297.py` (21 pruebas,
parametrizadas sobre las dos alternativas).

---

## 5. Importación en DIgSILENT PowerFactory

| En la interfaz | Comando |
| --- | --- |
| **Cargar DGS en DIgSILENT + flujo** | `tools\powerfactory_acceptance.py` |

### 5.1 Requisitos

- PowerFactory **instalado y licenciado** en la máquina.
- La API Python de PowerFactory accesible. Desde la spec 103 no hay ruta por defecto: el conversor
  busca las PowerFactory 2021 o posteriores de `Program Files` en cada unidad y las que registra
  Windows, y usa la más nueva cuya API pueda cargar un intérprete disponible (el del programa, los
  Python 3.9 a 3.11 que trae el instalador, `CSG_PF_INTERPRETER` o los de la máquina). La web deja
  elegir otra y la recuerda; `csg.cmd doctor` dice cuál usa. Para fijar una carpeta a mano, que manda
  sobre la elección de la web:

```bat
> set PF_PYTHON=C:\Ruta\A\DIgSILENT\PowerFactory <año>\Python\3.x
> set PYTHONPATH=%PF_PYTHON%;%PYTHONPATH%
```

- Es preferible tener PowerFactory **abierto** antes de lanzar el comando.

### 5.2 El comando que ejecuta la interfaz

Es exactamente éste, un alimentador por llamada:

```bat
> .venv\Scripts\python.exe tools\powerfactory_acceptance.py ^
    --import-dgs output\produccion\IN191.dgs ^
    --manifest output\produccion\IN191_geography.json ^
    --ensure-scenario ^
    --run-load-flow ^
    --fix-until-converge ^
    --run-studies ^
    --output-json output\produccion\IN191_powerfactory_acceptance.json ^
    --output-txt output\produccion\IN191_powerfactory_acceptance.txt
```

Qué hace cada opción:

| Opción | Efecto |
| --- | --- |
| `--import-dgs` | Importa el `.dgs` en PowerFactory (ComImport) |
| `--manifest` | Sidecar de geografía, para verificar GPS y diagrama |
| `--ensure-scenario` | Crea y activa un escenario de operación |
| `--run-load-flow` | Ejecuta el flujo de potencia (ComLdf) y exige convergencia |
| `--fix-until-converge` | Aplica correcciones si no converge a la primera |
| `--run-studies` | Suite de estudios (incluye cortocircuito ComShc si la licencia lo permite) |
| `--require-diagram` | Exige `ElmNet.pDiagram` + `IntGrf` |
| `--output-json` / `--output-txt` | Informes de aceptación |

#### Verificar el «Caso base» de un proyecto existente (spec 015)

Cuando el proyecto ya fue importado y contiene correcciones manuales que deben
conservarse, use su ruta exacta con `--existing-project`. Esta opción es mutuamente
exclusiva con `--import-dgs`; `--source-dgs` y el sidecar demuestran la procedencia sin
volver a ejecutar `ComImport`. Exige `--manifest`, la geografía del archivo original: sin
ella no se puede verificar el «Caso base» (015:RF-1). No admite `--run-load-flow`,
`--fix-until-converge` ni `--run-studies`: la convergencia se prueba al importar el DGS,
y antes con el oráculo y las cargas del archivo (015:RF-8, RF-39, RF-41).

```bat
> .venv\Scripts\python.exe tools\powerfactory_acceptance.py ^
    --existing-project "20261013-121930_CSG_CA191" ^
    --pf-carpeta "sistemaeletricoELD" ^
    --source-dgs output\produccion\CA191.dgs ^
    --manifest output\produccion\CA191_geography.json ^
    --feeder-metadata output\produccion\CA191_feeder_metadata.json ^
    --source-run-id RUN_ID --source-mode mdb --source-fingerprint SHA256 ^
    --require-diagram
```

Si el proyecto tiene el caso «Caso base» de la spec 011, se verifica ese. El informe trae
`caso_base` con el resultado de cada comprobación: GPS de barras y trazado de líneas
frente al archivo original, conectividad, diagrama y capacidades. Bloquean todas;
una capacidad distinta de la del archivo solo se avisa, y el grupo de conexión y la
tensión de baja de los transformadores se corrigen con el valor del archivo antes del
flujo, copiando el tipo si lo comparten transformadores que estaban bien. Lo mismo hace
el botón «Verificar el Caso base» del paso 1.1 de la pestaña de cargas.

La aceptación relee también los `ElmShnt` presentes únicamente en el proyecto. Si no
hay capacidad de origen, aplica el catálogo 10 kV/300 kVAr o 22,9 kV/450 kVAr, informa
nodo y cubículo, y mantiene cualquier diferencia como aviso no bloqueante.

### 5.3 Atajo con el `.bat`

```bat
> tools\run_powerfactory_gate.bat output\produccion\IN191.dgs output\produccion\IN191_geography.json
```

Configura `PF_PYTHON`/`PYTHONPATH` solo y ejecuta la puerta con
`--require-diagram --run-load-flow --fix-until-converge --ensure-scenario`
(sin `--run-studies`).

### 5.4 Códigos de salida

| Código | Significado | Qué hacer |
| --- | --- | --- |
| `0` | Importado y aceptado | — |
| `3` | **API de PowerFactory no disponible** | Cierre DIgSILENT si está abierto a mano, o revise `PF_PYTHON` / `PYTHONPATH` |
| otro | Fallo de importación, convergencia o estudios | Lea el `_powerfactory_acceptance.txt` |

### 5.5 Advertencia sobre `--fix-until-converge`

Si un caso no converge, esta opción **modifica el caso** (por ejemplo, poniendo cargas
fuera de servicio o escalándolas) hasta lograr convergencia. Eso demuestra que el
modelo es importable y operable, **no** que el caso original converja. Para una
aceptación defendible, ejecute primero sin esa opción y registre por separado:

```bat
rem 1) El caso original, tal cual
> .venv\Scripts\python.exe tools\powerfactory_acceptance.py ^
    --import-dgs output\produccion\IN191.dgs --ensure-scenario --run-load-flow ^
    --output-json output\produccion\IN191_original.json

rem 2) Solo si el anterior falla, con correcciones, y como resultado aparte
> .venv\Scripts\python.exe tools\powerfactory_acceptance.py ^
    --import-dgs output\produccion\IN191.dgs --ensure-scenario --run-load-flow ^
    --fix-until-converge --output-json output\produccion\IN191_corregido.json
```

---

### 5.6 Importar y diagnosticar un `.pfd` (spec 004)

`tools/pfd_diagnostico.py` importa un fichero `.pfd` (un PIT, un PIDE u otro estudio) en un proyecto nuevo de la
carpeta de proyectos del conversor y dice, en solo lectura y sin calcular, cómo está hecho:

- las redes con sus alimentadores;
- cada caso de estudio con su escenario, sus variaciones activas y su hora de estudio, y cuál estaba activo;
- cada escenario de operación con los casos que lo usan;
- cada variación con sus etapas, su fecha, lo que cada etapa da de alta, de baja o cambia, y en qué caso se estudia;
- las cargas de cada caso (P, Q, escala, característica y alimentador), con sus totales y sus diferencias;
- el recuento de elementos de red y de tipos por clase, con el aviso de una exportación reducida.

Cada `.pfd` se reconoce por su huella (sha256), no por su nombre. Con la misma huella se reutiliza el proyecto ya
importado, y se avisa si cambió en DIgSILENT después. Con el mismo nombre y otra huella es una versión nueva: va a un
proyecto nuevo y dice qué cambió frente a la anterior, cuyo proyecto se renombra con
`_anterior_<sha10>_<AAAAMMDD-HHMMSS>` y se conserva (nunca se borra). `--reimportar` crea siempre otro proyecto.

Los avisos iguales salen una vez con sus veces («(×3)»), y el empate de etapas de varios casos con el mismo nombre
sale una vez con la carpeta de cada caso; el JSON conserva la lista entera. Desde la web, «Importar un .pfd» del
paso 1 de «Cargas en DIgSILENT» hace lo mismo en la carpeta de la empresa del espacio.

```
> python tools\pfd_diagnostico.py --pfd ESTUDIO.pfd --output-json diagnostico.json [--informe diagnostico.txt] [--carpeta NOMBRE] [--reimportar]
```

Se ejecuta con el Python que exige la API de PowerFactory. Al terminar quedan activos el proyecto y el caso que lo
estaban antes. El JSON y el informe se reescriben tras cada sección, también si algo falla.

Códigos de salida: 0 bien (puede haber avisos); 1 error al leer el proyecto o al restaurar el activo; 2 uso (el
fichero no existe, no es `.pfd` o la carpeta no vale); 3 la API de PowerFactory no está disponible; 4 la importación
falló.

## 6. Cadena completa en un solo guion

Pruebas → conversión → importación, parando en el primer fallo. Guarde como
`ejecutar_todo.bat` en la raíz del proyecto:

```bat
@echo off
setlocal
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
set "RED=D:\datos\RED_030826(1).txt"
set "CARGA=D:\datos\CARGA_030826(1).txt"
set "EQUIPO=D:\datos\BD_Equipo_V261124 (1)(1).txt"
set "SALIDA=output\produccion"
set "CRS=EPSG:32718"
set "ALIM=IN191"

echo === 1/3 Pruebas ===
set "CSG_RED=%RED%"
set "CSG_LOADS=%CARGA%"
set "CSG_EQUIPMENT=%EQUIPO%"
"%PY%" -m pytest -q || (echo Pruebas fallidas: se detiene. & exit /b 1)

echo === 2/3 Conversion ===
"%PY%" -m convertersmartgrid.presentacion.cli convert --red "%RED%" --loads "%CARGA%" --equipment "%EQUIPO%" ^
    --feeder %ALIM% --source-crs %CRS% --out-dir "%SALIDA%" || (echo Conversion fallida. & exit /b 2)

echo === 3/3 Importacion en DIgSILENT ===
if not defined PF_PYTHON set "PF_PYTHON=C:\Program Files\DIgSILENT\PowerFactory 2024\Python\3.12"
if exist "%PF_PYTHON%\powerfactory.pyd" set "PYTHONPATH=%PF_PYTHON%;%PYTHONPATH%"
"%PY%" tools\powerfactory_acceptance.py ^
    --import-dgs "%SALIDA%\%ALIM%.dgs" ^
    --manifest "%SALIDA%\%ALIM%_geography.json" ^
    --ensure-scenario --run-load-flow --fix-until-converge --run-studies ^
    --output-json "%SALIDA%\%ALIM%_powerfactory_acceptance.json" ^
    --output-txt "%SALIDA%\%ALIM%_powerfactory_acceptance.txt"
set ERR=%ERRORLEVEL%

if %ERR%==0 (echo LISTO: %ALIM% convertido e importado.) else (echo Importacion fallida, codigo %ERR%.)
endlocal & exit /b %ERR%
```

Para procesar todos los alimentadores, cambie `--feeder %ALIM%` por `--all` en el paso 2
y recorra los `.dgs` generados en el paso 3:

```bat
for %%F in ("%SALIDA%\*.dgs") do (
  "%PY%" tools\powerfactory_acceptance.py --import-dgs "%%F" --ensure-scenario ^
      --run-load-flow --fix-until-converge --run-studies
)
```

---

## 7. Problemas frecuentes

| Síntoma | Causa | Solución |
| --- | --- | --- |
| `ModuleNotFoundError: convertersmartgrid` | Entorno sin instalar | `pip install -r requirements.txt` desde la raíz |
| `ModuleNotFoundError: pyproj` | Falta la dependencia de GPS | `pip install -r requirements.txt`, o use `--no-geography` |
| `CRS de origen … no metros` | CRS en grados o pies | Indique el UTM de su export (§4.4) |
| `Archivos de entrada no encontrados` | Ruta mal escrita | Comillas si el nombre lleva espacios o paréntesis |
| Código `3` en la importación | API de PowerFactory no visible | Abra PF; configure `PF_PYTHON` (§5.1) |
| Nombres con sufijo `__a1b2c3d4` | Dos `NetworkID` con el mismo nombre corto | Es correcto: evita que un alimentador pise al otro (§4.6) |
| Carpetas `.csg-stage-…` sobrantes | El proceso murió a la fuerza | Se pueden borrar; ningún resultado publicado se pierde |
| `topology: source_only` en el manifiesto | Cabecera sin tramos MT en el export | El DGS solo tiene la barra de cabecera. **No lo use para flujo ni estudios** |

---

## 7.bis Catálogo de parámetros eléctricos (carpeta `input/`)

El catálogo de equipos que viene en el TXT es lo único que fija la impedancia de cada
tramo, y nadie lo contrasta con la ficha del conductor que de verdad está colgado.
Cuando una fila está mal, el error se propaga en silencio a todos los tramos de ese
tipo, en todos los alimentadores.

### Generarlo

Desde la interfaz: **«Parámetros → Generar catálogo y auditar»**. Sin selección analiza
todos los alimentadores; con alimentadores marcados, solo esos.

Desde la línea de órdenes:

```bat
.venv\Scripts\python.exe tools\build_input_catalog.py --red R.txt --cargas C.txt --equipos E.txt
.venv\Scripts\python.exe tools\build_input_catalog.py --mdb BaseDatos.mdb
```

Sale `input\catalogo_parametros.xlsx` con siete hojas:

| Hoja | Qué lleva |
|---|---|
| `conductores_aereos` | Cada tipo aéreo en uso: R, X, B, ampacidad del modelo frente a los de ficha, con tramos y km |
| `cables_subterraneos` | Lo mismo para los cables |
| `transformadores_sed` | Una fila por potencia de SED: uk, Pk, Po, io, tomas, y los máximos reglamentarios |
| `condensadores` | Formato para bancos de condensadores (vacía si la red no tiene) |
| `reguladores` | Formato para reguladores de tensión |
| `parametros_por_elemento` | **Qué ficha hay que pedir para cada dato y qué estudio se estropea sin ella** |
| `hallazgos` | Las diferencias encontradas, con su cuenta hecha y su fuente |

### El flujo de corrección

```
TXT / MDB  ──►  modelo  ──►  [catálogo de fichas]  ──►  modelo corregido  ──►  DGS
                  │                                          │
          identidad intacta                        características al día
```

**Lo que se conserva, siempre**: el código del tipo, el material y la sección. Si el
export dice que el tramo va con `AA12003D` —un AAAC de 120 mm²—, sigue yendo con
`AA12003D`. Igual con `NK12003D`, cable de cobre de 120 mm². Eso es el inventario de lo
que está instalado y la herramienta no opina sobre él.

**Lo que se actualiza**: resistencia, reactancia, susceptancia y ampacidad, cuando la
ficha del fabricante para esa misma designación dice otra cosa.

**Por qué en ese sentido**: cuando `AA01003D` declara 10 mm² pero lleva la resistencia
de un conductor de 31 mm², o la sección está mal o el número está mal. La designación
viene del inventario de activos; la impedancia es un campo calculado del catálogo de
CYMDIST, que es justo donde aparecen las filas copiadas. Se conserva la designación y
se corrige el número.

### Completarlo y aplicarlo

1. Ponga el valor de la ficha de su proveedor en la columna `*_ficha_*` que toque
   (`R1_ficha_ohm_km`, `X1_ficha_ohm_km`, `B1_ficha_uS_km`, `ampacidad_ficha_A`…).
2. Escriba `ficha` en la columna `estado` de esa fila.
3. Aplíquelo, por cualquiera de estas tres vías:

```bat
rem Ver qué cambiaría, sin escribir nada
.venv\Scripts\python.exe tools\apply_catalog_to_model.py --red R.txt --cargas C.txt --equipos E.txt

rem Convertir a DGS con las características corregidas
.venv\Scripts\python.exe tools\apply_catalog_to_model.py --red R.txt --cargas C.txt --equipos E.txt ^
    --out-dir output\corregido --escribir-dgs --informe-json output\cambios.json

rem O directamente en la conversión normal
.venv\Scripts\python.exe -m convertersmartgrid.presentacion.cli convert --red R.txt --loads C.txt --equipment E.txt ^
    --all --catalogo --source-crs EPSG:32718 --out-dir output\prod
```

Desde la interfaz: **«Aplicar catálogo corregido»**, con UN alimentador seleccionado.

El manifiesto del lote registra en `catalog_applied` y `catalog_changes` qué se corrigió
en cada alimentador: un DGS con impedancias distintas a las del TXT tiene que decir de
dónde salieron.

### Dos salvaguardas que conviene conocer

**Una fila `por_confirmar` no corrige nada**, aunque tenga un número escrito. Impide que
un valor provisional entre en el modelo como si viniera de fabricante. El TXT de origen
nunca se toca.

**La homopolar copiada sigue a la directa.** El catálogo CYMDIST guarda R0 y X0 como
copia exacta de R1 y X1. Si se corrigiera solo la directa, saldría R0 < R1, que con
retorno por tierra es imposible. Mientras no haya valor de ficha para la homopolar, la
copia se arrastra y el informe lo declara en la fuente del cambio.

### Lo que cambia en el export real

Con el catálogo generado sin teclear nada, sobre los 96 alimentadores:

| Tipo | Modelo | Ficha | Variación | Red afectada |
|---|---|---|---|---|
| `AA03502D` | 1,0891 | 0,9651 Ω/km | −11,4 % | 272,4 km |
| `AA02502D` | 1,0891 | 1,35104 Ω/km | +24,1 % | 218,1 km |
| `AA05002D` | 0,5834 | 0,6755 Ω/km | +15,8 % | 185,0 km |
| `AA01603D` | 1,0891 | 2,111 Ω/km | +93,8 % | 23,1 km |
| `AA01003D` | 1,0891 | 3,37759 Ω/km | +210,1 % | 4,0 km |

Trece características en trece tipos, 1.039,8 km de red, 56 alimentadores. **No son
cosméticos**: las pérdidas y la caída de tensión de esos tramos cambian en la misma
proporción, así que el script no aplica nada sin enseñarlo antes y marca aparte todo
cambio de más del 25 %.

### Cómo leer la columna `estado`

| Estado | Significa |
|---|---|
| `ficha` | Leído de una ficha de fabricante o de una norma, con la referencia puesta |
| `derivado` | Calculado a partir de un dato de ficha con una fórmula explícita |
| `referencia` | Valor típico de norma; sirve para detectar disparates, no para dar por buena una cifra |
| `por_confirmar` | Sin fuente pública fiable. La casilla es para que la llene el ingeniero |

---

## 7.ter Cargas en DIgSILENT: calibrar, integrar y estudiar (pestaña en cuatro pasos)

La pestaña **«Cargas en DIgSILENT»** trabaja sobre un proyecto que **ya existe** en
DIgSILENT, sin convertir nada: por eso se ve aunque no haya entradas cargadas (spec 008).
Sustituye a las antiguas filas «Cargas de SED» y «SED nuevas», retiradas por la spec 004.

El proyecto se trabaja en tres casos de estudio (specs 011, 014 y 015):

- **«Caso base»**: la red física, verificada frente al archivo original (GPS, trazado,
  conectividad, diagrama, capacidades, grupo y tensión de los transformadores) con
  `tools/powerfactory_acceptance.py` (sección 5.2). Después no se toca.
- **«Sin proyecto»**: copia del «Caso base». Aquí se calibra a la máxima, con la demanda y
  la escala en su escenario de operación y sin variación de la aplicación, y aquí hace el
  operador sus cambios manuales: si chocan con la calibración, **gana lo manual**.
- **«Con proyecto»**: copia de «Sin proyecto» con su escenario. Solo aquí nacen las cargas
  nuevas, cada una en su **variación**, que se puede activar, comparar o borrar; repetir
  la inserción no las duplica.

Un alimentador sin «Caso base» verificado no se calibra; los demás sí, y se dice cuál
queda fuera. Una modificación manual del proyecto es un aviso, nunca un bloqueo.

| Paso | En la pestaña | Lo que hace por debajo |
| --- | --- | --- |
| **1 · Proyecto de DIgSILENT** | «Leer proyectos», buscar por nombre o carpeta y elegir | `tools/pf_proyectos.py` lee la carpeta de importación (spec 005) |
| **2 · Alimentadores y calibración** | Marcar alimentadores (todos al elegir el proyecto) | Los marcados sirven a la calibración y a la integración |
| 2.1 Libros de medición | Medidor por alimentador, medición de cabecera, suministros, clientes importantes | Se validan en la web (spec 004, RF-22 a RF-45) |
| 2.2 Máxima de cabecera | «Buscar medidores» y «Buscar la máxima», para todos los marcados en un trabajo | `convertersmartgrid.aplicacion.demanda_medida` |
| 2.3 Clientes importantes | Elegir «Fijas de la tabla cruzada» (coincidentes con la máxima, por defecto, o máximo del mes) y «Cruzar clientes»: su demanda queda fija a escala 1. «Comparar los criterios de las fijas» enseña los dos y si la medida de cabecera es coherente, sin abrir DIgSILENT | Cruce por «Suministro Act» y «Suministro» (specs 035 y 039) |
| 2.4 Escalar y ajustar | «Simular» o «Ajustar en DIgSILENT» (después de la primera, «Recalibrar (n.º k)») | `tools/ajuste_cabecera_pf.py`, en el escenario de «Sin proyecto»; las escaladas con reparto probabilístico y el P50 escrito; las cargas nuevas quedan fuera de la medida (specs 006, 008, 014, 015, 035 y 041) |
| **3 · Integración de nuevas** | | |
| 3.0 Convergencia | «Verificar la convergencia en DIgSILENT» | `tools/verificar_pf.py`: flujo con lo activo y cabecera de cada alimentador; no escribe |
| 3.1 Demandas en bloque | Libro de demandas (plantilla Excel o CSV). Sus SED medidas quedan además fijas en la siguiente calibración, como las de la tabla cruzada | `tools/cargas_pf.py` (spec 041, RF-9) |
| 3.2 Una carga nueva | Formulario: kW, FP y coordenadas; se conecta a la barra de media más cercana y la SED queda con su GPS. Las mismas reglas que el libro | `tools/cargas_pf.py` |
| 3.3 Cargas nuevas en bloque | Libro de cargas nuevas | `tools/cargas_pf.py`, en «Con proyecto», una variación por carga (specs 007 y 014) |
| **4 · Obras y estudios** | | Sobre «Sin proyecto» y «Con proyecto», preparados por `tools/casos_pf.py` (spec 011) |
| 4.1 Obras de mejora | Formulario y obras guardadas; «Simular» o «Aplicar» | `tools/obras_pf.py` |
| 4.2 Estudios y guiones | Estudio, caso y límites; libro de la empresa (confiabilidad, reconectadores, capacidad, curvas PV, condensadores, spec 012); guiones DPL y Python del operador | `tools/estudios_pf.py`, `tools/confiabilidad_pf.py`, `tools/capacidad_pf.py`, `tools/estudios_entradas_pf.py` |
| 4.3 Transferencia | Dos alimentadores y su enlace | `tools/transferencia_pf.py` |

### Medición de cabecera de otra forma: una columna por alimentador (spec 051)

La calibración lee la cabecera con una hoja por medidor y el libro de medidores. Si la empresa
la entrega a lo ancho (una hoja por sistema y magnitud, fecha y hora en dos columnas y una
columna por alimentador, como los perfiles del PIDE de Empresa B) o solo como tabla de
máximas mensuales por salida, `tools/cabecera_ancha.py` la pasa a ese formato en una carpeta
del espacio de trabajo, nunca en la de los datos de la distribuidora:

```bash
.venv/Scripts/python.exe tools/cabecera_ancha.py --ancho <carpeta de perfiles>     --alimentador NJA292=NJA292 --salida <carpeta del espacio>
.venv/Scripts/python.exe tools/cabecera_ancha.py --mensual <libro de máximas>     --alimentador R295=R5 --salida <carpeta del espacio>
```

`NOMBRE_EN_DIGSILENT=CODIGO` une el alimentador con su columna de medición (R295 se mide como
R5). Una reactiva marcada «CAPACITIVA» va con signo negativo. Las máximas mensuales no traen
hora ni reactiva: la calibración ajusta solo la activa y no supone factor de potencia.

### Cómo se calibra y se recalibra (specs 035, 039 y 041)

- **Fijas**: los clientes de la tabla cruzada (2.3) y las SED medidas en «3.1 Demandas en bloque»
  van a escala 1 con su P y su Q, sin escalar. Con «coincidentes», cada cliente con su EA × 4 y
  ERI × 4 del registro de la máxima de cabecera; si su hoja no trae ese registro, no se toma otro
  y el plan pide el mes de los clientes de esa fecha o «máximo del mes». Una demanda cambiada a
  mano en DIgSILENT siempre manda.
- **Escaladas**: el resto de las SED, por su potencia instalada. Cada una con su propio factor
  aleatorio, más cargada cuanto mayor su potencia; la dispersión y esa pendiente salen de las
  fijas del mismo alimentador (con menos de 5, de `calibracion.reparto_probabilistico` del perfil;
  sin ninguna, el reparto de siempre y se dice). Se cuadran 200 repartos en el mismo caso y en
  DIgSILENT queda el **P50**, cuadrado y validado; el informe da por SED, de mayor a menor
  potencia, P05/P50/P95 de kW y de carga y la probabilidad de sobrecarga, y la de una barra
  fuera de la banda de tensión del perfil. La misma semilla repite los mismos números.
- **Calibración** (la primera): cuadra solo la P (kW) al ±1 %; las escaladas con el FP del perfil.
- **Recalibración**: cuadra la P y la Q al ±1 % **si la medida de cabecera es coherente**: la red la
  alcanza con las escaladas entre FP 1 y su mínimo (`calibracion.factor_potencia_minimo_escaladas`
  del perfil; Empresa A, 0,90). Si no es coherente (NA293: 2 454 kvar con las escaladas a FP 1
  frente a 1 777 medidos), no se fuerza: queda la Q que da DIgSILENT con las escaladas a su FP de
  perfil, y el informe y la web lo dicen con el flujo que lo demostró y recomiendan revisar
  bancos y medición. Los bancos existentes trabajan a su máxima capacidad y la medida de
  cabecera ya los incluye.

Las tres partes del paso 3 son optativas: se usa cualquier combinación y se revisan
juntas. En cada alimentador se aplican en ese orden: demandas, carga del formulario y
cargas del libro. **Aplicar** solo se activa si el último flujo del proyecto —la
verificación, el ajuste o la última integración— convergió; **Simular** está disponible
siempre y no escribe nada.

Los tres guiones se ejecutan con el intérprete de PowerFactory y reciben un plan JSON
que prepara la web (`output/web/<espacio>/planes/`):

```bat
> python tools\verificar_pf.py --plan plan.json --output-json informe.json
> python tools\ajuste_cabecera_pf.py --plan plan.json --output-json informe.json [--simular] [--cancel-file cancelar.flag]
> python tools\cargas_pf.py --plan plan.json --output-json informe.json [--simular] [--cancel-file cancelar.flag]
> python tools\cargas_pf.py --plan plan.json --deshacer informe_aplicacion.json --output-json deshecho.json [--simular]
> python tools\casos_pf.py --plan plan.json --output-json informe.json
> python tools\estudios_pf.py --plan plan.json --output-json informe.json
> python tools\estudios_pf.py --guion --plan plan.json --output-json informe.json
> python tools\confiabilidad_pf.py --aplicar-datos --plan plan.json --output-json informe.json
> python tools\protecciones_pf.py --capacidades --plan plan.json --output-json informe.json
> python tools\protecciones_pf.py --plan plan.json --output-json informe.json [--cancel-file cancelar.flag]
> python tools\obras_pf.py --bibliotecas --plan plan.json --output-json informe.json
> python tools\obras_pf.py --plan plan.json --output-json informe.json [--simular] [--cancel-file cancelar.flag]
> python tools\transferencia_pf.py --plan plan.json --output-json informe.json [--fichero transferencias.csv] [--cancel-file cancelar.flag]
```

`protecciones_pf.py` (spec 049) con `--capacidades` solo inventaría la versión conectada: órdenes
`ComShc`, `ComShctrace` y `ComProtgraphic` con sus métodos, atributos de `ComShc`, relés, fusibles, TC,
TT y la generación del caso; sin él, corre las fallas del plan con la traza de cortocircuito y deja los
ajustes propuestos en una variación desactivada. No da por coordinada la red: eso lo dice la web con los
criterios del perfil.

`estudios_entradas_pf.py` (spec 012, RF-83 a RF-85) no se ejecuta solo: `estudios_pf.py` lo llama para el
cortocircuito y la cuasi-dinámica con los datos que el operador cargó y confirmó en «4.2 Estudios» (Pcc de
cada SET de cabecera, perfiles de carga). La Pcc va a las redes externas en una variación temporal y los
perfiles a las cargas como características de tiempo; todo se borra al terminar y se comprueba que la red
quedó como estaba. `--help` dice solo eso.

Un solo proceso a la vez tiene el motor de DIgSILENT en la máquina (spec 019): si otro lo
tiene, el guion espera hasta 10 minutos diciendo quién, y con DIgSILENT abierto a mano
avisa y no se lanza. La web manda estos guiones a un proceso que mantiene DIgSILENT
abierto entre órdenes, sin volver a activar el proyecto, y que se cierra a los 2 minutos
sin órdenes (`CSG_PF_SERVIDOR=0` lo apaga):

```bat
> python tools\pf_servidor.py [--inactividad 120]
> python tools\pf_cliente.py verificar_pf.py --plan plan.json --output-json informe.json
```

Un guion suelto que encuentra ese proceso sin órdenes le pide que se cierre y entra sin
esperar los 2 minutos; su salida va línea a línea aunque se redirija a un fichero, y la
API de DIgSILENT se busca en la instalación si no está en la ruta (spec 019, RF-14 a RF-16).

Un sistema eléctrico entero, con la web abierta (spec 022, RF-56):

```bat
> python tools\sistema_web.py --espacio <id> --zonal Pisco --demanda-dir referencia --periodo 2026-07 [--transformadores] [--tension-pu 1.05] [--criterio-fijas maximo_mes] [--alimentadores COD …] [--reconstruir TM196 TM191]
```

Un espacio sin vínculo con el proyecto del sistema convierte e importa; pero si la carpeta de
DIgSILENT ya tiene un proyecto de ese grupo y esa fuente (`<sello>_CSG_TXT_PA297`), para con el
código 2 y lo nombra, porque importar lo borraría (spec 005, RF-22): se sigue desde el espacio
vinculado con él, o se repite con `--reconvertir`, que lo borra al importar (spec 005, RF-24).

Las fijas de la tabla cruzada van por defecto coincidentes con la máxima de cabecera (EA × 4 y
ERI × 4 del registro de su fecha y hora); con `--criterio-fijas maximo_mes`, con la POT máxima
del mes de cada una y el ERI × 4 de ese registro. Con «coincidente», una fija cuya hoja no trae
ese registro no toma otro: el plan no se prepara y dice el periodo de los clientes de esa fecha
(spec 039, RF-1 a RF-4). La web compara los dos criterios sin abrir DIgSILENT (RF-5).

Un cliente fijo se sube a su máxima del mes, uno por uno, con la casilla «A su máxima» de la tabla
cruzada (2.3), que enseña en cada fila su valor coincidente, el de su máxima y la diferencia; la
selección se guarda en el espacio y la usan el ajuste, «Escanear y recalibrar» (2.5) y
`sistema_web.py`. Con `--a-su-maxima COD …` se dan otros; vacía, ninguno (spec 039, RF-9 a RF-22).

Con `--deshacer`, `cargas_pf.py` borra lo que creó una aplicación anterior según su
informe (`runs/<id>/salida/cargas_pf_aplicacion_<token>.json`): las variaciones de sus
cargas nuevas, sus símbolos del diagrama y los tipos de transformador que creó y ya no
usa nadie (spec 007, RF-38). Con `--simular` solo lo lista.

Con `--guion`, `estudios_pf.py` trabaja con los guiones DPL y Python del operador (spec
011, RF-27 a RF-30): si el plan no trae `guion`, lista los de «Sin proyecto», «Con
proyecto» y la carpeta de guiones del proyecto, con sus parámetros de entrada; si lo
trae (`{"nombre": ..., "origen": "caso"|"proyecto"}`), lo ejecuta en el `caso` del
plan con los `parametros` que escribió el operador, y el informe da su código de salida
y lo que escribió en la ventana de salida. Un guion que termina con error sale con `2`.

Con `--bibliotecas`, `obras_pf.py` solo lee lo que ofrece el formulario de las obras de
mejora (spec 011, RF-88 a RF-94): de cada alimentador del plan, su tensión, barras,
tramos con su tipo y ternas, y SED con su tipo de transformador; y los tipos de línea,
transformador, regulador y reconectador de la biblioteca del proyecto, de la global de
DIgSILENT y, si el plan trae `otro_proyecto`, de ese proyecto, que se lee sin activarlo.
`clases` limita la lista a unas clases. No escribe nada en ningún proyecto.

Sin `--bibliotecas`, `obras_pf.py` aplica las `obras` del plan (con `--simular`, solo dice
por obra su variación, los elementos que cambiaría y los tipos que copiaría). Necesita
los tres casos de `casos_pf.py`. Cada obra va en su propia variación, activa solo en los
casos que eligió el operador y nunca en el «Caso base»; los tipos que necesita se copian
a la biblioteca del proyecto sin tocar los originales. En cada caso donde queda activa se
ejecuta un flujo de carga: si no converge, la obra se desactiva en ese caso, se conserva
en el proyecto y el informe trae el diagnóstico del ajuste. Al final se comprueba que en
«Sin proyecto» los alimentadores sin obras siguen con la misma cabecera y tensión mínima.
Se cancela entre obras. Hoy se aplican el banco de condensadores (fijo, o regulando por
escalones si trae `consigna_pu`), el reconectador (interruptor con protección y reenganche
y su relé, al principio del tramo) y el regulador de tensión (intercalado al principio
del tramo con una barra nueva; `pasos` son a cada lado de la toma central), el cambio de
sección y la terna más. Sin `tramos`, la sección y la terna van a la troncal del
alimentador, que el guion calcula con el estudio de troncal (`ComBbone`) del caso y borra
después de leerla; la sección avisa de los tramos indicados que no son de ella. El cambio
de tensión (`kv_destino`) migra el alimentador entero desde su cabecera: barras de media y
de cabecera a la tensión nueva, una copia de cada tipo de línea, de SED (cambia solo la
alta) y de regulador, y los condensadores de media; la fuente queda en su barra con su
consigna en p.u. Se rechaza si otro alimentador sale de la misma barra de cabecera. Si el flujo de carga del caso no ajusta los escalones
de los condensadores (`iopt_asht`) o las tomas (`iopt_at`), el informe lo avisa.

`transferencia_pf.py` calcula cuánta carga puede pasar un alimentador a otro por su
punto de enlace, en los dos sentidos y en los casos del plan (`casos`): cierra el enlace
y abre, uno tras otro desde el enlace hacia la cabecera del que cede, cada seccionador
de la troncal y cada barra, con un flujo de carga en cada paso. Da por sentido y enlace
el seccionador y el nodo viables más lejanos con su carga, y qué limita en el primer
paso que no lo es. Solo cuentan como puntos de maniobra los seccionadores (los que el DGS
escribe con `aUsage='dct'`); en un proyecto convertido antes, `seccionadores` del plan da
sus números de equipo. En la configuración del seccionador viable más lejano da además
la capacidad del enlace (hasta dónde puede subir la carga transferida sin pasar un límite
del que recibe) y el margen sobre lo que ya transfiere: con `ComTransfer` si la licencia lo
tiene, o por flujos sucesivos, y el informe dice con cuál. Las maniobras y el punto
escalado se hacen en una variación temporal, con el escenario apagado, y al terminar todo
vuelve a como estaba.

Si un guion falla por un error inesperado, deja igualmente el informe con el tipo y el
mensaje del error, que la web muestra; la traza completa va al Registro (spec 008, RF-17).

**Códigos de salida:** `0` correcto, `1` error inesperado, `2` sin cuadrar, sin converger
o con fallos parciales, `3` sin API de DIgSILENT.

---

### Paso 5 · Planificación PIDE y gemelo digital (spec 024)

Con el proyecto del paso 1 y los alimentadores marcados en el paso 2 (cualquier proyecto
importado y calibrado, de uno o de varios alimentadores):

1. **Planificar.** Diagnostica «Sin proyecto» en DIgSILENT para el año 00 y los años del
   horizonte (04, 08, 12, 16 y 20), con la demanda escalada por la tasa del perfil; arma las
   obras por rubro, las evalúa (art. 14: anualidad del CI + COyM + CP; flujo privado con el
   pliego tarifario) y las prioriza (art. 15). Con «Aplicar solas las obras que funcionan»,
   los bancos y las ternas se simulan y, si funcionan, se aplican en «Con proyecto», cada uno
   en su variación (para deshacerlo, desactívela o bórrela en DIgSILENT). El resto queda
   propuesto con su motivo. Descarga: los formatos 01 a 15 de la norma en un Excel.
2. **Decidir.** Cada obra admite «aceptada», «rechazada» o «modificada»: el gemelo aprende
   de esa decisión.
3. **Aprender.** Simula escenarios (demanda y un tramo fuera de servicio) en una copia del
   proyecto que se borra al terminar, los guarda como episodios y reentrena la PINN si hay
   suficientes nuevos (en la GPU si la hay; `pip install -r requirements.txt` y el extra `ml`).

Además, cada acción de DIgSILENT desde la web (cargas, ajuste, verificación, obras,
estudios, transferencia, guiones) deja su episodio en el búfer local
(`output/web/_digital_twin`), que se consulta con `tools/digital_twin_buffer.py`.
La lectura de cada episodio tiene su propio límite, 5 minutos por defecto
(`gemelo.lectura_s` en el perfil): si DIgSILENT no responde a tiempo, el episodio va a
cuarentena con su motivo y la acción del operador sigue. `gemelo.captura: false` en el
perfil (o `CSG_TWIN_CAPTURA=0`) apaga la captura.

Lo que el perfil de empresa necesita (`planificacion` en `config/perfiles/<empresa>.json`):
la tasa de crecimiento de la demanda (`crecimiento_demanda_anual`; sin ella solo se
diagnostica el año 00), el factor de carga y el precio de compra de energía (`factor_carga`,
`precio_compra_kwh`; sin ellos la evaluación privada se omite y se avisa), las tarifas, las
tasas, la vida útil y los nombres de hoja y columnas del libro CAPEX. Los límites de cada
sistema salen de su norma (NTCSE o NTCSER) en `estudios` y `normas`.

## 8. La red completa y el año 0 del PIDE

Todo lo de esta sección se puede lanzar desde la interfaz, pestaña **«Sistema completo»**,
o desde el terminal. La interfaz solo llama a estos mismos guiones, así que dan lo mismo.

### Por qué una sola grid

Hasta la versión anterior cada alimentador iba a su propio DGS y a su propio proyecto:
96 redes que no se ven entre sí. Con eso no se puede ni formular la pregunta de si un
alimentador puede respaldar a otro, ni dónde conviene el punto de apertura, porque el
respaldo y la reconfiguración ocurren **entre** alimentadores. En el export real hay 40
nodos compartidos —los puntos de enlace de la media tensión— que ningún modelo por
separado contiene.

La red unida conserva de cada alimentador **su tensión** (conviven 10 kV y 22,9 kV) y
**su fuente**, tomada del `SOURCE` de su TXT. Los enlaces entre alimentadores quedan
como **interruptores normalmente abiertos**, que es como opera la red: cada alimentador
sigue siendo su propia área radial y el enlace queda explícito y cerrable.

```bat
rem Solo el DGS de la red unida
.venv\Scripts\python.exe tools\build_system_grid.py --red R.txt --cargas C.txt --equipos E.txt

rem DGS, importación en DIgSILENT y flujo de potencia
.venv\Scripts\python.exe tools\build_system_grid.py --red R.txt --cargas C.txt --equipos E.txt ^
    --importar --run-load-flow
```

### El escenario base (año 0)

Es la foto de la red tal como está, y el punto contra el que se mide todo lo demás: sin
un año 0 defendible, los años 4, 8, 12, 16 y 20 no miden nada.

```bat
rem Construye, importa, crea el caso ANIO_0_BASE, converge y ejecuta los estudios
.venv\Scripts\python.exe tools\base_scenario.py --red R.txt --cargas C.txt --equipos E.txt ^
    --nombre PIDE_ANIO_0

rem Solo la lista de datos que faltan. NO toca DIgSILENT y tarda segundos.
.venv\Scripts\python.exe tools\base_scenario.py --red R.txt --cargas C.txt --equipos E.txt --solo-datos

rem Incluir los estudios que resuelven la red muchas veces, con 600 s cada uno
.venv\Scripts\python.exe tools\base_scenario.py ... --pesados --limite-segundos 600
```

### «Se ejecuta» no es «es defendible»

Es la distinción que ordena el informe, y conviene entenderla antes de leerlo.
`ComRel3` corre sin problema con todas las tasas de falla a cero y devuelve
SAIDI = SAIFI = ENS = 0. **No falla: miente.** Un número limpio y sin sentido en un
expediente que va a Osinergmin es peor que un error, porque nadie lo cuestiona.

Por eso cada estudio sale marcado de una de estas formas:

| Marca | Significa |
|---|---|
| `OK` | Se ejecutó y sus entradas son reales |
| `SIN DATOS` | Se ejecutó, pero le falta un dato y el resultado no significa nada |
| `SIN TIEMPO` | Agotó su presupuesto. Es un resultado: no cabe en un ciclo de planificación |
| `NO CORRE` | Es pesado y no se pidió `--pesados`, o la clase no existe en esta versión |

Con el export actual, **8 de 16 estudios** dan un resultado defendible. La lista de lo
que falta sale ordenada por cuántos estudios desbloquea cada dato; encabezan los
precios unitarios, que la empresa ya tiene en su VNR.

### Cada estudio en su propio proceso

`Execute()` de la API es bloqueante y no se puede interrumpir desde el mismo hilo. Un
análisis de contingencias sobre 53.000 barras puede irse a horas, y una ejecución así
se quedó colgada más de una hora llevándose por delante todo lo que faltaba. Ahora cada
estudio corre aislado con `--limite-segundos`: un cuelgue cuesta ese estudio y no el
informe.

Esto tiene una consecuencia que conviene recordar: **PowerFactory solo admite un
proceso con el motor a la vez**. Si aparece «PowerFactory no respondió», casi siempre
es que otro guion lo tiene tomado. Para liberarlo:

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*run_one_study*' } | Stop-Process -Force
```

Y **no envuelva estos comandos en un `timeout` del intérprete de órdenes**: si corta el
proceso mientras habla con PowerFactory, el motor queda tomado un rato. Los guiones ya
traen sus propios límites.

---

## 9. Referencia rápida

```bat
rem Interfaz web
run_gui.bat
.venv\Scripts\convertersmartgrid.exe web

rem Pruebas
.venv\Scripts\python.exe -m pytest -q

rem Listar
.venv\Scripts\convertersmartgrid.exe list --red R.txt --loads C.txt --equipment E.txt

rem Convertir uno / todos
.venv\Scripts\convertersmartgrid.exe convert --red R.txt --loads C.txt --equipment E.txt --feeder ALIMENTADOR --source-crs EPSG:XXXXX --out-dir output\prod
.venv\Scripts\convertersmartgrid.exe convert --red R.txt --loads C.txt --equipment E.txt --all --source-crs EPSG:XXXXX --out-dir output\prod

rem Red unida y ano 0 del PIDE
.venv\Scripts\python.exe tools\build_system_grid.py --red R.txt --cargas C.txt --equipos E.txt --importar --run-load-flow
.venv\Scripts\python.exe tools\base_scenario.py --red R.txt --cargas C.txt --equipos E.txt --nombre PIDE_ANIO_0
.venv\Scripts\python.exe tools\base_scenario.py --red R.txt --cargas C.txt --equipos E.txt --solo-datos

rem Catalogo de parametros electricos -> input\catalogo_parametros.xlsx
.venv\Scripts\python.exe tools\build_input_catalog.py --red R.txt --cargas C.txt --equipos E.txt

rem Importar en DIgSILENT
.venv\Scripts\python.exe tools\powerfactory_acceptance.py --import-dgs output\prod\ALIMENTADOR.dgs --manifest output\prod\ALIMENTADOR_geography.json --ensure-scenario --run-load-flow --fix-until-converge --run-studies
```

---

## 10. Herramientas de `tools/`

Todas aceptan `--help`, que no necesita DIgSILENT ni datos (spec 009). Las marcadas «PF»
se ejecutan con el intérprete de PowerFactory (Python 3.12 con `powerfactory.pyd`). El
índice de `CODIGO_FUENTE.md` dice qué spec rige cada una.

| Herramienta | Para qué | PF |
| --- | --- | --- |
| `accept_three_sources.py` | Aceptación universal TXT/MDB/VNR-GIS hasta ajuste y estudio nativos (`docs/MANUAL_COMANDOS.md` («Anexo: aceptación universal de carga en PowerFactory»)). | opcional |
| `accept_digital_twin_in191_ta295.py` | Aceptación nativa del caso dorado del gemelo digital: dos lecturas en procesos nuevos, hechos del JSON `--esperado` (`tests/fixtures/digital_twin/in191_ta295_topology_episode.json` para IN191–TA295) y su episodio en el búfer. Solo lee; no entrena ningún modelo (spec 024, T8). | PF |
| `_plural.py` | Concordancia de número de los avisos de los guiones: `cuenta(3, 'carga', 'cargas')` da «3 cargas», nunca «carga(s)» (086:RF-110). La importan los guiones de `tools/`, también los que corren con el intérprete de PowerFactory; solo usa la biblioteca estándar de Python 3.9. `python tools/_plural.py 3 carga cargas` lo prueba a mano. | |
| `ajuste_cabecera_pf.py` | Ajusta un alimentador a su máxima de cabecera (sección 7.ter). | PF |
| `auditar_bloque_pf.py` | Audita, sin cambiar nada y alimentador por alimentador, que el libro de cargas nuevas esté en «Cargas nuevas» y «Con proyecto» (cada carga una vez, activa, con tensión y con su P y su Q), ninguna en «Sin proyecto», la cabecera con la tasa pedida y las fijas sin ella (004:RF-139, RF-140). | PF |
| `auditar_red_pf.py` | Audita, sin cambiar nada, un proyecto de DIgSILENT frente al DGS de su sistema: lo que falta, sobra o cambia por clase y alimentador, barras movidas, lo no dibujado y las SED de las cargas nuevas (022:RF-128). | PF |
| `borrar_copias_prueba_pf.py` | Borra en DIgSILENT las copias de prueba pedidas, por su ruta exacta en la carpeta del vínculo, y relee la carpeta. Lo lanza la web desde la pestaña del sistema, solo en un espacio de pruebas (086:RF-150, RF-152). | PF |
| `entradas_calibracion.py` | `--proyecto NOMBRE --salida LIBRO.xlsx [--espacio CARPETA …]`: rehace el libro de entradas de la calibración y la recalibración de un proyecto. La hoja «Máximas de cabecera» lleva P, Q, S, fp, fecha y hora, y tensión en barra por alimentador; la hoja «Clientes fijos», cada suministro fijo con su alimentador. Sin `--espacio` reúne todos los espacios de la web (`CSG_WEB_DATA`). La web lo escribe sola al aplicar cada calibración (006:RF-49). | Ninguno |
| `apply_catalog_to_model.py` | Corrige impedancias y ampacidades del modelo con el catálogo de fichas (sección 7.bis). | |
| `base_scenario.py` | Escenario base (año 0): construye, hace converger y diagnostica (sección 8). | PF |
| `build_input_catalog.py` | Tabla de parámetros eléctricos en `input/` y auditoría (sección 7.bis). | |
| `build_system_grid.py` | Todos los alimentadores en una sola red, importada en PowerFactory (sección 8). | PF |
| `cargas_pf.py` | Demandas y cargas nuevas en un proyecto existente (sección 7.ter). | PF |
| `crecimiento_caso_pf.py` | Planeamiento general: multiplica las cargas existentes de un caso (su `scale0`, en el escenario de ese caso) por 1 + tasa, sin escalar las del bloque, y comprueba la convergencia; `--deshacer` lo restituye. No crea casos ni carpetas de años. | PF |
| `restituir_fisico_pf.py` | Devuelve los transformadores (tipo y unidades) y los bancos de «Sin proyecto» a como los leyó el gemelo antes de una corrida (`--lectura gemelo_lectura_*.json`), corre el flujo y dice lo que no pudo restituir; `--simular` solo lo dice. | PF |
| `casos_pf.py` | Deja los casos «Caso base», «Sin proyecto» y «Con proyecto» sobre la red calibrada, cada uno con su escenario (spec 011; sección 7.ter). | PF |
| `asistente_entrenar.py` | Entrena el Transformer de órdenes y el clasificador de informes del asistente en su propio proceso, en la GPU, con el vocabulario del espacio (`--vocabulario`); solo promueve si pasa las puertas; `--evaluar` mide los modelos en uso; `--destilar` añade la destilación del modelo local de Ollama al Transformer y solo la usa si no acierta menos que sin ella (spec 027, RF-56 a RF-62); `--solo informes --arquitectura vectores` entrena el clasificador de informes por vectores del codificador preentrenado y regresión logística, con las mismas puertas y la misma reapertura que el de siempre (spec 026, RF-36 a RF-41). La web lo lanza con «Reentrenar» o la orden «reentrena el asistente» (spec 026, T3 y T7). Colab, como opción (spec 113, RF-18 a RF-20): `--preparar-colab CARPETA` deja el corpus integral en el equipo y en CARPETA su entrenamiento y su selección sin nombres, para empaquetarlos con `entrenamiento_remoto.py preparar --familia interprete_ordenes`; `--solo-entrenar CORPUS [--afinar] [--semillas 11] [--descargar-codificador]` entrena y elige en Colab sin pruebas ni registro; `--examinar-colab CANDIDATO --corpus CORPUS` es su puerta local: calibra, mide con las selladas y las humanas, registra y solo pone en uso lo aprobado. Con `--validacion-cruzada` en `--preparar-colab` y en `--solo-entrenar` (spec 113, RF-21; familia `interprete_ordenes_cruzada`), salen también las órdenes humanas confirmadas sin nombres y Colab hace las vueltas; la puerta lee su medida con la sal del equipo. | GPU al entrenar y al examinar |
| `asistente_informes_reales.py` | `--manifiesto RUTA [--origen maestro] [--simular]`: anota informes reales etiquetados para el clasificador (lista de `ruta` o `texto`, `tipo`, `subtipo` y `grupo`); lee Word y PDF con OCR, no repite uno ya anotado y deja cada informe con su grupo para que sus versiones no se repartan entre entrenamiento y prueba (spec 026, RF-33 y RF-34). | |
| `asistente_medir_ollama.py` | Mide los modelos locales de Ollama (`--modelos qwen2.5:3b llama3.1:8b`) como intérpretes de órdenes y guarda el que más acierta en menos de `--tiempo-max` segundos (spec 026, T4). | |
| `llm_destilar.py` | Destila el modelo local del asistente con fuentes reales y conserva su protocolo: `preparar` arma el corpus y no envía datos fuera ni ejecuta maniobras ni estudios (spec 047, T7); `sellar --custodia MANIFIESTO --destino NUEVO` vuelve a sellar un corpus reubicado con el prompt vigente: resuelve cada fuente por su custodia comprobando su sha256, rehace `record_id` y `dataset_hash` y deja el rastro del sellado anterior; si una fuente no casa, no sella y dice cuál y por qué (spec 047, RF-57 y RF-58). `elegir --informe RESULTADO --dataset CORPUS_SELLADO --destino NUEVO` elige con selección contra las tareas que declara el manifiesto sellado y deja dichas las tareas del catálogo que ese sellado no cubre (spec 047, RF-60 y RF-61). `publicar ... --redaccion` publica el modelo de redacción del PIDE con su penalización de repeticiones en el Modelfile. `preparar-contrato --base CORPUS_V6 --destino FUENTE_V7 [--sin-almacen]` prepara sin sellar el corpus v7 de las 67 tareas del contrato vigente desde los contextos del v6: valores seudonimizados y sin nombres reales, orígenes declarados (maestro o sintético controlado), fuentes copiadas a su custodia por sha256, prueba y selección fijadas antes de sellar y el coste medido; después `sellar --dataset FUENTE_V7 --destino CORPUS_V7` lo sella con el prompt del perfil `llm_destilado_v2` (spec 047, RF-69 a RF-74). | |
| `digital_twin_auditar.py` | Audita el dataset del gemelo y del asistente antes de entrenar: redes distintas, no finitos, tensiones fuera de rango, parámetros frente a etiquetas y órdenes reales (spec 027, T0). | |
| `multitarea.py` | Modelo profundo de varias tareas con metaaprendizaje (spec 118, RF-93 a RF-103, RF-106, RF-107). `preparar --espacios CARPETA… --salida DATOS` reúne las calibraciones válidas sin nombres; `examinar --datos DATOS --salida examen.json` entrena sin cada sistema (o `--por empresa`), lo examina en él y dice si se puede usar; `entrenar --datos DATOS --examen examen.json --salida VERSION` guarda una versión. `colab --datos DATOS --salida CANDIDATO --dispositivo cuda --semilla N` lo hace todo en la corrida única de Colab, y `comprobar --candidato CANDIDATO --datos DATOS --salida puerta.json` repite aquí su examen (RF-106). La web toma el último conjunto de `<gemelo>/multitarea/`. | |
| `digital_twin_buffer.py` | Búfer de episodios del gemelo digital: `list` con filtros, `show`, `validate`, `register` y `rebuild-index`, sin DIgSILENT (spec 024, T7). | |
| `digital_twin_entrenar.py` | Entrena el oráculo PINN/GNN del gemelo en su propio proceso, solo en la GPU (CUDA): sin ella se detiene con su motivo en el informe (`sin_gpu`, código 3; 086:RF-129); `--forzar` entrena aunque no haya episodios nuevos; `--evaluar` no entrena y dice cuánto se apartan de DIgSILENT el modelo y la física por partición. La web lo lanza tras «Aprender» (spec 024, T11 y T17). `--buscar` busca antes los hiperparámetros (Optuna, solo en validación) y `--reproducir VERSION` reentrena un modelo con su manifiesto (spec 027, RF-7 y RF-9). `--reabrir-candidato CARPETA` no entrena: reabre un candidato y comprueba que predice lo mismo (spec 043, RF-5). Colab (spec 113, RF-59 a RF-61): `--preparar-colab CARPETA` deja, sin GPU, entrenamiento, validación y calibración con seudónimos (la prueba se queda); `--solo-entrenar DATOS --salida CARPETA --semilla N` ajusta en Colab sin registrar ni promover; `--examinar-colab CARPETA` es la puerta local, con las puertas de siempre (045:RF-19). | |
| `digital_twin_snapshot_pf.py` | Lectura de solo lectura tras una acción: reabre el proyecto, activa el caso y devuelve flujo, islas, frontera y huellas del trazado; la web la lanza sola tras cada acción (spec 024, T5). | PF |
| `escenarios_pf.py` | Escenarios del gemelo digital en una copia del proyecto que se borra al terminar: demanda escalada y tramos abiertos, con el grafo eléctrico para la PINN. La web lo lanza desde `POST /api/workspaces/{id}/digital-twin/aprender`, que después entrena si toca (spec 024, T10 y T11). | PF |
| `estudios_pf.py` | Un estudio de la spec 011 en «Sin proyecto» o «Con proyecto», sin aplicar las propuestas de los optimizadores (sección 7.ter). | PF |
| `obras_pf.py` | Obras de mejora de la spec 011: con `--bibliotecas`, alimentadores y tipos de las tres bibliotecas para el formulario; sin él, simula o aplica las obras en sus casos (sección 7.ter). | PF |
| `transferencia_pf.py` | Transferencia de carga entre dos alimentadores por su enlace, en los dos sentidos, sin dejar nada en el proyecto (spec 011; sección 7.ter). | PF |
| `transformador_set_pf.py` | Cargabilidad del devanado del transformador de la SET en el proyecto de transmisión (AD08), sin y con proyecto: a la carga de la barra de la SET se le suma el Δ de cabecera de los flujos guardados de 4.2; `--listar` da las cargas de barra y los casos. Nada se guarda (spec 017, T10; paso 4.4.2). | PF |
| `pit_pf.py` | `--plan PLAN.json --output-json INFORME.json [--exportar-red]`: guion del PIT (spec 107) sobre una **copia** del proyecto de transmisión, nunca sobre el del operador. Con `--exportar-red` saca, cada uno con un id único (su ruta desde la red, porque en transmisión las barras de cada subestación se llaman igual) y su nombre, las barras, la red externa (con su tipo de barra, la referencia del flujo, y su consigna de potencia), la máquina de referencia, los acoplamientos de barras con su estado, las líneas, los transformadores de dos y tres devanados y la compensación en el contrato de la red del área (`pit/red_area.py`); lo que DIgSILENT no da no se rellena y queda en faltantes. Sin ella, corre por cada año del plan (`anios`: año → caso) los estudios que pida (`ComLdf`, `ComSimoutage`, `ComRel3`) y comprueba que no quedó nada cambiado. El plan lleva `project`, `folder`, `area` y `titular`. Sale con 0 hecho, 2 si no se pudo o quedó algo cambiado (el informe dice qué) y 3 sin API. | PF |
| `pit_expediente.py` | `entregables --expediente CARPETA [--salida JSON]`: la matriz de cada hoja de los libros del expediente vigente del PIT con lo que emite el conversor (sí, parcial o no), su generador y la causa de lo que falta; dice también las hojas que el catálogo no nombra. `cierre --construido LIBRO --referencia LIBRO [--estado JSON] [--salida JSON]`: el F-100 construido comparado hoja a hoja con uno de referencia del mismo año base, con la causa de cada diferencia (hueco de la construcción, otro valor escrito o arrastre de otra hoja). Lee en copia, sin macros ni COM. Sale con 0 hecho, 1 si un libro no se pudo leer y 2 de uso. | Ninguno |
| `pit_modelo_area_pf.py` | `--plan PLAN.json --output-json INFORME.json [--leer]`: sonda del modelo oficial `.pfd` del Área de Demanda (spec 114, RF-89 y RF-90) sobre una **copia** del proyecto importado, nunca sobre el del operador. Con `--leer`, el inventario para vincularlo con el F-100: barras con su tensión y subestación, cargas concentradas con su barra, P y Q, transformadores de tres devanados y casos (que `aplicacion/pit/modelo_area.casos_por_anio` reparte por año y escenario). Sin ella, el plan de `modelo_area.plan_de_cargas`: por cada año activa su caso, pone en cada carga la P y la Q del F-100, corre `ComLdf`, lee tensiones y cargabilidades y restituye lo que había; el informe comprueba que nada quedó cambiado. El plan lleva `project` y `folder`. Sale con 0 hecho, 2 si no se pudo o quedó algo cambiado y 3 sin API. | PF |
| `vad_estudio.py` | `--espacio DIR --estudio ID --caso DIR [--registro DIR] [--formatos JSON]`: guion del estudio VAD (spec 108, T12) sin DIgSILENT ni web. Arma la empresa modelo sistema por sistema con `vad.trabajo.armar_empresa_modelo` y deja el manifiesto en `<espacio>/vad/<id>/manifiesto.json`. El caso (`sistemas.json` con las tablas de cada sistema) va fuera de git, por `--caso` o `CSG_VAD_CASO`. Ctrl+C cancela entre sistemas y el manifiesto queda escrito. Sale con 0 todo OK, 2 si algún sistema da FAIL o la entrada no sirve y 130 si se cancela. | Ninguno |
| `variacion_plano_pf.py` | `--plan PLAN.json --output-json INFORME.json`: guion del plano de la red (spec 111). Estudia una variación del plano (maniobras, tramos nuevos y equipos, con los nombres de DIgSILENT que manda la web) en una variación temporal del conversor dentro de una **copia** del caso, y de su escenario de operación si lo tiene; corre `ComLdf`, lee la red con sus resultados, borra todo lo temporal y comprueba con la foto de `pf_estado` que el caso del operador quedó como estaba. Sin el contexto firmado del vínculo no abre DIgSILENT. Sale con 0 hecho, 2 si no se pudo (el informe dice por qué) y 3 sin API. | PF |
| `generar_arquitectura.py` | Genera `docs/ARQUITECTURA_CATALOGO.md`: `--escribir`, `--comprobar` e `--instalar-ganchos`. | |
| `generar_contratos_modulos.py` | Genera `docs/CONTRATOS_MODULOS.md` desde el registro de contratos de los módulos (`--escribir`); `--comprobar` además lo compara con la tabla de carriles, la matriz de vínculos, las clases de fuentes y las rutas que escribe el código, y nombra lo que falta; `--espacio <carpeta>` (con `--comun` para `output/web` entera) lista los ficheros de un espacio real que no declara ningún módulo, sin escribir. | |
| `generar_dec_pomdp.py` | `--escribir` o `--comprobar` `[--raiz RAIZ]`: construye desde el código el Dec-POMDP del conversor (agentes de módulo con sus trabajos de la web, agentes de DIgSILENT, oráculo, motor abierto y corrector, fallos, norma, recompensa y familias) y escribe `docs/DEC_POMDP_CONVERSOR.md`; `--comprobar` sale con 1 si un guion, una petición o un trabajo no casa con la tupla o el documento no está al día (spec 114). | Ninguno |
| `generar_c4.py` | Pone al día las cifras del C4 (`docs/architecture/workspace.dsl` y su página) desde el catálogo y el Estado de cada spec: ficheros de cada componente, módulos, subsistemas, rutas, tareas, carriles y «en implementación». Exige un «Carril» y un «Motor» por cada uno del código, comprueba que existan las funciones que cita `docs/architecture/pseudocodigo.md` y copia ese pseudocódigo a la página. `--escribir` o `--comprobar`; va después de `generar_arquitectura.py --escribir`. | |
| `exportar-c4.mjs` (en `frontend/scripts/`, con Node) | `node frontend/scripts/exportar-c4.mjs [--salida DIR]`: una PNG por vista del C4 (`c4_vista_<vista>.png`) y el plano PDF con portada, una página por vista y otra por bloque de pseudocódigo (spec 090, RF-26). Usa el Playwright de `frontend/`; tras cambiar el C4 o el pseudocódigo. | |
| `puerta_calidad.py` | Puerta de calidad (spec 102): `--commit` (gancho pre-commit: gobierno y las pruebas del commit), `--push` (gancho pre-push: suite completa sin fallidas ni omitidas, con `config/suite_completa.json`) y `--ci` (GitHub Actions: suite sintética; deja su JUnit y `veredicto.json` en `CSG_CI_EVIDENCIA`, por defecto `resultados_ci/`, también si falla, 102:RF-32). Los recorridos en navegador de los dos arneses, con `npm run e2e:todo` en `frontend/` (102:RF-31). | |
| `comparar_suite_repartida.py` | `--salida DIR [--n 1 2 3] [--pruebas "tests/a.py …"] [--candado DIR --quien TEXTO] [--no-lanzar-si-existe RUTA] [--objetos] [--fijar]`: la suite entera con N = 1, 2 y 3 procesos sobre el mismo árbol por la propia puerta, sin dejar veredicto (spec 102, T20). Mide la memoria privada del árbol de procesos y, con un complemento de pytest, la de cada proceso y sus hilos al acabar cada fichero; compara el veredicto de cada prueba, mira que el disco del worktree no cambie y propone `GIB_POR_PROCESO`. `--solo-comparar` rehace el informe. Con `--fijar`, y solo si da «iguales», escribe en `tools/puerta_calidad.py` del worktree medido `PROCESOS_MAXIMOS` (la mayor N), `GIB_POR_PROCESO` y `MEDIDA_T20`; si no, no toca nada. Sale con 0 si «iguales». De desarrollo: no se entrega. | |
| `metricas_harness.py` | `[--registro LOG_O_CARPETA …] [--veredictos DIR] [--web DIR] [--turno JSONL] [--json]`: métricas del harness por tipo de puerta y de trabajo de la web (spec 102, RF-36 a RF-43): duración, fallidas y omitidas, caídas sin JUnit con su código nativo en hexadecimal (0xC00000FD, 0xC0000005, 0xC0000409), espera de la cola, del turno de GPU y del carril, reintentos, rojo a verde y puertas a la vez. Solo lee; una fuente que falta se nombra y no cuenta como cero. | |
| `semaforo_verticales.py` | `[--recurso JSON] [--sellos DIR] [--informe JSON] [--version REV] [--json]`: el semáforo por vertical (calibración, «Con proyecto», PIT, VAD, VNR, PIDE, pronóstico, asistente y agentes) en verde, ámbar o rojo con sus motivos, del estado y las tareas abiertas de las specs, los sellos de la aceptación y un informe de aceptación (spec 100, RF-25 a RF-32). Sale con 1 si alguna vertical está en rojo; la web lo sirve en `GET /api/estudios/semaforo`. | |
| `comparar_motores_fases.py` | `GRAFO_O_LECTURA [--lote 8] [--repeticiones 3] [--salida JSON]`: power-grid-model y OpenDSS por fases sobre la misma red y la misma demanda del oráculo (spec 082, RF-104): tiempo por flujo y por lote, desviación máxima y media de la tensión por fase en media tensión, ramas sobre el 100 % con cada motor y, con una lectura del gemelo (`gemelo_lectura_*.json`), cada motor frente a las tensiones por fase de DIgSILENT. Un grafo sin letras de fase se dice y no se resuelve por fases. De desarrollo: no se entrega. | |
| `rutas_sin_modelo.py` | Rutas de `/api` sin modelo de respuesta (spec 002, RF-38): sin opciones las lista; `--escribir` rehace `docs/architecture/rutas_sin_modelo.json`, que solo baja y conserva el motivo de cada ruta. Crea la aplicación sobre una carpeta temporal, sin DIgSILENT ni red. | |
| `build_interactive_architecture.py` | Genera la página de la arquitectura C4 interactiva desde `docs/architecture/`. | |
| `check_pf_license.py` | Qué módulos de PowerFactory permite la licencia. | PF |
| `compare_schema.py` | Cabeceras de un DGS de otra versión de PF frente a un perfil de esquema. | |
| `comprobar_entrega.py` | Comprueba lo que se entregaría según `config/entrega.json`: términos prohibidos, pesos y datos. Sin opciones mira el repositorio; con `--candidato DIR`, un paquete armado. La lista completa va fuera de git, en la ruta de `CSG_TERMINOS_PROHIBIDOS`. Sale con 0 si se puede entregar, con 2 si se rechaza y con 1 si no se pudo comprobar. | |
| `construir_candidato.py` | Arma un candidato de la entrega: `rueda` (el programa, con lo que deja entrar `config/entrega.json`), `lock` (las ruedas del núcleo con su huella) y `candidato` (todo junto, con el Python embebido y, con `--python-pf DIR`, los Python 3.9 a 3.11 de las PowerFactory 2021 a 2023 con su numpy, fijados en `config/entrega.json` por su SHA-256; spec 103, RF-6; y lo comprueba). Compile antes el front. Salida: 0 bien, 1 no se pudo armar, 2 rechazado. |
| `instalar_candidato.py` | Instala o actualiza desde un candidato (`instalar`), vuelve a la versión anterior con sus datos (`volver`), dice qué hay (`estado`) y comprueba las huellas (`verificar`). Solo biblioteca estándar: lo corre el instalador con el Python del candidato. |
| `estadistica_ordenes.py` | Estadística de las órdenes de DIgSILENT: por guion y día (n, fallos, mediana con IC 95 %, p90), fallos repetidos y, con `--corte`, contraste de hipótesis entre dos versiones (spec 081). | |
| `estado_specs.py` | Estado de las specs: numeración, tareas abiertas y RF con prueba; `--escribir` regenera `specs/README.md` y, con él, `src/convertersmartgrid/recursos/estado_specs.json` (el estado de las specs que lleva el programa instalado para su matriz estudio × motor, 100:RF-13); `--comprobar` sale con 1 si alguno no está al día (spec 033). | |
| `matriz_operaciones.py` | Matriz de operaciones del asistente derivada del código (tareas, vías directas con recibo, lecturas y huecos de las specs 026, 047 y 070 con su dueño); `--json` o `--salida <fichero>` fuera de git, y `--comprobar` sale con 1 si una operación no tiene prueba o un hueco no tiene dueño (026:RF-51). | |
| `construir_dataset_entrenamiento.py` | `[--destino CARPETA] [--output-json INFORME.json]`: importa el historial de la web y las operaciones acabadas del diario de cada espacio (anonimizadas) y construye las particiones en una carpeta nueva, sin pisar la anterior; el informe dice si está completo (200 órdenes reales, 10 episodios por proyecto) y qué falta, y cómo salen en su evaluación las acciones aprendidas del operador, sin promoverlas (spec 043, RF-14 y RF-15; spec 026, RF-49). | Ninguno |
| `pit_carga_ubicada.py` | `--red RED.txt --cargas CARGA.txt --equipos BD.txt --calibraciones workspace.json --sets sets.json --salida entradas_pit/carga_ubicada.json`: cada SED con su punto y su última demanda calibrada, y cada SET con el suyo, para que la escalera del PIT ubique una SET nueva. Solo lee la red y las calibraciones; avisa de las SED sin punto y de los alimentadores cuya cabecera no está en ninguna SET (107:RF-286). |
| `dataset_regulatorio.py` | `[--informes CARPETA] [--expedientes TRABAJO --corpus CORPUS] [--base CARPETA] [--destino CARPETA_NUEVA] [--espacios CARPETA] [--empresa-propia SIGLA] [--prueba EMPRESA …] [--alias NOMBRE=CANONICO …] [--output-json INFORME.json]`: dataset de todas las distribuidoras desde los informes mensuales de supervisión del PIT: elementos previstos y en servicio por empresa, periodo, corte y año, y los factores de frenaje; con seudónimos para Colab y partido por empresa, con las de prueba fuera del entrenamiento (spec 116, RF-18 y RF-19). Sale con 2 si no leyó ninguna fila. Sin `--destino`, actualiza la base viva `dataset_regulatorio.sqlite` de la carpeta del dataset (o de `--base`): lo nuevo entra, lo cambiado se actualiza, nada se borra; lo que no pasa la calidad queda en cuarentena y cada versión exporta Parquet, CSV, JSONL y `calidad.xlsx`. `--espacios` suma los estudios de la web con origen «conversor» (spec 116, RF-43 a RF-53). | Ninguno |
| `construir_dataset_pide.py` | Corpus PIDE universal de una empresa: `--raiz`, `--destino`, `--empresa`, `--contrato` (solo lee el expediente); `--solo-ejemplos` saca de él los ejemplos del agente por artículo, formato e informe (spec 027, RF-48 y RF-50). | |
| `antecedentes.py` | Antecedentes vigentes de PIDE, VAD y VNR: `--espacio CARPETA --registrar config/antecedentes.json [--dataset manifest.jsonl]` (con la huella de cada fichero, sin copiarlo; dice cuál está ya en el dataset PIDE), `--listar` (vigencia y huella comprobada), `--cartera LIBRO [--hoja H] [--total-control N]`, `--reproducir PROPUESTA.json [--salida JSON]` (obras del conversor frente a las del PIDE aprobado, cada diferencia con su causa), `--comparar CIFRAS.json --entregable vad\|vnr [--causas JSON] --salida LIBRO.xlsx` y `--episodios ALMACEN` (las obras como episodios de los agentes) (spec 116; 072:RF-77 a RF-86). | Ninguno |
| `historia_pit.py` | `--carpeta CARPETA --salida CARPETA [--siglas JSON] [--catalogo JSON] [--paginas CACHE] [--principal SIGLA] [--area N] [--tarea pit\|vad] [--solo observaciones,clientes,alternativas]`: une en tres libros lo que dejaron todos los PIT: las observaciones del regulador, los clientes de los F-100 año por año y las alternativas con su costo y la elegida. La salida lleva nombres de clientes: fuera de git (spec 107). | |
| `corpus_regulatorio.py` | `--carpeta CARPETA [--catalogo JSON] [--resumen] [--output-json INFORME.json]`: baja los documentos publicados de PIT, VAD, VNR y PIDE de todas las empresas a una carpeta fuera de git; lo ya bajado con su huella no se vuelve a pedir y una descarga cortada sigue desde su último byte. `--resumen` dice qué empresas y periodos hay sin usar la red (spec 116). | |
| `expedientes_corpus.py` | `--corpus CARPETA [--trabajo CARPETA] [--temporal CARPETA] [--siglas JSON] [--ocr] [--limite N] [--output-json INFORME.json]`: lee cada fichero del corpus regulatorio y cada fichero de cada comprimido (también anidados) en una carpeta temporal fuera de la nube, por el lector que ya tiene el conversor, y deja su lectura reanudable por huella; los que no se abren salen con su causa. Luego `dataset_regulatorio.py --expedientes` los lleva a la base viva del dataset (spec 116). Código 3: quedan ficheros pendientes. | |
| `catalogo_obras.py` | `[--base BASE] [--listar] [--importar] [--cartera CARPETA] [--madrl CARPETA] [--excel LIBRO.xlsx]`: el catálogo único de obras: cuántas hay por tabla y clase, las aplicadas de todos los espacios, las carteras del PIDE y los F-300/400 del PIT, el paquete de los MADRL de obras para Colab (solo las obras con acción, sin repetir, con su `resumen.json`) y el libro Excel (spec 118, RF-37 a RF-41 y RF-49). | Ninguno |
| `medir_director.py` | `[--modelo NOMBRE] [--sin-rag] [--output-json INFORME.json]`: mide al director de los agentes con el Ollama local y el RAG del asistente sobre cada punto del flujo en cada modo; dice cuántos planes fueron válidos a la primera, tras corregir y por la secuencia, y la tasa de tareas válidas. Sale con 0 si llega al 99 %, 1 si el modelo no respondió a ningún estado y 2 si no llega (spec 114). | |
| `entrenamiento_remoto.py` | `opciones`; `preparar --familia F --dataset CARPETA [--drive CARPETA]`; `traer [--drive CARPETA] [--destino CARPETA]`: entrenar en Colab Pro como opción del local (spec 113). Deja el paquete en Google Drive de escritorio (o `CSG_DRIVE_COLAB`) sin datos crudos ni sellados, da el enlace del cuaderno `notebooks/ConverterSmartGrid.ipynb` en la revisión exacta y trae los candidatos que cuadran, sin activarlos, con la orden de su puerta local. `informe [--candidatos CARPETA] [--paquetes CARPETA] [--salida CARPETA] [--remuestras 1000]` vuelve a calcular aquí el estudio completo de la corrida (`informe_colab.html` e `informe_colab.json`), el mismo que deja la última celda del cuaderno (spec 113, RF-35 a RF-49). `ajustes [--drive CARPETA]` deja en Drive `ajustes_colab.json`, los lotes de una GPU grande y los topes de épocas de cada familia que aplica el cuaderno a los paquetes de una revisión que aún no los trae; `preparar` también lo deja con cada paquete (spec 113, RF-74, RF-75). | Ninguno |
| `benchmark_anonimo.py` | `--red --carga --equipo --destino` (más `--dataset-089`, `--evaluacion`, `--perfil`, `--tolerancia`, `--carpeta-semilla` y `--geometria-publica`): benchmark anonimizado y reproducible de una red, en local (spec 112). Seudónimos con una semilla secreta que se queda en la carpeta local, series del 089 si se dan, y su manifiesto; no publica nada por su cuenta. Con series, la prueba de cada cohorte se sella antes de que el backtest elija método (su huella va al manifiesto) y el informe con todos los métodos, también los que pierden contra la base, queda en `--evaluacion` (por defecto, `<destino>_evaluacion`), de uso local; si las series no dan para separar una prueba, se avisa y el benchmark sale igual. `--publicable` (con `--agrupar RED CARGA EQUIPO` por cada otra red de la entrega) emite en cambio la red sintética publicable, solo con los recuentos y cuantiles agregados; si la entrega no junta 5 alimentadores y 500 tramos, no se emite (código 2). | |
| `interempresa_loco.py` | `preparar-vnr --copia COPIA.bak --destino CARPETA [--catalogo XLSX]` (restaura la copia de SQL Server del paquete público de una empresa y deja su `red_vnr.json`, sin export CYMDIST; las fichas que la copia no trae, del catálogo universal, que solo se lee); `vnr` o `pronostico`, con `--empresas CARPETA --salida INFORME.json` (`--umbral` y `--tolerancia` en `vnr`, `--margen` en `pronostico`): deja una empresa fuera cada vez, una subcarpeta por empresa, y dice si lo aprendido de las demás vale para la retenida; con menos de 3 empresas, «NO DEMOSTRADA». Sale con 0 si está demostrada y con 3 si no, con el informe escrito en los dos casos (spec 112). | |
| `benchmark_escala_web.py` | `[--tamanos 10 50 200] [--repeticiones 30] [--salida escala.json]` (más `--semilla`, `--tramos`, `--cargas`, `--tope` y `--dibujo CARPETA`; `--solo-enlazar` con `--salida` y `--dibujo` enlaza sin medir): escala de la web y su API con redes sintéticas, sin datos de ninguna empresa (spec 112). Cada tamaño en un proceso propio: carga de la red, p50 y p95 de las peticiones que hace la pantalla (la primera llamada aparte), tamaño de cada respuesta, memoria pico del proceso y el commit con que se midió. El dibujo de la pantalla necesita navegador y queda «no medido», salvo con `--dibujo`: cada tamaño se enlaza con el `dibujo_<N>.json` de `frontend/e2e/escala_dibujo.mjs` medido con el mismo commit y la misma red. En local, sin DIgSILENT ni red; la de 200 tarda, se corre aparte de la suite. | |
| `vnr_publico_empresa.py` | `--empresa NOMBRE --destino CARPETA` (`--plan` dice qué bajaría sin bajar nada; `--catalogo` usa otro catálogo): baja bajo demanda el paquete VNR-GIS vigente de una empresa tal como lo publica Osinergmin, a una carpeta fuera del programa, para contrastar la geometría pública con la de un benchmark (spec 112). | |
| `convertir_grupos_mdb.py` | Varios alimentadores de una base en un DGS, importado y con flujo. | PF |
| `fidelidad_seleccion.py` | Que una selección pase entera del TXT al modelo y al DGS. | |
| `linea_base_dgs.py` | Línea base de DGS antes de una reorganización, y comparación después. | |
| `costos_cruce.py` | Mide cuánto de una red convertida encuentra costo en el SICODI público y nombra lo que no (spec 072). |
| `corpus_redaccion_pide.py` | Revisión humana del corpus PIDE que enseña a redactar: lista lo pendiente, registra decisiones con su revisor y su origen (`--origen` humano o maestro, o el de un `decisiones.json`), exporta lo aprobado, marcado con su origen, sin cifras ni nombres (`--catalogo`) y lo sella para `asistente_qlora.py` (`--sellar`), que lo entrena con su propio prompt (spec 072, RF-19, RF-48 a RF-51). Con `--sellar NUEVO --anterior SELLADO` el sellado nuevo conserva la partición de cada documento que ya estaba sellado y declara a cuál sustituye. El sellado no lleva rutas del equipo: la de los fragmentos queda en `.procedencia_local.json`, que no sale (072:RF-69, RF-70). `--construir-catalogo SALIDA.json [--vocabulario VOCAB.json] [--empresa NOMBRE|@FICHERO] [--clientes LIBRO_O_CARPETA] [--lugares FICHERO]` junta el catálogo de nombres del espacio (empresa del perfil y la indicada, vocabulario del asistente, clientes de los libros y lugares con patrones) y deja al lado `SALIDA.json.resumen.json`, sin nombres, con su recuento y su huella (072:RF-73 a RF-76). |
| `corpus_conocimiento.py` | Corpus de conocimiento del asistente para la H100 de Colab (spec 072, RF-89 a RF-101). `construir --destino CARPETA [--espacios CARPETA] [--fecha AAAA-MM-DD] [--output-json JSON]` junta la biblioteca normativa entera y los estudios elaborados de los espacios de la web (PIT y sus módulos, PIDE, CAPEX, obras de la escalera y VNR con el SICODI), los limpia, tokeniza con la base fijada y parte; deja `colab/` (entrenamiento, validación, manifiesto e informe de calidad, con seudónimos) y `local/` (prueba y examen); sin una de las siete fuentes no deja nada y dice cuál falta (código 1). `indexar [--espacios CARPETA]` deja la instantánea de estudios que lee el índice del asistente. `examinar --dataset CARPETA --salida JSON (--respuestas JSON | --modelo-ollama MODELO)` es la puerta local: aprueba con el 80 % de citas de norma y numeral correctas (0 aprobado, 1 rechazado, 2 error). |
| `madrl_entrenar.py` | Entrena el control MaskablePPO del piloto MADRL y lo compara con la escalera y NSGA-II; dependencias en `requirements-madrl.txt`. `--parametros P.json` lee los límites y costos del perfil (los de MASAC; sin él, `--tension-min` y los demás sueltos), y `--tasa`, `--epocas`, `--gae-lambda`, `--recorte-gradiente`, `--evaluar-cada` y `--paciencia` ajustan la PPO y su parada temprana (spec 074, RF-15 a RF-17); `--minilotes` (4), `--ocultas` y `--cabezas` (32 y 2 en la CPU; 128 y 4 en Colab) y `--metricas M.csv`, una fila por iteración (074:RF-28 a RF-33). Con `--episodios CARPETA` la política imita antes las obras de la escalera medidas por DIgSILENT (`--epocas-imitacion`, 114:RF-56). Con `--politica gatv2 --modelo-salida CARPETA` deja los pesos y su manifiesto para `madrl_puerta.py` (spec 074). |
| `madrl_puerta.py` | `aplicar --modelo CARPETA --no-vistos G.json... --dispositivo cuda --salida CARPETA [--espacio ID --proyecto PRUEBA…]`: sella la separación entre lo visto y lo no visto antes de medir, mide NSGA-II y la política en cada red no vista y decide «pasa» (sale con 0 y, con proyecto de prueba, deja `orden_confirmacion.json`) o «archivar» (sale con 3 y deja `ARCHIVADO.json`, sin integrarlo en el flujo); con `--instalar`, la que pasa queda como la política de obras del modo sombra de la web (114:RF-58). `confirmar --orden FICHERO [--url]`: la ejecuta por la web (obras, simular y aplicar) solo en un proyecto «PRUEBA…» (spec 074). |
| `masac_agente.py` | `juguete [--semilla N --episodios E --salida J.json --modelo-salida CARPETA]`: entrena MASAC en CPU en una red sintética de un alimentador y lo compara con el azar, la escalera, NSGA-II y la PPO GATv2 de la 074, medidos igual en máxima y valle (sale con 3 si no supera al azar). `comprobar-api [--deps CARPETA]`: pasa `parallel_api_test` de PettingZoo al entorno, con `requirements-madrl.txt` instalado aparte. `sombra --grafo G.json --modelo CARPETA --registro CARPETA` y los límites y costos: propone junto a la escalera sin aplicar nada, con la explicación de cada decisión, y lo deja en `experiencia.jsonl` (spec 114). `entrenar --grafo G.json --parametros P.json --episodios E --semilla N --dispositivo cpu|cuda --modelo-salida CARPETA`: la orden de Colab, sin poner la política en uso (con cuda y sin GPU, código 3; 114:RF-24, RF-25). Admite cada hiperparámetro de `ConfigMASAC` (`--tasa-actor`, `--tau`, `--ocultas`, `--lote`, `--memoria`, `--entropia-objetivo`, `--recorte-gradiente`…) y `--evaluar-cada` con `--paciencia` para guardar la mejor política y parar al converger (114:RF-30 a RF-32). `examinar --modelo CARPETA --grafo G.json --parametros P.json [--instalar CARPETA]`: la puerta local frente a la escalera y NSGA-II; si pasa, queda en esa carpeta con la anterior guardada (código 4 si no pasa; 114:RF-26, RF-27); desde el 2026-12-03 la web propone las obras con MAPPO-GAT (`tools/madrl_puerta.py aplicar --instalar`, 114:RF-55 a RF-58). `transferencias --grafo G.json --parametros P.json --alimentadores A B [C] --episodios E --semilla N [--acciones todas] [--metricas M.csv]`: MASAC en las transferencias entre 2 o 3 alimentadores, de un sistema o de dos por su SET, frente a la mejor combinación recorridas todas (código 4 si acierta la referencia; 114:RF-59 a RF-62, RF-67). `entrenar` y `transferencias` dejan con `--metricas` una fila por episodio (114:RF-66). |
| `agente_operacion.py` | `preparar`, `entrenar`, `examinar` y `referencias`: el agente que opera el conversor (spec 114). `preparar` saca del registro de trabajos de la web solo módulo, estado, síntoma y segundos; `entrenar` es la orden que corre Colab; `examinar` es su puerta local, en encargos que no entrenó y frente a dos reglas. No toca DIgSILENT. |
| `medir_mejora.py` | Registra una corrida de «Con proyecto» y compara dos métodos o versiones: tiempo, recursos, obras, normas y contraste de hipótesis (spec 087); `dominio`, si la PINN decidiría con la regla anterior y con la de 071:RF-2 en cada red (071 T5). | |
| `madrl_obras.py` | Mide la escalera, NSGA-II y la fidelidad del entorno sobre una red del búfer de episodios (spec 074). |
| `proyeccion_mercado.py` | Compara métodos de proyección anual contra lo ocurrido con el Formato 01 (spec 072). |
| `proyeccion_anual.py` | Pronostica todos los años de un estudio del PIDE con el mejor modelo por métricas y escribe proyección y evaluación; construye el Formato 01 con la cabecera si la empresa no lo tiene (spec 031). `--exogenas CARPETA` y `--exogenas-anuales REGISTRO --region REGIÓN` (sin ellas, las del perfil con `--perfil`): las mismas exógenas que el pronóstico de 15 minutos (089:RF-127). |
| `clima_publico.py` | `--latitud --longitud --desde --hasta --salida CSV`: la temperatura horaria del punto, del archivo público de Open-Meteo, para el pronóstico; sale con 2 si la salida `clima_publico` está apagada o el servicio no responde tras tres intentos (spec 089, RF-126). |
| `exogenas_f104.py` | `--declaracion JSON --libros CARPETA --salida XLSX [--descargar] [--comparar F-100]`: el PBI, la población y la tarifa real del F-104 desde los libros del INEI y las ventas por departamento declaradas; el libro que deja se carga como fuente «Exógenas» del F-100 (spec 107, RF-336 a RF-338). |
| `lanzar_pronostico_pide_gpu.py` | El pronóstico del PIDE en la GPU en un paso, con las redes compitiendo y 5 y 30 años por defecto; delega en `proyeccion_anual.py` (spec 031, RF-17). |
| `entrenar_alimentadores_gpu.py` | Una red de pronóstico por alimentador, uno tras otro en la GPU; retoma los ya entrenados y no promociona modelos (spec 089, RF-89). |
| `pide_pf.py` | Cada año del horizonte del PIDE en DIgSILENT con la demanda escalada y el diagnóstico de la norma; no deja nada en el proyecto (spec 024, T13). La web lo lanza desde `POST /api/workspaces/{id}/pide`, que además propone, prioriza y aplica solas las obras que se construyen sin diseño. | PF |
| `actualizar_red_pf.py` | Actualiza por diferencias la red base de un proyecto ya importado con el DGS de una conversión más nueva de la misma fuente, sin reconvertir ni perder los cambios del operador; la web lo lanza con `POST /api/workspaces/{id}/powerfactory/actualizar-red` y `sistema_web.py` sin `--reconvertir`, que después recalibra solo los alimentadores que cambian (spec 022). | PF |
| `catalogo_pf.py` | Genera el catálogo de las clases de DIgSILENT del conversor (`src/convertersmartgrid/recursos/pf_catalogo.json`) desde los extractos de su documentación; `--leer-digsilent` añade la descripción y la unidad de cada atributo que da DIgSILENT (spec 115). | PF opcional |
| `trasladar_operador_pf.py` | Lleva a «Sin proyecto» de un proyecto reconvertido los bancos y los tramos (tipo y cables en paralelo) que el operador cambió en el proyecto anterior de la misma red, en los mismos nodos; la web lo lanza con `POST /api/workspaces/{id}/powerfactory/trasladar-operador` y `sistema_web.py --trasladar-operador <escaneo.json>` antes de calibrar (spec 028). | PF |
| `escanear_alimentador_pf.py` | Escanea en DIgSILENT, sin cambiar nada, los generadores (centrales), bancos, variaciones y cargas cambiadas a mano de cada alimentador antes de recalibrar; la web lo lanza con «Escanear en DIgSILENT» (`POST /api/workspaces/{id}/powerfactory/escanear`, spec 028). | PF |
| `fases_del_grafo.py` | `--grafo GRAFO --dgs DGS --salida SALIDA` pone las letras de fase a un grafo del gemelo leído sin ellas, desde el DGS de su misma conversión, sin abrir DIgSILENT; lo que no se empareja se cuenta, nunca se inventa (082:RF-19, 114 T48). |  |
| `ubicacion_cargas_pf.py` | Lee en «Con proyecto», sin cambiar nada, dónde está conectada hoy cada carga nueva: el nodo de media, la línea de enlace y su GPS, también de las variaciones `Carga_…` que la web no tiene (`--plan`, `--output-json`). La web lo lanza con «Actualizar desde DIgSILENT» (`POST /api/workspaces/{id}/mapa-cargas/digsilent`) y compara con lo guardado (spec 017, RF-124). | PF |
| `transferencia_operador_pf.py` | Lee en DIgSILENT, sin cambiar nada, las transferencias de carga que hizo el operador entre los alimentadores de un proyecto: SED, kW, bancos, lo que las une y el punto abierto (`--plan`, `--output-json`). La calibración y el escaneo usan su módulo para calibrar con la red de la fuente y restituirla al terminar (spec 098). | PF |
| `transferencia_definitiva_pf.py` | Traslada para siempre una parte de un alimentador a otro (`--plan traslado.json`): crea la línea de unión en su propia variación, abre el corte en los tres casos, pone a las cargas la etiqueta de su alimentador nuevo y comprueba que todo converge; si algo no se cumple, lo deja como estaba. Con `--registro ESPACIO` lo anota para que la calibración lo tenga en cuenta. | PF |
| `informe_web.py` | Repite por la web un informe de estudio o de factibilidad con el `.plan.json` que la página dejó junto al Word (`--espacio ID --plan RUTA [--salida CARPETA]`); descarga el Word y dice sus huecos (spec 017, RF-105; paso 4.4). | Web |
| `set_nueva_operacion_pf.py` | `--plan PLAN.json --output-json INFORME.json`: adaptador del trabajo web `/pf/obras/set-nueva/operacion`. Diagnostica, evalúa temporalmente o aplica refuerzos y `salidas` sobre una SET existente, con escenario copiado y variación por obra. `conciliar_fases=true` alinea las fases con P/Q nominales sin reducir los totales ni cambiar su reparto relativo; guarda antes/después. Aplicar exige ambos flujos conformes y relectura, y captura los cuatro flujos de referencia (spec 063, RF-36 a RF-38). | DIgSILENT |
| `restitucion_pf.py` | `--plan PLAN.json --output-json INFORME.json`: orden del servidor para la aceptación de la restitución (`accion`: `copiar`, `alterar_y_fallar`, `leer`, `borrar`). Solo altera o borra copias `PRUEBA064_*` (spec 064, T7). | DIgSILENT |
| `aceptar_restitucion_pf.py` | `--origen PROYECTO --out EVIDENCIA.json [--carpeta CARPETA]`: copia el proyecto, manda una orden que altera el estado y falla y otra que lo lee, por el camino de la web, y borra la copia; sale con 0 solo si el servidor restituyó (spec 064, RF-5 y RF-6). | DIgSILENT |
| `aceptacion_nativa.py` | `--espacio ID --proyecto P --alimentador F --planes CARPETA --evidencia CARPETA [--perfil PERFIL.json] {obras --barra B --q-kvar Q \| protecciones \| veredictos}`: evidencia nativa de las T4 de las specs 044, 045, 048 y 049. `obras` define y aplica un banco en «Con proyecto» por la web, relee los cuatro casos en procesos nuevos de `digital_twin_snapshot_pf.py`, retira la obra con `obras_pf.py --retirar-obras` y lo relee; `protecciones` comprueba las capacidades por la web. Deja cada fichero con su SHA-256 y los veredictos en `aceptacion_nativa.json`; las pruebas `tests/test_*_nativa*.py` y `tests/test_gemelo_fisico_nativo.py` los recalculan con `CSG_EVIDENCIA_NATIVA`. No abre DIgSILENT por su cuenta. | DIgSILENT |
| `aceptacion_version.py` | `--version HASH --salida CARPETA [--matriz config/aceptacion/matriz.json] [--desde CASO] [--solo ID,...] [--variables VARS.json] [--sellos CARPETA]`: aceptación de una versión con la matriz de casos (spec 100); aceptada, deja el sello de la versión con el que la web da por validados sus estudios. `--sellar INFORME.json [--variables VARS.json]`: sella un informe ya corrido si todos sus casos se aceptaron sobre su revisión. Corre cada caso en serie como el operador, relanza lo recuperable, deja `informe.json` y un informe por caso; sale con 0 si la versión queda aceptada, 1 si no, 2 si la matriz no vale y 3 si otra aceptación viva tiene la misma `--salida` (100:RF-14). Los datos de la empresa van en `--variables` o en el entorno, nunca en la matriz. | DIgSILENT y web |
| `mudar_carpeta_principal.py` | `[--destino CARPETA] [--aplicar] [--informe FICHERO.json]`: muda la carpeta principal del entorno de desarrollo a `ConverterSmartGrid` (spec 058). Sin `--aplicar` solo da el plan en JSON y lo que lo impide; con él renombra, repara los worktrees, vuelve a apuntar sus uniones, reinstala el `.venv` sin red y cambia la ruta en `config/`, en las variables del usuario y en los accesos directos, que pasan a «ConverterSmartGrid (desarrollo)». Sale con 0 si todo queda bien y 1 si no; nunca muda con un programa corriendo desde la carpeta. | Git y el `.venv` |
| `informe_casos_guardados.py` | `--plan PLAN.json --salida INFORME.docx`: reproduce una evaluación de tres casos desde seis flujos nativos ya guardados por la web. Exige el mismo proyecto y cobertura completa, reutiliza el escritor Word y entrega JSON y CSV de barras/equipos. No abre DIgSILENT (spec 063). | Informes |
| `reproducir_informe.py` | `INFORME.docx|INFORME.json [--carpeta DIR] [--json SALIDA.json]`: revisión técnica de un informe emitido (estudio, «Con proyecto», factibilidad o resúmenes). Regenera el Word y su libro desde el sobre de su JSON par con los mismos generadores y dice si coincide, qué difiere y por qué, o qué falta; sale con 0, 2 o 1. No abre DIgSILENT ni toca lo emitido (spec 086, RF-170 a RF-173). | Informes |
| `hojas_diagrama_pf.py` | Compara en DIgSILENT la hoja de cada diagrama de un proyecto con sus gráficos y conectores, y dice su formato, su orientación y si todo cae dentro. Solo lee, salvo con `--corregir`, que pone su hoja a los diagramas que se abren en blanco o la agranda, y `--completar`, que dibuja los nodos, líneas, SED y bancos sin símbolo (`--proyecto`, `--carpeta`, `--corregir`, `--completar`, `--output-json`; spec 022, RF-93 y RF-144 a RF-147). | PF |
| `pf_proyectos.py` | Proyectos de la carpeta de importación y sus alimentadores (paso 1 de 7.ter). | PF |
| `powerfactory_acceptance.py` | Puerta de aceptación: importa un DGS y lo valida (sección 5). | PF |
| `prueba_representacion.py` | Red, cargas y SED del TXT en una sola hoja de PowerFactory. | PF |
| `reentrenar_modelos.py` | Coordinador de familias y verificación de informes; `run --qlora-decision decision_ajuste.json` pasa la decisión de `decidir_ajuste` a la etapa QLoRA y `run --qlora-experimento-autorizado ID` el experimento autorizado (043:RF-17, 047:RF-68); `run --config RUTA --validar-config` valida el contrato sin entrenar; `verify --report RUTA --fail-on-incomplete` rechaza familias ausentes o sin entrenamiento acreditado. La reapertura correcta en CUDA de cada familia y la campaña integral siguen pendientes en spec 043 T9. | GPU para entrenar |
| `unir_dataset_lenguaje.py` | Spec 050, T7. `--origen DATASET_V2` (repetible) `--destino CARPETA_NUEVA` une datasets en uno, con el particionador existente; si un registro cambiaría de partición, no escribe nada. |
| `preparar_ciclo_aprendizaje.py` | Spec 050, T6. `--salida CARPETA_NUEVA --dataset D --observaciones JSONL --vocabulario V --twin BUFER --cabeceras LIBRO --llm-dataset CORPUS --casos-evolutivos CASOS --zona-horaria Z --cadencia-min N --horizontes H` escribe `procedencia.json`, `contexto_ciclo.json`, `cuarentena.json`, `vista_twin/` y `preparacion.json`, con las órdenes `congelar` y `ciclo --solo-preparar` listas y una sola copia. Solo lee las fuentes. Lo que no tiene procedencia demostrable va a cuarentena con su motivo; `--complemento` declara por proyecto `year`, `period`, `criterio_fijas` y `profile_hash`, que los episodios no traen, y nunca sustituye lo que el episodio dice. `--espacios RAIZ --perfil P --declarado-por RESPONSABLE` lo genera desde la última calibración de cada proyecto y el perfil vigente; `--proyecto-series P` vincula las series del libro al último caso base de ese proyecto y `--proyecto-casos P` arma casos evolutivos con sus escaleras, diciendo el parámetro que falte. La salida contiene datos de la distribuidora: fuera de git. Plan del ciclo (050:RF-32 a RF-35): `--solo-preparar --almacen <_asistente> --salida CARPETA_NUEVA --plan-salida <ruta>/plan.json --workspace-id ESPACIO --familias F1,F2 --tiempo-s S --memoria-gib G [--sin-gpu] [--raiz R]` toma del almacén lo no declarado (`dataset/`, `ejemplos.jsonl`, `informes.jsonl`, `vocabulario.json` y `../_digital_twin`), escribe los manifiestos en `--salida` y valida el plan con `validar_plan_ciclo`: familias, fuentes con su huella (`datasets`), puertas por familia y la matriz de las siete familias con estado `listo_para_preflight` o `bloqueado_por_datos` y su motivo. Solo con nada pendiente escribe el plan, y solo en `--plan-salida` (código 0); si falta algo imprime la lista entera en palabras del operador y no escribe plan (código 2). No congela instantánea ni entrena; un dataset de otro esquema bloquea sus familias y se nombran las versiones v2 que haya al lado, sin escoger ninguna. Preparación automática (050:RF-36 a RF-41), la que lanza la vigilancia de la web cuando falta el plan: `--automatico --almacen <_asistente> --salida CARPETA_NUEVA --plan-salida <ruta>/plan.json [--workspace-id ESPACIO] [--perfil P] [--informe INFORME.json]` usa el espacio dado o el guardado más recientemente, reconstruye un dataset v2 en `CARPETA_NUEVA/dataset_v2` sin escribir en el almacén, toma el libro de cabecera del espacio, las escaleras de sus proyectos y `corpus_llm/` del almacén si existen, aplica el presupuesto por defecto (4 h, 6 GiB, con GPU) y omite del plan las familias sin datos, con su motivo en `omitidas`; escribe además `plan.automatico.json` junto al plan. |
| `rellenar_identidad_043.py` | Spec 086, RF-120. `--twin BUFER [--espacios RAIZ] [--perfil P]` dice, en seco, qué identidad 043 (periodo y criterio de fijas de la última calibración del proyecto anterior al episodio, del búfer o de los espacios, y la huella del perfil vigente) rellenaría a cada episodio grabado sin ella, de dónde la saca y por qué no la de los demás. `--aplicar --declarado-por RESPONSABLE` la escribe en `identidad_043.jsonl` del búfer, sin tocar `objetos/` ni el índice; `preparar_ciclo_aprendizaje.py` la combina con el objeto y nunca sustituye lo que el episodio dice. | |
| `aprendizaje_continuo.py` | Ciclo común de la spec 050. `congelar --contexto HASH_O_EXPERIMENTO_O_MANIFIESTO --fuente nombre=ruta ...` copia y verifica lo que el ciclo consume. Para varios proyectos, el manifiesto de `crear_contexto_ciclo` conserva el mapa de identidades a huellas 043 y su huella agregada (instantánea v2); las capturas individuales v1 se siguen leyendo. `ciclo` además ejecuta, sobre esas copias, las etapas de `reentrenar_modelos.py` (`--familias`, `--politica-hash`, `--tiempo-s`, `--memoria-gib`, `--sin-gpu`), una vez por instantánea; `estado` muestra las siete fases con versiones y motivos; `cancelar --clave CLAVE` corta un ciclo en curso; `revertir` vuelve al conjunto anterior. Un bloqueo sale con código 2 y queda en `bloqueos.jsonl`. Opción común `--raiz`. | GPU solo con `ciclo` |
| `preparar_upstream_ia.py` | Clona revisiones fijadas en `docs/candados/UPSTREAM_IA_LOCK.json`; `--verificar` comprueba las copias sin descargar. Opciones `--catalogo`, `--destino` y `--output-json`. No instala dependencias ni ejecuta terceros; ver retirado el 2026-11-24, en git: `git show 2fd22a65:docs/REUSO_GITHUB_IA_2026-10-31.md`. | |
| `asistente_ordenes_reales.py` | `extraer [--almacen RUTA] [--claude RUTA] [--codex RUTA] [--raiz-proyecto RUTA]` reúne las órdenes reales en `maestro_real/textos.jsonl`; `exportar [--almacen RUTA]` crea `maestro_real/revision.xlsx` con las etiquetas del maestro; `importar [--almacen RUTA] [--excel RUTA]` anota en `ejemplos.jsonl` solo lo que el operador marcó; `revisar-maestro --entrada JSONL [--almacen RUTA]` sella en `maestro_real/revisadas_047/` las órdenes revisadas una a una por un revisor de origen `maestro`, con su motivo: prueba aparte, nunca entrenan ni son humanas (047:RF-62, RF-63). En pantalla, solo recuentos. |
| `asistente_modelo_provisional.py` | `ver` da el modelo en uso y las cifras del último candidato; `poner --candidato ID --decidido-por QUIEN --motivo TEXTO [--fecha F]` pone en uso, por decisión del usuario, un candidato que no pasa las puertas, sin aprobarlo: sigue rechazado y cada plan espera su confirmación; `volver` regresa al modelo anterior (spec 085, RF-26 a RF-33). | |
| `asistente_destilar.py` | `preparar --destino RUTA [--por-familia N]` crea el corpus; `entrenar --dataset RUTA --destino NUEVA_RUTA [--semillas 11,23,37] [--epocas 24] [--registro RUTA]` compara supervisado/destilado; `verificar --modelo RUTA` recarga pesos; `ensayar --modelo RUTA [--ollama MODELO_LOCAL] --output-json RUTA` prueba intérprete y plan con alumno o agente híbrido. No activa el candidato ni escribe en PowerFactory. La cola de la web usa `asistente_entrenar.py --integral`. Ver retirado el 2026-11-24, en git: `git show 2fd22a65:docs/DESTILACION_AGENTE_2026-10-31.md`. | GPU al entrenar/verificar/ensayar |
| `aceptar_agente.py` | `preparar --dataset CORPUS --destino NUEVA_RUTA [--publicar]`; `seleccionar --dataset CORPUS --destino NUEVA_RUTA --modelos NOMBRES`; `evaluar --corpus PROPUESTAS --dataset CORPUS --seleccion SELECCION/resultado.json --modelo NOMBRE --destino NUEVA_RUTA [--publicar]`; `preparar --revisadas-maestro CARPETA_SELLADA` copia el conjunto del maestro, que `evaluar` mide aparte de las humanas y del que deja `decision_ajuste.json` para `asistente_qlora.py --decision` (047:RF-64, RF-68). Las opciones `--dos-etapas` y `--sin-pensamiento` deben coincidir con selección. En Windows requiere 0,5 GiB físicos y 6 GiB comprometibles; sin ese contador exige 4 GiB físicos. Al terminar descarga de GPU solo su modelo. Publicar actualiza el informe que lee la web; no activa pesos. | GPU local mediante Ollama |
| `preparar_modelos_ia.py` | `--output-json RUTA` audita el catálogo local; `--descargar` obtiene los pesos faltantes y `--backend huggingface` o `ollama` limita el proveedor. Verifica revisión, tamaño y SHA-256; devuelve código 2 si falta algún modelo. No activa candidatos ni ejecuta código remoto. | Red solo al descargar |
| `run_one_study.py` | Trabajador de un estudio en su propio proceso (sección 8). | PF |
| `run_powerfactory_gate.bat` | Atajo de `powerfactory_acceptance.py` con el intérprete de PF (sección 5.3). | PF |
| `show_pf_diagram.py` | Abre en DIgSILENT el diagrama de un alimentador (`--feeder`). | PF |
| `sistema_web.py` | Un sistema eléctrico de punta a punta por la web abierta: convierte por sistema, importa, busca la máxima por barra de SET y calibra el sistema entero; retoma lo hecho (spec 022, RF-56). No empieza, y sale con 1, si otro `sistema_web.py` vivo tiene el mismo `--espacio` (100:RF-15). | Web + PF |
| `suite_por_tandas.py` | La suite nocturna por tandas, en un proceso separado de la web; registra siempre su resultado o «interrumpida» (081:RF-37 a RF-41). `--separar` la lanza aparte; `--correr` corre las tandas en este proceso. | Sin PF |
| `suggest_line_type_aliases.py` | Propone alias para tipos de línea sin ficha en el catálogo. | |
| `validar_totalidad_vnr.py` | Cruza con consultas propias a la base restaurada lo que lista la web de una copia VNR-GIS (`--espacio`, `--web`): salidas, tramos y SED; error si algo no cuadra (Spec 080). | Web |
| `verify_architecture_links.py` | Comprueba los enlaces del espacio Structurizr (`docs/architecture/workspace.dsl`); necesita internet. | |
| `verify_interactive_architecture.mjs` | Comprueba en el navegador la página de la arquitectura C4 que genera `build_interactive_architecture.py` (Node.js). | |
| `verificar_pf.py` | Convergencia del proyecto con lo activo (paso 3.0 de 7.ter). | PF |

Documentos relacionados: `docs/POWERFACTORY_ACCEPTANCE.md` (detalle de la puerta de
aceptación), `README.md` (instalación y arquitectura) y `CODIGO_FUENTE.md` (índice).

### Trabajadores de aprendizaje y candidatos (043, 046, 047, 048 y 060)

Cada orden admite `--help` sin cargar modelos. Sus informes distinguen un candidato
guardado, un bloqueo de datos y un error de recursos; terminar el cálculo no activa pesos.

| Herramienta | Uso y resultado |
| --- | --- |
| `digital_twin_temporal_entrenar.py` | `--cabeceras LIBRO --zona-horaria ZONA --raiz DIRECTORIO --output-json INFORME` ajusta GRU con observaciones sin imputar. `--hoja NOMBRE` es repetible; `--desde ISO --hasta ISO` fija un intervalo inclusivo/exclusivo antes del ajuste. `--codigos A,B` selecciona columnas de un libro ancho y no se combina con `--hoja`. `--semillas 11,23,37,53,71 --epocas 40` fija el presupuesto. `--reabrir CANDIDATO --raiz DIRECTORIO --output-json OTRO_INFORME` comprueba pesos y predicción en otro proceso. Con `--comparar`, `--sin-publicar` registra el candidato y conserva el modelo en uso para su publicación conjunta (050). |
| `asistente_embeddings.py` | `entrenar --dataset DATASET --destino DIRECTORIO` ajusta E5 con pares de entrenamiento trazables; `evaluar --help` describe el ensayo independiente. No acepta consultas supervisadas repetidas como prueba ni promueve automáticamente el encoder. |
| `asistente_comparar_revision.py` | `--solo-conjunto` comprueba sin Ollama los casos declarados de `docs/evaluaciones/047/REVISION_ROLES_CASOS_047.json`, o los de `--conjunto CASOS.json` (el de la T8 es `docs/evaluaciones/047/REVISION_ROLES_CASOS_047g.json`, declarado el 2026-11-22; del `047b` al `047f` ya se midieron); un conjunto con otra huella o sin huella declarada no se mide, y la huella va al informe (047:RF-43). `--modelo NOMBRE [--conjunto CASOS.json] --salida INFORME.json [--tokens N]` compara rol único y cuatro roles con Ollama local, en su turno de GPU: errores hallados, tokens, el tope (por omisión 1024), la intervención más larga y cuántas llegaron al tope, latencia, por qué no se reconoció cada respuesta y lo que devolvió el modelo (047:RF-47), y cuántas contradicciones descartó el código (por coincidir sus dos valores, no estar en la propuesta o en la fuente, o tener otra base) y cuántas decisiones recalculó (047:RF-48 a RF-56), y en cuántos casos el coste que calcula el código no cuadra (047:RF-77); una salida existente no se repite (047 T3). Solo mide. |
| `asistente_evaluar_rag.py` | `--solo-conjunto` comprueba sin GPU ni modelos que las preguntas sintéticas anclan en el índice. `--datos CARPETA --salida docs/evaluaciones/047/EVALUACION_RAG_047.json` mide BM25, híbrido y los rerankers fijados con el mismo conjunto sellado, en CUDA y bajo su turno de GPU; el reranker solo entra si la decisión del informe lo adopta (047:RF-27). `--datos CARPETA --calibrar` fija los umbrales de abstención en `docs/evaluaciones/047/CALIBRACION_ABSTENCION_047.json`; `--datos CARPETA --sellado` mide con ellos el conjunto sellado una sola vez. Cada paso de GPU exige 2 GiB disponibles. |
| `evaluacion_final.py` | `--entrada MEDIDAS.json --rev SHA1`: paso 4 de la evaluación final de la 1.0 (044:RF-10). Reúne las medidas de cada bloque, con la huella de su conjunto sellado, en `docs/evaluaciones/044/EVALUACION_FINAL_1.0.json`, aplica Holm por bloque y separa los negativos. Se niega (código 1) si la rev no es el HEAD, si el árbol tiene cambios o si una huella no cuadra (044:RF-11). `--comprobar` relee el informe escrito. Sin GPU ni DIgSILENT. |
| `preguntas_entregables.py` | Spec 076, sin GPU ni DIgSILENT. `verificar` comprueba fuentes, cifras, nombres y reparto del conjunto `docs/asistente/preguntas_entregables.jsonl`; `exportar` deja la hoja de revisión en `output/`; `importar HOJA` marca solo lo marcado (s o n) y rechaza la hoja entera ante una marca dudosa; `informe` reescribe el informe por entregable; `generar --semilla N --cuantas M [--para corpus|medida]` sortea preguntas de la web, iguales byte a byte con la misma semilla; `cobertura --semilla N` dice qué botones y casillas salen. Nada de esto es una orden confirmada del operador. |
| `asistente_qlora.py` | `preflight --dataset CORPUS_SELLADO --salida DIRECTORIO` audita fuentes y base fijada. `entrenar --dataset CORPUS_SELLADO --salida OTRO_DIRECTORIO --epocas 1 --semilla 11` ajusta realmente el LLM mediante QLoRA. Un error de memoria conserva el informe y no acredita pasos ni checkpoints. `evaluar --dataset CORPUS_REDACCION_SELLADO --salida DIRECTORIO_NUEVO --adaptador CHECKPOINT/final/adaptador [--modelo-ollama MODELO] --catalogo CATALOGO.json` examina el modelo de redacción del PIDE en selección y prueba: su pérdida frente a la base NF4 no sube y ninguna salida deja nombres, códigos ni cifras que no estén en la entrada; deja `evaluacion_redaccion.json` con la decisión y sale con 0 aprobado, 1 rechazado o 2 si no pudo examinar. Con `--informe-ordenes` y `--informe-ordenes-en-uso` (los de `llm_destilar.py evaluar --parte prueba`) dice además si se podría usar como intérprete de órdenes. No promueve ni activa nada (spec 072). `preparar-colab --dataset CORPUS_REDACCION_SELLADO --destino CARPETA_NUEVA` deja lo que sale a Colab: solo entrenamiento y selección, sin rutas ni custodia, con su manifiesto; `entrenar` la acepta en Colab y `evaluar`, aquí con el sellado, comprueba que el candidato salió de esa exportación (113:RF-53 a RF-56). |
| `evaluar_harness.py` | Arnés integral de evaluación, con los subcomandos `sellar`, `replay`, `ordenes`, `importar` y `verificar` (`--help` en cada uno). Da diagnóstico y evidencia en local: no entrena, no conecta con DIgSILENT ni promueve modelos. `replay --registrar DECLARACION.json` corre el replay como etapa del coordinador y deja el candidato en el registro de modelos (`integracion.registro_raiz` de la configuración) con su informe y sus bloqueos, comprobando antes que la referencia medida es el activo sellado; nunca lo activa (043). La declaración lleva `modelo`, `model_manifest`, `dataset_manifest`, `decision_dominio`, `smoke_reload` y `artifacts` (rutas relativas a ella). |
| `evaluar_evolutivos.py` | `--seeds 30 --report INFORME` calcula benchmarks de GA, NSGA-II y DE. Son pruebas analíticas, sin mediciones ni escrituras eléctricas; no representan una red neuronal entrenada ni aceptación de una obra. |

El coordinador `reentrenar_modelos.py run` conserva el mismo alcance temporal con
`--hoja-temporal NOMBRE --temporal-desde ISO --temporal-hasta ISO`; esos valores
forman parte de la huella de reanudación. No reanuda una ventana distinta como si fuera
el mismo experimento. Los destinos de informes y candidatos anteriores se conservan.

### Monitor del conversor (spec061)

En **Asistente → Monitor del conversor** se ven etapas, operaciones y evidencias.
La vista recibe avances de la sesión por WebSocket, conserva un historial por espacio
y permite cancelar mediante la cola existente. Una ejecución terminada no sustituye
la aceptación del informe nativo. Tras un reinicio, una operación antes activa sin
proceso observado exige revisión; no se reejecuta automáticamente.

`asistente_observar.py registrar --informe INFORME.json --familia gru --etiqueta TEXTO`
incorpora una copia verificada de un informe local. `--raiz DIRECTORIO` cambia el almacén
del asistente; sin él se usa el habitual. `asistente_observar.py listar` verifica y
muestra sus copias. Las familias admitidas son las del coordinador existente y las
evidencias globales no se asignan a un proyecto por inferencia. Incorporar un informe
no activa pesos. Los datos de origen y modelos se conservan.

## Limpieza diaria del conversor (spec062)

La web revisa cada24 horas las ejecuciones y los temporales que gestiona. Retira
solo los que tienen más de siete días y ya no están referenciados. Aplaza la revisión
mientras haya trabajos en cola o en curso. Conserva ejecuciones activas/cargadas,
referencias entre espacios, modelos, informes y originales externos. Solo recorre
`runs/<run_id>`, `tmp` y `entradas/_auto` de espacios reconocidos; no limpia otros
proyectos ni toda la carpeta `output`.

En **Asistente → Monitor → Limpieza automática** aparecen la política, la última
revisión, las rutas retiradas, las conservadas y los errores. Usa «Actualizar evidencia»
para consultar el último resumen. El resumen único se guarda en
`<raíz web>/_mantenimiento/retencion.json`, con hasta200 entradas por categoría
y los totales; los bytes son lógicos, no una medida de espacio físico liberado
cuando hay enlaces duros. Si la web está apagada, recupera la revisión vencida
al siguiente arranque. No hay una tarea de Windows que opere con la web cerrada.

## Corpus ampliado y MCP del asistente (spec 077)

```bash
.venv/Scripts/python.exe tools/asistente_indice_ampliado.py medir         # tamaño de los dos corpus, sin GPU
.venv/Scripts/python.exe tools/asistente_indice_ampliado.py recuperacion  # BM25 con el reparto corpus de la 076, sin GPU
.venv/Scripts/python.exe tools/asistente_evaluar_rag.py --corpus 077 --datos <carpeta> --solo-conjunto
.venv/Scripts/python.exe tools/asistente_evaluar_rag.py --corpus 077 --datos <carpeta> --calibrar   # con turno de GPU
.venv/Scripts/python.exe tools/asistente_evaluar_rag.py --corpus 077 --datos <carpeta> --sellado    # con turno de GPU, una sola vez
.venv/Scripts/python.exe tools/mcp_conversor.py                           # MCP por stdio; ver docs/MCP_CONVERSOR.md
.venv/Scripts/python.exe tools/generar_contrato_api.py --solo-openapi     # docs/asistente/openapi.json
```

## Proyección anual para el PIDE (`proyeccion_anual.py`, spec 031)

Pronostica primero todos los años del estudio: compite por clase y magnitud, con la regla escrita antes de medir, y escribe `proyeccion.json` y `evaluacion.json` con el formato que lee el PIDE anual. No usa DIgSILENT ni, sin `--modelos`, ningún modelo.

```bash
# Desde los libros (léalos una vez: el dataset queda en <salida>/dataset) o desde un dataset guardado con --dataset
python tools/proyeccion_anual.py --cabecera <carpeta> --equivalencia <libro> --clientes <carpeta> --suministros <libro> \
  --perfil <perfil.json> --zonal <zonal> --empresa "<empresa>" --proyecto <proyecto> --anio-base <año> --anio-corto 4 --anio-fin 20 --salida <carpeta>
```

`horizonte_anios` es lo pronosticado y `horizonte_validado_anios`, lo medido contra lo ocurrido: un año sin validar no se presenta como validado. Sin `--aceptar <operador>` la evaluación queda `sin_aceptar`, salvo que todo el horizonte esté validado, y el PIDE y las obras siguen con la tasa de siempre y lo dicen. `--modelos lightgbm` compite sin GPU; una red sin GPU queda `NO_DISPONIBLE` con su motivo. `lightgbm` y una red juntos abortaron con el código 139 en una corrida real, y `lightgbm` solo terminó: páselos en corridas separadas.

```bash
# El PIDE en la GPU en un paso: comprueba CUDA y memoria, las redes compiten y se proyectan 5 y 30 años (031:RF-17)
python tools/lanzar_pronostico_pide_gpu.py --cabecera <carpeta> --equivalencia <libro> --clientes <carpeta> --suministros <libro> \
  --proyecto <proyecto> --anio-base <año> --salida <carpeta> [--modelos nhits,tide] [--anio-corto 5 --anio-fin 30]
```

## Pronóstico de demanda (`pronostico_demanda.py`, spec 089)

Lee los libros de cada carpeta sin lista fija: un mes nuevo entra solo. No usa DIgSILENT y no toca la calibración ni las obras.

```bash
# Dataset limpio y backtest de perfiles; apoyo de años anteriores solo antes del primer dato de la base
python tools/pronostico_demanda.py --cabecera <carpeta> --equivalencia <libro> --clientes <carpeta> --suministros <libro>   --apoyo <carpeta> --apoyo-clientes <carpeta> --exogenas <carpeta> --guardar-dataset <carpeta> --output-json informe.json

# Competición de modelos en una clase y magnitud, desde el dataset guardado
python tools/pronostico_demanda.py --dataset <carpeta> --exogenas <carpeta> --modelos nhits,patchtst,lightgbm   --clase cabecera --magnitud kW --horizonte-dias 28 --output-json modelos.json
```

Ambas dejan en el informe el motivo de cada serie apartada y la decisión de la puerta; si ningún modelo la pasa, queda el perfil.

```bash
# Una red por alimentador, uno tras otro en la GPU (089:RF-89); retoma los ya entrenados
python tools/entrenar_alimentadores_gpu.py --cabecera <carpeta> --equivalencia <libro> --clientes <carpeta>   --suministros <libro> --salida <carpeta> --algoritmo nhits --alimentadores CA191,PE194
```

Termina con código 1 si algún alimentador falla (089:RF-90); no elige ni promociona modelos: eso lo hace la competición de arriba.

## Envío de informes por correo (spec 110)

El envío de un informe por Gmail o por Outlook usa la cuenta que el operador conecta en la web, con solo el permiso de
enviar. El registro de la aplicación OAuth (versión de prueba: Google en «Testing» y Azure con cuentas personales) está
paso a paso en [`docs/CORREO_OAUTH.md`](CORREO_OAUTH.md). Sin `config\nube.json`, la ventana dice «Sin cuenta
conectada: configure config/nube.json» y no envía nada.

## Biblioteca normativa (spec 107, RF-21)

Una sola biblioteca de normas, nacionales e internacionales, para toda empresa, estudio y módulo. Las normas que trae el
programa viven en `config/normativa` y `config/vad`. Las que añade o actualiza el usuario van en su capa propia, fuera
del programa: `normativa_usuario` en la carpeta local, o la que fije `CSG_NORMATIVA_USUARIO`.

    python tools/normativa/biblioteca.py listar --fecha 2026-11-17     # cada norma, su estado y si obliga ese día
    python tools/normativa/biblioteca.py agregar <mi_norma.json>       # valida y la copia a la capa del usuario
    python tools/normativa/biblioteca.py exportar <carpeta>            # normas.jsonl y reglas.jsonl para el asistente

`agregar` rechaza un fichero que no cumple el esquema `registro_normativo_v1` y no deja nada en la capa. Una norma con
el mismo acto que una del programa la sustituye, y queda anotado. `exportar` solo reescribe si cambió la huella de la
biblioteca.

La Norma Tarifas (RCD 217-2013-OS/CD) entra completa, artículo por artículo, con `registro_norma_tarifas.py` (spec 107,
RF-59): lee la copia de texto ya descargada (su huella tiene que ser la registrada) y las modificatorias leídas, y dice
qué reglas entran, salen o cambian; solo escribe con `--escribir`.

    python tools/registro_norma_tarifas.py --texto <rcd_217-2013.txt> --modificatoria "RCD 018-2018-OS/CD=<copia>" [--escribir]

La norma del PIDE (con su Anexo), la Guía del VNR (RCD 232-2017-OS/CD) y los TdR del VAD entran completos, unidad por
unidad (artículo, numeral, literal, disposición, anexo y formato), con `registro_norma_completa.py` (072:RF-120,
108:RF-80): lee la copia de texto ya descargada, comprueba que no falte ningún artículo, anexo ni formato y dice qué
reglas entran, salen o cambian; solo escribe con `--escribir`.

    python tools/registro_norma_completa.py --norma pide|vnr|vad --texto <copia.txt> [--escribir]

`cobertura_normativa.py` (072:RF-121, 107:RF-66, 108:RF-81) comprueba la matriz de cobertura de cada norma
(`config/cobertura_normativa/<norma>.json`): toda unidad del registro tiene su fila; lo «cubierto» cita un RF con prueba
y el código que lo hace; lo «parcial» o lo que «falta» dice qué falta y la tarea abierta que lo cierra. Sale con error
si algo no cuadra.

    python tools/cobertura_normativa.py --norma pide --norma pit --norma vnr --norma vad [--detalle]

## Anexo: VNR-GIS en producción

(Antes en `docs/MANUAL_COMANDOS.md` («Anexo: VNR-GIS en producción»), fundido aquí el 2026-11-24.)

### Alcance

`vnr_etl` implementa un flujo auditable que reconstruye lo que falta en vez de negarse:

```text
fuente oficial/archivo/SQLite -> inventario y huellas -> modelo canónico
-> reconstrucción (alimentadores, fuentes, tensión, fases, longitudes, cargas, CRS)
-> catálogo de parámetros para los conductores -> motor convertersmartgrid
-> DGS transaccional + manifiesto + informe de reconstrucción -> PowerFactory -> ComLdf
```

CLI y API Web usan `convertersmartgrid.adaptadores.entrada.vnr.application.VnrApplicationService`. Las puertas A–F se
evalúan siempre y se informan, pero ninguna impide exportar (spec 001, RF-17 y RF-22 a
RF-24): lo que les falta se reconstruye y se anota. La procedencia ausente se deriva de
la huella del modelo o queda `DESCONOCIDO`; sin perfil de destino verificado se usa el
perfil de esquema del motor; un error de relectura queda en el manifiesto. Solo se
queda sin DGS un modelo sin ningún tramo, y G–H bloquean únicamente si quien llama exige
evidencia de simulador. `EXPORT_READY` acredita A–F con los datos originales;
`EXPORT_RECONSTRUCTED`, un DGS escrito con datos reconstruidos, que detallan
`<red>_reconstruccion.json` y el manifiesto (`perfil_verificado`,
`procedencia_reconstruida`, `roundtrip`, `avisos`).

### Instalación

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-drivers.txt
.\.venv\Scripts\python.exe -m vnr_etl doctor
```

Los drivers de Oracle, PostgreSQL, SQLAlchemy, RAR y la recuperación PDF/OpenCV van en
`requirements-drivers.txt`, aparte del resto, para que uno que no se descargue no
impida instalar lo demás. La ausencia de uno deshabilita solo su adaptador; `doctor`
dice cuáles quedaron operativos. ODBC (`pyodbc`) va en `requirements.txt`, porque la
vía Access del conversor lo necesita.

### Uso CLI

```powershell
## Descubrimiento oficial y catálogo aditivo
.\.venv\Scripts\python.exe -m vnr_etl search-vnr --latest
.\.venv\Scripts\python.exe -m vnr_etl list-vnr
.\.venv\Scripts\python.exe -m vnr_etl download-vnr PUBLICATION_ID

## Inspección segura: un SQL se analiza, nunca se ejecuta
.\.venv\Scripts\python.exe -m vnr_etl inspect-sql backup.sql

## Inventario y conversión; sin CRS declarado se deduce de las coordenadas
.\.venv\Scripts\python.exe -m vnr_etl inventory fuente.gpkg
.\.venv\Scripts\python.exe -m vnr_etl convert fuente.gpkg `
  --company EMPRESA --period latest_available --format json --output output\vnr

## Validación/exportación con el perfil DGS versionado
.\.venv\Scripts\python.exe -m vnr_etl validate output\vnr\canonical.json
.\.venv\Scripts\python.exe -m vnr_etl export-dgs output\vnr\canonical.json
```

Al exportar, un dato ausente no detiene el proceso: se reconstruye y queda anotado con
su valor original, la regla, el nivel de evidencia y la confianza. Los conductores se
completan primero con el catálogo de parámetros (el del modelo y
`input/catalogo_parametros.xlsx`), después por atributos compatibles, después por
derivación física y, en último lugar, con un perfil provisional; lo que el conductor sí
trae se conserva. Un CRS geográfico se reproyecta a su zona UTM; uno desconocido da un
DGS sin georreferenciación, con las longitudes del modelo. No se crean cargas: una
carga sin red ni coordenadas queda fuera, y el informe lo dice.

Al leer (`convert`, `/api/vnr/topology/build`), una capa sin CRS declarado ya no se
rechaza: si sus coordenadas están en grados se toma EPSG:4326 y se trabaja en su zona
UTM; si no, se lee sin reproyectar y la red se exporta sin georreferenciación. El
motivo queda en `metadata.crs_deducido`. `--source-crs` sigue mandando si se indica.

### API Web y seguridad

Las rutas de VNR forman parte de la API web única (`convertersmartgrid-web`), con su misma cola
de trabajos; el lanzador `vnr-etl-web` y su token de sesión se retiraron (spec 001,
RF-11). `vnr-etl web` abre esa misma web.

```powershell
.\.venv\Scripts\convertersmartgrid-web.exe            # o: python -m vnr_etl web
```

Las cargas usan identificadores
opacos, límite de tamaño, nombre saneado y SHA-256. ZIP rechaza traversal, rutas
absolutas, enlaces simbólicos y expansión excesiva. SQLite abre en `mode=ro` y las
conexiones se cierran explícitamente. Los artefactos solo se sirven por ID de job
y dentro de la raíz autorizada.

Rutas de VNR, todas bajo `/api/vnr`: `doctor`, `companies`, `download`,
`sources/upload`, `sources/inspect`, `database/test`, `database/discover`,
`schema/resolve`, `topology/build`, `validate`, `reconcile`, `export/{target}` y
`artifacts/{job_id}/{index}`. El catálogo oficial es `/api/vnr/publications`
(`?refresh=true` lo actualiza), y el estado de un trabajo, `/api/jobs/{id}`, como el
de cualquier otro.

### Evidencia ejecutada el 2026-10-05

- Suite focal del módulo: `55 passed, 1 warning`; integración VNR con la interfaz
  principal: `85 passed, 1 warning`. La regresión completa se registra en la entrega.
- Ruff no está instalado en el entorno actual; por tanto, lint queda `NOT_RUN` y no
  se presenta como verificado.
- PowerFactory 2024 real: importación de un proyecto nuevo, conteos esperados =
  reales (2 nodos, 1 línea, 1 carga y 1 fuente), conectividad PASS, coordenadas
  PASS y `ComLdf` convergente con retorno 0.
- Informe: `AUDIT/vnr_acceptance/powerfactory_acceptance_verified.json`.
- El caso de aceptación es sintético y verifica el motor/exportador; no sustituye
  la aceptación de una publicación VNRGIS empresarial concreta.
- Descubrimiento oficial final: la página GRT 2026 produjo tres PDF regulatorios
  del proyecto VNR al 31-12-2025, no un paquete empresarial VNR-GIS completo. La
  conversión real de Empresa A permanece `BLOCKED_MISSING_OFFICIAL_PACKAGE`
  hasta obtener y custodiar ese paquete original.

### Fundamento científico y técnico

La arquitectura canónica y validada sigue la tesis doctoral de McMorran sobre CIM,
perfiles y conversión de formatos propietarios
(DOI [10.48730/bvtk-xz74](https://doi.org/10.48730/bvtk-xz74)). La unión de GIS
operacional con análisis eléctrico se apoya en la tesis doctoral de Lu
(DOI [10.48730/40hb-xf18](https://doi.org/10.48730/40hb-xf18)). La validación
automatizada de datos de redes de distribución está respaldada por el artículo
ISPRS (DOI [10.5194/isprs-archives-XLVIII-4-W18-2025-95-2026](https://doi.org/10.5194/isprs-archives-XLVIII-4-W18-2025-95-2026)), y el uso de GIS abierto para
identificación topológica por Liu et al. (DOI
[10.1016/j.ijepes.2024.110395](https://doi.org/10.1016/j.ijepes.2024.110395)).
La procedencia reproducible se alinea con el trabajo de provenance para flujos
geoespaciales (DOI [10.1016/j.cageo.2018.05.001](https://doi.org/10.1016/j.cageo.2018.05.001)).

## Anexo: aceptación universal de carga en PowerFactory

(Antes en `docs/MANUAL_COMANDOS.md` («Anexo: aceptación universal de carga en PowerFactory»), fundido aquí el 2026-11-24.)

### Resultado que acredita

Este procedimiento cierra cada fuente oficial —TXT, MDB o VNR-GIS— con el mismo
recorrido: adaptador → contrato canónico → DGS → importación y relectura nativa →
ajuste de P/Q → `ComLdf` → estudio. No existe un algoritmo alternativo por formato.

El resultado aceptado es `NATIVE_LOAD_VERIFIED`. `DGS_READY` solo acredita el archivo
DGS; una ejecución de PowerFactory sin medición de cabecera, medidor o estudio queda
`BLOQUEADO_DATOS` y no se presenta como aceptación de carga.

La arquitectura común sigue la interoperabilidad CIM desarrollada por McMorran en su
tesis doctoral (<https://stax.strath.ac.uk/concern/theses/cc08hf706>) y el modelado de
redes desde GIS y datos operativos investigado por Lu en su tesis doctoral
(<https://pureportal.strath.ac.uk/en/studentTheses/predicting-power-distribution-network-characteristics-and-load-pr/>)
y Tefera en su tesis de maestría
(<https://etd.aau.edu.et/items/56fa0725-26f3-4436-b102-7f00fd4ffa6b>). La verificación
previa de topología y parámetros se apoya en el artículo indexado IEEE TIM, DOI
10.1109/TIM.2022.3175043 (<https://ieeexplore.ieee.org/document/9781319/>).

### Entradas

- Los paquetes oficiales de cada modalidad disponible.
- Un alimentador y su medidor de cabecera mediante `--feeder` y
  `--meter ALIMENTADOR=MEDIDOR`.
- El libro o carpeta de medición mediante `--cabecera`.
- Juntos, `--suministros` y `--clientes`, cuando existen clientes importantes. El libro
  de clientes debe demostrar el mismo mes natural que la máxima.
- PowerFactory y su intérprete Python cuando se usa `--powerfactory`.

No se sustituye una fuente oficial ausente. Sin paquete VNR-GIS, el estado correcto es
`BLOCKED_MISSING_OFFICIAL_PACKAGE`.

### Ejecución

```powershell
python tools\accept_three_sources.py `
  --audit-dir AUDIT\native_load_YYYYMMDD_HHMMSS `
  --feeder CA191 `
  --meter CA191=L-CA131 `
  --cabecera "ruta\medicion_cabecera" `
  --suministros "ruta\suministros.xlsx" `
  --clientes "ruta\clientes_2026-04.xlsx" `
  --txt-red "ruta\RED.txt" `
  --txt-loads "ruta\CARGA.txt" `
  --txt-equipment "ruta\EQUIPOS.txt" `
  --mdb "ruta\red.mdb" `
  --vnr-package "ruta\paquete_vnr.zip" `
  --study-key flujo `
  --powerfactory
```

`--feeder`, `--meter` y `--study-key` se pueden repetir. Sin libros de clientes se
permite el reparto por kVA y se conserva el aviso; no se inventan clientes fijos.

### Evidencia por modalidad

`acceptance_summary.json` usa el esquema
`convertersmartgrid-three-source-native-load-v1` y contiene:

- hash de la auditoría canónica, archivos fuente y DGS;
- bancos esperados y releídos, potencia, nodo y correcciones antes/después;
- conteo escrito y releído del atributo `p:alimentador`;
- vínculo entre ejecución fuente y proyecto nativo;
- periodo de máxima, periodo y fingerprint del libro de clientes;
- SED fijas y escaladas, derivación P=`Pot` y Q=`Pot×ERI/EA`;
- relectura nativa de P, Q, FP, `outserv` e `i_scale`;
- objetivo y resultado P/Q de cabecera;
- validez de `ComLdf`, tensiones, cargabilidad y violaciones físicas.

### Reglas no bloqueantes

- `AVISO_KVAR` conserva diferencia firmada, relativa y tolerancia con
  `bloquea=false`. El kW convergente dentro de tolerancia es el criterio de cuadre.
- Una diferencia de banco se corrige al valor de origen; solo si falta capacidad se
  usa el catálogo operativo: 300 kVAr en 10 kV y 450 kVAr en 22,9 kV. El informe debe
  indicar el nodo y los valores anterior, aplicado y releído.
- `AVISO_PERSISTENCIA_CORREGIDA` y `AVISO_PERSISTENCIA_NO_CORREGIDA` informan bancos y
  no detienen conversión, ajuste ni estudio.

`BLOQUEADO_PERSISTENCIA` se reserva para una escritura o relectura nativa requerida que
no queda demostrada; no se usa por una diferencia reactiva de banco o cabecera.

### Niveles de comprobación

1. Salida del comando: prueba que el proceso terminó.
2. Guardado: prueba que PowerFactory aceptó la operación.
3. Reapertura/relectura: prueba los valores efectivos del objeto nativo.
4. `ComLdf`: prueba convergencia con la red ya cargada.
5. Aceptación física: prueba tensiones, cargabilidad y ausencia de violaciones.

Un test automatizado o un guion falso no reemplaza los niveles 2–5. Una modalidad no
ejecutada queda explícitamente pendiente; nunca hereda la evidencia de otra.
