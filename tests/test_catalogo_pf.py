"""Catálogo de las clases de DIgSILENT del conversor, según su manual (spec 115)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import actualizacion_red
from convertersmartgrid.dominio import catalogo_pf

RAIZ = Path(__file__).resolve().parents[1]
ESQUEMA = RAIZ / 'src' / 'convertersmartgrid' / 'schemas' / 'pf21_dgs_1_8_4.json'


def _tablas() -> dict[str, list[str]]:
    tablas = json.loads(ESQUEMA.read_text(encoding='utf-8'))['tables']
    return {c: [re.split(r'[(:]', x, maxsplit=1)[0] for x in cab.split(';')[1:] if x] for c, cab in tablas.items()}


def test_rf1_cada_clase_y_atributo_del_dgs_en_el_catalogo():
    """115:RF-1 — cada clase que escribe el DGS del conversor, con todos sus atributos, está en el catálogo."""
    for clase, columnas in _tablas().items():
        ficha = catalogo_pf.clase(clase)
        assert list(ficha['atributos']) == list(dict.fromkeys(columnas)), clase
        assert ficha['rol'] and isinstance(ficha['barras'], int), clase
    assert set(catalogo_pf.clases()) == set(_tablas())


def test_rf1_cada_atributo_con_su_naturaleza_y_los_de_operacion_con_referencia():
    """115:RF-1 — cada atributo dice si es de red, de operación, de identidad, de geografía o del gráfico; los de
    operación y los de red de los elementos llevan su referencia al manual y su significado."""
    for clase in catalogo_pf.clases():
        for a, d in catalogo_pf.clase(clase)['atributos'].items():
            assert d['naturaleza'] in catalogo_pf.NATURALEZAS, (clase, a)
            assert d['referencia'], (clase, a)
        for a in catalogo_pf.atributos(clase, 'operacion') + catalogo_pf.atributos(clase, 'red'):
            assert catalogo_pf.clase(clase)['atributos'][a]['significado'], (clase, a)
    # Los de una carga, como dice el TechRef (GeneralLoad): P y Q de operación en MW y Mvar.
    assert {'plini', 'qlini', 'scale0'} <= catalogo_pf.atributos_de_operacion('ElmLod')
    assert catalogo_pf.unidad('ElmLod', 'plini') == 'MW'
    assert 'dline' in catalogo_pf.atributos('ElmLne', 'red')
    assert 'GPScoords' in catalogo_pf.atributos('ElmLne', 'geografia')
    with pytest.raises(ValueError):
        catalogo_pf.atributos('ElmLne', 'otra')
    with pytest.raises(KeyError, match='ElmNoExiste'):
        catalogo_pf.clase('ElmNoExiste')


def test_rf1_elementos_con_su_tipo_barras_y_resultados():
    """115:RF-1 — de cada elemento, su tipo, cuántas barras une y sus variables de resultado del TechRef."""
    assert catalogo_pf.clase('ElmLne')['tipo'] == 'TypLne' and catalogo_pf.clase('ElmLne')['barras'] == 2
    assert catalogo_pf.clase('ElmTr2')['tipo'] == 'TypTr2' and catalogo_pf.clase('ElmTr3')['barras'] == 3
    assert catalogo_pf.clase('ElmLod')['rol'] == 'demanda' and catalogo_pf.clase('ElmLod')['barras'] == 1
    assert any(k.startswith('c:loading') for k in catalogo_pf.resultados('ElmLne'))
    assert any('m:Psum' in k for k in catalogo_pf.resultados_comunes())
    assert 'UserManual' in catalogo_pf.regla('MD01_red_en_carpeta_network_data')['referencia']


def test_rf2_las_listas_de_la_actualizacion_salen_del_catalogo():
    """115:RF-2 — la comparación de dos DGS toma del catálogo las clases de red y los atributos de operación; ninguna
    lista de clases queda escrita a mano en ``actualizacion_red.py`` ni en ``actualizar_red_pf.py``."""
    assert actualizacion_red.POR_NOMBRE == catalogo_pf.por_nombre()
    assert actualizacion_red.CON_TIPO == catalogo_pf.con_tipo()
    assert actualizacion_red.CLASES_DE_RED == catalogo_pf.clases_del_alimentador()
    assert actualizacion_red.SOLO_DEMANDA == catalogo_pf.comparados_de_operacion('ElmLod') == {'plini', 'qlini'}
    assert catalogo_pf.clases_conectadas() == tuple(c for c in catalogo_pf.clases_del_alimentador() if c != 'ElmTerm')
    literal = re.compile(r"\(\s*'Elm\w+'\s*,\s*'Elm\w+'")
    for f in ('src/convertersmartgrid/aplicacion/actualizacion_red.py', 'tools/actualizar_red_pf.py'):
        texto = (RAIZ / f).read_text(encoding='utf-8')
        assert not re.search(r"^(POR_NOMBRE|CON_TIPO|SOLO_DEMANDA|CLASES_DE_RED|CONECTADOS)\b[^=]*=\s*[\(\{]", texto,
                             re.M), f
        assert not literal.search(texto.split('def ', 1)[0]), f


def test_rf1_el_generador_reproduce_el_catalogo(tmp_path):
    """115:RF-1 — ``tools/catalogo_pf.py`` deja lo mismo que hay en el repositorio con los extractos del manual (fuera
    de git: ``CSG_MANUAL_PF``); sin ellos, al menos sus decisiones coinciden con el catálogo."""
    import importlib.util
    import os

    spec = importlib.util.spec_from_file_location('catalogo_pf_tool', RAIZ / 'tools' / 'catalogo_pf.py')
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    for clase, dec in tool.DECISIONES.items():
        if clase in catalogo_pf.clases():
            ficha = catalogo_pf.clase(clase)
            assert ficha['rol'] == dec['rol'] and ficha['barras'] == dec.get('barras', 0), clase
            assert ficha.get('compara') == dec.get('compara'), clase
    extractos = os.environ.get('CSG_MANUAL_PF')
    if extractos:
        salida = tmp_path / 'cat.json'
        assert tool.main(['--extractos', extractos, '--salida', str(salida)]) == 0
        assert json.loads(salida.read_text(encoding='utf-8')) == catalogo_pf.catalogo()
