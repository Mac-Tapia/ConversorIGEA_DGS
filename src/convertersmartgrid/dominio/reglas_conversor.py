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
    # Pisco(1) (2026-12-11): la primera versión retiró de una copia la variación ``SED_NTP_`` y los bancos ``BC_CAL_``
    # porque llevaban las marcas del conversor; eran el trabajo del operador y la red dejó de converger.
    Regla('proyecto_existente_solo_demandas', '101:RF-23', 'modo',
          'Un proyecto de DIgSILENT que el conversor no creó se recalibra solo en demandas, aunque sea la primera vez: '
          'nada físico se cambia ni se retira, tampoco lo que lleve las marcas del conversor.'),
    # Fichas, bancos a su máxima y cabeceras abiertas también son cambios físicos: la web las hacía en las copias
    # recalibradas de Pisco(1) y Nasca(1) (2026-12-11).
    Regla('sin_fichas_bancos_ni_aperturas_al_recalibrar', '101:RF-28', 'modo',
          'En la recalibración o en un proyecto existente no se ponen fichas, no se llevan bancos a su máxima ni se '
          'abren cabeceras; si no se puede releer el proyecto, se supone que es existente.'),
    # LL203 de Nasca(1) (2026-12-11): la copia no traía el regulador del original y la media caía a 0,69 pu.
    Regla('reponer_lo_que_no_deja_converger', '101:RF-29', 'modo',
          'Lo único físico que se toca en un proyecto existente es lo que impide converger: se repone desde su proyecto '
          'de origen, en la variación «Reposicion_» del conversor, y se relee antes de darlo por hecho.'),
    Regla('bloque_sin_rehacer_obras', '042:RF-152, RF-153', 'modo',
          'Al actualizar el bloque de cargas nuevas, un alimentador con obras en «Con proyecto» solo se verifica; '
          'el que parte de cero sigue la escalera.'),
    Regla('obras_solo_si_hay_problemas', '042:RF-31, 114:RF-35', 'mascara',
          'Sin violación de la norma en su zona no se propone ninguna obra.'),
    Regla('escalera_en_orden', '098:RF-45, 114:RF-98', 'mascara',
          'Bancos, sección, terna, transferencia, nivel y regulador, en ese orden; se para en el primer escalón en norma.'),
    Regla('obras_del_operador_vinculantes', '114:RF-9, 042:RF-133', 'mascara',
          'Lo que puso o cambió el operador no se ofrece ni se deshace.'),
    # 114:RF-117: un agente que opera el conversor asigna casillas; el 2026-11-01 un espacio TXT aceptó una base de
    # Access encima. La regla vivía solo en la web y el agente la citaba por su RF, fuera del registro y de la huella.
    Regla('fuentes_sin_mezclar', '059:RF-4', 'mascara',
          'Un espacio tiene una sola fuente: TXT, MDB y VNR-GIS nunca se mezclan; una casilla de otra clase no entra.'),
    Regla('maniobras_solo_en_interruptor_o_seccionador', '114:RF-17', 'maniobra',
          'Una transferencia solo cierra y abre interruptores o seccionadores; nunca un fusible ni un tramo.'),
    Regla('episodio_que_cuadra', '091:RF-39, RF-42, RF-43', 'episodio',
          'Un episodio de un alimentador cuya cabecera no cuadra con su máxima no entrena a nadie.'),
    Regla('episodio_con_diagnostico', '091:RF-40', 'episodio',
          'Un episodio de «Con proyecto» sin diagnóstico de la norma no entrena a nadie.'),
    # Usuario (2026-12-07): «si no converge es error, debes corregir el conversor; los MADRL deben aprender a
    # corregir». El conversor ya no acepta un flujo que no converge: el oráculo corrige la demanda antes de importar
    # (057:RF-1) y la calibración cambia los transformadores que lo impiden (101:RF-1); un episodio que acaba sin
    # converger no es un ejemplo bueno, y las correcciones que sí convergen son las demostraciones de los agentes.
    Regla('flujo_que_converge', '057:RF-1, 101:RF-1, 114:RF-110', 'episodio',
          'Un episodio cuyo flujo no converge no entrena como bueno: es un error que se corrige, no un resultado.'),
    # Nasca (2026-12-09), NA205: doce tandas de terna y sección, todas por sobretensión con flujo inverso; un conductor
    # mayor sube la tensión. Ni la escalera ni un agente insisten en la familia que no corrige la causa.
    Regla('escalon_que_no_corrige_la_causa', '087:RF-95', 'mascara',
          'Si las variantes de sección o terna fallan solo por sobretensión en los sorteos, no se prueban más de '
          'conductor: se pasa a la transferencia, el nivel o el regulador.'),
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


def lista() -> list[dict[str, str]]:
    """113:RF-118: cada regla con su id, la cita que la pide y su propia huella, para el manifiesto de un paquete."""
    return [{'id': r.id, 'cita': r.cita,
             'huella': hashlib.sha256(json.dumps([r.id, r.cita, r.ambito, r.texto], ensure_ascii=False)
                                      .encode('utf-8')).hexdigest()[:12]} for r in REGLAS]


def cambios_desde(antes: Iterable[Mapping[str, str]] | None) -> dict[str, list[str]]:
    """113:RF-119: qué reglas son nuevas, cuáles se retiraron y cuáles cambiaron desde la ``lista`` de un paquete.

    Sin lista (un paquete anterior a la 113:RF-118) no se puede decir regla a regla: todas cuentan como cambiadas."""
    hoy = {f['id']: f['huella'] for f in lista()}
    if antes is None:
        return {'nuevas': [], 'retiradas': [], 'cambiadas': sorted(hoy)}
    suyas = {str(f.get('id')): str(f.get('huella')) for f in antes if isinstance(f, Mapping)}
    return {'nuevas': sorted(set(hoy) - set(suyas)), 'retiradas': sorted(set(suyas) - set(hoy)),
            'cambiadas': sorted(k for k in set(hoy) & set(suyas) if hoy[k] != suyas[k])}


def regla(id_: str) -> Regla:
    """La regla ``id_`` del registro; un id que no está es un error, no un texto suelto que se desfasa."""
    for r in REGLAS:
        if r.id == id_:
            return r
    raise KeyError(id_)


def _motivo(id_: str, texto: str) -> str:
    """Un motivo de descarte con el id y la cita de su regla, leídos del registro: si la regla cambia de cita, el motivo
    también (114:RF-108)."""
    r = regla(id_)
    return f'{texto} ({r.id}, {r.cita})'


def es_con_proyecto(caso: Any) -> bool:
    """Si ``caso`` es «Con proyecto», como lo escriba cada capa: «Con proyecto», «Con proyecto 2026» (025:RF-14) o
    ``con_proyecto`` (la web del agente). El 2026-12-07 el registro comparaba solo con «Con proyecto» y la capa de agentes
    escribe ``con_proyecto``: un episodio sin diagnóstico pasaba igual (114:RF-127)."""
    return ' '.join(str(caso or '').replace('_', ' ').split()).lower().startswith('con proyecto')


def modo_de_trabajo(*, recalibracion: bool = False, transformadores_del_archivo: bool = False,
                    con_obras: bool = False, bloque: bool = False, proyecto_existente: bool = False) -> str:
    """114:RF-109: el modo del conversor en que actúa un agente sobre un alimentador.

    - ``recalibracion`` sin «Partir de los transformadores del archivo»: solo demandas (101:RF-21).
    - ``bloque`` con obras ya en «Con proyecto»: solo verificar (042:RF-152).
    - lo demás: calibración o «Con proyecto» desde cero, con la escalera.

    ``proyecto_existente`` (101:RF-23): un proyecto que el conversor no creó; su calibración es una recalibración, sin obras,
    aunque se pidan los transformadores del archivo."""
    if proyecto_existente and not bloque:
        return 'recalibracion'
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

    Solo un acoplador (``ElmCoup``) que no sea un fusible; si el grafo no dice su uso, se admite y se dice que no consta.
    Desde la 114:RF-129 el gemelo guarda el ``aUsage`` que lee de DIgSILENT y los llamadores dicen qué maniobras
    ofrecieron sin él (``masac_entorno.maniobra_libre``). Límite que se dice: el DGS del conversor escribe un fusible
    del tramo puente con el mismo ``aUsage`` que un seccionador (``dgs.USO_POR_CLASE``); ahí el uso no lo distingue."""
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

    Lo descartan: un cuadre que dice «no cuadra» (091:RF-39), un «Con proyecto» sin diagnóstico (091:RF-40; un
    diagnóstico que dice que no hubo flujo de «Con proyecto» tampoco vale) y una obra física hecha en una recalibración
    (101:RF-21). Un episodio sin cuadre (anterior a la 091) se admite sin motivos: no hay con qué juzgarlo. Desde la
    114:RF-127 los episodios de la escalera llevan su caso, su diagnóstico, el cuadre de su calibración y su modo."""
    motivos: list[str] = []
    cuadre = episodio.get('cuadre')
    if isinstance(cuadre, Mapping) and cuadre.get('estado') == 'no cuadra':
        motivos.append(_motivo('episodio_que_cuadra', 'su cabecera no cuadra con la máxima de su calibración'))
    diagnostico = episodio.get('diagnostico')
    sin_flujo = isinstance(diagnostico, Mapping) and str(diagnostico.get('estado') or '').startswith('sin flujo')
    if es_con_proyecto(episodio.get('caso')) and (not diagnostico or sin_flujo):
        motivos.append(_motivo('episodio_con_diagnostico', '«Con proyecto» sin diagnóstico de la norma'))
    # Las obras de un episodio de la escalera van en ``elegida.obras`` (AlmacenEpisodios); las de una orden, en ``obras``.
    elegida = episodio.get('elegida') if isinstance(episodio.get('elegida'), Mapping) else {}
    if episodio.get('modo') == 'recalibracion' and (episodio.get('obras') or episodio.get('acciones_fisicas')
                                                    or elegida.get('obras')):
        motivos.append(_motivo('recalibracion_sin_cambios_fisicos', 'obras físicas en una recalibración'))
    if not flujo_convergio(episodio):
        motivos.append(_motivo('flujo_que_converge', 'su flujo no converge: es un error que el conversor corrige'))
    return not motivos, motivos


#: Los estados de un informe de calibración o de un flujo que dicen «no converge» (los de DIgSILENT y los del oráculo).
ESTADOS_NO_CONVERGE = frozenset({'NO_CONVERGE', 'no_converge'})


def flujo_convergio(episodio: Mapping[str, Any]) -> bool:
    """114:RF-110 ('flujo_que_converge'): si el flujo final de un episodio convergió.

    Lo dice ``convergio`` (el entorno, el oráculo y las demostraciones), ``flujo.estado`` (la lectura de DIgSILENT de la
    078) o ``status`` (el informe de la calibración). Sin ninguno de los tres se admite: un episodio anterior a esta regla
    no lo guardaba y no hay con qué juzgarlo, como el cuadre anterior a la 091."""
    if episodio.get('convergio') is False:
        return False
    flujo = episodio.get('flujo')
    if isinstance(flujo, Mapping) and str(flujo.get('estado') or '') in ESTADOS_NO_CONVERGE:
        return False
    return str(episodio.get('status') or '') not in ESTADOS_NO_CONVERGE


def resumen(ids: Iterable[str] | None = None) -> list[dict[str, str]]:
    """Las reglas (todas o las pedidas) como filas, para el asistente y los informes de los agentes."""
    pedidas = set(ids) if ids is not None else None
    return [{'id': r.id, 'cita': r.cita, 'ambito': r.ambito, 'texto': r.texto}
            for r in REGLAS if pedidas is None or r.id in pedidas]


#: 082:RF-124: las clases de una medida de DIgSILENT de una variante (``medidas_por_variante.jsonl`` de la escalera).
CLASES_DE_MEDIDA = ('cumple', 'no_cumple', 'no_aplicada', 'carga_nueva_sin_tension', 'error_de_creacion')
#: Las que no juzgan la obra: para los agentes no entrenan; para el oráculo, ``no_aplicada`` y
#: ``carga_nueva_sin_tension`` son etiquetas negativas de DIgSILENT (082:RF-124).
CLASES_SIN_JUICIO_DE_OBRA = frozenset({'no_aplicada', 'carga_nueva_sin_tension', 'error_de_creacion'})
CLASES_NEGATIVAS_DEL_ORACULO = frozenset({'no_cumple', 'no_aplicada', 'carga_nueva_sin_tension'})


def clase_de_medida(medida: Mapping[str, Any]) -> str:
    """082:RF-124, 081:RF-101: la clase de una medida de una variante en DIgSILENT.

    ``no_aplicada``: la obra quedó inactiva en «Con proyecto» (su ``error`` empieza por «no aplicada»).
    ``carga_nueva_sin_tension``: alguna carga nueva sin tensión (``u_cargas`` con ``None``, o un motivo «a ? p.u.»).
    ``error_de_creacion``: otro error al crear la obra. Si no, ``cumple`` o ``no_cumple`` por ``maxima`` o ``cumple``."""
    error = str(medida.get('error') or '').strip()
    if medida.get('no_aplicada') or error.lower().startswith('no aplicada'):
        return 'no_aplicada'
    u_cargas = medida.get('u_cargas')
    sin_tension = isinstance(u_cargas, Mapping) and any(v is None for v in u_cargas.values())
    if sin_tension or any('? p.u.' in str(m) for m in medida.get('motivos') or ()):
        return 'carga_nueva_sin_tension'
    if error:
        return 'error_de_creacion'
    cumple = medida.get('cumple', medida.get('maxima'))
    return 'cumple' if cumple is True else 'no_cumple'
