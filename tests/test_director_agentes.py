"""114:RF-121 (T55): el director LLM elige la tarea siguiente del catálogo y la explica; nunca las obras.

Con un LLM falso (texto a texto) y estados sintéticos: ningún nombre de distribuidora ni ruta de la máquina.
"""
from __future__ import annotations

import json

from convertersmartgrid.aplicacion import director_agentes as da
from convertersmartgrid.aplicacion.asistente.tareas import TAREAS

ESTADO = {'proyecto': 'PRY_SINT', 'alimentadores': ['AL01', 'AL02'], 'hechas': ['convertir'], 'modo': 'desde_cero'}


class LLMFalso:
    """Devuelve sus respuestas en orden y guarda lo que se le pidió."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.pedidos: list[str] = []

    def __call__(self, texto: str):
        self.pedidos.append(texto)
        r = self.respuestas.pop(0) if self.respuestas else None
        if isinstance(r, Exception):
            raise r
        return r if r is None or isinstance(r, str) else json.dumps(r, ensure_ascii=False)


def test_114_rf121_plan_valido_del_llm_con_su_explicacion():
    """114:RF-121: el director da la tarea del catálogo que eligió el LLM y su explicación, validada a la primera."""
    llm = LLMFalso('```json\n' + json.dumps({'tarea': 'calibrar', 'datos': {'proyecto': 'PRY_SINT'},
                                              'explicacion': 'Ya está convertido; toca calibrar.'}) + '\n```')
    d = da.Director(llm).decidir(ESTADO)
    assert (d.tarea, d.datos, d.origen) == ('calibrar', {'proyecto': 'PRY_SINT'}, 'llm')
    assert d.explicacion == 'Ya está convertido; toca calibrar.' and not d.errores
    assert d.huella_reglas == da.reglas_conversor.huella()
    assert len(llm.pedidos) == 1


def test_114_rf121_nunca_decide_obras_y_lo_dice():
    """114:RF-121: una obra o un cambio físico se rechaza y se dice; tras la corrección vale la tarea corregida."""
    llm = LLMFalso({'tarea': 'obras_escalera', 'datos': {'proyecto': 'PRY_SINT', 'alimentadores': ['AL01']},
                    'explicacion': 'Hay sobrecarga.'},
                   {'tarea': 'estudios', 'datos': {'proyecto': 'PRY_SINT', 'alimentadores': 'todos'},
                    'explicacion': 'Antes de obras, el diagnóstico de la norma.'})
    d = da.Director(llm).decidir({**ESTADO, 'hechas': ['convertir', 'calibrar']})
    assert d.tarea == 'estudios' and d.origen == 'autocorreccion'
    assert d.rechazos and 'obras_escalera' in d.rechazos[0] and 'no decide obras' in d.rechazos[0]
    # La corrección le devuelve el error.
    assert 'no decide obras' in llm.pedidos[1]
    # Ni el catálogo que ve el LLM ofrece obras.
    for vedada in ('obras', 'obras_escalera', 'optimizar_con_proyecto', 'transferencia', 'plano_maniobra'):
        assert vedada in da.TAREAS_DE_OBRA
        assert f'\n- {vedada}:' not in llm.pedidos[0]


def test_114_rf121_tareas_de_obra_del_catalogo():
    """114:RF-121: las vedadas existen en el catálogo; leer resultados de obras y cargar el libro del operador no lo son."""
    assert da.TAREAS_DE_OBRA <= set(TAREAS)
    assert {'pide', 'evaluar_carga_nueva'} <= da.TAREAS_DE_OBRA
    assert not {'resultados_pide', 'cargas_nuevas', 'estudios', 'calibrar'} & da.TAREAS_DE_OBRA


def test_114_rf121_secuencia_deducida_del_catalogo():
    """114:RF-121: la secuencia determinista sale del catálogo, sin ninguna obra."""
    assert da.secuencia_del_flujo() == (('convertir', 'convertir'), ('calibrar', 'calibrar'), ('estudios', 'estudios'),
                                        ('con_proyecto', 'cargas_nuevas'), ('informe', 'informe_estudio'))
    assert not {t for _, t in da.secuencia_del_flujo()} & da.TAREAS_DE_OBRA


def test_114_rf121_dos_invalidos_siguen_la_secuencia():
    """114:RF-121: un plan inválido se corrige una sola vez; si sigue inválido, la secuencia del conversor."""
    llm = LLMFalso('no sé', {'tarea': 'calibrar', 'datos': {'proyecto': 'OTRO'}, 'explicacion': 'x'}, 'sobra')
    d = da.Director(llm).decidir(ESTADO)
    assert len(llm.pedidos) == 2
    assert 'no es un JSON' in llm.pedidos[1]
    assert d.origen == 'secuencia' and d.tarea == 'calibrar' and d.datos == {'proyecto': 'PRY_SINT'}
    assert len(d.errores) == 2 and 'fuera del contexto' in d.errores[1]
    assert '«calibrar»' in d.explicacion


def test_114_rf121_validacion_del_contrato():
    """114:RF-121: tarea fuera del catálogo, campos de más, sin explicación o con datos ajenos a la tarea, inválidos."""
    for plan, error in (({'tarea': 'despachar', 'datos': {}, 'explicacion': 'x'}, 'catálogo'),
                        ({'tarea': 'estado', 'datos': {}, 'explicacion': 'x', 'ejecuta': True}, 'no admitidos'),
                        ({'tarea': 'estado', 'datos': {}}, 'faltan'),
                        ({'tarea': 'estado', 'datos': {}, 'explicacion': ' '}, 'explicación'),
                        ({'tarea': 'estado', 'datos': {'proyecto': 'PRY_SINT'}, 'explicacion': 'x'}, 'no admitido')):
        valido, err, _ = da.validar_plan(json.dumps(plan), ESTADO)
        assert valido is None and error in err, (plan, err)


def test_114_rf121_llm_caido_o_mudo_no_para_el_flujo():
    """114:RF-121: si el LLM falla o calla, el error queda dicho y sigue la secuencia."""
    d = da.Director(LLMFalso(ConnectionError('sin servicio'), None)).decidir(ESTADO)
    assert d.origen == 'secuencia' and 'sin servicio' in d.errores[0] and 'no respondió' in d.errores[1]


def test_114_rf121_faltan_datos_y_flujo_completo():
    """114:RF-121: la secuencia no inventa datos: dice cuáles faltan; con todo hecho, no elige nada."""
    estado = {**ESTADO, 'hechas': ['convertir', 'calibrar', 'estudios']}
    d = da.siguiente_de_la_secuencia(estado)
    assert d.tarea == 'cargas_nuevas' and d.faltan == ('ruta',) and 'Falta' in d.explicacion
    d = da.siguiente_de_la_secuencia({**estado, 'datos': {'ruta': 'cargas_sinteticas.xlsx'}})
    assert d.datos['ruta'] == 'cargas_sinteticas.xlsx' and not d.faltan
    todo = {**ESTADO, 'hechas': [e for e, _ in da.secuencia_del_flujo()]}
    assert da.siguiente_de_la_secuencia(todo).tarea is None


def test_114_rf121_rag_y_reglas_en_la_instruccion_determinista():
    """114:RF-121: con el RAG de normas y las reglas del conversor; el mismo estado da la misma instrucción."""
    consultas = []

    def rag(consulta):
        consultas.append(consulta)
        return ['Tensión en norma ±5 % (norma sintética).']

    llm = LLMFalso({'tarea': 'estado', 'datos': {}, 'explicacion': 'ver'}, {'tarea': 'estado', 'datos': {},
                                                                            'explicacion': 'ver'})
    director = da.Director(llm, rag=rag)
    director.decidir(ESTADO)
    director.decidir(dict(reversed(list(ESTADO.items()))))
    assert llm.pedidos[0] == llm.pedidos[1]
    assert '[1] Tensión en norma' in llm.pedidos[0] and consultas
    assert da.reglas_conversor.huella() in llm.pedidos[0] and 'obras en este modo: sí' in llm.pedidos[0]


def test_114_rf121_tasa_de_planes_validos_sobre_un_lote():
    """114:RF-121: la medida de planes válidos: a la primera, tras corregir y por la secuencia."""
    bueno = {'tarea': 'estado', 'datos': {}, 'explicacion': 'ver'}
    obra = {'tarea': 'transferencia', 'datos': {}, 'explicacion': 'pasar carga'}
    llm = LLMFalso(bueno, 'x', bueno, obra, obra)
    medida = da.medir_planes(da.Director(llm), [ESTADO, ESTADO, ESTADO])
    assert medida == {'total': 3, 'validos_a_la_primera': 1, 'validos_tras_corregir': 1, 'por_la_secuencia': 1,
                      'obras_rechazadas': 2, 'tareas_validas': 3, 'tasa_valida': 2 / 3, 'tasa_a_la_primera': 1 / 3,
                      'tasa_tareas_validas': 1.0, 'llm_sin_respuesta': 0}


def test_114_rf121_llm_ollama_sin_azar():
    """114:RF-121: el cliente local del asistente entra como función texto a texto, con semilla y temperatura 0."""
    llamadas = []

    class ClienteFalso:
        def redactar(self, sistema, instruccion, **opciones):
            llamadas.append((sistema, instruccion, opciones))
            return '{}'

    assert da.llm_ollama(ClienteFalso())('hola') == '{}'
    assert llamadas[0][1] == 'hola' and llamadas[0][2]['semilla'] == 0 and llamadas[0][2]['temperatura'] == 0.0


def test_114_rf121_entidad_sin_contexto_rechazada():
    """114:RF-121: sin la lista en el estado, un alimentador o un sistema inventados no pasan (vocabulario completo)."""
    sin_lista = {'proyecto': 'PRY_SINT', 'hechas': ['convertir', 'calibrar']}
    plan = {'tarea': 'estudios', 'datos': {'proyecto': 'PRY_SINT', 'alimentadores': ['AL99']}, 'explicacion': 'x'}
    valido, err, _ = da.validar_plan(json.dumps(plan), sin_lista)
    assert valido is None and 'fuera del contexto: alimentadores' in err
    plan = {'tarea': 'convertir_sistema', 'datos': {'sistema': 'INVENTADO'}, 'explicacion': 'x'}
    valido, err, _ = da.validar_plan(json.dumps(plan), ESTADO)
    assert valido is None and 'fuera del contexto: sistema' in err
    # Con el sistema en el estado, sí.
    valido, err, _ = da.validar_plan(json.dumps({**plan, 'datos': {'sistema': 'SIS_SINT'}}),
                                     {**ESTADO, 'sistema': 'SIS_SINT'})
    assert err is None and valido['datos'] == {'sistema': 'SIS_SINT'}
    # «todos» con un proyecto son sus alimentadores (026:RF-6).
    plan = {'tarea': 'estudios', 'datos': {'alimentadores': 'todos'}, 'explicacion': 'x'}
    valido, err, _ = da.validar_plan(json.dumps(plan), sin_lista)
    assert err is None and valido['datos'] == {'proyecto': 'PRY_SINT', 'alimentadores': 'todos'}


def test_114_rf121_obligatorios_del_estado_o_autocorreccion():
    """114:RF-121: lo obligatorio que da el estado se completa; lo que no, se devuelve al LLM y no cuenta como válido."""
    estado = {**ESTADO, 'hechas': ['convertir', 'calibrar']}
    valido, err, _ = da.validar_plan(json.dumps({'tarea': 'estudios', 'datos': {}, 'explicacion': 'x'}), estado)
    assert err is None and valido['datos'] == {'proyecto': 'PRY_SINT', 'alimentadores': ['AL01', 'AL02']}
    # El LLM no se pisa: su «todos» se queda.
    valido, _, _ = da.validar_plan(json.dumps({'tarea': 'estudios', 'datos': {'alimentadores': 'todos'},
                                               'explicacion': 'x'}), estado)
    assert valido['datos']['alimentadores'] == 'todos'
    sin_proyecto = {'alimentadores': ['AL01'], 'hechas': ['convertir']}
    valido, err, _ = da.validar_plan(json.dumps({'tarea': 'calibrar', 'datos': {}, 'explicacion': 'x'}), sin_proyecto)
    assert valido is None and 'faltan datos obligatorios de «calibrar»: proyecto' in err
    llm = LLMFalso({'tarea': 'cargas_nuevas', 'datos': {'proyecto': 'PRY_SINT'}, 'explicacion': 'toca'},
                   {'tarea': 'cargas_nuevas', 'datos': {}, 'explicacion': 'toca'})
    d = da.Director(llm).decidir({**ESTADO, 'hechas': ['convertir', 'calibrar', 'estudios']})
    assert d.origen == 'secuencia' and d.faltan == ('ruta',) and 'ruta' in d.errores[0]


def test_114_rf121_no_repite_ni_adelanta_una_etapa():
    """114:RF-121: una etapa hecha no se repite y una pendiente no se salta; las consultas no se acotan."""
    estado = {**ESTADO, 'hechas': ['convertir', 'calibrar']}
    valido, err, _ = da.validar_plan(json.dumps({'tarea': 'convertir', 'datos': {}, 'explicacion': 'x'}), estado)
    assert valido is None and 'ya está hecha' in err
    valido, err, _ = da.validar_plan(json.dumps({'tarea': 'informe_estudio', 'datos': {}, 'explicacion': 'x'}),
                                     {**ESTADO, 'hechas': []})
    assert valido is None and 'se adelanta' in err and '«convertir»' in err
    # Por el nombre de la etapa también («con_proyecto» hecho es «cargas_nuevas» hecho).
    valido, err, _ = da.validar_plan(json.dumps({'tarea': 'cargas_nuevas', 'datos': {}, 'explicacion': 'x'}),
                                     {**ESTADO, 'hechas': ['convertir', 'calibrar', 'estudios', 'con_proyecto']})
    assert 'ya está hecha' in err
    valido, err, _ = da.validar_plan(json.dumps({'tarea': 'estado', 'datos': {}, 'explicacion': 'x'}),
                                     {**ESTADO, 'hechas': []})
    assert err is None
    llm = LLMFalso({'tarea': 'convertir', 'datos': {}, 'explicacion': 'x'},
                   {'tarea': 'convertir', 'datos': {}, 'explicacion': 'x'})
    d = da.Director(llm).decidir(estado)
    assert d.origen == 'secuencia' and d.tarea == 'estudios' and 'ya está hecha' in llm.pedidos[1]


def test_114_rf121_rag_caido_y_modo_desconocido_no_paran():
    """114:RF-121: un RAG que falla o un modo que el registro no conoce se dicen en los errores; el director sigue."""
    def rag(_consulta):
        raise ConnectionError('sin índice')

    llm = LLMFalso({'tarea': 'estado', 'datos': {}, 'explicacion': 'ver'})
    d = da.Director(llm, rag=rag).decidir({**ESTADO, 'modo': 'calibración'})
    assert d.tarea == 'estado' and d.origen == 'llm'
    assert any('sin índice' in e for e in d.errores) and any('modo desconocido' in e for e in d.errores)
    assert 'Modo de trabajo' not in llm.pedidos[0] and 'Trozos de normas' not in llm.pedidos[0]
    d = da.Director(LLMFalso(None, None), rag=rag).decidir({**ESTADO, 'modo': 'inventado'})
    assert d.origen == 'secuencia' and d.tarea == 'calibrar'


def test_114_rf121_decision_pasa_por_el_plan_del_asistente():
    """114:RF-121: la decisión se entrega al plan del asistente (su resolver): datos contrastados y confirmación."""
    llm = LLMFalso({'tarea': 'calibrar', 'datos': {'proyecto': 'PRY_SINT'}, 'explicacion': 'Quitar dudas: calibrar.'})
    d = da.Director(llm).decidir(ESTADO)
    plan = da.plan_del_asistente(d, ESTADO)
    assert plan.tarea == 'calibrar' and plan.datos == {'proyecto': 'PRY_SINT'} and plan.listo
    # Escribe en DIgSILENT: espera al operador (026:RF-8); la palabra «Quitar» de la explicación no la anula (084:RF-25).
    assert plan.escribe and plan.espera_confirmacion and plan.texto == 'Quitar dudas: calibrar.'
    assert any('director de los agentes' in r for r in plan.razonamiento)
    # Una consulta también espera: la propone un agente, no el operador.
    plan = da.plan_del_asistente(da.Director(LLMFalso({'tarea': 'estado', 'datos': {}, 'explicacion': 'ver'}))
                                 .decidir(ESTADO), ESTADO)
    assert plan.tarea == 'estado' and not plan.escribe and plan.solo_con_confirmacion
    # Lo que falta lo dice el asistente.
    d = da.siguiente_de_la_secuencia({**ESTADO, 'hechas': ['convertir', 'calibrar', 'estudios']})
    plan = da.plan_del_asistente(d, ESTADO)
    assert plan.tarea == 'cargas_nuevas' and not plan.listo and any('fichero' in f for f in plan.faltan)
    assert da.plan_del_asistente(da.siguiente_de_la_secuencia(
        {**ESTADO, 'hechas': [e for e, _ in da.secuencia_del_flujo()]}), ESTADO) is None


def test_114_rf121_lote_amplio_tareas_validas_al_99():
    """114:RF-121 (criterio de la T55, con un LLM falso): sobre todas las combinaciones de etapas hechas y modos, con
    respuestas mezcladas (válidas, rotas, obras y etapas repetidas), ≥ 99 % de las decisiones dan una tarea válida.

    La medida con el LLM local real queda para cerrar la T55; esta prueba fija la cuenta y que el respaldo la sostiene."""
    import random

    etapas = da.secuencia_del_flujo()
    # El mismo lote con que tools/medir_director.py mide al Ollama real.
    estados = da.estados_de_medida()
    azar = random.Random(0)

    def llm(texto):
        estado = json.loads(texto.split('Estado: ', 1)[1].split('\n', 1)[0])
        siguiente = etapas[len(estado['hechas'])][1]
        return json.dumps(azar.choice([
            {'tarea': siguiente, 'datos': {}, 'explicacion': 'la siguiente del flujo'},
            {'tarea': 'estado', 'datos': {}, 'explicacion': 'ver el estado'},
            {'tarea': 'obras_escalera', 'datos': {}, 'explicacion': 'sobrecarga'},
            {'tarea': etapas[0][1], 'datos': {}, 'explicacion': 'otra vez'},
            {'tarea': siguiente, 'datos': {'alimentadores': ['AL99']}, 'explicacion': 'inventado'},
        ])) if azar.random() > 0.2 else 'no es un JSON'

    medida = da.medir_planes(da.Director(llm), estados)
    assert medida['total'] == len(etapas) * len(da.reglas_conversor.MODOS)
    assert medida['tasa_tareas_validas'] >= 0.99
    assert medida['tasa_valida'] < 1 and medida['obras_rechazadas'] > 0
    azar.seed(0)
    assert da.medir_planes(da.Director(llm), estados) == medida

def test_114_rf121_rag_del_asistente_solo_cuando_sabe():
    """114:RF-121: el RAG del director es el índice del asistente; sin respaldo (su abstención) no da trozos, y los que da
    van recortados con su fuente."""
    largo = 'x' * 5000
    r = da.rag_de(lambda consulta: {'sabe': True, 'hallados': [{'fuente': 'norma#1', 'texto': largo},
                                                               {'fuente': 'norma#2', 'texto': ''}]})
    trozos = r('flujo')
    assert trozos == [f'norma#1: {"x" * da.LARGO_TROZO}']
    assert da.rag_de(lambda c: {'sabe': False, 'hallados': [{'fuente': 'f', 'texto': 't'}]})('flujo') == []
    muchos = [{'fuente': f'f{i}', 'texto': 't'} for i in range(10)]
    assert len(da.rag_de(lambda c: {'sabe': True, 'hallados': muchos})('flujo')) == da.TROZOS_RAG


def test_114_rf121_lote_de_medida_recorre_cada_punto_del_flujo_y_modo():
    """114:RF-121: el lote de la medida tiene cada punto del flujo (ninguna etapa hecha … todas menos una) en cada modo."""
    estados = da.estados_de_medida()
    etapas = da.secuencia_del_flujo()
    assert len(estados) == len(etapas) * len(da.reglas_conversor.MODOS)
    assert {len(e['hechas']) for e in estados} == set(range(len(etapas)))


class _ClienteFalso:
    modelo = 'falso'

    def __init__(self, respuesta):
        self.respuesta = respuesta
        self.pedidos = []

    def modelos(self):
        return ['falso']

    def redactar(self, sistema, texto, **_kw):
        self.pedidos.append(texto)
        return json.dumps(self.respuesta, ensure_ascii=False)


def test_114_rf121_la_web_llama_al_director_con_ollama_y_el_rag(tmp_path, monkeypatch):
    """114:RF-121 (T55): la ruta del director corre en la cola con el Ollama del asistente y su RAG; lo propuesto queda
    como plan del asistente que espera al operador, y un alimentador ajeno al espacio se rechaza."""
    import time

    import pytest

    pytest.importorskip('fastapi')
    from fastapi.testclient import TestClient

    from convertersmartgrid.aplicacion.asistente import indice
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    monkeypatch.setenv('CSG_ML_GPU_LOCK', str(tmp_path / 'gpu.lock'))
    monkeypatch.setattr(services, 'asistente_vocabulario',
                        lambda ws: {'proyecto': ['PRY_SINT'], 'alimentadores': ['AL01', 'AL02']})
    cliente_llm = _ClienteFalso({'tarea': 'calibrar', 'datos': {'proyecto': 'PRY_SINT'},
                                 'explicacion': 'Convertido: falta calibrar.'})
    monkeypatch.setattr('convertersmartgrid.aplicacion.asistente.ollama.cliente_configurado',
                        lambda *a, **k: cliente_llm)
    monkeypatch.setattr(indice, 'cargar_o_construir', lambda *a, **k: object())
    monkeypatch.setattr(indice, 'recuperar', lambda *a, **k: {
        'sabe': True, 'hallados': [{'fuente': 'norma#calibracion', 'texto': 'la demanda se calibra con la máxima'}]})
    services._ASISTENTE_PLANES.clear()
    app = create_app(tmp_path / 'web')
    with TestClient(app) as http:
        wid = http.post('/api/workspaces', json={'name': 'director'}).json()['id']

        def correr(cuerpo):
            r = http.post(f'/api/workspaces/{wid}/asistente/director', json=cuerpo)
            assert r.status_code == 202, r.text
            limite = time.monotonic() + 60
            while time.monotonic() < limite:
                j = http.get(f"/api/jobs/{r.json()['id']}").json()
                if j['status'] in ('done', 'failed', 'cancelled'):
                    return j
                time.sleep(0.05)
            pytest.fail('la cola no terminó')

        fin = correr({'proyecto': 'PRY_SINT', 'alimentadores': ['al01'], 'hechas': ['convertir'], 'modo': 'desde_cero'})
        assert fin['status'] == 'done', fin['error']
        d, plan = fin['result']['decision'], fin['result']['plan']
        assert d['tarea'] == 'calibrar' and d['origen'] == 'llm' and d['explicacion'] == 'Convertido: falta calibrar.'
        assert plan['tarea'] == 'calibrar' and plan['espera_confirmacion']
        assert plan['id'] in services._ASISTENTE_PLANES.get(wid, {})
        # El RAG del asistente llegó al LLM como datos, y el alimentador va con el nombre del espacio.
        assert 'norma#calibracion' in cliente_llm.pedidos[0] and '"AL01"' in cliente_llm.pedidos[0]
        # 114:RF-117: la tarea, vista con las acciones de un agente en este espacio: es una de ellas y, como escribe en
        # el proyecto, no pasaría sin la confirmación del operador. No se ejecutó nada.
        agente = fin['result']['agente']
        assert agente['en_sus_acciones'] is True and agente['pasaria'] is False
        assert len(agente['huella_acciones']) == 16 and agente['acciones'] > 0
        ajeno = correr({'proyecto': 'PRY_SINT', 'alimentadores': ['AL99']})
        assert ajeno['status'] == 'failed' and 'AL99' in ajeno['error']
    services._ASISTENTE_PLANES.clear()


def test_114_rf121_sin_ollama_la_web_sigue_la_secuencia_y_lo_dice(monkeypatch):
    """114:RF-121: con Ollama caído, la web no se para: el paso siguiente sale de la secuencia del conversor y lo dice."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    class _Mudo:
        modelo = 'nada'

        def modelos(self):
            return None

    monkeypatch.setattr(services, 'asistente_vocabulario', lambda ws: {'proyecto': ['PRY_SINT'], 'alimentadores': []})
    monkeypatch.setattr('convertersmartgrid.aplicacion.asistente.ollama.cliente_configurado', lambda *a, **k: _Mudo())
    monkeypatch.setattr(services, '_asistente_requisitos', lambda *a, **k: None)
    monkeypatch.setattr(services, '_asistente_guardar_plan', lambda *a, **k: None)
    monkeypatch.setattr('convertersmartgrid.aplicacion.asistente.equipo.GobiernoEquipo.desde_plan',
                        lambda *a, **k: SimpleNamespace(publico=lambda: {}))
    r = services.asistente_director(SimpleNamespace(id='e', root=None), 'PRY_SINT', [], ['convertir'], None,
                                    rag=lambda consulta: [])
    assert r['decision']['origen'] == 'secuencia' and r['decision']['tarea'] == 'calibrar'
    assert any('Ollama no responde' in a for a in r['avisos'])
    assert r['agente']['en_sus_acciones'] is True, '114:RF-117: calibrar es una acción del agente con proyecto'


def test_114_rf121_la_medida_deja_el_detalle_de_cada_estado():
    """114:RF-121 (T55): la medida con el Ollama real se diagnostica estado a estado: qué etapas había hechas, en qué
    modo, qué tarea salió, de dónde (LLM, autocorrección o secuencia) y con qué errores. Sin ese detalle, una tasa baja
    no dice si el modelo se equivoca de formato, repite etapas o propone obras."""
    estados = da.estados_de_medida()[:3]
    respuestas = iter(['no es un JSON', json.dumps({'tarea': 'convertir', 'datos': {}, 'explicacion': 'empezar'})] * 10)
    detalle: list = []
    medida = da.medir_planes(da.Director(lambda texto: next(respuestas)), estados, detalle=detalle)
    assert len(detalle) == medida['total'] == 3
    primero = detalle[0]
    assert set(primero) >= {'hechas', 'modo', 'tarea', 'origen', 'errores', 'rechazos', 'faltan', 'explicacion'}
    assert primero['origen'] == 'autocorreccion' and primero['errores'] == ['la respuesta no es un JSON']
    assert primero['hechas'] == [] and primero['modo'] == estados[0]['modo']
    # Sin la lista, la medida es la de siempre.
    respuestas = iter(['no es un JSON', json.dumps({'tarea': 'convertir', 'datos': {}, 'explicacion': 'empezar'})] * 10)
    assert da.medir_planes(da.Director(lambda texto: next(respuestas)), estados) == medida


def test_114_rf121_la_herramienta_deja_su_informe_con_el_detalle(tmp_path, monkeypatch):
    """114:RF-121 (T55): ``tools/medir_director.py`` deja su informe (la medida, el detalle por estado, el modelo y la
    huella de las reglas) escrito de forma duradera, también cuando la medida no vale."""
    import importlib.util
    from pathlib import Path

    import convertersmartgrid.aplicacion.asistente.ollama as ollama

    ruta = Path(__file__).resolve().parents[1] / 'tools' / 'medir_director.py'
    spec = importlib.util.spec_from_file_location('medir_director_informe', ruta)
    herramienta = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(herramienta)
    siguiente = {n: t for n, t in da.secuencia_del_flujo()}

    class _Bueno:
        modelo = 'falso'

        def modelos(self):
            return ['falso']

        def redactar(self, _sistema, texto, **_kw):
            estado = json.loads(texto.split('Estado: ', 1)[1].split('\n', 1)[0])
            etapa = da.secuencia_del_flujo()[len(estado['hechas'])][0]
            return json.dumps({'tarea': siguiente[etapa], 'datos': {}, 'explicacion': f'toca {etapa}'})

    monkeypatch.setattr(ollama, 'cliente_configurado', lambda *a, **k: _Bueno())
    informe = tmp_path / 'medida' / 'director.json'
    assert herramienta.main(['--sin-rag', '--output-json', str(informe)]) == 0
    medida = json.loads(informe.read_text(encoding='utf-8'))
    assert medida['tasa_tareas_validas'] == 1.0 and medida['validos_a_la_primera'] == medida['total']
    assert len(medida['detalle']) == medida['total'] and medida['modelo'] == 'falso' and medida['huella_reglas']


def test_114_rf121_la_web_avisa_si_el_modelo_no_respondio(monkeypatch):
    """114:RF-121: Ollama responde a la lista de modelos pero el modelo no carga (sin memoria, caso real del 09-12): la
    propuesta sale de la secuencia y la web lo dice, en vez de presentarla como si la hubiera elegido el LLM."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    class _SinMemoria:
        modelo = 'falso'

        def modelos(self):
            return ['falso']

        def redactar(self, *a, **k):
            return None

    monkeypatch.setattr(services, 'asistente_vocabulario', lambda ws: {'proyecto': ['PRY_SINT'], 'alimentadores': []})
    monkeypatch.setattr('convertersmartgrid.aplicacion.asistente.ollama.cliente_configurado',
                        lambda *a, **k: _SinMemoria())
    monkeypatch.setattr(services, '_asistente_requisitos', lambda *a, **k: None)
    monkeypatch.setattr(services, '_asistente_guardar_plan', lambda *a, **k: None)
    monkeypatch.setattr('convertersmartgrid.aplicacion.asistente.equipo.GobiernoEquipo.desde_plan',
                        lambda *a, **k: SimpleNamespace(publico=lambda: {}))
    r = services.asistente_director(SimpleNamespace(id='e', root=None), 'PRY_SINT', [], ['convertir'], None,
                                    rag=lambda consulta: [])
    assert r['decision']['origen'] == 'secuencia' and r['decision']['tarea'] == 'calibrar'
    assert any('no respondió' in a and 'secuencia' in a for a in r['avisos']), r['avisos']


def test_114_rf121_la_medida_no_vale_si_el_llm_no_respondio(capsys, tmp_path):
    """114:RF-121 (T55): un LLM que no responde a ningún estado deja la tasa al 100 % por la secuencia; la medida lo
    cuenta (``llm_sin_respuesta``) y ``tools/medir_director.py`` no la da por buena. Caso real del 2026-12-09: Ollama
    sin memoria para cargar el modelo mientras corrían la puerta y las pruebas."""
    import importlib.util
    from pathlib import Path

    estados = da.estados_de_medida()
    medida = da.medir_planes(da.Director(lambda texto: None), estados)
    assert medida['tasa_tareas_validas'] == 1.0 and medida['llm_sin_respuesta'] == medida['total'] == len(estados)
    # Un LLM que sí responde, aunque mal, no cuenta como sin respuesta.
    assert da.medir_planes(da.Director(lambda texto: 'no es un JSON'), estados)['llm_sin_respuesta'] == 0
    ruta = Path(__file__).resolve().parents[1] / 'tools' / 'medir_director.py'
    spec = importlib.util.spec_from_file_location('medir_director', ruta)
    herramienta = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(herramienta)

    class _SinMemoria:
        modelo = 'falso'

        def modelos(self):
            return ['falso']

        def redactar(self, *a, **k):
            return None

    import convertersmartgrid.aplicacion.asistente.ollama as ollama
    original = ollama.cliente_configurado
    ollama.cliente_configurado = lambda *a, **k: _SinMemoria()
    try:
        assert herramienta.main(['--sin-rag', '--output-json', str(tmp_path / 'sin_respuesta.json')]) == 1
    finally:
        ollama.cliente_configurado = original
    assert 'la medida no vale' in capsys.readouterr().out
