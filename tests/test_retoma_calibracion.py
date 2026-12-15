"""028:RF-51 y 039:RF-50, RF-51: una calibración interrumpida se retoma, y un alimentador no para a los demás.

Ica, 2026-12-04: se canceló para que Nasca fuera primero; el usuario pidió que no se perdiera nada al volver, para
cualquier alimentador, sistema o empresa. Nasca, el mismo día: LL204, con una máxima de 5 348 kW, rompió el flujo común
y dejó sin calibrar a los 13.
"""
from __future__ import annotations

import importlib.util
import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.dominio.ajuste_cabecera import (NO_CONVERGE_SOLO, MedidaConjunta, cuadrar_conjunto,
                                                       objetivo_de, reparto_inicial)
from convertersmartgrid.presentacion.web import services

RAIZ = Path(__file__).resolve().parents[1]


class _Ws:
    def __init__(self):
        self.calibraciones, self.retomas = {}, {}
        self.lock = SimpleNamespace(__enter__=lambda *a: None, __exit__=lambda *a: None)
        self.guardado = 0

    def save(self):
        self.guardado += 1


class _Lock:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _informe(kw=1000.0, factor=0.37, **extra):
    return {'objetivo': {'medidor': 'M1', 'kw': kw, 'kvar': 100.0, 'fecha': '2026-06-19 19:15:00'},
            'criterio_fijas': 'coincidente', 'factor_escala': factor, **extra}


def test_028_rf51_lo_interrumpido_se_retoma_con_la_misma_medida(monkeypatch):
    """028:RF-51 — la calibración que no terminó guarda el factor de su último flujo bueno con la firma de su medida; la
    siguiente con la misma medida lo recibe en su plan, con otra medida no, y la que vale lo borra."""
    monkeypatch.setattr(services, 'firma_de_calibracion', lambda ws, m, kw, kvar, fecha, criterio, *_a, **_k: f'{m}|{kw}|{fecha}')
    ws = _Ws()
    ws.lock = _Lock()
    services._guardar_retoma(ws, 'P_ICA', 'IC103', _informe(cancelado=True), None)
    retoma = services.retoma_del_plan(ws, 'P_ICA', None, 'IC103', 'M1|1000.0|2026-06-19 19:15:00')
    assert retoma and retoma['factor_escala'] == pytest.approx(0.37) and retoma['cancelado'] is True
    assert services.retoma_del_plan(ws, 'P_ICA', None, 'IC103', 'M1|999.0|2026-06-19 19:15:00') is None, 'otra medida'
    assert services.retoma_del_plan(ws, 'P_ICA', None, 'IC104', 'M1|1000.0|2026-06-19 19:15:00') is None
    # Un informe con error no deja retoma; uno calibrado con la misma medida la borra.
    services._guardar_retoma(ws, 'P_ICA', 'IC105', _informe(error='sin DIgSILENT'), None)
    assert 'IC105' not in ws.retomas[services.clave_calibracion('P_ICA', None)]
    ws.calibraciones[services.clave_calibracion('P_ICA', None)] = {
        'IC103': {'cuadrado': True, 'firma': 'M1|1000.0|2026-06-19 19:15:00'}}
    services._guardar_retoma(ws, 'P_ICA', 'IC103', _informe(cuadrado=True), None)
    assert services.retoma_del_plan(ws, 'P_ICA', None, 'IC103', 'M1|1000.0|2026-06-19 19:15:00') is None


def test_028_rf51_el_guion_arranca_desde_la_retoma():
    """028:RF-51 — el guion toma el factor de la retoma, también sobre el arranque del oráculo, y no a un imposible."""
    sys.path.insert(0, str(RAIZ / 'tools'))
    spec = importlib.util.spec_from_file_location('ajuste_cabecera_pf_retoma', RAIZ / 'tools' / 'ajuste_cabecera_pf.py')
    guion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guion)
    hechos = []
    rep = SimpleNamespace(causa=None, con_factores=lambda a: hechos.append(a) or ('nuevo', a))
    imposible = SimpleNamespace(causa={'estado': 'X'}, con_factores=lambda a: pytest.fail('el imposible no se mueve'))
    salen = guion._desde_la_retoma({'A': rep, 'B': imposible, 'C': rep},
                                   {'A': {'retoma': {'factor_escala': 0.42}}, 'B': {'retoma': {'factor_escala': 0.5}},
                                    'C': {'retoma': None}})
    assert salen['A'] == ('nuevo', 0.42) and salen['B'] is imposible and salen['C'] is rep and hechos == [0.42]
    fuente = inspect.getsource(guion)
    assert fuente.count('_desde_la_retoma(') >= 3, 'en el cuadre de uno y en el del proyecto'


def _guion():
    sys.path.insert(0, str(RAIZ / 'tools'))
    spec = importlib.util.spec_from_file_location('ajuste_cabecera_pf_083', RAIZ / 'tools' / 'ajuste_cabecera_pf.py')
    guion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guion)
    return guion


def test_083_rf37_el_oraculo_corre_con_centrales_por_sus_zonas():
    """083:RF-37, 083:RF-6 — una central ya no apaga el oráculo del proyecto: el alimentador con central entra con sus dos zonas,
    cada una con sus SED y sus tramos (aguas abajo, los de la parte de la central)."""
    fuente = inspect.getsource(_guion()._arranque_del_oraculo)
    assert 'hay central en un tramo' not in fuente, 'la central ya no lo apaga'
    assert "p['zc']['parte'].tramos" in fuente and '_clave_zona(f, z)' in fuente
    assert "p['zc']['zonas'][z]" in fuente


def test_083_rf37_lo_que_aparta_el_oraculo_entra_quieto_en_digsilent():
    """083:RF-37, 039:RF-51 — el oráculo dice a quién apartó, y en DIgSILENT entra quieto, con su causa, sin retoma."""
    from convertersmartgrid.adaptadores.oraculo_calibracion import Arranque

    a = Arranque(apartados={'LL204': {'estado': NO_CONVERGE_SOLO, 'texto': 'LL204: rompe'}})
    assert a.informe()['apartados'] == {'LL204': {'estado': NO_CONVERGE_SOLO, 'texto': 'LL204: rompe'}}
    fuente = inspect.getsource(_guion()._ejecutar_proyecto)
    i = fuente.index("del_oraculo.get('apartados')")
    assert 'quietas = set(quietas) | set(apartados)' in fuente[i:i + 900]
    assert fuente.index("del_oraculo.get('apartados')") < fuente.index('_desde_la_retoma(repartos'), 'sin retoma'


def test_039_rf50_el_plan_aparta_la_maxima_que_su_balance_no_admite():
    """039:RF-50 — la fila con ``balance_imposible`` no entra al plan: con varios se dice y siguen los demás; solo, para."""
    fuente = inspect.getsource(services.ajuste_plan)
    i = fuente.index("if fila.get('balance_imposible'):")
    assert i < fuente.index('objetivo = objetivo_de(fila)'), 'antes de tomar su objetivo'
    bloque = fuente[i:i + 700]
    assert 'raise UserError' in bloque and 'avisos.append' in bloque and 'continue' in bloque


def _proyecto(n):
    repartos, objetivos = {}, {}
    for i in range(n):
        kva = {f'A{i}_S{j}': 100.0 for j in range(10)}
        o = objetivo_de({'medidor': f'M{i}', 'alimentador': f'A{i}', 'kw': 400.0, 'kvar': 50.0,
                         'fecha': '2026-06-19 19:15:00'})
        repartos[f'A{i}'] = reparto_inicial(o, {}, {s: (k * 0.5, k * 0.1) for s, k in kva.items()}, kva)
        objetivos[f'A{i}'] = o
    return repartos, objetivos


def test_039_rf51_el_que_rompe_el_flujo_comun_se_aparta_y_los_demas_cuadran():
    """039:RF-51 — LL204 con una máxima imposible subía su factor hasta que el flujo común no convergía, y las mitades y
    los remedios para todos dejaban sin calibrar a los 13. El que se dispara solo se aparta con su último reparto bueno;
    los demás cuadran en ese mismo flujo."""
    repartos, objetivos = _proyecto(3)
    objetivos['A2'] = objetivo_de({'medidor': 'M2', 'alimentador': 'A2', 'kw': 5348.0, 'kvar': 50.0,
                                   'fecha': '2026-06-19 19:15:00'})

    def flujo(reps):
        if reps['A2'].totales()[0] > 900.0:                       # solo él rompe la red
            return MedidaConjunta(False, motivo='Newton-Raphson no converge')
        kw = {k: r.totales()[0] * 1.02 for k, r in reps.items()}
        return MedidaConjunta(True, kw=kw, kvar={k: r.totales()[1] for k, r in reps.items()},
                              carga_kw={k: r.totales()[0] for k, r in reps.items()})

    res = cuadrar_conjunto(repartos, objetivos, flujo, tolerancia=0.005, max_flujos=40)
    assert res.imposibles['A2']['estado'] == NO_CONVERGE_SOLO and 'los demás siguen' in res.imposibles['A2']['texto']
    assert not res.remedios, 'sin remedios para toda la red'
    for k in ('A0', 'A1'):
        assert abs(res.medida.kw[k] - objetivos[k].kw) / objetivos[k].kw <= 0.005, (k, res.medida.kw[k])


def test_039_rf51_si_suben_varios_no_se_culpa_a_uno():
    """039:RF-51 — si todos suben a la vez, la red no converge por todos: siguen las mitades y los remedios."""
    from convertersmartgrid.dominio.ajuste_cabecera import _clave_que_rompe_el_flujo

    bueno = {k: SimpleNamespace(a=1.0) for k in 'ABC'}
    assert _clave_que_rompe_el_flujo({'A': SimpleNamespace(a=1.5), 'B': SimpleNamespace(a=1.4),
                                      'C': SimpleNamespace(a=1.0)}, bueno, 'ABC', {}) is None
    k, rep = _clave_que_rompe_el_flujo({'A': SimpleNamespace(a=1.73), 'B': SimpleNamespace(a=1.05),
                                        'C': SimpleNamespace(a=1.0)}, bueno, 'ABC', {})
    assert k == 'A' and rep is bueno['A']
    assert _clave_que_rompe_el_flujo({'A': SimpleNamespace(a=3.0)}, {'A': SimpleNamespace(a=1.0)}, 'A', {}) is None
