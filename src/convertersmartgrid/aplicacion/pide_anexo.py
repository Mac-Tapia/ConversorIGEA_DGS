"""Los Formatos N° 01 a 15 con la forma del Anexo, de la empresa y de cada sistema eléctrico, con su cabecera, los
cinco rubros y sus totales (072:RF-153).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 10 c), 17 c) y
18: los formatos van «por empresa y cada sistema eléctrico», con la cabecera Empresa (nombre) y Sistema Eléctrico
(código, nombre y sector), los años del horizonte (04, 08, 12, 16 y 20 en el Formato N° 07; 04 a 07 en los del PIDE,
rotulados Año 01 a 04 en los N° 10 y 11), los cinco rubros aunque estén vacíos y la fila Total. El libro de trabajo
(``pide.escribir_formatos``) sigue siendo una tabla plana por formato; este es el que se entrega.

Lo que falta queda en blanco con su motivo en la columna «Observación», nunca 0. Puro salvo el escritor del libro.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .pide import FORMATOS, RUBROS
from .pide_alternativas import COMPONENTES, ITEMS_DIRECTOS, ITEMS_INDIRECTOS

NOMBRE_RUBRO = {'ampliacion_reforzamiento': 'Ampliación y Reforzamiento', 'mejoramiento': 'Mejoramiento',
                'remodelacion': 'Remodelación',
                'innovacion_eficiencia': 'Innovación Tecnológica y/o Eficiencia Energética',
                'seguridad': 'Seguridad Eléctrica y Seguridad de Suministro'}
NOTA_IGV = 'Nota: Los costos no incluyen IGV.'
ANIOS_F07 = (4, 8, 12, 16, 20)
ANIOS_PIDE = (4, 5, 6, 7)
_METRADO = ('Cantidad de Usuarios', 'Demanda kW', 'Energía kW.h', 'km Redes MT', 'kVA SEDs', 'km Redes BT')
_INDICADORES = ('US$/kW', 'US$/kW.h', 'US$/Usuario', 'US$/km')
_COSTOS = ('Costo de Inversión US$', 'Anualidad de Inversión US$', 'Costo de OyM US$', 'Costo Anual US$')
#: Las columnas de cada formato del Anexo, en su orden; tras ellas, «Observación» con lo que falta.
COLUMNAS_ANEXO = {
    'F07': ('Centro de Transformación', 'Código de Alimentador', 'Código de Alternativa', 'Nombre de Alternativa',
            'Costo Total US$', *_INDICADORES),
    'F08': ('Código de Alternativa', 'Nombre de Alternativa', *_METRADO),
    'F09': ('Código de Alternativa', 'Nombre de Alternativa', 'Cantidad de Usuarios', 'Demanda kW', 'km Redes MT',
            'kVA SEDs', 'km Redes BT', 'Costo Total US$', *_INDICADORES, 'VAN US$', 'Costo Anual US$', 'TIR'),
    'F10': ('Rubro', *_METRADO, *_COSTOS),
    'F11': ('Rubro', *_METRADO, *_COSTOS),
    'F12': ('Código de Proyecto', 'Nombre de Proyecto', *_METRADO, *_COSTOS),
    'F13': ('Código de Proyecto', 'Nombre de Proyecto', *COMPONENTES, 'Costo de Inversión US$', *_INDICADORES),
    'F15': ('Ítem', *COMPONENTES, 'Costo de Inversión US$'),
}
CAMPOS_F14 = ('Ubicación', 'Objetivo', 'Alcance', 'Especificaciones Técnicas', 'Cantidad de Usuarios', 'Demanda (kW)',
              'Energía (kW.h)', 'km Redes MT', 'kVA SEDs', 'km Redes BT SP', 'km Redes BT AP', 'Equipos de AP',
              'Equipos de Control AP')
SIN_SISTEMA = 'sin sistema eléctrico'


def cabecera(empresa: str | None, sistema: str | None, ambito: Mapping[str, Any] | None) -> list[list[Any]]:
    """Las filas Empresa y Sistema Eléctrico (código, nombre y sector) de todo formato del Anexo."""
    a = ambito or {}
    return [['Empresa', 'Nombre:', empresa or ''],
            ['Sistema Eléctrico', 'Código:', a.get('codigo') or sistema or '', 'Nombre:', a.get('nombre') or sistema or '',
             'Sector:', a.get('sector') or '']]


def _obs(o: Mapping[str, Any], *claves: str) -> str:
    motivos = []
    for k in claves:
        m = (o.get('metrado_motivos') or {}).get(k)
        if m:
            motivos.append(m)
    if not o.get('ci'):
        motivos.append('sin costo de inversión (libro CAPEX o costo oficial)')
    return '; '.join(dict.fromkeys(motivos))


def _nombre(o: Mapping[str, Any]) -> str:
    return o.get('denominacion') or f"{o['alternativa']} en {o.get('elemento') or o.get('alimentador') or ''}"


def _metrado(o: Mapping[str, Any]) -> list[Any]:
    return [o.get('usuarios'), o.get('kw_nuevos') or None, o.get('energia_kwh'), o.get('km'), o.get('kva_sed'),
            o.get('km_bt')]


def _costos(o: Mapping[str, Any]) -> list[Any]:
    r = o.get('regulada') or {}
    return [o.get('ci'), r.get('anualidad') if o.get('ci') else None, r.get('coym') if o.get('ci') else None,
            r.get('costo_anual') if o.get('ci') and r.get('completo') else None]


def _ind(o: Mapping[str, Any]) -> list[Any]:
    i = o.get('indicadores') or {}
    return [i.get('costo_kw'), i.get('costo_kwh'), i.get('costo_usuario'), i.get('costo_km')]


def _suma(valores: Sequence[Any]) -> Any:
    """La suma de una columna, vacía si a una fila le falta el dato: una suma parcial pasaría por el total."""
    return None if not valores or any(v is None for v in valores) else sum(valores)


def _van(o: Mapping[str, Any]) -> Any:
    r = o.get('regulada') or {}
    return r.get('van_beneficio') if r.get('van_beneficio') is not None else r.get('van_tasa_regulada')


def _tir(o: Mapping[str, Any]) -> Any:
    r = o.get('regulada') or {}
    return r.get('tir_beneficio') if r.get('van_beneficio') is not None else r.get('tir')


def filas_del_sistema(codigo: str, obras: Sequence[Mapping[str, Any]], *, centro_de: Mapping[str, str] | None = None
                      ) -> list[list[Any]]:
    """072:RF-153: el cuerpo de un formato (F07 a F13, F15) de un sistema: por año, los cinco rubros con sus
    alternativas o proyectos (o «sin alternativas»), y los totales que el Anexo pide."""
    cols = COLUMNAS_ANEXO[codigo]
    filas: list[list[Any]] = [[*cols, 'Observación']]
    cartera = [o for o in obras if not (o.get('descartada') or o.get('sobredimensionada'))]
    lista = obras if codigo in ('F07', 'F08', 'F09') else cartera
    anios = ANIOS_F07 if codigo == 'F07' else ANIOS_PIDE
    if codigo == 'F15':
        for o in cartera:
            filas.append([f"Proyecto {o.get('codigo_proyecto') or o['codigo']}: {_nombre(o)}"])
            items = o.get('items_por_componente') or {}
            comps = (o.get('desglose') or {}).get('componentes') or {}
            etiquetas = [f'{l} {n}' for l, n, _k in ITEMS_DIRECTOS] + ['E Costo directo'] + [
                f'{l} {n}' for l, n, _k in ITEMS_INDIRECTOS] + ['I Costo indirecto', 'Total']
            motivo = next((v['motivo'] for v in items.values() if v.get('motivo')), None) or (
                (o.get('desglose') or {}).get('motivo'))
            for etiqueta in etiquetas:
                fila = [etiqueta]
                for c in COMPONENTES:
                    it = (items.get(c) or {}).get('items')
                    fila.append(it.get(etiqueta) if it else (0.0 if comps.get(c) == 0.0 else None))
                fila.append(_suma([v for v in fila[1:] if v is not None]) if all(
                    v is not None for v in fila[1:]) else None)
                filas.append([*fila, motivo or ''])
        filas.append([NOTA_IGV])
        return filas
    for indice, anio in enumerate(anios, start=1):
        rotulo = f'Año {indice:02d} ({anio:02d})' if codigo in ('F10', 'F11') else f'Año: {anio:02d}'
        filas.append([f'Año del Horizonte de Planificación — {rotulo}'])
        del_anio = [o for o in lista if int(o['anio']) == anio]
        totales: list[list[Any]] = []
        for rubro in RUBROS:
            suyas = [o for o in del_anio if o.get('rubro') == rubro]
            if codigo in ('F10', 'F11'):
                fila = [NOMBRE_RUBRO[rubro], *[_suma([_metrado(o)[i] for o in suyas]) if suyas else 0
                                                 for i in range(6)],
                        *[_suma([_costos(o)[i] for o in suyas]) if suyas else 0 for i in range(4)]]
                totales.append(fila[1:])
                filas.append([*fila, '' if suyas else 'sin proyectos en este rubro y año'])
                continue
            filas.append([NOMBRE_RUBRO[rubro]])
            if not suyas:
                filas.append(['', 'sin alternativas en este rubro y año'])
                continue
            for o in suyas:
                if codigo == 'F07':
                    fila = [(centro_de or {}).get(o.get('alimentador')), o.get('alimentador'), o['codigo'], _nombre(o),
                            o.get('ci'), *_ind(o)]
                elif codigo == 'F08':
                    fila = [o['codigo'], _nombre(o), *_metrado(o)]
                elif codigo == 'F09':
                    m = _metrado(o)
                    fila = [o['codigo'], _nombre(o), m[0], m[1], m[3], m[4], m[5], o.get('ci'), *_ind(o), _van(o),
                            _costos(o)[3], _tir(o)]
                elif codigo == 'F12':
                    fila = [o.get('codigo_proyecto') or o['codigo'], _nombre(o), *_metrado(o), *_costos(o)]
                else:   # F13
                    comps = (o.get('desglose') or {}).get('componentes') or {}
                    fila = [o.get('codigo_proyecto') or o['codigo'], _nombre(o), *[comps.get(c) for c in COMPONENTES],
                            o.get('ci'), *_ind(o)]
                filas.append([*fila, _obs(o, 'usuarios', 'km', 'kva_sed', 'km_bt')])
            if codigo in ('F12', 'F13'):
                # Los indicadores unitarios del F13 no se suman: el total de un US$/kW no es un US$/kW.
                fin = len(cols) - (len(_INDICADORES) if codigo == 'F13' else 0)
                filas.append(['Total', '', *[_suma([f[i] for f in filas[-len(suyas):]]) for i in range(2, fin)]])
        if codigo in ('F10', 'F11'):
            filas.append(['Total', *[_suma([t[i] for t in totales]) for i in range(len(cols) - 1)]])
    filas.append([NOTA_IGV])
    return filas


def ficha_tecnica(o: Mapping[str, Any]) -> list[list[Any]]:
    """072:RF-153: el Formato N° 14 de un proyecto, campo por campo, con lo que falta dicho."""
    amb = o.get('ambito') or {}
    ubic = amb.get('ubicacion')
    car = (o.get('densidad') or {}).get('caracteristicas') or {}
    espec = '; '.join(f'{k}: {v}' for k, v in {**car, **({'tensión kV': o['kv']} if o.get('kv') else {})}.items())
    valores = {
        'Ubicación': (', '.join(str(ubic.get(k)) for k in ('departamento', 'provincia', 'distrito') if ubic.get(k))
                      if isinstance(ubic, Mapping) else None),
        'Objetivo': f"Resolver {o.get('causa')} en {o.get('alimentador')}" if o.get('causa') else None,
        'Alcance': f"{o['alternativa']} en {o.get('elemento')}" if o.get('elemento') else None,
        'Especificaciones Técnicas': espec or None,
        'Cantidad de Usuarios': o.get('usuarios'), 'Demanda (kW)': o.get('kw_nuevos') or None,
        'Energía (kW.h)': o.get('energia_kwh'), 'km Redes MT': o.get('km'), 'kVA SEDs': o.get('kva_sed'),
        'km Redes BT SP': o.get('km_bt'), 'km Redes BT AP': None, 'Equipos de AP': None, 'Equipos de Control AP': None,
    }
    motivo = {'Ubicación': 'el perfil no da el departamento, la provincia y el distrito del sistema',
              'Especificaciones Técnicas': 'sin características por densidad ni tensión de la obra',
              'km Redes BT AP': 'el PIDE de flujo no formula alumbrado público',
              'Equipos de AP': 'el PIDE de flujo no formula alumbrado público',
              'Equipos de Control AP': 'el PIDE de flujo no formula alumbrado público',
              **{'Cantidad de Usuarios': (o.get('metrado_motivos') or {}).get('usuarios'),
                 'km Redes MT': (o.get('metrado_motivos') or {}).get('km'),
                 'kVA SEDs': (o.get('metrado_motivos') or {}).get('kva_sed'),
                 'km Redes BT SP': (o.get('metrado_motivos') or {}).get('km_bt')}}
    filas = [['Año del Horizonte de Planificación', f"{int(o['anio']):02d}"],
             ['Rubro', NOMBRE_RUBRO.get(o.get('rubro'), o.get('rubro'))],
             ['Proyecto', 'Código:', o.get('codigo_proyecto') or o['codigo'], 'Nombre:', _nombre(o)]]
    for campo in CAMPOS_F14:
        v = valores[campo]
        filas.append([campo, v, '' if v is not None else (motivo.get(campo) or 'la obra no trae este dato')])
    return filas


def por_sistema(obras: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    """Las obras de cada sistema eléctrico; las que no se ubican van aparte con su rótulo."""
    grupos: dict[str, list[Mapping[str, Any]]] = {}
    for o in obras:
        grupos.setdefault(o.get('sistema') or SIN_SISTEMA, []).append(o)
    return dict(sorted(grupos.items()))


def numerar_proyectos(obras: Sequence[dict[str, Any]]) -> None:
    """Formatos N° 12 a 15: el proyecto se codifica PR01, PR02… en cada sistema por su prioridad (la alternativa
    conserva su AL01 en los N° 07 a 09)."""
    for _s, lista in por_sistema(obras).items():
        n = 0
        for o in sorted(lista, key=lambda x: x.get('prioridad') or 0):
            if not (o.get('descartada') or o.get('sobredimensionada')):
                n += 1
                o['codigo_proyecto'] = f'PR{n:02d}'


def formato_01_del_estudio(filas_f01: Sequence[Sequence[Any]], *, empresa: str | None,
                           sistemas: Mapping[str, Mapping[str, Any]] | None, anio_base: int
                           ) -> dict[str, list[list[Any]]]:
    """072:RF-171: el Formato N° 01 de cada sistema con la forma del Anexo (art. 7.8: MW.h, tasa, MW, tasa y fc del
    ingreso a MT y a BT, diez años históricos y veinte proyectados), desde las filas planas «F01 Proyección»
    (Sistema, Año, Energía MT MW.h, Demanda MT MW, Tasa %).

    Antes la hoja F01 del libro que se entrega copiaba la tabla plana del libro de trabajo, sin las columnas del Anexo;
    ``pide_mercado.formato_01`` ya las sabía escribir y nadie la llamaba. El libro de la empresa solo trae el ingreso a
    MT: el de BT queda vacío con su motivo en los huecos del formato, nunca 0."""
    from .pide_mercado import formato_01

    por_sistema_f01: dict[str, dict[str, dict[int, dict[str, Any]]]] = {}
    for fila in filas_f01 or ():
        if len(fila) < 4 or fila[1] is None:
            continue
        s, anio = str(fila[0]), int(fila[1])
        lado = 'historico' if anio <= anio_base else 'proyeccion'
        por_sistema_f01.setdefault(s, {'historico': {}, 'proyeccion': {}})[lado][anio] = {'mwh': fila[2], 'mw': fila[3]}
    salida: dict[str, list[list[Any]]] = {}
    for s, series in sorted(por_sistema_f01.items()):
        # La fila plana rotula el sistema por su nombre o por su código: se busca el ámbito por los dos.
        ambito = next((dict(v or {}, codigo=k) for k, v in (sistemas or {}).items()
                       if s in (k, (v or {}).get('nombre'))), {'codigo': s, 'nombre': s})
        f = formato_01(empresa, ambito, historico={'MT': series['historico']},
                       proyeccion={'MT': series['proyeccion']}, anio_base=anio_base)
        # Por el código del sistema, que es como el libro nombra sus hojas (``sistema_de``).
        salida[ambito['codigo']] = ([['Formato N° 01 Proyección de la demanda']] + f['cabecera'] + [f['columnas']] + f['filas']
                     + [[f['nota']]] + [['Hueco', h['nivel'], h['campo'], h['filas'], h['motivo']] for h in f['huecos']])
    return salida


def escribir_formatos_del_anexo(ruta: Path, *, empresa: str | None, obras: Sequence[dict[str, Any]],
                                filas_estudio: Mapping[str, Sequence[Sequence[Any]]] | None = None,
                                sistema_de: Mapping[str, str] | None = None,
                                centro_de: Mapping[str, str] | None = None,
                                hojas_anexo: Mapping[str, Mapping[str, Sequence[Sequence[Any]]]] | None = None) -> Path:
    """072:RF-153: el libro de los quince formatos con la forma del Anexo, una hoja por formato y sistema eléctrico.

    Los Formatos N° 01 a 06 llevan las filas del libro de trabajo que son del sistema (por su columna «Sistema» o por el
    alimentador); los N° 07 a 15, las alternativas y proyectos con los cinco rubros y sus totales. ``hojas_anexo``
    (código → sistema → filas, 072:RF-171) da la hoja ya con la forma del Anexo, que reemplaza a la plana."""
    from openpyxl import Workbook

    from ..dominio.runtime_paths import staging_publicacion

    numerar_proyectos(obras)
    libro = Workbook()
    libro.remove(libro.active)
    grupos = por_sistema(obras)
    sistemas = sorted({*grupos, *((sistema_de or {}).values())}) or [SIN_SISTEMA]
    for sistema in sistemas:
        suyas = grupos.get(sistema, [])
        ambito = next((o.get('ambito') for o in suyas if o.get('ambito')), None)
        alims = {a for a, s in (sistema_de or {}).items() if s == sistema}
        for nombre, cols in FORMATOS.items():
            codigo = nombre.split()[0]
            hoja = libro.create_sheet(f'{codigo} {sistema}'[:31])
            propia = ((hojas_anexo or {}).get(codigo) or {}).get(sistema)
            if propia:
                for fila in propia:
                    hoja.append(list(fila))
                continue
            hoja.append([nombre])
            for fila in cabecera(empresa, sistema, ambito):
                hoja.append(fila)
            if codigo in COLUMNAS_ANEXO:
                for fila in filas_del_sistema(codigo, suyas, centro_de=centro_de):
                    hoja.append(fila)
            elif codigo == 'F14':
                for o in suyas:
                    if o.get('descartada') or o.get('sobredimensionada'):
                        continue
                    for fila in ficha_tecnica(o):
                        hoja.append(fila)
                    hoja.append([])
            else:
                hoja.append(list(cols))
                for fila in (filas_estudio or {}).get(nombre) or []:
                    if (cols[0] == 'Sistema' and fila[0] == sistema) or (
                            cols[0] != 'Sistema' and len(fila) > 1 and fila[1] in alims):
                        hoja.append(list(fila))
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with staging_publicacion(ruta) as tmp:
        libro.save(tmp)
        tmp.replace(ruta)
    return ruta
