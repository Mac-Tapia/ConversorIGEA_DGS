"""113:RF-152 a RF-154: lo que deja el entrenamiento en Colab se guarda en Google Drive, cada familia en su carpeta, y
al equipo solo llega, solo, lo que su puerta pone en uso (usuario, 2026-12-09: «organizado por carpetas según el módulo
o modelo que le corresponde y guardado en Drive; nada debe estar en el local o disco D»; «vinculado con el local con sus
modelos o módulos, para traer solo lo que se requiere del entrenamiento; todo automático»)."""
from __future__ import annotations

from pathlib import Path

from convertersmartgrid.dominio import runtime_paths as rp


def _entorno(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {'CSG_DATOS': str(tmp_path / 'datos'), **extra}


def _con_drive(tmp_path: Path, monkeypatch) -> Path:
    drive = tmp_path / 'Mi unidad' / 'ConverterSmartGrid'
    drive.parent.mkdir(parents=True)
    monkeypatch.setattr(rp, 'DRIVE_PROYECTO', drive)
    return drive


def test_113_rf152_lo_traido_de_colab_queda_en_drive_por_familia(tmp_path, monkeypatch):
    drive = _con_drive(tmp_path, monkeypatch)
    env = _entorno(tmp_path)
    assert rp.raiz_resultados_entrenamiento(environ=env) == drive / 'modelos'
    assert (rp.ruta_datos('modelos', 'colab', 'traidos', 'pinn_gemelo', environ=env)
            == drive / 'modelos' / 'colab' / 'traidos' / 'pinn_gemelo')


def test_113_rf152_el_almacen_y_la_web_traen_a_drive(tmp_path, monkeypatch):
    """Por donde lo pide el conversor: ``almacen.ruta('colab', 'traidos')`` (``services.traidos_de_colab``)."""
    drive = _con_drive(tmp_path, monkeypatch)
    for v in ('CSG_ASISTENTE_DATA', rp.VARIABLE_SUITE, 'CSG_WEB_DATA'):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv('CSG_DATOS', str(tmp_path / 'datos'))
    assert rp.ruta_componente('_asistente', 'colab', 'traidos', 'masac_obras') == (
        drive / 'modelos' / 'colab' / 'traidos' / 'masac_obras')
    assert rp.ruta_componente('_asistente', 'colab', 'sal_seudonimos.bin').is_relative_to(tmp_path / 'datos')


def test_113_rf153_en_el_equipo_solo_queda_lo_que_se_usa(tmp_path, monkeypatch):
    """El registro con el modelo en uso (sus punteros y su cerrojo) y los datasets, con los conjuntos sellados, nunca
    van a Drive."""
    _con_drive(tmp_path, monkeypatch)
    env = _entorno(tmp_path)
    local = tmp_path / 'datos'
    assert rp.ruta_datos('modelos', 'model_registry', 'pinn', environ=env) == local / 'modelos' / 'model_registry' / 'pinn'
    assert rp.ruta_datos('modelos', 'gemelo', environ=env) == local / 'modelos' / 'gemelo'
    assert rp.ruta_datos('datasets', 'asistente', environ=env) == local / 'datasets' / 'asistente'
    # La sal de los seudónimos nunca sale (otra nueva en Drive cambiaría todos), ni los paquetes con sus rutas locales.
    assert rp.ruta_datos('modelos', 'colab', 'sal_seudonimos.bin', environ=env) == local / 'modelos' / 'colab' / 'sal_seudonimos.bin'
    assert rp.ruta_datos('modelos', 'colab', 'preparados.json', environ=env) == local / 'modelos' / 'colab' / 'preparados.json'


def test_113_rf152_la_variable_manda_y_sin_drive_todo_sigue_en_el_equipo(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, 'DRIVE_PROYECTO', tmp_path / 'no_hay' / 'Mi unidad' / 'ConverterSmartGrid')
    env = _entorno(tmp_path)
    assert rp.raiz_resultados_entrenamiento(environ=env) is None
    assert rp.ruta_datos('modelos', 'colab', 'traidos', environ=env) == tmp_path / 'datos' / 'modelos' / 'colab' / 'traidos'
    otra = tmp_path / 'otra'
    assert (rp.ruta_datos('modelos', 'colab', 'traidos', environ=_entorno(tmp_path, CSG_RESULTADOS_ENTRENAMIENTO=str(otra)))
            == otra / 'colab' / 'traidos')


def test_113_rf152_durante_la_suite_nunca_escribe_en_drive(tmp_path, monkeypatch):
    _con_drive(tmp_path, monkeypatch)
    env = _entorno(tmp_path, **{rp.VARIABLE_SUITE: str(tmp_path / 'sesion')})
    assert rp.raiz_resultados_entrenamiento(environ=env) is None
    assert rp.ruta_datos('modelos', 'colab', 'traidos', environ=env) == tmp_path / 'datos' / 'modelos' / 'colab' / 'traidos'


def _traidos_locales(tmp_path: Path) -> Path:
    local = tmp_path / 'datos' / 'modelos' / 'colab'
    (local / 'traidos' / 'pinn_gemelo' / 'cand_1').mkdir(parents=True)
    (local / 'traidos' / 'pinn_gemelo' / 'cand_1' / 'pesos.pt').write_bytes(b'pesos' * 100)
    (local / 'traidos' / 'masac_obras').mkdir(parents=True)
    (local / 'traidos' / 'masac_obras' / 'informe.json').write_text('{"n": 1}', encoding='utf-8')
    (local / 'sal_seudonimos.bin').write_bytes(b'sal')
    (local / 'preparados.json').write_text('{}', encoding='utf-8')
    return local


def test_113_rf176_lo_que_estaba_en_el_disco_pasa_a_drive_con_su_huella(tmp_path, monkeypatch):
    """Cada fichero de ``colab/traidos`` llega a Drive con la misma ruta y huella y sale del equipo; uno que ya estaba
    igual en Drive no se copia otra vez; la sal y los preparados se quedan."""
    drive = _con_drive(tmp_path, monkeypatch)
    local = _traidos_locales(tmp_path)
    ya = drive / 'modelos' / 'colab' / 'traidos' / 'masac_obras' / 'informe.json'
    ya.parent.mkdir(parents=True)
    ya.write_text('{"n": 1}', encoding='utf-8')
    r = rp.llevar_resultados_a_drive(environ=_entorno(tmp_path))
    assert (r['movidos'], r['ya_estaban'], r['errores']) == (1, 1, [])
    assert (drive / 'modelos' / 'colab' / 'traidos' / 'pinn_gemelo' / 'cand_1' / 'pesos.pt').read_bytes() == b'pesos' * 100
    assert not (local / 'traidos').exists() or not any((local / 'traidos').rglob('*'))
    assert (local / 'sal_seudonimos.bin').read_bytes() == b'sal' and (local / 'preparados.json').is_file()


def test_113_rf176_un_destino_distinto_se_reemplaza_y_sin_drive_nada_se_mueve(tmp_path, monkeypatch):
    drive = _con_drive(tmp_path, monkeypatch)
    local = _traidos_locales(tmp_path)
    distinto = drive / 'modelos' / 'colab' / 'traidos' / 'masac_obras' / 'informe.json'
    distinto.parent.mkdir(parents=True)
    distinto.write_text('{"n": 2, "viejo": true}', encoding='utf-8')
    # Durante la suite no se toca Drive ni el equipo.
    suite = rp.llevar_resultados_a_drive(environ=_entorno(tmp_path, **{rp.VARIABLE_SUITE: str(tmp_path / 's')}))
    assert suite['movidos'] == 0 and 'omitido' in suite
    assert (local / 'traidos' / 'masac_obras' / 'informe.json').is_file()
    r = rp.llevar_resultados_a_drive(environ=_entorno(tmp_path))
    assert r['movidos'] == 2 and distinto.read_text(encoding='utf-8') == '{"n": 1}'
    assert not list(distinto.parent.glob('*.parcial'))


def test_113_rf154_colab_y_sus_resultados_cuelgan_del_mismo_proyecto_de_drive():
    from convertersmartgrid.aplicacion import entrenamiento_remoto as er

    assert er.DRIVE_ESCRITORIO == rp.DRIVE_PROYECTO / 'colab'
