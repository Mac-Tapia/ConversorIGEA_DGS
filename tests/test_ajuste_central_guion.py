"""Spec 021, RF-35 a RF-45: el ajuste de un alimentador con central en ``fake_pf``.

DIgSILENT no se ejecuta en la suite (P11). El doble calcula el flujo de cada línea del
alimentador en cadena (B0…B6, con una SED en cada barra) y la inyección de la central;
lo que DIgSILENT hace de verdad con un ``ElmGenstat`` lo dio la sonda del 2026-10-17 en
una copia de NA293 + NA295 (inyecta lo escrito; su etapa sigue grabando aunque se
desactive y active la variación).
"""
from __future__ import annotations

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_central_guion',
                              tools_en_path=True)


def _app():
    return fake_pf.proyecto(alimentadores=('F1', 'F2'), cargas_por_alim=6, bt=True, flujo=True,
                            escenario=True, kva=lambda f, i: 100.0 * i)


def _plan(nodo='F1_B3', arriba=150.0, abajo=900.0, generacion=600.0, clientes=()):
    maxima = {'alimentador': 'F1', 'fecha': '2026-08-20 16:45:00',
              'demanda_kw': arriba + abajo, 'arriba_kw': arriba, 'arriba_kvar': 30.0,
              'abajo_kw': abajo, 'abajo_kvar': 180.0, 'generacion_kw': generacion,
              'generacion_kvar': -40.0, 'cabecera_kw': arriba + abajo - generacion,
              'cabecera_kvar': 200.0, 'error': None}
    return {'project': 'P', 'feeder': 'F1', 'stamp': '20261017_120000',
            'objetivo': {'kw': arriba + abajo - generacion, 'kvar': 200.0, 'medidor': 'M1',
                         'alimentador': 'F1', 'fecha': '2026-08-20 16:45:00'},
            'central': {'nodo': nodo, 'maxima': maxima},
            'clientes': list(clientes), 'kva_entrada': {}, 'tolerancia': 0.01,
            'project_binding': {'native_reread': {
                'status': 'VERIFICADO_PERSISTENCIA',
                'capacitor_reread': {'status': 'VERIFICADO_PERSISTENCIA', 'expected': 3}}},
            'native_action_context': contexto_nativo('P', ['F1'], 'ajuste'),
            'caso_base_sin_verificar': {}}


def _gens(app):
    """Los generadores que creó el guion, estén o no activos en el caso de ahora."""
    return [o for o in app.creados if o._clase == 'ElmGenstat']


def _visibles_en(app, caso):
    """Los generadores que calcula ``caso`` (sus variaciones activas)."""
    c = next(x for x in app.carpetas['study'].GetContents('*.IntCase') if x.loc_name == caso)
    c.Activate()
    return [o.loc_name for o in app.GetCalcRelevantObjects('*.ElmGenstat')]


def test_crea_la_central_en_su_barra_con_la_p_y_q_medidas(guion):
    """021:RF-35, 021:RF-37 — un generador estático en la barra declarada, con la P y Q de la
    generación del registro objetivo, en su propia variación; el «Caso base» no se toca."""
    app = _app()
    informe, rc = guion.ejecutar(app, _plan())
    assert rc == 0, informe
    [gen] = _gens(app)
    assert gen.loc_name == 'Central_F1' and gen.bus1.cterm.loc_name == 'F1_B3'
    assert (gen.pgini, gen.qgini) == (pytest.approx(0.6), pytest.approx(-0.04))
    c = informe['central']
    assert c['creado'] and c['barra'] == 'F1_B3' and c['variacion'].startswith('Central_F1')
    variacion = next(v for v in app.carpetas['scheme'].GetContents('*.IntScheme', 1)
                     if v.loc_name == c['variacion'])
    etapa = variacion.GetContents('*.IntSstage')[0]
    creados = {o.loc_name for o in etapa._creados}
    assert creados == {'Central_F1', 'Cub_Central_F1'}, 'en su variación solo la central'
    assert _visibles_en(app, 'Sin proyecto') == ['Central_F1']
    assert _visibles_en(app, 'Caso base') == [], 'el «Caso base» no tiene la central (RF-37)'


def test_cada_zona_cuadra_con_su_factor(guion):
    """021:RF-39, 021:RF-40, 021:RF-41, 021:RF-43, 021:RF-44 — las cargas de B1 y B2 son de aguas arriba y
    las de B3 a B6 de aguas abajo; cada zona cuadra con su factor de escala y el informe
    dice los factores, la cabecera calculada y la medida."""
    app = _app()
    informe, rc = guion.ejecutar(app, _plan())
    assert rc == 0 and informe['cuadrado'], informe
    assert (informe['central']['cargas_aguas_arriba'],
            informe['central']['cargas_aguas_abajo']) == (2, 4)
    z = informe['zonas']
    assert abs(z['arriba_kw'] - 150.0) <= 0.01 * 150.0
    assert abs(z['abajo_kw'] - 900.0) <= 0.01 * 900.0
    assert z['factor_arriba'] != pytest.approx(z['factor_abajo'])
    assert z['cabecera_medida_kw'] == 450.0 and z['cabecera_calculada_kw'] is not None
    assert any('Cabecera calculada' in a for a in informe['avisos'])
    s1 = next(o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == 'F1_S1')
    s4 = next(o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == 'F1_S4')
    assert s1.scale0 == pytest.approx(z['factor_arriba'])
    assert s4.scale0 == pytest.approx(z['factor_abajo'])


def test_las_fijas_conservan_su_p_y_q_en_su_zona(guion):
    """021:RF-42 — un cliente importante de aguas arriba lleva su P y Q con factor 1."""
    app = _app()
    cliente = {'codigo': '9', 'sed': 'F1_S2', 'pot': 40.0, 'ea': 1.0, 'eri': 0.2}
    informe, rc = guion.ejecutar(app, _plan(clientes=[cliente]))
    assert rc == 0, informe
    s2 = next(x for x in informe['sed'] if x['sed'] == 'F1_S2')
    assert s2['origen'] == 'cliente' and s2['despues']['kw'] == pytest.approx(40.0)


def test_la_segunda_calibracion_reutiliza_la_central(guion):
    """021:RF-36 — si la central ya está, solo se le escribe la P y Q; no se crea otra."""
    app = _app()
    guion.ejecutar(app, _plan())
    informe, rc = guion.ejecutar(app, _plan(generacion=500.0))
    assert rc == 0, informe
    assert len(_gens(app)) == 1 and not informe['central']['creado']
    assert _gens(app)[0].pgini == pytest.approx(0.5)


def test_un_nodo_fuera_del_alimentador_se_rechaza(guion):
    """021:RF-38 — el plan se rechaza nombrando el nodo y el alimentador."""
    app = _app()
    informe, rc = guion.ejecutar(app, _plan(nodo='NO_EXISTE'))
    assert rc == 2 and 'NO_EXISTE' in informe['error'] and 'F1' in informe['error']
    assert _gens(app) == []


def test_simular_no_crea_la_central(guion):
    """021:RF-35 — al simular se dice el reparto por zonas sin tocar DIgSILENT."""
    app = _app()
    informe, rc = guion.ejecutar(app, _plan(), simular=True)
    assert rc == 0, informe
    assert set(informe['zonas']) == {'arriba', 'abajo'} and _gens(app) == []


def test_sin_central_el_plan_de_siempre(guion):
    """021:RF-46 — un plan sin ``central`` no crea generador ni calibra por zonas."""
    app = _app()
    plan = _plan()
    plan.pop('central')
    plan['objetivo']['kw'] = 300.0
    informe, _rc = guion.ejecutar(app, plan)
    assert _gens(app) == [] and 'zonas' not in informe


def test_la_central_fuera_del_camino_mas_largo_avisa_y_calibra(guion, monkeypatch):
    """021:RF-38 — la barra de la central en el alimentador pero fuera del camino más largo
    (NA295 del TXT, 2026-10-18: la central 1720 en otra rama): se avisa y se calibra igual
    por zonas."""
    import convertersmartgrid.dominio.troncal as tr

    original = tr.troncal
    monkeypatch.setattr(tr, 'troncal', lambda red, cab: tr.Troncal(original(red, cab).tramos[:1], 1.0))
    app = _app()
    informe, rc = guion.ejecutar(app, _plan())
    assert rc == 0, informe
    assert any('camino más largo' in a and 'se calibra por zonas' in a for a in informe['avisos'])
    assert informe['zonas']['arriba_kw'] and informe['zonas']['abajo_kw']


def test_la_etapa_de_la_central_queda_solo_con_la_central(guion):
    """021:RF-37 — lo que la etapa de la central haya grabado que no sea su generador y su
    cubículo se quita (sistema Nasca, 2026-10-18: 167 cargas en «Central_NA295» pisaban la
    marca fija de NA293)."""
    from types import SimpleNamespace

    borrados = []

    class O(SimpleNamespace):
        def GetClassName(self):
            return self.clase

        def Delete(self):
            borrados.append(self.loc_name)
            return 0 if 'desactivada' in borrados and 'activada' not in borrados else 1

        def GetContents(self, _patron, _rec=0):
            return self.hijos

        def Deactivate(self):
            borrados.append('desactivada')

        def Activate(self):
            borrados.append('activada')

    etapa = O(clase='IntSstage', loc_name='Etapa_central', hijos=[
        O(clase='ElmGenstat', loc_name='Central_NA295'), O(clase='StaCubic', loc_name='Cub_Central_NA295'),
        O(clase='ElmLod', loc_name='SE50320'), O(clase='ElmLod', loc_name='SE50033')])
    variacion = O(clase='IntScheme', loc_name='Central_NA295', hijos=[etapa])
    assert guion._limpiar_etapa_de_la_central(variacion, 'Central_NA295') == 2
    assert borrados == ['desactivada', 'SE50320', 'SE50033', 'activada'], (
        'DIgSILENT solo borra lo de la etapa con la variación desactivada')


def test_la_marca_fija_se_restaura_con_las_centrales_apagadas(guion):
    """015:RF-37, 021:RF-37 — la restauración de las cargas (y toda marca fija o escalable)
    se escribe con las variaciones de central apagadas, y se vuelven a encender."""
    from types import SimpleNamespace

    activas, registro = [], []

    class V(SimpleNamespace):
        def Deactivate(self):
            activas.remove(self)
            registro.append(('off', self.loc_name))

        def Activate(self):
            activas.append(self)
            registro.append(('on', self.loc_name))

    central, obra = V(loc_name='Central_NA295'), V(loc_name='Obra_X')
    activas += [central, obra]
    app = SimpleNamespace(GetActiveNetworkVariations=lambda: list(activas))
    with guion._centrales_apagadas(app):
        assert activas == [obra], 'solo las de central se apagan'
    assert set(v.loc_name for v in activas) == {'Central_NA295', 'Obra_X'}
    assert registro == [('off', 'Central_NA295'), ('on', 'Central_NA295')]


def test_015_rf72_con_central_los_bancos_existentes_tambien_a_su_maxima(guion):
    """015:RF-72 (amplía 015:RF-66) — un alimentador con central en su tramo calibra por zonas; sus bancos existentes
    también trabajan a su máxima capacidad (todos los escalones y en servicio) y el informe lo dice. Antes solo se ponía
    sin central, y un alimentador con central calibraba con los bancos como estuvieran."""
    from test_ajuste_cabecera_guion import _banco

    app = _app()
    banco = _banco(app, 'F1', 'Banco F1', 100.0)
    banco.ncapx, banco.ncapa, banco.outserv = 3, 1, 1
    informe, rc = guion.ejecutar(app, _plan())
    assert rc == 0, informe
    assert (banco.ncapa, banco.outserv) == (3, 0)
    (cambio,) = informe['bancos_puestos_a_maxima']
    assert cambio['banco'] == 'Banco F1' and cambio['despues'] == {'escalones': 3, 'en_servicio': True}
    assert any('máxima capacidad' in a and 'Banco F1' in a for a in informe['avisos'])


def test_015_rf72_en_el_proyecto_el_alimentador_con_central_pone_sus_bancos_a_su_maxima():
    """015:RF-72 — en la calibración del proyecto (por SET o por sistema) los bancos de cada alimentador van a su máxima
    también si tiene central: la llamada ya no depende de que no la tenga."""
    import ast
    from pathlib import Path

    fuente = (Path(__file__).resolve().parents[1] / 'tools' / 'ajuste_cabecera_pf.py').read_text(encoding='utf-8')
    arbol = ast.parse(fuente)
    proyecto = next(n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef) and n.name == '_ejecutar_proyecto')
    llamadas = [n for n in ast.walk(proyecto) if isinstance(n, ast.Call)
                and getattr(n.func, 'id', None) == 'bancos_a_su_maxima_capacidad']
    assert llamadas, 'el proyecto no pone los bancos a su máxima'
    padres = {h: p for p in ast.walk(proyecto) for h in ast.iter_child_nodes(p)}
    for llamada in llamadas:
        n = llamada
        while n in padres:
            n = padres[n]
            assert not (isinstance(n, ast.If) and "p['central']" in ast.unparse(n.test)), ast.unparse(n.test)


def _central_tras_transformador(app):
    """La central de NA205 como la puso el usuario (2026-12-02): su generador en una barra de otra tensión, unida a la
    red del alimentador por su transformador, y controlando la tensión."""
    alta = next(b for b in app.GetCalcRelevantObjects('*.ElmTerm') if b.loc_name == 'F1_B3')
    red = alta.GetParent()
    baja = red.CreateObject('ElmTerm', 'CT_B')
    baja.uknom = 0.69
    tr = red.CreateObject('ElmTr2', 'TR_CT')
    tr.outserv = 0
    for barra, lado in ((alta, 'bushv'), (baja, 'buslv')):
        cub = barra.CreateObject('StaCubic', f'c_{lado}_TR_CT')
        cub.obj_id = tr
        setattr(tr, lado, cub)
    gen = red.CreateObject('ElmSym', 'CT_X')
    cub = baja.CreateObject('StaCubic', 'c_CT_X')
    cub.obj_id = gen
    gen.bus1, gen.outserv, gen.av_mode, gen.pgini, gen.qgini = cub, 0, 'constv', 9.9, 7.4
    return alta, baja, gen


def test_021_rf87_la_central_tras_su_transformador_entra_por_su_barra_de_media(guion):
    """021:RF-87 — NA205 (Nasca, 2026-12-02): la barra de la central (10 kV) solo la une a la red de 22,9 kV su
    transformador; la calibración decía «no está en el alimentador o no tiene camino cerrado desde su cabecera». Las
    zonas se cuentan desde la barra de media del transformador."""
    assert hasattr(guion, 'barra_en_la_red'), 'falta 021:RF-87'
    app = _app()
    alta, baja, _gen = _central_tras_transformador(app)
    assert guion.barra_en_la_red(baja, 10.0) is alta
    assert guion.barra_en_la_red(alta, 10.0) is alta


def test_021_rf88_el_generador_del_operador_inyecta_lo_medido_con_la_q_fija(guion):
    """021:RF-88 — el del operador controlaba la tensión: ignoraba la Q escrita (−0,6 Mvar medidos) y pedía 7,4 Mvar, y
    el flujo de Nasca no convergía. En la calibración pasa a P y Q fijas con lo medido, y se dice."""
    app = _app()
    _alta, baja, gen = _central_tras_transformador(app)
    r = guion.central_en_sin_proyecto(app, baja, 'F1', 9655.1, -618.5)
    assert r['del_operador'] and r['generador'] == 'CT_X'
    assert gen.av_mode == 'constq', 'falta 021:RF-88'
    assert (gen.pgini, gen.qgini) == (pytest.approx(9.6551), pytest.approx(-0.6185))
    assert r.get('modo_anterior') == 'constv' and 'P y Q fijas' in r['aviso']


def test_021_rf89_central_tras_su_transformador_las_zonas_se_miden_en_la_barra_de_la_red(guion):
    """021:RF-89: NA205 (Nasca, 2026-12-03): la central en CT_B10KV con su transformador a 22,9 kV; «aguas abajo» es lo
    que sale de la barra de 22,9 kV por las demás líneas, no lo que genera la central."""
    from types import SimpleNamespace as N

    class Barra(N):
        def GetContents(self, _patron):
            return self.cubs

    class Rama(N):
        def GetClassName(self):
            return self.clase

        def GetAttribute(self, a):
            return self.res[a]

    ct, b22 = Barra(loc_name='CT_B10KV', cubs=[]), Barra(loc_name='B22', cubs=[])
    tr = Rama(loc_name='TRAFO', clase='ElmTr2', bushv=N(cterm=b22), buslv=N(cterm=ct),
              res={'m:Psum:bushv': -9.655, 'm:Qsum:bushv': 0.6})
    ct.cubs = [N(obj_id=tr)]
    tr.buslv, tr.bushv = N(cterm=ct, obj_id=tr), N(cterm=b22, obj_id=tr)
    lmt = Rama(loc_name='LMT_CT', clase='ElmLne', res={'m:Psum:bus1': 0.5, 'm:Qsum:bus1': 0.1})
    abajo = Rama(loc_name='L2', clase='ElmLne', res={'m:Psum:bus1': 9.1, 'm:Qsum:bus1': 2.0})
    c1, c2, c3 = N(obj_id=tr), N(obj_id=lmt), N(obj_id=abajo)
    lmt.bus1, abajo.bus1 = c2, c3
    tr.bushv = c1
    c1.cterm = b22
    b22.cubs = [c1, c2, c3]
    guion._misma_pf = lambda a, b: a is b
    guion._num = lambda r, a: r.res.get(a)
    assert guion.barra_de_las_zonas(ct, 'LMT_CT') is b22
    m = guion.leer_zonas(N(converge=True, kw=550.0, kvar=100.0, motivo=''), ct, 'LMT_CT')
    assert m.abajo_kw == pytest.approx(9100.0) and m.arriba_kw == pytest.approx(1050.0)
