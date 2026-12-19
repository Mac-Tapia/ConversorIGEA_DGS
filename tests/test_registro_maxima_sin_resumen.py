"""039:RF-54, RF-55: el registro de la máxima del mes de una fija es una fila con su hora, nunca la de los títulos o el resumen.

Pisco, 2026-12-07: PA217 con sus fijas en su máximo del mes no convergía. En los libros .xlsb, la fila de los títulos
(«día, hora») lleva bajo el último grupo «EA, ERI, ERC, Pot» los totales del mes y la POT máxima: la POT del cliente
coincidía con la de esa fila y su ERI era el del mes entero. SE30045 (281000233) escribió 498,7 kW con 502 452 kvar
(FP 0,001), la calibración puso 3 605 transformadores de 630 kVA en SE30480 y el alimentador no convergió.
"""
from __future__ import annotations

import pytest
from test_oraculo_calibracion import _libro


def test_039_rf54_la_pot_del_mes_se_busca_en_los_registros_no_en_el_resumen(tmp_path):
    from convertersmartgrid.aplicacion import demanda_medida as dm

    ruta = tmp_path / 'c.xlsx'
    _libro(ruta, {'Cliente': [
        ['CLIENTE', 281000233],
        ['', '', 'EA', 'ERI', 'ERC', 'Pot', 'EA', 'ERI', 'ERC', 'Pot'],
        ['día', 'hora', '', '', '', '', 181934.4, 125612.9, 0.0, 498.72],     # títulos con el resumen del mes
        [3, '09:30', 120.0, 30.0, 0.0, 480.0, 120.0, 30.0, 0.0, 480.0],
        [4, '10:00', 124.68, 25.0, 0.0, 498.72, 124.68, 25.0, 0.0, 498.72],
    ]})
    dm._CLAVES_POR_LIBRO.clear()
    reg, _avisos = dm.registros_de_maxima(ruta, {'281000233': 498.72})
    fecha, q, _kw = reg['281000233']
    assert 'hora' not in fecha and '10:00' in fecha, fecha
    assert q == pytest.approx(100.0), 'el ERI del registro de las 10:00, no el del mes'


def test_039_rf55_una_fija_imposible_se_libera_aunque_el_kva_de_su_grupo_sea_dudoso():
    """039:RF-55 — con la media del mes sobre los kVA de su grupo (KVA_FUENTE_INCOHERENTE), la fija que pide más de
    cuatro veces su media se libera igual: SE30480 pedía 1 816 856 kVA y la calibración le puso 3 605 transformadores."""
    from convertersmartgrid.dominio import ajuste_cabecera as ac

    objetivo = ac.Objetivo(kw=9447.0, kvar=3000.0, medidor='M', alimentador='PA217', fecha='2026-03-03 09:30')
    horas = ac.horas_del_mes('2026-03')
    ea = 800.0 * horas                                                     # 800 kW de media, sobre sus 630 kVA
    absurda = ac.Fija('SE30480', 900.0, 1_816_856.0, clientes=['1'], derivaciones=[{'ea': ea}])
    sana = ac.Fija('SE30481', 900.0, 300.0, clientes=['2'], derivaciones=[{'ea': ea}])
    r = ac.plausibilidad_fijas(objetivo, {'SE30480': absurda, 'SE30481': sana}, p_base_escaladas=6000.0,
                               kva_grupo={'SE30480': 630.0, 'SE30481': 630.0}, horas_mes=horas)
    assert r['liberadas'] == ['SE30480']
    assert set(r['kva_fuente_incoherente']) == {'SE30480', 'SE30481'}, 'el kVA dudoso se sigue anotando'


def test_039_rf63_la_media_del_mes_se_compara_en_kva():
    """039:RF-63 — SE41303 (Ica, 2026-12-18): 468 kW con 80 kVA en la fuente y 122 kW (136 kVA) de media. Sus 508 kVA
    no pasan de cuatro veces su media en kVA y la fija queda entera; con una carga mayor se sigue liberando."""
    from convertersmartgrid.dominio import ajuste_cabecera as ac

    objetivo = ac.Objetivo(kw=9612.0, kvar=3000.0, medidor='M', alimentador='IN111', fecha='2026-12-05 12:45')
    mes = [{'ea': 90483.7, 'eri': 44763.4}]
    fijas = {'SE41303': ac.Fija('SE41303', 468.0, 198.8, clientes=['1'], derivaciones=mes),
             'SE41304': ac.Fija('SE41304', 560.0, 198.8, clientes=['2'], derivaciones=mes)}
    r = ac.plausibilidad_fijas(objetivo, fijas, p_base_escaladas=20000.0, horas_mes=744.0,
                               kva_grupo={'SE41303': 80.0, 'SE41304': 80.0})
    assert r['liberadas'] == ['SE41304']
