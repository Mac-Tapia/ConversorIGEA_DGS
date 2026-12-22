# Tareas — Spec 058

- [x] T1. Paquete `convertersmartgrid` y comandos nuevos. (RF-2)
      Hecho cuando: la suite sintética pasa importando `convertersmartgrid`.
- [x] T2. Variables `CSG_*`. (RF-3)
      Hecho cuando: las pruebas que citan 058:RF-3 pasan.
- [x] T3. Textos visibles, sigla de proyecto, carpeta por defecto y skills. (RF-1, RF-4, RF-5, RF-7)
      Hecho cuando: las pruebas que citan sus RF pasan.
- [x] T4. Prueba de que nada menciona IGEA fuera de las excepciones. (RF-8, RF-9)
      Hecho cuando: `tests/test_nombre_converter_smart_grid.py` pasa.
- [x] T5. Líneas base regeneradas solo por la cabecera y suite completa sin omitidas. (RF-10)
      Hecho cuando: la suite completa con las nueve variables pasa con `-rs` sin omitidas.
      Evidencia: suite completa del 2026-11-12 sobre 6306cc65 con las doce variables de datos reales y `-rs`: 8 682 aprobadas, 0 fallidas, 0 omitidas (59 min; `.git/puerta_calidad/6306cc65….json`).
- [ ] T6. Carpeta principal `ConverterSmartGrid`, `.venv`, acceso directo y espacios. (RF-6)
      Hecho cuando: la web abre desde el acceso directo nuevo con los espacios de antes.
      Avance (2026-11-17, f7): `tools/mudar_carpeta_principal.py` lo hace en un paso (plan en seco por defecto,
      `--aplicar` para mudar) con sus pruebas en `tests/test_mudar_carpeta_principal.py`. El plan en seco sobre la
      carpeta real halló 34 worktrees (3 dentro), 34 uniones de `node_modules` y los 2 accesos directos, y se negó a
      mudar con 9 programas corriendo desde ella. Falta la mudanza real, con todo cerrado, y abrir la web desde el
      acceso directo nuevo.
      Avance (2026-11-21, MEJ33 de d8): la herramienta hace también la foto de los espacios, su respaldo fuera
      (`--respaldo`) y comprueba que tras mudar están los mismos; es la misma acción que 086 T9 y se cierran juntas.
      Orden, con todo parado: `python tools/mudar_carpeta_principal.py --respaldo D:/csg/respaldo_mudanza --informe
      D:/csg/mudanza_plan.json` (en seco) y, con 0 impedimentos, lo mismo con `--aplicar`.
- [x] T7. [DIgSILENT] Un alimentador importado por la web con el nombre nuevo. (RF-4, RF-5)
      Hecho cuando: se cumple su criterio de finalización.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T8. La mudanza cuenta y respalda los espacios de la carpeta de datos. (RF-11)
      Hecho cuando: `pytest -q tests/test_mudar_carpeta_principal.py -k rf11` en verde (rojo sin el arreglo; 2026-12-21).
