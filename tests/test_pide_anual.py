"""072:RF-23 a RF-28: continuación anual sin inventar demanda ni obras físicas."""
import hashlib
import json
from pathlib import Path

import fake_pf
import pytest

from apoyo import activar_perfil_de_referencia, cargar_herramienta, contexto_nativo
from convertersmartgrid.aplicacion.pide import PideError


@pytest.fixture(autouse=True)
def _referencia(monkeypatch, tmp_path):
    """086:RF-178: la cola de la proyección emitida sale del crecimiento del perfil; con el de referencia, el 3 % de antes."""
    activar_perfil_de_referencia(monkeypatch, tmp_path)


def _json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    return {'ruta': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


@pytest.fixture
def anual(tmp_path, monkeypatch):
    tool = cargar_herramienta('pide_pf.py', tools_en_path=True)
    cases = cargar_herramienta('casos_pf.py', tools_en_path=True)
    monkeypatch.setattr(cases, 'activar_proyecto', lambda app, ruta, carpeta=None: app.proyecto)
    app = fake_pf.proyecto(alimentadores=('Red_A',), cargas_por_alim=1, bt=True, flujo=True, escenario=True)
    app.proyecto.Activate()
    app.escenario_manda = True
    app.atributos_en_variacion = True
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    object.__setattr__(app.ldf, 'iopt_net', 0)
    plan_cases = {'project': 'P', 'feeders': ['Red_A'], 'folder': None,
                  'base': {'variaciones': [], 'feeders': ['Red_A'], 'ajustes': [], 'excluidos': []},
                  'caso_base_sin_verificar': {}}
    assert cases.preparar_sin(app, plan_cases)[1] == 0
    assert cases.preparar_con(app, plan_cases)[1] == 0
    source = cases.casos_del_proyecto(app)['con']
    source.Activate()
    load = app.proyecto.GetContents('*.ElmLod', 1)[0]
    load.mode_inp = 'PQ'
    object.__setattr__(load, 'outserv', 0)
    object.__setattr__(load, 'GetAttributeUnit', lambda a: {'plini': 'MW', 'qlini': 'Mvar'}[a])
    # El doble calcula el trafo; declarar también la medida de cada línea evita
    # confundir su falta de implementación con cobertura nativa acreditada.
    for line in app.proyecto.GetContents('*.ElmLne', 1):
        object.__setattr__(line, 'c:loading', 10.0)
    for bar in app.proyecto.GetContents('*.ElmTerm', 1):
        if bar.uknom < 1:
            object.__setattr__(bar, 'm_u', 1.0)
            for fase in 'ABC':
                object.__setattr__(bar, f'm_u:{fase}', 1.0)
    transformer = app.proyecto.GetContents('*.ElmTr2', 1)[0]
    types = []
    for name, rating in [('Corto', 0.15), ('Anual_A', 0.30), ('Anual_B', 0.60)]:
        typ = app.carpetas['equip'].CreateObject('TypTr2', name)
        typ.strn = rating
        types.append(typ)
    works = []
    for name, typ in zip(('Obra_Corta', 'Obra_A', 'Obra_B'), types):
        v = fake_pf.variacion_del_operador(app, name, [(transformer, 'typ_id', typ)])
        works.append(v)
        v.Deactivate()
    works[0].Activate()
    app.GetActiveScenario().Save()
    short = {'caso': tool.clave_pf(source), 'escenario': tool.clave_pf(app.GetActiveScenario()),
             'anio': 4, 'anio_base': 2030, 'variaciones': [tool.clave_pf(works[0])]}
    short['evidencia'] = _json(tmp_path / 'corto.json', {**short, 'estado': 'aceptado'})
    evaluation = _json(tmp_path / 'evaluacion.json', {'estado': 'aceptado', 'uso': 'planeamiento_anual',
        'modelo': 'modelo_de_prueba', 'dataset_sha256': 'd' * 64, 'horizonte_anios': 7, 'anio_base': 2030})
    projection = {'proyecto': 'P', 'anio_base': 2030, 'modelo': 'modelo_de_prueba',
        'dataset_sha256': 'd' * 64, 'evaluacion': evaluation, 'filas': [
            {'anio': year, 'alimentador': 'Red_A', 'carga': tool.clave_pf(load), 'clase': 'escaladas',
             'objetivo': 'Red_A', 'p_kw': p, 'q_kvar': q}
            for year, p, q in [(5, 200, 20), (6, 400, 10), (7, 420, -10)]]}
    plan = {'project': 'P', 'feeders': ['Red_A'], 'modo': 'anual', 'estudio_id': 'prueba_anual',
        'anio_fin': 7, 'tasa': 0.05, 'corto_plazo': short, 'proyeccion_anual': _json(tmp_path / 'proyeccion.json', projection),
        'obras_por_anio': [{'anio': 5, 'variacion': tool.clave_pf(works[1])},
                           {'anio': 6, 'variacion': tool.clave_pf(works[2])}],
        'limites': {'tension_min_pu': 0.1, 'tension_max_pu': 2.0, 'cargabilidad_max_pct': 10000,
                    'transformador_max_pct': 80},
        'native_action_context': contexto_nativo('P', ['Red_A'], 'pide')}
    return tool, app, plan, projection, source, load, transformer, works


def test_cada_anio_copia_obras_previas_y_mide_pq_aceptadas(anual):
    """072:RF-23, 072:RF-24, 072:RF-25, 072:RF-26, 072:RF-27 — refuerzos acumulados y origen intacto."""
    tool, app, plan, projection, source, load, transformer, works = anual
    before = (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id),
              tool.clave_pf(app.GetActiveScenario()))
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0, report
    assert report['primer_anio_incumplimiento'] == 5
    assert [row['anio'] for row in report['anios']] == [5, 6, 7]
    assert [row['obras_aplicadas'] for row in report['anios']] == [[tool.clave_pf(works[1])], [tool.clave_pf(works[2])], []]
    assert all(row['despues']['cumple'] for row in report['anios'])
    assert [len(row['obras_acumuladas']) for row in report['anios']] == [2, 3, 3]
    assert report['restitucion']['ok'] is True
    assert app.GetActiveStudyCase() is source
    assert before == (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id), tool.clave_pf(app.GetActiveScenario()))
    output_cases = app.carpetas['study'].GetContents('*.IntCase', 1)
    for year, p, q in [(5, .2, .02), (6, .4, .01), (7, .42, -.01)]:
        case = next(c for c in output_cases if f'Año {year:02d}' in tool.clave_pf(c) and c.loc_name == 'Con proyecto')
        case.Activate()
        assert load.plini * load.scale0 == pytest.approx(p)
        assert load.qlini * load.scale0 == pytest.approx(q)
    source.Activate()


@pytest.mark.parametrize('failure', ['missing_profile', 'hash', 'short_horizon', 'rejected', 'nan', 'missing_load', 'phase', 'missing_work', 'collision'])
def test_faltantes_anuales_bloquean_y_conservan_origen(anual, tmp_path, failure):
    """072:RF-24, 072:RF-25, 072:RF-27, 072:RF-28 — ninguna tasa ni magnitud ficticia cubre un dato ausente."""
    tool, app, plan, projection, source, load, transformer, works = anual
    before = (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))
    if failure == 'missing_profile':
        plan.pop('proyeccion_anual')
    elif failure == 'hash':
        plan['proyeccion_anual']['sha256'] = 'a' * 64
    elif failure in ('short_horizon', 'rejected'):
        evidence = json.loads(Path(projection['evaluacion']['ruta']).read_text())
        evidence['horizonte_anios' if failure == 'short_horizon' else 'estado'] = 1 if failure == 'short_horizon' else 'rechazado'
        projection['evaluacion'] = _json(tmp_path / 'evaluacion.json', evidence)
        plan['proyeccion_anual'] = _json(tmp_path / 'proyeccion.json', projection)
    elif failure in ('nan', 'missing_load'):
        projection['filas'][0]['p_kw' if failure == 'nan' else 'carga'] = float('nan') if failure == 'nan' else 'no_existe.ElmLod'
        plan['proyeccion_anual'] = _json(tmp_path / 'proyeccion.json', projection)
    elif failure == 'phase':
        load.i_sym = 1
    elif failure == 'missing_work':
        plan['obras_por_anio'] = []
    elif failure == 'collision':
        folder = app.carpetas['study'].CreateObject('IntFolder', 'PIDE')
        folder.CreateObject('IntFolder', plan['estudio_id'])
    report, rc = tool.ejecutar(app, plan)
    assert rc != 0 and report.get('error'), report
    assert report['estado'] != 'completo'
    assert (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id)) == before
    assert app.GetActiveStudyCase() is source


def test_error_entre_anios_restituye_y_no_declara_exito(anual, monkeypatch):
    """072:RF-27, 072:RF-28 — una caída posterior al primer año deja informe parcial y restaura."""
    tool, app, plan, projection, source, load, transformer, works = anual
    original = tool.casos_del_anio
    def fail(*args, **kwargs):
        if args[2] == 6:
            raise RuntimeError('caída de prueba entre años')
        return original(*args, **kwargs)
    monkeypatch.setattr(tool, 'casos_del_anio', fail)
    before = (load.plini, load.qlini, load.scale0)
    report, rc = tool.ejecutar(app, plan)
    assert rc != 0 and len(report['anios']) == 1
    assert report['restitucion']['ok']
    assert (load.plini, load.qlini, load.scale0) == before
    assert app.GetActiveStudyCase() is source


@pytest.mark.parametrize('failure', ['save', 'insufficient_work', 'units', 'short_hash', 'year', 'nan_readback', 'restore'])
def test_fallos_de_persistencia_y_datos_no_se_confunden_con_aceptacion(anual, monkeypatch, tmp_path, failure):
    """072:RF-25, 072:RF-27, 072:RF-28 — persistencia, conservación y aceptación eléctrica se separan."""
    tool, app, plan, projection, source, load, transformer, works = anual
    if failure == 'save':
        monkeypatch.setattr(fake_pf.Escenario, 'Save', lambda self: 1)
    elif failure == 'insufficient_work':
        plan['obras_por_anio'] = [plan['obras_por_anio'][0]]
    elif failure == 'units':
        object.__setattr__(load, 'GetAttributeUnit', lambda a: 'kW')
    elif failure == 'short_hash':
        plan['corto_plazo']['evidencia']['sha256'] = 'b' * 64
    elif failure == 'year':
        projection['anio_base'] += 1
        plan['proyeccion_anual'] = _json(tmp_path / 'proyeccion.json', projection)
    elif failure == 'nan_readback':
        original = tool.resultados
        def nan(*args, **kwargs):
            result = original(*args, **kwargs)
            result['tensiones']['valores'][next(iter(result['tensiones']['valores']))] = float('nan')
            return result
        monkeypatch.setattr(tool, 'resultados', nan)
    elif failure == 'restore':
        original = tool.casos_del_anio
        def fail(*args, **kwargs):
            if args[2] == 6:
                object.__setattr__(source, 'Activate', lambda: 1)
                raise RuntimeError('caída y restauración fallida de prueba')
            return original(*args, **kwargs)
        monkeypatch.setattr(tool, 'casos_del_anio', fail)
    report, rc = tool.ejecutar(app, plan)
    assert rc != 0 and report.get('error')
    assert report['estado'] != 'completo'
    if failure == 'restore':
        assert report['estado'] == 'bloqueado_restitucion' and report['restitucion']['ok'] is False
    else:
        assert report['restitucion']['ok'] is True
        assert app.GetActiveStudyCase() is source


def test_demanda_por_fase_explica_cada_valor_y_no_modifica_origen(anual, tmp_path):
    """072:RF-24, 072:RF-27, 072:RF-28 — fases explícitas por año, sin repartir total ni cambiar i_sym."""
    tool, app, plan, projection, source, load, transformer, works = anual
    load.i_sym = 1
    load.phtech = '3PH PH-E'
    load.qlini = .003
    for phase, p in zip('rst', [.01, .02, .02]):
        setattr(load, f'plini{phase}', p)
        setattr(load, f'qlini{phase}', .001)
    object.__setattr__(load, 'GetAttributeUnit', lambda a: 'MW' if a.startswith('plini') else 'Mvar')
    before = {a: getattr(load, a) for a in ['i_sym', 'phtech', *[f'{v}{f}' for v in ('plini', 'qlini') for f in 'rst']]}
    for row in projection['filas']:
        row['fases'] = {phase: {'p_kw': row['p_kw'] * share, 'q_kvar': row['q_kvar'] * share}
                        for phase, share in zip('rst', [.2, .3, .5])}
    plan['proyeccion_anual'] = _json(tmp_path / 'proyeccion.json', projection)
    plan['obras_por_anio'] = []
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0, report
    assert report['restitucion']['ok']
    assert before == {a: getattr(load, a) for a in before}
    cases = app.carpetas['study'].GetContents('*.IntCase', 1)
    for row in projection['filas']:
        case = next(c for c in cases if f'Año {row["anio"]:02d}' in tool.clave_pf(c) and c.loc_name == 'Con proyecto')
        case.Activate()
        for phase, value in row['fases'].items():
            assert getattr(load, f'plini{phase}') == pytest.approx(value['p_kw'] / 1000)
            assert getattr(load, f'qlini{phase}') == pytest.approx(value['q_kvar'] / 1000)
        assert load.i_sym == 1 and load.phtech == before['phtech']
    source.Activate()
    assert before == {a: getattr(load, a) for a in before}


@pytest.mark.parametrize('failure', ['missing_phase', 'inconsistent_sum', 'nan_phase'])
def test_perfil_por_fase_incompleto_se_bloquea_antes_de_escribir(anual, tmp_path, failure):
    """072:RF-24, 072:RF-28 — un total no se reparte para suplir la fase que falta."""
    tool, app, plan, projection, source, load, transformer, works = anual
    load.i_sym = 1
    for row in projection['filas']:
        row['fases'] = {f: {'p_kw': row['p_kw'] * share, 'q_kvar': row['q_kvar'] * share}
                        for f, share in zip('rst', [.2, .3, .5])}
    if failure == 'missing_phase':
        del projection['filas'][0]['fases']['t']
    elif failure == 'inconsistent_sum':
        projection['filas'][0]['fases']['r']['p_kw'] += 1
    else:
        projection['filas'][0]['fases']['r']['p_kw'] = float('nan')
    plan['proyeccion_anual'] = _json(tmp_path / 'proyeccion.json', projection)
    before = list(app.creados)
    report, rc = tool.ejecutar(app, plan)
    assert rc != 0 and report.get('error')
    assert app.creados == before and load.i_sym == 1


def test_demanda_absoluta_no_hereda_el_factor_de_flujo_del_corto_plazo(anual):
    """072:RF-24, 072:RF-27 — P/Q ya son absolutas; un factor antiguo no las vuelve a escalar."""
    tool, app, plan, projection, source, load, transformer, works = anual
    app.ldf.scLoadFac = 80.0
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0 and app.ldf.scLoadFac == 80.0, report
    assert report['anios'][0]['antes']['problemas'][0]['valor'] > 130


def test_devuelve_el_caso_del_operador_aunque_no_sea_el_origen_corto(anual):
    """072:RF-27 — el caso del operador puede ser Sin proyecto; no se deja Con proyecto activo."""
    tool, app, plan, projection, source, load, transformer, works = anual
    initial = next(c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == 'Sin proyecto')
    initial.Activate()
    before = (tool.clave_pf(app.GetActiveScenario()), load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0 and report['restitucion']['ok'], report
    assert app.GetActiveStudyCase() is initial
    assert before == (tool.clave_pf(app.GetActiveScenario()), load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))


def test_aceptacion_documental_no_cubre_corto_plazo_que_ya_incumple(anual):
    """072:RF-23, 072:RF-28 — una red modificada tras aceptarse no se toma como corto plazo resuelto."""
    tool, app, plan, projection, source, load, transformer, works = anual
    load.plini = 1.0
    before = list(app.creados)
    report, rc = tool.ejecutar(app, plan)
    assert rc != 0 and 'corto plazo' in report['error']
    assert report['anios'] == [] and app.creados == before
    assert report['restitucion']['ok'] and load.plini == 1.0


def test_reapertura_no_acepta_activacion_fallida_del_origen(anual, monkeypatch):
    """072:RF-27: attrs en memoria no sustituyen salir y reabrir el caso."""
    tool, app, plan, projection, source, load, transformer, works = anual
    escribir = tool._demanda_del_anio
    def demanda(*args, **kwargs):
        original = source.Activate
        calls = 0
        def activate(*a):
            nonlocal calls
            calls += 1
            return 1 if calls == 1 else original(*a)
        monkeypatch.setattr(source, 'Activate', activate)
        return escribir(*args, **kwargs)
    monkeypatch.setattr(tool, '_demanda_del_anio', demanda)
    report, rc = tool.ejecutar(app, plan)
    assert rc != 0 and report['estado'] != 'completo'
    assert 'origen' in report['error'] and report['restitucion']['ok']


def test_cancelacion_entre_etapas_restituye_y_no_inicia_otro_anio(anual):
    """072:RF-27: cancelar conserva el parcial y siempre pasa por finally."""
    tool, app, plan, projection, source, load, transformer, works = anual
    before = (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))
    calls = 0
    def cancelar():
        nonlocal calls
        calls += 1
        return calls >= 5
    report, rc = tool.ejecutar(app, plan, cancelado=cancelar)
    assert rc == 0 and report['estado'] == 'cancelado', report
    assert len(report['anios']) < 3 and report['restitucion']['ok']
    assert app.GetActiveStudyCase() is source
    assert before == (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))


def test_proyecto_distinto_restituye_objetivo_y_contexto_inicial(anual, monkeypatch):
    """072:RF-27: fotos de A no certifican conservar el proyecto B estudiado."""
    tool, app, plan, projection, source, load, transformer, works = anual
    target = app.proyecto
    initial = fake_pf.Obj(app, 'IntPrj', 'Otro', app.usuario)
    initial_case = fake_pf.Caso(app, 'IntCase', 'Caso operador', initial)
    original_case = source
    original_target_activate = target.Activate
    def target_activate(*a):
        rc = original_target_activate(*a)
        if app.GetActiveStudyCase() is initial_case:
            source.Activate()
        return rc
    monkeypatch.setattr(target, 'Activate', target_activate)
    monkeypatch.setattr(tool, 'activar_proyecto', lambda a, *args: target if target.Activate() == 0 else None)
    from types import SimpleNamespace
    app.ldf.scLoadFac = 80.0
    get_order = app.GetFromStudyCase
    order_a = SimpleNamespace(scLoadFac=65.0, iopt_net=0)
    monkeypatch.setattr(app, 'GetFromStudyCase', lambda k: order_a if app.GetActiveProject() is initial and k == 'ComLdf' else get_order(k))
    before = (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id), app.ldf.scLoadFac)
    initial.Activate(); initial_case.Activate()
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0 and report['restitucion']['ok'], report
    assert app.GetActiveProject() is initial and app.GetActiveStudyCase() is initial_case
    # Reabrir B después de la restitución no debe mostrar demanda anual residual.
    target.Activate(); original_case.Activate()
    assert before == (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id), app.ldf.scLoadFac)
    assert order_a.scLoadFac == 65.0


def test_cli_cancel_file_responde_antes_de_conectar(tmp_path):
    """072:RF-27: protocolo real por subprocess, sin importar/abrir la API nativa."""
    import os
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[1]
    plan = tmp_path / 'plan.json'; plan.write_text(json.dumps({'project':'P','modo':'anual'}))
    flag = tmp_path / 'cancelar.flag'; flag.write_text('cancelar')
    output = tmp_path / 'informe.json'
    env = dict(os.environ, PYTHONPATH=str(root / 'src'), PYTHONIOENCODING='utf-8')
    result = subprocess.run([sys.executable,'-B',str(root/'tools/pide_pf.py'),'--plan',str(plan),
        '--output-json',str(output),'--cancel-file',str(flag)],env=env,cwd=tmp_path,
        capture_output=True,text=True,encoding='utf-8',timeout=20)
    assert result.returncode == 0, result.stderr
    assert 'protocolo de cancelación cooperativa listo' in result.stdout
    report=json.loads(output.read_bytes())
    assert report['estado']=='cancelado' and report['restitucion']['sin_abrir_motor']
    assert report['aceptacion_nativa'] is False


def test_activar_copia_sin_cambiar_identidad_no_es_reapertura(anual, monkeypatch):
    """072:RF-27, 072:RF-28: retorno cero sin caso activo correcto no autoriza escribir."""
    tool, app, plan, projection, source, load, transformer, works = anual
    crear = tool.casos_del_anio
    def copias(*a, **kw):
        result = crear(*a, **kw)
        monkeypatch.setattr(result['sin']['objeto'], 'Activate', lambda: 0)
        return result
    monkeypatch.setattr(tool,'casos_del_anio',copias)
    report, rc = tool.ejecutar(app,plan)
    assert rc != 0 and report['estado'] != 'completo'
    assert 'copia anual' in report['error'] and report['restitucion']['ok']


def test_no_copia_corto_plazo_cuya_activacion_falla(anual, monkeypatch):
    """072:RF-23, 072:RF-28: la copia anual no usa un escenario ajeno al origen."""
    tool,app,plan,projection,source,*_=anual
    monkeypatch.setattr(source,'Activate',lambda:1)
    before=list(app.creados)
    with pytest.raises(PideError,match='origen'):
        tool.casos_del_anio(app,{'sin':source,'con':source},5,lambda f:None,estudio_id='copia_fallida')
    assert app.creados==before


# ---------------------------------------------------------------- 072 T14: la obra que pida el año
def _con_proyeccion(tmp_path, plan, projection, filas):
    projection['filas'] = filas
    plan['proyeccion_anual'] = _json(tmp_path / 'proyeccion.json', projection)


def _fila(tool, load, year, p, q):
    return {'anio': year, 'alimentador': 'Red_A', 'carga': tool.clave_pf(load), 'clase': 'escaladas',
            'objetivo': 'Red_A', 'p_kw': p, 'q_kvar': q}


def _tipo(app, nombre):
    return next(t for t in app.carpetas['equip'].GetContents('*.TypTr2', 1) if t.loc_name == nombre)


def test_el_anio_prueba_las_candidatas_en_orden_y_se_queda_con_la_primera_que_cumple(anual, tmp_path):
    """072:RF-25, 072:RF-26 (T14) — la que no cumple se retira; la elegida queda encima de la de corto plazo."""
    tool, app, plan, projection, source, load, transformer, works = anual
    # 400 kW: con el tipo A (0,30 MVA) el transformador queda al 133 % y no cumple; con el B (0,60 MVA), al 67 %.
    _con_proyeccion(tmp_path, plan, projection, [_fila(tool, load, y, p, q) for y, p, q in
                                                 [(5, 400, 20), (6, 420, 10), (7, 450, -10)]])
    a, b = tool.clave_pf(works[1]), tool.clave_pf(works[2])
    plan['obras_por_anio'] = [{'anio': 5, 'variacion': a, 'alternativa': 1}, {'anio': 5, 'variacion': b, 'alternativa': 2}]
    before = (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0, report
    primero = report['anios'][0]
    assert [(o['variaciones'], o['cumple']) for o in primero.get('obras_probadas', [])] == [([a], False), ([b], True)]
    assert [row['obras_aplicadas'] for row in report['anios']] == [[b], [], []]
    assert all(a not in row['obras_acumuladas'] and b in row['obras_acumuladas'] for row in report['anios'])
    assert all(row['despues']['cumple'] for row in report['anios'])
    assert report['restitucion']['ok'] is True and app.GetActiveStudyCase() is source
    assert before == (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))


def test_la_candidata_que_no_hace_falta_sigue_para_el_anio_que_la_pida(anual):
    """072:RF-25, 072:RF-26 (T14) — cada año pide solo lo que le falta, encima de lo del año anterior."""
    tool, app, plan, projection, source, load, transformer, works = anual
    a, b = tool.clave_pf(works[1]), tool.clave_pf(works[2])
    plan['obras_por_anio'] = [{'anio': 5, 'variacion': a, 'alternativa': 1}, {'anio': 5, 'variacion': b, 'alternativa': 2}]
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0, report
    assert [row['obras_aplicadas'] for row in report['anios']] == [[a], [b], []]
    assert [[o['variaciones'] for o in row.get('obras_probadas', [])] for row in report['anios']] == [[[a]], [[b]], []]
    assert report['anios'][-1]['obras_acumuladas'] == sorted({tool.clave_pf(works[0]), a, b})
    assert report['restitucion']['ok'] is True


def test_ninguna_sola_basta_ni_juntas_bloquea_y_conserva_el_origen(anual, tmp_path):
    """072:RF-25, 072:RF-28 (T14) — sin una obra que resuelva el año, bloqueado y el origen intacto."""
    tool, app, plan, projection, source, load, transformer, works = anual
    _con_proyeccion(tmp_path, plan, projection, [_fila(tool, load, y, 900, 0) for y in (5, 6, 7)])
    plan['obras_por_anio'] = [{'anio': 5, 'variacion': tool.clave_pf(works[1]), 'alternativa': 1},
                              {'anio': 5, 'variacion': tool.clave_pf(works[2]), 'alternativa': 2}]
    before = (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))
    report, rc = tool.ejecutar(app, plan)
    assert rc != 0 and 'no resuelven' in report['error'] and report['estado'] != 'completo'
    assert [o['cumple'] for o in report['anios'][0].get('obras_probadas', [])] == [False, False]
    assert report['restitucion']['ok'] is True and app.GetActiveStudyCase() is source
    assert before == (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))


@pytest.mark.parametrize('dato, esperado, coincide', [
    ({'anio': 5, 'barra': 'B1', 'u': 0.94}, 5, True),
    ({'Red_A': {'anio': 6, 'barra': 'B1'}}, 6, False),
    (None, None, None)])
def test_el_anio_en_que_vuelve_a_fallar_es_el_punto_de_partida(anual, tmp_path, dato, esperado, coincide):
    """072:RF-26 (T14), 098:RF-39, 098:RF-40 — el año del estudio frente al medido; si difieren, se dice."""
    tool, app, plan, projection, source, load, transformer, works = anual
    corto = {k: v for k, v in plan['corto_plazo'].items() if k != 'evidencia'}
    evidencia = {**corto, 'estado': 'aceptado'}
    if dato is not None:
        evidencia['vuelve_a_fallar'] = dato
    plan['corto_plazo']['evidencia'] = _json(tmp_path / 'corto_vuelve.json', evidencia)
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0, report
    assert report.get('punto_de_partida') == {'anio_del_estudio': esperado, 'primer_anio_medido': 5, 'coincide': coincide}
    avisos = [a for a in report['avisos'] if 'vuelve a fallar' in a]
    assert bool(avisos) is (coincide is False)
    if avisos:
        assert 'año 6' in avisos[0] and 'año 5' in avisos[0]


def _curva_anual(base_kw, tasa, semilla):
    """Tres años cuarto horarios con forma diaria y la tasa dada; semilla fija: el resultado no depende del sorteo."""
    import numpy as np
    from convertersmartgrid.adaptadores.pronostico_demanda import CurvaCompacta
    t = np.arange(np.datetime64('2023-01-01', 'ns'), np.datetime64('2026-01-01', 'ns'), np.timedelta64(15, 'm'))
    anios = (t - t[0]) / np.timedelta64(365, 'D')
    bloque = ((t - t[0]) / np.timedelta64(15, 'm')).astype(int) % 96
    forma = 1 + .3 * np.sin(2 * np.pi * bloque / 96 - 1.2)
    ruido = 1 + .02 * np.random.default_rng(semilla).standard_normal(len(t))
    return CurvaCompacta(t, base_kw * (1 + tasa) ** anios * forma * ruido)


def test_proyeccion_emitida_por_la_031_da_la_obra_de_cada_anio_y_restituye(anual, tmp_path):
    """072:RF-23 a 072:RF-28 (T14) — sin filas a mano: la proyección la emite y la acepta la 031, como en la web."""
    import math
    from convertersmartgrid.adaptadores import proyeccion_anual as pa
    from convertersmartgrid.adaptadores.digital_twin.pronostico import Objetivo
    from convertersmartgrid.adaptadores.pronostico_demanda import Dataset
    tool, app, plan, projection, source, load, transformer, works = anual
    objetivos = [Objetivo(clase, 'Red_A', m, m, _curva_anual(base * (.3 if m == 'kVAR' else 1.0), .10, 7 + i), {})
                 for i, (clase, base, m) in enumerate((('cabecera', 120.0, 'kW'), ('cabecera', 120.0, 'kVAR'),
                                                       ('escaladas', 90.0, 'kW'), ('escaladas', 90.0, 'kVAR')))]
    dataset = Dataset(objetivos, [], [], {})
    competencia = pa.competir(dataset, candidatos=['tasa_de_un_anio', 'sin_crecimiento'], paso_meses=3)
    emitida, evaluacion = pa.proyectar(dataset, competencia, proyecto='P', anio_base=2030, anio_corto=4, anio_fin=7,
                                       cargas=[pa.Carga(tool.clave_pf(load), 'Red_A', 100.0)],
                                       orden={'operador': 'operador de prueba', 'fecha': '2026-11-20'})
    assert evaluacion['estado'] == 'aceptado'
    plan['proyeccion_anual'] = pa.escribir_proyeccion(tmp_path / 'emitida', emitida, evaluacion)
    por_anio = {f['anio']: f for f in emitida['filas']}
    assert sorted(por_anio) == [5, 6, 7]
    s = {y: math.hypot(f['p_kw'], f['q_kvar']) / 1000 for y, f in por_anio.items()}
    # Las capacidades salen de lo emitido: la de corto plazo no llega al año 5 y la primera candidata aguanta hasta el 7.
    _tipo(app, 'Corto').strn = s[5] / 0.9
    _tipo(app, 'Anual_A').strn = max(s.values()) / 0.6
    _tipo(app, 'Anual_B').strn = max(s.values()) / 0.3
    assert 100 * math.hypot(load.plini, load.qlini) / _tipo(app, 'Corto').strn < 80, 'el corto plazo debe cumplir hoy'
    a, b = tool.clave_pf(works[1]), tool.clave_pf(works[2])
    plan['obras_por_anio'] = [{'anio': 5, 'variacion': a}, {'anio': 6, 'variacion': b}]
    before = (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0, report
    assert report['proyeccion']['modelo'] == emitida['modelo'] and report['primer_anio_incumplimiento'] == 5
    assert [row['obras_aplicadas'] for row in report['anios']] == [[a], [], []]
    assert all(row['despues']['cumple'] for row in report['anios'])
    assert report['restitucion']['ok'] is True and app.GetActiveStudyCase() is source
    assert before == (load.plini, load.qlini, load.scale0, tool.clave_pf(transformer.typ_id))
    for year, fila in por_anio.items():
        caso = next(c for c in app.carpetas['study'].GetContents('*.IntCase', 1)
                    if f'Año {year:02d}' in tool.clave_pf(c) and c.loc_name == 'Con proyecto')
        caso.Activate()
        assert load.plini * load.scale0 == pytest.approx(fila['p_kw'] / 1000)
        assert load.qlini * load.scale0 == pytest.approx(fila['q_kvar'] / 1000)
    source.Activate()


def test_sin_alternativa_lo_declarado_para_el_anio_va_junto(anual, tmp_path):
    """072:RF-25 (T14) — sin «alternativa», las obras de un año son una sola (una sección con su maniobra)."""
    tool, app, plan, projection, source, load, transformer, works = anual
    a, b = tool.clave_pf(works[1]), tool.clave_pf(works[2])
    plan['obras_por_anio'] = [{'anio': 5, 'variacion': a}, {'anio': 5, 'variacion': b}]
    report, rc = tool.ejecutar(app, plan)
    assert rc == 0, report
    assert [row['obras_aplicadas'] for row in report['anios']] == [[a, b], [], []]
    assert report['anios'][0].get('obras_probadas') == [{'variaciones': [a, b], 'cumple': True, 'problemas': 0}]
    assert report['restitucion']['ok'] is True
