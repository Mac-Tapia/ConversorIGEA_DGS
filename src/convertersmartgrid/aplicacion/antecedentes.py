"""El catálogo de antecedentes del espacio y su lectura: qué PIDE, VAD o VNR aprobado es la referencia de un estudio
nuevo (spec 116; 072:RF-77, RF-78, RF-80, RF-84).

- Cada antecedente es un fichero que ya está en el equipo (un libro de cálculo, una cartera de obras, un paquete
  VNR-GIS) con su entregable, su periodo, la empresa de su procedencia, su rol y su sha256. No se copia: los
  expedientes pesan cientos de MB y ya los custodia su carpeta (y, para el PIDE, el dataset de ``pide_dataset``).
- El índice va en ``<espacio>/fuentes/antecedentes.json``, junto al de ``fuentes_empresa``, con la misma escritura
  atómica y la misma regla de periodo: el aprobado de periodo más reciente es el vigente y el de antes queda, sin
  borrarse, como antecedente (memoria «ficheros reemplazables por periodo»).
- La lista de antecedentes de un equipo va en una configuración local (``config/antecedentes.json``, fuera de git;
  ejemplo en ``config/antecedentes.example.json``) y la registra ``tools/antecedentes.py``.

Ningún nombre de empresa, periodo ni ruta de un antecedente está en el código (116:RF-17).
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..dominio.antecedentes import (
    ENTREGABLES,
    ROLES,
    AntecedenteError,
    ObraCartera,
    comparar_cifras,
    familia_de_obra,
    normalizar_alimentador,
)
from ..dominio.util import sha256_file, write_json_atomic
from .fuentes_empresa import CARPETA

INDICE = 'antecedentes.json'
ESQUEMA = 'antecedentes_v1'
#: La configuración local de los antecedentes del equipo (072:RF-195).
VARIABLE_CONFIGURACION = 'CSG_ANTECEDENTES'
#: 072:RF-80: diferencia, en la moneda de la cartera, por encima de la cual el total leído no es el de control.
TOLERANCIA_CONTROL = 0.005
#: Filas en las que se busca la cabecera de una cartera: los anexos ponen el título y la sede encima.
FILAS_DE_CABECERA = 30


@dataclass(frozen=True)
class Antecedente:
    """Un antecedente registrado (116:RF-1)."""

    id: str
    entregable: str
    periodo: str
    empresa: str
    rol: str
    ruta: str
    sha256: str
    registrado: str
    vigente: bool = False
    nota: str = ''
    #: Hoja de la cartera o del resultado, si el libro tiene varias que la parecen.
    hoja: str = ''
    #: La alternativa de la cartera (la elegida de un PIDE, ALT1…), si el libro es de una.
    alternativa: str = ''
    #: 072:RF-80: total con que se comprueba lo leído, con su cita en ``nota``.
    total_control: float | None = None
    #: 116:RF-7: celdas de resultado declaradas: ``clave``, ``hoja`` y ``celda`` (A1).
    celdas: tuple[Mapping[str, str], ...] = ()
    #: 116:RF-22: los libros de entrada del cálculo vigente (``clase``, ``ruta`` y ``sha256``), como los «Inputs VAD»
    #: de OPEX, demanda y capex del VAD: se registran con su huella, sin copiarlos, y se verifican con el antecedente.
    insumos: tuple[Mapping[str, str], ...] = ()

    @property
    def origen(self) -> str:
        """116:RF-14: el rótulo de una cifra tomada de este antecedente."""
        return f'antecedente {self.entregable} {self.periodo} {self.sha256[:16]}'


def _ruta_indice(raiz: Path | str) -> Path:
    return Path(raiz) / CARPETA / INDICE


def _leer(raiz: Path | str) -> list[dict]:
    ruta = _ruta_indice(raiz)
    if not ruta.is_file():
        return []
    return list(json.loads(ruta.read_text(encoding='utf-8')).get('antecedentes') or [])


def _de_fila(f: Mapping[str, Any]) -> Antecedente:
    datos = dict(f)
    datos['celdas'] = tuple(dict(c) for c in datos.get('celdas') or ())
    datos['insumos'] = tuple(dict(c) for c in datos.get('insumos') or ())
    return Antecedente(**datos)


def _marcar_vigentes(filas: list[dict]) -> None:
    """116:RF-4: de cada entregable y empresa, solo el aprobado de periodo más reciente (y, a igual periodo, el último
    registrado) es vigente."""
    grupos: dict[tuple[str, str], list[dict]] = {}
    for f in filas:
        f['vigente'] = False
        if f['rol'] == 'aprobado':
            grupos.setdefault((f['entregable'], f['empresa']), []).append(f)
    for lista in grupos.values():
        max(lista, key=lambda f: (str(f['periodo']), f['registrado']))['vigente'] = True


def registrar(raiz: Path | str, entregable: str, ruta: Path | str, *, periodo: str, empresa: str, rol: str,
              nota: str = '', hoja: str = '', alternativa: str = '', total_control: float | None = None,
              celdas: Iterable[Mapping[str, str]] = (), sha256: str | None = None,
              insumos: Mapping[str, str | Path] | None = None) -> Antecedente:
    """116:RF-1, RF-2, RF-4: registra ``ruta`` como antecedente, con la huella de sus bytes y sin copiarlo.

    Si ``sha256`` se declara (de la configuración o del manifiesto del dataset PIDE), tiene que ser la del fichero.
    El mismo fichero (misma huella, entregable y periodo) no se duplica: se actualizan sus datos.
    """
    if entregable not in ENTREGABLES:
        raise AntecedenteError(f'entregable desconocido: {entregable!r}; los válidos son {", ".join(ENTREGABLES)}')
    if rol not in ROLES:
        raise AntecedenteError(f'rol desconocido: {rol!r}; los válidos son {", ".join(ROLES)}')
    for nombre, valor in (('periodo', periodo), ('empresa', empresa)):
        if not str(valor or '').strip():
            raise AntecedenteError(f'un antecedente necesita su {nombre}')
    origen = Path(ruta)
    if not origen.is_file():
        raise AntecedenteError(f'no está el fichero {origen}')
    huella = sha256_file(origen)
    if sha256 and sha256.lower() != huella:
        raise AntecedenteError(f'{origen.name}: el sha256 declarado {sha256[:16]}… no es el del fichero '
                               f'{huella[:16]}…')
    for c in celdas:
        # 116:RF-20: «suma» (varias celdas de la hoja) en vez de «celda», y un «factor» opcional.
        if not all(str(c.get(k) or '').strip() for k in ('clave', 'hoja')) or not (
                str(c.get('celda') or '').strip() or (isinstance(c.get('suma'), (list, tuple)) and c.get('suma'))):
            raise AntecedenteError(f'celda de resultado incompleta (clave, hoja y celda o suma): {dict(c)!r}')
        if c.get('factor') is not None and not isinstance(c.get('factor'), (int, float)):
            raise AntecedenteError(f'el factor de una celda de resultado es un número: {dict(c)!r}')
    libros = []
    for clase, r in (insumos or {}).items():           # 116:RF-22: cada libro de entrada con su huella
        if not str(clase or '').strip() or not Path(r).is_file():
            raise AntecedenteError(f'insumo {clase!r} del antecedente: no está el fichero {r}')
        libros.append({'clase': str(clase), 'ruta': str(Path(r).resolve()), 'sha256': sha256_file(Path(r))})
    filas = _leer(raiz)
    fila = {'id': huella[:16], 'entregable': entregable, 'periodo': str(periodo).strip(),
            'empresa': str(empresa).strip(), 'rol': rol, 'ruta': str(origen.resolve()), 'sha256': huella,
            'registrado': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'vigente': False,
            'nota': nota, 'hoja': hoja, 'alternativa': alternativa,
            'total_control': None if total_control is None else float(total_control),
            'celdas': [dict(c) for c in celdas], 'insumos': libros}
    existente = next((f for f in filas if f['sha256'] == huella and f['entregable'] == entregable
                      and f['periodo'] == fila['periodo']), None)
    if existente is not None:
        fila['registrado'] = existente['registrado']
        filas[filas.index(existente)] = fila
    else:
        filas.append(fila)
    _marcar_vigentes(filas)
    write_json_atomic(_ruta_indice(raiz), {'esquema': ESQUEMA, 'antecedentes': filas})
    return _de_fila(next(f for f in filas if f is fila))


def listar(raiz: Path | str, entregable: str | None = None) -> list[Antecedente]:
    return [_de_fila(f) for f in _leer(raiz) if entregable is None or f['entregable'] == entregable]


def vigente(raiz: Path | str, entregable: str, empresa: str | None = None) -> Antecedente | None:
    """116:RF-5: el aprobado vigente del entregable (de la empresa, si se da; sin ella, el de periodo más reciente)."""
    candidatos = [a for a in listar(raiz, entregable) if a.vigente and (empresa is None or a.empresa == empresa)]
    return max(candidatos, key=lambda a: (a.periodo, a.registrado)) if candidatos else None


def verificar(a: Antecedente) -> str:
    """116:RF-3: vacío si el fichero sigue en su ruta con la misma huella; si no, el motivo."""
    ruta = Path(a.ruta)
    if not ruta.is_file():
        return f'el antecedente {a.entregable} {a.periodo} no está en su ruta {a.ruta}'
    huella = sha256_file(ruta)
    if huella != a.sha256:
        return (f'el antecedente {a.entregable} {a.periodo} cambió: su huella registrada era {a.sha256[:16]}… y la de '
                f'{a.ruta} es {huella[:16]}…')
    for i in a.insumos:                                  # 116:RF-22
        r = Path(str(i.get('ruta') or ''))
        if not r.is_file() or sha256_file(r) != i.get('sha256'):
            return (f'el insumo {i.get("clase")} del antecedente {a.entregable} {a.periodo} ya no está en {r} o '
                    'cambió su huella')
    return ''


def referencia(raiz: Path | str, entregable: str, empresa: str | None = None) -> tuple[Antecedente | None, str]:
    """116:RF-3, RF-5: el vigente que sirve de referencia, o ``None`` con el aviso; el estudio sigue igual."""
    a = vigente(raiz, entregable, empresa)
    if a is None:
        return None, f'sin referencia: no hay ningún {entregable} aprobado registrado como antecedente'
    motivo = verificar(a)
    if motivo:
        return None, f'{motivo}: no se usa como referencia'
    return a, ''


def ruta_configuracion(environ: Mapping[str, str] | None = None, *, perfil: Mapping | None = None) -> str | None:
    """072:RF-195: la configuración de antecedentes del equipo: ``CSG_ANTECEDENTES``, la del perfil de empresa
    (``antecedentes``) o ``<raíz de datos>/datasets/antecedentes.json``; ``None`` si no hay ninguna.

    El 2026-12-21 la web armó el corpus de conocimiento sin los PIDE, SICODI y VNR elaborados porque su lanzador no
    definía la variable, aunque la configuración estaba en el equipo. Una variable puesta manda aunque su fichero no
    exista: así el error se ve en vez de leer otra configuración sin decirlo."""
    import os
    env = os.environ if environ is None else environ
    if dicha := (env.get(VARIABLE_CONFIGURACION) or '').strip():
        return dicha
    if perfil is None:
        try:
            from ..dominio.perfil_empresa import ruta_perfil_activo
            ruta = ruta_perfil_activo()
            perfil = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
        except (OSError, ValueError):
            perfil = {}
    if del_perfil := str((perfil or {}).get('antecedentes') or '').strip():
        return del_perfil
    from ..dominio.runtime_paths import ruta_datos
    try:
        comun = ruta_datos('datasets', INDICE, environ=env)
    except (OSError, ValueError):
        return None
    return str(comun) if comun.is_file() else None


def leer_configuracion(ruta: Path | str) -> list[dict]:
    datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    lista = datos.get('antecedentes') if isinstance(datos, dict) else datos
    if not isinstance(lista, list):
        raise AntecedenteError(f'{Path(ruta).name}: se espera {{"antecedentes": [...]}}')
    return lista


def registrar_configuracion(raiz: Path | str, ruta: Path | str) -> tuple[list[Antecedente], list[str]]:
    """116:RF-6: registra cada antecedente de la configuración local; el que no se puede, se dice y sigue."""
    hechos, avisos = [], []
    campos = ('periodo', 'empresa', 'rol', 'nota', 'hoja', 'alternativa', 'total_control', 'celdas', 'sha256',
              'insumos')
    for i, d in enumerate(leer_configuracion(ruta), 1):
        try:
            hechos.append(registrar(raiz, str(d.get('entregable') or ''), Path(str(d.get('ruta') or '')),
                                    **{k: d[k] for k in campos if d.get(k) is not None}))
        except (AntecedenteError, OSError, TypeError) as exc:
            avisos.append(f'antecedente {i}: {exc}')
    return hechos, avisos


# ------------------------------------------------------------------ celdas del vigente (116:RF-7, RF-12)
def _indices_de_celda(celda: str) -> tuple[int, int]:
    m = re.fullmatch(r'\$?([A-Za-z]{1,3})\$?(\d+)', celda.strip())
    if not m:
        raise AntecedenteError(f'celda no válida: {celda!r} (se espera la forma A1)')
    columna = 0
    for letra in m.group(1).upper():
        columna = columna * 26 + ord(letra) - ord('A') + 1
    return int(m.group(2)) - 1, columna - 1


def leer_celdas(a: Antecedente) -> tuple[dict[str, float | None], dict[str, str]]:
    """116:RF-7: el valor de cada celda de resultado declarada del vigente y su cita (libro › hoja › celda)."""
    from .demanda_medida import abrir_libro, filas_de_hoja

    if not a.celdas:
        raise AntecedenteError(f'el antecedente {a.entregable} {a.periodo} no declara celdas de resultado: no hay '
                               'nada que comparar')
    libro = abrir_libro(Path(a.ruta))
    por_hoja: dict[str, list[list[Any]]] = {}
    valores: dict[str, float | None] = {}
    citas: dict[str, str] = {}
    for c in a.celdas:
        hoja = str(c['hoja'])
        if hoja not in libro.sheet_names:
            raise AntecedenteError(f'{Path(a.ruta).name}: no tiene la hoja {hoja!r}; tiene {", ".join(libro.sheet_names)}')
        filas = por_hoja.setdefault(hoja, filas_de_hoja(libro, hoja))
        # 116:RF-20: el vigente de la empresa de prueba da el VNR de un sistema en tres celdas (MT, BT y SED) y algún
        # total en USD, no en miles: se suman las de «suma» y se aplica el «factor», y la cita las nombra todas.
        nombres = [str(x) for x in c['suma']] if c.get('suma') else [str(c['celda'])]
        suma: float | None = 0.0
        for nombre in nombres:
            f, col = _indices_de_celda(nombre)
            v = filas[f][col] if f < len(filas) and col < len(filas[f]) else None
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                suma = None
                break
            suma += float(v)
        factor = c.get('factor')
        valores[str(c['clave'])] = None if suma is None else (suma * float(factor) if factor is not None else suma)
        cita = '+'.join(n.upper() for n in nombres) + (f' × {factor}' if factor is not None else '')
        citas[str(c['clave'])] = f"{Path(a.ruta).name} › {hoja} › {cita}"
    return valores, citas


def comparar_con_vigente(raiz: Path | str, entregable: str, nuevo: Mapping[str, Any], *, empresa: str | None = None,
                         causas: Mapping[str, str] | None = None,
                         tolerancia_rel: float | None = None) -> dict[str, Any]:
    """116:RF-7 a RF-10: el cálculo nuevo frente a las celdas declaradas del vigente, con su antecedente."""
    a, aviso = referencia(raiz, entregable, empresa)
    if a is None:
        raise AntecedenteError(aviso)
    vigente_, citas = leer_celdas(a)
    comparacion = comparar_cifras(nuevo, vigente_, causas=causas, citas=citas, tolerancia_rel=tolerancia_rel)
    comparacion['antecedente'] = {k: v for k, v in asdict(a).items() if k != 'celdas'} | {'origen': a.origen}
    return comparacion


def cifras_del_resultado(datos: Mapping[str, Any]) -> dict[str, float | None]:
    """116:RF-21: las cifras del cálculo nuevo desde lo que deja el conversor: el resultado del estudio VNR de la web
    (``resultado_vnr.json``: cada formato con su total en miles, «formato|total» como ``cifras_de_vnr``) o, si no es
    eso, el JSON ``{clave: valor}`` de siempre."""
    formatos = datos.get('formatos')
    if isinstance(formatos, Mapping) and all(isinstance(f, Mapping) for f in formatos.values()):
        return {f'{hoja}|total': (None if f.get('total_miles') is None else float(f['total_miles']))
                for hoja, f in formatos.items()}
    if isinstance(datos.get('sistemas'), Mapping) and isinstance(datos.get('empresa'), list):
        return cifras_de_vad(datos)                       # 116:RF-23: el resultados_vad.json de la línea del VAD
    return dict(datos)


def cifras_del_libro_vnr(ruta: Path | str) -> dict[str, float | None]:
    """116:RF-21: las cifras del libro de formatos del VNR que deja el conversor (``vnr/formatos_vnr.xlsx``): de cada
    hoja, cada fila con su cantidad («hoja|grupo ítem|cantidad») y su subtotal en miles («hoja|grupo ítem|miles»), y su
    total («hoja|total»). El grupo va en la clave porque el ítem se repite (A1 es la red aérea MT y la SED monoposte).
    Caso real (2026-12-09): con partidas sin costo el subtotal no existe, pero la cantidad sí, y es lo que se compara."""
    from .demanda_medida import abrir_libro, filas_de_hoja

    libro = abrir_libro(Path(ruta))
    cifras: dict[str, float | None] = {}
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        cab = next((i for i, f in enumerate(filas) if len(f) > 1 and _rotulo(f[0]) == 'GRUPO'
                    and _rotulo(f[1]) == 'ITEM'), None)
        if cab is None:
            continue
        nombres = [_rotulo(x) for x in filas[cab]]
        col_cant = next((j for j, n in enumerate(nombres) if n.startswith('CANTIDAD')), None)
        col_sub = next((j for j, n in enumerate(nombres) if n.startswith('SUBTOTAL')), None)
        for f in filas[cab + 1:]:
            if len(f) > 2 and _rotulo(f[2]) == 'TOTAL':
                cifras[f'{hoja}|total'] = _num(f[col_sub]) if col_sub is not None and col_sub < len(f) else None
                break
            if not f or not str(f[0] or '').strip() or len(f) < 2:
                continue
            clave = f'{hoja}|{str(f[0]).strip()} {str(f[1]).strip()}'
            for col, sufijo in ((col_cant, 'cantidad'), (col_sub, 'miles')):
                if col is not None:
                    cifras[f'{clave}|{sufijo}'] = _num(f[col]) if col < len(f) else None
    if not cifras:
        raise AntecedenteError(f'{Path(ruta).name}: ninguna hoja con la cabecera «Grupo | Ítem» de los formatos del VNR')
    return cifras


def cifras_de_vad(resultado: Any) -> dict[str, float | None]:
    """116:RF-12, RF-23: el resultado del VAD (``resultados_vad.ResultadoVad``, o el ``resultados_vad.json`` que deja la
    línea) por «sistema|concepto» y «empresa|concepto», y su valor mensual en «…|mensual»: el de los VAD (TdR 8.2 a
    8.4, la anualidad con el factor mensual y el OyM entre 12) y el cargo fijo entre 12 (TdR 8.1: no lleva anualidad).

    Caso real (2026-12-09): el VAD vigente de la empresa de prueba publica USD/kW-mes y USD/cliente-mes; el anual por
    kW y año no se podía comparar con él."""
    def campo(v: Any, k: str) -> Any:
        return v.get(k) if isinstance(v, Mapping) else getattr(v, k, None)

    def poner(prefijo: str, v: Any) -> None:
        concepto, valor = campo(v, 'concepto'), campo(v, 'valor')
        mensual = campo(v, 'mensual')
        if valor is None and campo(v, 'parcial') is not None:     # 116:RF-24, 108:RF-155: con su causa declarada
            valor, mensual = campo(v, 'parcial'), campo(v, 'parcial_mensual')
        cifras[f'{prefijo}|{concepto}'] = valor
        if str(concepto).startswith('VAD'):
            cifras[f'{prefijo}|{concepto}|mensual'] = mensual
        elif str(concepto).startswith('CF'):
            cifras[f'{prefijo}|{concepto}|mensual'] = None if valor is None else float(valor) / 12

    cifras: dict[str, float | None] = {}
    sistemas = resultado.get('sistemas') if isinstance(resultado, Mapping) else None
    if isinstance(sistemas, Mapping):
        for s, valores in sistemas.items():
            for v in valores:
                poner(str(s), v)
        for v in resultado.get('empresa') or ():
            poner('empresa', v)
        return cifras
    for s in resultado.sistemas:
        for v in s.valores:
            poner(s.sistema, v)
    for v in resultado.empresa:
        poner('empresa', v)
    return cifras


def causas_de_vad(resultado: Any) -> dict[str, str]:
    """116:RF-24: la causa de cada cifra de la empresa que el VAD no da entera, con el motivo que dejó el cálculo: el
    del parcial ponderado (108:RF-155: qué sistemas entran y cuáles faltan) o el del hueco. Va a la comparación como
    causa declarada, junto a las de ``--causas``."""
    def campo(v: Any, k: str) -> Any:
        return v.get(k) if isinstance(v, Mapping) else getattr(v, k, None)

    empresa = resultado.get('empresa') if isinstance(resultado, Mapping) else getattr(resultado, 'empresa', ())
    causas: dict[str, str] = {}
    for v in empresa or ():
        if campo(v, 'valor') is not None:
            continue
        parcial = campo(v, 'parcial') is not None
        motivo = str(campo(v, 'motivo_parcial' if parcial else 'motivo') or '')
        if motivo:
            concepto = campo(v, 'concepto')
            causas[f'empresa|{concepto}'] = causas[f'empresa|{concepto}|mensual'] = motivo
    return causas


def cifras_de_vnr(formatos: Iterable[Any]) -> dict[str, float | None]:
    """116:RF-12, RF-21: los formatos del VNR (``vnr_guia.Formato``) por «formato|grupo ítem|cantidad», «formato|grupo
    ítem|miles» y «formato|total», en miles. Con un B1
    por sector y un C1 por sistema (108:RF-85) el formato va con su clave («B1 2|total»): uno no pisa al otro."""
    cifras: dict[str, float | None] = {}
    for f in formatos:
        hoja = getattr(f, 'hoja', f.codigo)
        for fila in f.filas:
            # 116:RF-21: las claves del libro (``cifras_del_libro_vnr``), con el grupo: con «A1|A1» la red aérea MT y
            # la SED monoposte se pisaban, y la comparación de la web no casaba con las celdas del vigente.
            clave = f'{hoja}|{fila.grupo} {fila.item}'
            cifras[f'{clave}|cantidad'] = getattr(fila, 'cantidad', None)
            cifras[f'{clave}|miles'] = fila.subtotal_miles
        cifras[f'{hoja}|total'] = f.total_miles
    return cifras


# ------------------------------------------------------------------ cartera de un PIDE (072:RF-77, RF-78, RF-80)
def _rotulo(v: Any) -> str:
    t = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().upper()
    return re.sub(r'\s+', ' ', t).strip()


def _columnas(fila: Sequence[Any]) -> dict[str, Any] | None:
    """Las columnas de una fila de cabecera de cartera por sus rótulos; ``None`` si no lo es (072:RF-77)."""
    r = [_rotulo(c) for c in fila]
    col: dict[str, Any] = {}
    for i, t in enumerate(r):
        if not t:
            continue
        if 'ALIMENTADOR' in t and 'alimentador' not in col and 'NOMBRE' not in t:
            col['alimentador'] = i
        elif (t.startswith('ANO') or t == 'ANIO' or t.startswith('ANO ')) and 'anio' not in col:
            col['anio'] = i
        elif 'COSTO' in t and 'TOTAL' in t and 'total' not in col:
            col['total'] = i
        elif ('CODIGO' in t and 'SISTEMA' not in t and 'MODULO' not in t) and 'codigo' not in col:
            col['codigo'] = i
        elif t == 'ITEM' and 'item' not in col:
            col['item'] = i
        elif any(p in t for p in ('NOMBRE', 'DESCRIPCION', 'EQUIPAMIENTO', 'PROYECTO')) and 'nombre' not in col:
            col['nombre'] = i
        elif t.startswith('SISTEMA') and 'sistema' not in col:
            col['sistema'] = i
    if not {'alimentador', 'anio', 'total'} <= set(col):
        return None
    col['componentes'] = {i: str(fila[i]).strip() for i, t in enumerate(r)
                          if 'COSTO' in t and i != col['total'] and 'TOTAL' not in t and ('US$' in t or '$' in t)}
    return col


def _anio(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        m = re.fullmatch(r'\s*(\d{2}|\d{4})\s*', v)
        v = int(m.group(1)) if m else None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if not isinstance(v, int):
        return None
    if 0 <= v < 100:
        return 2000 + v
    return v if 1900 <= v <= 2200 else None


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)) and math.isfinite(v):
        return float(v)
    return None


def _obras_de_hoja(filas: list[list[Any]], hoja: str, base: Mapping[str, Any], alternativa: str
                   ) -> tuple[list[ObraCartera], list[str]] | None:
    for n, fila in enumerate(filas[:FILAS_DE_CABECERA]):
        col = _columnas(fila)
        if col is not None:
            break
    else:
        return None
    obras, avisos = [], []
    for k, f in enumerate(filas[n + 1:], start=n + 2):
        celdas = [c for c in f if str(c if c is not None else '').strip()]
        if not celdas:
            continue
        if _rotulo(celdas[0]).startswith(('NOTA', 'TOTAL')):
            break

        def valor(clave: str) -> Any:
            i = col.get(clave)
            return f[i] if i is not None and i < len(f) else None

        alims, anio, costo = normalizar_alimentador(valor('alimentador')), _anio(valor('anio')), _num(valor('total'))
        if not alims and costo is None:
            continue
        if not alims or anio is None:
            avisos.append(f'{hoja}, fila {k}: sin alimentador o sin año de inversión, no se lee como obra')
            continue
        nombre = str(valor('nombre') or '').strip()
        codigo = str(valor('codigo') if valor('codigo') not in (None, '') else
                     (valor('item') if valor('item') not in (None, '') else f'{hoja}-F{k}')).strip()
        if codigo.endswith('.0') and codigo[:-2].isdigit():
            codigo = codigo[:-2]
        obras.append(ObraCartera(codigo=codigo, familia=familia_de_obra(nombre), alimentadores=alims, anio=anio,
                                 costo=costo, nombre=nombre, alternativa=alternativa,
                                 cita={**base, 'hoja': hoja, 'fila': k},
                                 componentes={r: _num(f[i]) for i, r in col['componentes'].items()
                                              if i < len(f) and _num(f[i]) is not None}))
    return obras, avisos


def leer_cartera(ruta: Path | str, *, hoja: str | None = None, alternativa: str = '',
                 total_control: float | None = None) -> dict[str, Any]:
    """072:RF-77, RF-78, RF-80: las obras de la cartera de un PIDE, de cada hoja que la tenga (o de ``hoja``).

    Una hoja es de cartera si en sus primeras filas hay una cabecera con el alimentador, el año y el costo total. Los
    datos acaban en la fila que empieza por «Nota» o «Total». Con ``total_control``, la suma leída se compara con él y la
    diferencia se dice con su cita, sin repartirla.
    """
    from .demanda_medida import abrir_libro, filas_de_hoja

    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    base = {'libro': ruta.name, 'sha256': sha256_file(ruta)}
    hojas = [hoja] if hoja else list(libro.sheet_names)
    obras: list[ObraCartera] = []
    avisos: list[str] = []
    leidas = []
    for h in hojas:
        if h not in libro.sheet_names:
            raise AntecedenteError(f'{ruta.name}: no tiene la hoja {h!r}')
        r = _obras_de_hoja(filas_de_hoja(libro, h), h, base, alternativa)
        if r is None:
            continue
        leidas.append(h)
        obras += r[0]
        avisos += r[1]
    if not leidas:
        raise AntecedenteError(f'{ruta.name}: ninguna hoja tiene la cabecera de una cartera (alimentador, año y costo '
                               f'total) en sus primeras {FILAS_DE_CABECERA} filas')
    total = sum(o.costo or 0.0 for o in obras)
    control: dict[str, Any] = {}
    if total_control is not None:
        diferencia = total - float(total_control)
        control = {'esperado': float(total_control), 'leido': total, 'diferencia': diferencia,
                   'coincide': abs(diferencia) <= TOLERANCIA_CONTROL, 'cita': f'{ruta.name} › {", ".join(leidas)}'}
        if not control['coincide']:
            avisos.append(f'{ruta.name}: la suma leída {total:,.2f} no es el total de control {total_control:,.2f}: '
                          f'diferencia {diferencia:,.2f}')
    return {'obras': obras, 'hojas': leidas, 'sha256': base['sha256'], 'total': total, 'control': control,
            'avisos': avisos}


def obras_vinculantes(raiz: Path | str, empresa: str | None = None) -> tuple[list[ObraCartera], list[str]]:
    """072:RF-81, RF-84: las obras del PIDE aprobado vigente del espacio; nunca las de otro PIDE."""
    a, aviso = referencia(raiz, 'pide', empresa)
    if a is None:
        return [], [f'sin obras vinculantes de un PIDE aprobado: {aviso}']
    r = leer_cartera(Path(a.ruta), hoja=a.hoja or None, alternativa=a.alternativa, total_control=a.total_control)
    return r['obras'], r['avisos']


# ------------------------------------------------------------------ asistente (116:RF-16)
def fragmentos(raiz: Path | str) -> list[tuple[str, str]]:
    """116:RF-16: cada antecedente, y cada obra de un PIDE registrado, como fragmento citable (fuente, texto)."""
    trozos: list[tuple[str, str]] = []
    for a in listar(raiz):
        fuente = f'antecedente:{a.entregable}/{a.periodo}#{a.id}'
        estado = 'vigente' if a.vigente else 'no vigente'
        trozos.append((fuente, f'Antecedente {a.entregable.upper()} {a.periodo} de {a.empresa} · rol {a.rol} · {estado}'
                               f' · {Path(a.ruta).name} · sha256 {a.sha256[:16]}' + (f' · {a.nota}' if a.nota else '')))
        if a.entregable != 'pide' or verificar(a):
            continue
        try:
            obras = leer_cartera(Path(a.ruta), hoja=a.hoja or None, alternativa=a.alternativa)['obras']
        except AntecedenteError:
            continue
        for o in obras:
            costo = '' if o.costo is None else f' · costo {o.costo:,.2f}'
            trozos.append((f'{fuente}#{o.codigo}',
                           f'Obra {o.codigo} del PIDE {a.periodo} ({a.rol}) · {o.familia} · alimentador '
                           f'{", ".join(o.alimentadores)} · año {o.anio}{costo} · {o.nombre} · {o.cita["libro"]} › '
                           f'{o.cita["hoja"]} › fila {o.cita["fila"]}'))
    return trozos
