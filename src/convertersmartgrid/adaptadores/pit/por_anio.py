"""El PIT año a año, con la metodología de los estudios por año del corto plazo y del PIDE (107:RF-44 a RF-51).

Usuario, 2026-12-05: «esta misma metodología es para PIT, solo que según normativa». La metodología es la de la spec
030 con la escalera de la 042: el año 1 con su demanda; cada año siguiente recalibrado con la suya; las obras decididas
se heredan con su año de entrada; solo se buscan obras para lo que aún no cumple; si una obra corta deja de aguantar,
entra la definitiva; y cada año deja sus casos «Sin proyecto», «Cargas nuevas» y «Con proyecto».

Lo propio del PIT sale de la norma, nunca de una constante: los años (art. 5.9.4, el año 1 es el primero pedido) y el
horizonte de la comparación (art. 3.14) del registro normativo (``dominio/pit/norma.py``, 107:RF-20); la demanda de
cada SET y año del estudio PIT (107:RF-9), la de diagnóstico para el flujo y la regulatoria (F-112) al lado; las
alternativas por valor presente (``alternativas.evaluar``, 107:RF-5). El ámbito es el área de demanda del perfil.

La regla de herencia (``_obras_hasta``) tiene la semántica de ``pide_corto_plazo.obras_hasta`` de la 030: el «Con
proyecto» de un año ve las obras que entraron hasta él y ninguna posterior. Cuando el commit de la 030 esté en la
rama, esta función pasa a ser la suya (107 T64): un solo motor por año.
"""
from __future__ import annotations

import copy
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence

from ...aplicacion.pit.red_area import RedArea
from ...dominio.pit import PitError
from ...dominio.pit import norma
from ...dominio.pit.ambito import AreaPit
from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import aplicar, evaluar
from .diagnostico import AnioDiagnostico, agregar_demanda, diagnosticar

__all__ = ['CASOS', 'EstudioPorAnios', 'anios_del_estudio', 'carpeta_del_anio', 'demanda_por_anio',
           'estudiar_por_anios']

#: 107:RF-50: los tres casos de cada año, con el nombre que tienen en el corto plazo de la 030 (``NOMBRE_DEL_CASO``).
CASOS = {'sin': 'Sin proyecto', 'cargas': 'Cargas nuevas', 'con': 'Con proyecto'}
#: La carpeta raíz de los casos del PIT, aparte de la del PIDE (107:RF-1).
RAIZ_CASOS = 'PIT'


def anios_del_estudio(registro: RegistroNormativo | None, pedidos: Iterable[int],
                      fecha: str | None = None) -> dict[str, Any]:
    """107:RF-51: los años del estudio y el horizonte de la comparación, del registro normativo.

    Los años son los de la programación de la demanda (art. 5.9.4) con el año 1 en el primero pedido; el horizonte, el
    de las alternativas (art. 3.14). Sin cualquiera de las dos reglas el estudio por años no corre: nombra la que falta
    en vez de suponer años o un horizonte."""
    pedidos = sorted({int(a) for a in pedidos})
    if not pedidos:
        raise PitError('el estudio por años necesita al menos un año pedido: el primero es el año 1 de la norma')
    faltan = [c for c in (norma.ANIOS, norma.HORIZONTE) if norma.valor(registro, c, fecha) is None]
    if faltan:
        raise PitError(f'el registro normativo no trae {faltan}: el PIT por años toma de la norma sus años (art. 5.9.4) '
                       'y su horizonte (art. 3.14), y no los supone')
    anios, avisos = norma.anios_de_programacion(registro, pedidos, fecha)
    primero = pedidos[0]
    return {'anios': anios, 'primero': primero, 'relativo': {a: a - primero + 1 for a in anios},
            'horizonte': int(norma.valor(registro, norma.HORIZONTE, fecha)), 'avisos': avisos,
            'reglas': [norma.ANIOS, norma.HORIZONTE]}


def carpeta_del_anio(relativo: int) -> str:
    """107:RF-50: la carpeta de los casos de un año: «PIT/Año NN», con NN el año del horizonte de la norma."""
    return f'{RAIZ_CASOS}/Año {int(relativo):02d}'


def _nuevas_hasta(cargas_nuevas: Sequence[Mapping[str, Any]], anio: int) -> list[dict[str, Any]]:
    """Las filas de demanda de las cargas nuevas que entraron hasta ``anio`` (acumuladas, como en la 030: RF-18)."""
    out = []
    for c in cargas_nuevas:
        for clave in ('alimentador', 'anio', 'p_kw'):
            if c.get(clave) in (None, ''):
                raise PitError(f'la carga nueva {c.get("nombre") or "sin nombre"} no trae «{clave}»')
        if int(c['anio']) <= int(anio):
            out.append({'alimentador': str(c['alimentador']), 'anio_calendario': int(anio), 'p_kw': float(c['p_kw']),
                        'q_kvar': float(c.get('q_kvar') or 0.0), 'carga_nueva': str(c.get('nombre') or '')})
    return out


def _por_set(area: AreaPit, filas: Iterable[Mapping[str, Any]]) -> dict[int, dict[str, float]]:
    """Año → SET → MW de diagnóstico, sumando sus alimentadores (la suma de alimentadores es la de diagnóstico, RF-9)."""
    set_de = {a: s for s, alims in area.set_alimentadores.items() for a in alims}
    out: dict[int, dict[str, float]] = {}
    for f in filas:
        s = set_de.get(str(f.get('alimentador')))
        if s is not None:
            por = out.setdefault(int(f['anio_calendario']), {})
            por[s] = por.get(s, 0.0) + float(f['p_kw']) / 1000
    return out


def _regulatoria(cadena: Mapping[str, Any] | None, primero: int) -> dict[int, dict[str, float]]:
    """Año → SET → MW regulatorios del F-112 (``demanda_cadena.cadena_regulatoria``): el índice k de su serie es el año
    k del horizonte de la norma, y el año 1 es el primero pedido."""
    out: dict[int, dict[str, float]] = {}
    for fila in ((cadena or {}).get('filas') or {}).get('F-112') or ():
        for k, p in enumerate(fila.get('potencia_mw') or ()):
            if p is None:
                continue
            por = out.setdefault(primero - 1 + k, {})
            por[str(fila['set'])] = por.get(str(fila['set']), 0.0) + float(p)
    return out


def demanda_por_anio(area: AreaPit, filas: Sequence[Mapping[str, Any]], anios: Sequence[int], primero: int, *,
                     cargas_nuevas: Sequence[Mapping[str, Any]] = (),
                     cadena: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """107:RF-45: la demanda de cada año del estudio PIT, por SET.

    ``diagnostico``: la del flujo (suma de alimentadores de la proyección); ``con_nuevas``: más las cargas nuevas
    acumuladas hasta el año; ``regulatoria``: la del F-112, al lado y sin mezclarla. El aviso compara las dos por SET y
    año en %, sin corregir ninguna (aclaración de RF-9)."""
    base = _por_set(area, [f for f in filas if int(f['anio_calendario']) in set(anios)])
    nuevas = _por_set(area, [n for a in anios for n in _nuevas_hasta(cargas_nuevas, a)])
    regulatoria = _regulatoria(cadena, primero)
    out = {'diagnostico': {}, 'con_nuevas': {}, 'regulatoria': {}, 'avisos': []}
    for a in anios:
        diag = base.get(a, {})
        out['diagnostico'][a] = dict(sorted(diag.items()))
        con = dict(diag)
        for s, p in nuevas.get(a, {}).items():
            con[s] = con.get(s, 0.0) + p
        out['con_nuevas'][a] = dict(sorted(con.items()))
        reg = regulatoria.get(a, {})
        out['regulatoria'][a] = dict(sorted(reg.items()))
        for s in sorted(set(reg) & set(diag)):
            if diag[s]:
                out['avisos'].append(f'SET {s}, año {a}: potencia regulatoria (F-112) {reg[s]:.3f} MW frente a la de '
                                     f'diagnóstico {diag[s]:.3f} MW ({(reg[s] - diag[s]) / diag[s]:+.1%}); las dos se '
                                     'informan y ninguna se corrige')
    return out


@dataclass
class Obra:
    """Una obra decidida por el estudio: la alternativa elegida, el año en que entra y, si la sustituye otra, el año
    en que sale (107:RF-48, RF-49)."""

    nombre: str
    anio_entrada: int
    cambios: list[dict[str, Any]]
    atiende: list[str] = field(default_factory=list)
    definitiva: bool = False
    sustituye: list[str] = field(default_factory=list)
    retirada: int | None = None
    motivo: str = ''


@dataclass
class EstudioPorAnios:
    area: str
    motor: str
    anios: list[dict[str, Any]] = field(default_factory=list)
    obras: list[Obra] = field(default_factory=list)
    horizonte: int | None = None
    reglas: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    no_cumplen: list[int] = field(default_factory=list)
    cancelado: bool = False

    def obras_del_anio(self, anio: int) -> list[str]:
        """107:RF-47: las obras del «Con proyecto» de ``anio``."""
        return [o.nombre for o in _obras_hasta(self.obras, anio)]

    def cambios_programados(self) -> list[dict[str, Any]]:
        """107:RF-49: cada cambio de cada obra con su año de entrada (``anio``), como lo leen ``unifilar.ingresos_de``
        y, con ``para_programa``, ``programa.programar``; y la baja de cada alta de una obra retirada, en su año."""
        out = []
        for o in self.obras:
            for c in o.cambios:
                out.append({**c, 'anio': o.anio_entrada, 'obra': o.nombre})
            if o.retirada is not None:
                por = next((x.nombre for x in self.obras if o.nombre in x.sustituye
                            and x.anio_entrada == o.retirada), '')
                out += [{**c, 'accion': 'baja', 'anio': o.retirada, 'obra': o.nombre,
                         'descripcion': f'sale por {por}' if por else 'retirada'}
                        for c in o.cambios if c.get('accion') == 'alta']
        return out

    def tabla_de_obras(self) -> list[dict[str, Any]]:
        """107:RF-50: obra → año de entrada → caso y escenario del «Con proyecto» de ese año (y su retiro, si lo hay)."""
        caso_de = {f['anio']: f['casos']['con'] for f in self.anios}
        filas = []
        for o in sorted(self.obras, key=lambda x: (x.anio_entrada, x.nombre)):
            c = caso_de.get(o.anio_entrada) or {}
            filas.append({'obra': o.nombre, 'anio_entrada': o.anio_entrada, 'caso': c.get('caso'),
                          'escenario': c.get('escenario'), 'carpeta': c.get('carpeta'), 'retirada': o.retirada,
                          'definitiva': o.definitiva})
        return filas

    def como_dict(self) -> dict[str, Any]:
        return {'area': self.area, 'motor': self.motor, 'horizonte': self.horizonte, 'reglas': self.reglas,
                'anios': self.anios, 'obras': [asdict(o) for o in self.obras], 'tabla_de_obras': self.tabla_de_obras(),
                'avisos': self.avisos, 'no_cumplen': self.no_cumplen, 'cancelado': self.cancelado}


def para_programa(cambio: Mapping[str, Any]) -> dict[str, Any]:
    """Un cambio de ``cambios_programados`` en la forma de ``programa.programar``: el id del elemento en lugar del
    elemento (107:RF-6 con el año de entrada de RF-49)."""
    e = cambio['elemento']
    return {'accion': cambio['accion'], 'elemento': e['id'] if isinstance(e, Mapping) else e,
            'tipo': e.get('tipo', '') if isinstance(e, Mapping) else '', 'anio': cambio['anio'],
            'titular': cambio.get('titular'), 'instalacion': cambio.get('instalacion') or '',
            'descripcion': cambio.get('descripcion') or ''}


def _obras_hasta(obras: Sequence[Obra], anio: int) -> list[Obra]:
    """107:RF-47 (la semántica de ``pide_corto_plazo.obras_hasta``, 030:RF-19): las que entraron hasta ``anio`` y no
    salieron, ninguna posterior."""
    return [o for o in obras if o.anio_entrada <= int(anio) and (o.retirada is None or o.retirada > int(anio))]


def _red_con(red: RedArea, obras: Sequence[Obra]) -> RedArea:
    cambios = [c for o in obras for c in o.cambios]
    return aplicar(red, cambios) if cambios else red


def _problemas(ad: AnioDiagnostico | None) -> list[dict[str, Any]]:
    """Lo que no cumple en un año: las violaciones del caso base y de cada N-1 que exige la norma, y si no converge."""
    if ad is None:
        return []
    out = []
    for caso in [ad.base, *ad.contingencias]:
        if not caso.converge:
            out.append({'caso': caso.caso, 'elemento': None, 'magnitud': 'no_converge'})
        out += [{'caso': caso.caso, **v} for v in caso.violaciones]
    return out


def _elementos(problemas: Iterable[Mapping[str, Any]]) -> set[str]:
    return {str(p['elemento']) for p in problemas if p.get('elemento')}


def estudiar_por_anios(area: AreaPit, red: RedArea, filas: Sequence[Mapping[str, Any]], anios_pedidos: Iterable[int],
                       limites: Mapping[str, Mapping[str, Any]], registro: RegistroNormativo,
                       alternativas: Sequence[Mapping[str, Any]], tablas: Mapping[str, Any], *,
                       cargas_nuevas: Sequence[Mapping[str, Any]] = (), cadena: Mapping[str, Any] | None = None,
                       tension: Mapping[str, Any] | None = None, fecha: str | None = None, motor: str = 'abierto',
                       ubicacion: str = '', cancel: threading.Event | None = None,
                       on_progress: Callable[[int, int, int], None] | None = None) -> EstudioPorAnios:
    """107:RF-44 a RF-51: el PIT año a año.

    Por cada año del horizonte normativo, en orden: «Sin proyecto» (la red sin obras y la demanda del año), «Cargas
    nuevas» (más las cargas nuevas que entraron hasta él) y «Con proyecto» (más las obras heredadas). Si «Con proyecto»
    no cumple, se buscan obras solo para lo que no cumple (``atiende``), se valoran por valor presente desde ese año
    hasta el horizonte de la norma y entra la primera que deja cumplir el año; si lo que falla lo atendía una obra
    heredada, esa obra dejó de aguantar y se busca entre las definitivas que la sustituyen."""
    resueltos = anios_del_estudio(registro, anios_pedidos, fecha)
    anios, primero = resueltos['anios'], resueltos['primero']
    estudio = EstudioPorAnios(area.codigo, motor, horizonte=resueltos['horizonte'], reglas=list(resueltos['reglas']),
                              avisos=list(resueltos['avisos']))
    demanda = demanda_por_anio(area, filas, anios, primero, cargas_nuevas=cargas_nuevas, cadena=cadena)
    estudio.avisos += demanda['avisos']
    nombres = [str(a.get('nombre') or '') for a in alternativas]
    if '' in nombres or len(set(nombres)) != len(nombres):
        raise PitError(f'cada alternativa del estudio lleva un nombre único: {nombres}')
    filas_de = {a: [f for f in filas if int(f['anio_calendario']) == a] for a in anios}
    fp = norma.factor_potencia(registro, fecha)

    def diagnostico(red_x: RedArea, filas_x: list[Mapping[str, Any]], anio: int) -> tuple[AnioDiagnostico | None, Any]:
        d = diagnosticar(area, red_x, filas_x, [anio], limites, motor=motor, tension=tension, registro=registro,
                         anios_resueltos=True)
        return (d.anios[0] if d.anios else None), d

    def caso(rol: str, anio: int, ad: AnioDiagnostico | None, d: Any, obras: Sequence[Obra]) -> dict[str, Any]:
        k = resueltos['relativo'][anio]
        problemas = _problemas(ad)
        return {'caso': CASOS[rol], 'escenario': f'{CASOS[rol]} · año {k:02d} ({anio})', 'carpeta': carpeta_del_anio(k),
                'obras': [o.nombre for o in obras], 'converge': bool(ad and ad.base.converge),
                'sin_demanda': ad is None, 'demanda_mw': ad.demanda_mw if ad else None,
                'cumple': ad is not None and not problemas, 'problemas': problemas,
                'completo': bool(d.completo) if ad is not None else False}

    for i, anio in enumerate(anios):
        if cancel is not None and cancel.is_set():
            estudio.cancelado = True
            estudio.avisos.append(f'cancelado antes del año {anio}: quedan sin estudiar {anios[i:]}')
            break
        con_nuevas = filas_de[anio] + _nuevas_hasta(cargas_nuevas, anio)
        sin = caso('sin', anio, *diagnostico(red, list(filas_de[anio]), anio), ())
        cargas = caso('cargas', anio, *diagnostico(red, con_nuevas, anio), ())
        heredadas = _obras_hasta(estudio.obras, anio)
        ad, d = diagnostico(_red_con(red, heredadas), con_nuevas, anio)
        problemas = _problemas(ad)
        if ad is not None and problemas:
            _buscar_obras(estudio, area, red, filas, anios, anio, con_nuevas, limites, registro, alternativas,
                          tablas, cargas_nuevas, fp, fecha, motor, ubicacion, problemas, diagnostico)
            heredadas = _obras_hasta(estudio.obras, anio)
            ad, d = diagnostico(_red_con(red, heredadas), con_nuevas, anio)
        con = caso('con', anio, ad, d, heredadas)
        if not con['cumple']:
            estudio.no_cumplen.append(anio)
            if ad is None:
                estudio.avisos.append(f'año {anio}: sin demanda proyectada en el área {area.codigo}: no se estudia ni '
                                      'se extrapola')
            else:
                estudio.avisos.append(f'año {anio}: «Con proyecto» no cumple con las alternativas del estudio; falta '
                                      f'resolver {sorted(_elementos(con["problemas"])) or "lo que no converge"}')
        estudio.anios.append({'anio': anio, 'relativo': resueltos['relativo'][anio], 'carpeta': carpeta_del_anio(
            resueltos['relativo'][anio]), 'demanda_set_mw': demanda['con_nuevas'][anio],
            'demanda_diagnostico_set_mw': demanda['diagnostico'][anio],
            'demanda_regulatoria_set_mw': demanda['regulatoria'][anio],
            'casos': {'sin': sin, 'cargas': cargas, 'con': con}})
        if on_progress is not None:
            on_progress(i + 1, len(anios), anio)
    return estudio


def _buscar_obras(estudio: EstudioPorAnios, area: AreaPit, red: RedArea, filas: Sequence[Mapping[str, Any]],
                  anios: Sequence[int], anio: int, con_nuevas: list[Mapping[str, Any]],
                  limites: Mapping[str, Mapping[str, Any]], registro: RegistroNormativo,
                  alternativas: Sequence[Mapping[str, Any]], tablas: Mapping[str, Any],
                  cargas_nuevas: Sequence[Mapping[str, Any]], fp: float | None, fecha: str | None, motor: str,
                  ubicacion: str, problemas: list[dict[str, Any]], diagnostico: Callable[..., Any]) -> None:
    """107:RF-46 y RF-48: añade al estudio las obras que entran en ``anio`` hasta que el año cumple o no queda
    alternativa que ayude; cada una elegida por valor presente (``alternativas.evaluar``) en el horizonte de la norma."""
    usadas = {o.nombre for o in estudio.obras}
    # La demanda de la comparación: la de cada año desde este, con las cargas nuevas de cada uno (la misma para todas).
    futuros = [a for a in anios if a >= anio]
    filas_eval = [f for f in filas if int(f['anio_calendario']) in futuros]
    filas_eval += [n for a in futuros for n in _nuevas_hasta(cargas_nuevas, a)]
    demanda = agregar_demanda(area, red, filas_eval, factor_potencia=fp)
    while problemas:
        fallan = _elementos(problemas)
        heredadas = _obras_hasta(estudio.obras, anio)
        agotadas = [o for o in heredadas if fallan & set(o.atiende)]
        for o in agotadas:
            aviso = f'año {anio}: la obra «{o.nombre}» dejó de aguantar ({sorted(fallan & set(o.atiende))})'
            if aviso not in estudio.avisos:
                estudio.avisos.append(aviso)
        candidatas = [a for a in alternativas if str(a['nombre']) not in usadas
                      and (not a.get('atiende') or fallan & {str(x) for x in a['atiende']})]
        if agotadas:
            definitivas = [a for a in candidatas
                           if a.get('definitiva') is True or {o.nombre for o in agotadas} & set(a.get('sustituye') or ())]
            if definitivas:
                candidatas = definitivas
            else:
                estudio.avisos.append(f'año {anio}: no hay una alternativa definitiva para {[o.nombre for o in agotadas]};'
                                      ' se busca entre las demás')
        if not candidatas:
            return
        base = _red_con(red, heredadas)
        comp = evaluar(base, [{'nombre': a['nombre'], 'cambios': a.get('cambios') or []} for a in candidatas], demanda,
                       futuros, registro, tablas, fecha=fecha, motor=motor, ubicacion=ubicacion)
        estudio.avisos += [a for a in comp.avisos if a not in estudio.avisos]
        for nombre in comp.fuera_de_comparacion:
            estudio.avisos.append(f'año {anio}: la alternativa «{nombre}» queda fuera de la comparación (incompleta)')
        por_nombre = {str(a['nombre']): a for a in candidatas}
        elegida, mejor, resto = None, None, len(fallan)
        for nombre in comp.orden:
            alt = por_nombre[nombre]
            sale = set(alt.get('sustituye') or ())
            prueba = [o for o in heredadas if o.nombre not in sale] + [_obra(alt, anio)]
            ad, _d = diagnostico(_red_con(red, prueba), con_nuevas, anio)
            quedan = _problemas(ad) if ad is not None else problemas
            if not quedan:
                elegida, mejor = alt, quedan
                break
            if len(_elementos(quedan)) < resto and mejor is None:
                elegida, mejor, resto = alt, quedan, len(_elementos(quedan))
        if elegida is None:
            return
        obra = _obra(elegida, anio)
        for o in estudio.obras:
            if o.nombre in obra.sustituye and o.retirada is None and o.anio_entrada <= anio:
                o.retirada = anio
        estudio.obras.append(obra)
        usadas.add(obra.nombre)
        problemas = mejor or []


def _obra(alt: Mapping[str, Any], anio: int) -> Obra:
    cambios = [copy.deepcopy(dict(c)) for c in alt.get('cambios') or ()]
    return Obra(str(alt['nombre']), int(anio), cambios, [str(x) for x in alt.get('atiende') or ()],
                alt.get('definitiva') is True, [str(x) for x in alt.get('sustituye') or ()],
                motivo=str(alt.get('descripcion') or ''))
