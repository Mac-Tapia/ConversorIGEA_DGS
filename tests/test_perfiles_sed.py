"""Los perfiles de medición por SED en la calibración (spec 118, RF-78 a RF-85)."""
from __future__ import annotations

import importlib.util
import math
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest

from convertersmartgrid.adaptadores import perfiles_sed as ps
from convertersmartgrid.aplicacion.cargas_pf import leer_demandas
from convertersmartgrid.presentacion.web import services
from convertersmartgrid.presentacion.web.workspace import Workspace

MAXIMA = datetime(2026, 3, 10, 19, 0)
FP = 0.96


def _dias(desde: datetime, dias: int):
    return [desde + timedelta(minutes=15 * i) for i in range(96 * dias)]


def _texto(ruta: Path, filas) -> Path:
    cab = ['CODSED', 'Fecha-Hora', 'Factor', 'kwh_Totalizador', 'kW_SED', 'kW_SED_CORREGIDO']
    with ruta.open('w', encoding='utf-8-sig', newline='') as fh:
        fh.write('\t'.join(cab) + '\n')
        for sed, t, fac, lec, kw, kwc in filas:
            fh.write('\t'.join('' if v is None else str(v) for v in (sed, t, fac, lec, kw, kwc)) + '\n')
    return ruta


def _libro(ruta: Path, hojas) -> Path:
    wb = openpyxl.Workbook()
    wb.active.title = 'Resumen'
    wb.active.append(['SED', 'P. instalada kVA'])
    for sed, filas in hojas.items():
        h = wb.create_sheet(sed)
        h.append(['Fecha/Hora', 'P_kW', 'Q_kVAr', 'S_kVA'])
        for t, p, q in filas:
            h.append([t, p, q, math.hypot(p, q)])
    wb.save(ruta)
    return ruta


def _cos(kw, t):
    return (t, kw, kw)


@pytest.fixture
def carpeta(tmp_path):
    """S1 solo en el texto; S2 solo en el libro, sin la hora; S3 en los dos; S4 a cero; S5 fuera de sus kVA."""
    d = tmp_path / 'perfiles'
    d.mkdir()
    marzo, febrero = _dias(datetime(2026, 3, 9), 3), _dias(datetime(2026, 2, 1), 2)
    filas = [('S1', t, 20, 10.0 / 80, 10.0, 40.0 if t == MAXIMA else 10.0) for t in marzo]
    filas += [('S3', t, 20, 30.0 / 80, 30.0, 30.0) for t in marzo]
    filas += [('S4', t, 20, 0, 0, 0) for t in marzo]
    filas += [('S5', t, 20, 500.0 / 80, 500.0, 500.0) for t in marzo]
    _texto(d / 'unificado.txt', filas)
    _libro(d / 'por_sed.xlsx', {
        'S2': [(t, 70.0 if t == febrero[50] else 25.0, -5.0) for t in febrero],
        'S3': [(t, 29.0, 3.0) for t in marzo]})
    return d


def test_cada_sed_toma_su_valor_en_la_maxima_de_su_cabecera(carpeta, tmp_path):
    """118:RF-78, 118:RF-80, 118:RF-81, 118:RF-82 — la media de la hora; el archivo con reactiva gana; sin la hora, el
    máximo del último mes medido; a cero o por encima de sus kVA, a revisar; la que no está, en ninguna parte."""
    hecho = ps.indexar(carpeta, tmp_path / 'indice')
    assert hecho['sed'] == 5 and {f['archivo'] for f in hecho['fuentes']} == {'unificado.txt', 'por_sed.xlsx'}
    kva = {s: 100.0 for s in ('S1', 'S2', 'S3', 'S4', 'S5', 'S9')}
    buenas, revisar = ps.demandas_en_la_maxima(tmp_path / 'indice', kva, MAXIMA, kva, fp=FP)
    v = {d['sed']: d for d in buenas}
    assert set(v) == {'S1', 'S2', 'S3'} and {d['sed'] for d in revisar} == {'S4', 'S5'}
    assert v['S1']['kw'] == pytest.approx((40 + 3 * 10) / 4) and v['S1']['origen'] == 'máxima'
    assert v['S1']['kvar'] == pytest.approx(v['S1']['kw'] * math.tan(math.acos(FP)), abs=1e-2)
    assert (v['S3']['kw'], v['S3']['kvar'], v['S3']['archivo']) == (29.0, 3.0, 'por_sed.xlsx')
    assert (v['S2']['kw'], v['S2']['kvar'], v['S2']['origen']) == (70.0, 5.0, 'máximo del mes')     # Q en valor absoluto
    assert v['S2']['fecha'].startswith('2026-02-01')
    motivos = {d['sed']: d['motivo'] for d in revisar}
    assert 'cero' in motivos['S4'] and 'potencia instalada' in motivos['S5']


def test_el_mes_sin_factor_sale_de_la_lectura(tmp_path):
    """118:RF-79 — el último mes trae solo la lectura: sus kW son la lectura por el factor y las veces por hora."""
    sept, octubre = _dias(datetime(2026, 9, 29), 2), _dias(datetime(2026, 10, 1), 2)
    azar = random.Random(118)
    lecturas = {t: round(azar.uniform(0.1, 0.4), 4) for t in sept + octubre}
    f = _texto(tmp_path / 'u.txt', [('S1', t, 40, lecturas[t], lecturas[t] * 160, lecturas[t] * 160) for t in sept]
               + [('S1', t, None, lecturas[t], None, None) for t in octubre])
    ps.indexar(f, tmp_path / 'i', trozo=37)                                # en trozos pequeños da lo mismo
    t0 = octubre[60]
    (d,), revisar = ps.demandas_en_la_maxima(tmp_path / 'i', ['S1'], t0, {'S1': 100.0}, fp=FP)
    assert not revisar and d['kw'] == pytest.approx(sum(lecturas[t] for t in octubre[60:64]) / 4 * 160, rel=1e-4)


def test_lo_que_no_es_creible_se_aparta(tmp_path):
    """118:RF-82 — dos archivos que no coinciden, un pico suelto sobre cero y un salto imposible del medidor."""
    marzo = _dias(datetime(2026, 3, 9), 3)
    d = tmp_path / 'p'
    d.mkdir()
    _texto(d / 'u.txt', [('A', t, 1, 1, 60.0, 60.0) for t in marzo]
           + [('B', t, 1, 1, 0, 60.0 if i == 5 else 0.0) for i, t in enumerate(marzo)]
           + [('C', t, 1, 1, 0, 9e6 if i == 5 else (0.0 if t >= MAXIMA else 20.0)) for i, t in enumerate(marzo)])
    _libro(d / 'l.xlsx', {'A': [(t, 20.0, 2.0) for t in marzo]})
    ps.indexar(d, tmp_path / 'i')
    buenas, revisar = ps.demandas_en_la_maxima(tmp_path / 'i', 'ABC', MAXIMA, dict.fromkeys('ABC', 100.0), fp=FP)
    assert [(x['sed'], x['kw']) for x in buenas] == [('C', 20.0)]
    motivos = {x['sed']: x['motivo'] for x in revisar}
    assert 'veces' in motivos['A'] and 'pico suelto' in motivos['B']


def test_unas_horas_con_valor_en_un_mes_en_cero_no_son_demanda(tmp_path):
    """118:RF-82 — ocho registros seguidos con valor en un mes en cero se apartan: son del medidor, no de la SED."""
    mes = _dias(datetime(2026, 3, 1), 28)
    d = tmp_path / 'p'
    d.mkdir()
    _texto(d / 'u.txt', [('A', t, 1, 1, 0, 80.0 if 2400 <= i < 2408 else 0.0) for i, t in enumerate(mes)]
           + [('B', t, 1, 1, 0, 0.0 if t >= MAXIMA else 20.0) for t in mes])
    ps.indexar(d, tmp_path / 'i')
    buenas, revisar = ps.demandas_en_la_maxima(tmp_path / 'i', 'AB', MAXIMA, dict.fromkeys('AB', 100.0), fp=FP)
    assert [x['sed'] for x in buenas] == ['B']
    assert [(x['sed'], 'pico suelto' in x['motivo']) for x in revisar] == [('A', True)]


def test_un_archivo_que_no_son_perfiles_no_borra_los_que_hay(carpeta, tmp_path):
    """118:RF-78 — la plantilla de 3.1 no es un perfil, y un archivo sin perfiles deja el índice como estaba."""
    destino = tmp_path / 'indice'
    version = ps.indexar(carpeta, destino)['version']
    libro = tmp_path / 'tres_uno.xlsx'
    wb = openpyxl.Workbook()
    wb.active.append(['SED', 'Kw', 'Kvar'])
    wb.active.append(['S1', 5, 1])
    wb.save(libro)
    assert ps.archivos_de_perfiles(libro) == []
    with pytest.raises(ps.PerfilesError, match='no trae perfiles'):
        ps.indexar(libro, destino)
    assert ps.leer_indice(destino)['version'] == version


def test_la_recalibracion_los_toma_en_la_maxima_y_deja_los_libros(carpeta, tmp_path):
    """118:RF-78, 118:RF-80, 118:RF-83 — de la ruta del operador al plan: la SED de un cliente fijo no se toca, y el libro
    entregado es la plantilla de 3.1 con los mismos valores."""
    ws = Workspace(id='w', root=tmp_path / 'ws')
    log: list[str] = []
    assert services.demandas_por_sed_de_la_cadena(ws, SimpleNamespace(log=log.append), 'P', str(carpeta)) == []
    kva = {'S1': 100.0, 'S2': 100.0, 'S3': 100.0, 'S4': 100.0, 'S9': 50.0}
    medidas, avisos = services.medidas_en_la_maxima(ws, 'P', 'A1', MAXIMA.isoformat(' '), kva, ['S3'], FP)
    assert {d['sed'] for d in medidas} == {'S1', 'S2'}
    assert '2 SED con su medición' in avisos[0] and 'S4' in avisos[0] and '1 con el máximo de su mes' in avisos[0]
    libro = next(ws.out_dir.glob('demandas_por_sed_*P.xlsx'))
    leidas = leer_demandas(libro)
    assert not leidas.errores and {d.sed_code if hasattr(d, 'sed_code') else d.para_pf()['sed'] for d in leidas.filas} == {
        'S1', 'S2'}
    assert list(ws.out_dir.glob('demandas_por_sed_*_por_revisar.xlsx'))
    assert {d['sed'] for d in services.sed_medidas_de(ws, 'P', ['S1', 'S9'])} == {'S1'}
    # Lo último que sube el operador manda.
    services._guardar_sed_medidas(ws, 'P', [{'sed': 'S9', 'hoja': 'A1', 'kw': 1.0, 'kvar': 0.0}])
    assert [d['sed'] for d in services.medidas_en_la_maxima(ws, 'P', 'A1', MAXIMA.isoformat(), kva, [], FP)[0]] == ['S9']


def test_mediciones_nuevas_no_dejan_el_alimentador_por_calibrado(carpeta, tmp_path):
    """118:RF-84 — con la misma máxima, unas mediciones nuevas de sus SED obligan a recalibrar; las de otras, no."""
    ws = Workspace(id='w', root=tmp_path / 'ws')
    previa = {'sed': {'S1': {}, 'S9': {}}}
    assert services.medidas_al_dia(ws, 'P', previa)
    services.demandas_por_sed_de_la_cadena(ws, SimpleNamespace(log=lambda _t: None), 'P', str(carpeta))
    assert not services.medidas_al_dia(ws, 'P', previa)
    assert services.medidas_al_dia(ws, 'P', {'sed': {'S9': {}}})
    assert services.medidas_al_dia(ws, 'P', {**previa, 'version_medidas': services.version_sed_medidas(ws, 'P')})
    services._guardar_sed_medidas(ws, 'P', [{'sed': 'S1', 'hoja': 'A1', 'kw': 1.0, 'kvar': 0.0}])
    assert not services.medidas_al_dia(ws, 'P', previa)


def test_la_sed_medida_conserva_su_transformador():
    """118:RF-85 — una SED con su propia medición no recibe propuesta de transformador aunque pase del 100 %."""
    tools = Path(__file__).resolve().parents[1] / 'tools'
    sys.path.insert(0, str(tools))
    spec = importlib.util.spec_from_file_location('ajuste_118_85', tools / 'ajuste_cabecera_pf.py')
    guion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guion)
    sobre = [{'sed': 'S1', 'kva_carga': 216.0}, {'sed': 'S2', 'kva_carga': 216.0}]
    medidas = guion.claves_medidas({'sed_medidas': [{'sed': 's1', 'kw': 1, 'kvar': 0}]})
    guion.proponer_transformadores(sobre, {}, None, medidas=medidas)
    assert 'conserva su potencia instalada' in sobre[0]['propuesta']['motivo']
    assert 'conserva' not in sobre[1]['propuesta']['motivo']


def test_la_sed_escalada_conserva_su_transformador():
    """118:RF-86 — una escalada sobre el 100 % se lista sin otro transformador; la fija sigue con el de catálogo."""
    tools = Path(__file__).resolve().parents[1] / 'tools'
    sys.path.insert(0, str(tools))
    spec = importlib.util.spec_from_file_location('ajuste_118_86', tools / 'ajuste_cabecera_pf.py')
    guion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guion)
    sobre = [{'sed': 'S1', 'kva_carga': 216.0, 'tipo': 'escalada'}, {'sed': 'S2', 'kva_carga': 216.0, 'tipo': 'fija'}]
    guion.proponer_transformadores(sobre, {}, None)
    assert sobre[0]['propuesta'] == {'kva': None, 'motivo': 'escalada: conserva su potencia instalada'}
    assert 'conserva' not in sobre[1]['propuesta']['motivo']
