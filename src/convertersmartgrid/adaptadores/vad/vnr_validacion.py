"""La validación del expediente VNR-GIS antes de calcular (Guía del VNR, RCD 232-2017-OS/CD, art. 11.2; 108:RF-97 a
RF-99).

Hasta el 2026-12-08 la validación previa (``vnr_procedimiento.validar_inventario``) miraba el modelo del simulador: un
identificador vacío o repetido y el CRS declarado. La revisión de la matriz de cobertura de la Guía halló que nada
comprobaba lo que la empresa remite: los decimales (art. 9.2), los identificadores de cada tabla del Anexo 4 (9.3), las
fechas (9.5), la zona UTM de las coordenadas (5.3 y 9.6), los códigos de las tablas del Anexo 3, la geometría del
Anexo 1 (num. 2) y la doble inclusión (num. 1.1). Aquí se comprueba todo eso sobre las filas del expediente.

Cada incidencia cita su regla: la del registro normativo si la trae, o la del texto de la Guía en
``config/normativa/rcd_232_2017_articulos.json``. Las distancias y la tolerancia salen de ``config/vnr/guia_tablas.json``
(Anexo 1, num. 2, leídas del texto por ``tools/normativa/generar_vnr_anexo3_ine.py``). La validación no corta el estudio:
dice lo que encuentra, con su total, y lo que no pudo comprobar queda en ``huecos`` con su motivo.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo

#: Cuántas incidencias se dejan con su detalle; el total por regla se dice siempre.
TOPE_DETALLE = 200
#: La biblioteca normativa entera: el texto de la Guía (``rcd_232_2017_articulos.json``) amplía su norma y no se carga
#: sola.
ARTICULOS = Path(__file__).resolve().parents[4] / 'config' / 'normativa'

#: 108:RF-97: concepto del expediente → número de su tabla en el Anexo 4 (el primer campo es el identificador y su
#: ancho, la longitud máxima del art. 9.3).
TABLA_ANEXO4 = {
    'empresa': '1', 'sistema': '3', 'centro_transformacion': '4', 'central_generacion': '5', 'unidad_gestion': '6',
    'unidad_organica': '7', 'salida_mt': '9', 'tramo_mt': '11', 'equipo_mt': '13', 'nodo_enlace': '14',
    'estructura': '15', 'generacion_distribuida': '16', 'sed': '17', 'salida_bt': '20', 'tramo_bt': '21',
    'luminaria': '23', 'control_ap': '24', 'acometida': '25', 'punto_conexion': '27', 'suministro': '28',
    'suministro_nc': '29', 'predio': '30', 'equipo_ine': '32', 'via': '33', 'tramo_via': '34', 'parque': '36',
    'manzana': '38', 'zona_monumental': '40', 'zona_concesion': '42',
}
#: 108:RF-98: concepto de vértices → (clave de su elemento, tabla del Anexo 4, ¿polígono?).
VERTICES = {
    'vertice_mt': ('CodTramoMT', '12', False), 'vertice_bt': ('CodTramoBT', '22', False),
    'vertice_acometida': ('CodAcometida', '26', False), 'vertice_via': ('CodTramoVia', '35', False),
    'vertice_predio': ('CodPredio', '31', True), 'vertice_parque': ('CodParque', '37', True),
    'vertice_manzana': ('CodManzana', '39', True), 'vertice_monumental': ('CodMonumental', '41', True),
    'vertice_zona_concesion': ('CodConcesion', '43', True),
}
#: 108:RF-97: campo → tabla del Anexo 3 con sus códigos válidos.
CAMPOS_ANEXO3 = {
    'CodTipoSalidaMT': '7', 'CodTipoSistemaDistribucion': '8', 'CodTenNomi': '9', 'CodTenNomi1': '9',
    'CodTenNomi2': '9', 'CodTenNomi3': '9', 'CodTenNomiCT1': '9', 'CodTenNomiCT2': '9', 'CodTenNomiCT3': '9',
    'EstadoVnr': '10', 'CodMaterial': '11', 'CodPastoral': '12', 'Denominacion': '13', 'CodTipoVia': '14',
    'CodTipoAlumbrado': '15', 'CodSentido': '16', 'CodTipoParque': '17', 'CodTipoEquipamientoINE': '18',
    'CodTipoGeneracionDistribuida': '19', 'CodTipoInstalacion': '20', 'CodTipoUnidadOrganica': '21',
    'CodEstadoOperacion': '22', 'CodTipoSistema': '23', 'CodTipoCargo': '24', 'CodTipoUnidadGestion': '25',
    'CodTipoEquipoProteccion': '26', 'CodTipoUsoSED': '27', 'CodTipoComunicacion': '28', 'CodRegion': '29',
    'CodTipoModulo': '31',
}
#: Lo que la proyección UTM puede dar en Perú (hemisferio sur): el este va de 166 000 a 834 000 m en el ecuador y el
#: norte de 0 a 10 000 000 m. Un punto fuera no es una coordenada UTM de las zonas 17 a 19 (art. 9.6).
UTM_ESTE = (100_000.0, 900_000.0)
UTM_NORTE = (0.0, 10_000_000.0)
_ALFANUMERICO = re.compile(r'^[A-Za-z0-9]+$')


@lru_cache(maxsize=1)
def _articulos():
    from ...dominio.registro_normativo import cargar_registro
    try:
        return cargar_registro(ARTICULOS)
    except (OSError, ValueError):  # RegistroError es ValueError: sin la copia del texto, la cita es la clave
        return None


def cita(registro: RegistroNormativo | None, clave: str, *otras: str) -> str:
    """La cita de la regla ``clave`` (o de la primera de ``otras`` que exista): del registro, o del texto de la Guía."""
    for c in (clave, *otras):
        for reg in (registro, _articulos()):
            if reg is None:
                continue
            try:
                v = reg.regla(c)
                return f'{v.norma.acto}, {v.regla.articulo_o_anexo}'
            except ValueError:  # RegistroError (y ReglaAmbigua): la regla no está aquí; se prueba con la siguiente fuente
                continue
    return clave


def _s(fila: Mapping, campo: str) -> str:
    v = fila.get(campo)
    return '' if v is None else str(v).strip()


def _f(fila: Mapping, campo: str) -> float | None:
    v = fila.get(campo)
    if v is None or v == '':
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _punto(fila: Mapping) -> tuple[float, float] | None:
    x, y = _f(fila, 'UTMEste'), _f(fila, 'UTMNorte')
    return None if x is None or y is None else (x, y)


def _dist_a_linea(p, linea) -> float:
    if not linea:
        return math.inf
    if len(linea) == 1:
        return math.dist(p, linea[0])
    mejor = math.inf
    for (ax, ay), (bx, by) in zip(linea, linea[1:]):
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        u = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / l2))
        mejor = min(mejor, math.hypot(p[0] - ax - u * dx, p[1] - ay - u * dy))
    return mejor


class _Resultado:
    def __init__(self):
        self.detalle: list[dict[str, str]] = []
        self.por_regla: Counter = Counter()
        self.huecos: list[str] = []
        self.avisos: list[str] = []

    def incidencia(self, regla: str, cita_: str, elemento: str, motivo: str, n: int = 1):
        self.por_regla[regla] += n
        if len(self.detalle) < TOPE_DETALLE:
            self.detalle.append({'regla': regla, 'cita': cita_, 'elemento': elemento, 'motivo': motivo})

    def como_dict(self, **extra) -> dict[str, Any]:
        return {'incidencias': sum(self.por_regla.values()), 'por_regla': dict(self.por_regla),
                'detalle': self.detalle, 'huecos': self.huecos, 'avisos': self.avisos, **extra}


def _geometrias(filas: Mapping[str, list[dict]]) -> dict[str, dict[str, list[tuple[float, float, float]]]]:
    """Concepto de vértices → elemento → [(secuencia, x, y)] en el orden de su secuencia."""
    salida: dict[str, dict[str, list]] = {}
    for concepto, (clave, _, _) in VERTICES.items():
        por: dict[str, list] = defaultdict(list)
        for v in filas.get(concepto, ()):
            p = _punto(v)
            if p is not None:
                por[_s(v, clave)].append((_f(v, 'SecVertice'), *p))
        salida[concepto] = {k: sorted(p, key=lambda t: (t[0] is None, t[0] or 0.0)) for k, p in por.items()}
    return salida


def validar_identificadores(filas: Mapping[str, list[dict]], tablas: Mapping[str, str], guia: Mapping,
                            res: _Resultado, registro: RegistroNormativo | None = None) -> None:
    """108:RF-97, art. 9.3: el identificador de cada tabla es único, alfanumérico y no más largo que el campo 1 de su
    tabla del Anexo 4."""
    from ..entrada.vnr.connectors.expediente_vnr import CLAVE

    c = cita(registro, 'vnr.informacion.identificadores', 'vnr.guia.9.3')
    vertices = {tablas.get(v) for v in VERTICES}
    for concepto, n_tabla in TABLA_ANEXO4.items():
        if concepto not in filas or concepto not in CLAVE:
            continue
        if tablas.get(concepto) in vertices:  # la tabla elegida es la de sus vértices: el id se repite por vértice
            res.huecos.append(f'{concepto}: su tabla propia no tiene filas; el expediente solo trae sus vértices '
                              f'({tablas.get(concepto)}), y la unicidad no se comprueba')
            continue
        ancho = (guia['anexo4'][n_tabla]['campos'] or [{}])[0].get('ancho')
        cuenta = Counter(_s(r, CLAVE[concepto]) for r in filas[concepto])
        nombre = tablas.get(concepto, concepto)
        for ident, n in sorted(cuenta.items()):
            if not ident:
                res.incidencia('vnr.guia.9.3', c, f'{nombre} sin identificador', f'{n} filas sin identificador', n)
                continue
            if n > 1:
                res.incidencia('vnr.guia.9.3', c, f'{nombre} {ident}', f'identificador repetido {n} veces en su tabla')
            if not _ALFANUMERICO.match(ident):
                res.incidencia('vnr.guia.9.3', c, f'{nombre} {ident}', 'el identificador no es alfanumérico')
            if ancho and len(ident) > int(ancho):
                res.incidencia('vnr.guia.9.3', c, f'{nombre} {ident}',
                               f'{len(ident)} caracteres: la Tabla N° {n_tabla} del Anexo 4 admite {ancho}')


def validar_decimales(filas: Mapping[str, list[dict]], tablas: Mapping[str, str], res: _Resultado,
                      registro: RegistroNormativo | None = None) -> None:
    """108:RF-97, art. 9.2: ningún campo numérico con más de dos decimales; una incidencia por tabla y campo."""
    c = cita(registro, 'vnr.guia.9.2')
    for concepto, lista in filas.items():
        malos: Counter = Counter()
        ejemplo: dict[str, Any] = {}
        for r in lista:
            for campo, v in r.items():
                if isinstance(v, float) and not math.isclose(v, round(v, 2), rel_tol=0.0, abs_tol=1e-9):
                    malos[campo] += 1
                    ejemplo.setdefault(campo, v)
        for campo, n in sorted(malos.items()):
            res.incidencia('vnr.guia.9.2', c, f'{tablas.get(concepto, concepto)}.{campo}',
                           f'{n} valores con más de dos decimales (p. ej. {ejemplo[campo]!r})', n)


def validar_utm(filas: Mapping[str, list[dict]], tablas: Mapping[str, str], res: _Resultado,
                registro: RegistroNormativo | None = None) -> None:
    """108:RF-97, arts. 5.3 y 9.6: un solo datum y una sola zona de las registradas, y cada coordenada dentro de lo que
    da la proyección UTM."""
    c96 = cita(registro, 'vnr.informacion.utm_zonas', 'vnr.guia.9.6')
    c53 = cita(registro, 'vnr.guia.5.3')
    zonas: list[int] = []
    for reg in (registro, _articulos()):
        if reg is None:
            continue
        try:
            zonas = [int(z) for z in reg.regla('vnr.informacion.utm_zonas').regla.valor]
            break
        except (ValueError, TypeError):  # sin la regla o con un valor que no son zonas: se prueba con la siguiente fuente
            continue
    empresas = filas.get('empresa', [])
    if not empresas:
        res.huecos.append('el expediente no trae la tabla de la empresa (Tabla N° 1 del Anexo 4): el datum y la zona '
                          'UTM declarados no se comprueban')
    datums = {_s(e, 'Datum').upper() for e in empresas if _s(e, 'Datum')}
    zonas_dec = {_s(e, 'ZonaUTM') for e in empresas if _s(e, 'ZonaUTM')}
    if len(datums) > 1 or len(zonas_dec) > 1:
        res.incidencia('vnr.guia.5.3', c53, 'empresa', f'más de un datum o zona: {sorted(datums)} {sorted(zonas_dec)}')
    for z in zonas_dec:
        try:
            ok = int(re.sub(r'\D', '', z)) in zonas if zonas else True
        except ValueError:
            ok = False
        if not ok:
            res.incidencia('vnr.guia.9.6', c96, 'empresa', f'zona UTM {z} fuera de {zonas}')
    if not zonas:
        res.huecos.append('el registro no trae las zonas UTM (vnr.informacion.utm_zonas)')
    for concepto, lista in filas.items():
        fuera = 0
        for r in lista:
            p = _punto(r)
            if p is not None and not (UTM_ESTE[0] <= p[0] <= UTM_ESTE[1] and UTM_NORTE[0] <= p[1] <= UTM_NORTE[1]):
                fuera += 1
        if fuera:
            res.incidencia('vnr.guia.9.6', c96, tablas.get(concepto, concepto),
                           f'{fuera} puntos fuera del rango de una coordenada UTM', fuera)


def validar_fechas(filas: Mapping[str, list[dict]], tablas: Mapping[str, str], res: _Resultado,
                   registro: RegistroNormativo | None = None) -> None:
    """108:RF-97, art. 9.5: la fecha de puesta en servicio en todos los elementos con estado, y la de retiro solo en
    los eliminados (X)."""
    c = cita(registro, 'vnr.informacion.altas_bajas', 'vnr.guia.9.5')
    for concepto, lista in filas.items():
        if not lista or 'EstadoVnr' not in lista[0]:
            continue
        nombre = tablas.get(concepto, concepto)
        if 'FecPuestaServicio' not in lista[0]:
            res.huecos.append(f'{nombre}: la tabla no trae FecPuestaServicio; las fechas del art. 9.5 no se comprueban')
            continue
        sin_ps = sum(1 for r in lista if not _s(r, 'FecPuestaServicio'))
        if sin_ps:
            res.incidencia('vnr.guia.9.5', c, nombre, f'{sin_ps} elementos sin fecha de puesta en servicio', sin_ps)
        if 'FecRetiro' in lista[0]:
            sin_ret = sum(1 for r in lista if _s(r, 'EstadoVnr').upper() == 'X' and not _s(r, 'FecRetiro'))
            con_ret = sum(1 for r in lista if _s(r, 'EstadoVnr').upper() != 'X' and _s(r, 'FecRetiro'))
            if sin_ret:
                res.incidencia('vnr.guia.9.5', c, nombre, f'{sin_ret} eliminados (X) sin fecha de retiro', sin_ret)
            if con_ret:
                res.incidencia('vnr.guia.9.5', c, nombre, f'{con_ret} no eliminados con fecha de retiro', con_ret)


def validar_codigos(filas: Mapping[str, list[dict]], tablas: Mapping[str, str], guia: Mapping, res: _Resultado,
                    registro: RegistroNormativo | None = None) -> None:
    """108:RF-97, Anexo 3 (Tablas N° 7 a 31): cada código de tipo, tensión, estado o región es uno de su tabla."""
    c = cita(registro, 'vnr.guia.anexo.3')
    t3 = guia['anexo3']['tablas']
    for concepto, lista in filas.items():
        malos: dict[str, Counter] = defaultdict(Counter)
        for r in lista:
            for campo, n_tabla in CAMPOS_ANEXO3.items():
                v = _s(r, campo).upper()
                if v and n_tabla in t3 and v not in t3[n_tabla]['codigos']:
                    malos[campo][v] += 1
        for campo, cuenta in sorted(malos.items()):
            n_tabla = CAMPOS_ANEXO3[campo]
            res.incidencia('vnr.guia.anexo.3', c, f'{tablas.get(concepto, concepto)}.{campo}',
                           f'{sum(cuenta.values())} valores fuera de la Tabla N° {n_tabla} del Anexo 3 '
                           f'({t3[n_tabla]["titulo"]}): {", ".join(sorted(cuenta))}', sum(cuenta.values()))


def validar_geometria(filas: Mapping[str, list[dict]], tablas: Mapping[str, str], guia: Mapping, res: _Resultado,
                      registro: RegistroNormativo | None = None) -> dict[str, Any]:
    """108:RF-98, Anexo 1 num. 2 y Anexo 4: secuencia de vértices desde cero sin saltos (2.3), polígonos cerrados (2.4:
    se cierran y se dice), y las distancias y coincidencias de 2.7, 2.9, 2.10, 2.12, 2.14, 2.15 y 2.16 con la
    tolerancia de 2.2. Devuelve los polígonos ya cerrados por elemento."""
    p = guia['anexo1_puntos']
    tol = float(p['tolerancia_m']['valor'])
    geo = _geometrias(filas)
    c23, c24 = cita(registro, 'vnr.guia.anexo1.2.3'), cita(registro, 'vnr.guia.anexo1.2.4')
    cerrados: dict[str, dict[str, list]] = {}
    for concepto, por in geo.items():
        clave, n_tabla, poligono = VERTICES[concepto]
        nombre = tablas.get(concepto, concepto)
        for elem, vs in por.items():
            sec = [s for s, _, _ in vs]
            if any(s is None for s in sec) or [int(s) for s in sec] != list(range(len(sec))):
                res.incidencia('vnr.guia.anexo1.2.3', c23, f'{nombre} {elem}',
                               f'secuencia {[None if s is None else int(s) for s in sec][:8]}: la Tabla N° {n_tabla} del '
                               'Anexo 4 la pide desde cero, sin saltos ni repetidos')
            if poligono and len(vs) >= 3:
                pts = [(x, y) for _, x, y in vs]
                if math.dist(pts[0], pts[-1]) > tol:
                    pts.append(pts[0])
                    res.avisos.append(f'{nombre} {elem}: el polígono no se cerraba; se cierra con su primer vértice '
                                      f'({c24})')
                cerrados.setdefault(concepto, {})[elem] = pts
    lineas_mt = {k: [(x, y) for _, x, y in v] for k, v in geo['vertice_mt'].items()}
    lineas_bt = {k: [(x, y) for _, x, y in v] for k, v in geo['vertice_bt'].items()}
    acometidas = {k: [(x, y) for _, x, y in v] for k, v in geo['vertice_acometida'].items()}
    sed_pt = {_s(r, 'CodSed'): _punto(r) for r in filas.get('sed', ())}
    origen = {**{_s(r, 'CodSet'): _punto(r) for r in filas.get('centro_transformacion', ())},
              **{_s(r, 'CodCG'): _punto(r) for r in filas.get('central_generacion', ())}}
    sin_punto: Counter = Counter()

    def distancia(regla: str, concepto: str, clave: str, punto_de, ref, maximo: float, motivo: str, *, linea=False):
        c = cita(registro, regla)
        for r in filas.get(concepto, ()):
            a = punto_de(r)
            b = ref(r)
            if a is None:
                sin_punto[tablas.get(concepto, concepto)] += 1
                continue
            if b is None or (linea and not b):
                continue
            d = _dist_a_linea(a, b) if linea else math.dist(a, b)
            if d > maximo + 1e-9:
                res.incidencia(regla, c, f'{tablas.get(concepto, concepto)} {_s(r, clave)}',
                               f'{motivo}: está a {d:.2f} m (máximo {maximo:g} m)')

    sm = p['salida_mt_m']
    libres = set(sm.get('sin_restriccion', ()))
    distancia('vnr.guia.anexo1.2.7', 'salida_mt', 'CodSalidaMT', _punto,
              lambda r: None if _s(r, 'CodTipoSalidaMT').upper() in libres
              else origen.get(_s(r, 'CodSet')) or origen.get(_s(r, 'CodCG')),
              float(sm['valor']), 'la salida MT lejos de su centro de transformación o central')
    distancia('vnr.guia.anexo1.2.9', 'equipo_mt', 'CodEqp', _punto,
              lambda r: lineas_mt.get(_s(r, 'CodTramoMT')) if _s(r, 'CodTramoMT') else None, tol,
              'el equipo no coincide con un punto de su tramo MT', linea=True)
    distancia('vnr.guia.anexo1.2.10', 'nodo_enlace', 'CodNodoMT', _punto, lambda r: sed_pt.get(_s(r, 'CodSed')),
              float(p['nodo_enlace_m']['valor']), 'el nodo de enlace lejos de su subestación')
    distancia('vnr.guia.anexo1.2.12', 'salida_bt', 'CodSalidaBT', _punto, lambda r: sed_pt.get(_s(r, 'CodSed')),
              float(p['salida_bt_m']['valor']), 'la salida BT lejos de su subestación')
    distancia('vnr.guia.anexo1.2.16', 'luminaria', 'CodLuminaria', _punto,
              lambda r: lineas_bt.get(_s(r, 'CodTramoBT')), float(p['luminaria_m']['valor']),
              'la luminaria lejos de su tramo BT', linea=True)
    distancia('vnr.guia.anexo1.2.14', 'acometida', 'CodAcometida',
              lambda r: (acometidas.get(_s(r, 'CodAcometida')) or [None])[0],
              lambda r: lineas_bt.get(_s(r, 'CodTramoBT')), tol,
              'el vértice inicial de la acometida no está sobre su tramo BT', linea=True)
    distancia('vnr.guia.anexo1.2.15', 'punto_conexion', 'CodPtoConexion', _punto,
              lambda r: (acometidas.get(_s(r, 'CodAcometida')) or [None])[-1], tol,
              'el punto de conexión no coincide con el vértice final de su acometida')
    concesion = [z for z in cerrados.get('vertice_zona_concesion', {}).values() if len(z) >= 4]
    if concesion:  # art. 8.6: el área otorgada en concesión; una SED fuera de ella no es de la distribución concedida
        from ...aplicacion.vad.vnr_adaptacion import en_poligono
        fuera = sorted(cod for cod, p in sed_pt.items()
                       if p is not None and not any(en_poligono(p[0], p[1], z) for z in concesion))
        c86 = cita(registro, 'vnr.guia.8.i06')
        for cod in fuera:
            res.incidencia('vnr.guia.8.i06', c86, f'{tablas.get("sed", "sed")} {cod}', 'fuera de la zona de concesión')
    else:
        res.huecos.append('el expediente no trae la zona de concesión: no se comprueba que las SED caigan dentro')
    for tabla, n in sorted(sin_punto.items()):
        res.huecos.append(f'{tabla}: {n} elementos sin punto UTM; su distancia del Anexo 1 (num. 2) no se comprueba')
    return cerrados


def _celda(p, tol: float) -> tuple[int, int]:
    return round(p[0] / tol), round(p[1] / tol)


def validar_doble_inclusion(filas: Mapping[str, list[dict]], tablas: Mapping[str, str], guia: Mapping,
                            res: _Resultado, registro: RegistroNormativo | None = None) -> dict[str, Any]:
    """108:RF-99, Anexo 1 num. 1.1 a 1.4: nada se cuenta dos veces. Un mismo id en el suministro convencional y en el
    no convencional; dos tramos con la misma polilínea; dos estructuras en el mismo punto (la de MT y la de BT: queda
    en MT, num. 1.3). Asigna cada estructura a MT, SP o AP en ese orden (num. 1.2) y devuelve el reparto."""
    tol = float(guia['anexo1_puntos']['tolerancia_m']['valor'])
    c11, c13 = cita(registro, 'vnr.guia.anexo1.1.1'), cita(registro, 'vnr.guia.anexo1.1.3')
    conv = {_s(r, 'CodSuministro') for r in filas.get('suministro', ())}
    for ident in sorted(conv & {_s(r, 'CodSumNoConvencional') for r in filas.get('suministro_nc', ())}):
        res.incidencia('vnr.guia.anexo1.1.1', c11, f'suministro {ident}',
                       'informado como convencional y como no convencional')
    geo = _geometrias(filas)
    for concepto in ('vertice_mt', 'vertice_bt'):
        vistos: dict[tuple, str] = {}
        for elem, vs in sorted(geo[concepto].items()):
            if len(vs) < 2:
                continue
            celdas = [_celda((x, y), tol) for _, x, y in vs]
            firma = tuple(min(celdas, celdas[::-1]))
            if firma in vistos:
                res.incidencia('vnr.guia.anexo1.1.1', c11, f'{tablas.get(concepto, concepto)} {elem}',
                               f'la misma polilínea que {vistos[firma]}: doble inclusión')
            else:
                vistos[firma] = elem
    tramos_bt = {_s(r, 'CodTramoBT'): r for r in filas.get('tramo_bt', ())}
    reparto: Counter = Counter()
    puntos_mt: dict[tuple, str] = {}
    puntos_bt: dict[tuple, str] = {}
    for r in filas.get('estructura', ()):
        ident, p = _s(r, 'CodEstructura'), _punto(r)
        if _s(r, 'CodTramoMT'):
            nivel = 'MT'
        else:
            t = tramos_bt.get(_s(r, 'CodTramoBT'), {})
            nivel = 'AP' if _s(t, 'CodNormaAP') and not _s(t, 'CodNormaFase') else 'SP'
        reparto[nivel] += 1
        if p is None:
            continue
        celda = _celda(p, tol)
        if nivel == 'MT':
            if celda in puntos_mt:
                res.incidencia('vnr.guia.anexo1.1.1', c11, f'estructura {ident}',
                               f'en el mismo punto que la estructura MT {puntos_mt[celda]}')
            puntos_mt.setdefault(celda, ident)
        else:
            if celda in puntos_bt:
                res.incidencia('vnr.guia.anexo1.1.1', c11, f'estructura {ident}',
                               f'en el mismo punto que la estructura BT {puntos_bt[celda]}')
            puntos_bt.setdefault(celda, ident)
    for celda, ident in sorted(puntos_bt.items(), key=lambda t: t[1]):
        if celda in puntos_mt:
            res.incidencia('vnr.guia.anexo1.1.3', c13, f'estructura {ident}',
                           f'compartida con la estructura MT {puntos_mt[celda]}: se reconoce solo en MT')
            reparto['compartida_con_mt'] += 1
    return dict(reparto)


def validar_expediente(exp, guia: Mapping | None = None, registro: RegistroNormativo | None = None) -> dict[str, Any]:
    """108:RF-97 a RF-99: la validación del expediente (art. 11.2). Devuelve el total de incidencias, su cuenta por
    regla, el detalle (hasta :data:`TOPE_DETALLE`), los avisos, los huecos con su motivo, el reparto de las
    estructuras (MT, SP, AP) y cuántos polígonos hay por elemento (ya cerrados)."""
    from ...aplicacion.vad.vnr_guia import cargar_guia_tablas

    guia = guia if guia is not None else cargar_guia_tablas()
    filas: Mapping[str, list[dict]] = exp.filas
    tablas: Mapping[str, str] = exp.tablas
    res = _Resultado()
    validar_identificadores(filas, tablas, guia, res, registro)
    validar_decimales(filas, tablas, res, registro)
    validar_utm(filas, tablas, res, registro)
    validar_fechas(filas, tablas, res, registro)
    validar_codigos(filas, tablas, guia, res, registro)
    cerrados = validar_geometria(filas, tablas, guia, res, registro)
    reparto = validar_doble_inclusion(filas, tablas, guia, res, registro)
    # Solo cuántos polígonos hay por tabla: las manzanas de una empresa son cientos de miles de vértices y su geometría
    # ya está en el expediente.
    return res.como_dict(estructuras=reparto, poligonos={VERTICES[k][0]: len(d) for k, d in cerrados.items()})
