"""El transformador de la SED, corrección física de la escalera (spec 087, RF-83 a RF-87).

Caso real (Ica, 2026-12-08): la carga nueva de una SED de 50 kVA pedía unos 1 500 kVA y «Con proyecto» no convergía; la
escalera no tenía la obra que cambia el transformador de una SED y lo único que quedaba era la SET nueva. Usuario: «no
converge = error; se corrige en físico», y el primer remedio de una SED es su transformador (101, ficha NTP 370.400 que la
deja al 80 % o menos en máxima). Redes sintéticas, dobles de DIgSILENT y nombres sintéticos.
"""
from __future__ import annotations

import inspect
import math
from types import SimpleNamespace

import pytest
from apoyo import cargar_herramienta

from convertersmartgrid.aplicacion import escalera_optima as eo
from convertersmartgrid.aplicacion import obras_pf as dom

PERFIL = {
    'escalera': {'cumplimiento': 0.95, 'sorteos': 200, 'semilla': 7, 'tolerancia_pu': 0.005,
                 'tolerancia_carga_pct': 1.0, 'max_variantes': 400, 'migrar_desde_kv': 10.0, 'migrar_a_kv': 22.9,
                 'regulador_min_km': 0},
    'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0,
                      'crecimiento_demanda_anual': 0.03},
    'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100},
}
P = eo.parametros(PERFIL)
#: Una tabla de fichas sintética con la forma de ``perfil_empresa.transformadores_sed`` (020:RF-29).
FICHAS = {'umbral_carga_pct': 80, 'avisos': [],
          'tablas': [{'norma': 'Norma sintética', 'codigo': 'NS1', 'kv_min': 1.0, 'kv_max': 36.0,
                      'fichas': {50: (190.0, 1100.0, 2.5, 4.0), 630: (1200.0, 7600.0, 1.6, 4.5),
                                 1600: (2400.0, 16000.0, 1.2, 6.0), 2000: (2800.0, 19000.0, 1.1, 6.0)}}]}


def _sed_sobrecargada(sed='SED_A', kva_carga=1500.0, propuesta=True):
    from convertersmartgrid.aplicacion.trafos_sed import nombre_tipo, proponer

    tr = {'transformador': f'TR_{sed}', 'tipo': 'TR_50kVA', 'kva': 50.0, 'unidades': 1, 'kv_at': 10.0, 'v_bt': 400.0,
          'grupo': 'DYN5'}
    prop = proponer(kva_carga, 10.0, FICHAS['tablas'], 80) if propuesta else {'kva': None, 'motivo': 'sin fichas'}
    if prop.get('kva'):
        prop['tipo_nuevo'] = nombre_tipo(prop['kva'], prop['codigo'], 10.0, 400.0, 'DYN5')
    return {'sed': sed, 'barra': f'{sed}_BT', 'kva_carga': kva_carga, 'kva': 50.0,
            'carga_pct': 100.0 * kva_carga / 50.0, 'transformadores': [tr], 'propuesta': prop}


def _troncal(n=4):
    return [{'nombre': f'T{i}', 'largo_m': 500.0, 'corriente_a': 200.0 - 10 * i, 'desde': f'B{i}', 'hasta': f'B{i + 1}',
             'tipo': 'AAAC_35', 'inom_a': 150.0} for i in range(n)]


# =========================================================================== RF-83, RF-84: la variante
def test_087_rf83_rf84_la_sed_sobrecargada_lleva_su_transformador_de_ficha_en_todas_las_variantes():
    """087:RF-83 / 087:RF-84 — la primera variante es el cambio del transformador solo, con la ficha que deja la SED al
    80 % o menos; todas las demás lo llevan (como el refuerzo de los tramos), salvo el paso de tensión; una SED sin
    propuesta no tiene obra y se dice por qué."""
    assert 'seds_sobrecargadas' in inspect.signature(eo.variantes).parameters, 'la escalera no recibe las SED (087:RF-84)'
    cargas = [{'barra': 'B3', 'existe': True, 'indice_troncal': 2}]
    vs, avisos = eo.variantes('F1', 10.0, _troncal(), cargas, [], P, banco_kvar=300.0,
                              nivel={'km': 2.0, 'seds': 3, 'compartida': False},
                              seds_sobrecargadas=[_sed_sobrecargada(), _sed_sobrecargada('SED_B', propuesta=False)])
    primera = vs[0]
    assert primera.escalones == ('transformador',)
    [obra] = primera.obras
    assert obra['clase'] == 'transformador' and obra['sed'] == 'SED_A' and obra['transformador'] == 'TR_SED_A'
    # 1 500 kVA al 80 %: 1 875 kVA, el normalizado siguiente es 2 000 kVA, con su ficha y su nombre (020:RF-21).
    assert obra['kva'] == 2000 and obra['unidades'] == 1 and obra['carga_pct_prevista'] <= 80.0
    assert (obra['po_w'], obra['pc_w'], obra['io_pct'], obra['uk_pct']) == (2800.0, 19000.0, 1.1, 6.0)
    assert obra['tipo_nuevo'].startswith('TR_2000kVA_NS1') and obra['casos'] == ['Con proyecto']
    assert primera.cantidades == {'transformador': pytest.approx(2.0)}
    resto = vs[1:]
    assert resto and all(any(o['clase'] == 'transformador' for o in v.obras) for v in resto if 'nivel' not in v.escalones)
    assert all(not any(o['clase'] == 'transformador' for o in v.obras) for v in resto if 'nivel' in v.escalones)
    assert any('SED_B' in a and 'sin fichas' in a for a in avisos)
    # Sin SED sobrecargadas, la escalera de siempre.
    sin, _ = eo.variantes('F1', 10.0, _troncal(), cargas, [], P, banco_kvar=300.0)
    assert not any(o['clase'] == 'transformador' for v in sin for o in v.obras)


# =========================================================================== RF-85: costo y escalón
def test_087_rf85_se_costea_por_mva_y_compite_con_los_bancos_en_el_primer_escalon():
    """087:RF-85 — por MVA instalado, del libro, del perfil o, sin ellos, del MVA del elevador (por confirmar); en el
    escalón de los bancos, la más barata va primero, y los escalones de los agentes de obras no cambian."""
    costos = eo.costos_de_alternativas({}, P)
    assert 'cambio_transformador' in costos, 'sin costo del cambio de transformador (087:RF-85)'
    c = costos['cambio_transformador']
    assert c['unidad'] == 'MVA' and c['costo_unitario'] == costos['elevador']['costo_unitario']
    assert 'por confirmar' in c['origen']
    propio = eo.costos_de_alternativas({}, eo.parametros(
        {**PERFIL, 'escalera': {**PERFIL['escalera'], 'costos_unitarios': {'cambio_transformador': 30000.0}}}))
    assert propio['cambio_transformador']['costo_unitario'] == 30000.0 and propio['cambio_transformador']['origen'] == 'perfil'
    v = eo.Variante('t', ('transformador',), [], {'transformador': 2.0})
    assert eo.costo(v, propio, P, perdidas_kw=None, factor_perdidas=None)['inversion'] == pytest.approx(60000.0)
    assert eo.escalon(('transformador',)) == eo.escalon(('bancos',)) == 0
    assert eo.escalon(('transformador', 'seccion')) == eo.escalon(('seccion',))
    assert 'transformador' not in eo.ESCALONES
    orden = eo.por_costo([{'nombre': 'bancos', 'escalones': ('bancos',), 'costo_base': 90000.0},
                          {'nombre': 'trafo', 'escalones': ('transformador',), 'costo_base': 60000.0},
                          {'nombre': 'seccion', 'escalones': ('seccion',), 'costo_base': 1000.0}])
    assert [x['nombre'] for x in orden] == ['trafo', 'bancos', 'seccion']


# =========================================================================== RF-84: la lectura en DIgSILENT
class _Obj(SimpleNamespace):
    def __init__(self, clase, **kw):
        super().__init__(**kw)
        self._clase = clase

    def GetClassName(self):
        return self._clase

    def GetAttribute(self, nombre):
        return getattr(self, nombre)


class _Barra(_Obj):
    def __init__(self, nombre):
        super().__init__('ElmTerm', loc_name=nombre, conectados=[])

    def GetConnectedElements(self):
        return list(self.conectados)


def _red_sintetica():
    """Tres SED de 50 kVA: A con una carga nueva de 1 500 kVA; B al 90 % sin cambiar; C al 120 % sin cambiar."""
    tipo = _Obj('TypTr2', loc_name='TR_50kVA', strn=0.05, utrn_h=10.0, utrn_l=0.4, tr2cn_h='D', tr2cn_l='YN', nt2ag=5)
    barras, trafos, cargas = {}, [], {'sin': [], 'con': []}
    for sed, kw_sin, kw_nueva in (('SED_A', 20.0, 1500.0), ('SED_B', 45.0, 0.0), ('SED_C', 60.0, 0.0)):
        bt = barras[sed] = _Barra(f'{sed}_BT')
        tr = _Obj('ElmTr2', loc_name=f'TR_{sed}', typ_id=tipo, ntnum=1, outserv=0, buslv=SimpleNamespace(cterm=bt))
        bt.conectados.append(tr)
        trafos.append(tr)
        existente = _Obj('ElmLod', loc_name=sed, plini=kw_sin / 1000, qlini=0.0, scale0=1.0, outserv=0,
                         bus1=SimpleNamespace(cterm=bt))
        cargas['sin'].append(existente)
        cargas['con'].append(existente)
        if kw_nueva:
            cargas['con'].append(_Obj('ElmLod', loc_name='CLIENTE_NUEVO', plini=kw_nueva / 1000, qlini=0.0, scale0=1.0,
                                      outserv=0, bus1=SimpleNamespace(cterm=bt)))
    elm = SimpleNamespace(GetObjs=lambda clase: trafos if clase == 'ElmTr2' else [])
    return elm, cargas


def test_087_rf84_la_lectura_propone_la_ficha_de_la_sed_que_crece_aunque_no_converja():
    """087:RF-84 — sin flujo: la demanda escrita de las cargas de la barra de baja. La SED que crece con la carga nueva
    lleva su propuesta de ficha; la que ya estaba al 90 % sin crecer no es obra de estas cargas; la que pasa del 100 %,
    sí; el nombre de la SED es el de su carga existente, no el de la nueva."""
    obras = cargar_herramienta('obras_pf.py', 'obras_rf84_trafo', tools_en_path=True)
    elm, cargas = _red_sintetica()
    app = {k: SimpleNamespace(GetCalcRelevantObjects=lambda patron, v=v: v) for k, v in cargas.items()}
    assert hasattr(obras, 'demanda_por_barra') and hasattr(obras, 'seds_sobrecargadas'), 'falta la lectura (087:RF-84)'
    sin, con = obras.demanda_por_barra(app['sin']), obras.demanda_por_barra(app['con'])
    assert con['SED_A_BT'][0] == pytest.approx(1520.0) and con['SED_A_BT'][1][0] == 'CLIENTE_NUEVO'
    r = {x['sed']: x for x in obras.seds_sobrecargadas(elm, con, sin, FICHAS)}
    assert set(r) == {'SED_A', 'SED_C'}
    a = r['SED_A']
    assert a['kva'] == 50.0 and a['carga_pct'] == pytest.approx(3040.0) and a['kva_carga_sin'] == pytest.approx(20.0)
    assert a['transformadores'][0]['transformador'] == 'TR_SED_A'
    assert a['propuesta']['kva'] == 2000 and a['propuesta']['tipo_nuevo'].startswith('TR_2000kVA_NS1_10-400V')
    # Sin fichas: listada, sin propuesta y con el motivo.
    sin_fichas = obras.seds_sobrecargadas(elm, con, sin, None, 'el perfil no trae fichas')
    assert all(x['propuesta']['kva'] is None and x['propuesta']['motivo'] == 'el perfil no trae fichas' for x in sin_fichas)


# =========================================================================== RF-86: la obra en DIgSILENT
def _obra_dict(**cambios):
    o = {'clase': 'transformador', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'sed': 'SED_A',
         'transformador': 'TR_SED_A', 'kva': 2000.0, 'unidades': 1, 'po_w': 2800.0, 'pc_w': 19000.0, 'io_pct': 1.1,
         'uk_pct': 6.0, 'tipo_nuevo': 'TR_2000kVA_NS1_10-400V_DYN5'}
    return {**o, **cambios}


def test_087_rf86_la_obra_se_valida_y_planifica_con_el_tipo_de_la_ficha_solo_en_con_proyecto():
    """087:RF-86 — la obra valida sus datos, va solo en «Con proyecto», una variación por SED, y el plan copia el TypTr2
    con la potencia, las pérdidas, la corriente de vacío y la uk de la ficha; el informe la describe."""
    assert 'transformador' in dom.CLASES and 'transformador' in dom.SOLO_CON_PROYECTO
    obra = dom.validar_obra(_obra_dict())
    assert (obra.sed, obra.transformador, obra.kva, obra.unidades) == ('SED_A', 'TR_SED_A', 2000.0, 1)
    with pytest.raises(dom.ObrasError):
        dom.validar_obra(_obra_dict(casos=['Sin proyecto', 'Con proyecto']))
    with pytest.raises(dom.ObrasError):
        dom.validar_obra(_obra_dict(kva=None))
    assert dom.base_variacion(obra).endswith('_SED_A')
    red = dom.RedAlimentador('F1', 10.0, {'B1': 10.0}, {}, trafos={'TR_SED_A': 'TR_50kVA'})
    base = dom.Tipo('TR_50kVA', 'TypTr2', {'strn': 0.05, 'utrn_h': 10.0, 'utrn_l': 0.4, 'pfe': 0.19, 'pcutr': 1.1,
                                           'curmg': 2.5, 'uktr': 4.0, 'uk0tr': 4.0})
    [fila] = dom.plan_simulacion([obra], {'F1': red}, [base])
    assert not fila['error'] and fila['tipo'] == 'TR_2000kVA_NS1_10-400V_DYN5'
    [copia] = fila['tipos']
    assert copia['desde'] == 'TR_50kVA' and copia['clase'] == 'TypTr2'
    d = copia['datos']
    assert (d['strn'], d['pfe'], d['pcutr'], d['curmg'], d['uktr'], d['uk0tr']) == pytest.approx(
        (2.0, 2.8, 19.0, 1.1, 6.0, 6.0))
    assert d['utrn_h'] == 10.0 and d['utrn_l'] == 0.4                       # misma tensión y grupo
    assert fila['elementos'] == [{'elemento': 'TR_SED_A', 'clase': 'ElmTr2', 'cambio': fila['elementos'][0]['cambio'],
                                  'tipo': 'TR_2000kVA_NS1_10-400V_DYN5'}]
    # Un transformador que no es del alimentador: error, no una obra a medias.
    [mala] = dom.plan_simulacion([dom.validar_obra(_obra_dict(transformador='TR_OTRO'))], {'F1': red}, [base])
    assert 'TR_OTRO' in mala['error']
    from convertersmartgrid.adaptadores.informes import obra_para_informe
    texto = obra_para_informe(_obra_dict())['descripcion']
    assert 'TR_SED_A' in texto and 'SED_A' in texto and '2' in texto and 'kVA' in texto


def test_087_rf86_el_constructor_asigna_el_tipo_y_las_unidades_en_la_variacion():
    """087:RF-86 — en DIgSILENT: el ElmTr2 de la obra al tipo copiado de la fila y ``ntnum`` a sus unidades."""
    obras = cargar_herramienta('obras_pf.py', 'obras_rf86_trafo', tools_en_path=True)
    assert 'transformador' in obras.CONSTRUCTORES, 'falta el constructor del transformador (087:RF-86)'
    viejo, nuevo = _Obj('TypTr2', loc_name='TR_50kVA'), _Obj('TypTr2', loc_name='TR_1600kVA_NS1')
    tr = _Obj('ElmTr2', loc_name='TR_SED_A', typ_id=viejo, ntnum=1)
    obra = dom.validar_obra(_obra_dict(kva=1600.0, unidades=2, tipo_nuevo='TR_1600kVA_NS1'))
    ctx = obras.Contexto(None, None, obra, {'tipo': 'TR_1600kVA_NS1', 'elementos': []}, None,
                         SimpleNamespace(GetObjs=lambda clase: [tr] if clase == 'ElmTr2' else []))
    ctx.copias['TR_1600kVA_NS1'] = nuevo
    obras.CONSTRUCTORES['transformador'](ctx)
    assert tr.typ_id is nuevo and tr.ntnum == 2


# =========================================================================== RF-87: el oráculo
def _id(nombre, clase):
    return f'{clase}:Red:\\Proy\\{nombre}.{clase}'


def _oraculo_con_sed(kw_nueva: float):
    """Fuente S a 10 kV, un tramo hasta B y la SED de B: un transformador de 50 kVA (uk 4 %) a su barra de baja, donde
    entra la carga nueva."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    z50 = 0.04 * 10.0 ** 2 / 0.05                          # 80 Ω en el lado de alta
    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('B', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.02, 'fuente': False},
             _id('B_BT', 'ElmTerm'): {'kv': 0.4, 'p_mw': 0.02 + kw_nueva / 1000, 'q_mvar': 0.005, 'fuente': False}}
    ramas = [{'id': _id('T1', 'ElmLne'), 'desde': _id('S', 'ElmTerm'), 'hasta': _id('B', 'ElmTerm'), 'r_ohm': 0.5,
              'x_ohm': 0.4, 'inom_ka': 0.3, 'largo_km': 1.0, 'cerrada': True},
             {'id': _id('TR_SED_B', 'ElmTr2'), 'clase': 'ElmTr2', 'desde': _id('B', 'ElmTerm'),
              'hasta': _id('B_BT', 'ElmTerm'), 'r_ohm': z50 * 0.2, 'x_ohm': z50 * 0.98, 'cerrada': True,
              'inom_ka': 0.05 / (math.sqrt(3) * 10.0), 'u_desde_kv': 10.0, 'u_hasta_kv': 0.4, 'unidades': 1,
              'tipo': {'strn': 0.05, 'uktr': 4.0, 'pfe': 0.19, 'pcutr': 1.1}}]
    nuevas = [{'variacion': 'Var_CLIENTE', 'nodo': _id('B_BT', 'ElmTerm'), 'p_mw': kw_nueva / 1000, 'q_mvar': 0.0,
               'alimentador': 'F1', 'sed': 'CLIENTE'}]
    return oo, oo.Oraculo({'nodos': nodos, 'ramas': ramas}, nuevas)


def test_087_rf87_el_oraculo_nombra_el_transformador_y_calcula_su_cambio():
    """087:RF-87 — la carga nueva que no cabe por su SED: el oráculo nombra el transformador como lo que lo impide y su
    primer remedio; con la obra de la ficha, la misma carga converge y el transformador queda bajo su nominal; la
    variante del transformador la juzga el oráculo."""
    oo, ora = _oraculo_con_sed(1500.0)
    r = oo.cargas_que_no_caben(ora)
    assert r is not None and r['culpables'] == ['Var_CLIENTE']
    q = r['por_que']['Var_CLIENTE']
    assert 'transformador' in q, 'el oráculo no nombra el transformador (087:RF-87)'
    assert q['transformador'] == 'TR_SED_B' and q['remedio'] == 'transformador' and q['transformador_pct'] > 100
    obra = {'clase': 'transformador', 'transformador': 'TR_SED_B', 'kva': 2000.0, 'unidades': 1, 'uk_pct': 6.0,
            'po_w': 2800.0, 'pc_w': 19000.0, 'kva_antes': 50.0, 'unidades_antes': 1}
    m = ora.medir([obra], 1)
    assert m.converge and m.carga_trafos['TR_SED_B'] < 80.0
    assert 'TR_SED_B' not in m.carga                     # el criterio de la escalera sigue siendo el de las líneas
    assert oo.modelable(eo.Variante('t', ('transformador',), [obra], {'transformador': 2.0}))
    from convertersmartgrid.presentacion.web import services
    texto = services._frase_de_la_prediccion(r, {'Var_CLIENTE': {'sed': 'CLIENTE', 'alimentador': 'F1'}})
    assert 'transformador TR_SED_B' in texto and 'SET nueva' in texto
    assert services.ESCALON_DE_CLASE['transformador'] == 'transformador'


def test_087_rf96_la_sed_con_dos_transformadores_iguales_lleva_propuesta_por_unidad():
    """087:RF-96 — PA217 de Pisco (2026-12-12): SE30642 con dos transformadores iguales al 102,5 % salía «no se sabe cuál
    cambiar» y sin obra. Iguales en paralelo, la propuesta es la ficha de la mitad de la carga, para cada uno."""
    obras = cargar_herramienta('obras_pf.py', 'obras_rf96_trafo', tools_en_path=True)
    tipo = _Obj('TypTr2', loc_name='TR_50kVA', strn=0.05, utrn_h=10.0, utrn_l=0.4, tr2cn_h='D', tr2cn_l='YN', nt2ag=5)
    bt = _Barra('SED_P_BT')
    trafos = [_Obj('ElmTr2', loc_name=n, typ_id=tipo, ntnum=1, outserv=0, buslv=SimpleNamespace(cterm=bt))
              for n in ('TR_SED_P', 'TR_SED_P-2')]
    bt.conectados.extend(trafos)
    carga = _Obj('ElmLod', loc_name='SED_P', plini=0.1025, qlini=0.0, scale0=1.0, outserv=0,
                 bus1=SimpleNamespace(cterm=bt))
    app = SimpleNamespace(GetCalcRelevantObjects=lambda patron: [carga])
    demanda = obras.demanda_por_barra(app)
    elm = SimpleNamespace(GetObjs=lambda clase: trafos if clase == 'ElmTr2' else [])
    (x,) = obras.seds_sobrecargadas(elm, demanda, demanda, FICHAS)
    assert x['carga_pct'] == pytest.approx(102.5) and len(x['transformadores']) == 2
    assert x['propuesta']['kva'] and x['propuesta']['por_unidad'] == 2
    assert x['propuesta']['carga_pct_prevista'] == pytest.approx(100.0 * 51.25 / x['propuesta']['kva'])
