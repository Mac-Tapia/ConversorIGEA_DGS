"""022:RF-130: los transformadores de ``SED_NTP_`` con las fases que tiene hoy la red base.

Pisco (2026-12-11): la actualización por diferencias pasó SE30466 a trifásica en la red base, pero la etapa de
``SED_NTP_`` seguía con su ``TR_50kVA_1F`` monofásico; en «Sin proyecto» la barra de baja quedó sin secuencia positiva y
su carga en triángulo no consumía. Dobles mínimos de DIgSILENT: el tipo que se lee depende de si la variación está activa.
"""
from __future__ import annotations

import pytest
from apoyo import cargar_herramienta


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_guion_fases', tools_en_path=True)


class _Tipo:
    def __init__(self, nombre, kva, fases, carpeta):
        self.loc_name, self.strn, self.nt2ph, self.carpeta = nombre, kva / 1000.0, fases, carpeta
        for a in ('pfe', 'pcutr', 'curmg', 'uktr', 'uk0tr'):
            setattr(self, a, 1.0)

    def GetAttribute(self, a):
        return getattr(self, a)

    def GetParent(self):
        return self.carpeta

    def GetFullName(self):
        return 'tipo/' + self.loc_name


class _Carpeta:
    def __init__(self, contenido=()):
        self.contenido = list(contenido)

    def GetContents(self, patron='*', recursivo=0):
        clase = patron.split('.')[-1]
        return [o for o in self.contenido if type(o).__name__.lstrip('_') == clase or clase == '*']

    def AddCopy(self, origen, nombre):
        nuevo = _Tipo(nombre, origen.strn * 1000.0, origen.nt2ph, self)
        self.contenido.append(nuevo)
        return nuevo


class TypTr2(_Tipo):
    pass


class ElmTr2:
    def __init__(self, nombre, base, variacion):
        self.loc_name, self.base, self.etapa, self.variacion = nombre, base, None, variacion

    @property
    def typ_id(self):
        return self.etapa if self.variacion.activa and self.etapa is not None else self.base

    @typ_id.setter
    def typ_id(self, tipo):
        assert self.variacion.activa, 'se escribió fuera de la variación'
        self.etapa = tipo

    def GetFullName(self):
        return 'red/' + self.loc_name


class IntSstage(_Carpeta):
    pass


class IntScheme(_Carpeta):
    def __init__(self, nombre):
        super().__init__()
        self.loc_name, self.activa = nombre, True

    def Activate(self):
        self.activa = True

    def Deactivate(self):
        self.activa = False

    def GetFullName(self):
        return 'var/' + self.loc_name


class _App:
    def __init__(self, carpetas, variacion):
        self.carpetas, self.variacion = carpetas, variacion

    def GetProjectFolder(self, clave):
        return self.carpetas.get(clave)

    def GetActiveNetworkVariations(self):
        return [self.variacion] if self.variacion.activa else []


def _red(guion, monkeypatch, *, kva_etapa):
    monkeypatch.setattr(guion, 'variacion_grabando', lambda app, nombre, etiqueta: (app.variacion, False))
    monkeypatch.setattr(guion, '_etapa_ajena', lambda app: None)
    monkeypatch.setattr(guion, '_devolver_grabacion', lambda app, etapa: None)
    equip = _Carpeta()
    tres = TypTr2('TR_50kVA', 50.0, 3, equip)
    uno = TypTr2('TR_50kVA_1F' if kva_etapa == 50.0 else 'TR_75kVA_NTP_22.9-220V_1F', kva_etapa, 1, equip)
    equip.contenido += [tres, uno]
    variacion = IntScheme('SED_NTP_P')
    cambiado = ElmTr2('TR_SE30466', tres, variacion)
    cambiado.etapa = uno
    igual = ElmTr2('TR_SE1', uno, variacion)
    igual.etapa = uno
    etapa = IntSstage([cambiado, igual])
    etapa.contenido = [type('ElmTr2', (), {'loc_name': n})() for n in ('TR_SE30466', 'TR_SE1')]
    variacion.contenido = [etapa]
    carpetas = {'scheme': _Carpeta([variacion]), 'netdat': _Carpeta([cambiado, igual]), 'equip': equip}
    return _App(carpetas, variacion), cambiado, igual, tres


def test_022_rf130_misma_potencia_toma_el_tipo_de_la_red(guion, monkeypatch):
    app, cambiado, igual, tres = _red(guion, monkeypatch, kva_etapa=50.0)
    hecho = guion.sed_ntp_con_las_fases_de_la_red(app, 'P')
    assert [h['transformador'] for h in hecho['cambios']] == ['TR_SE30466']
    assert cambiado.typ_id is tres and cambiado.etapa is tres
    assert igual.etapa.nt2ph == 1                                  # el que coincide con su red no se toca
    assert app.variacion.activa                                    # la variación queda como estaba


def test_022_rf130_otra_potencia_copia_el_de_la_red_con_la_ficha(guion, monkeypatch):
    app, cambiado, _igual, tres = _red(guion, monkeypatch, kva_etapa=75.0)
    hecho = guion.sed_ntp_con_las_fases_de_la_red(app, 'P')
    nuevo = cambiado.etapa
    assert nuevo is not tres and nuevo.nt2ph == 3 and nuevo.strn == pytest.approx(0.075)
    assert nuevo.loc_name == 'TR_75kVA_NTP_22.9-220V_3F'
    assert hecho['cambios'][0]['fases'] == 3 and hecho['cambios'][0]['fases_antes'] == 1


def test_022_rf130_sin_variacion_activa_no_hace_nada(guion, monkeypatch):
    app, cambiado, _igual, _tres = _red(guion, monkeypatch, kva_etapa=50.0)
    app.variacion.activa = False
    assert guion.sed_ntp_con_las_fases_de_la_red(app, 'P') == {'cambios': [], 'omitidas': []}
    assert cambiado.etapa.nt2ph == 1


# 022:RF-131: los tramos de «Fichas_» con las fases y el largo de la red base.


class TypLne(_Tipo):
    def __init__(self, nombre, fases, carpeta):
        super().__init__(nombre, 0.0, 3, carpeta)
        self.nlnph, self.nneutral = fases, 0


class _Barra:
    def __init__(self, nombre):
        self.loc_name = nombre


class ElmLne:
    def __init__(self, nombre, tipo, dline, variacion):
        self.loc_name, self.variacion = nombre, variacion
        self.base = {'typ_id': tipo, 'dline': dline}
        self.etapa = {}
        self.bus1, self.bus2 = (type('Cub', (), {'cterm': _Barra(b)})() for b in ('B1', 'B2'))

    def __getattr__(self, a):
        if a in ('typ_id', 'dline'):
            return self.etapa.get(a, self.base[a]) if self.variacion.activa else self.base[a]
        raise AttributeError(a)

    def __setattr__(self, a, v):
        if a in ('typ_id', 'dline'):
            assert self.variacion.activa, 'se escribió fuera de la variación'
            self.etapa[a] = v
        else:
            object.__setattr__(self, a, v)

    def GetAttribute(self, a):
        return getattr(self, a)

    def GetFullName(self):
        return 'red/' + self.loc_name


def test_022_rf131_el_tramo_de_fichas_toma_las_fases_y_el_largo_de_la_red(guion, monkeypatch):
    monkeypatch.setattr(guion, 'variacion_grabando', lambda app, nombre, etiqueta: (app.variacion, False))
    monkeypatch.setattr(guion, '_etapa_ajena', lambda app: None)
    monkeypatch.setattr(guion, '_devolver_grabacion', lambda app, etapa: None)
    fichas = _Carpeta()
    dos = TypLne('AA05003D_10kV_FICHA_2F', 2, fichas)
    tres = TypLne('AA05003D_10kV_FICHA', 3, fichas)
    red_tres = TypLne('AA05003D_10kV', 3, fichas)
    fichas.contenido += [dos, tres, red_tres]
    variacion = IntScheme('Fichas_P')
    l = ElmLne('SEC_903921', red_tres, 0.08, variacion)
    l.etapa.update(typ_id=dos, dline=0.12)
    etapa = IntSstage()
    etapa.contenido = [type('ElmLne', (), {'loc_name': 'SEC_903921'})()]
    variacion.contenido = [etapa]
    app = _App({'scheme': _Carpeta([variacion]), 'netdat': _Carpeta([l]), 'equip': _Carpeta()}, variacion)
    app.GetActiveProject = lambda: fichas
    hecho = guion.fichas_con_la_red(app, 'P')
    assert l.typ_id is tres and l.dline == pytest.approx(0.08), 'la ficha se queda, con las fases y el largo de la red'
    assert hecho['cambios'][0]['fases'] == 3 and hecho['cambios'][0]['fases_antes'] == 2
    assert 'quedan con las fases y el' in guion._aviso_fases_ntp(hecho)   # 022:RF-131, sin la cita en el texto
