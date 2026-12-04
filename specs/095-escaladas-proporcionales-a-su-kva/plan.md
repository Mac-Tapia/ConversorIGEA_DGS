# Plan 095 — Escaladas proporcionales a su kVA

## Dónde

- `src/convertersmartgrid/dominio/ajuste_cabecera.py`: `probabilistico_de_fijas` devuelve pendiente 0 y la dispersión como la
  desviación típica de log(kW/kVA) de las fijas alrededor de su media (RF-1, RF-2); `probabilistico_del_perfil`
  devuelve pendiente 0 y anota si el perfil traía otra (RF-3).
- `tools/ajuste_cabecera_pf.py`, `preparar_probabilistico`: el perfil, con pendiente 0 (RF-3).
- `muestra_de_reparto` no cambia: con pendiente 0, el multiplicador es solo el ruido de media 1.

- RF-5 a RF-8 (2026-12-03): `Reparto` lleva `piso_kw` (por defecto `ESCALADA_CASI_CERO_KW`); `Reparto.demandas`
  aplica el piso con un llenado por niveles (las que quedan bajo él suben a él y las demás pagan con un factor común
  menor, repetido hasta que ninguna baje); `Reparto.piso()` dice si se aplicó o no alcanza y `Reparto.escalas()` el
  scale0 de cada escalada. `escaladas_casi_cero` recibe `piso`. En `tools/ajuste_cabecera_pf.py`, `escribir_reparto`
  escribe `escalas()` y `validar_cargas_nativas` divide cada factor por su relación con el piso.

## Decisión

- Pendiente 0 en el origen de los parámetros, no en el muestreo: así el muestreo sigue probado como estaba y la
  decisión queda en un solo sitio. Descartado: quitar el término de la potencia de `muestra_de_reparto`.
- El piso en `Reparto.demandas`, no en el guion: así lo llevan a la vez el reparto por kVA, cada muestra y el P50 de la
  041 y el oráculo, que leen todos `demandas`. Se escribe como un scale0 por escalada y no cambiando su P base, para que
  la base siga siendo la de la fuente y los cambios a mano se detecten igual (014:RF-10). Descartado: un segundo pase
  en el guion tras el reparto, que el probabilístico y el oráculo no verían.
- Con las fijas del máximo de cada mes el factor bajo sigue invalidando aunque el piso se aplique (RF-7): es la causa de
  AL299 en 015:RF-71, y la misma distinción que 039:RF-41 hace para los alimentadores dedicados.

## Pruebas

- `tests/test_reparto_probabilistico.py`: de fijas con pendiente real, la pendiente sale 0 y la dispersión es la de su
  utilización; una muestra con pendiente 0 da a cada escalada la misma utilización esperada; el perfil con pendiente
  la ignora y lo dice.
- `tests/test_piso_escaladas.py` (RF-5 a RF-8): el reparto por kVA, las muestras y el P50 con el piso y la misma suma;
  sin aplicarlo cuando no alcanza; la validación con las levantadas leídas en 0,9999 kW; la calibración entera en el
  doble de DIgSILENT con un scale0 por escalada y la validación nativa VÁLIDA.
