# Tareas — Spec 009

- [x] T1. Retirar las 10 herramientas de RF-4; `fidelidad_seleccion.py` con argumentos;
      docstrings en español. (RF-4, RF-6, RF-8)
      Hecho cuando: `git ls-files tools` no lista ninguna de RF-4.
- [x] T2. `CODIGO_FUENTE.md` completo. (RF-1)
      Hecho cuando: `pytest -q tests/test_inventario.py -k indice` en verde.
- [x] T3. `tests/test_inventario.py`. (RF-2, RF-3, RF-5, RF-7, RF-9, RF-10, RF-11)
      Hecho cuando: `pytest -q tests/test_inventario.py` en verde.
- [x] T4. Manual de órdenes y README. (RF-12, RF-13)
      Hecho cuando: `pytest -q tests/test_inventario.py -k documentacion` en verde.
- [x] T5. Validación: `grep -rnoE "009:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-15; suite completa.
      Hecho cuando: `grep -rnoE "009:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-15 y la suite completa, en verde.
- [x] T6. Ningún documento huérfano en `docs/` (auditoría de limpieza, 2026-11-24). (RF-16)
      Hecho cuando: `tests/test_docs_vivos.py` (009:RF-16) pasa sobre el árbol y falla con un documento que no cita nadie.
      Hecho el 2026-11-24 (d8, N11): pasa (1 passed, 17 s) tras retirar 47 históricos y fundir VNR-GIS en producción y la
      aceptación universal de carga en `docs/MANUAL_COMANDOS.md`; con un documento de ensayo sin citas añadido al índice
      falla y lo nombra (ensayo retirado después).
- [x] T7. JSON de evaluación en `docs/evaluaciones/<spec>/` y candados en `docs/candados/`, con sus citas al día. (RF-17,
      RF-18)
      Hecho cuando: `pytest -q tests/test_docs_vivos.py` pasa sobre el árbol y su prueba de RF-18 falló antes del
      movimiento nombrando los 37 JSON de la raíz de `docs/`.
      Hecho el 2026-12-06 (rama `trabajo/docs-0612`): rojo por aserción con los 37; 36 movidos con `git mv` y la misma
      huella; `docs/CONJUNTO_MAESTRO_CALIBRACION_077.json` se queda porque lo cita la calibración sellada del 077.
