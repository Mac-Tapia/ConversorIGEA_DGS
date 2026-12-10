# Tareas — Spec 017

Estado: aprobadas (2026-10-15) · Fecha: 2026-10-15

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

- [x] T1. `python-docx` en `requirements.txt` y `pyproject.toml`; `src/convertersmartgrid/adaptadores/informes.py`
      con `ConfigInforme` (clave `informes` del perfil) y la clave en
      `config/perfiles/electro_dunas.json` (bandas del modelo). (RF-4, RF-5, RF-13, RF-14,
      RF-115)
      Hecho cuando: `pytest -q tests/test_informes.py` en verde e índice al día.
- [x] T2. `informes.py`: `Caso`, `Etapa`, pérdidas anuales, factor de carga, etapa
      recomendada y veredicto de factibilidad. (RF-15 a RF-19, RF-31, RF-33, RF-34, RF-43,
      RF-54 a RF-60, RF-71, RF-72)
      Hecho cuando: las pérdidas de EMAPICA salen como en el modelo, en
      `tests/test_informes.py`.
      Corrección (2026-11-15, f4/INF-FP, orden del auditor 28): los coeficientes 0,3 y 0,7 del factor de pérdidas
      ya no van fijos en el código: salen del registro normativo (`vad.anexo4.factor_perdidas_empirico`, TdR VAD
      vigente, Anexo 4-14, que exige el num. 6.9), con la cita de la norma; sin la regla, error. Mismo resultado.
- [x] T3. `informes.py`: redacción de análisis, conclusiones, antecedentes, descripción y
      transformador. (RF-20 a RF-22, RF-50, RF-107, RF-108, RF-121, RF-122)
      Hecho cuando: `pytest -q tests/test_informes.py` en verde.
- [x] T4. Sonda en DIgSILENT (solo lectura, sobre un proyecto ya importado): exportar el
      diagrama geográfico de CA191 a PNG con el coloreado por tensión y restaurar el
      coloreado. Anotar en el plan qué llamadas sirven. (RF-10, RF-11, RF-116)
      Hecho cuando: hay un PNG legible a 150 ppp y el plan lo anota.
      Resultado (2026-10-15): con el motor sin ventana `WriteWMF` deja un fichero vacío,
      así que no hay imagen de DIgSILENT que exportar (RF-11b). Las imágenes se dibujan con
      `src/convertersmartgrid/adaptadores/mapa_informe.py` desde el GPS de barras y tramos y los resultados del
      flujo que guarda `tools/estudios_pf.py` (`geo`), a 250 ppp con las bandas del perfil.
      En CA191: 6 imágenes (ubicación, tensión y cargabilidad, actual y proyectado) en el
      informe generado desde la web.
- [x] T5. `src/convertersmartgrid/adaptadores/libros_informe.py`: libro de pérdidas y tabla de costes, y
      `config/costes_referenciales.example.json` con precios de la web y su fuente. (RF-39b a
      RF-39e, RF-40c, RF-61 a RF-64)
      Hecho cuando: `pytest -q tests/test_libros_informe.py` en verde.
      Estado 2026-10-15: libro de pérdidas hecho y probado; la tabla de costes queda para la
      evaluación económica (el usuario: en CA191 bancos fijos de 300 kvar en 10 kV y 450 kvar
      en 22,9 kV, sin costes).
- [x] T6. `src/convertersmartgrid/adaptadores/informe_docx.py`: los dos informes sobre un modelo base, con
      huecos, tablas y figuras, y escritura atómica. (RF-2, RF-3, RF-6 a RF-9, RF-23 a
      RF-25, RF-27, RF-44, RF-45, RF-106, RF-113, RF-114, RF-118, RF-120)
      Hecho cuando: `pytest -q tests/test_informe_docx.py` en verde.
- [x] T7. Casos, medidas, imágenes y restauración sin un guion `tools/informes_pf.py` aparte
      (cambio de diseño, 033: el informe se arma con lo que guardan `tools/estudios_pf.py` y
      `tools/obras_pf.py` al correr los casos desde la web, y `mapa_informe.py` dibuja las
      imágenes con el GPS, RF-11b); falta lo que solo da DIgSILENT con ventana.
      (RF-1, RF-1b, RF-10 a RF-12, RF-24, RF-28 a RF-30, RF-46 a RF-49, RF-52, RF-53,
      RF-109 a RF-112, RF-116, RF-117)
      Hecho cuando: las pruebas que citan los RF de esta tarea pasan sobre `fake_pf`.
      Cierre 2026-11-03: RF-12 hecho (sin GPS, `tools/estudios_pf.py` guarda `esquema` y
      `mapa_informe.esquematico` lo dibuja con su pie; `tests/test_estudios_pf_guion.py`,
      `tests/test_mapa_informe.py`); RF-112 con su pie probado; RF-11, RF-110 y RF-111 no se
      usan (sin ventana no hay diagrama de DIgSILENT ni mapa de fondo, RF-11b y RF-124).
      Cambio 2026-11-13: RF-111 vuelve a usarse, con el fondo de calles o satélite de la vista previa
      (`mapa_cargas.fondo_del_informe`); el mapa de la web y el punto leído en DIgSILENT, en las aclaraciones de
      RF-124; pruebas en `tests/test_mapa_cargas.py` y `frontend/test/puntosDeDiseno.test.mjs`.
- [x] T8. Etapas 1 a 3: bancos existentes y del proyecto anterior, sonda y uso de `ComCapo`
      y `ComPlaceopt`. (RF-32, RF-35 a RF-40d)
      Hecho cuando: pruebas sobre `fake_pf` en verde y la sonda anotada en el plan.
      Cierre 2026-11-03: RF-38 en el Word (`tests/test_informe_alternativas.py`), RF-40d en
      `tests/test_obras_pf.py`; RF-36b a RF-36d no se usan (015:RF-61) y RF-39, RF-40 y
      RF-40b tampoco: la escalera de 063 sustituye a `ComCapo` y `ComPlaceopt`, así que no
      hace falta la sonda (anotado en el plan).
- [x] T9. Etapas 4 y 5 con la troncal de la 016 (necesita las T6 a T8 de la 016).
      (RF-41 a RF-42f)
      Hecho cuando: pruebas sobre `fake_pf` en verde.
      Cierre 2026-11-04: RF-42 con la lectura A que eligió el usuario, en
      `tests/test_obras_pf_016.py` y `tests/test_obras_pf_guion_016.py`.
- [x] T10. Transformador de la SET en el proyecto de transmisión, sin guardar. (RF-65 a
      RF-70, RF-119)
      Hecho cuando: pruebas sobre `fake_pf` en verde.
      Cierre 2026-11-03: falta RF-42, con su duda en la spec. Hechos RF-41 y RF-42b (obra
      de sección con `hasta`: el camino de la cabecera a la SED con el árbol de la 016) y
      RF-42c (la SED que no está se dice), en `tests/test_obras_pf_016.py`.
      Sonda del 2026-10-15 (solo lectura, solo cargas, barras y trafos de AD08): las 859
      cargas de AD08 son por barra de SET y tensión (`LElCarmen10` en `CAR10A`, 7,53 MW;
      `LElCarmen23` en `CAR23A`), ninguna por alimentador; CA191 va dentro de `LElCarmen10`,
      bajo el `ElmTr3` `TR1 EL CARMEN_N` (60/23/10 kV). Decidido por el usuario: Δ de
      cabecera de 4.2 sumado a la carga de la barra, caso «{año}_D» (RF-67 cambiado).
      Estado 2026-10-15: `tools/transformador_set_pf.py` (con `--listar`), probado en
      `tests/test_transformador_set_pf.py` y en DIgSILENT real sobre AD08 con Δ = 0
      (no hay flujo de «Con proyecto» de CA191 guardado): 2026_D, `LElCarmen10`,
      devanado de 10 kV al 42,27 %, carga restituida; el listado da 525 cargas con
      transformador en 28 s. Botones en 4.4.2. Cierre 2026-11-03: el unifilar (RF-69,
      RF-119) lo dibuja `mapa_informe.transformador_de_la_set`, probado en
      `tests/test_mapa_informe.py`; la prueba con un Δ real queda en la T14.
- [x] T11. API, trabajo en el carril `powerfactory` y CLI con el mismo plan. (RF-26, RF-82,
      RF-96, RF-97, RF-99, RF-103 a RF-105)
      Hecho cuando: una prueba por endpoint en `tests/test_web_api.py`.
      Estado 2026-10-15: `GET informes` (contexto), `POST informes/estudio` y
      `POST informes/factibilidad` en el carril `engine`, con lo ya guardado, probados en
      `tests/test_informe_web.py`; RF-82 (formulario en el servidor) hecho el mismo día;
      faltan el carril `powerfactory` (con T7) y la CLI.
      Cierre 2026-11-03: una prueba por endpoint en `tests/test_informe_web.py` (también
      `perdidas/path`, `DELETE perdidas` y `transformador/cargas`, en el carril
      `powerfactory`); el estudio va al carril `engine` porque se arma con lo guardado
      (cambio de diseño del plan); la CLI, en `tests/test_informe_web_cli.py` (RF-105).
- [x] T12. Paso «4.4 · Informes» en la web (antes «5 · Informes», cambiado por el usuario
      el 2026-10-15). (RF-51, RF-73 a RF-95, RF-98, RF-100 a RF-102, RF-124, RF-125)
      Hecho cuando: `npx tsc --noEmit -p frontend`, `npm run build` y checklist del skill
      `convertersmartgrid-frontend`.
      Estado 2026-10-15: `InformesPF.tsx` con los dos formularios, botones «Generar»,
      huecos, descarga e informes generados; el libro de pérdidas se sube y se lee en 4.4.2
      (RF-93, RF-94); faltan las etapas de 5.2 (RF-83 a RF-88, con T8 y T9), el proyecto de
      transmisión (RF-95, con T10), la vista previa de ubicación (RF-124) y las miniaturas
      (RF-101, con T7).
      Estado 2026-11-03: RF-83 a RF-88 no se usan (las etapas salen de las obras de 4.1 y
      de la escalera de 063); RF-95, RF-101 y RF-124 ya tienen prueba. Falta pasar
      `tsc`, `npm run build` y la checklist en el navegador sobre esta revisión.
      Cierre 2026-11-04: `npm run typecheck` y `npm run build` correctos; en el navegador, con la web de esta rama y datos
      propios, la pestaña del asistente en modo claro y oscuro. El paso 4.4 con un proyecto de DIgSILENT sigue en T13, T14 y T19.
- [x] T13. [DIgSILENT] Prueba en DIgSILENT: informe de estudio de CA191 desde cero, con los bancos de
      «CA191 13», revisado por el usuario.
      Hecho cuando: el usuario da por bueno el `.docx`.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T14. [DIgSILENT] Prueba en DIgSILENT: informe de factibilidad de una carga nueva del libro de
      cargas nuevas, con AD08 V4.
      Hecho cuando: el usuario da por bueno el `.docx`.
      Pendiente aparte (usuario, 2026-10-16): es otro análisis, el punto de diseño de una
      carga nueva ingresada sola en 3.2, no las del libro en bloque. La prueba de estudio
      con IN191 + TA295 se cerró sin ella.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T15. Validación: cada RF citado por al menos una prueba y en verde. (Todos; RF-142 y RF-143, el resumen
      ejecutivo de cualquier corrida de 4.2, añadidos el 2026-11-13 con sus pruebas en
      `tests/test_informe_docx.py` y `tests/test_estudios_pf_web.py`; el mismo día, por decisión del usuario, en una
      hoja del informe modelo: `test_resumen_ejecutivo_en_una_hoja_con_la_cabecera_del_modelo`)
      Hecho cuando: `grep -rnoE "017:RF-[0-9]+" tests | sort -u` lista todos los RF.
      Cierre 2026-11-04: todos salvo los 19 que declaran «no se usa», 16 de ellos aceptados por el usuario.

- [x] T16. Etapa «refuerzo de la red» con la terna y el enlace, y su descripción en el
      informe. (RF-126, RF-127)
      Hecho cuando: las pruebas que citan 017:RF-126 y RF-127 pasan y el informe de
      estudio de TA295 en DIgSILENT trae la etapa.

- [x] T17. Alternativas de obras en el informe de estudio: bancos y cambio de sección,
      con el trecho del conductor desde–hasta, su plano y los bancos existentes por nodo.
      (RF-128 a RF-135)
      Hecho cuando: las pruebas que citan 017:RF-128 a RF-135 pasan y el informe de
      CA191 medido en DIgSILENT trae las dos alternativas.
      Estado 2026-10-16: pruebas en `tests/test_informe_alternativas.py`; CA191 medido en
      DIgSILENT (alternativa 1, bancos: 0,883 p.u. y 108 %, no cumple; alternativa 2, con
      el cambio de sección: 0,985 p.u. y 63 %, cumple; un trecho de 6,58 km en 21 tramos de
      14812 hasta SE20701) e informe generado; falta que el usuario lo dé por bueno, y que
      la web lo haga al ejecutar los estudios (el plan ya lleva las alternativas).
      Cierre 2026-11-03: la web lleva las alternativas del proyecto y de los alimentadores
      marcados al flujo de «Con proyecto» (`tests/test_informe_alternativas.py`); la
      revisión del usuario pasa a la T19.

- [x] T18. Documentos del solicitante en 4.4: PDF de la carta u oficio en la factibilidad y
      varios PDF del expediente en el estudio, leídos con su texto o con OCR. (RF-136 a RF-141)
      Hecho cuando: las pruebas que citan 017:RF-136 a RF-141 pasan, también con los PDF de
      `referencia/` (`CSG_SOLICITUD_PDF`, `CSG_SOLICITUD_DIR`), y se ve en el navegador.
      Ampliación 2026-11-13 (aclaración de RF-141): los PDF de la lectura en curso no se borran; 409.
      Hecho cuando: `tests/test_datos_duraderos.py::test_pdf_con_la_lectura_anterior_en_curso_responden_409`
      (017:RF-141) en verde.

- [x] T19. [DIgSILENT] Informe de estudio de CA191 con las dos alternativas medidas en
      DIgSILENT desde la web, revisado por el usuario. (RF-128 a RF-135)
      Hecho cuando: el usuario da por bueno el `.docx`.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T20. El resumen ejecutivo por caso y sus botones. (RF-144, RF-145, RF-146, RF-147, RF-148)
      Hecho cuando: `resumen_casos`, `escribir_resumen_caso`, la ruta y los botones.
      Cerrada el 2026-11-25: rojo válido y verde en sus pruebas.
- [x] T21. Un solo resumen ejecutivo del sistema con los tres casos y un solo botón. (RF-149)
      Hecho cuando: `resumen_del_sistema` da las tres secciones y la web pide el del sistema.
      Cerrada el 2026-11-25: rojo válido y verde en `tests/test_resumen_casos.py`.
- [x] T22. El resumen del sistema dice lo que está aplicado: calibración válida con su propio aviso, las obras
      aplicadas con su costo una vez y los nodos de cada tramo desde la lectura guardada. (RF-150, RF-151, RF-152)
      Hecho cuando: `tests/test_resumen_casos.py` (017:RF-150 a RF-152) en verde y el resumen de Pisco rehecho.
      Cerrada el 2026-11-25: rojo válido por aserción y verde.
- [x] T23. El resumen no da por aplicada la obra que DIgSILENT ya no tiene. (RF-153)
      Hecho cuando: `tests/test_resumen_casos.py` (017:RF-153) en verde y el resumen de Pisco sin el expreso ni la SET
      nueva de AL209.
      Cerrada el 2026-11-25: rojo válido por aserción y verde.
- [x] T24. MAPA-CON-LA-CONVERSION (27-11, captura del usuario: SEN0001 de LL202 sin red ni nodo en el mapa). El mapa
      usa la geografía de la conversión y propone el nodo más cercano. (RF-154)
      Hecho cuando: `tests/test_mapa_cargas.py` y `tests/test_cargas_pf_ubicacion.py` (017:RF-154) en verde. Hecho el
      2026-11-27: 31 passed; con la geografía real de LL202, 214 tramos y el nodo 12887 propuesto a 4,84 km, el mismo
      que mide el plan. La pantalla en el navegador se revisa al integrar la rama.
- [x] T25 FICHA-DE-OBRA-DE-LINEA (27-11, la terna de LL202 sin sus extremos ni su conductor en el resumen). (RF-155)
      Hecho cuando: `tests/test_resumen_casos.py` (017:RF-155) en verde con su rojo por aserción, y el resumen de
      «Con proyecto» del proyecto de LL202 lleva la ficha de su terna con sus coordenadas. Hecho el 2026-11-27
      (evidencia en el commit que lo integra).
- [x] T26 CUADRO-DE-PERDIDAS (27-11). Pérdidas, tramo más cargado y caída en MT por alimentador y caso. (RF-156)
      Hecho cuando: `tests/test_resumen_casos.py` y `frontend/test/obrasEstadoActual.test.mjs` (017:RF-156) en verde con
      su rojo por aserción, `tsc` y `npm run build`, y el cuadro sale en «Estudios» con los estudios guardados. Hecho el
      2026-11-27 (evidencia en el commit que lo integra).
- [x] T27 CUADRO-AVISA-DESVIO (27-11). La cabecera que se aparta de la calibrada, dicha en el cuadro. (RF-157)
      Hecho cuando: `tests/test_resumen_casos.py` (017:RF-157) en verde con su rojo por aserción. Hecho el 2026-11-27
      (evidencia en el commit que lo integra).
- [x] T28 RESUMEN-CLARO-DE-OBRAS (30-11, LL202). Qué es cada obra, dónde va y si está costeada. (RF-158)
      Hecho cuando: `tests/test_resumen_casos.py -k rf158` en verde. Hecho el 2026-11-30 (evidencia en el commit que
      lo integra).
- [x] T29. «Repetir informe» y «Reproducir» desde la web. (RF-159, RF-160)
      Hecho cuando: `pytest -q tests/test_informe_web_cli.py tests/test_piezas_enganchadas.py` en verde.
