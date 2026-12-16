"""Spec 022, RF-93: la hoja de cada diagrama frente a sus gráficos, con ``fake_pf``.

DIgSILENT no se ejecuta en la suite (P11). En Nasca por SET (2026-10-29) DIgSILENT dio hoja
vertical a la SET 92, la 53 y la 56, más altas que anchas, y los vectores de los conectores
traen −1 en los puntos sin usar.
"""
from __future__ import annotations

import importlib
import random

import fake_pf
import pytest
from apoyo import cargar_herramienta

SEMILLA = random.randrange(1 << 30)


@pytest.fixture(scope='module')
def hojas():
    return cargar_herramienta('hojas_diagrama_pf.py', 'hojas_diagrama_guion', tools_en_path=True)


def _diagrama(app, nombre: str, ancho: float, alto: float, rnd: random.Random, *,
              orientacion: int, holgura: float = 1.05):
    """Un ``IntGrfnet`` con gráficos en [45, ancho]×[45, alto], un conector con sus puntos sin
    usar en −1 y la hoja a la medida, como la deja DIgSILENT al importar."""
    d = app.proyecto.CreateObject('IntGrfnet', nombre)
    puntos = [(45.0, 45.0), (ancho, alto)] + [(rnd.uniform(45, ancho), rnd.uniform(45, alto))
                                               for _ in range(rnd.randint(3, 20))]
    for i, (x, y) in enumerate(puntos):
        g = d.CreateObject('IntGrf', f'G_{i}')
        g.rCenterX, g.rCenterY = x, y
        c = g.CreateObject('IntGrfcon', f'GCO_{i}')
        c.rX = [x, 45.0] + [-1.0] * rnd.randint(2, 18)
        c.rY = [y, 45.0] + [-1.0] * (len(c.rX) - 2)
    mayor, menor = max(ancho, alto) * holgura, min(ancho, alto) * holgura
    d.cDrawFormat = f'{nombre} ({mayor:.0f}x{menor:.0f})'
    d.cDrawOrient = orientacion
    # DIgSILENT guarda la hoja con su nombre cortado a 40 caracteres (Chincha, 2026-12-16).
    app.proyecto.CreateObject('SetFormat', d.cDrawFormat[:40]).__dict__.update(
        iSizeX=round(mayor), iSizeY=round(menor))
    return d


@pytest.fixture
def app(monkeypatch):
    app = fake_pf.proyecto(alimentadores=('F1',))
    monkeypatch.setattr(importlib.import_module('cargas_pf'), 'activar_proyecto',
                        lambda app, nombre, carpeta=None: app.proyecto)
    for d in app.proyecto.GetContents('*.IntGrfnet', 1):
        d.Delete()
    return app


def test_los_puntos_sin_usar_del_conector_no_son_del_dibujo(hojas):
    """022:RF-93 — el vector del conector se lee hasta el primer (−1, −1)."""
    assert hojas.puntos_del_conector([5.0, 7.0, -1.0, -1.0], [3.0, 4.0, -1.0, -1.0]) == [(5.0, 3.0), (7.0, 4.0)]
    assert hojas.puntos_del_conector([], []) == []
    assert hojas.hoja_efectiva((203840.0, 112100.0), hojas.VERTICAL) == (112100.0, 203840.0)
    assert hojas.hoja_efectiva((203840.0, 112100.0), hojas.HORIZONTAL) == (203840.0, 112100.0)


def test_la_herramienta_da_cada_hoja_con_sus_graficos(hojas, monkeypatch):
    """022:RF-93 — una SET alta en hoja vertical y una ancha en horizontal, con todo dentro
    (código 0); una hoja más chica que su dibujo sale FUERA (código 1). No escribe nada."""
    rnd = random.Random(SEMILLA)
    app = fake_pf.proyecto(alimentadores=('F1',))
    monkeypatch.setattr(importlib.import_module('cargas_pf'), 'activar_proyecto',
                        lambda app, nombre, carpeta=None: app.proyecto)
    for d in app.proyecto.GetContents('*.IntGrfnet', 1):
        d.Delete()
    _diagrama(app, 'Nasca SET 93 Puquio', rnd.uniform(1e4, 1e5), rnd.uniform(1.5e5, 2e5), rnd,
              orientacion=hojas.VERTICAL)
    _diagrama(app, 'Nasca SET 91 Nasca', rnd.uniform(1e5, 2e5), rnd.uniform(1e4, 5e4), rnd,
              orientacion=hojas.HORIZONTAL)
    escrituras = len(app.escrituras)

    informe, rc = hojas.ejecutar(app, {'project': 'P'})

    assert rc == 0 and informe['todas_dentro'], informe
    assert {d['diagrama']: d['orientacion'] for d in informe['diagramas']} == {
        'Nasca SET 91 Nasca': 'horizontal', 'Nasca SET 93 Puquio': 'vertical'}
    assert all(d['recuadro'][0] >= 0 for d in informe['diagramas']), 'sin los −1 del conector'
    assert len(app.escrituras) == escrituras, 'de solo lectura'

    _diagrama(app, 'Nasca SET 96', rnd.uniform(1e3, 2e3), rnd.uniform(5e3, 7e3), rnd,
              orientacion=hojas.HORIZONTAL)
    informe, rc = hojas.ejecutar(app, {'project': 'P'})
    fuera = [d['diagrama'] for d in informe['diagramas'] if not d['dentro']]
    assert rc == 1 and fuera == ['Nasca SET 96']


def test_un_diagrama_sin_graficos_no_se_sale(hojas, monkeypatch):
    """022:RF-93 — un diagrama vacío no tiene nada fuera de su hoja. Chincha (2026-10-29): el
    «Geographic» vacío salía FUERA y la herramienta daba código 1 por él."""
    app = fake_pf.proyecto(alimentadores=('F1',))
    monkeypatch.setattr(importlib.import_module('cargas_pf'), 'activar_proyecto',
                        lambda app, nombre, carpeta=None: app.proyecto)
    for d in app.proyecto.GetContents('*.IntGrfnet', 1):
        d.Delete()
    vacio = app.proyecto.CreateObject('IntGrfnet', 'Geographic')
    vacio.cDrawFormat, vacio.cDrawOrient = 'A0', hojas.VERTICAL

    informe, rc = hojas.ejecutar(app, {'project': 'P'})

    assert rc == 0 and informe['diagramas'][0]['recuadro'] is None and informe['diagramas'][0]['dentro']


def test_022_rf144_la_hoja_cortada_se_ve_y_se_corrige(hojas, app):
    """022:RF-144 — un nombre de hoja de más de 40 caracteres deja el diagrama sin hoja: la revisión lo dice
    y la corrección le pone la suya, también si quedó en «A0»; los que están bien no se tocan."""
    rnd = random.Random(SEMILLA)
    largo = _diagrama(app, 'Sistema SET 22 Nombre Largo', 25000, 48000, rnd, orientacion=hojas.VERTICAL)
    en_a0 = _diagrama(app, 'Sistema SET 23 Otro Nombre Largo', 61000, 49000, rnd, orientacion=hojas.HORIZONTAL)
    en_a0.cDrawFormat = 'A0'
    a0 = app.proyecto.CreateObject('SetFormat', 'A0')
    a0.iSizeX, a0.iSizeY = 1188, 840
    bien = _diagrama(app, 'SET 21', 40000, 30000, rnd, orientacion=hojas.HORIZONTAL)
    formato_bien = bien.cDrawFormat
    simbolos = [(g, g.rCenterX, g.rCenterY) for g in app.proyecto.GetContents('*.IntGrf', 1)]

    informe, rc = hojas.ejecutar(app, {'project': 'P'})
    assert rc == 1 and 'cambios' not in informe
    assert {d['diagrama'] for d in informe['diagramas'] if not d['dentro']} == {largo.loc_name, en_a0.loc_name}

    caso = app.GetActiveStudyCase()
    informe, rc = hojas.ejecutar(app, {'project': 'P', 'corregir': True})

    assert rc == 0 and informe['todas_dentro'], informe
    nombres = {f.loc_name for f in app.proyecto.GetContents('*.SetFormat', 1)}
    for d, orientacion in ((largo, hojas.VERTICAL), (en_a0, hojas.HORIZONTAL)):
        assert len(d.cDrawFormat) <= 40 and d.cDrawFormat in nombres and d.cDrawFormat.endswith(')')
        assert d.cDrawOrient == orientacion
    assert bien.cDrawFormat == formato_bien
    assert [(g, g.rCenterX, g.rCenterY) for g in app.proyecto.GetContents('*.IntGrf', 1)] == simbolos
    assert app.GetActiveStudyCase() is caso, 'el caso activo se repone'
    assert hojas.corregir(app, app.proyecto) == [], 'la segunda vez no hay nada que hacer'


def test_022_rf144_sin_hoja_propia_se_dice(hojas, app):
    """022:RF-144 — sin una hoja hecha para el diagrama no se inventa ninguna: queda dicho."""
    d = _diagrama(app, 'Sistema SET 22 Nombre Largo', 25000, 48000, random.Random(SEMILLA),
                  orientacion=hojas.VERTICAL)
    antes = d.cDrawFormat
    for f in app.proyecto.GetContents('*.SetFormat', 1):
        f.Delete()
    cambio, = hojas.corregir(app, app.proyecto)
    assert not cambio['corregido'] and cambio['motivo'] and d.cDrawFormat == antes


def test_022_rf145_la_hoja_que_falta_se_recrea_con_su_tamano(hojas, app):
    """022:RF-145 — la hoja que el diagrama nombra y no existe se crea con el tamaño de ese nombre; si los
    gráficos no caben en él, no se crea ninguna."""
    d = _diagrama(app, 'SET 35 Ocas', 19856, 13835, random.Random(SEMILLA), orientacion=hojas.HORIZONTAL)
    tam = [(f.iSizeX, f.iSizeY) for f in app.proyecto.GetContents('*.SetFormat', 1)]
    for f in app.proyecto.GetContents('*.SetFormat', 1):
        f.Delete()
    app.proyecto.CreateObject('SetFoldpage', 'Page Formats')
    nombre = d.cDrawFormat
    d.cDrawFormat = 'SET 35 Ocas (100x50)'
    cambio, = hojas.corregir(app, app.proyecto)
    assert not cambio['corregido'] and not app.proyecto.GetContents('*.SetFormat', 1)

    d.cDrawFormat = nombre
    cambio, = hojas.corregir(app, app.proyecto)
    assert cambio['corregido'], cambio
    assert [(f.iSizeX, f.iSizeY) for f in app.proyecto.GetContents('*.SetFormat', 1)] == tam
    assert d.cDrawOrient == hojas.HORIZONTAL and hojas.corregir(app, app.proyecto) == []


def test_022_rf144_no_se_escribe_con_una_etapa_grabando(hojas, app, monkeypatch):
    """022:RF-144 — con una etapa grabando el cambio quedaría solo en esa variación: no se escribe."""
    d = _diagrama(app, 'Sistema SET 22 Nombre Largo', 25000, 48000, random.Random(SEMILLA),
                  orientacion=hojas.VERTICAL)
    antes = d.cDrawFormat
    monkeypatch.setattr(app, 'GetRecordingStage', lambda: object(), raising=False)
    with pytest.raises(RuntimeError, match='grabando'):
        hojas.corregir(app, app.proyecto)
    assert d.cDrawFormat == antes


def test_022_rf144_la_importacion_corrige_y_no_falla_por_la_hoja(hojas, app, monkeypatch):
    """022:RF-144 — tras importar se corrige sola; si no se puede, es un aviso y no un error."""
    aceptacion = cargar_herramienta('powerfactory_acceptance.py', 'aceptacion_hojas', tools_en_path=True)
    d = _diagrama(app, 'Sistema SET 22 Nombre Largo', 25000, 48000, random.Random(SEMILLA),
                  orientacion=hojas.VERTICAL)
    assert aceptacion.hojas_de_los_diagramas(app, app.proyecto) == []
    assert len(d.cDrawFormat) <= 40
    monkeypatch.setattr(importlib.import_module('hojas_diagrama_pf'), 'corregir',
                        lambda *_a: (_ for _ in ()).throw(RuntimeError('x')))
    assert len(aceptacion.hojas_de_los_diagramas(app, app.proyecto)) == 1


def test_022_rf147_la_hoja_crece_y_el_dibujo_se_corre_entero(hojas, app):
    """022:RF-147 — una carga nueva fuera de la hoja: crece hasta ella y todo el dibujo se corre lo mismo, con sus
    distancias iguales; la «A5» de un diagrama de subestación, que no está en la biblioteca, no se toca."""
    d = _diagrama(app, 'SET 25', 24000, 17000, random.Random(SEMILLA), orientacion=hojas.HORIZONTAL)
    g = d.CreateObject('IntGrf', 'carga lejana')
    g.rCenterX, g.rCenterY = 31041.0, -661.0
    c = g.CreateObject('IntGrfcon', 'GCO')
    c.rX, c.rY = [31041.0, 18000.0, -1.0, -1.0], [-661.0, 8000.0, -1.0, -1.0]
    sub = app.proyecto.CreateObject('IntGrfnet', 'Subestación')
    s = sub.CreateObject('IntGrf', 'barra')
    s.rCenterX, s.rCenterY = 88.0, 158.0
    sub.cDrawFormat, sub.cDrawOrient = 'A5', hojas.VERTICAL
    simbolos = d.GetContents('*.IntGrf', 0)
    antes = [(x.rCenterX, x.rCenterY) for x in simbolos]

    cambio, = hojas.corregir(app, app.proyecto)

    assert cambio['diagrama'] == 'SET 25' and cambio['corregido'], cambio
    corrido = {(round(x.rCenterX - a, 6), round(x.rCenterY - b, 6)) for x, (a, b) in zip(simbolos, antes)}
    assert corrido == {(0.0, 706.0)}
    assert c.rY == [45.0, 8706.0, -1.0, -1.0] and c.rX == [31041.0, 18000.0, -1.0, -1.0]
    assert sub.cDrawFormat == 'A5' and hojas.corregir(app, app.proyecto) == []


def test_022_rf147_si_un_simbolo_no_se_deja_mover_todo_vuelve(hojas, app, monkeypatch):
    """022:RF-147 — un fallo a medias no deja el dibujo partido: los ya movidos vuelven a su sitio."""
    d = _diagrama(app, 'SET 25', 24000, 17000, random.Random(SEMILLA), orientacion=hojas.HORIZONTAL)
    g = d.CreateObject('IntGrf', 'carga lejana')
    g.rCenterX, g.rCenterY = 31041.0, -661.0
    antes = [(x.rCenterX, x.rCenterY) for x in d.GetContents('*.IntGrf', 0)]
    original = type(g).SetAttribute

    def fallar(self, nombre, valor):
        if self is g and nombre == 'rCenterY' and valor > 0:
            raise RuntimeError('DIgSILENT no deja')
        return original(self, nombre, valor)
    monkeypatch.setattr(type(g), 'SetAttribute', fallar)
    with pytest.raises(RuntimeError):
        hojas.corregir(app, app.proyecto)
    assert [(x.rCenterX, x.rCenterY) for x in d.GetContents('*.IntGrf', 0)] == antes
