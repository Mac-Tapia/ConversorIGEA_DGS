"""Spec 114, RF-144 y RF-145: el flujo del PIT que conocen los agentes (MADRL, el asistente, el oráculo y el
pronóstico), y la puerta por la que una propuesta del agente entra en él.

El flujo es el del conversor (orden del usuario del 2026-12-09): F-100 con sus entradas cargadas en la web y el
pronóstico hasta el F-121 → copia del .pfd vigente → diagnóstico → alternativas (la escalera del oráculo con al menos
tres, la propuesta de MADRL y el aplazamiento) → variaciones por periodo, año y obra → el caso ``20xx_P`` confirmado en
DIgSILENT → F-200/F-300 y el .pfd. Las obras solo entran por la escalera, y las del PIT aprobado son vinculantes.

Este módulo no calcula ninguna etapa: lee el estado de :func:`adaptadores.pit.procedimiento.procedimiento` (107, que
no se toca), la escalera (:mod:`adaptadores.pit.escalera`) y la confirmación, y dice en qué etapa está el estudio y qué
le falta. Un agente que propone obras antes del diagnóstico, o sin la familia y la versión de su modelo, se rechaza
nombrando la etapa que falta: el 2026-12-03 el agente en sombra proponía obras sin diagnóstico del año, y nadie sabía
contra qué red se habían elegido.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from convertersmartgrid.dominio.util import plural

__all__ = ['DURANTE_LA_ESCALERA', 'ETAPAS', 'FlujoPitError', 'admitir_propuesta', 'como_texto', 'estado_del_flujo',
           'propuestas_admitidas']


class FlujoPitError(ValueError):
    """Una propuesta que no puede entrar en el flujo del PIT en su etapa."""


#: Las etapas del PIT en su orden, con lo que hace cada una y de dónde sale su estado.
ETAPAS: tuple[dict[str, str], ...] = (
    {'id': 'f100', 'nombre': 'F-100: entradas en la web y pronóstico hasta el F-121',
     'descripcion': 'el libro de demanda del área con sus entradas cargadas en la web; el pronóstico llega hasta el '
                    'F-121 por barra, y de ahí salen las cargas concentradas de cada año'},
    {'id': 'pfd_vigente', 'nombre': 'copia del .pfd vigente',
     'descripcion': 'la red del área sale de una copia del .pfd del PIT vigente; el original no se toca'},
    {'id': 'diagnostico', 'nombre': 'diagnóstico',
     'descripcion': 'flujo de cada año con las obras vinculantes (las del PIT aprobado en su año) y lo que viola'},
    {'id': 'alternativas', 'nombre': 'alternativas',
     'descripcion': 'la escalera del oráculo plantea al menos tres alternativas; la propuesta de MADRL y el '
                    'aplazamiento compiten en ella como una más, y nada entra por fuera'},
    {'id': 'variaciones', 'nombre': 'variaciones por periodo, año y obra',
     'descripcion': 'la elegida se reparte en las variaciones de DIgSILENT por periodo, año de entrada y obra'},
    {'id': 'confirmacion', 'nombre': 'caso 20xx_P confirmado en DIgSILENT',
     'descripcion': 'DIgSILENT corre el caso de cada año con la elegida y confirma que cumple'},
    {'id': 'expediente', 'nombre': 'F-200/F-300 y el .pfd',
     'descripcion': 'los formatos del expediente y el .pfd del PIT nuevo, desde lo confirmado'},
)
_ORDEN = [e['id'] for e in ETAPAS]
#: Las etapas que tienen que estar hechas para que una propuesta del agente entre en la escalera.
_ANTES_DE_PROPONER = ('f100', 'pfd_vigente', 'diagnostico')


def _paso(proc: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None, ident: str) -> dict[str, Any]:
    # Los pasos de ``procedimiento()`` (107:RF-58) o la lista de ``pfd_pit.estado_del_flujo`` (107:RF-172).
    pasos = (proc or {}).get('pasos') if isinstance(proc, Mapping) else proc
    for p in pasos or ():
        if p.get('id') == ident:
            return dict(p)
    return {}


def _de_paso(paso: Mapping[str, Any], falta: str) -> dict[str, Any]:
    estado = str(paso.get('estado') or 'falta')
    salida = {'estado': estado if estado in ('hecho', 'listo', 'falta') else 'falta'}
    if salida['estado'] != 'hecho':
        salida['falta'] = str(paso.get('falta') or falta)
    return salida


def estado_del_flujo(proc: Mapping[str, Any] | None, *, escalera: Any = None,
                     plan: Mapping[str, Any] | None = None,
                     confirmado: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """114:RF-144: el estado de cada etapa del flujo del PIT y la etapa en curso (la primera que no está hecha).

    ``proc``: lo que devuelve ``procedimiento()``; ``escalera``: el ``EscaleraPit`` del área, si se corrió; ``plan``: lo
    que devuelve ``confirmacion_en_digsilent`` (las variaciones por año y obra); ``confirmado``: la lectura de
    DIgSILENT, ``{'cumple': bool, 'casos': [...]}``. Lo que no se da queda como falta, con lo que le falta."""
    etapas: dict[str, dict[str, Any]] = {}
    etapas['f100'] = _de_paso(_paso(proc, 'demanda'), 'el libro F-100 del área en la web')
    etapas['pfd_vigente'] = _de_paso(_paso(proc, 'red'), 'la copia del .pfd vigente del área')
    etapas['diagnostico'] = _de_paso(_paso(proc, 'diagnostico'), 'el diagnóstico de cada año')
    if escalera is not None and (escalera.eleccion or {}).get('ya_cumple'):
        etapas['alternativas'] = {'estado': 'hecho', 'detalle': 'con las vinculantes la red cumple: no hacen falta obras'}
    elif escalera is not None and (escalera.eleccion or {}).get('elegida'):
        avisos = [a for a in escalera.avisos if 'se piden al menos' in a]
        etapas['alternativas'] = {'estado': 'hecho', 'detalle': f'{len(escalera.candidatas)} {plural(len(escalera.candidatas), "alternativa", "alternativas")}; elegida '
                                                                f'{escalera.eleccion["elegida"]}',
                                  **({'avisos': avisos} if avisos else {})}
    else:
        etapas['alternativas'] = {'estado': 'listo' if etapas['diagnostico']['estado'] == 'hecho' else 'falta',
                                  'falta': 'la escalera del área con su elegida'}
    if plan and plan.get('elegida') and plan.get('casos') and plan.get('altas'):
        etapas['variaciones'] = {'estado': 'hecho', 'detalle': f'{len(plan["altas"])} {plural(len(plan["altas"]), "alta", "altas")} en '
                                                               f'{len(plan["casos"])} {plural(len(plan["casos"]), "caso", "casos")} por año'}
    elif etapas['alternativas'].get('detalle', '').startswith('con las vinculantes'):
        etapas['variaciones'] = {'estado': 'hecho', 'detalle': 'solo las vinculantes en su año'}
    else:
        etapas['variaciones'] = {'estado': 'listo' if etapas['alternativas']['estado'] == 'hecho' else 'falta',
                                 'falta': 'el plan de la elegida por periodo, año y obra'}
    if confirmado and confirmado.get('cumple'):
        etapas['confirmacion'] = {'estado': 'hecho', 'detalle': 'DIgSILENT confirma ' +
                                  ', '.join(str(c) for c in confirmado.get('casos') or ())}
    elif confirmado:
        etapas['confirmacion'] = {'estado': 'falta', 'falta': 'DIgSILENT no confirma la elegida: '
                                  + str(confirmado.get('motivo') or 'no cumple en algún caso')}
    else:
        etapas['confirmacion'] = {'estado': 'listo' if etapas['variaciones']['estado'] == 'hecho' else 'falta',
                                  'falta': 'los casos 20xx_P corridos en DIgSILENT'}
    exp = _de_paso(_paso(proc, 'expediente'), 'los formatos F-200/F-300 y el .pfd')
    # Un expediente sin la confirmación no cuenta como hecho del flujo: los formatos salen de lo confirmado.
    if exp['estado'] == 'hecho' and etapas['confirmacion']['estado'] != 'hecho':
        exp = {'estado': 'listo', 'falta': 'el expediente se emitió sin la confirmación en DIgSILENT'}
    etapas['expediente'] = exp
    lista = [{**e, **etapas[e['id']]} for e in ETAPAS]
    actual = next((e['id'] for e in lista if e['estado'] != 'hecho'), None)
    return {'etapas': lista, 'actual': actual, 'completo': actual is None}


def admitir_propuesta(flujo: Mapping[str, Any], propuesta: Mapping[str, Any]) -> dict[str, Any]:
    """114:RF-145: la propuesta de un agente MADRL entra en el flujo del PIT solo como alternativa de la escalera: con
    el F-100, la red y el diagnóstico hechos, sus escalones y sus cambios, y la familia y la versión del modelo que la
    propuso. Devuelve la propuesta para ``escalera_pit(propuestas=...)``; si no, :class:`FlujoPitError` con lo que
    falta."""
    por_id = {e['id']: e for e in flujo.get('etapas') or ()}
    for ident in _ANTES_DE_PROPONER:
        e = por_id.get(ident) or {}
        if e.get('estado') != 'hecho':
            nombre = next(x['nombre'] for x in ETAPAS if x['id'] == ident)
            raise FlujoPitError(f'la propuesta del agente no entra todavía: falta «{nombre}» '
                                f'({e.get("falta") or "sin estado"}); las obras solo entran por la escalera')
    modelo = propuesta.get('modelo') or {}
    if not (modelo.get('familia') and modelo.get('version')):
        raise FlujoPitError('la propuesta del agente no dice la familia y la versión de su modelo')
    if not propuesta.get('cambios') or not propuesta.get('escalones'):
        raise FlujoPitError('la propuesta del agente no trae sus escalones y sus cambios')
    return {'nombre': str(propuesta.get('nombre') or f'madrl {modelo["familia"]} {modelo["version"]}'),
            'escalones': list(propuesta['escalones']), 'cambios': list(propuesta['cambios']), 'origen': 'madrl',
            'modelo': {'familia': str(modelo['familia']), 'version': str(modelo['version'])}}


#: El flujo con el que corre la escalera: quien la llama ya tiene el F-100, la red y el diagnóstico de sus años.
DURANTE_LA_ESCALERA: dict[str, Any] = {'etapas': [{'id': i, 'estado': 'hecho'} for i in _ANTES_DE_PROPONER]}


def propuestas_admitidas(propuestas: Sequence[Mapping[str, Any]], flujo: Mapping[str, Any] | None = None
                         ) -> tuple[list[dict[str, Any]], list[str]]:
    """114:RF-145: las propuestas de la escalera del PIT; las del agente (``origen: madrl``) pasan por
    :func:`admitir_propuesta` y la que no entra se dice como aviso y no se mide: la escalera nunca se para por ella. Las
    del operador pasan como vienen."""
    salida: list[dict[str, Any]] = []
    avisos: list[str] = []
    for p in propuestas:
        if str(p.get('origen') or '') != 'madrl':
            salida.append(dict(p))
            continue
        try:
            salida.append(admitir_propuesta(flujo or DURANTE_LA_ESCALERA, p))
        except FlujoPitError as exc:
            avisos.append(f'propuesta del agente «{p.get("nombre") or "sin nombre"}» fuera: {exc}')
    return salida, avisos


def como_texto(flujo: Mapping[str, Any] | None = None, etapas: Sequence[Mapping[str, Any]] = ETAPAS) -> str:
    """El flujo del PIT en texto, para el asistente y la tarjeta del agente: cada etapa en su orden, con su estado si
    se da ``flujo``."""
    por_id = {e['id']: e for e in (flujo or {}).get('etapas') or ()}
    lineas = []
    for n, e in enumerate(etapas, 1):
        est = por_id.get(e['id'])
        cola = f' [{est["estado"]}{": " + est["falta"] if est.get("falta") else ""}]' if est else ''
        lineas.append(f'{n}. {e["nombre"]}: {e["descripcion"]}{cola}')
    return '\n'.join(lineas)
