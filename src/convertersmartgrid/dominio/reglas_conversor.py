"""Spec 114 (RF-108 a RF-113): las reglas que el conversor aprendió, en un solo registro para la escalera, los agentes de
obras y transferencias (MAPPO-GAT, MASAC) y el validador de las órdenes del asistente.

Usuario (2026-12-07): «el conversor aplicará las lecciones aprendidas, la mejora continua; esto mismo debe ser aplicado
para el entrenamiento de MADRL, ya que tomará el control». Hasta entonces cada regla vivía en su sitio (la recalibración
sin cambios físicos en el guion de la calibración, el bloque sin rehacer obras en ``sistema_web.py``, el cuadre en el
resumen de casos) y los agentes no conocían ninguna de esas cuatro; su versión de las reglas era un texto fijo
(``coordinacion_agentes.APORTE_REGLA``), que no cambiaba al cambiar una regla. Aquí cada regla tiene su id, el RF que la
pide y su ámbito, y el registro tiene una huella: una política entrenada con otra huella no se usa (RF-113).

Es dominio puro, sin dependencias: lo leen la capa de aplicación (la escalera) y los adaptadores (los agentes).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

#: Los ámbitos de una regla: qué acciones puede elegir un agente, qué episodio sirve para entrenar, qué maniobra vale.
AMBITOS = ('modo', 'mascara', 'episodio', 'maniobra')


@dataclass(frozen=True)
class Regla:
    id: str
    cita: str
    ambito: str
    texto: str


#: 114:RF-108: el registro. Una regla nueva del conversor entra aquí en el mismo cambio que la implementa, con su prueba en
#: la escalera y en los agentes (``tests/test_reglas_conversor.py`` comprueba que ninguna quede sin su prueba).
REGLAS: tuple[Regla, ...] = (
    Regla('recalibracion_sin_cambios_fisicos', '101:RF-21', 'modo',
          'La recalibración solo escala demandas: ningún transformador, banco ni obra cambia.'),
    Regla('bloque_sin_rehacer_obras', '042:RF-152, RF-153', 'modo',
          'Al actualizar el bloque de cargas nuevas, un alimentador con obras en «Con proyecto» solo se verifica; '
          'el que parte de cero sigue la escalera.'),
    Regla('obras_solo_si_hay_problemas', '042:RF-31, 114:RF-35', 'mascara',
          'Sin violación de la norma en su zona no se propone ninguna obra.'),
    Regla('escalera_en_orden', '098:RF-45, 114:RF-98', 'mascara',
          'Bancos, sección, terna, transferencia, nivel y regulador, en ese orden; se para en el primer escalón en norma.'),
    Regla('obras_del_operador_vinculantes', '114:RF-9, 042:RF-133', 'mascara',
          'Lo que puso o cambió el operador no se ofrece ni se deshace.'),
    Regla('maniobras_solo_en_interruptor_o_seccionador', '114:RF-17', 'maniobra',
          'Una transferencia solo cierra y abre interruptores o seccionadores; nunca un fusible ni un tramo.'),
    Regla('episodio_que_cuadra', '091:RF-39, RF-42, RF-43', 'episodio',
          'Un episodio de un alimentador cuya cabecera no cuadra con su máxima no entrena a nadie.'),
    Regla('episodio_con_diagnostico', '091:RF-40', 'episodio',
          'Un episodio de «Con proyecto» sin diagnóstico de la norma no entrena a nadie.'),
)

#: 114:RF-109: los modos de trabajo del conversor y si en ellos se puede proponer una obra física.
MODOS = ('calibracion', 'recalibracion', 'bloque_con_obras', 'desde_cero')
#: 114:RF-111: los tipos de acoplador que son maniobra (el ``aUsage`` de ElmCoup y sus nombres); un fusible no lo es.
USOS_DE_MANIOBRA = frozenset({'cbk', 'dct', 'sdc', 'swt', 'ldc', 'interruptor', 'seccionador', 'reconectador'})
USOS_QUE_NO_SON_MANIOBRA = frozenset({'fus', 'fusible'})


def huella() -> str:
    """114:RF-113: la huella del registro; cambia con cualquier regla, su cita, su ámbito o su texto."""
    datos = json.dumps([[r.id, r.cita, r.ambito, r.texto] for r in REGLAS], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(datos.encode('utf-8')).hexdigest()[:16]


def regla(id_: str) -> Regla:
    for r in REGLAS:
        if r.id == id_:
            return r
    raise KeyError(id_)


def modo_de_trabajo(*, recalibracion: bool = False, transformadores_del_archivo: bool = False,
                    con_obras: bool = False, bloque: bool = False) -> str:
    """114:RF-109: el modo del conversor en que actúa un agente sobre un alimentador.

    - ``recalibracion`` sin «Partir de los transformadores del archivo»: solo demandas (101:RF-21).
    - ``bloque`` con obras ya en «Con proyecto»: solo verificar (042:RF-152).
    - lo demás: calibración o «Con proyecto» desde cero, con la escalera."""
    if recalibracion and not transformadores_del_archivo:
        return 'recalibracion'
    if bloque and con_obras:
        return 'bloque_con_obras'
    if recalibracion:
        return 'calibracion'
    return 'desde_cero'


def obras_admitidas(modo: str) -> bool:
    """114:RF-109: si en ``modo`` un agente puede proponer una obra física. En la recalibración y en el bloque con obras,
    no: el conversor tampoco las hace (101:RF-21, 042:RF-152)."""
    if modo not in MODOS:
        raise ValueError(f'modo desconocido: {modo}')
    return modo not in ('recalibracion', 'bloque_con_obras')


def maniobra_admitida(rama: Mapping[str, Any]) -> tuple[bool, str | None]:
    """114:RF-111: si una rama del grafo puede abrirse o cerrarse en una transferencia, y por qué no.

    Solo un acoplador (``ElmCoup``) que no sea un fusible; si el grafo no dice su uso, se admite y se dice que no consta
    (el gemelo no lleva el ``aUsage`` de todas las fuentes)."""
    if str(rama.get('clase') or '') != 'ElmCoup':
        return False, 'no es un acoplador'
    uso = str(rama.get('uso') or rama.get('aUsage') or '').strip().lower()
    if uso in USOS_QUE_NO_SON_MANIOBRA:
        return False, f'es un {uso}: no es un punto de maniobra'
    if uso and uso not in USOS_DE_MANIOBRA:
        return False, f'su uso «{uso}» no es interruptor ni seccionador'
    return True, None if uso else 'su uso no consta en el grafo'


def episodio_admitido(episodio: Mapping[str, Any]) -> tuple[bool, list[str]]:
    """114:RF-110 (050:RF-68): si un episodio sirve para entrenar a los agentes, y los motivos si no.

    Lo descartan: un cuadre que dice «no cuadra» (091:RF-39), un «Con proyecto» sin diagnóstico (091:RF-40) y una obra
    física hecha en una recalibración (101:RF-21). Un episodio sin cuadre (anterior a la 091) se admite: no hay con qué
    juzgarlo, y se marca en sus motivos."""
    motivos: list[str] = []
    cuadre = episodio.get('cuadre')
    if isinstance(cuadre, Mapping) and cuadre.get('estado') == 'no cuadra':
        motivos.append('su cabecera no cuadra con la máxima de su calibración (091:RF-39)')
    if episodio.get('caso') == 'Con proyecto' and not episodio.get('diagnostico'):
        motivos.append('«Con proyecto» sin diagnóstico de la norma (091:RF-40)')
    # Las obras de un episodio de la escalera van en ``elegida.obras`` (AlmacenEpisodios); las de una orden, en ``obras``.
    elegida = episodio.get('elegida') if isinstance(episodio.get('elegida'), Mapping) else {}
    if episodio.get('modo') == 'recalibracion' and (episodio.get('obras') or episodio.get('acciones_fisicas')
                                                    or elegida.get('obras')):
        motivos.append('obras físicas en una recalibración (101:RF-21)')
    return not motivos, motivos


def reglas_de(ambito: str) -> list[Regla]:
    if ambito not in AMBITOS:
        raise ValueError(f'ámbito desconocido: {ambito}')
    return [r for r in REGLAS if r.ambito == ambito]


def resumen(ids: Iterable[str] | None = None) -> list[dict[str, str]]:
    """Las reglas (todas o las pedidas) como filas, para el asistente y los informes de los agentes."""
    pedidas = set(ids) if ids is not None else None
    return [{'id': r.id, 'cita': r.cita, 'ambito': r.ambito, 'texto': r.texto}
            for r in REGLAS if pedidas is None or r.id in pedidas]
