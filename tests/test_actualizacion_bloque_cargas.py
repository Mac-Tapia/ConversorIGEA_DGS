"""Spec 042 (RF-152, RF-153): actualizar el bloque de cargas nuevas sin rehacer las obras.

Caso real (Pisco, 2026-12-07): con el libro nuevo de cargas, el «Con proyecto» que seguía a la aplicación reabría la
escalera en AL209, PA217, CHI201, SI112 y SI213, que ya tenían sus 11 obras, y volvía a probar variantes. El usuario:
«en caso con proyecto déjalos los proyectos u obras, solo verifica si converge, ya no hagas cambios» y «cada vez que
actualicemos las cargas nuevas en bloque así debe ser la metodología, pero si es desde cero continúa el flujo como está
en el conversor con su escalera normal». Los dobles de DIgSILENT y de la web de estas pruebas son sintéticos.
"""
from __future__ import annotations

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.aplicacion.obras_pf import es_obra_de, reparto_del_bloque


def test_042_rf152_la_obra_es_de_su_alimentador_y_el_enlace_de_los_dos():
    """042:RF-152 — ``Obra_<clase>_<alim>`` con su número, y el enlace de los dos alimentadores que une; un alimentador
    que solo se le parece no la reclama."""
    assert es_obra_de('Obra_terna_AL209_2', 'AL209')
    assert es_obra_de('Obra_migracion_SI112', 'SI112')
    assert es_obra_de('Obra_enlace_SI213_SI112', 'SI112') and es_obra_de('Obra_enlace_SI213_SI112', 'SI213')
    assert not es_obra_de('Obra_terna_AL2091', 'AL209')
    assert not es_obra_de('Carga_X_AL209_20261207', 'AL209')


def test_042_rf152_el_bloque_separa_lo_que_ya_tiene_obras_de_lo_que_empieza_de_cero():
    """042:RF-152 — con las obras activas en «Con proyecto», los alimentadores que ya tienen alguna solo se verifican;
    los demás siguen la escalera."""
    obras = ['Obra_terna_AL209_2', 'Obra_regulador_PA217_2', 'Obra_enlace_SI213_SI112', 'Carga_X_PI101_20261207']
    reparto = reparto_del_bloque(obras, ['AL209', 'PA217', 'SI112', 'SI213', 'PI101'])
    assert reparto['con_obras'] == {'AL209': ['Obra_terna_AL209_2'], 'PA217': ['Obra_regulador_PA217_2'],
                                    'SI112': ['Obra_enlace_SI213_SI112'], 'SI213': ['Obra_enlace_SI213_SI112']}
    assert reparto['desde_cero'] == ['PI101']
    # Desde cero: ninguna obra, todo por la escalera.
    assert reparto_del_bloque([], ['AL209'])['desde_cero'] == ['AL209']


class _Obj:
    def __init__(self, nombre):
        self.loc_name = nombre


class _Caso(_Obj):
    def __init__(self, nombre, app, obras, converge):
        super().__init__(nombre)
        self.app, self.obras, self.converge = app, obras, converge

    def Activate(self):
        self.app.activo = self


class _Ldf:
    def __init__(self, app):
        self.app, self.iopt_net = app, 0

    def Execute(self):
        return 0 if self.app.activo.converge else 1


class _App:
    def __init__(self):
        self.activo = None

    def GetActiveStudyCase(self):
        return self.activo

    def GetActiveNetworkVariations(self):
        return [_Obj(n) for n in self.activo.obras]

    def GetFromStudyCase(self, _clase):
        return _Ldf(self)

    def IsLdfValid(self):
        return self.activo.converge

    def GetOutputWindow(self):
        raise RuntimeError('sin ventana')


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_guion_bloque', tools_en_path=True)


@pytest.mark.parametrize('converge', [True, False])
def test_042_rf152_el_guion_verifica_con_proyecto_y_vuelve(guion, monkeypatch, converge):
    """042:RF-152 — el guion de cargas mide «Con proyecto» con sus obras como están, dice qué obras tiene cada
    alimentador marcado y deja activo el caso que estaba."""
    monkeypatch.setattr(guion, 'flujo_de_carga',
                        lambda app, **_k: {'converged': bool(app.activo.converge), 'return_code': 0})
    app = _App()
    sin = _Caso('Sin proyecto', app, [], True)
    con = _Caso('Con proyecto', app, ['Obra_terna_AL209_2', 'Carga_X_AL209_20261207'], converge)
    app.activo = sin
    hecho = guion.verificar_con_proyecto(app, con, ['AL209', 'PI101'])
    assert hecho['caso'] == 'Con proyecto' and hecho['converge'] is converge
    assert hecho['con_obras'] == {'AL209': ['Obra_terna_AL209_2']} and hecho['desde_cero'] == ['PI101']
    assert app.activo is sin


class _Web:
    def __init__(self, informe):
        self.informe = informe


@pytest.fixture()
def sistema(monkeypatch):
    h = cargar_herramienta('sistema_web.py', 'sistema_web_bloque', tools_en_path=True)
    llamadas = []
    monkeypatch.setattr(h, 'con_proyecto', lambda web, proyecto, feeders, **kw: llamadas.append((feeders, kw)) or 0)
    monkeypatch.setattr(h.CADENA, 'anotar', lambda *a, **k: None)
    monkeypatch.setattr(h.CADENA, 'empezar', lambda *a, **k: None)
    monkeypatch.setattr(h.CADENA, 'error', lambda *a, **k: None)
    return h, llamadas


def test_042_rf153_con_obras_solo_se_verifica_y_desde_cero_va_por_la_escalera(sistema, capsys):
    """042:RF-153 — tras aplicar el bloque, los alimentadores con obras no relanzan la escalera: se dice si «Con
    proyecto» converge; los que no tienen ninguna, la escalera normal."""
    h, llamadas = sistema
    verificado = {'caso': 'Con proyecto', 'converge': True, 'mensajes': [],
                  'con_obras': {'AL209': ['Obra_terna_AL209_2']}, 'desde_cero': ['PI101']}
    rc = h.con_proyecto_tras_bloque(None, 'P', ['AL209', 'PI101'], verificado)
    assert rc == 0 and llamadas == [(['PI101'], {})]
    salida = capsys.readouterr().out
    assert 'AL209' in salida and 'converge' in salida and 'no se tocan' in salida


def test_042_rf153_todo_con_obras_y_sin_converger_lo_dice_y_no_cambia_nada(sistema, capsys):
    """042:RF-153 — si «Con proyecto» no converge con el bloque nuevo, se dice con los mensajes de DIgSILENT y no se
    lanza la escalera ni se toca ninguna obra."""
    h, llamadas = sistema
    verificado = {'caso': 'Con proyecto', 'converge': False, 'mensajes': ['Maximum number of iterations reached'],
                  'con_obras': {'AL209': ['Obra_terna_AL209_2']}, 'desde_cero': []}
    assert h.con_proyecto_tras_bloque(None, 'P', ['AL209'], verificado) == 1
    assert llamadas == []
    assert 'Maximum number of iterations reached' in capsys.readouterr().out


def test_042_rf153_sin_verificacion_o_rehacer_obras_sigue_la_escalera_de_todos(sistema):
    """042:RF-153 — sin la verificación del guion (una web anterior) o con ``--rehacer-obras``, el flujo de siempre."""
    h, llamadas = sistema
    assert h.con_proyecto_tras_bloque(None, 'P', ['AL209'], None) == 0
    verificado = {'converge': True, 'con_obras': {'AL209': ['Obra_terna_AL209_2']}, 'desde_cero': []}
    assert h.con_proyecto_tras_bloque(None, 'P', ['AL209'], verificado, rehacer_obras=True) == 0
    assert llamadas == [(['AL209'], {}), (['AL209'], {'rehacer_obras': True})]
