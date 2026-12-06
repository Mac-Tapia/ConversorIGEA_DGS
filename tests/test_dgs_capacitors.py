"""Pruebas del motor base de conversión.

Spec 034: 034:RF-12.
"""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _perfil_de_referencia(tmp_path, monkeypatch):
    """086:RF-176: los tamaños de banco por tensión ya no están en el código; los da el perfil de referencia."""
    from convertersmartgrid.dominio.perfil_empresa import VARIABLE_RUTA

    activo = tmp_path / 'perfil_empresa.json'
    activo.write_text('{"perfil": "referencia"}', encoding='utf-8')
    monkeypatch.setenv(VARIABLE_RUTA, str(activo))


def _model():
    from convertersmartgrid.dominio.model import CapacitorBank, FeederModel, Node

    return FeederModel(
        name='CA191', network_id='NET_CA191', nominal_kv=10,
        source_node='N1', nodes={'N1': Node('N1', 0, 0)},
        lines=[], loads=[], devices=[], line_types={},
        capacitors=[
            CapacitorBank('BC_450', 'N1', 'NET_CA191', 'CA191', 'ABC',
                          150, 3, 450, 10, True),
            CapacitorBank('BC_SIN_Q', 'N1', 'NET_CA191', 'CA191', 'A',
                          None, 1, None, 10, True,
                          issues=('MISSING_CAPACITOR_CAPACITY',)),
        ],
    )


def test_dgs_preserves_source_capacity_and_completes_missing_10kv_bank_from_catalog(tmp_path):
    from convertersmartgrid.adaptadores.dgs import write_dgs
    from convertersmartgrid.adaptadores.validate import parse_dgs

    path = tmp_path / 'CA191.dgs'
    manifest = write_dgs(_model(), path)
    tables = parse_dgs(path)
    rows = tables['ElmShnt']['rows_dict']

    assert len(rows) == 2
    assert rows[0]['loc_name'] == 'BC_450'
    assert rows[0]['ctech'] == '1'
    assert rows[0]['shtype'] == '2'
    assert rows[0]['qcapn'] == '0.15'
    assert rows[0]['ncapx'] == rows[0]['ncapa'] == '3'
    assert rows[0]['qtotn'] == '0.45'
    assert rows[0]['ushnm'] == '10'
    assert rows[0]['outserv'] == '0'
    corrected = next(row for row in rows if row['loc_name'] == 'BC_SIN_Q')
    assert corrected['qcapn'] == corrected['qtotn'] == '0.3'
    assert corrected['ncapx'] == corrected['ncapa'] == '1'
    assert manifest.shunt_fids == {
        ('NET_CA191', 'BC_450'): rows[0]['FID'],
        ('NET_CA191', 'BC_SIN_Q'): corrected['FID'],
    }
    assert manifest.capacitor_issues == ({
        'capacitor_id': 'BC_SIN_Q', 'feeder': 'CA191',
        'network_id': 'NET_CA191', 'node_id': 'N1',
        'codes': ['CAPACITOR_CAPACITY_FROM_CATALOG'],
        'message': 'Capacidad faltante corregida en N1: catálogo 10 kV = 300 kVAr.',
    },)


def test_dgs_uses_450_kvar_catalog_value_at_22_9kv(tmp_path):
    from convertersmartgrid.adaptadores.dgs import write_dgs
    from convertersmartgrid.dominio.model import CapacitorBank, FeederModel, Node
    from convertersmartgrid.adaptadores.validate import parse_dgs

    model = FeederModel(
        name='SE220', network_id='NET_SE220', nominal_kv=22.9,
        source_node='B22', nodes={'B22': Node('B22', 0, 0)},
        lines=[], loads=[], devices=[], line_types={},
        capacitors=[CapacitorBank(
            'BC_CAT', 'B22', 'NET_SE220', 'SE220', 'ABC', None, 3, None, None, True,
            issues=('MISSING_CAPACITOR_CAPACITY',),
        )],
    )
    manifest = write_dgs(model, tmp_path / 'SE220.dgs')
    row = parse_dgs(tmp_path / 'SE220.dgs')['ElmShnt']['rows_dict'][0]
    assert row['qcapn'] == '0.15'
    assert row['qtotn'] == '0.45'
    assert manifest.capacitor_banks[0]['capacity_origin'] == 'catalog_voltage'
    assert manifest.capacitor_banks[0]['correction']['node_id'] == 'B22'


def test_complete_bank_has_one_terminal_cubicle(tmp_path):
    from convertersmartgrid.adaptadores.dgs import write_dgs
    from convertersmartgrid.adaptadores.validate import parse_dgs

    path = tmp_path / 'CA191.dgs'
    manifest = write_dgs(_model(), path)
    tables = parse_dgs(path)
    shunt_fid = manifest.shunt_fids[('NET_CA191', 'BC_450')]
    cubicles = [row for row in tables['StaCubic']['rows_dict'] if row['obj_id'] == shunt_fid]

    assert len(cubicles) == 1
    assert cubicles[0]['fold_id'] == manifest.node_fids['N1']


def test_feeder_metadata_includes_shunt_assignment(tmp_path):
    from convertersmartgrid.adaptadores.dgs import write_dgs
    from convertersmartgrid.adaptadores.feeder_metadata import assignments_from_model, read_feeder_metadata, write_feeder_metadata

    model = _model()
    manifest = write_dgs(model, tmp_path / 'CA191.dgs')
    shunts = [row for row in assignments_from_model(model, manifest)
              if row.class_name == 'ElmShnt']

    assert len(shunts) == 2
    assert shunts[0].loc_name == 'BC_450'
    assert shunts[0].terminal == 'N1'
    assert shunts[0].feeder == 'CA191'
    assert shunts[0].network_id == 'NET_CA191'
    sidecar = tmp_path / 'CA191_feeder_metadata.json'
    write_feeder_metadata(
        assignments_from_model(model, manifest), tmp_path / 'CA191.dgs', sidecar,
        capacitor_banks=manifest.capacitor_banks,
        capacitor_issues=manifest.capacitor_issues,
    )
    payload = read_feeder_metadata(sidecar, expected_dgs=tmp_path / 'CA191.dgs')
    assert payload['capacitor_banks'][0]['total_source_mvar'] == .45
    assert payload['capacitor_issues'][0]['codes'] == ['CAPACITOR_CAPACITY_FROM_CATALOG']
