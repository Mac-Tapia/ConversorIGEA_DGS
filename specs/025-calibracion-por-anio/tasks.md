# Tareas — Spec 025

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

- [x] T1. Árbol de libros por año (`libros_por_anio.py`) y periodo `AAAA` en la máxima.
      (RF-1, RF-2, RF-3, RF-7, RF-26, RF-27)
      Hecho cuando: `pytest -q tests/test_libros_por_anio.py` en verde.
      Hecho el 2026-10-23: suite con las siete variables, 2676 pasan, ninguna omitida;
      `libros_de_cabecera` recorre las subcarpetas de año.
- [x] T2. Mes por nombre universal y lista de patrones del perfil; catálogo de clientes sobre
      el árbol con ruta relativa y año. (RF-4, RF-5, RF-6, RF-6b, RF-11)
      Hecho cuando: `pytest -q tests/test_libros_por_anio.py tests/test_demanda_medida.py` en verde.
      Hecho el 2026-10-23: los 21 libros reales (12 de 2025, 9 de 2026) con su mes por la
      regla general, sin patrón; el catálogo publica el año. RF-11 se prueba en T5 (cruce).
- [x] T3. Medidor → hoja por código del alimentador, ambigüedades y libro más reciente del
      año. (RF-12, RF-12b, RF-13, RF-30)
      Hecho cuando: `pytest -q tests/test_libros_por_anio.py` en verde.
      Hecho el 2026-10-23: con los libros reales, los 7 alimentadores de 2025 dan su máxima
      (SI293, PN197, TM195 y PA297 por el código del alimentador, con aviso).
- [x] T4. Índice de cabecera como trabajo (reutiliza por tamaño y fecha, motivo por libro,
      foto recursiva, todo o nada al cancelar); clientes con foto recursiva.
      (RF-28, RF-29, RF-31, RF-32, RF-33)
      Hecho cuando: `pytest -q tests/test_demanda_medida_web.py` en verde.
      Hecho el 2026-10-23: `POST /demanda/cabecera/indexar` (carril del motor) y
      `tests/test_libros_por_anio_web.py`.
- [x] T5. Búsqueda de la máxima y cruce por periodo con los libros de su año.
      (RF-8, RF-9, RF-10)
      Hecho cuando: `pytest -q tests/test_demanda_medida_web.py` en verde.
      Hecho el 2026-10-23: también RF-11 (mes sin libro → por kVA, sin bloquear) y RF-29 al
      buscar (un libro roto se salta y se avisa).
- [x] T6. Casos por año en `casos_pf.py` y `ajuste_cabecera_pf.py` (doble `fake_pf`).
      (RF-14, RF-15, RF-16, RF-17, RF-18, RF-21)
      Hecho cuando: `pytest -q tests/test_casos_pf.py tests/test_ajuste_cabecera_pf.py` en verde.
      Hecho el 2026-10-23: `tests/test_casos_por_anio.py` (9) y los guiones de ajuste,
      cargas y obras con `fake_pf` (320) en verde. El año va como parámetro y nunca como
      estado del módulo: el servidor de DIgSILENT conserva `casos_pf` entre órdenes.
- [x] T7. Plan y registro de la calibración por año; migración de `calibraciones`.
      (RF-19, RF-20, RF-24)
      Hecho cuando: `pytest -q tests/test_demanda_medida_web.py tests/test_ajuste_cabecera.py` en verde.
      Hecho el 2026-10-23: `anio_medicion`, `anio_casos` y `caso` en el plan; registro por
      `<proyecto>@<año>`; `ws.anios_casos` guarda el año de los casos sin año (un proyecto
      calibrado antes se toma del año más reciente de la cabecera, con aviso). No hace
      falta migrar: la clave antigua sigue siendo la de los casos sin año. RF-19 sale de
      RF-15 (copia del «Caso base»), probado en T6.
- [x] T8. Tipos de libro por contenido y `sistema_web.py` sin nombres de carpeta.
      (RF-25, RF-25b, RF-25c)
      Hecho cuando: `pytest -q tests/test_sistema_web.py` en verde y `--help` sin DIgSILENT.
      Hecho el 2026-10-23: `clasificar_carpeta_demanda` mira solo la cabecera de las hojas
      (`nrows`); con `referencia/` reconoce los cuatro en 1,7 s y no se confunde con los
      libros sueltos (CAPEX, pérdidas). `--medidores/--cabecera/--clientes/--suministros`
      mandan sobre lo reconocido.
- [x] T9. Web: selector de año, meses del año, panel de libros por año, dónde dejar un año
      nuevo, año y caso en el resultado. (RF-22, RF-23, RF-24, RF-34, RF-35)
      Hecho cuando: `npm run build` sin errores y prueba de la API del panel en verde.
      Hecho el 2026-10-23: `tsc` y `npm run build` sin errores; `tests/test_libros_por_anio_front.py`.
      La cabecera en carpeta se indexa sola al asignarla, como los clientes.
- [x] T10. Datos reales: 7 alimentadores de 2025 con hoja, 21 libros de clientes con mes,
      suite con las siete variables sin omitidas; `CODIGO_FUENTE.md` y `CLAUDE.md` al día.
      (Todos)
      Hecho cuando: suite completa `-rs` en verde, ninguna omitida.
      Hecho el 2026-10-23: 2750 pasan, ninguna omitida (10 min 19 s).
- [x] T11. DIgSILENT: Chincha, Pisco e Ica con `tools/sistema_web.py --periodo 2025`;
      «Sin proyecto 2025» válido y «Sin proyecto» (2026) con el mismo flujo antes y después.
      (RF-14 a RF-19, RF-24, RF-25)
      Hecho cuando: los tres sistemas calibrados y la comparación anotada aquí.
      Hecho el 2026-10-23, solo los alimentadores que pidió el usuario, cada uno en su
      proyecto y con `--sin-bancos` (los bancos que faltan se crean en la red común):
      Pisco SI293 −0,00 % y PA297 −0,01 %; Chincha PN197 −0,04 % y TM195 −0,00 %; el
      unido IN191 + TA295 (`20261015-170359_CSG_IN191_TA295`) IN191 −0,89 % y TA295
      −0,08 %; los seis VALIDO, con AVISO_KVAR (sin bancos, la red da menos kVAR que el
      medidor). Foto de cada carga (P, Q, scale0) y del flujo antes y después: «Caso base»,
      «Sin proyecto» y «Con proyecto» de 2026, IGUAL en los cuatro proyectos. IN191 en
      2025 no tiene hojas de sus canales: los dos se leen como IN191 y quedan en una fila.
      El sistema Ica se empezó y se canceló (el usuario lo quería en el unido): dejó un
      «Sin proyecto 2025» en `SISTEMA_ICA`, sin tocar 2026.
- [x] T13. Cargas nuevas y demandas en bloque en los casos del año de su base: el plan
      lleva `anio_casos` sacado del caso de la calibración base; `tools/cargas_pf.py` usa
      los casos de ese año. (RF-36, RF-37, RF-38)
      Hecho cuando: `pytest -q tests/test_casos_por_anio.py tests/test_cargas_pf_guion.py` en
      verde y `NuevosclientesMayoresv1.xlsx` insertado en DIgSILENT sobre los proyectos
      recalibrados con 2025.
      Hecho el 2026-10-23 desde la web, con `anio_casos` 2025 en el plan: Pisco (PI_7 en
      SI293; PI_1, PI_8 a PI_11 en PA297), Chincha (CH_9 en PN197; CH_3, CH_5 y CH_8 en
      TM195) y el unido IN191 + TA295 (sus 9 de TA295), en «Con proyecto 2025»; las demandas
      en «Sin proyecto 2025». Cerrada el 2026-10-24 con las pruebas en verde.
- [x] T14. Obras por año y obras de las cargas reutilizadas; campos de la web habilitados
      para reemplazar. (RF-39 a RF-43)
      Hecho cuando: `pytest -q tests/test_casos_por_anio.py tests/test_libros_por_anio_front.py`
      en verde y el unido IN191 + TA295 converge en «Con proyecto 2025».
      Avance del 2026-10-23: código y pruebas hechos; en DIgSILENT, el unido converge en
      «Con proyecto 2025» con sus 9 cargas de TA295 y las 4 obras de 2026 activadas (RF-42);
      «Con proyecto» (2026), igual. Pisco (PI_1 con PI_8, PA297) y Chincha (CH_3 con CH_5,
      TM195) no convergen juntas; cada carga sola, sí (RF-43, sonda). Falta reiniciar la web
      (obras con año en la API) y la suite completa.
      Cerrada el 2026-10-24: suite con las siete variables, 2770 pasan, ninguna omitida (11 min
      15 s; la cuenta de flujos de 007 suma el de RF-43). Las obras de la escalera del 23 ya
      llegaron con `anio_casos` 2025 por la API.
- [x] T15. Obras en escalera sobre «Con proyecto <año>» que no converge (RF-44), con la 017
      (T8, T9): bancos, regulador, sección, terna; la primera que converge, en su variación.
      Hecho cuando: Pisco y Chincha convergen en «Con proyecto 2025» y el informe dice la obra.
      Avance del 2026-10-23: `obras_pf.escalera_de_obras` y `POST /pf/obras/escalera` con
      bancos, sección de toda la troncal y terna (sin regulador). En DIgSILENT, con año 2025:
      PA297 converge con la terna (bancos y sección no bastan); TM195, con la sección. Los
      bancos se intentaron en NODE_T_PI_1 y NODE_T_PI_11, nodos que crea la variación de la
      carga; ya se excluyen por el criterio de conexión. Del 2026-10-24: el informe de cargas
      dice qué cargas no convergen juntas y ofrece «Proponer obras en escalera» (antes solo
      por la API). Falta decidir el escalón del regulador que nombra RF-44.
      Comprobado en DIgSILENT el 2026-10-24 (sonda de solo lectura): «Sin proyecto 2025»
      converge y cuadra con la máxima de 2025 en PA297 −0,005 %, SI293 −0,00 %, PN197
      −0,04 %, TM195 −0,00 %, IN191 −0,89 % y TA295 −0,08 % (unido); «Con proyecto 2025»
      converge en los tres con sus cargas y su obra. El regulador no se pudo probar: no hay
      ningún `TypVoltreg` en la biblioteca global ni en los proyectos; hace falta su ficha.
      Del 2026-10-24: sustituida por T17 a T22 (escalera optimizada, RF-44 cambiado).
      Cerrada el 2026-10-29 (código): el regulador está en la escalera (bancos, regulador, terna,
      sección, T17 a T20) y los bancos ya no se deciden por el texto del criterio, que dejaba fuera
      el «extremo existente» y dentro una carga reutilizada («ya existe») en su NODE_T_:
      `obras_pf.py --escalera-datos` dice en `existen` qué barras pedidas siguen en el alimentador
      con las variaciones de las cargas nuevas apartadas, y solo en esas va un banco. Pruebas
      `test_datos_de_la_escalera_dicen_que_barras_existen_sin_las_cargas_nuevas` y
      `test_la_escalera_no_pone_bancos_en_el_nodo_que_crea_la_variacion_de_la_carga`. Lo que
      falta en DIgSILENT (Pisco y Chincha en «Con proyecto 2025») es la T21.
- [x] T17. Catálogo Eaton VR-32 de 50 Hz y creación de sus `TypVoltreg` en la biblioteca
      global. (RF-59)
      Hecho el 2026-10-24: `catalogo_reguladores.py` y `obras_pf.py --tipos-regulador`; en
      DIgSILENT, 16 tipos (9 de 10 kV, 50 a 668 A; 7 de 22,9 kV, 50 a 500 A) en el proyecto
      `CSG_Biblioteca_tipos` de la carpeta del usuario (elegido por el usuario: la global no
      deja escribir), creado con `Application.CreateProject`. La obra «regulador» pone ya
      `Un` de unidad monofásica (de fase en estrella) e `In` se muestra en amperios.
      Hecho cuando: prueba con `fake_pf` en verde y los tipos en DIgSILENT.
      Sondas del 2026-10-24: `\Lib` y sus subcarpetas no dejan crear objetos a este usuario
      (`CreateObject` devuelve nada); su carpeta de usuario, sí. Un `TypVoltreg` nuevo trae
      `type`=1, `config`=2, `Un`=7,62 kV, `In`=437 (amperios, no kA como dice
      `RESUMEN_TIPO`), `pcReg`=10 %, `ntapmax`=16.
- [x] T23. «Cargas nuevas <año>»: copia de «Sin proyecto <año>» y de su escenario con las
      variaciones de las cargas nuevas, una a una, solo las que lo dejan converger, sin obras
      ni cambios; las que no, inactivas y con su motivo en la web. (RF-61 a RF-66)
      Hecho cuando: `pytest -q tests/test_casos_por_anio.py` en verde y el caso en DIgSILENT
      en Pisco, Chincha y el unido IN191 + TA295, con 2025, insertando desde la web.
      Hecho el 2026-10-24, insertando `NuevosclientesMayoresv1.xlsx` por la web con la base de
      2025 (las cargas ya existían y se reutilizan). «Cargas nuevas 2025» convergido en los
      tres: Pisco con PI_1, PI_7 y PI_8 (fuera PI_9, PI_10 y PI_11: PA297 ya a 0,647 p.u. y
      72 tramos sobre el 100 %, Newton estancado); Chincha sin CH_5 (TM195 a 0,832 p.u., un
      tramo al 301 %); el unido sin IC_11, IC_12, IC_15 e IC_17 (su línea queda entre 22,9 y
      10 kV sin la migración de IN191, que es obra de «Con proyecto»). De paso, la base de
      las cargas se busca en todas las ejecuciones también sin token: tras reiniciar la web,
      la de Pisco no aparecía. Comprobado en DIgSILENT nativo el mismo día (sonda de solo
      lectura, 25 comprobaciones, 0 fallos): los 16 reguladores con los datos del catálogo,
      los casos de 2025 con su marca, «Cargas nuevas 2025» con su escenario, sin obras y
      convergido, y «Sin proyecto 2025» con la misma calibración.
- [x] T18. Variantes, criterio por sorteo, sorteos con semilla, costo anual y elección,
      puros. (RF-44, RF-49, RF-50, RF-51, RF-53, RF-55 a RF-58, RF-60)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
      Hecho el 2026-10-24: `escalera_optima.py` (18 pruebas); parámetros en el bloque
      `escalera` del perfil (95 %, 200 sorteos, tolerancias 0,005 p.u. y 1 %); sin precio de
      pérdidas ni COyM en el perfil, el costo anual va sin ellos y lo dice.
- [x] T19. Evaluación en DIgSILENT (`--evaluar`): máxima, sorteos, escenario temporal y
      limpieza. (RF-44b, RF-50, RF-51, RF-52, RF-52b)
      Hecho cuando: prueba con `fake_pf` en verde.
      Hecho el 2026-10-24: `obras_pf.py --evaluar`: «Sin proyecto» medido una vez por sorteo;
      cada variante con `aplicar` (opción `evaluando`: sin sincronizar, comprobar ni dibujar),
      la máxima y, si cumple, los sorteos en un escenario temporal que escala solo las cargas
      existentes; al terminar se borran sus variaciones y el temporal. Sin escenario, no sortea.
- [x] T20. Servicio y web: elegir, aplicar la elegida y la tabla de variantes. (RF-54, RF-55)
      Hecho cuando: pruebas de la API y del front en verde y `npm run build`.
      Avance del 2026-10-24: se trabaja en dólares (moneda del perfil y del libro CAPEX) y el
      tipo de cambio de los precios de pérdidas lo escribe el operador junto al botón de la
      escalera (RF-67); sin él, con monedas distintas, no empieza (RF-68). Bancos y reguladores
      no están en el CAPEX: sin su costo, esas variantes se evalúan pero no se eligen.
      Hecho el 2026-10-24: `services.obras_escalera` (base y curva del año en disco, `--escalera-datos`,
      variantes, `--evaluar`, costo con el CAPEX por ruta y el perfil, elección y solo la elegida
      aplicada); la escalera antigua (`obras_pf.escalera_de_obras`) retirada; tabla de variantes en el
      informe de cargas con su costo y por qué no.
- T21. Retirada el 2026-11-08 por orden del usuario, sin hacer: PA297 está vetado (086, «No hacen falta para la 1.0»). Era: [DIgSILENT] DIgSILENT: PA297 (Pisco) y TM195 (Chincha) en «Con proyecto 2025» desde la web,
- [x] T22. Validación de RF-44 a RF-60 y suite completa sin omitidas.
      Hecho cuando: `grep -rnoE "025:RF-[0-9]+[a-z]?" tests | sort -u` lista RF-44 a RF-60 y la suite con las siete variables pasa sin omitidas.
      Evidencia: suite completa del 2026-11-12 sobre 6306cc65 con las doce variables de datos reales y `-rs`: 8 682 aprobadas, 0 fallidas, 0 omitidas (59 min; `.git/puerta_calidad/6306cc65….json`).
      Avance del 2026-11-03: el grep lista RF-44 a RF-60, y los 12 ficheros de pruebas que los citan pasan sin datos reales. Falta
      solo la suite completa con las variables `CSG_*` de `CLAUDE.md` y `-rs`, sin omitidas: `python -m pytest -q -rs`.
- [x] T16. Cargas nuevas incompletas e independientes. (RF-45, RF-46, RF-47, RF-48)
      Hecho cuando: `pytest -q tests/test_cargas_pf.py tests/test_cargas_pf_web.py
      tests/test_cargas_pf_guion_016.py tests/test_cargas_tres_pasos_front.py` en verde.
      Hecho el 2026-10-23 (código) y el 2026-10-24 (pruebas de RF-46 en la web y en el plan,
      y de RF-48: cada carga se mide con las variaciones de las demás inactivas).
- [x] T12. Validación: cada RF citado por al menos una prueba y en verde. (Todos)
      Hecho cuando: `grep -rnoE "025:RF-[0-9]+[b-c]?" tests | sort -u` lista todos los RF.
      Hecho el 2026-10-24: los 48 RF (y RF-6b, RF-12b, RF-25b, RF-25c, RF-42b) citados con la
      forma `025:RF-n` que cuenta `test_inventario`; RF-46 y RF-48 con prueba propia nueva.
- [x] T24. Retro (033, 2026-10-29): RF-69 a RF-77, añadidos a la spec como cambio después de
      escribir las tareas e implementados con su prueba sin tarea propia. (RF-69 a RF-77)
      Hecho cuando: las pruebas que los citan pasan (pruebas de `tests/test_escalera_optima.py`, `tests/test_obras_pf_guion.py` y `tests/test_casos_por_anio.py`).
      Ampliado el 2026-11-14 (RF-77 en el PIDE, hallazgo H1): `tests/test_procedencia_capex_web.py` en rojo con el
      código anterior (escala 1 y moneda None en el recibo) y en verde con la escala del perfil.
- [x] T25. El índice de cabecera y el de clientes, solo al asignar la fuente o al pulsar
      «Actualizar índice», nunca al abrir la pestaña. (RF-78)
      Hecho cuando: `pytest -q tests/test_libros_por_anio_front.py` en verde.
      Hecho el 2026-10-29: retirado el `useEffect` de `Libro` que lanzaba los dos índices en
      cada montaje; el índice sale de `subir` y `porRuta` con la fuente recién asignada.
- [x] T26. «Cargas nuevas <año>», copia fresca de «Sin proyecto <año>» en cada inserción, con sus
      etapas al día y comparada objeto a objeto con «Sin proyecto» antes de activar las cargas; «Con
      proyecto» frente a «Sin proyecto» sin sus obras ni sus cargas; un reintento y, si sigue distinto,
      aviso. (RF-61, RF-79 a RF-83)
      Hecho cuando: `pytest -q tests/test_casos_por_anio.py tests/test_casos_pf.py tests/test_cargas_pf_guion_007.py
      tests/test_seis_reglas.py` en verde.
      Hecho el 2026-11-12 (PA297): `casos_pf.cargas_nuevas` borra el caso del sistema (nombre y marca) y lo
      copia otra vez con `AddCopy`, llama a `etapas_al_dia`, compara con `foto_de_red` y
      `diferencias_de_red` y, con `con`, `con_frente_a_sin`; `_a_cargas_nuevas` y `preparar` le pasan los
      alimentadores marcados y «Con proyecto». Pruebas con `fake_pf`, en rojo con el código anterior. Dos flujos
      más por inserción (el de «Sin proyecto» y el de «Con proyecto»); el de la copia es el de partida.
- [x] T27. [DIgSILENT] En una copia del proyecto PA297 con los bancos y los tramos de dos conductores
      de 120 mm² que el operador puso en «Sin proyecto», insertar una carga unitaria (3.2) y un bloque
      (3.1) desde la web y comprobar en DIgSILENT que «Cargas nuevas» los tiene, con la hora de «Sin
      proyecto» y la comparación sin diferencias. (RF-79 a RF-83)
      Hecho cuando: el informe de la inserción dice `igualdad.iguales` y la sonda de solo lectura lo confirma.
      Hecho el 2026-11-22 en DIgSILENT, sobre una copia del proyecto de prueba en una copia de su espacio (bloque
      D:/csg/PM_IMPL/DIG_BLOQUE2/T27_025/): el bloque (3.1) desde la web crea su carga en «Cargas nuevas» con su variación
      y el informe da `igualdad` {frente_a: «Sin proyecto», iguales: true, diferencias: []} (12:25); la unitaria (3.2), con
      una carga de prueba en el mismo punto y con la misma potencia (la del formulario original ya existe en la red y, por
      014:RF-25 y 040:RF-3, no se crea: lo dice ahora el aviso de 025:RF-86), entra en «Cargas nuevas» (182 → 184 cargas con
      el bloque) con `iguales: true` (13:07). La sonda de solo lectura confirma las cargas y la hora de «Cargas nuevas»,
      la misma que «Sin proyecto» (`sonda_tras_unitaria.json`, `sonda_tras_bloque.json`).
- [x] T28. La subida por año en la web: campo «Año» en cabecera y clientes, `demanda_subir(anio)` y
      `_reemplazar_carpeta(subcarpeta)`; sin año con años ya separados, 422 sin tocar nada. (RF-84)
      Hecho cuando: `pytest tests/test_demanda_medida_web.py -k rf84` en verde y `npm test` entero. Hecho en esta
      entrega (LIBROS-ANIO, 4d).
- [x] T29. La carpeta por años en la web: «Elegir carpeta (por años)» en cabecera y clientes, la ruta relativa
      de cada libro (`webkitRelativePath`), `ruta_por_anio` y `_reemplazar_carpeta(por_rutas)`. (RF-85)
      Hecho cuando: `pytest tests/test_demanda_medida_web.py -k rf85` en verde y `npm test` entero. Hecho en esta
      entrega (LIBROS-CARPETA, 4d).
- [x] T30. El aviso final de una inserción sin cargas creadas dice cada fila sin crear con su motivo, y «ninguna fila
      coincide» solo sin filas sin crear (corrida de la T27 del 22-11). (RF-86)
      Hecho cuando: `pytest tests/test_cargas_pf_guion_007.py -k rf86` en rojo sobre N5 y en verde con el arreglo.
      Hecho en DIG2-T27U (22-11): rojo por aserción (rojo_125606, 1 failed) y verde con el arreglo (cargas, trazabilidad,
      capas e inventario).
- [x] T31. La línea de conexión de otra carga nueva no es un tramo, y un tramo sin barras no detiene las cargas. (RF-87)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_016.py -k rf87` en rojo por aserción sobre 66f01cce y en verde
      con el arreglo, y las cargas del V4 se aplican en Nasca.
      Cerrada el 2026-12-03 en código: rojo (2 failed) y verde (19 passed); la aplicación en Nasca queda en
      `D:/csg/PM_IMPL/nasca_ica_20261203/nasca_con2.log`.
- [x] T32. La recalibración deja la demanda en «Con proyecto» y «Cargas nuevas» con sus variaciones apartadas mientras
      escribe. (RF-88)
      Hecho cuando: `pytest -q tests/test_recalibracion_casos_025.py` en verde.
- [x] T33. La etapa de cada carga nueva, al día al activarla en «Cargas nuevas <año>». (RF-89)
      Hecho cuando: `pytest -q tests/test_casos_por_anio.py -k etapa_de_una_carga_nueva` falla por aserción sobre ee217769
      (la etapa 5 s después de la hora del caso con la carga anotada como activa) y pasa después, con las vecinas de los
      casos en verde.
      Cerrada el 2026-12-06 en código: rojo datos/registros/puertas/puertas_0612/medidas/rojo_025_rf102.log (AssertionError
      1760000005 <= 1760000000) y verde verde_025_rf102.log (344 passed: casos por año, casos, cargas 007, estudios,
      «Con proyecto» sin cargas y ajuste por proyecto). Lo motivó la sonda de solo lectura de los casos de Pisco y Nasca
      (digsilent/sonda_casos_pisco.log y sonda_casos_nasca.log): «Cargas nuevas» con 16 y 43 variaciones activas y la
      demanda de «Sin proyecto» (57,9 MW frente a 81,2 MW en «Con proyecto», en Pisco).
- [x] T34. [DIgSILENT] Por la web, Pisco y Nasca con «Cargas nuevas» rehecho. (RF-89)
      Hecho cuando: la sonda de los casos lee en «Cargas nuevas» las mismas cargas en la red que en «Con proyecto» y la
      demanda de cada alimentador igual a la de «Con proyecto» sin sus obras, en los dos sistemas.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): las sondas de casos existentes no lo cumplen:
      Pisco (06-12, `datos/registros/puertas/puertas_0612/digsilent/sonda_casos_pisco.log`) tiene las mismas 16 `Carga_`
      en los dos casos, pero AL209, CHI201, PA217, SI112 y SI213 con otra demanda en «Con proyecto» (AL209: 6,2 MW
      frente a 23,4 MW); la del 07-12 (`sonda_pisco_0712.log`) difiere en 20 de 24; Nasca (06-12) en 7 de 19. Son
      anteriores a rehacer «Cargas nuevas» con RF-89. Falta rehacerlo por la web y la sonda en los dos sistemas.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): la última corrida de Pisco con los tres
      casos (trabajo 4779cafae15c, 07-12, `datos/registros/puertas/puertas_0612/digsilent/c8_pisco.json`) da SI112 con
      3 929,2 kW en «Cargas nuevas» y 600,4 kW en «Con proyecto» con su transferencia a SI213, sin sonda que compare
      los dos casos sin las obras; Nasca no tiene sonda de casos posterior al 06-12. No se cierra.
      Cerrada (21-12, con las sondas de casos del 18-12 tras rehacer los casos por la web): Pisco
      (`datos/registros/pisco_maximas_20261218/diez_por_ciento/orden.log`) «Cargas nuevas» 79,5305 MW y 1320 cargas, igual
      que «Con proyecto», con las mismas cargas («distintas 0»); Nasca (`nasca_maximas_20261218/diez_por_ciento/orden.log`)
      67,0526 MW y 1065 cargas en los dos casos. En `antes.json` cada carga tiene los mismos parámetros en los dos casos,
      así que la demanda de cada alimentador es la misma.