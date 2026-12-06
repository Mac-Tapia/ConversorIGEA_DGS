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


def _listas_de_clases(ruta: Path) -> list[str]:
    """Las tuplas, listas, conjuntos y diccionarios del fichero con dos o más clases de DIgSILENT escritas a mano."""
    import ast

    out = []
    for nodo in ast.walk(ast.parse(ruta.read_text(encoding='utf-8'))):
        elementos = (nodo.keys if isinstance(nodo, ast.Dict) else
                     nodo.elts if isinstance(nodo, (ast.Tuple, ast.List, ast.Set)) else [])
        clases = {e.value for e in elementos if isinstance(e, ast.Constant) and isinstance(e.value, str)
                  and re.fullmatch(r'(Elm|Sta|Typ)\w+', e.value)}
        if len(clases) >= 2:
            out.append(f'{ruta.name}:{nodo.lineno} {sorted(clases)}')
    return out


def test_rf1_ninguna_lista_de_clases_a_mano_en_la_actualizacion():
    """115:RF-1 — ``actualizacion_red.py`` no tiene ninguna lista de clases propia: las que compara, las que recorre un
    alimentador y cómo se nombra cada una al operador (022:RF-105) salen del catálogo."""
    assert _listas_de_clases(RAIZ / 'src' / 'convertersmartgrid' / 'aplicacion' / 'actualizacion_red.py') == []
    assert _listas_de_clases(RAIZ / 'tools' / 'actualizar_red_pf.py') == []
    nombres = catalogo_pf.nombres_para_el_operador()
    assert set(nombres) <= set(catalogo_pf.clases())
    assert list(nombres)[:4] == ['ElmTr2', 'ElmLne', 'ElmCoup', 'ElmTerm']
    assert nombres['ElmTr2'] == ('SED', 'SED', True) and nombres['ElmLne'] == ('tramo', 'tramos', False)
    assert actualizacion_red.frase_conteo({'nuevo': {'ElmXnet': 2, 'ElmShnt': 1}}) == (
        '1 banco nuevo, 2 redes externas nuevas')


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


# ------------------------------------------------------------------ 115:RF-8, los resultados con los nombres del catálogo
def test_rf8_cada_resultado_de_la_web_con_su_variable_y_unidad_del_catalogo():
    """115:RF-8 — m:u en p.u., c:loading en %, m:Psum en kW y m:I en A: cada variable que enseña la web está en el
    catálogo (CommonResultVariables_LoadFlow y el TechRef de su clase) y su unidad se pasa a la de la web con su factor."""
    from convertersmartgrid.dominio import variables_resultado as vr

    v = vr.variables()
    assert (v['tension']['variable'], v['tension']['unidad']) == ('m:u', 'p.u.')
    assert (v['cargabilidad']['variable'], v['cargabilidad']['unidad']) == ('c:loading', '%')
    assert (v['potencia_activa']['variable'], v['potencia_activa']['unidad'], v['potencia_activa']['factor']) == (
        'm:Psum:bus1', 'kW', 1000.0)
    assert v['potencia_activa']['unidad_catalogo'] == 'MW' and v['potencia_reactiva']['unidad_catalogo'] == 'Mvar'
    assert (v['corriente']['unidad_catalogo'], v['corriente']['unidad']) == ('kA', 'A')
    for clave, d in v.items():
        assert vr.unidad_en_el_catalogo(d['clase'], d['variable']) == d['unidad_catalogo'], clave
    assert vr.etiqueta('tension', 'Tensión mínima') == 'Tensión mínima (p.u.)'
    with pytest.raises(KeyError, match='m:noexiste'):
        vr.unidad_en_el_catalogo('ElmTerm', 'm:noexiste')


def test_rf8_la_leyenda_del_plano_y_su_comparacion_con_la_variable_del_catalogo():
    """115:RF-8 — cada capa del plano dice su variable de DIgSILENT y la unidad del catálogo, y la comparación de dos
    casos nombra cada magnitud igual."""
    from convertersmartgrid.adaptadores import resultados_plano as rp
    from convertersmartgrid.aplicacion.estudios_pf import Limites
    from convertersmartgrid.dominio import variables_resultado as vr

    r = {'motor': 'abierto', 'caso': 'A', 'revision': 'r1', 'convergio': True, 'mensajes': [],
         'barras': {'B1': {'u_pu': 0.97, 'kv': 10.0}}, 'tramos': {'T1': {'i_a': 12.0, 'carga_pct': 40.0}},
         'equipos': {}}
    capas = rp.capas(r, limites=Limites(0.95, 1.05, 100.0), revision='r1', caso='A')
    v = vr.variables()
    for clave in ('tension', 'corriente', 'cargabilidad'):
        leyenda = capas['capas'][clave]['leyenda']
        assert (leyenda.get('variable'), leyenda['unidad']) == (v[clave]['variable'], v[clave]['unidad']), clave
        assert leyenda['magnitud'].startswith(v[clave]['nombre']), clave
    comparacion = rp.comparar(r, {**r, 'caso': 'B'}, limites=Limites(0.95, 1.05, 100.0))
    assert {k: (d['nombre'], d['variable'], d['unidad']) for k, d in (comparacion.get('variables') or {}).items()} == {
        k: (v[k]['nombre'], v[k]['variable'], v[k]['unidad']) for k in ('tension', 'corriente', 'cargabilidad')}


def test_rf8_web_mapas_e_informes_con_los_mismos_nombres_y_unidades():
    """115:RF-8 — la web lleva las mismas variables que el catálogo (``shared/variablesResultado.ts``), las tablas y la
    leyenda del plano las toman de ahí, y el resumen de los informes rotula sus columnas con ellas."""
    from convertersmartgrid.adaptadores import informe_docx
    from convertersmartgrid.dominio import variables_resultado as vr

    ts = (RAIZ / 'frontend' / 'src' / 'shared' / 'variablesResultado.ts')
    assert ts.is_file()
    web = {m[0]: {'nombre': m[1], 'variable': m[2], 'unidad': m[3]} for m in re.findall(
        r"(\w+): \{ nombre: '([^']+)', variable: '([^']+)', unidad: '([^']+)' \}", ts.read_text(encoding='utf-8'))}
    assert web == {k: {c: d[c] for c in ('nombre', 'variable', 'unidad')} for k, d in vr.variables().items()}
    for f in ('frontend/src/features/plano/CapasResultados.tsx', 'frontend/src/features/powerfactory/EstudiosPF.tsx'):
        assert 'variablesResultado' in (RAIZ / f).read_text(encoding='utf-8'), f
    rotulos = {k: t for k, t, _d in informe_docx._RESUMEN_RESULTADOS}
    assert rotulos['vm_min'] == vr.etiqueta('tension', 'Tensión mínima')
    assert rotulos['cargabilidad_max'] == vr.etiqueta('cargabilidad', 'Cargabilidad máxima')
    assert rotulos['cabecera_kw'] == vr.etiqueta('potencia_activa', 'Potencia activa en cabecera')
    assert rotulos['perdidas_kw'] == vr.etiqueta('perdidas')
