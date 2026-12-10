"""Specs 043 (RF-18 a RF-26) y 070 (RF-95, RF-96): la traza de cada orden del asistente y lo que se mide con ella.

Todo con la web falsa de la prueba y carpetas temporales: ninguna escribe en ``~/.convertersmartgrid`` ni en
``output/web/_asistente`` (el almacén del asistente lo fija cada prueba en su ``tmp_path``).
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.aplicacion.asistente import trazas as modulo_trazas
from convertersmartgrid.aplicacion.asistente.ejecutor import ClienteWeb, Paso, PasoFallido, ejecutar, pasos
from convertersmartgrid.aplicacion.asistente.trazas import RegistroTrazas, sanear
from convertersmartgrid.aplicacion.evaluacion_harness.trazas import (episodio_de_traza, medir_trazas,
                                                                     publicar_episodios)


@pytest.fixture(autouse=True)
def almacen_propio(tmp_path, monkeypatch):
    """Nada del almacén compartido del asistente: el de la prueba (la puerta del 05-12 vio F intermitentes así)."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / '_asistente'))


class _R:
    def __init__(self, codigo, datos):
        self.status_code, self._datos, self.content, self.text = codigo, datos, b'x', str(datos)

    def json(self):
        return self._datos


class Web:
    """La API: un POST encola un trabajo que termina con ``resultado``; ``fallar`` responde 409 con ese detalle."""

    def __init__(self, resultado=None, *, fallar: str | None = None, estado: str = 'done', al_pedir=None):
        self.resultado = resultado if resultado is not None else {'fichero': 'F1.dgs'}
        self.fallar, self.estado, self.al_pedir, self.llamadas = fallar, estado, al_pedir, []

    def request(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw))
        if self.al_pedir:
            self.al_pedir(metodo, url)
        if '/api/jobs/' in url:
            return _R(200, {'id': 'job1', 'status': self.estado, 'result': self.resultado,
                            'error': 'reventó' if self.estado == 'failed' else None})
        if self.fallar:
            return _R(409, {'detail': self.fallar})
        return _R(202, {'id': 'job1', 'status': 'queued'})


def _cliente(web, registro, **kw):
    return ClienteWeb(web, 'http://x', 'espacio-a', intervalo_s=0, trazas=registro, **kw)


ORDEN = {'texto': 'convierte F1 con D:/datos/distribuidora/RED.txt', 'tarea': 'convertir', 'confianza': 0.93,
         'interpretado_por': 'transformer', 'modo': 'trabajo', 'plan_id': 'abc123def456'}


def _unica(registro):
    lista = registro.leer()
    assert len(lista) == 1, lista
    return lista[0]


def test_traza_de_una_orden_completa(tmp_path):
    """043:RF-18 / 043:RF-19 / 043:RF-21 — la orden, la intención con su confianza, el plan, cada herramienta con su
    duración y su resultado, el trabajo lanzado, la respuesta y el entregable comprobado en disco."""
    salida = tmp_path / 'salida'
    salida.mkdir()
    (salida / 'F1.dgs').write_bytes(b'DGS de prueba')
    registro = RegistroTrazas(tmp_path / 'trazas')
    datos = {'alimentadores': ['F1']}
    r = ejecutar(pasos('convertir', datos), _cliente(Web(), registro), orden=ORDEN, datos=datos, salidas=[salida])
    assert r['completo']
    t = _unica(registro)
    assert t['schema'] == modulo_trazas.ESQUEMA and len(t['id_llamada']) == 32 and t['padre'] is None
    assert t['estado'] == 'completada' and t['duracion_s'] >= 0 and t['fin']
    assert t['intencion'] == {'tarea': 'convertir', 'confianza': 0.93, 'interpretado_por': 'transformer',
                              'modo': 'trabajo'}
    assert t['orden']['plan_id'] == 'abc123def456'
    assert t['plan']['pasos'] == ['convertir'] and t['plan']['datos'] == datos
    [h] = t['herramientas']
    assert h['herramienta'] == 'convertir' and h['metodo'] == 'POST' and h['ruta'] == '/convert'
    assert h['argumentos'] == {'feeders': ['F1'], 'all': False} and h['estado'] == 'ok'
    assert h['duracion_s'] >= 0 and h['trabajo'] == {'id': 'job1', 'estado': 'done', 'error': None}
    assert t['trabajos'] == [{'paso': 'convertir', 'id': 'job1', 'estado': 'done', 'error': None}]
    assert t['respuesta']['completo'] is True and t['respuesta']['entregables'] == ['F1.dgs']
    import hashlib
    assert t['artefactos'] == [{'nombre': 'F1.dgs', 'comprobado': True, 'bytes': 13,
                                'sha256': hashlib.sha256(b'DGS de prueba').hexdigest()}]


def test_entregable_que_no_esta_se_dice(tmp_path):
    """043:RF-21 — un entregable que el trabajo nombra y no está en disco queda sin comprobar, con su motivo."""
    registro = RegistroTrazas(tmp_path / 'trazas')
    ejecutar(pasos('convertir', {'alimentadores': ['F1']}), _cliente(Web(), registro), orden=ORDEN,
             salidas=[tmp_path / 'vacia'])
    assert _unica(registro)['artefactos'] == [{'nombre': 'F1.dgs', 'comprobado': False, 'motivo': 'no está en disco'}]


def test_sin_credenciales_rutas_ni_datos_personales(tmp_path):
    """043:RF-20 — ni credenciales, ni rutas de los datos de la distribuidora, ni el contenido de lo que se sube, ni
    los datos personales del formulario; el resto de la orden sí queda."""
    libro = tmp_path / 'datos' / 'cargas_secretas.xlsx'
    libro.parent.mkdir()
    libro.write_bytes(b'CONTENIDO-PRIVADO')
    registro = RegistroTrazas(tmp_path / 'trazas')
    paso = Paso('subir el libro', 'POST', '/lote/plan',
                {'project': 'P1', 'api_key': 'secreto123', 'formulario': {'solicitante': 'Juana Pérez', 'dni': '44Z55',
                                                                           'potencia_kw': 120},
                 'nota': f'leído de {libro} y avisar a ana@empresa.pe'},
                archivos=lambda _r: {'create_file': (libro.name, libro.read_bytes(), 'application/x')}, espera=False)
    datos = {'ruta': str(libro), 'token': 'tk-999', 'alimentadores': ['F1']}
    ejecutar([paso], _cliente(Web(), registro), orden={**ORDEN, 'texto': f'carga {libro} para ana@empresa.pe'},
             datos=datos)
    texto = json.dumps(registro.leer(), ensure_ascii=False)
    for prohibido in ('secreto123', 'tk-999', 'Juana', '44Z55', 'ana@empresa.pe', 'cargas_secretas', 'AppData',
                      'CONTENIDO-PRIVADO', tmp_path.name):
        assert prohibido not in texto, prohibido
    t = _unica(registro)
    assert t['plan']['datos']['alimentadores'] == ['F1'] and t['plan']['datos']['ruta'] == '<ruta>'
    [h] = t['herramientas']
    assert h['argumentos']['formulario']['potencia_kw'] == 120 and h['argumentos']['project'] == 'P1'
    assert h['archivos'] == 1
    assert sanear({'cabecera': {'medidor': 'M1'}}) == {'cabecera': {'medidor': 'M1'}}, 'la cabecera es un dato eléctrico'


def test_orden_fallida_y_cancelada_tambien_dejan_traza(tmp_path):
    """043:RF-19 / 043:RF-22 — con el paso fallido, con el trabajo fallido y con la orden cancelada, la traza se escribe igual,
    con su estado, su error y la firma del error."""
    registro = RegistroTrazas(tmp_path / 'trazas')
    with pytest.raises(PasoFallido, match='ocupado'):
        ejecutar(pasos('convertir', {'alimentadores': ['F1']}), _cliente(Web(fallar='DIgSILENT ocupado 4002'), registro),
                 orden=ORDEN)
    with pytest.raises(PasoFallido, match='failed'):
        ejecutar(pasos('convertir', {'alimentadores': ['F2']}), _cliente(Web(estado='failed'), registro), orden=ORDEN)
    r = ejecutar(pasos('convertir', {'alimentadores': ['F3']}), _cliente(Web(), registro, cancelado=lambda: True),
                 orden=ORDEN)
    assert r.get('cancelado')
    error, trabajo, cancelada = registro.leer()
    assert error['estado'] == 'error' and 'DIgSILENT ocupado 4002' in error['error']
    assert error['firma_error'] == 'PasoFallido: POST /convert: DIgSILENT ocupado #'
    assert error['herramientas'][0]['estado'] == 'error'
    assert trabajo['estado'] == 'error' and trabajo['trabajos'][0]['estado'] == 'failed'
    assert cancelada['estado'] == 'cancelada' and cancelada['respuesta']['cancelado'] is True


def test_escritura_atomica_y_en_curso(tmp_path, monkeypatch):
    """043:RF-23 — la traza se publica de forma atómica al empezar («en_curso», visible mientras corre el paso) y al
    terminar, y otra tras cada paso; si publicar falla, la orden sigue y la traza anterior queda entera."""
    registro = RegistroTrazas(tmp_path / 'trazas')
    vistas = []
    web = Web(al_pedir=lambda m, u: vistas.extend(t['estado'] for t in registro.leer()))
    ejecutar(pasos('convertir', {'alimentadores': ['F1']}), _cliente(web, registro), orden=ORDEN)
    assert vistas and set(vistas) == {'en_curso'}
    assert _unica(registro)['estado'] == 'completada'
    usadas = []
    real = modulo_trazas.publicar_duradero
    monkeypatch.setattr(modulo_trazas, 'publicar_duradero', lambda ruta, texto: usadas.append(ruta) or real(ruta, texto))
    ejecutar(pasos('convertir', {'alimentadores': ['F2']}), _cliente(Web(), registro), orden=ORDEN)
    assert len(usadas) == 3, 'una publicación al empezar, otra por cada paso y otra al terminar'

    def revienta(ruta, texto):
        raise OSError('disco lleno')

    monkeypatch.setattr(modulo_trazas, 'publicar_duradero', revienta)
    assert ejecutar(pasos('convertir', {'alimentadores': ['F3']}), _cliente(Web(), registro), orden=ORDEN)['completo']
    assert [t['estado'] for t in registro.leer()] == ['completada', 'completada']


def test_las_etapas_del_proyecto_tienen_por_padre_la_del_proyecto(tmp_path):
    """043:RF-19 — el proyecto entero deja su traza, con cada etapa como herramienta, y la orden de cada etapa lleva su
    identificador por padre."""
    from convertersmartgrid.aplicacion.asistente.orquestador import Etapa, PuntoDeControl, ejecutar_proyecto

    registro = RegistroTrazas(tmp_path / 'trazas')
    etapas = (Etapa('fuente', 'cargar_fuente'), Etapa('caso_base', 'verificar_caso_base', ('proyecto',)))
    r = ejecutar_proyecto({'proyecto': 'P1'}, cliente=_cliente(Web(), registro),
                          control=PuntoDeControl.abrir(tmp_path / 'control.json'), proceso=lambda *_a: {'codigo': 0},
                          etapas=etapas)
    assert r['completo']
    trazas = registro.leer()
    [proyecto] = [t for t in trazas if t['tipo'] == 'etapas']
    hijas = [t for t in trazas if t['tipo'] == 'orden']
    assert proyecto['estado'] == 'completada' and proyecto['plan']['pasos'] == ['fuente', 'caso_base']
    assert [h['herramienta'] for h in proyecto['herramientas']] == ['etapa fuente', 'etapa caso_base']
    assert {h['estado'] for h in proyecto['herramientas']} == {'hecha'}
    assert len(hijas) == 2 and {t['padre'] for t in hijas} == {proyecto['id_llamada']}
    assert [t['intencion']['tarea'] for t in hijas] == ['cargar_fuente', 'verificar_caso_base']


def test_proyecto_cortado_deja_su_traza_con_el_error(tmp_path):
    """043:RF-19 — el proyecto que se para en una etapa deja su traza en «error», con la etapa que falló."""
    from convertersmartgrid.aplicacion.asistente.orquestador import Etapa, PuntoDeControl, ejecutar_proyecto

    registro = RegistroTrazas(tmp_path / 'trazas')
    etapas = (Etapa('fuente', 'cargar_fuente'),)
    with pytest.raises(PasoFallido):
        ejecutar_proyecto({}, cliente=_cliente(Web(fallar='sin fuente'), registro),
                          control=PuntoDeControl.abrir(tmp_path / 'control.json'), proceso=lambda *_a: {'codigo': 0},
                          etapas=etapas)
    [proyecto] = [t for t in registro.leer() if t['tipo'] == 'etapas']
    assert proyecto['estado'] == 'error' and 'sin fuente' in proyecto['error']
    assert proyecto['herramientas'][0]['estado'] == 'error'


def test_el_proyecto_de_la_web_traza_en_su_espacio(tmp_path, monkeypatch):
    """043:RF-24 — el proyecto lanzado desde la web (con el gobierno de cada etapa) deja sus trazas en la carpeta de su
    espacio sin que nadie la pida; con un espacio que no existe en la raíz de la web, no crea nada."""
    from convertersmartgrid.aplicacion.asistente.orquestador import Etapa, PuntoDeControl, ejecutar_proyecto

    monkeypatch.setenv('CSG_WEB_DATA', str(tmp_path / 'web'))
    (tmp_path / 'web' / '0123456789abcdef').mkdir(parents=True)
    etapas = (Etapa('fuente', 'cargar_fuente'),)
    for espacio in ('0123456789abcdef', 'espacio-a'):
        ejecutar_proyecto({}, cliente=ClienteWeb(Web(), 'http://x', espacio, intervalo_s=0),
                          control=PuntoDeControl.abrir(tmp_path / f'{espacio}.json'), proceso=lambda *_a: {'codigo': 0},
                          etapas=etapas, gobierno_etapa=lambda *_a: None)
    trazas = RegistroTrazas(tmp_path / 'web' / '0123456789abcdef' / modulo_trazas.CARPETA).leer()
    assert sorted(t['tipo'] for t in trazas) == ['etapas', 'orden']
    assert not (tmp_path / 'web' / 'espacio-a').exists()


def test_la_orden_del_gobierno_y_su_espacio(tmp_path):
    """043:RF-18 / 043:RF-23 — con el gobierno del plan confirmado, la traza va a la carpeta de su espacio y lleva el
    texto, la tarea y la confianza con que se entendió la orden."""
    from convertersmartgrid.aplicacion.asistente.equipo import GobiernoEquipo
    from convertersmartgrid.aplicacion.asistente.plan import Plan

    ws = SimpleNamespace(id='espacio-a', loaded_source_fingerprint='f', loaded_source_mode='txt',
                         root=tmp_path / 'espacio-a', out_dir=tmp_path / 'espacio-a' / 'salida')
    plan = Plan('abc123def456', 'convierte F1', 'convertir', True, 'trabajo', datos={'alimentadores': ['F1']},
                interpretado_por='transformer', confianza=0.88)
    gobierno = GobiernoEquipo.desde_plan(ws, plan)
    gobierno.confirmar(plan)
    ejecutar(pasos(plan.tarea, plan.datos), ClienteWeb(Web(), 'http://127.0.0.1:8765', 'espacio-a', intervalo_s=0,
                                                       gobierno=gobierno))
    t = _unica(RegistroTrazas(ws.root / modulo_trazas.CARPETA))
    assert t['orden'] == {'texto': 'convierte F1', 'plan_id': 'abc123def456'}
    assert t['intencion']['tarea'] == 'convertir' and t['intencion']['confianza'] == 0.88
    assert t['plan']['datos'] == {'alimentadores': ['F1']}


def test_la_retencion_diaria_retira_las_trazas_vencidas(tmp_path):
    """043:RF-24 — la revisión diaria de la 062 retira las trazas de más de siete días y deja las recientes."""
    import os
    import time

    from convertersmartgrid.presentacion.web.retencion import RetencionDiaria

    ws = SimpleNamespace(root=tmp_path / 'abcdef0123456789', inputs_dir=tmp_path / 'abcdef0123456789' / 'entradas',
                         lock=__import__('threading').Lock())
    carpeta = ws.root / modulo_trazas.CARPETA
    carpeta.mkdir(parents=True)
    vieja, nueva = carpeta / 'vieja.json', carpeta / 'nueva.json'
    vieja.write_text('{}', encoding='utf-8')
    nueva.write_text('{}', encoding='utf-8')
    hace_ocho_dias = time.time() - 8 * 86400
    os.utime(vieja, (hace_ocho_dias, hace_ocho_dias))
    retencion = RetencionDiaria(SimpleNamespace(root=tmp_path, get=lambda _i: ws), SimpleNamespace())
    retencion._referencias = lambda: ([ws], set(), set())
    informe = retencion._revisar()
    assert not vieja.exists() and nueva.exists()
    assert str(vieja) in informe['eliminados']


def test_comprobar_el_estado_antes_de_un_efecto(tmp_path):
    """070:RF-95 — un paso con efecto que necesita lo que dejó el anterior, y no está, no se envía: la orden falla con
    su motivo (no con un ``TypeError``) y la traza dice que no se envió."""
    registro = RegistroTrazas(tmp_path / 'trazas')

    class Vacia(Web):
        def request(self, metodo, url, **kw):
            self.llamadas.append((metodo, url, kw))
            return _R(200, {}) if metodo == 'GET' else _R(202, {'id': 'job1', 'status': 'queued'})

    web = Vacia()
    lista = [Paso('leer el plan', 'GET', '/lote/x', espera=False),
             Paso('aplicar el plan', 'POST', lambda r: f"/lote/{r[-1]['token']}/apply", None)]
    with pytest.raises(PasoFallido, match='aplicar el plan'):
        ejecutar(lista, _cliente(web, registro), orden=ORDEN)
    assert [m for m, _u, _k in web.llamadas] == ['GET'], 'el POST no se envía'
    t = _unica(registro)
    assert t['estado'] == 'error'
    assert [h['estado'] for h in t['herramientas']] == ['ok', 'no_enviado']
    assert t['herramientas'][1]['efecto'] is True and 'token' in t['herramientas'][1]['error']


def test_cancelada_justo_antes_del_efecto_no_se_envia(tmp_path):
    """070:RF-95 — la cancelación se mira otra vez justo antes de enviar un paso con efecto."""
    registro = RegistroTrazas(tmp_path / 'trazas')
    estado = {'cancelado': False}

    def cuerpo(_r):
        estado['cancelado'] = True                      # el operador cancela mientras se prepara el paso
        return {'feeders': ['F1']}

    web = Web()
    r = ejecutar([Paso('convertir', 'POST', '/convert', cuerpo)],
                 _cliente(web, registro, cancelado=lambda: estado['cancelado']), orden=ORDEN)
    assert r['cancelado'] and not web.llamadas
    t = _unica(registro)
    assert t['estado'] == 'cancelada' and t['herramientas'][0]['estado'] == 'no_enviado'


def test_etapa_cancelada_no_se_marca_hecha(tmp_path):
    """070:RF-95 — la etapa cuya orden se cancela a mitad no queda «hecha» en el punto de control: al retomar se hace."""
    from convertersmartgrid.aplicacion.asistente.orquestador import Etapa, PuntoDeControl, ejecutar_proyecto

    estado = {'cancelado': False}

    class Cancela(Web):
        def request(self, metodo, url, **kw):
            estado['cancelado'] = True                  # el operador cancela con el trabajo de la etapa en marcha
            return super().request(metodo, url, **kw)

    control = PuntoDeControl.abrir(tmp_path / 'control.json')
    registro = RegistroTrazas(tmp_path / 'trazas')
    etapas = (Etapa('fuente', 'cargar_fuente'), Etapa('caso_base', 'verificar_caso_base', ('proyecto',)))
    web = Cancela()
    web.estado = 'running'                              # el trabajo sigue en marcha cuando llega la cancelación
    web.al_pedir = lambda m, u: setattr(web, 'estado', 'cancelled') if u.endswith('/cancel') else None
    with pytest.raises(PasoFallido, match='cancelled'):
        ejecutar_proyecto({'proyecto': 'P1'}, cliente=_cliente(web, registro, cancelado=lambda: estado['cancelado']),
                          control=control, proceso=lambda *_a: {'codigo': 0}, etapas=etapas)
    assert not control.hecha('fuente')
    # Cancelada entre dos pasos de su orden: la orden vuelve «cancelada» y la etapa tampoco queda hecha.
    estado['cancelado'] = False
    lista = [Etapa('fuente', 'cargas_nuevas', ('proyecto', 'ruta_cargas'))]
    libro = tmp_path / 'libro.xlsx'
    libro.write_bytes(b'x')

    class CancelaTrasElPrimero(Web):
        def request(self, metodo, url, **kw):
            r = super().request(metodo, url, **kw)
            estado['cancelado'] = True
            return _R(200, {'ajuste': {'id': 'a1'}}) if metodo == 'GET' else r

    control2 = PuntoDeControl.abrir(tmp_path / 'control2.json')
    r = ejecutar_proyecto({'proyecto': 'P1', 'ruta_cargas': str(libro)},
                          cliente=_cliente(CancelaTrasElPrimero(), registro, cancelado=lambda: estado['cancelado']),
                          control=control2, proceso=lambda *_a: {'codigo': 0}, etapas=tuple(lista))
    assert r['cancelado'] and not control2.hecha('fuente')
    proyecto = [t for t in registro.leer() if t['tipo'] == 'etapas'][-1]
    assert proyecto['estado'] == 'cancelada' and proyecto['herramientas'][0]['estado'] == 'cancelada'


def test_bucle_sin_progreso(tmp_path, monkeypatch):
    """070:RF-96 — la misma orden que falla tres veces seguidas con el mismo error no se vuelve a ejecutar: se dice
    que es un bucle sin progreso, con el error, y no llega a la web; otra orden, otro error o fuera de la ventana, sí."""
    registro = RegistroTrazas(tmp_path / 'trazas')
    datos = {'alimentadores': ['F1']}
    for _ in range(3):
        with pytest.raises(PasoFallido, match='ocupado'):
            ejecutar(pasos('convertir', datos), _cliente(Web(fallar='DIgSILENT ocupado'), registro), orden=ORDEN,
                     datos=datos)
    web = Web()
    with pytest.raises(PasoFallido, match='bucle sin progreso') as exc:
        ejecutar(pasos('convertir', datos), _cliente(web, registro), orden=ORDEN, datos=datos)
    assert 'DIgSILENT ocupado' in str(exc.value) and not web.llamadas
    assert registro.leer()[-1]['estado'] == 'bucle_sin_progreso'
    # Otra orden (otros datos) sí se ejecuta.
    otros = {'alimentadores': ['F2']}
    assert ejecutar(pasos('convertir', otros), _cliente(Web(), registro), orden=ORDEN, datos=otros)['completo']
    # Pasada la ventana, la misma orden vuelve a intentarse.
    import time as reloj
    real = reloj.time
    monkeypatch.setattr(modulo_trazas.time, 'time', lambda: real() + modulo_trazas.VENTANA_BUCLE_S + 1)
    assert ejecutar(pasos('convertir', datos), _cliente(Web(), registro), orden=ORDEN, datos=datos)['completo']


def test_con_otro_error_no_es_bucle(tmp_path):
    """070:RF-96 — si el error cambia, hubo progreso: no se corta."""
    registro = RegistroTrazas(tmp_path / 'trazas')
    datos = {'alimentadores': ['F1']}
    for detalle in ('DIgSILENT ocupado', 'falta la calibración', 'DIgSILENT ocupado'):
        with pytest.raises(PasoFallido):
            ejecutar(pasos('convertir', datos), _cliente(Web(fallar=detalle), registro), orden=ORDEN, datos=datos)
    assert ejecutar(pasos('convertir', datos), _cliente(Web(), registro), orden=ORDEN, datos=datos)['completo']


def _traza(tarea, estado, *, error=None, completo=True, i=0):
    return {'schema': modulo_trazas.ESQUEMA, 'id_llamada': f'{tarea[:8]:x<8}{i:024d}', 'padre': None, 'tipo': 'orden',
            'espacio': 'e', 'inicio': f'2026-12-05T10:00:{i:02d}', 'estado': estado, 'huella_orden': tarea,
            'intencion': {'tarea': tarea, 'confianza': 0.9}, 'orden': {'texto': 'x'},
            'herramientas': [{'herramienta': 'p', 'metodo': 'POST', 'estado': 'ok', 'duracion_s': 0.1}],
            'trabajos': [], 'respuesta': {'completo': completo} if estado == 'completada' else None,
            'error': error, 'firma_error': modulo_trazas.firma_error(error) if error else None, 'artefactos': [],
            'duracion_s': 1.0}


def test_tasa_de_exito_por_tipo_y_fallos_repetidos():
    """043:RF-25 / 043:RF-22 — la tasa de éxito de cada tipo de orden, con su intervalo de Wilson, sin contar las canceladas en el
    denominador, y los fallos que se repiten por su firma (aunque cambie el trabajo o la hora)."""
    trazas = [_traza('convertir', 'completada', i=1), _traza('convertir', 'completada', i=2),
              _traza('convertir', 'error', error='POST /convert: DIgSILENT ocupado 4002', i=3),
              _traza('convertir', 'cancelada', i=4),
              _traza('estudios', 'error', error='trabajo a1b2c3d4e5f6 terminó failed a las 10:01', i=5),
              _traza('estudios', 'error', error='trabajo ffeeddccbbaa terminó failed a las 11:07', i=6)]
    informe = medir_trazas(trazas)
    c = informe['por_tipo']['convertir']
    assert (c['evaluadas'], c['exito'], c['cancelada']) == (3, 2, 1) and c['tasa_exito'] == pytest.approx(2 / 3)
    assert 0 < c['ic95'][0] < 2 / 3 < c['ic95'][1] < 1
    assert informe['por_tipo']['estudios']['tasa_exito'] == 0
    [repetido] = informe['fallos_repetidos']
    assert repetido['tarea'] == 'estudios' and repetido['veces'] == 2
    assert informe['promocion_ejecutada'] is False


def test_episodios_para_el_aprendizaje_continuo(tmp_path):
    """043:RF-26 — cada traza cerrada es un episodio con su intención, sus acciones y su recompensa, agrupado por la
    huella de la orden; las que siguen «en_curso» no enseñan aún."""
    trazas = [_traza('convertir', 'completada', i=1), _traza('convertir', 'error', error='x', i=2),
              _traza('convertir', 'en_curso', i=3)]
    e = episodio_de_traza(trazas[0])
    assert e['schema'] == 'convertersmartgrid-episodio-orden-v1' and e['tipo'] == 'orden_asistente'
    assert e['recompensa'] == 1 and e['grupo'] == 'convertir' and e['acciones'][0]['herramienta'] == 'p'
    assert episodio_de_traza(trazas[1])['recompensa'] == -1
    destino = tmp_path / 'episodios.jsonl'
    assert publicar_episodios(trazas, destino) == 2
    assert [json.loads(x)['resultado'] for x in destino.read_text(encoding='utf-8').splitlines()] == ['exito', 'error']


def test_el_harness_mide_las_trazas_desde_la_linea_de_ordenes(tmp_path, capsys):
    """043:RF-25 / 043:RF-26 — ``evaluacion_harness trazas`` lee las trazas de los espacios y publica el informe con su
    huella y, si se pide, los episodios."""
    from convertersmartgrid.adaptadores.evaluacion_harness.publicacion import leer_informe
    from convertersmartgrid.presentacion.evaluacion_harness.cli import main

    registro = RegistroTrazas(tmp_path / 'web' / 'espacio-a' / modulo_trazas.CARPETA)
    for i, t in enumerate([_traza('convertir', 'completada', i=1), _traza('convertir', 'error', error='x', i=2)]):
        registro.escribir(t)
    informe, episodios = tmp_path / 'informe.json', tmp_path / 'episodios.jsonl'
    assert main(['trazas', '--entrada', str(tmp_path / 'web'), '--salida', str(informe),
                 '--episodios', str(episodios)]) == 0
    r = leer_informe(informe)
    assert r['trazas'] == 2 and r['por_tipo']['convertir']['tasa_exito'] == 0.5
    assert len(episodios.read_text(encoding='utf-8').splitlines()) == 2
    assert json.loads(capsys.readouterr().out.strip())['promocion_ejecutada'] is False


# ------------------------------------------------------------------ 043 T13: las órdenes ejecutadas abren el ciclo
def _espacio_con_trazas(raiz, espacio, trazas):
    registro = RegistroTrazas(raiz / espacio / modulo_trazas.CARPETA)
    for t in trazas:
        registro.escribir(t)


def test_043_rf26_ordenes_ejecutadas_nuevas_disparan_el_ciclo_del_asistente_y_sin_nuevas_no(tmp_path):
    """043:RF-26 (043 T13) — las órdenes cerradas del asistente cuentan como datos nuevos de su familia: con las del
    umbral, la vigilancia pide el reentreno del asistente (no la etapa de las vinculadas); con el corte que las tiene
    ya vistas, ninguna es nueva y no pide nada. Las «en_curso», la aceptación y las carpetas internas no cuentan."""
    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    from convertersmartgrid.aplicacion.asistente.vigilancia import MINIMO_EPISODIOS_ORDENES, revisar_modelos

    web = tmp_path / 'web'
    n = MINIMO_EPISODIOS_ORDENES
    _espacio_con_trazas(web, 'espacio-a', [_traza('convertir', 'completada', i=i) for i in range(n - 1)]
                        + [_traza('convertir', 'en_curso', i=59)])
    _espacio_con_trazas(web, 'espacio-b', [_traza('estudios', 'error', error='x', i=1)])
    _espacio_con_trazas(web, 'aceptacion', [_traza('convertir', 'completada', i=i) for i in range(5)])
    _espacio_con_trazas(web, '_asistente', [_traza('convertir', 'completada', i=1)])
    cerradas = ac.trazas_cerradas(web, excluir={'aceptacion'})
    assert sorted(cerradas) == ['espacio-a', 'espacio-b'] and len(cerradas['espacio-a']) == n - 1
    actual = ac.datos_vinculados(episodios=tmp_path / 'nada', cabeceras={}, traidos=tmp_path / 'nada', ordenes=cerradas)
    nuevos = ac.nuevos_vinculados(actual, {})
    assert nuevos['ordenes'] == n and not any(nuevos[k] for k in ac.DE_LA_ETAPA_VINCULADOS)
    [aviso] = revisar_modelos(episodios_nuevos=0, ordenes_nuevas=0, vinculados=nuevos)
    assert aviso.accion == 'entrenar_asistente' and aviso.clave == f'ordenes:{n}' and 'RF-' not in aviso.texto
    # Tras el reentreno del asistente, las mismas ya no son nuevas; la etapa de las vinculadas conserva ese corte.
    corte = ac.corte_tras_asistente(actual, {'agentes': {'f': 3}})
    assert corte['agentes'] == {'f': 3} and ac.nuevos_vinculados(actual, corte)['ordenes'] == 0
    assert revisar_modelos(episodios_nuevos=0, ordenes_nuevas=0, vinculados=ac.nuevos_vinculados(actual, corte)) == []
    tras_etapa = ac.corte_tras_vinculados(actual, corte, {'agentes': {'estado': 'anotado'}})
    assert tras_etapa['ordenes'] == corte['ordenes']
    # Una orden nueva más cuenta sola, y una retirada por la revisión diaria no resta.
    _espacio_con_trazas(web, 'espacio-b', [_traza('estudios', 'completada', i=2)])
    (web / 'espacio-a' / modulo_trazas.CARPETA / f"{cerradas['espacio-a'][0]}.json").unlink()
    otra = ac.datos_vinculados(episodios=tmp_path / 'nada', cabeceras={}, traidos=tmp_path / 'nada',
                               ordenes=ac.trazas_cerradas(web, excluir={'aceptacion'}))
    assert ac.nuevos_vinculados(otra, corte)['ordenes'] == 1


def test_043_rf26_el_reentreno_del_asistente_aprende_de_las_ordenes_ejecutadas(tmp_path, monkeypatch):
    """043:RF-26 (043 T13) — el corpus del asistente lleva las órdenes cerradas de las trazas: la exitosa como plata
    determinista (la etiqueta es del intérprete, la confirmó la ejecución), la fallida en cuarentena, y una frase
    sellada nunca entrena."""
    from convertersmartgrid.aplicacion.asistente import dataset_entrenamiento as de

    monkeypatch.setattr('convertersmartgrid.aplicacion.asistente.fuga_evaluacion.frases_selladas',
                        lambda: {'prueba': {'frase sellada del examen'}})
    web = tmp_path / 'web'
    bien, mal, sellada = (_traza('convertir', 'completada', i=1), _traza('convertir', 'error', error='x', i=2),
                          _traza('convertir', 'completada', i=3))
    bien['orden'], mal['orden'], sellada['orden'] = ({'texto': 'convierte el alimentador'}, {'texto': 'convierte otro'},
                                                     {'texto': 'Frase sellada del examen'})
    _espacio_con_trazas(web, 'espacio-a', [bien, mal, sellada, _traza('convertir', 'en_curso', i=4)])
    registros = de.importar_episodios_ordenes(web)
    calidad = {r.texto: r.quality for r in registros}
    assert calidad == {'convierte el alimentador': 'silver_deterministic', 'convierte otro': 'quarantine',
                       'Frase sellada del examen': 'quarantine'}
    [r] = [r for r in registros if r.quality == 'silver_deterministic']
    assert r.tipo == 'orden' and r.tarea == 'convertir' and r.provenance['origen'] == 'traza_asistente'
    assert 'espacio-a' not in json.dumps(r.as_dict()) and not de.auditar_registro(r)
    construido = de.construir_dataset(tmp_path / 'asis', tmp_path / 'gemelo', raiz_web=web)
    assert any(x.texto == 'convierte el alimentador' for x in construido.registros)
