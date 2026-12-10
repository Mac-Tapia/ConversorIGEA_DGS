"""Spec 114, T54 (RF-120): las carteras de los agentes pasan por los módulos normados y sus cifras se recalculan; al VNR,
solo avisos. Redes, catálogo, registro y costos sintéticos: ningún dato de una empresa."""
from __future__ import annotations

import json

import pytest
from datos_norma import DECLARACION, registro, tablas
from datos_pit import perfil_a

from convertersmartgrid.adaptadores import madrl_modulos as mm
from convertersmartgrid.adaptadores.madrl_anios import (
    EntornoAnios,
    escalera_por_anios,
    unir_redes,
)
from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import ParametrosAgente, red_sintetica
from convertersmartgrid.adaptadores.pit.alternativas import evaluar
from convertersmartgrid.adaptadores.pit.diagnostico import agregar_demanda
from convertersmartgrid.aplicacion.modulos_estandar import (
    cambio_pit,
    catalogo_de_obras,
    costear_obras,
)
from convertersmartgrid.aplicacion.pide_economia import Candidata, Evaluacion
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
from convertersmartgrid.dominio import util
from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir
from convertersmartgrid.dominio.registro_normativo import cargar_registro

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=5)
P = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, paso_consigna_pu=0.01)
ANIOS = [2026, 2027, 2028]
FORMULA = ('(aVNR0 + OyM0 + suma(n, aDVNR / (1 + i) ** (n - 1) + DOyM / 2)) / '
           '(POT0 + suma(n, DPOT / (1 + i) ** (n - 1)))')


def _cartera():
    u = unir_redes({'empA': red_sintetica(3, sistemas=1, sets=2, alimentadores=2, barras=6, carga_mw=0.3)})
    codigos = [c for por in u.codigos.values() for c in por.values()]
    e = EntornoAnios(u.grafo, P, ANIOS, factores={c: {2027: 1.3, 2028: 1.35} for c in codigos},
                     estructura=u.estructura, pasos_por_anio=3)
    escalera_por_anios(e)
    return mm.cartera_del_agente(e)


def _registro_vad(tmp_path, nombre='vad', tasa=0.25, vida=10):
    reglas = [{'clave': c, 'valor': v, 'cita_literal': f'«{c}»', 'lineas': '1'} for c, v in (
        ('vad.frc', round(util.frc(tasa, vida), 6)), ('vad.vida_util_anios', vida), ('vad.tasa_actualizacion', tasa),
        ('vad.pide.anios', 4), ('vad.formula.pide_ajustado', FORMULA))]
    datos = {'esquema': 'registro_normativo_v1', 'normas': [{
        'acto': 'tdr-sintetico', 'titulo': 'TdR sintético', 'estado_juridico': 'vigente_comprobada', 'sha256': 'c' * 64,
        'vigencia_desde': '2001-01-01', 'reglas': reglas}]}
    ruta = tmp_path / nombre / 'tdr.json'
    ruta.parent.mkdir()
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    return cargar_registro(ruta.parent)


def test_114_rf120_el_vad_recalcula_la_cartera_con_el_modulo_estandar(tmp_path):
    """114:RF-120 (T54) — la cartera del agente entra al VAD con el costo del módulo estándar de cada clase y su año de
    servicio, no con la cifra del agente; la anualidad la da el registro; la clase sin módulo queda como hueco."""
    cartera = _cartera()
    assert cartera and all(x['del_agente']['costo'] > 0 for x in cartera)
    cat = catalogo_de_obras({'banco': DECLARACION['banco']}, tablas())
    r = mm.al_vad(_registro_vad(tmp_path), cartera, cat, anio_base=2026, anios=4)
    bancos = [x for x in cartera if x['tipo'] == 'banco']
    esperado = costear_obras(cat, [('banco', x['cantidad']) for x in bancos])
    assert sum(o.costo for o in r['obras'] if o.costo is not None) == pytest.approx(
        sum(float(v['costo']) for v in esperado['valorados']))
    assert all(o.costo != x['del_agente']['costo'] for o, x in zip(r['obras'], cartera))
    assert {o.anio_entrada for o in r['obras']} == {x['anio_servicio'] - 2026 for x in cartera}
    assert r['anualidad'].anualidad[0] == 0.0 and max(r['anualidad'].anualidad) > 0
    assert any('descartadas' in a for a in r['avisos'])
    sin_modulo = mm.al_vad(_registro_vad(tmp_path, 'vad_b'), cartera,
                           catalogo_de_obras({}, tablas()), anio_base=2026, anios=4)
    assert all(o.costo is None for o in sin_modulo['obras'])
    assert any('hueco' in a for a in sin_modulo['avisos'])


def test_114_rf120_el_pit_evalua_la_alternativa_del_agente_sin_sus_cifras(tmp_path):
    """114:RF-120 (T54) — una alternativa del agente con su propia inversión pasa por ``pit.alternativas.evaluar``: la
    inversión es la del PIT para la misma obra, y la cifra del agente se quita y se dice."""
    reg = registro(tmp_path)
    cat = catalogo_de_obras(DECLARACION, tablas())
    caso = perfil_a(19)
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    demanda = agregar_demanda(area, red, caso['proyeccion'])
    t = next(e for e in red.de_tipo('trafo2'))
    limpia = {'nombre': 'agente', 'cambios': [cambio_pit(cat, 'transformador', {**t, 'id': f'{t["id"]}-b'})]}
    # El ``costo`` del cambio es el módulo oficial (se queda); las cifras del agente, fuera y dicho cada una.
    con_cifras = {**limpia, 'inversion': 1.0, 'cambios': [{**limpia['cambios'][0], 'inversion': 1.0,
                                                           'costo': {**limpia['cambios'][0]['costo'], 'precio': 9.0}}]}
    r = mm.al_pit(red, [con_cifras], demanda, caso['anios'], reg, tablas())
    referencia = evaluar(red, [limpia], demanda, caso['anios'], reg, tablas())
    assert r['comparacion'].alternativas[0].inversion == referencia.alternativas[0].inversion
    assert len(r['avisos']) == 3 and all('descartada' in a for a in r['avisos'])
    assert any(a.endswith('cambios.0.costo.precio') for a in r['avisos'])
    with pytest.raises(mm.MadrlModulosError, match='nombre'):
        mm.al_pit(red, [{'cambios': []}], demanda, caso['anios'], reg, tablas())


def test_114_rf120_el_pide_ordena_las_del_agente_con_sus_criterios():
    """114:RF-120 (T54, con RF-126) — las obras del agente se ordenan con los criterios de selección del PIDE."""
    def cand(codigo, alternativa, ci, cumple=True):
        ind = {'costo_kw': ci / 100.0, 'costo_kwh': None, 'costo_usuario': ci / 10.0, 'costo_km': None}
        return Candidata(codigo, alternativa, 'P1', cumple, Evaluacion(ci, {'completo': True}, None, ind))

    r = mm.al_pide([cand('A', 'bancos', 100.0), cand('B', 'cambio_seccion', 400.0)], {'P1': 'A'}, {})
    assert r['modulo'] == 'pide' and r['por_problema']['P1']['valor'] == 1.0


def test_114_rf120_el_vnr_solo_recibe_avisos_sin_costos():
    """114:RF-120 (T54) — al VNR va un aviso por obra propuesta, sin ninguna cifra de dinero."""
    cartera = _cartera()
    avisos = mm.avisos_al_vnr(cartera)
    assert len(avisos) == len(cartera) and all(a['modulo'] == 'vnr' and a['tipo'] == 'aviso' for a in avisos)
    assert all(not (set(a) & mm.CLAVES_DE_DINERO) for a in avisos)
    limpia, quitadas = mm.sin_cifras_del_agente({'a': [{'costo': 1, 'b': {'VNR': 2, 'x': 3}}]})
    assert limpia == {'a': [{'b': {'x': 3}}]} and quitadas == ['a.0.costo', 'a.0.b.VNR']


def test_114_rf118_rf120_por_anios_en_el_arnes_la_cartera_llega_al_pide_y_al_vnr(tmp_path):
    """114:RF-115, 114:RF-118, 114:RF-120, 114:RF-116 — cada política juega por años en el arnés de hilos, con su
    registro, junto a la escalera; su cartera llega al PIDE (con los criterios de selección, si hay candidatas de su
    alimentador y alternativa) y al VNR solo como aviso. Retomar no repite el episodio y da la misma cartera. Sin costos,
    la recompensa vectorial no se calcula y se dice; con costos que faltan, dice cuáles."""
    from convertersmartgrid.adaptadores.arnes_agentes import ReglaComoPolitica, leer_registro
    from convertersmartgrid.aplicacion.escalera_optima import ALTERNATIVA

    u = unir_redes({'empA': red_sintetica(3, sistemas=1, sets=2, alimentadores=2, barras=6, carga_mw=0.3)})
    codigos = [c for por in u.codigos.values() for c in por.values()]

    def crear():
        return EntornoAnios(u.grafo, P, ANIOS, factores={c: {2027: 1.3, 2028: 1.35} for c in codigos},
                            estructura=u.estructura, pasos_por_anio=3)

    nada = ReglaComoPolitica('nada', lambda _a, _o, _m: 0)
    r = mm.evaluar_por_anios(tmp_path / 'arnes', crear, {'nada': nada}, semilla=3, carpeta_frente=tmp_path)
    assert set(r['por_politica']) == {'escalera', 'nada'}
    esc = r['por_politica']['escalera']
    cartera = esc['modulos']['cartera']
    assert cartera and len(esc['modulos']['vnr']) == len(cartera)
    assert r['por_politica']['nada']['modulos']['cartera'] == []
    assert len(leer_registro(tmp_path / 'arnes' / 'anios_escalera.jsonl')) == 1
    assert any('sin los costos' in a for a in r['avisos'])
    primera = cartera[0]
    codigo = primera['agente'].split(':', 1)[1]
    ind = {'costo_kw': 1.0, 'costo_kwh': None, 'costo_usuario': 10.0, 'costo_km': None}
    candidatas = [Candidata('C1', ALTERNATIVA[primera['escalon']], f'{codigo}:caida_de_tension', True,
                            Evaluacion(100.0, {'completo': True}, None, ind))]
    otra = mm.evaluar_por_anios(tmp_path / 'arnes', crear, {'nada': nada}, semilla=3, candidatas=candidatas)
    assert len(leer_registro(tmp_path / 'arnes' / 'anios_escalera.jsonl')) == 1, 'retomar no repite el episodio'
    assert otra['por_politica']['escalera']['modulos']['cartera'] == cartera
    pide = otra['por_politica']['escalera']['modulos']['pide']
    assert pide['por_problema'][f'{codigo}:caida_de_tension']['elegida_agente'] == 'C1'
    assert candidatas[0].puntaje == 0.0, 'priorizar anota en copias, no en las candidatas del PIDE'
    falta = mm.evaluar_por_anios(tmp_path / 'arnes_b', crear, {}, semilla=3,
                                 recompensa={'costos': {}, 'precios': {'moneda': 'USD'}, 'tasa': 0.12,
                                             'coym_pct': None, 'horas_perdidas': None})
    fila = falta['por_politica']['escalera']
    assert fila['recompensa'] is None and 'falta' in fila['avisos'][0]


def test_114_rf120_el_pide_de_la_web_lleva_la_cartera_del_agente_en_sombra(tmp_path, monkeypatch):
    """114:RF-120, 114:RF-115, 114:RF-7 — el PIDE de la web llama, tras el diagnóstico, a la cartera del agente
    (``services.PROPUESTA_DEL_AGENTE_EN_EL_PIDE``, que apunta la API del agente): la política MASAC instalada juega los
    años de la proyección aceptada y su cartera llega a los módulos, sin aplicar nada. Sin política o sin proyección se
    dice y el PIDE sigue."""
    import inspect
    from dataclasses import asdict
    from types import SimpleNamespace

    pytest.importorskip('torch')
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, jerarquia
    from convertersmartgrid.adaptadores.masac_politica import MASAC, ConfigMASAC, guardar_masac
    from convertersmartgrid.presentacion.web import agente_sombra, services
    from convertersmartgrid.presentacion.web.agente_sombra_api import registrar_rutas_agente

    monkeypatch.setenv('CSG_AGENTE_DATA', str(tmp_path / 'agente'))
    registrar_rutas_agente(SimpleNamespace(post=lambda *a, **k: (lambda f: f), get=lambda *a, **k: (lambda f: f)),
                           ws_or_404=None, submit=None)
    assert agente_sombra.cartera_del_agente_en_el_pide in services.PROPUESTA_DEL_AGENTE_EN_EL_PIDE
    assert 'for proponer in PROPUESTA_DEL_AGENTE_EN_EL_PIDE' in inspect.getsource(services.pide_ejecutar)
    grafo = red_sintetica(3, sistemas=1, sets=1, alimentadores=2, barras=6, carga_mw=0.3)
    codigos = [ag.codigo for ag in jerarquia(grafo).values() if ag.nivel == 'alimentador']
    demanda = SimpleNamespace(periodo=2, por_alimentador={c: {} for c in codigos},
                              factor=lambda _c, k: 1.2 ** k)
    monkeypatch.setattr(agente_sombra, 'red_del_proyecto', lambda _p, caso, _f: grafo)
    monkeypatch.setattr(agente_sombra, 'demanda_del_proyecto', lambda _ws, _p, _log: demanda)
    log: list[str] = []
    ctx = SimpleNamespace(log=log.append, check_cancel=lambda: None)
    assert agente_sombra.cartera_del_agente_en_el_pide(None, ctx, 'P', codigos, [], {}) is None
    assert 'no hay política MASAC instalada' in log[-1]
    guardar_masac(agente_sombra.carpeta_politica_masac(), MASAC.para(EntornoAgente(grafo, P), ConfigMASAC(semilla=1)),
                  parametros=asdict(P))
    log.clear()
    r = agente_sombra.cartera_del_agente_en_el_pide(None, ctx, 'P', codigos, [], {})
    assert r is not None, log
    assert r['aplicada'] is False and len(r['anios']) == 3 and len(r['vnr']) == len(r['cartera'])
    assert any('sin candidatas del diagnóstico' in a for a in r['avisos'])
    assert any('No se aplicó nada' in m for m in log)
    monkeypatch.setattr(agente_sombra, 'demanda_del_proyecto', lambda _ws, _p, _log: None)
    assert agente_sombra.cartera_del_agente_en_el_pide(None, ctx, 'P', codigos, [], {}) is None
    assert 'sin la proyección aceptada' in log[-1]
