"""114 T43 (RF-69, RF-70): los criterios del N-1 y las lecciones de los Informes Técnicos 595 a 601-2026-GRT son reglas
citadas de la biblioteca normativa (``config/normativa``), nunca constantes del código, y el N-1 del motor abierto los
usa.

El registro real se lee de la biblioteca de la entrega; los huecos, con un registro sintético (``datos_norma``) sin las
reglas. La red es la sintética de ``masac_entorno.red_sintetica``: datos inventados, ningún nombre de distribuidora."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from datos_norma import regla, reglas_base, registro

from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import red_sintetica
from convertersmartgrid.adaptadores.n1_motor_abierto import EstudioN1Abierto, estudio_n1
from convertersmartgrid.aplicacion.asistente.corpus_normativo import biblioteca
from convertersmartgrid.dominio.metodologia_entregables import (
    PREFIJO_LECCIONES,
    R_AREA15,
    R_N1_REFERENCIA,
    criterios_n1,
    lecciones_osinergmin,
)

REPO = Path(__file__).resolve().parents[1]
FICHERO = REPO / 'config' / 'normativa' / 'rcd_217_2013_criterios_n1.json'
#: Los cuatro pronunciamientos de Osinergmin de los que salen las lecciones (114 T43).
INFORMES = ('IT 595-2026-GRT', 'IT 597-2026-GRT', 'IT 599-2026-GRT', 'IT 601-2026-GRT')
P = ParametrosObras(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0, banco_mvar=0.3,
                    costo_banco=1.0)


@pytest.fixture(scope='module')
def real():
    return biblioteca(REPO)


def _red():
    return red_sintetica(1, carga_mw=0.3, sistemas=1, sets=1, alimentadores=2, barras=6)


# ------------------------------------------------------------------ las reglas, citadas en la biblioteca
def test_114_rf69_criterios_y_lecciones_son_reglas_citadas_del_registro():
    """114:RF-69 (T43): cada lección y la referencia N-1 llevan su acto, página, líneas y cita literal; los cuatro
    informes técnicos están con su huella y nunca obligan (``solo_referencia``)."""
    datos = json.loads(FICHERO.read_text(encoding='utf-8'))
    normas = {n['acto']: n for n in datos['normas']}
    assert set(INFORMES) <= set(normas)
    for acto in INFORMES:
        n = normas[acto]
        assert n['solo_referencia'] and len(n['sha256']) == 64 and n['url'].startswith('https://')
    claves = []
    for n in normas.values():
        for r in n['reglas']:
            assert r['cita_literal'].strip() and r['pagina'] and r.get('lineas'), r['clave']
            claves.append(r['clave'])
    assert R_N1_REFERENCIA in claves
    assert sum(c.startswith(PREFIJO_LECCIONES) for c in claves) >= len(INFORMES)


def test_114_rf69_lecciones_de_osinergmin_con_su_fuente(real):
    """114:RF-69: las lecciones se leen de la biblioteca, cada una con su informe y su fuente; las del N-1 son las que
    dicen aplicarse al N-1."""
    todas = lecciones_osinergmin(real)
    assert {x['acto'] for x in todas} == set(INFORMES)
    for x in todas:
        assert x['leccion'] and x['comprobacion'] and x['pagina'] and x['fuente'].endswith('#' + x['clave'])
    n1 = lecciones_osinergmin(real, aplica_a='n1')
    assert n1 and all('n1' in x['aplica_a'] for x in n1) and len(n1) < len(todas)


# ------------------------------------------------------------------ los criterios del N-1
def test_114_rf70_area15_da_los_limites_de_emergencia_de_la_norma(real):
    """114:RF-70: en el Área 15, el rango de emergencia de la RM 129-2009 para su tramo de kV y las sobrecargas no
    permitidas (100 %); obliga, sin rótulo, con la demanda desde la que se exige la redundancia."""
    c = criterios_n1(real, 60.0, area15=True)
    assert (c.origen, c.tension_min_pu, c.cargabilidad_max_pct) == ('norma', 0.9, 100.0)
    assert c.tension_max_pu is not None and c.completos and c.rotulo == '' and c.huecos == ()
    assert c.demanda_min_mw == 30.0
    assert any(f.endswith('#' + R_AREA15) for f in c.fuentes())
    assert all('n1' in x['aplica_a'] for x in c.lecciones) and c.lecciones


def test_114_rf70_fuera_del_area15_la_referencia_rotulada_no_obliga(real):
    """114:RF-70: fuera del Área 15 la Norma Tarifas no da rangos ni sobrecarga; la propuesta registrada como
    referencia da ±10 % y 120 %, rotulada con su motivo y sin pasar por norma."""
    c = criterios_n1(real, 60.0)
    assert c.origen == 'referencia' and c.completos
    assert (c.tension_min_pu, c.tension_max_pu, c.cargabilidad_max_pct) == pytest.approx((0.9, 1.1, 120.0))
    assert c.rotulo.startswith('referencia: ') and 'no norma' in c.rotulo
    assert any(f.endswith('#' + R_N1_REFERENCIA) for f in c.fuentes())


def test_114_rf69_sin_la_regla_el_n1_es_un_hueco_con_nombre(tmp_path):
    """114:RF-69: sin la referencia ni la demanda mínima en la biblioteca no hay valor del código: cada aspecto queda
    como hueco nombrado y los límites, ``None``."""
    reg = registro(tmp_path, [r for r in reglas_base() if r['clave'] != 'pit.n1_demanda_min_mw'])
    c = criterios_n1(reg, 22.9)
    assert c.origen == 'hueco' and not c.completos
    assert (c.tension_min_pu, c.tension_max_pu, c.cargabilidad_max_pct, c.demanda_min_mw) == (None,) * 4
    assert any(R_N1_REFERENCIA in h for h in c.huecos) and any('pit.n1_demanda_min_mw' in h for h in c.huecos)


def test_114_rf69_la_referencia_sintetica_manda_sobre_cualquier_constante(tmp_path):
    """114:RF-69: los números salen de la regla: con otra desviación y otra sobrecarga en el registro, otros límites."""
    reglas = reglas_base() + [regla(R_N1_REFERENCIA, {'tension_desviacion_pu': 0.07, 'sobrecarga_max_pct': 110})]
    c = criterios_n1(registro(tmp_path, reglas), 22.9)
    assert (c.tension_min_pu, c.tension_max_pu, c.cargabilidad_max_pct) == pytest.approx((0.93, 1.07, 110.0))


# ------------------------------------------------------------------ el N-1 los usa
def test_114_rf70_el_n1_del_motor_abierto_mide_con_los_criterios(real):
    """114:RF-70 (T43): con criterios completos, el N-1 se juzga con sus límites de emergencia (no con los del caso
    normal del agente) y el estudio deja los criterios, su origen y sus fuentes en su registro."""
    c = criterios_n1(real, 22.9)
    e = EstudioN1Abierto(_red(), P, criterios=c)
    assert (e.p.tension_min_pu, e.p.tension_max_pu, e.p.cargabilidad_max_pct) == pytest.approx((0.9, 1.1, 120.0))
    d = estudio_n1(_red(), P, criterios=c, ramas=['S0T0F1L4']).como_dict()
    assert d['criterios']['origen'] == 'referencia' and d['criterios']['fuentes'] == list(c.fuentes())
    assert d['criterios']['exigible'] is False   # 3,6 MW, por debajo de los 30 MW de la redundancia


def test_114_rf69_el_n1_con_huecos_no_inventa_limites(tmp_path):
    """114:RF-69: con criterios incompletos el N-1 no rellena nada: mide con los límites declarados del caso y deja
    los huecos nombrados en su registro."""
    c = criterios_n1(registro(tmp_path), 22.9)
    e = EstudioN1Abierto(_red(), P, criterios=c)
    assert e.p == P
    d = e.correr(['S0T0F1L4']).como_dict()
    assert d['criterios']['origen'] == 'hueco' and d['criterios']['huecos']
    assert d['criterios']['limites'] == 'los del caso normal declarados (ParametrosObras)'
