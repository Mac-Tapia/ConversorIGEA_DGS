"""La escalera de obras del PIT, con el mismo flujo que la de distribución (114:RF-78 a RF-81).

Por qué. El 2026-12-03 el usuario pidió que «cómo hace las obras en PIT debería ser como lo hace en distribución». Hasta
aquí el PIT solo valoraba las alternativas que traía el operador en su JSON (``armado.leer_alternativas`` →
``alternativas.evaluar``) y no proponía ninguna; distribución, en cambio, diagnostica, sube por su escalera (bancos →
sección → terna → regulador → SET nueva, 042), mide cada escalón, deja las obras del operador por hechas y elige con
``escalera_optima.elegir``. Aquí el PIT hace lo mismo y con las mismas piezas, sin un segundo camino:

1. las obras vinculantes (las del PIT aprobado y las del operador) se aplican primero, cada una desde su año, y nunca se
   reemplazan ni se recompiten (114:RF-79);
2. el diagnóstico es el del PIT (``diagnostico.diagnosticar``, inyectado por quien llama con su área, su demanda del
   F-100 y sus límites): lo que queda fuera de norma con las vinculantes es lo que pide obra;
3. de cada violación sale su escalón con el módulo estándar del catálogo (``aplicacion/modulos_estandar``): la
   compensación en la barra con baja tensión, el transformador en paralelo del sobrecargado (la ampliación de la SET),
   la terna en paralelo de la línea sobrecargada (por km); la SET nueva y lo que proponga el operador o MAPPO-GAT
   entran como propuestas. Los escalones se acumulan en el orden de la metodología de la propuesta del AD08 (pág. 144:
   primero la capacidad de transformación, luego las líneas, luego la tensión, al final el N-1);
4. ``preseleccionar`` (el oráculo, 087:RF-59) puede ordenar o recortar las candidatas antes de medirlas;
5. cada candidata se mide con el mismo diagnóstico en todos los años y se valora con ``alternativas.evaluar`` (la
   inversión de sus módulos con ``costos_fuentes.valorar_obra``, el COyM del cuadro, las pérdidas y el valor presente
   a la tasa de la LCE en el horizonte de 3.14);
6. se elige con ``escalera_optima.elegir`` con ``GRUPOS_PIT``: las obras que resuelven el mismo problema van en un
   grupo y manda el mínimo costo total (5.9.3 de la RCD 217-2013); una candidata tiene que cumplir todos los años del
   horizonte (``definitiva``);
7. la elegida queda para confirmar en DIgSILENT (:func:`confirmacion_en_digsilent`), que solo verifica (052:RF-5).

Lo que este módulo no hace: escribir en DIgSILENT ni editar el diagnóstico o los motores (son de la tarjeta de fases, en
solo lectura); los llama.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ...aplicacion import escalera_optima
from ...aplicacion.modulos_estandar import CatalogoObras, ModuloFueraDeCatalogo, cambio_pit
from ...aplicacion.pit.red_area import RedArea
from ...dominio.metodologia_entregables import ESCALONES_PIT, Metodologia
from ...dominio.pit import PitError
from ...dominio.util import plural
from .alternativas import aplicar, evaluar

__all__ = ['GRUPOS_PIT', 'MINIMO_ALTERNATIVAS', 'EscaleraPit', 'aplazamientos', 'aviso_de_alternativas', 'candidatas',
           'confirmacion_en_digsilent', 'escalera_pit', 'parametros_de_la_tasa', 'parametros_pit',
           'red_con_vinculantes', 'violaciones_por_anio']

#: 114:RF-78: escalón → grupo de la elección. La propuesta del AD08 (pág. 144, «4.2 Metodología») resuelve primero la
#: capacidad de transformación (traslado de carga, transformador, SET nueva), luego las líneas, luego la tensión y al
#: final el N-1; dentro de cada problema, «la de menor costo total». Por eso el transformador y la SET nueva comparten
#: grupo: compiten por costo, no por orden.
GRUPOS_PIT: dict[str, int] = {'traslado': 0, 'transformador': 0, 'set_nueva': 0, 'terna': 1, 'compensacion': 2,
                              'enlace': 3}
#: El PIT no separa plazos: su plan es uno al horizonte (3.14), y la SET nueva no «adelanta» una inversión.
SIN_LARGO_PLAZO: frozenset = frozenset()


@dataclass
class EscaleraPit:
    eleccion: dict[str, Any]
    candidatas: list[dict[str, Any]]
    vinculantes: list[dict[str, Any]]
    violaciones: dict[int, list[dict[str, Any]]]
    avisos: list[str] = field(default_factory=list)
    citas: tuple[str, ...] = ()

    @property
    def ya_cumple(self) -> bool:
        return not any(self.violaciones.values())


def set_normal(v: Any) -> str:
    t = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().upper()
    t = re.sub(r'\b(S\.?\s*E\.?\s*T?\.?|SET|SUBESTACION)\b', ' ', t)
    return re.sub(r'[^A-Z0-9]+', ' ', t).strip()


def red_con_vinculantes(red: RedArea, vinculantes: Iterable[Mapping[str, Any]], anio: int) -> RedArea:
    """114:RF-79: la red del año con las obras vinculantes que ya entraron (las de su año o antes)."""
    cambios = [c for v in vinculantes if int(v.get('anio') or 0) <= int(anio) for c in v.get('cambios') or ()]
    return aplicar(red, cambios) if cambios else red


def violaciones_por_anio(diagnostico: Any) -> dict[int, list[dict[str, Any]]]:
    """De un ``diagnostico.Diagnostico``: año → violaciones que cuentan (caso base y N-1), cada una con su caso."""
    out: dict[int, list[dict[str, Any]]] = {}
    for a in diagnostico.anios:
        lista = [{**v, 'caso': v.get('caso') or 'base'} for v in a.base.violaciones]
        for c in a.contingencias:
            lista += [{**v, 'caso': c.caso} for v in c.violaciones]
        out[int(a.anio)] = lista
    return out


def _elemento(red: RedArea, eid: str) -> tuple[str, dict[str, Any]] | None:
    for tipo in ('trafo2', 'trafo3', 'linea', 'barra'):
        for e in red.de_tipo(tipo):
            if e['id'] == eid:
                return tipo, e
    return None


def _escalon_de(red: RedArea, v: Mapping[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """La obra de una violación: (escalón, elemento afectado), o ``None`` si no tiene escalón en el PIT."""
    hallado = _elemento(red, str(v.get('elemento')))
    if hallado is None:
        return None
    tipo, e = hallado
    if v.get('magnitud') == 'cargabilidad_pct' and tipo in ('trafo2', 'trafo3'):
        return 'transformador', e
    if v.get('magnitud') == 'cargabilidad_pct' and tipo == 'linea':
        return 'terna', e
    if v.get('magnitud') == 'tension_pu' and tipo == 'barra' and float(v.get('valor') or 0) < float(v.get('limite') or 0):
        return 'compensacion', e
    return None


def _cambio(catalogo: CatalogoObras, escalon: str, e: Mapping[str, Any], red: RedArea) -> dict[str, Any]:
    if escalon == 'transformador':
        return cambio_pit(catalogo, 'transformador', {**e, 'id': f'{e["id"]}-PIT'})
    if escalon == 'terna':
        return cambio_pit(catalogo, 'terna', {**e, 'id': f'{e["id"]}-PIT'}, float(e.get('longitud_km') or 0.0))
    m = catalogo.modulo('compensacion')
    if m.q_mvar is None:
        raise ModuloFueraDeCatalogo(f'el módulo de compensación {m.codigo} no declara su reactiva (q_mvar)')
    nuevo = {'id': f'Q-PIT-{e["id"]}', 'tipo': 'compensacion', 'barra': e['id'], 'q_mvar': float(m.q_mvar),
             'set': e.get('set'), 'areas': list(e.get('areas') or [red.area]), 'titular': e.get('titular')}
    return cambio_pit(catalogo, 'compensacion', nuevo)


def candidatas(red: RedArea, violaciones: Mapping[int, Sequence[Mapping[str, Any]]], catalogo: CatalogoObras,
               propuestas: Sequence[Mapping[str, Any]] = ()) -> tuple[list[dict[str, Any]], list[str]]:
    """Las candidatas de la escalera: por cada escalón (en el orden de ``ESCALONES_PIT`` y por ``GRUPOS_PIT``), la obra
    de cada elemento que viola en algún año, y la acumulada de los escalones hasta ese; más las ``propuestas`` del
    operador o del agente (con su ``escalones``). Lo que no tiene módulo en el catálogo se avisa y no se plantea."""
    por_escalon: dict[str, dict[str, dict[str, Any]]] = {}
    avisos: list[str] = []
    for anio in sorted(violaciones):
        for v in violaciones[anio]:
            hallado = _escalon_de(red, v)
            if hallado is None:
                continue
            escalon, e = hallado
            if e['id'] in por_escalon.get(escalon, {}):
                continue
            try:
                por_escalon.setdefault(escalon, {})[e['id']] = _cambio(catalogo, escalon, e, red)
            except ModuloFueraDeCatalogo as exc:
                aviso = f'{escalon} en {e["id"]}: {exc}'
                if aviso not in avisos:
                    avisos.append(aviso)
    orden = sorted(por_escalon, key=lambda s: (GRUPOS_PIT.get(s, 99), ESCALONES_PIT.index(s) if s in ESCALONES_PIT else 99))
    out: list[dict[str, Any]] = []
    acumulados: list[dict[str, Any]] = []
    escalones: list[str] = []
    for escalon in orden:
        cambios = list(por_escalon[escalon].values())
        out.append({'nombre': f'{escalon}', 'escalones': [escalon], 'cambios': cambios})
        acumulados += cambios
        escalones.append(escalon)
        if len(escalones) > 1:
            out.append({'nombre': ' + '.join(escalones), 'escalones': list(escalones), 'cambios': list(acumulados)})
    for p in propuestas:
        out.append({'nombre': str(p['nombre']), 'escalones': list(p.get('escalones') or ()),
                    'cambios': list(p.get('cambios') or ()), 'origen': p.get('origen') or 'propuesta',
                    # 114:RF-145: la del agente MADRL, con la familia y la versión del modelo que la propuso.
                    **({'modelo': dict(p['modelo'])} if p.get('modelo') else {})})
    return out, avisos


def parametros_pit(met: Metodologia, base: escalera_optima.Parametros | None = None) -> escalera_optima.Parametros:
    """Los parámetros de ``escalera_optima.elegir`` para el PIT: el diagnóstico es determinista (sin sorteos: la fracción
    es 1 o 0), la tasa y la vida útil de la metodología del PIT. Sin tasa o vida en la biblioteca no hay elección."""
    tasa, vida = met.valor('tasa_actualizacion'), met.valor('vida_util_anios')
    if tasa is None or vida is None:
        raise PitError('la metodología del PIT no trae la tasa o la vida útil: ' + '; '.join(met.huecos))
    return parametros_de_la_tasa(float(tasa), int(vida), base)


def parametros_de_la_tasa(tasa: float, vida: int,
                          base: escalera_optima.Parametros | None = None) -> escalera_optima.Parametros:
    """Los parámetros de :func:`parametros_pit` con la tasa y la vida dadas: la reproducción de un PIT aprobado
    (114:RF-141) elige con la tasa que declara su propio F-205, no con la de la biblioteca."""
    datos = dict(cumplimiento=1.0, sorteos=0, semilla=0, tolerancia_pu=0.0, tolerancia_carga_pct=0.0, max_variantes=50,
                 tasa=float(tasa), vida=int(vida), tension_min_pu=0.0, tension_max_pu=0.0, cargabilidad_max_pct=0.0,
                 costos_unitarios={}, ternas={}, conductor_terna={})
    if base is not None:
        from dataclasses import replace
        return replace(base, **{k: datos[k] for k in ('cumplimiento', 'tasa', 'vida')})
    return escalera_optima.Parametros(**datos)


def _horizonte(cumple_por_anio: Mapping[int, bool]) -> dict[str, Any]:
    anios = sorted(cumple_por_anio)
    aguanta = 0
    for a in anios:
        if not cumple_por_anio[a]:
            break
        aguanta += 1
    return {'definitiva': all(cumple_por_anio.values()), 'aguanta_anios': aguanta,
            'motivos': [f'no cumple en {a}' for a in anios if not cumple_por_anio[a]]}


def escalera_pit(red: RedArea, *, diagnosticar_red: Callable[[RedArea], Any], demanda: Mapping[int, Mapping[str, tuple]],
                 anios: Sequence[int], registro: Any, tablas: Mapping[str, Any], catalogo: CatalogoObras,
                 met: Metodologia, vinculantes: Sequence[Mapping[str, Any]] = (),
                 propuestas: Sequence[Mapping[str, Any]] = (),
                 preseleccionar: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
                 motor: str = 'abierto', ubicacion: str = '', flujo: Mapping[str, Any] | None = None) -> EscaleraPit:
    """La escalera del PIT de un área en sus años (ver el docstring del módulo).

    ``diagnosticar_red(red)`` devuelve el ``Diagnostico`` del PIT de esa red con la demanda y los límites del área (quien
    llama lo arma con ``diagnostico.diagnosticar``): así la escalera mide con el mismo diagnóstico que el expediente.
    ``vinculantes``: ``{nombre, anio, origen, cambios}``, las obras del PIT aprobado y del operador.
    ``flujo``: el de ``flujo_pit_agentes.estado_del_flujo``; la propuesta del agente solo entra con el F-100, la red y el
    diagnóstico hechos y con su modelo (114:RF-145); la que no, se avisa y no se mide.
    """
    from ..flujo_pit_agentes import propuestas_admitidas
    propuestas, avisos_prop = propuestas_admitidas(propuestas, flujo)
    vinc = [dict(v) for v in vinculantes]
    ultimo = max(anios) if anios else 0
    red_v = red_con_vinculantes(red, vinc, ultimo)
    avisos: list[str] = list(avisos_prop)
    viol = violaciones_por_anio(diagnosticar_red(red_v))
    citas = met.citas()
    if not any(viol.values()):
        eleccion = {'elegida': None, 'ya_cumple': True, 'tabla': [], 'alternativas': []}
        return EscaleraPit(eleccion, [], vinc, viol, [*avisos, 'con las obras vinculantes la red cumple en todos los años'],
                           citas)
    cands, avisos_c = candidatas(red_v, viol, catalogo, propuestas)
    avisos += avisos_c
    nombres_vinc = {str(c.get('elemento', {}).get('id')) for v in vinc for c in v.get('cambios') or ()
                    if isinstance(c.get('elemento'), Mapping)}
    # 114:RF-79: una vinculante nunca se recompite: una candidata que vuelve a dar de alta su elemento no se mide.
    cands = [c for c in cands if not any(str((x.get('elemento') or {}).get('id')) in nombres_vinc
                                         for x in c['cambios'] if isinstance(x.get('elemento'), Mapping))]
    # 114:RF-85: la obra del PIT aprobado en una instalación (su SET y su escalón, del F-305) tampoco se propone de nuevo,
    # aunque el motor abierto no tenga sus altas: en el .pfd oficial ya está en el caso de su año.
    bloqueados = {(set_normal(v.get('instalacion')), e) for v in vinc for e in v.get('escalones') or ()}
    fuera = [c['nombre'] for c in cands if any((set_normal((x.get('elemento') or {}).get('set')), x.get('tipo_obra'))
                                               in bloqueados for x in c['cambios'])]
    if fuera:
        avisos.append(f'no se proponen {fuera}: repiten una obra vinculante del PIT aprobado')
        cands = [c for c in cands if c['nombre'] not in fuera]
    if preseleccionar is not None:
        cands = list(preseleccionar(cands))
    if not cands:
        eleccion = {'elegida': None, 'ya_cumple': False, 'tabla': [], 'alternativas': []}
        return EscaleraPit(eleccion, [], vinc, viol, avisos + ['ninguna candidata con módulo en el catálogo'], citas)
    comp = evaluar(red_v, cands, demanda, anios, registro, tablas, motor=motor, ubicacion=ubicacion)
    por_nombre = {a.nombre: a for a in comp.alternativas}
    evaluadas = []
    for c in cands:
        v_c = violaciones_por_anio(diagnosticar_red(aplicar(red_v, c['cambios'])))
        cumple = {a: not v_c.get(a) for a in v_c}
        r = por_nombre[c['nombre']]
        moneda = next(iter(r.valor_presente), None)
        vp = r.valor_presente.get(moneda) if moneda else None
        inv = r.inversion.get(moneda) if moneda else None
        costo = ({'costo_anual': (r.anualidad.get(moneda) or 0.0) + (r.coym_anual.get(moneda) or 0.0),
                  'valor_presente': vp, 'inversion': inv, 'moneda': moneda} if r.completa else {})
        primero = min(cumple) if cumple else None
        evaluadas.append({'nombre': c['nombre'], 'escalones': c['escalones'],
                          'maxima': bool(cumple) and bool(cumple.get(primero)),
                          'fraccion': 1.0 if cumple and all(cumple.values()) else 0.0, 'costo': costo,
                          'motivos': [f'{v["elemento"]} {v["magnitud"]} en {a}' for a, lista in v_c.items()
                                      for v in lista][:20] + list(r.motivos),
                          'sin_costo': '; '.join(r.motivos), 'horizonte': _horizonte(cumple),
                          'valor_presente': vp, 'modulos': [x.get('costo', {}).get('codigo') for x in c['cambios']]})
    p = parametros_pit(met)
    # 114:RF-146: el aplazamiento de cada candidata que aguanta el horizonte, desde el año en que hace falta.
    aplazadas, avisos_ap = aplazamientos(cands, evaluadas, por_nombre, viol, tasa=float(p.tasa))
    cands, evaluadas, avisos = [*cands, *aplazadas], [*evaluadas, *(a['evaluada'] for a in aplazadas)], avisos + avisos_ap
    for a in aplazadas:
        a.pop('evaluada')
    # 114:RF-147: al menos tres alternativas por problema; las que hay se cuentan y, si faltan, se dice por qué.
    avisos += aviso_de_alternativas(cands)
    eleccion = escalera_optima.elegir(evaluadas, p, grupos=GRUPOS_PIT, largo=SIN_LARGO_PLAZO)
    eleccion['ya_cumple'] = False
    eleccion['avisos_comparacion'] = list(comp.avisos)
    return EscaleraPit(eleccion, cands, vinc, viol, avisos, citas)


#: 114:RF-147: las alternativas mínimas por problema de la escalera (042:RF-157, orden del usuario del 2026-12-08).
MINIMO_ALTERNATIVAS = 3


def aviso_de_alternativas(cands: Sequence[Mapping[str, Any]]) -> list[str]:
    """114:RF-147: cuántas alternativas plantea la escalera del PIT (las de sus escalones, la del agente y los
    aplazamientos); con menos de :data:`MINIMO_ALTERNATIVAS`, por qué: sin más violaciones con escalón en el catálogo
    no hay más obras que plantear, y se dice en vez de inventarlas."""
    n = len(cands)
    if n >= MINIMO_ALTERNATIVAS:
        return []
    origenes = sorted({str(c.get('origen') or 'escalera') for c in cands})
    return [f'la escalera plantea {n} {plural(n, "alternativa", "alternativas")} ({", ".join(origenes)}) y se piden al menos {MINIMO_ALTERNATIVAS}: '
            'el diagnóstico no deja más escalones con módulo en el catálogo, ni propuesta del operador o del agente']


def aplazamientos(cands: Sequence[Mapping[str, Any]], evaluadas: Sequence[Mapping[str, Any]], por_nombre: Mapping[str, Any],
                  viol: Mapping[int, Sequence[Any]], *, tasa: float) -> tuple[list[dict[str, Any]], list[str]]:
    """114:RF-146: por cada candidata que cumple todos los años, la misma obra aplazada al primer año en que la red con
    las vinculantes incumple (antes no hace falta: la red cumple sin ella). Su valor presente difiere la inversión y el
    COyM hasta su año de entrada con la tasa del PIT; las pérdidas son las de la obra en todos los años (la red sin ella
    no se valora aparte) y se dice. Si la red incumple desde el primer año, no hay aplazamiento y se dice.

    Devuelve las candidatas aplazadas (con ``anio_entrada``, ``origen: aplazamiento`` y su ``evaluada`` para
    ``escalera_optima.elegir``) y los avisos."""
    anios = sorted(viol)
    mal = [a for a in anios if viol[a]]
    if not anios or not mal:
        return [], []
    a0, entrada = anios[0], mal[0]
    if entrada <= a0:
        return [], [f'sin aplazamiento: la red con las vinculantes ya incumple en {a0}, el primer año del horizonte']
    salida: list[dict[str, Any]] = []
    por_cand = {c['nombre']: c for c in cands}
    for ev in evaluadas:
        c, r = por_cand.get(ev['nombre']), por_nombre.get(ev['nombre'])
        if c is None or r is None or not (ev.get('horizonte') or {}).get('definitiva') or not ev.get('costo'):
            continue
        moneda = ev['costo']['moneda']
        desglose = (getattr(r, 'valor_presente_desglose', None) or {}).get(moneda)
        if not desglose:
            continue
        k = entrada - int(desglose.get('anio_inicial', a0))
        inversion = float(desglose['inversion']) / (1 + tasa) ** k
        coym = sum(float((r.coym_por_anio.get(a) or {}).get(moneda, 0.0)) / (1 + tasa) ** (a - a0)
                   for a in sorted(r.coym_por_anio) if a > entrada)
        vp = inversion + coym + float(desglose.get('perdidas') or 0.0)
        nombre = f'{c["nombre"]} aplazada a {entrada}'
        evaluada = {**ev, 'nombre': nombre, 'valor_presente': vp,
                    'costo': {**ev['costo'], 'valor_presente': vp},
                    'motivos': [f'entra en {entrada}: hasta {entrada - 1} la red cumple sin ella; las pérdidas de esos '
                                'años se cuentan como con la obra (la red sin ella no se valoró aparte)']}
        salida.append({**c, 'nombre': nombre, 'origen': 'aplazamiento', 'aplaza': c['nombre'],
                       'anio_entrada': entrada, 'evaluada': evaluada})
    return salida, []


def confirmacion_en_digsilent(res: EscaleraPit, *, proyecto: str, casos_por_anio: Mapping[int, str]) -> dict[str, Any]:
    """114:RF-80: lo que DIgSILENT tiene que verificar de la elegida (052:RF-5: se confirma siempre): el proyecto
    del área, el caso de cada año, las vinculantes de cada año y las altas de la elegida con su módulo. Lo ejecuta el
    integrador con el arnés (tarea [DIgSILENT] de la 114); aquí no se conecta."""
    elegida = res.eleccion.get('elegida')
    cand = next((c for c in res.candidatas if c['nombre'] == elegida), None)
    return {'proyecto': proyecto, 'casos': {int(a): n for a, n in sorted(casos_por_anio.items())},
            'vinculantes': [{'nombre': v.get('nombre'), 'anio': v.get('anio'), 'origen': v.get('origen')}
                            for v in res.vinculantes],
            'elegida': elegida,
            # 114:RF-146: la aplazada se confirma desde su año de entrada, no desde el primero del horizonte.
            **({'anio_entrada': int(cand['anio_entrada'])} if cand and cand.get('anio_entrada') else {}),
            # 114:RF-145: la propuesta del agente lleva su familia y su versión hasta DIgSILENT (como 114:RF-139).
            **({'modelo': cand['modelo']} if cand and cand.get('modelo') else {}),
            'altas': [{'id': (c.get('elemento') or {}).get('id'), 'tipo': (c.get('elemento') or {}).get('tipo'),
                       'modulo': (c.get('costo') or {}).get('codigo'), 'cantidad': (c.get('costo') or {}).get('cantidad')}
                      for c in (cand or {}).get('cambios') or ()],
            'citas': list(res.citas)}
