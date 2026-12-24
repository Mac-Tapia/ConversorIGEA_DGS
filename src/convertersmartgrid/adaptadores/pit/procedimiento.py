"""El procedimiento del PIT según la Norma Tarifas de la biblioteca normativa (107:RF-52 a RF-58).

Por qué (usuario, 2026-12-06): «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus normativas; ¿dónde está el
formato 100?» y «para el PIT debe leer la normativa Tarifas ya descargada en la biblioteca de normas». La pestaña pedía
a mano el periodo, los años, el libro de la red y la proyección; el selector de áreas salía vacío sin decir por qué; y
el libro de demanda del expediente (el «F-100», que en los expedientes publicados agrupa los Formatos de Demanda F-101
a F-124 de la Tabla 1 del art. 30.1) no lo leía nadie aunque ``demanda_f100`` ya sabía convertirlo en cargas.

Aquí nada normativo se escribe en el código: cada paso, cada año y cada formato sale de una regla de la biblioteca (la
base del programa más la capa del usuario, la misma de la pestaña «Biblioteca normativa»), y la que falta es un hueco
con su clave:

- el catálogo de Áreas de Demanda (``pit.areas_de_demanda``) valida las del perfil (RF-53);
- el periodo del plan aprobado (``pit.periodo_plan``) y su duración (``pit.periodo_tarifario_anios``, 5.7.6) dan los
  periodos; el año 1 (``pit.anio_1_del_estudio``, nota 3 del F-121) y los años de la programación (5.9.4) y de los
  horizontes (3.14), los años del estudio (RF-55);
- la secuencia del estudio (``pit.plan.secuencia``, 5.9) da los pasos y su estado, y ``pit.plan.formatos_exigidos``
  (5.7) con cada ``pit.formato.F-xxx``, los formatos (RF-58).
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from ...aplicacion import fuentes_empresa
from ...aplicacion.biblioteca_normativa import cargar_biblioteca, ruta_capa_usuario
from ...dominio.pit import PitError
from ...dominio.pit import norma as norma_pit
from ...dominio.pit.ambito import AreaPit, areas_del_perfil
from ...dominio.registro_normativo import RegistroError, RegistroNormativo, ReglaAmbigua

__all__ = [
    'CATALOGO',
    'SECUENCIA',
    'anios_del_periodo',
    'area_del_estudio',
    'areas_para_la_web',
    'catalogo_de_areas',
    'codigo_de_area',
    'demanda_del_f100',
    'energia_del_f100',
    'libro_f100',
    'perfil_con_area',
    'periodo_del_f100',
    'periodo_que_se_elabora',
    'periodos',
    'procedimiento',
    'registro_pit',
]

CATALOGO = 'pit.areas_de_demanda'
PERIODO = 'pit.periodo_plan'
DURACION = 'pit.periodo_tarifario_anios'
ANIO_1 = 'pit.anio_1_del_estudio'
SECUENCIA = 'pit.plan.secuencia'
FORMATOS = 'pit.plan.formatos_exigidos'
NIVELES = 'pit.niveles_tension_kv'
#: La clase de fuente del libro de demanda F-100: la propia del PIT, «el libro con los formatos oficiales»
#: (``config/modulos/vinculos.json``, entrada ``pit``).
CLASE_F100 = 'pit'
#: Los formatos por barra del libro de demanda: la potencia coincidente del sistema (la del flujo) y la no coincidente.
FORMATO_FLUJO = 'F-121'
CARPETA_EXPEDIENTES = 'expedientes_pit'


def registro_pit(normativa: Path | str, capa: Path | str | None = None) -> RegistroNormativo:
    """107:RF-52: la biblioteca normativa con la base que recibe la web (``config/normativa``) y la capa del usuario."""
    return cargar_biblioteca(bases=[Path(normativa)], capa_usuario=Path(capa) if capa else ruta_capa_usuario())


def _regla(registro: RegistroNormativo | None, clave: str, fecha: str | None = None) -> tuple[Any, str]:
    """(la regla vigente, '') o (None, el hueco que la nombra)."""
    if registro is None:
        return None, f'sin biblioteca normativa: falta {clave}'
    try:
        return registro.regla(clave, fecha), ''
    except ReglaAmbigua as exc:
        return None, f'{clave}: {exc}'
    except RegistroError:
        return None, f'la biblioteca normativa no trae {clave}'


def _cita(rv: Any) -> dict[str, Any]:
    return {'clave': rv.regla.clave, 'norma': rv.norma.acto, 'articulo': rv.regla.articulo_o_anexo,
            'estado': rv.norma.estado_juridico, 'version': rv.norma.version, 'obligatoria': rv.obligatoria,
            'fuente': f'normativa:{rv.norma.acto}#{rv.regla.clave}'}


# ------------------------------------------------------------------ áreas (RF-53, RF-54)
def codigo_de_area(texto: Any) -> str:
    """«8», «08», «AD08» y «Área de Demanda 8» son el mismo código, «8»; sin número, el texto tal cual."""
    m = re.search(r'(\d+)', str(texto or ''))
    return str(int(m.group(1))) if m else str(texto or '').strip()


def catalogo_de_areas(registro: RegistroNormativo | None, fecha: str | None = None) -> dict[str, Any]:
    rv, hueco = _regla(registro, CATALOGO, fecha)
    if rv is None:
        return {'areas': [], 'hueco': hueco}
    valor = rv.regla.valor or {}
    plantilla = str(valor.get('denominacion') or '{codigo}')
    areas = [{'codigo': str(a['codigo']), 'nombre': plantilla.format(codigo=a['codigo']), 'cita': a.get('cita', '')}
             for a in valor.get('areas') or ()]
    return {'areas': areas, 'cita': _cita(rv), 'establecidas_por': valor.get('establecidas_por', ''),
            'pendientes': [p.get('descripcion', '') for p in rv.regla.pendientes]}


def _como_declarar(catalogo: Mapping[str, Any]) -> str:
    codigos = ', '.join(a['codigo'] for a in catalogo.get('areas') or ()) or 'los del catálogo de la biblioteca'
    return ('declare el área en el perfil de la empresa (config/perfil_empresa.json): "pit": {"areas": [{"codigo": '
            f'"<uno de {codigos}>", "titulares": ["<titular>"], "set": ["<SET>"], "tension_min_kv": <kV>}}]}}; o cargue '
            'el libro de demanda F-100 del área en las fuentes de la empresa (clase «pit») y el área se deduce de él')


def areas_para_la_web(perfil: Mapping[str, Any], registro: RegistroNormativo | None,
                      propuesta: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """107:RF-53, RF-54: las áreas del perfil que están en el catálogo, las que no con su motivo, y si no queda ninguna,
    el motivo y cómo declararla. ``propuesta``: el área deducida del F-100 cuando el perfil no declara ninguna."""
    catalogo = catalogo_de_areas(registro)
    oficiales = {a['codigo']: a for a in catalogo['areas']}
    out: dict[str, Any] = {'areas': [], 'rechazadas': [], 'avisos': [], 'catalogo': catalogo,
                           'empresa': str(perfil.get('empresa') or perfil.get('perfil') or '')}
    try:
        declaradas = areas_del_perfil(perfil)
    except PitError as exc:
        declaradas, motivo = [], str(exc)
    else:
        motivo = ''
    if catalogo.get('hueco'):
        out['avisos'].append(f'{catalogo["hueco"]}: las áreas del perfil no se validan contra el catálogo')
    for a in declaradas:
        fila = {'codigo': a.codigo, 'titulares': list(a.titulares), 'set': list(a.set), 'origen': 'perfil'}
        oficial = oficiales.get(codigo_de_area(a.codigo))
        if oficial is not None:
            out['areas'].append({**fila, 'nombre': oficial['nombre'], 'oficial': True})
        elif not oficiales:
            out['areas'].append({**fila, 'nombre': a.codigo, 'oficial': False})
        else:
            out['rechazadas'].append({**fila, 'motivo': f'{a.codigo!r} no es un Área de Demanda del catálogo de la '
                                                        f'biblioteca ({CATALOGO}: {", ".join(oficiales)})'})
    if not declaradas and propuesta:
        out['areas'].append(dict(propuesta))
    if not out['areas']:
        out['motivo'] = motivo or 'ninguna de las áreas del perfil está en el catálogo de Áreas de Demanda'
        out['como_declarar'] = _como_declarar(catalogo)
    return out


def _normal(v: Any) -> str:
    return unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().upper()


def _area_del_libro(ruta: Path) -> str:
    """El código del área que el libro dice en su cabecera («ÁREA DE DEMANDA: 8»), o ''."""
    from ...aplicacion.demanda_medida import abrir_libro, filas_de_hoja

    libro = abrir_libro(ruta)
    for hoja in [h for h in libro.sheet_names if re.match(r'^F-1\d\d$', h.strip())][:4]:
        for fila in filas_de_hoja(libro, hoja)[:10]:
            celdas = [c for c in fila if c not in (None, '')]
            for i, c in enumerate(celdas):
                if re.search(r'AREA\s+DE\s+DEMANDA', _normal(c)):
                    m = re.search(r'DEMANDA\s*:?\s*(\d+)', _normal(c))
                    if m:
                        return str(int(m.group(1)))
                    siguiente = celdas[i + 1] if i + 1 < len(celdas) else ''
                    if re.fullmatch(r'\s*\d+(\.0)?\s*', str(siguiente)):
                        return str(int(float(siguiente)))
    return ''


_PERIODO_LIBRO = re.compile(r'((?:19|20)\d\d)\s*[-–]\s*((?:19|20)\d\d)')
_PERIODO_NOMBRE = re.compile(r'(?<!\d)(\d\d)\s*[-–]\s*(\d\d)(?!\d)')


def periodo_del_f100(ruta: Path | str) -> dict[str, str]:
    """107:RF-176: el periodo tarifario del libro F-100, de su propio contenido: la cabecera de sus formatos («PERIODO
    2025 - 2029») o, si no lo dice, su nombre («… PI 25-29 …»). ``{'periodo', 'origen'}``; ``periodo`` vacío si el libro
    no lo dice por ningún lado: entonces se pide, no se supone."""
    from ...aplicacion.demanda_medida import abrir_libro, filas_de_hoja

    ruta = Path(ruta)
    try:
        libro = abrir_libro(ruta)
        hojas = [h for h in libro.sheet_names if re.match(r'^F-1\d\d$', h.strip())][:4]
        for hoja in hojas:
            for fila in filas_de_hoja(libro, hoja)[:12]:
                for c in fila:
                    m = _PERIODO_LIBRO.search(str(c or ''))
                    if m and 0 < int(m.group(2)) - int(m.group(1)) <= 10:
                        return {'periodo': f'{m.group(1)}-{m.group(2)}', 'origen': f'cabecera de la hoja {hoja}'}
    except (OSError, ValueError, PitError):
        pass
    m = _PERIODO_LIBRO.search(ruta.stem) or None
    if m:
        return {'periodo': f'{m.group(1)}-{m.group(2)}', 'origen': 'nombre del libro'}
    m = _PERIODO_NOMBRE.search(ruta.stem)
    if m and 0 < int(m.group(2)) - int(m.group(1)) <= 10:
        return {'periodo': f'20{m.group(1)}-20{m.group(2)}', 'origen': 'nombre del libro'}
    return {'periodo': '', 'origen': 'el libro no dice su periodo'}


def libro_f100(raiz: Path | str, fuente: str | None = None) -> dict[str, Any] | None:
    """107:RF-56: el libro de demanda F-100 de las fuentes de la empresa (clase ``pit``): el nombrado o el vigente, si
    trae el formato por barra de la potencia coincidente (F-121). ``None`` si no hay ninguno."""
    from .reproduccion import leer_formato_publicado

    raiz = Path(raiz)
    candidatas = ([f for f in fuentes_empresa.listar(raiz, CLASE_F100) if f.id == fuente] if fuente
                  else [f for f in [fuentes_empresa.vigente(raiz, CLASE_F100)] if f is not None])
    for f in candidatas:
        ruta = raiz / f.ruta_rel
        try:
            formato = leer_formato_publicado(ruta, FORMATO_FLUJO)
        except (PitError, OSError, ValueError) as exc:
            return {'fuente': f.id, 'nombre': f.nombre, 'ruta': ruta, 'error': f'{f.nombre}: {exc}'}
        return {'fuente': f.id, 'nombre': f.nombre, 'ruta': ruta, 'huella': f.huella, 'formato': formato,
                'area': _area_del_libro(ruta), 'anios': [int(a) for a in formato.get('anios') or ()],
                # «SET Xyz» en el formato y «Xyz» en el perfil y la red: el prefijo no es parte del nombre (como en
                # demanda_f100, que casa las SET sin él).
                'sets': sorted({re.sub(r'^\s*(S\.?\s*E\.?\s*T\.?|SET|SUBESTACI[OÓ]N)\s+', '', str(x.get('set')),
                                       flags=re.IGNORECASE).strip()
                                for x in formato.get('filas') or () if x.get('set')}),
                'filas': len(formato.get('filas') or ())}
    return None


def energia_del_f100(ruta: Path | str) -> dict[int, float]:
    """107:RF-295: los MWh de cada año del F-119 en alta y media tensión, los de la demanda por SET del F-121. La muy alta
    tensión no entra: sus clientes no están en el F-121 y con ella el factor de carga de un área real pasaba de 1."""
    from ...aplicacion.demanda_medida import abrir_libro, filas_de_hoja

    libro = abrir_libro(Path(ruta))
    hoja = next((h for h in libro.sheet_names if h.strip() == 'F-119'), None)
    columnas: dict[str, int] = {}
    out: dict[int, float] = {}
    for fila in filas_de_hoja(libro, hoja) if hoja else ():
        titulos = {m.group(1): i for i, c in enumerate(fila) if (m := re.match(r'(ANO|AT|MT)\b', _normal(c).strip()))}
        if len(titulos) == 3:
            columnas = titulos
        elif columnas:
            valores = [fila[columnas[k]] if columnas[k] < len(fila) else None for k in ('ANO', 'AT', 'MT')]
            if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in valores) and 1900 < valores[0] < 2200:
                out[int(valores[0])] = (float(valores[1]) + float(valores[2])) * 1000
    return out


def _tension_min_del_ambito(registro: RegistroNormativo | None) -> tuple[float | None, str]:
    """La menor tensión regulatoria de AT y MAT (12.1.1): el PIT es de la transmisión, la MT solo en las celdas."""
    rv, hueco = _regla(registro, NIVELES)
    if rv is None:
        return None, hueco
    valor = rv.regla.valor or {}
    tensiones = [float(v) for nivel in ('AT', 'MAT') for v in valor.get(nivel) or ()]
    return (min(tensiones), '') if tensiones else (None, f'{NIVELES} no trae AT ni MAT')


def tension_de_transmision(registro: RegistroNormativo | None) -> float:
    """107:RF-245: la menor muy alta tensión de la norma (12.1.1): desde ella, la barra es de la transmisión."""
    rv, hueco = _regla(registro, NIVELES)
    mat = [float(v) for v in ((rv.regla.valor or {}).get('MAT') or ())] if rv is not None else []
    if not mat:
        raise PitError(hueco or f'{NIVELES} no trae MAT: no se sabe dónde acaba el área')
    return min(mat)


def propuesta_del_f100(f100: Mapping[str, Any] | None, perfil: Mapping[str, Any],
                       registro: RegistroNormativo | None) -> dict[str, Any] | None:
    """107:RF-54: el área deducida del libro de demanda cuando el perfil no declara ninguna, o ``None``."""
    if not f100 or f100.get('error') or not f100.get('area'):
        return None
    catalogo = catalogo_de_areas(registro)
    oficial = next((a for a in catalogo['areas'] if a['codigo'] == f100['area']), None)
    if catalogo['areas'] and oficial is None:
        return None
    empresa = str(perfil.get('empresa') or perfil.get('perfil') or '').strip()
    kv, hueco = _tension_min_del_ambito(registro)
    huecos = [h for h in (hueco, '' if empresa else 'el perfil no dice la empresa: sin titular') if h]
    return {'codigo': f100['area'], 'nombre': oficial['nombre'] if oficial else f100['area'], 'oficial': bool(oficial),
            'titulares': [empresa] if empresa else [], 'set': list(f100['sets']), 'tension_min_kv': kv,
            # 107:RF-280: la ubicación del cuadro del COyM, si el perfil la declara; no se deduce ni se supone.
            'ubicacion': str((perfil.get('pit') or {}).get('ubicacion') or '').strip().lower(),
            'origen': f'deducida del F-100 {f100["nombre"]}', 'huecos': huecos}


def perfil_con_area(perfil: Mapping[str, Any], area: AreaPit) -> dict[str, Any]:
    """El perfil con ``area`` en ``pit.areas`` (la sustituye si ya está): así el armado del expediente, que lee el área
    del perfil, usa la del estudio (la deducida del F-100, o la de las cargas concentradas del F-100)."""
    pit = dict(perfil.get('pit') or {})
    fila = {'codigo': area.codigo, 'titulares': list(area.titulares), 'set': list(area.set),
            'set_alimentadores': {k: list(v) for k, v in area.set_alimentadores.items()},
            'tension_min_kv': area.tension_min_kv, 'compartidos': dict(area.compartidos), 'ubicacion': area.ubicacion}
    otras = [a for a in pit.get('areas') or () if str(a.get('codigo')) != area.codigo]
    pit['areas'] = [*otras, fila]
    return {**perfil, 'pit': pit}


def area_del_estudio(raiz: Path | str, perfil: Mapping[str, Any], registro: RegistroNormativo | None,
                     codigo: str) -> tuple[AreaPit, dict[str, Any], list[str]]:
    """(el área, el perfil con ella, avisos): la del perfil, o la deducida del F-100 si el perfil no declara ninguna
    (RF-54). Un área fuera del catálogo se avisa (RF-53); un área que no hay se dice."""
    avisos: list[str] = []
    try:
        area = areas_del_perfil(perfil, codigo)[0]
        datos = dict(perfil)
    except PitError:
        if (perfil.get('pit') or {}).get('areas'):
            raise
        prop = propuesta_del_f100(libro_f100(raiz), perfil, registro)
        if prop is None or prop['codigo'] != codigo_de_area(codigo):
            raise
        if prop['huecos']:
            raise PitError(f'el área {prop["codigo"]} deducida del F-100: {"; ".join(prop["huecos"])}') from None
        area = AreaPit(codigo=prop['codigo'], titulares=tuple(prop['titulares']), set=tuple(prop['set']),
                       set_alimentadores={}, tension_min_kv=float(prop['tension_min_kv']), compartidos={},
                       ubicacion=prop['ubicacion'])
        datos = perfil_con_area(perfil, area)
        avisos.append(f'área {area.codigo} {prop["origen"]}: declárela en el perfil para fijarla')
    catalogo = catalogo_de_areas(registro)
    if catalogo['areas'] and codigo_de_area(area.codigo) not in {a['codigo'] for a in catalogo['areas']}:
        avisos.append(f'el área {area.codigo!r} no está en el catálogo de Áreas de Demanda ({CATALOGO}): el expediente '
                      'no corresponde a un área oficial')
    return area, datos, avisos


# ------------------------------------------------------------------ periodo y años (RF-55)
def _sumar_anios(dia: date, anios: int) -> date:
    try:
        return dia.replace(year=dia.year + anios)
    except ValueError:                       # 29 de febrero
        return dia.replace(year=dia.year + anios, day=28)


def periodos(registro: RegistroNormativo | None, hoy: str | None = None) -> dict[str, Any]:
    """El periodo vigente del plan aprobado y el siguiente, de la duración que da la norma; con sus citas."""
    rv, hueco = _regla(registro, PERIODO, hoy)
    if rv is None:
        return {'periodos': [], 'huecos': [hueco]}
    valor = rv.regla.valor or {}
    vigente = {'codigo': str(valor['codigo']), 'desde': str(valor['desde']), 'hasta': str(valor['hasta']),
               'estado': 'aprobado', 'cita': _cita(rv)}
    out = {'periodos': [vigente], 'huecos': []}
    dur, hueco = _regla(registro, DURACION, hoy)
    if dur is None:
        out['huecos'].append(f'{hueco}: sin la duración no se da el periodo siguiente')
        return out
    desde = date.fromisoformat(vigente['hasta']).toordinal() + 1
    inicio = date.fromordinal(desde)
    fin = date.fromordinal(_sumar_anios(inicio, int(dur.regla.valor)).toordinal() - 1)
    out['periodos'].append({'codigo': f'{inicio.year}-{fin.year}', 'desde': inicio.isoformat(), 'hasta': fin.isoformat(),
                            'estado': 'siguiente', 'cita': _cita(dur)})
    return out


def anios_del_periodo(registro: RegistroNormativo | None, periodo: str, hoy: str | None = None) -> dict[str, Any]:
    """Los años del estudio de ``periodo``: el año 1 (primer año de vigencia, nota 3 del F-121), los de la programación
    (5.9.4) y los de los horizontes (3.14). Lo que la biblioteca no trae es un hueco con su clave."""
    out: dict[str, Any] = {'periodo': periodo, 'huecos': [], 'citas': []}
    lista = periodos(registro, hoy)
    elegido = next((p for p in lista['periodos'] if p['codigo'] == str(periodo)), None)
    if elegido is None:
        # 107:RF-163: el .pfd puede ser de cualquier periodo (usuario, 09-12), así que el que se elabora a partir de él
        # tampoco es siempre el vigente o el siguiente: un código «AAAA-BBBB» con la duración de la norma vale igual.
        elegido = _periodo_por_codigo(registro, str(periodo), hoy)
    if elegido is None:
        out['huecos'].append(f'el periodo {periodo!r} no es uno de los de la norma '
                             f'({", ".join(p["codigo"] for p in lista["periodos"]) or "; ".join(lista["huecos"])})')
        return out
    a1, hueco = _regla(registro, ANIO_1, hoy)
    if a1 is None:
        out['huecos'].append(hueco)
        return out
    anio_1 = int(elegido['desde'][:4])
    out.update(anio_1=anio_1, anio_0=anio_1 - 1)
    out['citas'] += [elegido['cita'], _cita(a1)]
    for clave, campo in ((norma_pit.ANIOS, 'programacion'), ('pit.horizonte_demanda_anios', 'horizonte_demanda'),
                         (norma_pit.HORIZONTE, 'horizonte_alternativas')):
        rv, hueco = _regla(registro, clave, hoy)
        if rv is None:
            out['huecos'].append(hueco)
            continue
        out['citas'].append(_cita(rv))
        if campo == 'programacion':
            out['programacion'] = [anio_1 - 1 + int(k) for k in rv.regla.valor]
        else:
            out[campo] = [anio_1, anio_1 - 1 + int(rv.regla.valor)]
    return out


_CODIGO_PERIODO = re.compile(r'^\s*(\d{4})\s*-\s*(\d{4})\s*$')


def _periodo_por_codigo(registro: RegistroNormativo | None, codigo: str, hoy: str | None = None) -> dict[str, Any] | None:
    """Un periodo «AAAA-BBBB» que no es el aprobado ni el siguiente, si su largo es la duración de la norma (5.7.6).

    El código de los periodos de la biblioteca es el año en que empieza y el año en que termina (``periodos``: el
    2025-2029 empieza el 1 de mayo de 2025 y acaba el 30 de abril de 2029), así que su diferencia es la duración. Sin la
    duración en la biblioteca o con otro largo, ``None``: no se supone un periodo."""
    m = _CODIGO_PERIODO.match(codigo)
    dur, _hueco = _regla(registro, DURACION, hoy)
    if m is None or dur is None or int(m.group(2)) - int(m.group(1)) != int(dur.regla.valor):
        return None
    return {'codigo': f'{m.group(1)}-{m.group(2)}', 'desde': f'{m.group(1)}-01-01', 'hasta': f'{m.group(2)}-12-31',
            'estado': 'declarado', 'cita': _cita(dur)}


def periodo_que_se_elabora(registro: RegistroNormativo | None, periodo_pfd: str, pedido: str | None = None,
                           hoy: str | None = None) -> dict[str, Any]:
    """107:RF-163: el periodo del PIT que se elabora sobre un .pfd del periodo que declaró el operador.

    Con ``pedido``, ese (el operador manda). Sin él, el que sigue al del .pfd con la duración de la norma (5.7.6): el
    siguiente empieza el año en que termina el declarado, como en los periodos de la biblioteca (2021-2025 → 2025-2029).
    SI el periodo declarado no es «AAAA-BBBB» o la biblioteca no trae la duración, ENTONCES el error lo nombra."""
    if pedido and str(pedido).strip():
        return {'codigo': str(pedido).strip(), 'origen': 'pedido'}
    m = _CODIGO_PERIODO.match(str(periodo_pfd or ''))
    if m is None:
        raise PitError(f'periodo del .pfd {periodo_pfd!r}: se declara como «AAAA-BBBB» (el año inicial y el final, con sus cuatro cifras)')
    dur, hueco = _regla(registro, DURACION, hoy)
    if dur is None:
        raise PitError(f'periodo que se elabora: {hueco}; sin la duración del periodo no se deduce, pídalo')
    fin = int(m.group(2))
    return {'codigo': f'{fin}-{fin + int(dur.regla.valor)}', 'origen': f'siguiente al del .pfd ({periodo_pfd})',
            'cita': _cita(dur)}


def periodo_y_anios(registro: RegistroNormativo | None, periodo: str | None, anios: list[int] | None, *,
                    con_periodo: bool = True) -> tuple[str, list[int]]:
    """Lo que el pedido no trae, de la norma: el periodo siguiente al vigente y los años de su programación (5.9.4).
    Sin la regla, el error nombra su clave (y la web lo da como 422 antes de encolar). ``con_periodo=False``: el
    diagnóstico, que con sus años no necesita periodo."""
    if anios and not periodo and not con_periodo:
        return '', [int(a) for a in anios]
    if not periodo:
        lista = periodos(registro)
        elegidos = [x for x in lista['periodos'] if x['estado'] == 'siguiente'] or lista['periodos']
        if not elegidos:
            raise PitError(f'periodo: {"; ".join(lista["huecos"])}')
        periodo = elegidos[0]['codigo']
    if anios:
        return str(periodo), [int(a) for a in anios]
    datos = anios_del_periodo(registro, str(periodo))
    if not datos.get('programacion'):
        raise PitError(f'años del periodo {periodo}: {"; ".join(datos["huecos"]) or "sin años de programación"}')
    return str(periodo), list(datos['programacion'])


# ------------------------------------------------------------------ demanda del F-100 (RF-56)
def demanda_del_f100(f100: Mapping[str, Any], area: AreaPit, red: Any,
                     registro: RegistroNormativo | None) -> tuple[AreaPit, list[dict[str, Any]], dict[str, Any]]:
    """Las cargas concentradas del F-121 en las barras de carga de la red del área, con la Q del factor de potencia de
    la norma (12.1.8.c): el área con una carga por SET, las filas que lee el diagnóstico y el resumen con la traza."""
    from .demanda_f100 import cargas_del_f100, filas_y_area

    if f100.get('area') and codigo_de_area(f100['area']) != codigo_de_area(area.codigo):
        raise PitError(f'el F-100 {f100["nombre"]} es del Área de Demanda {f100["area"]}, no de {area.codigo}: no se usa')
    cargas = cargas_del_f100(f100['formato'], red, factor_potencia=norma_pit.factor_potencia(registro))
    nueva, filas = filas_y_area(cargas, area, red)
    ejemplo = next(((b, a, t[0]) for b, por in cargas.traza.items() for a, t in por.items() if t), None)
    resumen = {'fuente': f100['fuente'], 'libro': f100['nombre'], 'sha256': f100.get('huella', ''),
               'formato': cargas.codigo, 'anios': sorted(cargas.por_anio), 'barras': len(cargas.traza),
               'fuera': cargas.fuera, 'sin_fila': cargas.sin_fila, 'avisos': cargas.avisos,
               'traza': {b: {str(a): t for a, t in por.items()} for b, por in cargas.traza.items()},
               'ejemplo': {'barra': ejemplo[0], 'anio': ejemplo[1], **ejemplo[2]} if ejemplo else None,
               # 114:RF-83 (T42): la demanda ya armada por barra para ``diagnosticar(demanda=)``; quien publica el
               # resumen la quita antes (no es JSON: sus claves son años y sus valores, pares P y Q).
               '_por_anio': cargas.por_anio}
    return nueva, filas, resumen


# ------------------------------------------------------------------ red (RF-57) y procedimiento (RF-58)
def origen_de_la_red(raiz: Path | str, perfil: Mapping[str, Any], area: str, periodo: str) -> dict[str, Any]:
    """De dónde sale la red del área: el modelo oficial registrado o el proyecto de DIgSILENT del perfil (DIgSILENT), y
    el libro de la red vigente (motor abierto). Sin ninguno, lo que falta."""
    from ...aplicacion.pit.modelo_area import modelo_vigente

    raiz = Path(raiz)
    out: dict[str, Any] = {}
    try:
        modelo = modelo_vigente(raiz, periodo=periodo, area=area) if area and periodo else None
    except PitError:
        modelo = None
    proyecto = ((perfil.get('pit') or {}).get('digsilent') or {}).get('proyecto') if isinstance(
        (perfil.get('pit') or {}).get('digsilent'), Mapping) else None
    if modelo is not None:
        out['digsilent'] = {'origen': 'modelo oficial del área', 'nombre': modelo.nombre, 'fuente': modelo.id}
    elif proyecto:
        out['digsilent'] = {'origen': 'proyecto de DIgSILENT del perfil (pit.digsilent)', 'nombre': str(proyecto)}
    libro = fuentes_empresa.vigente(raiz, 'red_area')
    if libro is not None:
        out['abierto'] = {'origen': 'libro de la red del área', 'nombre': libro.nombre, 'fuente': libro.id}
    if not out:
        out['falta'] = ('ni el modelo oficial del área (.pfd del periodo, clase «pfd»), ni el proyecto de DIgSILENT del '
                        'perfil (pit.digsilent), ni el libro de la red del área (clase «red_area»)')
    return out


def _titulo_del_formato(cita: str, codigo: str) -> str:
    """El título de la plantilla transcrita: lo que sigue al código en su cita literal («OSINERGMIN F-101 | FACTOR DE
    CARGA, … | AREA DE DEMANDA: | …»)."""
    partes = [p.strip() for p in str(cita or '').split('|')]
    for i, p in enumerate(partes):
        if p.endswith(codigo) and i + 1 < len(partes):
            return partes[i + 1]
    return ''


def _formatos(registro: RegistroNormativo | None) -> tuple[list[dict[str, Any]], str]:
    """Los formatos exigidos (5.7) con su título de la biblioteca y si su plantilla está transcrita."""
    rv, hueco = _regla(registro, FORMATOS)
    if rv is None:
        return [], hueco
    out = []
    for grupo in (rv.regla.valor or {}).get('grupos') or ():
        m = re.match(r'F-(\d{3})(?:\s+a\s+F-(\d{3}))?', grupo)
        if not m:
            continue
        desde, hasta = int(m.group(1)), int(m.group(2) or m.group(1))
        for n in range(desde, hasta + 1):
            codigo = f'F-{n:03d}'
            plantilla, _ = _regla(registro, f'pit.formato.{codigo}')
            texto, _ = _regla(registro, f'pit.norma_tarifas.formato.{codigo}')
            titulo = _titulo_del_formato(plantilla.regla.cita_literal if plantilla else '', codigo) or (
                texto.regla.cita_literal[:120] if texto else '')
            out.append({'codigo': codigo, 'grupo': grupo, 'titulo': titulo, 'transcrito': plantilla is not None,
                        'cita': _cita(texto) if texto else (_cita(plantilla) if plantilla else None)})
    return out, ''


def _hay(ruta: Path) -> bool:
    return ruta.is_file()


def procedimiento(raiz: Path | str, perfil: Mapping[str, Any], registro: RegistroNormativo | None, *,
                  area: str = '', periodo: str = '', hoy: str | None = None, huella: str = '') -> dict[str, Any]:
    """107:RF-58: los pasos del estudio en el orden de la norma, con el estado de cada uno (hecho, listo o falta), lo
    que lo sustenta y lo que le falta; los periodos y años de la norma; y los formatos exigidos."""
    raiz = Path(raiz)
    hoy = hoy or datetime.now().astimezone().date().isoformat()
    lista = periodos(registro, hoy)
    if not periodo:
        siguiente = [p for p in lista['periodos'] if p['estado'] == 'siguiente']
        periodo = (siguiente or lista['periodos'] or [{'codigo': ''}])[0]['codigo']
    anios = anios_del_periodo(registro, periodo, hoy) if periodo else {'huecos': lista['huecos']}
    f100 = libro_f100(raiz)
    propuesta = propuesta_del_f100(f100, perfil, registro)
    areas = areas_para_la_web(perfil, registro, propuesta)
    if not area and areas['areas']:
        area = areas['areas'][0]['codigo']
    red = origen_de_la_red(raiz, perfil, area, periodo)
    formatos, hueco_formatos = _formatos(registro)
    sec, hueco_sec = _regla(registro, SECUENCIA, hoy)

    estado: dict[str, dict[str, Any]] = {}
    if f100 and not f100.get('error') and (not f100.get('area') or not area
                                           or codigo_de_area(f100['area']) == codigo_de_area(area)):
        estado['demanda'] = {'estado': 'hecho', 'detalle': f'libro de demanda {f100["nombre"]} (F-121 por barra, '
                                                            f'{f100["filas"]} filas, años {f100["anios"][:1]}…'
                                                            f'{f100["anios"][-1:]}), Área de Demanda {f100["area"] or "?"}',
                             'fuente': f100['fuente']}
    elif f100 and f100.get('error'):
        estado['demanda'] = {'estado': 'falta', 'falta': f100['error']}
    elif f100:
        estado['demanda'] = {'estado': 'falta', 'falta': f'el F-100 {f100["nombre"]} es del Área de Demanda '
                                                         f'{f100["area"]}, no de {area}'}
    elif fuentes_empresa.vigente(raiz, 'proyeccion') is not None:
        estado['demanda'] = {'estado': 'listo', 'detalle': 'proyección en JSON de la empresa, sin traza a la celda del '
                                                           'F-100', 'falta': 'el libro de demanda F-100 (clase «pit»)'}
    else:
        estado['demanda'] = {'estado': 'falta', 'falta': 'el libro de demanda F-100 del área (Formatos F-101 a F-124) en '
                                                         'las fuentes de la empresa, clase «pit»'}
    estado['red'] = ({'estado': 'falta', 'falta': red['falta']} if 'falta' in red else
                     {'estado': 'hecho', 'detalle': '; '.join(f'{v["origen"]}: {v["nombre"]}' for v in red.values())})
    carpeta = raiz / CARPETA_EXPEDIENTES / re.sub(r'[^\w.-]+', '_', area or '_')
    base_lista = estado['demanda']['estado'] != 'falta' and estado['red']['estado'] == 'hecho'
    if _hay(carpeta / 'diagnostico_de_trabajo.json') or _hay(carpeta / 'diagnostico_digsilent.json'):
        estado['diagnostico'] = {'estado': 'hecho', 'detalle': 'diagnóstico de trabajo del área'}
    else:
        estado['diagnostico'] = ({'estado': 'listo'} if base_lista else
                                 {'estado': 'falta', 'falta': 'la demanda y la red del área'})
    alternativas = fuentes_empresa.vigente(raiz, 'alternativas')
    estado['alternativas'] = ({'estado': 'hecho', 'detalle': f'alternativas {alternativas.nombre}',
                               'fuente': alternativas.id} if alternativas else
                              {'estado': 'falta', 'falta': 'las alternativas del área (JSON de la empresa, clase '
                                                           '«alternativas»)'})
    resumen = carpeta / re.sub(r'[^\w.-]+', '_', periodo or '_') / 'resumen.json'
    tipo = ''
    if resumen.is_file():
        try:
            tipo = str(json.loads(resumen.read_text(encoding='utf-8')).get('tipo') or '')
        except (OSError, json.JSONDecodeError):
            tipo = ''
    evaluado = bool(tipo) and not tipo.upper().startswith('DE DIAGN')
    estado['evaluacion'] = ({'estado': 'hecho', 'detalle': tipo} if evaluado else
                            {'estado': 'listo'} if alternativas and estado['diagnostico']['estado'] != 'falta' else
                            {'estado': 'falta', 'falta': 'las alternativas y el diagnóstico'})
    estado['programacion'] = ({'estado': 'hecho', 'detalle': 'programa de la alternativa elegida'} if evaluado else
                              {'estado': 'listo'} if estado['evaluacion']['estado'] == 'listo' else
                              {'estado': 'falta', 'falta': 'la evaluación de las alternativas'})
    estado['expediente'] = ({'estado': 'hecho', 'detalle': tipo or 'expediente emitido'} if resumen.is_file() else
                            {'estado': 'listo'} if base_lista else {'estado': 'falta', 'falta': 'la demanda y la red'})

    pasos = []
    if sec is not None:
        for e in (sec.regla.valor or {}).get('etapas') or ():
            articulo = _regla(registro, f'pit.norma_tarifas.{str(e.get("numeral", "")).split(" ")[0].rstrip(",")}', hoy)[0]
            pasos.append({'id': e['id'], 'nombre': e['nombre'], 'numeral': e.get('numeral', ''),
                          'formatos': e.get('formatos', ''), **estado.get(e['id'], {'estado': 'falta',
                                                                                     'falta': 'paso sin cálculo'}),
                          'cita': _cita(articulo) if articulo else _cita(sec)})
    huecos = [h for h in (hueco_sec, hueco_formatos, *lista['huecos'], *anios.get('huecos', ())) if h]
    return {'norma': {'acto': sec.norma.acto if sec else '', 'version': sec.norma.version if sec else '',
                      'origen': 'biblioteca normativa (base del programa y capa del usuario)', 'huella': huella},
            'periodos': lista['periodos'], 'periodo': periodo, 'anios': anios, 'areas': areas, 'area': area,
            'demanda_f100': ({k: v for k, v in f100.items() if k not in ('formato', 'ruta')} if f100 else None),
            'red': red, 'pasos': pasos, 'formatos': formatos, 'huecos': huecos}
