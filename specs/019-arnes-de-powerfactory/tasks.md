# Tareas — Spec 019

- [x] T1. `pf_arnes.turno_del_motor` y su prueba. (RF-1, RF-2, RF-4, RF-13)
      Hecho cuando: `pytest -q tests/test_pf_arnes.py` en verde.
- [x] T2. `pf_arnes.abrir` y `caso_restituido`; los 13 guiones lo usan; prueba de fuentes.
      (RF-3, RF-5, RF-6, RF-10)
      Hecho cuando: `pytest -q tests/test_pf_arnes.py tests/test_inventario.py` y las de los
      guiones en verde.
- [x] T3. Obra `consigna` y registro de validadores. (RF-11, RF-12)
      Hecho cuando: `pytest -q tests/test_obras_pf.py tests/test_obras_pf_guion.py` en verde.
- [x] T4. `tools/pf_servidor.py` y su uso desde la web. (RF-7, RF-8, RF-9)
      Hecho cuando: `pytest -q tests/test_pf_servidor.py` y las de la web en verde.
- [x] T5. [DIgSILENT] Prueba en DIgSILENT real: dos guiones a la vez, tres órdenes con una activación,
      consigna de cabecera en CA191. (Todos)
      Hecho cuando: en DIgSILENT real dos guiones esperan su turno y tres órdenes usan una sola activación.
- [x] T6. Validación: cada RF citado por al menos una prueba. (Todos)
      Hecho cuando: `grep -rnoE "019:RF-[0-9]+" tests | sort -u` lista todos los RF.
- [x] T7. El servidor ocioso cede el turno, salida sin búfer y la API de DIgSILENT buscada
      en su instalación. (RF-14, RF-15, RF-16)
      Hecho cuando: `pytest -q tests/test_pf_arnes.py tests/test_pf_servidor.py` en verde y
      una sonda suelta entra con el servidor ocioso sin esperar su inactividad.
      2026-10-18, DIgSILENT real: tras una lectura de la web, la sonda pidió el cierre al
      servidor ocioso y entró a los 3 s (su inactividad es de 120 s), sin `PYTHONPATH`; la
      limpieza de Chincha conectó igual y escribió cada línea al momento.
- [x] T8. Órdenes huérfanas descartadas y reintento de «Leer proyectos». (RF-17, RF-18)
      Hecho cuando: `pytest -q tests/test_pf_servidor.py tests/test_carpeta_pf.py` en verde
      y «Leer proyectos» de la web lista los proyectos tras importar.
- [x] T9. Turno hasta la muerte del proceso, identidad por pid e inicio, corte dirigido,
      servidor fuera del árbol del cliente, registro con horas, cola limpia y relanzamiento.
      (RF-19 a RF-22)
      Hecho cuando: `pytest -q tests/test_pf_arnes.py tests/test_pf_servidor.py` en verde y,
      en DIgSILENT real, un proceso con DIgSILENT que sale y «Leer proyectos» seguidos
      desde la web sin error.
      2026-10-19, DIgSILENT real: una sonda activó CA191_PE194 y salió; «Leer proyectos»
      lanzado al instante esperó a que muriera, conectó en 27 s y listó los 17 proyectos
      (255 s la lectura), con cada paso y su hora en `servidor.log`.

Resultado de T5 (2026-10-15, DIgSILENT real con CA191): tres órdenes `verificar_pf.py`
por el servidor, 27 s la primera (conectar y activar) y 0 y 1 s las siguientes, sin volver
a activar; un `verificar_pf.py` directo a la vez esperó diciendo «ocupado por
pf_servidor.py» y entró cuando el servidor se cerró solo a los 120 s sin órdenes; la obra
`consigna` 1,05 p.u. quedó en `Obra_consigna_CA191`, solo en «Con proyecto», converge y
«Sin proyecto» sin diferencias.
- [x] T10. Vigía de la conexión: plazo, código propio, turno suelto y reintento de la web.
      (RF-23, RF-24, RF-25)
      Hecho cuando: `pytest -q tests/test_pf_arnes.py` en verde, con un proceso real que se
      queda en la conexión y el vigía lo termina.
      Hecho el 2026-10-24: `vigilar_conexion` en otro intérprete, plazo de 150 s desde la
      última respuesta de DIgSILENT (un 4002 reintentado vuelve a contar), código 75, turno
      suelto; la web repite una vez el guion con ese código.

- [x] T11. Comprobar recarga del guion y de sus módulos de herramientas entre órdenes. (RF-26)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_pf_servidor.py` pasa, incluida la prueba que cambia un módulo importado entre dos órdenes.
- [x] T14. Borrar el turno tolera que otro lo esté leyendo. (RF-28)
      Hecho cuando: `pytest -q tests/test_pf_arnes.py` en verde.
- [x] T13. Cada orden con el código de quien la pidió. (RF-27)
      Hecho cuando: `pytest -q tests/test_pf_servidor.py` en verde.
- [x] T12. [DIgSILENT] Comprobar la recarga entre órdenes del servidor real. (RF-26)
      Hecho cuando: dos órdenes reales consecutivas acreditan la versión actual del guion y sus herramientas importadas, sin reiniciar un trabajo activo ni alterar proyectos para esta comprobación.
- [x] T15. El servidor se recicla entre órdenes cuando su memoria pasa del tope. (RF-29)
      Hecho cuando: `pytest -q tests/test_pf_servidor.py -k rf29` en verde.
      Hecho el 2026-12-08: `demasiada_memoria` con `psutil` tras cada orden; la siguiente queda en la cola para un servidor nuevo.
- [x] T16. El turno espera a que se cierre el motor de un servidor reciclado antes de darlo por abierto a mano. (RF-30)
      Hecho cuando: `pytest -q tests/test_pf_arnes.py -k rf30` pasa. Hecho el 2026-12-12.

Corrección de trazabilidad, 2026-11-01: RF-26 ya estaba añadido en el árbol local
sin tarea y con estado «cumplida». Se mantienen sus cambios de código; no se
atribuye la evidencia histórica de T5 a esta ampliación ni se cierra T12 por pruebas
con dobles. Las próximas ampliaciones de una spec cerrada deben abrir otra spec.

T11, 2026-11-01: 19 pruebas aprobadas, sin omisiones, en
`output/correcciones_alumnos_20261101/arnes_trazabilidad.xml`. T12 continúa abierta;
no se reinició el servidor con trabajos activos para fabricar esa evidencia.
      Hecho el 2026-11-01: la calibración de NJA292 y 0205 usó el `cargas_pf` corregido sin reiniciar
      el proceso (`_olvidar_modulos_de_tools`).

- [x] T17. El servidor con el código anterior se reabre antes de la orden. (RF-31)
      Hecho cuando: `pytest -q tests/test_pf_servidor.py -k rf31` pasa. Hecho el 2026-12-18.
