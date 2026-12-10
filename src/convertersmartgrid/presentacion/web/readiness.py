"""Puertas deterministas por alimentador antes de producir artefactos DGS.

El inventario siempre permanece visible. La preparación, en cambio, falla cerrada:
un lote solo se autoriza cuando cada alimentador solicitado tiene topología, fuente y
una correspondencia exacta entre los códigos usados y el catálogo custodiado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from ...adaptadores.dataset import TABLAS_TIPOS_LINEA
from ...dominio.naming import feeder_short_name


READY_STATES = frozenset({
    'CONVERSION_READY', 'READY_ORIGINAL', 'READY_RECONSTRUCTED',
    'CONVERTED_WITH_ASSUMPTIONS', 'DGS_READY', 'POWERFACTORY_VERIFIED',
})


@dataclass(frozen=True)
class FeederReadiness:
    feeder: str
    network_id: str
    status: str
    blocking_codes: tuple[str, ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            'feeder': self.feeder,
            'network_id': self.network_id,
            'status': self.status,
            'blocking_codes': list(self.blocking_codes),
            'details': dict(self.details),
        }


class FeederReadinessError(ValueError):
    """La selección no existe o contiene alimentadores no convertibles."""


def _network_id(dataset: Any, feeder: str) -> str | None:
    if feeder in dataset.feeders:
        return feeder
    if '__' in feeder:
        # 080:RF-64: el nombre único de la tabla de la web para dos alimentadores con el mismo nombre corto.
        from ...dominio.naming import nombres_unicos

        unico = next((red for red, n in nombres_unicos(dataset.feeder_ids()).items() if n == feeder), None)
        if unico is not None:
            return unico
    matches = [item for item in dataset.feeder_ids() if feeder_short_name(item) == feeder]
    return matches[0] if len(matches) == 1 else None


def _catalog_ids(dataset: Any) -> set[str]:
    result: set[str] = set()
    for table, rows in dataset.equipment_tables.items():
        if table not in TABLAS_TIPOS_LINEA:
            continue
        result.update((row.get('ID') or '').strip() for row in rows)
    result.discard('')
    return result


def assess_feeder_readiness(
    dataset: Any,
    feeder: str,
    provenance: Mapping[str, Any],
    *,
    aliases: Mapping[str, str] | None = None,
) -> FeederReadiness:
    """Evalúa un alimentador sin recurrir a vecinos ni a ``DEFAULT`` implícito."""
    network_id = _network_id(dataset, feeder)
    if network_id is None:
        return FeederReadiness(
            feeder=feeder,
            network_id=feeder,
            status='INVENTORY_ONLY',
            blocking_codes=('UNKNOWN_OR_AMBIGUOUS_FEEDER',),
        )

    blockers: list[str] = []
    section_ids = tuple(dataset.feeders.get(network_id) or ())
    if network_id not in dataset.sources:
        blockers.append('MISSING_SOURCE')
    if not section_ids:
        blockers.append('MISSING_TOPOLOGY')

    missing_configuration = False
    missing_nodes = False
    used_codes: set[str] = set()
    for section_id in section_ids:
        section = dataset.sections.get(section_id) or {}
        if (
            not section.get('FromNodeID')
            or not section.get('ToNodeID')
            or section.get('FromNodeID') not in dataset.nodes
            or section.get('ToNodeID') not in dataset.nodes
        ):
            missing_nodes = True
        configuration = dataset.line_configurations.get(section_id)
        if configuration is None:
            missing_configuration = True
            continue
        used_codes.add((configuration.get('LineCableID') or '').strip())
    if missing_configuration:
        blockers.append('MISSING_LINE_CONFIGURATION')
    if missing_nodes:
        blockers.append('MISSING_NODES')

    catalog_ids = _catalog_ids(dataset)
    alias_map = aliases or {}
    unresolved = sorted(
        code for code in used_codes
        if not code or (code not in catalog_ids and alias_map.get(code) not in catalog_ids)
    )
    if unresolved:
        blockers.append('MISSING_EXACT_CONDUCTOR_MAPPING')

    blockers = list(dict.fromkeys(blockers))
    return FeederReadiness(
        feeder=feeder_short_name(network_id),
        network_id=network_id,
        status='CONVERSION_READY' if not blockers else 'INVENTORY_ONLY',
        blocking_codes=tuple(blockers),
        details={
            'source_mode': provenance.get('source_mode'),
            'sections': len(section_ids),
            'unresolved_conductor_codes': unresolved,
        },
    )


def build_feeder_readiness(
    dataset: Any,
    inventory_rows: Sequence[Mapping[str, Any]],
    provenance: Mapping[str, Any],
    *,
    supplied: Mapping[str, Mapping[str, Any]] | None = None,
    aliases: Mapping[str, str] | None = None,
    audit: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Normaliza la evaluación propia o las puertas más estrictas de un adaptador."""
    result: dict[str, dict[str, Any]] = {}
    supplied = supplied or {}
    audit_by_network = {
        str(item.get('network_id')): item for item in (audit or {}).get('feeders', [])
    }
    for inventory in inventory_rows:
        feeder = str(inventory['feeder'])
        network_id = str(inventory['network_id'])
        row = supplied.get(network_id) or supplied.get(feeder)
        if row is None:
            normalized = assess_feeder_readiness(
                dataset, network_id, provenance, aliases=aliases,
            ).as_dict()
        else:
            blockers = list(dict.fromkeys(str(code) for code in row.get('blocking_codes') or []))
            status = str(row.get('status') or 'INVENTORY_ONLY')
            if status in READY_STATES and blockers:
                status = 'INVENTORY_ONLY'
            normalized = {
                **dict(row),
                'feeder': feeder,
                'network_id': network_id,
                'status': status,
                'blocking_codes': blockers,
            }
        source_audit = audit_by_network.get(network_id) or {}
        audit_blockers = [str(code) for code in source_audit.get('blocking_codes') or []]
        if audit_blockers:
            normalized['blocking_codes'] = list(dict.fromkeys(
                [*normalized.get('blocking_codes', []), *audit_blockers]
            ))
            normalized['status'] = 'INVENTORY_ONLY'
        normalized['source_audit_status'] = source_audit.get('status', 'SOURCE_AUDIT_NOT_AVAILABLE')
        normalized['source_audit_counts'] = dict(source_audit.get('counts') or {})
        result[network_id] = normalized
    return result


def validate_selection(
    inventory_rows: Sequence[Mapping[str, Any]],
    readiness: Mapping[str, Mapping[str, Any]],
    feeders: Sequence[str] | None,
    *,
    all_feeders: bool,
) -> list[str]:
    """Resuelve uno/varios/todos y rechaza el lote completo si una fila no está lista."""
    by_name: dict[str, Mapping[str, Any]] = {}
    for row in inventory_rows:
        by_name[str(row['feeder'])] = row
        by_name[str(row['network_id'])] = row

    selected_rows: list[Mapping[str, Any]] = []
    if all_feeders:
        selected_rows = list(inventory_rows)
    else:
        unknown: list[str] = []
        seen: set[str] = set()
        for requested in feeders or ():
            row = by_name.get(str(requested))
            if row is None:
                unknown.append(str(requested))
                continue
            network_id = str(row['network_id'])
            if network_id not in seen:
                selected_rows.append(row)
                seen.add(network_id)
        if unknown:
            raise FeederReadinessError('UNKNOWN_FEEDER: ' + ', '.join(unknown))
    if not selected_rows:
        raise FeederReadinessError('EMPTY_FEEDER_SELECTION')

    blocked: list[str] = []
    for row in selected_rows:
        state = readiness.get(str(row['network_id'])) or {}
        status = state.get('status', 'INVENTORY_ONLY')
        if status not in READY_STATES:
            codes = list(state.get('blocking_codes') or ['READINESS_NOT_ASSESSED'])
            blocked.append(f"{row['feeder']} [{', '.join(codes)}]")
    if blocked:
        raise FeederReadinessError(
            'FEEDER_NOT_CONVERSION_READY: ' + '; '.join(blocked)
        )
    return [str(row['feeder']) for row in selected_rows]


#: Faltas de conductor que la carga reconstruye con el catálogo de fichas (spec 053). La de correspondencia exacta la
#: anota el lector de los TXT antes de completar el catálogo: sin ella aquí, 16 de 101 alimentadores ya convertidos y
#: calibrados seguían en «Solo inventario» (2026-12-09).
FALTAS_DE_CONDUCTOR = ('MISSING_CONDUCTOR_PARAMETERS', 'MISSING_CONDUCTOR_CATALOG', 'MISSING_EXACT_CONDUCTOR_MAPPING')


def revisar_conductores(readiness: dict[str, dict[str, Any]], dataset: Any,
                        deducidos: Iterable[str] = (), *, aliases: Mapping[str, str] | None = None) -> int:
    """Quita la falta de conductor a los alimentadores que la carga ya completó (053:RF-9).

    El lector la anota antes de que la carga complete el catálogo con las fichas; en la copia
    de una distribuidora (2026-11-01) decenas de alimentadores quedaban «incompletos» con todos sus
    conductores ya reconstruidos. Se mira el dataset completado: si cada código de sus tramos
    tiene R1 y X1 (por sí o por su alias del perfil, como lo resuelve la conversión), la falta pasa a aviso
    ``CONDUCTOR_RECONSTRUIDO``. Devuelve cuántos cambian.
    """
    from ...adaptadores.dataset import TABLAS_TIPOS_AEREO, TABLAS_TIPOS_SUBTERRANEO
    from ...aplicacion.reglas import con_impedancia

    completos = {str(f.get('ID', '')) for t in (TABLAS_TIPOS_AEREO + TABLAS_TIPOS_SUBTERRANEO)
                 for f in dataset.equipment_tables.get(t, ()) if con_impedancia(f)}
    deducidos = set(deducidos)
    cambiados = 0
    for network_id, fila in readiness.items():
        faltas = [c for c in fila.get('blocking_codes') or [] if c in FALTAS_DE_CONDUCTOR]
        if not faltas:
            continue
        codigos = {str((dataset.line_configurations.get(sid) or {}).get('LineCableID', ''))
                   for sid in dataset.feeders.get(network_id, ())}
        alias = aliases or {}
        if not codigos or not all(c in completos or alias.get(c) in completos for c in codigos):
            continue
        fila['blocking_codes'] = [c for c in fila['blocking_codes'] if c not in FALTAS_DE_CONDUCTOR]
        fila['warning_codes'] = list(dict.fromkeys([*(fila.get('warning_codes') or []),
                                                    'CONDUCTOR_RECONSTRUIDO']))
        fila['conductores_reconstruidos'] = sorted(codigos & deducidos)
        if not fila['blocking_codes'] and fila.get('status') == 'INVENTORY_ONLY':
            fila['status'] = 'READY_RECONSTRUCTED'
        cambiados += 1
    return cambiados
