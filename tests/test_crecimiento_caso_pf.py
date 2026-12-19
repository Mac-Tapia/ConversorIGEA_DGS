"""004:RF-125 — la tasa de crecimiento sobre un caso de DIgSILENT: todas las cargas × factor salvo las del bloque, solo
en el escenario activo, con lo de antes guardado para deshacerlo y la convergencia antes y después."""
from __future__ import annotations

import json
import os
import random

import pytest

from apoyo import cargar_herramienta

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


class _Carga:
    def __init__(self, nombre, scale0):
        self.loc_name, self.scale0 = nombre, scale0

    def GetFullName(self):
        return f'red\\{self.loc_name}.ElmLod'

    def GetAttribute(self, _a):
        return self.scale0


class _Escenario:
    loc_name = 'Escenario'

    def __init__(self):
        self.guardado = 0

    def Save(self):
        self.guardado += 1


class _App:
    def __init__(self, cargas, escenario):
        self.cargas, self.escenario = cargas, escenario
        caso = type('C', (), {'loc_name': 'Cargas nuevas', 'Activate': lambda s: 0})()
        self.carpeta = type('F', (), {'GetContents': lambda s, *_a: [caso]})()
        self.ldf = type('L', (), {'Execute': lambda s: 0})()

    def GetProjectFolder(self, _t):
        return self.carpeta

    def GetActiveScenario(self):
        return self.escenario

    def GetCalcRelevantObjects(self, _f):
        return self.cargas

    def GetFromStudyCase(self, _c):
        return self.ldf


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('crecimiento_caso_pf.py', 'crecimiento_caso_004')


@pytest.fixture(autouse=True)
def _proyecto(monkeypatch):
    from convertersmartgrid.adaptadores import carpeta_pf
    monkeypatch.setattr(carpeta_pf, 'activar_proyecto', lambda app, ruta, carpeta: None if ruta == 'NO' else object())
    monkeypatch.setattr(carpeta_pf, 'nombre_de_perfil', lambda: 'carpeta')


@pytest.mark.parametrize('k', range(3))
def test_004_rf125_escala_todas_salvo_las_del_bloque_y_se_deshace(guion, k):
    rnd = random.Random(SEMILLA + k)
    existentes = [_Carga(f'C{i}', rnd.uniform(0.2, 3.0)) for i in range(rnd.randint(2, 30))]
    bloque = [_Carga(f'B{i}_27', 1.0) for i in range(rnd.randint(1, 5))]
    antes = {c.loc_name: c.scale0 for c in existentes}
    escenario = _Escenario()
    app = _App(existentes + bloque, escenario)
    factor = 1 + rnd.choice((0.03, 0.07, 0.1))
    informe, rc = guion.escalar(app, 'P', 'Cargas nuevas', factor, {c.loc_name for c in bloque}, None)
    assert rc == 0 and informe['escaladas'] == len(existentes), (SEMILLA, informe)
    assert all(c.scale0 == pytest.approx(antes[c.loc_name] * factor) for c in existentes), SEMILLA
    assert all(c.scale0 == 1.0 for c in bloque) and sorted(informe['sin_escalar']) == sorted(c.loc_name for c in bloque)
    assert escenario.guardado == 1 and informe['antes']['converge'] and informe['despues']['converge']
    deshecho, rc = guion.escalar(app, 'P', 'Cargas nuevas', factor, {c.loc_name for c in bloque}, informe)
    assert rc == 0 and all(c.scale0 == pytest.approx(antes[c.loc_name]) for c in existentes), SEMILLA


def test_004_rf125_sin_escenario_ni_proyecto_no_escribe(guion):
    cargas = [_Carga('C1', 2.0)]
    informe, rc = guion.escalar(_App(cargas, None), 'P', 'Cargas nuevas', 1.07, set(), None)
    assert rc == 2 and 'escenario' in informe['error'] and cargas[0].scale0 == 2.0
    informe, rc = guion.escalar(_App(cargas, _Escenario()), 'NO', 'Cargas nuevas', 1.07, set(), None)
    assert rc == 2 and 'proyecto' in informe['error'] and cargas[0].scale0 == 2.0


def test_004_rf125_no_se_repite_si_ya_esta_escalado_y_si_el_caso_se_recreo(guion):
    """004:RF-125 — con el mismo informe: si las cargas ya tienen su ×factor no se escalan otra vez; si el caso se volvió
    a crear desde «Sin proyecto» (scale0 de antes), se escalan."""
    cargas = [_Carga('C1', 2.0), _Carga('C2', 0.5)]
    app = _App(cargas, _Escenario())
    informe, _ = guion.escalar(app, 'P', 'Cargas nuevas', 1.07, set(), None)
    otra, rc = guion.escalar(app, 'P', 'Cargas nuevas', 1.07, set(), None, anterior=informe)
    assert rc == 0 and otra['ya_escalado'] == 2 and cargas[0].scale0 == pytest.approx(2.14)
    recreadas = [_Carga('C1', 2.0), _Carga('C2', 0.5)]                     # el caso nuevo, desde «Sin proyecto»
    nuevo, rc = guion.escalar(_App(recreadas, _Escenario()), 'P', 'Cargas nuevas', 1.07, set(), None, anterior=informe)
    assert rc == 0 and not nuevo.get('ya_escalado') and recreadas[0].scale0 == pytest.approx(2.14)


def test_004_rf126_las_cargas_sin_tension_no_crecen(guion):
    """004:RF-126 — las cargas de un alimentador fuera de servicio (sin tensión tras el flujo) quedan como estaban."""
    viva, muerta = _Carga('C1', 2.0), _Carga('C2', 0.5)
    viva.IsEnergized = lambda: 1
    muerta.IsEnergized = lambda: 0
    informe, rc = guion.escalar(_App([viva, muerta], _Escenario()), 'P', 'Cargas nuevas', 1.07, set(), None)
    assert rc == 0 and informe['escaladas'] == 1 and informe['sin_tension'] == 1
    assert viva.scale0 == pytest.approx(2.14) and muerta.scale0 == 0.5


@pytest.mark.parametrize('k', range(3))
def test_004_rf162_el_que_no_aguanta_la_tasa_lleva_lo_que_converge_y_los_demas_entera(guion, k):
    """004:RF-162 — un alimentador que colapsa con la tasa lleva la parte que converge; los demás, la tasa entera, y el
    caso guardado converge (Ica, 2026-12-18: IN111 a 0,561 p.u. tiraba los 30 de «Cargas nuevas»)."""
    rnd = random.Random(SEMILLA + k)
    grupos = {f'A{i}': [_Carga(f'A{i}_{j}', 1.0) for j in range(rnd.randint(1, 4))] for i in range(rnd.randint(2, 40))}
    cargas = [c for g in grupos.values() for c in g]
    debil, tope = rnd.choice(sorted(grupos)), rnd.uniform(0.1, 0.9)
    guardadas = []
    escenario = _Escenario()
    app = _App(cargas, escenario)
    app.ldf = type('L', (), {'Execute': lambda s: int(any(c.scale0 > 1 + 0.1 * tope + 1e-9 for c in grupos[debil]))})()
    escenario.Save = lambda: guardadas.append(app.ldf.Execute())
    factor = {c.loc_name: 1.1 for c in cargas}
    de = {c.loc_name: f for f, g in grupos.items() for c in g}
    informe, rc = guion.escalar(app, 'P', 'Cargas nuevas', factor, set(), None, alimentador_de=de)
    assert rc == 0 and set(informe['topes']) == {debil}, (SEMILLA, informe.get('topes'))
    assert tope - 1 / 16 - 1e-9 <= informe['topes'][debil] <= tope, SEMILLA
    assert all(c.scale0 == pytest.approx(1.1) for f, g in grupos.items() if f != debil for c in g), SEMILLA
    assert guardadas == [0]
    otra, rc = guion.escalar(app, 'P', 'Cargas nuevas', factor, set(), None, anterior=informe, alimentador_de=de)
    assert rc == 0 and otra['ya_escalado'] == len(cargas), SEMILLA


def test_004_rf162_un_caso_que_ya_no_converge_no_se_toca(guion):
    """004:RF-162 — si el caso no converge antes de la tasa, no se escribe nada."""
    cargas, escenario = [_Carga('C1', 2.0)], _Escenario()
    app = _App(cargas, escenario)
    app.ldf = type('L', (), {'Execute': lambda s: 1})()
    informe, rc = guion.escalar(app, 'P', 'Cargas nuevas', 1.07, set(), None)
    assert rc == 1 and 'no converge antes' in informe['error'] and cargas[0].scale0 == 2.0 and not escenario.guardado


def _calibracion(rnd, i):
    """Un alimentador calibrado sin tasa: escaladas con su escala, fijas a 1 y pérdidas en la cabecera."""
    base = {f'E{i}_{k}': [rnd.uniform(50, 400), 10.0] for k in range(rnd.randint(2, 20))}
    escala = rnd.uniform(0.2, 0.7)
    sed = {s: [p * escala, q * escala] for s, (p, q) in base.items()}
    p_esc = sum(v[0] for v in sed.values())
    for k in range(rnd.randint(1, 4)):
        base[f'F{i}_{k}'] = sed[f'F{i}_{k}'] = [p_esc * rnd.uniform(0.1, 0.8), 20.0]
    total = sum(v[0] for v in sed.values())
    return {'sed': sed, 'escrita': base, 'cabecera': {'kw': total * 1.03}}


@pytest.mark.parametrize('k', range(3))
def test_004_rf158_cada_cabecera_crece_la_tasa_sin_tocar_fijas_ni_bloque(guion, k):
    """004:RF-158: cada cabecera crece la tasa pedida y las fijas y el bloque no se tocan."""
    rnd = random.Random(SEMILLA + k)
    cal = {f'A{i}': _calibracion(rnd, i) for i in range(rnd.randint(1, 6))}
    factores, avisos = guion.factores_por_alimentador(cal, 0.05)
    assert not avisos, SEMILLA
    for c in cal.values():
        carga = sum(p * factores.get(s, 1.0) for s, (p, _q) in c['sed'].items())
        perdidas = (c['cabecera']['kw'] - sum(v[0] for v in c['sed'].values())) * 1.05 ** 2
        assert carga + perdidas == pytest.approx(1.05 * c['cabecera']['kw'])
    cargas = [_Carga(s, v[0] / c['escrita'][s][0]) for c in cal.values() for s, v in c['sed'].items()]
    bloque = _Carga('NUEVA_1', 1.0)
    antes = {c.loc_name: c.scale0 for c in cargas}
    app = _App([*cargas, bloque], _Escenario())
    informe, rc = guion.escalar(app, 'P', 'Cargas nuevas', factores, set(), None)
    assert rc == 0 and bloque.scale0 == 1.0
    for c in cargas:
        assert c.scale0 == pytest.approx(antes[c.loc_name] * factores.get(c.loc_name, 1.0))
        if c.loc_name.startswith('F'):
            assert c.scale0 == antes[c.loc_name]
    otra, _rc = guion.escalar(app, 'P', 'Cargas nuevas', factores, set(), None, anterior=informe)
    assert otra['ya_escalado'] == len(factores)
    guion.escalar(app, 'P', 'Cargas nuevas', factores, set(), informe)
    assert {c.loc_name: c.scale0 for c in cargas} == pytest.approx(antes)


def test_004_rf158_dice_el_que_no_puede_crecer(guion):
    solo_fijas = {'sed': {'F': [4500.0, 900.0]}, 'escrita': {'F': [4500.0, 900.0]}, 'cabecera': {'kw': 4600.0}}
    casi_todo_fijo = {'sed': {'G': [600.0, 90.0], 'E': [4.0, 1.0]}, 'escrita': {'G': [600.0, 90.0], 'E': [200.0, 50.0]},
                      'cabecera': {'kw': 606.0}}
    factores, avisos = guion.factores_por_alimentador({'A': solo_fijas, 'B': casi_todo_fijo}, 0.05)
    assert factores == {'E': 1.05}
    assert [a.split(':')[0] for a in avisos] == ['A', 'B']


def test_004_rf158_la_sed_con_medicion_crece_y_el_cliente_fijo_no(guion):
    # M es una SED medida (escala 1), E una escalada y F la SED de un cliente fijo.
    cal = {'A': {'sed': {'M': [300.0, 60.0], 'E': [100.0, 20.0], 'F': [600.0, 90.0]},
                 'escrita': {'M': [300.0, 60.0], 'E': [250.0, 50.0], 'F': [600.0, 90.0]},
                 'fijas': [{'cliente': '1', 'sed': 'F'}], 'cabecera': {'kw': 1000.0}}}
    factores, avisos = guion.factores_por_alimentador(cal, 0.10)
    assert not avisos and factores == {'M': pytest.approx(1.25), 'E': pytest.approx(1.25)}


def test_004_rf158_descuenta_la_tasa_que_ya_lleva_la_calibracion(guion, tmp_path):
    plan = tmp_path / 'plan.json'
    plan.write_text(json.dumps({'feeder': 'A', 'crecimiento': 0.05}), encoding='utf-8')
    cal = {'A': {'sed': {'E': [1050.0, 10.0]}, 'escrita': {'E': [2000.0, 20.0]}, 'fijas': [], 'cabecera': {'kw': 1050.0}}}
    ya = guion.tasas_de_los_planes([plan])
    factores, _avisos = guion.factores_por_alimentador(cal, 0.10, ya)
    assert 1050.0 * factores['E'] == pytest.approx(1100.0), '10 % sobre lo medido (1 000 kW), no sobre el 5 %'
    factores, avisos = guion.factores_por_alimentador(cal, 0.05, ya)
    assert factores == {} and 'ya lleva' in avisos[0]
