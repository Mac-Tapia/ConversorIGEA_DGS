"""116 T10: el dataset regulatorio sin una empresa partida en dos nombres, sin frenajes repetidos y con su prueba
(116:RF-27 a RF-29). Los informes y las empresas son inventados."""
import json
import sys
from pathlib import Path

from convertersmartgrid.adaptadores.entrada import catalogo_regulador as cg
from convertersmartgrid.aplicacion import dataset_regulatorio as dr
from convertersmartgrid.dominio import supervision_pit as sp

SAL = b'sal-de-prueba'

#: La misma concesionaria con su razón social en un informe y con su sigla en otro, y un factor repetido en el segundo.
PRIMERO = """INFORME TÉCNICO Nº JSTE-PI-JULIO 2023
PERIODO MAYO 2021-ABRIL 2025 CORRESPONDIENTE AL MES DE JUNIO 2023
CONCESIONARIAS
PIT-2021-2025
N° Elementos En servicio % de cumplimiento
ELECTRO ALFA NORTE 8 4 50,00%
GAMA SUR 10 0 0,00%
Total 18 4 22,22%
"""
SEGUNDO = """INFORME TÉCNICO Nº JSTE-PI-FEBRERO 2023
PERIODO MAYO 2021-ABRIL 2025 CORRESPONDIENTE AL
MES DE ENERO 2023
Cuadro Nº 1
2021 2022 2023 2024 2025 TOTAL PIT-2021-2025
Concesionarias
P S % P S % P S % P S % P S % P S %
EAN 1 1 100% 2 0 0% 0 0 0% 0 0 0% 0 0 0% 3 1 33.33%
BETA 0 0 0% 0 0 0% 5 0 0% 0 0 0% 0 0 0% 5 0 0%
Total 1 1 100% 2 0 0% 5 0 0% 0 0 0% 0 0 0% 8 1 12%
5.1.1 Factor de Frenaje indicado por Beta
Cuadro Nº 5, factores de frenaje reportados por Beta
BETA
- Falta de terreno para la subestación.
- Falta de terreno para la subestación.
Página 8
"""
SIGLAS = {'siglas': [{'alias': 'Electro Alfa Norte|EAN', 'sigla': 'EAN'}], 'prueba': ['GAMA SUR']}


def _informes():
    return [sp.leer_texto('a.pdf', PRIMERO), sp.leer_texto('b.pdf', SEGUNDO)]


def test_116_rf27_las_escrituras_de_una_empresa_son_una_sola():
    """116:RF-27 — la razón social y la sigla de una misma concesionaria dan un solo seudónimo; sin las siglas, dos."""
    siglas = cg.leer_siglas(SIGLAS)
    informes = _informes()
    nombres = {f.empresa for i in informes for f in i.filas}
    alias = dr.alias_de_siglas(nombres, lambda n: cg._sigla(n, siglas))
    assert alias == {'ELECTROALFANORTE': 'EAN'}             # el lector da la clave, sin espacios
    unida = dr.construir(informes, sal=SAL, alias=alias)
    partida = dr.construir(informes, sal=SAL)
    assert unida['resumen']['empresas'] == partida['resumen']['empresas'] - 1
    seudonimos = {r['empresa'] for r in unida['cumplimiento']}
    assert dr.seudonimo('EAN', SAL) in seudonimos and dr.seudonimo('ELECTROALFANORTE', SAL) not in seudonimos


def test_116_rf28_un_factor_repetido_es_una_sola_fila():
    """116:RF-28 — el mismo factor de la misma empresa y corte entra una vez, y el resumen dice cuántos quitó."""
    d = dr.construir(_informes(), sal=SAL)
    assert len(d['frenaje']) == 1 and d['resumen']['frenaje_repetido'] == 1
    claves = [(f['empresa'], f['corte'], f['factor']) for f in d['frenaje']]
    assert len(claves) == len(set(claves))


def test_116_rf27_rf29_la_herramienta_toma_las_siglas_y_su_prueba(tmp_path, monkeypatch, capsys):
    """116:RF-27, RF-29 — ``--siglas`` une las escrituras y pone en la prueba las empresas que las siglas nombran; sin
    ninguna en la prueba, la herramienta lo avisa."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
    import dataset_regulatorio as herramienta
    from convertersmartgrid.aplicacion import entrenamiento_remoto

    informes = (tmp_path / 'informes')
    informes.mkdir()
    (informes / 'a.pdf').write_bytes(b'%PDF')
    (informes / 'b.pdf').write_bytes(b'%PDF')
    textos = {'a.pdf': PRIMERO, 'b.pdf': SEGUNDO}

    class _Pagina:
        def __init__(self, texto):
            self.texto = texto

        def extract_text(self):
            return self.texto

    class _Lector:
        def __init__(self, ruta):
            self.pages = [_Pagina(textos[Path(ruta).name])]

    import pypdf
    monkeypatch.setattr(pypdf, 'PdfReader', _Lector)
    monkeypatch.setattr(entrenamiento_remoto, 'sal_colab', lambda: SAL)
    siglas = tmp_path / 'siglas.json'
    siglas.write_text(json.dumps(SIGLAS), encoding='utf-8')
    assert herramienta.main(['--informes', str(informes), '--destino', str(tmp_path / 'con'), '--siglas', str(siglas)]) == 0
    con = json.loads((tmp_path / 'con' / dr.MANIFIESTO).read_text(encoding='utf-8'))['resumen']
    assert con['empresas_por_particion']['prueba'] == 1 and con['frenaje_repetido'] == 1
    assert herramienta.main(['--informes', str(informes), '--destino', str(tmp_path / 'sin')]) == 0
    assert 'ninguna empresa en la partición de prueba' in capsys.readouterr().err


def test_116_rf27_la_web_pasa_las_siglas_del_corpus(tmp_path):
    """116:RF-27 — el botón de la web busca las siglas en ``CSG_SIGLAS_CORPUS`` o junto a los informes del corpus."""
    from convertersmartgrid.presentacion.web import entrenar_colab as ec
    informes = tmp_path / 'corpus' / 'supervision_pit'
    informes.mkdir(parents=True)
    assert ec.siglas_del_corpus(informes, {}) is None
    junto = tmp_path / 'corpus' / ec.SIGLAS_CORPUS
    junto.parent.mkdir(parents=True)
    junto.write_text('{"siglas": []}', encoding='utf-8')
    assert ec.siglas_del_corpus(informes, {}) == junto
    propia = tmp_path / 'otras.json'
    propia.write_text('{"siglas": []}', encoding='utf-8')
    assert ec.siglas_del_corpus(informes, {ec.VARIABLE_SIGLAS: str(propia)}) == propia
