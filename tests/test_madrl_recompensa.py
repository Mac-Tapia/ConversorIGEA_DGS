"""Spec 114, T50 (RF-116): la recompensa vectorial del episodio por años, con la cadena de costos de la escalera.

Redes sintéticas de ``masac_entorno.red_sintetica`` (dos empresas, como en ``test_madrl_anios.py``); los costos, de una
salida de ``escalera_optima.costos_de_alternativas`` escrita a mano: ningún dato de una empresa."""
from __future__ import annotations

import json

import pytest

from convertersmartgrid.adaptadores import madrl_recompensa as mr
from convertersmartgrid.adaptadores.madrl_anios import (
    EntornoAnios,
    escalera_por_anios,
    jugar_anios,
    unir_redes,
)
from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import (
    NADA,
    ParametrosAgente,
    red_sintetica,
)
from convertersmartgrid.aplicacion.escalera_optima import ALTERNATIVA
from convertersmartgrid.dominio import recompensa_vectorial as rv

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=5)
P = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, paso_consigna_pu=0.01)
ANIOS = [2026, 2027, 2028]
COSTOS = {ALTERNATIVA['bancos']: {'costo_unitario': 10.0, 'origen': 'capex'},
          ALTERNATIVA['terna']: {'costo_unitario': 20.0, 'origen': 'capex'}}
PRECIOS = rv.Precios('PEN', energia_perdidas_mwh=100.0)


def _jugado(escalera: bool = True) -> EntornoAnios:
    u = unir_redes({'empA': red_sintetica(3, sistemas=1, sets=2, alimentadores=2, barras=6, carga_mw=0.3),
                    'empB': red_sintetica(4, sistemas=1, sets=1, alimentadores=2, barras=6, carga_mw=0.3)})
    codigos = [c for por in u.codigos.values() for c in por.values()]
    e = EntornoAnios(u.grafo, P, ANIOS, factores={c: {2027: 1.3, 2028: 1.35} for c in codigos},
                     estructura=u.estructura, pasos_por_anio=3)
    if escalera:
        escalera_por_anios(e)
    else:
        jugar_anios(e, lambda _a, _o, _m: NADA, semilla=1)
    return e


def test_114_rf116_el_episodio_por_anios_da_los_cuatro_componentes_y_su_vp():
    """114:RF-116 (T50) — el episodio de la escalera por años sale con sus cuatro componentes por año y su valor
    presente: las obras con el costo de la cadena de la escalera por su cantidad, las pérdidas por sus horas."""
    e = _jugado()
    r, avisos = mr.recompensa_del_episodio(e, COSTOS, PRECIOS, tasa=0.12, coym_pct=3.0, horas_perdidas=4000.0)
    assert set(r.valor_presente) == set(rv.COMPONENTES)
    assert [a.anio for a in r.anuales] == ANIOS and r.fuente_costos == 'escalera'
    modulos = sum(h.modulos for h in e.heredadas if h.es_obra and h.accion.tipo == 'banco')
    assert modulos > 0
    assert sum(a.capex for a in r.anuales) == pytest.approx(10.0 * modulos)
    perdidas = [x['resultado']['perdidas_mw'] for x in e.por_anio]
    assert [a.perdidas for a in r.anuales] == pytest.approx([p * 4000.0 * 100.0 for p in perdidas])
    assert r.valor_presente['obras'] > 0 and r.valor_presente['perdidas'] > 0
    assert any('ENS' in a for a in avisos)


def test_114_rf116_sin_un_costo_el_entorno_dice_cual_falta():
    """114:RF-116 (T50) — sin el costo del banco, sin COyM, sin horas de pérdidas o con un horizonte de 10 años que el
    episodio no juega, la recompensa no sale y dice todo lo que falta de una vez."""
    e = _jugado()
    with pytest.raises(rv.CostoFaltante) as exc:
        mr.recompensa_del_episodio(e, {}, PRECIOS, tasa=0.12, coym_pct=None, horas_perdidas=None,
                                   horizonte_anios=10)
    texto = '; '.join(exc.value.faltan)
    assert ALTERNATIVA['bancos'] in texto and 'COyM' in texto and 'horas equivalentes' in texto
    assert 'flujo (pérdidas, ENS y violaciones) del año 2036' in texto
    referencia = {ALTERNATIVA['bancos']: {'costo_unitario': 10.0, 'origen': 'referencia, por confirmar'}}
    with pytest.raises(rv.CostoFaltante, match='por confirmar'):
        mr.recompensa_del_episodio(e, referencia, PRECIOS, tasa=0.12, coym_pct=3.0, horas_perdidas=4000.0)
    r, avisos = mr.recompensa_del_episodio(e, referencia, PRECIOS, tasa=0.12, coym_pct=3.0, horas_perdidas=4000.0,
                                           admitir_por_confirmar=True)
    assert r.costos_por_confirmar and any('por confirmar' in a for a in avisos)


def test_114_rf116_el_frente_de_pareto_se_guarda_con_la_politica(tmp_path):
    """114:RF-116 (T50) — el frente de las alternativas (la escalera y no hacer nada) se guarda junto a la política con
    su huella; la que no hace obras y viola más no lo domina todo."""
    con = mr.recompensa_del_episodio(_jugado(), COSTOS, PRECIOS, tasa=0.12, coym_pct=3.0, horas_perdidas=4000.0)[0]
    sin = mr.recompensa_del_episodio(_jugado(False), COSTOS, PRECIOS, tasa=0.12, coym_pct=3.0,
                                     horas_perdidas=4000.0)[0]
    assert sin.valor_presente['obras'] == 0 and sin.valor_presente['violaciones'] > con.valor_presente['violaciones']
    frente = mr.guardar_frente(tmp_path, {'escalera': con, 'nada': sin})
    assert set(frente['frente']) == {'escalera', 'nada'}
    guardado = json.loads((tmp_path / mr.FICHERO_FRENTE).read_text(encoding='utf-8'))
    assert guardado == mr.leer_frente(tmp_path) and len(guardado['huella']) == 64
    with pytest.raises(FileNotFoundError):
        mr.guardar_frente(tmp_path / 'no_existe', {'escalera': con})
    assert mr.leer_frente(tmp_path / 'no_existe') is None
