# Manual de instalación de ConverterSmartGrid

Para quien instala el programa en el puesto de un operador. No hace falta saber programar, ni tener Python, Node o internet.
El programa instalado trae este manual en su carpeta `documentos`, y el menú de inicio lo abre.

## Qué hace falta

| Requisito | Para qué | Si falta |
| --- | --- | --- |
| Windows 11 de 64 bits: es el probado. Windows 10 de 64 bits, sin probar | Todo | No se instala |
| Memoria: 8 GB de RAM como mínimo, 16 GB con DIgSILENT abierto y un sistema entero (recomendación, no medida en cada caso) | Todo | Las corridas grandes van lentas o se quedan sin memoria |
| Disco: unos 700 MB para el programa y al menos 2 GB libres en el disco de los datos | Conversiones grandes, resultados e informes | El diagnóstico avisa |
| Microsoft Excel o WPS Office, que responden a `Excel.Application` por COM | Rellenar el libro Excel de cada informe | El informe Word sale igual; el diagnóstico avisa |
| DIgSILENT PowerFactory con su licencia: la **2024**, probada en una instalación real; la 2021, 2022, 2023 y 2025, probadas con simulación (sin una instalación real) | Importar en DIgSILENT, calibrar, estudios, obras e informes | Convertir a DGS sigue funcionando |
| Microsoft Access Database Engine de 64 bits | Cargar una base `.mdb` de CYMDIST | Las otras fuentes siguen funcionando |
| «ODBC Driver 18 for SQL Server» de Microsoft, y SQL Server Express si la copia es local | Cargar una copia `.bak` de VNR-GIS | Las otras fuentes siguen funcionando |
| Para el complemento de IA: GPU NVIDIA con CUDA 12.6, controlador NVIDIA 560 o posterior y 8 GB de VRAM recomendados; unos 2,7 GB de disco para el complemento, más sus modelos (unos 5 GB el del asistente y 1 GB el de búsqueda) | Gemelo digital, pronóstico por modelos, revisión por roles y asistente | Esas funciones dicen que falta la GPU o el complemento; lo demás funciona |
| Google Drive para escritorio, con la cuenta de la organización | Entrenar los modelos en Google Colab | No se entrena; lo demás funciona |

DIgSILENT, los drivers y SQL Server Express pueden pedir permisos de administrador al instalarlos. ConverterSmartGrid no
los pide: se instala para su usuario de Windows.

**DIgSILENT de cualquier versión desde la 2021.** No hace falta configurar nada: el programa busca las PowerFactory instaladas en
`Program Files` de cada unidad y las que registra Windows, y usa la más nueva que pueda cargar. Para eso trae los Python que piden
las versiones 2021 a 2023 (3.9, 3.10 y 3.11), además del suyo (3.12). Si tiene varias, puede elegir otra desde la web (vea
[Elegir la versión de DIgSILENT](#elegir-la-versión-de-digsilent)).

**Tesseract viene con el programa.** El instalador deja Tesseract 5.4 con el español, el inglés y la orientación de página en la carpeta
de la versión, sin pedir permisos, y el programa lo usa para leer los PDF escaneados del solicitante. Si prefiere otro, indique
su ejecutable con la variable de usuario `CSG_TESSERACT` (y sus idiomas con `CSG_TESSDATA`).

**Licencias.** El programa se distribuye bajo la licencia MIT (`LICENSE.txt`, en `documentos`). El instalador la muestra y no
sigue sin aceptarla. El acuerdo comercial de soporte y garantía (`LICENCIA_COMERCIAL.txt`) es opcional: solo lo necesita quien
contrate soporte. El programa no incluye ni concede licencias de terceros:
cada usuario necesita las suyas, la de DIgSILENT y el permiso de la distribuidora para usar sus datos.

## Instalar

1. Compruebe el instalador antes de ejecutarlo: su huella SHA-256 tiene que ser la de `SHA256SUMS`, que llega por otro canal
   (vea [Entrega y actualizaciones](#entrega-y-actualizaciones)). La 1.0 se entrega sin firma de código: Windows SmartScreen
   avisa de un «editor desconocido»; con la huella comprobada, pulse «Más información» y «Ejecutar de todas formas». Ejecute
   `ConverterSmartGrid-<versión>-setup.exe`.
2. El instalador está en español. Lea la licencia y marque «Acepto el acuerdo» para seguir. Acepte la carpeta propuesta, `%LOCALAPPDATA%\Programs\ConverterSmartGrid`, y marque «Crear un
   acceso directo en el escritorio» si lo quiere. Use una ruta corta: Windows no carga librerías por encima de 259 caracteres.
3. Espere. Verá «Comprobando las huellas e instalando...»: comprueba cada fichero, instala sin salir a internet y prueba el
   programa con su diagnóstico antes de darlo por instalado.
   Si algo falla, sale el aviso «No se pudo terminar la instalacion. Lo que hubiera instalado sigue igual.», con el motivo
   debajo. El más común es que el programa esté abierto: ciérrelo y vuelva a ejecutar el instalador.
4. En el menú de inicio quedan dos accesos: **ConverterSmartGrid** y **ConverterSmartGrid - diagnostico**.
5. Abra **ConverterSmartGrid**. Se abren dos cosas:
   - una ventana negra, que es el servidor del programa: **al cerrarla se cierra el programa**;
   - el navegador, en `http://127.0.0.1:8765`, primero con «Conectando con el conversor…» y luego con la página: arriba el título
     **ConverterSmartGrid** y, en la columna izquierda, la tarjeta **1 Entrada de datos**.

Si el programa ya estaba abierto, no se abre otro: se muestra el que había. Si en ese puerto hay un ConverterSmartGrid de otra
sesión, el nuevo se abre en el puerto libre siguiente y la ventana negra lo dice.

**Siguiente paso.** Para convertir su primera red, siga `MANUAL_OPERADOR.md`, apartado «El recorrido», en la carpeta
`documentos` del programa. Para convertir por órdenes, `MANUAL_ORDENES.md`, apartado «Convertir sin la web». Necesita la
exportación de su red: el programa no trae datos de ninguna empresa. Para probar antes, convierta la red inventada que trae
`documentos`, como dice `MANUAL_OPERADOR.md`, «Probar con la red de ejemplo». Para el complemento de IA, el mismo manual,
«Instalar el complemento de IA».

### Comprobar la instalación

Pulse la versión, que sale bajo el título de la web tras «DIgSILENT PowerFactory ·», o abra **ConverterSmartGrid - diagnostico**
en el menú de inicio. Lo mismo por órdenes, en una ventana de órdenes
(tecla Windows, escriba `cmd` e Intro). Las órdenes `csg.cmd` de este manual se escriben así, con su ruta completa, o tras
entrar en la carpeta del programa con `cd /d "%LOCALAPPDATA%\Programs\ConverterSmartGrid"`:

```bat
"%LOCALAPPDATA%\Programs\ConverterSmartGrid\csg.cmd" doctor
```

La primera línea dice «ConverterSmartGrid <versión>: listo para trabajar.» o «… falta algo imprescindible.». Debajo, una línea
por comprobación:

- `[bien]`: está.
- `[aviso]`: falta algo opcional. El programa funciona sin ello, salvo lo que dice «Afecta a:»; «Cómo arreglarlo:» dice qué hacer.
- `[FALTA]`: falta algo imprescindible. Vuelva a ejecutar el instalador, que repone lo que falte sin tocar sus datos.

En un puesto sin perfil de empresa y sin complemento de IA es normal ver avisos en «Calibración del perfil» y en «Complemento de
IA», y en «Fuentes normativas» si no va a preparar el plan de inversiones en transmisión. En la línea «DIgSILENT
PowerFactory» debe ver «API en …» con la carpeta de su PowerFactory. La orden sale con código 0 si no
falta nada imprescindible.

### Elegir la versión de DIgSILENT

En la barra del título de la web hay una etiqueta con la PowerFactory en uso y su Python. Al pulsarla se abre «DIgSILENT
PowerFactory en esta máquina», con las instalaciones encontradas. **Usar esta** elige otra, y el equipo la recuerda; **Usar la
más nueva** vuelve a la elección automática. Solo se pueden elegir las que tienen un Python que pueda cargar su API. Si no
encuentra ninguna, lo dice, y convertir a DGS sigue funcionando.

Si su PowerFactory está en una carpeta que no se encuentra, defina la variable de usuario `PF_PYTHON` con la carpeta
`Python\3.x` de su PowerFactory que trae `powerfactory.pyd`. Con esa variable, la elección de la web no se usa, y la web lo dice.

## Dónde queda cada cosa

| Qué | Dónde | Al actualizar | Al desinstalar |
| --- | --- | --- | --- |
| Programa | `%LOCALAPPDATA%\Programs\ConverterSmartGrid` | Se añade la versión nueva; quedan la actual y la anterior | Se borra |
| Datos: espacios de trabajo, perfil, catálogos, registros | `%LOCALAPPDATA%\ConverterSmartGrid\datos` | Se conservan, con copia previa | **Se conservan** |

Para otra carpeta de datos, por ejemplo con más espacio, defina la variable de usuario `CSG_DATOS_HOME` antes de abrir el programa.

Para desinstalar, use «Aplicaciones instaladas» de Windows y elija **ConverterSmartGrid**. Sus datos se quedan.

## Perfil de empresa

El perfil reúne las convenciones de su empresa: sistema de coordenadas, bancos de condensadores por tensión, fichas de
transformadores, estructura de zonales y subestaciones, y modelos de informe. Sin perfil el programa no supone nada: pide el
sistema de coordenadas y no aparta ninguna subestación por su nombre.

**Desde la web.** En la columna izquierda, la tarjeta **Perfil de la empresa**:

1. En «Perfil (JSON)», elija el fichero de su perfil. Si el perfil nombra una estructura de la empresa, elíjala en «Estructura de
   la empresa (JSON, si el perfil la nombra)».
2. Pulse **Cargar perfil**. Mientras lo comprueba, el botón dice «Comprobando…».
3. Si el perfil tiene errores, sale «El perfil tiene errores y no se guardó», con cada error, y se queda el que había. Si está bien,
   la tarjeta dice «Perfil activo en …» con la carpeta donde quedó (guarda una copia del anterior), y «Faltan N dato(s) que conviene
   dar» lista lo que falta, qué función afecta y qué pasa sin ello.
4. En «Opciones de conversión», el «CRS de origen» enseña el del perfil, sin recargar la página.

**Para escribir el perfil**, parta de la plantilla vacía y comentada, `documentos\plantilla_perfil_empresa.json`, o del ejemplo de
una empresa inventada que trae el programa, como explica `PERFIL_EMPRESA.md`. Puede comprobar un fichero antes de cargarlo, y después el perfil activo:

```bat
csg.cmd validar-perfil --ruta C:\ruta\a\mi_perfil.json
csg.cmd validar-perfil
```

Las dos dicen qué falta y qué función afecta, y terminan con «Resultado: N error(es), …».

## Actualizar

1. Cierre el programa: cierre la ventana negra. Si sigue abierto, el instalador se niega con «El programa está abierto en el puerto
   8765: ciérrelo antes de actualizar».
2. Ejecute el instalador de la versión nueva. Antes de cambiar de versión copia sus datos a `copias_actualizacion\` dentro de la
   carpeta de datos, y solo pasa a la nueva si su diagnóstico responde. Si no, sigue la anterior.

Instalar otra vez la misma versión no cambia nada: dice que ya es la instalada.

## Volver a la versión anterior

Con el programa cerrado:

```bat
"%LOCALAPPDATA%\Programs\ConverterSmartGrid\volver_atras.cmd"
```

Vuelve a la versión anterior y a los datos de la copia que se hizo al actualizar. Lo que había se aparta, sin borrarlo; con
`--sin-restaurar` se quedan los datos de ahora. Si nunca se ha actualizado, dice «No hay una versión anterior a la que volver.».
Una versión anterior no abre un espacio que una más nueva ya haya pasado a su formato: lo dice, no lo pisa.

Tras volver atrás no queda anterior: una segunda vuelta dice «No hay una versión anterior a la que volver.». Para volver
a la nueva, instálela otra vez con su instalador; la versión que deja pasa a ser la anterior.

## Copias de los datos

La web avisa arriba cuando no hay copia o cuando la última tiene más días de los permitidos (siete, salvo que la variable
`CSG_COPIA_MAX_DIAS` diga otra cosa): «Aún no hay ninguna copia de sus datos.» o «La última copia de sus datos tiene N días…».

Sin trabajos en curso, y mejor con el programa cerrado:

```bat
"%LOCALAPPDATA%\Programs\ConverterSmartGrid\copia_datos.cmd" crear --destino E:\copias
```

Deja una carpeta `csg-copia-…` con un manifiesto y la huella de cada fichero. `copia_datos.cmd estado` dice cuándo fue la
última; `verificar` y `restaurar` están en su ayuda (`copia_datos.cmd --help`). Restaurar comprueba cada huella antes de tocar
nada y aparta lo que hubiera, sin borrarlo; con la web abierta se niega.

El aviso de la web trae **Hacer una copia ahora**: escriba la carpeta destino (otro disco
o una carpeta que sincroniza, como Google Drive), que el equipo recuerda. La copia corre como un trabajo, con su progreso y
«Cancelar» en la barra de trabajos; antes de empezar dice cuánto ocupará y cuánto hay libre, y si no cabe no empieza. Cada fichero
se guarda una vez aunque esté repetido. Mientras copia no se admite otro trabajo.

## Google Drive y OneDrive desde la web

Para elegir ficheros en la nube y publicar expedientes, la organización registra primero su aplicación en Google Cloud o en
Azure y deja el cliente en `config\nube.json`: paso a paso en [NUBE_REGISTRO_OAUTH.md](NUBE_REGISTRO_OAUTH.md). Basta una
aplicación de prueba (Google en modo «Testing» o Azure con cuentas personales). Sin ese fichero la web dice «Sin cuenta
conectada: configure config/nube.json» y todo lo local sigue igual.

## Instalación silenciosa, para la TI del cliente

En la 1.0 el programa se instala **por usuario**, sin permisos de administrador; la instalación por equipo queda para después de la
1.0. La TI puede instalarlo sin preguntas en la sesión del usuario (un guion de inicio de sesión, o Intune o el gestor que use, en
el contexto del usuario):

```bat
ConverterSmartGrid-<versión>-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="%TEMP%\csg_instalacion.log"
```

- `/DIR="C:\ruta\corta"` elige otra carpeta; sin ella, `%LOCALAPPDATA%\Programs\ConverterSmartGrid`, o la de la instalación
  anterior si es válida.
- En modo silencioso no se muestra la licencia: quien despliega la acepta por los usuarios del cliente.
- El código de salida es 0 si terminó; otro, si no. El motivo queda en el registro de `/LOG`, también en silencio.
- Con el programa abierto no se actualiza: ciérrelo antes. Los datos del usuario no se tocan.

## Entrega y actualizaciones

El programa se entrega **directamente** al cliente, por correo o por un enlace privado: el instalador, el complemento de IA, las
notas de la versión, las licencias y `SHA256SUMS`, con la huella de cada fichero. `SHA256SUMS` se envía por un canal distinto del
instalador (por ejemplo, el enlace por un lado y las huellas por correo). Para comprobar un fichero:

```powershell
Get-FileHash .\ConverterSmartGrid-<versión>-setup.exe -Algorithm SHA256
```

Las actualizaciones 1.0.x llegan por el mismo canal y se instalan como dice [Actualizar](#actualizar). Cada versión tiene **12 meses
de soporte** desde su entrega: correcciones y actualizaciones 1.0.x, y avisos de seguridad por el mismo canal.

## Llevarlo a otro equipo o a otro usuario

El programa se instala **por usuario de Windows**: cada usuario tiene su instalación y sus datos, y no se comparten solos. DIgSILENT no
viene en el instalador: cada equipo usa el suyo, con su propia licencia.

### En el equipo o el usuario nuevo

1. Compruebe que tiene DIgSILENT PowerFactory 2021 o posterior, abierto al menos una vez con su licencia.
2. Copie `ConverterSmartGrid-<versión>-setup.exe` e instálelo como se dice en [Instalar](#instalar). No hace falta internet.
3. Abra **ConverterSmartGrid - diagnostico**. Tiene que decir «listo para trabajar» y, en «DIgSILENT PowerFactory», «API en …».
4. Si es otra empresa, cargue su perfil como se dice en [Perfil de empresa](#perfil-de-empresa).
5. Pruebe con un proyecto de prueba antes de trabajar: cargue la fuente, convierta un alimentador e impórtelo en DIgSILENT.

### Llevarse los datos, si hace falta

Una instalación nueva empieza sin espacios de trabajo, y es lo normal en otra empresa. Para conservar los de otro puesto:

1. En el puesto antiguo, con el programa cerrado: `copia_datos.cmd crear --destino E:\copias`.
2. Lleve la carpeta `csg-copia-…` al puesto nuevo.
3. En el puesto nuevo, con el programa cerrado: `copia_datos.cmd verificar --copia E:\copias\csg-copia-…` y, si está bien,
   `copia_datos.cmd restaurar --copia E:\copias\csg-copia-…`. Lo que hubiera se aparta, sin borrarlo.
4. Abra el programa. Lo que estaba fuera de la carpeta de datos, como una fuente en otra unidad, sale como **no disponible**:
   vuelva a indicarlo o descártelo.

**La copia no lleva los proyectos de DIgSILENT**, que viven en la base de datos de DIgSILENT. Expórtelos e impórtelos con DIgSILENT, o vuelva a
importar desde la web. Los datos de una distribuidora son suyos: no los copie a otro equipo sin su permiso, ni los suba a internet.

## Si algo falla

| Qué ve | Qué hacer |
| --- | --- |
| El instalador dice «No se pudo terminar la instalacion» | Lea el motivo del aviso; si es el programa abierto, ciérrelo y repita |
| El instalador rechaza la carpeta | Use una ruta más corta: Windows no carga librerías por encima de 259 caracteres |
| Windows avisa de un editor desconocido | Es lo esperado en la 1.0, que va sin firma de código. Compruebe antes la huella con `SHA256SUMS`: si no coincide, no lo ejecute y pida otro a quien se lo dio |
| La ventana negra dice «No se pudo abrir el programa» | Ejecute `csg.cmd doctor` y siga lo que diga |
| El diagnóstico no encuentra DIgSILENT | Instale PowerFactory 2021 o posterior, o defina `PF_PYTHON` con la carpeta de su API |
| «Esta pestaña no tiene sesión con el Conversor» | Abra el acceso directo: cada arranque usa una sesión nueva, y los enlaces guardados dejan de valer |
| La web dejó de responder | Mire si la ventana negra sigue abierta; si se cerró, abra otra vez el acceso directo |
| Un espacio marcado como dañado | La web ofrece restaurar su copia anterior |
| Un fichero marcado como no disponible | Vuelva a conectar la unidad; la ruta se conserva |
| Un fallo que no entiende | Prepare el paquete de soporte, como se dice abajo |

Para el soporte:

1. `csg.cmd doctor` dice qué falta.
2. `csg.cmd soporte` deja en la carpeta de datos un `.zip` para enviarlo al soporte. Lleva el diagnóstico, las versiones y los registros
   anonimizados, sin redes, cargas ni informes; dice lo que lleva en `LEAME.txt`. Mírelo antes de enviarlo.

Los registros están en `runtime\registros\` de la carpeta de datos: cinco ficheros de 5 MB como máximo.

---

## Para quien prepara una versión

Un operador no necesita esta parte.

### Construir el instalador

Hace falta el repositorio, con Python 3.12, Node e [Inno Setup 6](https://jrsoftware.org/isinfo.php); el
`python-3.12.x-embed-amd64.zip` de python.org; y, para las PowerFactory 2021 a 2023, la carpeta con los Python embebidos y las
ruedas de numpy que fija `config/entrega.json`.

```bat
cd frontend && npm ci && npm run build && cd ..
set CSG_PIP_AUDIT=C:\csg\venv_pip_audit\Scripts\pip-audit.exe
python tools\construir_candidato.py candidato --final --salida C:\csg\candidato --python-embebido python-3.12.10-embed-amd64.zip --python-pf C:\csg\python_pf --lista-local C:\csg\terminos_prohibidos.json
python tools\comprobar_entrega.py --final --candidato C:\csg\candidato --lista-local C:\csg\terminos_prohibidos.json
ISCC.exe /DCandidato=C:\csg\candidato /DFirmar "/Scsg=signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /sha1 <huella> $f" /OC:\csg\entrega instalador\ConverterSmartGrid.iss
python tools\construir_candidato.py firmar --final C:\csg\entrega\ConverterSmartGrid-<versión>-setup.exe
python tools\construir_candidato.py sumas C:\csg\entrega
```

`--final` es la entrega del cliente, y no se arma si falta algo de esto; un candidato sin `--final` es de prueba y deja cada falta en
`avisos` de su manifiesto:

- **La lista local de términos** (`--lista-local` o `CSG_TERMINOS_PROHIBIDOS`), fuera de git, con los nombres, siglas, paquetes,
  corpus y códigos de alimentador de **cada** distribuidora con la que se trabajó. Los comentarios con esos casos se neutralizan en
  el paquete, con sus cifras.
- **La lista local de los elementos del registro normativo** (`CSG_NORMATIVA_ELEMENTOS`, o `config/normativa_local/`, que
  está en `.gitignore`), fuera de git. El registro público guarda los titulares, las instalaciones y los nombres de las
  descripciones de los elementos del PIT solo por su huella (la de la lista de términos). Cada fichero `*.json` es
  `{"esquema": "normativa_elementos_local_v1", "nombres": ["…"]}`: la huella de cada nombre se calcula al leerlo
  (`pit/elementos_modificacion.leer_lista_local`). Sin ella el PIT funciona igual: casa por huella con la red del
  usuario y muestra «elemento <huella>» donde iría el nombre.
- **El Python oficial**: el `python-3.12.10-embed-amd64.zip` de python.org que fija `config/entrega.json`, con su SHA-256 y la firma
  de la Python Software Foundation en `python.exe`, `pythonw.exe` y `python312.dll`.
- **pip-audit** sobre el lock, desde un entorno aparte (`CSG_PIP_AUDIT`), nunca en el entorno del desarrollo. Una vulnerabilidad solo
  pasa justificada en `config/vulnerabilidades_justificadas.json`; el resultado va en `documentos/auditoria_dependencias.json`.
- **La firma de código**: `firmar` usa signtool con el certificado que dice `CSG_FIRMA_ARGUMENTOS` (`/sha1 <huella>` de uno OV en
  su token, o los argumentos `/dlib … /dmdf …` de un servicio de firma en la nube), `CSG_FIRMA_SIGNTOOL` y `CSG_FIRMA_SELLO`. El
  certificado nunca va en git; sin él, `firmar` sin `--final` avisa y deja el fichero sin firmar.

`sumas` escribe `SHA256SUMS` de todo lo que hay en la carpeta de la entrega: el instalador, el complemento, las notas y las licencias.

Lance `ISCC` desde PowerShell o desde `cmd`, no desde el Bash de Git: MSYS toma `/DCandidato=…` por una ruta de Unix y la
convierte, y el instalador no encuentra el candidato.

Use rutas cortas: la de construir se suma a la de cada fichero. El candidato rechaza lo que lleve el nombre de una empresa o un
peso entrenado. La versión sale de un solo sitio, la del paquete (`__version__`): el candidato la toma de ahí y el instalador la
lee de la rueda del candidato, así que no se pasa a mano. Desde el rc6, `ISCC` rechaza `/DVersion`, y `--version` del candidato
solo sirve para ensayar una actualización.

### Complemento de IA (opcional)

El núcleo no trae `torch`: pesa gigas, y convertir, calibrar, cargas nuevas, obras e informes no lo necesitan. El complemento hace
falta para todo lo que usa modelos, que en la 1.0 está activo: entrenar, el gemelo digital (PINN y GRU), el pronóstico por modelos, la
revisión por roles y los modelos locales del asistente. Requisitos del equipo: una **GPU NVIDIA con CUDA** y su controlador; sin ella,
esas funciones dicen que falta la GPU y no usan el procesador. `doctor` informa de la tarjeta, su CUDA y su memoria libre.

Hay dos complementos. El de **inferencia** (`requirements-complemento-ia.txt`, por defecto) trae torch y los modelos del asistente. El
de **capacidades integrales** (`--capacidades integrales`) trae además lo de entrenar (el extra `ml` de `pyproject.toml`: optuna, PEFT,
torch-geometric, neuralforecast, Pyomo…), con torch de CUDA desde el índice oficial de PyTorch y la procedencia de cada rueda; es el
que hace falta para entrenar en el cliente. Se instala con salida a internet, o desde un paquete offline con su `instalacion.lock` y la
carpeta `wheels`. La versión 1.0 no entrega pesos entrenados: se generan en el equipo del cliente. No se entregan git ni el código
fuente: las mejoras del código del asistente solo funcionan en el entorno de desarrollo.

Para preparar ese paquete con CPython 3.12 de 64 bits en Windows, descargue previamente las ruedas
de la lista y sus dependencias a una caché separada y ejecute:

```powershell
python tools/construir_candidato.py complemento-ia --salida D:/entregas/ia --ruedas-cache D:/cache-ia
```

Para el de capacidades integrales, además, el freeze del entorno ya verificado y los recibos de procedencia (Git y torch CUDA):

```powershell
python tools/construir_candidato.py complemento-ia --capacidades integrales --salida D:/entregas/ia-integral --ruedas-cache D:/cache-ia `
  --versiones-capturadas freeze.txt --procedencias procedencias.json --licencias-suplementarias licencias.json
```

La construcción usa esa caché sin red y respeta las versiones del núcleo. Incluye inventario,
avisos y huellas, y rechaza una salida que ya contenga otro paquete. Pruebe primero sobre una copia
separada de la instalación. Con el programa cerrado, desde la carpeta del complemento y usando
el Python entregado en esa copia:

```powershell
python.exe -m pip install --no-index --require-hashes --find-links wheels -r instalacion.lock
python.exe -m pip check
```

La instalación de dependencias no activa modelos. Compruebe su carga y las capacidades con `doctor`
antes de usar esa copia; el paquete del núcleo sigue disponible para volver atrás.
