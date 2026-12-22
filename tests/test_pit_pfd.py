"""Spec 107, RF-161 a RF-184 — el PIT sobre el .pfd de un periodo cargado desde la web.

Sin DIgSILENT: el guion ``tools/pit_pf.py`` corre contra el doble ``tests/fake_pf.py``, y el análisis y la reproducción
con un diagnóstico sintético (``datos_pit_pfd``) en el formato de ``tools/pfd_diagnostico.py``. La prueba real lee el
diagnóstico de un .pfd vigente (``CSG_PFD_DIAGNOSTICO``) y su F-100 (``CSG_PIT_F100``)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
import pytest

import datos_pit_pfd as D
from apoyo import cargar_herramienta
from convertersmartgrid.adaptadores.pit import entregables_vigente, estructura_pfd, obras_pfd, pfd_pit, procedimiento
from convertersmartgrid.adaptadores.pit.reproduccion import leer_formato_publicado
from convertersmartgrid.dominio.pit import PitError

guion = cargar_herramienta('pit_pf.py', 'pit_pf_pfd', tools_en_path=True)
RAIZ = Path(__file__).resolve().parents[1]
NORMATIVA = RAIZ / 'config' / 'normativa'


def _pfd(tmp_path: Path, nombre: str = 'modelo.pfd', contenido: bytes = b'PFD sintetico') -> Path:
    ruta = tmp_path / 'origen' / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    return ruta


def _barras():
    return [{'barra': b, 'set': None, 'sistema': 'SIS', 'kv': 10, 'p': dict(s)} for b, s in D.F121.items()]


# ------------------------------------------------------------------------------------------- RF-161 a RF-164
@pytest.mark.parametrize('periodo', ['2021-2025', '2017-2021'])
def test_107_rf161_el_pfd_se_registra_con_su_huella_y_el_periodo_que_se_declara(tmp_path, periodo):
    """107:RF-161 — el mismo .pfd sintético, con dos periodos declarados distintos: cada uno con su huella y su clave
    ``pit:<periodo>:<área>``; el periodo es el que se declara, nunca uno supuesto."""
    reg = pfd_pit.registrar_pfd(tmp_path / 'ws', _pfd(tmp_path), periodo=periodo, area='AD99')
    assert reg['periodo'] == periodo and reg['area'] == 'AD99' and len(reg['huella']) >= 16
    listado = pfd_pit.pfds_del_espacio(tmp_path / 'ws')
    assert [(x['periodo'], x['area'], x['vigente']) for x in listado] == [(periodo, 'AD99', True)]


def test_107_rf161_el_pfd_del_mismo_periodo_y_area_reemplaza_al_anterior(tmp_path):
    """107:RF-161 — un .pfd nuevo del mismo periodo y área pasa a vigente; el anterior se conserva."""
    ws = tmp_path / 'ws'
    a = pfd_pit.registrar_pfd(ws, _pfd(tmp_path, 'a.pfd', b'uno'), periodo='2021-2025', area='AD99')
    b = pfd_pit.registrar_pfd(ws, _pfd(tmp_path, 'b.pfd', b'dos'), periodo='2021-2025', area='AD99')
    otro = pfd_pit.registrar_pfd(ws, _pfd(tmp_path, 'c.pfd', b'tres'), periodo='2017-2021', area='AD99')
    assert b['reemplaza'] == a['id'] and otro['reemplaza'] is None
    vigentes = {(x['periodo'], x['nombre']) for x in pfd_pit.pfds_del_espacio(ws) if x['vigente']}
    assert vigentes == {('2021-2025', 'b.pfd'), ('2017-2021', 'c.pfd')}


@pytest.mark.parametrize('nombre,contenido,periodo,area,motivo', [
    ('modelo.xlsx', b'x', '2021-2025', 'AD99', 'no es un .pfd'),
    ('vacio.pfd', b'', '2021-2025', 'AD99', 'vacío'),
    ('modelo.pfd', b'x', '2021', 'AD99', 'AAAA-BBBB'),
    ('modelo.pfd', b'x', '2025-2021', 'AD99', 'AAAA-BBBB'),
    ('modelo.pfd', b'x', '2021-2025', '', 'Área de Demanda'),
])
def test_107_rf162_lo_que_no_es_un_pfd_o_le_falta_periodo_o_area_se_rechaza(tmp_path, nombre, contenido, periodo,
                                                                            area, motivo):
    """107:RF-162 — rechazado antes de copiar nada, con su motivo."""
    with pytest.raises(PitError, match=motivo):
        pfd_pit.registrar_pfd(tmp_path / 'ws', _pfd(tmp_path, nombre, contenido), periodo=periodo, area=area)
    assert pfd_pit.pfds_del_espacio(tmp_path / 'ws') == []


@pytest.mark.parametrize('declarado,esperado', [('2021-2025', '2025-2029'), ('2017-2021', '2021-2025')])
def test_107_rf163_el_periodo_que_se_elabora_sale_del_declarado_con_la_duracion_de_la_norma(declarado, esperado):
    """107:RF-163 — el siguiente al declarado con la duración de la biblioteca (5.7.6), salvo que se pida otro."""
    registro = procedimiento.registro_pit(NORMATIVA)
    elegido = procedimiento.periodo_que_se_elabora(registro, declarado)
    assert elegido['codigo'] == esperado and declarado in elegido['origen'] and elegido['cita']
    assert procedimiento.periodo_que_se_elabora(registro, declarado, pedido='2029-2033')['codigo'] == '2029-2033'
    with pytest.raises(PitError, match='duración'):
        procedimiento.periodo_que_se_elabora(None, declarado)
    with pytest.raises(PitError, match='AAAA-BBBB'):
        procedimiento.periodo_que_se_elabora(registro, 'anterior')


def test_107_rf164_la_carpeta_del_pit_es_la_del_perfil_y_sin_ella_se_pide():
    """107:RF-164 — ``pit.carpeta_digsilent`` del perfil; sin perfil, ningún nombre supuesto."""
    assert obras_pfd.carpeta_pit_digsilent({'pit': {'carpeta_digsilent': 'PIT-X'}}) == 'PIT-X'
    with pytest.raises(PitError, match='carpeta_digsilent'):
        obras_pfd.carpeta_pit_digsilent({})


# ------------------------------------------------------------------------------------------- RF-165 a RF-171
def _app():
    import fake_pf

    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=2, escenario=True)
    app.escenario_manda = True
    app.activo = app.proyecto
    for k in ('study', 'scen', 'scheme'):
        app.carpetas[k].iopt_typ = k
    return app


def _en_carpeta(raiz, ruta: str):
    for parte in ruta.split('/'):
        raiz = next(x for x in raiz.GetContents('*.IntFolder') if x.loc_name == parte)
    return raiz


def test_107_rf165_la_copia_de_lectura_se_borra_y_un_modelo_sin_marca_nunca(monkeypatch):
    """107:RF-165 — solo un proyecto con la marca de copia se borra; el modelo importado se queda."""
    import fake_pf

    app = fake_pf.App()
    carpeta = app.usuario.CreateObject('IntFolder', 'PIT-X')
    modelo = carpeta.CreateObject('IntPrj', 'Modelo')
    copia = carpeta.CreateObject('IntPrj', 'Modelo_csg')
    copia.desc = [guion.MARCA_COPIA + json.dumps({'de': 'Modelo'})]
    import convertersmartgrid.adaptadores.carpeta_pf as cpf
    monkeypatch.setattr(cpf, 'asegurar_carpeta', lambda _u, _n: carpeta)
    monkeypatch.setattr(cpf, 'proyectos_de', lambda c: [(p.GetFullName(), p) for p in c.GetContents('*.IntPrj')])
    assert guion.borrar_copia(app, {'folder': 'PIT-X'}, 'Modelo') == {
        'borrada': False, 'motivo': 'no lleva la marca de copia: no se borra'}
    assert guion.borrar_copia(app, {'folder': 'PIT-X'}, 'Modelo_csg') == {'borrada': True}
    assert [p.loc_name for p in carpeta.GetContents('*.IntPrj')] == ['Modelo'] and modelo in carpeta._hijos



def test_107_rf240_la_copia_de_un_modelo_de_nombre_largo_cabe_en_40_y_se_lee_por_ese_nombre(monkeypatch):
    """107:RF-240 — el 22-12 la copia de «BD PI 25-29 SEIN-GRT - AD0_b941f1045a» con «_csg» pedía 41 caracteres;
    DIgSILENT la guardó cortada a 40 y la lectura buscó el nombre entero: «No se encontró el proyecto». La copia lleva un
    nombre que cabe y el guion devuelve el que quedó, que se activa y se borra."""
    import fake_pf

    import convertersmartgrid.adaptadores.carpeta_pf as cpf

    app = fake_pf.App()
    carpeta = app.usuario.CreateObject('IntFolder', 'PIT-X')
    modelo = carpeta.CreateObject('IntPrj', 'BD PI 25-29 SEIN-GRT - AD0_b941f1045a')
    original = fake_pf.Obj.AddCopy

    def como_digsilent(self, obj, *partes):                 # DIgSILENT corta loc_name a 40 caracteres
        nuevo = original(self, obj, *partes)
        object.__setattr__(nuevo, 'loc_name', str(nuevo.loc_name)[:40])
        return nuevo

    monkeypatch.setattr(fake_pf.Obj, 'AddCopy', como_digsilent)
    monkeypatch.setattr(cpf, 'asegurar_carpeta', lambda _u, _n: carpeta)
    monkeypatch.setattr(cpf, 'proyectos_de', lambda c: [(p.GetFullName(), p) for p in c.GetContents('*.IntPrj')])
    hecha = guion.copiar_proyecto(app, {'folder': 'PIT-X', 'copiar_de': modelo.loc_name,
                                        'project': f'{modelo.loc_name}_csg'})
    nombres = [p.loc_name for p in carpeta.GetContents('*.IntPrj')]
    assert len(hecha['copia']) <= 40 and hecha['copia'] in nombres
    assert guion.borrar_copia(app, {'folder': 'PIT-X'}, hecha['copia']) == {'borrada': True}
    assert [p.loc_name for p in carpeta.GetContents('*.IntPrj')] == [modelo.loc_name]

@pytest.mark.parametrize('copiar', [True, False])
def test_107_t73_la_copia_se_borra_aunque_la_corrida_caiga(monkeypatch, tmp_path, copiar):
    """107:RF-165, T73 — el 09-12 la exportación del área cayó tras copiar el modelo y la copia quedó en la carpeta del
    PIT: con ``borrar_copia`` se borra igual, la recién hecha o (sin ``copiar_de``) la copia del plan; el informe dice el
    error y el borrado."""
    import sys

    import convertersmartgrid.adaptadores.pf_arnes as arnes

    borradas = []
    monkeypatch.setattr(arnes, 'conectar', lambda _n: object())
    monkeypatch.setattr(guion, 'copiar_proyecto', lambda _a, plan: {'copia': 'Modelo_csg', 'de': plan['copiar_de']})
    monkeypatch.setattr(guion, 'borrar_copia', lambda _a, _p, nombre: borradas.append(nombre) or {'borrada': True})

    def cae(_app, _plan):
        raise ValueError('la red exportada repite el id')

    monkeypatch.setattr(guion, 'cortocircuito', cae)
    cargas = type(sys)('cargas_pf')
    cargas.activar_proyecto = lambda _a, _p, _c=None: object()
    monkeypatch.setitem(sys.modules, 'cargas_pf', cargas)
    plan = {'project': 'Modelo_csg', 'folder': 'PIT-X', 'borrar_copia': True, 'cortocircuito': True,
            **({'copiar_de': 'Modelo'} if copiar else {})}
    (tmp_path / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
    salida = tmp_path / 'informe.json'
    assert guion.main(['--plan', str(tmp_path / 'plan.json'), '--output-json', str(salida)]) == 1
    informe = json.loads(salida.read_text(encoding='utf-8'))
    assert borradas == ['Modelo_csg'] and informe['copia']['borrada'] is True
    assert 'repite el id' in informe['error']


@pytest.mark.parametrize('marca', [None, 'copia', 'importado'])
def test_084_rf27_las_obras_del_pfd_solo_en_una_copia_o_en_un_pfd_importado(marca):
    """084:RF-27, 107:RF-166 — ``obras_y_casos`` da de baja, renueva casos y quita variaciones en el proyecto activo:
    en uno sin la marca de copia ni la del ``.pfd`` importado (un modelo del PIT del usuario) no construye ni borra
    nada; con cualquiera de las dos, construye."""
    app = _app()
    if marca == 'copia':
        app.proyecto.desc = [guion.MARCA_COPIA + json.dumps({'de': 'V'})]
    elif marca == 'importado':
        app.proyecto.desc = [guion._modulo_pfd().MARCA + json.dumps({'fichero': 'x.pfd'})]
    plan = {'obras_pfd': [{'obra': 'n', 'variacion': 'PIT_2027_X', 'etapa': '2027_PIT_2027_X',
                           'instante': obras_pfd.instante_de_activacion(2027), 'cambios': []}]}
    informe, codigo = guion.obras_y_casos(app, plan)
    nombres = {v.loc_name for v in app.proyecto.GetContents('*.IntScheme', 1)}
    if marca is None:
        assert codigo == 2 and 'no se construye ni se borra' in informe['error']
        assert 'PIT_2027_X' not in nombres
    else:
        assert codigo == 0 and 'error' not in informe, informe
        assert 'PIT_2027_X' in nombres


def test_107_rf166_rf167_cada_obra_es_una_variacion_con_su_etapa_en_su_fecha_y_su_carpeta_sin_duplicar():
    """107:RF-166, RF-167 — la variación en la carpeta de su plan, con su etapa el 1 de enero de su año; repetir no
    duplica, y la hora del caso y las variaciones activas quedan como estaban."""
    app = _app()
    hora = app.caso.iStudyTime
    t = obras_pfd.instante_de_activacion(2027)
    plan = {'obras_pfd': [{'obra': 'n', 'variacion': 'PIT_2027_X', 'etapa': '2027_PIT_2027_X', 'instante': t,
                           'carpeta': 'Variaciones PIT\\Alternativa 1', 'costo': 1.5, 'cambios': []}]}
    uno = guion.construir_obras(app, plan)
    dos = guion.construir_obras(app, plan)
    assert [f['estado'] for f in uno['obras']] == ['creada'] and [f['estado'] for f in dos['obras']] == ['existente']
    carpeta = _en_carpeta(app.carpetas['scheme'], 'Variaciones PIT/Alternativa 1')
    var = carpeta.GetContents('*.IntScheme')
    assert [v.loc_name for v in var] == ['PIT_2027_X']
    assert uno['relectura'] == {'PIT_2027_X': [{'etapa': '2027_PIT_2027_X', 'instante': t}]}
    assert datetime.fromtimestamp(t, timezone.utc).strftime('%m-%d') == '01-01'
    assert app.caso.iStudyTime == hora and list(app.GetActiveNetworkVariations()) == []


def test_107_rf168_lo_que_no_se_construye_queda_nombrado_con_su_causa():
    """107:RF-168 — una baja que no está y una clase que el conversor no construye: nombradas, sin error."""
    app = _app()
    plan = {'obras_pfd': [{'obra': 'o', 'variacion': 'V', 'etapa': 'E', 'instante': obras_pfd.instante_de_activacion(
        2028), 'cambios': [{'accion': 'baja', 'elemento': 'no/existe'},
                           {'accion': 'alta', 'elemento': {'id': 'x', 'tipo': 'reactor_raro'}}]}]}
    fila = guion.construir_obras(app, plan)['obras'][0]
    assert fila['estado'] == 'creada'
    assert {s['motivo'] for s in fila['sin_construir']} >= {'no está en el proyecto'}
    assert any('reactor_raro' in s['motivo'] for s in fila['sin_construir'])


def test_107_rf169_rf181_cada_caso_con_su_hora_y_la_demanda_en_su_escenario():
    """107:RF-169, RF-181 — cada caso en su carpeta con la hora de su año y un escenario de su nombre; la P del F-121 va
    al escenario del caso (la red no cambia) y la carga que no está se nombra."""
    app = _app()
    carga = next(c for c in app.GetCalcRelevantObjects('*.ElmLod') if c.loc_name == 'F1_S1')
    p_red = carga.plini
    t26 = int(datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp())
    plan = {'estructura': {'casos': [
        {'carpeta': '1. DIAG', 'caso': '2026', 'anio': 2026, 'instante': t26, 'escenario': '2026',
         'carpeta_escenario': '1. DIAG', 'cargas': [{'carga': 'F1_S1', 'p_mw': 1.23}, {'carga': 'NO', 'p_mw': 1.0}]},
        {'carpeta': '2. SER\\Alt 1', 'caso': '2032', 'anio': 2032, 'instante': t26 + 6 * 365 * 86400,
         'escenario': '2032', 'carpeta_escenario': '2. SER\\Alt 1', 'cargas': []}]}, 'releer': False}
    informe, codigo = guion.reproducir_estructura(app, plan)
    assert codigo == 0, informe
    caso = _en_carpeta(app.carpetas['study'], '1. DIAG').GetContents('*.IntCase')[0]
    assert caso.loc_name == '2026' and caso.iStudyTime == t26
    assert [e.loc_name for e in _en_carpeta(app.carpetas['scen'], '2. SER/Alt 1').GetContents('*.IntScenario')] == [
        '2032']
    assert informe['sin_carga'] == {'NO': ['2026']}
    caso.Activate()
    assert carga.plini == pytest.approx(1.23)
    app.caso = next(c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == 'Caso')
    app.caso.Activate()
    assert carga.plini == pytest.approx(p_red)


def test_107_rf170_la_tabla_de_obras_dice_si_lo_creado_coincide(tmp_path):
    """107:RF-170 — la tabla obra → año → variación → etapa en JSON y Excel, frente a lo releído."""
    plan = obras_pfd.plan_de_obras([], nuevas=[{'nombre': 'Nueva', 'variacion': 'PIT_2027_X',
                                                       'anio_entrada': 2027, 'costo': 2.0}])
    fila = plan['obras'][0]
    releida = {'relectura': {fila['variacion']: [{'etapa': fila['etapa'], 'instante': fila['instante']}]}}
    tabla = obras_pfd.tabla_de_obras(plan, releida)
    assert tabla['coincide'] and tabla['filas'][0]['anio'] == 2027
    mal = obras_pfd.tabla_de_obras(plan, {'relectura': {fila['variacion']: [{'etapa': fila['etapa'],
                                                                              'instante': fila['instante'] + 86400}]}})
    assert not mal['coincide'] and mal['diferencias']
    rutas = obras_pfd.escribir_tabla(tmp_path, tabla)
    assert Path(rutas['json']).is_file()
    assert openpyxl.load_workbook(rutas['xlsx']).sheetnames == ['Obras del modelo', 'Relectura']


def test_107_rf171_la_exportacion_desactiva_el_proyecto_y_da_la_huella(tmp_path):
    """107:RF-171 — ``ComPfdexport`` con el proyecto desactivado; reactivado al terminar, con la huella del fichero."""
    import fake_pf

    app = _app()
    vistos = {}

    class Export(fake_pf.Obj):
        def Execute(self):
            vistos['activo'] = app.activo
            Path(self.g_file).write_bytes(b'pfd exportado')
            return 0

    fake_pf._CLASES['ComPfdexport'] = Export
    try:
        out = guion.exportar_pfd(app, {'exportar_pfd': str(tmp_path / 'sal' / 'r.pfd')})
    finally:
        fake_pf._CLASES.pop('ComPfdexport')
    assert vistos['activo'] is None and app.activo is app.proyecto
    assert out['return_code'] == 0 and len(out['sha256']) == 64


# ------------------------------------------------------------------------------------------------ RF-172 a RF-176
def test_107_rf172_cada_paso_con_su_numeral_y_su_estado(tmp_path):
    """107:RF-172 — los pasos de la secuencia con su numeral; el primero sin hacer queda «listo» y los demás «falta»."""
    pasos = [{'id': 'demanda', 'nombre': 'Demanda', 'numeral': '5.9.1'}, {'id': 'red', 'nombre': 'Red',
                                                                          'numeral': '5.9.2'},
             {'id': 'diagnostico', 'nombre': 'Diagnóstico', 'numeral': '5.9.3'}]
    ws = tmp_path / 'ws'
    estado = pfd_pit.estado_del_flujo(ws, pasos)
    assert [(p['numeral'], p['estado']) for p in estado] == [('5.9.1', 'listo'), ('5.9.2', 'falta'),
                                                            ('5.9.3', 'falta')]
    pfd_pit.guardar_estado(ws, referencia={'proyecto': 'M'})
    assert [p['estado'] for p in pfd_pit.estado_del_flujo(ws, pasos)][1] == 'hecho'


def test_107_rf173_rf174_los_ya_cargados_se_eligen_sin_reimportar(tmp_path):
    """107:RF-173, RF-174 — de la relectura de la carpeta: con huella y el periodo del registro con esa huella; uno sin
    registro toma el periodo que declara el operador al elegirlo."""
    ws = tmp_path / 'ws'
    reg = pfd_pit.registrar_pfd(ws, _pfd(tmp_path), periodo='2021-2025', area='AD99')
    listado = {'modelos': [{'proyecto': 'Registrado', 'marca': {'sha256': reg['huella'], 'fichero': 'modelo.pfd'}},
                           {'proyecto': 'Suelto', 'marca': {}}], 'copias': [{'proyecto': 'X_csg'}]}
    cargados = pfd_pit.ya_cargados(listado, pfd_pit.pfds_del_espacio(ws))
    assert [(c['proyecto'], c['periodo'], c['registrado']) for c in cargados] == [
        ('Registrado', '2021-2025', True), ('Suelto', '', False)]
    with pytest.raises(PitError, match='AAAA-BBBB'):
        pfd_pit.elegir_cargado(ws, 'Suelto', cargados, rol='base')
    sel = pfd_pit.elegir_cargado(ws, 'Suelto', cargados, rol='base', periodo='2017-2021', area='AD99')
    assert sel == {'proyecto': 'Suelto', 'sha256': None, 'periodo': '2017-2021', 'area': 'AD99',
                   'origen': 'ya cargado'}
    estado = pfd_pit.leer_estado(ws)
    assert estado['base'] == sel
    assert pfd_pit.ya_cargados(listado, [], estado['declarados'])[1]['periodo'] == '2017-2021'


def test_107_rf176_el_f100_ya_cargado_con_su_periodo_del_libro_y_el_aviso(tmp_path):
    """107:RF-176 — el F-100 del espacio con su huella y el periodo que dice su cabecera; si no casa con el del .pfd,
    el aviso con su cita, sin bloquear."""
    from convertersmartgrid.aplicacion import fuentes_empresa

    ws = tmp_path / 'ws'
    libro = D.libro_f100(tmp_path / 'F-100 sin periodo.xlsx')
    fuentes_empresa.registrar(ws, 'pit', libro)
    f100 = pfd_pit.f100_del_espacio(ws)
    assert f100['periodo'] == '2025-2029' and 'cabecera' in f100['origen'] and f100['huella']
    registro = procedimiento.registro_pit(NORMATIVA)
    aviso = pfd_pit.aviso_de_periodos('2021-2025', f100['periodo'], registro)
    assert aviso['bloquea'] is False and '2021-2025' in aviso['aviso'] and aviso['cita']
    assert pfd_pit.aviso_de_periodos('2025-2029', f100['periodo'], registro) is None
    sin = D.libro_f100(tmp_path / 'Demanda PI 21-25.xlsx', periodo='')
    assert procedimiento.periodo_del_f100(sin)['periodo'] == '2021-2025'


# ------------------------------------------------------------------------------------------------------- RF-175
def test_107_rf175_cada_pieza_tiene_generador_o_hueco_con_causa():
    """107:RF-175 — el catálogo completo: cada «sí» con un generador que existe en el código y cada «parcial» o «no»
    con su causa y su tarea."""
    hojas = [{'libro': 'cat', 'hoja': k} for k in entregables_vigente.leer_catalogo() if not k.endswith('*')]
    m = entregables_vigente.matriz(hojas)
    assert m['incoherentes'] == [] and m['sin_catalogo'] == []
    assert m['cuenta']['si'] > 0 and all(p['tarea'] for p in m['piezas'])


def test_107_rf175_una_hoja_nueva_o_una_pieza_sin_causa_se_dicen():
    """107:RF-175 — una hoja que el catálogo no nombra y una pieza «no» sin causa no pasan en silencio; «AltN» y los
    espacios de sobra son la misma pieza."""
    cat = {'F-201': {'estado': 'si', 'generador': 'convertersmartgrid.adaptadores.pit.formatos_obras:CONSTRUCTORES'},
           'X': {'estado': 'no'}, 'F-999': {'estado': 'si', 'generador': 'convertersmartgrid.no_existe:f'}}
    m = entregables_vigente.matriz([{'libro': 'a', 'hoja': 'F-201 Alt1'}, {'libro': 'a', 'hoja': 'F-201 '},
                                    {'libro': 'a', 'hoja': 'X'}, {'libro': 'a', 'hoja': 'Nueva'},
                                    {'libro': 'a', 'hoja': 'F-999'}], cat)
    assert [p['pieza'] for p in m['piezas']] == ['F-201', 'F-999', 'X']
    assert m['piezas'][0]['hojas'] == ['a!F-201 Alt1', 'a!F-201 ']
    assert [s['hoja'] for s in m['sin_catalogo']] == ['Nueva']
    assert {i['pieza'] for i in m['incoherentes']} == {'X', 'F-999'}


def test_107_rf175_el_guion_da_la_matriz_del_expediente(tmp_path, capsys):
    """107:RF-175 — ``tools/pit_expediente.py entregables`` lee las hojas de los libros de la carpeta y da la matriz:
    cada pieza con su estado y la hoja que el catálogo no nombra; una carpeta que no existe es un error de uso."""
    import openpyxl

    from apoyo import cargar_herramienta

    wb = openpyxl.Workbook()
    wb.active.title = 'F-121'
    wb.create_sheet('Hoja sin nombre conocido')
    wb.save(tmp_path / 'expediente.xlsx')
    guion = cargar_herramienta('pit_expediente.py', 'pit_expediente_entregables')
    salida = tmp_path / 'matriz.json'
    assert guion.main(['entregables', '--expediente', str(tmp_path), '--salida', str(salida)]) == 0
    texto = capsys.readouterr().out
    assert 'F-121\tsi' in texto and 'sin catálogo: expediente.xlsx · Hoja sin nombre conocido' in texto
    m = json.loads(salida.read_text(encoding='utf-8'))
    assert m == json.loads(json.dumps(entregables_vigente.matriz(entregables_vigente.hojas_del_expediente(tmp_path)),
                                      default=str))
    assert guion.main(['entregables', '--expediente', str(tmp_path / 'no-esta')]) == 2


@pytest.mark.skipif(not os.environ.get('CSG_PIT_F100'), reason='sin CSG_PIT_F100 (el F-100 del expediente vigente)')
def test_107_rf175_real_el_expediente_vigente_entero_en_la_matriz():
    """107:RF-175 — las hojas de todos los libros del expediente vigente del área (la carpeta del F-100) están en el
    catálogo, y ninguna pieza queda sin generador ni causa."""
    carpeta = Path(os.environ['CSG_PIT_F100']).parents[2]
    hojas = entregables_vigente.hojas_del_expediente(carpeta)
    assert hojas and not [h for h in hojas if h.get('error')]
    m = entregables_vigente.matriz(hojas)
    assert m['sin_catalogo'] == [], m['sin_catalogo']
    assert m['incoherentes'] == [], m['incoherentes']
    assert {'F-121', 'F-205', 'F-212'} <= {p['pieza'] for p in m['piezas'] if p['estado'] == 'si'}


# ------------------------------------------------------------------------------------------- RF-177 a RF-180
def test_107_rf177_la_estructura_por_carpeta_anio_escenario_y_plan():
    """107:RF-177 — casos por carpeta y año con su escenario; variaciones por carpeta de plan con la reprogramación."""
    est = estructura_pfd.estructura(D.diagnostico())
    carpetas = {c['carpeta']: c for c in est['carpetas_casos']}
    assert set(carpetas) == {'1. DIAGNOSTICO', 'ALTERNATIVAS\\SIS\\ALT 1', '2. SER'}
    assert carpetas['2. SER']['anios'] == [2026, 2027, 2032]
    assert all(c['escenario_igual'] == c['casos'] == c['fecha_en_su_anio'] for c in carpetas.values())
    assert est['escenarios_sin_caso'] == 1
    planes = {p['carpeta']: p for p in est['carpetas_plan']}
    assert planes['Variaciones\\1. PI 2017-2021']['reprogramadas'] == 1
    assert planes['Variaciones\\1. PI 2017-2021']['periodo_plan'] == '2017-2021'
    a = next(v for v in est['variaciones'] if v['variacion'] == '2019_Obra_A')
    assert a['anio_aprobado'] == 2019 and a['reprogramada'] and not a['fuera_del_periodo']


def test_107_rf177_un_diagnostico_de_otro_esquema_o_vacio_se_rechaza():
    """107:RF-177 — solo el diagnóstico de ``tools/pfd_diagnostico.py``."""
    with pytest.raises(PitError, match='csg-pfd-diagnostico-v1'):
        estructura_pfd.estructura({'esquema': 'otro', 'proyectos': [{}]})
    with pytest.raises(PitError, match='ningún proyecto'):
        estructura_pfd.estructura({'esquema': 'csg-pfd-diagnostico-v1', 'proyectos': []})


def test_107_rf178_rf179_cada_barra_en_su_grupo_y_las_redes_del_area_por_densidad():
    """107:RF-178, RF-179 — las redes del área se deducen por densidad (la troncal con su coincidencia no entra); en el
    diagnóstico: dos barras en una carga, una repartida con su total, una con otro valor, una fuera y una sin carga."""
    cmp = estructura_pfd.comparar_f121(D.diagnostico(), _barras())
    assert cmp['redes_area'] == ['AREA'] and cmp['redes_deducidas']
    caso = next(c for c in cmp['casos'] if c['carpeta'] == '1. DIAGNOSTICO' and c['anio'] == 2026)
    grupo = {f['barra']: f for f in caso['barras']}
    assert {b: f['grupo'] for b, f in grupo.items()} == {
        'ABC010': 'carga', 'PQR010': 'carga', 'DEFNO010': 'reparto', 'GHI010': 'otro_valor', 'JKL010': 'fuera',
        'MNO220': 'sin_carga'}
    assert grupo['DEFNO010']['total'] == pytest.approx(10.0)
    assert sorted(x['carga'] for x in grupo['DEFNO010']['cargas']) == ['lod defno10a', 'lod defno10b']
    assert grupo['GHI010']['diferencia'] == pytest.approx(1.5) and grupo['JKL010']['red'] == 'TRONCAL'
    con_redes = estructura_pfd.comparar_f121(D.diagnostico(), _barras(), redes_area=['AREA', 'TRONCAL'])
    caso = next(c for c in con_redes['casos'] if c['carpeta'] == '1. DIAGNOSTICO' and c['anio'] == 2026)
    assert {f['barra']: f['grupo'] for f in caso['barras']}['JKL010'] == 'carga'


def test_107_rf180_la_regla_dice_que_carpetas_llevan_el_f121_y_que_cargas_cada_barra():
    """107:RF-180 — diagnóstico y alternativas llevan el F-121, la valorización no; el reparto con sus partes y los
    huecos con su causa."""
    regla = estructura_pfd.regla_de_construccion(estructura_pfd.comparar_f121(D.diagnostico(), _barras()))
    assert regla['carpetas_con_f121'] == ['1. DIAGNOSTICO', 'ALTERNATIVAS\\SIS\\ALT 1']
    assert regla['carpetas_sin_f121'] == ['2. SER']
    partes = {x['carga']: x['parte'] for x in regla['barras']['DEFNO010']['cargas']}
    assert partes == pytest.approx({'lod defno10a': 0.6, 'lod defno10b': 0.4}, abs=1e-3)
    assert regla['barras']['ABC010'] == {'grupo': 'carga', 'estable': True, 'cargas': [
        {'carga': 'lod abc10', 'parte': 1.0}], 'red': 'AREA', 'casos': 4, 'motivo': 'una carga con su P'}
    assert {h['barra']: h['grupo'] for h in regla['huecos']} == {'GHI010': 'otro_valor', 'JKL010': 'fuera',
                                                                 'MNO220': 'sin_carga'}
    assert all(h['causa'] for h in regla['huecos'])


# ------------------------------------------------------------------------------------------- RF-181, RF-182
def test_107_rf181_el_plan_reproduce_casos_demanda_por_regla_y_obras_por_carpeta():
    """107:RF-181 — el plan: todos los casos de la referencia en su carpeta, el F-121 de su año por la regla en las
    carpetas que lo llevan (el reparto con sus partes) y ninguna carga en la valorización; las variaciones que la base no
    tiene, en su carpeta y con la fecha de su etapa (la reprogramación se conserva)."""
    diag = D.diagnostico()
    ref = estructura_pfd.estructura(diag)
    regla = estructura_pfd.regla_de_construccion(estructura_pfd.comparar_f121(diag, _barras()))
    base = estructura_pfd.estructura(D.diagnostico(variaciones=[D.variacion('Variaciones\\1. PI 2017-2021',
                                                                            '2018_Obra_B', 2018)]))
    obras = estructura_pfd.obras_de_la_referencia(ref, base)
    assert [(o['variacion'], o['carpeta'], o['anio']) for o in obras['obras']] == [
        ('2019_Obra_A', 'Variaciones\\1. PI 2017-2021', 2020),
        ('2027_Nueva', 'Variaciones\\2. PI 2025-2029\\Alternativa 1', 2027)]
    plan = estructura_pfd.plan_de_reproduccion(ref, regla, _barras(), obras=obras['obras'], factor_potencia=0.95)
    assert len(plan['casos']) == 7 and len(plan['variaciones']) == 2
    diag27 = next(c for c in plan['casos'] if c['carpeta'] == '1. DIAGNOSTICO' and c['anio'] == 2027)
    cargas = {x['carga']: x['p_mw'] for x in diag27['cargas']}
    assert cargas == {'lod abc10': 5.5, 'lod pqr10': 4.4, 'lod defno10a': 6.6, 'lod defno10b': 4.4}
    assert all(x['q_mvar'] > 0 for x in diag27['cargas'])
    assert all(not c['cargas'] for c in plan['casos'] if c['carpeta'] == '2. SER')
    assert {h.get('barra') for h in plan['huecos']} >= {'GHI010', 'JKL010', 'MNO220'}


def test_107_rf182_la_copia_construida_con_el_doble_queda_como_la_referencia():
    """107:RF-181, RF-182 — de punta a punta con el doble de DIgSILENT: el plan de la reproducción sobre un proyecto
    base, releído con el diagnóstico de ``pfd_diagnostico`` y comparado con la referencia: misma estructura; sin un
    caso, la diferencia lo nombra."""
    diag = D.diagnostico(variaciones=[])
    ref = estructura_pfd.estructura(diag)
    regla = estructura_pfd.regla_de_construccion(estructura_pfd.comparar_f121(diag, _barras()))
    plan = estructura_pfd.plan_de_reproduccion(ref, regla, _barras())
    app = _app()
    informe, codigo = guion.reproducir_estructura(app, {'estructura': plan})
    assert codigo == 0, informe
    resultado = estructura_pfd.estructura(informe['diagnostico'])
    cmp = estructura_pfd.comparar_estructuras(ref, {**resultado, 'casos': [
        c for c in resultado['casos'] if c['carpeta']]})
    assert cmp['misma'], cmp['diferencias']
    falta = estructura_pfd.comparar_estructuras(ref, {**resultado, 'casos': [
        c for c in resultado['casos'] if c['carpeta'] and c['caso'] != '2032']})
    assert not falta['misma'] and falta['diferencias'] == [{'tipo': 'caso_que_falta', 'carpeta': '2. SER',
                                                            'caso': '2032'}]


def _variacion_fake(carpeta, nombre: str, anio: int):
    v = carpeta.CreateObject('IntScheme', nombre)
    e = v.CreateObject('IntSstage', f'{anio}_{nombre}')
    e.tAcTime = int(datetime(anio, 1, 1, tzinfo=timezone.utc).timestamp())
    return v


def test_107_rf185_el_diagnostico_lee_las_variaciones_de_los_dos_esquemas():
    """107:RF-185 — las variaciones del esquema de hoy (carpeta de variaciones del proyecto) y las del antiguo
    (``Network Model\\Network Data\\Variations\\<PIT>\\<año>``, tres niveles por debajo) salen las dos; antes la antigua
    salía vacía aunque los casos la tenían activa."""
    diagnostico = cargar_herramienta('pfd_diagnostico.py', 'pfd_diagnostico_107', tools_en_path=True)
    app = _app()
    prj = app.proyecto
    _variacion_fake(app.carpetas['scheme'], 'Nueva', 2026)
    datos = prj.CreateObject('IntPrjfolder', 'Network Model').CreateObject('IntPrjfolder', 'Network Data')
    antigua = datos.CreateObject('IntPrjfolder', 'Variations').CreateObject('IntFolder', 'PIT 2017-2021')
    _variacion_fake(antigua.CreateObject('IntFolder', '2018'), 'SE Antigua', 2019)
    leidas = {v['variacion']: v for v in diagnostico.leer_variaciones(prj)}
    assert set(leidas) == {'Nueva', 'SE Antigua'}
    assert [e['anio'] for e in leidas['SE Antigua']['etapas']] == [2019]
    est = estructura_pfd.estructura({'esquema': estructura_pfd.ESQUEMA_DIAGNOSTICO, 'proyectos': [
        {'proyecto': 'P', 'casos': [], 'escenarios': [], 'variaciones': list(leidas.values())}]})
    vieja = next(v for v in est['variaciones'] if v['variacion'] == 'SE Antigua')
    assert (vieja['carpeta_plan'], vieja['periodo_plan'], vieja['anio_aprobado'], vieja['reprogramada']) == (
        'PIT 2017-2021', '2017-2021', 2018, True)


def test_107_rf186_las_obras_del_plan_nuevo_van_por_periodo_y_anio_como_en_la_base():
    """107:RF-186 — la base guarda sus obras por plan y año: la del plan nuevo va en ``PIT <periodo nuevo>\\<año>``; una
    base sin esa forma no inventa carpeta."""
    base = {'variaciones': [{'variacion': 'SE X', 'carpeta': 'PIT 2017-2021\\2018'}]}
    assert estructura_pfd.carpeta_de_obra(base, '2025-2029', 2027) == 'PIT 2025-2029\\2027'
    assert estructura_pfd.carpeta_de_obra({'variaciones': [{'variacion': 'Y', 'carpeta': 'Modelo'}]},
                                          '2025-2029', 2027) is None
    with pytest.raises(PitError, match='aaaa-aaaa'):
        estructura_pfd.carpeta_de_obra(base, '2025', 2027)


def test_107_rf186_el_plan_de_construccion_pone_la_obra_sin_carpeta_en_la_del_plan(tmp_path):
    """107:RF-186 — en el plan del guion, la obra del plan nuevo sin carpeta queda en la de su periodo y año."""
    libro = D.libro_f100(tmp_path / 'F-100.xlsx')
    diag = D.diagnostico()
    analisis = {'estructura': estructura_pfd.estructura(diag),
                'regla': estructura_pfd.regla_de_construccion(estructura_pfd.comparar_f121(diag, _barras()))}
    base = D.diagnostico(variaciones=[D.variacion('PIT 2017-2021\\2018', 'SE Vieja', 2018)])
    plan = pfd_pit.plan_de_construccion(analisis, libro, copia='C', carpeta='PIT-X', base=base, periodo='2025-2029',
                                        obras=[{'obra': 'SET Nueva', 'variacion': 'SET Nueva', 'anio': 2027}])
    propia = next(o for o in plan['obras_pfd'] if o['obra'] == 'SET Nueva')
    assert propia['carpeta'] == 'PIT 2025-2029\\2027'


def test_107_rf183_el_analisis_queda_en_json_y_excel_con_su_resumen(tmp_path):
    """107:RF-183 — el análisis con su resumen para la web y su informe descargable en JSON y Excel."""
    libro = D.libro_f100(tmp_path / 'F-100.xlsx')
    res = pfd_pit.analizar_referencia(tmp_path / 'ws', D.diagnostico(), libro)
    r = res['resumen']
    assert r['recuento'] == {'casos': 7, 'escenarios': 8, 'variaciones': 3} and r['reprogramadas'] == 1
    assert r['grupos'] == {'carga': 2, 'reparto': 1, 'otro_valor': 1, 'fuera': 1, 'sin_carga': 1}
    assert openpyxl.load_workbook(res['ficheros']['xlsx']).sheetnames == [
        'Casos', 'Escenarios', 'Variaciones', 'F-121 por caso', 'Regla']
    assert json.loads(Path(res['ficheros']['json']).read_text(encoding='utf-8'))['regla']['carpetas_con_f121']
    assert pfd_pit.leer_estado(tmp_path / 'ws')['analisis']['grupos'] == r['grupos']


def test_107_rf182_cerrar_la_construccion_compara_y_guarda(tmp_path):
    """107:RF-182 — sin relectura del guion, «misma» es falso con su causa; con ella, la comparación queda guardada."""
    diag = D.diagnostico()
    analisis = {'estructura': estructura_pfd.estructura(diag)}
    sin = pfd_pit.cerrar_construccion(tmp_path / 'ws', analisis, {'error': 'x'})
    assert not sin['comparacion']['misma'] and sin['comparacion']['diferencias'][0]['tipo'] == 'sin_relectura'
    con = pfd_pit.cerrar_construccion(tmp_path / 'ws', analisis, {'estructura': {'diagnostico': diag},
                                                                  'pfd': {'fichero': 'r.pfd'}})
    assert con['comparacion']['misma']
    estado = pfd_pit.leer_estado(tmp_path / 'ws')['construccion']
    assert {k: estado[k] for k in ('misma', 'diferencias', 'pfd', 'error')} == {
        'misma': True, 'diferencias': 0, 'pfd': 'r.pfd', 'error': None}
    assert openpyxl.load_workbook(estado['ficheros']['resultado_xlsx']).sheetnames == ['Diferencias', 'Huecos']


# ------------------------------------------------------------------------------------------- RF-187 a RF-189
def _como_lo_deja_el_guion(diag: dict, plan: dict) -> dict:
    """Lo que releería el guion tras el plan, sin DIgSILENT: las variaciones quitadas y vueltas a crear con su etapa, y
    las cargas de los casos reconstruidos con la P del plan (las demás, como estaban)."""
    import copy

    out = copy.deepcopy(diag)
    p = out['proyectos'][0]
    quitar = {(q['carpeta'], q['variacion']) for q in plan.get('quitar_variaciones') or ()}
    quedan = [v for v in p['variaciones']
              if (estructura_pfd._carpeta(estructura_pfd._bajo(v['ruta'], 'Variations')), v['variacion'])
              not in quitar]
    raiz = p['variaciones'][0]['ruta'].split('Variations.IntPrjfolder')[0] + 'Variations.IntPrjfolder'
    for o in plan['obras_pfd']:
        ruta = '\\'.join([raiz, *[f'{x}.IntFolder' for x in o['carpeta'].split('\\') if x], f'{o["variacion"]}.IntScheme'])
        quedan.append({'variacion': o['variacion'], 'ruta': ruta, 'etapas': [
            {'etapa': e['etapa'], 'instante': e['instante'], 'anio': e['anio'], 'excluida': False, 'cambios': []}
            for e in [o, *o.get('etapas_extra', ())]]})
    p['variaciones'] = quedan
    por_caso = {(c['carpeta'], c['caso']): {x['carga']: x['p_mw'] for x in c['cargas']} for c in plan['estructura']['casos']}
    for c in p['casos']:
        nuevas = por_caso.get((estructura_pfd._carpeta(estructura_pfd._bajo(c['ruta'], 'Study Cases')), c['caso']))
        for x in c['cargas'] if nuevas else ():
            if x['carga'] in nuevas:
                x['p_mw'] = nuevas[x['carga']]
    return out


def test_107_rf187_sobre_la_referencia_se_quitan_las_obras_del_periodo_y_se_vuelven_a_crear(tmp_path):
    """107:RF-187 — sobre una copia del vigente: el plan quita las variaciones del plan del periodo y las crea con su
    carpeta y su fecha; solo reconstruye los casos de las carpetas con el F-121, con sus cargas desde el F-121."""
    libro = D.libro_f100(tmp_path / 'F-100.xlsx')
    diag = D.diagnostico()
    res = pfd_pit.analizar_referencia(tmp_path / 'ws', diag, libro)
    plan = pfd_pit.plan_de_construccion(res, libro, copia='V_csg', carpeta='PIT-X', sobre_referencia=True,
                                        periodo='2025-2029')
    assert plan['quitar_variaciones'] == [{'carpeta': 'Variaciones\\2. PI 2025-2029\\Alternativa 1', 'variacion': '2027_Nueva'}]
    assert [(o['variacion'], o['anio'], o['carpeta']) for o in plan['obras_pfd']] == [
        ('2027_Nueva', 2027, 'Variaciones\\2. PI 2025-2029\\Alternativa 1')]
    assert {c['carpeta'] for c in plan['estructura']['casos']} == set(res['regla']['carpetas_con_f121'])
    with pytest.raises(PitError, match='periodo'):
        pfd_pit.plan_de_construccion(res, libro, copia='V_csg', carpeta='PIT-X', sobre_referencia=True)
    with pytest.raises(PitError, match='base'):
        pfd_pit.plan_de_construccion(res, libro, copia='V_csg', carpeta='PIT-X')


def test_107_rf187_el_guion_quita_solo_en_una_copia_marcada():
    """107:RF-187 — ``quitar_variaciones`` borra las pedidas de la copia activa y dice las que no encontró; en un
    proyecto sin la marca de copia no borra nada."""
    app = _app()
    carpeta = app.carpetas['scheme'].CreateObject('IntFolder', 'PI 2025-2029')
    _variacion_fake(carpeta, 'Obra', 2027)
    _variacion_fake(app.carpetas['scheme'], 'Otra', 2026)
    plan = {'quitar_variaciones': [{'carpeta': 'PI 2025-2029', 'variacion': 'Obra'},
                                   {'carpeta': 'PI 2025-2029', 'variacion': 'No esta'}]}
    assert 'copia' in guion.quitar_variaciones(app, plan)['error']
    assert len(app.proyecto.GetContents('*.IntScheme', 1)) == 2
    app.proyecto.desc = [guion.MARCA_COPIA + json.dumps({'de': 'V'})]
    r = guion.quitar_variaciones(app, plan)
    assert r['quitadas'] == [{'carpeta': 'PI 2025-2029', 'variacion': 'Obra'}]
    assert r['no_encontradas'] == [{'carpeta': 'PI 2025-2029', 'variacion': 'No esta'}]
    assert [v.loc_name for v in app.proyecto.GetContents('*.IntScheme', 1)] == ['Otra']


def test_107_rf188_cada_barra_que_no_cuadra_con_su_motivo():
    """107:RF-188 — el motivo de cada barra: una carga, partida en dos, carga de otra tensión de la misma SET, otra red,
    y una barra de transmisión sin carga (cliente libre)."""
    filas = {'carga': [{'kv': 10, 'cargas': [{'carga': 'lod abc10'}]}],
             'reparto': [{'kv': 10, 'cargas': [{'carga': 'lod x10'}, {'carga': 'lod x10a'}]}],
             'otro_valor': [{'kv': 10, 'cargas': [{'carga': 'lod tacam023'}, {'carga': 'lod tacam10'}]}],
             'fuera': [{'kv': 10, 'red': 'TRONCAL', 'cargas': []}]}
    assert estructura_pfd._motivo('carga', filas['carga']) == 'una carga con su P'
    assert estructura_pfd._motivo('reparto', filas['reparto']) == 'carga partida en 2'
    assert estructura_pfd._motivo('otro_valor', filas['otro_valor']) == \
        'carga de otra tensión de la misma SET (lod tacam023)'
    assert 'TRONCAL' in estructura_pfd._motivo('fuera', filas['fuera'])
    assert 'cliente libre' in estructura_pfd._motivo('sin_carga', [{'kv': 220, 'cargas': []}])
    assert 'SET nueva' in estructura_pfd._motivo('sin_carga', [{'kv': 10, 'cargas': []}])
    diag = D.diagnostico()
    regla = estructura_pfd.regla_de_construccion(estructura_pfd.comparar_f121(diag, _barras()))
    assert all(r['motivo'] for r in regla['barras'].values())
    assert regla['barras']['DEFNO010']['motivo'] == 'carga partida en 2'


def test_107_rf189_lo_construido_frente_al_original_por_caso_escenario_variacion_y_carga(tmp_path):
    """107:RF-189 — la comparación detallada: igual consigo mismo; con una carga cambiada, una variación de menos y un
    escenario de menos, cada diferencia con su tipo; y queda en el cierre con su informe de diferencias."""
    libro = D.libro_f100(tmp_path / 'F-100.xlsx')
    diag = D.diagnostico()
    res = pfd_pit.analizar_referencia(tmp_path / 'ws', diag, libro)
    regla = res['regla']
    igual = estructura_pfd.comparar_detalle(diag, diag, carpetas=regla['carpetas_con_f121'],
                                            redes_area=regla['redes_area'])
    assert igual['misma'] and igual['cargas_comparadas'] == igual['cargas_iguales'] > 0
    import copy

    otro = copy.deepcopy(diag)
    p = otro['proyectos'][0]
    caso = next(c for c in p['casos'] if c['caso'] == '2026' and 'DIAGNOSTICO' in c['ruta'])
    caso['cargas'][0]['p_mw'] += 1
    p['variaciones'] = p['variaciones'][:-1]
    p['escenarios'] = [e for e in p['escenarios'] if e['escenario'] != 'Suelto']
    d = estructura_pfd.comparar_detalle(diag, otro, carpetas=regla['carpetas_con_f121'], redes_area=regla['redes_area'])
    assert not d['misma'] and d['por_tipo'] == {'carga_p': 1, 'escenario_que_falta': 1, 'variacion_que_falta': 1}
    plan = pfd_pit.plan_de_construccion(res, libro, copia='V_csg', carpeta='PIT-X', sobre_referencia=True,
                                        periodo='2025-2029')
    cierre = pfd_pit.cerrar_construccion(tmp_path / 'ws', res, {'estructura': {
        'diagnostico': _como_lo_deja_el_guion(diag, plan)}, 'plan': plan})
    assert cierre['detalle']['misma'], cierre['detalle']['diferencias']
    assert pfd_pit.leer_estado(tmp_path / 'ws')['construccion']['por_tipo'] == cierre['detalle']['por_tipo']


# ------------------------------------------------------------------------------------------------------- RF-184
@pytest.mark.skipif(not (os.environ.get('CSG_PFD_DIAGNOSTICO') and os.environ.get('CSG_PIT_F100')),
                    reason='sin CSG_PFD_DIAGNOSTICO y CSG_PIT_F100 (el diagnóstico de un .pfd vigente y su F-100)')
def test_107_rf184_real_el_pfd_vigente_y_su_f100():
    """107:RF-184, RF-177 a RF-180 — el diagnóstico real de un .pfd vigente: su diagnóstico por año y sus alternativas
    llevan el F-121 de su F-100 en la mayoría de sus barras; la valorización con el horizonte largo no; cada barra que no
    cuadra tiene su grupo y su causa."""
    diag = json.loads(Path(os.environ['CSG_PFD_DIAGNOSTICO']).read_text(encoding='utf-8'))
    est = estructura_pfd.estructura(diag)
    assert est['recuento']['casos'] > 0 and est['carpetas_plan']
    assert all(c['fecha_en_su_anio'] == c['casos'] for c in est['carpetas_casos'] if c['anios'])
    barras = estructura_pfd.barras_f121(leer_formato_publicado(os.environ['CSG_PIT_F100'], 'F-121'))
    regla = estructura_pfd.regla_de_construccion(estructura_pfd.comparar_f121(diag, barras))
    assert regla['carpetas_con_f121'] and regla['redes_area']
    en_carga = sum(1 for r in regla['barras'].values() if r['grupo'] in ('carga', 'reparto'))
    assert en_carga > len(regla['barras']) / 2
    assert all(h['causa'] for h in regla['huecos'])
    con = set(regla['carpetas_con_f121'])
    largos = {c['carpeta'] for c in est['carpetas_casos'] if c['anios'] and max(c['anios']) - min(c['anios']) > 15}
    assert largos and not (largos & con)
    # 107:RF-188: cada barra con su motivo; las de transmisión sin carga, como cliente libre o nodo de transmisión.
    assert all(r['motivo'] for r in regla['barras'].values())
    for b in barras:
        r = regla['barras'].get(b['barra'])
        if r and r['grupo'] == 'sin_carga' and (b.get('kv') or 0) >= estructura_pfd.KV_TRANSMISION:
            assert 'cliente libre' in r['motivo'], (b['barra'], r)


@pytest.mark.skipif(not (os.environ.get('CSG_PFD_DIAGNOSTICO') and os.environ.get('CSG_PIT_F100')),
                    reason='sin CSG_PFD_DIAGNOSTICO y CSG_PIT_F100 (el diagnóstico de un .pfd vigente y su F-100)')
def test_107_rf187_rf189_real_construir_sobre_el_vigente_sin_sus_obras(tmp_path):
    """107:RF-187, RF-189 — con el diagnóstico real: el plan sobre una copia del vigente quita sus obras del periodo
    del F-100 y las vuelve a crear en su carpeta y su año; lo que releería el guion, frente al original, no tiene
    casos ni variaciones de más o de menos, y las cargas que difieren son solo las de las barras que el F-121 no
    reproduce (cada una con su motivo)."""
    diag = json.loads(Path(os.environ['CSG_PFD_DIAGNOSTICO']).read_text(encoding='utf-8'))
    f100 = os.environ['CSG_PIT_F100']
    periodo = procedimiento.periodo_del_f100(f100)['periodo']
    res = pfd_pit.analizar_referencia(tmp_path / 'ws', diag, f100)
    plan = pfd_pit.plan_de_construccion(res, f100, copia='V_csg', carpeta='PIT-X', sobre_referencia=True,
                                        periodo=periodo)
    assert plan['quitar_variaciones'] and len(plan['obras_pfd']) == len(plan['quitar_variaciones'])
    cierre = pfd_pit.cerrar_construccion(tmp_path / 'ws', res, {'estructura': {
        'diagnostico': _como_lo_deja_el_guion(diag, plan)}, 'plan': plan})
    tipos = cierre['detalle']['por_tipo']
    # Cada caso con el reparto que tiene (RF-187): ninguna carga del área difiere del original.
    assert cierre['detalle']['misma'] and cierre['comparacion']['misma'], (tipos, cierre['comparacion'])
    assert cierre['detalle']['cargas_iguales'] == cierre['detalle']['cargas_comparadas'] > 0
    print(json.dumps({'periodo': periodo, 'quitadas': len(plan['quitar_variaciones']),
                      'casos_reconstruidos': len(plan['estructura']['casos']), 'detalle': {
                          k: cierre['detalle'][k] for k in ('por_tipo', 'cargas_comparadas', 'cargas_iguales')}},
                     ensure_ascii=False))
