"""El catálogo único de obras del conversor, ordenado como lo usan la escalera, el oráculo y los MADRL (spec 118,
RF-34 a RF-46).

Usuario (2026-12-15): «debe haber una base de datos de todas las obras que puede la escalera, para el conversor y no
para un sistema»; «intégralo en una sola base de datos: todas las obras que se aplicaron en los cuatro sistemas; se debe
conectar el oráculo para el caso con proyecto»; «cada vez que aparezca una obra nueva debe almacenarse en la base de datos
y eso mismo debe servir para entrenar los MADRL»; «la base de datos debe ser organizada y estructurada para que sirva en el
entrenamiento del MADRL según lo que necesite el entorno»; «por qué no está en la escalera la migración a 22,9 kV, la
transferencia de carga, el traslado de carga, nuevos alimentadores, nuevas troncales, el cambio de sección desde el actual
al superior, un conductor más por fase». Hasta entonces cada corrida juntaba conductores, bancos y costos por su cuenta,
lo elegido quedaba en el índice de cada espacio, el MADRL no veía nada de eso y la lista de obras agrupaba en seis
escalones obras distintas (la terna era «un conductor más por fase»; el enlace, la transferencia y el traslado).

Una base SQLite (``bases_de_datos/catalogo_obras.sqlite`` de la raíz de datos, fuera de git), común a todos los espacios
y sistemas: viene con Python, es un fichero y cada escritura es una transacción; MongoDB pediría un servidor y una
dependencia más en cada instalación. Sus tablas:

* ``tipos_de_obra``: los once tipos de obra que pone el conversor (:data:`TIPOS_DE_OBRA`), con la clase de ``obras_pf``
  que la construye, la acción del entorno de los MADRL (el escalón de ``escalera_optima.ESCALONES``, contrato
  ``escalera-v1``), lo que corrige, su plazo y lo que necesita del catálogo.
* ``conductores``: ``(nombre, kV, r Ω/km, x Ω/km, inom kA)`` como ``madrl_obras.ParametrosObras.conductores``.
* ``bancos``: el módulo de cada tensión, como ``ParametrosObras.bancos_mvar_por_kv``.
* ``reguladores`` y ``costos`` (el de cada alternativa de la escalera con su fuente y fecha; el vigente es el último).
* ``aplicadas`` y ``obras_aplicadas``: lo que la escalera eligió en cada alimentador, con el diagnóstico que lo motivó,
  y cada obra con su tipo, su acción del entorno y sus elementos de la red, como la imitación del MADRL.
* ``cartera``: las obras de las carteras de antecedentes con su entregable (el PIDE es distribución; el PIT, transmisión).

Todo solo crece (``INSERT OR IGNORE``): lo que está no se cambia ni se borra, como las fichas (053:RF-1).
"""
from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import escalera_optima as eo

#: Nombre del fichero dentro de ``bases_de_datos`` de la raíz de datos (065:RF-28).
FICHERO = 'catalogo_obras.sqlite'
#: La versión del esquema: una base de otra versión no se mezcla (se dice y se reconstruye con ``tools``).
VERSION_ESQUEMA = 1
#: 118:RF-45: el contrato de acciones del entorno de obras (``madrl_obras.CONTRATO_ACCIONES``): sus acciones son los
#: escalones de la escalera. La prueba comprueba que es el mismo.
CONTRATO_ACCIONES = 'escalera-v1'
ESCALONES = eo.ESCALONES


@dataclass(frozen=True)
class TipoDeObra:
    """Un tipo de obra del conversor (118:RF-46)."""
    tipo: str
    nombre: str
    #: La clase de ``obras_pf.CLASES`` que la construye en DIgSILENT.
    clase: str
    #: La acción del entorno de los MADRL (un escalón de ``ESCALONES``); ``None``, fuera del entorno de MAPPO-GAT.
    accion: str | None
    #: Lo que corrige: ``tension``, ``sobrecarga`` (de línea o de cabecera) o ``transformador`` (de una SED).
    corrige: tuple[str, ...]
    #: ``corto`` o ``largo`` (098:RF-50: la migración, el alimentador y la troncal nuevos y la SET nueva son de largo).
    plazo: str
    #: Lo que toma del catálogo: ``conductor``, ``banco``, ``regulador`` o ``red`` (la arma el oráculo con la red).
    necesita: str
    #: La alternativa de costo de la escalera (``escalera_optima.ALTERNATIVA``).
    costo: str


#: 118:RF-46: todas las obras que pone el conversor, en el orden de la escalera (lo barato y local primero; la SET nueva,
#: el último recurso). Cada una existe en ``obras_pf``: la terna suma un conductor por fase (``nlnum`` + 1, como se hizo
#: a mano en la cabecera de un alimentador el 2026-12-15); la sección sube al calibre superior que basta
#: (``escalera_optima._seccion_que_basta``); la migración pasa la parte a 22,9 kV (u otra tensión del perfil); el enlace y
#: la maniobra hacen la transferencia y el traslado; el expreso, el alimentador nuevo y la troncal nueva (118:RF-33).
TIPOS_DE_OBRA = (
    TipoDeObra('banco', 'Banco de condensadores', 'condensador', 'bancos', ('tension',), 'corto', 'banco', 'bancos'),
    TipoDeObra('seccion_superior', 'Cambio de sección al calibre superior', 'seccion', 'seccion',
               ('tension', 'sobrecarga'), 'corto', 'conductor', 'cambio_seccion'),
    TipoDeObra('conductor_por_fase', 'Un conductor más por fase', 'terna', 'terna', ('tension', 'sobrecarga'),
               'corto', 'conductor', 'nueva_terna'),
    TipoDeObra('transferencia', 'Transferencia de carga a otro alimentador', 'enlace', 'transferencia',
               ('tension', 'sobrecarga'), 'corto', 'red', 'nuevo_alimentador'),
    TipoDeObra('traslado', 'Traslado de carga por maniobra', 'maniobra', 'transferencia', ('tension', 'sobrecarga'),
               'corto', 'red', 'nuevo_alimentador'),
    TipoDeObra('regulador', 'Regulador de tensión', 'regulador', 'regulador', ('tension',), 'corto', 'regulador',
               'reguladores'),
    TipoDeObra('transformador_sed', 'Cambio del transformador de la SED', 'transformador', 'bancos',
               ('transformador',), 'corto', 'red', 'cambio_transformador'),
    TipoDeObra('migracion', 'Migración a 22,9 kV', 'migracion', 'nivel', ('tension', 'sobrecarga'), 'largo', 'red',
               'cambio_tension'),
    TipoDeObra('alimentador_nuevo', 'Alimentador nuevo desde la SET', 'expreso', None, ('tension', 'sobrecarga'),
               'largo', 'conductor', 'nuevo_alimentador'),
    TipoDeObra('troncal_nueva', 'Troncal nueva (a la misma u otra tensión)', 'expreso', None,
               ('tension', 'sobrecarga'), 'largo', 'conductor', 'nuevo_alimentador'),
    TipoDeObra('set_nueva', 'SET nueva', 'set_nueva', None, ('tension', 'sobrecarga'), 'largo', 'conductor',
               'transformador_set'),
)
TIPO = {t.tipo: t for t in TIPOS_DE_OBRA}
ORDEN_ESCALERA = tuple(t.tipo for t in TIPOS_DE_OBRA)
#: La SET nueva solo si ninguna otra cumple (memoria «SET nueva, último recurso»): no entra en las combinaciones.
ULTIMO_RECURSO = ('set_nueva',)
#: El tipo de una obra de ``obras_pf`` o de la escalera (las clases antiguas y las de la escalera, con su nombre).
TIPO_DE_CLASE = {'condensador': 'banco', 'bancos': 'banco', 'seccion': 'seccion_superior',
                 'terna': 'conductor_por_fase', 'enlace': 'transferencia', 'transferencia': 'transferencia',
                 'maniobra': 'traslado', 'traslado': 'traslado', 'regulador': 'regulador',
                 'transformador': 'transformador_sed', 'migracion': 'migracion', 'nivel': 'migracion',
                 'tension': 'migracion', 'sed_nivel': 'migracion', 'celda_nivel': 'migracion',
                 'elevador_nivel': 'migracion', 'trafo_set_nivel': 'migracion', 'set_nueva': 'set_nueva'}
#: Los elementos de la red de cada clase de obra, como ``madrl_politica.CLASE_DE_OBRA``.
CAMPOS_DE_ELEMENTO = {'condensador': ('barra',), 'terna': ('tramos', 'tramo'), 'seccion': ('tramos', 'tramo'),
                      'regulador': ('tramo',), 'expreso': ('ramas',), 'enlace': ('ramas', 'tramos'),
                      'maniobra': ('abrir', 'cerrar'), 'migracion': ('ramas', 'tramos')}
#: Tolerancia relativa para decir que una obra es de la tensión de un alimentador (22,9 frente a 22,86).
TOLERANCIA_KV = 0.03
#: 118:RF-42: el PIDE es distribución (lo de la escalera de «Con proyecto»); el PIT es transmisión (su propia escalera,
#: 107). El usuario (2026-12-15): «debes separar lo que es PIDE de PIT».
ENTREGABLES_DE_DISTRIBUCION = ('pide',)
ENTREGABLES_DE_TRANSMISION = ('pit',)
#: 118:RF-45: el peso de cada ejemplo para el MADRL: lo medido en DIgSILENT gana (memoria «Aprender de lo medido»).
PESO_APLICADA, PESO_CARTERA_ELEGIDA, PESO_CARTERA = 1.0, 0.5, 0.2

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tipos_de_obra (
    tipo TEXT PRIMARY KEY, nombre TEXT NOT NULL, clase TEXT NOT NULL, accion TEXT, corrige TEXT NOT NULL,
    plazo TEXT NOT NULL, necesita TEXT NOT NULL, costo TEXT NOT NULL, orden INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS conductores (
    nombre TEXT NOT NULL, kv REAL NOT NULL, r_ohm_km REAL, x_ohm_km REAL, inom_ka REAL, origen TEXT, proyecto TEXT,
    empresa TEXT, alta TEXT NOT NULL, PRIMARY KEY (nombre, kv));
CREATE TABLE IF NOT EXISTS bancos (
    kv REAL NOT NULL, mvar_modulo REAL NOT NULL, origen TEXT, empresa TEXT, alta TEXT NOT NULL,
    PRIMARY KEY (kv, mvar_modulo));
CREATE TABLE IF NOT EXISTS reguladores (
    nombre TEXT PRIMARY KEY, kv REAL, datos TEXT, origen TEXT, proyecto TEXT, alta TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS costos (
    alternativa TEXT NOT NULL, costo_unitario REAL NOT NULL, unidad TEXT, fuente TEXT, empresa TEXT,
    alta TEXT NOT NULL, PRIMARY KEY (alternativa, costo_unitario, fuente, alta));
CREATE TABLE IF NOT EXISTS aplicadas (
    clave TEXT PRIMARY KEY, sistema TEXT NOT NULL, alimentador TEXT NOT NULL, espacio TEXT, nombre TEXT, kv REAL,
    problemas TEXT, inversion REAL, u_min_mt REAL, plazo TEXT, cumple INTEGER, medida TEXT,
    huella TEXT, cuando TEXT, alta TEXT NOT NULL, fila TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS aplicadas_alimentador ON aplicadas (sistema, alimentador);
CREATE TABLE IF NOT EXISTS obras_aplicadas (
    aplicada TEXT NOT NULL REFERENCES aplicadas (clave), orden INTEGER NOT NULL, clase TEXT NOT NULL,
    tipo TEXT REFERENCES tipos_de_obra (tipo), accion TEXT, elementos TEXT, conductor TEXT, kv_destino REAL,
    obra TEXT NOT NULL, PRIMARY KEY (aplicada, orden));
CREATE INDEX IF NOT EXISTS obras_aplicadas_tipo ON obras_aplicadas (tipo);
CREATE TABLE IF NOT EXISTS cartera (
    clave TEXT PRIMARY KEY, fuente TEXT NOT NULL, empresa TEXT, entregable TEXT, periodo TEXT, clase TEXT NOT NULL,
    tipo TEXT, accion TEXT, descripcion TEXT, kv REAL, costo REAL, moneda TEXT, anio TEXT, elegida INTEGER,
    alta TEXT NOT NULL, fila TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS cartera_entregable ON cartera (entregable, tipo);
"""


class CatalogoError(ValueError):
    """Una base de otra versión del esquema."""


def ruta_catalogo() -> Path:
    """La base del catálogo en la raíz de datos de esta instalación (065:RF-27, RF-28)."""
    from ..dominio.runtime_paths import ruta_datos

    return ruta_datos('bases_de_datos', FICHERO)


def _abrir(ruta: Path | None) -> sqlite3.Connection:
    ruta = Path(ruta or ruta_catalogo())
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta, timeout=30)
    try:
        con.executescript(_ESQUEMA)
        con.execute('PRAGMA foreign_keys = ON')
        fila = con.execute("SELECT valor FROM meta WHERE clave = 'version'").fetchone()
        if fila is not None and int(fila[0]) != VERSION_ESQUEMA:
            raise CatalogoError(f'{ruta.name}: la base es de la versión {fila[0]} del esquema y el conversor usa la '
                                f'{VERSION_ESQUEMA}: reconstrúyala con tools/catalogo_obras.py.')
        with con:
            con.executemany('INSERT OR IGNORE INTO meta VALUES (?, ?)',
                            [('version', str(VERSION_ESQUEMA)), ('contrato', CONTRATO_ACCIONES)])
            # Los tipos son del conversor, no de una corrida: se ponen al día con el código en cada apertura.
            con.executemany('INSERT OR REPLACE INTO tipos_de_obra VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            [(t.tipo, t.nombre, t.clase, t.accion, _j(list(t.corrige)), t.plazo, t.necesita, t.costo,
                              i) for i, t in enumerate(TIPOS_DE_OBRA)])
    except Exception:
        con.close()
        raise
    return con


def _hoy(fecha: str | None) -> str:
    return fecha or _dt.date.today().isoformat()


def _f(v: Any) -> float | None:
    try:
        return float(str(v).replace(',', '')) if v not in (None, '') else None
    except (TypeError, ValueError):
        return None


def _j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def _de_kv(kv_obra: Any, kv: float | None) -> bool:
    return kv is None or kv_obra is None or abs(float(kv_obra) - kv) <= TOLERANCIA_KV * kv


def tipo_de_obra(obra: Mapping[str, Any]) -> str | None:
    """El tipo de una obra de ``obras_pf`` (118:RF-46). El expreso es un alimentador nuevo si sale de la SET a la tensión
    del alimentador, y una troncal nueva si va a otra tensión o desde otra salida."""
    clase = str(obra.get('clase') or '')
    if clase == 'expreso':
        return 'troncal_nueva' if obra.get('kv_destino') or obra.get('tipo_expreso') == 'troncal' else 'alimentador_nuevo'
    return TIPO_DE_CLASE.get(clase)


def tipos_de_obra(ruta: Path | None = None) -> list[dict[str, Any]]:
    """Los tipos de obra tal como están en la base: lo que la web y el Excel muestran primero."""
    with closing(_abrir(ruta)) as con:
        con.row_factory = sqlite3.Row
        return [{**dict(r), 'corrige': json.loads(r['corrige'])}
                for r in con.execute('SELECT * FROM tipos_de_obra ORDER BY orden')]


# ----------------------------------------------------------------------------------------------- lo que prepara la escalera
def desde_la_preparacion(tipos: Iterable[Mapping[str, Any]], bancos_kvar: Mapping[float, float] | None,
                         costos: Mapping[str, Mapping[str, Any]], *, proyecto: str = '',
                         empresa: str = '') -> dict[str, list[dict[str, Any]]]:
    """Lo que la escalera prepara en cada corrida, repartido en las tablas (118:RF-34, RF-36).

    ``tipos``: los de ``obras_pf.py --bibliotecas`` (``{'nombre', 'clase', 'datos', 'origen', 'proyecto'}``); cada
    ``TypLne`` con su tensión es un conductor (``sline`` en kA, ``rline`` y ``xline`` en Ω/km) y cada ``TypVoltreg`` un
    regulador. ``bancos_kvar``: el módulo de banco de cada tensión del perfil. ``costos``: los de
    ``escalera_optima.costos_de_alternativas``, con su origen."""
    out: dict[str, list[dict[str, Any]]] = {'conductores': [], 'bancos': [], 'reguladores': [], 'costos': []}
    for t in tipos:
        datos = dict(t.get('datos') or {})
        base = {'nombre': str(t['nombre']), 'origen': t.get('origen') or 'proyecto',
                'proyecto': t.get('proyecto') or proyecto, 'empresa': empresa}
        if t.get('clase') == 'TypLne' and _f(datos.get('uline')):
            out['conductores'].append({**base, 'kv': _f(datos['uline']), 'r_ohm_km': _f(datos.get('rline')),
                                       'x_ohm_km': _f(datos.get('xline')), 'inom_ka': _f(datos.get('sline'))})
        elif t.get('clase') == 'TypVoltreg':
            out['reguladores'].append({**base, 'kv': _f(datos.get('Unom')), 'datos': datos})
    for kv, kvar in sorted((bancos_kvar or {}).items()):
        out['bancos'].append({'kv': float(kv), 'mvar_modulo': float(kvar) / 1000, 'origen': 'perfil',
                              'empresa': empresa})
    for alt, c in sorted((costos or {}).items()):
        if _f(c.get('costo_unitario')) is not None:
            out['costos'].append({'alternativa': alt, 'costo_unitario': _f(c['costo_unitario']),
                                  'unidad': c.get('unidad'), 'fuente': c.get('origen'), 'empresa': empresa})
    return out


def ampliar(prep: Mapping[str, Iterable[Mapping[str, Any]]], ruta: Path | None = None, *,
            fecha: str | None = None) -> dict[str, int]:
    """Añade lo que no está; lo que ya está no se toca (118:RF-36). Devuelve cuántas filas nuevas hay por tabla."""
    fecha, n = _hoy(fecha), {}
    with closing(_abrir(ruta)) as con, con:
        def poner(tabla: str, sql: str, filas: Iterable[tuple]) -> None:
            n[tabla] = sum(con.execute(sql, f).rowcount for f in filas)

        poner('conductores', 'INSERT OR IGNORE INTO conductores VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
              [(c['nombre'], c['kv'], c.get('r_ohm_km'), c.get('x_ohm_km'), c.get('inom_ka'), c.get('origen'),
                c.get('proyecto'), c.get('empresa'), fecha) for c in prep.get('conductores') or []])
        poner('bancos', 'INSERT OR IGNORE INTO bancos VALUES (?, ?, ?, ?, ?)',
              [(b['kv'], b['mvar_modulo'], b.get('origen'), b.get('empresa'), fecha) for b in prep.get('bancos') or []])
        poner('reguladores', 'INSERT OR IGNORE INTO reguladores VALUES (?, ?, ?, ?, ?, ?)',
              [(r['nombre'], r.get('kv'), _j(r.get('datos') or {}), r.get('origen'), r.get('proyecto'), fecha)
               for r in prep.get('reguladores') or []])
        # Un costo igual al vigente de su alternativa no es nuevo: no se repite con otra fecha.
        filas = []
        for c in prep.get('costos') or []:
            vig = con.execute('SELECT costo_unitario, fuente FROM costos WHERE alternativa = ? ORDER BY alta DESC, '
                              'rowid DESC LIMIT 1', (c['alternativa'],)).fetchone()
            if vig != (c['costo_unitario'], c.get('fuente')):
                filas.append((c['alternativa'], c['costo_unitario'], c.get('unidad'), c.get('fuente'),
                              c.get('empresa'), fecha))
        poner('costos', 'INSERT OR IGNORE INTO costos VALUES (?, ?, ?, ?, ?, ?)', filas)
    return n


def costos_vigentes(ruta: Path | None = None, empresa: str | None = None) -> dict[str, dict[str, Any]]:
    """El último costo de cada alternativa, con su unidad, fuente y fecha. Con ``empresa``, solo los de esa empresa:
    los costos de otra pueden venir en otra moneda o con otra escala (los del VNR de cada distribuidora)."""
    with closing(_abrir(ruta)) as con:
        filas = con.execute('SELECT alternativa, costo_unitario, unidad, fuente, alta, empresa FROM costos '
                            'ORDER BY alta, rowid').fetchall()
    return {a: {'costo_unitario': c, 'unidad': u, 'fuente': f, 'alta': d} for a, c, u, f, d, e in filas
            if empresa is None or (e or '') == empresa}


def conductores(kv: float | None = None, ruta: Path | None = None) -> list[dict[str, Any]]:
    with closing(_abrir(ruta)) as con:
        con.row_factory = sqlite3.Row
        filas = [dict(r) for r in con.execute('SELECT * FROM conductores ORDER BY inom_ka, nombre')]
    return [c for c in filas if _de_kv(c['kv'], kv)]


def candidatas(tipo: str, kv: float | None = None, ruta: Path | None = None, *, empresa: str | None = None,
               inom_actual_ka: float | None = None) -> list[dict[str, Any]]:
    """Las obras posibles de ``tipo`` a la tensión ``kv`` (118:RF-35), de menor a mayor capacidad, con su costo.

    ``inom_actual_ka``: la corriente del conductor que tiene el tramo hoy; el cambio de sección solo ofrece los de más
    corriente (118:RF-46: «el cambio de sección desde el actual al superior»)."""
    t = TIPO[tipo]
    costo = costos_vigentes(ruta, empresa).get(t.costo) or {}
    precio = {'tipo': tipo, 'clase': t.clase, 'costo_unitario': costo.get('costo_unitario'),
              'unidad': costo.get('unidad'), 'fuente_costo': costo.get('fuente')}
    if t.necesita == 'conductor':
        conds = conductores(kv if tipo != 'troncal_nueva' else None, ruta)
        if tipo == 'seccion_superior' and inom_actual_ka is not None:
            conds = [c for c in conds if (c['inom_ka'] or 0.0) > inom_actual_ka]
        return [{**c, **precio} for c in conds]
    if t.necesita == 'red':
        return [{'nombre': t.nombre, 'kv': kv, **precio}]
    with closing(_abrir(ruta)) as con:
        con.row_factory = sqlite3.Row
        if t.necesita == 'banco':
            filas = [dict(r) for r in con.execute('SELECT * FROM bancos ORDER BY mvar_modulo')]
            return [{**b, 'nombre': f"banco {b['mvar_modulo'] * 1000:g} kvar", **precio}
                    for b in filas if _de_kv(b['kv'], kv)]
        filas = [dict(r) for r in con.execute('SELECT * FROM reguladores ORDER BY nombre')]
        return [{**r, 'datos': json.loads(r['datos'] or '{}'), **precio} for r in filas if _de_kv(r['kv'], kv)]


def por_escalera(kv: float | None = None, ruta: Path | None = None) -> list[tuple[str, list[dict[str, Any]]]]:
    """Todo el catálogo a una tensión, tipo por tipo en el orden de la escalera (118:RF-35, RF-46)."""
    return [(t, candidatas(t, kv, ruta)) for t in ORDEN_ESCALERA]


# ----------------------------------------------------------------------------------------------- obras aplicadas
def clave_aplicada(a: Mapping[str, Any]) -> str:
    """La de un sistema, un alimentador, un nombre y una fecha: otra corrida deja la suya al lado (118:RF-38)."""
    return f"{a.get('sistema')}|{a.get('alimentador')}|{a.get('nombre')}|{a.get('cuando') or ''}"


def elementos_de(obra: Mapping[str, Any]) -> list[str]:
    """Los elementos de la red de una obra (la barra del banco, los tramos del camino), como la imitación del MADRL."""
    for campo in CAMPOS_DE_ELEMENTO.get(str(obra.get('clase')), ()):
        v = obra.get(campo)
        elementos = [str(x) for x in (v if isinstance(v, (list, tuple)) else [v]) if x]
        if elementos:
            return elementos
    return []


def aplicadas_desde_resultados(resultados: Mapping[str, Mapping[str, Any]], *, espacio: str = '',
                               diagnosticos: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
                               kv_de: Mapping[tuple[str, str], float] | None = None) -> list[dict]:
    """Las obras elegidas por la escalera en cada sistema, de ``indices/escalera_resultados.json`` (118:RF-38): cada
    una con su plan completo (con el que se aplicó en DIgSILENT y se puede volver a poner), lo que dio y, si se da, el
    diagnóstico que la motivó (``informes.diagnostico_de_cargas`` de ``(sistema, alimentador)``)."""
    out = []
    for sistema, por_alim in (resultados or {}).items():
        for alim, r in (por_alim or {}).items():
            pf = r.get('por_feeder') or {}
            for alt in pf.get('alternativas') or []:
                if not alt.get('elegida'):
                    continue
                diag = (diagnosticos or {}).get((sistema, alim))
                out.append({'sistema': sistema, 'alimentador': alim, 'espacio': espacio, 'nombre': alt.get('nombre'),
                            'kv': (kv_de or {}).get((sistema, alim)),
                            'problemas': problemas_del_diagnostico(diag) if diag else None,
                            'escalones': list(alt.get('escalones') or []),
                            'obras': list(alt.get('obras_propuestas') or []), 'inversion': alt.get('inversion'),
                            'u_min_mt': alt.get('u_min_mt'), 'plazo': alt.get('plazo'),
                            'cumple': bool(r.get('cumple')), 'resultado': r.get('resultado'),
                            # La escalera mide cada variante en DIgSILENT (042): lo elegido es una medida nativa.
                            'medida': 'motor_nativo', 'cargas': pf.get('cargas'), 'kw_cargas': pf.get('kw'),
                            'cuando': r.get('cuando'), 'huella': r.get('huella'),
                            # RF-39: el resultado entero, para reponerlo con la misma huella desde otro espacio.
                            'por_feeder': dict(pf)})
    return out


def ampliar_aplicadas(nuevas: Iterable[Mapping[str, Any]], ruta: Path | None = None, *,
                      fecha: str | None = None) -> list[dict]:
    """Añade las aplicadas que no están, con cada obra en ``obras_aplicadas``; lo que está no se toca (118:RF-38)."""
    fecha, anadidas = _hoy(fecha), []
    with closing(_abrir(ruta)) as con, con:
        for a in nuevas:
            if not a.get('sistema') or not a.get('alimentador'):
                continue
            k = clave_aplicada(a)
            cur = con.execute('INSERT OR IGNORE INTO aplicadas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                              (k, a['sistema'], a['alimentador'], a.get('espacio'), a.get('nombre'), _f(a.get('kv')),
                               _j(a.get('problemas')), _f(a.get('inversion')), _f(a.get('u_min_mt')), a.get('plazo'),
                               int(bool(a.get('cumple'))), a.get('medida'), a.get('huella'), a.get('cuando'), fecha,
                               _j(dict(a))))
            if not cur.rowcount:
                continue
            for i, o in enumerate(a.get('obras') or []):
                tipo = tipo_de_obra(o)
                conductor = o.get('tipo')
                conductor = conductor.get('nombre') if isinstance(conductor, Mapping) else conductor
                con.execute('INSERT INTO obras_aplicadas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            (k, i, str(o.get('clase') or ''), tipo, TIPO[tipo].accion if tipo else None,
                             _j(elementos_de(o)), conductor, _f(o.get('kv_destino')), _j(dict(o))))
            anadidas.append(dict(a))
    return anadidas


def aplicadas(*, sistema: str | None = None, alimentador: str | None = None,
              ruta: Path | None = None) -> list[dict[str, Any]]:
    """Las obras aplicadas, de un sistema o un alimentador, de la más reciente a la más antigua."""
    sql, args = 'SELECT fila FROM aplicadas WHERE 1 = 1', []
    if sistema is not None:
        sql, args = sql + ' AND sistema = ?', [*args, sistema]
    if alimentador is not None:
        sql, args = sql + ' AND alimentador = ?', [*args, alimentador]
    with closing(_abrir(ruta)) as con:
        return [json.loads(f) for (f,) in con.execute(sql + ' ORDER BY cuando DESC', args)]


def resultado_vigente(sistema: str, alimentador: str, huella: str | None, ruta: Path | None = None) -> dict | None:
    """118:RF-39: el resultado de la escalera de :func:`vigente` en la forma del índice del espacio
    (``huella``, ``resultado``, ``cumple``, ``por_feeder``, ``cuando``), para que la escalera lo reponga sin medir."""
    a = vigente(sistema, alimentador, huella, ruta)
    if a is None or not isinstance(a.get('por_feeder'), Mapping):
        return None
    return {'huella': a['huella'], 'resultado': a.get('resultado') or 'cumple', 'cumple': True,
            'por_feeder': dict(a['por_feeder']), 'cuando': a.get('cuando'), 'de_la_base': True}


def vigente(sistema: str, alimentador: str, huella: str | None, ruta: Path | None = None) -> dict | None:
    """118:RF-39: la aplicada que cumplió en el alimentador con la misma huella de red (042:RF-195): se vuelve a poner
    sin rehacer la escalera. Con otra huella (la red o las cargas cambiaron), ninguna: se busca de nuevo."""
    if not huella:
        return None
    return next((a for a in aplicadas(sistema=sistema, alimentador=alimentador, ruta=ruta)
                 if a.get('huella') == huella and a.get('cumple')), None)


def precedentes(tipos: Iterable[str], kv: float | None = None, *, ruta: Path | None = None) -> list[dict[str, Any]]:
    """118:RF-39: lo que cumplió en cualquier sistema con alguno de esos tipos de obra (y, con ``kv``, en un
    alimentador de esa tensión), para que el oráculo de «Con proyecto» lo pruebe primero en un sistema nuevo."""
    quiere = set(tipos)
    out = []
    for a in aplicadas(ruta=ruta):
        propios = {tipo_de_obra(o) for o in a.get('obras') or []}
        if a.get('cumple') and quiere & propios and (kv is None or a.get('kv') is None or _de_kv(a['kv'], kv)):
            out.append({**a, 'tipos': sorted(t for t in propios if t)})
    return out


# ----------------------------------------------------------------------------------------------- cartera de antecedentes
#: El tipo de obra de una cartera del PIDE (118:RF-40); lo que el conversor no hace (protecciones, generación, obras
#: civiles, transformadores de distribución) se guarda con su clase propia: amplía la cartera, no es una acción.
TIPO_DE_DESCRIPCION = (('banco', 'banco'), ('condensador', 'banco'), ('calibre', 'seccion_superior'),
                       ('remodelaci', 'seccion_superior'), ('repotenciaci', 'seccion_superior'),
                       ('monofásico a trifásico', 'conductor_por_fase'), ('transferencia', 'transferencia'),
                       ('traslado', 'traslado'), ('cambio de tensión', 'migracion'), ('regulador', 'regulador'),
                       ('nuevo alimentador', 'alimentador_nuevo'), ('troncal', 'troncal_nueva'),
                       ('set nueva', 'set_nueva'), ('transformador de potencia', 'set_nueva'))
CLASE_DE_DESCRIPCION = (('transformadores de distribución', 'transformador_distribucion'), ('celda', 'celda'),
                        ('línea de transmisión', 'transmision'), ('reconectador', 'proteccion'),
                        ('calidad', 'proteccion'), ('gd', 'generacion'), ('obras civiles', 'civil'))
#: El elemento del F-305 de un PIT en su clase: transmisión, la cartera del PIT y de su escalera (114:RF-85).
CLASE_DEL_ELEMENTO_PIT = (('TRANSFORMADOR', 'transformador_at'), ('TP', 'transformador_at'), ('LINEA', 'transmision'),
                          ('COMPENSACION', 'compensacion'), ('BANCO', 'compensacion'), ('CAPACITOR', 'compensacion'),
                          ('BC', 'compensacion'), ('CELDA', 'celda'))


def _coincide(t: str, k: str) -> bool:
    return t == k if k == 'gd' else k in t


def tipo_de_descripcion(descripcion: str) -> tuple[str | None, str]:
    """El tipo de obra del conversor y la clase de una obra de cartera por su descripción del PIDE."""
    t = (descripcion or '').strip().lower()
    tipo = next((v for k, v in TIPO_DE_DESCRIPCION if _coincide(t, k)), None)
    if tipo:
        return tipo, TIPO[tipo].clase
    return None, next((v for k, v in CLASE_DE_DESCRIPCION if _coincide(t, k)), 'otra')


def cartera_desde_csv(ruta_csv: Path, *, empresa: str = '', entregable: str = 'pide', periodo: str = '',
                      fuente: str | None = None) -> list[dict[str, Any]]:
    """Las obras de una cartera del PIDE (``obras_pide_<año>.csv`` de los antecedentes, 116; 118:RF-40)."""
    import csv

    fuente = fuente or Path(ruta_csv).name
    out = []
    with open(ruta_csv, encoding='utf-8-sig', newline='') as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            tipo, clase = tipo_de_descripcion(r.get('tipo') or '')
            out.append({'fuente': fuente, 'empresa': empresa, 'entregable': entregable,
                        'periodo': periodo or (str(r.get('pide') or '').split() or [''])[-1],
                        'codigo': r.get('codigo') or f'fila {i}', 'descripcion': r.get('tipo'), 'tipo': tipo,
                        'clase': clase, 'sistema': r.get('sistema'), 'set': r.get('set'),
                        'alimentador': r.get('alimentador'), 'anio': r.get('anio'), 'plazo': r.get('plazo'),
                        'costo': _f(r.get('costo')), 'moneda': r.get('moneda'),
                        'elegida': str(r.get('elegida') or '').lower().startswith('s'), 'motivo': r.get('motivo'),
                        'descartadas': r.get('descartadas'),
                        'origen': f"{r.get('fichero') or ''} | {r.get('hoja') or ''} | {r.get('fila') or ''}"})
    return out


def cartera_desde_f305(plan: Mapping[str, Any], *, empresa: str = '', periodo: str = '', origen: str = '',
                       sha256: str = '') -> list[dict[str, Any]]:
    """Las obras del F-305 de un F-300/400 del PIT (``obras_aprobadas.leer_obras_del_plan``) como cartera de
    transmisión (118:RF-40). El usuario (2026-12-15): «extraer todas las obras que hay en Drive a esa base de datos para
    que la cartera sea más amplia»: el corpus regulatorio trae los F-300/400 de varias empresas y alternativas."""
    fuente = f"{sha256[:12] or str(plan.get('sha256') or '')[:12]}:{plan.get('hoja')}"
    out = []
    for o in plan.get('obras') or []:
        elemento = str(o.get('elemento') or '').upper()
        out.append({'fuente': fuente, 'empresa': empresa, 'entregable': 'pit', 'periodo': periodo,
                    'codigo': f"{o.get('codigo') or ''}#{o.get('fila')}", 'descripcion': o.get('elemento'),
                    'tipo': None, 'clase': next((c for p, c in CLASE_DEL_ELEMENTO_PIT if elemento.startswith(p)), 'otra'),
                    'anio': o.get('anio'), 'titular': o.get('titular'), 'nombre': o.get('nombre'),
                    'instalacion': o.get('instalacion'), 'modulo': o.get('modulo'), 'kv': o.get('kv'),
                    'nivel': o.get('nivel'), 'longitud_km': o.get('longitud_km'), 'costo': o.get('total'),
                    'moneda': 'US$', 'elegida': True, 'hoja': plan.get('hoja'), 'libro': plan.get('libro'),
                    'origen': origen})
    return out


def ampliar_cartera(nuevas: Iterable[Mapping[str, Any]], ruta: Path | None = None, *,
                    fecha: str | None = None) -> list[dict]:
    """Añade las obras de cartera que no están (por fuente y código, con su fila: un código del PIDE se reparte en
    varias filas); las que están no se tocan (118:RF-40). Solo las de distribución tienen tipo y acción (118:RF-42)."""
    fecha, anadidas = _hoy(fecha), []
    with closing(_abrir(ruta)) as con, con:
        for o in nuevas:
            if not o.get('fuente') or not o.get('codigo'):
                continue
            tipo = o.get('tipo') if o.get('entregable') in ENTREGABLES_DE_DISTRIBUCION else None
            o = {**o, 'tipo': tipo, 'clase': o.get('clase') or 'otra'}
            cur = con.execute('INSERT OR IGNORE INTO cartera VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                              (f"{o['fuente']}|{o['codigo']}|{o.get('origen') or ''}", o['fuente'], o.get('empresa'),
                               o.get('entregable'), o.get('periodo'), o['clase'], tipo,
                               TIPO[tipo].accion if tipo in TIPO else None, o.get('descripcion'), _f(o.get('kv')),
                               _f(o.get('costo')), o.get('moneda'), str(o.get('anio') or ''),
                               int(bool(o.get('elegida'))), fecha, _j(dict(o))))
            if cur.rowcount:
                anadidas.append(o)
    return anadidas


def cartera(*, tipo: str | None = None, entregables: Iterable[str] | None = None,
            ruta: Path | None = None) -> list[dict[str, Any]]:
    sql, args = 'SELECT fila FROM cartera WHERE 1 = 1', []
    if tipo:
        sql, args = sql + ' AND tipo = ?', [tipo]
    if entregables is not None:
        ents = list(entregables) or ['']
        sql, args = sql + f" AND entregable IN ({','.join('?' * len(ents))})", [*args, *ents]
    with closing(_abrir(ruta)) as con:
        return [json.loads(f) for (f,) in con.execute(sql + ' ORDER BY clave', args)]


def resumen(ruta: Path | None = None) -> dict[str, Any]:
    """Cuánto hay en cada tabla: lo que muestran la web y ``tools/catalogo_obras.py --listar``."""
    with closing(_abrir(ruta)) as con:
        cuenta = {t: con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
                  for t in ('tipos_de_obra', 'conductores', 'bancos', 'reguladores', 'costos')}
        return {**cuenta,
                'aplicadas': dict(con.execute('SELECT sistema, COUNT(*) FROM aplicadas GROUP BY sistema').fetchall()),
                'obras_aplicadas': dict(con.execute("SELECT COALESCE(tipo, clase), COUNT(*) FROM obras_aplicadas "
                                                    "GROUP BY 1 ORDER BY 1").fetchall()),
                'cartera': {f'{e}:{c}': n for e, c, n in con.execute(
                    'SELECT entregable, COALESCE(tipo, clase), COUNT(*) FROM cartera GROUP BY 1, 2 ORDER BY 1, 2')}}


# ----------------------------------------------------------------------------------------------- oráculo de «Con proyecto»
#: 118:RF-44, RF-46: la familia de ``dominio.diagnostico_obras`` (el gen de la búsqueda global) de cada tipo del catálogo.
#: Un solo vocabulario: el diagnóstico dice qué familias atacan el problema y el catálogo, qué obras hay de cada una.
FAMILIA_DE_TIPO = {'banco': 'bancos', 'transformador_sed': 'transformador', 'seccion_superior': 'seccion',
                   'conductor_por_fase': 'terna', 'transferencia': 'transferencia', 'traslado': 'traslado',
                   'regulador': 'regulador', 'migracion': 'migracion', 'alimentador_nuevo': 'expreso',
                   'troncal_nueva': 'troncal_nueva', 'set_nueva': 'set_nueva'}
TIPO_DE_FAMILIA = {f: t for t, f in FAMILIA_DE_TIPO.items()}


def problemas_del_diagnostico(diagnostico: Mapping[str, Any]) -> dict[str, dict[str, list[str]]]:
    """Los problemas de ``informes.diagnostico_de_cargas`` por caso (118:RF-43), para guardarlos con cada obra aplicada:
    «sin_cargas», los que ya tenía la red en «Sin proyecto» («previas»); «con_cargas», los que provocaron las cargas
    nuevas («provocadas»). Cada sobrecarga es de una línea salvo que su fila diga ``'clase': 'transformador'``."""
    out: dict[str, dict[str, list[str]]] = {'sin_cargas': {}, 'con_cargas': {}}
    for caso, grupo in (('sin_cargas', 'previas'), ('con_cargas', 'provocadas')):
        for f in (diagnostico.get('tension') or {}).get(grupo) or []:
            out[caso].setdefault('tension', []).append(str(f.get('barra')))
        for f in (diagnostico.get('sobrecargas') or {}).get(grupo) or []:
            tipo = 'transformador' if f.get('clase') == 'transformador' else 'sobrecarga'
            out[caso].setdefault(tipo, []).append(str(f.get('elemento')))
    return out

def _costo_de(o: Mapping[str, Any]) -> float:
    c = o.get('costo_unitario')
    return float(c) if isinstance(c, (int, float)) else float('inf')


def familias_de_busqueda(obras_por_alimentador: Mapping[str, Iterable[Any]], kv_de: Mapping[str, float],
                         construir: Any, *, ruta: Path | None = None, empresa: str | None = None,
                         inom_actual_ka: Mapping[str, float] | None = None, con_set_nueva: bool = False) -> list[Any]:
    """118:RF-43, RF-44, RF-48: los genes de la búsqueda global (``busqueda_global_obras.Familia``) con las obras de la
    base y nada más. Usuario (2026-12-15): «el oráculo debe conectarse a la base de datos … comenzar con el más barato,
    combinar y hacer todas las combinaciones según el diagnóstico», «usa algoritmos avanzados o genéticos de
    optimización» y «ahora solo debe trabajar con la base de datos».

    ``obras_por_alimentador``: lo que da ``diagnostico_obras.obras_de_los_dos_casos`` (o ``obras_por_diagnostico``) de
    cada alimentador. ``construir(alimentador, obra_por_diagnostico, opcion_del_catalogo)`` da las candidatas que el
    oráculo aplica (``Candidata`` con sus obras y su costo anual); el catálogo pone cuáles hay y en qué orden. Cada gen
    trae sus candidatas de la más barata a la más cara, así el índice 1 es la más barata. La SET nueva no entra salvo con
    ``con_set_nueva`` (último recurso, :func:`buscar`)."""
    from . import busqueda_global_obras as bg

    familias = []
    for alim in sorted(obras_por_alimentador):
        for obra in obras_por_alimentador[alim]:
            tipo = TIPO_DE_FAMILIA.get(getattr(obra, 'familia', None))
            if tipo is None or (tipo in ULTIMO_RECURSO and not con_set_nueva):
                continue                                   # la revisión física no es una obra del catálogo
            opciones = sorted(candidatas(tipo, kv_de.get(alim), ruta, empresa=empresa,
                                         inom_actual_ka=(inom_actual_ka or {}).get(alim)),
                              key=lambda o: (_costo_de(o), str(o.get('nombre'))))
            cands = [c for o in opciones for c in (construir(alim, obra, o) or ())]
            cands.sort(key=lambda c: (c.costo_anual, c.nombre))
            if cands:
                familias.append(bg.Familia(alim, obra.familia, tuple(cands)))
    return familias


def semillas_baratas(familias: Iterable[Any], precedentes_tipos: Iterable[Iterable[str]] = ()) -> list[list[int]]:
    """118:RF-44, RF-39: la población inicial «del más barato»: cada familia sola con su candidata más barata, las
    familias de un mismo alimentador juntas con la más barata, y las combinaciones de tipos que ya cumplieron en otro
    sistema (precedentes de la base). El genético combina desde ahí."""
    familias = list(familias)
    n = len(familias)
    out: list[list[int]] = []
    for i in range(n):
        g = [0] * n
        g[i] = 1
        out.append(g)
    for alim in sorted({f.alimentador for f in familias}):
        out.append([1 if f.alimentador == alim else 0 for f in familias])
    for tipos in precedentes_tipos:
        quiere = {FAMILIA_DE_TIPO.get(t) for t in tipos}
        g = [1 if f.familia in quiere else 0 for f in familias]
        if any(g):
            out.append(g)
    return out


def buscar(obras_por_alimentador: Mapping[str, Iterable[Any]], kv_de: Mapping[str, float], construir: Any,
           evaluar_lote: Any, *, ruta: Path | None = None, empresa: str | None = None,
           inom_actual_ka: Mapping[str, float] | None = None, **opciones: Any) -> Any:
    """118:RF-44, RF-48: la búsqueda de obras del oráculo de «Con proyecto» con el catálogo: NSGA-II con búsqueda local
    (``busqueda_global_obras.buscar``) sobre las familias del diagnóstico, sembrado con las más baratas y los
    precedentes. Si nada cumple, se repite con la SET nueva (usuario, 2026-12-15: «la SET nueva es el último recurso»).
    ``opciones`` pasan a ``busqueda_global_obras.buscar`` (población, generaciones, semilla, ``tension_min``...)."""
    from . import busqueda_global_obras as bg

    def una(con_set: bool) -> Any:
        familias = familias_de_busqueda(obras_por_alimentador, kv_de, construir, ruta=ruta, empresa=empresa,
                                        inom_actual_ka=inom_actual_ka, con_set_nueva=con_set)
        if not familias:
            return None
        tipos = [TIPO_DE_FAMILIA[f.familia] for f in familias]
        previos = [a['tipos'] for a in precedentes(tipos, ruta=ruta)]
        return bg.buscar(familias, evaluar_lote, iniciales=semillas_baratas(familias, previos), **opciones)

    r = una(False)
    if r is not None and r.mas_barata is not None:
        return r
    hay_set = any(getattr(o, 'familia', None) == FAMILIA_DE_TIPO['set_nueva']
                  for obras in obras_por_alimentador.values() for o in obras)
    return (una(True) or r) if hay_set else r


#: 114:RF-160: lo que separa una línea aérea de un cable en su ficha. La reactancia sale de la separación entre fases
#: (aérea de media, 0,35 a 0,5 Ω/km; cable, 0,08 a 0,2) y la susceptancia, de su aislamiento (3 a 4 µS/km frente a 50 o más).
X_MINIMA_AEREA_OHM_KM, B_MAXIMA_AEREA_US_KM = 0.25, 20.0


def conductores_de_la_red(grafo: Mapping[str, Any], *, empresa: str | None = None,
                          ruta: Path | None = None) -> tuple[tuple[str, float, float, float, float], ...]:
    """114:RF-160: los conductores normalizados que el entorno del agente ofrece en el escalón de sección: los de la base
    de esta empresa cuya ficha es la de una línea aérea trifásica que la red ya usa, uno por ficha y tensión.

    La base guarda también los cables y los tipos de una y dos fases de cada biblioteca y no dice cuál es cuál; la red sí
    trae las fases, la reactancia y la susceptancia de los tipos que usa. Sin ellos el escalón de sección no se ofrecía, y
    es la obra de más de la mitad de las demostraciones de los planes aprobados."""
    def ficha(r: Any, x: Any, i: Any) -> tuple[float, float, float]:
        return round(float(r), 3), round(float(x), 3), round(float(i), 3)

    usadas = set()
    for rama in grafo.get('ramas') or []:
        t = rama.get('tipo') or {}
        if rama.get('clase') != 'ElmLne' or None in (t.get('rline'), t.get('xline'), t.get('sline')):
            continue
        if (float(t.get('nlnph') or 0) == 3 and float(t['xline']) >= X_MINIMA_AEREA_OHM_KM
                and float(t.get('bline') or 0) <= B_MAXIMA_AEREA_US_KM):
            usadas.add(ficha(t['rline'], t['xline'], t['sline']))
    if not usadas:
        return ()
    elegidos: dict[tuple, tuple[str, float, float, float, float]] = {}
    for c in sorted(conductores(None, ruta), key=lambda c: (len(c['nombre']), c['nombre'])):
        if None in (c['r_ohm_km'], c['x_ohm_km'], c['inom_ka']) or (empresa is not None and (c['empresa'] or '') != empresa):
            continue
        f = ficha(c['r_ohm_km'], c['x_ohm_km'], c['inom_ka'])
        if f in usadas:
            elegidos.setdefault((*f, round(float(c['kv']), 1)),
                                (c['nombre'], round(float(c['kv']), 3), *f))
    return tuple(sorted(elegidos.values(), key=lambda c: (c[1], c[4], c[0])))


# ----------------------------------------------------------------------------------------------- entrenamiento del MADRL
def parametros_del_entorno(kv: float | None = None, ruta: Path | None = None) -> dict[str, Any]:
    """118:RF-45: lo que la base da a ``madrl_obras.ParametrosObras``, con sus mismos campos y unidades: los
    conductores ``(nombre, kV, r Ω/km, x Ω/km, inom kA)``, el módulo de banco de cada tensión ``(kV, Mvar)`` y el costo
    de cada escalón. Los límites de tensión y carga no: son del perfil y de la norma del entregable."""
    costos = costos_vigentes(ruta)

    def c(alt: str) -> float | None:
        return (costos.get(alt) or {}).get('costo_unitario')

    with closing(_abrir(ruta)) as con:
        bancos = [(kvb, q) for kvb, q in con.execute('SELECT kv, MAX(mvar_modulo) FROM bancos GROUP BY kv ORDER BY kv')
                  if _de_kv(kvb, kv)]
    conds = tuple((x['nombre'], x['kv'], x['r_ohm_km'], x['x_ohm_km'], x['inom_ka']) for x in conductores(kv, ruta)
                  if None not in (x['r_ohm_km'], x['x_ohm_km'], x['inom_ka']))
    return {'conductores': conds, 'bancos_mvar_por_kv': tuple(bancos), 'costo_banco': c('bancos'),
            'costo_seccion_km': c('cambio_seccion'), 'costo_terna_km': c('nueva_terna'),
            'costo_regulador': c('reguladores'), 'escalones': ESCALONES, 'contrato': CONTRATO_ACCIONES,
            # Los tipos de obra fuera del entorno de MAPPO-GAT se dicen: el agente no los propone (los pone la
            # escalera o el oráculo), y la política no debe darlos por imposibles.
            'tipos_fuera_del_entorno': [t.tipo for t in TIPOS_DE_OBRA if t.accion is None],
            'tipos_de_obra': [asdict(t) for t in TIPOS_DE_OBRA]}


def prior_de_acciones(ruta: Path | None = None, *,
                      entregables: Iterable[str] = ENTREGABLES_DE_DISTRIBUCION) -> dict[str, Any]:
    """118:RF-45: con qué frecuencia se eligió cada acción del entorno (un escalón, en el orden de ``ESCALONES``), en
    total y por problema del diagnóstico, con los pesos de lo medido y de la cartera: la distribución inicial de las
    acciones, que el MADRL ajusta al aprender."""
    total = dict.fromkeys(ESCALONES, 0.0)
    por_problema: dict[str, dict[str, float]] = {}
    with closing(_abrir(ruta)) as con:
        for acc, problemas in con.execute('SELECT o.accion, a.problemas FROM obras_aplicadas o JOIN aplicadas a '
                                          'ON a.clave = o.aplicada WHERE o.accion IS NOT NULL AND a.cumple = 1'):
            total[acc] += PESO_APLICADA
            for caso in (json.loads(problemas or 'null') or {}).values():
                for p in caso:
                    por_problema.setdefault(p, dict.fromkeys(ESCALONES, 0.0))[acc] += PESO_APLICADA
        ents = list(entregables) or ['']
        for acc, elegida in con.execute(f"SELECT accion, elegida FROM cartera WHERE accion IS NOT NULL AND "
                                        f"entregable IN ({','.join('?' * len(ents))})", ents):
            total[acc] += PESO_CARTERA_ELEGIDA if elegida else PESO_CARTERA

    def normal(d: Mapping[str, float]) -> dict[str, float]:
        s = sum(d.values())
        return {e: (d[e] / s if s else 1 / len(ESCALONES)) for e in ESCALONES}

    return {'contrato': CONTRATO_ACCIONES, 'escalones': list(ESCALONES), 'total': normal(total),
            'por_problema': {p: normal(d) for p, d in sorted(por_problema.items())}}


#: 118:RF-49: por qué una obra de la base no entra en el dataset de MADRL.
FUERA_PROGRAMA = 'programa de inversión sin acción de red (calidad, protección, transformadores en conjunto)'
FUERA_SIN_ACCION = 'tipo de obra que el contrato de acciones del entorno aún no tiene'
FUERA_REPETIDA = 'repetida: la misma obra, con el mismo costo, año y resultado'


def dataset_madrl(ruta: Path | None = None, *, entregables: Iterable[str] = ENTREGABLES_DE_DISTRIBUCION,
                  fuera: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """118:RF-41, RF-45: un ejemplo por obra, con su tipo, la acción del entorno (su escalón), el problema que la motivó,
    su costo y lo que pasó con ella. Las aplicadas medidas en DIgSILENT pesan más que la cartera. Sin nombres de clientes
    ni de la red: los elementos van con su grafo en los episodios de imitación
    (``coordinacion_agentes.episodios_obras_para_colab``)."""
    def indice(acc: str | None) -> int | None:
        return ESCALONES.index(acc) if acc in ESCALONES else None

    with closing(_abrir(ruta)) as con:
        filas = con.execute('SELECT a.kv, a.problemas, a.inversion, a.u_min_mt, a.plazo, a.cumple, a.medida, '
                            'o.clase, o.tipo, o.accion, o.kv_destino FROM obras_aplicadas o JOIN aplicadas a '
                            'ON a.clave = o.aplicada ORDER BY a.cuando, a.clave, o.orden').fetchall()
        ents = list(entregables) or ['']
        cart = con.execute(f"SELECT entregable, periodo, clase, tipo, accion, kv, costo, anio, elegida FROM cartera "
                           f"WHERE entregable IN ({','.join('?' * len(ents))}) ORDER BY clave", ents).fetchall()
    ejemplos: list[dict[str, Any]] = []
    for kv, problemas, inv, umin, plazo, cumple, medida, clase, tipo, acc, kvd in filas:
        p = json.loads(problemas or 'null') or {}
        ejemplos.append({'fuente': 'aplicada', 'contrato': CONTRATO_ACCIONES, 'tipo': tipo, 'accion': acc,
                         'accion_indice': indice(acc), 'clase': clase, 'kv': kv, 'kv_destino': kvd,
                         'problemas': {c: sorted(t) for c, t in p.items()}, 'inversion_alternativa': inv,
                         'u_min_mt': umin, 'plazo': plazo, 'cumple': bool(cumple), 'medida': medida,
                         'peso': PESO_APLICADA})
    for ent, periodo, clase, tipo, acc, kv, costo, anio, elegida in cart:
        ejemplos.append({'fuente': 'cartera', 'contrato': CONTRATO_ACCIONES, 'tipo': tipo, 'accion': acc,
                         'accion_indice': indice(acc), 'clase': clase, 'kv': kv, 'costo': costo, 'anio': anio,
                         'entregable': ent, 'periodo': periodo, 'elegida': bool(elegida),
                         'peso': PESO_CARTERA_ELEGIDA if elegida else PESO_CARTERA})
    # 118:RF-49 (usuario, 2026-12-15: «¿los datasets están limpios y sirven para aprender?»): de las 917 obras de la
    # base, 465 eran programas de inversión del PIDE sin acción de red, 111 tipos que el entorno aún no tiene (SET y
    # alimentador nuevos) y 348 repetidas; con ellas el agente aprendía de ejemplos sin acción o contados dos veces.
    out, vistos = [], set()
    cuenta_fuera = {FUERA_PROGRAMA: 0, FUERA_SIN_ACCION: 0, FUERA_REPETIDA: 0}
    por_tipo: dict[str, int] = {}
    for e in ejemplos:
        # La cartera del PIT es de transmisión: no tiene acciones del entorno de distribución y se exporta aparte
        # (118:RF-42); el filtro por acción es solo para la de distribución.
        if e['accion_indice'] is None and e.get('entregable') not in ENTREGABLES_DE_TRANSMISION:
            motivo = FUERA_PROGRAMA if e['tipo'] is None else FUERA_SIN_ACCION
            cuenta_fuera[motivo] += 1
            if e['tipo'] is not None:
                por_tipo[e['tipo']] = por_tipo.get(e['tipo'], 0) + 1
            continue
        clave = _j({k: v for k, v in e.items() if k != 'peso'})
        if clave in vistos:
            cuenta_fuera[FUERA_REPETIDA] += 1
            continue
        vistos.add(clave)
        out.append(e)
    if fuera is not None:
        fuera.update({'motivos': cuenta_fuera, 'tipos_sin_accion': dict(sorted(por_tipo.items())),
                      'entran': len(out), 'leidas': len(ejemplos)})
    return out


def exportar_para_colab(destino: Path, ruta: Path | None = None, *,
                        entregables: Iterable[str] = ENTREGABLES_DE_DISTRIBUCION) -> dict[str, Path]:
    """118:RF-45: la carpeta que se sube a Colab con los demás del MADRL (113): ``parametros_catalogo.json`` (para
    ``ParametrosObras``), ``prior_acciones.json`` y ``ejemplos.jsonl``, con el contrato de acciones en cada uno."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    ents = tuple(entregables)
    piezas = {'parametros_catalogo.json': parametros_del_entorno(ruta=ruta),
              'prior_acciones.json': prior_de_acciones(ruta, entregables=ents)}
    rutas = {}
    for nombre, datos in piezas.items():
        rutas[nombre] = destino / nombre
        _atomico(rutas[nombre], json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True))
    rutas['ejemplos.jsonl'] = destino / 'ejemplos.jsonl'
    fuera: dict[str, Any] = {}
    _atomico(rutas['ejemplos.jsonl'], ''.join(_j(e) + '\n' for e in dataset_madrl(ruta, entregables=ents, fuera=fuera)))
    # 118:RF-49: lo que entra y lo que no, con su motivo, junto al dataset: Colab y la puerta local lo leen igual.
    rutas['resumen.json'] = destino / 'resumen.json'
    _atomico(rutas['resumen.json'], json.dumps({'contrato': CONTRATO_ACCIONES, **fuera}, ensure_ascii=False, indent=1,
                                               sort_keys=True))
    return rutas


def _atomico(ruta: Path, texto: str) -> None:
    tmp = ruta.with_suffix(ruta.suffix + '.tmp')
    tmp.write_text(texto, encoding='utf-8')
    tmp.replace(ruta)


# ----------------------------------------------------------------------------------------------- la única vía
def preparar(tipos_leidos: Iterable[Mapping[str, Any]], bancos_kvar: Mapping[float, float] | None,
             costos: Mapping[str, Mapping[str, Any]], *, proyecto: str = '', empresa: str = '',
             ruta: Path | None = None) -> dict[str, Any]:
    """118:RF-47, RF-48: la única vía por la que la escalera, el oráculo, la troncal nueva, la evaluación de conexión y
    los agentes de obras toman sus candidatas. Usuario (2026-12-15): «el oráculo se debe conectar a la base de datos a
    través de un solo código» y «ahora solo debe trabajar con la base de datos».

    Primero guarda en la base lo que leyó la corrida (los tipos de ``obras_pf.py --bibliotecas``, los bancos del perfil
    y los costos de ``escalera_optima.costos_de_alternativas``); después devuelve lo que el oráculo usa:

    - los tipos que la base tiene: los de la corrida (están en su proyecto o en su biblioteca y ``obras_pf`` los usa sin
      copiarlos) y los conductores y reguladores de otros sistemas, con su proyecto de origen, que ``obras_pf`` copia sin
      activarlo (RF-89 a RF-91). Un tipo sin datos eléctricos no entra en la base ni en la búsqueda;
    - los bancos del perfil vigente, ya guardados: el perfil es la declaración de la empresa, y un módulo que quitó no
      vuelve de una corrida anterior (098: ``test_memo_no_reintroduce_bancos_de_un_perfil_anterior``);
    - los costos de la corrida, y donde la corrida solo tiene una referencia «por confirmar», el último costo firme de la
      base de la misma empresa (un libro CAPEX o el SICODI de otra corrida). Sin empresa no se completa nada: no se
      sabría de quién es el costo ni en qué moneda.
    """
    tipos_leidos = [dict(t) for t in tipos_leidos]
    # Los firmes se leen antes de guardar la corrida: la referencia «por confirmar» que trae esta corrida sería la
    # última de la base y taparía el costo firme que la completa.
    firmes = ({a: c for a, c in costos_vigentes(ruta, empresa).items()
               if 'por confirmar' not in str(c.get('fuente') or '')} if empresa else {})
    prep = desde_la_preparacion(tipos_leidos, bancos_kvar, costos, proyecto=proyecto, empresa=empresa)
    ampliar(prep, ruta)
    with closing(_abrir(ruta)) as con:
        en_la_base = {(str(n).lower(), 'TypLne') for (n,) in con.execute('SELECT nombre FROM conductores')}
        en_la_base |= {(str(n).lower(), 'TypVoltreg') for (n,) in con.execute('SELECT nombre FROM reguladores')}
        regs = con.execute('SELECT nombre, kv, datos, proyecto FROM reguladores').fetchall()
    propios = [t for t in tipos_leidos if (str(t.get('nombre')).lower(), t.get('clase')) in en_la_base
               or t.get('clase') not in ('TypLne', 'TypVoltreg')]
    vistos = {(str(t.get('nombre')).lower(), t.get('clase')) for t in propios}
    de_la_base = [{'nombre': c['nombre'], 'clase': 'TypLne', 'origen': 'otro', 'proyecto': c['proyecto'] or '',
                   'datos': {'uline': c['kv'], 'sline': c['inom_ka'], 'rline': c['r_ohm_km'], 'xline': c['x_ohm_km']},
                   'catalogo': True}
                  for c in conductores(ruta=ruta) if (c['nombre'].lower(), 'TypLne') not in vistos and c['proyecto']]
    de_la_base += [{'nombre': n, 'clase': 'TypVoltreg', 'origen': 'otro', 'proyecto': pr or '',
                    'datos': json.loads(d or '{}'), 'catalogo': True}
                   for n, kv, d, pr in regs if (str(n).lower(), 'TypVoltreg') not in vistos and pr]
    salida = {a: dict(c) for a, c in (costos or {}).items()}
    for a, c in firmes.items():
        propia = salida.get(a) or {}
        if not propia.get('costo_unitario') or 'por confirmar' in str(propia.get('origen') or ''):
            salida[a] = {'costo_unitario': c['costo_unitario'], 'unidad': c['unidad'],
                         'origen': f"base de obras ({c['fuente']}, {c['alta']})"}
    return {'tipos': propios + de_la_base,
            'bancos_kvar': dict(bancos_kvar) if bancos_kvar else None,
            'costos': salida}


def bancos_de_la_base(bancos_kvar: Mapping[float, float] | None, *, empresa: str = '',
                      ruta: Path | None = None) -> dict[float, float] | None:
    """118:RF-47, RF-48: el módulo de banco de cada tensión (kvar) para los agentes de obras: el del perfil se guarda en
    la base y se usa el de la base de esa empresa."""
    return preparar([], bancos_kvar, {}, empresa=empresa, ruta=ruta)['bancos_kvar']


def costos_de_la_base(capex: Mapping[str, Mapping[str, Any]], p: Any,
                      oficiales: Mapping[str, Mapping[str, Any]] | None = None, *, empresa: str = '',
                      ruta: Path | None = None) -> dict[str, dict[str, Any]]:
    """118:RF-47, RF-48: los costos de la troncal nueva y de los agentes de obras: la misma cadena de la escalera
    (``escalera_optima.costos_de_alternativas``), guardada en la base y completada por :func:`preparar`."""
    return preparar([], None, eo.costos_de_alternativas(capex, p, oficiales), empresa=empresa, ruta=ruta)['costos']

def empresa_del_perfil(perfil: Mapping[str, Any]) -> str:
    """La empresa con la que se guardan y se leen costos y bancos: la del perfil o la del perfil del que hereda."""
    return str(perfil.get('empresa') or perfil.get('perfil') or '')

def preparar_escalera(tipos_leidos: Iterable[Mapping[str, Any]], bancos_kvar: Mapping[float, float] | None,
                      capex: Mapping[str, Mapping[str, Any]], p: Any,
                      oficiales: Mapping[str, Mapping[str, Any]] | None = None, *, proyecto: str = '',
                      empresa: str = '', ruta: Path | None = None) -> dict[str, Any]:
    """118:RF-47, RF-48: la preparación de la escalera y del oráculo de «Con proyecto»: los costos de la cadena de
    ``escalera_optima.costos_de_alternativas`` y lo que leyó la corrida pasan por :func:`preparar`, y vuelve solo lo de
    la base."""
    return preparar(tipos_leidos, bancos_kvar, eo.costos_de_alternativas(capex, p, oficiales), proyecto=proyecto,
                    empresa=empresa, ruta=ruta)

def _huella_obra(o: Mapping[str, Any]) -> str:
    return json.dumps(o, sort_keys=True, ensure_ascii=False, default=str)


def familias_desde_variantes(variantes_de: Mapping[str, Iterable[Any]], obras_por_alimentador: Mapping[str, Iterable[Any]],
                             costo: Any, *, con_set_nueva: bool = False) -> list[Any]:
    """118:RF-7, RF-15, RF-44, RF-48: los genes de la búsqueda global en el flujo real, desde las variantes de la escalera
    (``escalera_optima.variantes``, armadas con los tipos de la base) que pertenecen a una sola familia de las que pide
    el diagnóstico de ese alimentador; las combinaciones las hace el genético. ``costo(alimentador, variante)`` da el
    costo anual (``None``: no se ofrece). Las transferencias de la escalera ya van en un punto de maniobra (098:RF-11)."""
    from . import busqueda_global_obras as bg

    familias = []
    for alim in sorted(variantes_de):
        pedidas = {getattr(o, 'familia', None): o for o in obras_por_alimentador.get(alim) or ()}
        por_familia: dict[str, list[Any]] = {}
        for v in variantes_de[alim]:
            if getattr(v, 'solo_evidencia', False) or not v.obras:
                continue
            fams = {FAMILIA_DE_TIPO.get(tipo_de_obra(o) or '') for o in v.obras}
            if len(fams) != 1 or None in fams:
                continue
            fam = next(iter(fams))
            if fam not in pedidas or (fam == FAMILIA_DE_TIPO['set_nueva'] and not con_set_nueva):
                continue
            c = costo(alim, v)
            if c is None:
                continue
            tramos = tuple(e for o in v.obras for e in elementos_de(o))
            por_familia.setdefault(fam, []).append(bg.Candidata(
                v.nombre, float(c), tuple(v.obras), tramos=tramos,
                en_maniobra=True if fam in ('transferencia', 'traslado') else None))
        for fam in sorted(por_familia, key=lambda x: ORDEN_ESCALERA.index(TIPO_DE_FAMILIA[x])):
            cands = tuple(sorted(por_familia[fam], key=lambda c: (c.costo_anual, c.nombre)))
            familias.append(bg.Familia(alim, fam, cands))
    return familias


def genes_de_la_elegida(familias: Iterable[Any], elegidas: Mapping[str, Any]) -> list[int]:
    """118:RF-15: la elegida del oráculo de cada alimentador como individuo de la población: por gen, la candidata cuyas
    obras están todas en la elegida (la de más obras si hay varias); 0 si ninguna."""
    familias = list(familias)
    out = []
    for f in familias:
        v = elegidas.get(f.alimentador)
        suyas = {_huella_obra(o) for o in (getattr(v, 'obras', None) or [])}
        mejor, n = 0, 0
        for i, c in enumerate(f.candidatas, 1):
            hs = {_huella_obra(o) for o in c.obras}
            if hs and hs <= suyas and len(hs) > n:
                mejor, n = i, len(hs)
        out.append(mejor)
    return out

def medidas_en_digsilent(variantes: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """118:RF-37: en qué sistema y alimentador se midió cada variante de obras y con qué resultado, desde las filas de
    ``variantes_medidas.jsonl``; una fila por variante medida."""
    filas = []
    for v in variantes:
        r, d = v.get('rasgos') or {}, v.get('digsilent') or {}
        filas.append({'sistema': v.get('sistema'), 'alimentador': str(v.get('grupo') or '').rpartition('/')[2],
                      'fecha': v.get('fecha'), 'bancos': r.get('bancos'), 'km_seccion': r.get('km_seccion'),
                      'km_terna': r.get('km_terna'), 'reguladores': r.get('reguladores'),
                      'costo_anual': r.get('costo_anual'), 'cumple': bool(v.get('cumple')),
                      'elegida': bool(v.get('elegida')), 'u_min_mt': d.get('u_min_mt'), 'u_max_mt': d.get('u_max_mt'),
                      'carga_max_pct': d.get('carga_max_pct'), 'fraccion_sorteos': d.get('fraccion'),
                      'motivo': ', '.join(v.get('motivo_digsilent') or []), 'version_oraculo': v.get('version_oraculo')})
    return filas


def exportar_excel(destino: Path, ruta: Path | None = None, *, variantes: Iterable[Mapping[str, Any]] = ()) -> Path:
    """118:RF-37: el catálogo como libro Excel, una hoja por tabla: tipos de obra, conductores, obras posibles por tipo,
    aplicadas (con lo medido en DIgSILENT) y cartera del PIDE y del PIT; con ``variantes``, otra con todas las medidas en
    DIgSILENT (:func:`medidas_en_digsilent`). Lo usan la web y ``tools/catalogo_obras.py``."""
    from openpyxl import Workbook

    libro = Workbook()
    libro.remove(libro.active)
    hojas = (('Tipos de obra', tipos_de_obra(ruta)), ('Conductores', conductores(ruta=ruta)),
             ('Obras posibles', [o for t in ORDEN_ESCALERA for o in candidatas(t, ruta=ruta)]),
             ('Aplicadas', aplicadas(ruta=ruta)), ('Cartera', cartera(ruta=ruta)),
             ('Medidas en DIgSILENT', medidas_en_digsilent(variantes)))
    for nombre, filas in hojas:
        hoja = libro.create_sheet(nombre)
        columnas = list(dict.fromkeys(k for f in filas for k in f)) or ['(vacía)']
        hoja.append(columnas)
        for f in filas:
            hoja.append([json.dumps(f.get(c), ensure_ascii=False, default=str) if isinstance(f.get(c), (dict, list, tuple))
                         else f.get(c) for c in columnas])
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro.save(destino)
    return destino