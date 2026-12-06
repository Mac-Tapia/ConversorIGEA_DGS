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
              celdas: Iterable[Mapping[str, str]] = (), sha256: str | None = None) -> Antecedente:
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
        if not all(str(c.get(k) or '').strip() for k in ('clave', 'hoja', 'celda')):
            raise AntecedenteError(f'celda de resultado incompleta (clave, hoja y celda): {dict(c)!r}')
    filas = _leer(raiz)
    fila = {'id': huella[:16], 'entregable': entregable, 'periodo': str(periodo).strip(),
            'empresa': str(empresa).strip(), 'rol': rol, 'ruta': str(origen.resolve()), 'sha256': huella,
            'registrado': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'vigente': False,
            'nota': nota, 'hoja': hoja, 'alternativa': alternativa,
            'total_control': None if total_control is None else float(total_control),
            'celdas': [dict(c) for c in celdas]}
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


def leer_configuracion(ruta: Path | str) -> list[dict]:
    datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    lista = datos.get('antecedentes') if isinstance(datos, dict) else datos
    if not isinstance(lista, list):
        raise AntecedenteError(f'{Path(ruta).name}: se espera {{"antecedentes": [...]}}')
    return lista


def registrar_configuracion(raiz: Path | str, ruta: Path | str) -> tuple[list[Antecedente], list[str]]:
    """116:RF-6: registra cada antecedente de la configuración local; el que no se puede, se dice y sigue."""
    hechos, avisos = [], []
    campos = ('periodo', 'empresa', 'rol', 'nota', 'hoja', 'alternativa', 'total_control', 'celdas', 'sha256')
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
        f, col = _indices_de_celda(str(c['celda']))
        v = filas[f][col] if f < len(filas) and col < len(filas[f]) else None
        valores[str(c['clave'])] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        citas[str(c['clave'])] = f"{Path(a.ruta).name} › {hoja} › {str(c['celda']).upper()}"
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


def cifras_de_vad(resultado: Any) -> dict[str, float | None]:
    """116:RF-12: el resultado del VAD (``resultados_vad.ResultadoVad``) por «sistema|concepto» y «empresa|concepto»."""
    cifras: dict[str, float | None] = {}
    for s in resultado.sistemas:
        for v in s.valores:
            cifras[f'{s.sistema}|{v.concepto}'] = v.valor
    for v in resultado.empresa:
        cifras[f'empresa|{v.concepto}'] = v.valor
    return cifras


def cifras_de_vnr(formatos: Iterable[Any]) -> dict[str, float | None]:
    """116:RF-12: los formatos del VNR (``vnr_guia.Formato``) por «formato|ítem» y «formato|total», en miles."""
    cifras: dict[str, float | None] = {}
    for f in formatos:
        for fila in f.filas:
            cifras[f'{f.codigo}|{fila.item}'] = fila.subtotal_miles
        cifras[f'{f.codigo}|total'] = f.total_miles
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
