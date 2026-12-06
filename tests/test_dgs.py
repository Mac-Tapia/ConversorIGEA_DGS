"""Spec 115, RF-6: el DGS dice de qué elemento de la fuente viene cada objeto y marca lo que crea el conversor.

En DIgSILENT no había forma de distinguir lo que trajo el conversor de lo que añadió el operador (Pisco, 2026-12-03: los
bancos y los cables en paralelo que el usuario puso a mano en «Sin proyecto»), ni de cruzar un objeto con su código de
la fuente sin repetir el cálculo de su nombre (111, ``dgs.nombre_en_pf``)."""
from __future__ import annotations

from dataclasses import replace

from convertersmartgrid.adaptadores.dgs import CHR_NAME_MAX, MARCA_DEL_CONVERSOR, write_dgs
from convertersmartgrid.adaptadores.schema import load_schema
from convertersmartgrid.adaptadores.validate import parse_dgs, total_fids
from convertersmartgrid.dominio.model import SwitchingDevice
from test_combine import _alimentador

#: Un código de la fuente más largo que ``chr_name`` (VNR-GIS nombra así sus nodos).
LARGO = 'NODE_2010_328535_SE30366'


def _modelo():
    m = _alimentador('A', 10.0, ['A_H', 'A_1', LARGO], con_carga='A_1')
    corte = SwitchingDevice('SWITCH', m.lines[0].section_id, '', 0, 'A_H', 'EQ7', 'S-107', 'ABC', 1, 0, 1)
    return replace(m, devices=[corte])


def _tablas(tmp_path, nombre='a.dgs'):
    out = tmp_path / nombre
    write_dgs(_modelo(), out)
    return out, {k: v['rows_dict'] for k, v in parse_dgs(out).items()}


def test_115_rf6_la_tabla_general_marca_lo_que_crea_el_conversor(tmp_path):
    """115:RF-6 — la entrada «Source» de la tabla General pone ``dat_src`` a todo lo que crea la importación
    (DGS_Documentation p. 7: hasta tres caracteres); con ella se distingue en DIgSILENT lo del conversor de lo que
    añadió el operador. La versión sigue siendo la primera fila y ningún FID se repite."""
    out, t = _tablas(tmp_path)
    general = [(r['Descr'], r['Val']) for r in t['General']]
    assert general == [('Version', load_schema().general_version), ('Source', MARCA_DEL_CONVERSOR)]
    assert MARCA_DEL_CONVERSOR == 'CSG' and len(MARCA_DEL_CONVERSOR) <= 3
    fids = [f for f, _tabla in total_fids(parse_dgs(out))]
    assert len(fids) == len(set(fids))


def test_115_rf6_cada_objeto_de_la_fuente_con_su_codigo_en_chr_name(tmp_path):
    """115:RF-6 — cada barra, tramo, carga, SED (subestación y transformador) y maniobra lleva en ``chr_name`` su código
    de la fuente (DGS_Documentation p. 52: el identificador de una base externa); lo que crea el conversor (la barra de
    BT de la SED, los cubículos, los tipos) no lleva ninguno, y un código que no cabe en sus 20 caracteres tampoco: uno
    cortado señalaría a otro elemento."""
    _out, t = _tablas(tmp_path)
    m = _modelo()
    terms = {r['loc_name']: r for r in t['ElmTerm']}
    assert terms['A_H']['chr_name'] == 'A_H' and terms['A_1']['chr_name'] == 'A_1'
    assert len(LARGO) > CHR_NAME_MAX and terms[LARGO]['chr_name'] == ''
    assert terms['SE_A_BT']['chr_name'] == ''
    assert {r['loc_name']: r['chr_name'] for r in t['ElmLne']} == {x.section_id: x.section_id for x in m.lines}
    assert [r['chr_name'] for r in t['ElmLod']] == ['D1']
    assert [r['chr_name'] for r in t['ElmTr2']] == ['SE_A']
    assert {r['loc_name']: r['chr_name'] for r in t['ElmSubstat']} == {'SE_A': 'SE_A'}
    assert [r['chr_name'] for r in t['StaSwitch']] == ['S-107']
    for tabla in ('ElmTerm', 'ElmLne', 'ElmLod', 'ElmTr2', 'ElmSubstat', 'ElmShnt', 'StaSwitch'):
        assert 'chr_name' in load_schema().fields(tabla), tabla


def test_115_rf6_el_dgs_sigue_siendo_el_mismo_byte_a_byte(tmp_path):
    """115:RF-6 — con el código y la marca, dos escrituras del mismo modelo dan el mismo DGS."""
    a, _ = _tablas(tmp_path, 'a.dgs')
    b, _ = _tablas(tmp_path, 'b.dgs')
    assert a.read_bytes() == b.read_bytes()
