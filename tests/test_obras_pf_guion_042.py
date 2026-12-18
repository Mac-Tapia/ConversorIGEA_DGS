"""Spec 042, T4: la obra «SET nueva» en DIgSILENT (doble ``fake_pf``).

El caso real es la SET <sitio> para <código> + <código> (2026-10-31): transformador del módulo PIT,
red externa con los datos de la de cabecera, y las ramas que pasan a ella, cada una con su
alimentador nuevo y su tramo de entrada abierto, solo en «Con proyecto».
"""
from __future__ import annotations

import random

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.aplicacion.obras_pf import ObrasError, validar_obra
from test_obras_pf_guion import CON, SIN, _activas, _barra, _calibrada, _linea, _plan

guion = cargar_herramienta('obras_pf.py', 'obras_042', tools_en_path=True)
SEMILLAS = [11, 23, 57]
#: Lo que el libro CAPEX no trae del transformador: la uk de IEC 60076-5 y las tomas (042:RF-7).
PERFIL = {'planificacion': {'transformador_set': {
    'uk_pct_hasta_mva': [[6.3, 7.0], [25, 8.0], [40, 10.0]], 'toma_paso_pct': 1.25, 'tomas': 8}}}


@pytest.fixture()
def perfil(monkeypatch):
    monkeypatch.setattr(guion, 'datos_perfil', lambda: PERFIL)


def _obra(**extra):
    return {'clase': 'set_nueva', 'alimentador': 'F1', 'casos': [CON], 'destino': '-14.0005, -75.6995',
            'ramas': ['F1/F1_B2', 'F2/F2_B2'], 'mva': 25, 'kv_alta': 60, **extra}


def _con_red_externa(app):
    cabecera = _barra(app, 'F1_B0')
    red = cabecera.GetParent().CreateObject('ElmXnet', 'Red_F1')
    red.usetp, red.snss, red.rntxn = 1.02, 250.0, 0.1
    cub = cabecera.CreateObject('StaCubic', 'c_Red_F1')
    cub.obj_id = red
    app.escrituras.clear()
    app.creados.clear()
    return red


def test_la_obra_set_nueva_se_valida():
    """042:RF-5, 042:RF-6, 042:RF-11 — punto «lat, lon», ramas ALIMENTADOR/NODO, potencia y tensión
    de alta; solo en «Con proyecto»."""
    o = validar_obra(_obra())
    assert o.ramas == ('F1/F1_B2', 'F2/F2_B2') and o.mva == 25 and o.kv_alta == 60
    with pytest.raises(ObrasError, match='latitud'):
        validar_obra(_obra(destino='cerca'))
    with pytest.raises(ObrasError, match='ALIMENTADOR/NODO'):
        validar_obra(_obra(ramas=['F1']))
    with pytest.raises(ObrasError):
        validar_obra(_obra(casos=[SIN]))


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_la_set_nueva_se_crea_solo_en_con_proyecto(semilla, perfil):
    """042:RF-5, 042:RF-6, 042:RF-7, 042:RF-10, 042:RF-11 — barras de 60 kV y de media, red externa
    con los datos de la de cabecera, transformador de 25 MVA con la uk de la norma (8 %), una
    línea y un alimentador nuevo por rama y su tramo de entrada abierto; nada en «Sin proyecto»."""
    app, alims = _calibrada(random.Random(semilla), n_min=2, cargas_min=3)
    origen = _con_red_externa(app)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra()]))
    assert codigo == 0, informe
    (fila,) = informe['obras']
    assert fila['casos_activos'] == [CON], fila
    s = fila['set_nueva']
    assert s['uk_pct'] == pytest.approx(8.0) and s['copiado_de'] == origen.loc_name
    assert {'usetp', 'snss', 'rntxn'} <= set(s['atributos_copiados'])
    nuevos = {(x['alimentador'], x['nodo'], x['entrada']) for x in s['alimentadores_nuevos']}
    assert nuevos == {('F1', 'F1_B2', 'F1_L2'), ('F2', 'F2_B2', 'F2_L2')}
    assert s['intentos'] and all(x['largo_m'] > 0 for x in s['alimentadores_nuevos'])

    _activas(app, CON)
    assert _barra(app, 'SET_NUEVA_AT').uknom == 60.0
    tr = next(o for o in app.proyecto.GetContents('*.ElmTr2', 1) if o.loc_name == 'TR_SET_NUEVA')
    assert tr.typ_id.strn == 25.0 and tr.typ_id.utrn_h == 60.0
    red = next(o for o in app.proyecto.GetContents('*.ElmXnet', 1) if o.loc_name == 'Red_SET_NUEVA')
    assert (red.usetp, red.snss, red.bustp) == (1.02, 250.0, 'SL')
    assert _linea(app, 'F1_L2').outserv == 1 and _linea(app, 'F2_L2').outserv == 1
    assert {f['feeder'] for f in s['alimentadores_nuevos']} <= {
        o.loc_name for o in app.proyecto.GetContents('*.ElmFeeder', 1)}

    _activas(app, SIN)
    assert not any(b.loc_name == 'SET_NUEVA_AT' for b in app.proyecto.GetContents('*.ElmTerm', 1))
    assert int(getattr(_linea(app, 'F1_L2'), 'outserv', 0) or 0) == 0


def test_set_nueva_regula_la_media_y_queda_en_el_mejor_punto(perfil):
    """042:RF-16, 042:RF-10 — el transformador regula con el cambiador a la consigna de la red
    externa de cabecera (1,02) y el informe da la toma, la consigna y un punto que se probó."""
    app, alims = _calibrada(random.Random(31), n_min=2, cargas_min=3)
    _con_red_externa(app)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra()]))
    assert codigo == 0, informe
    s = informe['obras'][0]['set_nueva']
    assert s['consigna_pu'] == pytest.approx(1.02) and s['regula'].get('ntrcn') == 1
    assert (s['lat'], s['lon']) in {(x['lat'], x['lon']) for x in s['intentos']}
    assert all('toma' in x for x in s['intentos'])
    _activas(app, CON)
    tr = next(o for o in app.proyecto.GetContents('*.ElmTr2', 1) if o.loc_name == 'TR_SET_NUEVA')
    assert tr.ntrcn == 1 and tr.usetp == pytest.approx(1.02) and tr.nntap == s['toma']


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_118_rf57_la_set_nueva_queda_en_el_punto_del_operador(semilla, perfil, monkeypatch):
    """118:RF-57 — con el punto fijo la SET se mide solo en las coordenadas dadas, aunque haya barras fuera y el perfil
    pida retiro; sin él, se acerca como siempre."""
    for fijo in (True, False):
        app, alims = _calibrada(random.Random(semilla), n_min=2, cargas_min=3)
        _con_red_externa(app)
        monkeypatch.setattr(guion, 'datos_perfil', lambda: {'planificacion': {
            **PERFIL['planificacion'], 'sitio_set': {'retiro_min_m': 500.0}}})
        limites = guion._limites
        monkeypatch.setattr(guion, '_limites', lambda plan, _l=limites: _l({**plan, 'tension_min_pu': 1.2,
                                                                            'tension_max_pu': 1.3}))
        informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(punto_fijo=fijo)]))
        monkeypatch.setattr(guion, '_limites', limites)
        assert codigo == 0, informe
        s = informe['obras'][0]['set_nueva']
        quieto = (s['lat'], s['lon']) == (-14.0005, -75.6995)
        assert s['punto_fijo'] is fijo and (quieto and len(s['intentos']) == 1) is fijo, s['intentos']


def test_118_rf58_la_carga_del_transformador_se_compara_con_el_tope_del_operador(perfil, monkeypatch):
    """118:RF-58 — el transformador sobre el tope pedido no cumple y se dice; por debajo, sin aviso; un tope que no es
    un número positivo se rechaza."""
    propio = guion._resultado
    monkeypatch.setattr(guion, '_resultado', lambda o, a: 83.4 if a == 'c:loading' and str(
        getattr(o, 'loc_name', '')).startswith('TR_SET') else propio(o, a))
    for tope, avisa in ((80, True), (90, False), (None, False)):
        app, alims = _calibrada(random.Random(31), n_min=2, cargas_min=3)
        _con_red_externa(app)
        informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(carga_max_pct=tope)]))
        assert codigo == 0, informe
        fila = informe['obras'][0]
        assert fila['set_nueva']['carga_pct'] == pytest.approx(83.4)
        assert any('sobre el máximo pedido' in a for a in fila['avisos']) is avisa, fila['avisos']
        assert not (avisa and fila['set_nueva']['cumple'])
    with pytest.raises(ObrasError):
        validar_obra(_obra(carga_max_pct=-5))


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_118_rf59_la_set_nueva_se_conecta_en_la_barra_dada_y_abre_en_el_nodo(semilla, perfil):
    """118:RF-59 — «F1/F1_B1@F1_B2»: se abre la entrada de B1 y la línea llega a B2, dentro de esa rama; una barra de
    fuera de la rama se rechaza, y una conexión vacía también."""
    app, alims = _calibrada(random.Random(semilla), n_min=2, cargas_min=3)
    _con_red_externa(app)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(ramas=['F1/F1_B1@F1_B2'])]))
    assert codigo == 0, informe
    (x,) = informe['obras'][0]['set_nueva']['alimentadores_nuevos']
    assert (x['entrada'], x['abre_en'], x['nodo']) == ('F1_L1', 'F1_B1', 'F1_B2')
    _activas(app, CON)
    assert _linea(app, 'F1_L1').outserv == 1 and not int(getattr(_linea(app, 'F1_L2'), 'outserv', 0) or 0)
    assert any(c.obj_id is not None and c.obj_id.loc_name == x['linea'] for c in _barra(app, 'F1_B2').GetContents('*.StaCubic'))
    with pytest.raises(ObrasError, match='BARRA'):
        validar_obra(_obra(ramas=['F1/F1_B1@']))
    app, alims = _calibrada(random.Random(semilla), n_min=2, cargas_min=3)
    _con_red_externa(app)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(ramas=['F1/F1_B2@F1_B1'])]))
    assert codigo == 2 and 'F1_B1' in informe['obras'][0]['error']


def test_118_rf58_la_carga_de_la_set_se_mide_con_las_cargas_nuevas_puestas(perfil, monkeypatch):
    """118:RF-58 — la obra se graba con las cargas nuevas apartadas; su carga se mide después, en el caso completo. La de
    Nasca (2026-12-16) decía 23,9 % y con sus cargas era 68 %."""
    app, alims = _calibrada(random.Random(31), n_min=2, cargas_min=3)
    _con_red_externa(app)
    _activas(app, CON)
    v = app.carpetas['scheme'].CreateObject('IntScheme', 'Carga_X_F1_1')
    v.NewStage('E1', 0, 1)
    app.grabando = None
    propio = guion._resultado

    def medida(o, a):
        if a == 'c:loading' and str(getattr(o, 'loc_name', '')).startswith('TR_SET'):
            return 68.0 if 'Carga_X_F1_1' in {x.loc_name for x in app.GetActiveNetworkVariations()} else 23.9
        return propio(o, a)

    monkeypatch.setattr(guion, '_resultado', medida)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(carga_max_pct=60)]))
    assert codigo == 0, informe
    s = informe['obras'][0]['set_nueva']
    assert s['carga_pct'] == 68.0 and s['cumple'] is False


@pytest.mark.parametrize('clase', ['set_nueva', 'expreso'])
def test_118_rf60_los_alimentadores_nuevos_van_en_su_carpeta_y_la_set_es_propia(clase, perfil):
    """118:RF-60 — el ``ElmFeeder`` nuevo va en la carpeta de alimentadores, donde DIgSILENT lo recorre, y la SET nueva
    es una subestación propia en su punto, con sus barras, su red externa y su transformador."""
    app, alims = _calibrada(random.Random(31), n_min=2, cargas_min=3)
    _con_red_externa(app)
    carpeta = app.proyecto.CreateObject('IntFeeder', 'Feeders')
    app.GetDataFolder = lambda c, crear=0: carpeta if c == 'ElmFeeder' else None
    obra = _obra(nombre_set='SET BOREALIS') if clase == 'set_nueva' else {
        'clase': 'expreso', 'alimentador': 'F1', 'casos': [CON], 'ramas': ['F1/F1_B2']}
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[obra]))
    assert codigo == 0, informe
    _activas(app, CON)
    nuevos = {o.loc_name for o in carpeta.GetContents('*.ElmFeeder')}
    assert len(nuevos) == (2 if clase == 'set_nueva' else 1), nuevos
    if clase == 'set_nueva':
        sub = next(o for o in app.proyecto.GetContents('*.ElmSubstat', 1) if o.loc_name == 'SET_BOREALIS')
        s = informe['obras'][0]['set_nueva']
        assert sub.GetParent().GetClassName() == 'ElmNet' and (sub.GPSlat, sub.GPSlon) == (s['lat'], s['lon'])
        assert {o.loc_name for o in sub.GetContents('*.ElmTerm')} >= {'SET_BOREALIS_AT', 'SET_BOREALIS_MT'}
        assert sub.GetContents('*.ElmXnet') and sub.GetContents('*.ElmTr2')


def test_118_rf61_la_linea_de_la_set_lleva_el_conductor_de_la_entrada_que_sustituye(perfil):
    """118:RF-61 — la línea nueva toma el conductor del tramo que se abre, que ya llevaba esa carga, y no el más largo de
    la troncal."""
    app, alims = _calibrada(random.Random(31), n_min=2, cargas_min=3)
    _con_red_externa(app)
    entrada = _linea(app, 'F1_L2')
    fino = entrada.typ_id
    grueso = fino.GetParent().CreateObject('TypLne', 'GRUESO')
    for a in ('uline', 'sline', 'rline', 'xline', 'nlnph'):
        if hasattr(fino, a):
            setattr(grueso, a, getattr(fino, a))
    entrada.typ_id = grueso
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(ramas=['F1/F1_B2'])]))
    assert codigo == 0, informe
    _activas(app, CON)
    (x,) = informe['obras'][0]['set_nueva']['alimentadores_nuevos']
    assert _linea(app, x['linea']).typ_id.loc_name == 'GRUESO'


def test_118_rf62_retirar_la_obra_quita_sus_simbolos_y_ninguno_mas():
    """118:RF-62 — los símbolos que se quedan sin elemento al retirar la obra se borran; los que ya estaban sueltos y los
    que siguen con elemento, no."""
    from types import SimpleNamespace as N

    borrados = []

    def grf(nombre, obj):
        return N(loc_name=nombre, pDataObj=obj, Delete=lambda: borrados.append(nombre))

    suyo, otro, ajeno, suelto = (grf('suyo', N(IsDeleted=lambda: 0)), grf('otro', object()),
                                 grf('ajeno', N(IsDeleted=lambda: 0)), grf('suelto', None))
    antes = guion._simbolos_con_objeto(N(GetContents=lambda *_a: [suyo, otro, ajeno, suelto]))
    suyo.pDataObj = N(IsDeleted=lambda: 1)          # lo que da DIgSILENT: el elemento, en su papelera
    otro.pDataObj = None
    assert guion._quitar_simbolos_sin_objeto(antes) == 2 and borrados == ['suyo', 'otro']


def test_118_rf64_la_obra_que_guarda_elementos_de_otra_se_dice():
    """118:RF-64 — cada obra en su variación: la terna con cargas y el transformador con un acoplador se avisan; la
    sección con su acoplador, la SET nueva y la carga nueva, no."""
    from types import SimpleNamespace as N

    def var(nombre, *elementos):
        etapa = N(GetContents=lambda *_a: [N(loc_name=n, GetClassName=lambda c=c: c) for c, n in elementos])
        return N(loc_name=nombre, GetContents=lambda *_a: [etapa])

    activas = [var('Obra_terna_A1', ('ElmLne', 'L1'), ('ElmLod', 'C1')), var('Obra_seccion_A1', ('ElmCoup', 'K1')),
               var('Obra_transformador_A1_S1', ('ElmTr2', 'T1'), ('ElmCoup', 'CAB_A2')),
               var('Obra_set_nueva_A1', ('ElmCoup', 'K2')), var('Carga_X_A1', ('ElmLod', 'X'))]
    informe = {'avisos': []}
    guion._avisar_registros_ajenos(N(GetActiveNetworkVariations=lambda: activas), informe)
    assert informe['registros_ajenos'] == {'Obra_terna_A1': ['C1'], 'Obra_transformador_A1_S1': ['CAB_A2']}
    assert len(informe['avisos']) == 1 and 'CAB_A2' in informe['avisos'][0]
    limpio = {'avisos': []}
    guion._avisar_registros_ajenos(N(GetActiveNetworkVariations=lambda: activas[1:2]), limpio)
    assert limpio == {'avisos': []}


def test_118_rf63_la_obra_apartada_en_el_replanteo_no_se_reactiva():
    """118:RF-63 — la marca va en la descripción de la variación, texto o lista de líneas; sin ella, la obra apagada se
    vuelve a activar como siempre (042:RF-173)."""
    from types import SimpleNamespace as N

    marca = guion.MARCA_REPLANTEO + ' con la SET nueva'
    assert guion.apartada_en_replanteo(N(desc=[marca])) and guion.apartada_en_replanteo(N(desc=marca))
    assert not any(guion.apartada_en_replanteo(N(desc=d)) for d in (None, [], '', ['Terna de la escalera']))
    assert not guion.apartada_en_replanteo(N())


def test_042_rf145_el_enlace_es_obra_de_los_dos_alimentadores():
    """042:RF-145 — Pisco (2026-12-07): ``Obra_enlace_SI213_SI112`` no era «obra de» ninguno de los dos (el otro nombre
    lleva dígitos) y el retiro lo dejaba en el proyecto. Es de los dos; otro alimentador que se parece, no."""
    from convertersmartgrid.presentacion.web.services import _es_obra_de

    for es in (guion.es_obra_de, _es_obra_de):
        assert es('Obra_enlace_SI213_SI112', 'SI112') and es('Obra_enlace_SI213_SI112', 'SI213')
        assert es('Obra_enlace_SI213_SI112_2', 'SI112') and es('Obra_migracion_SI112', 'SI112')
        assert not es('Obra_enlace_SI213_SI1120', 'SI112') and not es('Obra_enlace_SI213_SI112', 'SI11')
        assert not es('Obra_migracion_SI1120', 'SI112') and not es('Carga_SI112', 'SI112')


def test_042_rf144_sin_converger_dice_lo_de_digsilent_y_se_acerca_a_su_rama(perfil, monkeypatch):
    """042:RF-144 — SI112 de Pisco (2026-12-07): la SET nueva no convergía en su primer punto y se paraba allí, sin
    barra «fuera» a la que acercarse y sin decir por qué. Ahora cada intento guarda lo que dice DIgSILENT, la SET se
    acerca al nodo de su rama y el aviso final lo cita."""
    app, alims = _calibrada(random.Random(31), n_min=2, cargas_min=3)
    _con_red_externa(app)
    dice = 'err - Newton-Raphson: Maximum number of iterations reached'
    no = {'return_code': 1, 'ldf_valid': False, 'converged': False, 'mensajes': [dice]}
    monkeypatch.setattr(guion, 'flujo_de_carga_con_mensajes', lambda _app: dict(no))
    monkeypatch.setattr(guion, '_ambos_flujos', lambda _app: {'equilibrado': {'converge': False},
                                                              'desequilibrado': {'converge': False}})
    informe, _codigo = guion.aplicar(app, _plan(alims, obras=[_obra(ramas=['F1/F1_B2'])]))
    fila = informe['obras'][0]
    s = fila['set_nueva']
    assert len(s['intentos']) == guion.INTENTOS_SET, s['intentos']
    assert len({(x['lat'], x['lon']) for x in s['intentos']}) > 1
    assert all(x['mensajes'] == [dice] and x['u_media'] is None for x in s['intentos'])
    assert any('DIgSILENT dice' in a and 'Maximum number of iterations' in a for a in fila['avisos']), fila['avisos']


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_042_rf146_cada_salida_de_la_set_nueva_tiene_su_interruptor(semilla, perfil):
    """042:RF-146 — cada alimentador nuevo sale de la barra de media por una celda con su interruptor cerrado, en la
    variación de la obra; sin la obra no queda nada."""
    app, alims = _calibrada(random.Random(semilla), n_min=2, cargas_min=3)
    _con_red_externa(app)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra()]))
    assert codigo == 0, informe
    s = informe['obras'][0]['set_nueva']
    _activas(app, CON)
    interruptores = {o.loc_name: o for o in app.proyecto.GetContents('*.StaSwitch', 1)}
    for x in s['alimentadores_nuevos']:
        cb = interruptores.get(f"CB_{x['linea']}")
        assert cb is not None and (cb.aUsage, int(cb.on_off)) == ('cbk', 1), x
        assert cb.GetParent().obj_id.loc_name == x['linea']
    _activas(app, SIN)
    assert not any(o.loc_name.startswith('CB_SETN_') for o in app.proyecto.GetContents('*.StaSwitch', 1))


def test_042_rf147_el_lazo_externo_que_no_converge_deja_la_toma_fija(perfil, monkeypatch):
    """042:RF-147, 016:RF-96 — SI112 de Pisco (2026-12-07): «Outer loop did not converge» con el cambiador de la SET
    nueva regulando, en los seis puntos. Con toma fija converge: la SET queda, y el aviso lo dice."""
    app, alims = _calibrada(random.Random(31), n_min=2, cargas_min=3)
    _con_red_externa(app)
    propio = guion.flujo_de_carga_con_mensajes

    def lazo(app_):
        tr = next((o for o in app_.proyecto.GetContents('*.ElmTr2', 1) if o.loc_name == 'TR_SET_NUEVA'), None)
        if tr is not None and int(getattr(tr, 'ntrcn', 0) or 0) == 1:
            return {'return_code': 1, 'ldf_valid': False, 'converged': False,
                    'mensajes': ['err  - Outer loop did not converge. Maximum number of iterations reached.']}
        return propio(app_)

    monkeypatch.setattr(guion, 'flujo_de_carga_con_mensajes', lazo)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(ramas=['F1/F1_B2'])]))
    assert codigo == 0, informe
    fila = informe['obras'][0]
    assert fila['set_nueva']['regula'].get('ntrcn') == 0
    assert any('toma fija' in a for a in fila['avisos']), fila['avisos']
    assert all(x['converge'] for x in fila['set_nueva']['intentos'][1:])
    assert guion._lazo_externo({'mensajes': ['err  - Outer loop did not converge.']})
    assert not guion._lazo_externo({'mensajes': ['err - Newton-Raphson: Maximum number of iterations reached']})
    assert [a for _e, a, _v in guion.AJUSTES_DEL_SOLVER][:2] == ['itrlx', 'ictrlx']


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_042_rf148_la_barra_de_una_carga_nueva_se_mide_en_el_alimentador_que_la_tenga(semilla):
    """042:RF-148 — Pisco (2026-12-07): con SI112 transferido a SI213, la confirmación del sistema medía solo SI112 y
    decía «la carga nueva en NODE_T_SU_FUNDO_GINI queda a ? p.u.». La barra de una carga nueva se mide esté donde esté;
    las demás barras de otros alimentadores no entran."""
    app, alims = _calibrada(random.Random(semilla), n_min=2, cargas_min=3)
    leidos = guion.Alimentadores(app, app.proyecto, [alims[0]])
    otra = f'{alims[1]}_B2'
    sin = guion.medida_para_criterio(app, leidos, [alims[0]])
    assert sin['converge'] and otra not in sin['u']
    con = guion.medida_para_criterio(app, leidos, [alims[0]], barras=[otra])
    assert con['u'].get(otra) is not None, con['u']
    assert not any(b.startswith(f'{alims[1]}_') and b != otra for b in con['u'])


def test_set_nueva_con_transformadores_en_paralelo(perfil):
    """042:RF-14 — la obra con dos unidades crea un ElmTr2 con ntnum = 2, cada uno con la uk de su
    potencia; sin el dato, uno; cero no es un número de unidades."""
    assert validar_obra(_obra()).unidades is None
    assert validar_obra(_obra(unidades=2)).unidades == 2
    with pytest.raises(ObrasError, match='entero positivo'):
        validar_obra(_obra(unidades=0))
    app, alims = _calibrada(random.Random(21), n_min=2, cargas_min=3)
    _con_red_externa(app)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra(unidades=2)]))
    assert codigo == 0, informe
    _activas(app, CON)
    tr = next(o for o in app.proyecto.GetContents('*.ElmTr2', 1) if o.loc_name == 'TR_SET_NUEVA')
    assert tr.ntnum == 2 and tr.typ_id.strn == 25.0 and tr.typ_id.uktr == pytest.approx(8.0)


def test_sin_red_externa_en_la_cabecera_se_dice(perfil):
    """042:RF-5 — sin red externa en la cabecera no se sabe con qué alimentar la SET nueva."""
    app, alims = _calibrada(random.Random(5), n_min=2, cargas_min=3)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra()]))
    assert codigo == 2 and 'red externa' in informe['obras'][0]['error']


def test_sin_la_uk_en_el_perfil_no_se_supone():
    """042:RF-8 — sin la tabla de uk del perfil, la SET nueva no se crea y se dice qué falta."""
    app, alims = _calibrada(random.Random(7), n_min=2, cargas_min=3)
    _con_red_externa(app)
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra()]))
    assert codigo == 2 and 'uk_pct_hasta_mva' in informe['obras'][0]['error']


def test_apartar_variaciones_por_nombre():
    """042:RF-2 — la escalera carga a carga aparta, además de las de unos alimentadores, las
    variaciones de carga nueva que se le nombran, y solo esas."""
    app, alims = _calibrada(random.Random(3), n_min=2, cargas_min=3)
    _activas(app, CON)
    v1 = app.carpetas['scheme'].CreateObject('IntScheme', 'Carga_A_F1_1')
    v1.NewStage('E1', 0, 1)
    v2 = app.carpetas['scheme'].CreateObject('IntScheme', 'Carga_B_F1_1')
    v2.NewStage('E2', 0, 1)
    app.grabando = None
    apartadas = guion._apartar_cargas_de(app, [], ['Carga_A_F1_1'])
    assert [v.loc_name for v in apartadas] == ['Carga_A_F1_1']
    activas = {v.loc_name for v in app.GetActiveNetworkVariations()}
    assert 'Carga_B_F1_1' in activas and 'Carga_A_F1_1' not in activas


def test_datos_de_la_red_para_la_set_nueva():
    """042:RF-6, 042:RF-7, 042:RF-9 — en «Con proyecto», por alimentador: cabecera, barras con su
    GPS, tramos, y cada carga en la barra de media de su SED (la de alta de su transformador)."""
    app, alims = _calibrada(random.Random(9), n_min=2, cargas_min=3)
    informe, codigo = guion.datos_set_nueva(app, _plan(alims))
    assert codigo == 0, informe
    for f in alims:
        d = informe['alimentadores'][f]
        assert d['cabecera'] == f'{f}_B0' and d['kv'] == 10.0
        assert all(b['gps'] for b in d['barras'] if b['nombre'].startswith(f'{f}_B'))
        assert {t['nombre'] for t in d['tramos']} >= {f'{f}_L1', f'{f}_L2'}
        por_carga = {c['nombre']: c['barra'] for c in d['cargas']}
        assert por_carga[f'{f}_S1'] == f'{f}_B1' and all(c['kw'] > 0 for c in d['cargas'])


def test_set_nueva_halla_la_barra_de_media_de_una_carga_apartada():
    """042:RF-6 — las cargas que pasan a la SET nueva son las que la escalera apartó y no están
    activas en «Con proyecto»: su barra de media sale de la barra que dio la escalera. Por su
    nombre, en NA293 + NA295 (2026-10-31) 29 de 32 quedaban fuera de la SET nueva."""
    app, alims = _calibrada(random.Random(17), n_min=2, cargas_min=3)
    informe, codigo = guion.datos_set_nueva(app, _plan(alims, barras={'F1': ['F1_S2_BT']}))
    assert codigo == 0, informe
    assert informe['alimentadores']['F1']['media'] == {'F1_S2_BT': 'F1_B2'}


def test_la_escalera_mide_la_barra_de_media_de_una_ampliacion():
    """042:RF-2 — una ampliación (040:RF-4) cuelga de la barra de baja de su SED; la escalera la
    mide en la de media (025:RF-50). Con la de baja, en NA293 + NA295 (2026-10-31) todas las
    variantes salían «la carga nueva en SE50150_BT queda a ? p.u.»."""
    app, alims = _calibrada(random.Random(13), n_min=2, cargas_min=3)
    plan = _plan(alims, barras={'F1': ['F1_S2_BT']}, tension_min_pu=0.94)
    informe, codigo = guion.datos_escalera(app, plan)
    assert codigo == 0, informe
    d = informe['alimentadores']['F1']
    assert d['media'] == {'F1_S2_BT': 'F1_B2'}
    assert 'F1_B2' in d['existen'] and 'F1_B2' in d['indices']


def test_la_set_nueva_lleva_una_barra_y_un_transformador_por_tension(perfil):
    """042:RF-20 — Pisco: una rama de 10 kV en la barra de 22,9 kV; cada tensión con su barra y su transformador."""
    app, alims = _calibrada(random.Random(SEMILLAS[0]), n_min=2, cargas_min=3)
    _con_red_externa(app)
    otra_kv = 33.0 if round(_barra(app, 'F1_B0').uknom, 1) != 33.0 else 13.2
    _barra(app, 'F2_B2').uknom = otra_kv
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra()]))
    assert codigo == 0, informe
    s = informe['obras'][0]['set_nueva']
    assert otra_kv in {round(n['kv'], 1) for n in s['niveles']} and len(s['niveles']) == 2
    otra = next(n for n in s['niveles'] if round(n['kv'], 1) == otra_kv)
    _activas(app, CON)
    tr = next(o for o in app.proyecto.GetContents('*.ElmTr2', 1) if o.loc_name == otra['transformador'])
    assert tr.typ_id.utrn_l == otra_kv and tr.typ_id.utrn_h == 60.0 and tr.typ_id.strn == 25.0


def test_el_alimentador_expreso_sale_de_la_set_y_abre_la_entrada(perfil):
    """042:RF-22 — la zona que no justifica SET: una línea desde la cabecera hasta el nodo, su entrada abierta."""
    app, alims = _calibrada(random.Random(SEMILLAS[0]), n_min=2, cargas_min=3)
    obra = {'clase': 'expreso', 'alimentador': 'F1', 'casos': [CON], 'ramas': ['F1/F1_B2']}
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[obra]))
    assert codigo == 0, informe
    (x,) = informe['obras'][0]['expreso']['alimentadores_nuevos']
    assert (x['alimentador'], x['nodo'], x['entrada'], x['desde']) == ('F1', 'F1_B2', 'F1_L2', 'F1_B0')
    _activas(app, CON)
    assert _linea(app, 'F1_L2').outserv == 1
    assert any(o.loc_name == x['linea'] for o in app.proyecto.GetContents('*.ElmLne', 1))
    _activas(app, SIN)
    assert int(getattr(_linea(app, 'F1_L2'), 'outserv', 0) or 0) == 0


def test_el_plan_completo_se_mide_con_todas_las_obras_juntas(perfil):
    """042:RF-23 — dos expresos creados y un solo flujo del plan: si converge, quedan los dos activos en «Con proyecto»."""
    app, alims = _calibrada(random.Random(SEMILLAS[0]), n_min=2, cargas_min=3)
    obras = [{'clase': 'expreso', 'alimentador': 'F1', 'casos': [CON], 'ramas': ['F1/F1_B2']},
             {'clase': 'expreso', 'alimentador': 'F2', 'casos': [CON], 'ramas': ['F2/F2_B2']}]
    informe, codigo = guion.aplicar(app, {**_plan(alims, obras=obras), 'en_conjunto': True})
    assert codigo == 0, informe
    assert informe['plan_completo']['obras'] == 2 and informe['plan_completo']['converge'] is True
    assert all(f['casos_activos'] == [CON] and f['flujo'][CON]['en_conjunto'] for f in informe['obras'])


def test_reponer_cargas_activa_solo_las_pedidas():
    """042:RF-32 — las variaciones pedidas y apagadas se activan en «Con proyecto»; las demás no se tocan."""
    from types import SimpleNamespace as N

    guion = cargar_herramienta('obras_pf.py', 'obras_rf32', tools_en_path=True)
    activas = []

    def variacion(nombre):
        # GetContents: la variación sin etapas (118:RF-53 mira en ellas la línea propia de la carga).
        return N(loc_name=nombre, Activate=lambda: activas.append(v[nombre]), GetContents=lambda *_a: [])

    v = {n: variacion(n) for n in ('Carga_A', 'Carga_B', 'Otra')}
    activas.append(v['Carga_B'])
    caso = N(Activate=lambda: None)
    app = N(GetActiveStudyCase=lambda: caso, GetActiveNetworkVariations=lambda: list(activas),
            GetProjectFolder=lambda _c: N(GetContents=lambda *_a: list(v.values())))
    guion.activar_proyecto = lambda *_a: object()
    guion.casos_del_proyecto = lambda *_a: {'con': caso}
    informe, codigo = guion.reponer_cargas(app, {'project': 'P', 'variaciones': ['Carga_A', 'Carga_B']})
    assert codigo == 0 and informe['repuestas'] == ['Carga_A'] and not informe['avisos']
    assert v['Otra'] not in activas


def test_el_tipo_de_regulador_se_crea_activando_la_biblioteca(monkeypatch):
    """042:RF-34 — sin activar, CreateObject da None; se activa la biblioteca y se crea, y no se repite el que hay."""
    from types import SimpleNamespace as N

    from convertersmartgrid.aplicacion.catalogo_reguladores import unidades_para

    guion = cargar_herramienta('obras_pf.py', 'obras_rf34', tools_en_path=True)
    creados = []

    class Equip:
        def __init__(self, deja):
            self.deja = deja

        def CreateObject(self, _clase, nombre):
            if not self.deja:
                return None
            o = N(loc_name=nombre, Delete=lambda: None)
            creados.append(o)
            return o

        def GetContents(self, *_a):
            return list(creados)

    bloqueada, abierta = Equip(False), Equip(True)
    activada = []
    proyecto = N(Activate=lambda: activada.append(True))
    monkeypatch.setattr(guion, '_proyecto_biblioteca', lambda *_a: (proyecto, bloqueada))
    monkeypatch.setattr(guion, '_iguales', lambda *_a: True)
    informe, codigo = guion.crear_tipos_regulador(N(GetProjectFolder=lambda *_a: abierta), {'tensiones_kv': [22.9]})
    assert codigo == 0 and activada and len(informe['creados']) == len(unidades_para(22.9))


def test_cada_obra_aplicada_queda_georreferenciada(monkeypatch):
    """042:RF-36 — de lo que grabó la etapa: el banco en su barra, el tramo en sus dos extremos, con UTM del perfil."""
    from types import SimpleNamespace as N

    guion = cargar_herramienta('obras_pf.py', 'obras_rf36', tools_en_path=True)

    def elemento(clase, nombre, **k):
        return N(GetClassName=lambda: clase, loc_name=nombre, **k)

    a, b = elemento('ElmTerm', 'A', GPSlat=-13.7, GPSlon=-76.1), elemento('ElmTerm', 'B', GPSlat=-13.8, GPSlon=-76.2)
    banco = elemento('ElmShnt', 'Banco', bus1=N(cterm=a))
    linea = elemento('ElmLne', 'L1', bus1=N(cterm=a), bus2=N(cterm=b))
    etapa = N(GetContents=lambda *_a: [elemento('ElmShnt', 'Banco'), elemento('ElmLne', 'L1'), elemento('StaCubic', 'C')])
    variacion = N(loc_name='Obra_1', GetContents=lambda *_a: [etapa])
    vivos = {'ElmShnt': [banco], 'ElmLne': [linea]}
    app = N(GetCalcRelevantObjects=lambda patron: vivos.get(patron[2:], []),
            GetProjectFolder=lambda _c: N(GetContents=lambda *_a: [variacion]))
    monkeypatch.setattr(guion, 'datos_perfil', lambda: {'crs_origen': 'EPSG:32718'})
    monkeypatch.setattr(guion, 'gps_de', lambda t: (t.GPSlat, t.GPSlon))
    filas = [{'variacion': 'Obra_1'}, {'variacion': None}]
    guion.georreferenciar_obras(app, filas)
    sitio = {u['elemento']: u['puntos'] for u in filas[0]['ubicacion']}
    assert [p['barra'] for p in sitio['Banco']] == ['A'] and [p['barra'] for p in sitio['L1']] == ['A', 'B']
    assert sitio['Banco'][0]['crs'] == 'EPSG:32718' and sitio['Banco'][0]['este'] > 0 and 'ubicacion' not in filas[1]


def test_los_puentes_de_la_red():
    """042:RF-44, 042:RF-45 — acopladores cerrados y equipos en servicio unen dos barras; el abierto o fuera de servicio, no."""
    from pathlib import Path
    from types import SimpleNamespace as N

    guion = cargar_herramienta('obras_pf.py', 'obras_rf44', tools_en_path=True)

    def barra(n):
        return N(cterm=N(loc_name=n))

    objetos = {'ElmCoup': [N(loc_name='cerrado', on_off=1, outserv=0, bus1=barra('A'), bus2=barra('B')),
                           N(loc_name='abierto', on_off=0, outserv=0, bus1=barra('B'), bus2=barra('C')),
                           N(loc_name='fuera', on_off=1, outserv=1, bus1=barra('C'), bus2=barra('D'))],
               'ElmVoltreg': [N(loc_name='reg', outserv=0, bus1=barra('D'), bus2=barra('E'))],
               'ElmTr2': [N(loc_name='tr', outserv=0, bushv=barra('E'), buslv=barra('F'))]}
    app = N(GetCalcRelevantObjects=lambda patron: objetos.get(patron[2:], []))
    puentes = guion.puentes_de_la_red(app)
    assert {p['nombre'] for p in puentes} == {'cerrado', 'reg', 'tr'} and all(p['puente'] and p['largo_m'] == 0.0 for p in puentes)
    assert next(p for p in puentes if p['nombre'] == 'tr')['hasta'] == 'F'
    fuente = (Path(__file__).resolve().parents[1] / 'tools' / 'obras_pf.py').read_text(encoding='utf-8')
    assert 'sus obras se colocan por cercanía GPS' in fuente


def test_el_tipo_del_proyecto_biblioteca_se_encuentra_por_el_nombre_pedido():
    """042:RF-46 — Pisco: la biblioteca conservaba su nombre anterior y el regulador nunca encontraba su tipo."""
    from types import SimpleNamespace as N

    guion = cargar_herramienta('obras_pf.py', 'obras_rf46', tools_en_path=True)
    tipo = N(loc_name='VR32_10kV_50A', GetClassName=lambda: 'TypVoltreg')
    carpeta = N(GetContents=lambda *_a: [tipo])
    from convertersmartgrid.dominio.util import NOMBRES_ANTERIORES_PF

    anterior = NOMBRES_ANTERIORES_PF['CSG_Biblioteca_tipos']
    otro = N(loc_name=anterior, GetContents=lambda *_a: [])
    vacia = N(GetContents=lambda *_a: [])
    app = N(GetLocalLibrary=lambda _c: vacia, GetGlobalLibrary=lambda _c: vacia)
    guion.biblioteca_de_otro = lambda _p: carpeta
    guion.datos_tipo = lambda _o: {}
    tipos = guion.leer_tipos(app, ['TypVoltreg'], otro, 'CSG_Biblioteca_tipos')
    assert [(t['nombre'], t['proyecto']) for t in tipos] == [('VR32_10kV_50A', 'CSG_Biblioteca_tipos')]
    assert guion.leer_tipos(app, ['TypVoltreg'], otro)[0]['proyecto'] == anterior


def test_retirar_obras_solo_las_del_alimentador():
    """042:RF-60 — sus variaciones de obra, con su número; ni las de carga ni las de un alimentador que se le parece."""
    from types import SimpleNamespace as N

    guion = cargar_herramienta('obras_pf.py', 'obras_rf60', tools_en_path=True)
    borradas, apagadas = [], []

    def variacion(nombre):
        return N(loc_name=nombre, Deactivate=lambda: apagadas.append(nombre), Delete=lambda: borradas.append(nombre))

    v = [variacion(n) for n in ('Obra_terna_F1', 'Obra_terna_F1_2', 'Obra_condensador_F1', 'Obra_terna_F11', 'Obra_terna_F2',
                                'Carga_F1')]
    caso = N(Activate=lambda: None)
    app = N(GetActiveStudyCase=lambda: caso, GetProjectFolder=lambda _c: N(GetContents=lambda *_a: list(v)))
    guion.activar_proyecto = lambda *_a: __import__('types').SimpleNamespace(GetContents=lambda *_a: [])
    guion.casos_del_proyecto = lambda *_a: {'con': caso}
    # 098:RF-36: por sus nombres exactos; uno de otro alimentador que se le parece no entra aunque se nombre.
    informe, codigo = guion.retirar_obras(app, {'project': 'P', 'feeders': ['F1'], 'variaciones': [
        'Obra_terna_F1', 'Obra_terna_F1_2', 'Obra_condensador_F1', 'Obra_terna_F11', 'Carga_F1']})
    assert codigo == 0 and borradas == apagadas == ['Obra_terna_F1', 'Obra_terna_F1_2', 'Obra_condensador_F1']
    assert informe['retiradas'] == borradas


class _ObjetoPF:
    """Un objeto de DIgSILENT con sus atributos: ``HasAttribute``, ``GetAttribute`` y ``SetAttribute`` (042:RF-109)."""

    def __init__(self, clase, nombre, hijos=(), **atributos):
        self.clase, self.loc_name, self.hijos, self.atributos = clase, nombre, list(hijos), dict(atributos)
        self.escritos = []

    def GetClassName(self):
        return self.clase

    def HasAttribute(self, nombre):
        return int(nombre in self.atributos)

    def GetAttribute(self, nombre):
        return self.atributos[nombre]

    def SetAttribute(self, nombre, valor):
        self.atributos[nombre] = valor
        self.escritos.append(nombre)

    def GetContents(self, patron='*', recursivo=0):
        clase = patron[2:] if patron.startswith('*.') else None
        todos = []
        for h in self.hijos:
            todos.append(h)
            if recursivo and isinstance(h, _ObjetoPF):
                todos += h.GetContents('*', 1)
        return [h for h in todos if clase is None or h.GetClassName() == clase]


#: Un estilo con achurado: el color de la obra en el símbolo y un trazo en su conector, con sus valores sin obra.
ESTILO_ACHURADO = {'color_indice': 2, 'coloreado': 'variaciones', 'paginas': [101, 102],
                   'grafico': {'iCol': 'color'}, 'conector': {'iStyle': 3}, 'normal': {'iCol': 1, 'iStyle': 0}}


def _proyecto_con_obras():
    """Una obra que añade un tramo y cambia un banco; una carga nueva; y el símbolo de un tramo que marcó una obra ya
    retirada. Los símbolos están en el diagrama, fuera de las variaciones (016:RF-89)."""
    from types import SimpleNamespace as N

    rojo = 2                                         # el rojo de la paleta de DIgSILENT
    tramo, banco, viejo, carga = (_ObjetoPF('ElmLne', 'L_nueva'), _ObjetoPF('ElmShnt', 'Banco'),
                                  _ObjetoPF('ElmLne', 'L_retirada'), _ObjetoPF('ElmLod', 'Carga_1'))
    etapa = _ObjetoPF('IntSstage', 'Etapa', [_ObjetoPF('ElmLne', 'L_nueva'), _ObjetoPF('ElmShnt', 'Banco')])
    obra = _ObjetoPF('IntScheme', 'Obra_seccion_F1', [etapa], icolor=0)
    de_carga = _ObjetoPF('IntScheme', 'Carga_F1', [_ObjetoPF('IntSstage', 'E', [_ObjetoPF('ElmLod', 'Carga_1')])], icolor=7)

    def simbolo(obj, col=1, trazo=0):
        g = _ObjetoPF('IntGrf', f'G_{obj.loc_name}', [_ObjetoPF('IntGrfcon', 'GCO_1', iStyle=trazo),
                                                      _ObjetoPF('IntGrfcon', 'GCO_2', iStyle=trazo)], iCol=col)
        g.pDataObj = obj
        return g

    graficos = {n: simbolo(o, *e) for n, o, e in (('nuevo', tramo, ()), ('banco', banco, ()), ('carga', carga, ()),
                                                     ('retirado', viejo, (rojo, 3)))}
    llamadas = []
    esquema = N(loc_name='Colores', SetColouring=lambda *a: llamadas.append(a) or 1)
    diagrama = _ObjetoPF('IntGrfnet', 'F1', list(graficos.values()))
    proyecto = N(GetContents=lambda patron, *_a: {'*.IntGrfnet': [diagrama], '*.SetColscheme': [esquema]}[patron])
    app = N(GetProjectFolder=lambda _c: _ObjetoPF('IntPrjfolder', 'Variaciones', [obra, de_carga]))
    return app, proyecto, obra, de_carga, graficos, llamadas, rojo


def test_las_obras_se_colorean_y_achuran_en_los_diagramas():
    """042:RF-109, 042:RF-110 — la variación de obra con el color de las obras, el coloreado nativo «Modificaciones en
    variaciones» en las páginas del perfil, y el símbolo de lo que graba la obra con su achurado; la carga nueva no se
    marca, y el símbolo que marcó una obra retirada vuelve a su estilo sin obra."""
    guion = cargar_herramienta('obras_pf.py', 'obras_rf109', tools_en_path=True)
    app, proyecto, obra, de_carga, graficos, llamadas, rojo = _proyecto_con_obras()
    hecho = guion.resaltar_obras(app, proyecto, guion_estilo(ESTILO_ACHURADO))
    # 042:RF-121: la obra con el primer color de colores_obras y la carga nueva con el suyo, el azul (042:RF-150).
    assert obra.atributos['icolor'] == 2 and de_carga.atributos['icolor'] == 4 and hecho['colores']['Obra_seccion_F1'] == 2
    assert hecho['variaciones'] == ['Obra_seccion_F1']
    assert llamadas == [('101', -1, -1, 8), ('102', -1, -1, 8)]
    for n in ('nuevo', 'banco'):
        assert graficos[n].atributos['iCol'] == 2
        assert [c.atributos['iStyle'] for c in graficos[n].hijos] == [3, 3]
    assert graficos['carga'].atributos['iCol'] == 1 and graficos['carga'].escritos == []
    assert graficos['retirado'].atributos['iCol'] == 1
    assert [c.atributos['iStyle'] for c in graficos['retirado'].hijos] == [0, 0]
    assert (hecho['graficos'], hecho['normales']) == (2, 1) and hecho['avisos'] == []
    # Otra pasada no reescribe nada: el estilo se recalcula y ya está.
    for g in graficos.values():
        g.escritos.clear()
    guion.resaltar_obras(app, proyecto, guion_estilo(ESTILO_ACHURADO))
    assert all(g.escritos == [] for g in graficos.values())


def guion_estilo(seccion):
    from convertersmartgrid.dominio.perfil_empresa import estilo_obras_graficas

    return estilo_obras_graficas({'obras_graficas': seccion})


def test_el_estilo_de_las_obras_es_del_perfil():
    """042:RF-111 — sin la clave, el valor por defecto documentado; cada subclave pisa la suya; un valor imposible se
    rechaza nombrando la clave, y un atributo sin su valor sin obra también."""
    from convertersmartgrid.dominio.perfil_empresa import ESTILO_OBRAS_GRAFICAS, PerfilError, estilo_obras_graficas

    defecto = estilo_obras_graficas({})
    # 2026-11-29: el color 1, el de las 49 obras de NA203_NA205 (antes 2, que no era el suyo).
    assert defecto['color_indice'] == ESTILO_OBRAS_GRAFICAS['color_indice'] == 1 and defecto['modo'] == 8
    assert defecto['grafico'] == defecto['conector'] == {}
    propio = estilo_obras_graficas({'obras_graficas': {'color_indice': 4, 'coloreado': 'ubicacion_original'}})
    assert propio['color_indice'] == 4 and propio['modo'] == 30 and propio['paginas'] == [101, 102]
    assert estilo_obras_graficas({'obras_graficas': {'coloreado': None}})['modo'] is None
    for malo, clave in (({'color_indice': 300}, 'color_indice'), ({'coloreado': 'rojo'}, 'coloreado'),
                        ({'paginas': ['flujo']}, 'paginas'), ({'grafico': {'iCol': 'rojo'}}, 'grafico.iCol'),
                        ({'achurado': 1}, 'achurado'), ({'grafico': {'iCol': 2}}, 'normal')):
        with pytest.raises(PerfilError, match=clave):
            estilo_obras_graficas({'obras_graficas': malo})


def test_un_atributo_que_la_version_no_tiene_se_omite_con_aviso():
    """042:RF-112 — el símbolo sin el atributo del estilo y el proyecto sin esquema de coloreado: se dice, no se cae, y
    lo demás se marca igual."""
    from types import SimpleNamespace as N

    guion = cargar_herramienta('obras_pf.py', 'obras_rf112', tools_en_path=True)
    app, con_esquema, obra, _carga, graficos, _llamadas, rojo = _proyecto_con_obras()
    diagramas = con_esquema.GetContents('*.IntGrfnet')
    proyecto = N(GetContents=lambda patron, *_a: {'*.IntGrfnet': diagramas, '*.SetColscheme': []}[patron])
    estilo = guion_estilo({**ESTILO_ACHURADO, 'grafico': {'iCol': 'color', 'iHatch': 5},
                           'normal': {'iCol': 1, 'iStyle': 0, 'iHatch': 0}})
    hecho = guion.resaltar_obras(app, proyecto, estilo)
    assert obra.atributos['icolor'] == rojo and graficos['nuevo'].atributos['iCol'] == rojo
    assert any('IntGrf.iHatch' in a for a in hecho['avisos'])
    assert any('SetColscheme' in a for a in hecho['avisos'])


def test_042_rf119_la_carga_nueva_se_mide_donde_entra_hoy_su_linea_de_enlace():
    """042:RF-119 — LL202 (2026-11-30): el operador llevó a mano SEN0001 de la barra 12703 a un nodo nuevo, Terminal, a
    mitad de un tramo trifásico, y la escalera la seguía midiendo en 12703 (0,916 p.u. en valle), la barra del registro.
    Se mide donde entra hoy su línea de enlace LNE_<SED>: el extremo que no es de la SED."""
    from pathlib import Path

    from apoyo import cargar_herramienta
    op = cargar_herramienta('obras_pf.py', 'obras_rf119', tools_en_path=True)
    assert hasattr(op, 'extremo_de_conexion'), 'la escalera no lee dónde está conectada la carga nueva'
    assert op.extremo_de_conexion(['Terminal', 'SEN0001'], 'SEN0001') == 'Terminal'
    assert op.extremo_de_conexion(['NODE_SEN0001', '12703'], 'SEN0001') == '12703'
    assert op.extremo_de_conexion(['SEN0001(1)', None], 'SEN0001') is None
    fuente = Path(op.__file__).read_text(encoding='utf-8')
    assert fuente.count("m = _media_de(terminales.get(reales.get(nombre, nombre)))") == 2, \
        "la barra real no se usa donde se miden las cargas con todas activas"
    web = (Path(op.__file__).resolve().parents[1] / 'src' / 'convertersmartgrid' / 'presentacion' / 'web' / 'services.py')
    assert "'cargas_sed': {f: cargas_sed}" in web.read_text(encoding='utf-8'), 'la web no manda la SED de cada carga'


def test_042_rf120_el_valle_solo_se_mide_en_las_variantes_con_bancos():
    """042:RF-120 — usuario (2026-11-30, LL202): «solo debería ser del valle solo para bancos; lo de sección solo debe
    ser en su máxima demanda». Cada variante se mide en el valle solo si lleva bancos (condensadores), que son los que
    pueden subir la tensión con poca demanda; sección, terna, regulador o migración, con la máxima."""
    from pathlib import Path

    from apoyo import cargar_herramienta
    op = cargar_herramienta('obras_pf.py', 'obras_rf120', tools_en_path=True)
    assert hasattr(op, 'con_bancos'), 'todas las variantes se miden en el valle'
    assert op.con_bancos({'obras': [{'clase': 'condensador'}, {'clase': 'seccion'}]})
    assert not op.con_bancos({'obras': [{'clase': 'seccion'}]}) and not op.con_bancos({'obras': [{'clase': 'terna'}]})
    assert not op.con_bancos({'obras': [{'clase': 'regulador'}]}) and not op.con_bancos({})
    fuente = Path(op.__file__).read_text(encoding='utf-8')
    assert "medir_valle() if puntos_valle and con.get('converge') and con_bancos(v) else None" in fuente


def test_042_rf121_cada_obra_con_su_color_y_las_auxiliares_en_el_normal():
    """042:RF-121 — usuario (2026-11-30, LL202): «debe haber un código general donde se achure con diferentes colores
    cada obra seleccionada o alternativa … para identificar las propuestas de dónde a dónde». Todas las variaciones
    estaban en el color 1 y la obra no se distinguía de las 211 fichas de conductores. Cada obra toma en orden un color
    distinto, las cargas nuevas el suyo, las auxiliares del conversor el normal, y las del operador no se tocan."""
    from apoyo import cargar_herramienta
    from convertersmartgrid.dominio.perfil_empresa import estilo_obras_graficas
    op = cargar_herramienta('obras_pf.py', 'obras_rf121', tools_en_path=True)
    assert hasattr(op, 'colores_de_variaciones'), 'todas las obras salen del mismo color'
    estilo = estilo_obras_graficas({})
    nombres = ['Fichas_P', 'SED_NTP_P', 'Carga_SEN0001_LL202', 'Obra_terna_LL202', 'Obra_seccion_LL202',
               'Obra_regulador_LL202', 'Mi_variacion_del_operador']
    c = op.colores_de_variaciones(nombres, estilo)
    obras = [c['Obra_regulador_LL202'], c['Obra_seccion_LL202'], c['Obra_terna_LL202']]
    assert obras == estilo['colores_obras'][:3] and len(set(obras)) == 3, 'dos obras con el mismo color'
    assert c['Carga_SEN0001_LL202'] == estilo['color_cargas_nuevas'] not in obras
    assert c['Fichas_P'] == c['SED_NTP_P'] == estilo['color_indice'] not in obras
    assert 'Mi_variacion_del_operador' not in c, 'se cambió el color de una variación del operador'
    # Con más obras que colores, vuelve a empezar; el mismo nombre, el mismo color en cada pasada.
    muchas = [f'Obra_{i:02d}' for i in range(len(estilo['colores_obras']) + 1)]
    assert op.colores_de_variaciones(muchas, estilo)[muchas[-1]] == estilo['colores_obras'][0]


def test_042_rf122_el_banco_va_en_la_primera_barra_trifasica_aguas_arriba():
    """042:RF-122 — LL202 (2026-11-30): la escalera midió el banco en la barra 12884, de dos fases; al evaluar se adaptó a
    dos fases y cumplía, al aplicarlo se llevó a una trifásica a 3,3 km y la carga quedó bajo 0,95. El banco va en la
    primera barra trifásica que existe sin las cargas, subiendo por el camino desde la carga."""
    from apoyo import cargar_herramienta
    op = cargar_herramienta('obras_pf.py', 'obras_rf122', tools_en_path=True)
    assert hasattr(op, 'barra_trifasica_aguas_arriba'), 'el banco no mira las fases de su barra'
    camino = [{'desde': 'CAB', 'hasta': 'A'}, {'desde': 'A', 'hasta': 'B'}, {'desde': 'B', 'hasta': '12884'},
              {'desde': '12884', 'hasta': 'Terminal'}]
    fases = {'CAB': 3, 'A': 3, 'B': 3, '12884': 2, 'Terminal': 3}
    existen = {'CAB', 'A', 'B', '12884'}
    assert op.barra_trifasica_aguas_arriba(camino, fases, existen) == 'B'
    assert op.barra_trifasica_aguas_arriba(camino, {**fases, 'B': 1, 'A': 2}, existen) == 'CAB'
    assert op.barra_trifasica_aguas_arriba(camino, {b: 2 for b in fases}, existen) is None


def test_042_rf123_barra_propia_de_la_carga_nueva_se_mide():
    """042:RF-123 — LL202 (30-11): la carga se medía en «Terminal» (0,952) y su barra propia, a 0,933, no contaba."""
    from apoyo import cargar_herramienta
    obras_pf = cargar_herramienta('obras_pf.py', 'obras_rf123', tools_en_path=True)
    assert hasattr(obras_pf, 'barras_propias_de_cargas'), 'la barra propia de la carga nueva no se mide'
    terminales = ['Terminal', 'NODE_SEN0001', 'SEN0001', '12703', 'NODE_OTRA']
    assert obras_pf.barras_propias_de_cargas(terminales, {'LL202': {'12703': 'SEN0001'}}) == ['NODE_SEN0001', 'SEN0001']
    assert obras_pf.barras_propias_de_cargas(terminales, {}) == []
    from pathlib import Path
    texto = Path(obras_pf.__file__).read_text(encoding='utf-8')
    assert 'barras_propias_de_cargas(' in texto.split('def evaluar(')[1]
