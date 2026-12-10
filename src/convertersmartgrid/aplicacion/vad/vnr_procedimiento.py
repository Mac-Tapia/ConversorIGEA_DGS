"""El procedimiento de la Guía del VNR (RCD 232-2017-OS/CD) en la pestaña «Estudio VNR» (108:RF-60 a RF-68).

Orden del usuario del 2026-12-06: «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus normativas». Hasta ese día la
pestaña era un formulario: pedía como texto libre el año, la resolución y el sector del SICODI, entregaba dos de los
cuatro formatos y no hacía las altas y bajas ni la validación previa. Aquí está lo que la web añade, sin una cifra de la
norma en el código: cada paso sale de la metodología del entregable (``dominio/metodologia_entregables``) y cada valor
del registro normativo (``config/normativa/rcd_232_2017.json``). Lo que el registro no trae es un hueco con su clave.

- :func:`calendario`: el corte del VNR y el plazo de remisión de un año de remisión (arts. 17.2 y 19.2).
- :func:`validar_inventario`: la validación previa del inventario (arts. 9.3, 9.6 y 11.2).
- :func:`formato_d1`: el D1 de las INE, con sus filas como hueco si la empresa no dio sus costos (arts. 12.1 y 16.5).
- :func:`secuencia`: la secuencia de la Guía con el estado de cada paso en el espacio.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any

from ...dominio.metodologia_entregables import metodologia
from ...dominio.registro_normativo import RegistroError, RegistroNormativo
from .vnr_guia import FilaFormato, Formato, formato_ine

R_FECHA = 'vnr.remision.fecha'
R_IDENTIFICADORES = 'vnr.informacion.identificadores'
R_UTM = 'vnr.informacion.utm_zonas'
R_FORMATOS = 'vnr.remision.formatos'
R_COSTOS = 'vnr.valorizacion.costos_ie'
R_ETAPAS_AB = 'vnr.altas_bajas.etapas'
#: Cuántas incidencias de la validación se dejan en el resultado; el total se dice siempre.
TOPE_INCIDENCIAS = 200
#: Las tablas del inventario canónico y el campo de su identificador (art. 9.3: único en su tabla).
TABLAS = (('nodes', 'node_id', 'nodo'), ('sections', 'section_id', 'tramo MT'),
          ('sections_bt', 'section_id', 'tramo BT'), ('transformers', 'transformer_id', 'SED'),
          ('switches', 'switch_id', 'equipo de maniobra'), ('loads', 'load_id', 'carga'))
# UTM con datum WGS84 (326zz norte, 327zz sur) o PSAD56 (248zz norte; 248(zz+60) sur: 24877 es la zona 17 sur), como
# admite el art. 5.3 de la Guía; la revisión del 2026-12-08 halló que un PSAD56 válido salía como incidencia.
_UTM = re.compile(r'^(?:EPSG:)?(32[67]|248)(\d{2})$', re.I)


def _zona_utm(m: re.Match) -> int:
    n = int(m.group(2))
    return n - 60 if m.group(1) == '248' and n > 60 else n


class ProcedimientoError(ValueError):
    """Una regla del procedimiento que el registro no trae: se nombra su clave (108:RF-60)."""


def _cita(v) -> str:
    return f'{v.norma.acto}, {v.regla.articulo_o_anexo}'


def _regla(registro: RegistroNormativo, clave: str, fecha: str | None):
    try:
        return registro.regla(clave, fecha)
    except RegistroError as exc:
        raise ProcedimientoError(f'la biblioteca normativa no trae {clave}: {exc}') from exc


@dataclass(frozen=True)
class Calendario:
    """El corte y el plazo de un año de remisión (108:RF-62)."""

    anio_remision: int
    corte: str        # ISO: el VNR es «al 31 de diciembre del año que corresponda» (art. 17.2)
    anio_vnr: int
    limite: str       # ISO: el último día hábil de febrero del año de remisión (art. 19.2)
    altas_bajas_desde: str
    altas_bajas_hasta: str
    cita: str
    nota: str

    def como_dict(self) -> dict[str, Any]:
        return asdict(self)


def _ultimo_habil(anio: int, mes: int) -> date:
    siguiente = date(anio + (mes == 12), mes % 12 + 1, 1)
    dia = siguiente - timedelta(days=1)
    while dia.weekday() >= 5:
        dia -= timedelta(days=1)
    return dia


def calendario(anio_remision: int, registro: RegistroNormativo, fecha: str | None = None) -> Calendario:
    """108:RF-62: del año de remisión, la fecha de corte del VNR, el periodo de las altas y bajas y la fecha límite, con
    la regla ``vnr.remision.fecha`` (art. 19.2). Sin calendario de feriados registrado, «último día hábil» es el último
    de lunes a viernes, y se dice."""
    v = _regla(registro, R_FECHA, fecha)
    valor = v.regla.valor or {}
    try:
        corte, limite = valor['corte'], valor['limite']
        anio_corte = int(anio_remision) - int(corte['anios_antes_de_la_remision'])
        dia_corte = date(anio_corte, int(corte['mes']), int(corte['dia']))
        mes_limite = int(limite['mes'])
        periodo = valor.get('periodo_altas_bajas') or {}
    except (KeyError, TypeError, ValueError) as exc:
        raise ProcedimientoError(f'{R_FECHA} no trae el corte y el límite que se esperan: {exc}') from exc
    if limite.get('dia') != 'ultimo_habil':
        raise ProcedimientoError(f'{R_FECHA}: día límite «{limite.get("dia")}» que el conversor no sabe leer')
    anio_ab = int(anio_remision) - int(periodo.get('anios_antes_de_la_remision', corte['anios_antes_de_la_remision']))
    desde = periodo.get('desde', '01-01').split('-')
    hasta = periodo.get('hasta', '31-12').split('-')  # día-mes, como la regla
    return Calendario(int(anio_remision), dia_corte.isoformat(), anio_corte,
                      _ultimo_habil(int(anio_remision), mes_limite).isoformat(),
                      date(anio_ab, int(desde[1]), int(desde[0])).isoformat(),
                      date(anio_ab, int(hasta[1]), int(hasta[0])).isoformat(), _cita(v),
                      'sin calendario de feriados registrado: el último día hábil es el último de lunes a viernes')


def calendario_de_fijacion(anio_fijacion: int, guia: Mapping | None = None,
                           anio_declarado: str | int | None = None) -> dict[str, Any]:
    """108:RF-108, art. 19.1: la información para actualizar el VNR es la del 31 de diciembre del año anterior a la
    fijación, y se presenta hasta el último día hábil de febrero del año de la fijación. Con el año de fijación que
    declara el expediente (``AnhoFijacion``, Tabla N° 1 del Anexo 4), dice si coincide; sin él, lo dice como hueco."""
    from .vnr_guia import cargar_guia_tablas

    g = (guia if guia is not None else cargar_guia_tablas())['art_19_1']
    anio = int(anio_fijacion)
    salida: dict[str, Any] = {
        'anio_fijacion': anio, 'corte': date(anio - 1, 12, 31).isoformat(),
        'limite': _ultimo_habil(anio, 2).isoformat(),
        'cita': f'RCD 232-2017-OS/CD, art. 19.1 (líneas {g["lineas"]}, pág. {g["pagina"]})',
        'nota': 'sin calendario de feriados registrado: el último día hábil es el último de lunes a viernes',
        'incidencias': [], 'huecos': []}
    declarado = str(anio_declarado or '').strip()
    if not declarado:
        salida['huecos'].append('el expediente no declara su año de fijación (AnhoFijacion de la tabla de la empresa)')
    elif declarado != str(anio):
        salida['incidencias'].append(f'el expediente declara el año de fijación {declarado} y el estudio se hace para '
                                     f'{anio}: su corte sería el 31-12-{int(declarado) - 1 if declarado.isdigit() else "?"}')
    return salida


def validar_inventario(modelo: Any, registro: RegistroNormativo, fecha: str | None = None) -> dict[str, Any]:
    """108:RF-64: la validación previa del inventario (art. 11.2): identificadores únicos en su tabla (art. 9.3) y
    coordenadas UTM de una sola zona de las registradas (art. 9.6). Devuelve el total, las primeras incidencias con su
    elemento y su cita, y los huecos de las reglas que faltan. No corta el estudio."""
    incidencias: list[dict[str, str]] = []
    huecos: list[str] = []
    try:
        v = _regla(registro, R_IDENTIFICADORES, fecha)
        for tabla, campo, nombre in TABLAS:
            ids = Counter(str(getattr(x, campo, '') or '') for x in (getattr(modelo, tabla, None) or ()))
            for ident, n in sorted(ids.items()):
                if not ident:
                    incidencias.append({'regla': R_IDENTIFICADORES, 'cita': _cita(v), 'elemento': f'{nombre} sin id',
                                        'motivo': f'{n} sin identificador'})
                elif n > 1:
                    incidencias.append({'regla': R_IDENTIFICADORES, 'cita': _cita(v), 'elemento': f'{nombre} {ident}',
                                        'motivo': f'identificador repetido {n} veces en su tabla'})
    except ProcedimientoError as exc:
        huecos.append(str(exc))
    try:
        v = _regla(registro, R_UTM, fecha)
        zonas = [int(z) for z in (v.regla.valor or [])]
        meta = getattr(modelo, 'metadata', None) or {}
        crs = str(meta.get('working_crs') or '').strip()
        m = _UTM.match(crs)
        if not crs:
            incidencias.append({'regla': R_UTM, 'cita': _cita(v), 'elemento': 'inventario',
                                'motivo': 'no declara su sistema de coordenadas'})
        elif not m or _zona_utm(m) not in zonas:
            incidencias.append({'regla': R_UTM, 'cita': _cita(v), 'elemento': 'inventario',
                                'motivo': f'{crs} no es UTM de una de las zonas {", ".join(map(str, zonas))}'})
    except ProcedimientoError as exc:
        huecos.append(str(exc))
    return {'incidencias': len(incidencias), 'detalle': incidencias[:TOPE_INCIDENCIAS], 'huecos': huecos}


def formatos_de_la_guia(registro: RegistroNormativo, fecha: str | None = None) -> tuple[str, ...]:
    """108:RF-66: los formatos que se entregan (art. 20.2), del registro."""
    return tuple(str(x) for x in (_regla(registro, R_FORMATOS, fecha).regla.valor or ()))


def formato_d1(anexo5: Mapping, registro: RegistroNormativo, *, ine: Mapping[str, tuple[float, float]] | None = None,
               ambito: str = '', moneda: str = '', fecha: str | None = None) -> Formato:
    """108:RF-66: el D1 (INE por unidad de gestión). Con los costos de la empresa, el de :func:`formato_ine`; sin
    ellos, cada fila es un hueco que cita la regla de la valorización de las INE (art. 12.1), nunca un cero."""
    if ine:
        return formato_ine(ine, anexo5, ambito=ambito, moneda=moneda)
    v = _regla(registro, R_COSTOS, fecha)
    motivo = f'sin los costos de las INE de la empresa ({_cita(v)}: «con los costos suministrados por las empresas»)'
    filas = tuple(FilaFormato('4', f['item'], f['descripcion'], f['unidad'], 0.0, None, None, (motivo,))
                  for f in anexo5['filas'] if f['grupo'] == '4')
    return Formato('D1', anexo5['formatos']['D1'], ambito, moneda, filas, ())


def sectores_del_inventario(modelo_o_dict: Any) -> list[str]:
    """Los sectores típicos que el inventario VNR-GIS declara por sistema (``metadata.estructura_fuente``, 055:RF-1)."""
    meta = (modelo_o_dict.get('metadata') if isinstance(modelo_o_dict, Mapping)
            else getattr(modelo_o_dict, 'metadata', None)) or {}
    estructura = meta.get('estructura_fuente') or {}
    return sorted({str(d.get('sector') or '').strip() for d in estructura.values()
                   if isinstance(d, Mapping) and str(d.get('sector') or '').strip()})


# ------------------------------------------------------------------ secuencia de la Guía (108:RF-61)
HECHO, FALTA, HUECO, REGULADOR = 'hecho', 'falta', 'hueco', 'regulador'


@dataclass
class EstadoEspacio:
    """Lo que el espacio tiene para el estudio VNR, sin leer libros: lo junta la web."""

    hay_red: bool = False
    sicodi: str = ''                 # nombre y resolución de la fuente vigente, vacío si no hay
    resultado: Mapping[str, Any] | None = None
    inventario_anterior: str = ''    # de dónde sale, vacío si no hay
    aviso_anterior: str = ''         # por qué no hay inventario anterior


def _estado_de_paso(aspectos: tuple[str, ...], e: EstadoEspacio, cal: Calendario | None) -> tuple[str, str]:
    r = e.resultado or {}
    if 'identificadores' in aspectos:
        return (HECHO, 'la red VNR-GIS cargada en el espacio') if e.hay_red else \
            (FALTA, 'cargue el paquete VNR-GIS de la empresa en «Entrada de datos»')
    if 'fecha_corte' in aspectos:
        return (HECHO, f'corte {cal.corte}; remisión hasta el {cal.limite}') if cal else (HUECO, 'sin la regla del corte')
    if 'validacion' in aspectos:
        v = r.get('validacion')
        if not v:
            return FALTA, 'se valida al calcular el VNR; la revisión, la verificación en campo y las observaciones son del regulador'
        return (HECHO, 'sin incidencias') if not v.get('incidencias') else \
            (HUECO, f'{v["incidencias"]} incidencias de la validación previa')
    if 'costos' in aspectos:
        return (HECHO, e.sicodi) if e.sicodi else (FALTA, 'suba el SICODI de la última fijación')
    if 'zonificacion' in aspectos:
        return (HECHO, ', '.join(f'{z}: {n}' for z, n in sorted((r.get('zonas_mt') or {}).items()))) \
            if r.get('zonas_mt') else (FALTA, 'se zonifica al calcular el VNR')
    if 'metrado' in aspectos:
        if not r:
            return FALTA, 'se adapta al calcular el VNR'
        return HECHO, f'{r.get("tramos_mt", 0)} porciones de tramo MT y {r.get("tramos_bt", 0)} de BT adaptadas'
    if 'formula' in aspectos:
        if not r:
            return FALTA, 'calcule el VNR'
        n = len(r.get('partidas_sin_costo') or [])
        return (HECHO, 'VNR completo') if r.get('completo') else (HUECO, f'{n} partidas sin costo estándar')
    if 'altas_bajas' in aspectos:
        ab = r.get('altas_bajas')
        if ab and not ab.get('error'):
            return HECHO, f'{ab["altas"]} altas, {ab["bajas"]} bajas y {ab["modificadas"]} modificadas'
        if e.inventario_anterior:
            return FALTA, f'inventario anterior: {e.inventario_anterior}; calcule el VNR'
        return FALTA, e.aviso_anterior or 'sin inventario anterior del espacio'
    if 'formatos' in aspectos:
        f = r.get('formatos') or {}
        if not f:
            return FALTA, 'calcule el VNR'
        con_huecos = sorted(k for k, d in f.items() if d.get('huecos'))
        return (HECHO, ', '.join(sorted(f))) if not con_huecos else (HUECO, f'con huecos: {", ".join(con_huecos)}')
    return HECHO, ''


def secuencia(registro: RegistroNormativo, espacio: EstadoEspacio, cal: Calendario | None,
              fecha: str | None = None) -> list[dict[str, Any]]:
    """108:RF-61: la secuencia de la Guía (la metodología del VNR, en su orden) con el estado de cada paso en el espacio y
    las citas de sus reglas. Un paso cuyas reglas faltan en el registro es un hueco que las nombra (108:RF-60). Tras ella,
    las etapas del art. 18 que hace el regulador (2 a 6), visibles y marcadas «regulador»."""
    met = metodologia(registro, 'vnr', fecha)
    faltan = {h.split(':', 1)[0]: h for h in met.huecos}
    salida = []
    for p in met.secuencia:
        citas = [_cita_de(met.reglas[a]) for a in p.aspectos if a in met.reglas]
        huecos = [faltan[a] for a in p.aspectos if a in faltan]
        estado, detalle = (HUECO, '; '.join(huecos)) if huecos else _estado_de_paso(p.aspectos, espacio, cal)
        salida.append({'orden': p.orden, 'paso': p.texto, 'citas': sorted(set(citas)), 'estado': estado,
                       'detalle': detalle})
    try:
        v = registro.regla(R_ETAPAS_AB, fecha)
        etapas = list(v.regla.valor or [])
        salida.append({'orden': len(salida) + 1, 'paso': 'revisión, verificación en campo, observaciones y subsanación '
                       f'({", ".join(e.replace("_", " ") for e in etapas[1:6])})', 'citas': [_cita(v)],
                       'estado': REGULADOR, 'detalle': 'las hace el regulador con lo remitido'})
    except RegistroError as exc:
        salida.append({'orden': len(salida) + 1, 'paso': 'etapas del regulador', 'citas': [], 'estado': HUECO,
                       'detalle': f'la biblioteca normativa no trae {R_ETAPAS_AB}: {exc}'})
    return salida


def _cita_de(c) -> str:
    return f'{c.acto}, {c.articulo}'


def resumen_de_formatos(formatos: Iterable[Formato]) -> dict[str, dict[str, Any]]:
    """Por formato, su título, su total en miles (``None`` con huecos) y cuántas filas tienen huecos. Con un B1 por
    sector y un C1 por sistema (108:RF-85), cada uno va por su hoja: «B1 2», «C1 SE01»."""
    return {getattr(f, 'hoja', f.codigo): {'titulo': f.titulo, 'ambito': f.ambito, 'total_miles': f.total_miles,
                       'huecos': sum(1 for x in f.filas if x.huecos)} for f in formatos}
