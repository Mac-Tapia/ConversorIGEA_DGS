"""El procedimiento del TdR del VAD leído de la biblioteca normativa y armado con lo que tiene el espacio (108:RF-35 a RF-43).

Usuario, 2026-12-06: «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus normativas», y cada módulo lee su norma
de la biblioteca normativa del conversor. Antes, la pestaña «Estudio VAD» pedía el periodo y la versión del TdR como
texto libre y solo armaba la empresa modelo con un zip, aunque el espacio ya tenía la red convertida y las fuentes que
``config/modulos/vinculos.json`` vincula al VAD. Aquí:

- **El TdR y su periodo** salen de las reglas ``vad.grupo.N.periodo`` (Cuadro N° 1 del TdR) de la biblioteca: las
  opciones son las normas que registran grupos, y el periodo del estudio es el de la regla de su grupo. Un grupo que el
  TdR no registra no tiene periodo supuesto: se rechaza nombrando la regla.
- **Las etapas** son las de la regla ``vad.etapas`` (numeral 4.1 del TdR); sin ella, un hueco con su nombre.
- **El caso desde el espacio** lleva los sistemas eléctricos de la red convertida y la huella de cada fuente vinculada
  que hay; sin red o sin sistemas (un TXT no los trae) no se inventa ninguno.
- **La fuente de cada formato y de cada paso** la decide el producto (anotada en el plan de la 108): el inventario VNR
  (A-I) sale de la red convertida y del SICODI, la información técnica (A-VI) de la medición; la contable, la comercial
  y la de costos no las trae ninguna fuente del espacio y son huecos hasta que llegue el caso de la empresa.

Ningún periodo, valor normativo ni nombre de empresa vive en este módulo (spec 108, P13): todo sale del registro o del
espacio. No importa la web ni los adaptadores: lee el JSON de la red convertida tal cual lo deja la carga.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from ...dominio.registro_normativo import RegistroError, RegistroNormativo
from ...dominio.util import write_json_atomic
from .. import fuentes_empresa as fe
from . import VadError

CLAVE_ETAPAS = 'vad.etapas'
_GRUPO = re.compile(r'^vad\.grupo\.(\d+)\.periodo$')
#: La fuente de cada categoría de formato del Anexo 2 que hay en el espacio (decisión del producto, plan de la 108).
#: Usuario, 2026-12-06: «el VAD se hace a partir del expediente VNR-GIS completo de la empresa»: el inventario del
#: Anexo 2 sale del expediente (con el SICODI para su costo) y el modelo rural del Anexo 6 conserva su traza real.
FUENTES_POR_CATEGORIA: dict[str, tuple[str, ...]] = {
    'inventario_vnr': ('expediente_vnr', 'sicodi'),
    'tecnica': ('medicion',),
}
#: La fuente de cada paso de la empresa modelo, con el uso que le da ``vinculos.json``.
FUENTES_POR_PASO: tuple[tuple[str, str], ...] = (
    ('modelo_rural', 'expediente_vnr'),
    ('dimensionamiento', 'red_convertida'),
    ('costo_estandar', 'sicodi'),
    ('caracterizacion', 'medicion'),
    ('calidad', 'interrupciones'),
)
#: Los pasos de la línea del VAD (``adaptadores/vad/linea.PASOS_LINEA``) que cierran cada etapa del numeral 4.1.
PASOS_DE_ETAPA: dict[str, tuple[str, ...]] = {
    'II': ('modelo_rural', 'dimensionamiento', 'costo_estandar', 'calidad', 'explotacion'),
    'III': ('pide',),
    'IV': ('resultados', 'tablas', 'informes'),
}
#: Los cargos adicionales de la etapa III que calcula el paso «cargos_adicionales» de la línea (108:RF-95). Hasta el
#: 2026-12-08 eran huecos fijos; ahora solo se nombra el que la línea no calculó, con el hueco que dejó.
RUBROS_ETAPA_III: dict[str, str] = {
    'innovacion': 'proyectos de innovación tecnológica y/o eficiencia energética',
    'smi': 'plan de despliegue a SMI (Anexo N° 8 del TdR)',
    'reajuste_calidad': 'factor de reajuste para el mejoramiento de la calidad de suministro (valores objetivo de '
                        'SAIFI y SAIDI de la empresa)',
}
PASO_CARGOS = 'cargos_adicionales'
ETIQUETA_PASO = {'pide': 'PIDE'}
#: El vínculo de ``vinculos.json`` que cubre cada fuente que no es una clase propia de la matriz: el expediente
#: VNR-GIS es el origen de «la red del VNR-GIS convertida» (clase ``red_convertida``), así que su vínculo es el mismo.
VINCULO_DE = {'expediente_vnr': 'red_convertida'}

# ------------------------------------------------------------------ el contrato del inventario del expediente (RF-47)
#: Dónde deja la tarjeta del VNR el inventario que el VAD consume, y su contrato.
INVENTARIO_VNR = Path('derivados') / 'vnr' / 'inventario_vnr.json'
CONTRATO_INVENTARIO = 'inventario_vnr_v1'
#: Los elementos lineales llevan su traza como LineString; los puntuales, como Point (la SED real del Anexo 6).
ELEMENTOS_LINEALES = ('tramo_mt', 'tramo_bt')
_SHA = re.compile(r'^[0-9a-f]{64}$')


@dataclass(frozen=True)
class GrupoTdr:
    grupo: int
    periodo: str
    articulo: str
    pagina: str
    lineas: str

    @property
    def cita(self) -> str:
        donde = ', '.join(x for x in (self.articulo, f'pág. {self.pagina}' if self.pagina else '',
                                      f'líneas {self.lineas}' if self.lineas else '') if x)
        return donde


@dataclass(frozen=True)
class OpcionTdr:
    acto: str
    titulo: str
    version: str
    estado: str
    obliga: bool
    grupos: tuple[GrupoTdr, ...]

    def como_dict(self) -> dict[str, Any]:
        return {'acto': self.acto, 'titulo': self.titulo, 'version': self.version, 'estado': self.estado,
                'obliga': self.obliga,
                'grupos': [{'grupo': g.grupo, 'periodo': g.periodo, 'articulo': g.articulo, 'pagina': g.pagina,
                            'lineas': g.lineas, 'cita': g.cita} for g in self.grupos]}


@dataclass(frozen=True)
class Etapa:
    numero: str
    numeral: str
    nombre: str
    alcance: str
    formatos: str
    pagina: str
    lineas: str
    acto: str
    articulo: str

    @property
    def fuente(self) -> str:
        return f'normativa:{self.acto}#{CLAVE_ETAPAS}'

    @property
    def cita(self) -> str:
        return f'{self.acto}, numeral {self.numeral}' + (f', pág. {self.pagina}' if self.pagina else '') + (
            f', líneas {self.lineas}' if self.lineas else '')

    def como_dict(self) -> dict[str, Any]:
        return {'numero': self.numero, 'numeral': self.numeral, 'nombre': self.nombre, 'alcance': self.alcance,
                'formatos': self.formatos, 'cita': self.cita, 'fuente': self.fuente}


def _hoy() -> str:
    return date.today().isoformat()


def _grupos(norma) -> tuple[GrupoTdr, ...]:
    grupos = []
    for r in norma.reglas:
        m = _GRUPO.match(r.clave)
        if m:
            grupos.append(GrupoTdr(int(m.group(1)), str(r.valor), r.articulo_o_anexo, str(r.pagina), str(r.lineas)))
    return tuple(sorted(grupos, key=lambda g: g.grupo))


def opciones_tdr(registro: RegistroNormativo, fecha: str | None = None) -> list[OpcionTdr]:
    """108:RF-37, RF-38: las normas de la biblioteca que registran grupos de fijación del VAD, con su versión, su
    estado, si obligan en ``fecha`` y el periodo de cada grupo con su cita. Una regla de grupo de la capa del usuario
    entra sola."""
    fecha = fecha or _hoy()
    salida = []
    for acto in sorted(registro.normas):
        norma = registro.normas[acto]
        grupos = _grupos(norma)
        if grupos:
            salida.append(OpcionTdr(acto, norma.titulo, norma.version, norma.estado_juridico,
                                    bool(norma.obligatoria_en(fecha)), grupos))
    return salida


def periodo_del_grupo(registro: RegistroNormativo, grupo: int, version_tdr: str, fecha: str | None = None) -> str:
    """108:RF-35, RF-36: el periodo del estudio, el de la regla ``vad.grupo.<grupo>.periodo`` del TdR elegido. Si el
    acto no la trae (la resolución que aprueba el TdR remite a su anexo), la vigente de la biblioteca. Sin regla, se
    rechaza nombrándola: no se supone ningún periodo."""
    norma = registro.normas.get(version_tdr)
    if norma is None:
        raise VadError(f'la versión del TdR {version_tdr!r} no está en la biblioteca normativa')
    clave = f'vad.grupo.{int(grupo)}.periodo'
    propia = next((r for r in norma.reglas if r.clave == clave), None)
    if propia is not None:
        return str(propia.valor)
    try:
        return str(registro.regla(clave, fecha).regla.valor)
    except RegistroError:
        raise VadError(f'el TdR {version_tdr} no registra el grupo {int(grupo)}: falta la regla {clave} en la '
                       'biblioteca normativa') from None


CLAVE_PLAZOS = 'vad.plazos.entrega'
NOTA_DIAS_UTILES = 'sin calendario de feriados registrado: día útil es de lunes a viernes'
#: 108:RF-122: los feriados del país, de la norma que los fija (art. 6 del DL 713 en su texto vigente).
CLAVE_FERIADOS = 'feriados.nacionales'
_MOVIBLES = {'jueves_santo': -3, 'viernes_santo': -2}


def domingo_de_pascua(anio: int) -> date:
    """El Domingo de Pascua del calendario gregoriano (algoritmo anónimo de Meeus/Jones/Butcher)."""
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l_) // 433
    mes = (h + l_ - 7 * m + 90) // 25
    return date(anio, mes, (h + l_ - 7 * m + 33 * mes + 19) % 32)


def feriados_del_anio(registro: RegistroNormativo, anio: int, fecha: str | None = None) -> tuple[set[date], str]:
    """108:RF-122: los feriados de ``anio`` según la regla ``feriados.nacionales`` (los fijos por su día y Jueves y
    Viernes Santo por la Pascua del año), con la cita de la norma; sin la regla, ninguno y vacío. Antes los plazos del
    numeral 10 contaban de lunes a viernes: el 1 de mayo de 2026 es feriado y el primer día útil de mayo es el lunes 4."""
    try:
        rv = registro.regla(CLAVE_FERIADOS, fecha)
    except RegistroError:
        return set(), ''
    dias: set[date] = set()
    pascua = domingo_de_pascua(anio)
    for f in rv.regla.valor or ():
        if f.get('movible') in _MOVIBLES:
            dias.add(pascua + timedelta(days=_MOVIBLES[f['movible']]))
        elif f.get('dia'):
            mes, dia = (int(x) for x in str(f['dia']).split('-'))
            dias.add(date(anio, mes, dia))
        else:
            raise VadError(f'{CLAVE_FERIADOS}: cada feriado trae su «dia» (MM-DD) o es movible conocido, no {f!r}')
    return dias, f'{rv.norma.acto}, {rv.regla.articulo_o_anexo}'


def _dia_util(desde: date, n: int, feriados: set[date] | None = None) -> date:
    """El n-ésimo día útil (lunes a viernes que no es feriado) contando desde ``desde`` incluido (n ≥ 1)."""
    dia, cuenta = desde, 0
    feriados = feriados or set()
    while True:
        if dia.weekday() < 5 and dia not in feriados:
            cuenta += 1
            if cuenta == n:
                return dia
        dia += timedelta(days=1)


def plazos_de_entrega(registro: RegistroNormativo, grupo: int, *, recepcion_observaciones: str | None = None,
                      fecha: str | None = None) -> dict[str, Any]:
    """108:RF-82: las fechas límite del numeral 10 de los TdR (``vad.plazos.entrega``): el Informe del Estudio, el
    primer día útil de mayo del año del grupo; el Informe Definitivo, el décimo día útil desde la recepción de las
    observaciones (contado desde el día siguiente). Sin la regla o sin el año del grupo, un hueco con su nombre; sin la
    recepción, el definitivo queda sin fecha y se dice por qué. La revisión de los TdR (2026-12-08) halló que ningún
    plazo estaba registrado ni se avisaba."""
    try:
        rv = registro.regla(CLAVE_PLAZOS, fecha)
    except RegistroError as exc:
        return {'hueco': f'falta la regla {CLAVE_PLAZOS} en la biblioteca normativa: {exc}'}
    valor = rv.regla.valor if isinstance(rv.regla.valor, Mapping) else {}
    cita = f'{rv.norma.acto}, numeral {rv.regla.articulo_o_anexo}'
    inf, dfn = valor.get('informe') or {}, valor.get('definitivo') or {}
    anio = (inf.get('anio_por_grupo') or {}).get(str(int(grupo)))
    def feriados(*anios: int) -> tuple[set[date], str]:
        dias_f, de = set(), ''
        for a in anios:
            d, de = feriados_del_anio(registro, a, fecha)
            dias_f |= d
        return dias_f, de
    try:
        f_inf, cita_feriados = feriados(int(anio)) if anio is not None else (set(), '')
        informe = (_dia_util(date(int(anio), int(inf['mes']), 1), int(inf['dia_util']), f_inf).isoformat()
                   if anio is not None else None)
        dias = int(dfn['dias_utiles'])
    except (KeyError, TypeError, ValueError) as exc:
        return {'hueco': f'{CLAVE_PLAZOS} no trae el mes, el día útil y los días del definitivo que se esperan: {exc}'}
    if not cita_feriados:
        cita_feriados = feriados(date.today().year)[1]
    nota = (f'día útil es de lunes a viernes sin los feriados de {cita_feriados}' if cita_feriados
            else NOTA_DIAS_UTILES)
    salida: dict[str, Any] = {'hueco': '', 'cita': cita, 'nota': nota, 'informe': informe,
                              'informe_motivo': '' if informe else f'los TdR no registran el año del grupo {int(grupo)}',
                              'definitivo': None, 'definitivo_motivo': 'falta la recepción de las observaciones'}
    if recepcion_observaciones:
        try:
            recibido = date.fromisoformat(str(recepcion_observaciones)[:10])
        except ValueError:
            salida['definitivo_motivo'] = f'la recepción de las observaciones no es una fecha: {recepcion_observaciones!r}'
        else:
            f_def, _ = feriados(recibido.year, recibido.year + 1)
            salida['definitivo'] = _dia_util(recibido + timedelta(days=1), dias, f_def).isoformat()
            salida['definitivo_motivo'] = ''
    return salida


def etapas_registradas(registro: RegistroNormativo, fecha: str | None = None) -> tuple[tuple[Etapa, ...], str]:
    """108:RF-39: las etapas de la regla ``vad.etapas`` en su orden, o ningunas y el hueco que nombra la regla."""
    try:
        rv = registro.regla(CLAVE_ETAPAS, fecha)
    except RegistroError as exc:
        return (), f'falta la regla {CLAVE_ETAPAS} en la biblioteca normativa: {exc}'
    valor = rv.regla.valor
    if not isinstance(valor, list) or not all(isinstance(e, Mapping) for e in valor):
        return (), f'la regla {CLAVE_ETAPAS} de {rv.norma.acto} no es una lista de etapas'
    etapas = tuple(Etapa(str(e.get('numero', '')), str(e.get('numeral', '')), str(e.get('nombre', '')),
                         str(e.get('alcance', '')), str(e.get('formatos', '')), str(e.get('pagina', '')),
                         str(e.get('lineas', '')), rv.norma.acto, rv.regla.articulo_o_anexo) for e in valor)
    return etapas, ''


def _num(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and valor == valor


def _traza_valida(traza: Any, lineal: bool) -> bool:
    if not isinstance(traza, Mapping):
        return False
    coords = traza.get('coordenadas')
    if lineal:
        return traza.get('tipo') == 'LineString' and isinstance(coords, list) and len(coords) >= 2 and all(
            isinstance(c, list) and len(c) >= 2 and all(_num(x) for x in c[:2]) for c in coords)
    return traza.get('tipo') in ('Point', 'LineString') and isinstance(coords, list) and bool(coords)


def validar_inventario_vnr(datos: Any) -> dict[str, Any]:
    """108:RF-47: el inventario del expediente VNR-GIS tal como lo consume el VAD (contrato ``inventario_vnr_v1``):
    la huella del expediente, por sistema típico cada elemento con su código VNR, cantidad, unidad y traza (los tramos
    de MT y BT con su LineString), y el VNR de referencia. Lo que no cumple se rechaza nombrando el sistema, el elemento
    y la clave: el VAD no rellena un inventario."""
    if not isinstance(datos, Mapping) or datos.get('contrato') != CONTRATO_INVENTARIO:
        raise VadError(f'el inventario del expediente VNR-GIS no declara el contrato {CONTRATO_INVENTARIO}')
    exp = datos.get('expediente')
    if not isinstance(exp, Mapping) or not _SHA.match(str(exp.get('huella') or '')):
        raise VadError('el inventario no trae la huella (sha256) del expediente VNR-GIS en «expediente.huella»')
    sistemas = datos.get('sistemas')
    if not isinstance(sistemas, list) or not sistemas:
        raise VadError('el inventario no trae ningún sistema en «sistemas»')
    vistos = set()
    for s in sistemas:
        nombre = str((s or {}).get('sistema') or '') if isinstance(s, Mapping) else ''
        if not nombre or nombre in vistos:
            raise VadError(f'un sistema del inventario sin nombre o repetido: {nombre!r}')
        vistos.add(nombre)
        if not str(s.get('sector_tipico') or ''):
            raise VadError(f'{nombre}: falta «sector_tipico»')
        elementos = s.get('elementos')
        if not isinstance(elementos, list) or not elementos:
            raise VadError(f'{nombre}: no trae ningún elemento en «elementos»')
        for i, e in enumerate(elementos):
            tipo = str((e or {}).get('elemento') or f'elemento {i + 1}') if isinstance(e, Mapping) else f'elemento {i + 1}'
            if not isinstance(e, Mapping):
                raise VadError(f'{nombre} · {tipo}: no es un objeto')
            for clave in ('elemento', 'codigo_vnr', 'unidad'):
                if not str(e.get(clave) or '').strip():
                    raise VadError(f'{nombre} · {tipo}: falta «{clave}»')
            if not _num(e.get('cantidad')) or e['cantidad'] < 0:
                raise VadError(f'{nombre} · {tipo}: «cantidad» tiene que ser un número no negativo')
            lineal = e['elemento'] in ELEMENTOS_LINEALES
            if (lineal or e.get('traza') is not None) and not _traza_valida(e.get('traza'), lineal):
                raise VadError(f'{nombre} · {tipo}: falta «traza» o no es válida (los tramos llevan su LineString, '
                               'la traza real que conserva el Anexo 6)')
    vnr = datos.get('vnr')
    if not isinstance(vnr, Mapping) or not _num(vnr.get('total')) or not str(vnr.get('moneda') or ''):
        raise VadError('el inventario no trae el VNR de referencia en «vnr» (con «moneda» y «total»)')
    return dict(datos)


def leer_inventario_vnr(espacio: Path | str) -> dict[str, Any] | None:
    """El inventario del expediente que la tarjeta del VNR deja en el espacio, validado; ``None`` si no lo hay."""
    ruta = Path(espacio) / INVENTARIO_VNR
    if not ruta.is_file():
        return None
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise VadError(f'{INVENTARIO_VNR.as_posix()}: no se puede leer ({exc})') from None
    return validar_inventario_vnr(datos)


# ------------------------------------------------------------------ el caso desde el espacio
def _sistemas_de_la_red(espacio: Path) -> tuple[dict | None, list[str]]:
    red = fe.red_del_espacio(espacio)
    if red is None:
        return None, []
    rel = red.get('canonical')
    if not rel:
        return red, []
    try:
        canonical = json.loads((espacio / rel).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return red, []
    sistemas = {str(s.get('system_id') or s.get('id') or '') for s in canonical.get('systems') or ()
                if isinstance(s, Mapping)}
    sistemas |= {str(f.get('system_id') or '') for f in canonical.get('feeders') or () if isinstance(f, Mapping)}
    return red, sorted(s for s in sistemas if s)


def _sistemas_del_expediente(espacio: Path, red: Mapping[str, Any]) -> list[str]:
    """108:RF-152: los sistemas eléctricos del expediente VNR-GIS que la red del espacio cita (``expediente.ruta``),
    los que tienen sector típico. Espacio de prueba (2026-12-09): la red de VNR-GIS no trae sistemas en su canonical,
    el expediente sí (20), y el VAD desde el espacio respondía 422 sin mirarlo."""
    rel = str((red.get('expediente') or {}).get('ruta') or '')
    ruta = (espacio / rel).resolve() if rel else None
    if ruta is None or not ruta.is_relative_to(espacio.resolve()) or not ruta.is_file():
        return []
    try:
        sistemas = json.loads(ruta.read_text(encoding='utf-8')).get('sistemas') or {}
    except (OSError, ValueError):
        return []
    return sorted(str(s) for s, d in sistemas.items() if isinstance(d, Mapping) and str(d.get('sector') or ''))


def _presente(espacio: Path, clase: str) -> tuple[bool, dict[str, Any]]:
    if clase == 'expediente_vnr':
        try:
            inv = leer_inventario_vnr(espacio)
        except VadError as exc:
            return False, {'motivo': str(exc)}
        if inv is None:
            return False, {'motivo': f'el espacio no tiene el inventario del expediente VNR-GIS '
                                     f'({INVENTARIO_VNR.as_posix()}, contrato {CONTRATO_INVENTARIO})'}
        return True, {'huella': inv['expediente']['huella'], 'sistemas': len(inv['sistemas'])}
    if clase == 'red_convertida':
        red, sistemas = _sistemas_de_la_red(espacio)
        return bool(sistemas), {'huella': (red or {}).get('huella', ''), 'fuente': (red or {}).get('fuente', ''),
                                'sistemas': len(sistemas)}
    if clase not in fe.CLASES:
        return False, {}
    f = fe.vigente(espacio, clase)
    return f is not None, ({'id': f.id, 'nombre': f.nombre, 'huella': f.huella} if f else {})


def _vinculadas(vinculos: Mapping[str, Any] | None) -> set[str] | None:
    if vinculos is None:
        return None
    vad = ((vinculos.get('modulos') or {}).get('vad') or {})
    return {str(c.get('clase')) for c in vad.get('compartidas') or () if isinstance(c, Mapping)}


def caso_del_espacio(espacio: Path | str, carpeta_caso: Path | str,
                     vinculos: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """108:RF-40, RF-42: escribe ``<carpeta_caso>/sistemas.json`` con un sistema por sistema eléctrico de la red
    convertida del espacio, su origen y la huella de cada fuente vinculada; sin red o sin sistemas, rechaza antes de
    escribir nada."""
    espacio, carpeta = Path(espacio), Path(carpeta_caso)
    red, sistemas = _sistemas_de_la_red(espacio)
    if red is None:
        raise VadError('el espacio no tiene la red convertida: cárguela antes de armar el estudio desde el espacio')
    inventario = leer_inventario_vnr(espacio)  # 108:RF-47: uno que no cumple el contrato se rechaza, no se ignora
    if not sistemas and inventario is None:
        sistemas = _sistemas_del_expediente(espacio, red)                                      # 108:RF-152
    if not sistemas and inventario is None:
        raise VadError(f'la red convertida del espacio (fuente {red.get("fuente") or "sin nombre"}) no trae sistemas '
                       'eléctricos: el VAD se arma por sistema; cargue una red que los traiga o suba el caso')
    clases = sorted((_vinculadas(vinculos) or {'red_convertida', 'sicodi', 'medicion', 'interrupciones'})
                    - {'perfil'} | {'red_convertida', 'expediente_vnr'})
    fuentes = []
    for clase in clases:
        presente, datos = _presente(espacio, clase)
        fuentes.append({'clase': clase, 'presente': presente, **datos})
    partes: dict[str, dict[str, Any]] = {}
    if inventario is not None:
        # Los sistemas típicos del expediente mandan: el inventario del Anexo 2 y la traza del Anexo 6 salen de él.
        por_sistema = (inventario.get('vnr') or {}).get('por_sistema') or {}
        por_nivel = (inventario.get('vnr') or {}).get('por_nivel') or {}                     # 108:RF-152
        for s in inventario['sistemas']:
            partes[s['sistema']] = {'sistema': s['sistema'], 'sector_tipico': s['sector_tipico'],
                                    'elementos': s['elementos'], 'expediente': inventario['expediente'],
                                    'vnr': por_sistema.get(s['sistema']),
                                    'vnr_por_nivel': por_nivel.get(s['sistema'])}
        sistemas = sorted(partes)
    carpeta.mkdir(parents=True, exist_ok=True)
    for s, parte in partes.items():
        write_json_atomic(carpeta / f'inventario_{s}.json', parte)
    caso = {'sistemas': {s: ({'inventario_vnr': f'inventario_{s}.json'} if s in partes else {}) for s in sistemas},
            'origen': 'espacio', 'fuentes': fuentes}
    write_json_atomic(carpeta / 'sistemas.json', caso)
    return caso


def fuentes_del_caso(espacio: Path | str, formatos, vinculos: Mapping[str, Any] | None) -> dict[str, list[dict]]:
    """108:RF-41: cada formato del Anexo 2 y cada paso de la empresa modelo con su fuente en el espacio y si está. Lo
    que no tiene fuente, o cuya fuente no vincula ``vinculos.json`` al VAD, es un hueco con su motivo, nunca un
    formato relleno."""
    espacio = Path(espacio)
    vinculadas = _vinculadas(vinculos) or set()
    cache: dict[str, bool] = {}

    def esta(clase: str) -> bool:
        if clase not in cache:
            cache[clase] = _presente(espacio, clase)[0]
        return cache[clase]

    filas = []
    for f in formatos.todos():
        clases = list(FUENTES_POR_CATEGORIA.get(f.categoria, ()))
        sueltas = [c for c in clases if VINCULO_DE.get(c, c) not in vinculadas]
        if not clases:
            estado, motivo = 'sin_fuente', (f'ninguna fuente del espacio trae la información {f.categoria} de la '
                                            'empresa: llega con el caso del estudio (vad_caso)')
        elif sueltas:
            estado, motivo = 'sin_fuente', (f'{", ".join(sueltas)} no está vinculada al VAD en la matriz de vínculos '
                                            '(config/modulos/vinculos.json)')
        else:
            faltan = [c for c in clases if not esta(c)]
            estado = 'falta_fuente' if faltan else 'fuente_en_el_espacio'
            motivo = f'falta en el espacio: {", ".join(faltan)}' if faltan else ''
        filas.append({'id': f.id, 'titulo': f.titulo, 'categoria': f.categoria, 'fuentes': clases, 'estado': estado,
                      'motivo': motivo})
    pasos = []
    for p, c in FUENTES_POR_PASO:
        vinculada = VINCULO_DE.get(c, c) in vinculadas
        pasos.append({'paso': p, 'fuente': c, 'vinculada': vinculada, 'presente': vinculada and esta(c)})
    return {'formatos': filas, 'pasos': pasos}


# ------------------------------------------------------------------ las etapas con su estado
def _falta_de_pasos(nombres: tuple[str, ...], linea: Mapping[str, Any] | None) -> list[str]:
    pasos = (linea or {}).get('pasos') or {}
    falta = []
    for p in nombres:
        r = pasos.get(p) or {}
        estado = r.get('estado') or 'sin armar'
        if estado != 'OK':
            detalle = r.get('motivo') or r.get('error') or ''
            falta.append(f'{ETIQUETA_PASO.get(p, p)}: {estado}' + (f' · {detalle}' if detalle else ''))
    return falta


def _falta_de_etapa_iii(linea: Mapping[str, Any] | None) -> list[str]:
    """108:RF-95: el PIDE como paso de la línea, y cada cargo adicional que el paso «cargos_adicionales» no calculó, con
    su hueco; uno calculado ya no se nombra."""
    falta = _falta_de_pasos(PASOS_DE_ETAPA['III'], linea)
    paso = ((linea or {}).get('pasos') or {}).get(PASO_CARGOS) or {}
    rubros = paso.get('rubros') or {}
    for clave, nombre in RUBROS_ETAPA_III.items():
        r = rubros.get(clave) or {}
        if r.get('calculado') is True:
            continue
        motivo = r.get('hueco') or paso.get('motivo') or paso.get('error') or 'sin calcular'
        falta.append(f'{nombre}: {motivo}')
    return falta


def _anexo2_completo(armado: Mapping[str, Any] | None) -> bool:
    sistemas = (armado or {}).get('sistemas') or {}
    return bool(sistemas) and all(((r.get('pasos') or {}).get('anexo2') or {}).get('completo') is True
                                  for r in sistemas.values())


def procedimiento(registro: RegistroNormativo, espacio: Path | str, formatos, vinculos: Mapping[str, Any] | None,
                  armado: Mapping[str, Any] | None = None, linea: Mapping[str, Any] | None = None,
                  fecha: str | None = None) -> dict[str, Any]:
    """108:RF-43: las etapas del TdR en su orden, cada una con su numeral, su cita, su estado (``sin_empezar``,
    ``incompleta`` o ``completa``) y lo que le falta, sacado del armado, de la línea y de las fuentes del espacio."""
    etapas, hueco = etapas_registradas(registro, fecha)
    if hueco:
        return {'hueco': hueco, 'etapas': []}
    fuentes = fuentes_del_caso(espacio, formatos, vinculos)
    empezado = armado is not None or linea is not None
    salida = []
    for e in etapas:
        if e.numero == 'I':
            falta = [] if _anexo2_completo(armado) else [
                f"{f['id']}: {f['motivo']}" for f in fuentes['formatos'] if f['estado'] != 'fuente_en_el_espacio']
        elif e.numero == 'III':
            falta = _falta_de_etapa_iii(linea)
        else:
            falta = _falta_de_pasos(PASOS_DE_ETAPA.get(e.numero, ()), linea)
        if not empezado:
            estado = 'sin_empezar'
            falta = ['la empresa modelo no se ha armado'] + falta
        else:
            estado = 'incompleta' if falta else 'completa'
        salida.append({**e.como_dict(), 'estado': estado, 'falta': falta})
    return {'hueco': '', 'etapas': salida}
