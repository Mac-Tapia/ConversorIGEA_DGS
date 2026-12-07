"""047:RF-19: una publicación fallida no instala ni anuncia un modelo completo."""
import json
import pytest


def test_checkpoint_incompleto_no_se_publica(tmp_path):
    """047:RF-19: ni un checkpoint parcial ni archivos sin hash acreditan un alumno."""
    from convertersmartgrid.aplicacion.asistente.llm_runtime import verificar_checkpoint
    (tmp_path/'estado.json').write_text(json.dumps({'training_completed':False}),encoding='utf-8')
    with pytest.raises(ValueError,match='complet'):
        verificar_checkpoint(tmp_path)


def test_checkpoint_que_cambio_se_rechaza(tmp_path):
    """047:RF-19: la recarga exige los mismos pesos que fueron entrenados."""
    from convertersmartgrid.aplicacion.asistente.llm_runtime import verificar_checkpoint
    from convertersmartgrid.aplicacion.asistente.llm_destilacion import custodiar
    f=tmp_path/'adaptador';f.mkdir()
    p=f/'adapter_model.safetensors';p.write_bytes(b'contrato, no pesos de aceptacion')
    sha=custodiar(p,localizador='contrato')['sha256']
    (tmp_path/'estado.json').write_text(json.dumps({'training_completed':True,
        'artefactos':{'adaptador/adapter_model.safetensors':sha}}),encoding='utf-8')
    p.write_bytes(b'cambiado')
    with pytest.raises(ValueError,match='alterado'):
        verificar_checkpoint(tmp_path)


def test_huella_de_licencia_con_autocrlf(tmp_path):
    """047:RF-20 — la huella fijada es la del commit: los saltos de línea de Windows en disco no la cambian."""
    import hashlib
    import subprocess

    from convertersmartgrid.aplicacion.asistente.llm_runtime import sha256_en_commit

    def g(*a):
        subprocess.run(['git', '-C', str(tmp_path), *a], check=True, capture_output=True)

    g('init')
    g('config', 'core.autocrlf', 'false')
    g('config', 'user.email', 'prueba@ejemplo.invalid')
    g('config', 'user.name', 'prueba')
    (tmp_path / 'LICENSE').write_bytes(b'MIT\nlinea\n')
    g('add', 'LICENSE')
    g('commit', '-m', 'x')
    (tmp_path / 'LICENSE').write_bytes(b'MIT\r\nlinea\r\n')
    assert sha256_en_commit(tmp_path, 'LICENSE') == hashlib.sha256(b'MIT\nlinea\n').hexdigest()


# ------------------------------------------- 072:RF-87, RF-88: el modelo de redacción aprobado y publicado redacta
class _OllamaFalso:
    """Un Ollama de esta máquina sin red: responde a ``/api/tags`` con lo instalado y a ``/api/chat`` con un texto."""

    def __init__(self, instalados):
        self.instalados, self.pedidos = dict(instalados), []

    def __call__(self, peticion, _tiempo):
        import contextlib
        import io

        cuerpo = json.loads(peticion.data.decode('utf-8')) if peticion.data else None
        self.pedidos.append((peticion.full_url.rsplit('/api/', 1)[-1], cuerpo))
        if peticion.full_url.endswith('/api/tags'):
            r = {'models': [{'name': n, 'digest': d} for n, d in self.instalados.items()]}
        else:
            r = {'message': {'content': f"redactado por {cuerpo['model']}"}}
        return contextlib.closing(io.BytesIO(json.dumps(r).encode('utf-8')))


def _evaluacion_y_runtime(tmp_path, *, aprobado=True, modelo='csg-alumno:pide-1', digest='sha256:aaa'):
    tmp_path.mkdir(parents=True, exist_ok=True)
    evaluacion = tmp_path / 'evaluacion_redaccion.json'
    evaluacion.write_text(json.dumps({'status': 'APROBADO' if aprobado else 'RECHAZADO', 'aprobado': aprobado,
                                      'uso': 'redaccion_pide', 'redactado_por': 'ollama', 'dataset_hash': 'd' * 64,
                                      'ollama': {'modelo': modelo, 'digest': digest}}), encoding='utf-8')
    runtime = tmp_path / 'runtime.json'
    runtime.write_text(json.dumps({'publicado': True, 'activado': False, 'modelo': modelo, 'modelo_digest': digest,
                                   'sha256_gguf': 'e' * 64}), encoding='utf-8')
    return evaluacion, runtime


def test_072_rf87_redacta_el_alumno_aprobado_y_publicado(tmp_path, monkeypatch):
    """072:RF-87 — auditoría del 06-12: el modelo de redacción que aprueba ``asistente_qlora.py evaluar`` y publica
    ``llm_runtime.publicar`` no lo usaba nadie. Su puntero queda en el almacén del asistente solo con la evaluación
    aprobada del mismo modelo y la misma huella que la publicación, y la redacción pide ese modelo a Ollama."""
    from convertersmartgrid.aplicacion.asistente import llm_runtime as m

    assert hasattr(m, 'activar_redaccion') and hasattr(m, 'redactar'), 'falta el puntero de la redacción (072:RF-87)'
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'almacen'))
    evaluacion, runtime = _evaluacion_y_runtime(tmp_path)
    puntero = m.activar_redaccion(evaluacion, runtime)
    assert puntero['modelo'] == 'csg-alumno:pide-1' and (tmp_path / 'almacen' / 'redaccion_en_uso.json').is_file()
    ollama = _OllamaFalso({'csg-alumno:pide-1': 'sha256:aaa', 'qwen3:8b': 'sha256:q'})
    texto, uso = m.redactar('Redacta un párrafo de un informe PIDE, claro y formal.', abrir=ollama)
    assert texto == 'redactado por csg-alumno:pide-1' and uso['origen'] == 'aprobado' and uso['aviso'] is None
    chat = [c for r, c in ollama.pedidos if r == 'chat'][0]
    assert chat['model'] == 'csg-alumno:pide-1' and chat['options']['repeat_penalty'] == 1.15, 'con su decodificación'
    rechazada, runtime2 = _evaluacion_y_runtime(tmp_path / 'r', aprobado=False)
    with pytest.raises(ValueError, match='no aprobó'):
        m.activar_redaccion(rechazada, runtime2)
    otra, runtime3 = _evaluacion_y_runtime(tmp_path / 'o', digest='sha256:bbb')
    runtime3.write_text(json.dumps({'publicado': True, 'modelo': 'csg-alumno:pide-1', 'modelo_digest': 'sha256:ccc'}),
                        encoding='utf-8')
    with pytest.raises(ValueError, match='huella'):
        m.activar_redaccion(otra, runtime3)


def test_072_rf88_sin_alumno_aprobado_redacta_el_de_hoy_y_lo_dice(tmp_path, monkeypatch):
    """072:RF-88 — sin puntero, o con un puntero cuyo modelo ya no está en Ollama con esa huella, redacta el modelo del
    asistente de ``ollama.json`` y lo dice; nunca uno distinto del aprobado con su nombre."""
    from convertersmartgrid.aplicacion.asistente import llm_runtime as m

    assert hasattr(m, 'redactar'), 'falta la redacción con el modelo aprobado (072:RF-88)'
    almacen = tmp_path / 'almacen'
    almacen.mkdir()
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(almacen))
    (almacen / 'ollama.json').write_text(json.dumps({'modelo': 'qwen3:8b'}), encoding='utf-8')
    ollama = _OllamaFalso({'qwen3:8b': 'sha256:q'})
    texto, uso = m.redactar('Redacta un párrafo de un informe PIDE, claro y formal.', abrir=ollama)
    assert texto == 'redactado por qwen3:8b' and uso['origen'] == 'configurado' and 'qwen3:8b' in uso['aviso']
    evaluacion, runtime = _evaluacion_y_runtime(tmp_path)
    m.activar_redaccion(evaluacion, runtime)
    cambiado = _OllamaFalso({'csg-alumno:pide-1': 'sha256:otro', 'qwen3:8b': 'sha256:q'})
    texto, uso = m.redactar('Redacta un párrafo de un informe PIDE, claro y formal.', abrir=cambiado)
    assert texto == 'redactado por qwen3:8b' and uso['origen'] == 'configurado'
    assert 'csg-alumno:pide-1' in uso['aviso'] and 'huella' in uso['aviso'], uso
