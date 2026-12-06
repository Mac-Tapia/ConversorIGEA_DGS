# ADR-013 · Los estudios por año salen de la proyección aceptada y de un solo juego de casos por año

- Estado: pendiente
- Fecha: 2026-12-05
- Specs: spec 030, spec 031, spec 042, spec 072, spec 107, spec 108
- Elementos C4: proyeccion, casosAnio, calibration, optimizer, planning, pit, vad
- Tareas: 030 T4
- Evidencia: `src/convertersmartgrid/presentacion/web/services.py::_pronostico_primero`, `src/convertersmartgrid/adaptadores/proyeccion_anual.py::proyeccion_aceptada`, `src/convertersmartgrid/adaptadores/proyeccion_anual.py::alcance_anual`, `tools/pide_pf.py::casos_del_anio`, `src/convertersmartgrid/aplicacion/escalera_optima.py::con_valor_presente`, `src/convertersmartgrid/dominio/pit/norma.py::anios_de_programacion`, `src/convertersmartgrid/aplicacion/vad/pide_vad.py::incorporar_pide`, `config/pide_universal_2017.json~RM 428-2017-MEM/DM`
- Pendiente en: 030 T4 (todos los casos por año del corto plazo, en DIgSILENT)

## Contexto

El corto plazo, el PIDE, el PIT y el VAD miran la red en años distintos: el PIDE en los años 04 a 07 de detalle y
04, 08, 12, 16 y 20 de largo plazo (RM 428-2017-MEM/DM, prepublicada, de referencia), el PIT en los años 1 a 5, 8 y
10 de la Norma Tarifas (RCD 217-2013), y el VAD recibe el PIDE aprobado en series de 4 años. Hasta el 05-12 cada
módulo podía escalar la demanda por su cuenta, y el C4 no decía de dónde salía el crecimiento de cada año.

## Decisión

Un solo origen del crecimiento y un solo juego de casos por año:

1. El «Caso base» se calibra con lo medido (año 00). La proyección anual (031) se genera después, dentro del
   PIDE (`_pronostico_primero`), con el modelo elegido por métricas; solo cuenta si el operador la acepta.
   Sin una aceptada, el factor de cada año es la tasa del perfil, que el operador puede fijar a mano.
2. Los casos de cada año (030) se copian de los calibrados a «PIDE/Año NN» y escalan lo calibrado con el factor del
   año: los años siguientes no se recalibran.
3. Cada obra de la escalera (042) lleva su año de entrada y su valor presente, y los años siguientes la heredan.
4. El PIT toma sus años de su norma y el VAD el PIDE aprobado: los dos leen la misma proyección.

## Alternativa descartada

Recalibrar cada año con su propia demanda: no hay medición de los años futuros, y cada recalibración movería las
fijas y las escaladas del año 00 sin una medida que lo respalde.

## Consecuencias

Una proyección aceptada cambia a la vez el corto plazo, el PIDE y el PIT. Una escalera de obras que corre antes del
primer PIDE usa la tasa del perfil, porque todavía no hay proyección aceptada. La anualidad del VAD no se cuenta
desde el año de entrada de cada obra, y el VAD no devuelve al PIDE lo que ya reconoce (RM 428, numeral 5.4): quedan
fuera de esta decisión.

## Contratos afectados

El factor de cada año de `alcance_anual` y la carpeta «PIDE/Año NN» de los casos de DIgSILENT.

## Vuelta atrás

Escalar cada estudio con la tasa del perfil, sin leer la proyección aceptada: los casos por año se siguen copiando
igual.
