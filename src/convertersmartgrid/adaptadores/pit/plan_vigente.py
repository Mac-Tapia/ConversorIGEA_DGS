"""El plan de inversiones vigente, armado en la red del estudio para compararlo con las alternativas (107:RF-308 a RF-312).

Un PIT aprobado se conoce por sus formatos: el F-305 da cada elemento con su año y su módulo, el F-301 los extremos, las
ternas y el factor de costo de cada tramo. Aquí esas obras se conectan a la red del área por el nombre de sus SET, con los
parámetros de equipos de la misma red, y se cuestan con los módulos del estudio. Lo que los formatos dicen solo en texto (la
carga que pasa a una SET, el transformador que rota o sale, de dónde se alimenta una SET) lo declara el área con su documento;
lo que no se puede conectar se nombra y el plan deja de ser comparable.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ...aplicacion.modulos_estandar import CatalogoObras
from ...aplicacion.pit.red_area import REQUERIDOS, RedArea
from ...dominio.pit.ambito import PitError
from ...dominio.pit.capacidad_set import palabras_de_set
from ...dominio.util import nombre_seguro
from .alternativas import aplicar
from .obra_set_nueva import juntas
from .obras_aprobadas import leer_lineas_del_plan, leer_obras_del_plan
from .por_anio import Obra
from .red_partida import cambio_declarado

__all__ = ['ORIGEN', 'armar', 'barras_de_set', 'leer_plan_vigente', 'nominales']

ORIGEN = 'plan_vigente'
#: Un nivel nominal del plan y el de la barra son el mismo: el formato escribe 20 o 23 kV donde la red tiene 22,9.
_MISMO_NIVEL = 0.15
_LADOS = {2: ('hv', 'lv'), 3: ('hv', 'mv', 'lv')}
_NO_ES_DE_LA_PLANTILLA = frozenset({'id', 'nombre', 'set', 'fuente', 'abierto_en', 'paralelo', 'reg_barra', 'tap_pos'})
_NUMERO = r'\d+(?:[.,]\d+)?'


def leer_plan_vigente(declarado: Mapping[str, Any], raiz: Path | str) -> dict[str, Any]:
    """107:RF-308, RF-311: la declaración del área con las obras y los tramos de su libro F-300. ``declarado``: ``libro`` (en
    el espacio), ``alternativa``, ``documento``, ``titulares`` (sin ella, todos), ``sets`` (SET → {kV: barra}),
    ``equivalencias`` (módulo del plan → módulo de la tabla), ``parametros`` (módulo → datos del F-206), ``sin_comunes``
    (SET que ya tienen sus obras comunes), ``ya_en_la_red`` ([{nombre, filas, fuente}]: filas del F-305 que la red de partida ya
    trae) y ``operacion`` ([{nombre, anio, fuente, cambios}], como la red de partida)."""
    raiz = Path(raiz).resolve()
    ruta = (raiz / str(declarado.get('libro') or '')).resolve()
    if not declarado.get('libro') or not ruta.is_relative_to(raiz) or not ruta.is_file():
        raise PitError(f'plan_vigente: {declarado.get("libro")!r} no es un libro del espacio de trabajo')
    pedidos = [(o, ('nombre', 'anio', 'cambios')) for o in declarado.get('operacion') or ()]
    for o, claves in [*pedidos, *((o, ('nombre', 'filas')) for o in declarado.get('ya_en_la_red') or ())]:
        fuente = o.get('fuente') or {}
        faltan = [k for k in claves if not o.get(k)]
        faltan += [f'fuente.{k}' for k in ('documento', 'pagina') if not fuente.get(k)]
        if faltan:
            raise PitError(f'plan_vigente: a «{o.get("nombre") or "una entrada"}» le falta {", ".join(faltan)}')
    plan = leer_obras_del_plan(ruta, alternativa=declarado.get('alternativa'))
    return {**plan, 'lineas': leer_lineas_del_plan(ruta, alternativa=declarado.get('alternativa')), 'declarado': dict(declarado)}


def nominales(texto: str, unidad: str) -> list[float]:
    """Los valores «60/22,9/10 kV» o «25/25/25 MVA» del nombre de un equipo; vacío si no los dice."""
    m = re.search(rf'({_NUMERO}(?:\s*/\s*{_NUMERO})*)\s*{unidad}\b', texto, re.IGNORECASE)
    return [float(x.replace(',', '.')) for x in re.split(r'\s*/\s*', m.group(1))] if m else []


def _cerca(a: Any, b: float) -> bool:
    return a not in (None, '') and abs(float(a) / b - 1) <= _MISMO_NIVEL


def barras_de_set(red: RedArea, nombre: str) -> set[str]:
    """Las barras de una SET: las que llevan todas las palabras de su nombre con menos palabras de más («Derv. X» no es la SET
    X), las de sus transformadores y las unidas a ellas."""
    pedidas = palabras_de_set(nombre)
    casos: dict[str, int] = {}
    for b in red.de_tipo('barra'):
        # Una barra de un patio se llama «9»: su SET está en la carpeta que la contiene.
        carpeta = str(b['id']).replace('\\', '/').split('/')[-2:-1]
        textos = [str(b.get('set') or '').replace(str(b.get('barra_f121') or ' '), ' '), str(b.get('nombre') or ''),
                  *(carpeta if not palabras_de_set(b.get('nombre')) else ())]
        suyas = [w for t in textos if (w := palabras_de_set(t.split('.')[0] if t in carpeta else t)) and pedidas <= w]
        if pedidas and suyas:
            casos[str(b['id'])] = min(len(w - pedidas) for w in suyas)
    if not casos:
        return set()
    propias = {b for b, sobran in casos.items() if sobran == min(casos.values())}
    for t in ('trafo2', 'trafo3'):
        for e in red.de_tipo(t):
            lados = {str(e[k]) for k in ('hv', 'mv', 'lv') if e.get(k)}
            if lados & propias:
                propias = propias | lados
    return set().union(*(juntas(red, b) for b in propias))


class _Armado:
    def __init__(self, red: RedArea, leido: Mapping[str, Any], catalogo: CatalogoObras,
                 partida: Sequence[Mapping[str, Any]]) -> None:
        self.red, self.leido, self.catalogo, self.dicho = red, leido, catalogo, leido['declarado']
        self.obras: list[Obra] = []
        self.pendientes: list[str] = []
        self.avisos: list[str] = []
        self.aparte: list[dict[str, Any]] = []
        self.nuevas: dict[str, str] = {}
        self.partida = list(partida)
        #: las SET que el plan crea, y las que solo reciben una barra.
        self.creadas: set[str] = set()
        self.primario: dict[str, float | None] = {}

    # ------------------------------------------------------------------ la red
    def barra(self, set_: str, kv: float) -> dict[str, Any] | None:
        """La barra de una SET en un nivel, o ``None`` si no la tiene; varias sin unir entre ellas no se eligen solas."""
        dichas = {float(k): v for k, v in ((self.dicho.get('sets') or {}).get(set_) or {}).items()}
        if (dicha := next((v for k, v in dichas.items() if _cerca(k, kv)), None)) is not None:
            hallada = [b for b in self.red.de_tipo('barra') if dicha in (b['id'], b.get('nombre'))]
            if len(hallada) != 1:
                raise PitError(f'{set_}: la barra declarada {dicha!r} ' + ('no está en la red' if not hallada else 'se repite'))
            return hallada[0]
        suyas = barras_de_set(self.red, set_)
        en_kv = sorted((b for b in self.red.de_tipo('barra') if str(b['id']) in suyas and _cerca(b.get('kv'), kv)),
                       key=lambda b: str(b['id']))
        if not en_kv:
            return None
        fijas = {str(e['barra']) for e in self.red.de_tipo('red_externa')}
        # Entre fronteras da igual cuál: la línea que llega a ellas no cambia el flujo del área.
        if (len({frozenset(juntas(self.red, b['id'])) for b in en_kv}) > 1
                and not all(juntas(self.red, b['id']) & fijas for b in en_kv)):
            raise PitError(f'{set_}: tiene varias barras de {kv:g} kV sin unir ({", ".join(str(b.get("nombre")) for b in en_kv)}); '
                           'declare la suya en «sets»')
        usos = lambda b: sum(str(b['id']) in map(str, (e.get('desde'), e.get('hasta'), e.get('hv')))
                             for t in ('linea', 'trafo2', 'trafo3') for e in self.red.de_tipo(t))
        return max(en_kv, key=lambda b: (b.get('rol') == 'carga', usos(b)))

    def poner(self, cambios: Sequence[Mapping[str, Any]]) -> None:
        self.red = aplicar(self.red, cambios)

    def barra_nueva(self, set_: str, kv: float) -> tuple[str, dict[str, Any]]:
        parecida = min((b for b in self.red.de_tipo('barra') if _cerca(b.get('kv'), kv)),
                       key=lambda b: (not b.get('en_area'), str(b['id'])), default=None)
        kv = float(parecida['kv']) if parecida else kv
        e = {'id': f'{ORIGEN}/{set_}/{kv:.4g}', 'nombre': f'{set_} {kv:.4g}', 'tipo': 'barra', 'kv': kv, 'set': set_, 'en_area': 1}
        if parecida:
            e.update({k: parecida[k] for k in ('areas', 'titular') if parecida.get(k)}, junto_a=parecida['id'])
        self.nuevas[e['nombre']] = e['id']
        return e['id'], {'accion': 'alta', 'elemento': e, 'sin_inversion': True}

    # ------------------------------------------------------------------ los equipos
    def costo(self, o: Mapping[str, Any], cantidad: float = 1.0) -> dict[str, Any]:
        codigo = str(o['modulo'])
        return {'codigo': str((self.dicho.get('equivalencias') or {}).get(codigo, codigo)), 'cantidad': cantidad}

    def solo_costo(self, o: Mapping[str, Any], cantidad: float = 1.0) -> dict[str, Any]:
        """Una celda, o lo que se paga y el flujo no ve."""
        texto = f'{o.get("elemento")} {o.get("nombre")}'.upper()
        return {'accion': 'alta', 'costo': self.costo(o, cantidad), 'elemento': {
            'id': f'{ORIGEN}/{o["hoja"]}/{o["fila"]}', 'nombre': str(o.get('nombre') or ''), 'tipo': 'celda', 'kv': o.get('kv'),
            'set': o['instalacion'], 'titular': o.get('titular'), 'kv_primario': self.primario.get(o['instalacion']),
            **({'funcion': 'alimentador'} if 'ALIMENTADOR' in texto else {})}}

    def transformador(self, o: Mapping[str, Any]) -> list[dict[str, Any]]:
        texto = str(o.get('nombre') or '')
        kvs, mvas = nominales(texto, 'kV'), nominales(texto, 'MVA')
        lados = _LADOS.get(len(kvs))
        if lados is None or not mvas:
            raise PitError(f'«{texto}» no dice sus tensiones y su potencia')
        mvas = mvas if len(mvas) == len(kvs) else [mvas[0]] * len(kvs)
        tipo = f'trafo{len(kvs)}'
        iguales = [t for t in self.red.de_tipo(tipo) if all(_cerca(t.get(f'vn_{k}_kv'), v) for k, v in zip(lados, kvs))]
        campo = 'sn_mva' if tipo == 'trafo2' else 'sn_hv_mva'
        plantilla = min(iguales, key=lambda t: (abs(float(t[campo]) - mvas[0]), str(t['id'])), default=None)
        dados = dict((self.dicho.get('parametros') or {}).get(o['modulo']) or {})
        base = {k: v for k, v in (plantilla or {}).items() if k not in _NO_ES_DE_LA_PLANTILLA}
        suyas = barras_de_set(self.red, o['instalacion'])
        # El que se suma a uno de la SET va en sus mismas barras: una SET con dos barras de media sin unir no es ambigua.
        gemelo = next((t for t in iguales if {str(t[k]) for k in lados} & suyas), None)
        altas, conexion = [], {}
        for k, v in zip(lados, kvs):
            b = {'id': gemelo[k]} if gemelo else self.barra(o['instalacion'], v)
            if b is None:
                conexion[k], alta = self.barra_nueva(o['instalacion'], v)
                altas.append(alta)
            else:
                conexion[k] = b['id']
        e = {**base, **{f'vn_{k}_kv': base.get(f'vn_{k}_kv', v) for k, v in zip(lados, kvs)},
             **({'sn_mva': mvas[0]} if tipo == 'trafo2' else {f'sn_{k}_mva': s for k, s in zip(lados, mvas)}),
             **conexion, 'tipo': tipo, 'id': f'{ORIGEN}/{o["hoja"]}/{o["fila"]}', 'nombre': texto, 'set': o['instalacion'],
             'titular': o.get('titular'), 'en_area': 1}
        if plantilla:
            e['pfe_kw'] = float(plantilla['pfe_kw']) * mvas[0] / float(plantilla[campo])
            e['fuente'] = {'parametros_de': plantilla['id']}
        e.update(dados)
        self.completo(e, texto)
        return [*altas, {'accion': 'alta', 'elemento': e, 'costo': self.costo(o)}]

    def banco(self, o: Mapping[str, Any]) -> list[dict[str, Any]]:
        texto = str(o.get('nombre') or '')
        kv, q = nominales(texto, 'kV'), nominales(texto, 'MVAR')
        b = self.barra(o['instalacion'], kv[0]) if kv and q else None
        if b is None:
            raise PitError(f'«{texto}» no dice su tensión y su potencia, o la SET no tiene esa barra')
        return [{'accion': 'alta', 'costo': self.costo(o), 'elemento': {
            'id': f'{ORIGEN}/{o["hoja"]}/{o["fila"]}', 'nombre': texto, 'tipo': 'compensacion', 'barra': b['id'], 'kv': b['kv'],
            'q_mvar': q[0], 'set': o['instalacion'], 'titular': o.get('titular')}}]

    def linea(self, tramos: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]]) -> list[dict[str, Any]]:
        """Los tramos seguidos de una línea (aéreo, subterráneo): una sola en el flujo, cada uno con su costo."""
        x = max((t for _o, t in tramos), key=lambda t: t['longitud_km'] or 0)
        kv, km = float(x['kv'] or 0), sum(float(t['longitud_km'] or 0) for _o, t in tramos)
        costos = [self.solo_costo(o, float(t['longitud_km'] or 0) * t['factor']) for o, t in tramos]
        if kv <= 0 or km <= 0:
            raise PitError(f'{x["desde"]} - {x["hasta"]}: el F-301 no dice su tensión o su longitud')
        extremos = []
        for s in (x['desde'], x['hasta']):
            if (b := self.barra(s, kv)) is None:
                raise PitError(f'{x["desde"]} - {x["hasta"]}: la red no tiene la barra de {kv:g} kV de {s}')
            extremos.append(b)
        unidas = [juntas(self.red, b['id']) for b in extremos]
        fijas = {str(e['barra']) for e in self.red.de_tipo('red_externa')}
        if all(u & fijas for u in unidas):
            # Entre dos barras que el modelo mantiene a tensión fija, una línea solo haría circular la diferencia entre ellas.
            self.avisos.append(f'{x["desde"]} - {x["hasta"]}, {kv:g} kV: une dos fronteras del modelo; entra su costo y no cambia el '
                               'flujo del área')
            return costos
        cerca = [e for e in self.red.de_tipo('linea') if _cerca(e.get('kv') or kv, kv)]
        lados = lambda e: (str(e['desde']), str(e['hasta']))
        mismas = [e for e in cerca if any(a in unidas[0] and b in unidas[1] for a, b in (lados(e), lados(e)[::-1]))]
        vecinas = [e for e in cerca if set(lados(e)) & (unidas[0] | unidas[1])]
        plantilla = min(mismas or vecinas or cerca, key=lambda e: (float(e['max_i_ka']), str(e['id'])), default={})
        base = {k: v for k, v in plantilla.items() if k not in _NO_ES_DE_LA_PLANTILLA}
        e = {**base, 'tipo': 'linea', 'kv': kv, 'desde': extremos[0]['id'], 'hasta': extremos[1]['id'], 'longitud_km': km,
             'titular': tramos[0][0].get('titular'), 'en_area': 1, 'fuente': {'parametros_de': plantilla.get('id')},
             **((self.dicho.get('parametros') or {}).get(x['modulo']) or {})}
        out = []
        for n in range(max(int(t['ternas']) for _o, t in tramos)):
            una = {**e, 'id': f'{ORIGEN}/{x["hoja"]}/{x["fila"]}/{n + 1}', 'nombre': f'LT {x["desde"]} - {x["hasta"]} {n + 1}'}
            self.completo(una, una['nombre'])
            out.append({'accion': 'alta', 'elemento': una, 'sin_inversion': True})
        return [*out, *costos]

    def completo(self, e: Mapping[str, Any], nombre: str) -> None:
        if faltan := [k for k in REQUERIDOS[e['tipo']] if e.get(k) in (None, '')]:
            raise PitError(f'«{nombre}»: la red no tiene un equipo igual del que tomar {", ".join(faltan)}; declárelos en «parametros»')

    # ------------------------------------------------------------------ el plan
    def obra(self, nombre: str, anio: int, cambios: list[dict[str, Any]], motivo: str) -> None:
        self.poner(cambios)
        self.obras.append(Obra(nombre, anio, cambios, motivo=motivo, variacion=nombre_seguro(f'PIT_{anio}_{nombre}'), fija=True))

    def intentar(self, armar_: Any, donde: str, si_no: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Lo que no se conecta entra con su costo y queda nombrado: callarlo abarataría el plan vigente."""
        antes = dict(self.nuevas)
        try:
            return armar_()
        except PitError as exc:
            self.nuevas = antes
            self.pendientes.append(f'plan vigente, {donde}: {exc}')
            return list(si_no)

    def hacer(self) -> None:
        suyos = set(self.dicho.get('titulares') or ())
        todas = [o for o in self.leido['obras'] if not suyos or o['titular'] in suyos]
        for x in self.dicho.get('ya_en_la_red') or ():
            filas = {int(f) for f in x['filas']}
            if sin := filas - {int(o['fila']) for o in self.leido['obras']}:
                self.pendientes.append(f'plan vigente, «{x["nombre"]}»: el F-305 no tiene obras en las filas {sorted(sin)}')
            todas = [o for o in todas if int(o['fila']) not in filas]
            self.avisos.append(f'plan vigente: «{x["nombre"]}» ya está en la red de partida; ni se añade ni se cuesta otra vez '
                               f'({x["fuente"]["documento"]}, pág. {x["fuente"]["pagina"]})')
        if fuera := sorted({o['titular'] for o in self.leido['obras']} - {o['titular'] for o in todas}):
            self.avisos.append(f'plan vigente: no se comparan las obras de {", ".join(fuera)}, que no son de los titulares declarados')
        self.primario = {o['instalacion']: max(nominales(o['nombre'], 'kV'), default=None) for o in todas
                         if o['escalon'] == 'transformador'}
        for o in todas:
            if o['escalon'] != 'transformador' and o['instalacion'] not in self.primario:
                self.primario[o['instalacion']] = max((float(b['kv']) for b in self.red.de_tipo('barra')
                                                       if str(b['id']) in barras_de_set(self.red, o['instalacion'])), default=None)
        reserva = [o for o in todas if o['escalon'] == 'transformador' and 'RESERVA' in o['nombre'].upper()]
        self.aparte = [self.solo_costo(o) for o in reserva]
        libres = list(self.leido['lineas'])
        de_linea: dict[tuple[int, str, str], list[tuple[Any, Any]]] = {}
        por_set: dict[tuple[int, str], list[Any]] = {}
        for o in todas:
            if o in reserva:
                continue
            if o['escalon'] != 'terna':
                por_set.setdefault((o['anio'], o['instalacion']), []).append(o)
                continue
            t = next((t for t in libres if (t['anio'], t['modulo']) == (o['anio'], o['modulo'])
                      and abs((t['longitud_km'] or 0) - (o['longitud_km'] or 0)) <= 0.01), None)
            if t is None:
                self.pendientes.append(f'plan vigente, «{o["nombre"]}»: su tramo no está en el F-301; entra solo su costo')
                self.obra(f'{o["nombre"]} (F-305, fila {o["fila"]})', o['anio'], [self.solo_costo(o, o['longitud_km'] or 1.0)], 'F-305')
                continue
            libres.remove(t)
            de_linea.setdefault((o['anio'], t['desde'], t['hasta']), []).append((o, t))
        anios = sorted({a for a, *_ in [*por_set, *de_linea]} | {int(x['anio']) for x in self.dicho.get('operacion') or ()})
        for anio in anios:
            for v in [v for v in self.partida if int(v['anio']) <= anio]:
                self.partida.remove(v)
                self.poner(v['cambios'])
            tenia = self.red
            # La operación que ya se puede hacer va antes (la SET que nace de un equipo rotado); la demás, tras las obras, y
            # también la que quita un equipo: el que lo sustituye toma sus barras.
            esperan = [x for x in self.dicho.get('operacion') or () if int(x['anio']) == anio
                       and (any(c.get('accion') == 'baja' for c in x['cambios']) or not self.operacion(x, True))]
            for (_a, set_), obras in sorted((k, v) for k, v in por_set.items() if k[0] == anio):
                nueva, cambios = not barras_de_set(tenia, set_), []
                for o in obras:
                    armar_ = {'transformador': self.transformador, 'compensacion': self.banco}.get(o['escalon'] or '')
                    if armar_ and not (o['escalon'] == 'compensacion' and not nominales(o['nombre'], 'MVAR')):
                        cambios += self.intentar(lambda f=armar_, x=o: f(x), set_, [self.solo_costo(o)])
                    else:
                        cambios.append(self.solo_costo(o))
                if nueva and any(self.sirve(o) for o in obras):
                    self.creadas.add(set_)
                if set_ in self.creadas and set_ not in (self.dicho.get('sin_comunes') or ()):
                    comunes = self.catalogo.variantes.get('set_comun') or ()
                    cambios += [{'accion': 'alta', 'costo': {'codigo': m.codigo, 'cantidad': 1.0}, 'elemento': {
                        'id': f'{ORIGEN}/{set_}/{m.codigo}', 'tipo': 'celda', 'set': set_, 'titular': obras[0]['titular'],
                        'kv': self.primario.get(set_)}} for m in comunes]
                    self.avisos.append(f'plan vigente, {set_}: SET nueva; lleva las obras comunes que llevan las SET nuevas de las '
                                       'alternativas' if comunes else f'plan vigente, {set_}: SET nueva sin obras comunes: el '
                                       'perfil no las declara (set_comun)')
                self.obra(f'{set_} ({anio})', anio, cambios, 'F-302')
            for (_a, desde, hasta), tramos in sorted(((k, v) for k, v in de_linea.items() if k[0] == anio), key=lambda x: x[0]):
                self.obra(f'LT {desde} - {hasta} ({anio})', anio, self.intentar(
                    lambda ts=tramos: self.linea(ts), 'línea',
                    [self.solo_costo(o, float(t['longitud_km'] or 0) * t['factor']) for o, t in tramos]), 'F-301')
            for x in esperan:
                self.operacion(x)
        self.con_su_nivel()
        self.sin_alimentar()

    def con_su_nivel(self) -> None:
        """107:RF-321: la tensión del lado primario de una SET que al empezar no existía (nace de un transformador que rota). Sin
        ella, sus celdas y sus obras comunes no tenían nivel en el cuadro del COyM."""
        hallada: dict[str, float | None] = {}
        for e in (c['elemento'] for o in self.obras for c in o.cambios if isinstance(c['elemento'], dict)):
            set_ = e.get('set')
            if e.get('tipo') != 'celda' or not set_ or (e.get('kv_primario') and e.get('kv')):
                continue
            if set_ not in hallada:
                suyas = barras_de_set(self.red, set_)
                hallada[set_] = max((float(b['kv']) for b in self.red.de_tipo('barra') if str(b['id']) in suyas), default=None)
            if hallada[set_]:
                e['kv_primario'] = e.get('kv_primario') or hallada[set_]
                e['kv'] = e.get('kv') or hallada[set_]

    @staticmethod
    def sirve(o: Mapping[str, Any]) -> bool:
        return o['escalon'] == 'transformador' or 'TRANSFORMADOR' in str(o['nombre']).upper()

    def operacion(self, x: Mapping[str, Any], prueba: bool = False) -> bool:
        """107:RF-311: lo que el plan hace sin comprar, con la misma forma de la red de partida."""
        antes, nuevas, cambios = self.red, dict(self.nuevas), []
        try:
            for c in x['cambios']:
                hecho = cambio_declarado(self.red, c, self.nuevas, f'{ORIGEN} {x["nombre"]}')
                if hecho['accion'] == 'alta':
                    hecho['sin_inversion'] = True
                self.poner([hecho])
                cambios.append(hecho)
        except PitError as exc:
            self.red, self.nuevas = antes, nuevas
            if not prueba:
                self.pendientes.append(f'plan vigente, «{x["nombre"]}»: {exc}')
            return False
        self.red = antes
        self.obra(str(x['nombre']), int(x['anio']), cambios, f'{x["fuente"]["documento"]}, pág. {x["fuente"]["pagina"]}')
        return True

    def sin_alimentar(self) -> None:
        """Una SET nueva que nada alimenta, o que no toma carga, no dice nada de la red: se pide lo que falta."""
        nuevas = {str(b['id']): b for b in self.red.de_tipo('barra') if str(b['id']).startswith(f'{ORIGEN}/')}
        llegan = {str(e[k]) for t, ks in (('linea', ('desde', 'hasta')), ('union', ('desde', 'hasta')), ('red_externa', ('barra',)))
                  for e in self.red.de_tipo(t) for k in ks if e.get(k)}
        toman = {str(t['hasta']) for t in self.red.de_tipo('traslado')}
        por_set: dict[str, list[str]] = {}
        for i, b in nuevas.items():
            por_set.setdefault(str(b.get('set') or ''), []).append(i)
        for set_, suyas in sorted(por_set.items()):
            if set_ in self.creadas and not set(suyas) & llegan:
                self.pendientes.append(f'plan vigente, {set_}: ningún formato dice qué la alimenta; declárelo en «operacion»')
            if not set(suyas) & toman:
                self.pendientes.append(f'plan vigente, {set_}: sin la carga que toma de otra SET; declárela en «operacion»')


def armar(red: RedArea, leido: Mapping[str, Any], catalogo: CatalogoObras,
          partida: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """107:RF-308 a RF-312: ``{obras, aparte, avisos, pendientes, fuente}``. ``red``: la del primer año del estudio;
    ``partida``: las obras ya aprobadas que entran después (``red_partida.preparar``), en las que el plan puede apoyarse."""
    a = _Armado(red, leido, catalogo, partida)
    a.hacer()
    return {'obras': a.obras, 'aparte': a.aparte, 'avisos': a.avisos, 'pendientes': a.pendientes,
            'fuente': {'documento': leido['declarado'].get('documento'), 'libro': leido['libro'], 'hoja': leido['hoja'],
                       'sha256': leido['sha256']}}
