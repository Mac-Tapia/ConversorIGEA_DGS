# Tareas — Spec 040

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

- [x] T1. Filas repetidas del libro y reconocimiento de ampliaciones en `resolver_nuevas`. (RF-1 a RF-3)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_040.py -k "duplicada or ampliacion_se_reconoce"` en verde.
      Hecho el 2026-10-31: `sed_existentes` y `ampliacion_de`; en `resolver_nuevas`, duplicada por
      alimentador del libro y punto (1 m), luego ampliación (palabra del nombre o 30 m), luego 014.
      Un nombre idéntico a una SED sigue 004:RF-15.
- [x] T2. La ampliación crea solo su carga en la barra de baja y propone el transformador; las
      fichas del perfil en el plan de cargas. (RF-4, RF-5)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_040.py tests/test_cargas_pf_web.py` en verde.
      Hecho el 2026-10-31: `crear_ampliacion` y `transformador_de_la_ampliacion` (reutiliza
      `potencia_efectiva`, `transformadores_de` y `proponer_transformadores` de la calibración);
      `transformadores_sed` en el plan de cargas.
- [x] T3. Eliminar las variaciones de carga nueva que sobran, con los avisos del informe; 014:RF-26
      pasa a RF-7. (RF-6 a RF-9)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_040.py tests/test_cargas_pf_guion_007.py` en verde.
      Hecho el 2026-10-31: `variaciones_que_sobran` y `eliminar_variaciones` (desactivadas en cada
      caso antes de borrar); `eliminadas`/`eliminarian` y `duplicadas` en el informe; 249 pruebas
      de cargas, casos, obras y ajuste en verde.
- [x] T5. Nombres de variación con su alimentador y reconocimiento de las cortadas. (RF-10 a RF-12)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_040.py` en verde.
      Hecho el 2026-10-31: `nombre_de_carga` recorta la SED; `indice_de_cargas_nuevas` da a una
      variación sin alimentador en el nombre el de la SED existente más cercana a su carga, y
      `ejecutar` la renombra al reutilizarla; 252 pruebas de cargas, casos, obras y ajuste en verde.
- [x] T4. [DIgSILENT] NA293 + NA295 cargado de nuevo desde la web. (Todos)
      Hecho cuando: sin la segunda Fundo Luciana ni la segunda YANACA; Cesar Monge, HONGWEN y
      AGROPEX como ampliaciones de SE50324, SE50323 y SE50150; las variaciones que sobraban, eliminadas.
      Hecho el 2026-10-31 desde la web (libro v3, base disco:56e1cbdb77ac): 5 variaciones eliminadas
      (las dos duplicadas y las tres ampliaciones creadas como SED), 3 ampliaciones en SE50150, SE50324 y
      SE50323 con su propuesta de transformador, 1 carga nueva, 31 reutilizadas (15 renombradas con su
      alimentador); «Con proyecto» converge, sin fallos.
- [x] T6. La carga nueva se busca por su nombre en todo el proyecto antes de crearla. (RF-13)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_007.py -k ya_creada` en verde.
      Hecho el 2026-12-03: `creadas_de_la_fila` busca el nombre en los demás alimentadores del índice, el índice
      recorre las variaciones de todos los `ElmFeeder` del proyecto y `nombres_en_red` lee la red entera del caso;
      44 pruebas de cargas en verde.
- [x] T8. Ampliaciones por su nombre: en el punto de otra fila del mismo cliente, o error de fila; en el guion, en la SED
      existente del mismo cliente. (RF-14 a RF-18)
      Hecho cuando: `pytest -q tests/test_cargas_ubicacion_red_unida.py -k "040"` en verde con su rojo por aserción.
      Cerrada el 2026-12-03: rojo por aserción y verde (registros fuera de git, `rojo_cargas.log` y `verde_nuevas.log`
      de la card cargas-ubicacion-y-conjunto, en `D:/csg/PM_IMPL/UBICACION/`).
- [x] T7. [DIgSILENT] Pisco por sistema: ninguna carga del V4 se crea dos veces. (RF-13)
      Hecho cuando: el paso 2 de Pisco (cargas V4 y «Con proyecto») por la web dice en `ya_en_digsilent` las que ya
      estaban y no deja dos variaciones de la misma carga.
      Cerrada el 2026-12-05, por la web y en DIgSILENT: el paso 2 de Pisco (trabajo 63a1de4bcf09, cargas_pf.py con
      código 0) toma 18 cargas del libro: 16 en `ya_en_digsilent`, cada una en una sola variación; 2 duplicadas del libro
      no se crean; 0 creadas, 0 fallos, 0 cargas en dos variaciones, las mismas 26 variaciones activas al empezar y al
      terminar. Evidencia fuera de git, en la carpeta de la campaña del 05-12 (`040_T7.md`).
      Verificada (09-12, relectura sin correr nada): los informes `cargas_pf_aplicacion_*.json` de Pisco del 05 al 07-12
      en el espacio de los sistemas dicen siempre 16 en `ya_en_digsilent`, 2 duplicadas del libro y ninguna carga con
      más de una variación; en el del 05-12 por la tarde, las 26 variaciones activas son las mismas al empezar y al
      terminar.
- [x] T9. La SED con el nombre de la fila no es su ampliación. (RF-19)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_040.py -k rf19` pasa. Hecho el 2026-12-13: en verde.
