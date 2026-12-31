"""114:RF-177 a RF-184 y 113:RF-187: el agente que opera el conversor, en su simulador. Sin datos reales ni DIgSILENT."""
from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
import pytest

from convertersmartgrid.adaptadores import operacion_entorno as oe
from convertersmartgrid.adaptadores import operacion_politica as op
from convertersmartgrid.adaptadores.acciones_conversor import CLASES_FUENTE
from convertersmartgrid.aplicacion.asistente.tareas import TAREAS
from convertersmartgrid.dominio import operacion_conversor as oc
from convertersmartgrid.dominio.contratos_modulos import MODULOS
from convertersmartgrid.dominio.dec_pomdp_conversor import FALLOS


def _jugar(ent, elegir, semilla=0):
    from convertersmartgrid.adaptadores.masac_entorno import jugar

    return jugar(ent, elegir, semilla=semilla)


def _corrector(accion):
    return {oe.OPERADOR: oe.NADA, oe.CORRECTOR: oe.ACCIONES_CORRECTOR.index(accion)}


def _hasta_el_fallo(encargo):
    """El simulador con la secuencia del conversor jugada hasta que un trabajo falla."""
    ent = oe.EntornoOperacion(encargo=encargo)
    obs, _ = ent.reset(seed=1)
    elegir = oe.regla(ent, diagnostica=False)
    while ent.causa is None:
        obs, *_ = ent.step({a: elegir(a, obs[a]['observation'], obs[a]['action_mask']) for a in ent.agents})
    return ent


def test_114_rf177_las_tareas_y_sus_dependencias_salen_del_catalogo_y_de_los_contratos():
    """114:RF-177: cada tarea existe en el catálogo, cada módulo tiene la suya y el plan respeta los contratos."""
    assert set(oc.TAREAS_DEL_AGENTE) <= set(TAREAS)
    assert {'pide', 'pit', 'vad', 'vnr', 'conversion', 'calibracion', 'obras'} <= set(oc.ENTREGABLES)
    for tarea, modulo in oc.MODULO_DE_TAREA.items():
        pide = any(d.nombre == 'proyecto' and d.obligatorio for d in TAREAS[tarea].datos)
        assert not pide or modulo in oc.CON_PROYECTO, f'{tarea} pide un proyecto y su módulo no lo dice'
    for e in oc.ENTREGABLES:
        plan = oc.plan_de(e)
        assert plan[-1] == e and len(plan) == len(set(plan))
        for m in plan:
            assert all(plan.index(d) < plan.index(m) for d in oc.dependencias(m)), (e, m)
        contrato = next(x for x in MODULOS if x.nombre == e)
        assert {x.origen.split(':', 1)[1] for x in contrato.entradas
                if x.obligatoria and x.origen.startswith('modulo:')} <= set(plan)


def test_114_rf178_cada_fallo_conocido_tiene_sintoma_modulo_y_correccion():
    """114:RF-178: ningún fallo de la red queda fuera, y toda causa se corrige con una acción del agente."""
    assert {f.nombre for f in FALLOS} <= {c.nombre for c in oc.CAUSAS}
    for c in oc.CAUSAS:
        assert c.corrigen and set(c.corrigen) <= set(oc.ACCIONES_CORRECTOR), c.nombre
        assert set(c.modulos) <= set(oc.MODULOS_DEL_AGENTE) and c.modulos, c.nombre
    assert set(oc.SECUENCIA_ACTUAL) == set(oc.SINTOMAS)


def test_114_rf178_no_se_entrega_al_operador_mientras_quede_algo_por_probar():
    """114:RF-178: rendirse no es una opción hasta que no queda corrección o el arreglo de código no pasó sus pruebas."""
    entregar = oe.ACCIONES_CORRECTOR.index(oc.ENTREGAR)
    ent = _hasta_el_fallo(oe.Encargo('conversion', 'txt', fallos={'convertir': 'error_de_codigo'}, arreglo_pasa=False))
    assert ent.observaciones()[oe.CORRECTOR]['action_mask'][entregar] == 0
    obs, *_ = ent.step(_corrector('proponer_arreglo'))
    assert ent.arreglo_fallido and obs[oe.CORRECTOR]['action_mask'][entregar] == 1
    ent.step(_corrector(oc.ENTREGAR))
    assert ent.resultado('x')['fin'] == 'entregado' and ent.resultado('x')['en_norma']


def test_114_rf178_solo_se_ofrece_lo_que_puede_corregir_ese_fallo():
    """114:RF-178: ante un fichero dañado no se ofrecen transformadores; con la causa a la vista, solo lo suyo."""
    ent = _hasta_el_fallo(oe.Encargo('conversion', 'txt', fallos={'convertir': 'entrada_danada'}))

    def ofrece():
        return {oe.ACCIONES_CORRECTOR[i] for i in np.flatnonzero(ent.observaciones()[oe.CORRECTOR]['action_mask'])}
    assert ofrece() == {'reintentar', 'pedir_fichero', 'proponer_arreglo', oc.DIAGNOSTICAR}
    ent.step(_corrector(oc.DIAGNOSTICAR))
    assert ofrece() == {'pedir_fichero'}


@pytest.mark.parametrize('clase', CLASES_FUENTE)
def test_114_rf179_el_simulador_usa_las_puertas_del_conversor(clase):
    """114:RF-179: sin la fuente cargada no se convierte, y la secuencia del conversor llega al final con cada fuente."""
    ent = oe.EntornoOperacion(encargo=oe.Encargo('calibracion', clase))
    obs, _ = ent.reset(seed=1)
    ofrecidas = {oe.ACCIONES_OPERADOR[i][0] for i in np.flatnonzero(obs[oe.OPERADOR]['action_mask'])}
    assert 'asignar_entrada' in ofrecidas and not {'convertir', 'calibrar', 'pide'} & ofrecidas
    ep = _jugar(ent, oe.regla(ent, diagnostica=False))
    assert ep.resultado['fin'] == 'terminado' and set(oc.plan_de('calibracion')) <= ent.hechos


def test_114_rf179_lo_hecho_no_se_vuelve_a_ofrecer():
    """114:RF-179, 028:RF-47: ninguna acción repite un trabajo del encargo, con cualquier política."""
    ent, rng = oe.EntornoOperacion(), np.random.default_rng(3)
    for s in range(15):
        ep = _jugar(ent, lambda _a, _o, m: int(rng.choice(np.flatnonzero(m))), semilla=s)
        assert ep.resultado['repetidos'] == 0


def test_114_rf179_los_actores_no_ven_la_causa_hasta_que_diagnostican():
    """114:RF-179: dos fallos con el mismo síntoma se ven iguales; diagnosticar los separa y el crítico los distingue."""
    vistos = [_hasta_el_fallo(oe.Encargo('conversion', 'txt', fallos={'convertir': c}))
              for c in ('trabajo_interrumpido', 'error_de_codigo')]
    a, b = (e.observaciones()[oe.CORRECTOR]['observation'] for e in vistos)
    assert np.array_equal(a, b) and not np.array_equal(vistos[0].state(), vistos[1].state())
    a, b = (e.step(_corrector(oc.DIAGNOSTICAR))[0][oe.CORRECTOR]['observation'] for e in vistos)
    assert not np.array_equal(a, b)


def test_114_rf181_lo_reservado_no_se_entrena_y_el_examen_siempre_lo_lleva():
    """114:RF-181: ningún encargo de entrenamiento lleva una combinación reservada; cada uno de examen, al menos una."""
    p = oe.ParametrosOperacion()

    def reservadas(e):
        return [c for t, c in e.fallos.items() if oc.reservada(e.entregable, e.clase, c)]
    rng = np.random.default_rng(5)
    assert not any(reservadas(oe.sortear_encargo(rng, p)) for _ in range(400))
    assert all(reservadas(oe.sortear_encargo(rng, p, examen=True)) for _ in range(100))
    with pytest.raises(ValueError, match='reservados'):
        oe.demostraciones(oe.EntornoOperacion(examen=True), range(2), descuento=0.99)


def test_114_rf182_la_recompensa_premia_terminar_y_cobra_lo_que_sobra():
    """114:RF-182: terminar bien vale; una corrección que no resuelve y una tarea ajena restan."""
    def retorno(fallos, elegir):
        ent = oe.EntornoOperacion(encargo=oe.Encargo('conversion', 'txt', fallos=fallos))
        return sum(x['recompensa'] for x in _jugar(ent, elegir(ent)).pasos)
    limpio = retorno({}, lambda e: oe.regla(e, diagnostica=False))
    con_error = {'convertir': 'error_de_codigo'}
    diagnostica = retorno(con_error, lambda e: oe.regla(e, diagnostica=True))
    prueba_todo = retorno(con_error, lambda e: oe.regla(e, diagnostica=False))
    assert limpio > diagnostica > prueba_todo > 0
    with pytest.raises(ValueError, match='no opera'):
        oe.ParametrosOperacion(duraciones={'otro': 3.0})


TRABAJOS = [
    {'id': 'a1', 'kind': 'convert', 'status': 'done', 'workspace_id': 'E1', 'duracion_s': 10.0, 'error': None,
     'parametros': {'alimentadores': ['ALIM_SECRETO']}},
    {'id': 'a2', 'kind': 'estudios', 'status': 'failed', 'workspace_id': 'E1', 'duracion_s': 4.0,
     'error': 'El flujo de ALIM_SECRETO no converge en su máxima'},
    {'id': 'a3', 'kind': 'colab_preparar', 'status': 'done', 'workspace_id': 'E1', 'duracion_s': 4.0},
]


def test_114_rf183_los_datos_salen_sin_nombres(tmp_path):
    """114:RF-183: del registro de trabajos salen módulo, estado, síntoma y segundos; una línea cortada no estorba."""
    registro = tmp_path / 'terminados.jsonl'
    registro.write_text('\n'.join(map(json.dumps, TRABAJOS)) + '\n{"id": "a4", "ki', encoding='utf-8')
    r = op.preparar(registro, tmp_path / 'datos')
    assert (r['trabajos'], r['fallidos']) == (2, 1) and r['duraciones'] == {'conversion': {'mediana_s': 10.0, 'trabajos': 1}}
    texto = ''.join(f.read_text(encoding='utf-8') for f in (tmp_path / 'datos').iterdir())
    assert 'SECRETO' not in texto and 'E1' not in texto and '"no_converge"' in texto
    assert op.parametros_de_carpeta(tmp_path / 'datos').duraciones == {'conversion': 10.0}
    with pytest.raises(op.OperacionError):
        op.preparar(tmp_path / 'no_existe.jsonl', tmp_path / 'otra')


@pytest.mark.parametrize('error, sintoma', [
    ('El flujo no converge', 'no_converge'), ('La red importada no converge', 'red_no_converge_al_importar'),
    ('DIgSILENT está ocupado por otro trabajo', 'digsilent_ocupado'), ('KeyError: 3', 'trabajo_fallido'),
    ('', 'trabajo_fallido')])
def test_114_rf185_el_sintoma_de_un_error_real(error, sintoma):
    """114:RF-185: el error de un trabajo real se lee como uno de los síntomas del simulador."""
    assert oc.sintoma_de(error) == sintoma


@pytest.fixture(scope='module')
def politica(tmp_path_factory):
    """Una política corta: lo justo para guardar, abrir y examinar; no se le pide que gane."""
    pytest.importorskip('torch')
    carpeta = tmp_path_factory.mktemp('operacion') / 'modelo'
    cfg = replace(op.CONFIG, episodios=12, evaluar_cada=6, lote=64, inicio=64, ocultas=16)
    r = op.entrenar(oe.ParametrosOperacion(duraciones={'conversion': 5.0}), cfg, carpeta, encargos=5,
                    metricas=carpeta.parent / 'metricas.csv')
    return carpeta, r


def test_114_rf180_la_politica_se_entrena_se_guarda_y_se_abre(politica):
    """114:RF-180: dos agentes con su red cada uno, las métricas por episodio y la huella de lo que aprendió."""
    carpeta, r = politica
    agente, manifiesto = op.cargar(carpeta)
    assert set(agente.dims) == {oe.OPERADOR, oe.CORRECTOR} and r['episodios'] == 12
    assert manifiesto['parametros']['duraciones'] == {'conversion': 5.0} and manifiesto['validacion']['encargos'] == 5
    assert len((carpeta.parent / 'metricas.csv').read_text(encoding='utf-8').splitlines()) == 13
    # Las semillas de entrenar, elegir, demostrar y examinar no se cruzan con el techo de episodios de Colab.
    series = sorted((op.SEMILLAS_EXAMEN, op.SEMILLAS_VALIDACION, op.SEMILLAS_DEMOSTRACION))
    assert series[0] > 100_000 and min(np.diff(series)) > 100_000


def test_114_rf180_las_demostraciones_van_en_cada_lote_y_solo_si_se_piden(monkeypatch):
    """114:RF-180: con ``parte_previas`` la mitad de cada lote son demostraciones; las obras, que no la piden, entrenan
    como antes."""
    pytest.importorskip('torch')
    from convertersmartgrid.adaptadores import masac_politica as mp

    vistos: list[tuple[bool, int, int]] = []
    de_verdad = mp.MASAC.actualizar

    def espia(self, nivel, lote, *, imitar=False):
        vistos.append((imitar, sum(bool(t.get('previa')) for t in lote), len(lote)))
        return de_verdad(self, nivel, lote, imitar=imitar)
    monkeypatch.setattr(mp.MASAC, 'actualizar', espia)
    ent = oe.EntornoOperacion()
    previas = oe.demostraciones(ent, range(op.SEMILLAS_DEMOSTRACION, op.SEMILLAS_DEMOSTRACION + 6), descuento=0.99)
    cfg = mp.ConfigMASAC(episodios=2, lote=16, inicio=1, ocultas=8, escalar_recompensa=False)
    mp.entrenar_masac(ent, replace(cfg, calentamiento=2, parte_previas=0.5, peso_imitacion=0.02), previas=previas)
    assert [x[0] for x in vistos[:4]] == [True] * 4 and not vistos[-1][0]
    assert all(previas_ == round(n * 0.5) for _i, previas_, n in vistos)
    vistos.clear()
    mp.entrenar_masac(ent, cfg, previas=previas)
    assert vistos and not any(i or k for i, k, _n in vistos)


def test_114_rf184_la_puerta_compara_en_los_mismos_encargos_y_dice_por_que_no(politica, monkeypatch):
    """114:RF-184: una política sin aprender no pasa y dice contra quién pierde; la regla que diagnostica sí gana a la
    secuencia; con otras tareas o fallos que los de hoy no se examina."""
    carpeta, _ = politica
    r = op.examinar(carpeta, encargos=25)
    assert r['pasa'] is False and any('secuencia' in m or 'encargos' in m for m in r['motivos'])
    assert r['secuencia']['exito'] == r['diagnostica_antes']['exito'] == 1.0 and 'retornos' not in r['agente']
    monkeypatch.setattr(oe, 'politica', lambda ent, _a: oe.regla(ent, diagnostica=True))
    r = op.examinar(carpeta, encargos=60)
    assert r['pasa'] is True and r['supera_a_diagnosticar_antes'] is False
    monkeypatch.setattr(oc, 'huella_de_operacion', lambda: 'otra')
    with pytest.raises(op.OperacionError, match='volver a entrenarla'):
        op.examinar(carpeta)


def test_114_rf185_la_situacion_de_un_espacio_sale_de_sus_trabajos():
    """114:RF-185: lo hecho da por hechas sus dependencias; un fallo cuenta hasta que el mismo módulo sale bien."""
    s = op.situacion(TRABAJOS, 'informes')
    assert s['hechos'] == ['conversion'] and s['fallo']['modulo'] == 'estudios' and s['fallo']['sintoma'] == 'no_converge'
    s = op.situacion([*TRABAJOS, {**TRABAJOS[1], 'status': 'done', 'error': None}], 'informes')
    assert s['fallo'] is None and set(oc.plan_de('estudios')) == set(s['hechos']) and s['pendientes'] == ['informes']
    assert op.situacion(TRABAJOS, 'conversion')['pendientes'] == []


def test_114_rf185_propone_un_paso_posible_y_dice_si_pide_permiso(politica):
    """114:RF-185: propone una acción de las que sus puertas dejan, con lo de hoy al lado; tras un fallo, corrige."""
    carpeta, _ = politica
    r = op.proponer(carpeta, entregable='conversion', clase='txt', asignadas=('red', 'loads', 'equipment'), cargada=True,
                    situacion_={'hechos': [], 'pendientes': ['conversion'], 'fallo': None})
    assert r['agente'] == oe.OPERADOR and r['accion'] != 'cargar_fuente' and r['texto'] and r['hoy']
    r = op.proponer(carpeta, entregable='estudios', clase='txt', situacion_=op.situacion(TRABAJOS, 'estudios'))
    assert r['agente'] == oe.CORRECTOR and r['accion'] in oc.ACCIONES_CORRECTOR and r['accion'] != oc.ENTREGAR
    with pytest.raises(op.OperacionError, match='VNR'):
        op.proponer(carpeta, entregable='vnr', clase='txt', situacion_=op.situacion([], 'vnr'))
    calibrar = oe.ACCIONES_OPERADOR.index(('calibrar', ''))
    assert op.describir(oe.OPERADOR, calibrar)['pide_permiso'] is True
    assert op.describir(oe.CORRECTOR, oe.ACCIONES_CORRECTOR.index('proponer_arreglo'))['pide_permiso'] is True
    assert op.describir(oe.CORRECTOR, oe.ACCIONES_CORRECTOR.index('reintentar')) == {
        'accion': 'reintentar', 'tarea': 'repetir_trabajo', 'texto': 'Repetir el trabajo cortado, que retoma lo hecho.',
        'pide_permiso': False}


def test_114_rf185_el_marcador_cuenta_los_pasos_que_se_hicieron_despues():
    """114:RF-185: acierta si lo primero que se hizo bien después en su espacio fue lo que propuso."""
    propuestas = [{'espacio': 'E1', 'modulo': 'conversion', 'ya_terminados': 0},
                  {'espacio': 'E1', 'modulo': 'calibracion', 'ya_terminados': 0},
                  {'espacio': 'E1', 'modulo': 'pide', 'ya_terminados': 3}, {'espacio': 'E2', 'modulo': 'pide'}]
    assert op.marcador(propuestas, TRABAJOS) == {'comparadas': 2, 'aciertos': 1}


def test_113_rf187_la_familia_esta_en_colab_el_panel_y_la_puerta(tmp_path):
    """113:RF-187: la orden de Colab la acepta la herramienta, con los ajustes de la GPU grande, y el paquete sale."""
    from convertersmartgrid.aplicacion import criterios_reentreno, entrenamiento_remoto as er
    from convertersmartgrid.presentacion.web import entrenar_colab

    orden = er.orden_de_entrenamiento('masac_operacion', datos='D', salida='S', semilla=12)
    assert orden.startswith('tools/agente_operacion.py entrenar ') and '--dispositivo cuda' in orden
    assert 'masac_operacion' in criterios_reentreno.CRITERIOS and 'masac_operacion' in entrenar_colab.TITULOS
    registro = tmp_path / 'terminados.jsonl'
    registro.write_text('\n'.join(map(json.dumps, TRABAJOS)), encoding='utf-8')
    op.preparar(registro, tmp_path / 'datos')
    m = er.preparar_paquete(tmp_path / 'datos', familia='masac_operacion', revision='a' * 40, repositorio='x/y',
                            destino=tmp_path / 'drive')
    assert {f['ruta'] for f in m['ficheros']} == {'operacion.json', 'trabajos.jsonl'}
    assert er.ejemplos_de(tmp_path / 'datos') == 2
