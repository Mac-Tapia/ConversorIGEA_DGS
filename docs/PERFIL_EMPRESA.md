# Perfil de empresa

Guía para quien configura ConverterSmartGrid en una distribuidora nueva. El programa es universal: lo propio de cada
empresa va en un perfil, nunca en el código. **Sin perfil se puede trabajar**: una clave ausente no bloquea nada, y cada función dice
qué hace sin ella.

## Cómo empezar

En el programa instalado, el perfil es `%LOCALAPPDATA%\ConverterSmartGrid\datos\config\perfil_empresa.json` y las órdenes
de abajo se escriben `csg.cmd validar-perfil …`, desde la carpeta del programa (vea el manual de instalación). La plantilla está en
`documentos\plantilla_perfil_empresa.json`, en la carpeta del programa; en el repositorio, en `config/perfiles/plantilla.json`.
No trae ningún valor: junto a cada clave, su `_comentario_<clave>` dice de quién es el dato, para qué sirve, cómo se escribe y qué
hace el programa sin él. El programa no lee esos comentarios.

1. Copie la plantilla como `perfil_empresa.json` (en el repositorio, `config/perfil_empresa.json`). Ese fichero es local y no se
   comparte.
2. Rellene lo que conozca. `config/perfiles/ficticia.json` muestra uno completo, de una empresa inventada.
3. Compruébelo:

   ```
   convertersmartgrid validar-perfil
   convertersmartgrid validar-perfil --ruta otro_perfil.json
   convertersmartgrid validar-perfil --perfil ficticia --json
   ```

   La orden solo lee. Dice qué valores son imposibles (sale con código 1), qué claves faltan con la función que afectan y qué hace el
   programa sin ellas (sale con 0), y qué claves no conoce, por si hay una errata.

Un perfil puede heredar de otro con `"perfil": "<nombre>"`: sus claves pisan las heredadas y una clave en `null` anula la heredada.
Las secciones `informes`, `estudios`, `calibracion`, `escalera` y `planificacion` se completan clave a clave: dar una clave de la
sección no borra las demás heredadas.

### Perfil de referencia

`config/perfiles/referencia.json` reúne los criterios de planeamiento que el programa traía fijos: el tamaño de banco por tensión,
las secciones de refuerzo, el crecimiento anual de la demanda y los criterios de la SET nueva. Cada uno lleva su `_origen_<clave>`:
si es de la empresa o de una norma, y por qué tiene ese valor. Para adoptarlo, `{"perfil": "referencia"}` y pise lo que no comparta.
Sin perfil, lo normativo (banda de tensión, cargabilidad, tasa y vida útil) sale de su norma, que el aviso cita; lo demás detiene el
estudio que lo necesita con un error que dice la clave y dónde ponerla. En la web, «Perfil de la empresa» › «Criterios de
planeamiento» muestra cada uno con su valor y su origen, y permite cambiarlo.

Para probar un perfil sin datos de una empresa, convierta la red de ejemplo de la carpeta `documentos` como dice
`MANUAL_OPERADOR.md`, «Probar con la red de ejemplo». Las funciones que usan modelos (`gemelo`, entrenar, el asistente local)
necesitan el complemento de IA: vea `MANUAL_OPERADOR.md`, «Instalar el complemento de IA».

## Empresa o norma

Cada clave dice de quién es el dato. **Empresa**: una convención suya, que el programa nunca toma de otra. **Norma**: lo fija una norma
aplicable. Si no se da, el programa puede usar un valor de referencia, y siempre lo avisa. En la 1.0 el alcance es Perú: la frecuencia
es de 60 Hz y las normas de referencia son las peruanas.

## Claves

### Generales

| Clave | Origen | Función afectada | Si falta |
| --- | --- | --- | --- |
| `perfil` | empresa | Herencia de un perfil con nombre | El perfil da sus valores él mismo |
| `empresa` | empresa | Nombre en los informes de planeamiento y el PIDE | Queda el hueco señalado |
| `codigo_empresa` | empresa | Elegir la empresa propia dentro de un paquete VNR-GIS con varias | Se pide si el paquete trae varias |
| `crs_origen` | empresa | Georreferenciar la red: un EPSG proyectado en metros | La web y el CLI lo piden; sin él, se convierte sin GPS |
| `patron_sed_medicion` | empresa | Expresión regular de las SED que solo son medición | No se excluye ninguna por su nombre |
| `vnr_patron_tipo_cable` | empresa | Expresión regular de los tipos de cable de una fuente VNR-GIS (código, norma o capa); opcional | Se deduce de la capa y de la norma; si nada lo dice, aéreo, y se anota |
| `escala_diagrama` | empresa | Unidades de diagrama por metro del DGS | La escala del motor |
| `forma_alimentador` | empresa | Expresión regular de los nombres de alimentador; solo avisa | No se avisa de ninguno |
| `patron_libro_clientes` | empresa | Reconocer los libros de clientes: una expresión o varias, con grupos `mes` y `anio` | Se eligen a mano |
| `carpeta_proyectos_pf` | empresa | Carpeta de DIgSILENT de los proyectos | «ConverterSmartGrid» |
| `raices_llm` | empresa | Carpetas que puede leer el asistente local | Solo las del proyecto |
| `estructura` | empresa | Zonales, SET y sistemas: un JSON aparte junto al perfil | La de la propia fuente si la trae |
| `centrales_termicas` | empresa | Medidores de una central dentro de un alimentador | Se conectan desde la web |
| `correcciones_por_alimentador` | empresa | Factor y valor absoluto de las hojas de cabecera por prefijo de alimentador, antes de calibrar y recalibrar (039:RF-57) | Factor 1; valen las registradas por medidor |
| `calendario_feriados` | norma | Código de dos letras del país cuyo calendario de `config/calendarios/` entra en el pronóstico | No se distinguen los feriados |
| `clima` | empresa | `latitud`, `longitud`, `lugar` y `desde` del punto cuya temperatura horaria (Open-Meteo) entra en el pronóstico | Sin temperatura |
| `exogenas_anuales` | empresa | `registro` (carpeta de `config/exogenas/` con su `registro_anual.xlsx`) y `region`: el PBI y la población del corto y el largo plazo | Sin PBI ni población |
| `vias` | empresa | Trazar enlaces por la vía pública con un servicio externo | Línea recta, sin salir a la red |
| `normas` | norma | Normas de calidad distintas de la principal | Solo la principal |
| `gemelo` | empresa | Modelos que no se venden en la 1.0 | Sin efecto |
| `asistente` | empresa | Subtipos de estudio del asistente | Los del programa |
| `valle` | empresa | Puntos de la búsqueda de la ventana de valle | Los del programa |
| `obras_graficas` | empresa | Color y achurado de las obras nuevas en los diagramas de DIgSILENT: `color_indice` (color de la paleta de DIgSILENT; 2 es el rojo), `coloreado` (`variaciones`, `etapa_de_registro`, `ubicacion_original` o null), `paginas` (101 datos básicos, 102 flujo de carga…), y `grafico`, `conector` y `normal` con atributos de `IntGrf` e `IntGrfcon` («color» es el de `color_indice`) | El color 1 de la paleta, «Modificaciones en variaciones» en 101 y 102, sin atributos de símbolo |

### Límites de los estudios

| Clave | Origen | Función afectada | Si falta |
| --- | --- | --- | --- |
| `editor_ajuste_m` | empresa | Proponer el ajuste de un extremo a un nodo cercano en el plano de la red | El plano propone el ajuste dentro de 5 m y dice que es el radio de por defecto |
| `estudios.tension_min_pu` | norma | Juzgar la tensión | Los estudios usan 0,95 de referencia; los informes lo piden en la web |
| `estudios.tension_max_pu` | norma | Juzgar la tensión | Los estudios usan 1,05 de referencia; los informes lo piden en la web |
| `estudios.cargabilidad_max_pct` | norma | Juzgar la cargabilidad | Los estudios usan 100 % de referencia; los informes lo piden en la web |

Los informes los piden porque concluyen con ellos ante el regulador.

### Protecciones

| Clave | Origen | Función afectada | Si falta |
| --- | --- | --- | --- |
| `protecciones.cti_s` | empresa | Intervalo de coordinación entre primaria y respaldo, en segundos | La coordinación no se evalúa y lo dice |
| `protecciones.factor_sensibilidad` | empresa | Corriente de falla mínima entre el arranque de cada dispositivo | La sensibilidad no se evalúa y lo dice |
| `protecciones.margen_poder_corte` | empresa | Poder de corte mínimo entre la corriente de falla máxima | El poder de corte no se evalúa y lo dice |

Ninguno tiene valor de referencia (spec 049): un CTI supuesto aprobaría o rechazaría parejas
que la empresa no ha juzgado. Los ajustes de cada dispositivo van en la hoja «Protecciones» del
libro de la empresa.

### Calibración

| Clave | Origen | Función afectada | Si falta |
| --- | --- | --- | --- |
| `calibracion.factor_potencia_cargas` | empresa | FP de las SED escaladas | Se conserva el de la fuente |
| `calibracion.factor_potencia_minimo_fijas` | empresa | Mínimo de los clientes fijos | Su FP medido |
| `calibracion.factor_potencia_minimo_escaladas` | empresa | Cuánto puede bajar para cuadrar la reactiva de cabecera | No baja |
| `calibracion.bancos_kvar_por_tension` | empresa | Tamaño de banco por tensión, `{"kV": kvar}`; con él se completa también un banco de la fuente sin capacidad (±1,5 % de la tensión, hasta 0,2 kV) | El banco sin capacidad no se escribe y su aviso pide la clave; se omite la alternativa de bancos y se avisa |
| `calibracion.transformadores_sed` | norma | Fichas de los transformadores nuevos de SED | Se avisa de la sobrecarga sin proponer transformador |
| `calibracion.reparto_probabilistico` | empresa | Reparto probabilístico de las SED escaladas | Reparto determinista |

### Informes

| Clave | Origen | Función afectada | Si falta |
| --- | --- | --- | --- |
| `informes.moneda` | empresa | Rótulo de la moneda en informes y pantallas | «moneda de la empresa»: no se supone ninguna |
| `informes.modelo_estudio` | empresa | Forma del informe de estudio: un `.docx` suyo | Plantilla neutra, y se dice |
| `informes.modelo_factibilidad` | empresa | Forma del informe de factibilidad: un `.docx` suyo | Plantilla neutra, y se dice |
| `informes.modelo_libro` | empresa | Libro Excel de cada informe | Sin libro, y se dice |
| `informes.modelo_planeamiento` | empresa | Forma de los documentos de planeamiento | Documento en blanco |
| `informes.bandas_tension_pct` | empresa | Coloreado por tensión de las figuras: % crecientes | Se pide en la web; sin dato, sale de la banda de tensión, con aviso |
| `informes.bandas_cargabilidad_pct` | empresa | Coloreado por cargabilidad de las figuras: % crecientes | Se pide en la web; sin dato, sale del umbral, con aviso |
| `informes.proyecto_transmision` | empresa | Transformador de la SET en la factibilidad | Esa sección queda señalada |
| `informes.cabecera` | empresa | Rótulos de la cabecera del modelo donde van n.º y referencia | Queda como en el modelo |
| `informes.norma` | norma | Norma de calidad que citan los textos | No nombran ninguna |
| `informes.regulador` | norma | Regulador que citan los textos | No nombran ninguno |
| `informes.libro_perdidas` | empresa | Leer las pérdidas reconocidas de su libro | Se escriben a mano |
| `informes.libro_informe` | empresa | Plano del libro Excel del informe | Sin libro, y se dice |

Si la empresa declara un modelo y el fichero no está, el informe da un error con la ruta: cree tener su forma, y no se le entrega
otra sin que lo pida. Si no declara ninguno, sale con la plantilla neutra y lo dicen la pantalla, el Registro y el JSON del informe.

### Obras y planificación

| Clave | Origen | Función afectada | Si falta |
| --- | --- | --- | --- |
| `escalera.moneda` | empresa | Moneda del costo de las obras | Sin rótulo de moneda |
| `escalera.secciones_normalizadas` | empresa | Conductores de refuerzo | La escalera de obras se detiene y pide la clave |
| `escalera.migrar_desde_kv` | empresa | Tensión de origen elegida para una migración | Sin el par completo se omite solo el cambio de nivel, con motivo |
| `escalera.migrar_a_kv` | empresa | Tensión de destino elegida; finita, positiva y distinta de la de origen | No se completa con una tensión de muestra; un valor explícito inválido se rechaza antes de operar |
| `escalera.costos_unitarios` | empresa | Costo de bancos y reguladores | Esas variantes se evalúan sin elegirse por costo |
| `escalera.costos_osinergmin` | norma | Costo estándar de Osinergmin de las alternativas que el libro CAPEX no trae (072:RF-46): `fuentes` del SICODI con la forma de `pit.costos` (`lector` `sicodi`, `fichero` del espacio, `sha256`, vigencia, `resolucion`, `anio`, `moneda`, `url`, `fecha_descarga`), `sector_tipico`, `estructura` y `codigos` (alternativa → código con su letra de tensión); vale la vigente hoy | Se costean con el perfil y, si tampoco, se deducen o se toman de referencia, por confirmar |
| `escalera.conductor_terna` | empresa | Conductor de los dos circuitos de una terna nueva: `{"aereo": código, "cable": código}`, códigos como los de `secciones_normalizadas`. El tramo más delgado pasa a él y la terna es del mismo; el de igual o más corriente añade la de su tipo (042:RF-98, RF-99) | La terna se añade del mismo tipo del tramo, con aviso |
| `escalera.alternativas` | empresa | Alternativas de obras por alimentador, un entero de 3 a 6; otro valor es un error (042:RF-105, RF-106) | Se presentan 3 |
| `planificacion.tasa_regulada` | norma | Evaluación económica | El 12 % del art. 79 de la Ley de Concesiones Eléctricas, citado en el aviso |
| `planificacion.vida_util_anios` | norma | Evaluación económica y SET nueva | Los 30 años de la RCD 217-2013-OS/CD, citados en el aviso |
| `planificacion.crecimiento_demanda_anual` | empresa | Crecimiento anual para el largo plazo y para el alimentador sin tasa medida | La tasa medida de cada alimentador; si ninguno la tiene, el estudio se detiene y pide la clave |
| `planificacion.horizonte_set_anios` | empresa | Años con que se dimensiona la SET nueva | La vida útil que dé la empresa; sin ella, el diseño de la SET se detiene y pide la clave |
| `planificacion.factor_seguridad_set` | empresa | Margen de la SET nueva diseñada con la tasa de crecimiento | El diseño de la SET se detiene y pide la clave |
| `planificacion.factor_seguridad_set_sin_tasa` | empresa | Margen de lo que se dimensiona sin contar el crecimiento (SET, regulador, elevador) | El de `factor_seguridad_set`; sin ninguno, la obra que lo usa se detiene y pide la clave |
| `planificacion.set_nueva_desde_kw` | empresa | Suma de cargas nuevas en kW desde la que se estudia una SET nueva | No se propone SET nueva y se dice qué clave falta |
| `planificacion.radio_zona_set_km` | empresa | Radio en km de la zona que atiende una SET nueva | No se propone SET nueva y se dice qué clave falta |
| `planificacion.capex` | empresa | Leer el libro CAPEX | Sin costo del libro, y se dice |
| `planificacion.tarifas` | empresa | Evaluación privada del PIDE | Queda señalada como pendiente |
| `pit.areas` | empresa | Plan de Inversiones en Transmisión: cada área de demanda con su código, sus titulares, sus SET, los alimentadores de cada SET, la tensión mínima del ámbito (`tension_min_kv`), a qué área va cada elemento compartido (`compartidos`), los sistemas eléctricos del área (`sistemas_electricos`: sistema → SET; sin ellos no hay F-102 por sistema) la barra de cada alimentador si la SET tiene varias barras de carga (`barra_de_alimentador`) y el número oficial del Área de Demanda (`area_demanda`; el 15 lleva la RM 129-2009 en el diagnóstico de tensión) | El PIT no se estudia: no se supone ningún área |
| `pit.ubicacion` | empresa | Ubicación del área (`costa`, `sierra` o `selva`) para el porcentaje del COyM cuando el área se deduce del F-100 (107:RF-280); con `pit.areas`, va en `pit.areas[].ubicacion` | El COyM es un hueco nombrado y la obra queda sin costo |
| `pit.libro_red` | empresa | Libro de la red de transmisión del área, en .xlsx, .xlsm, .xls o .xlsb: `hoja` (una, una lista o ninguna: entonces se recorren todas y se avisa de las que no traen el contrato), `fila_cabecera` (opcional: se busca por contenido) y `columnas` (clave del contrato → encabezado del libro) | La red sale del proyecto de transmisión de DIgSILENT |
| `pit.libro_cuadros` | empresa | Libro modelo de los cuadros del PIT: `modelo` y, por cuadro, `hoja` y `celda` inicial | Los cuadros quedan en el expediente, sin libro, y se dice |
| `pit.usuarios_libres` | empresa | Usuarios libres del área para el PIT (F-113 a F-118): cada uno con su nombre, su alimentador, su máxima demanda en kW y, si lo tiene, su año de ingreso (calendario o del PIDE); las demandas incorporadas salen del libro de cargas nuevas | F-113 a F-118 llevan solo las demandas incorporadas del libro de cargas nuevas; sin ellas, salen vacíos con su aviso |
| `pit.limites` | norma | Cargabilidad del diagnóstico del PIT si el registro normativo no la da; los límites de tensión, como respaldo explícito de la barra a la que le falta un dato para su criterio de la norma (con su origen y un aviso) | Los del registro; sin cargabilidad, el diagnóstico se detiene y la nombra; la barra sin datos queda con un hueco nombrado |
| `pit.barras` | empresa | Por barra de la red del área, lo que la red no trae para su criterio de tensión: `entrega` (sí o no), `tipo_red` (`urbana`, `urbano_rural`, `rural` o `ser`) y `tension_operacion_kv` (tensión de operación del COES, base de la RM 129-2009 en el Área 15); lo de la red manda | Lo que falte es un hueco nombrado de esa barra en el diagnóstico |
| `pit.emergencia_rm129` | empresa | `{"aplica": true, "sustento": "<texto>"}`: el N-1 de las barras con la RM 129-2009 usa su rango de emergencia (0,90-1,10 p.u. desde 220 kV; 0,90-1,05 p.u. hasta 138 kV) porque el estudio sustenta su importancia (nota 2 del art. 10); sale un aviso con el sustento y la nota | El N-1 va con el rango normal (0,95-1,05 p.u.); `aplica` true sin sustento es un error que lo nombra |
| `pit.costos` | norma | Costos de las alternativas del PIT por ámbito (`transmision`): cada fuente con `lector` (`modulos_transmision` o `sicodi`), `fichero` del espacio de trabajo, `sha256`, vigencia (`vigencia_desde`, `vigencia_hasta`), `resolucion`, `anio`, `moneda`, `url`, `fecha_descarga` y, para los módulos, `columnas`, `hoja` y `unidad`; vale la vigente en la fecha de apertura | Las alternativas no se comparan: el expediente sale de diagnóstico, con el pendiente que lo dice |
| `pit.frecuencia_hz` | empresa | Frecuencia del sistema en Hz, para la susceptancia B de las líneas del F-002 | La columna B del F-002 queda vacía con su motivo |
| `pit.modulos_obra` | norma | Módulo estándar de cada clase de obra (`transformador`, `terna`, `compensacion`…): un módulo (`codigo`, `ambito`, `unidad`) o la lista de sus variantes, cada una con su `kv`, su `sn_mva` y sus `devanados`, o su `q_mvar`; se toma la menor que cubre el equipo (107:RF-248) | La clase sin módulo no se plantea, y se dice |
| `pit.digsilent.caso_origen` | empresa | `carpeta` y `caso` del `.pfd` base del que salen la red del área y los casos de cada año (107:RF-243) | No se exporta ni se construye sobre el `.pfd` base, y se dice |
| `pit.digsilent.cargas_f121` | empresa | Código del F-121 → cargas del `.pfd` base; manda sobre lo deducido (107:RF-242) | Se deducen del F-100 del propio periodo de la base |
| `pit.digsilent.barras_f121` | empresa | Código del F-121 → barra del modelo, cuyas cargas en el caso de origen llevan su demanda (107:RF-242) | El código sin carga queda nombrado con su causa |

### Cargas nuevas

| Clave | Origen | Función afectada | Si falta |
| --- | --- | --- | --- |
| `cargas_nuevas.distancia_max_al_nodo_m` | empresa | Distancia máxima de una carga nueva a su nodo de media más cercano; más lejos, la fila se rechaza con su propuesta de corrección (004:RF-73) | Manda el radio del propio alimentador |

`escalera` y `planificacion` tienen más claves técnicas (tolerancias, sorteos, módulos de SET, ternas). Sus valores de referencia se
aplican con aviso, y cada una se valida al usarse.

## Valores que no vienen del perfil

Se conservan a propósito, y se dicen para que nadie los tome por convención de una empresa:

- Los formatos F01 a F15 del PIDE se expresan en US$, porque así los define la norma de planificación.
- La evaluación técnico-económica de DIgSILENT rotula sus costos en US$: es el rótulo de su módulo.
- Una red reconstruida sin tensión conocida usa una tensión provisional, y lo anota en su informe de reconstrucción.
- Una SET nueva sin tensión de alta en el libro ni en el perfil supone la de subtransmisión de la distribución, y lo anota.
