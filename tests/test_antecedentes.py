"""Antecedentes vigentes de VAD, VNR y PIDE (spec 116) y obras del PIDE aprobado (072:RF-77 a RF-86).

Empresas, periodos, alimentadores y cifras inventados (116:RF-17). La prueba con datos reales lee la configuración
local de los antecedentes por ``CSG_ANTECEDENTES`` (fuera de git) y nunca escribe en ella.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores import antecedentes as ad
from convertersmartgrid.aplicacion import antecedentes as ap
from convertersmartgrid.dominio import antecedentes as do

RAIZ = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ ayudantes
def _libro(ruta: Path, hojas: dict[str, list[list]]) -> Path:
    from openpyxl import Workbook

    libro = Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        h = libro.create_sheet(nombre)
        for f in filas:
            h.append(f)
    libro.save(ruta)
    return ruta


def _cartera_inversiones(ruta: Path) -> Path:
    """Forma de un libro de evaluación económica: una hoja de inversiones con ítem y componentes."""
    return _libro(ruta, {
        'Resumen': [['Evaluación económica'], ['VAN', 10]],
        'Costos de Inversion': [
            ['ITEM', 'ALIMENTADOR', 'AÑO INVERSIÓN', 'NOMBRE DE PROYECTO', 'Costo de Inversión Distribucion US$',
             'Costo de Inversión Transmisión US$', 'Costo de Inversión Total US$'],
            [1, 'QX-01', 2029, 'Remodelación por antigüedad del alimentador QX-01', 1000.0, 0, 1000.0],
            [2, 'QX-02', 2027, 'Instalación de regulador de tensión en QX-02', 250.5, 0, 250.5],
            [3, 'QX-03/QX-04', 2030, 'Transferencia de carga del QX-03 al QX-04', 400.0, 100.0, 500.0],
            [4, 'QX-05', 2031, 'Obra singular sin palabras conocidas', 10.0, 0, 10.0],
        ]})


def _cartera_por_sede(ruta: Path) -> Path:
    """Forma de un anexo por sede: título arriba, cabecera en la fila 4, año en dos cifras y una nota al final."""
    fila = ['Sistema Eléctrico', 'Sector Típico', 'Año', 'Alimentador', 'Nivel de Tensión (kV)',
            'Sección de Conductor / Equipamiento', 'Metrado', 'Costo de Inversión ($)', 'Costo Total ($)']
    return _libro(ruta, {
        'SEDE NORTE': [[], ['UUNN Norte'], [], fila,
                       ['Villa Alfa', 2, 23, '0101', 10, 'Cambio de calibre a 120 mm2', 2, 50.0, 100.0],
                       ['Villa Alfa', 2, 24, '0102', 10, 'Banco de condensadores 300 kvar', 1, 20.0, 20.0],
                       ['Nota: en azul lo nuevo']],
        'SEDE SUR': [[], ['UUNN Sur'], [], fila,
                     ['Villa Beta', 3, 25, 'SUR-01', 22.9, 'Recloser trifásico', 1, 30.0, 30.0]]})


def _registrar(raiz: Path, ruta: Path, **kw) -> ap.Antecedente:
    datos = {'entregable': 'pide', 'periodo': '2030', 'empresa': 'Empresa Inventada', 'rol': 'aprobado'} | kw
    return ap.registrar(raiz, datos.pop('entregable'), ruta, **datos)


# ------------------------------------------------------------------ catálogo (116 T1)
def test_catalogo_registra_con_huella_sin_copiar(tmp_path):
    """116:RF-1, RF-2 — el antecedente queda con entregable, periodo, empresa, rol, sha256 y ruta; no se copia."""
    origen = tmp_path / 'fuera' / 'cartera.xlsx'
    origen.parent.mkdir()
    _cartera_inversiones(origen)
    raiz = tmp_path / 'espacio'
    a = _registrar(raiz, origen)
    assert (a.entregable, a.periodo, a.empresa, a.rol) == ('pide', '2030', 'Empresa Inventada', 'aprobado')
    assert a.sha256 == hashlib.sha256(origen.read_bytes()).hexdigest()
    assert Path(a.ruta) == origen.resolve()
    indice = json.loads((raiz / 'fuentes' / 'antecedentes.json').read_text(encoding='utf-8'))
    assert indice['antecedentes'][0]['sha256'] == a.sha256
    assert not any(p.suffix == '.xlsx' for p in raiz.rglob('*')), 'el antecedente no se copia al espacio'
    assert _registrar(raiz, origen).id == a.id and len(ap.listar(raiz)) == 1, 'la misma huella no se duplica'


def test_catalogo_rechaza_rol_entregable_y_huella_falsa(tmp_path):
    """116:RF-1, RF-2 — sin rol o entregable válidos, o con una huella declarada que no es la del fichero, no entra."""
    origen = _cartera_inversiones(tmp_path / 'c.xlsx')
    with pytest.raises(do.AntecedenteError, match='rol'):
        _registrar(tmp_path, origen, rol='vigente')
    with pytest.raises(do.AntecedenteError, match='entregable'):
        _registrar(tmp_path, origen, entregable='pit')
    with pytest.raises(do.AntecedenteError, match='sha256'):
        _registrar(tmp_path, origen, sha256='0' * 64)


def test_catalogo_verifica_ruta_y_huella(tmp_path):
    """116:RF-3 — un antecedente movido o cambiado se dice con su ruta y su huella, y no sirve de referencia."""
    origen = _cartera_inversiones(tmp_path / 'c.xlsx')
    raiz = tmp_path / 'e'
    a = _registrar(raiz, origen)
    assert ap.verificar(a) == ''
    origen.write_bytes(origen.read_bytes() + b'x')
    motivo = ap.verificar(a)
    assert 'huella' in motivo and a.sha256[:16] in motivo
    ref, aviso = ap.referencia(raiz, 'pide')
    assert ref is None and 'huella' in aviso
    origen.unlink()
    assert 'no está' in ap.verificar(a)


def test_catalogo_vigente_por_periodo(tmp_path):
    """116:RF-4, RF-5 — el aprobado de periodo más reciente es el vigente; el anterior queda como antecedente."""
    viejo = _cartera_por_sede(tmp_path / 'viejo.xlsx')
    nuevo = _cartera_inversiones(tmp_path / 'nuevo.xlsx')
    raiz = tmp_path / 'e'
    _registrar(raiz, nuevo, periodo='2030')
    _registrar(raiz, viejo, periodo='2026')        # registrado después, pero de un periodo anterior
    v = ap.vigente(raiz, 'pide')
    assert v is not None and v.periodo == '2030'
    viejos = [a for a in ap.listar(raiz) if a.periodo == '2026']
    assert viejos and not viejos[0].vigente and viejos[0].rol == 'aprobado'
    assert ap.vigente(raiz, 'vad') is None
    ref, aviso = ap.referencia(raiz, 'vad')
    assert ref is None and 'sin referencia' in aviso


def test_catalogo_desde_configuracion_y_ejemplo_sin_datos(tmp_path):
    """116:RF-6, RF-17 — la configuración local registra todo; el ejemplo versionado no trae ninguna empresa."""
    c1 = _cartera_inversiones(tmp_path / 'c1.xlsx')
    c2 = _cartera_por_sede(tmp_path / 'c2.xlsx')
    config = tmp_path / 'antecedentes.json'
    config.write_text(json.dumps({'antecedentes': [
        {'entregable': 'pide', 'periodo': '2030', 'empresa': 'Empresa Inventada', 'rol': 'aprobado', 'ruta': str(c1),
         'total_control': 1760.5},
        {'entregable': 'pide', 'periodo': '2026', 'empresa': 'Empresa Inventada', 'rol': 'anterior', 'ruta': str(c2)}]}),
        encoding='utf-8')
    hechos, avisos = ap.registrar_configuracion(tmp_path / 'e', config)
    assert len(hechos) == 2 and not avisos
    assert ap.vigente(tmp_path / 'e', 'pide').total_control == 1760.5
    ejemplo = json.loads((RAIZ / 'config' / 'antecedentes.example.json').read_text(encoding='utf-8'))
    texto = json.dumps(ejemplo, ensure_ascii=False)
    assert ejemplo['antecedentes'] and all(a['empresa'].startswith('<') for a in ejemplo['antecedentes'])
    assert ':\\' not in texto and ':/' not in texto, 'el ejemplo no lleva rutas de un equipo'


def test_herramienta_registra_y_lista(tmp_path):
    """116:RF-6 — la herramienta registra desde la configuración y lista el catálogo, sin DIgSILENT."""
    c1 = _cartera_inversiones(tmp_path / 'c1.xlsx')
    config = tmp_path / 'a.json'
    config.write_text(json.dumps({'antecedentes': [{'entregable': 'pide', 'periodo': '2030', 'empresa': 'Empresa X',
                                                     'rol': 'aprobado', 'ruta': str(c1)}]}), encoding='utf-8')
    herramienta = [sys.executable, str(RAIZ / 'tools' / 'antecedentes.py')]
    r = subprocess.run(herramienta + ['--espacio', str(tmp_path / 'e'), '--registrar', str(config)],
                       capture_output=True, text=True, encoding='utf-8', check=False)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(herramienta + ['--espacio', str(tmp_path / 'e'), '--listar'],
                       capture_output=True, text=True, encoding='utf-8', check=False)
    assert r.returncode == 0 and 'pide' in r.stdout and '2030' in r.stdout and 'vigente' in r.stdout


# ------------------------------------------------------------------ comparación (116 T2)
def test_comparacion_igual_con_causa_sin_causa_y_huecos():
    """116:RF-7, RF-8, RF-9, RF-10 — cada cifra con su estado; sin causa o con huecos, no reproduce."""
    vigente = {'S1|VAD MT': 10.0, 'S1|VAD BT': 20.0, 'S1|Cargo fijo': 1.0, 'S2|VAD MT': 5.0}
    nuevo = {'S1|VAD MT': 10.0 * (1 + 5e-7), 'S1|VAD BT': 22.0, 'S1|Cargo fijo': 1.5, 'S3|VAD MT': 7.0}
    c = do.comparar_cifras(nuevo, vigente, causas={'S1|VAD BT': 'nueva resolución de costos'},
                           citas={'S1|VAD MT': 'libro › VAD › C5'})
    por = {f['clave']: f for f in c['filas']}
    assert por['S1|VAD MT']['estado'] == 'igual' and por['S1|VAD MT']['cita'] == 'libro › VAD › C5'
    assert por['S1|VAD BT']['estado'] == 'con_causa' and por['S1|VAD BT']['diferencia'] == pytest.approx(2.0)
    assert por['S1|Cargo fijo']['estado'] == 'sin_causa' and por['S1|Cargo fijo']['causa'] == ''
    assert por['S2|VAD MT']['estado'] == 'solo_vigente' and por['S2|VAD MT']['nuevo'] is None
    assert por['S3|VAD MT']['estado'] == 'solo_nuevo' and por['S3|VAD MT']['vigente'] is None
    assert c['resumen'] == {'igual': 1, 'con_causa': 1, 'sin_causa': 1, 'solo_vigente': 1, 'solo_nuevo': 1}
    assert c['reproduce'] is False
    estricta = do.comparar_cifras({'a': 1.0 + 1e-4}, {'a': 1.0}, tolerancia_rel=1e-6)
    holgada = do.comparar_cifras({'a': 1.0 + 1e-4}, {'a': 1.0}, tolerancia_rel=1e-3)
    assert estricta['filas'][0]['estado'] == 'sin_causa' and holgada['reproduce'] is True


def test_comparacion_lee_celdas_declaradas_del_vigente(tmp_path):
    """116:RF-7 — las celdas de resultado declaradas en el antecedente, con su cita, contra el cálculo nuevo."""
    libro = _libro(tmp_path / 'calculo.xlsx', {'VAD': [['Sistema', 'VAD MT', 'VAD BT'], ['S1', 12.5, 30.0]]})
    raiz = tmp_path / 'e'
    ap.registrar(raiz, 'vad', libro, periodo='2027', empresa='Empresa X', rol='aprobado',
                 celdas=[{'clave': 'S1|VAD MT', 'hoja': 'VAD', 'celda': 'B2'},
                         {'clave': 'S1|VAD BT', 'hoja': 'VAD', 'celda': 'C2'}])
    c = ap.comparar_con_vigente(raiz, 'vad', {'S1|VAD MT': 12.5, 'S1|VAD BT': 31.0},
                                causas={'S1|VAD BT': 'nuevo inventario'})
    assert c['reproduce'] is True and c['resumen']['igual'] == 1 and c['resumen']['con_causa'] == 1
    citas = {f['clave']: f['cita'] for f in c['filas']}
    assert c['antecedente']['periodo'] == '2027' and citas['S1|VAD MT'] == 'calculo.xlsx › VAD › B2'
    sin_celdas = tmp_path / 'e2'
    ap.registrar(sin_celdas, 'vad', libro, periodo='2027', empresa='Empresa X', rol='aprobado')
    with pytest.raises(do.AntecedenteError, match='celdas'):
        ap.comparar_con_vigente(sin_celdas, 'vad', {'S1|VAD MT': 1.0})


def test_comparacion_celdas_sumadas_y_con_factor(tmp_path):
    """116:RF-20 — el vigente de la empresa de prueba (VNR 2022) da el VNR de cada sistema en tres celdas (MT, BT y
    SED) y el total de la empresa en USD, no en miles como los formatos del conversor: una celda de resultado puede
    sumar varias de su hoja y llevar un factor, y su cita las nombra todas."""
    libro = _libro(tmp_path / 'resumen.xlsx', {'VNR': [['Sistema', 'MT', 'BT', 'SED', 'Total USD'],
                                                        ['S1', 10.0, 20.0, 5.0, 35000.0]]})
    raiz = tmp_path / 'e'
    ap.registrar(raiz, 'vnr', libro, periodo='2022', empresa='Empresa X', rol='aprobado',
                 celdas=[{'clave': 'C1 S1|total', 'hoja': 'VNR', 'suma': ['B2', 'C2', 'D2']},
                         {'clave': 'A1|total', 'hoja': 'VNR', 'celda': 'E2', 'factor': 0.001}])
    c = ap.comparar_con_vigente(raiz, 'vnr', {'C1 S1|total': 35.0, 'A1|total': 36.0},
                                causas={'A1|total': 'inventario real frente a la empresa modelo'})
    por = {f['clave']: f for f in c['filas']}
    assert por['C1 S1|total']['vigente'] == pytest.approx(35.0) and por['C1 S1|total']['estado'] == 'igual'
    assert por['C1 S1|total']['cita'] == 'resumen.xlsx › VNR › B2+C2+D2'
    assert por['A1|total']['vigente'] == pytest.approx(35.0) and por['A1|total']['estado'] == 'con_causa'
    assert por['A1|total']['cita'] == 'resumen.xlsx › VNR › E2 × 0.001'
    with pytest.raises(do.AntecedenteError, match='celda'):
        ap.registrar(raiz, 'vnr', libro, periodo='2022', empresa='Empresa X', rol='aprobado',
                     celdas=[{'clave': 'x', 'hoja': 'VNR'}])


def test_comparacion_desde_el_resultado_del_estudio_vnr(tmp_path):
    """116:RF-21 — ``--comparar`` toma el resultado del estudio VNR tal como lo deja la web (``resultado_vnr.json``,
    con sus formatos y el total en miles de cada uno) sin pasar las cifras a mano."""
    resultado = {'vnr_ie': 1.0, 'formatos': {'A1': {'titulo': 'Empresa', 'total_miles': 36.0, 'huecos': 0},
                                             'C1 S1': {'titulo': 'Sistema', 'total_miles': None, 'huecos': 2}}}
    assert ap.cifras_del_resultado(resultado) == {'A1|total': 36.0, 'C1 S1|total': None}
    assert ap.cifras_del_resultado({'A1|total': 3.0}) == {'A1|total': 3.0}      # las cifras sueltas, como antes
    libro = _libro(tmp_path / 'resumen.xlsx', {'VNR': [['Total'], [35.0]]})
    raiz = tmp_path / 'e'
    ap.registrar(raiz, 'vnr', libro, periodo='2022', empresa='Empresa X', rol='aprobado',
                 celdas=[{'clave': 'A1|total', 'hoja': 'VNR', 'celda': 'A2'}])
    entrada = tmp_path / 'resultado_vnr.json'
    entrada.write_text(json.dumps(resultado), encoding='utf-8')
    causas = tmp_path / 'causas.json'
    causas.write_text(json.dumps({'A1|total': 'inventario real'}), encoding='utf-8')
    r = subprocess.run([sys.executable, str(RAIZ / 'tools' / 'antecedentes.py'), '--espacio', str(raiz), '--comparar',
                        str(entrada), '--entregable', 'vnr', '--causas', str(causas), '--salida',
                        str(tmp_path / 'comparacion.xlsx')],
                       capture_output=True, text=True, encoding='utf-8', check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert '"con_causa": 1' in r.stdout and (tmp_path / 'comparacion.xlsx').is_file()
    # El libro de formatos del VNR: cada fila con su cantidad y su subtotal, con el grupo en la clave (el ítem A1 es la
    # red aérea MT y la SED monoposte), y el total; con partidas sin costo, la cantidad sí está.
    formatos = _libro(tmp_path / 'formatos_vnr.xlsx', {'A1': [
        ['Formato A1', 'Resumen'], ['Ámbito', 'empresa'],
        ['Grupo', 'Ítem', 'Descripción', 'Unidad', 'Cantidad (1)', 'Costo (2)', 'Subtotal (miles)', 'Partidas sin costo'],
        ['1', 'A1', 'Red Aérea', 'km', 12.5, None, None, 'AA05003: sin costo'],
        ['2', 'A1', 'SED Aérea Monoposte', 'unidad', 3, 5000.0, 15.0],
        [None, None, 'Total', None, None, None, None, 'sin total: hay partidas sin costo']]})
    assert ap.cifras_del_libro_vnr(formatos) == {'A1|1 A1|cantidad': 12.5, 'A1|1 A1|miles': None,
                                                 'A1|2 A1|cantidad': 3.0, 'A1|2 A1|miles': 15.0, 'A1|total': None}


def test_comparacion_cifras_del_vad_y_del_vnr():
    """116:RF-12 — el resultado del VAD por sistema y concepto y los formatos del VNR por formato e ítem."""
    from convertersmartgrid.aplicacion.vad.resultados_vad import ResultadoSistema, ResultadoVad, ValorVad
    from convertersmartgrid.aplicacion.vad.vnr_guia import FilaFormato, Formato

    vad = ResultadoVad(sistemas=(ResultadoSistema('S1', 'MT', (ValorVad('VAD MT', 3.0), ValorVad('VAD BT', None))),),
                       empresa=(ValorVad('VAD MT', 2.5),), estado='completo')
    # 116:RF-23: cada VAD lleva también su valor mensual («…|mensual»), sin valor si el resultado no lo trae.
    assert ap.cifras_de_vad(vad) == {'S1|VAD MT': 3.0, 'S1|VAD MT|mensual': None, 'S1|VAD BT': None,
                                     'S1|VAD BT|mensual': None, 'empresa|VAD MT': 2.5, 'empresa|VAD MT|mensual': None}
    import dataclasses

    campos = {f.name for f in dataclasses.fields(FilaFormato)}
    fila = FilaFormato(**{k: v for k, v in {'grupo': '1', 'item': '1.1', 'descripcion': 'Red aérea', 'unidad': 'km',
                                            'cantidad': 2.0, 'costo_unitario': 10.0, 'subtotal_miles': 0.02,
                                            'huecos': ()}.items() if k in campos})
    campos_f = {f.name for f in dataclasses.fields(Formato)}
    formato = Formato(**{k: v for k, v in {'codigo': 'A1', 'titulo': 'Resumen', 'ambito': '', 'moneda': 'US$',
                                           'filas': (fila,), 'total_miles': 0.02, 'sin_fila': ()}.items()
                         if k in campos_f})
    # 116:RF-21: las mismas claves que el libro (con el grupo, la cantidad y los miles), para que la comparación de la
    # web (108:RF-67) y la de la herramienta casen con las mismas celdas del vigente. Estudio real (2026-12-09): con
    # «A1|A1» la red aérea MT y la SED monoposte se pisaban, y ninguna clave casaba con las del vigente.
    assert ap.cifras_de_vnr([formato]) == {'A1|1 1.1|cantidad': 2.0, 'A1|1 1.1|miles': 0.02, 'A1|total': 0.02}


def test_antecedente_con_sus_libros_de_entrada_y_su_huella(tmp_path):
    """116:RF-22 — los libros de entrada del cálculo vigente (los «Inputs VAD») se registran con su huella, sin copiarlos,
    y el antecedente deja de servir si uno cambia o falta; un insumo que no existe no entra."""
    origen = _libro(tmp_path / 'vad.xlsx', {'Resumen VAD': [['VADMT', 5.0]]})
    opex = _libro(tmp_path / 'opex.xlsx', {'Opex': [['SISTEMA ELECTRICO', 'MT'], ['SE0001 Villa', 1.0]]})
    raiz = tmp_path / 'e'
    with pytest.raises(do.AntecedenteError, match='insumo'):
        _registrar(raiz, origen, entregable='vad', insumos={'opex': tmp_path / 'no_esta.xlsx'})
    a = _registrar(raiz, origen, entregable='vad', insumos={'opex': opex})
    assert [(i['clase'], i['sha256']) for i in a.insumos] == [('opex', hashlib.sha256(opex.read_bytes()).hexdigest())]
    assert ap.verificar(a) == ''
    assert not any(p.name == 'opex.xlsx' for p in raiz.rglob('*')), 'el insumo no se copia al espacio'
    opex.write_bytes(opex.read_bytes() + b'x')
    assert 'opex' in ap.verificar(a) and 'huella' in ap.verificar(a)


def test_cifras_del_resultado_del_vad_de_la_linea_en_mensual():
    """116:RF-23 — ``--comparar`` toma el ``resultados_vad.json`` de la línea del VAD tal como lo deja: cada concepto
    por sistema y empresa, el VAD con su mensual y el cargo fijo entre 12, para casar con el vigente en USD/kW-mes y
    USD/cliente-mes."""
    datos = {'estado': 'completo', 'motivos': [],
             'sistemas': {'SE0001': [{'concepto': 'VADMT', 'valor': 60.0, 'mensual': 5.0},
                                     {'concepto': 'CF', 'valor': 12.0, 'mensual': None}]},
             'empresa': [{'concepto': 'VADMT', 'valor': None, 'mensual': None}]}
    assert ap.cifras_del_resultado(datos) == {
        'SE0001|VADMT': 60.0, 'SE0001|VADMT|mensual': 5.0, 'SE0001|CF': 12.0, 'SE0001|CF|mensual': 1.0,
        'empresa|VADMT': None, 'empresa|VADMT|mensual': None}


def test_la_empresa_parcial_se_compara_con_su_causa_declarada():
    """116:RF-24 (108:RF-155) — caso real del 2026-12-09: el CF de la empresa de prueba es un hueco por 6 sistemas sin
    dato, y su celda del vigente (0,931 USD/cliente-mes) quedaba «solo en el vigente». El parcial ponderado entra en la
    cifra de la empresa y su motivo es la causa declarada de la diferencia; un concepto sin parcial sigue sin valor, con
    su motivo como causa: nunca «sin causa» ni un hueco escondido."""
    datos = {'estado': 'incompleto', 'motivos': [], 'sistemas': {},
             'empresa': [{'concepto': 'CF', 'valor': None, 'mensual': None, 'parcial': 11.16,
                          'motivo_parcial': 'ponderado por NCL con 16 de 22 sistemas; sin dato: SE0049'},
                         {'concepto': 'VADMT', 'valor': None, 'mensual': None, 'parcial': None, 'motivo_parcial': '',
                          'motivo': 'VADMT es un hueco en: SE0043'}]}
    cifras = ap.cifras_del_resultado(datos)
    assert cifras['empresa|CF'] == pytest.approx(11.16) and cifras['empresa|CF|mensual'] == pytest.approx(0.93)
    assert cifras['empresa|VADMT'] is None and cifras['empresa|VADMT|mensual'] is None
    causas = ap.causas_de_vad(datos)
    assert 'SE0049' in causas['empresa|CF|mensual'] and 'SE0043' in causas['empresa|VADMT|mensual']
    c = ap.comparar_cifras(cifras, {'empresa|CF|mensual': 0.931, 'empresa|VADMT|mensual': 5.0}, causas=causas)
    estado = {f['clave']: f['estado'] for f in c['filas']}
    assert estado['empresa|CF|mensual'] == 'con_causa' and estado['empresa|VADMT|mensual'] == 'solo_vigente'
    assert 'empresa|VADMT|mensual' not in c['pendientes']


# ------------------------------------------------------------------ costos y libro (116 T3)
def test_costos_del_vad_nuevo_parten_del_vigente():
    """116:RF-11, RF-14 — mismos módulos y costos salvo actualización con causa; lo del vigente lleva su origen."""
    vigente = {'M1': 100.0, 'M2': 50.0, 'M3': 10.0}
    nuevos = {'M1': 100.0, 'M2': 55.0, 'M3': 12.0, 'M4': 7.0}
    t = do.costos_con_referencia(vigente, nuevos, {'M2': 'nueva resolución de costos'},
                                 origen_vigente='antecedente vad 2027 abcd1234')
    assert t['tabla']['M1'] == {'costo': 100.0, 'origen': 'antecedente vad 2027 abcd1234', 'causa': ''}
    assert t['tabla']['M2']['costo'] == 55.0 and t['tabla']['M2']['causa'] == 'nueva resolución de costos'
    assert t['tabla']['M3']['costo'] == 10.0 and t['tabla']['M3']['origen'].startswith('antecedente')
    assert 'M4' not in t['tabla']
    assert any('M3' in a for a in t['avisos']) and any('M4' in a for a in t['avisos'])


def test_libro_de_la_comparacion_y_cifras_del_informe(tmp_path):
    """116:RF-13, RF-14 — el libro con cada cifra y el resumen, y las cifras del informe con su origen."""
    from openpyxl import load_workbook

    c = do.comparar_cifras({'a': 1.0, 'b': 3.0}, {'a': 1.0, 'b': 2.0}, causas={'b': 'cambio de sector típico'})
    ruta = ad.escribir_comparacion(c, tmp_path / 'comparacion.xlsx', titulo='VNR nuevo frente al vigente')
    libro = load_workbook(ruta)
    assert {'Comparación', 'Resumen'} <= set(libro.sheetnames)
    valores = [[x.value for x in fila] for fila in libro['Comparación'].iter_rows()]
    assert any('cambio de sector típico' in [str(v) for v in f] for f in valores)
    cifras = ad.cifras_del_informe(c, origen='comparación con el VNR vigente 2027')
    assert {x.nombre for x in cifras} >= {'Cifras iguales al vigente', 'Diferencias con causa', 'Diferencias sin causa'}
    assert all(x.origen for x in cifras)


# ------------------------------------------------------------------ cartera (072 T31)
def test_cartera_hoja_de_inversiones(tmp_path):
    """072:RF-77, RF-78, RF-79 — la hoja y las columnas por su contenido, cada obra con su fila y la huella."""
    ruta = _cartera_inversiones(tmp_path / 'alt1.xlsx')
    r = ap.leer_cartera(ruta, alternativa='ALT1')
    assert r['hojas'] == ['Costos de Inversion'] and len(r['obras']) == 4
    o = {x.codigo: x for x in r['obras']}
    assert o['1'].alimentadores == ('QX01',) and o['1'].anio == 2029 and o['1'].familia == 'remodelacion'
    assert o['2'].familia == 'reguladores' and o['2'].costo == pytest.approx(250.5)
    assert o['3'].alimentadores == ('QX03', 'QX04') and o['3'].familia == 'transferencia'
    assert o['3'].componentes['Costo de Inversión Transmisión US$'] == 100.0
    assert o['4'].familia == 'otra'
    assert o['1'].cita['fila'] == 2 and o['1'].cita['hoja'] == 'Costos de Inversion'
    assert o['1'].cita['sha256'] == hashlib.sha256(ruta.read_bytes()).hexdigest()
    assert o['1'].alternativa == 'ALT1'


def test_cartera_por_sede_anio_en_dos_cifras_y_total_de_control(tmp_path):
    """072:RF-77, RF-78, RF-80 — varias hojas, cabecera bajo un título, año de dos cifras, nota final y control."""
    ruta = _cartera_por_sede(tmp_path / 'anexo.xlsx')
    r = ap.leer_cartera(ruta, total_control=150.0)
    assert sorted(r['hojas']) == ['SEDE NORTE', 'SEDE SUR'] and len(r['obras']) == 3
    anios = sorted(o.anio for o in r['obras'])
    assert anios == [2023, 2024, 2025]
    familias = {o.alimentadores[0]: o.familia for o in r['obras']}
    assert familias == {'101': 'cambio_seccion', '102': 'bancos', 'SUR01': 'calidad_suministro'}
    assert r['total'] == pytest.approx(150.0) and r['control']['coincide'] is True
    mal = ap.leer_cartera(ruta, total_control=200.0)
    assert mal['control']['coincide'] is False and mal['control']['diferencia'] == pytest.approx(-50.0)
    assert any('total de control' in a for a in mal['avisos'])


def test_cartera_familias_universales():
    """072:RF-79 — la familia por palabras, sin nombres de ninguna empresa; lo desconocido es «otra»."""
    casos = {'Repotenciación del alimentador hasta 240 mm2': 'cambio_seccion',
             'Remodelación, cambio de nivel de tensión a 22,9 kV': 'cambio_tension',
             'Cambio de sistema monofásico a trifásico': 'cambio_tension',
             'Remodelación de las redes monofásicas a redes trifásicas de ramales': 'cambio_tension',
             'Mejoramiento del alimentador mediante el traspaso de carga al vecino': 'transferencia',
             'Modificación Red aérea 120 mm2': 'cambio_seccion',
             'Instalación de nuevo alimentador desde la SET': 'nuevo_alimentador',
             'Transformaador de potencia 25 MVA': 'transformador_potencia',
             'Nueva SET de 60/22,9 kV': 'nueva_set',
             'Reemplazo de transformadores de distribución sobrecargados': 'nueva_sed',
             'Generación distribuida térmica': 'generacion_distribuida',
             'Algo que nadie reconoce': 'otra'}
    assert {t: do.familia_de_obra(t) for t in casos} == casos
    assert do.normalizar_alimentador('TA-S01 / 0101') == ('TAS01', '101')


# ------------------------------------------------------------------ vinculantes (072 T32)
def _obra(codigo, alim, anio, familia, costo=100.0):
    return do.ObraCartera(codigo=codigo, familia=familia, alimentadores=(alim,), anio=anio, costo=costo,
                          nombre=codigo, alternativa='ALT1', cita={'libro': 'x.xlsx', 'hoja': 'H', 'fila': 2})


def test_vinculantes_entran_en_su_anio_y_cubren_la_causa():
    """072:RF-81, RF-82, RF-83 — las del aprobado primero en su año; lo que cubren no se propone otra vez."""
    cartera = [_obra('P1', 'A1', 2029, 'cambio_seccion'), _obra('P0', 'A2', 2025, 'reguladores'),
               _obra('P2', 'A3', 2031, 'calidad_suministro')]
    propuestas = [{'codigo': 'AL01', 'alimentador': 'A1', 'anio': 5, 'alternativa': 'bancos', 'causa': 'caida_de_tension'},
                  {'codigo': 'AL02', 'alimentador': 'A1', 'anio': 2, 'alternativa': 'bancos', 'causa': 'caida_de_tension'},
                  {'codigo': 'AL03', 'alimentador': 'A2', 'anio': 7, 'alternativa': 'reguladores', 'causa': 'sobretension'},
                  {'codigo': 'AL04', 'alimentador': 'A3', 'anio': 7, 'alternativa': 'nueva_sed',
                   'causa': 'transformador_sobrecargado'}]
    r = do.aplicar_vinculantes(propuestas, cartera, anio_00=2025)
    assert [o['codigo'] for o in r['comprometidas']] == ['P0']
    assert [(o['codigo'], o['anio']) for o in r['vinculantes']] == [('P1', 4), ('P2', 6)]
    assert all(o['vinculante'] and o['costo'] == 100.0 for o in r['vinculantes'])
    cubiertas = {c['propuesta']['codigo']: c['por'] for c in r['cubiertas']}
    assert cubiertas == {'AL01': 'P1', 'AL03': 'P0'}, 'antes de su año (AL02) o con otra causa (AL04) no cubre'
    assert [p['codigo'] for p in r['propuestas']] == ['AL02', 'AL04']


def test_vinculantes_solo_del_aprobado_vigente(tmp_path):
    """072:RF-84 — las obras de un PIDE anterior o de referencia nunca son vinculantes."""
    raiz = tmp_path / 'e'
    _registrar(raiz, _cartera_por_sede(tmp_path / 'viejo.xlsx'), periodo='2026', rol='anterior')
    _registrar(raiz, _cartera_inversiones(tmp_path / 'alt2.xlsx'), periodo='2030', rol='referencia')
    obras, avisos = ap.obras_vinculantes(raiz)
    assert obras == [] and any('aprobado' in a for a in avisos)
    _registrar(raiz, _cartera_inversiones(tmp_path / 'alt1.xlsx'), periodo='2030', rol='aprobado', alternativa='ALT1')
    obras, _ = ap.obras_vinculantes(raiz)
    assert len(obras) == 4 and {o.alternativa for o in obras} == {'ALT1'}


def test_vinculantes_en_la_propuesta_del_pide():
    """072:RF-81, RF-82 — la propuesta del PIDE pone las vinculantes sin priorizarlas y quita lo que cubren."""
    from convertersmartgrid.aplicacion.pide_economia import propuesta_pide

    informe = {'anios': [{'anio': 0, 'cabeceras_kw': {}}, {'anio': 4, 'cabeceras_kw': {}}]}
    informe['anios'][1]['problemas'] = [
        {'tipo': 'tension', 'elemento': 'B1', 'valor': 0.9, 'limite': 0.95, 'causa': 'caida_de_tension',
         'evidencia': 'u=0,90', 'anio': 4, 'alimentador': 'A1', 'kv': 10.0},
        {'tipo': 'tension', 'elemento': 'B9', 'valor': 0.9, 'limite': 0.95, 'causa': 'caida_de_tension',
         'evidencia': 'u=0,90', 'anio': 4, 'alimentador': 'A9', 'kv': 10.0}]
    plan = {'anios_pide': [4, 5, 6, 7], 'tasa_regulada': 0.12, 'vida_util_anios': 30, 'horizonte_anios': 20}
    sin = propuesta_pide(informe, plan, costos={}, bancos_kvar=None)
    con = propuesta_pide(informe, plan, costos={}, bancos_kvar=None,
                         vinculantes=[_obra('P1', 'A1', 2028, 'cambio_seccion', 999.0)], anio_00=2025)
    assert {o['alimentador'] for o in sin['obras']} == {'A1', 'A9'}
    assert {o['alimentador'] for o in con['obras']} == {'A9'}
    assert [(o['codigo'], o['anio'], o['costo']) for o in con['vinculantes']] == [('P1', 3, 999.0)]
    assert con['cubiertas'] and con['cubiertas'][0]['por'] == 'P1'
    assert any('P1' in a and 'vinculante' in a for a in con['avisos'])


# ------------------------------------------------------------------ reproducción (072 T33)
def test_reproduccion_de_la_cartera_con_sus_causas():
    """072:RF-85, RF-86 — cada obra igual, en otro año, otra, solo en el PIDE o solo en el conversor, con su causa."""
    cartera = [_obra('P1', 'A1', 2029, 'cambio_seccion'), _obra('P2', 'A2', 2029, 'reguladores'),
               _obra('P3', 'A3', 2030, 'bancos'), _obra('P4', 'A4', 2029, 'remodelacion'),
               _obra('P5', 'A5', 2029, 'otra')]
    conversor = [{'codigo': 'AL01', 'alimentador': 'A1', 'anio': 2029, 'alternativa': 'cambio_seccion'},
                 {'codigo': 'AL02', 'alimentador': 'A2', 'anio': 2031, 'alternativa': 'reguladores'},
                 {'codigo': 'AL03', 'alimentador': 'A3', 'anio': 2030, 'alternativa': 'nueva_terna'},
                 {'codigo': 'AL09', 'alimentador': 'A9', 'anio': 2029, 'alternativa': 'bancos'}]
    r = do.reproducir_cartera(conversor, cartera)
    por = {f['pide'] or f['conversor']: f for f in r['filas']}
    assert por['P1']['estado'] == 'igual'
    assert por['P2']['estado'] == 'otro_anio' and '2' in por['P2']['causa']
    assert por['P3']['estado'] == 'otra_obra'
    assert por['P4']['estado'] == 'solo_pide' and 'antigüedad' in por['P4']['causa']
    assert por['P5']['estado'] == 'solo_pide' and por['P5']['causa'] == 'sin causa'
    assert por['AL09']['estado'] == 'solo_conversor'
    assert r['resumen']['igual'] == 1 and r['sin_causa'] >= 2


# ------------------------------------------------------------------ agentes y asistente (116 T4)
def test_episodios_de_la_cartera_para_los_agentes(tmp_path):
    """116:RF-15 — una obra, un episodio por alimentador, con su procedencia y sin la etiqueta del motor nativo."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import ESQUEMA_EPISODIO, AlmacenEpisodios
    from convertersmartgrid.adaptadores.madrl_politica import demostraciones_de

    raiz = tmp_path / 'e'
    a = _registrar(raiz, _cartera_inversiones(tmp_path / 'alt1.xlsx'), alternativa='ALT1')
    obras = ap.leer_cartera(Path(a.ruta), alternativa='ALT1')['obras']
    episodios = ad.episodios_de_cartera(a, obras)
    assert len(episodios) == 5, 'la obra de dos alimentadores da dos episodios'
    e = episodios[0]
    assert e['schema'] == ESQUEMA_EPISODIO and e['procedencia']['etiqueta'] == 'pide_aprobado'
    assert e['separacion'] == {'fuente': 'pide', 'empresa': 'Empresa Inventada', 'huella_fuente': a.sha256}
    assert e['cita']['fila'] >= 2
    almacen = AlmacenEpisodios(tmp_path / 'episodios')
    assert ad.guardar_episodios(almacen, episodios) == {'guardados': 5, 'repetidos': 0}
    assert ad.guardar_episodios(almacen, episodios) == {'guardados': 0, 'repetidos': 5}
    demos, avisos = demostraciones_de(almacen.episodios())
    assert demos == [] and avisos, 'no se imitan como medida de DIgSILENT'
    anterior = _registrar(raiz, _cartera_por_sede(tmp_path / 'v.xlsx'), periodo='2026', rol='anterior')
    ep_ant = ad.episodios_de_cartera(anterior, ap.leer_cartera(Path(anterior.ruta))['obras'])
    assert {x['procedencia']['etiqueta'] for x in ep_ant} == {'pide_anterior'}
    otro = _libro(tmp_path / 'v2.xlsx', {'Inversiones': [['Alimentador', 'Año', 'Costo Total ($)', 'Descripción'],
                                                          ['VJ-9', 2023, 5.0, 'Regulador de tensión']]})
    viejo = _registrar(raiz, otro, periodo='2022', rol='aprobado')
    assert not viejo.vigente
    ep_viejo = ad.episodios_de_cartera(viejo, ap.leer_cartera(Path(viejo.ruta))['obras'])
    assert {x['procedencia']['etiqueta'] for x in ep_viejo} == {'pide_anterior'}, 'un aprobado sustituido no vincula'


def test_116_rf27_las_carteras_registradas_pasan_solas_al_almacen(tmp_path):
    """116:RF-27 — las carteras de PIDE registradas en el espacio pasan al almacén de los agentes sin un paso aparte; la
    segunda vez no se repiten, y un fichero que ya no está se dice como aviso."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import AlmacenEpisodios

    raiz = tmp_path / 'e'
    a = _registrar(raiz, _cartera_inversiones(tmp_path / 'alt1.xlsx'), alternativa='ALT1')
    almacen = AlmacenEpisodios(tmp_path / 'episodios')
    lineas, avisos = ad.carteras_al_almacen(raiz, almacen)
    assert lineas == [f'PIDE {a.periodo} (aprobado): 5 episodios nuevos, 0 ya estaban'] and avisos == []
    assert ad.carteras_al_almacen(raiz, almacen)[0] == [f'PIDE {a.periodo} (aprobado): 0 episodios nuevos, 5 ya estaban']
    Path(a.ruta).unlink()
    lineas, avisos = ad.carteras_al_almacen(raiz, almacen)
    assert lineas == [] and len(avisos) == 1 and 'no está en su ruta' in avisos[0]


def test_fragmentos_citables_para_el_asistente(tmp_path):
    """116:RF-16 — cada antecedente y cada obra del PIDE como fragmento con su cita."""
    raiz = tmp_path / 'e'
    a = _registrar(raiz, _cartera_inversiones(tmp_path / 'alt1.xlsx'), alternativa='ALT1')
    trozos = ap.fragmentos(raiz)
    fuentes = [f for f, _t in trozos]
    assert f'antecedente:pide/2030#{a.sha256[:16]}' in fuentes
    obra = next(t for f, t in trozos if f.endswith('#1'))
    assert 'QX01' in obra and 'alt1.xlsx' in obra and 'Costos de Inversion' in obra and 'fila 2' in obra


def test_sin_datos_de_empresas_en_el_codigo():
    """116:RF-17 — ni el código ni la configuración versionada nombran una empresa o un periodo de antecedente."""
    textos = [(RAIZ / 'src/convertersmartgrid' / p).read_text(encoding='utf-8')
              for p in ('dominio/antecedentes.py', 'aplicacion/antecedentes.py', 'adaptadores/antecedentes.py')]
    textos.append((RAIZ / 'tools' / 'antecedentes.py').read_text(encoding='utf-8'))
    for t in textos:
        # Los nombres de las empresas los vigila test_sin_nombres_reales con su lista local (fuera de git): escribirlos
        # aquí para buscarlos los publicaría. Aquí basta con que ninguna ruta de esta máquina quede en el código.
        assert 'D:/' not in t and 'D:\\' not in t


# ------------------------------------------------------------------ datos reales
@pytest.mark.skipif(not os.environ.get('CSG_ANTECEDENTES'), reason='CSG_ANTECEDENTES: la configuración local de los '
                    'antecedentes (fuera de git)')
def test_real_cartera_del_pide_aprobado(tmp_path):
    """072:RF-77, RF-80, RF-85, RF-86; 116:RF-5 — la cartera real del PIDE aprobado con su total de control, y cada
    obra sin pareja en el conversor con su causa o «sin causa»."""
    raiz = tmp_path / 'e'
    hechos, avisos = ap.registrar_configuracion(raiz, Path(os.environ['CSG_ANTECEDENTES']))
    assert hechos, avisos
    v = ap.vigente(raiz, 'pide')
    assert v is not None and ap.verificar(v) == ''
    r = ap.leer_cartera(Path(v.ruta), hoja=v.hoja or None, alternativa=v.alternativa, total_control=v.total_control)
    assert r['obras'] and all(o.alimentadores and o.anio for o in r['obras'])
    if v.total_control is not None:
        assert r['control']['coincide'], r['control']
    rep = do.reproducir_cartera([], r['obras'])
    assert rep['resumen']['solo_pide'] == sum(len(o.alimentadores) for o in r['obras'])
    assert all(f['causa'] for f in rep['filas'])
