"""Spec 027, T13: trabajos del motor en un proceso aparte, con límite de memoria."""
from __future__ import annotations

import time
import os
import threading
from pathlib import Path

import pytest

from convertersmartgrid.presentacion.web import jobs


def ocupado(segundos, *, progreso, log, cancelado):
    """CPU pura durante ``segundos`` (como leer un libro de cabecera), con su Registro."""
    log('empieza')
    fin = time.monotonic() + segundos
    n = 0
    while time.monotonic() < fin and not cancelado():
        n += sum(i * i for i in range(20000))
    progreso(1, 1, 'hecho')
    return {'cancelado': cancelado(), 'n': n > 0}


def glotona(mb, *, progreso, log, cancelado):
    bloques = []
    for _ in range(mb // 50 + 4):
        bloques.append(bytearray(50 * 2**20))
        time.sleep(0.1)
    return len(bloques)


def falla(*, progreso, log, cancelado):
    raise ValueError('libro roto')


def muere_sin_finalizar(*, progreso, log, cancelado):
    os._exit(23)


def test_muerte_real_del_trabajador_libera_carril_y_conserva_error(tmp_path):
    """086:RF-9 / 027:RF-25 — la muerte sin finally del hijo falla solo su trabajo y deja atender el siguiente."""
    manager = jobs.JobManager(lambda *a: None, diario=tmp_path / '_trabajos')
    listo = threading.Event()
    fallido = manager.submit('propio', 'muere', 'Trabajador propio', lambda ctx: ctx.en_proceso(muere_sin_finalizar), lane='conversion')
    siguiente = manager.submit('propio', 'sigue', 'Siguiente propio', lambda ctx: listo.set() or {'ok': True}, lane='conversion')
    try:
        assert listo.wait(15)
        limite = time.monotonic() + 5
        while siguiente.status not in jobs.FINISHED and time.monotonic() < limite:
            time.sleep(.01)
        assert fallido.status == 'failed' and 'sin resultado (código 23)' in fallido.error
        assert siguiente.status == 'done' and siguiente.result == {'ok': True}
        assert manager.en_curso() == 0
    finally:
        manager.shutdown(5)


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    with TestClient(create_app(tmp_path / 'web')) as c:
        yield c


def _contexto(app):
    eventos = []
    job = jobs.Job(kind='prueba', title='prueba', workspace_id='w', lane='conversion', fn=lambda c: None)
    return jobs.JobContext(job, lambda w, k, d: eventos.append((k, d))), eventos


def test_la_api_responde_mientras_el_motor_trabaja(cliente):
    """027:RF-25 / 027:RF-26 — con un trabajo de CPU en su proceso, ``/api/health`` responde en
    menos de 1 s; el Registro y el avance llegan del proceso."""
    import threading

    ctx, eventos = _contexto(cliente.app)
    resultado = {}
    hilo = threading.Thread(target=lambda: resultado.update(r=ctx.en_proceso(ocupado, 6.0)))
    hilo.start()
    time.sleep(2.5)
    peores = []
    for _ in range(5):
        t0 = time.monotonic()
        assert cliente.get('/api/health').status_code == 200
        peores.append(time.monotonic() - t0)
        time.sleep(0.3)
    hilo.join(30)
    assert max(peores) < 1.0, peores
    assert resultado['r'] == {'cancelado': False, 'n': True}
    assert any(k == 'log' and d['text'] == 'empieza' for k, d in eventos)
    assert any(k == 'job' for k, _d in eventos)


def test_cancelar_y_errores_del_proceso():
    """027:RF-25 — la cancelación del trabajo llega al proceso y su error vuelve al padre."""
    import threading

    ctx, _ev = _contexto(None)
    threading.Timer(1.5, ctx.cancel.set).start()
    t0 = time.monotonic()
    assert ctx.en_proceso(ocupado, 60.0)['cancelado'] is True
    assert time.monotonic() - t0 < 20
    ctx2, _ev = _contexto(None)
    with pytest.raises(ValueError, match='libro roto'):
        ctx2.en_proceso(falla)


def test_limite_de_memoria_detiene_el_trabajo():
    """027:RF-27 — un trabajo que pasa su límite se detiene con su motivo, sin tumbar al padre."""
    ctx, _ev = _contexto(None)
    with pytest.raises(jobs.MemoriaExcedida, match='se detuvo y la web sigue'):
        ctx.en_proceso(glotona, 1200, limite_mb=400)


class ErrorConCandado(Exception):
    """Una excepción que no se puede enviar entre procesos: lleva un candado, como una que guarda su lector abierto."""

    def __init__(self, texto):
        super().__init__(texto)
        self.candado = threading.Lock()


def devuelve_un_candado(*, progreso, log, cancelado):
    return {'filas': 3, 'candado': threading.Lock()}


def falla_con_candado(*, progreso, log, cancelado):
    raise ErrorConCandado('libro sin la hoja de la cabecera')


def devuelve_mucho(mb, *, progreso, log, cancelado):
    return b'x' * (mb * 2**20)


def test_027_rf79_rf80_rf81_lo_que_el_hijo_no_puede_enviar_llega_con_su_mensaje():
    """027:RF-79, 027:RF-80, 027:RF-81, 031:RF-43 — 05-12, un sistema real: la proyección anual antes de «Con proyecto»
    terminaba en su proceso, pero su resultado no llegaba al trabajo («terminó sin resultado»). Un resultado que no se
    envía falla diciendo qué función y por qué; una excepción que no se envía llega con su tipo y su mensaje; un
    resultado grande vuelve por un fichero temporal que se borra."""
    import glob
    import tempfile

    ctx, _ev = _contexto(None)
    with pytest.raises(RuntimeError) as malo:
        ctx.en_proceso(devuelve_un_candado)
    assert 'devuelve_un_candado' in str(malo.value) and 'no se puede enviar' in str(malo.value), malo.value
    assert 'lock' in str(malo.value) and isinstance(malo.value, jobs.ResultadoNoEnviado)
    with pytest.raises(RuntimeError) as error:
        ctx.en_proceso(falla_con_candado)
    assert 'ErrorConCandado: libro sin la hoja de la cabecera' in str(error.value), error.value
    patron = str(Path(tempfile.gettempdir()) / 'csg-resultado-*.pickle')
    antes = set(glob.glob(patron))
    grande = ctx.en_proceso(devuelve_mucho, jobs.RESULTADO_EN_COLA_MAX // 2**20 + 2)
    assert len(grande) == (jobs.RESULTADO_EN_COLA_MAX // 2**20 + 2) * 2**20 and set(b'x') == set(grande[:10])
    assert set(glob.glob(patron)) == antes, 'el fichero del resultado se borra al leerlo'
