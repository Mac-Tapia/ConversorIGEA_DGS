"""La resolución de Precios en Barra vigente que carga el operador, leída con su esquema y su cita (107:RF-83).

Dos cosas del PIT salen de la fijación de Precios en Barra y no de la Norma Tarifas:

- los precios de potencia y de energía en la Barra de Referencia de Generación del área, con los que
  ``alternativas.evaluar`` valora las pérdidas (art. 11.3);
- las demandas nuevas reconocidas en ese estudio, que el num. 8.1.2.c manda considerar
  («Se considerarán las demandas nuevas reconocidas en el Estudio de Fijación de Precios en Barra vigentes»).

El conversor no descarga la resolución: el operador carga su transcripción (``precios_barra_v1``) junto al PDF que la
publica, y cada barra y cada demanda llevan su página y su cita. Antes de esto los precios los escribía el área en el
perfil sin resolución ni página, y las demandas reconocidas no entraban. Sin la transcripción, o con una que no está
vigente en la fecha del estudio, todo queda como hueco con su motivo: nunca se toman los precios de otra fijación.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError

__all__ = ['ESQUEMA', 'demandas_reconocidas', 'leer_precios_barra', 'precios_de_referencia', 'precios_del_estudio']

ESQUEMA = 'precios_barra_v1'
_BARRA = ('barra', 'moneda', 'potencia_kw_mes', 'energia_kwh', 'pagina', 'cita')
_DEMANDA = ('nombre', 'sistema', 'potencia_mw', 'pagina', 'cita')


def _sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open('rb') as fh:
        for bloque in iter(lambda: fh.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


def leer_precios_barra(ruta: Path | str | None, fecha: str) -> dict[str, Any]:
    """La transcripción de la resolución en ``ruta`` (JSON ``precios_barra_v1``), comprobada contra su PDF y su
    vigencia en ``fecha`` (AAAA-MM-DD). Devuelve ``{'resolucion', 'documento', 'barras', 'demandas_nuevas', 'huecos',
    'avisos'}``; sin ruta o sin vigencia, ``barras`` y ``demandas_nuevas`` vacías y el motivo en ``huecos``."""
    vacio: dict[str, Any] = {'resolucion': None, 'documento': None, 'barras': {}, 'demandas_nuevas': [],
                             'huecos': [], 'avisos': []}
    if not ruta:
        vacio['huecos'].append('el operador no cargó la resolución de Precios en Barra vigente (precios_barra_v1): '
                               'sin ella no hay precios de la Barra de Referencia ni demandas nuevas reconocidas')
        return vacio
    ruta = Path(ruta)
    if not ruta.is_file():
        vacio['huecos'].append(f'no existe la transcripción de Precios en Barra {ruta.name}')
        return vacio
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise PitError(f'{ruta.name}: no se lee como JSON ({exc})') from exc
    if not isinstance(datos, Mapping) or datos.get('esquema') != ESQUEMA:
        raise PitError(f'{ruta.name}: no es una transcripción {ESQUEMA}')
    for campo in ('resolucion', 'vigencia', 'documento'):
        if not datos.get(campo):
            raise PitError(f'{ruta.name}: falta «{campo}»; sin él la resolución no se cita')
    doc = dict(datos['documento'])
    if not doc.get('nombre') or not doc.get('sha256'):
        raise PitError(f'{ruta.name}: el documento necesita «nombre» y «sha256» del PDF de la resolución')
    pdf = ruta.parent / str(doc['nombre'])
    salida: dict[str, Any] = {**vacio, 'resolucion': str(datos['resolucion']), 'documento': doc,
                              'vigencia': dict(datos['vigencia'])}
    if pdf.is_file():
        hallado = _sha256(pdf)
        if hallado != str(doc['sha256']).lower():
            raise PitError(f'{ruta.name}: el PDF {pdf.name} tiene sha256 {hallado} y la transcripción declara '
                           f'{doc["sha256"]}: no es la misma resolución')
        doc['verificado'] = True
    else:
        doc['verificado'] = False
        salida['avisos'].append(f'el PDF {doc["nombre"]} no está junto a la transcripción: su huella no se comprobó')
    desde, hasta = salida['vigencia'].get('desde'), salida['vigencia'].get('hasta')
    if not desde or fecha < str(desde) or (hasta and fecha > str(hasta)):
        salida['huecos'].append(f'{salida["resolucion"]} no está vigente el {fecha} (vigencia {desde} a {hasta}): '
                                'sus precios y sus demandas no se usan')
        return salida
    tc = datos.get('tipo_cambio')
    if tc:
        # 107:RF-294: la inversión está en la moneda de los módulos y los precios en barra en soles.
        faltan = [k for k in ('moneda', 'valor', 'fecha', 'fuente') if tc.get(k) in (None, '')]
        if faltan or not float(tc.get('valor') or 0) > 0:
            raise PitError(f'{ruta.name}: el tipo de cambio necesita {", ".join(faltan) or "un valor mayor que 0"}')
        salida['tipo_cambio'] = {**tc, 'valor': float(tc['valor'])}
    for i, b in enumerate(datos.get('barras') or ()):
        faltan = [k for k in _BARRA if b.get(k) in (None, '')]
        if faltan:
            raise PitError(f'{ruta.name}: la barra {i + 1} no trae {", ".join(faltan)}')
        salida['barras'][str(b['barra'])] = {
            'moneda': str(b['moneda']), 'potencia_kw_mes': float(b['potencia_kw_mes']),
            'energia_kwh': float(b['energia_kwh']), 'tension_kv': b.get('tension_kv'),
            'cita': {'resolucion': salida['resolucion'], 'pagina': str(b['pagina']), 'cita': str(b['cita']),
                     'sha256': doc['sha256']}}
    for i, d in enumerate(datos.get('demandas_nuevas') or ()):
        faltan = [k for k in _DEMANDA if d.get(k) in (None, '')]
        if faltan:
            raise PitError(f'{ruta.name}: la demanda nueva {i + 1} no trae {", ".join(faltan)}')
        serie = d['potencia_mw']
        salida['demandas_nuevas'].append({
            'nombre': str(d['nombre']), 'sistema': str(d['sistema']),
            'potencia_mw': {int(a): float(v) for a, v in serie.items()} if isinstance(serie, Mapping) else
            [float(v) for v in serie],
            'cita': {'resolucion': salida['resolucion'], 'pagina': str(d['pagina']), 'cita': str(d['cita']),
                     'sha256': doc['sha256']}})
    return salida


def precios_de_referencia(precios: Mapping[str, Any], barra: str | None) -> tuple[dict[str, Any] | None, str]:
    """Los precios de la Barra de Referencia ``barra`` con la forma que espera ``alternativas.evaluar``
    (``moneda``, ``potencia_kw_mes``, ``energia_kwh``) y su cita; o None y el motivo."""
    if precios.get('huecos') and not precios.get('barras'):
        return None, '; '.join(precios['huecos'])
    if not barra:
        return None, 'el área no declara su Barra de Referencia de Generación: no se elige un precio'
    fila = (precios.get('barras') or {}).get(str(barra))
    if fila is None:
        return None, f'la barra {barra} no está en {precios.get("resolucion")}: sus precios no se suponen'
    return {'moneda': fila['moneda'], 'potencia_kw_mes': fila['potencia_kw_mes'], 'energia_kwh': fila['energia_kwh'],
            'fuente': fila['cita'], **({'tipo_cambio': precios['tipo_cambio']} if precios.get('tipo_cambio') else {})}, ''


def precios_del_estudio(raiz: Path | str, perfil: Mapping[str, Any], area: str, respaldo: Mapping[str, Any] | None,
                        fecha: str) -> dict[str, Any]:
    """Lo que el armado del expediente usa de la fijación: la resolución que nombra el perfil en
    ``pit.precios_barra`` (ruta relativa a ``raiz``) y la Barra de Referencia del área (``barra_referencia`` de su
    entrada en ``pit.areas`` o, con el área deducida del F-100, ``pit.barra_referencia``). Devuelve ``{'precios', 'demandas', 'pendientes', 'lectura'}``: los precios con su cita
    si la resolución está vigente y trae la barra; si no, los del perfil (``respaldo``) con el motivo de que no tienen
    resolución citada; sin ninguno, None y el motivo."""
    pit = perfil.get('pit') or {}
    nombre = pit.get('precios_barra')
    lectura = leer_precios_barra(Path(raiz) / str(nombre) if nombre else None, fecha)
    entrada = next((a for a in pit.get('areas') or () if str(a.get('codigo')) == str(area)), {})
    precios, motivo = precios_de_referencia(lectura, entrada.get('barra_referencia') or pit.get('barra_referencia'))
    pendientes = list(lectura['avisos'])
    if precios is None:
        if respaldo:
            precios = dict(respaldo)
            pendientes.append(f'precios en barra del perfil, sin resolución citada: {motivo}')
        else:
            pendientes.append(f'sin precios en barra para valorar las pérdidas: {motivo}')
    return {'precios': precios, 'demandas': demandas_reconocidas(lectura), 'pendientes': pendientes,
            'lectura': {k: lectura.get(k) for k in ('resolucion', 'documento', 'vigencia', 'huecos')}}


def demandas_reconocidas(precios: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Las demandas nuevas que reconoce la resolución (num. 8.1.2.c), con su cita; vacía si no está vigente."""
    return [dict(d, sustento='precios_en_barra') for d in precios.get('demandas_nuevas') or ()]
