"""Spec 114, RF-68 a RF-77 y RF-81: cada agente, el gemelo, los optimizadores y el asistente conocen la metodología de
su entregable desde la biblioteca normativa, y las obras son módulos estándar del catálogo vigente con el costo del PIT.
Registro y costos sintéticos (``datos_norma``); el asistente lee la biblioteca de la entrega (``config/normativa``)."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pytest

from datos_norma import DECLARACION, MONEDA, regla, reglas_base, registro, tablas
from datos_pit import perfil_a

from convertersmartgrid.adaptadores.agentes_norma import parametros_obras_de_la_norma, parametros_obras_del_perfil
from convertersmartgrid.adaptadores.coordinacion_agentes import (
    AlmacenEpisodios,
    CoordinacionError,
    episodio_de_obras_pit,
)
from convertersmartgrid.adaptadores.digital_twin.evaluacion import limites_del_sistema
from convertersmartgrid.adaptadores.digital_twin.integration import limites_combinados
from convertersmartgrid.adaptadores.madrl_obras import (
    EntornoError,
    EntornoObras,
    ParametrosObras,
    aplicar,
    candidatos_de,
    control_escalera,
    resultado,
)
from convertersmartgrid.adaptadores.pit.alternativas import evaluar
from convertersmartgrid.adaptadores.pit.diagnostico import agregar_demanda
from convertersmartgrid.aplicacion import escalera_optima
from convertersmartgrid.aplicacion.asistente.corpus_normativo import biblioteca, metodologia_de, verificar
from convertersmartgrid.aplicacion.modulos_estandar import (
    ModuloFueraDeCatalogo,
    cambio_pit,
    catalogo_de_obras,
    costear_obras,
    costo_en_valor_presente,
    parametros_con_la_norma,
)
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
from convertersmartgrid.dominio.metodologia_entregables import (
    ENTREGABLES,
    MetodologiaError,
    factor_valor_presente,
    limites_por_nivel,
    metodologia,
)
from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir

REPO = Path(__file__).resolve().parents[1]
BASE = ParametrosObras(tension_min_pu=0.9, tension_max_pu=1.1, cargabilidad_max_pct=80.0, banco_mvar=0.3,
                       costo_banco=10.0, costo_terna_km=50.0, candidatos=4, max_bancos=2, max_pasos=6)


def _linea(prefijo, n, p_mw, r=0.6, km=1.0):
    nodos = {f'{prefijo}{i}': {'kv': 10.0, 'p_mw': p_mw, 'q_mvar': p_mw * 0.5} for i in range(1, n)}
    nodos[f'{prefijo}0'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
    ramas = [{'id': f'{prefijo}L{i}', 'clase': 'ElmLne', 'desde': f'{prefijo}{i}', 'hasta': f'{prefijo}{i + 1}',
              'r_ohm': r, 'x_ohm': r / 2, 'inom_ka': 1.0, 'cerrada': True, 'km': km} for i in range(n - 1)]
    return nodos, ramas


def _red():
    n1, r1 = _linea('A', 8, 0.4)
    return {'nodos': n1, 'ramas': r1}, {'A': [f'A{i}' for i in range(8)]}


# ------------------------------------------------------------------ RF-68, RF-69, RF-70
def test_114_rf68_la_metodologia_de_cada_entregable_cita_sus_reglas(tmp_path):
    """114:RF-68 — un solo punto por entregable: cada aspecto con su valor, su norma y su cita; la secuencia de cálculo."""
    met = metodologia(registro(tmp_path), 'pit')
    assert met.valor('tasa_actualizacion') == 0.11 and met.valor('horizonte_alternativas_anios') == 10
    assert met.cita('tasa_actualizacion') == 'normativa:SINT-NORMA#pit.tasa_actualizacion'
    assert met.secuencia and all(p.texto for p in met.secuencia)
    paso_eleccion = next(p for p in met.secuencia if 'criterio_seleccion' in p.aspectos)
    assert 'normativa:SINT-NORMA#pit.criterio_alternativas' in met.citas(paso_eleccion.aspectos)
    assert set(ENTREGABLES) == {'pit', 'pide', 'vad', 'vnr', 'estudios'}
    with pytest.raises(MetodologiaError, match='pit'):
        metodologia(registro(tmp_path), 'otro')


def test_114_rf69_lo_que_falta_es_un_hueco_con_nombre(tmp_path):
    """114:RF-69 — sin la regla no hay valor del código: el aspecto queda como hueco nombrado."""
    sin_tasa = [r for r in reglas_base() if r['clave'] != 'pit.tasa_actualizacion']
    met = metodologia(registro(tmp_path, sin_tasa), 'pit')
    assert met.valor('tasa_actualizacion') is None
    assert any(h.startswith('tasa_actualizacion:') for h in met.huecos)


def test_114_rf70_limites_por_nivel_de_tension(tmp_path):
    """114:RF-70 — la tolerancia de la NTCSE en todos los niveles, la NTCSER solo en MT y BT de un SER, y el factor de
    utilización solo en AT y MAT; la cargabilidad de MT es un hueco que da el perfil."""
    reg = registro(tmp_path)
    at = limites_por_nivel(reg, 60.0)
    assert (at.nivel, at.tension_min_pu, at.tension_max_pu, at.cargabilidad_max_pct) == ('AT', 0.95, 1.05, 100.0)
    mt = limites_por_nivel(reg, 22.9)
    assert mt.nivel == 'MT' and mt.cargabilidad_max_pct is None and any('la da el perfil' in h for h in mt.huecos)
    ser = limites_por_nivel(reg, 22.9, ser=True)
    assert (ser.tension_min_pu, ser.tension_max_pu) == pytest.approx((0.94, 1.06))
    assert limites_por_nivel(reg, 60.0, ser=True).tension_min_pu is None
    assert 'normativa:SINT-NORMA#calidad.tension.tolerancia_ntcse' in at.fuentes()


# ------------------------------------------------------------------ RF-71, RF-72
def test_114_rf71_el_catalogo_solo_trae_modulos_de_la_tabla_vigente():
    """114:RF-71 — cada clase de obra con su módulo; uno que no está en la tabla queda fuera con su motivo."""
    cat = catalogo_de_obras({**DECLARACION, 'set_nueva': {'codigo': 'NO-ESTA'}}, tablas())
    assert set(cat.tipos) == {'transformador', 'terna', 'compensacion', 'banco'}
    assert any(a.startswith('set_nueva:') and 'NO-ESTA' in a for a in cat.avisos)
    v = costear_obras(cat, [('terna', 3.0, 'L-1'), ('transformador', 1.0)])
    assert v['total_por_moneda'] == {MONEDA: pytest.approx(3 * 50.0 + 900.0)}


def test_114_rf72_una_obra_fuera_del_catalogo_se_rechaza():
    """114:RF-72 — la obra sin módulo no se costea con un valor suelto: se rechaza con su motivo."""
    cat = catalogo_de_obras(DECLARACION, tablas())
    with pytest.raises(ModuloFueraDeCatalogo, match='set_nueva'):
        costear_obras(cat, [('set_nueva', 1.0)])
    with pytest.raises(ModuloFueraDeCatalogo):
        cambio_pit(cat, 'regulador', {'id': 'x'})


# ------------------------------------------------------------------ RF-73, RF-74 (MADRL)
def test_114_rf73_el_agente_solo_ofrece_y_aplica_modulos_del_catalogo(tmp_path):
    """114:RF-73 — con catálogo, cada acción lleva su módulo y una obra de otra clase se rechaza."""
    reg = registro(tmp_path)
    cat = catalogo_de_obras({'banco': DECLARACION['banco']}, tablas())
    p, avisos = parametros_obras_de_la_norma(BASE, metodologia(reg, 'pit'), 10.0, cat, reg)
    g, z = _red()
    acciones = candidatos_de(g, set(z['A']), p)
    assert acciones and {a.tipo for a in acciones} == {'banco'} and {a.modulo for a in acciones} == {'BC-SINT'}
    assert any(a.startswith('terna:') for a in avisos)
    with pytest.raises(EntornoError, match='fuera del catálogo'):
        aplicar(g, type(acciones[0])('terna', 'AL1', 1.0), p)
    # Los parámetros viajan por JSON a Colab: las listas vuelven a tuplas.
    vuelta = ParametrosObras(**{**asdict(p), 'modulos': [list(x) for x in p.modulos], 'citas': list(p.citas)})
    assert vuelta == p


def test_114_rf73_el_costo_del_agente_es_el_del_pit_para_la_misma_obra(tmp_path):
    """114:RF-73 — la inversión del módulo del agente es la que valora el PIT para la misma obra, y su costo es esa
    inversión con el COyM en valor presente a la tasa y el horizonte de la metodología."""
    reg = registro(tmp_path)
    met = metodologia(reg, 'pit')
    cat = catalogo_de_obras(DECLARACION, tablas())
    caso = perfil_a(19)
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    demanda = agregar_demanda(area, red, caso['proyeccion'])
    t = next(e for e in red.de_tipo('trafo2'))
    alt = {'nombre': 'tp', 'cambios': [cambio_pit(cat, 'transformador', {**t, 'id': f'{t["id"]}-b'})]}
    comp = evaluar(red, [alt], demanda, caso['anios'], reg, tablas())
    inversion_pit = comp.alternativas[0].inversion[MONEDA]
    c = costo_en_valor_presente(cat, 'transformador', 1.0, met, coym_pct=3.0)
    assert c['inversion'] == pytest.approx(inversion_pit) == pytest.approx(900.0)
    assert c['valor_presente'] == pytest.approx(900.0 * factor_valor_presente(0.11, 10, 3.0))
    p, _ = parametros_obras_de_la_norma(BASE, met, 60.0, cat, reg, coym_pct=3.0)
    assert p.costo_banco == pytest.approx(120.0 * factor_valor_presente(0.11, 10, 3.0))
    assert (p.tension_min_pu, p.tension_max_pu, p.cargabilidad_max_pct) == (0.95, 1.05, 100.0)


def test_114_rf73_sin_coym_dado_el_agente_usa_el_de_la_metodologia_y_el_catalogo_del_perfil(tmp_path):
    """114:RF-73 — sin ``coym_pct``, el costo del agente lleva el COyM de la metodología (el cuadro por ubicación y
    nivel, o su porcentaje); el catálogo puede venir del perfil del espacio, y lo que el perfil declara sin módulo en
    su tabla se avisa y no se ofrece."""
    reg = registro(tmp_path, reglas_base(coym=4.0))
    met = metodologia(reg, 'pit')
    perfil = {'pit': {'modulos_obra': {**DECLARACION, 'set_nueva': {'codigo': 'NO-EXISTE', 'unidad': 'u'}}}}
    p, avisos = parametros_obras_del_perfil(BASE, met, 60.0, perfil, tablas(), reg)
    assert p.costo_banco == pytest.approx(120.0 * factor_valor_presente(0.11, 10, 4.0))
    assert dict(p.modulos)['banco'] == 'BC-SINT' and 'set_nueva' not in dict(p.modulos)
    assert any(a.startswith('set_nueva') for a in avisos)
    # Cuadro por ubicación y nivel: el del nivel de la tensión.
    cuadro = {'porcentajes': {'costa': {'AT': 2.0, 'MT': 5.0}}}
    reg2 = registro(tmp_path, [r for r in reglas_base() if r['clave'] != 'pit.coym_pct']
                    + [regla('pit.coym_pct', cuadro)], 'cuadro')
    p2, _ = parametros_obras_de_la_norma(BASE, metodologia(reg2, 'pit'), 60.0, catalogo_de_obras(DECLARACION, tablas()),
                                         reg2, ubicacion='Costa')
    assert p2.costo_banco == pytest.approx(120.0 * factor_valor_presente(0.11, 10, 2.0))
    _, av3 = parametros_obras_de_la_norma(BASE, metodologia(reg2, 'pit'), 60.0,
                                          catalogo_de_obras(DECLARACION, tablas()), reg2, ubicacion='Selva')
    assert any(a.startswith('coym:') for a in av3)


def test_114_rf74_el_resultado_del_agente_guarda_la_norma_y_sus_citas(tmp_path):
    """114:RF-74 — el episodio del agente dice con qué entregable, límites, módulos y citas se midió."""
    reg = registro(tmp_path)
    cat = catalogo_de_obras(DECLARACION, tablas())
    p, _ = parametros_obras_de_la_norma(BASE, metodologia(reg, 'pit'), 10.0, cat, reg)
    r = control_escalera(EntornoObras(*_red(), p))
    assert r['norma']['entregable'] == 'pit' and r['norma']['modulos']['banco'] == 'BC-SINT'
    assert 'normativa:SINT-NORMA#calidad.tension.tolerancia_ntcse' in r['norma']['citas']
    assert r['norma']['limites']['tension_min_pu'] == 0.95
    assert 'norma' not in resultado(EntornoObras(*_red(), BASE), 'x', 0)


# ------------------------------------------------------------------ RF-75 (gemelo y PINN)
def test_114_rf75_el_juicio_del_gemelo_cambia_con_la_regla(tmp_path):
    """114:RF-75 — los límites del gemelo salen de la norma por nivel: si cambia la regla en el registro, cambia el
    juicio; sin registro, los del perfil como antes."""
    perfil = {'estudios': {'tension_min_pu': 0.9, 'tension_max_pu': 1.1, 'cargabilidad_max_pct': 80.0},
              'informes': {'norma': 'NTCSE'}}
    a = limites_del_sistema(perfil, None, registro=registro(tmp_path, nombre='a'), kv=60.0)
    b = limites_del_sistema(perfil, None, registro=registro(tmp_path, reglas_base(tolerancia=0.08, fu=0.8), 'b'), kv=60.0)
    assert (a.tension_min_pu, a.cargabilidad_max_pct) == (0.95, 100.0)
    assert (b.tension_min_pu, b.cargabilidad_max_pct) == (pytest.approx(0.92), pytest.approx(80.0))
    assert a.citas and 'normativa:SINT-NORMA#pit.factor_utilizacion_max' in a.citas
    mt = limites_del_sistema(perfil, None, registro=registro(tmp_path, nombre='c'), kv=22.9)
    assert mt.cargabilidad_max_pct == 80.0 and mt.norma.endswith('MT') and '+perfil' in mt.norma
    assert limites_del_sistema(perfil, None).tension_min_pu == 0.9
    assert limites_combinados(perfil, ['NTCSE'], registro=registro(tmp_path, nombre='d'), kv=60.0).tension_min_pu == 0.95


# ------------------------------------------------------------------ RF-76 (optimizadores)
def test_114_rf76_los_optimizadores_usan_la_tasa_vida_y_limites_de_la_norma(tmp_path):
    """114:RF-76 — los parámetros de la escalera y del optimizador toman la tasa, la vida y los límites de la
    metodología; lo que la norma no da se queda del perfil y se avisa."""
    reg = registro(tmp_path)
    p0 = escalera_optima.Parametros(cumplimiento=0.95, sorteos=10, semilla=1, tolerancia_pu=0.0, tolerancia_carga_pct=0.0,
                                    max_variantes=5, tasa=0.07, vida=40, tension_min_pu=0.9, tension_max_pu=1.1,
                                    cargabilidad_max_pct=80.0, costos_unitarios={}, ternas={}, conductor_terna={})
    p, avisos = parametros_con_la_norma(p0, metodologia(reg, 'pit'), 22.9, reg)
    assert (p.tasa, p.vida, p.tension_min_pu, p.tension_max_pu) == (0.11, 25, 0.95, 1.05)
    assert p.cargabilidad_max_pct == 80.0 and any('cargabilidad_max_pct' in a for a in avisos)


# ------------------------------------------------------------------ RF-77 (asistente)
@pytest.mark.parametrize('entregable', ['pit', 'pide', 'vad', 'vnr'])
def test_114_rf77_el_asistente_responde_la_metodologia_citando_la_biblioteca(entregable):
    """114:RF-77 — la herramienta del asistente da la metodología de cada entregable con citas que la biblioteca
    verifica, y en el PIT dice cómo se seleccionan los módulos con sus citas."""
    r = metodologia_de(REPO, entregable)
    assert r['existe'] and r['citas'] and r['secuencia']
    reg = biblioteca(REPO)
    assert all(verificar(reg, c['fuente'], c['texto']) for c in r['citas'])
    if entregable == 'pit':
        sel = r['seleccion_de_modulos']
        assert 'módulo estándar' in sel['texto'] and 'valorar_obra' in sel['texto']
        assert any('pit.tasa_actualizacion' in c for c in sel['citas'])


# ------------------------------------------------------------------ RF-81 (episodios del PIT)
def test_114_rf81_los_episodios_del_pit_van_al_mismo_almacen_con_su_tipo(tmp_path):
    """114:RF-81 — el episodio de la escalera del PIT se guarda en el almacén de los agentes con tipo ``obras_pit``,
    su procedencia y la norma; la misma medida no se repite."""
    almacen = AlmacenEpisodios(tmp_path / 'ep')
    sep = {'fuente': 'pfd', 'empresa': 'empresa_de_prueba', 'huella_fuente': 'a' * 64}
    eleccion = {'elegida': 'transformador', 'tabla': [{'nombre': 'transformador', 'factible': True,
                                                      'escalones': ['transformador'], 'valor_presente': 1.0}]}
    ep = episodio_de_obras_pit(eleccion, area='AD99', anio=2030, separacion=sep, origen='pit_aprobado',
                               norma={'citas': ['normativa:SINT-NORMA#pit.tasa_actualizacion']}, instante='2026-12-03T00:00:00+00:00')
    assert ep['tipo'] == 'obras_pit' and ep['procedencia']['origen'] == 'pit_aprobado'
    assert almacen.guardar(ep) is True
    otra = episodio_de_obras_pit(eleccion, area='AD99', anio=2030, separacion=sep, origen='pit_aprobado',
                                 instante='2026-12-03T00:00:09+00:00')
    assert almacen.guardar(otra) is False
    assert [e['tipo'] for e in almacen.episodios(tipo='obras_pit')] == ['obras_pit']
    with pytest.raises(CoordinacionError):
        almacen.guardar({**ep, 'tipo': 'desconocido'})


def test_114_rf68_regla_remitida_en_la_metodologia_del_vad(tmp_path):
    """114:RF-68 — la tasa del VAD remite a la del PIT (``mismas_que``): la metodología da el valor y cita a las dos."""
    reglas = reglas_base() + [regla('vad.tasa_actualizacion', {'mismas_que': 'pit.tasa_actualizacion'})]
    met = metodologia(registro(tmp_path, reglas), 'vad')
    c = met.reglas['tasa_actualizacion']
    assert c.valor == 0.11 and c.principal == 'pit.tasa_actualizacion' and c.clave == 'vad.tasa_actualizacion'
