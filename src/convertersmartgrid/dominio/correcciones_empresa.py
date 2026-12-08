"""039:RF-39, RF-51: el registro común de las correcciones de los medidores de la empresa del perfil.

Un medidor es de la empresa, no de un espacio ni de un camino del conversor: su corrección vale para toda lectura de su
hoja (calibración, recalibración, escaneo, instante del sistema, valle, crecimiento, pronóstico y proyección). Nasca
(2026-12-08): la calibración usaba las de L-LL122, L-LL123, L-LL124 y B-LL1T1 (factor 0,1 y valor absoluto), pero el
pronóstico, el crecimiento, el valle y el instante del sistema leían las hojas sin ellas, diez veces más altas y con el
signo cambiado; cada camino nuevo las olvidaba y la corrección «se repetía» (usuario: «se ha corregido más de tres
veces»). El registro vive aquí para que cualquier capa lo lea, y ``aplicacion.demanda_medida.Cabecera`` lo aplica sin que
nadie se lo pase (039:RF-56).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from .util import write_json_atomic

#: Las listas de correcciones que son de la empresa y no del espacio.
CORRECCIONES_DE_EMPRESA = ('correcciones_cabecera', 'correcciones_medidor')


def ruta_del_registro() -> Path:
    """El fichero de las correcciones de los medidores de la empresa del perfil, común a todos los espacios."""
    from .perfil_empresa import PerfilError, datos_perfil
    from .runtime_paths import raiz_componente

    try:
        datos = datos_perfil()
    except PerfilError:
        datos = {}
    clave = re.sub(r'[^A-Za-z0-9_-]+', '_', str(datos.get('codigo_empresa') or datos.get('empresa') or 'sin_perfil'))
    return raiz_componente('_empresa', 'CSG_EMPRESA_DATA') / f'{clave}_correcciones.json'


def espacios_para_el_registro() -> list[Path]:
    """Los ``workspace.json`` de las carpetas de datos de la web (la propia y la heredada), para el primer llenado."""
    from .runtime_paths import raiz_datos_web, raiz_de_datos_heredados

    raices = {raiz_datos_web(), raiz_de_datos_heredados() / 'output' / 'web'}
    return sorted({f for r in raices if r.is_dir() for f in r.glob('*/workspace.json')})


def sin_repetir(filas: Iterable[Mapping]) -> list[dict]:
    """Por la fecha de registro (la última manda, RF-26) y sin la misma corrección dos veces."""
    vistas, out = set(), []
    for x in sorted(filas, key=lambda y: str(y.get('registrada') or '')):
        clave = json.dumps(dict(x), sort_keys=True, ensure_ascii=False, default=str)
        if clave not in vistas:
            vistas.add(clave)
            out.append(dict(x))
    return out


def escribir_registro(registro: Mapping[str, Iterable[Mapping]]) -> None:
    ruta = ruta_del_registro()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, {k: [dict(x) for x in registro.get(k) or []] for k in CORRECCIONES_DE_EMPRESA})


def leer_registro() -> dict[str, list[dict]]:
    """El registro común; la primera vez se llena con las correcciones ya registradas en los espacios."""
    ruta = ruta_del_registro()
    if ruta.is_file():
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
            return {k: [dict(x) for x in datos.get(k) or [] if isinstance(x, dict)] for k in CORRECCIONES_DE_EMPRESA}
        except (OSError, ValueError):
            pass
    registro: dict[str, list[dict]] = {k: [] for k in CORRECCIONES_DE_EMPRESA}
    for f in espacios_para_el_registro():
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for k in CORRECCIONES_DE_EMPRESA:
            registro[k] += [dict(x) for x in d.get(k) or [] if isinstance(x, dict)]
    registro = {k: sin_repetir(v) for k, v in registro.items()}
    escribir_registro(registro)
    return registro


def al_registro(lista: str, fila: Mapping) -> None:
    """Añade una corrección al registro común (la del espacio la guarda quien la registra)."""
    registro = leer_registro()
    registro[lista] = sin_repetir([*registro.get(lista, []), dict(fila)])
    escribir_registro(registro)


def reglas_por_alimentador() -> list[dict]:
    """039:RF-57: las reglas del perfil de la empresa que corrigen las hojas de los medidores por el prefijo de su
    alimentador (``correcciones_por_alimentador``). Sin perfil o sin reglas, ninguna: todo se lee tal cual (factor 1)."""
    from .perfil_empresa import PerfilError, datos_perfil

    try:
        reglas = datos_perfil().get('correcciones_por_alimentador') or []
    except PerfilError:
        return []
    return [dict(r) for r in reglas if isinstance(r, Mapping) and str(r.get('prefijo') or '').strip()]


def correccion_por_regla(alimentador: str, medidor: str, reglas: Iterable[Mapping]) -> dict | None:
    """039:RF-57: la corrección de ``medidor`` por la regla del prefijo de su ``alimentador`` (la de prefijo más largo),
    con la forma de una registrada (039:RF-26), o None. «Central NA205» cuenta como NA205."""
    nombre = str(alimentador or '').strip()
    if nombre.lower().startswith('central '):
        nombre = nombre[len('central '):].strip()
    nombre = nombre.upper()
    suyas = [r for r in reglas if nombre.startswith(str(r.get('prefijo')).strip().upper())]
    if not suyas or not medidor:
        return None
    r = max(suyas, key=lambda x: len(str(x.get('prefijo')).strip()))
    return {'medidor': medidor, 'factor': float(r.get('factor') or 1.0), 'absoluto': bool(r.get('absoluto')),
            'desde': str(r.get('desde') or ''), 'motivo': str(r.get('motivo') or f"regla del prefijo {r.get('prefijo')}"),
            'regla': str(r.get('prefijo'))}


def huella_de_correcciones(lista: str = 'correcciones_cabecera') -> str:
    """039:RF-56: la huella de las correcciones registradas de la empresa; lo leído con otras ya no está al día.

    El dataset del pronóstico la guarda: con una corrección nueva (o uno armado antes de que el pronóstico las aplicara,
    sin huella) queda desactualizado y se regenera en reposo, como con una regla de formato nueva (089:RF-110).
    """
    import hashlib

    # La que manda de cada medidor (la última registrada, RF-26): registrar otra vez la misma no cambia lo que se lee.
    vigentes: dict[str, dict] = {}
    for x in correcciones_de_la_empresa(lista):
        clave = str(x.get('medidor') or x.get('codigo') or '').strip()
        vigentes[clave] = {k: x.get(k) for k in ('factor', 'absoluto', 'desde')}
    # 039:RF-57: también las reglas del perfil por prefijo de alimentador: cambian lo que se lee igual que una registrada.
    texto = json.dumps({'medidores': vigentes, 'reglas': reglas_por_alimentador() if lista == 'correcciones_cabecera'
                        else []}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def correcciones_de_la_empresa(lista: str = 'correcciones_cabecera') -> list[dict]:
    """039:RF-56: las correcciones registradas de la empresa del perfil, por fecha de registro (la última manda).

    Es lo que aplica por defecto toda lectura de una hoja de medidor: quien no tiene espacio (el pronóstico, el
    crecimiento, el valle, un guion) no puede leerla en crudo por olvido.
    """
    try:
        return list(leer_registro().get(lista, []))
    except OSError:
        return []
