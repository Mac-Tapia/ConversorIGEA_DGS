"""Spec 016, T10: las cargas nuevas se conectan en el punto más cercano de la troncal."""

from __future__ import annotations

import pytest

from apoyo import cargar_herramienta
from test_cargas_pf_guion import _nueva, _plan
from test_cargas_pf_guion_007 import _app, _barra

LAT, LON0 = -14.0, -75.7                     # F1 en el doble: barras F1_Bi en LON0 + 0,001·i


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_guion_016', tools_en_path=True)


def _lineas(app, f='F1'):
    elm = next(a for a in app.proyecto.GetContents('*.ElmFeeder', 1) if a.loc_name == f)
    return {ln.loc_name: ln for ln in elm.GetObjs('ElmLne')}


def _centro_de_l2(dlat=0.0005):
    """Frente al centro de F1_L2 (de F1_B1 a F1_B2), a unos 55 m."""
    return {'lat': LAT + dlat, 'lon': LON0 + 0.0015}


def _ver(app, variacion):
    """Activa la variación de la carga para mirar lo que creó."""
    v = next(v for v in app.carpetas['scheme'].GetContents('*.IntScheme') if v.loc_name == variacion)
    v.Activate()
    return v


def test_la_carga_parte_el_tramo_de_la_troncal_en_su_variacion(guion):
    """016:RF-45, 016:RF-46 — una carga frente al centro de un tramo de la troncal lo parte
    con una barra nueva, dentro de su variación, y se engancha allí con su línea; sin la
    variación el tramo vuelve a estar entero."""
    app = _app(alimentadores=('F1',))
    plan = _plan(['F1'], nuevas=[_nueva('N1', alimentador='F1', **_centro_de_l2())])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0 and not informe['no_creadas'], informe
    (creada,) = informe['feeders'][0]['creadas']
    assert creada['tramo_partido'] == {'tramo': 'F1_L2', 'fraccion': pytest.approx(0.5, abs=1e-3)}
    assert creada['barra'] == 'NODE_T_N1' and creada['criterio'] == 'punto de la troncal más cercano'
    assert creada['distancia_m'] == pytest.approx(55.3, abs=0.5)
    assert creada['tipo_linea'] == 'AAAC_F1' and creada['origen_tipo_linea'] == 'del tramo que se parte'
    v = _ver(app, creada['variacion'])
    lineas = _lineas(app)
    assert lineas['F1_L2'].dline == pytest.approx(0.5) and 'F1_L2(1)' in lineas
    assert (_barra(app, 'NODE_T_N1').GPSlat, _barra(app, 'NODE_T_N1').GPSlon) == pytest.approx(
        (LAT, LON0 + 0.0015))
    v.Deactivate()
    assert _lineas(app)['F1_L2'].dline == pytest.approx(1.0) and 'F1_L2(1)' not in _lineas(app)


@pytest.mark.parametrize('minima, parte', [(None, True), (2.0, True), (5.0, False)])
def test_distancia_minima_a_una_barra(guion, minima, parte):
    """016:RF-20, 016:RF-67, 016:RF-73 — a unos 3,3 m de F1_B1 sobre la troncal: con distancia
    mínima de 5 m se engancha en la barra; con 2 m o sin ella, parte el tramo."""
    app = _app(alimentadores=('F1',))
    fila = _nueva('N1', alimentador='F1', lat=LAT + 0.0003, lon=LON0 + 0.001 + 0.00003)
    plan = {**_plan(['F1'], nuevas=[fila]), 'minima_m': minima}
    informe, rc = guion.ejecutar(app, plan, simular=True)
    assert rc == 0, informe
    (r,) = informe['feeders'][0]['crearian']
    assert r['parte'] is parte
    assert (r['tramo'] == 'F1_L2') if parte else (r['barra'] == 'F1_B1' and r['tramo'] is None)


def test_en_la_derivacion_mas_cercana_a_sus_coordenadas(guion):
    """016:RF-78 — la carga se conecta en el tramo de media más cercano a sus coordenadas,
    también en una derivación, no solo en la troncal (cambia RF-45)."""
    app = _app(alimentadores=('F1',))
    b1 = _barra(app, 'F1_B1')
    red = b1.GetParent()
    bd = red.CreateObject('ElmTerm', 'F1_BD')
    bd.uknom, bd.GPSlat, bd.GPSlon = 10.0, LAT + 0.004, LON0 + 0.0015
    ld = red.CreateObject('ElmLne', 'F1_LD')
    ld.typ_id, ld.nlnum, ld.outserv, ld.dline = _lineas(app)['F1_L1'].typ_id, 1, 0, 0.5
    ld.GPScoords = [[b1.GPSlat, b1.GPSlon], [bd.GPSlat, bd.GPSlon]]
    for lado, b in ((0, b1), (1, bd)):
        cub = b.CreateObject('StaCubic', f'c{lado}_F1_LD')
        cub.obj_id, cub.obj_bus = ld, lado
    elm = next(a for a in app.proyecto.GetContents('*.ElmFeeder', 1) if a.loc_name == 'F1')
    elm._objs.extend([bd, ld])
    app.creados.clear()
    fila = _nueva('N1', alimentador='F1', lat=LAT + 0.0035, lon=LON0 + 0.0015)
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[fila]), simular=True)
    (r,) = informe['feeders'][0]['crearian']
    assert rc == 0 and r['tramo'] == 'F1_LD'


def test_la_barra_indicada_no_parte_nada(guion):
    """016:RF-48 — con barra en la fila, se conecta a ella, sin partir ningún tramo."""
    app = _app(alimentadores=('F1',))
    fila = _nueva('N1', alimentador='F1', barra='F1_B3', **_centro_de_l2())
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[fila]), simular=True)
    (r,) = informe['feeders'][0]['crearian']
    assert rc == 0 and r['barra'] == 'F1_B3' and not r['parte'] and r['tramo'] is None


def test_la_simulacion_dice_tramo_parte_y_distancia(guion):
    """016:RF-49 — la simulación dice el tramo elegido, si se parte y la distancia en metros
    del punto del libro al punto de conexión, sin crear nada."""
    app = _app(alimentadores=('F1',))
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', alimentador='F1',
                                                                    **_centro_de_l2())]), simular=True)
    (r,) = informe['feeders'][0]['crearian']
    assert rc == 0 and r['tramo'] == 'F1_L2' and r['parte'] and r['fraccion'] == pytest.approx(0.5, abs=1e-3)
    assert r['distancia_m'] == pytest.approx(55.3, abs=0.5)
    assert app.creados == []


def test_troncal_sin_coordenadas(guion):
    """016:RF-50 — si ningún tramo de la troncal tiene coordenadas, no se conecta ninguna
    carga por coordenadas y se dice una vez, con el alimentador."""
    app = _app(alimentadores=('F1',))
    for b in app.proyecto.GetContents('*.ElmTerm', 1):
        b.GPSlat, b.GPSlon = 0.0, 0.0
    for ln in _lineas(app).values():
        ln.GPScoords = []
    app.creados.clear()
    nuevas = [_nueva(f'N{i}', alimentador='F1', **_centro_de_l2()) for i in range(3)]
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=nuevas), simular=True)
    assert len(informe['no_creadas']) == 3
    assert sum('no se conecta por coordenadas ninguna carga' in a and 'F1' in a for a in informe['avisos']) == 1


def test_dos_cargas_en_el_mismo_tramo(guion):
    """016:RF-47, 016:RF-77, 025:RF-47 — dos cargas en el mismo tramo: la primera lo parte y la segunda se
    conecta en el extremo existente del tramo más cercano, con su propia línea, sin partir
    otra vez ni colgar del nodo de la primera; desactivar la primera no la deja sin red."""
    app = _app(alimentadores=('F1',))
    # N2 al otro lado del tramo, a unos 120 m de N1: a 25 m o menos serían la misma carga (099:RF-14).
    nuevas = [_nueva('N1', alimentador='F1', lat=LAT + 0.0005, lon=LON0 + 0.0013),
              _nueva('N2', alimentador='F1', lat=LAT - 0.0005, lon=LON0 + 0.0017)]
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=nuevas), simular=False)
    assert rc == 0, informe
    creadas = informe['feeders'][0]['creadas']
    assert creadas[0]['tramo_partido']['tramo'] == 'F1_L2'
    assert creadas[0]['tramo_partido']['fraccion'] == pytest.approx(0.3, abs=1e-3)
    # F1_L2 va de F1_B1 (LON0 + 0,001) a F1_B2 (LON0 + 0,002): N2 está más cerca de F1_B2.
    assert creadas[1]['tramo_partido'] is None and creadas[1]['barra'] == 'F1_B2'
    assert creadas[1]['criterio'].startswith('extremo existente de F1_L2')
    assert any('N1, N2' in a and 'F1_L2' in a and 'cada una independiente' in a for a in informe['avisos'])
    assert creadas[0]['nota'] is None and 'Carga_N1_F1' in creadas[1]['nota']
    # Independiente: N2 solo graba objetos suyos, y su barra existe sin la variación de N1.
    import casos_pf
    variaciones = {v.loc_name: v for v in app.carpetas['scheme'].GetContents('*.IntScheme')}
    de_n1 = set(casos_pf.objetos_de_variacion(variaciones[creadas[0]['variacion']]))
    de_n2 = set(casos_pf.objetos_de_variacion(variaciones[creadas[1]['variacion']]))
    assert not {o for o in de_n1 & de_n2 if o[0] == 'ElmLne'}
    variaciones[creadas[0]['variacion']].Deactivate()
    assert _barra(app, 'F1_B2') is not None


def test_cada_carga_se_mide_con_las_demas_inactivas(guion, monkeypatch):
    """025:RF-48 — al medir cada carga nueva, ninguna variación de otra carga nueva está
    activa, tampoco la de la que ya partió su tramo."""
    app = _app(alimentadores=('F1',))
    vistas: list[set[str]] = []
    medir = guion.medir_estado

    def medir_con_registro(*a, **k):
        vistas.append({v.loc_name for v in app.GetActiveNetworkVariations()
                       if v.loc_name.startswith('Carga_')})
        return medir(*a, **k)

    monkeypatch.setattr(guion, 'medir_estado', medir_con_registro)
    nuevas = [_nueva('N1', alimentador='F1', lat=LAT + 0.0005, lon=LON0 + 0.0013),
              _nueva('N2', alimentador='F1', lat=LAT - 0.0005, lon=LON0 + 0.0017)]
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=nuevas), simular=False)
    assert rc == 0, informe
    propias = [c['variacion'] for c in informe['feeders'][0]['creadas']]
    con_carga = [v for v in vistas if v]
    assert con_carga == [{propias[0]}, {propias[1]}], vistas


def test_carga_de_otra_tanda_en_un_tramo_ya_partido(guion):
    """025:RF-47 — una carga nueva de otra tanda que cae en un tramo que ya parte una carga
    anterior va a su extremo, sin partirlo otra vez."""
    app = _app(alimentadores=('F1',))
    primera = [_nueva('N1', alimentador='F1', lat=LAT + 0.0005, lon=LON0 + 0.0013)]
    assert guion.ejecutar(app, _plan(['F1'], nuevas=primera), simular=False)[1] == 0
    segunda = [_nueva('N2', alimentador='F1', lat=LAT + 0.0005, lon=LON0 + 0.0017)]
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=segunda), simular=False)
    assert rc == 0, informe
    (creada,) = informe['feeders'][0]['creadas']
    assert creada['tramo_partido'] is None and creada['barra'] == 'F1_B2'


def test_el_plan_lleva_la_distancia_minima():
    """016:RF-73 — el plan de cargas lleva la distancia mínima que da el operador; una
    negativa se rechaza."""
    from convertersmartgrid.aplicacion.cargas_pf import LoadTemplateError, armar_plan, leer_hoja_nuevas

    filas, _ = leer_hoja_nuevas(['SED', 'Kw', 'barra'], [['N1', 50, 'B1']], 'A', avisos=[])
    nuevas = type('L', (), {'filas': filas, 'errores': [], 'avisos': []})()
    assert armar_plan(project='P', feeders=['A'], demandas=None, nuevas=nuevas)['minima_m'] is None
    assert armar_plan(project='P', feeders=['A'], demandas=None, nuevas=nuevas,
                      minima_m=5.0)['minima_m'] == 5.0
    with pytest.raises(LoadTemplateError, match='distancia mínima'):
        armar_plan(project='P', feeders=['A'], demandas=None, nuevas=nuevas, minima_m=-1)


def test_las_cargas_se_miden_con_el_escenario_encendido(guion, monkeypatch):
    """016:RF-79 — las cargas se escriben con el escenario apagado, pero cada medida (la
    referencia, la de cada carga y el flujo final) se hace con el escenario del caso
    encendido, que guarda las demandas calibradas; al terminar vuelve a estar activo."""
    import fake_pf

    app = fake_pf.proyecto(escenario=True)
    medidas, flujos = [], []
    medir, fluir = guion.medir_estado, guion.flujo_de_carga

    def medir_con_registro(*a, **k):
        medidas.append(getattr(app.GetActiveScenario(), 'loc_name', None))
        return medir(*a, **k)

    def fluir_con_registro(*a, **k):
        flujos.append(getattr(app.GetActiveScenario(), 'loc_name', None))
        return fluir(*a, **k)

    monkeypatch.setattr(guion, 'medir_estado', medir_con_registro)
    monkeypatch.setattr(guion, 'flujo_de_carga', fluir_con_registro)
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', barra='F1_B2')]),
                                 simular=False)
    assert rc == 0, informe
    assert len(medidas) == 2 and medidas == ['Con proyecto', 'Con proyecto']
    # Después van los de «Cargas nuevas», con su propio escenario (025:RF-62, RF-65), y el último, la verificación de
    # «Con proyecto» con su escenario encendido (042:RF-152).
    de_con = [f for f in flujos[:-1] if f != 'Cargas nuevas']
    assert de_con and de_con[-1] == 'Con proyecto' and flujos[-2] == 'Cargas nuevas' and flujos[-1] == 'Con proyecto'
    assert app.GetActiveScenario() is not None


@pytest.mark.parametrize('dlat, cable', [(0.0005, True), (0.0001, False)])
def test_cable_hasta_la_carga_solo_a_mas_de_25_m(guion, dlat, cable):
    """016:RF-88 — la carga parte el tramo con su nodo de media; a unos 55 m de él lleva cable
    hasta su punto, al lado de alta de la SED; a unos 11 m la SED cuelga del nodo, sin cable."""
    app = _app(alimentadores=('F1',))
    plan = _plan(['F1'], nuevas=[_nueva('N1', alimentador='F1', **_centro_de_l2(dlat))])
    simulado, rc = guion.ejecutar(app, plan, simular=True)
    assert rc == 0 and simulado['feeders'][0]['crearian'][0]['cable'] is cable
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    (creada,) = informe['feeders'][0]['creadas']
    assert creada['barra'] == 'NODE_T_N1' and creada['cable'] is cable
    _ver(app, creada['variacion'])
    assert ('LNE_N1' in _lineas(app)) is cable
    nodo = _barra(app, 'NODE_N1' if cable else 'NODE_T_N1')
    if cable:                                  # 118:RF-65: el cable entra en la barra de media de la SED, sin acoplador
        assert nodo.GetParent().GetClassName() == 'ElmSubstat' and nodo.GetParent().loc_name == 'N1'
        (cub,) = [c for c in nodo.GetContents('*.StaCubic') if c.obj_id.loc_name == 'LNE_N1']
        assert [(s.loc_name, s.on_off) for s in cub.GetContents('*.StaSwitch')] == [('SW_N1', 1)]
        assert sorted(c.obj_id.GetClassName() for c in nodo.GetContents('*.StaCubic')) == ['ElmLne', 'ElmTr2']
        assert not nodo.GetParent().GetContents('*.ElmCoup')
    else:
        seccionador = [c.obj_id for c in nodo.GetContents('*.StaCubic') if c.loc_name == 'Cub1_SW_N1']
        assert [s.loc_name for s in seccionador] == ['SW_N1']


@pytest.mark.parametrize('dlat', [0.0005, 0.0001])
def test_118_rf66_el_simbolo_de_la_sed_toca_su_cable_o_su_nodo(guion, dlat):
    """118:RF-66 — con cable, el símbolo está en el final de su cable; sin él, sobre su nodo. Movido, vuelve."""
    app = _app(alimentadores=('F1',))
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', alimentador='F1', **_centro_de_l2(dlat))]),
                                 simular=False)
    assert rc == 0, informe
    _ver(app, informe['feeders'][0]['creadas'][0]['variacion'])
    guion.completar_diagrama(app, app.proyecto)

    def simbolo(nombre):
        (g,) = [g for g in app.proyecto.GetContents('*.IntGrf', 1) if g.pDataObj is not None and g.pDataObj.loc_name == nombre]
        return g

    sed = next(g for g in app.proyecto.GetContents('*.IntGrf', 1) if g.sSymNam == 'SecSubProd'
               and g.pDataObj.loc_name == 'N1')
    if dlat == 0.0005:
        con = next(c for c in simbolo('LNE_N1').GetContents('*.IntGrfcon') if c.iDatConNr == 1)
        fin = [[v for v in con.GetAttribute(e) if v != -1.0][-1] for e in ('rX', 'rY')]
        assert (sed.rCenterX, sed.rCenterY) == pytest.approx(tuple(fin))
        assert not [g for g in app.proyecto.GetContents('*.IntGrf', 1) if g.loc_name == 'G_NODE_N1']
    else:
        nodo = simbolo('NODE_T_N1')
        assert (sed.rCenterX, sed.rCenterY) == pytest.approx((nodo.rCenterX, nodo.rCenterY))
        sed.rCenterX += 40.0
        assert guion.completar_diagrama(app, app.proyecto)['sed_juntas'] == ['N1']
        assert sed.rCenterX == pytest.approx(nodo.rCenterX)


@pytest.mark.parametrize('ajena', [False, True])
def test_118_rf67_la_sed_ya_creada_pasa_a_la_conexion_del_dgs(guion, ajena):
    """118:RF-67 — la SED con nodo y acoplador aparte pasa a tener el cable en su barra de media; si del nodo cuelga algo
    más, no se toca y se dice. Repetirlo no cambia nada."""
    app = _app(alimentadores=('F1',))
    informe, _rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', alimentador='F1', **_centro_de_l2(0.0005))]),
                                  simular=False)
    nombre = informe['feeders'][0]['creadas'][0]['variacion']
    _ver(app, nombre)
    v = next(x for x in app.carpetas['scheme'].GetContents('*.IntScheme') if x.loc_name == nombre)
    assert guion.sed_a_su_cable(app, app.proyecto, v) is None
    # Como se creaban antes: el cable en un nodo de fuera y el acoplador hasta la SED.
    v.GetContents('*.IntSstage')[0].Activate(1)
    dentro = _barra(app, 'NODE_N1')
    sub, linea = dentro.GetParent(), next(o for o in app.GetCalcRelevantObjects('*.ElmLne') if o.loc_name == 'LNE_N1')
    next(c for c in dentro.GetContents('*.StaCubic') if c.obj_id is linea).Delete()
    dentro.loc_name = 'N1_MT'
    nodo = sub.GetParent().CreateObject('ElmTerm', 'NODE_N1')
    nodo.uknom, nodo.GPSlat, nodo.GPSlon = dentro.uknom, sub.GPSlat, sub.GPSlon
    sw = sub.CreateObject('ElmCoup', 'SW_N1')
    for term, elem, lado in ((nodo, linea, 1), (nodo, sw, 0), (dentro, sw, 1)):
        cub = term.CreateObject('StaCubic', f'C_{elem.loc_name}_{lado}')
        cub.obj_id, cub.obj_bus = elem, lado
    if ajena:
        banco = nodo.GetParent().CreateObject('ElmShnt', 'BANCO')
        nodo.CreateObject('StaCubic', 'C_B').obj_id = banco
    hecho = guion.sed_a_su_cable(app, app.proyecto, v)
    if ajena:
        assert 'BANCO' in hecho['omitida'] and sub.GetContents('*.ElmCoup')
        return
    assert hecho['unida'] and (hecho['sed'], hecho['linea'], hecho['barra']) == ('N1', 'LNE_N1', 'NODE_N1')
    nodos = [b for b in app.GetCalcRelevantObjects('*.ElmTerm') if b.loc_name == 'NODE_N1']
    assert [b.GetParent().loc_name for b in nodos] == ['N1'] and not sub.GetContents('*.ElmCoup')
    assert guion.flujo_de_carga(app)['converged'] and guion.sed_a_su_cable(app, app.proyecto, v) is None


def test_lo_que_parte_la_carga_queda_dibujado(guion):
    """016:RF-89 — la mitad nueva del tramo y su nodo, sin símbolo tras ``SplitLine``, quedan
    dibujados en el diagrama con «Con proyecto» activo: la mitad por su trazado, con los
    extremos en el símbolo de sus barras (IN191 + TA295, 2026-10-16: no se veían)."""
    app = _app(alimentadores=('F1',))
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', alimentador='F1',
                                                                    **_centro_de_l2())]),
                                 simular=False)
    assert rc == 0, informe
    assert {'NODE_T_N1', 'F1_L2(1)'} <= set(informe['dibujo']['barras'] + informe['dibujo']['lineas'])
    _ver(app, informe['feeders'][0]['creadas'][0]['variacion'])
    simbolos = {g.pDataObj.loc_name: g for g in app.proyecto.GetContents('*.IntGrf', 1)
                if getattr(g, 'pDataObj', None) is not None}
    assert simbolos['NODE_T_N1'].sSymNam == 'PointTerm'
    mitad = simbolos['F1_L2(1)']
    assert mitad.sSymNam == 'd_lin'
    fines = sorted((round(c.rX[[x for x in c.rX].index(-1.0) - 1 if -1.0 in c.rX else -1], 3))
                   for c in mitad.GetContents('*.IntGrfcon'))
    nodo, b2 = simbolos['NODE_T_N1'].rCenterX, simbolos['F1_B2'].rCenterX
    assert fines == sorted([round(nodo, 3), round(b2, 3)])
    assert nodo == pytest.approx((simbolos['F1_B1'].rCenterX + b2) / 2, abs=0.5)


def test_022_rf146_la_sed_y_el_banco_sin_simbolo_se_dibujan(guion):
    """022:RF-146 — la SED nueva cuyo nodo aún no tenía símbolo y los bancos, el de una obra y el de la
    calibración, quedan dibujados (Chincha, 2026-12-16: cuatro SED con su nodo y su línea a la vista, y ellas no)."""
    app = _app(alimentadores=('F1',))
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', alimentador='F1', **_centro_de_l2())]),
                                 simular=False)
    assert rc == 0, informe
    _ver(app, informe['feeders'][0]['creadas'][0]['variacion'])

    def de(nombre, clase):
        return [g for g in app.proyecto.GetContents('*.IntGrf', 1) if getattr(g, 'pDataObj', None) is not None
                and g.pDataObj.loc_name == nombre and g.pDataObj.GetClassName() == clase]
    for g in de('N1', 'ElmSubstat'):
        g.Delete()
    barra = _barra(app, 'F1_B2')
    for nombre in ('Banco_F1_B2', 'BC_CAL_F1_1'):
        banco = barra.GetParent().CreateObject('ElmShnt', nombre)
        barra.CreateObject('StaCubic', f'Cub_{nombre}').obj_id = banco

    hecho = guion.completar_diagrama(app, app.proyecto)

    assert hecho.get('sed') == ['N1'] and hecho['bancos'] == ['BC_CAL_F1_1', 'Banco_F1_B2'], hecho
    sed, = de('N1', 'ElmSubstat')
    assert sed.sSymNam == 'SecSubProd'
    banco, = de('Banco_F1_B2', 'ElmShnt')
    assert banco.sSymNam == 'd_shunt' and len(banco.GetContents('*.IntGrfcon')) == 1
    assert guion.completar_diagrama(app, app.proyecto) == {'barras': [], 'lineas': [], 'sed': [], 'bancos': [],
                                                             'sed_juntas': []}


def test_lo_nuevo_se_situa_con_las_barras_de_su_diagrama(guion):
    """022:RF-65 — cada diagrama tiene su propio origen: lo nuevo se sitúa solo con las
    barras de su diagrama, aunque las de otra SET estén más cerca del punto."""
    class Obj:
        def __init__(self, nombre, **kw):
            self.nombre = nombre
            self.__dict__.update(kw)

        def GetFullName(self):
            return self.nombre

        def GetContents(self, _patron, *_a):
            return self.__dict__.get('hijos', [])

    def barra(nombre, lat, lon, x, y):
        return Obj(f'G_{nombre}', pDataObj=Obj(nombre, GPSlat=lat, GPSlon=lon),
                   rCenterX=x, rCenterY=y, sSymNam='PointTerm', rSizeX=1.0, rSizeY=1.0)

    # El mismo terreno en las dos hojas; la de B, con el origen 10 000 más allá y sus
    # barras algo más cerca del punto.
    puntos = [(LAT, LON0), (LAT + 0.001, LON0), (LAT, LON0 + 0.001)]
    hoja_a = Obj('A.IntGrfnet', hijos=[barra(f'A{i}', la, lo, 100.0 * i, 50.0 * i)
                                       for i, (la, lo) in enumerate(puntos)])
    hoja_b = Obj('B.IntGrfnet', hijos=[barra(f'B{i}', la + 0.0001, lo, 10_000.0 + 100.0 * i, 50.0 * i)
                                       for i, (la, lo) in enumerate(puntos)])
    diagrama = guion.Diagrama(Obj('P', hijos=[hoja_a, hoja_b]))
    x, _y = diagrama._escala((LAT + 0.0002, LON0 + 0.0002), hoja_a)(0.0, 0.0)
    assert x < 1_000.0, 'en el marco de la hoja A, no en el de B'


def test_025_rf87_la_linea_de_otra_carga_nueva_no_es_un_tramo(guion):
    """025:RF-87 — Nasca (2026-12-03): una carga nueva partía LNE_PREDIO_MINERA_DEL_NORTE_E_I_R_L_, la línea de
    conexión de otra carga nueva, y aplicar las cargas acababa con «no tiene barras en sus extremos». La línea LNE_…
    más cercana a la carga no se elige; se toma un tramo de la red."""
    app = _app(alimentadores=('F1',))
    b1 = _barra(app, 'F1_B1')
    red = b1.GetParent()
    bd = red.CreateObject('ElmTerm', 'NODE_T_OTRA')
    bd.uknom, bd.GPSlat, bd.GPSlon = 10.0, LAT + 0.004, LON0 + 0.0015
    ld = red.CreateObject('ElmLne', 'LNE_OTRA')
    ld.typ_id, ld.nlnum, ld.outserv, ld.dline = _lineas(app)['F1_L1'].typ_id, 1, 0, 0.5
    ld.GPScoords = [[b1.GPSlat, b1.GPSlon], [bd.GPSlat, bd.GPSlon]]
    for lado, b in ((0, b1), (1, bd)):
        cub = b.CreateObject('StaCubic', f'c{lado}_LNE_OTRA')
        cub.obj_id, cub.obj_bus = ld, lado
    elm = next(a for a in app.proyecto.GetContents('*.ElmFeeder', 1) if a.loc_name == 'F1')
    elm._objs.extend([bd, ld])
    app.creados.clear()
    fila = _nueva('N1', alimentador='F1', lat=LAT + 0.0035, lon=LON0 + 0.0015)
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[fila]), simular=True)
    (r,) = informe['feeders'][0]['crearian']
    assert rc == 0 and r['tramo'] != 'LNE_OTRA'


def test_025_rf87_un_tramo_sin_barras_no_detiene_las_cargas(guion):
    """025:RF-87 — si el tramo ya partido no tiene barras, la carga va a la barra elegida para ella, sin error."""
    app = _app(alimentadores=('F1',))
    barra = _barra(app, 'F1_B2')
    sin_barras = type('Linea', (), {'bus1': None, 'bus2': None, 'typ_id': None})()
    r = {'partir': {'linea': sin_barras, 'tramo': 'LNE_X', 'fraccion': 0.5}, 'barra': barra, 'distancia_m': 30.0,
         'fila': {'lat': LAT, 'lon': LON0}, 'criterio': 'punto de la troncal más cercano'}
    hecho = guion._a_un_extremo(r, 'Carga_N0')
    assert hecho['partir'] is None and hecho['barra'] is barra and 'LNE_X' in hecho['criterio']
