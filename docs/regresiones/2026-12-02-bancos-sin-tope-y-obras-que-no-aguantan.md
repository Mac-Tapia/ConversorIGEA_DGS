# Catorce bancos por el perfil y unos bancos que no aguantaban ningún año

## Síntoma
En el «Con proyecto» de un sistema, un alimentador llevó 14 bancos de 450 kvar repartidos por la troncal y los ramales
(6,3 Mvar, tensión mínima de 0,99 p.u.), y otro, unos bancos que aguantaban 0 años frente a una sección de 70 mm² que
aguantaba 4 y era definitiva.

## Causa
La variante de bancos según el perfil (094) añadía bancos de un módulo hasta la tensión objetivo, por la troncal y los
ramales largos, sin el tope de módulos de la empresa (042:RF-128, 073:RF-42), y 094:RF-18 la hacía mandar. Sin sorteos, la
elección «cumple con la máxima» (063:RF-33) tomaba el primer escalón sin mirar los años que aguanta.

## Comprobación permanente
La variante del perfil no entra en la selección de obras: los bancos solo salen del escalón de la escalera, con los
módulos de la empresa y la demanda media, y si no bastan la escalera sigue (094:RF-19); sin sorteos también mandan los años
que aguanta cada alternativa (042:RF-134).

## Prueba
- `tests/test_optimizacion_oraculo.py::test_094_rf19_los_bancos_solo_salen_del_escalon_de_la_escalera`
- `tests/test_escalera_optima.py::test_042_rf134_sin_sorteos_tambien_mandan_los_anios_que_aguanta`
