"""El oráculo corrige, antes de importar, la demanda de relleno o fuera de escala (spec 057).

Caso real que lo motivó (2026-11-01): en la copia VNR-GIS <paquete> de una distribuidora real,
``Sed.MaxDemTotal`` vale 39 kW en las 8 729 SED, con potencias instaladas de 5 a 2 000 kVA.
NJA292 llegó a DIgSILENT con 470 SED de 5 kVA al 780 %; el oráculo dijo «no converge», se
importó igual y DIgSILENT bajó la demanda al 10 % sin converger. Aquí se fuerza ese relleno
sobre exports sintéticos, en las dos disposiciones.
"""

from __future__ import annotations

import dataclasses
import math

import pytest

pytest.importorskip('pandapower')

from convertersmartgrid.adaptadores import oraculo  # noqa: E402
from convertersmartgrid.dominio.model import build_feeder_model  # noqa: E402
from convertersmartgrid.aplicacion.reglas import REGLAS_PROYECTO, SIN_REGLAS, aplicar_reglas  # noqa: E402
from convertersmartgrid.dominio.sed_potencia import FP_CORRECCION, corregir_demanda, demanda_fuera_de_escala  # noqa: E402
from synthetic_export import ExportSpec, load_export  # noqa: E402

LAYOUTS = ('reducido', 'completo')
KVA = (5.0, 10.0, 25.0, 50.0, 100.0, 160.0)


def _modelo(tmp_path, layout='reducido', seed=11):
    spec = ExportSpec(feeders=1, sections_per_feeder=8, loads_per_feeder=6, layout=layout, seed=seed)
    ds = load_export(spec, tmp_path / layout)
    modelo = build_feeder_model(ds, ds.feeder_ids()[0], strict=True)
    # Potencias instaladas distintas, como en la fuente real.
    modelo.seds = [dataclasses.replace(s, design_kva=KVA[i % len(KVA)])
                   for i, s in enumerate(sorted(modelo.seds, key=lambda s: s.load_key))]
    return modelo


def _relleno(modelo, kw):
    """La misma demanda en todas las cargas de SED, sin reactiva, como EMPB25_V2."""
    claves = {s.load_key for s in modelo.seds}
    modelo.loads = [dataclasses.replace(c, p_mw=kw / 1000.0, q_mvar=0.0)
                    if (c.section_id, c.device_number) in claves else c for c in modelo.loads]
    return modelo


def _kva(modelo):
    return {s.load_key: float(s.design_kva) for s in modelo.seds}


@pytest.mark.parametrize('layout', LAYOUTS)
def test_reconoce_la_demanda_de_relleno(tmp_path, layout):
    """057:RF-2 — el mismo valor en todas las SED con kVA distintos es relleno."""
    modelo = _relleno(_modelo(tmp_path, layout), 3.9)   # 3,9 kW: dentro de todas las SED
    assert demanda_fuera_de_escala(modelo) == sorted(_kva(modelo))


def test_reconoce_la_sed_que_supera_su_potencia(tmp_path):
    """057:RF-2 — una SED con más carga que su potencia instalada está fuera de escala."""
    modelo = _modelo(tmp_path)
    kva = _kva(modelo)
    # Cada carga distinta y dentro de su SED, salvo una al triple de su potencia.
    pequena = min(kva, key=lambda k: (kva[k], k))
    nuevas = []
    for i, c in enumerate(modelo.loads):
        clave = (c.section_id, c.device_number)
        if clave in kva:
            p = kva[clave] * 3.0 if clave == pequena else kva[clave] * 0.1 * (1 + i / 100)
            c = dataclasses.replace(c, p_mw=p / 1000.0, q_mvar=0.0)
        nuevas.append(c)
    modelo.loads = nuevas
    assert demanda_fuera_de_escala(modelo) == [pequena]


def test_no_toca_la_demanda_real_ni_la_cero(tmp_path):
    """057:RF-2 — demanda propia dentro de su SED, o en cero, no es relleno."""
    modelo = _modelo(tmp_path)
    kva = _kva(modelo)
    nuevas = []
    for i, c in enumerate(modelo.loads):
        clave = (c.section_id, c.device_number)
        if clave in kva:
            p = 0.0 if i == 0 else kva[clave] * 0.3 * (1 + i / 50)
            c = dataclasses.replace(c, p_mw=p / 1000.0)
        nuevas.append(c)
    modelo.loads = nuevas
    assert demanda_fuera_de_escala(modelo) == []


def test_corrige_por_la_potencia_instalada(tmp_path):
    """057:RF-3 — P = kVA × factor × 0,98 y Q con el mismo FP; el cambio queda anotado."""
    modelo = _relleno(_modelo(tmp_path), 39.0)
    kva = _kva(modelo)
    claves = demanda_fuera_de_escala(modelo)
    cambios = corregir_demanda(modelo, claves, 0.5)
    seno = math.sqrt(1.0 - FP_CORRECCION ** 2)
    por_clave = {(c.section_id, c.device_number): c for c in modelo.loads}
    for clave in claves:
        c = por_clave[clave]
        assert c.p_mw == pytest.approx(kva[clave] * 0.5 * FP_CORRECCION / 1000.0)
        assert c.q_mvar == pytest.approx(kva[clave] * 0.5 * seno / 1000.0)
    assert len(cambios) == len(claves)
    assert all(ch.p_fuente_kw == pytest.approx(39.0) for ch in cambios)


@pytest.mark.parametrize('layout', LAYOUTS)
def test_el_oraculo_busca_el_factor_y_converge(tmp_path, layout):
    """057:RF-1, 057:RF-3 — sin converger, busca el mayor factor ≤ 0,8 con el que converge."""
    modelo = _relleno(_modelo(tmp_path, layout), 50_000.0)   # 50 MW por SED: no converge
    assert not oraculo.validar(modelo).convergio
    res = oraculo.corregir_para_converger(modelo)
    assert res.convergio and 0.0 < res.factor <= 0.8
    assert oraculo.validar(modelo).convergio
    kva = _kva(modelo)
    for c in modelo.loads:
        clave = (c.section_id, c.device_number)
        if clave in kva:
            s = math.hypot(c.p_mw, c.q_mvar) * 1000.0
            assert s <= kva[clave] * 0.8 + 1e-9


def test_no_corrige_lo_que_ya_converge(tmp_path):
    """057:RF-1 — si el oráculo converge, el modelo queda como lo trae la fuente."""
    modelo = _relleno(_modelo(tmp_path), 3.9)
    antes = repr(sorted(modelo.loads, key=lambda c: (c.section_id, c.device_number)))
    res = oraculo.corregir_para_converger(modelo)
    assert res.convergio and not res.cambios
    assert repr(sorted(modelo.loads, key=lambda c: (c.section_id, c.device_number))) == antes


def test_aplicar_reglas_lo_informa_y_es_determinista(tmp_path):
    """057:RF-4 — la corrección va al informe de reglas con el valor de la fuente y el nuevo."""
    informes = []
    for i in range(2):
        modelo = _relleno(_modelo(tmp_path / str(i)), 50_000.0)
        informes.append(aplicar_reglas(modelo, REGLAS_PROYECTO))
    dc = informes[0]['demanda_corregida']
    assert dc['convergio'] and dc['sed'] > 0 and 0 < dc['factor'] <= 0.8
    assert all('50000' in linea and 'kW' in linea for linea in dc['lineas'])
    assert informes[0] == informes[1]
    modelo = _relleno(_modelo(tmp_path / 'literal'), 50_000.0)
    assert 'demanda_corregida' not in aplicar_reglas(modelo, SIN_REGLAS)


def test_la_importacion_sigue_si_el_oraculo_no_converge(tmp_path, monkeypatch):
    """057:RF-5, 057:RF-6, 081:RF-57, 081:RF-58 — antes quedaba fuera; ahora se importa con su aviso y DIgSILENT dice la última palabra."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    ws.out_dir.mkdir(parents=True)
    jobs = []
    for nombre in ('BIEN', 'MAL'):
        dgs = ws.out_dir / f'{nombre}.dgs'
        dgs.write_text('DGS', encoding='ascii')
        dgs.with_name(f'{nombre}_feeder_metadata.json').write_text('{}', encoding='utf-8')
        jobs.append((nombre, dgs, None))
    monkeypatch.setattr(services, 'dgs_jobs', lambda _ws, _feeders: (jobs, []))
    monkeypatch.setattr(services, '_script', lambda _name: tmp_path / 'script.py')
    monkeypatch.setattr(services, '_require_pf', lambda: (tmp_path, tmp_path / 'python.exe'))
    monkeypatch.setattr(services, 'pf_subprocess_env', lambda _pf_dir: {})
    monkeypatch.setattr(services, 'project_root', lambda: tmp_path)
    monkeypatch.setattr(services, 'carpeta_pf', lambda: 'Carpeta')
    monkeypatch.setattr(services, 'powerfactory_status', lambda: {'interpreter_reason': 'test'})
    monkeypatch.setattr(services, 'pandapower_preflight', lambda *_args: {
        'disponible': True, 'avisos': [], 'feeders': [],
        'no_convergen': {'MAL': 'ERROR no_converge [TR_X]: el flujo no converge'},
    })
    logs: list[str] = []
    commands: list[list[str]] = []
    def importar(command, **_kwargs):
        import json
        from pathlib import Path
        commands.append(command)
        dgs = command[command.index('--import-dgs') + 1]
        Path(command[command.index('--output-json') + 1]).write_text(json.dumps({
            'feeder': Path(dgs).stem, 'powerfactory_runtime_pass': True,
            'import': {'ok': True, 'dgs': dgs, 'project_path': 'UNITARIO', 'project_folder': 'Carpeta'},
            'source_verification': {'status': 'NOT_REQUESTED'},
            'load_flow': {'requested': True, 'return_code': 0, 'ldf_valid': True},
        }), encoding='utf-8')
        return 0
    ctx = SimpleNamespace(log=logs.append, progress=lambda *_a: None, check_cancel=lambda: None,
                          run_process=importar)

    result = services.powerfactory_flow(ws, ctx, ['BIEN', 'MAL'])

    from pathlib import Path
    importados = [Path(c[c.index('--import-dgs') + 1]) for c in commands]
    assert [p.name for p in importados] == ['BIEN.dgs', 'MAL.dgs']
    assert all(p.parent != ws.out_dir for p in importados)  # 065:RF-6: entrada fijada por trabajo.
    # Su flujo de DIgSILENT converge en este doble: OK, y se dice que el oráculo no opinaba igual.
    assert result['ok'] == 2 and result['failed'] == 0 and 'TR_X' in result['avisos_oraculo']['MAL']
    assert any(l.startswith('OK MAL') for l in result['lines'])
    assert any('el oráculo no lo dio por bueno' in l and 'TR_X' in l for l in result['lines'])
    assert any('AVISO oráculo MAL' in l for l in logs)


def test_057_rf7_el_flujo_que_diverge_no_deja_avisos_numericos(ds):
    """057:RF-7 — el 2026-12-01, al convertir un sistema real, el primer flujo de un alimentador con una SED a 11 veces su
    potencia dejó 174 avisos de pandapower (matriz singular, divisiones inválidas) en el registro de la web, aunque el
    oráculo ya lo daba por «no converge» y lo corregía. Con los TXT reales (CSG_*), el primer alimentador cuyo flujo no
    converge con los datos de la fuente: su divergencia es su resultado, sin avisos, y la corrección converge igual."""
    import warnings

    from convertersmartgrid.dominio.model import build_feeder_model

    for network_id in sorted(ds.feeder_ids()):
        modelo = build_feeder_model(ds, network_id, strict=False)
        if not demanda_fuera_de_escala(modelo):
            continue
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter('always')
            informe = oraculo.validar(modelo, comparar=False)
        if informe.convergio:
            continue
        numericos = [a for a in avisos if a.category.__name__ in ('RuntimeWarning', 'MatrixRankWarning')]
        assert not numericos, [f'{a.category.__name__}: {a.message}' for a in numericos[:3]]
        assert any(h.codigo in ('no_converge', 'tension_imposible') for h in informe.errores), informe.errores
        assert oraculo.corregir_para_converger(modelo).convergio
        return
    pytest.skip('ningún alimentador de la entrega diverge con los datos de su fuente')


def test_057_rf8_sin_memoria_no_es_no_converge(tmp_path, monkeypatch):
    """057:RF-8 — el 2026-12-05, con la máquina sin memoria, el mismo alimentador de otra empresa salió con su demanda
    corregida al 0,3625 de su potencia con un proceso y al 0,3375 con dos: un flujo que se quedó sin memoria contaba como
    «no converge» y la búsqueda del factor bajaba. Quedarse sin memoria no es un resultado del flujo: se propaga, y el
    factor no depende de la memoria libre."""
    modelo = _relleno(_modelo(tmp_path), 50_000.0)
    sin_fallo = oraculo.corregir_para_converger(_relleno(_modelo(tmp_path / 'b'), 50_000.0))
    real = oraculo.ejecutar
    llamadas = {'n': 0}

    def a_veces_sin_memoria(pp, net):
        llamadas['n'] += 1
        if llamadas['n'] == 2:  # la del tope: sin el fallo, converge ahí y el factor es 0,8
            raise MemoryError('Unable to allocate 1.2 GiB')
        return real(pp, net)

    monkeypatch.setattr(oraculo, 'ejecutar', a_veces_sin_memoria)
    with pytest.raises(MemoryError):
        oraculo.corregir_para_converger(modelo)
    monkeypatch.setattr(oraculo, 'ejecutar', lambda pp, net: (_ for _ in ()).throw(MemoryError('sin memoria')))
    with pytest.raises(MemoryError):
        oraculo.validar(_relleno(_modelo(tmp_path / 'c'), 3.9))
    monkeypatch.setattr(oraculo, 'ejecutar', real)
    assert oraculo.corregir_para_converger(_relleno(_modelo(tmp_path / 'd'), 50_000.0)).factor == sin_fallo.factor