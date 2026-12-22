"""Lo que los estudios de la spec 011 deciden sin DIgSILENT.

El guion ``tools/estudios_pf.py`` ejecuta cada estudio en «Sin proyecto» y en «Con
proyecto» y devuelve, por caso, alimentador y estudio, una **medida**: si converge, las
tensiones extremas, el elemento más cargado, la cabecera, las pérdidas y la lista de
barras y elementos con su valor. Aquí está todo lo que se hace con esas medidas y no
necesita PowerFactory, para poder probarlo con datos sorteados:

- qué estudios se ofrecen y cuáles no, con el dato que les falta (RF-23, RF-24);
- los límites de tensión y cargabilidad del perfil de empresa (RF-35);
- las violaciones de cada medida y las que solo aparecen con proyecto (RF-33, RF-34);
- la diferencia entre con proyecto y sin proyecto (RF-32);
- los dos ficheros de resultados, siempre iguales para las mismas medidas (RF-37).

Los límites no tienen valores de una empresa (constitución P13): sin perfil se usan
±5 % y 100 %, y el informe dice que son los de por defecto.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable, Mapping

from .studies import ESTUDIOS, Estudio
from ..dominio.util import escribir_csv  # noqa: F401 (049: lo comparte con protecciones sin importarse entre ellos)

#: Los estudios de esta iteración (usuario, 2026-10-11), en el orden del catálogo.
ESTUDIOS_011 = tuple(e.clave for e in ESTUDIOS if e.clave in {
    'flujo', 'flujo_desequilibrado', 'contingencias', 'troncal',
    'punto_apertura', 'perfil_tension', 'balance_fases'})

#: Estudios que el conversor ya ejecuta en DIgSILENT con lo cargado en la web (012:RF-83, RF-84). Vive aquí y no en
#: `entradas_estudios`, que es un adaptador: la aplicación no depende de él (test_capas, 2026-11-14).
CON_GUION = ('cortocircuito', 'cuasi_dinamica')
#: La red como se importó: referencia, sin estudios ni obras (RF-58).
CASO_BASE = 'Caso base'
SIN_PROYECTO = 'Sin proyecto'
CON_PROYECTO = 'Con proyecto'
#: Caso de las filas que dan con proyecto menos sin proyecto (RF-32).
DIFERENCIA = 'Diferencia (con − sin)'

#: Valores numéricos de una medida que se restan entre los dos casos.
VALORES = ('vm_min', 'vm_max', 'cargabilidad_max', 'cabecera_kw', 'cabecera_kvar', 'perdidas_kw')

COLUMNAS_RESULTADOS = (
    'caso', 'alimentador', 'estudio', 'converge', 'vm_min', 'vm_min_barra', 'vm_max',
    'vm_max_barra', 'mas_cargado', 'cargabilidad_max', 'cabecera_kw', 'cabecera_kvar',
    'perdidas_kw', 'violaciones', 'fuente_pu')
COLUMNAS_VIOLACIONES = (
    'caso', 'alimentador', 'estudio', 'tipo', 'elemento', 'valor', 'limite', 'nueva')


class EstudiosError(ValueError):
    """Petición de estudios o límites que no se pueden usar; el mensaje es para el operador."""


# --------------------------------------------------------------------------- catálogo
#: Los de la spec 012, junto a los de la 011 en «4.2 Estudios» (012:RF-1).
ESTUDIOS_012 = tuple(e.clave for e in ESTUDIOS if e.clave in {
    'fiabilidad', 'reconectadores', 'alojamiento', 'curvas_pv', 'condensadores'})
#: Entradas del catálogo que trae el libro de la empresa (spec 012): con el libro cargado
#: dejan de bloquear, y lo que falte lo dice ``datos_empresa.que_falta``.
_DEL_LIBRO = {'Tasa de falla (λ) y tiempo de reparación por tipo de elemento',
              'Tiempo de maniobra y de localización de falla',
              'Precios unitarios de conductor, estructura, SED y equipos de maniobra',
              'Coste de la energía (moneda/kWh) y tasa de actualización'}


def inventario_de_protecciones(libro, estudio: Estudio | None = None, tablas_fuente=None,
                               entradas: Iterable[str] = ()) -> dict[str, Any]:
    """Las entradas de las protecciones (049:RF-2): el libro, las filas de la fuente y si la
    impedancia de cortocircuito de la cabecera es real según el catálogo de su fuente o porque
    el operador la cargó desde la web (012:RF-79)."""
    from .protecciones import inventario_protecciones

    estudio = estudio or next(x for x in ESTUDIOS if x.clave == 'protecciones')
    impedancia = next((x for x in estudio.entradas if x.nombre.startswith('Potencia e impedancia')), None)
    real = impedancia is not None and (not impedancia.bloquea or impedancia.nombre in set(entradas))
    return inventario_protecciones(libro, tablas_fuente=tablas_fuente, impedancia_real=real)


def _faltan_protecciones(e: Estudio, libro, capacidades, perfil, entradas=()) -> tuple[list[str], str]:
    """049:RF-1, RF-2: la lista concreta de lo que falta a las protecciones, no «faltan curvas».

    Los dispositivos salen del libro de la empresa; la impedancia de la cabecera, del catálogo
    (por defecto en las tres fuentes); la versión y la licencia, de lo que comprobó el modo de
    capacidades de ``tools/protecciones_pf.py``; CTI y márgenes, del perfil. Disponible no lo
    pone entre los de 4.2 Estudios: tiene su propio apartado, con sus fallas y su coordinación.
    """
    from .protecciones import ProteccionesError, disponibilidad_protecciones

    inventario = inventario_de_protecciones(libro, e, entradas=entradas)
    try:
        d = disponibilidad_protecciones(inventario, capacidades or {}, perfil or {})
    except ProteccionesError as exc:
        return [str(exc)], f'faltan datos: {exc}'
    falta = d['faltan'] + d['bloqueos']
    return falta, ('faltan datos: ' + '; '.join(falta)) if falta else 'se ejecuta desde el apartado «Protecciones»'


def _que_le_falta(e: Estudio, libro, sin_licencia, capacidades=None, perfil=None,
                  entradas: Iterable[str] = ()) -> tuple[list[str], str]:
    """Lo que impide ofrecer un estudio y el motivo para el operador (011:RF-24, 012:RF-4, RF-19).

    ``entradas``: los ``Entrada.nombre`` que el operador cargó y confirmó en la web para el
    proyecto (012:RF-79, ``entradas_estudios.cumplidas``); dejan de faltar, como el libro.
    """
    from .datos_empresa import que_falta

    cargadas = set(entradas or ())
    if e.clase_pf in set(sin_licencia or ()):
        return [], f'no disponible: la licencia de DIgSILENT no incluye el módulo {e.clase_pf}'
    if e.clave == 'protecciones':
        return _faltan_protecciones(e, libro, capacidades, perfil, cargadas)
    if e.clave in ESTUDIOS_012:
        falta = [x.nombre for x in e.bloqueantes if x.nombre not in _DEL_LIBRO | cargadas] + que_falta(libro, e.clave)
    elif e.clave in ESTUDIOS_011:
        falta = [x.nombre for x in e.bloqueantes]
    else:
        falta = [x.nombre for x in e.bloqueantes if x.nombre not in cargadas]
        if falta:
            return falta, 'faltan datos: ' + '; '.join(falta)
        if e.clave in CON_GUION:
            return [], ''                                      # 012:RF-83, RF-84
        # 012:RF-80: con lo suyo cargado, el operador sabe que el dato ya está y qué queda.
        return [], ('datos cargados; su ejecución en DIgSILENT queda para la siguiente iteración'
                    if any(x.nombre in cargadas for x in e.entradas) else 'fuera de esta iteración')
    return falta, ('faltan datos: ' + '; '.join(falta)) if falta else ''


def estudios_ofrecidos(libro=None, sin_licencia=(), *, entradas: Iterable[str] = ()) -> tuple[Estudio, ...]:
    """Los de la 011 (RF-23) y los de la 012 que tienen sus datos y su licencia.

    ``libro``: el ``datos_empresa.Libro`` del proyecto, o ``None`` si no hay (012:RF-19).
    ``sin_licencia``: clases de orden que DIgSILENT rechazó por licencia (012:RF-4).
    ``entradas``: lo cargado en la web para el proyecto; con ello se ofrecen también el
    cortocircuito y la cuasi-dinámica (012:RF-79, RF-83, RF-84).
    """

    return tuple(e for e in ESTUDIOS if e.clave in ESTUDIOS_011 + ESTUDIOS_012 + CON_GUION
                 and not _que_le_falta(e, libro, sin_licencia, entradas=entradas)[1])


def estudios_no_ofrecidos(libro=None, sin_licencia=(), *, capacidades=None, perfil=None,
                          entradas: Iterable[str] = ()) -> list[dict[str, Any]]:
    """Los demás del catálogo con lo que les falta (011:RF-24, 012:RF-4, RF-19).

    Un estudio defendible que no está en la iteración (el flujo óptimo) no tiene dato
    faltante: se dice que queda fuera, en vez de inventarle uno. ``capacidades`` y ``perfil``
    son los de las protecciones (049:RF-1, RF-2): lo que comprobó DIgSILENT y los criterios.
    """
    ofrecidos = {e.clave for e in estudios_ofrecidos(libro, sin_licencia, entradas=entradas)}
    out = []
    for e in ESTUDIOS:
        if e.clave in ofrecidos:
            continue
        falta, motivo = _que_le_falta(e, libro, sin_licencia, capacidades, perfil, entradas)
        out.append({'clave': e.clave, 'nombre': e.nombre, 'falta': falta, 'motivo': motivo,
                    'modulo': e.clase_pf})
    return out


def validar_estudios(claves: Iterable[str], libro=None, sin_licencia=(), *,
                     entradas: Iterable[str] = ()) -> tuple[str, ...]:
    """Los pedidos, sin repetir y en el orden del catálogo; error si alguno no se ofrece."""
    pedidos = set(claves)
    if not pedidos:
        raise EstudiosError('Elija al menos un estudio.')
    ofrecidos = [e.clave for e in estudios_ofrecidos(libro, sin_licencia, entradas=entradas)]
    no = {o['clave']: o for o in estudios_no_ofrecidos(libro, sin_licencia, entradas=entradas)}
    malos = sorted(c for c in pedidos if c not in ofrecidos)
    if malos:
        partes = [f"{no[c]['nombre']} ({no[c]['motivo']})" if c in no else f'{c} (no existe)'
                  for c in malos]
        raise EstudiosError('No se pueden ejecutar: ' + '; '.join(partes) + '.')
    return tuple(c for c in ofrecidos if c in pedidos)


# --------------------------------------------------------------------------- límites
@dataclass(frozen=True)
class Limites:
    """Límites con que se juzga cada medida (RF-35)."""

    tension_min_pu: float
    tension_max_pu: float
    cargabilidad_max_pct: float
    origen: str = 'por defecto'
    """«perfil», «operador» o «por defecto»: el informe dice de dónde salen."""

    def __post_init__(self) -> None:
        for nombre in ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct'):
            v = getattr(self, nombre)
            if not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
                raise EstudiosError(f'El límite {nombre} tiene que ser un número positivo: {v!r}.')
        if not self.tension_min_pu < 1.0 < self.tension_max_pu:
            raise EstudiosError(
                f'Los límites de tensión tienen que dejar 1 p.u. dentro: '
                f'{self.tension_min_pu} – {self.tension_max_pu}.')

    def con(self, **cambios: float) -> 'Limites':
        """Los mismos límites con los que cambia el operador antes de ejecutar."""
        cambios = {k: v for k, v in cambios.items() if v is not None}
        return replace(self, **cambios, origen='operador') if cambios else self


#: Sin perfil: ±5 % y 100 %, los habituales de la norma, no los de una empresa.
LIMITES_POR_DEFECTO = Limites(0.95, 1.05, 100.0)

#: Clave del perfil de empresa con los límites de los estudios.
CLAVE_PERFIL = 'estudios'


def limites_de_perfil(ruta: Path | None = None) -> Limites:
    """Límites de la clave ``estudios`` de ``config/perfil_empresa.json``.

    Cada valor que el perfil no da toma el de por defecto. Un perfil con un valor
    imposible es un error, no se ignora: estudiar con un límite que nadie eligió daría
    violaciones que no son.
    """
    if ruta is None:
        # 002:RF-2: el perfil activo lo da el dominio, no el adaptador de la carpeta de DIgSILENT.
        from ..dominio.perfil_empresa import ruta_perfil_activo
        ruta = ruta_perfil_activo()
    ruta = Path(ruta)
    if not ruta.is_file():
        return LIMITES_POR_DEFECTO
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise EstudiosError(f'No se pudo leer el perfil de empresa {ruta.name}: {exc}') from exc
    seccion = datos.get(CLAVE_PERFIL) if isinstance(datos, dict) else None
    if not isinstance(seccion, dict) or not seccion:
        return LIMITES_POR_DEFECTO
    valores = {k: seccion[k] for k in ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct')
               if k in seccion}
    try:
        return replace(LIMITES_POR_DEFECTO, **valores, origen='perfil')
    except EstudiosError as exc:
        raise EstudiosError(f'{exc} (perfil {ruta.name}, clave {CLAVE_PERFIL!r})') from exc


# --------------------------------------------------------------------------- medidas
def violaciones(medida: Mapping[str, Any], limites: Limites) -> list[dict[str, Any]]:
    """Barras fuera de tensión y elementos sobrecargados de una medida (RF-33).

    Sin convergencia no hay valores que juzgar: la medida ya dice que no convergió.
    Orden: tipo y elemento, para que el fichero no dependa del orden de DIgSILENT.
    """
    if not medida.get('converge'):
        return []
    out = []
    # 063:RF-44, 042:RF-155: la tensión se juzga solo en las barras de media (``barras_mt`` de la medida); las de baja de
    # las SED quedan en ``barras`` como dato, no como violación. Usuario (2026-12-10): «solo en media tensión, no metas
    # para nada barra de baja tensión»; Nasca daba fuera de norma a LL202, LL203 y NA101 por sus barras de baja.
    media = medida.get('barras_mt')
    media = set(media) if media is not None else None
    for nombre, u in medida.get('barras') or ():
        if u is None or (media is not None and nombre not in media):
            continue
        if u < limites.tension_min_pu:
            out.append({'tipo': 'tension_baja', 'elemento': nombre, 'valor': u,
                        'limite': limites.tension_min_pu})
        elif u > limites.tension_max_pu:
            out.append({'tipo': 'tension_alta', 'elemento': nombre, 'valor': u,
                        'limite': limites.tension_max_pu})
    for nombre, clase, carga in medida.get('elementos') or ():
        if carga is not None and carga > limites.cargabilidad_max_pct:
            out.append({'tipo': 'sobrecarga', 'elemento': nombre, 'valor': carga,
                        'limite': limites.cargabilidad_max_pct,
                        **({'clase': clase} if clase else {})})                 # 091:RF-57
    return sorted(out, key=lambda v: (v['tipo'], v['elemento']))


def diferencia(con: Mapping[str, Any], sin: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Con proyecto menos sin proyecto, valor a valor (RF-32); sin dato, ``None``."""
    if sin is None:
        return None
    out = {}
    for k in VALORES:
        a, b = con.get(k), sin.get(k)
        out[k] = a - b if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None
    return out


def _clave(r: Mapping[str, Any]) -> tuple[str, str]:
    return r['alimentador'], r['estudio']


def _orden_estudio(clave: str) -> int:
    todos = ESTUDIOS_011 + ESTUDIOS_012
    return todos.index(clave) if clave in todos else len(todos)


def _ordenadas(filas: list[dict[str, Any]], *extra: str) -> list[dict[str, Any]]:
    return sorted(filas, key=lambda f: (f['caso'], f['alimentador'], _orden_estudio(f['estudio']),
                                        *(str(f[k]) for k in extra)))


def filas_resultados(resultados: Iterable[Mapping[str, Any]], limites: Limites) -> list[dict[str, Any]]:
    """Una fila por caso, alimentador y estudio, y la de la diferencia (RF-37)."""
    resultados = list(resultados)
    sin = {_clave(r): r for r in resultados if r['caso'] == SIN_PROYECTO}
    filas = []
    for r in resultados:
        fila = {c: r.get(c) for c in COLUMNAS_RESULTADOS}
        fila['violaciones'] = len(violaciones(r, limites))
        filas.append(fila)
        if r['caso'] == CON_PROYECTO:
            d = diferencia(r, sin.get(_clave(r)))
            if d is not None:
                base = sin[_clave(r)]
                filas.append({c: None for c in COLUMNAS_RESULTADOS} | d | {
                    'caso': DIFERENCIA, 'alimentador': r['alimentador'], 'estudio': r['estudio'],
                    'converge': bool(r.get('converge') and base.get('converge')),
                    'violaciones': fila['violaciones'] - len(violaciones(base, limites))})
    return _ordenadas(filas)


def filas_violaciones(resultados: Iterable[Mapping[str, Any]], limites: Limites) -> list[dict[str, Any]]:
    """Una fila por violación; las de con proyecto que no están sin proyecto, marcadas (RF-34)."""
    resultados = list(resultados)
    previas = {(*_clave(r), v['tipo'], v['elemento'])
               for r in resultados if r['caso'] == SIN_PROYECTO for v in violaciones(r, limites)}
    filas = []
    for r in resultados:
        for v in violaciones(r, limites):
            nueva = r['caso'] == CON_PROYECTO and (*_clave(r), v['tipo'], v['elemento']) not in previas
            filas.append({'caso': r['caso'], 'alimentador': r['alimentador'], 'estudio': r['estudio'],
                          **v, 'nueva': 'sí' if nueva else ''})
    return _ordenadas(filas, 'tipo', 'elemento')


def _pares(valores: Iterable[Any], partes: int) -> list[tuple]:
    """Las barras («nombre u») o los elementos («nombre clase carga») de una medida tal como vuelven de la web: el JSON
    del trabajo los da como listas o como texto; el nombre puede llevar espacios, el número va al final."""
    pares = []
    for x in valores or ():
        t = tuple(x.rsplit(' ', partes)) if isinstance(x, str) else tuple(x)
        if len(t) != partes + 1:
            continue
        pares.append((*t[:-1], None if t[-1] in (None, '', 'None') else float(t[-1])))
    return pares


def violaciones_vigentes(resultado: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """091:RF-49: las violaciones de un resultado de estudios ya hecho, juzgadas otra vez con el criterio vigente sobre
    sus medidas guardadas, sin volver a DIgSILENT; None si el resultado no trae sus medidas o sus límites.

    Nasca (usuario, 2026-12-10): la corrida de estudios hecha antes de que las barras de baja de las SED dejaran de
    juzgarse (042:RF-155) retomaba su diagnóstico viejo, y LL202, LL203 y NA101 salían fuera de norma por la baja."""
    medidas, lim = resultado.get('medidas'), resultado.get('limites')
    if not medidas or not lim:
        return None
    limites = Limites(**{k: lim[k] for k in ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct', 'origen')
                         if k in lim})
    normales = [{**m, 'barras': _pares(m.get('barras'), 1), 'elementos': _pares(m.get('elementos'), 2)}
                for m in medidas]
    return filas_violaciones(normales, limites)


