# Tareas — Spec 107

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

Los ficheros nuevos de `src/` y `tools/` entran en `CODIGO_FUENTE.md` y en `docs/architecture/subsistemas.json` en el
mismo cambio (spec 009 y 090). Ninguna tarea toca `src/convertersmartgrid/presentacion/web/services.py`, `pide_economia.py` ni el
adaptador VNR (integrador f9).

- [x] T1. Registro normativo común con la 108 (`registro_normativo.py`, su esquema y `config/normativa/`): contrato de
      una norma con sus reglas, estados `vigente_comprobada`, `modificada`, `prepublicada`, `no_verificada` y
      `derogada`, `regla(clave, fecha)` con su estado y si es obligatoria, e `instantanea()` con la huella. Si la 108 ya
      lo creó, solo se añade lo que le falte al PIT. Dos registros sintéticos. (RF-7, RF-8, RF-11)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_registro_normativo.py` en verde, con una
      regla `prepublicada` y otra `no_verificada` que salen como no obligatorias.
      Corrección (2026-11-15, f4/RN-VIG): `vigencia_hasta` es el último día de vigencia, INCLUIDO, como lo escriben
      todas las normas del registro; se comparaba como exclusiva y el último día de cada norma quedaba sin regla
      (p. ej., las horas punta del 2025-05-31). De un instante cuenta su fecha. Una norma cuyo fin no dice el texto
      lo marca en `vigencia_hasta_motivo` («fin deducido: …», con su cita): la RM 153-2021 (orden de 28).
      Corrección (2026-11-15, f4/RN-AMB): `regla(clave, fecha)` ya no oculta normas que se suman. Si varias normas
      vigentes a la vez traen la clave y la más reciente no modifica a las demás, directa ni encadenadamente
      (`modifica` / `modificada_por`), lanza `ReglaAmbigua`, que las nombra y remite a `reglas_vigentes(clave, fecha)`
      o a `regla_de_empresa`. El error por empresas de VAD-FE26 es el mismo caso, con su mensaje. `reglas_vigentes`
      da todas las vigentes, ordenadas por vigencia y sin las modificadas. Sin fecha, una norma que sucede a otra sin
      solaparse (las RM de horas punta) no es ambigua. El expediente junta la huella de cada norma de una clave que
      se suma. Pruebas en `tests/test_registro_normativo.py` y `tests/test_pit_registro.py` (107:RF-7, 107:RF-8).
      Avance (2026-11-15, f4/RN-IMP): una norma con recursos de reconsideración los lleva en `impugnada` (por
      recurrente: nombre literal, RUC si se conoce, empresa de la norma o tercero, conceptos con su cita y lo que
      `afecta`, fuente con su sha y estado), en el esquema y en `Norma`; `avisos_de_recurso(empresa, usados, fecha)`
      avisa SOLO de lo impugnado que se usa (una entrada `<clave>.<fila>` avisa en esa fila de la regla o en la regla
      entera, no en otra fila), y de un escrito de alcance no determinado con el aviso genérico. La norma sigue
      obligatoria: regla `lpag.recurso.no_suspende_ejecucion` del DS 006-2026-JUS, art. 216.1, vigente desde el
      2026-05-01 por el art. 109 de la Constitución (el decreto no trae cláusula propia), en
      `config/normativa/ds_006_2026_jus.json`. Pruebas en `tests/test_vad_recursos_185.py` (107:RF-8).
- [x] T2. Leer y transcribir en `config/normativa/` las normas del PIT ya localizadas: RCD 217-2013-OS/CD (articulado,
      COyM, tasa, vida útil y formatos que fije), RCD 112-2024-OS/CD y RCD 149-2024-OS/CD (con los anexos A y B del
      Informe Técnico 565-2024-GRT), cada una con URL, fecha de consulta, huella del PDF, estado jurídico comprobado y
      cita literal con página. Sin reglas supuestas: lo que no se lea queda sin regla. (RF-7, RF-9)
      Hecho cuando: el registro valida contra su esquema en `tests/test_registro_normativo.py`, cada regla tiene página y
      cita literal, y los cuadros oficiales del PIT tienen su definición transcrita o figuran como no transcritos.
      Corrección (2026-11-15, f4/RN-VIG2): vigencias comprobadas en el SPIJ (acceso libre; huella del texto de cada
      ficha). La 018-2018 pasa a `vigente_comprobada` desde el día siguiente a su publicación (Constitución, art. 109)
      y su N-1 de 30 MW ya obliga; la RM 496-2005 queda `modificada` por la RM 102-2010, que no toca la Tabla N° 01, y
      su error admisible por clase obliga con el mismo valor; la 242-2021 trae su fecha y sigue `no_verificada`; la
      177-2021 y la 147-2017 entran sin reglas, con sus transitorias agotadas (`rcd_217_2013_transitorias.json`).
- [x] T3. Leer y transcribir la RCD 199-2026-OS/CD cuando esté accesible (en G0 su enlace daba 404). Hasta entonces figura
      en el registro como `no_verificada` y sin reglas; al leerla se comprueba su existencia, su objeto, el área a la que
      modifica y su fecha de vigencia, y se actualizan `modifica` y `modificada_por` de la 149-2024. (RF-7, RF-8)
      Hecho cuando: la entrada de la 199-2026 tiene URL, huella, estado comprobado y sus reglas con cita literal, y
      `pytest -q tests/test_registro_normativo.py -k modificatoria` en verde con ella.
      Avance (2026-11-14, b3): leída en su edición oficial de El Peruano (14-11-2026, págs. 43-44, 2574534-1; el enlace
      del regulador sigue en 404) y transcrita en `config/normativa/rcd_199_2026.json`: modifica el PIT 2025-2029 en el
      Área de Demanda 9 y no fija vigencia propia. Los elementos modificados están en el IT 655-2026-GRT, sección 6.4,
      que da 404: quedan sin regla hasta leerlo, y la resolución complementaria que los consolide (art. 3) se registra
      al publicarse.
      Avance (2026-11-15, f4/RN-AMB): las RCD 186, 187, 188 y 189-2026-OS/CD (Áreas 1, 3, 12 y 13), leídas en sus
      ediciones del regulador y de El Peruano (19-10-2026), están transcritas en `config/normativa/rcd_186_189_2026.json`
      con sus elementos (sección 6.4 de los IT 599, 601, 597 y 595-2026-GRT). Ninguna tiene cláusula de vigencia:
      rigen desde el 20-10-2026 por el art. 109 de la Constitución, citado en cada nota. La 188-2026 desestima la
      solicitud del Área 12 y no modifica el plan. Las áreas modificadas se piden con `reglas_vigentes`: 1, 3, 9 y
      13. La 112-2024 y la 149-2024 las enlazan en `modificada_por`.
      Corrección (2026-11-15, f4/RN-AMB v2): la 199-2026 tampoco tiene cláusula de vigencia (arts. 1 a 4): rige desde
      el 15-11-2026 por el art. 109 de la Constitución, citado en su nota; ya no se deja sin `vigencia_desde`. Las
      notas que genera `tools/normativa/generar_reconsideraciones.py` citan la RCD 223-2023-OS/CD con su año, y la
      prueba de los actos comprueba que ningún texto del registro cita una RCD sin el año.
      Avance (2026-11-16, f7/PIT-ANON-ELEMENTOS, aprobada por c2): el IT 655-2026-GRT, ya legible (sha256 aec882cf…,
      código de verificación s6CFQ6sbGu), da la regla `pit.modificacion_2025_2029.elementos` del Área 9 (cuadros 6.4 a
      6.7: agregan 2, reprograman 18, eliminan 7, baja 1) y la `correccion_error_material` de su §6.5. Los titulares,
      las instalaciones y los nombres de las descripciones van por su huella en la 199 y en la 186-189; los nombres en
      claro, en la lista local (`CSG_NORMATIVA_ELEMENTOS`, fuera de git). `pit/elementos_modificacion.py` casa por
      huella con la red del usuario; `tests/test_pit_elementos_anonimos.py` es la comprobación permanente.
      Hecho en 016498fc (LOTE-1); pruebas: tests/test_pit_elementos_anonimos.py tests/test_registro_normativo.py -k modificatoria.
      En el flujo (2026-12-09): el expediente de la web deja `elementos_modificacion.json` con
      `elementos_de_las_modificaciones` casado por huella con las SET y los titulares del área; sin lista local, un
      aviso que nombra `CSG_NORMATIVA_ELEMENTOS`. Prueba: `tests/test_pit_web.py -k rf85`.
- [x] T4. Perfil `pit.areas` en el esquema del perfil de empresa (área, titulares, SET, correspondencia SET →
      alimentadores, tensión mínima del ámbito y asignación de los elementos compartidos) y `pit/ambito.py`, que reúne
      los elementos de un área sin mezclarla con otra. Dos perfiles sintéticos A y B en `tests/datos_pit.py`.
      (RF-2, RF-11)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_ambito.py` en verde con los dos perfiles, incluido el elemento compartido
      sin asignar.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_ambito.py.
- [x] T5. Contrato `RedArea` (`pit/red_area.py`) y su adaptador del libro de la red declarado en el perfil: cada
      elemento con titular, área y fuente, y los elementos sin parámetros en `faltantes` con el dato que les falta.
      El libro se abre con `demanda_medida.abrir_libro` en cualquier formato y se leen todas sus hojas, o las que
      declare `pit.libro_red.hoja`, con la cabecera buscada por contenido. (RF-2, RF-4, RF-12)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_red_area.py` en verde, con la línea sin parámetros del perfil B nombrada y
      fuera del diagnóstico completo, el mismo libro leído igual en .xlsx y .xlsm, .xls y .xlsb por el lector común,
      un libro de varias hojas leído entero con la hoja sin contrato en los avisos, la hoja declarada respetada y un
      libro sin ninguna hoja válida detenido con sus hojas y cabeceras.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_red_area.py.
- [x] T6. De `RedArea` a pandapower (`pit/red_pandapower.py`, con transformadores de dos y tres devanados; pandapower
      directo con los parámetros de `oraculo.py`, cuyos auxiliares son privados, y de él solo `oraculo.disponible()`) y la matriz de capacidades estudio × motor (`pit/motores.py`): el motor abierto por defecto,
      DIgSILENT si hay licencia, y cada resultado nombra su motor. (RF-3, RF-5)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_motores.py` en verde: el flujo de los perfiles A y B converge con
      pandapower, y el cortocircuito y `ComRel3` sin licencia salen como «no disponible con el motor abierto».
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_motores.py.
- [x] T7. Diagnóstico por año (`pit/diagnostico.py`): demanda del área desde `proyeccion_anual` por barra de SET,
      cargabilidad, tensión y N-1 de cada elemento contra los límites del registro o del perfil; el año sin demanda
      queda nombrado, sin extrapolar; trabajo cancelable entre años. (RF-3, RF-4)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_diagnostico.py` en verde, con el N-1 del anillo del perfil B, el año sin
      demanda y una cancelación a mitad del horizonte.
      Avance (2026-11-15, f4/PIT-TEN): los límites de tensión salen por barra desde la norma (aclaración de RF-3 y
      RF-4): NTCSE (`config/normativa/ntcse.json`), NTCSER (`ntcser.json`), el 12.2.1.a y los niveles de la 217-2013
      (`rcd_217_2013_diagnostico.json`), el 12.3.2 vigente de la 018-2018 (`rcd_018_2018_diagnostico.json`) y la
      RM 129-2009 del SPIJ (`rm_129_2009_mem_dm.json`). `limites_de_tension` da el criterio de cada barra, las tomas
      de los AT/MT y los huecos; las referencias van como aviso al diagnóstico, al expediente y a la web. En la v2,
      el N-1 del Área 15 va con el rango normal salvo que `pit.emergencia_rm129` sustente el de emergencia. Pruebas:
      `tests/test_pit_tension_norma.py`.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_diagnostico.py.
- [x] T8. Alternativas mutuamente excluyentes (`pit/alternativas.py`): inversión con `costos_fuentes.valorar_obra`
      (ámbito `transmision`) y los módulos de `set_nueva.leer_modulos_pit`, COyM y pérdidas según el registro, valor
      actual con `pide_economia.frc` y `van`, y confiabilidad según la matriz; misma demanda y mismo motor para todas;
      una alternativa con un costo que falta queda incompleta y fuera de la comparación; una regla no vigente se usa
      como referencia y se dice. (RF-5, RF-8)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_alternativas.py` en verde, con una alternativa sin costo que no queda
      primera y una tasa `no_verificada` rotulada como referencia.
      Avance (2026-11-15, f4/P-REG): el registro trae `pit.tasa_actualizacion` = 0,12 (art. 79 de la LCE, SPIJ
      consolidado al 22-03-2026, con su verificación estructurada) y `pit.coym_pct` (cuadro de la RCD 163-2021-OS/CD,
      vigente del 01-05-2021 al 30-04-2027); `pit.vida_util_anios` = 30 ya estaba (art. 24.2 de la 217-2013). El COyM
      va por elemento, ubicación, nivel y año, con huecos nombrados y el aviso del transformador elevador
      (aclaraciones de RF-5 y RF-8). Pruebas: `tests/test_pit_coym_registro.py`.
      Hecho en esta entrega (CIERRES-17-11, 4d): tests/test_pit_alternativas.py y tests/test_pit_coym_registro.py, 13 passed; junto con las demás candidatas, 424 passed sin omitidas (D:/csg/INTEGRA_54/cierre_tareas/hechas_r3.log).
- [x] T9. Programa (`pit/programa.py`): cada elemento con su año de puesta en servicio, su titular y su área, con las
      bajas y los reemplazos; un programa por titular cuando el área tiene varios. (RF-6)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_programa.py` en verde con el perfil A (un titular) y el B (varios).
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_programa.py.
- [x] T10. Expediente y cuadros (`pit/expediente.py` y `pit/cuadros.py`): carpeta aparte de la del PIDE, instantánea del
       registro al abrirlo, aviso y lista de celdas afectadas si una modificatoria llega después, traza de cada celda
       (fuente con huella, cálculo, motor y regla con su estado), cuadros desde su definición transcrita y escritos en el
       libro modelo con `libro_informe`, determinismo byte a byte, y nunca la frase «aprobado por Osinergmin».
       (RF-1, RF-7, RF-8, RF-9)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_expediente.py` en verde: dos corridas iguales dan el mismo expediente, la
       modificatoria posterior se avisa sin recalcular, y ninguna celda queda sin traza.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_expediente.py.
- [x] T11. Observaciones del regulador (`pit/observaciones.py`): número, fecha, texto, respuesta y el elemento, el caso o
       la celda a los que afecta, enlazados con la traza del expediente. (RF-10)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_observaciones.py` en verde, con una observación sobre una celda y otra
       sobre un elemento del perfil B.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_observaciones.py.
- [x] T12. Guion `tools/pit_pf.py` (con docstring en español y `--help` sin DIgSILENT): `--exportar-red` del proyecto de
       transmisión a `RedArea`, `ComLdf`, `ComSimoutage` y `ComRel3` por año, sin dejar nada cambiado
       (`estudios_red_pf.cambios_de_estado`). (RF-2, RF-3, RF-5)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_pf_guion.py` en verde con el doble `tests/fake_pf.py`.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/fake_pf.py tests/test_pit_pf_guion.py.
- [x] T13. Web: `web/rutas_pit.py` con un `APIRouter` propio (`/api/pit/…`), el diagnóstico y las alternativas como
       trabajos en cola (carril `engine` o `powerfactory`) con progreso por WebSocket, y el panel en
       `frontend/src/features/pit/` con la microcopia mínima. Solo el registro del router en `web/app.py`, pactado antes
       con f9. (RF-1, RF-2, RF-3, RF-5, RF-6, RF-9, RF-10)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_web.py` en verde, el router montado en
       `web/app.py` (lo hace el integrador con `para_f9/107_app.txt`), el panel de `frontend/src/features/pit/` con su
       carga del libro de la red (.xlsx, .xlsm, .xls y .xlsb), y `npm run lint`, `npx tsc --noEmit -p .` y
       `npm run build` sin errores. Pendiente (2026-11-14, S1): el router y su prueba existen; faltan el montaje, el
       panel, la subida del libro con su validación previa (422) y las rutas de alternativas, expediente y cuadros.
       Avance (2026-11-15, f4/P10c): el router está montado en `web/app.py`, y `POST /api/pit/expediente` arma y emite
       el expediente como trabajo del carril engine (`pit/armado.armar_expediente`), con el libro F-000, las
       alternativas del JSON del espacio, los costos de `pit.costos` y la carpeta de fuentes de `CSG_FUENTES_NORMATIVAS`,
       que el doctor comprueba. Falta el panel del PIT (P10d).
       Avance (2026-11-17, f7/P10d): la pestaña «Estudio PIT» (`frontend/src/features/pit/EstudioPit.tsx`, con
       `frontend/src/api/pit.ts`) pide el área, los años, el periodo y el motor, sube el libro de la red (.xlsx, .xlsm,
       .xls y .xlsb), la proyección y las alternativas por `POST /api/pit/entradas`, lanza el diagnóstico y el
       expediente, ofrece sus salidas para guardar (las rutas relativas al espacio que ahora devuelve cada trabajo) y
       registra las observaciones del expediente; sus trabajos avisan en su pestaña. La matriz de cobertura de las rutas
       `/api/pit/*` (llamada, control en pantalla y prueba del servidor) está en `frontend/test/pitPanel.test.mjs`.
      Hecho en esta entrega (LOTE-2): la pestaña «Estudio PIT» (features/pit/EstudioPit.tsx, api/pit.ts) con su
      matriz de cobertura (frontend/test/pitPanel.test.mjs: cada /api/pit/* con su llamada, su control en pantalla y
      su prueba de tests/test_pit_web.py); npm test 268/268, tsc, lint y build (f7).
- [x] T14. [DIgSILENT] Corrida real sobre una **copia** del proyecto de transmisión del área del primer caso (la
       primera empresa de prueba, con el área y el titular en su perfil): exportar la red, diagnosticar un año con los dos motores y comparar
       con la tolerancia de la 112 (0,005 p.u. en tensión, 1 % en corriente). (RF-2, RF-3, RF-5)
       Hecho cuando: la evidencia de la corrida (informe y registro) queda fuera de git con su huella y las diferencias
       entre motores están dentro de la tolerancia o explicadas elemento por elemento.
       Primera corrida del 2026-11-20 (d8, bloque DIgSILENT): DIgSILENT da ComLdf con código 0 y el motor abierto no
       converge por un defecto del guion (ids por nombre, acoplamientos sin exportar, referencia en una máquina),
       corregido en T44 (RF-25). Falta repetir la corrida con el código de T44.
       Hecho el 2026-11-24 (d8), con el código de T44 y de RF-43 (T62), sobre la copia AD08_b941f1045a (CSG_PRUEBAS_PFD),
       caso «2026»: DIgSILENT ComLdf código 0 (7 504 barras, 2 062 ramas; vuelve al caso inicial); el motor abierto con la
       red exportada converge (40 s) con mediana de tensión 0,00015 p.u.; 3 de 7 054 barras fuera de 0,005 p.u. y 9 de
       1 797 ramas fuera del 1 %, explicadas: las barras internas del STATCOM de Pucallpa (0,011) y del SVC de Chiclayo
       (0,008), con estatismo aproximado que el motor abierto avisa (RF-34), y San Ignacio 3,2 kV en el límite (0,005);
       las ramas, los trafos junto a máquinas que regulan un nudo remoto por su controlador de estación (SanIgnacio_TR1
       7,0 %, T24-61 6,5 %, man_271 3,2 %; sus barras de 13,8 kV a 0,002–0,003 p.u.) y seis entre el 1,0 % y el 1,2 %.
       Los 30 que faltan no tienen cubículo conectado en DIgSILENT (trafos de reserva) o tienen un extremo abierto (L-66xx
       de AD08, carga 0 %), comprobado con la sonda. Evidencia fuera de git: D:/csg/PM_IMPL/DIG_BLOQUE/62_pit_107T14_rf43
       (sonda.log, digsilent_2026.json, comparacion_2026_v2.json) y el diagnóstico en 61_pit_107T14_n11/DIAGNOSTICO.md.
- [x] T15. Aceptación con datos reales autorizados por la empresa: reproducir, fila por fila, un cuadro de un PIT
       publicado para el área del primer caso, con sus diferencias explicadas. (RF-6, RF-9)
       Hecho cuando: el expediente trae el cuadro reproducido, su cuadro publicado de referencia con su huella, y cada
       diferencia con su causa.
       Nota (orden del usuario del 2026-11-19, aclaración de RF-9 y RF-10): con el expediente publicado ya descargado, no
       con datos autorizados por la empresa. Hecho (2026-11-19, wt_59_osin): `pit/reproduccion.py` lee por contenido los
       formatos publicados y reproduce F-119 a F-122 con `demanda_resumen.resumen_demanda` desde F-109 a F-112 y F-115 a
       F-118 del mismo libro; `escribir_en_expediente` no emite una diferencia sin causa. Pruebas sintéticas en
       `tests/test_pit_reproduccion_publicada.py` (rojo 10 failed por aserción, verde 10 passed). Corrida con el F-100
       publicado de la empresa de prueba (sha256 5b8982b9…40d1): F-120 a F-122, 1 452 de 1 485 celdas iguales cada uno;
       las 33 restantes (una barra de 10 kV que suma por su nombre un libre declarado a 22,9 kV), dos barras con otro
       sistema y una fila de resto de fórmula, con su causa; F-119, 132 celdas sin cifra del conversor porque un libre de
       13,8 kV no está en los niveles del 12.1.1, cada una con la causa deducida (el publicado lo suma en MT). Evidencia
       fuera de git: `D:/csg/INTEGRA_54/cierre_tareas/osinergmin/evidencia_107/`.
- [x] T16. Cotejo de una muestra de celdas por un revisor independiente, con sus observaciones registradas por la vía de
       T11. (RF-9, RF-10)
       Hecho cuando: el expediente guarda el acta del cotejo, la muestra revisada y la respuesta a cada observación.
       Nota (orden del usuario del 2026-11-19): el revisor es otro modelo en otra sesión, con origen «maestro/revisor
       independiente». Hecho (2026-11-19, wt_59_osin): `reproduccion.cotejar` rechaza el acta del propio implementador o
       sin origen, compara cada celda de la muestra con la reproducción y la registra con `observaciones.registrar`
       (afecta «celda», con su traza); pruebas en `tests/test_pit_reproduccion_publicada.py`. Corrida: acta de 37 celdas
       leídas por el revisor sin el código del conversor (`D:/csg/INTEGRA_54/cierre_tareas/osinergmin/evidencia_107/acta_cotejo_revisor.json`); las 37 lecturas
       coinciden con la reproducción, 27 conformes y 10 respondidas con su diferencia y su causa
       (`expediente/reproduccion_publicada/cotejo_*.json` y `observaciones_cotejo_*.json`).
- [x] T17. Universalidad: el paquete `pit/` y `registro_normativo.py` sin números de área, titulares, tensiones, tasas ni
       años de una empresa o un periodo. (RF-11)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_entrega_universal.py tests/test_inventario.py`
       en verde con los ficheros
       nuevos incluidos.
       Hecho (2026-11-15, S-107/108): `tools/comprobar_entrega.py` tiene `valores_fijos` (tensiones, años, tasas y
       números de área escritos en el código, sin comentarios ni docstrings), y
       `test_107_rf11_pit_y_registro_normativo_sin_valores_de_un_area_una_empresa_o_un_periodo` recorre con él cada
       fichero de `pit/` y `registro_normativo.py` y comprueba que entran en la entrega, donde la búsqueda de nombres y
       titulares de 086:RF-29 ya los recorre. Evidencia: `D:/csg/PM_IMPL/S107_108/T17/`.
- [x] T18. Validación: cada RF citado por al menos una prueba y en verde. (Todos)
       Hecho cuando: cada RF definido en `spec.md` (`grep -oE "^- RF-[0-9]+" spec.md`, de RF-1 a RF-18) aparece en
       `grep -rnoE "107:RF-[0-9]+" tests | sort -u`, con sus pruebas en verde, y
       `.venv/Scripts/python.exe -m pytest -rfs tests/test_trazabilidad_specs.py` en verde. Depende de T13 y de T19 a
       T26.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: las del criterio.
- [x] T19. Formatos desde la norma registrada (aclaración de RF-9): transcribir en `config/normativa/` las columnas de
       cada formato que lista la regla de formatos de la norma vigente (`pit.formatos_217`, hoy `transcrito: false`:
       sus columnas están en los libros Excel de la norma, que no se han descargado) y ampliar `pit/cuadros.py` para que
       emita los formatos que liste el registro, con las celdas derivadas vinculadas por fórmula. Bloqueada por datos
       (2026-11-14, S1): `config/normativa/rcd_217_2013.json`, regla `pit.formatos_217`, «solo los grupos: las columnas
       de cada formato están en los libros Excel de la norma, no leídos». Siguiente acción: descargar los libros de
       formatos de la 217-2013 y del IT vigente y transcribirlos con cita y página. (RF-9, RF-11)
       Avance (2026-11-14, b3): datos desbloqueados. Los libros oficiales («NormaTarifas2013.rar», enlazado por el
       regulador en «Formularios de norma Tarifas y Compensaciones de SST y SCT») traen los 69 formatos de la tabla 1,
       una hoja por formato, transcritos literal en `config/normativa/rcd_217_2013_formatos.json` (reglas
       `pit.formato.F-xxx`) y validados en `tests/test_registro_normativo.py`. Código (b3, delta2):
       `cuadros.formatos_aplicables` (la lista sale de la norma vigente; cada formato, transcrito o nombrado), el
       expediente guarda `formatos.json` y nombra los no transcritos en el resumen, y `plan_de_cuadros(vinculos=…)`
       escribe la celda derivada como fórmula hacia su origen. Se marca al correr su verde.
       107-T19b (b3, delta6; condición de ca): los formatos que exige el estudio salen de la regla
       `pit.plan.formatos_exigidos` (num. 5.7 de la 217-2013: F-001 a F-401, sin los de tarifas), y `pit/llenado.py` da
       cada uno llenado o como plantilla nombrada con su causa, nunca vacío en silencio. Hoy: 46 exigidos, el F-208 con
       mapeo y 45 pendientes de mapeo. T19 no se marca mientras quede uno exigido sin mapeo y sin causa aceptada; el
       mapeo crece formato a formato, cada uno con su prueba de celda y la cita de su hoja y su fila.
       Paso 2 (b3, delta7): motor `pit/plantillas.py` con el mapeo declarado en `config/pit_mapeo_formatos.json`
       (rótulos y marcas comprobados contra la plantilla, columnas sin campo nombradas, totales y filas a insertar);
       F-001, F-002 y F-003 desde la red del área (`pit/formatos_red.py`, niveles de la regla 12.1.1 registrada como
       `pit.niveles_tension_kv`). Quedan 42 pendientes; el siguiente, F-101 a F-124 (orden de ca).
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_formatos.py` en verde con dos registros
       sintéticos de listas y columnas distintas (el número de formatos sale del registro), un formato listado y no
       transcrito nombrado en el resumen y una celda derivada escrita como fórmula; y la 217-2013 transcrita con cita y
       página, validada en `tests/test_registro_normativo.py`.
       Avance (2026-11-15, f4/delta20): las 966 celdas sombreadas de la 217-2013 («no deben ser llenadas», F-302
       nota (3)) van en cada formato como `no_llenar`, desde `tools/normativa/sombreadas_217.py`, y
       `pit/plantillas.py` las deja vacías sin hueco y da un aviso si la fuente trae un valor para ellas
       (`tests/test_pit_sombreadas.py`).
       Avance (2026-11-15, f4/delta20 v2, órdenes de 28): el generador lee los rellenos de los libros oficiales con
       xlrd (ya en el venv) y los coteja con el mapa derivado de las fuentes (sombreadas/, con su SHA256SUMS): mismas
       966 celdas sombreadas y 176 de color. El F-101 lleva como motivo el literal de su nota (2), A25. Los rellenos
       de color (cabeceras de F-305, F-306, F-401, F-510 y F-522) quedan como observación sin efecto en el llenado.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_formatos.py.
- [x] T20. Documento de absolución (aclaración de RF-10): `observaciones.escribir_absolucion`, con cada observación, su
       objeto, su respuesta y la traza de lo que cambió en el expediente (celdas o elementos, con su huella antes y
       después). (RF-10)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_observaciones.py -k absolucion` en verde:
       cada observación aparece con su objeto y su respuesta, una observación sin cambios lo dice, y una referencia
       desconocida se rechaza.
       Avance (2026-11-15, f4/P14): `observaciones.documento_absolucion` y `escribir_documento_absolucion` dan la forma
       que pide el regulador (IT 438-2024-GRT, pág. 25; plantilla del IT 599-2026-GRT, Anexo A): generales y luego
       específicas con la numeración y la secuencia del oficio, cada respuesta con su lugar corregido (sección, o
       fichero y celda con su huella), la observación sin respuesta como hueco nombrado y la evaluación del regulador
       («Análisis», «Conclusión») vacía con sus conclusiones admitidas; `absolucion` sigue igual. v2 (condiciones de
       28): el oficio intercalado se reagrupa con las generales primero y el documento lo dice («orden del oficio
       reagrupado: generales primero») con la lista de las movidas; la respuesta sin lugar se ve como «lugar
       corregido: no indicado» y sale en los huecos con campos fijos (`CAMPOS_HUECO`) para el expediente.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_observaciones.py -k absolucion.
- [x] T21. Resumen ejecutivo (`pit/informe.py`): la demanda del área por año, la alternativa elegida y el programa de
       inversiones, leídos del expediente emitido. (RF-13)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_informe.py` en verde con los perfiles A y B:
       el resumen trae sus tres apartados con las cifras del expediente, y un expediente sin alternativa elegida da un
       error que lo nombra.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_informe.py.
- [x] T22. Memoria por sección y relación de sustento (`pit/expediente.emitir`): criterios, metodología, entradas y
       resultados de cada sección, y la relación de los documentos de sustento con su descripción, su uso y su huella.
       (RF-14)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_expediente.py -k "memoria or sustento"` en
       verde: cada fichero del expediente figura en la relación con su huella, y cada sección emitida tiene su memoria.
       Avance (2026-11-15, f4/P10): la relación del num. 5.3 de la Norma Tarifas va también por volúmenes
       (`relacion_documentos.json`): n.º, fichero, tipo, descripción, aplicación y volumen con folios consecutivos sin
       reiniciar (num. 5.5), en tabla legible; lo que falta (descripción, aplicación, volumen o folios) es un hueco
       nombrado y el resumen sale «incompleto» con sus pendientes. El «F-000» es el grupo F-001 a F-003 (RCD 217-2013,
       art. 30.1), declarado como alias en `config/pit_mapeo_formatos.json`: cumplido con los tres, o el hueco «F-000
       incompleto: falta F-00x». `relacion_sustento.json` conserva su lista por fichero, con los campos nuevos.
       Avance (2026-11-15, f4/P10b): `expediente.escribir_informacion_general` escribe, antes de emitir, el libro
       `F-000-<área>_<periodo>.xlsx` con F-001 a F-003. Usa el motor de los cuadros (`cuadros.plan_de_formatos` y luego
       `libro_informe.rellenar_con_excel`, que ahora inserta filas) sobre una copia temporal de la plantilla oficial,
       comprobada por su sha256 antes y después. El libro entra en la relación del 5.3. Falta la corrida real con Excel
       o WPS.
       Hecho (2026-11-15, S-107/108): el código ya está en la punta e182c823 (`expediente.emitir` escribe `memoria.json`
       y `relacion_sustento.json`); sus pruebas son `test_memoria_de_cada_seccion`,
       `test_sin_diagnostico_ni_alternativas_la_memoria_no_inventa_secciones` y
       `test_relacion_de_sustento_con_cada_fichero_y_su_huella`. Evidencia: `D:/csg/PM_IMPL/S107_108/MARCAS/`.
- [x] T23. Unifilar en DXF por alternativa y año, con el flujo de cada línea (F-212), y en DWG con el ODA File Converter
       si la configuración o el PATH lo dan, nunca por una ruta fija (`pit/unifilar.py`). (RF-15)
       Avance (2026-11-15, f4): desbloqueada. El auditor 28 instaló `ezdxf` 1.4.5 (MIT) en el entorno, por orden del
       usuario («instala lo que falta, pero avanza»), y queda declarada como dependencia obligatoria con versión fijada
       en `pyproject.toml`, `requirements.txt`, `constraints-python312-win.txt` y `requirements-nucleo.lock`, con la
       huella de su rueda y las de fonttools y pyparsing. Código: `pit/unifilar.py` escribe un espacio papel A3 por
       alternativa y año con el marco, el rótulo del F-212 y los datos que pide el art. 37 de la 217-2013 (pdf pág. 64):
       transformadores con MVA, relación, Vcc, taps y P y Q; líneas con longitud, material, sección y P y Q; barras con
       tensión nominal y calculada; cargas con P y Q, y el año de ingreso de lo nuevo con la convención de colores que la
       norma pide «de preferencia». El flujo de cada elemento lo da el motor abierto (`ResultadoFlujo.flujos`). Lo que
       falta se rotula «sin dato» y se avisa. Devuelve ficheros, avisos y sustento para el manifiesto; la conexión con
       `pit/expediente.py` es de f4. Se marca al correr su verde.
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_unifilar.py` en verde: ezdxf, como lector
       independiente, abre el DXF y encuentra el marco A3, una hoja por alternativa y año y las barras, los
       transformadores y las líneas con su flujo; la ruta del convertidor sale del perfil o del PATH (ninguna fija en el
       código, ningún binario en el repositorio); la conversión a DWG se prueba con un doble del convertidor; con el
       doble ausente y con el doble que falla la entrega queda completa con el DXF, el aviso que dice cómo obtener el
       DWG está en el manifiesto del expediente y no queda ningún DWG vacío.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_unifilar.py.
- [x] T24. Transformadores de reserva (`pit/reserva.py`) con el procedimiento vigente del registro. Bloqueada por datos
       (2026-11-14, S1): la RCD 094-2022 no está descargada ni transcrita (inventario de entregables de Osinergmin,
       P13: «hay que leer la RCD 094-2022»). Siguiente acción: descargarla del portal del regulador y transcribirla en
       `config/normativa/` con cita y página. (RF-16)
       Avance (2026-11-14, b3): datos desbloqueados. La 094-2022 está descargada del portal del regulador y transcrita
       en `config/normativa/rcd_094_2022.json` (20 reglas con cita y página, y las tablas 1 a 3 de su anexo), validada en
       `tests/test_registro_normativo.py`. Código (b3, delta4): `pit/reserva.py` aplica el horizonte, el costo de la
       ENS, el umbral B/C (que se tiene que superar) y la exclusión por tensión del registro, y elige la viable de mayor
       beneficio neto; sin regla, avisa nombrándola. La ENS evitada por año entra como resultado del modelo de
       confiabilidad, con su huella. Bloqueo citado: el modelo oficial (anexo del IT 305-2022-GRT, num. 5.7) no está en
       Resoluciones-GRT-2022.aspx ni en el portal (2026-11-14); hasta tenerlo, cada resultado lo avisa. Se marca al
       correr su verde.
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_reserva.py` en verde: con un área sintética
       la reserva se elige con la regla del registro y sin regla sale el aviso que la nombra; y la 094-2022 transcrita
       en `config/normativa/`.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_reserva.py.
      En el flujo (2026-12-09): `armado.armar_expediente` evalúa la reserva con la ENS evitada que el área declara
      (`pit.areas[].reserva`) sobre la huella de su red y deja `reserva.json` y `tablas_reserva.xlsx` (Tablas 1 a 3 con
      las columnas del registro y la evaluación) en la relación de sustento; sin la declaración, un pendiente. Prueba:
      `tests/test_pit_armado.py -k rf16`.
- [x] T25. Modificación del plan vigente: modo `modificacion` del expediente, que compara el programa vigente con el
       nuevo y lista lo que se elimina, cambia o agrega, con su razón, con la demanda y las alternativas rehechas con los
       mismos criterios. (RF-17)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_programa.py tests/test_pit_expediente.py
       -k modificacion` en verde: dos programas sintéticos (perfiles A y B) dan la lista de diferencias con su razón, un
       cambio sin razón es un error que lo nombra, y el expediente de la modificación no se emite con otros criterios
       que los del vigente ni sobre su misma carpeta.
       Hecho (2026-11-15, S-107/108): el código ya está en la punta e182c823 (`programa.comparar_programas` y el modo
       `modificacion` de `expediente.emitir`); sus pruebas son las dos `test_modificacion_*` de test_pit_programa.py y las
       dos de test_pit_expediente.py. Evidencia: `D:/csg/PM_IMPL/S107_108/MARCAS/`.
- [x] T26. Formato F-208 con la estadística de fallas y los índices de desempeño de las fuentes importadas
       (confiabilidad, spec 012), con el hueco nombrado cuando falten. Bloqueada por datos (2026-11-14, S1): depende de T19,
       porque las columnas del F-208 están en los mismos libros de formatos sin transcribir. Siguiente acción: la de T19.
       (RF-18)
       Avance (2026-11-14, b3): datos desbloqueados. El F-208 está transcrito (regla `pit.formato.F-208`: interrupciones
       con ENS y tipo, SAIFI y SAIDI calculados frente a tolerancias, y barras con tensión fuera de tolerancia). Código
       (b3, delta3): `pit/f208.py` lee los bloques y las columnas de la plantilla transcrita y llena las celdas desde
       las fuentes importadas con su huella; «Cumple» sale del cálculo frente a la tolerancia, y un bloque sin datos
       deja su fila vacía con el hueco nombrado. El adaptador desde `historico_interrupciones` (spec 012, tarjeta
       CONFIAB2) se cablea cuando esa tarjeta esté integrada. Se marca al correr su verde.
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_formatos.py -k f208` en verde: con fallas
       sintéticas se llenan los índices, y sin ellas cada celda queda vacía con su hueco nombrado.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_formatos.py -k f208.
- [x] T27. Demanda regulatoria, 3a: las reglas de la cadena (fórmula del art. 8.1, definiciones de FC, FCP y FS) y las
       pérdidas estándar de la fijación del VAD vigente por empresa y periodo en el registro (la 187-2023 modificada
       por la 223-2023 para las 11 empresas de esa fijación), con la comprobación permanente del cargador (FE ≥ 1 y
       FE = 1/(1−p)) y la cruzada contra el informe técnico de la fijación; y el motor de plantillas con series anuales
       cuyo horizonte sale de la norma. (Aclaración de RF-9; RF-7, RF-11)
       Avance (2026-11-15, f4/VAD-FE26): la tabla de FE se elige por empresa entre las fijaciones vigentes
       (`regla_de_empresa`): del 2026-11-01 el grupo 1 toma la RCD 185-2026 y el grupo 2 la 223-2023 hasta el
       2027-10-31; la 187-2023 y la 223-2023 llevan esa vigencia, y el expediente fija la huella de cada fijación.
       Avance (2026-11-15, f4): la causa del cambio de los FE entre el IT 716 y la 223-2023, por empresa
       (`config/normativa/vad_2023_2027_reconsideraciones.json`): citada en los IT 815, 816 y 817 para 3 empresas, y
       «sin causa localizada» citado para 6 cuyos informes no aceptan nada de pérdidas técnicas (delta13).
       Avance (2026-11-14, b3): pérdidas y comprobaciones escritas (delta8); reglas de la cadena registradas
       (`pit.demanda.potencia_desde_energia`, art. 8.1; `pit.demanda.definiciones_factores`, 3.10-3.12;
       `pit.demanda.definiciones_participacion`, F-103) y motor de series (`serie_columnas` y `serie_filas`, horizonte de
       `pit.horizonte_demanda_anios`, cada año comprobado en la plantilla). Se marca al correr su verde.
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_registro_normativo_factores.py tests/test_pit_registro.py
       tests/test_pit_formatos.py` en verde, con los rojos
       de la tabla desplazada, del porcentaje mal leído y del FE < 1; y la prueba de las series del motor con dos
       horizontes de norma distintos.
       Hecho (2026-11-15, S-107/108): el código ya está en la punta e182c823 (delta8 y delta13). Los rojos de la tabla
       desplazada, del porcentaje mal leído y del FE < 1 son los casos de
       `test_tabla_de_factores_mal_transcrita_falla_nombrando_la_fila`, y los dos horizontes de norma, los de
       `test_serie_en_columnas_sale_del_horizonte_de_la_norma`. Evidencia: `D:/csg/PM_IMPL/S107_108/MARCAS/`.
- [x] T28. Demanda regulatoria, 3b: F-102 desde la medida del año representativo (días de máxima del sistema, de la
       SET y del SEIN, y máxima no coincidente) y, de él, F-101 (FC, FCP y FS) y F-103 (FPHMS y FPMWHS). (Aclaración de RF-9)
       Avance (2026-11-15, f4): registro del COES en `config/normativa/coes_maxima_demanda_sein.json` (máxima anual del
       SEIN 2024 y 2025 de la Estadística Anual, contraste mensual, intervalo del glosario y horas punta de las RM
       153-2021-MINEM/DM, hasta el 2025-05-31, y 189-2025-MINEM/DM, del 2025-06-01 al 2029-05-31) y
       `pit/demanda_regulatoria.py` (F-102, F-101 y F-103 con traza, instantes
       incompletos excluidos y contados, dos alineaciones del instante del SEIN con su tolerancia por procedencia: la
       resolución del perfil, la clase del perfil o la clase por defecto, con el error admisible de la RM 496-2005-MEM/DM
       en `config/normativa/medida_clase_precision.json`); y `topologia_desde` (perfil `pit.areas[].sistemas_electricos`
       y `barra_de_alimentador` con la red del área: devanado de cada alimentador, sin suponer barras ni repartos en
       paralelo); y el contraste con el reporte mensual de máxima demanda del COES 2024-2025 (confirma la fecha de 2024 y
       nombra que su mayor mes no es el de la Estadística Anual); y `curvas_de_la_medida` y `demanda_regulatoria`
       (libros de cabecera del perfil → curvas por alimentador con su fuente, y de punta a punta hasta F-101 a F-103,
       cada hueco con su causa); los mapeos de F-102 y F-103 en `config/pit_mapeo_formatos.json` (rótulos leídos de la
       plantilla oficial) con `celdas_f102_f103`; la alineación por defecto del instante del SEIN (fin de intervalo,
       práctica observada del COES) y el PR-30 por vigencia (RCD 173-2026); el COES 2022 (año representativo de la
       empresa de prueba) y las citas con la fila real de Excel; las llamadas a nota en superíndice separadas del rótulo
       en la transcripción de los 69 formatos (desde los originales del rar, con la comprobación de su sha); F-101 por sistema eléctrico (grupos repetidos en
       el motor de plantillas, total con solo el FC). Falta correrlo
       con la medida real del año representativo
       a la topología y a las curvas, y los mapeos de F-101 a F-103 cotejados con la página renderizada.
       Avance (2026-11-15, f4/RN-VIG2): la RM 496-2005-MEM/DM, comprobada en el SPIJ, queda `modificada` por la RM
       102-2010-MEM-DM, que no toca la Tabla N° 01: el error admisible por clase obliga ya, con el mismo valor.
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_demanda.py -k factores` en verde con curvas
       sintéticas de factores conocidos, y sin medida cada formato queda como plantilla con su causa.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_pit_demanda.py -k factores.
- [x] T29. Demanda regulatoria, 3c: F-108 (ventas proyectadas por nivel), F-109 (energía por barra con el factor de
       expansión en cascada y el FPMWHS) y F-110, F-111 y F-112 con la fórmula del art. 8.1; y el aviso que compara F-112
       con la potencia de diagnóstico por SET y año, con la diferencia en %. (Aclaración de RF-9)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_demanda.py -k cadena` en verde con una
       empresa de la fijación y otra sin fijación vigente («no transcrita», sin valores de otra), con un caso en el que
       el FE y 1+p dan resultados distintos, y con la marca «aproximado» cuando la medición centralizada no se separa.
      Hecho en 016498fc (LOTE-1); pruebas: tests/test_pit_demanda.py -k cadena.
- [x] T30. Demanda regulatoria, 3d: los resúmenes F-119 a F-122 y F-104 a F-107 desde la proyección con exógenas de
       la spec 031; sin esa fuente, plantilla con su causa. (Aclaración de RF-9)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_demanda.py -k resumen` en verde, y
       `llenado.pendientes_de_mapeo` ya no lista ningún formato de demanda sin causa aceptada.
      Hecho en 016498fc (LOTE-1); pruebas: tests/test_pit_demanda.py -k resumen.
- [x] T31. Entradas del PIT desde las fuentes de la empresa: `/api/pit/diagnostico` y `/api/pit/expediente` aceptan
       `fuente_red_area`, `fuente_proyeccion` y `fuente_alternativas` (o la ruta, como antes), y sin ninguna toman la
       vigente de la empresa, salvo las alternativas; la pestaña «Estudio PIT» las elige con `ElegirFuente` y sube por
       `/fuentes`; `/api/pit/areas` dice la empresa del perfil para el aviso de la red del espacio. (RF-19)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_web.py` en verde; `frontend/test/pitPanel.test.mjs`
       y `npm test`, `npm run lint`, `npx tsc --noEmit -p .` y `npm run build` sin errores.
       Hecho en ecad83ea (LOTE-4, PIT-ESPACIO); pruebas: tests/test_pit_web.py frontend/test/pitPanel.test.mjs.
- [x] T32. La norma del PIT desde el registro: `pit/norma.py` lee los años de la programación, el horizonte, el factor
       de potencia de las barras de MT, la demanda mínima del N-1 y las reglas de la comparación; `diagnosticar` y
       `evaluar` las aplican con `registro` y el expediente las cita en `reglas_aplicadas.json`. (RF-20)
       Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_norma.py` y los `tests/test_pit_*.py` en
       verde.
       Hecho en ecad83ea (LOTE-4, PIT-NORMA); pruebas: tests/test_pit_norma.py tests/test_pit_*.py.
- [x] T33. Biblioteca normativa general (`biblioteca_normativa.py`): cargar_biblioteca, huella_biblioteca y
      ruta_capa_usuario. (RF-21)
      Hecho cuando: `pytest tests/test_biblioteca_normativa.py` en verde. Hecho en esta entrega (BIBLIOTECA, 4d): 4 passed.
- [x] T34. La biblioteca con los vínculos entre módulos citados de la norma: el DS 028-2021-EM (VAD sobre la empresa
      modelo, arts. 63, 64 y 67 de la LCE; PIDE del DL 1208 con sus criterios detrás de la fijación del VAD) y la
      RCD 242-2021-OS/CD comprobada con su texto de El Peruano (solo las SCT reasignadas por el DS 018-2021-EM). (RF-21)
      Hecho cuando: `pytest tests/test_biblioteca_normativa.py tests/test_pit_registro.py` en verde. Hecho en esta
      entrega (DATASET-NORMATIVO-1, 4d).
- [x] T35. La biblioteca actualizable desde la consola y como dataset: `agregar_norma` (valida y copia a la capa del
      usuario; lo que no valida no se queda), `exportar_dataset` (normas.jsonl y reglas.jsonl, por huella) y
      `tools/normativa/biblioteca.py` (listar, agregar, exportar). (RF-21)
      Hecho cuando: `pytest tests/test_biblioteca_normativa.py` en verde. Hecho en esta entrega (DATASET-NORMATIVO-2, 4d).
- [x] T36. La pestaña «Biblioteca normativa» en la web: GET /api/normativa (lo que obliga en la fecha),
      GET /api/normativa/reglas (las reglas con su cita) y POST /api/normativa (a la capa del usuario; lo que no
      valida no entra). (RF-21)
      Hecho cuando: `pytest tests/test_normativa_web.py` y `node --test frontend/test/normativaPanel.test.mjs` en
      verde. Hecho en esta entrega (DATASET-NORMATIVO-3W, 4d).
- [x] T37. El vínculo VNR → VAD de la LCE en la biblioteca, citado: el art. 70 en la redacción del DL 1221 (TIR de
      25 años con el VNR, residual cero) y los arts. 71 (banda de 4 puntos) y 77 (VNR cada 4 años). (RF-21)
      Hecho cuando: `pytest tests/test_biblioteca_normativa.py` en verde. Hecho en esta entrega (DATASET-NORMATIVO-4, 4d).
- [x] T38. El catálogo técnico nacional e internacional en la biblioteca (CNE Suministro y Utilización, NTP 370.400,
      IEC 60076, 60287 y 60909, IEEE 1366 y 519): solo de referencia y sin verificar, con quién la usa; no obliga ni
      da reglas hasta que se registre su texto leído. (RF-21)
      Hecho cuando: `pytest tests/test_biblioteca_normativa.py` en verde. Hecho en esta entrega (DATASET-NORMATIVO-5, 4d).
- [x] T39. La base normativa del PIDE en la biblioteca, con su texto oficial y su huella: el DL 1208 (distribuidoras de
      FONAFE, estudio antes de cada fijación del VAD, PIDE en sus anualidades) y su reglamento, el DS 023-2016-EM
      (horizonte de 20 años, anualidad con 30 años y la tasa del art. 79 de la LCE, criterios que aprueba el MINEM); el
      DS 027-2018-EM como derogado (DS 028-2018-EM y DS 029-2018-EM) y la RM 428-2017-MEM/DM como prepublicada.
      (RF-21; 109:RF-26)
      Hecho cuando: `pytest tests/test_biblioteca_normativa.py` en verde. Hecho en esta entrega (DSN-6-PIDE, f7).
- [x] T40. Regenerar un registro de la biblioteca desde su fuente oficial descargada: huella comprobada antes, libros en
      copia y sin COM, comparación con el vigente (reglas que entran, salen o cambian) y vigencia del texto de la norma.
      (RF-22)
      Hecho cuando: rojo por aserción (sin regeneración) y verde con `tests/test_asistente_026_normativa.py`
      (`GET /api/normativa/fuentes`, `POST /api/normativa/regenerar` y `/regenerar/{token}/aplicar`: la vista previa
      corre el generador en una carpeta temporal, no toca la biblioteca y dice qué reglas entran, salen o cambian; aplicar
      escribe en la capa del usuario solo si la biblioteca no cambió), `test_biblioteca_normativa` y `test_pit_sombreadas`.
- [x] T41. Perfil sin áreas del PIT (revisión web del 19-11, W2): `GET /api/pit/areas` da 200 con `areas` vacía y
      su motivo. (RF-19)
      Hecho cuando: `tests/test_revision_web_estados.py` (107:RF-19) en verde con rojo previo por aserción. Hecho en esta
      entrega (ce): rojo VALIDO y verde 41 passed en `D:/csg/PM_IMPL/REVISION_WEB/w2/`.
- [x] T42. El PIT con DIgSILENT desde la web: `crear_router` recibe la disponibilidad real (`services.digsilent_disponible`)
      y `services.guion_pf` con `tools/pit_pf.py`; las rutas del diagnóstico y del expediente encolan el guion en el
      carril `powerfactory` en vez del 409; `pit/motores.py` arma el plan (`plan_pf`) y lee el informe
      (`leer_informe_pf`); `EstudioPit.tsx` ofrece DIgSILENT si está disponible. (RF-23)
      Hecho cuando: rojo por aserción y verde con su prueba: `tests/test_motores_web_mej4.py` (107:RF-23) y las vecinas
      `tests/test_pit_web.py`, `tests/test_pit_motores.py`, `tests/test_pit_pf_guion.py` y `frontend/test/pitPanel.test.mjs`.
      Hecho el 2026-11-19 (d8, fila MEJ2): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ2/rojo.log) y verde en el
      hueco de MEJ2 (D:/csg/PM_IMPL/MEJ2/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T43. El diagnóstico que no converge o queda incompleto lo dice la cola: `estado_trabajo` «no_converge» o
      «parcial» con su motivo (`motores.estado_de_trabajo`), con los dos motores; la pestaña enseña el resultado y su
      motivo también en esos estados. (RF-24)
      Hecho cuando: rojo por aserción y verde con su prueba: `tests/test_motores_web_mej4.py` (107:RF-24) y
      `tests/test_pit_web.py`.
      Hecho el 2026-11-19 (d8, fila MEJ2): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ2/rojo.log) y verde en el
      hueco de MEJ2 (D:/csg/PM_IMPL/MEJ2/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T44. Ids únicos, acoplamientos y máquina de referencia en la red de transmisión (corrida de T14 del 20-11):
      `tools/pit_pf.py` da a cada elemento su ruta desde la red como id (`_id`) y las mismas claves en `_ejecutar` y
      `estado`; exporta los `ElmCoup` como `union` con su estado y la máquina de referencia (`ip_ctrl`) como red externa
      SL; `red_area` acepta la `union`, y `red_pandapower` une sus barras y mete la red externa PQ o PV con su consigna
      (`inyecciones_externas`). (RF-25)
      Hecho cuando: rojo por aserción y verde con sus pruebas: `tests/test_pit_pf_guion.py` (107:RF-25), con dos
      subestaciones sintéticas de barras con el mismo nombre, acoplamientos y la referencia en una máquina, el flujo
      abierto converge y empareja por id con el ComLdf del doble.
      Hecho el 2026-11-20 (d8, fila MEJ22): rojo sobre la base y verde en D:/csg/PM_IMPL/MEJ22_PIT/.
- [x] T45. Ramas serie en la red de transmisión (corrida de T14 del 21-11): `tools/pit_pf.py` exporta los `ElmScap` y
      los `ElmSind` en servicio como `serie` con `r_ohm` y `x_ohm` (la del condensador, negativa); `red_area` acepta la
      `serie` y la deja en faltantes sin su reactancia, y `red_pandapower` la monta como impedancia. (RF-26)
      Hecho cuando: rojo por aserción sobre 7ed2c05d y verde con `tests/test_pit_pf_guion.py` (107:RF-26): una
      subestación que solo llega por un condensador serie tiene tensión, y una reactancia serie sale con su R y su X.
- [x] T46. Unidades, paralelos, cubículos, tomas y compensaciones en la red de transmisión (corrida de T14 del 22-11):
      `tools/pit_pf.py` convierte `cline` por su unidad, lleva `f_hz`, `paralelo`, las tomas y `abierto_en`, omite lo
      fuera de servicio y da a la compensación su `Qact` (inductiva si `shtype` 1); `red_pandapower` usa la frecuencia,
      los paralelos (los trafo3, por su potencia), las tomas y abre los lados de `abierto_en`. (RF-27)
      Hecho cuando: rojo por aserción sobre 7ed2c05d + DIG2-SERIE y verde con `tests/test_pit_pf_guion.py` (107:RF-27).
- [x] T47. SVC y desfases de grupo en la red de transmisión (corrida de T14 del 22-11): `tools/pit_pf.py` exporta los
      `ElmSvs` como `red_externa` PV (`p_mw` 0, `vm_pu` = `usetp`, `q_min_mvar`/`q_max_mvar`) y `shift_degree`,
      `shift_mv_degree` y `shift_lv_degree` (`_desfase`, `_desfases_tr3`); `red_pandapower` los lleva a pandapower y
      calcula con ángulos si hay desfase. (RF-28)
      Hecho cuando: rojo por aserción sobre el acumulado DIG2-SERIE + DIG2-UNIDADES y verde con
      `tests/test_pit_pf_guion.py` (107:RF-28).
- [x] T48. Nominal común por zona galvánica en el motor abierto (corrida de T14 del 22-11): `red_pandapower.nominales_comunes`
      da a cada barra la nominal de su zona (líneas, acoplamientos y ramas serie); `_red` crea las barras con ella, pasa
      las consignas de las redes externas y de los PV y la Q de las compensaciones desde la nominal propia, y `calcular`
      devuelve la tensión en la nominal propia. (RF-29)
      Hecho cuando: rojo por aserción sobre N5 + UNIDADES + SVC y verde con `tests/test_pit_pf_guion.py` (107:RF-29).
- [x] T49. Impedancia dependiente de la toma del trafo de tres devanados (corrida de T14 del 22-11):
      `tools/pit_pf._vk_tr3` exporta las vk y vkr de cada par en la toma del trafo cuando `itapzdep` = 1
      (`uktr3mn_*`/`uktr3mx_*`, `uktrr3mn_*`/`uktrr3mx_*`, interpolación lineal desde el neutro), y la vkr de
      cada par sobre la potencia del par (`_potencia_del_par`). (RF-30)
      Hecho cuando: rojo por aserción sobre N5 + UNIDADES + SVC + VN y verde con `tests/test_pit_pf_guion.py`
      (107:RF-30).
      Hecho en DIG2-T3MT (22-11): rojo por aserción (rojo_130305) y verde (verde_codigo_130310).
- [x] T50. Control de tensión de máquinas y SVC en el motor abierto (corrida de T14 del 22-11): `tools/pit_pf.py`
      exporta las ElmSym/ElmGenstat con `av_mode` «constv» como PV (usetp, pgini por ngnum, c:Qmin/c:Qmax) y los
      SVC con su `barra_control` (p_rem), sus límites resueltos o como PQ (i_ctrl 2); `red_pandapower` aplica
      `enforce_q_lims`, el control remoto (`_control_remoto`) y una consigna por barra (`_una_consigna_por_barra`).
      (RF-31)
      Hecho cuando: rojo por aserción sobre N7 + T3MT y verde con `tests/test_pit_pf_guion.py` y
      `tests/test_interactive_architecture.py` (107:RF-31).
      Hecho en DIG2-SVCCTRL (22-11): rojo por aserción (rojo_133510 y rojo_b_133818) y verde (verde_codigo_134230).
- [x] T51. Controladores de estación en el motor abierto (corrida de T14 del 22-11): `tools/pit_pf._estacion`
      da a la máquina PV el nudo y la consigna de su ElmStactrl (c_pstac, i_ctrl 0, rembar, usetp);
      `red_pandapower` fija la consigna si el nudo es la barra de la máquina y reparte el ajuste del control
      remoto entre las máquinas del mismo nudo. (RF-32)
      Hecho cuando: rojo por aserción sobre N7 + T3MT + SVCCTRL y verde con `tests/test_pit_pf_guion.py` y
      `tests/test_interactive_architecture.py` (107:RF-32).
      Hecho en DIG2-STACTRL (22-11): rojo por aserción (rojo_135028) y verde (verde_codigo_135556).
- [x] T52. La solución de tensión alta en el motor abierto (corrida de T14 del 22-11): `red_pandapower._solucion_alta`
      repite el flujo por continuación de la carga (0,5; 0,75; 1) si quedan barras por debajo de 0,8 p.u. y se
      queda con la de mayor tensión mínima, con aviso. (RF-33)
      Hecho cuando: rojo por aserción sobre N7 + T3MT + SVCCTRL + STACTRL y verde con `tests/test_pit_pf_guion.py`
      y `tests/test_interactive_architecture.py` (107:RF-33).
      Hecho en DIG2-INICIO (22-11): rojo por aserción (rojo_141141) y verde (verde_codigo_142148).
- [x] T53. Estatismo de los SVC por el punto de operación resuelto (corrida de T14 del 22-11): `tools/pit_pf.py`
      exporta como consigna del SVC con estatismo la tensión resuelta de su nudo (m:u) con `estatismo_aproximado`,
      y `red_pandapower` lo avisa. (RF-34)
      Hecho cuando: rojo por aserción sobre N7 + T3MT + SVCCTRL + STACTRL + INICIO y verde con
      `tests/test_pit_pf_guion.py` y `tests/test_interactive_architecture.py` (107:RF-34).
      Hecho en DIG2-DROOP (22-11): rojo por aserción (rojo_143133) y verde (verde_codigo_143340).
- [x] T54. Conductancia de las líneas (corrida de T14 del 22-11): `tools/pit_pf._conductancia_us_km` exporta el
      gline del tipo como `g_us_per_km` y `red_pandapower` lo pasa a la línea de pandapower. (RF-35)
      Hecho cuando: rojo por aserción sobre N7 + T3MT + SVCCTRL + STACTRL + INICIO + DROOP y verde con
      `tests/test_pit_pf_guion.py` y `tests/test_interactive_architecture.py` (107:RF-35).
      Hecho en DIG2-GLINE (22-11): rojo por aserción (rojo_150015) y verde (verde_codigo_150222).
- [x] T55. Corriente nominal de la línea con su fline (corrida de T14 del 22-11): `tools/pit_pf._corriente_nominal_ka`
      exporta sline · fline como `max_i_ka`. (RF-36)
      Hecho cuando: rojo por aserción sobre la base de GLINE y verde con `tests/test_pit_pf_guion.py` y
      `tests/test_interactive_architecture.py` (107:RF-36).
      Hecho en DIG2-FLINE (22-11): rojo por aserción (rojo_152556) y verde (verde_codigo_152724).
- [x] T56. Potencia de referencia de la cargabilidad del trafo3 (corrida de T14 del 22-11):
      `tools/pit_pf._potencia_de_carga_tr3` exporta `sn_carga_*_mva` y `red_pandapower._cargabilidad_tr3` carga
      sobre ella. (RF-37)
      Hecho cuando: rojo por aserción sobre la base de FLINE y verde con `tests/test_pit_pf_guion.py` y
      `tests/test_interactive_architecture.py` (107:RF-37).
      Hecho en DIG2-RATFAC (22-11): rojo por aserción (rojo_154320) y verde (verde_codigo_154909).
- [x] T57. Rama del devanado con toma en ohmios en el trafo3 con la toma en el punto estrella (corrida de T14 del
      22-11): `tools/pit_pf._impedancia_fija_en_ohmios` corrige las vk y vkr que exporta `_vk_tr3` con itapos = 0.
      (RF-38)
      Hecho cuando: rojo por aserción sobre la base de RATFAC y verde con `tests/test_pit_pf_guion.py` y
      `tests/test_interactive_architecture.py` (107:RF-38).
      Hecho en DIG2-TOMAZ (22-11): rojo por aserción (rojo_195414) y verde (verde_195420).
- [x] T58. Q de la compensación en la nominal de su barra (corrida de T14 del 22-11): `tools/pit_pf.exportar_red`
      escala la Qact de cada `ElmShnt` por (kV de la barra / ushnm)² cuando su nominal propia es otra. (RF-39)
      Hecho cuando: rojo por aserción sobre b5e0c45f y verde con `tests/test_pit_pf_guion.py` (107:RF-39); fuera de
      línea, con la última exportación de T14, las barras fuera de 0,005 p.u. bajan de 81 a 20.
      Hecho en DIG2-USHNM (d8, 23-11): rojo por aserción (N10_SINCODEX/USHNM/rojo_071714.log) y verde; fuera de línea
      DIG_BLOQUE2/T14_pit/ushnm/exp_rf39.json (81 → 20 barras, 20 → 17 ramas).
- [x] T59. Estatismo de los controladores de estación (corrida de T14 del 22-11): `tools/pit_pf._estacion` da a las
      máquinas de un controlador con i_droop 1 y ddroop > 0 la tensión resuelta de su nudo (m:u) como consigna, marcada
      `estatismo_aproximado`. (RF-40)
      Hecho cuando: rojo por aserción sobre b5e0c45f + DIG2-USHNM y verde con `tests/test_pit_pf_guion.py`
      (107:RF-40); fuera de línea, las barras fuera de 0,005 p.u. bajan de 20 a 12.
      Hecho en DIG2-STADROOP (d8, 23-11): rojo por aserción (N10_SINCODEX/USHNM/rojo_stadroop_072445.log) y verde;
      fuera de línea DIG_BLOQUE2/T14_pit/ushnm/exp_rf40.json (12 barras y 13 ramas fuera).
- [x] T60. SVC en control de Q por su controlador de estación (corrida de T14 del 22-11): `tools/pit_pf.exportar_red`
      busca el controlador de cada `ElmSvs` (c_pstac o psym de los `ElmStactrl`) y, con i_ctrl 1, lo exporta PQ con
      −m:Q. (RF-41)
      Hecho cuando: rojo por aserción sobre el código de T59 y verde con `tests/test_pit_pf_guion.py` (107:RF-41);
      fuera de línea, las barras fuera de 0,005 p.u. bajan de 12 a 6.
      Hecho en DIG2-SVCQ (d8, 23-11): rojo por aserción (N10_SINCODEX/USHNM/rojo_svcq_073257.log) y verde; fuera de
      línea DIG_BLOQUE2/T14_pit/ushnm/exp_rf41_-1.json (6 barras y 11 ramas fuera; HORNO ACER 33 0,9819 frente a
      0,982).
- [x] T61. La compensación por su admitancia resuelta (corrida de T14 del 22-11): `tools/pit_pf.exportar_red` da a
      cada `ElmShnt` −m:Q/u² cuando el flujo está hecho. (RF-42)
      Hecho cuando: rojo por aserción sobre el código de T60 y verde con `tests/test_pit_pf_guion.py` (107:RF-42);
      fuera de línea, las barras fuera de 0,005 p.u. bajan de 6 a 3.
      Hecho en DIG2-SHNTY (d8, 23-11): rojo por aserción (N10_SINCODEX/USHNM/rojo_shnty_081202.log) y verde; fuera de
      línea DIG_BLOQUE2/T14_pit/ushnm/exp_rf42.json (3 barras y 9 ramas fuera).
- [x] T62. La exportación calcula el flujo antes de leer la red, y el SVC no sale con límites inventados (corrida de T14
      del 24-11). (RF-43)
      Hecho cuando: `tests/test_pit_pf_guion.py` (107:RF-43) en verde, con rojo por aserción en la base.
      Hecho el 2026-11-24 (d8): rojo en 92cfe1db (2 failed: los límites salían [0, 50] y sin aviso),
      D:/csg/PM_IMPL/N12/107_T14/rojo.log; verde, 54 passed, D:/csg/PM_IMPL/N12/107_T14/verde.log; en DIgSILENT, de 5 212
      barras fuera de tolerancia a 3 (T14).

### El PIT año a año (2026-12-05, RF-44 a RF-51)

- [x] T63. Estudio por años del PIT con el motor abierto (`adaptadores/pit/por_anio.py`): los años y el horizonte del
      registro (`norma.anios_de_programacion` y `anios_de_alternativas`; sin su regla, error que la nombra); la demanda
      de diagnóstico por SET y año (`agregar_demanda`, con las cargas nuevas acumuladas) y la regulatoria al lado
      (F-112 de `demanda_cadena.cadena_regulatoria`) con su diferencia en %; los tres casos de cada año («Sin
      proyecto» y «Cargas nuevas» sin obras, «Con proyecto» con las heredadas); la búsqueda de obras solo para lo que
      no cumple, elegida por valor presente con `alternativas.evaluar` en el horizonte de la norma; la definitiva
      cuando la corta deja de aguantar; el año de entrada en cada cambio, que leen `programa.programar` y
      `unifilar.ingresos_de`; y la tabla obra → año → caso y escenario. `diagnosticar` acepta años ya resueltos
      (`anios_resueltos`). (RF-44 a RF-51, RF-11)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -rfs tests/test_pit_por_anio.py` en verde con los perfiles A y
      B: los años salen del registro (dos registros con años distintos dan años distintos, y sin la regla el error la
      nombra); una obra que entra en el año 2 está en el «Con proyecto» de los años 2 en adelante y no en el 1, ni en
      «Sin proyecto» ni en «Cargas nuevas»; la demanda de cada año es la del estudio PIT, con la regulatoria aparte; la
      corta que deja de aguantar da paso a la definitiva; y `por_anio.py` no lleva valores de un área
      (`tools/comprobar_entrega.valores_fijos`). Más `tests/test_inventario.py` y `tests/test_trazabilidad_specs.py`.
- [x] T64. Conectar el estudio por años con el motor de la 030 y con la salida: cuando la rama
      `feat/030-casos-por-anio-corto-plazo` publique su commit, `por_anio.py` usa su regla de herencia
      (`pide_corto_plazo.obras_hasta`) y su nombre de casos (`NOMBRE_DEL_CASO`) en lugar de los suyos; `armado` escribe
      `estudio_por_anios.json` y la tabla de obras en el expediente; `tools/pit_pf.py` recibe en su plan los casos y
      escenarios de cada año en «PIT/Año NN» con las variaciones de las obras heredadas, como hace `tools/pide_pf.py`
      con `corto_plazo`; y la ruta `/api/pit/expediente` acepta `por_anios`. (RF-44, RF-49, RF-50)
      Hecho cuando: `tests/test_pit_por_anio.py`, `tests/test_pit_armado.py`, `tests/test_pit_pf_guion.py` (con el
      doble `tests/fake_pf.py`: una carpeta por año con sus tres casos y escenarios) y `tests/test_pit_web.py` en verde.
      Hecho (2026-12-09): `por_anio.py` usa `obras_hasta` y `NOMBRE_DEL_CASO` de la 030 (`variaciones_del_anio`) y da el
      plan de DIgSILENT (`plan_digsilent_por_anios`); `armado` escribe `estudio_por_anios.json` y `obras_por_anio.xlsx`
      (obras por año y casos por año); `tools/pit_pf.py` arma con `casos_por_anios` «PIT/Año NN» con los tres casos y
      escenarios de cada año y las variaciones heredadas, y deja el caso activo como estaba; `/api/pit/expediente`
      acepta `por_anios` y `cargas_nuevas`. Evidencia (09-12, rama `tarea/0912-pit_cierre`): `tests/test_pit_por_anio.py`,
      `test_pit_armado.py`, `test_pit_pf_guion.py`, `test_pit_web.py`, `test_pit_pfd.py` y `test_pit_pfd_web.py`:
      147 passed in 97.81s, sin omitidas.
- [ ] T65. [DIgSILENT] Corrida real del PIT por años sobre una **copia** del proyecto de transmisión del área del
      primer caso, desde la web: los años del registro, la demanda del estudio PIT de cada año, la escalera año a año
      y una carpeta por año con sus tres casos y escenarios. (RF-44 a RF-51)
      Hecho cuando: la evidencia (informe y registro) queda fuera de git con su huella; en DIgSILENT cada año tiene sus
      tres casos, el «Con proyecto» de cada año lleva solo las obras con año de entrada hasta él, y la tabla obra → año
      → caso y escenario del informe coincide con lo creado en el proyecto.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente del PIT por años
      sobre una copia. Falta.
      Relectura (09-12): en los registros de la web real del 06 al 09-12 no hay ninguna petición del PIT; el único rastro
      del PIT por años es el parche de código del 05-12 (`wt_pit_por_anio`). Falta (09-12): la corrida del PIT por años
      desde la web sobre una copia del proyecto de transmisión, tras T64.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún informe del PIT por años en los
      registros ni en los antecedentes. No se cierra.

## El procedimiento de la Norma Tarifas desde la biblioteca normativa (2026-12-06, RF-52 a RF-60)

- [x] T66. La Norma Tarifas en la biblioteca normativa: `tools/registro_norma_tarifas.py` y los ficheros
      `config/normativa/rcd_217_2013_articulos.json`, `rcd_018_2018_articulos.json` y `rcd_242_2021_articulos.json`
      (artículo por artículo, con su texto literal, página, líneas y modificatorias), más la secuencia del num. 5.9, la
      duración del num. 5.7.6, el año 1 (nota 3 del F-121), el periodo del plan (art. 1 de la RCD 112-2024) y el
      catálogo de Áreas de Demanda (IT 565-2024-GRT, con la RCD 081-2021 como pendiente con nombre);
      `cargar_biblioteca(bases=…)`. (RF-52, RF-59)
      Hecho cuando: `tests/test_pit_procedimiento.py` (RF-52, RF-59), `tests/test_registro_normativo.py` y
      `tests/test_biblioteca_normativa.py` en verde; el generador sin `--escribir` no cambia ninguna regla.
- [x] T67. Backend del procedimiento: `adaptadores/pit/procedimiento.py` y `rutas_pit.py` con
      `GET /api/pit/procedimiento`, `/api/pit/areas` con el catálogo y el área deducida del F-100, y diagnóstico y
      expediente con los años y el periodo de la norma y la demanda del F-100 (`fuente_f100`). (RF-52 a RF-58)
      Hecho cuando: `tests/test_pit_procedimiento.py` y `tests/test_pit_web.py` en verde, y las pruebas nuevas fallan por
      aserción con el código de ee217769 (registro en la carpeta de entrega).
- [x] T68. Frontend de «Estudio PIT»: el selector de áreas con el motivo y cómo declararla, periodo y años en listas de
      la norma, el «Libro de demanda F-100» (`ElegirFuente clase="pit"`) y el panel «Procedimiento de la norma» con el
      estado de cada paso; las entradas manuales siguen, plegadas. (RF-53, RF-55, RF-58)
      Hecho cuando: en `frontend/`, `npm test`, `npx tsc --noEmit -p .`, `npm run lint` y `npm run build` en verde, con
      `/api/pit/procedimiento` en la matriz de `frontend/test/pitPanel.test.mjs` y el contrato regenerado
      (`tools/generar_contrato_api.py`).
- [x] T69. El asistente con la Norma Tarifas: las reglas `pit.norma_tarifas.*` en el corpus, y la respuesta a «¿Cómo
      se elabora el PIT según la normativa vigente?» con las etapas de `pit.plan.secuencia` en su orden y la cita de
      cada numeral (`corpus_normativo.procedimiento_de`, `indice.responder`). Sin tocar modelos ni entrenar. (RF-60)
      Hecho cuando: `tests/test_pit_procedimiento.py` (RF-60) y las pruebas del asistente afectadas
      (`tests/test_asistente_026_normativa.py`, `tests/test_metodologia_agentes.py`) en verde.
      Evidencia (T66 a T69, 2026-12-06, rama `norma/pit-0612` sobre ee217769): las 8 pruebas de `tests/test_pit_procedimiento.py` fallan por aserción con el código de ee217769 y pasan después (la de `CSG_PIT_F100`, con un F-100 publicado); registros `rojo_ee217769.log`, `verde.log`, `vecinas.log` y `frontend_*.log` en `datos/registros/puertas/puertas_0612/norma/pit/`, fuera de git.

Ampliación del 2026-12-06: el motor abierto por capacidad (orden del usuario: «los motores de código abierto no están
operativos y se supone que ellos también calculan»). Registros en
`<repositorio>/datos/registros/puertas/puertas_0612/norma/motores/`. Numeradas desde T70 porque otra rama amplía la
107 en paralelo hasta T69.

- [x] T70. Cortocircuito IEC 60909 con pandapower (`red_pandapower.cortocircuito`, `faltan_para_cortocircuito`,
      `ResultadoCortocircuito`): Ik″ máxima trifásica con cmax y K_T, cada red externa con su S″kQ y su R/X (R = 0,1·X
      sin dato, con aviso), y `no_disponible` con lo que falta si la red no trae la S″k. (RF-61, RF-62, RF-63)
      Hecho cuando: `pytest tests/test_pit_motores.py` en verde con la Ik″ calculada a mano al 0,5 % (test_107_rf61),
      con su rojo por aserción (rojo.log) y el verde (verde.log).
- [x] T71. La matriz de capacidades: cortocircuito abierto `completo`, `flujo_desequilibrado` declarado (no disponible en
      la red del área, OpenDSS en el gemelo de distribución, 082:RF-99) y la celda «abierto» del cortocircuito en
      `dominio/matriz_estudios.py` con la evidencia de la 107. (RF-64)
      Hecho cuando: `tests/test_pit_motores.py`, `tests/test_pit_web.py` y `tests/test_matriz_estudios.py` en verde.
- [x] T72. `tools/pit_pf.py` exporta `snss` y `rntxn` de cada `ElmXnet` como `s_sc_max_mva` y `rx_max`, y el libro de la
      red los acepta como opcionales. (RF-65)
      Hecho cuando: `tests/test_pit_pf_guion.py` en verde con test_107_rf65 (rojo en rojo_rf65.log).
- [ ] T73. [DIgSILENT] La Ik″ de pandapower frente a `ComShc` (IEC 60909, máxima, trifásica) en una **copia** del
      proyecto de transmisión del área del primer caso. (RF-61)
      Hecho cuando: la diferencia por barra queda en el informe, fuera de git, y no pasa del 5 % en las barras con red
      externa de S″k conocida; si pasa, su causa (K_T, R/X o la máquina de referencia sin S″k) queda aquí.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente de `ComShc` frente a
      pandapower. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún informe de `ComShc` frente a
      pandapower. No se cierra.
      Causa (21-12, relectura de `t73_cortocircuito_b.json` del 09-12): `ComShc` sí corrió (código 0), pero la copia
      del AD08 no trae ninguna red externa con S″k: sus fuentes son 242 máquinas síncronas, 85 generadores estáticos y
      12 SVC, y el motor abierto pedía S″k a cada una, así que no comparó ninguna barra. Lo corrige la T112 (RF-238).
      Corrida (21-12, `D:\converter\evidencia_pit_t73_20261221\t73.json`, copia borrada): con la T112 compara 7 079
      barras; mediana del cociente abierto/DIgSILENT 1,03, pero solo 930 dentro del 5 % y 146 de 187 barras con máquina
      fuera (sur: 1,40; La Joya 138 kV 14,6 kA frente a 5,96). Sonda de aportes por máquina (`contribuciones_en`,
      `t73_contrib.json`): en `ComShc` el generador estático inyecta k·In/c (1,81·In con k = 2) igual para cualquier falla, y
      21 de 85 no aportan (STATCOM, SVC PLUS y fotovoltaicas sin generación en el caso). Con esas dos reglas, fuera de
      DIgSILENT (`sens2.py`), 1 119 dentro del 5 % y La Joya 12,8 kA: queda otra causa, en la suma de las fuentes de
      corriente lejanas del motor abierto (sin los estáticos da la mitad de DIgSILENT). Además, 1 134 barras quedan sin
      camino a una fuente en el motor abierto y no en DIgSILENT. Falta: hallar esa causa y volver a comparar. No se cierra.
      Corrida del 21-12 (tarde), copia `CSG_T73_lineas_estaticas` (borrada), evidencia en
      `D:/converter/evidencia_pit_t73_20261221/t73b.json`: las barras sin fuente eran 292 líneas con tipo de torre o por
      tramos que el ámbito dejaba fuera (T113, RF-239); con ellas salen las 1 479 líneas con su impedancia y se comparan
      8 147 barras. Queda el modelo de los generadores estáticos: su Ik″ en DIgSILENT depende del punto de falla
      (CE San Juan aporta 114 A en una falla en La Joya 138 kV y 1 552 A en una falla cercana; Wayra II, 94 y 1 128), así
      que no es una fuente de corriente k·In y tampoco basta una lectura en una sola falla: con esa lectura la mediana de
      diferencia fue 0,38. Sin DIgSILENT, con la corriente de cada estática en la falla lejana, 6 634 de 8 137 barras
      quedan dentro del 10 %. Falta: leer en DIgSILENT el modelo de cortocircuito de cada ElmGenstat y modelarlo igual
      en el motor abierto. No se cierra.
- [x] T112. Las máquinas como fuentes del cortocircuito del motor abierto. (RF-238)
      Hecho cuando: `pytest -q tests/test_pit_motores.py -k rf238` en verde, con la Ik″ de una máquina igual al 1 % que
      IEC 60909-0 hecha a mano (ec. 17 y 18, con K_G).
- [x] T113. Las líneas con tipo de torre o por tramos, con la impedancia del elemento. (RF-239)
      Hecho cuando: `pytest -q tests/test_pit_pf_guion.py tests/test_pit_ambito.py -k rf239` en verde.
      Cerrada el 2026-12-21: la sonda del 21-12 en una copia del área (borrada) leyó las 292 líneas sin «rline»
      (92 TypTow, 1 TypGeo, 3 TypCabsys, 196 sin tipo, 68 con tramos): todas con R1, X1, B1, Unom e Inom_a y un solo
      circuito. Con ellas, 288 entran en la red y las barras casi sin corriente bajan de 504 a 5.
- [x] T114. La copia de trabajo de un modelo de nombre largo cabe en 40 caracteres y se lee por el nombre que quedó.
      (RF-240)
      Hecho cuando: `pytest -q tests/test_pit_pfd.py tests/test_carpeta_pf.py -k rf240` en verde, y en rojo con el
      código anterior.
      Cerrada el 2026-12-22: el análisis de la fijación vigente del AD08 desde la web de prueba cayó con «No se
      encontró el proyecto '…AD0_b941f1045a_csg'» (41 caracteres); las dos pruebas fallaban sin el arreglo y pasan con él.

## Toda la Norma Tarifas, unidad por unidad (2026-12-08)

- [x] T74. La matriz `config/cobertura_normativa/pit.json` sobre el registro de RF-59 y su comprobación. (RF-66)
      Hecho cuando: `pytest -q tests/test_cobertura_normativa.py` en verde.
      Cerrada el 2026-12-08: 23 pruebas en verde. 380 unidades (con los numerales de las modificatorias): 32
      cubiertas, 132 parciales, 149 que faltan (T75 a T79) y 67 informativas.
- [x] T75. La demanda en el expediente (arts. 6 a 9, F-101 a F-124): `armar_expediente` llama a los cálculos de la
      demanda que hoy solo usan las pruebas; proyección de ventas a 30 años con modelos tendenciales y econométricos
      (ecuación, r², t, F, autocorrelación, normalidad, heterocedasticidad); validación de las demandas incorporadas con
      su sustento; capacidad declarada de los generadores; cuadrícula de 1 km² cada año con la ubicación de las SET; el
      libro F-100. (RF-66)
      Hecho cuando: las filas de esos artículos y formatos pasan a «cubierto».
      Avance (2026-12-08, cob2-pit-A): el Año Representativo del art. 3.1 con su cita (RF-77); la proyección de las
      ventas con los modelos tendenciales y econométricos, sus pruebas t, F, Durbin-Watson, Jarque-Bera y
      Breusch-Pagan, los atípicos solo con su causa y las ventas por sistema y nivel de los años 0 a 30 (RF-78 a RF-81,
      `demanda_proyeccion.py`, `tests/test_pit_proyeccion_ventas.py`); `armar_expediente` encadena la demanda que
      declara el área (`pit.areas[].demanda`) y llena F-101 a F-122 con su sustento (RF-82, `demanda_expediente.py`,
      `tests/test_pit_expediente_demanda.py`). Queda: la etapa 4 del art. 8 (ubicación de las SET), el FE frente al
      1+%p (8.1.2.d y 8.1.3), los totales de F-119 a F-122 (8.1.2.f), el Código Barra de Osinergmin (F-102), el pie
      del F-108, el sustento de encuestas y solicitudes (F-113, F-114, F-116), F-123 y F-124, la generación (7.x,
      9.1.x), el Área 15 (8.1.5), 6.2.7, 6.2.8, 8.1.2.c y el libro F-100 (de T79).
      Avance (2026-12-08, cob3-pit-A): todas sus filas cubiertas (la casilla la marca el integrador con el README). Los precios de la Barra de Referencia y las demandas nuevas reconocidas
      de la resolución de Precios en Barra que carga el operador, con su página y la huella del PDF, y la validación
      de las demandas nuevas del estudio (RF-83, `precios_barra.py`); el factor literal (1 + %p) del 8.1.3 en la cadena
      y en el F-115 (RF-84); el código de barra del F-102, el ajuste final del F-108, el sustento de F-113, F-114 y
      F-116 y las demandas incorporadas del 6.2.8 (RF-85); los totales por nivel de F-120 a F-122 y el Área 15 (RF-86);
      la densidad de 1 km² de cada año igual al F-120 con los radios de las SET (RF-87); la generación declarada con su
      sustento, la capacidad requerida y la asignación compartida, y el F-124 desde ella (RF-88); la concesión del
      6.2.7 en el armado (RF-89). Código en `demanda_norma.py` y las reglas citadas en
      `config/normativa/rcd_217_2013_planeamiento.json`; pruebas en `tests/test_pit_demanda_norma.py` y
      `tests/test_pit_precios_barra.py`. Las 21 filas de T75 de `config/cobertura_normativa/pit.json`, «cubierto».
- [x] T76. Alternativas y su evaluación (arts. 3.17, 3.18, 3.26, 5.7.4, 5.9, 10 a 12; F-201 a F-212): el valor presente
      descontado por el año real (hoy por la posición en la lista); las pérdidas valorizadas en el costo total, con su
      precio y sus horas en el registro; el SEA; la red de MT en la evaluación; sección óptima a 30 años; configuración
      de barras; rotación de transformadores; un Módulo Estándar como mínimo; las obras del Plan de Transmisión; F-201 a
      F-212 mapeados y el F-212 en el flujo. (RF-66, RF-67 a RF-72)
      Hecho cuando: las filas de esos numerales y formatos pasan a «cubierto».
      Avance (2026-12-08, cob-pit-T76): hecho el VP por el año real; el flujo de todos los años del horizonte con
      demanda, los intermedios sin ella interpolados y los que faltan nombrados (RF-67 a RF-69); las pérdidas como
      diferencia con el año 1 sin instalación, en potencia y energía, con el factor de pérdidas del art. 21.2 del
      registro, el factor de carga de la proyección (21.3) o del área, y los precios de la Barra de Referencia que
      declara el área, no constantes del registro (RF-70, RF-71); el F-205 mapeado y llenado desde el expediente
      (RF-72), en `tests/test_pit_horizonte_perdidas.py`. Queda: el SEA, la red de MT, la sección óptima (F-207), la
      configuración de barras, la rotación, el Módulo Estándar mínimo, el Plan de Transmisión, las pérdidas con la
      demanda coincidente con el SEIN (3.18), F-201 a F-204, F-206 y F-209 a F-211, y el F-212 en el expediente.
      Avance (2026-12-08, cob2-pit-A): el cumplimiento de cada alternativa en cada año del horizonte, en el caso base y
      en el N-1, fuera de la comparación la que incumple (RF-73, art. 5.9.3); las pérdidas con la demanda coincidente
      con el SEIN del F-122 (RF-74, 3.18); el F-212 (RF-75) y el F-208 (RF-76) en el expediente. Queda lo demás de la
      lista anterior: el SEA, la red de MT, la sección óptima (F-207), la configuración de barras, la rotación, el
      Módulo Estándar mínimo, el Plan de Transmisión, los precios en barra de la resolución de Precios en Barra (no
      está en la biblioteca normativa) y F-201 a F-204, F-206, F-209 a F-211.
      Avance (2026-12-08, cob3-pit-A): todas sus filas cubiertas (la casilla la marca el integrador con el README). El planeamiento de los arts. 10 a 12 con su regla citada
      (`planeamiento.py`, RF-150 a RF-157): años y programa desde el objetivo del año 30, el SEA, el periodo y las obras
      del Plan de Transmisión, las bajas, los tramos con un Módulo Estándar, el módulo mínimo, las SET fijas, la
      configuración de barras, el orden de las normas, la convergencia, la sección óptima, la cargabilidad no
      coincidente, la capacidad óptima, los alimentadores de MT, las transferencias, la rotación, la compensación, las
      interrupciones, el Área 15, la redundancia, los sistemas críticos y la seguridad pública; y F-201 a F-204, F-206,
      F-207 y F-209 a F-211 celda a celda en su plantilla, desde el programa de la elegida y lo que declara el área
      (`formatos_obras.py`, RF-158). Pruebas en `tests/test_pit_planeamiento.py` y `tests/test_pit_formatos_obras.py`.
      Las 41 filas de T76 de `config/cobertura_normativa/pit.json`, «cubierto».
      En el flujo (2026-12-09): `por_anio.estudiar_por_anios` aplica las bajas declaradas del área desde su año
      (`aplicar_bajas`), fija el horizonte objetivo con `anios_del_estudio` y descarta la alternativa sin Módulo
      Estándar (`validar_modulo_minimo`); `armado` valida el módulo mínimo de la elegida y calcula el F-201
      (`capacidad_optima_set`) y el F-207 (`seccion_optima`) con el `dimensionamiento` que el área declara. Pruebas:
      `tests/test_pit_por_anio.py -k "rf150 or rf151 or rf152"` y `tests/test_pit_armado.py -k "rf154 or rf151"`.
- [x] T77. Tipo de sistema, asignación de pago y costos (arts. 3, 4, 13 a 18; F-301 a F-306, F-401): el tipo de sistema
      de cada elemento; la conformación del SER; los porcentajes de asignación de pago; prorrateo de obras comunes,
      centro de control y telecomunicaciones; desagregación nacional, extranjera, aluminio y cobre; inversión
      incremental; COyM por elemento, titular, nivel y año, marcado MN. (RF-66)
      Hecho cuando: las filas de esos artículos y formatos pasan a «cubierto».
      Avance (2026-12-08, cob2-pit-B): hecho en `dominio/pit/tarifas.py` y `adaptadores/pit/estudio_tarifas.py`, con
      las reglas de `config/normativa/rcd_217_2013_tarifas.json` citadas de la copia oficial: el tipo de sistema del
      art. 4 (RF-90), el SER por tipo y del Área (RF-91), lo exclusivo y las SED fuera (RF-92), la asignación de pago
      (RF-93), el Módulo Estándar a nuevo e incremental (RF-94), el FAXC de las reasignadas (RF-95), el prorrateo, la
      desagregación MN/ME/Al/Cu, la doble terna y la subterránea (RF-96), el COyM sin SSTD, nacional y sumado (RF-97),
      y F-301 a F-306 y F-401 escritos celda a celda en su plantilla oficial (`adaptadores/pit/formatos_tarifas.py`,
      con sus zonas en `config/pit_mapeo_formatos.json`, registrados en `llenado.MAPEADORES` y llamados desde
      `armar_expediente`; RF-108), en `tests/test_pit_tarifas.py`; el nivel de tensión es el del 29.2 (69 kV es AT).
      La condición de Usuario Libre del 3.31 (2026-12-08, cob3-pit-B): el rango de máxima demanda del art. 3 del DS
      022-2009-EM en `config/normativa/ds_022_2009_em.json` (`tools/normativa/generar_usuarios_libres.py`, desde la
      copia oficial de Osinergmin actualizada al 28-09-2015, con su huella), aplicado en
      `usuarios_libres.usuarios_del_perfil` (RF-160), en `tests/test_pit_usuarios_libres.py`.
- [x] T78. El estudio de Tarifas y Compensaciones (arts. 3.4, 3.5, 3.13, 3.15, 5.10, 5.11, 19 a 28, 41 a 45; F-501 a
      F-523): FPMd, FPMdP y FPMdE; ingreso tarifario; energía mensual y su valor presente; CMA por elemento y su
      actualización, bajas y tipo de cambio; peaje unitario y acumulado; compensación mensual; fórmulas de
      actualización. (RF-66)
      Hecho cuando: las filas de esos artículos y formatos pasan a «cubierto».
      Avance (2026-12-08, cob2-pit-B): hecho en `dominio/pit/tarifas.py` y `adaptadores/pit/estudio_tarifas.py`: el
      sistema equivalente, sus exclusiones y la ponderación de los FPMd (RF-98), FPMdP y FPMdE (RF-99), el ingreso
      tarifario (RF-100), la energía mensual y su VP (RF-101), el CMA por elemento en US$ y soles (RF-102), su
      actualización, bajas y CMA del Área (RF-103), el peaje unitario y acumulado (RF-104), la compensación mensual
      (RF-105), las fórmulas de actualización (RF-106), el estudio en el orden del Gráfico 2 (RF-107), el contenido de
      F-501 a F-523 y su escritura celda a celda en su plantilla oficial (RF-108) y las pérdidas de cada elemento en el motor
      abierto (RF-109), en `tests/test_pit_tarifas.py`. Los flujos por año que alimentan el estudio los conecta T64;
      sin ellos, cada formato sale con sus huecos nombrados.
- [x] T79. Presentación y modificación del Plan (arts. 5.4 a 5.8, 29 a 40; F-000 a F-003): memoria completa en Word;
      KML/KMZ; salida paginada; todos los libros sobre la plantilla oficial con sus vínculos entre grupos; resumen
      ejecutivo de la modificación; la demanda revisada frente a la vigente; el plazo de puesta en operación; las razones
      del cambio contra el num. VII del art. 139 del RLCE. (RF-66)
      Hecho cuando: las filas de esos artículos y formatos pasan a «cubierto».
      Avance (2026-12-08, cob2-pit-C): RF-110 a RF-125 con su código y `tests/test_pit_presentacion.py`: los seis
      libros oficiales sobre su plantilla con su PDF y `libros.json` (`adaptadores/pit/libros.py`), el enlace del
      Gráfico 2 comprobado y escrito como fórmula, los decimales y los niveles por rango del 29.2, la versión impresa por
      volúmenes foliada (`imprimible.py`), memoria por sección, Word y KMZ (`entrega_estudio.py`), UTM único y planilla
      conforme a obra (art. 31), obras del plan aprobado, SCTPT, POC y CMA de la propuesta (`dominio/pit/presentacion.py`)
      y la modificación con causales, obras en curso, demanda revisada, resumen y aspectos del 5.8.3
      (`modificacion_plan.py`); reglas en `rcd_217_2013_presentacion.json` y `rcd_018_2018_obras_en_curso.json`. 19
      filas pasan a «cubierto». Queda, en «parcial»: el contenido de los formatos de demanda, SER, inversión, COyM y
      tarifas (30.1.2 a 30.1.6, 5.7.5, 5.8.3.d y e, arts. 30 y 32 a 40), que llenan T75 a T78, y los vínculos reales
      entre ellos (30.2), que declaran esos mapeadores.
      Avance (2026-12-08, cob3-pit-C): RF-126 a RF-129 con su código y `tests/test_pit_vinculos.py`: la hoja oficial se
      copia para cada sistema, año o titular (`cuadros.plan_de_formatos` y el guion de `libro_informe`), los formatos del
      Estudio de Tarifas van a sus libros (`armado._con_tarifas`), las celdas derivadas del Gráfico 2 se declaran en los
      mapeadores (`formatos_tarifas`, y en el mapeo con `plantillas._origen_de_columna`) y el armado las vincula
      (`vinculos_formatos.vinculos_del_expediente`), y el CMA de la propuesta es el de `tarifas.cma`. 13 filas pasan a
      «cubierto». Siguen en «parcial», porque su contenido es el de formatos que llena T75 o T76: 30.1.3, art. 37 y
      5.8.3.d (el SER: F-201 a F-207 y F-209 a F-211), 5.7 (su 5.7.4), art. 30 (su 30.1.3), art. 35 (el sustento de
      F-113, F-114 y F-116) y art. 36 (la comprobación del F-123 contra el F-120 y la capacidad del F-124). Los vínculos
      del SER (Información General y Demanda → SER, SER → Inversión y COyM) los declara su mapeador al llenarlo.
      Avance (2026-12-08, cob4-pit-C): RF-130 y RF-131 con su código y `tests/test_pit_vinculos_ser.py`, sobre el SER
      en el armado (RF-158) y el sustento y la densidad de T75 (RF-85, RF-87, RF-88): la demanda del F-204 es la suma
      redondeada de sus barras en el F-120 (`formatos_obras._f204`, fórmula `ROUND(SUM(...),0)` en `libros`), la
      longitud de las líneas del F-301 y del F-305 sale del F-206 (`formatos_tarifas`), con origen opcional, y el
      5.8.3.d pide las pérdidas valoradas de cada alternativa en el F-205 (`modificacion_plan.completar_modificacion`).
      Las 7 filas parciales pasan a «cubierto»; IG → SER y SER → COyM no copian celdas (RF-130).
      Cerrada (2026-12-08, integración de cob3/cob4): todas sus filas de la matriz en «cubierto» con su RF y su prueba.

## El PIT sobre el .pfd de un periodo cargado desde la web (2026-12-09, RF-161 a RF-189)

- [x] T80. El `.pfd` registrado con su huella y el periodo declarado, reemplazable; lo que no es un `.pfd` rechazado;
      el periodo que se elabora y la carpeta del PIT del perfil (`adaptadores/pit/pfd_pit.py`,
      `procedimiento.periodo_que_se_elabora`, `obras_pfd.carpeta_pit_digsilent`). (RF-161 a RF-164)
      Hecho cuando: `tests/test_pit_pfd.py -k "rf161 or rf162 or rf163 or rf164"` en verde, con dos periodos
      declarados para el mismo `.pfd` sintético.
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd.py` (RF-161 a RF-164) en verde.
- [x] T81. En `tools/pit_pf.py`: la copia de trabajo marcada y su borrado, la lectura del modelo, las obras como
      variaciones con su etapa en su fecha y en su carpeta de plan, sin duplicar, sus altas y bajas, los casos por año con
      su hora y su demanda en el escenario, la relectura y la exportación del `.pfd`; la tabla obra → año → variación →
      etapa (`obras_pfd.py`). (RF-165 a RF-171)
      Hecho cuando: `tests/test_pit_pfd.py -k "rf165 or rf166 or rf167 or rf168 or rf169 or rf170 or rf171"` en verde
      con el doble de DIgSILENT (`tests/fake_pf.py`).
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd.py` (RF-165 a RF-171) en verde con `tests/fake_pf.py`.
- [x] T82. La web: `GET/POST /api/pit/pfd`, `/pfd/releer`, `/pfd/elegir`, `/pfd/analizar` y `/pfd/construir` en
      `rutas_pit.py`, con la cola de trabajos y el turno de DIgSILENT; los `.pfd` ya cargados, el F-100 ya cargado con
      su periodo y el aviso, y los pasos con su numeral y estado; el contrato de la API regenerado. (RF-172 a RF-174,
      RF-176, RF-183)
      Hecho cuando: `tests/test_pit_pfd_web.py` y `tests/test_contrato_api.py` en verde.
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd_web.py` (7) y `tests/test_contrato_api.py` en verde.
- [x] T83. La matriz del expediente vigente frente a lo que emite el conversor (`config/pit_entregables.json`,
      `adaptadores/pit/entregables_vigente.py`). (RF-175)
      Hecho cuando: `tests/test_pit_pfd.py -k rf175` en verde, la real con `CSG_PIT_F100` sin hojas fuera del catálogo
      ni piezas incoherentes.
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd.py -k rf175` en verde, la real con `CSG_PIT_F100`: 167 hojas, 42 sí, 11 parcial, 6 no, ninguna fuera del catálogo ni incoherente.
- [x] T84. El análisis del `.pfd` de referencia: estructura, F-121 por caso y regla de construcción
      (`adaptadores/pit/estructura_pfd.py`), con su informe en JSON y Excel; la prueba real con `CSG_PFD_DIAGNOSTICO`,
      registrada en `tools/puerta_calidad.py` y `config/suite_completa.example.json`. (RF-177 a RF-180, RF-184)
      Hecho cuando: `tests/test_pit_pfd.py -k "rf177 or rf178 or rf179 or rf180 or rf184"` en verde, la real sin
      omitir.
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd.py` (RF-177 a RF-180, RF-184) en verde, la real con `CSG_PFD_DIAGNOSTICO` sin omitir.
- [x] T85. La reproducción sobre el `.pfd` base y su comparación con el de referencia (`estructura_pfd.
      plan_de_reproduccion`, `obras_de_la_referencia`, `comparar_estructuras`; `pit_pf.reproducir_estructura`).
      (RF-181, RF-182)
      Hecho cuando: `tests/test_pit_pfd.py -k "rf181 or rf182"` en verde: con el doble de DIgSILENT, la copia
      construida queda con la misma estructura que la referencia sintética y el F-121 en sus cargas por la regla.
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd.py` (RF-181, RF-182) en verde con el doble de DIgSILENT.
- [x] T86. El panel del `.pfd` en el módulo PIT (`frontend/src/features/pit/`): cargar o elegir el `.pfd` con su
      periodo, el F-100 ya cargado, los pasos con su numeral y estado, el resumen del análisis y su descarga, y la
      construcción con su comparación y el `.pfd`. (RF-172, RF-183)
      Hecho cuando: `frontend/test/pitPfd.test.mjs` y `pitPanel.test.mjs` en verde y `npm run build` sin errores.
      Pendiente (2026-12-09): las pruebas en verde (13) y `tsc` sin errores en lo del PIT; `npm run build` cae
      porque el `node_modules` compartido no tiene `@xyflow/react` ni `elkjs` (ajeno a esta tarea).
      Hecho (2026-12-09, rama `tarea/0912-pit_cierre`): con el `node_modules` al día, `npm run build` termina
      («Frontend completo publicado»), `npx tsc --noEmit -p .` sin errores y `node --test test/pitPfd.test.mjs
      test/pitPanel.test.mjs`: 13 pass, 0 fail; el panel muestra además el paso «Espera» y su motivo (RF-204, T92).
- [x] T115. Construir sobre el vigente sin obras vacías ni casos iguales. (RF-187, RF-189, RF-241)
      Hecho cuando: la comparación mira lo que cambia cada variación y las activas de cada caso; los casos conservan las
      suyas; las obras del estudio por años entran con sus altas y bajas; `tests/test_pit_pfd.py` en verde, y con el
      diagnóstico y el F-100 reales.
      Hecho (2026-12-22): con la fijación real, 55 obras quitadas y ninguna repuesta vacía, 80 casos y 3 684 cargas del
      área iguales. La corrida en DIgSILENT es la T87.
- [x] T116. El F-121 vigente sobre el `.pfd` del periodo anterior, con su red del área cortada en la transmisión y sin
      quitarle ninguna obra. (RF-181, RF-242 a RF-245)
      Hecho cuando: cada barra del F-121 tiene su carga o su causa, la red sale del caso de origen y las obras son las del
      estudio por años.
      Hecho (2026-12-23): `tests/test_pit_pfd.py` (RF-242, RF-244), `tests/test_pit_pf_guion.py` (RF-243) y
      `tests/test_pit_escalera_f100.py` (RF-243, RF-245). La corrida en DIgSILENT es la T87.
- [x] T117. La escalera del área real: el año sin solución dice qué falla, la red se arma una vez, el módulo es el de la
      tensión y potencia del equipo, y las obras se juntan paso a paso. (RF-246 a RF-250)
      Hecho cuando: en el área de prueba, cada año tiene conjuntos con su costo y lo que queda sin resolver, por su
      elemento.
      Hecho (2026-12-23): `tests/test_pit_escalera_f100.py`, una prueba por requisito.
- [x] T118. Las tomas automáticas en el motor abierto. (RF-251)
      Hecho cuando: la barra regulada queda en su banda o la toma en su límite, y el exportador lee el control.
      Hecho (2026-12-23): `tests/test_pit_tomas.py`, 10 pruebas; sobre la red real del área, con una banda de ensayo de
      0,99 a 1,01, los 24 transformadores regulados quedan en banda y el flujo pasa de 0,05 a 0,11 s.
- [x] T119. [DIgSILENT] Exportar otra vez la red del área con el control de tomas y recalcular los años con N-1. (RF-243,
      RF-251)
      Hecho cuando: la red trae la regulación que tiene el modelo, y el flujo del caso de origen con el motor abierto se
      compara con el de DIgSILENT, cada diferencia con su causa.
      Hecho (2026-12-23): exportada desde una copia que se borró; 28 de los 45 transformadores traen toma automática. Con
      la demanda del caso de origen (404,9 MW), el motor abierto da la tensión de DIgSILENT en las 209 barras con una
      diferencia máxima de 0,0008 p.u. y no mueve ninguna toma. Los años 2025 a 2029 recalculados con ella.
- [x] T120. Lo que dejaron los PIT anteriores, unido en tres libros: observaciones, clientes y alternativas, con
      `tools/historia_pit.py`. (RF-252 a RF-265)
      Hecho cuando: `tests/test_pit_historia.py` pasa con una prueba por requisito y los tres libros salen de los
      documentos publicados, cada uno con su lista de fuentes.
      Hecho (2026-12-23): 24 pruebas; de los documentos del área 8 y de los informes de todas las áreas salen las
      observaciones de cuatro periodos, las alternativas y los clientes desde 2010, con el total de cada año cuadrado contra
      el F-100 que manda (diferencia de hasta 1,2 MW en 2022-2029).
- [x] T121. La red de partida declarada con su documento y contrastada con el F-202. (RF-266 a RF-271)
      Hecho cuando: con el modelo del periodo anterior y el F-202 vigente, el contraste señala cada SET cuya potencia
      cambió, y las obras declaradas entran en su año.
      Hecho (2026-12-23): `tests/test_pit_red_partida.py` (9 pruebas) y la ruta en `tests/test_pit_web.py`. El modelo
      anterior solo converge con el 80 % de la demanda de 2025; con las obras declaradas, con el 100 %. Con lo real,
      el contraste separa las SET iguales de las distintas sin que nadie las dicte; de paso corrige el lector del F-202
      (042:RF-159): «NUEVA SET …» y un nombre en la segunda fila de su bloque se sumaban a la SET de arriba.
- [x] T122. El N-1 repartido entre procesos, cada estado diagnosticado una vez, la cancelación dentro del año y la
      barra sin demanda que no cuenta. (RF-272 a RF-274)
      Hecho cuando: `tests/test_pit_por_anio.py` pasa con el reparto igual a la serie, la caída a serie dicha y la
      cancelación a mitad de un año; y en la red real el reparto da lo mismo que en serie.
      Hecho (2026-12-23): 17 pruebas; en el área real, siete contingencias en 20 s donde en serie tardaban 40, con el mismo resultado.
- [x] T123. El criterio N-1 que declara el estudio, con su sustento, y la obra sobre el elemento que falla. (RF-275, RF-276)
      Hecho cuando: sin declaración nada cambia; con ella el N-1 saca solo lo declarado, con su límite, y sin documento ni
      página se rechaza; y la falla de una línea radial propone su otra terna.
      Hecho (2026-12-23): tres pruebas en `tests/test_pit_por_anio.py`.
- [x] T124. Los transformadores en paralelo: tomas juntas y una obra por grupo. (RF-277, RF-278)
      Hecho cuando: dos transformadores en paralelo acaban en la misma toma cuando se mueve de una en una, y la escalera
      propone uno por grupo y paso.
      Hecho (2026-12-23): dos pruebas en `tests/test_pit_por_anio.py`; en la red real, una SET pasó de tomas −5 y 0 a −3 y −3.
- [x] T154. Los formatos de inversión y COyM del plan salen llenos, y las líneas con su costo entero. (RF-348 a RF-353)
      Hecho cuando: `pytest tests/test_pit_formatos_inversion.py tests/test_pit_tarifas.py tests/test_pit_armado.py` en verde y, en la
      red real, el F-306 acumula la inversión del plan elegido y el F-401 la suma de su COyM.
      Hecho (2026-12-27): en la red real el F-306 acumula la inversión del plan al céntimo y el F-401 la suma de su COyM; las líneas
      suben un 19 % y el plan elegido no cambia al revalorar los mismos planes. F-303 y F-304 salen como pendientes, sin datos.
- [x] T155. El F-202 y el F-203 desde la red, la demanda por barra y las obras del plan elegido, y el F-204 con los alimentadores
      declarados. (RF-352, RF-354 a RF-362)
      Hecho cuando: `pytest tests/test_pit_carga_sets.py` en verde y, en el área real, el F-202 y el F-203 salen con cifras y el
      factor de uso de cada devanado coincide con su demanda entre su potencia, también en los años en que entra una obra. El F-204
      sale con los alimentadores que declare el área y, sin ellos, como pendiente.
      Hecho (2026-12-28): 8 pruebas; en el área real, los 4 783 factores de uso escritos en los dos libros coinciden con su demanda
      entre su potencia y no hay celdas con error. El área aún no declara sus alimentadores: el F-204 sale como pendiente.
- [x] T156. El estudio juzga los transformadores con la demanda no coincidente y admite los traslados de carga en media tensión.
      (RF-155, RF-361, RF-363)
      Hecho cuando: en el área real el plan elegido no deja ningún transformador pasado de su potencia con la no coincidente en los
      años del plan, y cada traslado de carga dice de qué documento sale.
      Hecho (2026-12-28): en el área real, el plan elegido cumple los siete años y, recalculado aparte con la no coincidente, ningún
      transformador pasa de su potencia de 2025 a 2034; los dos traslados citan la hoja y la fila del F-203. En otro plan, no
      elegido, uno pasa un 1 % y un 2 % en dos años que el estudio no evalúa: lo dice el RF-361.
- [x] T157. El Excel que abre el conversor termina con su orden. (RF-364)
      Hecho cuando: `pytest tests/test_libro_informe.py` en verde y, con Excel de verdad, no queda ningún proceso nuevo, ni al fallar.
      Hecho (2026-12-28): soltar las referencias no bastaba (en una corrida larga quedó uno sin libros); la orden termina por su
      identificador solo el Excel que ella abrió. Con Excel de verdad, cero procesos al acabar bien, al fallar y al no cerrarse.
- [x] T152. Las explicativas del F-104 desde los libros del INEI, y los años escritos como fórmula. (RF-336 a RF-340)
      Hecho cuando: `pytest tests/test_pit_exogenas_area.py` en verde y, con los libros reales, los años ya cerrados salen iguales a los
      del F-100 publicado.
      Hecho (2026-12-27): 5 pruebas; con los libros que publica hoy el INEI, 2023 y 2024 salen iguales a un F-100 publicado en PBI,
      población y tarifa (menos de 0,001 %), y 2025 en población y tarifa; su PBI baja 0,28 % porque el INEI lo actualizó después.
- [x] T153. Las barras del F-100 salen de la estructura y del formato, y las que faltan se añaden. (RF-343 a RF-347)
      Hecho cuando: `pytest tests/test_pit_f100_barras.py` en verde y, con el libro real, todas las cargas nuevas suman en el F-121.
      Hecho (2026-12-27): con el libro real, tres barras nuevas y las 113 cargas suman en el F-121, sin errores de cálculo.
- [x] T151. El F-113 con el bloque de cargas nuevas entero: cronograma, reserva, código de barra y las que faltan. (RF-332 a RF-335, RF-341, RF-342)
      Hecho cuando: `pytest tests/test_pit_f100_actualizar.py tests/test_pit_f100_usuarios.py` en verde y, con el libro real, todas
      las cargas válidas suman en el F-121.
      Hecho (2026-12-27): las 113 cargas (105,5 MW) con su barra, su cronograma y sus factores; ninguna queda fuera de los totales.
- [x] T150. El F-100 se actualiza sin borrar lo ya publicado del mismo año. (RF-330, RF-331)
      Hecho cuando: `pytest tests/test_pit_f100_actualizar.py tests/test_pit_f100_periodo.py` en verde y, con las fuentes reales, el
      F-121 y el F-122 salen sin errores de cálculo.
      Hecho (2026-12-27): el F-121 y el F-122 de 2025 salen sin errores y su año base cuadra con el publicado (558,1 MW).
- [ ] T149. El F-100 publicado como libro de demanda del expediente, y un aviso por causa. (RF-328, RF-329)
      Hecho cuando: `pytest tests/test_pit_expediente_demanda.py tests/test_pit_hojas_vigente.py tests/test_pit_unifilar.py` en verde
      y, en el área real, ningún formato de demanda sale como plantilla.
- [ ] T148. Ningún año «no converge» por el punto de partida ni por faltarle la red de su año. (RF-326, RF-327)
      Hecho cuando: `pytest tests/test_pit_tomas.py tests/test_pit_comparacion_planes.py` en verde y, en la red real, el F-212
      converge en los años 1 a 30.
- [ ] T147. Los planes del estudio por años dan la comparación, el programa y los formatos de obras, y el expediente propone sus
      volúmenes. (RF-323 a RF-325)
      Hecho cuando: `pytest tests/test_pit_comparacion_planes.py` en verde y, en la red real, el expediente sale como estudio, con
      su programa y sin documentos fuera de volumen.
- [ ] T146. El plan vigente con solución en todos los años, su COyM entero y completado hasta cumplir. (RF-320 a RF-322)
      Hecho cuando: `pytest tests/test_pit_tomas.py tests/test_pit_plan_vigente.py` en verde y, en la red real, el plan vigente
      completado sale con su valor presente junto al elegido.
- [ ] T145. El enlace cerrado también en el plan que gana sin cerrarlo, completado y mejorado. (RF-319)
      Hecho cuando: `pytest tests/test_pit_planes.py` en verde y, en la red real, el expediente trae ese plan con su valor.
- [ ] T144. El enlace abierto o cerrado, comparado por valor presente. (RF-318)
      Hecho cuando: `pytest tests/test_pit_planes.py` en verde y, en la red real, el expediente trae los dos planes con su valor.
- [ ] T143. La reserva compartida de transformadores, calculada por el conversor. (RF-313 a RF-317)
      Hecho cuando: `pytest tests/test_pit_reserva_calculada.py` en verde y, en la red real, el expediente trae la potencia no
      servida de cada transformador y las reservas que convienen.
- [ ] T142. El plan vigente, estudiado en la red del área como referencia de las alternativas. (RF-308 a RF-312)
      Hecho cuando: `pytest tests/test_pit_plan_vigente.py` en verde y, en la red real, el plan vigente sale con sus años, su
      inversión y sus pérdidas junto a las alternativas.
- [x] T141. Las alternativas que la mejora iguala conservan su plan propio. (RF-307)
      Hecho cuando: `pytest tests/test_pit_planes.py` en verde.
- [x] T140. El calendario de obras del plan, decidido de una vez. (RF-306)
      Hecho cuando: `pytest tests/test_pit_calendario_obras.py` en verde y, en la red real, el plan elegido no cuesta más que
      el mejor hallado en los ensayos.
      Hecho (2026-12-26): 32 pruebas; en la red real, 10,33 M USD de valor presente frente a 10,82 M de partida y 10,37 M del
      mejor hallado a mano, con los siete años comprobados y 274 comprobaciones.
- [x] T139. El N-1 por la demanda que el enlace entrega. (RF-305)
      Hecho cuando: `pytest tests/test_pit_norma.py` en verde.
- [x] T138. La obra que sobró un año, en lugar de otra del plan. (RF-304)
      Hecho cuando: `pytest tests/test_pit_mejora_plan.py` en verde.
- [x] T137. La consigna, la toma o el banco que cubre lo poco que falta de tensión. (RF-303)
      Hecho cuando: `pytest tests/test_pit_mejora_plan.py` en verde.
- [x] T136. El plan completo, mejorado sin sacar ningún año de norma. (RF-302)
      Hecho cuando: `pytest tests/test_pit_mejora_plan.py` en verde.
- [x] T135. Las tomas que no convergen vuelven a la última solución. (RF-301)
      Hecho cuando: `pytest tests/test_pit_tomas.py` en verde.
- [x] T134. Un transformador del tamaño del horizonte en lugar de varios iguales. (RF-300)
      Hecho cuando: `pytest tests/test_pit_unidad_unica.py` en verde.
- [x] T133. Cerrar un enlace existente antes de comprar por tensión. (RF-299)
      Hecho cuando: `pytest tests/test_pit_set_nueva.py` en verde.
- [x] T132. Los planes completos y su elección por valor presente. (RF-296, RF-297, RF-298)
      Hecho cuando: `pytest tests/test_pit_planes.py` en verde.
- [x] T131. Las pérdidas en la elección de la obra de cada año. (RF-294, RF-295)
      Hecho cuando: `pytest tests/test_pit_precios_barra.py tests/test_pit_horizonte_perdidas.py` en verde.
- [x] T130. La poda de obras se para en la primera violación y el avance dice el año. (RF-293)
      Hecho cuando: `pytest tests/test_pit_por_anio.py` en verde.
- [ ] T129. [DIgSILENT] La SET nueva del estudio en el proyecto del PIT. (RF-292)
      Hecho cuando: los casos del año de la obra convergen con la SET nueva y su carga, y el total de la demanda no cambia.
- [x] T128. La SET nueva en la escalera, las celdas de cada obra y el COyM de los equipos de media. (RF-286 a RF-292)
      Hecho cuando: `pytest tests/test_pit_set_nueva.py` en verde. Red real de un área, 24-12: la obra dejó sin sobrecarga los
      transformadores de la SET descargada y con solución los dos N-1 que no la tenían.
- [x] T127. El N-1 por la demanda del enlace, y el aviso cuando el caso base no converge. (RF-284, RF-285)
      Hecho cuando: `pytest tests/test_pit_norma.py` pasa y el área real evalúa el N-1 de sus dobles ternas.
- [x] T126. La escalera sin obras por síntoma de tensión, con los bancos en la media tensión de la SET y sin obras que
      sobran. (RF-281 a RF-283)
      Hecho cuando: `pytest tests/test_pit_escalera_f100.py` pasa y un área real cumple su banda de tensión en operación
      normal en tres años del horizonte. Evidencia (24-12): 2026, 2028 y 2030 cumplen por los dos conjuntos.
- [x] T125. El COyM de los años sin cuadro publicado y la ubicación del área deducida del F-100. (RF-279, RF-280)
      Hecho cuando: un estudio con años posteriores al cuadro sale con costo y con su aviso, y sin cuadro en la apertura o
      sin ubicación sigue siendo un hueco.
      Hecho (2026-12-23): `tests/test_pit_coym_registro.py` y `tests/test_pit_procedimiento.py`.
- [ ] T87. [DIgSILENT] Por la web propia (otro puerto que el de la web del operador) en un espacio de prueba: cargar el
      `.pfd` de la fijación vigente desde el módulo PIT (o tomarlo como ya cargado), analizarlo con su F-100, y
      construir sobre una copia del propio vigente sin sus obras del periodo («Construir sobre el vigente», RF-187), con
      las obras del estudio por años del conversor (RF-241);
      comparar con el original. Desde el 2026-12-23, por orden del usuario, la construcción es sobre una copia del `.pfd` del
      periodo anterior sin quitarle obras (RF-244), y el vigente queda para comparar.
      (RF-161 a RF-189)
      Hecho cuando: cada diferencia con el original queda aquí con su causa (las obras son otras: las decide el
      conversor) y ninguna carga del F-121 difiere; la tabla de obras
      coincide con lo releído; las copias de prueba borradas de la carpeta del PIT.
- [x] T88. Los huecos de la matriz de entregables (piezas «parcial» y «no» de `config/pit_entregables.json`): F-123
      sin mapeo, las variantes por SET de F-110, F-116 y F-120, el detalle de alternativas del libro del F-205, COyM,
      indirectos, la evaluación de mínimo costo, la plantilla de la reserva y las hojas de trabajo del titular. (RF-175)
      Hecho cuando: cada pieza pasa a «sí» con su generador o queda «no» con su causa aceptada por el usuario.
      Hecho (2026-12-09, rama `tarea/0912-pit_cierre`, con T91): las 17 piezas pasan a «sí» con su generador en
      `adaptadores/pit/hojas_vigente.py` (y el F-123 con su mapeo); la matriz queda en 60 «sí», 0 «parcial», 0 «no».
      `tests/test_pit_hojas_vigente.py` en verde, la real con `CSG_PIT_F100` incluida (RF-203).
- [x] T91. Las hojas del expediente vigente (`adaptadores/pit/hojas_vigente.py`): Registros (con
      `demanda_regulatoria.tabla_de_registros`), Tasas, variantes por SET y la del SER, factibilidades por titular, AltN
      del F-205, Eval. de Mínimo Costo, COYM de la regla, RESUMEN MODULOS, las hojas copiadas del libro de módulos con su
      huella y TRANSFORMADORES de la plantilla de la reserva; un libro por grupo en `hojas_vigente/`, que `armado` deja
      en el expediente; el F-123 con su mapeo en `config/pit_mapeo_formatos.json` (`plantillas.cabecera_del_mapeo`).
      (RF-190 a RF-203)
      Hecho cuando: `tests/test_pit_hojas_vigente.py` en verde, sin omitidas.
      Hecho (2026-12-09): `tests/test_pit_hojas_vigente.py`, 14 passed (antes de RF-205).
- [x] T92. El diagnóstico espera al F-121: `pfd_pit.f121_del_f100` (guardado por la huella del F-100), el paso
      «espera» con su motivo en `estado_del_flujo`, `f121` en `GET /api/pit/pfd`, 422 en `/pfd/analizar` y
      `/pfd/construir` antes de encolar, y el aviso y el paso en el panel. (RF-204)
      Hecho cuando: `tests/test_pit_pfd_web.py -k rf204` en verde y el frontend sin errores de `tsc`.
- [x] T93. El flujo del PIT de punta a punta en `docs/MANUAL_OPERADOR.md` (sección 11). (RF-205)
      Hecho cuando: `tests/test_pit_hojas_vigente.py -k rf205` en verde.
- [x] T89. Las variaciones del esquema antiguo en el diagnóstico (`tools/pfd_diagnostico.py`,
      `variaciones_del_proyecto`) y las obras del plan nuevo por periodo y año como en la base
      (`estructura_pfd.carpeta_de_obra`, `pfd_pit.plan_de_construccion`). (RF-185, RF-186)
      Hecho cuando: `tests/test_pit_pfd.py -k "rf185 or rf186"` en verde con el doble de DIgSILENT y los dos esquemas.
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd.py -k "rf185 or rf186"` en verde con los dos esquemas.
- [x] T90. Construir sobre una copia del vigente sin sus obras del periodo y compararlo con el original
      (`pfd_pit.plan_de_construccion(sobre_referencia=True)`, `estructura_pfd.variaciones_del_plan`,
      `comparar_detalle`, `pit_pf.quitar_variaciones`), cada barra con su motivo y el informe de diferencias en la web.
      (RF-187 a RF-189)
      Hecho cuando: `tests/test_pit_pfd.py -k "rf187 or rf188 or rf189"` en verde, la real con `CSG_PFD_DIAGNOSTICO` y
      `CSG_PIT_F100` sin ninguna carga del área distinta del original.
      Hecho (2026-12-09, rama `tarea/0912-pit-pfd`): `tests/test_pit_pfd.py -k "rf187 or rf188 or rf189"` en verde; la real: 55 variaciones del PIT 25-29 quitadas y vueltas a crear, 80 casos rehechos, 3 684 de 3 684 cargas del área iguales al original.
- [x] T100. Clasificador del F-100 vigente: entradas, fórmulas, parámetros, orígenes, año base, años de cabecera y orden
      de cálculo, sin nombres de hoja fijos. (RF-210 a RF-212)
      Hecho cuando: las pruebas sintéticas y la real sobre el vigente (`CSG_PIT_F100`) pasan, y la clasificación del
      vigente coincide con el análisis de sus hojas (año base 2022; de entrada: Registros, F-102 D, F-103 N/O/Q/R, F-104
      a F-108, Tasas, F-113 E–I/M–N/AZ y J–L/O, F-120 D, Factib.*; de cálculo: F-101, F-109 a F-112, F-114 a F-124).
      Evidencia (09-12): `tests/test_pit_f100_periodo.py::test_107_rf210_rf211_rf212_*` y `::test_107_rf210_rf212_clasificacion_del_f100_vigente`.
- [x] T101. Construcción sobre la plantilla: copia, años corridos, celdas de entrada desde sus fuentes, huecos con motivo,
      fórmulas idénticas, plantilla intacta y `fullCalcOnLoad`. (RF-213 a RF-215)
      Hecho cuando: un F-100 sintético y el vigente sin fuentes se construyen sin ningún valor del periodo anterior en
      las celdas de entrada, con las fórmulas de cada hoja idénticas y la plantilla con su sha256 intacto.
      Evidencia (09-12): `::test_107_rf213_rf214_*`, `::test_107_rf215_*` y `::test_107_rf213_rf214_rf216_el_vigente_como_plantilla_sin_fuentes`.
- [x] T102. Recálculo en Python de F-121 y F-122. (RF-216)
      Hecho cuando: sobre el vigente, el cálculo da los mismos valores que guardó Excel en F-121 y F-122.
      Evidencia (09-12): `::test_107_rf216_recalculo_en_python` y `::test_107_rf216_el_recalculo_reproduce_el_f121_y_el_f122_del_vigente`.
- [x] T103. F-106 desde el F-105 con las seis tendencias del conversor. (RF-218)
      Hecho cuando: sobre el F-105 de la modificación publicada (`CSG_PIT_F100_MOD`), los coeficientes y el r² coinciden
      con su F-106.
      Evidencia (09-12): `::test_107_rf218_las_tendencias_reproducen_el_f106_de_la_modificacion`.
- [x] T104. Construcción en el espacio, por huella, con el estado de cada hoja y las fuentes de otros módulos. (RF-222 a
      RF-224, RF-227)
      Hecho cuando: la misma huella no reconstruye; cambiar una fuente marca sus hojas «actualizada» y deja las demás
      «sin cambios»; la medición registrada como «demanda» sirve al F-100 con su origen.
      Evidencia (09-12): `::test_107_rf222_rf223_rf224_*` y `::test_107_rf227_*`.
- [x] T105. Relanzar al subir y panel «Datos de entrada del F-100». (RF-225, RF-226)
      Hecho cuando: subir una fuente por la ruta común de fuentes deja el libro construido sin llamar a «construir»; la
      misma subida otra vez no relanza; el panel muestra cada fuente con su estado y origen, el libro y las hojas.
      Evidencia (09-12): `::test_107_rf225_subir_una_fuente_reconstruye_sin_pulsar` y `frontend/test/pitF100.test.mjs`.
- [x] T106. «Registros» desde los medidores de cabecera. (RF-228, RF-231 a RF-233)
      Hecho cuando: con `CSG_DEMANDA_DIR`, las barras TMB1T2, B-PN1T1, B-AL2T1 y L-TA225 reproducen al 100 % los Registros
      de la modificación 2025; la evidencia queda en
      `D:\converter\evidencia_pit_edl_20261209\F100_registros_vs_medidores_2025.txt`.
      Evidencia (09-12): `tests/test_pit_f100_registros.py` (6 pruebas, la real
      `::test_107_rf231_rf232_rf233_la_modificacion_2025_desde_su_medicion`): AV (TMB1T2) 35 037/35 037, AO (B-PN1T1)
      35 036/35 036, BB (B-AL2T1) 35 005/35 005 y Z (TA225) 35 036/35 036 intervalos con registro iguales (100 %); los
      intervalos sin registro, que la entrega pone a 0, quedan vacíos con su causa, y las demás barras son huecos con su
      motivo (SET fuera de la estructura, medidor sin libro, dos columnas sin declarar).
- [x] T107. F-113 y «Factib.» desde las fijas y el bloque, casados por código. (RF-229)
      Hecho cuando: con `CSG_DEMANDA_DIR`, las filas de libres e incorporadas y las ampliaciones (en la fila del cliente
      existente) cuadran con la modificación; la evidencia queda en `F113_vs_clientes_y_bloque.txt`.
      Evidencia (09-12): `tests/test_pit_f100_usuarios.py` (3 pruebas; la real
      `::test_107_rf229_los_usuarios_de_2025_contra_la_modificacion` con los doce libros mensuales de 2025) y
      `D:\converter\evidencia_pit_edl_20261209\F113_vs_clientes_y_bloque.txt`: 271 usuarios en las 271 filas, casados
      por código con la renumeración de cada mes; en MT, 238 de 258 filas con la misma máxima (0,5 %); las 10 de AT
      (60 y 220 kV) no están en los libros de MT y entran desde el perfil (`pit.usuarios_libres`), con su motivo; los 61
      que no caben se dicen (49 sin demanda en el año). Lo que no cuadra, con su causa comprobada: la energía coincide
      en 92 filas porque la entrega no la tomó de la medición del año (nuestra energía es la EA del resumen mensual, que
      es la integral de la curva de 15 min: 82 de 83 clientes a 1,000 en febrero de 2025; la de la entrega sale entre
      1,06 y 1,16 veces mayor sin un factor constante); las incorporadas salen del bloque de cargas nuevas del espacio,
      que es de 2026 y no el de la modificación de 2025. «Factib.» no existe en el F-100 de la modificación: la regla
      `^Factib` → «cargas_nuevas» de `config/pit_f100_fuentes.json` la llena en las plantillas que la traen. La prueba
      encontró que los libros de enero a abril (hojas «día, hora») no daban curvas sin su mes: `usuarios` pasa `mes`
      a `curvas_de_clientes` (089:RF-14) para los coincidentes de esos meses.
- [x] T108. F-107 econométrico, Tasas, F-104 y F-105 desde las fuentes de la 031 y comerciales. (RF-219, RF-220)
      Hecho cuando: los modelos de la cabecera del F-107 de la modificación se reproducen, y Tasas respeta la tasa
      manual de la 031.
      Evidencia (09-12): `tests/test_pit_f100_econometrico.py` (RF-236, 4 pruebas; la real
      `::test_107_rf236_los_seis_modelos_de_la_modificacion_2025` reproduce los seis modelos de su cabecera: MCO con su
      R², F y t, y AR(1) por máxima verosimilitud exacta con covarianza OPG, t del modelo 1 a menos de 0,01 de lo
      entregado) y `tests/test_pit_f100_tasas.py` (RF-237, 3 pruebas: la tasa de cada sistema sale de la energía de la
      proyección de la 031, que ya lleva la tasa manual; la real sobre la hoja «Tasas» de la modificación 2025). F-104 y
      F-105 entran por las fuentes «exogenas» y «ventas» (RF-219, RF-220; `::test_107_rf222_*` de T104).
- [x] T109. Tensiones del F-102 y del F-120 desde la red del área. (RF-230, RF-235)
      Hecho cuando: las celdas de tensión del F-102 D y del F-120 D salen de la red del área con su barra, y la prueba
      real las compara con la modificación 2025.
      Cerrada el 2026-12-09: los códigos del F-102 y del F-120 no nombran barras del modelo; casan con sus cargas por el
      F-121 y la tensión es la de la barra de esas cargas (RF-235 enmendado). El diagnóstico del .pfd lleva la barra y la
      tensión de cada carga (857 de 859; las dos sin barra no están conectadas), repetido en DIgSILENT sobre la copia
      del modelo AD08 de PIT-EDL, que se borra al terminar. `tests/test_pit_f100_tensiones.py` con `CSG_PIT_PFD_DIAG` y
      `CSG_PIT_F100_MOD`: 4 de 4; 53 de las 81 tensiones salen del modelo y ninguna difiere de la entregada (±0,05 kV),
      y las 28 restantes quedan vacías con su motivo, sin deducirse del código. Con el diagnóstico anterior, la prueba
      real caía: «el diagnóstico es anterior a la barra de cada carga».
- [x] T110. Cierre del F-100 y reproducción de la modificación 2025 hoja a hoja. (RF-221, RF-234)
      Hecho cuando: reconstruida la modificación (año base 2025) desde las fuentes, el informe da la coincidencia por
      hoja y ninguna celda de entrada queda sin fuente salvo los huecos declarados.
      Evidencia (09-12): `tests/test_pit_f100_cierre.py::test_107_rf234_la_modificacion_2025_hoja_a_hoja`, con los
      productores de Registros, F-106, F-107, Tasas, F-113, F-102 y F-120, y su informe en
      `D:\converter\evidencia_pit_edl_20261209\F100_cierre_modificacion_2025.txt`: 1 987 829 celdas comparadas, 189 493
      iguales y 0 diferencias sin causa; cada diferencia es un hueco con la fuente que falta en el espacio (ventas,
      exógenas, proyección, clientes, red del área) o con su causa en Registros (SET fuera de la estructura, medidor sin
      libro, intervalo sin registro), o el arrastre de las hojas de las que toma. Las hojas con fuente se reproducen cada
      una en su prueba real: Registros (T106), F-106 (T103), F-107 y Tasas (T108), F-113 (T107), F-102 y F-120 (T109).
- [x] T111. Recorrido real en el navegador: subir las fuentes del F-100 en un espacio propio, en un puerto distinto del
      8765. (RF-225, RF-226)
      Hecho cuando: las capturas en `D:\converter\evidencia_0912_f100` muestran el libro reconstruido tras cada subida.
      Evidencia (09-12): web del árbol de integración en el puerto 8791, Chrome sin cabeza, espacio nuevo
      `440736def30c43d5`; `D:\converter\evidencia_0912_f100\recorrido_panel\` con `recorrido.txt`, `estado_final.json` y
      las capturas del panel: la plantilla sola deja el aviso «falta el año base del periodo nuevo» (1); declarado 2025, el
      libro `F-100_AD08_periodo_2025.xlsx` se construye solo (2, huella 53fc0f20); subida la medición de 2025, se
      reconstruye sin pulsar (3, huella d563a0f7), con cada hoja sin fuente diciendo cuál falta; la página sin errores.
      El recorrido encontró que las fechas del panel salían en UTC (02:24 del 10-12 para una subida de las 21:24 del
      09-12): `fecha` de `DatosF100.tsx` las da en la hora del equipo, con su prueba en `frontend/test/pitF100.test.mjs`
      (captura 4).
