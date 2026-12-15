# Spec 041 — Reparto probabilístico de las SED escaladas

Estado: cumplida · Fecha: 2026-10-31 · Origen: petición del usuario, 2026-10-31, al recalibrar
NA293 («ahí debes aplicar la estocástica, incertidumbre y probabilidad en la escalabilidad»;
«la probabilidad debe ser de acuerdo de la mayor potencia a menos de las escaladas»).
Respuestas del usuario: lo incierto es la carga de cada SED escalada; en DIgSILENT se escribe el
P50 y las bandas van en el informe.

## Contexto y objetivo

Hoy todas las SED escaladas (las que no están en la tabla cruzada) llevan un mismo factor sobre
su kVA (spec 006, 015:RF-54): el reparto es una sola foto, como si todos los transformadores
estuvieran igual de cargados en la máxima. No lo están, y nadie sabe cuánto lleva cada uno: una
SED que en la realidad va al 120 % puede salir al 70 % y el estudio no lo avisa.

Se quiere tratar la carga de cada escalada como una variable aleatoria, con más probabilidad de ir
cargada cuanto mayor es su potencia: muchos repartos posibles, todos cuadrados a la misma
cabecera, y de ellos la mediana (P50), que es lo que se escribe, y las bandas y probabilidades por
SED, que van al informe.

## Requisitos funcionales (EARS)

- RF-1: CUANDO se calibra o se recalibra, EL SISTEMA dará a cada SED escalada un factor de
  utilización propio, aleatorio, y generará N repartos.
- RF-2: EL SISTEMA ordenará las escaladas de mayor a menor potencia instalada (kVA) y dará a las
  de mayor potencia más probabilidad de ir cargadas: la utilización esperada de cada una crece con
  su lugar en ese orden, y la suma de todas sigue siendo la que pide la cabecera.
- RF-3: EL SISTEMA tomará la dispersión de los factores de datos reales del mismo alimentador o
  proyecto: la de la utilización (kW / kVA) de las SED fijas en el instante de la máxima, y de
  ellas también cómo cambia la utilización con la potencia (RF-2). SI hay menos fijas que el
  mínimo para estimarlas, ENTONCES usará las del perfil de empresa
  (`calibracion.reparto_probabilistico`); sin ninguna de las dos, no hará el reparto
  probabilístico y lo dirá (no se supone ningún número, constitución P13).
- RF-4: EL SISTEMA cuadrará la P de cada reparto a la cabecera (±1 %) partiendo del factor del
  cuadre determinista, con la Q de las escaladas de ese cuadre y las fijas a escala 1 sin
  tocarlas; el P50 (RF-5) se cuadra entero, P y Q, como cualquier calibración (035:RF-28).
- RF-5: EL SISTEMA escribirá en «Sin proyecto» el reparto P50: por SED, la mediana de su P en los
  N repartos, cuadrado de nuevo a la cabecera; es el que queda en DIgSILENT y se valida como hoy.
  El P50 conserva la P base total del determinista, como cada muestra (RF-1), y sus factores llevan la diferencia: el
  factor con que se cuadra mide la utilización igual que el determinista. (26-11, SM115 desde VNR-GIS con el oráculo,
  083:RF-20: medianas 1,354 veces el reparto; el P50 se cuadró con 0,0397 y la 015:RF-71 lo invalidó frente a 0,05
  con una utilización real de 0,0537.)
- RF-6: EL SISTEMA dirá en el informe y en la web, por SED escalada, su potencia, su P05, P50 y
  P95 de kW y de cargabilidad, y la probabilidad de pasar del 100 % de su transformador; y por
  alimentador, la probabilidad de que alguna barra quede fuera de la banda de tensión del perfil.
- RF-7: EL SISTEMA será reproducible: con la misma semilla (guardada en el informe) los N
  repartos y sus resultados serán los mismos.
- RF-8: EL SISTEMA correrá los N flujos en el mismo caso, sin crear casos ni variaciones nuevas,
  y dejará el caso con el reparto P50 al terminar o al cancelar.

SED con medida (usuario, 2026-10-31: «esto debe ser cuando no existan cargas medidas
suministradas en actualización de cargas en bloque; en algún momento se cargará un archivo de
todas las SED escaladas con sus mediciones reales, donde deberán ser fijas como las tablas
cruzadas»; «es 3.1 demanda en bloque»)

- RF-9: SI una SED tiene su demanda medida en el libro de «3.1 Demandas en bloque» del proyecto,
  ENTONCES EL SISTEMA la calibrará fija a escala 1 con esa medida, como las de la tabla cruzada,
  y no entrará al reparto probabilístico; sin escaladas sin medida, no hay sorteo. Una demanda
  cambiada a mano en DIgSILENT sigue mandando (014:RF-10).
- RF-10: (usuario, 2026-12-01: «implementa la parada automática»; «en nada se debe hacer doble trabajo») EL SISTEMA
  parará los repartos de un alimentador antes de N en cuanto el P50 del reparto deje de moverse: desde 20 muestras,
  cada 10 compara el P50 con el de 10 antes y, si su cambio medio ponderado por los kW de cada SED es menor del 2 % en dos
  comprobaciones seguidas, para y lo dice con cuántas muestras. Con la misma semilla para siempre en la misma muestra.
  En Ica (2026-12-01) los 200 repartos de cada uno de 28 alimentadores tardaban unos 2,4 minutos cada uno, una hora,
  cuando el cuadre del sistema entero tardaba 12 s.
- RF-11: (Pisco, 2026-12-07: una muestra de PA217 que no convergía activó en el ComLdf del proyecto el paso automático y
  la adaptación del modelo, `iopt_lev=1`; se quedaron para las demás muestras y el P50, las cargas no consumieron lo
  escrito y AL209 y PA217 fallaron la validación, con los ajustes guardados en «Sin» y «Con proyecto») EL SISTEMA no
  aplicará los remedios de la escalera del flujo a las muestras ni al P50: la muestra que no converge se descarta y el P50
  que no converge deja el reparto determinista. Los ajustes del flujo solo se quedan en los casos si algún alimentador
  vale con ellos.

- RF-12: (LL202, 2026-12-14: 3 fijas, el 22 % de la cabecera; el reparto no se hizo y el 78 % fue con un factor común
  por kVA. Usuario: «que sea estocástica de acuerdo a su potencia instalada; ninguna SED debe tener valor cero; todas
  deben tener su aporte») SI el alimentador tiene menos fijas que el mínimo de la RF-3 y el perfil no trae
  `calibracion.reparto_probabilistico`, ENTONCES EL SISTEMA tomará la dispersión de la utilización (kW / kVA) de las
  fijas medidas de todos los alimentadores ya calibrados del espacio (la última de cada SED), sin las utilizaciones
  menores del 0,5 % ni mayores del triple de su kVA, y dirá su fuente y cuántas fijas usó. Sin bastantes, lo dice como
  la RF-3. (Con los informes del 14-12: 492 fijas de 66 alimentadores, dispersión 1,21.)

Decisiones (aprobadas por el usuario el 2026-10-31, «haz las correcciones e implementación
correcta según ya manifestado»): N = 200 por defecto (`calibracion.reparto_probabilistico.n` lo
cambia); factor lognormal de media 1, con la media creciente con el kVA (potencia); mínimo de 5
fijas para estimar dispersión y pendiente.

## Fuera de alcance

- La incertidumbre de la medida de cabecera (el usuario eligió solo la de cada SED).
- Alimentadores con central (021): su reparto es por zonas.
- Escribir en DIgSILENT otros percentiles (P95 en casos propios).

## Criterios de finalización

- `grep -rnoE "041:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-9.
- NA293 recalibrado desde la web con el reparto probabilístico: el informe da P05/P50/P95 por SED
  ordenadas por potencia y la probabilidad de sobrecarga, y la misma semilla repite los mismos
  números.
