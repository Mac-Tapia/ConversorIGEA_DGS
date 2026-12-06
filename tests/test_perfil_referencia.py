"""Los valores fijos de criterio de empresa pasan al perfil de referencia (spec 086, RF-174 a RF-182).

Hasta el 2026-12-05 el código traía, como valores por defecto, los bancos de 300 kvar en 10 kV y 450 kvar en 22,9 kV,
las tres secciones AAAC de refuerzo, el 3 % de crecimiento anual y los criterios de la SET nueva (horizonte, márgenes,
umbral de potencia y radio de zona). Eran convenciones de la empresa de prueba (constitución P13): otra distribuidora
las recibía sin saberlo. Ahora viven en ``config/perfiles/referencia.json``; lo normativo sale de la norma, citada, y lo
demás, si falta, detiene el flujo con la clave que hay que dar.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
REFERENCIA = RAIZ / 'config' / 'perfiles' / 'referencia.json'

#: Lo que el código suponía antes de la 086:RF-174 (perfil_empresa.py de e7f2ca65): la foto contra la que se compara.
ANTES_PLANEAMIENTO = {
    'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100},
    'escalera': {'cumplimiento': 0.95, 'sorteos': 200, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0,
                 'max_variantes': 150},
    'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'horizonte_set_anios': 5, 'factor_seguridad_set': 1.0,
                      'factor_seguridad_set_sin_tasa': 1.25, 'set_nueva_desde_kw': 10000, 'radio_zona_set_km': 10},
}
ANTES_BANCOS = {10.0: 300.0, 22.9: 450.0}
ANTES_SECCIONES = ('AA05003D', 'AA12003D', 'AA24003D')
ANTES_TASA_CRECIMIENTO = 0.03
#: Las claves de empresa que ya no tienen valor en el código.
CRITERIOS_DE_EMPRESA = (
    'calibracion.bancos_kvar_por_tension', 'escalera.secciones_normalizadas', 'planificacion.crecimiento_demanda_anual',
    'planificacion.horizonte_set_anios', 'planificacion.factor_seguridad_set', 'planificacion.factor_seguridad_set_sin_tasa',
    'planificacion.set_nueva_desde_kw', 'planificacion.radio_zona_set_km')
NORMATIVOS = ('estudios.tension_min_pu', 'estudios.tension_max_pu', 'estudios.cargabilidad_max_pct',
              'planificacion.tasa_regulada', 'planificacion.vida_util_anios')


def _valor(datos, ruta):
    for parte in ruta.split('.'):
        datos = (datos or {}).get(parte)
    return datos


@pytest.fixture
def con_referencia(tmp_path, monkeypatch):
    """El perfil activo hereda el de referencia, como lo haría una empresa que lo adopta."""
    from convertersmartgrid.dominio.perfil_empresa import VARIABLE_RUTA

    activo = tmp_path / 'perfil_empresa.json'
    activo.write_text('{"perfil": "referencia"}', encoding='utf-8')
    monkeypatch.setenv(VARIABLE_RUTA, str(activo))
    return activo


# --------------------------------------------------------------------------- RF-174, RF-175
def test_el_perfil_de_referencia_trae_cada_criterio_con_su_origen():
    """086:RF-174 — cada criterio movido está en el perfil de referencia, con un comentario que dice de dónde sale."""
    datos = json.loads(REFERENCIA.read_text(encoding='utf-8'))
    for ruta in CRITERIOS_DE_EMPRESA + NORMATIVOS:
        assert _valor(datos, ruta) is not None, ruta
        origen = datos.get(f'_origen_{ruta}', '')
        assert origen.startswith(('Empresa', 'Norma')), ruta
    for ruta in NORMATIVOS:
        assert datos[f'_origen_{ruta}'].startswith('Norma'), ruta
    for ruta in CRITERIOS_DE_EMPRESA:
        assert datos[f'_origen_{ruta}'].startswith('Empresa'), ruta


def test_el_perfil_de_referencia_se_valida_con_el_esquema():
    """086:RF-175 — sin errores ni claves desconocidas; y el esquema marca cada criterio como de norma (con su cita) o de
    empresa (sin valor)."""
    from convertersmartgrid.adaptadores.perfil_esquema import validar_fichero
    from convertersmartgrid.dominio.perfil_empresa import criterios_del_esquema

    r = validar_fichero(nombre='referencia')
    assert r.errores == [] and r.desconocidas == []
    criterios = criterios_del_esquema()
    assert set(CRITERIOS_DE_EMPRESA + NORMATIVOS) <= set(criterios)
    for ruta in NORMATIVOS:
        assert criterios[ruta]['norma'] and criterios[ruta]['cita'], ruta
    for ruta in CRITERIOS_DE_EMPRESA:
        assert criterios[ruta]['norma'] is None, ruta


def test_el_codigo_no_trae_los_valores_de_la_empresa():
    """086:RF-174 — ni constantes ni literales: los valores salen del perfil."""
    from convertersmartgrid.dominio import perfil_empresa as pe

    for nombre in ('BANCOS_KVAR_DE_REFERENCIA', 'SECCIONES_DE_REFERENCIA', 'TASA_CRECIMIENTO_DE_REFERENCIA'):
        assert not hasattr(pe, nombre), nombre
    for clave in ('horizonte_set_anios', 'factor_seguridad_set', 'set_nueva_desde_kw', 'radio_zona_set_km'):
        assert all(clave not in s for s in pe.PLANEAMIENTO_DE_REFERENCIA.values()), clave
    modelo = (RAIZ / 'src' / 'convertersmartgrid' / 'dominio' / 'model.py').read_text(encoding='utf-8')
    assert '300.0 if math.isclose' not in modelo and '450.0 if math.isclose' not in modelo


# --------------------------------------------------------------------------- RF-176
def test_sin_perfil_lo_normativo_sale_de_la_norma_y_se_cita():
    """086:RF-176 — la banda de tensión, la cargabilidad, la tasa y la vida útil, de su norma, y el aviso la nombra."""
    from convertersmartgrid.dominio.perfil_empresa import completar_planeamiento

    perfil, avisos = completar_planeamiento({})
    for ruta in NORMATIVOS:
        seccion, clave = ruta.split('.')
        assert perfil[seccion][clave] == ANTES_PLANEAMIENTO[seccion][clave], ruta
    texto = ' '.join(avisos)
    assert 'NTCSE' in texto and 'art. 79' in texto and '30 años' in texto
    for clave in ('set_nueva_desde_kw', 'radio_zona_set_km', 'factor_seguridad_set', 'crecimiento_demanda_anual'):
        assert clave not in perfil['planificacion'], clave


def test_lo_propio_de_la_empresa_no_se_pisa():
    """086:RF-176 — la norma solo completa lo que el perfil no da."""
    from convertersmartgrid.dominio.perfil_empresa import completar_planeamiento

    perfil, avisos = completar_planeamiento({'estudios': {'tension_min_pu': 0.9}, 'planificacion': {'tasa_regulada': 0.1}})
    assert perfil['estudios']['tension_min_pu'] == 0.9 and perfil['planificacion']['tasa_regulada'] == 0.1
    assert not any('tension_min_pu' in a for a in avisos)


# --------------------------------------------------------------------------- RF-177
@pytest.mark.parametrize('ruta', CRITERIOS_DE_EMPRESA)
def test_sin_la_clave_de_empresa_el_flujo_se_detiene_y_la_nombra(ruta):
    """086:RF-177 — el error dice qué clave falta y dónde ponerla; no se supone ningún valor."""
    from convertersmartgrid.dominio.perfil_empresa import PerfilClaveFaltante, PerfilError, exigir_del_perfil

    with pytest.raises(PerfilClaveFaltante) as exc:
        exigir_del_perfil({}, ruta)
    assert isinstance(exc.value, PerfilError) and exc.value.clave == ruta
    texto = str(exc.value)
    assert f'«{ruta}»' in texto and 'perfil_empresa.json' in texto and 'Perfil de la empresa' in texto
    assert '"perfil": "referencia"' in texto


def test_la_escalera_sin_crecimiento_se_detiene_con_la_clave():
    """086:RF-177 — antes tomaba el 3 % y un margen de 1,25 sin decirlo; ahora el paso que los usa pide la clave."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.dominio.perfil_empresa import PerfilClaveFaltante, completar_planeamiento

    p = eo.parametros(completar_planeamiento({})[0])
    with pytest.raises(PerfilClaveFaltante, match='planificacion.crecimiento_demanda_anual'):
        p.tasa_largo_plazo
    with pytest.raises(PerfilClaveFaltante, match='planificacion.factor_seguridad_set_sin_tasa'):
        p.factor_sin_tasa
    with pytest.raises(PerfilClaveFaltante, match='planificacion.crecimiento_demanda_anual'):
        eo.plan_de_horizonte('F1', p.tasa_largo_plazo, p)


def test_la_set_nueva_sin_horizonte_ni_vida_propia_se_detiene():
    """086:RF-177 — el horizonte de la SET es de la empresa; la vida útil de la norma no lo sustituye en silencio."""
    from convertersmartgrid.aplicacion import set_nueva as sn
    from convertersmartgrid.dominio.perfil_empresa import PerfilClaveFaltante, completar_planeamiento

    perfil = completar_planeamiento({'planificacion': {'factor_seguridad_set': 1.0}})[0]
    with pytest.raises(PerfilClaveFaltante, match='planificacion.horizonte_set_anios'):
        sn.parametros(perfil)
    # Con la vida útil propia de la empresa, el horizonte cae en ella, como antes.
    propio = completar_planeamiento({'planificacion': {'factor_seguridad_set': 1.0, 'vida_util_anios': 20}})[0]
    assert sn.parametros(propio).anios == 20


def test_sin_tasa_de_ningun_alimentador_ni_del_perfil_se_detiene():
    """086:RF-177 — 042:RF-41 completaba con el 3 %; ahora con el perfil o con la clave que falta."""
    from convertersmartgrid.aplicacion import set_nueva as sn
    from convertersmartgrid.dominio.perfil_empresa import PerfilClaveFaltante

    assert sn.tasas_completas({'A': 0.02, 'B': None}, None)[0] == {'A': 0.02, 'B': 0.02}
    assert sn.tasas_completas({'A': None}, 0.04)[0] == {'A': 0.04}
    with pytest.raises(PerfilClaveFaltante, match='planificacion.crecimiento_demanda_anual'):
        sn.tasas_completas({'A': None}, None)


# --------------------------------------------------------------------------- RF-178
def test_con_el_perfil_de_referencia_el_planeamiento_es_el_de_antes(con_referencia):
    """086:RF-178 — mismos valores que los fijos de antes, clave por clave."""
    from convertersmartgrid.dominio.perfil_empresa import (bancos_kvar_por_tension, completar_planeamiento, datos_perfil,
                                                           exigir_del_perfil)

    perfil, _ = completar_planeamiento(datos_perfil())
    for seccion, claves in ANTES_PLANEAMIENTO.items():
        for clave, valor in claves.items():
            assert perfil[seccion][clave] == valor, f'{seccion}.{clave}'
    assert bancos_kvar_por_tension(perfil) == ANTES_BANCOS
    assert tuple(exigir_del_perfil(perfil, 'escalera.secciones_normalizadas')) == ANTES_SECCIONES
    assert exigir_del_perfil(perfil, 'planificacion.crecimiento_demanda_anual') == ANTES_TASA_CRECIMIENTO


def test_con_el_perfil_de_referencia_la_escalera_y_la_set_son_las_de_antes(con_referencia):
    """086:RF-178 — los parámetros de la escalera y de la SET nueva, iguales a los que daban los valores fijos."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.aplicacion import set_nueva as sn
    from convertersmartgrid.adaptadores.proyeccion_anual import tasa_de_largo_plazo
    from convertersmartgrid.dominio.perfil_empresa import completar_planeamiento, datos_perfil

    ahora = completar_planeamiento(datos_perfil())[0]
    antes = {s: dict(v) for s, v in ANTES_PLANEAMIENTO.items()}
    antes['planificacion'].update(crecimiento_demanda_anual=ANTES_TASA_CRECIMIENTO,
                                  modulos_pit={'hoja': '', 'fila_cabecera_contiene': '', 'columnas': {}})
    antes['escalera']['secciones_normalizadas'] = list(ANTES_SECCIONES)
    p_ahora, p_antes = eo.parametros(ahora), eo.parametros(antes)
    assert p_ahora == p_antes
    assert p_ahora.tasa_largo_plazo == ANTES_TASA_CRECIMIENTO and p_ahora.factor_sin_tasa == 1.25
    assert sn.parametros(ahora) == sn.parametros(antes)
    assert sn.parametros(ahora).anios == 5
    assert tasa_de_largo_plazo() == ANTES_TASA_CRECIMIENTO


def test_con_el_perfil_de_referencia_el_dgs_completa_los_bancos_como_antes(con_referencia, tmp_path):
    """086:RF-178 — el banco sin capacidad sale con 300 kvar en 10 kV y 450 en 22,9 kV, byte a byte como antes."""
    from convertersmartgrid.adaptadores.dgs import write_dgs
    from convertersmartgrid.adaptadores.validate import parse_dgs
    from convertersmartgrid.dominio.model import CapacitorBank, FeederModel, Node

    for kv, total in ((10.0, '0.3'), (22.9, '0.45')):
        model = FeederModel(name='F', network_id='NET_F', nominal_kv=kv, source_node='N1', nodes={'N1': Node('N1', 0, 0)},
                            lines=[], loads=[], devices=[], line_types={},
                            capacitors=[CapacitorBank('BC', 'N1', 'NET_F', 'F', 'ABC', None, 1, None, None, True,
                                                      issues=('MISSING_CAPACITOR_CAPACITY',))])
        manifest = write_dgs(model, tmp_path / f'F{kv}.dgs')
        fila = parse_dgs(tmp_path / f'F{kv}.dgs')['ElmShnt']['rows_dict'][0]
        assert fila['qtotn'] == total, kv
        assert manifest.capacitor_banks[0]['capacity_origin'] == 'catalog_voltage'


def test_la_tolerancia_de_tension_del_catalogo_es_la_de_antes():
    """086:RF-178 — ±0,15 kV en 10 kV y ±0,2 kV en 22,9 kV, como los dos literales de antes."""
    from convertersmartgrid.dominio.model import CapacitorBank, resolve_capacitor_capacity

    banco = CapacitorBank('BC', 'N', 'R', 'F', 'ABC', None, 1, None, None, True)
    casos = {10.1: 300.0, 9.9: 300.0, 10.3: None, 22.75: 450.0, 23.05: 450.0, 23.2: None, 13.2: None}
    for kv, esperado in casos.items():
        assert resolve_capacitor_capacity(banco, kv, ANTES_BANCOS).total_kvar == esperado, kv


# --------------------------------------------------------------------------- RF-179
def test_sin_tamano_de_banco_el_banco_no_se_completa_y_el_aviso_nombra_la_clave(tmp_path):
    """086:RF-179 — sin perfil, el banco sin capacidad no se inventa: queda fuera del DGS y su aviso dice qué dar."""
    from convertersmartgrid.adaptadores.dgs import write_dgs
    from convertersmartgrid.dominio.model import CapacitorBank, FeederModel, Node

    model = FeederModel(name='F', network_id='NET_F', nominal_kv=10.0, source_node='N1', nodes={'N1': Node('N1', 0, 0)},
                        lines=[], loads=[], devices=[], line_types={},
                        capacitors=[CapacitorBank('BC', 'N1', 'NET_F', 'F', 'ABC', None, 1, None, None, True,
                                                  issues=('MISSING_CAPACITOR_CAPACITY',))])
    manifest = write_dgs(model, tmp_path / 'F.dgs')
    assert manifest.shunt_fids == {}
    aviso = manifest.capacitor_issues[0]
    assert aviso['codes'] == ['MISSING_CAPACITOR_CAPACITY_OUTSIDE_CATALOG']
    assert 'calibracion.bancos_kvar_por_tension' in aviso['message']


# --------------------------------------------------------------------------- RF-180, RF-181
def test_la_web_muestra_cada_criterio_con_su_valor_y_su_origen(con_referencia):
    """086:RF-180 — la pantalla del perfil recibe los criterios, de dónde sale cada uno y lo propio del perfil activo."""
    from convertersmartgrid.presentacion.web import services

    estado = services.perfil_estado()
    criterios = {c['clave']: c for c in estado['criterios']}
    assert set(CRITERIOS_DE_EMPRESA + NORMATIVOS) <= set(criterios)
    assert criterios['planificacion.crecimiento_demanda_anual']['valor'] == ANTES_TASA_CRECIMIENTO
    assert criterios['planificacion.crecimiento_demanda_anual']['origen'] == 'perfil'
    assert criterios['estudios.tension_min_pu']['cita']
    assert estado['propio'] == {'perfil': 'referencia'}


def test_sin_perfil_la_web_dice_que_falta_o_que_es_de_la_norma():
    """086:RF-180 — sin perfil, lo de empresa «falta» y lo normativo enseña la norma."""
    from convertersmartgrid.presentacion.web import services

    criterios = {c['clave']: c for c in services.perfil_estado()['criterios']}
    assert criterios['calibracion.bancos_kvar_por_tension']['origen'] == 'falta'
    assert criterios['calibracion.bancos_kvar_por_tension']['valor'] is None
    assert criterios['estudios.tension_max_pu']['origen'] == 'norma'
    assert criterios['estudios.tension_max_pu']['valor'] == 1.05
    assert 'NTCSE' in criterios['estudios.tension_max_pu']['cita']


def test_editar_un_criterio_desde_la_web_lo_guarda_validado(con_referencia):
    """086:RF-181 — lo editado se guarda en el perfil activo con la validación de siempre; un valor imposible no se guarda."""
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.services import UserError

    # Lo que sube la pantalla: el perfil propio con solo la clave cambiada; lo demás de la sección se sigue heredando.
    nuevo = {'perfil': 'referencia', 'planificacion': {'crecimiento_demanda_anual': 0.05}}
    estado = services.perfil_guardar(json.dumps(nuevo).encode())
    criterios = {c['clave']: c for c in estado['criterios']}
    assert criterios['planificacion.crecimiento_demanda_anual']['valor'] == 0.05
    sigue = criterios['planificacion.set_nueva_desde_kw']
    assert (sigue['valor'], sigue['origen']) == (10000, 'perfil'), 'la sección completa la heredada clave a clave'
    assert estado['propio'] == nuevo
    malo = {'perfil': 'referencia', 'calibracion': {'bancos_kvar_por_tension': {'10': -1}}}
    with pytest.raises(UserError):
        services.perfil_guardar(json.dumps(malo).encode())
    assert json.loads(con_referencia.read_text(encoding='utf-8'))['planificacion']['crecimiento_demanda_anual'] == 0.05


def test_la_pantalla_del_perfil_edita_los_criterios():
    """086:RF-180, 086:RF-181 — la misma pantalla «Perfil de la empresa», no otra."""
    panel = (RAIZ / 'frontend' / 'src' / 'features' / 'conversion' / 'PerfilEmpresa.tsx').read_text(encoding='utf-8')
    assert 'estado.criterios' in panel and 'perfilConCriterios' in panel
    assert not list((RAIZ / 'frontend' / 'src').rglob('*CriteriosPerfil*'))


# --------------------------------------------------------------------------- RF-182
def test_el_perfil_de_referencia_se_entrega():
    """086:RF-182 — va en el paquete con la plantilla y el ficticio."""
    entrega = json.loads((RAIZ / 'config' / 'entrega.json').read_text(encoding='utf-8'))
    assert 'config/perfiles/referencia.json' in entrega['incluir']
