"""Spec 042, T112 (RF-159) — la capacidad de los transformadores de potencia de cada SET, del F-202 del PIT vigente,
contrastada con la ``CentroTransformacion`` de VNR-GIS; la SET que pasa su capacidad firme con las cargas nuevas recibe
las definitivas: transformador nuevo, ampliación o SET nueva. Las filas sintéticas tienen la forma del F-202 publicado,
con nombres inventados; la lectura del libro real va con ``CSG_PIT_F100`` (y ``CSG_VNR_BAK`` para el contraste)."""
from __future__ import annotations

import os

import pytest

from convertersmartgrid.dominio.pit import capacidad_set as cs

ANIOS = list(range(2022, 2031))


def _fila(sistema, nombre, desc, lado, kv, fab, valores):
    return [sistema, nombre, desc, lado, kv, fab, *valores]


def _f202():
    """Tres SET: una con un transformador, otra que cambia el de 20 MVA por uno de 50 en 2023 (y lo anota en texto),
    y otra con dos transformadores en 10 kV (N-1) y un lado de 60 kV."""
    n = len(ANIOS)
    return [
        ['OSINERGMIN'] + [''] * (n + 5),
        ['', 'IDENTIFICACIÓN DE LAS SET´s EXISTENTES QUE SUPERAN LA CAPACIDAD DE DISEÑO'] + [''] * (n + 4),
        ['ÁREA DE DEMANDA', 99.0] + [''] * (n + 4),
        ['Sistema Eléctrico', 'NOMBRE DE LA SET', 'DESCRIPCIÓN', 'TENSIÓN', '', 'Año Fabricación'] + [''] * n,
        ['', '', '', 'Lado', 'kV', '', *[float(a) for a in ANIOS]],
        ['', '', '', '', '', '', *[float(a - 2024) for a in ANIOS]],
        _fila('Norte', 'SET AT/MT ALFA', 'MAX. DEM. (1)', 'LV', 23.0, '', [20.0 + i for i in range(n)]),
        _fila('', 'TP - 60/23 kV - 25 MVA', 'POT. INST. (MVA)', 'LV', 23.0, 2010.0, [25.0] * n),
        _fila('', '', 'FACTOR DE USO', 'LV', 23.0, '', [0.8] * n),
        _fila('', 'SET AT/MT BETA', 'MAX. DEM. (1)', 'LV', 23.0, 'SET Nueva', [15.0] * n),
        _fila('', 'TP - 60/23 kV - 20 MVA', 'POT. INST. (MVA)', 'LV', 23.0, 2000.0, [20.0, 'TP Disponible'] + [''] * (n - 2)),
        _fila('', 'TP 60/23 kV - 50 MVA', 'POT. INST. (MVA)', 'LV', 23.0, 2023.0, [''] + [50.0] * (n - 1)),
        _fila('Sur', 'S.E. Gamma', 'MAX. DEM. (1)', 'LV1', 10.0, '', [30.0] * n),
        _fila('', 'TP-60/10 kV - 25 MVA', 'POT. INST.  (MVA)', 'LV1', 10.0, 2015.0, [25.0] * n),
        _fila('', 'TP-60/10 kV - 15 MVA', 'POT. INST.  (MVA)', 'LV2', 10.0, 2018.0, [15.0] * n),
        _fila('', '', 'POT. INST.  (MVA)', 'HV', 60.0, '', [40.0] * n),
        _fila('', '', 'MAX. DEM. (1)', 'HV', 60.0, '', [31.0] * n),
    ]


def test_042_rf159_la_capacidad_de_cada_set_por_tension_y_anio():
    """042:RF-159 — por SET y tensión, la instalada (suma de sus transformadores de ese año) y la demanda; el texto
    de una celda («TP Disponible») no suma y queda en los avisos; el factor de uso no es un dato aparte."""
    sets, avisos = cs.capacidades_del_f202(_f202())
    assert [(s.sistema, s.nombre, s.clave) for s in sets] == [('Norte', 'SET AT/MT ALFA', 'ALFA'),
                                                             ('Norte', 'SET AT/MT BETA', 'BETA'),
                                                             ('Sur', 'S.E. Gamma', 'GAMMA')]
    alfa, beta, gamma = sets
    assert alfa.instalada == {23.0: {a: 25.0 for a in ANIOS}} and alfa.demanda[23.0][2026] == 24.0
    assert beta.instalada[23.0][2022] == 20.0 and beta.instalada[23.0][2023] == 50.0 and beta.instalada_mt(2026) == 50.0
    assert gamma.instalada[10.0][2026] == 40.0 and gamma.instalada[60.0][2026] == 40.0 and gamma.instalada_mt(2026) == 40.0
    assert [t['descripcion'] for t in gamma.transformadores][:2] == ['TP-60/10 kV - 25 MVA', 'TP-60/10 kV - 15 MVA']
    assert any('BETA a 23 kV, sin número en 2023: TP Disponible' in a for a in avisos)


def test_042_rf159_contraste_con_la_potencia_instalada_de_vnr_gis():
    """042:RF-159 — casadas por el nombre sin «SET», «AT/MT» ni tildes; la diferencia, en %; lo que solo está en una
    de las dos fuentes se lista con la otra vacía."""
    sets, _ = cs.capacidades_del_f202(_f202())
    centros = {'S01': {'nombre': 'Alfa', 'kva': 25000.0}, 'S02': {'nombre': 'SET Beta', 'kva': 40000.0},
               'S09': {'nombre': 'Delta', 'kva': 9000.0}}
    filas = {f['clave']: f for f in cs.contrastar_con_vnr(sets, centros, 2026)}
    assert filas['ALFA']['pit_mva'] == 25.0 and filas['ALFA']['vnr_mva'] == 25.0 and filas['ALFA']['diferencia_pct'] == 0.0
    assert filas['BETA']['diferencia_pct'] == 25.0 and filas['BETA']['vnr_codigos'] == ['S02']
    assert filas['GAMMA']['vnr_mva'] is None and filas['DELTA']['pit_mva'] is None and filas['DELTA']['vnr_mva'] == 9.0


def test_042_rf159_la_set_que_pasa_su_firme_recibe_las_tres_definitivas():
    """042:RF-159 — Gamma tiene dos transformadores en 10 kV: su firme es la instalada menos el mayor (40 − 25); con 18
    MVA la pasa. Alfa, con uno solo, usa la reserva del perfil (25 × 0,8 = 20). Una inversión aprobada del PIT entra
    como vinculante desde su año. Sin reserva en el perfil no se supone ninguna y se avisa."""
    sets, _ = cs.capacidades_del_f202(_f202())
    reserva = cs.reserva_del_perfil({'planificacion': {'reserva_set_pct': 20}})
    r = cs.definitivas_por_capacidad(sets, {'Gamma': {10.0: 18.0}, 'SET ALFA': {23.0: 21.0}, 'Beta': {23.0: 30.0}},
                                     2026, reserva_pct=reserva)
    pasan = {(p['set'], p['kv']): p for p in r['pasan']}
    assert set(pasan) == {('S.E. Gamma', 10.0), ('SET AT/MT ALFA', 23.0)}
    g = pasan[('S.E. Gamma', 10.0)]
    assert (g['firme_mva'], g['exceso_mva']) == (15.0, 3.0) and g['firme'].startswith('N-1')
    assert [d['obra'] for d in g['definitivas']] == ['transformador_nuevo', 'ampliacion_set', 'set_nueva']
    assert all(d['plazo'] == 'definitiva' and d['mva_minimo'] == 3.0 for d in g['definitivas'])
    assert pasan[('SET AT/MT ALFA', 23.0)]['firme_mva'] == 20.0
    # La ampliación aprobada de Gamma (5 MVA en 10 kV, 2026) deja la firme en 20: ya no la pasa ese año.
    r = cs.definitivas_por_capacidad(sets, {'Gamma': {10.0: 18.0}}, 2026, reserva_pct=reserva,
                                     vinculantes=[{'set': 'SET Gamma', 'kv': 10.0, 'mva': 5.0, 'anio': 2026}])
    assert r['pasan'] == []
    sin = cs.definitivas_por_capacidad(sets, {'Alfa': {23.0: 24.0}, 'Omega': {23.0: 1.0}}, 2026)
    assert sin['pasan'] == [] and any('sin reserva' in a for a in sin['avisos'])
    assert 'Omega: no está en el F-202' in sin['avisos']
    with pytest.raises(cs.CapacidadError, match='reserva_set_pct'):
        cs.reserva_del_perfil({'planificacion': {'reserva_set_pct': 120}})


def test_042_rf159_sin_cabecera_del_f202_se_dice():
    """042:RF-159 — una hoja que no es el F-202 no se lee a medias."""
    with pytest.raises(cs.CapacidadError, match='sin la cabecera'):
        cs.capacidades_del_f202([['OSINERGMIN'], ['otra cosa']])


@pytest.mark.skipif(not os.environ.get('CSG_PIT_F100'), reason='CSG_PIT_F100: el expediente del PIT publicado')
def test_042_rf159_el_f202_publicado_da_la_capacidad_de_cada_set():
    """042:RF-159 — el F-200 del mismo expediente que el F-100 publicado: cada SET con su instalada en el año 2 del
    periodo, con la huella del libro; con ``CSG_VNR_BAK``, contrastada con la ``CentroTransformacion`` del expediente
    VNR-GIS; y una SET con la demanda por encima de su instalada recibe las tres definitivas."""
    from convertersmartgrid.adaptadores.pit import capacidad_set as adaptador

    f200 = adaptador.buscar_f200(os.environ['CSG_PIT_F100'])
    assert f200 is not None
    centros = None
    if os.environ.get('CSG_VNR_BAK'):
        from convertersmartgrid.adaptadores.entrada.vnr.connectors.expediente_vnr import cargar_expediente

        exp = cargar_expediente(os.environ['CSG_VNR_BAK'], param_bak=os.environ.get('CSG_VNR_PARAM_BAK') or None,
                                conceptos=('centro_transformacion',), exportar=False)
        centros = adaptador.centros_del_expediente(exp)
        assert centros
    r = adaptador.capacidad_de_sets(f200, 2026, centros=centros)
    assert len(r['sha256']) == 64 and len(r['capacidades']) >= 2
    con_instalada = [c for c in r['capacidades'] if any(v['instalada_mva'] for v in c['por_kv'].values())]
    assert len(con_instalada) >= 2
    c = con_instalada[0]
    kv, v = next((kv, v) for kv, v in c['por_kv'].items() if v['instalada_mva'])
    r = adaptador.capacidad_de_sets(f200, 2026, demanda={c['set']: {kv: v['instalada_mva'] * 2}},
                                    perfil={'planificacion': {'reserva_set_pct': 0}})
    assert [p['set'] for p in r['pasan']] == [c['set']]
    assert [d['obra'] for d in r['pasan'][0]['definitivas']] == list(cs.DEFINITIVAS_DE_SET)
    if centros is not None:
        contraste = adaptador.capacidad_de_sets(f200, 2026, centros=centros)['contraste_vnr']
        assert any(f['pit_mva'] and f['vnr_mva'] for f in contraste)


def test_042_rf159_la_demanda_de_la_set_suma_sus_cargas_nuevas_en_su_media_tension():
    """042:RF-159 — la demanda de cada SET en el año es la máxima del F-202 en su MT más sus cargas nuevas (por el
    nombre de la SET); una SET de las cargas nuevas que el F-202 no trae se avisa y no se suma a otra."""
    sets, _ = cs.capacidades_del_f202(_f202())
    demanda, avisos = cs.demanda_con_cargas_nuevas(sets, {'Alfa': 3.0, 'SET Gamma': 2.0, 'Omega': 1.0}, 2026)
    assert demanda['SET AT/MT ALFA'] == {23.0: 27.0} and demanda['S.E. Gamma'] == {10.0: 32.0}
    assert demanda['SET AT/MT BETA'] == {23.0: 15.0}
    assert avisos == ['Omega: tiene cargas nuevas y no está en el F-202']


def test_042_rf159_la_set_de_la_red_casa_con_la_del_f202_y_suma_en_la_tension_de_su_alimentador():
    """042:RF-159 — Nasca (2026-12-10): la red llama «Nasca» y «Llipata» a las SET que el F-202 escribe «SET AT/MT
    NAZCA» y «SET AT/MT LLIPATA(Palpa)», y las 27,4 MVA de cargas nuevas no sumaban a ninguna; las dos tienen 10 y
    23 kV y sus cargas cuelgan de alimentadores de 22,9 kV. Ahora casan (sin paréntesis, por su escritura cercana si es
    una sola) y cada carga entra en la MT más cercana a su alimentador; un código solo, o dos parecidas, no casan."""
    def set_(nombre, dem):
        return cs.CapacidadSet(sistema='S', nombre=nombre, instalada={10.0: {2026: 10.0}, 23.0: {2026: 8.75}},
                               demanda={kv: {2026: v} for kv, v in dem.items()})

    sets = [set_('SET  AT/MT NAZCA', {10.0: 9.0, 23.0: 27.0}), set_('SET  AT/MT LLIPATA(Palpa)', {10.0: 1.0, 23.0: 2.0})]
    demanda, avisos = cs.demanda_con_cargas_nuevas(
        sets, {'Nasca': {22.9: 26.5, 10.0: 0.9}, 'Llipata': {22.9: 2.25}, 'SET 55': {22.9: 0.4}}, 2026)
    assert demanda['SET  AT/MT NAZCA'] == pytest.approx({10.0: 9.9, 23.0: 53.5})
    assert demanda['SET  AT/MT LLIPATA(Palpa)'] == pytest.approx({10.0: 1.0, 23.0: 4.25})
    assert any('NAZCA' in a and 'escritura cercana' in a for a in avisos)
    assert any('SET 55: tiene cargas nuevas y no está en el F-202' in a for a in avisos)
    # Sin la tensión de su alimentador y con dos MT, no se reparte a ojo.
    _, avisos = cs.demanda_con_cargas_nuevas(sets, {'Nasca': 3.0}, 2026)
    assert any('sin la tensión de su alimentador' in a for a in avisos)
    dos = [set_('SET AT/MT NAZCA', {23.0: 1.0}), set_('SET AT/MT NASCO', {23.0: 1.0})]
    assert cs.clave_en_el_f202('Nasca', {s.clave: s for s in dos}) == (None, 'más de una SET con escritura cercana')


def test_042_rf159_la_web_lee_el_f200_junto_al_f100_con_las_cargas_aplicadas(monkeypatch, tmp_path):
    """042:RF-159 — ``services._capacidad_de_las_set``: el F-200 junto al F-100 del espacio, con las cargas nuevas
    aplicadas en el proyecto sumadas por la SET de su alimentador (kVA); la SET que pasa su firme sale con sus tres
    definitivas en el registro del trabajo. Sin F-200 lo dice y no bloquea; sin espacio, no hace nada."""
    from types import SimpleNamespace

    import openpyxl

    from convertersmartgrid.adaptadores.pit import procedimiento
    from convertersmartgrid.presentacion.web import services

    carpeta = tmp_path / 'pit' / 'F-100'
    carpeta.mkdir(parents=True)
    (carpeta / 'F-100.xlsx').write_bytes(b'')
    libro = openpyxl.Workbook()
    libro.active.title = 'F-202'
    for fila in _f202():
        libro.active.append(fila)
    (tmp_path / 'pit' / 'F-200').mkdir()
    libro.save(tmp_path / 'pit' / 'F-200' / 'F-200 sintetico.xlsx')
    monkeypatch.setattr(procedimiento, 'libro_f100', lambda raiz, fuente=None: {'ruta': carpeta / 'F-100.xlsx'})
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [
        {'alimentador': 'A01', 'kw': 3000.0, 'kvar': 0.0, 'sed': 'C1'},
        {'alimentador': 'X99', 'kw': 100.0, 'kvar': 0.0, 'sed': 'C2'}])
    estructura = SimpleNamespace(set_de=lambda a: SimpleNamespace(nombre='SET Gamma', codigo='S03')
                                 if a == 'A01' else None)
    monkeypatch.setattr(services, 'estructura_del_espacio', lambda ws: estructura)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil',
                        lambda *a, **k: {'planificacion': {'reserva_set_pct': 20}})
    textos = []
    ctx = SimpleNamespace(log=textos.append)
    r = services._capacidad_de_las_set(SimpleNamespace(root=tmp_path), ctx, 'P', 2026)
    gamma = next(p for p in r['pasan'] if p['set'] == 'S.E. Gamma')
    assert gamma['demanda_mva'] == 33.0 and [d['obra'] for d in gamma['definitivas']] == list(cs.DEFINITIVAS_DE_SET)
    assert any('S.E. Gamma' in t and 'pasa su firme' in t for t in textos)
    assert any('C2' in a for a in r['avisos'])
    assert all('RF-' not in t for t in textos)
    monkeypatch.setattr(procedimiento, 'libro_f100', lambda raiz, fuente=None: None)
    assert services._capacidad_de_las_set(SimpleNamespace(root=tmp_path), ctx, 'P', 2026) is None
    assert any('sin el libro F-200' in t for t in textos)
    assert services._capacidad_de_las_set(object(), ctx, 'P', 2026) is None


def test_042_rf159_el_nombre_de_la_set_puede_ir_filas_mas_abajo_y_decir_nueva_set():
    """042:RF-159 — el F-202 vigente (2026-12-23) escribe «NUEVA SET …» en las que aún no existen y pone el nombre de
    otras en la segunda fila de su bloque: su capacidad y su demanda se sumaban a la SET de arriba (100 MVA salían 220)."""
    n = len(ANIOS)
    filas = [*_f202(),
             _fila('', '', 'FACTOR DE USO', 'HV', 60.0, '', [0.5] * n),
             _fila('', '', 'MAX. DEM. (1)', 'HV', 60.0, '', [7.0] * n),
             _fila('', 'SET AT/MT DELTA', 'MAX. DEM. (1)', 'LV', 10.0, '', [6.0] * n),
             _fila('', 'TP - 60/10 kV - 9 MVA', 'POT. INST. (MVA)', 'LV', 10.0, '', [9.0] * n),
             _fila('', 'NUEVA SET EPSILON', 'MAX. DEM. (1)', 'MV', 60.0, '', [50.0] * n),
             _fila('', 'TP 220/60/10kV-120MVA', 'POT. INST. (MVA)', 'MV', 60.0, '', [120.0] * n)]
    sets = {s.clave: s for s in cs.capacidades_del_f202(filas)[0]}
    assert list(sets) == ['ALFA', 'BETA', 'GAMMA', 'DELTA', 'EPSILON']
    assert sets['GAMMA'].instalada[60.0][2026] == 40.0 and sets['GAMMA'].demanda[60.0][2026] == 31.0
    assert sets['DELTA'].demanda == {60.0: {a: 7.0 for a in ANIOS}, 10.0: {a: 6.0 for a in ANIOS}}
    assert sets['EPSILON'].instalada == {60.0: {a: 120.0 for a in ANIOS}}
