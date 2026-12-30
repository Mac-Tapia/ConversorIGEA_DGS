"""Las obras de la escalera en sombra con MAPPO-GAT (spec 114, RF-55; spec 074).

El 2026-12-03, tras los entrenamientos de Colab en la red de Pisco, el usuario pidió «has el cambio a MAPPO» para las
obras: MASAC dejó la red en norma en 0 de 3 semillas, con la curva casi plana (corridas bdb72a42 y b3f3d3aa), y
MAPPO-GAT en 3 de 3 con un banco en b3f3d3aa, como la escalera. Esta es la propuesta en sombra de la web con esa
política: obra a obra, cada una con la probabilidad del actor, el valor del crítico y la siguiente opción, medida
después con la vara del agente (máxima y valle, el oráculo que elija el director) frente a la regla actual.

Como la de MASAC (``masac_sombra``), no aplica nada (114:RF-7), no cambia la red del operador (RF-9) y deja cada
decisión en el registro de experiencia (RF-11). Lo que el operador deshizo no se vuelve a proponer.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np

from .madrl_obras import EntornoObras, EntornoPlano, resultado, zonas_por_alimentador
from .madrl_politica import FAMILIA, NOMBRE_METODO, explicar, observacion_grafo
from .madrl_puerta import huella_grafo
from .masac_entorno import EntornoAgente, ParametrosAgente
from .masac_sombra import (
    RegistroExperiencia,
    SombraError,
    describir,
    medir_obras,
    modo_del_modulo,
    quien_acierta,
    regla_actual,
)


def es_mappo(politica: Any) -> bool:
    """Si la política es la MAPPO-GAT de la 074 (y no una MASAC): el director propone con la suya (114:RF-55)."""
    return getattr(politica, 'familia', '') == FAMILIA


def nombres_de_agente(grafo: Mapping[str, Any]) -> dict[str, str]:
    """Cada zona de la 074 con el nombre del agente de MASAC, «alimentador:<código de su cabecera>»: el registro, los
    episodios y las correcciones del operador nombran igual a los dos agentes."""
    ramas = {str(r.get('id')): r for r in grafo.get('ramas') or []}
    return {z: f"alimentador:{(ramas.get(z) or {}).get('alimentador') or z}" for z in zonas_por_alimentador(grafo)}


def _cifra(x: float) -> str:
    return f'{x:.2f}'


def proponer_mappo_en_sombra(grafo: Mapping[str, Any], p: ParametrosAgente, politica: Any, *,
                             registro: RegistroExperiencia | None = None, modulo: str = 'obras',
                             regla: str = 'escalera', puertas: Mapping[str, bool] | None = None, evaluador: Any = None,
                             contexto: Mapping[str, Any] | None = None, protegidos: Iterable[str] = (),
                             modos: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Lo que propone MAPPO-GAT junto a la regla actual, sin aplicar nada, con la explicación de cada obra.

    Los pasos los mide el entorno de la 074 con la medida de su entrenamiento (el barrido radial, o el flujo por fases
    si la política es la de fases, 114:RF-114); el resultado final, la vara del
    agente con ``evaluador`` (el PINN del conjunto publicado o el motor abierto, 114:RF-48), la misma con que se mide la
    regla. Devuelve la misma forma que la propuesta de MASAC, para el director, la web y el registro.

    114:RF-128: ``protegidos`` (114:RF-112) y ``modos`` (114:RF-109, por el código del alimentador) van al entorno de
    MAPPO-GAT, al de la medida y a la regla de referencia: la comparación se hace con las mismas prohibiciones.
    """
    protegidos = tuple(str(x) for x in protegidos)
    if not es_mappo(politica):
        raise SombraError(f'La propuesta de obras se hace con {NOMBRE_METODO}, no con esta política.')
    huella = huella_grafo(grafo)
    zonas = zonas_por_alimentador(grafo)
    if not zonas:
        raise SombraError('La red no tiene ningún alimentador con su cabecera: no hay obras que proponer.')
    nombre = nombres_de_agente(grafo)
    # 114:RF-114: la política por fases se entrenó con ``EntornoObras(por_fases=True)``; con la medida equilibrada un
    # ramal monofásico al 140 % en su fase (46 % equilibrado) salía en norma y la sombra no proponía su obra.
    # 114:RF-166: y con el valle, que ve al aprender.
    base = EntornoObras(grafo, zonas, p.obras, modos=modos, protegidos=protegidos, factor_valle=p.factor_valle,
                        por_fases=bool(getattr(politica, 'fases', False)))
    plano = EntornoPlano(base)
    plano.reiniciar()
    deshechas = registro.deshechas() if registro else set()
    # Lo que el operador deshizo no se vuelve a proponer (114:RF-10, RF-22): fuera de la máscara.
    vetadas = {k + 1 for k, (a, i) in enumerate(plano.todas)
               if (nombre[a], base.acciones[a][i - 1].tipo, base.acciones[a][i - 1].elemento) in deshechas}

    def accion_de(indice: int) -> dict[str, Any]:
        if indice == 0:
            return {'tipo': 'nada', 'elemento': ''}
        a, i = plano.todas[indice - 1]
        return {'tipo': base.acciones[a][i - 1].tipo, 'elemento': base.acciones[a][i - 1].elemento}

    ident = uuid.uuid4().hex
    decisiones: list[dict[str, Any]] = []
    fin = False
    while not fin:
        o = observacion_grafo(plano, fases=getattr(politica, 'fases', False))     # 114:RF-114: la de su política
        o['mascara'] = np.array([bool(m) and i not in vetadas for i, m in enumerate(o['mascara'])], dtype=bool)
        filas, valor = explicar(politica, o)
        elegida = filas[0]['accion']
        if elegida == 0:
            break
        agente_zona, _i = plano.todas[elegida - 1]
        accion = {'indice': elegida, **accion_de(elegida)}
        _obs, recompensa, fin = plano.paso(elegida)
        alternativas = [{**f, 'valor': valor, 'descripcion': describir(accion_de(f['accion']))} for f in filas[:3]]
        otra = next((f for f in alternativas if f['accion'] != elegida), None)
        texto = (f'Propone {describir(accion)}: probabilidad {_cifra(filas[0]["probabilidad"])} y valor del crítico '
                 f'{_cifra(valor)}' + (f'; la siguiente era {otra["descripcion"]} ({_cifra(otra["probabilidad"])})'
                                       if otra else '') + '.')
        d = {'agente': nombre[agente_zona], 'accion': accion, 'recompensa': float(recompensa), 'explicacion': texto,
             'alternativas': alternativas, 'confirmo': None}
        if registro is not None:
            # La observación de la política es la red entera: al registro va su huella y lo que podía elegir.
            vista = {'red': huella, 'mascara': [int(i) for i in np.flatnonzero(o['mascara'])],
                     'lagrange': [float(x) for x in o['lagrange']], 'metodo': NOMBRE_METODO}
            d['id'] = registro.registrar(modulo=modulo, agente=d['agente'], observacion=vista, accion=accion,
                                         recompensa=d['recompensa'], explicacion=texto, alternativas=alternativas,
                                         propuesta=ident, contexto=contexto)
        decisiones.append(d)
    if huella_grafo(grafo) != huella:
        raise SombraError('La red del operador cambió al proponer: la propuesta no vale.')
    entorno = EntornoAgente(grafo, p, evaluador=evaluador, protegidos=protegidos, modos=modos)
    entorno.reset()
    del_agente = {**medir_obras(entorno, base, resultado(base, FAMILIA, len(decisiones))), 'control': FAMILIA,
                  'motor': entorno.estado.motor, 'metodo': NOMBRE_METODO}
    de_la_regla = regla_actual(entorno, regla)
    acierta = quien_acierta(del_agente, de_la_regla)
    juez = juez_del_motor_abierto(grafo, base.grafo, p.obras) if decisiones else None     # 114:RF-119
    salida = {'propuesta': ident, 'modulo': modulo, 'modo': modo_del_modulo(modulo, puertas), 'aplicada': False,
              'agente': del_agente, 'regla': de_la_regla, 'acierta': acierta, 'decisiones': decisiones,
              'maniobras_sin_uso': sorted(entorno.maniobras_sin_uso), 'juez': juez}         # 114:RF-129
    if registro is not None:
        registro.registrar_sombra({**dict(contexto or {}), 'propuesta': ident, 'modulo': modulo, 'acierta': acierta,
                                   'agente': del_agente, 'regla': de_la_regla, 'juez': juez})
    return salida


def juez_del_motor_abierto(antes: Mapping[str, Any], despues: Mapping[str, Any], p: Any) -> dict[str, Any]:
    """114:RF-119 y 117:RF-26 a RF-31: la red con las obras propuestas, juzgada por el motor abierto con el contrato de
    los agentes: su flujo (por fases si la red las trae, si no el equilibrado con su motivo) y el escudo de
    cortocircuito y fiabilidad frente a la red de partida. El N-1 no entra aquí: en una red real son miles de flujos y
    su escudo es el de ``n1_motor_abierto``.

    Es un juez en sombra: dice si la propuesta pasaría el escudo y por qué, nunca la aplica ni la bloquea. Un estudio
    que no se puede calcular (la fiabilidad sin las tasas de la empresa) queda en ``pendientes`` con su motivo y no
    cuenta como cumplido; si el motor abierto falla, se dice y la propuesta sigue."""
    from .motores_estudio.agentes import escudo_restricciones, flujo_para_agente, restricciones_para_agente

    limites = {'tension_min_pu': float(p.tension_min_pu), 'tension_max_pu': float(p.tension_max_pu),
               'cargabilidad_max_pct': float(p.cargabilidad_max_pct)}
    estudios = ('cortocircuito', 'fiabilidad')
    try:
        f = flujo_para_agente(despues, limites=limites)
        despues_r = restricciones_para_agente(despues, limites, estudios=estudios)
        decision = escudo_restricciones(restricciones_para_agente(antes, limites, estudios=estudios), despues_r)
    except Exception as exc:  # noqa: BLE001 - juez en sombra: un fallo del motor abierto se dice, la propuesta sigue
        return {'estado': 'sin_juez', 'admitida': None, 'motivo': f'el motor abierto no la juzgó ({exc})',
                'pendientes': {}, 'flujo': None}
    return {'estado': 'hecho', 'admitida': decision.admitida, 'motivo': decision.motivo or '',
            'pendientes': dict(despues_r['pendientes']),
            'flujo': {'estudio': f['estudio'], 'estado': f['estado'], 'por_fases': f['por_fases'],
                      'motivo': f['motivo'], 'motor': f['motor'], 'version': f['version']}}
