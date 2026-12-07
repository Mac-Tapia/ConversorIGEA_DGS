"""Spec 114, T16 a T19 y T22: los agentes coordinados con el pronóstico, el oráculo, la escalera y el asistente, con las
mismas versiones."""
from __future__ import annotations

import json
import re

import numpy as np
import pytest

from convertersmartgrid.adaptadores import coordinacion_agentes as ca
from convertersmartgrid.adaptadores import proyeccion_anual
from convertersmartgrid.adaptadores.digital_twin.oraculo import ModeloRadial
from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.madrl_puerta import huella_grafo
from convertersmartgrid.adaptadores.masac_entorno import (
    EntornoAgente,
    MotorAbierto,
    ParametrosAgente,
    dimensiones_de,
    jerarquia,
    red_sintetica,
)

H = 'a' * 64
OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)


def _p(**cambios) -> ParametrosAgente:
    base = {'obras': OBRAS, 'costo_maniobra': 1.0, 'costo_perdidas_mw': 5.0, 'factor_valle': 0.4, 'paso_consigna_pu': 0.01}
    return ParametrosAgente(**{**base, **cambios})


def _juguete():
    return red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4), _p()


def _filas(alimentador: str, valores: dict[int, float], banda: float = 0.1) -> list[dict]:
    return [{'alimentador': alimentador, 'anio': a, 'p_kw': v, 'p_q05_kw': v * (1 - banda), 'p_q95_kw': v * (1 + banda)}
            for a, v in valores.items()]


def _demanda(alimentador: str = 'S0T0F0', periodo: int = 4) -> ca.ContextoDemanda:
    datos = {'filas_corto_plazo': _filas(alimentador, {1: 100.0, 2: 110.0}),
             'filas': _filas(alimentador, {3: 120.0, 4: 130.0, 5: 140.0})}
    return ca.demanda_de_proyeccion(datos, periodo, aportes=(ca.Aporte('pronostico', 'proy', H, 'prueba'),))


# ------------------------------------------------------------------ contrato de versiones
def test_114_rf53_cada_aporte_con_version_huella_y_origen(tmp_path):
    """114:RF-53 — el contrato dice qué versión de cada familia se usó, con su huella y de dónde se leyó."""
    with pytest.raises(ca.CoordinacionError, match='SHA-256'):
        ca.Aporte('pronostico', 'v1', 'abc', 'prueba')
    with pytest.raises(ca.CoordinacionError, match='familia'):
        ca.Aporte('otra', 'v1', H, 'prueba')
    with pytest.raises(ca.CoordinacionError, match='de dónde'):
        ca.Aporte('oraculo', 'v1', H, ' ')
    pron = ca.Aporte('pronostico', 'proy', H, 'proyección aceptada')
    contrato = ca.ContratoVersiones((ca.APORTE_REGLA, pron, ca.APORTE_MOTOR_ABIERTO))
    d = contrato.como_dict()
    # En el orden del director, con su huella estable y legible otra vez.
    assert list(d['aportes']) == ['pronostico', 'oraculo', 'regla']
    assert ca.ContratoVersiones.desde(d).como_dict() == d and re.fullmatch('[0-9a-f]{64}', d['huella'])
    with pytest.raises(ca.CoordinacionError, match='repetidas'):
        ca.ContratoVersiones((pron, pron))
    # La política en uso, por la huella de sus ficheros: cambiar sus pesos cambia su versión.
    carpeta = tmp_path / 'modelo'
    carpeta.mkdir()
    (carpeta / 'modelo.json').write_text(json.dumps({'origen': 'Colab 2026-12-01'}), encoding='utf-8')
    (carpeta / 'masac.pt').write_bytes(b'uno')
    a = ca.aporte_de_politica(carpeta)
    assert a.familia == 'politica' and a.version == 'Colab 2026-12-01'
    (carpeta / 'masac.pt').write_bytes(b'dos')
    assert ca.aporte_de_politica(carpeta).huella != a.huella


def test_114_rf54_versiones_distintas_o_proyeccion_de_otro_ganador_no_se_publican(tmp_path, monkeypatch):
    """114:RF-54 — dos versiones de una familia en una propuesta, o una proyección emitida con otro ganador del ciclo
    común, se dicen y la propuesta no es publicable."""
    uno = ca.ContratoVersiones((ca.Aporte('pronostico', 'v1', H, 'x'),))
    otro = ca.ContratoVersiones((ca.Aporte('pronostico', 'v2', 'b' * 64, 'x'),))
    assert ca.conflictos([uno, uno]) == []
    hallados = ca.conflictos([uno, otro])
    assert len(hallados) == 1, hallados
    conflicto = hallados[0]
    assert conflicto.startswith('pronostico: 2 versiones') and 'v1' in conflicto and 'v2' in conflicto
    pub = ca.publicable(uno, {'pronostico': True}, conjunta=True, evidencia_nativa='informe.json', otros=[otro])
    assert not pub['publicable'] and any('2 versiones' in m for m in pub['motivos'])
    assert ca.publicable(uno, {'pronostico': True}, conjunta=True, evidencia_nativa='informe.json')['publicable']
    # La proyección vigente anota con qué ganador del ciclo común se emitió; hoy se publica otro.
    (tmp_path / 'vigente.json').write_text(json.dumps({'ruta': 'p.json', 'sha256': 'c' * 64}), encoding='utf-8')
    datos = {'modelo': 'proyeccion_anual_v3', 'filas': _filas('F1', {1: 10.0, 2: 11.0}),
             'evaluacion_leida': {'ciclo_comun': {'usado': True, 'candidate_id': 'd' * 64}}}
    monkeypatch.setattr(proyeccion_anual, 'proyeccion_aceptada', lambda _c, _p: datos)
    ctx = ca.contexto_de_demanda(tmp_path, 'P', 1, ganador_publicado=lambda: {'usado': True, 'candidate_id': 'e' * 64})
    assert ctx.aportes[0].huella == 'c' * 64
    assert any('hay que volver a proyectar' in a for a in ctx.avisos)
    mismo = ca.contexto_de_demanda(tmp_path, 'P', 1, ganador_publicado=lambda: {'usado': True, 'candidate_id': 'd' * 64})
    assert not any('ganador' in a for a in mismo.avisos)


# ------------------------------------------------------------------ pronóstico y crecimiento en el entorno
def test_114_rf47_el_alimentador_ve_su_pronostico_por_anio_con_su_intervalo_y_sus_fijos():
    """114:RF-47 — la observación del alimentador lleva la demanda de cada año del pronóstico aceptado con su intervalo,
    el crecimiento de sus fijos y el año sorteado; sin pronóstico, la observación es la de siempre."""
    g, p = _juguete()
    demanda = ca.demanda_de_proyeccion(
        {'filas_corto_plazo': _filas('S0T0F0', {1: 100.0, 2: 110.0}), 'filas': _filas('S0T0F0', {3: 121.0, 4: 133.1, 5: 146.41})},
        4, crecimiento={'S0T0F0': 0.03, 'OTRO': 0.05})
    d = demanda.por_alimentador['S0T0F0']
    assert d.factores == pytest.approx((1.1, 1.21, 1.331, 1.4641)) and d.crecimiento_fijos == 0.03
    assert d.bajos[0] == pytest.approx(0.99) and d.altos[0] == pytest.approx(1.21)
    # Solo con el crecimiento de los fijos: sus años salen de su tasa, sin decir que son proyectados.
    otro = demanda.por_alimentador['OTRO']
    assert not otro.proyectada and otro.factores[1] == pytest.approx(1.05 ** 2)
    sin = EntornoAgente(g, p)
    con = EntornoAgente(g, p, demanda=demanda)
    a = 'alimentador:S0T0F0'
    assert con.dimensiones()[a.split(':')[0]][0] == sin.dimensiones()['alimentador'][0] + demanda.tam
    assert con.dimensiones() == dimensiones_de(p, demanda) and sin.dimensiones() == dimensiones_de(p)
    assert con.dimensiones()['set'] == sin.dimensiones()['set']
    obs, _ = con.reset()
    tramo = obs[a]['observation'][-demanda.tam:]
    assert tramo.tolist() == pytest.approx(demanda.vector('S0T0F0', 0, 1.0))
    assert tramo[3:7].tolist() == pytest.approx(d.factores)
    # Un pronóstico al que le falta un año del periodo no se usa a medias, y se dice.
    corto = ca.demanda_de_proyeccion({'filas': _filas('X', {1: 1.0, 2: 1.1})}, 4)
    assert 'X' not in corto.por_alimentador and any('X' in a for a in corto.avisos)
    # 105: la tasa de los fijos sale de la tendencia mensual de su máxima coincidente (o de su máxima).
    evolucion = {'totales': [{'alimentador': 'A1', 'resumen': {'tendencia': {'p_max_coincidente': 0.5, 'p_max': 9.0}}},
                             {'alimentador': 'A2', 'resumen': {'tendencia': {'p_max_coincidente': None, 'p_max': 0.25}}},
                             {'alimentador': 'A3', 'resumen': {'tendencia': {}}}]}
    assert ca.crecimiento_de_evolucion(evolucion) == pytest.approx({'A1': 0.06, 'A2': 0.03})


def test_114_rf47_los_escenarios_se_sortean_del_pronostico_y_mappo_ve_el_anio_en_sus_barras():
    """114:RF-47 — cada episodio sortea un año y un factor de su intervalo; la red de entrada no cambia, la central y
    los bancos no escalan, y el grafo del año es lo que ve MAPPO-GAT (aclaración de RF-47)."""
    g, p = _juguete()
    demanda = _demanda()
    huella = huella_grafo(g)
    zona = jerarquia(g)['alimentador:S0T0F0'].nodos
    anio2 = ca.grafo_del_anio(g, demanda, 2)
    assert huella_grafo(g) == huella and anio2['escenario_demanda'] == {'anio': 2, 'factores': {'S0T0F0': pytest.approx(1.2)}}
    for n in zona:
        antes, despues = g['nodos'][n], anio2['nodos'][n]
        if antes.get('p_mw'):
            assert despues['p_mw'] == pytest.approx(antes['p_mw'] * 1.2)
    fuera = [n for n in g['nodos'] if n not in zona]
    assert all(anio2['nodos'][n] == g['nodos'][n] for n in fuera)
    entorno = EntornoAgente(g, p, demanda=demanda, escenario=ca.escenario_de_demanda(demanda, g))
    vistos = set()
    for semilla in range(12):
        obs, _ = entorno.reset(seed=semilla)
        sorteo = entorno.grafo['escenario_demanda']
        k, f = sorteo['anio'], sorteo['factores']['S0T0F0']
        vistos.add(k)
        if k:
            d = demanda.por_alimentador['S0T0F0']
            assert d.bajos[k - 1] - 1e-9 <= f <= d.altos[k - 1] + 1e-9
        tramo = obs['alimentador:S0T0F0']['observation'][-demanda.tam:]
        assert tramo[1] == pytest.approx(k / demanda.periodo) and tramo[2] == pytest.approx(f)
    assert len(vistos) > 1 and huella_grafo(g) == huella


# ------------------------------------------------------------------ oráculo con su puerta
class _PINN:
    """Un PINN de prueba con el contrato de ``OraculoPINN``: la física del barrido como predicción."""

    def __init__(self, motivos=(), respaldo_en=(), candidate_id=None):
        self.motivos, self.respaldo_en, self.llamadas = list(motivos), set(respaldo_en), 0
        self.version, self.dominio = 'v-prueba', {'redes': ['r']}
        if candidate_id:
            self.candidate_id, self.conjunto_id = candidate_id, 'f' * 64

    def fuera_de_dominio(self, _m):
        return self.motivos

    def predecir(self, grafo):
        self.llamadas += 1
        r = ModeloRadial().predecir(grafo)
        return {**r, 'fuera_de_dominio': False, 'respaldo_fisico': self.llamadas in self.respaldo_en}


def test_114_rf48_el_pinn_mide_los_pasos_si_su_puerta_vale_para_la_red_y_si_no_el_flujo_fisico():
    """114:RF-48 — con su puerta para esta red mide el PINN del conjunto; fuera de su dominio, el flujo físico, y se dice
    por qué; un paso en que el PINN cae a la física lo cuenta el respaldo."""
    g, p = _juguete()
    evaluador, aporte, motivo = ca.elegir_evaluador(g, None, sin_pinn='no hay un PINN publicado')
    assert isinstance(evaluador, MotorAbierto) and aporte == ca.APORTE_MOTOR_ABIERTO and 'no hay' in motivo
    evaluador, aporte, motivo = ca.elegir_evaluador(g, _PINN(motivos=['red distinta de aquellas en las que se probó']))
    assert isinstance(evaluador, MotorAbierto) and 'red distinta' in motivo
    pinn = _PINN(respaldo_en={2}, candidate_id='9' * 64)
    evaluador, aporte, motivo = ca.elegir_evaluador(g, pinn)
    assert isinstance(evaluador, ca.OraculoConRespaldo) and motivo == ''
    assert aporte.huella == '9' * 64 and 'conjunto publicado' in aporte.origen
    entorno = EntornoAgente(g, p, evaluador=evaluador)
    entorno.reset()
    assert evaluador.usos['pinn'] >= 1 and evaluador.usos['respaldo'] == 1
    assert entorno.estado.motor.startswith('pinn') or 'respaldo del PINN' in entorno.estado.motor
    # Un PINN promovido fuera de un conjunto de la 050 se usa, pero se dice que no es del conjunto.
    assert 'fuera de un conjunto' in ca.aporte_del_pinn(_PINN()).origen
    # Lo que no coincide con DIgSILENT vuelve al PINN como dato.
    r = ca.discrepancias({'A': 1.0, 'B': 0.97, 'C': 1.01}, {'A': 1.0, 'B': 0.95, 'Z': 1.0}, tolerancia_pu=0.01)
    assert r['barras'] == 2 and r['fuera'] == [{'barra': 'B', 'oraculo': 0.97, 'digsilent': 0.95}]
    with pytest.raises(ca.CoordinacionError):
        ca.discrepancias({'A': 1.0}, {'B': 1.0}, tolerancia_pu=0.01)


# ------------------------------------------------------------------ episodios de la escalera
def _contexto_nativo(fuente='vnr', huella_fuente='1' * 64):
    return {'context_sha256': '2' * 64, 'source': {'source_mode': fuente, 'source_fingerprint': huella_fuente}}


def _resultado():
    con_obra = {'alimentador': 'F1', 'elegida': 'Bancos 2', 'huella_eleccion': 'h1',
                'tabla': [{'nombre': 'Bancos 1', 'factible': False, 'motivo': 'subtensión', 'costo_anual': 10.0},
                          {'nombre': 'Bancos 2', 'factible': True, 'costo_anual': 20.0, 'inversion': 100.0}],
                'alternativas': [{'nombre': 'Bancos 2', 'costo_anual': 20.0, 'inversion': 100.0, 'anios': 4}],
                'obras_elegida': [{'clase': 'condensador', 'barra': 'N5'}]}
    return {'anio_casos': 2026, 'alimentadores': [con_obra, {'alimentador': 'F2', 'ya_cumple': True, 'tabla': []}]}


def test_114_rf45_un_episodio_por_alimentador_con_su_procedencia_y_sin_mezclar_fuentes(tmp_path):
    """114:RF-45 — cada alimentador de la escalera deja su episodio, con obra o sin ella: su red por huella, la demanda
    calibrada y su pronóstico, las variantes que midió DIgSILENT, la elegida con sus años y las correcciones, con la
    procedencia de la 050 y separado por fuente y distribuidora."""
    almacen = ca.AlmacenEpisodios(tmp_path)
    red = red_sintetica(3, sistemas=1, sets=1, alimentadores=1, barras=5)
    ofrecidas = {'F1': [{'nombre': 'Bancos 1', 'costo_base': 5.0, 'escalones': ['bancos'],
                         'obras': [{'clase': 'condensador', 'barra': 'N4'}]}]}
    r = ca.episodios_de_escalera(_resultado(), almacen, proyecto='P', contexto_nativo=_contexto_nativo(), empresa='',
                                 fase='aplicacion', ofrecidas=ofrecidas, grafo_de=lambda f: red if f == 'F1' else None,
                                 objetivos={'F1': {'kw': 900.0, 'medidor': 'M1'}}, demanda=_demanda('F1'),
                                 correcciones_de=lambda f: [{'id': 'x', 'estado': 'deshecha'}] if f == 'F1' else [])
    assert r['guardados'] == ['F1', 'F2'] and r['repetidos'] == [] and 'F2' in r['avisos'][0]
    episodios = {e['alimentador']: e for e in almacen.episodios(tipo='obras')}
    f1, f2 = episodios['F1'], episodios['F2']
    assert f1['resultado'] == 'con_obra' and f2['resultado'] == 'ya_cumple'
    assert f1['elegida']['nombre'] == 'Bancos 2' and f1['elegida']['anios'] == 4 and f1['elegida']['costo_anual'] == 20.0
    assert [v['nombre'] for v in f1['medidas']['variantes']] == ['Bancos 1', 'Bancos 2']
    assert f1['medidas']['ofrecidas'][0]['clases'] == ['condensador'] and f1['medidas']['ofrecidas'][0]['barras'] == ['N4']
    assert f1['estado']['demanda_calibrada'] == {'kw': 900.0, 'medidor': 'M1'}
    assert f1['estado']['pronostico']['factores'] == pytest.approx([1.1, 1.2, 1.3, 1.4])
    assert (tmp_path / 'grafos' / f"{f1['estado']['grafo']}.json").is_file() and f2['estado']['grafo'] is None
    assert f1['correcciones'] == [{'id': 'x', 'estado': 'deshecha'}]
    proc = f1['procedencia']
    assert proc['etiqueta'] == 'motor_nativo' and proc['origen'] == 'simulado_nativo'
    assert re.fullmatch('[0-9a-f]{64}', proc['observacion_id']) and proc['fuente_hash'] == '1' * 64
    # Sin la empresa del perfil, la huella de la fuente separa: una por fichero.
    assert (tmp_path / 'vnr' / f"fuente_{'1' * 16}.jsonl").is_file()
    # La misma medida en otra llamada del mismo trabajo no es una etiqueta nueva.
    otra = ca.episodios_de_escalera(_resultado(), almacen, proyecto='P', contexto_nativo=_contexto_nativo(),
                                    empresa='', fase='aplicacion')
    assert otra['repetidos'] == ['F1', 'F2'] and len(almacen.episodios()) == 2
    # Otra fuente (de otra empresa) va a su propio fichero, nunca al mismo.
    ca.episodios_de_escalera(_resultado(), almacen, proyecto='P', contexto_nativo=_contexto_nativo('txt', '3' * 64),
                             empresa='EMPB', fase='evaluacion')
    assert (tmp_path / 'txt' / 'EMPB.jsonl').is_file() and len(almacen.episodios()) == 4
    with pytest.raises(ca.CoordinacionError, match='contexto firmado'):
        ca.episodios_de_escalera(_resultado(), almacen, proyecto='P', contexto_nativo={}, empresa='E', fase='aplicacion')


# ------------------------------------------------------------------ la política ordena la escalera
def _variantes():
    return [{'nombre': n, 'costo_base': c, 'escalones': ['bancos'], 'obras': [{'clase': 'condensador', 'barra': b}]}
            for n, c, b in (('A', 1, 'N1'), ('B', 2, 'N2'), ('C', 3, 'N3'), ('D', 4, 'N4'), ('E', 5, 'N5'), ('F', 6, 'N6'))]


MEDIDAS = {'A': {'factible': False}, 'B': {'factible': False}, 'C': {'factible': True, 'costo_anual': 30.0},
           'D': {'factible': True, 'costo_anual': 40.0}, 'E': {'factible': True, 'costo_anual': 50.0},
           'F': {'factible': True, 'costo_anual': 60.0}}


def test_114_rf46_la_politica_ordena_la_escalera_y_la_puerta_mide_el_ahorro_sin_cambiar_la_obra():
    """114:RF-46 — DIgSILENT confirma primero lo que la política da por solución; la escalera decide y la puerta solo
    pasa si la obra elegida es la misma, contando las variantes que se ahorran."""
    acierta = ca.puntuar_por_propuesta(['alimentador:F1:banco:N3', 'alimentador:F1:banco:N4', 'alimentador:F1:banco:N5'])
    r = ca.puerta_del_orden(_variantes(), MEDIDAS, acierta)
    assert r['pasa'] and r['misma_obra'] and r['elegida'] == r['elegida_politica'] == 'C'
    assert (r['medidas_escalera'], r['medidas_politica'], r['ahorro_variantes']) == (5, 3, 2)
    assert r['orden_politica'][:3] == ['C', 'D', 'E']
    # Una política que salta la más barata que cumple cambia la obra: no pasa.
    yerra = ca.puntuar_por_propuesta(['alimentador:F1:banco:N4', 'alimentador:F1:banco:N5', 'alimentador:F1:banco:N6'])
    mal = ca.puerta_del_orden(_variantes(), MEDIDAS, yerra)
    assert not mal['pasa'] and mal['elegida_politica'] == 'D' and mal['ahorro_variantes'] == 0
    # Si su orden llega a una variante que DIgSILENT no midió, no se puede saber: no pasa.
    sin_f = {k: v for k, v in MEDIDAS.items() if k != 'F'}
    assert not ca.puerta_del_orden(_variantes(), sin_f, yerra)['completa']
    # Con los minutos de DIgSILENT de cada variante, el ahorro también en minutos.
    con_tiempo = {k: {**v, 'segundos': 60.0} for k, v in MEDIDAS.items()}
    assert ca.puerta_del_orden(_variantes(), con_tiempo, acierta)['ahorro_minutos'] == pytest.approx(2.0)
    # En los episodios de unos alimentadores apartados, todos con la misma obra.
    episodio = {'tipo': 'obras', 'alimentador': 'F1',
                'medidas': {'ofrecidas': [{'nombre': v['nombre'], 'costo_base': v['costo_base'], 'escalones': ['bancos'],
                                           'clases': ['condensador'], 'barras': [v['obras'][0]['barra']]}
                                          for v in _variantes()],
                            'variantes': [{'nombre': k, **v} for k, v in MEDIDAS.items()]}}
    assert ca.puerta_del_orden_en_episodios([episodio], lambda _f: acierta)['pasa']
    falla = ca.puerta_del_orden_en_episodios([episodio], lambda _f: yerra)
    assert not falla['pasa'] and 'F1' in falla['motivo']
    assert not ca.puerta_del_orden_en_episodios([], lambda _f: acierta)['pasa']


# ------------------------------------------------------------------ el asistente y el director (necesitan PyTorch)
torch = pytest.importorskip('torch')

from convertersmartgrid.adaptadores.masac_politica import MASAC, ConfigMASAC  # noqa: E402
from convertersmartgrid.adaptadores.masac_sombra import RegistroExperiencia, proponer_en_sombra  # noqa: E402


def test_114_rf49_el_asistente_explica_lo_que_confirmo_la_propuesta_y_traduce_ordenes(tmp_path):
    """114:RF-49 — explica la propuesta con el crítico, la escalera, el oráculo y DIgSILENT, sin decidir; traduce las
    órdenes del operador a la tarea del agente; y su corrección queda como episodio."""
    g, p = _juguete()
    politica = MASAC.para(EntornoAgente(g, p), ConfigMASAC(semilla=3))
    reg = RegistroExperiencia(tmp_path / 'registro')
    r = proponer_en_sombra(g, p, politica, registro=reg)
    contrato = ca.ContratoVersiones((ca.APORTE_MOTOR_ABIERTO, ca.APORTE_REGLA))
    e = ca.explicar_propuesta(r, contrato)
    assert e['decide'] is False and e['confirmo']['digsilent'] == 'pendiente'
    assert e['texto'].startswith('El agente propone ') and 'valor del crítico' in e['texto']
    assert 'Frente a la escalera' in e['texto'] and 'DIgSILENT aún no la confirma' in e['texto']
    assert 'Cada paso lo midió' in e['texto'] and 'oraculo motor abierto' in e['texto']
    assert not re.search(r'RF-\d', e['texto'])
    assert ca.tarea_del_agente(f"confirma la decisión {'ab' * 16}") == {'tarea': 'confirmar', 'id': 'ab' * 16}
    assert ca.tarea_del_agente(f"deshaz {'cd' * 16}, no sirve")['tarea'] == 'deshacer'
    assert ca.tarea_del_agente('no toques PA217 ni el banco de N5') == {'tarea': 'proteger', 'elementos': ['PA217', 'N5']}
    assert ca.tarea_del_agente('¿por qué propone eso el agente?') == {'tarea': 'explicar'}
    assert ca.tarea_del_agente('que el agente proponga obras para NA295 en con proyecto') == {
        'tarea': 'proponer', 'feeders': ['NA295'], 'caso': 'con_proyecto'}
    assert ca.tarea_del_agente('calibra Pisco')['tarea'] is None
    decision = {**reg.decisiones()[0], 'proyecto': 'P', 'espacio': 'w1'}
    almacen = ca.AlmacenEpisodios(tmp_path / 'episodios')
    sep = ca.separacion_de(_contexto_nativo(), 'EMPA')
    assert almacen.guardar(ca.episodio_de_correccion(decision, 'deshacer', 'operador', separacion=sep))
    [corr] = almacen.episodios(tipo='correccion')
    assert corr['correccion'] == 'deshacer' and corr['procedencia']['etiqueta'] == 'operador'
    assert corr['accion'] == decision['accion'] and (tmp_path / 'episodios' / 'vnr' / 'EMPA.jsonl').is_file()
    with pytest.raises(ca.CoordinacionError):
        ca.episodio_de_correccion(decision, 'aplicar', 'operador', separacion=sep)


def test_114_rf50_el_director_coordina_pronostico_oraculo_agente_digsilent_y_asistente(tmp_path):
    """114:RF-50 — el director llama a cada uno en su orden, registra cada aporte con su versión y no publica sin las
    puertas de cada modelo, la conjunta y DIgSILENT; una política entrenada sin el pronóstico propone sin él y se dice."""
    g, p = _juguete()
    demanda = _demanda()
    reg = RegistroExperiencia(tmp_path / 'registro')
    avisos: list[str] = []
    director = ca.Director(registro=reg, log=avisos.append)
    sin_pronostico = MASAC.para(EntornoAgente(g, p), ConfigMASAC(semilla=3))
    pinn = _PINN(candidate_id='9' * 64)
    r = director.coordinar(g, p, sin_pronostico, demanda=demanda, pinn=pinn, contexto={'proyecto': 'P'})
    assert [x['paso'] for x in r['pasos']] == ['pronostico', 'oraculo', 'agente', 'digsilent', 'asistente']
    assert 'sin el pronóstico' in r['pasos'][0]['nota'] and any('sin el pronóstico' in a for a in avisos)
    assert r['pasos'][1]['quien'].startswith('PINN') and 'pasos' in r['pasos'][1]['nota']
    assert 'pronostico' not in r['versiones']['aportes'] and r['versiones']['aportes']['oraculo']['huella'] == '9' * 64
    assert r['aplicada'] is False and r['explicacion']['decide'] is False
    assert not r['publicacion']['publicable']
    assert {'DIgSILENT no la ha confirmado', 'la evaluación conjunta no está aprobada'} <= set(r['publicacion']['motivos'])
    # Cada decisión y la comparación quedan con las versiones con que se hicieron.
    assert all(d['versiones'] == r['versiones'] for d in reg.decisiones())
    assert reg.propuestas()[0]['versiones'] == r['versiones']
    # Una política que sí ve el pronóstico lo recibe en su observación.
    con_pronostico = MASAC.para(EntornoAgente(g, p, demanda=demanda), ConfigMASAC(semilla=3))
    r2 = director.coordinar(g, p, con_pronostico, demanda=demanda, contexto={'proyecto': 'P'})
    assert r2['versiones']['aportes']['pronostico']['huella'] == H and r2['pasos'][0]['nota'] == ''
    assert r2['versiones']['aportes']['oraculo']['version'] == 'motor abierto (083)'
    # Unos huecos de acción que no son los suyos no se usan en silencio.
    from convertersmartgrid.adaptadores.masac_sombra import SombraError

    otra = ParametrosAgente(**{**p.__dict__, 'obras': ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=4)})
    with pytest.raises(SombraError, match='huecos de acción'):
        director.coordinar(g, otra, sin_pronostico, demanda=demanda)
    assert np.isfinite(r['agente']['vm_min'])


def test_114_rf45_la_misma_medida_en_otro_segundo_no_se_repite(tmp_path):
    """114:RF-45 — la escalera se vuelve a llamar en el mismo trabajo en otro segundo; la misma medida no es una etiqueta
    nueva (2026-12-03: con el instante en la identidad, la prueba de arriba guardaba dos veces dentro de la suite)."""
    almacen = ca.AlmacenEpisodios(tmp_path)
    sep = ca.separacion_de(_contexto_nativo(), '')
    fila = _resultado()['alimentadores'][0]
    uno, otro = (ca.episodio_de_obras(fila, proyecto='P', anio_casos=2026, separacion=sep,
                                      contexto_nativo=_contexto_nativo(), fase='aplicacion', instante=i)
                 for i in ('2026-12-03T07:00:00+00:00', '2026-12-03T07:00:05+00:00'))
    assert uno['procedencia']['observacion_id'] != otro['procedencia']['observacion_id']
    assert almacen.guardar(uno) and not almacen.guardar(otro) and len(almacen.episodios()) == 1


def test_113_rf108_si_el_pinn_se_queda_sin_memoria_el_paso_lo_mide_el_flujo_fisico():
    """113:RF-108 — un error de CUDA del PINN al predecir no tumba el trabajo: mide el respaldo y dice por qué."""
    class PinnSinMemoria:
        version = 'v1'

        def predecir(self, _grafo):
            raise RuntimeError('CUDA out of memory')

    class Fisico:
        def predecir(self, _grafo):
            return {'tensiones': {}, 'motor': 'flujo físico'}

    evaluador = ca.OraculoConRespaldo(PinnSinMemoria(), respaldo=Fisico())
    r = evaluador.predecir({})
    assert 'respaldo del PINN' in r['motor'] and 'CUDA out of memory' in r['motor']
    assert evaluador.usos == {'pinn': 0, 'respaldo': 1}
