"""Contrato de limpieza diaria con archivos reales, spec062."""

import json
import os
import threading
import time

import pytest

from convertersmartgrid.presentacion.web.jobs import JobManager
from convertersmartgrid.presentacion.web.retencion import RetencionDiaria
from convertersmartgrid.presentacion.web.workspace import WorkspaceStore

AHORA = 1_800_000_000.0
DIA = 86400


def crear_run(ws, numero, dias=8):
    rid = f'20260101T000000-{numero:012x}'
    run = ws.root / 'runs' / rid
    (run / 'originales').mkdir(parents=True)
    (run / 'originales/entrada.txt').write_text('dato real de contrato', encoding='utf-8')
    (run / 'source_manifest.json').write_text(json.dumps({
        'run_id': rid, 'mode': 'txt', 'created_at': AHORA - dias * DIA,
        'files': [],
    }), encoding='utf-8')
    for p in [*run.rglob('*'), run]:
        os.utime(p, (AHORA - dias * DIA, AHORA - dias * DIA))
    return run


def gestor(tmp_path):
    store = WorkspaceStore(tmp_path / 'web')
    store.root.mkdir(parents=True, exist_ok=True)
    jobs = JobManager(lambda *_: None)
    return store, jobs, RetencionDiaria(store, jobs, ahora=lambda: AHORA)


def test_retira_solo_ejecucion_obsoleta_y_respeta_siete_dias(tmp_path):
    """062:RF-2 062:RF-5 — no borra por nombre ni al cumplir exactamente siete días."""
    store, _, manager = gestor(tmp_path)
    ws = store.create()
    viejo, limite, nuevo = crear_run(ws, 1), crear_run(ws, 2, 7), crear_run(ws, 3, 1)
    desconocido = ws.root / 'runs/no-es-una-ejecucion'
    desconocido.mkdir()
    result = manager.revisar_si_vence()
    assert result['estado'] == 'completada'
    assert not viejo.exists() and limite.exists() and nuevo.exists() and desconocido.exists()
    assert result['eliminados'] == [str(viejo)]


def test_referencias_cruzadas_y_memoria_protegen_ejecuciones(tmp_path):
    """062:RF-4 — protege activo, cargado y referencias guardadas por otro espacio."""
    store, _, manager = gestor(tmp_path)
    ws, otro = store.create(), store.create()
    activo, cargado, referido = (crear_run(ws, n) for n in (1, 2, 3))
    ws.active_run_id = activo.name
    ws.loaded_run_id = cargado.name
    ws.save()
    otro.informes = {'resultado': str(referido / 'salida/informe.json')}
    otro.save()
    manager.revisar_si_vence()
    assert all(p.exists() for p in (activo, cargado, referido))


def test_modelos_informes_y_original_externo_se_conservan(tmp_path):
    """062:RF-5 — la antigüedad no convierte pesos o informes en basura."""
    store, _, manager = gestor(tmp_path)
    ws = store.create()
    for n, nombre in enumerate(('modelo.pt', 'informe.json', 'aceptacion_nativa.json', 'estudio.pdf'), 1):
        run = crear_run(ws, n)
        p = run / nombre
        p.write_bytes(b'contenido que se conserva')
        os.utime(p, (AHORA - 9 * DIA, AHORA - 9 * DIA))
        os.utime(run, (AHORA - 9 * DIA, AHORA - 9 * DIA))
    original = tmp_path / 'original.txt'
    original.write_bytes(b'unico original')
    run = crear_run(ws, 10)
    (run / 'originales/entrada.txt').unlink()
    os.link(original, run / 'originales/entrada.txt')
    os.utime(original, (AHORA - 9 * DIA, AHORA - 9 * DIA))
    os.utime(run / 'originales', (AHORA - 9 * DIA, AHORA - 9 * DIA))
    manager.revisar_si_vence()
    assert original.read_bytes() == b'unico original' and not run.exists()
    assert all((ws.root / 'runs' / f'20260101T000000-{n:012x}').exists() for n in range(1, 5))


def test_rechaza_redireccion_fuera_de_la_raiz(tmp_path):
    """062:RF-5 — una redirección dentro de una ejecución impide borrarla."""
    store, _, manager = gestor(tmp_path)
    ws = store.create()
    run = crear_run(ws, 1)
    externo = tmp_path / 'externo'
    externo.mkdir()
    (externo / 'dato.txt').write_text('no borrar', encoding='utf-8')
    link = run / 'redireccion'
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(externo), str(link))
    else:
        link.symlink_to(externo, target_is_directory=True)
    manager.revisar_si_vence()
    assert run.exists() and (externo / 'dato.txt').exists()


def test_temporales_antiguos_sin_referencias_y_archivos_recientes(tmp_path):
    """062:RF-6 062:RF-4 — temporales referenciados y actividad reciente se protegen."""
    store, _, manager = gestor(tmp_path)
    ws = store.create()
    folder = ws.root / 'tmp'
    folder.mkdir()
    viejo, usado, reciente = [folder / n for n in ('viejo.txt', 'usado.txt', 'reciente.txt')]
    for p in (viejo, usado, reciente):
        p.write_text('temporal', encoding='utf-8')
        os.utime(p, (AHORA - 8 * DIA, AHORA - 8 * DIA))
    os.utime(reciente, (AHORA, AHORA))
    ws.demanda['contrato'] = {'path': str(usado)}
    ws.save()
    run = crear_run(ws, 1)
    os.utime(run / 'originales/entrada.txt', (AHORA, AHORA))
    manager.revisar_si_vence()
    assert not viejo.exists() and usado.exists() and reciente.exists() and run.exists()


def test_periodicidad_persistida_y_reinicio(tmp_path):
    """062:RF-1 062:RF-7 — solo una revisión cada24h, conservada tras reiniciar."""
    store, jobs, manager = gestor(tmp_path)
    ws = store.create()
    manager.revisar_si_vence()
    run = crear_run(ws, 1)
    segundo = RetencionDiaria(store, jobs, ahora=lambda: AHORA + 100)
    assert segundo.revisar_si_vence() is None and run.exists()
    tercero = RetencionDiaria(store, jobs, ahora=lambda: AHORA + DIA + 1)
    tercero.revisar_si_vence()
    assert not run.exists()
    assert tercero.estado()['retencion_dias'] == 7


def test_trabajo_activo_aplaza_y_no_cancela(tmp_path):
    """062:RF-3 — el mantenimiento no cancela ni borra durante un trabajo."""
    store, jobs, manager = gestor(tmp_path)
    ws = store.create()
    run = crear_run(ws, 1)
    listo, soltar = threading.Event(), threading.Event()
    def trabajo(ctx):
        listo.set()
        soltar.wait(5)
    job = jobs.submit(ws.id, 'contrato', 'Contrato', trabajo, lane='conversion')
    assert listo.wait(3)
    try:
        assert manager.revisar_si_vence()['estado'] == 'aplazada'
        assert run.exists() and not job.cancel.is_set()
    finally:
        soltar.set()
        jobs.shutdown()


def test_mantenimiento_bloquea_admision_simultanea():
    """062:RF-3 — no hay ventana entre comprobar trabajos y retirar archivos."""
    jobs = JobManager(lambda *_: None)
    dentro, salir, admitido = threading.Event(), threading.Event(), threading.Event()
    def limpiar():
        dentro.set()
        salir.wait(3)
    t = threading.Thread(target=lambda: jobs.mantenimiento_si_libre(limpiar))
    t.start()
    assert dentro.wait(2)
    def admitir():
        jobs.submit('espacio', 'contrato', 'Contrato', lambda _: None, lane='conversion')
        admitido.set()
    otro = threading.Thread(target=admitir)
    otro.start()
    assert not admitido.wait(0.1)
    salir.set()
    t.join(3)
    otro.join(3)
    jobs.shutdown()
    assert admitido.is_set()


def test_metadatos_corruptos_no_autorizan_borrado(tmp_path):
    """062:RF-7 062:RF-4 — error de lectura de referencias se hace visible y no borra."""
    store, _, manager = gestor(tmp_path)
    ws = store.create()
    run = crear_run(ws, 1)
    (ws.root / 'conversiones.json').write_text('{roto', encoding='utf-8')
    result = manager.revisar_si_vence()
    assert run.exists() and result['estado'] == 'incompleta' and result['errores']


def test_estado_expuesto_por_monitor_y_lifespan(tmp_path):
    """062:RF-1 062:RF-8 — revisión real al arrancar y política visible por HTTP."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import create_app
    app = create_app(tmp_path / 'web', host='127.0.0.1')
    with TestClient(app) as client:
        ws = client.post('/api/workspaces').json()
        wid = ws.get('id') or ws['workspace']['id']
        for _ in range(100):
            state = client.get(f'/api/workspaces/{wid}/asistente/monitor').json()
            if state['retencion']['ultima_revision'] is not None:
                break
            time.sleep(0.02)
        assert state['retencion']['retencion_dias'] == 7
        assert state['retencion']['intervalo_horas'] == 24
        assert state['retencion']['ultima_revision'] is not None


@pytest.mark.parametrize('contenido', ['[]', '{"terminada": NaN}', '{"terminada": true}'])
def test_resumen_corrupto_no_rompe_monitor(tmp_path, contenido):
    """062:RF-7 062:RF-8 — un JSON válido con esquema incorrecto se informa."""
    _, _, manager = gestor(tmp_path)
    manager.path.parent.mkdir()
    manager.path.write_text(contenido, encoding='utf-8')
    assert manager.estado()['error'] and manager.estado()['ultima_revision'] is None


def test_error_guardando_resumen_queda_visible(tmp_path):
    """062:RF-7 — el fallo real de E/S no se convierte en revisión exitosa."""
    _, _, manager = gestor(tmp_path)
    manager.path.parent.write_bytes(b'carpeta ocupada por archivo')
    result = manager.revisar_si_vence()
    assert result['estado'] == 'incompleta'
    assert manager.estado()['ultima_revision']['estado'] == 'incompleta'
    assert manager.estado()['error']


def test_no_escribe_resumen_mediante_redireccion(tmp_path):
    """062:RF-5 062:RF-7 — tampoco los metadatos de limpieza pueden salir de la raíz."""
    _, _, manager = gestor(tmp_path)
    exterior = tmp_path / 'exterior'
    exterior.mkdir()
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(exterior), str(manager.path.parent))
    else:
        manager.path.parent.symlink_to(exterior, target_is_directory=True)
    result = manager.revisar_si_vence()
    assert result['estado'] == 'incompleta'
    assert not list(exterior.iterdir())


def _enlazar_custodia(antigua, activa):
    """La custodia de la ejecución antigua enlaza el original de la activa (034:RF-42)."""
    compartido = activa / 'originales/entrada.txt'
    enlace = antigua / 'originales/compartido.txt'
    os.link(compartido, enlace)
    for q in (enlace, compartido):
        os.utime(q, (AHORA - 8 * DIA, AHORA - 8 * DIA))
    return compartido, enlace


def test_enlace_retenido_por_la_ejecucion_activa_no_es_error_ni_borrado_a_medias(tmp_path):
    """062:RF-9 — un enlace retenido se anota como compartido y la siguiente revisión lo termina.

    En NTFS, retener el nombre de la activa no impide quitar el otro enlace; lo impide que alguien
    retenga el nombre de la ejecución antigua (un lector, el antivirus), que es lo que se simula.
    """
    from convertersmartgrid.adaptadores.fuentes_estables import abrir_fuente_estable

    store, jobs, manager = gestor(tmp_path)
    ws = store.create()
    antigua, activa = crear_run(ws, 1), crear_run(ws, 2)
    compartido, enlace = _enlazar_custodia(antigua, activa)
    ws.active_run_id = activa.name
    ws.save()

    with abrir_fuente_estable(enlace):
        result = manager.revisar_si_vence()

    assert result['estado'] == 'completada', result['errores']
    assert result['errores'] == []
    assert enlace.exists() and (antigua / 'source_manifest.json').exists()
    assert not (antigua / 'originales/entrada.txt').exists()
    anotado = [c for c in result['conservados'] if c['ruta'] == str(antigua)]
    assert anotado and anotado[0]['motivo'] == 'compartido con la ejecución activa'
    assert compartido.read_text(encoding='utf-8') == 'dato real de contrato'

    siguiente = RetencionDiaria(store, jobs, ahora=lambda: AHORA + 2 * DIA).revisar_si_vence()
    assert siguiente['estado'] == 'completada', siguiente['errores']
    assert not antigua.exists() and compartido.exists()


def test_bytes_logicos_y_liberados_en_disco_por_separado(tmp_path):
    """062:RF-10 — un fichero con más enlaces no libera disco hasta su último enlace."""
    store, _, manager = gestor(tmp_path)
    ws = store.create()
    antigua, activa = crear_run(ws, 1), crear_run(ws, 2)
    compartido, enlace = _enlazar_custodia(antigua, activa)
    ws.active_run_id = activa.name
    ws.save()
    propio = (antigua / 'originales/entrada.txt').stat().st_size
    manifiesto = (antigua / 'source_manifest.json').stat().st_size
    tamano_enlace = enlace.stat().st_size

    result = manager.revisar_si_vence()

    assert not antigua.exists() and compartido.exists()
    assert result['bytes_logicos_retirados'] == propio + manifiesto + tamano_enlace
    assert result['bytes_liberados_en_disco'] == propio + manifiesto


def test_con_la_raiz_de_datos_por_tipos_el_resumen_va_en_registros_y_la_limpieza_corre(tmp_path, monkeypatch):
    """062:RF-1 062:RF-2 065:RF-27 — con los espacios en su tipo (``datos/espacios``), el resumen va en
    ``datos/registros/mantenimiento``, fuera de la raíz de los espacios, y la revisión corre.

    Auditoría del 2026-12-06 tras la mudanza: el resumen se comprobaba contra la raíz de los espacios, la revisión se
    paraba antes de recorrerlos («No se puede custodiar el resumen…») y no se retiraba nada; las pruebas usaban una raíz
    dada a mano, donde el resumen sigue dentro de ella."""
    from convertersmartgrid.dominio.runtime_paths import ruta_datos

    monkeypatch.setenv('CSG_DATOS', str(tmp_path / 'datos'))
    store = WorkspaceStore(ruta_datos('espacios'))
    store.root.mkdir(parents=True, exist_ok=True)
    manager = RetencionDiaria(store, JobManager(lambda *_: None), ahora=lambda: AHORA)
    assert manager.path == tmp_path / 'datos' / 'registros' / 'mantenimiento' / 'retencion.json'
    ws = store.create()
    viejo, nuevo = crear_run(ws, 1), crear_run(ws, 2, 1)
    (manager.path.parent).mkdir(parents=True, exist_ok=True)
    assert manager.estado()['error'] is None
    result = manager.revisar_si_vence()
    assert result['estado'] == 'completada', result
    assert not viejo.exists() and nuevo.exists()
    assert manager.path.is_file() and manager.estado()['error'] is None


def _plan(ws, nombre, dias, contenido='{"feeder": "X"}'):
    ruta = ws.plans_dir / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding='utf-8')
    os.utime(ruta, (AHORA - dias * DIA, AHORA - dias * DIA))
    return ruta


def test_planes_de_calibracion_consumidos_se_retiran_y_los_demas_se_quedan(tmp_path):
    """062:RF-11 — los planes de calibración de más de siete días se retiran, salvo los de la última calibración y los
    referidos; los de la escalera, que la web vuelve a leer, se quedan aunque sean viejos (20,9 GB, 2026-12-06)."""
    store, _, manager = gestor(tmp_path)
    ws = store.create()
    viejos = [_plan(ws, 'ajuste_cabecera_aaaaaaaaaaaa_1.json', 10),
              _plan(ws, 'ajuste_cabecera_aaaaaaaaaaaa_2.json', 10),
              _plan(ws, 'ajuste_cabecera_aaaaaaaaaaaa_2_transformadores.json', 10),
              _plan(ws, 'ajuste_cabecera_bbbbbbbbbbbb.json', 9)]
    referido = _plan(ws, 'ajuste_cabecera_dddddddddddd_1.json', 9)
    ultima = [_plan(ws, 'ajuste_cabecera_cccccccccccc_1.json', 8), _plan(ws, 'ajuste_cabecera_cccccccccccc_2.json', 8)]
    reciente = _plan(ws, 'ajuste_cabecera_eeeeeeeeeeee_1.json', 2)
    escalera = _plan(ws, 'escalera_evaluar_ffffffffffff.json', 30)
    ajeno = _plan(ws, 'ajuste_cabecera_sin_token.json', 30)
    ws.plans = [str(referido)]
    ws.save()
    # Con la reciente de hace dos días, la «última» es esa: la de hace ocho ya no se protege por ser la última.
    reciente.unlink()
    result = manager.revisar_si_vence()
    assert result['estado'] == 'completada', result['errores']
    assert not any(p.exists() for p in viejos)
    assert referido.exists() and escalera.exists() and ajeno.exists()
    assert all(p.exists() for p in ultima), 'la última calibración del espacio se conserva aunque tenga más de 7 días'
    assert result['bytes_logicos_retirados'] >= sum(len('{"feeder": "X"}') for _ in viejos)


def _registro_con_candidatos(raiz, tmp_path):
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo

    reg = RegistroModelo(raiz)

    def candidato(nombre, estado, smoke=True):
        pesos = tmp_path / 'pesos' / nombre / 'pesos.pt'
        pesos.parent.mkdir(parents=True, exist_ok=True)
        pesos.write_bytes(nombre.encode() * 1000)
        decision = {'status': estado, 'gates': {'approved': estado == 'PROMOVIDO'}, 'nombre': nombre}
        return reg.registrar_candidato('transformer', model_manifest={'n': nombre}, dataset_manifest={},
                                       metrics={'f1': 0.5}, decision=decision, smoke_reload={'ok': smoke},
                                       artifacts=[pesos])['candidate_id']

    ids = {n: candidato(n, e) for n, e in (('aprobado', 'PROMOVIDO'), ('rechazado', 'RECHAZADO'),
                                           ('provisional', 'RECHAZADO'), ('reciente', 'RECHAZADO'),
                                           ('ultimo', 'RECHAZADO'))}
    reg.promover('transformer', ids['aprobado'])
    reg.anotar_uso_provisional('transformer', ids['provisional'], version='prov-x', decidido_por='usuario',
                               motivo='mejor que el en uso', fecha='2026-12-01', cifras={}, anterior=None)
    for nombre, cid in ids.items():
        dias = 2 if nombre == 'reciente' else 10
        for p in (raiz / 'transformer' / 'candidates' / cid).rglob('*'):
            os.utime(p, (AHORA - dias * DIA, AHORA - dias * DIA))
    return reg, ids


def test_pesos_de_candidatos_rechazados_se_retiran_y_su_ficha_se_queda(tmp_path):
    """062:RF-12, 062:RF-13 — los pesos de un rechazado viejo que nadie usa se retiran; quedan sus métricas, su decisión
    y la huella de lo retirado; el registro lo sigue mostrando y se niega a cargarlo o ponerlo en uso."""
    from convertersmartgrid.aplicacion.model_registry import materializar_artefactos

    store = WorkspaceStore(tmp_path / 'web')
    store.root.mkdir(parents=True, exist_ok=True)
    jobs = JobManager(lambda *_: None)
    raiz = tmp_path / 'registro'
    reg, ids = _registro_con_candidatos(raiz, tmp_path)
    result = RetencionDiaria(store, jobs, ahora=lambda: AHORA, registro_modelos=raiz).revisar_si_vence()
    assert result['estado'] == 'completada', result['errores']
    candidatos = raiz / 'transformer' / 'candidates'
    rechazado = candidatos / ids['rechazado']
    assert not (rechazado / 'artifacts' / 'pesos.pt').exists()
    assert (rechazado / 'metrics.json').exists() and (rechazado / 'decision.json').exists()
    retirados = json.loads((rechazado / 'artefactos_retirados.json').read_text(encoding='utf-8'))
    assert set(retirados['artefactos']) == {'pesos.pt'} and len(retirados['artefactos']['pesos.pt']['sha256']) == 64
    for nombre in ('aprobado', 'provisional', 'reciente', 'ultimo'):
        assert (candidatos / ids[nombre] / 'artifacts' / 'pesos.pt').exists(), nombre
    detalle = reg.detalle('transformer', ids['rechazado'])
    assert detalle['artefactos_retirados'] == ['pesos.pt'] and detalle['metrics'] == {'f1': 0.5}
    with pytest.raises(ValueError, match='retirad'):
        materializar_artefactos(detalle, tmp_path / 'copia')
    with pytest.raises(ValueError, match='retirad'):
        reg.validar_uso_provisional('transformer', ids['rechazado'])
    assert result['bytes_liberados_en_disco'] >= len(b'rechazado') * 1000

