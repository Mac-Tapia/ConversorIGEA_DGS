"""El PIT sobre el ``.pfd`` de un periodo cargado desde la web (107:RF-161 a RF-176; órdenes del usuario del 2026-12-09).

Por qué. El usuario: «sobre ese archivo .pfd se conecta el conversor en DIgSILENT; ahí debe construir las obras según el
Formato 100, como está en el procedimiento de la normativa», y después: el ``.pfd`` puede ser el de cualquier periodo,
el que declare el operador. El conversor ya importaba un ``.pfd`` y leía sus variaciones con sus etapas y fechas
(``tools/pfd_diagnostico.py``, 004:RF-81 a RF-107), dejaba cada año en «PIT/Año NN» (107 T64) y leía las obras del PIT
aprobado (F-305, 114:RF-85); pero nadie creaba en DIgSILENT las obras del plan con su fecha ni escribía la demanda del
F-121 en los casos de cada año, y nada salía como un ``.pfd`` nuevo.

Este módulo, sin DIgSILENT, arma el plan que ejecuta ``tools/pit_pf.py`` y lee lo que devuelve:

- :func:`obras_del_pfd`: las obras que el ``.pfd`` ya trae (cada etapa de cada variación con su fecha de activación);
- :func:`plan_de_obras`: esas, las aprobadas que el ``.pfd`` no trae y las nuevas del estudio por años, cada una con su
  variación, su etapa y su fecha (:func:`instante_de_activacion`);
- :func:`cargas_por_anio`: la demanda del F-121 de cada año en las cargas del modelo, con su traza;
- :func:`plan_del_guion`: el plan de ``pit_pf.py`` (construir, dejar los casos por año y exportar el ``.pfd``);
- :func:`tabla_de_obras`: obra → año → variación → etapa → fecha, frente a la relectura de DIgSILENT.

Fecha de activación. El F-305 da el «Año de Puesta en Servicio» de cada elemento y la Norma Tarifas programa por año
(num. 5.9.4): ni el formato ni la norma fijan un día. La etapa se activa el 1 de enero a las 00:00 (UTC, el reloj de
``tAcTime`` que lee ``pfd_diagnostico._fecha``) de su año, así que el caso de un año la ve desde su primer instante y el
del año anterior no. Es una convención del conversor, no de la norma, y la tabla la dice en cada fila.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError
from ...dominio.util import nombre_seguro, publicar_duradero

from ..carpeta_pf import carpeta_de_la_empresa  # noqa: F401 - 118:RF-25: la regla vive con la de las fuentes

__all__ = ['CONVENCION_FECHA', 'carpeta_de_la_empresa', 'carpeta_pit_digsilent', 'cargas_por_anio', 'escribir_tabla', 'instante_de_activacion',
           'obras_del_pfd', 'plan_de_obras', 'plan_del_guion', 'tabla_de_obras']

#: 107:RF-166: lo que dice cada fila de la tabla sobre su fecha (ni el F-305 ni la norma fijan el día).
CONVENCION_FECHA = ('1 de enero de su año de puesta en servicio, 00:00 UTC: el F-305 da solo el año y la Norma Tarifas '
                    'programa por año (num. 5.9.4); convención del conversor')
#: Largo máximo de un nombre en DIgSILENT que usa el conversor (``carpeta_pf.LARGO_MAXIMO``).
LARGO_NOMBRE = 40
#: Orden de preferencia del caso de origen de cada año en el modelo oficial («2026_D» antes que «2026_P»).
ESCENARIOS_ORIGEN = ('D', 'P')


def instante_de_activacion(anio: int) -> int:
    """107:RF-166: el ``tAcTime`` de la etapa de una obra que entra en ``anio``: 1 de enero, 00:00 UTC, en segundos."""
    return int(datetime(int(anio), 1, 1, tzinfo=timezone.utc).timestamp())


def _fecha(instante: Any) -> tuple[str | None, int | None]:
    if instante in (None, ''):
        return None, None
    dt = datetime.fromtimestamp(float(instante), tz=timezone.utc)
    return dt.strftime('%Y-%m-%d %H:%M:%S'), dt.year


def _nombre(texto: str) -> str:
    """Un nombre apto para DIgSILENT, sin tildes y en su largo."""
    plano = unicodedata.normalize('NFKD', str(texto)).encode('ascii', 'ignore').decode()
    return nombre_seguro(re.sub(r'\s+', '_', plano.strip()), maximo=LARGO_NOMBRE, defecto='obra')


def carpeta_pit_digsilent(perfil: Mapping[str, Any]) -> str:
    """107:RF-164: la carpeta de DIgSILENT de los modelos del PIT, la del perfil. Sin ella no se supone ninguna: el error
    dice cómo declararla.

    118:RF-25: una sola clave para el PIT, ``pit.digsilent.carpeta`` (la de ``pit/motores.py``), con
    ``pit.carpeta_digsilent`` leída como alias (``carpetas_estudio.carpeta_proyectos_pit``): antes eran dos claves y un
    perfil con una sola dejaba al otro flujo sin carpeta."""
    from ...dominio.carpetas_estudio import carpeta_proyectos_pit

    valor = carpeta_proyectos_pit(perfil)
    if not valor:
        raise PitError('pit.digsilent.carpeta (o su alias pit.carpeta_digsilent): el perfil de la empresa no declara la '
                       'carpeta de DIgSILENT de los modelos del PIT; póngala en config/perfil_empresa.json, en «pit»: '
                       '{"digsilent": {"carpeta": "…"}}')
    return valor


# ------------------------------------------------------------------ lo que trae el .pfd (RF-165)
def obras_del_pfd(diagnostico: Mapping[str, Any]) -> dict[str, Any]:
    """107:RF-165: del informe de ``tools/pfd_diagnostico.py``, el proyecto importado, sus casos y una fila por etapa de
    cada variación: ``{obra, variacion, etapa, anio, fecha, instante, altas, bajas, cambiados, excluida, origen}``.

    Una etapa sin fecha queda con año ``None`` (no se adivina) y se avisa."""
    proyectos = list(diagnostico.get('proyectos') or ())
    if not proyectos:
        raise PitError(f'el diagnóstico de {diagnostico.get("fichero") or "el .pfd"} no trae ningún proyecto importado'
                       + (f': {"; ".join(diagnostico.get("errores") or ())}' if diagnostico.get('errores') else ''))
    prj = proyectos[0]
    filas, avisos = [], []
    for v in prj.get('variaciones') or ():
        for e in v.get('etapas') or ():
            if e.get('anio') is None:
                avisos.append(f'la etapa {e.get("etapa")!r} de {v.get("variacion")!r} no tiene fecha de activación')
            filas.append({'obra': f'{v.get("variacion")}/{e.get("etapa")}', 'variacion': v.get('variacion'),
                          'etapa': e.get('etapa'), 'anio': e.get('anio'), 'fecha': e.get('fecha'),
                          'instante': e.get('instante'), 'altas': e.get('altas', 0), 'bajas': e.get('bajas', 0),
                          'cambiados': e.get('cambiados', 0), 'excluida': bool(e.get('excluida')), 'origen': 'pfd'})
    if len(proyectos) > 1:
        avisos.append(f'el .pfd trae {len(proyectos)} proyectos; se trabaja sobre el primero ({prj.get("proyecto")})')
    return {'proyecto': prj.get('proyecto'), 'casos': [c.get('caso') for c in prj.get('casos') or () if c.get('caso')],
            'obras': filas, 'avisos': avisos, 'sha256': diagnostico.get('sha256'), 'fichero': diagnostico.get('fichero')}


# ------------------------------------------------------------------ las obras del plan (RF-166, RF-167)
def _ya_en_el_pfd(existentes: Sequence[Mapping[str, Any]], variacion: str, anio: int) -> Mapping[str, Any] | None:
    return next((e for e in existentes if str(e.get('variacion')) == variacion and e.get('anio') == int(anio)), None)


def plan_de_obras(existentes: Sequence[Mapping[str, Any]], *, aprobadas: Iterable[Mapping[str, Any]] = (),
                  nuevas: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """107:RF-166, RF-167: las obras del modelo resultante, cada una con su variación, su etapa y su fecha.

    ``existentes``: las de :func:`obras_del_pfd` (quedan como están: no se tocan ni se repiten); ``aprobadas``: las
    vinculantes del F-305 (``obras_aprobadas.vinculantes_del_plan``: una por año e instalación, con su costo);
    ``nuevas``: las del estudio por años (``por_anio.EstudioPorAnios.obras``, con ``cambios``). SI una aprobada o una
    nueva tiene en el ``.pfd`` una variación con su nombre y una etapa de su año, ENTONCES queda ``existente``."""
    obras: list[dict[str, Any]] = [{**e, 'accion': 'existente', 'en': 'todos'} for e in existentes]
    avisos: list[str] = []
    vistas: set[str] = set()
    fuentes = [('aprobada', a) for a in aprobadas] + [('nueva', n) for n in nuevas]
    for origen, o in fuentes:
        anio = o.get('anio') if origen == 'aprobada' else o.get('anio_entrada', o.get('anio'))
        if anio in (None, ''):
            avisos.append(f'{o.get("nombre")}: sin año de entrada; no se crea')
            continue
        anio = int(anio)
        if origen == 'aprobada':
            variacion = _nombre(f'PIT_{anio}_{o.get("instalacion") or o.get("nombre")}')
            costo = sum(float(x.get('total') or 0) for x in o.get('obras') or ()) or None
            descripcion = '; '.join(f'{x.get("elemento")} {x.get("modulo")}' for x in o.get('obras') or ())
        else:
            variacion = _nombre(o.get('variacion') or o.get('nombre'))
            costo = o.get('costo')
            descripcion = str(o.get('motivo') or o.get('descripcion') or '')
        if variacion in vistas:
            avisos.append(f'{variacion}: dos obras con la misma variación; queda la primera')
            continue
        vistas.add(variacion)
        instante = instante_de_activacion(anio)
        fecha, _ = _fecha(instante)
        fila = {'obra': str(o.get('nombre') or variacion), 'origen': origen, 'anio': anio, 'variacion': variacion,
                'etapa': _nombre(f'{anio}_{variacion}'), 'instante': instante, 'fecha': fecha, 'costo': costo,
                'descripcion': descripcion, 'cambios': [dict(c) for c in o.get('cambios') or ()],
                # RF-169: lo aprobado es red de todos los casos desde su año; lo nuevo, solo del «Con proyecto».
                'en': 'todos' if origen == 'aprobada' else 'con',
                'retirada': o.get('retirada')}
        previa = _ya_en_el_pfd(existentes, variacion, anio)
        if previa is not None:
            fila.update(accion='existente', etapa=previa.get('etapa'), instante=previa.get('instante'),
                        fecha=previa.get('fecha'))
        else:
            fila['accion'] = 'crear'
        obras.append(fila)
    obras.sort(key=lambda f: (f.get('anio') is None, f.get('anio') or 0, str(f.get('variacion')), str(f.get('etapa'))))
    return {'obras': obras, 'avisos': avisos, 'convencion_fecha': CONVENCION_FECHA}


# ------------------------------------------------------------------ la demanda del F-121 por año (RF-169)
class _BarrasDelModelo:
    """Las cargas concentradas del modelo como «barras de carga» de ``demanda_f100.cargas_del_f100``: cada ``ElmLod``
    es una barra de carga de su subestación, con la tensión de su barra. El id es el nombre de la carga, que es lo que
    ``pit_pf.py`` busca para escribirle su P y su Q (las barras de una subestación se llaman «1», «2»…)."""

    def __init__(self, inventario: Mapping[str, Any]):
        self._barras = [{'id': str(c['nombre']), 'kv': c.get('kv'), 'set': c.get('subestacion'), 'rol': 'carga'}
                        for c in inventario.get('cargas') or () if c.get('nombre') and c.get('subestacion')]

    def de_tipo(self, tipo: str) -> list[dict[str, Any]]:
        return list(self._barras) if tipo == 'barra' else []


def cargas_por_anio(formato: Mapping[str, Any], inventario: Mapping[str, Any], *,
                    factor_potencia: float | None = None) -> dict[str, Any]:
    """107:RF-169: la demanda del F-121 de cada año en las cargas del modelo (``pit_modelo_area_pf.py --leer``), con la
    traza a su celda: ``{'por_anio': {anio: [{carga, p_mw, q_mvar}]}, 'fuera', 'sin_fila', 'avisos', 'traza'}``."""
    from .demanda_f100 import cargas_del_f100

    cargas = cargas_del_f100(formato, _BarrasDelModelo(inventario), factor_potencia=factor_potencia)  # type: ignore[arg-type]
    return {'formato': cargas.codigo, 'libro': cargas.libro, 'sha256': cargas.sha256,
            'por_anio': {int(a): [{'carga': b, 'p_mw': p, 'q_mvar': q} for b, (p, q) in sorted(por.items())]
                         for a, por in cargas.por_anio.items()},
            'fuera': cargas.fuera, 'sin_fila': cargas.sin_fila, 'avisos': cargas.avisos,
            'traza': {b: {str(a): t for a, t in por.items()} for b, por in cargas.traza.items()}}


# ------------------------------------------------------------------ el plan del guion (RF-166 a RF-171)
def _origen_del_anio(casos: Sequence[str], anio: int) -> tuple[str | None, str | None]:
    """El caso del modelo que se copia para ``anio``: el suyo («AAAA_D», si no «AAAA_P»); sin él, el del último año
    anterior que tenga; sin ninguno, el inicial. La topología del año la dan las etapas por su fecha (la hora del caso)
    y la demanda, el F-121: del origen solo se toma la red. Devuelve (caso, aviso)."""
    from ...aplicacion.pit.modelo_area import casos_por_anio

    por = casos_por_anio(casos)

    def del_anio(a: int) -> str | None:
        esc = por['anios'].get(a) or {}
        return next((esc[e] for e in ESCENARIOS_ORIGEN if e in esc), None) or next(iter(esc.values()), None)

    propio = del_anio(anio)
    if propio:
        return propio, None
    anteriores = [a for a in por['anios'] if a < anio]
    if anteriores:
        caso = del_anio(max(anteriores))
        return caso, f'año {anio}: el modelo no tiene su caso; se copia la red de {caso!r} con las etapas a su fecha'
    if por['inicial']:
        return por['inicial'], f'año {anio}: el modelo no tiene su caso ni uno anterior; se copia {por["inicial"]!r}'
    return None, f'año {anio}: el modelo no tiene ningún caso del que copiar su red; no se deja en DIgSILENT'


def plan_del_guion(plan_obras: Mapping[str, Any], *, proyecto: str, carpeta: str, casos: Sequence[str],
                   anios: Sequence[int], demanda: Mapping[str, Any] | None = None, exportar: str | None = None,
                   estudios: Sequence[str] = ('ComLdf',)) -> dict[str, Any]:
    """107:RF-166 a RF-171: el plan de ``tools/pit_pf.py`` sobre la copia de trabajo del ``.pfd``.

    ``obras_pfd`` (las que se crean, con sus cambios), ``por_anios`` (la forma de ``casos_por_anios``: cada año con su
    origen, su carpeta «PIT/Año NN», la hora de su caso y su demanda; las obras existentes y aprobadas en los tres
    casos, las nuevas solo en «Con proyecto») y ``exportar_pfd`` (la ruta del ``.pfd`` resultante)."""
    from ...aplicacion.pide_corto_plazo import NOMBRE_DEL_CASO  # noqa: F401  (los nombres de los tres casos)
    from .por_anio import CASOS, RAIZ_CASOS, carpeta_del_anio

    obras = list(plan_obras.get('obras') or ())
    avisos = list(plan_obras.get('avisos') or ())
    por_anio_demanda = {int(a): v for a, v in ((demanda or {}).get('por_anio') or {}).items()}
    if not demanda:
        avisos.append('sin el F-100 del área, cada año queda con la demanda de su caso de origen')
    filas = []
    for k, anio in enumerate(sorted(int(a) for a in anios)):
        origen, aviso = _origen_del_anio(casos, anio)
        if aviso:
            avisos.append(aviso)
        if origen is None:
            continue
        fila = {'anio': anio, 'relativo': k + 1, 'carpeta': carpeta_del_anio(k + 1), 'origen': origen,
                'instante': instante_de_activacion(anio)}
        if demanda:
            if anio in por_anio_demanda:
                fila['cargas'] = por_anio_demanda[anio]
            else:
                avisos.append(f'año {anio}: el F-121 no trae ese año; queda la demanda de {origen!r}')
        filas.append(fila)
    vinculantes = sorted({str(o['variacion']) for o in obras if o.get('en') == 'todos'})
    nuevas = [{'obra': o['obra'], 'variacion': o['variacion'], 'anio': int(o['anio']), 'retirada': o.get('retirada')}
              for o in obras if o.get('en') == 'con']
    plan = {'project': proyecto, 'folder': carpeta, 'estudios': list(estudios),
            'obras_pfd': [{k: o.get(k) for k in ('obra', 'origen', 'anio', 'variacion', 'etapa', 'instante', 'costo',
                                                  'descripcion', 'cambios')}
                          for o in obras if o.get('accion') == 'crear'],
            'por_anios': {'raiz': RAIZ_CASOS, 'casos': dict(CASOS), 'anios': filas, 'obras': nuevas,
                          'cargas_nuevas': [], 'vinculantes': vinculantes, 'avisos': avisos}}
    if exportar:
        plan['exportar_pfd'] = str(exportar)
    return plan


# ------------------------------------------------------------------ la tabla y su relectura (RF-170)
def tabla_de_obras(plan_obras: Mapping[str, Any], informe: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """107:RF-170: obra → año → variación → etapa → fecha → origen → estado, y si coincide con lo que DIgSILENT tiene
    al releer el proyecto (``informe['relectura']``: variación → [{etapa, instante}]).

    Una obra que el plan crea y la relectura no tiene, o que tiene con otra fecha, es una diferencia nombrada."""
    informe = informe or {}
    relectura = {str(v): list(e) for v, e in (informe.get('relectura') or {}).items()}
    estado_de = {str(o.get('variacion')): o for o in informe.get('obras') or ()}
    filas, diferencias = [], []
    for o in plan_obras.get('obras') or ():
        v = str(o.get('variacion'))
        etapas = {str(e.get('etapa')): e.get('instante') for e in relectura.get(v, ())}
        en_pf = etapas.get(str(o.get('etapa')))
        hecho = estado_de.get(v) or {}
        estado = o.get('accion') if o.get('accion') == 'existente' else (hecho.get('estado') or 'sin_relectura')
        fila = {'obra': o.get('obra'), 'origen': o.get('origen'), 'anio': o.get('anio'), 'variacion': v,
                'etapa': o.get('etapa'), 'fecha': o.get('fecha'), 'instante': o.get('instante'), 'costo': o.get('costo'),
                'casos': 'todos' if o.get('en') == 'todos' else 'Con proyecto', 'estado': estado,
                'sin_construir': list(hecho.get('sin_construir') or ()),
                'convencion_fecha': CONVENCION_FECHA if o.get('origen') != 'pfd' else 'la del .pfd'}
        if relectura:
            if en_pf is None:
                diferencias.append(f'{v}/{o.get("etapa")}: no está en el proyecto de DIgSILENT')
            elif o.get('instante') not in (None, '') and int(en_pf) != int(o['instante']):
                diferencias.append(f'{v}/{o.get("etapa")}: en DIgSILENT se activa en {_fecha(en_pf)[0]}, '
                                   f'no en {o.get("fecha")}')
            fila['en_digsilent'] = en_pf is not None
        filas.append(fila)
    return {'filas': filas, 'releida': bool(relectura), 'coincide': bool(relectura) and not diferencias,
            'diferencias': diferencias, 'convencion_fecha': CONVENCION_FECHA}


_COLUMNAS = ('obra', 'origen', 'anio', 'variacion', 'etapa', 'fecha', 'casos', 'estado', 'costo', 'en_digsilent')


def escribir_tabla(carpeta: Path | str, tabla: Mapping[str, Any]) -> dict[str, str]:
    """107:RF-170: la tabla en ``obras_pfd.json`` y ``obras_pfd.xlsx`` (con una hoja de diferencias) en ``carpeta``."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_json = carpeta / 'obras_pfd.json'
    publicar_duradero(ruta_json, json.dumps(tabla, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n')
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Obras del modelo'
    hoja.append(list(_COLUMNAS))
    for c in hoja[1]:
        c.font = Font(bold=True)
    for f in tabla.get('filas') or ():
        hoja.append([f.get(c) for c in _COLUMNAS])
    notas = libro.create_sheet('Relectura')
    notas.append(['coincide', bool(tabla.get('coincide'))])
    notas.append(['fecha de activación', tabla.get('convencion_fecha')])
    for d in tabla.get('diferencias') or ():
        notas.append(['diferencia', d])
    ruta_xlsx = carpeta / 'obras_pfd.xlsx'
    import io
    bufer = io.BytesIO()
    libro.save(bufer)
    publicar_duradero(ruta_xlsx, bufer.getvalue())
    return {'json': str(ruta_json), 'xlsx': str(ruta_xlsx)}
