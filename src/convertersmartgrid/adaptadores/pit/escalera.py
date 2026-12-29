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
from .alternativas import MANIOBRA, aplicar, evaluar
from .obra_set_nueva import OBRA as OBRA_SET, celdas_de, set_nueva
from .planeamiento import cita
from .red_pandapower import en_paralelo, referencias

__all__ = ['GRUPOS_PIT', 'MINIMO_ALTERNATIVAS', 'EscaleraPit', 'aplazamientos', 'aviso_de_alternativas', 'candidatas', 'cierre_de', 'CONJUNTOS',
           'confirmacion_en_digsilent', 'conjuntos', 'escalera_pit', 'parametros_de_la_tasa', 'parametros_pit', 'remedios_de_tension',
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
CONJUNTOS = {'compensacion': 'conjunto con compensación', 'terna': 'conjunto con refuerzo de líneas',
             OBRA_SET: 'conjunto con SET nueva'}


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


def _por_tension(red: RedArea, lista: Sequence[Mapping[str, Any]], v: Mapping[str, Any]) -> bool:
    """107:RF-282: si la sobrecarga de un transformador o de una línea es solo el efecto de una tensión hundida: con la
    misma potencia y su barra en tensión nominal, la corriente baja en proporción y el elemento queda en su límite. En el
    área real una SET cargada al 63 % de su placa salía al 133 % porque su barra de 60 kV caía a 0,49 p.u."""
    if v.get('magnitud') != 'cargabilidad_pct' or (h := _elemento(red, str(v.get('elemento')))) is None:
        return False
    if v.get('demanda') == 'no_coincidente':
        return False                                       # 107:RF-363: es potencia entre potencia, sin tensión de por medio
    tipo, e = h
    extremos = {str(e[k]) for k in (('desde', 'hasta') if tipo == 'linea' else ('hv',)) if e.get(k)}
    bajas = [float(x['valor']) for x in lista if x.get('magnitud') == 'tension_pu' and str(x.get('elemento')) in extremos
             and x.get('caso') == v.get('caso') and float(x['valor']) < float(x['limite'])]
    return bool(bajas) and float(v['valor']) * min(bajas) <= float(v['limite'])


def _barras_con_carga(red: RedArea, barra: Mapping[str, Any]) -> list[dict[str, Any]]:
    """107:RF-283: dónde se compensa una barra: en ella si recibe demanda; si no, en las barras con demanda de los
    transformadores que cuelgan de ella, que es donde una SET tiene sus bancos."""
    if barra.get('rol') == 'carga':
        return [dict(barra)]
    juntas = {str(barra['id'])}
    for _n in range(len(red.de_tipo('union')) + 1):
        nuevas = {str(e[b]) for e in red.de_tipo('union') if e.get('cerrado')
                  for a, b in (('desde', 'hasta'), ('hasta', 'desde')) if str(e[a]) in juntas} - juntas
        if not nuevas:
            break
        juntas |= nuevas
    bajo = {str(e[k]) for t in ('trafo2', 'trafo3') for e in red.de_tipo(t) if str(e['hv']) in juntas
            for k in ('mv', 'lv') if e.get(k)}
    return [e for e in sorted(red.de_tipo('barra'), key=lambda x: str(x['id']))
            if e.get('rol') == 'carga' and str(e['id']) in bajo | juntas]


#: 107:RF-302: lo que se cubre con un banco pequeño (p.u.); lo que falta de más pide otra obra.
_POCA_TENSION_PU = 0.02


def remedios_de_tension(red: RedArea, problemas: Sequence[Mapping[str, Any]], catalogo: CatalogoObras) -> list[dict[str, Any]]:
    """107:RF-302 y RF-303: lo que puede devolver ``problemas`` a la norma si todos son tensiones fuera por poco; con otra cosa,
    nada. Primero, otra consigna u otra toma en el transformador que alimenta la barra, que no cuesta; después, un banco por cada
    barra baja. ``red`` lleva todas las obras del plan: sus ids no se repiten."""
    if not problemas or any(p.get('magnitud') != 'tension_pu' or abs(float(p['limite']) - float(p['valor'])) > _POCA_TENSION_PU
                            for p in problemas):
        return []
    peores = sorted(problemas, key=lambda p: (-abs(float(p['valor']) - float(p['limite'])), str(p['elemento'])))
    tomas: dict[str, dict[str, Any]] = {}
    bancos: dict[str, dict[str, Any]] = {}
    for p in peores:
        baja = float(p['valor']) < float(p['limite'])
        for c in _otra_toma(red, str(p['elemento']), baja):
            tomas.setdefault(c['elemento']['id'], c)
        if not baja or (h := _elemento(red, str(p['elemento']))) is None:
            continue
        for barra in _barras_con_carga(red, h[1]):
            try:
                bancos.setdefault(str(barra['id']), _cambio(catalogo, 'compensacion', barra, red))
            except ModuloFueraDeCatalogo:
                continue
    return [*tomas.values(), *bancos.values()]


#: 107:RF-303: entre qué tensiones (p.u.) puede quedar la consigna de un regulador: las del caso base (12.2.1.a).
_CONSIGNA_PU = (0.95, 1.05)


def _otra_toma(red: RedArea, barra: str, subir: bool) -> list[dict[str, Any]]:
    """107:RF-303: un escalón en cada transformador que alimenta ``barra``: en la consigna del que regula solo, y en la toma del
    que la tiene fija. En el área real, un transformador de tres devanados sostenía sus 10 kV entre 1,00 y 1,03 p.u. y dejaba
    sus 23 kV a 1,052. Uno en paralelo con otro no se toca: los dos tienen que ir juntos (RF-277)."""
    out = []
    juntos = en_paralelo(red)
    for e in (e for t in ('trafo2', 'trafo3') for e in red.de_tipo(t)):
        lado = next((k for k in ('mv', 'lv') if e.get(k) == barra), None)
        if lado is None or e['id'] in juntos or not e.get('tap_step_percent') or not e.get('tap_side'):
            continue
        nombre, escalon, signo = e.get('nombre') or e['id'], float(e['tap_step_percent']), 1 if subir else -1
        if e.get('reg_lado') in ('mv', 'lv') and e.get('reg_vm_min_pu') is not None and e.get('reg_vm_max_pu') is not None:
            banda = [round(float(e[k]) + signo * abs(escalon) / 100, 4) for k in ('reg_vm_min_pu', 'reg_vm_max_pu')]
            if banda[0] >= _CONSIGNA_PU[0] and banda[1] <= _CONSIGNA_PU[1]:
                out.append({'accion': MANIOBRA, 'sin_inversion': True,
                            'elemento': {**e, 'reg_vm_min_pu': banda[0], 'reg_vm_max_pu': banda[1]},
                            'descripcion': f'consigna del regulador de {nombre} entre {banda[0]:g} y {banda[1]:g} p.u.'})
        elif not e.get('reg_lado') and None not in (e.get('tap_pos'), e.get('tap_min'), e.get('tap_max')):
            # Subir la toma sube la tensión de su propio lado y baja la de los otros; con el escalón negativo, al revés.
            pos = float(e['tap_pos']) + signo * (1 if lado == e['tap_side'] else -1) * (1 if escalon > 0 else -1)
            if float(e['tap_min']) <= pos <= float(e['tap_max']):
                out.append({'accion': MANIOBRA, 'sin_inversion': True, 'elemento': {**e, 'tap_pos': pos},
                            'descripcion': f'toma de {nombre} de {float(e["tap_pos"]):+g} a {pos:+g}'})
    return out


def _paso(red: RedArea, viol: Mapping[int, Sequence[Mapping[str, Any]]], catalogo: CatalogoObras, tension: str,
          avisos: list[str]) -> list[tuple[str, dict[str, Any]]]:
    """Las obras del siguiente paso: las del primer problema sin resolver, en el orden de la metodología (transformación,
    líneas, tensión). Un elemento con paralelo ya puesto cuenta una vez."""
    hallados: dict[str, dict[str, tuple[dict[str, Any], float]]] = {}
    por_tension: dict[str, dict[str, tuple[dict[str, Any], float]]] = {}
    for lista in viol.values():
        for v in lista:
            if (h := _escalon_de(red, v)) is not None:
                # 107:RF-250: lo que se ve fuera de norma va antes que la barra débil de un caso sin solución.
                exceso = (0.0 if v['magnitud'] in ('no_converge', 'sin_tension')
                          else abs(float(v['valor']) - float(v['limite'])) / float(v['limite']))
                grupo = (por_tension if _por_tension(red, lista, v) else hallados).setdefault(h[0], {})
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
        for destino in _barras_con_carga(red, b):
            if obra := intentar('compensacion', destino):
                return obra
    # 107:RF-282: sin más obras para la tensión, la sobrecarga que dependía de ella vuelve a pedir la suya.
    for escalon in ('transformador', 'terna'):
        obras = [o for _k, (e, _x) in sorted(por_tension.get(escalon, {}).items()) for o in intentar(escalon, e)]
        if obras:
            return obras
    return []


def cierre_de(e: Mapping[str, Any]) -> dict[str, Any]:
    """La maniobra que cierra una línea existente con un extremo abierto (``abierto_en``)."""
    return {'accion': MANIOBRA, 'sin_inversion': True, 'elemento': {k: v for k, v in e.items() if k != 'abierto_en'},
            'descripcion': f'cerrar {e.get("nombre") or e["id"]}, abierta en {e["abierto_en"]}'}


def _cierres(red: RedArea, viol: Mapping[int, Sequence[Mapping[str, Any]]],
             medir: Callable[[RedArea], Mapping[int, Sequence[Mapping[str, Any]]]], avisos: list[str],
             ) -> tuple[list[dict[str, Any]], RedArea, Mapping[int, Sequence[Mapping[str, Any]]]]:
    """107:RF-299: las líneas existentes con un extremo abierto que, cerradas, quitan problemas de tensión sin crear otro.
    No se compra nada: van antes que un banco o una terna. El 24-12, en un área real, ocho bancos sostenían una SET a
    0,92 p.u. y el enlace de 11,5 km que ya tenía, abierto en la SET vecina, la dejaba en 0,95."""
    hechas: list[dict[str, Any]] = []

    def problemas(v):
        return {(a, str(x['elemento']), x['magnitud'], x.get('caso')) for a, lista in v.items() for x in lista}

    for e in sorted(red.de_tipo('linea'), key=lambda x: str(x['id'])):
        if not e.get('abierto_en') or not any(x['magnitud'] != 'cargabilidad_pct' for lista in viol.values() for x in lista):
            continue
        cambio = cierre_de(e)
        cerrada = aplicar(red, [cambio])
        nuevas = medir(cerrada)
        if problemas(nuevas) < problemas(viol):
            hechas.append(cambio)
            red, viol = cerrada, nuevas
            avisos.append(f'{cambio["descripcion"]}: quita problemas sin inversión; el operador confirma que puede operar cerrada')
    return hechas, red, viol


def _sin_sobrantes(red: RedArea, cambios: list[dict[str, Any]], cumple: Callable[[RedArea], bool]) -> tuple[list[dict[str, Any]], list[str]]:
    """107:RF-281: las obras de un conjunto que cumple, sin las que no hacen falta, y los elementos de las retiradas."""
    retiradas: list[str] = []
    # 107:RF-299: la maniobra no cuesta; se prueba a quitar la última, para que no la sustituya una compra.
    for c in sorted(cambios, key=lambda x: x.get('accion') == MANIOBRA):
        # 107:RF-289: la SET nueva es la alternativa y va entera; una obra sale con sus celdas (RF-290).
        if c.get('obra'):
            continue
        suya = str(c['elemento']['id'])
        resto = [x for x in cambios if x is not c and x.get('obra') != suya]
        if resto and cumple(aplicar(red, resto)):
            cambios = resto
            retiradas.append(str(c['elemento']['id']))
    return cambios, retiradas


def conjuntos(red: RedArea, violaciones: Mapping[int, Sequence[Mapping[str, Any]]], catalogo: CatalogoObras,
              medir: Callable[[RedArea], Mapping[int, Sequence[Mapping[str, Any]]]],
              plantear_set: Callable[[RedArea], Any] | None = None,
              cumple: Callable[[RedArea], bool] | None = None,
              solo: str | None = None, cierres: bool = True) -> tuple[list[dict[str, Any]], list[str]]:
    """107:RF-249: los conjuntos de obras de un área que ninguna obra suelta deja en norma. Paso a paso: las obras del
    primer problema, la red medida otra vez con ellas, y así hasta cumplir o no tener con qué seguir. El 23-12, en el
    área real, una SET al final de 190 km de línea, tres barras bajas y seis transformadores sobrecargados pedían obras
    a la vez, y cada escalón por separado (o su suma, calculada sobre la red sin obras) dejaba el flujo sin solución.

    ``solo`` (107:RF-296): una estrategia nada más; la de la SET nueva sigue con los demás pasos el año en que ninguna SET
    pide otra. ``cierres`` (107:RF-318): si puede cerrar enlaces abiertos."""
    out: list[dict[str, Any]] = []
    avisos: list[str] = []
    for tension, nombre in CONJUNTOS.items():
        if solo not in (None, tension):
            continue
        actual, viol = red, violaciones
        obras: list[tuple[str, dict[str, Any]]] = []
        if tension == OBRA_SET:
            # 107:RF-286: primero la SET nueva; lo que quede fuera de norma, por los pasos de siempre.
            planteada = plantear_set(red) if plantear_set is not None else None
            avisos += [a for a in (planteada or ((), (), ()))[2] if a not in avisos]
            if planteada and planteada[1]:
                nombre = f'{nombre} de {planteada[0]}'
                obras = [(OBRA_SET, c) for c in planteada[1]]
                actual = aplicar(red, planteada[1])
                viol = medir(actual)
            elif solo is None:
                continue
        if cierres:
            hechos, actual, viol = _cierres(actual, viol, medir, avisos)
            obras += [('traslado', c) for c in hechos]
        for _n in range(_MAX_PASOS):
            if not any(viol.values()):
                break
            paso = _paso(actual, viol, catalogo, tension, avisos)
            if not paso:
                break
            # 107:RF-290: cada transformador y cada terna, con sus celdas.
            paso = [y for e, c in paso for y in ((e, c), *((e, {**x, 'obra': str(c['elemento']['id'])})
                                                           for x in celdas_de(catalogo, e, c['elemento'], avisos)))]
            obras += paso
            actual = aplicar(actual, [c for _e, c in paso])
            viol = medir(actual)
        quedan = sorted({f'{v["elemento"]} {v["magnitud"]}' for lista in viol.values() for v in lista})
        if quedan:
            avisos.append(f'{nombre}: con {len(obras)} {plural(len(obras), "obra", "obras")} quedan sin resolver '
                          f'{", ".join(quedan[:8])}')
        cambios = todos = [c for _e, c in obras]
        if not quedan and len(cambios) > 1:
            cambios, retiradas = _sin_sobrantes(
                red, cambios, cumple or (lambda r: not any(medir(r).values())))
            if retiradas:
                avisos.append(f'{nombre}: sin {", ".join(retiradas)} también cumple; no se {plural(len(retiradas), "propone", "proponen")}')
        if cambios and cambios not in [c['cambios'] for c in out]:
            presentes = {e for e, c in obras if any(c is x for x in cambios)}
            # 107:RF-304: lo que sobra este año puede ser lo que otro año necesita; el plan entero lo vuelve a mirar.
            out.append({'nombre': nombre, 'escalones': [e for e in GRUPOS_PIT if e in presentes], 'cambios': cambios,
                        'origen': 'conjunto', 'sobrantes': [c for c in todos if not any(c is x for x in cambios)]})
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
                continue
            nueva = por_escalon[escalon][e['id']]['elemento']
            por_escalon[escalon].update({x['elemento']['id']: {**x, 'obra': str(nueva['id'])}
                                         for x in celdas_de(catalogo, escalon, nueva, avisos)})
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
                 flujo: Mapping[str, Any] | None = None, carga_ubicada: Mapping[str, Any] | None = None,
                 tipos_n1: Sequence[str] | None = None, n1: Any = None,
                 cumple: Callable[[RedArea], bool] | None = None,
                 valoracion: Mapping[str, Any] | None = None, estrategia: str | None = None,
                 cierres: bool = True) -> EscaleraPit:
    """La escalera del PIT de un área en sus años (ver el docstring del módulo).

    ``diagnosticar_red(red)`` devuelve el ``Diagnostico`` del PIT de esa red con la demanda y los límites del área (quien
    llama lo arma con ``diagnostico.diagnosticar``): así la escalera mide con el mismo diagnóstico que el expediente.
    ``cumple``: lo mismo, sin medir más que hasta la primera violación (107:RF-293).
    ``valoracion``: ``precios_barra``, ``energia_mwh`` y ``factor_carga`` de las pérdidas (107:RF-294).
    ``estrategia`` (107:RF-296): solo su conjunto, elegido sin comparar: lo que se compara es el plan de todos los años.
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
    cands, avisos_c = candidatas(red_v, viol, catalogo, propuestas) if estrategia is None else ([], [])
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
        plantear = None
        if carga_ubicada:
            fu = float(cita(registro, 'pit.factor_utilizacion_max', fecha)['valor'])
            plantear = lambda r: set_nueva(r, viol, catalogo, carga_ubicada, demanda, fu, _lineas_que_alimentan)  # noqa: E731
        else:
            avisos.append('sin la carga ubicada del área (carga_ubicada.json) no se plantea una SET nueva')
        nuevos, avisos_conj = conjuntos(red_v, viol, catalogo, medir, plantear, cumple, estrategia, cierres)
        avisos += [a for a in avisos_conj if a not in avisos]
        nuevos = [c for c in nuevos if not any(str((x.get('elemento') or {}).get('id')) in nombres_vinc
                                               or (set_normal((x.get('elemento') or {}).get('set')), x.get('tipo_obra'))
                                               in bloqueados for x in c['cambios'])]
        medidas.update({c['nombre']: medir(aplicar(red_v, c['cambios'])) for c in nuevos})
        cands += nuevos
    if not cands:
        eleccion = {'elegida': None, 'ya_cumple': False, 'tabla': [], 'alternativas': []}
        return EscaleraPit(eleccion, [], vinc, viol, avisos + ['ninguna candidata con módulo en el catálogo'], citas)
    if estrategia is not None:
        nombre = cands[0]['nombre']
        cumple_ya = not any(medidas[nombre].values())
        eleccion = {'elegida': nombre, 'ya_cumple': False, 'tabla': [], 'alternativas': [], 'cumple': cumple_ya}
        return EscaleraPit(eleccion, cands, vinc, viol, avisos, citas)
    comp = evaluar(red_v, cands, demanda, anios, registro, tablas, fecha=fecha, motor=motor, ubicacion=ubicacion,
                   tipos_n1=tipos_n1, n1=n1, **(valoracion or {}))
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
