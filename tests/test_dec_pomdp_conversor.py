"""Spec 114, RF-150 a RF-156, y spec 116, RF-54 a RF-56: el conversor como Dec-POMDP, extraído del código, y sus
episodios desde los registros de la web. Los registros de las pruebas son inventados."""
from __future__ import annotations

import importlib
import importlib.util
import json
from functools import cache
from pathlib import Path

import pytest

from convertersmartgrid.dominio import dec_pomdp_conversor as dp
from convertersmartgrid.dominio import episodios_conversor as ec
from convertersmartgrid.dominio.contratos_modulos import MODULOS

RAIZ = Path(__file__).resolve().parents[1]


@cache
def _herramienta():
    spec = importlib.util.spec_from_file_location('generar_dec_pomdp', RAIZ / 'tools' / 'generar_dec_pomdp.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@cache
def _extraido():
    return _herramienta().extraer(RAIZ)


@cache
def _tupla():
    return _herramienta().tupla_y_problemas(RAIZ)


def _comprobar(t, **cambios):
    e = {**_extraido(), **cambios}
    return dp.comprobar(t, tipos_web=e['tipos_web'], peticiones_web=e['peticiones'], motores=e['motores'],
                        modeladas=e['modeladas'], origenes_correccion=e['origenes_correccion'],
                        campos_norma=e['campos_norma'], funciones_oraculo=e['funciones_oraculo'])


def test_rf150_agentes_de_modulo_con_macroacciones_y_de_operacion_con_primitivas():
    """114:RF-150 — un agente de módulo por módulo de los contratos, con sus tipos de trabajo como macroacciones; los
    cuatro de operación con sus primitivas; las transiciones son las dependencias declaradas."""
    t, _ = _tupla()
    modulo = [a for a in t.agentes if a.nivel == 'modulo']
    assert [a.nombre for a in modulo] == [m.nombre for m in MODULOS]
    assert all(set(m.tipos) <= set(t.agente(m.nombre).acciones) for m in MODULOS)
    assert {a.nombre for a in t.agentes if a.nivel == 'operacion'} == {'digsilent', 'oraculo', 'motor_abierto',
                                                                       'corrector'}
    pf = t.agente('digsilent').acciones
    assert 'ejecutar:ComLdf' in pf and 'activar:Activate' in pf and 'modificar:SetStudyTime' in pf
    assert 'modificar:iopt_at' in pf and 'GetContents' in t.agente('digsilent').observa
    assert ('conversion', 'importacion') in t.transiciones and ('calibracion', 'obras') not in t.transiciones
    assert 'digsilent' in t.agente('obras').delega_en and 'oraculo' in t.agente('obras').delega_en


def test_rf151_la_tupla_casa_con_el_codigo_y_falla_si_un_guion_gana_una_operacion():
    """114:RF-151 — con el código de hoy, ningún desfase; un método nuevo de DIgSILENT en un guion, un tipo de trabajo
    nuevo, una petición sin agente o un motor nuevo hacen fallar la comprobación."""
    t, problemas = _tupla()
    assert problemas == []
    e = _extraido()
    con_nuevo = dp.construir(metodos_pf=e['metodos_pf'] | {'SetMagicLever'}, clases_pf=e['clases_pf'] | {'ComNuevo'},
                             motores=e['motores'], modeladas=e['modeladas'], peticiones=e['peticiones'])
    p = _comprobar(con_nuevo)
    assert 'método de DIgSILENT sin clase en la tupla: SetMagicLever' in p
    assert 'clase de comando de DIgSILENT sin acción: ComNuevo' in p
    p = _comprobar(t, tipos_web=e['tipos_web'] | {'tipo_inventado'}, motores=e['motores'] | {'motor_x'},
                   peticiones=e['peticiones'] | {'PeticionInventada': 'operador'})
    assert {'tipo de trabajo de la web sin macroacción: tipo_inventado', 'motor abierto sin acción: motor_x',
            'petición de la API sin agente: PeticionInventada'} <= set(p)
    # Cada petición de la API está en la tupla, con un agente que existe.
    assert set(t.peticiones) == set(e['peticiones']) and len(t.peticiones) > 50
    assert 'obras' in set(t.peticiones.values())


def test_rf152_los_fallos_son_estados_con_su_correccion():
    """114:RF-152 — cada fallo se observa y lo corrigen acciones que existen; una que no existe se dice."""
    t, _ = _tupla()
    nombres = {f.nombre for f in t.fallos}
    assert {'no_converge', 'transformador_impide_converger', 'regulador_invertido', 'tomas_apagadas',
            'variacion_inactiva', 'hora_anterior_a_la_etapa', 'tension_indefinida', 'barra_a_cero'} <= nombres
    assert set(t.agente('corrector').observa) == nombres
    roto = dp.Tupla(t.agentes, t.transiciones, t.peticiones,
                    fallos=(dp.Fallo('x', 'y', ('corrector:inexistente',), 'z'),), extra=t.extra)
    assert 'fallo x corregido por una acción que no existe: corrector:inexistente' in _comprobar(roto)


def test_rf153_la_norma_como_restricciones_y_la_recompensa_del_codigo():
    """114:RF-153 — los C_k son campos de ``escalera_optima.Parametros``; los términos con código existen; los que no,
    quedan pendientes sin peso."""
    from dataclasses import fields

    from convertersmartgrid.aplicacion.escalera_optima import Parametros
    campos = {f.name for f in fields(Parametros)}
    assert all(r.campo in campos for r in dp.RESTRICCIONES)
    for termino in dp.TERMINOS:
        if termino.en_codigo is None:
            continue
        modulo, funcion = termino.en_codigo.split(' ')[0].rsplit('.', 1)
        paquete = ('convertersmartgrid.dominio.' if modulo == 'recompensa_vectorial'
                   else 'convertersmartgrid.adaptadores.')
        assert hasattr(importlib.import_module(paquete + modulo), funcion), termino
    pendientes = {x.nombre for x in dp.TERMINOS if x.en_codigo is None}
    assert pendientes == set(), 'los tres de medir en DIgSILENT los da coordinacion_agentes.costo_de_medir'
    assert {x.nombre for x in dp.TERMINOS} >= set(dp.COMPONENTES)
    p = _comprobar(dp.Tupla(_tupla()[0].agentes, (), _tupla()[0].peticiones,
                            restricciones=(dp.Restriccion('inventada', 'campo_que_no_hay', '≤', ''),),
                            extra=_tupla()[0].extra))
    assert 'restricción con un campo que la escalera no tiene: campo_que_no_hay' in p


def test_rf154_familias_de_apoyo_que_consultan_agentes_que_existen():
    """114:RF-154 — cada familia con sus entradas y salidas, consultada por agentes de la tupla."""
    t, _ = _tupla()
    nombres = {a.nombre for a in t.agentes}
    assert {f.nombre for f in t.familias} == {'oraculo_pinn', 'pronostico', 'rag_llm', 'gnn'}
    assert all(f.entradas and f.salidas and set(f.consultan) <= nombres for f in t.familias)


def test_rf155_pit_estudios_y_transferencias_en_la_tupla():
    """114:RF-155 — el PIT, los estudios eléctricos y las transferencias, con su módulo y su macroacción."""
    t, _ = _tupla()
    assert 'pit_expediente' in t.agente('pit').acciones and 'pit_f100' in t.agente('pit').acciones
    assert 'estudios' in t.agente('estudios').acciones and 'transferencia' in t.agente('obras').acciones
    assert 'ejecutar:ComTransfer' in t.agente('digsilent').acciones
    assert 'evaluar:maniobra' in t.agente('oraculo').acciones
    assert 'transferencias_con_oraculo' in t.agente('oraculo').acciones


def test_rf156_el_documento_es_el_que_sale_del_codigo():
    """114:RF-156 — ``docs/DEC_POMDP_CONVERSOR.md`` está al día, lleva la tupla y cada fuente con su enlace."""
    assert _herramienta().main(['--comprobar']) == 0
    texto = (RAIZ / 'docs' / 'DEC_POMDP_CONVERSOR.md').read_text(encoding='utf-8')
    assert '\\langle I, S' in texto and '**pendiente**' not in texto
    assert all(u in texto for _n, u, _q in dp.FUENTES)


def _alias(texto: str) -> str:
    return 'N_' + str(abs(hash(texto)) % 10**6)


EMP = 'EMP_0123456789'


def test_rf54_una_corrida_y_un_estudio_son_episodios():
    """116:RF-54 — una corrida de la web es un paso de su agente de módulo; un estudio, un paso de «estudios» con lo
    decidido como acción y la recompensa pendiente."""
    e, p = ec.episodio_de_trabajo({'id': 'j1', 'kind': 'transferencia', 'status': 'no_converge',
                                   'parametros': {'alimentador': 'NORTE01'}, 'salidas': ['salida/x.json']},
                                  empresa=EMP, particion='entrenamiento', alias=_alias)
    assert e['agente'] == 'obras' and e['marca'] == 'medido_digsilent' and p['recompensa'] == -1.0
    assert json.loads(p['accion'])['macroaccion'] == 'transferencia' and p['hecho'] == 1
    with pytest.raises(ec.EpisodioError, match='ningún módulo'):
        ec.episodio_de_trabajo({'kind': 'no_existe'}, empresa=EMP, particion='entrenamiento', alias=_alias)
    e, p = ec.episodio_de_estudio({'fuente': 'obras', 'espacio': 'e1', 'documento': 'Informe', 'seccion': '4',
                                   'datos': {'factible': True, 'tension_min_pu': 0.96, 'alimentador': 'NORTE01'}},
                                  empresa=EMP, particion='validacion', alias=_alias)
    assert e['tarea'] == 'estudio_electrico' and e['marca'] == 'elaborado_conversor'
    assert json.loads(p['accion']) == {'factible': True} and p['recompensa'] is None
    assert 'recompensa' in p['faltantes']


def test_rf55_variantes_y_correcciones_con_su_marca():
    """116:RF-55 — una maniobra medida es una transferencia con la recompensa de DIgSILENT y el acierto del oráculo;
    una corrección del oráculo lleva su marca y una de DIgSILENT la suya."""
    e, p = ec.episodio_de_variante({'sistema': 'S1', 'grupo': 'NORTE01', 'tipo': 'maniobra', 'cumple': True,
                                    'rasgos': {'oraculo_cumple': 0.0, 'tension_min_pu': 0.951}},
                                   empresa=EMP, particion='entrenamiento', alias=_alias)
    assert e['tarea'] == 'transferencia' and e['marca'] == 'medido_digsilent' and p['recompensa'] == 1.0
    assert json.loads(p['recompensa_terminos'])['oraculo_acierta'] is False
    for origen, marca in (('oraculo', 'oraculo'), ('digsilent', 'medido_digsilent')):
        e, p = ec.episodio_de_correccion({'origen': origen, 'alimentador': 'NORTE01', 'antes': {'estado': 'NO_CONVERGE'},
                                          'correccion': {'tipo': 'transformador'}, 'convergio': True},
                                         empresa=EMP, particion='entrenamiento', alias=_alias)
        assert e['marca'] == marca and e['agente'] == 'corrector' and p['recompensa'] == 1.0
    with pytest.raises(ec.EpisodioError, match='cumple'):
        ec.episodio_de_variante({'grupo': 'X'}, empresa=EMP, particion='entrenamiento', alias=_alias)


def test_rf56_sin_nombres_y_con_las_fuentes_declaradas():
    """116:RF-56 — ningún nombre de la red sale en un episodio; las filas pasan la calidad del dataset; las fuentes
    sin registros en disco están declaradas."""
    from convertersmartgrid.aplicacion import calidad_dataset as cd
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    e, p = ec.episodio_de_variante({'sistema': 'SISTEMA SUR', 'grupo': 'NORTE01', 'tipo': 'terna', 'cumple': False,
                                    'obras': ['ElmLne:NORTE01_T12'], 'rasgos': {'oraculo_cumple': 1}},
                                   empresa=EMP, particion='entrenamiento', alias=_alias)
    assert 'NORTE01' not in json.dumps([e, p]) and 'SUR' not in json.dumps([e, p])
    assert json.loads(p['accion'])['tipo'] == 'terna'
    _limpias, cuarentena = cd.limpiar({'episodios': [e], 'pasos': [p]}, {t: dr.CAMPOS[t] for t in ('episodios', 'pasos')})
    assert cuarentena == []
    estados = ' '.join(f.estado for f in ec.FUENTES_DE_EPISODIOS)
    assert estados.count('con lector') == len(ec.FUENTES_DE_EPISODIOS) and 'falta' not in estados


def test_114_rf153_lo_que_cuesta_medir_en_digsilent_penaliza_y_no_se_inventa():
    """114:RF-153 — los flujos, los repetidos y el tiempo, en presupuestos del perfil; repetir cuesta más que no repetir, y
    sin tiempo o sin presupuesto no hay penalidad."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import costo_de_medir
    from convertersmartgrid.aplicacion.tiempos_etapa import Cronometro

    una = costo_de_medir([{'nombre': 'a'}, {'nombre': 'b'}, {'nombre': 'c', 'no_aplicada': True}], 60.0, 600.0)
    assert (una['flujos_digsilent'], una['medir_dos_veces'], una['penalidad']) == (2, 0, 0.1)
    dos = costo_de_medir([{'nombre': 'a'}, {'nombre': 'a'}], 60.0, 600.0)
    assert dos['medir_dos_veces'] == 1 and dos['penalidad'] > una['penalidad']
    assert costo_de_medir([{'nombre': 'a'}], None, 600.0)['penalidad'] is None
    assert costo_de_medir([{'nombre': 'a'}], 60.0, None)['penalidad'] is None
    reloj = Cronometro()
    reloj.anotar('DIgSILENT escalera_evaluar', 30.0, 'F1')
    reloj.anotar('oráculo', 99.0, 'F1')
    assert reloj.de_digsilent() == {'F1': 30.0}


def test_116_rf54_rf55_los_trabajos_y_las_correcciones_de_la_web_llegan_a_los_pasos(tmp_path, monkeypatch):
    """116:RF-54, 116:RF-55 — un trabajo terminado deja su línea en disco y el dataset la lleva a ``pasos`` con las
    correcciones de la calibración; leer dos veces lo mismo no lo duplica."""
    from types import SimpleNamespace

    from apoyo import cargar_herramienta
    from convertersmartgrid.dominio.runtime_paths import junto_a_espacios
    from convertersmartgrid.presentacion.web import agente_sombra, jobs

    espacios = tmp_path / 'espacios'
    salida = espacios / 'w1' / 'salida'
    salida.mkdir(parents=True)
    gestor = jobs.JobManager(lambda *a: None, diario=junto_a_espacios(espacios, '_trabajos'))
    try:
        j = gestor.submit('w1', 'ajuste_aplicar', 'Calibración', lambda ctx: {'report': 'ajuste_x.json', 'nota': 'sin más'})
        for _ in range(200):
            if (junto_a_espacios(espacios, '_trabajos') / jobs.TRABAJOS_TERMINADOS).is_file():
                break
            __import__('time').sleep(0.02)
    finally:
        gestor.shutdown()
    fila = json.loads((junto_a_espacios(espacios, '_trabajos') / jobs.TRABAJOS_TERMINADOS).read_text(encoding='utf-8'))
    assert fila['id'] == j.id and fila['status'] == 'done' and fila['salidas'] == ['ajuste_x.json']
    demo = {'tipo': 'demostracion_convergencia', 'origen': 'digsilent', 'alimentador': 'NORTE01',
            'antes': {'estado': 'NO_CONVERGE'}, 'correccion': {'tipo': 'transformador'}, 'convergio': True}
    for _ in range(2):
        agente_sombra._correcciones_en_disco(SimpleNamespace(out_dir=salida), 'P', [demo])
    episodios, pasos = cargar_herramienta('dataset_regulatorio.py')._episodios_de_la_web(espacios, 'Empresa X', b'sal', set())
    assert sorted(e['agente'] for e in episodios) == sorted([ec.modulo_de_tipo('ajuste_aplicar'), 'corrector'])
    assert len(pasos) == 2 and 'NORTE01' not in json.dumps(pasos)
