"""Spec 031, RF-31 a RF-42: la proyección entra antes de calibrar, con el modelo elegido, y la tasa manual como opción.

Pisco (2026-12-05) estaba calibrado y validado, pero sin proyección anual: la escalera de «Con proyecto» siguió con la tasa
del perfil. El usuario: «¿de qué sirve que ingrese después de la calibración? Los pronósticos deben ingresar antes de la
calibración, para cada año en cada caso»; «su flujo es usar los pronósticos que hizo el modelo elegido»; y la tasa a mano,
«una opción», cuando el histórico no es sólido. Lo de la norma (RM N.° 428-2017-MEM/DM, art. 7) va con su numeral.
Datos sintéticos y carpetas temporales: sin DIgSILENT ni tarjeta gráfica.
"""
from __future__ import annotations

import inspect
import json
from pathlib import Path
import sys

import pytest

from convertersmartgrid.adaptadores import proyeccion_anual as pa
from convertersmartgrid.adaptadores.pronostico_demanda import Dataset, Fuentes

sys.path.insert(0, str(Path(__file__).parent))
from test_proyeccion_anual import _dataset, _objetivo  # noqa: E402
from apoyo import activar_perfil_de_referencia, fuente_servicios_web  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _referencia(monkeypatch, tmp_path_factory):
    """086:RF-178: la cola del horizonte sale del crecimiento del perfil; con el de referencia, el 3 % de antes."""
    activar_perfil_de_referencia(monkeypatch, tmp_path_factory.mktemp('perfil_referencia'))   # fuera de tmp_path


@pytest.fixture(scope='module')
def crece():
    d = _dataset(alimentadores=1)
    return d, pa.competir(d, paso_meses=3)


def _emitir(carpeta: Path, d, c, *, validados: int | None = None, orden: dict | None = None, proyecto: str = 'P'):
    """Una proyección escrita como la deja ``pronosticar_estudio``; ``validados`` fija lo medido contra lo ocurrido."""
    pro, ev = pa.proyectar(d, c, proyecto=proyecto, anio_base=2026, anio_corto=4, anio_fin=8, orden=orden)
    if validados is not None:
        ev = {**ev, 'horizonte_validado_anios': validados}
    referencia = pa.escribir_proyeccion(carpeta, pro, ev)
    if ev['estado'] == 'aceptado':
        pa.fijar_vigente(carpeta, referencia)
    return pro, ev


# ------------------------------------------------------------------ RF-32: el corto plazo usa el modelo elegido
def test_corto_plazo_usa_la_proyeccion_aceptada_tal_cual(crece, tmp_path):
    """031:RF-32, 031:RF-11 — aceptada (RF-7), los años del corto plazo salen de ella."""
    d, c = crece
    _emitir(tmp_path, d, c, orden={'operador': 'J. Pérez'})
    alcance = pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346)
    assert alcance['origen'] == 'proyeccion_aceptada' and 'aceptada' in alcance['aviso']
    assert alcance['factores'] == pa.factores_anuales_de_la_proyeccion(pa.proyeccion_aceptada(tmp_path, 'P'), 'F0', 4)
    assert alcance['historico_solido'] is True


def test_corto_plazo_usa_la_validada_y_lo_dice(crece, tmp_path):
    """031:RF-32, 031:RF-33 — sin aceptar pero validada en los años del corto plazo: se usa en ellos, nunca en el PIDE."""
    d, c = crece
    _pro, ev = _emitir(tmp_path, d, c, validados=4)
    assert ev['estado'] == 'sin_aceptar' and pa.proyeccion_aceptada(tmp_path, 'P') is None
    alcance = pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346)
    assert alcance['origen'] == 'corto_plazo_validado', 'Pisco: validada y aun así seguía la tasa del perfil'
    assert f"validada en 4 de {ev['anios_a_validar']} años, usada solo en el corto plazo" in alcance['aviso']
    emitida = pa.proyeccion_emitida(tmp_path, 'P')
    assert alcance['factores'] == pa.factores_anuales_de_la_proyeccion(emitida, 'F0', 4)
    assert alcance['factores'] != {k: 1.0346 ** k for k in range(1, 5)}
    # El largo plazo y el PIDE siguen pidiendo la aceptación (RF-7).
    assert pa.tasa_de_alcance(tmp_path, 'P', ['F0'], .0346)['origen'] == 'perfil'
    assert pa.proyeccion_emitida(tmp_path, 'OTRO') is None, 'la de otro proyecto no vale'


def test_sin_validar_se_usa_el_modelo_elegido_y_sin_pronostico_la_tasa(crece, tmp_path):
    """031:RF-32, 031:RF-42 — validada en menos años que el corto plazo, el modelo elegido se usa igual y se dice su estado;
    la tasa del perfil, solo sin pronóstico, y lo dice; el histórico corto solo sugiere la tasa manual."""
    d, c = crece
    sin = pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346)
    assert sin['origen'] == 'perfil' and 'sin pronóstico del modelo para F0' in sin['aviso']
    assert 'tasa del perfil, 3.46 %/año' in sin['aviso'] and sin['historico_solido'] is False
    _emitir(tmp_path, d, c, validados=2)
    alcance = pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346)
    emitida = pa.proyeccion_emitida(tmp_path, 'P')
    assert alcance['origen'] == 'sin_validar', 'usuario: «su flujo es usar los pronósticos que hizo el modelo elegido»'
    assert alcance['factores'] == pa.factores_anuales_de_la_proyeccion(emitida, 'F0', 4)
    assert alcance['factores'] != {k: 1.0346 ** k for k in range(1, 5)}
    assert 'validada en 2 de' in alcance['aviso'] and 'se usa igual' in alcance['aviso']
    assert alcance['historico_solido'] is False and 'validación no pasa' in alcance['motivo']
    (tmp_path / 'evaluacion.json').write_text('{}', encoding='utf-8')
    assert pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346)['origen'] == 'perfil', 'una huella rota no se usa'


# ------------------------------------------------------------------ RF-34: máximas por año
def test_maximas_del_corto_plazo_anio_base_medido_y_siguientes_pronosticados(crece, tmp_path):
    """031:RF-34 — el año 0 es la máxima medida; los siguientes, las máximas pronosticadas (máxima / base = factor de la escalera)."""
    d, c = crece
    sin = pa.maximas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, 2000.0)
    assert sin['origen'] == 'perfil' and sin['maximas_kw'][0] == 2000.0
    assert sin['maximas_kw'][3] == pytest.approx(2000.0 * 1.05 ** 3) and 'tasa del perfil' in sin['aviso']
    _emitir(tmp_path, d, c, validados=4)
    con = pa.maximas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, 2000.0)
    assert con['origen'] == 'corto_plazo_validado' and con['maximas_kw'][0] == 2000.0
    factores = pa.alcance_anual(tmp_path, 'P', 'F0', 4, .05)['factores']
    assert {k: con['maximas_kw'][k] / 2000.0 for k in range(1, 5)} == pytest.approx(factores)
    assert con == pa.maximas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, 2000.0), '031:RF-14: mismo resultado'
    with pytest.raises(pa.ProyeccionError):
        pa.maximas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, float('nan'))


# ------------------------------------------------------------------ RF-35: fijas por año
def test_fijas_del_corto_plazo_con_serie_propia_sin_ella_y_por_potencia(crece, tmp_path):
    """031:RF-35, 031:RF-12, 031:RF-14 — cada fija con su serie; sin ella, la de su alimentador; sin P, por su potencia."""
    d, c = crece
    fijas = [{'cliente': 'C0', 'p_kw': 500.0}, {'cliente': 'X9', 'p_kw': 200.0},
             {'cliente': 'Y1', 'p_kw': None, 'potencia_kva': 100.0}, {'cliente': 'Y2', 'p_kw': None, 'potencia_kva': 300.0}]
    sin = pa.fijas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, fijas)
    assert sin['origen'] == 'perfil' and sin['fijas']['C0']['p_kw'][2] == pytest.approx(500.0 * 1.05 ** 2)
    assert {'Y1', 'Y2'}.isdisjoint(sin['fijas']) and len(sin['avisos']) == 2, 'sin proyección no se imputa el reparto'
    _emitir(tmp_path, d, c, validados=4)
    con = pa.fijas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, fijas)
    datos = pa.proyeccion_emitida(tmp_path, 'P')
    propia = pa._factores_de_filas(datos, 4, lambda f: f['carga'] == 'cliente:C0')
    del_alimentador = pa._factores_de_filas(datos, 4, lambda f: f['carga'] == 'escaladas:F0')
    assert con['fijas']['C0']['origen'] == 'serie_propia' and con['fijas']['C0']['p_kw'][0] == 500.0
    assert con['fijas']['C0']['p_kw'][4] == pytest.approx(500.0 * propia[4])
    assert con['fijas']['X9']['origen'] == 'serie_del_alimentador'
    assert con['fijas']['X9']['p_kw'][3] == pytest.approx(200.0 * del_alimentador[3])
    assert con['fijas']['Y1']['origen'] == 'reparto_por_potencia'
    assert con['fijas']['Y2']['p_kw'][1] == pytest.approx(3 * con['fijas']['Y1']['p_kw'][1])
    assert 'proporción a su potencia instalada' in con['fijas']['Y1']['nota']
    assert json.dumps(con, sort_keys=True) == json.dumps(pa.fijas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, fijas), sort_keys=True)


# ------------------------------------------------------------------ RF-37: tasa por alimentador y año
def test_sed_actualizada_crece_con_la_tasa_de_su_alimentador(crece, tmp_path):
    """031:RF-37, 031:RF-14 — una SED con V en el año 0 vale V × (1 + tasa)^N con la tasa de su alimentador, no la de otro."""
    d, c = crece
    f0 = pa.tasas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .0346, tasa_alimentador=.02)
    f1 = pa.tasas_del_corto_plazo(tmp_path, 'P', 'F1', 4, .0346, tasa_alimentador=.06)
    assert f0['origen'] == f1['origen'] == 'alimentador' and 'tasa medida en su cabecera' in f0['aviso']
    v0, v1 = pa.valor_por_anio(150.0, f0['tasas']), pa.valor_por_anio(150.0, f1['tasas'])
    assert v0[0] == v1[0] == 150.0
    assert v0[3] == pytest.approx(150.0 * 1.02 ** 3) and v1[3] == pytest.approx(150.0 * 1.06 ** 3)
    perfil = pa.tasas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .0346)
    assert perfil['origen'] == 'perfil' and set(perfil['tasas'].values()) == {.0346} and 'tasa del perfil' in perfil['aviso']
    # Con la proyección, la tasa de cada año sale de ella y la SED sigue a la máxima de su alimentador (RF-34).
    _emitir(tmp_path, d, c, validados=4)
    proy = pa.tasas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .0346, tasa_alimentador=.02)
    assert proy['origen'] == 'corto_plazo_validado'
    maximas = pa.maximas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .0346, 1000.0)['maximas_kw']
    assert pa.valor_por_anio(150.0, proy['tasas']) == pytest.approx({k: 150.0 * maximas[k] / 1000.0 for k in range(5)})
    assert proy == pa.tasas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .0346, tasa_alimentador=.02)


# ------------------------------------------------------------------ RF-40 a RF-42: la tasa manual, como opción
def test_la_tasa_manual_manda_y_null_la_borra(crece, tmp_path):
    """031:RF-40 — la que el operador escribe manda sobre el modelo, y el aviso muestra las dos; ``None`` la borra y vuelve
    el modelo; fuera de -20 % a +50 % se rechaza sin tocar lo guardado."""
    d, c = crece
    _emitir(tmp_path, d, c, validados=4)
    modelo = pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346)
    pa.guardar_tasas_manuales(tmp_path, alimentadores={'F0': .02}, autor='operador')
    manual = pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346)
    assert manual['origen'] == 'manual' and manual['factores'] == pytest.approx({k: 1.02 ** k for k in range(1, 5)})
    assert 'tasa manual del operador, 2.00 %/año' in manual['aviso'] and 'la proyección' in manual['aviso'] and 'daba' in manual['aviso']
    tasas = pa.tasas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .0346, tasa_alimentador=.09)
    assert tasas['origen'] == 'manual' and tasas['tasas'] == pytest.approx({k: .02 for k in range(1, 5)})
    maximas = pa.maximas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .0346, 1000.0)
    assert maximas['origen'] == 'manual' and maximas['maximas_kw'][2] == pytest.approx(1000.0 * 1.02 ** 2)
    assert pa.alcance_anual(tmp_path, 'P', 'F1', 4, .0346)['origen'] != 'manual', 'solo donde la escribió'
    for mala in (.9, -.5, 3.5, float('nan'), 'mucho'):
        with pytest.raises(pa.ProyeccionError, match='F0'):
            pa.guardar_tasas_manuales(tmp_path, alimentadores={'F0': mala})
    assert pa.leer_tasas_manuales(tmp_path)['alimentadores'] == {'F0': .02}, 'una mala no deja nada a medias'
    pa.guardar_tasas_manuales(tmp_path, alimentadores={'F0': None})
    assert pa.leer_tasas_manuales(tmp_path)['alimentadores'] == {}
    assert pa.alcance_anual(tmp_path, 'P', 'F0', 4, .0346) == modelo


def test_la_tasa_manual_del_cliente_manda_sobre_su_serie(crece, tmp_path):
    """031:RF-40, 031:RF-35 — la tasa manual de un cliente fijo manda sobre su serie propia y la de su alimentador; la del
    alimentador, sobre la serie del alimentador pero no sobre la serie propia de un cliente."""
    d, c = crece
    _emitir(tmp_path, d, c, validados=4)
    fijas = [{'cliente': 'C0', 'p_kw': 500.0}, {'cliente': 'X9', 'p_kw': 200.0}]
    pa.guardar_tasas_manuales(tmp_path, clientes={'C0': .01}, alimentadores={'F0': .04})
    con = pa.fijas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, fijas)
    assert con['fijas']['C0']['origen'] == 'manual' and con['fijas']['C0']['p_kw'][2] == pytest.approx(500.0 * 1.01 ** 2)
    assert any(a.startswith('C0: tasa manual 1.00 %/año; el modelo daba') for a in con['avisos'])
    assert con['fijas']['X9']['origen'] == 'manual_del_alimentador'
    assert con['fijas']['X9']['p_kw'][3] == pytest.approx(200.0 * 1.04 ** 3)
    pa.guardar_tasas_manuales(tmp_path, clientes={'C0': None}, alimentadores={'F0': None})
    assert pa.fijas_del_corto_plazo(tmp_path, 'P', 'F0', 4, .05, fijas)['fijas']['C0']['origen'] == 'serie_propia'


def test_cambiar_la_tasa_cambia_solo_la_huella_de_sus_alimentadores(tmp_path):
    """031:RF-41 — la huella que suma la recalibración por año cambia en el alimentador tocado (o el de su cliente) y en
    ningún otro; guardar no recalibra nada."""
    antes = {f: pa.huella_de_las_tasas(tmp_path, f, clientes) for f, clientes in (('F0', ['C0']), ('F1', ['C1']))}
    pa.guardar_tasas_manuales(tmp_path, alimentadores={'F0': .03})
    despues = {f: pa.huella_de_las_tasas(tmp_path, f, clientes) for f, clientes in (('F0', ['C0']), ('F1', ['C1']))}
    assert despues['F0'] != antes['F0'] and despues['F1'] == antes['F1']
    pa.guardar_tasas_manuales(tmp_path, clientes={'C1': .05})
    assert pa.huella_de_las_tasas(tmp_path, 'F1', ['C1']) != despues['F1']
    assert pa.huella_de_las_tasas(tmp_path, 'F0', ['C0']) == despues['F0']
    assert sorted(p.name for p in tmp_path.iterdir()) == [pa.ARCHIVO_TASAS_MANUALES], 'solo sus tasas, nada recalibrado'


# ------------------------------------------------------------------ RF-38 y RF-39: la norma (art. 7)
def test_historico_de_diez_anios_que_terminan_en_el_anio_base():
    """031:RF-38 — art. 7.2: el histórico son los últimos 10 años, que terminan en el año base (año 00)."""
    o = _objetivo('cabecera', 'F0', 'kW', '2012-01-01', '2027-01-01', 1000.0, .03, 0)
    assert list(pa.ventana_historica(2025)) == list(range(2016, 2026))
    anios = [a.anio for a in pa.formato_01_de_cabecera([o], sistema_de={'F0': 'S1'}, empresa='E', anio_base=2025)[0].anios]
    assert anios == list(range(2016, 2026)), 'ni los anteriores a la ventana ni el posterior al año base'
    assert len(pa.formato_01_de_cabecera([o], sistema_de={'F0': 'S1'}, empresa='E')[0].anios) == 15, 'sin año base, todo'


def test_energia_demanda_y_factor_de_carga_por_sistema_y_tabla_n1(crece):
    """031:RF-39 — art. 7.4, 7.7 y 7.8: energía, demanda máxima y factor de carga del año 00 al 20 por sistema, con lo medido
    en el año 00 y los factores de carga y coincidencia medidos; la Tabla N.° 1 con los años 00, 04, …, 20 y su total."""
    d, c = crece
    pro, ev = pa.proyectar(d, c, proyecto='P', anio_base=2025, anio_corto=4, anio_fin=20)
    assert all('p_base_kw' in f for f in pro['filas'])
    sistemas = pa.formato_01_de_cabecera(d.objetivos, sistema_de={'F0': 'S1'}, empresa='E')
    medido = next(a for a in sistemas[0].anios if a.anio == ev['anio_ultimo_dato'])
    assert medido.completo and ev['anio_ultimo_dato'] == 2025
    [s1] = pa.proyeccion_por_sistema(pro, sistemas, sistema_de={'F0': 'S1'}, anio_00=2025, anio_medido=2025, anio_fin=20)
    assert sorted(s1['anios']) == list(range(21)) and not s1['avisos']
    assert s1['anios'][0] == {'anio_calendario': 2025, 'mw': round(medido.mw, 4), 'origen': 'medido',
                              'mwh': round(medido.mwh_medidos, 1), 'factor_carga': s1['factor_carga']}
    assert s1['factor_carga'] == pytest.approx(medido.mwh_medidos / (8760 * medido.mw), abs=1e-4)
    suma = {k: sum(f['p_kw'] for f in pro['filas'] + pro.get('filas_corto_plazo', []) if f['anio'] == k) for k in (4, 20)}
    base = sum(f['p_base_kw'] for f in pro['filas'] + pro.get('filas_corto_plazo', []) if f['anio'] == 1)
    assert s1['anios'][4]['mw'] == pytest.approx(medido.mw * suma[4] / base, rel=1e-3)
    assert s1['anios'][20]['mwh'] == pytest.approx(s1['anios'][20]['mw'] * 8760 * s1['factor_carga'], rel=1e-3)
    tabla = pa.tabla_n1([s1])
    assert len(tabla['columnas']) == 15 and tabla['columnas'][3] == 'Energía (MW.h) Año 00'
    assert tabla['filas'][0][3:9] == [s1['anios'][k]['mwh'] for k in (0, 4, 8, 12, 16, 20)]
    assert tabla['filas'][-1][0] == 'Total' and tabla['filas'][-1][9:] == tabla['filas'][0][9:]
    assert 'media tensión' in tabla['nota']
    [sin] = pa.proyeccion_por_sistema(pro, sistemas, sistema_de={'F0': 'S1'}, anio_00=2030, anio_medido=2030)
    assert not sin['anios'] and 'sin año 2030 completo' in sin['avisos'][0], 'sin año medido no se encadena: se dice'


# ------------------------------------------------------------------ RF-31 y RF-36: antes de calibrar
@pytest.fixture
def espacio(tmp_path, monkeypatch, crece):
    """Un espacio de la web con la medición de 2026 y la proyección en un proceso de mentira que la emite de verdad."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    d, _c = crece
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    libro = tmp_path / 'libros' / 'cabecera_2026.xlsx'
    libro.parent.mkdir()
    libro.write_bytes(b'cabecera')
    perfil = {'planificacion': {'anios_horizonte': [4, 8], 'crecimiento_demanda_anual': .0346}, 'empresa': 'E'}
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    monkeypatch.setattr(services, '_fuentes_de_demanda', lambda _ws, _f, _e=None: Fuentes(cabecera=libro, equivalencia=libro))
    monkeypatch.setattr(services, 'exogenas_del_espacio', lambda _ws, _ctx: {'carpeta': None, 'anual': None, 'region': None})
    llamadas: list[dict] = []

    def proceso(_ctx, _avisos, _que, fn, _fuentes, **k):
        assert fn is pa.pronosticar_estudio
        llamadas.append(k)
        ds = Dataset(d.objetivos, [], [], {}, huella='c' * 64)
        return fn(None, dataset=ds, paso_meses=6, ciclo={'usado': False},
                  **{x: k[x] for x in ('carpeta', 'proyecto', 'anio_base', 'anio_corto', 'anio_fin')})

    monkeypatch.setattr(services, '_en_proceso_con_reintento', proceso)
    registro: list[str] = []
    ctx = type('Ctx', (), {'log': lambda self, m: registro.append(m)})()
    with TestClient(create_app(tmp_path / 'web')) as cliente:
        wid = cliente.post('/api/workspaces', json={'name': 'p'}).json()['id']
        ws = cliente.app.state.store.get(wid)
        ws.anios_casos['P'] = 2026
        yield services, ws, ctx, llamadas, registro, libro, cliente


def test_la_medicion_de_una_recalibracion_no_encola_la_proyeccion(espacio, monkeypatch):
    """031:RF-48 — Pisco (2026-12-18): al releer la medición para recalibrar se encolaba la proyección anual; sin pedirlo
    (``proyectar=false``) no, y al cargar la medición para un estudio sigue igual (031:RF-31)."""
    import time

    from tools import sistema_web

    services, ws, _ctx, _llamadas, _registro, _libro, cliente = espacio
    pedidas: list[int] = []
    monkeypatch.setattr(services, 'proyecciones_pendientes', lambda *a, **k: pedidas.append(1) or [])
    monkeypatch.setattr(services, 'demanda_cabecera_indexar', lambda *a, **k: {})
    monkeypatch.setattr(services, 'demanda_clientes_indexar', lambda *a, **k: {})

    def lanzar(que, params):
        r = cliente.post(f'/api/workspaces/{ws.id}/demanda/{que}/indexar', params=params)
        assert r.status_code == 202, r.text
        for _ in range(200):
            if cliente.get(f"/api/jobs/{r.json()['id']}").json()['status'] not in ('queued', 'running'):
                return
            time.sleep(0.05)
        raise AssertionError('el trabajo no acaba')

    monkeypatch.setattr(sistema_web, 'RECALIBRACION', True)
    for que in ('cabecera', 'clientes'):
        lanzar(que, sistema_web._sin_proyectar())
    assert pedidas == []
    monkeypatch.setattr(sistema_web, 'RECALIBRACION', False)
    assert sistema_web._sin_proyectar() == {}
    lanzar('cabecera', {})
    assert pedidas == [1]


def test_la_medicion_cargada_deja_la_proyeccion_antes_de_calibrar(espacio):
    """031:RF-31, 031:RF-14 — al cargar la medición, la proyección de cada proyecto del espacio queda hecha antes de la
    primera calibración; con la misma medición no se repite; una medición nueva la renueva una vez; nada de la calibración
    ni del «Caso base» cambia."""
    services, ws, ctx, llamadas, registro, libro, _cliente = espacio
    ws.calibraciones['P'] = {'F0': {'cuadrado': True, 'anio': 2026, 'sed': {'S1': 10.0}}}
    antes = json.dumps(ws.calibraciones, sort_keys=True)
    pendientes = services.proyecciones_pendientes(ws, ctx)
    assert pendientes == [{'project': 'P', 'feeders': ['F0']}]
    hechos = services.proyectar_lo_pendiente(ws, ctx, pendientes)
    assert len(llamadas) == 1 and (llamadas[0]['anio_base'], llamadas[0]['anio_corto'], llamadas[0]['anio_fin']) == (2026, 4, 8)
    assert hechos[0]['anios'] == {'anio_base': 2026, 'anio_corto': 4, 'anio_fin': 8}
    assert services.proyecciones_pendientes(ws, ctx) == [], 'misma medición: no se repite'
    assert any('no se repite' in m for m in registro)
    assert services.asegurar_proyeccion_anual(ws, ctx, 'P', ['F0']) is None and len(llamadas) == 1
    libro.write_bytes(b'cabecera con un mes mas')
    services.proyectar_lo_pendiente(ws, ctx, services.proyecciones_pendientes(ws, ctx))
    services.proyectar_lo_pendiente(ws, ctx, services.proyecciones_pendientes(ws, ctx))
    assert len(llamadas) == 2, 'una medición nueva la renueva una sola vez'
    # Un alimentador nuevo del proyecto también la renueva, con todos: la de dos no borra la del tercero.
    assert services.proyeccion_pendiente(ws, ctx, 'P', ['F7']) == {'project': 'P', 'feeders': ['F0', 'F7']}
    assert json.dumps(ws.calibraciones, sort_keys=True) == antes
    carpeta = services._carpeta_de_proyeccion(ws, 'P')
    assert (carpeta / 'proyeccion.json').is_file() and (carpeta / 'medicion.json').is_file()


def test_una_calibracion_sin_proyeccion_la_hace_primero_y_espera(espacio, monkeypatch, tmp_path):
    """031:RF-31 — simular o aplicar el ajuste sin proyección de esta medición la hace primero, y el guion de DIgSILENT
    arranca después; la recalibración del sistema y los transformadores nuevos también la piden antes."""
    services, ws, ctx, llamadas, _registro, _libro, _cliente = espacio
    plan = tmp_path / 'plan.json'
    plan.write_text('{}', encoding='utf-8')
    ws.cargas_planes['T'] = {'kind': 'ajuste_cabecera', 'path': str(plan), 'project': 'P', 'feeders': ['F0']}
    orden: list[tuple[str, int]] = []
    monkeypatch.setattr(services, '_require_pf', lambda: None)
    monkeypatch.setattr(services, '_escanear_sin_bloquear', lambda *a, **k: orden.append(('escaneo', len(llamadas))))

    def guion(*_a, **_k):
        orden.append(('guion', len(llamadas)))
        raise RuntimeError('parar')

    monkeypatch.setattr(services, '_correr_guion_ajuste', guion)
    with pytest.raises(RuntimeError, match='parar'):
        services.ajuste_ejecutar(ws, ctx, 'T', simular=True)
    assert orden == [('escaneo', 1), ('guion', 1)], 'la proyección antes del escaneo y del guion'
    with pytest.raises(RuntimeError, match='parar'):
        services.ajuste_ejecutar(ws, ctx, 'T', simular=False)
    assert len(llamadas) == 1, 'la segunda calibración con la misma medición no la repite'
    for fn, despues in ((services.recalibrar_sistema, 'ctx.run_process('), (services.ajuste_transformadores_varios, 'for feeder, cambios')):
        fuente = inspect.getsource(fn)
        assert -1 < fuente.index('asegurar_proyeccion_anual(') < fuente.index(despues)


def test_sin_libros_o_sin_anio_se_dice_y_no_se_para(espacio, monkeypatch):
    """031:RF-31 — sin libros o sin año de la medición no se proyecta ni se para la calibración: el año 00 sigue con lo
    medido y los siguientes con la tasa, y se dice."""
    services, ws, ctx, llamadas, registro, _libro, _cliente = espacio
    monkeypatch.setattr(services, '_fuentes_de_demanda', lambda _ws, _f, _e=None: None)
    assert services.asegurar_proyeccion_anual(ws, ctx, 'P', ['F0']) is None
    assert 'sin los libros' in registro[-1] and 'año 00 sigue con lo medido' in registro[-1]
    ws.anios_casos.pop('P')
    assert services.proyeccion_pendiente(ws, ctx, 'P', ['F0']) is None
    assert 'año de la medición' in registro[-1] and not llamadas
    # Un espacio a medio crear (sin calibraciones ni carpeta de planes) tampoco para la calibración.
    assert services.asegurar_proyeccion_anual(None, ctx, 'P', ['F0']) is None
    assert 'no permite proyectar' in registro[-1] and 'año 00 se calibra con lo medido' in registro[-1]


def test_con_proyecto_proyecta_primero_si_falta(espacio, monkeypatch):
    """031:RF-36 — «Con proyecto» sin proyección de la medición vigente la hace antes de medir; con ella, no la repite."""
    services, ws, ctx, llamadas, _registro, _libro, _cliente = espacio
    assert services.asegurar_proyeccion_anual(ws, ctx, 'P', ['F0'])['anios']['anio_base'] == 2026
    assert len(llamadas) == 1
    assert services.asegurar_proyeccion_anual(ws, ctx, 'P', ['F0']) is None and len(llamadas) == 1
    orden: list[str] = []
    monkeypatch.setattr(services, 'asegurar_proyeccion_anual', lambda *_a: orden.append('proyeccion'))
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda *_a: orden.append('escalera') or (_ for _ in ()).throw(RuntimeError('parar')))
    with pytest.raises(RuntimeError, match='parar'):
        services.con_proyecto_optimizar(ws, ctx, 'P', ['F0'])
    assert orden == ['proyeccion', 'escalera']


def test_la_carga_de_la_medicion_encola_la_proyeccion():
    """031:RF-31 — indexar los libros y calcular las máximas encolan la proyección en su carril, no en DIgSILENT; la
    calibración ya no la encola después."""
    from convertersmartgrid.presentacion.web import jobs

    app = (RAIZ / 'src/convertersmartgrid/presentacion/web/app.py').read_text(encoding='utf-8')
    assert '_proyeccion_tras_la_medicion(ws, ctx, services.demanda_cabecera_indexar(ws, ctx),' in app
    assert '_proyeccion_tras_la_medicion(ws, ctx, services.demanda_clientes_indexar(ws, ctx),' in app
    assert '_proyeccion_tras_la_medicion(ws, ctx, {**services.demanda_cabecera(ws, ctx, pares' in app
    assert '_proyeccion_tras_calibrar' not in app and 'proyeccion_tras_calibrar' not in fuente_servicios_web()
    assert jobs.carril_de('proyeccion_anual') == 'gemelo' and 'proyeccion_anual' not in jobs.USAN_DIGSILENT
    fuente = fuente_servicios_web()
    assert fuente.count('_proyectar_el_proyecto(ws, ctx, project, feeders, perfil, avisos') == 2, 'una sola función para el PIDE y la calibración'


def test_las_tasas_manuales_por_la_web(espacio):
    """031:RF-40, 031:RF-42 — la web lee y guarda las tasas; fuera de rango da 422 y dice por qué; ``null`` borra; cada
    alimentador dice su origen y si su histórico es sólido."""
    services, ws, _ctx, _llamadas, _registro, _libro, cliente = espacio
    ws.calibraciones['P'] = {'F0': {'cuadrado': True}}
    vacio = cliente.get('/api/demanda/tasas', params={'space': ws.id, 'project': 'P'})
    assert vacio.status_code == 200, vacio.text
    assert vacio.json()['alimentadores']['F0']['historico_solido'] is False and vacio.json()['tasas']['alimentadores'] == {}
    puesto = cliente.put('/api/demanda/tasas', json={'space': ws.id, 'project': 'P', 'alimentadores': {'F0': .035},
                                                    'clientes': {'C0': .01}, 'autor': 'operador'})
    assert puesto.status_code == 200, puesto.text
    cuerpo = puesto.json()
    assert cuerpo['alimentadores']['F0'] == {**cuerpo['alimentadores']['F0'], 'origen': 'manual', 'tasa_manual': .035}
    assert cuerpo['tasas']['clientes'] == {'C0': .01} and cuerpo['tasas']['autor'] == 'operador' and cuerpo['tasas']['fecha']
    malo = cliente.put('/api/demanda/tasas', json={'space': ws.id, 'project': 'P', 'alimentadores': {'F0': 3.5}})
    assert malo.status_code == 422 and 'fuera de' in malo.json()['detail']
    borrado = cliente.put('/api/demanda/tasas', json={'space': ws.id, 'project': 'P', 'alimentadores': {'F0': None}})
    assert borrado.json()['tasas']['alimentadores'] == {} and borrado.json()['alimentadores']['F0']['origen'] == 'perfil'
    assert not ws.cargas_planes, 'guardar tasas no prepara ni lanza ninguna calibración'


def test_sin_tasa_en_el_perfil_la_web_muestra_las_tasas_y_la_proyeccion_vacia(espacio, monkeypatch):
    """086:RF-185 — con un perfil sin «planificacion.crecimiento_demanda_anual», leer las tasas no da 400: es donde se
    escribe la tasa a mano, y cada alimentador sin pronóstico lo dice; la proyección de un proyecto sin calibrar dice
    que falta calibrar (200), y la de uno calibrado sigue exigiendo la tasa con la clave que falta."""
    services, ws, _ctx, _llamadas, _registro, _libro, cliente = espacio
    sin_tasa = {'planificacion': {'anios_horizonte': [4, 8]}, 'empresa': 'E'}
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: sin_tasa)
    ws.calibraciones['P'] = {'F0': {'cuadrado': True}}
    tasas = cliente.get('/api/demanda/tasas', params={'space': ws.id, 'project': 'P'})
    assert tasas.status_code == 200, tasas.text
    assert tasas.json()['tasa_perfil'] is None
    f0 = tasas.json()['alimentadores']['F0']
    assert f0['historico_solido'] is False and 'escriba su tasa a mano' in f0['aviso'] and '0.00 %' not in f0['aviso']
    sin_calibrar = cliente.get('/api/demanda/proyeccion', params={'space': ws.id, 'project': 'NADA'})
    assert sin_calibrar.status_code == 200, sin_calibrar.text
    assert sin_calibrar.json()['alimentadores'] == {} and 'calíbrelo' in sin_calibrar.json()['aviso']


@pytest.fixture(autouse=True)
def _sin_cambios_a_mano(monkeypatch):
    """118:RF-74 — estas pruebas son de la escalera: el operador no puso nada a mano en «Con proyecto»."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'verificar_lo_puesto_a_mano', lambda *a, **k: {})
