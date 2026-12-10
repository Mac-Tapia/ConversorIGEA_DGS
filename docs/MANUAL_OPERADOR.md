# Manual del operador de ConverterSmartGrid

El trabajo de cada día, en el orden en que se hace: de la red exportada al entregable. Para instalar, vea `MANUAL_INSTALACION.md`;
para las órdenes de la ventana `cmd` y las del asistente, `MANUAL_ORDENES.md`; para el perfil de la empresa, `PERFIL_EMPRESA.md` y
su plantilla, `documentos\plantilla_perfil_empresa.json`. Todos están en la carpeta `documentos` del programa,
`%LOCALAPPDATA%\Programs\ConverterSmartGrid\documentos`.

## Qué hace y qué no

Lleva a DIgSILENT PowerFactory la red de una distribuidora, la calibra con su medición y estudia en DIgSILENT lo que pasa al
añadir demanda: obras, estudios, informes y planes de inversión.

| Se puede | Cómo se marca |
| --- | --- |
| Cargar la fuente y convertir; importar con «Caso base» verificado; calibrar y recalibrar; cargas nuevas; «Con proyecto» con la escalera de obras; estudios; informes de estudio y de factibilidad con su libro Excel; transferencia de carga | Sin marca |
| Asistente de órdenes, SET nueva y confiabilidad | **Beta**, dicho en su pantalla: revise lo que proponga. Se pueden apagar con `CSG_BETA_APAGADAS` |
| Cada cálculo, con el motor con que se comprobó | Junto al título de su pestaña o paso: «validado», «sin validar» o «no disponible». Un «sin validar» se puede usar, pero revise sus cifras antes de entregarlas |
| Gemelo digital, pronóstico por modelos, revisión por roles y los modelos locales del asistente | Piden el complemento de IA (vea «Instalar el complemento de IA») |

**No hay** en esta versión, como entregable: cortocircuito, coordinación de protecciones, flujo óptimo, flujo armónico ni
evaluación técnico-económica de DIgSILENT. Si alguno aparece en 4.2 Estudios, su marca dice «sin validar» o «no disponible»; el
asistente, si se los pide, explica por qué no los ejecuta.

### Entrenar los modelos

Los modelos se entrenan **en Google Colab**, no en este equipo. Hace falta Google Drive para escritorio con la cuenta de la
organización; sin él, el panel lo dice.

Se entrena todo **en un solo paso**, nada por partes:

1. **Asistente → Entrenar en Colab Pro → Abrir en Colab.** Ese clic sube a Drive, juntas, todas las familias que el
   criterio de reentreno recomienda, con su conjunto de datos completo, y abre el cuaderno; las no recomendadas no se
   suben, y debajo del botón se ve por qué (pocos datos nuevos, el modelo en uso sigue sirviendo…) o qué le falta a cada
   una. En Colab, un solo «Entorno de ejecución → Ejecutar todo»: el cuaderno las entrena todas en el orden de
   dependencias (pronóstico, oráculos PINN, agentes de obras y después los de lenguaje). Al terminar, un solo
   **Traer los candidatos** trae los de todas las familias.

Lo que vuelve **no se activa solo**: pasa una puerta en este equipo y queda «traído sin activar», con su veredicto. Un
modelo que no pasa sus puertas no se usa; sigue el anterior, y **Volver al modelo anterior** está a un clic. Solo se
reentrena con un conjunto de datos **más amplio** que el del último entrenamiento: por eso el criterio no recomienda una
familia sin datos nuevos suficientes. Los datos crecen solos con cada corrida del conversor. En el pronóstico compiten
todos los modelos del módulo; el ganador reemplaza al que está en uso solo si su error es menor. **Detalle por familia**
guarda lo de cada una (**Qué sale**, el dataset regulatorio, las recomendaciones), para consultarlo.

El gemelo tiene dos modelos: el normal y el **por fases**. En una red desequilibrada el oráculo usa el de fases, y en las demás
el normal; los dos van en el mismo paso y cada uno se activa tras su propia puerta. Si falta el que corresponde, usa el otro;
sin ninguno, el cálculo exacto.

**Reentrenar** del asistente y el reentreno del gemelo no entrenan aquí: remiten a «Entrenar en Colab». Para entrenar en este
equipo hace falta la orden expresa `CSG_ENTRENAR_EN_EQUIPO=1` y una GPU NVIDIA con CUDA. El aprendizaje continuo solo decide qué
conviene reentrenar en Colab; para pararlo, `CSG_AUTOENTRENAMIENTO=0`. Las mejoras del código que propone el asistente solo
funcionan en el entorno de desarrollo.

## Instalar el complemento de IA

El programa funciona sin él: convertir, importar, calibrar, cargas nuevas, obras e informes no lo usan. Hace falta para el gemelo
digital, el pronóstico por modelos, la revisión por roles y los modelos locales del asistente.

Necesita una tarjeta NVIDIA con CUDA 12.6, el controlador NVIDIA 560 o posterior (8 GB de memoria de vídeo recomendados) y unos
2,7 GB de disco para el complemento, más sus modelos (unos 5 GB el del asistente y 1 GB el de búsqueda).

1. Pida a quien le entregó el programa el complemento de **la misma versión** que el programa instalado: la que sale bajo el título
   de la web, o en la primera línea de `doctor`. Llega como `ConverterSmartGrid-complemento-ia-<versión>-setup.exe` y unos ficheros
   `setup-*.bin`, que van en la misma carpeta que el `.exe`.
2. Compruebe la huella de cada fichero con la de `SHA256SUMS`, que llega por otro canal:

   ```powershell
   Get-FileHash .\ConverterSmartGrid-complemento-ia-<versión>-setup.exe -Algorithm SHA256
   ```

3. Cierre el programa: cierre su ventana negra. Con el programa abierto, el instalador se niega y lo dice.
4. Ejecute el `.exe`. No pregunta la carpeta: usa la del programa. Verá «Comprobando las huellas e instalando el complemento...»;
   comprueba cada fichero e instala sin salir a internet. Si es de otra versión, dice cuál hace falta. Si algo falla, sale «No se
   pudo instalar el complemento de IA. El programa sigue como estaba.», con el motivo.
5. Compruébelo:

   ```bat
   "%LOCALAPPDATA%\Programs\ConverterSmartGrid\csg.cmd" doctor
   ```

   «Complemento de IA» tiene que decir `[bien]` e «Instalado.», y «GPU NVIDIA con CUDA», su tarjeta y su memoria libre.

Al actualizar el programa a otra versión, instale también el complemento de esa versión. Para quitarlo, en «Aplicaciones instaladas»
de Windows elija **ConverterSmartGrid - complemento de IA**: el programa y sus datos se quedan.

## Probar con la red de ejemplo

Para ver una conversión antes de tener la exportación de su red, la carpeta `documentos` trae una red inventada: dos alimentadores
pequeños, `AL01` y `AL02`, en los tres TXT `RED_ejemplo.txt`, `CARGA_ejemplo.txt` y `BD_Equipo_ejemplo.txt`. No es de ninguna
empresa, y no sirve para estudiar nada en DIgSILENT.

**Por órdenes.** En una ventana de órdenes (tecla Windows, escriba `cmd` e Intro), copie estas dos líneas. Las rutas van completas
porque `csg.cmd` trabaja en la carpeta de datos:

```bat
set "CSG=%LOCALAPPDATA%\Programs\ConverterSmartGrid"
"%CSG%\csg.cmd" convert --red "%CSG%\documentos\RED_ejemplo.txt" --loads "%CSG%\documentos\CARGA_ejemplo.txt" --equipment "%CSG%\documentos\BD_Equipo_ejemplo.txt" --all --source-crs EPSG:32719 --out-dir "%USERPROFILE%\Documents\red_de_ejemplo"
```

Termina con «OK: 2» y «Fallidos: 0», y deja en `Documentos\red_de_ejemplo` un `AL01.dgs` y un `AL02.dgs`, cada uno con su
geografía (`_geography.json`) y su validación. `--source-crs EPSG:32719` es el sistema de coordenadas de la red de ejemplo; con su
red, use el de su exportación o el del perfil.

**Por la web.** En **1 Entrada de datos**, elija los tres TXT de la carpeta `documentos` y siga «El recorrido» hasta convertir.
En «Opciones de conversión», escriba `EPSG:32719` en «CRS de origen».

## La pantalla

A la izquierda, las tarjetas de siempre: **Entrada de datos**, **Opciones de conversión**, **Archivo de informes**, **Cuentas en
la nube** y **Perfil de la empresa**. A la derecha, **Alimentadores** y las pestañas. Abajo, el Registro, con lo que hace cada
trabajo. Arriba, la barra de trabajos en curso, con su «Cancelar».

| Pestaña | Para qué | Necesita la fuente cargada |
| --- | --- | --- |
| «Resultados» | Lo convertido: DGS, validación, manifiesto y descarga en `.zip` | Sí |
| «Plano de la red» | El alimentador sobre el mapa o en unifilar; maniobras y tramos nuevos en una variación, y su estudio | Sí |
| «Cargas en DIgSILENT» | El trabajo en DIgSILENT, en cinco pasos: proyecto, calibración, cargas nuevas, obras y estudios, planificación | No |
| «Evolución de clientes fijos» | Los clientes fijos mes a mes, con su libro Excel | No |
| «Estudio VNR» | El VNR por la Guía del regulador, con el SICODI de la empresa | No |
| «Estudio PIT» | El diagnóstico y el expediente del PIT por área de demanda | No |
| «Estudio VAD» | El estudio de costos del VAD con la empresa modelo | No |
| «Corto plazo», «PIDE», «Largo plazo» | La misma «Cargas en DIgSILENT» con su tipo de análisis fijo y solo sus pasos | No |
| «Biblioteca normativa» | Las normas vigentes que usan los estudios; buscar y comprobar sus fuentes | No |
| «Catálogo de parámetros» | Las fichas de líneas y equipos que faltan, para completarlas | Sí |
| «Sistema completo» | Una red unida por sistema, el escenario base del año 0 y su diagnóstico | Sí |
| «Asistente» | Órdenes en lenguaje natural, preguntas y entrenamiento en Colab | No |

## El recorrido

Cada paso dice para qué sirve, qué necesita, dónde se pulsa, qué entrega y qué hacer si falla.

### 1. Cargar la fuente

| | |
| --- | --- |
| Para qué | Leer la red de la distribuidora |
| Necesita | **Una** fuente por espacio: los tres TXT, una base `.mdb` o un paquete VNR-GIS (`.bak` o el oficial, con **Buscar publicaciones** y **Descargar y usar**). Se reconocen por su contenido, no por el nombre |
| Dónde | Tarjeta **Entrada de datos**; luego **Cargar / listar alimentadores** en **Alimentadores** |
| Entrega | La tabla de alimentadores con lo que falta en cada uno; lo que se puede deducir con el catálogo se deduce y se anota |
| Si falla | El aviso dice qué fichero o columna falta. Nunca mezcle fuentes: «Nuevo espacio» empieza otro trabajo y el anterior se conserva |

En **Empresa del espacio**, escriba el nombre de la distribuidora y pulse **Guardar empresa** si la fuente no lo declara. La empresa de la fuente tiene prioridad. Para retirar el nombre del espacio, vacíe el campo y guarde; si falta en ambos sitios se informa el supuesto. Cambiar este dato no mueve proyectos ya importados. El campo espera mientras se ejecuta un trabajo del motor.

Antes de convertir, cargue el perfil en **Perfil de la empresa** (**Cargar perfil**) y revise el «CRS de origen» en **Opciones
de conversión**. Si el catálogo no cubre la red, complételo en «Catálogo de parámetros»: **1 · Generar catálogo y auditar**,
descargue el libro, rellénelo y **2 · Subir catálogo corregido**.

### 2. Convertir

| | |
| --- | --- |
| Para qué | Un fichero `.dgs` por alimentador, o una red unida |
| Necesita | Los alimentadores elegidos en la tabla |
| Dónde | **Alimentadores**: **Convertir … → DGS**, **Convertir TODOS**, **Unir … en un solo DGS**, **Convertir sistema …** o **Convertir SET …** |
| Entrega | Los DGS con su geografía y su validación; **Descargar todo (.zip)** o la selección |
| Si falla | Se puede cancelar: lo convertido se queda y el alimentador en curso se descarta entero. El resumen dice cuáles fallaron y por qué |

### 3. Importar y verificar el «Caso base»

| | |
| --- | --- |
| Para qué | Crear el proyecto en DIgSILENT con su «Caso base» comprobado |
| Necesita | DIgSILENT con licencia, cerrado a mano (la web lo abre sola) |
| Dónde | **Cargar en DIgSILENT + flujo** en **Alimentadores**. Luego, en «Cargas en DIgSILENT», **1 · Proyecto de DIgSILENT**: **Leer proyectos de DIgSILENT**, elegir el proyecto y, en **1.1 · Caso base**, **Verificar el Caso base**. Un proyecto ya hecho se trae con **Importar un .pfd** |
| Entrega | El proyecto en la carpeta de la empresa; GPS, conexiones y capacidades verificados frente al archivo original. El grupo de conexión y la tensión de baja de las SED se corrigen solos |
| Si falla | Sin «Caso base» verificado no se calibra. Corrija lo físico en DIgSILENT y vuelva a verificar. «No converge»: lea el `historial` del informe |

### 4. Calibrar («Sin proyecto»)

| | |
| --- | --- |
| Para qué | Que cada alimentador dé la máxima medida en su cabecera; solo cambia la demanda |
| Necesita | Los libros de medición del año y los alimentadores marcados, en el orden en que se calibran |
| Dónde | **2 · Alimentadores y calibración**: **2.1 · Libros de medición** (**Elegir carpeta (por años)**); **2.2 · Máxima de cabecera** (**Buscar medidores**, **Buscar la máxima**); **2.3 · Clientes importantes (demanda fija)** (**Cruzar clientes**, **Comparar los criterios de las fijas**); **2.4 · Escalar las demás cargas y ajustar** (**Simular**, luego **Ajustar … en DIgSILENT**) |
| Entrega | Las demandas cuadradas con la máxima propia de cada alimentador, con sus fijas en ese instante; el informe y sus entradas para descargar |
| Si falla | El trabajo dice qué alimentador no cuadró y por qué. Un medidor que mide al revés o con otro factor se corrige en «Correcciones de medidor». Si un transformador impide converger, la calibración lo cambia sola y lo anota |

Antes de recalibrar, **Escanear en DIgSILENT** (en 2.2) lee sin escribir los generadores, los bancos, las variaciones y lo
cambiado a mano. **2.5 · Recalibrar «Sin proyecto»** vuelve a cuadrar con otra máxima sin tocar lo físico.
**2.6 · Recalibrar por año** cuadra cada año con su máxima proyectada: **Generar la proyección** y **Recalibrar**.

### 5. Cargas nuevas («Con proyecto»)

| | |
| --- | --- |
| Para qué | Llevar las cargas nuevas sobre la red calibrada, cada una en su variación |
| Necesita | La red calibrada y convergida |
| Dónde | **3 · Integración de nuevas**: **3.0 · Convergencia** (**Verificar la convergencia en DIgSILENT**); **3.1 · Demandas en bloque**; **3.2 · Una carga nueva** (**Conectar al NMT más cercano**); **3.3 · Cargas nuevas en bloque**, el libro por año. Luego **Revisar la integración**, **Simular en DIgSILENT** y **Aplicar** |
| Entrega | Las cargas en «Con proyecto», el mapa de dónde se conectaron y el resultado del flujo |
| Si falla | Una SED fuera de los alimentadores marcados se omite y se informa. Un lote aplicado se deshace en «Lotes aplicados» |

### 6. Obras: la escalera

| | |
| --- | --- |
| Para qué | Dejar la red en norma con la obra más barata que funcione |
| Necesita | El resultado de «Con proyecto» con algún límite violado. Si ya está en norma, no se proponen obras |
| Dónde | **Proponer obras en escalera** (o **Proponer obras automáticamente** si el estado actual ya viola límites), bajo el resultado de la integración. Para añadir una obra a mano: **4 · Obras y estudios**, **4.1 · Obras de mejora** (**Simular las obras**, **Aplicar las obras**) |
| Entrega | Al menos tres alternativas, de menor a mayor costo (bancos, sección, terna, regulador o SET nueva), calculadas con el oráculo y **validadas en DIgSILENT**; se para en el primer escalón en norma. Si hay un agente de obras aprobado, su propuesta entra como una alternativa más y compite por costo; el Registro dice si la elegida la propuso el agente |
| Si falla | Cada alternativa dice si DIgSILENT la confirmó. Una obra que no cumple no se aplica; **Aplicar en «Con proyecto»** solo la elegida. Lo que el agente propuso y no cumple se descarta con su motivo y le sirve para reentrenarse |

### 7. Estudios

| | |
| --- | --- |
| Para qué | Los estudios del catálogo sobre el proyecto calibrado |
| Dónde | **4.2 · Estudios** (elegir y **Preparar los estudios**, luego **Resumen ejecutivo**); **4.3 · Transferencia de carga** (**Calcular la transferencia en los dos sentidos**) |
| Entrega | Cada estudio con su resultado y su marca de validación; las transferencias solo en un interruptor o seccionador |
| Si falla | El aviso del paso dice qué estudio falló. Uno «no disponible» no se ejecuta |

### 8. Informes

| | |
| --- | --- |
| Para qué | El entregable al cliente o al regulador |
| Dónde | **4.4 · Informes**: **4.4.1 · Análisis eléctrico (informe de estudio)** (**Generar informe de estudio**) y **4.4.2 · Conexión de un cliente nuevo (factibilidad y punto de diseño)** (leer los PDF del solicitante, **Calcular la cargabilidad en DIgSILENT**, **Generar informe de factibilidad**) |
| Entrega | Word, PDF y su libro Excel (**Descargar Word**, **Descargar PDF**, **Descargar libro**); **Enviar por correo** con la vista previa exacta |
| Si falla | El informe sale de lo que guardaron la calibración y las obras al correr. Si «Con proyecto» falló o se canceló, el informe lo dice: no usa un flujo de otra corrida. Sin Excel ni WPS, sale el Word igual |

**Archivo de informes**, a la izquierda, guarda una copia de cada libro e informe en una carpeta de este equipo; nunca borra nada. **Cuentas en la nube** conecta Google Drive para traer ficheros y
publicar el expediente; solo se envía o publica con su clic.

### 9. Planificación: PIDE, largo plazo y gemelo

| | |
| --- | --- |
| Para qué | El plan de inversiones por año y el planeamiento de largo plazo, desde el mismo estudio |
| Dónde | Pestañas «PIDE» y «Largo plazo», o **5 · Planificación PIDE y gemelo digital**: **5.1 · Plan de inversiones (PIDE)** (**Planificar como PIDE** o **Planificar el largo plazo**); **5.2 · Gemelo digital** (**Aprender**, **Revisar deriva**) |
| Entrega | Las obras por año con su prioridad, los formatos de la norma y el procedimiento con lo que falta |
| Si falla | El procedimiento de la norma, arriba, dice qué dato falta en cada paso |

### 10. Estudios regulatorios y clientes fijos

| Pestaña | Qué se pulsa | Entrega |
| --- | --- | --- |
| «Estudio PIT» | **Diagnosticar**, **Armar el expediente**, **Registrar observaciones** | Diagnóstico año a año y expediente del área |
| «Estudio VAD» | **Crear estudio**, **Armar desde el espacio**, **Armar la empresa modelo**, **Armar el Informe Definitivo** | Empresa modelo, observaciones respondidas e Informe Definitivo |
| «Estudio VNR» | **Calcular el VNR** | VNR por sector típico, con su año y su moneda |
| «Evolución de clientes fijos» | **Calcular la evolución**, **Descargar el libro Excel** | Tablero mes a mes |

### 11. El PIT de punta a punta

Por área de demanda, en este orden:

1. **F-100.** Las entradas del F-100 se cargan en la web y el conversor lo construye: los modelos de pronóstico dan
   el F-106, el F-107 y las Tasas, hasta el F-121 (demanda por barra y año).
2. **El `.pfd` vigente.** En «Estudio PIT» se sube o se elige el `.pfd` de la fijación vigente. Siempre se trabaja sobre
   una **copia** en la carpeta del PIT; los modelos del PIT-EDL del operador nunca se borran ni se modifican.
3. **Diagnóstico (caso 20xx_D).** Espera al F-121: si el F-100 no lo trae, el paso dice «Espera» con el motivo y
   **Analizar** no se encola.
4. **Alternativas.** La escalera del oráculo (al menos tres), las de MADRL y el diferimiento de la obra.
5. **Variaciones.** Por periodo, año y obra, como en el `.pfd` vigente.
6. **Caso 20xx_P.** Se confirma en DIgSILENT.
7. **Salidas.** F-200, F-300 (con COyM, módulos y mínimo costo), el `.pfd` exportado y la comparación con el vigente;
   las hojas de trabajo del expediente vigente van en `hojas_vigente/` del expediente.

## Lo que aún no está operativo

Funciona y se puede usar, pero falta su prueba final; revise el resultado antes de entregarlo.

| Qué | Qué falta |
| --- | --- |
| Retomar una calibración interrumpida desde su último flujo bueno | Hoy se vuelve a lanzar; lo ya calibrado no se repite |
| Cancelar un escaneo a medias y descargar su informe desde 2.4 | El escaneo corre hasta el final |
| Recalibrar por año con la proyección | Su corrida completa en DIgSILENT |
| PIDE y largo plazo frente a una cartera aprobada | Su comprobación en DIgSILENT: sale «sin validar» |
| PIT | Su corrida en DIgSILENT: sale «sin validar» |
| VAD y VNR desde los archivos vigentes | La comparación con el VAD y el VNR aprobados y el cuadre de todo el metrado |
| Unifilar por fases del plano | Se muestra la vista simple |
| Agentes que proponen obras y transferencias | Corren en sombra: proponen, no deciden |

## Cosas que conviene saber

- **DIgSILENT se usa de uno en uno.** Los trabajos que lo necesitan esperan su turno; no hace falta hacer nada.
- **Cerrar el navegador no para un trabajo.** Cancélelo desde la barra de trabajos. Si se cerró el servidor a medias, el trabajo aparece como
  interrumpido, con lo que alcanzó a escribir.
- **Tras suspender el equipo, la web vuelve sola** al último trabajo pendiente. En «Cargas en DIgSILENT», «Seguir donde quedó» dice
  qué paso falta.
- **Nada se hace dos veces.** Lo ya calibrado con la misma máxima se salta; un trabajo que falló se repite con sus mismos datos.
- **Un cambio manual en DIgSILENT es intencionado.** El programa avisa; no lo borra.
- **La salida a internet está apagada.** Cada una se activa aparte y dice cuál falta: vea `SEGURIDAD_Y_PRIVACIDAD.md`.
- **Solo en este equipo.** La web escucha en `127.0.0.1`: no se puede abrir desde otro.

## Si algo no va

| Qué se ve | Qué hacer |
| --- | --- |
| No abre, o falta una función | Pulse la versión, junto al título: dice qué falta y cómo arreglarlo |
| Una pestaña con «⚠ aviso» | El aviso espera en el paso del trabajo que no terminó bien: ábralo allí |
| «No converge» | Lea el `historial` del informe: dice lo que informó DIgSILENT, y qué se corrigió antes de importar |
| «No se pudo usar DIgSILENT» | Cierre DIgSILENT si está abierto a mano y vuelva a lanzar |
| Un trabajo «parcial» | El título lista qué alimentador quedó y por qué; lance solo ese |
| Espacio marcado como dañado | Ofrece restaurar su copia anterior |
| Un fichero marcado como no disponible | Vuelva a conectar la unidad; la ruta se conserva |
| Aviso de copia vieja | Haga una copia: vea el manual de instalación |
| Fallo que no entiende | `csg.cmd soporte`, y envíe el `.zip` tras mirarlo |
