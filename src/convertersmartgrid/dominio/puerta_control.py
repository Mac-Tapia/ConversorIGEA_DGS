"""Spec 114 (RF-122): la puerta para que una política de los agentes pase de sombra a control del conversor.

Usuario (2026-12-07): «el MADRL debe aprender a controlar […] ya que tomará el control». Tomar el control quiere decir
que lo que propone la política se aplica sin que la escalera lo confirme; hasta ahora cada puerta medía una cosa por su
lado (la de las obras, ``puerta_obras.puerta_del_aprendizaje``, solo norma y costo en no vistos; la del oráculo,
``concordancia_oraculo``, solo el «factible» frente a DIgSILENT), y ninguna decía si la política podía actuar sola.
Aquí se juntan las cuatro de RF-122 (valor presente, violaciones, concordancia y generalización), más la de las reglas
con que se entrenó (RF-113), en un solo veredicto, con cada motivo, para que una política que falla en una sola de ellas
se quede en sombra (RF-7) diciendo cuál, y la que pasa quede en control con su evidencia y la huella de esa evidencia.

La IA decide y lo normado calcula: esta puerta no calcula ningún valor presente ni ninguna violación, los recibe de
quien los midió (el motor abierto o DIgSILENT, con los módulos normados, RF-116 y RF-119). La concordancia y su cota de
Wilson son las de la 082 (``concordancia_oraculo.concordancia``), no otra cuenta.

Es dominio puro: sin dependencias de aplicación ni de adaptadores. El registro del veredicto junto a la política lo
hace ``adaptadores.registro_control``.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from .concordancia_oraculo import CONCORDANCIA_MINIMA, concordancia
from .reglas_conversor import huella as huella_de_reglas
from .util import cuenta

#: Los dos modos de una política (RF-7 y RF-122).
SOMBRA = 'sombra'
CONTROL = 'control'


@dataclass(frozen=True)
class UmbralesControl:
    """Los umbrales de la puerta de control; cada uno con el requisito que lo fija.

    - ``concordancia_minima``: 114:RF-122 y 082:RF-18, «al menos el 95 %», exigido al límite inferior de Wilson al 95 %
      y no al acierto puntual: con el puntual, 19 de 20 aciertos ya pasaban, y eso no asegura nada (069:RF-37).
    - ``violaciones_maximas``: 114:RF-122, «0 violaciones tras el escudo».
    - ``tolerancia_vp``: 114:RF-122, «valor presente no peor que la escalera»; 0 = ni un sol más (relativa al de la
      escalera).
    - ``sistemas_no_vistos_minimos``: 114:RF-122, «generalización a un sistema no visto»: al menos uno.
    - ``tasa_intervenciones_maxima``: la fracción de acciones que el escudo (RF-108) tuvo que corregir. RF-122 no la
      pide y ninguna spec fija su cifra, así que por defecto no hay umbral: la tasa se informa en la evidencia y no
      bloquea. Solo quien la fije (y con un RF que la respalde) la convierte en puerta.
    """
    concordancia_minima: float = CONCORDANCIA_MINIMA
    violaciones_maximas: int = 0
    tolerancia_vp: float = 0.0
    sistemas_no_vistos_minimos: int = 1
    tasa_intervenciones_maxima: float | None = None


def _numero(valor: Any) -> float | None:
    """Un número finito o ``None``: un valor que falta no se inventa (114:RF-116)."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        x = float(valor)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _veredicto_bool(valor: Any) -> bool | None:
    """Un «factible» medido: ``bool`` o 0/1; cualquier otra cosa (``None``, la cadena ``'False'``…) es que falta.

    Con ``bool()`` a secas, un ``None`` de una variante que DIgSILENT no midió contaba como «no factible» y entraba
    en la cota de Wilson como un acierto más; y ``bool('False')`` daba ``True``.
    """
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, int) and valor in (0, 1):
        return bool(valor)
    return None


def _vp_no_peor(sistemas: Sequence[Mapping[str, Any]], tolerancia: float) -> tuple[list[str], list[str]]:
    """Los sistemas cuyo VP de costos (a 10 años, RF-116; menor es mejor) supera al de la escalera, y los que no lo traen."""
    peores, faltan = [], []
    for s in sistemas:
        nombre = str(s.get('sistema') or '?')
        vp, base = _numero(s.get('vp_politica')), _numero(s.get('vp_escalera'))
        if vp is None or base is None:
            falta = [k for k, v in (('vp_politica', vp), ('vp_escalera', base)) if v is None]
            faltan.append(f"{nombre} ({', '.join(falta)})")
        elif vp > base + abs(base) * tolerancia:
            peores.append(f'{nombre}: {vp:,.0f} frente a {base:,.0f} de la escalera')
    return peores, faltan


def _con_violaciones(sistemas: Sequence[Mapping[str, Any]], maximo: int) -> tuple[list[str], list[str]]:
    peores, faltan = [], []
    for s in sistemas:
        nombre = str(s.get('sistema') or '?')
        v = _numero(s.get('violaciones_tras_escudo'))
        if v is None:
            faltan.append(nombre)
        elif v > maximo:
            peores.append(f'{nombre}: {int(v)}')
    return peores, faltan


def _puerta(pasa: bool, cita: str, motivo: str, **datos: Any) -> dict[str, Any]:
    return {'pasa': bool(pasa), 'cita': cita, 'motivo': motivo, **datos}


def _clave(fila: Any) -> str:
    return json.dumps(fila, sort_keys=True, ensure_ascii=False, default=str)


def _escudo(sistemas: Sequence[Mapping[str, Any]], umbral: float | None) -> dict[str, Any]:
    """La tasa de intervenciones del escudo (RF-108), sumando todos los sistemas; puerta solo si hay umbral."""
    acciones = [_numero(s.get('acciones')) for s in sistemas]
    intervenciones = [_numero(s.get('intervenciones_escudo')) for s in sistemas]
    faltan = [str(s.get('sistema')) for s, a, i in zip(sistemas, acciones, intervenciones) if a is None or i is None]
    total = sum(a for a in acciones if a is not None)
    tasa = (sum(i for i in intervenciones if i is not None) / total) if total > 0 and not faltan else None
    if faltan:
        motivo = f'falta la cuenta de acciones o intervenciones del escudo de {", ".join(faltan)}'
    elif tasa is None:
        motivo = 'la política no tomó ninguna acción: no hay con qué medir al escudo'
    else:
        motivo = f'el escudo corrigió el {tasa:.1%} de las acciones'
        if umbral is not None:
            motivo += f' (máximo {umbral:.1%})'
    pasa = tasa is not None and (umbral is None or tasa <= umbral)
    return _puerta(pasa, '114:RF-108', motivo, tasa=tasa, umbral=umbral, faltan=faltan)


def _filas_de_concordancia(concordancia_filas: Sequence[Mapping[str, Any]] | Mapping[str, Any]
                           ) -> tuple[list[dict[str, Any]], int, int, str | None]:
    """Las filas medidas, sin duplicados; cuántas faltaban por medir, cuántas se repetían y la huella del congelado.

    Acepta la lista suelta (``factible`` y ``digsilent``) o el conjunto congelado de la 082
    (``concordancia_oraculo.congelar``/``cargar``: ``{'huella', 'filas'}``, con ``oraculo`` y ``digsilent``). Una
    fila repetida (el mismo ``variantes_medidas.jsonl`` leído dos veces) subía ``n`` y con él la cota de Wilson: 60 de
    60 se quedan en 0,940, pero 120 de 120 llegan a 0,969 con la misma evidencia. Se quitan por la fila entera, así que
    dos variantes distintas del mismo alimentador (otro ``variante`` u otros ``rasgos``) siguen contando por separado.
    """
    huella_congelado = None
    if isinstance(concordancia_filas, Mapping):
        huella_congelado = concordancia_filas.get('huella')
        concordancia_filas = concordancia_filas.get('filas') or []
    vistas: dict[str, dict[str, Any]] = {}
    sin_medir = repetidas = 0
    for f in concordancia_filas:
        oraculo = _veredicto_bool(f['factible'] if 'factible' in f else f.get('oraculo'))
        digsilent = _veredicto_bool(f.get('digsilent'))
        if oraculo is None or digsilent is None:
            sin_medir += 1
            continue
        resto = {k: v for k, v in f.items() if k not in ('factible', 'oraculo', 'digsilent', 'sistema', 'alimentador')}
        fila = {**resto, 'sistema': str(f.get('sistema') or ''), 'alimentador': str(f.get('alimentador') or ''),
                'oraculo': oraculo, 'digsilent': digsilent}
        clave = _clave(fila)
        if clave in vistas:
            repetidas += 1
        vistas[clave] = fila
    return [vistas[k] for k in sorted(vistas)], sin_medir, repetidas, huella_congelado


def veredicto_de_control(sistemas: Sequence[Mapping[str, Any]],
                         concordancia_filas: Sequence[Mapping[str, Any]] | Mapping[str, Any], *,
                         huella_reglas_politica: str | None,
                         umbrales: UmbralesControl | None = None) -> dict[str, Any]:
    """114:RF-122: si una política pasa a control o se queda en sombra, con el motivo de cada puerta.

    ``sistemas``: una fila por sistema eléctrico evaluado (nombre único y no vacío), con ``sistema``, ``visto`` (si
    estuvo en el entrenamiento), ``vp_politica`` y ``vp_escalera`` (VP de costos a 10 años, RF-116),
    ``violaciones_tras_escudo`` y, de forma informativa, ``acciones`` e ``intervenciones_escudo``.
    ``concordancia_filas``: el «factible» de la política frente al de DIgSILENT (lista con ``sistema``,
    ``alimentador``, ``factible`` y ``digsilent``, o el conjunto congelado de la 082). ``huella_reglas_politica``: la
    huella del registro de reglas con que se entrenó (RF-113); otra que la vigente no deja tomar el control.

    Devuelve ``modo`` (``sombra`` o ``control``), ``motivos`` (vacío si pasa), ``puertas`` con cada una y su evidencia,
    ``escudo`` (la tasa de intervenciones, informativa salvo que se fije su umbral), los umbrales usados,
    ``huella_reglas`` y ``huella_evidencia``: la misma entrada, en cualquier orden, da el mismo veredicto y la misma
    huella.
    """
    u = umbrales or UmbralesControl()
    # Orden total (nombre y fila entera): con dos filas del mismo nombre, el orden de entrada cambiaba la huella.
    sistemas = sorted((dict(s) for s in sistemas), key=lambda s: (str(s.get('sistema') or ''), _clave(s)))
    puertas: dict[str, dict[str, Any]] = {}

    # RF-113: una política entrenada con otras reglas no conoce las de hoy (p. ej., la recalibración sin cambios físicos
    # del 2026-12-07): aunque gane en todo lo demás, propondría lo que el conversor ya no hace.
    vigente = huella_de_reglas()
    if huella_reglas_politica is None:
        puertas['reglas'] = _puerta(False, '114:RF-113', 'la política no dice con qué reglas del conversor se entrenó',
                                    vigente=vigente, politica=None)
    else:
        igual = huella_reglas_politica == vigente
        puertas['reglas'] = _puerta(igual, '114:RF-113',
                                    'entrenada con las reglas vigentes' if igual else
                                    f'entrenada con las reglas {huella_reglas_politica}; las vigentes son {vigente}',
                                    vigente=vigente, politica=huella_reglas_politica)

    # Un sistema sin nombre o repetido no es evidencia de nada: la misma red marcada como vista y como no vista
    # pasaba la generalización con la red con la que se entrenó.
    nombres = [str(s.get('sistema') or '').strip() for s in sistemas]
    sin_nombre = sum(1 for n in nombres if not n)
    repetidos = sorted(n for n, c in Counter(n for n in nombres if n).items() if c > 1)
    escudo = None
    if not sistemas or sin_nombre or repetidos:
        motivo = ('; '.join(([f'{cuenta(sin_nombre, "sistema", "sistemas")} sin nombre'] if sin_nombre else [])
                            + ([f'sistemas repetidos: {", ".join(repetidos)}'] if repetidos else []))
                  or 'no se evaluó la política en ningún sistema')
        puertas['evaluacion'] = _puerta(False, '114:RF-122', motivo, sin_nombre=sin_nombre, repetidos=repetidos)
    else:
        peores, faltan = _vp_no_peor(sistemas, u.tolerancia_vp)
        motivo = ('; '.join(([f'falta el valor presente de {", ".join(faltan)}'] if faltan else [])
                            + ([f'cuesta más que la escalera en {"; ".join(peores)}'] if peores else []))
                  or f'no peor que la escalera en {cuenta(len(sistemas), "sistema", "sistemas")}')
        puertas['valor_presente'] = _puerta(not peores and not faltan, '114:RF-122, RF-116', motivo,
                                            peores=peores, faltan=faltan)

        peores, faltan = _con_violaciones(sistemas, u.violaciones_maximas)
        motivo = ('; '.join(([f'falta la cuenta de violaciones de {", ".join(faltan)}'] if faltan else [])
                            + ([f'violaciones tras el escudo en {"; ".join(peores)}'] if peores else []))
                  or f'{u.violaciones_maximas} violaciones tras el escudo en todos los sistemas')
        puertas['violaciones'] = _puerta(not peores and not faltan, '114:RF-122, RF-108', motivo,
                                         peores=peores, faltan=faltan)

        escudo = _escudo(sistemas, u.tasa_intervenciones_maxima)
        if u.tasa_intervenciones_maxima is not None:
            puertas['intervenciones'] = escudo

        # La generalización no es otra medida: es pasar las mismas puertas en un sistema que no estuvo en el
        # entrenamiento. Un sistema sin ``visto`` cuenta como visto: no se puede asegurar que no lo estuvo.
        no_vistos = [s for s in sistemas if s.get('visto') is False]
        sanos = [s for s in no_vistos
                 if not any(_vp_no_peor([s], u.tolerancia_vp)) and not any(_con_violaciones([s], u.violaciones_maximas))]
        if len(no_vistos) < u.sistemas_no_vistos_minimos:
            motivo = (f'evaluada en {cuenta(len(no_vistos), "sistema no visto", "sistemas no vistos")}; hacen falta '
                      f'{u.sistemas_no_vistos_minimos}')
        elif len(sanos) < len(no_vistos):
            caidos = sorted(str(s.get('sistema')) for s in no_vistos if s not in sanos)
            motivo = f'no generaliza: falla el valor presente o las violaciones en {", ".join(caidos)}'
        else:
            motivo = f'generaliza a {cuenta(len(no_vistos), "sistema no visto", "sistemas no vistos")}'
        puertas['generalizacion'] = _puerta(len(no_vistos) >= u.sistemas_no_vistos_minimos
                                            and len(sanos) == len(no_vistos), '114:RF-122', motivo,
                                            no_vistos=sorted(str(s.get('sistema')) for s in no_vistos))

    filas, sin_medir, repetidas, huella_congelado = _filas_de_concordancia(concordancia_filas)
    aparte = '; '.join(([f'{cuenta(sin_medir, "fila", "filas")} sin los dos veredictos medidos, fuera de la cuenta'] if sin_medir else [])
                       + ([f'{cuenta(repetidas, "fila repetida, contada", "filas repetidas, contadas")} una vez'] if repetidas else []))
    if not filas:
        puertas['concordancia'] = _puerta(False, '114:RF-122, 082:RF-18',
                                          'sin medidas de DIgSILENT del «factible» de la política'
                                          + (f' ({aparte})' if aparte else ''),
                                          sin_medir=sin_medir, repetidas=repetidas)
    else:
        medida = concordancia(filas)
        cota = medida['wilson_inferior']
        puertas['concordancia'] = _puerta(
            cota >= u.concordancia_minima, '114:RF-122, 082:RF-18',
            f"«factible» igual que DIgSILENT en {medida['aciertos']} de {medida['n']}: cota de Wilson {cota:.3f} "
            f'(mínimo {u.concordancia_minima:.2f}); {medida["falsos_factibles"]} falsos factibles'
            + (f'; {aparte}' if aparte else ''),
            n=medida['n'], aciertos=medida['aciertos'], wilson_inferior=cota,
            falsos_factibles=medida['falsos_factibles'], sin_medir=sin_medir, repetidas=repetidas)

    motivos = [f"{nombre}: {p['motivo']}" for nombre, p in puertas.items() if not p['pasa']]
    evidencia = {'sistemas': sistemas, 'concordancia': filas, 'concordancia_huella': huella_congelado,
                 'umbrales': asdict(u), 'huella_reglas_politica': huella_reglas_politica, 'huella_reglas': vigente}
    return {'modo': SOMBRA if motivos else CONTROL, 'motivos': motivos, 'puertas': puertas, 'escudo': escudo,
            'umbrales': asdict(u), 'huella_reglas': vigente,
            'huella_evidencia': hashlib.sha256(_clave(evidencia).encode('utf-8')).hexdigest()}
