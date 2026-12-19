"""El conversor unificado (spec 118): diagnóstico que decide y lo guardado que no se repite.

Chincha (2026-12-15): la carga de un alimentador cuya escalera no cumplió seguía en la red que leía el oráculo y en la
escalera de los demás, que se juzgaban con una carga que no se iba a quedar en esa conexión. Redes y nombres sintéticos.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip('scipy')

import test_escalera_partida_no_converge as partida_087  # noqa: E402
from convertersmartgrid.adaptadores import optimizacion_oraculo as oo  # noqa: E402
from convertersmartgrid.presentacion.web import services  # noqa: E402


def test_118_rf8_la_revision_fisica_va_antes_de_apartar_cargas(monkeypatch):
    """118:RF-8 — si lo físico explica que no converja, ninguna carga se aparta; si no, solo la que no se queda en esa
    conexión, no las demás."""
    ora = partida_087._oraculo([('Carga_G', 6.0), ('Carga_P', 0.1)])
    pasos = []

    def revision(explica):
        def revisar(*_a, **_k):
            pasos.append('física')
            return {'obras': [{'clase': 'seccion'}] if explica else [], 'hallazgos': ['x'] if explica else [],
                    'converge_con': explica, 'converge_sin_cargas_con': explica}
        return revisar
    monkeypatch.setattr(oo, 'con_correcciones', lambda o, _obras: o)
    monkeypatch.setattr(oo, 'revision_fisica', revision(True))
    r = oo.cargas_que_no_caben(ora)
    assert r['criterio'] == 'fisica' and r['culpables'] == [] and pasos == ['física']
    monkeypatch.setattr(oo, 'revision_fisica', revision(False))
    r = oo.cargas_que_no_caben(ora)
    assert r['culpables'] == ['Carga_G'] and pasos == ['física', 'física']


def test_118_rf9_las_cargas_de_una_escalera_sin_cumple_se_apartan_desde_el_principio(monkeypatch, tmp_path):
    """118:RF-9 — las del alimentador que va a la SET nueva salen de la lectura del oráculo y de la escalera de los demás;
    las del que cumplió y las del propio alimentador siguen."""
    partida: dict = {}
    por_alim = {'F1': [{'variacion': 'C1'}], 'F2': [{'variacion': 'C2'}, {'variacion': 'C3'}], 'F3': [{'variacion': 'C4'}]}
    previos = {'F2': {'resultado': 'a_set_nueva'}, 'F3': {'resultado': 'cumple'}}
    assert services._apartar_las_sin_cumple(partida, previos, por_alim) == ['C2', 'C3']
    assert services._culpables_de_otros(partida, 'F1') == ['C2', 'C3']
    assert services._culpables_de_otros(partida, 'F2') == []
    assert services._apartar_las_sin_cumple({}, {'F3': {'resultado': 'cumple'}}, por_alim) == []

    planes = []

    class _Alto(Exception):
        pass

    def guion(_ws, _ctx, _script, plan, *, nombre, args=(), **_k):
        planes.append(dict(plan))
        raise _Alto
    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, project: 'Carpeta')
    monkeypatch.setattr(services, 'native_action_context', lambda *a, **k: {})
    monkeypatch.setattr(services, '_fichas_sed_del_perfil', lambda: {})
    p = SimpleNamespace(tension_min_pu=0.95, cargabilidad_max_pct=100.0, semilla=1)
    orden = [{'sed': 'S1', 'variacion': 'C1', 'barra': 'B1', 'alimentador': 'F1'}]
    for feeders, apartadas in ((['F1'], ['C2', 'C3']), (['F1', 'F2'], None)):
        with pytest.raises(_Alto):
            services._preparar_oraculo(partida_087._ws(tmp_path), partida_087._Ctx(), 'P', feeders, orden,
                                       {'p': p, 'perfil': {}, 'lectura': {}, 'anio_casos': 2026}, partida=partida)
        assert planes[-1].get('apartar_variaciones') == apartadas, 'las del alimentador que se elige no se apartan'
        assert [c['variacion'] for c in planes[-1]['nuevas']] == ['C1']


def _medidas(n, aciertos, version):
    """``n`` variantes medidas, distintas, con ``aciertos`` iguales en el oráculo y en DIgSILENT."""
    from convertersmartgrid.dominio import modelo_obras as mo

    filas = []
    for i in range(n):
        rasgos = {**{k: 0.0 for k in mo.RASGOS}, 'costo_anual': float(i + 1), 'oraculo_cumple': 1.0}
        filas.append(mo.fila_medida('S', f'S/A{i}', rasgos, i < aciertos, version_oraculo=version, medido={'maxima': True}))
    return filas


def test_118_rf15_la_busqueda_global_solo_manda_con_el_95_por_ciento(monkeypatch, tmp_path):
    """118:RF-15 — en sombra mientras la cota de la concordancia de la versión vigente no llegue al 95 %: ni con pocas
    medidas, ni con las de otra versión, ni sin fichero."""
    from convertersmartgrid.dominio import modelo_obras as mo

    ruta = tmp_path / 'variantes_medidas.jsonl'
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    assert not services.el_oraculo_manda()
    for n, aciertos, version, manda in ((200, 200, oo.VERSION_ORACULO, True), (200, 170, oo.VERSION_ORACULO, False),
                                        (20, 20, oo.VERSION_ORACULO, False), (200, 200, 'otra', False)):
        ruta.unlink(missing_ok=True)
        mo.anadir(ruta, _medidas(n, aciertos, version))
        assert services.el_oraculo_manda() is manda, (n, aciertos, version)


def test_118_rf16_digsilent_recibe_solo_la_elegida_de_la_busqueda_global():
    """118:RF-16 — la combinación de la búsqueda global es la única que se lleva a DIgSILENT, aunque la escalera tenga otra
    más barata; las demás quedan para cuando DIgSILENT no la confirme. El que ya cumple no cambia."""
    from convertersmartgrid.aplicacion.escalera_optima import Variante

    banco = Variante('banco', ('bancos',), [{'clase': 'condensador'}], {'bancos': 1.0})
    seccion = Variante('sección', ('seccion',), [{'clase': 'seccion'}], {'seccion': 2.0})
    terna = Variante('terna', ('terna',), [{'clase': 'terna'}], {'terna': 1.0})
    costos = {'bancos': 1.0, 'seccion': 10.0, 'terna': 30.0}
    alims = [oo.Alimentador(f, [banco, seccion, terna], lambda v, _p: sum(costos[e] for e in v.escalones))
             for f in ('A1', 'A2', 'A3')]

    def e(**kw):
        return {'orden': [banco, terna], 'elegida': 'banco',
                'tabla': [{'nombre': 'banco', 'cumple': True, 'costo_anual': 1.0},
                          {'nombre': 'terna', 'cumple': True, 'costo_anual': 30.0}], **kw}
    eleccion = {'A1': e(), 'A2': e(ya_cumple=True), 'A3': e()}
    r = services._con_la_busqueda_global(SimpleNamespace(log=lambda _m: None), {'alims': alims}, eleccion,
                                         {'elegidas': {'A1': ['banco', 'sección'], 'A2': ['terna']}})
    v, costo = services._la_del_oraculo_en_bloque(r['A1'])
    assert v.nombre == 'banco + sección' and costo == 11.0 and len(v.obras) == 2
    assert v.cantidades == {'bancos': 1.0, 'seccion': 2.0} and v.escalones == ('bancos', 'seccion')
    assert [x.nombre for x in r['A1']['orden']] == ['banco + sección', 'banco', 'terna']
    assert 'manda' not in r['A2'] and 'manda' not in r['A3']
    assert services._la_del_oraculo_en_bloque(r['A3'])[0].nombre == 'banco'


def test_118_rf5_lo_que_digsilent_no_confirma_se_guarda_y_se_usa_en_la_siguiente_eleccion(tmp_path):
    """118:RF-5 — la elegida que DIgSILENT rechaza queda como variante medida que no cumple, y con ella el escalón no se
    vuelve a medir en un problema parecido de otro alimentador."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.dominio import modelo_obras as mo

    v = eo.Variante('terna', ('terna',), [{'clase': 'terna', 'tramos': ['T1']}], {'terna': 1.0})
    e = {'margen': 0.8, 'tabla': [{'nombre': 'terna', 'cumple': True, 'motivos': [], 'costo_anual': 5.0}]}
    ruta = tmp_path / 'variantes_medidas.jsonl'
    for a in (f'A{i}' for i in range(mo.SIMILARES_MINIMOS)):
        fila = {'tabla': [{'nombre': 'terna', 'maxima': False, 'fraccion': None, 'factible': False, 'motivo': 'no converge'}]}
        mo.anadir(ruta, services._variantes_medidas('P', a, fila, [v], e, 1000.0, 0.95))
    filas = mo.leer(ruta)
    assert len(filas) == mo.SIMILARES_MINIMOS and not any(f['cumple'] for f in filas)
    escalon = eo.escalon(('terna',))
    problema = mo.problema_de(e, 1000.0)
    assert mo.sin_exito_en_similares(filas, escalon, problema, 'P/OTRO')
    assert not mo.sin_exito_en_similares([], escalon, problema, 'P/OTRO')


def test_118_rf1_la_concordancia_dice_como_va_la_version_vigente(monkeypatch, tmp_path):
    """118:RF-1 — el registro y el fichero guardado llevan la cuenta de la versión vigente con los motivos de DIgSILENT;
    contada sobre las filas congeladas salía siempre vacía. Una medida repetida cuenta una vez."""
    import json

    from convertersmartgrid.dominio import concordancia_oraculo as co
    from convertersmartgrid.dominio import modelo_obras as mo

    filas = _medidas(10, 7, oo.VERSION_ORACULO)
    for f in filas[7:]:
        f['motivo_digsilent'] = ['tension_carga_nueva']
    mo.anadir(tmp_path / 'variantes_medidas.jsonl', filas + filas[:2])
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    registro = []
    services.concordancia_del_oraculo(registro.append)
    assert any(f'Oráculo {oo.VERSION_ORACULO}: igual en 7 de 10' in x for x in registro), registro
    v = json.loads((tmp_path / co.FICHERO_CONGELADO).read_text(encoding='utf-8'))['por_version'][oo.VERSION_ORACULO]
    assert v['n'] == 10 and v['falsos_factibles'] == 3
    assert v['motivos_falsos_factibles'] == {'tension_carga_nueva': 3}


def test_118_rf18_las_planificaciones_toman_la_misma_tasa_y_no_la_bruta():
    """118:RF-18 — la cabecera que subió un 14,7 % por un cliente en bloque no hace crecer al existente un 14,7 %: sin
    saber cuánto entró en bloque, la vegetativa del perfil. Sin tasa en el perfil queda la medida, y se dice."""
    medidas = {'F1': {'tasa': 0.147, 'origen': 'medida', 'anios': [2025, 2026], 'max_anterior_kw': 100.0,
                      'max_ultimo_kw': 114.7}}
    avisos: list[str] = []
    r = services._tasas_del_existente(medidas, ['F1', 'F2'], 0.0346, avisos)
    assert {f: round(x['tasa'], 4) for f, x in r.items()} == {'F1': 0.0346, 'F2': 0.0346}
    assert any(a.startswith('F1') for a in avisos) and any(a.startswith('F2') for a in avisos)
    avisos = []
    assert services._tasas_del_existente(medidas, ['F1'], None, avisos)['F1']['tasa'] == 0.147 and 'bloque' in avisos[0]
    sin: list[str] = []
    assert services._tasas_del_existente(None, ['F1'], None, sin) == {} and sin == []


def test_118_rf20_rf24_el_tiempo_de_cada_guion_en_el_trabajo_de_cualquier_modulo(monkeypatch, tmp_path):
    """118:RF-20, 118:RF-24 — cada orden a DIgSILENT se mide en el trabajo, por alimentador si es de uno solo, y el
    trabajo termina diciéndolo; sin nada medido no añade ninguna línea."""
    from convertersmartgrid.presentacion.web import jobs

    ctx = SimpleNamespace(cronometro=jobs.Cronometro(), run_process=lambda *a, **k: 0)
    monkeypatch.setattr(services, '_require_pf', lambda: (tmp_path, 'python'))
    monkeypatch.setattr(services, 'pf_subprocess_env', lambda d: {})
    ws = SimpleNamespace(plans_dir=tmp_path / 'planes', out_dir=tmp_path / 'salida')
    for fs in (['F1'], ['F1'], ['F1', 'F2']):
        services.guion_pf(ws, ctx, 'obras_pf.py', {'feeders': fs}, nombre='escalera_datos')
    filas = {(x['alimentador'], x['etapa']): x['veces'] for x in ctx.cronometro.resumen()}
    assert filas == {('F1', 'DIgSILENT escalera_datos'): 2, ('(sistema)', 'DIgSILENT escalera_datos'): 1}

    textos: list[str] = []
    jobs.JobManager._decir_tiempos(SimpleNamespace(cronometro=ctx.cronometro, log=textos.append))
    assert textos[0].startswith('Tiempo por etapa') and 'F1 DIgSILENT escalera_datos' in textos[0]
    textos.clear()
    jobs.JobManager._decir_tiempos(SimpleNamespace(cronometro=jobs.Cronometro(), log=textos.append))
    assert textos == []


def _zona_118(monkeypatch, tmp_path, filas, expreso_cumple):
    """«Con proyecto» con una carga que no cabe en F1: el orden de lo que se corrige, se prueba y se propone."""
    from apoyo import activar_perfil_de_referencia

    activar_perfil_de_referencia(monkeypatch, tmp_path)
    orden: list = []
    carga = {'sed': 'N', 'alimentador': 'F1', 'kw': 900.0, 'variacion': 'Carga_N', 'barra': 'B'}
    otra = {'sed': 'M', 'alimentador': 'F2', 'kw': 50.0, 'variacion': 'Carga_M', 'barra': 'C'}
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [dict(carga), dict(otra)])
    monkeypatch.setattr(services, 'verificar_lo_puesto_a_mano', lambda *a, **k: {})
    monkeypatch.setattr(services, 'asegurar_proyeccion_anual', lambda *a, **k: None)
    monkeypatch.setattr(services, '_retirar_planes_de_zona', lambda *a, **k: [])
    monkeypatch.setattr(services, '_registrar_corrida', lambda *a, **k: None)
    monkeypatch.setattr(services, '_pide_por_anios_tras_con_proyecto', lambda *a, **k: {})
    monkeypatch.setattr(services, 'optimizar_con_proyecto', lambda *a, **k: {'caben': 1, 'a_set_nueva': [dict(carga)]})

    def existente(ws, ctx, project, fs, activas, memo, opciones, comparar=None, apartar=()):
        orden.append(('existente', fs, activas, list(apartar)))
        if isinstance(filas, Exception):
            raise filas
        return filas

    def troncal(*_a, **_k):
        orden.append(('troncal',))
        return {'cumple': True, 'hecho': {'obras': [], 'avisos': []}} if expreso_cumple else {'cumple': False, 'motivos': []}

    def set_nueva(*_a, **_k):
        orden.append(('set',))
        return {'avisos': []}
    monkeypatch.setattr(services, '_escalera_sin_cargas', existente)
    monkeypatch.setattr(services, '_probar_alimentador_nuevo', troncal)
    monkeypatch.setattr(services, 'set_nueva_proponer', set_nueva)
    textos: list[str] = []
    ctx = SimpleNamespace(log=textos.append, check_cancel=lambda: None)
    r = services.con_proyecto_optimizar(SimpleNamespace(obras_aplicadas=[]), ctx, 'P', ['F1', 'F2'])
    return r, orden, textos


def test_118_rf28_el_existente_fuera_de_norma_se_corrige_antes_de_la_troncal(monkeypatch, tmp_path):
    """118:RF-28 — F1 está fuera de norma sin la carga de la zona: su escalera va primero, sin esa carga y con las demás;
    luego la troncal, medida con él corregido, y si las dos juntas cumplen no hay SET nueva."""
    filas = {'F1': {'resumen': {'cumple': True, 'elegida': 'banco 300 kvar'}, 'escalera': None}}
    r, orden, _t = _zona_118(monkeypatch, tmp_path, filas, True)
    assert orden == [('existente', ['F1'], ['Carga_M'], ['Carga_N']), ('troncal',)]
    assert r['set_nueva']['existentes'] == {'F1': {'cumple': True, 'elegida': 'banco 300 kvar'}}
    assert r['set_nueva']['solucion'] == 'expreso'
    _r, orden, _t = _zona_118(monkeypatch, tmp_path, filas, False)
    assert [x[0] for x in orden] == ['existente', 'troncal', 'set'], 'la SET nueva, solo si las dos juntas no bastan'


def test_118_rf28_si_el_existente_no_se_puede_corregir_la_zona_sigue(monkeypatch, tmp_path):
    """118:RF-28 — un fallo al corregirlo se dice y no tumba el trabajo; el que ya estaba en norma no lleva obras."""
    r, orden, textos = _zona_118(monkeypatch, tmp_path, services.UserError('sin lectura'), True)
    assert [x[0] for x in orden] == ['existente', 'troncal'] and r['set_nueva']['existentes']['F1']['cumple'] is None
    assert any('sin lectura' in t for t in textos)
    r, _orden, _t = _zona_118(monkeypatch, tmp_path, {}, True)
    assert r['set_nueva']['existentes'] == {'F1': {'cumple': True, 'elegida': None}}


def test_118_rf28_la_lectura_del_existente_aparta_las_cargas_de_la_zona(monkeypatch, tmp_path):
    """118:RF-28 — lo que DIgSILENT lee para saber si el existente está en norma va sin las cargas que no se quedan en él."""
    from apoyo import activar_perfil_de_referencia

    activar_perfil_de_referencia(monkeypatch, tmp_path)
    planes: list[dict] = []
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, project: 'C')
    monkeypatch.setattr(services, 'native_action_context', lambda *a, **k: {})
    monkeypatch.setattr(services, '_guion_pf', lambda ws, ctx, g, plan, **k: planes.append(plan) or (
        0, {'alimentadores': {'F1': {'bajas': []}}}, None))
    ctx = SimpleNamespace(log=lambda _t: None, check_cancel=lambda: None)
    assert services._bajas_sin_cargas(None, ctx, 'P', ['F1'], {}, apartar=['Carga_N']) == {'F1': []}
    assert planes[0]['apartar_variaciones'] == ['Carga_N']


@pytest.mark.parametrize('semilla', range(8))
def test_118_rf27_la_troncal_llega_a_cada_carga_nueva_y_el_existente_conserva_la_suya(semilla):
    """118:RF-27 — sobre una red sorteada con las cargas nuevas en sus derivaciones: una línea nueva hasta cada barra de
    carga nueva, se abre solo su derivación y ningún kW existente cambia de alimentador."""
    import random

    from test_set_nueva import _red

    from convertersmartgrid.aplicacion import set_nueva as sn

    r = random.Random(semilla)
    n = r.randint(6, 40)
    enlaces = [(f'B{r.randrange(i)}', f'B{i}') for i in range(1, n)]
    nuevas = {f'N{j}': f'B{r.randrange(1, n)}' for j in range(r.randint(1, 6))}
    red = _red(enlaces + [(b, c) for c, b in nuevas.items()])
    kw = {f'B{i}': r.uniform(1, 90) for i in range(1, n)}
    ramas = sn.ramas_a_trasladar(red, 'B0', set(nuevas), kw, max_ramas=1, por_carga=True)
    assert {x['nodo'] for x in ramas} == set(nuevas), f'semilla {semilla}'
    assert {x['entrada'] for x in ramas} == {f'L_{b}_{c}' for c, b in nuevas.items()}
    assert sum(x['kw_existente'] for x in ramas) == 0.0
    obras = services.obras_de_troncal([{**x, 'cabecera': 'SET', 'largo_km': 1.0} for x in ramas], 'AA240')
    assert {o['hasta'] for o in obras} == set(nuevas) and {o['desde'] for o in obras} == {'SET'}
    assert sorted(a for o in obras for a in o['abrir']) == sorted(x['entrada'] for x in ramas)
