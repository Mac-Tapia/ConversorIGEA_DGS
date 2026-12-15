# Tareas — Spec 054

- [x] T1. Fases de la fuente en el modelo y en el DGS: tipos de línea, barras, cubículos, SED y
      cargas monofásicos. (RF-1 a RF-6, RF-8)
      Hecho cuando: las pruebas que citan sus RF pasan y un alimentador trifásico sale igual byte a byte.
      Hecho el 2026-11-01: `fases_de_sed` (VNR-GIS), `con_fases`, `letras_de_fase`, `it2p_de` y
      `write_dgs`; el validador acepta las columnas y los tipos por fases. `tests/test_fases_reales.py`.
- [x] T0. [DIgSILENT] Sonda en una copia de NJA292: cómo acepta DIgSILENT la SED monofásica y qué
      da cada flujo. (RF-4, RF-7)
      Hecho cuando: se sabe qué valores acepta y qué flujo hace falta.
      Hecho el 2026-11-01: ver la tabla del contexto de la spec; copia borrada.
- [x] T2. Flujo desequilibrado donde haya monofásicos: importación, calibración y estudios. (RF-7)
      Hecho cuando: las pruebas que citan RF-7 pasan.
      Hecho el 2026-11-01: `red_con_monofasicos` en `flujo_de_carga` (9 guiones) y en la
      aceptación de la importación.
- [x] T4. Coherencia de fases desde la cabecera. (RF-9)
      Hecho cuando: las pruebas que citan 054:RF-9 pasan y NJA292 y 0205 tienen todas sus SED con
      camino de fases desde la cabecera.
      Hecho el 2026-11-01: `coherencia_de_fases` en `sqlserver_vnr`; NJA292 849/849 y 0205 205/205.
- [x] T3. [DIgSILENT] NJA292 reimportado con sus fases y calibrado con el flujo desequilibrado. (Todos)
      Hecho cuando: P y Q de cabecera dentro del 1 % con las SED monofásicas servidas.
      Hecho el 2026-11-01: NJA292 (849 SED, 780 monofásicas) y 0205 (205 SED) por la web desde la
      copia VNR-GIS: calibración VÁLIDA en «Sin proyecto» (−0,04 % y −0,00 %), todas consumen, reparto
      proporcional; hicieron falta 054:RF-9 (fases desde la cabecera) y escribir el modo de la carga
      monofásica (`escribir_carga`, fases vacías a 8·10⁻¹¹).
- [x] T5. Elementos trifásicos nuevos solo en barras con las tres fases. (RF-10)
      Hecho cuando: `pytest -q tests/test_ajuste_proyecto_guion.py -k bancos` en verde; en DIgSILENT se comprueba con la T15 de la spec 028.
- [x] T6. La carga no trifásica recibe su potencia aunque sus tres fases tengan valor. (RF-11)
      Hecho cuando: `pytest -q tests/test_fases_reales.py -k tres_fases` en verde; en DIgSILENT se comprueba con la T15 de la spec 028.
- [x] T7. La trifásica de fases iguales se escribe en el escenario, sin tocar las fases compartidas. (RF-12)
      Hecho cuando: `pytest -q tests/test_fases_reales.py -k tres_fases` en verde; en DIgSILENT se comprueba con la T15 de la spec 028.

- [x] T8. El código de fase de la carga se lee con su tramo. (RF-13)
      Hecho cuando: `pytest -q tests/test_fases_reales.py -k rf13` en verde y los 13 alimentadores de Nasca con los TXT
      de octubre salen con sus SED como el TXT. Hecho el 2026-12-12: 594 ABC, 248 AB y 151 A, ninguna cambiada por la
      RF-9 (antes, 286 «C→A»).
- [ ] T9. [DIgSILENT] Una red convertida de nuevo desde el TXT con sus SED bifásicas como bifásicas. (RF-13)
      Hecho cuando: el sistema que se importe desde el TXT (Chincha) tiene en DIgSILENT sus SED AB en barras de dos
      fases, como el TXT. Las SED AB de los proyectos ya importados se corrigen después.
