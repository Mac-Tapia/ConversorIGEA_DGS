"""004:RF-125 — la tasa de crecimiento sobre un caso de DIgSILENT: todas las cargas × factor salvo las del bloque, solo
en el escenario activo, con lo de antes guardado para deshacerlo y la convergencia antes y después."""
from __future__ import annotations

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
