# Tareas — spec 038

- [x] T1. Reconciliar la pertenencia antes del filtro y conservar evidencias (RF-1 a RF-5, RF-8).
  Hecho cuando: pasan los casos único, ausente y ambiguo y la integración con máximas.
- [x] T2. Notas del libro, interfaz y exportación (RF-2, RF-6).
  Hecho cuando: las notas sobreviven al cruce y al Excel y la interfaz las muestra.
- [x] T3. Nota sobre la fuente exportada y el alcance de los planos de la distribuidora (RF-7).
  Hecho cuando: la nota explica el alcance indicado por el usuario y pasa el build.
- [x] T4. Verificar regresión, trazabilidad y entrega real (RF-1 a RF-8).
  Hecho cuando: pasan las suites afectadas y se comprueban las asignaciones de la fuente real sin modificar la red nativa por un cambio comercial.
- [ ] T5. [DIgSILENT] La SED de cada fija se busca en su alimentador, su SET y el sistema; aviso sin bloquear (RF-9).
  Hecho cuando: `pytest -q tests/test_pertenencia_sed.py -k rf9` en verde y la calibración de Pisco por la web dice en
  sus avisos las fijas que cambiaron de alimentador y las que no están en la red.
  Avance (09-12, con la evidencia existente; no se vuelve a correr): la calibración de Pisco del 07-12
  (`datos/registros/puertas/puertas_0612/sistema_pisco_0712_pampa.log`) dice en sus avisos las fijas que cambiaron de
  alimentador («… el libro indica AL108; se usa PO101 … según la fuente de red cargada»), sin bloquear (19 válidos). No
  trae ninguna fija que no esté en la red: falta ver ese aviso.
  Falta (09-12, revisado de nuevo en los planes): los 361 planes de calibración desde el 03-12 de todos los espacios
  llevan `fijas_fuera_de_la_red` vacío y ninguna fija con `ubicacion_sed: no_en_red`; 27 tienen fijas en otro
  alimentador de su SET o del sistema. Con los libros de hoy ningún sistema tiene una fija cuya SED falte en la red, así
  que la parte «las que no están en la red» no tiene evidencia en DIgSILENT. Lo daría: una calibración por la web con
  un libro de clientes que traiga una fija de una SED que no esté en la red cargada (por ejemplo, la de un alimentador
  que no se convirtió) y su aviso sin bloquear.
  Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún registro ni plan dice una fija cuya
  SED no esté en la red; esa parte sigue sin evidencia en DIgSILENT. No se cierra.
- [x] T6. La pertenencia de las SED es la de los DGS del proyecto, también con varios sistemas en el espacio. (RF-10)
  Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py -k 038_rf10` en verde, con su rojo en la base.
  Hecho el 2026-12-05 (rama `fix/defectos-campana-0512`, sobre el lote 2 de c4f80768): `propietarios_de_sed(ws,
  proyecto)` lee los DGS del vínculo con `actualizacion_red.alimentadores_de`, con caché por proyecto y firma de sus
  DGS; el plan de la calibración la pide con su proyecto. En la base la prueba de dos sistemas en un espacio fallaba;
  registros en `<repositorio>/datos/registros/puertas/puertas_0512/wt_defectos_0512.rojo.log` y `wt_defectos_0512.verde_nuevas.log`.

## Evidencia del 2026-10-31

- Reproducción inicial: 9 fallos por falta de reconciliación, notas y aclaración del alcance.
- Dos regresiones adicionales reprodujeron la pérdida de ambigüedad por mayúsculas y la
  preparación de un plan que omitía una fija ambigua; quedaron corregidas.
- `pytest tests/test_pertenencia_sed.py tests/test_demanda_medida.py
  tests/test_demanda_medida_web.py tests/test_ajuste_cabecera_web.py
  tests/test_q_con_bancos.py -q` con `CSG_DEMANDA_DIR` real: **203 passed**, sin skips.
- `npm --prefix frontend run build`: TypeScript y Vite correctos.
- Regresión final después de incorporar el índice reutilizable de la fuente:
  `test_pertenencia_sed`, `test_demanda_medida_web`, `test_ajuste_cabecera_web`,
  `test_q_con_bancos` y `test_trazabilidad_specs`: **140 passed**, sin omisiones.
- Las once pruebas propias de pertenencia y notas pasaron; junto con la trazabilidad
  final: **33 passed**. Los ocho RF tienen tarea y prueba.
- Comprobación de inventario y trazabilidad: **35 passed, 44 deselected** en 596,73 s;
  se excluyeron las ayudas CLI, que no forman parte de este cambio. No se afirma que
  haya corrido toda la suite del repositorio.
- Ruff completo del archivo nuevo de pruebas: correcto. Ruff de errores de ejecución
  (`E9,F63,F7,F82`) de los dos módulos afectados: correcto. La revisión completa de
  estilo de esos módulos conserva deuda anterior; no se declara limpia globalmente.
- Tabla y plan: pruebas de pertenencia antes del filtro y rechazo de ambigüedad.
- Entrega real por la API: 15 clientes de NA293 y 17 de NA295; las tres SED corregidas
  conservan la nota del libro compartido. Las dos discrepancias PE194/CHN192 observadas
  se asignan a la red exportada y muestran el radial comercial anterior.
- Fuente TXT cargada de nuevo por la API, sin reconversión ni importación nativa:
  `20261031T085543-af2dc31e9a8f`; huella
  `c3df248bfe29a734a1c34139cc1259d9962a223ca574f45c4cf45c152198c708`.
- Bundle servido `index-D8ObVfGu.js`: comprobadas la nota del alcance y las notas por fila.
  Verificación de API y compilación; no se afirma inspección visual del navegador.
- La recalibración nativa del 2026-10-29 incorporó las tres SED corregidas, sin omitidas,
  y conservó la central del operador y cuatro bancos por alimentador en su escaneo;
  terminó en `FALLO_VALIDACION_NATIVA`. El cierre de esta spec de pertenencia y notas
  no acredita aceptación eléctrica de NA293 ni NA295.
- Los planos previos de la distribuidora no se modificaron; el aviso añadido inicialmente a la vista
  previa se retiró al aclarar el usuario el alcance.
