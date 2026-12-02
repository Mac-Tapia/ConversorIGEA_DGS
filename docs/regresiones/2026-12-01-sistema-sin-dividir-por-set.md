# Un sistema eléctrico se importaba en una sola red en vez de una por SET

## Síntoma
Solo un sistema salía en DIgSILENT con cada SET en su propia red; los demás sistemas de la misma empresa quedaban con todas sus SET en una sola red.

## Causa
La división por SET dependía de una marca del perfil (`dividir_por_set`, `zonales_por_set`) que solo listaba un zonal. Lo que debía ser la regla para cualquier sistema era una excepción configurada.

## Comprobación permanente
`combine` nombra la red de cada SET con su zonal y su rótulo para todo sistema, sin marca del perfil (022:RF-94); la marca se retiró del perfil y de `estructura.py`.

## Prueba
- `tests/test_dgs_por_set.py::test_rf94_todos_los_zonales_van_por_set_sin_marca_del_perfil`
