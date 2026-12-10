"""Spec 108, T75 a T77 — los TdR del VAD cubiertos al 100 % (108:RF-122 a RF-145).

Por qué. La matriz de cobertura de los TdR (108:RF-81, 2026-12-08) dejó 119 unidades en «parcial» o «falta»: los
feriados en los plazos del numeral 10, la información de la empresa del numeral 5, los costos unitarios elaborados, el
COyM por actividades del Anexo 7, los Cuadros N° 18 y 24 a 29, la zonificación de los Cuadros N° 10 y 11, las
alternativas a 30 años del Anexo 5, la confiabilidad de la red adaptada, el Anexo 6, los factores del numeral 8, el
Anexo 4 y la acreditación de los pilotos. Cada número de la norma sale del registro real; los datos son de dos empresas
sintéticas («A» y «B»): ninguno de una distribuidora.
"""
from __future__ import annotations

import importlib
import importlib.util
from datetime import date
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion.vad import VadError
from convertersmartgrid.dominio.registro_normativo import cargar_registro, regla_remitida

RAIZ = Path(__file__).resolve().parents[1]
PERIODO = '2026-2030'   # el año previo completo es 2025
ANIO = 2025


def _mod(nombre: str):
    """Lo nuevo de T75 a T77: su ausencia es la falla de la aserción, no un error al importar."""
    completo = f'convertersmartgrid.{nombre}'
    assert importlib.util.find_spec(completo) is not None, f'falta {nombre} (108 T75 a T77)'
    return importlib.import_module(completo)


def _fn(modulo: str, nombre: str):
    m = _mod(modulo)
    assert hasattr(m, nombre), f'falta {modulo}.{nombre} (108 T75 a T77)'
    return getattr(m, nombre)


@pytest.fixture(scope='module')
def reg():
    return cargar_registro(RAIZ / 'config' / 'vad', RAIZ / 'config' / 'normativa')


def _valor(reg, clave):
    return regla_remitida(reg, clave).valor


# ------------------------------------------------------------------------------- RF-122: feriados del numeral 10
def test_108_rf122_los_plazos_del_numeral_10_saltan_los_feriados_de_la_norma(reg):
    """108:RF-122 — el 1 de mayo es feriado (Ley 31822, art. 6 del DL 713): el Informe del grupo 1 se presenta el lunes
    4 de mayo de 2026. Jueves y Viernes Santo salen de la Pascua de cada año; el Definitivo de unas observaciones
    recibidas el viernes 24 de julio de 2026 salta el 28 y 29 de julio y el 6 de agosto."""
    proc = _mod('aplicacion.vad.procedimiento')
    assert hasattr(proc, 'feriados_del_anio'), 'los plazos no conocen los feriados (108:RF-122)'
    assert proc.domingo_de_pascua(2026) == date(2026, 4, 5) and proc.domingo_de_pascua(2027) == date(2027, 3, 28)
    dias, cita = proc.feriados_del_anio(reg, 2026)
    assert {date(2026, 5, 1), date(2026, 4, 2), date(2026, 4, 3), date(2026, 7, 28), date(2026, 12, 25)} <= dias
    assert len(dias) == len(_valor(reg, 'feriados.nacionales')) and 'Ley 31822' in cita
    p = proc.plazos_de_entrega(reg, 1, recepcion_observaciones='2026-07-24')
    assert p['informe'] == '2026-05-04' and 'Ley 31822' in p['nota']
    assert p['definitivo'] == '2026-08-12', p


def test_108_rf122_sin_la_regla_de_feriados_cuenta_de_lunes_a_viernes_y_lo_dice():
    """108:RF-122 — un registro sin ``feriados.nacionales`` no inventa ninguno: cuenta de lunes a viernes y lo dice."""
    proc = _mod('aplicacion.vad.procedimiento')
    assert hasattr(proc, 'feriados_del_anio'), 'los plazos no conocen los feriados (108:RF-122)'
    solo = cargar_registro(RAIZ / 'config' / 'vad')   # los TdR sin la biblioteca de normas nacionales
    assert proc.feriados_del_anio(solo, 2026) == (set(), '')
    p = proc.plazos_de_entrega(solo, 1)
    assert not p['hueco'], p
    assert p['informe'] == '2026-05-01' and p['nota'] == proc.NOTA_DIAS_UTILES


# -------------------------------------------------------------------- RF-123 a RF-125: información de la empresa
def _empresa(suministros: float) -> dict:
    def bloque(filas, **extra):
        return {'fuente': 'sistema comercial de la empresa', 'anio': ANIO, 'filas': filas, **extra}
    return {
        'suministros': suministros, 'inventario_corte': f'{ANIO}-12-31',
        'personal': bloque([{'area': 'Gerencia', 'cargo': 'Gerente', 'funciones': 'dirección', 'plantilla': 1,
                             'costo_anual': 100.0},
                            {'area': 'Operaciones', 'cargo': 'Técnico', 'funciones': 'OyM', 'plantilla': 4,
                             'costo_anual': 200.0}],
                           organigrama=[{'area': 'Gerencia', 'depende_de': ''},
                                        {'area': 'Operaciones', 'depende_de': 'Gerencia'}]),
        'terceros': bloque([{'contrato': 'C-1', 'objeto': 'poda', 'contratista': 'X', 'actividad': 'mantenimiento',
                             'monto': 50.0, 'sustento': 'contrato C-1'}]),
        'tecnico_comercial': bloque([{'sistema': 'S1', 'opcion_tarifaria': 'BT5B', 'clientes': 900, 'energia_mwh': 5},
                                     {'sistema': 'S2', 'opcion_tarifaria': 'BT5B', 'clientes': 100, 'energia_mwh': 1}]),
        'comerciales': bloque([{'actividad': 'atención de reclamos comerciales', 'cantidad': 10, 'costo': 30.0,
                                'sustento': 'orden 1'},
                               {'actividad': 'cortes y reconexiones', 'cantidad': 5, 'costo': 20.0,
                                'sustento': 'orden 2'}]),
        'alumbrado': bloque([{'via': 'Av. 1', 'tipo_via': 'expresa', 'tipo_alumbrado': 'LED', 'perfil': 'P1',
                              'longitud_km': 2.5, 'luminarias': 80}],
                            convenios=[{'municipalidad': 'M1', 'objeto': 'AP', 'vigencia': '2025'}]),
        'restricciones': bloque([{'zona': 'Centro', 'tipo': 'historica', 'norma': 'ordenanza', 'efecto': 'subterráneo',
                                  'area_km2': 0.5}]),
        'ser_existentes': bloque([{'ser': 'SER1', 'regimen_inversion': 'estatal', 'factor_potencia': 0.9,
                                   'suministros': 300, 'fuente': 'expediente'}]),
        'procedimientos': bloque([{'procedimiento': 'PR-1', 'norma': 'resolución', 'actividad': 'reportes',
                                   'costo_anual': 12.0}]),
    }


def _formatos(desfase: float = 0.0) -> dict:
    d = {'directo': 6.0, 'supervision_directa': 1.0, 'indirecto': 3.0, 'total': 10.0}
    return {f: {'sistemas': {'S1': {'R1': d}, 'S2': {'R1': d}}, 'empresa': {'R1': 20.0 + desfase}}
            for f in ('II', 'III', 'IV')}


def test_108_rf123_la_informacion_del_numeral_5_se_valida_rubro_a_rubro(reg):
    """108:RF-123 — empresa A (más suministros que el umbral registrado): todos los rubros del numeral 5 con su fuente
    y del año previo; el organigrama es un árbol; los cortes y reconexiones quedan fuera del VAD; la consolidación de
    los formatos II a IV cuadra con su desglose."""
    informacion_empresa = _fn('aplicacion.vad.informacion_empresa', 'informacion_empresa')
    umbral = float(_valor(reg, 'vad.estudio.modalidad')['umbral_suministros'])
    datos = {**_empresa(umbral + 1), 'formatos_costos': _formatos()}
    p = informacion_empresa(reg, datos, periodo=PERIODO)
    assert p.calculado, p.hueco
    r = p.resultado
    assert r['personal']['plantilla'] == 5 and r['personal']['organigrama']['raiz'] == 'Gerencia'
    assert r['comerciales']['excluidos_del_vad'] == ['cortes y reconexiones'] and r['comerciales']['costo_en_vad'] == 30
    assert r['restricciones']['zonas_especiales'] == ['Centro'] and r['alumbrado']['convenios'] == 1
    assert r['tecnico_comercial']['clientes_por_opcion'] == {'BT5B': 1000}
    assert r['consolidacion']['aplica'] is True and r['inventario_corte'] == f'{ANIO}-12-31'
    assert {'vad.tdr.5.2', 'vad.tdr.5.10', 'vad.tdr.4.1.1.i18', 'vad.tdr.5.15'} <= set(p.unidades)


def test_108_rf123_lo_que_no_cuadra_o_no_llega_se_nombra(reg):
    """108:RF-123 — empresa B (por sector típico): sin consolidación; un rubro que falta es un hueco con su numeral; un
    dato de otro año, un organigrama con ciclo o una consolidación que no cuadra se rechazan."""
    informacion_empresa = _fn('aplicacion.vad.informacion_empresa', 'informacion_empresa')
    datos = _empresa(1000)
    del datos['alumbrado']
    p = informacion_empresa(reg, datos, periodo=PERIODO)
    assert not p.calculado and 'numeral 5.9' in p.hueco and p.resultado['consolidacion']['aplica'] is False
    otro = _empresa(1000)
    otro['terceros']['anio'] = ANIO - 1
    with pytest.raises(VadError, match='año previo'):
        informacion_empresa(reg, otro, periodo=PERIODO)
    ciclo = _empresa(1000)
    ciclo['personal']['organigrama'] = [{'area': 'Gerencia', 'depende_de': 'Operaciones'},
                                        {'area': 'Operaciones', 'depende_de': 'Gerencia'}]
    with pytest.raises(VadError, match='raíz'):
        informacion_empresa(reg, ciclo, periodo=PERIODO)
    umbral = float(_valor(reg, 'vad.estudio.modalidad')['umbral_suministros'])
    with pytest.raises(VadError, match='suman'):
        informacion_empresa(reg, {**_empresa(umbral + 1), 'formatos_costos': _formatos(5.0)}, periodo=PERIODO)


def _compras(meses=range(1, 13)) -> dict:
    filas = [{'codigo_sicodi': 'E-01', 'descripcion': 'conductor', 'tipo': 'electrico', 'fecha': f'{ANIO}-{m:02d}-15',
              'cantidad': 10, 'precio_unitario': 2.0 + (m % 2), 'documento': f'F-{m}', 'proveedor': 'P'}
             for m in meses]
    filas.append({'codigo_sicodi': 'N-01', 'descripcion': 'papel', 'tipo': 'no_electrico', 'fecha': f'{ANIO}-03-01',
                  'cantidad': 1, 'precio_unitario': 5.0, 'documento': 'F-x', 'proveedor': 'Q'})
    return {'filas': filas}


def test_108_rf124_las_compras_en_formato_sicodi_completas_y_con_sustento(reg):
    """108:RF-124 — empresa A: compras eléctricas y no eléctricas del año previo, el precio medio ponderado por código
    del SICODI con sus documentos; con un mes sin compras, el periodo no está completo y se dice; otro año, se rechaza."""
    compras = _fn('aplicacion.vad.informacion_empresa', 'compras')
    p = compras(reg, _compras(), periodo=PERIODO)
    assert p.calculado, p.hueco
    e01 = p.resultado['formato_sicodi']['E-01']
    assert e01['costo_unitario'] == pytest.approx(2.5) and len(e01['sustento']) == 12
    assert p.resultado['importe']['no_electrico'] == pytest.approx(5.0)
    q = compras(reg, _compras(range(1, 12)), periodo=PERIODO)
    assert not q.calculado and '12' in q.hueco and q.resultado['meses_sin_compras'] == [12]
    malo = _compras()
    malo['filas'][0]['fecha'] = f'{ANIO - 1}-01-01'
    with pytest.raises(VadError, match='periodo exigido'):
        compras(reg, malo, periodo=PERIODO)


def test_108_rf125_hora_hombre_externa_del_contrato_y_del_reporte_salarial(reg):
    """108:RF-125 — contrato: 10 unidades a 2 por jornada de 8 h con 2 personas = 80 h-h, 9600 → 120 por h-h; reporte
    salarial: oficial 10 y ayudante 5 por hora → 7,5 ponderado; se reconoce el menor. Hora-máquina = 12 000 / 1000."""
    hora_hombre = _fn('aplicacion.vad.informacion_empresa', 'hora_hombre')
    datos = {'contratos': [{'contrato': 'C-1', 'actividad': 'poda', 'monto': 9600.0, 'cantidad': 10, 'rendimiento': 2,
                            'horas_jornada': 8, 'cuadrilla': {'oficial': 1, 'ayudante': 1}}],
             'reporte_salarial': [{'contrato': 'C-1', 'categoria': 'oficial', 'salario_anual': 20000.0,
                                   'horas_anuales': 2000, 'sustento': 'planilla'},
                                  {'contrato': 'C-1', 'categoria': 'ayudante', 'salario_anual': 10000.0,
                                   'horas_anuales': 2000, 'sustento': 'planilla'}],
             'maquinas': [{'equipo': 'grúa', 'costo_anual': 12000.0, 'horas_uso': 1000}]}
    p = hora_hombre(reg, datos, periodo=PERIODO)
    assert p.calculado, p.hueco
    c = p.resultado['contratos']['C-1']
    assert c['horas_hombre'] == pytest.approx(80) and c['costo_hh'] == pytest.approx(120)
    assert c['costo_hh_reconocido'] == pytest.approx(7.5) and p.resultado['hora_maquina']['grúa'] == pytest.approx(12)
    datos['reporte_salarial'].pop()
    q = hora_hombre(reg, datos, periodo=PERIODO)
    assert not q.calculado and 'ayudante' in q.hueco


# ------------------------------------------------------------------- RF-126 a RF-129: costos, COyM y organización
def test_108_rf126_costo_unitario_elaborado_desde_los_armados(reg):
    """108:RF-126 — armado A1: materiales 10 × 2 + 1 × 100 = 120, mano de obra 4 h × 10 = 40, transporte 20 → directo
    180, más 10 % de gastos generales y 5 % de utilidad = 207; la red con dos A1, 414 (3,5 % sobre el SICODI). Un
    armado con un material sin precio no se costea y se nombra."""
    costos_unitarios = _fn('aplicacion.vad.costos_actividades', 'costos_unitarios')
    datos = {'precios_materiales': {'cable': 2.0, 'poste': 100.0}, 'costo_hh': 10.0, 'gastos_generales': 0.10,
             'utilidad': 0.05,
             'armados': [{'codigo': 'A1', 'descripcion': 'alineamiento', 'hh': 4, 'transporte': 20,
                          'materiales': [{'material': 'cable', 'cantidad': 10}, {'material': 'poste', 'cantidad': 1}]},
                         {'codigo': 'A2', 'descripcion': 'anclaje', 'hh': 1, 'transporte': 1,
                          'materiales': [{'material': 'retenida', 'cantidad': 1}]}],
             'instalaciones': [{'instalacion': 'Red BT', 'unidad': 'km', 'sicodi': 400.0,
                                'armados': [{'armado': 'A1', 'cantidad': 2}]},
                               {'instalacion': 'Red MT', 'unidad': 'km', 'armados': [{'armado': 'A2', 'cantidad': 1}]}]}
    p = costos_unitarios(reg, datos, periodo=PERIODO)
    assert p.resultado['armados']['A1']['total'] == pytest.approx(207)
    red = p.resultado['instalaciones']['Red BT']
    assert red['costo'] == pytest.approx(414) and red['desviacion'] == pytest.approx(0.035)
    assert p.resultado['instalaciones']['Red MT']['costo'] is None
    assert not p.calculado and 'retenida' in p.hueco


def _actividades(reg) -> list[dict]:
    clases = _valor(reg, 'vad.anexo7.clasificacion_costos')
    pres = _valor(reg, 'vad.anexo7.presentacion_resultados')
    tarea = _valor(reg, 'vad.anexo7.etapas_om')['tareas'][0]
    nat = pres['naturaleza']
    base = {'tarea': tarea, 'frecuencia': 2, 'cantidad': 50, 'rendimiento': 10, 'hh': 8, 'hm': 2, 'costo_hh': 5,
            'costo_hm': 20, 'materiales': 1, 'referencia': 'análisis de precios unitarios 2025'}
    assert 'E_indirectos' in clases and 'A_directos_om' in clases
    return [{**base, 'proceso': 'Operación y mantenimiento', 'actividad': 'revisión de SED', 'clase': 'A_directos_om',
             'destino': 'Distribución MT', 'naturaleza': nat[0]},
            {**base, 'proceso': pres['procesos'][5], 'actividad': 'contabilidad', 'clase': 'E_indirectos',
             'destino': 'Otros', 'naturaleza': nat[1]},
            {**base, 'proceso': 'Lectura de medidores', 'actividad': 'lectura', 'clase': 'D_directos_operacion_comercial',
             'destino': 'Costo asociado al Usuario', 'naturaleza': nat[0], 'cargo': 'CFE'},
            {**base, 'proceso': 'Operación y mantenimiento', 'actividad': 'poda', 'clase': 'A_directos_om',
             'destino': 'Distribución MT', 'naturaleza': nat[0], 'tercerizada': True}]


def _indices(reg) -> dict:
    return {n: {'indice': f'índice {i}', 'fuente': 'INEI'}
            for i, n in enumerate(_valor(reg, 'vad.anexo7.presentacion_resultados')['naturaleza'])}


def test_108_rf127_coym_por_procesos_y_actividades_del_anexo_7(reg):
    """108:RF-127 — cada actividad cuesta intervenciones / rendimiento × (hh × costo_hh + hm × costo_hm) + intervenciones
    × materiales = 100/10 × 80 + 100 = 900; la tercerizada sin contrato no entra; las economías de escala se reparten
    por sistema; la indexación es una sola fórmula con un ponderador por naturaleza; una holgura que no es por
    indivisibilidad se rechaza."""
    coym = _fn('aplicacion.vad.costos_actividades', 'coym_actividades')
    rubro = _valor(reg, 'vad.anexo7.economias_de_escala')[1]
    datos = {'actividades': _actividades(reg), 'indexacion': {'indicadores': _indices(reg)},
             'holguras': [{'recurso': 'grúa', 'motivo': 'indivisibilidad técnica'}],
             'economias': [{'rubro': rubro, 'costo': 400.0, 'reparto': {'S1': 1, 'S2': 3}}]}
    p = coym(reg, datos, periodo=PERIODO)
    assert p.calculado, p.hueco
    r = p.resultado
    assert [a['costo'] for a in r['actividades']] == pytest.approx([900, 900, 900])
    assert r['indirectos'] == pytest.approx(900) and r['directos'] == pytest.approx(1800)
    assert any('tercerizada sin contrato' in x for x in r['rechazadas'])
    assert r['economias_de_escala'][rubro]['S1'] == pytest.approx(100)
    assert sum(r['indexacion']['ponderadores'].values()) == pytest.approx(1)
    assert r['comercial_y_perdidas_no_tecnicas']['D_directos_operacion_comercial'] == pytest.approx(900)
    with pytest.raises(VadError, match='indivisibilidad'):
        coym(reg, {**datos, 'holguras': [{'recurso': 'camión', 'motivo': 'por si acaso'}]}, periodo=PERIODO)
    sin_indice = coym(reg, {**datos, 'indexacion': {}}, periodo=PERIODO)
    assert not sin_indice.calculado and 'índice' in sin_indice.hueco


def test_108_rf128_cuadros_28_y_29_desde_el_coym(reg):
    """108:RF-128 — los indirectos (900) se asignan a los destinos en proporción a sus directos (900 y 900); el CFE
    cuesta 900 al año para 75 clientes: 1 por cliente-mes. Sin el número de clientes de un cargo, se dice."""
    coym = _fn('aplicacion.vad.costos_actividades', 'coym_actividades')
    cuadros = _fn('aplicacion.vad.costos_actividades', 'cuadros_28_29')
    p = coym(reg, {'actividades': _actividades(reg), 'indexacion': {'indicadores': _indices(reg)}}, periodo=PERIODO)
    c = cuadros(p.resultado, {'CFE': 75})
    assert c.calculado, c.hueco
    c28 = c.resultado['cuadro_28']
    assert c28['Costos Indirectos (Actividades de Apoyo)']['Distribución MT'] == pytest.approx(450)
    assert c28['Costos Totales de OyM']['Costo asociado al Usuario'] == pytest.approx(1350)
    assert c.resultado['cuadro_29']['CFE']['unitario_mes'] == pytest.approx(1.0)
    assert not cuadros(p.resultado, {}).calculado


def _organizacion(reg, *, fecha_tc=f'{ANIO}-12-31') -> dict:
    c25 = _valor(reg, 'vad.req.6_13.cuadro_25')
    procesos = [f[0] for f in c25['filas'] if f[0] != 'Costos Totales']
    cargos = [c.split(':')[-1].strip() for c in c25['columnas'] if c != 'Costos Totales']
    filas26 = _valor(reg, 'vad.req.6_14.cuadro_26')['filas']
    horizonte = int(_valor(reg, 'vad.req.6_15.capital_de_trabajo')['horizonte_anios'])
    return {'tipo_cambio': {'fecha': fecha_tc, 'valor': 3.5},
            'cobranza': [{'modalidad': 'ventanilla', 'costo': 10.0, 'transacciones': 300},
                         {'modalidad': 'banco', 'costo': 5.0, 'transacciones': 100}],
            'comercial': {p: {cargos[0]: 120.0} for p in procesos}, 'usuarios_por_cargo': {cargos[0]: 10},
            'personal': [{'area': 'Gerencia', 'categoria': 'G', 'personas': 2, 'costo_unitario_total': 100.0,
                          'costo_encuesta': 80.0}],
            'funcionamiento': 40.0, 'bases_indirectos': {filas26[0]: 300.0, filas26[1]: 100.0},
            'flujo_diario': {'MT': [-1000.0] + [0.0] * (horizonte * 365 - 1)}, 'aportes': {'Osinergmin': 5.0}}


def test_108_rf129_cuadros_24_a_27_de_la_organizacion(reg):
    """108:RF-129 — Cuadro N° 24 con la participación de cada modalidad (75 % y 25 %); Cuadro N° 25 e indicadores por
    usuario-mes en US$ y S/ al tipo de cambio del 31-12; personal al menor del costo y la encuesta (2 × 80) más el
    funcionamiento, repartido 75/25 en el Cuadro N° 26; capital de trabajo con la tasa registrada sobre el saldo
    negativo. Un tipo de cambio de otra fecha o un concepto excluido (PTU) se rechazan."""
    org = _fn('aplicacion.vad.costos_actividades', 'organizacion')
    p = org(reg, _organizacion(reg), periodo=PERIODO)
    assert p.calculado, p.hueco
    r = p.resultado
    assert r['cuadro_24']['ventanilla']['participacion'] == pytest.approx(0.75)
    assert r['costo_personal'] == pytest.approx(160) and r['indirectos'] == pytest.approx(200)
    assert [v['pct'] for v in r['cuadro_26'].values()] == pytest.approx([0.75, 0.25])
    tasa = float(_valor(reg, 'vad.req.6_15.capital_de_trabajo')['tasa_anual'])
    assert r['tasa_diaria'] == pytest.approx((1 + tasa) ** (1 / 365) - 1)
    assert r['cuadro_27']['Costos del Capital de Trabajo']['MT'] > 0
    (cargo, ind), = r['indicadores'].items()
    assert ind['S//usuario-mes'] == pytest.approx(round(ind['US$/usuario-mes'] * 3.5, 3), abs=1e-3)
    with pytest.raises(VadError, match='12-31'):
        org(reg, _organizacion(reg, fecha_tc=f'{ANIO}-06-30'), periodo=PERIODO)
    malo = _organizacion(reg)
    malo['personal'][0]['conceptos'] = ['PTU']
    with pytest.raises(VadError, match='excluye'):
        org(reg, malo, periodo=PERIODO)


# ------------------------------------------------------------------------- RF-130 a RF-133: numeral 8 y Anexo 4
def test_108_rf130_factores_de_expansion_de_perdidas_por_etapa(reg):
    """108:RF-130 — empresas A (5 % por etapa, 10 MW) y B (10 %, 30 MW): el factor es 1/(1 − p) por etapa registrada
    y el de la empresa, ponderado por la máxima demanda."""
    expansion = _fn('aplicacion.vad.factores_vad', 'expansion_perdidas')
    etapas = _valor(reg, 'vad.perdidas.expansion')['etapas']

    def sistema(nombre, md, p):
        return {'sistema': nombre, 'maxima_demanda_mw': md,
                'etapas': {e: {'entrada_mwh': 100, 'perdida_mwh': p, 'entrada_mw': 10, 'perdida_mw': p / 10}
                           for e in etapas}}
    p = expansion(reg, {'sistemas': [sistema('A', 10, 5), sistema('B', 30, 10)]}, periodo=PERIODO)
    assert p.calculado and 'vad.tdr.4' in p.unidades
    e = etapas[0]
    assert p.resultado['por_sistema']['A'][e]['energia'] == pytest.approx(100 / 95)
    assert p.resultado['empresa'][e]['energia'] == pytest.approx((10 * 100 / 95 + 30 * 100 / 90) / 40)
    with pytest.raises(VadError, match='etapas'):
        expansion(reg, {'sistemas': [{'sistema': 'A', 'maxima_demanda_mw': 1, 'etapas': {}}]}, periodo=PERIODO)


def test_108_rf131_pfc_y_pvc_de_la_simulacion_del_fee(reg):
    """108:RF-131 — 60 de crecimiento vertical (fijo) y 40 de OyM directo (variable): Pfc 0,6, Pvc 0,4 y el FEE de la
    fórmula registrada para cada tasa de la sensibilidad."""
    fee = _fn('aplicacion.vad.factores_vad', 'proporciones_fee')
    datos = {'conceptos': {'VADMT': [{'monto': 60, 'categoria': 'crecimiento_vertical'},
                                     {'monto': 40, 'categoria': 'oym_directo'}]}, 'tasas': [0.02]}
    p = fee(reg, datos, periodo=PERIODO)
    v = p.resultado['conceptos']['VADMT']
    assert p.calculado and v['Pfc'] == pytest.approx(0.6) and v['Pvc'] == pytest.approx(0.4)
    assert v['sensibilidad']['0.02'] == pytest.approx((0.6 + 1.02 * 0.4) / 1.02)
    with pytest.raises(VadError, match='8.6'):
        fee(reg, {'conceptos': {'VADMT': [{'monto': 1, 'categoria': 'otra'}]}, 'tasas': [0.02]}, periodo=PERIODO)


def test_108_rf132_incidencias_de_la_formula_de_reajuste(reg):
    """108:RF-132 — la incidencia de cada parámetro registrado es su fracción del costo del factor (suman 1); con los
    índices base al 31-12 del año previo y los actuales a +10 %, la fórmula polinomial da 1,1."""
    inc = _fn('aplicacion.vad.factores_vad', 'incidencias_reajuste')
    params = _valor(reg, 'vad.reajuste.parametros')
    montos = dict(zip(params, (50, 30, 15, 5)))
    indices = {k: {'indice': f'índice {k}', 'fuente': 'INEI', 'fecha_base': f'{ANIO}-12-31', 'valor_base': 100,
                   'valor_actual': 110} for k in params}
    datos = {'estructura': {'ST2': {'VADMT': [{'parametro': k, 'monto': v} for k, v in montos.items()]}},
             'indices': indices}
    p = inc(reg, datos, periodo=PERIODO)
    a = p.resultado['incidencias']['ST2']['VADMT']
    assert p.calculado and sum(a.values()) == pytest.approx(1) and a[params[0]] == pytest.approx(0.5)
    assert p.resultado['valores']['ST2/VADMT'] == pytest.approx(1.1)
    indices[params[0]]['fecha_base'] = f'{ANIO}-06-30'
    with pytest.raises(VadError, match='12-31'):
        inc(reg, datos, periodo=PERIODO)


def test_108_rf133_muestra_validacion_bt5b_alumbrado_y_horas_de_uso(reg):
    """108:RF-133 — caso 2 (p = 0,5, e = 0,05, Z registrado) sobre 1000 clientes da 278, seleccionados de forma
    sistemática; los libres van todos sin muestreo; la validación histórica con la tolerancia registrada; la SED con
    menos usuarios BT5B que el mínimo registrado no da perfil neto; el alumbrado es el consumo entre NHUAP."""
    car = _fn('aplicacion.vad.factores_vad', 'caracterizacion')
    nhuap = float(_valor(reg, 'vad.anexo4.alumbrado_publico')['NHUAP'])
    horas = {k: 100.0 for k in ('E_BT7', 'EPP_BT5A', 'EFP_BT5A', 'EPP_BT5F', 'EFP_BT5F')}
    horas.update({k: 10.0 for k in ('P_BT7', 'PPP_BT5A', 'PFP_BT5A', 'PPP_BT5F', 'PFP_BT5F')})
    datos = {'estratos': [{'estrato': 'BT5B', 'poblacion': 1000, 'e': 0.05, 'p': 0.5,
                           'ids': [f'c{i:04d}' for i in range(1000)]}],
             'libres': {'propios': ['L2', 'L1'], 'terceros': ['T1']},
             'validacion': {'S1': {'estudio': 105.0, 'historica_12_meses': 100.0}},
             'perfiles': {'a': [1, 1], 'b': [1.1, 1], 'c': [5, 5], 'd': [5, 5.2]}, 'grupos': 2,
             'sed_bt5b': [{'sed': 'SED1', 'usuarios_bt5b': 5, 'p_sed': [10], 'p_libres': [2], 'p_binomios': [1],
                           'p_ap': [1]},
                          {'sed': 'SED2', 'usuarios_bt5b': 4, 'p_sed': [10], 'p_libres': [0], 'p_binomios': [0],
                           'p_ap': [0]}],
             'alumbrado_mensual': {'2025-01': nhuap * 10}, 'horas_uso': horas}
    p = car(reg, datos, periodo=PERIODO)
    assert p.calculado, p.hueco
    r = p.resultado
    assert r['muestras']['BT5B']['n'] == 278 and len(set(r['muestras']['BT5B']['seleccion'])) == 278
    assert r['libres_sin_muestreo'] == {'propios': ['L1', 'L2'], 'terceros': ['T1']}
    assert r['validacion_historica']['S1']['cumple'] is True
    assert r['perfil_neto_bt5b'] == {'SED1': [6]} and r['perfil_ap']['2025-01'] == pytest.approx(10)
    g = r['diagramas_agrupados']['asignacion']
    assert g['a'] == g['b'] != g['c'] == g['d']
    assert r['horas_uso']['NHUBTPRE'] == pytest.approx(10)


# -------------------------------------------------------------------- RF-134 a RF-138: pilotos y cargos adicionales
def _proyectos(reg) -> list[dict]:
    acr, res = _valor(reg, 'vad.pilotos.acreditacion'), _valor(reg, 'vad.pilotos.resultados')
    resultados = {c: 'declarado' for c in res['campos']}
    resultados['facturacion_mensual'] = {f'{ANIO}-01': 10.0, f'{ANIO}-02': 5.0}
    return [{'id': 'INN-1', 'tipo': 'innovacion', 'documentos': {d: f'{d}.pdf' for d in acr['innovacion']},
             'resultados': resultados},
            {'id': 'SMI-1', 'tipo': 'smi', 'documentos': {d: f'{d}.pdf' for d in acr['smi'][:-1]},
             'resultados': resultados, 'suministros': []}]


def test_108_rf134_acreditacion_de_los_pilotos_aprobados_antes(reg):
    """108:RF-134 — el proyecto de innovación con sus documentos registrados y sus resultados queda acreditado y su
    facturación se consolida por año; el piloto SMI sin su último documento ni el Cuadro N° 9 no, y se dice."""
    acreditacion = _fn('aplicacion.vad.pilotos', 'acreditacion')
    p = acreditacion(reg, {'proyectos': _proyectos(reg)}, periodo=PERIODO)
    pr = p.resultado['proyectos']
    assert pr['INN-1']['acreditado'] and pr['INN-1']['facturacion_anual'] == {str(ANIO): 15.0}
    ultimo = _valor(reg, 'vad.pilotos.acreditacion')['smi'][-1]
    assert not pr['SMI-1']['acreditado'] and any(ultimo in f for f in pr['SMI-1']['falta'])
    assert any('Cuadro N° 9' in f for f in pr['SMI-1']['falta'])
    assert not p.calculado and 'SMI-1' in p.hueco


def test_108_rf135_seguimiento_de_la_calidad_y_devolucion_con_la_tasa(reg):
    """108:RF-135 — desde el año registrado, el sistema que no cumple su SAIDI devuelve lo otorgado capitalizado con la
    tasa registrada hasta la siguiente fijación; el que cumple, nada."""
    seg = _fn('aplicacion.vad.pilotos', 'seguimiento_calidad')
    tasa = float(_valor(reg, 'vad.cargos.tasa'))
    desde = int(_valor(reg, 'vad.cargos.calidad.seguimiento')['desde_anio'])
    obj = [{'saifi': 5, 'saidi': 10}] * 4

    def sist(nombre, saidi):
        return {'sistema': nombre, 'otorgado': [100.0] * 4, 'objetivos': obj,
                'reales': [{'saifi': 9, 'saidi': 99}] * (desde - 1) + [{'saifi': 5, 'saidi': saidi}]}
    p = seg(reg, {'sistemas': [sist('A', 12), sist('B', 9)]}, periodo=PERIODO)
    s = p.resultado['sistemas']
    assert s['A']['estado'] == 'incumple' and s['B']['estado'] == 'cumple' and s['B']['devolucion'] == 0
    assert s['A']['devolucion'] == pytest.approx(sum(100 * (1 + tasa) ** (4 - k) for k in range(1, 5)))


def test_108_rf135_los_costos_remanentes_de_innovacion_se_suman(reg):
    """108:RF-135 (7.1) — un proyecto de innovación que retira instalaciones declara su costo remanente: entra en su
    inversión y se informa."""
    m = _mod('aplicacion.vad.cargos_adicionales')
    memoria = {'descripcion': 'd', 'antecedentes': 'a', 'ventajas': 'v', 'impacto_eficiencia': 'i',
               'costos_implementacion_oym': 'c', 'tir': 0.2, 'van': 10.0, 'periodo_retorno': 3, 'cronograma': 'año 1'}
    base = {'id': 'P1', 'tipo': 'innovacion', 'nivel': 'MT', 'memoria': memoria, 'inversion': [40000.0, 0, 0, 0],
            'oym': [0.0] * 4}
    datos = {'ingresos_anio_anterior': 1.0e7, 'pot0': {'MT': 5.0e4}, 'proyectos': [base]}
    sin = m.cargo_innovacion(reg, datos).resultado['hoja_consolidada'][0]
    con = m.cargo_innovacion(reg, {**datos, 'proyectos': [{**base, 'remanente': [1000.0, 0, 0, 0]}]})
    fila = con.resultado['hoja_consolidada'][0]
    assert fila.get('remanente') == pytest.approx(1000.0), fila
    assert fila['vpra'] == pytest.approx(sin['vpra'] * 41000 / 40000)


def _plan(reg, **extra) -> dict:
    contenido = {c: f'{c} declarado' for c in _valor(reg, 'vad.smi.plan_contenido')}
    contenido.update(mercado_objetivo={'BT5B': {'suministros': 100, 'sed': ['S1'], 'zonas': ['Z1']}},
                     memoria_equipos={'BT5B': {'medidor': 'm', 'concentrador': 'c', 'comunicacion': 'PLC',
                                               'gestion': 'MDM'}},
                     zonas=[{'codigo': 'Z1', 'cuadro_2': {'SED': [1, 2]},
                             'cuadro_3': [{'indicador': 'pérdidas', 'unidad': '%', 'periodo': '2025', 'valor': 9}]}],
                     beneficio_costo_por_opcion={'BT5B': 1.4}, resultados_pilotos=['SMI-1'])
    contenido.update(extra)
    return contenido


def test_108_rf136_contenido_del_plan_smi_y_pilotos_acreditados(reg):
    """108:RF-136 — el plan SMI con cada contenido registrado, su mercado y memoria por opción tarifaria, los Cuadros
    N° 2 y 3 de cada zona y el B/C por opción, sustentado en un piloto acreditado; sin la acreditación del piloto, o con
    una zona sin caracterización inicial, se dice."""
    plan = _fn('aplicacion.vad.pilotos', 'plan_smi')
    acreditado = {'proyectos': {'SMI-1': {'tipo': 'smi', 'acreditado': True}}}
    p = plan(reg, _plan(reg), periodo=PERIODO, acreditados=acreditado)
    assert p.calculado, p.hueco
    assert p.resultado['opciones']['BT5B']['conveniente'] is True
    q = plan(reg, _plan(reg), periodo=PERIODO, acreditados={'proyectos': {}})
    assert not q.calculado and 'SMI-1' in q.hueco
    z = plan(reg, _plan(reg, zonas=[{'codigo': 'Z1', 'cuadro_2': {'SED': [1]}}]), periodo=PERIODO,
             acreditados=acreditado)
    assert not z.calculado and 'Cuadro N° 3' in z.hueco


def test_108_rf137_anexo_3_12_con_el_ajuste_del_fonafe_y_anexo_3_8(reg):
    """108:RF-137 — el VAD adicional por nivel (500 / 10 = 50) y, para el FONAFE, el VAD de MT del año 1 con la fórmula
    registrada: (VNR base + inversión) × FRC + COyM, entre la PDM; el Anexo 3.8 sale de los cargos calculados."""
    tablas = _fn('aplicacion.vad.pilotos', 'tablas_adicionales')
    from convertersmartgrid.dominio.util import frc
    f = frc(float(_valor(reg, 'vad.tasa_actualizacion')), float(_valor(reg, 'vad.vida_util_anios')))
    datos = {'vad_adicional': {'MT': {'valor_presente': 500.0, 'periodo': PERIODO, 'potencia_adicional': 10.0}},
             'fonafe': {'MT': {'vnr_base': 1000.0, 'coym_base': 9.0, 'inversion': [100.0], 'coym': [10.0],
                               'pdm': [5.0]}}}
    cargos = {'smi': {'resultado': {'zonas': {'Z1': {'costos': [1, 2], 'beneficios': [3, 4]}}}}}
    p = tablas(reg, datos, periodo=PERIODO, cargos=cargos)
    assert p.calculado, p.hueco
    assert p.resultado['vad_adicional']['MT']['vad'] == pytest.approx(50)
    assert p.resultado['ajuste_fonafe']['MT'][0]['vad'] == pytest.approx((1100 * f + 10) / 5)
    assert p.resultado['anexo_3_8']['smi']['Z1'] == {'costos': [1, 2], 'beneficios': [3, 4]}
    assert not tablas(reg, datos, periodo=PERIODO).calculado


def test_108_rf138_nuevas_tecnologias_por_su_van(reg):
    """108:RF-138 — con la tasa registrada, 30 al año durante 5 años contra 100 da VAN positivo y entra; 10 al año, no;
    una norma que no es nacional ni internacional citada se rechaza."""
    nuevas = _fn('aplicacion.vad.pilotos', 'nuevas_tecnologias')
    tasa = float(_valor(reg, 'vad.cargos.tasa'))

    def tec(nombre, ahorro, tipo='nacional'):
        return {'tecnologia': nombre, 'norma': 'NTP', 'tipo_norma': tipo, 'inversion': 100.0, 'ahorro_anual': ahorro,
                'vida_anios': 5}
    p = nuevas(reg, {'tecnologias': [tec('drones', 30.0), tec('robot', 10.0)]}, periodo=PERIODO)
    t = p.resultado['tecnologias']
    assert t['drones']['van'] == pytest.approx(sum(30 / (1 + tasa) ** k for k in range(1, 6)) - 100)
    assert t['drones']['incorporada'] and not t['robot']['incorporada']
    with pytest.raises(VadError, match='norma'):
        nuevas(reg, {'tecnologias': [tec('x', 1.0, 'empresa')]}, periodo=PERIODO)


# ------------------------------------------------------------------------- RF-139 a RF-144: la red adaptada
def test_108_rf139_modalidad_etapas_del_sea_y_caracteristicas(reg):
    """108:RF-139 — empresa A (más suministros que el umbral) hace estudio por empresa con empresa modelo; B, por sector
    típico. Con todas las partes calculadas cada etapa del SEA está hecha y cada característica tiene su evidencia; el
    Informe del grupo 1 se presenta en la fecha del numeral 10 con feriados."""
    mod = _fn('adaptadores.vad.red_adaptada', 'modalidad_y_etapas')
    Parte = _fn('aplicacion.vad.complementos', 'Parte')
    m = _valor(reg, 'vad.estudio.modalidad')
    partes = {k: Parte(k, (), True) for k in ('zonificacion', 'alternativas', 'costos_unitarios', 'cuadro_18',
                                              'confiabilidad', 'coym_actividades', 'organizacion', 'cuadros_28_29')}
    restricciones = {r: 'considerada' for r in _valor(reg, 'vad.anexo7.restricciones_empresa_referencia')}
    a = mod(reg, {'suministros': m['umbral_suministros'] + 1, 'grupo': 1, 'restricciones_referencia': restricciones},
            periodo=PERIODO, partes=partes)
    assert a.calculado, a.hueco
    assert a.resultado['modalidad'] == m['mayor_que_umbral'] and a.resultado['presentacion'] == '2026-05-04'
    assert all(e['estado'] == 'hecha' for e in a.resultado['etapas'])
    b = mod(reg, {'suministros': 1000, 'grupo': 1}, periodo=PERIODO, partes={})
    assert b.resultado['modalidad'] == m['resto'] and not b.calculado and 'restricción' in b.hueco


def test_108_rf140_zonificacion_con_los_cuadros_10_y_11(reg):
    """108:RF-140 — un bloque de 3 × 3 cuadrículas de 200 m con 0,2 MW cada una: la central (rodeada) es de 200 m y de
    densidad 5 MW/km² (la zona y la red de los Cuadros N° 10 y 11 registrados); las de borde se parten en 100 m. La
    demanda contratada no sirve para la densidad."""
    zon = _fn('adaptadores.vad.red_adaptada', 'zonificacion')
    clientes = [{'ciudad': 'C1', 'x': 200 * i + 100, 'y': 200 * j + 100, 'demanda_kw': 200, 'nivel': 'MT'}
                for i in range(3) for j in range(3)]
    p = zon(reg, {'clientes': clientes}, periodo=PERIODO)
    assert p.calculado
    plano = p.resultado['ciudades']['C1']['plano']
    centro = next(c for c in plano if c['lado_m'] == 200)
    zona = next(z for z in _valor(reg, 'vad.zonas.densidad') if z['desde'] is not None and 5 >= z['desde']
                and (z['hasta'] is None or 5 < z['hasta']))
    assert centro['densidad'] == pytest.approx(5) and centro['zona'] == zona['zona']
    assert centro['red_mt'] == _valor(reg, 'vad.zonas.tipo_red')['por_zona'][zona['zona']]['mt']
    assert sum(1 for c in plano if c['lado_m'] == 100) == 8
    with pytest.raises(VadError, match='contratada'):
        zon(reg, {'clientes': [{**clientes[0], 'origen_demanda': 'contratada'}]}, periodo=PERIODO)


def test_108_rf141_alternativas_a_30_anios_y_la_de_minimo_costo(reg):
    """108:RF-141 — CTOTAL = CI_INICIAL + CI_FUTURO + C_MANT + C_PERD de la fórmula registrada: 180 contra 170, se elige
    la de 170; la que no trae C_PERD queda fuera y lo nombra; un neutro que no es rígido ni aislado se rechaza."""
    alt = _fn('adaptadores.vad.red_adaptada', 'alternativas')

    def a(nombre, ci, perd=10.0, neutro='rigido'):
        v = {'CI_INICIAL': ci, 'CI_FUTURO': 50.0, 'C_MANT': 20.0}
        if perd is not None:
            v['C_PERD'] = perd
        return {'alternativa': nombre, 'tension_kv': 22.9, 'neutro': neutro, 'tecnologia': 'aérea', 'valores': v}
    datos = {'zonas': [{'zona': 'Z1', 'rama': 'mad', 'alternativas': [a('A', 100.0), a('B', 90.0),
                                                                      a('C', 10.0, None)]}]}
    p = alt(reg, datos, periodo=PERIODO)
    z = p.resultado['zonas']['Z1']
    assert z['elegida'] == 'B' and p.resultado['horizonte_anios'] == 30
    c = next(f for f in z['comparativo'] if f['alternativa'] == 'C')
    assert 'C_PERD' in c['faltan'] and p.calculado
    with pytest.raises(VadError, match='neutro'):
        alt(reg, {'zonas': [{'zona': 'Z1', 'rama': 'mad', 'alternativas': [a('X', 1.0, neutro='otro')]}]},
            periodo=PERIODO)


def test_108_rf142_confiabilidad_de_la_red_adaptada_con_tasas_objetivo(reg):
    """108:RF-142 — un circuito de tres secciones (cabecera, reconectador y ramal sin protección, 150 clientes): con
    avería 0,1 y mantenimiento 0,05 por km-año (cero en la sección con TCT) y 2 h de reposición, SAIFI 0,55 y SAIDI
    1,1; el límite sale de la NTCSE registrada. Sin la distribución real, el % que excede se dice que falta."""
    conf = _fn('adaptadores.vad.red_adaptada', 'confiabilidad')
    circuito = {'circuito': 'A1', 'zona': 'Z', 'norma': 'NTCSE', 'nivel': 'MT', 'servicio': 'urbano',
                'sector_tipico': 'ST3',
                'secciones': [{'seccion': 'S0', 'longitud_km': 1, 'clientes': 0},
                              {'seccion': 'S1', 'padre': 'S0', 'longitud_km': 2, 'clientes': 100,
                               'proteccion': 'reconectador'},
                              {'seccion': 'S2', 'padre': 'S1', 'longitud_km': 1, 'clientes': 50, 'tct': True}]}
    tasas = {'falla_km_anio': {'Z': 0.1}, 'mantenimiento_km_anio': {'Z': 0.05}, 'reposicion_h': {'Z': 2}}
    p = conf(reg, {'tasas_objetivo': tasas, 'circuitos': [circuito]}, periodo=PERIODO)
    r = p.resultado['circuitos']['A1']
    assert r['saifi'] == pytest.approx(0.55) and r['saidi'] == pytest.approx(1.1) and r['limite_n'] is not None
    assert not p.calculado and 'distribución real' in p.hueco
    dist = [{'n': 1, 'd': 2}, {'n': 3, 'd': 6}]
    q = conf(reg, {'tasas_objetivo': tasas, 'circuitos': [{**circuito, 'distribucion_real': dist}]}, periodo=PERIODO)
    assert q.calculado and 'Z / MT' in q.resultado['cuadro_21']


def test_108_rf143_equipos_mt_caracterizacion_y_entregables_del_anexo_6(reg):
    """108:RF-143 — un troncal de 22,9 kV y 70 km lleva los reconectadores del cuadro registrado (como mucho los de la
    serie); uno de 10 kV y 20 km, los suyos; el reconectador cuya prueba económica con Kim registrado se cumple
    conviene; el seccionalizador unipolar con más corriente que la registrada no; el cut-out con fusible y protector
    coordinados, sí. Sin los entregables registrados, se dice."""
    a6 = _fn('adaptadores.vad.red_adaptada', 'anexo6')
    rec = _valor(reg, 'vad.anexo6.equipos_mt.reconectadores')
    eco = {'Pmsalv': 10, 'Tfp': 0.5, 'Trep': 2, 'Laap': 10, 'CuENS': 1, 'Kadap': 1}

    def circ(nombre, kv, km, equipos=()):
        return {'circuito': nombre, 'potencia_max_kw': 500, 'tension_kv': kv, 'salidas_mt': 2, 'salidas_bt': 10,
                'proporcion_fases': {'trifasico': 0.7, 'monofasico': 0.3}, 'corriente_troncal_a': 40,
                'km_bt_por_sed': 0.5, 'troncal_km': km, 'equipos': list(equipos)}
    equipos = [{'id': 'R1', 'tipo': 'reconectador', 'costo': 500.0, **eco},
               {'id': 'SU', 'tipo': 'seccionalizador_unipolar', 'costo': 1.0, 'corriente_a': 60, **eco},
               {'id': 'F1', 'tipo': 'cut_out', 'fusible_a': 10, 'protector_a': 20}]
    entregables = {k: 'entregado' for k in _valor(reg, 'vad.anexo6.entregables')}
    datos = {'circuitos': [circ('R-229', 22.9, 70, equipos), circ('R-10', 10, 20)],
             'entregables': {**entregables, 'sectores_tipicos': ['ST4']}}
    p = a6(reg, datos, periodo=PERIODO)
    assert p.calculado, p.hueco
    c = p.resultado['circuitos']
    tope = int(rec['max_en_serie'])
    assert c['R-229']['reconectadores_cuadro'] == min(3, tope) and c['R-10']['reconectadores_cuadro'] == min(2, tope)
    ev = {e['equipo']: e for e in c['R-229']['equipos']}
    assert ev['R-229/R1']['limite'] == pytest.approx(10 * 0.5 * 2 * 10 * float(rec['Kim']))
    assert ev['R-229/R1']['conviene'] and not ev['R-229/SU']['conviene'] and ev['R-229/F1']['conviene']
    assert '22.9 kV / trifasico' in p.resultado['grupos']
    q = a6(reg, {**datos, 'entregables': {}}, periodo=PERIODO)
    assert not q.calculado and 'entregable' in q.hueco


def test_108_rf144_cuadro_18_y_conexiones_rurales(reg):
    """108:RF-144 — cada fila del Cuadro N° 18 registrado desde su lista detallada (10 × 100 = 1000), repartida a MT,
    SED y BT por el VNR eléctrico (60/20/20); las conexiones rurales de cada SER, cantidad × costo. Un ítem cuyo total
    no cuadra se rechaza."""
    c18 = _fn('adaptadores.vad.red_adaptada', 'cuadro_18')
    fila = [f[0] for f in _valor(reg, 'vad.req.6_8_3.cuadro_18')['filas'] if f[0] != 'Total Empresa'][5]
    item = {'descripcion': 'escritorio', 'cantidad': 10, 'precio_unitario': 100.0, 'costo_total': 1000.0}
    datos = {'listas': {fila: [item]}, 'vnr_electrico': {'MT': 600.0, 'SED': 200.0, 'BT': 200.0},
             'conexiones_rurales': [{'ser': 'SER1', 'cantidad': 10, 'costo_unitario': 50.0}]}
    p = c18(reg, datos, periodo=PERIODO)
    assert p.calculado, p.hueco
    assert p.resultado['cuadro_18'][fila] == {'cantidad': 10, 'total_miles': 1.0}
    assert p.resultado['reparto']['MT'] == pytest.approx(600) and p.resultado['conexiones_rurales'] == {'SER1': 500}
    with pytest.raises(VadError, match='costo total'):
        c18(reg, {'listas': {fila: [{**item, 'costo_total': 999.0}]}}, periodo=PERIODO)


# ----------------------------------------------------------------------------- RF-145: el paso de la línea
def test_108_rf145_las_partes_se_evaluan_juntas_y_cada_una_con_su_hueco(reg):
    """108:RF-145 — desde «complementos_tdr»: el COyM da los Cuadros N° 28 y 29, la acreditación sustenta el plan SMI,
    cada parte sin su sección queda con su hueco y una parte que falla no tumba las demás; cada unidad lleva su cita.
    Una parte que los TdR no tienen se rechaza."""
    ct = _mod('adaptadores.vad.complementos_tdr')
    datos = {'coym_actividades': {'actividades': _actividades(reg), 'indexacion': {'indicadores': _indices(reg)}},
             'cuadros_28_29': {'clientes_por_cargo': {'CFE': 75}},
             'acreditacion': {'proyectos': _proyectos(reg)[:1]},
             'plan_smi': _plan(reg, resultados_pilotos=['INN-1']),
             'compras': {'filas': []}}
    partes = ct.evaluar_complementos(reg, datos, periodo=PERIODO)
    assert partes['cuadros_28_29'].calculado and partes['coym_actividades'].calculado
    assert not partes['plan_smi'].calculado and 'INN-1' in partes['plan_smi'].hueco, 'solo valen pilotos SMI'
    assert not partes['compras'].calculado and 'compras' in partes['compras'].hueco
    assert 'complementos_tdr' in partes['zonificacion'].hueco
    js = ct.como_json(reg, partes)
    assert all(js['coym_actividades']['citas'].values()), js['coym_actividades']['citas']
    paso = ct.paso_de_linea(partes)
    assert paso['estado'] == 'PARCIAL' and 'coym_actividades' in paso['calculadas']
    with pytest.raises(VadError, match='no tienen'):
        ct.evaluar_complementos(reg, {'otra_cosa': {}}, periodo=PERIODO)
