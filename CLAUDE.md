# ConverterSmartGrid → DIgSILENT PowerFactory DGS

Convierte los TXT (RED, CARGA, BD_Equipo) en ficheros `.dgs`
que se importan en PowerFactory, un alimentador por fichero o todos en una red unida.

## Entorno

- Python **3.12 exacto**, en `.venv` (`.venv/Scripts/python.exe`). La API de PowerFactory 2024 solo carga en 3.12.
- Instalación: `pip install -r requirements.txt`; incluye el cierre de versiones verificado para CPython 3.12/Windows. Los drivers opcionales de VNR-GIS, aparte con `pip install -r requirements-drivers.txt`. Frontend: `cd frontend && npm ci && npm run build`.
- Web: `run_gui.bat` o `convertersmartgrid-web`. CLI: `convertersmartgrid convert --red ... --loads ... --equipment ... --all --out-dir out --workers 0`.

## Skills del proyecto

- `.claude/skills/convertersmartgrid-backend/SKILL.md`: reglas del motor, la escala y la API. **Léelo antes de tocar `src/convertersmartgrid/`.**
- `.claude/skills/convertersmartgrid-frontend/SKILL.md`: UX y checklist de la interfaz web (React en `frontend/`). Léelo antes de tocar `frontend/src/` o `src/convertersmartgrid/presentacion/web/`.
- `.claude/skills/convertersmartgrid-spec/SKILL.md`: desarrollo guiado por especificaciones. Toda funcionalidad o reorganización que no sea un arreglo de una línea empieza por `specs/NNN-*/spec.md` (requisitos `RF-n` en EARS), luego plan y tareas; las pruebas citan `NNN:RF-n`.

## Especificaciones

- `docs/constitution.md`: principios innegociables, cada uno con cómo se comprueba.
- `specs/NNN-<nombre>/{spec,plan,tasks}.md`: una carpeta por funcionalidad. El estado de cada spec
  se escribe solo en su línea `Estado:` (borrador, aprobada, implementada, cumplida, reservada o
  retirada); `specs/README.md` lo reúne con sus RF y tareas abiertas y lo genera
  `python tools/estado_specs.py --escribir` (spec 033). Esta tabla debe decir lo mismo: la suite lo
  comprueba. El detalle y la evidencia de cada spec están en sus tareas; la revisión de numeración y
  trazabilidad, en git (`git show 2fd22a65:docs/REVISION_SPECS_2026-10-29.md`, retirado el 2026-11-24); la arquitectura, en `docs/ARQUITECTURA.md`.

  | Spec | Estado | Pendiente |
  | --- | --- | --- |
  | 001 Reorganización: una responsabilidad, un sitio | cumplida |  |
  | 002 Arquitectura por capas y módulos enchufables | aprobada | falta T16 (en la web real: una conversión corre mientras una recalibración actualiza demandas en DIgSILENT) y T20 (DIgSILENT: cancelada y relanzada sin repetir); T18 cerrada (05-12, la preparación de la calibración por alimentador en paralelo, RF-47), T19 cerrada (05-12, la cadena de `sistema_web.py` retoma, se cancela y deja su error), T21 cerrada (05-12, el contrato de cada módulo en `dominio/contratos_modulos.py`, con `docs/CONTRATOS_MODULOS.md` generado) y T22 cerrada (05-12, su lista cerrada al integrar el lote 2) |
  | 003 Integración web y retiro de la GUI (rama `feat/integracion-web-retiro-gui`) | retirada |  |
  | 004 Cargas en un proyecto existente de DIgSILENT | implementada | falta T47 (DIgSILENT: el carril de cualquier proyecto); T43 a T46 y T48 cerradas (11-12: la tasa en la web, la recalibración en cadena por un rango de tasas, el carril de cualquier proyecto y la capacidad juzgada con la máxima medida, RF-128 a RF-137) |
  | 005 Carpeta de proyectos importados en DIgSILENT | cumplida |  |
  | 006 Ajuste de las demandas a la máxima de cabecera | cumplida | — |
  | 007 Cargas nuevas sobre el alimentador ajustado, una variación por carga | cumplida |  |
  | 008 Pestaña «Cargas en DIgSILENT» en tres pasos | cumplida | — |
  | 009 Inventario del repositorio: cada fichero con su módulo y su spec | cumplida |  |
  | 010 Trazado GPS de las líneas | cumplida |  |
  | 011 Estudios y obras de mejora sobre la red calibrada | cumplida | |
  | 012 Confiabilidad y capacidad de la red calibrada | cumplida | — |
  | 013 Mes de análisis y transferencia entre dos alimentadores | cumplida |  |
  | 014 Calibración y cambios del operador en «Sin proyecto», cargas nuevas en «Con proyecto» | cumplida |  |
  | 015 «Caso base» verificado de una vez; «Sin proyecto» solo calibra cargas | cumplida | — |
  | 016 Troncal por el camino más largo, enlace entre alimentadores y conexión en un tramo | implementada | falta T23 (DIgSILENT) |
  | 017 Informes de estudio eléctrico y de factibilidad de suministro | cumplida |  |
  | 018 Spec 018 - Vínculo de proyectos de DIgSILENT compartido entre espacios de trabajo | cumplida |  |
  | 019 Arnés de DIgSILENT: acceso exclusivo, conexión única y obras enchufables | cumplida |  |
  | 020 SED fijas sobrecargadas: aviso y transformadores nuevos desde la web | cumplida | — |
  | 021 Maniobras en el extremo de la línea, SED unidas a su barra, curvas de todos los alimentadores y central térmica en la calibración | implementada | falta T38b (DIgSILENT: CA101 con la tensión de la barra de 10 kV de su SET, RF-96 y RF-97) |
  | 022 Red unida por zonal y SET | implementada | falta T47 (DIgSILENT), T56 (DIgSILENT), T58 (DIgSILENT), T60 (DIgSILENT), T62 (DIgSILENT), T71 (DIgSILENT) |
  | 023 VNR-GIS desde la copia de SQL Server de cualquier concesionaria | cumplida |  |
  | 024 PINN como oráculo y gemelo digital de la red calibrada | cumplida |  |
  | 025 Calibración por año de medición | cumplida | T34 cerrada (21-12, con las sondas de Pisco y Nasca del 18-12); todas sus tareas cerradas |
  | 026 Asistente de órdenes en lenguaje natural que conoce, vigila y mejora el conversor | cumplida | T16 cerrada (21-11, e2e F04 ampliada de MEJ19b); todas sus tareas cerradas |
  | 027 Cierre del agente en producción: datos, entrenamiento robusto, verificación y operación | aprobada | T11 (T26 cerrada el 22-11 sin Codex, por orden del usuario) |
  | 028 Escaneo del alimentador antes de recalibrar | cumplida | T25 cerrada (18-12, Ica por la web: 11 calibraciones cortadas retomadas desde su factor); todas sus tareas cerradas |
  | 029 Crecimiento de la demanda por alimentador desde la medición de cabecera | cumplida |  |
  | 030 Los años del PIDE en casos y escenarios de DIgSILENT | cumplida | T4b cerrada (09-12, con la corrida de Pisco del 07-12: «Año 00» a «Año 04» con sus tres casos); T4 cerrada (09-12, su código y pruebas); T5 cerrada (06-12, recalibrar por año desde la web, RF-21 a RF-27) |
  | 031 Proyección de la demanda para todos los años del PIDE, con el mejor modelo por métricas | cumplida | T13 cerrada (16-12, con la recalibración de Pisco del 12-12); T12 y T14 cerradas (05-12, RF-31 a RF-42: la proyección entra antes de calibrar con el modelo elegido, la tasa manual como opción y la Tabla N.° 1 del art. 7 de la RM 428-2017) |
  | 032 «Caso base» con los datos originales; fichas y potencias en «Sin proyecto» | cumplida |  |
  | 033 Trazabilidad y estado de las specs | cumplida |  |
  | 034 Motor base de conversión y contrato universal de fuentes | cumplida |  |
  | 035 Fijas de la tabla en el instante de la máxima, Q de cabecera con bancos y unidades de DIgSILENT | cumplida | — |
  | 036 Auditoría de raíz y correcciones del arranque | cumplida |  |
  | 037 Caso «Cargas nuevas» en los estudios de la web | cumplida |  |
  | 038 Pertenencia de las SED y notas en la web | implementada | falta T5 (DIgSILENT: las fijas fuera de su alimentador, en la calibración de Pisco) |
  | 039 Fijas del máximo del mes o coincidentes con la cabecera | cumplida | T40 cerrada (16-12, con la recalibración de LL202 del 14-12); todas sus tareas cerradas |
  | 040 Cargas del bloque sin duplicados, y ampliaciones de clientes existentes | cumplida | T7 cerrada (05-12, en DIgSILENT: Pisco por sistema sin cargas duplicadas); todas sus tareas cerradas |
  | 041 Reparto probabilístico de las SED escaladas | cumplida |  |
  | 042 «Con proyecto»: escalera de obras carga a carga y SET nueva para las que no caben | aprobada | falta T97 (DIgSILENT), T103 (DIgSILENT), T105 (DIgSILENT), T121 (DIgSILENT), T122, T126 (DIgSILENT), T130 (DIgSILENT), T139 (DIgSILENT), T141 (DIgSILENT), T147 (DIgSILENT), T164 (DIgSILENT: los problemas técnicos en un informe real), T160 (DIgSILENT) |
  | 043 Consolidación y gobierno de modelos | aprobada | falta T9 y T13 (la 050 aprende de los episodios de las órdenes); T11 y T12 cerradas (05-12, L4: la traza de cada orden del asistente y su medida en el harness) |
  | 044 Evaluación causal y verificación completa | cumplida |  |
  | 045 Gemelo físico y contratos PINN/GNN | cumplida | T6 cerrada (22-11, en la GPU: el híbrido aprobado en global y en sus familias); todas sus tareas cerradas |
  | 046 Pronóstico causal multihorizonte | cumplida |  |
  | 047 Asistente estructurado y revisión por roles | aprobada | falta T4 y T7 (GPU); la revisión por roles cerrada (24-11: la 047q pasa en los dos modos, T8 a T25) |
  | 048 Optimización mixta evolutiva y PNL | cumplida |  |
  | 049 Protecciones nativas y coordinación | cumplida |  |
  | 050 Aprendizaje continuo integrado | aprobada | falta T3b, T4b, T5b y T12 (los episodios de los agentes en el ciclo) |
  | 051 Medición de cabecera en libro ancho: una columna por alimentador | cumplida |  |
  | 052 Optimización de «Con proyecto» con el oráculo y confirmación en DIgSILENT | cumplida |  |
  | 053 El catálogo de fichas crece con cada código nuevo | cumplida |  |
  | 054 Fases reales en el DGS: tramos y SED monofásicos y bifásicos | implementada | falta T9 (DIgSILENT) |
  | 055 Estructura de sistemas y SET desde la propia fuente, para cualquier empresa | cumplida |  |
  | 056 Nombres y mensajes según la fuente: cada fuente con sus propias palabras | cumplida |  |
  | 057 El «Caso base» llega convergido: el oráculo corrige antes de importar | cumplida |  |
  | 058 ConverterSmartGrid: el proyecto sin el nombre de otra empresa | aprobada | falta T6 |
  | 059 La fuente es la del fichero que se carga, sin valor por defecto | cumplida |  |
  | 060 Correcciones verificables del aprendizaje | cumplida |  |
  | 061 Observación y operación integrada del agente | cumplida | T1–T5 cerradas; evidencia en git (`git show 2fd22a65:docs/INTEGRACION_MONITOR_AGENTE_2026-11-01.md`, retirado el 2026-11-24) |
  | 062 Retención diaria de ejecuciones y temporales | cumplida | T7 cerrada (16-12, la revisión diaria de la web en la raíz por tipos); todas sus tareas cerradas |
  | 063 Evaluación de conexión y operación comercial en un paso, para cualquier alimentador | cumplida |  |
  | 064 Arnés de DIgSILENT sin atajos: un turno para todos y estado restituido | cumplida | — |
  | 065 Cierre verificable de la auditoría integral | aprobada | ampliada el 06-12 con la raíz de datos por tipos (RF-27 a RF-33, T18 a T21 cerradas): falta T22 (la migración real de esta máquina con `tools/migrar_datos_por_tipo.py`, con la web parada) |
  | 066 Cada informe con su libro Excel, según el perfil de la empresa | cumplida |  |
  | 067 Asistente operativo: revisión, planes, modelos y tareas que funcionan desde la web | cumplida | |
  | 068 Dataset real del maestro: órdenes del operador, etiquetas de plata y currículo con su estilo | cumplida |  |
  | 069 Intérprete de órdenes con codificador preentrenado y clase «ninguna» | aprobada | falta T7 |
  | 070 El asistente opera el conversor de punta a punta | implementada | falta T11 (DIgSILENT); T28 cerrada (16-12, la corrida de Colab de la segunda vuelta); T31 cerrada (09-12, las líneas del registro de la web sin citas, con su prueba estática); T29 cerrada (05-12, L4: comprobar antes de un efecto y cortar el bucle sin progreso) y T30 (05-12, L7: el «Registro» sin citas); T22 cerrada (24-11: candidato rechazado con su diagnóstico, y el modelo en uso se abre otra vez, T27) |
  | 071 Puertas de los modelos antes de entrenar: PINN en su red, un puntero, sin autoentrenamiento y una guardia de GPU | cumplida |  |
  | 072 PIDE y planeamiento de largo plazo: dos entregables desde un mismo estudio | aprobada | la Norma del PIDE (prepublicada), Anexo, cubierta entera el 08-12 (182 unidades, ninguna parcial; T55 a T59 cerradas, RF-122 a RF-185); falta T9b y T34 (DIgSILENT: el PIDE de la empresa de referencia reproducido contra su cartera aprobada), T37 (Colab) y T51b (DIgSILENT: el N-1, la confiabilidad y las alternativas de seguridad por año en una corrida real); T51 cerrada (09-12, su código) |
  | 073 El número de bancos lo define la tensión en las ventanas de valle | implementada | falta T15 (DIgSILENT) |
  | 074 Piloto multiagente en obras (MAPPO-GAT lagrangiano): medir antes de aprender | aprobada | falta T11 y T12 (Colab, la escalera en Pisco) y T8; T13 cerrada (03-12, ajustes de MAPPO tras Colab: minilotes, valor normalizado, multiplicadores con tope, métricas) |
  | 075 Validación cruzada con las órdenes confirmadas, y Ollama no adivina cuando el modelo ve charla | cumplida |  |
  | 076 Preguntas de metodología y criterios por entregable, del flujo, de la arquitectura y de la web | cumplida |  |
  | 077 El asistente lee skills, documentos, código y API del proyecto, y un MCP local de solo lectura | cumplida | |
  | 078 Las señales de convergencia dicen lo que devolvió DIgSILENT, y el asistente importa un grupo ya convertido | cumplida |  |
  | 079 Afinado real del intérprete de órdenes: las últimas capas del codificador junto con sus cabezas | cumplida |  |
  | 080 Acceso directo a los paquetes VNR-GIS de cada distribuidora | cumplida | T19 cerrada (22-11, en DIgSILENT); todas sus tareas cerradas |
  | 081 Los fallos reales no se repiten: comprobaciones permanentes, solución con los oráculos y mejora continua | cumplida |  |
  | 082 El oráculo calcula todo lo del modelo, y por fases | aprobada | ampliada el 03-12 (el gemelo por fases): T11 cerrada (09-12, cada alimentador en su subred, con Pisco); T12 cerrada (09-12, la tensión de la peor fase en todos los guiones); falta T13 (DIgSILENT); T58 y T59 cerradas (29-12: el año leído con su flujo, y la carga a escala cero vale cero); T46 cerrada (29-12: 200 variantes medidas, 200 de acuerdo, Wilson 0,981); T33, T34 y T44 cerradas (21-12: cada desacuerdo de la 09.5 clasificado, NA203 con la mitad reforzada y 0 falsos factibles en las versiones 16.1 y 17.1) y T35 (quedan diferencias de magnitud junto al límite); T36 cerrada (09-12, RF-114 a RF-117: la obra llega a la mitad del tramo partido, el regulador por su lado sin fuente, solo lo que mide DIgSILENT y las barras de la carga nueva sin «Sin proyecto»; reevaluada fuera de DIgSILENT, Wilson 0,905 en 935 filas) T37 (09-12, RF-118: la puerta decide con la versión vigente del oráculo y dice cuántas filas le faltan) y T38 (09-12, RF-119 a RF-123: ternas apiladas, barra propia de la carga, regulador por tomas, susceptancia y conductor de la terna como `obras_pf.py`) |
  | 083 El oráculo antes de calibrar y recalibrar | cumplida | T26 cerrada (04-12, en DIgSILENT: NA205 con el oráculo en sus zonas); todas sus tareas cerradas |
  | 084 Seis reglas del operador pasan de notas a requisitos con prueba | cumplida |  |
  | 085 Órdenes del maestro con grupos apartados, y la puerta de órdenes sin humanas suficientes | cumplida |  |
  | 086 Puesta en operación comercial: versión 1.0 instalable, segura y probada de punta a punta | aprobada | T9, T36, T34 (T41, opcional: no bloquea); T40 y T32 cerradas (05-12, con la rc8 instalada: importación real y NJA202 aprobado por el usuario); T124 cerrada (21-12, «Recalibrar por año» de AL104 desde una web de prueba: ocho casos convergen y cumplen) y T135 (RF-191, la carpeta de DIgSILENT del perfil activo); T125 cerrada (21-12, una tasa guardada y borrada en la web real, en un espacio de prueba); T128 y T129 cerradas (09-12, e2e f13 a f16 en verde) |
  | 087 Selección de obras con el oráculo, métodos probabilísticos y medición de la mejora | implementada | falta T41 (DIgSILENT), T46 (DIgSILENT), T47 (DIgSILENT), T48 (DIgSILENT), T53 (DIgSILENT), T51 (DIgSILENT), T62 (DIgSILENT), T64 (DIgSILENT), T66 (DIgSILENT), T68 (DIgSILENT), T70 (DIgSILENT), T72 (DIgSILENT), T79 (DIgSILENT) |
  | 088 Q negativa desde el factor de potencia | cumplida |  |
  | 089 Pronóstico de demanda en un módulo: datos vivos, limpieza, tres clases y backtest por método | aprobada | falta T18 (iTransformer en la cabecera: código y prueba en CPU hechos, falta la corrida en Colab); T7 y T19 cerradas (05-12, con la corrida de Colab del 29-11) |
  | 090 La arquitectura se cataloga sola: todos los módulos, el asistente y su equipo | cumplida |  |
  | 091 De la calibración al estudio, en su orden y sin avisos que engañen | implementada | falta T13 (DIgSILENT: el cuadre y el diagnóstico de Pisco); T11 cerrada (09-12, el resumen ejecutivo de Nasca sin recalibrar); T10 cerrada (05-12); T12 cerrada (07-12, RF-39 a RF-41: cuadre de la máxima y diagnóstico de «Con proyecto» al final de toda orden); T14 cerrada (07-12, RF-42 y RF-43: la máxima de la última calibración de cada alimentador y el cuadre por zonas de la central); T15 cerrada (07-12, RF-44: los estudios con la última calibración de cada alimentador pedido); T16 cerrada (07-12, RF-42 a RF-44 tras la revisión: sin pedidos, todos los calibrados; los intentos fallidos no tapan la aplicada; la zona quieta no decide) |
  | 092 El «Caso base» de una red reconstruida se verifica con lo que hay en disco | cumplida |  |
  | 093 La sigla de la carga nombra la carga nueva y su variación | cumplida |  |
  | 094 Perfil de tensión en la calibración y bancos ubicados según el perfil | cumplida |  |
  | 095 Escaladas proporcionales a su potencia instalada | cumplida |  |
  | 096 Tras suspender el equipo, la web vuelve sola al último trabajo pendiente | cumplida |  |
  | 097 Vectores multilingües para la búsqueda del asistente | cumplida | T5 cerrada (21-11): se queda nomic-embed-text; todas sus tareas cerradas |
  | 098 La transferencia de carga del operador, en la calibración y en las obras | implementada | falta T40 (DIgSILENT), T42 (DIgSILENT), T44 (DIgSILENT), T47 (DIgSILENT), T49 (DIgSILENT) |
  | 099 Cargas del libro duplicadas por el nombre del cliente | cumplida |  |
  | 100 Aceptación automática por versión, sin tareas pendientes por proyecto | cumplida | T4 cerrada (28-11, la matriz entera aceptada sobre 1ec36ff5); todas sus tareas cerradas |
  | 101 La calibración cambia sola los transformadores que impiden converger | implementada | falta T12 y T14 (DIgSILENT); T15 y T16 cerradas (11-12, RF-28 y RF-29: nada físico en recalibración ni en proyecto existente, salvo reponer desde el origen lo que no deja converger) |
  | 102 Puerta de calidad: ningún commit ni subida con la suite en rojo | aprobada | falta T12, T13, T14, T15, T16, T17, T20 |
  | 103 DIgSILENT de cualquier versión instalada | cumplida |  |
  | 104 Los libros nuevos de demanda se reconocen solos | cumplida |  |
  | 105 Evolución de los clientes fijos de cualquier alimentador | cumplida |  |
  | 106 Un turno de GPU para la suite y los entrenamientos, con plazo y diciendo quién lo tiene | cumplida | T9 cerrada (26-11, RF-26: la suite nocturna no hereda la temporal de la web); todas sus tareas cerradas |
  | 107 Plan de Inversiones en Transmisión (PIT) del sistema secundario y complementario | aprobada | falta T142 a T149 (se cierran con el expediente real en curso); T150 a T153 cerradas (27-12, el F-100 de 2025 con las 113 cargas nuevas); desde el 09-12, el F-100 del periodo nuevo desde sus fuentes (RF-210 a RF-237): T106 a T108, T110 y T111 cerradas (09-12: la modificación 2025 reconstruida hoja a hoja, y el recorrido en el navegador), T109 cerrada (09-12: 53 de 81 tensiones del F-102 y del F-120 desde la barra de sus cargas en el modelo, ninguna distinta); el PIT sobre el .pfd de un periodo cargado desde la web (RF-161 a RF-189): T80 a T85, T89 y T90 cerradas (el vigente reconstruido sobre su copia sin sus obras 2025-2029, 3 684 de 3 684 cargas iguales); T86 y T88 cerradas (09-12: el panel del .pfd con su build, y las 17 hojas del expediente vigente con su generador, RF-190 a RF-203), T91 a T93 cerradas (el diagnóstico espera al F-121, RF-204, y el flujo en el manual, RF-205); T112 a T124 cerradas (23-12, RF-242 a RF-285: el PIT sobre el .pfd del periodo anterior con el F-100 vigente, las observaciones, los clientes y las alternativas de los PIT anteriores en tres libros, y la red de partida contrastada con el F-202); falta T87 (DIgSILENT); la Norma Tarifas (RCD 217-2013) cubierta entera el 08-12 (313 unidades, ninguna parcial; T74 a T79 cerradas, con el DS 022-2009-EM del Usuario Libre); falta T65 y T73 (DIgSILENT); T113 cerrada (21-12, RF-239: las 292 líneas con tipo de torre o por tramos, con la impedancia del elemento); T64 cerrada (09-12: el motor de la 030 en el expediente por años, «PIT/Año NN» en `tools/pit_pf.py` y `por_anios` en la web) |
  | 108 Estudio de costos del VAD con la empresa modelo eficiente | cumplida | todas sus tareas cerradas; T67 cerrada (09-12, la pestaña «Estudio VNR» por la web); T83 cerrada por funcionalidad (09-12: el VNR total con las partidas sin costo en el SICODI vigente declaradas y el costo de la empresa con sustento desde la web, RF-156 a RF-160 con T87 a T91); T81, T82 y T84 a T86 cerradas (09-12: la letra del SICODI en su nivel, las variables por sistema del VAD vigente, las conexiones excluidas por norma, la red BT por su red y su letra y el parcial de la empresa, RF-151 a RF-155); T66 y T70 cerradas (09-12: el estudio VNR por la web con el expediente real y el cuadre del metrado, con las filas de los formatos por subcomponente, RF-150); T38 cerrada (09-12: el PIDE `v2` desde `plan_por_anios` de la 030) |
  | 109 Fuentes y expedientes en la nube (Google Drive y OneDrive) desde la web | cumplida | — |
  | 110 Envío de informes por correo (Gmail y Outlook) desde la web | cumplida | |
  | 111 Editor eléctrico sobre el plano GIS, con los resultados en el mismo trazo | cumplida | desde el 07-12, el unifilar con React Flow y ELK, con las fases de cada tramo y los resultados por fase (RF-35 a RF-39): T36 cerrada (07-12, los valores por fase del motor abierto en las capas); T37 y T38 cerradas (09-12, en el navegador y con una red real por fases); todas sus tareas cerradas |
  | 112 Datasets de referencia anonimizados y benchmarks reproducibles | aprobada | falta T16 (corrida con los paquetes públicos); T18 y T19 cerradas (21-11, MEJ32) |
  | 113 Entrenamiento remoto en Colab con evaluación local | aprobada | falta T7, T26, T28, T29, T30 y T39 (Colab, las lanza el usuario), T8, T34 (06-12: reentreno con criterios solo en la H100 y las correcciones de la auditoría del ciclo, RF-94 a RF-116) y T36 a T38 (07-12: el paquete del MADRL con la huella de las reglas, el corpus de los cuatro sistemas y de las empresas desde VNR-GIS con seudónimos, y las demostraciones, el diagnóstico y la recompensa del PIDE, RF-118 a RF-128) |
  | 114 Agente MASAC que aprende a operar el conversor | aprobada | T1, T3 y T4 cerradas (27-11, en CPU y en la web, en sombra); falta T2, T5 a T8, T12, T14 a T21 (escalera en Pisco, BenchMARL y AC-MASAC, control en sombra; desde el 02-12, aprender de cada corrida y cooperar con el LLM, el PINN y el pronóstico; T16 a T19 con su código y sus pruebas desde el 03-12, falta DIgSILENT y Colab); T13 cerrada (01-12, red real); T22 cerrada (03-12, contrato de versiones); desde el 03-12 las obras las propone MAPPO-GAT y MASAC hace las transferencias de 2 o 3 alimentadores (T23 a T26 cerradas; falta T27 en Colab y T28 en una red real); desde el 03-12 la norma y la metodología de VAD, PIDE, PIT y VNR en los agentes, el gemelo, los optimizadores y el asistente, y el PIT con la escalera de distribución, el F-100 y las obras aprobadas vinculantes (T29 a T38 cerradas; falta T39 y T40 en DIgSILENT; T41 cerrada el 09-12, el PIT aprobado del AD08 reproducido con cada diferencia explicada; T43 cerrada el 09-12, los criterios N-1 y las lecciones de Osinergmin como reglas citadas); T44 cerrada (09-12, la e2e F14: el banco en la tarjeta del agente en sombra); T47 cerrada (07-12, las reglas del conversor en un registro común para la escalera y los agentes, RF-108 a RF-113); desde el 07-12 el MADRL toma el control del conversor (RF-114 a RF-122): T49 a T52, T54 y T56 cerradas (09-12: sistemas y empresas por años, recompensa con CAPEX/SICODI y Pareto, el agente por la web real, arnés de hilos, módulos y puertas), y T42 (09-12, los enganches de la norma en la web y el F-100 por barra); falta T53 (estudios abiertos); T48 cerrada (09-12, las fases de Pisco desde su DGS); T55 cerrada (09-12, el director con el Ollama local y el RAG, 20 de 20 planes válidos), T45 cerrada (09-12, los agentes con la escalera, factibles en Pisco) y T15 con (a), (b) y (d) en sombra por hora (09-12; falta la puerta de la (c) en DIgSILENT); desde el 07-12 con qué entrena (RF-123 a RF-126): T58 a T60 cerradas (las carteras de PIDE como demostraciones del coordinador, el diagnóstico del PIDE de los tres casos y la recompensa de «Con proyecto» con los criterios de selección de alternativas), falta T57 (los cuatro sistemas y las distribuidoras desde su VNR-GIS oficial) y T61 (Colab); T62 cerrada (07-12, las reglas del registro en producción: episodios con cuadre y diagnóstico, modos y protegidos en la sombra), falta T63 (DIgSILENT: el `aUsage` de los acopladores en el gemelo); T73 y T74 cerradas (17-12: el Dec-POMDP del conversor entero, sacado del código y comprobado contra él, RF-150 a RF-156), T75 cerrada (19-12); falta T76 (19-12: las reglas del 12-12 en el registro, después de Colab) |
  | 115 Elementos y tipos de DIgSILENT según su manual: un catálogo para el conversor, el motor abierto y la web | implementada | falta T7 (DIgSILENT: Pisco actualizado con el catálogo); T4 cerrada (09-12, NA203 importado con el código actual lleva `chr_name` y `dat_src`); T1, T2 y T5 cerradas (05-12) |
  | 116 Antecedentes vigentes: el VAD, el VNR y el PIDE nuevos parten del aprobado | aprobada | falta T32 (la historia de los planes en el paquete del asistente) y T31 cerrada (27-12, las observaciones del VAD en la base); falta T7b (el corpus real) y T15 (la corrida real sobre los 306 comprimidos del corpus); T24 cerrada (21-12, los trabajos de una web real en `pasos`); T12 a T14 y T16 a T23 cerradas (17-12: el extractor archivo por archivo, la base SQLite incremental con su calidad y sus episodios, y los episodios del conversor con la tupla Dec-POMDP) |
  | 117 Motor abierto en paralelo a DIgSILENT: cada estudio con los dos, y sin DIgSILENT con el abierto | implementada | falta T12 y T16 (DIgSILENT: Pisco con los dos motores y la paridad de lo que reciben los agentes); T13 cerrada (09-12: la web sin DIgSILENT, con `CSG_SIN_DIGSILENT=1`, convierte, calibra con el motor abierto y estudia Pisco en el navegador); T3 a T11, T14 y T15 cerradas (09-12: caso abierto por año, flujo, cortocircuito IEC 60909, N-1 y apertura, balance y condensadores, series, PV y alojamiento, fiabilidad, calibración abierta, despacho en paralelo en la web e informes con el motor de cada tabla, y lo que piden los agentes de la 114) |
  | 118 Conversor unificado: diagnóstico que decide, búsqueda global de obras, aprendizaje de lo medido y tiempo por etapa | aprobada | 15-12: la base de obras en SQLite como única vía del oráculo y la búsqueda global (NSGA-II) en sombra, en integración desde `wt_1512_unificado`; faltan T8, T10, T12 a T14, T16, T18 a T21, T23, T24, T30, T33, T37, T40, T49, T72 y T76; T89 a T96 cerradas (29-12: las obras siguen a lo que se añade después, y los años, a las obras, la demanda y la operación de hoy); T58, T62 y T67 cerradas (16 y 17-12, en DIgSILENT) |

  Las convenciones de cada empresa (CRS de origen, patrón de SED de medición, escala,
  carpeta de DIgSILENT) van en `config/perfil_empresa.json`, local y fuera de git, que
  puede heredar de un perfil de `config/perfiles/` (`{"perfil": "electro_dunas"}`); los
  alias de tipos de línea en `config/line_type_aliases.json`, también local. Sin perfil
  no se supone nada: el CRS se pide y ninguna SED se excluye por su nombre.
- `CODIGO_FUENTE.md` lista cada fichero de `src/`, `tools/` y `frontend/src/` con su spec.
  **Un fichero nuevo entra en el índice en el mismo cambio**: `tests/test_inventario.py`
  (spec 009) falla si falta, si una herramienta no responde a `--help`, si una función de
  `src/` no la usa nada o si una spec con sus tareas hechas tiene un RF sin prueba.
- `docs/ARQUITECTURA_CATALOGO.md` lo genera `tools/generar_arquitectura.py` (spec 090) y no se edita a mano: los ganchos de `.githooks/`
  lo regeneran en cada commit y fusión (`python tools/generar_arquitectura.py --instalar-ganchos`, una vez por clon). Un fichero nuevo
  entra solo; su subsistema se asigna en `docs/architecture/subsistemas.json`.
- Los tres planes que quedan en `docs/superpowers/plans/` y `docs/POWERFACTORY_ACCEPTANCE.md` con
  `docs/runbooks/three-source-production-acceptance.md` se quedan solo porque la evaluación sellada de la 077
  (`docs/evaluaciones/077/EVALUACION_ABSTENCION_077.json`) los espera como fuente; no tienen requisitos ni casillas. Lo demás histórico
  se retiró el 2026-11-24 y sus citas apuntan a git (`git show 2fd22a65:<ruta>`).

## Pruebas

`<DATOS>` es la carpeta local de los datos de prueba de la distribuidora, fuera de git: su ruta y los nombres reales de sus ficheros no se escriben en el repositorio público (MEJ7-NOMBRES); los fija el entorno de la suite de integración, también fuera de git.

```bash
.venv/Scripts/python.exe -m pytest -q                      # sintéticas: omiten las de datos reales
CSG_RED="<DATOS>/referencia_retirada_20261102/RED_030826(1).txt" CSG_LOADS="<DATOS>/referencia_retirada_20261102/CARGA_030826(1).txt" \
CSG_EQUIPMENT="<DATOS>/referencia_retirada_20261102/BD_Equipo_V261124 (1)(1).txt" .venv/Scripts/python.exe -m pytest -q
```

La puerta de calidad (spec 102) lo exige: el gancho `pre-commit` corre las pruebas de gobierno y las del commit, y
`pre-push` la suite completa sin fallidas ni omitidas (~80 min), con las variables de `config/suite_completa.json`
(local, fuera de git; ejemplo en `config/suite_completa.example.json`), **solo al subir a `main`** (102:RF-18). El
trabajo diario va en una rama propia y sube sin esperar; GitHub Actions corre allí la sintética y el frontend, y la suite
completa se corre una vez al integrar en `main`. Si la puerta del commit corrió la suite entera y cayó, el siguiente
intento de la misma rama y cabeza corre solo sus fallidas, la selección de su diff y las de gobierno, hasta tres veces
(102:RF-49 a RF-55; nunca en la subida a `main`). Se activan una vez por clon con
`python tools/generar_arquitectura.py --instalar-ganchos`.

Sin las tres variables `CSG_*`, la mayoría de las pruebas de integración se omiten en
silencio y la suite «pasa» sin haber probado nada real. `CSG_TXT_DIR` no basta. La suite se da
por buena solo sin ninguna omitida: con las nueve variables (las tres de los TXT, las dos
de Access de abajo, `CSG_DEMANDA_DIR="<DATOS>/referencia_retirada_20261102"`,
`CSG_VNR_BAK="<DATOS>/referencia_retirada_20261102/Empresa A VNRGIS/DAT_VNR/EMPA_VNR_24_APR.bak"`, con SQL Server
Express en marcha, spec 023, y las dos de los PDF del solicitante, spec 017:
`CSG_SOLICITUD_PDF="<DATOS>/referencia_retirada_20261102/Carta_Sol_Fact_AMPC_480A1000.pdf"` e
`CSG_SOLICITUD_DIR="<DATOS>/referencia_retirada_20261102/ampliaciondecarga"`, y el histórico de interrupciones
de la confiabilidad, spec 012: `CSG_INTERRUPCIONES="<DATOS>/referencia_retirada_20261102/BASE INTERRUPCIONES 2020 - 2026.xlsx"`) y `-rs` pasan todas. El OCR de esas
pruebas usa Tesseract; el idioma `spa` puede ir en `~/.convertersmartgrid/tessdata` (o `CSG_TESSDATA`)
si no se puede escribir en la carpeta de Tesseract.

Las pruebas nativas de las T4 (044, 045, 048, 049) no conectan con DIgSILENT desde pytest (084:RF-21): `tools/aceptacion_nativa.py` hace la corrida real y deja la evidencia con sus huellas, y las pruebas la releen con `CSG_EVIDENCIA_NATIVA=<carpeta>` (fuera de git, con datos de la distribuidora; la vigente, del 2026-11-10 con las relecturas tras retirar la obra, está en `<repositorio>/datos/registros/evidencia_nativa/20261110_PE10_t4b`). Sin ella se omiten y la suite no se da por buena.

La prueba del servidor MCP real (spec 077) pide `CSG_MCP_PYTHON` o el `.venv_mcp` del repositorio, un intérprete aparte con
`requirements-mcp.txt` (fijado con huella, `pip install --require-hashes`): el paquete es opcional y no se instala en `.venv`.
Con el intérprete y sin el paquete, falla; sin ninguno, se omite y la suite no se da por buena (077:RF-75, RF-76).

La comprobación de que el intérprete no entrena con lo que lo examina (097:RF-21) pide `CSG_ASISTENTE_REAL`, la carpeta del
asistente con sus órdenes (`ejemplos.jsonl`, `ordenes_maestro.jsonl`; desde el 2026-12-06, en la raíz de datos por
tipos, `<datos>/registros/asistente`, con las etiquetas del maestro en `<datos>/datasets/maestro_real`, 065:RF-29). La
prueba la copia a una temporal y nunca escribe en ella.

Las pruebas de los agentes de obras sobre una red real (114 T13; usuario, 2026-12-01: «la red Pisco existe, nada
debería ser sintético») piden `CSG_RED_SISTEMA`: la carpeta, fuera de git, con el `grafo.json` del gemelo de un sistema
real y el `parametros.json` de su modo sombra (en este equipo, `D:/csg/datos_redes/pisco_vnr_20261128`, con su
`LEEME.txt`). Sin ella se omiten y la suite no se da por buena.

La lectura real de la cartera del PIDE aprobado (072:RF-77, RF-80; spec 116) pide `CSG_ANTECEDENTES`: la configuración
local de los antecedentes de PIDE, VAD y VNR, fuera de git (en este equipo,
`D:/csg/PM_IMPL/ANTECEDENTES/antecedentes_conversor.json`; ejemplo en `config/antecedentes.example.json`). La prueba
registra en una temporal y nunca escribe en ella. Sin ella se omite y la suite no se da por buena.

La lectura de un libro de demanda F-100 publicado (107:RF-54, RF-56) pide `CSG_PIT_F100`: la ruta, fuera de git, de un
F-100 de un expediente del PIT (en este equipo, el del Área de Demanda 8 bajo `D:/csg/NORMATIVA_OSINERGMIN/empresas/`). La
prueba lo registra en una temporal y nunca escribe en él. Sin ella se omite y la suite no se da por buena. El análisis
de la estructura de un `.pfd` del PIT frente a su F-121 (107:RF-184) pide además `CSG_PFD_DIAGNOSTICO`: el diagnóstico
`csg-pfd-diagnostico-v1` de `tools/pfd_diagnostico.py` de ese `.pfd`, fuera de git. Sin él se omite y la suite no se da
por buena. Las tensiones del F-102 y del F-120 desde el modelo (107:RF-235) piden `CSG_PIT_F100_MOD`, el F-100 de la
modificación, y `CSG_PIT_PFD_DIAG`, el diagnóstico de su `.pfd` con la barra y la tensión de cada carga, fuera de git.

La concordancia del veredicto del oráculo de obras con DIgSILENT (082:RF-18) pide `CSG_CONCORDANCIA_OBRAS`: un conjunto
congelado (`.json` de `concordancia_oraculo.congelar`) o la carpeta, fuera de git, con las `variantes_medidas.jsonl` que deja
la web al medir variantes (087:RF-17, junto a la cola de DIgSILENT). El 2026-12-03 no había ninguna en este equipo. Sin ella
se omite y la suite no se da por buena.

La comparación con la línea base de la 001 (001:RF-14) pide `CSG_CATALOGO_PROYECTO`: el `catalogo_parametros.xlsx` con el
que se hizo esa línea base (en el árbol principal, `input/catalogo_parametros.xlsx`). Durante la suite el checkout no
presta su `input/` (106:RF-17), así que sin esta variable la línea base nunca coincidiría y sus pruebas se omitirían.

Para la vía Access (`tests/test_access_input.py`) hacen falta dos bases, porque la red
más reciente no trae catálogo de equipos:
`CSG_MDB="<DATOS>/260919BaseDatos/202603/260924.mdb"` e
`CSG_EQUIPMENT_MDB="<DATOS>/260919BaseDatos/202603/BASE JUL25 1.mdb"`.

Las fuentes son independientes: un TXT, una `.mdb` o un paquete VNR-GIS se convierten
y se prueban cada uno por su cuenta, sean de la empresa y la fecha que sean. No hay
pruebas que comparen una fuente con otra (se retiraron el 2026-10-14). Con las cinco
variables a la vez la suite pasa entera; solo dos pruebas de la demanda medida piden
además `CSG_DEMANDA_DIR`.

## Probar en DIgSILENT

- Siempre por la web, como el operador: un sistema eléctrico entero con
  `.venv/Scripts/python.exe tools/sistema_web.py --espacio <id> --zonal Pisco --demanda-dir <DATOS>/referencia_retirada_20261102 --periodo 2026`
  (convierte, importa y calibra; retoma lo hecho). Cada alimentador con su máxima propia de todo el año y sus fijas en
  ese instante (`--maxima propia`, por defecto); antes de lanzar, mirar con qué máxima está calibrado cada uno y no usar
  `--recalibrar-todo` salvo que se pida: la huella (028:RF-47) salta lo que ya está. Nada de guiones del scratchpad que
  repitan la API.
- Tras cambiar `src/convertersmartgrid/presentacion/web/` o `src/convertersmartgrid/*.py` que use la web, reiniciarla: parar
  el proceso del puerto 8765 y abrir el acceso directo «ConverterSmartGrid» del escritorio.
  Los guiones de `tools/` no: el servidor de DIgSILENT los carga de nuevo en cada orden.
- Parar un cliente no para el trabajo de la web: cancelarlo con `POST /api/jobs/<id>/cancel`.
- Una sonda suelta conecta con `pf_arnes.conectar('nombre')`, sin `PYTHONPATH` (019:RF-16);
  si el servidor de la web está ocioso, le pide que se cierre (019:RF-14). Su salida va
  línea a línea (019:RF-15). Solo sobre proyectos importados, nunca con datos inventados.
- En el Bash de esta máquina, un heredoc reduce cada barra invertida doble a una sola: rutas con `/`, `re.escape`
  para las rutas en expresiones, y los ficheros largos con la herramienta de escribir.
- Un flujo que no converge dice lo que informa DIgSILENT en el `historial` del informe:
  leerlo antes de tocar nada (Chincha: TM196 con su factor de escala en 13,7).

## Reglas que más se rompen

- Una fuente por vez: TXT, MDB y VNR-GIS son entradas distintas, de empresas y fechas distintas. Nunca se mezclan en una conversión, una línea base, una prueba, un espacio de la web ni una orden: cada una se carga, se convierte, se prueba y se regenera sola (`linea_base_001.json` del TXT, `linea_base_001_mdb.json` de Access, cada una con su orden). Ninguna prueba compara una con otra y ningún mensaje pide la otra fuente ni la misma fecha.
- Universal: TXT, MDB y VNR-GIS de cualquier distribuidora. Empresa A es un caso de prueba; sus convenciones (CRS `EPSG:32718`, SED `M…`, escala NA295) van en un perfil de empresa, nunca como valor por defecto (constitución P13).
- El número de alimentadores es variable (10, 50, 200…): nada de recorrer una tabla entera por alimentador, y nada de tamaños fijos en las pruebas. Ver la sección «Escala» del skill.
- Dos disposiciones de los TXT (reducida y completa): todo cambio en el lector se prueba con las dos.
- Determinismo: el DGS es idéntico byte a byte con `workers=1` y con `workers>1`.
- Idioma: código, comentarios, mensajes y commits en español, con el estilo de los existentes. Los comentarios explican **por qué**, con el caso real que lo motivó.
- Los datos de prueba se retiraron del proyecto el 2026-11-02: están en `<DATOS>/referencia_retirada_20261102` y la web los carga por su ruta; ningún código los lee directamente. Esos ficheros y `<DATOS>` son datos de la distribuidora: nunca se publican ni se suben a git. Desde el 2026-10-27 el usuario autoriza leerlos (sin `deny` en `.claude/settings.json`) para diagnosticar; las pruebas los siguen leyendo por las variables `CSG_*`.
