"""022:RF-129 — los alimentadores de la estructura que el archivo trae solo con su fuente se dicen aparte.

Chincha (2026-12-11): PN208 y CHN103 están en la estructura de sus SET, pero el TXT solo trae su fuente; quedaban
mezclados en «faltan» con los alimentadores de otros sistemas, sin causa.
"""
from types import SimpleNamespace

from convertersmartgrid.aplicacion import batch, combine, enlaces
from convertersmartgrid.dominio import estructura as est


def test_022_rf129_solo_fuente_aparte_con_su_aviso(monkeypatch):
    monkeypatch.setattr(est, 'asignar', lambda e, a: SimpleNamespace(
        faltan=['A9', 'B7', 'Z1'], omitidos={}, set_de={}, sets=[]))
    monkeypatch.setattr(combine, 'estructurar', lambda c, e, a: [])
    monkeypatch.setattr(enlaces, 'abrir_caminos_cerrados', lambda c: [])
    monkeypatch.setattr(enlaces, 'enlaces', lambda c: [])
    monkeypatch.setattr(batch, 'adaptador', lambda nombre: SimpleNamespace(disponible=lambda: False,
                                                                          validar_unida=None))
    combinado = SimpleNamespace(warnings=[], combined=SimpleNamespace(barras_set=[], sin_set=[]))
    r = batch._por_set(combinado, object(), ['A1'], solo_fuente={'A9', 'B7', 'OTRO'})
    assert r['solo_fuente'] == ['A9', 'B7']
    assert r['faltan'] == ['A9', 'B7', 'Z1'], 'la lista de la estructura no cambia'
    aviso = [a for a in r['avisos'] if 'el archivo solo trae su fuente' in a]   # 022:RF-129
    assert aviso and aviso[0].startswith('A9, B7: el archivo solo trae su fuente')
    sin = batch._por_set(combinado, object(), ['A1'])
    assert sin['solo_fuente'] == [] and not any('el archivo solo trae su fuente' in a for a in sin['avisos'])
