"""Spec 118: lo medido en «Con proyecto» cierra la escalera que no cumplía (118:RF-50), y la SET nueva se refuerza
por carga (118:RF-51), el oráculo conoce las barras de todos los alimentadores (118:RF-52) la línea propia de la carga lleva su demanda
(118:RF-53) y los estudios no se toman de otras obras (118:RF-54)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import sys
from pathlib import Path

from convertersmartgrid.presentacion.web import services

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import cargas_pf  # noqa: E402
import obras_pf  # noqa: E402
import sistema_web  # noqa: E402

PROYECTO = 'SISTEMA_A'


def _espacio(tmp_path, escalera: dict):
    (tmp_path / 'indices').mkdir(parents=True)
    (tmp_path / 'indices' / 'escalera_resultados.json').write_text(json.dumps({PROYECTO: escalera}), encoding='utf-8')
    return SimpleNamespace(root=tmp_path)


def _leer(tmp_path) -> dict:
    return json.loads((tmp_path / 'indices' / 'escalera_resultados.json').read_text(encoding='utf-8'))[PROYECTO]


def _fila(alim: str, converge: bool = True) -> dict:
    return {'caso': 'Con proyecto', 'alimentador': alim, 'converge': converge}


def test_118_rf50_en_norma_con_sus_obras_cierra_la_escalera(tmp_path):
    """118:RF-50 — el que quedó en «a_set_nueva» y DIgSILENT deja en norma con sus obras pasa a «cumple»; el que sigue
    con violaciones, el que no tiene obra activa y el que ya cumplía no se tocan."""
    ws = _espacio(tmp_path, {
        'AL5': {'resultado': 'a_set_nueva', 'cumple': False, 'huella': 'h5', 'por_feeder': {'escalones': []}},
        'AL2': {'resultado': 'a_set_nueva', 'cumple': False, 'huella': 'h2'},
        'AL7': {'resultado': 'no_cumple', 'cumple': False, 'huella': 'h7'},
        'AL9': {'resultado': 'cumple', 'cumple': True, 'huella': 'h9', 'cuando': '2026-12-13T10:00:00'}})
    filas = [_fila('AL5'), _fila('AL2'), _fila('AL7'), _fila('AL9')]
    violaciones = [{'caso': 'Con proyecto', 'alimentador': 'AL2', 'tipo': 'sobrecarga'},
                   {'caso': 'Cargas nuevas', 'alimentador': 'AL5', 'tipo': 'tension_baja'}]
    informes = [{'rol': 'con', 'obras_activas': ['Obra_expreso_AL5', 'Obra_seccion_AL5', 'Obra_seccion_AL2',
                                                 'Obra_seccion_AL9']}]
    assert services.escaleras_resueltas_por_lo_medido(ws, PROYECTO, filas, violaciones, informes, 'tk1') == ['AL5']
    guardado = _leer(tmp_path)
    assert guardado['AL5']['resultado'] == 'cumple' and guardado['AL5']['cumple'] is True
    assert guardado['AL5']['resultado_previo'] == 'a_set_nueva' and 'tk1' in guardado['AL5']['cumple_por']
    assert guardado['AL5']['huella'] == 'h5' and guardado['AL5']['por_feeder'] == {'escalones': []}
    assert guardado['AL2']['resultado'] == 'a_set_nueva'          # sigue con una violación en «Con proyecto»
    assert guardado['AL7']['resultado'] == 'no_cumple'            # sin obra suya activa
    assert guardado['AL9']['cuando'] == '2026-12-13T10:00:00'     # ya cumplía: no se reescribe


def test_118_rf50_sin_converger_o_sin_el_caso_no_cierra_nada(tmp_path):
    """118:RF-50 — un flujo que no converge, o un «Con proyecto» que falló, no da nada por resuelto."""
    ws = _espacio(tmp_path, {'AL5': {'resultado': 'a_set_nueva', 'cumple': False}})
    obras = [{'rol': 'con', 'obras_activas': ['Obra_expreso_AL5']}]
    assert services.escaleras_resueltas_por_lo_medido(ws, PROYECTO, [_fila('AL5', False)], [], obras, 't') == []
    fallido = [{'rol': 'con', 'error': 'no convergió', 'obras_activas': ['Obra_expreso_AL5']}]
    assert services.escaleras_resueltas_por_lo_medido(ws, PROYECTO, [_fila('AL5')], [], fallido, 't') == []
    assert _leer(tmp_path)['AL5']['resultado'] == 'a_set_nueva'

def test_118_rf51_circuitos_que_dejan_el_tramo_en_su_limite():
    """118:RF-51 — los circuitos en paralelo reparten la carga: 110 % con uno pide dos; lo que cabe no cambia."""
    assert obras_pf.circuitos_para_carga(109.9, 1, 100.0) == 2
    assert obras_pf.circuitos_para_carga(317.0, 1, 100.0) == 4
    assert obras_pf.circuitos_para_carga(150.0, 2, 100.0) == 3
    assert obras_pf.circuitos_para_carga(99.0, 1, 100.0) == 1
    assert obras_pf.circuitos_para_carga(100.4, 1, 100.0) == 2


class _Linea:
    def __init__(self, nombre: str, amperios: float, limite_a: float):
        self.loc_name, self.nlnum, self._a, self._lim = nombre, 1, amperios, limite_a

    def GetAttribute(self, atributo: str):
        assert atributo == 'c:loading'
        return 100.0 * self._a / (self._lim * self.nlnum)


def test_118_rf51_la_set_nueva_refuerza_y_mide_otra_vez(monkeypatch):
    """118:RF-51 — solo los tramos sobre el límite cambian, se mide otra vez y queda dicho en los avisos."""
    flujos = []
    monkeypatch.setattr(obras_pf, 'flujo_de_carga', lambda app: flujos.append(1) or {'converged': True})
    nueva, rama, sana = _Linea('SETN_A_N1', 440.0, 400.0), _Linea('LNE_CARGA', 438.0, 400.0), _Linea('LNE_OTRA', 50.0, 400.0)
    fila = {'avisos': []}
    hechos = obras_pf._reforzar_por_carga(None, [nueva, rama, sana], 100.0, fila)
    assert (nueva.nlnum, rama.nlnum, sana.nlnum) == (2, 2, 1)
    assert {h['tramo'] for h in hechos} == {'SETN_A_N1', 'LNE_CARGA'}
    assert all(h['carga_pct'] <= 100.0 and h['circuitos_antes'] == 1 for h in hechos)
    assert len(flujos) >= 2 and 'SETN_A_N1 de 1 a 2 circuitos' in fila['avisos'][0]


def test_118_rf51_sin_converger_no_toca_nada(monkeypatch):
    """118:RF-51 — sin flujo convergido no hay carga que leer: nada cambia."""
    monkeypatch.setattr(obras_pf, 'flujo_de_carga', lambda app: {'converged': False})
    linea, fila = _Linea('SETN_A_N1', 800.0, 400.0), {'avisos': []}
    assert obras_pf._reforzar_por_carga(None, [linea], 100.0, fila) == [] and linea.nlnum == 1 and not fila['avisos']

class _Barra:
    def __init__(self, nombre: str, kv: float):
        self.loc_name, self.uknom = nombre, kv


class _Alim:
    def __init__(self, nombre: str, barras):
        self.loc_name, self._b = nombre, barras

    def GetObjs(self, clase: str):
        assert clase == 'ElmTerm'
        return self._b


def test_118_rf52_las_barras_de_media_de_todos_los_alimentadores():
    """118:RF-52 — de cada alimentador del proyecto, sus barras de media (las de baja no) y ninguno vacío."""
    app = SimpleNamespace(GetCalcRelevantObjects=lambda patron: [
        _Alim('A1', [_Barra('B1', 10.0), _Barra('BT1', 0.38)]), _Alim('A2', [_Barra('B2', 22.9)]),
        _Alim('A3', [_Barra('BT3', 0.22)])])
    assert obras_pf.barras_media_de_todos(app) == {'A1': ['B1'], 'A2': ['B2']}


def test_118_rf52_el_mapa_del_oraculo_lleva_el_sistema_y_encima_el_plan():
    """118:RF-52 — los alimentadores leídos con su red mandan; los demás entran con sus barras para no juzgarlos."""
    datos = {'barras_media_sistema': {'A1': ['B1'], 'A2': ['B2']},
             'alimentadores': {'A1': {'barras_media': ['B1', 'B1b']}, 'A3': {}}}
    assert services.barras_por_alimentador(datos) == {'A1': ['B1', 'B1b'], 'A2': ['B2']}
    assert services.barras_por_alimentador({'alimentadores': {'A1': {'barras_media': ['B1']}}}) == {'A1': ['B1']}


def test_118_rf52_el_oraculo_no_juzga_las_barras_de_otro_alimentador():
    """118:RF-52 — con el mapa entero, la barra de otro alimentador queda fuera de lo que se juzga del evaluado."""
    from convertersmartgrid.adaptadores.optimizacion_oraculo import Oraculo

    ora = SimpleNamespace(barras_alimentador={'A1': ['B1'], 'A2': ['B2']}, activas=lambda k: [])
    assert Oraculo._fuera_de_lo_medido(ora, [], 0, 'A1') == {'B2'}
    solo_plan = SimpleNamespace(barras_alimentador={'A1': ['B1']}, activas=lambda k: [])
    assert Oraculo._fuera_de_lo_medido(solo_plan, [], 0, 'A1') == set()

def test_118_rf53_circuitos_por_la_demanda_de_la_carga():
    """118:RF-53 — los circuitos que llevan la corriente bajo el límite; nunca menos de los que tiene."""
    assert cargas_pf.circuitos_por_demanda(410.0, 340.0, 1, 100.0) == 2
    assert cargas_pf.circuitos_por_demanda(300.0, 340.0, 1, 100.0) == 1
    assert cargas_pf.circuitos_por_demanda(100.0, 340.0, 2, 100.0) == 2
    assert cargas_pf.circuitos_por_demanda(410.0, 0.0, 1, 100.0) == 1


class _Obj:
    def __init__(self, clase: str, nombre: str, **kw):
        self._c, self.loc_name = clase, nombre
        self.__dict__.update(kw)

    def GetClassName(self):
        return self._c


class _Etapa:
    def __init__(self, objetos):
        self._o = objetos

    def GetContents(self, *a):
        return self._o


class _Variacion:
    def __init__(self, objetos):
        self.loc_name, self._e = 'Carga_X', [_Etapa(objetos)]

    def GetContents(self, *a):
        return self._e


def test_118_rf53_la_linea_propia_de_la_carga_toma_sus_circuitos():
    """118:RF-53 — 6,9 MW a 10 kV por un conductor de 340 A: dos circuitos, en el mismo objeto de su variación."""
    tipo = SimpleNamespace(sline=0.34, uline=10.0)
    ln = _Obj('ElmLne', 'LNE_SU_X', typ_id=tipo, nlnum=1)
    carga = _Obj('ElmLod', 'SU_X', plini=6.908, qlini=1.403, scale0=1.0)
    cambio = cargas_pf.linea_a_su_demanda(_Variacion([ln, carga]), 100.0)
    assert ln.nlnum == 2 and cambio['circuitos_antes'] == 1 and cambio['circuitos'] == 2
    assert 400.0 < cambio['corriente_a'] < 410.0


def test_118_rf53_sin_linea_propia_o_si_ya_la_lleva_nada():
    """118:RF-53 — una carga sin línea propia o que ya cabe no cambia."""
    carga = _Obj('ElmLod', 'SU_X', plini=0.5, qlini=0.1, scale0=1.0)
    assert cargas_pf.linea_a_su_demanda(_Variacion([carga]), 100.0) is None
    ln = _Obj('ElmLne', 'LNE_SU_X', typ_id=SimpleNamespace(sline=0.34, uline=10.0), nlnum=1)
    assert cargas_pf.linea_a_su_demanda(_Variacion([ln, carga]), 100.0) is None and ln.nlnum == 1

def test_118_rf54_otro_expreso_u_otro_trabajo_cambian_la_huella_de_las_obras():
    """118:RF-54 — lo que deja la zona y el trabajo entran en la huella; lo mismo da la misma."""
    filas = [{'alimentador': 'A1', 'elegida': None}]
    con_set = {'set_nueva': {'solucion': 'set_nueva', 'obras': [{'variacion': 'Obra_set_nueva_A1'}]}}
    con_expreso = {'set_nueva': {'solucion': 'expreso', 'obras': [{'variacion': 'Obra_expreso_A1'}]}}
    h = sistema_web.huella_obras_de
    assert h({'id': 'j1'}, con_set, filas) != h({'id': 'j1'}, con_expreso, filas)
    assert h({'id': 'j1'}, con_set, filas) != h({'id': 'j2'}, con_set, filas)
    assert h({'id': 'j1'}, con_set, filas) == h({'id': 'j1'}, dict(con_set), list(filas))
