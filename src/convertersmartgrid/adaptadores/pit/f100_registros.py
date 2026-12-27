"""«Registros» del F-100 desde los medidores de cabecera, por barra de SET (spec 107, RF-228, RF-231 a RF-233).

Por qué. La hoja «Registros» del F-100 es la medición de cada barra de media tensión de las SET del área, cada 15
minutos y en energía: kWh y kVARh de cada intervalo. El F-100 de la modificación 2025 del área de referencia la trae
así: la barra de 10 kV de una SET con el medidor de su transformador lleva, intervalo a intervalo, kW × 0,25 de ese
medidor (7 210 kW a las 00:15 del 1 de enero son 1 802,5 kWh). Una barra sin medidor propio es la suma de sus
alimentadores, si todos tienen medida; si falta alguno, no se escala la parte que sí hay: queda como hueco.

Cómo se sabe qué medidor va a cada columna, sin nombres en el código:
  - la cabecera de la columna dice la SET y la barra («<SET> | Barra 10kV | kWh»); la SET se busca en la estructura de
    la empresa (nombre, código o siglas) y la tensión sale del rótulo de la barra;
  - el libro «medidor por alimentador» dice qué medidores son de barra (con su SET y su tensión) y cuáles de cada
    alimentador; la estructura (la red convertida) dice la SET de cada alimentador;
  - una SET con una sola columna de esa tensión toma todos sus medidores de barra (los transformadores se suman); si
    tiene varias columnas de la misma tensión (dos barras de 10 kV), el formato no dice cuál es de cada transformador:
    el operador lo declara una vez en los ajustes del F-100 (``registros``: letra de columna → medidores) y lo que
    queda sin declarar se deduce solo si queda un único par. Nada se adivina: lo que no se puede casar es un hueco con
    los candidatos en su motivo.

La comprobación medidor contra suma usa la regla de balance de la calibración (039:RF-27, ``HOLGURA_BARRA``): un
alimentador, y la suma de los de una barra, no pueden medir más que la barra que los alimenta; con todos medidos,
la suma queda dentro de esa holgura.

Lectura con el lector común de la cabecera (``demanda_medida.Cabecera``, calamine): aplica las correcciones de los
medidores registradas y las reglas del perfil (039:RF-56), igual que la calibración.
"""
from __future__ import annotations

import re
import shutil
import tempfile
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from ...aplicacion import demanda_medida as dm
from ...dominio.estructura import clave
from ...dominio.pit import PitError
from . import formatos_plantilla as fp

_KV = re.compile(r'(\d+(?:[.,]\d+)?)\s*kv', re.IGNORECASE)
#: Horas de un intervalo de medida: la energía de un intervalo es la potencia media por su duración.
_HORA = timedelta(hours=1)


@dataclass
class ColumnaRegistros:
    """Una columna de energía de «Registros»: su barra y de dónde sale."""
    letra: str
    columna: int
    cabecera: str
    magnitud: str | None             # 'kw' (kWh) o 'kvar' (kVARh)
    set_texto: str
    barra_texto: str
    kv: float | None
    orden: int = 0                   # entre las columnas con la misma SET, barra y magnitud
    set_codigo: str | None = None
    medidores: list[str] = field(default_factory=list)
    alimentadores: list[str] = field(default_factory=list)
    origen: str = ''                 # declarada, medidor, deducida o alimentadores
    motivo: str = ''

    @property
    def barra(self) -> tuple[str, str, int]:
        return fp.normal(self.set_texto), fp.normal(self.barra_texto), self.orden


@dataclass(frozen=True)
class LibroMedidores:
    """El libro «medidor por alimentador»: medidores de barra y medidores y tensión de cada alimentador."""
    barras: tuple[dm.MedidorBarra, ...]
    alimentadores: Mapping[str, tuple[str, ...]]
    kv: Mapping[str, float]
    siglas: Mapping[str, str]


def partir_cabecera(cabecera: str) -> tuple[str | None, str, str, float | None]:
    """La magnitud, la SET, la barra y su tensión de una cabecera «<SET> | Barra 22.9kV | kWh»."""
    partes = [p.strip() for p in str(cabecera or '').split('|') if p.strip()]
    magnitud = None
    if partes:
        ultima = fp.normal(partes[-1]).replace(' ', '')
        if 'kvarh' in ultima:
            magnitud = 'kvar'
        elif 'kwh' in ultima:
            magnitud = 'kw'
    if magnitud:
        partes = partes[:-1]
    barra = next((p for p in partes if 'barra' in fp.normal(p)), '')
    kv = None
    if barra and (m := _KV.search(barra)):
        kv = float(m.group(1).replace(',', '.'))
    set_texto = ' '.join(p for p in partes if p != barra)
    return magnitud, set_texto, barra, kv


def _misma_tension(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= 0.05 * max(a, b)


def _set_de_cabecera(estructura: Any, texto: str) -> Any:
    """La SET de la cabecera por la estructura: código, siglas o nombre; o el nombre de una SET contenido en el texto
    como palabras enteras (el formato escribe «EL PEDREGAL» donde la estructura dice «Pedregal»). Entre varias, la de
    nombre más largo; sin ninguna, ``None``."""
    if estructura is None or not texto:
        return None
    directa = estructura.set_de_texto(texto)
    if directa is not None:
        return directa
    h = f' {fp.normal(texto)} '
    candidatas = [s for s in estructura.sets.values() if s.nombre and f' {fp.normal(s.nombre)} ' in h]
    if not candidatas:
        return None
    candidatas.sort(key=lambda s: len(fp.normal(s.nombre)), reverse=True)
    if len(candidatas) > 1 and len(fp.normal(candidatas[0].nombre)) == len(fp.normal(candidatas[1].nombre)):
        return None
    return candidatas[0]


def _celda(fila: Sequence[Any], i: int | None) -> Any:
    return fila[i] if i is not None and i < len(fila) else None


def leer_libro_medidores(ruta: Path | str) -> LibroMedidores:
    """El libro de medidores de la empresa, con el lector común: los de barra y, de cada alimentador, sus medidores, su
    tensión y su columna SET."""
    barras = tuple(dm.leer_medidores_de_barra(ruta, dm.ALIAS))
    libro = dm.abrir_libro(ruta)
    alimentadores: dict[str, list[str]] = {}
    kv: dict[str, float] = {}
    siglas: dict[str, str] = {}
    for hoja in libro.sheet_names:
        filas = dm.filas_de_hoja(libro, hoja)
        hallada = dm.buscar_cabecera(filas, ('alimentador', 'medidor', 'nivel', 'siglas'), dm.ALIAS,
                                     ('alimentador', 'medidor'))
        if hallada is None:
            continue
        i, cols = hallada
        for fila in filas[i + 1:]:
            codigo = dm.texto_de_celda(fila, cols['alimentador'])
            medidor = ' '.join(dm.texto_de_celda(fila, cols['medidor']).split())
            if not codigo or not medidor or 'barra' in dm.normalizar(codigo.split('/')[0]):
                continue
            nivel = dm.numero(_celda(fila, cols.get('nivel')))
            if nivel is None or nivel > dm.KV_MAX_MEDIA or medidor.upper().startswith('CT'):
                continue
            c = clave(codigo)
            alimentadores.setdefault(c, [])
            for m in dm.partir_medidores(medidor):
                if m not in alimentadores[c]:
                    alimentadores[c].append(m)
            kv.setdefault(c, float(nivel))
            siglas.setdefault(c, ' '.join(dm.texto_de_celda(fila, cols.get('siglas')).split()))
        break
    return LibroMedidores(barras, {k: tuple(v) for k, v in alimentadores.items()}, kv, siglas)


def columnas_de_registros(h: fp.Hoja) -> tuple[int | None, list[ColumnaRegistros]]:
    """La columna de la fecha y hora y las columnas de energía de la hoja, en su orden."""
    fecha = next((fp.numero(c.letra) for c in h.columnas_entrada if 'fecha' in fp.normal(c.cabecera)), None)
    salida: list[ColumnaRegistros] = []
    vistas: dict[tuple[str, str, str | None], int] = defaultdict(int)
    for c in h.columnas_entrada:
        n = fp.numero(c.letra)
        if n == fecha:
            continue
        magnitud, set_texto, barra, kv = partir_cabecera(c.cabecera)
        k = (fp.normal(set_texto), fp.normal(barra), magnitud)
        salida.append(ColumnaRegistros(c.letra, n, c.cabecera, magnitud, set_texto, barra, kv, vistas[k]))
        vistas[k] += 1
    return fecha, salida


def correspondencia(columnas: Sequence[ColumnaRegistros], estructura: Any, libro: LibroMedidores,
                    declaradas: Mapping[str, Sequence[str]] | None = None) -> list[ColumnaRegistros]:
    """Qué medidores (o qué alimentadores) dan cada columna. Ver el docstring del módulo."""
    declaradas = {str(k).upper(): [str(m).strip() for m in v if str(m).strip()] for k, v in (declaradas or {}).items()}
    # Medidores de barra por (SET, tensión) y transformador.
    trafos: dict[tuple[str, float], dict[str, list[str]]] = defaultdict(dict)
    for m in libro.barras:
        if m.central or m.kv is None or m.kv > dm.KV_MAX_MEDIA or m.alimentador:
            continue
        st = (estructura.set_de_texto(m.siglas) if m.siglas else None) or estructura.set_de_medidor(m.medidor)
        if st is None:
            continue
        t = dm.transformador_de(m.medidor, m.rotulo) or m.medidor
        trafos[(st.codigo, float(m.kv))].setdefault(t, []).append(m.medidor)
    # Alimentadores por (SET de la estructura, tensión del libro).
    alim: dict[tuple[str, float], list[str]] = defaultdict(list)
    for codigo, kv in libro.kv.items():
        st = estructura.set_de(codigo) or (estructura.set_de_texto(libro.siglas.get(codigo, ''))
                                           if libro.siglas.get(codigo) else None)
        if st is not None:
            alim[(st.codigo, kv)].append(codigo)

    def clave_de(codigo: str, kv: float) -> tuple[str, float] | None:
        return next((k for k in trafos if k[0] == codigo and _misma_tension(k[1], kv)), None)

    def alim_de(codigo: str, kv: float) -> list[str]:
        return sorted(a for k, v in alim.items() if k[0] == codigo and _misma_tension(k[1], kv) for a in v)

    for c in columnas:
        if c.magnitud is None:
            c.motivo = f'la columna «{c.cabecera}» no es de kWh ni de kVARh'
            continue
        if c.kv is None:
            c.motivo = f'la cabecera «{c.cabecera}» no dice la tensión de su barra'
            continue
        st = _set_de_cabecera(estructura, c.set_texto)
        if st is None:
            c.motivo = f'la SET «{c.set_texto}» no está en la estructura de la empresa'
            continue
        c.set_codigo = st.codigo
    # Las barras (una por SET, barra y orden; su kWh y su kVARh comparten medidores), agrupadas por SET y tensión.
    barras: dict[tuple[str, str, int], list[ColumnaRegistros]] = defaultdict(list)
    for c in columnas:
        if c.set_codigo:
            barras[c.barra].append(c)
    grupos: dict[tuple[str, float], list[tuple[str, str, int]]] = defaultdict(list)
    for b, cols in barras.items():
        k = (cols[0].set_codigo, cols[0].kv)
        if b not in grupos[k]:
            grupos[k].append(b)

    def poner(b: tuple[str, str, int], medidores: Sequence[str], alimentadores: Sequence[str], origen: str,
              motivo: str = '') -> None:
        for c in barras[b]:
            c.medidores, c.alimentadores, c.origen, c.motivo = list(medidores), list(alimentadores), origen, motivo

    for (codigo, kv), bs in grupos.items():
        k = clave_de(codigo, kv)
        del_grupo = dict(trafos.get(k, {})) if k else {}
        libres = list(bs)
        for b in bs:
            decl = next((declaradas[c.letra.upper()] for c in barras[b] if c.letra.upper() in declaradas), None)
            if decl is None:
                continue
            poner(b, decl, [], 'declarada')
            libres.remove(b)
            for t, ms in list(del_grupo.items()):
                if set(ms) & set(decl):
                    del del_grupo[t]
        if not libres:
            continue
        hubo_declaradas = len(libres) < len(bs)
        if len(libres) == 1:
            if del_grupo:
                poner(libres[0], [m for ms in del_grupo.values() for m in ms], [],
                      'deducida' if hubo_declaradas else 'medidor')
            elif not trafos.get(k) and len(bs) == 1:
                feeders = alim_de(codigo, kv)
                if feeders:
                    poner(libres[0], [], feeders, 'alimentadores')
                else:
                    poner(libres[0], [], [], '', f'{codigo} {kv:g} kV: sin medidor de barra ni alimentadores con '
                                                 'medidor en el libro de medidores')
            else:
                poner(libres[0], [], [], '', f'{codigo} {kv:g} kV: sus medidores de barra ya están declarados en '
                                             'otra columna')
            continue
        candidatos = ', '.join('+'.join(ms) for ms in del_grupo.values()) or 'ninguno'
        letras = ', '.join(barras[b][0].letra for b in libres)
        for b in libres:
            poner(b, [], [], '', f'{codigo} {kv:g} kV tiene {len(bs)} columnas ({letras}) y el formato no dice qué '
                                 f'transformador es cada una (medidores: {candidatos}): declárelo en los ajustes del '
                                 'F-100')
    return list(columnas)


def alimentadores_de_la_barra(c: ColumnaRegistros, columnas: Sequence[ColumnaRegistros], libro: LibroMedidores,
                              estructura: Any) -> list[str]:
    """Los alimentadores de la barra de la columna para el balance: los de su SET y su tensión por la red convertida,
    solo si la SET tiene una sola columna de esa tensión (con dos barras de 10 kV no se sabe de cuál es cada uno)."""
    if not c.set_codigo or c.kv is None:
        return []
    otras = any(x is not c and x.set_codigo == c.set_codigo and x.magnitud == c.magnitud and _misma_tension(x.kv, c.kv)
                for x in columnas)
    if otras:
        return []
    return sorted(a for a, kv in libro.kv.items() if _misma_tension(kv, c.kv)
                  and getattr(estructura.set_de(a), 'codigo', None) == c.set_codigo)


Curva = dict[datetime, tuple[float, float | None]]


def curvas_de_medidores(libros: Sequence[Path], medidores: Iterable[str], *,
                        alimentador_de: Mapping[str, str] | None = None,
                        progreso: Callable[[str], None] = lambda _m: None) -> tuple[dict[str, Curva], dict[str, str]]:
    """La curva (fecha → kW, kVAR) de cada medidor con el lector común de la cabecera, con sus correcciones; y el
    motivo de los que no se leen."""
    cab = dm.Cabecera(libros)
    curvas: dict[str, Curva] = {}
    errores: dict[str, str] = {}
    try:
        for m in dict.fromkeys(medidores):
            progreso(f'Registros: leyendo {m}')
            res = cab.maxima(m, (alimentador_de or {}).get(m, ''))
            if res.error:
                errores[m] = res.error
                continue
            curvas[m] = {f: (float(kw), None if kvar is None else float(kvar)) for f, kw, kvar in res.curva
                         if isinstance(f, datetime) and kw is not None}
    finally:
        cab.cerrar()
    return curvas, errores


def suma(curvas: Mapping[str, Curva], medidores: Sequence[str]) -> Curva:
    """La suma, instante a instante, de los medidores: solo los instantes que tienen todos (nunca se rellena)."""
    if not medidores or any(m not in curvas for m in medidores):
        return {}
    comunes = set(curvas[medidores[0]]).intersection(*(curvas[m] for m in medidores[1:]))
    salida: Curva = {}
    for t in comunes:
        ps = [curvas[m][t] for m in medidores]
        salida[t] = (sum(p[0] for p in ps), None if any(p[1] is None for p in ps) else sum(p[1] for p in ps))
    return salida


def balance(barra: Curva, alimentadores: Curva) -> dict[str, Any]:
    """Medidor de barra contra la suma de sus alimentadores, con la holgura de la regla de balance (039:RF-27)."""
    holgura = dm.HOLGURA_BARRA
    comunes = sorted(set(barra) & set(alimentadores))
    dentro = encima = 0
    for t in comunes:
        b, s = abs(barra[t][0]), abs(alimentadores[t][0])
        if s > holgura * b + 1e-9:
            encima += 1
        if abs(s - b) <= (holgura - 1.0) * b + 1e-9:
            dentro += 1
    return {'comparados': len(comunes), 'dentro_holgura': dentro, 'por_encima': encima,
            'holgura_pct': round((holgura - 1.0) * 100, 3), 'regla': '039:RF-27 (HOLGURA_BARRA)',
            'pct_dentro': round(100.0 * dentro / len(comunes), 3) if comunes else None,
            'cuadra': bool(comunes) and encima == 0}


def libros_de_la_fuente(ruta: Path | str | None, carpeta: Path) -> tuple[list[Path], Path | None]:
    """Los libros de cabecera y el de medidores de la fuente «medición»: un libro suelto, o un ZIP con varios, cada uno
    reconocido por su contenido (``tipo_de_libro``), nunca por su nombre."""
    if ruta is None:
        return [], None
    ruta = Path(ruta)
    if ruta.suffix.lower() != '.zip':
        return [ruta], None
    with zipfile.ZipFile(ruta) as z:
        for info in z.infolist():
            nombre = Path(info.filename)
            if info.is_dir() or nombre.is_absolute() or '..' in nombre.parts:
                continue
            z.extract(info, carpeta)
    cabecera, medidores = [], None
    for p in sorted(carpeta.rglob('*')):
        if not p.is_file():
            continue
        tipo = dm.tipo_de_libro(p)
        if tipo == 'cabecera':
            cabecera.append(p)
        elif tipo == 'medidores' and medidores is None:
            medidores = p
    return cabecera, medidores


def curva_publicada(ws: Any, filas: Sequence[int], fecha: int, columna: int, horas: float) -> dict[datetime, float]:
    """107:RF-330: la curva de kW que la plantilla ya publica en una columna de «Registros», cuando su año es el del
    libro nuevo: es el registro histórico de esa barra y el F-113 busca en él las coincidentes."""
    salida: dict[datetime, float] = {}
    for r in filas:
        t, e = ws.cell(r, fecha).value, ws.cell(r, columna).value
        if isinstance(t, datetime) and isinstance(e, (int, float)) and not isinstance(e, bool):
            salida[t] = e / horas
    return salida


def codigos_de_barra(ws: Any, columnas: Sequence[ColumnaRegistros], ultima: int, clas: fp.Clasificacion
                     ) -> dict[str, dict[str, str]]:
    """107:RF-334: por columna, el código de su barra (el rótulo del pie de «Registros» con que las demás hojas suman) y
    el sistema y la SET con que esas hojas la nombran. Un rótulo vale como código si otra hoja lo lleva en sus filas."""
    filas: dict[str, tuple[str, ...]] = {}
    for h in clas.hojas:
        for e in h.etiquetas.values():
            textos = tuple(str(x).strip() for x in e if isinstance(x, str))
            if len(textos) == 3:
                filas.setdefault(textos[2], textos)
    salida: dict[str, dict[str, str]] = {}
    for c in columnas:
        for r in range(ultima + 1, ultima + 21):
            v = ws.cell(r, c.columna).value
            if isinstance(v, str) and v.strip() in filas:
                sistema, st, codigo = filas[v.strip()]
                salida[c.letra] = {'codigo': codigo, 'sistema': sistema, 'set': st}
                break
    return salida


def maxima_declarada(ws: Any, columnas: Sequence[ColumnaRegistros], ultima: int, anio: int) -> datetime | None:
    """El instante de la máxima del SEIN que el pie de «Registros» trae escrito, si es del año del libro: la única fecha
    constante debajo de los datos, igual en todas las barras."""
    fechas = {v for c in columnas for r in range(ultima + 1, ultima + 21)
              if isinstance(v := ws.cell(r, c.columna).value, datetime)}
    return next(iter(fechas)) if len(fechas) == 1 and next(iter(fechas)).year == anio else None


def _fechas_del_bloque(ws: Any, h: fp.Hoja, fecha: int) -> list[int]:
    return [r for r in h.celdas.get(fecha, ()) if isinstance(ws.cell(r, fecha).value, (datetime, date))]


def _intervalo(ws: Any, filas: Sequence[int], fecha: int) -> tuple[timedelta, timedelta]:
    """El intervalo de la medición y el desfase de su primera marca sobre el inicio del año (00:15 → 15 minutos)."""
    def dt(v: Any) -> datetime:
        return v if isinstance(v, datetime) else datetime(v.year, v.month, v.day)
    a, b = dt(ws.cell(filas[0], fecha).value), dt(ws.cell(filas[1], fecha).value)
    paso = b - a
    if paso <= timedelta(0):
        raise PitError('Registros: la fecha y hora de la plantilla no avanza')
    return paso, a - datetime(a.year, 1, 1)


def registros(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    """El productor de «Registros»: las fechas del año base nuevo y, por columna, kWh y kVARh de su barra."""
    entorno = entorno if entorno is not None else {}

    def producir(wb: Any, h: fp.Hoja, clas: fp.Clasificacion, delta: int
                 ) -> tuple[dict[tuple[int, int], Any], dict[str, str]]:
        ws = wb[h.nombre]
        anio = int(clas.anio_base) + int(delta)
        fecha, columnas = columnas_de_registros(h)
        if fecha is None:
            raise PitError(f'{h.nombre}: sin columna «Fecha y Hora»')
        filas = _fechas_del_bloque(ws, h, fecha)
        if len(filas) < 2:
            raise PitError(f'{h.nombre}: la plantilla no trae el bloque de fechas de la medición')
        paso, desfase = _intervalo(ws, filas, fecha)
        inicio = datetime(anio, 1, 1)
        n = int((datetime(anio + 1, 1, 1) - inicio) / paso)
        fechas = [inicio + desfase + k * paso for k in range(n)]
        celdas: dict[tuple[int, int], Any] = {}
        motivos: dict[str, str] = {}
        for i, r in enumerate(filas):
            celdas[(r, fecha)] = fechas[i] if i < n else None
        if n > len(filas):
            motivos[fp.letra(fecha)] = (f'el año {anio} tiene {n} intervalos y la hoja tiene sitio para {len(filas)}: '
                                        'los últimos no se escriben')
        fuentes = entorno.get('fuentes') or {}
        contexto = entorno.get('contexto') or {}
        estructura = contexto.get('estructura')
        carpeta = Path(tempfile.mkdtemp(prefix='csg_f100_medicion_'))
        try:
            libros, medidores_zip = libros_de_la_fuente(fuentes.get('medicion'), carpeta)
            ruta_medidores = medidores_zip or contexto.get('medidores')
            falta = (None if libros else (entorno.get('motivos') or {}).get('medicion')
                     or 'falta la medición de cabecera en el espacio')
            if falta is None and estructura is None:
                falta = 'sin la estructura de la empresa no se sabe de qué SET es cada medidor'
            if falta is None and not ruta_medidores:
                falta = 'falta el libro «medidor por alimentador» (de la calibración o dentro de la medición)'
            publica = bool(entorno.get('conservar')) and not delta
            if falta and not (publica and estructura is not None and ruta_medidores):
                for c in columnas:
                    motivos[c.letra] = falta
                return celdas, motivos
            libro = leer_libro_medidores(ruta_medidores)
            correspondencia(columnas, estructura, libro, (entorno.get('ajustes') or {}).get('registros'))
            feeders_de = {c.letra: alimentadores_de_la_barra(c, columnas, libro, estructura) for c in columnas
                          if c.medidores and c.magnitud == 'kw'}
            usados = sorted({m for c in columnas for m in c.medidores}
                            | {m for c in columnas for a in c.alimentadores for m in libro.alimentadores.get(a, ())}
                            | {m for fs in feeders_de.values() for a in fs for m in libro.alimentadores.get(a, ())})
            alimentador_de = {m: a for a, ms in libro.alimentadores.items() for m in ms}
            curvas, errores = (curvas_de_medidores(libros, usados, alimentador_de=alimentador_de,
                                                   progreso=entorno.get('progreso') or (lambda _m: None))
                               if libros else ({}, {}))
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)
        horas = paso / _HORA
        informe = []
        barras_kw: dict[str, dict[datetime, float]] = {}

        def sin_medida(c: ColumnaRegistros, fila: dict[str, Any], motivo: str) -> None:
            # Lo que la medición no trae y el libro ya publica para este año se conserva (``fp._conservar``); aquí se
            # apunta su curva, que el F-113 necesita para las coincidentes de sus clientes (107:RF-330).
            motivos[c.letra] = fila['motivo'] = motivo
            publicada = curva_publicada(ws, filas, fecha, c.columna, horas) if publica else {}
            if publicada:
                fila['origen'] = 'publicado'
                if c.magnitud == 'kw':
                    barras_kw[c.letra] = publicada
            informe.append(fila)
        for c in columnas:
            fila_inf = {**{k: v for k, v in asdict(c).items() if k != 'columna'}, 'barra': c.barra}
            if c.motivo:
                sin_medida(c, fila_inf, c.motivo)
                continue
            if c.alimentadores:
                medidores = [m for a in c.alimentadores for m in libro.alimentadores.get(a, ())]
                sin = [a for a in c.alimentadores if not libro.alimentadores.get(a)
                       or any(m not in curvas for m in libro.alimentadores[a])]
                if sin:
                    sin_medida(c, fila_inf, f'sin medida de {", ".join(sin)} en la barra {c.set_codigo} {c.kv:g} kV: '
                                            'no se escala la parte que sí hay')
                    continue
            else:
                medidores = c.medidores
                sin = [m for m in medidores if m not in curvas]
                if sin:
                    sin_medida(c, fila_inf, '; '.join(
                        f'sin medida de {m}' + (f' ({errores[m]})' if m in errores else '') for m in sin))
                    continue
            curva = suma(curvas, medidores)
            if c.magnitud == 'kw':
                # 107:RF-229: el F-113 busca en estas curvas el instante de la máxima de cada barra, SET y sistema.
                barras_kw[c.letra] = {t: v[0] for t, v in curva.items() if v is not None and v[0] is not None}
            faltan = 0
            for i, r in enumerate(filas):
                t = fechas[i] if i < n else None
                v = curva.get(t) if t is not None else None
                x = None if v is None else (v[0] if c.magnitud == 'kw' else v[1])
                celdas[(r, c.columna)] = None if x is None else x * horas
                faltan += x is None
            if faltan:
                motivos[c.letra] = (f'{faltan} intervalos sin registro de {"+".join(medidores)}: quedan vacíos, '
                                    'no se rellenan')
            fila_inf['escritas'] = len(filas) - faltan
            # Medidor contra suma: solo con una barra de esa tensión en su SET (si hay dos, los alimentadores no se
            # reparten) y con todos sus alimentadores medidos.
            feeders = feeders_de.get(c.letra) or []
            if feeders:
                medidos = [a for a in feeders if libro.alimentadores.get(a)
                           and all(m in curvas for m in libro.alimentadores[a])]
                if medidos:
                    sumados = suma(curvas, [m for a in medidos for m in libro.alimentadores[a]])
                    fila_inf['balance'] = {**balance(curva, sumados), 'alimentadores': feeders, 'medidos': medidos,
                                           'completo': len(medidos) == len(feeders)}
            informe.append(fila_inf)
        entorno.setdefault('informes', {})['registros'] = {
            'hoja': h.nombre, 'anio': anio, 'intervalo_min': paso / timedelta(minutes=1), 'intervalos': n,
            'libros': [p.name for p in libros], 'columnas': informe,
            'leidos': sorted(curvas), 'sin_leer': errores}
        # Fuera de los informes (que se guardan en JSON): lo que necesita el F-113 para ubicar a cada usuario en su
        # barra (por su alimentador y la tensión de este) y sus coincidentes (107:RF-229).
        entorno['barras'] = {'curvas_kw': barras_kw, 'kv_alimentador': dict(libro.kv), 'paso': paso,
                             'codigos': codigos_de_barra(ws, columnas, filas[-1], clas),
                             'sein': maxima_declarada(ws, columnas, filas[-1], anio),
                             'columnas': [{'letra': c.letra, 'set_codigo': c.set_codigo, 'kv': c.kv,
                                           'magnitud': c.magnitud, 'cabecera': c.cabecera,
                                           'set_texto': c.set_texto, 'barra_texto': c.barra_texto,
                                           'alimentadores': sorted(set(c.alimentadores)
                                                                   | set(feeders_de.get(c.letra) or ()))}
                                          for c in columnas]}
        return celdas, motivos
    return producir
