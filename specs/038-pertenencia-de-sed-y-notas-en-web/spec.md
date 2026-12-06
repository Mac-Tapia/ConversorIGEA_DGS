# Spec 038 — Pertenencia de las SED en la fuente y notas de actualización

Estado: implementada (2026-12-03: RF-9 en código; falta T5 en DIgSILENT) · cumplida el 2026-10-31 (RF-1 a RF-8) · solicitada el 2026-10-29.

## Motivo

El libro de suministros puede conservar un radial anterior al de la fuente cargada.
Filtrar por ese radial antes de contrastar la SED omite clientes del plan correcto.
El usuario pide usar el TXT y mostrar una nota en la web. Aclara que los planos de
la distribuidora previos a la exportación están fuera del alcance y no se deben modificar.

## Requisitos

- RF-1: CUANDO una SED cruzada tiene un único alimentador propietario en la fuente cargada, EL SISTEMA usará ese propietario antes de filtrar los clientes por alimentador.
- RF-2: EL SISTEMA conservará el radial del libro y explicará en la web cada discrepancia con la fuente.
- RF-3: CUANDO una SED aparece en más de un alimentador de la fuente, EL SISTEMA la separará del cruce como asignación ambigua.
- RF-4: SI una SED no aparece en la fuente o no hay fuente cargada, ENTONCES EL SISTEMA conservará el radial del libro sin inventar un propietario.
- RF-5: EL SISTEMA aplicará la misma asignación a la tabla con máximas, a la tabla sin máximas y al plan de calibración.
- RF-6: DONDE el libro de suministros trae una nota de asignación, EL SISTEMA la mostrará con el cliente y la conservará en su exportación.
- RF-7: EL SISTEMA indicará en la nota de la web que la pertenencia se toma de la fuente exportada cargada y que los planos previos de la distribuidora quedan fuera del alcance del conversor.
- RF-8: SI un cliente del alcance del ajuste tiene una asignación ambigua en la fuente, ENTONCES EL SISTEMA rechazará el plan antes de escribir en DIgSILENT y nombrará la SED afectada.

- RF-9: (usuario, 2026-12-03: «en la tabla cruzada son todos los fijos con sus SED; puede que algunos no estén en su
  alimentador… se debe verificar en los TXT si realmente no están; una vez validado que no están, enviar un aviso de que
  debe actualizar los alimentadores o pedir los puntos de coordenadas de la SED para insertarla en su respectivo
  alimentador, pero nada debe ser bloqueado»; «después de buscar en su alimentador debe buscar en los alimentadores de
  la SET y del sistema; puede que haya pasado esa SED a otro alimentador») EL SISTEMA buscará la SED de cada fija en su
  alimentador, en los demás de su SET y en todo el sistema de la red cargada; si está en otro, la calibrará allí y dirá
  en cuál y si es de su SET; si no está en ninguno, la conservará con el radial del libro fuera de la calibración y
  avisará en el plan (`fijas_fuera_de_la_red`) que se actualicen los alimentadores o se den las coordenadas de la SED
  para insertarla; la calibración en DIgSILENT también lo dirá en sus avisos. Nada se bloquea.
- RF-10: (un sistema real, 2026-12-05: en un espacio con varios sistemas, la pertenencia de las SED era la de la red de
  la última conversión, de otro sistema, y las fijas del que se calibraba salieron sin ubicación) CUANDO se cruzan las
  fijas de un proyecto, EL SISTEMA tomará la pertenencia de cada SED de los DGS con que se aceptó ese proyecto (su
  vínculo) y, sin ellos, de la red cargada solo si es la fuente con que se convirtió; si no es, no dará ninguna.

## Fuera de alcance

- Cambiar capacidades, centrales, bancos o conexiones nativas para corregir un radial comercial.
- Sumar SED con sufijos distintos o elegir un propietario cuando hay varios.
- Modificar o regenerar los planos de la distribuidora previos a exportar TXT, MDB o VNR-GIS.
- Reemplazar las pertenencias de una reconstrucción explícita del proyecto (022:RF-63).

## Fundamento consultado en la web

La comparación de fuentes antes de dimensionar es una decisión de ingeniería de esta
spec, apoyada en el tratamiento de datos de carga y topología de estas publicaciones;
ninguna acredita las capacidades reales de las SED de esta entrega.

- Singh, U. (2010), tesis MS, *Load Estimation for Distribution Feeder Monitoring & Management*, NC State: https://repository.lib.ncsu.edu/items/a3fd70d6-6f1a-43cf-a853-bb07191b8e75
- Cao, Z. (2020), tesis doctoral, *Data Driven State Estimation in Distribution Systems*, UCLA: https://escholarship.org/uc/item/2p33m7wg
- Dalavi, F., Golshan, M. E. H., y Hatziargyriou, N. D. (2024), *A review on topology identification methods and applications in distribution networks*, Electric Power Systems Research 234, 110538: https://doi.org/10.1016/j.epsr.2024.110538

La revista figura en Scopus y SCIE en el registro bibliotecario de Forschungszentrum
Jülich: https://juser.fz-juelich.de/record/88590
