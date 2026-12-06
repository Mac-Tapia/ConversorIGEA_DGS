# Plan — Spec 082

## Módulos

- `src/convertersmartgrid/adaptadores/oraculo.py` (RF-1 a RF-11): `red_pandapower(..., por_fases=)` deja de saltarse
  elementos, añade los bancos y prepara las secuencias; `tiene_fases`, `_ejecutar`, `_tensiones`,
  `_p_fuente`, `_carga_lineas` y `_carga_trafos` reúnen la diferencia entre los dos flujos, para que
  `validar`, `validar_unida` y la corrección usen la misma lógica.
- `tests/test_oraculo_por_fases.py` (RF-1 a RF-13).
- `docs/regresiones/` (RF-13): la ficha entra al rebasar sobre `integracion/065`, donde nace esa carpeta (spec 081).

## Decisiones

- **`runpp_3ph` de pandapower**, no un barrido por fases propio: ya es dependencia y, medido en TI09 y
  C+æ02, queda cerca de DIgSILENT. Descartado el propio porque duplicaría un motor y su mantenimiento.
- **Todos los tramos son trifásicos en pandapower**, que no tiene conductores ausentes. Un tramo
  monofásico solo lleva corriente en su fase: la caída sale de la impedancia propia, (Z0 + 2·Z1)/3.
  El contraste de RF-14 lo mide.
- **Una SED de n fases, YNyn de 3/n su potencia**: pandapower solo tiene trafos de tres columnas. Así
  cada fase conserva su potencia y su corriente nominal, y pasa la secuencia cero. Descartado colgar la
  carga en media tensión, porque omitiría el transformador (RF-6).
- **Un tramo imposible, conexión con error**: se calcula el resto y el error impide el OK. Antes, un
  solo tramo así dejaba sin calcular todo el alimentador.
- **`validar(comparar=False)` en la bisección**: el flujo de comparación no decide nada allí (RF-8).
- **El equilibrado sigue siendo el flujo de la red toda trifásica**: da lo mismo y es más rápido.

## Ampliación del 2026-12-03: el gemelo por fases (RF-16 a RF-30)

- `dominio/concordancia_oraculo.py` (RF-17, RF-18): filas de 087:RF-17, conjunto congelado con huella, Wilson y falsos
  factibles por alimentador. Prueba real con `CSG_CONCORDANCIA_OBRAS` (fichero congelado o carpeta con
  `variantes_medidas.jsonl`); sin ella se omite.
- `dominio/fases_grafo.py` y `tools/digital_twin_snapshot_pf.py` (RF-19, RF-29): las letras salen de `ElmTerm.phtech` y de
  `StaCubic.it2p1..3` (los mismos atributos que escribe `dgs.py`, 054:RF-3), desde las barras trifásicas; Z0 de
  `TypLne.rline0/xline0`; conexión de `TypTr2.tr2cn_h/l`; carga por fase de `plinir/s/t` con `i_sym`, o `plini` repartida.
  Las potencias medidas pasan a `m:Psum`/`m:Qsum` y `u_medida` a la mínima de `m:u:A/B/C`. La versión del grafo no cambia:
  un grafo sin letras sigue enseñando al PINN y se calcula equilibrado con aviso (RF-20).
- `adaptadores/digital_twin/flujo_fases.py` (RF-21 a RF-23): `DatosFases` en la `Muestra`, `pgm_fases` y `resolver_red`,
  el único punto que elige el flujo del gemelo. Cada arista dirigida es una línea de PGM con el doble de su impedancia (las
  dos de la rama dan la suya sin emparejarlas) y su relación como el π de `SistemaMallado`; la secuencia cero pasa por las
  líneas y por las estrella-estrella, y una D-YN la pone a tierra en su baja.
  Descartado: OpenDSS como motor (más lento y un proceso por circuito); queda como referencia exacta en las pruebas.
- RF-24 a RF-28: `adaptadores/optimizacion_oraculo.py` (`Oraculo.medir`, la corrección de 098:RF-30 y la subred por
  alimentador), tras integrar `oraculo/precision-087`; `digital_twin/evolutivo.py` (bancos del PIDE).
  Hecho el 2026-12-03: `medir` = `_pedido` (red y demanda; la existente sigue el reparto de fases leído y lo nuevo va por
  igual en las fases de su barra) + `resolver_red` + `_medida` (la carga de cada línea con `i_ramas`, la fase más cargada);
  `medir_lote` agrupa los pedidos por red y los resuelve con `pgm_fases_lote` (un modelo, `update_data` de las cargas,
  `threading`; un escenario que no converge sale sin converger y los demás siguen). La `k` de 098:RF-30 se calcula con
  `medir`, así que con fases sale del mismo flujo (RF-27). Con fases, la PINN no sustituye la tensión (aprendió del
  equilibrado). `evolutivo` (bancos, maniobras, consigna, con su `consigna` también por fases) por `resolver_red`.
- RF-29 en tools/: `cargas_pf.u_minima_de_fases` y `tensiones_de_fases` (la mínima y la máxima por fase; sin `m:u:A/B/C`,
  `m:u`), y `m:Qsum` en `obras_pf` (la Q de la troncal que ubica los bancos) y `pit_pf`.

## Pruebas

- Sintéticas con `ExportSpec` sorteado y las dos disposiciones (`reducido`, `completo`).
- Modelos reales de cada empresa contra el flujo desequilibrado de DIgSILENT (RF-14), por la web y el arnés.
