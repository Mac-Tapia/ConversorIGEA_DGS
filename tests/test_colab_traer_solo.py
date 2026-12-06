"""113:RF-88: la web trae sola de Drive los resultados de Colab y la puerta local los examina en el mismo ciclo.

Usuario, 2026-12-05: el entrenamiento de Colab debe cerrar «de forma automática sin que participes». Hasta entonces el
resultado quedaba en Drive y solo llegaba a ``colab/traidos`` si alguien pulsaba «Traer»; el ciclo de aprendizaje (050)
no lo veía. Todo es sintético y en ``tmp_path``: ni la unidad real de Drive (``CSG_DRIVE_COLAB`` apunta a una carpeta
temporal) ni el almacén del asistente del árbol principal. Este módulo no nombra el acelerador de la máquina a
propósito: no entrena nada y no debe esperar su turno (106:RF-6).
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.aplicacion.asistente import vigilancia

REV = 'a' * 40
OTRA_REV = 'b' * 40
REPO = 'dueno/proyecto'


def _ahora():
    return datetime(2026, 12, 5, 6, 0, 0)


def _dataset(raiz: Path) -> Path:
    d = raiz / 'corpus'
    d.mkdir()
    (d / 'entrenamiento.jsonl').write_text(json.dumps({'texto': 'sección de bancos', 'n': 3}) + '\n', encoding='utf-8')
    (d / 'dataset_manifest.json').write_text('{"schema": "x"}', encoding='utf-8')
    return d


def _candidato(drive: Path, paquete: dict, *, revision: str = REV, nombre: str = 'c1') -> Path:
    """Un resultado de Colab en ``drive/candidatos`` con su manifiesto, como lo deja el cuaderno (113:RF-9)."""
    c = drive / 'candidatos' / nombre
    c.mkdir(parents=True)
    (c / 'adaptador.safetensors').write_bytes(b'pesos')
    m = er.manifiesto_candidato(familia=paquete['familia'], revision=revision, paquete=paquete['huella'], semilla=11,
                                entorno={'acelerador': 'A100'}, hiperparametros={'lr': 2e-4},
                                metricas={'perdida': 0.9}, carpeta=c, ahora=_ahora)
    (c / 'candidato.json').write_text(json.dumps(m), encoding='utf-8')
    return c


def _drive_auto(tmp_path, monkeypatch) -> dict:
    """Drive y almacén en ``tmp_path``, la revisión del equipo fijada y las otras familias vinculadas sin datos, para
    que solo cuente lo de Colab. Devuelve el manifiesto del paquete preparado «en este equipo»."""
    from convertersmartgrid.presentacion.web import agente_sombra, services

    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setenv(er.VARIABLE_DRIVE, str(tmp_path / 'drive'))
    monkeypatch.delenv('CSG_AUTOENTRENAMIENTO', raising=False)
    monkeypatch.setattr(services, 'git_web', lambda *a: REV + '\n' if a[:1] == ('rev-parse',) else '')
    monkeypatch.setattr(agente_sombra, 'episodios_de_agentes', lambda: tmp_path / 'sin_episodios')
    monkeypatch.setattr(services, 'cabeceras_de_espacios', lambda: {})
    return er.preparar_paquete(_dataset(tmp_path), familia='asistente_redaccion', revision=REV, repositorio=REPO,
                               destino=tmp_path / 'drive' / 'paquetes', ahora=_ahora)


def _ctx_etapa(logs: list, ordenes: list):
    """El trabajo del ciclo; su orden de la etapa vinculada simula la puerta local de lo traído y deja su informe."""
    def run_process(cmd, **_k):
        ordenes.append(cmd)
        traidos = Path(cmd[cmd.index('--traidos') + 1])
        filas = []
        for c in ac.candidatos_sin_puerta(traidos):
            fila = {'candidato': c.name, 'familia': c.parent.name, 'status': 'BLOQUEADO_POR_DATOS', 'activado': False,
                    'motivos': ['su puerta la lanza el operador']}
            c.with_name(c.name + ac.SUFIJO_PUERTA).write_text(json.dumps(fila), encoding='utf-8')
            filas.append(fila)
        salida = Path(cmd[cmd.index('--salida') + 1])
        salida.parent.mkdir(parents=True, exist_ok=True)
        salida.write_text(json.dumps({'agentes': {'estado': 'sin_episodios'}, 'pronostico': [], 'colab': filas}),
                          encoding='utf-8')
        return 0
    return SimpleNamespace(check_cancel=lambda: None, job=SimpleNamespace(id='j1'), log=logs.append,
                           run_process=run_process)


def test_113_rf88_lo_nuevo_de_drive_se_trae_una_vez_y_entra_en_la_etapa_vinculada(tmp_path, monkeypatch):
    """113:RF-88 — la vigilancia cuenta el resultado nuevo de Drive como dato de las familias vinculadas; el ciclo lo
    trae con las comprobaciones de «traer», sin activarlo, y su puerta local corre en esa misma etapa; el informe y el
    registro del trabajo dicen qué se trajo y su veredicto. Drive queda intacto."""
    from convertersmartgrid.presentacion.web import app

    m = _drive_auto(tmp_path, monkeypatch)
    origen = _candidato(tmp_path / 'drive', m, nombre='bueno')
    en_drive = {p: p.read_bytes() for p in origen.rglob('*') if p.is_file()}
    assert app.contar_vinculados_web()['colab'] == 1, 'lo nuevo de Drive no cuenta como dato de las vinculadas'
    logs, ordenes = [], []
    datos = app.etapa_vinculados(_ctx_etapa(logs, ordenes), lambda: None, tmp_path / 'asistente' / 'aprendizaje')
    traido = tmp_path / 'asistente' / 'colab' / 'traidos' / 'asistente_redaccion' / 'bueno'
    assert (traido / 'candidato.json').is_file(), 'no se trajo de Drive'
    assert len(ordenes) == 1, 'la etapa de la puerta local no corrió en el mismo ciclo'
    assert isinstance(datos, dict)
    fila, = datos['traidos_de_drive']
    assert (fila['candidato'], fila['aceptado'], fila['activado'], fila['veredicto']) == (
        'bueno', True, False, 'BLOQUEADO_POR_DATOS')
    informe = json.loads((tmp_path / 'asistente' / 'aprendizaje' / 'vinculados' / 'j1.json').read_text(encoding='utf-8'))
    assert informe['traidos_de_drive'] == datos['traidos_de_drive']
    assert any('bueno' in x and 'BLOQUEADO_POR_DATOS' in x for x in logs), logs
    assert {p: p.read_bytes() for p in origen.rglob('*') if p.is_file()} == en_drive, 'Drive no se toca'
    assert app.contar_vinculados_web()['colab'] == 0


def test_113_rf88_la_segunda_pasada_no_trae_ni_sobrescribe_nada(tmp_path, monkeypatch):
    """113:RF-88 — lo ya traído (por la web o por el clic «Traer») no se trae otra vez ni se sobrescribe, y la etapa
    sin nada nuevo no corre."""
    from convertersmartgrid.presentacion.web import app, services

    m = _drive_auto(tmp_path, monkeypatch)
    _candidato(tmp_path / 'drive', m, nombre='bueno')
    _candidato(tmp_path / 'drive', m, nombre='a_mano')
    services.colab_traer()                                                  # el clic de siempre trae los dos
    raiz = tmp_path / 'asistente' / 'colab' / 'traidos' / 'asistente_redaccion'
    (raiz / 'a_mano' / 'nota_del_operador.txt').write_text('no se pisa', encoding='utf-8')
    logs, ordenes = [], []
    app.etapa_vinculados(_ctx_etapa(logs, ordenes), lambda: None, tmp_path / 'asistente' / 'aprendizaje')
    assert len(ordenes) == 1
    antes = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in raiz.rglob('*') if p.is_file()}
    assert services.colab_traer_automatico() == []
    assert services.colab_por_traer() == 0 and app.contar_vinculados_web()['colab'] == 0
    assert app.etapa_vinculados(_ctx_etapa(logs, ordenes), lambda: None, tmp_path / 'asistente' / 'aprendizaje') is None
    assert len(ordenes) == 1, 'sin nada nuevo la etapa no corre'
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in raiz.rglob('*') if p.is_file()} == antes


def test_113_rf88_lo_que_no_cuadra_queda_con_su_motivo_y_no_para_a_los_demas(tmp_path, monkeypatch):
    """113:RF-88 — uno de otra revisión, uno a medias (Drive aún lo baja) y uno con su manifiesto roto quedan con su
    motivo; el bueno se trae. Los rechazados no se vuelven a mirar en cada vuelta, sino cuando su carpeta cambia; nada
    se borra en Drive."""
    from convertersmartgrid.presentacion.web import services

    m = _drive_auto(tmp_path, monkeypatch)
    viejo = _candidato(tmp_path / 'drive', m, revision=OTRA_REV, nombre='a_viejo')
    a_medias = _candidato(tmp_path / 'drive', m, nombre='b_a_medias')
    (a_medias / 'adaptador.safetensors').unlink()
    roto = tmp_path / 'drive' / 'candidatos' / 'c_roto'
    roto.mkdir()
    (roto / 'candidato.json').write_text('{a medias', encoding='utf-8')
    _candidato(tmp_path / 'drive', m, nombre='d_bueno')
    assert services.colab_por_traer() == 4
    logs = []
    r = {x['candidato']: x for x in services.colab_traer_automatico(logs.append)}
    assert r['d_bueno']['aceptado'] is True
    assert not r['a_viejo']['aceptado'] and 'revisión' in r['a_viejo']['motivo']
    assert not r['b_a_medias']['aceptado'] and 'huella' in r['b_a_medias']['motivo']
    assert not r['c_roto']['aceptado'] and r['c_roto']['motivo'].startswith('c_roto')
    assert len(logs) == 4 and any('a_viejo' in x and 'revisión' in x for x in logs), logs
    assert services.colab_por_traer() == 0, 'un rechazado sin cambios no se vuelve a mirar'
    assert services.colab_traer_automatico() == []
    (a_medias / 'adaptador.safetensors').write_bytes(b'pesos')            # Drive terminó de bajarlo
    assert services.colab_por_traer() == 1
    r2, = services.colab_traer_automatico()
    assert r2['candidato'] == 'b_a_medias' and r2['aceptado'] is True
    assert viejo.is_dir() and roto.is_dir() and a_medias.is_dir(), 'nada se borra en Drive'
    assert not list((tmp_path / 'drive').rglob('rechazados*')), 'el registro de rechazados no va a Drive'


def test_113_rf88_sin_drive_no_hace_nada(tmp_path, monkeypatch):
    """113:RF-88, 113:RF-16 — sin carpeta de Drive no se cuenta ni se trae nada, y no hay ningún error."""
    from convertersmartgrid.presentacion.web import app, services

    _drive_auto(tmp_path, monkeypatch)
    monkeypatch.delenv(er.VARIABLE_DRIVE, raising=False)
    monkeypatch.setattr(er, 'DRIVE_ESCRITORIO', tmp_path / 'sin_unidad' / 'ConverterSmartGrid' / 'colab')
    assert services.colab_por_traer() == 0 and services.colab_traer_automatico() == []
    assert app.contar_vinculados_web()['colab'] == 0


def test_113_rf88_con_el_autoentrenamiento_parado_no_trae_nada(tmp_path, monkeypatch):
    """113:RF-88, 071:RF-6 — con ``CSG_AUTOENTRENAMIENTO=0`` ni se cuenta ni se trae: la orden de parar vale también
    para lo de Colab."""
    from convertersmartgrid.presentacion.web import app

    m = _drive_auto(tmp_path, monkeypatch)
    _candidato(tmp_path / 'drive', m, nombre='bueno')
    monkeypatch.setenv('CSG_AUTOENTRENAMIENTO', '0')
    assert app.contar_vinculados_web() == {}
    ordenes = []
    assert app.etapa_vinculados(_ctx_etapa([], ordenes), lambda: None, tmp_path / 'asistente' / 'aprendizaje') is None
    assert ordenes == [] and not (tmp_path / 'asistente' / 'colab' / 'traidos').exists()


def test_113_rf88_la_vigilancia_pide_el_ciclo_otra_vez_con_el_siguiente_resultado(tmp_path, monkeypatch):
    """113:RF-88 — tras usarse el primer resultado (la cuenta vuelve a cero), el siguiente de Drive pide otro ciclo.
    Antes el aviso «colab:1» quedaba visto para toda la sesión de la web y el segundo resultado esperaba al reinicio."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setattr(vigilancia, 'toca_suite', lambda *a, **k: False)
    cuentas = iter([1, 1, 0, 1])
    pedidos = []
    v = vigilancia.Vigilante(listar_trabajos=list, reintentar=lambda _t: None, entrenar_gemelo=lambda: None,
                             entrenar_asistente=lambda: None, contar_nuevos=lambda: (0, 0), repo=tmp_path,
                             contar_vinculados=lambda: {'agentes': 0, 'cabecera': 0, 'colab': next(cuentas)},
                             ciclo=lambda motivos: pedidos.append(motivos))
    for _ in range(4):
        v.tic(fecha=None)
    assert len(pedidos) == 2, f'un ciclo por resultado, ni repetido ni olvidado: {pedidos}'
