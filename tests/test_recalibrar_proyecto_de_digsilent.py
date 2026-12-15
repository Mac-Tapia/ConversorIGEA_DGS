"""004:RF-130 a RF-135 — el carril de la web para recalibrar cualquier proyecto de DIgSILENT: uno que no salió de ninguna
conversión (de otro conversor o hecho a mano), sin red TXT, MDB ni VNR-GIS cargada en el espacio. Se escanea, se
recalibra con la medición de cabecera (y su tasa), se fijan las SED de un libro de demandas por SED y las cargas nuevas
van a su caso; la cadena de ``tools/sistema_web.py`` recibe ``--proyecto`` y no convierte ni importa nada.

Todo sintético: proyectos, alimentadores y SED inventados, sin DIgSILENT (P9, P13)."""
from __future__ import annotations

import random
from types import SimpleNamespace

import openpyxl
import pytest

from convertersmartgrid.presentacion.web import services
from convertersmartgrid.presentacion.web.app import RecalibrarIn
from convertersmartgrid.presentacion.web.workspace import Workspace, WorkspaceStore

SEMILLA = 20261211


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    from convertersmartgrid.adaptadores import powerfactory_binding

    monkeypatch.setattr(powerfactory_binding, 'alimentadores_vinculados', lambda _ws, _p: [])
    return tmp_path


def _espacio(entorno, alimentadores: list[str], *, proyecto: str = 'Carpeta/OTRO_CONVERSOR(1)'):
    """Un espacio sin fuente cargada, con libros de demanda y el proyecto en la lista leída de DIgSILENT, sin vínculo."""
    ws = WorkspaceStore(entorno / 'w').create()
    ws.demanda['cabecera'] = {'path': str(entorno / 'libros' / 'cabecera.xlsx')}
    ws.demanda['medidores'] = {'path': str(entorno / 'libros' / 'medidores.xlsx')}
    ws.pf_inventory = {'folder': 'Carpeta', 'projects': [
        {'name': proyecto.rsplit('/', 1)[-1], 'path': proyecto, 'feeders': list(alimentadores)},
        {'name': 'VINCULADO', 'path': 'Carpeta/VINCULADO', 'feeders': ['X1'], 'binding': {'project': 'VINCULADO'}}]}
    return ws, proyecto


def _alimentadores(n: int | None = None) -> list[str]:
    rnd = random.Random(SEMILLA)
    return [f'A{rnd.randint(100, 999)}{i}' for i in range(n or rnd.randint(4, 12))]


def _ctx(comandos: list):
    return SimpleNamespace(run_process=lambda cmd, **kw: comandos.append(cmd) or 0, job=SimpleNamespace(id='j'),
                           log=lambda _m: None)


def test_proyecto_sin_conversion_se_puede_recalibrar_sin_fuente(entorno):
    """004:RF-130, 004:RF-132 — un proyecto de la lista de DIgSILENT sin vínculo se recalibra desde la web con sus alimentadores
    leídos, sin pedir que se convierta ni que haya fuente cargada; uno vinculado o que no está en la lista, no."""
    feeders = _alimentadores()
    ws, proyecto = _espacio(entorno, feeders)
    assert not ws.inputs if hasattr(ws, 'inputs') else True
    datos = services.recalibrar_datos(ws, proyecto)
    assert datos['de_digsilent'] is True and datos['proyecto_existente'] == proyecto
    assert datos['del_sistema'] == feeders and 'alimentadores' not in datos
    # 028:RF-40: se puede elegir una parte; uno que no es del proyecto, no.
    assert services.comprobar_solo_del_sistema(datos, [feeders[0].lower()]) == [feeders[0]]
    with pytest.raises(services.UserError):
        services.comprobar_solo_del_sistema(datos, ['NADIE'])
    for otro in ('Carpeta/VINCULADO', 'NO_LEIDO'):
        with pytest.raises(services.UserError, match='DIgSILENT'):
            services.recalibrar_datos(ws, otro)
    ws.demanda.clear()
    with pytest.raises(services.UserError, match='libros de demanda'):
        services.recalibrar_datos(ws, proyecto)


def test_la_cadena_recibe_el_proyecto_y_la_maxima_propia(entorno, monkeypatch):
    """004:RF-131 — la cadena se lanza con ``--proyecto`` y un rótulo de su nombre como «zonal», nunca con ``--red`` ni
    con la zonal escrita; la máxima común del sistema se rechaza antes de encolar."""
    monkeypatch.setattr(services, 'asegurar_proyeccion_anual', lambda *a, **k: None)
    feeders = _alimentadores()
    ws, proyecto = _espacio(entorno, feeders)
    comandos: list = []
    services.recalibrar_sistema(ws, _ctx(comandos), proyecto, '2026', zonal='ESCRITA', solo=[feeders[1]],
                                cadena=RecalibrarIn(project=proyecto, periodo='2026', crecimiento=0.07).cadena())
    cmd = comandos[0]
    assert cmd[cmd.index('--proyecto') + 1] == proyecto
    assert cmd[cmd.index('--zonal') + 1] == 'OTRO_CONVERSOR_1' and '--red' not in cmd and 'ESCRITA' not in cmd
    assert cmd[cmd.index('--alimentadores') + 1] == feeders[1]
    assert cmd[cmd.index('--crecimiento') + 1] == '0.07'
    with pytest.raises(services.UserError, match='máxima propia'):
        services.recalibrar_sistema(ws, _ctx([]), proyecto, '2026',
                                    cadena=RecalibrarIn(project=proyecto, periodo='2026', maxima='comun').cadena())
    assert services.etiqueta_de_proyecto('') == 'PROYECTO'


def test_api_recalibrar_un_proyecto_de_digsilent(entorno, monkeypatch):
    """004:RF-130, RF-131 — la ruta GET da el proyecto como disponible y la POST rechaza (400) la máxima común."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import create_app

    app = create_app(entorno / 'web')
    with TestClient(app) as cliente:
        wid = cliente.post('/api/workspaces').json()['id']
        ws = app.state.store.get(wid) if hasattr(app.state, 'store') else None
        if ws is None:
            pytest.skip('la app no expone su almacén de espacios')
        ws.demanda['cabecera'] = {'path': str(entorno / 'c.xlsx')}
        ws.pf_inventory = {'folder': 'C', 'projects': [{'name': 'AJENO', 'path': 'C/AJENO', 'feeders': ['F1', 'F2']}]}
        r = cliente.get(f'/api/workspaces/{wid}/demanda/recalibrar', params={'project': 'C/AJENO'}).json()
        assert r['de_digsilent'] is True and r['del_sistema'] == ['F1', 'F2']
        r = cliente.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                         json={'project': 'C/AJENO', 'periodo': '2026', 'maxima': 'comun'})
        assert r.status_code == 400 and 'máxima propia' in r.json()['detail']


def test_rango_de_tasas_y_cargas_sin_con_proyecto_en_la_cadena(tmp_path):
    """004:RF-129, RF-133 — el rango de tasas llega a la cadena y se valida (422); un libro de cargas nuevas sin «Con
    proyecto» pide ``--solo-cargas`` (las cargas a su caso, sin obras); con «Con proyecto», no."""
    from pydantic import ValidationError

    ws = SimpleNamespace(escaneo={}, plans_dir=tmp_path)
    args = services.opciones_de_la_cadena(ws, 'J', RecalibrarIn(
        project='P', periodo='2026', crecimiento=0.02, crecimiento_hasta=0.07, crecimiento_paso=0.005).cadena())
    assert args == ['--crecimiento', '0.02', '--crecimiento-hasta', '0.07', '--crecimiento-paso', '0.005']
    args = services.opciones_de_la_cadena(ws, 'J', RecalibrarIn(project='P', periodo='2026',
                                                                crecimiento_hasta=0.05).cadena())
    assert args == ['--crecimiento-hasta', '0.05']                       # el paso, el de la consola
    for malo in ({'crecimiento': 0.06, 'crecimiento_hasta': 0.05}, {'crecimiento_paso': 0.01},
                 {'crecimiento_hasta': 0.05, 'crecimiento_paso': 0}, {'crecimiento_hasta': 1.5}):
        with pytest.raises(ValidationError):
            RecalibrarIn(project='P', periodo='2026', **malo)
    solo = services.opciones_de_la_cadena(ws, 'J', RecalibrarIn(project='P', periodo='2026',
                                                                cargas_nuevas='libro.xlsx').cadena())
    assert solo == ['--cargas-nuevas', 'libro.xlsx', '--solo-cargas']
    con = services.opciones_de_la_cadena(ws, 'J', RecalibrarIn(project='P', periodo='2026', con_proyecto=['f1'],
                                                               cargas_nuevas='libro.xlsx').cadena())
    assert '--solo-cargas' not in con and '--cargas-nuevas' in con


def _libro_sed(ruta, filas):
    wb = openpyxl.Workbook()
    hoja = wb.active
    hoja.title = 'A1'
    hoja.append(['SED', 'Kw', 'Kvar'])
    for fila in filas:
        hoja.append(fila)
    wb.save(ruta)
    return ruta


def test_demandas_por_sed_quedan_fijas_sin_tasa(tmp_path):
    """004:RF-135 — el libro de demandas por SED de la recalibración se guarda como el de 3.1 (041:RF-9): cada SED con su
    P y Q, sin tasa; un libro sin filas válidas no reemplaza al anterior y para antes de la cadena."""
    rnd = random.Random(SEMILLA)
    ws = Workspace(id='w', root=tmp_path / 'ws')
    filas = [[f'S{i:04d}', round(rnd.uniform(5, 500), 1), round(rnd.uniform(1, 100), 1)] for i in range(rnd.randint(3, 9))]
    log: list[str] = []
    ctx = SimpleNamespace(log=log.append)
    hechas = services.demandas_por_sed_de_la_cadena(ws, ctx, 'P', str(_libro_sed(tmp_path / 'sed.xlsx', filas)))
    assert [(d['sed'], d['kw'], d['kvar']) for d in hechas] == [tuple(f) for f in filas]
    # Sin la lista de SED del alimentador (proyecto sin fuente ni DGS), todas; el guion toma las suyas.
    assert len(services.sed_medidas_de(ws, 'P', {}, sin_lista_todas=True)) == len(filas)
    assert services.sed_medidas_de(ws, 'P', {}) == []                     # 041:RF-9 sigue igual sin la opción
    assert [d['sed'] for d in services.sed_medidas_de(ws, 'P', [filas[0][0]], sin_lista_todas=True)] == [filas[0][0]]
    assert any('sin tasa' in m for m in log)
    with pytest.raises(services.UserError, match='ninguna fila'):
        services.demandas_por_sed_de_la_cadena(ws, ctx, 'P', str(_libro_sed(tmp_path / 'vacio.xlsx', [['SXX', 'abc', None]])))
    assert len(services.sed_medidas_de(ws, 'P', {}, sin_lista_todas=True)) == len(filas)
    with pytest.raises(services.UserError, match='No existe'):
        services.demandas_por_sed_de_la_cadena(ws, ctx, 'P', str(tmp_path / 'no.xlsx'))


def test_plan_de_cargas_sin_vinculo_no_exige_caso_base(entorno):
    """004:RF-134 — el plan de cargas de un proyecto sin conversión vinculada (origen «proyecto», 018:RF-19) no pide el
    «Caso base» verificado para crear sus casos («Sin», «Con proyecto», «Cargas nuevas»), y lo dice. Antes llevaba
    todos sus alimentadores «sin verificar» y el guion paraba con «verifíquelo (paso 1.1)»."""
    import json
    from pathlib import Path

    feeders = _alimentadores(2)
    ws, proyecto = _espacio(entorno, feeders)
    wb = openpyxl.Workbook()
    hoja = wb.active
    hoja.title = feeders[0]
    hoja.append(['SED', 'Kw', 'Kvar'])
    hoja.append(['S0001', 12.5, 3.0])
    wb.save(entorno / 'demandas.xlsx')
    r = services.cargas_plan(ws, proyecto, feeders, entorno / 'demandas.xlsx', None)
    plan = json.loads(Path(ws.cargas_planes[r['token']]['path']).read_text(encoding='utf-8'))
    assert plan['caso_base_sin_verificar'] == {}
    assert any('Sin conversión vinculada' in a for a in r['avisos'])
