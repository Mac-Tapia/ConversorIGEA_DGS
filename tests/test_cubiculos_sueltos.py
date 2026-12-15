"""022:RF-132: un elemento con más cubículos que extremos se queda con los de la etapa que manda.

Pisco (2026-12-11): la etapa de ``SED_NTP_`` tenía la línea de la carga nueva SU FUNDO GINI conectada directa a su SED
(``Cub_1``) y la de la carga, en su nodo (``Cub2_LNE_SU_FUNDO_GINI``). Al adelantar ``SED_NTP_``, mandó la de la carga y
quedaron tres cubículos para dos extremos: «Cubicle/Feeder … point to same Element» y ni «Cargas nuevas» ni «Con
proyecto» calculaban. Dobles mínimos de DIgSILENT.
"""
from __future__ import annotations

import pytest
from apoyo import cargar_herramienta


@pytest.fixture(scope='module')
def cargas():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_cubiculos_sueltos', tools_en_path=True)


class _App:
    def __init__(self, variaciones, hora):
        self.variaciones, self.grabando = variaciones, None
        self.caso = type('Caso', (), {'iStudyTime': hora})()

    def GetActiveStudyCase(self):
        return self.caso

    def GetActiveNetworkVariations(self):
        return self.variaciones

    def GetRecordingStage(self):
        return self.grabando


class _Obj:
    def __init__(self, nombre, clase, padre=None):
        self.loc_name, self.clase, self.padre = nombre, clase, padre

    def GetClassName(self):
        return self.clase

    def GetParent(self):
        return self.padre

    def GetFullName(self):
        return f'{self.padre.loc_name if self.padre else ""}\\{self.loc_name}.{self.clase}'


class _Cubiculo(_Obj):
    def __init__(self, nombre, barra, elemento):
        super().__init__(nombre, 'StaCubic', barra)
        self.obj_id, self.root_id, self.borrado_en = elemento, None, None

    def Delete(self):
        self.borrado_en = _App.actual.grabando
        self.obj_id = None
        return 0


class _Etapa(_Obj):
    def __init__(self, nombre, t, variacion, cubiculos):
        super().__init__(nombre, 'IntSstage', variacion)
        self.tAcTime, self.cubiculos = t, cubiculos

    def GetContents(self, patron='*', recursivo=0):
        return list(self.cubiculos)

    def Activate(self, grabar=0):
        if grabar:
            _App.actual.grabando = self


class _Variacion(_Obj):
    def __init__(self, nombre):
        super().__init__(nombre, 'IntScheme')
        self.etapas = []

    def GetContents(self, patron='*', recursivo=0):
        return list(self.etapas)


def _pisco():
    barra_sed, nodo, nodo_t = _Obj('SU_FUNDO_GINI', 'ElmTerm'), _Obj('NODE_SU_FUNDO_GINI', 'ElmTerm'), _Obj('NODE_T', 'ElmTerm')
    linea = _Obj('LNE_SU_FUNDO_GINI', 'ElmLne')
    suelto = _Cubiculo('Cub_1', barra_sed, linea)
    propios = [_Cubiculo('Cub1_LNE_SU_FUNDO_GINI', nodo_t, linea), _Cubiculo('Cub2_LNE_SU_FUNDO_GINI', nodo, linea)]
    ntp, carga = _Variacion('SED_NTP_PISCO'), _Variacion('Carga_SU_FUNDO_GIN_SI112')
    etapa_ntp = _Etapa('Etapa_sed_ntp', 1026, ntp, [suelto])
    etapa_carga = _Etapa('Etapa_carga', 1029, carga, propios)
    ntp.etapas, carga.etapas = [etapa_ntp], [etapa_carga]
    app = _App([ntp, carga], 1100)
    _App.actual = app
    return app, linea, suelto, propios, etapa_carga


def test_022_rf132_el_cubiculo_de_mas_se_borra_en_la_etapa_que_manda(cargas):
    app, linea, suelto, propios, etapa_carga = _pisco()
    hechos = cargas.cubiculos_sueltos_reparados(app)
    # Se quita con la etapa de SED_NTP_ grabando, la que lo añadió; la de la carga nueva no se toca.
    assert suelto.obj_id is None and suelto.borrado_en.GetParent().loc_name == 'SED_NTP_PISCO'
    assert all(c.obj_id is linea and c.borrado_en is None for c in propios)
    assert hechos == [{'elemento': 'LNE_SU_FUNDO_GINI', 'etapas': ['SED_NTP_PISCO'],
                       'borrados': ['SU_FUNDO_GINI\\Cub_1'],
                       'quedan': ['NODE_T\\Cub1_LNE_SU_FUNDO_GINI', 'NODE_SU_FUNDO_GINI\\Cub2_LNE_SU_FUNDO_GINI'],
                       'error': None}]


def test_022_rf132_con_sus_extremos_justos_no_se_toca_nada(cargas):
    app, linea, suelto, propios, etapa = _pisco()
    etapa.cubiculos = list(propios)
    app.variaciones = [app.variaciones[1]]                       # sin la etapa de SED_NTP_: dos cubículos, dos extremos
    assert cargas.cubiculos_sueltos_reparados(app) == []
    assert all(c.borrado_en is None for c in propios)


def test_022_rf132_la_etapa_posterior_al_caso_no_cuenta(cargas):
    app, linea, suelto, propios, etapa_carga = _pisco()
    etapa_carga.tAcTime = 2000                                   # después de la hora del caso: no se aplica
    assert cargas.cubiculos_sueltos_reparados(app) == []
    assert suelto.obj_id is linea


def test_022_rf132_el_de_mas_de_una_carga_nueva_no_se_toca(cargas):
    app, linea, suelto, propios, etapa_carga = _pisco()
    etapa_carga.tAcTime = 1000                                   # la de la carga, antes: el de más es de la carga
    hechos = cargas.cubiculos_sueltos_reparados(app)
    assert all(c.obj_id is linea for c in [suelto, *propios])
    assert hechos[0]['error'].startswith('el cubículo de más no es de una etapa del conversor')


def test_022_rf132_el_cubiculo_huerfano_del_conversor_se_quita(cargas):
    app, linea, suelto, propios, etapa_carga = _pisco()
    suelto.obj_id = None                                         # sin elemento: «Not found.» en DIgSILENT
    hechos = cargas.cubiculos_sueltos_reparados(app)
    assert suelto.borrado_en.GetParent().loc_name == 'SED_NTP_PISCO'
    assert hechos == [{'elemento': None, 'huerfano': 'SU_FUNDO_GINI\\Cub_1', 'etapas': ['SED_NTP_PISCO'],
                       'borrados': ['SU_FUNDO_GINI\\Cub_1'], 'error': None}]
