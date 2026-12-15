"""101:RF-28 y RF-29 — una copia de un proyecto que no converge porque no trae un regulador o un banco del original:
el conversor los repone desde el proyecto de origen, en su propia variación, conectados a las mismas barras, y lo que
no puede reponer lo dice sin dar la corrida por buena.

Caso real (LL203 de Nasca(1), 2026-12-11): la copia no traía el «ReguladorVoltaje22.9KV» del original y la media caía
a 0,67–0,69 pu con 1 046 kW de pérdidas de 3 485. La red de estas pruebas es sintética y pequeña, de tamaño aleatorio."""
from __future__ import annotations

import os
import random
import sys

import pytest

from apoyo import cargar_herramienta

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('restituir_fisico_pf.py', 'restituir_fisico_101_rf29', tools_en_path=True)


class _O:
    """Un objeto de DIgSILENT mínimo: nombre, clase, padre, hijos y atributos."""

    def __init__(self, nombre, clase, padre=None, **attrs):
        self.loc_name, self._clase, self._padre, self._hijos = nombre, clase, padre, []
        self.__dict__.update(attrs)
        if padre is not None:
            padre._hijos.append(self)

    def GetClassName(self):
        return self._clase

    def GetParent(self):
        return self._padre

    def GetFullName(self):
        base = self._padre.GetFullName() + '\\' if self._padre is not None else '\\'
        return f'{base}{self.loc_name}.{self._clase}'

    def GetContents(self, patron='*', recursivo=0):
        clase = patron.split('.', 1)[1] if '.' in patron else None
        out = []
        for h in self._hijos:
            if clase is None or h._clase == clase:
                out.append(h)
            if recursivo:
                out += h.GetContents(patron, 1)
        return out

    def CreateObject(self, clase, nombre):
        # Como en DIgSILENT, el cubículo sabe en qué barra está (``cterm``).
        return _O(nombre, clase, self, **({'cterm': self} if clase == 'StaCubic' else {}))

    def PasteCopy(self, obj, _reset=0):
        if getattr(self, 'rechaza', False):
            return 1, None
        nuevo = _O(obj.loc_name, obj._clase, self, outserv=0)
        return 0, nuevo


def _proyecto(nombre, n_barras, reguladores=(), bancos=()):
    prj = _O(nombre, 'IntPrj')
    red = _O('Red', 'ElmNet', _O('Network Data', 'IntPrjfolder', _O('Network Model', 'IntPrjfolder', prj)))
    barras = [_O(f'B{i}', 'ElmTerm', red, uknom=22.9) for i in range(n_barras)]
    for nombre_r, (h, l) in reguladores:
        r = _O(nombre_r, 'ElmVoltreg', red, outserv=0)
        r.bush = _O(f'C{nombre_r}h', 'StaCubic', barras[h], cterm=barras[h])
        r.busl = _O(f'C{nombre_r}l', 'StaCubic', barras[l], cterm=barras[l])
    for nombre_b, i in bancos:
        b = _O(nombre_b, 'ElmShnt', red, outserv=1)
        b.bus1 = _O(f'C{nombre_b}', 'StaCubic', barras[i], cterm=barras[i])
    _O('EBC', 'IntScheme', _O('Variations', 'IntPrjfolder', prj)) if reguladores else None
    return prj


class _App:
    """Converge solo si la copia tiene todos los reguladores del original (como LL203: sin el suyo, 0,69 pu)."""

    def __init__(self, copia, necesarios):
        self.copia, self.necesarios, self.flujos = copia, set(necesarios), 0

    def GetFromStudyCase(self, _clase):
        app = self

        class _Ldf:
            def Execute(self):
                app.flujos += 1
                tiene = {o.loc_name for o in app.copia.GetContents('*.ElmVoltreg', 1)}
                return 0 if app.necesarios <= tiene else 1
        return _Ldf()

    def GetActiveNetworkVariations(self):
        return []


class _Caso:
    def Activate(self):
        return 0


@pytest.fixture
def entorno(guion, monkeypatch):
    """Los proyectos por su nombre y los pasos de DIgSILENT del conversor, sin DIgSILENT."""
    import ajuste_cabecera_pf as acp
    import casos_pf
    from convertersmartgrid.adaptadores import carpeta_pf

    proyectos: dict = {}
    monkeypatch.setattr(carpeta_pf, 'nombre_de_perfil', lambda *a, **k: 'Carpeta')
    monkeypatch.setattr(carpeta_pf, 'buscar_proyecto', lambda _app, n, _c: proyectos.get(n))
    monkeypatch.setattr(carpeta_pf, 'activar_proyecto', lambda _app, n, _c: proyectos.get(n))
    monkeypatch.setattr(casos_pf, 'caso', lambda _app, rol, _anio=None: _Caso())
    monkeypatch.setattr(acp, '_etapa_ajena', lambda _app: None)
    monkeypatch.setattr(acp, '_devolver_grabacion', lambda _app, _e: None)
    monkeypatch.setattr(acp, 'nombre_de_la_propia', lambda _app, prefijo, proyecto, _av=None: f'{prefijo}{proyecto}')
    monkeypatch.setattr(acp, 'variacion_grabando',
                        lambda _app, nombre, _et: (_O(nombre, 'IntScheme', Activate=lambda: 0), True))
    return proyectos


def test_101_rf29_el_proyecto_de_origen_es_el_nombre_sin_su_numero(guion):
    assert guion.proyecto_de_origen('20261201-185159_CSG_TXT_SISTEMA_NA(1)') == '20261201-185159_CSG_TXT_SISTEMA_NA'
    assert guion.proyecto_de_origen('Sistema Norte (12)') == 'Sistema Norte'
    assert guion.proyecto_de_origen('Sistema Norte') is None
    assert guion.proyecto_de_origen('') is None


def test_101_rf29_el_prefijo_es_del_conversor_para_el_escaneo_y_las_variaciones(guion):
    """101:RF-29 — 'reponer_lo_que_no_deja_converger' en el registro, con su prefijo propio para el escaneo."""
    import ajuste_cabecera_pf as acp
    from convertersmartgrid.dominio import reglas_conversor as rc

    assert rc.regla('reponer_lo_que_no_deja_converger').ambito == 'modo'
    from convertersmartgrid.aplicacion.escaneo import PREFIJOS_PROPIOS

    assert guion.PREFIJO_REPOSICION == acp.PREFIJO_REPOSICION
    assert acp.ETAPA_DE_PREFIJO[acp.PREFIJO_REPOSICION] == 'reposicion'
    assert guion.PREFIJO_REPOSICION in {p for p, _ in PREFIJOS_PROPIOS}


@pytest.mark.parametrize('k', range(3))
def test_101_rf29_repone_el_regulador_que_falta_y_converge(guion, entorno, k):
    rnd = random.Random(SEMILLA + k)
    n = rnd.randint(4, 30)
    h, l = rnd.sample(range(n), 2)
    banco_en = rnd.randrange(n)
    origen = _proyecto('Sistema Sur', n, reguladores=[('ReguladorVoltaje22.9KV', (h, l))],
                       bancos=[('BC1', banco_en)])
    copia = _proyecto('Sistema Sur(1)', n)
    entorno.update({'Sistema Sur': origen, 'Sistema Sur(1)': copia})
    app = _App(copia, {'ReguladorVoltaje22.9KV'})
    # Rojo: tal como llega, la copia no converge.
    assert app.GetFromStudyCase('ComLdf').Execute() == 1
    informe, rc = guion.reponer_desde_origen(app, 'Sistema Sur(1)', 'Sistema Sur')
    assert rc == 0, (SEMILLA, informe)
    assert not informe['antes']['converge'] and informe['despues']['converge']
    assert sorted(r['nombre'] for r in informe['repuestos']) == ['BC1', 'ReguladorVoltaje22.9KV']
    assert informe['variacion'] == 'Reposicion_Sistema Sur(1)'
    # Las mismas barras que en el original, y el banco con su servicio del original (fuera de servicio).
    reg = next(o for o in copia.GetContents('*.ElmVoltreg', 1))
    assert (reg.bush.cterm.loc_name, reg.busl.cterm.loc_name) == (f'B{h}', f'B{l}')
    assert next(o for o in copia.GetContents('*.ElmShnt', 1)).outserv == 1
    # La variación del operador no se copia: se dice.
    assert any('EBC' in a for a in informe['avisos'])


def test_101_rf29_sin_la_barra_no_se_repone_y_no_se_da_por_buena(guion, entorno):
    origen = _proyecto('Red A', 6, reguladores=[('RV1', (0, 5))])
    copia = _proyecto('Red A(2)', 4)  # la copia no tiene B5
    entorno.update({'Red A': origen, 'Red A(2)': copia})
    informe, rc = guion.reponer_desde_origen(_App(copia, {'RV1'}), 'Red A(2)', 'Red A')
    assert rc == 1
    assert informe['repuestos'] == []
    assert informe['no_repuestos'][0]['nombre'] == 'RV1' and 'B5' in informe['no_repuestos'][0]['motivo']


def test_101_rf29_sin_origen_lo_dice_y_no_calibra(guion, entorno):
    entorno['Red B(1)'] = _proyecto('Red B(1)', 3)
    informe, rc = guion.reponer_desde_origen(_App(entorno['Red B(1)'], set()), 'Red B(1)', 'Red B')
    assert rc == 2 and 'origen' in informe['error']


def test_101_rf29_simular_no_toca_nada(guion, entorno):
    origen = _proyecto('Red C', 5, reguladores=[('RV', (1, 2))])
    copia = _proyecto('Red C(1)', 5)
    entorno.update({'Red C': origen, 'Red C(1)': copia})
    informe, rc = guion.reponer_desde_origen(_App(copia, {'RV'}), 'Red C(1)', 'Red C', simular=True)
    assert rc == 1 and informe['faltan']['ElmVoltreg'] and not copia.GetContents('*.ElmVoltreg', 1)
