"""Spec 042 (RF-150, RF-151): las cargas nuevas en azul y cada alimentador con un color oscuro distinto.

Caso real (Pisco, 2026-12-07): las variaciones de carga nueva estaban en verde y 18 de los 30 alimentadores tenían el
mismo rojo oscuro; dos, un azul. El usuario: «las nuevas cargas deben ser de color azul para distinguir en DIgSILENT
dónde se ha dibujado», «no deben ser del mismo color del feeder» y «los feeders deben ser de diferentes colores; color
oscuro debe ser». Los dobles de DIgSILENT de estas pruebas son sintéticos.
"""
from __future__ import annotations

import colorsys

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.dominio.perfil_empresa import ESTILO_OBRAS_GRAFICAS, PerfilError, estilo_obras_graficas


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_guion_colores', tools_en_path=True)


class _Obj:
    def __init__(self, nombre, **attrs):
        self.loc_name = nombre
        self.__dict__.update(attrs)


class _Caso(_Obj):
    def Activate(self):
        self.app.activo = self


class _Carpeta:
    def __init__(self, objs):
        self.objs = objs

    def GetContents(self, filtro, recursivo=0):
        clase = filtro.split('.')[-1]
        return [o for o in self.objs if o.clase == clase]


class _App:
    def __init__(self, variaciones, grabando_en_base=False):
        self.activo = None
        self.variaciones = _Carpeta(variaciones)
        self.grabando_en_base = grabando_en_base
        self.base = None

    def GetProjectFolder(self, que):
        return self.variaciones if que == 'scheme' else None

    def GetActiveStudyCase(self):
        return self.activo

    def GetRecordingStage(self):
        return object() if self.grabando_en_base and self.activo is self.base else None


def _escenario(grabando_en_base=False):
    variaciones = [_Obj('Carga_CLIENTE_UNO_F1_20261207', clase='IntScheme', icolor=3),
                   _Obj('Obra_F1_bancos', clase='IntScheme', icolor=2),
                   _Obj('Fichas_conductores', clase='IntScheme', icolor=1)]
    app = _App(variaciones, grabando_en_base)
    base, con = _Caso('Caso base', app=app), _Caso('Con proyecto', app=app)
    app.base, app.activo = base, con
    feeders = [_Obj(n, clase='ElmFeeder', icolor=11) for n in ('F3', 'F1', 'F2', 'F1')]
    return app, base, con, _Carpeta(feeders), variaciones, feeders


def _rgb(codificado: int) -> tuple[int, int, int]:
    v = codificado & 0xFFFFFFFF
    return (v >> 16) & 255, (v >> 8) & 255, v & 255


def test_042_rf150_la_carga_nueva_en_azul_y_ninguna_obra_en_azul():
    """042:RF-150 — por defecto, la variación de carga nueva va en el 4 de la paleta de DIgSILENT, el azul puro según
    la sonda de Pisco (DecodeColour), y ninguna obra lo usa: el azul es solo de las cargas nuevas."""
    estilo = estilo_obras_graficas({})
    assert estilo['color_cargas_nuevas'] == 4
    assert 4 not in estilo['colores_obras']


def test_042_rf151_los_alimentadores_oscuros_distintos_y_sin_azul():
    """042:RF-151 — los colores de los alimentadores son oscuros, distintos entre sí y ninguno azul."""
    paleta = [tuple(c) for c in estilo_obras_graficas({})['colores_alimentadores']]
    assert len(set(paleta)) == len(paleta) >= 12
    for r, g, b in paleta:
        h, _l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        assert max(r, g, b) <= 200, (r, g, b)                         # oscuro
        assert s < 0.2 or not 0.55 <= h <= 0.72, (r, g, b)            # ningún tono azul
    with pytest.raises(PerfilError, match='colores_alimentadores'):
        estilo_obras_graficas({'obras_graficas': {'colores_alimentadores': [[0, 0, 300]]}})


def test_042_rf150_rf151_el_guion_colorea_en_el_caso_base_y_vuelve(guion):
    """042:RF-150, RF-151 — en DIgSILENT: la variación ``Carga_*`` en azul, las demás como estaban, y cada alimentador
    con su color oscuro (el mismo para los del mismo nombre), escrito con el «Caso base» activo; al terminar, el caso
    que estaba activo vuelve."""
    app, base, con, proyecto, variaciones, feeders = _escenario()
    hecho = guion.colorear_alimentadores(app, proyecto, base)
    assert [v.icolor for v in variaciones] == [4, 2, 1]
    color = {f.loc_name: f.icolor for f in feeders}
    paleta = ESTILO_OBRAS_GRAFICAS['colores_alimentadores']
    assert [_rgb(color[n]) for n in ('F1', 'F2', 'F3')] == [tuple(c) for c in paleta[:3]]
    assert feeders[1].icolor == feeders[3].icolor
    assert hecho['cambiados'] == 4 and not hecho['avisos']
    assert app.activo is con
    # La misma pasada otra vez no cambia nada.
    assert guion.colorear_alimentadores(app, proyecto, base)['cambiados'] == 0


def test_042_rf151_sin_tocar_el_alimentador_si_graba_una_etapa(guion):
    """042:RF-151 — el color del alimentador es dato de la red: si en el «Caso base» graba una etapa, no se escribe
    (quedaría en esa variación) y se dice."""
    app, base, con, proyecto, _variaciones, feeders = _escenario(grabando_en_base=True)
    hecho = guion.colorear_alimentadores(app, proyecto, base)
    assert all(f.icolor == 11 for f in feeders)
    assert hecho['avisos'] and 'graba una etapa' in hecho['avisos'][0]
    assert app.activo is con


def test_042_rf151_el_color_codificado_es_el_de_digsilent(guion):
    """042:RF-151 — sin ``EncodeColour``, el entero ARGB con signo que DIgSILENT guarda: la sonda de Pisco leyó
    -15572290 para (18, 98, 190)."""
    assert guion.color_codificado(object(), (18, 98, 190)) == -15572290
    assert guion.color_codificado(object(), (0, 0, 0)) == -16777216
