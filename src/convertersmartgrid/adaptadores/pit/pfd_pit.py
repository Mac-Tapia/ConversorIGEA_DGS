"""El PIT sobre el ``.pfd`` de un periodo cargado desde la web (107:RF-161 a RF-184).

Por qué. El 2026-12-09 el usuario pidió que el módulo PIT de la web haga con DIgSILENT lo que se hacía a mano: cargar
el ``.pfd`` del PIT (subido, por su ruta o uno ya importado en la carpeta del PIT), analizar la estructura del vigente y
su relación con el F-100, y construir sobre el ``.pfd`` del periodo que declare el operador la misma organización:
casos y escenarios por carpeta y año, el F-121 en las cargas con la regla del vigente y las obras como variaciones con
su etapa por carpeta de plan; y al final, el ``.pfd`` resultante y su comparación con el vigente.

Este módulo es la parte sin DIgSILENT: registra los ``.pfd`` y lee el F-100 del espacio, analiza el diagnóstico que
devuelve ``tools/pit_pf.py`` (``estructura_pfd``), arma el plan del guion y cierra con la comparación. Lo que corre en
DIgSILENT lo hace ``tools/pit_pf.py`` por el trabajo de la web (``rutas_pit``), con el turno exclusivo del arnés.
"""
from __future__ import annotations

import collections
import io
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ...aplicacion import fuentes_empresa
from ...aplicacion.pit.modelo_area import registrar_modelo
from ...dominio.pit import PitError
from ...dominio.util import publicar_duradero, sha256_file
from . import estructura_pfd, obras_pfd, procedimiento
from .reproduccion import leer_formato_publicado

__all__ = ['CARPETA', 'analizar_referencia', 'aviso_de_periodos', 'cerrar_construccion', 'elegir_cargado',
           'estado_del_flujo', 'f100_del_espacio', 'guardar_estado', 'leer_estado','pfds_del_espacio', 'plan_de_construccion',
           'registrar_pfd', 'ya_cargados']

#: Donde deja el flujo sus informes, junto a los expedientes del PIT del espacio.
CARPETA = Path(procedimiento.CARPETA_EXPEDIENTES) / 'pfd'
ESTADO = 'estado.json'
ANALISIS = 'analisis'
RESULTADO = 'resultado.json'
DIAGNOSTICO_REFERENCIA = 'referencia_diagnostico.json'
_PERIODO = re.compile(r'^\s*((?:19|20)\d\d)\s*-\s*((?:19|20)\d\d)\s*$')
_CLAVE = re.compile(r'^pit:(?P<periodo>[^:]+):(?P<area>.+)$')


def _carpeta(raiz: Path | str) -> Path:
    return Path(raiz) / CARPETA


def leer_estado(raiz: Path | str) -> dict[str, Any]:
    ruta = _carpeta(raiz) / ESTADO
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return {}


def guardar_estado(raiz: Path | str, **cambios: Any) -> dict[str, Any]:
    estado = {**leer_estado(raiz), **cambios}
    carpeta = _carpeta(raiz)
    carpeta.mkdir(parents=True, exist_ok=True)
    publicar_duradero(carpeta / ESTADO, json.dumps(estado, ensure_ascii=False, indent=1, default=str) + '\n')
    return estado


# ------------------------------------------------------------------------------------- 107:RF-161, RF-162
def _periodo_valido(periodo: str) -> str:
    m = _PERIODO.match(str(periodo or ''))
    if m is None or int(m.group(2)) <= int(m.group(1)):
        raise PitError(f'periodo {periodo!r}: se declara como «AAAA-BBBB», el año final después del inicial '
                       f'(el año inicial y el final, con sus cuatro cifras); el conversor no lo supone')
    return f'{m.group(1)}-{m.group(2)}'


def registrar_pfd(raiz: Path | str, ruta: Path | str, *, periodo: str, area: str, nombre: str = '') -> dict[str, Any]:
    """107:RF-161, RF-162: el ``.pfd`` como fuente ``pfd`` del espacio con su huella y el periodo que declara el
    operador (libre: el de cualquier PIT, no solo el anterior), reemplazable por periodo y área como el SICODI o el
    F-100. Un fichero que no es ``.pfd``, vacío, o sin periodo o área se rechaza con su motivo."""
    ruta = Path(ruta)
    periodo = _periodo_valido(periodo)
    if not str(area or '').strip():
        raise PitError('el .pfd se registra con su Área de Demanda')
    if ruta.suffix.lower() != '.pfd':
        raise PitError(f'{nombre or ruta.name}: no es un .pfd de DIgSILENT')
    if not ruta.is_file() or ruta.stat().st_size == 0:
        raise PitError(f'{nombre or ruta.name}: el fichero está vacío o no existe')
    previa = fuentes_empresa.vigente(raiz, 'pfd', f'pit:{periodo}:{str(area).strip()}')
    fuente = registrar_modelo(raiz, ruta, periodo=periodo, area=str(area).strip(), nombre=nombre or ruta.name)
    return {'id': fuente.id, 'nombre': fuente.nombre, 'huella': fuente.huella, 'periodo': periodo,
            'area': str(area).strip(), 'reemplaza': previa.id if previa is not None and previa.id != fuente.id else None}


def pfds_del_espacio(raiz: Path | str) -> list[dict[str, Any]]:
    """Los ``.pfd`` del PIT registrados en el espacio, con su periodo y área; ``vigente`` el último de cada pareja."""
    out = []
    for f in fuentes_empresa.listar(raiz, 'pfd'):
        m = _CLAVE.match(str(f.periodo or ''))
        if m is None:
            continue
        vig = fuentes_empresa.vigente(raiz, 'pfd', f.periodo)
        out.append({'id': f.id, 'nombre': f.nombre, 'huella': f.huella, 'periodo': m.group('periodo'),
                    'area': m.group('area'), 'vigente': vig is not None and vig.id == f.id})
    return out


# ------------------------------------------------------------------------------------- 107:RF-173, RF-174
def ya_cargados(listado: Mapping[str, Any], registrados: Sequence[Mapping[str, Any]],
                declarados: Mapping[str, Mapping[str, str]] | None = None) -> list[dict[str, Any]]:
    """107:RF-173: los ``.pfd`` ya importados en la carpeta del PIT (la relectura de ``tools/pit_pf.py``,
    ``listar_carpeta``) con su huella si la marca de ``tools/pfd_diagnostico.py`` la trae y el periodo declarado: el del
    registro con la misma huella o el que el operador declaró al elegirlo. Las copias de trabajo no se ofrecen."""
    por_huella = {r['huella']: r for r in registrados if r.get('huella')}
    declarados = declarados or {}
    out = []
    for m in listado.get('modelos') or ():
        marca = m.get('marca') or {}
        sha = marca.get('sha256')
        reg = por_huella.get(sha) if sha else None
        dec = declarados.get(m['proyecto']) or {}
        out.append({'proyecto': m['proyecto'], 'sha256': sha, 'fichero': marca.get('fichero'),
                    'periodo': (reg or {}).get('periodo') or dec.get('periodo') or '',
                    'area': (reg or {}).get('area') or dec.get('area') or '',
                    'registrado': reg is not None})
    return out


def elegir_cargado(raiz: Path | str, proyecto: str, cargados: Sequence[Mapping[str, Any]], *, rol: str,
                   periodo: str = '', area: str = '') -> dict[str, Any]:
    """107:RF-174: elegir un ``.pfd`` ya importado como ``referencia`` (el vigente que se analiza) o ``base`` (el del
    periodo sobre el que se construye) sin volver a importarlo. Su periodo es el declarado; si la relectura no lo trae,
    lo da el operador. El flujo trabaja siempre sobre una copia (RF-165)."""
    if rol not in ('referencia', 'base'):
        raise PitError(f'rol {rol!r}: el .pfd es la «referencia» que se analiza o la «base» sobre la que se construye')
    elegido = next((c for c in cargados if c['proyecto'] == proyecto), None)
    if elegido is None:
        raise PitError(f'{proyecto!r} no está en la carpeta del PIT de DIgSILENT; relea la carpeta')
    periodo = _periodo_valido(periodo or elegido.get('periodo') or '')
    area = str(area or elegido.get('area') or '').strip()
    if not area:
        raise PitError('el .pfd elegido se declara con su Área de Demanda')
    sel = {'proyecto': proyecto, 'sha256': elegido.get('sha256'), 'periodo': periodo, 'area': area,
           'origen': 'ya cargado'}
    estado = leer_estado(raiz)
    declarados = {**(estado.get('declarados') or {}), proyecto: {'periodo': periodo, 'area': area}}
    guardar_estado(raiz, **{rol: sel, 'declarados': declarados})
    return sel


# ------------------------------------------------------------------------------------------------ 107:RF-176
def f100_del_espacio(raiz: Path | str) -> dict[str, Any] | None:
    """107:RF-176: el F-100 que ya está en el espacio (clase ``pit``) con su huella y su periodo, tomado del propio
    libro; ``None`` si no hay ninguno."""
    f = fuentes_empresa.vigente(raiz, procedimiento.CLASE_F100)
    if f is None:
        return None
    ruta = Path(raiz) / f.ruta_rel
    return {'fuente': f.id, 'nombre': f.nombre, 'huella': f.huella, 'ruta': str(ruta),
            **procedimiento.periodo_del_f100(ruta), 'origen_carga': 'ya cargado'}


#: 107:RF-204: lo que se dice cuando el F-100 no trae todavía el F-121 con demanda por barra.
FALTA_F121 = ('el F-100 del espacio no trae el F-121 con demanda por barra: el diagnóstico (caso 20xx_D) espera al '
              'F-121; construya antes el F-100 desde sus entradas (los modelos de pronóstico hacen F-106, F-107 y '
              'Tasas hasta el F-121)')


def f121_del_f100(raiz: Path | str, f100: Mapping[str, Any] | None) -> dict[str, Any]:
    """107:RF-204: si el F-100 del espacio trae el F-121 con demanda en alguna barra: ``{listo, barras, anios, motivo}``.
    Se guarda por la huella del libro en el estado del flujo: un F-100 de decenas de MB no se relee en cada consulta."""
    if f100 is None:
        return {'listo': False, 'barras': 0, 'anios': [], 'motivo': 'falta el F-100 del área en el espacio (clase '
                                                                       '«pit»): súbalo una vez'}
    previo = leer_estado(raiz).get('f121') or {}
    if previo.get('huella') and previo.get('huella') == f100.get('huella'):
        return {k: v for k, v in previo.items() if k != 'huella'}
    try:
        barras = estructura_pfd.barras_f121(leer_formato_publicado(f100['ruta'], procedimiento.FORMATO_FLUJO))
        con = [b for b in barras if b['p']]
        out = {'listo': bool(con), 'barras': len(con), 'anios': sorted({a for b in con for a in b['p']}),
               'motivo': '' if con else FALTA_F121}
    except (PitError, OSError, ValueError) as exc:
        out = {'listo': False, 'barras': 0, 'anios': [], 'motivo': f'{FALTA_F121} ({exc})'}
    guardar_estado(raiz, f121={**out, 'huella': f100.get('huella')})
    return out


def aviso_de_periodos(periodo_pfd: str, periodo_f100: str, registro: Any = None) -> dict[str, Any] | None:
    """107:RF-176: si el F-100 no es del periodo del ``.pfd`` de referencia, el aviso con su cita. No bloquea: la norma
    pide comparar la demanda con el modelo del mismo periodo (el F-121 de un periodo se lee en sus casos), pero un
    operador puede analizar un modelo con el F-100 de otro y ver cuánto se aparta. Sin la cita en la biblioteca, se dice
    que falta."""
    if not periodo_pfd or not periodo_f100 or periodo_pfd == periodo_f100:
        return None
    cita = 'Norma Tarifas, num. 5.7.6 (duración del periodo)'
    if registro is not None:
        try:
            rv = registro.regla(procedimiento.DURACION)
            cita = f'{rv.norma.acto}, {rv.regla.articulo_o_anexo}'
        except Exception:  # noqa: BLE001 - sin la regla, la cita fija de arriba y el hueco dicho
            cita += ' (la biblioteca no trae la regla)'
    return {'aviso': f'el F-100 es del periodo {periodo_f100} y el .pfd de referencia del {periodo_pfd}: el F-121 se '
                     f'compara con casos de otro periodo y no cuadrará', 'cita': cita, 'bloquea': False}


# ------------------------------------------------------------------------------------- 107:RF-177 a RF-180
def analizar_referencia(raiz: Path | str, diagnostico: Mapping[str, Any], f100: Path | str, *,
                        redes_area: Iterable[str] | None = None) -> dict[str, Any]:
    """107:RF-177 a RF-180, RF-183: la estructura del ``.pfd`` de referencia, su comparación con el F-121 y la regla de
    construcción; queda en ``analisis.json`` y ``analisis.xlsx`` (lo que la web resume y descarga)."""
    est = estructura_pfd.estructura(diagnostico)
    barras = estructura_pfd.barras_f121(leer_formato_publicado(f100, procedimiento.FORMATO_FLUJO))
    cmp = estructura_pfd.comparar_f121(diagnostico, barras, redes_area=redes_area)
    regla = estructura_pfd.regla_de_construccion(cmp)
    analisis = {'estructura': est, 'comparacion': cmp, 'regla': regla,
                'tensiones': estructura_pfd.tensiones_por_codigo(cmp),                     # 107:RF-235
                'f100': {'libro': Path(f100).name, **procedimiento.periodo_del_f100(f100)}}
    rutas = _escribir_analisis(_carpeta(raiz), analisis)
    # 107:RF-189: el diagnóstico entero se guarda para comparar después carga por carga lo construido con el original.
    publicar_duradero(_carpeta(raiz) / DIAGNOSTICO_REFERENCIA,
                      json.dumps(diagnostico, ensure_ascii=False, default=str) + '\n')
    resumen = resumen_del_analisis(analisis)
    guardar_estado(raiz, analisis={**resumen, 'ficheros': rutas})
    return {**analisis, 'resumen': resumen, 'ficheros': rutas}


def tensiones_del_analisis(raiz: Path | str) -> dict[str, Any] | None:
    """107:RF-235: la tensión de cada código de barra del F-121 en el ``.pfd`` de referencia del espacio (la que dejó
    :func:`analizar_referencia`), con la huella del análisis para la del F-100. Sin análisis, ``None``."""
    ruta = _carpeta(raiz) / f'{ANALISIS}.json'
    if not ruta.is_file():
        return None
    try:
        analisis = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    tensiones = analisis.get('tensiones') or estructura_pfd.tensiones_por_codigo(analisis.get('comparacion') or {})
    return {**tensiones, 'proyecto': (analisis.get('estructura') or {}).get('proyecto'),
            'huella': sha256_file(ruta)}


def resumen_del_analisis(analisis: Mapping[str, Any]) -> dict[str, Any]:
    """Lo que la web muestra del análisis: recuentos, carpetas, reprogramación y grupos del F-121 por barra."""
    est, regla = analisis['estructura'], analisis['regla']
    grupos: dict[str, int] = {}
    for r in regla['barras'].values():
        grupos[r['grupo']] = grupos.get(r['grupo'], 0) + 1
    return {'proyecto': est.get('proyecto'), 'recuento': est['recuento'],
            'carpetas_casos': [{k: c[k] for k in ('carpeta', 'casos', 'anios')} for c in est['carpetas_casos']],
            'carpetas_plan': len(est['carpetas_plan']),
            'reprogramadas': sum(p['reprogramadas'] for p in est['carpetas_plan']),
            'redes_area': regla['redes_area'], 'carpetas_con_f121': regla['carpetas_con_f121'],
            'barras': len(regla['barras']), 'grupos': grupos, 'huecos': regla['huecos']}


def _escribir_analisis(carpeta: Path, analisis: Mapping[str, Any]) -> dict[str, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_json = carpeta / f'{ANALISIS}.json'
    publicar_duradero(ruta_json, json.dumps(analisis, ensure_ascii=False, indent=1, default=str) + '\n')
    libro = Workbook()
    hojas = {
        'Casos': (('carpeta', 'casos', 'anios', 'escenario_igual', 'fecha_en_su_anio'),
                  analisis['estructura']['carpetas_casos']),
        'Escenarios': (('carpeta', 'escenarios'), analisis['estructura']['carpetas_escenarios']),
        'Variaciones': (('carpeta', 'variaciones', 'periodo_plan', 'anios_etapa', 'reprogramadas',
                         'fuera_del_periodo'), analisis['estructura']['carpetas_plan']),
        'F-121 por caso': (('carpeta', 'caso', 'anio', 'barra', 'p_f121', 'grupo', 'total', 'red', 'cargas'),
                           [{**{k: c[k] for k in ('carpeta', 'caso', 'anio')}, **f,
                             'cargas': ', '.join(x['carga'] for x in f['cargas'])}
                            for c in analisis['comparacion']['casos'] for f in c['barras']]),
        'Regla': (('barra', 'grupo', 'motivo', 'estable', 'cargas', 'red', 'causa'),
                  [{'barra': b, **r, 'cargas': ', '.join(f'{x["carga"]} ({x.get("parte", "")})' for x in r['cargas'])}
                   for b, r in analisis['regla']['barras'].items()]),
    }
    primera = True
    for titulo, (columnas, filas) in hojas.items():
        hoja = libro.active if primera else libro.create_sheet(titulo)
        hoja.title, primera = titulo, False
        hoja.append(list(columnas))
        for c in hoja[1]:
            c.font = Font(bold=True)
        for f in filas:
            hoja.append([', '.join(map(str, f.get(k))) if isinstance(f.get(k), list) else f.get(k)
                         for k in columnas])
    bufer = io.BytesIO()
    libro.save(bufer)
    ruta_xlsx = carpeta / f'{ANALISIS}.xlsx'
    publicar_duradero(ruta_xlsx, bufer.getvalue())
    return {'json': str(ruta_json), 'xlsx': str(ruta_xlsx)}


# ------------------------------------------------------------------------------------- 107:RF-242 a RF-244
ANALISIS_BASE = 'analisis_base.json'


def analizar_base(raiz: Path | str, diagnostico: Mapping[str, Any], f100_anterior: Path | str, f100: Path | str, *,
                  proyecto: str, declaradas: Mapping[str, Sequence[str]] | None = None,
                  caso_origen: Mapping[str, str] | None = None,
                  en_barras: Mapping[str, str] | None = None) -> dict[str, Any]:
    """107:RF-242: qué cargas del ``.pfd`` base llevan cada barra del F-121 vigente, por el F-100 de su propio periodo y
    lo que declare el perfil (``declaradas``, barra → cargas; ``en_barras``, barra del F-121 → barra del modelo, con las
    cargas conectadas a ella en el caso de origen), y el caso del que sale la red (``{carpeta, caso}``). Queda en ``analisis_base.json``."""
    est = estructura_pfd.estructura(diagnostico)
    if caso_origen and not any((c['carpeta'], c['caso']) == (caso_origen['carpeta'], caso_origen['caso'])
                               for c in est['casos']):
        raise PitError(f'el .pfd base no tiene el caso {caso_origen["carpeta"]}\\{caso_origen["caso"]}')
    if en_barras:
        if not caso_origen:
            raise PitError('pit.digsilent.barras_f121 necesita pit.digsilent.caso_origen: sus cargas se leen en ese caso')
        repetidas = sorted(set(en_barras) & set(declaradas or {}))
        if repetidas:
            raise PitError(f'declaradas a la vez por carga y por barra en el perfil: {", ".join(repetidas)}')
        declaradas = {**(declaradas or {}), **estructura_pfd.cargas_en_barras(diagnostico, caso_origen, en_barras)}
    propias = estructura_pfd.barras_f121(leer_formato_publicado(f100_anterior, procedimiento.FORMATO_FLUJO))
    formato = leer_formato_publicado(f100, procedimiento.FORMATO_FLUJO)
    regla = estructura_pfd.regla_de_la_base(estructura_pfd.comparar_f121(diagnostico, propias),
                                            estructura_pfd.barras_f121(formato), declaradas)
    nombre_set = {str(f.get('barra')): str(f.get('set') or '') for f in formato.get('filas') or ()}
    cargas = {}
    for barra, r in regla['barras'].items():
        for x in r['cargas']:
            # Cada barra de carga, con su propio nombre de SET: el estudio suma lo que comparte SET en una sola barra.
            cargas[x['carga']] = {'barra_f121': barra, 'parte_f121': x['parte'],
                                  'set': f'{nombre_set.get(barra, "")} {barra}'.strip()
                                  + (f' {x["carga"]}' if len(r['cargas']) > 1 else '')}
    out = {'proyecto': proyecto, 'caso_origen': dict(caso_origen) if caso_origen else None, 'regla': regla,
           'cargas_area': cargas, 'f100': Path(f100).name, 'f100_anterior': Path(f100_anterior).name}
    _carpeta(raiz).mkdir(parents=True, exist_ok=True)
    publicar_duradero(_carpeta(raiz) / ANALISIS_BASE, json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    return out


def leer_analisis_base(raiz: Path | str, proyecto: str) -> dict[str, Any] | None:
    """El análisis de la base del espacio si es de ``proyecto``; el de otro modelo no vale para este."""
    ruta = _carpeta(raiz) / ANALISIS_BASE
    if not ruta.is_file():
        return None
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    return datos if datos.get('proyecto') == proyecto else None


# ------------------------------------------------------------------------------------- 107:RF-181, RF-182
def plan_de_construccion(analisis: Mapping[str, Any], f100: Path | str, *, copia: str, carpeta: str,
                         base: Mapping[str, Any] | None = None, obras: Sequence[Mapping[str, Any]] = (),
                         factor_potencia: float | None = None, exportar: str | None = None,
                         periodo: str | None = None, sobre_referencia: bool = False,
                         estudio: Mapping[str, Any] | None = None,
                         analisis_base: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """107:RF-181: el plan de ``tools/pit_pf.py`` sobre ``copia`` (la copia de trabajo del ``.pfd`` base, cuyo
    diagnóstico es ``base``): las variaciones del de referencia que la base no tiene, más ``obras`` (las del plan con su
    carpeta), la estructura de la referencia con el F-121 por la regla y, si se pide, el ``.pfd`` exportado.

    107:RF-186: una obra de ``obras`` sin carpeta va, si se da ``periodo``, en la del plan nuevo con la convención de
    la base (periodo y luego año, :func:`estructura_pfd.carpeta_de_obra`).

    107:RF-187: con ``sobre_referencia``, ``copia`` es una copia del propio de referencia: el guion le quita las
    variaciones del plan del ``periodo`` y no las repone; los casos de las carpetas que llevan el F-121 (diagnóstico y
    alternativas) conservan sus variaciones y reciben sus cargas del F-121; lo demás de la copia se queda como está.

    107:RF-241: las obras que entran son las del ``estudio`` por años del conversor (``estudio_por_anios.json``), con sus
    altas y bajas, en los casos «PIT/Año NN»: copiar del vigente el nombre y la fecha de sus obras no demuestra nada y
    dejaba variaciones vacías. Sin ``estudio``, la copia queda como la base sin las obras del periodo, y se dice.

    107:RF-244: sobre el ``.pfd`` base (el del periodo anterior) no se quita ninguna obra ni se copian las del vigente.
    Entran las del ``estudio`` y, con ``analisis_base``, los casos del diagnóstico con el F-121 vigente en las cargas de
    la base, cada uno copiado de su caso de origen."""
    barras = estructura_pfd.barras_f121(leer_formato_publicado(f100, procedimiento.FORMATO_FLUJO))
    quitar: list[dict[str, str]] = []
    if sobre_referencia:
        if not periodo:
            raise PitError('para construir sobre una copia del de referencia hace falta el periodo de sus obras')
        quitar = estructura_pfd.variaciones_del_plan(analisis['estructura'], periodo)
        claves = {(q['carpeta'], q['variacion']) for q in quitar}
        est_base = {**analisis['estructura'], 'variaciones': [
            v for v in analisis['estructura'].get('variaciones') or () if (v['carpeta'], v['variacion']) not in claves]}
    elif base is None:
        raise PitError('falta el diagnóstico del .pfd base sobre el que se construye')
    else:
        est_base = estructura_pfd.estructura(base)
    if sobre_referencia:
        de_ref = {'obras': [], 'huecos': [{'causa': (
            f'{len(quitar)} obras del plan {periodo} quitadas de la copia; ' + (
                'entran las del estudio del conversor' if (estudio or {}).get('obras') else
                'sin obras del estudio por años del conversor: la copia es la red base sin las obras del periodo'))}]}
    else:
        tiene = {(v['carpeta'], v['variacion']) for v in est_base.get('variaciones') or ()}
        faltan = [v for v in analisis['estructura'].get('variaciones') or ()
                  if (v['carpeta'], v['variacion']) not in tiene]
        de_ref = {'obras': [], 'huecos': [{'causa': (
            f'{len(faltan)} variaciones del vigente que la base no tiene no se copian (el diagnóstico no trae sus equipos); '
            + ('entran las obras del estudio del conversor' if (estudio or {}).get('obras') else
               'sin obras del estudio por años del conversor'))}]}
    propias = []
    for o in obras:
        o = dict(o)
        if not o.get('carpeta') and periodo and o.get('anio'):
            carpeta_obra = estructura_pfd.carpeta_de_obra(est_base, periodo, int(o['anio']))
            if carpeta_obra:
                o['carpeta'] = carpeta_obra
        if o.get('anio'):                                 # RF-166: su etapa, el 1 de enero de su año
            o.setdefault('variacion', o.get('obra'))
            o.setdefault('etapa', f'{int(o["anio"])}_{o["variacion"]}')
            o.setdefault('instante', obras_pfd.instante_de_activacion(int(o['anio'])))
        propias.append(o)
    todas = [*de_ref['obras'], *propias]
    # 107:RF-187: sobre el propio de referencia, cada caso con el reparto que tiene (no la regla única de la barra).
    por_caso = {(c['carpeta'], c['caso']): c['barras'] for c in (analisis.get('comparacion') or {}).get('casos') or ()
                } if sobre_referencia else None
    referencia, regla = analisis['estructura'], analisis['regla']
    if analisis_base is not None and not sobre_referencia:                                        # 107:RF-244
        diagnosticos = [c for c in regla.get('carpetas_con_f121') or () if _es_diagnostico(c)]
        anios = {int(a['anio']) for a in (estudio or {}).get('anios') or ()}
        referencia = {**referencia, 'casos': [c for c in referencia.get('casos') or () if c['carpeta'] in diagnosticos
                                              and (not anios or c.get('anio') in anios)]}
        regla = {**analisis_base['regla'], 'carpetas_con_f121': diagnosticos}
    rep = estructura_pfd.plan_de_reproduccion(referencia, regla, barras, obras=todas,
                                              factor_potencia=factor_potencia, por_caso=por_caso)
    rep['huecos'] = [*rep['huecos'], *de_ref['huecos']]
    if sobre_referencia:
        con = set(analisis['regla'].get('carpetas_con_f121') or ())
        rep['casos'] = [{**c, 'conservar': True} for c in rep['casos'] if c['carpeta'] in con]
    elif analisis_base is not None and analisis_base.get('caso_origen'):
        rep['caso_origen'] = dict(analisis_base['caso_origen'])
    if (estudio or {}).get('obras'):
        crear, por_anios = _obras_del_estudio(estudio, rep['casos'])                              # 107:RF-241
        todas = [*todas, *crear]
        rep['variaciones'] = [{k: o.get(k) for k in ('carpeta', 'variacion', 'etapa', 'instante', 'anio', 'obra')}
                              for o in todas]
    plan: dict[str, Any] = {'folder': carpeta, 'project': copia, 'obras_pfd': todas, 'estructura': rep}
    if quitar:
        plan['quitar_variaciones'] = quitar
    if (estudio or {}).get('obras'):
        plan.update(por_anios=por_anios, estudios=['ComLdf'])
    if exportar:
        plan['exportar_pfd'] = exportar
    return plan


def estudio_del_conversor(raiz: Path | str, area: str, periodo: str) -> dict[str, Any] | None:
    """107:RF-241: el estudio por años que el expediente del espacio dejó para el área y el periodo, o ``None``."""
    from .armado import ESTUDIO_POR_ANIOS

    ruta = Path(raiz) / 'expedientes_pit' / str(area) / str(periodo) / ESTUDIO_POR_ANIOS
    if not ruta.is_file():
        return None
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise PitError(f'{ruta.name}: no se lee ({exc}); vuelva a armar el expediente por años') from None


def _es_diagnostico(carpeta: str) -> bool:
    """La carpeta de casos que dice «diagnóstico», con tilde o sin ella: su nombre es del autor del ``.pfd``."""
    import unicodedata

    llano = ''.join(c for c in unicodedata.normalize('NFD', carpeta) if not unicodedata.combining(c)).lower()
    return 'diagnostico' in llano


def _obras_del_estudio(estudio: Mapping[str, Any], casos: Sequence[Mapping[str, Any]]) -> tuple[list[dict], dict]:
    """107:RF-241: las obras del estudio como variaciones con sus cambios, y sus casos por año. Cada año copia su caso de
    la carpeta del diagnóstico (la red sin alternativas); el nombre de la carpeta es del autor del ``.pfd``: vale la que
    dice «diagnóstico» y, si ninguna lo dice, se para en vez de elegir una alternativa cualquiera."""
    from .por_anio import plan_digsilent_por_anios

    carpetas = sorted({c['carpeta'] for c in casos if _es_diagnostico(c['carpeta'])})
    if len(carpetas) != 1:
        raise PitError(f'los casos de origen de cada año salen de la carpeta del diagnóstico y hay {len(carpetas)} '
                       f'con el F-121: {carpetas or sorted({c["carpeta"] for c in casos})}')
    plan = obras_pfd.plan_de_obras([], nuevas=estudio['obras'])
    crear = [o for o in plan['obras'] if o['accion'] == 'crear']
    vacias = [o['obra'] for o in crear if not o['cambios']]
    if vacias:
        raise PitError(f'obras del estudio sin altas ni bajas: {vacias}; no se crean variaciones vacías')
    por = plan_digsilent_por_anios(estudio, {c['anio']: c['caso'] for c in casos if c['carpeta'] == carpetas[0]})
    variacion_de = {o['obra']: o['variacion'] for o in crear}
    por['anios'] = [{**a, 'origen_carpeta': carpetas[0]} for a in por['anios']]
    por['obras'] = [{**o, 'variacion': variacion_de[o['obra']]} for o in por['obras'] if o['obra'] in variacion_de]
    por['avisos'] = [*por['avisos'], *plan['avisos']]
    return crear, por


def _escribir_diferencias(carpeta: Path, out: Mapping[str, Any]) -> str:
    """107:RF-189: el informe de diferencias en Excel, una fila por diferencia con su tipo, para descargar en la web."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    columnas = ('tipo', 'carpeta', 'caso', 'escenario', 'variacion', 'carga', 'original', 'construido', 'diferencia',
                'causa')
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Diferencias'
    hoja.append(list(columnas))
    for c in hoja[1]:
        c.font = Font(bold=True)
    for d in out['comparacion']['diferencias']:
        hoja.append([', '.join(map(str, d.get(k))) if isinstance(d.get(k), list) else d.get(k) for k in columnas])
    huecos = libro.create_sheet('Huecos')
    huecos.append(['barra', 'variacion', 'anio', 'causa'])
    for h in out.get('huecos') or ():
        huecos.append([h.get('barra'), h.get('variacion'), h.get('anio'), h.get('causa')])
    bufer = io.BytesIO()
    libro.save(bufer)
    ruta = carpeta / 'resultado.xlsx'
    publicar_duradero(ruta, bufer.getvalue())
    return str(ruta)


def cerrar_construccion(raiz: Path | str, analisis: Mapping[str, Any], informe: Mapping[str, Any]) -> dict[str, Any]:
    """107:RF-182: la estructura releída de la copia frente a la de referencia (misma estructura, sí o no, y las
    diferencias), la demanda del F-121 en sus casos con la misma regla, los huecos del plan y el ``.pfd`` resultante."""
    rel = (informe.get('estructura') or {}).get('diagnostico')
    out: dict[str, Any] = {'copia': (informe.get('copia') or {}).get('copia'), 'pfd': informe.get('pfd'),
                           'huecos': list(((informe.get('plan') or {}).get('estructura') or {}).get('huecos') or ()),
                           'sin_carga': (informe.get('estructura') or {}).get('sin_carga') or {},
                           'obras': list(informe.get('obras') or ()),                             # 107:RF-241
                           'casos_por_anios': informe.get('casos_por_anios'),
                           'error': informe.get('error')}
    carpeta = _carpeta(raiz)
    ruta_ref = carpeta / DIAGNOSTICO_REFERENCIA
    if rel:
        resultado = estructura_pfd.estructura(rel)
        out['comparacion'] = estructura_pfd.comparar_estructuras(analisis['estructura'], resultado)
        if ruta_ref.is_file():                                                                    # 107:RF-189
            regla = analisis.get('regla') or {}
            out['detalle'] = estructura_pfd.comparar_detalle(
                json.loads(ruta_ref.read_text(encoding='utf-8')), rel,
                carpetas=regla.get('carpetas_con_f121') or (), redes_area=regla.get('redes_area') or ())
            out['comparacion'] = {**out['comparacion'],
                                  'misma': out['comparacion']['misma'] and out['detalle']['misma'],
                                  'diferencias': [*out['comparacion']['diferencias'], *out['detalle']['diferencias']]}
    else:
        out['comparacion'] = {'misma': False, 'diferencias': [{'tipo': 'sin_relectura',
                                                               'causa': 'el guion no devolvió la estructura'}]}
    carpeta.mkdir(parents=True, exist_ok=True)
    publicar_duradero(carpeta / RESULTADO, json.dumps(out, ensure_ascii=False, indent=1, default=str) + '\n')
    ficheros = {'resultado_json': str(carpeta / RESULTADO), 'resultado_xlsx': _escribir_diferencias(carpeta, out)}
    por_tipo = dict(sorted(collections.Counter(d['tipo'] for d in out['comparacion']['diferencias']).items()))
    guardar_estado(raiz, construccion={'misma': out['comparacion']['misma'],
                                        'diferencias': len(out['comparacion']['diferencias']), 'por_tipo': por_tipo,
                                        'cargas_comparadas': (out.get('detalle') or {}).get('cargas_comparadas'),
                                        'cargas_iguales': (out.get('detalle') or {}).get('cargas_iguales'),
                                        'ficheros': ficheros,
                                        'pfd': (out.get('pfd') or {}).get('fichero'), 'error': out.get('error')})
    return out


# ------------------------------------------------------------------------------------------------ 107:RF-172
#: Qué hace el flujo del .pfd en cada paso de la secuencia de la norma (``procedimiento``, 107:RF-58), por su id.
_LO_DEL_PFD = {
    'demanda': 'el F-100 del espacio (F-121 por barra)',
    'red': 'el .pfd importado o elegido, en una copia de trabajo',
    'diagnostico': 'la estructura del .pfd de referencia y su F-121 por caso',
    'alternativas': 'las obras del plan como variaciones por carpeta de plan',
    'evaluacion': 'los casos por año con su demanda',
    'programacion': 'cada obra con su etapa en su año',
    'expediente': 'el .pfd resultante y su comparación con el de referencia',
}


def estado_del_flujo(raiz: Path | str, pasos: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """107:RF-172: cada paso de la secuencia de la norma con su numeral y el estado del flujo del ``.pfd`` (hecho,
    listo o falta). 107:RF-204: la demanda está hecha cuando el F-100 trae el F-121; sin él, el diagnóstico «espera»
    con su motivo."""
    est = leer_estado(raiz)
    f100 = f100_del_espacio(raiz)
    f121 = f121_del_f100(raiz, f100)
    hecho = {
        'demanda': f121['listo'],
        'red': bool(est.get('referencia') or est.get('base')),
        'diagnostico': bool(est.get('analisis')),
        'alternativas': bool(est.get('construccion')),
        'evaluacion': bool(est.get('construccion')),
        'programacion': bool(est.get('construccion')),
        'expediente': bool((est.get('construccion') or {}).get('pfd')),
    }
    out, anterior = [], True
    for p in pasos:
        pid = p.get('id')
        if pid not in _LO_DEL_PFD:
            continue
        estado = 'hecho' if hecho.get(pid) else ('listo' if anterior else 'falta')
        paso = {'id': pid, 'nombre': p.get('nombre'), 'numeral': p.get('numeral'), 'estado': estado,
                'que': _LO_DEL_PFD[pid]}
        if pid == 'diagnostico' and f100 is not None and not hecho[pid] and not f121['listo']:
            paso.update(estado='espera', motivo=f121['motivo'])
        anterior = bool(hecho.get(pid))
        out.append(paso)
    return out
