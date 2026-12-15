"""Salidas de los antecedentes: el libro de la comparación con el vigente, sus cifras del informe y los episodios de
las carteras de PIDE para los agentes (116:RF-13, RF-14, RF-15).

Los episodios usan solo la interfaz pública de ``coordinacion_agentes`` (``procedencia``, ``ESQUEMA_EPISODIO`` y
``AlmacenEpisodios``), que es código de la card de los agentes. Llevan la etiqueta ``pide_aprobado`` o
``pide_anterior``, nunca ``motor_nativo``: una obra de la cartera de un consultor no es una medida de DIgSILENT, y
``madrl_politica.demostraciones_de`` solo imita lo medido (114:RF-56). Sirven de casos de reproducción y de contexto.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ..aplicacion.antecedentes import Antecedente
from ..dominio.antecedentes import ESTADOS_CIFRA, ObraCartera
from .coordinacion_agentes import ESQUEMA_EPISODIO, AlmacenEpisodios, procedencia

#: Rótulo de cada estado de una cifra en el libro y en el informe.
ROTULOS = {'igual': 'Igual al vigente', 'con_causa': 'Diferente, con causa', 'sin_causa': 'Diferente, sin causa',
           'solo_vigente': 'Solo en el vigente', 'solo_nuevo': 'Solo en el cálculo nuevo'}
#: 116:RF-15: etiqueta del episodio según el rol del PIDE en el catálogo.
ETIQUETA_DE_ROL = {'aprobado': 'pide_aprobado', 'anterior': 'pide_anterior', 'referencia': 'pide_referencia'}


def escribir_comparacion(comparacion: Mapping[str, Any], ruta: Path | str, *, titulo: str = '') -> Path:
    """116:RF-13: el libro de la comparación: cada cifra con su diferencia, su estado y su causa, y el resumen."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    ruta = Path(ruta)
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Comparación'
    hoja.append([titulo or 'Comparación con el vigente'])
    ant = comparacion.get('antecedente') or {}
    if ant:
        hoja.append(['Vigente', f"{ant.get('entregable', '')} {ant.get('periodo', '')} de {ant.get('empresa', '')}",
                     'sha256', ant.get('sha256', '')])
    hoja.append([])
    hoja.append(['Clave', 'Vigente', 'Nuevo', 'Diferencia', 'Diferencia relativa', 'Estado', 'Causa', 'Cita'])
    for c in hoja[hoja.max_row]:
        c.font = Font(bold=True)
    for f in comparacion.get('filas') or []:
        hoja.append([f['clave'], f['vigente'], f['nuevo'], f['diferencia'], f['relativa'],
                     ROTULOS.get(f['estado'], f['estado']), f['causa'], f['cita']])
    resumen = libro.create_sheet('Resumen')
    resumen.append(['Estado', 'Cifras'])
    for e in ESTADOS_CIFRA:
        resumen.append([ROTULOS[e], (comparacion.get('resumen') or {}).get(e, 0)])
    resumen.append([])
    resumen.append(['Reproduce el vigente', 'sí' if comparacion.get('reproduce') else 'no'])
    resumen.append(['Tolerancia relativa', comparacion.get('tolerancia_rel')])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)
    return ruta


def cifras_del_informe(comparacion: Mapping[str, Any], *, origen: str) -> list[Any]:
    """116:RF-13, RF-14: el resumen de la comparación como cifras del informe del estudio, cada una con su origen."""
    from .vad.informes import Cifra

    r = comparacion.get('resumen') or {}
    return [Cifra('Cifras iguales al vigente', r.get('igual', 0), 'cifras', origen),
            Cifra('Diferencias con causa', r.get('con_causa', 0), 'cifras', origen),
            Cifra('Diferencias sin causa', r.get('sin_causa', 0), 'cifras', origen),
            Cifra('Cifras sin pareja', r.get('solo_vigente', 0) + r.get('solo_nuevo', 0), 'cifras', origen),
            Cifra('Reproduce el vigente', 'sí' if comparacion.get('reproduce') else 'no', '', origen)]


def episodios_de_cartera(antecedente: Antecedente, obras: Sequence[ObraCartera], *,
                         instante: str | None = None) -> list[dict[str, Any]]:
    """116:RF-15: un episodio por obra y alimentador de la cartera, con su procedencia y su cita.

    La separación es la fuente «pide» y la empresa del antecedente (los episodios nunca se mezclan entre fuentes ni
    distribuidoras, 114:RF-45); el instante es el del registro del antecedente, para que repetir no duplique.
    """
    # Un aprobado que ya no es el vigente (el PIDE anterior) es antecedente, no lo aprobado de ahora (072:RF-84).
    etiqueta = ETIQUETA_DE_ROL['anterior' if antecedente.rol == 'aprobado' and not antecedente.vigente
                               else antecedente.rol]
    instante = instante or antecedente.registrado
    separacion = {'fuente': 'pide', 'empresa': antecedente.empresa, 'huella_fuente': antecedente.sha256}
    salida = []
    for o in obras:
        for alim in o.alimentadores:
            contexto = {'entregable': 'pide', 'periodo': antecedente.periodo, 'alternativa': o.alternativa,
                        'rol': antecedente.rol}
            salida.append({
                'schema': ESQUEMA_EPISODIO, 'tipo': 'obras', 'alimentador': alim,
                'proyecto': f'PIDE {antecedente.periodo}', 'anio_casos': o.anio, 'fase': 'antecedente',
                'separacion': separacion,
                'procedencia': procedencia(contexto=contexto, fuente=antecedente.sha256,
                                           registro_id=f'{antecedente.periodo}|{o.codigo}|{alim}', instante=instante,
                                           etiqueta=etiqueta, origen='antecedente'),
                'estado': {}, 'medidas': {'variantes': [], 'ofrecidas': []}, 'resultado': 'con_obra',
                'elegida': {'nombre': o.codigo, 'obras': [{'familia': o.familia, 'nombre': o.nombre}],
                            'inversion': o.costo, 'costo_anual': None, 'anios': [o.anio], 'escalones': None},
                'cita': dict(o.cita), 'correcciones': [], 'versiones': {}})
    return salida


def guardar_episodios(almacen: AlmacenEpisodios, episodios: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """116:RF-15: los guarda en el almacén de los agentes; uno ya guardado no se repite."""
    guardados = sum(1 for e in episodios if almacen.guardar(e))
    return {'guardados': guardados, 'repetidos': len(episodios) - guardados}


def carteras_al_almacen(raiz: Any, almacen: AlmacenEpisodios) -> tuple[list[str], list[str]]:
    """116:RF-27: las carteras de PIDE registradas en el espacio ``raiz``, como episodios del almacén de los agentes;
    lo ya guardado no se repite. Devuelve una línea por cartera y los avisos (fichero movido o con otra huella).

    Caso real (2026-12-15): las carteras de PIDE 2026 y 2021 estaban registradas en el espacio, pero solo
    ``tools/antecedentes.py --episodios`` las pasaba al almacén y nadie lo había corrido: el paquete de Colab salía con
    «el almacén de los agentes no tiene carteras de PIDE» y el coordinador sin demostraciones."""
    from pathlib import Path

    from ..aplicacion import antecedentes as ap

    lineas, avisos = [], []
    for h in ap.listar(raiz, 'pide'):
        problema = ap.verificar(h)
        if problema:
            avisos.append(problema)
            continue
        obras = ap.leer_cartera(Path(h.ruta), hoja=h.hoja or None, alternativa=h.alternativa)['obras']
        r = guardar_episodios(almacen, episodios_de_cartera(h, obras))
        lineas.append(f"PIDE {h.periodo} ({h.rol}): {r['guardados']} episodios nuevos, {r['repetidos']} ya estaban")
    return lineas, avisos
