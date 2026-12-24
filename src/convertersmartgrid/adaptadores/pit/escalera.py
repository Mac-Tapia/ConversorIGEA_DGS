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
from .red_pandapower import en_paralelo, referencias

__all__ = ['GRUPOS_PIT', 'MINIMO_ALTERNATIVAS', 'EscaleraPit', 'aplazamientos', 'aviso_de_alternativas', 'candidatas',
           'confirmacion_en_digsilent', 'conjuntos', 'escalera_pit', 'parametros_de_la_tasa', 'parametros_pit',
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
        # 107:RF-246: un caso sin solución es una violación; sin contarlo, la candidata que no convergía «cumplía».
        # 107:RF-250: con la barra más débil, para que haya con qué seguir cuando lo demás ya está en norma.
        lista += [{'caso': c.caso, 'elemento': getattr(c, 'barra_debil', None), 'magnitud': 'no_converge',
                   'valor': getattr(c, 'margen_demanda', None), 'limite': 1.0}
                  for c in (a.base, *a.contingencias) if not c.converge]
        for c in a.contingencias:
            lista += [{**v, 'caso': c.caso} for v in c.violaciones]
            # 107:RF-276: lo que se queda sin servicio o sin solución se arregla en lo que falló.
            for v in lista:
                if v['caso'] == c.caso and v['magnitud'] in ('no_converge', 'sin_tension') and c.fuera:
                    v['elemento_fuera'] = c.fuera[0]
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
    hallado = _elemento(red, str(v.get('elemento_fuera') or v.get('elemento')))
    if hallado is None:
        return None
    tipo, e = hallado
    if v.get('elemento_fuera'):
        # 107:RF-276: el respaldo de una línea es otra terna; el de un transformador, otro igual.
        return ('terna' if tipo == 'linea' else 'transformador' if tipo in ('trafo2', 'trafo3') else 'compensacion'), e
    if v.get('magnitud') == 'cargabilidad_pct' and tipo in ('trafo2', 'trafo3'):
        return 'transformador', e
    if v.get('magnitud') == 'cargabilidad_pct' and tipo == 'linea':
        return 'terna', e
    if v.get('magnitud') == 'tension_pu' and tipo == 'barra' and float(v.get('valor') or 0) < float(v.get('limite') or 0):
        return 'compensacion', e
    if v.get('magnitud') == 'no_converge' and tipo == 'barra':
        return 'compensacion', e
    return None


def _id_libre(red: RedArea, eid: str) -> str:
    """El identificador de una obra nueva: ``…-PIT``, y ``-PIT2``, ``-PIT3``… si ya hay otra en el mismo elemento."""
    ids, base, n = red.ids(), _SUFIJO.sub('', eid), 1
    while (nuevo := f'{base}-PIT{n if n > 1 else ""}') in ids:
        n += 1
    return nuevo


def _cambio(catalogo: CatalogoObras, escalon: str, e: Mapping[str, Any], red: RedArea) -> dict[str, Any]:
    if escalon == 'transformador':
        tensiones = [float(e[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(k)]
        m = catalogo.para('transformador', kv=max(tensiones, default=None), sn_mva=e.get('sn_hv_mva') or e.get('sn_mva'),
                          devanados=3 if e.get('mv') else 2)
        return cambio_pit(catalogo, 'transformador', {**e, 'id': _id_libre(red, str(e['id']))}, modulo=m)
    if escalon == 'terna':
        return cambio_pit(catalogo, 'terna', {**e, 'id': _id_libre(red, str(e['id']))},
                          float(e.get('longitud_km') or 0.0), modulo=catalogo.para('terna', kv=e.get('kv')))
    m = catalogo.para('compensacion', kv=e.get('kv'))
    if m.q_mvar is None:
        raise ModuloFueraDeCatalogo(f'el módulo de compensación {m.codigo} no declara su reactiva (q_mvar)')
    nuevo = {'id': _id_libre(red, f'Q-{e["id"]}'), 'tipo': 'compensacion', 'barra': e['id'], 'q_mvar': float(m.q_mvar),
             'set': e.get('set'), 'areas': list(e.get('areas') or [red.area]), 'titular': e.get('titular')}
    return cambio_pit(catalogo, 'compensacion', nuevo, modulo=m)


#: 107:RF-249: los pasos de un conjunto; con uno por problema, un área con dos decenas de elementos fuera de norma cabe.
_MAX_PASOS = 40
_SUFIJO = re.compile(r'-PIT\d*$')
#: Cómo resuelve cada conjunto la baja tensión: con bancos, o reforzando la línea que alimenta la barra.
CONJUNTOS = {'compensacion': 'conjunto con compensación', 'terna': 'conjunto con refuerzo de líneas'}


def _lineas_que_alimentan(red: RedArea, barra: str) -> list[dict[str, Any]]:
    """Las líneas del camino de menor impedancia de la barra a su suministro."""
    import networkx as nx

    g = nx.Graph()
    for e in red.de_tipo('linea'):
        z = float(e['x_ohm_per_km']) * float(e['longitud_km'])
        previa = g.get_edge_data(e['desde'], e['hasta'])
        if previa is None or z < previa['z']:
            g.add_edge(e['desde'], e['hasta'], z=z, linea=e)
    pares = [(e['desde'], e['hasta']) for e in red.de_tipo('union') if e.get('cerrado')]
    pares += [(e['hv'], e['lv']) for e in red.de_tipo('trafo2')]
    pares += [(e['hv'], e[k]) for e in red.de_tipo('trafo3') for k in ('mv', 'lv')]
    for a, b in pares:
        if not g.has_edge(a, b):
            g.add_edge(a, b, z=0.0)
    fuentes = {str(x['barra']) for x in referencias(red)} & set(g)
    if barra not in g or not fuentes:
        return []
    if barra in fuentes:
        return []
    try:
        _z, camino = nx.multi_source_dijkstra(g, fuentes, barra, weight='z')
    except nx.NetworkXNoPath:
        return []
    return [d['linea'] for a, b in zip(camino, camino[1:]) if (d := g[a][b]).get('linea')]


def _paso(red: RedArea, viol: Mapping[int, Sequence[Mapping[str, Any]]], catalogo: CatalogoObras, tension: str,
          avisos: list[str]) -> list[tuple[str, dict[str, Any]]]:
    """Las obras del siguiente paso: las del primer problema sin resolver, en el orden de la metodología (transformación,
    líneas, tensión). Un elemento con paralelo ya puesto cuenta una vez."""
    hallados: dict[str, dict[str, tuple[dict[str, Any], float]]] = {}
    for lista in viol.values():
        for v in lista:
            if (h := _escalon_de(red, v)) is not None:
                # 107:RF-250: lo que se ve fuera de norma va antes que la barra débil de un caso sin solución.
                exceso = (0.0 if v['magnitud'] in ('no_converge', 'sin_tension')
                          else abs(float(v['valor']) - float(v['limite'])) / float(v['limite']))
                grupo = hallados.setdefault(h[0], {})
                clave = _SUFIJO.sub('', str(h[1]['id']))
                if clave not in grupo or exceso > grupo[clave][1]:
                    grupo[clave] = (h[1], exceso)

    def intentar(escalon, e):
        try:
            return [(escalon, _cambio(catalogo, escalon, e, red))]
        except ModuloFueraDeCatalogo as exc:
            aviso = f'{escalon} en {e["id"]}: {exc}'
            if aviso not in avisos:
                avisos.append(aviso)
            return []

    # 107:RF-278: de los transformadores en paralelo, uno por paso, igual al mayor; si no basta, el paso siguiente lo dice.
    grupos, por_grupo = en_paralelo(red), {}
    for clave, (e, _x) in sorted(hallados.get('transformador', {}).items()):
        por_grupo.setdefault(grupos.get(str(e['id']), clave), []).append((-float(e.get('sn_hv_mva') or e.get('sn_mva') or 0),
                                                                         clave))
    if por_grupo:
        quedan = {min(v)[1] for v in por_grupo.values()}
        hallados['transformador'] = {k: v for k, v in hallados['transformador'].items() if k in quedan}

    for escalon in ('transformador', 'terna'):
        obras = [o for _k, (e, _x) in sorted(hallados.get(escalon, {}).items()) for o in intentar(escalon, e)]
        if obras:
            return obras
    ids = red.ids()
    # La barra más baja primero; entre las de una SET, la que recibe la demanda.
    for _k, (b, _x) in sorted(hallados.get('compensacion', {}).items(), key=lambda t: (-t[1][1], t[0])):
        if tension == 'terna':
            libres = [e for e in _lineas_que_alimentan(red, b['id'])
                      if not _SUFIJO.search(str(e['id'])) and f'{e["id"]}-PIT' not in ids]
            if libres:
                obra = intentar('terna', max(libres, key=lambda e: float(e['x_ohm_per_km']) * float(e['longitud_km'])))
                if obra:
                    return obra
        if b.get('rol') == 'carga' and (obra := intentar('compensacion', b)):
            return obra
    return []


def conjuntos(red: RedArea, violaciones: Mapping[int, Sequence[Mapping[str, Any]]], catalogo: CatalogoObras,
              medir: Callable[[RedArea], Mapping[int, Sequence[Mapping[str, Any]]]]
              ) -> tuple[list[dict[str, Any]], list[str]]:
    """107:RF-249: los conjuntos de obras de un área que ninguna obra suelta deja en norma. Paso a paso: las obras del
    primer problema, la red medida otra vez con ellas, y así hasta cumplir o no tener con qué seguir. El 23-12, en el
    área real, una SET al final de 190 km de línea, tres barras bajas y seis transformadores sobrecargados pedían obras
    a la vez, y cada escalón por separado (o su suma, calculada sobre la red sin obras) dejaba el flujo sin solución."""
    out: list[dict[str, Any]] = []
    avisos: list[str] = []
    for tension, nombre in CONJUNTOS.items():
        actual, viol = red, violaciones
        obras: list[tuple[str, dict[str, Any]]] = []
        for _n in range(_MAX_PASOS):
            if not any(viol.values()):
                break
            paso = _paso(actual, viol, catalogo, tension, avisos)
            if not paso:
                break
            obras += paso
            actual = aplicar(actual, [c for _e, c in paso])
            viol = medir(actual)
        quedan = sorted({f'{v["elemento"]} {v["magnitud"]}' for lista in viol.values() for v in lista})
        if quedan:
            avisos.append(f'{nombre}: con {len(obras)} {plural(len(obras), "obra", "obras")} quedan sin resolver '
                          f'{", ".join(quedan[:8])}')
        cambios = [c for _e, c in obras]
        if cambios and cambios not in [c['cambios'] for c in out]:
            presentes = {e for e, _c in obras}
            out.append({'nombre': nombre, 'escalones': [e for e in GRUPOS_PIT if e in presentes], 'cambios': cambios,
                        'origen': 'conjunto'})
    return out, avisos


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
                 motor: str = 'abierto', ubicacion: str = '', fecha: str | None = None,
                 flujo: Mapping[str, Any] | None = None, tipos_n1: Sequence[str] | None = None, n1: Any = None) -> EscaleraPit:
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
    def medir(r: RedArea) -> dict[int, list[dict[str, Any]]]:
        return violaciones_por_anio(diagnosticar_red(r))

    medidas = {c['nombre']: medir(aplicar(red_v, c['cambios'])) for c in cands}
    if not any(m and not any(m.values()) for m in medidas.values()):
        # 107:RF-249: ninguna obra suelta basta; se arma el conjunto paso a paso.
        nuevos, avisos_conj = conjuntos(red_v, viol, catalogo, medir)
        avisos += [a for a in avisos_conj if a not in avisos]
        nuevos = [c for c in nuevos if not any(str((x.get('elemento') or {}).get('id')) in nombres_vinc
                                               or (set_normal((x.get('elemento') or {}).get('set')), x.get('tipo_obra'))
                                               in bloqueados for x in c['cambios'])]
        medidas.update({c['nombre']: medir(aplicar(red_v, c['cambios'])) for c in nuevos})
        cands += nuevos
    if not cands:
        eleccion = {'elegida': None, 'ya_cumple': False, 'tabla': [], 'alternativas': []}
        return EscaleraPit(eleccion, [], vinc, viol, avisos + ['ninguna candidata con módulo en el catálogo'], citas)
    comp = evaluar(red_v, cands, demanda, anios, registro, tablas, fecha=fecha, motor=motor, ubicacion=ubicacion,
                   tipos_n1=tipos_n1, n1=n1)
    por_nombre = {a.nombre: a for a in comp.alternativas}
    evaluadas = []
    for c in cands:
        v_c = medidas[c['nombre']]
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
