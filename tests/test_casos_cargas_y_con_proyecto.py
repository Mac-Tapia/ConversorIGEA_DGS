"""«Cargas nuevas» lleva las cargas del bloque y «Con proyecto» es su copia con las obras, nada más (042:RF-200).

Chincha (2026-12-13 y 14): el conversor activaba las cargas en «Con proyecto» y armaba «Cargas nuevas» desde él, y la
recalibración de un alimentador no escribió la demanda en «Cargas nuevas» ni lo dijo. El usuario: «en caso con cargas van
las cargas y ahí queda convergido, y luego de este caso se hace la copia para caso con proyecto, donde solo se ponen las
obras; nada de nada de cargas».
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import ajuste_cabecera_pf  # noqa: E402
import casos_pf  # noqa: E402


class Variacion:
    def __init__(self, app, nombre):
        self.app, self.loc_name = app, nombre

    def Activate(self):
        self.app.activo.variaciones.add(self.loc_name)

    def Deactivate(self):
        self.app.activo.variaciones.discard(self.loc_name)


class Escenario:
    def __init__(self, nombre, operacion=None):
        self.loc_name, self.operacion, self.guardado, self.borrado = nombre, dict(operacion or {}), False, False

    def Save(self):
        self.guardado = True

    def Delete(self):
        self.borrado = True


class Caso:
    def __init__(self, app, nombre, variaciones, escenario=None):
        self.app, self.loc_name, self.variaciones = app, nombre, set(variaciones)
        self.escenario = escenario or Escenario(nombre)
        self.desc, self.borrado = [], False
        app.casos.append(self)

    def Activate(self):
        self.app.activo = self

    def Delete(self):
        self.borrado = True
        self.app.casos.remove(self)


class Objeto:
    """Un interruptor o un tramo: su operación es la del escenario del caso activo."""

    def __init__(self, app, clase, nombre):
        self.app, self.clase, self.loc_name = app, clase, nombre

    def GetClassName(self):
        return self.clase

    def GetFullName(self):
        return self.loc_name

    def SetAttribute(self, attr, valor):
        self.app.activo.escenario.operacion[(self.loc_name, attr)] = valor


class App:
    def __init__(self, nombres):
        self.todas = {n: Variacion(self, n) for n in nombres}
        self.activo, self.casos = None, []
        self.objetos = [Objeto(self, 'ElmCoup', 'SECC_ENLACE'), Objeto(self, 'ElmXnet', 'RED')]

    def GetActiveStudyCase(self):
        return self.activo

    def GetActiveNetworkVariations(self):
        return [self.todas[n] for n in sorted(self.activo.variaciones)]

    def GetActiveScenario(self):
        return self.activo.escenario

    def GetProjectFolder(self, clase, *_):
        if clase == 'study':
            return SimpleNamespace(AddCopy=self.copiar)
        return SimpleNamespace(GetContents=lambda *_a: list(self.todas.values()))

    def copiar(self, origen, nombre):
        return Caso(self, nombre, origen.variaciones, escenario=origen.escenario)


def foto(app):
    """La operación de los objetos con el escenario del caso activo (``_foto_operacion``)."""
    op = app.activo.escenario.operacion
    datos = {'ElmCoup': ('on_off',), 'ElmXnet': ('usetp',)}
    return {o.loc_name: (o, {a: op[(o.loc_name, a)] for a in datos[o.clase] if (o.loc_name, a) in op})
            for o in app.objetos}


def test_042_rf200_con_proyecto_es_copia_de_cargas_nuevas_con_sus_obras(monkeypatch):
    """042:RF-200 — la copia trae las cargas y la demanda de «Cargas nuevas»; las obras y su maniobra se conservan, la
    consigna de la calibración no se pisa y no se activa ni se mide ninguna carga en «Con proyecto»."""
    def escenario_propio(app, caso, _rol, origen, _anio=None):
        caso.escenario = Escenario('Con proyecto', origen.operacion)
        return 'Con proyecto'

    monkeypatch.setattr(casos_pf, 'etapas_al_dia', lambda _app: [])
    monkeypatch.setattr(casos_pf, '_foto_operacion', foto)
    monkeypatch.setattr(casos_pf, '_escenario_propio', escenario_propio)
    monkeypatch.setattr(casos_pf, 'objetos_de_variacion', lambda _v: [])
    app = App(['Carga_A_CA101_1', 'Carga_B_CA101_1', 'Carga_X_TM105_1', 'Obra_seccion_PN107', 'Fichas_1'])
    sin = Caso(app, 'Sin proyecto', ['Fichas_1'])
    nuevas = Caso(app, 'Cargas nuevas', ['Fichas_1', 'Carga_A_CA101_1', 'Carga_B_CA101_1'],
                  Escenario('Cargas nuevas', {('SECC_ENLACE', 'on_off'): 1, ('RED', 'usetp'): 1.03}))
    viejo_esc = Escenario('Con proyecto', {('SECC_ENLACE', 'on_off'): 0, ('RED', 'usetp'): 1.00})
    con = Caso(app, 'Con proyecto', ['Fichas_1', 'Carga_A_CA101_1', 'Carga_X_TM105_1', 'Obra_seccion_PN107'], viejo_esc)
    sin.Activate()

    hecho = casos_pf.con_copia_de_cargas_nuevas(app, con, nuevas)

    nuevo = next(c for c in app.casos if c.loc_name == 'Con proyecto')
    assert nuevo is not con and con.borrado and viejo_esc.borrado
    assert nuevo.variaciones == {'Fichas_1', 'Carga_A_CA101_1', 'Carga_B_CA101_1', 'Obra_seccion_PN107'}
    assert nuevo.desc == ['@csg:con'] or any('con' in d for d in nuevo.desc)
    assert hecho['obras'] == ['Obra_seccion_PN107']
    assert nuevo.escenario.operacion[('SECC_ENLACE', 'on_off')] == 0          # la maniobra de la obra se queda
    assert nuevo.escenario.operacion[('RED', 'usetp')] == 1.03                # la consigna, la de la calibración
    assert nuevo.escenario.guardado
    assert nuevas.variaciones == {'Fichas_1', 'Carga_A_CA101_1', 'Carga_B_CA101_1'}   # «Cargas nuevas» no se toca
    assert app.activo is sin                                                         # vuelve el caso que estaba


def test_042_rf200_la_recalibracion_copia_a_cargas_nuevas_la_demanda_de_sin_y_lo_dice(monkeypatch):
    """042:RF-200 — el escenario de «Cargas nuevas» se copia otra vez del de «Sin proyecto»; sus cargas siguen."""
    app = App(['Carga_A_CA101_1', 'Fichas_1'])
    sin = Caso(app, 'Sin proyecto', ['Fichas_1'], Escenario('Sin proyecto'))
    nuevas = Caso(app, 'Cargas nuevas', ['Fichas_1', 'Carga_A_CA101_1'], Escenario('Cargas nuevas'))
    copias = []

    def renovado(_app, caso, nombre, origen):
        copias.append((caso.loc_name, nombre, origen.loc_name))
        return nombre

    monkeypatch.setattr(casos_pf, '_escenario_renovado', renovado)
    monkeypatch.setattr(ajuste_cabecera_pf, 'caso_cargas_nuevas', lambda _app, _anio: nuevas)
    sin.Activate()
    informes = {'CA101': {'avisos': [], 'escenarios': [], 'fallos': []}}

    ajuste_cabecera_pf._cargas_nuevas_con_la_demanda_de_sin(app, None, sin.escenario,
                                                           {'CA101': {'cargas': {'S1': 1, 'S2': 2}, 'con_manual': []}},
                                                           informes)

    assert copias == [('Cargas nuevas', 'Cargas nuevas', 'Sin proyecto')]
    assert informes['CA101']['escenarios'] == [{'escenario': 'Cargas nuevas', 'caso': 'Cargas nuevas',
                                                'copia_de': 'Sin proyecto', 'cargas': 2, 'fallos': []}]
    assert '1 cargas del bloque siguen activas' in informes['CA101']['avisos'][0]
    assert nuevas.variaciones == {'Fichas_1', 'Carga_A_CA101_1'} and app.activo is sin


def test_042_rf200_sin_cargas_nuevas_la_recalibracion_lo_dice(monkeypatch):
    """042:RF-200 — sin el caso, un aviso en cada alimentador; nunca se salta en silencio."""
    app = App([])
    sin = Caso(app, 'Sin proyecto', [])
    sin.Activate()
    monkeypatch.setattr(ajuste_cabecera_pf, 'caso_cargas_nuevas', lambda _app, _anio: None)
    informes = {'CA101': {'avisos': [], 'escenarios': [], 'fallos': []}}

    ajuste_cabecera_pf._cargas_nuevas_con_la_demanda_de_sin(app, None, sin.escenario, {'CA101': {}}, informes)

    assert informes['CA101']['escenarios'] == [] and 'no tiene «Cargas nuevas»' in informes['CA101']['avisos'][0]


def test_042_rf200_la_orden_con_proyecto_reconoce_el_proyecto_nuevo_en_la_cadena_del_sistema(tmp_path):
    """042:RF-200 — la conversión anotada en la cadena del sistema marca el proyecto como nuevo; otro, no."""
    import json

    import sistema_web

    (tmp_path / 'SISTEMA_X.json').write_text(json.dumps({'pasos': {'conversion': {
        'estado': 'hecho', 'proyecto': 'P_NUEVO', 'origen': 'nuevo'}}}), encoding='utf-8')
    (tmp_path / 'SISTEMA_Y.json').write_text(json.dumps({'pasos': {'conversion': {
        'estado': 'hecho', 'proyecto': 'P_VIEJO', 'origen': 'existente'}}}), encoding='utf-8')
    cadena = sistema_web.Cadena(tmp_path / 'P_NUEVO.json')

    assert sistema_web.proyecto_nuevo_en_las_cadenas(cadena, 'P_NUEVO')
    assert not sistema_web.proyecto_nuevo_en_las_cadenas(cadena, 'P_VIEJO')
    assert not sistema_web.proyecto_nuevo_en_las_cadenas(cadena, 'P_OTRO')

def test_042_rf200_la_carga_que_no_convergio_en_cargas_nuevas_la_resuelven_las_obras(tmp_path):
    """042:RF-200 — en el proyecto nuevo, la carga que quedó inactiva en «Cargas nuevas» por no converger sigue en la lista
    de «Con proyecto», con su barra y marcada: allí se activa y las obras la resuelven."""
    import json

    from convertersmartgrid.presentacion.web import services

    class Ws:
        root = tmp_path
        out_dir = tmp_path / 'out'
        plans_dir = tmp_path / 'planes'

    (tmp_path / 'salida').mkdir()
    Ws.plans_dir.mkdir()
    (Ws.plans_dir / 'cargas_pf_t1.json').write_text(json.dumps({'nuevas': [
        {'sed': 'S1', 'kw': 500.0}, {'sed': 'S2', 'kw': 1750.0}]}), encoding='utf-8')
    (tmp_path / 'salida' / 'cargas_pf_aplicacion_t1.json').write_text(json.dumps({
        'project': 'P', 'cargas_nuevas': {'activas': ['Carga_S1']},
        'cargas': [{'sed': 'S1', 'alimentador': 'AL1', 'barra': 'B1', 'variacion': 'Carga_S1'},
                   {'sed': 'S2', 'alimentador': 'AL1', 'barra': 'B2', 'variacion': 'Carga_S2'}]}), encoding='utf-8')

    marca = services.FLUJO_NUEVO.set(True)
    try:
        nuevas = services._cargas_nuevas_aplicadas(Ws(), 'P')
    finally:
        services.FLUJO_NUEVO.reset(marca)
    assert {c['sed']: (c['barra'], bool(c.get('no_cabe_en_cargas_nuevas'))) for c in nuevas} == {
        'S1': ('B1', False), 'S2': ('B2', True)}
    assert sorted(c['sed'] for c in services._cargas_nuevas_aplicadas(Ws(), 'P')) == ['S1', 'S2']

def test_042_rf201_la_carga_que_aparta_el_operador_no_entra_en_las_obras(tmp_path):
    """042:RF-201 — la carga apartada (otro punto de diseño) sale de la lista de «Con proyecto», sea por su variación, su SED
    o su cliente; la de otro proyecto no se toca."""
    import json

    from convertersmartgrid.presentacion.web import services

    class Ws:
        root = tmp_path
        out_dir = tmp_path / 'out'
        plans_dir = tmp_path / 'planes'

    (tmp_path / 'salida').mkdir()
    Ws.plans_dir.mkdir()
    (Ws.plans_dir / 'cargas_pf_t1.json').write_text(json.dumps({'nuevas': [{'sed': 'S1'}, {'sed': 'S2'}]}), encoding='utf-8')
    (tmp_path / 'salida' / 'cargas_pf_aplicacion_t1.json').write_text(json.dumps({
        'project': 'P', 'cargas': [{'sed': 'S1', 'alimentador': 'AL1', 'barra': 'B1', 'variacion': 'Carga_S1'},
                                   {'sed': 'S2', 'alimentador': 'AL1', 'barra': 'B2', 'variacion': 'Carga_S2'}]}),
        encoding='utf-8')
    (tmp_path / services.CARGAS_APARTADAS).write_text(json.dumps({'P': ['Carga_S2'], 'OTRO': ['Carga_S1']}), encoding='utf-8')

    assert [c['sed'] for c in services._cargas_nuevas_aplicadas(Ws(), 'P')] == ['S1']
    assert services.cargas_apartadas(Ws(), 'P') == {'Carga_S2'} and services.cargas_apartadas(Ws(), 'X') == set()


def test_042_rf201_la_carga_apartada_se_desactiva_al_medir(tmp_path):
    """042:RF-201 — la carga que aparta el operador tampoco se mide en DIgSILENT: su variación va con las que la escalera
    desactiva mientras mide, la nombre el operador por su variación o por su SED. Chincha (2026-12-16): Tierra Larga
    seguía activa y DIgSILENT medía CA101 con ella mientras el oráculo la tenía fuera."""
    import inspect
    import json

    from convertersmartgrid.presentacion.web import services

    class Ws:
        root = tmp_path
        out_dir = tmp_path / 'out'
        plans_dir = tmp_path / 'planes'

    (tmp_path / 'salida').mkdir()
    Ws.plans_dir.mkdir()
    (Ws.plans_dir / 'cargas_pf_t1.json').write_text(json.dumps({'nuevas': [{'sed': 'S1'}, {'sed': 'S2'}, {'sed': 'S3'}]}),
                                                     encoding='utf-8')
    (tmp_path / 'salida' / 'cargas_pf_aplicacion_t1.json').write_text(json.dumps({
        'project': 'P', 'cargas': [{'sed': 'S1', 'alimentador': 'AL1', 'barra': 'B1', 'variacion': 'Carga_S1'},
                                   {'sed': 'S2', 'alimentador': 'AL1', 'barra': 'B2', 'variacion': 'Carga_S2'},
                                   {'sed': 'S3', 'alimentador': 'AL1', 'barra': 'B3', 'variacion': 'Carga_S3'}]}),
        encoding='utf-8')
    (tmp_path / services.CARGAS_APARTADAS).write_text(json.dumps({'P': ['Carga_S2', 'S3'], 'OTRO': ['Carga_S1']}),
                                                      encoding='utf-8')

    assert services._variaciones_apartadas(Ws(), 'P') == {'Carga_S2', 'Carga_S3'}
    assert services._variaciones_apartadas(Ws(), 'X') == set()
    assert [c['sed'] for c in services._cargas_nuevas_aplicadas(Ws(), 'P')] == ['S1']
    # La escalera (y la concordancia, que mide por ella) las suma a las que aparta en DIgSILENT.
    fuente = inspect.getsource(services.obras_escalera)
    assert '_variaciones_apartadas(ws, project)' in fuente
    assert fuente.index('_variaciones_apartadas(ws, project)') < fuente.index("'apartar_variaciones': list(dict.fromkeys(")
