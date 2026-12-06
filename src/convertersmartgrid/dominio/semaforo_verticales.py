"""Semáforo por vertical del producto: verde, ámbar o rojo (spec 100, RF-25 a RF-30).

Por qué. La matriz estudio × motor (100:RF-8) dice qué cálculo está validado, pero no cómo está cada vertical entera:
el 05-12, para decidir qué entraba en producción (Plan a producción, PM-24), había que cruzar a mano el estado de las
specs, sus tareas abiertas y la última aceptación. Aquí se declara qué specs sostienen cada vertical y el color sale de
esas mismas fuentes, nunca de lo que alguien escriba:

- rojo: alguna spec no está «implementada» ni «cumplida» (queda código o una corrida que no es de DIgSILENT), su estado
  no se lee, o la última evidencia de la vertical falló;
- ámbar: no está en rojo, pero quedan tareas abiertas (las de DIgSILENT de una spec «implementada») o, si la aceptación
  de la versión la recorre, la versión en uso no tiene su sello;
- verde: lo demás.

Puro, como la matriz: quien lo llama le da cómo leer el estado y las tareas abiertas de una spec, la versión en uso, los
sellos y los informes de aceptación. Ningún nombre ni valor de una empresa.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

COLORES = ('verde', 'ambar', 'rojo')
#: Estados de spec (033) con el código hecho: «implementada» solo espera tareas de DIgSILENT.
CON_CODIGO = ('implementada', 'cumplida')
ACEPTADO = 'aceptado'


@dataclass(frozen=True)
class Vertical:
    clave: str
    nombre: str
    specs: tuple[str, ...]
    #: La aceptación de la versión (100:RF-2) la recorre: sus casos convierten, importan y calibran cada fuente.
    aceptacion: bool = False


#: Las verticales en el orden en que el operador recorre el producto. Las specs son las que sostienen lo que la web
#: ofrece en cada una; la prueba comprueba que existen y no están retiradas.
VERTICALES: tuple[Vertical, ...] = (
    Vertical('calibracion', 'Calibración', ('006', '014', '015', '025', '028', '035', '039', '041', '057', '083',
                                            '091', '094', '095', '101'), aceptacion=True),
    Vertical('con_proyecto', '«Con proyecto»', ('007', '037', '042', '052', '087', '098')),
    Vertical('pit', 'PIT', ('107',)),
    Vertical('vad', 'VAD', ('108',)),
    Vertical('vnr', 'VNR', ('023', '080', '108')),
    Vertical('pide', 'PIDE', ('030', '072')),
    Vertical('pronostico', 'Pronóstico', ('029', '031', '046', '089')),
    Vertical('asistente', 'Asistente', ('026', '047', '067', '069', '070', '075', '076', '077', '079', '085', '097')),
    Vertical('agentes', 'Agentes', ('050', '074', '114')),
)

LectorEstado = Callable[[str], str | None]
LectorAbiertas = Callable[[str], Sequence[Mapping[str, Any]]]


def lectores_del_recurso(datos: Mapping[str, Any]) -> tuple[LectorEstado, LectorAbiertas]:
    """100:RF-30: cómo leer el estado y las tareas abiertas de una spec del recurso ``recursos/estado_specs.json``
    (``estados`` y ``abiertas`` por número). Lo que falta se lee como ``None`` (estado) o como ninguna tarea."""
    estados = datos.get('estados') if isinstance(datos, Mapping) else None
    abiertas = datos.get('abiertas') if isinstance(datos, Mapping) else None
    estados = estados if isinstance(estados, Mapping) else {}
    abiertas = abiertas if isinstance(abiertas, Mapping) else {}

    def estado_de(n: str) -> str | None:
        valor = estados.get(n)
        return valor if isinstance(valor, str) else None

    def abiertas_de(n: str) -> list[dict[str, Any]]:
        lista = abiertas.get(n)
        return [{'id': str(t.get('id')), 'digsilent': bool(t.get('digsilent'))}
                for t in lista if isinstance(t, Mapping)] if isinstance(lista, list) else []

    return estado_de, abiertas_de


def _instante(valor: Any) -> datetime | None:
    try:
        fecha = datetime.fromisoformat(str(valor))
    except (TypeError, ValueError):
        return None
    return fecha if fecha.tzinfo else fecha.astimezone()


def _fecha(iso: Any) -> str:
    """«2026-11-28T…» → «28-11-2026», como escribe las fechas el operador."""
    partes = str(iso or '')[:10].split('-')
    return '-'.join(reversed(partes)) if len(partes) == 3 else str(iso or '')


def evidencia_de_informe(informe: Mapping[str, Any]) -> dict[str, Any] | None:
    """Un informe de la aceptación (o su sello) como evidencia: cuándo terminó, de qué versión y qué casos fallaron."""
    casos = informe.get('casos')
    if not isinstance(casos, Mapping) or not casos:
        return None
    fallidos = sorted(c for c, r in casos.items() if not isinstance(r, Mapping) or r.get('estado') != ACEPTADO)
    fecha = informe.get('fin') or informe.get('fecha')
    return {'ok': not fallidos, 'fecha': str(fecha or ''), 'version': str(informe.get('version') or ''),
            'fallidos': fallidos}


def _ultima(informes: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    evidencias = [e for e in (evidencia_de_informe(i) for i in informes) if e is not None]
    con_fecha = [(e, _instante(e['fecha'])) for e in evidencias]
    fechadas = [(e, f) for e, f in con_fecha if f is not None]
    if fechadas:
        return max(fechadas, key=lambda x: x[1])[0]
    return evidencias[-1] if evidencias else None


def _color(v: Vertical, estado_de: LectorEstado, abiertas_de: LectorAbiertas, aceptacion_vigente: Any,
           ultima_aceptacion: Mapping[str, Any] | None, evidencia: dict | None) -> dict[str, Any]:
    rojos, ambares, specs = [], [], []
    for n in v.specs:
        estado, abiertas = estado_de(n), list(abiertas_de(n))
        specs.append({'spec': n, 'estado': estado, 'abiertas': abiertas})
        ids = ', '.join(t['id'] + (' (DIgSILENT)' if t.get('digsilent') else '') for t in abiertas)
        if estado is None:
            rojos.append(f'{n}: su estado no se puede leer')
        elif estado not in CON_CODIGO:
            rojos.append(f'{n} «{estado}»: queda código o una corrida por hacer' + (f' ({ids})' if ids else ''))
        elif abiertas:
            ambares.append(f'{n} «{estado}»: tareas abiertas {ids}')
    if v.aceptacion:
        if evidencia is not None and not evidencia['ok']:
            rojos.append(f"la última aceptación falló en {', '.join(evidencia['fallidos'])} "
                         f"({_fecha(evidencia['fecha'])})")
        if aceptacion_vigente is None:
            otra = (f"; la última sellada es la {str(ultima_aceptacion.get('version'))[:12]} del "
                    f"{_fecha(ultima_aceptacion.get('fecha'))}") if ultima_aceptacion else ''
            ambares.append(f'la versión en uso no tiene su aceptación sellada{otra}')
    color = 'rojo' if rojos else 'ambar' if ambares else 'verde'
    return {'clave': v.clave, 'nombre': v.nombre, 'color': color, 'motivos': rojos + ambares, 'specs': specs,
            'evidencia': evidencia if v.aceptacion else None}


def semaforo(estado_de: LectorEstado, abiertas_de: LectorAbiertas, *, version: str,
             aceptacion_vigente: Mapping[str, Any] | None, ultima_aceptacion: Mapping[str, Any] | None,
             informes: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """100:RF-26 a RF-29: el color de cada vertical con sus motivos, el estado y las tareas abiertas de cada spec, y la
    última aceptación sellada.

    ``aceptacion_vigente``: el sello aceptado de la versión en uso, o None (100:RF-21). ``ultima_aceptacion``: el sello
    aceptado más reciente de cualquier versión. ``informes``: los informes o sellos de aceptación cuyos casos son la
    evidencia de las verticales que recorre; manda el más reciente.
    """
    evidencia = _ultima(informes)
    verticales = [_color(v, estado_de, abiertas_de, aceptacion_vigente, ultima_aceptacion, evidencia)
                  for v in VERTICALES]
    ultima = None
    if ultima_aceptacion:
        version_sello = str(ultima_aceptacion.get('version') or '')
        ultima = {'version': version_sello, 'fecha': str(ultima_aceptacion.get('fecha') or ''),
                  'de_la_version_en_uso': bool(version_sello) and (version_sello == version
                                                                    or version.startswith(version_sello))}
    return {'version_en_uso': version, 'ultima_aceptacion': ultima, 'verticales': verticales,
            'resumen': {c: sum(1 for v in verticales if v['color'] == c) for c in COLORES}}
