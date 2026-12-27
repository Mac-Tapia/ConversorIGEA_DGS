"""El PIT año a año, con la metodología de los estudios por año del corto plazo y del PIDE (107:RF-44 a RF-51).

Usuario, 2026-12-05: «esta misma metodología es para PIT, solo que según normativa». La metodología es la de la spec
030 con la escalera de la 042: el año 1 con su demanda; cada año siguiente recalibrado con la suya; las obras decididas
se heredan con su año de entrada; solo se buscan obras para lo que aún no cumple; si una obra corta deja de aguantar,
entra la definitiva; y cada año deja sus casos «Sin proyecto», «Cargas nuevas» y «Con proyecto».

Lo propio del PIT sale de la norma, nunca de una constante: los años (art. 5.9.4, el año 1 es el primero pedido) y el
horizonte de la comparación (art. 3.14) del registro normativo (``dominio/pit/norma.py``, 107:RF-20); la demanda de
cada SET y año del estudio PIT (107:RF-9), la de diagnóstico para el flujo y la regulatoria (F-112) al lado; las
alternativas por valor presente (``alternativas.evaluar``, 107:RF-5). El ámbito es el área de demanda del perfil.

La regla de herencia es la de la 030 (``pide_corto_plazo.obras_hasta``) y los casos llevan sus nombres
(``NOMBRE_DEL_CASO``): un solo motor por año (107 T64). Lo propio del PIT es la retirada de una obra sustituida por su
definitiva (RF-48), que se aplica antes de esa regla. ``plan_digsilent_por_anios`` lleva el resultado a
``tools/pit_pf.py``: una carpeta «PIT/Año NN» por año con sus tres casos y escenarios, y en «Con proyecto» las
variaciones de las obras heredadas, como ``tools/pide_pf.py`` con ``corto_plazo``.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable, Iterable, Mapping, Sequence

from ...aplicacion.modulos_estandar import CatalogoObras
from ...aplicacion.pide_corto_plazo import NOMBRE_DEL_CASO, obras_hasta
from ...aplicacion.pit.red_area import RedArea
from ...dominio.metodologia_entregables import metodologia
from ...dominio.pit import PitError
from ...dominio.pit import norma
from ...dominio.pit.ambito import AreaPit
from ...dominio.registro_normativo import RegistroNormativo
from ...dominio.util import nombre_seguro
from . import planeamiento
from .alternativas import aplicar, evaluar
from .calendario_obras import Consultas, mejor_calendario
from .diagnostico import AnioDiagnostico, agregar_demanda, diagnosticar, tipos_n1
from .escalera import escalera_pit, parametros_pit, red_con_vinculantes, remedios_de_tension
from .mejora_plan import mejorar
from .motores import EstudioCancelado, RepartoN1
from .obras_aprobadas import vinculantes_del_plan

__all__ = ['CASOS', 'EstudioPorAnios', 'anios_del_estudio', 'carpeta_del_anio', 'con_las_del_plan', 'demanda_por_anio',
           'estado_del_plan', 'estudiar_por_anios', 'plan_digsilent_por_anios', 'variaciones_del_anio']

#: 107:RF-50: los tres casos de cada año, los mismos del corto plazo de la 030 (107 T64: antes, una copia aparte).
CASOS = dict(NOMBRE_DEL_CASO)
#: La carpeta raíz de los casos del PIT, aparte de la del PIDE (107:RF-1).
RAIZ_CASOS = 'PIT'
#: El número con que la escalera distingue las obras nuevas de un mismo elemento (``…-PIT``, ``…-PIT2``).
_NUMERO = re.compile(r'(?<=-PIT)\d+$')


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
    #: 107 T64: la variación de DIgSILENT que la lleva al «Con proyecto» (la de la alternativa o, sin ella, su nombre).
    variacion: str = ''
    #: 107:RF-322: la de un plan ya aprobado; lo que lo completa no la quita, la aplaza ni la sustituye.
    fija: bool = False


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
    #: 114:RF-79, RF-85: las obras del PIT aprobado que entran en la red desde su año y no se vuelven a proponer.
    vinculantes: list[dict[str, Any]] = field(default_factory=list)
    #: 114:RF-78, RF-80: cada escalera que propuso obras (sin alternativas del operador), con su año: lo que DIgSILENT
    #: confirma después (``escalera.confirmacion_en_digsilent``).
    escaleras: list[dict[str, Any]] = field(default_factory=list)
    #: 107:RF-150, RF-151: el horizonte objetivo de la norma y las bajas de cada año.
    planeamiento: dict[str, Any] = field(default_factory=dict)
    #: 107:RF-296: los planes comparados, con su valor presente y el elegido (``planes.estudiar_planes``).
    planes: list[dict[str, Any]] = field(default_factory=list)
    #: 107:RF-307: el plan de la escalera antes de la mejora de RF-302, si esta lo cambió.
    sin_mejorar: EstudioPorAnios | None = field(default=None, repr=False)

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
                'avisos': self.avisos, 'no_cumplen': self.no_cumplen, 'cancelado': self.cancelado,
                'vinculantes': self.vinculantes, 'escaleras': self.escaleras, 'planeamiento': self.planeamiento,
                'planes': self.planes}


def para_programa(cambio: Mapping[str, Any]) -> dict[str, Any]:
    """Un cambio de ``cambios_programados`` en la forma de ``programa.programar``: el id del elemento en lugar del
    elemento (107:RF-6 con el año de entrada de RF-49)."""
    e = cambio['elemento']
    return {'accion': cambio['accion'], 'elemento': e['id'] if isinstance(e, Mapping) else e,
            'tipo': e.get('tipo', '') if isinstance(e, Mapping) else '', 'anio': cambio['anio'],
            'titular': cambio.get('titular'), 'instalacion': cambio.get('instalacion') or '',
            'descripcion': cambio.get('descripcion') or ''}


def _filas_de_obras(obras: Iterable[Obra]) -> list[dict[str, Any]]:
    """Las obras en la forma de la 030 (``variacion`` y ``anio``), con la retirada de la sustituida (RF-48)."""
    return [{'obra': o.nombre, 'variacion': o.variacion or o.nombre, 'anio': o.anio_entrada, 'retirada': o.retirada}
            for o in obras]


def variaciones_del_anio(filas: Sequence[Mapping[str, Any]], anio: int) -> list[str]:
    """107:RF-47 con 030:RF-19: las variaciones del «Con proyecto» de ``anio``. La regla es la de la 030
    (``obras_hasta``: las que entraron hasta él, ninguna posterior); antes se quitan las que salieron por su definitiva
    hasta ese año (RF-48), que la 030 no tiene. La usan el motor abierto y ``tools/pit_pf.py``."""
    vigentes = [f for f in filas if f.get('retirada') in (None, '') or int(f['retirada']) > int(anio)]
    return obras_hasta(vigentes, anio)


def _obras_hasta(obras: Sequence[Obra], anio: int) -> list[Obra]:
    """107:RF-47: las obras del año por la regla de la 030 (``variaciones_del_anio``), en el orden del estudio."""
    vigentes = set(variaciones_del_anio(_filas_de_obras(obras), anio))
    return [o for o in obras if (o.variacion or o.nombre) in vigentes
            and o.anio_entrada <= int(anio) and (o.retirada is None or o.retirada > int(anio))]


def estado_del_plan(area: AreaPit, red: RedArea, obras: Sequence[Obra], anios: Iterable[int], filas: Sequence[Mapping[str, Any]],
                    cargas_nuevas: Sequence[Mapping[str, Any]] = (), partida: Sequence[Mapping[str, Any]] = (),
                    factor_potencia: float | None = None) -> tuple[dict[int, RedArea], dict[int, dict[str, tuple[float, float]]]]:
    """107:RF-313: la red y la demanda de cada año del «Con proyecto» de un plan: la partida que ya entró, las obras hasta
    ese año y las cargas nuevas."""
    redes, demanda = {}, {}
    for a in map(int, anios):
        de_a = [f for f in filas if int(f['anio_calendario']) == a] + _nuevas_hasta(cargas_nuevas, a)
        if (cargas := agregar_demanda(area, red, de_a, factor_potencia=factor_potencia).get(a)):
            redes[a], demanda[a] = _red_con(red_con_vinculantes(red, partida, a), _obras_hasta(obras, a)), cargas
    return redes, demanda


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


def _sin_contingencias(*_a: Any) -> list[Any]:
    return []


def _caso_base(area: AreaPit, red: RedArea, filas: Sequence[Mapping[str, Any]], anio: int, limites: Mapping[str, Any],
               motor: str, tension: Any, registro: RegistroNormativo) -> tuple[float | None, list[dict[str, Any]]]:
    """107:RF-306: las pérdidas de un año y lo que no cumple sin contingencias; de módulo, para otro proceso."""
    d = diagnosticar(area, red, filas, [anio], limites, motor=motor, tension=tension, registro=registro, anios_resueltos=True,
                     n1=_sin_contingencias, hasta_fallar=True)
    ad = d.anios[0] if d.anios else None
    return (ad.base.perdidas_mw if ad is not None and ad.base.converge else None), _problemas(ad)


class _EstadoNormal(RepartoN1):
    """107:RF-327: el reparto de un estudio sin contingencias."""

    def __call__(self, *_a: Any, **_k: Any) -> list[Any]:
        return []


def obras_del_largo_plazo(estudiar: Callable[..., EstudioPorAnios], elegido: EstudioPorAnios, anios: Sequence[int],
                          anio_1: int, cancel: threading.Event | None = None) -> dict[str, Any]:
    """107:RF-327: las obras indicativas con que el plan elegido llega a ``anios``, posteriores a los del plan.

    El F-212 pide el flujo de la alternativa seleccionada hasta el año 30 y el plan se decide en 10. El 26-12, con la red del
    año 10 y la demanda del 30, ese flujo salía «no converge»: no era un resultado, faltaba la red de ese año. Se
    buscan con la misma escalera, en estado normal; no entran en el plan ni en su valor presente."""
    estrategia = next((p.get('estrategia') for p in elegido.planes if p.get('elegido')), None)
    if not anios or estrategia is None or elegido.cancelado:
        return {}
    dadas = {o.nombre for o in elegido.obras}
    e = estudiar(sorted(anios), anio_1=anio_1, obras_dadas=copy.deepcopy(elegido.obras), estrategia=estrategia,
                 n1=_EstadoNormal(1, cancel))
    return {'anios': [a['anio'] for a in e.anios], 'cambios': [
        {**c, 'anio': o.anio_entrada} for o in e.obras if o.nombre not in dadas for c in o.cambios],
        'obras': [o.nombre for o in e.obras if o.nombre not in dadas], 'no_cumplen': e.no_cumplen,
        'cancelado': e.cancelado, 'avisos': e.avisos}


def _elementos(problemas: Iterable[Mapping[str, Any]]) -> set[str]:
    return {str(p['elemento']) for p in problemas if p.get('elemento')}


def estudiar_por_anios(area: AreaPit, red: RedArea, filas: Sequence[Mapping[str, Any]], anios_pedidos: Iterable[int],
                       limites: Mapping[str, Mapping[str, Any]], registro: RegistroNormativo,
                       alternativas: Sequence[Mapping[str, Any]], tablas: Mapping[str, Any], *,
                       cargas_nuevas: Sequence[Mapping[str, Any]] = (), cadena: Mapping[str, Any] | None = None,
                       tension: Mapping[str, Any] | None = None, fecha: str | None = None, motor: str = 'abierto',
                       ubicacion: str = '', cancel: threading.Event | None = None,
                       on_progress: Callable[[int, int, int], None] | None = None,
                       catalogo: CatalogoObras | None = None, plan_aprobado: Mapping[str, Any] | None = None,
                       bajas: Sequence[Mapping[str, Any]] = (),
                       partida: Sequence[Mapping[str, Any]] = (), n1: RepartoN1 | None = None,
                       carga_ubicada: Mapping[str, Any] | None = None,
                       valoracion: Mapping[str, Any] | None = None, estrategia: str | None = None,
                       hechos: dict[str, Any] | None = None,
                       valorar: Callable[[EstudioPorAnios], Mapping[str, Any]] | None = None,
                       obras_dadas: Sequence[Obra] | None = None, cierres: bool = True,
                       anio_1: int | None = None) -> EstudioPorAnios:
    """107:RF-44 a RF-51: el PIT año a año.

    Por cada año del horizonte normativo, en orden: «Sin proyecto» (la red sin obras y la demanda del año), «Cargas
    nuevas» (más las cargas nuevas que entraron hasta él) y «Con proyecto» (más las obras heredadas). Si «Con proyecto»
    no cumple, se buscan obras solo para lo que no cumple (``atiende``), se valoran por valor presente desde ese año
    hasta el horizonte de la norma y entra la primera que deja cumplir el año; si lo que falla lo atendía una obra
    heredada, esa obra dejó de aguantar y se busca entre las definitivas que la sustituyen.

    La red de cada año (107:RF-151, 114:RF-79) lleva las obras del PIT aprobado (``plan_aprobado``, el F-305 leído por
    ``obras_aprobadas.leer_obras_del_plan``) desde su año, como vinculantes que nunca se recompiten, y sin las ``bajas``
    del Procedimiento de Altas y Bajas desde el año en que se van. Sin alternativas del operador, las obras las propone
    la escalera del PIT (114:RF-78) con los módulos del ``catalogo``; sin él, se dice y no se propone ninguna.

    ``estrategia`` (107:RF-296): una de ``escalera.CONJUNTOS``; las obras de cada año son las suyas, sin comparar, porque
    lo que se compara es el plan entero (``planes``). ``hechos``: los diagnósticos ya calculados, para compartirlos.
    ``valorar`` (107:RF-300, RF-302): el valor presente del plan; con él, el plan terminado se mejora entero
    (``mejora_plan``). ``obras_dadas`` (107:RF-309): un plan ya decidido; se estudia como es, sin buscar ni mejorar. Con
    ``estrategia`` (107:RF-319) es el plan del que se parte: la escalera completa el año que no cumple y se mejora entero.
    ``cierres`` (107:RF-318): si la escalera puede cerrar enlaces que hoy están abiertos. ``anio_1`` (107:RF-327): el año 1
    del plan, para estudiar justo los años pedidos aunque no sean de la programación de la norma."""
    resueltos = anios_del_estudio(registro, anios_pedidos if anio_1 is None else [anio_1], fecha)
    if anio_1 is not None:
        pedidos = sorted({int(a) for a in anios_pedidos})
        resueltos |= {'anios': pedidos, 'relativo': {a: a - int(anio_1) + 1 for a in pedidos}, 'avisos': []}
    anios, primero = resueltos['anios'], resueltos['primero']
    estudio = EstudioPorAnios(area.codigo, motor, horizonte=resueltos['horizonte'], reglas=list(resueltos['reglas']),
                              avisos=list(resueltos['avisos']))
    demanda = demanda_por_anio(area, filas, anios, primero, cargas_nuevas=cargas_nuevas, cadena=cadena)
    estudio.avisos += demanda['avisos']
    estudio.obras = list(obras_dadas or ())
    nombres = [str(a.get('nombre') or '') for a in alternativas]
    if '' in nombres or len(set(nombres)) != len(nombres):
        raise PitError(f'cada alternativa del estudio lleva un nombre único: {nombres}')
    filas_de = {a: [f for f in filas if int(f['anio_calendario']) == a] for a in anios}
    fp = norma.factor_potencia(registro, fecha)
    # 114:RF-85, RF-86: las obras del PIT aprobado, una por año e instalación. En el .pfd oficial ya están en los casos
    # de su año; en el motor abierto, sin sus altas, al menos su instalación y su escalón no se vuelven a proponer.
    # 107:RF-267: las obras de la red de partida que entran después del primer año traen sus altas.
    vinculantes = [*partida, *(vinculantes_del_plan(plan_aprobado) if plan_aprobado else [])]
    estudio.vinculantes = [{k: v[k] for k in ('nombre', 'anio', 'origen', 'instalacion', 'escalones')}
                           for v in vinculantes]
    bajas = _bajas_validas(estudio, registro, bajas, anios, fecha)

    def red_del_anio(anio: int) -> RedArea:
        """107:RF-151, 114:RF-79: la red del año, con las vinculantes que ya entraron y sin las bajas que ya salieron."""
        r = red_con_vinculantes(red, vinculantes, anio)
        if not bajas:
            return r
        elementos = [e for lista in r.elementos.values() for e in lista]
        presentes = {str(e.get('id')) for e in elementos}
        salen = [s for s in planeamiento.aplicar_bajas(registro, elementos, bajas, anio, fecha)['dados_de_baja']
                 if s in presentes]
        estudio.planeamiento.setdefault('bajas', {})[anio] = salen
        return aplicar(r, [{'accion': 'baja', 'elemento': s} for s in salen]) if salen else r

    n1 = n1 if n1 is not None else RepartoN1(cancel=cancel)
    hechos = {} if hechos is None else hechos

    def diagnostico(red_x: RedArea, filas_x: list[Mapping[str, Any]], anio: int, *, hasta_fallar: bool = False
                    ) -> tuple[AnioDiagnostico | None, Any]:
        # 107:RF-272: el mismo estado (red, demanda y año) se calcula una vez. «Sin proyecto» y «Cargas nuevas» sin cargas
        # nuevas, los primeros pasos de los dos conjuntos y la obra elegida repetían el diagnóstico entero.
        estado = json.dumps([anio, red_x.elementos, red_x.faltantes, red_x.incompletos, red_x.avisos, filas_x],
                            sort_keys=True, default=str)
        clave = hashlib.sha256(estado.encode('utf-8')).hexdigest()
        a_medias = clave + ':hasta_fallar'
        d = hechos.get(clave) or (hechos.get(a_medias) if hasta_fallar else None)
        if d is None:
            n1.comprobar()
            d = diagnosticar(area, red_x, filas_x, [anio], limites, motor=motor, tension=tension, registro=registro,
                             anios_resueltos=True, n1=n1, hasta_fallar=hasta_fallar)
            # 107:RF-293: el que se paró en una violación no vale como diagnóstico entero; el que cumple, sí.
            hechos[a_medias if hasta_fallar and d.anios and _problemas(d.anios[0]) else clave] = d
        return (d.anios[0] if d.anios else None), d

    def caso(rol: str, anio: int, ad: AnioDiagnostico | None, d: Any, obras: Sequence[Obra]) -> dict[str, Any]:
        k = resueltos['relativo'][anio]
        problemas = _problemas(ad)
        return {'caso': CASOS[rol], 'escenario': f'{CASOS[rol]} · año {k:02d} ({anio})', 'carpeta': carpeta_del_anio(k),
                'obras': [o.nombre for o in obras], 'converge': bool(ad and ad.base.converge),
                'sin_demanda': ad is None, 'demanda_mw': ad.demanda_mw if ad else None,
                'perdidas_mw': ad.base.perdidas_mw if ad and ad.base.converge else None,
                'cumple': ad is not None and not problemas, 'problemas': problemas,
                'completo': bool(d.completo) if ad is not None else False}

    for i, anio in enumerate(anios):
        if cancel is not None and cancel.is_set():
            estudio.cancelado = True
            estudio.avisos.append(f'cancelado antes del año {anio}: quedan sin estudiar {anios[i:]}')
            break
        if on_progress is not None:
            on_progress(i + 1, len(anios), anio)
        antes = len(estudio.obras)
        try:
            con_nuevas = filas_de[anio] + _nuevas_hasta(cargas_nuevas, anio)
            red_anio = red_del_anio(anio)
            sin = caso('sin', anio, *diagnostico(red_anio, list(filas_de[anio]), anio), ())
            cargas = caso('cargas', anio, *diagnostico(red_anio, con_nuevas, anio), ())
            heredadas = _obras_hasta(estudio.obras, anio)
            ad, d = diagnostico(_red_con(red_anio, heredadas), con_nuevas, anio)
            problemas = _problemas(ad)
            if ad is not None and problemas and (obras_dadas is None or estrategia is not None):
                _buscar_obras(estudio, area, red_anio, filas, anios, anio, con_nuevas, limites, registro, alternativas,
                              tablas, cargas_nuevas, fp, fecha, motor, ubicacion, problemas, diagnostico,
                              catalogo=catalogo, vinculantes=vinculantes, n1=n1, carga_ubicada=carga_ubicada,
                              valoracion=valoracion, estrategia=estrategia, cierres=cierres)
                heredadas = _obras_hasta(estudio.obras, anio)
                ad, d = diagnostico(_red_con(red_anio, heredadas), con_nuevas, anio)
        except EstudioCancelado:
            # 107:RF-273: el año a medias no se entrega; lo de los años anteriores, sí.
            del estudio.obras[antes:]
            for o in estudio.obras:
                o.retirada = None if o.retirada == anio else o.retirada
            estudio.escaleras = [e for e in estudio.escaleras if e['anio'] != anio]
            estudio.cancelado = True
            estudio.avisos.append(f'cancelado en el año {anio}: quedan sin estudiar {anios[i:]}')
            break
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
            'vinculantes': [v['nombre'] for v in vinculantes if int(v['anio']) <= anio],
            'casos': {'sin': sin, 'cargas': cargas, 'con': con}})
    if estrategia is not None and catalogo is not None and valorar is not None and not estudio.cancelado:
        # 107:RF-300, RF-302: el plan entero, no la obra de cada año. El año que ya no cumplía no se le pide al cambio.
        exigidos = [a for a in anios if a not in estudio.no_cumplen]

        def con_proyecto(obras: Sequence[Obra], anio: int, hasta_fallar: bool = False) -> tuple[AnioDiagnostico | None, Any]:
            return diagnostico(_red_con(red_del_anio(anio), _obras_hasta(obras, anio)),
                               filas_de[anio] + _nuevas_hasta(cargas_nuevas, anio), anio, hasta_fallar=hasta_fallar)

        def falla(obras: Sequence[Obra]) -> int | None:
            for a in list(exigidos):
                if _problemas(con_proyecto(obras, a, True)[0]):
                    # El año que descartó un cambio es el que más descarta de los siguientes: se mira primero.
                    exigidos.remove(a)
                    exigidos.insert(0, a)
                    return a
            return None

        def remedios(obras: Sequence[Obra], anio: int) -> list[dict[str, Any]]:
            return remedios_de_tension(_red_con(red_del_anio(anio), obras), _problemas(con_proyecto(obras, anio, True)[0]), catalogo)

        def con_obras(obras: Sequence[Obra]) -> EstudioPorAnios:
            filas_con = [{**f, 'casos': {**f['casos'], 'con': caso('con', f['anio'], *con_proyecto(obras, f['anio']),
                                                                   _obras_hasta(obras, f['anio']))}} for f in estudio.anios]
            return replace(estudio, obras=list(obras), anios=filas_con)

        def inversion(obras: Sequence[Obra]) -> float | None:
            v = valorar(replace(estudio, obras=list(obras)))
            return None if v.get('inversion') is None else v['inversion'] + v['coym']

        def nueva(anio: int) -> Obra:
            return Obra(f'obras del plan ({anio})', anio, [], variacion=nombre_seguro(f'PIT_{anio}_obras_del_plan'))
        sobrantes = [c for e in estudio.escaleras for x in e['resultado']['candidatas'] for c in x.get('sobrantes') or ()]

        def valor(obras: Sequence[Obra]) -> float | None:
            return valorar(con_obras(obras)).get('valor_presente')

        def flujos(casos: Sequence[tuple[Sequence[Obra], int]]) -> list[tuple[float | None, list[dict[str, Any]]]]:
            hechos_ = n1.repartir(_caso_base, [
                (area, _red_con(red_del_anio(a), _obras_hasta(o, a)), filas_de[a] + _nuevas_hasta(cargas_nuevas, a), a, limites,
                 motor, tension, registro) for o, a in casos])
            return [(mw, p if a in exigidos else []) for (mw, p), (_o, a) in zip(hechos_, casos)]

        def problemas_de(obras: Sequence[Obra], anio: int) -> tuple[float | None, list[dict[str, Any]]]:
            ad = con_proyecto(obras, anio, True)[0]
            return (ad.base.perdidas_mw if ad is not None and ad.base.converge else None), (
                _problemas(ad) if anio in exigidos else [])

        def siguen(anio: int) -> list[int]:
            mw = lambda a: sum((demanda['con_nuevas'].get(a) or {}).values())
            return [a for a in exigidos if a > anio and mw(a) >= mw(anio)
                    and red_del_anio(a).elementos == red_del_anio(anio).elementos]

        def pesos() -> dict[int, float]:
            """Lo que cambia el valor presente del plan por cada MW de pérdidas de un año."""
            base = valorar(estudio).get('valor_presente')
            mas = {f['anio']: valorar(replace(estudio, anios=[
                g if g is not f else {**f, 'casos': {**f['casos'], 'con': {**f['casos']['con'], 'perdidas_mw':
                                                                         f['casos']['con']['perdidas_mw'] + 1.0}}}
                for g in estudio.anios])).get('valor_presente') for f in estudio.anios
                if f['casos']['con']['perdidas_mw'] is not None}
            return {} if base is None else {a: v - base for a, v in mas.items() if v is not None}
        try:
            # 107:RF-306: primero el calendario entero; después los cambios de uno en uno, que además mueven tomas y ponen bancos.
            obras, calendario = mejor_calendario(estudio.obras, anios, catalogo, nueva,
                                                 Consultas(inversion, valor, flujos, problemas_de, pesos(), siguen), sobrantes)
            obras, dichos = mejorar(obras, anios, catalogo, nueva, inversion, falla,
                                    valor, remedios, sobrantes)
            dichos = [*calendario, *dichos]
            if dichos:
                previo = replace(estudio, avisos=list(estudio.avisos))
                estudio = con_obras(obras)
                estudio.sin_mejorar = previo
                estudio.escaleras = con_las_del_plan(estudio.escaleras, obras)
                for a in dichos:
                    _avisar(estudio, a)
        except EstudioCancelado:
            estudio.cancelado = True
            estudio.avisos.append('cancelado al buscar un plan de menor valor presente')
    _horizonte_del_planeamiento(estudio, registro, resueltos['relativo'], fecha)
    return estudio


def con_las_del_plan(escaleras: Sequence[Mapping[str, Any]], obras: Sequence[Obra]) -> list[dict[str, Any]]:
    """114:RF-80 con 107:RF-302: la elegida de cada año lleva las obras que el plan mejorado dejó en él, que son las que
    DIgSILENT confirma; el año que se quedó sin obras no tiene elegida."""
    out = copy.deepcopy([dict(e) for e in escaleras])
    for e in out:
        r = e['resultado']
        if (elegida := r['eleccion'].get('elegida')) is None:
            continue
        cambios = [c for o in obras if o.anio_entrada == e['anio'] for c in o.cambios]
        if not cambios:
            r['eleccion']['elegida'] = None
        for c in r['candidatas']:
            if c['nombre'] == elegida and cambios:
                c['cambios'] = copy.deepcopy(cambios)
    return out


def _bajas_validas(estudio: EstudioPorAnios, registro: RegistroNormativo, bajas: Sequence[Mapping[str, Any]],
                   anios: Sequence[int], fecha: str | None) -> list[Mapping[str, Any]]:
    """107:RF-151 (num. 11.7): las bajas que el estudio puede aplicar. Una baja sin su documento del Procedimiento de
    Altas y Bajas, o un registro sin la regla, no deja la red a medias: el estudio sigue sin bajas y lo dice."""
    if not bajas:
        return []
    try:
        planeamiento.aplicar_bajas(registro, [], bajas, max(anios) if anios else 0, fecha)
    except (PitError, KeyError, TypeError, ValueError) as exc:
        estudio.avisos.append(f'bajas del área: {exc}; la red de cada año no retira ninguna')
        return []
    return list(bajas)


def _horizonte_del_planeamiento(estudio: EstudioPorAnios, registro: RegistroNormativo, relativo: Mapping[int, int],
                                fecha: str | None) -> None:
    """107:RF-150 (num. 5.9.4): el año horizonte de la norma como objetivo, y los años que «resulten necesarios»: el
    primero de cada problema del «Sin proyecto» que no está en la programación. Sin las reglas, se dice."""
    primeras = sorted({relativo[f['anio']] for f in estudio.anios if f['casos']['sin']['problemas']})
    try:
        h = planeamiento.anios_del_estudio(registro, primeras, fecha)
    except PitError as exc:
        estudio.avisos.append(f'horizonte del planeamiento: {exc}')
        return
    estudio.planeamiento['horizonte'] = {k: h[k] for k in ('objetivo', 'anios', 'adicionales')}
    if h['adicionales']:
        estudio.avisos.append(f'los años {h["adicionales"]} del horizonte resultan necesarios (primer año de un problema) '
                              'y no están en la programación de la demanda: estúdielos también')


def _buscar_obras(estudio: EstudioPorAnios, area: AreaPit, red: RedArea, filas: Sequence[Mapping[str, Any]],
                  anios: Sequence[int], anio: int, con_nuevas: list[Mapping[str, Any]],
                  limites: Mapping[str, Mapping[str, Any]], registro: RegistroNormativo,
                  alternativas: Sequence[Mapping[str, Any]], tablas: Mapping[str, Any],
                  cargas_nuevas: Sequence[Mapping[str, Any]], fp: float | None, fecha: str | None, motor: str,
                  ubicacion: str, problemas: list[dict[str, Any]], diagnostico: Callable[..., Any], *,
                  catalogo: CatalogoObras | None = None, vinculantes: Sequence[Mapping[str, Any]] = (),
                  n1: RepartoN1 | None = None, carga_ubicada: Mapping[str, Any] | None = None,
                  valoracion: Mapping[str, Any] | None = None, estrategia: str | None = None,
                  cierres: bool = True) -> None:
    """107:RF-46 y RF-48: añade al estudio las obras que entran en ``anio`` hasta que el año cumple o no queda
    alternativa que ayude; cada una elegida por valor presente (``alternativas.evaluar``) en el horizonte de la norma.
    Sin alternativas del operador, las propone la escalera del PIT (:func:`_por_la_escalera`, 114:RF-78)."""
    usadas = {o.nombre for o in estudio.obras}
    # La demanda de la comparación: la de cada año desde este, con las cargas nuevas de cada uno (la misma para todas).
    futuros = [a for a in anios if a >= anio]
    filas_eval = [f for f in filas if int(f['anio_calendario']) in futuros]
    filas_eval += [n for a in futuros for n in _nuevas_hasta(cargas_nuevas, a)]
    demanda = agregar_demanda(area, red, filas_eval, factor_potencia=fp)
    if not alternativas:
        _por_la_escalera(estudio, red, anio, futuros, demanda, con_nuevas, registro, tablas, fecha, motor, ubicacion,
                         problemas, diagnostico, catalogo, vinculantes, tipos_n1(limites), n1, carga_ubicada,
                         valoracion, estrategia, cierres)
        return
    alternativas = _con_modulo_minimo(estudio, registro, alternativas, tablas, fecha)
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
                       futuros, registro, tablas, fecha=fecha, motor=motor, ubicacion=ubicacion,
                       tipos_n1=tipos_n1(limites), n1=n1, **(valoracion or {}))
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


def _avisar(estudio: EstudioPorAnios, aviso: str) -> None:
    if aviso not in estudio.avisos:
        estudio.avisos.append(aviso)


def _con_modulo_minimo(estudio: EstudioPorAnios, registro: RegistroNormativo, alternativas: Sequence[Mapping[str, Any]],
                       tablas: Mapping[str, Any], fecha: str | None) -> list[Mapping[str, Any]]:
    """107:RF-152 (num. 11.6): fuera la alternativa con un alta que no es al menos un Módulo Estándar de la tabla de
    costos vigente. Sin tabla o sin la regla no se descarta nada: la comparación ya dirá lo que no tiene costo."""
    codigos = set().union(*(t.modulos() for t in tablas.values() if hasattr(t, 'modulos'))) if tablas else set()
    if not codigos:
        return list(alternativas)
    quedan = []
    for a in alternativas:
        cambios = [{**c, 'codigo_modulo': (c.get('costo') or {}).get('codigo')} for c in a.get('cambios') or ()]
        try:
            v = planeamiento.validar_modulo_minimo(registro, cambios, sorted(codigos), fecha)
        except PitError as exc:
            _avisar(estudio, f'módulo mínimo de las alternativas: {exc}')
            return list(alternativas)
        if v['rechazados']:
            _avisar(estudio, f'la alternativa «{a.get("nombre")}» queda fuera: '
                             + '; '.join(f'{r["id"]}: {r["motivo"]}' for r in v['rechazados']))
            continue
        quedan.append(a)
    return quedan


def _sin_repetir_id(cambios: Sequence[Mapping[str, Any]], obras: Sequence[Obra]) -> list[dict[str, Any]]:
    """107:RF-319: los cambios con otro identificador para el alta que ya usa una obra del plan. La escalera numera los equipos
    nuevos por la red del año y no ve los que un plan de partida trae para años posteriores."""
    de = lambda c: str(c['elemento']['id'] if isinstance(c['elemento'], Mapping) else c['elemento'])
    altas = {de(c) for c in cambios if c.get('accion') == 'alta' and not c.get('obra')}
    ocupados = {de(c) for o in obras for c in o.cambios if c.get('accion') == 'alta'}
    otro: dict[str, str] = {}
    for eid in sorted(altas & ocupados):
        base, n = _NUMERO.sub('', eid), 2
        while (nuevo := f'{base}{n}') in ocupados | altas | set(otro.values()):
            n += 1
        otro[eid] = nuevo

    def cambiar(x: Any) -> Any:
        if isinstance(x, Mapping):
            return {k: cambiar(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [cambiar(v) for v in x]
        if isinstance(x, str):
            return next((nuevo + x[len(eid):] for eid, nuevo in otro.items() if x == eid or x.startswith(f'{eid}/')), x)
        return x
    return [cambiar(c) for c in cambios] if otro else [dict(c) for c in cambios]


def _por_la_escalera(estudio: EstudioPorAnios, red: RedArea, anio: int, futuros: Sequence[int],
                     demanda: Mapping[int, Mapping[str, tuple]], con_nuevas: list[Mapping[str, Any]],
                     registro: RegistroNormativo, tablas: Mapping[str, Any], fecha: str | None, motor: str,
                     ubicacion: str, problemas: list[dict[str, Any]], diagnostico: Callable[..., Any],
                     catalogo: CatalogoObras | None, vinculantes: Sequence[Mapping[str, Any]],
                     tipos: Sequence[str] | None = None, n1: RepartoN1 | None = None,
                     carga_ubicada: Mapping[str, Any] | None = None,
                     valoracion: Mapping[str, Any] | None = None, estrategia: str | None = None, cierres: bool = True) -> None:
    """114:RF-78 a RF-80: sin alternativas del operador, la obra del año sale de la escalera del PIT, con el mismo flujo
    que distribución: de cada violación su escalón con el módulo del catálogo, medido con el mismo diagnóstico del año y
    elegido con ``escalera_optima.elegir`` (``parametros_pit``). Antes solo se valoraban las alternativas que traía el
    operador y, sin ellas, el año quedaba sin obra aunque el catálogo tuviera el módulo que lo resolvía.

    Las obras ya decididas en años anteriores y las del PIT aprobado van como vinculantes: no se recompiten (RF-79,
    RF-85). Una sola escalera por año: si la elegida no basta, el año queda sin cumplir y se dice."""
    if catalogo is None or not catalogo.modulos:
        _avisar(estudio, 'sin alternativas del operador ni módulos de obra del perfil (pit.modulos_obra) con costo '
                         'vigente: no se proponen obras')
        return
    met = metodologia(registro, 'pit', fecha)
    try:
        parametros_pit(met)        # sin tasa o vida útil no hay elección: se dice antes de medir ninguna candidata
    except PitError as exc:
        _avisar(estudio, f'escalera de obras: {exc}')
        return
    heredadas = _obras_hasta(estudio.obras, anio)
    # Las del PIT aprobado ya están en ``red`` (red_del_anio): van sin sus altas, solo para que no se repitan.
    previas = ([{**v, 'cambios': []} for v in vinculantes if int(v['anio']) <= anio]
               + [{'nombre': o.nombre, 'anio': o.anio_entrada, 'origen': 'estudio', 'cambios': o.cambios}
                  for o in heredadas])
    res = escalera_pit(red, diagnosticar_red=lambda r: diagnostico(r, con_nuevas, anio)[1], demanda=demanda,
                       anios=list(futuros), registro=registro, tablas=tablas, catalogo=catalogo, met=met,
                       vinculantes=previas, motor=motor, ubicacion=ubicacion, fecha=fecha, tipos_n1=tipos, n1=n1,
                       carga_ubicada=carga_ubicada, valoracion=valoracion, estrategia=estrategia, cierres=cierres,
                       cumple=lambda r: not _problemas(
                           diagnostico(r, con_nuevas, anio, hasta_fallar=True)[0]))
    estudio.escaleras.append({'anio': anio, 'resultado': asdict(res)})
    for aviso in res.avisos:
        _avisar(estudio, f'año {anio}: {aviso}')
    elegida = res.eleccion.get('elegida')
    cand = next((c for c in res.candidatas if c['nombre'] == elegida), None) if elegida else None
    if cand is None:
        return
    nombre = f'{elegida} ({anio})'
    cand = {**cand, 'cambios': _sin_repetir_id(cand.get('cambios') or (), estudio.obras)}
    estudio.obras.append(_obra({**cand, 'nombre': nombre, 'atiende': sorted(_elementos(problemas)),
                                'variacion': nombre_seguro(f'PIT_{anio}_{elegida}'),
                                'descripcion': f'escalera del PIT: {", ".join(cand.get("escalones") or ())}'}, anio))


def _obra(alt: Mapping[str, Any], anio: int) -> Obra:
    cambios = [copy.deepcopy(dict(c)) for c in alt.get('cambios') or ()]
    return Obra(str(alt['nombre']), int(anio), cambios, [str(x) for x in alt.get('atiende') or ()],
                alt.get('definitiva') is True, [str(x) for x in alt.get('sustituye') or ()],
                motivo=str(alt.get('descripcion') or ''), variacion=str(alt.get('variacion') or alt['nombre']))


def plan_digsilent_por_anios(estudio: EstudioPorAnios | Mapping[str, Any], casos_de_anio: Mapping[Any, str], *,
                             cargas_nuevas: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """107:RF-50 (107 T64): lo que ``tools/pit_pf.py`` necesita para dejar cada año en DIgSILENT.

    ``casos_de_anio``: año → caso del proyecto de transmisión con la demanda de ese año (``plan_pf``), que se copia a
    los tres casos de «PIT/Año NN»; ``cargas_nuevas``: las que traen ``variacion`` entran en «Cargas nuevas» y «Con
    proyecto» desde su ``anio``. Un año sin su caso en el proyecto se nombra y no se estudia: no se copia otro."""
    datos = estudio.como_dict() if isinstance(estudio, EstudioPorAnios) else dict(estudio)
    casos = {int(a): str(c) for a, c in (casos_de_anio or {}).items()}
    anios, sin_caso = [], []
    for f in datos.get('anios') or ():
        if int(f['anio']) not in casos:
            sin_caso.append(int(f['anio']))
            continue
        anios.append({'anio': int(f['anio']), 'relativo': int(f['relativo']), 'carpeta': f['carpeta'],
                      'origen': casos[int(f['anio'])]})
    obras = [{'obra': o['nombre'], 'variacion': o.get('variacion') or o['nombre'], 'anio': int(o['anio_entrada']),
              'retirada': o.get('retirada')} for o in datos.get('obras') or ()]
    nuevas = [{'variacion': str(c['variacion']), 'anio': int(c['anio'])} for c in cargas_nuevas
              if c.get('variacion') and c.get('anio') not in (None, '')]
    avisos = [f'año {a}: el proyecto no tiene su caso de demanda; no se deja en DIgSILENT' for a in sin_caso]
    return {'raiz': RAIZ_CASOS, 'casos': dict(CASOS), 'anios': anios, 'obras': obras, 'cargas_nuevas': nuevas,
            'avisos': avisos}
