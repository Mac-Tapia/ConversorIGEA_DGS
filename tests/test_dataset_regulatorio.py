"""116 T8: el dataset regulatorio de todas las distribuidoras, partido por empresa (116:RF-18, RF-19).

Los informes son inventados con las dos formas reales de la supervisión del PIT: la de 2017-2021 (``p c %``, coma
decimal, porcentaje omitido sin previstos) y la de 2021-2025 (``P S %``); y la de 2023 en adelante, que solo trae el total
del periodo por concesionaria (en 2024, una imagen leída por OCR). Ningún nombre es de una empresa real.
"""
import json

import pytest

from convertersmartgrid.dominio import supervision_pit as sp
from convertersmartgrid.aplicacion import dataset_regulatorio as dr

SAL = b'sal-de-prueba'

INFORME_2017 = """INFORME TÉCNICO Nº JSTE-PIT-ENERO 2021
Período Mayo2017 – Abril 2021
Cuadro Nº 1
p c % p c % p c % p c % p c % p c %
ALFA NORTE 2 2 100% 0 0  1 0 0% 0 0  3 1 33,3% 6 3 50%
BETA 1 0 0% 1 1 100% 0 0  0 0  0 0  2 1 50,0%
GAMA SUR 4 1 25% 0 0  0 0  0 0  0 0  4 1 25%
DELTA 0 0  0 0  0 0  2 0 0% 0 0  9 9 100%
total 7 3 42% 1 1 100% 1 0 0% 2 0 0% 3 1 33% 21 14 66%
"""

INFORME_2021 = """INFORME TÉCNICO Nº JSTE-PI-FEBRERO 2023
PERIODO MAYO 2021-ABRIL 2025 CORRESPONDIENTE AL
MES DE ENERO 2023
Cuadro Nº 1
2021 2022 2023 2024 2025 TOTAL PIT-2021-2025
Concesionarias
P S % P S % P S % P S % P S % P S %
ALFA NORTE 1 1 100% 2 0 0% 0 0 0% 0 0 0% 0 0 0% 3 1 33.33%
BETA 0 0 0% 0 0 0% 5 0 0% 0 0 0% 0 0 0% 5 0 0%
EPSILON 3 3 100% 0 0 0% 0 0 0% 0 0 0% 0 0 0% 3 3 100%
Total 4 4 100% 2 0 0% 5 0 0% 0 0 0% 0 0 0% 11 4 36%
5.1.1 Factor de Frenaje indicado por Beta
Cuadro Nº 5, factores de frenaje reportados por Beta
BETA
- Demora en la aprobación del instrumento
ambiental.
- Falta de terreno para la subestación.
Página 8
"""

INFORME_2023 = """INFORME TÉCNICO Nº JSTE-PI-JULIO 2023
PERIODO MAYO 2021-ABRIL 2025 CORRESPONDIENTE AL MES DE JUNIO 2023
CONCESIONARIAS
PIT-2021-2025
N° Elementos En servicio % de cumplimiento
ALFA NORTE 8 4 50,00%
GAMA SUR 10 0 0,00%
Total 18 4 22,22%
"""

INFORME_2026 = """INFORME TÉCNICO Nº DSE-SIE-1-2026
PIT 2025-2029 CORRESPONDIENTE AL MES DE OCTUBRE 2026
CONCESIONARIAS
TOTAL PIT 2025-2029
N° Elementos En servicio Concluido (sin AVA) % de Cumplimiento (*)
ALFA NORTE 27 0 1 0.00%
BETA 63 4 3 6.35%
OMEGA 5 4 3 80.00%
TOTAL 95 8 7 8.42%
"""


# 2024: el cuadro es una imagen; el OCR escribe los nombres en mayúsculas y minúsculas, lee mal alguna cifra y
# el cuadro acaba en el pie de la página, sin fila del total.
INFORME_2024_OCR = """INFORME TECNICO N° DSE-SIE-1-2024
PIT 2021-2025 CORRESPONDIENTE AL MES DE ABRIL 2024
Total, PIT-2021-2025
CONCESIONARIAS N° Elementos En servicio %
Alfa Norte 8 5 62.50%
Beta 17 17 100.00%
Gama Sur 10 i?) 0.00%
Zeta del Sur 5 1 20.00%
‘Informe Técnico N° DSE-SIE-1-2024 Pagina 3
5. AVANCE DEL PIT 2017-2021
Delta 9 9 100.00%
"""


def test_116_rf18_lee_las_dos_formas_del_cuadro_y_descarta_lo_que_no_cuadra():
    viejo = sp.leer_texto('viejo.pdf', INFORME_2017)
    assert viejo.periodo == '2017-2021' and viejo.corte == '2020-12'     # emitido en enero: corte, diciembre
    por = {(f.empresa, f.anio): (f.previstos, f.en_servicio) for f in viejo.filas}
    assert por[('ALFANORTE', 2017)] == (2, 2) and por[('ALFANORTE', 2021)] == (3, 1)
    assert por[('GAMASUR', 2017)] == (4, 1)
    # DELTA: sus años suman 2 previstos y el total dice 9; no se adivina.
    assert not any(f.empresa == 'DELTA' for f in viejo.filas)
    assert any('DELTA' in d for d in viejo.descartadas)

    nuevo = sp.leer_texto('nuevo.pdf', INFORME_2021)
    assert nuevo.periodo == '2021-2025' and nuevo.corte == '2023-01'
    assert len(nuevo.filas) == 3 * 5 and not nuevo.descartadas          # la cabecera «P S %» no es una fila
    assert nuevo.frenaje == [
        {'empresa': 'BETA', 'corte': '2023-01', 'factor': 'Demora en la aprobación del instrumento ambiental.'},
        {'empresa': 'BETA', 'corte': '2023-01', 'factor': 'Falta de terreno para la subestación.'}]

    total = sp.leer_texto('total.pdf', INFORME_2023)
    assert {(f.empresa, f.anio, f.previstos, f.en_servicio) for f in total.filas} == {
        ('ALFANORTE', None, 8, 4), ('GAMASUR', None, 10, 0)}

    # Desde 2025: «Concluido (sin AVA)» entre «En servicio» y el porcentaje; OMEGA (4 + 3 > 5) no cuadra.
    nuevo = sp.leer_texto('2026.pdf', INFORME_2026)
    assert nuevo.periodo == '2025-2029' and nuevo.corte == '2026-10'
    assert {(f.empresa, f.previstos, f.en_servicio, f.concluido_sin_acta) for f in nuevo.filas} == {
        ('ALFANORTE', 27, 0, 1), ('BETA', 63, 4, 3)}
    assert nuevo.descartadas == ['OMEGA 5 4 3 80.00%']

    ocr = sp.leer_texto('2024.pdf', INFORME_2024_OCR)
    assert ocr.periodo == '2021-2025' and ocr.corte == '2024-04'
    assert {(f.empresa, f.previstos, f.en_servicio) for f in ocr.filas} == {
        ('ALFANORTE', 8, 5), ('BETA', 17, 17), ('ZETADELSUR', 5, 1)}
    assert ocr.descartadas == ['Gama Sur 10 i?) 0.00%']               # una cifra ilegible no se adivina


def test_116_rf19_las_empresas_de_prueba_no_entrenan_y_ninguna_esta_en_dos_particiones(tmp_path):
    informes = [sp.leer_texto(n, t) for n, t in (('a', INFORME_2017), ('b', INFORME_2021), ('c', INFORME_2023))]
    ds = dr.construir(informes, sal=SAL, prueba=['Gama Sur'])
    prueba = dr.seudonimo('GAMASUR', SAL)
    assert {r['particion'] for r in ds['cumplimiento'] if r['empresa'] == prueba} == {'prueba'}
    assert all(r['particion'] != 'prueba' for r in ds['cumplimiento'] if r['empresa'] != prueba)
    particiones = {}
    for r in ds['cumplimiento'] + ds['frenaje']:
        particiones.setdefault(r['empresa'], set()).add(r['particion'])
    assert all(len(p) == 1 for p in particiones.values())

    manifiesto = dr.escribir(ds, tmp_path / 'ds')
    salida = ''.join(p.read_text(encoding='utf-8') for p in (tmp_path / 'ds').iterdir())
    for nombre in ('ALFA', 'BETA', 'GAMA', 'EPSILON'):                  # 113:RF-23: ningún nombre sale a Colab
        assert nombre not in salida
    entrena = [json.loads(l) for l in (tmp_path / 'ds' / 'cumplimiento_entrenamiento.jsonl').read_text(
        encoding='utf-8').splitlines()]
    assert entrena and prueba not in {r['empresa'] for r in entrena}
    assert manifiesto['ficheros']['cumplimiento_prueba.jsonl']['filas'] == 5 + 1   # 2017-2021 por año y el total
    fila = next(r for r in entrena if r['anio_previsto'] == 2021 and r['periodo'] == '2021-2025'
                and r['previstos'] == 1)
    assert fila['meses_vencido'] == 13 and fila['cumplimiento'] == 1.0      # vencido en diciembre de 2021, corte 2023-01


def test_116_rf60_la_prueba_es_un_periodo_y_ninguna_empresa_tiene_trato_aparte(tmp_path, monkeypatch):
    """116:RF-60 — con el periodo de prueba, la prueba son las filas de ese periodo de todas las empresas; lo anterior de
    las mismas empresas entrena (o valida en bloques empresa-periodo); ``prueba`` no aparta a ninguna empresa; ``leer``
    acepta una empresa en varias particiones y rechaza una fila del periodo de prueba fuera de la prueba."""
    informes = [sp.leer_texto(n, t) for n, t in (('a', INFORME_2017), ('b', INFORME_2021), ('c', INFORME_2023),
                                                  ('d', INFORME_2026))]
    ds = dr.construir(informes, sal=SAL, prueba=['Alfa Norte'], periodos_prueba=['2025-2029'])
    assert ds['resumen']['particion'] == {'modo': 'periodo', 'periodos_prueba': ['2025-2029']}
    for r in ds['cumplimiento']:
        assert (r['particion'] == 'prueba') == (r['periodo'] == '2025-2029')
    alfa = dr.seudonimo('ALFANORTE', SAL)
    assert {r['particion'] for r in ds['cumplimiento'] if r['empresa'] == alfa} - {'prueba'}   # su historia entra
    bloques: dict = {}
    for r in ds['cumplimiento']:
        if r['particion'] != 'prueba':
            bloques.setdefault((r['empresa'], r['periodo']), set()).add(r['particion'])
    assert all(len(p) == 1 for p in bloques.values())                   # la serie de un periodo no se parte
    dr.escribir(ds, tmp_path / 'ds')
    datos = dr.leer(tmp_path / 'ds')
    assert len(datos['cumplimiento']['prueba']) == 2                    # ALFA NORTE y BETA del 2025-2029
    manifiesto = dr.verificar(tmp_path / 'ds')
    ruta = tmp_path / 'ds' / 'cumplimiento_entrenamiento.jsonl'
    filas = [json.loads(l) for l in ruta.read_text(encoding='utf-8').splitlines()]
    filas[0]['periodo'] = '2025-2029'
    ruta.write_text(''.join(json.dumps(f) + '\n' for f in filas), encoding='utf-8')
    monkeypatch.setattr(dr, 'verificar', lambda _c: manifiesto)        # la regla del periodo, no la huella
    with pytest.raises(dr.DatasetRegulatorioError, match='periodo 2025-2029 en entrenamiento'):
        dr.leer(tmp_path / 'ds')


ELEMENTOS = [
    {'empresa': 'Alfa Norte', 'area': 'AD 91', 'periodo': '2021-2025', 'elemento': 'SE001', 'modulo': 'TP-SINT',
     'anio_previsto': 2022, 'anio_real': 2024, 'estado': 'En servicio', 'corte': '2025-04'},
    {'empresa': 'Alfa Norte', 'area': 'AD 91', 'periodo': '2021-2025', 'elemento': 'LT-002', 'modulo': 'LT-SINT',
     'anio_previsto': 2023, 'estado': 'En ejecución de obra física', 'corte': '2025-04'},
    {'empresa': 'Gama Sur', 'area': 'AD 92', 'periodo': '2021-2025', 'elemento': 'SE007', 'modulo': 'CE-SINT',
     'anio_previsto': 2024, 'estado': 'Concluido (sin AVA)', 'corte': '2025-04'},
    {'empresa': 'Beta', 'area': 'AD 93', 'periodo': '2025-2029', 'elemento': 'SE010', 'modulo': 'CE-SINT',
     'anio_previsto': 2026, 'estado': 'Sin avance', 'corte': '2025-04'},
    {'empresa': 'Beta', 'area': 'AD 93', 'periodo': '2025-2029', 'elemento': 'SE011', 'anio_previsto': 2026,
     'estado': 'retrasado'},                                                     # no es un estado de la supervisión
]
SANCIONES = [
    {'empresa': 'Alfa Norte', 'periodo': '2021-2025', 'elemento': 'LT-002', 'multa_uit': 12.5, 'anio': 2025},
    {'empresa': 'Alfa Norte', 'periodo': '2021-2025', 'elemento': 'LT-002', 'multa_uit': 2.5, 'anio': 2025},
    {'empresa': 'Gama Sur', 'periodo': '2021-2025', 'multa_uit': 4.0, 'anio': 2024},    # de la empresa, sin elemento
    {'empresa': 'Beta', 'periodo': '2025-2029', 'multa_uit': 'mucho'},
]


def test_116_rf18_rf19_tablas_por_elemento_con_estado_retraso_y_sancion(tmp_path):
    """116:RF-18, 116:RF-19 — con registros inventados: una fila por empresa, área, periodo y elemento con su módulo,
    años, retraso, estado y sanción; las sanciones sin elemento en su tabla; nombres, áreas y códigos con seudónimo; lo
    que no se puede leer, descartado con su motivo; y la empresa de prueba fuera del entrenamiento y de Colab."""
    informes = [sp.leer_texto('b', INFORME_2021)]
    ds = dr.construir(informes, sal=SAL, prueba=['Gama Sur'], elementos=ELEMENTOS, sanciones=SANCIONES)
    alfa, gama = dr.seudonimo('ALFANORTE', SAL), dr.seudonimo('GAMASUR', SAL)
    por = {(f['empresa'], f['modulo'], f['estado']): f for f in ds['elementos']}
    servicio = por[(alfa, 'TP-SINT', 'en_servicio')]
    assert servicio['retraso_meses'] == 24 and servicio['sancion_uit'] == 0.0 and servicio['anio_real'] == 2024
    obra = por[(alfa, 'LT-SINT', 'en_ejecucion')]
    assert obra['retraso_meses'] == 16 and obra['sancion_uit'] == 15.0          # vencida en dic-2023, corte abr-2025
    assert obra['area'].startswith('AREA_') and obra['elemento'].startswith('ELE_')
    assert por[(gama, 'CE-SINT', 'concluido_sin_acta')]['particion'] == 'prueba'
    assert len(ds['elementos']) == 4 and ds['resumen']['elementos'] == 4
    assert [d['tabla'] for d in ds['descartados_elementos']] == ['sanciones', 'elementos']
    assert [(s['empresa'], s['elemento'] is None, s['multa_uit']) for s in ds['sanciones']
            if s['empresa'] == gama] == [(gama, True, 4.0)]

    dr.escribir(ds, tmp_path / 'ds')
    salida = ''.join(p.read_text(encoding='utf-8') for p in (tmp_path / 'ds').iterdir())
    for texto in ('ALFA', 'Gama', 'AD 91', 'SE001', 'LT-002'):                 # 113:RF-23: nada identifica a la empresa
        assert texto not in salida
    datos = dr.leer(tmp_path / 'ds')
    assert gama not in {f['empresa'] for p in ('entrenamiento', 'validacion') for f in datos['elementos'][p]}
    assert {f['empresa'] for f in datos['elementos']['prueba']} == {gama}
    m = dr.copiar_para_colab(tmp_path / 'ds', tmp_path / 'colab')
    assert sum(m['resumen']['filas']['elementos'].values()) == 3
    assert m['resumen']['en_el_equipo']['prueba']['elementos'] == 1
    colab = dr.leer_de_colab(tmp_path / 'colab')
    assert gama not in {f['empresa'] for t in colab.values() for filas in t.values() for f in filas}


def test_116_rf18_los_alias_juntan_dos_escrituras_de_una_empresa_y_el_dataset_no_se_pisa(tmp_path):
    informes = [sp.leer_texto('b', INFORME_2021), sp.leer_texto('c', INFORME_2023)]
    sin = dr.construir(informes, sal=SAL)
    con = dr.construir(informes, sal=SAL, alias={'EPSILON': 'Alfa Norte'})
    assert con['resumen']['empresas'] == sin['resumen']['empresas'] - 1
    dr.escribir(con, tmp_path / 'ds')
    with pytest.raises(ValueError, match='no se pisa'):
        dr.escribir(con, tmp_path / 'ds')
