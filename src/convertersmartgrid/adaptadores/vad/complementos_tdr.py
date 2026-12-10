"""El paso de la línea del VAD que arma las partes de los TdR que quedaban sin código (108:RF-145, T75 a T77).

Por qué existe. Las partes de 108:RF-123 a RF-144 (información de la empresa, compras, hora-hombre, costos unitarios,
COyM por actividades, organización, factores del numeral 8, caracterización, pilotos, zonificación, alternativas,
confiabilidad, Anexo 6 y Cuadro N° 18) se calculan cada una por su cuenta; sin este paso ninguna entraba en la línea
del estudio ni en su Informe. Aquí se evalúan todas desde «estudio.complementos_tdr» del caso, en su orden de
dependencias: la acreditación de los pilotos sustenta el plan SMI, los cargos adicionales ya calculados llenan el Anexo
3.8, el COyM por actividades da los Cuadros N° 28 y 29, y la modalidad con las etapas del SEA se comprueba al final con
las partes calculadas. Una parte que falla queda con su hueco y no tumba las demás (P6).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ...aplicacion.vad import VadError
from ...aplicacion.vad.complementos import Parte, cita, hueco, proteger
from ...aplicacion.vad.costos_actividades import coym_actividades, costos_unitarios, cuadros_28_29, organizacion
from ...aplicacion.vad.factores_vad import (caracterizacion, expansion_perdidas, incidencias_reajuste,
                                            proporciones_fee)
from ...aplicacion.vad.informacion_empresa import compras, hora_hombre, informacion_empresa
from ...aplicacion.vad.pilotos import (acreditacion, nuevas_tecnologias, plan_smi, seguimiento_calidad,
                                       tablas_adicionales)
from ...dominio.registro_normativo import RegistroNormativo
from .red_adaptada import alternativas, anexo6, confiabilidad, cuadro_18, modalidad_y_etapas, zonificacion

#: Sección del caso → (función, numeral principal de los TdR). Las que dependen de otra se evalúan aparte.
SECCIONES: dict[str, tuple[Callable[..., Parte], tuple[str, ...]]] = {
    'informacion_empresa': (informacion_empresa, ('vad.tdr.5',)),
    'compras': (compras, ('vad.tdr.5.4.a',)),
    'hora_hombre': (hora_hombre, ('vad.tdr.5.7',)),
    'costos_unitarios': (costos_unitarios, ('vad.tdr.6.7',)),
    'coym_actividades': (coym_actividades, ('vad.tdr.anexo.7',)),
    'organizacion': (organizacion, ('vad.tdr.6.14',)),
    'expansion_perdidas': (expansion_perdidas, ('vad.tdr.8.5',)),
    'proporciones_fee': (proporciones_fee, ('vad.tdr.8.6',)),
    'incidencias_reajuste': (incidencias_reajuste, ('vad.tdr.8.7',)),
    'caracterizacion': (caracterizacion, ('vad.tdr.anexo.4',)),
    'acreditacion': (acreditacion, ('vad.tdr.7.4',)),
    'seguimiento_calidad': (seguimiento_calidad, ('vad.tdr.7.3',)),
    'nuevas_tecnologias': (nuevas_tecnologias, ('vad.tdr.anexo7.6',)),
    'zonificacion': (zonificacion, ('vad.tdr.6.5',)),
    'alternativas': (alternativas, ('vad.tdr.anexo.5',)),
    'confiabilidad': (confiabilidad, ('vad.tdr.6.11',)),
    'anexo6': (anexo6, ('vad.tdr.anexo.6',)),
    'cuadro_18': (cuadro_18, ('vad.tdr.6.8.3',)),
}
#: Las que necesitan el resultado de otra parte o de los cargos adicionales.
DEPENDIENTES = ('plan_smi', 'tablas_adicionales', 'cuadros_28_29', 'modalidad_y_etapas')


def _sin_seccion(clave: str, unidades: tuple[str, ...]) -> Parte:
    return hueco(clave, unidades, f'el caso no trae «{clave}» en «estudio.complementos_tdr»')


def evaluar_complementos(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                         fecha: str | None = None, cargos: Mapping[str, Any] | None = None) -> dict[str, Parte]:
    """108:RF-145: cada parte de los TdR desde su sección del caso, o su hueco; los cargos adicionales ya calculados
    (``cargos_adicionales.json``) llenan las tablas del Anexo 3.8."""
    if not isinstance(datos, Mapping):
        raise VadError('«complementos_tdr» tiene que ser un objeto {parte: datos}')
    conocidas = set(SECCIONES) | set(DEPENDIENTES)
    extra = sorted(set(datos) - conocidas)
    if extra:
        raise VadError(f'«complementos_tdr» trae partes que los TdR no tienen: {", ".join(extra)}; las partes son '
                       f'{", ".join(sorted(conocidas))}')
    partes: dict[str, Parte] = {}
    for clave, (fn, unidades) in SECCIONES.items():
        d = datos.get(clave)
        partes[clave] = (_sin_seccion(clave, unidades) if d is None else
                         proteger(clave, unidades, fn, registro, d, periodo=periodo, fecha=fecha))
    acred = partes['acreditacion'].resultado if partes['acreditacion'].calculado else None
    d = datos.get('plan_smi')
    partes['plan_smi'] = (_sin_seccion('plan_smi', ('vad.tdr.7.2',)) if d is None else
                          proteger('plan_smi', ('vad.tdr.7.2',), plan_smi, registro, d, periodo=periodo, fecha=fecha,
                                   acreditados=acred))
    d = datos.get('tablas_adicionales')
    partes['tablas_adicionales'] = (
        _sin_seccion('tablas_adicionales', ('vad.tdr.anexo3.12',)) if d is None else
        proteger('tablas_adicionales', ('vad.tdr.anexo3.12',), tablas_adicionales, registro, d, periodo=periodo,
                 fecha=fecha, cargos=cargos or {}))
    d = datos.get('cuadros_28_29')
    coym = partes['coym_actividades']
    if d is None:
        partes['cuadros_28_29'] = _sin_seccion('cuadros_28_29', ('vad.tdr.6.16',))
    elif not coym.calculado:
        partes['cuadros_28_29'] = hueco('cuadros_28_29', ('vad.tdr.6.16',),
                                        f'sin el COyM por actividades: {coym.hueco}')
    else:
        partes['cuadros_28_29'] = proteger('cuadros_28_29', ('vad.tdr.6.16',), cuadros_28_29, coym.resultado,
                                           d.get('clientes_por_cargo') or {})
    d = datos.get('modalidad_y_etapas')
    partes['modalidad_y_etapas'] = (
        _sin_seccion('modalidad_y_etapas', ('vad.tdr.3',)) if d is None else
        proteger('modalidad_y_etapas', ('vad.tdr.3',), modalidad_y_etapas, registro, d, periodo=periodo,
                 fecha=fecha, partes=dict(partes)))
    return partes


def como_json(registro: RegistroNormativo, partes: Mapping[str, Parte], fecha: str | None = None) -> dict[str, Any]:
    """Las partes con la cita de cada unidad de los TdR que cubren (acto, numeral, página y líneas)."""
    return {k: {**p.como_dict(), 'citas': {u: cita(registro, u, fecha) for u in p.unidades}}
            for k, p in partes.items()}


def paso_de_linea(partes: Mapping[str, Parte]) -> dict[str, Any]:
    """El estado del paso: OK con todas las partes calculadas; PARCIAL con las que quedan y su hueco."""
    huecos = {k: p.hueco for k, p in partes.items() if not p.calculado}
    return {'estado': 'OK' if not huecos else 'PARCIAL',
            'calculadas': sorted(k for k, p in partes.items() if p.calculado), 'huecos': huecos}
