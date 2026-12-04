"""025:RF-88: la recalibración deja la demanda calibrada en «Con proyecto» y en «Cargas nuevas», con las variaciones que
«Sin proyecto» no tiene apartadas mientras escribe.

Usuario, 2026-12-04: «¿y por qué el caso con cargas no?»; «debe desactivar las variaciones para no afectar el cuadre».
DIgSILENT no corre en la suite (P11): cada caso es un doble con sus variaciones activas y su escenario.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from apoyo import cargar_herramienta


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'recalibracion_casos_025', tools_en_path=True)


class _App:
    """Casos con sus variaciones activas; activar un caso cambia las variaciones que se ven."""

    def __init__(self, casos: dict[str, list[str]]):
        self.activas = {c: [self._variacion(c, n) for n in ns] for c, ns in casos.items()}
        self.guardados: list[str] = []
        self.casos = {c: SimpleNamespace(loc_name=c, Activate=lambda c=c: self._activar(c)) for c in casos}
        self.caso = None

    def _variacion(self, caso, nombre):
        app = self
        v = SimpleNamespace(loc_name=nombre)
        v.Deactivate = lambda: app.activas[caso].remove(v)
        v.Activate = lambda: app.activas[caso].append(v)
        return v

    def _activar(self, caso):
        self.caso = caso

    def GetActiveNetworkVariations(self):
        return list(self.activas[self.caso])

    def GetActiveScenario(self):
        caso = self.caso
        return SimpleNamespace(loc_name=f'esc_{caso}', Save=lambda: self.guardados.append(caso))


def _reparto():
    return SimpleNamespace(demandas={'SED1': SimpleNamespace(kw=100.0, kvar=20.0)})


@pytest.mark.parametrize('caso, propias', [
    ('Con proyecto', ['Obra_banco_F1', 'Obra_seccion_F2']),
    ('Cargas nuevas', ['CN_CLIENTE_A', 'CN_CLIENTE_B']),
])
def test_025_rf88_escribe_la_demanda_con_las_variaciones_apartadas_y_las_devuelve(guion, monkeypatch, caso, propias):
    """025:RF-88 — en «Con proyecto» y «Cargas nuevas» la demanda se escribe con la red de «Sin proyecto»: sus variaciones
    propias (obras, cargas nuevas) apagadas mientras se escribe y activas otra vez al terminar."""
    comunes = ['Fichas_P', 'SED_NTP_P']
    app = _App({'Sin proyecto': list(comunes), caso: comunes + propias})
    vistas = []

    def escribir(cargas, reparto, omitir):
        vistas.append(sorted(v.loc_name for v in app.GetActiveNetworkVariations()))
        return []

    monkeypatch.setattr(guion, 'escribir_reparto', escribir)
    monkeypatch.setattr(guion, 'potencia_efectiva', lambda carga: (50.0, 10.0))
    app.casos['Sin proyecto'].Activate()
    res = guion.sincronizar_con_proyecto(app, app.casos[caso], app.casos['Sin proyecto'],
                                         {'SED1': object()}, _reparto(), set(), {})
    assert res['corregidas'] == 1 and res['fallos'] == []
    # Al escribir, solo las variaciones que también tiene «Sin proyecto» (sin _centrales_apagadas, que apaga las del
    # conversor que graban); ninguna obra ni carga nueva.
    assert vistas and not set(vistas[0]) & set(propias)
    assert app.guardados == [caso]
    assert sorted(v.loc_name for v in app.activas[caso]) == sorted(comunes + propias), 'vuelven a estar activas'
    assert app.caso == 'Sin proyecto'


def test_025_rf88_las_variaciones_vuelven_aunque_falle_la_escritura(guion, monkeypatch):
    """025:RF-88 — si escribir falla, las variaciones apartadas se activan otra vez."""
    app = _App({'Sin proyecto': [], 'Cargas nuevas': ['CN_CLIENTE_A']})

    def falla(*_a):
        raise RuntimeError('DIgSILENT no escribió')

    monkeypatch.setattr(guion, 'escribir_reparto', falla)
    monkeypatch.setattr(guion, 'potencia_efectiva', lambda carga: (50.0, 10.0))
    app.casos['Sin proyecto'].Activate()
    with pytest.raises(RuntimeError):
        guion.sincronizar_con_proyecto(app, app.casos['Cargas nuevas'], app.casos['Sin proyecto'],
                                       {'SED1': object()}, _reparto(), set(), {})
    assert [v.loc_name for v in app.activas['Cargas nuevas']] == ['CN_CLIENTE_A']


def test_025_rf88_las_que_tiene_sin_proyecto_no_se_apartan(guion):
    """025:RF-88 — vale para cualquier sistema y empresa: se compara con «Sin proyecto», no con un nombre fijo."""
    app = _App({'Con proyecto': ['Central_X', 'Obra_Y']})
    app.casos['Con proyecto'].Activate()
    apartadas = guion.variaciones_que_no_tiene_sin(app, {'Central_X'})
    assert [v.loc_name for v in apartadas] == ['Obra_Y']
    assert [v.loc_name for v in app.GetActiveNetworkVariations()] == ['Central_X']
