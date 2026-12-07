"""Spec 108, T39 a T43 — el procedimiento del TdR del VAD desde la biblioteca normativa y el espacio (108:RF-35 a RF-44).

Usuario, 2026-12-06: «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus normativas», y cada módulo lee su norma de
la biblioteca normativa del conversor. El periodo del estudio sale del grupo que registra el TdR, las etapas del numeral
4.1 están en el registro con su cita, el caso se arma con las fuentes vinculadas del espacio y lo que falta se nombra.

Sin datos de ninguna empresa: los registros sintéticos usan periodos lejanos y los espacios, redes de juguete. Las
funciones nuevas se buscan con ``getattr`` para que, sin ellas, la prueba falle por aserción y no por importación.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import biblioteca_normativa as bn
from convertersmartgrid.aplicacion import fuentes_empresa as fe
from convertersmartgrid.aplicacion.vad import VadError
from convertersmartgrid.aplicacion.vad import pide_vad
from convertersmartgrid.aplicacion.vad.anexo2 import cargar_formatos
from convertersmartgrid.dominio import util
from convertersmartgrid.dominio.registro_normativo import RegistroError, cargar_registro

RAIZ = Path(__file__).resolve().parents[1]
ACTO_ANEXO = 'tdr-vad-2026-anexo-r033'


def _procedimiento():
    try:
        from convertersmartgrid.aplicacion.vad import procedimiento
    except ImportError:
        return None
    return procedimiento


def _fn(nombre: str):
    mod = _procedimiento()
    fn = getattr(mod, nombre, None) if mod is not None else None
    assert callable(fn), f'falta vad.procedimiento.{nombre} (108 T39 a T42)'
    return fn


def _biblioteca(tmp_path, capa: Path | None = None):
    return bn.cargar_biblioteca(raiz=RAIZ, capa_usuario=capa or (tmp_path / 'capa_vacia'))


def _vinculos() -> dict:
    return json.loads((RAIZ / 'config' / 'modulos' / 'vinculos.json').read_text(encoding='utf-8'))


def _registro_sintetico(tmp_path, reglas: list[dict], acto: str = 'tdr-sintetico') -> object:
    datos = {'esquema': 'registro_normativo_v1', 'normas': [{
        'acto': acto, 'titulo': 'TdR sintético', 'estado_juridico': 'vigente_comprobada', 'sha256': 'd' * 64,
        'vigencia_desde': '2001-01-01', 'version': 'S1', 'reglas': reglas}]}
    carpeta = tmp_path / f'reg_{acto}_{len(reglas)}'
    carpeta.mkdir()
    (carpeta / 'tdr.json').write_text(json.dumps(datos), encoding='utf-8')
    return cargar_registro(carpeta)


def _regla_grupo(grupo: int, periodo: str) -> dict:
    return {'clave': f'vad.grupo.{grupo}.periodo', 'valor': periodo, 'articulo_o_anexo': 'Cuadro sintético',
            'lineas': str(grupo), 'cita_literal': f'«grupo {grupo}»'}


# --- RF-35 a RF-38: el periodo del grupo y el TdR de la biblioteca ------------------------------------------------


def test_108_rf35_rf36_el_periodo_sale_de_la_regla_del_grupo(tmp_path):
    """108:RF-35, 108:RF-36 — el periodo del estudio es el de la regla del grupo del TdR elegido; con dos registros
    sintéticos, dos periodos; un grupo que el TdR no registra se rechaza nombrando la regla, sin suponer un periodo."""
    periodo_del_grupo = _fn('periodo_del_grupo')
    a = _registro_sintetico(tmp_path, [_regla_grupo(1, '2041-2045'), _regla_grupo(2, '2042-2046')])
    b = _registro_sintetico(tmp_path, [_regla_grupo(1, '2051-2055')], acto='tdr-otro')
    assert periodo_del_grupo(a, 1, 'tdr-sintetico') == '2041-2045'
    assert periodo_del_grupo(a, 2, 'tdr-sintetico') == '2042-2046'
    assert periodo_del_grupo(b, 1, 'tdr-otro') == '2051-2055'
    with pytest.raises(VadError, match=r'vad\.grupo\.3\.periodo'):
        periodo_del_grupo(a, 3, 'tdr-sintetico')
    with pytest.raises(VadError, match='no-existe'):
        periodo_del_grupo(a, 1, 'no-existe')


def test_108_rf35_con_la_biblioteca_real_el_periodo_es_el_del_cuadro_1(tmp_path):
    """108:RF-35 — con la biblioteca real, el periodo del grupo sale de su regla del Cuadro N° 1, tanto si se elige el
    anexo vigente de los TdR como la resolución que los aprueba (que no trae reglas propias)."""
    periodo_del_grupo = _fn('periodo_del_grupo')
    reg = _biblioteca(tmp_path)
    for grupo in (1, 2):
        registrado = str(reg.regla(f'vad.grupo.{grupo}.periodo').regla.valor)
        assert periodo_del_grupo(reg, grupo, ACTO_ANEXO) == registrado
        assert periodo_del_grupo(reg, grupo, 'rcd-174-2025-os-cd') == registrado


def test_108_rf37_las_opciones_son_las_normas_que_registran_grupos(tmp_path):
    """108:RF-37 — las opciones del TdR son solo las normas de la biblioteca con grupos de fijación del VAD, cada una
    con su versión, su estado, si obliga y el periodo de cada grupo con su cita."""
    opciones_tdr = _fn('opciones_tdr')
    reg = _biblioteca(tmp_path)
    opciones = opciones_tdr(reg, '2026-12-06')
    assert [o.acto for o in opciones] == [ACTO_ANEXO]
    o = opciones[0]
    assert o.version and o.estado == 'vigente_comprobada' and o.obliga is True
    assert [g.grupo for g in o.grupos] == [1, 2]
    for g in o.grupos:
        assert g.periodo == str(reg.regla(f'vad.grupo.{g.grupo}.periodo').regla.valor)
        assert g.articulo and (g.lineas or g.pagina)


def test_108_rf38_una_regla_de_la_capa_del_usuario_entra_en_las_opciones_y_en_el_periodo(tmp_path):
    """108:RF-38 — una regla que el usuario añade a la biblioteca (un grupo nuevo del TdR) la usan las opciones y el
    periodo del estudio sin cambiar el código."""
    opciones_tdr, periodo_del_grupo = _fn('opciones_tdr'), _fn('periodo_del_grupo')
    capa = tmp_path / 'capa'
    capa.mkdir()
    (capa / 'grupo3.json').write_text(json.dumps({
        'esquema': 'registro_normativo_v1', 'amplia': ACTO_ANEXO, 'reglas': [_regla_grupo(3, '2061-2065')]}),
        encoding='utf-8')
    reg = _biblioteca(tmp_path, capa)
    assert [g.grupo for g in opciones_tdr(reg)[0].grupos] == [1, 2, 3]
    assert periodo_del_grupo(reg, 3, ACTO_ANEXO) == '2061-2065'


# --- RF-39: las etapas registradas ----------------------------------------------------------------------------------


def _regla_o_none(reg, clave):
    try:
        return reg.regla(clave)
    except RegistroError:
        return None


def test_108_rf39_las_cuatro_etapas_estan_registradas_con_su_cita(tmp_path):
    """108:RF-39 — la biblioteca trae las cuatro etapas del numeral 4.1 del TdR vigente (I a IV, numerales 4.1.1 a
    4.1.4), con su alcance y su cita; la I lleva los formatos A del Anexo 2 y la II los B."""
    rv = _regla_o_none(_biblioteca(tmp_path), 'vad.etapas')
    assert rv is not None, 'la biblioteca no registra vad.etapas'
    assert rv.regla.citada and rv.obligatoria and rv.norma.acto == ACTO_ANEXO
    etapas = rv.regla.valor
    assert [e['numero'] for e in etapas] == ['I', 'II', 'III', 'IV']
    assert [e['numeral'] for e in etapas] == ['4.1.1', '4.1.2', '4.1.3', '4.1.4']
    assert [e.get('formatos', '') for e in etapas] == ['A', 'B', '', '']
    assert all(e['nombre'] and e['alcance'] for e in etapas)
    etapas_registradas = _fn('etapas_registradas')
    leidas, hueco = etapas_registradas(_biblioteca(tmp_path))
    assert hueco == '' and [e.numero for e in leidas] == ['I', 'II', 'III', 'IV']


def test_108_rf39_sin_la_regla_de_las_etapas_es_un_hueco_con_su_nombre(tmp_path):
    """108:RF-39 — un registro sin ``vad.etapas`` no da etapas supuestas: da un hueco que nombra la regla."""
    etapas_registradas = _fn('etapas_registradas')
    etapas, hueco = etapas_registradas(_registro_sintetico(tmp_path, [_regla_grupo(1, '2041-2045')]))
    assert etapas == () and 'vad.etapas' in hueco


# --- RF-40 a RF-42 y RF-47: el caso desde el espacio y el inventario del expediente VNR-GIS ------------------------


def _inventario_minimo() -> dict:
    """Un inventario inventado con la forma del contrato ``inventario_vnr_v1`` (108:RF-47): dos sistemas típicos, un
    tramo de MT con su traza, una SED con su punto y el VNR de referencia."""
    return {
        'contrato': 'inventario_vnr_v1',
        'expediente': {'fuente': 'vnr_gis', 'huella': 'a' * 64, 'fecha_corte': '2041-04-30', 'crs': 'EPSG:0000',
                       'ficheros': [{'nombre': 'red.bak', 'sha256': 'b' * 64}, {'nombre': 'param.bak', 'sha256': 'c' * 64}]},
        'sistemas': [
            {'sistema': 'SA', 'sector_tipico': '2', 'elementos': [
                {'elemento': 'tramo_mt', 'codigo_vnr': 'MT-SINT-1', 'cantidad': 1.5, 'unidad': 'km',
                 'traza': {'tipo': 'LineString', 'coordenadas': [[0.0, 0.0], [1.0, 1.0]]}},
                {'elemento': 'sed', 'codigo_vnr': 'SED-SINT-1', 'cantidad': 1, 'unidad': 'u',
                 'traza': {'tipo': 'Point', 'coordenadas': [1.0, 1.0]}}]},
            {'sistema': 'SB', 'sector_tipico': '4', 'elementos': [
                {'elemento': 'tramo_bt', 'codigo_vnr': 'BT-SINT-1', 'cantidad': 0.4, 'unidad': 'km',
                 'traza': {'tipo': 'LineString', 'coordenadas': [[2.0, 2.0], [2.5, 2.0]]}}]}],
        'vnr': {'moneda': 'XUS', 'total': 30.0, 'por_sistema': {'SA': 20.0, 'SB': 10.0},
                'sicodi': {'huella': 'd' * 64}, 'guia': 'vnr.formula'},
    }


def _inventario(espacio: Path, datos: dict | None = None) -> Path:
    destino = espacio / 'derivados' / 'vnr' / 'inventario_vnr.json'
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(datos or _inventario_minimo()), encoding='utf-8')
    return destino


def test_108_rf47_el_contrato_del_inventario_vnr_se_valida_nombrando_lo_que_falta(tmp_path):
    """108:RF-47 — el inventario que el VAD consume del expediente VNR-GIS se valida por su forma: el mínimo pasa; sin
    la huella del expediente, sin código VNR o sin la traza de un tramo se rechaza nombrando el sistema, el elemento y
    la clave, sin rellenar nada."""
    validar = _fn('validar_inventario_vnr')
    assert validar(_inventario_minimo())['sistemas'][0]['sistema'] == 'SA'
    malo = _inventario_minimo()
    malo['expediente']['huella'] = ''
    with pytest.raises(VadError, match='huella'):
        validar(malo)
    malo = _inventario_minimo()
    del malo['sistemas'][0]['elementos'][0]['codigo_vnr']
    with pytest.raises(VadError, match=r'SA.*tramo_mt.*codigo_vnr'):
        validar(malo)
    malo = _inventario_minimo()
    malo['sistemas'][1]['elementos'][0]['traza'] = None
    with pytest.raises(VadError, match=r'SB.*tramo_bt.*traza'):
        validar(malo)
    malo = _inventario_minimo()
    malo['contrato'] = 'otro'
    with pytest.raises(VadError, match='inventario_vnr_v1'):
        validar(malo)


def test_108_rf47_con_expediente_el_caso_toma_sus_sistemas_y_su_inventario(tmp_path):
    """108:RF-47 — con el inventario del expediente en el espacio, el caso lleva sus sistemas típicos, la huella del
    expediente y, por sistema, su parte del inventario con sus elementos; sin él, el caso lo dice como fuente que falta."""
    caso_del_espacio = _fn('caso_del_espacio')
    espacio = tmp_path / 'esp'
    _red(espacio, {'SA': ['A1'], 'SB': ['B1']})
    caso = caso_del_espacio(espacio, espacio / 'caso')
    exp = next(f for f in caso['fuentes'] if f['clase'] == 'expediente_vnr')
    assert exp['presente'] is False and exp['motivo']
    _inventario(espacio)
    caso = caso_del_espacio(espacio, espacio / 'caso2')
    exp = next(f for f in caso['fuentes'] if f['clase'] == 'expediente_vnr')
    assert exp['presente'] is True and exp['huella'] == 'a' * 64
    assert sorted(caso['sistemas']) == ['SA', 'SB'] and caso['sistemas']['SA'] == {'inventario_vnr': 'inventario_SA.json'}
    parte = json.loads((espacio / 'caso2' / 'inventario_SA.json').read_text(encoding='utf-8'))
    assert parte['sector_tipico'] == '2' and [e['codigo_vnr'] for e in parte['elementos']] == ['MT-SINT-1', 'SED-SINT-1']
    assert parte['expediente']['huella'] == 'a' * 64 and parte['vnr'] == 20.0
    malo = _inventario_minimo()
    malo['expediente']['huella'] = ''
    _inventario(espacio, malo)
    with pytest.raises(VadError, match='huella'):
        caso_del_espacio(espacio, espacio / 'caso3')


def _red(espacio: Path, sistemas: dict[str, list[str]]) -> None:
    canonical = {'systems': [{'system_id': s} for s in sistemas],
                 'feeders': [{'feeder_id': f, 'system_id': s} for s, fs in sistemas.items() for f in fs]}
    fe.guardar_red(espacio, fuente='vnr', empresa='Distribuidora Sintética Sur', canonical=canonical,
                   alimentadores=[f for fs in sistemas.values() for f in fs])


def test_108_rf40_el_caso_sale_de_los_sistemas_de_la_red_del_espacio(tmp_path):
    """108:RF-40 — el caso desde el espacio trae los sistemas eléctricos de la red convertida, con su origen y la huella
    de cada fuente vinculada que usó; con otra red, otros sistemas."""
    caso_del_espacio = _fn('caso_del_espacio')
    for n, sistemas in enumerate(({'SA': ['A1', 'A2'], 'SB': ['B1']}, {'SZ': ['Z1']})):
        espacio = tmp_path / f'esp{n}'
        _red(espacio, sistemas)
        caso = caso_del_espacio(espacio, espacio / 'vad' / 'e' / 'caso')
        datos = json.loads((espacio / 'vad' / 'e' / 'caso' / 'sistemas.json').read_text(encoding='utf-8'))
        assert sorted(datos['sistemas']) == sorted(sistemas) == sorted(caso['sistemas'])
        assert datos['origen'] == 'espacio'
        red = next(f for f in datos['fuentes'] if f['clase'] == 'red_convertida')
        assert red['presente'] and red['huella'] == fe.red_del_espacio(espacio)['huella']


def test_108_rf42_sin_red_o_sin_sistemas_no_hay_caso_del_espacio(tmp_path):
    """108:RF-42 — sin la red convertida, o con una red sin sistemas eléctricos (la de un TXT), el caso desde el espacio
    se rechaza nombrando lo que falta; no se inventa ningún sistema."""
    caso_del_espacio = _fn('caso_del_espacio')
    with pytest.raises(VadError, match='red convertida'):
        caso_del_espacio(tmp_path / 'vacio', tmp_path / 'vacio' / 'caso')
    espacio = tmp_path / 'txt'
    fe.guardar_red(espacio, fuente='txt', alimentadores=['A1'])
    with pytest.raises(VadError, match='sistemas eléctricos'):
        caso_del_espacio(espacio, espacio / 'caso')
    assert not (espacio / 'caso' / 'sistemas.json').exists()


def test_108_rf41_cada_formato_y_cada_paso_con_su_fuente_o_su_hueco(tmp_path):
    """108:RF-41 — el inventario VNR (A-I) sale de la red convertida y del SICODI, la información técnica (A-VI) de la
    medición, y la contable, la comercial y la de costos no tienen fuente en el espacio: hueco con su nombre. Una fuente
    vinculada que falta se dice; cuando llega, cambia el estado. Cada paso de la empresa modelo nombra su fuente."""
    fuentes_del_caso = _fn('fuentes_del_caso')
    formatos = cargar_formatos(RAIZ / 'config' / 'vad' / 'anexo2_formatos.json')
    espacio = tmp_path / 'esp'
    _red(espacio, {'SA': ['A1']})
    r = fuentes_del_caso(espacio, formatos, _vinculos())
    por_id = {f['id']: f for f in r['formatos']}
    assert set(por_id) == {f.id for f in formatos.todos()}, 'cada formato del Anexo 2 se dice'
    assert por_id['A-I-1']['fuentes'] == ['expediente_vnr', 'sicodi'] and por_id['A-I-1']['estado'] == 'falta_fuente'
    assert 'sicodi' in por_id['A-I-1']['motivo']
    assert por_id['A-VI']['fuentes'] == ['medicion']
    for f in formatos.todos():
        if f.categoria in ('contable', 'comercial', 'costos'):
            assert por_id[f.id]['estado'] == 'sin_fuente' and por_id[f.id]['motivo'], f.id
    pasos = {p['paso']: p for p in r['pasos']}
    assert pasos['modelo_rural']['fuente'] == 'expediente_vnr' and not pasos['modelo_rural']['presente']
    assert pasos['dimensionamiento']['fuente'] == 'red_convertida' and pasos['dimensionamiento']['presente']
    assert pasos['costo_estandar']['fuente'] == 'sicodi' and not pasos['costo_estandar']['presente']
    assert pasos['calidad']['fuente'] == 'interrupciones'
    sicodi = tmp_path / 'sicodi.xlsx'
    sicodi.write_bytes(b'sintetico')
    fe.registrar(espacio, 'sicodi', sicodi)
    r = fuentes_del_caso(espacio, formatos, _vinculos())
    a1 = {f['id']: f for f in r['formatos']}['A-I-1']
    assert a1['estado'] == 'falta_fuente' and 'expediente_vnr' in a1['motivo'] and 'sicodi' not in a1['motivo']
    _inventario(espacio)
    r = fuentes_del_caso(espacio, formatos, _vinculos())
    assert {f['id']: f for f in r['formatos']}['A-I-1']['estado'] == 'fuente_en_el_espacio'
    assert {p['paso']: p for p in r['pasos']}['modelo_rural']['presente']
    assert {p['paso']: p for p in r['pasos']}['costo_estandar']['presente']


def test_108_rf41_una_fuente_que_no_esta_vinculada_al_vad_es_un_hueco(tmp_path):
    """108:RF-41 — si la matriz de vínculos deja de vincular una fuente al VAD, sus formatos no la usan en silencio: la
    nombran como no vinculada."""
    fuentes_del_caso = _fn('fuentes_del_caso')
    formatos = cargar_formatos(RAIZ / 'config' / 'vad' / 'anexo2_formatos.json')
    vinculos = _vinculos()
    vinculos['modulos']['vad']['compartidas'] = [c for c in vinculos['modulos']['vad']['compartidas']
                                                if c['clase'] != 'medicion']
    r = fuentes_del_caso(tmp_path / 'esp', formatos, vinculos)
    a6 = {f['id']: f for f in r['formatos']}['A-VI']
    assert a6['estado'] == 'sin_fuente' and 'medicion' in a6['motivo'] and 'vínculos' in a6['motivo']


# --- RF-43: las etapas con su estado --------------------------------------------------------------------------------


def test_108_rf43_las_etapas_en_su_orden_con_su_estado_y_lo_que_falta(tmp_path):
    """108:RF-43 — sin armar, las cuatro etapas salen «sin_empezar» con lo que les falta; con la línea completa en la II
    y la IV, esas quedan «completa»; la III nombra los rubros que el conversor no calcula; la I, los formatos sin
    fuente. Cada etapa lleva su numeral y su cita."""
    procedimiento = _fn('procedimiento')
    reg = _biblioteca(tmp_path)
    formatos = cargar_formatos(RAIZ / 'config' / 'vad' / 'anexo2_formatos.json')
    espacio = tmp_path / 'esp'
    _red(espacio, {'SA': ['A1']})
    p = procedimiento(reg, espacio, formatos, _vinculos(), armado=None, linea=None)
    assert p['hueco'] == '' and [e['numero'] for e in p['etapas']] == ['I', 'II', 'III', 'IV']
    assert all(e['estado'] == 'sin_empezar' and e['falta'] and e['numeral'] and e['cita'] for e in p['etapas'])
    ok = {'estado': 'OK'}
    linea = {'terminada': True, 'pasos': {k: ok for k in ('modelo_rural', 'dimensionamiento', 'costo_estandar',
                                                          'calidad', 'explotacion', 'resultados', 'tablas', 'informes')}
             | {'pide': {'estado': 'SIN_ENTRADA', 'motivo': 'el caso no trae el PIDE aprobado («estudio.pide»)'}}}
    armado = {'terminado': True, 'sistemas': {'SA': {'estado': 'OK', 'pasos': {}, 'sin_entrada': ['anexo2']}}}
    p = procedimiento(reg, espacio, formatos, _vinculos(), armado=armado, linea=linea)
    estado = {e['numero']: e for e in p['etapas']}
    assert estado['II']['estado'] == 'completa' and estado['II']['falta'] == []
    assert estado['IV']['estado'] == 'completa'
    assert estado['III']['estado'] == 'incompleta'
    assert any('PIDE' in f for f in estado['III']['falta'])
    assert any('reajuste' in f for f in estado['III']['falta'])
    assert estado['I']['estado'] == 'incompleta' and any('A-II' in f for f in estado['I']['falta'])


def test_108_rf43_sin_la_regla_de_las_etapas_el_procedimiento_lo_dice(tmp_path):
    """108:RF-43, 108:RF-39 — con un registro sin etapas, el procedimiento no inventa ninguna y da el hueco."""
    procedimiento = _fn('procedimiento')
    formatos = cargar_formatos(RAIZ / 'config' / 'vad' / 'anexo2_formatos.json')
    p = procedimiento(_registro_sintetico(tmp_path, []), tmp_path / 'esp', formatos, _vinculos(), armado=None,
                      linea=None)
    assert p['etapas'] == [] and 'vad.etapas' in p['hueco']


# --- RF-44: el contrato del motor por año de la 030 (T38) --------------------------------------------------------


def _cabecera(anio_base: int = 2041) -> dict:
    return {'id': 'pide-sint', 'estado': 'aprobado', 'acto_aprobacion': 'acto-sintetico', 'periodo': '2041-2045',
            'moneda': 'XUS', 'huella': 'e' * 64, 'anio_base': anio_base,
            'niveles': {'N1': {'oym': [0, 0, 0, 0], 'demanda': [1, 1, 1, 1]}}}


def _registro_anualidad(tmp_path, tasa=0.25, vida=10):
    reglas = [{'clave': c, 'valor': v, 'cita_literal': f'«{c}»', 'lineas': '1'} for c, v in (
        ('vad.vida_util_anios', vida), ('vad.tasa_actualizacion', tasa))]
    return _registro_sintetico(tmp_path, reglas, acto='tdr-anualidad')


def test_108_rf44_las_filas_del_motor_sin_costo_o_sin_nivel_se_rechazan_nombrando_la_obra(tmp_path):
    """108:RF-44 — las filas del motor por año como salen hoy de la 030 (nombre, año, alimentador y variación) no dan un
    PIDE v2: se rechazan nombrando cada obra y el campo que falta, sin inventar su costo."""
    desde_motor = getattr(pide_vad, 'pide_v2_desde_motor', None)
    assert callable(desde_motor), 'falta pide_vad.pide_v2_desde_motor (108 T43)'
    hoy = [{'nombre': 'Banco 1', 'anio': 1, 'alimentador': 'S1-A1', 'variacion': 'v1'},
           {'nombre': 'Recalibre', 'anio': 2, 'alimentador': 'S1-A2', 'variacion': 'v2', 'costo': 50.0}]
    with pytest.raises(VadError) as exc:
        desde_motor(hoy, cabecera=_cabecera())
    texto = str(exc.value)
    assert 'Banco 1' in texto and '«costo»' in texto and '«nivel»' in texto and 'Recalibre' in texto
    assert tuple(pide_vad.CAMPOS_PARA_EL_VAD) == ('costo', 'nivel')


def test_108_rf44_con_costo_y_nivel_el_pide_v2_da_la_anualidad_a_mano(tmp_path):
    """108:RF-44 — con el costo y el nivel en cada fila (una por variación de la misma obra), el PIDE v2 junta la obra
    una vez y su anualidad, desde su año de entrada, cuadra con el cálculo a mano."""
    desde_motor = getattr(pide_vad, 'pide_v2_desde_motor', None)
    assert callable(desde_motor), 'falta pide_vad.pide_v2_desde_motor (108 T43)'
    filas = [{'nombre': 'Banco 1', 'anio': 1, 'alimentador': 'S1-A1', 'variacion': f'v{k}', 'costo': 80.0,
              'nivel': 'N1'} for k in (1, 2)] + [
             {'nombre': 'Terna', 'anio': 3, 'alimentador': 'S1-A2', 'variacion': 'v3', 'costo': 20.0, 'nivel': 'N1'}]
    pide = desde_motor(filas, cabecera=_cabecera())
    assert pide.contrato == pide_vad.CONTRATO_V2 and len(pide.obras) == 2
    r = pide_vad.anualidad_por_anio(_registro_anualidad(tmp_path), pide.obras, anios=4)
    f = util.frc(0.25, 10)
    assert r.anualidad == pytest.approx((0, 80 * f, 80 * f, 100 * f, 100 * f))


# --- RF-45: la metodología del VAD por las etapas de la biblioteca ------------------------------------------------


FUENTE_ETAPAS = f'normativa:{ACTO_ANEXO}#vad.etapas'
NUMERALES = ('4.1.1', '4.1.2', '4.1.3', '4.1.4')


def test_108_rf45_el_corpus_del_asistente_trae_las_etapas_con_sus_numerales():
    """108:RF-45 — el corpus normativo del asistente (los trozos de la biblioteca) contiene la regla de las etapas del
    VAD con los cuatro numerales del TdR y su cita literal."""
    from convertersmartgrid.aplicacion.asistente.corpus_normativo import biblioteca, trozos
    textos = {f: t for f, t, _v in trozos(biblioteca(RAIZ))}
    assert FUENTE_ETAPAS in textos, 'el corpus no trae vad.etapas'
    texto = textos[FUENTE_ETAPAS]
    assert all(n in texto for n in NUMERALES)
    assert 'Creación de la empresa modelo eficiente' in texto and 'Determinación del VAD' in texto


def test_108_rf45_como_se_elabora_el_vad_sigue_las_etapas_citando_su_numeral():
    """108:RF-45 — la respuesta del asistente a «¿Cómo se elabora el VAD según la normativa vigente?»
    (``metodologia_de``) sigue las cuatro etapas en su orden; cada paso dice su numeral y cita ``vad.etapas``, y esa
    cita la verifica la biblioteca."""
    from convertersmartgrid.aplicacion.asistente.corpus_normativo import biblioteca, metodologia_de, verificar
    r = metodologia_de(RAIZ, 'vad')
    pasos = r['secuencia']
    assert len(pasos) >= 4
    for paso, numero, numeral in zip(pasos[:4], ('I', 'II', 'III', 'IV'), NUMERALES):
        assert paso['texto'].startswith(f'Etapa {numero} ') and f'numeral {numeral}' in paso['texto'], paso['texto']
        assert FUENTE_ETAPAS in paso['citas']
    cita = next((c for c in r['citas'] if c['fuente'] == FUENTE_ETAPAS), None)
    assert cita is not None and verificar(biblioteca(RAIZ), cita['fuente'], cita['texto'])
    assert not any(h.startswith('etapas') for h in r['huecos'])


def test_108_rf45_sin_la_regla_de_las_etapas_la_metodologia_lo_dice(tmp_path):
    """108:RF-45 — con un registro sin ``vad.etapas``, la metodología del VAD no inventa etapas: lo dice como hueco."""
    from convertersmartgrid.dominio.metodologia_entregables import metodologia
    met = metodologia(_registro_sintetico(tmp_path, [_regla_grupo(1, '2041-2045')]), 'vad')
    assert any(h.startswith('etapas') and 'vad.etapas' in h for h in met.huecos)
    assert not any(p.texto.startswith('Etapa ') for p in met.secuencia)


# --- RF-46: la norma de los sectores típicos ----------------------------------------------------------------------


ACTO_SECTORES = 'rd-204-2025-minem-dge'


def test_108_rf46_la_norma_de_sectores_tipicos_esta_registrada_articulo_por_articulo(tmp_path):
    """108:RF-46 — la biblioteca registra la resolución que establece los Sectores de Distribución Típicos de las
    fijaciones del VAD de 2026 y 2027: vigente con su huella y su fecha, y cada artículo que el VAD usa con su cita."""
    reg = _biblioteca(tmp_path)
    norma = reg.normas.get(ACTO_SECTORES)
    assert norma is not None, f'la biblioteca no registra {ACTO_SECTORES}'
    assert norma.estado_juridico == 'vigente_comprobada' and len(norma.sha256) == 64
    assert norma.vigencia_desde == '2025-11-17' and norma.obligatoria_en('2026-12-06')
    claves = {r.clave: r for r in norma.reglas}
    esperadas = ('vad.sectores_tipicos', 'vad.sectores_tipicos.ser', 'vad.sectores_tipicos.calificacion',
                 'vad.sectores_tipicos.indicadores', 'vad.sectores_tipicos.nivel_1', 'vad.sectores_tipicos.nivel_2')
    assert set(esperadas) <= set(claves), sorted(set(esperadas) - set(claves))
    assert all(claves[c].citada and claves[c].articulo_o_anexo for c in esperadas)
    assert [s['sector'] for s in claves['vad.sectores_tipicos'].valor] == ['1', '2', '3', '4', 'SER']
    n1 = claves['vad.sectores_tipicos.nivel_1'].valor
    assert (n1['st2']['i1_menor_a'], n1['st2']['i2_mayor_a'], n1['st3']['i1_menor_a'], n1['st3']['i3_menor_a']) == (
        0.54, 2.53, 1.85, 3395)
