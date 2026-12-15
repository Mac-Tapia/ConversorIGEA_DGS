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


def test_042_rf161_todo_con_obras_y_sin_converger_sigue_la_escalera_desde_ellas(sistema, capsys):
    """042:RF-161 — si «Con proyecto» no converge con el bloque nuevo, no se para: las obras se conservan y la escalera
    sigue desde ellas hasta que converja (usuario, 11-12: «nada debe quedar parado ni sin converger»)."""
    h, llamadas = sistema
    verificado = {'caso': 'Con proyecto', 'converge': False, 'mensajes': ['Maximum number of iterations reached'],
                  'con_obras': {'AL209': ['Obra_terna_AL209_2']}, 'desde_cero': []}
    assert h.con_proyecto_tras_bloque(None, 'P', ['AL209'], verificado) == 0
    assert llamadas == [(['AL209'], {'desde_sus_obras': True})]
    salida = capsys.readouterr().out
    assert 'Maximum number of iterations reached' in salida and 'la escalera sigue desde ellas' in salida


def test_042_rf154_la_norma_tras_el_bloque_dice_quien_queda_fuera_y_por_que():
    """042:RF-154 — con lo medido en «Con proyecto» tras el bloque, fuera de norma el que pasa la cargabilidad o sale de
    la banda de tensión; Nasca (07-12): NA205 con un elemento al 248 %."""
    from convertersmartgrid.aplicacion.obras_pf import fuera_de_norma_tras_bloque

    estados = {'NA205': {'tension_minima': [0.97, 'B1'], 'tension_maxima': [1.01, 'B2'],
                         'cargabilidad_maxima': [248.0, 'L_NA205_7']},
               'NA102': {'tension_minima': [0.93, 'B9'], 'tension_maxima': [1.0, 'B0'], 'cargabilidad_maxima': [80.0, 'L']},
               'NA203': {'tension_minima': [0.96, 'B'], 'tension_maxima': [1.02, 'B'], 'cargabilidad_maxima': [99.0, 'L']},
               'NA301': {'tension_minima': None, 'tension_maxima': None, 'cargabilidad_maxima': None}}
    fuera = fuera_de_norma_tras_bloque(estados, 0.95, 1.05, 100.0)
    assert sorted(fuera) == ['NA102', 'NA205']
    assert 'L_NA205_7 al 248 %' in fuera['NA205'] and '0.930 p.u. en B9' in fuera['NA102']


class _Elm:
    def __init__(self, objs):
        self.objs = objs

    def GetObjs(self, clase):
        return self.objs.get(clase, [])


class _Res(_Obj):
    def __init__(self, nombre, uknom=None, **attrs):
        super().__init__(nombre)
        self.uknom, self.attrs = uknom, attrs

    def HasResults(self):
        return True

    def GetAttribute(self, attr):
        if attr not in self.attrs:
            raise AttributeError(attr)
        return self.attrs[attr]


def test_042_rf154_el_guion_mide_la_norma_de_los_que_tienen_obras(guion, monkeypatch):
    """042:RF-154 — si «Con proyecto» converge, el guion mide en los alimentadores con obras la peor tensión de media y
    la mayor cargabilidad de líneas y transformadores, y dice cuáles quedan fuera de norma; sin los alimentadores
    (``alims``), como la RF-152."""
    monkeypatch.setattr(guion, 'flujo_de_carga', lambda app, **_k: {'converged': True, 'return_code': 0})
    app = _App()
    sin = _Caso('Sin proyecto', app, [], True)
    con = _Caso('Con proyecto', app, ['Obra_terna_NA205_2', 'Carga_X_NA205_20261207'], True)
    app.activo = sin
    elm = _Elm({'ElmTerm': [_Res('B1', 22.9, **{'m:u': 0.98}), _Res('BT', 0.38, **{'m:u': 0.80})],
                'ElmLne': [_Res('L1', **{'c:loading': 248.0}), _Res('L2', **{'c:loading': 30.0})],
                'ElmTr2': [_Res('T1', **{'c:loading': 60.0})]})
    alims = type('A', (), {'elm': {'NA205': elm}})()
    hecho = guion.verificar_con_proyecto(app, con, ['NA205', 'NA102'], alims)
    # 042:RF-155: solo las barras de media, como la escalera y el diagnóstico (091:RF-40): la de baja a 0,80 p.u. no se juzga.
    assert hecho['estados']['NA205'] == {'tension_minima': [0.98, 'B1'], 'tension_maxima': [0.98, 'B1'],
                                         'cargabilidad_maxima': [248.0, 'L1'],
                                         # 042:RF-175: la de los transformadores, aparte e informativa
                                         'cargabilidad_transformador': [60.0, 'T1'], 'tension_fuente': None}
    assert list(hecho['fuera_de_norma']) == ['NA205'] and 'L1 al 248 %' in hecho['fuera_de_norma']['NA205']
    assert 'en BT' not in hecho['fuera_de_norma']['NA205']
    assert app.activo is sin
    assert 'fuera_de_norma' not in guion.verificar_con_proyecto(app, con, ['NA205'])


def test_042_rf154_fuera_de_norma_con_obras_sigue_la_escalera_desde_ellas(sistema, capsys):
    """042:RF-154 — NA205 tiene obras y con el bloque nuevo converge pero queda al 248 %: su escalera sigue desde sus
    obras (``desde_sus_obras``), con los que empiezan de cero; el que tiene obras y cumple solo se verifica."""
    h, llamadas = sistema
    verificado = {'caso': 'Con proyecto', 'converge': True, 'mensajes': [],
                  'con_obras': {'NA205': ['Obra_terna_NA205'], 'NA102': ['Obra_banco_NA102']}, 'desde_cero': ['NA301'],
                  'fuera_de_norma': {'NA205': 'L1 al 248 % (límite 100 %)'}}
    assert h.con_proyecto_tras_bloque(None, 'P', ['NA205', 'NA102', 'NA301'], verificado) == 0
    assert llamadas == [(['NA205', 'NA301'], {'desde_sus_obras': True})]
    salida = capsys.readouterr().out
    assert 'NA205: fuera de norma con el bloque nuevo (L1 al 248 %' in salida and 'sin rehacerlas ni quitarlas' in salida
    assert 'cumple la norma en NA102: solo se verifican' in salida
    # Todos en norma: solo se verifica, como la RF-153.
    llamadas.clear()
    assert h.con_proyecto_tras_bloque(None, 'P', ['NA205', 'NA102'], {**verificado, 'fuera_de_norma': {}}) == 0
    assert llamadas == []


def test_042_rf154_la_web_pasa_desde_sus_obras_a_la_escalera():
    """042:RF-154 — la petición de «Con proyecto» lleva ``desde_sus_obras`` hasta la escalera, que entonces no compara
    ni retira las obras que ya hay (098:RF-36)."""
    import inspect

    from convertersmartgrid.presentacion.web import app as app_web
    from convertersmartgrid.presentacion.web import services

    assert app_web.ObrasIn(project='P', desde_sus_obras=True).desde_sus_obras is True
    assert 'desde_sus_obras=body.desde_sus_obras' in inspect.getsource(app_web)
    assert 'desde_sus_obras' in inspect.signature(services.con_proyecto_optimizar).parameters
    fuente = inspect.getsource(services.escalera_por_alimentador)
    assert 'comparar = {} if rehacer_obras or desde_sus_obras else' in fuente
    assert 'desde_sus_obras=desde_sus_obras' in inspect.getsource(services.con_proyecto_optimizar)


def test_042_rf153_sin_verificacion_o_rehacer_obras_sigue_la_escalera_de_todos(sistema):
    """042:RF-153 — sin la verificación del guion (una web anterior) o con ``--rehacer-obras``, el flujo de siempre."""
    h, llamadas = sistema
    assert h.con_proyecto_tras_bloque(None, 'P', ['AL209'], None) == 0
    verificado = {'converge': True, 'con_obras': {'AL209': ['Obra_terna_AL209_2']}, 'desde_cero': []}
    assert h.con_proyecto_tras_bloque(None, 'P', ['AL209'], verificado, rehacer_obras=True) == 0
    assert llamadas == [(['AL209'], {}), (['AL209'], {'rehacer_obras': True})]


def test_042_rf155_el_que_cumple_sin_obras_solo_se_verifica(sistema, capsys):
    """042:RF-155 — tras el bloque, el que no tiene obras y queda dentro de la norma no sube su escalera; Nasca (08-12):
    la retoma relanzaba desde cero cuatro alimentadores ya medidos."""
    h, llamadas = sistema
    verificado = {'caso': 'Con proyecto', 'converge': True, 'mensajes': [], 'con_obras': {}, 'desde_cero': [],
                  'estados': {'XA1': {}, 'XA2': {}, 'XA3': {}}, 'fuera_de_norma': {'XA3': 'L9 al 130 % (límite 100 %)'}}
    assert h.con_proyecto_tras_bloque(None, 'P', ['XA1', 'XA2', 'XA3'], verificado) == 0
    assert llamadas == [(['XA3'], {})], 'solo el que queda fuera de norma sube la escalera'
    assert 'cumple la norma sin obras en XA1, XA2: solo se verifican' in capsys.readouterr().out
    llamadas.clear()
    assert h.con_proyecto_tras_bloque(None, 'P', ['XA1', 'XA2'], {**verificado, 'fuera_de_norma': {}}) == 0
    assert llamadas == [], 'todos cumplen: nada que lanzar'
    llamadas.clear()
    # Sin la norma medida (norma_error), el flujo de siempre.
    assert h.con_proyecto_tras_bloque(None, 'P', ['XA1'], {**verificado, 'norma_error': 'x'}) == 0
    assert llamadas == [(['XA1'], {})]


def test_042_rf156_el_resultado_de_cada_alimentador_se_guarda_y_no_se_repite(tmp_path):
    """042:RF-156 — el resultado guardado con la misma huella vale; con otras cargas u otra calibración, no."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    ws = SimpleNamespace(root=tmp_path)
    cargas = [{'variacion': 'V1', 'sed': 'S1', 'kw': 100}]
    h1 = services._huella_escalera('P', 'XA1', cargas, ['V1', 'V2'], 'disco:t1', {'anio_casos': None})
    assert services._resultado_escalera_previo(ws, 'P', 'XA1', h1) is None
    services._guardar_resultado_escalera(ws, 'P', 'XA1', h1, {'cargas': 1, 'cumple': False}, 'a_set_nueva')
    previo = services._resultado_escalera_previo(ws, 'P', 'XA1', h1)
    assert previo['resultado'] == 'a_set_nueva' and previo['por_feeder']['cargas'] == 1
    otra_base = services._huella_escalera('P', 'XA1', cargas, ['V1', 'V2'], 'disco:t2', {'anio_casos': None})
    otras_cargas = services._huella_escalera('P', 'XA1', cargas, ['V1', 'V3'], 'disco:t1', {'anio_casos': None})
    assert services._resultado_escalera_previo(ws, 'P', 'XA1', otra_base) is None
    assert services._resultado_escalera_previo(ws, 'P', 'XA1', otras_cargas) is None
    assert services._resultado_escalera_previo(ws, 'P', 'XA1', None) is None, 'rehacer_obras no reutiliza'


def test_042_rf156_un_alimentador_que_falla_no_tumba_a_los_demas():
    """042:RF-156 — el bucle de la escalera aísla cada alimentador; cancelar, ceder o DIgSILENT sin respuesta no se aíslan."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.escalera_por_alimentador)
    assert 'except Exception as exc:  # noqa: BLE001 - 042:RF-156' in fuente
    assert 'fallidos.append(f)' in fuente and "'fallidos': fallidos" in fuente
    assert {'JobCancelled', 'Cedido', 'PowerFactorySinRespuesta'} <= services.NO_SE_AISLAN