"""Spec 108 T35 a T37 — las obras del PIDE con su año de entrada en el VAD (108:RF-29 a RF-34).

Usuario, 2026-12-05: «todo el planeamiento vinculado año a año». Las obras son sintéticas (niveles «N1» y «N2», sistemas
«S1» y «S2», moneda «XUS»); la tasa, la vida útil, los años y la fórmula salen de un registro sintético o del real. Los
valores esperados se calculan a mano.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion.vad import VadError
from convertersmartgrid.aplicacion.vad.pide_vad import (CONTRATO_V2, VadNivel, anio_de_corte, anualidad_por_anio,
                                                        incorporar_pide, lineas_fuera_del_vnr, pide_desde_dict)
from convertersmartgrid.dominio import util
from convertersmartgrid.dominio.obra_por_anio import ObraPorAnio, obras_desde_filas
from convertersmartgrid.dominio.registro_normativo import cargar_registro

RAIZ = Path(__file__).resolve().parents[1]
FORMULA = ('(aVNR0 + OyM0 + suma(n, aDVNR / (1 + i) ** (n - 1) + DOyM / 2)) / '
           '(POT0 + suma(n, DPOT / (1 + i) ** (n - 1)))')


def _registro(tmp_path, *, tasa=0.25, vida=10, anios=4, estado='vigente_comprobada', sin=()):
    reglas = [{'clave': c, 'valor': v, 'cita_literal': f'«{c}»', 'lineas': '1'} for c, v in (
        ('vad.frc', round(util.frc(tasa, vida), 6)), ('vad.vida_util_anios', vida), ('vad.tasa_actualizacion', tasa),
        ('vad.pide.anios', anios), ('vad.formula.pide_ajustado', FORMULA)) if c not in sin]
    datos = {'esquema': 'registro_normativo_v1', 'normas': [{
        'acto': 'tdr-sintetico', 'titulo': 'TdR sintético', 'estado_juridico': estado, 'sha256': 'c' * 64,
        'vigencia_desde': '2001-01-01', 'reglas': reglas}]}
    ruta = tmp_path / f'reg_{tasa}_{vida}_{anios}_{estado}_{len(sin)}' / 'tdr.json'
    ruta.parent.mkdir()
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    return cargar_registro(ruta.parent)


def _obra(nombre, anio, costo=100.0, nivel='N1', sistema='S1'):
    return ObraPorAnio(obra=nombre, anio_entrada=anio, costo=costo, alimentador=f'{sistema}-A1', sistema=sistema,
                       nivel=nivel)


def test_obra_del_anio_3_suma_desde_el_3(tmp_path):
    """108:RF-30 — una obra con año de entrada 3 no suma a la anualidad de los años 0 a 2 y sí desde el 3, con su costo
    por el FRC; otra del año 0 suma desde el 0."""
    r = anualidad_por_anio(_registro(tmp_path), [_obra('O3', 3), _obra('O0', 0, costo=40.0)], anios=5)
    f = util.frc(0.25, 10)
    assert r.anualidad[:3] == pytest.approx([40 * f] * 3)
    assert r.anualidad[3:] == pytest.approx([140 * f] * 3)
    assert [x.estado for x in r.obras] == ['suma', 'suma']


def test_tasa_y_vida_util_salen_del_registro(tmp_path):
    """108:RF-31 — la anualidad sale de la tasa y la vida útil del registro, no de constantes: con otro registro cambia;
    con una vida de 2 años la obra deja de sumar al cumplirla; sin la regla, o con una que no obliga, no hay anualidad."""
    obras = [_obra('O1', 1)]
    a = anualidad_por_anio(_registro(tmp_path, tasa=0.25, vida=10), obras, anios=4)
    b = anualidad_por_anio(_registro(tmp_path, tasa=0.08, vida=20), obras, anios=4)
    assert a.anualidad[1] == pytest.approx(100 * util.frc(0.25, 10))
    assert b.anualidad[1] == pytest.approx(100 * util.frc(0.08, 20))
    assert (a.tasa, a.vida_util_anios, b.tasa, b.vida_util_anios) == (0.25, 10, 0.08, 20)
    assert set(a.reglas) == {'vad.tasa_actualizacion', 'vad.vida_util_anios'}
    corta = anualidad_por_anio(_registro(tmp_path, vida=2), obras, anios=4)
    f2 = util.frc(0.25, 2)
    assert corta.anualidad == pytest.approx((0, 100 * f2, 100 * f2, 0, 0))
    with pytest.raises(VadError, match='vad.vida_util_anios'):
        anualidad_por_anio(_registro(tmp_path, sin=('vad.vida_util_anios',)), obras, anios=4)
    with pytest.raises(VadError, match='no obliga'):
        anualidad_por_anio(_registro(tmp_path, estado='prepublicada'), obras, anios=4)


def test_con_el_registro_real(tmp_path):
    """108:RF-31 — con el registro real, la anualidad de una obra es su costo por el FRC de la tasa a la que remite el TdR
    (art. 79 de la LCE) y su vida útil registrada, el mismo factor que publica el TdR."""
    reg = cargar_registro(RAIZ / 'config' / 'vad', RAIZ / 'config' / 'normativa')
    r = anualidad_por_anio(reg, [_obra('O2', 2)], anios=4)
    assert r.frc == pytest.approx(reg.regla('vad.frc').regla.valor, abs=1e-6)
    assert r.anualidad == pytest.approx((0, 0, 100 * r.frc, 100 * r.frc, 100 * r.frc))


def test_lo_que_el_vad_ya_reconoce_no_se_duplica(tmp_path):
    """108:RF-32 — la obra que el VAD reconoce en la empresa modelo y la que entra hasta el corte del VNR no suman; la
    misma obra dos veces se rechaza; las filas del motor de la 030, una por variación de la misma obra, son una sola."""
    reg = _registro(tmp_path)
    obras = [_obra('Reconocida', 1), _obra('Antes del corte', 0), _obra('Nueva', 1)]
    r = anualidad_por_anio(reg, obras, anios=4, anio_base=2030, anio_corte_vnr=2030, reconocidas=['Reconocida'])
    assert {x.obra.obra: x.estado for x in r.obras} == {'Reconocida': 'reconocida_en_vad', 'Antes del corte': 'en_el_vnr',
                                                       'Nueva': 'suma'}
    assert r.anualidad[1] == pytest.approx(100 * util.frc(0.25, 10))
    with pytest.raises(VadError, match='dos veces'):
        anualidad_por_anio(reg, [_obra('O1', 1), _obra('O1', 1)], anios=4)
    filas = [{'alimentador': 'S1-A1', 'nombre': 'Banco', 'anio': 2, 'variacion': f'v{k}', 'costo': 10.0} for k in (1, 2)]
    assert obras_desde_filas(filas) == [ObraPorAnio('Banco', 2, 10.0, alimentador='S1-A1')]
    with pytest.raises(ValueError, match='dos veces'):
        obras_desde_filas([filas[0], {**filas[1], 'anio': 3}])


def test_el_vinculo_sin_duplicar_esta_en_la_matriz():
    """108:RF-32 — la regla de no duplicar es la del vínculo «vad consume de pide» de la matriz de los módulos: el VAD
    lee las obras del PIDE y resta lo que ya reconoce (el PIDE no lee nada del VAD; 009:RF-20)."""
    v = json.loads((RAIZ / 'config' / 'modulos' / 'vinculos.json').read_text(encoding='utf-8'))
    vad = v['modulos']['vad']['consume_de']
    assert any(x['modulo'] == 'pide' and 'duplicar' in x['para_que'] for x in vad)


def test_el_informe_lista_las_obras_despues_del_corte_del_vnr(tmp_path):
    """108:RF-33 — las obras que entran después del corte del VNR se nombran, con su año; sin corte se dice que no se
    sabe; el corte va como «AAAA-12-31» o el año."""
    r = anualidad_por_anio(_registro(tmp_path), [_obra('Antes', 0), _obra('Despues', 2, sistema='S2')], anios=4,
                           anio_base=2026, anio_corte_vnr=anio_de_corte('2026-12-31'))
    assert [o.obra for o in r.fuera_del_vnr] == ['Despues']
    lineas = lineas_fuera_del_vnr(r.fuera_del_vnr, anio_base=2026, anio_corte_vnr=2026)
    assert '31-12-2026' in lineas[0] and len(lineas) == 2
    assert 'Despues' in lineas[1] and '(2028)' in lineas[1] and 'S2' in lineas[1]
    assert 'no se puede decir' in lineas_fuera_del_vnr([], anio_base=2026, anio_corte_vnr=None)[0]
    assert anio_de_corte(2025) == 2025
    with pytest.raises(VadError, match='AAAA-12-31'):
        anio_de_corte('2025-06-30')


def test_inversion_y_vnr_por_anio_para_la_tir(tmp_path):
    """108:RF-34 — la inversión entra en el flujo de la TIR el año de entrada de cada obra, y el VNR de cada año es el
    real más las obras en servicio; una obra sin costo es un hueco nombrado, nunca cero."""
    obras = [_obra('O1', 1, 30.0), _obra('O3', 3, 50.0), _obra('Sin costo', 2, None)]
    r = anualidad_por_anio(_registro(tmp_path), obras, anios=4, vnr_real=1000.0)
    assert r.inversion == (0.0, 30.0, 0.0, 50.0, 0.0)
    assert r.vnr == (1000.0, 1030.0, 1030.0, 1080.0, 1080.0)
    assert any('Sin costo' in a and 'hueco' in a for a in r.avisos)


def _pide_v2(**cambios):
    datos = {'contrato': CONTRATO_V2, 'id': 'pide-sintetico-2', 'estado': 'aprobado', 'acto_aprobacion': 'rcd-sintetica',
             'periodo': '2041-2045', 'moneda': 'XUS', 'huella': 'e' * 64, 'anio_base': 2041,
             'niveles': {'N1': {'oym': [2.0, 4.0], 'demanda': [1.0, 2.5]}},
             'obras': [{'obra': 'O1', 'anio_entrada': 1, 'costo': 40.0, 'nivel': 'N1', 'sistema': 'S1'},
                       {'obra': 'O2', 'anio_entrada': 2, 'costo': 20.0, 'nivel': 'N1', 'sistema': 'S1'}]}
    datos.update(cambios)
    return pide_desde_dict(datos)


def test_vad_ajustado_con_las_obras_por_anio(tmp_path):
    """108:RF-29, 108:RF-30 — con el contrato v2, aΔVNR(n) es la anualidad de las obras en servicio el año n: la del año 2
    lleva la obra del 1 y la del 2; el VAD ajustado sale de la fórmula registrada y coincide con el cálculo a mano."""
    base = {'N1': VadNivel(anualidad=100.0, oym=10.0, demanda=10.0)}
    r = incorporar_pide(_registro(tmp_path, anios=2), base, _pide_v2(), ambito_fonafe=True, periodo='2041-2045',
                        moneda='XUS', anio_corte_vnr=2040)
    f = util.frc(0.25, 10)
    numerador = 100 + 10 + (40 * f / 1 + 2 / 2) + (60 * f / 1.25 + 4 / 2)
    denominador = 10 + 1.0 / 1 + 2.5 / 1.25
    assert r.incorporado and r.vad_ajustado['N1'] == pytest.approx(numerador / denominador)
    assert r.por_anio['N1'].anualidad == pytest.approx((0, 40 * f, 60 * f))
    assert [o.obra for o in r.total.fuera_del_vnr] == ['O1', 'O2']


@pytest.mark.parametrize('cambio,texto', [
    ({'anio_base': None}, 'anio_base'), ({'obras': None}, 'obras'),
    ({'obras': [{'obra': 'X', 'anio_entrada': 0, 'costo': 1.0, 'nivel': 'N9', 'sistema': 'S1'}]}, 'nivel'),
    ({'obras': [{'obra': 'X', 'anio_entrada': -1, 'costo': 1.0, 'nivel': 'N1', 'sistema': 'S1'}]}, 'año de entrada'),
    ({'obras': [{'obra': 'X', 'anio_entrada': 0, 'costo': -1.0, 'nivel': 'N1', 'sistema': 'S1'}]}, 'no negativo'),
])
def test_contrato_v2_invalido_se_rechaza(cambio, texto):
    """108:RF-29 — un PIDE v2 sin año base, sin obras, con una obra de otro nivel, un año negativo o un costo negativo se
    rechaza nombrando el campo."""
    with pytest.raises(VadError, match=texto):
        _pide_v2(**cambio)


class _Ctx:
    def check_cancel(self):
        pass

    def progress(self, *a):
        pass

    def log(self, *a):
        pass


def test_la_linea_deja_las_obras_fuera_del_vnr_en_el_informe(tmp_path):
    """108:RF-33, 108:RF-30 — la línea del VAD, con el PIDE v2 del caso, escribe la anualidad año a año y nombra en el
    apartado del PIDE del informe las obras que entran después del corte del VNR."""
    from convertersmartgrid.adaptadores.vad.linea import CONTENIDO, PIDE_POR_ANIO, armar_linea
    from convertersmartgrid.aplicacion.vad.estudio import carpeta_estudio, crear_estudio
    from convertersmartgrid.dominio.perfil_empresa import PerfilEmpresa

    reg = cargar_registro(RAIZ / 'config' / 'vad', RAIZ / 'config' / 'normativa')
    anios = reg.regla('vad.pide.anios').regla.valor
    espacio = tmp_path / 'espacio'
    estudio = crear_estudio(espacio, PerfilEmpresa(nombre='Distribuidora Sintética Norte'), grupo=1,
                            periodo='2041-2045', version_tdr='rcd-174-2025-os-cd', ambito_fonafe=True)
    pide = {'contrato': CONTRATO_V2, 'id': 'pide-sintetico-3', 'estado': 'aprobado', 'acto_aprobacion': 'rcd-sintetica',
            'periodo': '2041-2045', 'moneda': 'XUS', 'huella': 'f' * 64, 'anio_base': 2041,
            'niveles': {'N1': {'oym': [1.0] * anios, 'demanda': [1.0] * anios}},
            'obras': [{'obra': 'Ya ejecutada', 'anio_entrada': 0, 'costo': 10.0, 'nivel': 'N1', 'sistema': 'S1'},
                      {'obra': 'Refuerzo', 'anio_entrada': 3, 'costo': 10.0, 'nivel': 'N1', 'sistema': 'S1'}]}
    caso = tmp_path / 'pide.json'
    caso.write_text(json.dumps({'base': {'N1': {'anualidad': 100.0, 'oym': 10.0, 'demanda': 10.0}}, 'pide': pide,
                                'ambito_fonafe': True, 'moneda': 'XUS', 'vnr_corte': '2041-12-31',
                                'vnr_real': 500.0}), encoding='utf-8')
    linea = armar_linea(_Ctx(), espacio, estudio.id, {}, {'pide': str(caso)}, reg)
    paso = linea['pasos']['pide']
    assert paso['estado'] == 'OK' and paso['fuera_del_vnr'] == ['Refuerzo'], paso
    carpeta = carpeta_estudio(espacio, estudio.id)
    contenido = json.loads((carpeta / CONTENIDO).read_text(encoding='utf-8'))['resultados']['12']
    textos = [b for b in contenido if isinstance(b, str)]
    assert any('31-12-2041' in t for t in textos) and any('Refuerzo' in t and '(2044)' in t for t in textos)
    por_anio = json.loads((carpeta / PIDE_POR_ANIO).read_text(encoding='utf-8'))
    assert por_anio['total']['inversion'][3] == 10.0 and por_anio['total']['vnr'][3] == 510.0
