"""Métricas del harness: puertas de calidad, trabajos de la web y turno de GPU, por tipo (spec 102, RF-36 a RF-43).

Por qué. El 05-12 seis puertas corrieron a la vez y varias murieron sin dejar su JUnit, con los códigos 0xC00000FD y
0xC0000005; nadie lo supo hasta abrir los registros a mano, uno por uno. Las puertas, los trabajos de la web y el turno
de GPU ya dejan su rastro; esta orden solo lo lee y lo suma, sin correr pruebas ni escribir en ninguna fuente:

- los veredictos que guarda ``tools/puerta_calidad.py`` en ``<git-common-dir>/puerta_calidad/`` (subida y árbol);
- los registros que deja la cola de puertas (``-Log`` de ``cola_puerta.ps1``) o una puerta lanzada a mano;
- el diario de operaciones de cada espacio de la web (``observacion/operaciones.sqlite3``, spec 061);
- el registro del turno de GPU de la suite (``*.suite.jsonl``, 106:RF-24).

Uso:
    python tools/metricas_harness.py --registro <carpeta o fichero .log> [--registro ...] [--json]
    python tools/metricas_harness.py --veredictos <carpeta> --web <datos de la web> --turno <fichero .jsonl>

Sin ``--veredictos`` se leen los del repositorio; sin ``--web``, los datos de la web del programa; sin ``--turno``,
el registro junto a la guardia de GPU de la máquina. Una fuente que falta se nombra y su bloque sale vacío (None), nunca
en cero (RF-43).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]

_HORA = re.compile(r'^(\d{2}):(\d{2}):(\d{2}) \[cola\] (.*)$')
_RESUMEN = re.compile(r'Puerta de calidad: (\d+) pruebas, (\d+) fallidas, (\d+) omitidas')
_CAIDA = re.compile(r'terminó con el código (-?\d+)(?: \(sesión «[^»]*»\))? sin dejar resultado')
_FIN_COLA = re.compile(r'^fin rc=(-?\d+)')
_FIN_MANUAL = re.compile(r'^fin (-?\d+)\s*$')
#: La marca con que el conftest escribe cada suceso del turno de GPU de la suite (106:RF-24).
MARCA_TURNO = '[turno de GPU de la suite]'
_TURNO = re.compile(re.escape(MARCA_TURNO) + r' \S+ (obtuvo|sin turno) \(.*?espera_s=([\d.]+)')
_NUMERO_FINAL = re.compile(r'\d+$')
#: Los códigos de salida de pytest (0 a 5) y el de la puerta sin turno de GPU (106:RF-4) se leen en decimal.
_CODIGOS_PYTEST = range(0, 7)
#: Estados del diario de la web (061) que no son un final con resultado.
_VIVOS = ('queued', 'running')
_BIEN = ('done',)


# --------------------------------------------------------------------------------------------- utilidades

def codigo_legible(rc: int) -> str:
    """102:RF-38: el código de salida tal como lo busca quien lo diagnostica: los de pytest en decimal, los de Windows
    (0xC00000FD, desbordamiento de pila; 0xC0000005, acceso indebido) en hexadecimal de 32 bits."""
    if rc in _CODIGOS_PYTEST:
        return str(rc)
    return f'0x{rc & 0xFFFFFFFF:08X}'


def _resumen(valores: Iterable[float | None]) -> dict[str, float] | None:
    numeros = [float(v) for v in valores if v is not None]
    if not numeros:
        return None
    return {'mediana': round(statistics.median(numeros), 1), 'maxima': round(max(numeros), 1)}


def _error(fuente: Path | str, motivo: str) -> dict[str, str]:
    return {'fuente': str(fuente), 'motivo': motivo}


# --------------------------------------------------------------------------------- registros de las puertas

def _tipo_de_puerta(lineas: Sequence[str], en_cola: bool) -> str:
    texto = '\n'.join(lineas)
    if 'Puerta de la subida' in texto or 'Subida detenida' in texto:
        return 'subida'
    if 'Veredicto del árbol' in texto:
        return 'arbol'
    if 'Puerta del commit' in texto or 'Commit detenido' in texto or en_cola:
        return 'commit'      # la cola solo lanza «git commit» con su gancho
    return 'desconocido'


def _clave_sin_cola(registro: Path) -> str:
    """102:RF-40: sin la cola no hay árbol; el reintento se reconoce por el nombre del registro sin su número final
    («t56_commit2» repite «t56_commit», 05-12)."""
    return _NUMERO_FINAL.sub('', registro.stem) or registro.stem


def _corrida(registro: Path, lineas: list[str], marcas: dict[str, datetime | None], arbol: str | None) -> dict:
    total = fallidas = omitidas = None
    caida = rc = None
    espera_turno = None
    nombres_fallidas = 0
    for linea in lineas:
        if (m := _RESUMEN.search(linea)):
            total, fallidas, omitidas = (int(x) for x in m.groups())
        if (m := _CAIDA.search(linea)):
            caida = int(m.group(1))
        if (m := _FIN_MANUAL.match(linea.strip())):
            rc = int(m.group(1))
        if (m := _TURNO.search(linea)):
            espera_turno = (espera_turno or 0.0) + float(m.group(2))
        if linea.startswith('FALLA '):
            nombres_fallidas += 1
    if marcas.get('rc') is not None:
        rc = marcas['rc']
    if fallidas is None and nombres_fallidas:
        fallidas = nombres_fallidas
    if caida is not None:
        resultado = 'caida'
    elif rc is None:
        resultado = 'sin_fin'
    elif rc == 0:
        resultado = 'aprobada'
    else:
        resultado = 'fallida'
    inicio, commit, fin = marcas.get('inicio'), marcas.get('commit'), marcas.get('fin')
    return {
        'registro': registro.name, 'arbol': arbol, 'clave': arbol or _clave_sin_cola(registro),
        'tipo': _tipo_de_puerta(lineas, arbol is not None),
        'inicio': inicio.isoformat() if inicio else None, 'fin': fin.isoformat() if fin else None,
        'espera_cola_s': (commit - inicio).total_seconds() if inicio and commit else None,
        'duracion_s': (fin - commit).total_seconds() if commit and fin else None,
        'espera_turno_s': espera_turno, 'rc': rc, 'total': total, 'fallidas': fallidas, 'omitidas': omitidas,
        'codigo': codigo_legible(caida) if caida is not None else None, 'resultado': resultado,
        '_desde': commit or inicio, '_hasta': fin, '_orden': registro.stat().st_mtime,
    }


def _con_fecha(horas: list[tuple[int, int, int]], fin_del_fichero: datetime) -> list[datetime]:
    """Las horas «HH:MM:SS» de la cola con su día: crecen dentro del registro y la última no pasa de cuando se escribió
    el fichero (su fecha de modificación); al pasar la medianoche, el día siguiente."""
    dias, previa, fechas = 0, None, []
    for h in horas:
        if previa is not None and h < previa:
            dias += 1
        previa = h
        fechas.append((dias, h))
    if not fechas:
        return []
    ultimo_dia, ultima = fechas[-1]
    base = fin_del_fichero.date()
    if ultima > (fin_del_fichero.hour, fin_del_fichero.minute, fin_del_fichero.second):
        base -= timedelta(days=1)
    base -= timedelta(days=ultimo_dia)
    return [datetime(base.year, base.month, base.day, *h) + timedelta(days=d) for d, h in fechas]


def leer_registro(ruta: Path) -> list[dict]:
    """Las corridas de un registro: cada «esperando plaza» de la cola abre una; sin cola, el fichero entero es una."""
    lineas = ruta.read_text(encoding='utf-8', errors='replace').splitlines()
    con_hora = [(i, _HORA.match(linea)) for i, linea in enumerate(lineas)]
    con_hora = [(i, m) for i, m in con_hora if m]
    if not con_hora:
        if not any('Puerta' in linea or 'Veredicto del árbol' in linea for linea in lineas):
            return []
        return [_corrida(ruta, lineas, {}, None)]
    fechas = _con_fecha([tuple(int(x) for x in m.groups()[:3]) for _i, m in con_hora],
                        datetime.fromtimestamp(ruta.stat().st_mtime))
    corridas, actual = [], None
    for (i, m), fecha in zip(con_hora, fechas):
        texto = m.group(4)
        if texto.startswith('esperando plaza para '):
            if actual is not None:
                corridas.append(actual)
            actual = {'arbol': texto.removeprefix('esperando plaza para ').strip(), 'desde': i,
                      'marcas': {'inicio': fecha}}
            continue
        if actual is None:
            continue
        if texto.startswith('git commit'):
            actual['marcas']['commit'] = fecha
        elif (f := _FIN_COLA.match(texto)):
            actual['marcas']['fin'], actual['marcas']['rc'] = fecha, int(f.group(1))
            actual['hasta'] = i
    if actual is not None:
        corridas.append(actual)
    salida = []
    for n, c in enumerate(corridas):
        hasta = c.get('hasta', corridas[n + 1]['desde'] - 1 if n + 1 < len(corridas) else len(lineas) - 1)
        salida.append(_corrida(ruta, lineas[c['desde']:hasta + 1], c['marcas'], c['arbol']))
    return salida


def _marcar_reintentos(corridas: list[dict]) -> None:
    """102:RF-40: una corrida es un reintento si la anterior del mismo árbol no terminó bien."""
    por_clave: dict[str, list[dict]] = defaultdict(list)
    for c in sorted(corridas, key=lambda c: (c['_desde'] or datetime.fromtimestamp(c['_orden']), c['_orden'])):
        por_clave[c['clave']].append(c)
    for serie in por_clave.values():
        for previa, c in zip([None, *serie], serie):
            c['reintento'] = previa is not None and previa['resultado'] != 'aprobada'


def _marcar_simultaneas(corridas: list[dict]) -> None:
    """102:RF-42: cuántas puertas corrían a la vez en algún momento de cada corrida con inicio y fin."""
    con_hora = [c for c in corridas if c['_desde'] and c['_hasta']]
    for c in corridas:
        c['simultaneas'] = None
    for c in con_hora:
        dentro = [o for o in con_hora if o['_desde'] < c['_hasta'] and c['_desde'] < o['_hasta']]
        # El máximo de puertas a la vez se alcanza al empezar alguna de las que se cruzan con esta.
        puntos = [max(c['_desde'], o['_desde']) for o in dentro]
        c['simultaneas'] = max(sum(1 for o in dentro if o['_desde'] <= p < o['_hasta']) for p in puntos)


def leer_registros(rutas: Iterable[Path]) -> tuple[list[dict], list[dict]]:
    """Las corridas de los registros dados (ficheros ``.log`` o carpetas con ellos) y los que no se pudieron leer."""
    corridas, errores = [], []
    for ruta in rutas:
        ruta = Path(ruta)
        if ruta.is_dir():
            ficheros = sorted(ruta.glob('*.log'))
        elif ruta.is_file():
            ficheros = [ruta]
        else:
            errores.append(_error(ruta, 'no existe'))
            continue
        for f in ficheros:
            try:
                corridas.extend(leer_registro(f))
            except OSError as exc:
                errores.append(_error(f, f'ilegible: {exc}'))
    _marcar_reintentos(corridas)
    _marcar_simultaneas(corridas)
    for c in corridas:
        for k in ('_desde', '_hasta', '_orden'):
            c.pop(k, None)
    return corridas, errores


# ---------------------------------------------------------------------------- veredictos guardados (102:RF-10, RF-11)

def _duracion_junit(carpeta: Path, junits: Any) -> float | None:
    total = None
    for j in junits or []:
        nombre = Path(str(j.get('fichero') or '')).name if isinstance(j, dict) else ''
        if not nombre:
            continue
        try:
            raiz = ET.parse(carpeta / nombre).getroot()
        except (OSError, ET.ParseError):
            continue
        suites = [raiz] if raiz.tag == 'testsuite' else list(raiz.iter('testsuite'))
        for s in suites:
            try:
                total = (total or 0.0) + float(s.get('time') or 0)
            except ValueError:
                pass
    return total


def leer_veredictos(carpeta: Path) -> tuple[list[dict], list[dict]]:
    """Los veredictos de ``puerta_calidad/``: los de la subida (``<revisión>.json``) y los de un árbol (``arbol_*`` y, con
    fallidas, ``fallidas_*``, 102:RF-49)."""
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return [], [_error(carpeta, 'no existe')]
    veredictos, errores = [], []
    for ruta in sorted(carpeta.glob('*.json')):
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
            fecha = datetime.fromisoformat(str(datos['fecha']))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errores.append(_error(ruta, f'ilegible: {type(exc).__name__}: {exc}'))
            continue
        fallidas, omitidas = datos.get('fallidas') or [], datos.get('omitidas') or []
        aprobada = datos.get('aprobada')
        if aprobada is None:
            aprobada = not fallidas and not omitidas and not datos.get('exigidas_sin_correr')
        veredictos.append({'fichero': ruta.name, 'tipo': 'arbol' if ruta.name.startswith(('arbol_', 'fallidas_')) else 'subida',
                           'fecha': fecha, 'aprobada': bool(aprobada), 'total': datos.get('total'),
                           'fallidas': len(fallidas), 'omitidas': len(omitidas),
                           'duracion_s': _duracion_junit(carpeta, datos.get('junits'))})
    return veredictos, errores


def rojo_a_verde(veredictos: Sequence[dict]) -> list[float]:
    """102:RF-41: las horas desde el primer veredicto no aprobado de una racha hasta el siguiente aprobado."""
    horas, rojo = [], None
    for v in sorted(veredictos, key=lambda v: v['fecha']):
        if not v['aprobada']:
            rojo = rojo or v['fecha']
        elif rojo is not None:
            horas.append((v['fecha'] - rojo).total_seconds() / 3600)
            rojo = None
    return horas


# ------------------------------------------------------------------------- trabajos de la web (diario de la 061)

def leer_trabajos(raiz_web: Path) -> tuple[list[dict], list[dict]]:
    """Los trabajos del diario de operaciones de cada espacio, abierto en solo lectura (RF-36)."""
    raiz_web = Path(raiz_web)
    if not raiz_web.is_dir():
        return [], [_error(raiz_web, 'no existe')]
    trabajos, errores = [], []
    diarios = sorted({*raiz_web.glob('*/observacion/operaciones.sqlite3'),
                      *raiz_web.glob('*/*/observacion/operaciones.sqlite3')})
    for ruta in diarios:
        try:
            with closing(sqlite3.connect(f'{ruta.resolve().as_uri()}?mode=ro', uri=True, timeout=2)) as db:
                filas = db.execute('SELECT espacio, payload FROM trabajos').fetchall()
        except sqlite3.Error as exc:
            errores.append(_error(ruta, f'ilegible: {exc}'))
            continue
        for espacio, payload in filas:
            try:
                d = json.loads(payload)
            except ValueError as exc:
                errores.append(_error(ruta, f'un trabajo ilegible: {exc}'))
                continue
            trabajos.append({'espacio': espacio, 'id': d.get('id'), 'kind': str(d.get('kind') or '?'),
                             'status': d.get('status'), 'created_at': d.get('created_at'),
                             'started_at': d.get('started_at'), 'finished_at': d.get('finished_at')})
    return trabajos, errores


def _resta(a: Any, b: Any) -> float | None:
    return float(a) - float(b) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None


def _metricas_trabajos(trabajos: Sequence[dict]) -> dict[str, dict]:
    por_tipo: dict[str, list[dict]] = defaultdict(list)
    for t in trabajos:
        por_tipo[t['kind']].append(t)
    salida = {}
    for kind, lista in sorted(por_tipo.items()):
        reintentos = 0
        series: dict[str, list[dict]] = defaultdict(list)
        for t in sorted(lista, key=lambda t: t['created_at'] or 0):
            series[t['espacio']].append(t)
        for serie in series.values():
            reintentos += sum(1 for previa in serie[:-1] if previa['status'] not in (*_BIEN, *_VIVOS))
        estados = Counter(t['status'] for t in lista)
        salida[kind] = {
            'corridas': len(lista),
            'duracion_s': _resumen(_resta(t['finished_at'], t['started_at']) for t in lista),
            'espera_s': _resumen(_resta(t['started_at'], t['created_at']) for t in lista),
            'fallidas': estados['failed'], 'parciales': estados['parcial'], 'no_converge': estados['no_converge'],
            'canceladas': estados['cancelled'], 'caidas_sin_resultado': estados['interrumpido'],
            'en_curso': sum(estados[s] for s in _VIVOS), 'reintentos': reintentos,
        }
    return salida


# --------------------------------------------------------------------------- turno de GPU de la suite (106:RF-24)

def leer_turno(ruta: Path) -> tuple[list[dict], list[dict]]:
    ruta = Path(ruta)
    if not ruta.is_file():
        return [], [_error(ruta, 'no existe')]
    filas, errores = [], []
    for n, linea in enumerate(ruta.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
        if not linea.strip():
            continue
        try:
            fila = json.loads(linea)
            if not isinstance(fila, dict):
                raise ValueError('no es un objeto')
        except ValueError as exc:
            errores.append(_error(ruta, f'línea {n} ilegible: {exc}'))
            continue
        filas.append(fila)
    return filas, errores


# ------------------------------------------------------------------------------------------------- resumen

def _metricas_puertas(corridas: Sequence[dict]) -> dict[str, dict]:
    por_tipo: dict[str, list[dict]] = defaultdict(list)
    for c in corridas:
        por_tipo[c['tipo']].append(c)
    salida = {}
    for tipo, lista in sorted(por_tipo.items()):
        resultados = Counter(c['resultado'] for c in lista)
        simultaneas = [c['simultaneas'] for c in lista if c.get('simultaneas')]
        salida[tipo] = {
            'corridas': len(lista), 'aprobadas': resultados['aprobada'], 'fallidas_corridas': resultados['fallida'],
            'sin_fin': resultados['sin_fin'],
            'duracion_s': _resumen(c['duracion_s'] for c in lista),
            'fallidas': sum(c['fallidas'] or 0 for c in lista), 'omitidas': sum(c['omitidas'] or 0 for c in lista),
            'caidas_sin_resultado': resultados['caida'],
            'codigos_de_caida': dict(Counter(c['codigo'] for c in lista if c['codigo'])),
            'espera_cola_s': _resumen(c['espera_cola_s'] for c in lista),
            'espera_turno_s': _resumen(c['espera_turno_s'] for c in lista),
            'reintentos': sum(1 for c in lista if c.get('reintento')),
            'simultaneas_max': max(simultaneas) if simultaneas else None,
        }
    return salida


def _metricas_veredictos(veredictos: Sequence[dict]) -> dict[str, dict]:
    por_tipo: dict[str, list[dict]] = defaultdict(list)
    for v in veredictos:
        por_tipo[v['tipo']].append(v)
    return {tipo: {'corridas': len(lista), 'aprobadas': sum(1 for v in lista if v['aprobada']),
                   'fallidas': sum(v['fallidas'] for v in lista), 'omitidas': sum(v['omitidas'] for v in lista),
                   'duracion_s': _resumen(v['duracion_s'] for v in lista),
                   'rojo_a_verde_h': _resumen(rojo_a_verde(lista))}
            for tipo, lista in sorted(por_tipo.items())}


def _metricas_turno(filas: Sequence[dict]) -> dict[str, Any]:
    sucesos = Counter(f.get('suceso') for f in filas)
    return {'pedidos': sucesos['pidió'], 'obtenidos': sucesos['obtuvo'], 'sin_turno': sucesos['sin turno'],
            'espera_s': _resumen(f.get('espera_s') for f in filas if f.get('suceso') in ('obtuvo', 'sin turno')),
            'con_turno_s': _resumen(f.get('con_turno_s') for f in filas if f.get('suceso') == 'soltó')}


def metricas(*, corridas: Sequence[dict] | None = None, veredictos: Sequence[dict] | None = None,
             trabajos: Sequence[dict] | None = None, turno: Sequence[dict] | None = None) -> dict[str, Any]:
    """102:RF-37 a RF-42: el resumen por tipo de puerta, de veredicto y de trabajo, y el del turno de GPU. Lo que no
    se leyó (None) sale None, no en cero (RF-43)."""
    return {'puertas': _metricas_puertas(corridas) if corridas is not None else None,
            'veredictos': _metricas_veredictos(veredictos) if veredictos is not None else None,
            'trabajos': _metricas_trabajos(trabajos) if trabajos is not None else None,
            'turno_suite': _metricas_turno(turno) if turno is not None else None}


def informe(*, veredictos: Path, registros: Sequence[Path], web: Path, turno: Path) -> dict[str, Any]:
    """Lee las cuatro fuentes y las resume; cada fuente que falta va a ``errores`` y su bloque queda en None."""
    errores: list[dict] = []
    leidas: dict[str, Any] = {}
    for clave, (lector, fuente) in {'veredictos': (leer_veredictos, veredictos), 'trabajos': (leer_trabajos, web),
                                    'turno': (leer_turno, turno)}.items():
        datos, errs = lector(fuente)
        errores += errs
        leidas[clave] = None if errs and not datos and any(e['motivo'] == 'no existe' for e in errs) else datos
    corridas, errs = leer_registros(registros)
    errores += errs
    leidas['corridas'] = corridas if corridas or not errs else None
    if not registros:
        leidas['corridas'] = None
    salida = metricas(**leidas)
    salida['corridas_puerta'] = leidas['corridas'] or []
    salida['errores'] = errores
    return salida


def _carpeta_veredictos(repo: Path) -> Path:
    comun = subprocess.run(['git', 'rev-parse', '--git-common-dir'], cwd=repo, capture_output=True, text=True,
                           encoding='utf-8', check=False).stdout.strip()
    comun_ruta = Path(comun) if comun else repo / '.git'
    return (comun_ruta if comun_ruta.is_absolute() else repo / comun_ruta) / 'puerta_calidad'


def _texto(datos: dict[str, Any]) -> str:
    def fmt(r: dict | None, unidad: str = 's') -> str:
        return '—' if not r else f"{r['mediana']:g}/{r['maxima']:g} {unidad}"

    lineas = []
    if datos['puertas'] is not None:
        lineas.append('Puertas (de los registros): tipo · corridas · aprobadas · duración mediana/máx · fallidas · '
                      'omitidas · caídas sin resultado · espera cola · espera GPU · reintentos · a la vez')
        for tipo, m in datos['puertas'].items():
            codigos = ', '.join(f'{k}×{v}' for k, v in m['codigos_de_caida'].items())
            lineas.append(f"  {tipo}: {m['corridas']} · {m['aprobadas']} · {fmt(m['duracion_s'])} · {m['fallidas']} · "
                          f"{m['omitidas']} · {m['caidas_sin_resultado']}{f' ({codigos})' if codigos else ''} · "
                          f"{fmt(m['espera_cola_s'])} · {fmt(m['espera_turno_s'])} · {m['reintentos']} · "
                          f"{m['simultaneas_max'] if m['simultaneas_max'] is not None else '—'}")
    if datos['veredictos'] is not None:
        lineas.append('Veredictos guardados: tipo · corridas · aprobadas · fallidas · omitidas · duración · rojo a verde')
        for tipo, m in datos['veredictos'].items():
            lineas.append(f"  {tipo}: {m['corridas']} · {m['aprobadas']} · {m['fallidas']} · {m['omitidas']} · "
                          f"{fmt(m['duracion_s'])} · {fmt(m['rojo_a_verde_h'], 'h')}")
    if datos['trabajos'] is not None:
        lineas.append('Trabajos de la web: tipo · corridas · duración · espera del carril · fallidas · caídas · '
                      'canceladas · reintentos')
        for kind, m in datos['trabajos'].items():
            lineas.append(f"  {kind}: {m['corridas']} · {fmt(m['duracion_s'])} · {fmt(m['espera_s'])} · "
                          f"{m['fallidas']} · {m['caidas_sin_resultado']} · {m['canceladas']} · {m['reintentos']}")
    if datos['turno_suite'] is not None:
        t = datos['turno_suite']
        lineas.append(f"Turno de GPU de la suite: {t['pedidos']} pedidos, {t['obtenidos']} obtenidos, "
                      f"{t['sin_turno']} sin turno; espera {fmt(t['espera_s'])}; con el turno {fmt(t['con_turno_s'])}")
    for e in datos['errores']:
        lineas.append(f"Sin leer {e['fuente']}: {e['motivo']}")
    return '\n'.join(lineas) if lineas else 'Sin fuentes que leer.'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Métricas del harness por puerta y por tipo de trabajo (spec 102, '
                                                 'RF-36 a RF-43); solo lee, no corre pruebas.')
    parser.add_argument('--registro', action='append', type=Path, default=[],
                        help='registro de una puerta (.log) o carpeta con ellos; se puede repetir')
    parser.add_argument('--veredictos', type=Path, help='carpeta puerta_calidad/ (por defecto, la del repositorio)')
    parser.add_argument('--web', type=Path, help='datos de la web con los espacios (por defecto, los del programa)')
    parser.add_argument('--turno', type=Path, help='registro del turno de GPU de la suite (*.suite.jsonl)')
    parser.add_argument('--json', action='store_true', help='escribe el informe en JSON')
    args = parser.parse_args(argv)
    veredictos = args.veredictos or _carpeta_veredictos(REPO)
    if args.web is None or args.turno is None:
        if str(REPO / 'src') not in sys.path:
            sys.path.insert(0, str(REPO / 'src'))
    if args.web is None:
        from convertersmartgrid.dominio.runtime_paths import raiz_datos_web

        args.web = raiz_datos_web(REPO)
    if args.turno is None:
        from convertersmartgrid.aplicacion.training_coordinator import ruta_guardia_gpu

        guardia = ruta_guardia_gpu()
        args.turno = guardia.with_name(guardia.name + '.suite.jsonl')
    datos = informe(veredictos=veredictos, registros=args.registro, web=args.web, turno=args.turno)
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print(json.dumps(datos, ensure_ascii=False, indent=1, default=str) if args.json else _texto(datos))
    return 0


if __name__ == '__main__':
    sys.exit(main())
