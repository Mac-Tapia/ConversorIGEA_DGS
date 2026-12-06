"""Inventario a fondo de la fuente cargada: TXT, base Access o copia VNR-GIS (diagnóstico de producción)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from ..dominio.dataset import TABLAS_TIPOS_LINEA, DatasetRed
from ..dominio.naming import feeder_short_name, sort_key_feeder
from ..dominio.util import write_json_atomic, cuenta


def cabecera_xy(dataset: DatasetRed, network_id: str) -> list[float] | None:
    """Coordenadas del nodo de la fuente del alimentador, en las unidades de la entrega.

    Con ellas la estructura coloca en su zonal la SET que la tabla de la empresa aún no
    trae (022:RF-74: Chincha Nueva en RED_231026). ``None`` si el nodo no las tiene.
    """
    from ..dominio.reconstruction_topology import find_source_node

    nodo = dataset.nodes.get(find_source_node(dataset, network_id)) or {}
    try:
        x, y = float(nodo.get('CoordX') or ''), float(nodo.get('CoordY') or '')
    except ValueError:
        return None
    return [x, y] if (x or y) else None


#: 056:RF-9: los nombres con que el inventario habla de las tablas. Los del TXT son sus tablas y campos; una copia
#: VNR-GIS o una base Access no los tiene, y el 2026-12-05 el inventario de la copia pública de otra empresa se
#: titulaba «INVENTARIO TXT» con «RED:», «CARGA:» y «BD_Equipo:», y el operador no sabía qué fuente había cargado.
TERMINOS_TXT = {
    'alimentador': 'FEEDER=', 'tramo': 'SECTION', 'configuracion': 'LINE CONFIGURATION', 'nodo': 'NODE',
    'codigo': 'LineCableID',
    'sin_bloque': 'bloque FEEDER=', 'catalogo': 'BD_Equipo',
    'completar': 'Complete el catálogo con el de otra entrega (--equipment-extra).',
}
TERMINOS_OTRA = {
    'alimentador': 'alimentador', 'tramo': 'tramo', 'configuracion': 'configuración de tramo', 'nodo': 'nodos',
    'codigo': 'tipos de tramo',
    'sin_bloque': 'alimentador', 'catalogo': 'el catálogo de conductores',
    'completar': 'Complete el catálogo de conductores de la empresa.',
}


def terminos(fuente: str | None) -> dict[str, str]:
    """056:RF-9: los del TXT para los TXT (o sin fuente declarada); los neutros para cualquier otra."""
    return TERMINOS_TXT if str(fuente or 'txt').lower() == 'txt' else TERMINOS_OTRA


def build_dataset_inventory(
    dataset: DatasetRed,
    aliases: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Analyze RED/CARGA/BD_Equipo contents in depth for conversion planning.

    Returns a JSON-serializable report: totals, per-feeder stats, integrity issues,
    and how many independent DGS files this batch can produce.
    """
    w = terminos(getattr(dataset, 'fuente', None))
    load_by_owner: Counter[str] = Counter()
    loads_orphan = 0
    for section_id, _device in dataset.customer_loads:
        owner = dataset.section_owner.get(section_id)
        if owner:
            load_by_owner[owner] += 1
        else:
            loads_orphan += 1

    placement_orphan = 0
    for key in dataset.load_placements:
        section_id = key[0]
        if section_id not in dataset.sections:
            placement_orphan += 1

    switch_by_owner: Counter[str] = Counter()
    for row in dataset.switch_settings:
        owner = dataset.section_owner.get(row.get('SectionID', ''))
        if owner:
            switch_by_owner[owner] += 1

    sectionalizer_by_owner: Counter[str] = Counter()
    for row in dataset.sectionalizer_settings:
        owner = dataset.section_owner.get(row.get('SectionID', ''))
        if owner:
            sectionalizer_by_owner[owner] += 1

    intermediate_by_owner: Counter[str] = Counter()
    for row in dataset.intermediate_nodes:
        owner = dataset.section_owner.get(row.get('SectionID', ''))
        if owner:
            intermediate_by_owner[owner] += 1

    sections_missing_cfg: list[str] = []
    cfg_missing_section: list[str] = []
    sections_missing_nodes: list[str] = []
    for section_id, sec in dataset.sections.items():
        if section_id not in dataset.line_configurations:
            sections_missing_cfg.append(section_id)
        from_node = sec.get('FromNodeID', '')
        to_node = sec.get('ToNodeID', '')
        if from_node not in dataset.nodes or to_node not in dataset.nodes:
            sections_missing_nodes.append(section_id)
    for section_id in dataset.line_configurations:
        if section_id not in dataset.sections:
            cfg_missing_section.append(section_id)

    feeders_without_source: list[str] = []
    sources_without_feeder: list[str] = []
    for network_id in dataset.feeders:
        if network_id not in dataset.sources:
            feeders_without_source.append(network_id)
    for network_id in dataset.sources:
        if network_id not in dataset.feeders:
            sources_without_feeder.append(network_id)

    line_codes: Counter[str] = Counter()
    for cfg in dataset.line_configurations.values():
        code = (cfg.get('LineCableID') or 'DEFAULT').strip() or 'DEFAULT'
        line_codes[code] += 1

    equipment_counts = {
        name: len(rows) for name, rows in sorted(dataset.equipment_tables.items())
    }
    catalog_ids: set[str] = set()
    for table_name, rows in dataset.equipment_tables.items():
        if table_name not in TABLAS_TIPOS_LINEA:
            continue
        for row in rows:
            code = (row.get('ID') or '').strip()
            if code:
                catalog_ids.add(code)
    from ..dominio.model import unresolved_line_type_codes

    missing_in_catalog = sorted(unresolved_line_type_codes(dataset, aliases))

    feeder_rows: list[dict[str, Any]] = []
    convertible: list[str] = []
    stubs: list[str] = []
    from ..dominio.naming import nombres_unicos

    # 080:RF-64: el nombre de la tabla es el mismo del lote y de la resolución, único en la red cargada.
    unicos = nombres_unicos(dataset.feeder_ids())
    for network_id in sorted(dataset.feeder_ids(), key=sort_key_feeder):
        sections = dataset.feeders.get(network_id, ())
        source = dataset.sources.get(network_id, {})
        n_sec = len(sections)
        n_loads = int(load_by_owner.get(network_id, 0))
        n_sw = int(switch_by_owner.get(network_id, 0))
        n_secz = int(sectionalizer_by_owner.get(network_id, 0))
        n_inter = int(intermediate_by_owner.get(network_id, 0))
        short = unicos[network_id]
        convertible_flag = n_sec > 0
        if convertible_flag:
            convertible.append(short)
        else:
            stubs.append(short)
        feeder_rows.append({
            'feeder': short,
            'network_id': network_id,
            'nominal_kv': source.get('DesiredVoltage', ''),
            'source_node': source.get('NodeID', ''),
            'cabecera_xy': cabecera_xy(dataset, network_id),                # 022:RF-74
            'sections': n_sec,
            'loads': n_loads,
            'switches': n_sw,
            'sectionalizers': n_secz,
            'intermediate_points': n_inter,
            'convertible': convertible_flag,
        })

    issues: list[dict[str, Any]] = []
    if stubs:
        issues.append({
            'severity': 'warning',
            'code': 'empty_section_blocks',
            'message': (
                (f'{cuenta(len(stubs), "alimentador", "alimentadores")} con FEEDER=/SOURCE pero 0 filas SECTION '
                 if w is TERMINOS_TXT else f'{cuenta(len(stubs), "alimentador", "alimentadores")} sin tramos ')
                + '(se convierten dibujando solo su barra de cabecera; no son redes '
                'modeladas): ' + ', '.join(stubs)
            ),
            'feeders': stubs,
        })
    if sections_missing_cfg:
        issues.append({
            'severity': 'error',
            'code': 'section_without_line_configuration',
            'message': f"{len(sections_missing_cfg)} {w['tramo']} sin {w['configuracion']}",
            'count': len(sections_missing_cfg),
            'samples': sections_missing_cfg[:20],
        })
    if cfg_missing_section:
        issues.append({
            'severity': 'error',
            'code': 'line_configuration_without_section',
            'message': f"{len(cfg_missing_section)} {w['configuracion']} sin {w['tramo']}",
            'count': len(cfg_missing_section),
            'samples': cfg_missing_section[:20],
        })
    if sections_missing_nodes:
        issues.append({
            'severity': 'error',
            'code': 'section_missing_nodes',
            'message': f"{len(sections_missing_nodes)} {w['tramo']} con nodos ausentes en {w['nodo']}",
            'count': len(sections_missing_nodes),
            'samples': sections_missing_nodes[:20],
        })
    if loads_orphan:
        issues.append({
            'severity': 'warning',
            'code': 'loads_on_unknown_section',
            'message': (f'{loads_orphan} CUSTOMER LOADS en SectionID no presente en RED' if w is TERMINOS_TXT
                        else f'{loads_orphan} cargas en un tramo que no está en la red'),
            'count': loads_orphan,
        })
    if placement_orphan:
        issues.append({
            'severity': 'warning',
            'code': 'load_placement_unknown_section',
            'message': (f'{placement_orphan} LOADS placement en SectionID ausente' if w is TERMINOS_TXT
                        else f'{placement_orphan} ubicaciones de carga en un tramo ausente'),
            'count': placement_orphan,
        })
    if feeders_without_source:
        issues.append({
            'severity': 'error',
            'code': 'feeder_without_source',
            'message': f"{len(feeders_without_source)} {w['alimentador']} sin fuente" if w is TERMINOS_OTRA
                       else f'{len(feeders_without_source)} FEEDER sin SOURCE',
            'feeders': [feeder_short_name(n) for n in feeders_without_source],
        })
    if sources_without_feeder:
        issues.append({
            'severity': 'warning',
            'code': 'source_without_feeder_block',
            'message': f"{len(sources_without_feeder)} SOURCE sin {w['sin_bloque']}" if w is TERMINOS_TXT
                       else f'{len(sources_without_feeder)} fuentes sin alimentador',
            'feeders': [feeder_short_name(n) for n in sources_without_feeder],
        })
    if missing_in_catalog:
        # La gravedad depende de CUÁNTO falta, no de que falte algo.
        #
        # Que falten dos o tres códigos es rutina y el resolvedor por vecino los cubre
        # bien. Que falte casi todo es otra cosa: en una entrega real llegó un
        # Equipos.txt con 9 tipos frente a los 43 que usaba la red —otra convención de
        # nombres—, y los 38.879 tramos, los 4.194,6 km, el 100 % de la red, acabaron
        # con la impedancia de DEFAULT. Y no fallaba: producía un modelo que converge
        # en PowerFactory y da un flujo impecable con todas las impedancias
        # equivocadas. Salía como un aviso más, entre otros dos.
        usados = len(line_codes) if line_codes else len(missing_in_catalog)
        cobertura = 1.0 - (len(missing_in_catalog) / usados) if usados else 1.0
        grave = cobertura < 0.5
        issues.append({
            'severity': 'error' if grave else 'warning',
            'code': 'line_types_missing_from_bd_equipo',
            'message': (
                (f'{len(missing_in_catalog)} de {usados} LineCableID usados en RED no '
                 f'están en BD_Equipo: solo el {cobertura * 100:.0f} % de los tipos '
                 f'tiene catálogo.' if w is TERMINOS_TXT else
                 f"{len(missing_in_catalog)} de {usados} {w['codigo']} no están en {w['catalogo']}: solo el "
                 f'{cobertura * 100:.0f} % de los tipos tiene ficha.')
                + (
                    ' El catálogo cargado NO corresponde con esta red. Convertir así '
                    'daría un modelo que converge pero con las impedancias de DEFAULT '
                    'en casi toda la red, y nada en el resultado lo delataría. '
                    + w['completar']
                    if grave else
                    ' Se resolverán por alias / vecino de catálogo / DEFAULT.'
                )
            ),
            'codes': missing_in_catalog[:50],
            'count': len(missing_in_catalog),
            'coverage': round(cobertura, 4),
        })

    error_issues = sum(1 for i in issues if i['severity'] == 'error')
    warning_issues = sum(1 for i in issues if i['severity'] == 'warning')

    return {
        'format': 'convertersmartgrid-dataset-inventory-v1',
        'fuente': str(getattr(dataset, 'fuente', None) or 'txt'),          # 056:RF-9
        'inputs': {
            'red': str(dataset.red_path),
            'loads': str(dataset.loads_path),
            'equipment': str(dataset.equipment_path),
            'red_name': Path(dataset.red_path).name,
            'loads_name': Path(dataset.loads_path).name,
            'equipment_name': Path(dataset.equipment_path).name,
        },
        'totals': {
            'feeders': len(dataset.feeders),
            'convertible_feeders': len(convertible),
            'stub_feeders': len(stubs),
            'sources': len(dataset.sources),
            'headnodes': len(dataset.headnodes),
            'nodes': len(dataset.nodes),
            'sections': len(dataset.sections),
            'line_configurations': len(dataset.line_configurations),
            'customer_loads': len(dataset.customer_loads),
            'load_placements': len(dataset.load_placements),
            'switches': len(dataset.switch_settings),
            'sectionalizers': len(dataset.sectionalizer_settings),
            'intermediate_nodes': len(dataset.intermediate_nodes),
            'distinct_line_cable_ids': len(line_codes),
            'equipment_tables': len(dataset.equipment_tables),
            'catalog_line_cable_ids': len(catalog_ids),
        },
        'conversion': {
            'expected_dgs_files': len(convertible) + len(stubs),
            'full_topology_feeders': convertible,
            'source_only_feeders': stubs,
            'convertible_feeders': convertible,
            'model': (
                'Un DGS independiente por alimentador (tramos + cargas + SED + '
                'maniobras + geografía opcional). Los alimentadores sin filas SECTION '
                'generan un DGS con su barra de cabecera únicamente.'
            ),
        },
        'equipment_tables': equipment_counts,
        'top_line_cable_ids': [
            {'code': code, 'sections': count}
            for code, count in line_codes.most_common(25)
        ],
        'feeders': feeder_rows,
        'integrity': {
            'errors': error_issues,
            'warnings': warning_issues,
            'issues': issues,
        },
    }


def format_inventory_report(inventory: dict[str, Any]) -> str:
    """Human-readable inventory for GUI Registro / CLI stdout."""
    t = inventory['totals']
    c = inventory['conversion']
    inputs = inventory['inputs']
    fuente = inventory.get('fuente') or 'txt'
    if terminos(fuente) is not TERMINOS_TXT:
        return _informe_otra_fuente(inventory, fuente)
    lines = [
        '=== INVENTARIO TXT ===',
        f"RED:       {inputs['red_name']}",
        f"CARGA:     {inputs['loads_name']}",
        f"BD_Equipo: {inputs['equipment_name']}",
        '',
        '--- Totales leídos ---',
        f"Alimentadores (FEEDER=):     {t['feeders']}",
        f"  Con topología MT:          {t['convertible_feeders']}",
        f"  Solo cabecera (0 SECTION): {t['stub_feeders']}",
        f"SOURCE:                      {t['sources']}",
        f"Nodos:                       {t['nodes']}",
        f"Tramos (SECTION):            {t['sections']}",
        f"LINE CONFIGURATION:          {t['line_configurations']}",
        f"Cargas (CUSTOMER LOADS):     {t['customer_loads']}",
        f"LOADS (placement):           {t['load_placements']}",
        f"Interruptores (SWITCH):      {t['switches']}",
        f"Seccionalizadores:           {t['sectionalizers']}",
        f"Nodos intermedios:           {t['intermediate_nodes']}",
        f"LineCableID distintos:       {t['distinct_line_cable_ids']}",
        f"IDs en catálogo BD_Equipo:   {t['catalog_line_cable_ids']}",
        '',
        '--- Conversión esperada ---',
        f"Archivos .dgs a generar:     {c['expected_dgs_files']}",
        c['model'],
    ]
    if c['source_only_feeders']:
        lines.append(
            'Solo cabecera (se dibuja la barra de cabecera, sin tramos ni cargas; '
            'NO usar para flujo ni estudios): ' + ', '.join(c['source_only_feeders'])
        )
    lines.append('')
    lines.append('--- Integridad ---')
    integ = inventory['integrity']
    lines.append(f"Errores: {integ['errors']}   Avisos: {integ['warnings']}")
    for issue in integ['issues']:
        prefix = issue['severity'].upper()
        lines.append(f"  [{prefix}] {issue['message']}")
        if issue.get('codes'):
            lines.append('    Códigos: ' + ', '.join(issue['codes'][:20]))
        if issue.get('samples'):
            lines.append('    Muestras: ' + ', '.join(issue['samples'][:10]))

    lines.append('')
    lines.append('--- Alimentadores (resumen) ---')
    lines.append(
        f"{'Nombre':<10} {'kV':>6} {'Tramos':>7} {'Cargas':>7} {'SW':>5} {'Estado':<12}"
    )
    for row in inventory['feeders']:
        status = 'convertible' if row['convertible'] else 'solo-cabecera'
        lines.append(
            f"{row['feeder']:<10} {str(row['nominal_kv']):>6} {row['sections']:>7} "
            f"{row['loads']:>7} {row['switches']:>5} {status:<12}"
        )
    lines.append('=== FIN INVENTARIO ===')
    return '\n'.join(lines)


def _informe_otra_fuente(inventory: dict[str, Any], fuente: str) -> str:
    """056:RF-9: el inventario de una copia VNR-GIS o de una base Access, con su fuente y sin las tablas de los TXT."""
    from ..dominio.model import palabras_de

    t, c, inputs = inventory['totals'], inventory['conversion'], inventory['inputs']
    nombres = list(dict.fromkeys(n for n in (inputs['red_name'], inputs['loads_name'], inputs['equipment_name']) if n))
    lines = [
        f"=== INVENTARIO {palabras_de(fuente)['fuente']} ===",
        f"Fuente:                      {', '.join(nombres)}",
        '',
        '--- Totales leídos ---',
        f"Alimentadores:               {t['feeders']}",
        f"  Con tramos:                {t['convertible_feeders']}",
        f"  Solo cabecera (sin tramos): {t['stub_feeders']}",
        f"Fuentes:                     {t['sources']}",
        f"Nodos:                       {t['nodes']}",
        f"Tramos:                      {t['sections']}",
        f"Cargas:                      {t['customer_loads']}",
        f"Interruptores:               {t['switches']}",
        f"Seccionalizadores:           {t['sectionalizers']}",
        f"Puntos intermedios:          {t['intermediate_nodes']}",
        f"Tipos de tramo distintos:    {t['distinct_line_cable_ids']}",
        f"Tipos con ficha:             {t['catalog_line_cable_ids']}",
        '',
        '--- Conversión esperada ---',
        f"Archivos .dgs a generar:     {c['expected_dgs_files']}",
        ('Un DGS independiente por alimentador (tramos, cargas, SED, maniobras y geografía opcional); los '
         'alimentadores sin tramos se dibujan con su barra de cabecera.'),
    ]
    if c['source_only_feeders']:
        lines.append('Solo cabecera (sin tramos ni cargas; NO usar para flujo ni estudios): '
                     + ', '.join(c['source_only_feeders']))
    lines += ['', '--- Integridad ---']
    integ = inventory['integrity']
    lines.append(f"Errores: {integ['errors']}   Avisos: {integ['warnings']}")
    for issue in integ['issues']:
        lines.append(f"  [{issue['severity'].upper()}] {issue['message']}")
        if issue.get('codes'):
            lines.append('    Códigos: ' + ', '.join(issue['codes'][:20]))
        if issue.get('samples'):
            lines.append('    Muestras: ' + ', '.join(issue['samples'][:10]))
    lines += ['', '--- Alimentadores (resumen) ---',
              f"{'Nombre':<10} {'kV':>6} {'Tramos':>7} {'Cargas':>7} {'SW':>5} {'Estado':<12}"]
    for row in inventory['feeders']:
        status = 'convertible' if row['convertible'] else 'solo-cabecera'
        lines.append(f"{row['feeder']:<10} {row['nominal_kv']!s:>6} {row['sections']:>7} "
                     f"{row['loads']:>7} {row['switches']:>5} {status:<12}")
    lines.append('=== FIN INVENTARIO ===')
    return '\n'.join(lines)


def write_inventory(inventory: dict[str, Any], path: Path | str) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out, inventory)                                                   # 001:RF-5
    return out
