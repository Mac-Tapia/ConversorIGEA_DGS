"""El expediente VNR-GIS completo para el estudio VNR (spec 108, RF-71 a RF-74): la base de la red y la de parámetros,
cada elemento de su tabla, sin pasar por el modelo que se arma para DIgSILENT.

Por qué aparte de ``sqlserver_vnr.leer_datos`` (orden del usuario del 2026-12-06: «el estudio de VNR se debe hacer con
las redes de VNR-GIS … con el expediente completo»): la carga para el simulador lee solo la red MT (``leer_datos`` sin
``con_bt``), convierte cada SED en una carga sin su código VNR, no lee ``Estructura``, ni el alumbrado, ni los
suministros, y de la base de parámetros toma solo ``cfgCodigoSecundario`` y ``cfgTablaCodigo``. Un estudio VNR hecho con
eso dio, en el espacio de prueba, 0 tramos BT, 0 SED y «N203506: no es un código de red del Anexo 2», aunque el
expediente trae los 137 mil tramos BT, las 7 mil SED, las 150 mil estructuras y el código N203506 en
``admCodigosNorma`` (neutro subterráneo 1x35 mm2).

Las tablas se buscan por sus campos, como en ``sqlserver_vnr`` (RF-7 de la spec 023): los nombres son los del modelo de
VNR-GIS, iguales para toda concesionaria. Se prueba con una base inventada mínima en SQLite con las mismas tablas.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

#: Filas que se piden al motor de cada vez: la base entera no se trae de golpe.
FILAS_POR_BLOQUE = 20_000

#: 108:RF-71: concepto → (campos obligatorios, campos opcionales) de la base de la red.
CAMPOS_RED: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    'sistema': (('CodSisElectrico', 'Nombre', 'CodSectorTipico'), ()),
    'salida_mt': (('CodSalidaMT', 'CodSisElectrico', 'CodTenNomi', 'EtiquetaSalida'), ()),
    # 108:RF-79: ``Propiedad`` (D de la distribuidora, T de terceros), opcional: VNR-GIS solo metra lo propio.
    'tramo_mt': (('CodTramoMT', 'CodSalidaMT', 'CodTenNomi', 'CodTipoRed', 'CodNorma', 'Longitud'),
                 ('CodNormaNeutro', 'EstadoVnr', 'Propiedad')),
    'vertice_mt': (('CodTramoMT', 'SecVertice', 'UTMEste', 'UTMNorte'), ()),
    'sed': (('CodSed', 'CodSalidaMT', 'CodTenNomi1', 'CodTenNomi2', 'PotInstalada', 'CodNorma'),
            ('MaxDemTotal', 'UTMEste', 'UTMNorte', 'EstadoVnr', 'EtiquetaCampo', 'Propiedad')),
    'salida_bt': (('CodSalidaBT', 'CodSed', 'CodTenNomi3', 'EtiquetaSalida'), ()),
    'tramo_bt': (('CodTramoBT', 'CodSalidaBT', 'CodTipoRed', 'CodNormaFase', 'Longitud'),
                 ('CodNormaAP', 'CodNormaNeutro', 'EstadoVnr', 'Propiedad')),
    'vertice_bt': (('CodTramoBT', 'SecVertice', 'UTMEste', 'UTMNorte'), ()),
    'estructura': (('CodEstructura', 'CodTramoMT', 'CodTramoBT', 'CodNorma'),
                   ('CodMaterial', 'EstadoVnr', 'UTMEste', 'UTMNorte', 'Propiedad')),
    'equipo_mt': (('CodEqp', 'CodTramoMT', 'CodSed', 'CodTipoEquipoProteccion', 'CodNorma'), ('EstadoVnr', 'Propiedad')),
    'luminaria': (('CodLuminaria', 'CodTramoBT', 'CodNorma'), ('EstadoVnr', 'Propiedad')),
    'control_ap': (('CodEqpControlAP', 'CodSalidaBT', 'CodNorma'), ('EstadoVnr', 'Propiedad')),
    'suministro': (('CodSuministro', 'CodPtoConexion', 'CodTipoSuministro', 'CodNorma'), ('CodSed', 'EstadoVnr')),
    # El metrado que el propio VNR-GIS consolidó: solo para cotejar lo que lee el conversor (108:RF-73).
    'metrado_vnrgis': (('CodMetrado', 'CodSubComponente', 'CodNorma', 'CodTenNomi', 'Cantidad'), ('EstadoVnr',)),
}

#: 108:RF-72: concepto → campos de la base de parámetros: los códigos VNR con su subcomponente y descripción, los
#: subcomponentes con su unidad, y los costos aprobados que trae el propio expediente.
CAMPOS_PARAM: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    'codigo_norma': (('correlativoNorma', 'CodSecundario', 'CodSubComponente', 'CodNorma', 'Descripcion'), ()),
    'subcomponente': (('CodSubComponente', 'CodComponente', 'Descripcion', 'UndMetrado'), ()),
    'costo_aprobado': (('CodSetCosto', 'CodSectorTipico', 'CorrelativoNorma', 'CodTenNomi', 'CostoTotal'), ()),
}

#: La clave de la fila de cada concepto: la traza de cada elemento a su tabla y fila del ``.bak``.
CLAVE = {'sistema': 'CodSisElectrico', 'salida_mt': 'CodSalidaMT', 'tramo_mt': 'CodTramoMT', 'sed': 'CodSed',
         'salida_bt': 'CodSalidaBT', 'tramo_bt': 'CodTramoBT', 'estructura': 'CodEstructura', 'equipo_mt': 'CodEqp',
         'luminaria': 'CodLuminaria', 'control_ap': 'CodEqpControlAP', 'suministro': 'CodSuministro'}


@dataclass
class ExpedienteVnr:
    """Las filas del expediente por concepto, ya limpias (textos sin relleno, números como float)."""

    filas: dict[str, list[dict]] = field(default_factory=dict)
    #: concepto → tabla de la que salió (de la red o de parámetros).
    tablas: dict[str, str] = field(default_factory=dict)
    #: 108:RF-73: las tablas de cada base con sus filas, y las que el estudio no lee.
    tablas_red: dict[str, int] = field(default_factory=dict)
    tablas_param: dict[str, int] = field(default_factory=dict)
    ilegibles: list[dict] = field(default_factory=list)
    base_red: str = ''
    base_parametros: str = ''
    #: 108:RF-75: la vía por la que se leyó («instancia», «localdb» o «sqlite») y la huella del ``.bak`` de la red.
    via: str = ''
    huella_bak: str = ''

    def no_leidas(self) -> dict[str, list[str]]:
        usadas = set(self.tablas.values())
        return {'red': sorted(t for t, n in self.tablas_red.items() if n and t not in usadas),
                'parametros': sorted(t for t, n in self.tablas_param.items() if n and t not in usadas)}


def _limpio(v):
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, Decimal):
        return float(v)
    return v


def columnas(cn) -> dict[str, set[str]]:
    """Tabla → columnas: ``INFORMATION_SCHEMA`` en SQL Server; el catálogo de SQLite en la base inventada."""
    if isinstance(cn, sqlite3.Connection):
        out: dict[str, set[str]] = {}
        for (t,) in cn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            out[t] = {r[1] for r in cn.execute(f'PRAGMA table_info([{t}])').fetchall()}
        return out
    cur = cn.cursor()
    cur.execute('SELECT TABLE_NAME, COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS')
    out = defaultdict(set)
    for tabla, col in cur.fetchall():
        out[tabla].add(col)
    return dict(out)


def _cuentas(cn, tablas: Sequence[str]) -> dict[str, int]:
    salida = {}
    for t in tablas:
        try:
            cur = cn.cursor()
            cur.execute(f'SELECT COUNT(*) FROM [{t}]')
            salida[t] = int(cur.fetchone()[0])
        except Exception:  # noqa: BLE001 - una vista rota se cuenta como ilegible más abajo
            salida[t] = 0
    return salida


def tablas_por_campos(cols: Mapping[str, set[str]],
                      campos: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]],
                      filas: Mapping[str, int] | None = None) -> dict[str, str]:
    """Concepto → la tabla con todos sus campos obligatorios; con varias, la que tiene filas, luego la de menos
    columnas y, a igualdad, la de nombre menor (la base trae copias «Ada», «_Back» y de reportes con los mismos
    campos). Caso real (2026-12-07): ``Consolida_vnrMetradoAdaIE``, vacía y con menos columnas, tapaba las 69 921 filas
    de ``vnrMetradoPreIE`` y el cotejo del metrado (108:RF-73) salía sin VNR-GIS."""
    norm = {t: {c.casefold() for c in cs} for t, cs in cols.items()}
    vacia = (lambda t: 0) if filas is None else (lambda t: 0 if filas.get(t, 0) > 0 else 1)
    out = {}
    for concepto, (oblig, _) in campos.items():
        cand = sorted((vacia(t), len(cs), t) for t, cs in norm.items() if all(c.casefold() in cs for c in oblig))
        if cand:
            out[concepto] = cand[0][-1]
    return out


def _filas(cn, tabla: str, campos: Sequence[str], ilegibles: list[dict]) -> Iterator[dict]:
    try:
        cur = cn.cursor()
        cur.execute('SELECT ' + ', '.join(f'[{c}]' for c in campos) + f' FROM [{tabla}]')
    except Exception as exc:  # noqa: BLE001 - se anota y se sigue con lo que trae el expediente
        ilegibles.append({'tabla': tabla, 'motivo': str(exc)[:300]})
        return
    while True:
        bloque = cur.fetchmany(FILAS_POR_BLOQUE)
        if not bloque:
            return
        for fila in bloque:
            yield {c: _limpio(v) for c, v in zip(campos, fila)}


def _leer_base(cn, campos: Mapping, exp: ExpedienteVnr) -> dict[str, int]:
    cols = columnas(cn)
    cuentas = _cuentas(cn, sorted(cols))
    elegidas = tablas_por_campos(cols, campos, cuentas)
    for concepto, tabla in elegidas.items():
        oblig, opc = campos[concepto]
        presentes = {c.casefold() for c in cols[tabla]}
        pedidos = [*oblig, *(c for c in opc if c.casefold() in presentes)]
        exp.filas[concepto] = list(_filas(cn, tabla, pedidos, exp.ilegibles))
        exp.tablas[concepto] = tabla
    return cuentas


def leer_expediente(cn_red, cn_param=None, *, base_red: str = '', base_parametros: str = '') -> ExpedienteVnr:
    """108:RF-71, RF-72: todas las tablas del expediente que el estudio VNR necesita, de las dos bases. Sin la base de
    parámetros, el expediente queda sin ``codigo_norma`` y el estudio lo dice como hueco (no se supone nada)."""
    exp = ExpedienteVnr(base_red=base_red, base_parametros=base_parametros)
    exp.tablas_red = _leer_base(cn_red, CAMPOS_RED, exp)
    if cn_param is not None:
        exp.tablas_param = _leer_base(cn_param, CAMPOS_PARAM, exp)
    return exp


# --------------------------------------------------------------------------- 108:RF-75: dos vías para leer un .bak
#: Las vías, en el orden en que se prueban: la instancia de SQL Server configurada, SQL Server Express LocalDB (el
#: mismo motor sin servicio: arranca en el proceso del usuario y restaura igual, ver la nota de abajo) y la copia
#: abierta en SQLite que dejó una lectura anterior, con la huella del ``.bak`` del que salió.
VIAS = ('instancia', 'localdb', 'sqlite')
SERVIDOR_LOCALDB = r'(localdb)\MSSQLLocalDB'
#: Lo que falta para la segunda vía si no hay ninguna: se dice, no se instala solo (orden del 2026-12-06).
PASO_LOCALDB = ('instale SQL Server Express LocalDB del instalador oficial de Microsoft (SqlLocalDB.msi, «SQL Server '
                'Express LocalDB», learn.microsoft.com/sql/database-engine/configure-windows/sql-server-express-localdb)'
                ' o lea el expediente una vez con la instancia para dejar su copia abierta en SQLite')
TABLA_META = '_csg_expediente'


class SinViaDeLectura(RuntimeError):
    """Ninguna vía puede leer el ``.bak``: ni la instancia, ni LocalDB, ni una copia en SQLite de la misma huella."""


def _tipo_sqlite(v) -> str:
    if isinstance(v, bool) or isinstance(v, int):
        return 'INTEGER'
    if isinstance(v, float):
        return 'REAL'
    return 'TEXT'


def exportar_a_sqlite(cn, destino, *, huella_bak: str, campos: Mapping | None = None) -> dict[str, int]:
    """108:RF-75: la copia abierta del expediente: cada tabla que lee el estudio, con todas sus columnas y filas, en un
    SQLite, y en ``_csg_expediente`` la huella del ``.bak`` y la lista de todas sus tablas con sus filas (para que el
    diagnóstico diga lo mismo que con el motor). Las tablas que el estudio no lee no se copian: es lo que hace que la
    copia de una base de 781 MB quepa en unos cientos de MB."""
    from pathlib import Path

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix('.parcial')
    temporal.unlink(missing_ok=True)
    cols = columnas(cn)
    elegidas = sorted(set(tablas_por_campos(cols, campos or {**CAMPOS_RED, **CAMPOS_PARAM}).values()))
    cuentas = _cuentas(cn, sorted(cols))
    out = sqlite3.connect(temporal)
    try:
        for tabla in elegidas:
            nombres = sorted(cols[tabla])
            filas = _filas(cn, tabla, nombres, [])
            primera = next(filas, None)
            tipos = [_tipo_sqlite(primera.get(c)) if primera else 'TEXT' for c in nombres]
            out.execute(f'CREATE TABLE [{tabla}] (' + ', '.join(f'[{c}] {t}' for c, t in zip(nombres, tipos)) + ')')
            marcas = ', '.join('?' * len(nombres))
            lote = [] if primera is None else [tuple(primera[c] for c in nombres)]
            for f in filas:
                lote.append(tuple(f[c] for c in nombres))
                if len(lote) >= FILAS_POR_BLOQUE:
                    out.executemany(f'INSERT INTO [{tabla}] VALUES ({marcas})', lote)
                    lote.clear()
            if lote:
                out.executemany(f'INSERT INTO [{tabla}] VALUES ({marcas})', lote)
        out.execute(f'CREATE TABLE [{TABLA_META}] (clave TEXT, valor TEXT, filas INTEGER)')
        out.execute(f'INSERT INTO [{TABLA_META}] VALUES (?, ?, NULL)', ('huella_bak', huella_bak))
        out.executemany(f'INSERT INTO [{TABLA_META}] VALUES (?, ?, ?)',
                        [('tabla', t, n) for t, n in sorted(cuentas.items())])
        out.commit()
    finally:
        out.close()
    temporal.replace(destino)
    return cuentas


def huella_de_sqlite(ruta) -> str | None:
    """La huella del ``.bak`` del que salió la copia abierta; ``None`` si no es una copia del expediente."""
    try:
        cn = sqlite3.connect(f'file:{ruta}?mode=ro', uri=True)
    except sqlite3.Error:
        return None
    try:
        fila = cn.execute(f"SELECT valor FROM [{TABLA_META}] WHERE clave = 'huella_bak'").fetchone()
        return fila[0] if fila else None
    except sqlite3.Error:
        return None
    finally:
        cn.close()


def _cuentas_sqlite(cn: sqlite3.Connection) -> dict[str, int] | None:
    try:
        return {t: int(n) for t, n in cn.execute(f"SELECT valor, filas FROM [{TABLA_META}] WHERE clave = 'tabla'")}
    except sqlite3.Error:
        return None


def _con_motor(servidor: str, bak, param_bak, conectar, restaurar):
    base_red = restaurar(bak, servidor=servidor)
    base_param = restaurar(param_bak, servidor=servidor) if param_bak else ''
    return conectar(servidor, base_red), (conectar(servidor, base_param) if base_param else None), base_red, base_param


def cargar_expediente(bak, *, param_bak=None, servidor: str | None = None, carpeta_abierta=None,
                      exportar: bool = True, vias: Sequence[str] = VIAS) -> ExpedienteVnr:
    """108:RF-71, RF-75: el expediente leído por la primera vía disponible (``VIAS``) y la vía usada en ``exp.via``.

    Con un motor (la instancia o LocalDB), la copia de la red y la de parámetros se restauran con su huella en el nombre
    (spec 023) y, si se da ``carpeta_abierta``, se dejan también en SQLite (``red_<huella16>.sqlite`` y
    ``parametros_<huella16>.sqlite``) para leerlas después sin motor. Sin motor, se lee esa copia si su huella es la del
    ``.bak``. Un ``.bak`` nunca es una limitación: si no hay ninguna vía, se dice qué instalar (``PASO_LOCALDB``)."""
    from pathlib import Path

    from .sqlserver_vnr import (SERVIDOR, MotorSqlNoDisponible, conectar, copia_de_parametros, huella as huella_fichero,
                                restaurar)

    bak = Path(bak)
    param_bak = Path(param_bak) if param_bak else copia_de_parametros(bak, [bak.parent])
    h_red = huella_fichero(bak)
    h_param = huella_fichero(param_bak) if param_bak else ''
    carpeta = Path(carpeta_abierta) if carpeta_abierta else None
    abiertas = ((carpeta / f'red_{h_red[:16]}.sqlite') if carpeta else None,
                (carpeta / f'parametros_{h_param[:16]}.sqlite') if carpeta and h_param else None)
    fallos = []
    for via in vias:
        if via in ('instancia', 'localdb'):
            servidor_via = (servidor or SERVIDOR) if via == 'instancia' else SERVIDOR_LOCALDB
            try:
                cn_red, cn_param, base_red, base_param = _con_motor(servidor_via, bak, param_bak, conectar, restaurar)
            except (MotorSqlNoDisponible, OSError) as exc:
                fallos.append(f'{via}: {str(exc)[:200]}')
                continue
            try:
                exp = leer_expediente(cn_red, cn_param, base_red=base_red, base_parametros=base_param or '')
                if exportar and abiertas[0] is not None:
                    exportar_a_sqlite(cn_red, abiertas[0], huella_bak=h_red, campos=CAMPOS_RED)
                    if cn_param is not None and abiertas[1] is not None:
                        exportar_a_sqlite(cn_param, abiertas[1], huella_bak=h_param, campos=CAMPOS_PARAM)
            finally:
                cn_red.close()
                if cn_param is not None:
                    cn_param.close()
            exp.via = via
            exp.huella_bak = h_red
            return exp
        if via == 'sqlite':
            red, param = abiertas
            if red is None or not red.is_file() or huella_de_sqlite(red) != h_red:
                fallos.append('sqlite: no hay copia abierta con la huella de este .bak')
                continue
            exp = leer_sqlite(red, param if param is not None and param.is_file()
                              and huella_de_sqlite(param) == h_param else None)
            exp.huella_bak = h_red
            return exp
    raise SinViaDeLectura(f'No se pudo leer {bak.name} por ninguna vía ({"; ".join(fallos)}): {PASO_LOCALDB}.')


def leer_de_bases(servidor: str, base_red: str, base_parametros: str | None, *, bak, param_bak=None,
                  carpeta_abierta=None, via: str = 'instancia') -> ExpedienteVnr:
    """108:RF-71, RF-75: el expediente de dos bases ya restauradas (las de la carga para el simulador, spec 023): no se
    restaura dos veces. Con ``carpeta_abierta``, deja también su copia abierta en SQLite con la huella de cada ``.bak``,
    con los mismos nombres que busca :func:`cargar_expediente`."""
    from pathlib import Path

    from .sqlserver_vnr import conectar, copia_de_parametros, huella as huella_fichero

    bak = Path(bak)
    param_bak = Path(param_bak) if param_bak else copia_de_parametros(bak, [bak.parent])
    h_red = huella_fichero(bak)
    h_param = huella_fichero(param_bak) if param_bak else ''
    cn_red = conectar(servidor, base_red)
    cn_param = conectar(servidor, base_parametros) if base_parametros else None
    try:
        exp = leer_expediente(cn_red, cn_param, base_red=base_red, base_parametros=base_parametros or '')
        if carpeta_abierta is not None:
            carpeta = Path(carpeta_abierta)
            exportar_a_sqlite(cn_red, carpeta / f'red_{h_red[:16]}.sqlite', huella_bak=h_red, campos=CAMPOS_RED)
            if cn_param is not None and h_param:
                exportar_a_sqlite(cn_param, carpeta / f'parametros_{h_param[:16]}.sqlite', huella_bak=h_param,
                                  campos=CAMPOS_PARAM)
    finally:
        cn_red.close()
        if cn_param is not None:
            cn_param.close()
    exp.via, exp.huella_bak = via, h_red
    return exp


def leer_sqlite(red, param=None) -> ExpedienteVnr:
    """108:RF-75: el expediente desde su copia abierta, con la misma salida que con el motor (las mismas tablas, filas
    y cuentas de tablas). Solo lectura."""
    cn_red = sqlite3.connect(f'file:{red}?mode=ro', uri=True)
    cn_param = sqlite3.connect(f'file:{param}?mode=ro', uri=True) if param else None
    try:
        exp = leer_expediente(cn_red, cn_param, base_red=str(red), base_parametros=str(param or ''))
        exp.tablas_red = _cuentas_sqlite(cn_red) or exp.tablas_red
        if cn_param is not None:
            exp.tablas_param = _cuentas_sqlite(cn_param) or exp.tablas_param
        exp.tablas_red.pop(TABLA_META, None)
        exp.tablas_param.pop(TABLA_META, None)
        exp.via = 'sqlite'
        return exp
    finally:
        cn_red.close()
        if cn_param is not None:
            cn_param.close()
