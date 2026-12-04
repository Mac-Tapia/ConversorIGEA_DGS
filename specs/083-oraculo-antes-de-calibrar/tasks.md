# Tareas — Spec 083

- [x] T1 Búsqueda de factores en el oráculo. (RF-1, RF-2, RF-3, RF-4)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py` en verde.
- [x] T2 Enganche en la calibración, con su informe. (RF-1, RF-4, RF-5, RF-6)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py tests/test_ajuste_proyecto_guion.py` en verde.
- [x] T4 Cuadre robusto: casi en cero, factor quieto, intervalo y Broyden. (RF-7, RF-10, RF-11, RF-12, RF-13)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py tests/test_ajuste_cabecera.py` en verde.
- [x] T5 Transformadores sin pedirlos y arranque de la última calibración. (RF-8, RF-9)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py tests/test_sistema_web.py` en verde.
- [x] T6 El registro de cada cliente sin «maestro_lib», y la Q con su precisión. (RF-14, RF-15)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py tests/test_demanda_medida.py` en verde.
- [x] T7 Motores de flujo sobre la misma red. (RF-16, RF-17, RF-18, RF-19)
      Hecho cuando: `pytest -q tests/test_motores_flujo.py -rs` en verde y sin omitidas.
- [x] T8 Las muestras del reparto probabilístico en el oráculo. (RF-20)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py tests/test_ajuste_proyecto_guion.py` en verde.
- [x] T9 Tiempos por etapa y variaciones apagadas una vez. (RF-21, RF-22)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py tests/test_ajuste_proyecto_guion.py` en verde.
- [x] T10 Oráculo para las muestras con los factores cuadrados, y su entrada guardada. (RF-23, RF-24)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py` en verde.
- [x] T11 Tope de tiempo de las muestras en DIgSILENT. (RF-25)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py` en verde.
- [x] T12 El ajuste heredado que cambia el consumo y lo escrito por la aplicación no son del operador. (RF-26, RF-27)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py tests/test_ajuste_cabecera_guion.py` en verde.
- [x] T13 El arranque del oráculo aunque un alimentador no cuadre, y ese nombrado. (RF-28)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py` en verde.
- [x] T14 Las variaciones del conversor activas al calibrar. (RF-29)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py` en verde.
- [x] T15 Las fijas que con sus pérdidas pasan de la medida se corrigen hasta un tope. (RF-30)
      Hecho cuando: `pytest -q tests/test_oraculo_calibracion.py` en verde.
- [x] T3 [DIgSILENT] Pisco: flujos y minutos con el arranque del oráculo. (RF-1, RF-5, RF-20, RF-21, RF-22)
      Hecho cuando: el informe de la calibración por la web da su modelo, evaluaciones y factores.
      Hecho el 2026-11-07, Pisco de prueba `20261107-043049_CSG_TXT_SISTEMA_PISCO` calibrado por la web (`tools/sistema_web.py --zonal Pisco`):
      el informe (`ajuste_cabecera_aplicacion_51c34bba6725_*.json`) trae `oraculo_arranque` con modelo físico (zbus), 3 evaluaciones en
      1,02 s, cuadrado y un factor por alimentador; después, 2 flujos de DIgSILENT por alimentador y 17 válidos.
- [x] T16 El plan automático pone los transformadores de la ficha en la misma pasada; `sistema_web` lo pide sin `--transformadores`. (RF-31)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_guion.py tests/test_sistema_web.py -k rf31` en verde.
- [x] T17 El informe del arranque con el oráculo declara la representación, cuenta las ramas por fases y dice que no mide la
      desviación frente al desequilibrado; las ramas sin dato de fases o ilegibles van aparte. (RF-32 y su aclaración)
      Hecho cuando: `pytest -q -rfs tests/test_oraculo_calibracion.py -k representacion` en verde.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_oraculo_calibracion.py -k representacion.
- [x] T18 MEJ3-CALIB (orden del usuario del 19-11): `arranque_con_oraculo` devuelve los repartos de entrada con los
      factores del oráculo (`replace(repartos[k], a=…, b=…)`); la corrección de fijas queda para el cuadre con
      DIgSILENT. (RF-33)
      Hecho cuando: rojo por aserción sobre faf67626 y verde con `tests/test_oraculo_calibracion.py -k "rf33 or tope"`.
      Hecho el 2026-11-19 (d8, fila MEJ2): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ2/rojo.log) y verde en el
      hueco de MEJ2 (D:/csg/PM_IMPL/MEJ2/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T19 MEJ3-CALIB: `cuadrar` y `cuadrar_conjunto` miden el tope del 10 % contra las fijas originales, sumando lo
      corregido. (RF-34)
      Hecho cuando: rojo por aserción sobre faf67626 y verde con `tests/test_calibracion_imposible.py -k rf34`.
      Hecho el 2026-11-19 (d8, fila MEJ2): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ2/rojo.log) y verde en el
      hueco de MEJ2 (D:/csg/PM_IMPL/MEJ2/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T20 MEJ21-CORTE (086 T33, corte a media calibración): diario «escribiendo cargas» con su token antes de escribir;
      las cargas de una orden cortada no son cambios a mano y se recalibran; el escaneo las dice aparte. (RF-35)
      Hecho cuando: rojo por aserción sobre dac543a5 y verde con
      `tests/test_ajuste_cabecera_guion.py -k rf35` y `tests/test_escaneo.py -k rf35`.
      Hecho el 2026-11-21 (d8, MEJ21): rojo por aserción sobre dac543a5 (D:/csg/PM_IMPL/MEJ21_CORTE/rojo_235146.log, 4
      failed) y verde (D:/csg/PM_IMPL/MEJ21_CORTE/verde_d8_20261121_065543.log: 1123 passed; sus 2 fallos eran estas
      dos casillas abiertas en una spec cumplida). La repetición nativa en DIgSILENT va en la 086 T33.
- [x] T21 MEJ21-CORTE: el escaneo y la calibración encienden `Fichas_` y `SED_NTP_` antes de leer generadores y
      bancos. (RF-36)
      Hecho cuando: rojo por aserción sobre dac543a5 y verde con `tests/test_escaneo.py -k rf36`.
      Hecho el 2026-11-21 (d8, MEJ21): rojo por aserción sobre dac543a5 (D:/csg/PM_IMPL/MEJ21_CORTE/rojo_235146.log, 4
      failed) y verde (D:/csg/PM_IMPL/MEJ21_CORTE/verde_d8_20261121_065543.log: 1123 passed; sus 2 fallos eran estas
      dos casillas abiertas en una spec cumplida). La repetición nativa en DIgSILENT va en la 086 T33.
- [x] T26. [DIgSILENT] El oráculo también con centrales, y lo que aparta llega apartado a DIgSILENT. (RF-37)
      Hecho cuando: `pytest -q tests/test_retoma_calibracion.py -k 083` en verde (hecho el 2026-12-04) y, en DIgSILENT,
      la recalibración de Nasca dice el veredicto del oráculo con NA205 en sus zonas.
      La del 2026-12-04 (06:39, 13 válidos, NA205 VALIDO/VALIDO) no lo decía: el veredicto quedaba solo en el informe. Su
      código va en la T27; esta se cierra con la recalibración de NA205 que lo muestre.
      Hecho el 2026-12-04 (18:35, web de desarrollo con 91a6f766, proyecto 20261201-185159_CSG_TXT_SISTEMA_NASCA, solo
      NA205 con su máxima propia de 2026): «oráculo (fisica): 3 evaluaciones en 0.94 s; cuadra», «oráculo: NA205 en sus
      zonas (arriba, abajo)», NA205 OK con 2 flujos y validación VALIDO/VALIDO; las centrales CT_BH4 NA, CTNA_BH1 y
      CTNA_BH2 en la barra CT_B10KV. Los otros 12 alimentadores conservan su calibración. Registro:
      D:/csg/PM_IMPL/nasca_ica_20261203/na205_t26.log.
- [x] T27. El resumen de la calibración del sistema dice el veredicto del oráculo, sus zonas y lo que aparta. (RF-38)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf38` en verde.
      Hecho el 2026-12-04: rojo (2 failed, sin `_veredicto_del_oraculo`) y verde (79 passed en `tests/test_sistema_web.py`).
