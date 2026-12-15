# Tareas — Spec 016

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

Estado: aprobado (2026-10-14) · Fecha: 2026-10-14

Preparación

- [x] T1. Confirmar en el manual de la API de PF 2024 (`Help/PythonReference_en.pdf`) si
      hay un método para partir una línea, y cómo se escriben `GPScoords` de un `ElmLne` y
      `on_off` de un `StaSwitch` dentro de una variación. Sonda en DIgSILENT sobre una
      copia de un proyecto ya importado, borrada al terminar. (RF-16 a RF-19, RF-36)
      Hecho cuando: el plan dice el método que se usa con su referencia, o que se hace la
      copia manual.
- [x] T2. `fake_pf`: `Application.SplitLine` como en DIgSILENT (ver la T1 en el plan),
      `GPScoords` y `StaSwitch` en variaciones. (base de T6 a T9)
      Hecho cuando: `pytest -q tests/test_fake_pf_variaciones.py` en verde, y la suite
      entera en verde.
      Hecha el 2026-10-14: 22 en verde; suite sintética 1.717 en verde. Fallan las dos
      de `test_linea_base_001.py` (94 DGS distintos de la línea base), que no usan
      `fake_pf`: vienen de los cambios sin confirmar de `src/convertersmartgrid/adaptadores/dgs.py` en la rama.
      Las líneas de `fake_pf.proyecto` tienen ahora `dline` = 1 km (lo que ya suponía la
      confiabilidad de la 012) y `GPScoords` de barra a barra.

Lógica sin DIgSILENT

- [x] T3. `src/convertersmartgrid/dominio/troncal.py`: `Red`, `troncal`, `aguas_abajo`. Entra en
      `CODIGO_FUENTE.md`. (RF-1 a RF-5, RF-64)
      Hecho cuando: `pytest -q tests/test_troncal.py tests/test_inventario.py` en verde, y
      con las tres `CSG_*` IN191 da 71 tramos y 13,58 km.
      Hecha el 2026-10-15: 106 en verde. El árbol es el de los caminos más cortos en
      metros (IN191 tiene tres anillos cerrados); la spec y el plan, corregidos.
- [x] T4. `troncal.py`: `punto_mas_cercano`, `punto_en_troncal`, `partir` y
      `extremos_del_enlace` con la rejilla. (RF-15, RF-18, RF-20, RF-27, RF-28, RF-45,
      RF-67)
      Hecho cuando: `pytest -q tests/test_troncal.py` en verde.
      Hecha el 2026-10-15: 177 en verde. Con los TXT, el enlace va del nodo `15232` de la
      troncal de TA295 al 47,4 % de `SEC_1091_1055021` de la de IN191: 3.626 m.
- [x] T5. `src/convertersmartgrid/aplicacion/obras_pf.py`: casos (Sin proyecto implica Con proyecto), clases
      `enlace` y `migracion`, sección con toda la troncal y tipo de cable, simulación de
      cada una. (RF-6 a RF-9, RF-11, RF-13, RF-14, RF-23 a RF-25, RF-31, RF-38, RF-39,
      RF-41, RF-51 a RF-53, RF-59, RF-61, RF-65, RF-66)
      Hecho cuando: `pytest -q tests/test_obras_pf.py tests/test_obras_pf_016.py` en verde.
      Hecha el 2026-10-15: 34 nuevas en `tests/test_obras_pf_016.py`. Las pruebas de la 011
      que pedían una obra solo en «Sin proyecto» piden ahora los dos casos (016:RF-13).
      `construir_seccion` del guion toma el tipo de cada tramo (los cables, el suyo).

Guiones de DIgSILENT

- [x] T6. `partir_tramo` y `leer_red` en `tools/cargas_pf.py` (el módulo común de los
      guiones); las obras usan la troncal de `troncal.py`, el N-1 y la transferencia no.
      (RF-2, RF-10, RF-16, RF-17, RF-19, RF-21, RF-22)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py tests/test_estudios_pf_guion.py`
      en verde.
      Hecha el 2026-10-15: 7 nuevas en `tests/test_obras_pf_guion_016.py`. Las pruebas de
      troncal de la 011 usan ahora la del camino más largo, con una derivación de 0,5 km
      que no es troncal, y comprueban que `ComBbone` no se ejecuta.
- [x] T7. `construir_enlace`. (RF-26, RF-29, RF-30, RF-32 a RF-37, RF-40, RF-42, RF-43,
      RF-62)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py` en verde.
      Hecha el 2026-10-15: 8 nuevas en `tests/test_obras_pf_guion_016.py`. El doble de
      DIgSILENT corta ahora el alimentador en un interruptor abierto, como DIgSILENT: si
      no, el enlace abierto metía las barras de uno en el otro. RF-32 avisa también con
      una barra indicada, con su tensión.
- [x] T8. `construir_migracion`. (RF-54 a RF-58, RF-60)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py` en verde.
      Hecha el 2026-10-15: 4 nuevas en `tests/test_obras_pf_guion_016.py`. La parte que
      pasa se calcula al construir la obra, con la red de «Con proyecto»: si un enlace de
      la misma tanda partió un tramo de esa parte, la mitad nueva también se migra y se
      avisa.
- [x] T9. Orden de casos: obras de «Sin proyecto» activas también en «Con proyecto», que
      se crea después si no existe. (RF-11, RF-12)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py tests/test_casos_pf*.py` en
      verde.
      Hecha el 2026-10-15: 2 nuevas en `tests/test_obras_pf_guion_016.py`. Sin «Con
      proyecto», el guion aplica primero las obras de «Sin proyecto», crea «Con proyecto»
      con `casos_pf.crear_con_proyecto` (la misma copia que la preparación de los casos),
      comprueba allí el flujo de cada una y aplica después las de solo «Con proyecto».
- [x] T10. `tools/cargas_pf.py`: conexión en la troncal, partiendo el tramo en la
      variación de cada carga, en orden de fracción; `minima_m` en el plan. (RF-45 a
      RF-50)
      Hecho cuando: `pytest -q tests/test_cargas_pf*.py` en verde.
      Hecha el 2026-10-15: 10 nuevas en `tests/test_cargas_pf_guion_016.py`. RF-47 se hace
      como dice la spec y no como preveía el plan (ver el plan): cada carga parte el tramo
      original en su variación, porque se mide sola (007:RF-12); dos en el mismo tramo se
      avisan. Sin ElmFeeder o sin cabecera no hay troncal y se usa la barra más cercana.
- [x] T11. `tools/transferencia_pf.py`: no cerrar un enlace entre tensiones distintas.
      (RF-63)
      Hecho cuando: `pytest -q tests/test_transferencia_pf*.py` en verde.

Web
      Hecha el 2026-10-15: 1 nueva en `tests/test_transferencia_pf_guion.py`. El informe
      lista los enlaces sin calcular en `sin_calcular`; si solo hay de esos, no dice «sin
      punto de enlace» (011:RF-107) sino por qué no se calculan.
- [x] T12. API y `ObrasPF.tsx`: clases nuevas, «toda la troncal», tipo de cable, nodo,
      distancia mínima, solo «Con proyecto» en las dos clases nuevas; `CargasTab.tsx`:
      distancia mínima. `npm run build`. (RF-68 a RF-73)
      Hecho cuando: `pytest -q tests/test_obras_pf_web.py tests/test_cargas_pf_web.py
      tests/test_obras_estudios_front.py` en verde y el front compila.

Cierre
      Hecha el 2026-10-15: `tests/test_obras_web_016.py` (6). La API valida las obras nuevas
      con `validar_obra`; `lote/plan` recibe `minima_m` (422 si es negativa). En el formulario,
      al marcar «Sin proyecto» se marca también «Con proyecto».
- [x] T13. Anotar 007 (RF-24, RF-28, RF-30, RF-31) y 011 (RF-57, RF-87) con el cambio de
      esta spec; `CODIGO_FUENTE.md` al día.
      Hecho cuando: `grep -rnoE "016:RF-[0-9]+" tests | sort -u` cubre los 73 RF y la
      suite entera está en verde con las tres `CSG_*`.
      Hecha el 2026-10-15: anotados 007:RF-24, RF-28, RF-30, RF-31 y 011:RF-57, RF-87. Los
      73 RF citados; RF-44 también con una prueba del doble (el enlace de la obra es una
      línea con seccionador abierto), además de la de DIgSILENT de la T14.
- [x] T14. Prueba en DIgSILENT con el proyecto de IN191 y TA295: toda la troncal de IN191
      a 120 mm² en «Sin proyecto» y «Con proyecto»; el enlace abierto solo en «Con
      proyecto», partiendo un tramo de cada troncal; la migración a 22,9 kV desde el nodo
      que indique el operador; y la transferencia de IN191 a TA295 por el enlace.
      (RF-44 y los criterios de finalización)
      Hecho cuando: el informe de cada paso converge, o se anota por qué no, y el usuario
      lo da por bueno.
      Avance del 2026-10-15 (desde la web, proyecto 20261015-170359_CSG_IN191_TA295):
      nueve cargas nuevas en TA295, enlace a 22,9 kV, migración de IN191 desde el nodo
      del enlace (que lo cierra, RF-80) y segunda terna en siete tramos sobrecargados de
      TA295: «Con proyecto» converge, tramo más cargado 98,1 %. Salieron RF-74 a RF-80.
      La transferencia no aplica tras la migración (la parte que pasa ya no cuelga de
      IN191). Cerrada el 2026-10-16: el usuario aclaró que la sección de la troncal de
      IN191 era solo actualizar lo existente.

- [x] T15. Trazado del enlace por la vía: `vias.py` con pruebas que inyectan la respuesta
      de OSRM (ruta, sin ruta, error de red, extremo lejos de la vía, sin perfil), el
      enlace en `obras_pf.py` con su trazado y el perfil de Empresa A con `vias`.
      (RF-81 a RF-87)
      Hecho cuando: las pruebas que citan 016:RF-81 a RF-87 pasan y un enlace en DIgSILENT
      sale con el trazado de la vía.
      Hecho el 2026-10-16: enlace TA295-IN191 por la vía, 6,27 km y 140 vértices (3,62 km en
      recta), 9,4 m fuera de vía; «Con proyecto» converge con la migración, las nueve
      cargas y la segunda terna en siete tramos (máximo 98,1 %).
- [x] T16. Cable hasta la carga nueva solo a más de 25 m del nodo de media; a menos, la SED
      cuelga del nodo. `con_cable` en `tools/cargas_pf.py`, en la resolución, al crear, en la
      simulación y en el informe. (RF-88)
      Hecho cuando: las pruebas que citan 016:RF-88 pasan y una carga de PN197 en DIgSILENT
      sale con su nodo y, según la distancia, con o sin cable.
      Código hecho el 2026-10-16 (las pruebas de 016:RF-88 pasan); la prueba en DIgSILENT con PN197 pasa a T18 (033, 2026-10-29).
- [x] T17. Dibujar en el diagrama lo que crean las cargas y las obras sin símbolo
      (`Diagrama.completar` en `tools/cargas_pf.py`, al final de cargas y de obras). (RF-89)
      Hecho cuando: las pruebas que citan 016:RF-89 pasan y el enlace de IN191 + TA295 se ve.
      Hecho el 2026-10-16: en IN191 + TA295 se dibujaron el enlace (140 vértices, extremos
      en 15232 y ENLACE_C_IN191(2)), las seis mitades partidas y sus seis nodos; las cargas
      IC_9 a IC_17 están en el punto del Excel (0,0 m); «Con proyecto» converge.
- [x] T18. [DIgSILENT] Carga nueva de PN197 con y sin cable según la distancia a su nodo de
      media. (RF-88)
      Hecho cuando: en DIgSILENT una carga de PN197 sale con su nodo y, según la distancia,
      con o sin cable.
      Verificado 2026-11-07 con dos cargas sintéticas explícitas en proyecto propio separado
      `20261107-230805_CSG_MDB_PN197`, importado por la API de la web desde MDB real.
      ENSAYOA_CERCA: 0,0000049 m y ninguna ElmLne de enlace; ENSAYOB_LEJOS: 1926,337 m,
      ElmLne nativa cerrada con 1,926337 km y trazado GPS releído. Ambas convergen.
      Repetición: cero creadas/dos reutilizadas. Tres procesos nuevos (57180/21216/10100),
      códigos 0 sin avisos: cargas persistentes en Con proyecto, Caso base y Sin proyecto
      idénticos por bytes a las capturas previas; termina solo con la variación base activa.
      Evidencia: `D:/converter/auditorias/diagnostico_produccion_20261107_56172510/implementacion/p08_cable_controlado_aceptacion.json`.
      No acredita aceptación eléctrica (mínimas 0,8717 p.u.), navegador, R2 completo ni 081 T20.
- [x] T19. La red leída pasa por los reguladores, impedancias y reactancias en serie. (RF-90)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_016.py -k rf90` en rojo sin el arreglo y en verde con él, y las
      pruebas de los guiones que leen la red siguen pasando. Hecho el 2026-12-07: rojo
      `datos/registros/puertas/puertas_0612/integra_b/rojo_016_rf90.log` (KeyError: el regulador no era un tramo), verde
      `verde_016_rf90.log` (3 pasan) y `vecinas_016_rf90.log` (1029 pasan en 23 ficheros). La corrida de Pisco lo comprueba
      en la 042 T97.
- [x] T20. La migración, la transferencia y el traslado que no convergen se corrigen antes de quedar inactivos: el
      seccionador del enlace en el otro extremo, la parte que pasa entera a la tensión de destino (cargas nuevas
      incluidas), la frontera fuera de servicio, más iteraciones y lo que dice DIgSILENT. (RF-91 a RF-95)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_016.py -k "rf91 or rf92 or rf93 or rf94 or rf95"` y
      `tests/test_transferencia_operador.py -k abre_el_seccionador_del_tramo` en rojo con HEAD y en verde con el arreglo,
      y la sonda de DIgSILENT de Pisco con la migración de SI112 a SI213 converge con toda la parte a 22,9 kV.
      Hecho el 2026-12-07: rojo con HEAD de 245daee3 (9 fallan) y verde (385 pasan en los siete ficheros de obras). En
      DIgSILENT, la primera sonda dijo «SEC_1091_313552.ElmLne: Nominal voltage differs by -56,33 % … Load flow
      calculation not executed»; con el arreglo, «Load flow calculation successful» en dos iteraciones: 227 barras,
      210 tramos, 72 SED y el banco EBCSI12_1 a 22,9 kV, solo el tramo de entrada a 10 kV y fuera de servicio. Las dos
      obras de la sonda se retiraron después (042:RF-145).
- [x] T21. El lazo externo que no converge sube su propio tope de iteraciones. (RF-96)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf147` en verde, con la lista de ajustes del flujo en
      su orden. Hecho el 2026-12-07: verde; las pruebas de obras (016, 042, transferencia y guion), 300 passed.
- [x] T22. El trazo del alimentador nuevo y del enlace por las vías, con la ruta de Google Maps si hay clave. (RF-97)
      Hecho cuando: `pytest -q tests/test_vias.py` pasa. Hecho el 2026-12-12; la clave va solo en la variable de entorno
      `CSG_GOOGLE_MAPS_KEY`, nunca en el perfil ni en git.
- [ ] T23. [DIgSILENT] Un enlace nuevo trazado por la ruta de Google Maps en un sistema real. (RF-97)
      Hecho cuando: con `CSG_GOOGLE_MAPS_KEY` puesta, el informe de «Con proyecto» de un enlace nuevo dice que su trazo
      sigue la ruta y su longitud es la de la ruta. Falta la clave (12-12).
