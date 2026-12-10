"""Análisis del mercado eléctrico del PIDE, unidad por unidad (072:RF-122 a RF-130).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, art. 5.2, art. 7 y
Formato N° 01. Hasta el 08-12 el conversor proyectaba solo la energía y la demanda que ingresan a media tensión
(``proyeccion_anual``, Tabla N° 1): no ordenaba la información comercial por nivel, no analizaba por sector ni por
mercado, no apartaba a los grandes consumidores, no proyectaba las pérdidas, no sumaba los proyectos de electrificación
de otras entidades y la zonificación por cuadrículas solo la usaba el F-123 del PIT, con el punto de cada SED y sin los
rótulos ni la hoja A3 que pide el art. 7.13. La matriz de cobertura (072:RF-121) lo dejó a la vista.

Lo que la empresa no da no se supone: un nivel comercial, un año, un umbral de gran consumidor o la energía de un
proyecto que falten quedan vacíos con su motivo, nunca en cero. Puro salvo ``leer_registros_comerciales`` y
``mapas_de_densidad``, que leen el libro de la empresa y dibujan los mapas.
"""
from __future__ import annotations

import copy
import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .pide import LADOS_CUADRICULA, RANGOS_DENSIDAD, PideError, cuadriculas, proyectar, tasa_de_crecimiento

#: Art. 7.2: la información comercial de los últimos diez años que terminan en el año base.
ANIOS_HISTORICOS = 10
#: Art. 7.1: horizonte de planificación.
HORIZONTE = 20
#: Art. 7.2: niveles de la información comercial.
NIVELES_COMERCIALES = ('suministro', 'circuito_bt', 'sed', 'alimentador', 'sistema')
#: Art. 7.3: sectores de consumo, tipo de mercado y nivel de tensión.
SECTORES_CONSUMO = ('residencial', 'comercial', 'industrial', 'alumbrado_publico')
MERCADOS = ('libre', 'regulado')
NIVELES_TENSION = ('MT', 'BT')
#: Art. 7.5: quién hace los proyectos de electrificación y dónde.
ENTIDADES = ('empresa', 'DGER', 'gobierno_regional', 'gobierno_municipal', 'otra')
ZONAS = ('concesion', 'ZRT')
#: Art. 7.12: el alumbrado público con factor de carga 0,5 y factor de coincidencia 1,0.
FC_AP = 0.5
COINCIDENCIA_AP = 1.0
HORAS_ANIO = 8760
#: Art. 7.13: años de los mapas, escalas admitidas y hoja A3 (mm, apaisada).
ANIOS_MAPAS = (0, 4, 8, 12, 16, 20)
ESCALAS_MAPA = (25_000, 50_000, 100_000)
A3_MM = (420.0, 297.0)
#: Margen de la hoja y franja del rótulo (título, escala y leyenda), en mm.
MARGEN_MM = 15.0
ROTULO_MM = 25.0

SIN_NIVEL = 'la información comercial no trae este nivel'
SIN_ANIOS = 'años sin registro en la información comercial: quedan vacíos'
SIN_SECTOR = 'la estructura de la empresa no trae el sector de este sistema'
SIN_URBANO = ('el sector no dice si el sistema atiende zonas urbanas: declárelo en la estructura de la empresa '
              '(«urbano»)')
METODO_PERDIDAS = 'tendencia lineal por mínimos cuadrados de los años históricos, acotada a 0–100 % y fc en (0, 1]'
METODO_INGRESOS = 'tasa media anual compuesta de los años históricos del mismo nivel (art. 7.3)'


def _sin_tildes(texto: Any) -> str:
    t = unicodedata.normalize('NFKD', str(texto or ''))
    return ''.join(c for c in t if not unicodedata.combining(c)).lower().strip()


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


# ------------------------------------------------------------------ 072:RF-130 (art. 5.2)
def clasificar_sistema(sistema: Mapping[str, Any]) -> dict[str, Any]:
    """Sector de distribución típico (bajo la LCE) o Sistema Eléctrico Rural (bajo la LGER), desde el sector que trae
    la estructura de la empresa. Si atiende zonas urbanas (art. 7.9) lo dice la estructura (``urbano``) o el nombre del
    sector («Urbano …»); un sector que solo trae su número no se interpreta."""
    sector = str(sistema.get('sector') or '').strip()
    base = {'codigo': sistema.get('codigo'), 'nombre': sistema.get('nombre') or sistema.get('codigo'),
            'sector': sector or None}
    if not sector:
        return base | {'clase': None, 'ley': None, 'urbano': None, 'motivo': SIN_SECTOR}
    texto = _sin_tildes(sector)
    declarado = sistema.get('urbano') if isinstance(sistema.get('urbano'), bool) else None
    if sistema.get('ser') is True or re.fullmatch(r'ser|sistemas? electricos? rural(es)?( .*)?', texto) \
            or texto.startswith('ser '):
        return base | {'clase': 'SER', 'ley': 'LGER', 'urbano': bool(declarado), 'motivo': None}
    urbano = declarado
    if urbano is None and 'urban' in texto:
        urbano = True
    elif urbano is None and 'rural' in texto:
        urbano = False
    return base | {'clase': 'sector_tipico', 'ley': 'LCE', 'urbano': urbano,
                   'motivo': None if urbano is not None else SIN_URBANO}


def clasificar_sistemas(sistemas: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [clasificar_sistema(s) for s in sistemas]


# ------------------------------------------------------------------ 072:RF-122 (art. 7.2)
def informacion_comercial(registros: Iterable[Mapping[str, Any]], *, anio_base: int) -> dict[str, Any]:
    """La información comercial por nivel en los diez años que terminan en el año 00 (art. 7.2).

    Cada registro: ``nivel`` (uno de ``NIVELES_COMERCIALES``), ``codigo``, ``sistema``, ``anio``, ``energia_mwh`` y
    ``demanda_mw``. Un registro repetido del mismo código y año no se suma (sumar dos demandas máximas no da la
    máxima): se queda el primero y se avisa. Cada nivel sin registros y cada código con años sin registro es un hueco.
    """
    anios = list(range(anio_base - ANIOS_HISTORICOS + 1, anio_base + 1))
    por_nivel: dict[str, dict[str, dict[str, Any]]] = {n: {} for n in NIVELES_COMERCIALES}
    avisos: list[str] = []
    fuera = repetidos = desconocidos = 0
    for r in registros:
        nivel = r.get('nivel')
        if nivel not in por_nivel:
            desconocidos += 1
            continue
        anio = r.get('anio')
        if anio not in anios:
            fuera += 1
            continue
        codigo = str(r.get('codigo') or r.get('sistema') or '').strip()
        fila = por_nivel[nivel].setdefault(codigo, {'sistema': r.get('sistema'), 'anios': {}})
        if anio in fila['anios']:
            repetidos += 1
            continue
        fila['anios'][anio] = {'energia_mwh': _num(r.get('energia_mwh')), 'demanda_mw': _num(r.get('demanda_mw'))}
    if fuera:
        avisos.append(f'{fuera} registros fuera de los diez años {anios[0]}–{anios[-1]}: no entran')
    if repetidos:
        avisos.append(f'{repetidos} registros repetidos del mismo código y año: se queda el primero')
    if desconocidos:
        avisos.append(f'{desconocidos} registros sin un nivel de {", ".join(NIVELES_COMERCIALES)}')
    huecos: list[dict[str, Any]] = []
    for nivel, codigos in por_nivel.items():
        if not codigos:
            huecos.append({'nivel': nivel, 'codigo': None, 'anios': anios, 'motivo': SIN_NIVEL})
            continue
        for codigo, fila in sorted(codigos.items()):
            faltan = [a for a in anios if a not in fila['anios']]
            if faltan:
                huecos.append({'nivel': nivel, 'codigo': codigo, 'anios': faltan, 'motivo': SIN_ANIOS})
    return {'anios': anios, 'por_nivel': por_nivel, 'huecos': huecos, 'avisos': avisos}


#: Títulos del libro comercial: cada campo con las raíces que lo reconocen, en orden (la tensión antes que el nivel,
#: porque «nivel de tensión» no es el nivel comercial).
_TITULOS = (('tension', ('tension', 'voltaje')), ('nivel', ('nivel',)), ('sistema', ('sistema',)),
            ('anio', ('ano', 'anio', 'periodo')), ('energia', ('energia',)), ('demanda', ('demanda', 'potencia')),
            ('sector', ('sector',)), ('mercado', ('mercado',)), ('cliente', ('cliente', 'usuario')),
            ('codigo', ('codigo', 'suministro', 'circuito', 'sed', 'alimentador')))


def _reconocer(titulos: Sequence[Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    usados: set[int] = set()
    norm = [_sin_tildes(t) for t in titulos]
    for campo, raices in _TITULOS:
        for i, t in enumerate(norm):
            if i not in usados and t and any(r in t for r in raices):
                out[campo] = i
                usados.add(i)
                break
    return out


def _factor_unidad(titulo: str, campo: str) -> float:
    """MW.h y MW: la unidad sale del título; sin ella, el libro no se lee (un kW.h leído como MW.h es mil veces más)."""
    t = _sin_tildes(titulo).replace('.', '').replace(' ', '')
    grande, chica = ('mwh', 'kwh') if campo == 'energia' else ('mw', 'kw')
    if chica in t:
        return 1 / 1000
    if grande in t:
        return 1.0
    raise PideError(f'la columna «{titulo}» no dice su unidad ({grande.upper()} o {chica.upper()})')


def leer_registros_comerciales(ruta: Path | str, hoja: str | None = None) -> list[dict[str, Any]]:
    """072:RF-122: los registros comerciales del libro de la empresa, con las columnas reconocidas por su título."""
    from .demanda_medida import abrir_libro, filas_de_hoja

    libro = abrir_libro(ruta)
    nombre = hoja or libro.sheet_names[0]
    filas = filas_de_hoja(libro, nombre)
    for k, fila in enumerate(filas):
        cols = _reconocer(fila)
        if {'nivel', 'anio', 'energia'} <= set(cols) or {'nivel', 'anio', 'demanda'} <= set(cols):
            break
    else:
        raise PideError(f'{Path(ruta).name}: ninguna fila de «{nombre}» tiene nivel, año y energía o demanda')
    factores = {c: _factor_unidad(str(fila[cols[c]]), c) for c in ('energia', 'demanda') if c in cols}
    registros = []
    for f in filas[k + 1:]:
        anio = _num(f[cols['anio']]) if cols['anio'] < len(f) else None
        if anio is None:
            continue

        def celda(campo: str) -> Any:
            i = cols.get(campo)
            return f[i] if i is not None and i < len(f) else None

        energia, demanda = _num(celda('energia')), _num(celda('demanda'))
        registros.append({
            'nivel': _nivel_comercial(celda('nivel')), 'codigo': str(celda('codigo') or '').strip() or None,
            'sistema': str(celda('sistema') or '').strip() or None, 'anio': int(anio),
            'energia_mwh': energia * factores['energia'] if energia is not None and 'energia' in factores else None,
            'demanda_mw': demanda * factores['demanda'] if demanda is not None and 'demanda' in factores else None,
            'sector': _sector(celda('sector')), 'mercado': _mercado(celda('mercado')),
            'tension': _tension(celda('tension')), 'cliente': str(celda('cliente') or '').strip() or None})
    return registros


def _nivel_comercial(v: Any) -> str | None:
    t = _sin_tildes(v).replace(' ', '_')
    if 'circuito' in t:
        return 'circuito_bt'
    for n in NIVELES_COMERCIALES:
        if n in t:
            return n
    return None


def _sector(v: Any) -> str | None:
    t = _sin_tildes(v)
    if not t:
        return None
    if 'alumbrado' in t or t in ('ap', 'a.p.'):
        return 'alumbrado_publico'
    return next((s for s in SECTORES_CONSUMO if s[:5] in t), None)


def _mercado(v: Any) -> str | None:
    t = _sin_tildes(v)
    return next((m for m in MERCADOS if m in t), None)


def _tension(v: Any) -> str | None:
    t = _sin_tildes(v).upper().replace(' ', '')
    if t in ('MT', 'MEDIA', 'MEDIATENSION'):
        return 'MT'
    if t in ('BT', 'BAJA', 'BAJATENSION'):
        return 'BT'
    return None


# ------------------------------------------------------------------ 072:RF-123 (art. 7.3)
def _tasa(serie: Mapping[int, float | None]) -> tuple[float | None, str | None]:
    valores = [serie[a] for a in sorted(serie) if serie[a] is not None]
    try:
        return tasa_de_crecimiento(valores), None
    except PideError as exc:
        return None, str(exc)


def evolucion_por_segmento(registros: Iterable[Mapping[str, Any]], *, anio_base: int,
                           grandes_consumidores: Iterable[str] = (),
                           umbral_gran_consumidor_mw: float | None = None) -> dict[str, Any]:
    """Tendencias y tasas por sistema, sector de consumo, mercado y nivel de tensión, con los grandes consumidores
    uno a uno (art. 7.3).

    Se usan los registros de nivel ``suministro``. Un gran consumidor es el que declara la empresa o el que llega al
    umbral del perfil en algún año; su serie se analiza sola y no entra en su segmento: un cliente libre que duplica su
    consumo un año haría creer que crece todo el sector industrial (la «distorsión» que nombra el artículo). Sin lista
    ni umbral, nadie se aparta y se dice.
    """
    anios = set(range(anio_base - ANIOS_HISTORICOS + 1, anio_base + 1))
    suministros = [r for r in registros if r.get('nivel') == 'suministro' and r.get('anio') in anios]
    grandes = {str(g) for g in grandes_consumidores}
    if umbral_gran_consumidor_mw is not None:
        grandes |= {str(r.get('codigo')) for r in suministros
                    if (_num(r.get('demanda_mw')) or 0.0) >= float(umbral_gran_consumidor_mw)}
    avisos = [] if grandes_consumidores or umbral_gran_consumidor_mw is not None else [
        'sin lista de grandes consumidores ni umbral en el perfil: ninguno se analiza aparte']
    segmentos: dict[tuple, dict[str, dict[int, float]]] = {}
    individuales: dict[str, dict[str, Any]] = {}
    sin_clase: dict[str, int] = defaultdict(int)
    for r in suministros:
        e, d, anio = _num(r.get('energia_mwh')), _num(r.get('demanda_mw')), r['anio']
        if str(r.get('codigo')) in grandes:
            g = individuales.setdefault(str(r.get('codigo')), {'sistema': r.get('sistema'), 'energia': {},
                                                               'demanda': {}})
            g['energia'][anio], g['demanda'][anio] = e, d
            continue
        faltan = [c for c in ('sistema', 'sector', 'mercado', 'tension') if not r.get(c)]
        if faltan:
            for c in faltan:
                sin_clase[c] += 1
            continue
        clave = (r['sistema'], r['sector'], r['mercado'], r['tension'])
        s = segmentos.setdefault(clave, {'energia': defaultdict(float), 'demanda': defaultdict(float)})
        if e is not None:
            s['energia'][anio] += e
        if d is not None:
            # La suma de demandas máximas de suministros es la no coincidente: así se nombra.
            s['demanda'][anio] += d
    filas = []
    for (sistema, sector, mercado, tension), s in sorted(segmentos.items(), key=lambda x: tuple(map(str, x[0]))):
        te, me = _tasa(s['energia'])
        td, md = _tasa(s['demanda'])
        filas.append({'sistema': sistema, 'sector': sector, 'mercado': mercado, 'tension': tension,
                      'energia_mwh': dict(sorted(s['energia'].items())),
                      'demanda_no_coincidente_mw': dict(sorted(s['demanda'].items())),
                      'tasa_energia': te, 'tasa_demanda': td, 'motivo_sin_tasa': me or md})
    gc = []
    for codigo, g in sorted(individuales.items()):
        te, me = _tasa(g['energia'])
        td, md = _tasa(g['demanda'])
        gc.append({'cliente': codigo, 'sistema': g['sistema'], 'energia_mwh': dict(sorted(g['energia'].items())),
                   'demanda_mw': dict(sorted(g['demanda'].items())), 'tasa_energia': te, 'tasa_demanda': td,
                   'motivo_sin_tasa': me or md})
    huecos = [{'campo': c, 'registros': n, 'motivo': f'suministros sin {c}: no entran en ningún segmento'}
              for c, n in sorted(sin_clase.items())]
    return {'segmentos': filas, 'grandes_consumidores': gc, 'huecos': huecos, 'avisos': avisos}


# ------------------------------------------------------------------ 072:RF-124 (arts. 7.3 y 7.4)
def _tendencia(puntos: Mapping[int, float], anios: Iterable[int], minimo: float, maximo: float) -> dict[int, float] | None:
    if len(puntos) < 2:
        return None
    xs, ys = list(puntos), list(puntos.values())
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    pendiente = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return {a: min(maximo, max(minimo, my + pendiente * (a - mx))) for a in anios}


def perdidas_y_factor_de_carga(balance: Iterable[Mapping[str, Any]], *, anio_base: int,
                               horizonte: int = HORIZONTE) -> dict[str, Any]:
    """Evolución y proyección de las pérdidas y del factor de carga por sistema y nivel de tensión (arts. 7.3, 7.4).

    Cada fila del balance: ``sistema``, ``nivel`` (MT o BT), ``anio``, ``ingreso_mwh``, ``ventas_mwh`` y
    ``demanda_mw`` (la máxima del ingreso). Pérdidas = (ingreso − ventas) / ingreso; fc = ingreso / (8 760 × demanda).
    La proyección sigue la tendencia de los años medidos (``METODO_PERDIDAS``): ni un porcentaje fijo ni el reconocido
    del VAD, que es una meta y no lo que la red pierde.
    """
    historico: dict[tuple[str, str], dict[int, dict[str, float | None]]] = defaultdict(dict)
    for f in balance:
        ingreso, ventas, demanda = _num(f.get('ingreso_mwh')), _num(f.get('ventas_mwh')), _num(f.get('demanda_mw'))
        perdidas = 100 * (ingreso - ventas) / ingreso if ingreso and ventas is not None else None
        fc = ingreso / (HORAS_ANIO * demanda) if ingreso and demanda else None
        historico[(str(f.get('sistema')), str(f.get('nivel') or 'MT'))][int(f['anio'])] = {
            'perdidas_pct': perdidas, 'fc': fc}
    futuros = range(anio_base + 1, anio_base + horizonte + 1)
    out: dict[str, Any] = {'metodo': METODO_PERDIDAS, 'sistemas': {}, 'huecos': []}
    for (sistema, nivel), serie in sorted(historico.items()):
        medidos = {a: v for a, v in serie.items() if a <= anio_base}
        p = _tendencia({a: v['perdidas_pct'] for a, v in medidos.items() if v['perdidas_pct'] is not None},
                       futuros, 0.0, 100.0)
        fc = _tendencia({a: v['fc'] for a, v in medidos.items() if v['fc'] is not None}, futuros, 1e-6, 1.0)
        out['sistemas'].setdefault(sistema, {})[nivel] = {
            'historico': dict(sorted(medidos.items())),
            'proyeccion': {a: {'perdidas_pct': None if p is None else p[a], 'fc': None if fc is None else fc[a]}
                           for a in futuros}}
        for campo, valor in (('perdidas_pct', p), ('fc', fc)):
            if valor is None:
                out['huecos'].append({'sistema': sistema, 'nivel': nivel, 'campo': campo,
                                      'motivo': 'menos de dos años medidos: la proyección queda vacía'})
    return out


# ------------------------------------------------------------------ 072:RF-125 (art. 7.5)
def sumar_proyectos(proyeccion: Mapping[str, Mapping[int, Mapping[str, float]]],
                    proyectos: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Los proyectos de electrificación y los planes de grandes consumidores, sumados desde su año de ingreso.

    ``proyeccion``: por sistema, año calendario → ``mwh`` y ``mw``. Cada proyecto: ``nombre``, ``tipo``
    («electrificacion» o «gran_consumidor»), ``sistema``, ``anio``, ``mw`` y ``mwh`` o ``fc``; los de electrificación,
    además, ``entidad`` (una de ``ENTIDADES``) y ``zona`` (concesión o ZRT). El que no lo diga se rechaza con su motivo:
    sumar una demanda sin su energía, o un proyecto de nadie, no sería la proyección que pide el artículo.
    """
    nueva = copy.deepcopy({s: {int(a): dict(v) for a, v in anios.items()} for s, anios in proyeccion.items()})
    aportes, rechazados = [], []
    for p in proyectos:
        nombre, tipo = p.get('nombre'), p.get('tipo') or 'electrificacion'
        mw, anio, sistema = _num(p.get('mw')), p.get('anio'), p.get('sistema')
        mwh = _num(p.get('mwh'))
        if mwh is None and _num(p.get('fc')) and mw:
            mwh = mw * HORAS_ANIO * float(p['fc'])
        motivo = None
        if tipo not in ('electrificacion', 'gran_consumidor'):
            motivo = f'tipo «{tipo}» desconocido'
        elif tipo == 'electrificacion' and p.get('entidad') not in ENTIDADES:
            motivo = f'sin entidad de {", ".join(ENTIDADES)}'
        elif tipo == 'electrificacion' and p.get('zona') not in ZONAS:
            motivo = 'sin zona (concesión o ZRT)'
        elif sistema not in nueva:
            motivo = f'el sistema {sistema} no está en la proyección'
        elif not isinstance(anio, int) or anio not in nueva[sistema]:
            motivo = 'sin año de ingreso dentro del horizonte'
        elif not mw or mw <= 0:
            motivo = 'sin demanda (MW)'
        elif mwh is None:
            motivo = 'sin energía (MW.h) ni factor de carga'
        if motivo:
            rechazados.append({'nombre': nombre, 'motivo': motivo})
            continue
        for a, v in nueva[sistema].items():
            if a >= anio:
                v['mwh'] = (v.get('mwh') or 0.0) + mwh
                v['mw'] = (v.get('mw') or 0.0) + mw
        aportes.append({'nombre': nombre, 'tipo': tipo, 'entidad': p.get('entidad'), 'zona': p.get('zona'),
                        'sistema': sistema, 'anio': anio, 'mw': mw, 'mwh': mwh})
    return {'proyeccion': nueva, 'aportes': aportes, 'rechazados': rechazados}


# ------------------------------------------------------------------ 072:RF-126 (art. 7.8, Formato N° 01)
def proyectar_por_nivel(historico: Mapping[int, Mapping[str, float | None]], *, anio_base: int,
                        horizonte: int = HORIZONTE) -> dict[int, dict[str, float | None]]:
    """La energía y la demanda de un nivel con su tasa media compuesta (``METODO_INGRESOS``); cada magnitud por su
    lado. Sin dos años medidos, la proyección de esa magnitud queda vacía."""
    out: dict[int, dict[str, float | None]] = {a: {} for a in range(anio_base + 1, anio_base + horizonte + 1)}
    for campo in ('mwh', 'mw'):
        serie = {a: v.get(campo) for a, v in historico.items() if a <= anio_base}
        tasa, _motivo = _tasa(serie)
        base = serie.get(anio_base)
        valores = proyectar(base, tasa, horizonte) if tasa is not None and base else None
        for k, a in enumerate(out, start=1):
            out[a][campo] = valores[k] if valores else None
    return out


COLUMNAS_F01 = ('Año', 'Año del estudio', 'Periodo',
                'MT Energía MW.h', 'MT Tasa energía %', 'MT Demanda máxima MW', 'MT Tasa demanda %', 'MT fc',
                'BT Energía MW.h', 'BT Tasa energía %', 'BT Demanda máxima MW', 'BT Tasa demanda %', 'BT fc')


def formato_01(empresa: str | None, sistema: Mapping[str, Any], *, historico: Mapping[str, Mapping[int, Mapping]],
               proyeccion: Mapping[str, Mapping[int, Mapping]], anio_base: int,
               horizonte: int = HORIZONTE) -> dict[str, Any]:
    """El Formato N° 01 del Anexo de un sistema: cabecera Empresa / Sistema / Sector y, para el ingreso a media y a baja
    tensión, MW.h, tasa, MW, tasa y fc de los diez años históricos y los veinte proyectados (art. 7.8).

    ``historico`` y ``proyeccion``: por nivel (MT, BT), año calendario → ``mwh`` y ``mw``.
    """
    cabecera = [['Empresa', 'Nombre:', empresa],
                ['Sistema Eléctrico', 'Código:', sistema.get('codigo'), 'Nombre:', sistema.get('nombre'),
                 'Sector:', sistema.get('sector')]]
    filas: list[list[Any]] = []
    previo: dict[str, dict[str, float | None]] = {n: {} for n in NIVELES_TENSION}
    vacias: dict[tuple[str, str], int] = defaultdict(int)
    for anio in range(anio_base - ANIOS_HISTORICOS + 1, anio_base + horizonte + 1):
        periodo = 'Histórico' if anio <= anio_base else 'Proyección'
        fila: list[Any] = [anio, f'{anio - anio_base:+03d}' if anio != anio_base else '00', periodo]
        for nivel in NIVELES_TENSION:
            fuente = historico if anio <= anio_base else proyeccion
            v = (fuente.get(nivel) or {}).get(anio) or {}
            mwh, mw = _num(v.get('mwh')), _num(v.get('mw'))
            te = 100 * (mwh / previo[nivel]['mwh'] - 1) if mwh and previo[nivel].get('mwh') else None
            td = 100 * (mw / previo[nivel]['mw'] - 1) if mw and previo[nivel].get('mw') else None
            fc = mwh / (HORAS_ANIO * mw) if mwh and mw else None
            for campo, valor in (('energía', mwh), ('demanda', mw)):
                if valor is None:
                    vacias[(nivel, campo)] += 1
            fila += [mwh, te, mw, td, fc]
            previo[nivel] = {'mwh': mwh, 'mw': mw}
        filas.append(fila)
    huecos = [{'formato': 'F01', 'nivel': n, 'campo': c, 'filas': k,
               'motivo': f'sin {c} de {n} en esos años: ni la información comercial ni la proyección la dan'}
              for (n, c), k in sorted(vacias.items())]
    return {'cabecera': cabecera, 'columnas': list(COLUMNAS_F01), 'filas': filas, 'huecos': huecos,
            'nota': 'La tasa corresponde a la tasa de crecimiento.'}


# ------------------------------------------------------------------ 072:RF-127 (art. 7.12)
def demanda_ap_por_sed(energia_ap_mwh: Mapping[str, float | None]) -> dict[str, Any]:
    """kW de alumbrado público de cada SED = MW.h/año × 1 000 / (8 760 × 0,5) × 1,0 (art. 7.12)."""
    kw, huecos = {}, []
    for sed, mwh in sorted(energia_ap_mwh.items()):
        v = _num(mwh)
        if v is None:
            huecos.append({'sed': sed, 'motivo': 'sin energía de alumbrado público: su demanda de AP queda vacía'})
            continue
        kw[sed] = v * 1000 / (HORAS_ANIO * FC_AP) * COINCIDENCIA_AP
    return {'kw': kw, 'huecos': huecos,
            'criterio': f'factor de carga {FC_AP} y factor de coincidencia {COINCIDENCIA_AP} (art. 7.12)'}


# ------------------------------------------------------------------ 072:RF-128 (arts. 7.9 a 7.11)
def es_utm_wgs84(crs: Any) -> bool:
    """EPSG:326NN (norte) o EPSG:327NN (sur), NN de 01 a 60: UTM sobre el datum WGS84 (art. 7.11)."""
    m = re.fullmatch(r'(?:epsg:)?(32[67])(\d{2})', str(crs or '').strip().lower())
    return bool(m) and 1 <= int(m.group(2)) <= 60


def zonificacion(sistema: Mapping[str, Any], suministros: Iterable[Mapping[str, Any]], *, demanda_max_mw: float,
                 crs: Any, ap_kw_por_sed: Mapping[str, float] | None = None,
                 punto_sed: Mapping[str, tuple[float, float]] | None = None,
                 lados: Sequence[int] = LADOS_CUADRICULA) -> dict[str, Any]:
    """Cuadrículas de un sistema urbano en media y en baja tensión (arts. 7.9 a 7.11).

    ``sistema``: el de ``clasificar_sistema``. ``suministros``: ``este``, ``norte``, ``kw``, ``nivel`` (MT o BT) y
    ``concentrada``. Las cargas concentradas entran con su demanda; el alumbrado de cada SED (RF-127), en su punto y con
    su demanda; la carga difusa se escala para que el total sea la demanda máxima anual del sistema (art. 7.10). La
    media tensión lleva toda la carga que ingresa a MT; la baja, la que ingresa a BT (suministros de BT y AP), como el
    Formato N° 01.
    """
    if sistema.get('urbano') is not True:
        return {'urbano': sistema.get('urbano'), 'niveles': {},
                'motivo': sistema.get('motivo') or 'el sistema no atiende zonas urbanas: el art. 7.9 no lo zonifica'}
    if not es_utm_wgs84(crs):
        raise PideError(f'las coordenadas están en {crs or "un CRS sin declarar"}: la zonificación pide UTM sobre el '
                        'datum WGS84 (EPSG:326NN o 327NN)')
    avisos: list[str] = []
    puntos: list[dict[str, Any]] = []
    sin_punto = 0
    for s in suministros:
        este, norte, kw = _num(s.get('este')), _num(s.get('norte')), _num(s.get('kw'))
        if este is None or norte is None or kw is None:
            sin_punto += 1
            continue
        puntos.append({'este': este, 'norte': norte, 'kw': kw, 'nivel': s.get('nivel') or 'BT',
                       'concentrada': bool(s.get('concentrada'))})
    if sin_punto:
        avisos.append(f'{sin_punto} suministros sin coordenada UTM o sin demanda: no entran en las cuadrículas')
    ap = 0.0
    for sed, kw in sorted((ap_kw_por_sed or {}).items()):
        punto = (punto_sed or {}).get(sed)
        if punto is None:
            avisos.append(f'SED {sed}: su alumbrado público no tiene punto UTM')
            continue
        puntos.append({'este': float(punto[0]), 'norte': float(punto[1]), 'kw': float(kw), 'nivel': 'BT',
                       'concentrada': False, 'ap': True})
        ap += float(kw)
    concentradas = sum(p['kw'] for p in puntos if p['concentrada'])
    difusa = sum(p['kw'] for p in puntos if not p['concentrada'] and not p.get('ap'))
    resto = float(demanda_max_mw) * 1000 - concentradas - ap
    if difusa <= 0 or resto <= 0:
        return {'urbano': True, 'niveles': {}, 'avisos': avisos,
                'motivo': (f'la demanda máxima del sistema ({demanda_max_mw} MW) no cubre las cargas concentradas y el '
                           'alumbrado, o no hay carga difusa con punto: no se puede escalar')}
    factor = resto / difusa
    niveles: dict[str, dict[int, dict]] = {}
    for nivel in NIVELES_TENSION:
        tuplas = [(p['este'], p['norte'], p['kw'] * (1 if p['concentrada'] or p.get('ap') else factor),
                   p['concentrada']) for p in puntos if nivel == 'MT' or p['nivel'] == 'BT']
        niveles[nivel] = {lado: cuadriculas(tuplas, lado) for lado in lados}
    return {'urbano': True, 'crs': str(crs), 'factor_escala': factor, 'niveles': niveles, 'avisos': avisos,
            'motivo': None}


# ------------------------------------------------------------------ 072:RF-129 (arts. 7.11, 7.13 y 7.14)
def rotulos_de_cuadricula(celdas: Mapping[tuple[int, int], Mapping[str, Any]], lado: int) -> list[dict[str, Any]]:
    """La demanda total en la esquina superior izquierda y la de cargas concentradas en la inferior izquierda (art.
    7.11), en MW."""
    out = []
    for (x, y), c in sorted(celdas.items()):
        out.append({'celda': (x, y), 'x': x + 0.05 * lado, 'y': y + 0.95 * lado, 'esquina': 'superior_izquierda',
                    'campo': 'mw', 'texto': f"{c['mw']:.2f}"})
        out.append({'celda': (x, y), 'x': x + 0.05 * lado, 'y': y + 0.05 * lado, 'esquina': 'inferior_izquierda',
                    'campo': 'mw_concentradas', 'texto': f"{c['mw_concentradas']:.2f}"})
    return out


def hojas_a3(celdas: Mapping[tuple[int, int], Any], lado: int) -> tuple[int, list[tuple[float, float, float, float]]]:
    """La primera escala del art. 7.13 en que el sistema cabe en una hoja A3; si no cabe ni a 1:100 000, varias hojas
    A3 a 1:100 000, una por recuadro, en vez de una escala que la norma no admite."""
    if not celdas:
        return ESCALAS_MAPA[0], []
    xs, ys = [k[0] for k in celdas], [k[1] for k in celdas]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs) + lado, max(ys) + lado
    ancho_mm, alto_mm = A3_MM[0] - 2 * MARGEN_MM, A3_MM[1] - 2 * MARGEN_MM - ROTULO_MM
    for escala in ESCALAS_MAPA:
        w, h = ancho_mm * escala / 1000, alto_mm * escala / 1000
        if x1 - x0 <= w and y1 - y0 <= h:
            return escala, [(x0, y0, x0 + w, y0 + h)]
    escala = ESCALAS_MAPA[-1]
    w, h = ancho_mm * escala / 1000, alto_mm * escala / 1000
    hojas = []
    for i in range(math.ceil((x1 - x0) / w)):
        for j in range(math.ceil((y1 - y0) / h)):
            caja = (x0 + i * w, y0 + j * h, x0 + (i + 1) * w, y0 + (j + 1) * h)
            if any(caja[0] <= x < caja[2] and caja[1] <= y < caja[3] for x, y in celdas):
                hojas.append(caja)
    return escala, hojas


def _dibujar_a3(celdas, lado: int, caja, escala: int, titulo: str, pdf: Path) -> None:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch, Rectangle

    from .pide import COLORES

    ancho_mm, alto_mm = A3_MM[0] - 2 * MARGEN_MM, A3_MM[1] - 2 * MARGEN_MM - ROTULO_MM
    fig = plt.figure(figsize=(A3_MM[0] / 25.4, A3_MM[1] / 25.4))
    # Los ejes miden en el papel lo mismo que la caja a su escala: 1 mm de hoja = escala/1000 m de terreno.
    ax = fig.add_axes([MARGEN_MM / A3_MM[0], (MARGEN_MM + ROTULO_MM) / A3_MM[1], ancho_mm / A3_MM[0],
                       alto_mm / A3_MM[1]])
    letra = max(2.0, min(7.0, lado * 1000 / escala / 4 * 2.83))   # pt: un cuarto del lado de la celda en el papel
    dentro = {k: c for k, c in celdas.items() if caja[0] <= k[0] < caja[2] and caja[1] <= k[1] < caja[3]}
    for (x, y), c in dentro.items():
        ax.add_patch(Rectangle((x, y), lado, lado, facecolor=COLORES[c['color']][0], edgecolor='#555555',
                               linewidth=0.3))
    for r in rotulos_de_cuadricula(dentro, lado):
        ax.text(r['x'], r['y'], r['texto'], fontsize=letra,
                va='top' if r['esquina'] == 'superior_izquierda' else 'bottom', ha='left')
    ax.set_xlim(caja[0], caja[2])
    ax.set_ylim(caja[1], caja[3])
    ax.set_aspect('equal', adjustable='box')
    ax.tick_params(labelsize=6)
    fig.text(MARGEN_MM / A3_MM[0], (MARGEN_MM + ROTULO_MM * 0.55) / A3_MM[1],
             f'{titulo} · Escala 1:{escala:,}'.replace(',', ' '), fontsize=10)
    fig.text(MARGEN_MM / A3_MM[0], (MARGEN_MM + ROTULO_MM * 0.2) / A3_MM[1],
             'Esquina superior izquierda: demanda total de la cuadrícula (MW); inferior izquierda: cargas '
             'concentradas (MW). UTM, datum WGS84.', fontsize=7)
    fig.legend(handles=[Patch(facecolor=COLORES[color][0], label=f'{zona} (≥ {minimo} MW/km²)')
                        for zona, minimo, color in RANGOS_DENSIDAD], loc='lower right', fontsize=7)
    fig.savefig(pdf)
    plt.close(fig)


def _dxf_con_rotulos(celdas, lado: int, dxf: Path) -> None:
    import ezdxf

    from .pide import COLORES

    doc = ezdxf.new('R2010')
    for zona, _minimo, color in RANGOS_DENSIDAD:
        doc.layers.add(f'DENSIDAD_{zona.upper().replace(" ", "_")}', color=COLORES[color][1])
    doc.layers.add('ROTULOS')
    msp = doc.modelspace()
    for (x, y), c in celdas.items():
        msp.add_solid([(x, y), (x + lado, y), (x, y + lado), (x + lado, y + lado)],
                      dxfattribs={'layer': f'DENSIDAD_{c["zona"].upper().replace(" ", "_")}'})
    for r in rotulos_de_cuadricula(celdas, lado):
        msp.add_text(r['texto'], dxfattribs={'layer': 'ROTULOS', 'height': lado / 10,
                                             'insert': (r['x'], r['y'] - (lado / 10 if r['esquina'] ==
                                                                          'superior_izquierda' else 0))})
    doc.saveas(dxf)


def mapas_de_densidad(sistema: Mapping[str, Any], zonificaciones: Mapping[int, Mapping[str, Any]],
                      carpeta: Path | str, *, lado: int = 1000) -> dict[str, Any]:
    """Los mapas de los años 00, 04, 08, 12, 16 y 20, en media y baja tensión, en PDF A3 a escala y en DXF (art. 7.13).

    ``zonificaciones``: año del estudio → la de ``zonificacion`` con la demanda máxima de ese año. Un año sin
    zonificación queda como hueco con su motivo, no como mapa vacío.
    """
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    codigo = str(sistema.get('codigo') or 'sistema')
    mapas, huecos = [], []
    for anio in ANIOS_MAPAS:
        z = zonificaciones.get(anio)
        if not z or not z.get('niveles'):
            huecos.append({'anio': anio, 'motivo': (z or {}).get('motivo') or 'sin zonificación de ese año'})
            continue
        for nivel in NIVELES_TENSION:
            celdas = z['niveles'][nivel][lado]
            escala, cajas = hojas_a3(celdas, lado)
            for k, caja in enumerate(cajas, start=1):
                base = carpeta / (f'densidad_{codigo}_{nivel}_anio_{anio:02d}'
                                  + (f'_hoja_{k}' if len(cajas) > 1 else ''))
                titulo = (f'Mapa de densidad de carga · {sistema.get("nombre") or codigo} · {nivel} · año {anio:02d}'
                          + (f' · hoja {k} de {len(cajas)}' if len(cajas) > 1 else ''))
                _dibujar_a3(celdas, lado, caja, escala, titulo, base.with_suffix('.pdf'))
                mapas.append({'anio': anio, 'nivel': nivel, 'escala': escala, 'hoja': k, 'hojas': len(cajas),
                              'pdf': str(base.with_suffix('.pdf'))})
            dxf = carpeta / f'densidad_{codigo}_{nivel}_anio_{anio:02d}.dxf'
            _dxf_con_rotulos(celdas, lado, dxf)
            mapas.append({'anio': anio, 'nivel': nivel, 'escala': escala, 'dxf': str(dxf)})
    return {'mapas': mapas, 'huecos': huecos, 'lado_m': lado}


def requerimientos(proyeccion: Mapping[int, Mapping[str, float | None]],
                   zonificaciones: Mapping[int, Mapping[str, Any]], *, lado: int = 1000,
                   nivel: str = 'MT') -> dict[str, Any]:
    """Cuánto (energía y demanda de cada año), dónde (las cuadrículas que crecen) y cuándo (entre qué años de los
    mapas) se requiere (art. 7.14). ``proyeccion``: año del estudio → ``mwh`` y ``mw``."""
    cuanto = [[a, _num((proyeccion.get(a) or {}).get('mwh')), _num((proyeccion.get(a) or {}).get('mw'))]
              for a in sorted(proyeccion)]
    donde = []
    previas = None
    previo_anio = None
    for anio in ANIOS_MAPAS:
        z = zonificaciones.get(anio)
        if not z or not z.get('niveles'):
            continue
        celdas = z['niveles'][nivel][lado]
        if previas is not None:
            for (x, y), c in sorted(celdas.items()):
                antes = (previas.get((x, y)) or {}).get('mw', 0.0)
                if c['mw'] - antes > 1e-9:
                    donde.append({'desde': previo_anio, 'hasta': anio, 'este': x, 'norte': y,
                                  'incremento_mw': c['mw'] - antes, 'zona': c['zona']})
        previas, previo_anio = celdas, anio
    donde.sort(key=lambda d: (d['hasta'], -d['incremento_mw']))
    return {'cuanto': cuanto, 'donde_y_cuando': donde, 'nivel': nivel, 'lado_m': lado}


# ------------------------------------------------------------------ hojas del Anexo
def escribir_hojas(ruta: Path | str, hojas: Mapping[str, Sequence[Sequence[Any]]]) -> Path:
    """Un libro con una hoja por formato o tabla del Anexo (las de este módulo y las de ``pide_diagnostico``)."""
    from openpyxl import Workbook

    from ..dominio.runtime_paths import staging_publicacion

    ruta = Path(ruta)
    libro = Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        hoja = libro.create_sheet(nombre[:31])
        for fila in filas:
            hoja.append(list(fila))
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with staging_publicacion(ruta) as tmp:
        libro.save(tmp)
        tmp.replace(ruta)
    return ruta


# 002:RF-3 (09-12): los nombres que usan otros módulos, públicos; el privado queda para este.
sector = _sector
