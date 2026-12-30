# Tareas — Spec 072

Nota P04 procedencia CAPEX (2026-11-08), sin cerrar criterios originales: el
primer commit de preparación conserva RED funcional y depende de la guarda pública
P22 `1221a8ac785a92b76859d9332bb91c351ffa643a`. Se probará el adaptador contra esa
API real y luego la conexión de los tres consumidores y sus recibos persistidos.
El avance/rojos y límites quedan en `p04_procedencia_capex_20261108/HANDOFF.md`
externo. No se atribuye vigencia por carpeta, ni se sella una obra histórica sin
enlace; T14/T13/T11/T9b y la aceptación nativa siguen abiertas.

Verificación CPU posterior con la API P22 real: 95 pruebas enfocadas aprobadas,
incluidos hijos propios que intentan escribir/reemplazar durante la lectura,
configuración mutable, fuentes distintas, planes/JSON, documento real y espacio
persistido releídos. El contraste contra la base conserva fórmulas, costos,
avisos y decisiones sintéticas; no modifica ni valida elecciones empresariales
reales. El campo opcional no atribuye procedencia a registros históricos. No hay
ensayo PowerFactory ni revisión visual del DOCX (renderer no disponible).

- [x] T1 Estudio de planeamiento: año de presentación, año 00 y años calculados. (RF-1, RF-2, RF-3)
      Hecho cuando: prueba con dos años de presentación distintos, sin ningún año en el código.
- [x] T2 Contrato de costos y adaptador SICODI, con cruce por código, tensión, estructura y sector típico. (RF-5, RF-7, RF-8, RF-9)
      Hecho cuando: prueba con los TXT públicos y medida de cuántos tramos de una red real cruzan.
      Medido el 2026-11-02, SICODI de la Res. 184-2026-OS/CD contra los 25 códigos de línea que lista el inventario de una red de EMPB:
      22 con costo y 94,7 % de sus tramos. Los otros 3 terminan en `H`, tensión que el SICODI no trae, y quedan como hueco nombrado.
      Falta declarar la moneda (el TXT no la dice) y el sector típico de cada sistema.
- [x] T3 Adaptador de módulos estándar de transmisión. (RF-5, RF-6)
      Hecho cuando: el fichero de la resolución está ubicado y una obra de transmisión se valora con él.
      Hecho el 2026-11-06: el adaptador; el fichero real pasa a T13. `costos_fuentes.leer_modulos_transmision` lee un libro de
      módulos por el mismo contrato que el SICODI (ámbito `transmision`, resolución, año, moneda, URL, fecha y huella), con las
      columnas declaradas porque cada resolución cambia la disposición; `valorar_obra` valora cada elemento con la fuente de su
      ámbito, nombra lo que no cruza (sin módulo, sin zona, sin metrado, otra unidad) y suma por moneda sin convertir; y
      `valorar_metrados` rechaza una fuente que no sea de distribución. Evidencia: `pytest -q tests/test_modulos_transmision.py
      tests/test_estudio_y_costos.py`, 37 aprobadas con los tres `CSG_*` de los TXT, sin omitidas. Ubicado el 2026-11-06: la base
      la aprobó la Res. 152-2026-OS/CD y la sustituyó la Res. 181-2026-OS/CD (vigente desde el 26-07-2026, factor de Amazonía 1,0869
      con su sustento en el art. 2), publicada en `https://www.osinergmin.gob.pe/Resoluciones/Resoluciones-GRT-2026.aspx` como carpeta
      «Base de Datos de los Módulos Estándares de Transmisión»; esa página solo enlaza los PDF, y la carpeta no se descargó.
- [x] T4 Metrados desde la red. (RF-15)
      Hecho cuando: los metrados de un alimentador real cuadran con sus longitudes.
- [x] T5 Proyección de mercado y prueba contra lo ocurrido. (RF-10, RF-11)
      Hecho cuando: medida contra la tasa de 029 en una prueba sin mirar el futuro.
      Medido el 2026-11-02 con el Formato 01 de `PIDE 2026` de Empresa B (energía 2015-2025): 53 sistemas son 9 perfiles
      distintos. Mediana de error a 1, 4 y 8 años: tasa media 3,55/5,92/6,28 %; tendencia 4,58/6,24/6,41 %; tasa de un año
      (referencia) 4,93/7,98/9,40 %; sin crecimiento 4,70/9,30/12,21 %. Corte 2021 → 2025, sobre las 53 series: 12,5 % la tasa
      media y 15,8 % la referencia. Pocos perfiles y una sola empresa: orienta, no generaliza. Faltan variables exógenas (031)
      y la máxima por SET y alimentador.
- [x] T6 Obras acumuladas por año. (RF-12)
      Hecho cuando: en DIgSILENT, sobre un proyecto de prueba, cada año conserva las obras de los anteriores.
      La copia de «Con proyecto» traía todas las obras en todos los años; ahora cada año activa las suyas y las anteriores.
      Medido el 2026-11-02 en DIgSILENT, sobre una copia de L19243 borrada al terminar, con dos variaciones de prueba que acortan un
      tramo. Releído cada caso al final, con flujo convergido: año 00 sin obras, 04 con la A y 08 con las dos, y los largos coinciden.
      Pérdidas sin y con obras: 662,80 y 660,13 kW en el 04; 853,75 y 850,12 kW en el 08. «Con proyecto» original no cambió. No se
      probó con obras reales de la spec 011 ni por la web, que se prueba con el estudio completo (T11).
- [x] T7 Evaluación con y sin proyecto, y F01 a F15. (RF-13, RF-14, RF-16)
      Hecho cuando: pruebas de cada formato, con los huecos nombrados.
      F03 y F04 salen de la tensión de cada barra; F04 mide la barra de baja de cada SED, no el extremo de una red de baja que no está
      modelada, y lo dice. F06 lee el último estudio de confiabilidad guardado. La evaluación con y sin proyecto solo mide el ahorro
      de pérdidas: la energía no servida y la calidad no entran en el flujo.
- [x] T8 Generadores de los módulos del plan y del PIDE. (RF-4, RF-13, RF-14, RF-17, RF-21)
      Hecho cuando: los siete documentos se generan para una empresa de prueba.
      Hecho con una empresa de prueba sintética. Presentan lo medido y sus huecos; no redactan análisis, que es del asistente (T9).
      La revisión del contenido con el usuario sobre una empresa real es T11.
- [x] T9 Herramientas del asistente y registro del corpus revisado. (RF-18, RF-19)
      Hecho cuando: el asistente completa un estudio por las rutas de la web, y el corpus revisado queda registrado.
      Hecho el 2026-11-06: la parte de código; la revisión humana real y el entrenamiento pasan a T9b (spec 033: la GPU está en
      pausa por orden del usuario). La orden «haz el pide de P para 2031» propone un plan que espera confirmación y, confirmado,
      va por `POST /pide` con la cola real y deja los siete módulos del plan y del PIDE (072:RF-4); sin año de presentación en la
      orden ni en el perfil, el plan lo pide antes de confirmar, y el del perfil se usa y se dice; el libro CAPEX y el Formato 01
      que nombra la orden van en el cuerpo de la misma ruta, y uno que no existe se dice (`web/asistente_operacion._pide`,
      `asistente/ejecutor`). El corpus: `asistente/corpus_redaccion.py` y `tools/corpus_redaccion_pide.py` registran, en un JSONL
      de solo añadir junto al corpus, la decisión de una persona por fragmento (revisor, fecha, uso `redaccion` o `formato`,
      huella del texto); el maestro no cuenta como revisión humana, «verdad eléctrica» no es un uso, y lo aprobado se exporta con
      las cifras y los códigos de elementos ocultos. Evidencia: `pytest -q tests/test_asistente_planeamiento.py
      tests/test_corpus_redaccion.py`, 11 aprobadas.
- [ ] T9b Revisión humana del corpus PIDE de la empresa de referencia y entrenamiento del asistente con lo aprobado. (RF-19, RF-52)
      Hecho cuando: el registro `revision_redaccion.jsonl` del corpus real tiene revisiones de una persona o del revisor
      independiente con origen «maestro» (RF-48; usuario, 2026-11-19 y 2026-12-06), su resumen consta aquí,
      y un modelo entrenado con lo exportado pasa sus puertas (070, 071) sin bajar la prueba sellada.
      Falta: la revisión, que es de una persona (`tools/corpus_redaccion_pide.py --dataset <corpus> --pendientes 20`, luego
      `--decisiones <json> --revisor "<nombre>"`), y el entrenamiento en GPU, en pausa por orden del usuario.
      Relectura P17 (2026-11-08): corpus existente de 12 255 fragmentos elegibles;
      cero revisados y cero aprobados; el registro de revisión no existe. Preparada
      selección revisable de 19 documentos DOCX distintos, con fragmentos y
      procedencia, y plantilla de decisiones sin completar. No se creó ninguna
      revisión humana ni se entrenó; evidencia externa `paralelo_p17_20261108/revision_humana`.
      Revisión del maestro (2026-11-20, revisor independiente, origen «maestro»): 812 aprobadas, 2 217 a corregir y
      9 226 rechazadas. Por la orden del usuario del 2026-11-19 (RF-48) cuenta para cerrar, marcada con su origen; sus
      huecos de código y el ajuste con el prompt de redacción van en T25. Sigue abierta: faltan registrar esas
      decisiones con `--origen maestro`, sellar y el turno de GPU que lanza d8.
      Ajuste en GPU (2026-11-21, cola de d8): 661 ejemplos de entrenamiento, una época, pérdida media 1,825, candidato sin
      promover en `GPU_BLOQUE/072_T9b/qlora_e1`. Falta examinarlo con las puertas de T26 (la orden de la cola está en el
      HANDOFF de MEJ31): cierra cuando `tools/asistente_qlora.py evaluar` lo apruebe. La prueba sellada del intérprete no
      baja porque el modelo de redacción no lo sustituye ni se activa (RF-56).
      Examen real (2026-11-21, `GPU_BLOQUE/072_T9b_eval`): rechazado; la pérdida mejora mucho, pero un caso de prueba pone
      cifras y repite una frase. Las correcciones son T27; queda el segundo ajuste con el sellado nuevo y su examen.
      Listo para Colab: lo lanza el usuario tras la revisión humana del corpus (2026-12-05, celda «072 T9b» del cuaderno, 113:RF-91).
      Relectura (09-12, sin correr nada): el registro de revisión del corpus real existe (22-11, 13 177 decisiones, todas
      de origen «maestro»). Hay además un examen local del 01-12 (`eval_redaccion_20261201`, semillas 11, 12 y 13, GPU
      del equipo, con la exportación para Colab): los tres «APROBADO», sin salidas con fallo, pérdida por token en
      prueba de 3,32 a 2,01, sin promover ni activar, y el intérprete «no_aplica» (RF-56), así que la prueba sellada no
      baja. No cierra: el entrenamiento se cierra en Colab (usuario, 28-11 y 06-12), y en los traídos de Colab no hay
      ningún candidato de redacción (solo intérprete, MADRL, MASAC, PINN y pronóstico).
      Falta (09-12): el candidato de redacción entrenado en Colab con la celda «072 T9b», traído y examinado aquí con
      `tools/asistente_qlora.py evaluar`.
- [x] T10 Etiqueta de casos de prueba. (RF-20)
      Hecho cuando: consta en la arquitectura y una prueba lo comprueba.
- [x] T12 El COyM del perfil en la propuesta del PIDE y en F10 a F12. (RF-22)
      Hecho cuando: `pytest -q tests/test_formatos_pide.py -k coym` en verde.
- [x] T11 Aceptación real de los dos entregables.
      Hecho cuando: el usuario los revisa en una empresa.
      Nota (orden del usuario del 2026-11-19, aclaración de RF-21): se acepta comparándolos con los entregables oficiales
      custodiados, con acta. Hecho (2026-11-19, wt_59_osin): `adaptadores/aceptacion_publicada.py` lee los capítulos de
      un documento (`titulos_de_docx`, el nivel que usa) y `acta_de_estructura` dice qué módulo cubre cada capítulo y
      nombra los huecos, con origen «maestro/revisor independiente»; pruebas en `tests/test_aceptacion_publicada.py`
      (rojo 5 failed por aserción, verde 5 passed). Corrida con los informes de largo plazo y PIDE custodiados de la
      entrega de comprobación: 30 capítulos, 14 cubiertos por los 7 módulos y 16 huecos nombrados (objetivos,
      antecedentes, anexos y capítulos propios de esa empresa); ningún módulo sin capítulo. Evidencia fuera de git:
      `D:/csg/INTEGRA_54/cierre_tareas/osinergmin/evidencia_072/T11_acta_estructura.json`.
      P17 prepara una comparación de cabeceras declaradas con los ejemplos
      custodiados, sin filas reales ni aprobación: esto no cierra 027 T22 ni T11.
- [x] T13 Base real de módulos estándar de transmisión y una obra valorada con ella. (RF-5, RF-6, RF-9)
      Hecho cuando: la carpeta de la Res. 181-2026-OS/CD (que sustituye la base de la 152-2026-OS/CD) está descargada fuera de git
      con su URL, fecha y huella, sus columnas declaradas a `leer_modulos_transmision`, y una obra de transmisión de una red real
      queda valorada con `valorar_obra`, con sus huecos nombrados.
      Avance del 2026-11-06, sin cerrar: la carpeta de la 181 no está enlazada ni se halló. La página GRT 2026 y los PDF de las Res.
      152 y 181 y del Informe 567-2026-GRT solo remiten a esa página. Probadas en `.../Resoluciones/pdf/2026/` (y en `www2`, espejo
      del mismo servidor) unas 70 rutas: responden la `Base de Datos de los Módulos Estándares de Transmisión.rar` (506 718 534
      bytes, del 26-07-2026: la publicación de la 152), un `.zip` del 02-03-2026 (proyecto de la Res. 34-2026) y una carpeta suelta
      del mismo nombre con los anexos A a C de marzo; ningún nombre con «RR», «181» o «reconsideración». Descargado fuera de git, en
      `~/.convertersmartgrid/costos/bdme_2026/` con su `fuente.json`: el `.rar` de la 152 (SHA-256 `06da65d4…68bc`) y su libro
      `REST_MOD_INV_2025_PU.xlsm` (SHA-256 `670be02c…60cb`). Ese libro trae una hoja de resumen por tipo de módulo y ninguna
      columna de unidad, así que `leer_modulos_transmision` lee ahora varias hojas y la unidad se declara por hoja (km en las
      siete de líneas y cables, `u` en las ocho de equipos; la hoja de valorización del mismo módulo da 25 km); columnas `CODIGO`,
      `Descripción` y `TOTAL GENERAL (USD)`, moneda USD: 1 651 módulos sin repetidos. Una obra de prueba (SET 60/22,9 kV de 25 MVA en
      costa con 8 km de LT 60 kV AAAC 240) se valora en 2 360 890,48 USD con seis elementos, y quedan nombrados el terreno, que no
      tiene módulo, y un metrado en m frente a un módulo por km. Faltan la carpeta de la 181 (pedirla a la GRT o esperar a que se
      enlace) y una obra de una red real.
      Revalidación primaria P17 (2026-11-08): capturados índice GRT 2026 y PDF de
      la 181 con fecha/URL/SHA; el índice solo enlaza sus PDF, sin carpeta de datos
      actualizada. HEAD de la RAR anterior sigue declarando 506 718 534 bytes y
      fecha 26-07-2026; no se volvió a descargar ni se declaró como base de la 181.
      La moneda y las unidades del archivo actualizado no están acreditadas.
      Evidencia externa `paralelo_p17_20261108/fuentes_oficiales/captura_fuentes.json`.
      Nota (orden del usuario del 2026-11-19, aclaración de RF-9): la base es la publicada vigente ya descargada (152);
      la 181 entra por su huella cuando se publique, no es requisito. Hecho (2026-11-19, wt_59_osin):
      `aceptacion_publicada.base_vigente` versiona por huella y vigencia; `obra_desde_formatos_inversion` toma una obra
      real de los F-301 y F-302 publicados y `comparar_valoracion` la valora con `valorar_obra` frente a la cifra
      publicada, con la causa de cada diferencia (factor de costo de su columna, costo básico frente al total con
      indirectos, otra base de precios en el libro) y los huecos del formato; pruebas en `tests/test_aceptacion_publicada.py`.
      Corrida: 1 651 módulos de la 152 (sha256 670be02c…60cb), obra de la Alt1 del plan publicado de un área (39
      elementos): 38 valorados, 27,43 M USD frente a 24,15 M publicados; sin costo el módulo propio del libro
      `TP-060MTMT-040COE_R`, y 50 componentes sin módulo nombrados. Evidencia: `D:/csg/INTEGRA_54/cierre_tareas/osinergmin/evidencia_072/T13_valoracion.json`.
      Enganche (2026-12-09, wt_hilos_bench): el procedimiento del PIDE de la web (`services.pide_procedimiento`) lleva
      `valoracion_publicada`: `aceptacion_publicada.valoracion_publicada` toma de la configuración local de antecedentes
      (`CSG_ANTECEDENTES`, listas `base_transmision` y `formatos_inversion`, ejemplo en `config/antecedentes.example.json`)
      la base vigente con `base_vigente`, comprueba su huella antes de leerla y valora cada obra publicada con
      `comparar_valoracion`; sin esos documentos, un aviso y el procedimiento sigue igual. Pruebas:
      `tests/test_aceptacion_publicada.py::test_la_valoracion_publicada_sale_de_la_configuracion_de_antecedentes`,
      `::test_sin_documentos_publicados_un_aviso_y_sigue` y `::test_el_procedimiento_del_pide_compara_con_lo_publicado`.
- [x] T14 Desde la 098 (2026-11-07): en cada año del PIDE, la obra que pida el año, encima de las anteriores y empezando
      por la de corto plazo del estudio de «Con proyecto» (098:RF-37), con el año en que esta vuelve a fallar
      (098:RF-39, RF-40) como punto de partida. Usuario (2026-11-07): el PIDE se integra como flujo propio, para
      cualquier alimentador y empresa; cubre los años siguientes a los 4 del corto plazo; parte de copias de los casos
      del estudio con su obra de corto plazo ya puesta, y calibra cada año con las proyecciones de demanda de la spec
      de pronóstico (089). Antes, el año 0 a 4 bien hecho (098).
      Contrato autorizado en P17 el 2026-11-08: RF-23 a RF-28. La 089 actual no produce
      proyección anual aceptada: sin ella se bloquea, sin extrapolar sus 28 días.
      Hecho cuando: el modo anual, con proyección aceptada y obras físicas, dé la obra
      de cada año encima de la anterior y su restitución se relea; repetir con datos
      y caso nativo autorizado y conectar el flujo del operador antes de cerrarla.
      Bloqueada por 089 T7 (proyección anual aceptada) y por el ensayo en DIgSILENT sobre copia autorizada (c2, 17-11);
      el 2026-11-20 la proyección la da la 031 (ver abajo).
      Avance (f7, 17-11): el flujo del operador está conectado: «Continuación anual desde corto plazo aceptado» en
      GemeloPIDE.tsx (FormularioPideAnual: las tres fuentes a POST /pide/fuentes, el corto plazo identificado y las
      obras por año), POST /pide en modo anual en el carril powerfactory, y VistaPideAnual con el resultado de cada
      año y la restitución. Sin la proyección anual aceptada, el modo anual se bloquea y lo dice (RF-24).
      Hecho el 2026-11-20 (MEJ18, wt_d8_obras; aclaración de RF-25 y RF-26): `tools/pide_pf.py` en modo anual toma las
      obras declaradas como candidatas desde su año (lo de un año con la misma `alternativa` es una obra; sin ella, todo lo
      del año, como antes), en el orden de la escalera; en el año que falla prueba, encima de las acumuladas, una a una
      las que aún no están puestas, se queda con la primera que cumple y retira la que no (sigue
      disponible para los años siguientes); si ninguna sola basta, todas juntas, y si tampoco, bloqueado. El informe da
      por año `obras_probadas` (con su resultado), `obras_aplicadas` y `obras_acumuladas`, y `punto_de_partida`: el año en
      que el estudio de «Con proyecto» dijo que la de corto plazo vuelve a fallar (su `vuelve_a_fallar`, 098:RF-39,
      RF-40) frente al primero medido, con un aviso si difieren. La proyección aceptada ya no espera a la 089 T7: la emite
      y acepta la 031 (`tools/proyeccion_anual.py`), que lee el mismo `leer_proyeccion_anual`. Pruebas en
      `tests/test_pide_anual.py`: `test_el_anio_prueba_las_candidatas_en_orden_y_se_queda_con_la_primera_que_cumple`,
      `test_la_candidata_que_no_hace_falta_sigue_para_el_anio_que_la_pida`,
      `test_ninguna_sola_basta_ni_juntas_bloquea_y_conserva_el_origen`, `test_sin_alternativa_lo_declarado_para_el_anio_va_junto`, `test_el_anio_en_que_vuelve_a_fallar_es_el_punto_de_partida`
      y `test_proyeccion_emitida_por_la_031_da_la_obra_de_cada_anio_y_restituye` (la proyección emitida por la 031 con
      series sintéticas, la obra de cada año encima de la anterior y la restitución releída, sobre el doble de
      DIgSILENT); rojo por aserción con la herramienta de la base y verde, en `D:/csg/PM_IMPL/MEJ18_OBRAS/`. La repetición
      sobre una copia nativa del proyecto de prueba queda en su guion exacto (`D:/csg/PM_IMPL/MEJ18_OBRAS/T14_guion_nativo.sh`:
      cargas por el arnés, proyección de la 031 con la medición real, aceptación del corto plazo y POST del PIDE anual por
      la web de prueba, y relectura); no se corrió el 2026-11-20 por la puerta viva y la suite de main.
- [x] T15 Contrato anual y continuación en copias con pruebas CPU. (RF-23 a RF-28)
      Hecho cuando: `pytest -q tests/test_pide_anual.py` compruebe acumulación,
      proyección P/Q trazable, negativas y restitución, sin abrir motor.
      Esta tarea de implementación no sustituye la corrida nativa de T14 ni la
      revisión humana de los entregables de T11.
      Implementado en P17 (2026-11-08): demanda absoluta P/Q equilibrada o por
      fases explícitas, por identidad de carga y con archivo/evaluación anual
      aceptada; copias desde el corto plazo y el año previo; obras físicas solo
      cuando el diagnóstico lo exige; relectura y restitución de cargas,
      escenario, obras, referencias físicas, modo/factor de flujo, etapa/hora.
      Pruebas enfocadas: `test_pide_anual`, `test_pide_pf`, `test_pide`,
      `test_pide_economia`, `test_formatos_pide`, `test_modulos_transmision`:
      95 aprobadas en 3,89 s, sin motor ni GPU. T14 sigue abierta por la demanda
      anual real aceptada, la conexión con el operador y el ensayo nativo.
      Verificación ampliada final: 109 aprobadas en 4,66 s con corpus y ejemplos;
      el CLI del corpus funciona desde checkout y sin `src` adyacente con paquete
      disponible. Corregidos bootstrap y UTF-8 de su salida; las pruebas de
      registro/exportación usan corpus temporal, no el registro real.
- [x] T16 Conexión web anual de RF-18 y RF-23 a RF-28. Conservar el flujo histórico,
      custodiar los tres JSON y rechazar rutas/huellas/identidades inválidas antes
      de encolar. Usar el mismo controlador anual en el carril PowerFactory con
      cancelación cooperativa y reporte de restitución. Mostrar fuentes, bloqueos
      y obras por año en React. Hecho cuando pasen API, render, contrato generado,
      typecheck y build CPU; no cierra T14, T13, T11 ni T9b.
      Implementado y probado en P17 web (2026-11-08): DTO generado, custodia de
      originales/derivado con hashes, rechazo previo a la cola, controlador CLI
      único y cancelación cooperativa. Panel React conserva el flujo histórico;
      muestra obras, fuentes y restitución anual. T14/T13/T11/T9b siguen abiertas.
      Evidencia externa: `paralelo_p17_web_20261108/HANDOFF.md`. Sin PowerFactory,
      GPU, aceptación científica ni revisión visual en navegador.
- [x] T17 Tipo de análisis en la web: corto plazo, PIDE o planeamiento de largo plazo. (RF-29 a RF-38)
      Hecho cuando: `pytest -q tests/test_tipos_de_analisis.py` y `node --test test/tiposDeAnalisis.test.mjs` (en
      `frontend/`) en verde, con `npx tsc --noEmit -p .` y `npm run build` sin errores.
      Hecho el 2026-11-11 (rama `trabajo/web-plazos-072`): `estudio_planeamiento.tipos_de_analisis` y
      `GET /api/planeamiento/tipos` dan horizonte, artículos, formatos, módulos y obras de cada tipo desde la metodología,
      `informes_planeamiento.MODULOS`, `escalera_optima.OBRAS_DE_LARGO_PLAZO` y el periodo de corto plazo del perfil;
      `PideIn.plazo` hace que el largo plazo escriba solo sus dos módulos y no aplique obras (422 si se pide), y PIDE o
      largo plazo sin año de presentación se rechazan antes de encolar. En la web, `TipoDeAnalisis.tsx` (selector, ficha,
      pasos con estado e «Ir al paso» a las secciones 1 a 5, aviso del PIDE sin «Con proyecto») y `GemeloPIDE` con el tipo.
      Evidencia: 14 pruebas de pytest y 8 de `node --test` aprobadas. Sin DIgSILENT ni revisión en el navegador real: la
      prueba de la web es de renderizado estático; queda verla con el operador junto con T11.
      Ampliado el 2026-11-14 al asistente (rama `trabajo/asistente-plazos`; RF-18, RF-29, RF-31 a RF-35), sin tareas nuevas
      en el catálogo, cuyas huellas sellan las pruebas (069:RF-13, 070:RF-69). Antes, el catálogo solo tenía `pide` y su
      paso no mandaba el `plazo`: «haz el planeamiento de largo plazo de …» acababa en un PIDE que aplicaba obras, lo que
      prohíbe RF-35. Ahora `tareas.tipos_de_analisis_de` lee el tipo en la orden y el intérprete manda el corto y el largo
      plazo a su tarea aunque el modelo en uso entienda otra (consultar resultados o preguntar no cuenta); el largo plazo va
      a `POST /pide` con `plazo='largo_plazo'` e `implementar=False`; el PIDE sigue con el cuerpo de siempre; sin tipo, o con
      dos, el plan pregunta cuál. «Estudio de corto plazo con la carga X» es `evaluar_carga_nueva` con
      `orquestador.ETAPAS_CORTO_PLAZO` (carga, escalera de obras, estudios e informe de estudio, en ese orden, un clic, su
      propio punto de control; con un libro de cargas, `ETAPAS_CORTO_PLAZO_LIBRO`), que exige la calibración aplicada y el
      formulario del informe de estudio. La etapa de obras ya no recibe como CAPEX la carpeta de los libros de demanda: va el
      CAPEX que nombre la orden. Un ejemplo neutro de cada tipo en las plantillas del catálogo, al final de cada lista.
      Hecho cuando: `pytest -q tests/test_asistente_planeamiento.py` en verde (12 pruebas, sin DIgSILENT ni GPU).
      En la misma entrega, por la aclaración de 070:RF-51: los textos del plan ya no citan RF ni usan claves internas
      (`tareas.sin_citas`, `descripcion_para_operador`; las citas pasan a comentarios), con la prueba permanente
      `tests/test_asistente_textos_del_plan.py`, que arma el plan de cada tarea del catálogo, calibrado y sin calibrar.
- [x] T18 SICODI en libro de cálculo: `leer_sicodi` reconoce por su contenido el zip o el libro (.xlsx, .xlsm, .xls,
      .xlsb, con el lector común `demanda_medida.abrir_libro`), lee los costos de inversión en la misma TablaCostos y
      reconoce cada hoja; las claves con dos costos se separan por la subfamilia declarada o, sin ella, por la que
      deduce el tipo del elemento con `SUBFAMILIA_POR_TIPO`, anotada. (RF-39, RF-40, RF-41)
      Hecho cuando: `pytest -q -rfs tests/test_costos_sicodi_libro.py tests/test_estudio_y_costos.py
      tests/test_modulos_transmision.py tests/test_trazabilidad_specs.py` en verde, con `CSG_SICODI` en el libro real
      (`test_sicodi_real_en_libro` no omitida) y ninguna prueba omitida: .xls y .xlsb leen las muestras sintéticas de
      `tests/fixtures/sicodi/`, sin metadatos (`test_las_muestras_no_llevan_metadatos`).

Nota de corrección P17 (2026-11-08), sin cerrar criterios originales: se corrigieron
los Important I1/I2/I3 y los Minor M1/M2 de la revisión independiente de RF-23 a
RF-28. Guardias de destino/activación antes de escribir o Save; inventario y servicio
P/Q/fases conservados tras obras; cobertura finita por elemento; custodia preparada
y publicada como conjunto; cancelación antes de cada flujo/obra. Las regresiones
están en `tests/test_pide_integridad.py` y conservan las negativas y positivas anuales
existentes. Evidencia externa: `correccion_revision_p17_20261108/HANDOFF.md`, con
revisión exacta y resultados enfocados. T14/T13/T11/T9b siguen abiertas; esta nota no
otorga aprobación humana ni aceptación nativa, eléctrica o científica.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_costos_sicodi_libro.py tests/test_estudio_y_costos.py.
- [x] T19 Módulos de planeamiento en la web: las pestañas «Corto plazo», «PIDE» y «Largo plazo» son `CargasTab` con su
      `modulo` (el tipo fijo y solo las secciones que `pasosDelTipo` le da), con los ids de su pestaña; «Cargas en
      DIgSILENT» sigue entera; el PIDE deja de ser beta en `edicion.py`. Las entradas de libros pasan al selector común de
      la 109 (ESPACIO-EMPRESA) cuando esté. (RF-42)
      Hecho cuando: `frontend/test/modulosPlaneamiento.test.mjs` (la matriz de cobertura por pestaña) y `npm test` en verde,
      `npm run lint`, `npx tsc --noEmit -p .` y `npm run build` sin errores, y `.venv/Scripts/python.exe -m pytest -q
      tests/test_edicion_producto.py tests/test_gemelo_pide_front.py` en verde.
      Hecho en ecad83ea (LOTE-4, MODULOS-PLANEAMIENTO); pruebas: frontend/test/modulosPlaneamiento.test.mjs.
- [x] T20. «Cargas en DIgSILENT» sin el selector del tipo de análisis, que ya tiene su pestaña por tipo; el recuadro del
      tipo solo en las pestañas de módulo, el paso 5 con su año y «Planificar» sin tipo oculto del navegador (se retira
      `tipoGuardado`/`guardarTipo`); el selector de dónde se busca la máxima pasa a «Ámbito de la máxima»; F03 recorre las
      pestañas de módulo. (RF-43)
      Hecho cuando: `node --test test/modulosPlaneamiento.test.mjs` falla por aserción con el código de antes (la pestaña
      general ofrecía el selector y otro control se llamaba «Tipo de análisis») y pasa después, con
      `pytest tests/test_cargas_tres_pasos_front.py -k 072_rf43` en verde; `npm test`, `tsc`, el build,
      todos los `tests/*_front.py` y el e2e F03 en verde.
      Hecho en la fila WEB-TIPO-UNICO (f7, 18-11), por la captura del usuario; evidencias en D:/csg/PM_IMPL/WEB_TIPO_UNICO.
- [x] T21. El título del recuadro fijo cae en la etiqueta de su pestaña (`ETIQUETA_DEL_MODULO`, la misma de App.tsx)
      mientras llegan los tipos o si /api/planeamiento/tipos falla. (RF-44)
      Hecho cuando: `node --test --test-name-pattern="072:RF-44" test/tiposDeAnalisis.test.mjs` falla por aserción con
      el código de antes (salía «Tipo de análisis» al cargar) y pasa después, con `pytest tests/test_cargas_tres_pasos_front.py
      -k 072_rf44` en verde; `npm test`, `tsc`, el build, los `tests/*_front.py` y el e2e F03 en verde.
      Hecho en la fila TITULO-MODULO (f7, 18-11); evidencias en D:/csg/PM_IMPL/TITULO_MODULO.
- [x] T22. El proyecto y sus alimentadores del paso 1, del espacio: `pf_proyecto_elegido` y `pf_alimentadores_elegidos`
      en sus opciones (PUT /options, workspace.json atómico), `useProyectoDelEspacio` en las cuatro pestañas (una sola
      escritura al elegir) y «proyecto_digsilent» compartida en config/modulos/vinculos.json. (RF-45)
      Hecho cuando: `node --test --test-name-pattern="072:RF-45" test/modulosPlaneamiento.test.mjs` falla por aserción
      con el código de antes (cada pestaña pedía elegir el proyecto) y pasa después; `pytest tests/test_web_api.py -k
      072_rf45`, `tests/test_fuentes_empresa.py`, `npm test`, `tsc`, el build, los `tests/*_front.py` y la e2e
      Cargas → PIDE en verde.
      Hecho en la fila VINCULO-PROYECTO (f7, 18-11); evidencias en D:/csg/PM_IMPL/VINCULO_PROYECTO.
- [x] T23. Los costos de la escalera y del PIDE en el orden CAPEX real → SICODI vigente de Osinergmin → perfil →
      deducido o de referencia, por confirmar, con su origen. (RF-46)
      Hecho cuando: rojo por aserción (sin costo de Osinergmin, la alternativa sin libro salía de la referencia) y verde
      con `tests/test_escalera_costos_osinergmin.py` (072:RF-46), con un SICODI sintético de `tests/fixtures/sicodi/`,
      y `tests/test_escalera_optima.py`, `tests/test_obras_integrales.py`, `tests/test_procedencia_capex_web.py`,
      `tests/test_estudio_y_costos.py` y `tests/test_entrega_universal.py` sin cambios en verde.
      Hecho el 2026-11-18: `escalera_optima.costos_osinergmin` y el argumento `oficiales` de `costos_de_alternativas`;
      `pit.armado.tablas_declaradas` como lector único de fuentes de costo (el PIT sigue con `tablas_de_costos`);
      `escalera.costos_osinergmin` en el esquema y la guía del perfil.
- [x] T24. El ranking del PIDE con la norma y su estado legal del registro normativo: `pide_economia.traza_normativa_pide`
      y `criterios_con_su_norma`, el argumento `registro` de `propuesta_pide` (lo carga la web desde `config/normativa`,
      como el PIT), la hoja «Base normativa» de `pide.escribir_formatos` y el párrafo del módulo de priorización. (RF-47)
      Hecho cuando: rojo por aserción y verde con su prueba, `tests/test_pide_registro_normativo.py` (072:RF-47), con
      registros sintéticos `prepublicada`, `vigente_comprobada` y `no_verificada` y el registro real con la RM 428-2017
      prepublicada; y `tests/test_formatos_pide.py`, `tests/test_pide.py`, `tests/test_pide_web.py`,
      `tests/test_informes_planeamiento.py`, `tests/test_procedencia_capex_web.py`, `tests/test_valle.py`,
      `tests/test_capas.py` y `tests/test_inventario.py` sin cambios en verde.
      Hecho el 2026-11-19 (d8, fila MEJ1): rojo por aserción sobre 908f0fa9 (las 14 pruebas nuevas, 14 F por
      AssertionError, D:/csg/PM_IMPL/MEJ1/rojo.log) y verde en el hueco de MEJ1 (D:/csg/PM_IMPL/MEJ1/estado.txt:
      fase 1, verde_nuevas y seleccion_gpu).
- [x] T25. Los tres huecos de código que halló la revisión de T9b con origen «maestro» (2026-11-20): el origen de cada
      decisión en `tools/corpus_redaccion_pide.py --origen` y la aplicación de un `decisiones.json` con su origen, su
      revisor, su fecha y su huella, entero o nada (RF-48); `corpus_redaccion.sin_cifras` con el catálogo de nombres
      del espacio y los patrones genéricos de SET, central, sede y razón social (RF-49); y el puente
      `corpus_redaccion.sellar_corpus_redaccion` (`--sellar`) al corpus sellado de `sellar_particiones`, con
      `auditar_corpus_redaccion` en el preflight de `tools/asistente_qlora.py` (RF-50), con lo aprobado de origen
      humano o maestro, cada uno marcado (RF-48); y `asistente_qlora.py entrenar` con el lector y el prompt que elige el
      tipo del manifiesto, `llm_destilacion.ejemplos_de_entrenamiento` y `codificar_ejemplos` (RF-51).
      (RF-48, RF-49, RF-50, RF-51)
      Hecho cuando: rojo por aserción y verde con `tests/test_corpus_redaccion.py` (072:RF-48 a RF-50) y
      `tests/test_asistente_qlora.py` (072:RF-50, RF-51), con nombres ficticios y sin GPU; y
      `tests/test_trazabilidad_specs.py`, `tests/test_inventario.py`, `tests/test_capas.py`,
      `tests/test_matriz_operaciones.py`, `tests/test_asistente_corpus_ampliado.py`, `tests/test_llm_corpus_referencias.py`
      y `tests/test_reubicacion_corpus_llm.py` sin cambios en verde. No cierra T9b: le faltan registrar las decisiones del
      maestro, el catálogo de sedes e instalaciones del espacio y el ajuste en GPU.
      Hecho el 2026-11-20 (d8, fila MEJ567): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ567/rojo_*.log) y verde
      en el hueco (D:/csg/PM_IMPL/MEJ567/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T26. Las puertas del modelo de redacción del PIDE (T9b, 2026-11-21): `tools/asistente_qlora.py evaluar` examina el
      candidato en las particiones selladas de selección y prueba de su corpus; la pérdida por token frente a la base NF4
      con los mismos tokens (`llm_destilacion.medir_redaccion`, RF-53), las salidas sin nombres del catálogo del sellado
      ni códigos o cifras que no trae la entrada (`corpus_redaccion.revisar_salida`, `catalogo_sellado`,
      `contradicciones.cifras_sin_respaldo`, RF-54), con el adaptador o con el modelo de Ollama (`ClienteOllama.redactar`,
      RF-55), la prueba sellada del intérprete enlazada y no repetida (`puerta_interprete`, RF-56) y la decisión con su
      informe, sin promover (`decidir_redaccion`, RF-57). (RF-53, RF-54, RF-55, RF-56, RF-57)
      Hecho cuando: rojo por aserción y verde con `tests/test_evaluacion_redaccion.py` (072:RF-53 a RF-57), sin GPU y con
      nombres ficticios, y `tests/test_asistente_qlora.py`, `tests/test_corpus_redaccion.py`,
      `tests/test_asistente_ollama.py`, `tests/test_revision_contradicciones.py` y
      `tests/test_revision_contradicciones_fundadas.py` sin cambios en verde. No cierra T9b: le
      falta la corrida en la cola de GPU contra el candidato real.
      Hecho el 2026-11-21 (d8, fila MEJ31): rojo y verde en D:/csg/PM_IMPL/MEJ31_REDACCION (rojo.log, verde.log).
- [x] T27. Lo que corrige el rechazo del primer modelo de redacción (2026-11-22, MEJ31b): el examen real del 2026-11-21
      (`GPU_BLOQUE/072_T9b_eval`) rechazó `csg-alumno:t9b-redaccion-v1`: la pérdida por token bajó de 4,10 a 2,43 en prueba
      y de 4,04 a 1,76 en selección, pero un caso de prueba puso cifras y encadenó la misma frase. El prompt sellado
      exige los marcadores (`SISTEMA_REDACCION`, con el anterior aún legible, RF-58); la decodificación penaliza repetir
      en `ClienteOllama.redactar`, en `medir_redaccion` y en el Modelfile (`llm_runtime.texto_modelfile`,
      `llm_destilar.py publicar --redaccion`, RF-59); `revisar_salida` rechaza la frase encadenada (`frase_repetida`,
      RF-60); el sellado deja fuera los textos que, anonimizados, encadenan la misma frase (RF-61), y un sellado que
      crece conserva las particiones del anterior y lo declara (`--anterior`, RF-62). (RF-58, RF-59, RF-60, RF-61, RF-62)
      Hecho cuando: rojo por aserción y verde con `tests/test_redaccion_sin_repeticiones.py` (072:RF-58 a RF-62), sin
      GPU y con nombres ficticios, y `tests/test_evaluacion_redaccion.py`, `tests/test_corpus_redaccion.py`,
      `tests/test_asistente_qlora.py`, `tests/test_asistente_ollama.py` y `tests/test_llm_runtime.py` sin cambios en verde.
      Medida (CPU, sin tocar el registro real): de las 1 901 decisiones «corregir C4» del maestro (nombres sin ocultar),
      1 255 pasan sus demás reglas una vez ocultos los nombres (RF-49); con ellas el sellado nuevo tiene 1 513 ejemplos
      (1 279 de entrenamiento frente a 661, y 84, 75 y 75 apartados), 51 textos encadenados fuera y 9 documentos con su
      partición anterior. No cierra T9b: faltan la nueva revisión del maestro registrada, el sellado nuevo, el ajuste, la
      publicación y el examen en la cola de GPU (órdenes en el HANDOFF de MEJ31b).
      Hecho el 2026-11-22 (d8, fila MEJ31b): rojo y verde en D:/csg/PM_IMPL/MEJ31b_REDACCION (rojo.log, verde.log).
- [x] T28. Lo que halló la ratificación independiente de la revisión C4 (2026-11-22, MEJ31c): el revisor ratificó 922 de las
      1 255 decisiones y rechazó 333 (88 con un código oculto a medias, 34 con un nombre que el catálogo no cubre, 34
      repetidas…). Los códigos con guion o subrayado se ocultan enteros (RF-63), el catálogo cubre plural, errata,
      codificación rota y lugares y recoge los nombres que el corpus señala (RF-64), el sellado quita el encabezado de la
      página (`sin_encabezado`, RF-65), `revisar_salida` rechaza el prefijo de sede y el nombre residual (RF-66) y el
      sellado anterior se comprueba por sus huellas (RF-67); y, por decisión del coordinador, el sellado nuevo va sin
      `--anterior` y parte en tramos seguidos los documentos que pasan de la décima parte (`tramos_de_documentos`,
      RF-68). (RF-63, RF-64, RF-65, RF-66, RF-67, RF-68)
      Hecho cuando: rojo por aserción y verde con `tests/test_anonimizado_redaccion.py` (072:RF-63 a RF-68), sin GPU y con
      nombres inventados, y `tests/test_corpus_redaccion.py`,
      `tests/test_evaluacion_redaccion.py` y `tests/test_redaccion_sin_repeticiones.py` sin cambios en verde.
      Medida (CPU, sobre una copia del corpus y de su registro): 18 de las 704 respuestas ya selladas dejaban el prefijo
      a la vista; con solo las 922 ratificadas el sellado nuevo tiene 1 295 ejemplos de 20 documentos; con las
      particiones del anterior quedaban 1 227 de entrenamiento y 23, 23 y 22 apartados (dos informes traen 1 227), y por
      tramos (114 grupos) quedan 908 de entrenamiento y 129 en selección, calibración y prueba. No cierra T9b: faltan registrar las 922, el sellado nuevo,
      el ajuste, la publicación y el examen en la cola de GPU (órdenes en el HANDOFF de MEJ31c).
      Hecho el 2026-11-22 (d8, fila MEJ31c): rojo y verde en D:/csg/PM_IMPL/MEJ31c_REDACCION (rojo.log, verde.log).
- [x] T29. El corpus de redacción sellado sin rutas del equipo (2026-11-28): cada ejemplo y el manifiesto dan la
      procedencia por su nombre de fichero, su `sha256` y sus `bytes`, las particiones por su nombre, y la ruta local de
      los fragmentos queda en `.procedencia_local.json`, con la que se comprueba la custodia; los sellados anteriores se
      siguen leyendo. (RF-69, RF-70, RF-71, RF-72)
      Hecho cuando: rojo por aserción y verde con `tests/test_corpus_redaccion.py` (072:RF-69 a RF-72), sin GPU y con
      nombres inventados, y `tests/test_asistente_qlora.py`, `tests/test_evaluacion_redaccion.py`,
      `tests/test_redaccion_sin_repeticiones.py` y `tests/test_anonimizado_redaccion.py` sin cambios en verde; y el
      corpus real vuelto a sellar con `tools/corpus_redaccion_pide.py --sellar` sin ninguna ruta del equipo.
      Hecho el 2026-11-28 (agente sellado-sin-rutas, entregado por parche a d8): rojo por aserción en
      D:/csg/PM_IMPL/sellado_sin_rutas/rojo.log y rojo2.log; verde en verde2.log y, renumerado, verde3_renumerado.log.
- [x] T30. El catálogo de nombres del espacio, construido desde sus datos (2026-11-28): `construir_catalogo` y
      `tools/corpus_redaccion_pide.py --construir-catalogo SALIDA` juntan la empresa del perfil, el vocabulario del
      asistente, los clientes de los libros y la lista de lugares, con su resumen sin nombres. (RF-73, RF-74, RF-75, RF-76)
      Hecho cuando: rojo por aserción y verde con `tests/test_corpus_redaccion.py` (072:RF-73 a RF-76), con nombres
      inventados; y el catálogo real construido fuera del repositorio no oculta menos que el sellado vigente (cada
      ejemplo con al menos los mismos marcadores).
      Hecho el 2026-11-28: rojo y verde como la T29; el catálogo real, construido fuera del repositorio, oculta todo
      lo del sellado vigente y 30 nombres más (D:/csg/PM_IMPL/sellado_sin_rutas/ensayo_catalogo/comparacion.json:
      menos 0, comunes 1 295, más 30).
- [x] T31. Lectura de la cartera de obras de un PIDE por su contenido, con su familia y su total de control. (RF-77,
      RF-78, RF-79, RF-80)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_antecedentes.py -k cartera`, con libros
      inventados en las dos formas reales (una hoja de inversiones con código y componentes, y una por sede con el año en
      dos cifras).
- [x] T32. Las obras del PIDE aprobado vigente, vinculantes en la propuesta del PIDE y en la web. (RF-81, RF-82, RF-83,
      RF-84)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_antecedentes.py -k vinculantes` y
      `tests/test_pide.py` sin cambios en verde.
- [x] T33. Reproducción de un PIDE aprobado: cada obra igual, en otro año, otra, solo en el PIDE o solo en el
      conversor, con su causa. (RF-85, RF-86)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_antecedentes.py -k reproduccion`, y la lectura
      real de la cartera del PIDE aprobado de la empresa de referencia con su total de control (`CSG_ANTECEDENTES`).
- [ ] T34 [DIgSILENT]. Reproducción real: el PIDE de la empresa de referencia propuesto por el conversor con las
      entradas de su PIDE 2026 y comparado con su cartera, cada diferencia con su causa. (RF-85, RF-86)
      Hecho cuando: `tools/antecedentes.py --reproducir` sobre la propuesta de esa corrida no deja ninguna obra
      «sin causa» sin explicar en su informe.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente de
      `tools/antecedentes.py --reproducir` sobre una propuesta del conversor. Falta.
      Relectura (09-12): la única reproducción es la del 03-12 sin propuesta (`reproduccion_sin_propuesta.json` y
      `episodios_y_reproduccion.log` de los antecedentes): 103 obras «solo_pide», 0 iguales y 36 sin causa. En los
      registros de la web no hay ningún PIDE de la empresa de referencia propuesto por el conversor.
      Falta (09-12): el PIDE propuesto por la web con las entradas de su PIDE 2026 y `--reproducir` sobre esa propuesta,
      sin ninguna obra «sin causa».
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): la única reproducción sigue siendo la del
      03-12 sin propuesta; ningún PIDE propuesto por la web. No se cierra.
- [x] T35. El puntero del modelo de redacción aprobado y publicado, y la redacción con él o con el del asistente.
      (RF-87, RF-88)
      Hecho cuando: `pytest -q tests/test_llm_runtime.py -k "072_rf87 or 072_rf88"` en verde con un Ollama falso, con su
      rojo por aserción.
      Hecho el 2026-12-06: rojo por aserción en <repositorio>/datos/registros/puertas/puertas_0512/vinculos/rojo.log y verde en
      <repositorio>/datos/registros/puertas/puertas_0512/vinculos/verde.log, con las pruebas de sus ficheros enteros en verde_ficheros.log.
- [x] T36. El corpus de conocimiento para la H100: la biblioteca entera, los estudios elaborados con seudónimos, la
      limpieza contada, el tokenizado de la base, las particiones sin fuga, el examen local, el informe de calidad como
      puerta, el índice local con los estudios y la familia `asistente_conocimiento`. (RF-89 a RF-101)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_corpus_conocimiento.py` con datos sintéticos,
      y `tests/test_entrenamiento_remoto.py` y `tests/test_cuaderno_colab_coherencia.py` en verde.
- [ ] T37 [Colab]. El asistente de conocimiento entrenado en la H100 con el corpus de los espacios reales y aprobado en
      su puerta local. (RF-97, RF-101)
      Hecho cuando: `tools/corpus_conocimiento.py construir` sale con las siete fuentes de los espacios reales, el
      paquete se entrena en Colab y `tools/corpus_conocimiento.py examinar` da el 80 % de citas correctas.
- [x] T38. Los antecedentes de la 116 como forma (obras, CAPEX, informes, SICODI y VNR, con `uso: forma` y sus nombres
      con seudónimo), el PIT aprobado y los módulos desde la biblioteca, y los fragmentos normativos en el índice del
      corpus ampliado (077:RF-78). (RF-102, RF-103)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_corpus_conocimiento.py` con datos sintéticos, y
      `tools/corpus_conocimiento.py construir --antecedentes` sobre la configuración real cuenta cada fuente.

Procedimiento de la norma desde la biblioteca normativa (orden del usuario del 2026-12-06). Las T35 a T38 son de la
tarjeta de la escalera, que se integra aparte.

- [x] T39. La norma del PIDE registrada en la biblioteca (`config/normativa/pide_norma_criterios_2017.json`) y sus pasos
      leídos por `aplicacion/procedimiento_pide.py`. (RF-104)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 104`, y
      `tests/test_biblioteca_normativa.py` y `tests/test_registro_normativo.py` sin cambios en verde.
- [x] T40. Los años del estudio desde la biblioteca, cada uno con su cita. (RF-105)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 105`.
- [x] T41. Los tipos de análisis y la metodología del estudio con la norma de la biblioteca; la prepublicada, no
      vigente. (RF-106)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 106`, y
      `tests/test_tipos_de_analisis.py` sin cambios en verde.
- [x] T42. El año de presentación siguiente al PIDE aprobado vigente, en el procedimiento y en «Planificar». (RF-107)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 107`, y la
      prueba de RF-36 de `tests/test_tipos_de_analisis.py` sin cambios en verde.
- [x] T43. Las entradas de cada paso con lo que tiene el espacio. (RF-108)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 108`.
- [x] T44. La ruta `GET /api/workspaces/{wid}/pide/procedimiento`. (RF-109)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 109`.
- [x] T45. Las citas del PIDE y del largo plazo en `config/modulos/vinculos.json`, a la norma registrada. (RF-110)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 110`, y
      `tests/test_contratos_modulos.py` sin cambios en verde.
- [x] T46. Las citas literales y la huella contra la copia oficial. (RF-111)
      Hecho cuando: rojo por aserción y verde con `CSG_FUENTES_NORMATIVAS` y
      `pytest -q tests/test_pide_procedimiento_norma.py -k 111`.
- [x] T47. La metodología del PIDE para el corpus de conocimiento del asistente. (RF-112)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_pide_procedimiento_norma.py -k 112`. Su uso en
      `ejemplos_normativos` de `corpus_conocimiento.py` (familia `asistente_conocimiento`) va con la integración de la
      tarjeta que lo trae.
- [x] T48. El procedimiento de la norma en las pestañas «PIDE» y «Largo plazo», con el CAPEX y el año que se usan.
      (RF-113)
      Hecho cuando: rojo por aserción y verde con `node --test test/procedimientoPide.test.mjs` (072:RF-113), y
      `npm test`, `npx tsc --noEmit -p .`, `npm run lint` y `npm run build` en verde.
- [x] T49. Los rubros del art. 5.4 en cada proyecto y en el resumen de la propuesta, con los vacíos y su motivo. (RF-114)
      Hecho cuando: `pytest -q tests/test_pide_economia.py -k rf114` en verde con su rojo.
      Cerrada el 2026-12-08: cae con el código de 58ebc37e y pasa después (`rojo_cobertura_0812.log`, fuera de git, en
      los registros de puertas del 06-12). La prueba quedó en `test_pide_economia.py`, junto a `resumen_por_rubro`.
- [x] T50. La nueva demanda marcada y primero en la priorización; la demanda existente del VAD, aparte. (RF-115)
      Hecho cuando: `pytest -q tests/test_pide_economia.py -k rf115` en verde con su rojo.
      Cerrada el 2026-12-08: el mismo registro de rojo; en verde con `priorizar` y `Candidata.nueva_demanda`.
- [x] T51. Alternativas de seguridad de suministro desde el diagnóstico en contingencia, con la ENS evitada. (RF-116)
      Hecho cuando: `pytest -q tests/test_pide.py -k rf116` en verde con su rojo. La corrida real pasa a la T51b
      (2026-12-09). EVIDENCIA_T51
      El código y las pruebas, el 2026-12-08 (`pide_rubros.alternativas_de_suministro` y `pide_economia._otros_rubros`):
      tres pruebas caen por aserción sin el código y pasan con él. Falta que `pide_ejecutar` pase a la propuesta la
      confiabilidad de la 012 y las contingencias del diagnóstico, y la corrida real en DIgSILENT.
      Avance del 2026-12-08 (RF-158, RF-159): `pide_ejecutar` pasa a `propuesta_pide` la confiabilidad del último
      estudio de la 012 con su optimización de reconectadores y las contingencias (`_suministro_para_el_pide`), y el
      diagnóstico dice las interrupciones por causa con su mejora; `pytest -q tests/test_pide_norma_entregables.py -k
      "rf158 or rf159"` cae por aserción sin el código y pasa con él. Las filas 12.4.b, 12.4.e, 9.3.b y 8.4.h, a
      «cubierto». Queda abierta por la corrida real en DIgSILENT (la hace el integrador) y por la confiabilidad con la
      obra de las alternativas que cambian la topología (filas 5.3.1 y 13.2).
      Avance del 2026-12-08 (cob3, RF-160 a RF-164, RF-169, RF-170): `tools/pide_pf.py` corre en cada año del estudio
      el N-1, la confiabilidad y las fallas de la 049, y mide cada alternativa con su obra sola; la evaluación técnica
      usa esa medida y la web lo pide y lo lleva a la propuesta. `pytest -q tests/test_pide_estudios_por_anio.py` cae
      por aserción sin el código y pasa con él (dobles del arnés sobre `fake_pf`). Filas 5.3.1 y 13.2, a «cubierto».
- [ ] T51b. [DIgSILENT] Las alternativas de seguridad de suministro de la T51 en una corrida real por `tools/pide_pf.py`:
      el N-1 de cada año y cada alternativa medida con su obra sola, con la ENS evitada. (RF-116)
      Hecho cuando: el informe de la corrida trae las alternativas de suministro con su ENS evitada medida en DIgSILENT.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente de `tools/pide_pf.py`
      con las alternativas de suministro: las órdenes de `pide_pf.py` de las corridas de Pisco del 07-12 son de la
      escalera, sin ENS evitada. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún informe de `pide_pf.py` con la ENS
      evitada; las órdenes de `pide_pf.py` de Pisco del 07-12 son los casos por año de la 030 (trabajo 4779cafae15c: 1
      orden, 44 s). No se cierra.
- [x] T52. El costo de la calidad del servicio en la evaluación económica, separado en el costo anual. (RF-117)
      Hecho cuando: `pytest -q tests/test_pide_economia.py -k rf117` en verde con su rojo.
      Cerrada el 2026-12-08: `costo_calidad`, `costo_anual(cc=…)` con `partes` y `calidad`, y `evaluar(cc_anual=…)`;
      las dos pruebas caen por aserción sin el código y pasan con él. El costo de pérdidas por obra sigue en la T58.
- [x] T53. Remodelación y seguridad eléctrica por vida útil y estado, sin inventar el dato que falta. (RF-118)
      Hecho cuando: `pytest -q tests/test_pide.py -k rf118` en verde con su rojo.
      Cerrada el 2026-12-08: `pide_rubros.alternativas_de_remodelacion` y su paso por `propuesta_pide(instalaciones=…)`;
      las dos pruebas caen por aserción sin el código y pasan con él. Leer la antigüedad y el estado de la fuente queda
      en la T57.
- [x] T54. Los proyectos de ahorro, innovación y eficiencia que propone la empresa, evaluados y en los formatos. (RF-119)
      Hecho cuando: `pytest -q tests/test_pide.py -k rf119` en verde con su rojo.
      Cerrada el 2026-12-08: `pide_rubros.propuestas_de_la_empresa`, la VAN de su beneficio en la priorización y en el
      F09, y la web los toma de `planificacion.propuestas_empresa` del perfil; las pruebas de `test_pide.py` y
      `test_procedencia_capex_web.py -k rf119` caen por aserción sin el código y pasan con él.

## Toda la norma, unidad por unidad (2026-12-08)

- [x] T55. El registro completo de la Norma del PIDE (`tools/registro_norma_completa.py --norma pide`), la matriz
      `config/cobertura_normativa/pide.json` y su comprobación (`tools/cobertura_normativa.py`). (RF-120, RF-121)
      Hecho cuando: `pytest -q tests/test_cobertura_normativa.py` en verde con su rojo (una unidad sin fila, una copia
      cambiada, un RF sin prueba y una tarea cerrada con la fila en «falta» lo hacen caer).
      Cerrada el 2026-12-08: 23 pruebas en verde con `CSG_FUENTES_NORMATIVAS`; los ocho casos sintéticos hacen caer la
      comprobación. La matriz, revisada unidad por unidad: 193 unidades, 23 cubiertas, 123 parciales, 36 que faltan
      (T51 a T54 y T56 a T59) y 11 informativas.
- [x] T56. Análisis del mercado eléctrico completo (art. 7, F01, F02): información comercial de 10 años por suministro,
      circuito BT y SED; sectores de consumo, mercado libre y regulado, MT y BT; grandes consumidores aparte; proyección
      de pérdidas; proyectos de electrificación como entrada; demanda del alumbrado público por SED (FC 0,5, coincidencia
      1,0); zonificación por cuadrículas desde el punto de cada suministro, escalada a la máxima del sistema, con sus
      rótulos y en WGS84; mapas de densidad de los años 00, 04, 08, 12, 16 y 20 en MT y BT, en A3 y a escala. (RF-120)
      Hecho cuando: las filas del art. 7 y de los Formatos N° 01 y 02 pasan a «cubierto» en la matriz.
      Avance (2026-12-08): `aplicacion/pide_mercado.py` con RF-122 a RF-130; cubiertas 5.2, 6.2.a, 7.1 a 7.5, 7.8 a
      7.14 y F01. Queda F02 parcial: postes, redes BT, lámparas y SED de terceros solo los trae la fuente VNR-GIS.
      Cerrada (2026-12-08): F02 cubierta con la 072:RF-182 (postes, redes BT, alumbrado y SED de terceros desde el
      expediente VNR-GIS del espacio; con otra fuente quedan vacíos con su motivo). Todas sus filas, «cubierto».
- [x] T57. Diagnóstico completo de los sistemas existentes (art. 8, F03 a F06): características (neutro, topología,
      tecnología) y estado (antigüedad, conservación) por sistema; simulación en máxima y en contingencia; perfiles de P
      y Q a lo largo de cada alimentador; pérdidas técnicas y no técnicas de energía y potencia por nivel; enlaces dentro
      y entre SET con su protección; coordinación de protecciones de la 049 en el diagnóstico; programa de remodelación;
      interrupciones por causa con sus mejoras; N y D calculados; tensión en la red BT. (RF-120)
      Hecho cuando: las filas del art. 8 y de los Formatos N° 03 a 06 pasan a «cubierto».
      Avance (2026-12-08): `aplicacion/pide_diagnostico.py` con RF-131 a RF-139 y el libro del Anexo en la web del PIDE;
      cubiertas 8.4.d, 8.4.e, 8.4.f, 8.4.i, 8.5, F03 y F06. Quedan parciales 6.2.b, 8.1 y 8.4 (la contingencia en
      DIgSILENT por `tools/pide_pf.py`), 8.2 (equipos de VNR-GIS), 8.3, 8.4.g, 9.3.c y 12.4.c (antigüedad, estado y
      elemento fallado desde la fuente), 8.4.a, 8.4.b y F04 (P y Q por tramo y SED exportados de DIgSILENT, red BT) y
      8.4.c y F05 (pérdidas técnicas BT con red BT).
      Cerrada (2026-12-08, RF-180 a RF-185): el N-1 del año 00 con el módulo de contingencias de DIgSILENT por
      `tools/pide_pf.py` y la cola de la web (RF-180); P y Q por tramo con su distancia a la cabecera, por SED y las
      pérdidas de los transformadores (RF-181); la Tabla N° 3, el neutro y la estandarización desde el expediente
      VNR-GIS (RF-182); la antigüedad mínima deducida de la fijación del VNR, LCE art. 77 (RF-183); las fallas por
      alimentador y clase del histórico de interrupciones a la remodelación (RF-184); la caída al extremo y las pérdidas
      técnicas SP, AP y SED de la red BT con la carga repartida (RF-185). Las 14 filas, «cubierto»; las pruebas de
      `tests/test_pide_diagnostico_existente.py` caen por aserción sin el código y pasan con él. Falta la corrida real
      en DIgSILENT del N-1 (la hace el integrador).
- [x] T58. Formulación, evaluación y priorización completas (arts. 5, 9, 11 a 15; F07 a F13): metrado de cada obra (km
      MT y BT, kVA de SED, usuarios); costo de pérdidas por alternativa; costo por usuario y por km; desglose del art.
      14.2 (LP, RP, reforzamiento, EPyS, SED, SP, AP, equipos AP, conexiones) y su total como suma; costo de inversión
      por armados y COyM por actividades; tasa del art. 79 de la LCE; la confiabilidad de cada alternativa; la
      coherencia con la empresa modelo; concesión y ZRT, sector típico y SER; priorización con los criterios del art.
      15.3 y el tope de recursos; cada formato con la cabecera Empresa, Sistema y Sector y las columnas del Anexo. (RF-120)
      Hecho cuando: las filas de esos artículos y de los Formatos N° 07 a 13 pasan a «cubierto».
      Avance del 2026-12-08 (RF-140 a RF-152): `aplicacion/pide_alternativas.py` y su paso por `propuesta_pide`; las
      pruebas de `tests/test_pide_norma_entregables.py` caen por aserción sin el código y pasan con él. De sus 55 filas,
      53 a «cubierto». Quedan en «parcial» 12.4.a (habilitaciones urbanas y usuarios no atendidos: solicitudes y padrón
      de la empresa) y 14.1.a (costeo por armados: metrado por armado de cada obra y precios del SICODI de la empresa).
      Cerrada el 2026-12-08 (cob3, RF-167, RF-168, RF-170): las habilitaciones urbanas salen de las altas de la red
      cargada (`aplicacion/pide_datos_empresa.py`, deducidas y marcadas) y entran al rubro de ampliación; cada
      alternativa se costea por armados con el Anexo 2 de la Guía del VNR y el SICODI del espacio
      (`adaptadores/pide_costeo.py`). `pytest -q tests/test_pide_estudios_por_anio.py -k "rf167 or rf168 or rf170"` cae
      por aserción sin el código y pasa con él; 12.4.a y 14.1.a, a «cubierto»: las 55 filas cubiertas.
- [x] T59. Entregables del estudio y del PIDE (arts. 10, 16, 17, 19, 20; F14, F15): resumen ejecutivo e informe único
      con la estructura de viñetas de la norma (objetivo, antecedentes con el PIDE aprobado, criterios numéricos,
      descripción de la propuesta con el resumen por rubro); fichas técnica y económica por proyecto; plano A3
      georreferenciado con el unifilar de cada proyecto; cronograma Gantt; sustento por armados y por actividades; PDF
      con los anexos integrados, foliado y con sello y firma; comprobación de expediente completo; el plazo del
      cronograma de Osinergmin. (RF-120)
      Hecho cuando: las filas de esos artículos y de los Formatos N° 14 y 15 pasan a «cubierto».
      Avance del 2026-12-08 (RF-153 a RF-157): `aplicacion/pide_anexo.py` (formatos con la forma del Anexo) y
      `adaptadores/expediente_pide.py` (resumen, informe con todos los epígrafes, foliado y firma, planos A3, Gantt,
      sustento con su índice, PDF integrado, lista de chequeo y plazo), llamados desde `pide_ejecutar`; las pruebas de
      `tests/test_pide_norma_entregables.py` caen por aserción sin el código y pasan con él. De sus 60 filas, 51 a
      «cubierto». Quedan en «parcial» 10.b.04,
      10.c.02 (datos comerciales de la empresa), 10.b.09 (estado y antigüedad), 10.b.08, 10.b.10, 10.c.04 y 17.c.03
      (contingencia, protección y resultados por alternativa: corridas de DIgSILENT del integrador), 10.c.01 (los
      Formatos N° 01 a 06 son de sus filas) y 17.c.04 (costeo por armados).
      Cerrada el 2026-12-08 (cob3, RF-160 a RF-171): el mercado y el estado de las instalaciones desde la red cargada,
      la contingencia y la protección de cada año en DIgSILENT, los resultados por barra de cada alternativa con su
      obra sola, el costeo por armados y el Formato N° 01 con la forma del Anexo, con el libro de la Tabla N° 3 junto al
      de los formatos (antes los dos se llamaban igual y uno pisaba al otro). `pytest -q
      tests/test_pide_estudios_por_anio.py` cae por aserción sin el código y pasa con él; las 60 filas, a «cubierto».
      La corrida real en DIgSILENT queda en la T51 (la hace el integrador).
- [x] T60 USO-DE-CONOCIMIENTO-Y-REDACCION (09-12). Las preguntas de metodología y normativa se redactan con el modelo de
      conocimiento en uso y los párrafos del expediente con el de redacción, sin tocar sus cifras. (RF-186 a RF-188)
      Hecho cuando: `pytest -q tests/test_lenguaje_en_uso.py` en verde, con dobles de Ollama.
- [x] T61 CORPUS-DE-CONOCIMIENTO-DESDE-LA-WEB (21-12). El error del guion llega a la web y el tokenizador base se lee
      de la caché compartida del usuario. (RF-189, RF-190)
      Hecho cuando: `pytest -q tests/test_corpus_conocimiento.py -k "rf189 or rf190"` en verde, en rojo sin el cambio.
- [x] T62 CORPUS-SIN-NOMBRES-ROTULADOS-NI-PLAN-DE-EXAMEN (28-12). Los nombres que rotula la portada salen con seudónimo y lo
      del plan de examen se queda en prueba. (RF-191 a RF-194)
      Hecho cuando: `pytest -q tests/test_corpus_conocimiento.py -k "rf191 or rf192 or rf193 or rf194"` en verde, en rojo sin el cambio.
- [x] T63 ANTECEDENTES-SIN-VARIABLE (29-12). La configuración de antecedentes se encuentra sin variable de entorno. (RF-195)
      Hecho cuando: `pytest -q tests/test_corpus_conocimiento.py -k rf195` en verde, en rojo sin el cambio.
- [x] T64 INFORMES-DE-OTRA-RED-SIN-RASTRO (29-12). Ni lugares, ni códigos, ni coordenadas; las cifras y las obras, enteras. (RF-196 a RF-199)
      Hecho cuando: `pytest -q tests/test_corpus_conocimiento.py -k "rf196 or rf197 or rf198 or rf199"` en verde, en rojo sin el cambio.
