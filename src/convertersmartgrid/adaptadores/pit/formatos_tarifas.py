"""Los formatos del Título IV del Estudio de Tarifas y Compensaciones, celda a celda en la plantilla oficial
(F-301 a F-306, F-401 y F-501 a F-523; 107:RF-108).

Por qué (revisión de cob2-pit-B, 2026-12-08): ``estudio_tarifas`` ya calculaba el contenido de cada formato, pero el
titular entrega los libros oficiales de Osinergmin, no una tabla propia. Estos formatos no tienen filas de ejemplo con
una marca que se repita, como los del plan (F-1xx, F-205): son rejillas de secciones (un sistema eléctrico, un titular,
una SET) con rótulos fijos. Por eso cada formato declara en ``config/pit_mapeo_formatos.json`` sus **zonas**: las filas
de la plantilla que ocupa, las columnas que escribe y los rótulos que deben seguir en la plantilla transcrita; y su
constructor de aquí arma los renglones de cada zona desde el estudio, con los rótulos de la plantilla en cada sección.

Reglas de la escritura, las mismas para los 30 formatos:
- un renglón escribe sus celdas en la fila que le toca; si la zona tiene más renglones que filas la plantilla, se dice
  dónde insertar las que faltan (``insertar_en``) y las de abajo ya cuentan con ellas;
- un texto de ejemplo de la plantilla en una fila usada o sobrante («SISTEMA ELÉCTRICO 2», «…») se vacía con su motivo:
  un rótulo de ejemplo junto a datos de otra sección engañaría;
- un valor que falta sale vacío con su motivo, nunca supuesto; las celdas sombreadas no se escriben (``no_llenar``);
- un formato por año o por titular y año (F-302, F-303, F-304, F-503, F-505) va una hoja por cada uno, como F-106;
- una celda que sale de otro formato (art. 30.2, Gráfico 2) lo declara aquí, en su renglón: ``_origen`` (letra → el
  formato, la ``clave`` o los valores de la fila de origen, su campo y el factor de unidades) y, en el renglón de origen,
  ``_clave`` (qué elemento, titular, parte o mes es). ``vinculos_formatos`` los resuelve sobre lo llenado y el libro
  escribe la fórmula hacia el origen (107:RF-128).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ...dominio.pit import PitError
from ...dominio.pit import norma as norma_pit
from ...dominio.pit import tarifas as T
from ...dominio.registro_normativo import RegistroNormativo
from .plantillas import MOTOR, cargar_mapeo, aplicar_no_llenar as _aplicar_no_llenar, comprobar as _comprobar, plantilla as _plantilla

__all__ = ['FUENTE', 'CONSTRUCTORES', 'celdas_de_rejilla', 'mapeador']

#: La clave de la fuente de estos formatos en ``llenado.llenar_formatos``: ``{'fuente', 'estudio', 'entrada'}``, con el
#: resultado de ``estudio_tarifas.estudiar_tarifas`` y la entrada con que se calculó.
FUENTE = 'tarifas'
_COMP = T.COMPONENTES  # MN, ME, Al, Cu
#: Orden de las columnas de componentes en F-302 (fila 10: Extranjera, Nacional, Aluminio, Cobre).
_COMP_F302 = ('ME', 'MN', 'Al', 'Cu')
#: Orden de las columnas de F-522 y F-523 (Extranjera, Nacional, Cobre, Aluminio).
_COMP_F522 = ('ME', 'MN', 'Cu', 'Al')
_SIN_USO = 'texto de ejemplo de la plantilla en una fila que el estudio no usa: se deja vacía'
_OTRO_TEXTO = 'texto de ejemplo de la plantilla en una fila que el estudio usa para otro renglón: se deja vacía'
_VACIADA = 'rótulo de ejemplo de la plantilla vaciado (no es un dato)'
_MESES = ('Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic')
_CONCEPTOS = {'servicios_auxiliares': 'aux',
              'obras_civiles': 'comunes', 'edificio_control': 'comunes', 'red_tierra': 'comunes',
              'instalaciones_exterior': 'comunes',
              'terreno': 'indirectos', 'supervision': 'indirectos', 'gastos_administrativos': 'indirectos',
              'gastos_financieros': 'indirectos'}


def _letra(n: int) -> str:
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _numero(letra: str) -> int:
    n = 0
    for ch in letra:
        n = n * 26 + ord(ch) - 64
    return n


def _letras(rango: str) -> list[str]:
    a, b = rango.split(':')
    return [_letra(i) for i in range(_numero(a), _numero(b) + 1)]


def _r(v: Any, nd: int = 2) -> Any:
    return None if v is None else round(float(v), nd)


# --------------------------------------------------------------------------------------------- la escritura
def celdas_de_rejilla(registro: RegistroNormativo, codigo: str, datos: Mapping[str, Any],
                      mapeo: Mapping[str, Any] | None = None, fecha: str | None = None) -> dict[str, Any]:
    """Las celdas de ``codigo`` desde ``datos``: ``fuente`` (nombre y huella) y ``hojas``, cada una con ``cabecera``
    (campo → valor), ``_motivos_cabecera`` y ``zonas`` (zona → renglones; cada renglón, letra → valor, con
    ``_motivos`` y ``_calculo`` por letra y, si su sombreado es el de otra fila de la plantilla, ``_plantilla_fila``).
    Una zona que no llega (``None``) queda como hueco con el motivo de ``_motivos_zonas``."""
    fuente = datos.get('fuente') or {}
    if not str(fuente.get('nombre') or '').strip() or not str(fuente.get('huella') or '').strip():
        raise PitError(f'{codigo}: la fuente necesita su nombre y su huella (fuente={fuente!r})')
    mapeo = cargar_mapeo() if mapeo is None else mapeo
    definicion = mapeo['formatos'].get(codigo)
    if definicion is None or 'zonas' not in definicion:
        raise PitError(f'{codigo}: sin zonas en config/pit_mapeo_formatos.json')
    plantilla, rv = _plantilla(registro, codigo, fecha)
    regla = {'clave': rv.regla.clave, 'norma': rv.norma.acto, 'estado': rv.estado, 'pagina': rv.regla.pagina,
             'huella': rv.huella()}
    base = {'fuente': {'nombre': str(fuente['nombre']), 'huella': str(fuente['huella'])}, 'motor': MOTOR,
            'regla': regla}
    for c in definicion.get('cabecera', ()):
        _comprobar(codigo, plantilla, *c['rotulo'])
    for z in definicion['zonas']:
        for rot in z.get('comprobar', ()):
            _comprobar(codigo, plantilla, *rot)
    celdas: list[dict[str, Any]] = []
    huecos: list[dict[str, Any]] = []
    insertar: dict[str, int] = {}
    insertar_en: list[dict[str, Any]] = []
    copiar: list[dict[str, Any]] = []
    hojas = list(datos.get('hojas') or ())
    if not hojas:
        huecos.append({'bloque': 'hojas', 'causa': datos.get('motivo') or 'el estudio no trae datos para este formato'})
    for k, h in enumerate(hojas, start=1):
        hoja = codigo if k == 1 else f'{codigo} ({k})'
        if k > 1:
            copiar.append({'de': codigo, 'a': hoja, 'clave': h.get('clave')})
        for c in definicion.get('cabecera', ()):
            valor = (h.get('cabecera') or {}).get(c['campo'])
            traza = {**base, 'campo': c['campo'], 'calculo': 'dato del estudio de tarifas'}
            if valor is None:
                traza['motivo'] = ((h.get('_motivos_cabecera') or {}).get(c['campo'])
                                   or f'el estudio no trae «{c["campo"]}»')
            fila, letra = int(''.join(ch for ch in c['celda'] if ch.isdigit())), ''.join(
                ch for ch in c['celda'] if ch.isalpha())
            celdas.append({'id': f'{hoja}!cabecera:{c["campo"]}', 'cuadro': codigo, 'bloque': 'cabecera', 'fila': 0,
                           'campo': c['campo'], 'columna': c['rotulo'][2], 'celda': f'{hoja}!{c["celda"]}',
                           'valor': valor, 'traza': traza, '_plantilla': (fila, letra)})
        desplazamiento = 0
        for z in definicion['zonas']:
            desde, hasta = int(z['desde']), int(z['hasta'])
            letras = _letras(z['letras'])
            capacidad = hasta - desde + 1
            inicio = desde + desplazamiento
            renglones = (h.get('zonas') or {}).get(z['zona'])
            if renglones is None:
                huecos.append({'bloque': z['zona'], 'hoja': hoja, 'fila_plantilla': inicio,
                               'causa': (h.get('_motivos_zonas') or {}).get(z['zona'])
                               or f'el estudio no trae «{z["zona"]}»'})
                renglones = []
            n = len(renglones)
            bloque = z['zona'] if k == 1 else f'{z["zona"]}:{hoja}'
            if n > capacidad:
                insertar[bloque] = n - capacidad
                insertar_en.append({'hoja': hoja, 'bloque': bloque, 'fila': inicio + capacidad,
                                    'filas': n - capacidad})
            for i in range(max(n, capacidad)):
                fila_hoja = inicio + i
                de_plantilla = {x: plantilla[(desde + i, x)] for x in letras
                                if i < capacidad and (desde + i, x) in plantilla}
                if i >= n:
                    for x in de_plantilla:
                        celdas.append(_celda(codigo, hoja, z['zona'], i + 1, x, fila_hoja, None,
                                             {**base, 'campo': x, 'calculo': _VACIADA, 'motivo': _SIN_USO}, (desde + i, x), limpiar=True))
                    continue
                r = renglones[i]
                motivos, calculos = r.get('_motivos') or {}, r.get('_calculo') or {}
                fila_pl = int(r.get('_plantilla_fila') or (desde + min(i, capacidad - 1)))
                escritas = set()
                for x in letras:
                    if x not in r:
                        continue
                    valor = r[x]
                    traza = {**base, 'campo': x, 'calculo': calculos.get(x) or r.get('_calculo_fila')
                             or 'dato del estudio de tarifas'}
                    if valor is None:
                        traza['motivo'] = motivos.get(x) or r.get('_motivo_fila') or 'el estudio no trae este valor'
                    celdas.append(_celda(codigo, hoja, z['zona'], i + 1, x, fila_hoja, valor, traza, (fila_pl, x)))
                    # 107:RF-128: la clave del renglón y el origen de la celda derivada viajan con la celda.
                    if r.get('_clave'):
                        celdas[-1]['clave'] = dict(r['_clave'])
                    if (r.get('_origen') or {}).get(x):
                        celdas[-1]['origen'] = dict(r['_origen'][x])
                    escritas.add(x)
                for x in sorted(set(de_plantilla) - escritas, key=_numero):
                    celdas.append(_celda(codigo, hoja, z['zona'], i + 1, x, fila_hoja, None,
                                         {**base, 'campo': x, 'calculo': _VACIADA, 'motivo': _OTRO_TEXTO}, (fila_pl, x), limpiar=True))
            desplazamiento += max(0, n - capacidad)
        huecos += [{**x, 'hoja': hoja} for x in h.get('huecos') or ()]
    avisos = _aplicar_no_llenar(codigo, rv, celdas)
    salida = {'codigo': codigo, 'celdas': celdas, 'huecos': huecos, 'filas_a_insertar': insertar,
              'insertar_en': insertar_en, 'grupos_a_insertar': {}, 'regla': regla, 'avisos': avisos}
    if copiar:
        salida['hojas_a_copiar'] = copiar
    return salida


def _celda(codigo, hoja, zona, i, letra, fila, valor, traza, plantilla, limpiar=False):
    c = {'id': f'{hoja}!{zona}:{i}:{letra}', 'cuadro': codigo, 'bloque': zona, 'fila': i, 'campo': letra,
         'columna': letra, 'celda': f'{hoja}!{letra}{fila}', 'valor': valor, 'traza': traza, '_plantilla': plantilla}
    if limpiar:
        c['limpiar'] = True
    return c


# --------------------------------------------------------------------------------------------- lo común del estudio
class _Ctx:
    """Lo que comparten los constructores: el estudio, su entrada, la plantilla y las series por elemento y año."""

    def __init__(self, est: Mapping[str, Any], ent: Mapping[str, Any], pl: Mapping[tuple[int, str], str]):
        self.est, self.ent, self.pl = est, ent, pl
        self.el = {str(e['id']): e for e in est.get('elementos') or ()}
        self.anios = est.get('anios_peaje')
        self.tasa = float(est['reglas']['tasa'])
        self.tc = ent.get('tipo_cambio')
        self.titulares = sorted({str(e.get('titular')) for e in self.el.values()})

    def texto(self, fila: int, letras: Sequence[str] | None = None) -> dict[str, str]:
        """Los textos de la fila ``fila`` de la plantilla (los rótulos que se copian en cada sección)."""
        return {x: t for (f, x), t in self.pl.items() if f == fila and (letras is None or x in letras)}

    def en_servicio(self, eid: str, anio: int) -> bool:
        return int(self.el[eid].get('anio') or 0) <= int(anio)

    def anualidad(self, eid: str) -> float | None:
        return (self.est['cma'].get(eid) or {}).get('anualidad')

    def coym(self, eid: str) -> float | None:
        return (self.est['coym'].get(eid) or {}).get('coym')

    def it(self, eid: str) -> float:
        x = self.est['it'].get(eid) or {}
        return float(x.get('anualizado_potencia', 0.0) + x.get('anualizado_energia', 0.0)) if x.get('aplica') else 0.0

    def fraccion(self, eid: str) -> dict[str, float] | None:
        comp = (self.est['costos'].get(eid) or {}).get('componentes')
        if not comp:
            return None
        total = sum(comp.values())
        return {c: comp[c] / total for c in _COMP} if total else None


_SIN_ANIOS = 'sin el año de inicio de los peajes (anio_inicio_peajes): no hay años del periodo'
_ETIQUETA_PARTE = {'MAT': 'Transmisión MAT', 'MAT/AT': 'Transformación MAT/AT', 'AT': 'Transmisión AT',
                   'AT/MT': 'Transformación AT/MT'}


def _hoja(cabecera=None, zonas=None, motivos_zonas=None, clave=None, huecos=None, motivos_cabecera=None):
    return {'cabecera': cabecera or {}, 'zonas': zonas or {}, '_motivos_zonas': motivos_zonas or {}, 'clave': clave,
            'huecos': huecos or [], '_motivos_cabecera': motivos_cabecera or {}}


def _area(c: _Ctx) -> dict[str, Any]:
    return {'area': c.est.get('area')}


# --------------------------------------------------------------------------------------------- F-301 a F-306, F-401
def _f301(c: _Ctx) -> list[dict[str, Any]]:
    filas, totales = [], {x: 0.0 for x in 'OPQRT'}
    completos = {x: True for x in 'OPQRT'}
    for eid, k in c.est['costos'].items():
        e = c.el[eid]
        if e.get('tipo') != 'linea':
            continue
        cu = (e.get('modulo') or {}).get('componentes') or {}
        val = k.get('componentes_basico') or {}
        r = {'A': e.get('anio'), 'B': eid, 'C': e.get('desde'), 'D': e.get('hasta'), 'E': e.get('nombre') or eid,
             'F': e.get('titular'), 'G': e.get('kv'), 'H': e.get('circuitos') or 1, 'I': _r(k.get('cantidad')),
             'J': k.get('modulo'), 'S': _r(k['factor'], 8), 'T': _r(k['costo_total']), '_motivos': {},
             '_clave': {'elemento': eid},
             # SER → Inversión (107:RF-130): la longitud de una línea nueva es la de sus parámetros en el F-206.
             '_origen': {'I': {'formato': 'F-206', 'fila_con': {'codigo': eid}, 'campo': 'longitud_km',
                               'opcional': True}}}
        for x, comp in zip('KLMN', _COMP):
            r[x] = _r(cu.get(comp))
        for x, comp in zip('OPQR', _COMP):
            r[x] = _r(val.get(comp))
            if r[x] is None:
                r['_motivos'][x] = 'el Costo Estándar no trae sus componentes MN/ME/Al/Cu (16.2)'
        for x in 'KLMN':
            if r[x] is None:
                r['_motivos'][x] = 'el módulo no trae su costo unitario por componente'
        for x in 'OPQRT':
            if r[x] is None:
                completos[x] = False
            else:
                totales[x] += r[x]
        filas.append(r)
    total = {'A': 'TOTAL', **{x: (_r(v) if completos[x] and filas else None) for x, v in totales.items()},
             '_motivo_fila': 'sin líneas o con alguna línea sin el dato: el total no se supone'}
    return [_hoja(_area(c), {'lineas': filas + [total]})]


def _parte_de_comunes(c: _Ctx, eid: str) -> tuple[dict[str, dict[str, float] | None], str]:
    """Lo que le toca al elemento de cada concepto de la SET nueva (16.1.1), por componente: su parte del prorrateo
    (``alicuotas.comunes`` entre la suma de los conceptos del grupo). Un concepto sin desagregar no se reparte por
    componente."""
    e = c.el[eid]
    grupo = (c.ent.get('comunes') or {}).get(f'{e.get("set")}|{e.get("anio")}') or {}
    total = sum(float(sum(v.values()) if isinstance(v, Mapping) else v) for v in grupo.values())
    parte = (c.est['costos'][eid].get('alicuotas') or {}).get('comunes') or 0.0
    if not grupo or not total or not parte:
        return {k: {comp: 0.0 for comp in _COMP} for k in ('aux', 'comunes', 'indirectos')}, \
            'sin prorrateo: SET existente o sin obras comunes en el grupo (16.1.1)'
    share = parte / total
    out: dict[str, dict[str, float] | None] = {'aux': None, 'comunes': None, 'indirectos': None}
    for concepto, monto in grupo.items():
        cat = _CONCEPTOS.get(concepto)
        if cat is None:
            continue
        if not isinstance(monto, Mapping):
            out[cat] = None
            return out, f'el concepto {concepto} no viene desagregado en MN/ME/Al/Cu (16.2)'
        acc = out[cat] or {comp: 0.0 for comp in _COMP}
        for comp in _COMP:
            acc[comp] += share * float(monto.get(comp) or 0.0)
        out[cat] = acc
    for cat in out:
        if out[cat] is None:
            out[cat] = {comp: 0.0 for comp in _COMP}
    return out, ''


def _f302(c: _Ctx) -> list[dict[str, Any]]:
    """Una hoja por titular y año (nota (5)); en ella, las SET MAT/AT y luego las AT/MT, cada una con sus elementos, sus
    servicios auxiliares, costos comunes e indirectos y su total."""
    hojas = []
    claves = sorted({(str(e.get('titular')), int(e.get('anio') or 0)) for i, e in c.el.items()
                     if i in c.est['costos'] and e.get('tipo') != 'linea'})
    for titular, anio in claves:
        ids = [i for i, e in c.el.items() if i in c.est['costos'] and e.get('tipo') != 'linea'
               and str(e.get('titular')) == titular and int(e.get('anio') or 0) == anio]
        sets: dict[str, list[str]] = {}
        for i in ids:
            sets.setdefault(str(c.el[i].get('set')), []).append(i)
        mat = sorted(s for s, xs in sets.items() if any(c.el[i].get('nivel') == 'MAT' for i in xs))
        renglones: list[dict[str, Any]] = []
        for titulo_fila, grupo in ((11, mat), (60, sorted(set(sets) - set(mat)))):
            if not grupo:
                continue
            renglones.append({**c.texto(titulo_fila, ['A']), '_plantilla_fila': titulo_fila})
            for s in grupo:
                renglones += _f302_set(c, s, sets[s], titular)
        hojas.append(_hoja({**_area(c), 'titular': titular, 'anio': anio}, {'sets': renglones},
                           clave=f'{titular}|{anio}'))
    return hojas


def _f302_set(c: _Ctx, s: str, ids: list[str], titular: str) -> list[dict[str, Any]]:
    filas: list[dict[str, Any]] = [{'A': f'SET {s}', '_plantilla_fila': 12}, {**c.texto(13, ['A']), '_plantilla_fila': 13}]
    suma = {cat: {comp: 0.0 for comp in _COMP} for cat in ('basico', 'aux', 'comunes', 'indirectos')}
    completo = True
    for i in ids:
        e, k = c.el[i], c.est['costos'][i]
        basico = k.get('componentes_basico')
        partes, motivo = _parte_de_comunes(c, i)
        r: dict[str, Any] = {'A': e.get('nombre') or f'{e.get("tipo")} {i}', 'B': e.get('kv') or e.get('vn_hv_kv'),
                             'C': k.get('modulo'), 'X': _r(k['costo_total']), 'Y': titular, '_plantilla_fila': 14,
                             '_motivos': {}, '_calculo': {}}
        for cat, letras in (('basico', 'DEFG'), ('aux', 'HIJK'), ('comunes', 'LMNO'), ('indirectos', 'PQRS')):
            fuente = basico if cat == 'basico' else partes.get(cat)
            for x, comp in zip(letras, _COMP_F302):
                r[x] = None if fuente is None else _r(fuente[comp])
                if r[x] is None:
                    r['_motivos'][x] = motivo or 'el Costo Estándar no trae sus componentes (16.2)'
                    completo = False
                else:
                    suma[cat][comp] += r[x]
                    if cat != 'basico' and motivo:
                        r['_calculo'][x] = motivo
        for x, comp in zip('TUVW', _COMP_F302):
            partes_x = [r[y] for y in (('DHLP', 'EIMQ', 'FJNR', 'GKOS')[_COMP_F302.index(comp)])]
            r[x] = _r(sum(partes_x)) if None not in partes_x else None
        filas.append(r)
    sa = {x: (_r(suma['aux'][comp]) if completo else None) for x, comp in zip('DEFG', _COMP_F302)}
    cm = {x: (_r(suma['comunes'][comp]) if completo else None) for x, comp in zip('DEFG', _COMP_F302)}
    ind = {x: (_r(suma['indirectos'][comp]) if completo else None) for x, comp in zip('DEFG', _COMP_F302)}
    directos = {x: (_r(suma['basico'][comp] + suma['aux'][comp] + suma['comunes'][comp]) if completo else None)
                for x, comp in zip('DEFG', _COMP_F302)}
    motivo_total = {'_motivo_fila': 'algún elemento de la SET sin sus componentes: el total no se supone'}
    filas += [{**c.texto(22, ['A']), **sa, **motivo_total, '_plantilla_fila': 22},
              {**c.texto(23, ['A']), **cm, **motivo_total, '_plantilla_fila': 23},
              {**c.texto(28, ['A']), **directos, **motivo_total, '_plantilla_fila': 28},
              {**c.texto(29, ['A']), **ind, **motivo_total, '_plantilla_fila': 29}]
    total = {x: (_r(directos[y] + ind[y]) if completo else None) for x, y in zip('TUVW', 'DEFG')}
    total['X'] = _r(sum(c.est['costos'][i]['costo_total'] for i in ids))
    filas.append({**c.texto(34, ['A']), **total, **motivo_total, '_plantilla_fila': 34})
    filas.append({'_plantilla_fila': 35})
    return filas


def _alicuota(c: _Ctx, eid: str, que: str) -> tuple[float | None, float | None, str]:
    """La alícuota del módulo incremental (16.1.3) partida en MN y ME por la proporción del módulo, que declara
    ``modulos_incrementales[set|año][centro_control|telecom]`` con su código, nombre, MN y ME."""
    e = c.el[eid]
    monto = (c.est['costos'][eid].get('alicuotas') or {}).get(que) or 0.0
    m = ((c.ent.get('modulos_incrementales') or {}).get(f'{e.get("set")}|{e.get("anio")}') or {}).get(que) or {}
    mn, me = m.get('MN'), m.get('ME')
    if mn is None or me is None or float(mn) + float(me) <= 0:
        return None, None, f'sin la desagregación MN/ME del módulo incremental de {que} (16.1.3)'
    k = monto / (float(mn) + float(me))
    return monto and k * float(mn), monto and k * float(me), ''


def _f303_f304(que: str) -> Callable[[_Ctx], list[dict[str, Any]]]:
    def construir(c: _Ctx) -> list[dict[str, Any]]:
        hojas = []
        for t in c.titulares:
            filas = []
            for eid, k in c.est['costos'].items():
                e = c.el[eid]
                if str(e.get('titular')) != t or not (k.get('alicuotas') or {}).get(que):
                    continue
                m = ((c.ent.get('modulos_incrementales') or {}).get(f'{e.get("set")}|{e.get("anio")}') or {}).get(que) or {}
                mn, me, motivo = _alicuota(c, eid, que)
                filas.append({'A': m.get('codigo'), 'B': m.get('nombre'), 'C': _r(m.get('MN')), 'D': _r(m.get('ME')),
                              'E': e.get('set'), 'F': eid, 'G': _r(k['costo_total']), 'H': _r(mn), 'I': _r(me),
                              '_motivo_fila': motivo or 'el módulo incremental no se declaró',
                              '_clave': {'elemento': eid}})
            if filas:
                hojas.append(_hoja({**_area(c), 'titular': t}, {'elementos': filas}, clave=t))
        return hojas
    return construir


_TIPO_F305 = {'linea': 'tramo de línea', 'celda': 'celda', 'trafo2': 'transformador', 'trafo3': 'transformador',
              'compensacion': 'compensador reactivo', 'compensador': 'compensador reactivo'}


def _f305(c: _Ctx) -> list[dict[str, Any]]:
    filas = []
    for eid, k in c.est['costos'].items():
        e = c.el[eid]
        a = c.est['asignacion'].get(eid) or {}
        basico, total = k.get('componentes_basico') or {}, k.get('componentes') or {}
        cc_mn, cc_me, m_cc = _alicuota(c, eid, 'centro_control') if (k.get('alicuotas') or {}).get('centro_control') \
            else (0.0, 0.0, '')
        tl_mn, tl_me, m_tl = _alicuota(c, eid, 'telecom') if (k.get('alicuotas') or {}).get('telecom') \
            else (0.0, 0.0, '')
        kv = e.get('kv')
        if e.get('tipo') in ('trafo2', 'trafo3'):
            kv = '/'.join(f'{float(e[x]):g}' for x in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(x) not in (None, ''))
        r = {'A': e.get('anio'), 'B': e.get('titular'), 'C': eid, 'D': e.get('nombre') or eid,
             'E': e.get('instalacion') or e.get('set') or e.get('nombre'), 'F': _TIPO_F305.get(str(e.get('tipo'))),
             'G': k.get('modulo'), 'H': kv, 'I': e.get('nivel'), 'J': e.get('parte'), 'K': e.get('region'),
             'L': _r(k.get('cantidad')) if e.get('tipo') == 'linea' else None,
             'Q': _r(cc_mn), 'R': _r(cc_me), 'S': _r(tl_mn), 'T': _r(tl_me), 'Y': _r(k['costo_total']),
             'Z': e.get('codigo_coym'), 'AA': _r(c.coym(eid)), 'AB': _r((c.est['cma'].get(eid) or {}).get('cma')),
             'AC': c.est.get('area'), 'AD': a.get('demanda_pct'), 'AE': a.get('generacion_pct'),
             '_motivos': {'K': 'la región (Costa, Sierra o Selva) no se declaró en el elemento',
                          'L': 'solo las líneas llevan longitud', 'Q': m_cc, 'R': m_cc, 'S': m_tl, 'T': m_tl,
                          'Z': 'el elemento no trae su código de COyM',
                          'AA': (c.est['coym'].get(eid) or {}).get('causa') or 'sin COyM',
                          'AB': (c.est['cma'].get(eid) or {}).get('causa') or 'sin CMA',
                          'AD': a.get('causa') or '', 'AE': a.get('causa') or ''}}
        for letras, fuente in (('MNOP', basico), ('UVWX', total)):
            for x, comp in zip(letras, _COMP):
                r[x] = _r(fuente.get(comp))
                r['_motivos'][x] = 'el Costo Estándar no trae sus componentes MN/ME/Al/Cu (16.2)'
        r['_origen'] = _origen_f305(e, eid, k)
        filas.append(r)
    return [_hoja({**_area(c), 'fecha': c.est.get('fecha')}, {'elementos': filas})]


def _origen_f305(e: Mapping[str, Any], eid: str, k: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Las celdas del F-305 que repiten las de otro formato de Inversión (30.2): de una línea, su costo total y su
    valorización por componente salen del F-301; las alícuotas de centro de control y de telecomunicaciones, del F-303
    y del F-304."""
    clave = {'elemento': eid}
    origen: dict[str, dict[str, Any]] = {}
    if e.get('tipo') == 'linea':
        origen['Y'] = {'formato': 'F-301', 'clave': clave, 'campo': 'T'}
        # SER → Inversión (107:RF-130): la longitud de una línea nueva es la de sus parámetros en el F-206; una
        # existente no está entre las altas y no se vincula.
        origen['L'] = {'formato': 'F-206', 'fila_con': {'codigo': eid}, 'campo': 'longitud_km', 'opcional': True}
        origen.update({x: {'formato': 'F-301', 'clave': clave, 'campo': y} for x, y in zip('MNOP', 'OPQR')})
    for que, formato, letras in (('centro_control', 'F-303', 'QR'), ('telecom', 'F-304', 'ST')):
        if (k.get('alicuotas') or {}).get(que):
            origen.update({x: {'formato': formato, 'clave': clave, 'campo': y} for x, y in zip(letras, 'HI')})
    return origen


def _meses_del_periodo(anios: Sequence[int]) -> list[tuple[int, int, int]]:
    """(año del periodo 1..4, año calendario, mes) de mayo del año 1 a abril del siguiente al último (23.1, F-503)."""
    salida = []
    for k, a in enumerate(anios, start=1):
        for j in range(12):
            mes = (4 + j) % 12 + 1
            salida.append((k, a + (4 + j) // 12, mes))
    return salida


def _resumen_del_plan(c: _Ctx, campo: str) -> list[dict[str, Any]]:
    """107:RF-351: el F-306 y el F-401 del estudio del plan, por titular y el total del SER: lo que entra cada año del plan,
    por parte, y su acumulado, como los presenta un plan aprobado. El estudio de tarifas los lleva mes a mes de su vigencia."""
    renglones: list[dict[str, Any]] = []
    sin_dato = {i: (c.est['coym'].get(i) or {}).get('causa') or 'sin COyM' for i in c.est['costos']
                if campo == 'coym' and c.coym(i) is None}
    valor = (lambda i: c.est['costos'][i]['costo_total']) if campo == 'inversion' else (lambda i: c.coym(i) or 0.0)
    for t in [*c.titulares, None]:
        cab = c.texto(6 if t is not None else 51, _letras('A:K'))
        cab['A'] = f'Titular {t}' if t is not None else cab.get('A')
        renglones += [cab, c.texto(7, _letras('A:K'))]
        acumulado = {p: 0.0 for p in T.PARTES}
        for anio in c.est['anios_plan']:
            fila: dict[str, Any] = {'A': anio, '_clave': {'titular': t if t is not None else 'AREA', 'anio': anio}}
            for x, y, p in zip('BCDE', 'GHIJ', T.PARTES):
                v = sum(valor(i) for i in c.est['costos'] if c.el[i].get('parte') == p and int(c.el[i]['anio']) == anio
                        and (t is None or str(c.el[i].get('titular')) == t))
                acumulado[p] += v
                fila[x], fila[y] = _r(v), _r(acumulado[p])
            fila['F'], fila['K'] = _r(sum(fila[x] for x in 'BCDE')), _r(sum(fila[x] for x in 'GHIJ'))
            fila['_calculo_fila'] = ('inversión de lo que entra en el año' if campo == 'inversion'
                                     else 'COyM anual de lo que entra en el año')
            renglones.append(fila)
        renglones.append({})
    huecos = [{'bloque': 'titulares', 'causa': f'{i}: {c.el[i].get("_causa_parte") or "sin parte del sistema"}; no suma en el resumen'}
              for i in c.est['costos'] if c.el[i].get('parte') is None]
    huecos += [{'bloque': 'titulares', 'causa': f'{i}: {causa}; no suma en el resumen'} for i, causa in sin_dato.items()]
    return [_hoja(_area(c), {'titulares': renglones}, huecos=huecos)]


def _f306_f401(campo: str) -> Callable[[_Ctx], list[dict[str, Any]]]:
    """Por titular y el total del SER, mes a mes en los 4 años de vigencia: la inversión que entra cada mes (F-306) o
    el COyM del mes de lo que está en servicio (F-401, el anual entre 12), por parte, y su acumulado."""
    def construir(c: _Ctx) -> list[dict[str, Any]]:
        if c.est.get('anios_plan'):
            return _resumen_del_plan(c, campo)
        if not c.anios:
            return [_hoja(_area(c), {'titulares': None}, {'titulares': _SIN_ANIOS})]
        meses = _meses_del_periodo(c.anios)
        avisos = []
        entrada: dict[str, int] = {}
        for eid in c.est['costos']:
            e = c.el[eid]
            anio, mes = int(e.get('anio') or 0), e.get('mes')
            if mes is None:
                avisos.append(eid)
                mes = 1
            entrada[eid] = next((j for j, (_k, a, m) in enumerate(meses) if (a, m) >= (anio, int(mes))), len(meses))
        renglones: list[dict[str, Any]] = []
        for t in [*c.titulares, None]:
            cab = c.texto(6 if t is not None else 51, _letras('A:K'))
            cab['A'] = f'Titular {t}' if t is not None else cab.get('A')
            renglones += [cab, c.texto(7, _letras('A:K'))]
            acumulado = {p: 0.0 for p in T.PARTES}
            for j, (k, a_mes, m_mes) in enumerate(meses):
                fila: dict[str, Any] = {'A': k, '_clave': {'titular': t if t is not None else 'AREA', 'anio': a_mes,
                                                          'mes': m_mes}}
                for x, p in zip('BCDE', T.PARTES):
                    ids = [i for i in c.est['costos'] if c.el[i].get('parte') == p
                           and (t is None or str(c.el[i].get('titular')) == t)]
                    if campo == 'inversion':
                        v = sum(c.est['costos'][i]['costo_total'] for i in ids if entrada[i] == j)
                    else:
                        v = sum((c.coym(i) or 0.0) / 12 for i in ids if entrada[i] <= j)
                    acumulado[p] += v
                    fila[x] = _r(v)
                    fila['GHIJ'['BCDE'.index(x)]] = _r(acumulado[p])
                fila['F'] = _r(sum(fila[x] for x in 'BCDE'))
                fila['K'] = _r(sum(fila[x] for x in 'GHIJ'))
                fila['_calculo_fila'] = ('inversión que entra en el mes (el F-305 da el año; sin mes, desde enero)'
                                         if campo == 'inversion' else 'COyM anual de lo que está en servicio, entre 12')
                renglones.append(fila)
            renglones.append({})
        huecos = [{'bloque': 'titulares', 'causa': f'{eid}: sin mes de puesta en servicio; cuenta desde enero de su año'}
                  for eid in avisos]
        return [_hoja(_area(c), {'titulares': renglones}, huecos=huecos)]
    return construir


# --------------------------------------------------------------------------------------------- F-501 a F-510
def _por_sistema_niveles(c: _Ctx, valor: Callable[[list[float]], list[float | None]], nd: int) -> list[dict[str, Any]]:
    datos = c.ent.get('energia_mensual_representativa') or {}
    if not datos:
        return [_hoja(_area(c), {'sistemas': None},
                      {'sistemas': 'la energía mensual del Año Representativo no llega por sistema y nivel '
                                   '(energia_mensual_representativa)'})]
    renglones: list[dict[str, Any]] = []
    total = {n: [0.0] * 12 for n in ('MAT', 'AT', 'MT')}
    for s, d in sorted(datos.items()):
        renglones.append({'A': s})
        for n in ('MAT', 'AT', 'MT'):
            serie = [float(v or 0.0) for v in (d.get(n) or [0.0] * 12)]
            total[n] = [a + b for a, b in zip(total[n], serie)]
            renglones.append({'A': n, **{x: _r(v, nd) for x, v in zip(_letras('B:M'), valor(serie))}})
    renglones.append({'A': 'Total ÁREA'})
    for n in ('MAT', 'AT', 'MT'):
        renglones.append({'A': n, **{x: _r(v, nd) for x, v in zip(_letras('B:M'), valor(total[n]))}})
    return [_hoja(_area(c), {'sistemas': renglones})]


def _fee(serie: list[float]) -> list[float | None]:
    if not any(serie):
        return [None] * 12
    return T.factores_estacionales(serie)[0]


def _f501(c: _Ctx):
    return _por_sistema_niveles(c, lambda s: s, 2)


def _f502(c: _Ctx):
    return _por_sistema_niveles(c, _fee, 2)


_DEMANDAS_503 = (('DMAT A', 'DMAT_A'), ('DMAT B', 'DMAT_B'), ('DAT A', 'DAT_A'), ('DAT B', 'DAT_B'), ('DMT', 'DMT'))


def _f503(c: _Ctx):
    en = c.est.get('energia')
    if not c.anios or not en:
        return [_hoja(_area(c), {'sistemas': None}, {'sistemas': _SIN_ANIOS if not c.anios
                                                     else 'sin la energía del periodo (23.1)'})]
    fee = en['fee']
    por_sistema = c.ent.get('energia_anual_sistemas') or {}
    hojas = []
    for a in c.anios:
        renglones: list[dict[str, Any]] = []

        def bloque(titulo: str, anual: Mapping[str, float] | None, total: str) -> None:
            renglones.append({'A': titulo})
            sumas = [0.0] * 12
            for etiqueta, clave in _DEMANDAS_503:
                v = None if anual is None else float(anual.get(clave) or 0.0)
                meses = [None if v is None else v * f for f in fee]
                if v is not None:
                    sumas = [x + y for x, y in zip(sumas, meses)]
                renglones.append({'A': etiqueta, **{x: _r(m) for x, m in zip(_letras('B:M'), meses)},
                                  'N': _r(v), '_motivo_fila': f'sin la energía de {a}'})
            fila_total = {'A': total, **({x: _r(m) for x, m in zip(_letras('B:M'), sumas)} if anual else {}),
                          'N': _r(sum(sumas)) if anual else None}
            if titulo == 'TOTAL ÁREA':
                # 30.2 (Gráfico 2, Demanda → Tarifas): la energía del Área del año es la del resumen de la proyección
                # (F-119, en GWh).
                fila_total['_origen'] = {'N': {'formato': 'F-119', 'fila_con': {'anio': a}, 'campo': 'total_gwh',
                                               'factor': 1000}}
            renglones.append(fila_total)
        for s, d in sorted(por_sistema.items()):
            bloque(s, d.get(a, d.get(str(a))), 'TOTAL SISTEMA')
        anual = (c.ent.get('energia_anual') or {})
        bloque('TOTAL ÁREA', anual.get(a, anual.get(str(a))), 'TOTAL')
        hojas.append(_hoja({**_area(c), 'anio': a}, {'sistemas': renglones}, clave=str(a)))
    return hojas


def _anio(sist: Mapping[str, Any], a: int) -> Mapping[str, Any] | None:
    return (sist.get('anios') or {}).get(a) or (sist.get('anios') or {}).get(str(a))


def _fijas(c: _Ctx, s: str, a: int, caso: str) -> Mapping[str, float] | None:
    d = ((c.ent.get('sistemas') or {}).get(s) or {}).get('anios') or {}
    x = d.get(a) or d.get(str(a)) or {}
    return x.get(f'perdidas_fijas_{caso}')


_FIJAS = 'el flujo no separa las pérdidas en el hierro de los transformadores (perdidas_fijas_<caso>)'


def _f504(c: _Ctx):
    if not c.anios:
        return [_hoja(_area(c), {'sistemas': None}, {'sistemas': _SIN_ANIOS})]
    sistemas = c.est['fpmd']['sistemas']
    renglones: list[dict[str, Any]] = []
    for s in [*sorted(sistemas), None]:
        renglones.append({'A': s if s is not None else 'TOTAL ÁREA'})
        for p in T.PARTES:
            tipos = ('Total',) if p in ('MAT', 'AT') else ('Fijas', 'Variables', 'Total')
            for j, tipo in enumerate(tipos):
                r: dict[str, Any] = {'B': tipo, '_motivos': {}}
                if j == 0:
                    r['A'] = {'MAT': 'Transmisión MAT', 'MAT/AT': 'Transformación  MAT/AT', 'AT': 'Transmisión AT',
                              'AT/MT': 'Transformación  AT/MT'}[p]
                for k, a in enumerate(c.anios):
                    for letra, caso, clave in ((_letra(3 + 2 * k), 'maxima', 'perdidas_maxima'),
                                               (_letra(4 + 2 * k), 'coincidente', 'perdidas_coincidente')):
                        todos = sorted(sistemas) if s is None else [s]
                        totales = [(_anio(sistemas[x], a) or {}).get(clave) for x in todos]
                        if any(t is None for t in totales):
                            r[letra] = None
                            r['_motivos'][letra] = f'sin el flujo de {a}'
                            continue
                        total = sum(float(t[p]) for t in totales)
                        fijas = [(_fijas(c, x, a, caso) or {}).get(p) for x in todos]
                        fija = None if any(f is None for f in fijas) else sum(float(f) for f in fijas)
                        v = {'Total': total, 'Fijas': fija, 'Variables': None if fija is None else total - fija}[tipo]
                        r[letra] = _r(v, 3)
                        if v is None:
                            r['_motivos'][letra] = _FIJAS
                renglones.append(r)
    return [_hoja(_area(c), {'sistemas': renglones})]


def _f505(c: _Ctx):
    en = c.est.get('energia')
    if not c.anios or not en:
        return [_hoja(_area(c), {'sistemas': None}, {'sistemas': _SIN_ANIOS if not c.anios
                                                     else 'sin la energía del Año Representativo (Feei)'})]
    fee = en['fee']
    orden = [fee[(4 + j) % 12] for j in range(12)]  # May a Abr
    sistemas = c.est['fpmd']['sistemas']
    horas = {a: norma_pit.horas_del_anio(int(a)) for a in c.anios}
    hojas = []
    for a in c.anios:
        renglones: list[dict[str, Any]] = []
        for s in [*sorted(sistemas), None]:
            renglones.append({'A': s if s is not None else 'TOTAL ÁREA'})
            todos = sorted(sistemas) if s is None else [s]
            for p in T.PARTES:
                tipos = ('Total',) if p in ('MAT', 'AT') else ('Fijas', 'Variables', 'Total')
                for j, tipo in enumerate(tipos):
                    r: dict[str, Any] = {'B': tipo}
                    if j == 0:
                        r['A'] = _ETIQUETA_PARTE[p]
                    anios = [_anio(sistemas[x], a) for x in todos]
                    if any(x is None or not x.get('perdidas_energia_mwh') for x in anios):
                        r.update({x: None for x in _letras('C:O')})
                        r['_motivo_fila'] = f'sin el flujo o el factor de carga de {a} (21.2)'
                        renglones.append(r)
                        continue
                    total = sum(float(x['perdidas_energia_mwh'][p]) for x in anios)
                    fijas = [(_fijas(c, x, a, 'maxima') or {}).get(p) for x in todos]
                    fija = None if any(f is None for f in fijas) else sum(float(f) for f in fijas) * horas[a]
                    v = {'Total': total, 'Fijas': fija, 'Variables': None if fija is None else total - fija}[tipo]
                    r.update({x: (None if v is None else _r(v * f)) for x, f in zip(_letras('C:N'), orden)})
                    r['O'] = _r(v)
                    r['_motivo_fila'] = _FIJAS
                    r['_calculo_fila'] = 'pérdidas de energía anuales (21.2) repartidas con los Feei (23.2), de mayo a abril'
                    renglones.append(r)
        hojas.append(_hoja({**_area(c), 'anio': a}, {'sistemas': renglones}, clave=str(a)))
    return hojas


def _anual_por_parte(c: _Ctx, valor: Callable[[Mapping[str, Any], str], float | None],
                     total: Callable[[list[Mapping[str, Any]], str], float | None], etiquetas: Mapping[str, str],
                     nd: int, blanco: bool):
    """F-506 a F-509: por sistema y el total del Área, una fila por parte y una columna por año del periodo."""
    if not c.anios:
        return [_hoja(_area(c), {'sistemas': None}, {'sistemas': _SIN_ANIOS})]
    sistemas = c.est['fpmd']['sistemas']
    renglones: list[dict[str, Any]] = []
    for s in [*sorted(sistemas), None]:
        renglones.append({'A': s if s is not None else 'TOTAL ÁREA'})
        for p in T.PARTES:
            r: dict[str, Any] = {'A': etiquetas[p]}
            for x, a in zip('BCDE', c.anios):
                anios = [_anio(sistemas[y], a) for y in (sorted(sistemas) if s is None else [s])]
                if any(y is None for y in anios):
                    r[x] = None
                    r.setdefault('_motivos', {})[x] = f'sin el flujo de {a}'
                    continue
                r[x] = _r(valor(anios[0], p) if s is not None else total(anios, p), nd)
                if r[x] is None:
                    r.setdefault('_motivos', {})[x] = f'sin el factor de carga de {a} (21.3)'
            renglones.append(r)
        if blanco:  # F-506 y F-508 dejan una fila vacía entre sistemas; F-507 y F-509, no
            renglones.append({})
    return [_hoja(_area(c), {'sistemas': renglones[:-1] if blanco else renglones})]


def _suma(clave):
    def f(xs, p):
        vals = [(x.get(clave) or {}).get(p) for x in xs]
        return None if any(v is None for v in vals) else sum(float(v) for v in vals)
    return f


def _cociente(num, den):
    def f(xs, p):
        n, d = _suma(num)(xs, p), _suma(den)(xs, p)
        return None if n is None or not d else n / d
    return f


_RETIRADA = {'MAT': 'De Transmisión MAT', 'MAT/AT': 'De Transformación MAT/AT', 'AT': 'De Transmisión AT',
             'AT/MT': 'De Transformación AT/MT'}


def _f506(c):
    return _anual_por_parte(c, lambda x, p: x['retiros_coincidente'][p], _suma('retiros_coincidente'), _RETIRADA, 2, True)


def _f507(c):
    return _anual_por_parte(c, lambda x, p: _cociente('perdidas_coincidente', 'retiros_coincidente')([x], p),
                            _cociente('perdidas_coincidente', 'retiros_coincidente'), _ETIQUETA_PARTE, 4, False)


def _f508(c):
    return _anual_por_parte(c, lambda x, p: (x.get('energia_retirada_mwh') or {}).get(p), _suma('energia_retirada_mwh'),
                            _RETIRADA, 2, True)


def _f509(c):
    return _anual_por_parte(c, lambda x, p: _cociente('perdidas_energia_mwh', 'energia_retirada_mwh')([x], p),
                            _cociente('perdidas_energia_mwh', 'energia_retirada_mwh'), _ETIQUETA_PARTE, 4, False)


def _f510(c: _Ctx):
    area = c.est['fpmd']['area']
    titulos = {'MAT': 7, 'MAT/AT': 10, 'AT': 13, 'AT/MT': 16}
    renglones = []
    for p in T.PARTES:
        renglones.append(c.texto(titulos[p], ['A']))
        for clave, etiqueta in (('fpmdp', 'FPMdP'), ('fpmde', 'FPMdE')):
            v = area.get(clave, {}).get(p)
            renglones.append({'B': etiqueta, 'C': _r(v, 4),
                              '_motivo_fila': 'sin flujos o sin demanda de esa parte para ponderar (19.4, 19.7)'})
    return [_hoja(_area(c), {'partes': renglones})]


# --------------------------------------------------------------------------------------------- F-511 a F-515
def _f511_f512(tipo: str) -> Callable[[_Ctx], list[dict[str, Any]]]:
    """IT mensual por elemento (precio y flujo en sus dos barras, e IT) y sus totales por titular y parte."""
    claves = {'potencia': ('precio_potencia1', 'p1_mw', 'precio_potencia2', 'p2_mw', 'it_potencia',
                           'anualizado_potencia'),
              'energia': ('precio_energia1', 'e1_mwh', 'precio_energia2', 'e2_mwh', 'it_energia',
                          'anualizado_energia')}[tipo]

    def construir(c: _Ctx) -> list[dict[str, Any]]:
        meses_de = c.ent.get('it_meses') or {}
        elementos, totales = [], []
        por_titular: dict[tuple[str, str], float] = {}
        for eid, x in sorted(c.est['it'].items()):
            if not x.get('aplica'):
                continue
            e = c.el[eid]
            meses = meses_de.get(eid) or []
            for j, (rubro, clave) in enumerate(zip(('Precio1', 'Flujo1', 'Precio2', 'Flujo2'), claves[:4])):
                r = {'D': rubro, **{y: _r(m.get(clave)) for y, m in zip(_letras('E:P'), meses)}}
                if j == 0:
                    r.update({'A': e.get('nombre') or eid, 'B': e.get('titular'), 'C': _ETIQUETA_PARTE.get(e['parte'])})
                elementos.append(r)
            elementos.append({'D': 'IT (US$)', **{y: _r(v) for y, v in zip(_letras('E:P'), x[claves[4]])},
                              'Q': _r(x[claves[5]])})
            k = (str(e.get('titular')), e['parte'])
            por_titular[k] = por_titular.get(k, 0.0) + float(x[claves[5]])
        for t in [*c.titulares, 'AREA']:
            for j, p in enumerate(T.PARTES):
                v = sum(m for (tt, pp), m in por_titular.items() if pp == p and (t == 'AREA' or tt == t))
                r = {'C': _ETIQUETA_PARTE[p], 'Q': _r(v), '_clave': {'titular': t, 'parte': p}}
                if j == 0:
                    r['B'] = f'Titular {t}'
                totales.append(r)
        totales[0]['A'] = 'TOTALES'
        return [_hoja({**_area(c), 'anio': (c.anios or [None])[0]}, {'elementos': elementos, 'totales': totales},
                      motivos_cabecera={'anio': _SIN_ANIOS})]
    return construir


def _serie(c: _Ctx, ids: Sequence[str], valor: Callable[[str], float | None]) -> list[float | None]:
    """La suma anual de ``valor`` de lo que está en servicio cada año del periodo; ``None`` si alguno no lo tiene."""
    out = []
    for a in c.anios or ():
        vals = [valor(i) for i in ids if c.en_servicio(i, a)]
        out.append(None if any(v is None for v in vals) else sum(float(v) for v in vals))
    return out


def _vp(c: _Ctx, serie: Sequence[float | None]) -> float | None:
    return None if not serie or any(v is None for v in serie) else T.vp_anual(serie, c.tasa)


def _ids(c: _Ctx, t: str | None, p: str) -> list[str]:
    return [i for i in c.est['costos'] if c.el[i].get('parte') == p and (t in (None, 'AREA')
                                                                          or str(c.el[i].get('titular')) == t)]


def _f513(c: _Ctx):
    if not c.anios:
        return [_hoja(_area(c), {'titulares': None}, {'titulares': _SIN_ANIOS})]
    renglones = []
    bloques = (('IT POR POTENCIA', 'anualizado_potencia'), ('IT POR ENERGÍA', 'anualizado_energia'),
               ('TOTALES', None))
    for titulo, clave in bloques:
        primero = True
        for t in [*c.titulares, 'AREA']:
            for j, p in enumerate(T.PARTES):
                ids = [i for i, x in c.est['it'].items() if x.get('aplica') and c.el[i].get('parte') == p
                       and (t == 'AREA' or str(c.el[i].get('titular')) == t)]

                def valor(i):
                    x = c.est['it'][i]
                    return (x['anualizado_potencia'] + x['anualizado_energia']) if clave is None else x[clave]
                serie = _serie(c, ids, valor)
                r = {'C': _ETIQUETA_PARTE[p], 'D': _r(_vp(c, serie)),
                     **{x: _r(v) for x, v in zip('EFGH', serie)},
                     '_calculo_fila': 'IT anualizado del año de los flujos entregados, el mismo cada año (como el peaje)'}
                formato = {'anualizado_potencia': 'F-511', 'anualizado_energia': 'F-512'}.get(clave)
                if formato:
                    # 30.2: con todo en servicio, el IT del año es el total del titular y la parte del F-511/F-512.
                    r['_origen'] = {x: {'formato': formato, 'clave': {'titular': t, 'parte': p}, 'campo': 'Q'}
                                    for x, a in zip('EFGH', c.anios) if all(c.en_servicio(i, a) for i in ids)}
                if j == 0:
                    r['B'] = f'Titular {t}'
                if primero:
                    r['A'] = titulo
                    primero = False
                renglones.append(r)
        renglones.append({})
    return [_hoja(_area(c), {'titulares': renglones[:-1]})]


_TRANSPORTE = {'MAT': 'TRANSPORTE MAT', 'MAT/AT': 'TRANSFORMACION MAT/AT', 'AT': 'TRANSPORTE AT',
               'AT/MT': 'TRANSFORMACION AT/MT'}


def _f514(c: _Ctx):
    if not c.anios:
        return [_hoja(_area(c), {'titulares': None}, {'titulares': _SIN_ANIOS})]
    renglones = []
    for t in [*c.titulares, None]:
        renglones.append({'A': f'TITULAR {t}' if t is not None else 'TOTAL ÁREA'})
        for p in T.PARTES:
            ids = _ids(c, t, p)
            ci = _serie(c, ids, lambda i: c.est['costos'][i]['costo_total'])
            anual = _serie(c, ids, c.anualidad)
            coym = _serie(c, ids, c.coym)
            cma = [None if a is None or o is None else a + o for a, o in zip(anual, coym)]
            it = _serie(c, ids, lambda i: -c.it(i))
            renglones.append({'A': _TRANSPORTE[p]})
            quien = t if t is not None else 'AREA'
            # 30.2 (Gráfico 2): el CI en servicio del año es el acumulado del F-306 a diciembre de ese año, y el COyM
            # del año, doce veces el del mes de diciembre del F-401 (lo que está en servicio).
            origen = {'Costo de inversión CI': ('F-306', 'GHIJ', 1), 'COYM': ('F-401', 'BCDE', 12)}
            for etiqueta, serie in (('Costo de inversión CI', ci), ('Anualidad del CI', anual), ('COYM', coym),
                                    ('Costo Medio Anual CMA', cma), ('- IT total', it)):
                r = {'A': etiqueta, 'B': _r(_vp(c, serie)), **{x: _r(v) for x, v in zip('CDEF', serie)},
                     '_motivo_fila': 'algún elemento en servicio sin el dato (COyM o anualidad)'}
                if etiqueta in origen:
                    formato, letras, factor = origen[etiqueta]
                    campo = letras[T.PARTES.index(p)]
                    r['_origen'] = {x: {'formato': formato, 'clave': {'titular': quien, 'anio': a, 'mes': 12},
                                        'campo': campo, 'factor': factor} for x, a in zip('CDEF', c.anios)}
                renglones.append(r)
        renglones.append({})
    return [_hoja(_area(c), {'titulares': renglones[:-1]})]


def _f515(c: _Ctx):
    peajes = c.est.get('peajes')
    if not c.anios or not peajes:
        return [_hoja({**_area(c), 'tipo_cambio': c.tc}, {'titulares': None},
                      {'titulares': _SIN_ANIOS if not c.anios else 'sin peajes: falta la energía, el año de inicio o el '
                                                                    'tipo de cambio (25.1)'})]
    tc = float(c.tc)
    renglones = []
    for t in [*c.titulares, 'AREA']:
        cab = c.texto(6, _letras('A:I'))
        cab['A'] = f'TITULAR {t}' if t != 'AREA' else 'TOTAL ÁREA'
        renglones += [cab, c.texto(7, _letras('A:I'))]
        acumulado = 0.0
        for p, etiqueta in zip(T.PARTES, ('Transporte MAT', 'Transformación  MAT/AT', 'Transporte AT',
                                          'Transformación  AT/MT')):
            ids = _ids(c, t, p)
            pct = {i: float((c.est['asignacion'].get(i) or {}).get('demanda_pct') or 0.0) / 100 for i in ids}
            miles = lambda serie: None if _vp(c, serie) is None else _vp(c, serie) * tc / 1000  # noqa: E731
            vp_ci = miles(_serie(c, ids, lambda i: None if c.anualidad(i) is None else c.anualidad(i) * pct[i]))
            vp_om = miles(_serie(c, ids, lambda i: None if c.coym(i) is None else c.coym(i) * pct[i]))
            vp_it = miles(_serie(c, ids, lambda i: -c.it(i)))
            pu = (peajes.get(t) or {}).get('pu', {}).get(p) or {}
            acumulado += float(pu.get('pu') or 0.0)
            renglones.append({'A': etiqueta, 'B': _r(vp_ci), 'C': _r(vp_om), 'D': _r(vp_it), 'E': None,
                              'F': _r(pu.get('vp_cma_it')), 'G': _r(None if pu.get('vp_energia') is None
                                                                   else pu['vp_energia'] * 1000),
                              'H': _r(pu.get('pu'), 4), 'I': _r(acumulado, 4),
                              '_motivos': {'E': 'el CMA de los SST existentes asignados a la demanda no llegó por '
                                                'titular y parte'},
                              '_calculo': {'F': 'VP(CMA − IT) de la parte asignada a la demanda, en miles de moneda '
                                                'nacional (25.1)',
                                           'I': 'peaje acumulado en el sentido del flujo (26.1)'}})
        renglones.append({})
    return [_hoja({**_area(c), 'tipo_cambio': c.tc}, {'titulares': renglones[:-1]})]


# --------------------------------------------------------------------------------------------- F-516 a F-523
def _grupos(c: _Ctx) -> dict[str, dict[str, Any]]:
    return dict(c.ent.get('grupos_generacion') or {})


def _f516(c: _Ctx):
    filas, sumas = [], {x: 0.0 for x in 'CDEFGH'}
    completo = {x: True for x in 'CDEFGH'}
    for g, d in sorted(_grupos(c).items()):
        ids = [i for i in d.get('instalaciones') or () if i in c.est['costos']]
        pct = {i: float((c.est['asignacion'].get(i) or {}).get('generacion_pct') or 0.0) / 100 for i in ids}
        ci = sum(c.est['costos'][i]['costo_total'] * pct[i] for i in ids) / 1000
        aci = None if any(c.anualidad(i) is None for i in ids) else sum(c.anualidad(i) * pct[i] for i in ids) / 1000
        om = None if any(c.coym(i) is None for i in ids) else sum(c.coym(i) * pct[i] for i in ids) / 1000
        cm = (c.est['compensaciones'].get(g) or {}).get('cm')
        r = {'A': c.el[ids[0]].get('titular') if ids else None, 'B': g, 'C': _r(ci), 'D': _r(aci), 'E': _r(om),
             'F': _r(None if aci is None or om is None else aci + om), 'G': _r(cm),
             'H': None if cm is None or c.tc in (None, '') else round(cm * float(c.tc)),
             '_motivos': {'H': 'sin el tipo de cambio (24.6)'}}
        for x in sumas:
            if r[x] is None:
                completo[x] = False
            else:
                sumas[x] += r[x]
        filas.append(r)
    filas.append({'A': 'Total', **{x: (_r(v) if completo[x] and filas else None) for x, v in sumas.items()}})
    return [_hoja({**_area(c), 'tipo_cambio': c.tc}, {'instalaciones': filas})]


def _f517(c: _Ctx):
    filas, total, completo = [], 0.0, True
    for g, d in sorted(_grupos(c).items()):
        comp = c.est['compensaciones'].get(g) or {}
        ids = list(d.get('instalaciones') or ())
        for gen, monto in sorted((comp.get('asignacion') or {}).items()):
            v = None if c.tc in (None, '') else round(float(monto) * float(c.tc))
            filas.append({'A': c.el[ids[0]].get('titular') if ids and ids[0] in c.el else None, 'B': g, 'C': gen,
                          'D': (d.get('porcentajes') or {}).get(gen), 'E': v,
                          '_motivos': {'E': 'sin el tipo de cambio (24.6)'}})
            if v is None:
                completo = False
            else:
                total += v
    filas.append({'A': 'Total', 'E': total if completo and filas else None})
    return [_hoja(_area(c), {'instalaciones': filas})]


def _componente(c: _Ctx, ids: Sequence[str], comp: str, con_coym: bool) -> list[float | None]:
    """La serie anual (miles de US$) de la componente ``comp`` de la anualidad del CI (por la desagregación del 16.2)
    y, en la nacional, del COyM (17.4)."""
    def valor(i):
        f = c.fraccion(i)
        a = c.anualidad(i)
        if f is None or a is None:
            return None
        v = a * f[comp]
        if con_coym:
            o = c.coym(i)
            if o is None:
                return None
            v += o
        return v / 1000
    return _serie(c, ids, valor)


def _sstd(c: _Ctx, p: str, comp: str) -> float | None:
    v = ((c.ent.get('cma_sstd_componentes') or {}).get(p) or {}).get(comp)
    return None if v is None else float(v) / 1000


_MOTIVO_SSTD = 'el CMA del SSTD por parte y componente no llegó (cma_sstd_componentes)'


def _f518_f521(comp: str) -> Callable[[_Ctx], list[dict[str, Any]]]:
    def construir(c: _Ctx) -> list[dict[str, Any]]:
        if not c.anios:
            return [_hoja(_area(c), {'sstd': None, 'otros': None}, {'sstd': _SIN_ANIOS, 'otros': _SIN_ANIOS})]
        sstd, otros = [], []
        for p, etiqueta in zip(T.PARTES, ('TRANSPORTE MAT', 'TRANSFORMACIÓN MAT/AT', 'TRANSPORTE AT',
                                          'TRANSFORMACIÓN AT/MT')):
            v = _sstd(c, p, comp)
            serie = [v] * len(c.anios)
            sstd.append({'A': etiqueta, 'B': _r(_vp(c, serie)), **{x: _r(y) for x, y in zip('CDEF', serie)},
                         '_motivo_fila': _MOTIVO_SSTD})
            ids = [i for i in _ids(c, None, p) if c.el[i].get('tipo_sistema') != 'SSTD']
            anual = _componente(c, ids, comp, False)
            if comp == 'MN':
                om = _serie(c, ids, lambda i: None if c.coym(i) is None else c.coym(i) / 1000)
                total = [None if a is None or o is None else a + o for a, o in zip(anual, om)]
                otros.append({'A': etiqueta})
                for et, serie_x in (('Anualidad del CI', anual), ('COYM', om), ('Total', total)):
                    # El VP solo en la fila del total: B de la anualidad y del COyM está sombreada en la plantilla.
                    vp = {'B': _r(_vp(c, serie_x))} if et == 'Total' else {}
                    otros.append({'A': et, **vp, **{x: _r(y) for x, y in zip('CDEF', serie_x)},
                                  '_motivo_fila': 'algún elemento sin sus componentes (16.2) o sin COyM'})
            else:
                otros.append({'A': etiqueta, 'B': _r(_vp(c, anual)), **{x: _r(y) for x, y in zip('CDEF', anual)},
                              '_motivo_fila': 'algún elemento sin sus componentes (16.2)'})
        return [_hoja(_area(c), {'sstd': sstd, 'otros': otros})]
    return construir


def _vp_componentes(c: _Ctx, ids: Sequence[str] | None, p: str | None, sstd: bool,
                    peso: Callable[[str], float] | None = None) -> dict[str, float | None]:
    """VP (miles de S/.) de cada componente: la anualidad desagregada y el COyM como nacional; o el CMA del SSTD."""
    out: dict[str, float | None] = {}
    tc = None if c.tc in (None, '') else float(c.tc)
    for comp in _COMP:
        if sstd:
            v = _sstd(c, p, comp)
            serie = [v] * len(c.anios or ())
        else:
            def valor(i, comp=comp):
                f, a = c.fraccion(i), c.anualidad(i)
                if f is None or a is None:
                    return None
                x = a * f[comp] + ((c.coym(i) or 0.0) if comp == 'MN' else 0.0)
                return x * (peso(i) if peso else 1.0) / 1000
            serie = _serie(c, ids or [], valor)
        vp = _vp(c, serie)
        out[comp] = None if vp is None or tc is None else vp * tc
    return out


def _filas_vp_coef(etiquetas: Sequence[str], vps: Sequence[dict[str, float | None]],
                   motivo: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    vp_filas, coef_filas = [], []
    total = {comp: 0.0 for comp in _COMP}
    completo = True
    for et, vp in zip(etiquetas, vps):
        r = {'A': et, '_motivo_fila': motivo}
        for x, comp in zip('BCDE', _COMP_F522):
            r[x] = _r(vp[comp])
        if any(v is None for v in vp.values()):
            completo = False
            r['F'] = None
            coef_filas.append({'A': et, 'B': None, 'C': None, 'D': None, 'E': None, 'F': 1, '_motivo_fila': motivo})
        else:
            s = sum(vp.values())
            for comp in _COMP:
                total[comp] += vp[comp]
            r['F'] = _r(s)
            coef_filas.append({'A': et, **{x: (_r(vp[comp] / s, 4) if s else None)
                                            for x, comp in zip('BCDE', _COMP_F522)}, 'F': 1})
        vp_filas.append(r)
    s = sum(total.values())
    vp_filas.append({'A': 'TOTAL', **{x: (_r(total[comp]) if completo else None) for x, comp in zip('BCDE', _COMP_F522)},
                     'F': _r(s) if completo else None, '_motivo_fila': motivo})
    coef_filas.append({'A': 'TOTAL', **{x: (_r(total[comp] / s, 4) if completo and s else None)
                                         for x, comp in zip('BCDE', _COMP_F522)}, 'F': 1, '_motivo_fila': motivo})
    return vp_filas, coef_filas


_PARTES_F522 = ('Transporte MAT', 'Transformación MAT/AT', 'Transporte AT', 'Transformación AT/MT')
_MOTIVO_VP = 'sin el tipo de cambio (24.6), sin años del periodo o con algún elemento sin sus componentes (16.2)'


def _f522(c: _Ctx):
    if not c.anios:
        return [_hoja(_area(c), None, {z: _SIN_ANIOS for z in ('sstd_vp', 'sstd_coef', 'otros_vp', 'otros_coef')})]
    sstd = [_vp_componentes(c, None, p, True) for p in T.PARTES]
    otros = [_vp_componentes(c, [i for i in _ids(c, None, p) if c.el[i].get('tipo_sistema') != 'SSTD'], p, False)
             for p in T.PARTES]
    s_vp, s_coef = _filas_vp_coef(_PARTES_F522, sstd, _MOTIVO_SSTD)
    o_vp, o_coef = _filas_vp_coef(_PARTES_F522, otros, _MOTIVO_VP)
    return [_hoja(_area(c), {'sstd_vp': s_vp, 'sstd_coef': s_coef, 'otros_vp': o_vp, 'otros_coef': o_coef})]


def _f523(c: _Ctx):
    if not c.anios:
        return [_hoja(_area(c), None, {z: _SIN_ANIOS for z in ('vp', 'coef')})]
    etiquetas, vps = [], []
    for g, d in sorted(_grupos(c).items()):
        ids = [i for i in d.get('instalaciones') or () if i in c.est['costos']]
        pct = {i: float((c.est['asignacion'].get(i) or {}).get('generacion_pct') or 0.0) / 100 for i in ids}
        etiquetas.append(g)
        vps.append(_vp_componentes(c, ids, None, False, peso=lambda i, pct=pct: pct[i]))
    vp, coef = _filas_vp_coef(etiquetas, vps, _MOTIVO_VP)
    return [_hoja(_area(c), {'vp': vp, 'coef': coef})]


#: Formato → constructor de sus hojas desde el estudio.
CONSTRUCTORES: dict[str, Callable[[_Ctx], list[dict[str, Any]]]] = {
    'F-301': _f301, 'F-302': _f302, 'F-303': _f303_f304('centro_control'), 'F-304': _f303_f304('telecom'),
    'F-305': _f305, 'F-306': _f306_f401('inversion'), 'F-401': _f306_f401('coym'),
    'F-501': _f501, 'F-502': _f502, 'F-503': _f503, 'F-504': _f504, 'F-505': _f505, 'F-506': _f506,
    'F-507': _f507, 'F-508': _f508, 'F-509': _f509, 'F-510': _f510,
    'F-511': _f511_f512('potencia'), 'F-512': _f511_f512('energia'), 'F-513': _f513, 'F-514': _f514,
    'F-515': _f515, 'F-516': _f516, 'F-517': _f517,
    'F-518': _f518_f521('MN'), 'F-519': _f518_f521('ME'), 'F-520': _f518_f521('Al'), 'F-521': _f518_f521('Cu'),
    'F-522': _f522, 'F-523': _f523}


def mapeador(codigo: str) -> Callable[[RegistroNormativo, Mapping[str, Any], str | None], dict[str, Any]]:
    """El mapeador de ``codigo`` para ``llenado.MAPEADORES``: su entrada es la fuente ``tarifas``."""
    def llenar(registro: RegistroNormativo, entrada: Mapping[str, Any], fecha: str | None = None) -> dict[str, Any]:
        pl, _rv = _plantilla(registro, codigo, fecha)
        ctx = _Ctx(entrada['estudio'], entrada.get('entrada') or {}, pl)
        hojas = CONSTRUCTORES[codigo](ctx)
        return celdas_de_rejilla(registro, codigo, {'fuente': entrada['fuente'], 'hojas': hojas},
                                 mapeo=entrada.get('mapeo'), fecha=fecha)
    llenar.__name__ = f'llenar_{codigo.replace("-", "")}'
    return llenar
